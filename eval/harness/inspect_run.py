#!/usr/bin/env python3
"""Compact digest of one eval run, for diagnosing lost points in the improvement loop.

    python3 eval/harness/inspect_run.py <run dir> [--unit NAME] [--errors]

Shows per unit: the cards of both agents (id, kind, when/then), the matching, property-test
results, outcomes and mutation score; with --errors also every failed tool call.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import transcript as tx  # noqa: E402


def short(s: object, n: int = 150) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--unit")
    ap.add_argument("--errors", action="store_true")
    a = ap.parse_args()
    ws = a.run / "workspace"
    marker = ws / ".lean-proof" / "current"
    if not marker.is_file():
        print("no .lean-proof/current in the workspace")
        return 1
    rdir = ws / ".lean-proof" / "runs" / marker.read_text().strip()
    for udir in sorted((rdir / "units").iterdir()):
        if a.unit and udir.name != a.unit:
            continue
        print(f"\n######## {udir.name}")
        info = json.loads((udir / "unit.json").read_text())
        print("pure core:", info.get("pure_core"), "| steps:", {k: v for k, v in info.get("steps", {}).items() if v != "not_run"})
        for role in ("current", "intended"):
            p = udir / f"cards.{role}.json"
            if not p.is_file():
                print(f"[{role}] no cards")
                continue
            doc = json.loads(p.read_text())
            print(f"[{role}] {len(doc.get('cards', []))} cards")
            for c in doc.get("cards", []):
                print(f"  {c['id']:4} {c['kind'][:10]:10}{' FULL' if c.get('full_spec') else '     '} when: {short(c.get('when'), 60)} | then: {short(c.get('then'), 120)}")
            for k in ("source_conflicts", "caller_responsibilities", "open_questions"):
                if doc.get(k):
                    print(f"  {k}: {short(json.dumps(doc[k], ensure_ascii=False), 300)}")
        m = udir / "matching.json"
        if m.is_file():
            doc = json.loads(m.read_text())
            print("relations:", [f"{r['current']}~{r['intended']}:{r['relation']}" for r in doc.get("relations", [])])
            print("intended checks:", [f"{c['card']}:{'contradicts ' + str((c.get('contradicts') or {}).get('date')) if c.get('contradicts') else ''}{'' if c.get('testable', True) else 'untestable'}" for c in doc.get("intended_checks", [])])
            if doc.get("superseded"):
                print("superseded:", [f"{s['card']} by {s['by']}" for s in doc["superseded"]])
        p = udir / "props.json"
        if p.is_file():
            doc = json.loads(p.read_text())
            print("props:", [f"{r['card']}:{r['status']}" + ("+replay" if r.get("host_replay") else "") for r in doc.get("results", [])])
        o = udir / "outcomes.json"
        if o.is_file():
            for x in json.loads(o.read_text()):
                print(f"  -> {x['id']:4} {x['outcome']:12} {x['cards']} {short(x.get('summary'), 110)}")
        mu = udir / "mutation.json"
        if mu.is_file():
            doc = json.loads(mu.read_text())
            print(f"mutation: score {doc.get('score')} counts {doc.get('counts')} survivors {len(doc.get('survivors', []))} equivalent {len(doc.get('equivalent', []))}")
    t = tx.parse(a.run / "transcript.jsonl")
    print(f"\ncost: {tx.cost_summary(t)}")
    print("spawns:", [s["agent"].split(":")[-1] for s in t.spawns])
    if a.errors:
        print("\nfailed tool calls:")
        for c in t.calls:
            if c.error:
                print(f"  [{c.agent.split(':')[-1]}] {c.tool} {short(json.dumps(c.input), 140)} -> {short(c.result_head, 160)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
