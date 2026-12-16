from breadth_buffer_study import buffered_plan


def test_buffer_never_retains_removed_security():
    sells, buys = buffered_plan({"A": 1}, 0, {}, {"A": 100}, 10000, 0.001)
    assert sells == {"A": 1}
    assert buys == {}


def test_buffer_ignores_small_change_for_retained_name():
    sells, buys = buffered_plan({"A": 10}, 10000, {"A": 0.11}, {"A": 100}, 10000, 0.001)
    assert sells == {}
    assert buys == {}
