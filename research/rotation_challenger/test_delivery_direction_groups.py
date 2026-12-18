from collections import Counter
from types import SimpleNamespace

import delivery_direction_groups as trial
import pytest


def series(up, flat=False):
    prices = [100]
    for i in range(60):
        step = 1 if i < up else (0 if flat else -1)
        prices.append(prices[-1] + step)
    return SimpleNamespace(
        date_to_idx={i: i for i in range(61)},
        bars=[SimpleNamespace(session=i, close=p) for i, p in enumerate(prices)],
    )


def test_threshold_prefix_missing_and_ambiguity():
    values = {
        "A": series(60),
        "B": series(42),
        "C": series(41),
        "D": series(60),
        "E": series(60),
    }
    calendar = list(range(62))
    counts = Counter()
    first = trial.groups("ABCDEF", values, calendar, 60, {50: {"D"}}, counts)
    assert first["B"] == first["A"] == first["E"]
    assert first["C"] != first["A"]
    assert first["D"] == "solo:D" and first["F"] == "solo:F"
    assert counts["grouped_three_plus"] == 3
    for data in values.values():
        data.bars.append(SimpleNamespace(session=61, close=1))
        data.date_to_idx[61] = 61
    assert (
        trial.groups("ABCDEF", values, calendar, 60, {50: {"D"}, 61: {"B"}}, Counter())
        == first
    )


def test_flat_days_are_not_direction_matches_and_short_history_is_separate():
    values = {"A": series(41, True), "B": series(41, True)}
    groups = trial.groups("AB", values, list(range(61)), 60, {}, Counter())
    assert groups["A"] != groups["B"]
    assert trial.groups("AB", values, list(range(61)), 59, {}, Counter()) == {
        "A": "solo:A",
        "B": "solo:B",
    }


def test_reviews_require_each_scheduled_date_in_phase_order():

    days = list(range(9))
    phases = (0, 5, 10, 15)
    schedule = {d: phases[d % 4] for d in days}
    expected = [0, 4, 8, 1, 5, 2, 6, 3, 7]
    trial.verify_reviews(days, schedule, phases, expected)
    for bad in [days, expected[:-1], expected[:-1] + [3]]:
        with pytest.raises(ValueError, match="review mismatch"):
            trial.verify_reviews(days, schedule, phases, bad)
