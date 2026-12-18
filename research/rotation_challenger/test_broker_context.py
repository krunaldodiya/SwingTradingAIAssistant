from types import SimpleNamespace as Row

import pytest
from broker_context import assess, blockers, reconcile


def test_activity_is_not_added_to_holdings():
    holding = Row(symbol="ABC-EQ", isin="IN0000000001", quantity=3, t1_quantity=1)
    owned, flags = reconcile(
        [holding],
        [Row(symbol="ABC-EQ", exchange="NSE", quantity=3)],
        [
            Row(
                symbol="ABC-EQ",
                exchange="NSE",
                status="COMPLETE",
                filled_quantity=3,
                pending_quantity=0,
            )
        ],
        [Row(symbol="ABC-EQ", exchange="NSE")],
        [
            Row(symbol="ABC-EQ", exchange="NSE", status="NEW", side="SELL"),
            Row(symbol="OTHER", status="CANCELLED"),
        ],
    )
    assert owned["ABC"].quantity == 3
    assert flags == {
        "ABC": {"unsettled", "recent_fill", "standing_instruction", "position"}
    }


def test_unmapped_activity_and_mixed_cash_commitments():
    _, flags = reconcile(
        [],
        [],
        [
            Row(
                symbol="X-EQ",
                exchange="NSE",
                status="COMPLETE",
                filled_quantity=1,
                pending_quantity=1,
            )
        ],
        [Row(symbol="Y", exchange="BSE")],
        [Row(symbol="Z-EQ", exchange="NSE", side="BUY", status=None)],
    )
    assert set(blockers(flags, ["GTT_RESULTS_TRUNCATED"])) == {
        "identity_unverified",
        "open_order",
        "contingent_cash",
        "GTT_RESULTS_TRUNCATED",
    }
    assert blockers({}, ["GTT_STATUS_UNAVAILABLE"]) == ["GTT_STATUS_UNAVAILABLE"]


def test_two_symbols_one_identity_rejected():
    with pytest.raises(ValueError, match="ambiguous"):
        reconcile(
            [Row(symbol=s, isin="IN0000000001", t1_quantity=0) for s in ("X", "Y")],
            [],
            [],
            [],
            [],
        )


def test_blocked_is_not_zero_quantity():

    report = assess(
        {
            "session": "2026-12-18",
            "ranked_pool": [{"symbol": "X"}],
            "shortlist": ["X"],
            "policy_exposure": {"target_pct": 100},
        },
        {"IN0000000001": ("X", "Tech")},
        {},
        {"regime": [1]},
        10000,
        {},
        {"Y": {"identity_unverified"}},
    )
    assert report["shortlist"][0]["illustrative_shares_only"] is None
    assert report["orders"] == []
