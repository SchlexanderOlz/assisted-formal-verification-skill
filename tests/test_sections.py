"""Sections (ADR-0001 rule 27): where a unit's Lean files live, `lp spec move` from the old layout,
and the proof index verification/PROOFS.md (rule 28)."""
import json

import pytest
from lpkit import index, layout, spec
from lpkit.common import LpError, load_config

DEFS = """namespace Spec.Fees

def validInput (price : Nat) : Prop := price ≤ 1000

def fee (price : Nat) : Nat := price / 2

end Spec.Fees
"""

STMTS = """import Spec.Fees.Defs
open Spec.Fees

namespace Spec.Fees

def fee_full_spec : Prop :=
  ∀ (p : Nat), validInput p → fee p ≤ p

def fee_zero : Prop := fee 0 = 0

def Holds (P : Nat → Prop) : Prop := ∀ p, validInput p → P p

end Spec.Fees
"""

BRIDGE = """import Spec.Fees.Statements
import Generated.Core

namespace Bridge.Fees

theorem fee_full_spec_holds : Spec.Fees.fee_full_spec := by
  intro p _; exact Nat.div_le_self p 2

theorem fee_zero_holds : _root_.Spec.Fees.fee_zero := rfl

theorem not_free : (!Spec.Fees.isFree 5) = true := by decide

end Bridge.Fees
"""

TOML = """# lean-proof configuration
[project]
host_language = "typescript"
lean_dir = "verification/lean"

[[units]]
name = "fees"  # the fee rules
file = "src/fees.ts"
kind = "entry"

[[units]]
name = "slots"
file = "src/slots.ts"
kind = "entry"
section = "Booking"
"""


@pytest.fixture
def old_repo(tmp_path):
    """A repository from before sections: Spec/Fees/, Bridge/Fees.lean, frozen and stamped."""
    lean = tmp_path / "verification" / "lean"
    (lean / "Spec" / "Fees").mkdir(parents=True)
    (lean / "Spec" / "Fees" / "Defs.lean").write_text(DEFS)
    (lean / "Spec" / "Fees" / "Statements.lean").write_text(STMTS)
    (lean / "Bridge").mkdir()
    (lean / "Bridge" / "Fees.lean").write_text(BRIDGE)
    (lean / "Spec.lean").write_text("import Spec.Fees.Statements\n")
    (lean / "Bridge.lean").write_text("import Bridge.Fees\n")
    (tmp_path / "verification" / "lean-proof.toml").write_text(TOML)
    (tmp_path / ".lean-proof").mkdir()
    cfg = load_config(tmp_path)
    doc = spec.compute(tmp_path, cfg)
    lock = spec.lock_path(tmp_path, cfg)
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(json.dumps({"statements": doc}))
    for name in doc:
        spec.stamp(tmp_path, cfg, name, "Plain words.", "The fee is at most the price.")
    assert spec.check(tmp_path, cfg) == []
    return tmp_path, cfg


def test_unit_paths_and_section_names():
    assert layout.unit_paths("Billing", "cancellationFee") == {
        "section": "Billing", "spec": "Spec/Billing/CancellationFee", "namespace": "Spec.Billing.CancellationFee",
        "bridge": "Bridge/Billing/CancellationFee", "bridge_namespace": "Bridge.Billing.CancellationFee"}
    for bad in ("billing", "Billing Fees", "Billing.Fees", "", None):
        with pytest.raises(LpError, match="PascalCase"):
            layout.check_section(bad)


def test_config_section_is_written_into_the_units_entry_and_keeps_comments(old_repo):
    root, _ = old_repo
    assert layout.set_config_section(root, "fees", "Billing")
    assert layout.set_config_section(root, "slots", "Calendar")  # replaces, never duplicates
    assert not layout.set_config_section(root, "ghost", "X")
    text = (root / "verification" / "lean-proof.toml").read_text()
    assert 'name = "fees"  # the fee rules\nsection = "Billing"\nfile' in text
    assert text.count("section =") == 2 and 'section = "Calendar"' in text
    cfg = load_config(root)
    assert {u["name"]: u.get("section") for u in cfg["units"]} == {"fees": "Billing", "slots": "Calendar"}


def test_layout_lists_units_outside_a_section_with_the_command_that_moves_them(old_repo):
    root, cfg = old_repo
    rows = layout.layout(root, cfg)
    assert rows == [{"lean_unit": "Fees", "section": None, "path": "verification/lean/Spec/Fees", "config_unit": "fees",
                     "config_section": None, "action": "lp spec move --unit fees --section <Section>"}]


def test_move_renames_namespaces_moves_files_and_keeps_the_lock_valid(old_repo, tmp_path):
    root, cfg = old_repo
    lean = root / "verification" / "lean"
    before = spec.compute(root, cfg)
    rdir = tmp_path / "run"
    rdir.mkdir()
    res = layout.move(root, cfg, rdir, "fees", "Billing")
    assert res["moved"] and res["from"] is None and res["to"] == "Billing" and res["config_updated"]
    assert (lean / "Spec" / "Billing" / "Fees" / "Statements.lean").is_file() and not (lean / "Spec" / "Fees").exists()
    assert (lean / "Bridge" / "Billing" / "Fees.lean").is_file() and not (lean / "Bridge" / "Fees.lean").exists()
    after = spec.compute(root, cfg)
    assert sorted(after) == sorted(n.replace("Spec.Fees", "Spec.Billing.Fees") for n in before)
    assert spec.check(root, cfg) == []  # lock and stamps follow the rename
    bridge = (lean / "Bridge" / "Billing" / "Fees.lean").read_text()
    assert "import Spec.Billing.Fees.Statements" in bridge and "namespace Bridge.Billing.Fees" in bridge
    assert "_root_.Spec.Billing.Fees.fee_zero" in bridge and "import Generated.Core" in bridge
    assert "(!Spec.Billing.Fees.isFree 5)" in bridge  # `!` before a name is "not", not part of it
    assert (lean / "Spec.lean").read_text() == "import Spec.Billing.Fees.Statements\n"
    assert (lean / "Bridge.lean").read_text() == "import Bridge.Billing.Fees\n"
    assert 'section = "Billing"' in (root / "verification" / "lean-proof.toml").read_text()
    assert json.loads((rdir / "moves.json").read_text())[0]["to"] == "Billing"
    assert layout.layout(root, load_config(root))[0]["action"] is None

    # and on to a renamed section; the empty old section folder goes too
    res = layout.move(root, load_config(root), None, "fees", "Pricing")
    assert res["from"] == "Billing" and not (lean / "Spec" / "Billing").exists()
    assert "namespace Bridge.Pricing.Fees" in (lean / "Bridge" / "Pricing" / "Fees.lean").read_text()
    assert spec.check(root, load_config(root)) == []
    assert layout.move(root, load_config(root), None, "fees", "Pricing")["moved"] is False  # already there


def test_move_refuses_a_spec_that_differs_from_its_lock_and_undoes_a_failed_one(old_repo, monkeypatch):
    root, cfg = old_repo
    st = root / "verification" / "lean" / "Spec" / "Fees" / "Statements.lean"
    original = st.read_text()
    st.write_text(original.replace("fee 0 = 0", "fee 1 = 0"))
    with pytest.raises(LpError, match="does not match its lock"):
        layout.move(root, cfg, None, "fees", "Billing")
    st.write_text(original)

    def broken(*_a, **_k):
        raise RuntimeError("disk full")
    monkeypatch.setattr(layout, "_retag", broken)
    with pytest.raises(LpError, match="undone: disk full"):
        layout.move(root, cfg, None, "fees", "Billing")
    assert st.read_text() == original and not (root / "verification" / "lean" / "Spec" / "Billing").exists()
    assert (root / "verification" / "lean" / "Bridge" / "Fees.lean").read_text() == BRIDGE
    assert spec.check(root, cfg) == [] and 'section = "Billing"' not in (root / "verification" / "lean-proof.toml").read_text()


def test_move_is_undone_when_an_old_name_is_left_in_a_form_it_does_not_rename(old_repo):
    root, cfg = old_repo
    b = root / "verification" / "lean" / "Bridge" / "Fees.lean"
    b.write_text(BRIDGE + "-- see Lib.Spec.Fees.fee for the original\n")
    st = root / "verification" / "lean" / "Spec" / "Fees" / "Statements.lean"
    before = st.read_text()
    with pytest.raises(LpError, match=r"the old name is still written in verification/lean/Bridge/Billing/Fees.lean:\d+"):
        layout.move(root, cfg, None, "fees", "Billing")
    assert st.read_text() == before and "Spec.Fees" in b.read_text()
    assert not (root / "verification" / "lean" / "Spec" / "Billing").exists()
    assert spec.check(root, cfg) == []


def test_proof_index_lists_statements_by_section_with_their_tldr(old_repo):
    root, cfg = old_repo
    layout.move(root, cfg, None, "fees", "Billing")
    cfg = load_config(root)
    text = index.render(root, cfg, {"Spec.Billing.Fees.fee_full_spec"})
    assert "2 statements in 1 sections; **1 proven** by Lean" in text
    assert "## Billing" in text and "### Fees" in text
    assert ("| [`fee_full_spec`](lean/Spec/Billing/Fees/Statements.lean#L" in text
            and "(full spec) | The fee is at most the price. | proven |" in text)
    assert "| The fee is at most the price. | **not proven** |" in text  # fee_zero: no clean theorem
    assert "Holds" not in text  # a predicate the statements use is frozen with them, but claims nothing
    from lpkit import axioms
    assert axioms.claims(root, cfg) == ["Spec.Billing.Fees.fee_full_spec", "Spec.Billing.Fees.fee_zero"]
    assert "no proofs yet" in index.render(root, cfg, None)


def test_proof_index_status_comes_from_lean_and_check_finds_a_stale_index(old_repo, monkeypatch):
    root, cfg = old_repo
    rows = [{"kind": "theorem", "name": "Bridge.Fees.fee_full_spec_holds", "proves": "Spec.Fees.fee_full_spec",
             "axioms": ["propext"]},
            {"kind": "theorem", "name": "Bridge.Fees.fee_zero_holds", "proves": "Spec.Fees.fee_zero", "axioms": ["sorryAx"]}]
    monkeypatch.setattr(index.axiomslib, "collect", lambda lean: rows)
    fresh, path = index.write(root, cfg)
    assert not fresh and path == root / "verification" / "PROOFS.md"
    text = path.read_text()
    assert "**1 proven**" in text and "## Not in a section yet (moved on the next run)" in text
    assert index.write(root, cfg, check_only=True)[0]
    spec.stamp(root, cfg, "Spec.Fees.fee_zero", "Plain words.", "Nothing is charged for a free booking.")
    assert not index.write(root, cfg, check_only=True)[0]
    assert path.read_text() == text  # --check never writes


def test_doc_parts_split_the_full_text_from_the_tldr():
    doc = "/--\nFor every valid price the fee is at most\nthe price.\n\nNot covered: refunds.\n\nTL;DR: The fee is at most\nthe price.\n\nspec-hash: 0123456789ab\n-/"
    full, tldr = index.doc_parts(doc)
    assert tldr == "The fee is at most the price."
    assert full == "For every valid price the fee is at most the price. Not covered: refunds."
    assert index.doc_parts("/-- Old text without a short one. spec-hash: 0123456789ab -/") == (
        "Old text without a short one.", None)


def test_claims_are_closed_propositions_and_predicates_are_not():
    from lpkit.spec import Decl
    def d(text):
        return Decl(kind="def", name="X", short="X", file="Spec/A/B/Statements.lean", start=0, end=1, text=text)
    assert d("def s : Prop :=\n  ∀ x, x = x").is_claim
    assert d("@[simp] private def s: Prop := True").is_claim
    assert not d("def P (f : Nat → Prop) : Prop := ∀ n, f n").is_claim and d("def P (f : Nat → Prop) : Prop := True").is_prop
    assert not d("def P {α : Type} : Prop := True").is_claim
    assert not d("def n : Nat := 3").is_claim


def test_unit_set_section_records_it_in_the_unit_and_the_config(old_repo):
    from lpkit import runs
    root, cfg = old_repo
    run = runs.init(root, cfg, ["slots", "fees"], 14)
    rdir2 = rdir = root / ".lean-proof" / "runs" / run
    info = json.loads((rdir / "units" / "slots" / "unit.json").read_text())
    assert info["section"] == "Booking" and info["lean"]["namespace"] == "Spec.Booking.Slots"  # from lean-proof.toml
    assert json.loads((rdir2 / "units" / "fees" / "unit.json").read_text())["section"] is None
    info = runs.unit_set(rdir2, "fees", kind=None, pure_core=None, lines=None, step0=None, step=[], assumption=[],
                         switch_over=None, port=None, section="Billing", root=root)
    assert info["lean"] == layout.unit_paths("Billing", "fees")
    assert {u["name"]: u.get("section") for u in load_config(root)["units"]} == {"fees": "Billing", "slots": "Booking"}
    with pytest.raises(LpError, match="PascalCase"):
        runs.unit_set(rdir2, "fees", kind=None, pure_core=None, lines=None, step0=None, step=[], assumption=[],
                      switch_over=None, port=None, section="billing", root=root)
