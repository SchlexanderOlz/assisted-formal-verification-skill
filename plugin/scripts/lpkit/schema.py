"""Small structural validators (no external dependencies).

Each validator returns a list of human-readable problems; an empty list means valid.
The formats are documented in skills/verify/references/run-layout.md.
"""
from __future__ import annotations

import re
from typing import Any

CARD_KINDS = {"functional", "invariant", "boundary", "panic-free"}
CONFIDENCE = {"high", "medium", "low"}
RELATIONS = {"match", "current_stronger", "intended_stronger"}
PROP_STATUS = {"pass", "fail", "error", "untestable"}
OUTCOMES = {"both", "only_current", "gap", "unwanted", "bug", "candidate", "unknown", "superseded", "pending"}
PROOF_STATUS = {"proven", "open", "not_attempted", "not_run"}
VERDICTS = {"match", "mismatch", "not_run"}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _req(obj: dict, keys: list[str], where: str, out: list[str]) -> None:
    for k in keys:
        if k not in obj:
            out.append(f"{where}: missing '{k}'")


def validate_cards(doc: Any, role: str) -> list[str]:
    out: list[str] = []
    prefix = "C" if role == "current" else "I"
    if not isinstance(doc, dict) or not isinstance(doc.get("cards"), list):
        return ["answer must be an object with a 'cards' list"]
    ids = set()
    full = 0
    for i, card in enumerate(doc["cards"]):
        where = f"cards[{i}]"
        if not isinstance(card, dict):
            out.append(f"{where}: not an object")
            continue
        _req(card, ["id", "kind", "when", "then", "evidence", "confidence"], where, out)
        cid = str(card.get("id", ""))
        if not re.fullmatch(rf"{prefix}\d+", cid):
            out.append(f"{where}: id must look like {prefix}1, {prefix}2, … (got {cid!r})")
        if cid in ids:
            out.append(f"{where}: duplicate id {cid}")
        ids.add(cid)
        if card.get("kind") not in CARD_KINDS:
            out.append(f"{where}: kind must be one of {sorted(CARD_KINDS)}")
        if card.get("full_spec") is True:
            full += 1
        conf = card.get("confidence")
        if not isinstance(conf, dict) or conf.get("level") not in CONFIDENCE:
            out.append(f"{where}: confidence must be {{'level': high|medium|low, 'reason': …}}")
        ev = card.get("evidence")
        if not isinstance(ev, list) or not ev:
            out.append(f"{where}: evidence must be a non-empty list")
        else:
            for j, e in enumerate(ev):
                kind = e.get("kind") if isinstance(e, dict) else None
                if role == "current" and kind not in ("line", "test"):
                    out.append(f"{where}.evidence[{j}]: Agent 1 evidence is 'line' or 'test'")
                if role == "intended" and kind != "source":
                    out.append(f"{where}.evidence[{j}]: Agent 2 evidence is 'source' (with path, date, quote)")
                if role == "intended" and kind == "source":
                    date = e.get("date")
                    if date is not None and not DATE_RE.match(str(date)):
                        out.append(f"{where}.evidence[{j}]: date must be YYYY-MM-DD or null")
    if full > 1:
        out.append("at most one card may have full_spec: true")
    return out


def validate_matching(doc: Any, current_ids: set[str], intended_ids: set[str]) -> list[str]:
    out: list[str] = []
    if not isinstance(doc, dict):
        return ["matching.json must be an object"]
    for i, r in enumerate(doc.get("relations", [])):
        where = f"relations[{i}]"
        _req(r, ["current", "intended", "relation"], where, out)
        if r.get("relation") not in RELATIONS:
            out.append(f"{where}: relation must be one of {sorted(RELATIONS)}")
        if r.get("current") not in current_ids:
            out.append(f"{where}: unknown current card {r.get('current')!r}")
        if r.get("intended") not in intended_ids:
            out.append(f"{where}: unknown intended card {r.get('intended')!r}")
    for i, c in enumerate(doc.get("intended_checks", [])):
        where = f"intended_checks[{i}]"
        _req(c, ["card", "testable"], where, out)
        if c.get("card") not in intended_ids:
            out.append(f"{where}: unknown intended card {c.get('card')!r}")
        con = c.get("contradicts")
        if con is not None:
            if not isinstance(con, dict) or "path" not in con:
                out.append(f"{where}: contradicts must be null or {{path, date, quote}}")
            elif con.get("date") is not None and not DATE_RE.match(str(con.get("date"))):
                out.append(f"{where}: contradicts.date must be YYYY-MM-DD")
    for i, s in enumerate(doc.get("superseded", [])):
        where = f"superseded[{i}]"
        _req(s, ["card", "by"], where, out)
        if s.get("card") not in current_ids:
            out.append(f"{where}: unknown current card {s.get('card')!r}")
        if "keeps" in s and not isinstance(s["keeps"], str):
            out.append(f"{where}: 'keeps' must be a sentence (the part of the card that still holds, with its condition)")
    for i, s in enumerate(doc.get("source_conflicts", [])):
        if not isinstance(s, dict) or "note" not in s:
            out.append(f"source_conflicts[{i}]: needs at least a 'note'")
    return out


def validate_props(doc: Any, card_ids: set[str]) -> list[str]:
    out: list[str] = []
    if not isinstance(doc, dict) or not isinstance(doc.get("results"), list):
        return ["props.json must be an object with a 'results' list"]
    _req(doc, ["test_file", "seed"], "props", out)
    for i, r in enumerate(doc["results"]):
        where = f"results[{i}]"
        _req(r, ["card", "status"], where, out)
        if r.get("card") not in card_ids:
            out.append(f"{where}: unknown card {r.get('card')!r}")
        if r.get("status") not in PROP_STATUS:
            out.append(f"{where}: status must be one of {sorted(PROP_STATUS)}")
        if r.get("status") == "fail":
            if not r.get("counterexample"):
                out.append(f"{where}: a failing property needs a counterexample")
            rep = r.get("host_replay")
            if rep is not None and (not isinstance(rep, dict) or "function" not in rep or "args" not in rep):
                out.append(f"{where}: host_replay must be {{function, module, args}}")
    return out


def validate_statements(doc: Any) -> list[str]:
    out: list[str] = []
    if not isinstance(doc, list):
        return ["statements.json must be a list"]
    for i, s in enumerate(doc):
        where = f"statements[{i}]"
        _req(s, ["name", "kind", "cards"], where, out)
        if s.get("kind") not in ("full_functional", "property", "lemma"):
            out.append(f"{where}: kind must be full_functional | property | lemma")
        bt = s.get("back_translation", {}).get("verdict", "not_run") if isinstance(s.get("back_translation"), dict) else "not_run"
        if bt not in VERDICTS:
            out.append(f"{where}: back_translation.verdict must be one of {sorted(VERDICTS)}")
        proof = s.get("proof", {}).get("status", "not_run") if isinstance(s.get("proof"), dict) else "not_run"
        if proof not in PROOF_STATUS:
            out.append(f"{where}: proof.status must be one of {sorted(PROOF_STATUS)}")
        if proof == "proven" and not (isinstance(s["proof"].get("theorem"), str) and s["proof"]["theorem"]):
            out.append(f"{where}: a proven statement names its theorem in proof.theorem (full Lean name)")
    return out


def validate_run(doc: Any) -> list[str]:
    out: list[str] = []
    if not isinstance(doc, dict):
        return ["run.json must be an object"]
    _req(doc, ["schema_version", "run_id", "units", "metrics"], "run", out)
    for i, u in enumerate(doc.get("units", [])):
        where = f"units[{i}]"
        _req(u, ["name", "kind", "outcomes"], where, out)
        for j, o in enumerate(u.get("outcomes", [])):
            if o.get("outcome") not in OUTCOMES:
                out.append(f"{where}.outcomes[{j}]: unknown outcome {o.get('outcome')!r}")
        out += [f"{where}.{p}" for p in validate_statements(u.get("statements", []))]
    return out
