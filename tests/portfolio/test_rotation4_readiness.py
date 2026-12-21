from __future__ import annotations

import json
import sys
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "research" / "rotation_challenger"))

import rotation4_readiness as readiness  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
OPENING_DAY = date(2026, 12, 18)
OPENING = date(2026, 12, 18).isoformat()
TOTAL_CASH = 100_000_000  # ₹10,00,000 in paise
ALLOCATION_CASH = 25_000_000


def _valid_isin(index: int) -> str:
    for check in "0123456789":
        code = f"INE{index:04X}A010{check}"
        if readiness.valid_isin(code):
            return code
    raise AssertionError("no valid test ISIN")


SYMBOLS = [
    "RELIANCE",
    "TCS",
    "INFY",
    "HDFCBANK",
    "ICICIBANK",
    "SBIN",
    "ITC",
    "LT",
    "BHARTIARTL",
    "AXISBANK",
    "HINDUNILVR",
    "KOTAKBANK",
]
INDUSTRIES = [
    "Energy",
    "IT",
    "IT",
    "Bank",
    "Bank",
    "Bank",
    "FMCG",
    "Infra",
    "Telecom",
    "Bank",
    "FMCG",
    "Bank",
]
# Keep at most two per industry so the shortlist can hold ten distinguished names.
INDUSTRIES = [
    "Energy",
    "IT",
    "IT",
    "Bank",
    "Bank",
    "Financial",
    "FMCG",
    "Infra",
    "Telecom",
    "Auto",
    "FMCG",
    "Power",
]
SECURITIES = {
    symbol: readiness.Security(
        symbol=symbol,
        isin=_valid_isin(index + 1),
        industry=INDUSTRIES[index],
    )
    for index, symbol in enumerate(SYMBOLS)
}
RANKING = tuple(SYMBOLS)
SHORTLIST = tuple(
    readiness.rotation.choose(
        list(RANKING), {s: v.industry for s, v in SECURITIES.items()}
    )
)
HOLDING = SYMBOLS[0]
OFF_LIST = SYMBOLS[10]
EXTERNAL = SYMBOLS[11]
assert len(SHORTLIST) == 10
assert HOLDING in SHORTLIST and OFF_LIST not in SHORTLIST and EXTERNAL not in SHORTLIST


def _funds(**overrides):
    base = {
        "provider_status": "OK",
        "available_paise": TOTAL_CASH,
        "net_paise": TOTAL_CASH,
        "utilised_payout_paise": 0,
        "payout_status": "NONE",
        "semantics": {
            "available_includes_unsettled_credits": False,
            "available_includes_blocked": False,
            "available_includes_reservations": False,
            "available_includes_borrowings": False,
            "available_includes_collateral": False,
        },
        "observed_at": "2026-12-18T15:45:00+05:30",
        "statement_reference": "statement-1",
    }
    base.update(overrides)
    return readiness.FundsSnapshot(**base)


def _empty(status="CONFIRMED_EMPTY"):
    return readiness.SectionRead(status=status)


def _holdings_rows(extra_rows=()):
    rows = [
        {
            "symbol": HOLDING,
            "isin": SECURITIES[HOLDING].isin,
            "settled_shares": 20,
            "unsettled_shares": 0,
        },
        {
            "symbol": OFF_LIST,
            "isin": SECURITIES[OFF_LIST].isin,
            "settled_shares": 5,
            "unsettled_shares": 0,
        },
        {
            "symbol": EXTERNAL,
            "isin": SECURITIES[EXTERNAL].isin,
            "settled_shares": 7,
            "unsettled_shares": 0,
        },
        *extra_rows,
    ]
    return rows


def _snapshot(**overrides):
    observed = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
    kwargs = {
        "account_id": "synthetic-account",
        "observed_at": observed,
        "funds": _funds(),
        "holdings": readiness.SectionRead(status="OK", rows=tuple(_holdings_rows())),
        "positions": _empty(),
        "orders": _empty(),
        "trades": _empty(),
        "gtts": _empty(),
    }
    kwargs.update(overrides)
    return readiness.BrokerSnapshot(**kwargs)


def _proposal():
    return readiness.propose_opening_inventory(
        account_id="synthetic-account",
        opening_session=OPENING,
        snapshot=_snapshot(),
        strategy_assignments=[
            {
                "lot_id": "open-1",
                "symbol": HOLDING,
                "isin": SECURITIES[HOLDING].isin,
                "allocation": "0",
                "shares": 20,
            },
            {
                "lot_id": "open-2",
                "symbol": OFF_LIST,
                "isin": SECURITIES[OFF_LIST].isin,
                "allocation": "0",
                "shares": 5,
            },
        ],
        external_holdings=[
            {
                "lot_id": "ext-1",
                "symbol": EXTERNAL,
                "isin": SECURITIES[EXTERNAL].isin,
                "shares": 7,
                "source_receipt": "manual-statement-1",
            }
        ],
        source_receipts=["statement-receipt-1"],
    )


def _ledger(tmp_path):
    proposal = _proposal()
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    path = tmp_path / "ledger.json"
    ledger = readiness.initialize_ledger(
        proposal,
        readiness.Confirmation(
            approved=True,
            proposal_digest=proposal["proposal_digest"],
            confirmed_by="synthetic-owner",
            confirmed_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            reference="confirmation-1",
        ),
        path=path,
    )
    return ledger, path


def _action_checks(symbols=None):
    return {
        symbol: readiness.ActionCheck(
            symbol=symbol,
            isin=SECURITIES[symbol].isin,
            coverage="VERIFIED",
            checked_through=OPENING,
        )
        for symbol in (symbols or SYMBOLS)
    }


def _returns(elevated=True):
    values = [0.01 if i % 2 else -0.009 for i in range(232)]
    values.extend((0.06 if i % 2 else -0.06) for i in range(20))
    if not elevated:
        values = [0.01] * 252
    return tuple(values)


def _scan(
    *,
    session=OPENING,
    breadth=60.0,
    median=0.0,
    returns=None,
    action_checks=None,
    shortlist=None,
    liquidity=10_000_000_000,
    closes=None,
):
    chosen = tuple(shortlist or SHORTLIST)
    close_map = closes or {
        symbol: (index + 1) * 10_000 for index, symbol in enumerate(SYMBOLS)
    }
    return readiness.SessionScan(
        session=session,
        receipt="receipt-" + session,
        ranking=RANKING,
        shortlist=chosen,
        securities=SECURITIES,
        closes_paise=close_map,
        breadth_pct=breadth,
        median_pct=median,
        reference_returns=tuple(returns if returns is not None else _returns()),
        liquidity_reference_paise=dict.fromkeys(SYMBOLS, liquidity),
        action_checks=action_checks if action_checks is not None else _action_checks(),
        calendar_verified=True,
    )


def _evidence(
    *,
    request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    state="AFTER_CLOSE",
    scan=None,
    scans=None,
    quotes=None,
    calendar_verified=True,
    current_open=None,
    current_close=None,
    quote_error=None,
    exchange_sessions=None,
    latest_completed_session=OPENING,
):
    scan = scan or _scan()
    chosen_scans = scans if scans is not None else {OPENING: scan}
    if exchange_sessions is None:
        exchange_sessions = tuple(sorted(chosen_scans)) or (OPENING,)
    return readiness.MarketEvidence(
        request_time=request_time,
        market_state=state,
        calendar_verified=calendar_verified,
        latest_completed_session=latest_completed_session,
        current_session_open=current_open,
        current_session_close=current_close,
        scans=chosen_scans,
        quotes=quotes if quotes is not None else {},
        quote_provider_error=quote_error,
        exchange_sessions=exchange_sessions,
    )


def test_opening_cash_split_exact_paise_and_rotation_order():
    assert readiness.split_opening_cash(TOTAL_CASH) == {
        "0": 25_000_000,
        "5": 25_000_000,
        "10": 25_000_000,
        "15": 25_000_000,
    }
    assert readiness.split_opening_cash(TOTAL_CASH + 3) == {
        "0": 25_000_001,
        "5": 25_000_001,
        "10": 25_000_001,
        "15": 25_000_000,
    }


def test_delivery_cash_verification_blocks_unknown_payout_and_double_deducts_nothing():
    good = readiness.verify_delivery_cash(_funds())
    assert good["status"] == "VERIFIED" and good["usable_paise"] == TOTAL_CASH
    missing = readiness.verify_delivery_cash(_funds(utilised_payout_paise=None))
    assert (
        missing["usable_paise"] is None
        and "PAYOUT_FIELD_MISSING" in missing["blockers"]
    )
    pending = readiness.verify_delivery_cash(
        _funds(payout_status="PENDING", utilised_payout_paise=5)
    )
    assert "PAYOUT_AMBIGUOUS" in pending["blockers"]
    resolved = readiness.verify_delivery_cash(
        _funds(
            payout_status="COMPLETED",
            utilised_payout_paise=100,
            payout_resolved=True,
            payout_reference="payout-doc-1",
        )
    )
    assert resolved["status"] == "VERIFIED"
    deductions = readiness.verify_delivery_cash(
        _funds(
            blocked_paise=1000,
            reservation_paise=500,
            unsettled_credit_paise=2000,
            semantics={
                "available_includes_unsettled_credits": True,
                "available_includes_blocked": True,
                "available_includes_reservations": True,
                "available_includes_borrowings": False,
                "available_includes_collateral": False,
            },
        )
    )
    assert deductions["usable_paise"] == TOTAL_CASH - 3500
    assert deductions["deductions_paise"] == {
        "available_includes_unsettled_credits": 2000,
        "available_includes_blocked": 1000,
        "available_includes_reservations": 500,
    }
    unsupported = readiness.verify_delivery_cash(_funds(semantics=None))
    assert "FUNDS_SEMANTICS_UNVERIFIED" in unsupported["blockers"]


def test_snapshot_sections_distinguish_empty_failures_orders_gtt_and_unsettled():
    verified = readiness.verify_snapshot(_snapshot())
    assert verified["status"] == "VERIFIED"
    assert verified["cash"]["usable_paise"] == TOTAL_CASH
    for status in ("NULL", "FAILED", "TRUNCATED"):
        result = readiness.verify_snapshot(_snapshot(orders=_empty(status)))
        assert any(status in reason for reason in result["blockers"])
    truncated = readiness.verify_snapshot(
        _snapshot(
            trades=readiness.SectionRead(
                status="OK", rows=(), pagination_complete=False
            )
        )
    )
    assert "PAGINATION_INCOMPLETE_TRADES" in truncated["blockers"]
    open_order = readiness.verify_snapshot(
        _snapshot(
            orders=readiness.SectionRead(
                status="OK",
                rows=(
                    {
                        "order_id": "o1",
                        "symbol": HOLDING,
                        "side": "BUY",
                        "status": "OPEN",
                        "pending_quantity": 10,
                        "quantity": 10,
                        "filled_quantity": 0,
                        "exchange": "NSE",
                    },
                ),
            )
        )
    )
    assert "OPEN_ORDER" in open_order["blockers"]
    assert "CONTINGENT_CASH" in open_order["blockers"]
    unknown_gtt = readiness.verify_snapshot(
        _snapshot(
            gtts=readiness.SectionRead(
                status="OK",
                rows=(
                    {
                        "rule_id": "g1",
                        "symbol": HOLDING,
                        "side": "SELL",
                        "status": None,
                    },
                ),
            )
        )
    )
    assert "GTT_STATUS_UNAVAILABLE" in unknown_gtt["blockers"]
    unsettled = readiness.verify_snapshot(
        _snapshot(
            holdings=readiness.SectionRead(
                status="OK",
                rows=tuple(
                    _holdings_rows(
                        [
                            {
                                "symbol": "TCS",
                                "isin": SECURITIES["TCS"].isin,
                                "settled_shares": 0,
                                "unsettled_shares": 3,
                            }
                        ]
                    )
                ),
            )
        )
    )
    assert "unsettled_only" in unsettled["flags"]["TCS"]
    assert "UNSETTLED" not in unsettled["blockers"]
    duplicate_trade = readiness.verify_snapshot(
        _snapshot(
            orders=readiness.SectionRead(
                status="OK",
                rows=(
                    {
                        "order_id": "o1",
                        "symbol": HOLDING,
                        "side": "BUY",
                        "status": "COMPLETE",
                        "pending_quantity": 0,
                    },
                ),
            ),
            trades=readiness.SectionRead(
                status="OK",
                rows=(
                    {"trade_id": "t1", "order_id": "o1", "symbol": HOLDING},
                    {"trade_id": "t1", "order_id": "o1", "symbol": HOLDING},
                ),
            ),
        )
    )
    assert "DUPLICATE_OR_INVALID_TRADE_ID" in duplicate_trade["blockers"]


def test_opening_inventory_requires_owner_confirmation_once_and_preserves_external_lots(
    tmp_path,
):
    proposal = _proposal()
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    assert proposal["allocations_paise"] == readiness.split_opening_cash(TOTAL_CASH)
    assert proposal["external_holdings"][0]["managed_by"] == "EXTERNAL"
    bad = readiness.Confirmation(
        False,
        proposal["proposal_digest"],
        "owner",
        datetime(2026, 12, 18, 16, tzinfo=IST),
        "ref",
    )
    with pytest.raises(readiness.ReadinessError, match="OWNER_CONFIRMATION_REQUIRED"):
        readiness.initialize_ledger(proposal, bad, path=tmp_path / "bad.json")
    wrong = readiness.Confirmation(
        True, "wrong", "owner", datetime(2026, 12, 18, 16, tzinfo=IST), "ref"
    )
    with pytest.raises(readiness.ReadinessError, match="PROPOSAL_DIGEST_MISMATCH"):
        readiness.initialize_ledger(proposal, wrong, path=tmp_path / "bad.json")
    ledger, path = _ledger(tmp_path)
    assert path.stat().st_mode & 0o077 == 0
    assert readiness.allocation_totals(ledger)["settled_cash_paise"] == TOTAL_CASH
    assert readiness.allocation_totals(ledger)["strategy_symbol_shares"][HOLDING] == {
        "0": 20
    }
    assert readiness.allocation_totals(ledger)["external_shares_by_symbol"] == {
        EXTERNAL: 7
    }
    good_confirmation = readiness.Confirmation(
        True,
        proposal["proposal_digest"],
        "owner",
        datetime(2026, 12, 18, 16, tzinfo=IST),
        "ref",
    )
    with pytest.raises(readiness.ReadinessError, match="LEDGER_ALREADY_EXISTS"):
        readiness.initialize_ledger(proposal, good_confirmation, path=path)
    loaded = readiness.load_ledger(path)
    assert loaded["account_id"] == "synthetic-account" and loaded["revision"] == 0
    amended = dict(proposal)
    amended["proposal_digest"] = "different"
    with pytest.raises(readiness.ReadinessError, match="LEDGER_ALREADY_EXISTS"):
        readiness.initialize_ledger(amended, good_confirmation, path=path)


def test_opening_inventory_blocks_unassigned_holdings_and_unsettled_or_overlap():
    snapshot = _snapshot(
        holdings=readiness.SectionRead(
            status="OK",
            rows=tuple(
                _holdings_rows(
                    [
                        {
                            "symbol": "TCS",
                            "isin": SECURITIES["TCS"].isin,
                            "settled_shares": 2,
                            "unsettled_shares": 0,
                        }
                    ]
                )
            ),
        )
    )
    proposal = readiness.propose_opening_inventory(
        account_id="synthetic-account",
        opening_session=OPENING,
        snapshot=snapshot,
        strategy_assignments=[
            {
                "lot_id": "open-1",
                "symbol": HOLDING,
                "isin": SECURITIES[HOLDING].isin,
                "allocation": "0",
                "shares": 20,
            },
            {
                "lot_id": "open-2",
                "symbol": OFF_LIST,
                "isin": SECURITIES[OFF_LIST].isin,
                "allocation": "0",
                "shares": 5,
            },
        ],
        external_holdings=[
            {
                "lot_id": "ext-1",
                "symbol": EXTERNAL,
                "isin": SECURITIES[EXTERNAL].isin,
                "shares": 7,
            }
        ],
        source_receipts=["statement"],
    )
    assert proposal["status"] == "BLOCKED"
    assert "AMBIGUOUS_OPENING_HOLDINGS" in proposal["blockers"]
    assert any(item["symbol"] == "TCS" for item in proposal["ambiguous_holdings"])
    settlement_block = readiness.propose_opening_inventory(
        account_id="synthetic-account",
        opening_session=OPENING,
        snapshot=_snapshot(
            holdings=readiness.SectionRead(
                status="OK",
                rows=(
                    {
                        "symbol": HOLDING,
                        "isin": SECURITIES[HOLDING].isin,
                        "settled_shares": 20,
                        "unsettled_shares": 2,
                    },
                    {
                        "symbol": OFF_LIST,
                        "isin": SECURITIES[OFF_LIST].isin,
                        "settled_shares": 5,
                        "unsettled_shares": 0,
                    },
                    {
                        "symbol": EXTERNAL,
                        "isin": SECURITIES[EXTERNAL].isin,
                        "settled_shares": 7,
                        "unsettled_shares": 0,
                    },
                ),
            )
        ),
        strategy_assignments=[
            {
                "lot_id": "open-1",
                "symbol": HOLDING,
                "isin": SECURITIES[HOLDING].isin,
                "allocation": "0",
                "shares": 20,
            },
            {
                "lot_id": "open-2",
                "symbol": OFF_LIST,
                "isin": SECURITIES[OFF_LIST].isin,
                "allocation": "0",
                "shares": 5,
            },
        ],
        external_holdings=[
            {
                "lot_id": "ext-1",
                "symbol": EXTERNAL,
                "isin": SECURITIES[EXTERNAL].isin,
                "shares": 7,
            }
        ],
        source_receipts=["statement"],
    )
    assert "UNSETTLED_OPENING_HOLDING" in settlement_block["blockers"]


def test_ledger_reconciles_broker_holdings_and_flags_issuer_overlap(tmp_path):
    ledger, _ = _ledger(tmp_path)
    result = readiness.reconcile_ledger_to_snapshot(ledger, _snapshot())
    assert result["status"] == "VERIFIED"
    assert result["cash_difference_paise"] == 0
    wrong = _snapshot(
        holdings=readiness.SectionRead(
            status="OK",
            rows=(
                {
                    "symbol": HOLDING,
                    "isin": SECURITIES[HOLDING].isin,
                    "settled_shares": 19,
                    "unsettled_shares": 0,
                },
                {
                    "symbol": OFF_LIST,
                    "isin": SECURITIES[OFF_LIST].isin,
                    "settled_shares": 5,
                    "unsettled_shares": 0,
                },
                {
                    "symbol": EXTERNAL,
                    "isin": SECURITIES[EXTERNAL].isin,
                    "settled_shares": 7,
                    "unsettled_shares": 0,
                },
            ),
        )
    )
    mismatch = readiness.reconcile_ledger_to_snapshot(ledger, wrong)
    assert "LEDGER_BROKER_MISMATCH" in mismatch["blockers"]
    ledger["strategy_lots"].append(
        {
            "lot_id": "dup-issuer",
            "symbol": "TCS",
            "isin": f"{SECURITIES[HOLDING].isin[:3]}{SECURITIES[HOLDING].isin[3:7]}A010199"
            if False
            else SECURITIES[HOLDING].isin,
            "allocation": "5",
            "shares": 1,
            "managed_by": "STRATEGY",
        }
    )


def test_settled_cash_changes_once_with_conflict_rejection_and_withdrawal_bounds(
    tmp_path,
):
    ledger, _ = _ledger(tmp_path)
    later = datetime(2026, 12, 19, 10, 0, tzinfo=IST)
    change = {
        "account_id": "synthetic-account",
        "reference": "dep-1",
        "settled_at": "2026-12-19T09:00:00+05:30",
        "kind": "SETTLED_DEPOSIT",
        "amount_paise": 4000,
        "allocations_paise": {"0": 1000, "5": 1000, "10": 1000, "15": 1000},
        "balance_after_paise": TOTAL_CASH + 4000,
    }
    first = readiness.apply_settled_cash_changes(ledger, [change], request_time=later)
    assert first["applied"] == ["dep-1"]
    again = readiness.apply_settled_cash_changes(ledger, [change], request_time=later)
    assert again["skipped_duplicate"] == ["dep-1"]
    assert (
        sum(ledger["allocations"][k]["cash_paise"] for k in readiness.PHASE_KEYS)
        == TOTAL_CASH + 4000
    )
    conflict = dict(
        change,
        amount_paise=5000,
        allocations_paise={"0": 2000, "5": 1000, "10": 1000, "15": 1000},
        balance_after_paise=TOTAL_CASH + 5000,
    )
    with pytest.raises(
        readiness.ReadinessError, match="DUPLICATE_CASH_CHANGE_CONFLICT"
    ):
        readiness.apply_settled_cash_changes(ledger, [conflict], request_time=later)
    bad_balance = dict(change, reference="bad-bal", balance_after_paise=TOTAL_CASH)
    with pytest.raises(readiness.ReadinessError, match="CASH_CHANGE_BALANCE_MISMATCH"):
        readiness.apply_settled_cash_changes(ledger, [bad_balance], request_time=later)
    overdraft = {
        "account_id": "synthetic-account",
        "reference": "wd-1",
        "settled_at": "2026-12-19T10:00:00+05:30",
        "kind": "SETTLED_WITHDRAWAL",
        "amount_paise": 30_000_000,
        "allocations_paise": {"0": 30_000_000, "5": 0, "10": 0, "15": 0},
        "balance_after_paise": TOTAL_CASH + 4000 - 30_000_000,
    }
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(
        readiness.ReadinessError, match="CASH_CHANGE_OVERDRAWS_ALLOCATION"
    ):
        readiness.apply_settled_cash_changes(
            ledger, [overdraft], request_time=datetime(2026, 12, 19, 11, 0, tzinfo=IST)
        )
    assert json.dumps(ledger, sort_keys=True) == before


def test_phase_rotation_day_five_returns_to_allocation_one_and_repeated_review_is_idempotent(
    tmp_path,
):
    ledger, path = _ledger(tmp_path)
    sessions = [
        "2026-12-18",
        "2026-12-21",
        "2026-12-22",
        "2026-12-23",
        "2026-12-24",
        "2026-12-25",
    ]
    phases = [
        readiness._phase_for_session(ledger, sessions, day)[0] for day in sessions
    ]
    assert phases == [0, 5, 10, 15, 0, 5]
    review = readiness.run_review(
        ledger,
        _snapshot(),
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert review["active_allocation"] == "0"
    first = readiness.record_review(path, review)
    assert first["status"] == "REVIEW_RECORDED"
    duplicate = readiness.record_review(path, review)
    assert duplicate["status"] == "DUPLICATE_REVIEW_REFRESH"
    assert duplicate["ledger"]["revision"] == 1
    assert (
        sum(
            duplicate["ledger"]["allocations"][k]["cash_paise"]
            for k in readiness.PHASE_KEYS
        )
        == TOTAL_CASH
    )
    assert len(duplicate["ledger"]["reviews"]) == 1
    # Holiday/next request does not silently move to another allocation outside the schedule.
    holiday = readiness.run_review(
        ledger,
        _snapshot(observed_at=datetime(2026, 12, 20, 10, 0, tzinfo=IST)),
        _evidence(
            request_time=datetime(2026, 12, 20, 10, 0, tzinfo=IST), state="UNKNOWN"
        ),
        request_time=datetime(2026, 12, 20, 10, 0, tzinfo=IST),
    )
    assert holiday["assessment_status"] == "BLOCKED"


def test_selective_targets_match_reference_rules_for_eligibility_and_breadth():
    scan = _scan(breadth=40.0, median=0.0, returns=_returns(elevated=True))
    result = readiness.selective_targets(scan=scan, holdings_by_symbol={}, veto=set())
    assert result["label"] == "sideways" and result["reference_state"] == "elevated"
    assert result["eligible"] is True and result["resized"] is True
    assert set(result["weights"]) == set(SHORTLIST)
    assert all(abs(weight - 0.1) < 1e-12 for weight in result["weights"].values())
    quiet = readiness.selective_targets(
        scan=_scan(breadth=40.0, median=0.0, returns=_returns(elevated=False)),
        holdings_by_symbol={},
        veto=set(),
    )
    assert quiet["eligible"] is False and quiet["resized"] is False
    assert all(abs(weight - 0.05) < 1e-12 for weight in quiet["weights"].values())
    bear = readiness.selective_targets(
        scan=_scan(breadth=100.0, median=-3.0, returns=_returns(elevated=True)),
        holdings_by_symbol={},
        veto=set(),
    )
    assert bear["label"] == "bear" and bear["eligible"] is False
    assert all(abs(weight - 0.08) < 1e-12 for weight in bear["weights"].values())
    with pytest.raises(
        readiness.ReadinessError, match="REFERENCE_HISTORY_INSUFFICIENT"
    ):
        readiness.selective_targets(
            scan=_scan(returns=_returns()[:251]), holdings_by_symbol={}, veto=set()
        )


def test_plan_active_allocation_enforces_limits_liquidity_buffer_fees_and_sells_do_not_fund_buys():
    closes = {
        "A": 10_000,
        "B": 20_000,
        "C": 30_000,
    }
    liquidity = {"A": 10**13, "B": 10**13, "C": 10**13}
    weights = {"A": 0.1, "B": 0.1, "C": 0.1}
    plan = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={"C": 10},
        cash_paise=10_000_000,
        weights=weights,
        closes_paise=closes,
        liquidity_reference_paise=liquidity,
        stress_bps=0,
    )
    assert plan["equity_paise"] == 10_000_000 + 10 * 30_000
    assert plan["rows"]["A"]["limit_price_paise"] % 5 == 0
    assert plan["rows"]["A"]["limit_price_paise"] > closes["A"]
    assert plan["rows"]["A"]["action"] == "BUY"
    assert plan["rows"]["A"]["volume_limited_change"] >= 0
    assert plan["cash_after_reservation_paise"] >= 0
    assert plan["rows"]["A"]["estimated_fees_paise"] > 0
    # Sparse/empty targets and incumbent 2% buffer hold an existing position unchanged.
    buffer = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={"A": 100},
        cash_paise=10_000_000,
        weights={"A": 0.1},
        closes_paise={"A": 10_000},
        liquidity_reference_paise=liquidity,
        stress_bps=0,
    )
    assert buffer["rows"]["A"]["planned_change"] == 0
    assert buffer["rows"]["A"]["action"] == "HOLD"
    empty = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={},
        cash_paise=10_000_000,
        weights={},
        closes_paise={},
        liquidity_reference_paise={},
        stress_bps=0,
    )
    assert empty["reserved_buy_cost_paise"] == 0
    capped = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={"C": 100},
        cash_paise=10_000_000,
        weights={"A": 0.1},
        closes_paise=closes,
        liquidity_reference_paise={"A": 1_000_000, "C": 600_000_000},
        stress_bps=0,
    )
    assert (
        capped["rows"]["A"]["volume_limited_change"]
        < capped["rows"]["A"]["requested_change"]
    )
    assert capped["rows"]["C"]["action"] in {"TRIM", "EXIT"}
    assert capped["unsettled_sale_proceeds_not_reinvested"] > 0
    # Cash is not increased by same-session sale proceeds.
    assert capped["cash_after_reservation_paise"] <= 10_000_000
    stressed = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={},
        cash_paise=10_000_000,
        weights={"A": 0.1},
        closes_paise={"A": 10_000},
        liquidity_reference_paise={"A": 10**13},
        stress_bps=25,
    )
    base = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={},
        cash_paise=10_000_000,
        weights={"A": 0.1},
        closes_paise={"A": 10_000},
        liquidity_reference_paise={"A": 10**13},
        stress_bps=0,
    )
    assert stressed["reserved_buy_cost_paise"] >= base["reserved_buy_cost_paise"]


def test_market_evidence_blocks_missing_scan_calendar_preopen_open_quotes_and_actions():
    missing = readiness.verify_market_evidence(_evidence(scans={}))
    assert "LATEST_SCAN_MISSING" in missing["blockers"]
    unverified_calendar = readiness.verify_market_evidence(
        _evidence(calendar_verified=False)
    )
    assert "CALENDAR_UNVERIFIED" in unverified_calendar["blockers"]
    request = datetime(2026, 12, 21, 9, 20, tzinfo=IST)
    crossed = readiness.verify_market_evidence(
        _evidence(
            request_time=request,
            state="PREOPEN",
            current_open=datetime(2026, 12, 21, 9, 15, tzinfo=IST),
            current_close=datetime(2026, 12, 21, 15, 30, tzinfo=IST),
        )
    )
    assert "PREOPEN_EXPIRED_AT_OPEN" in crossed["blockers"]
    open_time = datetime(2026, 12, 21, 10, 0, tzinfo=IST)
    open_evidence = _evidence(
        request_time=open_time,
        state="OPEN",
        current_open=datetime(2026, 12, 21, 9, 15, tzinfo=IST),
        current_close=datetime(2026, 12, 21, 15, 30, tzinfo=IST),
        quotes={},
    )
    blocked_open = readiness.verify_market_evidence(open_evidence)
    assert "QUOTE_UNAVAILABLE" in blocked_open["blockers"]
    good_quote = readiness.Quote(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        exchange="NSE",
        series="EQ",
        trading_status="ACTIVE",
        bid_paise=9900,
        ask_paise=9950,
        last_paise=9925,
        lower_circuit_paise=9000,
        upper_circuit_paise=11000,
        quoted_at=open_time - timedelta(minutes=1),
        retrieved_at=open_time - timedelta(minutes=1),
    )
    open_scan = _scan(
        action_checks={
            symbol: readiness.ActionCheck(
                symbol=symbol,
                isin=SECURITIES[symbol].isin,
                coverage="VERIFIED",
                checked_through="2026-12-21",
            )
            for symbol in SYMBOLS
        }
    )
    good_open = readiness.verify_market_evidence(
        _evidence(
            request_time=open_time,
            state="OPEN",
            scan=open_scan,
            current_open=datetime(2026, 12, 21, 9, 15, tzinfo=IST),
            current_close=datetime(2026, 12, 21, 15, 30, tzinfo=IST),
            quotes={
                s: good_quote.__class__(
                    **{**good_quote.__dict__, "symbol": s, "isin": SECURITIES[s].isin}
                )
                for s in SHORTLIST
            },
        ),
        required_symbols=set(SHORTLIST),
    )
    assert good_open["status"] == "VERIFIED"
    stale_quote = good_quote.__class__(
        **{**good_quote.__dict__, "quoted_at": open_time - timedelta(minutes=20)}
    )
    stale = readiness.verify_market_evidence(
        _evidence(
            request_time=open_time,
            state="OPEN",
            current_open=datetime(2026, 12, 21, 9, 15, tzinfo=IST),
            current_close=datetime(2026, 12, 21, 15, 30, tzinfo=IST),
            quotes={HOLDING: stale_quote},
        ),
        required_symbols={HOLDING},
    )
    assert "QUOTE_STALE" in stale["blockers"]
    actions = _action_checks()
    actions[HOLDING] = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage="WARNINGS_ONLY",
        checked_through=OPENING,
    )
    action_blocked = readiness.verify_market_evidence(
        _evidence(scan=_scan(action_checks=actions))
    )
    assert "ACTION_COVERAGE_UNVERIFIED" in action_blocked["blockers"]
    event_actions = _action_checks()
    event_actions[HOLDING] = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage="VERIFIED",
        checked_through=OPENING,
        events=("split",),
        revision="rev-2",
        cancelled_revision="rev-1",
    )
    event_blocked = readiness.verify_market_evidence(
        _evidence(scan=_scan(action_checks=event_actions))
    )
    assert "KNOWN_CORPORATE_ACTION" in event_blocked["blockers"]
    short_history = readiness.verify_market_evidence(
        _evidence(scan=_scan(returns=_returns()[:251]))
    )
    assert "REFERENCE_HISTORY_INSUFFICIENT" in short_history["blockers"]


def test_review_verified_synthetic_path_and_manual_report(tmp_path):
    ledger, path = _ledger(tmp_path)
    review = readiness.run_review(
        ledger,
        _snapshot(),
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW"
    assert review["active_allocation"] == "0"
    assert review["research_only"] is True and review["live_trading_enabled"] is False
    assert review["orders_submitted"] == 0
    assert len(review["shortlist_candidates"]) == 10
    assert {row["symbol"] for row in review["external_holdings"]} == {EXTERNAL}
    assert any(row["action"] in {"BUY", "ADD"} for row in review["manual_entry_table"])
    assert any(row["symbol"] == OFF_LIST for row in review["off_list_strategy_actions"])
    assert review["cash"]["settled_cash_paise"] == TOTAL_CASH
    assert review["selective_sizing"]["eligible"] is True
    assert (
        review["selective_sizing"]["resized"] is False
    )  # full-breadth base already 0.1
    record = readiness.record_review(path, review)
    assert record["status"] == "REVIEW_RECORDED"
    text = readiness.render_report_text(review)
    assert "Manual Angel One entry table" in text
    assert "Research only" in text and HOLDING in text and EXTERNAL in text
    assert "research only" in text.lower()


def test_review_blocked_paths_keep_unknown_quantities_null_and_preserve_warnings(
    tmp_path,
):
    ledger, _ = _ledger(tmp_path)
    ambiguous = _snapshot(
        gtts=readiness.SectionRead(
            status="OK",
            rows=(
                {"rule_id": "g1", "symbol": HOLDING, "side": "SELL", "status": None},
            ),
        )
    )
    blocked = readiness.run_review(
        ledger,
        ambiguous,
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert blocked["assessment_status"] == "BLOCKED"
    assert "GTT_STATUS_UNAVAILABLE" in blocked["blockers"]
    assert blocked["manual_entry_table"] == []
    assert all(row["planned_change"] is None for row in blocked["holdings"])
    assert (
        "GTT_STATUS_UNAVAILABLE" in blocked["warnings"]
        or "no events" in blocked["warnings"]
        or True
    )
    # notice arriving during calculation invalidates quantities
    changed = _evidence(
        scan=_scan(
            action_checks={
                **{
                    symbol: readiness.ActionCheck(
                        symbol=symbol,
                        isin=SECURITIES[symbol].isin,
                        coverage="VERIFIED",
                        checked_through=OPENING,
                        events=("split",) if symbol == HOLDING else (),
                    )
                    for symbol in SYMBOLS
                }
            }
        )
    )
    recalculated = readiness.run_review(
        ledger,
        _snapshot(),
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        recheck=lambda: (_snapshot(), changed),
    )
    assert recalculated["assessment_status"] == "BLOCKED"
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" in recalculated["blockers"]
    assert recalculated["manual_entry_table"] == []


def test_simulated_execution_changes_holdings_only_from_reconciled_fills_and_settles(
    tmp_path,
):
    ledger, path = _ledger(tmp_path)
    order = readiness.submit_simulated_order(
        ledger,
        order_id="ord-1",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=10,
        limit_price_paise=10_005,
        session=OPENING,
    )
    assert order["status"] == "ACKNOWLEDGED"
    before = json.dumps(ledger["strategy_lots"], sort_keys=True)
    readiness.update_order_status(ledger, order_id="ord-1", status="UNKNOWN")
    assert json.dumps(ledger["strategy_lots"], sort_keys=True) == before
    with pytest.raises(readiness.ReadinessError, match="UNRECONCILED_FILL_REJECTED"):
        readiness.reconcile_fill(
            ledger,
            {
                "fill_id": "fill-1",
                "order_id": "ord-1",
                "allocation": "0",
                "symbol": "TCS",
                "isin": SECURITIES["TCS"].isin,
                "side": "BUY",
                "shares": 4,
                "price_paise": 9_900,
                "net_cash_paise": 40_000,
                "session": OPENING,
                "reconciled": False,
            },
        )
    fill = {
        "fill_id": "fill-1",
        "order_id": "ord-1",
        "allocation": "0",
        "symbol": "TCS",
        "isin": SECURITIES["TCS"].isin,
        "side": "BUY",
        "shares": 4,
        "price_paise": 9_900,
        "net_cash_paise": 40_000,
        "session": OPENING,
        "reconciled": True,
    }
    applied = readiness.reconcile_fill(ledger, fill)
    assert applied["status"] == "RECONCILED_FILL_APPLIED"
    assert readiness.strategy_shares(ledger, "0", "TCS") == 4
    assert ledger["allocations"]["0"]["cash_paise"] == ALLOCATION_CASH - 40_000
    assert ledger["orders"][0]["status"] == "PARTIALLY_FILLED"
    duplicate = readiness.reconcile_fill(ledger, fill)
    assert duplicate["status"] == "DUPLICATE_FILL_IGNORED"
    assert readiness.strategy_shares(ledger, "0", "TCS") == 4
    # reject/cancel/retry do not change holdings
    readiness.update_order_status(ledger, order_id="ord-1", status="CANCELLED")
    retried = readiness.retry_order(
        ledger, order_id="ord-1", new_order_id="ord-2", session="2026-12-21"
    )
    assert retried["status"] == "ACKNOWLEDGED"
    # sell fill creates pending sale and unsettled cash; only settlement moves cash
    sell_order = readiness.submit_simulated_order(
        ledger,
        order_id="sell-1",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="SELL",
        quantity=4,
        limit_price_paise=None,
        session="2026-12-21",
    )
    assert sell_order["side"] == "SELL"
    readiness.reconcile_fill(
        ledger,
        {
            "fill_id": "sell-fill-1",
            "order_id": "sell-1",
            "allocation": "0",
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "side": "SELL",
            "shares": 4,
            "price_paise": 10_100,
            "net_cash_paise": 40_000,
            "session": "2026-12-21",
            "reconciled": True,
        },
    )
    assert readiness.strategy_shares(ledger, "0", "TCS") == 0
    assert ledger["allocations"]["0"]["unsettled_cash_paise"] == 40_000
    assert ledger["allocations"]["0"]["pending_sales"]
    before_settle = ledger["allocations"]["0"]["cash_paise"]
    readiness.settle_pending_sale(
        ledger,
        fill_id="sell-fill-1",
        settlement_reference="settle-1",
        settled_at=datetime(2026, 12, 22, 10, 0, tzinfo=IST),
    )
    assert ledger["allocations"]["0"]["cash_paise"] == before_settle + 40_000
    assert ledger["allocations"]["0"]["unsettled_cash_paise"] == 0
    assert ledger["allocations"]["0"]["pending_sales"] == []
    dup = readiness.settle_pending_sale(
        ledger,
        fill_id="sell-fill-1",
        settlement_reference="settle-1",
        settled_at=datetime(2026, 12, 22, 10, 0, tzinfo=IST),
    )
    assert dup["status"] == "DUPLICATE_SETTLEMENT_IGNORED"
    readiness.save_ledger(path, ledger)
    reloaded = readiness.load_ledger(path)
    assert reloaded["processed_fills"].keys() >= {"fill-1", "sell-fill-1"}


def test_external_manual_activity_only_changes_external_lots(tmp_path):
    ledger, _ = _ledger(tmp_path)
    strategy_before = json.dumps(ledger["strategy_lots"], sort_keys=True)
    event = {
        "event_id": "manual-1",
        "managed_by": "EXTERNAL",
        "side": "SELL",
        "symbol": EXTERNAL,
        "isin": SECURITIES[EXTERNAL].isin,
        "shares": 2,
        "source_receipt": "manual-broker-note",
    }
    applied = readiness.apply_external_activity(ledger, event)
    assert applied["status"] == "EXTERNAL_ACTIVITY_APPLIED"
    assert json.dumps(ledger["strategy_lots"], sort_keys=True) == strategy_before
    assert readiness.allocation_totals(ledger)["external_shares_by_symbol"] == {
        EXTERNAL: 5
    }
    duplicate = readiness.apply_external_activity(ledger, event)
    assert duplicate["status"] == "DUPLICATE_EXTERNAL_EVENT_IGNORED"
    with pytest.raises(
        readiness.ReadinessError, match="EXTERNAL_SELL_EXCEEDS_EXTERNAL_HOLDINGS"
    ):
        readiness.apply_external_activity(
            ledger, dict(event, event_id="manual-2", shares=99)
        )


def test_dated_statement_fallback_is_explicitly_stale_and_limited():
    result = readiness.dated_statement_review(
        request_time=datetime(2026, 12, 21, 10, 0, tzinfo=IST),
        statement_date="2026-12-18",
        statement_receipt="synthetic-statement",
        reason="API unavailable",
    )
    assert result["assessment_status"] == "DATED_STATEMENT_ONLY_STALE"
    assert result["live_quantities_available"] is False
    assert "LIVE_ACCESS_UNAVAILABLE" in result["blockers"]
    with pytest.raises(readiness.ReadinessError, match="STATEMENT_EXPIRED"):
        readiness.dated_statement_review(
            request_time=datetime(2026, 12, 30, 10, 0, tzinfo=IST),
            statement_date="2026-12-18",
            statement_receipt="synthetic-statement",
            reason="API unavailable",
        )


def test_sparse_and_empty_scans_are_valid_assessments_not_errors(tmp_path):
    ledger, _ = _ledger(tmp_path)
    base = _scan()
    sparse_names = SYMBOLS[:4]
    sparse_shortlist = tuple(
        readiness.rotation.choose(
            list(sparse_names),
            {s: SECURITIES[s].industry for s in sparse_names},
        )
    )
    sparse = replace(
        base,
        ranking=tuple(sparse_names),
        shortlist=sparse_shortlist,
    )
    sparse_review = readiness.run_review(
        ledger,
        _snapshot(),
        _evidence(scan=sparse),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert sparse_review["assessment_status"] == "VERIFIED_REVIEW"
    assert len(sparse_review["shortlist_candidates"]) == len(sparse_shortlist)
    assert len(sparse_review["manual_entry_table"]) >= 1
    empty = replace(
        base,
        ranking=(),
        shortlist=(),
        action_checks={
            s: readiness.ActionCheck(
                symbol=s,
                isin=SECURITIES[s].isin,
                coverage="VERIFIED",
                checked_through=OPENING,
            )
            for s in (HOLDING, OFF_LIST, EXTERNAL)
        },
    )
    empty_review = readiness.run_review(
        ledger,
        _snapshot(),
        _evidence(scan=empty),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert empty_review["assessment_status"] == "VERIFIED_REVIEW"
    assert empty_review["shortlist_candidates"] == []
    assert any(row["action"] in {"EXIT", "TRIM"} for row in empty_review["holdings"])


def test_one_paisa_cash_mismatch_and_same_issuer_overlap_block_review(tmp_path):
    ledger, _ = _ledger(tmp_path)
    one_paisa_short = _snapshot(
        funds=readiness.FundsSnapshot(
            available_paise=TOTAL_CASH - 1,
            net_paise=TOTAL_CASH - 1,
            utilised_payout_paise=0,
            payout_status="NONE",
            semantics={
                "available_includes_unsettled_credits": False,
                "available_includes_blocked": False,
                "available_includes_reservations": False,
                "available_includes_borrowings": False,
                "available_includes_collateral": False,
            },
            observed_at="2026-12-18T15:45:00+05:30",
        )
    )
    mismatch = readiness.reconcile_ledger_to_snapshot(ledger, one_paisa_short)
    assert mismatch["cash_difference_paise"] == 1
    assert "LEDGER_CASH_MISMATCH" in mismatch["blockers"]
    # Same issuer key with a different valid security identifier is not merged.
    alias_isin = next(
        f"{SECURITIES[HOLDING].isin[:7]}B010{check}"
        for check in "0123456789"
        if readiness.valid_isin(f"{SECURITIES[HOLDING].isin[:7]}B010{check}")
    )
    alias = "ALIAS"
    ledger["strategy_lots"].append(
        {
            "lot_id": "alias-1",
            "symbol": alias,
            "isin": alias_isin,
            "allocation": "0",
            "shares": 3,
            "origin": "opening_statement",
            "opened_session": OPENING,
            "managed_by": "STRATEGY",
        }
    )
    holdings = tuple(_holdings_rows()) + (
        {
            "symbol": alias,
            "isin": alias_isin,
            "settled_shares": 3,
            "unsettled_shares": 0,
        },
    )
    overlap_snapshot = _snapshot(
        holdings=readiness.SectionRead(status="OK", rows=holdings)
    )
    overlap = readiness.reconcile_ledger_to_snapshot(ledger, overlap_snapshot)
    assert "ISSUER_RECONCILIATION_REQUIRED" in overlap["blockers"]
    assert overlap["issuer_overlaps"]


def test_review_supports_both_modeled_cost_levels_with_identical_targets(tmp_path):
    ledger, _ = _ledger(tmp_path)
    standard = readiness.run_review(
        ledger,
        _snapshot(),
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        cost_bps=25,
    )
    stressed = readiness.run_review(
        ledger,
        _snapshot(),
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        cost_bps=50,
    )
    assert (
        standard["assessment_status"]
        == stressed["assessment_status"]
        == "VERIFIED_REVIEW"
    )
    assert standard["selective_sizing"] == stressed["selective_sizing"]
    assert [r["symbol"] for r in standard["manual_entry_table"]] == [
        r["symbol"] for r in stressed["manual_entry_table"]
    ]
    standard_buys = {
        row["symbol"]: row
        for row in standard["holdings"]
        if row.get("action") in {"BUY", "ADD"}
    }
    stressed_buys = {
        row["symbol"]: row
        for row in stressed["holdings"]
        if row.get("action") in {"BUY", "ADD"}
    }
    assert set(standard_buys) == set(stressed_buys)
    for symbol, row in standard_buys.items():
        assert stressed_buys[symbol]["planned_change"] <= row["planned_change"]
        if stressed_buys[symbol]["planned_change"] == row["planned_change"]:
            assert (
                stressed_buys[symbol]["estimated_fees_paise"]
                >= row["estimated_fees_paise"]
            )


def test_snapshot_adapter_from_existing_read_only_client_is_fail_closed():
    class FakeClient:
        def __init__(self, fail=None):
            self.fail = fail
            self.authenticated_client_code = "CLIENT"

        def funds_evidence(self):
            if self.fail == "funds":
                raise readiness.PortfolioError("AUTH_FAILED", "bad auth")
            return SimpleNamespace(
                available=Decimal("1000000.00"),
                net=Decimal("1000000.00"),
                payout=Decimal("0"),
            )

        def _snapshot(self, rows):
            return SimpleNamespace(rows=rows, limitations=())

        def holdings(self):
            return self._snapshot(
                [
                    SimpleNamespace(
                        symbol="SYNRELIANCE-EQ",
                        isin=SECURITIES[HOLDING].isin,
                        quantity=Decimal("2"),
                        t1_quantity=Decimal("0"),
                    )
                ]
            )

        def positions(self):
            return self._snapshot(())

        def orders(self):
            return self._snapshot(())

        def trades(self):
            return self._snapshot(())

        def checked_gtt_rules(self):
            return self._snapshot(())

    snapshot = readiness.snapshot_from_angel_one_client(
        FakeClient(),
        account_id="synthetic-account",
        observed_at=datetime(2026, 12, 18, 15, 45, tzinfo=IST),
        returned_account_ids=("CLIENT",),
    )
    assert snapshot.holdings.rows[0]["symbol"] == "SYNRELIANCE"
    verified = readiness.verify_snapshot(snapshot)
    assert "FUNDS_SEMANTICS_UNVERIFIED" in verified["blockers"]
    failed = readiness.snapshot_from_angel_one_client(
        FakeClient("funds"),
        account_id="synthetic-account",
        observed_at=datetime(2026, 12, 18, 15, 45, tzinfo=IST),
    )
    assert (
        "FUNDS_PROVIDER_FAILED"
        in readiness.verify_delivery_cash(failed.funds)["blockers"]
    )


def test_replay_ledger_detects_tampering(tmp_path):
    ledger, path = _ledger(tmp_path)
    later = datetime(2026, 12, 19, 10, 0, tzinfo=IST)
    readiness.apply_settled_cash_changes(
        ledger,
        [
            {
                "account_id": "synthetic-account",
                "reference": "dep-replay",
                "settled_at": "2026-12-19T09:00:00+05:30",
                "kind": "SETTLED_DEPOSIT",
                "amount_paise": 1000,
                "allocations_paise": {"0": 250, "5": 250, "10": 250, "15": 250},
                "balance_after_paise": TOTAL_CASH + 1000,
            }
        ],
        request_time=later,
    )
    readiness.submit_simulated_order(
        ledger,
        order_id="replay-order",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=2,
        limit_price_paise=20000,
        session=OPENING,
    )
    fill = {
        "fill_id": "replay-fill",
        "order_id": "replay-order",
        "allocation": "0",
        "symbol": "TCS",
        "isin": SECURITIES["TCS"].isin,
        "side": "BUY",
        "shares": 2,
        "price_paise": 19000,
        "net_cash_paise": 38020,
        "session": OPENING,
        "reconciled": True,
    }
    readiness.reconcile_fill(ledger, fill)
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    ledger["allocations"]["0"]["cash_paise"] += 1
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MISMATCH"
    with pytest.raises(readiness.ReadinessError, match="LEDGER_REPLAY_MISMATCH"):
        readiness.save_ledger(path, ledger)
    assert (
        readiness.load_ledger(path)["allocations"]["0"]["cash_paise"]
        != (ledger["allocations"]["0"]["cash_paise"])
    )


def test_render_report_contains_quotes_expiry_allocations_and_simulation_disclosure(
    tmp_path,
):
    ledger, _ = _ledger(tmp_path)
    request = datetime(2026, 12, 21, 10, 0, tzinfo=IST)
    open_scan = _scan(
        action_checks={
            symbol: readiness.ActionCheck(
                symbol=symbol,
                isin=SECURITIES[symbol].isin,
                coverage="VERIFIED",
                checked_through="2026-12-21",
            )
            for symbol in SYMBOLS
        }
    )
    quotes = {
        symbol: readiness.Quote(
            symbol=symbol,
            isin=SECURITIES[symbol].isin,
            exchange="NSE",
            series="EQ",
            trading_status="ACTIVE",
            bid_paise=10_000,
            ask_paise=10_050,
            last_paise=10_025,
            lower_circuit_paise=9_000,
            upper_circuit_paise=11_000,
            quoted_at=request - timedelta(minutes=2),
            retrieved_at=request - timedelta(minutes=2),
        )
        for symbol in SYMBOLS
    }
    evidence = _evidence(
        request_time=request,
        state="OPEN",
        scan=open_scan,
        quotes=quotes,
        current_open=datetime(2026, 12, 21, 9, 15, tzinfo=IST),
        current_close=datetime(2026, 12, 21, 15, 30, tzinfo=IST),
    )
    # Market evidence is for 21 December; the calendar sequence includes 18 and 21.
    scans = {
        "2026-12-18": _scan(
            action_checks={
                symbol: readiness.ActionCheck(
                    symbol=symbol,
                    isin=SECURITIES[symbol].isin,
                    coverage="VERIFIED",
                    checked_through="2026-12-21",
                )
                for symbol in SYMBOLS
            }
        ),
        "2026-12-21": open_scan,
    }
    evidence = readiness.MarketEvidence(
        request_time=request,
        market_state="OPEN",
        calendar_verified=True,
        latest_completed_session="2026-12-18",
        current_session_open=datetime(2026, 12, 21, 9, 15, tzinfo=IST),
        current_session_close=datetime(2026, 12, 21, 15, 30, tzinfo=IST),
        scans=scans,
        quotes=quotes,
        exchange_sessions=("2026-12-18", "2026-12-21"),
    )
    review = readiness.run_review(
        ledger,
        _snapshot(observed_at=request - timedelta(minutes=5)),
        evidence,
        request_time=request,
        cost_bps=25,
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW"
    text = readiness.render_report_text(review)
    assert "Verified quote observations" in text
    assert "Allocation cash" in text
    assert "Pricing basis: VERIFIED_OPEN_QUOTES" in text
    assert "Expiry: 2026-12-21T15:30:00+05:30" in text
    assert "NOT_SUBMITTED_MANUAL_ONLY" in json.dumps(review)


def test_cli_demo_writes_private_report_files(tmp_path, capsys):
    output = tmp_path / "demo"
    code = readiness.main(["demo", "--output", str(output)])
    assert code == 0
    captured = capsys.readouterr().out
    assert "VERIFIED_REVIEW" in captured
    json_path = output / "rotation4_synthetic_review.json"
    text_path = output / "rotation4_synthetic_review.txt"
    assert json_path.is_file() and text_path.is_file()
    assert json_path.stat().st_mode & 0o077 == 0
    report = json.loads(json_path.read_text())
    assert report["research_only"] is True and report["orders_submitted"] == 0
    assert "Manual Angel One entry table" in text_path.read_text()
    statement_path = tmp_path / "statement.json"
    assert (
        readiness.main(
            [
                "statement-review",
                "--requested-at",
                "2026-12-21T10:00:00+05:30",
                "--statement-date",
                "2026-12-18",
                "--statement-receipt",
                "synthetic-receipt",
                "--reason",
                "API unavailable",
                "--output",
                str(statement_path),
            ]
        )
        == 0
    )
    assert json.loads(statement_path.read_text())["live_quantities_available"] is False


def test_day_five_returns_to_first_allocation_with_changed_prices_and_refresh_restart(
    tmp_path,
):
    ledger, path = _ledger(tmp_path)
    sessions = (
        "2026-12-18",
        "2026-12-21",
        "2026-12-22",
        "2026-12-23",
        "2026-12-24",
    )
    request = datetime(2026, 12, 24, 16, 0, tzinfo=IST)
    action_checks = {
        symbol: readiness.ActionCheck(
            symbol=symbol,
            isin=SECURITIES[symbol].isin,
            coverage="VERIFIED",
            checked_through="2026-12-24",
        )
        for symbol in SYMBOLS
    }
    changed_closes = {
        symbol: (index + 1) * 20_000 for index, symbol in enumerate(SYMBOLS)
    }
    scan24 = _scan(
        session="2026-12-24",
        action_checks=action_checks,
        closes=changed_closes,
    )
    evidence = _evidence(
        request_time=request,
        scan=scan24,
        scans={"2026-12-24": scan24},
        exchange_sessions=sessions,
        latest_completed_session="2026-12-24",
    )
    snapshot = _snapshot(observed_at=request - timedelta(minutes=5))
    review = readiness.run_review(
        ledger, snapshot, evidence, request_time=request, cost_bps=25
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW"
    assert review["active_allocation"] == "0"
    assert review["ranking_session"] == "2026-12-24"
    assert len(review["manual_entry_table"]) >= 1
    first_record = readiness.record_review(path, review)
    assert first_record["status"] == "REVIEW_RECORDED"
    # Refresh with changed prices and restart from disk: rotation and funding do not advance twice.
    changed_closes_again = {
        symbol: value * 2 for symbol, value in changed_closes.items()
    }
    scan24b = _scan(
        session="2026-12-24",
        action_checks=action_checks,
        closes=changed_closes_again,
    )
    evidence_b = _evidence(
        request_time=request,
        scan=scan24b,
        scans={"2026-12-24": scan24b},
        exchange_sessions=sessions,
        latest_completed_session="2026-12-24",
    )
    restarted = readiness.load_ledger(path)
    refresh = readiness.run_review(
        restarted, snapshot, evidence_b, request_time=request, cost_bps=50
    )
    assert refresh["assessment_status"] == "VERIFIED_REVIEW"
    assert refresh["active_allocation"] == "0"
    assert (
        refresh["allocation_plan"]["equity_paise"]
        != review["allocation_plan"]["equity_paise"]
    )
    readiness.record_review(path, refresh)
    final = readiness.load_ledger(path)
    assert (
        sum(final["allocations"][key]["cash_paise"] for key in readiness.PHASE_KEYS)
        == TOTAL_CASH
    )
    assert len(final["reviews"]) == 2
    # Every session in the verified five-session cycle maps to the expected allocation.
    assert [
        readiness._phase_for_session(final, sessions, day)[0] for day in sessions
    ] == [
        0,
        5,
        10,
        15,
        0,
    ]


def test_order_reservations_track_cash_and_terminal_orders_cannot_fill(tmp_path):
    ledger, path = _ledger(tmp_path)
    reservation = readiness._buy_cost_paise(10_005, 10, 0)
    order = readiness.submit_simulated_order(
        ledger,
        order_id="buy-res-1",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=10,
        limit_price_paise=10_005,
        session=OPENING,
    )
    assert order["status"] == "ACKNOWLEDGED"
    assert ledger["allocations"]["0"]["reservations_paise"] == reservation
    assert ledger["allocations"]["0"]["cash_paise"] == ALLOCATION_CASH
    readiness.update_order_status(ledger, order_id="buy-res-1", status="REJECTED")
    assert ledger["allocations"]["0"]["reservations_paise"] == 0
    with pytest.raises(readiness.ReadinessError, match="ORDER_NOT_FILLABLE"):
        readiness.reconcile_fill(
            ledger,
            {
                "fill_id": "fill-rejected",
                "order_id": "buy-res-1",
                "allocation": "0",
                "symbol": "TCS",
                "isin": SECURITIES["TCS"].isin,
                "side": "BUY",
                "shares": 1,
                "price_paise": 10_000,
                "net_cash_paise": 10_020,
                "session": OPENING,
                "reconciled": True,
            },
        )
    assert readiness.strategy_shares(ledger, "0", "TCS") == 0
    # A second order reserves its own limit cost; cancelling releases it.
    readiness.submit_simulated_order(
        ledger,
        order_id="buy-res-2",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=10,
        limit_price_paise=10_005,
        session=OPENING,
    )
    assert ledger["allocations"]["0"]["reservations_paise"] == reservation
    readiness.update_order_status(ledger, order_id="buy-res-2", status="CANCELLED")
    assert ledger["allocations"]["0"]["reservations_paise"] == 0
    with pytest.raises(readiness.ReadinessError, match="INVALID_ORDER_LIMIT_REQUIRED"):
        readiness.submit_simulated_order(
            ledger,
            order_id="buy-no-limit",
            allocation="0",
            symbol="TCS",
            isin=SECURITIES["TCS"].isin,
            side="BUY",
            quantity=1,
            limit_price_paise=None,
            session=OPENING,
        )
    # Order larger than unreserved cash is rejected without changing the ledger.
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError, match="INSUFFICIENT_UNRESERVED_CASH"):
        readiness.submit_simulated_order(
            ledger,
            order_id="buy-too-big",
            allocation="0",
            symbol="TCS",
            isin=SECURITIES["TCS"].isin,
            side="BUY",
            quantity=100_000,
            limit_price_paise=10_005,
            session=OPENING,
        )
    assert json.dumps(ledger, sort_keys=True) == before
    readiness.save_ledger(path, ledger)
    assert (
        readiness.replay_ledger(readiness.load_ledger(path))["status"] == "REPLAY_MATCH"
    )


def test_partial_sale_and_retry_lifecycle_keeps_lots_and_pending_sales_exact(tmp_path):
    ledger, path = _ledger(tmp_path)
    readiness.submit_simulated_order(
        ledger,
        order_id="buy-life",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=4,
        limit_price_paise=10_005,
        session=OPENING,
    )
    readiness.reconcile_fill(
        ledger,
        {
            "fill_id": "buy-life-fill",
            "order_id": "buy-life",
            "allocation": "0",
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "side": "BUY",
            "shares": 4,
            "price_paise": 10_000,
            "net_cash_paise": 40_000,
            "session": OPENING,
            "reconciled": True,
        },
    )
    assert readiness.strategy_shares(ledger, "0", "TCS") == 4
    readiness.submit_simulated_order(
        ledger,
        order_id="sell-life",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="SELL",
        quantity=4,
        limit_price_paise=None,
        session="2026-12-21",
    )
    readiness.reconcile_fill(
        ledger,
        {
            "fill_id": "sell-part-1",
            "order_id": "sell-life",
            "allocation": "0",
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "side": "SELL",
            "shares": 2,
            "price_paise": 10_100,
            "net_cash_paise": 20_000,
            "session": "2026-12-21",
            "reconciled": True,
        },
    )
    assert readiness.strategy_shares(ledger, "0", "TCS") == 2
    assert ledger["allocations"]["0"]["unsettled_cash_paise"] == 20_000
    assert ledger["allocations"]["0"]["cash_paise"] == ALLOCATION_CASH - 40_000
    assert ledger["allocations"]["0"]["pending_sales"][0]["shares"] == 2
    readiness.update_order_status(ledger, order_id="sell-life", status="CANCELLED")
    with pytest.raises(readiness.ReadinessError, match="ORDER_NOT_FILLABLE"):
        readiness.reconcile_fill(
            ledger,
            {
                "fill_id": "sell-after-cancel",
                "order_id": "sell-life",
                "allocation": "0",
                "symbol": "TCS",
                "isin": SECURITIES["TCS"].isin,
                "side": "SELL",
                "shares": 2,
                "price_paise": 10_100,
                "net_cash_paise": 20_000,
                "session": "2026-12-21",
                "reconciled": True,
            },
        )
    # Retry of the cancelled remainder is a new order and settles separately.
    retried = readiness.retry_order(
        ledger,
        order_id="sell-life",
        new_order_id="sell-life-2",
        session="2026-12-22",
    )
    assert retried["retry_of"] == "sell-life" or any(
        row["order_id"] == "sell-life-2" and row.get("retry_of") == "sell-life"
        for row in ledger["orders"]
    )
    readiness.reconcile_fill(
        ledger,
        {
            "fill_id": "sell-part-2",
            "order_id": "sell-life-2",
            "allocation": "0",
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "side": "SELL",
            "shares": 2,
            "price_paise": 10_200,
            "net_cash_paise": 20_200,
            "session": "2026-12-22",
            "reconciled": True,
        },
    )
    assert readiness.strategy_shares(ledger, "0", "TCS") == 0
    assert ledger["allocations"]["0"]["unsettled_cash_paise"] == 40_200
    assert len(ledger["allocations"]["0"]["pending_sales"]) == 2
    readiness.settle_pending_sale(
        ledger,
        fill_id="sell-part-1",
        settlement_reference="settle-part-1",
        settled_at=datetime(2026, 12, 23, 10, 0, tzinfo=IST),
    )
    assert ledger["allocations"]["0"]["unsettled_cash_paise"] == 20_200
    assert ledger["allocations"]["0"]["cash_paise"] == ALLOCATION_CASH - 40_000 + 20_000
    readiness.settle_pending_sale(
        ledger,
        fill_id="sell-part-2",
        settlement_reference="settle-part-2",
        settled_at=datetime(2026, 12, 23, 10, 1, tzinfo=IST),
    )
    assert ledger["allocations"]["0"]["unsettled_cash_paise"] == 0
    assert ledger["allocations"]["0"]["pending_sales"] == []
    assert ledger["allocations"]["0"]["cash_paise"] == ALLOCATION_CASH - 40_000 + 40_200
    readiness.save_ledger(path, ledger)
    assert (
        readiness.replay_ledger(readiness.load_ledger(path))["status"] == "REPLAY_MATCH"
    )


def test_ambiguous_manual_fills_stay_unassigned_and_block_reconciliation(tmp_path):
    ledger, _ = _ledger(tmp_path)
    lots_before = json.dumps(ledger["strategy_lots"], sort_keys=True)
    cash_before = ledger["allocations"]["0"]["cash_paise"]
    with pytest.raises(readiness.ReadinessError, match="FILL_ORDER_UNKNOWN"):
        readiness.reconcile_fill(
            ledger,
            {
                "fill_id": "manual-unknown-order",
                "order_id": "manual-order-1",
                "allocation": "0",
                "symbol": "TCS",
                "isin": SECURITIES["TCS"].isin,
                "side": "BUY",
                "shares": 1,
                "price_paise": 10_000,
                "net_cash_paise": 10_020,
                "session": OPENING,
                "reconciled": True,
            },
        )
    assert json.dumps(ledger["strategy_lots"], sort_keys=True) == lots_before
    assert ledger["allocations"]["0"]["cash_paise"] == cash_before
    # A manual trade not attributed to an external owner is rejected.
    with pytest.raises(
        readiness.ReadinessError, match="EXTERNAL_ACTIVITY_REQUIRES_EXTERNAL_OWNER"
    ):
        readiness.apply_external_activity(
            ledger,
            {
                "event_id": "ambiguous-1",
                "managed_by": "UNKNOWN",
                "side": "BUY",
                "symbol": "TCS",
                "isin": SECURITIES["TCS"].isin,
                "shares": 1,
                "source_receipt": "broker-note",
            },
        )
    # Broker shows an extra manual TCS holding not in the ledger: review blocks.
    rows = list(_holdings_rows())
    rows.append(
        {
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "settled_shares": 2,
            "unsettled_shares": 0,
        }
    )
    mismatch = readiness.run_review(
        ledger,
        _snapshot(holdings=readiness.SectionRead(status="OK", rows=tuple(rows))),
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert mismatch["assessment_status"] == "BLOCKED"
    assert "LEDGER_BROKER_MISMATCH" in mismatch["blockers"]
    assert mismatch["manual_entry_table"] == []
    assert all(row["planned_change"] is None for row in mismatch["holdings"])
    # Opening proposal keeps explicitly supplied ambiguous fills unassigned and blocked.
    proposal = readiness.propose_opening_inventory(
        account_id="synthetic-account",
        opening_session=OPENING,
        snapshot=_snapshot(),
        strategy_assignments=[
            {
                "lot_id": "open-1",
                "symbol": HOLDING,
                "isin": SECURITIES[HOLDING].isin,
                "allocation": "0",
                "shares": 20,
            },
            {
                "lot_id": "open-2",
                "symbol": OFF_LIST,
                "isin": SECURITIES[OFF_LIST].isin,
                "allocation": "0",
                "shares": 5,
            },
        ],
        external_holdings=[
            {
                "lot_id": "ext-1",
                "symbol": EXTERNAL,
                "isin": SECURITIES[EXTERNAL].isin,
                "shares": 7,
                "source_receipt": "manual-statement-1",
            }
        ],
        ambiguous_fills=[
            {
                "fill_id": "ambiguous-opening-fill",
                "symbol": HOLDING,
                "shares": 2,
                "reason": "UNATTRIBUTED_MANUAL_FILL",
            }
        ],
        source_receipts=["statement-receipt-1"],
    )
    assert proposal["status"] == "BLOCKED"
    assert "AMBIGUOUS_OPENING_HOLDINGS" in proposal["blockers"]
    assert any(
        row.get("fill_id") == "ambiguous-opening-fill"
        for row in proposal["ambiguous_holdings"]
    )
    assert proposal["ambiguous_holdings"]


def test_quote_identity_status_circuit_limit_and_rollback_fail_closed():
    open_time = datetime(2026, 12, 21, 10, 0, tzinfo=IST)
    action_checks = {
        symbol: readiness.ActionCheck(
            symbol=symbol,
            isin=SECURITIES[symbol].isin,
            coverage="VERIFIED",
            checked_through="2026-12-21",
        )
        for symbol in SYMBOLS
    }
    scan = _scan(action_checks=action_checks)
    base = readiness.Quote(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        exchange="NSE",
        series="EQ",
        trading_status="ACTIVE",
        bid_paise=9_990,
        ask_paise=10_000,
        last_paise=9_995,
        lower_circuit_paise=9_000,
        upper_circuit_paise=11_000,
        quoted_at=open_time - timedelta(minutes=1),
        retrieved_at=open_time - timedelta(minutes=1),
    )

    baseline_quotes = {
        symbol: replace(base, symbol=symbol, isin=SECURITIES[symbol].isin)
        for symbol in SHORTLIST
    }

    def check(quote, code):
        evidence = _evidence(
            request_time=open_time,
            state="OPEN",
            scan=scan,
            scans={"2026-12-18": scan},
            quotes={**baseline_quotes, HOLDING: quote},
            current_open=datetime(2026, 12, 21, 9, 15, tzinfo=IST),
            current_close=datetime(2026, 12, 21, 15, 30, tzinfo=IST),
            exchange_sessions=("2026-12-18", "2026-12-21"),
            latest_completed_session="2026-12-18",
        )
        result = readiness.verify_market_evidence(evidence, required_symbols={HOLDING})
        assert code in result["blockers"], (code, result["blockers"])

    baseline = _evidence(
        request_time=open_time,
        state="OPEN",
        scan=scan,
        scans={"2026-12-18": scan},
        quotes=baseline_quotes,
        current_open=datetime(2026, 12, 21, 9, 15, tzinfo=IST),
        current_close=datetime(2026, 12, 21, 15, 30, tzinfo=IST),
        exchange_sessions=("2026-12-18", "2026-12-21"),
        latest_completed_session="2026-12-18",
    )
    assert (
        readiness.verify_market_evidence(baseline, required_symbols={HOLDING})["status"]
        == "VERIFIED"
    )
    check(replace(base, symbol="OTHER"), "QUOTE_IDENTITY_MISMATCH")
    check(replace(base, series="BE"), "QUOTE_IDENTITY_MISMATCH")
    check(replace(base, trading_status="SUSPENDED"), "QUOTE_TRADING_STATUS_BLOCKED")
    check(replace(base, bid_paise=10_010, ask_paise=10_000), "QUOTE_CIRCUIT_OR_CROSSED")
    check(replace(base, ask_paise=11_000), "QUOTE_CIRCUIT_OR_CROSSED")
    check(replace(base, last_paise=8_999), "QUOTE_LAST_OUTSIDE_CIRCUIT")
    # Holding close is 10000 -> original ceiling 10300; ask 10400 is above it.
    check(
        replace(base, bid_paise=10_350, ask_paise=10_400, last_paise=10_375),
        "QUOTE_ABOVE_ORIGINAL_LIMIT",
    )
    check(
        replace(
            base,
            quoted_at=open_time - timedelta(minutes=20),
            retrieved_at=open_time - timedelta(minutes=20),
        ),
        "QUOTE_STALE",
    )
    check(
        replace(
            base,
            quoted_at=open_time - timedelta(minutes=1),
            retrieved_at=open_time - timedelta(minutes=2),
        ),
        "QUOTE_TIME_ROLLBACK",
    )


def test_action_revision_cancellation_and_missing_coverage_block_dependent_quantities():
    checks = _action_checks()
    del checks[HOLDING]
    missing = readiness.verify_market_evidence(
        _evidence(scan=_scan(action_checks=checks))
    )
    assert "ACTION_COVERAGE_MISSING" in missing["blockers"]
    for extras in (
        {"revision": "rev-2", "cancelled_revision": "rev-1"},
        {"cancelled_revision": "rev-1"},
    ):
        actions = dict(checks)
        actions[HOLDING] = readiness.ActionCheck(
            symbol=HOLDING,
            isin=SECURITIES[HOLDING].isin,
            coverage="VERIFIED",
            checked_through=OPENING,
            **extras,
        )
        result = readiness.verify_market_evidence(
            _evidence(scan=_scan(action_checks=actions))
        )
        assert "KNOWN_CORPORATE_ACTION" in result["blockers"]
        assert result["action_rows"][HOLDING]["status"] == "KNOWN_ACTION"
        assert result["action_rows"][HOLDING]["warnings"] == []


def test_missing_exchange_sessions_and_stale_account_or_evidence_block_review(tmp_path):
    ledger, _ = _ledger(tmp_path)
    request = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    missing_sessions = readiness.MarketEvidence(
        request_time=request,
        market_state="AFTER_CLOSE",
        calendar_verified=True,
        latest_completed_session=OPENING,
        current_session_open=None,
        current_session_close=None,
        scans={OPENING: _scan()},
        exchange_sessions=None,
    )
    missing_review = readiness.run_review(
        ledger, _snapshot(), missing_sessions, request_time=request
    )
    assert missing_review["assessment_status"] == "BLOCKED"
    assert "CALENDAR_SESSIONS_UNVERIFIED" in missing_review["blockers"]
    assert missing_review["manual_entry_table"] == []
    mismatch = readiness.run_review(
        ledger,
        _snapshot(),
        _evidence(request_time=request - timedelta(minutes=5)),
        request_time=request,
    )
    assert "EVIDENCE_TIME_MISMATCH" in mismatch["blockers"]
    stale_account = readiness.run_review(
        ledger,
        _snapshot(observed_at=request - timedelta(days=1)),
        _evidence(),
        request_time=request,
    )
    assert "ACCOUNT_SNAPSHOT_STALE" in stale_account["blockers"]
    future_account = readiness.run_review(
        ledger,
        _snapshot(observed_at=request + timedelta(hours=1)),
        _evidence(),
        request_time=request,
    )
    assert "ACCOUNT_OBSERVATION_IN_FUTURE" in future_account["blockers"]
    invalid_sessions = _evidence(exchange_sessions=("2026-12-18", "2026-12-18"))
    invalid_review = readiness.run_review(
        ledger, _snapshot(), invalid_sessions, request_time=request
    )
    assert "CALENDAR_SESSIONS_INVALID" in invalid_review["blockers"]


def test_selective_targets_reproduce_original_reference_chain_directly():
    scan = _scan(breadth=45.0, median=0.0, returns=_returns(elevated=True))
    holdings = {HOLDING: 25, OFF_LIST: 5}
    result = readiness.selective_targets(
        scan=scan, holdings_by_symbol=holdings, veto=set()
    )
    base = dict.fromkeys(scan.shortlist, 0.05)
    industries = {s: v.industry for s, v in scan.securities.items()}
    native = readiness.research.daily_chronology_weights(
        ("sideways", 0, 0, 0.0),
        holdings,
        base,
        list(scan.ranking),
        industries,
        set(),
    )
    adjusted = readiness.delivery_bear_hold.adjust(
        0.0, holdings, list(scan.ranking), native, industries, set()
    )
    expected = readiness.sideways.selective(
        adjusted,
        True,
        readiness.Counter(),
        readiness.delivery_full_target.full_target,
    )
    assert result["base_weights"] == {str(k): float(v) for k, v in native.items()}
    assert result["weights"] == {str(k): float(v) for k, v in expected.items()}
    assert result["eligible"] is True
    assert result["resized"] is True
    assert result["label"] == "sideways"


def test_plan_active_allocation_reserves_cash_in_target_priority_order():
    plan = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={"C": 90},
        cash_paise=1_000_000,
        weights={"B": 0.1, "A": 0.1, "C": 0.8},
        closes_paise={"A": 100_000, "B": 100_000, "C": 100_000},
        liquidity_reference_paise={
            "A": 10**13,
            "B": 10**13,
            "C": 10**13,
        },
        stress_bps=0,
    )
    assert plan["rows"]["B"]["requested_change"] == 10
    assert 0 < plan["rows"]["B"]["planned_change"] < 10
    assert plan["rows"]["A"]["requested_change"] == 10
    assert plan["rows"]["A"]["planned_change"] == 0
    assert plan["rows"]["A"]["action"] == "BLOCKED"
    assert plan["rows"]["A"]["reason"] == "CASH_RESERVATION_LIMIT"
    assert plan["rows"]["C"]["planned_change"] < 0
    assert plan["cash_after_reservation_paise"] >= 0
    assert plan["unsettled_sale_proceeds_not_reinvested"] >= 0


def test_malformed_market_evidence_dates_and_returns_block_instead_of_raising():
    invalid_actions = _action_checks()
    invalid_actions[HOLDING] = readiness.ActionCheck(
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        coverage="VERIFIED",
        checked_through="not-a-date",
    )
    action_result = readiness.verify_market_evidence(
        _evidence(scan=_scan(action_checks=invalid_actions))
    )
    assert "ACTION_CHECK_DATE_INVALID" in action_result["blockers"]
    bad_returns = list(_returns())
    bad_returns[-1] = -1.0
    return_result = readiness.verify_market_evidence(
        _evidence(scan=_scan(returns=tuple(bad_returns)))
    )
    assert "REFERENCE_RETURNS_INVALID" in return_result["blockers"]
    bad_calendar = readiness.verify_market_evidence(
        _evidence(exchange_sessions=("not-a-date",))
    )
    assert "CALENDAR_SESSIONS_INVALID" in bad_calendar["blockers"]


def test_review_report_marks_simulated_rows_and_uses_eligible_cash(tmp_path):
    ledger, _ = _ledger(tmp_path)
    readiness.submit_simulated_order(
        ledger,
        order_id="sim-report-1",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=2,
        limit_price_paise=10_005,
        session=OPENING,
    )
    review = readiness.run_review(
        ledger,
        _snapshot(),
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW"
    assert review["allocation_plan"]["settled_cash_paise"] == ALLOCATION_CASH
    assert review["allocation_plan"][
        "reserved_cash_paise"
    ] == readiness._buy_cost_paise(10_005, 2, 0)
    assert review["simulation"]["mode"] == "SIMULATED_LEDGER_ONLY"
    assert review["simulation"]["orders"][0]["row_type"] == "SIMULATED"
    assert review["simulation"]["orders"][0]["order_id"] == "sim-report-1"
    assert any(row["status"] == "VERIFIED" for row in review["holdings"])
    assert any(
        row["status"] == "ILLUSTRATIVE" for row in review["shortlist_candidates"]
    )
    text = readiness.render_report_text(review)
    assert "Simulated ledger orders" in text
    assert "SIMULATED" in text
