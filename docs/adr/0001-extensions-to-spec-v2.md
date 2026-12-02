# ADR 0001: Rules the implementation adds to spec v2

Status: accepted (2026-12-02). Context: `docs/spec.md` leaves some mechanics open. These are the
choices the plugin makes; each is general (not tied to a fixture) and can be revisited.

## Enforcement
1. **Blindness is enforced by a PreToolUse hook**, not only requested in prompts. Blind agents
   may read only their own package (`.lean-proof/runs/<run>/units/<unit>/packages/<role>/`),
   symlinks and `..` resolved. The scout may not read intent sources nor content-search a
   directory that contains them. Plugin agents run with `omitClaudeMd: true` and read-only
   tools. Every subagent call is logged to `.lean-proof/guard.log`.
2. **Layer rules by the same hook**: edits under `Generated/` are denied; edits under `Spec/`
   need `.lean-proof/spec-unlocked` (created for the initial run or an explicit owner task),
   otherwise the owner is asked. `LP_DENY_PATHS` lets an operator fence off further paths.

## Pipeline mechanics
3. **Agent 2 returns more than cards**: `source_conflicts` (sources that disagree, newest
   wins), `caller_responsibilities` (rules a caller enforces; they become assumptions of the
   unit) and `open_questions`. All three are shown to the owner.
4. **Superseded cards**: a current-behaviour card that encodes the behaviour an intended card's
   counterexample shows to be wrong is marked `superseded` and never frozen.
5. **Classification beyond the table**: a matched pair whose intended card fails its property
   test is a bug! (Agent 1 was wrong about the code); `intended_stronger` with a failing
   intended card is a bug!; a property test that errors makes the card `unknown`. The table
   is applied by `lp classify`, never by hand.
6. **bug! needs a host-level reproduction** (`host_replay`: the original entry function's
   arguments as JSON, repository arguments as `{"$repo": seed}`), confirmed against the
   original code. It makes the ticket actionable and lets the eval verify it by execution.
7. **Bug! property tests are `it.fails`** until the switch-over flips them, so the host suite
   stays green in between. Temporary tests live in the run directory as `*.lp-test.ts`.

## Lean layout
8. **Flat Lake project** `verification/lean/{Spec,Generated,Bridge}` (three libraries).
9. **Statements are `def … : Prop`** in `Spec/<Unit>/Statements.lean`; executable definitions in
   `Spec/<Unit>/Defs.lean` (no generated import, `#eval`-able). Bridge theorems
   `<name>_holds : <name>`. The spec layer contains no proofs at all.
10. **Statements are frozen before the port** against a signature stub (Rust signatures fixed in
    step 1, bodies `panic!()`, run through Charon + Aeneas), so they typecheck at step 7.
11. **Hash** = statement text + all spec-layer definitions it uses, transitively, comments and
    whitespace ignored; `variable` is forbidden in the spec layer so statements are
    self-contained. Doc comments carry `spec-hash: <12 hex>`.

## Review
12. The main agent's plain-language summary lives in `<run>/summary.md` and is rendered on top
    of `review.md`; the rest of the review is generated from the run files.
13. `lp ci install` vendors the pinned toolchain installer and `lp` into the host repo and adds
    the proof workflow (regenerate `Generated/`, `git diff --exit-code`, `lake build`,
    `lp spec check`, `lp spec sorry`).

## Matching (added after eval baseline 1, 2026-12-02)
14. **bug! needs a source.** A failing intended card is a bug! only when a cited source states
    its guarantee (confidence high or medium). A card Agent 2 inferred from names, types or the
    function's purpose (confidence low) that the host doesn't satisfy becomes `unknown` (or a
    `gap` that proves the weaker current card), with the counterexample attached for the
    owner. Why: baseline 1 reported an undocumented result limit as a bug! because Agent 2
    assumed completeness; the port would have silently dropped a deliberate product rule.
15. **Full specs are compared aspect by aspect** (`full_spec_diffs` in `matching.json`). The
    frozen full spec is the current behaviour with the bug! fixes applied and nothing else:
    aspects no source states (completeness, order, limits, rounding, tie-breaking) stay as the
    host does them, and the owner sees them as only-Agent-1 cards. Agent 2 lists the parts of
    its full spec it had to fill in under `assumed`.
16. **One rule per card on both sides**, and cards cover only the pure core: Agent 1 lists what
    the core relies on from surrounding code under `assumptions`. A card is matched against
    everything the other side says, so an extra detail stated by another card is no gap.
17. **One review item per cause:** bug! outcomes with the same counterexample are one item, and
    source conflicts naming the same sources are merged; the owner review load counts items.

## Invocation (added 2026-12-02, owner request)
18. **The skill takes a repo scope** (paths or globs inside the repository, default the whole
    repository) instead of a list of functions. A new **step S** before step 0 inventories the
    scope (`lp scope`), the main agent selects at most `--max-units` entry functions by business
    criticality, evidence in the intent sources and purity, records every candidate with a
    reason (`selection.json`, shown in the review), and `lp units apply` creates the units.
    `--unit <name>` still pins units and skips step S.

## Assumptions and the shared signature (added after the scope1 check, 2026-12-02)
19. **What Agent 2 assumed is never sourced agreement.** Every item in an intended card's
    `assumed` list becomes its own `only_current` outcome when the card holds on the host
    (matched, a gap or a passing intended-only card), so the owner confirms it; the same item
    named by several cards is one outcome. When the card fails, the items are written into the
    bug!'s note: the counterexample has to break a sourced part. `lp classify` applies this.
    Why: in the scope1 check Agent 2 marked the half-up rounding as assumed, and the pair
    still came out as `both`, i.e. as agreed by the sources.
20. **The shared signature describes the interface, not the behaviour.** `signature.md` goes to
    both agents, so it holds names, types, units, how inputs are represented, valid input
    ranges and the Rust signature, and nothing the code decides: no thresholds, rounding,
    ordering, limits or output bounds. Why: the scope1 check's signature listed the code's
    2 h / 24 h thresholds and its rounding under "Conventions", which handed Agent 2 current
    behaviour.

## Review mode (added 2026-12-02, owner request)
21. **Two review modes, one classification.** `focused` (default) asks the owner only where a
    source and the code disagree: bug!, unknowns that rest on a source, conflicting sources,
    open proof items and unexplained port differences. Everything no source mentions
    (`only_current`, gaps, `unwanted`, `assumed` items, Agent 2's unsourced expectations the code
    doesn't meet) is kept as the code does it and listed once under "Kept as the code does it",
    without counting as an item. `--careful` makes each of those a question (the earlier
    behaviour). Cards, outcomes, frozen statements and proofs are identical in both modes;
    `lp classify` only sets `owner_review` by mode. Why: after rule 19 the owner review load on
    the development fixture doubled (9 → 18 items for three functions), mostly details that
    change nothing; the owner wants a switch between sensitive and quiet.
22. **A superseded card keeps what still holds.** A `superseded` entry may carry `keeps`: the
    part of the current card that the superseding intended card does not flag, with its
    condition. `lp classify` turns it into an `only_current` outcome. Why: in a focused-mode
    check the main agent superseded the rounding card because its range included the buggy
    24 h point; it noted the rounding was kept, but no outcome carried it, so the review never
    showed an undocumented rounding rule.

## Sources of truth (added 2026-12-02, owner request)
23. **The run finds its sources of truth and reports them.** Before step S the main agent collects
    the intent sources from three places and records each with `lp sources` (`<run>/sources.json`):
    sources the owner names (`--source <path>` or `--source <connector>:<location>`, or the config),
    a scan of the repository (`lp sources scan`: docs, decisions, ADRs, legal texts, rules, specs,
    site texts; every candidate used or skipped with a reason), and, by default, a search of the
    session's notes/wiki/docs connectors (`--no-connectors` turns it off). Paths outside the
    repository and connector notes are snapshotted into the run with their origin and date
    (`--from-connector` requires an `origin:` front matter per note); the search is topic-bound
    (project name, the scope's business terms) and read-only. Agent 2's package is built from the
    record, the review shows it ("Sources of truth"), and the guard refuses connector tools to the
    blind agents and the scout, which also never reads a recorded source. Why: the owner's decisions
    live in a notes vault outside the repository, and a general skill can't assume where a
    project keeps its intent.

24. **Agent 2 finds rules, it never makes its own.** Every card restates a rule a source states;
    no cards for properties Agent 2 works out itself (bounds, percentages, ranges, monotonicity).
    Such a card adds nothing the rule cards don't already give, and a derived one is easily wrong:
    in 2 of 4 booking-core runs Agent 2 claimed "at least 90 % of the list price", which half-up
    rounding breaks; the main agent dropped it as `unwanted`, which put noise on the clean control.
    The only card without a business source is the `panic-free` card.

## What a proof rests on and what it covers (added 2026-12-02, owner request, from the PDD Kit comparison)
25. **Lean checks what each proof rests on.** `lp spec axioms` asks Lean, for every Bridge
    theorem, which axioms it depends on (the check behind `#print axioms`) and which statement
    it proves. A statement counts as proven only if the theorem named in `proof.theorem` has
    exactly that statement as its type and rests on nothing beyond `propext`,
    `Classical.choice` and `Quot.sound`. The text scan `lp spec sorry` caught 1 of 5 ways around
    a proof in the test project (it missed a `private axiom`, an axiom with an attribute,
    `native_decide`, and a theorem of another type), and it never looks at Aeneas's axioms in
    `Generated/`. A check older than the Lean sources is stale: `lp validate` rejects
    unconfirmed or refuted claims, the review header says what Lean found, and CI runs it.
26. **The proven range covers every host input, and the boundary rejects the rest.** The full
    spec's precondition is the unit's `validInput`. Step 8 evaluates it on every generated host
    input and fails on any outside it, because a narrower precondition leaves real inputs
    unproven. The binding takes numbers as `f64` and rejects NaN, fractions and out-of-range
    values with an error before calling the core. Step 12 calls it with inputs just outside the
    ranges, and `lp unit set --port` refuses the record unless all are rejected. Measured on the
    binding of the full1 run, which had `i64` parameters: a NaN price gave a fee of 0, 4000.7 was
    charged as 4000, and a price of 2e9 (proven only up to 1e9) returned a number, all without
    an error.

## Where proofs live and what the owner does next (added 2026-12-02, owner request after reviewing the first run on a real repository)
27. **Sections.** A unit's Lean files live in a folder of its domain area:
    `Spec/<Section>/<Unit>/{Defs,Statements}.lean` (`Statements/<Group>.lean` above about 12
    statements), `Spec/<Section>/Common.lean` for definitions units of the section share, and
    `Bridge/<Section>/<Unit>.lean`; namespaces follow the folders. The section is one
    PascalCase word chosen in step S and kept in `verification/lean-proof.toml`. With two files
    per unit in one flat folder, the owner saw no grouping by domain and expected it to get
    worse with every unit. A repository from before sections is migrated by the next run with
    `lp spec move`, a rename only: it runs when the spec layer matches its lock, renames the
    namespaces in `Spec/` and `Bridge/`, re-stamps the hashes, updates the lock, and restores
    everything unless the statements afterwards are exactly the old ones under their new names.
    `lp spec freeze` refuses statements outside a section.
28. **One index of what is proven.** `lp spec index` writes `verification/PROOFS.md`: every
    statement by section and unit, its TL;DR, and whether Lean proved it (from Lean's axiom
    check, not from what a run claims). CI fails when it is out of date. The review lives in the
    run directory, which is not committed, so the repository had no lasting answer to "which
    proofs do I have, and which should I look at".
29. **The review ends in steps, questions are asked, answers are kept.** `review.md` opens with
    "Your next steps": one numbered list of what the owner does now (bugs, questions, outdated
    sources, unproven statements, unexplained differences, the full specs' TL;DRs to read, and
    the main agent's own items such as the PR to merge), and the main agent ends its final
    message with the same list. An aspect of the full spec no source decides is an open question
    in every review mode; the proofs keep the code's behaviour until the owner answers. In the
    first real run two such aspects were listed as "kept as the code does it" and the header
    said "Items that need you: 0", so the owner found them only by reading the details. An
    answer (`<unit>:<id> keep` or `change: …`) is stored by `lp decision add` as a dated file in
    `verification/decisions/`, which every later run reads as a source the owner gave, so a
    question is never asked twice.
30. **A TL;DR below every back-translation.** The back-translator adds one sentence in everyday
    words saying what the statement proves: at most 25 words, no brackets, symbols or code
    names; `lp` rejects one that breaks this. It is the blind agent's sentence, so it says what
    the statement says, not what it was meant to say. It stands below the full text in the doc
    comment, in the review and in `PROOFS.md`; the owner found the full back-translations too
    long to check quickly.

## Open
- Token caps per unit (spec §11) can't be measured from inside a session; the eval harness
  measures cost per run and per unit. Inside the skill the caps are proof attempts and loop rounds.
