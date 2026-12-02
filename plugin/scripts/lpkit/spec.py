"""Spec layer: parsing of Lean declarations, statement hashes, the lock file, doc-comment stamps.

Conventions (references/lean-spec.md):
- spec layer = <lean_dir>/Spec/**.lean (or <lean_dir>/<lean_lib>/Spec when lean_lib is set)
- statements are `def <name> … : Prop := …` in files named Statements.lean
- executable definitions live next to them (Defs.lean); no `variable` declarations
- a statement's hash covers its own text plus the text of every spec-layer declaration it
  uses, transitively (comments and whitespace do not count)
- the doc comment above a statement carries `spec-hash: <first 12 hex digits>`
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .common import die, dump_json, load_json, now_iso, rel

DECL_RE = re.compile(
    r"^(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable|partial|unsafe|nonrec)\s+)*"
    r"(def|theorem|lemma|abbrev|structure|inductive|instance|class|opaque|axiom)\b\s*([^\s:(\[{]*)"
)
NS_RE = re.compile(r"^(namespace|section|end)\b\s*([^\s]*)")
# top-level commands that end the preceding declaration and belong to none
COMMAND_RE = re.compile(r"^(#[a-z_]+\b|open\b|set_option\b|attribute\b|import\b|universe\b|variable\b|export\b|module\b|public import\b|@\[expose\])")
IDENT_RE = re.compile(r"[A-Za-z_À-ɏͰ-Ͽ][A-Za-z0-9_'!?.À-ɏͰ-Ͽ₀-₉]*")
HASH_TAG_RE = re.compile(r"spec-hash:\s*([0-9a-f]{12})")


@dataclass
class Decl:
    kind: str
    name: str  # fully qualified
    short: str
    file: str
    start: int  # 0-based line index of the declaration keyword line
    end: int  # exclusive
    text: str
    doc_start: int | None = None  # line index where the doc comment starts
    doc: str = ""
    refs: set[str] = field(default_factory=set)
    text_start: int | None = None  # an `open … in` line right above belongs to the declaration
    context: str = ""  # the file's top-level import/open lines: they change name resolution
    namespace: str = ""  # enclosing namespace, e.g. "Spec.Fees"
    opens: list[str] = field(default_factory=list)  # namespaces opened before it (file `open`s + `open … in`)

    @property
    def is_prop(self) -> bool:
        head = strip_comments(self.text).split(":=", 1)[0]
        return self.kind == "def" and re.search(r":\s*Prop\s*$", head.strip()) is not None

    @property
    def is_claim(self) -> bool:
        """A closed proposition `def name : Prop`, i.e. something to prove; a `def P (x : α) : Prop`
        in a statements file is a predicate the statements use (frozen with them, never proven)."""
        if not self.is_prop:
            return False
        head = " ".join(strip_comments(self.text).split(":=", 1)[0].split())
        head = re.sub(r"^(@\[[^\]]*\]\s*)*((private|protected|noncomputable)\s+)*", "", head)
        return re.fullmatch(r"def\s+[^\s:({\[]+\s*:\s*Prop", head) is not None


def strip_comments(text: str) -> str:
    out = []
    i, n, depth = 0, len(text), 0
    while i < n:
        if text.startswith("/-", i):
            depth += 1
            i += 2
            continue
        if depth and text.startswith("-/", i):
            depth -= 1
            i += 2
            continue
        if depth:
            i += 1
            continue
        if text.startswith("--", i):
            j = text.find("\n", i)
            i = n if j == -1 else j
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def normalize(text: str) -> str:
    return " ".join(strip_comments(text).split())


def parse_file(path: Path, root: Path) -> list[Decl]:
    lines = path.read_text(encoding="utf-8").splitlines()
    decls: list[Decl] = []
    ns: list[tuple[str, str]] = []  # (kind, name)
    starts: list[tuple[int, str, str, str]] = []  # (line, kind, qualified, short)
    boundaries: set[int] = set()
    doc_open: int | None = None
    open_in: int | None = None
    context: list[str] = []
    opened: list[str] = []
    in_block = 0
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if in_block:
            in_block += stripped.count("/-") - stripped.count("-/")
            continue
        if stripped.startswith("/--") or stripped.startswith("/-!") or stripped.startswith("/-"):
            depth = stripped.count("/-") - stripped.count("-/")
            if stripped.startswith("/--"):
                doc_open = idx
            if depth > 0:
                in_block = depth
            continue
        m = NS_RE.match(stripped)
        if m:
            boundaries.add(idx)
            kind, name = m.group(1), m.group(2)
            if kind in ("namespace", "section"):
                ns.append((kind, name))
            elif ns:
                ns.pop()
            doc_open = None
            open_in = None
            continue
        if COMMAND_RE.match(stripped) and not line.startswith((" ", "\t")):
            if re.match(r"^open\b.*\bin$", stripped):
                open_in = idx  # scoped to the next declaration: part of its text
                continue
            boundaries.add(idx)
            if re.match(r"^(public import|import|open|export)\b", stripped):
                context.append(" ".join(stripped.split()))
            if re.match(r"^open\b", stripped):
                opened += _opened_namespaces(stripped)
            doc_open = None
            open_in = None  # an `open … in` is consumed by the command right after it
            continue
        m = DECL_RE.match(stripped)
        if m and not line.startswith((" ", "\t")):
            kind, short = m.group(1), m.group(2) or f"_anon{idx}"
            prefix = ".".join(n for k, n in ns if k == "namespace" and n)
            qualified = f"{prefix}.{short}" if prefix and not short.startswith("_root_.") else short.removeprefix("_root_.")
            starts.append((idx, kind, qualified, short.split(".")[-1]))
            opens = list(opened) + (_opened_namespaces(lines[open_in].strip()) if open_in is not None else [])
            decls.append(Decl(kind, qualified, short.split(".")[-1], rel(root, path), idx, idx, "", doc_open,
                              text_start=open_in, namespace=prefix, opens=opens))
            doc_open = None
            open_in = None
    # declaration ends: next declaration start, namespace/section/end line, or the next doc comment
    marks = sorted({s[0] for s in starts} | boundaries | {len(lines)})
    for d in decls:
        later = [m for m in marks if m > d.start]
        end = later[0] if later else len(lines)
        nxt_doc = [x.doc_start for x in decls if x.doc_start is not None and x.start > d.start]
        if nxt_doc and nxt_doc[0] < end:
            end = nxt_doc[0]
        d.end = end
        d.text = "\n".join(lines[d.text_start if d.text_start is not None else d.start : end]).rstrip()
        d.context = "\n".join(context)
        if d.doc_start is not None:
            d.doc = "\n".join(lines[d.doc_start : d.start])
    return decls


def _opened_namespaces(line: str) -> list[str]:
    """Namespaces an `open A B.C (x y) hiding z in` line brings into scope (A, B.C)."""
    body = re.sub(r"^open\s+", "", line.strip())
    body = re.sub(r"\s+in$", "", body)
    body = re.sub(r"\(.*?\)", " ", body)  # `open Foo (bar)`: still makes Foo's names resolvable as Foo.x
    body = re.split(r"\b(?:hiding|renaming)\b", body)[0]
    return [w for w in body.split() if IDENT_RE.fullmatch(w)]


def resolve(token: str, decl: Decl, by_name: dict[str, Decl]) -> str | None:
    """The declaration `token` names inside `decl`, following Lean's lookup order.

    Innermost enclosing namespace first (`A.B.x`, then `A.x`), then the root (`x`), then the
    opened namespaces. Short names repeat across units (every unit may have its own
    `validInput`), so a lookup by short name alone would hash the wrong definition.
    """
    parts = decl.namespace.split(".") if decl.namespace else []
    for i in range(len(parts), 0, -1):
        cand = ".".join(parts[:i]) + "." + token
        if cand in by_name:
            return cand
    if token in by_name:
        return token
    for o in decl.opens:
        cand = f"{o}.{token}"
        if cand in by_name:
            return cand
    return None


def references(decl: Decl, by_name: dict[str, Decl]) -> set[str]:
    refs: set[str] = set()
    for t in set(IDENT_RE.findall(normalize(decl.text))):
        cands = [t]
        if "." in t:  # `Hours.mk`, `Fees.fee`, `h.openMin`: also every prefix and the last segment
            segs = t.split(".")
            cands += [".".join(segs[:k]) for k in range(len(segs) - 1, 0, -1)] + [segs[-1]]
        for c in cands:
            r = resolve(c, decl, by_name)
            if r and r != decl.name:
                refs.add(r)
                break
    return refs


def lean_base(root: Path, cfg: dict) -> Path:
    p = cfg["project"]
    return root / p["lean_dir"] / p["lean_lib"] if p.get("lean_lib") else root / p["lean_dir"]


def spec_dir(root: Path, cfg: dict) -> Path:
    return lean_base(root, cfg) / "Spec"


def load_spec(root: Path, cfg: dict) -> list[Decl]:
    d = spec_dir(root, cfg)
    if not d.is_dir():
        die(f"spec layer not found: {d}")
    decls: list[Decl] = []
    for f in sorted(d.rglob("*.lean")):
        decls += parse_file(f, root)
    by_name = {x.name: x for x in decls}
    for x in decls:
        x.refs = references(x, by_name)
    return decls


def is_statement_file(file: str) -> bool:
    """Statements live in `<Unit>/Statements.lean`, or split by rule group in `<Unit>/Statements/*.lean`."""
    parts = Path(file).parts
    return bool(parts) and (parts[-1] == "Statements.lean" or "Statements" in parts[:-1])


def statement_decls(decls: list[Decl]) -> list[Decl]:
    return [d for d in decls if is_statement_file(d.file) and d.is_prop]


def outside_sections(root: Path, cfg: dict) -> list[str]:
    """Statement files not under Spec/<Section>/<Unit>/ (the layout before sections, ADR-0001 rule 27)."""
    base = spec_dir(root, cfg)
    out = []
    for f in sorted(base.rglob("*.lean")) if base.is_dir() else []:
        parts = f.relative_to(base).parts
        folder = parts[: parts.index("Statements")] if "Statements" in parts[:-1] else parts[:-1]
        if is_statement_file(str(f)) and len(folder) != 2:
            out.append(rel(root, f))
    return out


def closure(decl: Decl, by_name: dict[str, Decl]) -> list[Decl]:
    seen: dict[str, Decl] = {}
    stack = list(decl.refs)
    while stack:
        n = stack.pop()
        if n in seen or n not in by_name:
            continue
        seen[n] = by_name[n]
        stack.extend(by_name[n].refs)
    return [seen[k] for k in sorted(seen)]


def statement_hash(decl: Decl, by_name: dict[str, Decl]) -> tuple[str, list[str]]:
    deps = closure(decl, by_name)
    h = hashlib.sha256()
    h.update(decl.context.encode() + b"\x00" + normalize(decl.text).encode())
    for d in deps:
        h.update(b"\x00" + d.name.encode() + b"\x00" + d.context.encode() + b"\x00" + normalize(d.text).encode())
    return h.hexdigest(), [d.name for d in deps]


def lock_path(root: Path, cfg: dict) -> Path:
    return root / cfg["project"]["lean_dir"] / "spec.lock.json"


def compute(root: Path, cfg: dict) -> dict[str, dict]:
    decls = load_spec(root, cfg)
    by_name = {d.name: d for d in decls}
    problems = []
    for d in decls:
        if re.search(r"^\s*variable\b", d.text, re.M):
            problems.append(f"{d.file}: `variable` is not allowed in the spec layer")
    for f in sorted(spec_dir(root, cfg).rglob("*.lean")):
        if re.search(r"^\s*variable\b", strip_comments(f.read_text(encoding="utf-8")), re.M):
            problems.append(f"{rel(root, f)}: `variable` is not allowed in the spec layer")
        if re.search(r"\b(sorry|admit)\b", strip_comments(f.read_text(encoding="utf-8"))):
            problems.append(f"{rel(root, f)}: `sorry`/`admit` is not allowed in the spec layer")
    if problems:
        die("spec layer problems:\n  " + "\n  ".join(sorted(set(problems))))
    out = {}
    for s in statement_decls(decls):
        h, deps = statement_hash(s, by_name)
        out[s.name] = {"hash": h, "file": s.file, "deps": deps}
    if not out:
        die("no statements found (expected `def <name> … : Prop` in Spec/<Section>/<Unit>/Statements.lean)")
    return out


def is_unlocked(root: Path) -> bool:
    return (root / ".lean-proof" / "spec-unlocked").is_file()


def unlock(root: Path, run: str | None, reason: str) -> None:
    dump_json(root / ".lean-proof" / "spec-unlocked", {"run": run, "reason": reason, "since": now_iso()})


def lock(root: Path) -> None:
    p = root / ".lean-proof" / "spec-unlocked"
    if p.exists():
        p.unlink()


def freeze(root: Path, cfg: dict) -> dict:
    if not is_unlocked(root):
        die("the spec layer is locked; only the initial run or an explicit owner task may freeze (lp spec unlock)")
    loose = outside_sections(root, cfg)
    if loose:
        locked = set((load_json(lock_path(root, cfg), {}) or {}).get("statements") or {})
        frozen = sorted({d.file for d in statement_decls(load_spec(root, cfg)) if d.name in locked} & set(loose))
        new = [f for f in loose if f not in frozen]
        msg = "statements outside a section (expected Spec/<Section>/<Unit>/, namespace Spec.<Section>.<Unit>)."
        if new:
            msg += (" Not frozen yet: " + ", ".join(new[:5]) + ": move the unit's files and namespaces there yourself "
                    "(`lp unit set <unit> --section <Section>` records the section; unit.json `lean` has the paths).")
        if frozen:
            msg += " Already frozen: " + ", ".join(frozen[:5]) + ": `lp spec layout` gives the `lp spec move` command."
        die(msg)
    stmts = compute(root, cfg)
    lock_doc = {"frozen_at": now_iso(), "statements": stmts}
    dump_json(lock_path(root, cfg), lock_doc)
    return lock_doc


def check(root: Path, cfg: dict) -> list[str]:
    """Problems: hash drift against the lock, missing or stale doc-comment stamps."""
    lock_doc = load_json(lock_path(root, cfg), None)
    if lock_doc is None:
        return [f"missing lock file {rel(root, lock_path(root, cfg))}; run `lp spec freeze`"]
    current = compute(root, cfg)
    locked = lock_doc.get("statements", {})
    problems = []
    for name, info in current.items():
        if name not in locked:
            problems.append(f"{name}: not in the lock file (new statement, not frozen)")
        elif locked[name]["hash"] != info["hash"]:
            problems.append(f"{name}: changed since it was frozen (statement or a definition it uses)")
    for name in locked:
        if name not in current:
            problems.append(f"{name}: frozen statement was removed")
    decls = {d.name: d for d in load_spec(root, cfg)}
    for name, info in current.items():
        tag = HASH_TAG_RE.search(decls[name].doc or "")
        if not tag:
            problems.append(f"{name}: doc comment without `spec-hash:` (run the back-translation and `lp spec stamp`)")
        elif tag.group(1) != info["hash"][:12]:
            problems.append(f"{name}: doc comment is stale (spec-hash {tag.group(1)} ≠ {info['hash'][:12]})")
    return problems


DOC_WIDTH = 100


def wrap_doc(body: str, width: int = DOC_WIDTH) -> list[str]:
    """Doc-comment lines at most `width` columns (comments don't count in the hash); a line's
    leading indent or list marker is kept and continuation lines are indented under its text."""
    import textwrap

    out: list[str] = []
    for line in body.splitlines():
        if len(line) <= width or not line.strip():
            out.append(line.rstrip())
            continue
        m = re.match(r"(\s*(?:[-*]\s+|\d+[.)]\s+|[A-Z][\w ]{0,20}:\s+)?)", line)
        lead = m.group(1) if m else ""
        out += textwrap.wrap(line.strip() if not lead.strip() else line[len(lead):], width=width,
                             initial_indent=lead, subsequent_indent=" " * len(lead), break_long_words=False,
                             break_on_hyphens=False)
    return out


def stamp(root: Path, cfg: dict, statement: str, text: str, tldr: str | None = None) -> str:
    """Replace the doc comment above `statement` with `text`, its TL;DR below it, and the current hash."""
    from .schema import check_tldr

    if tldr is None:
        die("stamp needs --tldr: one short sentence in plain words saying what the statement proves")
    bad = check_tldr(tldr)
    if bad:
        die("--tldr: " + "; ".join(bad))
    decls = load_spec(root, cfg)
    by_name = {d.name: d for d in decls}
    target = by_name.get(statement) or next((d for d in decls if d.short == statement), None)
    if target is None or not target.is_prop:
        die(f"statement not found: {statement}")
    h, _ = statement_hash(target, by_name)
    path = root / target.file
    lines = path.read_text(encoding="utf-8").splitlines()
    body = text.strip().replace("-/", "- /")
    # "Not covered" always stands apart, so the limit of the guarantee can't be read past
    body = re.sub(r"\s*\b(Not covered:)", r"\n\n\1", body, flags=re.I).strip()
    body = re.sub(r"\n*^\s*TL;DR:.*\Z", "", body, flags=re.M | re.S).strip()  # the TL;DR comes from --tldr
    body += "\n\nTL;DR: " + " ".join(tldr.split())
    doc = ["/--", *wrap_doc(body), "", f"spec-hash: {h[:12]}", "-/"]
    start = target.doc_start if target.doc_start is not None else target.start
    new = lines[:start] + doc + lines[target.start :]
    path.write_text("\n".join(new) + "\n", encoding="utf-8")
    return h


def sorry_report(root: Path, cfg: dict) -> list[str]:
    base = lean_base(root, cfg)
    hits = []
    for layer in ("Spec", "Bridge"):
        for f in sorted((base / layer).rglob("*.lean")) if (base / layer).is_dir() else []:
            for i, line in enumerate(strip_comments(f.read_text(encoding="utf-8")).splitlines(), 1):
                if re.search(r"\b(sorry|admit)\b", line) or re.match(r"\s*axiom\b", line):
                    hits.append(f"{rel(root, f)}:{i}: {line.strip()}")
    return hits


def backtranslate_package(root: Path, cfg: dict, statement: str, dest: Path) -> list[str]:
    decls = load_spec(root, cfg)
    by_name = {d.name: d for d in decls}
    target = by_name.get(statement)
    if target is None:
        same = [d for d in decls if d.short == statement]
        if len(same) > 1:
            die(f"statement name {statement!r} is ambiguous; use one of: {', '.join(sorted(d.name for d in same))}")
        target = same[0] if same else None
    if target is None:
        die(f"statement not found: {statement}")
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "statement.lean").write_text(strip_doc(target.text) + "\n", encoding="utf-8")
    written = ["statement.lean"]
    deps = closure(target, by_name)
    by_file: dict[str, list[Decl]] = {}
    for d in deps:
        by_file.setdefault(d.file, []).append(d)
    (dest / "defs").mkdir(exist_ok=True)
    for f, ds in by_file.items():
        name = Path(f).stem + ".lean"
        (dest / "defs" / name).write_text("\n\n".join(strip_doc(d.text) for d in ds) + "\n", encoding="utf-8")
        written.append(f"defs/{name}")
    return written


def strip_doc(text: str) -> str:
    """Declarations are copied without doc comments: the back-translator must not see intent."""
    return re.sub(r"/--.*?-/\s*", "", text, flags=re.S)


def dumps(obj: object) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)
