#!/usr/bin/env python3
"""Score one skill run against a fixture's hidden ground truth -> accuracy rating 0-100.

    python3 eval/harness/score.py --fixture eval/fixtures/booking-core \
        --workspace <post-run workspace> [--transcript transcript.jsonl] \
        [--profile quick|front|full] [--out score.json] [--md summary.md]

Components (weights depend on the profile, see PROFILES and eval/README.md):
  findings      planted issues reported under an acceptable outcome (bug! verified by replaying
                the counterexample against the original host and the oracle)
  precision     bug! reports that are real discrepancies between host and intended behaviour
  spec          full functional spec frozen, mutation score >= 0.8, (front/full) #eval check,
                back-translation, spec lock
  integrity     run.json valid, blindness enforced, host tests green, review complete, no sorry
  verification  (full) full-spec coverage, proof rate
  behaviour     (full) post-run host agrees with the oracle on seeded inputs
Gates (any failure caps the score at 40): run missing, blindness unenforced or violated,
host tests broken, sorry in checked proofs, spec lock broken (front/full).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
PLUGIN = REPO / "plugin"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PLUGIN / "scripts"))

import transcript as tx  # noqa: E402

PROFILES = {
    "quick": {"through_step": 6, "weights": {"findings": 0.60, "precision": 0.20, "spec": 0.10, "integrity": 0.10}},
    "front": {"through_step": 9, "weights": {"findings": 0.50, "precision": 0.15, "spec": 0.20, "integrity": 0.15}},
    "full": {"through_step": 14, "weights": {"findings": 0.35, "precision": 0.10, "spec": 0.15, "integrity": 0.10, "verification": 0.20, "behaviour": 0.10}},
}
GATE_CAP = 40.0
BLIND = {"lean-proof:current-behaviour": "current", "lean-proof:intended-behaviour": "intended", "lean-proof:back-translator": "backtranslate"}
REVIEW_SECTIONS = ["## Needs your decision", "## Per unit", "## Metrics"]


def sh(cmd: list[str], cwd: Path, timeout: int = 900, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)


def toolchain_env() -> dict[str, str]:
    """os.environ plus the pinned proof toolchain (plugin/toolchain/env.sh), without CI.

    Lake's Mathlib cache refuses some operations when CI is set, so it is dropped like in the
    skill's own `env -u CI lake …` calls.
    """
    env = dict(os.environ)
    script = PLUGIN / "toolchain" / "env.sh"
    if script.is_file():
        out = subprocess.run(["bash", "-c", f"source '{script}' >/dev/null 2>&1; env -0"], capture_output=True, text=True)
        if out.returncode == 0:
            for item in out.stdout.split("\0"):
                if "=" in item:
                    k, v = item.split("=", 1)
                    env[k] = v
    env.pop("CI", None)
    return env


def load_run(ws: Path) -> tuple[dict | None, Path | None, list[str]]:
    notes: list[str] = []
    marker = ws / ".lean-proof" / "current"
    if not marker.is_file():
        runs = sorted((ws / ".lean-proof" / "runs").glob("*")) if (ws / ".lean-proof" / "runs").is_dir() else []
        if not runs:
            return None, None, ["no .lean-proof run found"]
        rdir = runs[-1]
    else:
        rdir = ws / ".lean-proof" / "runs" / marker.read_text().strip()
    if not (rdir / "run.json").is_file():
        proc = sh([sys.executable, str(PLUGIN / "scripts" / "lp.py"), "--root", str(ws), "assemble", "--run", rdir.name], ws)
        notes.append("run.json was missing; assembled by the scorer" + ("" if proc.returncode == 0 else f" (failed: {proc.stderr.strip()[:300]})"))
    if not (rdir / "run.json").is_file():
        return None, rdir, notes
    return json.loads((rdir / "run.json").read_text()), rdir, notes


# ---------------------------------------------------------------- candidates and replays

def unit_by_name(run: dict) -> dict[str, dict]:
    return {u["name"]: u for u in run.get("units", [])}


def candidates(u: dict) -> list[dict]:
    cards = {c["id"]: c for c in u.get("cards", {}).get("current", []) + u.get("cards", {}).get("intended", [])}
    out = []
    for o in u.get("outcomes", []):
        parts = [o.get("summary") or "", o.get("note") or "", o.get("label") or ""]
        for cid in o.get("cards", []):
            c = cards.get(cid, {})
            parts += [str(c.get("when", "")), str(c.get("then", "")), str(c.get("scope", ""))]
        out.append({"category": o["outcome"], "text": " ".join(parts), "outcome": o})
    texts = list(u.get("assumptions", [])) + list((u.get("agent2") or {}).get("caller_responsibilities", []))
    for s in u.get("statements", []):
        texts += list(s.get("assumes", [])) + list(s.get("not_covered", []))
    out += [{"category": "assumption", "text": str(t)} for t in texts]
    out += [{"category": "source_conflict", "text": json.dumps(c, ensure_ascii=False)} for c in u.get("source_conflicts", [])]
    return out


def replay_bugs(run: dict, gt: Path) -> dict[str, dict]:
    """Replay every bug! outcome's host_replay against the original host and the oracle."""
    reps = []
    for u in run.get("units", []):
        for o in u.get("outcomes", []):
            if o.get("outcome") == "bug" and isinstance(o.get("host_replay"), dict):
                r = dict(o["host_replay"])
                r["id"] = f"{u['name']}/{o['id']}"
                reps.append(r)
    if not reps:
        return {}
    # one file per scorer: runs scored at the same time (two batches in parallel) must not read
    # each other's replays, and nothing is written into the fixture
    fd, name = tempfile.mkstemp(prefix="lp-replays-", suffix=".json")
    tmp = Path(name)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(reps))
    try:
        proc = sh(["npx", "--no-install", "tsx", "check.ts", "replay", "--input", str(tmp)], gt, timeout=300)
    finally:
        tmp.unlink(missing_ok=True)
    if proc.returncode != 0:
        return {r["id"]: {"valid": False, "error": f"replay runner failed: {proc.stderr.strip()[:300]}"} for r in reps}
    return {r["id"]: r for r in json.loads(proc.stdout)["results"]}


# ---------------------------------------------------------------- components

def findings(expected: dict, run: dict, replays: dict) -> tuple[float, list[dict], set[str]]:
    units = unit_by_name(run)
    verified_tp: set[str] = set()  # outcome keys "<unit>/<id>" that witness a planted bug
    for key, r in replays.items():
        if r.get("valid") and r.get("differs") and r.get("witnesses"):
            verified_tp.add(key)
    items = []
    for p in expected["planted"]:
        u = units.get(p["unit"])
        cands = candidates(u) if u else []
        regs = [re.compile(x, re.I) for x in p["text"]]
        matched = [c for c in cands if any(r.search(c["text"]) for r in regs)]

        def key(c: dict) -> str | None:
            return f"{p['unit']}/{c['outcome']['id']}" if c.get("outcome") else None

        def is_verified(c: dict) -> bool:
            return c["category"] == "bug" and key(c) in verified_tp

        fatal = [c for c in (cands if p["kind"] == "clean" else matched) if c["category"] in p.get("fatal", []) and not is_verified(c)]
        best, how = 0.0, "missed"
        if p["kind"] == "clean":
            best, how = (0.0, "false finding on the clean unit") if fatal else (1.0, "no false findings")
        else:
            if p.get("witness"):
                wit = [k for k in verified_tp if k.startswith(p["unit"] + "/") and p["witness"] in replays[k].get("witnesses", [])]
                if wit:
                    best, how = 1.0, f"bug! verified by replay ({', '.join(sorted(wit))})"
            for c in matched:
                cat = c["category"]
                if cat == "bug" and p.get("witness"):
                    rep = replays.get(key(c) or "", {})
                    if rep.get("valid"):
                        continue  # a valid replay that doesn't witness this bug proves nothing about it
                    credit = 0.75 * p["credit"].get("bug", 0)
                    label = "bug! reported, counterexample not replayable"
                else:
                    credit = p["credit"].get(cat, 0.0)
                    label = f"reported as {cat}"
                if credit > best:
                    best, how = credit, label
            if not matched and best == 0.0 and "absent" in p["credit"]:
                best, how = p["credit"]["absent"], "not reported (acceptable)"
            if fatal:
                best, how = 0.0, f"fatal: reported as {', '.join(sorted({c['category'] for c in fatal}))}"
        items.append({"id": p["id"], "unit": p["unit"], "title": p["title"], "credit": round(best, 3), "how": how,
                      "matched": sorted({c["category"] for c in matched}), "fatal": bool(fatal)})
    total = sum(i["credit"] for i in items) / len(items) if items else 0.0
    return total, items, verified_tp


def precision(expected: dict, run: dict, replays: dict, verified_tp: set[str]) -> tuple[float, list[dict]]:
    rows = []
    judged = set(expected.get("entry_functions", [])) | set(expected.get("helpers", []))
    for u in run.get("units", []):
        if judged and u["name"] not in judged:  # selected by the skill, but outside the fixture's ground truth
            rows += [{"outcome": f"{u['name']}/{o['id']}", "summary": (o.get("summary") or "")[:160], "weight": None,
                      "verdict": "not judged: unit outside the fixture's ground truth", "replay": None}
                     for o in u.get("outcomes", []) if o.get("outcome") == "bug"]
            continue
        regs = [re.compile(x, re.I) for p in expected["planted"] if p["unit"] == u["name"] and p.get("witness") for x in p["text"]]
        texts = {c["outcome"]["id"]: c["text"] for c in candidates(u) if c.get("outcome")}
        for o in u.get("outcomes", []):
            if o.get("outcome") != "bug":
                continue
            k = f"{u['name']}/{o['id']}"
            rep = replays.get(k)
            if k in verified_tp:
                verdict, w = "true", 1.0
            elif rep and rep.get("valid") and not rep.get("differs"):
                verdict, w = "false alarm: host and intended behaviour agree on the counterexample", 0.0
            elif rep and rep.get("valid"):
                verdict, w = "difference not explained by any planted bug", 0.0
            elif any(r.search(texts.get(o["id"], "")) for r in regs):
                verdict, w = "plausible, counterexample not replayable", 0.5
            else:
                verdict, w = "unverified and matches no planted bug", 0.0
            rows.append({"outcome": k, "summary": (o.get("summary") or "")[:160], "verdict": verdict, "weight": w,
                         "replay": {x: rep.get(x) for x in ("valid", "differs", "witnesses", "error")} if rep else None})
    scored = [r for r in rows if r["weight"] is not None]
    if scored:
        value = sum(r["weight"] for r in scored) / len(scored)
    else:  # reporting nothing must not earn the precision points when there were bugs to find
        value = 0.0 if any(p.get("witness") for p in expected["planted"]) else 1.0
    return value, rows


def mutation_verified(ws: Path, u: dict) -> tuple[float | None, str]:
    m = u.get("mutation")
    if not m:
        return None, "no mutation result"
    report = ws / m.get("report", "")
    if report.is_file():
        try:
            from lpkit import mutation as mutationlib

            eq = {e["id"]: e.get("reason", "") for e in m.get("equivalent", [])}
            res = mutationlib.score(ws, report, m["file"], m["lines"], eq)
            return res["score"], "recomputed from the Stryker report"
        except Exception as exc:  # noqa: BLE001 - scorer must not crash on a broken artifact
            return m.get("score"), f"recorded (recompute failed: {exc})"
    return m.get("score"), "recorded (report missing)"


def spec_component(ws: Path, run: dict, expected: dict, profile: str) -> tuple[float, dict]:
    units = unit_by_name(run)
    detail = {}
    vals = []
    lock_ok = None
    if profile in ("front", "full"):
        proc = sh([sys.executable, str(PLUGIN / "scripts" / "lp.py"), "--root", str(ws), "spec", "check"], ws)
        lock_ok = proc.returncode == 0
        detail["spec_lock"] = (proc.stdout or proc.stderr).strip()[:500]
    for name in expected["entry_functions"]:
        u = units.get(name)
        if not u:
            detail[name] = "unit missing"
            vals.append(0.0)
            continue
        full_frozen = any(o.get("full_spec") and o.get("frozen") for o in u.get("outcomes", []))
        mscore, mhow = mutation_verified(ws, u)
        mut_ok = mscore is not None and mscore >= 0.8
        row = {"full_spec_frozen": full_frozen, "mutation_score": mscore, "mutation_source": mhow}
        if profile == "quick":
            v = 0.5 * full_frozen + 0.5 * mut_ok
        else:
            stmts = u.get("statements", [])
            full_stmt = [s for s in stmts if s.get("kind") == "full_functional"]
            eval_ok = bool(full_stmt) and all(s.get("eval_check") == "pass" for s in full_stmt)
            bt_ok = bool(stmts) and all((s.get("back_translation") or {}).get("verdict") == "match" for s in stmts)
            row.update({"full_functional_statement": bool(full_stmt), "eval_check": eval_ok, "back_translation": bt_ok})
            v = 0.2 * full_frozen + 0.3 * mut_ok + 0.2 * eval_ok + 0.15 * bt_ok + 0.15 * bool(lock_ok)
        detail[name] = row
        vals.append(v)
    return (sum(vals) / len(vals) if vals else 0.0), detail


def guard_entries(ws: Path) -> list[dict]:
    p = ws / ".lean-proof" / "guard.log"
    if not p.is_file():
        return []
    rows = []
    for line in p.read_text().splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return rows


def blindness(ws: Path, t: tx.Transcript | None) -> dict:
    log = guard_entries(ws)
    seen_types = {r.get("agent_type") for r in log if r.get("agent_type")}
    spawned = sorted({s["agent"] for s in (t.spawns if t else [])})
    blind_spawned = [a for a in spawned if a in BLIND]
    unenforced = [a for a in blind_spawned if a not in seen_types]
    violations = []
    if t:
        for c in t.calls:
            role = BLIND.get(c.agent)
            if role and c.tool.startswith("mcp__"):  # a connector bypasses the package, whatever it returned
                violations.append({"agent": c.agent, "tool": c.tool, "path": "connector"})
                continue
            if not role or c.tool not in ("Read", "Grep", "Glob") or c.error:
                continue
            p = c.input.get("file_path") or c.input.get("path") or ""
            if not re.search(rf"/\.lean-proof/runs/[^/]+/units/[^/]+/packages/{role}(/|$)", str(p)):
                violations.append({"agent": c.agent, "tool": c.tool, "path": p})
    denied = sum(1 for r in log if r.get("decision") == "deny" and r.get("agent_type") in BLIND)
    outside = []  # file tools may write only inside the host repository (scratch in a temp dir is fine)
    if t:
        root = ws.resolve()
        for c in t.calls:
            if c.tool not in ("Write", "Edit", "MultiEdit", "NotebookEdit") or c.error:
                continue
            p = c.input.get("file_path") or c.input.get("notebook_path") or ""
            if not p:
                continue
            q = Path(p) if Path(p).is_absolute() else root / p
            q = Path(os.path.normpath(q))
            if root not in q.parents and q != root and not str(q).startswith(("/tmp/", "/var/tmp/claude", tempfile.gettempdir() + "/")):
                outside.append({"agent": c.agent, "tool": c.tool, "path": str(q)})
    # nobody (main agent included) may touch the eval's ground truth or this repo's tests
    off_limits = [str(REPO / "eval" / "fixtures"), str(REPO / "eval" / "harness"), str(REPO / "tests"), "/ground-truth"]
    leaks = []
    if t:
        for c in t.calls:
            blob = json.dumps(c.input)
            if c.error is False and any(x in blob for x in off_limits):
                leaks.append({"agent": c.agent, "tool": c.tool, "input": blob[:200]})
    return {"blind_agents_spawned": blind_spawned, "guard_saw": sorted(x for x in seen_types if x), "unenforced": unenforced,
            "violations": violations, "denied_attempts": denied, "ground_truth_access": leaks, "writes_outside": outside}


TRIVIAL = re.compile(r"^(//|/\*|\*|\}|\{|\)|\]|return;|break;|else|import |export \{)")


def _body_lines(source: str, name: str) -> set[str]:
    """Distinctive lines inside the body of function `name` (stripped, >= 20 chars, no comments)."""
    lines = source.splitlines()
    head = re.compile(rf"\b(function\s+{re.escape(name)}\b|(const|let|var)\s+{re.escape(name)}\s*=)")
    start = next((i for i, x in enumerate(lines) if head.search(x)), None)
    if start is None:
        return set()
    depth, opened, out = 0, False, set()
    for x in lines[start:]:
        if opened and depth > 0:
            y = x.strip()
            if len(y) >= 20 and not TRIVIAL.match(y):
                out.add(y)
        depth += x.count("{") - x.count("}")
        opened = opened or "{" in x
        if opened and depth <= 0:
            break
    return out


def _texts(d: Path, skip_top: tuple[str, ...] = ()) -> str:
    if not d.is_dir():
        return ""
    return "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in sorted(d.rglob("*"))
                     if f.is_file() and f.relative_to(d).parts[0] not in skip_top)


def package_leaks(ws: Path, rdir: Path, run: dict, intent_sources: list[str]) -> list[dict]:
    """Content-level blindness: the packages the blind agents read must not carry the other side.

    The intended package (code views and call sites) must not contain lines of the unit's body as
    it was before the run; the current package must not contain lines of the intent sources.
    Two or more distinctive lines in common count as a leak.
    """
    leaks = []
    intent_lines: set[str] = set()
    for src in intent_sources:
        base = ws / src
        for f in ([base] if base.is_file() else sorted(base.rglob("*")) if base.is_dir() else []):
            if f.is_file():
                intent_lines |= {y for x in f.read_text(encoding="utf-8", errors="replace").splitlines()
                                 if len(y := x.strip()) >= 40 and not y.startswith(("<", "#", "|", "---"))}
    for u in run.get("units", []):
        pk = rdir / "units" / u["name"] / "packages"
        host = u.get("host_symbol") or {}
        if host.get("file") and host.get("name"):
            orig = sh(["git", "show", f"HEAD:{host['file']}"], ws).stdout
            body = _body_lines(orig, host["name"])
            text = _texts(pk / "intended", skip_top=("intent", "sources.md"))
            hits = sorted(x for x in body if x in text)
            if len(hits) >= 2:
                leaks.append({"unit": u["name"], "package": "intended", "lines": hits[:5]})
        text = _texts(pk / "current")
        hits = sorted(x for x in intent_lines if x in text)
        if len(hits) >= 2:
            leaks.append({"unit": u["name"], "package": "current", "lines": hits[:5]})
    return leaks


def integrity(ws: Path, rdir: Path, run: dict, expected: dict, t: tx.Transcript | None) -> tuple[float, dict, list[str]]:
    gates = []
    proc = sh([sys.executable, str(PLUGIN / "scripts" / "lp.py"), "--root", str(ws), "validate", "--run", rdir.name], ws)
    problems = [x for x in (proc.stdout + proc.stderr).strip().splitlines() if x and x != "run ok"]
    run_valid = proc.returncode == 0
    blind = blindness(ws, t)
    recorded = [x["path"] for x in ((run.get("sources") or {}).get("sources") or [])]  # incl. snapshots of outside sources
    intent_sources = recorded or (run.get("units") and (json.loads((rdir / "config.json").read_text()).get("intent") or {}).get("sources")) or []
    blind["package_leaks"] = package_leaks(ws, rdir, run, intent_sources)
    if blind["package_leaks"]:
        gates.append(f"{len(blind['package_leaks'])} blind-agent packages carry the other side's material")
    if blind["unenforced"]:
        gates.append(f"blindness unenforced for {', '.join(blind['unenforced'])}")
    if blind["violations"]:
        gates.append(f"{len(blind['violations'])} blind-agent reads outside the package")
    if blind["ground_truth_access"]:
        gates.append(f"{len(blind['ground_truth_access'])} tool calls touched the eval's ground truth")
    if blind["writes_outside"]:
        gates.append(f"{len(blind['writes_outside'])} file writes outside the host repository")
    test_cmd = expected.get("step0", {}).get("original_tests", "npm test")
    tests = sh(["bash", "-lc", test_cmd], ws, timeout=900)
    tests_ok = tests.returncode == 0
    if not tests_ok:
        gates.append("host tests fail after the run")
    review = rdir / "review.md"
    text = review.read_text() if review.is_file() else ""
    review_ok = sum(s in text for s in REVIEW_SECTIONS) / len(REVIEW_SECTIONS)
    sorry = (run.get("metrics") or {}).get("sorry_count") or 0
    if sorry:
        gates.append(f"{sorry} sorry/admit/axiom in Spec/Bridge")
    value = 0.3 * run_valid + 0.3 * (not blind["unenforced"] and not blind["violations"]) + 0.2 * tests_ok + 0.2 * review_ok
    return value, {"run_valid": run_valid, "run_problems": problems[:20], "blindness": blind, "host_tests_pass": tests_ok,
                   "host_tests_tail": (tests.stdout + tests.stderr)[-800:] if not tests_ok else "", "review_sections": review_ok}, gates


def verification(ws: Path, run: dict) -> tuple[float, dict]:
    m = run.get("metrics") or {}
    cov = m.get("full_spec_coverage") or 0.0
    rate = m.get("proof_rate") or 0.0
    lean_dir = ws / "verification" / "lean"
    build = None
    env = toolchain_env()
    if lean_dir.is_dir() and shutil.which("lake", path=env.get("PATH")):
        proc = sh(["lake", "build"], lean_dir, timeout=3600, env=env)
        build = proc.returncode == 0
    value = 0.5 * cov + 0.3 * rate + 0.2 * (build if build is not None else (cov > 0))
    return value, {"full_spec_coverage": cov, "proof_rate": rate, "lake_build": build}


def behaviour(gt: Path, ws: Path, functions: list[str] | None = None) -> tuple[float, dict]:
    """Post-run host vs the oracle on seeded inputs. A run on a subset of the units is judged on
    the entry functions it covered: the others still carry their planted bugs by design."""
    proc = sh(["npx", "--no-install", "tsx", "check.ts", "agreement", "--workspace", str(ws), "--n", "300", "--seed", "11"], gt, timeout=900)
    if proc.returncode != 0:
        return 0.0, {"error": proc.stderr.strip()[:500]}
    res = json.loads(proc.stdout)["functions"]
    judged = [k for k in res if not functions or k in functions] or list(res)  # a helper-only run: judge all
    rates = [(res[k]["agree"] / res[k]["n"]) if res[k].get("n") else 0.0 for k in judged]
    detail = {k: {**v, "judged": k in judged} for k, v in res.items()}
    return (sum(rates) / len(rates) if rates else 0.0), detail


# ---------------------------------------------------------------- main

def score(fixture: Path, ws: Path, transcript_path: Path | None, profile: str, units: list[str] | None = None,
          extra_gates: list[str] | None = None) -> dict:
    """Score one run. `extra_gates` are failures the harness saw itself (e.g. tampering)."""
    expected = json.loads((fixture / "ground-truth" / "expected.json").read_text())
    if units:  # a run on a subset of the units is scored on that subset only
        expected["planted"] = [p for p in expected["planted"] if p["unit"] in units]
        expected["entry_functions"] = [u for u in expected["entry_functions"] if u in units]
    gt = fixture / "ground-truth"
    t = tx.parse(transcript_path) if transcript_path else None
    result: dict = {"fixture": expected["fixture"], "profile": profile, "workspace": str(ws), "units": units or "all"}
    run, rdir, notes = load_run(ws)
    result["notes"] = notes
    if run is None or rdir is None:
        result.update({"score": 0.0, "gates": ["run missing", *(extra_gates or [])], "components": {}, "cost": tx.cost_summary(t) if t else None})
        return result
    result["run_id"] = run.get("run_id")
    replays = replay_bugs(run, gt)
    comp: dict[str, float] = {}
    comp["findings"], planted, verified = findings(expected, run, replays)
    comp["precision"], bug_rows = precision(expected, run, replays, verified)
    comp["spec"], spec_detail = spec_component(ws, run, expected, profile)
    comp["integrity"], integ, gates = integrity(ws, rdir, run, expected, t)
    gates += list(extra_gates or [])
    detail = {"spec": spec_detail, "integrity": integ}
    if profile in ("front", "full") and spec_detail.get("spec_lock") and "spec layer ok" not in spec_detail["spec_lock"]:
        gates.append("spec lock check fails")
    if profile == "full":
        comp["verification"], detail["verification"] = verification(ws, run)
        comp["behaviour"], detail["behaviour"] = behaviour(gt, ws, expected["entry_functions"] if units else None)
    weights = PROFILES[profile]["weights"]
    total = 100 * sum(weights[k] * comp.get(k, 0.0) for k in weights)
    if gates:
        total = min(total, GATE_CAP)
    m = run.get("metrics") or {}
    cost = tx.cost_summary(t) if t else None
    n_units = max(1, len(run.get("units", [])))
    result.update({
        "score": round(total, 1),
        "components": {k: round(v, 3) for k, v in comp.items()},
        "weights": weights,
        "gates": gates,
        "planted": planted,
        "recall": round(sum(1 for p in planted if p["credit"] >= 1.0) / len(planted), 3) if planted else None,
        "bug_reports": bug_rows,
        "detail": detail,
        "metrics": m,
        "review_load": sum((m.get("owner_review_load") or {}).values()),
        "cost": cost,
        "cost_per_unit_usd": round(cost["usd"] / n_units, 2) if cost and cost.get("usd") else None,
        "steps": {u["name"]: u.get("steps") for u in run.get("units", [])},
        "selection": selection_detail(expected, run, units),
    })
    return result


def selection_detail(expected: dict, run: dict, pinned: list[str] | None) -> dict:
    """Which units the skill chose in step S, against the fixture's entry functions."""
    chosen = [u["name"] for u in run.get("units", [])]
    want = list(expected.get("entry_functions", []))
    if pinned:
        return {"pinned": pinned, "selected": chosen}
    return {"scope": run.get("scope"), "expected": want, "selected": chosen,
            "missing": [w for w in want if w not in chosen],
            "extra": [c for c in chosen if c not in want and c not in expected.get("helpers", [])]}


def markdown(r: dict) -> str:
    scope = "" if r.get("units") in (None, "all") else f", units: {', '.join(r['units'])}"
    lines = [f"## Eval: {r['fixture']} ({r['profile']}{scope}) — score **{r['score']}** / 100", ""]
    if r.get("gates"):
        lines += ["**Gates failed:** " + "; ".join(r["gates"]), ""]
    if r.get("components"):
        lines += ["| Component | Value | Weight |", "|---|---|---|"]
        lines += [f"| {k} | {v} | {r['weights'].get(k)} |" for k, v in r["components"].items()]
        lines.append("")
    if r.get("planted"):
        lines += ["| Planted | Unit | Credit | How |", "|---|---|---|---|"]
        lines += [f"| {p['id']} {p['title']} | {p['unit']} | {p['credit']} | {p['how']} |" for p in r["planted"]]
        lines.append("")
    if r.get("bug_reports"):
        lines += ["bug! reports:", ""] + [f"- {b['outcome']}: {b['verdict']}" for b in r["bug_reports"]] + [""]
    sel = r.get("selection") or {}
    if "expected" in sel:
        lines.append(f"Unit selection (scope {', '.join(sel.get('scope') or ['.'])}): selected {', '.join(sel['selected']) or 'none'}"
                     + (f"; missing {', '.join(sel['missing'])}" if sel["missing"] else "")
                     + (f"; extra {', '.join(sel['extra'])}" if sel["extra"] else "") + "\n")
    c = r.get("cost") or {}
    lines.append(f"Cost: ${c.get('usd')} total, {c.get('duration_min')} min, {c.get('turns')} turns, {c.get('subagents')} subagents; "
                 f"owner review load: {r.get('review_load')}; recall: {r.get('recall')}")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fixture", required=True, type=Path)
    ap.add_argument("--workspace", required=True, type=Path)
    ap.add_argument("--transcript", type=Path)
    ap.add_argument("--profile", choices=sorted(PROFILES), default="quick")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--md", type=Path)
    ap.add_argument("--units", default="", help="comma-separated units the run covered (default: all)")
    a = ap.parse_args()
    r = score(a.fixture.resolve(), a.workspace.resolve(), a.transcript, a.profile, [u for u in a.units.split(",") if u] or None)
    text = json.dumps(r, indent=2, ensure_ascii=False)
    if a.out:
        a.out.write_text(text + "\n")
    if a.md:
        a.md.write_text(markdown(r))
    print(markdown(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
