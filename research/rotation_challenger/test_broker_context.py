from types import SimpleNamespace as Row

from broker_context import reconcile


def test_activity_is_not_added_to_holdings():
    holding = Row(symbol="ABC-EQ", isin="IN0000000001", quantity=3, t1_quantity=1)
    owned, flags = reconcile(
        [holding],
        [Row(symbol="ABC", quantity=3)],
        [Row(symbol="ABC", status="COMPLETE", filled_quantity=3)],
        [Row(symbol="ABC-EQ")],
        [Row(symbol="ABC", status="NEW"), Row(symbol="OTHER", status="CANCELLED")],
    )
    assert owned["ABC"].quantity == 3
    assert flags == {
        "ABC": {"unsettled", "recent_fill", "standing_instruction", "position"}
    }
