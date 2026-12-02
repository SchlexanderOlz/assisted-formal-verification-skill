"""The notes connector the eval uses for --intent-via-connector: MCP over stdio, read-only, no escapes."""
import json
import subprocess
import sys
from pathlib import Path

SERVER = Path(__file__).resolve().parent.parent / "eval" / "harness" / "notes_mcp.py"


def talk(notes: Path, *msgs: dict) -> dict:
    lines = "\n".join(json.dumps(m) for m in msgs) + "\n"
    out = subprocess.run([sys.executable, str(SERVER), str(notes)], input=lines, capture_output=True, text=True, timeout=30)
    return {m["id"]: m for m in map(json.loads, out.stdout.splitlines())}


def test_search_read_list_and_no_path_escape(tmp_path):
    (tmp_path / "Projects" / "p" / "decisions").mkdir(parents=True)
    (tmp_path / "Projects" / "p" / "decisions" / "2026-03-01-policy.md").write_text("---\ntype: decision\n---\n# Refund policy\nRefunds within 14 days.\n")
    (tmp_path / "Inbox.md").write_text("# Inbox\n- buy milk\n")
    call = lambda i, name, **args: {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}}
    got = talk(tmp_path,
               {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}}},
               {"jsonrpc": "2.0", "method": "notifications/initialized"},
               {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
               call(2, "search_notes", query="refund days"), call(3, "read_note", path="Projects/p/decisions/2026-03-01-policy.md"),
               call(4, "read_note", path="../outside.md"), call(5, "list_notes", folder=""))
    assert got[0]["result"]["serverInfo"]["name"] == "notes" and 99 not in got
    assert [t["name"] for t in got[1]["result"]["tools"]] == ["search_notes", "read_note", "list_notes"]
    hits = json.loads(got[2]["result"]["content"][0]["text"])["results"]
    assert [(h["path"], h["date"], h["title"]) for h in hits] == [("Projects/p/decisions/2026-03-01-policy.md", "2026-03-01", "Refund policy")]
    assert "Refunds within 14 days." in got[3]["result"]["content"][0]["text"]
    assert got[4]["result"]["isError"]
    assert json.loads(got[5]["result"]["content"][0]["text"])["items"] == ["Inbox.md", "Projects/"]
