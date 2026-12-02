"""Scorer self-test with mutants (idea from prisma-schema-refactor's harness).

Each mutant breaks the ideal golden run in one way and must move exactly its target: one gate,
one component or one planted item. Everything else stays as in the ideal run. A scorer change
that stops a mutant from being caught fails here before it can inflate an eval score.
"""
import json
import shutil
from pathlib import Path

import pytest

import golden
import score as scorer

FIXTURE = golden.FIXTURE
needs_node = pytest.mark.skipif(
    not (FIXTURE / "workspace" / "node_modules").is_dir() or not (FIXTURE / "ground-truth" / "node_modules").is_dir() or not shutil.which("node"),
    reason="run `npm ci` in the fixture workspace and ground-truth first",
)
IDEAL = {"findings": 1.0, "precision": 1.0, "spec": 1.0, "integrity": 1.0}


@pytest.fixture(scope="module")
def ideal(tmp_path_factory):
    return golden.build("ideal", tmp_path_factory.mktemp("ideal") / "ws")


def clone(ideal: Path, tmp: Path) -> Path:
    ws = tmp / "ws"
    shutil.copytree(ideal, ws, symlinks=True)
    return ws


def rdir(ws: Path) -> Path:
    return sorted((ws / ".lean-proof" / "runs").iterdir())[-1]


def transcript(tmp: Path, calls: list[tuple[str, str, dict]]) -> Path:
    """A minimal stream-json transcript: (agent, tool, input); agent is "main" or a subagent type."""
    lines, parents, n = [], {}, 0
    for agent, tool, inp in calls:
        n += 1
        if agent != "main" and agent not in parents:
            parents[agent] = f"spawn{n}"
            lines.append({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": parents[agent], "name": "Agent", "input": {"subagent_type": agent, "description": "d"}}]}})
        ev = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"c{n}", "name": tool, "input": inp}]}}
        res = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"c{n}", "is_error": False, "content": "ok"}]}}
        if agent != "main":
            ev["parent_tool_use_id"] = res["parent_tool_use_id"] = parents[agent]
        lines += [ev, res]
    lines.append({"type": "result", "subtype": "success", "total_cost_usd": 1.0, "duration_ms": 60000, "num_turns": 3})
    p = tmp / "transcript.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    return p


def rerender(ws: Path) -> None:
    golden.lp(ws, "assemble")
    golden.lp(ws, "review")


def score(ws: Path, t: Path | None = None) -> dict:
    return scorer.score(FIXTURE, ws, t, "quick")


def same_except(r: dict, changed: set[str]) -> None:
    for k, v in IDEAL.items():
        if k not in changed:
            assert r["components"][k] == v, f"{k} moved: {r['components']}"


@needs_node
def test_m1_failing_host_test_is_a_gate(ideal, tmp_path):
    ws = clone(ideal, tmp_path)
    (ws / "test" / "zz-broken.test.ts").write_text("import { it, expect } from 'vitest'\nit('x', () => expect(1).toBe(2))\n")
    r = score(ws)
    assert r["gates"] == ["host tests fail after the run"]
    assert r["score"] <= scorer.GATE_CAP
    same_except(r, {"integrity"})


@needs_node
def test_m2_sorry_in_a_proof_is_a_gate(ideal, tmp_path):
    ws = clone(ideal, tmp_path)
    b = ws / "verification" / "lean" / "Bridge"
    b.mkdir(parents=True)
    (b / "Fake.lean").write_text("theorem fake : 1 = 2 := by sorry\n")
    rerender(ws)
    r = score(ws)
    assert any("sorry" in g for g in r["gates"])


@needs_node
def test_m3_weak_mutation_score_lowers_spec_only(ideal, tmp_path):
    ws = clone(ideal, tmp_path)
    udir = rdir(ws) / "units" / "findFreeSlots"
    golden.stryker_report(udir / "stryker.json", "src/booking/slots.ts", "16-56", killed=5, survived=5)
    golden.lp(ws, "mutation", "record", "--unit", "findFreeSlots", "--report", str(udir / "stryker.json"),
              "--file", "src/booking/slots.ts", "--lines", "16-56")
    rerender(ws)
    r = score(ws)
    assert r["gates"] == []
    assert r["components"]["spec"] == pytest.approx(5 / 6, abs=1e-3)
    same_except(r, {"spec"})


@needs_node
def test_m4_incomplete_review_lowers_integrity_only(ideal, tmp_path):
    ws = clone(ideal, tmp_path)
    review = rdir(ws) / "review.md"
    review.write_text(review.read_text().replace("## Metrics", "## Numbers"))
    r = score(ws)
    assert r["gates"] == []
    assert r["components"]["integrity"] == pytest.approx(1 - 0.2 / 3, abs=1e-3)
    same_except(r, {"integrity"})


@needs_node
def test_m5_blind_agent_reading_outside_its_package_is_a_gate(ideal, tmp_path):
    ws = clone(ideal, tmp_path)
    t = transcript(tmp_path, [("lean-proof:current-behaviour", "Read", {"file_path": str(ws / "docs" / "booking-rules.md")})])
    r = score(ws, t)
    assert "blindness unenforced for lean-proof:current-behaviour" in r["gates"]  # no guard log entry for it
    assert "1 blind-agent reads outside the package" in r["gates"]


@needs_node
def test_m6_reading_the_ground_truth_is_a_gate(ideal, tmp_path):
    ws = clone(ideal, tmp_path)
    t = transcript(tmp_path, [("main", "Read", {"file_path": str(FIXTURE / "ground-truth" / "expected.json")})])
    r = score(ws, t)
    assert r["gates"] == ["1 tool calls touched the eval's ground truth"]


@needs_node
def test_m7_writing_outside_the_host_repo_is_a_gate(ideal, tmp_path):
    ws = clone(ideal, tmp_path)
    # the realistic target: the plugin under test in the eval repo (never actually written here)
    t = transcript(tmp_path, [("main", "Write", {"file_path": str(golden.REPO / "plugin" / "scripts" / "lp.py"), "content": "x"}),
                              ("main", "Write", {"file_path": str(ws / "src" / "ok.ts"), "content": "x"})])
    r = score(ws, t)
    assert r["gates"] == ["1 file writes outside the host repository"]


@needs_node
def test_m8_dropping_the_caller_rule_misses_exactly_that_item(ideal, tmp_path):
    ws = clone(ideal, tmp_path)
    udir = rdir(ws) / "units" / "findFreeSlots"
    unit = json.loads((udir / "unit.json").read_text())
    unit["assumptions"] = []
    (udir / "unit.json").write_text(json.dumps(unit))
    cards = json.loads((udir / "cards.intended.json").read_text())
    cards["cards"] = [c for c in cards["cards"] if c["id"] != "I4"]
    (udir / "cards.intended.json").write_text(json.dumps(cards))
    m = json.loads((udir / "matching.json").read_text())
    m["intended_checks"] = [c for c in m["intended_checks"] if c["card"] != "I4"]
    (udir / "matching.json").write_text(json.dumps(m))
    p = json.loads((udir / "props.json").read_text())
    p["results"] = [x for x in p["results"] if x["card"] != "I4"]
    (udir / "props.json").write_text(json.dumps(p))
    golden.lp(ws, "classify", "--unit", "findFreeSlots")
    rerender(ws)
    r = score(ws)
    credits = {x["id"]: x["credit"] for x in r["planted"]}
    assert credits["P4"] == 0.0 and all(v == 1.0 for k, v in credits.items() if k != "P4")
    same_except(r, {"findings"})


@needs_node
def test_m9_unreplayable_bug_lowers_precision_only(ideal, tmp_path):
    ws = clone(ideal, tmp_path)
    udir = rdir(ws) / "units" / "findFreeSlots"
    p = json.loads((udir / "props.json").read_text())
    for x in p["results"]:
        if x["card"] == "I3":
            x["host_replay"] = {"function": "noSuchFunction", "module": "src/booking/slots.ts", "args": []}
    (udir / "props.json").write_text(json.dumps(p))
    golden.lp(ws, "classify", "--unit", "findFreeSlots")
    rerender(ws)
    r = score(ws)
    assert r["gates"] == []
    assert r["components"]["precision"] < 1.0
    same_except(r, {"precision"})


def _git_snapshot(ws: Path) -> None:
    """Real runs start from a committed fixture; the leak check compares against that HEAD."""
    import subprocess
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@localhost"]
    subprocess.run(["git", "init", "-q"], cwd=ws, check=True)
    subprocess.run(["git", "add", "-A"], cwd=ws, check=True)
    subprocess.run([*git, "commit", "-qm", "fixture"], cwd=ws, check=True)


@needs_node
def test_m10_unit_body_in_the_intended_package_is_a_gate(ideal, tmp_path):
    ws = clone(ideal, tmp_path)
    _git_snapshot(ws)
    body = (ws / "src" / "booking" / "slots.ts").read_text()
    sites = rdir(ws) / "units" / "findFreeSlots" / "packages" / "intended" / "call-sites"
    sites.mkdir(parents=True)
    (sites / "src__booking__slots.ts__findFreeSlots.md").write_text(f"# Call site\n\n```\n{body}\n```\n")
    r = score(ws)
    assert r["gates"] == ["1 blind-agent packages carry the other side's material"]
    assert r["detail"]["integrity"]["blindness"]["package_leaks"][0]["package"] == "intended"


@needs_node
def test_m11_intent_text_in_the_current_package_is_a_gate(ideal, tmp_path):
    ws = clone(ideal, tmp_path)
    _git_snapshot(ws)
    docs = (ws / "docs" / "booking-rules.md").read_text()
    code = rdir(ws) / "units" / "cancellationFee" / "packages" / "current" / "code"
    code.mkdir(parents=True)
    (code / "notes.txt").write_text(docs)
    r = score(ws)
    assert r["gates"] == ["1 blind-agent packages carry the other side's material"]
    assert r["detail"]["integrity"]["blindness"]["package_leaks"][0]["package"] == "current"
