# Lean proof skill: specification v2 (build-ready)

> Copied on 2026-12-02 from the owner's vault note `Efforts/lean-proof-skill/notes/spec-v2`
> (3 review rounds, all owner decisions applied). This copy is the authoritative spec inside
> the repo. Where the implementation adds a rule the spec leaves open, it is recorded in
> `docs/adr/` and marked "extension" in the skill.

This is the authoritative spec for building the skill in its own repo. It supersedes spec-v1; v1 keeps the review history. Solora appears only as an example and as the first real target.

## 1. Goal
Take critical, pure business logic from an existing codebase (the **host**, e.g. TypeScript), decide what must always hold, port it to a **pure Rust core**, translate the core to Lean 4 with **Charon + Aeneas**, and prove it. The host keeps running and calls the core through bindings (e.g. napi-rs) via one facade module. There is no Rust server, because Aeneas can't verify async/DB/HTTP code anyway.

The heart of the skill: **two blind agents** independently describe current and intended behaviour; their results are compared, filtered automatically, and only conflicts reach the owner.

## 2. Roles, models, context

| Role | Model (suggested) | Sees | Never sees |
|---|---|---|---|
| Main agent (orchestrator) | Opus | everything | n/a |
| Context scout | Haiku | code graph (e.g. graphify) + grep: callees to depth N, files that influence behaviour, tests, call sites | intent docs |
| Agent 1: current behaviour | Sonnet | pure host core body, **comments inside the body**, its tests, callees, influencing files | vault, decisions, docs, live site, user perspective |
| Agent 2: intended behaviour | Sonnet (optionally another model family, see §11) | name, parameters, types, **docstring above the function**, call sites, neighbouring signatures, project docs, decision vault, rules files, legal texts, live site | the body, comments inside it, its tests |
| Back-translator | Sonnet | **only** the frozen Lean statement + the spec-layer definitions it uses | cards, code, intent docs |
| Prover | Sonnet/Opus | spec layer, generated layer, bridge | n/a |

Agent 1 documents only what the code demonstrably does, with line or test evidence, and makes no judgements about intent. Agent 2 infers what the function should guarantee and cites a source for each claim.

## 3. Three Lean layers
- **Spec layer**: hand-written definitions plus theorem statements, i.e. *what* holds. Frozen by a hash over each statement together with the definitions it uses. The definitions are written to be **executable** (usable with `#eval`). It lives in its own folder, so every PR shows it as a separate short diff.
- **Generated layer**: Aeneas output, regenerated freely and never edited by hand.
- **Bridge**: the proofs that the generated layer satisfies the spec layer, i.e. *why* it holds. Agent-owned and rewired freely after refactors.

## 4. Pipeline per unit
A unit is an entry function or module. Helpers get lemmas.

0. **Extract the pure host core.** Split async/DB functions into a loader and a pure function, with behaviour unchanged and the existing tests green. **Check:** one run of seeded generated inputs over the old function vs the extracted core (loader mocked); the outputs must be identical.
1. **Fix a shared signature** before the agents start: types, units (e.g. integer minutes), the interval convention (half-open), and explicit inputs for `now` and time-zone anchors.
2. **The context scout** builds two separate context packages.
3. **Agent 1 and Agent 2** write property cards (§5) in parallel, blind to each other.
4. **Matching** by the main agent (§6).
5. **Property tests against the host core.** Every surviving card becomes a property-based test (e.g. fast-check). Generators are **seeded** with boundary cases (DST days, day-edge minutes, thresholds), not only uniform random data. For Agent-2-only cards, a counterexample means **bug!** (§6).
6. **Mutation filter** (§7). Too weak → the main agent sharpens the cards → back to step 5.
7. **Freeze the spec layer.** Write the Lean definitions plus statements and record their hashes.
8. **Consistency check across languages.** Run the executable spec definitions via `#eval` on the same generated inputs as step 5 and compare them with the host core. Any difference (off-by-one, half-open vs closed) → rewrite → back to step 7.
9. **Back-translation.** The back-translator writes each statement back as plain sentences plus 2–3 concrete edge-case examples. The main agent compares this with the original card; a mismatch rejects the statement → rewrite → back to step 7. When it matches, the text becomes a Lean doc comment `/-- … -/` above the theorem, carrying the hash, so CI flags a stale comment.
10. **Port to Rust** (§9).
11. **Prove.** Charon + Aeneas generate the generated layer; the prover writes the bridge, with **N attempts per statement**. On failure the statement goes to open items (§8).
12. **One-time scoped comparison**, only for the ported functions, at the end of the port: old host core vs Rust on seeded generated inputs. Differences are allowed only if they are on the **list of intended differences** (bugs fixed after a counterexample). Unexplained differences go to the owner. Rust is never "fixed" to match buggy host code.
13. **Switch over**, but only if no **full functional spec** of the entry function is in open items. The host function body becomes a call into the core; the existing host tests run unchanged against Rust; then the host body is **deleted**. From then on, Rust is the source of truth.
14. **PR + review document** (§10).

## 5. Property card (same format for both agents)
- **Kind**: invariant / functional / boundary / panic-free.
- **When**: the precondition.
- **Then**: the guarantee.
- **Scope**.
- **Evidence**: for Agent 1, lines/tests; for Agent 2, the source with its date.
- **Confidence**: high / medium / low, with a reason.
- **Draft Lean statement**: written over the shared signature.

Entry functions need a **full functional spec**: the output is determined exactly, so the proof pins the port to the original behaviour. Helpers may have single properties.

## 6. Matching and outcomes
Two cards **match** when they have the same precondition and the same guarantee. They are **stronger/weaker** when one implies the other.

| Case | Action |
|---|---|
| Both | continue → freeze → prove |
| Only Agent 1 | continue → prove; owner review labelled "**current behaviour, not confirmed as intended**" |
| Stronger/weaker | prove the weaker one; owner review of the gap |
| Only Agent 2 | checked in this order: (a) contradicts a recorded decision or rule (cited source) → **unwanted**: dropped, listed in the review with the source's date; (b) the property test finds a counterexample in the host → **bug!**: ticket plus frozen statement, proven after the fix; (c) no counterexample → candidate, continue; (d) can't be tested or decided → **unknown**: no proof, owner review |

The rule for bug!: only a concrete counterexample counts.

## 7. Mutation filter
- A mutation tool (e.g. Stryker for TS) generates mutants of the pure host core, and the property tests from step 5 run against each mutant.
- **The threshold applies per function, to all of its frozen statements together: ≥ 80 % of mutants killed.**
- Only the **full functional specs of entry functions** must reach it. Narrow properties (sorted, panic-free, boundary, helper properties) are **exempt**.
- **Equivalent mutants**, which survive every test, are left out of the count.
- Why: a threshold per card would force Agent-2 cards to restate today's code and destroy their independence.

## 8. Layer rules and open items (owner rules, mandatory)
- **Spec layer**: agents write or change it only when explicitly tasked, or during the initial skill run. Any other change is asked in chat first, unless the owner said to work without interruption or allowed that change. Example: "double booking may be allowed now" → the spec may change.
- **Bridge**: agent-owned. After refactors it is rewired without asking and without touching the spec.
- **No `sorry`** in checked proofs.
- **Open items**: a statement still unproven after N attempts goes to an open-items file, outside the required build. The owner is told in chat with a link plus a short summary of the changes (low effort). The owner decides: fix the statement, fix the port, or give more budget.
- An open **full functional spec** of an entry function **blocks the switch-over** (step 13). Helper properties may stay open. The PR text lists all open items, and a move to open items counts as a coverage drop.

## 9. Port and toolchain rules
- The core is pure: no async, IO, DB, HTTP, clock or unsafe. `now` and time-zone anchors are inputs. Time-zone/DST conversion stays in the host, with its own DST-day tests.
- Stay within the Aeneas subset. Known limits: no break/continue to outer loops, no generics instantiated with `&mut`, no unsafe or concurrency. Charon supports everything except async. Not yet verified: std collections, String, traits/dyn, closures, iterators (see Charon `docs/limitations.md`).
- Set `overflow-checks = true` in the release profile. Panics become host errors and are reported to error tracking.
- Text formatting and labels stay in the host.
- **Pin** Charon, Aeneas, the Lean toolchain and Mathlib.
- CI regenerates Lean from Rust and builds spec + bridge. The proof build is a **required status check** on PRs into the main branches.

## 10. Review document (one per run, plain language)
- Grouped by outcome. The owner reads: only-Agent-1 items, gaps, bug!, unknown, dropped "unwanted" cards (with the source date), open items, and unexplained differences.
- **For each theorem, what it assumes and doesn't cover.** Examples: the host loader returns the right rows (its DB filters); concurrency (DB constraints); tenant isolation; time-zone conversion. A pure check is never presented as a system-wide guarantee.
- The spec-layer diff in the PR, with the back-translation next to each statement.

## 11. Caps, metrics, open values
- **Caps:** N proof attempts per statement; a maximum number of loop rounds per unit for steps 5–9 (sharpen/rewrite); a token cap per unit and per run. When a cap is hit → owner, with the state so far.
- **Metrics per run:**
  - agreement rate;
  - outcome counts;
  - proof rate;
  - open `sorry`s in checked proofs (must be 0);
  - full-spec coverage (entry functions whose full functional spec is proven);
  - mutation score per function;
  - recall in the trial (planted issues found ÷ planted, including bugs only intent catches);
  - **cost per unit** (tokens, time) and **owner review load per unit**.
- **Open values for the owner:**
  - concrete N, the loop cap and the token budget (set them for the trial, then calibrate);
  - Agent 2 on another model family: only with a provider whose terms already cover vault content as a data processor;
  - Solora-specific: what replaces the V8 coverage ratchet once the booking-critical files are thin wrappers. Decide this before the first switch-over PR there; it touches an existing CLAUDE.md rule.

## 12. Trial plan
Run on a small piece of example code with:
- planted bugs, at least one of which only intent can catch;
- a small decision vault plus docs, so Agent 2 has something to read;
- hard caps.

Success means every planted issue appears in the review under the right outcome. Also record cost and review load per unit before committing to a real codebase (Solora: ~5–8k LOC).

## 13. Background facts (checked 2026-12-02)
- Aeneas "functionalizes a subset of safe Rust"; its most mature backends are Lean and HOL4. Charon is beta.
- Workflow: `charon cargo --preset=aeneas` → LLBC → `aeneas -backend lean`. External functions are hand-modelled in `FunsExternal.lean`.
- Install: OCaml 5 + opam; Charon via rustup or Nix, prebuilt for Linux x86_64.
- Mutation testing is an established technique (tools: Stryker for TS, cargo-mutants for Rust).
