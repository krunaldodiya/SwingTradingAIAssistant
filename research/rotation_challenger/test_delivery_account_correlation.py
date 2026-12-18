from collections import Counter

import delivery_account_correlation as gate


def test_same_issuer_is_not_a_correlation_pair():
    counts = Counter()
    assert gate.screen(
        {"A": (1, 100)}, {"B"}, lambda _: "issuer", lambda _: (1, 2, 3), counts
    ) == {"A": (1, 100)}
    assert counts == {"proposed": 1}


def test_positive_correlation_boundary_and_unknown(monkeypatch):
    monkeypatch.setattr(gate, "correlation", lambda a, b: 0.85)
    counts = Counter()
    data = {"A": (1, 2, 3), "B": (3, 4, 5), "C": ()}
    assert gate.screen({"A": 1, "C": 2}, {"B"}, str, data.get, counts) == {}
    assert counts == {"proposed": 2, "correlated": 1, "unknown": 1}
    assert gate.screen({"A": 1}, {"C"}, str, data.get, counts) == {}
    assert counts["unknown"] == 2


def test_order_is_preserved_and_opposites_allowed():
    data = {"A": (1, 2, 3), "B": (3, 4, 5), "C": (3, 2, 1)}
    assert gate.screen({"B": 5, "A": 2, "C": 1}, set(), str, data.get, Counter()) == {
        "B": 5,
        "C": 1,
    }
