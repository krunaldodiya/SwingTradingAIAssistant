import pytest
from delivery_full_target import compare_metrics, full_target, utilization


def test_no_backfill_or_reordering():
    assert list(full_target({"B": 0.04, "A": 0.04}).items()) == [("B", 0.1), ("A", 0.1)]
    assert full_target({}) == {}
    with pytest.raises(ValueError):
        full_target(dict.fromkeys(range(11), 0.05))


def test_cash_band_at_boundary_and_partial_sale():
    fills = [(1, None, "a", "BUY", 94, 1, 1, 0), (2, None, "a", "SELL", 5, 1, 1, 0)]
    assert utilization([1, 2], [100, 100, 100], fills) == {
        "sessions": 2,
        "mean": 93,
        "in_band": 1,
    }


def test_both_improvements_required():
    base = {"cagr": 12, "win_rate_pct": 46}
    for c, w, d, ok in [
        (15, 49, -30, True),
        (15, 48, -28, False),
        (14, 50, -28, False),
        (16, 50, -30.01, False),
    ]:
        result = compare_metrics(base, {"cagr": c, "win_rate_pct": w, "dd": d})
        assert result["conditional_screen"] is ok
        assert not result["primary_dd_pass"]
