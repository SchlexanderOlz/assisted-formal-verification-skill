"""Spec-layer hashing, freeze/check, stamps and the sorry scan."""
import pytest
from lpkit import spec
from lpkit.common import LpError, load_config

DEFS = """namespace Spec.Fees

def fee (price : Nat) (minutesBefore : Int) : Nat :=
  if minutesBefore < 120 then price
  else if minutesBefore < 1440 then (price + 1) / 2
  else 0

def unrelated : Nat := 3

end Spec.Fees
"""

STMTS = """import Spec.Fees.Defs
namespace Spec.Fees

def fee_full_spec : Prop :=
  ∀ (p : Nat) (m : Int), fee p m ≤ p

def other_stmt : Prop := unrelated = 3

end Spec.Fees
"""


@pytest.fixture
def project(tmp_path):
    base = tmp_path / "verification" / "lean" / "Spec" / "Fees"
    base.mkdir(parents=True)
    (base / "Defs.lean").write_text(DEFS)
    (base / "Statements.lean").write_text(STMTS)
    (tmp_path / ".lean-proof").mkdir()
    return tmp_path, load_config(tmp_path)


def test_statements_and_dependencies(project):
    root, cfg = project
    got = spec.compute(root, cfg)
    assert set(got) == {"Spec.Fees.fee_full_spec", "Spec.Fees.other_stmt"}
    assert got["Spec.Fees.fee_full_spec"]["deps"] == ["Spec.Fees.fee"]


def test_hash_ignores_comments_and_whitespace_but_not_definitions(project):
    root, cfg = project
    before = spec.compute(root, cfg)
    d = root / "verification/lean/Spec/Fees/Defs.lean"
    d.write_text(DEFS.replace("def fee", "-- a comment\ndef fee").replace("then price", "then   price"))
    assert spec.compute(root, cfg) == before
    d.write_text(DEFS.replace("< 1440", "<= 1440"))
    after = spec.compute(root, cfg)
    assert after["Spec.Fees.fee_full_spec"]["hash"] != before["Spec.Fees.fee_full_spec"]["hash"]
    assert after["Spec.Fees.other_stmt"]["hash"] == before["Spec.Fees.other_stmt"]["hash"]


def test_freeze_needs_unlock_and_check_detects_drift_and_stamps(project):
    root, cfg = project
    with pytest.raises(LpError):
        spec.freeze(root, cfg)
    spec.unlock(root, "r1", "initial run")
    spec.freeze(root, cfg)
    problems = spec.check(root, cfg)
    assert any("doc comment without" in p for p in problems)
    for name in ("Spec.Fees.fee_full_spec", "Spec.Fees.other_stmt"):
        spec.stamp(root, cfg, name, "Plain words.\nSecond line.")
    assert spec.check(root, cfg) == []
    # stamping twice replaces the old comment instead of stacking
    spec.stamp(root, cfg, "Spec.Fees.fee_full_spec", "Plain words again.")
    text = (root / "verification/lean/Spec/Fees/Statements.lean").read_text()
    assert text.count("spec-hash:") == 2
    assert spec.check(root, cfg) == []
    d = root / "verification/lean/Spec/Fees/Defs.lean"
    d.write_text(DEFS.replace("< 120", "<= 120"))
    problems = spec.check(root, cfg)
    assert any("changed since it was frozen" in p for p in problems)
    assert any("stale" in p for p in problems)


def test_eval_and_open_lines_are_not_part_of_a_definition(project):
    root, cfg = project
    before = spec.compute(root, cfg)
    d = root / "verification/lean/Spec/Fees/Defs.lean"
    d.write_text(DEFS.replace("def unrelated : Nat := 3", "#eval fee 100 1440  -- 0\nopen Nat in\n#check fee\n\ndef unrelated : Nat := 3"))
    assert spec.compute(root, cfg) == before


def test_imports_opens_and_open_in_change_the_hash(project):
    root, cfg = project
    before = spec.compute(root, cfg)["Spec.Fees.fee_full_spec"]["hash"]
    st = root / "verification/lean/Spec/Fees/Statements.lean"
    st.write_text(STMTS.replace("import Spec.Fees.Defs", "import Spec.Fees.Defs\nopen Nat"))
    with_open = spec.compute(root, cfg)["Spec.Fees.fee_full_spec"]["hash"]
    assert with_open != before
    st.write_text(STMTS.replace("def fee_full_spec", "open Int in\ndef fee_full_spec"))
    got = spec.compute(root, cfg)
    assert got["Spec.Fees.fee_full_spec"]["hash"] not in (before, with_open)
    assert "Spec.Fees.fee_full_spec" in got  # the `open … in` line did not hide the declaration


def test_sorry_and_variable_are_rejected(project):
    root, cfg = project
    d = root / "verification/lean/Spec/Fees/Defs.lean"
    d.write_text(DEFS.replace("def unrelated : Nat := 3", "variable (n : Nat)\ndef unrelated : Nat := 3"))
    with pytest.raises(LpError):
        spec.compute(root, cfg)
    bridge = root / "verification/lean/Bridge"
    bridge.mkdir(parents=True)
    (bridge / "Fees.lean").write_text("theorem t : True := by\n  sorry -- todo\n-- sorry in a comment is fine\n")
    hits = spec.sorry_report(root, cfg)
    assert len(hits) == 1 and "Bridge/Fees.lean:2" in hits[0]


def test_backtranslate_package_has_no_doc_comments(project, tmp_path):
    root, cfg = project
    spec.unlock(root, "r1", "x")
    spec.stamp(root, cfg, "Spec.Fees.fee_full_spec", "INTENT TEXT that must not leak")
    dest = tmp_path / "pkg"
    files = spec.backtranslate_package(root, cfg, "Spec.Fees.fee_full_spec", dest)
    assert files == ["statement.lean", "defs/Defs.lean"]
    assert "INTENT TEXT" not in (dest / "statement.lean").read_text()
    assert "unrelated" not in (dest / "defs" / "Defs.lean").read_text()
