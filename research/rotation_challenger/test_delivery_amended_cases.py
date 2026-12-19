from types import SimpleNamespace

import delivery_amended_cases as cases
import delivery_april_quotes as quotes
import pytest


def test_windows_include_both_boundaries_and_require_exact_eq_history():
    days = list(range(242))
    values = ["EQ"] * 242
    assert quotes.windows(days, values)["complete"] == 2
    for i in (0, 241):
        non_eq = values.copy()
        non_eq[i] = "BE"
        assert quotes.windows(days, non_eq)["complete"] == 1
    with pytest.raises(ValueError):
        quotes.windows(days[:240], values[:240])
    with pytest.raises(ValueError):
        quotes.windows([0, *days[:-1]], values)


def test_quote_identity_cannot_bridge_by_symbol_alone():
    row = SimpleNamespace(symbol="A", isin="I", series="BE", close=1, volume=1)
    archive = SimpleNamespace(invalid_keys=set(), rows=[row])
    assert quotes.classify(archive, "A", "I") == "BE"
    assert quotes.classify(archive, "B", "J") == "missing"
    for symbol, isin in (("B", "I"), ("A", "J")):
        with pytest.raises(ValueError, match="ambiguous"):
            quotes.classify(archive, symbol, isin)
    row.volume = 0
    with pytest.raises(ValueError, match="unusable"):
        quotes.classify(archive, "A", "I")


def test_amended_sources_and_private_targets_are_distinct():
    assert cases.PRIVATE != cases.capture.PRIVATE
    assert cases.SOURCE != cases.capture.SOURCE
    rows = cases.references()
    assert [(r["extra"], r["selective_counts"]["changed"]) for r in rows] == [
        (0, 105),
        (25, 104),
    ]
    assert all(r["overlay"]["TATASTLBSL_removed"] == 25 for r in rows)
