#!/usr/bin/env python3
"""Run the lean-proof skill headless on a fixture and score the result.

    python3 eval/harness/run.py --fixture booking-core --profile quick [--units findFreeSlots,cancellationFee]
                                [--model opus] [--max-budget-usd 30] [--timeout-min 90]
                                [--permission-mode dontAsk] [--label try-x] [--record "what changed"]

Each run gets <runs root>/<fixture>/<UTC time>-<profile>[-<label>]/ with the workspace (a fresh
copy of the fixture, git-initialised), a snapshot of the plugin under test, prompt.txt,
transcript.jsonl, stderr.log, score.json and summary.md.

Isolation of the nested Claude Code session:
- runs root outside the user's home ($LP_EVAL_RUNS, default /var/tmp/lean-proof-eval/runs; on CI
  $RUNNER_TEMP): Claude Code loads CLAUDE.md files of every ancestor directory, so a workspace
  under $HOME would pick up the user's personal instructions;
- no user settings, plugins or MCP servers; only the plugin snapshot (--plugin-dir);
- LP_DENY_PATHS makes the guard hook refuse any access to this repo's eval/ and tests/;
- permissions: `dontAsk` with an explicit allowlist (nothing outside the list runs).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))

import score as scorer  # noqa: E402

ALLOWED_TOOLS = [
    "Read", "Grep", "Glob", "Edit", "Write", "MultiEdit", "NotebookEdit", "TodoWrite", "Agent", "Task", "Skill",
    *[f"Bash({c} *)" for c in (
        "npm", "npx", "node", "python3", "python", "git", "ls", "cat", "head", "tail", "wc", "mkdir", "cp", "mv",
        "diff", "grep", "find", "sed", "awk", "jq", "echo", "printf", "test", "cd", "which", "sort", "uniq", "touch",
        "cargo", "rustc", "rustup", "lake", "lean", "elan", "charon", "aeneas", "timeout", "env", "source", "tee", "xargs",
    )],
    "Bash(pwd)", "Bash(true)",
]

PROMPT = """/lean-proof:verify {units} --through-step {through} --no-interrupt

Context for this run:
- Host repository: this directory (TypeScript, tests with `npm test`).
- Units (entry functions): {unit_lines}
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
    env = dict(os.environ)
    script = REPO / "plugin" / "toolchain" / "env.sh"
    if script.is_file():
        out = subprocess.run(["bash", "-c", f"source '{script}' >/dev/null 2>&1; env -0"], capture_output=True, text=True)
        if out.returncode == 0:
            for item in out.stdout.split("\0"):
                if "=" in item:
                    k, v = item.split("=", 1)
                    env[k] = v
    env.pop("CLAUDECODE", None)  # let the nested session start as a top-level one
    env.pop("CI", None)  # Lake would rebuild Aeneas from source with CI set (prebuilt archive mismatch)
    return env


def prepare(fixture: Path, ws: Path, env: dict[str, str]) -> None:
    shutil.copytree(fixture / "workspace", ws, ignore=shutil.ignore_patterns("node_modules", ".lean-proof", "verification"))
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
    ap.add_argument("--label", default="")
    ap.add_argument("--record", help="write a history entry with this description (eval/history/)")
    ap.add_argument("--dry-run", action="store_true", help="prepare the workspace and print the command only")
    ap.add_argument("--keep-build", action="store_true", help="keep .lake (≈7 GB, Mathlib) and cargo target/ after scoring")
    a = ap.parse_args()

    fixture = REPO / "eval" / "fixtures" / a.fixture
    meta = json.loads((fixture / "fixture.json").read_text())
    prof = meta["profiles"].get(a.profile, {})
    through = scorer.PROFILES[a.profile]["through_step"]
    units = [u for u in meta["units"] if not a.units or u["name"] in a.units.split(",")]
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = runs_root() / a.fixture / f"{stamp}-{a.profile}{('-' + a.label) if a.label else ''}"
    if REPO in out.resolve().parents or Path.home() in out.resolve().parents:
        print(f"warning: {out} is inside the repo or $HOME; ancestor CLAUDE.md files will leak into the run", file=sys.stderr)
    ws = out / "workspace"
    out.mkdir(parents=True)
    plugin = out / "plugin"
    shutil.copytree(REPO / "plugin", plugin, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    env = toolchain_env()
    env["LP_DENY_PATHS"] = os.pathsep.join(str(REPO / p) for p in ("eval/fixtures", "eval/harness", "tests", ".git"))
    prepare(fixture, ws, env)

    prompt = PROMPT.format(
        units=" ".join(u["name"] for u in units),
        through=through,
        unit_lines="; ".join(f"{u['name']} in {u['file']}" for u in units),
        sources=", ".join(meta["intent_sources"]),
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
        "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
        "--no-session-persistence",
        "--permission-mode", a.permission_mode,
        "--max-budget-usd", str(budget),
    ]
    if a.permission_mode == "dontAsk":
        cmd += ["--allowedTools", " ".join(ALLOWED_TOOLS)]
    (out / "command.json").write_text(json.dumps({"cmd": cmd, "cwd": str(ws), "timeout_min": timeout_min}, indent=2))
    if a.dry_run:
        print(json.dumps({"out": str(out), "cmd": cmd}, indent=2))
        return 0

    started = dt.datetime.now(dt.timezone.utc)
    with (out / "transcript.jsonl").open("w") as so, (out / "stderr.log").open("w") as se:
        try:
            proc = subprocess.run(cmd, cwd=ws, stdin=subprocess.DEVNULL, stdout=so, stderr=se, env=env, timeout=timeout_min * 60)
            exit_code = proc.returncode
        except subprocess.TimeoutExpired:
            exit_code = "timeout"
    elapsed = (dt.datetime.now(dt.timezone.utc) - started).total_seconds() / 60

    covered = [u["name"] for u in units] if a.units else None
    result = scorer.score(fixture, ws, out / "transcript.jsonl", a.profile, covered)
    result["harness"] = {"exit": exit_code, "wall_min": round(elapsed, 1), "model": a.model, "budget_usd": budget,
                         "permission_mode": a.permission_mode, "units": [u["name"] for u in units], "label": a.label,
                         "plugin_commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip()}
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


if __name__ == "__main__":
    sys.exit(main())
