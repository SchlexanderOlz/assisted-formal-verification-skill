"""The owner's next steps after a run, open questions no source decides, answers stored as dated
decisions, and the one-sentence TL;DR below every back-translation (ADR-0001 rules 29-30)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest
from lpkit import nextsteps, review, sources
from lpkit.classify import classify
from lpkit.common import LpError

REPO = Path(__file__).resolve().parent.parent
LP = [sys.executable, str(REPO / "plugin" / "scripts" / "lp.py")]


def card(cid, then="x", full=False, **extra):
    ev = ([{"kind": "line", "file": "a.ts", "lines": "1-2"}] if cid.startswith("C")
          else [{"kind": "source", "path": "intent/d.md", "date": "2026-01-01", "quote": "q"}])
    return {"id": cid, "kind": "functional", "when": "w", "then": then, "evidence": ev,
            "confidence": {"level": "high", "reason": "r"}, "full_spec": full, **extra}


def test_an_unsourced_full_spec_difference_is_asked_once_as_a_question():
    cur = [card("C1", "the grid starts at the opening hour", full=True)]
    inten = [card("I1", "slots every 30 minutes", full=True, assumed=["the grid starts at midnight"])]
    m = {"relations": [{"current": "C1", "intended": "I1", "relation": "match"}],
         "full_spec_diffs": [
             {"aspect": "grid origin", "current": "from the opening hour", "intended": "from midnight", "source": None,
              "assumed": "The grid starts at midnight"},
             {"aspect": "slot length", "current": "30 min", "intended": "30 min", "source": "intent/d.md"}]}
    props = {"test_file": "t.ts", "seed": 1, "results": [{"card": "I1", "status": "pass"}]}
    res = classify("u", cur, inten, m, props)
    qs = [o for o in res if o.get("question")]
    assert len(qs) == 1 and qs[0]["outcome"] == "only_current" and qs[0]["owner_review"]  # asked even in focused mode
    assert qs[0]["question"] == {"aspect": "grid origin", "current": "from the opening hour", "intended": "from midnight"}
    assert qs[0]["cards"] == ["C1", "I1"] and qs[0]["frozen"]
    assert not [o for o in res if o.get("assumed")]  # the assumed item behind it is not asked a second time
    assert nextsteps.question_text(qs[0]) == ("grid origin. The code: from the opening hour. An independent reading of your "
                                              "sources: from midnight. No source decides: keep the code's way, or change it?")


def _run(tmp_path):
    rdir = tmp_path / ".lean-proof" / "runs" / "r1"
    (rdir / "units" / "fees").mkdir(parents=True)
    outcomes = [
        {"id": "O1", "unit": "fees", "outcome": "bug", "cards": ["I1"], "summary": "When late: half the price",
         "owner_review": True, "counterexample": {"minutes": 90}},
        {"id": "O2", "unit": "fees", "outcome": "only_current", "cards": ["C1", "I2"], "owner_review": True,
         "summary": "rounding: the code does this", "question": {"aspect": "rounding", "current": "rounds down",
                                                                 "intended": "rounds half up"}},
        {"id": "O3", "unit": "fees", "outcome": "both", "cards": ["C2", "I3"], "owner_review": False, "summary": "s"},
        {"id": "O4", "unit": "fees", "outcome": "only_current", "cards": ["C4"], "owner_review": False, "summary": "kept"},
    ]
    (rdir / "units" / "fees" / "outcomes.json").write_text(json.dumps(outcomes))
    statements = [
        {"name": "Spec.Billing.Fees.fee_bound", "kind": "property", "outcome": "O3", "proof": {"status": "proven",
         "axioms_ok": True}, "back_translation": {"text": "Long text.", "tldr": "The fee never exceeds the price."}},
        {"name": "Spec.Billing.Fees.fee_full_spec", "kind": "full_functional", "outcome": "O2",
         "proof": {"status": "proven", "axioms_ok": True},
         "back_translation": {"text": "For every valid price and time, the fee follows the table. Not covered: refunds.",
                              "tldr": "The fee follows the cancellation table for every valid booking."}}]
    run = {"schema_version": 1, "run_id": "r1", "through_step": 14, "review": "focused",
           "units": [{"name": "fees", "kind": "entry", "outcomes": outcomes, "statements": statements,
                      "source_conflicts": [{"note": "the FAQ says 24 h, the AGB 48 h", "sources": ["faq.md", "agb.md"]}],
                      "port": {"unexplained_differences": [{"input": {"minutes": 5}, "old": 1, "rust": 2}]}}],
           "open_items": [{"unit": "fees", "statement": "Spec.Billing.Fees.fee_mono", "attempts": 3,
                           "summary": "monotone in time"}],
           "metrics": {"outcome_counts": {"bug": 1, "only_current": 2, "both": 1}, "owner_review_load": {"fees": 5},
                       "kept_as_is": 1, "open_items": 1, "sorry_count": 0}}
    (rdir / "run.json").write_text(json.dumps(run))
    return rdir, run


def test_next_steps_put_bugs_first_then_questions_then_what_to_read(tmp_path):
    rdir, run = _run(tmp_path)
    nextsteps.add_item(rdir, "Merge the pull request.", "PR #7", "Review the diff and merge it.")
    plan = nextsteps.compute(run, rdir)
    whats = [s["what"] for s in plan["steps"]]
    assert whats == ["Fix 1 bug: the code contradicts what your sources say.",
                     "Answer 1 question: choices no source makes for you.",
                     "Correct 1 outdated source: two of your sources disagree.",
                     "Decide on 1 unproven statement.",
                     "Check 1 difference between the old code and the Rust port that nothing explains.",
                     "Read what the proofs guarantee: 1 sentence.",
                     "Merge the pull request."]
    assert plan["steps"][0]["items"] == ['`fees:O1` When late: half the price Counterexample: `{"minutes": 90}`.']
    assert plan["steps"][1]["items"][0].startswith("`fees:O2` rounding. The code: rounds down. An independent")
    # what to read: the full spec, in one sentence each, flagged when a question above touches it
    assert plan["steps"][5]["items"] == ["fees `fee_full_spec`: The fee follows the cancellation table for every valid "
                                         "booking. (depends on an item above)"]
    text = "\n".join(nextsteps.render(plan))
    assert text.startswith("## Your next steps\n\n1. **Fix 1 bug: the code contradicts what your sources say.** Where:")
    assert "7. **Merge the pull request.** Where: PR #7. Review the diff and merge it." in text
    assert "`fees:O1 keep` or `fees:O1 change: <what it should do>`" in text


def test_answers_become_dated_owner_decisions_that_later_runs_read(tmp_path):
    rdir, run = _run(tmp_path)
    root = tmp_path
    with pytest.raises(LpError, match="needs --text"):
        nextsteps.decision_add(root, rdir, "fees", "O2", "change")
    with pytest.raises(LpError, match="no outcome O9"):
        nextsteps.decision_add(root, rdir, "fees", "O9", "keep")
    keep = nextsteps.decision_add(root, rdir, "fees", "O2", "keep")
    change = nextsteps.decision_add(root, rdir, "fees", "O1", "change", "half the price from 2 hours before")
    k = (root / keep["decision"]).read_text()
    assert keep["decision"].startswith("verification/decisions/") and keep["decision"].endswith("-fees-rounding.md")
    assert k.startswith("---\ndate: ") and "decided_by: owner\nanswer: keep\nunit: fees\norigin: lean-proof run r1, fees O2" in k
    assert "Decision of the owner, " in k and ": For rounding, keep what the code does: rounds down" in k
    assert "## The question" in k
    assert "Change it: half the price from 2 hours before" in (root / change["decision"]).read_text()
    # the same title on the same day never overwrites an earlier decision
    again = nextsteps.decision_add(root, rdir, "fees", "O2", "keep", "still")
    assert again["decision"] != keep["decision"]
    # answered items leave the list; the recorded answers are named instead
    plan = nextsteps.compute(run, rdir)
    whats = [s["what"] for s in plan["steps"]]
    assert not any(w.startswith(("Fix", "Answer")) for w in whats)
    assert whats[0] == "2 answers recorded in `verification/decisions/`; the next run on these units applies them."
    assert plan["answer_hint"] is None
    # the next run's scan always offers them, given by the owner
    cand = sources.scan(root)[0]
    assert cand["path"] == "verification/decisions" and cand["kind"] == "owner decisions" and cand["files"] == 3
    assert cand["use"] == "always, --given-by owner"


def test_review_starts_with_the_next_steps_and_shows_questions_and_tldrs(tmp_path):
    rdir, _ = _run(tmp_path)
    text = review.render(rdir)
    assert text.index("## Your next steps") < text.index("## What is proven, in plain words") < text.index("## Needs your decision")
    assert "### Open questions — choices no source makes (1)" in text
    assert "- **fees** `O2` — rounding. The code: rounds down. An independent reading" in text
    assert "### Current behaviour, not confirmed as intended" not in text  # focused: no empty section
    assert ("For every valid price and time, the fee follows the table. Not covered: refunds.  \n"
            "  **TL;DR:** The fee follows the cancellation table for every valid booking.  \n  Proof: *proven*") in text
    assert "\n**TL;DR:** The fee never exceeds the price.\n" in text  # per-unit details
    for heading in ("## Needs your decision", "## Per unit", "## Metrics"):
        assert heading in text


def test_lp_next_and_decision_commands(tmp_path):
    rdir, _ = _run(tmp_path)
    (tmp_path / ".lean-proof" / "current").write_text("r1\n")

    def lp(*args):
        out = subprocess.run(LP + ["--root", str(tmp_path), *args], capture_output=True, text=True)
        assert out.returncode == 0, out.stdout + out.stderr
        return out.stdout

    assert "Merge it." in lp("next", "add", "--what", "Merge it.")
    assert "Fix 1 bug" in lp("next", "list")
    rec = json.loads(lp("decision", "add", "--unit", "fees", "--outcome", "O2", "--answer", "keep"))
    assert json.loads(lp("decision", "list")) == [rec["decision"]]
    printed = lp("review")
    assert printed.startswith("wrote .lean-proof/runs/r1/review.md\n\n## Your next steps")
    assert "Answer 1 question" not in printed


def test_after_the_switch_over_a_bug_is_checked_not_fixed(tmp_path):
    rdir, run = _run(tmp_path)
    run["units"][0]["switch_over"] = {"done": True, "details": "host calls the Rust core"}
    plan = nextsteps.compute(run, rdir)
    first = plan["steps"][0]
    assert first["what"] == ("Check 1 bug fix: the code contradicted your sources, and now runs the proven Rust core, "
                             "which does what they say.")
    assert first["items"][0].startswith("`fees:O1` When late: half the price")
    assert not any(s["what"].startswith("Fix") for s in plan["steps"])
    # "keep" on a bug: the sourced rule does not apply, the old behaviour was intended
    rec = nextsteps.decision_add(tmp_path, rdir, "fees", "O1", "keep")
    text = (tmp_path / rec["decision"]).read_text()
    assert ('The rule “When late: half the price” does not apply here; what the code did before is intended, '
            'e.g. {"minutes": 90}.') in text


def test_a_question_of_the_runs_own_is_answered_with_a_rule(tmp_path):
    rdir, run = _run(tmp_path)
    with pytest.raises(LpError, match="give it as --text"):
        nextsteps.decision_add(tmp_path, rdir, "fees", None, None)
    rec = nextsteps.decision_add(tmp_path, rdir, "fees", None, None, "The fee is based on the list price.")
    text = (tmp_path / rec["decision"]).read_text()
    assert "answer: rule" in text and "origin: lean-proof run r1, fees, a question of the run" in text
    assert ": The fee is based on the list price." in text and "## The question" not in text
    plan = nextsteps.compute(run, rdir)
    assert "`fees`: The fee is based on the list price." in plan["steps"][2]["items"]


def test_a_bug_without_a_frozen_statement_is_not_called_proven(tmp_path):
    rdir, run = _run(tmp_path)
    run["units"][0]["statements"] = []
    how = nextsteps.compute(run, rdir)["steps"][0]["how"]
    assert "frozen statement" not in how and how.startswith("Fix the code so it does what the source says")
