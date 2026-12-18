from collections import Counter
from types import SimpleNamespace

import delivery_peer_attribution as audit
import pytest


def test_peer_tag_changes_after_open_and_expires_at_next_review():
    tags = {}
    factory = audit.capture(tags)
    decide = factory(
        lambda day, book, weights: weights,
        [["A", "B"]] * 2,
        {1: 0, 2: 1},
        {1: ("rally",), 2: ("sideways",)},
        {"A": "tech", "B": "tech"},
        {},
        Counter(),
    )
    for day in [1, 2]:
        decide(day, {"B": 1}, {"A": 0.1})
    assert tags == {1: {"B": "retained", "A": "displaced"}, 2: {}}


def test_partial_exit_and_overnight_are_separate():
    raw = {
        s: SimpleNamespace(
            date_to_idx={1: 0}, bars=[SimpleNamespace(open=10, volume=50)]
        )
        for s in "AB"
    }
    trades = [
        (1, "OPEN", "A", "SELL", 2, 10, 1, 0),
        (1, "OPEN", "B", "BUY", 1, 10, 2, 0),
    ]
    row = audit.partition(
        {"A": ("A", 5, 45)},
        trades,
        {"A": 8, "B": 11},
        raw,
        1,
        {"A": "retained", "B": "displaced"},
    )
    assert row == {
        "overnight": 5,
        "fees": -3,
        "retained": -6,
        "retained_capital": 30,
        "displaced": 1,
        "displaced_capital": 10,
    }


def test_unquoted_transfer_cannot_count_as_daytime():
    assert audit.partition(
        {"B": ("A", 2, 50)}, [], {"B": 30}, {}, 1, {"B": "retained"}
    ) == {"unresolved": 10}


def test_summary_excludes_peak_day():
    days = [audit.START, audit.END]
    rows = [Counter(other=20), Counter(retained=-5, fees=-1, retained_capital=60)]
    result = audit.summarize(days, [100, 120, 114], rows)
    assert result["net_pct"] == pytest.approx(-5)
    assert result["average_open_value_pct_prior_nav"]["retained"] == 50
    with pytest.raises(ValueError, match="mismatch"):
        audit.summarize(days, [100, 120, 115], rows)
