"""Sections: where a unit's Lean files live (ADR-0001 rule 27).

    verification/lean/Spec/<Section>/<Unit>/Defs.lean
    verification/lean/Spec/<Section>/<Unit>/Statements.lean   (or Statements/<Group>.lean when large)
    verification/lean/Spec/<Section>/Common.lean              definitions several units share
    verification/lean/Bridge/<Section>/<Unit>/…               proofs (Bridge/<Section>/Common.lean: shared lemmas)

with the namespaces `Spec.<Section>.<Unit>` and `Bridge.<Section>.<Unit>`. A section is a domain
area (Booking, Pricing, Billing); `<Unit>` is the unit's name with its first letter upper-cased.
Each unit's section is kept in verification/lean-proof.toml (`section = "…"` in its [[units]]
entry), so later runs reuse it and the owner can rename it there.

Repositories from before sections have Spec/<Unit>/ directly. `lp spec move` puts a unit into its
section (or into a renamed one): it moves the files, renames the namespaces in Spec/ and Bridge/,
updates the hash stamps and the lock. It runs only when the spec layer matches its lock, so a
move never re-freezes a changed statement, and it restores everything if the result doesn't
check out.
"""
from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from . import spec as speclib
from .common import CONFIG_REL, LpError, die, dump_json, load_json, now_iso, rel

SECTION_RE = re.compile(r"[A-Z][A-Za-z0-9]*")


def lean_unit_name(unit: str) -> str:
    """The unit's folder and namespace component: its name with the first letter upper-cased."""
    return unit[:1].upper() + unit[1:]


def check_section(section: str | None) -> str:
    if not section or not SECTION_RE.fullmatch(section):
        die(f"section {section!r}: one word in PascalCase naming a domain area, e.g. Booking, Pricing, Billing")
    return section


def unit_paths(section: str, unit: str) -> dict:
    u = lean_unit_name(unit)
    return {"section": section, "spec": f"Spec/{section}/{u}", "namespace": f"Spec.{section}.{u}",
            "bridge": f"Bridge/{section}/{u}", "bridge_namespace": f"Bridge.{section}.{u}"}


def config_units(cfg: dict) -> dict[str, dict]:
    """Configured units by their Lean name."""
    return {lean_unit_name(u["name"]): u for u in cfg.get("units", []) if isinstance(u, dict) and u.get("name")}


def set_config_section(root: Path, unit: str, section: str) -> bool:
    """Write `section = "…"` into the unit's [[units]] entry of lean-proof.toml (text edit, keeps comments)."""
    path = root / CONFIG_REL
    if not path.is_file():
        return False
    lines = path.read_text(encoding="utf-8").splitlines()
    name_re = re.compile(r'\s*name\s*=\s*"' + re.escape(unit) + r'"\s*(#.*)?$')
    for i, line in enumerate(lines):
        if not name_re.match(line):
            continue
        headers = [j for j in range(i + 1) if lines[j].strip().startswith("[")]
        if not headers or lines[headers[-1]].strip() != "[[units]]":
            continue
        end = next((j for j in range(i + 1, len(lines)) if lines[j].strip().startswith("[")), len(lines))
        for j in range(headers[-1] + 1, end):
            if re.match(r"\s*section\s*=", lines[j]):
                lines[j] = f'section = "{section}"'
                break
        else:
            lines.insert(i + 1, f'section = "{section}"')
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return True
    return False


def _folder(parts: tuple[str, ...]) -> tuple[str, ...]:
    """The unit folder of a statements file's path parts (relative to Spec/)."""
    return parts[: parts.index("Statements")] if "Statements" in parts[:-1] else parts[:-1]


def statement_units(root: Path, cfg: dict) -> list[dict]:
    """Every unit with statements, and where it lives (section None: the old layout Spec/<Unit>/)."""
    base = speclib.spec_dir(root, cfg)
    found: dict[tuple, dict] = {}
    for f in sorted(base.rglob("*.lean")) if base.is_dir() else []:
        parts = f.relative_to(base).parts
        if not speclib.is_statement_file(str(f)):
            continue
        folder = _folder(parts)
        if not folder:
            continue
        section = None if len(folder) == 1 else "/".join(folder[:-1])
        found.setdefault((section, folder[-1]), {"lean_unit": folder[-1], "section": section,
                                                 "path": rel(root, base.joinpath(*folder))})
    return list(found.values())


def section_of(root: Path, cfg: dict, file: str) -> tuple[str | None, str | None]:
    """(section, Lean unit) of a spec-layer file, from its path."""
    try:
        parts = (root / file).resolve().relative_to(speclib.spec_dir(root, cfg).resolve()).parts
    except ValueError:
        return None, None
    folder = _folder(parts)
    if not folder:
        return None, None
    return (None if len(folder) == 1 else "/".join(folder[:-1])), folder[-1]


def layout(root: Path, cfg: dict) -> list[dict]:
    """Each unit's place and what to do about it: units outside a section, or in another section
    than lean-proof.toml says, are moved with `lp spec move`."""
    conf = config_units(cfg)
    rows = []
    for r in statement_units(root, cfg):
        c = conf.get(r["lean_unit"])
        want = (c or {}).get("section")
        name = c["name"] if c else r["lean_unit"]
        if r["section"] is None or "/" in (r["section"] or "") or (want and want != r["section"]):
            action = f"lp spec move --unit {name} --section {want or '<Section>'}"
        elif not want and c:
            action = f"lp spec move --unit {name} --section {r['section']}   (records the section in lean-proof.toml)"
        else:
            action = None
        rows.append({**r, "config_unit": c["name"] if c else None, "config_section": want, "action": action})
    return rows


def _token(old: str) -> re.Pattern:
    """`old` as a whole name or name prefix (`Spec.X` in `Spec.X.foo`, not in `Spec.XY` or `A.Spec.X`).

    `!` and `?` belong to a name only after a name character (`get!`); before a name they are
    operators: `!Spec.X.f` is "not f" and must be renamed."""
    return re.compile(r"(?:(?<=_root_\.)|(?<![\w'.])(?<![\w'][!?]))" + re.escape(old) + r"(?![\w'!?])")


def _leftovers(files: list[Path], olds: list[str], root: Path) -> list[str]:
    """Any old name still written somewhere after the rename (as a name or name prefix)."""
    pats = [re.compile(r"(?<![\w'])" + re.escape(old) + r"(?![\w'!?])") for old in olds]
    hits = []
    for f in files:
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if any(p.search(line) for p in pats):
                hits.append(f"{rel(root, f)}:{n}: {line.strip()[:120]}")
    return hits


def _lean_files(lean: Path) -> list[Path]:
    out = [lean / f"{layer}.lean" for layer in ("Spec", "Bridge") if (lean / f"{layer}.lean").is_file()]
    for layer in ("Spec", "Bridge"):
        if (lean / layer).is_dir():
            out += sorted(p for p in (lean / layer).rglob("*.lean") if ".lake" not in p.parts)
    return out


def _retag(root: Path, cfg: dict) -> int:
    """Rewrite the `spec-hash:` stamp of every statement whose hash changed by a rename."""
    decls = speclib.load_spec(root, cfg)
    by_name = {d.name: d for d in decls}
    edits: dict[Path, dict[int, str]] = {}
    for d in speclib.statement_decls(decls):
        if d.doc_start is None:
            continue
        h, _ = speclib.statement_hash(d, by_name)
        path = root / d.file
        lines = path.read_text(encoding="utf-8").splitlines()
        for j in range(d.doc_start, d.start):
            m = speclib.HASH_TAG_RE.search(lines[j])
            if m and m.group(1) != h[:12]:
                edits.setdefault(path, {})[j] = lines[j][: m.start(1)] + h[:12] + lines[j][m.end(1):]
    for path, changes in edits.items():
        lines = path.read_text(encoding="utf-8").splitlines()
        for j, line in changes.items():
            lines[j] = line
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return sum(len(c) for c in edits.values())


def move(root: Path, cfg: dict, rdir: Path | None, unit: str, section: str) -> dict:
    """Put a unit's Lean files into `section`: a rename, never a change of content."""
    check_section(section)
    lean = speclib.lean_base(root, cfg)
    u = lean_unit_name(unit)
    conf = config_units(cfg).get(u)
    here = [r for r in statement_units(root, cfg) if r["lean_unit"] == u]
    if not here:
        die(f"no statements of unit {u} under {rel(root, speclib.spec_dir(root, cfg))}")
    if len(here) > 1:
        die(f"unit {u} has statements in several places: {', '.join(r['path'] for r in here)}; merge them by hand first")
    cur = here[0]["section"]
    if cur is not None and "/" in cur:
        die(f"{here[0]['path']}: unexpected layout (expected Spec/<Section>/{u}/); move it by hand")
    result = {"unit": conf["name"] if conf else u, "from": cur, "to": section, "moved": False}
    if cur == section:
        result["config_updated"] = set_config_section(root, conf["name"], section) if conf else False
        return result
    problems = speclib.check(root, cfg)
    if problems:
        die("the spec layer does not match its lock, so it is not moved (a move never re-freezes a changed "
            "statement):\n  " + "\n  ".join(problems[:10]))
    renames = [(f"Spec.{cur}.{u}" if cur else f"Spec.{u}", f"Spec.{section}.{u}"),
               (f"Bridge.{cur}.{u}" if cur else f"Bridge.{u}", f"Bridge.{section}.{u}")]

    def renamed(name: str) -> str:
        for old, new in renames:
            if name == old or name.startswith(old + "."):
                return new + name[len(old):]
        return name

    before = sorted(speclib.compute(root, cfg))
    expected = sorted(renamed(n) for n in before)
    pairs = []
    for layer in ("Spec", "Bridge"):
        src_base = lean / layer / cur if cur else lean / layer
        dst_base = lean / layer / section
        for src, dst in ((src_base / u, dst_base / u), (src_base / f"{u}.lean", dst_base / f"{u}.lean")):
            if src.exists():
                if dst.exists():
                    die(f"{rel(root, dst)} exists already")
                pairs.append((src, dst))
    lock_file = speclib.lock_path(root, cfg)
    with tempfile.TemporaryDirectory(prefix="lp-move-") as tmp:
        backup = Path(tmp)
        for layer in ("Spec", "Bridge"):
            if (lean / layer).is_dir():
                shutil.copytree(lean / layer, backup / layer)
            if (lean / f"{layer}.lean").is_file():
                shutil.copy2(lean / f"{layer}.lean", backup / f"{layer}.lean")
        shutil.copy2(lock_file, backup / "lock.json")
        try:
            for src, dst in pairs:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
            for src, _ in pairs:  # an emptied old section folder goes too
                if cur and src.parent.is_dir() and not any(src.parent.iterdir()):
                    src.parent.rmdir()
            pats = [(_token(old), new) for old, new in renames]
            changed = []
            for f in _lean_files(lean):
                text = f.read_text(encoding="utf-8")
                new_text = text
                for pat, new in pats:
                    new_text = pat.sub(new, new_text)
                if new_text != text:
                    f.write_text(new_text, encoding="utf-8")
                    changed.append(rel(root, f))
            left = _leftovers(_lean_files(lean), [old for old, _ in renames], root)
            if left:
                raise LpError("the old name is still written in " + "; ".join(left[:5])
                              + " (a form the rename does not know; move this unit by hand)")
            after = sorted(speclib.compute(root, cfg))
            if after != expected:
                raise LpError(f"after renaming, the statements are {after[:5]}…, expected {expected[:5]}… "
                              "(a namespace written another way, e.g. nested `namespace` lines?)")
            retagged = _retag(root, cfg)
            lock_doc = load_json(lock_file)
            lock_doc["statements"] = speclib.compute(root, cfg)
            lock_doc["moved_at"] = now_iso()
            dump_json(lock_file, lock_doc)
            problems = speclib.check(root, cfg)
            if problems:
                raise LpError("after the move: " + "; ".join(problems[:5]))
        except Exception as exc:
            for layer in ("Spec", "Bridge"):
                if (lean / layer).exists():
                    shutil.rmtree(lean / layer)
                if (backup / layer).is_dir():
                    shutil.copytree(backup / layer, lean / layer)
                if (lean / f"{layer}.lean").exists():
                    (lean / f"{layer}.lean").unlink()
                if (backup / f"{layer}.lean").is_file():
                    shutil.copy2(backup / f"{layer}.lean", lean / f"{layer}.lean")
            shutil.copy2(backup / "lock.json", lock_file)
            die(f"move of {u} to {section} undone: {exc}")
    result.update({"moved": True, "statements": len(after), "renamed": [f"{o} → {n}" for o, n in renames],
                   "files_changed": changed, "stamps_updated": retagged,
                   "config_updated": set_config_section(root, conf["name"], section) if conf else False})
    if rdir is not None:
        moves = load_json(rdir / "moves.json", [])
        dump_json(rdir / "moves.json", moves + [{**result, "at": now_iso()}])
    return result
