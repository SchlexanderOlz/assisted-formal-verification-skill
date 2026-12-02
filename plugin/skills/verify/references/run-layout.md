# Run layout and file formats

Everything of a run lives in `.lean-proof/runs/<run>/` of the host repo. `lp` creates the
skeleton, validates what you write, and assembles `run.json` at the end. Persistent results
(the Lean project, the Rust core, the property tests) live in the repo itself, not in the run.

```
verification/
  lean-proof.toml                 config (units, intent sources, caps, paths)
  core/                           pure Rust crate (step 10)
  bindings/                       napi-rs glue crate, not verified (step 13)
  lean/                           Lake project: Spec/, Generated/, Bridge/ (toolchain.md)
    spec.lock.json                statement hashes (lp spec freeze)
.lean-proof/
  current                         id of the current run
  spec-unlocked                   present while the spec layer may be written
  runs/<run>/
    config.json  log.md  open-items.json  run.json  review.md  summary.md
    axioms.json                   lp spec axioms --run (step 11): what Lean says each proof rests on
    scope.json                    step S: lp scope (candidate functions in the scope)
    selection.json                step S (you): every candidate, selected or skipped, with a reason
    units/<unit>/
      unit.json                   lp unit set …
      signature.md                step 1 (you)
      scout.json                  step 2 (context scout answer)
      packages/{current,intended,backtranslate/<statement>}/   lp package …
      cards.current.json          step 3 (Agent 1 answer, verbatim)
      cards.intended.json         step 3 (Agent 2 answer, verbatim)
      matching.json               step 4 (you)
      props.json                  step 5 (you)
      outcomes.json               lp classify
      mutation.json               lp mutation record (step 6)
      statements.json             steps 7–11 (you)
      evalcheck.json              lp evalcheck (step 8)
      backtranslation/<statement>.json   step 9 (back-translator answer)
```

## unit.json (via `lp unit set`)
`name`, `kind` (`entry` | `helper`), `host_symbol {file, name}` (the original entry function),
`pure_core {file, name, lines, extracted}`, `step0 {extracted, inputs, identical, details}`,
`assumptions [..]` (what the unit's statements assume / don't cover, e.g. "the loader returns
only confirmed rows", "rule X is enforced by caller Y"), `steps {"0": "done", …}`,
`port {…}` (step 12, incl. `out_of_range {inputs, rejected}`), `switch_over {done, blocked_by, details}`.

## Cards (Agents 1 and 2)
See the agent definitions. `lp cards check` validates ids (`C1…`/`I1…`), kinds, evidence
(Agent 1: `line`/`test`; Agent 2: `source` with `path`, `date`, `quote`), confidence, and at most
one `full_spec: true` per side. Agent 2 additionally returns `source_conflicts`,
`caller_responsibilities` and `open_questions`.

## matching.json (step 4)
```json
{
  "relations": [
    {"current": "C2", "intended": "I3", "relation": "match", "note": "same guarantee"},
    {"current": "C1", "intended": "I1", "relation": "current_stronger", "note": "C1 also fixes the order of equal elements, I1 leaves it open"}
  ],
  "intended_checks": [
    {"card": "I5", "testable": true, "contradicts": {"path": "intent/vault/decisions/…md", "date": "2026-01-31", "quote": "…"}, "reason": "the card relies on an older doc that this decision replaced"},
    {"card": "I6", "testable": false, "contradicts": null, "reason": "needs data the pure core does not receive; enforced by caller X"}
  ],
  "full_spec_diffs": [
    {"aspect": "upper bound of the range", "current": "x < hi", "intended": "x <= hi", "source": {"path": "intent/vault/decisions/…md", "date": "2026-01-31", "quote": "…"}},
    {"aspect": "number of results", "current": "first 10", "intended": "all (assumed by Agent 2)", "source": null}
  ],
  "superseded": [{"card": "C4", "by": "I2", "reason": "C4 encodes the behaviour I2's counterexample shows to be wrong",
                  "keeps": "when lo <= x < hi: the result rounds half up (the part of C4 that still holds; optional)"},
                 {"card": "C7", "by": "assumptions", "reason": "describes the loader, not the pure core"}],
  "source_conflicts": [{"sources": ["code/… (docstring)", "intent/vault/decisions/…"], "note": "…", "winner": "decision 2026-01-31 (newer)"}]
}
```
Rules: `match` = same precondition and same guarantee, judged against everything the other
side says; `current_stronger`/`intended_stronger` = that side implies the other. Cards that
disagree on some input get **no** relation. Every intended card without a relation needs an
`intended_checks` entry. A card may take part in several relations. `full_spec_diffs` with
`source: null` keep the current behaviour in the frozen full spec.

## props.json (step 5)
```json
{
  "test_file": "test/lean-proof/<unit>.props.test.ts",
  "seed": 20261202,
  "num_runs": 1000,
  "results": [
    {"card": "C1", "status": "pass"},
    {"card": "I4", "status": "fail",
     "counterexample": {"pure_input": {…}, "host_output": …, "expected": …},
     "host_replay": {"function": "<entry function>", "module": "src/…", "args": [ … ]}},
    {"card": "I6", "status": "untestable", "reason": "…"}
  ]
}
```
- `status`: `pass` | `fail` | `error` | `untestable`.
- Every `fail` needs the **shrunk** counterexample at the pure-core level and a `host_replay`
  that reproduces it through the **original** host entry function: `function` and `module` of
  the entry function, `args` = its arguments as JSON in parameter order. A repository / DB
  argument is written as `{"$repo": <seed data in the shape the host's in-memory test double
  takes>}`. Times and dates are strings in the host's own format. Before recording, run the
  replay against the original code (e.g. `git show HEAD:<file>` into a temp module, or a small
  vitest file) and confirm it shows the failure.

## outcomes.json (`lp classify`)
List of `{id, unit, outcome, cards, summary, full_spec, frozen, owner_review, …}` plus
`counterexample`/`host_replay` (bug), `source` (unwanted), `prove` (gap), `label`
(only_current), `note`. Don't edit it; fix the inputs and rerun `lp classify`.

## mutation.json (`lp mutation record`)
`{tool, report, file, lines, counts, equivalent: [{id, reason}], score, threshold, passes, survivors}`.

## statements.json (steps 7–11, you)
```json
[
  {"name": "Spec.Fees.fee_full_spec", "lean_file": "verification/lean/Spec/Fees/Statements.lean",
   "kind": "full_functional", "cards": ["I1", "C1"], "outcome": "O3",
   "assumes": ["inputs are within the ranges of signature.md"], "not_covered": ["time-zone conversion (host)"],
   "eval_check": "pass",
   "back_translation": {"verdict": "match", "text": "plain-language text that went into the doc comment", "examples": [{"input": "…", "result": "…"}]},
   "proof": {"status": "proven", "attempts": 1, "theorem": "Bridge.Fees.fee_full_spec_holds"}}
]
```
`kind`: `full_functional` | `property` | `lemma`; `back_translation.verdict`: `match` |
`mismatch` | `not_run`; `proof.status`: `proven` | `open` | `not_attempted` | `not_run`.
A `proven` statement names its theorem's full Lean name in `proof.theorem`; `lp spec axioms`
checks that this theorem's type is exactly the statement and that it rests only on Lean's
standard axioms. `lp assemble` adds `proof.axioms_ok` (true, false, or null when no current
check covers it).

## Step-8 expected file (`lp evalcheck --expected`)
`[{"i": 0, "input": {…}, "expected": <value>, "region": null}]`; for inputs inside a bug!
region set `"region": "<outcome id>"` and `expected` to the **intended** value. The Lean file
prints one line per input: `{"i": 0, "valid": true, "out": <value>}` (`valid` = `validInput`).

## open-items.json (`lp open-item add`)
`[{unit, statement, attempts, reason, summary, since}]`.
