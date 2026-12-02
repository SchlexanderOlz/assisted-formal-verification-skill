"""A minimal notes connector (MCP over stdio) for eval runs: a folder of markdown notes served the
way a notes-vault connector serves them. Standard library only.

    python3 notes_mcp.py <notes dir>

Tools: search_notes(query), read_note(path), list_notes(folder). Read-only. Used by
`run.py --intent-via-connector <folder>` to move a fixture's intent folder out of the repository,
so the skill can only find it by searching connectors on its own.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
DATE = re.compile(r"\b(20\d\d-[01]\d-[0-3]\d)\b")

TOOLS = [
    {"name": "search_notes", "description": "Full-text search over the notes vault. Returns matching note paths with title, date and a snippet.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string", "description": "words to look for"}}, "required": ["query"]}},
    {"name": "read_note", "description": "Read one note (front matter and body) by its vault-relative path.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "list_notes", "description": "List the notes and folders under a vault folder ('' for the top).",
     "inputSchema": {"type": "object", "properties": {"folder": {"type": "string"}}}},
]


def _notes() -> list[Path]:
    return sorted(p for p in ROOT.rglob("*.md") if p.is_file())


def _inside(rel: str) -> Path | None:
    p = (ROOT / rel).resolve()
    try:
        p.relative_to(ROOT)
    except ValueError:
        return None
    return p


def search(query: str) -> str:
    words = [w.lower() for w in re.findall(r"\w+", query) if len(w) > 1]
    hits = []
    for p in _notes():
        text = p.read_text(encoding="utf-8", errors="replace")
        hay = (str(p.relative_to(ROOT)) + "\n" + text).lower()
        if words and all(w in hay for w in words) or (not words):
            title = next((ln[2:].strip() for ln in text.splitlines() if ln.startswith("# ")), p.stem)
            date = (DATE.findall(p.name) or DATE.findall(text[:400]) or [""])[0]
            i = hay.find(words[0]) if words else 0
            snippet = " ".join(text[max(0, i - 80): i + 160].split()) if i >= 0 else ""
            hits.append({"path": str(p.relative_to(ROOT)), "title": title, "date": date, "snippet": snippet})
    return json.dumps({"query": query, "results": hits[:20], "total": len(hits)}, ensure_ascii=False)


def call(name: str, args: dict) -> tuple[str, bool]:
    if name == "search_notes":
        return search(str(args.get("query", ""))), False
    if name == "read_note":
        p = _inside(str(args.get("path", "")))
        if not p or not p.is_file():
            return f"note not found: {args.get('path')}", True
        return p.read_text(encoding="utf-8", errors="replace"), False
    if name == "list_notes":
        d = _inside(str(args.get("folder", "")))
        if not d or not d.is_dir():
            return f"folder not found: {args.get('folder')}", True
        items = sorted(str(x.relative_to(ROOT)) + ("/" if x.is_dir() else "") for x in d.iterdir() if not x.name.startswith("."))
        return json.dumps({"folder": args.get("folder", ""), "items": items}, ensure_ascii=False), False
    return f"unknown tool {name}", True


def reply(msg_id, result=None, error=None) -> None:
    out = {"jsonrpc": "2.0", "id": msg_id}
    out.update({"error": error} if error else {"result": result})
    sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> None:
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        method, msg_id = msg.get("method"), msg.get("id")
        if msg_id is None:  # notifications (initialized, cancelled) need no answer
            continue
        if method == "initialize":
            version = (msg.get("params") or {}).get("protocolVersion") or "2025-06-18"
            reply(msg_id, {"protocolVersion": version, "capabilities": {"tools": {"listChanged": False}},
                           "serverInfo": {"name": "notes", "version": "1.0.0"}})
        elif method == "ping":
            reply(msg_id, {})
        elif method == "tools/list":
            reply(msg_id, {"tools": TOOLS})
        elif method == "tools/call":
            params = msg.get("params") or {}
            text, is_error = call(params.get("name", ""), params.get("arguments") or {})
            reply(msg_id, {"content": [{"type": "text", "text": text}], "isError": is_error})
        else:
            reply(msg_id, error={"code": -32601, "message": f"method not found: {method}"})


if __name__ == "__main__":
    main()
