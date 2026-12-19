import delivery_between_reports as study
import pytest

A = "INE002A01018"


def test_endpoints_are_not_carried_forward():
    reports = {"b": {A}, "e": set(), "f": {A}}
    dates = sorted(reports)
    assert study.evidence("a", A, dates, reports) == ("outside", None, None)
    assert study.evidence("c", A, dates, reports) == ("left_only", "b", "e")
    assert study.evidence("e", A, dates, reports) == ("same_missing", "e", "e")
    assert study.evidence("g", A, dates, reports) == ("outside", None, None)


def test_intramonth_round_trip_uses_preceding_decision():
    rows = [{"date": day, "orders": [], "book": []} for day in "abcde"]
    rows[2]["orders"] = [["0", A, "X", 2]]
    rows[2]["book"] = [["0", A, "X", 2]]
    rows[3]["orders"] = [["0", A, "X", -2]]
    counts, gaps = study.summarize(rows, {}, {"a": set(), "e": set()})
    assert counts == {"neither": 1}
    assert gaps == [("b", "c", A, "neither", "a", "e", False, False)]
    rows[1]["book"] = [["5", "Z", "X", 1]]
    assert study.summarize(rows, {}, {"a": set(), "e": {A}})[1][0][-2:] == (True, False)


def test_reject_buy_without_prior_close():
    with pytest.raises(ValueError, match="missing decision"):
        study.summarize([{"date": "a", "orders": [["5", A, "X", 1]]}], {}, {})
