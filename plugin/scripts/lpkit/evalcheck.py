"""Step 8: compare the executable spec definitions (Lean #eval) with the host on the same inputs,
and check that the proofs' precondition covers every one of those inputs.

The main agent provides
- an expected file: JSON list of {"i": n, "input": …, "expected": …, "region": null | "<outcome id>"}
  (expected = host output, or the intended value for inputs inside a bug! region), and
- a Lean file that imports the spec definitions and, for every input, prints one JSON line
  {"i": n, "valid": true|false, "out": …} (see references/lean-spec.md), where `valid` is the
  unit's `validInput` on that input.

The inputs come from the step-5 generators, which produce what the host can pass (signature.md).
The full-spec statement holds only where `validInput` does: an input outside it is a place the
proof says nothing about, so for an entry function every row must be valid, and the full-spec
statement must take its precondition from that same `validInput`.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from . import spec as speclib
from .common import die, dump_json, load_json


def compare(expected: list[dict], stdout: str, require_valid: bool = True) -> dict:
    got: dict[int, object] = {}
    valid: dict[int, bool | None] = {}
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and "i" in row:
            got[int(row["i"])] = row.get("out")
            if "valid" in row:
                valid[int(row["i"])] = row["valid"] if isinstance(row["valid"], bool) else None
    mismatches = []
    missing = []
    outside = []
    for row in expected:
        i = int(row["i"])
        if i not in got:
            missing.append(i)
            continue
        if json.dumps(got[i], sort_keys=True) != json.dumps(row["expected"], sort_keys=True):
            mismatches.append({"i": i, "input": row.get("input"), "lean": got[i], "expected": row["expected"], "region": row.get("region")})
        if valid.get(i) is False:
            outside.append({"i": i, "input": row.get("input")})
    no_valid = sorted(i for i in got if valid.get(i) is None) if require_valid else []
    return {
        "inputs": len(expected),
        "evaluated": len(got),
        "missing": missing[:20],
        "mismatches": mismatches[:20],
        "mismatch_count": len(mismatches),
        "outside_precondition": outside[:20],
        "outside_count": len(outside),
        "valid_missing": no_valid[:20],
        "valid_missing_count": len(no_valid),
        "pass": not mismatches and not missing and not outside and not no_valid,
    }


def precondition_link(root: Path, cfg: dict, udir: Path, lean_file: Path) -> list[str]:
    """An entry function's full-spec statement takes its precondition from `validInput`, and the
    step-8 file evaluates that same `validInput`."""
    stmts = load_json(udir / "statements.json", [])
    full = [s for s in stmts if isinstance(s, dict) and s.get("kind") == "full_functional"]
    if not full:
        return ["statements.json has no full_functional statement: record the step-7 statements before step 8"]
    by_name = {d.name: d for d in speclib.load_spec(root, cfg)}
    problems = []
    for s in full:
        d = by_name.get(s.get("name") or "")
        if d is None:
            problems.append(f"{s.get('name')}: not found in the spec layer (statements.json names it fully qualified)")
        elif not any(r.split(".")[-1] == "validInput" for r in d.refs):
            problems.append(f"{s['name']}: its precondition must be the unit's `validInput` from Defs.lean, "
                            "so step 8 checks the same precondition the proof assumes")
    text = speclib.strip_comments(lean_file.read_text(encoding="utf-8")) if lean_file.is_file() else ""
    if not re.search(r"\bvalidInput\b", text):
        problems.append(f"{lean_file.name}: print \"valid\" for every input with the same `validInput` the full spec uses")
    return problems


def run(lean_dir: Path, lean_file: Path, expected_file: Path, out_file: Path, timeout: int = 900,
        require_valid: bool = True, link_problems: list[str] | None = None) -> dict:
    expected = load_json(expected_file)
    if not isinstance(expected, list) or not expected:
        die("expected file must be a non-empty JSON list")
    proc = subprocess.run(["lake", "env", "lean", str(lean_file.resolve())], cwd=lean_dir, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        die(f"lean failed on {lean_file}:\n{proc.stderr[-4000:] or proc.stdout[-4000:]}")
    result = compare(expected, proc.stdout, require_valid)
    if link_problems:
        result["precondition_link"] = link_problems
        result["pass"] = False
    dump_json(out_file, result)
    return result
