from types import SimpleNamespace

from delivery_resilience import market, resilient


def test_negative_only():
    benchmark = [-0.02] * 10 + [0.02] * 50
    assert resilient([-0.01] * 10 + [-0.05] * 50, benchmark)
    assert not resilient([-0.02] * 10 + [0.05] * 50, benchmark)
    benchmark[0] = None
    assert resilient([-0.01] * 60, benchmark) is None


def test_preceding_members_only():
    data = {
        s: SimpleNamespace(
            date_to_idx={0: 0, 1: 1, 2: 2},
            bars=[SimpleNamespace(close=p) for p in [100, 99, 110]],
        )
        for s in range(103)
    }
    membership = SimpleNamespace(
        snapshot_for=lambda d: SimpleNamespace(
            members=set(range(100)) if d == 0 else set()
        )
    )
    assert round(market(data, membership, 0, 1, set()), 3) == -0.01
    assert market(data, membership, 0, 1, {1}) is None
    assert market(data, membership, 1, 2, set()) is None
    data[0].bars[2].close = 1
    assert round(market(data, membership, 0, 1, set()), 3) == -0.01
    assert (
        market(data, SimpleNamespace(snapshot_for=lambda d: None), 0, 1, set()) is None
    )
