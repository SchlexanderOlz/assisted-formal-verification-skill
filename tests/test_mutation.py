import json

import pytest
from lpkit.common import LpError
from lpkit.mutation import score


def report(tmp_path, statuses):
    mutants = [{"id": str(i), "mutatorName": "EqualityOperator", "replacement": "<=", "status": st, "location": {"start": {"line": line, "column": 1}, "end": {"line": line, "column": 5}}} for i, (line, st) in enumerate(statuses)]
    p = tmp_path / "mutation.json"
    p.write_text(json.dumps({"schemaVersion": "2", "files": {"src/x.ts": {"language": "typescript", "source": "", "mutants": mutants}}}))
    return p


def test_score_per_range_with_equivalents(tmp_path):
    p = report(tmp_path, [(5, "Killed"), (6, "Killed"), (7, "Survived"), (8, "NoCoverage"), (9, "Timeout"), (30, "Survived")])
    res = score(tmp_path, p, "src/x.ts", "1-20", {"3": "dead branch, unreachable for valid inputs"})
    # detected: 0,1,4 = 3 ; undetected: 2 (3 is equivalent) ; mutant on line 30 is outside the range
    assert res["score"] == 0.75
    assert not res["passes"]
    assert [s["id"] for s in res["survivors"]] == ["2"]


def test_unknown_equivalent_id_is_an_error(tmp_path):
    p = report(tmp_path, [(5, "Killed")])
    with pytest.raises(LpError):
        score(tmp_path, p, "src/x.ts", "1-20", {"99": "?"})
