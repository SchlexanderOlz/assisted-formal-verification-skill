# lean-proof: formal verification for the business logic you already have

[![ci](https://github.com/SchlexanderOlz/assisted-formal-verification-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/SchlexanderOlz/assisted-formal-verification-skill/actions/workflows/ci.yml)

**lean-proof** is a Claude Code plugin. Point it at a part of an existing codebase, e.g. the
pricing or booking rules of a TypeScript backend, and it:

1. picks the business-critical pure functions there;
2. lets **two blind agents** describe each function: one reads only the code (what it *does*),
   the other only the docs, decisions, terms and the live site (what it *should do*);
3. filters their claims with property tests and mutation testing and compares them, so every
   bug comes with a concrete counterexample from the real code;
4. freezes what must always hold as **Lean 4 statements**, each with a plain-language
   back-translation written by an agent that sees only the statement;
5. ports the logic to a **pure Rust core**, translates it to Lean with Charon + Aeneas and
   **proves it**; the host keeps running and calls the core through one binding;
6. gives the owner **one review** that starts with their next steps: bugs to fix, questions no
   source answers, outdated sources, and what the proofs guarantee, one sentence each.

Nothing the agents can't settle from the sources is guessed: it becomes a question for the
owner, and each answer is kept as a dated decision that later runs read.

## What you get

From a real run on the eval fixture (all files in [`docs/example/`](docs/example)):

> **Your next steps**
>
> 1. **Fix 1 bug: the code contradicts what your sources say.** `cancellationFee:O4` … At lead = 1440
>    (exactly 24 h before) it is free. At lead = 1439 it is not free; it is 50 % of the price.
>    Counterexample: `{"priceCents": 1, "appointmentStartMin": 29404200, "cancelledAtMin": 29402760}` → host 1, expected 0.
> 2. **Answer 1 question: choices no source makes for you.** `cancellationFee:O5` rounding of the
>    50 % fee for an odd price in cents …
> 3. **Correct 1 outdated source: two of your sources disagree.** The docstring says 50 % applies
>    within 48 hours. The decision of 2026-03-01 replaces the 48-hour rule with 24 hours …

and a `verification/PROOFS.md` in the repository, one line per statement, grouped by domain area:

| Statement | What it proves | Proof |
|---|---|---|
| `cancellation_fee_full_spec` (full spec) | Cancelling a day or more ahead is free, two hours or more costs half, and later costs full price. | proven |
| `cancellation_fee_at_most_price_and_monotone` | For valid inputs, the cancellation fee never exceeds the price and never decreases as cancellation gets later. | proven |

Every proof is checked with Lean's `#print axioms`: no `sorry`, no added axiom, no `native_decide`.
A CI workflow in the host repo keeps the proofs, the frozen statements and `PROOFS.md` in sync.

## How well it works

The plugin is measured on trial fixtures with planted issues and hidden ground truth: a bug only
the docs reveal, an off-by-one at a boundary, an undocumented cap, a rule the caller enforces, a
stale docstring that must *not* be reported as a bug, and an undecided rounding. A deterministic
scorer gives 0–100 ([how scoring works](eval/README.md)).

| Fixture, profile | Score (2 runs) | Cost per run | Time per run |
|---|---|---|---|
| `booking-core`, full (steps 0–14, one unit, Lean proofs) | 100, 100 | $7.37 | ~8 min |
| `booking-core`, quick (steps 0–6, three units, findings only) | 100, 100 | $5.80 | |

A second fixture in another domain is kept as a hold-out against overfitting the skill to the
first. The history of every accepted iteration is in [`eval/history/`](eval/history).

## Install

In Claude Code:

```
/plugin marketplace add SchlexanderOlz/assisted-formal-verification-skill
/plugin install lean-proof@assisted-formal-verification
```

Then, in the repository you want to verify:

```
/lean-proof:verify src/payments                    # the skill picks the critical functions
/lean-proof:verify --unit cancellationFee          # or name them
/lean-proof:verify --through-step 6                # findings only, no Lean
/lean-proof:verify --answer "cancellationFee:O5 keep"
```

Sources of truth are found in the repository (docs, decision notes, rules, terms, site snapshots)
and, unless `--no-connectors` is given, in connected notes, wiki or docs tools; `--source` names
more. All arguments: [`docs/how-it-works.md`](docs/how-it-works.md).

**Requirements:** Node.js for TypeScript hosts. Steps 7–11 (Rust core and proofs) need Rust and
the pinned Lean / Aeneas / Charon toolchain: `bash plugin/toolchain/install.sh`, then
`source plugin/toolchain/env.sh` (Linux x86_64 or aarch64, macOS on Apple silicon). The skill vendors both into the host
repository for CI.

## How it works

![Flow of /lean-proof:verify](docs/how-it-works.svg)

- [`docs/how-it-works.md`](docs/how-it-works.md): the flow on one page.
- [`docs/spec.md`](docs/spec.md): the specification; [`docs/adr/`](docs/adr) records what the
  implementation adds to it.
- [`docs/example/`](docs/example): one complete run.

| Path | What |
|---|---|
| `plugin/skills/verify/` | the orchestrator skill and its step references |
| `plugin/agents/` | context scout, Agent 1 (current), Agent 2 (intended), back-translator, prover |
| `plugin/hooks/guard.py` | enforces the agents' blindness and the rules of the Lean layers |
| `plugin/scripts/lp.py` | deterministic helpers: packages, outcome table, spec hashes, sections, review |
| `plugin/toolchain/` | pinned Lean / Aeneas / Charon installer |
| `eval/` | fixtures with hidden ground truth, harness, scorer, baseline |
| `tests/` | unit tests for `lp`, the guard and the scorer |

## Development

```bash
(cd eval/fixtures/booking-core/workspace && npm ci) && (cd eval/fixtures/booking-core/ground-truth && npm ci)
uv run --with pytest python -m pytest tests -q        # deterministic checks
python3 eval/harness/run.py --profile quick           # run the skill on the fixture and score it (costs API money)
```

How to improve the skill without overfitting it: [`eval/IMPROVING.md`](eval/IMPROVING.md) and
[`CONTRIBUTING.md`](CONTRIBUTING.md).

## Status

Version 0.3.0. Verified end to end on the eval fixtures and tried on one production codebase.
Proofs cover pure functions only: anything async, database or HTTP stays in the host and is
listed in the review as not covered.

## License

[MIT](LICENSE)
