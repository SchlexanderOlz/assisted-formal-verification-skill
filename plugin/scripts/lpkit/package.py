"""Context packages for the blind agents.

current/   pure core + callees + influencing files (`code/`), its tests (`tests/`)
intended/  stripped views (`code/`), call sites (`call-sites/`), intent sources (`intent/`)
backtranslate/<statement>/  the statement and the spec definitions it uses, nothing else
Every package also gets `signature.md` and a filtered `unit.json` (not the back-translation one).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from . import spec as speclib
from . import sources as sourceslib
from .common import die, dump_json, load_json, rel

TS_SUFFIXES = (".ts", ".tsx", ".mts", ".cts")
ALWAYS_INTENT = ("README.md", "CLAUDE.md", "AGENTS.md")
DATE_IN_TEXT = re.compile(r"(\d{4}-\d{2}-\d{2})")


def outline_script() -> Path:
    return Path(__file__).resolve().parent.parent / "ts" / "outline.mjs"


def node_json(root: Path, *args: str) -> object:
    proc = subprocess.run(["node", str(outline_script()), *args, "--root", str(root)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"outline.mjs {' '.join(args)} failed")
    return json.loads(proc.stdout) if args[0] != "strip" else proc.stdout


def _ident(name: object) -> str:
    """The function name a scout gave, without decorations: "f (calls g)" -> "f"."""
    m = re.match(r"\s*([A-Za-z_$][\w$]*)", str(name or ""))
    return m.group(1) if m else ""


def is_intent(relpath: str, sources: list[str]) -> bool:
    p = relpath.lstrip("./")
    if Path(p).name in ALWAYS_INTENT:
        return True
    for s in sources:
        s = s.strip("/")
        if p == s or p.startswith(s + "/"):
            return True
    return False


def is_test(relpath: str) -> bool:
    return bool(re.search(r"(^|/)(test|tests|__tests__)/", relpath) or re.search(r"\.(test|spec)\.[cm]?[jt]sx?$", relpath))


def _copy(root: Path, relpath: str, dest: Path, suffix: str = "") -> str | None:
    src = root / relpath
    if not src.is_file():
        return None
    out = dest / (relpath + suffix)
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, out)
    return str(out)


def _lines(spec_: str | None) -> tuple[int, int] | None:
    if not spec_:
        return None
    m = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", str(spec_))
    return (int(m.group(1)), int(m.group(2))) if m else None


def newest_date(path: Path) -> str | None:
    dates: list[str] = []
    files = [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file()]
    for f in files:
        dates += DATE_IN_TEXT.findall(f.name)
        try:
            head = f.read_text(encoding="utf-8", errors="ignore")[:2000]
        except OSError:
            continue
        dates += DATE_IN_TEXT.findall(head)
    return max(dates) if dates else None


def build(root: Path, cfg: dict, rdir: Path, unit: str, role: str, scout_file: Path | None = None, statement: str | None = None) -> list[str]:
    udir = rdir / "units" / unit
    if not udir.is_dir():
        die(f"unknown unit {unit}")
    info = load_json(udir / "unit.json")
    if role == "backtranslate":
        if statement:
            names = [statement]
        else:  # --all: every statement recorded for the unit in step 7
            names = [str(x["name"]) for x in load_json(udir / "statements.json", []) if isinstance(x, dict) and x.get("name")]
            if not names:
                die(f"no statements recorded in {rel(root, udir / 'statements.json')} (step 7); pass --statement <name>")
        written: list[str] = []
        for name in names:
            dest = udir / "packages" / "backtranslate" / name
            if dest.exists():
                shutil.rmtree(dest)
            written += [str(dest / f) for f in speclib.backtranslate_package(root, cfg, name, dest)]
        return written

    if role not in ("current", "intended"):
        die("role must be current, intended or backtranslate")
    sig = udir / "signature.md"
    if not sig.is_file():
        die(f"write {rel(root, sig)} (step 1) before building packages")
    scout = load_json(scout_file or udir / "scout.json", {})
    labelled = sourceslib.intent_sources(cfg, rdir)
    sources = [path for _, path in labelled]
    dest = udir / "packages" / role
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    shutil.copyfile(sig, dest / "signature.md")
    pure = info.get("pure_core") or {}
    host = info.get("host_symbol") or {}
    written = [str(dest / "signature.md")]

    if role == "current":
        dump_json(dest / "unit.json", {"name": unit, "kind": info.get("kind"), "pure_core": pure, "entry_function": host})
        files = {pure.get("file"), host.get("file")}
        files |= {c.get("file") for c in scout.get("callees", [])}
        files |= {c.get("file") for c in scout.get("influencing", [])}
        for f in sorted(x for x in files if x):
            if is_intent(f, sources) or is_test(f):
                continue
            if (p := _copy(root, f, dest / "code")):
                written.append(p)
        for t in scout.get("tests", []):
            f = t.get("file")
            # copied with a .txt suffix so the host's test runner never picks the copy up
            if f and not is_intent(f, sources) and (p := _copy(root, f, dest / "tests", suffix=".txt")):
                written.append(p)
    else:
        dump_json(dest / "unit.json", {"name": unit, "kind": info.get("kind"), "entry_function": {"name": host.get("name"), "file": host.get("file")}, "pure_core": {"name": pure.get("name"), "file": pure.get("file")}})
        code_files = {pure.get("file"), host.get("file")}
        code_files |= {n.get("file") for n in scout.get("neighbours", [])}
        code_files |= {c.get("file") for c in scout.get("influencing", [])}
        for f in sorted(x for x in code_files if x):
            if is_intent(f, sources) or is_test(f) or not (root / f).is_file():
                continue
            out = dest / "code" / f
            out.parent.mkdir(parents=True, exist_ok=True)
            if f.endswith(TS_SUFFIXES):
                try:
                    out.write_text(str(node_json(root, "strip", str(root / f))), encoding="utf-8")
                except RuntimeError as exc:
                    die(f"could not strip {f}: {exc}")
                written.append(str(out))
            else:
                written.append(f"(not stripped, write by hand) {f}")
        # call sites of the entry function (and of the pure core), never the unit itself or tests.
        # After step 0 the entry function is the loader that calls the pure core: its body is the
        # unit's own code, so any call site overlapping the unit's lines is left out, whatever the
        # scout called it ("f (calls g)" must not slip through a name check).
        sites: list[dict] = []
        names = {n for n in (host.get("name"), pure.get("name")) if n}
        own: list[tuple[str, int, int]] = []
        if pure.get("file") and _lines(pure.get("lines")):
            own.append((pure["file"], *_lines(pure["lines"])))
        if host.get("file", "").endswith(TS_SUFFIXES):
            try:
                for o in node_json(root, "outline", str(root / host["file"])):  # type: ignore[union-attr]
                    if o.get("name") in names and _lines(o.get("lines")):
                        own.append((host["file"], *_lines(o["lines"])))
            except RuntimeError:
                pass
            for n in names:
                try:
                    sites += node_json(root, "callsites", n)  # type: ignore[operator]
                except RuntimeError:
                    pass
        sites += [s for s in scout.get("call_sites", []) if isinstance(s, dict)]
        seen = set()
        for s in sites:
            f, fn, lines = s.get("file"), _ident(s.get("function")), _lines(s.get("lines"))
            if not f or not lines or fn in names or is_test(f) or is_intent(f, sources):
                continue
            if any(f == of and lines[0] <= hi and lines[1] >= lo for of, lo, hi in own):
                continue
            key = (f, fn)
            if key in seen or not (root / f).is_file():
                continue
            seen.add(key)
            src = (root / f).read_text(encoding="utf-8").splitlines()
            excerpt = "\n".join(src[lines[0] - 1 : lines[1]])
            out = dest / "call-sites" / (f.replace("/", "__") + f"__{fn}.md")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(f"# Call site: `{fn}` in `{f}` (lines {lines[0]}-{lines[1]})\n\n```\n{excerpt}\n```\n", encoding="utf-8")
            written.append(str(out))
        # intent sources, copied verbatim
        rows = []
        for label, s in labelled:
            src = root / s
            if not src.exists():
                continue
            target = dest / "intent" / label
            if src.is_dir():
                shutil.copytree(src, target, dirs_exist_ok=True)
                count = sum(1 for p in target.rglob("*") if p.is_file())
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, target)
                count = 1
            rows.append(f"| `intent/{label}` | {count} | {newest_date(src) or 'unknown'} |")
            written += [str(p) for p in sorted(target.rglob('*')) if p.is_file()] if target.is_dir() else [str(target)]
        urls = cfg["intent"].get("site_urls") or []
        (dest / "sources.md").write_text(
            "# Intent sources in this package\n\n| Folder | Files | Newest date found |\n|---|---|---|\n"
            + "\n".join(rows)
            + "\n\nDecisions are dated; a newer decision overrides older docs, docstrings and site text.\n"
            + ("\nLive site URLs you may fetch:\n" + "\n".join(f"- {u}" for u in urls) + "\n" if urls else "\nNo live-site URLs are configured; use the snapshots.\n"),
            encoding="utf-8",
        )
        written.append(str(dest / "sources.md"))
    return [rel(root, Path(p)) if not p.startswith("(") else p for p in written]
