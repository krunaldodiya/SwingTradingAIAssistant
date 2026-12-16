from datetime import date
from types import SimpleNamespace

import pytest

from entry_ablation import filter_ranked


def test_filters_only_use_values_known_at_signal_date():
    day = date(2018, 1, 1)
    series = SimpleNamespace(
        date_to_idx={day: 0},
        ret60=[12, -100],
        sma200=[90, 10000],
        bars=[SimpleNamespace(close=100), SimpleNamespace(close=1)],
    )
    data = {"A": series}
    assert filter_ranked(["A"], data, day, 5, "relative60_5") == ["A"]
    assert filter_ranked(["A"], data, day, 8, "relative60_5") == []
    assert filter_ranked(["A"], data, day, None, "relative60_5") == []
    assert filter_ranked(["A"], data, day, None, "above200") == ["A"]
    with pytest.raises(ValueError):
        filter_ranked(["A"], data, day, None, "unknown")
