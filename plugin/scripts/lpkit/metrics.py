"""Run metrics (spec §11). Cost is filled in by whoever can measure it (e.g. the eval harness)."""
from __future__ import annotations

import json
from collections import Counter


def review_groups(outcomes: list[dict]) -> list[list[dict]]:
    """Owner-review outcomes grouped into the items the owner actually reads.

    bug! outcomes with the same counterexample are one item (one cause, several statements);
    every other outcome is an item of its own. Order follows the outcomes.
    """
    groups: list[list[dict]] = []
    by_cex: dict[str, list[dict]] = {}
    for o in outcomes:
        if not o.get("owner_review"):
            continue
        cex = o.get("counterexample")
        if o.get("outcome") == "bug" and cex is not None:
            key = json.dumps(cex, sort_keys=True, ensure_ascii=False)
            if key in by_cex:
                by_cex[key].append(o)
                continue
            by_cex[key] = [o]
            groups.append(by_cex[key])
        else:
            groups.append([o])
    return groups


KEPT = {"only_current", "gap", "unwanted", "unknown"}


def is_kept(o: dict) -> bool:
    """An outcome the focused review mode lists without asking: no source says the code is wrong."""
    return o.get("outcome") in KEPT and not o.get("owner_review")


def is_proven(stmt: dict) -> bool:
    """Marked proven, and not refuted by Lean's axiom check (`lp spec axioms`)."""
    proof = stmt.get("proof") if isinstance(stmt.get("proof"), dict) else {}
    return proof.get("status") == "proven" and proof.get("axioms_ok") is not False


def compute(units: list[dict], sorry_hits: list[str], open_items: list[dict]) -> dict:
    outcome_counts: Counter[str] = Counter()
    cards_total = 0
    matched: set[tuple[str, str]] = set()
    statements = []
    entry = [u for u in units if u.get("kind") == "entry"]
    full_proven = 0
    mutation = {}
    review_load = {}
    for u in units:
        for o in u.get("outcomes", []):
            outcome_counts[o["outcome"]] += 1
        cards = u.get("cards", {})
        cards_total += len(cards.get("current", [])) + len(cards.get("intended", []))
        for r in u.get("matching", {}).get("relations", []):
            if r.get("relation") == "match":
                matched.add((u["name"], r["current"]))
                matched.add((u["name"], r["intended"]))
        stmts = u.get("statements", [])
        statements += stmts
        if u.get("kind") == "entry" and any(
            s.get("kind") == "full_functional" and is_proven(s) for s in stmts
        ):
            full_proven += 1
        if u.get("mutation"):
            mutation[u["name"]] = u["mutation"].get("score")
        owner = len(review_groups(u.get("outcomes", [])))
        owner += len(u.get("source_conflicts", []))
        owner += sum(1 for i in open_items if i.get("unit") == u["name"])
        owner += len((u.get("port") or {}).get("unexplained_differences", []))
        review_load[u["name"]] = owner
    proven = sum(1 for s in statements if is_proven(s))
    return {
        "agreement_rate": round(len(matched) / cards_total, 4) if cards_total else None,
        "outcome_counts": dict(sorted(outcome_counts.items())),
        "statements": len(statements),
        "proven": proven,
        "proof_rate": round(proven / len(statements), 4) if statements else None,
        "sorry_count": len(sorry_hits),
        "full_spec_coverage": round(full_proven / len(entry), 4) if entry else None,
        "mutation_score": mutation,
        "open_items": len(open_items),
        "owner_review_load": review_load,
        "kept_as_is": sum(1 for u in units for o in u.get("outcomes", []) if is_kept(o)),
        "cost": None,
    }
