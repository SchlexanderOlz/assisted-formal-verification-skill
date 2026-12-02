# assisted-formal-verification-skill

A Claude Code plugin, **lean-proof**, that formally verifies critical pure business logic of an
existing codebase, plus the environment that measures how good it is.

The skill takes a function of the host codebase (e.g. TypeScript), lets **two blind agents**
describe its current and its intended behaviour, filters their property cards with property
tests and mutation testing, freezes the agreed statements in Lean 4, ports the logic to a pure
Rust core, proves it via Charon + Aeneas and gives the owner one plain-language review document
that starts with their next steps. The repository keeps `verification/PROOFS.md`: every proven
statement in one sentence, grouped by domain area (`Spec/<Section>/<Unit>/`).
How it works, on one page with a flow chart: [`docs/how-it-works.md`](docs/how-it-works.md).
Spec: [`docs/spec.md`](docs/spec.md).

## Install

```
/plugin marketplace add SchlexanderOlz/assisted-formal-verification-skill
/plugin install lean-proof@assisted-formal-verification
```
Then, in the host repository: `/lean-proof:verify [scope …]`, e.g. `/lean-proof:verify src/payments`
(the skill selects the business-critical functions in the scope; `--unit <name>` pins them). It finds the
sources of truth in the repository and, by default, in connected notes/wiki/docs tools; `--source <path|connector:location>`
names more, `--no-connectors` turns the connector search off. Answers to a review's questions go back with
`--answer "<unit>:<id> keep|change: …"` (or in chat) and are kept in `verification/decisions/`. Steps 7–11 need the Lean
toolchain: `bash plugin/toolchain/install.sh` from this repo, then `source plugin/toolchain/env.sh`
(the skill vendors both into the host repo with `lp ci install`).

## Layout

| Path | What |
|---|---|
| `plugin/skills/verify/` | the orchestrator skill and its step references |
| `plugin/agents/` | context scout, Agent 1 (current), Agent 2 (intended), back-translator, prover |
| `plugin/hooks/guard.py` | enforces blindness and the spec/generated layer rules |
| `plugin/scripts/lp.py` | deterministic helpers: packages, outcome table, hashes, metrics, review |
| `eval/` | trial fixtures with hidden ground truth, harness, scorer, baseline ([how scoring works](eval/README.md)) |
| `tests/` | unit tests for `lp`, the guard and the scorer |
| `plugin/toolchain/` | pinned Lean / Aeneas / Charon installer (vendored into host repos by `lp ci install`) |

## Development

```bash
(cd eval/fixtures/booking-core/workspace && npm ci) && (cd eval/fixtures/booking-core/ground-truth && npm ci)
uv run --with pytest python -m pytest tests -q        # deterministic checks
python3 eval/harness/run.py --profile quick           # run the skill on the fixture and score it
```
Improvement loop: [`eval/IMPROVING.md`](eval/IMPROVING.md).
