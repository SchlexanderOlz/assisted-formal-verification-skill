"""Step 11: what the proofs rest on, checked by Lean itself (the check behind `#print axioms`).

`lp spec axioms` imports every Bridge module into a scratch file and asks Lean, for every theorem
in them, which axioms it depends on (`collectAxioms`) and which spec statement it proves (a
theorem whose type is exactly that statement). A proof counts only if it rests on nothing beyond
Lean's three standard axioms. That catches what a text search can't: `sorry`/`admit`
(`sorryAx`), an axiom in any file or form (`private axiom`, an attribute in front), the axioms
Aeneas writes into Generated/ for std items without a model, and `native_decide`
(`Lean.ofReduceBool`: it trusts the compiler).

With `--run`, every statement a unit marks `proven` must name its theorem (`proof.theorem`, the
full Lean name), and that theorem must prove exactly that statement on the standard axioms. The
result goes to `<run>/axioms.json` with a hash of the Lean sources it checked; `lp assemble`
treats it as stale once Spec/, Generated/ or Bridge/ change.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from .common import die, dump_json, load_json, now_iso
from .spec import lean_base, load_spec, lock_path, statement_decls

STANDARD = ("propext", "Classical.choice", "Quot.sound")

# One JSON line per Bridge theorem (its axioms, the statement it proves) and per spec statement
# (a `def … : Prop` in a `Spec.….Statements` module or below one). Checked with Lean v4.36.0.
SCRIPT = """\
import Lean
__IMPORTS__

open Lean in
#eval show CoreM Unit from do
  let env ← getEnv
  let names := env.header.moduleNames
  let data := env.header.moduleData
  for i in [0:names.size] do
    let m := names[i]!
    let bridge := (`Bridge).isPrefixOf m
    let spec := (`Spec).isPrefixOf m && (m.components.contains `Statements)
    if !(bridge || spec) then continue
    for c in data[i]!.constNames do
      match env.find? c with
      | some (.thmInfo t) =>
        if bridge then
          let axs ← collectAxioms c
          let proves := match t.type.consumeMData with
            | .const n _ => n.toString
            | _ => ""
          IO.println (Json.compress <| Json.mkObj [("kind", "theorem"), ("name", toJson c.toString),
            ("module", toJson m.toString), ("proves", toJson proves),
            ("axioms", toJson (axs.map (·.toString)))])
      | some (.defnInfo d) =>
        if spec && d.type.consumeMData == .sort .zero then
          IO.println (Json.compress <| Json.mkObj [("kind", "statement"), ("name", toJson c.toString),
            ("module", toJson m.toString)])
      | _ => pure ()
"""


def bridge_modules(lean_dir: Path) -> list[str]:
    mods = ["Bridge"] if (lean_dir / "Bridge.lean").is_file() else []
    base = lean_dir / "Bridge"
    if base.is_dir():
        mods += sorted(".".join(p.relative_to(lean_dir).with_suffix("").parts)
                       for p in base.rglob("*.lean") if ".lake" not in p.parts)
    return mods


def sources_hash(lean_dir: Path) -> str:
    """Hash of every .lean file the proofs depend on, to tell a stale check from a current one."""
    h = hashlib.sha256()
    for layer in ("Spec", "Generated", "Bridge"):
        files = [lean_dir / f"{layer}.lean"] + (sorted((lean_dir / layer).rglob("*.lean")) if (lean_dir / layer).is_dir() else [])
        for f in files:
            if f.is_file() and ".lake" not in f.parts:
                h.update(str(f.relative_to(lean_dir)).encode() + b"\x00" + f.read_bytes() + b"\x00")
    return h.hexdigest()[:16]


def parse(stdout: str) -> list[dict]:
    rows = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and row.get("kind") in ("theorem", "statement"):
            rows.append(row)
    return rows


def collect(lean_dir: Path, timeout: int = 1800) -> list[dict]:
    """Ask Lean for every Bridge theorem's axioms and every spec statement."""
    mods = bridge_modules(lean_dir)
    if not mods:
        return []
    with tempfile.TemporaryDirectory(prefix="lp-axioms-") as tmp:
        script = Path(tmp) / "Axioms.lean"
        script.write_text(SCRIPT.replace("__IMPORTS__", "\n".join(f"import {m}" for m in mods)), encoding="utf-8")
        try:
            proc = subprocess.run(["lake", "env", "lean", str(script)], cwd=lean_dir, capture_output=True,
                                  text=True, timeout=timeout)
        except FileNotFoundError:
            die("lake not found: put the proof toolchain on PATH (see references/toolchain.md)")
    if proc.returncode != 0:
        die("Lean could not load the Bridge modules (run `lake build` first):\n" + (proc.stderr or proc.stdout)[-4000:])
    return parse(proc.stdout)


def claims_from_run(rdir: Path) -> list[dict]:
    """The statements a run marks proven, with the theorem it names for each."""
    out = []
    units = rdir / "units"
    for udir in sorted(p for p in units.iterdir() if p.is_dir()) if units.is_dir() else []:
        for s in load_json(udir / "statements.json", []):
            proof = s.get("proof") if isinstance(s.get("proof"), dict) else {}
            if proof.get("status") == "proven":
                out.append({"unit": udir.name, "statement": s.get("name"), "theorem": proof.get("theorem")})
    return out


def evaluate(rows: list[dict], statements: list[str], claims: list[dict]) -> dict:
    theorems = [r for r in rows if r.get("kind") == "theorem"]
    by_name = {t["name"]: t for t in theorems}
    known = sorted(set(statements) | {r["name"] for r in rows if r.get("kind") == "statement"})

    def extra(t: dict) -> list[str]:
        return [a for a in t.get("axioms", []) if a not in STANDARD]

    clean = [t for t in theorems if not extra(t)]
    proven_by = {s: sorted(t["name"] for t in clean if t.get("proves") == s) for s in known}
    checked = []
    for c in claims:
        t = by_name.get(c.get("theorem") or "")
        if not c.get("theorem"):
            why = "no theorem named in proof.theorem"
        elif t is None:
            why = f"theorem {c['theorem']} not found in the Bridge modules"
        elif t.get("proves") != c.get("statement"):
            why = (f"theorem {c['theorem']} proves {t.get('proves') or 'something else'}, not {c.get('statement')} "
                   "(its type must be exactly the statement)")
        elif extra(t):
            why = "depends on " + ", ".join(extra(t))
        else:
            why = None
        checked.append({**c, "ok": why is None, **({"why": why} if why else {})})
    bad = [{"theorem": t["name"], "axioms": extra(t)} for t in theorems if extra(t)]
    return {
        "standard_axioms": list(STANDARD),
        "theorems": len(theorems),
        "extra_axioms": bad,
        "statements": len(known),
        "proven": sorted(s for s, v in proven_by.items() if v),
        "unproven": sorted(s for s, v in proven_by.items() if not v),
        "claims": checked,
        "pass": not bad and all(c["ok"] for c in checked),
    }


def claims(root: Path, cfg: dict) -> list[str]:
    """The frozen statements that are claims to prove (not the predicates statements use)."""
    lock = load_json(lock_path(root, cfg), {}) or {}
    predicates = {d.name for d in statement_decls(load_spec(root, cfg)) if not d.is_claim}
    return sorted(n for n in (lock.get("statements") or {}) if n not in predicates)


def check(root: Path, cfg: dict, rdir: Path | None = None, timeout: int = 1800) -> dict:
    lean_dir = lean_base(root, cfg)
    res = evaluate(collect(lean_dir, timeout), claims(root, cfg),
                   claims_from_run(rdir) if rdir is not None else [])
    res["sources_hash"] = sources_hash(lean_dir)
    if rdir is not None:
        dump_json(rdir / "axioms.json", {**res, "checked_at": now_iso()})
    return res


def summary(res: dict) -> tuple[str, bool]:
    lines = []
    for b in res["extra_axioms"]:
        lines.append(f"FAIL {b['theorem']} depends on {', '.join(b['axioms'])}")
    for c in res["claims"]:
        if not c["ok"]:
            lines.append(f"FAIL {c.get('unit')}: {c.get('statement')} is marked proven, but {c['why']}")
    std = ", ".join(res["standard_axioms"])
    if res["pass"]:
        lines.append(f"axioms ok: {res['theorems']} theorems rest only on {std}; "
                     f"{len(res['proven'])} of {res['statements']} statements proven"
                     + (f"; {len(res['claims'])} claims confirmed" if res["claims"] else ""))
    if res["unproven"]:
        lines.append("not proven: " + ", ".join(res["unproven"]))
    return "\n".join(lines), res["pass"]
