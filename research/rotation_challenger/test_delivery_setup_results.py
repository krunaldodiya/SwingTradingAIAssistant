import json

import delivery_setup_results as results
import pytest


def test_match_both_shortlist_identity_and_dates_without_terminal_plan():
    data = [("a", {"x": {}, "y": {}}), ("b", {})]
    case = {"session": "a", "shortlist": ["y", "x"]}
    records = {"daily": [["a"], ["b"]], "cases": [{"case": case}]}
    results.verify_shortlists(data, records)
    with pytest.raises(ValueError, match="calendar"):
        results.verify_shortlists(data[::-1], records)
    for names in (["x", "z"], ["x", "x", "y"]):
        case["shortlist"] = names
        with pytest.raises(ValueError, match="shortlist"):
            results.verify_shortlists(data, records)


def test_coverage_never_treats_missing_history_as_an_ordinary_day():
    row = {
        "x": {
            "break": None,
            "retrospective_industry_proxy": False,
            "0": [None],
            "25": [False],
        }
    }
    data = [(f"2025-12-{i:02d}", row) for i in range(1, 23)]
    data.append(("2026-01-01", row))
    assert results.coverage(data) == {
        "evenings": 1,
        "appearances": 1,
        "unclassified": 1,
        "unknown_ownership_0": 1,
    }


def test_saved_comparison_totals_and_identity():

    doc = json.loads(results.OUTPUT.read_bytes())
    assert doc["runner"] == results.checksum(results.Path(results.__file__))
    assert doc["comparison"] == results.checksum(results.Path(results.study.__file__))
    assert doc["panel"] == results.PIN == results.checksum(results.panel.OUTPUT)
    assert doc["plans"] == results.amended.PIN
    assert len(doc["results"]) == 18
    for row in doc["results"]:
        metrics = row["metrics"]
        d = metrics["decade"]
        assert sum(n for n, gap in metrics["offsets"]) == d["evenings"]
        if d["evenings"]:
            assert d["preferred"]["net_pct"] - d["comparison"][
                "net_pct"
            ] == pytest.approx(d["gap_pp"])
