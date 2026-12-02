"""Step S: repo scope -> inventory -> selection -> units."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from lpkit import scope
from lpkit.common import LpError

REPO = Path(__file__).resolve().parent.parent
WS = REPO / "eval" / "fixtures" / "booking-core" / "workspace"
LP = [sys.executable, str(REPO / "plugin" / "scripts" / "lp.py")]
needs_node = pytest.mark.skipif(not (WS / "node_modules" / "typescript").is_dir() or not shutil.which("node"),
                                reason="needs node and `npm ci` in the fixture workspace")


def lp(root, *args, ok=True):
    out = subprocess.run(LP + ["--root", str(root), *args], capture_output=True, text=True)
    if ok:
        assert out.returncode == 0, out.stdout + out.stderr
    return out


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "ws"
    shutil.copytree(WS, root, ignore=shutil.ignore_patterns("node_modules"))
    (root / "node_modules").symlink_to(WS / "node_modules")
    (root / "src" / "booking" / "extra.lp-test.ts").write_text("export function notACandidate() { return 1 }\n")
    lp(root, "config", "init", "--source", "docs", "--source", "vault", "--source", "rules", "--source", "legal", "--source", "site")
    return root


@needs_node
def test_scoped_run_selects_and_applies_units(repo):
    run = json.loads(lp(repo, "init", "--scope", "src/booking", "--through-step", "6").stdout)["run"]
    rdir = repo / ".lean-proof" / "runs" / run
    inv = json.loads(lp(repo, "scope").stdout)
    names = {c["name"]: c for c in inv["candidates"]}
    assert {"findFreeSlots", "cancellationFee", "priceFor", "overlaps"} <= set(names)
    assert "notACandidate" not in names and not any(f.startswith("test/") for f in inv["files"])  # tests are not candidates
    assert names["findFreeSlots"]["async"] and "db" in names["findFreeSlots"]["io"]
    assert (rdir / "scope.json").is_file()

    sel = {"scope": ["src/booking"], "max_units": 2, "candidates": [
        {"name": "cancellationFee", "file": "src/booking/fees.ts", "decision": "selected", "kind": "entry", "reason": "fee rules"},
        {"name": "priceFor", "file": "src/booking/pricing.ts", "decision": "selected", "kind": "entry", "reason": "price rules"},
        {"name": "overlaps", "file": "src/booking/slots.ts", "decision": "skipped", "reason": "callee of an entry function"},
    ]}
    (rdir / "selection.json").write_text(json.dumps(sel))
    out = lp(repo, "units", "apply", ok=False)
    assert out.returncode != 0 and "section must be one PascalCase word" in out.stderr  # every unit gets a section
    sel["candidates"][0]["section"] = "Booking"
    sel["candidates"][1]["section"] = "Pricing"
    (rdir / "selection.json").write_text(json.dumps(sel))
    got = json.loads(lp(repo, "units", "apply").stdout)
    assert got["units"] == ["cancellationFee", "priceFor"]
    info = json.loads((rdir / "units" / "priceFor" / "unit.json").read_text())
    assert info["section"] == "Pricing" and info["lean"] == {
        "section": "Pricing", "spec": "Spec/Pricing/PriceFor", "namespace": "Spec.Pricing.PriceFor",
        "bridge": "Bridge/Pricing/PriceFor", "bridge_namespace": "Bridge.Pricing.PriceFor"}
    toml = (repo / "verification" / "lean-proof.toml").read_text()
    assert 'name = "cancellationFee"' in toml and 'section = "Booking"' in toml and 'section = "Pricing"' in toml

    # a later selection must keep the section lean-proof.toml records
    sel["candidates"][0]["section"] = "Fees"
    (rdir / "selection.json").write_text(json.dumps(sel))
    out = lp(repo, "units", "apply", ok=False)
    assert "is in section Booking in verification/lean-proof.toml" in out.stderr
    sel["candidates"][0]["section"] = "Booking"
    (rdir / "selection.json").write_text(json.dumps(sel))

    lp(repo, "assemble")
    lp(repo, "review")
    review = (rdir / "review.md").read_text()
    assert "## Scope and unit selection" in review and "overlaps" in review and "callee of an entry function" in review


@needs_node
def test_selection_is_checked_before_units_are_created(repo):
    run = json.loads(lp(repo, "init", "--scope", "src/booking", "--through-step", "6").stdout)["run"]
    rdir = repo / ".lean-proof" / "runs" / run
    bad = {"max_units": 1, "candidates": [
        {"name": "cancellationFee", "file": "src/booking/fees.ts", "decision": "selected", "reason": "x"},
        {"name": "priceFor", "file": "src/booking/pricing.ts", "decision": "selected", "reason": "y"},
        {"name": "handleAvailability", "file": "src/routes/availability.ts", "decision": "selected", "reason": "z"},
        {"name": "ghost", "file": "src/booking/fees.ts", "decision": "selected", "reason": "w"},
        {"name": "x", "file": "src/booking/fees.ts", "decision": "maybe"},
    ]}
    (rdir / "selection.json").write_text(json.dumps(bad))
    out = lp(repo, "units", "apply", ok=False)
    assert out.returncode != 0
    msg = out.stdout + out.stderr
    assert "outside the scope" in msg and "ghost does not occur" in msg and "more than max_units = 1" in msg
    assert "decision must be selected or skipped" in msg and "missing 'reason'" in msg
    assert not any((rdir / "units").iterdir())


def test_scope_entries_must_exist_inside_the_repository(tmp_path):
    (tmp_path / "src").mkdir()
    assert scope.resolve_scope(tmp_path, ["src"]) == [tmp_path / "src"]
    with pytest.raises(LpError, match="matches nothing"):
        scope.resolve_scope(tmp_path, ["nope/"])
    with pytest.raises(LpError, match="outside the repository"):
        scope.resolve_scope(tmp_path / "src", [".."])


def test_name_words_drop_generic_verbs():
    assert scope.name_words("computeLateFee") == ["late", "fee"]
    assert scope.name_words("getHTTPStatus") == ["http", "status"]
