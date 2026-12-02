"""Shared helpers: project root, run directories, config, JSON io, errors."""
from __future__ import annotations

import datetime as _dt
import html
import json
import re
import os
import sys
from pathlib import Path
from typing import Any

try:  # Python >= 3.11
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

CONFIG_REL = Path("verification/lean-proof.toml")
STATE_REL = Path(".lean-proof")

DEFAULT_CONFIG: dict[str, Any] = {
    "project": {
        "host_language": "typescript",
        "test_command": "npm test",
        "lean_dir": "verification/lean",
        "lean_lib": "",  # optional subfolder; default flat: verification/lean/{Spec,Generated,Bridge}
        "core_crate": "verification/core",
    },
    "intent": {"sources": ["docs", "vault", "decisions", "rules", "legal", "site"], "site_urls": []},
    "caps": {"proof_attempts": 3, "loop_rounds": 3},
    "units": [],
}


class LpError(Exception):
    """A user-facing error: printed without a traceback, exit code 1."""


def die(msg: str) -> None:
    raise LpError(msg)


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def find_root(start: str | os.PathLike[str] | None = None) -> Path:
    """Project root: nearest ancestor with the config, a .lean-proof dir, or a .git dir."""
    d = Path(start or os.getcwd()).resolve()
    for cand in [d, *d.parents]:
        if (cand / CONFIG_REL).is_file() or (cand / STATE_REL).is_dir():
            return cand
    for cand in [d, *d.parents]:
        if (cand / ".git").exists():
            return cand
    return d


def load_config(root: Path) -> dict[str, Any]:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    path = root / CONFIG_REL
    if path.is_file():
        if tomllib is None:
            die("Python >= 3.11 is required to read verification/lean-proof.toml")
        with path.open("rb") as fh:
            user = tomllib.load(fh)
        for key, value in user.items():
            if isinstance(value, dict) and isinstance(cfg.get(key), dict):
                cfg[key].update(value)
            else:
                cfg[key] = value
    return cfg


def state_dir(root: Path) -> Path:
    return root / STATE_REL


def current_run(root: Path) -> str:
    marker = state_dir(root) / "current"
    if not marker.is_file():
        die("no run given and no current run; start one with `lp init`")
    return marker.read_text().strip()


def run_dir(root: Path, run: str | None) -> Path:
    run = run or current_run(root)
    d = state_dir(root) / "runs" / run
    if not d.is_dir():
        die(f"run directory not found: {d}")
    return d


def unit_dir(rdir: Path, unit: str) -> Path:
    d = rdir / "units" / unit
    if not d.is_dir():
        die(f"unknown unit {unit!r} in {rdir} (known: {', '.join(sorted(p.name for p in (rdir / 'units').iterdir()))})")
    return d


def load_json(path: Path, default: Any = ...) -> Any:
    if not path.is_file():
        if default is not ...:
            return default
        die(f"missing file: {path}")
    text = path.read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        # Agents sometimes wrap JSON in a fence or add prose; recover the outermost object.
        recovered = extract_json(text)
        if recovered is not None:
            return recovered
        die(f"{path}: invalid JSON ({exc})")


def extract_json(text: str) -> Any:
    """Best effort: the first balanced {...} or [...] block that parses."""
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        while start != -1:
            depth = 0
            in_str = False
            esc = False
            for i in range(start, len(text)):
                ch = text[i]
                if in_str:
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == '"':
                        in_str = False
                    continue
                if ch == '"':
                    in_str = True
                elif ch == opener:
                    depth += 1
                elif ch == closer:
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(text[start : i + 1])
                        except json.JSONDecodeError:
                            break
            start = text.find(opener, start + 1)
    return None


def dump_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def eprint(*args: Any) -> None:
    print(*args, file=sys.stderr)


def rel(root: Path, p: Path) -> str:
    try:
        return str(p.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(p)


_ENTITY = re.compile(r"&(?:gt|lt|amp|quot|apos|#\d+|#x[0-9a-fA-F]+);")


def unescape_html(obj: Any) -> tuple[Any, int]:
    """Undo HTML escaping (&gt; &lt; &amp; …) that sometimes slips into agent answers.

    Cards are maths and plain text, never HTML, so every entity is an artefact. Returns the
    cleaned object and the number of strings changed.
    """
    changed = 0

    def walk(x: Any) -> Any:
        nonlocal changed
        if isinstance(x, str):
            y = x
            for _ in range(3):  # double escapes (&amp;gt;) need two passes
                if not _ENTITY.search(y):
                    break
                y = html.unescape(y)
            if y != x:
                changed += 1
            return y
        if isinstance(x, list):
            return [walk(v) for v in x]
        if isinstance(x, dict):
            return {k: walk(v) for k, v in x.items()}
        return x

    return walk(obj), changed
