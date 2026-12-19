from datetime import date
from types import SimpleNamespace

import delivery_sideways_books as books
import pytest


def test_split_partial_remaining():
    days = [date(2015, 8, 19), date(2015, 8, 20)]
    raw = {
        "A": SimpleNamespace(
            date_to_idx={d: i for i, d in enumerate(days)},
            bars=[SimpleNamespace(close=10), SimpleNamespace(close=6)],
        )
    }
    fills = [
        (days[0], "OPEN", "A", "BUY", 5, 10, 1, 0),
        (days[1], "OPEN", "A", "SELL", 3, 6, 1, 0),
    ]
    inputs = ({days[1]: {"A": 2}}, None, {}, None, {}, {})
    args = (
        (raw, None, None, None, days),
        [100, 99, 108],
        fills,
        inputs,
        lambda d, s: "id",
    )
    rows = books.history(*args)
    assert rows[-1]["book"] == [[0, "A", "id", 7, 6]]
    args[1][-1] += 0.02
    with pytest.raises(ValueError):
        books.history(*args)
