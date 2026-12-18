from types import SimpleNamespace

import pytest
from delivery_age_five import classify, inventory


def issuer(day, name):
    return name


def test_age_ignores_topups_across_allocations_and_resets_after_exit():
    fills = [
        (d, "OPEN", "A", side, 1, 10, 0, sleeve)
        for d, side, sleeve in [
            (0, "BUY", 0),
            (1, "BUY", 5),
            (3, "SELL", 0),
            (5, "SELL", 5),
            (6, "BUY", 10),
        ]
    ]
    inputs = [{} for _ in range(10)]
    got = dict(inventory(range(11), fills, inputs, issuer))
    assert [d for d, n in got.items() if n] == [4, 10]
    assert dict(inventory(range(5), fills[:3], inputs, issuer))[4] == got[4]


def test_off_calendar_does_not_disappear():
    with pytest.raises(ValueError, match="off-calendar"):
        list(
            inventory(
                range(5), [(6, "OPEN", "A", "BUY", 1, 10, 0, 0)], [{}] * 10, issuer
            )
        )


def test_strength_uses_fifth_close_and_first_open_only():
    series = SimpleNamespace(
        date_to_idx={i: i for i in range(6)},
        bars=[SimpleNamespace(open=10, close=11, volume=50) for _ in range(6)],
    )
    inputs = [{} for _ in range(10)]
    assert classify(series, range(5), "A", inputs) == "high"
    series.bars[5].close = 1
    assert classify(series, range(5), "A", inputs) == "high"
    series.bars[4].close = 10
    assert classify(series, range(5), "A", inputs) == "low"
    series.bars[2].volume = 0
    assert classify(series, range(5), "A", inputs) == "missing_bar"
    inputs[6][0] = {"OLD": "A"}
    assert classify(series, range(5), "A", inputs) == "conversion"
    with pytest.raises(ValueError, match="five"):
        classify(series, range(4), "A", inputs)
