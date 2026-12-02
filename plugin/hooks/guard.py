#!/usr/bin/env python3
"""PreToolUse guard of the lean-proof plugin.

1. Blindness: the blind role agents may read only inside their own package directory
   (.lean-proof/runs/<run>/units/<unit>/packages/<role>/...). The context scout may read code
   but not the configured intent sources.
2. Layer rules (every agent, including the main session): the generated Lean layer is never
   edited by hand; the spec layer is editable only while `.lean-proof/spec-unlocked` exists,
   otherwise the edit is put to the owner ("ask").

Silent exit 0 = allow. Decisions are printed as hookSpecificOutput JSON.
"""
from __future__ import annotations

import json
import os
import re
import sys

BLIND_ROLES = {
    "current-behaviour": "current",
    "intended-behaviour": "intended",
    "back-translator": "backtranslate",
}
SCOUT = "context-scout"
DEFAULT_INTENT = ["docs", "vault", "decisions", "rules", "legal", "site", "README.md", "CLAUDE.md", "AGENTS.md"]
FILE_TOOLS = {"Read": "file_path", "Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


_LOG: dict = {}


def log(decision: str, reason: str = "") -> None:
    """Append one line to .lean-proof/guard.log (only inside projects that use lean-proof).

    Subagent calls are always logged, main-session calls only when blocked. The eval harness
    uses the log to check that blindness was actually enforced.
    """
    if not _LOG or (not _LOG.get("agent_type") and decision == "allow"):
        return
    root = find_root(_LOG["cwd"])
    state = os.path.join(root, ".lean-proof")
    if not os.path.isdir(state):
        return
    try:
        import time

        with open(os.path.join(state, "guard.log"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": time.time(), "agent_type": _LOG.get("agent_type"), "agent_id": _LOG.get("agent_id"), "tool": _LOG.get("tool"), "paths": _LOG.get("paths"), "decision": decision, "reason": reason[:200]}) + "\n")
    except OSError:
        pass


def decide(decision: str, reason: str) -> None:
    log(decision, reason)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason}}))
    sys.exit(0)


def role_of(agent_type: str) -> str:
    name = agent_type.split(":")[-1] if agent_type else ""
    if name in BLIND_ROLES:
        return BLIND_ROLES[name]
    if name == SCOUT:
        return "scout"
    return ""


def find_root(cwd: str) -> str:
    d = os.path.realpath(cwd)
    while True:
        if os.path.isfile(os.path.join(d, "verification", "lean-proof.toml")) or os.path.isdir(os.path.join(d, ".lean-proof")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return os.path.realpath(cwd)
        d = parent


def run_sources(root: str) -> list[str]:
    """Paths the current run recorded as sources of truth (`lp sources`), snapshots included."""
    try:
        with open(os.path.join(root, ".lean-proof", "current"), encoding="utf-8") as fh:
            run = fh.read().strip()
        with open(os.path.join(root, ".lean-proof", "runs", run, "sources.json"), encoding="utf-8") as fh:
            return [s["path"] for s in json.load(fh).get("sources", []) if s.get("path")]
    except Exception:
        return []


def intent_sources(root: str) -> list[str]:
    path = os.path.join(root, "verification", "lean-proof.toml")
    extra = run_sources(root)
    try:
        import tomllib

        with open(path, "rb") as fh:
            cfg = tomllib.load(fh)
        sources = [x for x in cfg.get("intent", {}).get("sources") or [] if ":" not in x]  # connector entries are no paths
        if sources or extra:
            return list(dict.fromkeys(sources + extra)) + ["README.md", "CLAUDE.md", "AGENTS.md"]
    except Exception:
        pass
    return list(dict.fromkeys(DEFAULT_INTENT + extra))


def resolve(cwd: str, p: str) -> str:
    return os.path.realpath(os.path.join(cwd, os.path.expanduser(p)))


def in_package(path: str, role: str) -> bool:
    return re.search(rf"/\.lean-proof/runs/[^/]+/units/[^/]+/packages/{role}(/|$)", path) is not None


def target_paths(tool: str, inp: dict, cwd: str) -> list[str]:
    if tool in FILE_TOOLS:
        p = inp.get(FILE_TOOLS[tool])
        return [resolve(cwd, p)] if p else []
    if tool in ("Grep", "Glob"):
        paths = [resolve(cwd, inp.get("path") or ".")]
        pattern = inp.get("pattern") or ""
        if tool == "Glob" and (pattern.startswith("/") or pattern.startswith("~")):
            paths.append(resolve(cwd, pattern))
        return paths
    return []


def check_blind(role: str, tool: str, inp: dict, cwd: str) -> None:
    if tool in ("Bash", "WebSearch") or tool in WRITE_TOOLS:
        decide("deny", f"lean-proof: the {role} agent is read-only and blind; use Read/Grep/Glob inside your package directory.")
    if tool == "WebFetch":
        if role == "intended":
            return
        decide("deny", f"lean-proof: the {role} agent may not use the web.")
    if tool == "Glob" and ".." in (inp.get("pattern") or ""):
        decide("deny", "lean-proof: glob patterns must stay inside your package directory.")
    for p in target_paths(tool, inp, cwd):
        if not in_package(p, role):
            decide("deny", f"lean-proof: blind agent ({role}) may only read inside its package directory (.lean-proof/runs/<run>/units/<unit>/packages/{role}/). Pass that path explicitly. Blocked: {p}")


def check_scout(tool: str, inp: dict, cwd: str) -> None:
    root = find_root(cwd)
    if tool in WRITE_TOOLS or tool in ("Bash", "WebFetch", "WebSearch"):
        decide("deny", "lean-proof: the context scout is read-only and works on code only.")
    sources = intent_sources(root)
    for p in target_paths(tool, inp, cwd):
        for src in sources:
            full = os.path.realpath(os.path.join(root, src))
            if p == full or p.startswith(full + os.sep):
                decide("deny", f"lean-proof: the context scout never reads intent sources ({src}).")
            # a content search above an intent source would return lines from it
            if tool == "Grep" and os.path.exists(full) and (full.startswith(p.rstrip(os.sep) + os.sep)):
                decide("deny", f"lean-proof: search code directories only (e.g. src/, lib/, test/); {p} contains intent sources ({', '.join(sources)}).")
        if in_package(p, "intended") or in_package(p, "current"):
            decide("deny", "lean-proof: the context scout does not read packages.")


def layer_of(path: str) -> str:
    m = re.search(r"/verification/lean/(.+)$", path)
    if not m:
        return ""
    rel = "/" + m.group(1)
    if "/Generated/" in rel or rel.endswith("/Generated"):
        return "generated"
    if "/Spec/" in rel:
        return "spec"
    return ""


def check_layers(tool: str, inp: dict, cwd: str) -> None:
    root = find_root(cwd)
    unlocked = os.path.exists(os.path.join(root, ".lean-proof", "spec-unlocked"))
    if tool in WRITE_TOOLS:
        for p in target_paths(tool, inp, cwd):
            layer = layer_of(p)
            if layer == "generated":
                decide("deny", "lean-proof: the generated layer is Aeneas output; regenerate it with charon + aeneas, never edit it by hand.")
            if layer == "spec" and not unlocked:
                decide("ask", "lean-proof: this changes the frozen spec layer. The owner must approve spec changes (spec §8).")
    if tool == "Bash":
        cmd = inp.get("command") or ""
        writes = re.search(r"(>|\btee\b|\bsed\s+-i|\bmv\b|\bcp\b|\brm\b|\bperl\s+-pi)", cmd)
        if writes and re.search(r"verification/lean/[^\s'\"]*/Spec/", cmd) and not unlocked:
            decide("ask", "lean-proof: this shell command may change the frozen spec layer. The owner must approve spec changes.")
        if writes and re.search(r"verification/lean/[^\s'\"]*/Generated/", cmd) and not re.search(r"\baeneas\b|\bcharon\b", cmd):
            decide("deny", "lean-proof: the generated layer is Aeneas output; regenerate it, never edit it by hand.")


def check_denied_paths(tool: str, inp: dict, cwd: str) -> None:
    """LP_DENY_PATHS (os.pathsep-separated): paths no agent may touch, e.g. an eval's ground truth."""
    denied = [os.path.realpath(p) for p in os.environ.get("LP_DENY_PATHS", "").split(os.pathsep) if p]
    if not denied:
        return
    paths = target_paths(tool, inp, cwd)
    if tool == "Bash":
        cmd = inp.get("command") or ""
        if any(d in cmd for d in denied):
            decide("deny", "lean-proof: this path is off limits for this session (LP_DENY_PATHS).")
    for p in paths:
        for d in denied:
            if p == d or p.startswith(d + os.sep) or (tool == "Grep" and d.startswith(p.rstrip(os.sep) + os.sep)):
                decide("deny", "lean-proof: this path is off limits for this session (LP_DENY_PATHS).")


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)
    tool = data.get("tool_name") or ""
    inp = data.get("tool_input") or {}
    cwd = data.get("cwd") or os.getcwd()
    role = role_of(data.get("agent_type") or "")
    _LOG.update({"agent_type": data.get("agent_type"), "agent_id": data.get("agent_id"), "tool": tool, "cwd": cwd,
                 "paths": target_paths(tool, inp, cwd) or ([inp.get("command", "")[:200]] if tool == "Bash" else [inp.get("url", "")] if tool == "WebFetch" else [])})
    check_denied_paths(tool, inp, cwd)
    if tool.startswith("mcp__") and role in ("current", "intended", "backtranslate", "scout"):
        # connectors (notes vaults, wikis, code hosts) are read by the main agent, which snapshots what
        # it uses into the run; a blind agent reaching one directly would bypass its package
        decide("deny", f"lean-proof: the {role} agent may not use connectors; it reads only its package.")
    if role in ("current", "intended", "backtranslate"):
        check_blind(role, tool, inp, cwd)
    elif role == "scout":
        check_scout(tool, inp, cwd)
    check_layers(tool, inp, cwd)
    log("allow")
    sys.exit(0)


if __name__ == "__main__":
    main()
