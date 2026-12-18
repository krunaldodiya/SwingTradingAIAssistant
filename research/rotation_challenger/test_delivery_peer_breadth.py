from collections import Counter

import delivery_peer_breadth as study
import pytest


def test_preceding_breadth_and_equal_day_weight():
    rows = [
        Counter(),
        Counter(day_single=1, day_value_single=100, day_four=-1, day_value_four=100),
        Counter(day_one=0, day_value_two=1000, day_three=20, day_value_three=1000),
        Counter(day_value_two=1, day_value_three=1),
    ]
    result = study.breakdown(range(4), rows, {0: 49, 1: 15, 2: 50, 3: 0}, 0, 4)
    assert result["skipped"] == {"no_prior": 1}
    assert result["groups"]["thin"]["difference_bps"] == 0
    assert result["groups"]["broad"]["n"] == 1
    assert result == study.breakdown(range(4), rows, {0: 49, 1: 15, 2: 50, 3: 90}, 0, 4)


def test_no_overlap_is_excluded():
    row = Counter(day_value_four=1)
    assert study.pair(row) is None
    row["day_single"] = 1
    with pytest.raises(ValueError, match="inconsistent"):
        study.pair(row)
