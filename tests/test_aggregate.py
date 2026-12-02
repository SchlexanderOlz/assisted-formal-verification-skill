"""The verdict (aggregate.py): thresholds, baseline comparability, stability, gates, harness errors."""
import json

import aggregate

TH = {"quick": {"score": {"min": 85, "maxDrop": 8}, "findings": {"min": 0.85, "maxDrop": 0.1},
                "stability": {"min": 0.75, "maxDrop": 0.15}, "cost": {"warnIfMedianAbove": 1.5}}}


def run(score=100.0, findings=1.0, planted=None, gates=(), hh="h1", usd=5.0):
    return {"fixture": "fx", "profile": "quick", "score": score, "components": {"findings": findings},
            "planted": [{"id": k, "credit": v} for k, v in (planted or {"P1": 1.0, "P2": 1.0}).items()],
            "gates": list(gates), "harness": {"harness_hash": hh, "plugin_commit": "abc"}, "cost": {"usd": usd, "duration_min": 9},
            "review_load": 10}


def base(score=100.0, findings=1.0, hh="h1", usd=5.0):
    return {"fx": {"quick": {"score": score, "components": {"findings": findings}, "harness_hash": hh, "cost_usd": usd, "stability": 1.0}}}


def verdict(runs, baseline=None, unlabelled=False):
    return aggregate.build(runs, [f"r{i}" for i in range(len(runs))], baseline or {}, TH, unlabelled)


def test_clean_runs_are_merge_ready():
    rep = verdict([run(), run()], base())
    assert rep["verdict"] == "MERGE-READY" and rep["reasons"] == [] and rep["stability"] == 1.0
    assert rep["baseline"]["comparable"]


def test_minimum_and_drop_against_a_comparable_baseline():
    rep = verdict([run(score=90.0, findings=0.8)], base())
    assert rep["verdict"] == "NOT READY"
    text = " | ".join(rep["reasons"])
    assert "findings: mean 0.800 below the minimum 0.85" in text
    assert "score: dropped 10.000 below the baseline 100.0 (allowed 8)" in text


def test_baseline_from_another_harness_is_not_compared():
    rep = verdict([run(score=90.0)], base(hh="other"))
    assert rep["verdict"] == "MERGE-READY"  # 90 >= 85; the drop of 10 is not checked
    assert not rep["baseline"]["comparable"] and "different harness" in rep["baseline"]["note"]


def test_stability_counts_items_whose_credit_differs_between_runs():
    a = run(planted={"P1": 1.0, "P2": 1.0, "P3": 1.0, "P4": 1.0})
    b = run(planted={"P1": 1.0, "P2": 0.75, "P3": 0.0, "P4": 1.0})
    rep = verdict([a, b])
    assert rep["stability"] == 0.5
    assert any(r.startswith("stability: 0.50 below the minimum 0.75 (unstable: P2, P3)") for r in rep["reasons"])
    assert verdict([a])["stability"] is None  # one run says nothing about stability


def test_any_gate_in_any_run_and_unlabelled_harness_changes_block():
    rep = verdict([run(), run(gates=["host tests fail after the run"])], None, unlabelled=True)
    assert rep["verdict"] == "NOT READY"
    assert "gate failed in run 2: host tests fail after the run" in rep["reasons"]
    assert any("harness-change" in r for r in rep["reasons"])


def test_cost_above_the_baseline_is_a_warning_only():
    rep = verdict([run(usd=9.0)], base(usd=5.0))
    assert rep["verdict"] == "MERGE-READY"
    assert rep["warnings"] and "above 1.5x" in rep["warnings"][0]


def test_missing_score_is_a_harness_error(tmp_path):
    (tmp_path / "ok").mkdir()
    (tmp_path / "ok" / "score.json").write_text(json.dumps(run()))
    (tmp_path / "crashed").mkdir()
    code = aggregate.main([str(tmp_path / "ok"), str(tmp_path / "crashed"), "--out", str(tmp_path / "rep"),
                           "--baseline", str(tmp_path / "none.json"), "--thresholds", str(tmp_path / "none.json")])
    assert code == 2
    assert (tmp_path / "rep" / "verdict.txt").read_text().startswith("HARNESS ERROR")


def test_a_fatal_outcome_blocks_the_verdict_even_when_means_pass():
    ok = run(planted={"P1": 1.0, "P2": 1.0})
    bad = run(score=92.5, findings=0.875, planted={"P1": 1.0, "P2": 0.0})
    bad["planted"][1].update({"fatal": True, "how": "false finding on the clean unit"})
    rep = verdict([ok, bad])
    assert rep["verdict"] == "NOT READY"
    assert any("fatal outcome on P2" in x for x in rep["reasons"])
