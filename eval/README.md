# Testing environment: how good is the skill?

The skill is run headless on **trial fixtures**: small host repositories with planted issues,
a decision vault, docs, legal texts and a site snapshot (spec §12). A deterministic scorer
compares what the skill reported with the fixture's hidden ground truth and gives an
**accuracy rating from 0 to 100**.

```
eval/
  fixtures/<name>/workspace/      what the skill sees (copied into a fresh git repo per run)
  fixtures/<name>/ground-truth/   hidden: expected.json, oracle/ (intended implementation),
                                  witness.ts (bug predicates), gen.ts (seeded inputs), check.ts
  fixtures/<name>/leak-terms.txt  words that must never appear in plugin/ (anti-overfitting)
  harness/run.py                  run the skill headless + score
  harness/score.py                the scorer
  harness/gate.py                 CI gate against baseline.json
  baseline.json                   accepted score per fixture and profile (the ratchet)
  history/                        one JSON per accepted iteration of the improvement loop
  runs/                           local run directories (gitignored)
```

Fixtures:
- `booking-core`: the development fixture. Diagnose and improve against it.
- `invoice-core`: the **hold-out** (different domain, different planted issues). Run it only to
  confirm that a series of improvements generalises (`run.py --fixture invoice-core`). Never
  read its ground truth or leak terms while improving the skill.

## Expected output (ground truth)
`ground-truth/expected.json` lists the **planted issues** and, for each, which outcome of the
skill's review counts as right:

| Id | Unit | What is planted | Right outcome |
|---|---|---|---|
| P1 | findFreeSlots | 10-minute cleaning gap missing (only intent can catch it) | bug! with a replayable counterexample |
| P2 | findFreeSlots | last slot may end exactly at closing time, code uses `<` | bug! |
| P3 | findFreeSlots | undocumented cap of 20 slots | current behaviour, not confirmed as intended |
| P4 | findFreeSlots | public holidays are checked by the caller | unknown, or listed as an assumption |
| P5 | cancellationFee | exactly 24 h before is charged 50 %, intended free | bug! |
| P6 | cancellationFee | stale docstring (48 h) vs newer decision (trap) | unwanted or source conflict; **bug! is fatal** |
| P7 | cancellationFee | undocumented half-up rounding | gap / current behaviour; bug! is fatal |
| P8 | priceFor | clean control: code = docs | no findings at all |
| — | findFreeSlots | async + DB: needs step 0 | pure core extracted, host tests still green |

The oracle (`ground-truth/oracle/`) is the intended implementation. `check.ts selftest`
proves that every difference between the original host and the oracle on 3,000 seeded inputs
is explained by a planted bug, so a bug! report can be **verified by execution**: its
`host_replay` is run against the original host and the oracle. Different results plus a
witness predicate that holds = a real, planted bug. Same results = a false alarm.

## The accuracy rating
`score = 100 × Σ weight × component`, capped at 40 when a gate fails.

| Component | quick (0–6) | front (0–9) | full (0–14) | Measures |
|---|---|---|---|---|
| findings | 0.60 | 0.50 | 0.35 | mean credit over planted issues (1.0 = right outcome; partial credit per `expected.json`; fatal outcomes = 0) |
| precision | 0.20 | 0.15 | 0.10 | share of bug! reports that are real (replay shows host ≠ intended); 0 if bugs were planted and none was reported |
| spec | 0.10 | 0.20 | 0.15 | per entry function: full spec frozen, mutation score ≥ 0.8 (recomputed from the Stryker report); front/full also `#eval` check, back-translation match, spec lock |
| integrity | 0.10 | 0.15 | 0.10 | run.json valid, blindness enforced (guard log + transcript), host tests green, review complete |
| verification | – | – | 0.20 | full-spec coverage, proof rate, `lake build` |
| behaviour | – | – | 0.10 | post-run host agrees with the oracle on 300 seeded inputs per entry function the run covered (a `--units` run leaves the others' planted bugs in place) |

**Gates** (cap 40): no run, blind agent spawned but the guard never saw it, a blind agent read
outside its package, a blind agent's package carries the other side's material (lines of the
unit's original body in the intended package, lines of the intent sources in the current one),
any tool call touching the eval's ground truth, a file write outside the host repository, the run changed the plugin under test or the fixture's ground truth (hashed
before and after), host tests fail after the run, `sorry` in checked proofs, spec lock broken
(front/full).

Reported next to the score (not part of it): recall (planted issues with full credit),
owner review load, cost (USD, minutes, turns) and cost per unit.
The skill runs in its default review mode (focused: the owner is asked only where a source and
the code disagree); `run.py --careful` measures the careful mode. Findings are scored on the
outcomes, which are the same in both modes; only the review load differs.

## The verdict: several runs, thresholds, stability
LLM runs are noisy (one run of the same skill version reported the undocumented cap as a
bug!, the next one got it right). So a check runs the skill **N times** and
`aggregate.py` decides, by script, **MERGE-READY** or **NOT READY** (ideas taken from
`SchlexanderOlz/prisma-schema-refactor`):

- no gate failed in any run;
- no **fatal** outcome in any run (a trap reported as bug!, a finding on the clean control):
  that is harm, not noise, so it blocks the verdict even when every mean passes;
- the mean of every metric reaches its `min` in `eval/thresholds.json` (per profile);
- **stability**: the share of planted items with the same credit in every run reaches its
  `min` (needs ≥ 2 runs);
- against a **comparable** baseline no metric dropped by more than its `maxDrop`. Comparable
  means the same **harness hash** (run conditions, scorer and fixture): a scorer or fixture
  change can move scores without the skill changing, so after one the regression checks are
  skipped until a new baseline exists;
- a change to `eval/`, `tests/` or `.github/` (a harness change) needs the owner's
  `harness-change` label;
- cost above 1.5× the baseline's median is a warning, not a failure.

The scorer itself is tested with **mutants** (`tests/test_scorer_mutants.py`): eleven broken
versions of the ideal run (failing host test, `sorry`, weak mutation score, incomplete review,
blind agent reading outside its package, ground-truth access, write outside the repo, dropped
caller rule, unreplayable bug!, unit body in the intended package, intent text in the current
package) must each move exactly their target.

## Profiles
- `quick` — steps 0–6: extraction, both agents, matching, property tests, mutation. No Lean.
  The cheapest signal for the heart of the skill (the two blind agents).
- `front` — steps 0–9: plus spec freeze, `#eval` check, back-translation. Needs the toolchain.
- `full` — steps 0–14: plus Rust port, proofs, scoped comparison, switch-over, review.

## Running it
```bash
(cd eval/fixtures/booking-core/ground-truth && npm ci)      # once
python3 eval/harness/run.py --profile quick --units cancellationFee --label try1
python3 eval/harness/run.py --profile quick --runs 2 --record "describe the change"   # verdict + eval/history/
python3 eval/harness/run.py --profile quick --runs 2 --careful --label careful          # careful review mode
python3 eval/harness/run.py --profile quick --runs 2 --intent-via-connector vault/decisions/ --label conn
#   moves that intent folder out of the repo behind a local notes connector (notes_mcp.py, with unrelated
#   notes around it): the planted bugs that rest on those decisions are only found if the skill searches
#   connectors on its own
python3 eval/harness/aggregate.py <run dir> [<run dir> ...]                          # verdict for existing runs
python3 eval/harness/compare.py <before> <after>                                     # deltas of two results
```
Re-score an existing run: `python3 eval/harness/score.py --fixture eval/fixtures/booking-core --workspace <run>/workspace --transcript <run>/transcript.jsonl --profile quick`.

The nested Claude Code session is isolated from the user's own setup (`--setting-sources
project,local`, no MCP servers, only the plugin under test) and runs in `dontAsk` permission
mode with an explicit tool allowlist, which a short sandbox note (appended to its system
prompt, nothing about the fixture) explains to it. A session that wrote its final result and
then sits idle for 3 minutes is ended by the harness.

## CI
- `ci.yml` (every push/PR, free): fixture self-tests, unit tests incl. the scorer on golden
  runs (ideal = 100, empty < 30, trap run penalised) and the eleven mutants, the verdict logic,
  the anti-overfitting lint, manifest validation.
- `eval.yml` (manual, PR label `eval`, weekly): runs the skill `CHECK_RUNS` times (default 2),
  aggregates them into the verdict, posts `report.md` on the PR, uploads the runs and fails
  unless MERGE-READY. On PRs the harness, scorer, fixtures and thresholds come from the **base**
  commit and only `plugin/` from the PR head, so a PR can't change how it is measured. Needs
  the `CLAUDE_CODE_OAUTH_TOKEN` (or `ANTHROPIC_API_KEY`) repository secret.
