from datetime import date

import delivery_daily_membership as study
import pytest


def test_prior_cancellations_and_effective_removal():
    day = date(2020, 3, 12)
    following = date(2020, 3, 13)
    prior = date(2020, 3, 11)
    events = {
        ("A", day, "add"): (prior, "add", ""),
        ("B", following, "remove"): (prior, "remove", ""),
        ("C", day, "add"): (prior, "cancel_add", ""),
        ("D", following, "remove"): (day, "remove", ""),
    }
    assert study.boundary(events, day, following) == {"A", "B"}
    assert study.boundary(events, day, None) == {"A"}


def test_no_alias_or_duplicate_count():
    ids = {"A": ("INE002A01018", "X", "EQ")}
    assert study.bind(["A"], ids) == {"INE002A01018"}
    with pytest.raises(ValueError):
        study.bind(["A", "INE002A01018"], ids)
    with pytest.raises(ValueError):
        study.bind(["B"], ids)


def test_missing_days_break_runs():
    assert study.longest([False, True, True, False, True]) == 2
    assert study.longest([False]) == 0


def test_conflicting_capture_quarantined():
    d = date(2026, 9, 30)
    x, y = "INE002A01018", "INE009A01021"
    row = dict.fromkeys(("pool", "native", "trial"), [x, y])
    report = study.summarize([row], [d], {}, {d: {x}}, {d: {y}})
    assert report["total"]["native_notice_absent_from_capture"] == 1
    assert report["total"]["native_supported"] == 0
    assert report["total"]["native_complete_days"] == 0
    assert report["longest_uncontested_capture_run"] == 0


def test_no_capture_is_unknown_not_conflict():
    d = date(2026, 9, 30)
    name = "INE002A01018"
    row = dict.fromkeys(("pool", "native", "trial"), [name])
    report = study.summarize([row], [d], {}, {}, {d: {name}})
    assert report["total"]["native_notice_absent_from_capture"] == 0
    assert report["total"]["native_supported"] == 1
