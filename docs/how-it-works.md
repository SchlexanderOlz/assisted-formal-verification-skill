# How lean-proof works

`lean-proof` is a Claude Code plugin. You point it at a part of a repository, and it:
1. finds the business-critical functions there;
2. lets two agents that can't see each other's material describe what each function **does**
   and what it **should do**;
3. turns their agreement into Lean 4 statements;
4. ports the logic to a pure Rust core and proves it;
5. hands you one plain-language review.

Everything the agents can't settle from the sources lands in that review as a question for
you, never as a guess. The authoritative spec is [`spec.md`](spec.md); additions to it are in
[`adr/0001-extensions-to-spec-v2.md`](adr/0001-extensions-to-spec-v2.md).

## Invoking it

```
/lean-proof:verify [scope ...] [--unit <name> ...] [--source <path|connector:location> ...] [--no-connectors]
                   [--max-units N] [--through-step N] [--careful] [--no-interrupt]
```

| Argument | Meaning |
|---|---|
| `scope` | Paths or globs inside the repository (`src/payments`, `lib/**/*.ts`). Default: the whole repository. The skill picks the units inside it. |
| `--unit <name>` | Verify exactly these functions and skip the selection. |
| `--source …` | A source of truth you name: a folder in or outside the repository, or a place in a connected notes vault, wiki or drive (`secondbrain:Projects/Shop/decisions`). Always used. |
| `--no-connectors` | Don't search connectors. By default the skill searches connected notes/wiki/docs tools for the project's decisions and rules, besides scanning the repository. |
| `--max-units N` | At most N entry functions from the selection (default 5). |
| `--through-step N` | Stop after step N: 6 = findings only, 9 = frozen Lean spec, 14 = everything. |
| `--careful` | Ask about every behaviour no source confirms. Default: you are asked only where a source and the code disagree; the rest is kept as the code does it and listed. Proofs are the same either way. |
| `--answer "<unit>:<id> keep; <unit>:<id> change: …"` | Your answers to an earlier review's questions. Each is saved as a dated decision in `verification/decisions/`, which every later run reads, so nothing is asked twice. Answering in chat works the same way. |
| `--no-interrupt` | Never stop to ask; everything for you goes into the review. |

## What happens

![Flow of /lean-proof:verify](how-it-works.svg)

<details><summary>Diagram source (Mermaid)</summary>

```mermaid
flowchart LR
  A(["/lean-proof:verify scope"]) --> S
  subgraph S["Select units"]
    direction TB
    s1["Setup<br/>lp doctor · config<br/>lp init --scope"] --> s2{"--unit<br/>given?"}
    s2 -- no --> s3["Step S<br/>lp scope inventory<br/>pick ≤ N entry functions<br/>selection.json<br/>lp units apply"]
    s2 -- yes --> s4["units"]
    s3 --> s4
  end
  subgraph D["Decide what to prove · steps 0–6"]
    direction TB
    d0["0 · extract the pure core<br/>seeded old = new check"] --> d1["1 · shared signature"]
    d1 --> d2["2 · scout + one package<br/>per blind agent"]
    d2 --> d3a["3a · Agent 1<br/>current behaviour<br/>code + tests only"]
    d2 --> d3b["3b · Agent 2<br/>intended behaviour<br/>sources only, no body"]
    d3a --> d4["4 · matching"]
    d3b --> d4
    d4 --> d5["5 · property tests<br/>on the host code<br/>→ outcome per card"]
    d5 --> d6["6 · mutation filter<br/>≥ 80 % killed"]
  end
  subgraph L["Freeze the spec · 7–9"]
    direction TB
    l7["7 · Lean Defs + Statements<br/>hash lock"] --> l8["8 · #eval check<br/>Lean = host outputs"]
    l8 --> l9["9 · back-translation<br/>by a blind agent"]
  end
  subgraph P["Prove and switch · 10–13"]
    direction TB
    p10["10 · port to pure Rust<br/>bug! fixed"] --> p11["11 · Charon + Aeneas<br/>proofs, no sorry"]
    p11 --> p12["12 · old host vs Rust<br/>seeded comparison"]
    p12 --> p13["13 · switch-over<br/>if the full spec is proven"]
  end
  S --> D --> L --> P --> R(["14 · review.md<br/>+ CI proof check"])
  D -. "--through-step 6" .-> R
  L -. "--through-step 9" .-> R
```
</details>

**Sources of truth.** Before anything else the skill collects what states the intended
behaviour: the sources you name, a scan of the repository (docs, decisions, legal texts, rules,
site texts) and, by default, a topic-bound search of your connected notes, wiki or docs tools.
Notes from outside the repository are copied into the run with their origin and date, so the
review can list exactly what Agent 2 read, and what was left out and why.

**Step S, choosing units.** `lp scope` lists every function in the scope with its size, its
IO, where it is used and how much the intent sources talk about its topic. The main agent
selects the functions whose mistakes cost money, time, legal trouble or trust, that the
sources say something about, and whose logic is pure or can be made pure. It skips routes,
data access, formatting and generic utilities. Every candidate gets a one-line reason, and
the review shows them so you can correct the choice.

**Steps 3–6, deciding what to prove.** Agent 1 writes property cards from the code only.
Agent 2 writes them from the docs, decisions, rules, legal texts and site only, with a dated
source for each claim, and newer sources beat older ones. A guard hook enforces this
blindness; it is not left to the agents. The main agent matches the two sets of cards, and
property tests run every card against the real code. The fixed table below turns each result
into an outcome. Mutation testing then checks that the tests of the full spec catch at least
80 % of deliberate code changes.

| Outcome | When | Then |
|---|---|---|
| both | the agents agree | frozen and proven |
| only_current | only the code does it, no source says so | proven as is; you confirm it |
| gap | one side says more | the weaker one is proven; you decide on the rest |
| **bug!** | a **sourced** intended rule fails on the code (concrete counterexample, replayable) | frozen as intended, proven after the fix |
| unwanted | Agent 2's card contradicts a recorded decision | dropped; listed with the source date |
| candidate | intended, no counterexample | frozen and proven |
| unknown | can't be tested here, or Agent 2 inferred it without a source and the code differs | you decide |

The frozen full spec is **the current behaviour plus the bug! fixes, nothing else**. Anything
no source states (limits, order, rounding) stays as the code does it and goes to you as a
question; your answer becomes a dated decision the next runs read.

**Steps 7–14, proving.** The statements are written in Lean before the port exists, against a
stub with the final signatures, and frozen by hash. They are checked twice: executed on the
same inputs as the host code (each of which must satisfy the statement's precondition), and
translated back into plain words, with a one-sentence TL;DR, by an agent that sees only the
statement. Each unit's Lean files live in a folder of its domain area
(`Spec/<Section>/<Unit>/`, e.g. `Spec/Booking/CancellationFee/`); a repository from before
sections is moved there on the next run, by a rename the hash lock checks. Then the logic is
ported to Rust and proven through Charon and Aeneas, with no `sorry`: Lean itself confirms that
every proof rests only on its three standard axioms. The Rust binding rejects any input outside
the proven ranges. The old code is replaced only when the function's full spec is proven.

## What enforces what

| Rule | Enforced by |
|---|---|
| Agent 1 never sees intent, Agent 2 never sees the body, the back-translator sees only the statement | `plugin/hooks/guard.py` (blocks the read) |
| `Generated/` is never edited by hand, `Spec/` only in an initial run or on request | guard hook + `lp spec` hash lock |
| JSON formats, outcome table, hashes, metrics, review | `lp` (deterministic, `plugin/scripts/lp.py`) |
| No `sorry` or added axiom, each proof proves its statement | `lp spec axioms` (Lean's own check) |
| The proven range covers every host input; the binding rejects the rest | `lp evalcheck` (step 8), `lp unit set --port` (step 12) |
| No `sorry`, spec unchanged, `Generated/` reproducible, `PROOFS.md` current | `lp ci install` adds these checks to the host repo's CI |

## What you get

- `.lean-proof/runs/<run>/review.md`. It contains:
  - **your next steps** at the top: one numbered list, most important first, with the bugs to
    fix, the questions to answer (and how), the sources to correct, and the one-sentence
    summaries of what is proven to read; the final chat message repeats it;
  - what is proven, each statement in plain words with its TL;DR;
  - the selection;
  - every item that needs you, grouped by outcome, with counterexamples and how to reproduce them;
  - conflicting sources;
  - open proof items;
  - what each statement assumes and doesn't cover;
  - what was not run;
  - metrics.
- In the repository:
  - property tests (bug! ones as expected failures until fixed);
  - `verification/` with the Lean project (by section) and the Rust core;
  - `verification/PROOFS.md`: every statement by section, in one sentence, and whether Lean
    proved it;
  - `verification/decisions/`: your answers to earlier reviews;
  - the proof CI workflow.

## How the skill itself is measured

The repository is also the skill's test bench ([`eval/README.md`](../eval/README.md)):
- **Runs:** the skill runs headless on trial fixtures, small repositories with planted bugs,
  traps and a hidden ground truth.
- **Scoring:** a scorer replays every reported bug against the original code and an oracle,
  then gives an accuracy rating from 0 to 100.
- **Verdict:** several runs per check are aggregated into **MERGE-READY / NOT READY**, based
  on per-metric minimums, stability across runs and a baseline that only counts when the
  harness is unchanged.
- **The loop:** [`eval/IMPROVING.md`](../eval/IMPROVING.md) is the improvement loop:
  1. measure;
  2. fix one cause, in general terms;
  3. re-measure;
  4. keep the change or revert it;
  5. confirm on the hold-out fixture.
