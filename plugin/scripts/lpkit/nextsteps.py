"""Your next steps, and the owner's answers (ADR-0001 rule 29).

After a run the owner gets one numbered list, most important first: bugs to fix, questions to
answer, sources to correct, unproven statements and unexplained differences to decide on, the
one-sentence summaries of what is proven to read, then what the main agent adds (a PR to merge,
a CI check to make required: `lp next add`). `lp review` writes it at the top of review.md and
prints it; the main agent ends its final message with it, word for word.

An answer becomes an owner decision: `lp decision add` writes
`verification/decisions/<date>-<slug>.md` (front matter: date, decided_by: owner, answer,
origin). Every later run reads that folder as a source the owner gave, so an answered question
is not asked again, and a newer decision outranks an older document (rule 4).
"""
from __future__ import annotations

import datetime as _dt
import json
import re
from pathlib import Path

from .common import die, dump_json, load_json, now_iso, rel
from .metrics import review_groups

DECISIONS_REL = "verification/decisions"
AGENT_FILE = "next-steps.json"
ANSWERS_FILE = "answers.json"
ANSWERS = ("keep", "change")  # to an item of the review; a question of the agent's own is answered with a rule


def _fmt(v: object, limit: int = 160) -> str:
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _one_line(text: object, limit: int = 220) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _plural(n: int, word: str, plural: str | None = None) -> str:
    return f"{n} {word if n == 1 else (plural or word + 's')}"


def agent_items(rdir: Path) -> list[dict]:
    items = load_json(rdir / AGENT_FILE, [])
    return [i for i in items if isinstance(i, dict) and i.get("what")]


def add_item(rdir: Path, what: str, where: str = "", how: str = "") -> list[dict]:
    """A step only the main agent knows about (a PR to merge, a CI check to make required)."""
    if not what.strip():
        die("next add needs --what")
    items = [i for i in agent_items(rdir) if i["what"] != what.strip()]
    items.append({"what": what.strip(), "where": where.strip(), "how": how.strip()})
    dump_json(rdir / AGENT_FILE, items)
    return items


def answers(rdir: Path) -> list[dict]:
    return load_json(rdir / ANSWERS_FILE, [])


def question_text(o: dict) -> str:
    """What the owner is asked, in one line."""
    q = o.get("question")
    if q:
        return (f"{_one_line(q.get('aspect'), 120)}. The code: {_one_line(q.get('current'), 160)}. An independent reading "
                f"of your sources: {_one_line(q.get('intended'), 160)}. No source decides: keep the code's way, or change it?")
    if o.get("outcome") == "unknown":
        why = "Agent 2 expected this without a source" if o.get("inferred") else "a rule from the sources that can't be checked here"
        return f"{_one_line(o.get('summary'))} ({why}). Should it hold?"
    if o.get("outcome") == "gap":
        return f"{_one_line(o.get('summary'))} (one side says more than the other). Is the stronger rule what you want?"
    if o.get("outcome") == "unwanted":
        return f"{_one_line(o.get('summary'))} (dropped: contradicts a recorded decision). Still right?"
    return f"{_one_line(o.get('summary'))} (the code does this, no source says so). Is that intended?"


def _short(name: object) -> str:
    return str(name or "").split(".")[-1]


def compute(run: dict, rdir: Path) -> dict:
    """{"steps": [{what, where, how, items}], "answer_hint": str | None}."""
    units = run.get("units", [])
    answered = {(a.get("unit"), a.get("outcome")) for a in answers(rdir)}
    steps: list[dict] = []

    bugs = [(u, g) for u in units for g in review_groups(u.get("outcomes", [])) if g[0]["outcome"] == "bug"
            and (u["name"], g[0]["id"]) not in answered]

    def bug_items(rows: list) -> list[str]:
        items = []
        for u, g in rows:
            o = g[0]
            line = f"`{u['name']}:{o['id']}` {_one_line(o.get('summary'))}"
            if o.get("counterexample") is not None:
                line += f" Counterexample: `{_fmt(o['counterexample'])}`."
            if len(g) > 1:
                line += f" Same cause breaks {len(g) - 1} more rule(s)."
            items.append(line)
        return items

    # after the switch-over the host runs the proven Rust core, which already does what the sources say
    switched = {u["name"] for u in units if (u.get("switch_over") or {}).get("done")}
    open_bugs = [(u, g) for u, g in bugs if u["name"] not in switched]
    fixed_bugs = [(u, g) for u, g in bugs if u["name"] in switched]
    if open_bugs:
        frozen = any(u.get("statements") for u, _ in open_bugs)
        steps.append({"what": f"Fix {_plural(len(open_bugs), 'bug')}: the code contradicts what your sources say.",
                      "where": "review.md, “bug!”",
                      "how": "Fix the code so it does what the source says (the counterexample shows where it doesn't)"
                             + ("; the frozen statement already describes the intended behaviour" if frozen else "")
                             + ". If the code is right and the source is outdated, answer `<unit>:<id> keep` instead.",
                      "items": bug_items(open_bugs)})
    if fixed_bugs:
        steps.append({"what": f"Check {_plural(len(fixed_bugs), 'bug fix', 'bug fixes')}: the code contradicted your "
                              "sources, and now runs the proven Rust core, which does what they say.",
                      "where": "review.md, “bug!”, and the switch-over in the diff",
                      "how": "Make sure the new behaviour is what you want (the counterexample shows the old one). "
                             "If the old behaviour was right and the source is outdated, answer `<unit>:<id> keep`.",
                      "items": bug_items(fixed_bugs)})

    asks = [(u, g[0]) for u in units for g in review_groups(u.get("outcomes", [])) if g[0]["outcome"] != "bug"
            and (u["name"], g[0]["id"]) not in answered]
    if asks:
        steps.append({"what": f"Answer {_plural(len(asks), 'question')}: choices no source makes for you.",
                      "where": "review.md, “Needs your decision”",
                      "how": "For each: keep (the code is right) or change: <what it should do>.",
                      "items": [f"`{u['name']}:{o['id']}` {question_text(o)}" for u, o in asks]})

    done = answers(rdir)
    if done:
        steps.append({"what": f"{_plural(len(done), 'answer')} recorded in `{DECISIONS_REL}/`; the next run on these "
                              "units applies them.",
                      "where": DECISIONS_REL, "how": "Run the skill again on the same units.",
                      "items": [(f"`{a['unit']}:{a['outcome']}` {a['answer']}" if a.get("outcome") else f"`{a['unit']}`")
                                + (f": {_one_line(a.get('text'), 120)}" if a.get("text") else "") for a in done]})

    conflicts = [(u, c) for u in units for c in u.get("source_conflicts", [])]
    if conflicts:
        steps.append({"what": f"Correct {_plural(len(conflicts), 'outdated source')}: two of your sources disagree.",
                      "where": "review.md, “Conflicting sources”",
                      "how": "Edit the older one so both say the same; the next run reads the corrected rule.",
                      "items": [f"{u['name']}: {_one_line(c.get('note'))}"
                                + (f" ({', '.join(c.get('sources', []))})" if c.get("sources") else "")
                                for u, c in conflicts]})

    refuted = [(u, s) for u in units for s in u.get("statements", [])
               if (s.get("proof") or {}).get("status") == "proven" and s["proof"].get("axioms_ok") is False]
    if refuted:
        steps.append({"what": f"Don't rely on {_plural(len(refuted), 'proof')} yet: Lean's own check refused "
                              f"{'it' if len(refuted) == 1 else 'them'}.",
                      "where": "review.md, header (“Proof check by Lean”)",
                      "how": "Ask for the run to be finished: the proof is fixed or recorded as an open item.",
                      "items": [f"{u['name']} `{_short(s.get('name'))}`: {s['proof'].get('axioms_why')}" for u, s in refuted]})

    items = run.get("open_items", [])
    if items:
        steps.append({"what": f"Decide on {_plural(len(items), 'unproven statement')}.",
                      "where": "review.md, “Open items”",
                      "how": "Per item: more proof attempts (`proof_attempts` in verification/lean-proof.toml), "
                             "a weaker statement, or leave it open. An open full spec blocks the switch-over.",
                      "items": [f"{i['unit']} `{_short(i['statement'])}`: {_one_line(i.get('summary') or i.get('reason'))}"
                                for i in items]})

    diffs = [(u, d) for u in units for d in (u.get("port") or {}).get("unexplained_differences", [])]
    if diffs:
        steps.append({"what": f"Check {_plural(len(diffs), 'difference')} between the old code and the Rust port "
                              "that nothing explains.",
                      "where": "review.md, “Unexplained differences”",
                      "how": "Say which result is right; the port or the statement is changed to match.",
                      "items": [f"{u['name']}: `{_fmt(d)}`" for u, d in diffs]})

    reads = []
    for u in units:
        outcomes = {o["id"]: o for o in u.get("outcomes", [])}
        for s in sorted(u.get("statements", []), key=lambda s: s.get("kind") != "full_functional"):
            o = outcomes.get(s.get("outcome") or "")
            need = bool(o and o.get("owner_review"))
            if s.get("kind") == "full_functional" or need:
                bt = s.get("back_translation") or {}
                text = bt.get("tldr") or bt.get("text") or s.get("summary") or "(no plain-language text yet)"
                status = (s.get("proof") or {}).get("status")
                tail = "" if status == "proven" and (s.get("proof") or {}).get("axioms_ok") is not False else " (not proven)"
                reads.append(f"{u['name']} `{_short(s.get('name'))}`: {_one_line(text)}{tail}"
                             + (" (depends on an item above)" if need else ""))
    if reads:
        steps.append({"what": f"Read what the proofs guarantee: {_plural(len(reads), 'sentence')}.",
                      "where": "verification/PROOFS.md (all statements by section), or review.md, “What is proven”",
                      "how": "Check each says what you want. If one doesn't, say which and what it should say; the "
                             "statement's comment has the full text and what it does not cover.",
                      "items": reads})

    for i in agent_items(rdir):
        steps.append({"what": i["what"], "where": i.get("where", ""), "how": i.get("how", ""), "items": []})

    hint = None
    pending = bugs + [(u, [o]) for u, o in asks]
    if pending:
        u, g = pending[0]
        hint = (f"To answer, reply with one line per item, e.g. `{u['name']}:{g[0]['id']} keep` or "
                f"`{u['name']}:{g[0]['id']} change: <what it should do>`. Each answer is saved as a dated decision of yours "
                f"in `{DECISIONS_REL}/` and read by every later run, so nothing is asked twice.")
    return {"steps": steps, "answer_hint": hint}


def render(plan: dict) -> list[str]:
    out = ["## Your next steps", ""]
    if not plan["steps"]:
        return out + ["Nothing needs you.", ""]
    for n, s in enumerate(plan["steps"], 1):
        line = f"{n}. **{s['what']}**"
        if s.get("where"):
            line += f" Where: {s['where']}."
        if s.get("how"):
            line += f" {s['how']}"
        out.append(line)
        out += [f"   - {it}" for it in s.get("items", [])]
    if plan.get("answer_hint"):
        out += ["", plan["answer_hint"]]
    return out + [""]


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:60].rstrip("-") or "decision"


def decision_add(root: Path, rdir: Path | None, unit: str, outcome: str | None, answer: str | None, text: str = "",
                 title: str = "") -> dict:
    """Store the owner's answer as a dated decision the next runs read: to an item of the review
    (`outcome` + keep|change), or to a question of the agent's own (no outcome: `text` is the rule)."""
    if not outcome:
        if not text.strip():
            die("a decision without --outcome is a rule in the owner's words: give it as --text")
        answer = "rule"
    elif answer not in ANSWERS:
        die(f"--answer must be one of {', '.join(ANSWERS)}")
    if answer == "change" and not text.strip():
        die("--answer change needs --text: what it should do instead, in the owner's words")
    o = None
    if rdir is not None and outcome:
        o = next((x for x in load_json(rdir / "units" / unit / "outcomes.json", []) if x.get("id") == outcome), None)
        if o is None:
            die(f"no outcome {outcome} in unit {unit} of run {rdir.name}")
    q = (o or {}).get("question") or {}
    topic = q.get("aspect") or (o or {}).get("summary") or text or outcome
    title = " ".join((title or f"{unit}: {_one_line(topic, 80)}").split())
    today = _dt.date.today().isoformat()
    lead = f"For {q['aspect']}, " if q.get("aspect") else ""
    if answer == "rule":
        body = text.strip()
    elif answer == "keep" and (o or {}).get("outcome") == "bug":
        cex = (o or {}).get("counterexample")
        body = (f"the rule “{_one_line(o.get('summary'), 400)}” does not apply here; what the code did before is "
                "intended" + (f", e.g. {_fmt(cex, 300)}" if cex is not None else "") + ".")
        if text.strip():
            body += f"\n\n{text.strip()}"
    elif answer == "keep":
        rule = q.get("current") or (o or {}).get("summary") or text
        body = f"{lead}keep what the code does: {_one_line(rule, 600)}"
        if text.strip() and text.strip() != rule:
            body += f"\n\n{text.strip()}"
    else:
        body = f"{lead}change it: {text.strip()}"
    body = body[:1].upper() + body[1:]
    context = []
    if o is not None:
        context = ["", "## The question", "", question_text(o)]
    item = f"{unit} {outcome}" if outcome else f"{unit}, a question of the run"
    origin = f"lean-proof run {rdir.name}, {item}" if rdir is not None else f"lean-proof, {item}"
    doc = ["---", f"date: {today}", "decided_by: owner", f"answer: {answer}", f"unit: {unit}",
           f"origin: {origin}", "---", "", f"# {title}", "", f"Decision of the owner, {today}: {body}", *context, ""]
    folder = root / DECISIONS_REL
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{today}-{_slug(title)}.md"
    n = 2
    while path.exists():
        path = folder / f"{today}-{_slug(title)}-{n}.md"
        n += 1
    path.write_text("\n".join(doc), encoding="utf-8")
    rec = {"unit": unit, "outcome": outcome, "answer": answer, "text": text.strip(), "decision": rel(root, path),
           "at": now_iso()}
    if rdir is not None:
        dump_json(rdir / ANSWERS_FILE, [a for a in answers(rdir) if (a.get("unit"), a.get("outcome")) != (unit, outcome)]
                  + [rec])
    return rec
