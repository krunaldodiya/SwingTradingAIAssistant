from types import SimpleNamespace as Row

import pytest
from broker_context import assess, blockers, holding_review, reconcile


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
            [
                Row(symbol=s, isin="IN0000000001", quantity=1, t1_quantity=0)
                for s in ("X", "Y")
            ],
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


def test_zero_balance_keeps_unsettled_and_sale_history():
    held = Row(
        symbol="A-EQ",
        isin="IN0000000001",
        quantity=2,
        t1_quantity=0,
        current=200,
        pnl_pct=5,
        last_price=100,
    )
    flat = Row(symbol="B-EQ", isin="IN0000000002", quantity=0, t1_quantity=1)
    owned, flags = reconcile(
        [held, flat], [], [], [Row(symbol="B-EQ", exchange="NSE")], []
    )
    assert list(owned) == ["A"]
    assert flags["B"] == {"unsettled", "recent_fill", "zero_balance"}
    roster = {"A": (held.isin, "sector")}
    raw = {"A": Row(bars=[Row(session="2026-12-18", close=100)])}
    (row,) = holding_review(owned, {"A": 4}, roster, raw, flags, "2026-12-18")
    assert row["close_matches"] and row["holding_weight_ex_cash_pct"] == 100
    assert row["rank"] == 4 and row["unrealized_pct"] == 5
    (row,) = holding_review(owned, {"A": 4}, {}, raw, flags, "2026-12-18")
    assert row["rank"] is None and not row["close_matches"]


@pytest.mark.parametrize(
    "reason",
    [
        "PAYOUT_FIELD_MISSING",
        "PAYOUT_USAGE_UNVERIFIED",
        "PAYOUT_FIELD_INVALID",
        "AVAILABLE_NET_FIELD_INVALID",
    ],
)
def test_ambiguous_cash_blocks_even_without_orders(reason):
    assert blockers({}, [reason]) == [reason]


def test_existing_and_new_industry_exposure():
    saved = {
        "session": "2026-12-18",
        "ranked_pool": [{"symbol": x} for x in "ABC"],
        "shortlist": list("ABC"),
    }
    members = {
        s: (s, sector)
        for s, sector in zip("ABC", ("Tech", "Tech", "Other"), strict=True)
    }
    owned = {"A": Row(quantity=3, isin="A", current=300, pnl_pct=1, last_price=100)}
    raw = {"A": Row(bars=[Row(session=saved["session"], close=100)])}

    def run(flags):
        data = assess(saved, members, raw, {}, 0, owned, flags)
        return [r["exposure_check"] for r in data["shortlist"]]

    a, b, c = run({})
    assert a["relationship"] == "EXISTING_HOLDING"
    assert b["relationship"] == "NO_CURRENT_HOLDING"
    assert b["known_industry_holdings"] == ["A"]
    assert (
        b["industry_weight_ex_cash_pct"] == 100
        and c["industry_weight_ex_cash_pct"] == 0
    )
    assert run({"B": {"unsettled"}})[1]["relationship"] == "ACTIVITY_REVIEW"
    assert run({"Z": {"identity_unverified"}})[2]["activity_review_required"]
    raw.clear()
    assert all(r["industry_weight_ex_cash_pct"] is None for r in run({}))


def test_distinct_security_of_existing_issuer_is_flagged_without_ledger():
    saved = {
        "session": "2026-12-18",
        "ranked_pool": [{"symbol": "NEW"}],
        "shortlist": ["NEW"],
    }
    members = {"INE001A01010": ("OLD", "Tech"), "IN9001A01020": ("NEW", "Tech")}
    owned = {
        "OLD": Row(
            quantity=7, isin="INE001A01010", current=700, pnl_pct=1, last_price=100
        )
    }
    raw = {"OLD": Row(bars=[Row(session=saved["session"], close=100)])}
    item = assess(saved, members, raw, {}, 0, owned, {})["shortlist"][0]
    assert item["overlap"]
    assert item["exposure_check"]["relationship"] == "ISSUER_REVIEW"
    assert item["exposure_check"]["same_issuer_other_holdings"] == ["OLD"]
    assert item["illustrative_shares_only"] is None


def test_candidate_alias_is_not_current_exposure():
    saved = {
        "session": "2026-12-18",
        "ranked_pool": [{"symbol": s} for s in "AB"],
        "shortlist": ["A", "B"],
    }
    members = {"INE001A01010": ("A", "Tech"), "IN9001A01020": ("B", "Tech")}
    rows = assess(saved, members, {}, {}, 0, {}, {})["shortlist"]
    assert all(not r["overlap"] for r in rows)
    assert [r["exposure_check"]["same_issuer_other_candidates"] for r in rows] == [
        ["B"],
        ["A"],
    ]
    assert all(r["exposure_check"]["relationship"] == "ISSUER_REVIEW" for r in rows)
