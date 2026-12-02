"""Blindness and layer rules enforced by the PreToolUse hook."""
import json
import subprocess
import sys
from pathlib import Path

GUARD = Path(__file__).resolve().parent.parent / "plugin" / "hooks" / "guard.py"


def decide(payload):
    out = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(payload), capture_output=True, text=True, check=True).stdout.strip()
    return json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out else "allow"


def setup(tmp_path):
    pkg = tmp_path / ".lean-proof" / "runs" / "r1" / "units" / "u" / "packages"
    for role in ("current", "intended"):
        (pkg / role).mkdir(parents=True)
        (pkg / role / "f.txt").write_text("x")
    (tmp_path / "docs").mkdir()
    (tmp_path / "src").mkdir()
    return pkg


def call(tmp_path, agent, tool, **inp):
    payload = {"tool_name": tool, "tool_input": inp, "cwd": str(tmp_path)}
    if agent:
        payload["agent_type"] = agent
    return decide(payload)


def test_blind_agents_stay_in_their_package(tmp_path):
    pkg = setup(tmp_path)
    assert call(tmp_path, "lean-proof:intended-behaviour", "Read", file_path=str(pkg / "intended" / "f.txt")) == "allow"
    assert call(tmp_path, "lean-proof:intended-behaviour", "Read", file_path=str(pkg / "current" / "f.txt")) == "deny"
    assert call(tmp_path, "lean-proof:intended-behaviour", "Read", file_path=str(pkg / "intended" / ".." / "current" / "f.txt")) == "deny"
    assert call(tmp_path, "lean-proof:intended-behaviour", "Grep", pattern="x") == "deny"
    assert call(tmp_path, "lean-proof:intended-behaviour", "WebFetch", url="https://example.com") == "allow"
    assert call(tmp_path, "lean-proof:current-behaviour", "WebFetch", url="https://example.com") == "deny"
    assert call(tmp_path, "lean-proof:current-behaviour", "Read", file_path="docs/a.md") == "deny"
    assert call(tmp_path, "lean-proof:current-behaviour", "Bash", command="ls") == "deny"
    assert call(tmp_path, "lean-proof:current-behaviour", "Glob", pattern="**/*", path=str(pkg / "current")) == "allow"
    assert call(tmp_path, "lean-proof:back-translator", "Read", file_path=str(pkg / "current" / "f.txt")) == "deny"


def test_symlink_escape_is_blocked(tmp_path):
    pkg = setup(tmp_path)
    (tmp_path / "src" / "secret.ts").write_text("body")
    (pkg / "intended" / "link.ts").symlink_to(tmp_path / "src" / "secret.ts")
    assert call(tmp_path, "lean-proof:intended-behaviour", "Read", file_path=str(pkg / "intended" / "link.ts")) == "deny"


def test_scout_never_reads_intent(tmp_path):
    setup(tmp_path)
    assert call(tmp_path, "lean-proof:context-scout", "Read", file_path="docs/a.md") == "deny"
    assert call(tmp_path, "lean-proof:context-scout", "Read", file_path="src/a.ts") == "allow"
    assert call(tmp_path, "lean-proof:context-scout", "Grep", pattern="x") == "deny"  # root contains docs/
    assert call(tmp_path, "lean-proof:context-scout", "Grep", pattern="x", path="src") == "allow"


def test_layer_rules_for_everyone(tmp_path):
    setup(tmp_path)
    gen = tmp_path / "verification/lean/Verification/Generated/Funs.lean"
    spec = tmp_path / "verification/lean/Verification/Spec/X/Defs.lean"
    bridge = tmp_path / "verification/lean/Verification/Bridge/X.lean"
    assert call(tmp_path, None, "Edit", file_path=str(gen)) == "deny"
    assert call(tmp_path, "lean-proof:prover", "Write", file_path=str(spec)) == "ask"
    assert call(tmp_path, "lean-proof:prover", "Write", file_path=str(bridge)) == "allow"
    (tmp_path / ".lean-proof" / "spec-unlocked").write_text("{}")
    assert call(tmp_path, None, "Write", file_path=str(spec)) == "allow"
    assert call(tmp_path, None, "Bash", command="echo x > verification/lean/Verification/Generated/Funs.lean") == "deny"
    assert call(tmp_path, None, "Bash", command="aeneas -backend lean -dest verification/lean/Verification/Generated core.llbc") == "allow"


def test_denied_paths_apply_to_every_agent(tmp_path, monkeypatch):
    setup(tmp_path)
    secret = tmp_path / "eval" / "fixtures" / "x" / "ground-truth"
    secret.mkdir(parents=True)
    (secret / "expected.json").write_text("{}")
    env_payload = {"tool_name": "Read", "tool_input": {"file_path": str(secret / "expected.json")}, "cwd": str(tmp_path)}
    out = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(env_payload), capture_output=True, text=True, check=True,
                         env={"LP_DENY_PATHS": str(tmp_path / "eval"), "PATH": "/usr/bin:/bin"}).stdout
    assert json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"
    grep_parent = {"tool_name": "Grep", "tool_input": {"pattern": "x", "path": str(tmp_path)}, "cwd": str(tmp_path)}
    out = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(grep_parent), capture_output=True, text=True, check=True,
                         env={"LP_DENY_PATHS": str(tmp_path / "eval"), "PATH": "/usr/bin:/bin"}).stdout
    assert json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_connectors_are_for_the_main_agent_only(tmp_path):
    for agent in ("lean-proof:intended-behaviour", "lean-proof:current-behaviour", "lean-proof:back-translator", "lean-proof:context-scout"):
        assert call(tmp_path, agent, "mcp__notes__read_note", path="decisions/x.md") == "deny"
    assert call(tmp_path, "", "mcp__notes__read_note", path="decisions/x.md") == "allow"  # the main agent snapshots sources


def test_the_scout_never_reads_sources_the_run_recorded(tmp_path):
    import json as _json
    (tmp_path / ".lean-proof" / "runs" / "r1").mkdir(parents=True)
    (tmp_path / ".lean-proof" / "current").write_text("r1\n")
    (tmp_path / ".lean-proof" / "runs" / "r1" / "sources.json").write_text(_json.dumps(
        {"sources": [{"name": "policies", "path": "company/policies"}]}))
    (tmp_path / "company" / "policies").mkdir(parents=True)
    (tmp_path / ".git").mkdir()
    assert call(tmp_path, "lean-proof:context-scout", "Read", file_path=str(tmp_path / "company" / "policies" / "a.md")) == "deny"
    assert call(tmp_path, "lean-proof:context-scout", "Read", file_path=str(tmp_path / "src" / "a.ts")) == "allow"
