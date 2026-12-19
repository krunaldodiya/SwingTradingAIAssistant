from collections import Counter
from datetime import date, timedelta

import delivery_setup_comparison as study
import pytest


def sample(preferred, ret, held=False):
    return {
        "break": ["compressed" if preferred else "other_break", True],
        "0": [held, "measured" if ret is not None else "capacity", ret, -4],
    }


def test_comparison_pairs_before_aggregation():
    row = {"x": sample(True, 1), "y": sample(False, 2), "z": sample(True, None, True)}
    counts = Counter()
    assert study.matched(row, "compression", 0, None, counts) is None
    assert counts["preferred_capacity"] == counts["excluded_incomplete_evenings"] == 1
    assert study.matched(row, "compression", 0, False, counts) == [[(2, -4)], [(1, -4)]]
    assert study.matched(row, "turnover", 0, None, counts) is None
    assert study.group(sample(False, 2), "turnover") is None
    with pytest.raises(ValueError):
        study.group(sample(False, 2), "other")


def test_busy_evenings_and_advantage_use_equal_weights():
    rows = [(0, [[(0, -5)], [(4, -1)] * 5]), (1, [[(0, None)], [(-2, -10)]])]
    r = study.summary(rows)
    assert r["gap_pp"] == 1
    assert r["preferred"]["win_pct"] == 50
    assert r["preferred"]["mean_adverse_pct"] == -1
    assert r["comparison"]["adverse_known_evenings"] == 1


def test_cross_year_outcomes_excluded_from_split_and_2021_sensitivity():
    data = [
        (
            str(date(2020, 12, 31) + timedelta(days=i)),
            {"x": sample(True, 1), "y": sample(False, -1)},
        )
        for i in range(22)
    ]
    metrics = study.compare(data, "compression", 0)["metrics"]
    assert metrics["decade"]["evenings"] == 1
    assert sum(n for n, _ in metrics["offsets"]) == 1
    for k in ("early", "late", "excluding_2021"):
        assert metrics[k]["evenings"] == 0
    with pytest.raises(ValueError):
        study.compare(data[::-1], "compression", 0)


def test_partial_2026_stands_alone():
    data = [
        (
            str(date(2026, 1, 1) + timedelta(days=i)),
            {"x": sample(True, 1), "y": sample(False, -1)},
        )
        for i in range(22)
    ]
    result = study.compare(data, "compression", 0)
    assert result["metrics"]["decade"]["evenings"] == 0
    assert result["partial_2026"]["summary"]["gap_pp"] == 2


def test_conditional_sizes_preserve_evening_weights_and_ignore_flat():
    samples = [[(3, None)] * 4, [(9, None), (-2, None), (0, None)]]
    assert study.conditional_mean(samples, True) == pytest.approx(4.5)
    assert study.conditional_mean(samples, False) == -2
    assert study.conditional_mean(samples[:1], False) is None
