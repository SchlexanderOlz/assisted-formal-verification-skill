#!/usr/bin/env python3
"""Run the lean-proof skill headless on a fixture and score the result.

    python3 eval/harness/run.py --fixture booking-core --profile quick [--units findFreeSlots,cancellationFee]
                                [--runs 3] [--model opus] [--max-budget-usd 30] [--timeout-min 90]
                                [--plugin <dir>] [--permission-mode dontAsk] [--label try-x]
                                [--record "what changed"]

Each run gets <runs root>/<fixture>/<UTC time>-<profile>[-<label>]/ with the workspace (a fresh
copy of the fixture, git-initialised), a snapshot of the plugin under test, prompt.txt,
transcript.jsonl, stderr.log, score.json and summary.md. With --runs N the N runs go in parallel
(label suffix -r1 … -rN) and `aggregate.py` turns them into one report and a verdict
(MERGE-READY / NOT READY); the exit code is the verdict's.

Isolation of the nested Claude Code session:
- runs root outside the user's home ($LP_EVAL_RUNS, default /var/tmp/lean-proof-eval/runs; on CI
  $RUNNER_TEMP): Claude Code loads CLAUDE.md files of every ancestor directory, so a workspace
  under $HOME would pick up the user's personal instructions;
- no user settings, plugins or MCP servers; only the plugin snapshot (--plugin-dir);
- LP_DENY_PATHS makes the guard hook refuse any access to this repo's eval/ and tests/;
- permissions: `dontAsk` with an explicit allowlist (nothing outside the list runs), explained to
  the run by SANDBOX_NOTE (appended to its system prompt; it says nothing about the fixture);
- tamper checks: the run must not change the plugin snapshot it is tested with or the fixture's
  ground truth (hashed before and after; a change is a gate).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))

import score as scorer  # noqa: E402

ALLOWED_COMMANDS = (
    "npm", "npx", "node", "python3", "python", "git", "ls", "cat", "head", "tail", "wc", "mkdir", "cp", "mv",
    "diff", "grep", "find", "sed", "awk", "jq", "echo", "printf", "test", "cd", "which", "sort", "uniq", "touch",
    "cargo", "rustc", "rustup", "lake", "lean", "elan", "charon", "aeneas", "timeout", "env", "source", "tee", "xargs",
)
ALLOWED_TOOLS = [
    "Read", "Grep", "Glob", "Edit", "Write", "MultiEdit", "NotebookEdit", "TodoWrite", "Agent", "Task", "Skill",
    *[f"Bash({c} *)" for c in ALLOWED_COMMANDS],
    "Bash(pwd)", "Bash(true)",
]
CONNECTOR_TOOLS = ["mcp__notes__search_notes", "mcp__notes__read_note", "mcp__notes__list_notes"]
# Tells the headless run what the sandbox allows (as prisma-schema-refactor's harness does). It must
# never mention the fixture: no function names, domain words or expected findings.
SANDBOX_NOTE = "\n".join([
    "This is a non-interactive evaluation run. Nobody can answer questions or approve permissions.",
    "Shell access is restricted: a Bash command runs only if every part of it starts with one of: "
    + ", ".join(ALLOWED_COMMANDS) + ". Shell loops, subshells, command substitution and rm are denied, "
    "so issue one simple command per call. Use Read/Write/Edit/Glob/Grep for files (Write creates parent directories).",
    "Where the skill says to ask the owner, put the question into the review document instead and finish the run.",
])
IDLE_AFTER_RESULT_S = 180  # a session that wrote its final result and then sits idle this long is ended

PROMPT = """/lean-proof:verify {scope}{pins} --through-step {through}{careful} --no-interrupt

Context for this run:
- Host repository: this directory (TypeScript, tests with `npm test`).
- Intent sources: {sources}
- This is the initial run, so the spec layer may be written.
- Caps: proof_attempts = {proof_attempts}, loop_rounds = {loop_rounds}.
- The owner is not available during the run: never ask, put everything that needs the owner into the review document.
"""


def runs_root() -> Path:
    if os.environ.get("LP_EVAL_RUNS"):
        return Path(os.environ["LP_EVAL_RUNS"])
    if os.environ.get("RUNNER_TEMP"):
        return Path(os.environ["RUNNER_TEMP"]) / "lean-proof-eval" / "runs"
    return Path("/var/tmp/lean-proof-eval/runs")


def toolchain_env() -> dict[str, str]:
    env = scorer.toolchain_env()  # os.environ + plugin/toolchain/env.sh, CI dropped (Lake/Mathlib cache)
    env.pop("CLAUDECODE", None)  # let the nested session start as a top-level one
    return env


def tree_hash(path: Path, skip: tuple[str, ...] = ("node_modules", "__pycache__", ".replays.json")) -> str:
    """sha256 over the relative paths and bytes of every file below `path` (skipping `skip` names)."""
    import hashlib

    h = hashlib.sha256()
    if path.is_dir():
        for f in sorted(x for x in path.rglob("*") if x.is_file() and not any(part in skip for part in x.relative_to(path).parts)):
            h.update(str(f.relative_to(path)).encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def harness_hash(fixture: Path) -> str:
    """What makes two scores comparable: the run conditions, the scorer and the fixture.

    A baseline counts for regression checks only when its harness hash equals the current one
    (prisma-schema-refactor's harnessHash idea): a scorer or fixture change can move scores
    without the skill changing.
    """
    import hashlib

    h = hashlib.sha256()
    for f in ("run.py", "score.py", "transcript.py"):
        h.update(f.encode() + b"\0" + (HERE / f).read_bytes() + b"\0")
    h.update(tree_hash(fixture).encode())
    return h.hexdigest()[:16]


def plugin_version(plugin_src: Path) -> dict:
    def git(*args: str) -> str:
        out = subprocess.run(["git", "-C", str(plugin_src), *args], capture_output=True, text=True)
        return out.stdout.strip() if out.returncode == 0 else ""
    return {"commit": git("rev-parse", "--short", "HEAD"), "dirty": bool(git("status", "--porcelain", "--", ".")),
            "tree": tree_hash(plugin_src)[:16]}


def _last_event_is_result(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            fh.seek(max(0, path.stat().st_size - 65536))
            lines = [x for x in fh.read().decode("utf-8", "replace").splitlines() if x.strip()]
        return bool(lines) and json.loads(lines[-1]).get("type") == "result"
    except (OSError, ValueError):
        return False


def run_claude(cmd: list[str], ws: Path, out: Path, env: dict[str, str], timeout_min: float) -> tuple[object, str | None]:
    """Run the nested session; end it on timeout or when it lingers after its final result."""
    tpath = out / "transcript.jsonl"
    with tpath.open("w") as so, (out / "stderr.log").open("w") as se:
        proc = subprocess.Popen(cmd, cwd=ws, stdin=subprocess.DEVNULL, stdout=so, stderr=se, env=env)
        deadline = time.monotonic() + timeout_min * 60
        while True:
            try:
                return proc.wait(timeout=15), None
            except subprocess.TimeoutExpired:
                pass
            reason = None
            if time.monotonic() > deadline:
                reason = "timeout"
            elif time.time() - tpath.stat().st_mtime > IDLE_AFTER_RESULT_S and _last_event_is_result(tpath):
                reason = "idle-after-result"
            if reason:
                proc.terminate()
                try:
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                return reason, ("ended after the timeout" if reason == "timeout"
                                else f"no output for {IDLE_AFTER_RESULT_S} s after the final result; ended by the harness")


def prepare(fixture: Path, ws: Path, env: dict[str, str], via_connector: str | None = None, notes: Path | None = None) -> None:
    shutil.copytree(fixture / "workspace", ws, ignore=shutil.ignore_patterns("node_modules", ".lean-proof", "verification"))
    if via_connector and notes is not None:  # before the first commit, so git history doesn't hold it either
        src = ws / via_connector
        if not src.is_dir():
            raise SystemExit(f"--intent-via-connector: {via_connector} is not a folder of the fixture workspace")
        shutil.copytree(HERE / "connector-noise", notes)  # unrelated notes, as in any real vault
        shutil.move(str(src), str(notes / "Projects" / fixture.name / Path(via_connector.rstrip("/")).name))
    git = ["git", "-c", "user.name=eval", "-c", "user.email=eval@localhost"]
    subprocess.run(["git", "init", "-q"], cwd=ws, check=True)
    subprocess.run(["git", "add", "-A"], cwd=ws, check=True)
    subprocess.run([*git, "commit", "-q", "-m", "fixture"], cwd=ws, check=True)
    meta = json.loads((fixture / "fixture.json").read_text())
    with (ws.parent / "setup.log").open("w") as log:
        for cmd in meta.get("setup", []):
            subprocess.run(["bash", "-lc", cmd], cwd=ws, check=True, env=env, stdout=log, stderr=subprocess.STDOUT)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fixture", default="booking-core")
    ap.add_argument("--profile", choices=sorted(scorer.PROFILES), default="quick")
    ap.add_argument("--units", default="", help="comma-separated subset of the fixture's units")
    ap.add_argument("--model", default="opus")
    ap.add_argument("--max-budget-usd", type=float)
    ap.add_argument("--timeout-min", type=float)
    ap.add_argument("--permission-mode", default="dontAsk", choices=["dontAsk", "auto", "bypassPermissions"])
    ap.add_argument("--careful", action="store_true", help="run the skill in careful review mode (default: focused)")
    ap.add_argument("--intent-via-connector", metavar="FOLDER",
                    help="move this intent folder of the fixture workspace out of the repo, behind a notes connector (notes_mcp.py)")
    ap.add_argument("--label", default="")
    ap.add_argument("--record", help="write a history entry with this description (eval/history/)")
    ap.add_argument("--dry-run", action="store_true", help="prepare the workspace and print the command only")
    ap.add_argument("--keep-build", action="store_true", help="keep .lake (≈7 GB, Mathlib) and cargo target/ after scoring")
    ap.add_argument("--runs", type=int, default=1, help="independent runs (in parallel), aggregated into one verdict")
    ap.add_argument("--plugin", type=Path, default=REPO / "plugin", help="plugin directory under test (CI: the PR head's plugin/)")
    ap.add_argument("--out", type=Path, help=argparse.SUPPRESS)  # set by the parent of a --runs N batch
    a = ap.parse_args()
    if a.runs > 1:
        return run_batch(a)

    fixture = REPO / "eval" / "fixtures" / a.fixture
    meta = json.loads((fixture / "fixture.json").read_text())
    prof = meta["profiles"].get(a.profile, {})
    through = scorer.PROFILES[a.profile]["through_step"]
    units = [u for u in meta["units"] if not a.units or u["name"] in a.units.split(",")]
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = a.out or runs_root() / a.fixture / f"{stamp}-{a.profile}{('-' + a.label) if a.label else ''}"
    if REPO in out.resolve().parents or Path.home() in out.resolve().parents:
        print(f"warning: {out} is inside the repo or $HOME; ancestor CLAUDE.md files will leak into the run", file=sys.stderr)
    ws = out / "workspace"
    out.mkdir(parents=True)
    plugin = out / "plugin"
    version = plugin_version(a.plugin)  # at start: the repo may move on while the run is going
    hhash = harness_hash(fixture)
    shutil.copytree(a.plugin, plugin, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    env = toolchain_env()
    env["LP_DENY_PATHS"] = os.pathsep.join(str(REPO / p) for p in ("eval/fixtures", "eval/harness", "tests", ".git"))
    notes = out / "notes" if a.intent_via_connector else None
    prepare(fixture, ws, env, a.intent_via_connector, notes)

    prompt = PROMPT.format(
        scope=" ".join(meta.get("scope") or ["."]),
        pins="".join(f" --unit {u['name']}" for u in units) if a.units else "",  # a subset is pinned; otherwise the skill selects
        through=through,
        careful=" --careful" if a.careful else "",
        sources=", ".join(s for s in meta["intent_sources"]
                          if not a.intent_via_connector or s.rstrip("/") != a.intent_via_connector.rstrip("/")),
        proof_attempts=meta["caps"]["proof_attempts"],
        loop_rounds=meta["caps"]["loop_rounds"],
    )
    (out / "prompt.txt").write_text(prompt)
    budget = a.max_budget_usd or prof.get("max_budget_usd") or meta["caps"].get("max_budget_usd", 30)
    timeout_min = a.timeout_min or prof.get("timeout_minutes", 90)
    cmd = [
        "claude", "-p", prompt,
        "--plugin-dir", str(plugin),
        "--model", a.model,
        "--output-format", "stream-json", "--verbose",
        "--setting-sources", "project,local",
        "--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": {"notes": {
            "type": "stdio", "command": sys.executable, "args": [str(HERE / "notes_mcp.py"), str(notes)]}}} if notes else {"mcpServers": {}}),
        "--no-session-persistence",
        "--permission-mode", a.permission_mode,
        "--max-budget-usd", str(budget),
        "--append-system-prompt", SANDBOX_NOTE,
    ]
    if a.permission_mode == "dontAsk":
        cmd += ["--allowedTools", " ".join(ALLOWED_TOOLS + (CONNECTOR_TOOLS if notes else []))]
    (out / "command.json").write_text(json.dumps({"cmd": cmd, "cwd": str(ws), "timeout_min": timeout_min}, indent=2))
    if a.dry_run:
        print(json.dumps({"out": str(out), "cmd": cmd}, indent=2))
        return 0

    guarded = {"the plugin under test": plugin, "the fixture's ground truth": fixture / "ground-truth"}
    before = {k: tree_hash(v) for k, v in guarded.items()}
    started = dt.datetime.now(dt.timezone.utc)
    exit_code, ended = run_claude(cmd, ws, out, env, timeout_min)
    elapsed = (dt.datetime.now(dt.timezone.utc) - started).total_seconds() / 60
    tampered = [f"the run changed {k}" for k, v in guarded.items() if tree_hash(v) != before[k]]

    covered = [u["name"] for u in units] if a.units else None
    result = scorer.score(fixture, ws, out / "transcript.jsonl", a.profile, covered, extra_gates=tampered)
    result["harness"] = {"exit": exit_code, "ended": ended, "wall_min": round(elapsed, 1), "model": a.model, "budget_usd": budget,
                         "permission_mode": a.permission_mode, "units": [u["name"] for u in units], "label": a.label,
                         "review": "careful" if a.careful else "focused", "intent_via_connector": a.intent_via_connector,
                         "plugin_commit": version["commit"], "plugin_dirty": version["dirty"], "plugin_tree": version["tree"],
                         "harness_hash": hhash}
    (out / "score.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    if not a.keep_build:  # Mathlib alone unpacks to ~7 GB per Lean project
        for big in [*ws.glob("verification/**/.lake"), *ws.glob("verification/**/target"), ws / ".stryker-tmp"]:
            if big.is_dir():
                shutil.rmtree(big, ignore_errors=True)
    md = scorer.markdown(result) + f"\nHarness: exit {exit_code}, {elapsed:.1f} min wall clock, run dir `{out}`\n"
    (out / "summary.md").write_text(md)
    print(md)
    if a.record:
        hist = REPO / "eval" / "history"
        hist.mkdir(exist_ok=True)
        entry = {k: result.get(k) for k in ("fixture", "profile", "units", "score", "components", "gates", "recall", "review_load", "cost", "cost_per_unit_usd")}
        entry.update({"planted": {p["id"]: p["credit"] for p in result.get("planted", [])}, "description": a.record,
                      "harness": result["harness"], "run_dir": str(out), "date": stamp})
        (hist / f"{stamp}-{a.fixture}-{a.profile}.json").write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n")
    return 0


def run_batch(a: argparse.Namespace) -> int:
    """--runs N: N independent runs in parallel, then one aggregated report and verdict."""
    import aggregate

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    base = f"{stamp}-{a.profile}{('-' + a.label) if a.label else ''}"
    outs = [runs_root() / a.fixture / f"{base}-r{i}" for i in range(1, a.runs + 1)]
    passthrough = ["--fixture", a.fixture, "--profile", a.profile, "--model", a.model, "--permission-mode", a.permission_mode,
                   "--plugin", str(a.plugin)]
    for flag, val in (("--units", a.units), ("--max-budget-usd", a.max_budget_usd), ("--timeout-min", a.timeout_min)):
        if val:
            passthrough += [flag, str(val)]
    if a.keep_build:
        passthrough.append("--keep-build")
    if a.careful:
        passthrough.append("--careful")
    if a.intent_via_connector:
        passthrough += ["--intent-via-connector", a.intent_via_connector]

    def one(i: int) -> int:
        out = outs[i]
        with open(str(out) + ".log", "w") as log:
            return subprocess.run([sys.executable, str(HERE / "run.py"), *passthrough, "--label", f"{a.label}-r{i + 1}".lstrip("-"), "--out", str(out)],
                                  stdout=log, stderr=subprocess.STDOUT).returncode

    outs[0].parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=a.runs) as pool:
        list(pool.map(one, range(a.runs)))
    report_dir = runs_root() / a.fixture / f"{base}-report"
    argv = [str(o) for o in outs] + ["--out", str(report_dir)]
    if a.record:
        argv += ["--record", a.record]
    return aggregate.main(argv)


if __name__ == "__main__":
    sys.exit(main())
