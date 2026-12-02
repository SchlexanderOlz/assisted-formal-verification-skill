# Step 5: property tests

One property per surviving card, run against the **pure host core** with fast-check. These
tests stay in the host repo (`test/lean-proof/<unit>.props.test.ts`) as regression tests.
Install once if missing: `npm i -D fast-check`.

## Shape
```ts
import fc from 'fast-check';
import { describe, it } from 'vitest';
import { computeX } from '../../src/…';

const SEED = 20261202;            // same seed for steps 5, 6 and 8
const RUNS = 1000;

// generators: boundary values first, then uniform values
const amount = fc.oneof(
  { weight: 3, arbitrary: fc.constantFrom(0, 1, 99, 100, 101) },   // thresholds ± 1 from the cards
  { weight: 1, arbitrary: fc.integer({ min: 0, max: 1_000_000 }) },
);

describe('<unit> properties', () => {
  it('C1: <short card title>', () => {
    fc.assert(fc.property(amount, (a) => /* the card's guarantee as a boolean */ true), { seed: SEED, numRuns: RUNS });
  });
});
```
- Name every test `<card id>: …` so results map back to cards.
- **Boundaries first.** Derive the boundary list from the cards: every number in a `when`
  or `then` clause, ± 1 and exactly on it; empty collections; one element; the maximum size;
  intervals that touch (end of one = start of the other), nest, or sit exactly on an edge of
  the allowed range; the first and last valid value of every range in `signature.md`; for
  time: midnight, day edges, DST change days when the host has them.
- Use `fc.oneof` with weights or `fc.constantFrom` to put those values in front, and also
  pass important concrete cases as `examples` in the `fc.assert` options.
- Collections: generate them **around** the interesting points (e.g. place items exactly at,
  just before and just after the thresholds the cards mention), not only uniformly; uniform
  data rarely hits an exact edge.
- A full functional spec is a property of the form `computeX(input) deep-equals
  reference(input)`, where `reference` is a straightforward re-implementation of the card's
  `then` clause in the test file (written from the card, never copied from the code).
- An intended-only card that can't be expressed over the pure core's inputs is `untestable`.

## Run and record
Run only this file (`npx vitest run test/lean-proof/<unit>.props.test.ts`). For every failing
property, fast-check prints the shrunk counterexample: record it in `props.json`
(`run-layout.md`), then build the `host_replay` (the same situation expressed as a call of the
original entry function) and confirm it reproduces on the original code before recording.
Then `lp classify --unit <unit>`.

Bug! properties fail on purpose until the fix lands. Keep the host suite green by writing
them as `it.fails('<card id>: … (bug!, fixed by the port)', …)`; step 13 flips them to `it`
after the switch-over, when they must pass. Temporary helper tests (replays, dumps) go into
the run directory as `*.lp-test.ts` with their own vitest config (see `step0-extract.md`).

A failing **current** card means Agent 1 described the code wrong: fix nothing in the code;
tell Agent 1 nothing; drop or correct that card yourself (note it in `log.md`) and rerun.
