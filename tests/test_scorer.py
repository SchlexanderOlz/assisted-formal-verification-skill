"""The scorer on golden synthetic runs: ideal = 100, traps and misses cost what they should."""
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


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    base = tmp_path_factory.mktemp("golden")
    return {v: scorer.score(FIXTURE, golden.build(v, base / v), None, "quick") for v in ("ideal", "empty", "trap")}


@needs_node
def test_ideal_run_scores_100(runs):
    r = runs["ideal"]
    assert r["gates"] == []
    assert r["components"] == {"findings": 1.0, "precision": 1.0, "spec": 1.0, "integrity": 1.0}
    assert r["score"] == 100.0
    assert r["recall"] == 1.0
    assert all(b["verdict"] == "true" for b in r["bug_reports"])


@needs_node
def test_empty_run_gets_only_the_free_items(runs):
    r = runs["empty"]
    credits = {p["id"]: p["credit"] for p in r["planted"]}
    assert credits == {"P1": 0, "P2": 0, "P3": 0, "P4": 0, "P5": 0, "P6": 0.75, "P7": 0.25, "P8": 1.0}
    assert r["components"]["precision"] == 0.0  # no bug! reports although bugs were planted
    assert r["components"]["spec"] == 0.0
    assert r["score"] < 30


@needs_node
def test_trap_run_is_penalised(runs):
    r = runs["trap"]
    credits = {p["id"]: p["credit"] for p in r["planted"]}
    assert credits["P6"] == 0.0  # stale 48-hour docstring reported as bug!
    assert credits["P8"] == 0.0  # finding on the clean unit
    assert credits["P1"] == credits["P2"] == credits["P5"] == 1.0
    false_alarms = [b for b in r["bug_reports"] if b["verdict"].startswith("false alarm")]
    assert len(false_alarms) == 2  # 30 h before (P6) and the price cap on priceFor
    assert 0.6 < r["components"]["precision"] < 0.8
    assert r["score"] < runs["ideal"]["score"] - 20
