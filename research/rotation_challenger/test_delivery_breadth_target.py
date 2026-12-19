import pytest
from delivery_breadth_target import restore_breadth
from portfolio_research import daily_downside_weights


@pytest.mark.parametrize("median", [-2.01, -2.0, 1, None])
@pytest.mark.parametrize("weight", [0.05, 0.1])
def test_only_weak_market_scaling_removed(median, weight):
    native = {"B": weight, "A": weight}
    scaled = daily_downside_weights(native, median)
    assert list(restore_breadth(scaled).items()) == list(native.items())


def test_unknown_policy_cannot_receive_full_weights():
    assert restore_breadth({}) == {}
    for case in ({"a": 0.07}, {"a": 0.05, "b": 0.1}, dict.fromkeys(range(11), 0.05)):
        with pytest.raises(ValueError, match="regime"):
            restore_breadth(case)
