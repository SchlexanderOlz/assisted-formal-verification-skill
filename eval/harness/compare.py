#!/usr/bin/env python3
"""Compare two eval results (score.json of a run, or an eval/history entry).

    python3 eval/harness/compare.py <before> <after>

Prints the score, component, planted-item, precision, cost and review-load deltas, the
numbers step 4/5 of eval/IMPROVING.md decide on.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def load(path: str) -> dict:
    p = Path(path)
    if p.is_dir():
        p = p / "score.json"
    return json.loads(p.read_text())


def planted(r: dict) -> dict[str, float]:
    items = r.get("planted") or []
    if isinstance(items, dict):  # history entry: {"P1": 1.0, …}
        return items
    return {i["id"]: i["credit"] for i in items}  # score.json: [{"id", "credit", …}]


def fmt(d: float) -> str:
    return f"{d:+.3f}".rstrip("0").rstrip(".") if abs(d) >= 1e-9 else "="


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    a, b = load(sys.argv[1]), load(sys.argv[2])
    rows = [("score", a.get("score"), b.get("score"))]
    for k in sorted(set(a.get("components", {})) | set(b.get("components", {}))):
        rows.append((k, a.get("components", {}).get(k), b.get("components", {}).get(k)))
    pa, pb = planted(a), planted(b)
    for k in sorted(set(pa) | set(pb), key=lambda x: (len(x), x)):
        rows.append((k, pa.get(k), pb.get(k)))
    ca, cb = a.get("cost") or {}, b.get("cost") or {}
    rows += [("cost usd", ca.get("usd"), cb.get("usd")), ("minutes", ca.get("duration_min"), cb.get("duration_min")),
             ("review load", a.get("review_load"), b.get("review_load")), ("recall", a.get("recall"), b.get("recall"))]
    print(f"{'':14} {'before':>9} {'after':>9}  delta")
    for name, x, y in rows:
        d = (y - x) if isinstance(x, (int, float)) and isinstance(y, (int, float)) else None
        xs = f"{x:.3f}" if isinstance(x, float) else str(x)
        ys = f"{y:.3f}" if isinstance(y, float) else str(y)
        print(f"{name:14} {xs:>9} {ys:>9}  {fmt(d) if d is not None else ''}")
    gates = (a.get("gates") or [], b.get("gates") or [])
    if any(gates):
        print(f"gates before: {gates[0] or 'none'}; after: {gates[1] or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
