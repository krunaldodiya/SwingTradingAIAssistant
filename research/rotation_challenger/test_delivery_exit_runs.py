from types import SimpleNamespace

import pytest
from delivery_exit_runs import audit, summarize


def test_consecutive_requests_and_interruption():
    missing = ("unfilled", "no_open")
    exact = ("exact", None)
    result = summarize(
        [
            {"A": missing, "B": missing},
            {"A": ("different", "volume_clip")},
            {"A": exact, "B": missing},
            {"A": exact, "B": missing},
        ]
    )
    assert result["longest"] == 3
    assert result["first_unfilled"] == 3
    assert result["retry_unfilled_no_open"] == 1
    assert result["retry_different_volume_clip"] == 1
    assert result["first_exact"] == result["retry_exact"] == 1
    assert result["interrupted"] == result["open_at_end"] == 1


def book(qty):
    return [
        {
            "sleeve": i,
            "book": {"A": qty} if i == 0 and qty else {},
            "pending": ({"A": qty} if i == 0 and qty else {}, {}),
        }
        for i in (0, 5, 10, 15)
    ]


def test_partial_then_full_reconciles_to_book():
    history = {1: book(5), 2: book(5), 3: book(3), 4: book(0)}
    account = {
        "budget": SimpleNamespace(sell_attempts=[("3", "A", 5, 8, 2)]),
        "fills": [(3, "OPEN", "A", "SELL", 2), (4, "OPEN", "A", "SELL", 3)],
    }
    context = (None, ({}, list(history)))
    reference = {"EXIT_unfilled": 1, "EXIT_different": 1, "EXIT_exact": 1}
    args = (history, account, context, lambda _, s: s, reference)
    row = audit(*args)
    assert (
        row["first_unfilled_no_open"]
        == row["retry_different_volume_clip"]
        == row["retry_exact"]
        == 1
    )
    assert row["open_at_end"] == 0
    reference["EXIT_exact"] = 0
    with pytest.raises(ValueError, match="count mismatch"):
        audit(*args)
    history[4] = book(1)
    with pytest.raises(ValueError, match="still held"):
        audit(*args)
