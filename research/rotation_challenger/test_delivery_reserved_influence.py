import delivery_reserved_influence as influence


def test_band_equal_weight_and_ties():
    obs = {
        s: {"issuer": s, "0": [True, "measured", v, 0]}
        for s, v in zip("ABCDEZ", [0, 2, 4, 2, 9, 100], strict=True)
    }
    positions = dict(
        zip("ABCDEZ", [(-1, 1), (1, 2), (1, 3), (-1, 6), (1, 7), (0, 5)], strict=True)
    )
    pairs = influence.pairs(obs, positions, 0)
    assert len(pairs) == 3
    assert influence.gap(pairs) == 5


def test_incomplete_reverse_pair_and_renamed_symbol_reset_clock():
    seen = {}
    ids = {"A": ["X"], "B": ["Y"], "C": ["Y"]}
    first = {(0, "A", "B"): None}
    later = {(1, "C", "A"): 1}
    assert influence.fresh_pairs(first, ids, seen, 0) == first
    assert not influence.fresh_pairs(later, ids, seen, 20)
    assert not influence.fresh_pairs(later, ids, seen, 40)
    assert influence.fresh_pairs(later, ids, seen, 61) == later


def test_shared_requires_same_day_direction_band_and_keeps_own_cost():
    pair = (0, "A", "B")
    left = {i: {pair: 1} for i in range(4)}
    right = {0: {pair: 2}, 1: {(1, "A", "B"): 2}, 2: {(0, "B", "A"): 2}}
    assert influence.shared(left, right) == {0: {pair: 1}}
    assert influence.shared(right, left) == {0: {pair: 2}}


def test_concentration():
    samples = {i: {(0, "A", "B"): i} for i in range(7)}
    stats = influence.describe(samples, ["2016"] * 3 + ["2017"] * 4)
    assert stats["without_best_5_pp"] == 0.5
    assert stats["lowest_leave_year_out_pp"] == 1
    assert stats["positive"] == 6
    assert stats["median_pp"] == 3
    assert influence.describe({}, []) == {"evenings": 0}
