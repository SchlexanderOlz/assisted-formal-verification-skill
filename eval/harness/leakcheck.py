#!/usr/bin/env python3
"""Anti-overfitting lint: the plugin must not contain fixture-specific knowledge.

Every fixture lists terms in `leak-terms.txt` (one regex per line, case-insensitive) that only
make sense for that fixture: its function names, its domain words, its exact numbers. If one
of them shows up in plugin/, the skill is being taught the answers instead of getting better.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent


def main() -> int:
    hits = []
    for terms_file in sorted((REPO / "eval" / "fixtures").glob("*/leak-terms.txt")):
        terms = [t.strip() for t in terms_file.read_text().splitlines() if t.strip() and not t.startswith("#")]
        regs = [(t, re.compile(t, re.I)) for t in terms]
        for f in sorted((REPO / "plugin").rglob("*")):
            if not f.is_file() or f.suffix in (".pyc",) or "__pycache__" in f.parts:
                continue
            text = f.read_text(encoding="utf-8", errors="ignore")
            for i, line in enumerate(text.splitlines(), 1):
                for t, r in regs:
                    if r.search(line):
                        hits.append(f"{f.relative_to(REPO)}:{i}: '{t}' ({terms_file.parent.name}): {line.strip()[:120]}")
    if hits:
        print("Fixture-specific terms found in the plugin (overfitting):")
        print("\n".join(hits))
        return 1
    print("no fixture-specific terms in plugin/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
