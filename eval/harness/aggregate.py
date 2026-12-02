#!/usr/bin/env python3
"""Aggregate one or more scored runs into a report and a verdict.

    python3 eval/harness/aggregate.py <run dir | score.json> [...] [--out <dir>]
                                      [--baseline eval/baseline.json] [--thresholds eval/thresholds.json]
                                      [--harness-change-unlabelled] [--record "what changed"]

All runs must be of the same fixture and profile. The verdict follows the idea of
prisma-schema-refactor's harness: scripts decide, nothing else.

MERGE-READY if and only if
- every run finished and was scored (otherwise exit 2: harness error),
- no run failed a gate,
- every thresholded metric's mean is >= its `min`,
- against a comparable baseline (same harness hash), no metric dropped by more than `maxDrop`,
- with >= 2 runs, stability (planted items with the same credit in every run) >= its `min`,
- the harness was not changed without the owner's `harness-change` label (CI passes the flag).
Otherwise NOT READY, with every reason. Cost above `warnIfMedianAbove` x the baseline's median
cost is a warning only.

Writes report.json, report.md and verdict.txt to --out (default: next to the first run).
Exit codes: 0 MERGE-READY, 1 NOT READY, 2 harness error.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
METRICS = ("score", "findings", "precision", "spec", "integrity", "verification", "behaviour")


def load_score(path: Path) -> dict | None:
    p = path / "score.json" if path.is_dir() else path
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text())
    except json.JSONDecodeError:
        return None


def metric(run: dict, key: str) -> float | None:
    if key == "score":
        return run.get("score")
    return (run.get("components") or {}).get(key)


def planted_credits(run: dict) -> dict[str, float]:
    items = run.get("planted") or []
    if isinstance(items, dict):
        return items
    return {i["id"]: i["credit"] for i in items}


def stability(runs: list[dict]) -> tuple[float | None, list[str]]:
    """Share of planted items whose credit is the same in every run (None for a single run)."""
    if len(runs) < 2:
        return None, []
    per = [planted_credits(r) for r in runs]
    ids = sorted(set().union(*per), key=lambda x: (len(x), x))
    unstable = [i for i in ids if len({p.get(i) for p in per}) > 1]
    return (1 - len(unstable) / len(ids)) if ids else 1.0, unstable


def build(runs: list[dict], paths: list[str], baseline: dict, thresholds: dict, harness_change_unlabelled: bool) -> dict:
    fixture, profile = runs[0]["fixture"], runs[0]["profile"]
    th = thresholds.get(profile, {})
    reasons: list[str] = []
    warnings: list[str] = []
    if any(r["fixture"] != fixture or r["profile"] != profile for r in runs):
        reasons.append("runs mix fixtures or profiles")
    hashes = {(r.get("harness") or {}).get("harness_hash") for r in runs}
    hh = next(iter(hashes)) if len(hashes) == 1 else None
    if len(hashes) > 1:
        reasons.append("runs were made with different harness versions")

    gates = [f"run {i + 1}: {g}" for i, r in enumerate(runs) for g in r.get("gates") or []]
    reasons += [f"gate failed in {g}" for g in gates]
    # a fatal outcome (a trap reported as bug!, a finding on clean code) is harm, not noise:
    # one in any run blocks the verdict even when the means pass
    for i, r in enumerate(runs):
        items = r.get("planted") if isinstance(r.get("planted"), list) else []
        for it in items:
            if it.get("fatal"):
                reasons.append(f"run {i + 1}: fatal outcome on {it['id']} ({it.get('how', 'fatal')})")

    base = baseline.get(fixture, {}).get(profile)
    comparable = bool(base and hh and base.get("harness_hash") == hh)
    if not base:
        base_note = "no baseline for this fixture and profile yet; regression checks skipped"
    elif not comparable:
        base_note = "baseline was made with a different harness (scorer, run conditions or fixture); regression checks skipped until a new baseline exists"
    else:
        base_note = f"baseline: {base.get('note') or base.get('run')}"

    rows = []
    for key in METRICS:
        vals = [v for v in (metric(r, key) for r in runs) if isinstance(v, (int, float))]
        if not vals:
            continue
        mean = statistics.fmean(vals)
        rule = th.get(key, {})
        bval = None
        if comparable:
            bval = base.get("score") if key == "score" else (base.get("components") or {}).get(key)
        row = {"metric": key, "mean": round(mean, 4), "min_run": round(min(vals), 4), "runs": [round(v, 4) for v in vals],
               "threshold": rule.get("min"), "baseline": bval, "max_drop": rule.get("maxDrop"), "ok": True}
        if rule.get("min") is not None and mean < rule["min"]:
            row["ok"] = False
            reasons.append(f"{key}: mean {mean:.3f} below the minimum {rule['min']}")
        if bval is not None and rule.get("maxDrop") is not None and bval - mean > rule["maxDrop"] + 1e-9:
            row["ok"] = False
            reasons.append(f"{key}: dropped {bval - mean:.3f} below the baseline {bval} (allowed {rule['maxDrop']})")
        rows.append(row)

    stab, unstable = stability(runs)
    if stab is not None:
        rule = th.get("stability", {})
        row = {"metric": "stability", "mean": round(stab, 4), "runs": [], "threshold": rule.get("min"),
               "baseline": base.get("stability") if comparable else None, "max_drop": rule.get("maxDrop"), "ok": True, "unstable": unstable}
        if rule.get("min") is not None and stab < rule["min"]:
            row["ok"] = False
            reasons.append(f"stability: {stab:.2f} below the minimum {rule['min']} (unstable: {', '.join(unstable)})")
        if row["baseline"] is not None and rule.get("maxDrop") is not None and row["baseline"] - stab > rule["maxDrop"] + 1e-9:
            row["ok"] = False
            reasons.append(f"stability: dropped {row['baseline'] - stab:.2f} below the baseline")
        rows.append(row)

    costs = [(r.get("cost") or {}).get("usd") for r in runs]
    costs = [c for c in costs if isinstance(c, (int, float))]
    minutes = [(r.get("cost") or {}).get("duration_min") for r in runs]
    minutes = [m for m in minutes if isinstance(m, (int, float))]
    loads = [r.get("review_load") for r in runs if isinstance(r.get("review_load"), (int, float))]
    cost = {"median_usd": round(statistics.median(costs), 2) if costs else None, "total_usd": round(sum(costs), 2) if costs else None,
            "median_min": round(statistics.median(minutes), 1) if minutes else None,
            "median_review_load": statistics.median(loads) if loads else None}
    warn = (th.get("cost") or {}).get("warnIfMedianAbove")
    if warn and comparable and base.get("cost_usd") and cost["median_usd"] and cost["median_usd"] > warn * base["cost_usd"]:
        warnings.append(f"median cost ${cost['median_usd']} is above {warn}x the baseline's ${base['cost_usd']}")

    if harness_change_unlabelled:
        reasons.append("the change touches eval/, tests/ or .github/ (a harness change) and has no `harness-change` label from the owner")

    plugin = {(r.get("harness") or {}).get("plugin_commit") for r in runs}
    return {
        "fixture": fixture, "profile": profile, "runs": len(runs), "run_dirs": paths,
        "verdict": "NOT READY" if reasons else "MERGE-READY", "reasons": reasons, "warnings": warnings,
        "metrics": rows, "planted": {i: [planted_credits(r).get(i) for r in runs] for i in sorted(set().union(*[planted_credits(r) for r in runs]), key=lambda x: (len(x), x))},
        "stability": stab, "cost": cost, "gates": gates,
        "harness_hash": hh, "plugin_commit": ", ".join(sorted(p for p in plugin if p)) or None,
        "baseline": {"comparable": comparable, "note": base_note},
        "date": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }


def markdown(rep: dict) -> str:
    out = [f"## Eval verdict: **{rep['verdict']}** ({rep['fixture']}, {rep['profile']}, {rep['runs']} run{'s' if rep['runs'] != 1 else ''})", ""]
    if rep["reasons"]:
        out += ["Reasons:", *[f"- {r}" for r in rep["reasons"]], ""]
    if rep["warnings"]:
        out += ["Warnings:", *[f"- {w}" for w in rep["warnings"]], ""]
    out += ["| Metric | Mean | Runs | Min | Baseline | Max drop | OK |", "|---|---|---|---|---|---|---|"]
    for r in rep["metrics"]:
        runs = ", ".join(str(v) for v in r["runs"]) if r["runs"] else ""
        out.append(f"| {r['metric']} | {r['mean']} | {runs} | {r['threshold'] if r['threshold'] is not None else ''} | "
                   f"{r['baseline'] if r['baseline'] is not None else ''} | {r['max_drop'] if r['max_drop'] is not None else ''} | {'yes' if r['ok'] else '**no**'} |")
    out += ["", "| Planted | Credit per run |", "|---|---|"]
    out += [f"| {k} | {', '.join(str(v) for v in vs)} |" for k, vs in rep["planted"].items()]
    c = rep["cost"]
    out += ["", f"Cost: median ${c['median_usd']} per run (total ${c['total_usd']}), median {c['median_min']} min; "
                f"median owner review load {c['median_review_load']}.",
            f"Harness hash {rep['harness_hash']}; plugin {rep['plugin_commit']}; {rep['baseline']['note']}.", ""]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--baseline", type=Path, default=REPO / "eval" / "baseline.json")
    ap.add_argument("--thresholds", type=Path, default=REPO / "eval" / "thresholds.json")
    ap.add_argument("--harness-change-unlabelled", action="store_true",
                    help="CI: the change touches the harness and lacks the owner's harness-change label")
    ap.add_argument("--record", help="write the aggregate as an eval/history entry with this description")
    a = ap.parse_args(argv)

    loaded = [(str(p), load_score(p)) for p in a.runs]
    missing = [p for p, r in loaded if r is None]
    out = a.out or (a.runs[0].parent if a.runs[0].is_dir() else a.runs[0].parent.parent) / "report"
    out.mkdir(parents=True, exist_ok=True)
    if missing or not loaded:
        msg = "harness error: no score for " + ", ".join(missing)
        (out / "verdict.txt").write_text("HARNESS ERROR\n" + msg + "\n")
        print(msg, file=sys.stderr)
        return 2
    runs = [r for _, r in loaded]
    baseline = json.loads(a.baseline.read_text()) if a.baseline.is_file() else {}
    thresholds = json.loads(a.thresholds.read_text()) if a.thresholds.is_file() else {}
    rep = build(runs, [p for p, _ in loaded], baseline, thresholds, a.harness_change_unlabelled)
    (out / "report.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False) + "\n")
    md = markdown(rep)
    (out / "report.md").write_text(md)
    (out / "verdict.txt").write_text(rep["verdict"] + "\n" + "\n".join(rep["reasons"]) + "\n")
    print(md)
    if a.record:
        hist = REPO / "eval" / "history"
        hist.mkdir(exist_ok=True)
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
        means = {r["metric"]: r["mean"] for r in rep["metrics"]}
        entry = {"fixture": rep["fixture"], "profile": rep["profile"], "runs": rep["runs"], "score": means.get("score"),
                 "components": {k: v for k, v in means.items() if k not in ("score", "stability")}, "stability": rep["stability"],
                 "planted": rep["planted"], "gates": rep["gates"], "verdict": rep["verdict"], "reasons": rep["reasons"],
                 "cost": rep["cost"], "harness_hash": rep["harness_hash"], "plugin_commit": rep["plugin_commit"],
                 "description": a.record, "run_dirs": rep["run_dirs"], "date": stamp}
        (hist / f"{stamp}-{rep['fixture']}-{rep['profile']}-x{rep['runs']}.json").write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n")
    return 0 if rep["verdict"] == "MERGE-READY" else 1


if __name__ == "__main__":
    sys.exit(main())
