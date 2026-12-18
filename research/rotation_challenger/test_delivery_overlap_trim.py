import json
import math
from collections import Counter
from copy import deepcopy

import pytest
from delivery_overlap_trim import OUTPUT, adjust


def states():
    return [
        {
            "sleeve": 0,
            "book": {"A": 10},
            "pending": ({"Z": 2}, {"A": (12, 90), "B": (1, 5), "C": (3, 100)}),
        },
        {
            "sleeve": 5,
            "book": {"A": 5, "B": 10, "C": 4, "C2": 8},
            "pending": ({"A": 5}, {}),
        },
        {"sleeve": 10, "book": {"A2": 7, "B": 5}, "pending": ({}, {"C": (1, 50)})},
        {"sleeve": 15, "book": {}, "pending": ({}, {})},
    ]


def test_overlap_after_funding_uses_distinct_other_sleeves_and_issuer():
    books = states()
    original = deepcopy(books)
    counts = Counter()
    result = adjust(books, 1, 0, lambda _d, s: s[0], counts)
    assert result == {"A": (9, 90), "C": (3, 100)}
    assert counts == {"reviews": 1, "reduced": 2, "rounded_out": 1}
    assert books == original


def test_unknown_binding_never_silently_qualifies():
    with pytest.raises(ValueError, match="unresolved"):
        adjust(states(), 1, 0, lambda _d, _s: None, Counter())


def test_overlap_record_reconciles_all_annual_returns():
    report = json.loads(OUTPUT.read_bytes())
    assert [row["extra"] for row in report["rows"]] == [0, 25]
    for row in report["rows"]:
        trial = row["trial"]
        assert trial["status"] == "VERIFIED"
        assert trial["minimum_sleeve_cash_inr"] >= 0
        annual = trial["metrics"]["annual_return_pct"]
        assert set(annual) == set(map(str, range(2015, 2027)))
        assert math.prod(
            1 + x / 100 for x in annual.values()
        ) * 1000000 == pytest.approx(trial["ending_nav_inr"], abs=0.01)
        assert trial["recovery"]["max_drawdown_pct"] == pytest.approx(
            -trial["metrics"]["dd"]
        )
