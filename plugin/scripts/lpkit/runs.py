"""Run lifecycle: config, init, unit records, open items, doctor, assemble, validate."""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import axioms as axiomslib
from . import metrics as metricslib
from . import spec as speclib
from .common import CONFIG_REL, die, dump_json, load_json, now_iso, rel, state_dir
from .schema import validate_cards, validate_matching, validate_props, validate_run, validate_statements

SCHEMA_VERSION = "1"
STEPS = list(range(15))


def config_init(root: Path, units: list[str], host_language: str, test_command: str, sources: list[str]) -> Path:
    path = root / CONFIG_REL
    if path.exists():
        die(f"{rel(root, path)} exists; edit it instead")
    lines = [
        "# lean-proof configuration",
        "[project]",
        f'host_language = "{host_language}"',
        f'test_command = "{test_command}"',
        'lean_dir = "verification/lean"',
        'lean_lib = ""   # Lean layers live in verification/lean/{Spec,Generated,Bridge}',
        'core_crate = "verification/core"',
        "",
        "[intent]",
        "sources = [" + ", ".join(f'"{s}"' for s in sources) + "]",
        "site_urls = []",
        "",
        "[caps]",
        "proof_attempts = 3",
        "loop_rounds = 3",
        "",
    ]
    for spec_ in units:
        parts = spec_.split(":")
        if len(parts) < 2:
            die(f"unit must be name:file[:entry|helper], got {spec_!r}")
        name, file = parts[0], parts[1]
        kind = parts[2] if len(parts) > 2 else "entry"
        lines += ["[[units]]", f'name = "{name}"', f'file = "{file}"', f'kind = "{kind}"', ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def _new_unit(rdir: Path, name: str, kind: str, file: str, through_step: int, section: str | None = None) -> None:
    from .layout import unit_paths

    udir = rdir / "units" / name
    udir.mkdir(parents=True)
    dump_json(udir / "unit.json", {
        "name": name,
        "kind": kind,
        "host_symbol": {"file": file, "name": name},
        # the domain area whose folder holds the unit's Lean files (ADR-0001 rule 27); None until chosen
        "section": section,
        "lean": unit_paths(section, name) if section else None,
        "pure_core": None,
        "assumptions": [],
        "steps": {str(s): "pending" if s <= through_step else "not_run" for s in STEPS},
    })


def init(root: Path, cfg: dict, units: list[str], through_step: int, scope: list[str] | None = None,
         careful: bool = False) -> str:
    """Start a run: for named units (configured in lean-proof.toml), or for a repo scope whose
    units the main agent selects afterwards (step S: `lp scope`, selection.json, `lp units apply`)."""
    known = {u["name"]: u for u in cfg.get("units", [])}
    if scope is not None:
        from . import scope as scopelib

        scopelib.resolve_scope(root, scope)  # every entry must exist inside the repository
        scope = [s for s in scope] or ["."]
    elif not units:
        units = list(known)
    if not units and scope is None:
        die("no units and no scope (lp init --scope <path> …, or lp config init --unit name:file:entry …)")
    missing = [u for u in units if u not in known]
    if missing:
        die(f"units not in verification/lean-proof.toml: {', '.join(missing)}")
    run_id = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    rdir = state_dir(root) / "runs" / run_id
    (rdir / "units").mkdir(parents=True)
    for u in units:
        _new_unit(rdir, u, known[u].get("kind", "entry"), known[u]["file"], through_step, known[u].get("section"))
    review = "careful" if careful else "focused"
    dump_json(rdir / "config.json", {"caps": cfg["caps"], "through_step": through_step, "units": units, "scope": scope,
                                     "review": review, "intent": cfg["intent"], "project": cfg["project"]})
    what = f"scope {', '.join(scope)} (units selected in step S)" if scope is not None and not units else f"units: {', '.join(units)}"
    (rdir / "log.md").write_text(f"# Run {run_id}\n\nStarted {now_iso()}, {what}, through step {through_step}, "
                                 f"review mode {review}.\n\n", encoding="utf-8")
    (state_dir(root) / "current").write_text(run_id + "\n", encoding="utf-8")
    gi = state_dir(root) / ".gitignore"
    if not gi.exists():
        gi.write_text("# runs are reviewed via review.md; keep them out of git unless you want them\nruns/\ncurrent\nspec-unlocked\n", encoding="utf-8")
    return run_id


def units_apply(root: Path, rdir: Path) -> dict:
    """Step S: turn the selected candidates of <run>/selection.json into units."""
    from . import scope as scopelib

    from .common import load_config
    from .layout import set_config_section

    sel = load_json(rdir / "selection.json")
    conf = load_json(rdir / "config.json")
    configured = {u["name"]: u.get("section") for u in load_config(root).get("units", []) if isinstance(u, dict)}
    problems = scopelib.validate_selection(sel, root, conf.get("scope"), {k: v for k, v in configured.items() if v})
    if problems:
        die("selection.json:\n  " + "\n  ".join(problems))
    chosen = [{"name": c["name"], "file": c["file"], "kind": c.get("kind", "entry"), "section": c["section"]}
              for c in sel["candidates"] if c["decision"] == "selected"]
    added = scopelib.append_units(root, chosen)
    for u in chosen:
        if u["name"] in configured and not configured[u["name"]]:
            set_config_section(root, u["name"], u["section"])
    created = []
    for u in chosen:
        if not (rdir / "units" / u["name"]).is_dir():
            _new_unit(rdir, u["name"], u["kind"], u["file"], conf["through_step"], u["section"])
            created.append(u["name"])
    conf["units"] = list(dict.fromkeys(list(conf.get("units") or []) + [u["name"] for u in chosen]))
    dump_json(rdir / "config.json", conf)
    with (rdir / "log.md").open("a", encoding="utf-8") as fh:
        fh.write(f"- step S: selected {', '.join(u['name'] + ' (' + u['section'] + ')' for u in chosen)}; "
                 f"{sum(1 for c in sel['candidates'] if c['decision'] == 'skipped')} candidates skipped (selection.json)\n")
    return {"units": conf["units"], "added_to_config": added, "unit_dirs_created": created}


def unit_set(rdir: Path, unit: str, *, kind: str | None, pure_core: str | None, lines: str | None, step0: str | None,
             step: list[str], assumption: list[str], switch_over: str | None, port: str | None,
             section: str | None = None, root: Path | None = None) -> dict:
    udir = rdir / "units" / unit
    info = load_json(udir / "unit.json")
    if kind:
        info["kind"] = kind
    if section:
        from .layout import check_section, set_config_section, unit_paths

        info["section"] = check_section(section)
        info["lean"] = unit_paths(section, unit)
        if root is not None:
            set_config_section(root, unit, section)
    if pure_core:
        file, _, name = pure_core.partition(":")
        if not name:
            die("--pure-core must be <file>:<function>")
        info["pure_core"] = {**(info.get("pure_core") or {}), "file": file, "name": name, "extracted": file != info["host_symbol"]["file"] or name != info["host_symbol"]["name"]}
    if lines:
        info.setdefault("pure_core", {})
        info["pure_core"]["lines"] = lines
    if step0:
        info["step0"] = _json_arg(step0, "--step0")
        if info.get("pure_core") is not None:
            info["pure_core"]["extracted"] = bool(info["step0"].get("extracted", info["pure_core"].get("extracted", False)))
    for s in step:
        num, _, status = s.partition("=")
        if num not in info["steps"] or status not in ("done", "skipped", "failed", "not_run", "pending", "cap_hit"):
            die(f"--step must be N=done|skipped|failed|not_run|pending|cap_hit, got {s!r}")
        info["steps"][num] = status
    info["assumptions"] = info.get("assumptions", []) + [a for a in assumption if a not in info.get("assumptions", [])]
    if switch_over:
        info["switch_over"] = _json_arg(switch_over, "--switch-over")
    if port:
        info["port"] = check_port(_json_arg(port, "--port"))
    dump_json(udir / "unit.json", info)
    return info


def check_port(port: dict) -> dict:
    """Step 12 also proves the boundary: the binding rejects every input outside the proven ranges."""
    if "scoped_comparison" not in port:
        return port
    oor = port.get("out_of_range")
    if not isinstance(oor, dict) or not isinstance(oor.get("inputs"), int) or oor["inputs"] < 1:
        die('--port: step 12 also calls the facade with inputs outside the proven ranges; record '
            '"out_of_range": {"inputs": N, "rejected": N} (references/port.md)')
    if oor.get("rejected") != oor["inputs"]:
        die(f"--port: the binding accepted {oor['inputs'] - int(oor.get('rejected') or 0)} of {oor['inputs']} inputs "
            "outside the proven ranges; make it reject them (references/port.md) and run step 12 again")
    return port


def mark_steps(rdir: Path, unit: str, steps: dict[str, str]) -> None:
    """Bookkeeping done by the lp command that completes a step (never downgrades 'done')."""
    path = rdir / "units" / unit / "unit.json"
    info = load_json(path)
    for num, status in steps.items():
        if info["steps"].get(num) not in (None, "not_run") and info["steps"].get(num) != "done":
            info["steps"][num] = status
    dump_json(path, info)


def _json_arg(value: str, flag: str) -> dict:
    try:
        obj = json.loads(Path(value).read_text() if Path(value).is_file() else value)
    except json.JSONDecodeError as exc:
        die(f"{flag}: invalid JSON ({exc})")
    if not isinstance(obj, dict):
        die(f"{flag}: expected a JSON object")
    return obj


def open_item_add(rdir: Path, unit: str, statement: str, attempts: int, reason: str, summary: str) -> dict:
    items = load_json(rdir / "open-items.json", [])
    item = {"unit": unit, "statement": statement, "attempts": attempts, "reason": reason, "summary": summary, "since": now_iso()}
    items = [i for i in items if not (i["unit"] == unit and i["statement"] == statement)] + [item]
    dump_json(rdir / "open-items.json", items)
    return item


LP_CMD = re.compile(r"lp\.py ([a-z-]+(?: [a-z-]+)*(?: --[a-z-]+)*)")


def ci_install(root: Path, crate: str, force: bool = False) -> dict:
    """Vendor the pinned toolchain installer and lp into the host repo and add the proof workflow.

    A workflow the repository already has and changed is kept (its own steps would be lost);
    the result lists the `lp` checks of the current template it lacks, to add by hand."""
    plugin = Path(__file__).resolve().parents[2]
    written = []
    tc_src = plugin / "toolchain"
    if not tc_src.is_dir():
        die(f"toolchain directory missing in the plugin: {tc_src}")
    tc_dst = root / "verification" / "toolchain"
    shutil.copytree(tc_src, tc_dst, dirs_exist_ok=True)
    written.append(rel(root, tc_dst))
    tools = root / "verification" / "tools" / "lean-proof"
    if tools.exists():
        shutil.rmtree(tools)
    shutil.copytree(plugin / "scripts", tools, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    written.append(rel(root, tools))
    wf = root / ".github" / "workflows" / "lean-proof.yml"
    template = (plugin / "skills" / "verify" / "templates" / "lean-proof-ci.yml").read_text().replace("__CRATE__", crate)
    current = wf.read_text(encoding="utf-8") if wf.is_file() else None
    missing: list[str] = []
    if current is None or force or current == template:
        wf.parent.mkdir(parents=True, exist_ok=True)
        wf.write_text(template, encoding="utf-8")
        written.append(rel(root, wf))
        workflow = "written"
    else:
        have = set(LP_CMD.findall(current))
        missing = [f"lp.py {c}" for c in dict.fromkeys(LP_CMD.findall(template)) if c not in have]
        workflow = "kept (the repository changed it; --force replaces it)"
    return {"written": written, "workflow": workflow, "missing_lp_checks": missing}


def _pinned_versions() -> dict[str, str]:
    """KEY=VALUE pairs of the plugin's toolchain/versions.env (empty if it is missing)."""
    path = Path(__file__).resolve().parents[2] / "toolchain" / "versions.env"
    out: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def doctor(root: Path, cfg: dict) -> dict:
    def ver(cmd: list[str]) -> str | None:
        exe = shutil.which(cmd[0])
        if not exe:
            return None
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        except Exception:
            return exe
        text = (out.stdout or out.stderr).strip()
        first = text.splitlines()[0] if text else exe
        return first if out.returncode == 0 else f"error: {first}"

    def ok(value: object) -> bool:
        return bool(value) and not str(value).startswith("error")

    pinned = _pinned_versions().get("LEAN_TOOLCHAIN")
    installed = ""
    if shutil.which("elan"):
        try:
            installed = subprocess.run(["elan", "toolchain", "list"], capture_output=True, text=True, timeout=60).stdout
        except Exception:
            pass
    nm = root / "node_modules"
    report = {
        "node": ver(["node", "--version"]),
        "npm": ver(["npm", "--version"]),
        "python3": ver(["python3", "--version"]),
        "typescript (host)": (nm / "typescript").is_dir(),
        "fast-check (host)": (nm / "fast-check").is_dir(),
        "stryker (host)": (nm / "@stryker-mutator" / "core").is_dir(),
        "elan": ver(["elan", "--version"]),
        # Lake projects pin their Lean version in lean-toolchain; elan needs no default toolchain.
        "lean toolchain (pinned)": (f"{pinned} installed" if installed and pinned in installed else f"{pinned} missing") if pinned else None,
        "lake": ver(["lake", f"+{pinned}", "--version"] if pinned else ["lake", "--version"]),
        "lean": ver(["lean", f"+{pinned}", "--version"] if pinned else ["lean", "--version"]),
        "charon": ver(["charon", "version"]) or ver(["charon", "--version"]),
        "aeneas": ver(["aeneas", "-version"]),
        "cargo": ver(["cargo", "--version"]),
        "LP_TOOLCHAIN_DIR": os.environ.get("LP_TOOLCHAIN_DIR"),
        "config": (root / CONFIG_REL).is_file(),
    }
    hints = []
    if not report["fast-check (host)"]:
        hints.append("npm i -D fast-check   (step 5)")
    if not report["stryker (host)"]:
        hints.append("npm i -D @stryker-mutator/core @stryker-mutator/vitest-runner   (step 6; or the runner for your test framework)")
    if not (ok(report["lake"]) and ok(report["charon"]) and ok(report["aeneas"])):
        hints.append("Lean/Aeneas/Charon missing (steps 7-11): see references/toolchain.md (bash ${CLAUDE_PLUGIN_ROOT}/toolchain/install.sh, then source ${CLAUDE_PLUGIN_ROOT}/toolchain/env.sh)")
    else:
        hints.append("proof toolchain ready: elan selects the pinned Lean per project (lean-toolchain); a missing elan default toolchain is fine")
    report["hints"] = hints
    return report


def _cards(udir: Path, role: str) -> dict:
    return load_json(udir / f"cards.{role}.json", {"cards": []})


def _conflict_paths(conflict: dict) -> frozenset[str]:
    """The source files a conflict names, without package prefixes and trailing remarks."""
    paths = set()
    for src in conflict.get("sources") or []:
        t = str(src).strip().lower()
        t = re.split(r"[\s(:'\"]", t, maxsplit=1)[0]
        for pre in ("code/", "intent/"):
            if t.startswith(pre):
                t = t[len(pre):]
        if t:
            paths.add(t)
    return frozenset(paths)


def merge_conflicts(agent2: list[dict], mine: list[dict]) -> list[dict]:
    """Agent 2's conflicts first, then the orchestrator's; one entry per set of sources."""
    out: list[dict] = []
    seen: list[frozenset[str]] = []
    for c in list(agent2) + list(mine):
        key = _conflict_paths(c)
        if len(key) >= 2 and any(key <= k or k <= key for k in seen if len(k) >= 2):
            continue
        if key:
            seen.append(key)
        out.append(c)
    return out


def assemble(root: Path, cfg: dict, rdir: Path) -> dict:
    conf = load_json(rdir / "config.json")
    units = []
    problems: list[str] = []
    for udir in sorted((rdir / "units").iterdir()):
        info = load_json(udir / "unit.json")
        cur, inten = _cards(udir, "current"), _cards(udir, "intended")
        matching = load_json(udir / "matching.json", {})
        props = load_json(udir / "props.json", None)
        statements = load_json(udir / "statements.json", [])
        for label, doc, role in (("cards.current", cur, "current"), ("cards.intended", inten, "intended")):
            if doc.get("cards"):
                problems += [f"{info['name']}/{label}: {p}" for p in validate_cards(doc, role)]
        if matching:
            problems += [f"{info['name']}/matching: {p}" for p in validate_matching(matching, {c['id'] for c in cur.get('cards', [])}, {c['id'] for c in inten.get('cards', [])})]
        if props is not None:
            problems += [f"{info['name']}/props: {p}" for p in validate_props(props, {c['id'] for c in cur.get('cards', []) + inten.get('cards', [])})]
        problems += [f"{info['name']}/statements: {p}" for p in validate_statements(statements)]
        units.append({
            **info,
            "cards": {"current": cur.get("cards", []), "intended": inten.get("cards", [])},
            "agent2": {k: inten.get(k, []) for k in ("source_conflicts", "caller_responsibilities", "open_questions")},
            "matching": matching,
            "source_conflicts": merge_conflicts(inten.get("source_conflicts", []), matching.get("source_conflicts", [])),
            "props": props,
            "outcomes": load_json(udir / "outcomes.json", []),
            "mutation": load_json(udir / "mutation.json", None),
            "evalcheck": load_json(udir / "evalcheck.json", None),
            "statements": statements,
        })
    open_items = load_json(rdir / "open-items.json", [])
    sorry = speclib.sorry_report(root, cfg)
    trust = attach_axioms(rdir, units, speclib.lean_base(root, cfg))
    run = {
        "schema_version": SCHEMA_VERSION,
        "run_id": rdir.name,
        "assembled_at": now_iso(),
        "through_step": conf.get("through_step"),
        "caps": conf.get("caps"),
        "scope": conf.get("scope"),
        "review": conf.get("review", "focused"),
        "sources": load_json(rdir / "sources.json", None),
        "selection": load_json(rdir / "selection.json", None),
        "units": units,
        "open_items": open_items,
        "sorry": sorry,
        "axioms": trust,
        "metrics": metricslib.compute(units, sorry, open_items),
        "problems": problems,
    }
    dump_json(rdir / "run.json", run)
    return run


def attach_axioms(rdir: Path, units: list[dict], lean_dir: Path) -> dict | None:
    """Mark every statement a unit calls proven with what `lp spec axioms` found (`proof.axioms_ok`:
    True, False, or None when no current check covers it). A check is stale once the Lean sources
    it read have changed."""
    trust = load_json(rdir / "axioms.json", None)
    if trust is not None and trust.get("sources_hash") != axiomslib.sources_hash(lean_dir):
        trust = {**trust, "stale": True}
    claims = {} if not trust or trust.get("stale") else {(c.get("unit"), c.get("statement")): c for c in trust.get("claims", [])}
    for u in units:
        for s in u.get("statements", []):
            proof = s.get("proof") if isinstance(s.get("proof"), dict) else None
            if not proof or proof.get("status") != "proven":
                continue
            c = claims.get((u["name"], s.get("name")))
            proof["axioms_ok"] = c["ok"] if c else None
            if c and not c["ok"]:
                proof["axioms_why"] = c["why"]
    if trust is None:
        return None
    keep = ("pass", "stale", "standard_axioms", "theorems", "extra_axioms", "statements", "checked_at")
    return {k: trust[k] for k in keep if k in trust}


def validate(rdir: Path) -> list[str]:
    run = load_json(rdir / "run.json", None)
    if run is None:
        return ["run.json missing; run `lp assemble` first"]
    out = validate_run(run) + run.get("problems", [])
    if not (rdir / "review.md").is_file():
        out.append("review.md missing; run `lp review`")
    if run.get("sorry"):
        out.append(f"{len(run['sorry'])} sorry/admit/axiom in Spec/Bridge")
    claimed = [(u["name"], s) for u in run.get("units", []) for s in u.get("statements", [])
               if (s.get("proof") or {}).get("status") == "proven"]
    for name, s in claimed:
        if s["proof"].get("axioms_ok") is False:
            out.append(f"{name}: {s['name']} is marked proven, but Lean's axiom check says {s['proof'].get('axioms_why')}")
    unchecked = [s for _, s in claimed if s["proof"].get("axioms_ok") is None]
    trust = run.get("axioms") or {}
    if unchecked:
        why = "the Lean sources changed after the last check" if trust.get("stale") else "no axiom check covers them"
        out.append(f"{len(unchecked)} statements are marked proven, but {why}: run `lp spec axioms --run {run['run_id']}`, "
                   "then `lp assemble`")
    if not trust.get("stale"):
        for b in trust.get("extra_axioms", []):
            out.append(f"theorem {b['theorem']} rests on {', '.join(b['axioms'])} "
                       "(only propext, Classical.choice and Quot.sound are allowed)")
    return out
