from datetime import date, timedelta

import delivery_peer_repeat as study
import pytest


def samples():
    return [
        {"day": str(date(2019, 12, 15) + timedelta(days=i)), "native": [], "trial": []}
        for i in range(65)
    ]


def test_unmeasurable_reverse_still_counts():
    rows = samples()
    for i in (0, 20, 41, 60):
        rows[i].update(native=["A"], trial=["B"])
    rows[20].update(native=["B"], trial=["A"])
    assert [r for r in study.tag(rows) if r] == [["repeat"], ["fresh"], ["repeat"]]


def test_strictly_earlier_exits_only():
    prior = [
        (str(date(2019, 1, 1) + timedelta(days=i)), "fresh", 1.0) for i in range(100)
    ]
    with pytest.raises(ValueError):
        study.rule(prior + prior, "2020-01-01", "fresh")
    assert study.rule(prior, "2020-01-01", "fresh")
    assert not study.rule(
        prior[:-1] + [("2020-01-01", "fresh", 10)], "2020-01-01", "fresh"
    )
    assert not study.rule(prior, "2020-01-01", "repeat")
    assert not study.rule(prior + [("2019-12-30", "fresh", -1)], "2020-01-01", "fresh")


def test_decisions_do_not_use_same_year_labels():
    earlier = [
        (str(date(2019, 1, 1) + timedelta(days=i)), "fresh", 1.0) for i in range(100)
    ]
    events = [
        (["decade", "2020"], "2020-02-07", [("fresh", 2, 3), ("repeat", 4, 5)], True)
    ]
    _, result = study.annual(events, earlier + [("2020-02-07", "fresh", -900)])
    assert result["grouped"]["gap_pp"] == 0.5
    assert result["pooled"]["gap_pp"] == 0


def test_partial_dates_never_in_primary_control():
    events = [(["decade", "2020"], "2020-03-05", [("fresh", 2, 3)], False)]
    _, result = study.score(events)
    assert "decade_fresh" not in result
    assert result["available_decade_fresh"]["dates"] == 1
