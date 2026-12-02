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
