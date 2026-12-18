from datetime import date, timedelta

import pytest
from delivery_episode_rank import score


def test_exit_on_decision_date_not_yet_known():
    d = date(2025, 1, 1)
    history = [
        (d - timedelta(days=i + 3), d - timedelta(days=2), "first_five", 0)
        for i in range(100)
    ]
    delayed = (d - timedelta(days=3), d, "first_five", 1)
    rows = [*history, delayed, (d, d + timedelta(days=2), "first_five", 1)]
    result = score(rows)["all"]
    assert result["n"] == 1 and result["rank_expected"] == 0
    assert result["rank_brier"] == 1
    later = score(
        [*rows, (d + timedelta(days=1), d + timedelta(days=5), "first_five", 0)]
    )["all"]
    assert later["rank_expected"] == pytest.approx(1 / 202)


def test_minimum_distinct_evenings():
    d = date(2025, 1, 1)
    rows = [(d - timedelta(days=4), d - timedelta(days=1), "remaining", 0)] * 110
    assert score([*rows, (d, d + timedelta(days=1), "remaining", 1)]) == {}
    with pytest.raises(ValueError, match="invalid episode"):
        score([(d, d, "remaining", 0)])
