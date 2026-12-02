"""Step 8: compare the executable spec definitions (Lean #eval) with the host on the same inputs.

The main agent provides
- an expected file: JSON list of {"i": n, "input": …, "expected": …, "region": null | "<outcome id>"}
  (expected = host output, or the intended value for inputs inside a bug! region), and
- a Lean file that imports the spec definitions and, for every input, prints one JSON line
  {"i": n, "out": …} (see references/lean-spec.md).
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .common import die, dump_json, load_json


def run(lean_dir: Path, lean_file: Path, expected_file: Path, out_file: Path, timeout: int = 900) -> dict:
    expected = load_json(expected_file)
    if not isinstance(expected, list) or not expected:
        die("expected file must be a non-empty JSON list")
    proc = subprocess.run(["lake", "env", "lean", str(lean_file.resolve())], cwd=lean_dir, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        die(f"lean failed on {lean_file}:\n{proc.stderr[-4000:] or proc.stdout[-4000:]}")
    got: dict[int, object] = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and "i" in row:
            got[int(row["i"])] = row.get("out")
    mismatches = []
    missing = []
    for row in expected:
        i = int(row["i"])
        if i not in got:
            missing.append(i)
        elif json.dumps(got[i], sort_keys=True) != json.dumps(row["expected"], sort_keys=True):
            mismatches.append({"i": i, "input": row.get("input"), "lean": got[i], "expected": row["expected"], "region": row.get("region")})
    result = {
        "inputs": len(expected),
        "evaluated": len(got),
        "missing": missing[:20],
        "mismatches": mismatches[:20],
        "mismatch_count": len(mismatches),
        "pass": not mismatches and not missing,
    }
    dump_json(out_file, result)
    return result
