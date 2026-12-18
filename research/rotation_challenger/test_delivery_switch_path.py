from datetime import date
from types import SimpleNamespace

import pytest
from delivery_switch_path import cohorts, path


def series():
    return SimpleNamespace(
        date_to_idx={i: i for i in range(22)},
        bars=[SimpleNamespace(open=100, close=100, volume=10) for i in range(22)],
    )


def test_marks_start_next_open_and_stop_at_exit_open():
    s = series()
    s.bars[0].close = 400
    s.bars[1].close = 120
    s.bars[2].close = 95
    s.bars[21].open = 90
    s.bars[21].close = 2
    r = path(s, range(22))
    assert r["adverse"] == pytest.approx(10)
    assert r["drawdown"] == pytest.approx(25)
    assert r["below"] == 5
    assert r["loss10"] == 100


def test_no_interpolation_or_truncated_labels():
    s = series()
    s.bars[4].volume = 0
    assert path(s, range(22)) is None
    with pytest.raises(ValueError, match="horizon"):
        path(s, range(21))


def test_regimes_and_pair_age_are_fixed_before_outcomes():
    d = date(2019, 10, 1)
    assert "early/repeat/thin" in cohorts(d, d, 5, 25, 49.99)
    assert "early/fresh/broad" in cohorts(d, d, 4, 25, 50)
    assert "fresh/unknown" in cohorts(d, d, None, 25, None)
    assert not any(
        k.startswith(("early", "late"))
        for k in cohorts(d, date(2021, 1, 1), None, 25, 51)
    )
    with pytest.raises(ValueError, match="breadth"):
        cohorts(d, d, 5, 25, 101)
