---
name: verify
description: Formally verify critical pure business logic of a host codebase (e.g. TypeScript) within a repo scope. Selects the business-critical functions in the scope, lets two blind agents describe their current and intended behaviour, filters conflicts with property tests and mutation testing, freezes the agreed statements in Lean 4, ports the logic to a pure Rust core and proves it via Charon + Aeneas, and gives the owner one plain-language review document. Use when the user asks to formally verify, prove or lock down business logic with Lean, or runs /lean-proof:verify.
argument-hint: "[scope path ...] [--unit name ...] [--source path|connector:location ...] [--no-connectors] [--max-units N] [--through-step N] [--careful] [--answer \"<unit>:<id> keep|change: …\"] [--no-interrupt]"
---

# lean-proof: verify

You are the **main agent (orchestrator)**. You see everything; the role agents see only the
package you build for them. Your job is to run the pipeline below for each unit, keep every
artifact in the run directory, and finish with a review document the owner can read in
minutes. The authoritative spec is `docs/spec.md` of the lean-proof repo; this file is the
operational playbook for it.

Arguments: `$ARGUMENTS`
- **scope**: one or more paths or globs inside the repository (directories or files, e.g.
  `packages/core/src` or `lib/**/*.ts`); default: the whole repository. You select the units
  inside it yourself (step S). An argument that is not a path in the repository but names a
  function is a unit name, as if given with `--unit`.
- `--unit <name>` (repeatable): verify exactly these entry functions; skips step S.
- `--source <path>` or `--source <connector>:<location>` (repeatable): a source of truth the owner
  names (a folder in or outside the repository, or a place in a connected notes vault, wiki or
  drive). The repository is scanned and connectors are searched in any case
  (`references/sources.md`); named sources are always used.
- `--no-connectors`: don't search connectors; only the repository and named sources.
- `--max-units N`: at most N entry functions from step S (default 5); the others are listed in
  the review as next candidates.
- `--through-step N`: stop after step N (e.g. 9 = everything before the Rust port). Record
  the remaining steps as `not_run` in the review.
- `--careful`: review mode careful. By default (focused) the owner is asked only where a source
  and the code disagree (bug!, sourced rules this function can't check, conflicting sources,
  proof problems); behaviour no source mentions is kept as the code does it and only listed.
  Careful makes each of those a question too. The mode changes only who has to look: cards,
  outcomes, statements and proofs are the same (ADR-0001 rule 21). `lp init --careful` records it.
- `--answer "<unit>:<id> keep; <unit>:<id> change: <what it should do>"`: the owner's answers to
  the questions of an earlier review (also when they answer in chat). Before anything else,
  record each with `lp decision add --run <run> --unit <unit> --outcome <id> --answer keep|change
  [--text "<their words>"]`, where `<run>` is the run whose review they answered (its title names
  it; ids are per run). Each becomes a dated decision of the owner in `verification/decisions/`.
  Then run those units again (a new run): Agent 2 reads the decisions as a source the owner
  gave, so `keep` turns the question into agreement and `change` into a bug! with its fix.
- `--no-interrupt`: the owner is not available. Never stop to ask. Everything that needs the
  owner goes into the review document. This also counts as "the owner said to work without
  interruption" (spec §8).

## Non-negotiable rules
1. **Blindness.** Agent 1 (`lean-proof:current-behaviour`) never sees intent sources (docs,
   decisions, rules files, legal texts, site, README). Agent 2 (`lean-proof:intended-behaviour`)
   never sees the function body, comments inside it, or its tests. The back-translator sees
   only the frozen statement plus the definitions it uses. Give each of them **only** the path
   of its package directory. Never paste code, cards or intent text into their prompts. The
   plugin's guard hook blocks reads outside the package; do not try to work around it.
2. **Spec layer** (`verification/lean/Spec/`): write or change it only during the initial
   run of a unit or when the owner explicitly asked. Unlock it with `lp spec unlock` at the
   start of such a run and `lp spec lock` at the end. Any other change: ask the owner first
   (with `--no-interrupt`: record it as an open question instead). Two things change no
   statement and are allowed in every run: `lp spec move` (puts a unit into its section, a
   rename checked against the lock) and `lp spec stamp` (the plain-language doc comment).
3. **Generated layer** is Aeneas output only. Never edit it by hand; regenerate.
4. **Bridge** is yours: rewire it freely after refactors, never touch the spec to make a proof go through.
5. **No `sorry`** (and no `admit`, no new `axiom`, no `native_decide`) in checked proofs:
   every proof rests only on Lean's three standard axioms, and `lp spec axioms` has Lean check
   that. Unproven statements go to open items.
6. **bug! needs a concrete counterexample** from a property test. Opinions are not bugs.
7. **Rust is never fixed to match buggy host code.** Intended differences are exactly the
   bug! counterexample regions.
8. **Caps** (from the config): `proof_attempts` per statement, `loop_rounds` for steps 5–9 per
   unit. When a cap is hit, stop that unit, record the state, and put it in the review.
9. A pure check is never presented as a system-wide guarantee: every statement lists what it
   assumes and what it does not cover.

## Tools
- `lp` = `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/lp.py` (stdlib only). Write the full command in
  every Bash call (each call is a fresh shell: aliases and variables don't persist). Run
  `lp --help` and `lp <command> --help`. It creates runs, builds packages, validates every JSON you write,
  classifies outcomes with the fixed table of spec §6, computes hashes, metrics and renders
  the review. Prefer it over hand-editing JSON; it fails loudly on schema errors — fix and rerun.
- Role agents (spawn with the Agent tool, `subagent_type` as named):
  `lean-proof:context-scout` (Haiku), `lean-proof:current-behaviour` (Sonnet),
  `lean-proof:intended-behaviour` (Sonnet), `lean-proof:back-translator` (Sonnet),
  `lean-proof:prover` (Opus). Agents 1 and 2 of a unit run **in parallel**.
- References (read the one for the step you are on, not all at once):
  `references/run-layout.md` (directory layout and every file format — read first),
  `references/sources.md`, `references/scope.md`, `references/step0-extract.md`, `references/property-tests.md`, `references/mutation.md`,
  `references/lean-spec.md`, `references/toolchain.md`, `references/aeneas-proving.md`,
  `references/port.md`, `references/review.md`.

## Setup (once per run)
1. `lp doctor` — checks node/npm, the host test runner, python, and (for steps ≥ 7) elan/lake,
   charon, aeneas, cargo. Missing Lean/Aeneas/Charon: run the installer described in
   `references/toolchain.md`. If a tool for a later step can't be installed, run up to the last
   possible step and say so in the review.
2. Config: `verification/lean-proof.toml` (create it with `lp config init` if missing: intent
   sources (docs, decision vault, rules files, legal texts, site snapshots: look for them),
   caps, host language, test command; units come from step S or `--unit`).
3. `lp init --scope <path …> [--through-step N] [--careful]` (or `lp init --units <u1,u2,…>` with `--unit`)
   → prints the run id and creates `.lean-proof/runs/<run>/` with `config.json` and `log.md`.
   Keep `log.md` current: one line per step per unit (what you did, result). `lp` marks
   steps 1–6 and 8 as done when their command succeeds; mark the others yourself with
   `lp unit set <unit> --step N=done|skipped|failed|cap_hit`.
4. **Sources of truth** (`references/sources.md`): the owner's `--source`s and config entries,
   `lp sources scan` of the repository, and a search of the session's notes/wiki/docs connectors
   (default on). Record each with `lp sources add` / `skip` / `connector`; Agent 2's package is
   built from this record and the review lists it.
5. Initial run or explicit task → `lp spec unlock --run <run>`.
6. **Layout** (every run that finds `verification/lean/Spec/`): `lp spec layout` lists each
   unit's place. Run every command in its `todo` (`lp spec move --run <run> --unit <unit>
   --section <Section>`), choosing `<Section>` where it says so: the domain area the unit
   belongs to (`references/lean-spec.md`), the same for units of one area. Repositories from
   before sections are migrated this way without asking; `lake build` must pass afterwards,
   and so must the repository's own steps that read `verification/` (each step of its proof
   workflow, scripts that list or index proofs): update the paths they use in the same change.
   A statement whose doc comment has no `TL;DR:` line yet gets one: step 9 for that statement
   (back-translator, compare, `lp spec stamp … --tldr`).

## Step S: from the scope to units (`references/scope.md`)
Skip it when units were given. `lp scope --run <run>` lists every function in the scope's
source files (size, async/IO, where it is used, which intent files talk about its topic) and
writes `<run>/scope.json`. Read the intent sources' headings and the candidates' signatures,
then choose the **entry functions** that hold business rules whose mistakes cost money, time,
legal trouble or trust (prices, fees, discounts, availability, eligibility, deadlines, limits,
state changes), that the intent sources say something about, and whose logic is pure or can be
split into loader + pure core in step 0. Not: routes and handlers that only wire things
together, data access, formatting, generic utilities. Callees of an entry function belong to
its unit; a callee becomes a helper unit only if it holds a rule of its own that others use.
At most `--max-units` entry functions, ranked by criticality, evidence in the sources and how
small the pure core is. Give each selected unit its **section**: the domain area it belongs to,
one PascalCase word (`Booking`, `Pricing`, `Billing`), shared by units of the same area and kept
when `verification/lean-proof.toml` already names one. Write `<run>/selection.json` with
**every** candidate (selected or skipped, one-line reason each), then `lp units apply --run <run>`
creates the units (`unit.json` → `lean` names their folders and namespaces). With `--unit`,
set the section of a unit the config doesn't place yet: `lp unit set <unit> --section <Section>`.
The review shows the selection, so the owner can correct it for the next run.

## Pipeline per unit
A unit is an entry function (needs a **full functional spec**) or a helper (single
properties/lemmas). Do steps 0–2 for all units first, then run Agents 1+2 for all units in
parallel, then continue unit by unit.

**0. Extract the pure host core** (`references/step0-extract.md`). If the function does
async/IO/DB/clock work, split it into a loader and a pure function, behaviour unchanged.
Existing tests must stay green. Then run the seeded comparison old vs extracted (loader
mocked, ≥ 500 generated inputs incl. boundaries); outputs must be identical. Record it with
`lp unit set <unit> --pure-core <file>:<name> --step0 '<json>'`. A pure function needs no split
(record `extracted: false`).

**1. Shared signature.** Write `units/<unit>/signature.md`: the pure core's inputs and output
in integer units (minutes, cents), how interval inputs are represented (half-open),
`now`/time-zone anchors as explicit inputs, valid input ranges, and the **Rust signature** the
port will have (crate, module, function, types). Both agents and all statements use it, so it
describes the interface only, never what the code decides: no thresholds, rounding, ordering,
limits, or output bounds that follow from the rules. Those are what the agents have to find.

**2. Context scout + packages.** Spawn `lean-proof:context-scout` with the unit, pure-core
location and run dir; it returns code-side context (callees to depth 2, influencing files,
tests, call sites). Then build packages:
- `lp package --run <run> --unit <unit> --role current --scout units/<unit>/scout.json`
- `lp package --run <run> --unit <unit> --role intended --scout units/<unit>/scout.json`
`lp package` copies intent sources from the config into the intended package and writes
stripped views (signatures + docstrings, no bodies, no initializers) for TypeScript; for
other hosts write the stripped views yourself into `packages/intended/code/`. Check the
package listing it prints: nothing from the body or tests in `intended/`, nothing from intent
sources in `current/`.

**3. Agents 1 and 2** (parallel, blind). Prompt each with only: the unit name and the absolute
package path. Save their JSON answers verbatim to `units/<unit>/cards.current.json` and
`units/<unit>/cards.intended.json`, then `lp cards check --run <run> --unit <unit>`.

**4. Matching** (you). Compare every intended card with every current card on precondition
and guarantee. Write `units/<unit>/matching.json` (format in `run-layout.md`):
- `match` = same precondition and same guarantee; `current_stronger` / `intended_stronger` =
  one implies the other. A conflict (they disagree on some input) is **no** relation.
- Compare against everything the other side says, not one card at a time: when the extra part
  of a stronger card is stated by another card of the other side (or follows from its full
  spec), it is a `match`; name the covering cards in the note. A gap is only what one side says
  and the other side says nowhere.
- **Full specs, aspect by aspect.** When the two full specs differ, list every aspect where
  they differ in `full_spec_diffs` (`aspect`, `current`, `intended`, `source`). An aspect counts
  as intended only if a cited source states it (`source` = path, date, quote). Aspects Agent 2
  listed under `assumed`, or that rest only on a low-confidence card, have `source: null`:
  there the **current behaviour stays**, and `lp classify` asks the owner about the aspect as an
  open question (in every review mode). When the aspect comes from an item of Agent 2's
  `assumed` list, copy that item into `assumed`, so it is asked once. Agent 1 gives each rule its
  own card. Never supersede a current card for an aspect without a source.
- For each intended card without a relation: check (a) does it contradict a recorded decision
  or rule? Compare dates: a newer decision overrides an older doc, docstring, FAQ or site
  text. If it contradicts, cite the decision with its date (`contradicts`). Also decide
  `testable`: is the guarantee this function's job, stated over the shared signature? It is
  not (`testable: false`, the reason names the caller; record it with `lp unit set <unit>
  --assumption '…'`) when it needs data the pure core doesn't get, and when a caller already
  enforces the rule in the code (it filters, rejects or returns early around this call), even
  if this function receives the data and ignores it: the rule holds in the system, and this
  function leaves it to the caller. Read the call sites in `scout.json` before you mark a card
  testable. The same goes for the full spec: an aspect a caller enforces is no `full_spec_diffs`
  entry of this function.
- `superseded`: a current card that encodes behaviour an intended card with a source flags as
  wrong. When only part of the card is flagged (another rule in the same card, or the same rule
  on inputs outside the flagged region, e.g. a rounding card whose range includes the buggy
  boundary), write the part that still holds in `keeps`, with its condition: `lp classify`
  makes it an `only_current` outcome, so it is not lost. An Agent 1 card about code outside the pure core (lookups, pre-filtering, formatting)
  is not proven: record its fact with `lp unit set <unit> --assumption '…'` and list the card
  here with `"by": "assumptions"`.
- `source_conflicts`: disagreements between sources that Agent 2 did **not** already report
  (Agent 2's own list is merged automatically), with the newer source named.

**5. Property tests** (`references/property-tests.md`). One property per surviving card
(matched pairs, gaps, current-only, intended-only that are testable and not unwanted), as
fast-check tests against the **pure host core**, with seeded generators that put boundary
values first (thresholds ± 1, exact interval edges, day edges, empty inputs, max sizes, DST
days if times are involved). Run them. Write `units/<unit>/props.json`. Every failing
intended-only card needs a shrunk counterexample **and** a `host_replay` that reproduces it
through the original host entry function. The intended full spec is tested as the **frozen
full spec**: the current behaviour with only the sourced `full_spec_diffs` applied (aspects
without a source stay as the host does them). Then `lp classify --run <run> --unit <unit>`.

**6. Mutation filter** (`references/mutation.md`). Entry functions only: mutate the pure core's
line range, run the unit's property tests against every mutant, score per function
(equivalent mutants excluded, each with a one-line reason). `lp mutation record …`.
Below 0.80 → sharpen the full functional spec (more precise card, better generators) → step 5
again (counts as a loop round). Narrow properties are exempt.

**7. Freeze the spec layer** (`references/lean-spec.md`). Write executable definitions
(`Spec/<Section>/<Unit>/Defs.lean`, Lean-native types, `#eval`-able, no import of generated
code) and statements (`Spec/<Section>/<Unit>/Statements.lean`, each a `def … : Prop` about the
generated function named after the Rust signature of step 1), in the namespace
`Spec.<Section>.<Unit>` (folders and namespaces as `unit.json` → `lean` gives them). Definitions
two units of a section share go to `Spec/<Section>/Common.lean`; reuse another unit's frozen
definitions by importing them, never by copying or moving them. One statement per frozen card; the entry function
gets one full functional statement: the frozen full spec of step 5 (current behaviour plus the
bug! fixes, nothing else) for every input that satisfies `validInput` (Defs.lean: exactly the
valid ranges of `signature.md`). Record the statements in `units/<unit>/statements.json`. Run the
step-8 check first and `lp spec freeze --run <run>` once it passes, so a fix in the
definitions needs no re-freeze.

**8. Consistency check across languages.** Dump the step-5 inputs with host outputs to JSON,
evaluate the executable definitions on the same inputs (`lp evalcheck`, see `lean-spec.md`)
and compare. Inputs inside a bug! region are compared with the intended value, all others
with the host core. Any other difference → fix the definitions → step 7 again. The same check
evaluates `validInput` on every input: these are inputs the host can pass, so each must satisfy
it, or the proof would say nothing about them → widen `validInput` (or fix a generator that
leaves `signature.md`) → step 7 again.

**9. Back-translation.** `lp package --run <run> --unit <unit> --role backtranslate --all` builds one
package per statement listed in `statements.json` (or `--statement <name>` for one). For each,
spawn `lean-proof:back-translator` with that package path (all in parallel), save its answer to
`units/<unit>/backtranslation/<name>.json`. Compare it with the card(s) the statement came
from: same precondition, guarantee and edge-case results? Mismatch → rewrite (step 7).
Match → `lp spec stamp --statement <name> --text-file <file> --tldr "<its tldr>"` writes the
plain-language text, its one-sentence TL;DR below it and the hash as the doc comment. Record
verdicts in `units/<unit>/statements.json` with the text and the TL;DR
(`back_translation: {verdict, text, tldr, examples}`). The TL;DR is the back-translator's own
sentence: one sentence in everyday words, no brackets, symbols or code names; `lp` rejects one
that breaks this, so ask the back-translator again rather than rewording it yourself.

**10. Port to Rust** (`references/port.md`). Pure core crate in the Aeneas subset, implementing
the **intended** behaviour (bug! fixed). `overflow-checks = true`. Formatting/labels stay in
the host. The binding rejects every input outside `validInput` with an error (NaN, fractions,
out-of-range values): the proofs cover nothing else.

**11. Prove** (`references/toolchain.md`, `references/aeneas-proving.md`). Charon + Aeneas
regenerate `Generated/`; spawn `lean-proof:prover` per statement (up to `proof_attempts`, pass
the previous failure on retries). `lake build` must pass with no `sorry`. Record each proven
statement in `statements.json` with its theorem (`proof.theorem`, full Lean name), then run
`lp spec axioms --run <run>`: Lean confirms that each theorem proves exactly its statement and
rests only on `propext`, `Classical.choice` and `Quot.sound` (no `sorry`, no axiom Aeneas
emitted for an unmodelled std item, no `native_decide`). A statement that fails it is not
proven: fix the proof or make it an open item. Run it again after any change to the Lean files
(`lp validate` rejects a stale check). Unproven after the cap → `lp open-item add …` (outside
the required build) and tell the owner in the review. Then `lp spec index` writes
`verification/PROOFS.md`: every statement by section, its TL;DR and whether Lean proved it
(commit it with the proofs; CI checks it is current). If the repository already keeps its own
list of what is proven (made by an earlier run or by hand), keep it working and let the owner
pick one: `lp next add --what "Keep one list of what is proven: verification/PROOFS.md or <theirs>"`.

**12. Scoped comparison.** Old host core vs Rust (through the binding) on seeded inputs. Every
difference must fall in an intended-difference region; anything else is an unexplained
difference for the owner. Never change Rust to match a host bug. Then call the facade with
inputs just outside the proven ranges (`references/port.md`): every call must throw.

**13. Switch-over** — only if the entry function's full functional spec is proven (not in
open items). Host body → call into the core via the facade module; the existing host tests run
unchanged and must pass; then delete the old body. Record with `lp unit set … --switch-over`.

**14. Review + PR text.** In this order:
1. Write `<run dir>/summary.md` (see `references/review.md`: the findings in plain words, what
   the owner must confirm or decide, what changed in the host repo, what was not run and why).
   In focused mode "what the owner must decide" is only what `lp` marks for review (and
   decisions outside the outcomes, such as deployment); mention the kept-as-is behaviours by
   count, not one by one.
2. If the port exists, `lp ci install --crate <crate>` adds the proof workflow to the host repo
   (spec §9: the owner makes it a required check). A workflow the repository changed is kept;
   add each check it lists under `missing_lp_checks` as a step of that workflow.
3. Steps only you know about: `lp next add --run <run> --what "…" --where "…" --how "…"` (the
   check to make required, a toolchain to install; the pull request to review and merge once
   it exists, then render again). A question of your own that no outcome carries (e.g. which
   value a caller passes) goes in the same way, with `--how "answer in one line"`; record the
   owner's answer with `lp decision add --unit <unit> --text "<their words>"`, so it lands in
   `verification/decisions/` like every other answer, not in a folder of its own.
4. `lp assemble --run <run>` (builds `run.json`, computes metrics), `lp review --run <run>`
   (renders `review.md`, starting with "Your next steps", and prints those steps) and
   `lp validate --run <run>`; then `lp spec lock`.

Your final chat message: one line with the path of `review.md` (and of `verification/PROOFS.md`),
one line of counts (statements proven, bugs, questions, open items), then the "Your next steps"
block exactly as `lp review` printed it — nothing else.

## Outcome table (spec §6, applied by `lp classify`)
| Case | Outcome | Next |
|---|---|---|
| match | `both` | freeze → prove |
| only Agent 1 | `only_current` | prove; owner review "current behaviour, not confirmed as intended" |
| stronger/weaker | `gap` | prove the weaker; owner reviews the gap |
| only Agent 2, contradicts a decision | `unwanted` | drop; list with the source date |
| only Agent 2 with a source, counterexample | `bug` | ticket + frozen statement, proven after the fix |
| only Agent 2 without a source (confidence low), counterexample | `unknown` | no proof; owner decides (the counterexample shows the difference) |
| only Agent 2, no counterexample | `candidate` | continue → freeze → prove |
| only Agent 2, not testable/decidable | `unknown` | no proof; owner review |
| an item in a holding intended card's `assumed` list | `only_current` | proven with its card; owner confirms it (ADR-0001 rule 19) |

## When things go wrong
- A step fails for tooling reasons: fix the setup, rerun the step, note it in `log.md`.
- An agent answer is not valid JSON or misses fields: `lp cards check` repairs what is purely
  mechanical (it numbers cards without ids). For anything else, spawn the same agent type once
  more with the same package path, its previous answer and the `lp` error (its own answer carries
  nothing from the other side, so blindness holds); then record what you have.
- You are unsure whether something is a bug: it is a bug only with a concrete counterexample;
  otherwise it is `unknown` or `candidate`. Never invent intent the sources don't state.
