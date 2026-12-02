"""`lp ci install` vendors the pinned toolchain and lp into the host repo and adds the workflow."""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def test_ci_install(tmp_path):
    (tmp_path / ".git").mkdir()
    out = subprocess.run([sys.executable, str(REPO / "plugin" / "scripts" / "lp.py"), "--root", str(tmp_path), "ci", "install", "--crate", "shop_core"],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    wf = (tmp_path / ".github" / "workflows" / "lean-proof.yml").read_text()
    assert "shop_core.llbc" in wf and "__CRATE__" not in wf
    assert "env -u CI lake build" in wf and "-loops-to-rec" in wf and "git diff --exit-code -- Generated" in wf
    assert "lp.py spec axioms" in wf  # Lean's own check of what the proofs rest on
    assert "lp.py spec index --check" in wf  # PROOFS.md is current
    for f in ("install.sh", "env.sh", "versions.env"):
        assert (tmp_path / "verification" / "toolchain" / f).is_file()
    assert (tmp_path / "verification" / "tools" / "lean-proof" / "lp.py").is_file()
    assert not list((tmp_path / "verification" / "tools").rglob("__pycache__"))


def test_ci_install_keeps_a_workflow_the_repository_changed(tmp_path):
    import json
    (tmp_path / ".git").mkdir()
    lp = [sys.executable, str(REPO / "plugin" / "scripts" / "lp.py"), "--root", str(tmp_path), "ci", "install", "--crate", "shop_core"]
    assert subprocess.run(lp, capture_output=True, text=True).returncode == 0
    wf = tmp_path / ".github" / "workflows" / "lean-proof.yml"
    own = wf.read_text().replace("lp.py spec index --check", "own-index.py --check").replace(
        "      - name: Proofs rest", "      - name: Our own step\n        run: echo ours\n      - name: Proofs rest")
    wf.write_text(own)
    out = subprocess.run(lp, capture_output=True, text=True)
    res = json.loads(out.stdout)
    assert wf.read_text() == own and res["workflow"].startswith("kept")
    assert res["missing_lp_checks"] == ["lp.py spec index --check"] and "add a step" in res["todo"]
    # the template itself is re-written as is, and --force replaces a changed one
    res = json.loads(subprocess.run(lp + ["--force"], capture_output=True, text=True).stdout)
    assert res["workflow"] == "written" and "lp.py spec index --check" in wf.read_text()
    res = json.loads(subprocess.run(lp, capture_output=True, text=True).stdout)
    assert res["workflow"] == "written" and res["missing_lp_checks"] == []
