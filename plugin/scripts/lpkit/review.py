"""The review document (spec §10): one per run, plain language, grouped by outcome."""
from __future__ import annotations

import json
from pathlib import Path

from . import nextsteps as nextlib
from .common import load_json
from .metrics import is_kept, review_groups

SECTIONS = [
    ("bug", "bug! — the code contradicts the intended behaviour", "Each has a concrete counterexample. The frozen statement describes the intended behaviour and is proven after the fix (the Rust port implements it)."),
    ("question", "Open questions — choices no source makes", "The code does one thing, an independent reading of your sources assumed another, and no source decides. The proofs keep what the code does until you answer: keep, or change: <what it should do>."),
    ("unknown", "Unknown — can't be tested or decided", "Either a rule from the sources that can't be checked against this function (decide whether it holds elsewhere or should be added), or a rule Agent 2 inferred without a source that the code doesn't follow (the counterexample shows the difference; decide whether it should hold)."),
    ("only_current", "Current behaviour, not confirmed as intended", "The code does this, but no source says it should. It is proven as-is; confirm it or ask for a change."),
    ("gap", "Gaps — one side says more than the other", "The weaker statement is proven; decide whether the stronger one is what you want."),
    ("unwanted", "Dropped as unwanted", "Agent 2 inferred these, but they contradict a recorded decision or rule (source and date given). Nothing to do unless the decision changed."),
]


def _key(o: dict) -> str:
    """The review section of an outcome: an open question is asked as one, whatever its outcome."""
    return "question" if o.get("question") else o["outcome"]


def _fmt(v: object) -> str:
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= 300 else s[:297] + "…"


def _card_index(unit: dict) -> dict:
    return {c["id"]: c for c in unit.get("cards", {}).get("current", []) + unit.get("cards", {}).get("intended", [])}


def _sources(cards: list[dict]) -> str:
    srcs = []
    for c in cards:
        for e in c.get("evidence", []):
            if e.get("kind") == "source":
                srcs.append(f"{e.get('path')}" + (f" ({e.get('date')})" if e.get("date") else ""))
            elif e.get("kind") == "line":
                srcs.append(f"{e.get('file')}:{e.get('lines')}")
            elif e.get("kind") == "test":
                srcs.append(f"test {e.get('name')}")
    return "; ".join(dict.fromkeys(srcs))


STATUS = {"proven": "proven", "open": "NOT proven (open item)", "failed": "NOT proven", "not_run": "frozen, proof not run yet"}
# where a statement's content comes from, and whether that needs the owner (by its outcome)
BASIS = {"both": "code and sources agree", "candidate": "from the sources, the code already does it",
         "bug": "fixes a bug! the sources show", "gap": "the weaker of two descriptions",
         "only_current": "the code's behaviour, no source says so"}


def _status(stmt: dict) -> str:
    proof = stmt.get("proof") or {}
    if proof.get("status") == "proven" and proof.get("axioms_ok") is False:
        return f"NOT proven (Lean's axiom check: {proof.get('axioms_why')})"
    return STATUS.get(proof.get("status", "not_run"), proof.get("status"))


def axioms_line(run: dict) -> str | None:
    """One header line on what Lean says the proofs rest on (`lp spec axioms`)."""
    claimed = [s for u in run.get("units", []) for s in u.get("statements", []) if (s.get("proof") or {}).get("status") == "proven"]
    trust = run.get("axioms")
    if not claimed and not trust:
        return None
    failed = [s for s in claimed if s["proof"].get("axioms_ok") is False]
    unchecked = [s for s in claimed if s["proof"].get("axioms_ok") is None]
    if failed or (trust and not trust.get("stale") and trust.get("extra_axioms")):
        return (f"Proof check by Lean (`#print axioms`): **failed**. {len(failed)} statement(s) marked proven rest on "
                "something other than Lean's standard axioms or are not proven by their theorem; see below.")
    if unchecked or not trust or trust.get("stale"):
        return ("Proof check by Lean (`#print axioms`): **not run on the current proofs**, so treat “proven” below "
                "as unconfirmed.")
    return ("Proof check by Lean (`#print axioms`): every proof rests only on Lean's three standard axioms (propext, "
            "Classical.choice, Quot.sound): no `sorry`, no added axiom, no `native_decide`.")


def _basis(stmt: dict, outcomes: dict) -> str:
    o = outcomes.get(stmt.get("outcome") or "")
    if not o:
        return "basis not recorded"
    text = BASIS.get(o["outcome"], o["outcome"])
    if o.get("owner_review"):
        return f"**needs your review** ({text}, {o['id']})"
    if o["outcome"] in ("gap", "only_current"):
        return f"kept as the code does it ({text}, {o['id']})"
    return f"{text} ({o['id']})"


def proven_section(units: list[dict], through_step: object) -> list[str]:
    """What the Lean statements guarantee, in the blind back-translator's words, near the top."""
    out = ["## What is proven, in plain words", ""]
    if not any(u.get("statements") for u in units):
        return out + [f"No Lean statements in this run (it stopped after step {through_step}). The findings below come "
                      "from the agents and property tests; nothing is proven yet.", ""]
    out += ["Each line is the frozen Lean statement as an agent that saw only the statement explains it. "
            "*Proof* says whether Lean checked it; *Content* says where the guarantee comes from and whether "
            "you need to look at it; *Not covered* is where the guarantee ends.", ""]
    for u in units:
        stmts = sorted(u.get("statements", []), key=lambda s: s.get("kind") != "full_functional")
        outcomes = {o["id"]: o for o in u.get("outcomes", [])}
        if not stmts:
            continue
        assumes = list(dict.fromkeys(a for s in stmts for a in s.get("assumes") or []))
        out.append(f"**{u['name']}**" + (f" (assumes: {'; '.join(assumes)})" if assumes else ""))
        out.append("")
        for s in stmts:
            bt = (s.get("back_translation") or {}).get("text") or s.get("summary") or "(no back-translation recorded)"
            tldr = (s.get("back_translation") or {}).get("tldr")
            status = _status(s)
            line = (f"- {'**Full spec:** ' if s.get('kind') == 'full_functional' else ''}{' '.join(str(bt).split())}  \n"
                    + (f"  **TL;DR:** {' '.join(str(tldr).split())}  \n" if tldr else "")
                    + f"  Proof: *{status}*. Content: {_basis(s, outcomes)}. `{str(s.get('name', '')).split('.')[-1]}`")
            if s.get("not_covered"):
                line += f"  \n  Not covered: {'; '.join(s['not_covered'])}"
            out.append(line)
        out.append("")
    return out


def sources_section(rec: dict | None) -> list[str]:
    """Which sources of truth Agent 2 read, where they came from, and what was left out."""
    out = ["## Sources of truth", ""]
    for c in (rec or {}).get("connectors", []):
        if c["connector"] in ("none", "off"):
            out += [f"Connectors: {c['result']}.", ""]
        else:
            q = ", ".join(f"“{x}”" for x in c.get("queries", []))
            out += [f"Connector `{c['connector']}` searched" + (f" for {q}" if q else "") + f": {c['result']}.", ""]
    if not rec or not rec.get("sources"):
        return out + ["No sources were recorded for this run (`lp sources`); Agent 2 read the configured "
                      "`[intent] sources` of `verification/lean-proof.toml`.", ""]
    who = {"owner": "named by you", "scan": "found by the scout", "config": "from the config"}
    out += ["| Source | From | Files | Newest date | Why |", "|---|---|---|---|---|"]
    for x in rec["sources"]:
        out.append(f"| `{x['name']}` ({who.get(x.get('given_by'), x.get('given_by'))}) | {x.get('origin', '')} | "
                   f"{x.get('files', '?')} | {x.get('newest') or 'none found'} | {x.get('reason', '')} |")
    if rec.get("skipped"):
        out += ["", "Not used:", ""] + [f"- `{x['path']}`: {x['reason']}" for x in rec["skipped"]]
    return out + [""]


def render(rdir: Path) -> str:
    run = load_json(rdir / "run.json")
    m = run["metrics"]
    units = run["units"]
    out: list[str] = [f"# Verification review — run {run['run_id']}", ""]
    counts = m.get("outcome_counts", {})
    owner_total = sum(m.get("owner_review_load", {}).values())
    out += [
        f"Units: {', '.join(u['name'] for u in units)}. Steps run: 0–{run.get('through_step')}.",
        f"Outcomes: " + (", ".join(f"{k} {v}" for k, v in counts.items()) or "none") + ".",
        f"Items that need you: **{owner_total}**. Open items: {m.get('open_items', 0)}. `sorry` in checked proofs: {m.get('sorry_count', 0)}.",
        *([axioms_line(run)] if axioms_line(run) else []),
        (f"Review mode: careful (every behaviour no source confirms is a question for you)." if run.get("review") == "careful" else
         f"Review mode: focused (you are asked only where a source and the code disagree; {m.get('kept_as_is', 0)} undocumented "
         "behaviours are kept as the code does them and listed at the end of the decisions; run with `--careful` to confirm each one)."),
        "",
    ]
    out += nextlib.render(nextlib.compute(run, rdir))
    out += proven_section(units, run.get("through_step"))
    summary = rdir / "summary.md"
    if summary.is_file():  # written by the main agent: plain words, what to do, what was not run
        out += [summary.read_text(encoding="utf-8").strip(), ""]
    sel = run.get("selection")
    if run.get("scope") is not None or sel:
        cands = (sel or {}).get("candidates", [])
        picked = [c for c in cands if c.get("decision") == "selected"]
        skipped = [c for c in cands if c.get("decision") == "skipped"]
        out += ["## Scope and unit selection", "",
                f"Scope: {', '.join(run.get('scope') or ['.'])}. Selected {len(picked)} of {len(cands)} candidate functions"
                + (f" (at most {sel.get('max_units')} entry functions)" if sel and sel.get("max_units") else "") + ".", ""]
        out += [f"- **{c['name']}** ({c.get('kind', 'entry')}, `{c['file']}`): {c.get('reason', '')}" for c in picked]
        if skipped:
            out += ["", "Not selected:", ""]
            out += [f"- {c['name']} (`{c['file']}`): {c.get('reason', '')}" for c in skipped]
        out.append("")
    out += sources_section(run.get("sources"))
    out += ["## Needs your decision", ""]
    for key, title, explain in SECTIONS:
        rows = [(u, g) for u in units for g in review_groups(u.get("outcomes", [])) if _key(g[0]) == key]
        if not rows and key not in ("bug", "question", "unknown") and run.get("review") != "careful":
            continue  # focused mode: these are listed under "Kept as the code does it"
        out += [f"### {title} ({len(rows)})", "", explain, ""]
        for u, group in rows:
            o = group[0]
            idx = _card_index(u)
            cards = [idx[c] for x in group for c in x.get("cards", []) if c in idx]
            line = (f"- **{u['name']}** `{o['id']}` — "
                    + (nextlib.question_text(o) if o.get("question") else o["summary"]))
            for other in group[1:]:
                line += f"  \n  Same counterexample, also breaks: {other['summary']}"
            src = _sources(cards)
            if src:
                line += f"  \n  Sources: {src}"
            if o.get("counterexample") is not None:
                line += f"  \n  Counterexample: `{_fmt(o['counterexample'])}`"
            if o.get("host_replay") is not None:
                line += f"  \n  Reproduce: `{_fmt(o['host_replay'])}`"
            if o.get("source"):
                s = o["source"]
                line += f"  \n  Contradicts: {s.get('path')} ({s.get('date')})" + (f": “{s.get('quote')}”" if s.get("quote") else "")
            if o.get("note"):
                line += f"  \n  Note: {o['note']}"
            out.append(line)
        out.append("")
    conflicts = [(u, c) for u in units for c in u.get("source_conflicts", [])]
    out += [f"### Conflicting sources ({len(conflicts)})", "", "Sources that disagree with each other. Fix the stale one so the next run reads the same rule everywhere.", ""]
    for u, c in conflicts:
        out.append(f"- **{u['name']}** — {c.get('note')}" + (f" Sources: {', '.join(c.get('sources', []))}." if c.get("sources") else "") + (f" Newer: {c.get('winner') or c.get('resolution')}." if (c.get("winner") or c.get("resolution")) else ""))
    out.append("")
    items = run.get("open_items", [])
    out += [f"### Open items — unproven statements ({len(items)})", "", "Outside the required build. Decide: fix the statement, fix the port, or give more budget. An open full spec blocks the switch-over.", ""]
    for i in items:
        out.append(f"- **{i['unit']}** `{i['statement']}` after {i.get('attempts')} attempts — {i.get('summary') or i.get('reason')}")
    out.append("")
    diffs = [(u, d) for u in units for d in (u.get("port") or {}).get("unexplained_differences", [])]
    out += [f"### Unexplained differences old host vs Rust ({len(diffs)})", ""]
    for u, d in diffs:
        out.append(f"- **{u['name']}** — `{_fmt(d)}`")
    out.append("")
    kept = [(u, o) for u in units for o in u.get("outcomes", []) if is_kept(o)]
    if kept:
        out += [f"### Kept as the code does it ({len(kept)})", "",
                "No source says otherwise, so the proofs keep the current behaviour. Nothing to do; skim for anything "
                "that surprises you, or run with `--careful` to confirm each one.", ""]
        labels = {"only_current": "current behaviour", "gap": "the code says more than the sources",
                  "unwanted": "dropped, contradicts a decision", "unknown": "Agent 2 expected otherwise, without a source"}
        for u, o in kept:
            what = o.get("assumed") and "Agent 2 filled this in without a source" or labels.get(o["outcome"], o["outcome"])
            out.append(f"- **{u['name']}** ({what}) — {o['summary']}")
        out.append("")
    questions = [(u, q) for u in units for q in u.get("agent2", {}).get("open_questions", [])]
    if questions and run.get("review") == "careful":
        out += [f"### Open questions from the sources ({len(questions)})", ""]
        out += [f"- **{u['name']}** — {q}" for u, q in questions]
        out.append("")
    elif questions:  # focused: the code's answer is kept (above); the questions stay folded
        out += [f"<details><summary>Open questions Agent 2 noted while reading the sources ({len(questions)})</summary>", ""]
        out += [f"- **{u['name']}** — {q}" for u, q in questions]
        out += ["", "</details>", ""]

    not_done = []
    for u in units:
        missing = {k: v for k, v in (u.get("steps") or {}).items() if v not in ("done", "skipped")}
        if missing:
            groups: dict[str, list[str]] = {}
            for k, v in sorted(missing.items(), key=lambda kv: int(kv[0])):
                groups.setdefault(v, []).append(k)
            not_done.append(f"- **{u['name']}**: " + "; ".join(f"{status.replace('_', ' ')}: steps {', '.join(steps)}" for status, steps in groups.items()))
    if not_done:
        out += ["## Not run or not finished", "", *not_done, ""]

    out += ["## Per unit", ""]
    for u in units:
        pc = u.get("pure_core") or {}
        s0 = u.get("step0") or {}
        ran = [k for k, v in u.get("steps", {}).items() if v == "done"]
        out += [f"### {u['name']} ({u.get('kind')})", ""]
        out.append(f"- Pure core: `{pc.get('file')}:{pc.get('name')}`" + (" (extracted in step 0" + (f", {s0.get('inputs')} seeded inputs identical" if s0.get('identical') else "") + ")" if pc.get("extracted") else ""))
        out.append(f"- Steps done: {', '.join(ran) if ran else 'none recorded'}")
        if u.get("mutation"):
            mu = u["mutation"]
            out.append(f"- Mutation score (full spec): {mu.get('score')} (threshold {mu.get('threshold')}, {len(mu.get('equivalent', []))} equivalent mutants excluded)")
        assumptions = list(u.get("assumptions", [])) + list(u.get("agent2", {}).get("caller_responsibilities", []))
        if assumptions:
            out.append("- Assumes / does not cover: " + "; ".join(dict.fromkeys(assumptions)))
        agreed = [o for o in u.get("outcomes", []) if o["outcome"] in ("both", "candidate")]
        if agreed:
            out.append(f"- Agreed and frozen without your input: {len(agreed)} statement(s)")
        out.append("")
        for s in u.get("statements", []):
            bt = s.get("back_translation") or {}
            out.append(f"#### `{s['name']}` ({s.get('kind')}) — proof: {_status(s)}")
            if bt.get("text"):
                out.append(f"{bt['text']}")
            if bt.get("tldr"):
                out += ["", f"**TL;DR:** {' '.join(str(bt['tldr']).split())}", ""]
            for ex in bt.get("examples", []) or []:
                out.append(f"  - Example: {_fmt(ex)}")
            if s.get("assumes"):
                out.append(f"  - Assumes: {'; '.join(s['assumes'])}")
            if s.get("not_covered"):
                out.append(f"  - Does not cover: {'; '.join(s['not_covered'])}")
            out.append("")
    out += ["## Metrics", "", "| Metric | Value |", "|---|---|"]
    for k in ("agreement_rate", "proof_rate", "full_spec_coverage", "sorry_count", "open_items"):
        out.append(f"| {k} | {m.get(k)} |")
    out.append(f"| mutation_score | {_fmt(m.get('mutation_score'))} |")
    out.append(f"| owner_review_load | {_fmt(m.get('owner_review_load'))} |")
    out.append("")
    return "\n".join(out)
