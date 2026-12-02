# Step 14: review document and PR text

`lp assemble` + `lp review` render `review.md` from the run files. Put your own text into
`<run dir>/summary.md`; `lp review` places it right below the header, so re-rendering never loses
it. A good summary has, in plain words: each finding with one concrete example, what the
owner must confirm or decide, what was changed in the host repo (files, branch), and what was
not run and why. Never edit `review.md` by hand.

Your job is also to make the inputs good enough that the rendered document needs no explanation:

- **Summaries** come from the cards' `when`/`then`. If a card is too technical for the owner,
  fix its wording in the card file (not its meaning) and rerun `lp classify`.
- **bug!**: counterexample + `host_replay` must be concrete and reproducible. Say what the host
  does and what the sources say, with the source and its date.
- **unwanted**: always the contradicting decision with its date.
- **Assumptions / not covered** (`lp unit set --assumption`, `statements.json` `assumes` and
  `not_covered`): for each unit at least the loader (does it pass the right rows?), anything a
  caller enforces, concurrency/DB constraints, tenant isolation and time-zone conversion when
  relevant. A pure check is never a system-wide guarantee.
- **Open items**: one line each with what blocks the proof; an open full spec blocks the
  switch-over, say so.
- **Not run**: steps skipped because of `--through-step`, missing tools or caps.
- **Proof check**: the header says what Lean's axiom check found. Run `lp spec axioms --run <run>`
  after the last change to the Lean files, or the review calls the proofs unconfirmed.

## PR text
```
## What is proven
<per unit: full functional spec proven / open; statements proven N of M>
## What changed in behaviour
<intended differences = fixed bugs, each with the counterexample>
## Needs your decision
<copy of the "Needs your decision" counts with a link to review.md>
## Spec-layer diff
<list of statements with their back-translation, one line each>
## Open items
<list; "none" if none>
```
Never claim more than the statements say.
