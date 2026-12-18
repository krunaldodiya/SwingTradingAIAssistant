from types import SimpleNamespace

import pytest
from delivery_peer_switch import choices, payoff, sample, summary


def test_pair_preserves_order_and_rejects_forced_exit():
    args = (
        {"B": 20, "A": 3},
        {"C": 1, "A": 2},
        {"B": 1, "A": 2},
        {"B": "consumer", "C": "consumer"},
    )
    assert choices(*args, set()) == [("B", "C", 20)]
    with pytest.raises(ValueError, match="replacement"):
        choices(*args, {"B"})
    with pytest.raises(ValueError, match="replacement"):
        choices(*args[:3], {"B": "consumer", "C": "banks"}, set())


def test_equal_returns_save_one_sell_and_buy():
    leg = (100, 100, 250)
    base = payoff(leg, leg, 0)
    stress = payoff(leg, leg, 25)
    assert base["gross_edge"] == 0
    assert base["net_edge"] == pytest.approx(base["fee_edge"])
    assert base["fee_edge"] == pytest.approx(0.50568, abs=0.0001)
    assert stress["net_edge"] - base["net_edge"] == pytest.approx(0.25)
    assert stress["keep"] - stress["switch"] == pytest.approx(stress["net_edge"])


def test_exclusions_and_next_open_timing():
    raw = {
        k: SimpleNamespace(
            date_to_idx={i: i for i in range(22)},
            bars=[SimpleNamespace(open=100, close=100, volume=20) for _ in range(22)],
        )
        for k in "AB"
    }
    inputs = [{} for _ in range(10)]

    def evaluate(size=100, volume=1e8):
        return sample(("A", "B", size), range(22), raw, inputs, lambda *_: volume, 0)

    assert evaluate(volume=100)[0] == "capacity"
    assert evaluate(size=1)[0] == "size"
    raw["A"].bars[1].open = 80
    assert evaluate()[1]["gross_edge"] == pytest.approx(25)
    raw["B"].bars[1].open = 104
    assert evaluate()[0] == "above_limit"
    inputs[0][10] = {"A": 2}
    assert evaluate()[0] == "event_or_block"


def test_dates_weighted_equally():
    result = summary({1: [{"net_edge": 2}] * 10, 2: [{"net_edge": -3}]})
    assert result["net_edge"] == -0.5
    assert result["pairs"] == 11 and result["dates"] == 2
