"""Sources of truth for Agent 2: what the run reads to learn the intended behaviour.

Three ways in, recorded per run in `<run>/sources.json` and shown in the review:
- **owner**: named on invocation (`--source <path>` or `--source <connector>:<location>`) or kept
  in `verification/lean-proof.toml` (`[intent] sources`);
- **scan**: `lp sources scan` lists candidates in the repository (docs, decisions, ADRs, legal
  texts, rules, specs, site texts); the main agent decides which to use;
- a path outside the repository (e.g. a local notes vault) or a connector location is
  **snapshotted** into `<run>/sources/<name>/` (gitignored with the run), so Agent 2's package
  and the record of what it saw stay inside the run.

sources.json:
    {"sources": [{"name": "decisions", "path": "docs/decisions", "origin": "repo: docs/decisions",
                  "given_by": "scan", "reason": "dated product decisions", "files": 12, "newest": "2026-03-01"}],
     "skipped": [{"path": "docs/api", "reason": "generated API reference, no business rules"}]}
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from .common import die, dump_json, load_json, rel

TEXT_EXT = (".md", ".mdx", ".txt", ".html", ".htm", ".rst", ".adoc", ".org")
# directory names that usually hold statements of intent (matched case-insensitively)
INTENT_DIRS = {"docs", "doc", "documentation", "adr", "adrs", "decisions", "decision-log", "rfc", "rfcs", "spec",
               "specs", "specification", "requirements", "legal", "terms", "policies", "policy", "rules", "wiki",
               "handbook", "vault", "notes", "site", "content", "faq", "agb", "contracts", "knowledge", "kb",
               "product", "domain", "glossary"}
# every text file at the repository root is a candidate (PRODUCT.md, FEATURES.md, …) except these,
# which describe the project's tooling or history, not what the product should do
NOT_INTENT_ROOT = re.compile(r"^(changelog|changes|history|license|licence|copying|notice|authors|contributing|"
                             r"code_of_conduct|security|claude|agents|gemini|copilot)\b", re.I)
SKIP_DIRS = {"node_modules", ".git", ".lean-proof", "verification", "dist", "build", "out", "coverage", "vendor",
             "test", "tests", "__tests__", ".next", ".turbo", "generated", "target", "__pycache__"}
DATE = re.compile(r"\b(20\d\d-[01]\d-[0-3]\d)\b")
# the owner's answers to earlier runs (`lp decision add`): always a source, given by the owner
DECISIONS_REL = "verification/decisions"
GIVEN_BY = ("owner", "scan", "config")


def _text_files(p: Path) -> list[Path]:
    if p.is_file():
        return [p] if p.suffix.lower() in TEXT_EXT else []
    return sorted(f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in TEXT_EXT
                  and not any(part in ("node_modules", ".git") for part in f.parts))


def _newest(files: list[Path]) -> str | None:
    dates: list[str] = []
    for f in files:
        dates += DATE.findall(f.name)
        try:
            dates += DATE.findall(f.read_text(encoding="utf-8", errors="ignore")[:2000])
        except OSError:
            pass
    return max(dates) if dates else None


def _titles(files: list[Path], n: int = 5) -> list[str]:
    out = []
    for f in files[:n]:
        try:
            head = f.read_text(encoding="utf-8", errors="ignore")[:1500]
        except OSError:
            continue
        m = re.search(r"^#\s+(.+)$", head, re.M) or re.search(r"<title>(.*?)</title>", head, re.I | re.S)
        out.append(f"{f.name}: {m.group(1).strip()[:80]}" if m else f.name)
    return out


def scan(root: Path) -> list[dict]:
    """Candidate sources of truth in the repository. The scan decides nothing, except that the
    owner's own decisions from earlier runs are always used."""
    cands: list[dict] = []
    decisions = _text_files(root / DECISIONS_REL) if (root / DECISIONS_REL).is_dir() else []
    if decisions:
        cands.append({"path": DECISIONS_REL, "kind": "owner decisions", "files": len(decisions),
                      "newest": _newest(decisions), "titles": _titles(decisions), "use": "always, --given-by owner"})
    for f in sorted(root.iterdir()):
        if f.is_file() and f.suffix.lower() in TEXT_EXT and not NOT_INTENT_ROOT.match(f.name):
            cands.append({"path": f.name, "kind": "root file", "files": 1, "newest": _newest([f]), "titles": _titles([f])})

    def walk(d: Path, depth: int) -> None:
        for sub in sorted(p for p in d.iterdir() if p.is_dir()):
            name = sub.name.lower()
            if name in SKIP_DIRS or name.startswith("."):
                continue
            if name in INTENT_DIRS:
                files = _text_files(sub)
                if files:
                    cands.append({"path": rel(root, sub), "kind": name, "files": len(files), "newest": _newest(files),
                                  "titles": _titles(files)})
                continue  # its subfolders belong to it
            if depth < 3:
                walk(sub, depth + 1)

    walk(root, 0)
    return cands


def record_path(rdir: Path) -> Path:
    return rdir / "sources.json"


def load(rdir: Path) -> dict:
    return load_json(record_path(rdir), {"sources": [], "skipped": []})


def check_connector_snapshot(files: list[Path]) -> list[str]:
    """Every note taken from a connector starts with a front matter naming where it came from."""
    bad = []
    for f in files:
        head = f.read_text(encoding="utf-8", errors="ignore")[:1000]
        if not (head.startswith("---") and re.search(r"^origin:\s*\S", head, re.M)):
            bad.append(f.name)
    return bad


def add(root: Path, rdir: Path, name: str, path: str, origin: str, given_by: str, reason: str,
        from_connector: bool = False) -> dict:
    """Record a source. A path outside the repository is snapshotted into <run>/sources/<name>/."""
    if given_by not in GIVEN_BY:
        die(f"--given-by must be one of {', '.join(GIVEN_BY)}")
    if not re.fullmatch(r"[A-Za-z0-9][\w.-]*", name):
        die("--name: letters, digits, '.', '_' and '-' only")
    src = Path(path).expanduser()
    src = src if src.is_absolute() else root / src
    if not src.exists():
        die(f"source {path!r} does not exist")
    try:
        src.resolve().relative_to(root.resolve())
        inside = True
    except ValueError:
        inside = False
    if not inside:  # a local vault or any folder outside the repo: take a snapshot into the run
        snap = rdir / "sources" / name
        if snap.exists():
            shutil.rmtree(snap)
        files = _text_files(src)
        if not files:
            die(f"source {path!r} has no text files ({', '.join(TEXT_EXT)})")
        for f in files:
            target = snap / (f.relative_to(src) if src.is_dir() else f.name)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, target)
        src = snap
    files = _text_files(src)
    if not files:
        die(f"source {path!r} has no text files ({', '.join(TEXT_EXT)})")
    if from_connector and (bad := check_connector_snapshot(files)):
        die("connector notes need a front matter with `origin:` (and `date:` when the note has one): " + ", ".join(bad[:10]))
    doc = load(rdir)
    entry = {"name": name, "path": rel(root, src), "origin": origin or (f"repo: {rel(root, src)}" if inside else f"path: {path}"),
             "given_by": given_by, "reason": reason, "files": len(files), "newest": _newest(files),
             "kind": "connector" if from_connector else ("repo" if inside else "path")}
    doc["sources"] = [s for s in doc["sources"] if s["name"] != name] + [entry]
    dump_json(record_path(rdir), doc)
    return entry


def connector(rdir: Path, name: str, queries: list[str], result: str) -> dict:
    """Record a connector search (or `none`/`off`), so the review shows what was scouted and how."""
    doc = load(rdir)
    entry = {"connector": name, "queries": queries, "result": result}
    doc["connectors"] = [c for c in doc.get("connectors", []) if c["connector"] != name] + [entry]
    dump_json(record_path(rdir), doc)
    return entry


def skip(rdir: Path, path: str, reason: str) -> None:
    doc = load(rdir)
    doc["skipped"] = [s for s in doc["skipped"] if s["path"] != path] + [{"path": path, "reason": reason}]
    dump_json(record_path(rdir), doc)


def intent_sources(cfg: dict, rdir: Path | None) -> list[tuple[str, str]]:
    """(label, repo-relative path) of the run's sources; the config's when the run recorded none."""
    if rdir is not None:
        recorded = load(rdir)["sources"]
        if recorded:
            return [(s["name"] if s["path"].startswith(".lean-proof/") else s["path"], s["path"]) for s in recorded]
    return [(s, s) for s in cfg["intent"]["sources"] if ":" not in s]  # connector entries need the main agent
