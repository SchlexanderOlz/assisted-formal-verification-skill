#!/usr/bin/env python3
"""CI gate: compare a score.json with eval/baseline.json.

    python3 eval/harness/gate.py --score <score.json> [--tolerance 8]

Fails (exit 1) when a gate failed or the score dropped more than `tolerance` points below the
baseline of the same fixture and profile. LLM runs vary; the tolerance absorbs normal noise,
the ratchet in the improvement loop (eval/IMPROVING.md) keeps the baseline honest.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--score", required=True, type=Path)
    ap.add_argument("--baseline", type=Path, default=REPO / "eval" / "baseline.json")
    ap.add_argument("--tolerance", type=float, default=8.0)
    a = ap.parse_args()
    s = json.loads(a.score.read_text())
    base = json.loads(a.baseline.read_text()) if a.baseline.is_file() else {}
    ref = base.get(s["fixture"], {}).get(s["profile"])
    lines = [f"score {s['score']} ({s['fixture']}, {s['profile']})"]
    ok = True
    if s.get("gates"):
        ok = False
        lines.append("gates failed: " + "; ".join(s["gates"]))
    if ref is not None:
        floor = ref["score"] - a.tolerance
        lines.append(f"baseline {ref['score']} (tolerance {a.tolerance} → floor {floor:.1f})")
        if s["score"] < floor:
            ok = False
            lines.append("REGRESSION: below the floor")
    else:
        lines.append("no baseline for this fixture/profile yet")
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
