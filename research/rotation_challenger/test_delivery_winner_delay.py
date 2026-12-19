from collections import Counter, defaultdict

import delivery_winner_delay as w
import pytest


def example(**edits):
    data = {
        "rank": [str(i) for i in range(20)] + ["X"],
        "labels": {"X": "Bank", "A": "Bank", "B": "Bank"},
        "book": {"X": 10, "Z": 4},
        "cost": {"X": 900},
        "prices": {"X": 100, "A": 50, "B": 80},
        "blocked": set(),
        "sales": {"X": 10, "Z": 2},
        "buys": {"A": (8, 52), "B": (6, 83)},
        "stats": Counter(),
    }
    return w.revise(**(data | edits))


def test_notional_cap_and_sale_priority():
    assert example() == ({"X": 6, "Z": 2}, {"A": (8, 52)}, {"X"})
    assert example(buys={"A": (40, 52)}) == ({"Z": 2}, {}, {"X"})
    assert example(sales={"X": 9})[0] == {"X": 9}


@pytest.mark.parametrize(
    "edits",
    [
        {"blocked": {"X"}},
        {"cost": {"X": 1000}},
        {"buys": {}},
        {"labels": {}},
        {"rank": ["X"]},
        {"rank": ["A"] * 30 + ["X"]},
        {"prices": {"A": 100}},
        {"blocked": {"A", "B"}},
    ],
)
def test_unchanged(edits):
    assert not example(**edits)[2]


def test_basis_split_transfer_and_partial():
    state = w.Book()
    state.advance({}, [("A", "BUY", 10, 100, 5)], {})
    state.advance({"A": 2}, [("A", "SELL", 4, 40, 1)], {"A": "X"})
    assert state.cost["X"] == pytest.approx(804)
    assert state.qty == {"X": 16}
    with pytest.raises(ValueError):
        state.advance({}, [("X", "SELL", 17, 100, 0)], {})


def sample_policy():
    policy = w.Review.__new__(w.Review)
    policy.days = list(range(9))
    policy.indices = {i: i for i in policy.days}
    policy.schedule = {i: str((i % 4) * 5) for i in policy.days}
    policy.inputs = [{} for _ in range(10)]
    policy.cursor = 0
    policy.queue = defaultdict(list)
    policy.books = defaultdict(w.Book)
    policy.stats = Counter()
    policy.ranks = {
        i: ["A"] + [f"S{j}" for j in range(19)] + ["X"] for i in policy.days
    }
    policy.features = [None, None, {"X": "Bank", "A": "Bank"}]
    policy.issuer = lambda _, s: s
    return policy


def test_ignores_other_allocations_and_prevents_repeat():
    policy = sample_policy()
    fills = [
        (1, "OPEN", "X", "BUY", 10, 80, 1, "0"),
        (2, "OPEN", "A", "BUY", 5, 90, 1, "5"),
    ]
    book = {"X": 10}
    params = (fills, {"X": 100, "A": 100}, {"X": 10}, {"A": (10, 103)})
    policy.pending = (4, book)
    assert policy.adjust(*params) == ({}, {})
    policy.pending = (8, book)
    assert policy.adjust(*params) == params[2:]
    assert policy.books["0"].cost == {"X": 801}


@pytest.mark.parametrize("k", [0, 1, 2, 4, 6, 7, 8])
def test_actions_override_retention(k):
    policy = sample_policy()
    policy.inputs[k] = {4: {"X": 1}} if k != 6 else {4: {"Y": "X"}}
    policy.pending = (4, {"X": 10})
    params = (
        [(1, "OPEN", "X", "BUY", 10, 80, 1, "0")],
        {"X": 100, "A": 100},
        {"X": 10},
        {"A": (10, 103)},
    )
    assert policy.adjust(*params) == params[2:]


def test_no_lookahead_and_outstanding_sale():
    policy = sample_policy()
    policy.inputs[4][5] = {"X"}
    policy.books["0"].previous = {"X"}
    policy.pending = (4, {"X": 10})
    params = (
        [(1, "OPEN", "X", "BUY", 10, 80, 1, "0")],
        {"X": 100, "A": 100},
        {"X": 10},
        {"A": (10, 103)},
    )
    assert policy.adjust(*params) == params[2:]
    policy = sample_policy()
    policy.inputs[4][5] = {"X"}
    policy.pending = (4, {"X": 10})
    assert policy.adjust(*params) == ({}, {})
