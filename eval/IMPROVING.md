# The improvement loop

Goal: raise the accuracy rating by making the skill **better at its job**, not better at this
fixture. One iteration:

1. **Measure.** Run the eval (`run.py`, the profile you are working on) or start from the last
   run. Read `summary.md`, then `score.json` (`planted[*].how`, `bug_reports[*].verdict`,
   `detail`), then the transcript and the run's `review.md` for the items that lost points.
2. **Diagnose one cause.** Ask *why* the skill lost the points, in terms of the pipeline: did
   Agent 2 not get the source? Did it get it but not turn it into a card? Did matching pair the
   wrong cards? Did the property test's generator miss the boundary? Did classification put it
   in the wrong bucket? Did the main agent skip a step or a cap stop it?
3. **Change one thing, generally.** Fix the cause in the skill (SKILL.md, a reference, an agent
   prompt, `lp`). The change must make sense for any host codebase:
   - never name fixture functions, domain words or numbers (`leakcheck.py` enforces the
     obvious cases; you enforce the rest);
   - prefer mechanisms (a script check, a schema field, a guard) over more prose;
   - if a rule is new relative to `docs/spec.md`, record it in `docs/adr/`.
4. **Re-measure.** Same profile and units, `--runs 2` or more for anything you keep;
   `python3 eval/harness/compare.py <before> <after>` shows the deltas and `aggregate.py` the
   verdict. LLM runs are noisy: a change counts as an improvement when the mean rises by more
   than the noise (≈ 5 points on one run) or when the targeted planted item flips in every run
   without others getting worse; an item that flips between runs shows up as lower stability.
5. **Keep or revert.** Keep: commit the change together with `eval/history/<…>.json`
   (`run.py --record "<what changed>"`) and raise `eval/baseline.json` to the new mean, with
   its `harness_hash`, `components`, `stability` and `cost_usd` (the verdict compares against
   those). After a harness change, measure a new baseline before comparing anything.
   Revert otherwise, and note the failed idea in the history file's description so it isn't
   retried blindly.
6. **Log it** in the owner's vault (`Efforts/lean-proof-skill/log.md`) with the score delta.

Guards against fooling ourselves:
- The fixture's ground truth is never read by the skill, and never changed to make a run
  pass. A fixture change needs its own commit with a reason (a mistake in the ground truth).
- Add new fixtures over time (different domain, different planted issues) and keep at least
  one as a **hold-out** that is never used for diagnosis, only for confirming that a series of
  improvements generalises.
- Cost and owner review load are tracked next to the score. An improvement that doubles the
  cost or the review load is a trade-off to discuss with the owner, not an automatic win.
