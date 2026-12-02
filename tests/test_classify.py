"""The outcome table of spec §6 as implemented by `lp classify`."""
from lpkit.classify import classify


def card(cid, then="x", full=False):
    ev = [{"kind": "line", "file": "a.ts", "lines": "1-2"}] if cid.startswith("C") else [{"kind": "source", "path": "intent/d.md", "date": "2026-01-01", "quote": "q"}]
    return {"id": cid, "kind": "functional", "when": "w", "then": then, "evidence": ev, "confidence": {"level": "high", "reason": "r"}, "full_spec": full}


def outcomes(matching, props=None, cur=("C1", "C2"), inten=("I1", "I2")):
    res = classify("u", [card(c) for c in cur], [card(i) for i in inten], matching, props)
    return {tuple(sorted(o["cards"])): o["outcome"] for o in res}, res


def props(**status):
    out = []
    for cid, st in status.items():
        r = {"card": cid, "status": st}
        if st == "fail":
            r["counterexample"] = {"x": 1}
            r["host_replay"] = {"function": "f", "args": [1]}
        out.append(r)
    return {"test_file": "t.ts", "seed": 1, "results": out}


def test_match_is_both_and_unrelated_current_is_only_current():
    got, _ = outcomes({"relations": [{"current": "C1", "intended": "I1", "relation": "match"}], "intended_checks": [{"card": "I2", "testable": True}]}, props(I1="pass", I2="pass"))
    assert got[("C1", "I1")] == "both"
    assert got[("C2",)] == "only_current"
    assert got[("I2",)] == "candidate"


def test_intended_only_order_unwanted_before_bug():
    m = {"relations": [], "intended_checks": [
        {"card": "I1", "testable": True, "contradicts": {"path": "intent/vault/d.md", "date": "2026-03-01", "quote": "q"}},
        {"card": "I2", "testable": True},
    ]}
    got, res = outcomes(m, props(I1="fail", I2="fail"), cur=())
    assert got[("I1",)] == "unwanted"  # (a) wins over (b) even with a counterexample
    assert got[("I2",)] == "bug"
    bug = next(o for o in res if o["outcome"] == "bug")
    assert bug["host_replay"] == {"function": "f", "args": [1]}
    assert bug["frozen"] and bug["owner_review"]


def test_untestable_is_unknown_and_missing_props_is_pending():
    m = {"relations": [], "intended_checks": [{"card": "I1", "testable": False, "reason": "caller checks"}, {"card": "I2", "testable": True}]}
    got, _ = outcomes(m, None, cur=())
    assert got[("I1",)] == "unknown"
    assert got[("I2",)] == "pending"


def test_gaps_and_stronger_intended_violated_is_bug():
    m = {"relations": [
        {"current": "C1", "intended": "I1", "relation": "current_stronger"},
        {"current": "C2", "intended": "I2", "relation": "intended_stronger"},
    ]}
    got, res = outcomes(m, props(I1="pass", I2="fail"))
    assert got[("C1", "I1")] == "gap"
    assert got[("C2", "I2")] == "bug"
    gap = next(o for o in res if o["outcome"] == "gap")
    assert gap["prove"] == "I1"  # the weaker card is proven


def test_superseded_current_card_is_not_frozen():
    m = {"relations": [], "superseded": [{"card": "C1", "by": "I1", "reason": "encodes the bug"}], "intended_checks": [{"card": "I1", "testable": True}]}
    got, res = outcomes(m, props(I1="fail"), cur=("C1",), inten=("I1",))
    assert got[("C1",)] == "superseded"
    assert not next(o for o in res if o["outcome"] == "superseded")["frozen"]


def test_agreed_card_violated_is_bug():
    got, _ = outcomes({"relations": [{"current": "C1", "intended": "I1", "relation": "match"}]}, props(I1="fail"), cur=("C1",), inten=("I1",))
    assert got[("C1", "I1")] == "bug"


def low(c):
    c = dict(c)
    c["confidence"] = {"level": "low", "reason": "derived from the function's purpose"}
    return c


def test_inferred_intent_never_makes_a_bug():
    """ADR-0001 rule 14: without a source a failing intended card goes to the owner, not bug!."""
    cur = [card("C1"), card("C2"), card("C3")]
    inten = [low(card("I1")), low(card("I2")), low(card("I3")), card("I4")]
    m = {"relations": [
        {"current": "C1", "intended": "I1", "relation": "match"},
        {"current": "C2", "intended": "I2", "relation": "intended_stronger"},
    ], "intended_checks": [{"card": "I3", "testable": True}, {"card": "I4", "testable": True}]}
    res = classify("u", cur, inten, m, props(I1="fail", I2="fail", I3="fail", I4="fail"))
    got = {tuple(sorted(o["cards"])): o for o in res}
    assert got[("C1", "I1")]["outcome"] == "unknown"
    assert got[("C2", "I2")]["outcome"] == "gap" and got[("C2", "I2")]["prove"] == "C2"
    assert got[("I3",)]["outcome"] == "unknown"
    assert got[("I3",)]["counterexample"] == {"x": 1}  # the owner still sees the difference
    assert got[("I4",)]["outcome"] == "bug"  # same failure with a source stays bug!
    assert not got[("I3",)]["frozen"] and got[("I3",)]["inferred"]
    assert not got[("I3",)]["owner_review"]  # focused (default): unsourced, so listed, not asked
    careful = {tuple(sorted(o["cards"])): o for o in classify("u", cur, inten, m, props(I1="fail", I2="fail", I3="fail", I4="fail"), "careful")}
    assert careful[("I3",)]["owner_review"] and careful[("C1", "I1")]["owner_review"]


def test_assumed_parts_of_holding_cards_go_to_the_owner():
    """ADR-0001 rule 19: what Agent 2 filled in without a source is never sourced agreement."""
    def assumed(c, *items):
        return {**c, "assumed": list(items)}
    cur = [card("C1"), card("C2")]
    inten = [assumed(card("I1"), "odd prices round half up"),             # matched, holds
             assumed(card("I2", full=True), "Odd prices round half up ", "no cap"),  # failing full spec
             assumed(card("I3"), "results sorted by start")]              # intended only, holds
    m = {"relations": [{"current": "C1", "intended": "I1", "relation": "match"},
                       {"current": "C2", "intended": "I2", "relation": "intended_stronger"}],
         "intended_checks": [{"card": "I3", "testable": True}]}
    res = classify("u", cur, inten, m, props(I1="pass", I2="fail", I3="pass"), "careful")
    kinds = sorted((o["outcome"], o.get("assumed", "")) for o in res)
    assert ("both", "") in kinds and ("bug", "") in kinds and ("candidate", "") in kinds
    oc = [o for o in res if o.get("assumed")]
    assert [(o["outcome"], o["cards"], o["assumed"]) for o in oc] == [
        ("only_current", ["C1", "I1"], "odd prices round half up"),
        ("only_current", ["I3"], "results sorted by start")]
    assert all(o["owner_review"] and o["frozen"] for o in oc)
    assert oc[0]["summary"] == "When w: odd prices round half up"
    bug = next(o for o in res if o["outcome"] == "bug")
    assert "assumed without a source: Odd prices round half up; no cap" in bug["note"]  # failing card: no claim about the host


def test_focused_mode_asks_only_where_a_source_and_the_code_disagree():
    """ADR-0001 rule 21: same outcomes in both modes; only who has to look differs."""
    cur = [card("C1"), card("C2"), card("C3")]
    inten = [card("I1"), card("I2"), card("I3"), card("I4"), {**card("I5"), "assumed": ["ties keep input order"]}]
    m = {"relations": [{"current": "C2", "intended": "I2", "relation": "current_stronger"},
                       {"current": "C3", "intended": "I5", "relation": "match"}],
         "intended_checks": [{"card": "I1", "testable": True}, {"card": "I3", "testable": False, "reason": "caller checks"},
                             {"card": "I4", "testable": True, "contradicts": {"path": "d.md", "date": "2026-03-01", "quote": "q"}}]}
    pr = props(I1="fail", I2="pass", I5="pass")
    focused = {(o["outcome"], o.get("assumed", "")): o["owner_review"] for o in classify("u", cur, inten, m, pr)}
    careful = {(o["outcome"], o.get("assumed", "")): o["owner_review"] for o in classify("u", cur, inten, m, pr, "careful")}
    assert focused.keys() == careful.keys()  # classification does not depend on the mode
    assert focused == {("bug", ""): True, ("unknown", ""): True, ("only_current", ""): False, ("gap", ""): False,
                       ("unwanted", ""): False, ("both", ""): False, ("only_current", "ties keep input order"): False}
    assert careful == {**focused, ("only_current", ""): True, ("gap", ""): True, ("unwanted", ""): True,
                       ("only_current", "ties keep input order"): True}


def test_the_kept_part_of_a_superseded_card_stays_visible():
    """ADR-0001 rule 22."""
    m = {"relations": [], "superseded": [
        {"card": "C1", "by": "I1", "reason": "its range includes the flagged point", "keeps": "when 2 <= x < 9: odd values round half up"},
        {"card": "C2", "by": "I1", "reason": "wholly wrong"}]}
    res = classify("u", [card("C1"), card("C2")], [], m, None, "careful")
    got = [(o["outcome"], o["cards"], o["summary"]) for o in res]
    assert ("superseded", ["C1"], "When w: x") in got and ("superseded", ["C2"], "When w: x") in got
    kept = [o for o in res if o.get("kept_from")]
    assert [(o["outcome"], o["summary"], o["owner_review"]) for o in kept] == [
        ("only_current", "when 2 <= x < 9: odd values round half up", True)]
    assert not classify("u", [card("C1"), card("C2")], [], m, None)[1]["owner_review"]  # focused: kept, listed


def test_review_groups_merge_bugs_with_the_same_counterexample():
    from lpkit.metrics import review_groups
    os_ = [
        {"id": "O1", "outcome": "bug", "owner_review": True, "counterexample": {"x": 1, "y": 2}},
        {"id": "O2", "outcome": "bug", "owner_review": True, "counterexample": {"y": 2, "x": 1}},
        {"id": "O3", "outcome": "bug", "owner_review": True, "counterexample": {"x": 3}},
        {"id": "O4", "outcome": "unknown", "owner_review": True, "counterexample": {"x": 3}},
        {"id": "O5", "outcome": "both", "owner_review": False},
    ]
    assert [[o["id"] for o in g] for g in review_groups(os_)] == [["O1", "O2"], ["O3"], ["O4"]]


def test_source_conflicts_are_merged_per_set_of_sources():
    from lpkit.runs import merge_conflicts
    agent2 = [{"sources": ["code/src/fees.ts (docstring)", "intent/vault/decisions/2026-03-01-x.md"], "note": "a2"}]
    mine = [
        {"sources": ["src/fees.ts (docstring of f)", "vault/decisions/2026-03-01-x.md"], "note": "dup"},
        {"sources": ["docs/faq.md (undated): 'quote'", "site/page.html", "vault/decisions/2026-01-20-y.md"], "note": "other"},
        {"note": "no sources at all"},
    ]
    got = merge_conflicts(agent2, mine)
    assert [c["note"] for c in got] == ["a2", "other", "no sources at all"]


def test_html_escapes_in_agent_answers_are_undone():
    from lpkit.common import unescape_html
    doc = {"cards": [{"then": "x &gt;= 1 &amp;&amp; y &lt; 2", "lean": "a &amp;gt; b", "n": 3}]}
    clean, n = unescape_html(doc)
    assert clean["cards"][0]["then"] == "x >= 1 && y < 2"
    assert clean["cards"][0]["lean"] == "a > b"
    assert n == 2 and clean["cards"][0]["n"] == 3


def test_review_shows_what_is_proven_near_the_top():
    from lpkit.review import proven_section
    units = [{"name": "u", "outcomes": [{"id": "O1", "outcome": "bug", "owner_review": True},
                                        {"id": "O2", "outcome": "both", "owner_review": False}], "statements": [
        {"name": "Spec.U.narrow", "kind": "property", "proof": {"status": "open"}, "assumes": ["valid ranges"], "outcome": "O1",
         "back_translation": {"text": "Exactly 24 h before: free."}, "not_covered": ["parsing"]},
        {"name": "Spec.U.full", "kind": "full_functional", "proof": {"status": "proven"}, "assumes": ["valid ranges"], "outcome": "O2",
         "back_translation": {"text": "Every valid input: the fee table."}}]}]
    out = "\n".join(proven_section(units, 14))
    assert out.index("**Full spec:** Every valid input") < out.index("Exactly 24 h")  # full spec first
    assert "Proof: *proven*. Content: code and sources agree (O2). `full`" in out
    assert "Proof: *NOT proven (open item)*. Content: **needs your review** (fixes a bug! the sources show, O1)" in out
    assert "Not covered: parsing" in out
    assert out.count("valid ranges") == 1
    assert "nothing is proven yet" in "\n".join(proven_section([{"name": "u", "statements": []}], 6))
