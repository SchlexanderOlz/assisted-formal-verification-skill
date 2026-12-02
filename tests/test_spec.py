"""Spec-layer hashing, freeze/check, stamps and the sorry scan."""
import pytest
from lpkit import spec
from lpkit.common import LpError, load_config

DEFS = """namespace Spec.Billing.Fees

def fee (price : Nat) (minutesBefore : Int) : Nat :=
  if minutesBefore < 120 then price
  else if minutesBefore < 1440 then (price + 1) / 2
  else 0

def unrelated : Nat := 3

end Spec.Billing.Fees
"""

STMTS = """import Spec.Billing.Fees.Defs
namespace Spec.Billing.Fees

def fee_full_spec : Prop :=
  ∀ (p : Nat) (m : Int), fee p m ≤ p

def other_stmt : Prop := unrelated = 3

end Spec.Billing.Fees
"""


@pytest.fixture
def project(tmp_path):
    base = tmp_path / "verification" / "lean" / "Spec" / "Billing" / "Fees"
    base.mkdir(parents=True)
    (base / "Defs.lean").write_text(DEFS)
    (base / "Statements.lean").write_text(STMTS)
    (tmp_path / ".lean-proof").mkdir()
    return tmp_path, load_config(tmp_path)


def test_statements_and_dependencies(project):
    root, cfg = project
    got = spec.compute(root, cfg)
    assert set(got) == {"Spec.Billing.Fees.fee_full_spec", "Spec.Billing.Fees.other_stmt"}
    assert got["Spec.Billing.Fees.fee_full_spec"]["deps"] == ["Spec.Billing.Fees.fee"]


def test_hash_ignores_comments_and_whitespace_but_not_definitions(project):
    root, cfg = project
    before = spec.compute(root, cfg)
    d = root / "verification/lean/Spec/Billing/Fees/Defs.lean"
    d.write_text(DEFS.replace("def fee", "-- a comment\ndef fee").replace("then price", "then   price"))
    assert spec.compute(root, cfg) == before
    d.write_text(DEFS.replace("< 1440", "<= 1440"))
    after = spec.compute(root, cfg)
    assert after["Spec.Billing.Fees.fee_full_spec"]["hash"] != before["Spec.Billing.Fees.fee_full_spec"]["hash"]
    assert after["Spec.Billing.Fees.other_stmt"]["hash"] == before["Spec.Billing.Fees.other_stmt"]["hash"]


def test_freeze_needs_unlock_and_check_detects_drift_and_stamps(project):
    root, cfg = project
    with pytest.raises(LpError):
        spec.freeze(root, cfg)
    spec.unlock(root, "r1", "initial run")
    spec.freeze(root, cfg)
    problems = spec.check(root, cfg)
    assert any("doc comment without" in p for p in problems)
    for name in ("Spec.Billing.Fees.fee_full_spec", "Spec.Billing.Fees.other_stmt"):
        spec.stamp(root, cfg, name, "Plain words.\nSecond line.", "The fee is never more than the price.")
    assert spec.check(root, cfg) == []
    # stamping twice replaces the old comment instead of stacking
    spec.stamp(root, cfg, "Spec.Billing.Fees.fee_full_spec", "Plain words again.", "The fee never exceeds the price.")
    text = (root / "verification/lean/Spec/Billing/Fees/Statements.lean").read_text()
    assert text.count("spec-hash:") == 2
    assert spec.check(root, cfg) == []
    d = root / "verification/lean/Spec/Billing/Fees/Defs.lean"
    d.write_text(DEFS.replace("< 120", "<= 120"))
    problems = spec.check(root, cfg)
    assert any("changed since it was frozen" in p for p in problems)
    assert any("stale" in p for p in problems)


def test_eval_and_open_lines_are_not_part_of_a_definition(project):
    root, cfg = project
    before = spec.compute(root, cfg)
    d = root / "verification/lean/Spec/Billing/Fees/Defs.lean"
    d.write_text(DEFS.replace("def unrelated : Nat := 3", "#eval fee 100 1440  -- 0\nopen Nat in\n#check fee\n\ndef unrelated : Nat := 3"))
    assert spec.compute(root, cfg) == before


def test_imports_opens_and_open_in_change_the_hash(project):
    root, cfg = project
    before = spec.compute(root, cfg)["Spec.Billing.Fees.fee_full_spec"]["hash"]
    st = root / "verification/lean/Spec/Billing/Fees/Statements.lean"
    st.write_text(STMTS.replace("import Spec.Billing.Fees.Defs", "import Spec.Billing.Fees.Defs\nopen Nat"))
    with_open = spec.compute(root, cfg)["Spec.Billing.Fees.fee_full_spec"]["hash"]
    assert with_open != before
    st.write_text(STMTS.replace("def fee_full_spec", "open Int in\ndef fee_full_spec"))
    got = spec.compute(root, cfg)
    assert got["Spec.Billing.Fees.fee_full_spec"]["hash"] not in (before, with_open)
    assert "Spec.Billing.Fees.fee_full_spec" in got  # the `open … in` line did not hide the declaration


def test_sorry_and_variable_are_rejected(project):
    root, cfg = project
    d = root / "verification/lean/Spec/Billing/Fees/Defs.lean"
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
    spec.stamp(root, cfg, "Spec.Billing.Fees.fee_full_spec", "INTENT TEXT that must not leak", "SHORT INTENT that must not leak.")
    dest = tmp_path / "pkg"
    files = spec.backtranslate_package(root, cfg, "Spec.Billing.Fees.fee_full_spec", dest)
    assert files == ["statement.lean", "defs/Defs.lean"]
    assert "INTENT" not in (dest / "statement.lean").read_text()
    assert "unrelated" not in (dest / "defs" / "Defs.lean").read_text()


def _unit(ns, limit):
    defs = f"""namespace Spec.{ns}

def validInput (p : Nat) : Bool := decide (p ≤ {limit})

def model (p : Nat) : Nat := p

end Spec.{ns}
"""
    stmts = f"""import Spec.{ns}.Defs
open Aeneas Aeneas.Std Result

namespace Spec.{ns}

abbrev ValidArgs (p : Nat) : Prop := validInput p = true

def full_spec : Prop := ∀ p, ValidArgs p → model p = p

end Spec.{ns}
"""
    return defs, stmts


def test_same_short_names_in_several_units_resolve_per_namespace(tmp_path):
    """Every unit may define its own `validInput`/`ValidArgs`; each statement must hash its own."""
    for ns, limit in (("Fees", 10), ("Pricing", 20), ("Slots", 30)):
        base = tmp_path / "verification" / "lean" / "Spec" / ns
        base.mkdir(parents=True)
        d, s = _unit(ns, limit)
        (base / "Defs.lean").write_text(d)
        (base / "Statements.lean").write_text(s)
    (tmp_path / ".lean-proof").mkdir()
    cfg = load_config(tmp_path)
    before = spec.compute(tmp_path, cfg)
    assert before["Spec.Pricing.full_spec"]["deps"] == ["Spec.Pricing.ValidArgs", "Spec.Pricing.model", "Spec.Pricing.validInput"]
    assert before["Spec.Slots.full_spec"]["deps"] == ["Spec.Slots.ValidArgs", "Spec.Slots.model", "Spec.Slots.validInput"]
    # changing one unit's validity predicate changes exactly that unit's statement hash
    f = tmp_path / "verification/lean/Spec/Pricing/Defs.lean"
    f.write_text(f.read_text().replace("≤ 20", "≤ 21"))
    after = spec.compute(tmp_path, cfg)
    assert after["Spec.Pricing.full_spec"]["hash"] != before["Spec.Pricing.full_spec"]["hash"]
    assert after["Spec.Fees.full_spec"]["hash"] == before["Spec.Fees.full_spec"]["hash"]
    assert after["Spec.Slots.full_spec"]["hash"] == before["Spec.Slots.full_spec"]["hash"]


def test_opened_namespaces_and_qualified_names_resolve(tmp_path):
    base = tmp_path / "verification" / "lean" / "Spec" / "A"
    base.mkdir(parents=True)
    (base / "Defs.lean").write_text("namespace Spec.A\n\nstructure Box where\n  v : Nat\n\ndef unbox (b : Box) : Nat := b.v\n\nend Spec.A\n")
    (base / "Statements.lean").write_text(
        "import Spec.A.Defs\nopen Spec.A\n\ndef s1 : Prop := ∀ n, unbox (Box.mk n) = n\n\ndef s2 : Prop := Spec.A.unbox ⟨1⟩ = 1\n")
    (tmp_path / ".lean-proof").mkdir()
    got = spec.compute(tmp_path, load_config(tmp_path))
    assert got["s1"]["deps"] == ["Spec.A.Box", "Spec.A.unbox"]
    assert got["s2"]["deps"] == ["Spec.A.Box", "Spec.A.unbox"]


def test_stamped_doc_comments_wrap_at_100_columns():
    from lpkit.spec import wrap_doc
    long = "For every valid input " + "and every other input " * 8 + "the result holds."
    lines = wrap_doc(long + "\nNot covered: " + "parsing, " * 15 + "the rest.\n- short")
    assert all(len(x) <= 100 for x in lines) and len(lines) > 3
    nc = next(i for i, x in enumerate(lines) if x.startswith("Not covered: "))
    assert lines[nc + 1].startswith(" " * len("Not covered: ")) and lines[-1] == "- short"
    assert " ".join(" ".join(lines).split()) == " ".join((long + " Not covered: " + "parsing, " * 15 + "the rest. - short").split())



def test_stamp_puts_not_covered_on_its_own_line(project):
    root, cfg = project
    spec.unlock(root, "r1", "initial run")
    spec.freeze(root, cfg)
    spec.stamp(root, cfg, "Spec.Billing.Fees.fee_full_spec", "Valid inputs: fee = 0. Not covered: date parsing.",
               "Nothing is charged.")
    text = (root / "verification/lean/Spec/Billing/Fees/Statements.lean").read_text()
    assert "/--\nValid inputs: fee = 0.\n\nNot covered: date parsing.\n\nTL;DR: Nothing is charged.\n\nspec-hash:" in text


def test_stamp_needs_a_plain_one_sentence_tldr(project):
    root, cfg = project
    name = "Spec.Billing.Fees.fee_full_spec"
    with pytest.raises(LpError, match="needs --tldr"):
        spec.stamp(root, cfg, name, "Plain words.")
    for bad, why in (("The `fee` is at most the price.", "no brackets, symbols or code names"),
                     ("fee ≤ price (always).", "no brackets, symbols or code names"),
                     ("The fee is small. It is never negative.", "one sentence only"),
                     ("TL;DR: the fee is small.", "without the 'TL;DR' label"),
                     (" ".join(["word"] * 26) + ".", "at most 25")):
        with pytest.raises(LpError, match=why):
            spec.stamp(root, cfg, name, "Plain words.", bad)
    spec.stamp(root, cfg, name, "Plain words.", "The fee is never more than the price, e.g. for a refund.")
    # stamping again replaces the TL;DR instead of stacking a second one
    spec.stamp(root, cfg, name, "Plain words.\n\nTL;DR: an old one.", "The fee is never more than the price.")
    text = (root / "verification/lean/Spec/Billing/Fees/Statements.lean").read_text()
    assert text.count("TL;DR:") == 1 and "TL;DR: The fee is never more than the price." in text


def test_freeze_refuses_statements_outside_a_section(tmp_path):
    base = tmp_path / "verification" / "lean" / "Spec" / "Fees"
    base.mkdir(parents=True)
    (base / "Defs.lean").write_text(DEFS.replace("Spec.Billing.Fees", "Spec.Fees"))
    (base / "Statements.lean").write_text(STMTS.replace("Spec.Billing.Fees", "Spec.Fees"))
    (tmp_path / ".lean-proof").mkdir()
    cfg = load_config(tmp_path)
    assert set(spec.compute(tmp_path, cfg)) == {"Spec.Fees.fee_full_spec", "Spec.Fees.other_stmt"}  # still readable
    spec.unlock(tmp_path, "r1", "x")
    with pytest.raises(LpError, match="statements outside a section .* Not frozen yet: .*Spec/Fees/Statements.lean: move"):
        spec.freeze(tmp_path, cfg)
