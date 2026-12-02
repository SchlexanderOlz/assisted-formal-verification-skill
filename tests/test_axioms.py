"""`lp spec axioms`: Lean itself reports what every Bridge proof rests on."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from lpkit import axioms

REPO = Path(__file__).resolve().parent.parent
LP = [sys.executable, str(REPO / "plugin" / "scripts" / "lp.py")]
STD = ["propext", "Classical.choice", "Quot.sound"]


def thm(name, proves, axs):
    return {"kind": "theorem", "name": name, "module": "Bridge.U", "proves": proves, "axioms": axs}


def test_only_the_three_standard_axioms_pass():
    rows = [thm("Bridge.U.a_holds", "Spec.U.a", STD), thm("Bridge.U.b_holds", "Spec.U.b", []),
            thm("Bridge.U.c_holds", "Spec.U.c", ["propext", "sorryAx"])]
    rows += [{"kind": "statement", "name": f"Spec.U.{x}", "module": "Spec.U.Statements"} for x in "bcd"]
    res = axioms.evaluate(rows, ["Spec.U.a", "Spec.U.e"], [])
    assert res["extra_axioms"] == [{"theorem": "Bridge.U.c_holds", "axioms": ["sorryAx"]}] and not res["pass"]
    assert res["proven"] == ["Spec.U.a", "Spec.U.b"]
    assert res["unproven"] == ["Spec.U.c", "Spec.U.d", "Spec.U.e"]  # from the theorems, the env and the lock


def test_a_proven_claim_needs_its_theorem_proving_exactly_that_statement():
    rows = [thm("Bridge.U.a_holds", "Spec.U.a", STD), thm("Bridge.U.t_holds", "True", [])]
    claims = [{"unit": "u", "statement": "Spec.U.a", "theorem": "Bridge.U.a_holds"},
              {"unit": "u", "statement": "Spec.U.b", "theorem": None},
              {"unit": "u", "statement": "Spec.U.c", "theorem": "Bridge.U.missing"},
              {"unit": "u", "statement": "Spec.U.d", "theorem": "Bridge.U.t_holds"}]
    res = axioms.evaluate(rows, [], claims)
    why = {c["statement"]: c.get("why") for c in res["claims"]}
    assert why["Spec.U.a"] is None and res["claims"][0]["ok"]
    assert why["Spec.U.b"] == "no theorem named in proof.theorem"
    assert "not found" in why["Spec.U.c"]
    assert why["Spec.U.d"].startswith("theorem Bridge.U.t_holds proves True, not Spec.U.d")
    assert not res["pass"]
    text, ok = axioms.summary(res)
    assert not ok and "FAIL u: Spec.U.b is marked proven, but no theorem named" in text


SPEC = """namespace Spec.T

def s_ok : Prop := ∀ n : Nat, n + 0 = n
def s_sorry : Prop := ∀ n : Nat, n * 1 = n
def s_private_axiom : Prop := (1 : Nat) = 1
def s_attr_axiom : Prop := ∀ n : Nat, n + 0 = n
def s_native : Prop := (2 : Nat) + 2 = 4
def s_wrong_type : Prop := ∀ n : Nat, 0 + n = n
def s_open : Prop := ∀ n : Nat, n ≤ n + 1

end Spec.T
"""

BRIDGE = """import Spec.T.Statements

namespace Bridge.T

theorem s_ok_holds : Spec.T.s_ok := by
  unfold Spec.T.s_ok; intro n; rfl

theorem s_sorry_holds : Spec.T.s_sorry := by
  sorry

private axiom cheat : (1 : Nat) = 1

theorem s_private_axiom_holds : Spec.T.s_private_axiom := cheat

@[simp] axiom cheat2 : ∀ n : Nat, n + 0 = n

theorem s_attr_axiom_holds : Spec.T.s_attr_axiom := cheat2

theorem s_native_holds : Spec.T.s_native := by
  show (2 : Nat) + 2 = 4; native_decide

theorem s_wrong_type_holds : True := trivial

end Bridge.T
"""

LAKEFILE = """name = "t"
defaultTargets = ["Spec", "Bridge"]

[[lean_lib]]
name = "Spec"
globs = ["Spec.+"]

[[lean_lib]]
name = "Bridge"
globs = ["Bridge.+"]
"""


@pytest.mark.skipif(shutil.which("lake") is None, reason="needs the Lean toolchain (lake) on PATH")
def test_lean_reports_every_way_around_a_proof(tmp_path):
    lean = tmp_path / "verification" / "lean"
    (lean / "Spec" / "T").mkdir(parents=True)
    (lean / "Bridge").mkdir()
    (lean / "Spec" / "T" / "Statements.lean").write_text(SPEC)
    (lean / "Bridge" / "T.lean").write_text(BRIDGE)
    (lean / "lakefile.toml").write_text(LAKEFILE)
    (lean / "lean-toolchain").write_text("leanprover/lean4:v4.36.0\n")
    env = {k: v for k, v in os.environ.items() if k != "CI"}
    build = subprocess.run(["lake", "build"], cwd=lean, capture_output=True, text=True, timeout=900, env=env)
    assert build.returncode == 0, build.stdout + build.stderr  # sorry, axioms and native_decide all build fine
    udir = tmp_path / ".lean-proof" / "runs" / "r1" / "units" / "t"
    udir.mkdir(parents=True)
    names = ["s_ok", "s_sorry", "s_private_axiom", "s_attr_axiom", "s_native", "s_wrong_type"]
    (udir / "statements.json").write_text(json.dumps(
        [{"name": f"Spec.T.{n}", "kind": "property", "cards": [], "proof": {"status": "proven", "theorem": f"Bridge.T.{n}_holds"}}
         for n in names]))
    proc = subprocess.run(LP + ["--root", str(tmp_path), "spec", "axioms", "--run", "r1"], capture_output=True, text=True,
                          timeout=900, env=env)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    res = json.loads((tmp_path / ".lean-proof" / "runs" / "r1" / "axioms.json").read_text())
    why = {c["statement"].split(".")[-1]: c.get("why") for c in res["claims"]}
    assert why["s_ok"] is None
    assert why["s_sorry"] == "depends on sorryAx"
    assert why["s_private_axiom"].startswith("depends on _private.") and why["s_private_axiom"].endswith("cheat")
    assert why["s_attr_axiom"] == "depends on Bridge.T.cheat2"
    assert "native_decide" in why["s_native"]  # Lean v4.36 adds an auxiliary axiom per use (older: Lean.ofReduceBool)
    assert why["s_wrong_type"].startswith("theorem Bridge.T.s_wrong_type_holds proves True")
    assert res["unproven"] == sorted(f"Spec.T.{n}" for n in ["s_attr_axiom", "s_native", "s_open", "s_private_axiom", "s_sorry", "s_wrong_type"])
    assert res["proven"] == ["Spec.T.s_ok"] and len(res["sources_hash"]) == 16
    assert "FAIL t: Spec.T.s_sorry is marked proven, but depends on sorryAx" in proc.stdout
