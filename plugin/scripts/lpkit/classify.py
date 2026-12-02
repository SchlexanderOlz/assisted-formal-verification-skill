"""Outcome classification: the fixed decision table of spec §6 (+ ADR-0001 extensions).

A failing intended card counts as bug! only when a source states it: cards Agent 2 marked
low confidence (inferred from names, types or purpose) go to the owner instead (rule 14).

Inputs (per unit): cards.current.json, cards.intended.json, matching.json, props.json (optional).
Output: outcomes.json, a list of outcome records. Without props.json, intended-only cards that
are testable stay `pending` (provisional classification right after matching).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import die, dump_json, load_json
from .schema import validate_cards, validate_matching, validate_props

# outcomes whose card(s) are frozen and proven
FROZEN = {"both", "gap", "only_current", "bug", "candidate"}
# outcomes the owner has to look at in careful review mode
OWNER = {"only_current", "gap", "bug", "unknown", "unwanted"}
# review modes (ADR-0001 rule 21): focused asks the owner only where a source and the code
# disagree; careful also asks about every behaviour no source confirms
MODES = ("focused", "careful")

INFERRED = ("Agent 2 inferred this without a source (confidence low) and the host behaves differently: "
            "no bug! without a source; the owner decides whether it should hold")
ASSUMED = ("Agent 2 filled this in without a source (the card's `assumed` list) and the host does it: "
           "current behaviour, not confirmed as intended")
QUESTION = ("no source decides this, and the code differs from what an independent reading of the sources "
            "assumed; the proofs keep what the code does until the owner decides (ADR-0001 rule 29)")


def _inferred(card: dict) -> bool:
    """A card Agent 2 marked low confidence: no source states it (ADR-0001 rule 14)."""
    return (card.get("confidence") or {}).get("level") == "low"


def _assumed(card: dict) -> list[str]:
    """Parts of an intended card that no source states (ADR-0001 rule 19)."""
    return [s for a in (card.get("assumed") or []) if (s := str(a).strip())]


def _with_assumed(note: str | None, card: dict) -> str | None:
    items = _assumed(card)
    if not items:
        return note
    extra = ("assumed without a source: " + "; ".join(items)
             + ". The counterexample has to break a sourced part of the card, not one of these")
    return f"{note}. {extra}" if note else extra


def _text(card: dict) -> str:
    when = str(card.get("when", "")).strip()
    then = str(card.get("then", "")).strip()
    return f"When {when}: {then}" if when else then


def load_unit_inputs(udir: Path) -> tuple[list[dict], list[dict], dict, dict | None]:
    cur_doc = load_json(udir / "cards.current.json")
    int_doc = load_json(udir / "cards.intended.json")
    problems = validate_cards(cur_doc, "current") + validate_cards(int_doc, "intended")
    if problems:
        die("invalid cards:\n  " + "\n  ".join(problems))
    current, intended = cur_doc["cards"], int_doc["cards"]
    matching = load_json(udir / "matching.json")
    problems = validate_matching(matching, {c["id"] for c in current}, {c["id"] for c in intended})
    if problems:
        die("invalid matching.json:\n  " + "\n  ".join(problems))
    props = load_json(udir / "props.json", None)
    if props is not None:
        problems = validate_props(props, {c["id"] for c in current} | {c["id"] for c in intended})
        if problems:
            die("invalid props.json:\n  " + "\n  ".join(problems))
    return current, intended, matching, props


def needs_owner(outcome: str, mode: str, inferred: bool = False, question: bool = False) -> bool:
    """focused: bug!, unknowns that rest on a source, and open questions (an aspect of the full
    spec where the code and Agent 2's reading differ and no source decides); careful: also
    everything else in OWNER."""
    if question:
        return True
    if mode == "careful":
        return outcome in OWNER
    return outcome == "bug" or (outcome == "unknown" and not inferred)


def classify(unit: str, current: list[dict], intended: list[dict], matching: dict, props: dict | None,
             mode: str = "focused") -> list[dict]:
    cur = {c["id"]: c for c in current}
    inten = {c["id"]: c for c in intended}
    results = {r["card"]: r for r in (props or {}).get("results", [])}
    checks = {c["card"]: c for c in matching.get("intended_checks", [])}
    superseded = {s["card"]: s for s in matching.get("superseded", [])}

    def failed(card_id: str) -> dict | None:
        r = results.get(card_id)
        return r if r and r.get("status") == "fail" else None

    outcomes: list[dict] = []
    seen: set[tuple[str, ...]] = set()
    assumed_seen: set[str] = set()
    open_diffs = [d for d in matching.get("full_spec_diffs", []) if isinstance(d, dict) and not d.get("source")]
    # an assumed item that is also an open question is asked once, as the question
    asked = {" ".join(str(d.get("assumed") or "").lower().split()) for d in open_diffs} - {""}

    def add(outcome: str, cards: list[str], primary: dict, inferred: bool = False, **extra: Any) -> None:
        key = (outcome, tuple(sorted(cards)), str(extra.get("assumed") or ""), str((extra.get("question") or {}).get("aspect") or ""))
        if key in seen:
            return
        seen.add(key)
        rec = {
            "id": f"O{len(outcomes) + 1}",
            "unit": unit,
            "outcome": outcome,
            "cards": cards,
            "summary": _text(primary),
            "full_spec": bool(primary.get("full_spec")),
            "frozen": outcome in FROZEN,
            "owner_review": needs_owner(outcome, mode, inferred, bool(extra.get("question"))),
        }
        if inferred:
            rec["inferred"] = True
        rec.update({k: v for k, v in extra.items() if v is not None})
        outcomes.append(rec)

    def held(cards: list[str], icard: dict) -> None:
        """The intended card holds on the host: what Agent 2 assumed is current behaviour, not intent."""
        for a in _assumed(icard):
            norm = " ".join(a.lower().split())
            if norm in assumed_seen or norm in asked:
                continue
            assumed_seen.add(norm)
            add("only_current", cards, {"when": icard.get("when", ""), "then": a}, assumed=a,
                label="current behaviour, not confirmed as intended", note=ASSUMED)

    related_cur: set[str] = set()
    related_int: set[str] = set()
    for r in matching.get("relations", []):
        c, i, rel = r["current"], r["intended"], r["relation"]
        related_cur.add(c)
        related_int.add(i)
        fail = failed(i)
        if rel == "match":
            if fail and _inferred(inten[i]):
                add("unknown", [i, c], inten[i], inferred=True, counterexample=fail.get("counterexample"), host_replay=fail.get("host_replay"),
                    note=f"{INFERRED} (Agent 1 card {c} claimed it too and was wrong)")
            elif fail:
                add("bug", [i, c], inten[i], counterexample=fail.get("counterexample"), host_replay=fail.get("host_replay"),
                    note=_with_assumed(f"agreed card violated by the host: Agent 1 card {c} was wrong", inten[i]))
            else:
                add("both", [c, i], inten[i])
                held([c, i], inten[i])
        elif rel == "current_stronger":
            add("gap", [c, i], inten[i], prove=i, note=r.get("note") or f"{c} (current) is stronger than {i} (intended); the weaker one is proven")
            if not fail:
                held([c, i], inten[i])
        elif rel == "intended_stronger":
            if fail and _inferred(inten[i]):
                add("gap", [c, i], cur[c], inferred=True, prove=c, counterexample=fail.get("counterexample"), host_replay=fail.get("host_replay"),
                    note=f"{i} (intended) is stronger than {c} (current); {INFERRED}. The weaker current card is proven")
            elif fail:
                add("bug", [i, c], inten[i], counterexample=fail.get("counterexample"), host_replay=fail.get("host_replay"),
                    note=_with_assumed(f"intended card {i} is stronger than {c} and the host violates it", inten[i]))
            else:
                add("gap", [c, i], cur[c], prove=c, note=r.get("note") or f"{i} (intended) is stronger than {c} (current); the weaker one is proven")
                held([c, i], inten[i])

    full_cards = [c for c, card in cur.items() if card.get("full_spec")] + [i for i, card in inten.items() if card.get("full_spec")]
    for d in open_diffs:
        aspect = " ".join(str(d.get("aspect") or "").split()) or "an aspect of the full spec"
        add("only_current", full_cards, {"then": f"{aspect}: the code does this: {d.get('current')}. No source decides; "
                                                  f"an independent reading assumed: {d.get('intended')}."},
            question={"aspect": aspect, "current": d.get("current"), "intended": d.get("intended")},
            label="open question: no source decides", note=QUESTION)

    for cid, card in cur.items():
        if cid in related_cur:
            continue
        if cid in superseded:
            sup = superseded[cid]
            add("superseded", [cid], card, by=sup.get("by"), note=sup.get("reason"))
            keeps = str(sup.get("keeps") or "").strip()
            if keeps:  # ADR-0001 rule 22: the part of the card that still holds stays visible
                add("only_current", [cid], {"then": keeps}, kept_from=cid, label="current behaviour, not confirmed as intended",
                    note=f"the part of {cid} that still holds after it was superseded by {sup.get('by')}")
        else:
            add("only_current", [cid], card, label="current behaviour, not confirmed as intended")

    for iid, card in inten.items():
        if iid in related_int:
            continue
        chk = checks.get(iid, {})
        res = results.get(iid)
        if chk.get("contradicts"):
            add("unwanted", [iid], card, source=chk["contradicts"], note=chk.get("reason"))
        elif res and res.get("status") == "fail" and _inferred(card):
            add("unknown", [iid], card, inferred=True, counterexample=res.get("counterexample"), host_replay=res.get("host_replay"), note=INFERRED)
        elif res and res.get("status") == "fail":
            add("bug", [iid], card, counterexample=res.get("counterexample"), host_replay=res.get("host_replay"),
                note=_with_assumed(None, card))
        elif chk.get("testable") is False or (res and res.get("status") == "untestable"):
            add("unknown", [iid], card, note=chk.get("reason"))
        elif res and res.get("status") == "pass":
            add("candidate", [iid], card)
            held([iid], card)
        elif res and res.get("status") == "error":
            add("unknown", [iid], card, note=f"property test errored: {res.get('error', '')}".strip())
        else:
            add("pending", [iid], card, note="no property-test result yet")
    return outcomes


def review_mode(rdir: Path) -> str:
    mode = load_json(rdir / "config.json", {}).get("review", "focused")
    return mode if mode in MODES else "focused"


def run_classify(udir: Path, unit: str) -> list[dict]:
    current, intended, matching, props = load_unit_inputs(udir)
    outcomes = classify(unit, current, intended, matching, props, review_mode(udir.parent.parent))
    dump_json(udir / "outcomes.json", outcomes)
    return outcomes
