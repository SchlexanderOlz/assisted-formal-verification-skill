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
