"""Step 8 checks that the proofs' precondition covers every host input; step 12 that the binding
rejects the rest; `lp assemble`/`validate`/`review` report what Lean's axiom check found."""
import json

import pytest
from lpkit import axioms, evalcheck, review, runs
from lpkit.common import LpError, load_config

EXPECTED = [{"i": 0, "input": {"p": 10}, "expected": 10, "region": None},
            {"i": 1, "input": {"p": 2_000_000_000}, "expected": 7, "region": None}]


def lines(*rows):
    return "\n".join(json.dumps(r) for r in rows)


def test_every_host_input_must_lie_inside_valid_input():
    ok = evalcheck.compare(EXPECTED, lines({"i": 0, "valid": True, "out": 10}, {"i": 1, "valid": True, "out": 7}))
    assert ok["pass"] and ok["outside_count"] == 0
    narrow = evalcheck.compare(EXPECTED, lines({"i": 0, "valid": True, "out": 10}, {"i": 1, "valid": False, "out": 7}))
    assert not narrow["pass"] and narrow["outside_precondition"] == [{"i": 1, "input": {"p": 2_000_000_000}}]
    assert narrow["mismatch_count"] == 0  # the value is right, but the proof would say nothing about it


def test_valid_is_required_for_entry_functions_only():
    old = lines({"i": 0, "out": 10}, {"i": 1, "out": 7})
    res = evalcheck.compare(EXPECTED, old)
    assert not res["pass"] and res["valid_missing_count"] == 2
    assert evalcheck.compare(EXPECTED, old, require_valid=False)["pass"]
    text = evalcheck.compare(EXPECTED, lines({"i": 0, "valid": "true", "out": 10}, {"i": 1, "valid": True, "out": 7}))
    assert text["valid_missing"] == [0]  # a string is not a verdict


DEFS = """namespace Spec.Fees

def maxPrice : Nat := 1000000000

def validInput (price : Nat) : Prop := price ≤ maxPrice

def fee (price : Nat) : Nat := price / 2

end Spec.Fees
"""

STMTS = """import Spec.Fees.Defs
namespace Spec.Fees

def fee_full_spec : Prop :=
  ∀ (p : Nat), validInput p → fee p ≤ p

def fee_narrow_full_spec : Prop :=
  ∀ (p : Nat), p ≤ 1000 → fee p ≤ p

end Spec.Fees
"""


@pytest.fixture
def unit(tmp_path):
    base = tmp_path / "verification" / "lean" / "Spec" / "Fees"
    base.mkdir(parents=True)
    (base / "Defs.lean").write_text(DEFS)
    (base / "Statements.lean").write_text(STMTS)
    udir = tmp_path / ".lean-proof" / "runs" / "r1" / "units" / "fees"
    udir.mkdir(parents=True)
    lean_file = udir / "EvalCheck.lean"
    lean_file.write_text("-- uses validInput\n#eval decide (validInput 3)\n")
    return tmp_path, load_config(tmp_path), udir, lean_file


def test_full_spec_must_take_its_precondition_from_valid_input(unit):
    root, cfg, udir, lean_file = unit
    (udir / "statements.json").write_text(json.dumps([{"name": "Spec.Fees.fee_full_spec", "kind": "full_functional", "cards": []}]))
    assert evalcheck.precondition_link(root, cfg, udir, lean_file) == []
    (udir / "statements.json").write_text(json.dumps([{"name": "Spec.Fees.fee_narrow_full_spec", "kind": "full_functional", "cards": []}]))
    assert "must be the unit's `validInput`" in evalcheck.precondition_link(root, cfg, udir, lean_file)[0]
    lean_file.write_text("-- validInput only in a comment\n#eval 1\n")
    (udir / "statements.json").write_text(json.dumps([{"name": "Spec.Fees.fee_full_spec", "kind": "full_functional", "cards": []}]))
    assert evalcheck.precondition_link(root, cfg, udir, lean_file) == [
        'EvalCheck.lean: print "valid" for every input with the same `validInput` the full spec uses']
    (udir / "statements.json").write_text("[]")
    assert "no full_functional statement" in evalcheck.precondition_link(root, cfg, udir, lean_file)[0]


def test_step_12_record_needs_every_out_of_range_input_rejected():
    base = {"crate": "c", "function": "f", "scoped_comparison": {"inputs": 1000, "differences": 0}}
    with pytest.raises(LpError, match="out_of_range"):
        runs.check_port(base)
    with pytest.raises(LpError, match="accepted 2 of 14"):
        runs.check_port({**base, "out_of_range": {"inputs": 14, "rejected": 12}})
    assert runs.check_port({**base, "out_of_range": {"inputs": 14, "rejected": 14}})["out_of_range"]["rejected"] == 14
    assert runs.check_port({"crate": "c"}) == {"crate": "c"}  # before step 12


def _run(tmp_path, claims_ok):
    lean = tmp_path / "lean"
    (lean / "Bridge").mkdir(parents=True)
    (lean / "Bridge" / "Fees.lean").write_text("theorem t : True := trivial\n")
    rdir = tmp_path / "run"
    rdir.mkdir()
    claim = {"unit": "fees", "statement": "Spec.Fees.fee_full_spec", "theorem": "Bridge.Fees.fee_full_spec_holds", "ok": claims_ok}
    if not claims_ok:
        claim["why"] = "depends on sorryAx"
    (rdir / "axioms.json").write_text(json.dumps({"pass": claims_ok, "standard_axioms": list(axioms.STANDARD), "theorems": 3,
                                                  "extra_axioms": [], "claims": [claim], "sources_hash": axioms.sources_hash(lean)}))
    units = [{"name": "fees", "kind": "entry", "outcomes": [], "statements": [
        {"name": "Spec.Fees.fee_full_spec", "kind": "full_functional", "cards": [],
         "proof": {"status": "proven", "theorem": "Bridge.Fees.fee_full_spec_holds"}}]}]
    trust = runs.attach_axioms(rdir, units, lean)
    run = {"schema_version": 1, "run_id": "r1", "units": units, "metrics": {}, "axioms": trust}
    (rdir / "run.json").write_text(json.dumps(run))
    (rdir / "review.md").write_text("# x\n")
    return lean, rdir, run


def test_a_confirmed_proof_passes_validate_and_the_review_says_so(tmp_path):
    _, rdir, run = _run(tmp_path, True)
    assert run["units"][0]["statements"][0]["proof"]["axioms_ok"] is True
    assert runs.validate(rdir) == []
    assert "every proof rests only on Lean's three standard axioms" in review.axioms_line(run)


def test_a_refuted_proof_is_not_called_proven(tmp_path):
    _, rdir, run = _run(tmp_path, False)
    s = run["units"][0]["statements"][0]
    assert s["proof"]["axioms_ok"] is False and review._status(s) == "NOT proven (Lean's axiom check: depends on sorryAx)"
    assert any("Lean's axiom check says depends on sorryAx" in p for p in runs.validate(rdir))
    assert "**failed**" in review.axioms_line(run)


def test_a_check_older_than_the_proofs_confirms_nothing(tmp_path):
    lean, rdir, _ = _run(tmp_path, True)
    (lean / "Bridge" / "Fees.lean").write_text("theorem t : True := by trivial\n")
    units = [{"name": "fees", "kind": "entry", "outcomes": [], "statements": [
        {"name": "Spec.Fees.fee_full_spec", "kind": "full_functional", "cards": [], "proof": {"status": "proven", "theorem": "x"}}]}]
    trust = runs.attach_axioms(rdir, units, lean)
    assert trust["stale"] and units[0]["statements"][0]["proof"]["axioms_ok"] is None
    run = {"schema_version": 1, "run_id": "r1", "units": units, "metrics": {}, "axioms": trust}
    (rdir / "run.json").write_text(json.dumps(run))
    assert any("the Lean sources changed after the last check" in p for p in runs.validate(rdir))
    assert "not run on the current proofs" in review.axioms_line(run)
