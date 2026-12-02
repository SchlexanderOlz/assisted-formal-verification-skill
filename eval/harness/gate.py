#!/usr/bin/env python3
"""CI gate for one scored run (kept for compatibility; aggregate.py is the full verdict).

    python3 eval/harness/gate.py --score <score.json>

Same rules as `aggregate.py` with a single run: no failed gate, every metric above its minimum in
eval/thresholds.json, no drop beyond `maxDrop` against a comparable baseline (same harness
hash). Exit 0 MERGE-READY, 1 NOT READY, 2 harness error.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import aggregate  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--score", required=True, type=Path)
    ap.add_argument("--baseline", type=Path)
    a = ap.parse_args()
    argv = [str(a.score), "--out", str(a.score.parent / "report")]
    if a.baseline:
        argv += ["--baseline", str(a.baseline)]
    return aggregate.main(argv)


if __name__ == "__main__":
    sys.exit(main())
