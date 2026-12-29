from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import sys
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "research" / "rotation_challenger"))

import rotation4_readiness as readiness  # noqa: E402

from swing_trading_ai_assistant.historical_evaluation.bounded_actions import (  # noqa: E402
    request_url,
)
from swing_trading_ai_assistant.portfolio.angel_one import FundsEvidence  # noqa: E402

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
        "withdrawable_paise": TOTAL_CASH,
        "observed_at": "2026-12-18T15:45:00+05:30",
        "statement_reference": "statement-1",
    }
    base.update(overrides)
    return readiness.FundsSnapshot(**base)


def _rms_fields(available=TOTAL_CASH, net=None, **overrides):
    net = available if net is None else net
    fields = dict.fromkeys(readiness._RMS_FIELD_NAMES, ("PRESENT", 0))
    fields["availablecash"] = ("PRESENT", available)
    fields["net"] = ("PRESENT", net)
    fields.update(overrides)
    return fields


def _rms_funds(
    *,
    available=TOTAL_CASH,
    net=None,
    withdrawable=None,
    fields=None,
    **overrides,
):
    net = available if net is None else net
    withdrawable = available if withdrawable is None else withdrawable
    rms = _rms_fields(available=available, net=net, **(fields or {}))
    base = {
        "provider_status": "OK",
        "available_paise": available,
        "net_paise": net,
        "utilised_payout_paise": 0,
        "payout_status": "NONE",
        "payout_resolved": False,
        "payout_reference": None,
        "unsettled_credit_paise": 0,
        "blocked_paise": 0,
        "reservation_paise": 0,
        "borrowed_paise": 0,
        "collateral_paise": 0,
        "semantics": None,
        "observed_at": "2026-12-18T15:45:00+05:30",
        "statement_reference": "statement-v2#sha256:" + "a" * 64,
        "statement_date": "2026-12-18",
        "evidence_schema": readiness._FUNDS_EVIDENCE_V2,
        "withdrawable_paise": withdrawable,
        "component_inclusion": {},
        "component_attested_paise": {},
        "rms_fields": rms,
    }
    base.update(overrides)
    if "component_attested_paise" not in overrides and isinstance(
        base.get("component_inclusion"), dict
    ):
        attested = {}
        rms_amounts = base.get("rms_fields")
        for component in base["component_inclusion"]:
            if component in readiness._RMS_COMPONENTS and isinstance(rms_amounts, dict):
                field = readiness._RMS_FIELD_BY_COMPONENT[component]
                entry = rms_amounts.get(field)
                if (
                    isinstance(entry, tuple)
                    and entry[0] == "PRESENT"
                    and type(entry[1]) is int
                    and entry[1] > 0
                ):
                    attested[component] = entry[1]
        base["component_attested_paise"] = attested
    return readiness.FundsSnapshot(**base)


def _write_private_document(tmp_path, name, document):
    path = tmp_path / name
    path.write_text(json.dumps(document))
    os.chmod(path, 0o600)
    return path


def _v2_document(**overrides):
    document = {
        "schema": "rotation4-funds-evidence@v2",
        "account_id": "synthetic-account",
        "statement_reference": "broker-statement-2026-12-18",
        "statement_date": "2026-12-18",
        "withdrawable_paise": TOTAL_CASH,
        "components_paise": {
            "unsettled_credit_paise": 0,
            "blocked_paise": 0,
            "reservation_paise": 0,
            "borrowed_paise": 0,
        },
        "component_inclusion": {},
        "rms_component_amounts_paise": {},
        "payout_status": "NONE",
        "payout_resolved": False,
        "payout_reference": None,
    }
    document.update(overrides)
    return document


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
        "funds": _funds(observed_at=observed.isoformat()),
        "holdings": readiness.SectionRead(status="OK", rows=tuple(_holdings_rows())),
        "positions": _empty(),
        "orders": _empty(),
        "trades": _empty(),
        "gtts": _empty(),
    }
    kwargs.update(overrides)
    if "funds" not in overrides and "observed_at" in overrides:
        kwargs["funds"] = _funds(observed_at=kwargs["observed_at"].isoformat())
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
    returns_stress=None,
    action_checks=None,
    shortlist=None,
    liquidity=10_000_000_000,
    closes=None,
):
    chosen = tuple(shortlist or SHORTLIST)
    close_map = closes or {
        symbol: (index + 1) * 10_000 for index, symbol in enumerate(SYMBOLS)
    }
    standard_returns = tuple(returns if returns is not None else _returns())
    stress_returns = (
        tuple(returns_stress) if returns_stress is not None else standard_returns
    )
    sessions_standard = readiness._reference_sessions(session, len(standard_returns))
    sessions_stress = readiness._reference_sessions(session, len(stress_returns))
    return readiness.SessionScan(
        session=session,
        receipt="receipt-" + session,
        ranking=RANKING,
        shortlist=chosen,
        securities=SECURITIES,
        closes_paise=close_map,
        breadth_pct=breadth,
        median_pct=median,
        reference_history={
            "25": readiness.ReferenceHistory(
                extra_bps=0,
                sessions=sessions_standard,
                returns=standard_returns,
                account_receipt="synthetic-reference-receipt-25",
            ),
            "50": readiness.ReferenceHistory(
                extra_bps=25,
                sessions=sessions_stress,
                returns=stress_returns,
                account_receipt="synthetic-reference-receipt-50",
            ),
        },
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
        sessions = set(chosen_scans)
        for scan_obj in chosen_scans.values():
            for history in scan_obj.reference_history.values():
                sessions.update(history.sessions)
        if (
            state in {"OPEN", "PREOPEN"}
            and current_open is not None
            and current_open.utcoffset() is not None
        ):
            sessions.add(current_open.astimezone(IST).date().isoformat())
        exchange_sessions = tuple(sorted(sessions)) or (OPENING,)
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


def _run_review(ledger, snapshot, evidence, **kwargs):
    kwargs.setdefault("recheck", lambda: (snapshot, evidence))
    return readiness.run_review(ledger, snapshot, evidence, **kwargs)


def _calendar(extra=(), scan=None):
    sessions = set(extra)
    if scan is not None:
        for history in scan.reference_history.values():
            sessions.update(history.sessions)
    return tuple(sorted(sessions))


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
        "unsettled_credit": 2000,
        "blocked": 1000,
        "reservation": 500,
    }
    assert deductions["withdrawable_deductions_paise"] == {}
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
    bad_balance = dict(
        change,
        reference="bad-bal",
        settled_at="2026-12-19T09:01:00+05:30",
        balance_after_paise=TOTAL_CASH,
    )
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
    review = _run_review(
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
    holiday = _run_review(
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
        last_traded_at=open_time - timedelta(minutes=1),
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
    review = _run_review(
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
    blocked = _run_review(
        ledger,
        ambiguous,
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert blocked["assessment_status"] == "BLOCKED"
    assert "GTT_STATUS_UNAVAILABLE" in blocked["blockers"]
    assert blocked["manual_entry_table"] == []
    assert all(row["planned_change"] is None for row in blocked["holdings"])
    assert all(row["action"] == "NOT_ASSESSED" for row in blocked["holdings"])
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
    recalculated = _run_review(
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
    readiness.settle_strategy_purchase(
        ledger,
        allocation="0",
        symbol="TCS",
        shares=4,
        settlement_reference="settle-buy-fill-1",
        settled_at=datetime(2026, 12, 21, 9, 0, tzinfo=IST),
    )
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
    sparse_review = _run_review(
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
    empty_review = _run_review(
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
            withdrawable_paise=TOTAL_CASH - 1,
            observed_at="2026-12-18T15:45:00+05:30",
            statement_reference="statement-one-paisa",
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
    scan = _scan(
        breadth=40.0,
        returns=_returns(elevated=True),
        returns_stress=_returns(elevated=False),
    )
    evidence = _evidence(scan=scan, scans={OPENING: scan})
    standard = _run_review(
        ledger,
        _snapshot(),
        evidence,
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        cost_bps=25,
    )
    stressed = _run_review(
        ledger,
        _snapshot(),
        evidence,
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        cost_bps=50,
    )
    assert (
        standard["assessment_status"]
        == stressed["assessment_status"]
        == "VERIFIED_REVIEW"
    )
    assert standard["selective_sizing"]["eligible"] is True
    assert stressed["selective_sizing"]["eligible"] is False
    assert (
        standard["selective_sizing"]["weights"]
        != stressed["selective_sizing"]["weights"]
    )
    assert standard["selective_sizing"]["cost_bps"] == 25
    assert stressed["selective_sizing"]["cost_bps"] == 50
    assert standard["selective_sizing"]["reference_extra_bps"] == 0
    assert stressed["selective_sizing"]["reference_extra_bps"] == 25
    assert (
        standard["selective_sizing"]["reference_history_digest"]
        != stressed["selective_sizing"]["reference_history_digest"]
    )
    assert standard["manual_entry_table"]
    assert stressed["manual_entry_table"]
    assert (
        standard["allocation_plan"]["reserved_buy_cost_paise"]
        > stressed["allocation_plan"]["reserved_buy_cost_paise"]
    )
    assert (
        standard["allocation_plan"]["equity_paise"]
        == stressed["allocation_plan"]["equity_paise"]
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
            last_traded_at=request - timedelta(minutes=2),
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
        exchange_sessions=_calendar(("2026-12-18", "2026-12-21"), scans["2026-12-18"]),
    )
    review = _run_review(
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


def test_cli_demo_writes_private_report_files(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    root = tmp_path / "cache" / "swing-trading-ai-assistant" / "tmp"
    output = root / "demo"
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
    statement_path = root / "statement.json"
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
        exchange_sessions=_calendar(sessions, scan24),
        latest_completed_session="2026-12-24",
    )
    snapshot = _snapshot(observed_at=request - timedelta(minutes=5))
    review = _run_review(ledger, snapshot, evidence, request_time=request, cost_bps=25)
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
        exchange_sessions=_calendar(sessions, scan24b),
        latest_completed_session="2026-12-24",
    )
    restarted = readiness.load_ledger(path)
    refresh = _run_review(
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
    readiness.settle_strategy_purchase(
        ledger,
        allocation="0",
        symbol="TCS",
        shares=4,
        settlement_reference="settle-buy-life",
        settled_at=datetime(2026, 12, 21, 9, 0, tzinfo=IST),
    )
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
    assert retried["retry_of"] == "sell-life"
    assert retried["quantity"] == 2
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
    mismatch = _run_review(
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
        last_traded_at=open_time - timedelta(minutes=1),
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
            exchange_sessions=_calendar(("2026-12-18", "2026-12-21"), scan),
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
        exchange_sessions=_calendar(("2026-12-18", "2026-12-21"), scan),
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
    missing_review = _run_review(
        ledger, _snapshot(), missing_sessions, request_time=request
    )
    assert missing_review["assessment_status"] == "BLOCKED"
    assert "CALENDAR_SESSIONS_UNVERIFIED" in missing_review["blockers"]
    assert missing_review["manual_entry_table"] == []
    mismatch = _run_review(
        ledger,
        _snapshot(),
        _evidence(request_time=request - timedelta(minutes=5)),
        request_time=request,
    )
    assert "EVIDENCE_TIME_MISMATCH" in mismatch["blockers"]
    stale_account = _run_review(
        ledger,
        _snapshot(observed_at=request - timedelta(days=1)),
        _evidence(),
        request_time=request,
    )
    assert "ACCOUNT_SNAPSHOT_STALE" in stale_account["blockers"]
    future_account = _run_review(
        ledger,
        _snapshot(observed_at=request + timedelta(hours=1)),
        _evidence(),
        request_time=request,
    )
    assert "ACCOUNT_OBSERVATION_IN_FUTURE" in future_account["blockers"]
    invalid_sessions = _evidence(exchange_sessions=("2026-12-18", "2026-12-18"))
    invalid_review = _run_review(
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
    review = _run_review(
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


def test_active_manual_gtt_preserved_external_and_unknown_status_blocks(tmp_path):
    gtt_row = {
        "rule_id": "g1",
        "symbol": EXTERNAL,
        "side": "SELL",
        "status": "NEW",
        "quantity": 7,
    }
    snapshot = _snapshot(gtts=readiness.SectionRead(status="OK", rows=(gtt_row,)))
    checked = readiness.verify_snapshot(snapshot)
    assert checked["status"] == "VERIFIED"
    assert checked["active_gtt_count"] == 1
    assert "standing_instruction" in checked["flags"][EXTERNAL]
    unknown = _snapshot(
        gtts=readiness.SectionRead(
            status="OK", rows=({**gtt_row, "status": "MYSTERY"},)
        )
    )
    assert "GTT_STATUS_UNKNOWN" in readiness.verify_snapshot(unknown)["blockers"]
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
                "source_receipt": "manual-statement-1",
            }
        ],
        source_receipts=["statement-receipt-1"],
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    assert proposal["external_gtts"][0]["managed_by"] == "EXTERNAL"
    ledger = readiness.initialize_ledger(
        proposal,
        readiness.Confirmation(
            approved=True,
            proposal_digest=proposal["proposal_digest"],
            confirmed_by="synthetic-owner",
            confirmed_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            reference="confirmation-gtt",
        ),
        path=tmp_path / "gtt-ledger.json",
    )
    review = _run_review(
        ledger,
        snapshot,
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW"
    assert ledger["external_gtts"][0]["managed_by"] == "EXTERNAL"
    assert review["external_gtts"][0]["rule_id"] == "g1"
    assert "External/manual GTT instructions" in readiness.render_report_text(review)
    gtt_checklist = next(
        item
        for item in review["evidence_checklist"]
        if item.get("check") == "open_orders_and_gtt"
    )
    assert gtt_checklist["status"] == "PASS"
    assert gtt_checklist["active_gtt_preserved_count"] == 1
    strategy_gtt = _snapshot(
        gtts=readiness.SectionRead(
            status="OK",
            rows=(
                {
                    "rule_id": "g2",
                    "symbol": HOLDING,
                    "side": "SELL",
                    "status": "NEW",
                    "quantity": 2,
                },
            ),
        )
    )
    blocked = readiness.propose_opening_inventory(
        account_id="synthetic-account",
        opening_session=OPENING,
        snapshot=strategy_gtt,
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
        source_receipts=["statement-receipt-1"],
    )
    assert "STRATEGY_GTT_COMMITMENT_UNRESOLVED" in blocked["blockers"]
    # A new unrecorded active GTT in a later snapshot blocks reconciliation.
    new_gtt_snapshot = _snapshot(
        gtts=readiness.SectionRead(
            status="OK",
            rows=(
                gtt_row,
                {
                    "rule_id": "g3",
                    "symbol": EXTERNAL,
                    "side": "SELL",
                    "status": "NEW",
                    "quantity": 1,
                },
            ),
        )
    )
    reconciled = readiness.reconcile_ledger_to_snapshot(ledger, new_gtt_snapshot)
    assert "UNRECORDED_ACTIVE_GTT" in reconciled["blockers"]


def test_proposal_digest_rejects_content_tampering_and_bad_split(tmp_path):
    proposal = _proposal()
    tampered = dict(proposal)
    tampered["allocations_paise"] = {
        "0": TOTAL_CASH,
        "5": 0,
        "10": 0,
        "15": 0,
    }
    confirmation = readiness.Confirmation(
        approved=True,
        proposal_digest=proposal["proposal_digest"],
        confirmed_by="synthetic-owner",
        confirmed_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        reference="confirmation-1",
    )
    with pytest.raises(readiness.ReadinessError, match="PROPOSAL_DIGEST_INVALID"):
        readiness.initialize_ledger(
            tampered, confirmation, path=tmp_path / "tampered.json"
        )
    tampered["proposal_digest"] = readiness._proposal_digest(tampered)
    confirmation_bad_split = readiness.Confirmation(
        approved=True,
        proposal_digest=tampered["proposal_digest"],
        confirmed_by="synthetic-owner",
        confirmed_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        reference="confirmation-1",
    )
    with pytest.raises(readiness.ReadinessError, match="OPENING_ALLOCATION_INVALID"):
        readiness.initialize_ledger(
            tampered, confirmation_bad_split, path=tmp_path / "bad-split.json"
        )


def test_replay_tamper_processed_fills_opening_baseline_and_load(tmp_path):
    ledger, path = _ledger(tmp_path)
    readiness.submit_simulated_order(
        ledger,
        order_id="replay-order",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=4,
        limit_price_paise=10_005,
        session=OPENING,
    )
    fill = {
        "fill_id": "replay-fill",
        "order_id": "replay-order",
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
    readiness.reconcile_fill(ledger, fill)
    readiness.save_ledger(path, ledger)
    baseline = readiness.load_ledger(path)
    baseline["opening_allocations_paise"]["0"] += 1
    baseline["allocations"]["0"]["cash_paise"] += 1
    assert readiness.replay_ledger(baseline)["status"] == "REPLAY_MISMATCH"
    with pytest.raises(readiness.ReadinessError, match="LEDGER_REPLAY_MISMATCH"):
        readiness.save_ledger(path, baseline)
    deleted = readiness.load_ledger(path)
    del deleted["processed_fills"]["replay-fill"]
    assert readiness.replay_ledger(deleted)["status"] == "REPLAY_MISMATCH"
    with pytest.raises(readiness.ReadinessError, match="LEDGER_EVENT_STATE_MISMATCH"):
        readiness.reconcile_fill(deleted, fill)
    deleted["processed_fills"]["replay-fill"] = ledger["processed_fills"]["replay-fill"]
    assert readiness.replay_ledger(deleted)["status"] == "REPLAY_MATCH"
    tampered_path = tmp_path / "tampered-ledger.json"
    raw = json.loads(path.read_text())
    raw["allocations"]["0"]["cash_paise"] += 1
    tampered_path.write_text(json.dumps(raw))
    os.chmod(tampered_path, 0o600)
    with pytest.raises(readiness.ReadinessError, match="LEDGER_REPLAY_MISMATCH"):
        readiness.load_ledger(tampered_path)


def test_cli_rejects_output_outside_private_cache_and_symlink(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    outside = tmp_path / "public-report"
    assert readiness.main(["demo", "--output", str(outside)]) == 2
    first = json.loads(capsys.readouterr().out)
    assert first["error"] == "OUTPUT_NOT_IN_PRIVATE_CACHE"
    root = tmp_path / "cache" / "swing-trading-ai-assistant" / "tmp"
    root.mkdir(parents=True, exist_ok=True)
    target = tmp_path / "outside.json"
    link = root / "linked"
    link.symlink_to(target)
    assert readiness.main(["demo", "--output", str(link)]) == 2
    second = json.loads(capsys.readouterr().out)
    assert second["error"] == "UNSAFE_OUTPUT_PATH"
    assert not target.exists()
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
                str(tmp_path / "public-statement.json"),
            ]
        )
        == 2
    )
    third = json.loads(capsys.readouterr().out)
    assert third["error"] == "OUTPUT_NOT_IN_PRIVATE_CACHE"


def test_security_and_action_key_identity_and_future_dates_block():
    scan = _scan()
    bad_security = replace(scan.securities[HOLDING], symbol="OTHERNAME")
    bad_scan = replace(scan, securities={**scan.securities, HOLDING: bad_security})
    result = readiness.verify_market_evidence(
        _evidence(scan=bad_scan, scans={OPENING: bad_scan})
    )
    assert "SECURITY_IDENTITY_INVALID" in result["blockers"]
    actions = dict(_action_checks())
    actions[HOLDING] = replace(actions[HOLDING], symbol="OTHERNAME")
    action_result = readiness.verify_market_evidence(
        _evidence(scan=_scan(action_checks=actions))
    )
    assert "ACTION_IDENTITY_UNVERIFIED" in action_result["blockers"]
    future_actions = dict(_action_checks())
    future_actions[HOLDING] = replace(
        future_actions[HOLDING], checked_through="2026-12-25"
    )
    future_result = readiness.verify_market_evidence(
        _evidence(scan=_scan(action_checks=future_actions))
    )
    assert "ACTION_CHECK_FUTURE_DATED" in future_result["blockers"]


def test_cash_deductions_reconcile_and_unsettled_broker_holding_blocks(tmp_path):
    semantics = {
        "available_includes_unsettled_credits": False,
        "available_includes_blocked": True,
        "available_includes_reservations": False,
        "available_includes_borrowings": False,
        "available_includes_collateral": False,
    }
    funds = _funds(blocked_paise=1000, semantics=semantics)
    verified = readiness.verify_delivery_cash(funds)
    assert verified["usable_paise"] == TOTAL_CASH - 1000
    snapshot = _snapshot(funds=funds)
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
        source_receipts=["statement-receipt-1"],
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    assert proposal["opening_cash_paise"] == TOTAL_CASH - 1000
    ledger = readiness.initialize_ledger(
        proposal,
        readiness.Confirmation(
            approved=True,
            proposal_digest=proposal["proposal_digest"],
            confirmed_by="synthetic-owner",
            confirmed_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            reference="confirmation-deducted",
        ),
        path=tmp_path / "deducted.json",
    )
    review = _run_review(
        ledger,
        snapshot,
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW"
    rows = list(_holdings_rows())
    rows.append(
        {
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "settled_shares": 0,
            "unsettled_shares": 3,
        }
    )
    unsettled_snapshot = _snapshot(
        funds=funds,
        holdings=readiness.SectionRead(status="OK", rows=tuple(rows)),
    )
    blocked = _run_review(
        ledger,
        unsettled_snapshot,
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert blocked["assessment_status"] == "BLOCKED"
    assert "LEDGER_BROKER_MISMATCH" in blocked["blockers"]


def test_snapshot_adapter_tolerates_normal_limitations_positions_and_account():
    class NormalClient:
        authenticated_client_code = "CLIENT_CODE"

        def funds_evidence(self):
            return SimpleNamespace(
                available=Decimal("1000000.00"),
                net=Decimal("1000000.00"),
                payout=Decimal("0"),
            )

        def holdings(self):
            return SimpleNamespace(rows=(), limitations=("DAY_CHANGE_UNAVAILABLE",))

        def positions(self):
            return SimpleNamespace(
                rows=(
                    SimpleNamespace(
                        symbol="RELIANCE-EQ",
                        exchange="NSE",
                        quantity=Decimal("0"),
                    ),
                ),
                limitations=(
                    "POSITION_PNL_DERIVED_FROM_LTP",
                    "POSITION_LTP_UNAVAILABLE",
                ),
            )

        def orders(self):
            return SimpleNamespace(rows=(), limitations=())

        def trades(self):
            return SimpleNamespace(
                rows=(
                    SimpleNamespace(
                        trade_id="t1",
                        order_id="o1",
                        symbol="TCS-EQ",
                        exchange="NSE",
                        side="BUY",
                        quantity=Decimal("2"),
                        price=Decimal("100.50"),
                    ),
                ),
                limitations=("TRADE_VALUE_COMPUTED",),
            )

        def checked_gtt_rules(self):
            return SimpleNamespace(rows=(), limitations=())

    snapshot = readiness.snapshot_from_angel_one_client(
        NormalClient(),
        account_id="synthetic-account",
        observed_at=datetime(2026, 12, 18, 15, 45, tzinfo=IST),
        funds_semantics={
            "available_includes_unsettled_credits": False,
            "available_includes_blocked": False,
            "available_includes_reservations": False,
            "available_includes_borrowings": False,
            "available_includes_collateral": False,
        },
        returned_account_ids=(),
    )
    assert snapshot.holdings.status == "CONFIRMED_EMPTY"
    assert snapshot.holdings.limitations == ("DAY_CHANGE_UNAVAILABLE",)
    assert snapshot.positions.status == "OK"
    assert snapshot.trades.rows[0]["price_paise"] == 10_050
    checked = readiness.verify_snapshot(snapshot)
    assert "SECTION_FAILED_HOLDINGS" not in checked["blockers"]
    assert "IDENTITY_UNVERIFIED" not in checked["blockers"]
    assert "RETURNED_ACCOUNT_MISMATCH" not in checked["blockers"]


def test_stale_latest_session_closed_weekend_and_recheck_requirement(tmp_path):
    ledger, _ = _ledger(tmp_path)
    preopen = datetime(2026, 12, 21, 9, 0, tzinfo=IST)
    scan17 = _scan(
        session="2026-12-17",
        action_checks={
            symbol: readiness.ActionCheck(
                symbol=symbol,
                isin=SECURITIES[symbol].isin,
                coverage="VERIFIED",
                checked_through="2026-12-17",
            )
            for symbol in SYMBOLS
        },
    )
    stale = readiness.verify_market_evidence(
        _evidence(
            request_time=preopen,
            state="PREOPEN",
            scan=scan17,
            scans={"2026-12-17": scan17},
            exchange_sessions=_calendar(
                ("2026-12-17", "2026-12-18", "2026-12-21"), scan17
            ),
            latest_completed_session="2026-12-17",
            current_open=datetime(2026, 12, 21, 9, 15, tzinfo=IST),
            current_close=datetime(2026, 12, 21, 15, 30, tzinfo=IST),
        )
    )
    assert "LATEST_COMPLETED_SESSION_MISMATCH" in stale["blockers"]
    saturday = datetime(2026, 12, 19, 10, 0, tzinfo=IST)
    scan18 = _scan(
        action_checks={
            symbol: readiness.ActionCheck(
                symbol=symbol,
                isin=SECURITIES[symbol].isin,
                coverage="VERIFIED",
                checked_through="2026-12-19",
            )
            for symbol in SYMBOLS
        }
    )
    weekend_evidence = _evidence(
        request_time=saturday,
        state="CLOSED",
        scan=scan18,
        scans={OPENING: scan18},
        exchange_sessions=_calendar(("2026-12-18", "2026-12-21"), scan18),
        latest_completed_session="2026-12-18",
    )
    weekend = _run_review(
        ledger,
        _snapshot(observed_at=saturday - timedelta(minutes=5)),
        weekend_evidence,
        request_time=saturday,
    )
    assert weekend["assessment_status"] == "VERIFIED_REVIEW"
    assert weekend["recheck_performed"] is True
    no_recheck = readiness.run_review(
        ledger,
        _snapshot(),
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert no_recheck["assessment_status"] == "BLOCKED"
    assert "RECHECK_REQUIRED" in no_recheck["blockers"]
    assert no_recheck["manual_entry_table"] == []


def test_pending_simulated_orders_are_netted_and_blocked_labels_not_hold(tmp_path):
    ledger, _ = _ledger(tmp_path)
    request = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    base = _run_review(ledger, _snapshot(), _evidence(), request_time=request)
    target = next(
        row["target_shares"] for row in base["holdings"] if row["symbol"] == "TCS"
    )
    assert target >= 2
    pending = min(5, target // 2)
    readiness.submit_simulated_order(
        ledger,
        order_id="pending-tcs",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=pending,
        limit_price_paise=20_000,
        session=OPENING,
    )
    review = _run_review(ledger, _snapshot(), _evidence(), request_time=request)
    row = next(row for row in review["holdings"] if row["symbol"] == "TCS")
    assert row["pending_buy_shares"] == pending
    assert row["projected_start_shares"] == pending
    assert row["requested_change"] == target - pending
    assert (
        row["resulting_quantity"]
        == row["projected_start_shares"] + row["planned_change"]
    )
    blocked_ledger, _ = _ledger(tmp_path / "blocked")
    blocked_snapshot = _snapshot(
        gtts=readiness.SectionRead(
            status="OK",
            rows=(
                {"rule_id": "g9", "symbol": HOLDING, "side": "SELL", "status": None},
            ),
        )
    )
    blocked = _run_review(
        blocked_ledger, blocked_snapshot, _evidence(), request_time=request
    )
    assert blocked["assessment_status"] == "BLOCKED"
    assert all(row["action"] == "NOT_ASSESSED" for row in blocked["holdings"])
    assert all(row["planned_change"] is None for row in blocked["holdings"])


def test_plan_nets_pending_orders_and_enforces_issuer_and_sector_caps():
    plan_pending = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={"A": 10},
        cash_paise=1_000_000,
        weights={},
        closes_paise={"A": 100_000},
        liquidity_reference_paise={"A": 10**13},
        stress_bps=0,
        pending_sells={"A": 4},
    )
    row = plan_pending["rows"]["A"]
    assert row["pending_sell_shares"] == 4
    assert row["projected_start_shares"] == 6
    assert row["requested_change"] == -6
    assert row["planned_change"] == -6
    assert row["resulting_quantity"] == 0
    base_kwargs = {
        "allocation": "0",
        "strategy_holdings": {},
        "cash_paise": 1_000_000,
        "weights": {"A": 0.1},
        "closes_paise": {"A": 100_000},
        "liquidity_reference_paise": {"A": 10**13},
        "stress_bps": 0,
    }
    allowed = readiness.plan_active_allocation(
        **base_kwargs,
        concentration={
            "total_equity_paise": 1_000_000,
            "issuer_by_symbol": {"A": "ISSA"},
            "industry_by_symbol": {"A": "IND"},
            "other_issuer_value_paise": {},
            "other_sector_value_paise": {},
        },
    )
    assert allowed["rows"]["A"]["action"] == "BUY"
    issuer_blocked = readiness.plan_active_allocation(
        **base_kwargs,
        concentration={
            "total_equity_paise": 1_000_000,
            "issuer_by_symbol": {"A": "ISSA"},
            "industry_by_symbol": {"A": "IND"},
            "other_issuer_value_paise": {"ISSA": 60_000},
            "other_sector_value_paise": {},
        },
    )
    assert issuer_blocked["rows"]["A"]["action"] == "BLOCKED"
    assert issuer_blocked["rows"]["A"]["reason"] == "ISSUER_CONCENTRATION_LIMIT"
    assert issuer_blocked["rows"]["A"]["planned_change"] == 0
    sector_blocked = readiness.plan_active_allocation(
        **base_kwargs,
        concentration={
            "total_equity_paise": 1_000_000,
            "issuer_by_symbol": {"A": "ISSA"},
            "industry_by_symbol": {"A": "IND"},
            "other_issuer_value_paise": {},
            "other_sector_value_paise": {"IND": 200_000},
        },
    )
    assert sector_blocked["rows"]["A"]["action"] == "BLOCKED"
    assert sector_blocked["rows"]["A"]["reason"] == "SECTOR_CONCENTRATION_LIMIT"


def test_manual_strategy_trade_reconciliation_path(tmp_path):
    ledger, _ = _ledger(tmp_path)
    trade = {
        "trade_id": "manual-trade-1",
        "order_id": "manual-order-1",
        "symbol": "TCS",
        "side": "BUY",
        "quantity": 2,
        "price_paise": 10_000,
        "exchange": "NSE",
        "reported_at": "2026-12-18T15:30:00+05:30",
        "symbol_token": "token-tcs",
        "product_type": "DELIVERY",
    }
    order_row = {
        "order_id": "manual-order-1",
        "symbol": "TCS",
        "side": "BUY",
        "status": "COMPLETE",
        "quantity": 2,
        "filled_quantity": 2,
        "pending_quantity": 0,
        "exchange": "NSE",
        "price_paise": 10_000,
        "reported_at": "2026-12-18T15:30:00+05:30",
        "symbol_token": "token-tcs",
        "product_type": "DELIVERY",
        "exchange_order_id": "ex-manual-1",
    }
    trade_snapshot = _snapshot(
        trades=readiness.SectionRead(status="OK", rows=(trade,)),
        orders=readiness.SectionRead(status="OK", rows=(order_row,)),
    )
    applied = readiness.reconcile_manual_strategy_trade(
        ledger,
        trade=trade,
        allocation="0",
        isin=SECURITIES["TCS"].isin,
        net_cash_paise=20_040,
        source_receipt="contract-note-1",
        snapshot=trade_snapshot,
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        session=OPENING,
    )
    assert applied["status"] == "RECONCILED_FILL_APPLIED"
    assert readiness.strategy_shares(ledger, "0", "TCS") == 2
    assert ledger["allocations"]["0"]["cash_paise"] == ALLOCATION_CASH - 20_040
    assert ledger["orders"][0]["origin"] == "manual_strategy_trade"
    assert ledger["strategy_lots"][-1]["origin"] == "manual_strategy_trade"
    duplicate = readiness.reconcile_manual_strategy_trade(
        ledger,
        trade=trade,
        allocation="0",
        isin=SECURITIES["TCS"].isin,
        net_cash_paise=20_040,
        source_receipt="contract-note-1",
        snapshot=trade_snapshot,
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        session=OPENING,
    )
    assert duplicate["status"] == "DUPLICATE_FILL_IGNORED"
    with pytest.raises(readiness.ReadinessError, match="MANUAL_TRADE_EVIDENCE_INVALID"):
        readiness.reconcile_manual_strategy_trade(
            ledger,
            trade=trade,
            allocation="0",
            isin=SECURITIES["TCS"].isin,
            net_cash_paise=20_040,
            source_receipt="",
            snapshot=trade_snapshot,
            request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            session=OPENING,
        )
    with pytest.raises(
        readiness.ReadinessError, match="MANUAL_TRADE_SNAPSHOT_MISMATCH"
    ):
        readiness.reconcile_manual_strategy_trade(
            ledger,
            trade=trade,
            allocation="0",
            isin=SECURITIES["TCS"].isin,
            net_cash_paise=20_040,
            source_receipt="contract-note-1",
            snapshot=_snapshot(trades=readiness.SectionRead(status="OK", rows=())),
            request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            session=OPENING,
        )
    # A reconciled manual fill remains a verified holding, never labeled simulated.
    rows = list(_holdings_rows())
    rows.append(
        {
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "settled_shares": 2,
            "unsettled_shares": 0,
        }
    )
    review_snapshot = _snapshot(
        holdings=readiness.SectionRead(status="OK", rows=tuple(rows)),
        funds=_funds(
            available_paise=TOTAL_CASH - 20_040,
            net_paise=TOTAL_CASH - 20_040,
        ),
    )
    review = _run_review(
        ledger,
        review_snapshot,
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    tcs_row = next(row for row in review["holdings"] if row["symbol"] == "TCS")
    assert tcs_row["status"] == "VERIFIED"
    assert tcs_row["simulated_ledger_component"] is False
    assert "manual_strategy_trade" in tcs_row["ledger_origins"]
    manual_order = next(
        row
        for row in review["simulation"]["orders"]
        if row["order_id"] == "manual-order-1"
    )
    assert manual_order["row_type"] == "MANUAL_STRATEGY"
    assert "Simulated ledger orders" in readiness.render_report_text(review)
    # A failed manual reconciliation must roll back the newly created order.
    bad_trade = {
        "trade_id": "manual-sell-fail",
        "order_id": "manual-sell-fail-order",
        "symbol": "TCS",
        "side": "SELL",
        "quantity": 2,
        "price_paise": 10_000,
        "exchange": "NSE",
        "reported_at": "2026-12-18T15:31:00+05:30",
        "symbol_token": "token-tcs",
        "product_type": "DELIVERY",
    }
    bad_snapshot = _snapshot(
        trades=readiness.SectionRead(status="OK", rows=(bad_trade,)),
        orders=readiness.SectionRead(
            status="OK",
            rows=(
                {
                    "order_id": "manual-sell-fail-order",
                    "symbol": "TCS",
                    "side": "SELL",
                    "status": "COMPLETE",
                    "quantity": 2,
                    "filled_quantity": 2,
                    "pending_quantity": 0,
                    "exchange": "NSE",
                    "price_paise": 10_000,
                    "reported_at": "2026-12-18T15:31:00+05:30",
                    "symbol_token": "token-tcs",
                    "product_type": "DELIVERY",
                },
            ),
        ),
    )
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError, match="SELL_EXCEEDS_SETTLED_SHARES"):
        readiness.reconcile_manual_strategy_trade(
            ledger,
            trade=bad_trade,
            allocation="0",
            isin=SECURITIES["TCS"].isin,
            net_cash_paise=19_960,
            source_receipt="contract-note-2",
            snapshot=bad_snapshot,
            request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            session=OPENING,
        )
    assert json.dumps(ledger, sort_keys=True) == before


def test_settled_cash_order_across_calls_and_batch_atomicity(tmp_path):
    ledger, path = _ledger(tmp_path)
    change_one = {
        "account_id": "synthetic-account",
        "reference": "dep-1",
        "settled_at": "2026-12-19T09:00:00+05:30",
        "kind": "SETTLED_DEPOSIT",
        "amount_paise": 1000,
        "allocations_paise": {"0": 250, "5": 250, "10": 250, "15": 250},
        "balance_after_paise": TOTAL_CASH + 1000,
    }
    readiness.apply_settled_cash_changes(
        ledger, [change_one], request_time=datetime(2026, 12, 19, 10, 0, tzinfo=IST)
    )
    before = json.dumps(ledger, sort_keys=True)
    older = {
        **change_one,
        "reference": "dep-0",
        "settled_at": "2026-12-19T08:00:00+05:30",
        "balance_after_paise": TOTAL_CASH + 2000,
    }
    with pytest.raises(readiness.ReadinessError, match="CASH_CHANGE_TIME_OUT_OF_ORDER"):
        readiness.apply_settled_cash_changes(
            ledger, [older], request_time=datetime(2026, 12, 19, 10, 0, tzinfo=IST)
        )
    assert json.dumps(ledger, sort_keys=True) == before
    later_change = {
        **change_one,
        "reference": "dep-2",
        "settled_at": "2026-12-19T10:00:00+05:30",
        "amount_paise": 500,
        "allocations_paise": {"0": 500, "5": 0, "10": 0, "15": 0},
        "balance_after_paise": TOTAL_CASH + 1500,
    }
    bad_change = {
        **change_one,
        "reference": "bad",
        "settled_at": "2026-12-19T10:30:00+05:30",
        "balance_after_paise": TOTAL_CASH,
    }
    with pytest.raises(readiness.ReadinessError, match="CASH_CHANGE_BALANCE_MISMATCH"):
        readiness.apply_settled_cash_changes(
            ledger,
            [later_change, bad_change],
            request_time=datetime(2026, 12, 19, 11, 0, tzinfo=IST),
        )
    assert json.dumps(ledger, sort_keys=True) == before


def test_settlement_rejects_same_session_before_t1(tmp_path):
    ledger, _ = _ledger(tmp_path)
    readiness.submit_simulated_order(
        ledger,
        order_id="buy-t1",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=2,
        limit_price_paise=10_005,
        session=OPENING,
    )
    readiness.reconcile_fill(
        ledger,
        {
            "fill_id": "buy-t1-fill",
            "order_id": "buy-t1",
            "allocation": "0",
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "side": "BUY",
            "shares": 2,
            "price_paise": 10_000,
            "net_cash_paise": 20_040,
            "session": OPENING,
            "reconciled": True,
        },
    )
    readiness.settle_strategy_purchase(
        ledger,
        allocation="0",
        symbol="TCS",
        shares=2,
        settlement_reference="settle-buy-t1",
        settled_at=datetime(2026, 12, 21, 9, 0, tzinfo=IST),
    )
    readiness.submit_simulated_order(
        ledger,
        order_id="sell-t1",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="SELL",
        quantity=2,
        limit_price_paise=None,
        session="2026-12-21",
    )
    readiness.reconcile_fill(
        ledger,
        {
            "fill_id": "sell-t1-fill",
            "order_id": "sell-t1",
            "allocation": "0",
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "side": "SELL",
            "shares": 2,
            "price_paise": 10_100,
            "net_cash_paise": 20_160,
            "session": "2026-12-21",
            "reconciled": True,
        },
    )
    with pytest.raises(readiness.ReadinessError, match="SETTLEMENT_BEFORE_T1"):
        readiness.settle_pending_sale(
            ledger,
            fill_id="sell-t1-fill",
            settlement_reference="settle-same-day",
            settled_at=datetime(2026, 12, 21, 16, 0, tzinfo=IST),
        )


def test_funds_freshness_failure_blocks_review(tmp_path):
    ledger, _ = _ledger(tmp_path)
    stale_snapshot = _snapshot(funds=_funds(observed_at="2026-12-17T15:45:00+05:30"))
    review = _run_review(
        ledger,
        stale_snapshot,
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert "ACCOUNT_FUNDS_STALE" in review["blockers"]


def test_reference_history_binding_and_receipt_validation():
    scan = _scan()
    history = scan.reference_history["25"]
    bad_sessions = replace(
        scan,
        reference_history={
            **scan.reference_history,
            "25": replace(
                history,
                sessions=(*history.sessions[:-1], "2026-12-17"),
            ),
        },
    )
    result = readiness.verify_market_evidence(
        _evidence(scan=bad_sessions, scans={OPENING: bad_sessions})
    )
    assert "REFERENCE_HISTORY_INVALID" in result["blockers"]
    bad_receipt = replace(
        scan,
        reference_history={
            **scan.reference_history,
            "25": replace(history, account_receipt=""),
        },
    )
    result = readiness.verify_market_evidence(
        _evidence(scan=bad_receipt, scans={OPENING: bad_receipt})
    )
    assert "REFERENCE_RECEIPT_MISSING" in result["blockers"]
    bad_profile = replace(
        scan,
        reference_history={
            **scan.reference_history,
            "50": replace(scan.reference_history["50"], extra_bps=0),
        },
    )
    result = readiness.verify_market_evidence(
        _evidence(scan=bad_profile, scans={OPENING: bad_profile})
    )
    assert "REFERENCE_PROFILE_MISMATCH" in result["blockers"]


def test_record_review_rejects_tampered_digest_and_load_verifies_replay(tmp_path):
    ledger, path = _ledger(tmp_path)
    request = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    review = _run_review(ledger, _snapshot(), _evidence(), request_time=request)
    tampered = dict(review)
    tampered["report_digest"] = "0" * 64
    with pytest.raises(readiness.ReadinessError, match="REVIEW_DIGEST_INVALID"):
        readiness.record_review(path, tampered)
    recorded = readiness.record_review(path, review)
    assert recorded["status"] == "REVIEW_RECORDED"
    loaded = readiness.load_ledger(path)
    assert len(loaded["reviews"]) == 1


def test_t1_shares_not_sellable_and_snapshot_warnings_preserved(tmp_path):
    ledger, _ = _ledger(tmp_path)
    plan = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={"A": 7},
        cash_paise=1_000_000,
        weights={},
        closes_paise={"A": 100_000},
        liquidity_reference_paise={"A": 10**13},
        stress_bps=0,
        settled_sellable_by_symbol={"A": 5},
    )
    row = plan["rows"]["A"]
    assert row["planned_change"] == -5
    assert row["resulting_quantity"] == 2
    assert row["action"] == "TRIM"
    assert row["reason"] == "UNSETTLED_SHARES_LOCKED"
    warning_snapshot = _snapshot(
        holdings=readiness.SectionRead(
            status="OK",
            rows=tuple(_holdings_rows()),
            limitations=("T1_QUANTITY_PRESENT",),
        )
    )
    review = _run_review(
        ledger,
        warning_snapshot,
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert "HOLDINGS:T1_QUANTITY_PRESENT" in review["warnings"]
    assert warning_snapshot.digest() != _snapshot().digest()


def test_purchase_settlement_t1_and_replay_tamper_guards(tmp_path):
    ledger, path = _ledger(tmp_path)
    readiness.submit_simulated_order(
        ledger,
        order_id="buy-settle",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=2,
        limit_price_paise=10_005,
        session=OPENING,
    )
    readiness.reconcile_fill(
        ledger,
        {
            "fill_id": "buy-settle-fill",
            "order_id": "buy-settle",
            "allocation": "0",
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "side": "BUY",
            "shares": 2,
            "price_paise": 10_000,
            "net_cash_paise": 20_040,
            "session": OPENING,
            "reconciled": True,
        },
    )
    readiness.submit_simulated_order(
        ledger,
        order_id="sell-unsettled",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="SELL",
        quantity=2,
        limit_price_paise=None,
        session=OPENING,
    )
    with pytest.raises(readiness.ReadinessError, match="SELL_EXCEEDS_SETTLED_SHARES"):
        readiness.reconcile_fill(
            ledger,
            {
                "fill_id": "sell-unsettled-fill",
                "order_id": "sell-unsettled",
                "allocation": "0",
                "symbol": "TCS",
                "isin": SECURITIES["TCS"].isin,
                "side": "SELL",
                "shares": 2,
                "price_paise": 10_100,
                "net_cash_paise": 20_160,
                "session": OPENING,
                "reconciled": True,
            },
        )
    with pytest.raises(readiness.ReadinessError, match="PURCHASE_SETTLEMENT_BEFORE_T1"):
        readiness.settle_strategy_purchase(
            ledger,
            allocation="0",
            symbol="TCS",
            shares=2,
            settlement_reference="settle-too-early",
            settled_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        )
    settled = readiness.settle_strategy_purchase(
        ledger,
        allocation="0",
        symbol="TCS",
        shares=2,
        settlement_reference="settle-buy-2",
        settled_at=datetime(2026, 12, 21, 9, 0, tzinfo=IST),
    )
    assert settled["status"] == "PURCHASE_SETTLEMENT_APPLIED"
    readiness.save_ledger(path, ledger)
    assert readiness.load_ledger(path)["strategy_lots"][-1]["unsettled_shares"] == 0
    sold = readiness.load_ledger(path)
    readiness.submit_simulated_order(
        sold,
        order_id="sell-t1-check",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="SELL",
        quantity=2,
        limit_price_paise=None,
        session="2026-12-21",
    )
    readiness.reconcile_fill(
        sold,
        {
            "fill_id": "sell-t1-check-fill",
            "order_id": "sell-t1-check",
            "allocation": "0",
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "side": "SELL",
            "shares": 2,
            "price_paise": 10_100,
            "net_cash_paise": 20_160,
            "session": "2026-12-21",
            "reconciled": True,
        },
    )
    sale_day = "2026-12-21T16:00:00+05:30"
    sold["settlement_events"] = [
        {
            "fill_id": "sell-t1-check-fill",
            "allocation": "0",
            "settlement_reference": "same-day-ref",
            "settled_at": sale_day,
            "net_cash_paise": 20_160,
        }
    ]
    sold["settled_sales"] = {
        "sell-t1-check-fill": {
            "settlement_reference": "same-day-ref",
            "settled_at": sale_day,
            "net_cash_paise": 20_160,
            "allocation": "0",
        }
    }
    book = sold["allocations"]["0"]
    book["pending_sales"] = []
    book["unsettled_cash_paise"] = 0
    book["cash_paise"] += 20_160
    differences = readiness.replay_ledger(sold)["differences"]
    assert any(item.startswith("settlement_before_t1:") for item in differences)


def test_open_non_session_naive_boundary_and_reference_weekend_calendar(tmp_path):
    ledger, _ = _ledger(tmp_path)
    saturday = datetime(2026, 12, 19, 10, 0, tzinfo=IST)
    scan18 = _scan(
        action_checks={
            symbol: readiness.ActionCheck(
                symbol=symbol,
                isin=SECURITIES[symbol].isin,
                coverage="VERIFIED",
                checked_through="2026-12-19",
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
            bid_paise=9_900,
            ask_paise=10_000,
            last_paise=9_950,
            lower_circuit_paise=9_000,
            upper_circuit_paise=11_000,
            quoted_at=saturday - timedelta(minutes=1),
            retrieved_at=saturday - timedelta(minutes=1),
            last_traded_at=saturday - timedelta(minutes=1),
        )
        for symbol in SYMBOLS
    }
    non_session = readiness.verify_market_evidence(
        _evidence(
            request_time=saturday,
            state="OPEN",
            scan=scan18,
            scans={OPENING: scan18},
            exchange_sessions=_calendar((), scan18),
            latest_completed_session=OPENING,
            current_open=datetime(2026, 12, 19, 9, 15, tzinfo=IST),
            current_close=datetime(2026, 12, 19, 15, 30, tzinfo=IST),
            quotes=quotes,
        )
    )
    assert "NON_EXCHANGE_SESSION_DAY" in non_session["blockers"]
    naive = readiness.verify_market_evidence(
        _evidence(
            request_time=saturday,
            state="OPEN",
            scan=scan18,
            scans={OPENING: scan18},
            exchange_sessions=_calendar(("2026-12-19",), scan18),
            latest_completed_session=OPENING,
            current_open=datetime(2026, 12, 19, 9, 15),
            current_close=datetime(2026, 12, 19, 15, 30),
            quotes=quotes,
        )
    )
    assert "SESSION_BOUNDARY_INVALID" in naive["blockers"]
    weekend_history = _scan()
    history = weekend_history.reference_history["25"]
    end = date(2026, 12, 18)
    calendar_days = tuple(
        (end - timedelta(days=offset)).isoformat() for offset in range(251, -1, -1)
    )
    bad_scan = replace(
        weekend_history,
        reference_history={
            **weekend_history.reference_history,
            "25": replace(history, sessions=calendar_days),
        },
    )
    result = readiness.verify_market_evidence(
        _evidence(
            scan=bad_scan,
            scans={OPENING: bad_scan},
            exchange_sessions=readiness._reference_sessions(OPENING, 252),
        )
    )
    assert "REFERENCE_HISTORY_INVALID" in result["blockers"]
    sunday_scan = _scan()
    sunday_sessions = (*sunday_scan.reference_history["25"].sessions[:-1], "2026-12-20")
    sunday_scan = replace(
        sunday_scan,
        reference_history={
            **sunday_scan.reference_history,
            "25": replace(
                sunday_scan.reference_history["25"], sessions=sunday_sessions
            ),
        },
    )
    sunday_result = readiness.verify_market_evidence(
        _evidence(
            scan=sunday_scan,
            scans={OPENING: sunday_scan},
            exchange_sessions=sunday_sessions,
        )
    )
    assert "CALENDAR_SESSIONS_INVALID" in sunday_result["blockers"]


def test_cash_change_digest_normalizes_timestamp_and_replays(tmp_path):
    ledger, path = _ledger(tmp_path)
    change = {
        "account_id": "synthetic-account",
        "reference": "normalize-1",
        "settled_at": "2026-12-19 09:00:00+05:30",
        "kind": "SETTLED_DEPOSIT",
        "amount_paise": 1000,
        "allocations_paise": {"0": 250, "5": 250, "10": 250, "15": 250},
        "balance_after_paise": TOTAL_CASH + 1000,
    }
    readiness.apply_settled_cash_changes(
        ledger, [change], request_time=datetime(2026, 12, 19, 10, 0, tzinfo=IST)
    )
    readiness.save_ledger(path, ledger)
    assert (
        readiness.replay_ledger(readiness.load_ledger(path))["status"] == "REPLAY_MATCH"
    )


def test_manual_trade_rejects_bad_snapshots_and_colliding_simulated_order(tmp_path):
    ledger, _ = _ledger(tmp_path)
    trade = {
        "trade_id": "manual-t2",
        "order_id": "manual-o2",
        "symbol": "TCS",
        "side": "BUY",
        "quantity": 2,
        "price_paise": 10_000,
        "exchange": "NSE",
        "reported_at": "2026-12-18T15:30:00+05:30",
        "symbol_token": "token-tcs",
        "product_type": "DELIVERY",
    }
    order_row = {
        "order_id": "manual-o2",
        "symbol": "TCS",
        "side": "BUY",
        "status": "COMPLETE",
        "quantity": 2,
        "filled_quantity": 2,
        "pending_quantity": 0,
        "exchange": "NSE",
        "price_paise": 10_000,
        "reported_at": "2026-12-18T15:30:00+05:30",
        "symbol_token": "token-tcs",
        "product_type": "DELIVERY",
    }
    for bad_trades in (
        readiness.SectionRead(status="FAILED", rows=(trade,)),
        readiness.SectionRead(status="TRUNCATED", rows=(trade,)),
        readiness.SectionRead(status="NULL", rows=()),
        readiness.SectionRead(
            status="OK", rows=(trade,), limitations=("TRADES_TRUNCATED",)
        ),
    ):
        with pytest.raises(
            readiness.ReadinessError, match="MANUAL_TRADE_SNAPSHOT_INVALID"
        ):
            readiness.reconcile_manual_strategy_trade(
                ledger,
                trade=trade,
                allocation="0",
                isin=SECURITIES["TCS"].isin,
                net_cash_paise=20_040,
                source_receipt="note",
                snapshot=_snapshot(
                    trades=bad_trades,
                    orders=readiness.SectionRead(status="OK", rows=(order_row,)),
                ),
                request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
                session=OPENING,
            )
    good_snapshot = _snapshot(
        trades=readiness.SectionRead(status="OK", rows=(trade,)),
        orders=readiness.SectionRead(status="OK", rows=(order_row,)),
        returned_account_ids=("WRONG",),
    )
    with pytest.raises(readiness.ReadinessError, match="MANUAL_TRADE_ACCOUNT_MISMATCH"):
        readiness.reconcile_manual_strategy_trade(
            ledger,
            trade=trade,
            allocation="0",
            isin=SECURITIES["TCS"].isin,
            net_cash_paise=20_040,
            source_receipt="note",
            snapshot=good_snapshot,
            request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            session=OPENING,
        )
    readiness.submit_simulated_order(
        ledger,
        order_id="manual-o2",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=2,
        limit_price_paise=10_005,
        session=OPENING,
        origin="simulated",
    )
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(
        readiness.ReadinessError, match="MANUAL_TRADE_ORDER_ORIGIN_MISMATCH"
    ):
        readiness.reconcile_manual_strategy_trade(
            ledger,
            trade=trade,
            allocation="0",
            isin=SECURITIES["TCS"].isin,
            net_cash_paise=20_040,
            source_receipt="note",
            snapshot=_snapshot(
                trades=readiness.SectionRead(status="OK", rows=(trade,)),
                orders=readiness.SectionRead(status="OK", rows=(order_row,)),
            ),
            request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            session=OPENING,
        )
    assert json.dumps(ledger, sort_keys=True) == before


def test_manual_trade_multifill_order_supports_two_executions(tmp_path):
    ledger, _ = _ledger(tmp_path)
    first = {
        "trade_id": "mf-1",
        "order_id": "manual-mf",
        "symbol": "TCS",
        "side": "BUY",
        "quantity": 2,
        "price_paise": 10_000,
        "exchange": "NSE",
        "reported_at": "2026-12-18T15:30:00+05:30",
        "symbol_token": "token-tcs",
        "product_type": "DELIVERY",
    }
    second = {
        **first,
        "trade_id": "mf-2",
        "quantity": 2,
        "price_paise": 10_100,
    }
    order_row = {
        "order_id": "manual-mf",
        "symbol": "TCS",
        "side": "BUY",
        "status": "COMPLETE",
        "quantity": 4,
        "filled_quantity": 4,
        "pending_quantity": 0,
        "exchange": "NSE",
        "price_paise": 10_200,
        "reported_at": "2026-12-18T15:30:00+05:30",
        "symbol_token": "token-tcs",
        "product_type": "DELIVERY",
    }
    snapshot_one = _snapshot(
        trades=readiness.SectionRead(status="OK", rows=(first,)),
        orders=readiness.SectionRead(status="OK", rows=(order_row,)),
    )
    snapshot_two = _snapshot(
        trades=readiness.SectionRead(status="OK", rows=(second,)),
        orders=readiness.SectionRead(status="OK", rows=(order_row,)),
    )
    assert (
        readiness.reconcile_manual_strategy_trade(
            ledger,
            trade=first,
            allocation="0",
            isin=SECURITIES["TCS"].isin,
            net_cash_paise=20_040,
            source_receipt="note-1",
            snapshot=snapshot_one,
            request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            session=OPENING,
        )["status"]
        == "RECONCILED_FILL_APPLIED"
    )
    assert (
        readiness.reconcile_manual_strategy_trade(
            ledger,
            trade=second,
            allocation="0",
            isin=SECURITIES["TCS"].isin,
            net_cash_paise=20_240,
            source_receipt="note-2",
            snapshot=snapshot_two,
            request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            session=OPENING,
        )["status"]
        == "RECONCILED_FILL_APPLIED"
    )
    assert readiness.strategy_shares(ledger, "0", "TCS") == 4
    assert ledger["orders"][0]["quantity"] == 4
    assert ledger["orders"][0]["filled_shares"] == 4
    path = tmp_path / "multifill-ledger.json"
    readiness.save_ledger(path, ledger)
    reloaded = readiness.load_ledger(path)
    assert readiness.replay_ledger(reloaded)["status"] == "REPLAY_MATCH"
    assert readiness.strategy_shares(reloaded, "0", "TCS") == 4


def test_active_allocation_t1_sell_cap_uses_own_settled_lots(tmp_path):
    ledger, _ = _ledger(tmp_path)
    # Seed a settled same-symbol lot in another allocation and an unsettled lot
    # in the active allocation at the ledger/helper level.
    ledger["strategy_lots"].append(
        {
            "lot_id": "other-settled",
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "allocation": "5",
            "shares": 5,
            "origin": "opening_statement",
            "opened_session": OPENING,
            "managed_by": "STRATEGY",
            "unsettled_shares": 0,
        }
    )
    ledger["strategy_lots"].append(
        {
            "lot_id": "active-unsettled",
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "allocation": "0",
            "shares": 2,
            "origin": "reconciled_fill",
            "opened_session": OPENING,
            "managed_by": "STRATEGY",
            "unsettled_shares": 2,
        }
    )
    assert (
        readiness._ledger_settled_strategy_holdings_for(ledger, "0").get("TCS", 0) == 0
    )
    assert readiness._ledger_settled_strategy_holdings_for(ledger, "5")["TCS"] == 5
    active_settled = readiness._ledger_settled_strategy_holdings_for(ledger, "0")
    broker_settled = 5
    cap = min(broker_settled, active_settled.get("TCS", 0))
    plan = readiness.plan_active_allocation(
        allocation="0",
        strategy_holdings={"TCS": 2},
        cash_paise=1_000_000,
        weights={},
        closes_paise={"TCS": 100_000},
        liquidity_reference_paise={"TCS": 10**13},
        stress_bps=0,
        settled_sellable_by_symbol={"TCS": cap},
    )
    row = plan["rows"]["TCS"]
    assert row["planned_change"] == 0
    assert row["action"] == "BLOCKED"
    assert row["reason"] == "UNSETTLED_SHARES_LOCKED"
    assert row["resulting_quantity"] == 2
    # Exercise the run_review path: active allocation has 1000 unsettled TCS;
    # another allocation has 5 settled TCS; sells must remain capped at the
    # active allocation's own settled shares (zero).
    review_ledger, _ = _ledger(tmp_path / "review-t1")
    review_ledger["strategy_lots"].append(
        {
            "lot_id": "other-settled-review",
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "allocation": "5",
            "shares": 5,
            "origin": "opening_statement",
            "opened_session": OPENING,
            "managed_by": "STRATEGY",
            "unsettled_shares": 0,
        }
    )
    review_ledger["strategy_lots"].append(
        {
            "lot_id": "active-unsettled-review",
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "allocation": "0",
            "shares": 1000,
            "origin": "reconciled_fill",
            "opened_session": OPENING,
            "managed_by": "STRATEGY",
            "unsettled_shares": 1000,
        }
    )
    holdings_rows = (
        *_holdings_rows(),
        {
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "settled_shares": 5,
            "unsettled_shares": 1000,
        },
    )
    review = _run_review(
        review_ledger,
        _snapshot(holdings=readiness.SectionRead(status="OK", rows=holdings_rows)),
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW"
    tcs_review = next(item for item in review["holdings"] if item["symbol"] == "TCS")
    assert tcs_review["planned_change"] == 0
    assert tcs_review["action"] == "BLOCKED"
    assert tcs_review["reason"] == "UNSETTLED_SHARES_LOCKED"
    assert tcs_review["settled_shares"] == 0
    assert tcs_review["unsettled_shares"] == 1000
    assert tcs_review["sellable_shares"] == 0


def test_saturday_special_session_verifies_and_reviews(tmp_path):
    ledger, _ = _ledger(tmp_path)
    saturday = "2026-12-19"
    sessions = (*readiness._reference_sessions("2026-12-18", 251), saturday)
    assert sessions[-1] == saturday and len(sessions) == 252
    action_checks = {
        symbol: readiness.ActionCheck(
            symbol=symbol,
            isin=SECURITIES[symbol].isin,
            coverage="VERIFIED",
            checked_through=saturday,
        )
        for symbol in SYMBOLS
    }
    base_scan = _scan(
        session=saturday,
        action_checks=action_checks,
        returns=_returns(elevated=True),
    )
    scan = replace(
        base_scan,
        reference_history={
            key: replace(history, sessions=sessions)
            for key, history in base_scan.reference_history.items()
        },
    )
    assert scan.reference_history["25"].sessions == sessions
    evidence = readiness.MarketEvidence(
        request_time=datetime(2026, 12, 19, 16, 0, tzinfo=IST),
        market_state="AFTER_CLOSE",
        calendar_verified=True,
        latest_completed_session=saturday,
        current_session_open=None,
        current_session_close=datetime(2026, 12, 19, 15, 30, tzinfo=IST),
        scans={saturday: scan},
        quotes={},
        exchange_sessions=sessions,
    )
    checked = readiness.verify_market_evidence(evidence, required_symbols=set(SYMBOLS))
    assert checked["status"] == "VERIFIED"
    targets = readiness.selective_targets(
        scan=scan,
        holdings_by_symbol={"RELIANCE": 20, "HINDUNILVR": 5},
        veto=set(),
        cost_bps=25,
        exchange_sessions=sessions,
        strict_calendar=True,
    )
    assert targets["eligible"] is True
    review = _run_review(
        ledger,
        _snapshot(observed_at=datetime(2026, 12, 19, 15, 55, tzinfo=IST)),
        evidence,
        request_time=datetime(2026, 12, 19, 16, 0, tzinfo=IST),
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW"
    assert review["ranking_session"] == saturday


def test_manual_trade_rejects_future_reported_session_and_stale_snapshot(tmp_path):
    ledger, _ = _ledger(tmp_path)
    trade = {
        "trade_id": "manual-future",
        "order_id": "manual-future-order",
        "symbol": "TCS",
        "side": "BUY",
        "quantity": 2,
        "price_paise": 10_000,
        "exchange": "NSE",
        "reported_at": "2026-12-25T10:00:00+05:30",
        "symbol_token": "token-tcs",
        "product_type": "DELIVERY",
    }
    order_row = {
        "order_id": "manual-future-order",
        "symbol": "TCS",
        "side": "BUY",
        "status": "COMPLETE",
        "quantity": 2,
        "filled_quantity": 2,
        "pending_quantity": 0,
        "exchange": "NSE",
        "price_paise": 10_000,
        "reported_at": "2026-12-18T15:30:00+05:30",
        "symbol_token": "token-tcs",
        "product_type": "DELIVERY",
    }
    snapshot = _snapshot(
        trades=readiness.SectionRead(status="OK", rows=(trade,)),
        orders=readiness.SectionRead(status="OK", rows=(order_row,)),
    )
    with pytest.raises(readiness.ReadinessError, match="MANUAL_TRADE_SNAPSHOT_INVALID"):
        readiness.reconcile_manual_strategy_trade(
            ledger,
            trade=trade,
            allocation="0",
            isin=SECURITIES["TCS"].isin,
            net_cash_paise=20_040,
            source_receipt="note",
            snapshot=snapshot,
            request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            session=None,
        )
    same_day_trade = dict(
        trade,
        trade_id="manual-stale",
        order_id="manual-future-order",
        reported_at="2026-12-18T10:00:00+05:30",
    )
    stale_snapshot = _snapshot(
        observed_at=datetime(2026, 12, 17, 15, 45, tzinfo=IST),
        trades=readiness.SectionRead(status="OK", rows=(same_day_trade,)),
        orders=readiness.SectionRead(status="OK", rows=(order_row,)),
    )
    with pytest.raises(readiness.ReadinessError, match="MANUAL_TRADE_SNAPSHOT_INVALID"):
        readiness.reconcile_manual_strategy_trade(
            ledger,
            trade=same_day_trade,
            allocation="0",
            isin=SECURITIES["TCS"].isin,
            net_cash_paise=20_040,
            source_receipt="note",
            snapshot=stale_snapshot,
            request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            session=OPENING,
        )


def _current_action_checks(checked_through="2026-12-21"):
    return {
        symbol: readiness.ActionCheck(
            symbol=symbol,
            isin=SECURITIES[symbol].isin,
            coverage="VERIFIED",
            checked_through=checked_through,
        )
        for symbol in SYMBOLS
    }


def _open_quote(
    symbol,
    *,
    quoted,
    retrieved,
    bid=10_000,
    ask=10_010,
    last=10_005,
):
    security = SECURITIES[symbol]
    return readiness.Quote(
        symbol=symbol,
        isin=security.isin,
        exchange="NSE",
        series="EQ",
        trading_status="ACTIVE",
        bid_paise=bid,
        ask_paise=ask,
        last_paise=last,
        lower_circuit_paise=9_000,
        upper_circuit_paise=11_000,
        quoted_at=quoted,
        retrieved_at=retrieved,
        last_traded_at=quoted,
    )


def _open_evidence(
    request_time,
    *,
    quoted,
    retrieved,
    ask_overrides=None,
    scan=None,
    close=None,
):
    open_scan = scan or _scan(action_checks=_current_action_checks())
    overrides = ask_overrides or {}
    quotes = {
        symbol: _open_quote(
            symbol,
            quoted=quoted,
            retrieved=retrieved,
            ask=overrides.get(symbol, 10_010),
        )
        for symbol in SYMBOLS
    }
    return readiness.MarketEvidence(
        request_time=request_time,
        market_state="OPEN",
        calendar_verified=True,
        latest_completed_session=OPENING,
        current_session_open=datetime(2026, 12, 21, 9, 15, tzinfo=IST),
        current_session_close=close or datetime(2026, 12, 21, 15, 30, tzinfo=IST),
        scans={OPENING: open_scan},
        quotes=quotes,
        exchange_sessions=_calendar(("2026-12-18", "2026-12-21"), open_scan),
    )


def test_recheck_separates_economic_state_from_timestamps_and_detects_changes(
    tmp_path,
):
    ledger, _ = _ledger(tmp_path)
    first_time = datetime(2026, 12, 21, 10, 0, tzinfo=IST)
    first_observed = datetime(2026, 12, 21, 9, 55, tzinfo=IST)
    second_observed = datetime(2026, 12, 21, 10, 1, tzinfo=IST)
    second_time = datetime(2026, 12, 21, 10, 2, tzinfo=IST)
    first_snapshot = _snapshot(observed_at=first_observed)
    second_snapshot = _snapshot(observed_at=second_observed)
    first_evidence = _open_evidence(
        first_time,
        quoted=datetime(2026, 12, 21, 9, 59, 30, tzinfo=IST),
        retrieved=datetime(2026, 12, 21, 9, 59, 45, tzinfo=IST),
    )
    second_evidence = _open_evidence(
        second_time,
        quoted=datetime(2026, 12, 21, 10, 1, 30, tzinfo=IST),
        retrieved=datetime(2026, 12, 21, 10, 1, 45, tzinfo=IST),
    )
    assert first_snapshot.digest() != second_snapshot.digest()
    assert first_snapshot.state_digest() == second_snapshot.state_digest()
    assert first_evidence.digest() != second_evidence.digest()
    assert first_evidence.state_digest() == second_evidence.state_digest()
    verified = readiness.run_review(
        ledger,
        first_snapshot,
        first_evidence,
        request_time=first_time,
        recheck=lambda: (second_snapshot, second_evidence),
    )
    assert verified["assessment_status"] == "VERIFIED_REVIEW"
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" not in verified["blockers"]
    assert "RECHECK_CLOCK_ROLLBACK" not in verified["blockers"]
    changed_funds = _snapshot(
        observed_at=second_observed,
        funds=_funds(
            observed_at=second_observed.isoformat(),
            available_paise=TOTAL_CASH - 1,
            net_paise=TOTAL_CASH - 1,
        ),
    )
    changed_holding_rows = tuple(
        {
            **row,
            "settled_shares": row["settled_shares"] - 1
            if row["symbol"] == HOLDING
            else row["settled_shares"],
        }
        for row in _holdings_rows()
    )
    changed_holdings = replace(
        second_snapshot,
        holdings=readiness.SectionRead(status="OK", rows=changed_holding_rows),
    )
    changed_orders = replace(
        second_snapshot,
        orders=readiness.SectionRead(
            status="OK",
            rows=(
                {
                    "order_id": "o-1",
                    "symbol": HOLDING,
                    "side": "BUY",
                    "status": "COMPLETE",
                    "quantity": 1,
                    "filled_quantity": 1,
                    "pending_quantity": 0,
                    "exchange": "NSE",
                },
            ),
        ),
    )
    changed_gtts = replace(
        second_snapshot,
        gtts=readiness.SectionRead(
            status="OK",
            rows=(
                {
                    "rule_id": "g-1",
                    "symbol": HOLDING,
                    "side": "SELL",
                    "status": "NEW",
                    "quantity": 1,
                },
            ),
        ),
    )
    reordered = replace(
        second_snapshot,
        holdings=readiness.SectionRead(
            status="OK", rows=tuple(reversed(_holdings_rows()))
        ),
    )
    changed_provenance = replace(
        second_snapshot,
        holdings=readiness.SectionRead(
            status="OK",
            rows=tuple(_holdings_rows()),
            limitations=("DAY_CHANGE_UNAVAILABLE",),
        ),
    )
    changed_quote = _open_evidence(
        second_time,
        quoted=datetime(2026, 12, 21, 10, 1, 30, tzinfo=IST),
        retrieved=datetime(2026, 12, 21, 10, 1, 45, tzinfo=IST),
        ask_overrides={HOLDING: 10_020},
    )
    changed_expiry = _open_evidence(
        second_time,
        quoted=datetime(2026, 12, 21, 10, 1, 30, tzinfo=IST),
        retrieved=datetime(2026, 12, 21, 10, 1, 45, tzinfo=IST),
        close=datetime(2026, 12, 21, 15, 31, tzinfo=IST),
    )
    changed_cases = (
        (changed_funds, second_evidence),
        (changed_holdings, second_evidence),
        (changed_orders, second_evidence),
        (changed_gtts, second_evidence),
        (reordered, second_evidence),
        (changed_provenance, second_evidence),
        (second_snapshot, changed_quote),
        (second_snapshot, changed_expiry),
    )
    for mutated_snapshot, mutated_evidence in changed_cases:
        blocked = readiness.run_review(
            ledger,
            first_snapshot,
            first_evidence,
            request_time=first_time,
            recheck=lambda m_snapshot=mutated_snapshot, m_evidence=mutated_evidence: (
                m_snapshot,
                m_evidence,
            ),
        )
        assert blocked["assessment_status"] == "BLOCKED"
        assert "EVIDENCE_CHANGED_DURING_CALCULATION" in blocked["blockers"]
        assert blocked["manual_entry_table"] == []


def test_recheck_blocks_stale_data_clock_rollback_and_refresh_failure(tmp_path):
    ledger, _ = _ledger(tmp_path)
    first_time = datetime(2026, 12, 21, 10, 0, tzinfo=IST)
    first_snapshot = _snapshot(observed_at=datetime(2026, 12, 21, 9, 55, tzinfo=IST))
    first_evidence = _open_evidence(
        first_time,
        quoted=datetime(2026, 12, 21, 9, 59, 30, tzinfo=IST),
        retrieved=datetime(2026, 12, 21, 9, 59, 45, tzinfo=IST),
    )
    stale_snapshot = _snapshot(observed_at=datetime(2026, 12, 21, 10, 1, tzinfo=IST))
    stale_evidence = _open_evidence(
        datetime(2026, 12, 21, 10, 20, tzinfo=IST),
        quoted=datetime(2026, 12, 21, 10, 1, 30, tzinfo=IST),
        retrieved=datetime(2026, 12, 21, 10, 1, 45, tzinfo=IST),
    )
    stale = readiness.run_review(
        ledger,
        first_snapshot,
        first_evidence,
        request_time=first_time,
        recheck=lambda: (stale_snapshot, stale_evidence),
    )
    assert stale["assessment_status"] == "BLOCKED"
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" not in stale["blockers"]
    assert "ACCOUNT_SNAPSHOT_STALE" in stale["blockers"]
    assert "ACCOUNT_FUNDS_STALE" in stale["blockers"]
    assert "QUOTE_STALE" in stale["blockers"]
    rolled_snapshot = _snapshot(observed_at=datetime(2026, 12, 21, 9, 54, tzinfo=IST))
    rolled_evidence = _open_evidence(
        datetime(2026, 12, 21, 9, 59, tzinfo=IST),
        quoted=datetime(2026, 12, 21, 9, 54, 30, tzinfo=IST),
        retrieved=datetime(2026, 12, 21, 9, 54, 45, tzinfo=IST),
    )
    rolled = readiness.run_review(
        ledger,
        first_snapshot,
        first_evidence,
        request_time=first_time,
        recheck=lambda: (rolled_snapshot, rolled_evidence),
    )
    assert rolled["assessment_status"] == "BLOCKED"
    assert "RECHECK_CLOCK_ROLLBACK" in rolled["blockers"]
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" not in rolled["blockers"]
    quote_rolled_snapshot = _snapshot(
        observed_at=datetime(2026, 12, 21, 10, 1, tzinfo=IST)
    )
    quote_rolled_evidence = _open_evidence(
        datetime(2026, 12, 21, 10, 2, tzinfo=IST),
        quoted=datetime(2026, 12, 21, 9, 58, tzinfo=IST),
        retrieved=datetime(2026, 12, 21, 10, 1, 45, tzinfo=IST),
    )
    quote_rolled = readiness.run_review(
        ledger,
        first_snapshot,
        first_evidence,
        request_time=first_time,
        recheck=lambda: (quote_rolled_snapshot, quote_rolled_evidence),
    )
    assert quote_rolled["assessment_status"] == "BLOCKED"
    assert "RECHECK_CLOCK_ROLLBACK" in quote_rolled["blockers"]
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" not in quote_rolled["blockers"]

    for blocked in (stale, rolled, quote_rolled):
        cash = blocked["cash"]["verified_cash"]
        assert cash["status"] == "BLOCKED"
        assert cash["usable_paise"] is None
        assert cash["headline_buying_power_paise"] is None
        assert cash["withdrawable_paise"] is None
        assert cash["ceiling_paise"] is None
        assert not any(item["status"] == "PASS" for item in cash["checklist"])
        recheck_entry = next(
            item
            for item in blocked["evidence_checklist"]
            if item["check"] == "recheck_validation"
        )
        assert recheck_entry["status"] == "BLOCKED"
        assert recheck_entry["cause"]

    def failed_recheck():
        raise readiness.ReadinessError("BROKER_AUTH_FAILED")

    failed = readiness.run_review(
        ledger,
        first_snapshot,
        first_evidence,
        request_time=first_time,
        recheck=failed_recheck,
    )
    assert failed["assessment_status"] == "BLOCKED"
    assert "RECHECK_FAILED" in failed["blockers"]
    assert "RECHECK_FAILED_BROKER_AUTH_FAILED" in failed["blockers"]
    assert failed["manual_entry_table"] == []


def test_snapshot_adapter_preserves_trade_timestamps_and_identity_evidence(
    tmp_path,
):
    ledger, _ = _ledger(tmp_path)

    class TimedClient:
        authenticated_client_code = "CLIENT"

        def funds_evidence(self):
            return SimpleNamespace(
                available=Decimal("1000000.00"),
                net=Decimal("1000000.00"),
                payout=Decimal("0"),
            )

        def _snapshot(self, rows=(), limitations=()):
            return SimpleNamespace(rows=rows, limitations=limitations)

        def holdings(self):
            return self._snapshot(())

        def positions(self):
            return self._snapshot(())

        def orders(self):
            return self._snapshot(
                (
                    SimpleNamespace(
                        order_id="ord-uuid-1",
                        exchange_order_id="ex-1",
                        trade_order_id="raw-1",
                        parent_order_id="parent-syn-1",
                        symbol="TCS-EQ",
                        exchange="NSE",
                        symbol_token="12345",  # noqa: S106
                        side="BUY",
                        order_type="LIMIT",
                        product_type="DELIVERY",
                        variety="NORMAL",
                        status="COMPLETE",
                        status_message="Order modified",
                        quantity=Decimal("2"),
                        filled_quantity=Decimal("2"),
                        pending_quantity=Decimal("0"),
                        price=Decimal("100.00"),
                        trigger_price=None,
                        average_fill_price=Decimal("100.125"),
                        validity="DAY",
                        reported_at="2026-12-18T15:20:00+05:30",
                    ),
                )
            )

        def trades(self):
            return self._snapshot(
                (
                    SimpleNamespace(
                        trade_id="tr-1",
                        order_id="raw-1",
                        symbol="TCS-EQ",
                        exchange="NSE",
                        symbol_token="12345",  # noqa: S106
                        side="BUY",
                        product_type="DELIVERY",
                        quantity=Decimal("2"),
                        price=Decimal("100.00"),
                        trade_value=Decimal("200.00"),
                        reported_at="2026-12-18T15:20:01+05:30",
                    ),
                )
            )

        def checked_gtt_rules(self):
            return self._snapshot(
                (
                    SimpleNamespace(
                        rule_id="g-1",
                        symbol="TCS-EQ",
                        exchange="NSE",
                        symbol_token="12345",  # noqa: S106
                        side="SELL",
                        product_type="DELIVERY",
                        gtt_type="SINGLE",
                        quantity=Decimal("1"),
                        disclosed_quantity=Decimal("0"),
                        price=Decimal("110.00"),
                        trigger_price=Decimal("109.00"),
                        stoploss_price=None,
                        stoploss_trigger_price=None,
                        status="NEW",
                        created_at="2026-12-18T15:00:00+05:30",
                        updated_at="2026-12-18T15:00:00+05:30",
                        expires_at="2027-12-18T15:00:00+05:30",
                    ),
                )
            )

    snapshot = readiness.snapshot_from_angel_one_client(
        TimedClient(),
        account_id="synthetic-account",
        observed_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        funds_semantics={
            "available_includes_unsettled_credits": False,
            "available_includes_blocked": False,
            "available_includes_reservations": False,
            "available_includes_borrowings": False,
            "available_includes_collateral": False,
        },
    )
    snapshot = replace(
        snapshot,
        funds=replace(
            snapshot.funds,
            withdrawable_paise=TOTAL_CASH,
            statement_reference="statement-timed",
        ),
    )
    assert snapshot.orders.rows[0]["reported_at"] == "2026-12-18T15:20:00+05:30"
    assert snapshot.orders.rows[0]["order_id"] == "ord-uuid-1"
    assert snapshot.orders.rows[0]["trade_order_id"] == "raw-1"
    assert snapshot.orders.rows[0]["exchange_order_id"] == "ex-1"
    assert snapshot.orders.rows[0]["parent_order_id"] == "parent-syn-1"
    assert snapshot.orders.rows[0]["average_fill_price_paise"] == Decimal("10012.5")
    assert snapshot.orders.rows[0]["status_message"] == "Order modified"
    assert snapshot.trades.rows[0]["reported_at"] == "2026-12-18T15:20:01+05:30"
    assert snapshot.trades.rows[0]["trade_value_paise"] == 20_000
    assert snapshot.trades.rows[0]["symbol_token"] == "12345"  # noqa: S105
    assert snapshot.trades.rows[0]["product_type"] == "DELIVERY"
    assert snapshot.gtts.rows[0]["updated_at"] == "2026-12-18T15:00:00+05:30"
    assert snapshot.gtts.rows[0]["expires_at"] == "2027-12-18T15:00:00+05:30"
    trade = {
        "trade_id": "tr-1",
        "order_id": "raw-1",
        "symbol": "TCS",
        "side": "BUY",
        "quantity": 2,
        "price_paise": 10_000,
        "exchange": "NSE",
        "reported_at": "2026-12-18T15:20:01+05:30",
    }
    applied = readiness.reconcile_manual_strategy_trade(
        ledger,
        trade=trade,
        allocation="0",
        isin=SECURITIES["TCS"].isin,
        net_cash_paise=20_040,
        source_receipt="contract-note-timed",
        snapshot=snapshot,
        request_time=datetime(2026, 12, 18, 16, 5, tzinfo=IST),
        session=OPENING,
    )
    assert applied["status"] == "RECONCILED_FILL_APPLIED"
    fill = ledger["processed_fills"]["tr-1"]["fill"]
    assert fill["reported_at"] == "2026-12-18T15:20:01+05:30"
    assert fill["order_id"] == "raw-1"
    assert fill["order_reported_at"] == "2026-12-18T15:20:00+05:30"
    assert fill["exchange_order_id"] == "ex-1"
    assert fill["symbol_token"] == "12345"  # noqa: S105
    assert fill["product_type"] == "DELIVERY"
    assert fill["trade_value_paise"] == 20_000
    event = ledger["fill_events"][-1]
    for field in (
        "reported_at",
        "order_reported_at",
        "exchange_order_id",
        "symbol_token",
        "product_type",
        "trade_value_paise",
    ):
        assert event[field] == fill[field]
    path = tmp_path / "timed-ledger.json"
    readiness.save_ledger(path, ledger)
    reloaded = readiness.load_ledger(path)
    assert reloaded["processed_fills"]["tr-1"]["fill"]["reported_at"] == (
        "2026-12-18T15:20:01+05:30"
    )
    assert readiness.replay_ledger(reloaded)["status"] == "REPLAY_MATCH"
    tampered = json.loads(json.dumps(reloaded))
    tampered["fill_events"][-1]["reported_at"] = "2026-12-18T15:20:02+05:30"
    replay = readiness.replay_ledger(tampered)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert any("reported_at" in difference for difference in replay["differences"])
    with pytest.raises(
        readiness.ReadinessError, match="MANUAL_TRADE_SNAPSHOT_MISMATCH"
    ):
        readiness.reconcile_manual_strategy_trade(
            ledger,
            trade=dict(trade, reported_at="2026-12-18T15:20:02+05:30"),
            allocation="0",
            isin=SECURITIES["TCS"].isin,
            net_cash_paise=20_040,
            source_receipt="contract-note-timed",
            snapshot=snapshot,
            request_time=datetime(2026, 12, 18, 16, 5, tzinfo=IST),
            session=OPENING,
        )
    missing_timestamp_snapshot = replace(
        snapshot,
        trades=readiness.SectionRead(
            status="OK",
            rows=(
                {
                    **snapshot.trades.rows[0],
                    "trade_id": "tr-missing-time",
                    "reported_at": None,
                },
            ),
        ),
    )
    with pytest.raises(
        readiness.ReadinessError, match="MANUAL_TRADE_TIMESTAMP_MISSING"
    ):
        readiness.reconcile_manual_strategy_trade(
            ledger,
            trade=dict(trade, trade_id="tr-missing-time", order_id="raw-1"),
            allocation="0",
            isin=SECURITIES["TCS"].isin,
            net_cash_paise=20_040,
            source_receipt="contract-note-timed",
            snapshot=missing_timestamp_snapshot,
            request_time=datetime(2026, 12, 18, 16, 5, tzinfo=IST),
            session=OPENING,
        )
    future_snapshot = readiness.snapshot_from_angel_one_client(
        TimedClient(),
        account_id="synthetic-account",
        observed_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        funds_semantics={
            "available_includes_unsettled_credits": False,
            "available_includes_blocked": False,
            "available_includes_reservations": False,
            "available_includes_borrowings": False,
            "available_includes_collateral": False,
        },
    )
    future_snapshot = replace(
        future_snapshot,
        funds=replace(
            future_snapshot.funds,
            withdrawable_paise=TOTAL_CASH,
            statement_reference="statement-timed",
        ),
    )
    future_trade_row = {
        **future_snapshot.trades.rows[0],
        "trade_id": "tr-future",
        "reported_at": "2026-12-18T16:30:00+05:30",
    }
    future_trade = {
        **trade,
        "trade_id": "tr-future",
        "reported_at": "2026-12-18T16:30:00+05:30",
    }
    with pytest.raises(
        readiness.ReadinessError, match="MANUAL_TRADE_SNAPSHOT_MISMATCH"
    ):
        readiness.reconcile_manual_strategy_trade(
            ledger,
            trade=future_trade,
            allocation="0",
            isin=SECURITIES["TCS"].isin,
            net_cash_paise=20_040,
            source_receipt="contract-note-timed",
            snapshot=replace(
                future_snapshot,
                trades=readiness.SectionRead(status="OK", rows=(future_trade_row,)),
            ),
            request_time=datetime(2026, 12, 18, 16, 5, tzinfo=IST),
            session=OPENING,
        )


def test_real_action_checks_preserve_positive_only_missing_coverage(tmp_path):
    now = datetime(2026, 12, 21, 10, 0, tzinfo=IST)
    securities = {symbol: SECURITIES[symbol] for symbol in (HOLDING, "TCS")}
    checks = readiness._build_real_action_checks(
        tmp_path, securities, set(securities), now, "2026-12-20"
    )
    assert set(checks) == set(securities)
    assert all(
        check.coverage in {"MISSING", "WARNINGS_ONLY"} for check in checks.values()
    )
    assert all(
        any("POSITIVE_ONLY" in warning for warning in check.warnings)
        for check in checks.values()
    )
    day = date(2026, 12, 21)
    body = json.dumps(
        [
            {
                "symbol": HOLDING,
                "isin": SECURITIES[HOLDING].isin,
                "exDate": "21-Dec-2026",
            }
        ],
        separators=(",", ":"),
    ).encode()
    manifest = {
        "schema": "nse-prospective-veto-only@v1",
        "from": "2026-12-21",
        "through": "2026-12-21",
        "retrieved_at": "2026-12-21T03:01:03+00:00",
        "row_count": 1,
        "response_sha256": hashlib.sha256(body).hexdigest(),
        "response_bytes": len(body),
        "request_url": request_url(day, day),
    }
    record = {
        "manifest": manifest,
        "response_base64": base64.b64encode(body).decode(),
    }
    raw = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
    directory = tmp_path / "strategy-action-veto-only"
    directory.mkdir(mode=0o700)
    path = directory / f"{hashlib.sha256(raw).hexdigest()}.json"
    path.write_bytes(raw)
    path.chmod(0o600)
    checks = readiness._build_real_action_checks(
        tmp_path, securities, {HOLDING}, now, "2026-12-20"
    )
    held = checks[HOLDING]
    assert held.coverage == "WARNINGS_ONLY"
    assert held.checked_through == "2026-12-21"
    assert any(event.startswith("NSE_NOTICE:") for event in held.events)
    assert any("COVERAGE" in warning for warning in held.warnings)
    histories, warnings = readiness._retained_reference_histories(
        tmp_path, "2026-12-18", ("2026-12-17", "2026-12-18"), now
    )
    assert histories == {}
    assert any("EXCHANGE_SESSIONS" in warning for warning in warnings)


def test_private_review_without_ledger_reports_real_blockers_and_no_quantities(
    tmp_path,
):
    root = tmp_path
    root.chmod(0o700)
    observed = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
    fixed_now = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    result = readiness.run_private_review(
        root,
        ledger_path=root / "missing-ledger.json",
        now=fixed_now,
        snapshot_reader=lambda _root, _obs, _expected: _snapshot(observed_at=observed),
        market_builder=lambda **_kwargs: _evidence(request_time=fixed_now),
    )
    report = result["report"]
    assert result["ledger_loaded"] is False
    assert result["record_status"] is None
    assert report["assessment_status"] == "BLOCKED"
    assert report["status"] == "BLOCKED"
    assert "OPENING_LEDGER_MISSING" in report["blockers"]
    assert report["recheck_performed"] is True
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" not in report["blockers"]
    assert report["opening_inventory_status"] == "UNCONFIRMED"
    assert report["manual_entry_table"] == []
    assert report["holdings"] == []
    assert all(
        row["action"] == "NOT_ASSESSED"
        and row["requested_change"] is None
        and row["planned_change"] is None
        for row in report["shortlist_candidates"]
    )
    assert report["report_digest"] == readiness.canonical_digest(
        {
            key: value
            for key, value in report.items()
            if key not in {"report_digest", "review_id", "status"}
        }
    )
    assert not (root / "missing-ledger.json").exists()
    assert "Manual Angel One entry table" in readiness.render_report_text(report)
    reads = []

    def changed_reader(_root, _obs, _expected):
        reads.append(1)
        if len(reads) == 1:
            return _snapshot(observed_at=observed)
        return _snapshot(
            observed_at=observed,
            funds=_funds(
                observed_at=observed.isoformat(), available_paise=TOTAL_CASH - 1
            ),
        )

    changed = readiness.run_private_review(
        root,
        ledger_path=root / "missing-ledger.json",
        now=fixed_now,
        snapshot_reader=changed_reader,
        market_builder=lambda **_kwargs: _evidence(request_time=fixed_now),
    )
    assert changed["report"]["assessment_status"] == "BLOCKED"
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" in changed["report"]["blockers"]
    assert "OPENING_LEDGER_MISSING" in changed["report"]["blockers"]


def test_opening_proposal_ledger_initialization_and_full_private_review(
    tmp_path, monkeypatch
):
    root = tmp_path
    root.chmod(0o700)
    cache = root / "cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    output = cache / "swing-trading-ai-assistant" / "tmp" / "opening-proposal.json"
    observed = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
    fixed_now = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    proposal = readiness.run_opening_proposal(
        root,
        opening_session=OPENING,
        all_holdings_external=True,
        output_path=output,
        now=fixed_now,
        snapshot_reader=lambda _root, _obs, _expected: _snapshot(observed_at=observed),
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    assert proposal["blockers"] == []
    assert proposal["strategy_assignments"] == []
    assert len(proposal["external_holdings"]) == 3
    assert output.is_file() and output.stat().st_mode & 0o077 == 0
    ledger_path = root / "rotation4-readiness" / "ledger.json"
    initialized = readiness.initialize_private_ledger(
        proposal_path=output,
        proposal_digest=proposal["proposal_digest"],
        confirmed_by="synthetic-owner",
        reference="owner-confirmation-1",
        ledger_path=ledger_path,
        confirmed_at=datetime(2026, 12, 18, 15, 50, tzinfo=IST),
    )
    assert initialized["status"] == "LEDGER_INITIALIZED"
    assert initialized["proposal_digest"] == proposal["proposal_digest"]
    assert ledger_path.is_file() and ledger_path.stat().st_mode & 0o777 == 0o600
    ledger = readiness.load_ledger(ledger_path)
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    assert ledger["strategy_lots"] == []
    assert len(ledger["external_holdings"]) == 3
    assert ledger["allocations"]["0"]["cash_paise"] == ALLOCATION_CASH
    result = readiness.run_private_review(
        root,
        ledger_path=ledger_path,
        now=fixed_now,
        snapshot_reader=lambda _root, _obs, _expected: _snapshot(observed_at=observed),
        market_builder=lambda **_kwargs: _evidence(request_time=fixed_now),
        record=True,
    )
    report = result["report"]
    assert result["ledger_loaded"] is True
    assert result["record_status"] == "REVIEW_RECORDED"
    assert report["assessment_status"] == "VERIFIED_REVIEW"
    assert report["recheck_performed"] is True
    assert report["blockers"] == []
    assert any(row["action"] in {"BUY", "ADD"} for row in report["manual_entry_table"])
    assert {row["symbol"] for row in report["external_holdings"]} == {
        HOLDING,
        OFF_LIST,
        EXTERNAL,
    }
    recorded_ledger = readiness.load_ledger(ledger_path)
    assert len(recorded_ledger["reviews"]) == 1
    duplicate = readiness.run_private_review(
        root,
        ledger_path=ledger_path,
        now=fixed_now,
        snapshot_reader=lambda _root, _obs, _expected: _snapshot(observed_at=observed),
        market_builder=lambda **_kwargs: _evidence(request_time=fixed_now),
        record=True,
    )
    assert duplicate["record_status"] == "DUPLICATE_REVIEW_REFRESH"
    assert len(readiness.load_ledger(ledger_path)["reviews"]) == 1
    with pytest.raises(readiness.ReadinessError, match="PROPOSAL_DIGEST_MISMATCH"):
        readiness.initialize_private_ledger(
            proposal_path=output,
            proposal_digest="0" * 64,
            confirmed_by="synthetic-owner",
            reference="owner-confirmation-2",
            ledger_path=root / "rotation4-readiness" / "second-ledger.json",
        )


def test_private_review_cli_writes_private_files_and_summary(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ledger, _snapshot_obj, evidence = readiness.synthetic_demo_fixture()
    snapshot = _snapshot_obj
    report = readiness.run_review(
        ledger,
        snapshot,
        evidence,
        request_time=evidence.request_time,
        recheck=lambda: (snapshot, evidence),
    )
    monkeypatch.setattr(
        readiness,
        "run_private_review",
        lambda *args, **kwargs: {
            "report": report,
            "ledger_loaded": True,
            "record_status": "REVIEW_RECORDED",
            "warnings": [],
        },
    )
    output = (
        tmp_path / "cache" / "swing-trading-ai-assistant" / "tmp" / "private-review"
    )
    code = readiness.main(
        [
            "review",
            "--data-root",
            str(tmp_path),
            "--cost-bps",
            "25",
            "--output",
            str(output),
        ]
    )
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["status"] == "VERIFIED_REVIEW"
    assert summary["ledger_loaded"] is True
    assert summary["record_status"] == "REVIEW_RECORDED"
    assert "account_id" not in summary and "holdings" not in summary
    assert "holding_count" not in summary
    assert "external_holding_count" not in summary
    assert "manual_entry_count" not in summary
    assert "warning_count" not in summary
    assert "quote_observation_count" not in summary
    assert "verified_quote_count" not in summary
    assert "shortlist_candidate_count" not in summary
    json_path = output / "rotation4_review.json"
    text_path = output / "rotation4_review.txt"
    assert json_path.is_file() and text_path.is_file()
    assert json_path.stat().st_mode & 0o077 == 0
    assert json.loads(json_path.read_text())["assessment_status"] == "VERIFIED_REVIEW"
    assert "Manual Angel One entry table" in text_path.read_text()
    outside = readiness.main(
        [
            "review",
            "--data-root",
            str(tmp_path),
            "--output",
            str(tmp_path / "outside"),
        ]
    )
    assert outside == 2


def test_real_market_evidence_builder_reads_ranking_and_withholds_private_quotes(
    tmp_path, monkeypatch
):
    now = datetime(2026, 12, 21, 10, 0, tzinfo=IST)
    open_time = datetime(2026, 12, 18, 9, 15, tzinfo=IST)
    close_time = datetime(2026, 12, 18, 15, 30, tzinfo=IST)
    today_open = datetime(2026, 12, 21, 9, 15, tzinfo=IST)
    today_close = datetime(2026, 12, 21, 15, 30, tzinfo=IST)
    schedules = (
        (
            datetime(2026, 12, 21, 2, 45, tzinfo=UTC),
            "schedule-digest",
            date(2026, 12, 18),
            date(2026, 12, 21),
            frozenset({date(2026, 12, 18), date(2026, 12, 21)}),
        ),
    )

    def fake_calendar(_root, _schedules, day, _cutoff):
        if day == date(2026, 12, 18):
            return {"state": "TRADING", "open": open_time, "close": close_time}
        if day in {date(2026, 12, 19), date(2026, 12, 20)}:
            return {"state": "CLOSED"}
        if day == date(2026, 12, 21):
            return {"state": "TRADING", "open": today_open, "close": today_close}
        return {"state": "CALENDAR_UNKNOWN"}

    members = {
        security.isin: (symbol, security.industry)
        for symbol, security in SECURITIES.items()
    }
    scores = {symbol: 1_000 - index for index, symbol in enumerate(SYMBOLS)}
    pool = [
        {
            "rank": index,
            "symbol": symbol,
            "isin": SECURITIES[symbol].isin,
            "industry": SECURITIES[symbol].industry,
            "score": scores[symbol],
        }
        for index, symbol in enumerate(SYMBOLS, 1)
    ]
    sources = {"breadth_pct": 60.0, "bhavcopy_sha256": "b" * 64}
    watch = {
        "session": OPENING,
        "status": "WATCHLIST_ONLY",
        "ranked_pool": pool,
        "shortlist": list(SHORTLIST),
        "sources": sources,
    }
    header = {"receipt_digest": "r" * 32}
    archive = SimpleNamespace(sha256="b" * 64)

    @contextlib.contextmanager
    def fake_inputs(_root, _day):
        yield (members, {}, {}, {}, archive)

    quote_symbols = []

    def fake_quotes(securities, symbols, **_kwargs):
        quote_symbols.extend(sorted(symbols))
        quotes = {
            symbol: _open_quote(
                symbol,
                quoted=datetime(2026, 12, 21, 9, 59, 30, tzinfo=IST),
                retrieved=datetime(2026, 12, 21, 9, 59, 45, tzinfo=IST),
            )
            for symbol in sorted(symbols)
            if symbol in securities
        }
        return quotes, None, set()

    monkeypatch.setattr(
        readiness.research, "verified_paper_schedules", lambda _root: schedules
    )
    monkeypatch.setattr(readiness.research, "paper_followup_calendar", fake_calendar)
    monkeypatch.setattr(
        readiness.research,
        "paper_daily_source",
        lambda *_args, **_kwargs: (
            tmp_path,
            watch,
            header,
            datetime(2026, 12, 18, 17, 45, tzinfo=IST),
            {"state": "TRADING", "close": close_time},
        ),
    )
    monkeypatch.setattr(
        readiness.research,
        "paper_member_evidence",
        lambda _root, _day: (members, "roster-receipt", "identity-receipt"),
    )
    monkeypatch.setattr(readiness.research, "replay_closing_inputs", fake_inputs)
    monkeypatch.setattr(
        readiness.shadow,
        "_rebuild",
        lambda _root, _day, _saved: (
            {"regime": ("sideways", 1, 1, 0.0), "pool_sealed": True},
            members,
            {},
        ),
    )
    monkeypatch.setattr(
        readiness.research,
        "paper_followup_quote",
        lambda _evidence, _symbol, _isin: (
            "PRICE_VERIFIED",
            SimpleNamespace(close=Decimal("100.00")),
        ),
    )
    monkeypatch.setattr(
        readiness.session_plan,
        "closing_values",
        lambda _inputs, _day, ids: dict.fromkeys(ids, 2_000_000.0),
    )
    monkeypatch.setattr(readiness, "_read_public_open_quotes", fake_quotes)
    evidence = readiness.build_real_market_evidence(
        tmp_path, ledger_symbols=(OFF_LIST,), now=now
    )
    assert evidence.request_time == now
    assert evidence.market_state == "OPEN"
    assert evidence.calendar_verified is True
    assert evidence.latest_completed_session == OPENING
    assert tuple(evidence.exchange_sessions or ()) == (
        "2026-12-18",
        "2026-12-21",
    )
    scan = evidence.scans[OPENING]
    assert scan.receipt == "r" * 32
    assert scan.shortlist == SHORTLIST
    assert len(scan.ranking) == len(SYMBOLS)
    assert scan.closes_paise[HOLDING] == 10_000
    assert scan.liquidity_reference_paise[HOLDING] == 200_000_000
    assert scan.reference_history == {}
    assert any(
        "REFERENCE_HISTORY_EXCHANGE_SESSIONS" in warning
        for warning in evidence.evidence_warnings
    )
    assert quote_symbols == sorted(SHORTLIST)
    assert set(evidence.quotes) == set(SHORTLIST)
    assert OFF_LIST not in evidence.quotes
    assert "OFF_SHORTLIST_HOLDING_QUOTES_WITHHELD" in evidence.evidence_warnings


def test_public_quote_reader_without_token_reports_unavailable(monkeypatch):
    monkeypatch.delenv("UPSTOX_ACCESS_TOKEN", raising=False)
    quotes, error, warnings = readiness._read_public_open_quotes(
        {HOLDING: SECURITIES[HOLDING]}, {HOLDING}
    )
    assert quotes == {}
    assert error == "QUOTE_PROVIDER_UNAVAILABLE"
    assert warnings == {"QUOTE_PROVIDER_UNAVAILABLE"}


def test_private_cache_intermediate_symlinks_rejected_without_outside_changes(
    tmp_path, capsys, monkeypatch
):
    base = tmp_path / "cache"
    base.mkdir(mode=0o700)
    os.chmod(base, 0o700)
    outside = tmp_path / "outside"
    outside.mkdir()
    outside_mode = outside.stat().st_mode & 0o777
    app = base / "swing-trading-ai-assistant"
    app.symlink_to(outside)
    monkeypatch.setenv("XDG_CACHE_HOME", str(base))
    with pytest.raises(readiness.ReadinessError, match="UNSAFE_PRIVATE_OUTPUT_ROOT"):
        readiness._private_output_root()
    assert outside.stat().st_mode & 0o777 == outside_mode
    assert not (outside / "tmp").exists()
    code = readiness.main(
        [
            "demo",
            "--output",
            str(base / "swing-trading-ai-assistant" / "tmp" / "review"),
        ]
    )
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload == {"status": "BLOCKED", "error": "UNSAFE_PRIVATE_OUTPUT_ROOT"}
    assert outside.stat().st_mode & 0o777 == outside_mode
    app.unlink()
    app.mkdir(mode=0o700)
    os.chmod(app, 0o700)
    (app / "tmp").symlink_to(outside)
    with pytest.raises(readiness.ReadinessError, match="UNSAFE_PRIVATE_OUTPUT_ROOT"):
        readiness._private_output_root()
    assert outside.stat().st_mode & 0o777 == outside_mode
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache2"))
    root = readiness._private_output_root()
    outside2 = tmp_path / "outside2"
    outside2.mkdir()
    outside2_mode = outside2.stat().st_mode & 0o777
    (root / "linked").symlink_to(outside2)
    with pytest.raises(readiness.ReadinessError, match="UNSAFE_OUTPUT_PATH"):
        readiness._validate_private_output_path(root / "linked" / "report.json")
    assert not (outside2 / "report.json").exists()
    assert outside2.stat().st_mode & 0o777 == outside2_mode
    outside_tree = tmp_path / "outside-tree"
    outside_app = outside_tree / "sub" / "cache" / "swing-trading-ai-assistant"
    outside_app.mkdir(parents=True)
    outside_app_mode = outside_app.stat().st_mode & 0o777
    alias = tmp_path / "cache-alias"
    alias.symlink_to(outside_tree)
    monkeypatch.setenv("XDG_CACHE_HOME", str(alias / "sub" / "cache"))
    with pytest.raises(readiness.ReadinessError, match="UNSAFE_PRIVATE_OUTPUT_ROOT"):
        readiness._validate_private_output_path(
            alias
            / "sub"
            / "cache"
            / "swing-trading-ai-assistant"
            / "tmp"
            / "report.json"
        )
    assert outside_app.stat().st_mode & 0o777 == outside_app_mode
    assert not (outside_app / "tmp").exists()


def test_funds_evidence_resolution_path_and_adapter_statement_reference(tmp_path):
    semantics = {
        "available_includes_unsettled_credits": False,
        "available_includes_blocked": False,
        "available_includes_reservations": False,
        "available_includes_borrowings": False,
        "available_includes_collateral": False,
    }

    class FundsClient:
        authenticated_client_code = "CLIENT"

        def funds_evidence(self):
            return SimpleNamespace(
                available=Decimal("1000000.00"),
                net=Decimal("1000000.00"),
                payout=Decimal("10.00"),
            )

        def _snapshot(self):
            return SimpleNamespace(rows=(), limitations=())

        def holdings(self):
            return self._snapshot()

        def positions(self):
            return self._snapshot()

        def orders(self):
            return self._snapshot()

        def trades(self):
            return self._snapshot()

        def checked_gtt_rules(self):
            return self._snapshot()

    snapshot = readiness.snapshot_from_angel_one_client(
        FundsClient(),
        account_id="synthetic-account",
        observed_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        payout_status="COMPLETED",
        payout_resolved=True,
        payout_reference="payout-doc-1",
        statement_reference="statement-doc-2026-12-18",
        funds_semantics=semantics,
    )
    assert snapshot.funds.statement_reference == "statement-doc-2026-12-18"
    assert snapshot.funds.payout_status == "COMPLETED"
    assert snapshot.funds.payout_resolved is True
    check = readiness.verify_delivery_cash(snapshot.funds)
    assert "PAYOUT_AMBIGUOUS" not in check["blockers"]
    assert "FUNDS_SEMANTICS_UNVERIFIED" not in check["blockers"]
    unresolved = readiness.snapshot_from_angel_one_client(
        FundsClient(),
        account_id="synthetic-account",
        observed_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
        payout_status="COMPLETED",
        payout_resolved=True,
        payout_reference="payout-doc-1",
        funds_semantics=semantics,
    )
    assert unresolved.funds.statement_reference is None
    assert (
        "PAYOUT_AMBIGUOUS"
        in readiness.verify_delivery_cash(unresolved.funds)["blockers"]
    )

    def write_document(name, **overrides):
        document = {
            "schema": "rotation4-funds-evidence@v2",
            "account_id": "synthetic-account",
            "statement_reference": "broker-statement-2026-12-18",
            "statement_date": "2026-12-18",
            "withdrawable_paise": TOTAL_CASH,
            "components_paise": {
                "unsettled_credit_paise": 123,
                "blocked_paise": 0,
                "reservation_paise": 0,
                "borrowed_paise": 0,
            },
            "component_inclusion": {
                "unsettled_credit": "HEADLINE",
                "payout": "NEITHER",
            },
            "rms_component_amounts_paise": {"payout": 1_000},
            "payout_status": "COMPLETED",
            "payout_resolved": True,
            "payout_reference": "payout-doc-1",
        }
        document.update(overrides)
        path = tmp_path / name
        path.write_text(json.dumps(document))
        os.chmod(path, 0o600)
        return path

    funds_path = write_document("funds-evidence.json")
    observed = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
    fixed_now = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    base_snapshot = _snapshot(
        observed_at=observed,
        funds=_rms_funds(
            available=TOTAL_CASH,
            net=TOTAL_CASH,
            withdrawable=TOTAL_CASH,
            fields={"utilisedpayout": ("PRESENT", 1_000)},
            utilised_payout_paise=1_000,
            payout_status="UNKNOWN",
            observed_at=observed.isoformat(),
            statement_reference=None,
        ),
    )
    result = readiness.run_private_review(
        tmp_path,
        ledger_path=tmp_path / "missing-ledger.json",
        now=fixed_now,
        funds_evidence_path=funds_path,
        snapshot_reader=lambda _root, _obs, _expected: base_snapshot,
        market_builder=lambda **_kwargs: _evidence(request_time=fixed_now),
    )
    report = result["report"]
    assert "FUNDS_SEMANTICS_UNVERIFIED" not in report["blockers"]
    assert "PAYOUT_AMBIGUOUS" not in report["blockers"]
    cash = report["cash"]["verified_cash"]
    assert cash["deductions_paise"] == {"unsettled_credit": 123}
    assert cash["usable_paise"] == TOTAL_CASH - 123
    assert cash["headline_buying_power_paise"] == TOTAL_CASH
    assert cash["withdrawable_paise"] == TOTAL_CASH
    wrong_account = write_document(
        "funds-wrong-account.json", account_id="other-account"
    )
    wrong = readiness.run_private_review(
        tmp_path,
        ledger_path=tmp_path / "missing-ledger.json",
        now=fixed_now,
        funds_evidence_path=wrong_account,
        snapshot_reader=lambda _root, _obs, _expected: base_snapshot,
        market_builder=lambda **_kwargs: _evidence(request_time=fixed_now),
    )
    assert "FUNDS_EVIDENCE_ACCOUNT_MISMATCH" in wrong["report"]["blockers"]
    wrong_binding = next(
        item
        for item in wrong["report"]["evidence_checklist"]
        if item["check"] == "evidence_binding"
    )
    assert wrong_binding["status"] == "BLOCKED"
    assert "FUNDS_EVIDENCE_ACCOUNT_MISMATCH" in wrong_binding["cause"]
    assert wrong_binding["minimum_evidence"]
    stale_statement = write_document("funds-stale.json", statement_date="2026-12-01")
    stale = readiness.run_private_review(
        tmp_path,
        ledger_path=tmp_path / "missing-ledger.json",
        now=fixed_now,
        funds_evidence_path=stale_statement,
        snapshot_reader=lambda _root, _obs, _expected: base_snapshot,
        market_builder=lambda **_kwargs: _evidence(request_time=fixed_now),
    )
    assert "FUNDS_EVIDENCE_STALE" in stale["report"]["blockers"]
    stale_binding = next(
        item
        for item in stale["report"]["evidence_checklist"]
        if item["check"] == "evidence_binding"
    )
    assert stale_binding["status"] == "BLOCKED"
    assert "FUNDS_EVIDENCE_STALE" in stale_binding["cause"]
    assert "within 7 days" in stale_binding["minimum_evidence"]


def test_manual_trade_timestamp_identity_order_binding_and_limit_strictness(
    tmp_path,
):
    ledger, _ = _ledger(tmp_path)
    observed = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
    request = datetime(2026, 12, 18, 16, 5, tzinfo=IST)

    def trade_case(
        trade_id="strict-1",
        order_id="raw-strict",
        reported_at="15:30:00",
        price=10_000,
        symbol_code="token-tcs",
        product="DELIVERY",
    ):
        return {
            "trade_id": trade_id,
            "order_id": order_id,
            "symbol": "TCS",
            "side": "BUY",
            "quantity": 2,
            "price_paise": price,
            "exchange": "NSE",
            "reported_at": reported_at,
            "symbol_token": symbol_code,
            "product_type": product,
        }

    def order_case(
        order_id="raw-strict",
        reported_at="18-Dec-2026 15:29:00",
        price=10_000,
        symbol_code="token-tcs",
        product="DELIVERY",
    ):
        return {
            "order_id": "uuid-strict",
            "trade_order_id": order_id,
            "symbol": "TCS",
            "side": "BUY",
            "status": "COMPLETE",
            "quantity": 2,
            "filled_quantity": 2,
            "pending_quantity": 0,
            "exchange": "NSE",
            "price_paise": price,
            "reported_at": reported_at,
            "symbol_token": symbol_code,
            "product_type": product,
            "exchange_order_id": "ex-strict",
        }

    def snapshot_for(trade, order, holdings_rows=()):
        sections = {
            "trades": readiness.SectionRead(status="OK", rows=(trade,)),
            "orders": readiness.SectionRead(status="OK", rows=(order,)),
        }
        if holdings_rows:
            sections["holdings"] = readiness.SectionRead(
                status="OK", rows=tuple(holdings_rows)
            )
        return _snapshot(observed_at=observed, **sections)

    applied = readiness.reconcile_manual_strategy_trade(
        ledger,
        trade=trade_case(),
        allocation="0",
        isin=SECURITIES["TCS"].isin,
        net_cash_paise=20_040,
        source_receipt="note-strict",
        snapshot=snapshot_for(trade_case(), order_case()),
        request_time=request,
        session=OPENING,
    )
    assert applied["status"] == "RECONCILED_FILL_APPLIED"
    fill = ledger["processed_fills"]["strict-1"]["fill"]
    assert fill["reported_at"] == "15:30:00"
    assert fill["order_reported_at"] == "18-Dec-2026 15:29:00"
    assert fill["exchange_order_id"] == "ex-strict"

    def rejects(match, trade, order, *, holdings_rows=(), isin=None, net_cash=20_040):
        with pytest.raises(readiness.ReadinessError, match=match):
            readiness.reconcile_manual_strategy_trade(
                ledger,
                trade=trade,
                allocation="0",
                isin=isin or SECURITIES["TCS"].isin,
                net_cash_paise=net_cash,
                source_receipt="note-strict",
                snapshot=snapshot_for(trade, order, holdings_rows),
                request_time=request,
                session=OPENING,
            )

    bad_text = "not-a-timestamp"
    rejects(
        "MANUAL_TRADE_TIMESTAMP_INVALID",
        trade_case("strict-2", "raw-2", bad_text),
        order_case("raw-2"),
    )
    future_time = "16:30:00"
    rejects(
        "MANUAL_TRADE_SNAPSHOT_MISMATCH",
        trade_case("strict-3", "raw-3", future_time),
        order_case("raw-3"),
    )
    missing_order_time = order_case("raw-4")
    missing_order_time.pop("reported_at")
    rejects(
        "MANUAL_TRADE_ORDER_TIMESTAMP_MISSING",
        trade_case("strict-4", "raw-4"),
        missing_order_time,
    )
    rejects(
        "MANUAL_TRADE_TIMESTAMP_INVALID",
        trade_case("strict-5", "raw-5"),
        order_case("raw-5", "tomorrow"),
    )
    rejects(
        "MANUAL_TRADE_SNAPSHOT_MISMATCH",
        trade_case("strict-6", "raw-6"),
        order_case("raw-6", "2026-12-18T16:30:00+05:30"),
    )
    rejects(
        "MANUAL_TRADE_SNAPSHOT_MISMATCH",
        trade_case("strict-7", "raw-7", symbol_code=""),
        order_case("raw-7"),
    )
    rejects(
        "MANUAL_TRADE_SNAPSHOT_MISMATCH",
        trade_case("strict-8", "raw-8"),
        order_case("raw-8", symbol_code="other-token"),
    )
    tcs_holding = {
        "symbol": "TCS",
        "isin": SECURITIES["TCS"].isin,
        "settled_shares": 5,
        "unsettled_shares": 0,
    }
    rejects(
        "MANUAL_TRADE_SNAPSHOT_MISMATCH",
        trade_case("strict-9", "raw-9"),
        order_case("raw-9"),
        holdings_rows=(tcs_holding,),
        isin=SECURITIES[HOLDING].isin,
    )
    rejects(
        "FILL_ABOVE_LIMIT",
        trade_case("strict-10", "raw-10", price=10_100),
        order_case("raw-10", price=10_000),
        net_cash=20_240,
    )
    tampered = json.loads(json.dumps(ledger))
    for row in tampered["orders"]:
        if row["order_id"] == "raw-strict":
            row["limit_price_paise"] = 9_999
    replay = readiness.replay_ledger(tampered)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert any(
        item.startswith("fill_above_limit:strict-1") for item in replay["differences"]
    )


def test_replay_orders_sale_settlement_before_later_sale_funded_buy(tmp_path):
    ledger, _ = _ledger(tmp_path)
    readiness.submit_simulated_order(
        ledger,
        order_id="big-buy",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=2_490,
        limit_price_paise=10_000,
        session=OPENING,
    )
    readiness.reconcile_fill(
        ledger,
        {
            "fill_id": "big-buy-fill",
            "order_id": "big-buy",
            "allocation": "0",
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "side": "BUY",
            "shares": 2_490,
            "price_paise": 10_000,
            "net_cash_paise": 24_900_000,
            "session": OPENING,
            "reconciled": True,
        },
    )
    assert ledger["allocations"]["0"]["cash_paise"] == 100_000
    readiness.submit_simulated_order(
        ledger,
        order_id="sell-holding",
        allocation="0",
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        side="SELL",
        quantity=20,
        limit_price_paise=None,
        session="2026-12-21",
    )
    readiness.reconcile_fill(
        ledger,
        {
            "fill_id": "sell-holding-fill",
            "order_id": "sell-holding",
            "allocation": "0",
            "symbol": HOLDING,
            "isin": SECURITIES[HOLDING].isin,
            "side": "SELL",
            "shares": 20,
            "price_paise": 10_000,
            "net_cash_paise": 199_600,
            "session": "2026-12-21",
            "reconciled": True,
        },
    )
    settled = readiness.settle_pending_sale(
        ledger,
        fill_id="sell-holding-fill",
        settlement_reference="settle-sale-1",
        settled_at=datetime(2026, 12, 22, 9, 0, tzinfo=IST),
    )
    assert settled["status"] == "SETTLEMENT_APPLIED"
    readiness.submit_simulated_order(
        ledger,
        order_id="funded-buy",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=20,
        limit_price_paise=10_000,
        session="2026-12-22",
    )
    readiness.reconcile_fill(
        ledger,
        {
            "fill_id": "funded-buy-fill",
            "order_id": "funded-buy",
            "allocation": "0",
            "symbol": "TCS",
            "isin": SECURITIES["TCS"].isin,
            "side": "BUY",
            "shares": 20,
            "price_paise": 10_000,
            "net_cash_paise": 199_600,
            "session": "2026-12-22",
            "reconciled": True,
        },
    )
    replay = readiness.replay_ledger(ledger)
    assert replay["status"] == "REPLAY_MATCH"
    assert replay["differences"] == []
    path = tmp_path / "sale-funded-ledger.json"
    readiness.save_ledger(path, ledger)
    reloaded = readiness.load_ledger(path)
    assert readiness.replay_ledger(reloaded)["status"] == "REPLAY_MATCH"
    assert reloaded["allocations"]["0"]["cash_paise"] == 100_000


def test_sell_manual_entry_uses_execution_price_not_buy_ceiling(tmp_path):
    ledger, _ = _ledger(tmp_path)
    base_scan = _scan()
    empty_scan = replace(
        base_scan,
        ranking=(),
        shortlist=(),
        action_checks={
            symbol: readiness.ActionCheck(
                symbol=symbol,
                isin=SECURITIES[symbol].isin,
                coverage="VERIFIED",
                checked_through=OPENING,
            )
            for symbol in (HOLDING, OFF_LIST, EXTERNAL)
        },
    )
    review = _run_review(
        ledger,
        _snapshot(),
        _evidence(scan=empty_scan),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW"
    close_paise = (SYMBOLS.index(OFF_LIST) + 1) * 10_000
    sell_row = next(
        row for row in review["manual_entry_table"] if row["symbol"] == OFF_LIST
    )
    assert sell_row["action"] in {"EXIT", "TRIM"}
    assert sell_row["limit_price_paise"] == close_paise
    assert sell_row["limit_price_paise"] == sell_row["reference_price_paise"]
    assert sell_row["limit_price_paise"] != readiness._tick_limit(close_paise)


def test_cli_redacts_private_error_details_and_omits_private_counts(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))

    def fail_review(*_args, **_kwargs):
        raise readiness.ReadinessError(
            "LEDGER_REPLAY_MISMATCH", "external_event_id:PRIVATE-SECRET-ID"
        )

    monkeypatch.setattr(readiness, "run_private_review", fail_review)
    assert readiness.main(["review", "--data-root", str(tmp_path)]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload == {"status": "BLOCKED", "error": "LEDGER_REPLAY_MISMATCH"}

    def fail_proposal(*_args, **_kwargs):
        raise readiness.ReadinessError("INVALID_OPENING_ASSIGNMENT", "PRIVATE-LOT-ID")

    monkeypatch.setattr(readiness, "run_opening_proposal", fail_proposal)
    assert readiness.main(["opening-proposal", "--data-root", str(tmp_path)]) == 2
    out = capsys.readouterr().out
    assert "PRIVATE-LOT-ID" not in out
    assert "detail" not in json.loads(out)

    def crash_review(*_args, **_kwargs):
        raise RuntimeError("secret-account-identifier")

    monkeypatch.setattr(readiness, "run_private_review", crash_review)
    assert readiness.main(["review", "--data-root", str(tmp_path)]) == 2
    out = capsys.readouterr().out
    assert "secret-account-identifier" not in out
    assert json.loads(out) == {"status": "BLOCKED", "error": "INTERNAL_ERROR"}

    proposal = {
        "status": "BLOCKED",
        "proposal_digest": "a" * 64,
        "opening_session": "2026-12-18",
        "blockers": ["FUNDS_SEMANTICS_UNVERIFIED"],
        "broker_holdings": [{}, {}],
        "strategy_assignments": [{}],
        "external_holdings": [{}],
        "external_gtts": [{}],
        "ambiguous_holdings": [],
    }
    monkeypatch.setattr(
        readiness, "run_opening_proposal", lambda *_args, **_kwargs: proposal
    )
    assert readiness.main(["opening-proposal", "--data-root", str(tmp_path)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert set(summary) == {
        "status",
        "proposal_digest",
        "opening_session",
        "blockers",
        "output",
    }


def test_resolve_market_session_states_boundaries_and_calendar_gap(
    tmp_path, monkeypatch
):
    schedule = (
        (
            datetime(2026, 12, 18, 12, 0, tzinfo=UTC),
            "calendar-digest",
            date(2026, 12, 18),
            date(2026, 12, 21),
            frozenset({date(2026, 12, 18), date(2026, 12, 21)}),
        ),
    )
    open_at = datetime(2026, 12, 21, 9, 15, tzinfo=IST)
    close_at = datetime(2026, 12, 21, 15, 30, tzinfo=IST)

    def fake_calendar(_root, _schedules, day, _now):
        if day == date(2026, 12, 18):
            return {
                "state": "TRADING",
                "open": datetime(2026, 12, 18, 9, 15, tzinfo=IST),
                "close": datetime(2026, 12, 18, 15, 30, tzinfo=IST),
            }
        if day in {date(2026, 12, 19), date(2026, 12, 20)}:
            return {"state": "CLOSED"}
        if day == date(2026, 12, 21):
            return {"state": "TRADING", "open": open_at, "close": close_at}
        return {"state": "CALENDAR_UNKNOWN"}

    monkeypatch.setattr(
        readiness.research, "verified_paper_schedules", lambda _root: schedule
    )
    monkeypatch.setattr(readiness.research, "paper_followup_calendar", fake_calendar)
    opened = readiness._resolve_market_session(
        tmp_path, datetime(2026, 12, 21, 10, 0, tzinfo=IST)
    )
    assert opened["market_state"] == "OPEN"
    assert opened["latest_completed_session"] == "2026-12-18"
    assert opened["calendar_verified"] is True
    assert opened["exchange_sessions"] == ("2026-12-18", "2026-12-21")
    assert opened["current_session_open"] == open_at
    assert opened["current_session_close"] == close_at
    preopen = readiness._resolve_market_session(
        tmp_path, datetime(2026, 12, 21, 9, 0, tzinfo=IST)
    )
    assert preopen["market_state"] == "PREOPEN"
    assert preopen["latest_completed_session"] == "2026-12-18"
    after = readiness._resolve_market_session(
        tmp_path, datetime(2026, 12, 21, 16, 0, tzinfo=IST)
    )
    assert after["market_state"] == "AFTER_CLOSE"
    assert after["latest_completed_session"] == "2026-12-21"
    closed = readiness._resolve_market_session(
        tmp_path, datetime(2026, 12, 19, 10, 0, tzinfo=IST)
    )
    assert closed["market_state"] == "CLOSED"
    assert closed["latest_completed_session"] == "2026-12-18"
    assert closed["current_session_open"] is None

    def gap_calendar(_root, _schedules, day, _now):
        if day == date(2026, 12, 20):
            return {"state": "CALENDAR_UNKNOWN"}
        return fake_calendar(_root, _schedules, day, _now)

    monkeypatch.setattr(readiness.research, "paper_followup_calendar", gap_calendar)
    gap = readiness._resolve_market_session(
        tmp_path, datetime(2026, 12, 21, 10, 0, tzinfo=IST)
    )
    assert gap["calendar_verified"] is False
    assert gap["exchange_sessions"] is None
    assert "CALENDAR_UNVERIFIED" in gap["blockers"]
    assert any("CALENDAR_DATE_UNKNOWN" in item for item in gap["warnings"])


def test_ledger_location_rejects_symlinked_git_worktree_ancestor(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    private = repo / "sub" / "private"
    private.mkdir(parents=True, mode=0o700)
    os.chmod(private, 0o700)
    alias = tmp_path / "alias"
    alias.symlink_to(repo / "sub")
    proposal = _proposal()
    with pytest.raises(readiness.ReadinessError, match="UNSAFE_LEDGER_PATH"):
        readiness.initialize_ledger(
            proposal,
            readiness.Confirmation(
                approved=True,
                proposal_digest=proposal["proposal_digest"],
                confirmed_by="synthetic-owner",
                confirmed_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
                reference="confirmation-alias",
            ),
            path=alias / "private" / "ledger.json",
        )
    assert not (private / "ledger.json").exists()
    with pytest.raises(readiness.ReadinessError, match="UNSAFE_LEDGER_PATH"):
        readiness.load_ledger(alias / "private" / "ledger.json")


@pytest.mark.parametrize(
    ("state", "field"),
    [
        ("MISSING", "collateral"),
        ("NULL", "availableintradaypayin"),
        ("BLANK", "m2munrealized"),
        ("INVALID", "utiliseddebits"),
    ],
)
def test_rms_documented_field_states_block_with_field_level_evidence(state, field):
    funds = _rms_funds(fields={field: (state, None)})
    check = readiness.verify_delivery_cash(funds)
    code = f"RMS_FIELD_{state}_{field.upper()}"
    assert check["status"] == "BLOCKED"
    assert check["usable_paise"] is None
    assert code in check["blockers"]
    entry = next(
        item for item in check["checklist"] if item["check"] == "rms_documented_fields"
    )
    assert entry["status"] == "BLOCKED"
    assert code in entry["cause"]
    assert field in entry["minimum_evidence"]


def test_rms_invalid_state_negative_values_and_present_zero_are_distinct():
    invalid_state = readiness.verify_delivery_cash(
        _rms_funds(fields={"collateral": ("BOGUS", 5)})
    )
    assert "RMS_FIELD_INVALID_STATE_COLLATERAL" in invalid_state["blockers"]
    assert invalid_state["usable_paise"] is None

    negative_headline = readiness.verify_delivery_cash(
        _rms_funds(available=-1, net=0, withdrawable=0)
    )
    assert "INVALID_FUNDS_AVAILABLE" in negative_headline["blockers"]
    assert "RMS_FIELD_NEGATIVE_AVAILABLECASH" in negative_headline["blockers"]
    assert negative_headline["usable_paise"] is None

    negative_component = readiness.verify_delivery_cash(
        _rms_funds(fields={"availableintradaypayin": ("PRESENT", -50)})
    )
    assert "RMS_FIELD_NEGATIVE_AVAILABLEINTRADAYPAYIN" in negative_component["blockers"]
    assert negative_component["usable_paise"] is None

    zero_present = readiness.verify_delivery_cash(_rms_funds())
    assert zero_present["status"] == "VERIFIED"
    assert zero_present["usable_paise"] == TOTAL_CASH
    assert all(item["status"] == "PASS" for item in zero_present["checklist"])


def test_adapter_snapshot_bridge_maps_all_rms_fields_without_zero_fill():
    class RmsClient:
        authenticated_client_code = "CLIENT"

        def funds_evidence(self):
            return FundsEvidence(
                Decimal("1000000.00"),
                Decimal("900000.00"),
                Decimal("0"),
                available_intraday_payin=Decimal("10.00"),
                available_limit_margin=Decimal("-5.00"),
                collateral=Decimal("250.00"),
                m2m_unrealized=Decimal("7.00"),
                m2m_realized=Decimal("3.00"),
                utilised_debits=Decimal("50.00"),
                utilised_span=Decimal("1.00"),
                utilised_option_premium=Decimal("2.00"),
                utilised_holdingsales=Decimal("3.00"),
                utilised_exposure=Decimal("4.00"),
                utilised_turnover=Decimal("5.00"),
                field_states=tuple(
                    (name, "PRESENT") for name in readiness._RMS_FIELD_NAMES
                ),
            )

        def _snapshot(self):
            return SimpleNamespace(rows=(), limitations=())

        def holdings(self):
            return self._snapshot()

        def positions(self):
            return self._snapshot()

        def orders(self):
            return self._snapshot()

        def trades(self):
            return self._snapshot()

        def checked_gtt_rules(self):
            return self._snapshot()

    snapshot = readiness.snapshot_from_angel_one_client(
        RmsClient(),
        account_id="synthetic-account",
        observed_at=datetime(2026, 12, 18, 15, 45, tzinfo=IST),
    )
    fields = snapshot.funds.rms_fields
    assert fields is not None
    assert set(fields) == set(readiness._RMS_FIELD_NAMES)
    assert fields["availablecash"] == ("PRESENT", 100_000_000)
    assert fields["net"] == ("PRESENT", 90_000_000)
    assert fields["availableintradaypayin"] == ("PRESENT", 1_000)
    assert fields["availablelimitmargin"] == ("PRESENT", -500)
    assert fields["collateral"] == ("PRESENT", 25_000)
    assert snapshot.funds.collateral_paise == 25_000
    check = readiness.verify_delivery_cash(snapshot.funds)
    assert "WITHDRAWABLE_EVIDENCE_MISSING" in check["blockers"]
    assert "RMS_FIELD_NEGATIVE_AVAILABLELIMITMARGIN" in check["blockers"]
    assert not any(
        code.startswith("RMS_FIELD_MISSING") or code.startswith("RMS_FIELD_INVALID")
        for code in check["blockers"]
    )


def test_three_cash_quantities_and_exact_once_component_deductions():
    fields = {
        "availableintradaypayin": ("PRESENT", 15_000),
        "availablelimitmargin": ("PRESENT", 5_000),
        "collateral": ("PRESENT", 50_000),
        "m2munrealized": ("PRESENT", 7_000),
        "m2mrealized": ("PRESENT", 3_000),
        "utiliseddebits": ("PRESENT", 2_000),
        "utilisedspan": ("PRESENT", 1_000),
        "utilisedoptionpremium": ("PRESENT", 500),
        "utilisedholdingsales": ("PRESENT", 400),
        "utilisedexposure": ("PRESENT", 300),
        "utilisedturnover": ("PRESENT", 200),
    }
    funds = _rms_funds(
        available=1_000_000,
        net=950_000,
        withdrawable=900_000,
        fields=fields,
        unsettled_credit_paise=10_000,
        blocked_paise=20_000,
        reservation_paise=30_000,
        borrowed_paise=40_000,
        collateral_paise=50_000,
        component_inclusion={
            "unsettled_credit": "HEADLINE",
            "blocked": "BOTH",
            "reservation": "WITHDRAWABLE",
            "borrowed": "NEITHER",
            "collateral": "HEADLINE",
            "intraday_payin": "HEADLINE",
            "limit_margin": "NEITHER",
            "m2m_unrealized": "WITHDRAWABLE",
            "m2m_realized": "NEITHER",
            "utilised_debits": "HEADLINE",
            "utilised_span": "BOTH",
            "utilised_option_premium": "NEITHER",
            "utilised_holdingsales": "HEADLINE",
            "utilised_exposure": "WITHDRAWABLE",
            "utilised_turnover": "NEITHER",
        },
    )
    check = readiness.verify_delivery_cash(funds)
    assert check["status"] == "VERIFIED"
    assert check["blockers"] == []
    assert check["headline_buying_power_paise"] == 950_000
    assert check["withdrawable_paise"] == 900_000
    assert check["headline_deductions_paise"] == {
        "unsettled_credit": 10_000,
        "blocked": 20_000,
        "collateral": 50_000,
        "intraday_payin": 15_000,
        "utilised_debits": 2_000,
        "utilised_span": 1_000,
        "utilised_holdingsales": 400,
    }
    assert check["withdrawable_deductions_paise"] == {
        "blocked": 20_000,
        "reservation": 30_000,
        "m2m_unrealized": 7_000,
        "utilised_span": 1_000,
        "utilised_exposure": 300,
    }
    assert check["usable_paise"] == 841_700
    assert check["components_paise"]["borrowed"] == 40_000
    assert check["component_dispositions"]["borrowed"] == "NEITHER"

    both = readiness.verify_delivery_cash(
        _rms_funds(
            available=1_000,
            net=1_000,
            withdrawable=1_000,
            blocked_paise=100,
            component_inclusion={"blocked": "BOTH"},
        )
    )
    assert both["status"] == "VERIFIED"
    assert both["usable_paise"] == 900
    assert both["headline_deductions_paise"] == {"blocked": 100}
    assert both["withdrawable_deductions_paise"] == {"blocked": 100}


def test_missing_component_disposition_negative_usable_and_ceiling_binding():
    missing = readiness.verify_delivery_cash(
        _rms_funds(blocked_paise=100, component_inclusion={})
    )
    assert "FUNDS_COMPONENT_INCLUSION_UNVERIFIED_BLOCKED" in missing["blockers"]
    assert missing["usable_paise"] is None
    entry = next(
        item
        for item in missing["checklist"]
        if item["check"] == "component_inclusion_blocked"
    )
    assert entry["status"] == "BLOCKED"
    assert "blocked" in entry["minimum_evidence"]

    collateral = readiness.verify_delivery_cash(
        _rms_funds(
            fields={"collateral": ("PRESENT", 500)},
            component_inclusion={},
        )
    )
    assert "FUNDS_COMPONENT_INCLUSION_UNVERIFIED_COLLATERAL" in collateral["blockers"]

    negative = readiness.verify_delivery_cash(
        _rms_funds(
            available=1_000,
            net=1_000,
            withdrawable=1_000,
            fields={"collateral": ("PRESENT", 1_200)},
            collateral_paise=1_200,
            component_inclusion={"collateral": "HEADLINE"},
        )
    )
    assert "NEGATIVE_USABLE_CASH" in negative["blockers"]
    assert negative["usable_paise"] is None

    ceiling = readiness.verify_delivery_cash(
        _rms_funds(available=1_000, net=900, withdrawable=5_000)
    )
    assert ceiling["status"] == "VERIFIED"
    assert ceiling["headline_buying_power_paise"] == 900
    assert ceiling["withdrawable_paise"] == 5_000
    assert ceiling["usable_paise"] == 900


def _payout_funds(
    amount,
    status,
    resolved,
    reference,
    inclusion,
    *,
    amount_state="PRESENT",
    statement_reference="statement-v2#sha256:" + "a" * 64,
    field_amount=None,
):
    fields = {
        "utilisedpayout": (
            amount_state,
            amount if field_amount is None else field_amount,
        )
    }
    return _rms_funds(
        available=1_000,
        net=1_000,
        withdrawable=1_000,
        fields=fields,
        utilised_payout_paise=amount if amount_state == "PRESENT" else None,
        payout_status=status,
        payout_resolved=resolved,
        payout_reference=reference,
        statement_reference=statement_reference,
        component_inclusion={} if inclusion is None else dict(inclusion),
    )


def test_payout_exact_once_conflict_and_ambiguity_semantics():
    cases = [
        (0, "NONE", False, None, {}, True, set(), {}, {}),
        (
            0,
            "COMPLETED",
            True,
            "payout-1",
            {"payout": "NEITHER"},
            False,
            {"PAYOUT_EVIDENCE_CONFLICT"},
            {},
            {},
        ),
        (
            1_000,
            "NONE",
            False,
            None,
            {"payout": "NEITHER"},
            False,
            {"PAYOUT_EVIDENCE_CONFLICT"},
            {},
            {},
        ),
        (
            1_000,
            "PENDING",
            True,
            "payout-1",
            {"payout": "HEADLINE"},
            True,
            set(),
            {"payout": 1_000},
            {},
        ),
        (
            1_000,
            "PENDING",
            True,
            "payout-1",
            {"payout": "BOTH"},
            True,
            set(),
            {"payout": 1_000},
            {"payout": 1_000},
        ),
        (
            1_000,
            "PENDING",
            True,
            "payout-1",
            {"payout": "WITHDRAWABLE"},
            True,
            set(),
            {},
            {"payout": 1_000},
        ),
        (
            1_000,
            "PENDING",
            False,
            None,
            {"payout": "HEADLINE"},
            False,
            {"PAYOUT_AMBIGUOUS"},
            {"payout": 1_000},
            {},
        ),
        (
            1_000,
            "PENDING",
            True,
            "payout-1",
            None,
            False,
            {"PAYOUT_AMBIGUOUS", "FUNDS_COMPONENT_INCLUSION_UNVERIFIED_PAYOUT"},
            {},
            {},
        ),
        (
            1_000,
            "COMPLETED",
            True,
            "payout-1",
            {"payout": "NEITHER"},
            True,
            set(),
            {},
            {},
        ),
        (
            1_000,
            "CANCELLED",
            True,
            "payout-1",
            {"payout": "NEITHER"},
            True,
            set(),
            {},
            {},
        ),
        (
            1_000,
            "CANCELLED",
            True,
            "payout-1",
            {"payout": "WITHDRAWABLE"},
            False,
            {"PAYOUT_EVIDENCE_CONFLICT"},
            {},
            {},
        ),
    ]
    for (
        amount,
        status,
        resolved,
        reference,
        inclusion,
        verified,
        expected_blockers,
        headline_deductions,
        withdrawable_deductions,
    ) in cases:
        check = readiness.verify_delivery_cash(
            _payout_funds(amount, status, resolved, reference, inclusion)
        )
        assert check["status"] == ("VERIFIED" if verified else "BLOCKED")
        assert expected_blockers.issubset(set(check["blockers"]))
        if verified:
            assert check["blockers"] == []
        assert check["headline_deductions_paise"] == headline_deductions
        assert check["withdrawable_deductions_paise"] == withdrawable_deductions

    missing_ref = readiness.verify_delivery_cash(
        _payout_funds(1_000, "COMPLETED", True, None, {"payout": "NEITHER"})
    )
    assert "PAYOUT_AMBIGUOUS" in missing_ref["blockers"]
    missing_statement = readiness.verify_delivery_cash(
        _payout_funds(
            1_000,
            "COMPLETED",
            True,
            "payout-1",
            {"payout": "NEITHER"},
            statement_reference="",
        )
    )
    assert "PAYOUT_AMBIGUOUS" in missing_statement["blockers"]
    missing_amount = readiness.verify_delivery_cash(
        _payout_funds(
            None,
            "UNKNOWN",
            False,
            None,
            None,
            amount_state="MISSING",
            field_amount=None,
        )
    )
    assert "PAYOUT_FIELD_MISSING" in missing_amount["blockers"]
    assert "RMS_FIELD_MISSING_UTILISEDPAYOUT" in missing_amount["blockers"]
    negative_amount = readiness.verify_delivery_cash(
        _payout_funds(-1, "UNKNOWN", False, None, {"payout": "NEITHER"})
    )
    assert "INVALID_PAYOUT_FIELD" in negative_amount["blockers"]
    assert "RMS_FIELD_NEGATIVE_UTILISEDPAYOUT" in negative_amount["blockers"]
    mismatch = readiness.verify_delivery_cash(
        _payout_funds(
            1_000,
            "COMPLETED",
            True,
            "payout-1",
            {"payout": "NEITHER"},
            field_amount=2_000,
        )
    )
    assert "FUNDS_EVIDENCE_PAYOUT_MISMATCH" in mismatch["blockers"]


def test_v2_evidence_minimal_record_v1_blocks_and_loader_rejections(tmp_path):
    observed = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
    fixed_now = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    base_snapshot = _snapshot(
        observed_at=observed,
        funds=_rms_funds(
            available=TOTAL_CASH,
            net=TOTAL_CASH,
            fields={
                "collateral": ("PRESENT", 50_000),
                "utilisedpayout": ("PRESENT", 1_000),
            },
            utilised_payout_paise=1_000,
            payout_status="UNKNOWN",
            collateral_paise=50_000,
        ),
    )
    v2 = _v2_document(
        withdrawable_paise=120_000_000,
        components_paise={
            "unsettled_credit_paise": 123,
            "blocked_paise": 0,
            "reservation_paise": 0,
            "borrowed_paise": 0,
        },
        component_inclusion={
            "unsettled_credit": "HEADLINE",
            "collateral": "HEADLINE",
            "payout": "NEITHER",
        },
        rms_component_amounts_paise={"collateral": 50_000, "payout": 1_000},
        payout_status="COMPLETED",
        payout_resolved=True,
        payout_reference="payout-1",
    )
    v2_path = _write_private_document(tmp_path, "v2.json", v2)
    result = readiness.run_private_review(
        tmp_path,
        ledger_path=tmp_path / "missing.json",
        now=fixed_now,
        funds_evidence_path=v2_path,
        snapshot_reader=lambda _root, _obs, _expected: base_snapshot,
        market_builder=lambda **_kwargs: _evidence(request_time=fixed_now),
    )
    report = result["report"]
    assert "WITHDRAWABLE_EVIDENCE_MISSING" not in report["blockers"]
    assert "PAYOUT_AMBIGUOUS" not in report["blockers"]
    assert "FUNDS_SEMANTICS_UNVERIFIED" not in report["blockers"]
    assert "FUNDS_COMPONENT_INCLUSION_UNVERIFIED_PAYOUT" not in report["blockers"]
    cash = report["cash"]["verified_cash"]
    assert cash["headline_buying_power_paise"] == TOTAL_CASH
    assert cash["withdrawable_paise"] == 120_000_000
    assert cash["usable_paise"] == TOTAL_CASH - 50_123
    assert cash["headline_deductions_paise"] == {
        "collateral": 50_000,
        "unsettled_credit": 123,
    }
    assert "OPENING_LEDGER_MISSING" in report["blockers"]

    v1 = {
        "schema": "rotation4-funds-evidence@v1",
        "account_id": "synthetic-account",
        "statement_reference": "broker-statement-2026-12-18",
        "statement_date": "2026-12-18",
        "funds_semantics": {
            "available_includes_unsettled_credits": False,
            "available_includes_blocked": False,
            "available_includes_reservations": False,
            "available_includes_borrowings": False,
            "available_includes_collateral": True,
        },
        "payout_status": "COMPLETED",
        "payout_resolved": True,
        "payout_reference": "payout-1",
        "components_paise": {
            "unsettled_credit_paise": 123,
            "blocked_paise": 0,
            "reservation_paise": 0,
            "borrowed_paise": 0,
            "collateral_paise": 50_000,
        },
    }
    v1_path = _write_private_document(tmp_path, "v1.json", v1)
    v1_result = readiness.run_private_review(
        tmp_path,
        ledger_path=tmp_path / "missing.json",
        now=fixed_now,
        funds_evidence_path=v1_path,
        snapshot_reader=lambda _root, _obs, _expected: base_snapshot,
        market_builder=lambda **_kwargs: _evidence(request_time=fixed_now),
    )
    assert "WITHDRAWABLE_EVIDENCE_MISSING" in v1_result["report"]["blockers"]

    def expect_invalid(name, code, **overrides):
        path = _write_private_document(tmp_path, name, _v2_document(**overrides))
        with pytest.raises(readiness.ReadinessError, match=code):
            readiness._load_funds_evidence(path)

    expect_invalid("unknown-key.json", "FUNDS_EVIDENCE_INVALID", extra=1)
    doc = _v2_document()
    del doc["withdrawable_paise"]
    unknown_path = _write_private_document(tmp_path, "missing-key.json", doc)
    with pytest.raises(readiness.ReadinessError, match="FUNDS_EVIDENCE_INVALID"):
        readiness._load_funds_evidence(unknown_path)
    expect_invalid(
        "withdrawable-negative.json",
        "FUNDS_WITHDRAWABLE_EVIDENCE_INVALID",
        withdrawable_paise=-1,
    )
    expect_invalid(
        "withdrawable-bool.json",
        "FUNDS_WITHDRAWABLE_EVIDENCE_INVALID",
        withdrawable_paise=True,
    )
    expect_invalid(
        "components-missing.json",
        "FUNDS_COMPONENTS_INVALID",
        components_paise={"unsettled_credit_paise": 0},
    )
    expect_invalid(
        "components-negative.json",
        "FUNDS_COMPONENTS_INVALID",
        components_paise={
            "unsettled_credit_paise": -1,
            "blocked_paise": 0,
            "reservation_paise": 0,
            "borrowed_paise": 0,
        },
    )
    expect_invalid(
        "inclusion-list.json",
        "FUNDS_COMPONENT_INCLUSION_INVALID",
        component_inclusion=[],
    )
    expect_invalid(
        "inclusion-key.json",
        "FUNDS_COMPONENT_INCLUSION_INVALID",
        component_inclusion={"unknown": "HEADLINE"},
    )
    expect_invalid(
        "inclusion-value.json",
        "FUNDS_COMPONENT_INCLUSION_INVALID",
        component_inclusion={"blocked": "MAYBE"},
    )
    expect_invalid(
        "payout-pending.json",
        "FUNDS_PAYOUT_EVIDENCE_INVALID",
        payout_status="PENDING",
        payout_resolved=False,
        payout_reference=None,
    )
    expect_invalid(
        "payout-completed.json",
        "FUNDS_PAYOUT_EVIDENCE_INVALID",
        payout_status="COMPLETED",
        payout_resolved=True,
        payout_reference=None,
    )
    expect_invalid(
        "payout-none.json",
        "FUNDS_PAYOUT_EVIDENCE_INVALID",
        payout_status="NONE",
        payout_resolved=True,
        payout_reference="payout-1",
    )
    expect_invalid(
        "schema.json",
        "FUNDS_EVIDENCE_INVALID",
        schema="rotation4-funds-evidence@v9",
    )

    future = _write_private_document(
        tmp_path,
        "future.json",
        _v2_document(statement_date="2026-12-19"),
    )
    future_result = readiness.run_private_review(
        tmp_path,
        ledger_path=tmp_path / "missing.json",
        now=fixed_now,
        funds_evidence_path=future,
        snapshot_reader=lambda _root, _obs, _expected: base_snapshot,
        market_builder=lambda **_kwargs: _evidence(request_time=fixed_now),
    )
    assert "FUNDS_EVIDENCE_FUTURE" in future_result["report"]["blockers"]
    future_binding = next(
        item
        for item in future_result["report"]["evidence_checklist"]
        if item["check"] == "evidence_binding"
    )
    assert future_binding["status"] == "BLOCKED"
    assert "FUNDS_EVIDENCE_FUTURE" in future_binding["cause"]
    direct_stale = readiness.verify_delivery_cash(
        _rms_funds(statement_date="2026-12-01")
    )
    assert "FUNDS_EVIDENCE_STALE" in direct_stale["blockers"]
    stale_binding = next(
        item
        for item in direct_stale["checklist"]
        if item["check"] == "evidence_binding"
    )
    assert stale_binding["status"] == "BLOCKED"
    assert "FUNDS_EVIDENCE_STALE" in stale_binding["cause"]
    assert stale_binding["minimum_evidence"]
    direct_future = readiness.verify_delivery_cash(
        _rms_funds(statement_date="2026-12-19")
    )
    assert "FUNDS_EVIDENCE_FUTURE" in direct_future["blockers"]
    missing_date = readiness.verify_delivery_cash(_rms_funds(statement_date=None))
    assert "FUNDS_EVIDENCE_DATE_MISSING" in missing_date["blockers"]
    mismatched_v1 = _write_private_document(
        tmp_path,
        "collateral-mismatch.json",
        {
            **v1,
            "components_paise": {
                **v1["components_paise"],
                "collateral_paise": 100,
            },
        },
    )
    mismatched_snapshot = readiness._apply_funds_evidence(
        base_snapshot, readiness._load_funds_evidence(mismatched_v1)
    )
    assert (
        "FUNDS_EVIDENCE_COMPONENT_MISMATCH" in mismatched_snapshot.funds.evidence_errors
    )

    direct_mismatch = readiness.verify_delivery_cash(
        _rms_funds(
            fields={"collateral": ("PRESENT", 500)},
            collateral_paise=100,
            component_inclusion={"collateral": "HEADLINE"},
        )
    )
    assert "FUNDS_EVIDENCE_COMPONENT_MISMATCH_COLLATERAL" in direct_mismatch["blockers"]
    available_mismatch = readiness.verify_delivery_cash(
        _rms_funds(
            available=1_000,
            net=1_000,
            withdrawable=1_000,
        )
    )
    # Change only the legacy field while RMS stays at 1_000.
    available_mismatch = readiness.verify_delivery_cash(
        replace(
            _rms_funds(available=1_000, net=1_000, withdrawable=1_000),
            available_paise=900,
        )
    )
    assert (
        "FUNDS_EVIDENCE_COMPONENT_MISMATCH_AVAILABLE" in available_mismatch["blockers"]
    )


def test_evidence_reloaded_on_recheck_detects_changed_statement(tmp_path):
    observed = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
    fixed_now = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    snapshot = _snapshot(
        observed_at=observed,
        funds=_rms_funds(
            available=TOTAL_CASH,
            net=TOTAL_CASH,
            fields={"collateral": ("PRESENT", 50_000)},
            collateral_paise=50_000,
        ),
    )
    path = _write_private_document(
        tmp_path,
        "changing.json",
        _v2_document(
            withdrawable_paise=TOTAL_CASH,
            component_inclusion={"collateral": "HEADLINE"},
            rms_component_amounts_paise={"collateral": 50_000},
        ),
    )
    calls = {"count": 0}

    def reader(_root, _obs, _expected):
        calls["count"] += 1
        if calls["count"] == 1:
            _write_private_document(
                tmp_path,
                "changing.json",
                _v2_document(
                    withdrawable_paise=TOTAL_CASH - 1,
                    component_inclusion={"collateral": "HEADLINE"},
                    rms_component_amounts_paise={"collateral": 50_000},
                ),
            )
        return snapshot

    result = readiness.run_private_review(
        tmp_path,
        ledger_path=tmp_path / "missing.json",
        now=fixed_now,
        funds_evidence_path=path,
        snapshot_reader=reader,
        market_builder=lambda **_kwargs: _evidence(request_time=fixed_now),
    )
    report = result["report"]
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" in report["blockers"]
    assert "WITHDRAWABLE_EVIDENCE_MISSING" not in report["blockers"]


def test_automatic_cash_proposal_budget_split_external_lots_gtt_and_blockers(tmp_path):
    gtt_row = {
        "rule_id": "gtt-external-1",
        "symbol": EXTERNAL,
        "exchange": "NSE",
        "symbol_token": "token-ext",
        "side": "SELL",
        "product_type": "DELIVERY",
        "gtt_type": "SINGLE",
        "status": "NEW",
        "quantity": 7,
        "disclosed_quantity": 0,
        "price_paise": 20_000,
        "trigger_price_paise": 19_000,
        "reported_at": "2026-12-18T15:20:00+05:30",
    }
    fields = {"collateral": ("PRESENT", 2_999_997)}
    funds = _rms_funds(
        available=TOTAL_CASH,
        net=TOTAL_CASH,
        withdrawable=TOTAL_CASH,
        fields=fields,
        collateral_paise=2_999_997,
        component_inclusion={"collateral": "HEADLINE"},
    )
    snapshot = _snapshot(
        funds=funds,
        gtts=readiness.SectionRead(status="OK", rows=(gtt_row,)),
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
                "source_receipt": "manual-statement-1",
            }
        ],
        source_receipts=["statement-receipt-1"],
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    usable = TOTAL_CASH - 2_999_997
    assert proposal["opening_cash_paise"] == usable
    assert sum(proposal["allocations_paise"].values()) == usable
    assert proposal["allocations_paise"] == readiness.split_opening_cash(usable)
    assert proposal["allocations_paise"]["15"] == usable // 4
    assert proposal["allocations_paise"]["0"] == usable // 4 + 1
    assert all(lot["managed_by"] == "EXTERNAL" for lot in proposal["external_holdings"])
    assert all(gtt["managed_by"] == "EXTERNAL" for gtt in proposal["external_gtts"])
    assert not proposal.get("orders")
    assert not proposal.get("trades")
    assert not any(
        lot["symbol"] == EXTERNAL for lot in proposal["strategy_assignments"]
    )

    path = tmp_path / "ledger.json"
    ledger = readiness.initialize_ledger(
        proposal,
        readiness.Confirmation(
            approved=True,
            proposal_digest=proposal["proposal_digest"],
            confirmed_by="synthetic-owner",
            confirmed_at=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
            reference="confirmation-cash",
        ),
        path=path,
    )
    review = _run_review(
        ledger,
        snapshot,
        _evidence(),
        request_time=datetime(2026, 12, 18, 16, 0, tzinfo=IST),
    )
    assert review["assessment_status"] == "VERIFIED_REVIEW"
    assert review["simulation"]["orders"] == []
    assert not any(
        lot["symbol"] == EXTERNAL for lot in review["simulation"]["strategy_lots"]
    )
    assert all(row["ownership"] == "EXTERNAL" for row in review["external_holdings"])
    assert review["cash"]["verified_cash"]["usable_paise"] == usable
    assert review["cash"]["broker_ceiling_paise"] == TOTAL_CASH

    unknown_gtt = dict(gtt_row, rule_id="gtt-unknown", status=None)
    blocked_snapshot = _snapshot(
        funds=funds,
        gtts=readiness.SectionRead(status="OK", rows=(unknown_gtt,)),
    )
    checked = readiness.verify_snapshot(blocked_snapshot)
    assert checked["status"] == "BLOCKED"
    assert "GTT_STATUS_UNAVAILABLE" in checked["blockers"]
    assert "GTT_STATUS_UNKNOWN" in checked["blockers"]
    assert checked["cash"]["status"] == "VERIFIED"
    assert checked["cash"]["usable_paise"] == usable


def test_reconciliation_read_only_and_deposits_counted_once(tmp_path):
    ledger, path = _ledger(tmp_path)
    before = path.read_bytes()
    observed = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
    fixed_now = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    snapshot = _snapshot(observed_at=observed, funds=_rms_funds())
    result = readiness.run_private_review(
        tmp_path,
        ledger_path=path,
        now=fixed_now,
        snapshot_reader=lambda _root, _obs, _expected: snapshot,
        market_builder=lambda **_kwargs: _evidence(request_time=fixed_now),
    )
    assert result["report"]["cash"]["verified_cash"]["status"] == "VERIFIED"
    assert path.read_bytes() == before
    assert ledger["orders"] == []

    deposit = 50_000
    later = datetime(2026, 12, 19, 10, 0, tzinfo=IST)
    change = {
        "account_id": "synthetic-account",
        "reference": "dep-once",
        "settled_at": "2026-12-19T09:00:00+05:30",
        "kind": "SETTLED_DEPOSIT",
        "amount_paise": deposit,
        "allocations_paise": {"0": 12_500, "5": 12_500, "10": 12_500, "15": 12_500},
        "balance_after_paise": TOTAL_CASH + deposit,
    }
    first = readiness.apply_settled_cash_changes(ledger, [change], request_time=later)
    assert first["applied"] == ["dep-once"]
    second = readiness.apply_settled_cash_changes(ledger, [change], request_time=later)
    assert second["skipped_duplicate"] == ["dep-once"]
    assert len(ledger["processed_cash_changes"]) == 1
    assert len(ledger["cash_change_events"]) == 1
    after_funds = _rms_funds(
        available=TOTAL_CASH + deposit,
        net=TOTAL_CASH + deposit,
        withdrawable=TOTAL_CASH + deposit,
    )
    after_snapshot = _snapshot(
        observed_at=datetime(2026, 12, 19, 15, 45, tzinfo=IST),
        funds=after_funds,
    )
    reconciled = readiness.reconcile_ledger_to_snapshot(ledger, after_snapshot)
    assert reconciled["cash_difference_paise"] == 0
    assert reconciled["totals"]["settled_cash_paise"] == TOTAL_CASH + deposit
    assert (
        readiness.verify_delivery_cash(after_funds)["usable_paise"]
        == TOTAL_CASH + deposit
    )


def test_evidence_checklist_gives_field_level_minimum_dated_evidence():
    missing_withdrawable = readiness.verify_delivery_cash(
        _rms_funds(withdrawable_paise=None)
    )
    entry = next(
        item
        for item in missing_withdrawable["checklist"]
        if item["check"] == "withdrawable_balance"
    )
    assert entry["status"] == "BLOCKED"
    assert entry["cause"] == "WITHDRAWABLE_EVIDENCE_MISSING"
    assert "withdrawable_paise" in entry["minimum_evidence"]
    assert "date" in entry["source"]

    missing_rms = readiness.verify_delivery_cash(
        _rms_funds(fields={"collateral": ("MISSING", None)})
    )
    rms_entry = next(
        item
        for item in missing_rms["checklist"]
        if item["check"] == "rms_documented_fields"
    )
    assert rms_entry["cause"] == "RMS_FIELD_MISSING_COLLATERAL"
    assert "collateral" in rms_entry["minimum_evidence"]

    missing_inclusion = readiness.verify_delivery_cash(
        _rms_funds(blocked_paise=10, component_inclusion={})
    )
    inclusion_entry = next(
        item
        for item in missing_inclusion["checklist"]
        if item["check"] == "component_inclusion_blocked"
    )
    assert "blocked" in inclusion_entry["minimum_evidence"]

    unresolved_payout = readiness.verify_delivery_cash(
        _payout_funds(1_000, "PENDING", False, None, None)
    )
    payout_entry = next(
        item
        for item in unresolved_payout["checklist"]
        if item["check"] == "payout_semantics"
    )
    assert payout_entry["status"] == "BLOCKED"
    assert "utilisedpayout" in payout_entry["minimum_evidence"]

    provider_failed = readiness.verify_delivery_cash(
        _rms_funds(provider_status="FAILED", failure_code="PROVIDER_UNAVAILABLE")
    )
    assert "FUNDS_PROVIDER_FAILED" in provider_failed["blockers"]
    assert provider_failed["usable_paise"] is None

    invalid_payout = readiness.verify_delivery_cash(_funds(utilised_payout_paise=-1))
    invalid_payout_entry = next(
        item
        for item in invalid_payout["checklist"]
        if item["check"] == "payout_semantics"
    )
    assert invalid_payout_entry["status"] == "BLOCKED"
    assert "INVALID_PAYOUT_FIELD" in invalid_payout_entry["cause"]

    missing_rms = readiness.verify_delivery_cash(replace(_rms_funds(), rms_fields=None))
    missing_payout_entry = next(
        item for item in missing_rms["checklist"] if item["check"] == "payout_semantics"
    )
    assert missing_payout_entry["status"] == "BLOCKED"
    assert "RMS_FIELDS_MISSING" in missing_payout_entry["cause"]


def test_adapter_core_states_map_to_snapshot_and_never_fabricate_zero_cash():
    class CoreMissingClient:
        authenticated_client_code = "CLIENT"

        def funds_evidence(self):
            states = tuple(
                (name, "MISSING" if name == "availablecash" else "PRESENT")
                for name in readiness._RMS_FIELD_NAMES
            )
            return FundsEvidence(
                None,
                Decimal("1000.00"),
                Decimal("0"),
                available_intraday_payin=Decimal("0"),
                available_limit_margin=Decimal("0"),
                collateral=Decimal("0"),
                m2m_unrealized=Decimal("0"),
                m2m_realized=Decimal("0"),
                utilised_debits=Decimal("0"),
                utilised_span=Decimal("0"),
                utilised_option_premium=Decimal("0"),
                utilised_holdingsales=Decimal("0"),
                utilised_exposure=Decimal("0"),
                utilised_turnover=Decimal("0"),
                field_states=states,
            )

        def _snapshot(self):
            return SimpleNamespace(rows=(), limitations=())

        def holdings(self):
            return self._snapshot()

        def positions(self):
            return self._snapshot()

        def orders(self):
            return self._snapshot()

        def trades(self):
            return self._snapshot()

        def checked_gtt_rules(self):
            return self._snapshot()

    snapshot = readiness.snapshot_from_angel_one_client(
        CoreMissingClient(),
        account_id="synthetic-account",
        observed_at=datetime(2026, 12, 18, 15, 45, tzinfo=IST),
    )
    assert snapshot.funds.provider_status == "OK"
    assert snapshot.funds.available_paise is None
    assert snapshot.funds.net_paise == 100_000
    assert snapshot.funds.rms_fields["availablecash"] == ("MISSING", None)
    assert snapshot.funds.rms_fields["net"] == ("PRESENT", 100_000)
    check = readiness.verify_delivery_cash(snapshot.funds)
    assert "RMS_FIELD_MISSING_AVAILABLECASH" in check["blockers"]
    assert check["headline_buying_power_paise"] is None
    assert check["ceiling_paise"] is None
    assert check["usable_paise"] is None
    availability = next(
        item for item in check["checklist"] if item["check"] == "funds_available_vs_net"
    )
    assert availability["status"] == "BLOCKED"
    assert "RMS_FIELD_MISSING_AVAILABLECASH" in availability["cause"]

    class EmptyStatesClient(CoreMissingClient):
        def funds_evidence(self):
            return FundsEvidence(
                Decimal("1000.00"),
                Decimal("1000.00"),
                Decimal("0"),
                field_states=(),
            )

    empty = readiness.snapshot_from_angel_one_client(
        EmptyStatesClient(),
        account_id="synthetic-account",
        observed_at=datetime(2026, 12, 18, 15, 45, tzinfo=IST),
    )
    assert empty.funds.rms_fields is not None
    assert empty.funds.rms_fields["availablecash"] == ("INVALID", None)
    empty_check = readiness.verify_delivery_cash(empty.funds)
    assert "RMS_FIELD_INVALID_AVAILABLECASH" in empty_check["blockers"]
    assert empty_check["headline_buying_power_paise"] is None


def test_failed_reads_and_automatic_evidence_without_rms_fields_block():
    failed = readiness.verify_delivery_cash(
        _rms_funds(provider_status="FAILED", failure_code="PROVIDER_UNAVAILABLE")
    )
    assert "FUNDS_PROVIDER_FAILED" in failed["blockers"]
    assert failed["headline_buying_power_paise"] is None
    assert failed["ceiling_paise"] is None
    assert failed["usable_paise"] is None
    provider_entry = next(
        item for item in failed["checklist"] if item["check"] == "provider_read"
    )
    assert provider_entry["status"] == "BLOCKED"
    assert "FUNDS_PROVIDER_FAILED" in provider_entry["cause"]
    assert provider_entry["minimum_evidence"]
    for name in (
        "funds_available_vs_net",
        "payout_semantics",
        "funds_semantics",
        "rms_documented_fields",
        "usable_cash_result",
    ):
        entry = next(item for item in failed["checklist"] if item["check"] == name)
        assert entry["status"] == "BLOCKED"

    legacy_failed = readiness.verify_delivery_cash(
        readiness.FundsSnapshot(
            provider_status="FAILED",
            failure_code="PROVIDER_UNAVAILABLE",
            withdrawable_paise=100,
            statement_reference="statement-1",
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
    assert legacy_failed["headline_buying_power_paise"] is None
    assert legacy_failed["ceiling_paise"] is None

    automatic_without_rms = replace(_rms_funds(), rms_fields=None)
    missing = readiness.verify_delivery_cash(automatic_without_rms)
    assert "RMS_FIELDS_MISSING" in missing["blockers"]
    assert missing["headline_buying_power_paise"] is None
    assert missing["usable_paise"] is None
    rms_entry = next(
        item
        for item in missing["checklist"]
        if item["check"] == "rms_documented_fields"
    )
    assert rms_entry["status"] == "BLOCKED"
    assert "RMS_FIELDS_MISSING" in rms_entry["cause"]


def test_component_inclusion_binding_rejects_zero_unknown_and_mismatched_entries(
    tmp_path,
):
    zero_entries = readiness.verify_delivery_cash(
        _rms_funds(component_inclusion={"blocked": "HEADLINE", "payout": "HEADLINE"})
    )
    assert zero_entries["status"] == "BLOCKED"
    assert "FUNDS_COMPONENT_INCLUSION_UNEXPECTED_BLOCKED" in zero_entries["blockers"]
    assert "FUNDS_COMPONENT_INCLUSION_UNEXPECTED_PAYOUT" in zero_entries["blockers"]
    assert zero_entries["usable_paise"] is None

    zero_collateral_funds = _rms_funds(
        component_inclusion={"collateral": "HEADLINE"},
        component_attested_paise={"collateral": 100},
    )
    zero_collateral = readiness.verify_delivery_cash(zero_collateral_funds)
    assert (
        "FUNDS_COMPONENT_INCLUSION_UNEXPECTED_COLLATERAL" in zero_collateral["blockers"]
    )
    later = replace(
        zero_collateral_funds,
        rms_fields=_rms_fields(
            available=TOTAL_CASH,
            net=TOTAL_CASH,
            collateral=("PRESENT", 1_000),
        ),
        collateral_paise=1_000,
    )
    later_check = readiness.verify_delivery_cash(later)
    assert "FUNDS_COMPONENT_AMOUNT_MISMATCH_COLLATERAL" in later_check["blockers"]

    valid = readiness.verify_delivery_cash(
        _rms_funds(
            fields={"collateral": ("PRESENT", 500)},
            collateral_paise=500,
            component_inclusion={"collateral": "HEADLINE"},
            component_attested_paise={"collateral": 500},
        )
    )
    assert valid["status"] == "VERIFIED"
    assert valid["headline_deductions_paise"] == {"collateral": 500}

    zero_non_rms = _write_private_document(
        tmp_path,
        "zero-inclusion.json",
        _v2_document(
            components_paise={
                "unsettled_credit_paise": 0,
                "blocked_paise": 0,
                "reservation_paise": 0,
                "borrowed_paise": 0,
            },
            component_inclusion={"blocked": "HEADLINE"},
        ),
    )
    with pytest.raises(
        readiness.ReadinessError, match="FUNDS_COMPONENT_INCLUSION_INVALID"
    ):
        readiness._load_funds_evidence(zero_non_rms)
    missing_binding = _write_private_document(
        tmp_path,
        "missing-binding.json",
        _v2_document(component_inclusion={"collateral": "HEADLINE"}),
    )
    with pytest.raises(
        readiness.ReadinessError, match="FUNDS_COMPONENT_AMOUNT_BINDING_INVALID"
    ):
        readiness._load_funds_evidence(missing_binding)
    extra_binding = _write_private_document(
        tmp_path,
        "extra-binding.json",
        _v2_document(rms_component_amounts_paise={"collateral": 500}),
    )
    with pytest.raises(
        readiness.ReadinessError, match="FUNDS_COMPONENT_AMOUNT_BINDING_INVALID"
    ):
        readiness._load_funds_evidence(extra_binding)
    payout_none_inclusion = _write_private_document(
        tmp_path,
        "payout-none-inclusion.json",
        _v2_document(
            component_inclusion={"payout": "NEITHER"},
            rms_component_amounts_paise={"payout": 1},
        ),
    )
    with pytest.raises(readiness.ReadinessError, match="PAYOUT_EVIDENCE_CONFLICT"):
        readiness._load_funds_evidence(payout_none_inclusion)
    cancelled_inclusion = _write_private_document(
        tmp_path,
        "cancelled-inclusion.json",
        _v2_document(
            component_inclusion={"payout": "WITHDRAWABLE"},
            rms_component_amounts_paise={"payout": 100},
            payout_status="CANCELLED",
            payout_resolved=True,
            payout_reference="payout-1",
        ),
    )
    with pytest.raises(readiness.ReadinessError, match="PAYOUT_EVIDENCE_CONFLICT"):
        readiness._load_funds_evidence(cancelled_inclusion)

    malformed_snapshot = _snapshot(
        observed_at=datetime(2026, 12, 18, 15, 45, tzinfo=IST),
        funds=replace(
            _rms_funds(
                available=TOTAL_CASH,
                net=TOTAL_CASH,
                withdrawable=TOTAL_CASH,
                observed_at="2026-12-18T15:45:00+05:30",
            ),
            rms_fields=[],  # type: ignore[arg-type]
        ),
    )
    applied_malformed = readiness._apply_funds_evidence(
        malformed_snapshot,
        readiness._load_funds_evidence(
            _write_private_document(tmp_path, "valid-v2.json", _v2_document())
        ),
    )
    malformed_check = readiness.verify_delivery_cash(applied_malformed.funds)
    assert "RMS_FIELDS_INVALID" in malformed_check["blockers"]
    assert malformed_check["headline_buying_power_paise"] is None


def test_checklist_blocks_for_stale_mismatch_and_provider_failures_and_redacts_repr():
    mismatched = readiness.verify_delivery_cash(
        replace(
            _rms_funds(available=1_000, net=1_000, withdrawable=1_000),
            available_paise=900,
        )
    )
    assert "FUNDS_EVIDENCE_COMPONENT_MISMATCH_AVAILABLE" in mismatched["blockers"]
    assert mismatched["headline_buying_power_paise"] is None
    rms_entry = next(
        item
        for item in mismatched["checklist"]
        if item["check"] == "rms_documented_fields"
    )
    assert rms_entry["status"] == "BLOCKED"
    assert "FUNDS_EVIDENCE_COMPONENT_MISMATCH_AVAILABLE" in rms_entry["cause"]
    binding_entry = next(
        item for item in mismatched["checklist"] if item["check"] == "evidence_binding"
    )
    assert binding_entry["status"] == "BLOCKED"
    assert "FUNDS_EVIDENCE_COMPONENT_MISMATCH_AVAILABLE" in binding_entry["cause"]
    assert not all(item["status"] == "PASS" for item in mismatched["checklist"])

    attestation_mismatch = readiness.verify_delivery_cash(
        _rms_funds(
            fields={"collateral": ("PRESENT", 500)},
            collateral_paise=500,
            component_inclusion={"collateral": "HEADLINE"},
            component_attested_paise={"collateral": 400},
        )
    )
    assert (
        "FUNDS_COMPONENT_AMOUNT_MISMATCH_COLLATERAL" in attestation_mismatch["blockers"]
    )
    attestation_binding = next(
        item
        for item in attestation_mismatch["checklist"]
        if item["check"] == "evidence_binding"
    )
    assert attestation_binding["status"] == "BLOCKED"
    assert "FUNDS_COMPONENT_AMOUNT_MISMATCH_COLLATERAL" in attestation_binding["cause"]
    assert attestation_binding["minimum_evidence"]

    private = _rms_funds(
        available=123_456_789,
        net=123_456_789,
        withdrawable=123_456_789,
        statement_reference="SECRET-STATEMENT-123",
    )
    rendered = repr(private)
    assert rendered == "FundsSnapshot(<redacted>)"
    assert "SECRET" not in rendered
    assert "123456789" not in rendered
    snapshot = _snapshot(funds=private)
    assert "SECRET" not in repr(snapshot)
    assert "123456789" not in repr(snapshot)


def _changing_evidence_review(tmp_path, first_doc, second_doc, *, use_ledger):
    observed = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
    fixed_now = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    snapshot = _snapshot(
        observed_at=observed,
        funds=_rms_funds(
            available=TOTAL_CASH,
            net=TOTAL_CASH,
            withdrawable=TOTAL_CASH,
            observed_at=observed.isoformat(),
            statement_reference=None,
        ),
    )
    path = _write_private_document(tmp_path, "changing.json", first_doc)
    calls = {"count": 0}

    def reader(_root, _obs, _expected):
        calls["count"] += 1
        if calls["count"] == 1:
            _write_private_document(tmp_path, "changing.json", second_doc)
        return snapshot

    if use_ledger:
        ledger, ledger_path = _ledger(tmp_path)
        assert ledger["account_id"] == "synthetic-account"
        result = readiness.run_private_review(
            tmp_path,
            ledger_path=ledger_path,
            now=fixed_now,
            funds_evidence_path=path,
            snapshot_reader=reader,
            market_builder=lambda **_kwargs: _evidence(request_time=fixed_now),
        )
    else:
        result = readiness.run_private_review(
            tmp_path,
            ledger_path=tmp_path / "missing.json",
            now=fixed_now,
            funds_evidence_path=path,
            snapshot_reader=reader,
            market_builder=lambda **_kwargs: _evidence(request_time=fixed_now),
        )
    return result["report"]


def test_recheck_stale_evidence_surfaces_checklist_and_invalidates_cash(tmp_path):
    valid_doc = _v2_document(withdrawable_paise=TOTAL_CASH)
    stale_doc = _v2_document(withdrawable_paise=TOTAL_CASH, statement_date="2026-12-01")
    for use_ledger in (False, True):
        folder = tmp_path / ("ledger" if use_ledger else "no-ledger")
        folder.mkdir(mode=0o700)
        os.chmod(folder, 0o700)
        report = _changing_evidence_review(
            folder, valid_doc, stale_doc, use_ledger=use_ledger
        )
        assert report["assessment_status"] == "BLOCKED"
        assert "FUNDS_EVIDENCE_STALE" in report["blockers"]
        assert "EVIDENCE_CHANGED_DURING_CALCULATION" in report["blockers"]
        cash = report["cash"]["verified_cash"]
        assert cash["status"] == "BLOCKED"
        assert cash["usable_paise"] is None
        binding_entries = [
            item
            for item in report["evidence_checklist"]
            if item["check"] == "evidence_binding"
        ]
        assert binding_entries
        assert all(item["status"] == "BLOCKED" for item in binding_entries)
        assert any(
            "FUNDS_EVIDENCE_STALE" in (item.get("cause") or "")
            for item in binding_entries
        )
        assert not any(
            item["status"] == "PASS"
            for item in binding_entries
            if item["check"] == "evidence_binding"
        )
        assert report["manual_entry_table"] == []


def test_recheck_different_stale_evidence_detects_change_and_invalidates_failed_refresh(
    tmp_path,
):
    first_stale = _v2_document(
        withdrawable_paise=TOTAL_CASH, statement_date="2026-12-01"
    )
    second_stale = _v2_document(
        withdrawable_paise=TOTAL_CASH, statement_date="2026-11-30"
    )
    report = _changing_evidence_review(
        tmp_path, first_stale, second_stale, use_ledger=False
    )
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" in report["blockers"]
    assert "FUNDS_EVIDENCE_STALE" in report["blockers"]
    assert report["cash"]["verified_cash"]["status"] == "BLOCKED"
    assert report["cash"]["verified_cash"]["usable_paise"] is None
    binding = next(
        item
        for item in report["evidence_checklist"]
        if item["check"] == "evidence_binding"
    )
    assert binding["status"] == "BLOCKED"
    assert "FUNDS_EVIDENCE_STALE" in binding["cause"]

    # A raised failed refresh must also invalidate displayed cash/checklist.
    snapshot = _snapshot(observed_at=datetime(2026, 12, 21, 9, 55, tzinfo=IST))
    ledger, _ = _ledger(tmp_path)
    first_time = datetime(2026, 12, 21, 10, 0, tzinfo=IST)
    first = _open_evidence(first_time, quoted=first_time, retrieved=first_time)
    failed = readiness.run_review(
        ledger,
        snapshot,
        first,
        request_time=first_time,
        recheck=lambda: (_ for _ in ()).throw(
            readiness.ReadinessError("BROKER_AUTH_FAILED")
        ),
    )
    assert "RECHECK_FAILED" in failed["blockers"]
    failed_cash = failed["cash"]["verified_cash"]
    assert failed_cash["status"] == "BLOCKED"
    assert failed_cash["usable_paise"] is None
    assert failed_cash["headline_buying_power_paise"] is None
    assert failed_cash["withdrawable_paise"] is None
    assert failed_cash["ceiling_paise"] is None
    assert not any(item["status"] == "PASS" for item in failed_cash["checklist"])
    usable_entry = next(
        item
        for item in failed["evidence_checklist"]
        if item["check"] == "usable_cash_result"
    )
    assert usable_entry["status"] == "BLOCKED"
    assert "RECHECK_FAILED" in usable_entry["cause"]


def test_recheck_stale_to_valid_removes_stale_blockers_and_has_blocked_checklist(
    tmp_path,
):
    stale_doc = _v2_document(withdrawable_paise=TOTAL_CASH, statement_date="2026-12-01")
    valid_doc = _v2_document(withdrawable_paise=TOTAL_CASH)
    for use_ledger in (False, True):
        folder = tmp_path / ("ledger" if use_ledger else "no-ledger")
        folder.mkdir(mode=0o700)
        os.chmod(folder, 0o700)
        report = _changing_evidence_review(
            folder, stale_doc, valid_doc, use_ledger=use_ledger
        )
        assert report["assessment_status"] == "BLOCKED"
        assert "EVIDENCE_CHANGED_DURING_CALCULATION" in report["blockers"]
        assert "FUNDS_EVIDENCE_STALE" not in report["blockers"]
        assert "WITHDRAWABLE_EVIDENCE_MISSING" not in report["blockers"]
        cash = report["cash"]["verified_cash"]
        assert cash["status"] == "BLOCKED"
        assert cash["usable_paise"] is None
        assert cash["headline_buying_power_paise"] is None
        assert cash["withdrawable_paise"] is None
        assert cash["ceiling_paise"] is None
        cash_checks = {item["check"]: item for item in cash["checklist"]}
        assert cash_checks["evidence_binding"]["status"] == "BLOCKED"
        assert (
            "EVIDENCE_CHANGED_DURING_CALCULATION"
            in cash_checks["evidence_binding"]["cause"]
        )
        assert cash_checks["usable_cash_result"]["status"] == "BLOCKED"
        assert not any(item["status"] == "PASS" for item in cash["checklist"])
        recheck_entry = next(
            item
            for item in report["evidence_checklist"]
            if item["check"] == "recheck_validation"
        )
        assert recheck_entry["status"] == "BLOCKED"
        assert "EVIDENCE_CHANGED_DURING_CALCULATION" in recheck_entry["cause"]
        assert report["manual_entry_table"] == []


@pytest.mark.parametrize("bad_timestamp", [None, "not-a-timestamp"])
def test_invalid_initial_funds_timestamp_followed_by_valid_refresh_stays_blocked(
    tmp_path, bad_timestamp
):
    ledger, _ = _ledger(tmp_path)
    observed = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
    request = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    first_funds = _rms_funds(
        available=TOTAL_CASH,
        net=TOTAL_CASH,
        withdrawable=TOTAL_CASH,
        observed_at=bad_timestamp,
    )
    second_funds = _rms_funds(
        available=TOTAL_CASH,
        net=TOTAL_CASH,
        withdrawable=TOTAL_CASH,
        observed_at=observed.isoformat(),
    )
    first_snapshot = _snapshot(observed_at=observed, funds=first_funds)
    second_snapshot = _snapshot(observed_at=observed, funds=second_funds)
    evidence = _evidence(request_time=request)
    review = readiness.run_review(
        ledger,
        first_snapshot,
        evidence,
        request_time=request,
        recheck=lambda: (second_snapshot, evidence),
    )
    assert review["assessment_status"] == "BLOCKED"
    assert review["allocation_plan"] is None
    assert review["manual_entry_table"] == []
    assert "ALLOCATION_PLAN_NOT_COMPUTED" in review["blockers"]
    plan_entry = next(
        item
        for item in review["evidence_checklist"]
        if item["check"] == "allocation_plan"
    )
    assert plan_entry["status"] == "BLOCKED"
    assert "ALLOCATION_PLAN_NOT_COMPUTED" in plan_entry["cause"]


@pytest.mark.parametrize("bad_timestamp", [None, "not-a-timestamp"])
def test_invalid_initial_funds_timestamp_refresh_surfaces_ledger_cash_mismatch(
    tmp_path, bad_timestamp
):
    ledger, _ = _ledger(tmp_path)
    observed = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
    request = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    mismatched_cash = TOTAL_CASH - 50_000
    first_funds = _rms_funds(
        available=mismatched_cash,
        net=mismatched_cash,
        withdrawable=mismatched_cash,
        observed_at=bad_timestamp,
    )
    second_funds = _rms_funds(
        available=mismatched_cash,
        net=mismatched_cash,
        withdrawable=mismatched_cash,
        observed_at=observed.isoformat(),
    )
    first_snapshot = _snapshot(observed_at=observed, funds=first_funds)
    second_snapshot = _snapshot(observed_at=observed, funds=second_funds)
    evidence = _evidence(request_time=request)
    review = readiness.run_review(
        ledger,
        first_snapshot,
        evidence,
        request_time=request,
        recheck=lambda: (second_snapshot, evidence),
    )
    assert review["assessment_status"] == "BLOCKED"
    assert "LEDGER_CASH_MISMATCH" in review["blockers"]
    assert review["allocation_plan"] is None
    assert review["manual_entry_table"] == []


@pytest.mark.parametrize("bad_timestamp", [None, "not-a-timestamp"])
def test_valid_initial_funds_timestamp_followed_by_invalid_refresh_blocks(
    tmp_path, bad_timestamp
):
    ledger, _ = _ledger(tmp_path)
    observed = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
    request = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    first_funds = _rms_funds(
        available=TOTAL_CASH,
        net=TOTAL_CASH,
        withdrawable=TOTAL_CASH,
        observed_at=observed.isoformat(),
    )
    second_funds = _rms_funds(
        available=TOTAL_CASH,
        net=TOTAL_CASH,
        withdrawable=TOTAL_CASH,
        observed_at=bad_timestamp,
    )
    first_snapshot = _snapshot(observed_at=observed, funds=first_funds)
    second_snapshot = _snapshot(observed_at=observed, funds=second_funds)
    evidence = _evidence(request_time=request)
    review = readiness.run_review(
        ledger,
        first_snapshot,
        evidence,
        request_time=request,
        recheck=lambda: (second_snapshot, evidence),
    )
    assert review["assessment_status"] == "BLOCKED"
    assert review["allocation_plan"] is None
    assert review["manual_entry_table"] == []
    cash = review["cash"]["verified_cash"]
    assert cash["status"] == "BLOCKED"
    assert cash["usable_paise"] is None
    assert cash["headline_buying_power_paise"] is None
    recheck_entry = next(
        item
        for item in review["evidence_checklist"]
        if item["check"] == "recheck_validation"
    )
    assert recheck_entry["status"] == "BLOCKED"


def test_malformed_recheck_snapshot_timestamp_returns_blocked_report(tmp_path):
    ledger, ledger_path = _ledger(tmp_path)
    observed = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
    request = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    first_snapshot = _snapshot(observed_at=observed)
    naive_snapshot = replace(first_snapshot, observed_at=datetime(2026, 12, 18, 15, 45))
    evidence = _evidence(request_time=request)
    review = readiness.run_review(
        ledger,
        first_snapshot,
        evidence,
        request_time=request,
        recheck=lambda: (naive_snapshot, evidence),
    )
    assert review["assessment_status"] == "BLOCKED"
    assert "RECHECK_OBSERVATION_INVALID" in review["blockers"]
    assert review["allocation_plan"] is None
    assert review["manual_entry_table"] == []
    cash = review["cash"]["verified_cash"]
    assert cash["status"] == "BLOCKED"
    assert cash["usable_paise"] is None
    assert cash["headline_buying_power_paise"] is None
    recheck_entry = next(
        item
        for item in review["evidence_checklist"]
        if item["check"] == "recheck_validation"
    )
    assert recheck_entry["status"] == "BLOCKED"
    assert "RECHECK_OBSERVATION_INVALID" in recheck_entry["cause"]

    calls = {"count": 0}

    def reader(_root, _obs, _expected):
        calls["count"] += 1
        return first_snapshot if calls["count"] == 1 else naive_snapshot

    result = readiness.run_private_review(
        tmp_path,
        ledger_path=ledger_path,
        now=request,
        snapshot_reader=reader,
        market_builder=lambda **_kwargs: _evidence(request_time=request),
    )
    report = result["report"]
    assert report["assessment_status"] == "BLOCKED"
    assert "RECHECK_OBSERVATION_INVALID" in report["blockers"]
    assert report["cash"]["verified_cash"]["status"] == "BLOCKED"
    assert report["cash"]["verified_cash"]["usable_paise"] is None
    assert report["allocation_plan"] is None
    assert report["manual_entry_table"] == []
