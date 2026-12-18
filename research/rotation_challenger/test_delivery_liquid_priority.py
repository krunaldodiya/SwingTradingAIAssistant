from collections import Counter

from delivery_liquid_priority import priority


def test_preceding_only_and_preserve_unknown():
    order = list(range(300, 279, -1))

    def lookup(symbol, day):
        assert day == 5
        return 0 if symbol == 299 else 1000 if symbol == 297 else 1 / symbol

    flags = priority(order, range(1, 301), lookup, 5, Counter())
    assert flags[297] and not flags[300] and 299 not in flags
    assert 280 not in flags


def test_tie_and_thin_coverage():
    counts = Counter()
    assert priority([1, 2], range(1, 201), lambda s, d: 1, 1, counts) == {}
    assert priority([1, 2], range(1, 202), lambda s, d: 1, 1, counts) == {}
