from collections import Counter
from types import SimpleNamespace

from delivery_missing_marks import coverage, tally


def test_verified_close_does_not_automatically_validate_conversion_window():
    inputs = [{} for _ in range(10)]
    series = {"A": SimpleNamespace(date_to_idx={i: i for i in range(60)})}
    inputs[3][60] = {"A": 90}
    inputs[9][60] = {"A": 91}
    assert coverage("A", series, range(61), inputs) == "unverified"
    inputs[9][60] = {"A": 90}
    assert coverage("A", series, range(61), inputs) == "verified_marks"
    inputs[6][30] = {"B": "A"}
    assert coverage("A", series, range(61), inputs) == "conversion_window"
    assert 60 not in series["A"].date_to_idx


def test_two_holdings_one_evening_not_double_counted():
    stats = Counter()
    tally(
        {"B": 1, "A": 2},
        {"C", "D"},
        str,
        Counter(held_only=2, unknown=2),
        {"C": ("missing", "verified_marks"), "D": ("missing", "unverified")},
        stats,
    )
    assert stats["other_requests"] == 2 and stats["other_days"] == 1
    assert stats["verified_requests"] == 0
