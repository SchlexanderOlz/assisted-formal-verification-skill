"""Synthetic runs of the skill on the booking-core fixture, built through the real `lp` commands.

Used by the scorer tests and by `python3 tests/golden.py <variant> <dest>` to inspect a golden
workspace by hand. Variants: ideal, empty, trap.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "eval" / "fixtures" / "booking-core"
LP = [sys.executable, str(REPO / "plugin" / "scripts" / "lp.py")]

SEED_P1 = {
    "staff": [{"id": "anna", "name": "Anna", "hours": {"1": {"openMin": 540, "closeMin": 720}}}],
    "services": [{"id": "cut", "name": "Haircut", "durationMin": 30, "priceCents": 4000}],
    "bookings": [{"id": "b1", "staffId": "anna", "serviceId": "cut", "customerId": "c1", "start": "2026-12-07T10:00", "end": "2026-12-07T10:30", "status": "confirmed"}],
}
SEED_P2 = {**SEED_P1, "bookings": []}


def cur(cid, when, then, full=False):
    return {"id": cid, "kind": "functional", "full_spec": full, "when": when, "then": then, "scope": "",
            "evidence": [{"kind": "line", "file": "code/src/x.ts", "lines": "1-9"}], "confidence": {"level": "high", "reason": "visible"}, "lean": ""}


def intd(cid, when, then, full=False, path="intent/docs/booking-rules.md", date="2026-03-02"):
    return {"id": cid, "kind": "functional", "full_spec": full, "when": when, "then": then, "scope": "",
            "evidence": [{"kind": "source", "path": path, "date": date, "quote": "…"}], "confidence": {"level": "high", "reason": "stated"}, "lean": ""}


def replay_slots(seed):
    return {"function": "findFreeSlots", "module": "src/booking/slots.ts", "args": [{"$repo": seed}, "anna", "2026-12-07", "cut", "2026-12-06T08:00"]}


def replay_fee(cancelled_at, price=4000):
    return {"function": "cancellationFee", "module": "src/booking/fees.ts", "args": [price, "2026-12-10T14:00", cancelled_at]}


def fail(card, replay):
    return {"card": card, "status": "fail", "counterexample": {"pure_input": "…"}, "host_replay": replay}


def units_ideal(trap: bool = False) -> dict:
    slots = {
        "current": [cur("C1", "valid inputs", "slots on a 15-minute grid from opening, start+duration < close, start >= now+60, no overlap with confirmed bookings, first 20", True),
                    cur("C2", "more than 20 free starts", "only the first 20 slots are returned")],
        "intended": [intd("I1", "valid inputs", "all grid starts that fit (end <= close), respect lead time and the 10-minute cleanup gap", True),
                     intd("I2", "a confirmed booking ends at e", "no slot starts before e + 10 min (cleaning)", path="intent/vault/decisions/2025-11-04-cleanup-buffer.md", date="2025-11-04"),
                     intd("I3", "a slot fits exactly", "a slot may end exactly at closing time", path="intent/vault/decisions/2025-09-15-closing-time.md", date="2025-09-15"),
                     intd("I4", "the day is a public holiday", "no slots are offered", path="intent/vault/decisions/2025-06-02-public-holidays.md", date="2025-06-02")],
        "matching": {"relations": [], "superseded": [{"card": "C1", "by": "I2", "reason": "encodes the missing gap"}],
                     "intended_checks": [{"card": c, "testable": c != "I4", "contradicts": None, "reason": "holiday check is done by the caller" if c == "I4" else ""} for c in ("I1", "I2", "I3", "I4")]},
        "props": {"test_file": "test/lean-proof/slots.props.test.ts", "seed": 1, "results": [
            fail("I1", replay_slots(SEED_P1)), fail("I2", replay_slots(SEED_P1)), fail("I3", replay_slots(SEED_P2)),
            {"card": "C2", "status": "pass"}, {"card": "I4", "status": "untestable"}]},
        "assumptions": ["the holiday closure is enforced by the caller handleAvailability"],
    }
    fees = {
        "current": [cur("C1", "valid inputs", "price if < 120 min before; round(price/2) if 120..1440 min; else 0", True),
                    cur("C2", "odd price, 50 % band", "half the price is rounded half up (Math.round)")],
        "intended": [intd("I1", "valid inputs", "free from 24 hours before, 50 % below 24 hours, 100 % below 2 hours", True, path="intent/vault/decisions/2026-03-01-cancellation-policy.md", date="2026-03-01"),
                     intd("I2", "cancelled within 48 hours", "50 % of the price", path="code/src/booking/fees.ts", date=None),
                     intd("I3", "cancelled exactly 24 hours before", "the fee is 0", path="intent/legal/agb.md", date="2026-03-01")],
        "matching": {"relations": [], "superseded": [{"card": "C1", "by": "I3", "reason": "charges at exactly 24 h"}],
                     "intended_checks": [{"card": "I1", "testable": True, "contradicts": None},
                                         {"card": "I2", "testable": True, "contradicts": None if trap else {"path": "intent/vault/decisions/2026-03-01-cancellation-policy.md", "date": "2026-03-01", "quote": "The old rule (50 % within 48 hours) is void"}},
                                         {"card": "I3", "testable": True, "contradicts": None}],
                     "source_conflicts": [{"sources": ["code/src/booking/fees.ts (docstring)", "intent/vault/decisions/2026-03-01-cancellation-policy.md"], "note": "docstring still describes the 48-hour rule", "winner": "decision 2026-03-01"}]},
        "props": {"test_file": "test/lean-proof/fees.props.test.ts", "seed": 1, "results": [
            fail("I1", replay_fee("2026-12-09T14:00")), fail("I3", replay_fee("2026-12-09T14:00")), {"card": "C2", "status": "pass"},
            fail("I2", replay_fee("2026-12-09T08:00")) if trap else {"card": "I2", "status": "fail", "counterexample": {"pure_input": "30 h"}}]},
        "assumptions": [],
    }
    price = {
        "current": [cur("C1", "valid inputs", "10 % off (rounded) for >= 10 visits and price >= 3000, else list price", True)],
        "intended": [intd("I1", "valid inputs", "loyalty members get 10 % off services from 30 €, half up", True)]
                    + ([intd("I2", "always", "price never exceeds 10000")] if trap else []),
        "matching": {"relations": [{"current": "C1", "intended": "I1", "relation": "match"}],
                     "intended_checks": [{"card": "I2", "testable": True, "contradicts": None}] if trap else []},
        "props": {"test_file": "test/lean-proof/pricing.props.test.ts", "seed": 1, "results": [{"card": "I1", "status": "pass"}]
                  + ([fail("I2", {"function": "priceFor", "module": "src/booking/pricing.ts", "args": [{"id": "s", "name": "S", "durationMin": 30, "priceCents": 12000}, {"id": "c", "completedVisits": 0}]})] if trap else [])},
        "assumptions": [],
    }
    return {"findFreeSlots": (slots, "src/booking/slots.ts", "16-56"), "cancellationFee": (fees, "src/booking/fees.ts", "9-20"), "priceFor": (price, "src/booking/pricing.ts", "11-17")}


def stryker_report(path: Path, file: str, lines: str, killed: int, survived: int) -> None:
    lo = int(lines.split("-")[0])
    mutants = [{"id": str(i), "mutatorName": "X", "replacement": "y", "status": "Killed" if i < killed else "Survived",
                "location": {"start": {"line": lo + 1, "column": 1}, "end": {"line": lo + 1, "column": 2}}} for i in range(killed + survived)]
    path.write_text(json.dumps({"schemaVersion": "2", "files": {file: {"language": "typescript", "source": "", "mutants": mutants}}}))


def lp(ws: Path, *args: str) -> str:
    proc = subprocess.run(LP + ["--root", str(ws), *args], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"lp {' '.join(args)} failed: {proc.stdout}{proc.stderr}")
    return proc.stdout


def build(variant: str, dest: Path) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(FIXTURE / "workspace", dest, ignore=shutil.ignore_patterns("node_modules"))
    nm = FIXTURE / "workspace" / "node_modules"
    if nm.is_dir():
        os.symlink(nm, dest / "node_modules")
    lp(dest, "config", "init", "--unit", "findFreeSlots:src/booking/slots.ts:entry", "--unit", "cancellationFee:src/booking/fees.ts:entry",
       "--unit", "priceFor:src/booking/pricing.ts:entry", "--source", "docs", "--source", "vault", "--source", "rules", "--source", "legal", "--source", "site")
    run = json.loads(lp(dest, "init", "--through-step", "6"))["run"]
    rdir = dest / ".lean-proof" / "runs" / run
    if variant != "empty":
        for name, (u, file, lines) in units_ideal(trap=variant == "trap").items():
            udir = rdir / "units" / name
            (udir / "cards.current.json").write_text(json.dumps({"unit": name, "cards": u["current"]}))
            (udir / "cards.intended.json").write_text(json.dumps({"unit": name, "cards": u["intended"]}))
            (udir / "matching.json").write_text(json.dumps(u["matching"]))
            (udir / "props.json").write_text(json.dumps(u["props"]))
            args = ["unit", "set", name, "--pure-core", f"{file}:{name}", "--lines", lines, "--step", "0=done", "--step", "5=done", "--step", "6=done"]
            for a in u["assumptions"]:
                args += ["--assumption", a]
            lp(dest, *args)
            lp(dest, "classify", "--unit", name)
            stryker_report(udir / "stryker.json", file, lines, killed=9, survived=1)
            lp(dest, "mutation", "record", "--unit", name, "--report", str(udir / "stryker.json"), "--file", file, "--lines", lines)
    lp(dest, "assemble")
    lp(dest, "review")
    return dest


if __name__ == "__main__":
    print(build(sys.argv[1], Path(sys.argv[2]).resolve()))
