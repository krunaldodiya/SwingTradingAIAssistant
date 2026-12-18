from types import SimpleNamespace

import pytest
from delivery_industry_forward import difference, movement


def series(day, value):
    return SimpleNamespace(date_to_idx={day: 0}, bars=[SimpleNamespace(close=value)])


def test_endpoint_actions_and_transfer():
    raw = {"A": series(1, 100), "B": series(3, 55)}
    actions = {1: {"A": 5}, 2: {"A": 2}}
    transfers = {2: {"A": "B"}}
    assert movement("A", [1, 2, 3], raw, actions, transfers, {}) == pytest.approx(0.1)
    assert movement("A", [1, 2, 3], raw, actions, transfers, {2: {"A"}}) is None
    assert movement("A", [1, 2, 3], raw, actions, {}, {}) is None


def test_missing_constituent_does_not_reweight_rest():
    assert difference(["A", "B"], {"A": 0.12, "B": 0.07}, {}, {"A": 0.2}, 0.1) is None
    assert difference(
        ["A"], {"A": 0.12}, {"A": 0.02}, {"A": 0.2}, 0.1
    ) == pytest.approx(-1)
    assert difference(["A"], {"A": 0.12}, {"A": 0.02}, {"A": 0}, 0.1) == pytest.approx(
        1
    )
