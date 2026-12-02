"""Blindness at the file level: what the context packages may and may not contain."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
WS = REPO / "eval" / "fixtures" / "booking-core" / "workspace"
LP = [sys.executable, str(REPO / "plugin" / "scripts" / "lp.py")]
pytestmark = pytest.mark.skipif(not (WS / "node_modules" / "typescript").is_dir() or not shutil.which("node"),
                                reason="needs node and `npm ci` in the fixture workspace")


def lp(root, *args):
    out = subprocess.run(LP + ["--root", str(root), *args], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
    return out.stdout


@pytest.fixture
def unit(tmp_path):
    root = tmp_path / "ws"
    shutil.copytree(WS, root, ignore=shutil.ignore_patterns("node_modules"))
    (root / "node_modules").symlink_to(WS / "node_modules")
    lp(root, "config", "init", "--unit", "cancellationFee:src/booking/fees.ts:entry", "--source", "docs", "--source", "vault",
       "--source", "rules", "--source", "legal", "--source", "site")
    run = json.loads(lp(root, "init", "--through-step", "6"))["run"]
    udir = root / ".lean-proof" / "runs" / run / "units" / "cancellationFee"
    (udir / "signature.md").write_text("# signature\n")
    (udir / "scout.json").write_text(json.dumps({
        "callees": [{"file": "src/time.ts"}],
        "influencing": [{"file": "src/types.ts"}, {"file": "docs/booking-rules.md"}],  # an intent file must be filtered out
        "tests": [{"file": "test/fees.test.ts"}],
        "neighbours": [], "call_sites": [],
    }))
    lp(root, "unit", "set", "cancellationFee", "--pure-core", "src/booking/fees.ts:cancellationFee", "--lines", "9-20")
    return root, udir


def files(d: Path) -> set[str]:
    return {str(p.relative_to(d)) for p in d.rglob("*") if p.is_file()}


def test_current_package_has_code_and_tests_but_no_intent(unit):
    root, udir = unit
    lp(root, "package", "--unit", "cancellationFee", "--role", "current")
    got = files(udir / "packages" / "current")
    assert "code/src/booking/fees.ts" in got and "code/src/time.ts" in got
    assert "tests/test/fees.test.ts.txt" in got  # renamed so the host's test runner ignores it
    assert not any(f.startswith(("intent", "docs", "code/docs")) or "README" in f for f in got)


def test_intended_package_has_no_bodies_and_no_tests(unit):
    root, udir = unit
    lp(root, "package", "--unit", "cancellationFee", "--role", "intended")
    d = udir / "packages" / "intended"
    got = files(d)
    assert not any("test" in f.split("/")[0] or f.endswith(".test.ts") for f in got)
    stripped = (d / "code" / "src" / "booking" / "fees.ts").read_text()
    assert "body withheld" in stripped and "Math.round" not in stripped and "minutesBefore" not in stripped
    assert "48 hours" in stripped  # the docstring above the function is visible to Agent 2
    assert any(f.startswith("call-sites/") and "cancelBooking" in f for f in got)
    assert "intent/vault/decisions/2026-03-01-cancellation-policy.md" in got
    assert "sources.md" in got


def test_backtranslate_all_builds_one_package_per_recorded_statement(unit):
    root, udir = unit
    spec = root / "verification" / "lean" / "Spec" / "Fees"
    spec.mkdir(parents=True)
    (spec / "Defs.lean").write_text("namespace Spec.Fees\n\n/-- intent words -/\ndef fee (p : Nat) : Nat := p\n\ndef validInput (p : Nat) : Bool := decide (p ≤ 9)\n\nend Spec.Fees\n")
    (spec / "Statements.lean").write_text(
        "import Spec.Fees.Defs\nnamespace Spec.Fees\n\nabbrev ValidArgs (p : Nat) : Prop := validInput p = true\n\n"
        "def fee_full_spec : Prop := ∀ p, ValidArgs p → fee p = p\n\ndef fee_bounded : Prop := ∀ p, fee p ≤ p\n\nend Spec.Fees\n")
    (udir / "statements.json").write_text(json.dumps([{"name": "Spec.Fees.fee_full_spec"}, {"name": "Spec.Fees.fee_bounded"}]))
    lp(root, "package", "--unit", "cancellationFee", "--role", "backtranslate", "--all")
    bt = udir / "packages" / "backtranslate"
    assert sorted(p.name for p in bt.iterdir()) == ["Spec.Fees.fee_bounded", "Spec.Fees.fee_full_spec"]
    full = (bt / "Spec.Fees.fee_full_spec" / "defs" / "Defs.lean").read_text()
    assert "validInput" in full and "intent words" not in full  # transitive dep via ValidArgs, doc comments stripped
    assert "ValidArgs" in (bt / "Spec.Fees.fee_full_spec" / "defs" / "Statements.lean").read_text()


def test_intended_package_never_gets_the_units_own_loader(unit):
    """After step 0 the entry function calls the pure core; a scout may label that call site
    "entry (calls core)". Its body is the unit's own code and must not reach Agent 2."""
    root, udir = unit
    scout = json.loads((udir / "scout.json").read_text())
    scout["call_sites"] = [{"file": "src/booking/fees.ts", "function": "cancellationFee (calls the core)", "lines": "9-19"},
                           {"file": "src/routes/cancel.ts", "function": "cancelBooking", "lines": "5-15"}]
    (udir / "scout.json").write_text(json.dumps(scout))
    lp(root, "package", "--unit", "cancellationFee", "--role", "intended")
    sites = sorted(p.name for p in (udir / "packages" / "intended" / "call-sites").iterdir())
    assert sites == ["src__routes__cancel.ts__cancelBooking.md"]
