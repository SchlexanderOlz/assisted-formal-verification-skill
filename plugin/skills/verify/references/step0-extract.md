# Step 0: extract the pure host core

Goal: the logic the agents describe and the port reproduces is one **pure** function: no
async, no IO/DB/HTTP, no clock, no randomness, no global state. Everything it needs arrives as
arguments in integer units (minutes, cents), with `now` and time-zone anchors as explicit
inputs. Formatting of output text stays outside (in the loader) unless formatting *is* the logic.

## Recipe (TypeScript)
1. Read the entry function. Draw the line: everything that loads data (repository calls,
   `await`, clock reads, env/config reads) goes to the **loader**; everything that decides goes
   to the **pure core**. Conversions between host formats and integer units belong to the
   loader when they are trivial (parsing a date-time), to the core when they carry rules.
2. Create the pure function next to the original (same module, exported, e.g.
   `computeX(...)`), with a precise TypeScript signature and a docstring that says only what
   the inputs mean (units, ranges, interval convention) — never what the result should be.
3. Rewrite the entry function as: load → convert → call the pure core → convert back. Keep its
   signature and observable behaviour identical (same results, same errors, same order).
4. Run the host's test command. Everything must stay green; do not touch existing tests.
5. **Seeded comparison** (spec step 0 check). Keep the original implementation for comparison:
   `git show HEAD:<file> > .lean-proof/runs/<run>/units/<unit>/original.ts` (fix relative
   imports). Write a temporary vitest file that generates ≥ 500 inputs with fast-check
   (`fc.assert(property, { seed, numRuns: 500 })`), with boundary values first, and checks that
   original(input) deep-equals new(input), where the repository is an in-memory test double
   seeded with the generated data. Delete the temporary test file afterwards; keep the
   numbers.
6. Record it:
   `lp unit set <unit> --pure-core <file>:<name> --lines <a-b> --step0 '{"extracted": true, "inputs": 500, "identical": true, "seed": 42, "details": "…"}' --step 0=done`

If the function is already pure: `lp unit set <unit> --pure-core <file>:<name> --lines <a-b>
--step0 '{"extracted": false}' --step 0=done`.

## What not to do
- No behaviour changes, not even obvious bug fixes. Bugs are found and fixed later, with
  evidence (step 5) and in Rust (step 10).
- Don't move intent-bearing comments into the pure core's docstring. Agent 2 reads that
  docstring; it must not learn the implementation from it.
