import delivery_reentry_pairs as pairs
import pytest


def row(day, orders, book):
    return {
        "date": day,
        "orders": [["0", s, s, q, p, 0] for s, q, p in orders],
        "book": [["0", s, s, 1, p] for s, p in book],
    }


def test_flat_at_close_only_and_no_future_labels():
    rows = [
        row("a", [("A", 1, 10), ("B", 1, 10)], [("A", 10), ("B", 10)]),
        row("b", [("A", -1, 9), ("B", -1, 11)], []),
        row("c", [("A", 1, 10)], [("A", 10)]),
    ]
    panel = [{"day": d, "native": ["A", "B", "C"]} for d in "abc"]
    result = pairs.classify(rows, panel)
    assert result[0] == {}
    assert result[1] == {"A": "recent_loss", "B": "recent_other"}
    assert result[2] == {"B": "recent_other"}
    assert pairs.classify(rows[:2], panel[:2]) == result[:2]
    rows[2]["orders"][0][2] = "another"
    with pytest.raises(ValueError):
        pairs.classify(rows, panel)


def test_complete_requires_every_outcome_and_exact_exit():
    data = {
        "future": {
            s: {"exit": "d", "outcomes": {"0": [why, v]}}
            for s, why, v in (
                ("A", "measured", 3),
                ("B", "above_limit", None),
                ("C", "measured", -1),
            )
        }
    }
    groups = {"A": "recent_loss", "B": "older_loss", "C": "recent_other"}
    assert pairs.score(groups, data, "d", 0) is None
    del groups["B"]
    assert pairs.score(groups, data, "d", 0) == ([3], [-1])
    with pytest.raises(ValueError):
        pairs.score(groups, data, "e", 0)


def test_day_weight_and_overlap():
    samples = [(0, [2, 2], [1]), (21, [-3], [2]), (22, [1], [1])]
    r = pairs.report(samples)
    assert r["all"]["gap_pp"] == pytest.approx(-4 / 3)
    assert r["separate"]["dates"] == 2
    assert r["separate"]["gap_pp"] == 0.5


def test_duplicate_issuers_do_not_count_twice():
    assert pairs.candidates(
        ["A", "B", "C"],
        {"A": "x", "B": "x", "C": "y"},
        {"x": (0, -1), "y": (0, 1)},
        {},
        3,
    ) == {"C": "recent_other"}
