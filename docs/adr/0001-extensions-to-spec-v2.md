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

## Open
- Token caps per unit (spec §11) can't be measured from inside a session; the eval harness
  measures cost per run and per unit. Inside the skill the caps are proof attempts and loop rounds.
