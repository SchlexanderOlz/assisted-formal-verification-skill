"""Step S: from a repo scope to units.

`lp scope` lists every function in the scope's source files with the signals the selection
needs (size, async/IO, callers, mentions in the intent sources). The main agent decides and
writes `<run>/selection.json`; `lp units apply` checks it and turns the selected candidates
into units (config + unit directories).

selection.json:
    {"scope": ["src/"], "max_units": 5,
     "candidates": [{"name": "f", "file": "src/x.ts", "lines": "10-40", "decision": "selected",
                     "kind": "entry", "section": "Booking", "reason": "…"},
                    {"name": "g", "file": "src/y.ts", "decision": "skipped", "reason": "…"}]}
"""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path

from .common import CONFIG_REL, die, dump_json, load_json, rel

SOURCE_EXT = {
    "typescript": (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs"),
    "javascript": (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"),
}
SKIP_DIRS = {"node_modules", "dist", "build", "out", "coverage", ".git", ".lean-proof", "verification", "test", "tests",
             "__tests__", "__mocks__", "e2e", ".next", ".turbo", "vendor", "generated", "migrations"}
SKIP_FILE = re.compile(r"(\.(test|spec|stories|e2e)\.[cm]?[jt]sx?$)|(\.d\.ts$)|(\.config\.[cm]?[jt]s$)|(\.lp-test\.ts$)")
# Signals that a body does IO or reads ambient state (step 0 would have to split it off).
IO_RE = re.compile(r"\b(fetch|axios|prisma|knex|sql|db|repo|repository|fs|readFile|writeFile|process\.env|Date\.now|"
                   r"new Date\(\)|Math\.random|crypto|setTimeout|setInterval|console|localStorage|document|window)\b")
# Generic verbs and filler that say nothing about the business topic of a function name.
NAME_STOPWORDS = {"get", "set", "find", "make", "build", "create", "compute", "calc", "calculate", "handle", "check", "load",
                  "save", "read", "write", "with", "from", "into", "for", "and", "the", "to", "is", "has", "can", "should",
                  "util", "utils", "helper", "helpers", "data", "value", "values", "list", "item", "items", "new", "all",
                  "by", "of", "on", "in", "parse", "format", "map", "to", "as", "do", "run", "process", "update", "delete"}
DECISIONS = ("selected", "skipped")


def name_words(name: str) -> list[str]:
    """`cancelOrderFee` -> ["cancel", "order", "fee"], without generic verbs and very short words."""
    parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", name)
    return [w.lower() for w in parts if len(w) >= 3 and w.lower() not in NAME_STOPWORDS]
KINDS = ("entry", "helper")


def _inside(root: Path, p: Path) -> bool:
    try:
        p.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def resolve_scope(root: Path, paths: list[str]) -> list[Path]:
    """Scope entries are paths or globs relative to the repo root; each must stay inside it."""
    out: list[Path] = []
    for raw in paths or ["."]:
        hits = sorted(root.glob(raw)) if any(ch in raw for ch in "*?[") else [root / raw]
        hits = [h for h in hits if h.exists()]
        if not hits:
            die(f"scope entry {raw!r} matches nothing in the repository")
        for h in hits:
            if not _inside(root, h):
                die(f"scope entry {raw!r} is outside the repository")
            out.append(h)
    return out


def source_files(root: Path, scope: list[Path], lang: str) -> list[Path]:
    exts = SOURCE_EXT.get(lang, SOURCE_EXT["typescript"])
    files: set[Path] = set()
    for base in scope:
        cands = [base] if base.is_file() else base.rglob("*")
        for f in cands:
            if not f.is_file() or not f.name.endswith(exts) or SKIP_FILE.search(f.name):
                continue
            parts = f.relative_to(root).parts[:-1]
            if any(p in SKIP_DIRS or p.startswith(".") for p in parts):
                continue
            files.add(f)
    return sorted(files)


def _topic_count(word: str, texts: dict[Path, str]) -> int:
    rx = re.compile(rf"\b{re.escape(word)}", re.I)  # prefix match: "cancel" also finds "cancellation"
    return sum(1 for t in texts.values() if rx.search(t))


def _word_count(name: str, texts: dict[Path, str], skip: Path | None = None) -> int:
    rx = re.compile(rf"\b{re.escape(name)}\b")
    return sum(1 for p, t in texts.items() if p != skip and rx.search(t))


def inventory(root: Path, cfg: dict, paths: list[str], outline, intent_paths: list[str] | None = None) -> dict:
    """`outline(file) -> list[dict]` gives the functions of one file (name, lines, async, exported, …)."""
    lang = cfg["project"].get("host_language", "typescript")
    scope = resolve_scope(root, paths)
    files = source_files(root, scope, lang)
    all_src = source_files(root, [root], lang)
    texts = {f: f.read_text(encoding="utf-8", errors="replace") for f in all_src}
    intent_texts: dict[Path, str] = {}
    for src in (intent_paths if intent_paths is not None else [x for x in cfg["intent"]["sources"] if ":" not in x]):
        base = root / src
        for f in ([base] if base.is_file() else base.rglob("*") if base.is_dir() else []):
            if f.is_file() and f.suffix.lower() in (".md", ".txt", ".html", ".htm", ".mdx", ".rst", ".adoc"):
                intent_texts[f] = f.read_text(encoding="utf-8", errors="replace")
    candidates = []
    for f in files:
        lines = texts.get(f, f.read_text(encoding="utf-8", errors="replace")).splitlines()
        for fn in outline(f) or []:
            name = fn.get("name")
            if not name or name.startswith("<"):
                continue
            lo, hi = (int(x) for x in str(fn.get("lines", "0-0")).split("-"))
            body = "\n".join(lines[lo - 1:hi])
            candidates.append({
                "name": name,
                "file": rel(root, f),
                "lines": f"{lo}-{hi}",
                "loc": hi - lo + 1,
                "exported": bool(fn.get("exported")),
                "async": bool(fn.get("async")),
                "params": fn.get("params", []),
                "returns": fn.get("returns"),
                "doc": (fn.get("jsdoc") or "")[:300],
                "io": sorted(set(IO_RE.findall(body)))[:8],
                "used_in_files": _word_count(name, texts, skip=f),
                "intent_mentions": _word_count(name, intent_texts),
                # how many intent files talk about the words of the name (a hint, not a decision)
                "topic_in_intent": {w: n for w in name_words(name) if (n := _topic_count(w, intent_texts))},
            })
    return {"scope": [rel(root, p) or "." for p in scope], "files": [rel(root, f) for f in files], "candidates": candidates}


def validate_selection(sel: object, root: Path, scope: list[str] | None, sections: dict[str, str] | None = None) -> list[str]:
    """`sections`: the section lean-proof.toml already gives a unit (by unit name)."""
    from .layout import SECTION_RE

    out: list[str] = []
    if not isinstance(sel, dict) or not isinstance(sel.get("candidates"), list):
        return ["selection.json must be an object with a 'candidates' list"]
    seen: set[str] = set()
    for i, c in enumerate(sel["candidates"]):
        where = f"candidates[{i}]"
        if not isinstance(c, dict):
            out.append(f"{where}: not an object")
            continue
        for k in ("name", "file", "decision", "reason"):
            if not c.get(k):
                out.append(f"{where}: missing {k!r}")
        if c.get("decision") not in DECISIONS:
            out.append(f"{where}: decision must be selected or skipped")
        if c.get("decision") == "selected":
            if c.get("kind", "entry") not in KINDS:
                out.append(f"{where}: kind must be entry or helper")
            sec = c.get("section")
            if not (isinstance(sec, str) and SECTION_RE.fullmatch(sec)):
                out.append(f"{where}: section must be one PascalCase word naming the domain area, e.g. Booking, "
                           "Pricing, Billing (its Lean files go to Spec/<Section>/<Unit>/)")
            elif sections and sections.get(str(c.get("name"))) not in (None, sec):
                out.append(f"{where}: {c.get('name')} is in section {sections[str(c['name'])]} in "
                           f"verification/lean-proof.toml; use that, or move it first (lp spec move)")
            if c.get("name") in seen:
                out.append(f"{where}: {c.get('name')} selected twice (unit names must be unique)")
            seen.add(str(c.get("name")))
            f = root / str(c.get("file", ""))
            if not f.is_file() or not _inside(root, f):
                out.append(f"{where}: file {c.get('file')!r} is not a file in the repository")
            elif scope and not any(fnmatch.fnmatch(str(c["file"]), s) or str(c["file"]).startswith(s.rstrip("/") + "/")
                                   or str(c["file"]) == s or s in (".", "./", "") for s in scope):
                out.append(f"{where}: {c['file']} is outside the scope {scope}")
            elif not re.search(rf"\b{re.escape(str(c['name']))}\b", f.read_text(encoding="utf-8", errors="replace")):
                out.append(f"{where}: {c['name']} does not occur in {c['file']}")
    entries = [c for c in sel["candidates"] if isinstance(c, dict) and c.get("decision") == "selected" and c.get("kind", "entry") == "entry"]
    cap = sel.get("max_units")
    if isinstance(cap, int) and len(entries) > cap:
        out.append(f"{len(entries)} entry functions selected, more than max_units = {cap}")
    if not entries:
        out.append("no entry function selected")
    return out


def append_units(root: Path, units: list[dict]) -> list[str]:
    """Add units to verification/lean-proof.toml (existing names are kept as they are)."""
    path = root / CONFIG_REL
    if not path.is_file():
        die(f"{CONFIG_REL} missing; run `lp config init --source …` first")
    text = path.read_text(encoding="utf-8")
    known = set(re.findall(r'^name\s*=\s*"([^"]+)"', text, re.M))
    added = []
    for u in units:
        if u["name"] in known:
            continue  # its section, if new, is written by layout.set_config_section
        text = (text.rstrip("\n") + f'\n\n[[units]]\nname = "{u["name"]}"\nfile = "{u["file"]}"\nkind = "{u.get("kind", "entry")}"\n'
                + (f'section = "{u["section"]}"\n' if u.get("section") else ""))
        added.append(u["name"])
    path.write_text(text, encoding="utf-8")
    return added


def scope_of_run(rdir: Path) -> list[str] | None:
    return load_json(rdir / "config.json", {}).get("scope")


def write_inventory(rdir: Path, inv: dict) -> Path:
    dump_json(rdir / "scope.json", inv)
    return rdir / "scope.json"
