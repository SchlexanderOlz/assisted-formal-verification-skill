# Step 14: review document and PR text

`lp assemble` + `lp review` render `review.md` from the run files. It opens with **Your next
steps** (ADR-0001 rule 29): one numbered list of what the owner does now, most important first
(bugs, questions, outdated sources, unproven statements, unexplained differences, the
one-sentence summaries of what is proven to read, then your own items from `lp next add`), and
how to answer. `lp review` prints the same list; your final message ends with it, word for word.
Put your own text into `<run dir>/summary.md`; `lp review` places it below "What is proven", so
re-rendering never loses it. A good summary has, in plain words: each finding with one concrete example, what the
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
- **TL;DR**: every back-translation has its one-sentence TL;DR below it (statements.json
  `back_translation.tldr`, the back-translator's own words). The owner reads these first.
- **Open questions**: an aspect no source decides is asked as a question; the owner answers
  `<unit>:<id> keep` or `<unit>:<id> change: …`, and you record it with `lp decision add`
  (SKILL.md, `--answer`). Write the question in the owner's words: the aspect, what the code
  does, what the other reading assumed. Fix the wording in `matching.json` if needed.
- **Your own steps**: whatever the owner has to do that `lp` can't see goes in with
  `lp next add` before `lp review`: the pull request to review and merge (with its link), the
  CI check to make required, a secret or toolchain to set up.

## PR text
```
## Your next steps
<the numbered list from `lp review`, word for word, with the answer line>
## What is proven
<per section and unit: full functional spec proven / open; statements proven N of M;
 link to verification/PROOFS.md>
## What changed in behaviour
<intended differences = fixed bugs, each with the counterexample>
## Spec-layer diff
<one line per new or changed statement: its TL;DR; files moved into a section by
 `lp spec move` listed once, as a rename>
## Open items
<list; "none" if none>
```
Never claim more than the statements say.
