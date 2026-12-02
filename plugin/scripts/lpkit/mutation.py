"""Mutation score per function from a Stryker JSON report (mutation-testing-report-schema)."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from .common import die, load_json, rel

DETECTED = {"Killed", "Timeout"}
UNDETECTED = {"Survived", "NoCoverage"}
THRESHOLD = 0.8


def _find_file(report: dict, file: str) -> dict:
    files = report.get("files") or {}
    want = Path(file).as_posix()
    for key, entry in files.items():
        k = Path(key).as_posix()
        if k == want or k.endswith("/" + want) or want.endswith("/" + k):
            return entry
    die(f"{file} is not in the mutation report (files: {', '.join(files)})")
    raise AssertionError


def score(root: Path, report_path: Path, file: str, lines: str, equivalent: dict[str, str]) -> dict:
    report = load_json(report_path)
    lo, hi = (int(x) for x in lines.split("-"))
    entry = _find_file(report, file)
    mutants = [m for m in entry.get("mutants", []) if lo <= m["location"]["start"]["line"] <= hi]
    if not mutants:
        die(f"no mutants in {file}:{lines}; check the line range and the Stryker `mutate` setting")
    unknown_eq = set(equivalent) - {str(m["id"]) for m in mutants}
    if unknown_eq:
        die(f"equivalent mutant ids not in range: {', '.join(sorted(unknown_eq))}")
    counts = Counter(m["status"] for m in mutants)
    detected = sum(1 for m in mutants if m["status"] in DETECTED)
    undetected = sum(1 for m in mutants if m["status"] in UNDETECTED and str(m["id"]) not in equivalent)
    total = detected + undetected
    survivors = [
        {"id": str(m["id"]), "line": m["location"]["start"]["line"], "mutator": m.get("mutatorName"), "replacement": m.get("replacement")}
        for m in mutants
        if m["status"] in UNDETECTED and str(m["id"]) not in equivalent
    ]
    value = round(detected / total, 4) if total else None
    return {
        "tool": "stryker",
        "report": rel(root, report_path),
        "file": file,
        "lines": lines,
        "counts": dict(counts),
        "equivalent": [{"id": k, "reason": v} for k, v in sorted(equivalent.items())],
        "score": value,
        "threshold": THRESHOLD,
        "passes": value is not None and value >= THRESHOLD,
        "survivors": survivors,
    }
