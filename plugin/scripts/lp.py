#!/usr/bin/env python3
"""lp — deterministic helpers of the lean-proof skill (stdlib only, Python >= 3.11).

Run `lp <command> --help` for details. All commands work from anywhere inside the host repo.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lpkit import axioms as axiomslib  # noqa: E402
from lpkit import classify as classifylib  # noqa: E402
from lpkit import evalcheck as evalchecklib  # noqa: E402
from lpkit import index as indexlib  # noqa: E402
from lpkit import layout as layoutlib  # noqa: E402
from lpkit import mutation as mutationlib  # noqa: E402
from lpkit import nextsteps as nextlib  # noqa: E402
from lpkit import package as packagelib  # noqa: E402
from lpkit import review as reviewlib  # noqa: E402
from lpkit import runs as runslib  # noqa: E402
from lpkit import scope as scopelib  # noqa: E402
from lpkit import sources as sourceslib  # noqa: E402
from lpkit import spec as speclib  # noqa: E402
from lpkit.common import LpError, dump_json, find_root, load_config, load_json, rel, run_dir, unescape_html, unit_dir  # noqa: E402
from lpkit.schema import validate_cards, validate_matching, validate_props, validate_run, validate_statements  # noqa: E402


def out(obj: object) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False) if not isinstance(obj, str) else obj)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="lp", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", help="host repository root (default: discovered from the cwd)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("config", help="create verification/lean-proof.toml")
    s.add_argument("action", choices=["init", "show"])
    s.add_argument("--unit", action="append", default=[], help="name:file[:entry|helper] (repeatable)")
    s.add_argument("--host-language", default="typescript")
    s.add_argument("--test-command", default="npm test")
    s.add_argument("--source", action="append", default=[], help="intent source dir/file (repeatable)")

    s = sub.add_parser("doctor", help="check the tools each step needs")

    s = sub.add_parser("ci", help="install the proof CI into the host repo (toolchain pins, lp, workflow)")
    s.add_argument("action", choices=["install"])
    s.add_argument("--crate", required=True, help="name of the pure Rust core crate (also the .llbc name)")
    s.add_argument("--force", action="store_true", help="replace a lean-proof.yml the repository changed")

    s = sub.add_parser("init", help="start a run")
    s.add_argument("--units", default="", help="comma-separated unit names (default: all configured)")
    s.add_argument("--scope", nargs="+", help="repo scope (paths/globs); units are selected in step S")
    s.add_argument("--through-step", type=int, default=14)
    s.add_argument("--careful", action="store_true",
                   help="also ask the owner about every behaviour no source confirms (default: only where sources and code disagree)")

    s = sub.add_parser("scope", help="step S: inventory of candidate functions in the run's scope (or the given paths)")
    s.add_argument("paths", nargs="*")
    s.add_argument("--run")

    s = sub.add_parser("sources", help="sources of truth: scan the repo, record what the run uses (snapshots outside paths)")
    s.add_argument("action", choices=["scan", "add", "skip", "connector", "show"])
    s.add_argument("--run")
    s.add_argument("--name", help="add: short name (snapshots appear as intent/<name>)")
    s.add_argument("--path", help="add/skip: repo path, or a folder outside the repo (snapshotted into the run)")
    s.add_argument("--origin", default="", help="add: where it came from, e.g. 'secondbrain: Efforts/X/decisions'")
    s.add_argument("--given-by", default="scan", help="add: owner (named on invoke or in the config) | scan | config")
    s.add_argument("--reason", default="", help="add/skip: one line, shown in the review")
    s.add_argument("--from-connector", action="store_true", help="add: notes fetched from a connector (each needs origin:)")
    s.add_argument("--query", action="append", default=[], help="connector: a search you ran (repeatable)")
    s.add_argument("--result", default="", help="connector: what came back, or 'none available' / 'off'")

    s = sub.add_parser("units", help="step S: turn <run>/selection.json into units")
    s.add_argument("action", choices=["apply"])
    s.add_argument("--run")

    s = sub.add_parser("unit", help="update a unit record")
    s.add_argument("action", choices=["set", "show"])
    s.add_argument("unit")
    s.add_argument("--run")
    s.add_argument("--kind", choices=["entry", "helper"])
    s.add_argument("--section", help="domain area of the unit (PascalCase, e.g. Booking): its Lean files go to "
                   "Spec/<Section>/<Unit>/; also written to lean-proof.toml")
    s.add_argument("--pure-core", help="<file>:<function> of the pure core")
    s.add_argument("--lines", help="line range of the pure core, e.g. 10-48")
    s.add_argument("--step0", help="JSON (or file) with the step-0 check: {extracted, inputs, identical, details}")
    s.add_argument("--step", action="append", default=[], help="N=done|skipped|failed|not_run|cap_hit (repeatable)")
    s.add_argument("--assumption", action="append", default=[], help="what a statement assumes / does not cover (repeatable)")
    s.add_argument("--switch-over", help="JSON: {done, blocked_by, details}")
    s.add_argument("--port", help="JSON: {crate, function, scoped_comparison, out_of_range, intended_differences, "
                   "unexplained_differences}")

    s = sub.add_parser("package", help="build a blind agent's context package")
    s.add_argument("--run")
    s.add_argument("--unit", required=True)
    s.add_argument("--role", required=True, choices=["current", "intended", "backtranslate"])
    s.add_argument("--scout", help="scout JSON (default units/<unit>/scout.json)")
    s.add_argument("--statement", help="statement name (backtranslate)")
    s.add_argument("--all", action="store_true", help="backtranslate: one package per statement in units/<unit>/statements.json")

    s = sub.add_parser("ts", help="TypeScript helpers (outline, strip, callsites)")
    s.add_argument("action", choices=["outline", "strip", "callsites"])
    s.add_argument("target", help="file (outline/strip) or function name (callsites)")

    s = sub.add_parser("cards", help="validate the agents' cards of a unit")
    s.add_argument("action", choices=["check"])
    s.add_argument("--run")
    s.add_argument("--unit", required=True)

    s = sub.add_parser("check", help="validate one file: cards-current|cards-intended|matching|props|statements|run")
    s.add_argument("kind", choices=["cards-current", "cards-intended", "matching", "props", "statements", "run"])
    s.add_argument("file")

    s = sub.add_parser("classify", help="apply the outcome table of spec §6 to a unit")
    s.add_argument("--run")
    s.add_argument("--unit", required=True)

    s = sub.add_parser("mutation", help="record the per-function mutation score from a Stryker JSON report")
    s.add_argument("action", choices=["record"])
    s.add_argument("--run")
    s.add_argument("--unit", required=True)
    s.add_argument("--report", required=True, help="Stryker JSON report (reports/mutation/mutation.json)")
    s.add_argument("--file", required=True, help="source file of the pure core, relative to the repo root")
    s.add_argument("--lines", required=True, help="line range of the pure core, e.g. 10-48")
    s.add_argument("--equivalent", action="append", default=[], help="<mutant id>:<reason> (repeatable)")

    s = sub.add_parser("spec", help="spec layer: freeze | check | stamp | unlock | lock | sorry | axioms | list | "
                       "layout | move | index (axioms: Lean checks which axioms every Bridge proof rests on; with "
                       "--run also each statement marked proven, written to <run>/axioms.json. layout: where each "
                       "unit's Lean files are and which to move into its section; move: put --unit into --section; "
                       "index: write verification/PROOFS.md, --check fails when it is out of date)")
    s.add_argument("action", choices=["freeze", "check", "stamp", "unlock", "lock", "sorry", "axioms", "list",
                                      "layout", "move", "index"])
    s.add_argument("--run")
    s.add_argument("--unit", help="move: the unit")
    s.add_argument("--section", help="move: its section (PascalCase, e.g. Booking)")
    s.add_argument("--check", action="store_true", help="index: only check that PROOFS.md is up to date")
    s.add_argument("--statement")
    s.add_argument("--text-file", help="plain-language back-translation for `stamp`")
    s.add_argument("--tldr", help="stamp: one short sentence in plain words, what the statement proves")
    s.add_argument("--reason", default="initial run")

    s = sub.add_parser("evalcheck", help="step 8: compare Lean #eval output with expected values, and check that "
                       "`validInput` holds on every input (entry functions)")
    s.add_argument("--run")
    s.add_argument("--unit", required=True)
    s.add_argument("--lean-file", required=True)
    s.add_argument("--expected", required=True)

    s = sub.add_parser("open-item", help="record an unproven statement")
    s.add_argument("action", choices=["add", "list"])
    s.add_argument("--run")
    s.add_argument("--unit")
    s.add_argument("--statement")
    s.add_argument("--attempts", type=int, default=0)
    s.add_argument("--reason", default="")
    s.add_argument("--summary", default="")

    s = sub.add_parser("next", help="the owner's next steps: list them (from run.json), or add one only the main "
                       "agent knows (a PR to merge, a check to make required)")
    s.add_argument("action", choices=["add", "list"])
    s.add_argument("--run")
    s.add_argument("--what", default="", help="add: the step, one sentence")
    s.add_argument("--where", default="", help="add: where to do it (a PR link, a file)")
    s.add_argument("--how", default="", help="add: how, one sentence")

    s = sub.add_parser("decision", help="record the owner's answer to a review item as a dated decision in "
                       "verification/decisions/ (read by every later run)")
    s.add_argument("action", choices=["add", "list"])
    s.add_argument("--run", help="the run whose review the owner answered (its title names it)")
    s.add_argument("--unit")
    s.add_argument("--outcome", help="the item's id, e.g. O11 (omit for a question of the run's own: --text is the rule)")
    s.add_argument("--answer", choices=list(nextlib.ANSWERS))
    s.add_argument("--text", default="", help="change: what it should do instead (keep: an optional note; without "
                   "--outcome: the owner's rule in their words)")
    s.add_argument("--title", default="", help="optional title of the decision file")

    s = sub.add_parser("assemble", help="build run.json from the unit files and compute metrics")
    s.add_argument("--run")
    s = sub.add_parser("review", help="render review.md from run.json")
    s.add_argument("--run")
    s = sub.add_parser("validate", help="final checks of a run")
    s.add_argument("--run")

    a = p.parse_args(argv)
    root = find_root(a.root)
    cfg = load_config(root)

    if a.cmd == "config":
        if a.action == "init":
            path = runslib.config_init(root, a.unit, a.host_language, a.test_command, a.source or cfg["intent"]["sources"])
            out(f"wrote {rel(root, path)}")
        else:
            out(cfg)
    elif a.cmd == "doctor":
        out(runslib.doctor(root, cfg))
    elif a.cmd == "ci":
        res = runslib.ci_install(root, a.crate, a.force)
        if res["missing_lp_checks"]:
            res["todo"] = ("add a step for each missing check to .github/workflows/lean-proof.yml, after the "
                           "`lake build` step, as in the template (templates/lean-proof-ci.yml)")
        out({**res, "owner_todo": "make the `lean-proof / proofs` check required for PRs into the main branches"})
    elif a.cmd == "init":
        units = [u.strip() for u in a.units.split(",") if u.strip()]
        run_id = runslib.init(root, cfg, units, a.through_step, a.scope, a.careful)
        out({"run": run_id, "dir": rel(root, root / ".lean-proof" / "runs" / run_id)})
    elif a.cmd == "scope":
        rdir = None
        try:
            rdir = run_dir(root, a.run)
        except LpError:
            if a.run:
                raise
        paths = a.paths or (scopelib.scope_of_run(rdir) if rdir else None) or ["."]
        intent_paths = [path for _, path in sourceslib.intent_sources(cfg, rdir)]
        inv = scopelib.inventory(root, cfg, paths, lambda f: packagelib.node_json(root, "outline", str(f)), intent_paths)
        if rdir:
            scopelib.write_inventory(rdir, inv)
        out(inv)
    elif a.cmd == "sources":
        rdir = run_dir(root, a.run)
        if a.action == "scan":
            cands = sourceslib.scan(root)
            dump_json(rdir / "sources-scan.json", cands)
            out({"candidates": cands, "configured": cfg["intent"]["sources"], "recorded": sourceslib.load(rdir)})
        elif a.action == "add":
            if not (a.name and a.path and a.reason):
                raise LpError("sources add needs --name, --path and --reason")
            out(sourceslib.add(root, rdir, a.name, a.path, a.origin, a.given_by, a.reason, a.from_connector))
        elif a.action == "skip":
            if not (a.path and a.reason):
                raise LpError("sources skip needs --path and --reason")
            sourceslib.skip(rdir, a.path, a.reason)
            out(sourceslib.load(rdir))
        elif a.action == "connector":
            if not (a.name and a.result):
                raise LpError("sources connector needs --name (the connector, or 'none') and --result")
            out(sourceslib.connector(rdir, a.name, a.query, a.result))
        else:
            out(sourceslib.load(rdir))
    elif a.cmd == "units":
        out(runslib.units_apply(root, run_dir(root, a.run)))
    elif a.cmd == "unit":
        rdir = run_dir(root, a.run)
        unit_dir(rdir, a.unit)
        if a.action == "show":
            out(load_json(rdir / "units" / a.unit / "unit.json"))
        else:
            out(runslib.unit_set(rdir, a.unit, kind=a.kind, pure_core=a.pure_core, lines=a.lines, step0=a.step0, step=a.step,
                                 assumption=a.assumption, switch_over=a.switch_over, port=a.port, section=a.section,
                                 root=root))
    elif a.cmd == "package":
        rdir = run_dir(root, a.run)
        if a.role == "backtranslate" and not (a.statement or a.all):
            raise LpError("backtranslate needs --statement <name> or --all")
        files = packagelib.build(root, cfg, rdir, a.unit, a.role, Path(a.scout) if a.scout else None, a.statement)
        pk = rdir / "units" / a.unit / "packages"
        if a.role != "backtranslate" and (pk / "current").is_dir() and (pk / "intended").is_dir():
            runslib.mark_steps(rdir, a.unit, {"1": "done", "2": "done"})
        out({"package": rel(root, rdir / "units" / a.unit / "packages" / a.role), "files": files})
    elif a.cmd == "ts":
        if a.action == "callsites":
            out(packagelib.node_json(root, "callsites", a.target))
        else:
            res = packagelib.node_json(root, a.action, str(Path(a.target).resolve()))
            out(res if isinstance(res, str) else res)
    elif a.cmd == "cards":
        rdir = run_dir(root, a.run)
        udir = unit_dir(rdir, a.unit)
        problems = []
        for role in ("current", "intended"):
            doc, unescaped = unescape_html(load_json(udir / f"cards.{role}.json"))
            if unescaped:
                print(f"note: cards.{role}.json: undid HTML escaping (&gt; &lt; &amp;) in {unescaped} strings", file=sys.stderr)
            prefix = "C" if role == "current" else "I"
            cards = doc.get("cards") if isinstance(doc, dict) else None
            if isinstance(cards, list) and any(isinstance(c, dict) and not c.get("id") for c in cards):
                used = {c.get("id") for c in cards if isinstance(c, dict)}
                n = 1
                for c in cards:
                    if isinstance(c, dict) and not c.get("id"):
                        while f"{prefix}{n}" in used:
                            n += 1
                        c["id"] = f"{prefix}{n}"
                        used.add(c["id"])
                print(f"note: cards.{role}.json had cards without ids; numbered them in card order", file=sys.stderr)
            problems += [f"cards.{role}.json: {x}" for x in validate_cards(doc, role)]
            dump_json(udir / f"cards.{role}.json", doc)  # normalises recovered JSON and assigned ids
        if problems:
            out("\n".join(problems))
            return 1
        runslib.mark_steps(rdir, a.unit, {"3": "done"})
        out("cards ok")
    elif a.cmd == "check":
        doc = load_json(Path(a.file))
        problems = {
            "cards-current": lambda: validate_cards(doc, "current"),
            "cards-intended": lambda: validate_cards(doc, "intended"),
            "matching": lambda: validate_matching(doc, {r.get("current") for r in doc.get("relations", [])} | {s.get("card") for s in doc.get("superseded", [])}, {r.get("intended") for r in doc.get("relations", [])} | {c.get("card") for c in doc.get("intended_checks", [])}),
            "props": lambda: validate_props(doc, {r.get("card") for r in doc.get("results", [])}),
            "statements": lambda: validate_statements(doc),
            "run": lambda: validate_run(doc),
        }[a.kind]()
        out("\n".join(problems) if problems else "ok")
        return 1 if problems else 0
    elif a.cmd == "classify":
        rdir = run_dir(root, a.run)
        outcomes = classifylib.run_classify(unit_dir(rdir, a.unit), a.unit)
        done = {"4": "done"}
        if (rdir / "units" / a.unit / "props.json").is_file():
            done["5"] = "done"
        runslib.mark_steps(rdir, a.unit, done)
        counts: dict[str, int] = {}
        for o in outcomes:
            counts[o["outcome"]] = counts.get(o["outcome"], 0) + 1
        out({"unit": a.unit, "counts": counts, "outcomes": [{k: o[k] for k in ("id", "outcome", "cards", "summary")} for o in outcomes]})
    elif a.cmd == "mutation":
        rdir = run_dir(root, a.run)
        udir = unit_dir(rdir, a.unit)
        eq = {}
        for e in a.equivalent:
            mid, _, reason = e.partition(":")
            if not reason:
                raise LpError("--equivalent needs <id>:<reason>")
            eq[mid] = reason
        res = mutationlib.score(root, Path(a.report).resolve(), a.file, a.lines, eq)
        dump_json(udir / "mutation.json", res)
        runslib.mark_steps(rdir, a.unit, {"6": "done" if res["passes"] else "failed"})
        out(res)
    elif a.cmd == "spec":
        if a.action == "unlock":
            speclib.unlock(root, a.run, a.reason)
            out("spec layer unlocked")
        elif a.action == "lock":
            speclib.lock(root)
            out("spec layer locked")
        elif a.action == "freeze":
            doc = speclib.freeze(root, cfg)
            out({name: v["hash"][:12] for name, v in doc["statements"].items()})
        elif a.action == "check":
            problems = speclib.check(root, cfg)
            out("\n".join(problems) if problems else "spec layer ok")
            return 1 if problems else 0
        elif a.action == "stamp":
            if not (a.statement and a.text_file):
                raise LpError("stamp needs --statement and --text-file")
            h = speclib.stamp(root, cfg, a.statement, Path(a.text_file).read_text(encoding="utf-8"), a.tldr)
            out(f"stamped {a.statement} with spec-hash {h[:12]}")
        elif a.action == "sorry":
            hits = speclib.sorry_report(root, cfg)
            out("\n".join(hits) if hits else "no sorry/admit/axiom")
            return 1 if hits else 0
        elif a.action == "axioms":
            res = axiomslib.check(root, cfg, run_dir(root, a.run) if a.run else None)
            text, ok = axiomslib.summary(res)
            out(text)
            return 0 if ok else 1
        elif a.action == "layout":
            rows = layoutlib.layout(root, cfg)
            todo = [r["action"] for r in rows if r["action"]]
            out({"units": rows, "todo": todo})
            return 0
        elif a.action == "move":
            if not (a.unit and a.section):
                raise LpError("spec move needs --unit and --section")
            rdir = None
            try:
                rdir = run_dir(root, a.run)
            except LpError:
                if a.run:
                    raise
            out(layoutlib.move(root, cfg, rdir, a.unit, a.section))
        elif a.action == "index":
            fresh, path = indexlib.write(root, cfg, check_only=a.check)
            if a.check:
                out(f"{rel(root, path)} is up to date" if fresh else
                    f"{rel(root, path)} is out of date: run `lp spec index` and commit it")
                return 0 if fresh else 1
            out(f"{rel(root, path)} {'unchanged' if fresh else 'written'}")
        else:
            out(speclib.compute(root, cfg))
    elif a.cmd == "evalcheck":
        rdir = run_dir(root, a.run)
        udir = unit_dir(rdir, a.unit)
        lean_dir = root / cfg["project"]["lean_dir"]
        entry = load_json(udir / "unit.json", {}).get("kind") == "entry"
        link = evalchecklib.precondition_link(root, cfg, udir, Path(a.lean_file)) if entry else []
        res = evalchecklib.run(lean_dir, Path(a.lean_file), Path(a.expected), udir / "evalcheck.json",
                               require_valid=entry, link_problems=link)
        if res["pass"]:
            runslib.mark_steps(rdir, a.unit, {"8": "done"})
        out(res)
        return 0 if res["pass"] else 1
    elif a.cmd == "open-item":
        rdir = run_dir(root, a.run)
        if a.action == "add":
            if not (a.unit and a.statement):
                raise LpError("open-item add needs --unit and --statement")
            out(runslib.open_item_add(rdir, a.unit, a.statement, a.attempts, a.reason, a.summary))
        else:
            out(load_json(rdir / "open-items.json", []))
    elif a.cmd == "next":
        rdir = run_dir(root, a.run)
        if a.action == "add":
            nextlib.add_item(rdir, a.what, a.where, a.how)
        if not (rdir / "run.json").is_file():
            out(nextlib.agent_items(rdir))
        else:
            out("\n".join(nextlib.render(nextlib.compute(load_json(rdir / "run.json"), rdir))))
    elif a.cmd == "decision":
        if a.action == "list":
            folder = root / nextlib.DECISIONS_REL
            out(sorted(rel(root, f) for f in folder.glob("*.md")) if folder.is_dir() else [])
        else:
            if not a.unit or (a.outcome and not a.answer):
                raise LpError("decision add needs --unit, and --outcome with --answer keep|change (or --text alone "
                              "for a question of the run's own)")
            rdir = None
            try:
                rdir = run_dir(root, a.run)
            except LpError:
                if a.run:
                    raise
            out(nextlib.decision_add(root, rdir, a.unit, a.outcome, a.answer, a.text, a.title))
    elif a.cmd == "assemble":
        rdir = run_dir(root, a.run)
        run = runslib.assemble(root, cfg, rdir)
        out({"run": run["run_id"], "metrics": run["metrics"], "problems": run["problems"]})
    elif a.cmd == "review":
        rdir = run_dir(root, a.run)
        text = reviewlib.render(rdir)
        (rdir / "review.md").write_text(text, encoding="utf-8")
        steps = nextlib.render(nextlib.compute(load_json(rdir / "run.json"), rdir))
        out(f"wrote {rel(root, rdir / 'review.md')}\n\n" + "\n".join(steps).rstrip())
    elif a.cmd == "validate":
        rdir = run_dir(root, a.run)
        problems = runslib.validate(rdir)
        out("\n".join(problems) if problems else "run ok")
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except LpError as exc:
        print(f"lp: {exc}", file=sys.stderr)
        sys.exit(1)
