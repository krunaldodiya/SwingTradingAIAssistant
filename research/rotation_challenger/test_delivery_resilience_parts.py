import pytest
from delivery_resilience_parts import check_ranks, variants


def test_changing_pool_rejected():
    before = {0: list(range(21))}
    check_ranks(before, {0: [1, 0, *range(2, 21)]})
    with pytest.raises(ValueError):
        check_ranks(before, {0: list(reversed(range(21)))})


def test_only_one_component_changes():
    rows = variants("original", "new", "old order", "new order")
    assert rows == [
        ("shortlist", "new", "old order"),
        ("retention", "original", "new order"),
    ]
