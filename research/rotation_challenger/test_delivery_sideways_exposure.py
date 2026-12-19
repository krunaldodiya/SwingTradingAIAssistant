from collections import Counter
from datetime import date, timedelta

import delivery_sideways_exposure as study
import pytest


def test_only_sideways_through_close():
    rows = [
        [str(date(2016, 1, 1) + timedelta(days=i)), 100, 0, 0, "sideways"]
        for i in range(255)
    ]
    rows[250][1] = 110
    rows[252][4] = "bear"
    rows[253][4] = "rally"
    account = {"daily": rows, "capital": 100}
    assert list(study.eligibility(account).values())[250:] == [
        False,
        True,
        False,
        False,
        True,
    ]
    rows[-1][1] = 50
    assert list(study.eligibility(account).values())[251]


def test_restore_only_eligible_slots():
    stats = Counter()

    def apply(x, yes):
        return study.selective(x, yes, stats, study.base.full_target)

    assert apply({"a": 0.05}, False) == {"a": 0.05}
    assert apply({"a": 0.05}, True) == {"a": 0.1}
    assert apply({"a": 0.1}, True) == {"a": 0.1}
    assert apply({}, True) == {}
    assert stats == {"changed": 1, "reviews": 4, "eligible": 3}
    with pytest.raises(ValueError):
        apply({"a": 0.04}, True)
