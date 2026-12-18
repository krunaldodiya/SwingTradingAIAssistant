import pytest
from delivery_industry_diversity import select
from rotation import choose


def test_prefer_leaders_preserve_order_and_weights():
    rank = list(range(23))
    sectors = {i: str(i // 2) for i in rank}
    native = dict.fromkeys(choose(rank, sectors), 0.1)
    result = select(rank, native, sectors, choose)
    assert list(result) == list(range(0, 20, 2))
    assert list(result.values()) == list(native.values())
    assert list(native) == rank[:10]


def test_no_leaders_outside_twenty_and_no_shortfall():
    rank = list(range(24))
    sectors = {i: str(i % 5) if i < 20 else str(i) for i in rank}
    native = dict.fromkeys(choose(rank, sectors), 0.05)
    assert select(rank, native, sectors, choose) == native
    assert select([], {}, sectors, choose) == {}
    with pytest.raises(ValueError, match="drift"):
        select(rank, {}, sectors, choose)
