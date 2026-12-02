"""Parse a `claude -p --output-format stream-json --verbose` transcript.

Extracts cost/usage/duration (last `result` event), the subagents that were spawned, and every
tool call made inside a subagent, with whether it was blocked (tool_result is_error).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ToolCall:
    agent: str  # subagent_type, or "main"
    tool: str
    input: dict
    tool_use_id: str
    error: bool | None = None
    result_head: str = ""


@dataclass
class Transcript:
    cost_usd: float | None = None
    duration_ms: int | None = None
    num_turns: int | None = None
    usage: dict = field(default_factory=dict)
    result_subtype: str | None = None
    final_text: str = ""
    spawns: list[dict] = field(default_factory=list)
    calls: list[ToolCall] = field(default_factory=list)
    model_usage: dict = field(default_factory=dict)
    lines: int = 0
    parse_errors: int = 0


def parse(path: Path) -> Transcript:
    t = Transcript()
    agent_of_parent: dict[str, str] = {}
    by_id: dict[str, ToolCall] = {}
    if not path.is_file():
        return t
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        raw = raw.strip()
        if not raw.startswith("{"):
            continue
        t.lines += 1
        try:
            e = json.loads(raw)
        except json.JSONDecodeError:
            t.parse_errors += 1
            continue
        kind = e.get("type")
        if kind == "result":
            t.cost_usd = e.get("total_cost_usd", t.cost_usd)
            t.duration_ms = e.get("duration_ms", t.duration_ms)
            t.num_turns = e.get("num_turns", t.num_turns)
            t.usage = e.get("usage") or t.usage
            t.model_usage = e.get("modelUsage") or t.model_usage
            t.result_subtype = e.get("subtype")
            if isinstance(e.get("result"), str):
                t.final_text = e["result"]
            continue
        msg = e.get("message") if isinstance(e.get("message"), dict) else {}
        content = msg.get("content") if isinstance(msg.get("content"), list) else []
        parent = e.get("parent_tool_use_id")
        agent = agent_of_parent.get(parent, "main") if parent else "main"
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                inp = b.get("input") or {}
                call = ToolCall(agent, b.get("name", ""), inp, b.get("id", ""))
                t.calls.append(call)
                by_id[call.tool_use_id] = call
                if call.tool in ("Agent", "Task"):
                    sub = inp.get("subagent_type") or "general-purpose"
                    agent_of_parent[call.tool_use_id] = sub
                    t.spawns.append({"agent": sub, "by": agent, "description": inp.get("description", "")})
            elif b.get("type") == "tool_result":
                call = by_id.get(b.get("tool_use_id", ""))
                if call is not None:
                    call.error = bool(b.get("is_error"))
                    c = b.get("content")
                    call.result_head = (c if isinstance(c, str) else json.dumps(c))[:300]
    return t


def cost_summary(t: Transcript) -> dict:
    tokens = {k: v for k, v in (t.usage or {}).items() if isinstance(v, (int, float))}
    return {
        "usd": t.cost_usd,
        "duration_min": round(t.duration_ms / 60000, 1) if t.duration_ms else None,
        "turns": t.num_turns,
        "tokens": tokens,
        "models": {m: round(v.get("costUSD", 0), 4) for m, v in (t.model_usage or {}).items() if isinstance(v, dict)},
        "subagents": len(t.spawns),
    }
