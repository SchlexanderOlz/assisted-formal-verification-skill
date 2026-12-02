# Step 6: mutation filter (spec §7)

Applies to the **full functional spec of entry functions** only. Threshold: ≥ 80 % of mutants
killed, per function, by all of that function's frozen property tests together. Narrow
properties (sorted, panic-free, boundary, helper properties) are exempt.

## Stryker with vitest
Install once: `npm i -D @stryker-mutator/core @stryker-mutator/vitest-runner`.

Per unit, a config that mutates only the pure core's line range and runs only the unit's
property tests, e.g. `.lean-proof/runs/<run>/units/<unit>/stryker.config.json`:
```json
{
  "testRunner": "vitest",
  "vitest": { "configFile": ".lean-proof/runs/<run>/units/<unit>/vitest.props.config.ts" },
  "mutate": ["src/<file>.ts:<start>-<end>"],
  "reporters": ["json", "clear-text"],
  "jsonReporter": { "fileName": ".lean-proof/runs/<run>/units/<unit>/stryker.json" },
  "coverageAnalysis": "perTest",
  "tempDirName": ".stryker-tmp",
  "ignorePatterns": ["verification", "/.lean-proof/runs/*/units/*/packages", "/.lean-proof/runs/*/units/*/*.lp-test.ts"]
}
```
with a vitest config whose `test.include` is only `test/lean-proof/<unit>.props.test.ts`.
Stryker copies the whole repository into its sandbox: `ignorePatterns` keeps out the Lean and
Rust builds and the agents' packages (their stripped code views are not valid source). The
run's own unit directory stays in, since the vitest config and the report live there.
Run `npx stryker run <config>` from the repo root. If the config format changed in the installed
Stryker version, check `npx stryker --help` and its docs; keep the three essentials: mutate
only the line range, run only the property tests, write the JSON report.

Then: `lp mutation record --unit <unit> --report <…/stryker.json> --file src/<file>.ts --lines <start>-<end> [--equivalent <id>:<reason> …]`

## Surviving mutants
For each survivor `lp` lists (id, line, mutator, replacement):
- **Equivalent**: no valid input (per `signature.md`) can tell it apart from the original.
  Record it with `--equivalent <id>:<one-line reason>`. Be strict: "unlikely input" is not
  equivalent; only "impossible input" is.
- **Weakness**: the full spec or its generators miss a behaviour. Sharpen: a more precise
  `then`, or generators that reach that branch/edge. Rerun step 5, then step 6 (a loop round).
Never weaken a card to make a mutant equivalent; never copy code into a card to kill mutants.
