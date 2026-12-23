from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "research" / "rotation_challenger"))

import rotation4_readiness as readiness  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
OPENING_DAY = date(2026, 12, 18)
OPENING = OPENING_DAY.isoformat()
TOTAL_CASH = 100_000_000  # ₹10,00,000 in paise
ALLOCATION_CASH = 25_000_000
OBSERVED_AT = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
REQUEST_TIME = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
GTT_EVENT_KEYS = frozenset(
    {
        "event_id",
        "rule_id",
        "kind",
        "observed_at",
        "snapshot_digest",
        "source_receipt",
        "gtt",
        "digest",
    }
)
GTT_KEYS = frozenset({"rule_id", "symbol", "side", "quantity", "status", "managed_by"})
RESOLUTION_PATHS = [
    "reconcile-external-trade (explicit external attribution with fresh trade/order snapshot and receipt)",
    "reconcile-strategy-trade (explicit strategy attribution with allocation, isin, net_cash_paise and trade/order snapshot)",
    "dated broker statement/contract confirmation reviewed by owner (never auto-assigned)",
]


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
    observed = OBSERVED_AT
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


def _default_assignments():
    return [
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
    ]


def _default_external():
    return [
        {
            "lot_id": "ext-1",
            "symbol": EXTERNAL,
            "isin": SECURITIES[EXTERNAL].isin,
            "shares": 7,
            "source_receipt": "manual-statement-1",
        }
    ]


def _proposal():
    return readiness.propose_opening_inventory(
        account_id="synthetic-account",
        opening_session=OPENING,
        snapshot=_snapshot(),
        strategy_assignments=_default_assignments(),
        external_holdings=_default_external(),
        source_receipts=["statement-receipt-1"],
    )


def _secure_tmp(tmp_path):
    os.chmod(tmp_path, 0o700)
    return tmp_path


def _ledger(tmp_path):
    os.chmod(tmp_path, 0o700)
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


def _initialize_from_snapshot(
    tmp_path,
    snapshot,
    *,
    name="ledger.json",
    assignments=None,
    external=None,
    external_gtts=(),
    account_mode="SHARED",
):
    os.chmod(tmp_path, 0o700)
    proposal = readiness.propose_opening_inventory(
        account_id="synthetic-account",
        opening_session=OPENING,
        snapshot=snapshot,
        strategy_assignments=(
            _default_assignments() if assignments is None else assignments
        ),
        external_holdings=_default_external() if external is None else external,
        external_gtts=external_gtts,
        source_receipts=["statement-receipt-1"],
        account_mode=account_mode,
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION", proposal["blockers"]
    path = tmp_path / name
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
    request_time=REQUEST_TIME,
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


def _holdings_rows_for_ledger(ledger):
    by_symbol = {}
    for lot in ledger["strategy_lots"]:
        entry = by_symbol.setdefault(
            lot["symbol"],
            {
                "symbol": lot["symbol"],
                "isin": lot["isin"],
                "settled_shares": 0,
                "unsettled_shares": 0,
            },
        )
        unsettled = int(lot.get("unsettled_shares", 0))
        entry["settled_shares"] += int(lot["shares"]) - unsettled
        entry["unsettled_shares"] += unsettled
    for lot in ledger["external_holdings"]:
        entry = by_symbol.setdefault(
            lot["symbol"],
            {
                "symbol": lot["symbol"],
                "isin": lot["isin"],
                "settled_shares": 0,
                "unsettled_shares": 0,
            },
        )
        entry["settled_shares"] += int(lot["shares"])
    return [by_symbol[symbol] for symbol in sorted(by_symbol)]


def _funds_for_ledger(ledger, observed_at):
    totals = readiness.allocation_totals(ledger)
    settled = totals["settled_cash_paise"]
    return _funds(
        available_paise=settled,
        net_paise=settled,
        withdrawable_paise=settled,
        unsettled_credit_paise=totals["unsettled_cash_paise"],
        observed_at=observed_at,
    )


def _snapshot_for_ledger(
    ledger,
    *,
    observed_at=OBSERVED_AT,
    holdings_rows=None,
    funds=None,
    orders=None,
    trades=None,
    gtts=None,
    **overrides,
):
    rows = (
        _holdings_rows_for_ledger(ledger)
        if holdings_rows is None
        else list(holdings_rows)
    )
    kwargs = {
        "account_id": ledger["account_id"],
        "observed_at": observed_at,
        "funds": funds
        if funds is not None
        else _funds_for_ledger(ledger, observed_at.isoformat()),
        "holdings": readiness.SectionRead(status="OK", rows=tuple(rows)),
        "positions": _empty(),
        "orders": orders if orders is not None else _empty(),
        "trades": trades if trades is not None else _empty(),
        "gtts": gtts if gtts is not None else _empty(),
    }
    kwargs.update(overrides)
    return readiness.BrokerSnapshot(**kwargs)


def _review_for(ledger, snapshot, **kwargs):
    kwargs.setdefault("request_time", REQUEST_TIME)
    return _run_review(ledger, snapshot, _evidence(), **kwargs)


def _gtt_row(
    rule_id="g1",
    *,
    symbol=EXTERNAL,
    side="SELL",
    status="NEW",
    quantity=7,
    **extra,
):
    row = {
        "rule_id": rule_id,
        "symbol": symbol,
        "side": side,
        "status": status,
        "quantity": quantity,
    }
    row.update(extra)
    return row


def _gtt_ledger(tmp_path, gtt_row=None, **kwargs):
    row = _gtt_row() if gtt_row is None else gtt_row
    snapshot = _snapshot(gtts=readiness.SectionRead(status="OK", rows=(row,)))
    return _initialize_from_snapshot(tmp_path, snapshot, **kwargs)


def _gtts_section(
    rows=(),
    *,
    status="OK",
    pagination_complete=True,
    limitation=None,
    limitations=(),
):
    return readiness.SectionRead(
        status=status,
        rows=tuple(rows),
        pagination_complete=pagination_complete,
        limitation=limitation,
        limitations=tuple(limitations),
    )


def _orders_section(
    rows=(),
    *,
    status="OK",
    pagination_complete=True,
    limitation=None,
    limitations=(),
):
    return readiness.SectionRead(
        status=status,
        rows=tuple(rows),
        pagination_complete=pagination_complete,
        limitation=limitation,
        limitations=tuple(limitations),
    )


def _trade_row(
    trade_id,
    order_id,
    *,
    symbol="TCS",
    side="BUY",
    quantity=2,
    price_paise=10_000,
    day="2026-12-18",
    reported_at=None,
    **overrides,
):
    row = {
        "trade_id": trade_id,
        "order_id": order_id,
        "symbol": symbol,
        "side": side,
        "quantity": quantity,
        "price_paise": price_paise,
        "exchange": "NSE",
        "reported_at": reported_at or f"{day}T15:30:00+05:30",
        "symbol_token": f"token-{symbol.lower()}",
        "product_type": "DELIVERY",
    }
    row.update(overrides)
    return row


def _order_row(
    order_id,
    *,
    symbol="TCS",
    side="BUY",
    status="COMPLETE",
    quantity=2,
    filled_quantity=None,
    pending_quantity=0,
    price_paise=10_000,
    day="2026-12-18",
    reported_at=None,
    **overrides,
):
    if filled_quantity is None:
        filled_quantity = quantity
    row = {
        "order_id": order_id,
        "symbol": symbol,
        "side": side,
        "status": status,
        "quantity": quantity,
        "filled_quantity": filled_quantity,
        "pending_quantity": pending_quantity,
        "exchange": "NSE",
        "price_paise": price_paise,
        "reported_at": reported_at or f"{day}T15:30:00+05:30",
        "symbol_token": f"token-{symbol.lower()}",
        "product_type": "DELIVERY",
        "exchange_order_id": f"ex-{order_id}",
    }
    row.update(overrides)
    return row


def _apply_manual_trade(
    ledger,
    *,
    trade_id,
    order_id,
    symbol="TCS",
    side="BUY",
    shares=2,
    order_quantity=None,
    filled_quantity=None,
    price_paise=10_000,
    allocation="0",
    net_cash_paise=None,
    day="2026-12-18",
    order_status="COMPLETE",
    order_pending_quantity=0,
    source_receipt="contract-note-1",
):
    trade = _trade_row(
        trade_id,
        order_id,
        symbol=symbol,
        side=side,
        quantity=shares,
        price_paise=price_paise,
        day=day,
    )
    order_row = _order_row(
        order_id,
        symbol=symbol,
        side=side,
        status=order_status,
        quantity=shares if order_quantity is None else order_quantity,
        filled_quantity=shares if filled_quantity is None else filled_quantity,
        pending_quantity=order_pending_quantity,
        price_paise=price_paise,
        day=day,
    )
    observed = datetime.fromisoformat(f"{day}T15:45:00+05:30")
    requested = datetime.fromisoformat(f"{day}T16:00:00+05:30")
    snapshot = _snapshot(
        observed_at=observed,
        orders=readiness.SectionRead(status="OK", rows=(order_row,)),
        trades=readiness.SectionRead(status="OK", rows=(trade,)),
    )
    if net_cash_paise is None:
        net_cash_paise = price_paise * shares
    return readiness.reconcile_manual_strategy_trade(
        ledger,
        trade=trade,
        allocation=allocation,
        isin=SECURITIES[symbol].isin,
        net_cash_paise=net_cash_paise,
        source_receipt=source_receipt,
        snapshot=snapshot,
        request_time=requested,
        session=day,
    )


def _partial_order_ledger(
    tmp_path,
    *,
    order_id="mo-1",
    trade_id="mt-1",
    symbol="TCS",
    allocation="0",
    total=5,
    filled=2,
    price_paise=10_000,
    day="2026-12-18",
):
    ledger, path = _ledger(tmp_path)
    result = _apply_manual_trade(
        ledger,
        trade_id=trade_id,
        order_id=order_id,
        symbol=symbol,
        shares=filled,
        order_quantity=total,
        filled_quantity=filled,
        order_status="CANCELLED",
        order_pending_quantity=0,
        price_paise=price_paise,
        allocation=allocation,
        day=day,
        source_receipt="partial-note-1",
    )
    assert result["status"] == "RECONCILED_FILL_APPLIED"
    return ledger, path


def _gtt_6key(
    rule_id="g1",
    status="CANCELLED",
    *,
    symbol=EXTERNAL,
    side="SELL",
    quantity=7,
    **extra,
):
    row = {
        "rule_id": rule_id,
        "symbol": symbol,
        "side": side,
        "quantity": quantity,
        "status": status,
        "managed_by": "EXTERNAL",
    }
    row.update(extra)
    return row


def _make_gtt_event(
    *,
    rule_id="g1",
    kind="STATUS_SYNC",
    observed_at="2026-12-18T15:45:00+05:30",
    snapshot_digest=None,
    source_receipt="receipt-1",
    gtt=None,
    digest_override=None,
    event_id_override=None,
):
    if snapshot_digest is None:
        snapshot_digest = "b" * 64
    if gtt is None:
        gtt = _gtt_6key(
            rule_id=rule_id,
            status="CANCELLED" if kind == "STATUS_SYNC" else "NEW",
        )
    core = {
        "rule_id": rule_id,
        "kind": kind,
        "observed_at": observed_at,
        "snapshot_digest": snapshot_digest,
        "source_receipt": source_receipt,
        "gtt": gtt,
    }
    core_digest = readiness.canonical_digest(core)
    event_id = event_id_override or f"gtt-evt:{core_digest}"
    without_digest = {**core, "event_id": event_id}
    digest = readiness.canonical_digest(without_digest)
    return {
        **without_digest,
        "digest": digest if digest_override is None else digest_override,
    }


def _ledger_with_cancelled_event(tmp_path):
    ledger, path = _gtt_ledger(tmp_path)
    event = _make_gtt_event(
        rule_id="g1",
        kind="STATUS_SYNC",
        gtt=_gtt_6key("g1", "CANCELLED"),
    )
    ledger["external_gtts"][0]["status"] = "CANCELLED"
    ledger["external_gtt_events"] = [event]
    ledger["revision"] = int(ledger.get("revision", 0)) + 1
    return ledger, path, event


def _settlement_evidence(**overrides):
    document = {
        "schema": "rotation4-settlement-evidence@v1",
        "account_id": "synthetic-account",
        "statement_reference": "settlement-statement-1",
        "statement_date": "2026-12-18",
        "settled_at": "2026-12-18T09:00:00+05:30",
        "purchase_settlements": [
            {"allocation": "5", "symbol": "TCS", "shares": 2},
            {"allocation": "10", "symbol": "TCS", "shares": 2},
        ],
        "sale_settlements": [{"fill_id": "sell-17-fill"}],
    }
    document.update(overrides)
    return document


def _write_private_json(tmp_path, document, name="private.json"):
    path = tmp_path / name
    path.write_text(json.dumps(document))
    os.chmod(path, 0o600)
    return path


def _settlement_ledger(tmp_path, *, include_sell=True):
    ledger, path = _ledger(tmp_path)
    assert (
        _apply_manual_trade(
            ledger,
            trade_id="buy-17-a",
            order_id="ord-buy-17-a",
            symbol="TCS",
            shares=3,
            allocation="5",
            price_paise=10_000,
            day="2026-12-17",
            source_receipt="settle-note-1",
        )["status"]
        == "RECONCILED_FILL_APPLIED"
    )
    assert (
        _apply_manual_trade(
            ledger,
            trade_id="buy-17-b",
            order_id="ord-buy-17-b",
            symbol="TCS",
            shares=2,
            allocation="10",
            price_paise=10_000,
            day="2026-12-17",
            source_receipt="settle-note-2",
        )["status"]
        == "RECONCILED_FILL_APPLIED"
    )
    assert (
        _apply_manual_trade(
            ledger,
            trade_id="buy-18-c",
            order_id="ord-buy-18-c",
            symbol="INFY",
            shares=4,
            allocation="5",
            price_paise=10_000,
            day="2026-12-18",
            source_receipt="settle-note-3",
        )["status"]
        == "RECONCILED_FILL_APPLIED"
    )
    if include_sell:
        assert (
            _apply_manual_trade(
                ledger,
                trade_id="sell-17-fill",
                order_id="ord-sell-17",
                symbol=HOLDING,
                side="SELL",
                shares=5,
                allocation="0",
                price_paise=10_000,
                net_cash_paise=49_000,
                day="2026-12-17",
                source_receipt="settle-note-4",
            )["status"]
            == "RECONCILED_FILL_APPLIED"
        )
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    readiness.save_ledger(path, ledger)
    return ledger, path


def _snapshot_settlement_ledger(tmp_path):
    ledger, path = _ledger(tmp_path)
    assert (
        _apply_manual_trade(
            ledger,
            trade_id="snap-buy-old",
            order_id="ord-snap-old",
            symbol="TCS",
            shares=3,
            allocation="5",
            price_paise=10_000,
            day="2026-12-17",
            source_receipt="snap-note-1",
        )["status"]
        == "RECONCILED_FILL_APPLIED"
    )
    assert (
        _apply_manual_trade(
            ledger,
            trade_id="snap-buy-today",
            order_id="ord-snap-today",
            symbol="INFY",
            shares=2,
            allocation="5",
            price_paise=10_000,
            day="2026-12-18",
            source_receipt="snap-note-2",
        )["status"]
        == "RECONCILED_FILL_APPLIED"
    )
    assert (
        _apply_manual_trade(
            ledger,
            trade_id="sell-snapshot",
            order_id="ord-sell-snapshot",
            symbol=HOLDING,
            side="SELL",
            shares=1,
            allocation="0",
            price_paise=10_000,
            net_cash_paise=9_900,
            day="2026-12-17",
            source_receipt="snap-note-3",
        )["status"]
        == "RECONCILED_FILL_APPLIED"
    )
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    readiness.save_ledger(path, ledger)
    return ledger, path


def _snapshot_settlement_snapshot(
    ledger,
    *,
    tcs_settled=2,
    tcs_unsettled=1,
    infy_settled=0,
    infy_unsettled=2,
    holdings_rows=None,
    funds=None,
    **overrides,
):
    rows = (
        _holdings_rows_for_ledger(ledger)
        if holdings_rows is None
        else [dict(row) for row in holdings_rows]
    )
    for row in rows:
        if row.get("symbol") == "TCS":
            row["settled_shares"] = tcs_settled
            row["unsettled_shares"] = tcs_unsettled
        if row.get("symbol") == "INFY":
            row["settled_shares"] = infy_settled
            row["unsettled_shares"] = infy_unsettled
    kwargs = {
        "account_id": ledger["account_id"],
        "observed_at": OBSERVED_AT,
        "funds": funds
        if funds is not None
        else _funds_for_ledger(ledger, OBSERVED_AT.isoformat()),
        "holdings": readiness.SectionRead(status="OK", rows=tuple(rows)),
        "positions": _empty(),
        "orders": _empty(),
        "trades": _empty(),
        "gtts": _empty(),
    }
    kwargs.update(overrides)
    return readiness.BrokerSnapshot(**kwargs)


def _has_blocked_error(callable_obj, *args, **kwargs):
    with pytest.raises(readiness.ReadinessError) as excinfo:
        callable_obj(*args, **kwargs)
    return excinfo.value.code


# ---------------------------------------------------------------------------
# 1. GTT analysis classifications and blockers (R4P-06A)
# ---------------------------------------------------------------------------


def test_gtt_matched_new_sell_external_gtt_review_verified(tmp_path):
    gtt_row = _gtt_row("g1", symbol=EXTERNAL, side="SELL", status="NEW", quantity=7)
    ledger, _ = _gtt_ledger(tmp_path, gtt_row)
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((gtt_row,)))
    before_ledger = copy.deepcopy(ledger)
    before_snapshot = copy.deepcopy(snapshot)
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "VERIFIED_REVIEW", review["blockers"]
    assert review["blockers"] == []
    assert review["gtt_reconciliation"] == {
        "gtts_status": "OK",
        "pagination_complete": True,
        "section_readable": True,
        "broker_active_count": 1,
        "ledger_gtt_count": 1,
        "rules": [
            {
                "rule_id": "g1",
                "symbol": EXTERNAL,
                "side": "SELL",
                "ledger_status": "NEW",
                "broker_status": "NEW",
                "quantity": 7,
                "gtt_type": None,
                "classification": "MATCHED",
                "child_order_id": None,
                "sync_eligible": False,
            }
        ],
        "locked_sell_shares_by_symbol": {EXTERNAL: 7},
        "external_shares_by_symbol": {EXTERNAL: 7},
        "buy_gtt_commitments": [],
        "blockers": [],
    }
    assert ledger == before_ledger
    assert snapshot == before_snapshot
    assert review["external_gtts"][0]["managed_by"] == "EXTERNAL"
    checklist = next(
        item
        for item in review["evidence_checklist"]
        if item.get("check") == "open_orders_and_gtt"
    )
    assert checklist["status"] == "PASS"
    assert checklist["active_gtt_preserved_count"] == 1
    text = readiness.render_report_text(review)
    assert "## GTT reconciliation" in text
    assert "External/manual GTT instructions (preserved, never modified)" in text
    assert "Child order" in text
    assert "MATCHED" in text


@pytest.mark.parametrize("broker_status", ["CANCELLED", "EXPIRED", "TRIGGERED"])
def test_gtt_status_change_from_new_blocks_review(tmp_path, broker_status):
    ledger, _ = _gtt_ledger(tmp_path)
    changed = _gtt_row("g1", status=broker_status)
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((changed,)))
    before = copy.deepcopy(ledger)
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert "GTT_SYNC_REQUIRED" in review["blockers"]
    rule = review["gtt_reconciliation"]["rules"][0]
    assert rule["classification"] == "STATUS_CHANGE"
    assert rule["sync_eligible"] is True
    assert rule["ledger_status"] == "NEW"
    assert rule["broker_status"] == broker_status
    assert "GTT_SYNC_REQUIRED" in review["gtt_reconciliation"]["blockers"]
    if broker_status == "TRIGGERED":
        assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" in review["blockers"]
        assert rule["child_order_id"] is None
    assert ledger == before
    assert review["manual_entry_table"] == []


@pytest.mark.parametrize("blank_status", [None, "", "   "])
def test_gtt_blank_status_is_unverified_and_keeps_existing_blockers(
    tmp_path, blank_status
):
    ledger, _ = _gtt_ledger(tmp_path)
    row = _gtt_row("g1", status=blank_status)
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((row,)))
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert "GTT_STATUS_UNVERIFIED" in review["blockers"]
    assert "GTT_STATUS_UNAVAILABLE" in review["blockers"]
    assert "GTT_STATUS_UNKNOWN" in review["blockers"]
    rule = review["gtt_reconciliation"]["rules"][0]
    assert rule["classification"] == "UNVERIFIED_STATUS"
    assert rule["sync_eligible"] is False
    assert "GTT_STATUS_UNVERIFIED" in review["gtt_reconciliation"]["blockers"]


def test_gtt_unknown_status_is_unverified_with_existing_unknown_blocker(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    row = _gtt_row("g1", status="MYSTERY")
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((row,)))
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert "GTT_STATUS_UNKNOWN" in review["blockers"]
    assert "GTT_STATUS_UNVERIFIED" in review["blockers"]
    rule = review["gtt_reconciliation"]["rules"][0]
    assert rule["classification"] == "UNVERIFIED_STATUS"
    assert rule["sync_eligible"] is False


@pytest.mark.parametrize("gtt_type", ["OCO", "BOOSTER"])
def test_gtt_non_single_active_type_unresolved_and_not_locked(tmp_path, gtt_type):
    rows = (
        _gtt_row("o1", quantity=3, gtt_type=gtt_type),
        _gtt_row("o2", quantity=3, gtt_type=gtt_type),
    )
    os.chmod(tmp_path, 0o700)
    ledger, _ = _initialize_from_snapshot(
        tmp_path,
        _snapshot(gtts=_gtts_section(rows)),
    )
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section(rows))
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert "GTT_OCO_COMMITMENT_UNRESOLVED" in review["blockers"]
    gtt_rec = review["gtt_reconciliation"]
    assert gtt_rec["locked_sell_shares_by_symbol"] == {}
    assert "GTT_COMMITMENT_EXCEEDS_EXTERNAL_SHARES" not in review["blockers"]
    for rule in gtt_rec["rules"]:
        assert rule["classification"] == "OCO_OR_LINKED_UNRESOLVED"
        assert rule["sync_eligible"] is False
        assert rule["gtt_type"] == gtt_type
    assert "GTT_OCO_COMMITMENT_UNRESOLVED" in gtt_rec["blockers"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("quantity", 6),
        ("symbol", HOLDING),
        ("side", "BUY"),
    ],
)
def test_gtt_commitment_mismatch_classifications(tmp_path, field, value):
    ledger, _ = _gtt_ledger(tmp_path)
    changed = _gtt_row("g1")
    changed[field] = value
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((changed,)))
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert "GTT_COMMITMENT_MISMATCH" in review["blockers"]
    rule = review["gtt_reconciliation"]["rules"][0]
    assert rule["classification"] == "COMMITMENT_MISMATCH"
    assert rule["sync_eligible"] is False
    assert "GTT_COMMITMENT_MISMATCH" in review["gtt_reconciliation"]["blockers"]
    assert review["manual_entry_table"] == []


def test_gtt_terminal_resurrection_blocks(tmp_path):
    cancelled = _gtt_row("g1", status="CANCELLED")
    ledger, _ = _gtt_ledger(tmp_path, cancelled)
    resurrected = _gtt_row("g1", status="NEW")
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((resurrected,)))
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert "GTT_TERMINAL_RESURRECTION" in review["blockers"]
    assert "UNRECORDED_ACTIVE_GTT" in review["blockers"]
    rule = review["gtt_reconciliation"]["rules"][0]
    assert rule["classification"] == "TERMINAL_RESURRECTION"
    assert rule["sync_eligible"] is False
    assert rule["ledger_status"] == "CANCELLED"
    assert rule["broker_status"] == "NEW"


def test_gtt_terminal_to_terminal_transition_unverified(tmp_path):
    cancelled = _gtt_row("g1", status="CANCELLED")
    ledger, _ = _gtt_ledger(tmp_path, cancelled)
    expired = _gtt_row("g1", status="EXPIRED")
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((expired,)))
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert "GTT_STATUS_TRANSITION_UNVERIFIED" in review["blockers"]
    rule = review["gtt_reconciliation"]["rules"][0]
    assert rule["classification"] == "STATUS_TRANSITION_UNVERIFIED"
    assert rule["sync_eligible"] is False
    assert (
        "GTT_STATUS_TRANSITION_UNVERIFIED" in review["gtt_reconciliation"]["blockers"]
    )


@pytest.mark.parametrize("section_status", ["OK", "CONFIRMED_EMPTY"])
def test_gtt_recorded_missing_from_complete_broker_list_blocks(
    tmp_path, section_status
):
    ledger, _ = _gtt_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((), status=section_status)
    )
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert "GTT_MISSING_FROM_BROKER_LIST" in review["blockers"]
    rule = review["gtt_reconciliation"]["rules"][0]
    assert rule["classification"] == "MISSING_FROM_BROKER"
    assert rule["broker_status"] is None
    assert rule["ledger_status"] == "NEW"
    assert rule["sync_eligible"] is False
    assert ledger["external_gtts"][0]["status"] == "NEW"
    assert review["gtt_reconciliation"]["rules"][0]["child_order_id"] is None


@pytest.mark.parametrize(
    "case",
    [
        "FAILED",
        "TRUNCATED",
        "pagination",
        "limitation",
        "limitations",
        "empty_with_rows",
    ],
)
def test_gtt_unreadable_section_never_infers_missing_or_cancellation(tmp_path, case):
    ledger, _ = _gtt_ledger(tmp_path)
    row = _gtt_row("g1")
    if case == "FAILED":
        section = _gtts_section((), status="FAILED", limitation="GTT_FAILED")
        expected_existing = "SECTION_FAILED_GTTS"
    elif case == "TRUNCATED":
        section = _gtts_section((row,), status="TRUNCATED", limitation="GTT_TRUNCATED")
        expected_existing = "SECTION_TRUNCATED_GTTS"
    elif case == "pagination":
        section = _gtts_section((row,), pagination_complete=False)
        expected_existing = "PAGINATION_INCOMPLETE_GTTS"
    elif case == "limitation":
        section = _gtts_section((row,), limitation="GTT_DETAIL_UNVERIFIED")
        expected_existing = None
    elif case == "limitations":
        section = _gtts_section((row,), limitations=("GTT_LIMITATION",))
        expected_existing = None
    else:
        section = _gtts_section((row,), status="CONFIRMED_EMPTY")
        expected_existing = "EMPTY_SECTION_HAS_ROWS_GTTS"
    snapshot = _snapshot_for_ledger(ledger, gtts=section)
    review = _review_for(ledger, snapshot)
    assert review["gtt_reconciliation"]["section_readable"] is False
    rule = review["gtt_reconciliation"]["rules"][0]
    assert rule["classification"] == "BROKER_SECTION_UNVERIFIED"
    assert rule["sync_eligible"] is False
    assert "GTT_MISSING_FROM_BROKER_LIST" not in review["blockers"]
    assert review["gtt_reconciliation"]["blockers"] == []
    if expected_existing is not None:
        assert review["assessment_status"] == "BLOCKED"
        assert expected_existing in review["blockers"]
    else:
        assert any("GTTS:" in warning for warning in review["warnings"])


def test_gtt_sell_locked_shares_exceed_external_shares_blocks(tmp_path):
    ledger, _ = _ledger(tmp_path)
    big_gtt = _gtt_row("g1", symbol=EXTERNAL, side="SELL", quantity=8)
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((big_gtt,)))
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert "GTT_COMMITMENT_EXCEEDS_EXTERNAL_SHARES" in review["blockers"]
    assert "UNRECORDED_ACTIVE_GTT" in review["blockers"]
    gtt_rec = review["gtt_reconciliation"]
    assert gtt_rec["locked_sell_shares_by_symbol"] == {EXTERNAL: 8}
    assert gtt_rec["external_shares_by_symbol"] == {EXTERNAL: 7}
    assert gtt_rec["rules"][0]["classification"] == "UNRECORDED_ACTIVE"
    assert gtt_rec["rules"][0]["sync_eligible"] is False
    assert "GTT_COMMITMENT_EXCEEDS_EXTERNAL_SHARES" in gtt_rec["blockers"]
    assert "UNRECORDED_ACTIVE_GTT" not in gtt_rec["blockers"]


def test_gtt_locked_single_legs_summed_and_oco_excluded(tmp_path):
    ledger, _ = _ledger(tmp_path)
    rows = (
        _gtt_row("s1", symbol=EXTERNAL, side="SELL", quantity=2),
        _gtt_row("s2", symbol=EXTERNAL, side="SELL", quantity=2),
        _gtt_row("o1", symbol=EXTERNAL, side="SELL", quantity=5, gtt_type="OCO"),
        _gtt_row("o2", symbol=EXTERNAL, side="SELL", quantity=5, gtt_type="OCO"),
    )
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section(rows))
    review = _review_for(ledger, snapshot)
    gtt_rec = review["gtt_reconciliation"]
    assert gtt_rec["locked_sell_shares_by_symbol"] == {EXTERNAL: 4}
    assert "GTT_OCO_COMMITMENT_UNRESOLVED" in review["blockers"]
    assert "GTT_COMMITMENT_EXCEEDS_EXTERNAL_SHARES" not in review["blockers"]
    classifications = {
        rule["rule_id"]: rule["classification"] for rule in gtt_rec["rules"]
    }
    assert classifications == {
        "s1": "UNRECORDED_ACTIVE",
        "s2": "UNRECORDED_ACTIVE",
        "o1": "OCO_OR_LINKED_UNRESOLVED",
        "o2": "OCO_OR_LINKED_UNRESOLVED",
    }


@pytest.mark.parametrize(
    ("price_paise", "expected_price", "expected_gross"),
    [
        (10_000, 10_000, 70_000),
        (None, None, None),
        (0, None, None),
        (-5, None, None),
        ("10000", None, None),
    ],
)
def test_gtt_buy_commitments_and_contingent_cash(
    tmp_path, price_paise, expected_price, expected_gross
):
    ledger, _ = _ledger(tmp_path)
    row = _gtt_row("b1", symbol=HOLDING, side="BUY", quantity=7)
    if price_paise is not None:
        row["price_paise"] = price_paise
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((row,)))
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert "CONTINGENT_CASH" in review["blockers"]
    gtt_rec = review["gtt_reconciliation"]
    assert gtt_rec["buy_gtt_commitments"] == [
        {
            "rule_id": "b1",
            "symbol": HOLDING,
            "quantity": 7,
            "price_paise": expected_price,
            "gross_paise": expected_gross,
        }
    ]
    assert gtt_rec["locked_sell_shares_by_symbol"] == {}
    assert gtt_rec["rules"][0]["classification"] == "UNRECORDED_ACTIVE"


def test_gtt_triggered_status_change_still_requires_child_order_link(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    triggered = _gtt_row("g1", status="TRIGGERED")
    snapshot = _snapshot_for_ledger(
        ledger,
        gtts=_gtts_section((triggered,)),
        orders=_orders_section(()),
    )
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert "GTT_SYNC_REQUIRED" in review["blockers"]
    assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" in review["blockers"]
    rule = review["gtt_reconciliation"]["rules"][0]
    assert rule["classification"] == "STATUS_CHANGE"
    assert rule["sync_eligible"] is True
    assert rule["child_order_id"] is None


def test_reconcile_gtts_without_ledger_returns_empty_blockers_and_exact_keys():
    row = _gtt_row("g1", status="TRIGGERED", gtt_type="OCO")
    snapshot = _snapshot(gtts=_gtts_section((row,)))
    result = readiness._reconcile_gtts(None, snapshot)
    assert set(result) == {
        "gtts_status",
        "pagination_complete",
        "section_readable",
        "broker_active_count",
        "ledger_gtt_count",
        "rules",
        "locked_sell_shares_by_symbol",
        "external_shares_by_symbol",
        "buy_gtt_commitments",
        "blockers",
    }
    assert result["ledger_gtt_count"] == 0
    assert result["external_shares_by_symbol"] == {}
    assert result["blockers"] == []
    assert result["rules"][0]["classification"] == "UNRECORDED_TERMINAL"
    assert result["rules"][0]["child_order_id"] is None
    assert set(result["rules"][0]) == {
        "rule_id",
        "symbol",
        "side",
        "ledger_status",
        "broker_status",
        "quantity",
        "gtt_type",
        "classification",
        "child_order_id",
        "sync_eligible",
    }
    check = readiness.verify_snapshot(snapshot)
    snapshot_check = readiness.verify_snapshot(snapshot, None)
    assert check["status"] == snapshot_check["status"]


def test_reconcile_gtts_is_pure_for_ledger_and_snapshot(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
    )
    before_ledger = copy.deepcopy(ledger)
    before_snapshot = copy.deepcopy(snapshot)
    result = readiness._reconcile_gtts(ledger, snapshot)
    assert result["rules"][0]["classification"] == "STATUS_CHANGE"
    assert ledger == before_ledger
    assert snapshot == before_snapshot


# ---------------------------------------------------------------------------
# 2. TRIGGERED GTT child-order linkage
# ---------------------------------------------------------------------------


def _triggered_child_snapshot(
    ledger, order_rows, *, orders_section=None, gtt_status="TRIGGERED", **gtt_extra
):
    gtt = _gtt_row("g1", status=gtt_status, **gtt_extra)
    orders = (
        orders_section if orders_section is not None else _orders_section(order_rows)
    )
    return _snapshot_for_ledger(ledger, gtts=_gtts_section((gtt,)), orders=orders)


@pytest.mark.parametrize(
    ("disclosed_quantity", "order_quantity"),
    [(None, 7), (3, 3), (3, 7)],
)
def test_triggered_gtt_child_order_unique_match_resolves_quantity(
    tmp_path, disclosed_quantity, order_quantity
):
    gtt = _gtt_row("g1", status="NEW")
    ledger, _ = _gtt_ledger(tmp_path, gtt)
    extra = {}
    if disclosed_quantity is not None:
        extra["disclosed_quantity"] = disclosed_quantity
    child = _order_row(
        "child-1",
        symbol=EXTERNAL,
        side="SELL",
        quantity=order_quantity,
        filled_quantity=order_quantity,
        parent_order_id="g1",
        variety="GTT",
    )
    snapshot = _triggered_child_snapshot(ledger, (child,), **extra)
    review = _review_for(ledger, snapshot)
    assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" not in review["blockers"]
    assert "GTT_SYNC_REQUIRED" in review["blockers"]
    rule = review["gtt_reconciliation"]["rules"][0]
    assert rule["classification"] == "STATUS_CHANGE"
    assert rule["child_order_id"] == "child-1"
    assert review["manual_entry_table"] == []


def test_triggered_gtt_child_fallback_variety_gtt_single_match(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    child = _order_row(
        "child-fallback",
        symbol=EXTERNAL,
        side="SELL",
        quantity=7,
        filled_quantity=7,
        variety="GTT",
    )
    child.pop("parent_order_id", None)
    snapshot = _triggered_child_snapshot(ledger, (child,))
    review = _review_for(ledger, snapshot)
    assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" not in review["blockers"]
    assert (
        review["gtt_reconciliation"]["rules"][0]["child_order_id"] == "child-fallback"
    )


def _blank_child_row():
    row = _order_row(
        "child-1",
        symbol=EXTERNAL,
        side="SELL",
        quantity=7,
        filled_quantity=7,
        parent_order_id="g1",
        variety="GTT",
    )
    row["order_id"] = " "
    return row


def _child_matrix_case_data():
    base = {
        "symbol": EXTERNAL,
        "side": "SELL",
        "quantity": 7,
        "filled_quantity": 7,
        "parent_order_id": "g1",
        "variety": "GTT",
    }
    no_parent = {key: value for key, value in base.items() if key != "parent_order_id"}
    return {
        "zero": ((), None, {}),
        "two_parent": (
            (_order_row("child-1", **base), _order_row("child-2", **base)),
            None,
            {},
        ),
        "two_variety": (
            (
                _order_row("child-1", **no_parent),
                _order_row("child-2", **no_parent),
            ),
            None,
            {},
        ),
        "parent_and_variety": (
            (_order_row("child-1", **base), _order_row("child-2", **no_parent)),
            None,
            {},
        ),
        "qty_mismatch": (
            (
                _order_row(
                    "child-1",
                    **{**base, "quantity": 6, "filled_quantity": 6},
                ),
            ),
            None,
            {},
        ),
        "disclosed_mismatch": (
            (
                _order_row(
                    "child-1",
                    **{**base, "quantity": 2, "filled_quantity": 2},
                ),
            ),
            None,
            {"disclosed_quantity": 3},
        ),
        "orders_failed": (
            (),
            _orders_section((), status="FAILED", limitation="ORDERS_DOWN"),
            {},
        ),
        "orders_truncated": (
            (_order_row("child-1", **base),),
            _orders_section(
                (_order_row("child-1", **base),),
                status="TRUNCATED",
                limitation="ORDERS_TRUNCATED",
            ),
            {},
        ),
        "orders_pagination": (
            (_order_row("child-1", **base),),
            _orders_section(
                (_order_row("child-1", **base),), pagination_complete=False
            ),
            {},
        ),
        "orders_limitation": (
            (_order_row("child-1", **base),),
            _orders_section(
                (_order_row("child-1", **base),), limitation="ORDER_PARTIAL"
            ),
            {},
        ),
        "bse_exchange": (
            (_order_row("child-1", **{**base, "exchange": "BSE"}),),
            None,
            {},
        ),
        "blank_child_id": ((_blank_child_row(),), None, {}),
    }


CHILD_MATRIX_CASE_DATA = _child_matrix_case_data()
CHILD_MATRIX_EXISTING_BLOCKERS = {
    "orders_failed": "SECTION_FAILED_ORDERS",
    "orders_truncated": "SECTION_TRUNCATED_ORDERS",
    "orders_pagination": "PAGINATION_INCOMPLETE_ORDERS",
}


@pytest.mark.parametrize(
    "case",
    [
        "zero",
        "two_parent",
        "two_variety",
        "parent_and_variety",
        "qty_mismatch",
        "disclosed_mismatch",
        "orders_failed",
        "orders_truncated",
        "orders_pagination",
        "orders_limitation",
        "bse_exchange",
        "blank_child_id",
    ],
)
def test_triggered_gtt_child_order_unresolved_matrix(tmp_path, case):
    ledger, _ = _gtt_ledger(tmp_path)
    order_rows, orders_section, gtt_extra = CHILD_MATRIX_CASE_DATA[case]
    snapshot = _triggered_child_snapshot(
        ledger,
        order_rows,
        orders_section=orders_section,
        **gtt_extra,
    )
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" in review["blockers"]
    assert review["manual_entry_table"] == []
    rule = review["gtt_reconciliation"]["rules"][0]
    assert rule["child_order_id"] is None
    expected_existing = CHILD_MATRIX_EXISTING_BLOCKERS.get(case)
    if expected_existing is not None:
        assert expected_existing in review["blockers"]


def test_gtt_triggered_child_resolved_and_status_synced_review_verified(tmp_path):
    ledger, path = _gtt_ledger(tmp_path)
    os.chmod(tmp_path, 0o700)
    triggered = _gtt_row("g1", status="TRIGGERED")
    child = _order_row(
        "child-1",
        symbol=EXTERNAL,
        side="SELL",
        quantity=7,
        filled_quantity=7,
        parent_order_id="g1",
        variety="GTT",
    )
    snapshot = _snapshot_for_ledger(
        ledger,
        gtts=_gtts_section((triggered,)),
        orders=_orders_section((child,)),
    )
    before = _review_for(ledger, snapshot)
    assert "GTT_SYNC_REQUIRED" in before["blockers"]
    applied = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-trigger",
        request_time=REQUEST_TIME,
    )
    assert applied == {"status": "EXTERNAL_GTT_SYNC_APPLIED", "applied_count": 1}
    readiness.save_ledger(path, ledger)
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "VERIFIED_REVIEW", review["blockers"]
    assert "GTT_SYNC_REQUIRED" not in review["blockers"]
    assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" not in review["blockers"]
    rule = review["gtt_reconciliation"]["rules"][0]
    assert rule["classification"] == "MATCHED"
    assert rule["ledger_status"] == "TRIGGERED"
    assert rule["child_order_id"] == "child-1"
    assert review["unresolved_activity"]["unresolved_gtt_count"] == 0


# ---------------------------------------------------------------------------
# 3. GTT sync, event replay, tamper rejection and CAS (R4P-06B)
# ---------------------------------------------------------------------------


def _event_variant(op, field=None, value=None):
    event = _make_gtt_event()
    if op == "drop_top":
        event.pop(field)
    elif op in {"extra_top", "set_top"}:
        event[field] = value
    elif op == "drop_gtt":
        event["gtt"].pop(field)
    elif op in {"extra_gtt", "set_gtt"}:
        event["gtt"][field] = value
    elif op == "digest_mismatch":
        event["digest"] = "0" * 64
    return event


def test_sync_external_gtts_status_sync_applies_event_schema_and_preserves_state(
    tmp_path,
):
    opening_gtt = _gtt_row(
        "g1",
        created_at="2026-12-16T10:00:00+05:30",
        gtt_type="SINGLE",
    )
    ledger, _ = _gtt_ledger(tmp_path, opening_gtt)
    before = copy.deepcopy(ledger)
    snapshot = _snapshot_for_ledger(
        ledger,
        gtts=_gtts_section(
            (
                _gtt_row(
                    "g1",
                    status="CANCELLED",
                    created_at="2026-12-16T10:00:00+05:30",
                    gtt_type="SINGLE",
                ),
            )
        ),
    )
    result = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="  receipt-1  ",
        request_time=REQUEST_TIME,
    )
    assert result == {
        "status": "EXTERNAL_GTT_SYNC_APPLIED",
        "applied_count": 1,
    }
    assert ledger["revision"] == int(before["revision"]) + 1
    assert ledger["external_gtts"][0]["status"] == "CANCELLED"
    assert ledger["external_gtts"][0]["created_at"] == "2026-12-16T10:00:00+05:30"
    assert len(ledger["external_gtt_events"]) == 1
    event = ledger["external_gtt_events"][0]
    assert set(event) == GTT_EVENT_KEYS
    assert set(event["gtt"]) == GTT_KEYS
    assert event["rule_id"] == "g1"
    assert event["kind"] == "STATUS_SYNC"
    assert event["observed_at"] == snapshot.observed_at.isoformat()
    assert event["snapshot_digest"] == snapshot.digest()
    assert event["source_receipt"] == "receipt-1"
    assert event["gtt"] == {
        "rule_id": "g1",
        "symbol": EXTERNAL,
        "side": "SELL",
        "quantity": 7,
        "status": "CANCELLED",
        "managed_by": "EXTERNAL",
    }
    core = {
        key: value for key, value in event.items() if key not in {"digest", "event_id"}
    }
    core_digest = readiness.canonical_digest(core)
    assert event["event_id"] == f"gtt-evt:{core_digest}"
    assert event["event_id"].strip()
    assert event["digest"] == readiness.canonical_digest(
        {key: value for key, value in event.items() if key != "digest"}
    )
    assert event["digest"] == readiness.canonical_digest(
        {**core, "event_id": event["event_id"]}
    )
    assert ledger["strategy_lots"] == before["strategy_lots"]
    assert ledger["allocations"] == before["allocations"]
    assert ledger["external_holdings"] == before["external_holdings"]
    assert ledger["orders"] == before["orders"]
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"


def test_sync_external_gtts_retry_duplicate_wrapper_preserves_file_and_revision(
    tmp_path, monkeypatch
):
    ledger, path = _gtt_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
    )
    calls = []
    save_calls = []
    real_save = readiness.save_ledger

    def spy_save(file_path, ledger_value, **kwargs):
        save_calls.append((Path(file_path), kwargs.get("expected_digest")))
        return real_save(file_path, ledger_value, **kwargs)

    monkeypatch.setattr(readiness, "save_ledger", spy_save)

    def reader(root, observed_at, expected_account_id):
        calls.append((root, observed_at, expected_account_id))
        return snapshot

    first = readiness.reconcile_and_save_gtt_sync(
        tmp_path,
        ledger_path=path,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
        snapshot_reader=reader,
    )
    assert first == {"status": "EXTERNAL_GTT_SYNC_APPLIED", "applied_count": 1}
    assert calls and calls[0][0] == tmp_path
    assert calls[0][1] == REQUEST_TIME
    assert calls[0][2] == "synthetic-account"
    assert len(save_calls) == 1
    assert path.stat().st_mode & 0o777 == 0o600
    loaded = readiness.load_ledger(path)
    assert loaded["external_gtts"][0]["status"] == "CANCELLED"
    assert len(loaded["external_gtt_events"]) == 1
    assert loaded["revision"] == int(ledger["revision"]) + 1
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"
    revision = loaded["revision"]
    raw_bytes = path.read_bytes()
    retry = readiness.reconcile_and_save_gtt_sync(
        tmp_path,
        ledger_path=path,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
        snapshot_reader=reader,
    )
    assert retry == {
        "status": "GTT_SYNC_NO_CHANGES",
        "applied_count": 0,
    }
    assert len(save_calls) == 1
    assert readiness.load_ledger(path) == loaded
    assert readiness.load_ledger(path)["revision"] == revision
    assert path.read_bytes() == raw_bytes


def test_sync_external_gtts_noop_never_adds_external_gtt_events_key(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((_gtt_row("g1", status="NEW"),))
    )
    result = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
    )
    assert result == {
        "status": "GTT_SYNC_NO_CHANGES",
        "applied_count": 0,
    }
    assert "external_gtt_events" not in ledger
    assert ledger == before


def test_sync_external_gtts_different_receipt_after_cancelled_is_noop(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
    )
    readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
    )
    before = copy.deepcopy(ledger)
    result = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-2",
        request_time=REQUEST_TIME,
    )
    assert result == {
        "status": "GTT_SYNC_NO_CHANGES",
        "applied_count": 0,
    }
    assert ledger == before


def test_sync_external_gtts_register_external_on_shared_and_review_clears(tmp_path):
    ledger, path = _ledger(tmp_path)
    new_row = _gtt_row("r2", symbol=EXTERNAL, side="SELL", status="NEW", quantity=1)
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((new_row,)))
    before_review = _review_for(ledger, snapshot)
    assert "UNRECORDED_ACTIVE_GTT" in before_review["blockers"]
    result = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-register",
        request_time=REQUEST_TIME,
    )
    assert result == {
        "status": "EXTERNAL_GTT_SYNC_APPLIED",
        "applied_count": 1,
    }
    assert ledger["external_gtts"] == [
        {
            "rule_id": "r2",
            "symbol": EXTERNAL,
            "side": "SELL",
            "quantity": 1,
            "status": "NEW",
            "managed_by": "EXTERNAL",
        }
    ]
    event = ledger["external_gtt_events"][0]
    assert event["kind"] == "REGISTER_EXTERNAL"
    assert set(event["gtt"]) == GTT_KEYS
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    readiness.save_ledger(path, ledger)
    loaded = readiness.load_ledger(path)
    after_review = _review_for(loaded, snapshot)
    assert after_review["assessment_status"] == "VERIFIED_REVIEW"
    assert "UNRECORDED_ACTIVE_GTT" not in after_review["blockers"]
    rule = after_review["gtt_reconciliation"]["rules"][0]
    assert rule["classification"] == "MATCHED"
    assert rule["ledger_status"] == "NEW"
    assert after_review["gtt_reconciliation"]["blockers"] == []


def _dedicated_ledger(tmp_path):
    holdings = readiness.SectionRead(
        status="OK",
        rows=(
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
        ),
    )
    return _initialize_from_snapshot(
        tmp_path,
        _snapshot(holdings=holdings),
        external=[],
        account_mode="DEDICATED",
    )


def test_sync_external_gtts_dedicated_skips_new_registration_and_rejects_explicit(
    tmp_path,
):
    ledger, _ = _dedicated_ledger(tmp_path)
    new_row = _gtt_row("r9", symbol=OFF_LIST, side="SELL", status="NEW", quantity=1)
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((new_row,)))
    before = copy.deepcopy(ledger)
    skipped = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
    )
    assert skipped == {
        "status": "GTT_SYNC_NO_CHANGES",
        "applied_count": 0,
    }
    assert ledger == before
    code = _has_blocked_error(
        readiness.sync_external_gtts,
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
        rule_ids=["r9"],
    )
    assert code == "EXTERNAL_GTT_ON_DEDICATED_ACCOUNT"
    assert ledger == before


@pytest.mark.parametrize("receipt", ["", "   ", None, 123])
def test_sync_external_gtts_rejects_blank_or_non_string_receipt(tmp_path, receipt):
    ledger, _ = _gtt_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
    )
    code = _has_blocked_error(
        readiness.sync_external_gtts,
        ledger,
        snapshot,
        source_receipt=receipt,
        request_time=REQUEST_TIME,
    )
    assert code == "GTT_SYNC_EVIDENCE_INVALID"
    assert ledger == before


def _sync_gtt_scope_case_data(row):
    return {
        "confirmed_empty": (
            {"gtts": _gtts_section((), status="CONFIRMED_EMPTY")},
            REQUEST_TIME,
        ),
        "failed": (
            {"gtts": _gtts_section((), status="FAILED", limitation="GTT_DOWN")},
            REQUEST_TIME,
        ),
        "truncated": (
            {
                "gtts": _gtts_section(
                    (row,), status="TRUNCATED", limitation="GTT_TRUNCATED"
                )
            },
            REQUEST_TIME,
        ),
        "pagination": (
            {"gtts": _gtts_section((row,), pagination_complete=False)},
            REQUEST_TIME,
        ),
        "limitation": (
            {"gtts": _gtts_section((row,), limitation="GTT_PARTIAL")},
            REQUEST_TIME,
        ),
        "limitations": (
            {"gtts": _gtts_section((row,), limitations=("GTT_LIMIT",))},
            REQUEST_TIME,
        ),
        "non_mapping_row": (
            {"gtts": _gtts_section(("bad-row",))},
            REQUEST_TIME,
        ),
        "future_observed": (
            {"observed_at": REQUEST_TIME + timedelta(hours=1)},
            REQUEST_TIME,
        ),
        "stale_day": (
            {"observed_at": datetime(2026, 12, 17, 15, 45, tzinfo=IST)},
            REQUEST_TIME,
        ),
        "naive_observed": (
            {"observed_at": datetime(2026, 12, 18, 15, 45)},
            REQUEST_TIME,
        ),
        "returned_account": (
            {"returned_account_ids": ("other-account",)},
            REQUEST_TIME,
        ),
        "wrong_account": (
            {"account_id": "other-account"},
            REQUEST_TIME,
        ),
        "naive_request": (
            {"gtts": _gtts_section((row,))},
            datetime(2026, 12, 18, 16, 0),
        ),
    }


@pytest.mark.parametrize(
    ("case", "expected_code"),
    [
        ("confirmed_empty", "GTT_SYNC_SNAPSHOT_INVALID"),
        ("failed", "GTT_SYNC_SNAPSHOT_INVALID"),
        ("truncated", "GTT_SYNC_SNAPSHOT_INVALID"),
        ("pagination", "GTT_SYNC_SNAPSHOT_INVALID"),
        ("limitation", "GTT_SYNC_SNAPSHOT_INVALID"),
        ("limitations", "GTT_SYNC_SNAPSHOT_INVALID"),
        ("non_mapping_row", "GTT_SYNC_SNAPSHOT_INVALID"),
        ("future_observed", "GTT_SYNC_SNAPSHOT_INVALID"),
        ("stale_day", "GTT_SYNC_SNAPSHOT_INVALID"),
        ("naive_observed", "GTT_SYNC_SNAPSHOT_INVALID"),
        ("returned_account", "GTT_SYNC_ACCOUNT_MISMATCH"),
        ("wrong_account", "GTT_SYNC_ACCOUNT_MISMATCH"),
        ("naive_request", "INVALID_TIMESTAMP"),
    ],
)
def test_sync_external_gtts_snapshot_scope_rejections(tmp_path, case, expected_code):
    ledger, _ = _gtt_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    row = _gtt_row("g1", status="CANCELLED")
    case_data = _sync_gtt_scope_case_data(row)
    if case not in case_data:
        kwargs, request_time = {"gtts": _gtts_section((row,))}, REQUEST_TIME
    else:
        kwargs, request_time = case_data[case]
    snapshot = _snapshot_for_ledger(ledger, **kwargs)
    code = _has_blocked_error(
        readiness.sync_external_gtts,
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=request_time,
    )
    assert code == expected_code
    assert ledger == before


def test_sync_external_gtts_time_regression_and_equal_timestamp(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    snapshot_cancelled = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
    )
    readiness.sync_external_gtts(
        ledger,
        snapshot_cancelled,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
    )
    before = copy.deepcopy(ledger)
    earlier = _snapshot_for_ledger(
        ledger,
        observed_at=datetime(2026, 12, 18, 15, 40, tzinfo=IST),
        gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),)),
    )
    code = _has_blocked_error(
        readiness.sync_external_gtts,
        ledger,
        earlier,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
    )
    assert code == "GTT_SYNC_TIME_REGRESSION"
    assert ledger == before
    corrupted = copy.deepcopy(ledger)
    corrupted["external_gtt_events"][-1]["observed_at"] = "not-a-time"
    code = _has_blocked_error(
        readiness.sync_external_gtts,
        corrupted,
        snapshot_cancelled,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
    )
    assert code == "GTT_SYNC_TIME_REGRESSION"
    equal_snapshot = _snapshot_for_ledger(
        ledger,
        gtts=_gtts_section(
            (
                _gtt_row("g1", status="CANCELLED"),
                _gtt_row("r3", symbol=EXTERNAL, side="SELL", status="NEW", quantity=1),
            )
        ),
    )
    result = readiness.sync_external_gtts(
        ledger,
        equal_snapshot,
        source_receipt="receipt-equal",
        request_time=REQUEST_TIME,
    )
    assert result == {
        "status": "EXTERNAL_GTT_SYNC_APPLIED",
        "applied_count": 1,
    }
    assert [row["rule_id"] for row in ledger["external_gtt_events"]] == ["g1", "r3"]
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"


@pytest.mark.parametrize(
    ("rule_ids", "expected_code"),
    [
        ("g1", "GTT_SYNC_RULE_INVALID"),
        ([" "], "GTT_SYNC_RULE_INVALID"),
        (["g1", ""], "GTT_SYNC_RULE_INVALID"),
        ([123], "GTT_SYNC_RULE_INVALID"),
        ([" g1"], "GTT_SYNC_RULE_INVALID"),
        (["g1 "], "GTT_SYNC_RULE_INVALID"),
        (["missing"], "GTT_RULE_NOT_FOUND"),
    ],
)
def test_sync_external_gtts_rule_ids_validation(tmp_path, rule_ids, expected_code):
    ledger, _ = _gtt_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
    )
    code = _has_blocked_error(
        readiness.sync_external_gtts,
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
        rule_ids=rule_ids,
    )
    assert code == expected_code
    assert ledger == before


def test_sync_external_gtts_rule_ids_filter_ordering_and_duplicate_skip(tmp_path):
    rows = (
        _gtt_row("g1", symbol=EXTERNAL, side="SELL", quantity=6),
        _gtt_row("g2", symbol=EXTERNAL, side="SELL", quantity=1),
    )
    ledger, _ = _initialize_from_snapshot(tmp_path, _snapshot(gtts=_gtts_section(rows)))
    snapshot = _snapshot_for_ledger(
        ledger,
        gtts=_gtts_section(
            (
                _gtt_row(
                    "g1", symbol=EXTERNAL, side="SELL", status="CANCELLED", quantity=6
                ),
                _gtt_row(
                    "g2", symbol=EXTERNAL, side="SELL", status="EXPIRED", quantity=1
                ),
                _gtt_row("r3", symbol=EXTERNAL, side="SELL", status="NEW", quantity=1),
            )
        ),
    )
    filtered = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
        rule_ids=("g1",),
    )
    assert filtered == {
        "status": "EXTERNAL_GTT_SYNC_APPLIED",
        "applied_count": 1,
    }
    assert [row["rule_id"] for row in ledger["external_gtt_events"]] == ["g1"]
    assert ledger["external_gtts"][0]["rule_id"] == "g1"
    second = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
        rule_ids=["g1", "g2", "r3"],
    )
    assert second == {
        "status": "EXTERNAL_GTT_SYNC_APPLIED",
        "applied_count": 2,
    }
    assert [row["rule_id"] for row in ledger["external_gtt_events"]] == [
        "g1",
        "g2",
        "r3",
    ]
    assert [row["kind"] for row in ledger["external_gtt_events"]] == [
        "STATUS_SYNC",
        "STATUS_SYNC",
        "REGISTER_EXTERNAL",
    ]
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"


def test_sync_external_gtts_full_batch_deterministic_order(tmp_path):
    rows = (
        _gtt_row("g2", symbol=EXTERNAL, side="SELL", quantity=2),
        _gtt_row("g1", symbol=EXTERNAL, side="SELL", quantity=5),
    )
    ledger, _ = _initialize_from_snapshot(tmp_path, _snapshot(gtts=_gtts_section(rows)))
    snapshot = _snapshot_for_ledger(
        ledger,
        gtts=_gtts_section(
            (
                _gtt_row(
                    "g2", symbol=EXTERNAL, side="SELL", status="EXPIRED", quantity=2
                ),
                _gtt_row(
                    "g1", symbol=EXTERNAL, side="SELL", status="CANCELLED", quantity=5
                ),
                _gtt_row("r4", symbol=EXTERNAL, side="SELL", status="NEW", quantity=1),
            )
        ),
    )
    result = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-batch",
        request_time=REQUEST_TIME,
        rule_ids=["r4", "g2", "g1"],
    )
    assert result == {"status": "EXTERNAL_GTT_SYNC_APPLIED", "applied_count": 3}
    assert [row["rule_id"] for row in ledger["external_gtt_events"]] == [
        "g1",
        "g2",
        "r4",
    ]
    assert [row["kind"] for row in ledger["external_gtt_events"]] == [
        "STATUS_SYNC",
        "STATUS_SYNC",
        "REGISTER_EXTERNAL",
    ]
    for event in ledger["external_gtt_events"]:
        assert isinstance(event["event_id"], str) and event["event_id"].strip()
        assert event["digest"] == readiness.canonical_digest(
            {key: value for key, value in event.items() if key != "digest"}
        )
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"


def test_sync_external_gtts_empty_rule_ids_filter_is_noop(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
    )
    result = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
        rule_ids=[],
    )
    assert result == {
        "status": "GTT_SYNC_NO_CHANGES",
        "applied_count": 0,
    }
    assert ledger == before


def test_sync_external_gtts_wrapper_cas_race_preserves_newer_file(tmp_path):
    ledger, path = _gtt_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
    )
    racing_bytes = {}

    def racing_reader(root, observed_at, account_id):
        concurrent = readiness.load_ledger(path)
        concurrent["revision"] = int(concurrent["revision"]) + 7
        readiness.save_ledger(path, concurrent)
        racing_bytes["value"] = path.read_bytes()
        return snapshot

    code = _has_blocked_error(
        readiness.reconcile_and_save_gtt_sync,
        tmp_path,
        ledger_path=path,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
        snapshot_reader=racing_reader,
    )
    assert code == "LEDGER_CONCURRENT_MODIFICATION"
    assert path.read_bytes() == racing_bytes["value"]
    concurrent_loaded = readiness.load_ledger(path)
    assert concurrent_loaded["revision"] == 7
    assert concurrent_loaded["external_gtts"][0]["status"] == "NEW"
    retry = readiness.reconcile_and_save_gtt_sync(
        tmp_path,
        ledger_path=path,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
        snapshot_reader=lambda root, observed_at, account_id: snapshot,
    )
    assert retry == {"status": "EXTERNAL_GTT_SYNC_APPLIED", "applied_count": 1}
    final = readiness.load_ledger(path)
    assert final["revision"] == 8
    assert final["external_gtts"][0]["status"] == "CANCELLED"
    assert readiness.replay_ledger(final)["status"] == "REPLAY_MATCH"


def test_apply_external_gtt_event_purity_status_and_register():
    original = [
        {
            "rule_id": "g1",
            "symbol": EXTERNAL,
            "side": "SELL",
            "quantity": 7,
            "status": "NEW",
            "managed_by": "EXTERNAL",
            "extra_field": "preserved",
        }
    ]
    before = copy.deepcopy(original)
    sync_event = _make_gtt_event(
        rule_id="g1", kind="STATUS_SYNC", gtt=_gtt_6key("g1", "CANCELLED")
    )
    updated = readiness._apply_external_gtt_event(original, sync_event)
    assert original == before
    assert updated == [
        {
            **before[0],
            "status": "CANCELLED",
        }
    ]
    assert updated[0] is not original[0]
    register_gtt = _gtt_6key("r2", "NEW", quantity=1)
    register_event = _make_gtt_event(
        rule_id="r2", kind="REGISTER_EXTERNAL", gtt=register_gtt
    )
    after_register = readiness._apply_external_gtt_event(updated, register_event)
    assert updated == [{**before[0], "status": "CANCELLED"}]
    assert after_register == [
        {**before[0], "status": "CANCELLED"},
        register_gtt,
    ]
    assert after_register[-1] is not register_gtt


EVENT_VARIANT_CASES = [
    ("drop_top", "event_id", None, "EXTERNAL_GTT_EVENT_INVALID"),
    ("extra_top", "extra", 1, "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "event_id", " ", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "event_id", " id ", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "event_id", 123, "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "rule_id", " ", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "rule_id", " g1 ", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "rule_id", 123, "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "kind", "OTHER", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "observed_at", "not-a-time", "EXTERNAL_GTT_EVENT_INVALID"),
    (
        "set_top",
        "observed_at",
        "2026-12-18T15:45:00",
        "EXTERNAL_GTT_EVENT_INVALID",
    ),
    ("set_top", "observed_at", 123, "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "snapshot_digest", "abc", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "snapshot_digest", "A" * 64, "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "snapshot_digest", 123, "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "source_receipt", "", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "source_receipt", "   ", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "source_receipt", None, "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "gtt", [], "EXTERNAL_GTT_EVENT_INVALID"),
    ("drop_gtt", "managed_by", None, "EXTERNAL_GTT_EVENT_INVALID"),
    ("extra_gtt", "extra", 1, "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_gtt", "rule_id", "other", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_gtt", "managed_by", "STRATEGY", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_gtt", "symbol", "", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_gtt", "side", "sell", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_gtt", "side", "HOLD", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_gtt", "quantity", 0, "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_gtt", "quantity", -1, "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_gtt", "quantity", "7", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_gtt", "quantity", True, "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_gtt", "status", "OPEN", "EXTERNAL_GTT_EVENT_INVALID"),
    ("set_top", "digest", "nothex", "EXTERNAL_GTT_EVENT_INVALID"),
    ("digest_mismatch", None, None, "EXTERNAL_GTT_EVENT_DIGEST_MISMATCH"),
]


@pytest.mark.parametrize(("op", "field", "value", "expected"), EVENT_VARIANT_CASES)
def test_apply_external_gtt_event_validation_errors(op, field, value, expected):
    event = _event_variant(op, field, value)
    code = _has_blocked_error(
        readiness._apply_external_gtt_event,
        [
            {
                "rule_id": "g1",
                "symbol": EXTERNAL,
                "side": "SELL",
                "quantity": 7,
                "status": "NEW",
                "managed_by": "EXTERNAL",
            }
        ],
        event,
    )
    assert code == expected


@pytest.mark.parametrize(
    "gtts_value",
    [
        [{"symbol": EXTERNAL}],
        [123],
        [{"rule_id": 123}],
        "not-a-sequence",
        None,
        {"rule_id": "g1"},
    ],
)
def test_apply_external_gtt_event_rejects_invalid_gtts_input(gtts_value):
    event = _make_gtt_event()
    code = _has_blocked_error(readiness._apply_external_gtt_event, gtts_value, event)
    assert code == "EXTERNAL_GTT_EVENT_INVALID"


def test_apply_external_gtt_event_rejects_non_mapping_event():
    code = _has_blocked_error(
        readiness._apply_external_gtt_event, [], ["not", "mapping"]
    )
    assert code == "EXTERNAL_GTT_EVENT_INVALID"


def test_apply_external_gtt_event_accepts_full_event_digest_form():
    event = _make_gtt_event()
    event["event_id"] = "manual-evt-1"
    without_digest = {key: value for key, value in event.items() if key != "digest"}
    event["digest"] = readiness.canonical_digest(without_digest)
    gtts = [
        {
            "rule_id": "g1",
            "symbol": EXTERNAL,
            "side": "SELL",
            "quantity": 7,
            "status": "NEW",
            "managed_by": "EXTERNAL",
        }
    ]
    updated = readiness._apply_external_gtt_event(gtts, event)
    assert updated[0]["status"] == "CANCELLED"


@pytest.mark.parametrize(
    ("case", "expected_code"),
    [
        ("unknown_rule", "EXTERNAL_GTT_UNKNOWN_RULE"),
        ("terminal_resurrection", "EXTERNAL_GTT_TERMINAL_RESURRECTION"),
        ("commitment_symbol", "EXTERNAL_GTT_COMMITMENT_MISMATCH"),
        ("commitment_side", "EXTERNAL_GTT_COMMITMENT_MISMATCH"),
        ("commitment_quantity", "EXTERNAL_GTT_COMMITMENT_MISMATCH"),
        ("already_registered", "EXTERNAL_GTT_ALREADY_REGISTERED"),
    ],
)
def test_apply_external_gtt_event_semantic_rejections(tmp_path, case, expected_code):
    if case == "unknown_rule":
        ledger, _ = _gtt_ledger(tmp_path)
        event = _make_gtt_event(
            rule_id="g9",
            kind="STATUS_SYNC",
            gtt=_gtt_6key("g9", "CANCELLED"),
        )
    elif case == "terminal_resurrection":
        ledger, _ = _gtt_ledger(tmp_path, _gtt_row("g1", status="CANCELLED"))
        event = _make_gtt_event(
            rule_id="g1",
            kind="STATUS_SYNC",
            gtt=_gtt_6key("g1", "NEW"),
        )
    elif case == "already_registered":
        ledger, _ = _gtt_ledger(tmp_path)
        event = _make_gtt_event(
            rule_id="g1",
            kind="REGISTER_EXTERNAL",
            gtt=_gtt_6key("g1", "NEW"),
        )
    else:
        ledger, _ = _gtt_ledger(tmp_path)
        gtt = _gtt_6key("g1", "CANCELLED")
        if case == "commitment_symbol":
            gtt["symbol"] = HOLDING
        elif case == "commitment_side":
            gtt["side"] = "BUY"
        else:
            gtt["quantity"] = 6
        event = _make_gtt_event(rule_id="g1", kind="STATUS_SYNC", gtt=gtt)
    code = _has_blocked_error(
        readiness._apply_external_gtt_event,
        ledger["external_gtts"],
        event,
    )
    assert code == expected_code


def test_replay_ledger_accepts_valid_event_sourced_gtt_state(tmp_path):
    ledger, _, _ = _ledger_with_cancelled_event(tmp_path)
    replay = readiness.replay_ledger(ledger)
    assert replay["status"] == "REPLAY_MATCH", replay["differences"]
    assert replay["differences"] == []


def test_replay_ledger_accepts_valid_event_sourced_gtt_without_new_key_legacy(
    tmp_path,
):
    ledger, _ = _gtt_ledger(tmp_path)
    assert "external_gtt_events" not in ledger
    replay = readiness.replay_ledger(ledger)
    assert replay["status"] == "REPLAY_MATCH"
    assert replay["differences"] == []
    copied = copy.deepcopy(ledger)
    copied["external_gtt_events"] = []
    assert readiness.replay_ledger(copied)["status"] == "REPLAY_MATCH"


def test_replay_ledger_tampered_external_gtts_without_event_mismatch(tmp_path):
    ledger, _, _ = _ledger_with_cancelled_event(tmp_path)
    ledger["external_gtts"][0]["status"] = "NEW"
    replay = readiness.replay_ledger(ledger)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "external_gtts" in replay["differences"]


def test_replay_ledger_tampered_event_gtt_status_digest_mismatch(tmp_path):
    ledger, _, _ = _ledger_with_cancelled_event(tmp_path)
    ledger["external_gtt_events"][0]["gtt"]["status"] = "EXPIRED"
    replay = readiness.replay_ledger(ledger)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "external_gtt_event_digest" in replay["differences"]


def test_replay_ledger_duplicate_event_id_difference(tmp_path):
    ledger, _, event = _ledger_with_cancelled_event(tmp_path)
    ledger["external_gtt_events"].append(copy.deepcopy(event))
    replay = readiness.replay_ledger(ledger)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert replay["differences"] == ["external_gtt_event_duplicate"]


def test_replay_ledger_out_of_order_observed_at_difference(tmp_path):
    ledger, _, event = _ledger_with_cancelled_event(tmp_path)
    register_gtt = _gtt_6key("g2", "NEW", quantity=1)
    earlier_event = _make_gtt_event(
        rule_id="g2",
        kind="REGISTER_EXTERNAL",
        observed_at="2026-12-18T14:00:00+05:30",
        snapshot_digest="c" * 64,
        source_receipt="receipt-2",
        gtt=register_gtt,
    )
    assert event["observed_at"] == "2026-12-18T15:45:00+05:30"
    ledger["external_gtt_events"].append(earlier_event)
    replay = readiness.replay_ledger(ledger)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert replay["differences"] == ["external_gtt_event_order"]


@pytest.mark.parametrize(
    ("case", "expected_difference"),
    [
        ("unknown_rule", "external_gtt_unknown_rule"),
        ("commitment_mismatch", "external_gtt_commitment_mismatch"),
        ("already_registered", "external_gtt_already_registered"),
        ("non_mapping_event", "external_gtt_event_invalid"),
        ("bad_observed_at", "external_gtt_event_invalid"),
    ],
)
def test_replay_ledger_event_difference_codes(tmp_path, case, expected_difference):
    ledger, _ = _gtt_ledger(tmp_path)
    if case == "unknown_rule":
        event = _make_gtt_event(
            rule_id="g9",
            kind="STATUS_SYNC",
            observed_at="2026-12-18T15:45:00+05:30",
            gtt=_gtt_6key("g9", "CANCELLED"),
        )
        ledger["external_gtt_events"] = [event]
    elif case == "commitment_mismatch":
        event = _make_gtt_event(
            rule_id="g1",
            kind="STATUS_SYNC",
            observed_at="2026-12-18T15:45:00+05:30",
            gtt=_gtt_6key("g1", "CANCELLED", quantity=6),
        )
        ledger["external_gtt_events"] = [event]
    elif case == "already_registered":
        event = _make_gtt_event(
            rule_id="g1",
            kind="REGISTER_EXTERNAL",
            observed_at="2026-12-18T15:45:00+05:30",
            gtt=_gtt_6key("g1", "NEW"),
        )
        ledger["external_gtt_events"] = [event]
    elif case == "non_mapping_event":
        ledger["external_gtt_events"] = ["bad"]
    else:
        event = {
            "event_id": "e1",
            "rule_id": "g1",
            "kind": "STATUS_SYNC",
            "observed_at": "not-a-time",
            "snapshot_digest": "b" * 64,
            "source_receipt": "receipt-1",
            "gtt": _gtt_6key("g1", "CANCELLED"),
            "digest": "0" * 64,
        }
        ledger["external_gtt_events"] = [event]
    replay = readiness.replay_ledger(ledger)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert expected_difference in replay["differences"]


def test_replay_ledger_terminal_resurrection_difference(tmp_path):
    ledger, _, _ = _ledger_with_cancelled_event(tmp_path)
    resurrection = _make_gtt_event(
        rule_id="g1",
        kind="STATUS_SYNC",
        observed_at="2026-12-18T16:30:00+05:30",
        snapshot_digest="d" * 64,
        source_receipt="receipt-resurrect",
        gtt=_gtt_6key("g1", "NEW"),
    )
    ledger["external_gtt_events"].append(resurrection)
    replay = readiness.replay_ledger(ledger)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "external_gtt_terminal_resurrection" in replay["differences"]


@pytest.mark.parametrize("invalid_events", [None, {}, "bad"])
def test_ledger_validate_and_replay_reject_non_list_external_gtt_events(
    tmp_path, invalid_events
):
    ledger, _ = _gtt_ledger(tmp_path)
    ledger["external_gtt_events"] = invalid_events
    code = _has_blocked_error(readiness._ledger_validate, ledger)
    assert code == "LEDGER_EXTERNAL_GTT_EVENTS_INVALID"
    replay = readiness.replay_ledger(ledger)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "external_gtt_events_invalid" in replay["differences"]


def test_load_ledger_refuses_tampered_gtt_file_and_accepts_valid_event_ledger(
    tmp_path,
):
    valid_ledger, path, _ = _ledger_with_cancelled_event(tmp_path)
    raw_path = tmp_path / "raw-valid.json"
    raw_path.write_text(json.dumps(valid_ledger))
    os.chmod(raw_path, 0o600)
    loaded = readiness.load_ledger(raw_path)
    assert loaded == valid_ledger
    tampered = copy.deepcopy(valid_ledger)
    tampered["external_gtts"][0]["status"] = "NEW"
    raw_path.write_text(json.dumps(tampered))
    os.chmod(raw_path, 0o600)
    code = _has_blocked_error(readiness.load_ledger, raw_path)
    assert code == "LEDGER_REPLAY_MISMATCH"
    assert path.exists()


# ---------------------------------------------------------------------------
# 4. Pending real manual strategy orders and verify_snapshot refinement
#    (R4P-06C)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("broker_status", "filled", "quantity", "expected"),
    [
        ("COMPLETE", 5, 5, "FILLED"),
        ("COMPLETE", 4, 5, None),
        ("FILLED", 5, 5, "FILLED"),
        ("FILLED", 4, 5, None),
        ("CANCELLED", 0, 5, "CANCELLED"),
        ("CANCELLED", 2, 5, "CANCELLED"),
        ("CANCELED", 2, 5, "CANCELLED"),
        ("REJECTED", 0, 5, "REJECTED"),
        ("REJECTED", 1, 5, None),
        ("EXPIRED", 2, 5, "EXPIRED"),
        ("ACKNOWLEDGED", 0, 5, "ACKNOWLEDGED"),
        ("ACKNOWLEDGED", 2, 5, "PARTIALLY_FILLED"),
        ("OPEN", 0, 5, "ACKNOWLEDGED"),
        ("OPEN", 2, 5, "PARTIALLY_FILLED"),
        ("PENDING", 0, 5, "ACKNOWLEDGED"),
        ("MODIFY_PENDING", 1, 5, "PARTIALLY_FILLED"),
        ("CANCEL_PENDING", 0, 5, "ACKNOWLEDGED"),
        ("MODIFY_REQ_RECEIVED", 0, 5, "ACKNOWLEDGED"),
        ("CANCEL_REQ_RECEIVED", 1, 5, "PARTIALLY_FILLED"),
        ("AMO_REQ_RECEIVED", 2, 5, "PARTIALLY_FILLED"),
        ("WEIRD", 2, 5, None),
        ("", 0, 5, None),
        ("PARTIALLY_FILLED", 2, 5, None),
        ("complete", 5, 5, None),
    ],
)
def test_map_broker_order_status_matrix(broker_status, filled, quantity, expected):
    assert (
        readiness._map_broker_order_status(broker_status, filled, quantity) == expected
    )


def _partial_cancelled_snapshot(ledger, *, pending_quantity=3, filled_quantity=2):
    row = _order_row(
        "mo-1",
        symbol="TCS",
        side="BUY",
        status="CANCELLED",
        quantity=5,
        filled_quantity=filled_quantity,
        pending_quantity=pending_quantity,
        price_paise=10_000,
    )
    return _snapshot_for_ledger(ledger, orders=_orders_section((row,)))


def test_pending_order_partial_cancelled_status_change_blocks_review(tmp_path):
    ledger, _ = _partial_order_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    snapshot = _partial_cancelled_snapshot(ledger)
    checked = readiness.verify_snapshot(snapshot, ledger["account_id"])
    assert "OPEN_ORDER" not in checked["blockers"]
    assert "CONTINGENT_CASH" not in checked["blockers"]
    reconcile = readiness.reconcile_ledger_to_snapshot(ledger, snapshot)
    order_rec = reconcile["order_reconciliation"]
    assert set(order_rec) == {
        "orders_status",
        "pagination_complete",
        "section_readable",
        "real_open_ledger_count",
        "skipped_simulated_open_count",
        "pending_orders",
        "untracked_open_broker_orders",
        "blockers",
    }
    assert order_rec["orders_status"] == "OK"
    assert order_rec["pagination_complete"] is True
    assert order_rec["section_readable"] is True
    assert order_rec["real_open_ledger_count"] == 1
    assert order_rec["skipped_simulated_open_count"] == 0
    assert order_rec["untracked_open_broker_orders"] == []
    assert order_rec["pending_orders"] == [
        {
            "order_id": "mo-1",
            "allocation": "0",
            "symbol": "TCS",
            "side": "BUY",
            "ledger_status": "PARTIALLY_FILLED",
            "broker_status": "CANCELLED",
            "ledger_filled_shares": 2,
            "broker_filled_quantity": 2,
            "unreconciled_fills": 0,
            "classification": "STATUS_CHANGE",
            "target_status": "CANCELLED",
            "sync_eligible": True,
            "reason_code": "PENDING_ORDER_SYNC_REQUIRED",
        }
    ]
    assert order_rec["blockers"] == ["PENDING_ORDER_SYNC_REQUIRED"]
    assert "PENDING_ORDER_SYNC_REQUIRED" in reconcile["blockers"]
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert review["blockers"] == ["PENDING_ORDER_SYNC_REQUIRED"]
    assert review["manual_entry_table"] == []
    assert review["unresolved_activity"]["unresolved_order_count"] == 1
    assert review["unresolved_activity"]["has_unresolved"] is True
    assert ledger == before


def test_sync_order_statuses_cancelled_partial_releases_reservation(tmp_path):
    ledger, path = _partial_order_ledger(tmp_path)
    snapshot = _partial_cancelled_snapshot(ledger)
    before = copy.deepcopy(ledger)
    reservation_before = ledger["allocations"]["0"]["reservations_paise"]
    assert reservation_before == readiness._buy_cost_paise(10_000, 3, 0)
    cash_before = ledger["allocations"]["0"]["cash_paise"]
    result = readiness.reconcile_order_statuses(
        ledger,
        snapshot,
        source_receipt="  order-receipt-1  ",
        request_time=REQUEST_TIME,
    )
    assert result == {
        "status": "ORDER_SYNC_APPLIED",
        "applied_count": 1,
        "skipped": [],
    }
    order = ledger["orders"][0]
    assert order["status"] == "CANCELLED"
    assert order["filled_shares"] == 2
    assert order["broker_status_updated"] is True
    assert order["broker_status_reference"] == "order-receipt-1"
    assert ledger["allocations"]["0"]["reservations_paise"] == 0
    assert ledger["allocations"]["0"]["cash_paise"] == cash_before
    assert ledger["strategy_lots"] == before["strategy_lots"]
    assert ledger["revision"] == int(before["revision"]) + 1
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    second = readiness.reconcile_order_statuses(
        ledger,
        snapshot,
        source_receipt="order-receipt-1",
        request_time=REQUEST_TIME,
    )
    assert second == {
        "status": "ORDER_SYNC_NO_CHANGES",
        "applied_count": 0,
        "skipped": [],
    }
    readiness.save_ledger(path, ledger)
    assert readiness.load_ledger(path)["orders"][0]["status"] == "CANCELLED"


def test_reconcile_and_save_order_statuses_wrapper_retry_and_cas_race(tmp_path):
    ledger, path = _partial_order_ledger(tmp_path)
    readiness.save_ledger(path, ledger)
    snapshot = _partial_cancelled_snapshot(ledger)
    result = readiness.reconcile_and_save_order_statuses(
        tmp_path,
        ledger_path=path,
        source_receipt="order-receipt-1",
        request_time=REQUEST_TIME,
        snapshot_reader=lambda root, observed_at, account_id: snapshot,
    )
    assert result == {
        "status": "ORDER_SYNC_APPLIED",
        "applied_count": 1,
        "skipped": [],
    }
    assert path.stat().st_mode & 0o777 == 0o600
    loaded = readiness.load_ledger(path)
    assert loaded["orders"][0]["status"] == "CANCELLED"
    assert loaded["allocations"]["0"]["reservations_paise"] == 0
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"
    raw_bytes = path.read_bytes()
    retry = readiness.reconcile_and_save_order_statuses(
        tmp_path,
        ledger_path=path,
        source_receipt="order-receipt-1",
        request_time=REQUEST_TIME,
        snapshot_reader=lambda root, observed_at, account_id: snapshot,
    )
    assert retry == {
        "status": "ORDER_SYNC_NO_CHANGES",
        "applied_count": 0,
        "skipped": [],
    }
    assert path.read_bytes() == raw_bytes
    fresh_dir = tmp_path / "race"
    fresh_dir.mkdir(mode=0o700)
    ledger2, path2 = _partial_order_ledger(fresh_dir)
    readiness.save_ledger(path2, ledger2)
    snapshot2 = _partial_cancelled_snapshot(ledger2)
    racing_bytes = {}

    def racing_reader(root, observed_at, account_id):
        concurrent = readiness.load_ledger(path2)
        concurrent["revision"] = int(concurrent["revision"]) + 5
        readiness.save_ledger(path2, concurrent)
        racing_bytes["value"] = path2.read_bytes()
        return snapshot2

    code = _has_blocked_error(
        readiness.reconcile_and_save_order_statuses,
        fresh_dir,
        ledger_path=path2,
        source_receipt="order-receipt-1",
        request_time=REQUEST_TIME,
        snapshot_reader=racing_reader,
    )
    assert code == "LEDGER_CONCURRENT_MODIFICATION"
    assert path2.read_bytes() == racing_bytes["value"]
    retry2 = readiness.reconcile_and_save_order_statuses(
        fresh_dir,
        ledger_path=path2,
        source_receipt="order-receipt-1",
        request_time=REQUEST_TIME,
        snapshot_reader=lambda root, observed_at, account_id: snapshot2,
    )
    assert retry2["status"] == "ORDER_SYNC_APPLIED"
    final = readiness.load_ledger(path2)
    assert final["orders"][0]["status"] == "CANCELLED"
    assert final["revision"] == int(ledger2["revision"]) + 5 + 1


def test_order_complete_partial_then_second_fill_reaches_filled(tmp_path):
    ledger, _ = _partial_order_ledger(tmp_path)
    result = _apply_manual_trade(
        ledger,
        trade_id="mt-2",
        order_id="mo-1",
        symbol="TCS",
        shares=3,
        order_quantity=5,
        filled_quantity=5,
        order_status="COMPLETE",
        price_paise=10_000,
        allocation="0",
        day="2026-12-18",
        source_receipt="partial-note-2",
    )
    assert result["status"] == "RECONCILED_FILL_APPLIED"
    order = ledger["orders"][0]
    assert order["status"] == "FILLED"
    assert order["filled_shares"] == 5
    assert order["fills"] == ["mt-1", "mt-2"]
    assert ledger["allocations"]["0"]["reservations_paise"] == 0
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    broker = _order_row(
        "mo-1",
        symbol="TCS",
        side="BUY",
        status="COMPLETE",
        quantity=5,
        filled_quantity=5,
        pending_quantity=0,
        price_paise=10_000,
    )
    snapshot = _snapshot_for_ledger(ledger, orders=_orders_section((broker,)))
    reconcile = readiness.reconcile_ledger_to_snapshot(ledger, snapshot)
    order_rec = reconcile["order_reconciliation"]
    assert order_rec["real_open_ledger_count"] == 0
    assert order_rec["pending_orders"] == []
    assert order_rec["blockers"] == []
    sync_result = readiness.reconcile_order_statuses(
        ledger,
        snapshot,
        source_receipt="order-receipt-1",
        request_time=REQUEST_TIME,
    )
    assert sync_result == {
        "status": "ORDER_SYNC_NO_CHANGES",
        "applied_count": 0,
        "skipped": [],
    }


def test_order_complete_sync_maps_open_filled_order_to_filled(tmp_path):
    ledger, _ = _partial_order_ledger(tmp_path)
    _apply_manual_trade(
        ledger,
        trade_id="mt-2",
        order_id="mo-1",
        symbol="TCS",
        shares=3,
        order_quantity=5,
        filled_quantity=5,
        order_status="COMPLETE",
        price_paise=10_000,
        allocation="0",
        day="2026-12-18",
        source_receipt="partial-note-2",
    )
    ledger["orders"][0]["status"] = "UNKNOWN"
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    broker = _order_row(
        "mo-1",
        symbol="TCS",
        side="BUY",
        status="COMPLETE",
        quantity=5,
        filled_quantity=5,
        pending_quantity=0,
        price_paise=10_000,
    )
    snapshot = _snapshot_for_ledger(ledger, orders=_orders_section((broker,)))
    pending = readiness._reconcile_pending_orders(ledger, snapshot)
    entry = pending["pending_orders"][0]
    assert entry["classification"] == "STATUS_CHANGE"
    assert entry["target_status"] == "FILLED"
    assert entry["sync_eligible"] is True
    assert entry["reason_code"] == "PENDING_ORDER_SYNC_REQUIRED"
    result = readiness.reconcile_order_statuses(
        ledger,
        snapshot,
        source_receipt="order-receipt-complete",
        request_time=REQUEST_TIME,
    )
    assert result == {
        "status": "ORDER_SYNC_APPLIED",
        "applied_count": 1,
        "skipped": [],
    }
    assert ledger["orders"][0]["status"] == "FILLED"
    assert ledger["orders"][0]["filled_shares"] == 5
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"


def _pending_negative_data():
    base = {
        "symbol": "TCS",
        "side": "BUY",
        "status": "CANCELLED",
        "quantity": 5,
        "filled_quantity": 2,
        "pending_quantity": 3,
        "price_paise": 10_000,
    }
    normal = (_order_row("mo-1", **base),)
    filled_missing_row = _order_row("mo-1", **base)
    filled_missing_row.pop("filled_quantity")
    return {
        "absent_confirmed_empty": (
            _orders_section((), status="CONFIRMED_EMPTY"),
            (),
        ),
        "absent_ok_empty": (None, ()),
        "duplicate_order_id": (
            None,
            (_order_row("mo-1", **base), _order_row("mo-1", **base)),
        ),
        "duplicate_trade_order_id": (
            None,
            (
                _order_row("mo-1", **base),
                _order_row("other", **base, trade_order_id="mo-1"),
            ),
        ),
        "symbol_mismatch": (
            None,
            (_order_row("mo-1", **{**base, "symbol": HOLDING}),),
        ),
        "side_mismatch": (
            None,
            (_order_row("mo-1", **{**base, "side": "SELL"}),),
        ),
        "quantity_mismatch": (
            None,
            (_order_row("mo-1", **{**base, "quantity": 4}),),
        ),
        "quantity_non_int": (
            None,
            (_order_row("mo-1", **{**base, "quantity": "5"}),),
        ),
        "filled_missing": (None, (filled_missing_row,)),
        "filled_str": (
            None,
            (_order_row("mo-1", **{**base, "filled_quantity": "2"}),),
        ),
        "filled_negative": (
            None,
            (_order_row("mo-1", **{**base, "filled_quantity": -1}),),
        ),
        "filled_more": (
            None,
            (_order_row("mo-1", **{**base, "filled_quantity": 4}),),
        ),
        "filled_less": (
            None,
            (_order_row("mo-1", **{**base, "filled_quantity": 1}),),
        ),
        "status_weird": (
            None,
            (_order_row("mo-1", **{**base, "status": "WEIRD"}),),
        ),
        "status_mapped_unknown": (
            None,
            (_order_row("mo-1", **{**base, "status": "PARTIALLY_FILLED"}),),
        ),
        "section_failed": (
            _orders_section((), status="FAILED", limitation="ORDERS_DOWN"),
            (),
        ),
        "section_truncated": (
            _orders_section(normal, status="TRUNCATED", limitation="ORDERS_TRUNCATED"),
            normal,
        ),
        "section_pagination": (
            _orders_section(normal, pagination_complete=False),
            normal,
        ),
        "section_limitation": (
            _orders_section(normal, limitation="ORDER_PARTIAL"),
            normal,
        ),
        "section_empty_with_rows": (
            _orders_section(normal, status="CONFIRMED_EMPTY"),
            normal,
        ),
    }


PENDING_NEGATIVE_CASE_DATA = _pending_negative_data()


PENDING_NEGATIVE_CASES = [
    (
        "absent_confirmed_empty",
        "BROKER_ORDER_MISSING",
        "PENDING_ORDER_NOT_IN_BROKER_BOOK",
    ),
    ("absent_ok_empty", "BROKER_ORDER_MISSING", "PENDING_ORDER_NOT_IN_BROKER_BOOK"),
    ("duplicate_order_id", "AMBIGUOUS_ORDER_MATCH", "AMBIGUOUS_PENDING_ORDER"),
    ("duplicate_trade_order_id", "AMBIGUOUS_ORDER_MATCH", "AMBIGUOUS_PENDING_ORDER"),
    ("symbol_mismatch", "IDENTITY_MISMATCH", "PENDING_ORDER_MISMATCH"),
    ("side_mismatch", "IDENTITY_MISMATCH", "PENDING_ORDER_MISMATCH"),
    ("quantity_mismatch", "IDENTITY_MISMATCH", "PENDING_ORDER_MISMATCH"),
    ("quantity_non_int", "IDENTITY_MISMATCH", "PENDING_ORDER_MISMATCH"),
    ("filled_missing", "EVIDENCE_INVALID", "PENDING_ORDER_EVIDENCE_INVALID"),
    ("filled_str", "EVIDENCE_INVALID", "PENDING_ORDER_EVIDENCE_INVALID"),
    ("filled_negative", "EVIDENCE_INVALID", "PENDING_ORDER_EVIDENCE_INVALID"),
    ("filled_more", "UNRECONCILED_FILLS", "PENDING_ORDER_UNRECONCILED_FILLS"),
    ("filled_less", "UNRECONCILED_FILLS", "PENDING_ORDER_UNRECONCILED_FILLS"),
    ("status_weird", "STATUS_UNVERIFIED", "PENDING_ORDER_STATUS_UNVERIFIED"),
    ("status_mapped_unknown", "STATUS_UNVERIFIED", "PENDING_ORDER_STATUS_UNVERIFIED"),
    ("section_failed", "SNAPSHOT_UNVERIFIED", "PENDING_ORDER_SNAPSHOT_INVALID"),
    ("section_truncated", "SNAPSHOT_UNVERIFIED", "PENDING_ORDER_SNAPSHOT_INVALID"),
    ("section_pagination", "SNAPSHOT_UNVERIFIED", "PENDING_ORDER_SNAPSHOT_INVALID"),
    ("section_limitation", "SNAPSHOT_UNVERIFIED", "PENDING_ORDER_SNAPSHOT_INVALID"),
    (
        "section_empty_with_rows",
        "SNAPSHOT_UNVERIFIED",
        "PENDING_ORDER_SNAPSHOT_INVALID",
    ),
]


@pytest.mark.parametrize(
    ("case", "expected_classification", "expected_reason"), PENDING_NEGATIVE_CASES
)
def test_pending_order_reconciliation_negative_matrix(
    tmp_path, case, expected_classification, expected_reason
):
    ledger, _ = _partial_order_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    section, rows = PENDING_NEGATIVE_CASE_DATA[case]
    if section is None:
        section = _orders_section(rows)
    snapshot = _snapshot_for_ledger(ledger, orders=section)
    result = readiness._reconcile_pending_orders(ledger, snapshot)
    entry = result["pending_orders"][0]
    assert set(entry) == {
        "order_id",
        "allocation",
        "symbol",
        "side",
        "ledger_status",
        "broker_status",
        "ledger_filled_shares",
        "broker_filled_quantity",
        "unreconciled_fills",
        "classification",
        "target_status",
        "sync_eligible",
        "reason_code",
    }
    assert entry["classification"] == expected_classification
    assert entry["reason_code"] == expected_reason
    assert entry["sync_eligible"] is False
    assert entry["target_status"] is None
    assert result["blockers"] == [expected_reason]
    if case in {"filled_more", "filled_less"}:
        assert entry["unreconciled_fills"] == (2 if case == "filled_more" else -1)
    if case == "filled_str":
        assert entry["broker_filled_quantity"] is None
    if case == "section_failed":
        assert result["section_readable"] is False
        assert result["pending_orders"][0]["broker_status"] is None
        assert result["pending_orders"][0]["unreconciled_fills"] is None
    assert ledger == before
    if result["section_readable"]:
        sync_result = readiness.reconcile_order_statuses(
            ledger,
            snapshot,
            source_receipt="order-receipt-1",
            request_time=REQUEST_TIME,
        )
        assert sync_result["status"] == "ORDER_SYNC_NO_CHANGES"
        assert sync_result["applied_count"] == 0
        assert sync_result["skipped"] == [
            {"order_id": "mo-1", "reason_code": expected_reason}
        ]
        assert ledger == before


def test_pending_order_invalid_ledger_order_id_identity_mismatch(tmp_path):
    ledger, _ = _partial_order_ledger(tmp_path)
    ledger["orders"][0]["order_id"] = 123
    ledger["orders"][0]["filled_shares"] = 2
    snapshot = _snapshot_for_ledger(
        ledger, orders=_orders_section((_order_row("mo-1"),))
    )
    result = readiness._reconcile_pending_orders(ledger, snapshot)
    entry = result["pending_orders"][0]
    assert entry["classification"] == "IDENTITY_MISMATCH"
    assert entry["reason_code"] == "PENDING_ORDER_MISMATCH"
    assert result["blockers"] == ["PENDING_ORDER_MISMATCH"]


def test_pending_order_unreadable_section_entries_have_none_broker_fields(tmp_path):
    ledger, _ = _partial_order_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(
        ledger,
        orders=_orders_section((), status="FAILED", limitation="ORDERS_DOWN"),
    )
    result = readiness._reconcile_pending_orders(ledger, snapshot)
    entry = result["pending_orders"][0]
    assert entry["classification"] == "SNAPSHOT_UNVERIFIED"
    assert entry["broker_status"] is None
    assert entry["broker_filled_quantity"] is None
    assert entry["unreconciled_fills"] is None
    assert entry["target_status"] is None
    assert entry["sync_eligible"] is False
    assert entry["ledger_filled_shares"] == 2
    assert result["blockers"] == ["PENDING_ORDER_SNAPSHOT_INVALID"]


def _order_sync_error_case(case):
    if case == "blank_receipt":
        return {"source_receipt": "  "}, "ORDER_SYNC_EVIDENCE_INVALID"
    if case == "naive_request":
        return {"request_time": datetime(2026, 12, 18, 16, 0)}, "INVALID_TIMESTAMP"
    if case in {"order_ids_str", "order_ids_blank", "order_ids_int", "order_ids_space"}:
        values = {
            "order_ids_str": "mo-1",
            "order_ids_blank": [""],
            "order_ids_int": [123],
            "order_ids_space": [" mo-1"],
        }
        return {"order_ids": values[case]}, "ORDER_SYNC_ORDER_INVALID"
    if case == "order_unknown":
        return {"order_ids": ["missing"]}, "ORDER_NOT_FOUND"
    if case == "account_mismatch":
        return {"account_id": "other-account"}, "ORDER_SYNC_ACCOUNT_MISMATCH"
    if case == "returned_account":
        return {
            "returned_account_ids": ("other-account",)
        }, "ORDER_SYNC_ACCOUNT_MISMATCH"
    return {}, "ORDER_SYNC_SNAPSHOT_INVALID"


ORDER_SYNC_ERROR_CASES = [
    "blank_receipt",
    "naive_request",
    "order_ids_str",
    "order_ids_blank",
    "order_ids_int",
    "order_ids_space",
    "order_unknown",
    "account_mismatch",
    "returned_account",
    "orders_failed",
    "orders_truncated",
    "orders_pagination",
    "orders_limitation",
    "orders_empty_with_rows",
    "naive_observed",
    "stale_day",
]


@pytest.mark.parametrize("case", ORDER_SYNC_ERROR_CASES)
def test_order_sync_scope_and_option_rejections(tmp_path, case):
    ledger, _ = _partial_order_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    kwargs, expected_code = _order_sync_error_case(case)
    request_time = kwargs.pop("request_time", REQUEST_TIME)
    source_receipt = kwargs.pop("source_receipt", "order-receipt-1")
    order_ids = kwargs.pop("order_ids", None)
    row = _order_row(
        "mo-1",
        symbol="TCS",
        side="BUY",
        status="CANCELLED",
        quantity=5,
        filled_quantity=2,
        pending_quantity=3,
        price_paise=10_000,
    )
    section = _orders_section((row,))
    snapshot_kwargs = {"orders": section}
    if case == "orders_failed":
        snapshot_kwargs["orders"] = _orders_section(
            (), status="FAILED", limitation="ORDERS_DOWN"
        )
    elif case == "orders_truncated":
        snapshot_kwargs["orders"] = _orders_section(
            (row,), status="TRUNCATED", limitation="ORDERS_TRUNCATED"
        )
    elif case == "orders_pagination":
        snapshot_kwargs["orders"] = _orders_section((row,), pagination_complete=False)
    elif case == "orders_limitation":
        snapshot_kwargs["orders"] = _orders_section((row,), limitation="PARTIAL")
    elif case == "orders_empty_with_rows":
        snapshot_kwargs["orders"] = _orders_section((row,), status="CONFIRMED_EMPTY")
    elif case == "naive_observed":
        snapshot_kwargs["observed_at"] = datetime(2026, 12, 18, 15, 45)
    elif case == "stale_day":
        snapshot_kwargs["observed_at"] = datetime(2026, 12, 17, 15, 45, tzinfo=IST)
    snapshot_kwargs.update(kwargs)
    snapshot = _snapshot_for_ledger(ledger, **snapshot_kwargs)
    code = _has_blocked_error(
        readiness.reconcile_order_statuses,
        ledger,
        snapshot,
        source_receipt=source_receipt,
        request_time=request_time,
        order_ids=order_ids,
    )
    assert code == expected_code
    assert ledger == before


def test_order_sync_rejected_zero_fills_releases_reservation(tmp_path):
    ledger, path = _ledger(tmp_path)
    order = readiness.submit_simulated_order(
        ledger,
        order_id="mo-reject",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=5,
        limit_price_paise=10_000,
        session="2026-12-18",
        origin="manual_strategy_trade",
        source_receipt="manual-note",
    )
    assert order["status"] == "ACKNOWLEDGED"
    assert ledger["allocations"]["0"]["reservations_paise"] > 0
    readiness.save_ledger(path, ledger)
    broker = _order_row(
        "mo-reject",
        symbol="TCS",
        side="BUY",
        status="REJECTED",
        quantity=5,
        filled_quantity=0,
        pending_quantity=0,
        price_paise=10_000,
    )
    snapshot = _snapshot_for_ledger(ledger, orders=_orders_section((broker,)))
    pending = readiness._reconcile_pending_orders(ledger, snapshot)
    entry = pending["pending_orders"][0]
    assert entry["classification"] == "STATUS_CHANGE"
    assert entry["target_status"] == "REJECTED"
    result = readiness.reconcile_order_statuses(
        ledger,
        snapshot,
        source_receipt="order-receipt-reject",
        request_time=REQUEST_TIME,
    )
    assert result == {
        "status": "ORDER_SYNC_APPLIED",
        "applied_count": 1,
        "skipped": [],
    }
    assert ledger["orders"][0]["status"] == "REJECTED"
    assert ledger["orders"][0]["filled_shares"] == 0
    assert ledger["allocations"]["0"]["reservations_paise"] == 0
    assert ledger["allocations"]["0"]["cash_paise"] == ALLOCATION_CASH
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"


def test_order_sync_rejected_broker_with_fills_is_status_unverified(tmp_path):
    ledger, _ = _partial_order_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    broker = _order_row(
        "mo-1",
        symbol="TCS",
        side="BUY",
        status="REJECTED",
        quantity=5,
        filled_quantity=2,
        pending_quantity=3,
        price_paise=10_000,
    )
    snapshot = _snapshot_for_ledger(ledger, orders=_orders_section((broker,)))
    pending = readiness._reconcile_pending_orders(ledger, snapshot)
    entry = pending["pending_orders"][0]
    assert entry["classification"] == "STATUS_UNVERIFIED"
    assert entry["reason_code"] == "PENDING_ORDER_STATUS_UNVERIFIED"
    result = readiness.reconcile_order_statuses(
        ledger,
        snapshot,
        source_receipt="order-receipt-reject",
        request_time=REQUEST_TIME,
    )
    assert result == {
        "status": "ORDER_SYNC_NO_CHANGES",
        "applied_count": 0,
        "skipped": [
            {
                "order_id": "mo-1",
                "reason_code": "PENDING_ORDER_STATUS_UNVERIFIED",
            }
        ],
    }
    assert ledger == before


def test_order_sync_rejected_broker_with_fills_beyond_ledger_unreconciled(tmp_path):
    ledger, _ = _partial_order_ledger(tmp_path)
    broker = _order_row(
        "mo-1",
        symbol="TCS",
        side="BUY",
        status="REJECTED",
        quantity=5,
        filled_quantity=4,
        pending_quantity=1,
        price_paise=10_000,
    )
    snapshot = _snapshot_for_ledger(ledger, orders=_orders_section((broker,)))
    pending = readiness._reconcile_pending_orders(ledger, snapshot)
    entry = pending["pending_orders"][0]
    assert entry["classification"] == "UNRECONCILED_FILLS"
    assert entry["unreconciled_fills"] == 2
    assert entry["reason_code"] == "PENDING_ORDER_UNRECONCILED_FILLS"


@pytest.mark.parametrize(
    ("broker_status", "pending_quantity", "ledger_filled"),
    [
        ("OPEN", 3, 2),
        ("ACKNOWLEDGED", 5, 0),
    ],
)
def test_pending_order_open_mapping_matched_open_but_verify_snapshot_blocks(
    tmp_path, broker_status, pending_quantity, ledger_filled
):
    if ledger_filled == 2:
        ledger, _ = _partial_order_ledger(tmp_path)
    else:
        ledger, _ = _ledger(tmp_path)
        readiness.submit_simulated_order(
            ledger,
            order_id="mo-1",
            allocation="0",
            symbol="TCS",
            isin=SECURITIES["TCS"].isin,
            side="BUY",
            quantity=5,
            limit_price_paise=10_000,
            session="2026-12-18",
            origin="manual_strategy_trade",
            source_receipt="manual-note",
        )
    broker = _order_row(
        "mo-1",
        symbol="TCS",
        side="BUY",
        status=broker_status,
        quantity=5,
        filled_quantity=ledger_filled,
        pending_quantity=pending_quantity,
        price_paise=10_000,
    )
    snapshot = _snapshot_for_ledger(ledger, orders=_orders_section((broker,)))
    pending = readiness._reconcile_pending_orders(ledger, snapshot)
    entry = pending["pending_orders"][0]
    assert entry["classification"] == "MATCHED_OPEN"
    assert entry["reason_code"] is None
    assert entry["sync_eligible"] is False
    assert entry["target_status"] == (
        "PARTIALLY_FILLED" if ledger_filled else "ACKNOWLEDGED"
    )
    assert pending["blockers"] == []
    checked = readiness.verify_snapshot(snapshot, ledger["account_id"])
    assert "OPEN_ORDER" in checked["blockers"]
    assert "CONTINGENT_CASH" in checked["blockers"]


@pytest.mark.parametrize(
    (
        "side",
        "status",
        "pending_quantity",
        "expected_open",
        "expected_contingent",
    ),
    [
        ("BUY", "CANCELLED", 3, False, False),
        ("SELL", "CANCELLED", 3, False, False),
        ("BUY", "REJECTED", 2, False, False),
        ("BUY", "EXPIRED", 2, False, False),
        ("BUY", "COMPLETE", 3, True, True),
        ("BUY", "FILLED", 1, True, True),
        ("BUY", "COMPLETE", 0, False, False),
        ("BUY", "FILLED", 0, False, False),
        ("BUY", "OPEN", 10, True, True),
        ("SELL", "OPEN", 10, True, False),
        ("BUY", "CANCELLED", "3", False, False),
        ("BUY", "OPEN", "3", True, True),
    ],
)
def test_verify_snapshot_open_order_refinement(
    side, status, pending_quantity, expected_open, expected_contingent
):
    row = _order_row(
        "refine-1",
        symbol=HOLDING,
        side=side,
        status=status,
        quantity=7,
        filled_quantity=7 if status in {"COMPLETE", "FILLED"} else 0,
        pending_quantity=pending_quantity,
        price_paise=10_000,
    )
    snapshot = _snapshot(orders=_orders_section((row,)))
    checked = readiness.verify_snapshot(snapshot)
    if expected_open:
        assert "OPEN_ORDER" in checked["blockers"]
    else:
        assert "OPEN_ORDER" not in checked["blockers"]
    if expected_contingent:
        assert "CONTINGENT_CASH" in checked["blockers"]
    else:
        assert "CONTINGENT_CASH" not in checked["blockers"]
    checklist = next(
        item
        for item in checked["checklist"]
        if item.get("check") == "open_orders_and_gtt"
    )
    assert checklist["status"] == ("BLOCKED" if expected_open else "PASS")


def test_order_reconciliation_ignores_simulated_open_orders(tmp_path):
    ledger, _ = _ledger(tmp_path)
    readiness.submit_simulated_order(
        ledger,
        order_id="sim-order-1",
        allocation="0",
        symbol="TCS",
        isin=SECURITIES["TCS"].isin,
        side="BUY",
        quantity=2,
        limit_price_paise=10_005,
        session=OPENING,
    )
    snapshot = _snapshot_for_ledger(
        ledger, orders=_orders_section((), status="CONFIRMED_EMPTY")
    )
    reconcile = readiness.reconcile_ledger_to_snapshot(ledger, snapshot)
    order_rec = reconcile["order_reconciliation"]
    assert order_rec["real_open_ledger_count"] == 0
    assert order_rec["skipped_simulated_open_count"] == 1
    assert order_rec["pending_orders"] == []
    assert order_rec["blockers"] == []
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "VERIFIED_REVIEW", review["blockers"]
    assert review["order_reconciliation"]["skipped_simulated_open_count"] == 1
    assert review["order_reconciliation"]["blockers"] == []


def test_reconcile_pending_orders_untracked_open_broker_orders(tmp_path):
    ledger, path = _partial_order_ledger(tmp_path)
    readiness.save_ledger(path, ledger)
    open_rows = (
        _order_row(
            "broker-open-2",
            symbol=HOLDING,
            side="BUY",
            status="OPEN",
            quantity=5,
            filled_quantity=0,
            pending_quantity=5,
            price_paise=10_000,
        ),
        _order_row(
            "broker-open-1",
            symbol=OFF_LIST,
            side="SELL",
            status="OPEN",
            quantity=2,
            filled_quantity=0,
            pending_quantity=2,
            price_paise=10_000,
        ),
        _order_row(
            "mo-1",
            symbol="TCS",
            side="BUY",
            status="CANCELLED",
            quantity=5,
            filled_quantity=2,
            pending_quantity=3,
            price_paise=10_000,
        ),
    )
    snapshot = _snapshot_for_ledger(ledger, orders=_orders_section(open_rows))
    result = readiness._reconcile_pending_orders(ledger, snapshot)
    assert result["untracked_open_broker_orders"] == [
        {
            "order_id": "broker-open-1",
            "symbol": OFF_LIST,
            "side": "SELL",
            "status": "OPEN",
            "quantity": 2,
            "filled_quantity": 0,
        },
        {
            "order_id": "broker-open-2",
            "symbol": HOLDING,
            "side": "BUY",
            "status": "OPEN",
            "quantity": 5,
            "filled_quantity": 0,
        },
    ]
    assert result["blockers"] == ["PENDING_ORDER_SYNC_REQUIRED"]
    ledger_none = readiness._reconcile_pending_orders(None, snapshot)
    assert ledger_none["untracked_open_broker_orders"] == []
    assert ledger_none["pending_orders"] == []
    assert ledger_none["blockers"] == []


def test_order_ids_filter_syncs_only_requested_and_reports_skipped(tmp_path):
    ledger, _ = _partial_order_ledger(tmp_path)
    second = _apply_manual_trade(
        ledger,
        trade_id="mt-2",
        order_id="mo-2",
        symbol="INFY",
        shares=1,
        order_quantity=3,
        filled_quantity=1,
        order_status="CANCELLED",
        price_paise=10_000,
        allocation="5",
        day="2026-12-18",
        source_receipt="partial-note-2",
    )
    assert second["status"] == "RECONCILED_FILL_APPLIED"
    broker_one = _order_row(
        "mo-1",
        symbol="TCS",
        side="BUY",
        status="CANCELLED",
        quantity=5,
        filled_quantity=2,
        pending_quantity=3,
        price_paise=10_000,
    )
    broker_two = _order_row(
        "mo-2",
        symbol="INFY",
        side="BUY",
        status="EXPIRED",
        quantity=3,
        filled_quantity=1,
        pending_quantity=2,
        price_paise=10_000,
    )
    snapshot = _snapshot_for_ledger(
        ledger, orders=_orders_section((broker_one, broker_two))
    )
    result = readiness.reconcile_order_statuses(
        ledger,
        snapshot,
        source_receipt="order-receipt-1",
        request_time=REQUEST_TIME,
        order_ids=["mo-1", "mo-1"],
    )
    assert result == {
        "status": "ORDER_SYNC_APPLIED",
        "applied_count": 1,
        "skipped": [],
    }
    statuses = {row["order_id"]: row["status"] for row in ledger["orders"]}
    assert statuses == {"mo-1": "CANCELLED", "mo-2": "PARTIALLY_FILLED"}
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    empty = readiness.reconcile_order_statuses(
        ledger,
        snapshot,
        source_receipt="order-receipt-1",
        request_time=REQUEST_TIME,
        order_ids=[],
    )
    assert empty == {
        "status": "ORDER_SYNC_NO_CHANGES",
        "applied_count": 0,
        "skipped": [],
    }


def test_reconcile_pending_orders_pure_does_not_mutate_ledger_or_snapshot(tmp_path):
    ledger, _ = _partial_order_ledger(tmp_path)
    snapshot = _partial_cancelled_snapshot(ledger)
    before_ledger = copy.deepcopy(ledger)
    before_snapshot = copy.deepcopy(snapshot)
    result = readiness._reconcile_pending_orders(ledger, snapshot)
    assert result["pending_orders"][0]["classification"] == "STATUS_CHANGE"
    assert ledger == before_ledger
    assert snapshot == before_snapshot


# ---------------------------------------------------------------------------
# 5. Dated settlement evidence (R4P-06D)
# ---------------------------------------------------------------------------


def _set_nested(document, path, value):
    target = document
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value


def _delete_nested(document, path):
    target = document
    for key in path[:-1]:
        target = target[key]
    target.pop(path[-1])


def _apply_settlement_patch(document, op, path, value):
    if op == "set":
        _set_nested(document, path, value)
    elif op == "delete":
        _delete_nested(document, path)
    elif op == "replace_purchases":
        document["purchase_settlements"] = copy.deepcopy(value)
    elif op == "replace_sales":
        document["sale_settlements"] = copy.deepcopy(value)
    elif op == "replace_doc":
        return value
    elif op == "both_empty":
        document["purchase_settlements"] = []
        document["sale_settlements"] = []
    return document


SETTLEMENT_SCHEMA_CASES = [
    ("non_mapping_list", "replace_doc", (), [], "SETTLEMENT_EVIDENCE_SCHEMA_INVALID"),
    ("non_mapping_str", "replace_doc", (), "doc", "SETTLEMENT_EVIDENCE_SCHEMA_INVALID"),
    ("non_mapping_none", "replace_doc", (), None, "SETTLEMENT_EVIDENCE_SCHEMA_INVALID"),
    ("extra_top_key", "set", ("extra",), 1, "SETTLEMENT_EVIDENCE_SCHEMA_INVALID"),
    (
        "missing_schema",
        "delete",
        ("schema",),
        None,
        "SETTLEMENT_EVIDENCE_SCHEMA_INVALID",
    ),
    (
        "missing_account",
        "delete",
        ("account_id",),
        None,
        "SETTLEMENT_EVIDENCE_SCHEMA_INVALID",
    ),
    (
        "missing_statement_reference",
        "delete",
        ("statement_reference",),
        None,
        "SETTLEMENT_EVIDENCE_SCHEMA_INVALID",
    ),
    (
        "missing_statement_date",
        "delete",
        ("statement_date",),
        None,
        "SETTLEMENT_EVIDENCE_SCHEMA_INVALID",
    ),
    (
        "missing_settled_at",
        "delete",
        ("settled_at",),
        None,
        "SETTLEMENT_EVIDENCE_SCHEMA_INVALID",
    ),
    (
        "missing_purchase_settlements",
        "delete",
        ("purchase_settlements",),
        None,
        "SETTLEMENT_EVIDENCE_SCHEMA_INVALID",
    ),
    (
        "missing_sale_settlements",
        "delete",
        ("sale_settlements",),
        None,
        "SETTLEMENT_EVIDENCE_SCHEMA_INVALID",
    ),
    (
        "wrong_schema",
        "set",
        ("schema",),
        "rotation4-settlement-evidence@v2",
        "SETTLEMENT_EVIDENCE_SCHEMA_INVALID",
    ),
    (
        "wrong_account",
        "set",
        ("account_id",),
        "other-account",
        "SETTLEMENT_EVIDENCE_ACCOUNT_MISMATCH",
    ),
    (
        "blank_account",
        "set",
        ("account_id",),
        "",
        "SETTLEMENT_EVIDENCE_ACCOUNT_MISMATCH",
    ),
    (
        "whitespace_account",
        "set",
        ("account_id",),
        "   ",
        "SETTLEMENT_EVIDENCE_ACCOUNT_MISMATCH",
    ),
    (
        "non_str_account",
        "set",
        ("account_id",),
        123,
        "SETTLEMENT_EVIDENCE_ACCOUNT_MISMATCH",
    ),
    (
        "blank_statement_reference",
        "set",
        ("statement_reference",),
        "",
        "SETTLEMENT_EVIDENCE_INVALID",
    ),
    (
        "whitespace_statement_reference",
        "set",
        ("statement_reference",),
        "   ",
        "SETTLEMENT_EVIDENCE_INVALID",
    ),
    (
        "non_str_statement_reference",
        "set",
        ("statement_reference",),
        123,
        "SETTLEMENT_EVIDENCE_INVALID",
    ),
    (
        "none_statement_reference",
        "set",
        ("statement_reference",),
        None,
        "SETTLEMENT_EVIDENCE_INVALID",
    ),
    (
        "invalid_statement_date",
        "set",
        ("statement_date",),
        "not-a-date",
        "SETTLEMENT_EVIDENCE_INVALID",
    ),
    (
        "invalid_calendar_statement_date",
        "set",
        ("statement_date",),
        "2026-13-01",
        "SETTLEMENT_EVIDENCE_INVALID",
    ),
    (
        "non_str_statement_date",
        "set",
        ("statement_date",),
        123,
        "SETTLEMENT_EVIDENCE_INVALID",
    ),
    (
        "none_statement_date",
        "set",
        ("statement_date",),
        None,
        "SETTLEMENT_EVIDENCE_INVALID",
    ),
    (
        "invalid_settled_at",
        "set",
        ("settled_at",),
        "not-a-time",
        "SETTLEMENT_EVIDENCE_INVALID",
    ),
    (
        "naive_settled_at",
        "set",
        ("settled_at",),
        "2026-12-18T09:00:00",
        "SETTLEMENT_EVIDENCE_INVALID",
    ),
    ("non_str_settled_at", "set", ("settled_at",), 123, "SETTLEMENT_EVIDENCE_INVALID"),
    ("none_settled_at", "set", ("settled_at",), None, "SETTLEMENT_EVIDENCE_INVALID"),
    (
        "future_settled_at",
        "set",
        ("settled_at",),
        "2026-12-18T17:00:00+05:30",
        "SETTLEMENT_EVIDENCE_DATE_INVALID",
    ),
    (
        "next_day_settled_at",
        "set",
        ("settled_at",),
        "2026-12-19T00:30:00+05:30",
        "SETTLEMENT_EVIDENCE_DATE_INVALID",
    ),
    (
        "future_statement_date",
        "set",
        ("statement_date",),
        "2026-12-19",
        "SETTLEMENT_EVIDENCE_DATE_INVALID",
    ),
    (
        "statement_before_settled_day",
        "set",
        ("statement_date",),
        "2026-12-17",
        "SETTLEMENT_EVIDENCE_DATE_INVALID",
    ),
    (
        "statement_too_old",
        "set",
        ("statement_date",),
        "2026-12-10",
        "SETTLEMENT_EVIDENCE_DATE_INVALID",
    ),
    (
        "purchase_not_list",
        "set",
        ("purchase_settlements",),
        "x",
        "SETTLEMENT_EVIDENCE_SCHEMA_INVALID",
    ),
    (
        "purchase_none",
        "set",
        ("purchase_settlements",),
        None,
        "SETTLEMENT_EVIDENCE_SCHEMA_INVALID",
    ),
    (
        "sale_not_list",
        "set",
        ("sale_settlements",),
        "x",
        "SETTLEMENT_EVIDENCE_SCHEMA_INVALID",
    ),
    (
        "both_empty",
        "both_empty",
        (),
        None,
        "SETTLEMENT_EVIDENCE_EMPTY",
    ),
    (
        "purchase_item_str",
        "replace_purchases",
        (),
        ["x"],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_item_none",
        "replace_purchases",
        (),
        [None],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_missing_key",
        "replace_purchases",
        (),
        [{"symbol": "TCS", "shares": 1}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_extra_key",
        "replace_purchases",
        (),
        [{"allocation": "5", "symbol": "TCS", "shares": 1, "x": 1}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_bad_allocation",
        "replace_purchases",
        (),
        [{"allocation": "1", "symbol": "TCS", "shares": 1}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_int_allocation",
        "replace_purchases",
        (),
        [{"allocation": 5, "symbol": "TCS", "shares": 1}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_blank_symbol",
        "replace_purchases",
        (),
        [{"allocation": "5", "symbol": "", "shares": 1}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_whitespace_symbol",
        "replace_purchases",
        (),
        [{"allocation": "5", "symbol": "   ", "shares": 1}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_non_str_symbol",
        "replace_purchases",
        (),
        [{"allocation": "5", "symbol": 123, "shares": 1}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_zero_shares",
        "replace_purchases",
        (),
        [{"allocation": "5", "symbol": "TCS", "shares": 0}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_negative_shares",
        "replace_purchases",
        (),
        [{"allocation": "5", "symbol": "TCS", "shares": -1}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_float_shares",
        "replace_purchases",
        (),
        [{"allocation": "5", "symbol": "TCS", "shares": 1.0}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_bool_shares",
        "replace_purchases",
        (),
        [{"allocation": "5", "symbol": "TCS", "shares": True}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_str_shares",
        "replace_purchases",
        (),
        [{"allocation": "5", "symbol": "TCS", "shares": "1"}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_none_shares",
        "replace_purchases",
        (),
        [{"allocation": "5", "symbol": "TCS", "shares": None}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "purchase_duplicate_pair",
        "replace_purchases",
        (),
        [
            {"allocation": "5", "symbol": "TCS", "shares": 1},
            {"allocation": "5", "symbol": "TCS", "shares": 1},
        ],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "sale_item_str",
        "replace_sales",
        (),
        ["x"],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "sale_missing_key",
        "replace_sales",
        (),
        [{}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "sale_extra_key",
        "replace_sales",
        (),
        [{"fill_id": "f1", "extra": 1}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "sale_blank_fill_id",
        "replace_sales",
        (),
        [{"fill_id": ""}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "sale_whitespace_fill_id",
        "replace_sales",
        (),
        [{"fill_id": "   "}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "sale_non_str_fill_id",
        "replace_sales",
        (),
        [{"fill_id": 123}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "sale_none_fill_id",
        "replace_sales",
        (),
        [{"fill_id": None}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
    (
        "sale_duplicate_fill_id",
        "replace_sales",
        (),
        [{"fill_id": "dup"}, {"fill_id": "dup"}],
        "SETTLEMENT_EVIDENCE_ITEM_INVALID",
    ),
]


def _settlement_schema_variant(case):
    for name, op, path, value, expected in SETTLEMENT_SCHEMA_CASES:
        if name == case:
            document = _settlement_evidence()
            result = _apply_settlement_patch(document, op, path, value)
            if name == "statement_too_old":
                result["settled_at"] = "2026-12-10T09:00:00+05:30"
            return result, expected
    raise AssertionError(f"unknown case {case}")


@pytest.mark.parametrize("case", [row[0] for row in SETTLEMENT_SCHEMA_CASES])
def test_settlement_evidence_schema_negative_matrix(tmp_path, case):
    ledger, _ = _ledger(tmp_path)
    before = copy.deepcopy(ledger)
    variant, expected_code = _settlement_schema_variant(case)
    code = _has_blocked_error(
        readiness.reconcile_settlement_evidence,
        ledger,
        evidence=variant,
        request_time=REQUEST_TIME,
    )
    assert code == expected_code
    assert ledger == before


def test_validate_settlement_evidence_valid_boundary_and_digest(tmp_path):
    ledger, _ = _ledger(tmp_path)
    validator = readiness._validate_settlement_evidence
    document = _settlement_evidence()
    settled_at, digest = validator(ledger, document, REQUEST_TIME)
    assert settled_at == datetime(2026, 12, 18, 9, 0, tzinfo=IST)
    assert digest == readiness.canonical_digest(document)
    assert len(digest) == 64
    boundary = _settlement_evidence(
        statement_date="2026-12-11",
        settled_at="2026-12-11T09:00:00+05:30",
    )
    settled_at_boundary, boundary_digest = validator(ledger, boundary, REQUEST_TIME)
    assert settled_at_boundary == datetime(2026, 12, 11, 9, 0, tzinfo=IST)
    assert boundary_digest == readiness.canonical_digest(boundary)
    sale_only = _settlement_evidence(purchase_settlements=[])
    validator(ledger, sale_only, REQUEST_TIME)
    purchase_only = _settlement_evidence(sale_settlements=[])
    validator(ledger, purchase_only, REQUEST_TIME)


def test_reconcile_settlement_evidence_naive_request_time(tmp_path):
    ledger, _ = _ledger(tmp_path)
    before = copy.deepcopy(ledger)
    code = _has_blocked_error(
        readiness.reconcile_settlement_evidence,
        ledger,
        evidence=_settlement_evidence(),
        request_time=datetime(2026, 12, 18, 16, 0),
    )
    assert code == "INVALID_TIMESTAMP"
    assert ledger == before


def test_settlement_evidence_applies_buy_and_sale_settlement_end_to_end(tmp_path):
    ledger, path = _settlement_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    evidence_path = _write_private_json(
        tmp_path, _settlement_evidence(), name="settlement.json"
    )
    result = readiness.apply_and_save_settlement_evidence(
        path, evidence_path=evidence_path, request_time=REQUEST_TIME
    )
    assert result == {
        "status": "SETTLEMENT_APPLIED",
        "applied_count": 3,
        "skipped_duplicate_count": 0,
    }
    assert path.stat().st_mode & 0o777 == 0o600
    loaded = readiness.load_ledger(path)
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"
    lots = {
        lot["lot_id"]: lot
        for lot in loaded["strategy_lots"]
        if lot["lot_id"].startswith("fill:")
    }
    assert lots["fill:buy-17-a"]["shares"] == 3
    assert lots["fill:buy-17-a"]["unsettled_shares"] == 1
    assert lots["fill:buy-17-b"]["shares"] == 2
    assert lots["fill:buy-17-b"]["unsettled_shares"] == 0
    assert lots["fill:buy-18-c"]["shares"] == 4
    assert lots["fill:buy-18-c"]["unsettled_shares"] == 4
    assert loaded["allocations"]["0"]["pending_sales"] == []
    assert loaded["allocations"]["0"]["unsettled_cash_paise"] == 0
    assert loaded["allocations"]["0"]["cash_paise"] == 25_000_000 + 49_000
    assert loaded["allocations"]["5"]["cash_paise"] == 25_000_000 - 70_000
    assert loaded["allocations"]["10"]["cash_paise"] == 25_000_000 - 20_000
    assert loaded["revision"] == int(before["revision"]) + 3
    doc = _settlement_evidence()
    digest = readiness.canonical_digest(doc)
    assert set(loaded["processed_purchase_settlements"]) == {
        f"docset:{digest}:p:0",
        f"docset:{digest}:p:1",
    }
    assert loaded["settled_sales"]["sell-17-fill"]["settlement_reference"] == (
        f"docset:{digest}:s:0"
    )
    assert len(loaded["purchase_settlement_events"]) == 2
    assert len(loaded["settlement_events"]) == 1
    assert loaded["purchase_settlement_events"][0]["settled_at"] == (
        "2026-12-18T09:00:00+05:30"
    )
    assert loaded["strategy_lots"] != before["strategy_lots"]


def test_settlement_evidence_retry_duplicate_and_save_spy(tmp_path, monkeypatch):
    ledger, path = _settlement_ledger(tmp_path)
    evidence_path = _write_private_json(
        tmp_path, _settlement_evidence(), name="settlement.json"
    )
    loaded_initial = readiness.load_ledger(path)
    expected_digest = readiness.canonical_digest(loaded_initial)
    calls = []
    real_save = readiness.save_ledger

    def spy_save(file_path, ledger_value, **kwargs):
        calls.append((Path(file_path), kwargs.get("expected_digest")))
        return real_save(file_path, ledger_value, **kwargs)

    monkeypatch.setattr(readiness, "save_ledger", spy_save)
    applied = readiness.apply_and_save_settlement_evidence(
        path, evidence_path=evidence_path, request_time=REQUEST_TIME
    )
    assert applied["status"] == "SETTLEMENT_APPLIED"
    assert calls == [(path, expected_digest)]
    saved = readiness.load_ledger(path)
    revision = saved["revision"]
    raw_bytes = path.read_bytes()
    duplicate = readiness.apply_and_save_settlement_evidence(
        path, evidence_path=evidence_path, request_time=REQUEST_TIME
    )
    assert duplicate == {
        "status": "DUPLICATE_SETTLEMENT_IGNORED",
        "applied_count": 0,
        "skipped_duplicate_count": 3,
    }
    assert len(calls) == 1
    assert path.read_bytes() == raw_bytes
    assert readiness.load_ledger(path)["revision"] == revision


def test_settlement_evidence_partial_overlap_sale_conflict_atomic(tmp_path):
    ledger, path = _settlement_ledger(tmp_path)
    evidence_path = _write_private_json(
        tmp_path, _settlement_evidence(), name="settlement.json"
    )
    readiness.apply_and_save_settlement_evidence(
        path, evidence_path=evidence_path, request_time=REQUEST_TIME
    )
    saved = readiness.load_ledger(path)
    raw_bytes = path.read_bytes()
    second_doc = _settlement_evidence(
        statement_reference="settlement-statement-2",
        purchase_settlements=[],
    )
    second_path = _write_private_json(tmp_path, second_doc, name="settlement-2.json")
    code = _has_blocked_error(
        readiness.apply_and_save_settlement_evidence,
        path,
        evidence_path=second_path,
        request_time=REQUEST_TIME,
    )
    assert code == "SETTLEMENT_CONFLICT"
    assert path.read_bytes() == raw_bytes
    assert readiness.load_ledger(path) == saved
    direct = copy.deepcopy(saved)
    direct_before = copy.deepcopy(direct)
    code = _has_blocked_error(
        readiness.reconcile_settlement_evidence,
        direct,
        evidence=second_doc,
        request_time=REQUEST_TIME,
    )
    assert code == "SETTLEMENT_CONFLICT"
    assert direct == direct_before


SETTLEMENT_BATCH_FAILURE_CASES = [
    (
        "excessive_purchase_second_item",
        {
            "purchase_settlements": [
                {"allocation": "5", "symbol": "TCS", "shares": 2},
                {"allocation": "10", "symbol": "TCS", "shares": 3},
            ],
            "sale_settlements": [],
        },
        "PURCHASE_SETTLEMENT_EXCEEDS_UNSETTLED",
    ),
    (
        "same_day_ineligible_purchase",
        {
            "purchase_settlements": [
                {"allocation": "5", "symbol": "INFY", "shares": 1},
            ],
            "sale_settlements": [],
        },
        "PURCHASE_SETTLEMENT_BEFORE_T1",
    ),
    (
        "valid_purchase_then_unknown_sale",
        {
            "purchase_settlements": [
                {"allocation": "5", "symbol": "TCS", "shares": 2},
            ],
            "sale_settlements": [{"fill_id": "missing-fill"}],
        },
        "PENDING_SALE_NOT_FOUND",
    ),
    (
        "valid_sale_then_unknown_sale",
        {
            "purchase_settlements": [],
            "sale_settlements": [
                {"fill_id": "sell-17-fill"},
                {"fill_id": "missing-fill"},
            ],
        },
        "PENDING_SALE_NOT_FOUND",
    ),
]


@pytest.mark.parametrize(
    ("case", "overrides", "expected_code"), SETTLEMENT_BATCH_FAILURE_CASES
)
def test_settlement_evidence_batch_failure_is_atomic(
    tmp_path, case, overrides, expected_code
):
    ledger, path = _settlement_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    raw_bytes = path.read_bytes()
    document = _settlement_evidence(**overrides)
    evidence_path = _write_private_json(tmp_path, document, name=f"{case}.json")
    code = _has_blocked_error(
        readiness.apply_and_save_settlement_evidence,
        path,
        evidence_path=evidence_path,
        request_time=REQUEST_TIME,
    )
    assert code == expected_code
    assert path.read_bytes() == raw_bytes
    assert readiness.load_ledger(path) == before
    direct = copy.deepcopy(ledger)
    direct_before = copy.deepcopy(direct)
    code = _has_blocked_error(
        readiness.reconcile_settlement_evidence,
        direct,
        evidence=document,
        request_time=REQUEST_TIME,
    )
    assert code == expected_code
    assert direct == direct_before


def test_settlement_evidence_different_doc_purchase_exceeds_atomic(tmp_path):
    ledger, path = _settlement_ledger(tmp_path)
    evidence_path = _write_private_json(
        tmp_path, _settlement_evidence(), name="settlement.json"
    )
    readiness.apply_and_save_settlement_evidence(
        path, evidence_path=evidence_path, request_time=REQUEST_TIME
    )
    raw_bytes = path.read_bytes()
    second_doc = _settlement_evidence(
        statement_reference="settlement-statement-2",
        purchase_settlements=[
            {"allocation": "5", "symbol": "TCS", "shares": 3},
        ],
        sale_settlements=[],
    )
    second_path = _write_private_json(tmp_path, second_doc, name="settlement-2.json")
    code = _has_blocked_error(
        readiness.apply_and_save_settlement_evidence,
        path,
        evidence_path=second_path,
        request_time=REQUEST_TIME,
    )
    assert code == "PURCHASE_SETTLEMENT_EXCEEDS_UNSETTLED"
    assert path.read_bytes() == raw_bytes


def _prepare_unsafe_evidence(tmp_path, case):
    tmp_path = _secure_tmp(tmp_path)
    valid_path = _write_private_json(
        tmp_path, _settlement_evidence(), name="valid.json"
    )
    if case == "mode_0644":
        path = tmp_path / "mode.json"
        path.write_text(json.dumps(_settlement_evidence()))
        os.chmod(path, 0o644)
        return path, "UNSAFE_PRIVATE_INPUT"
    if case == "symlink":
        path = tmp_path / "link.json"
        path.symlink_to(valid_path)
        return path, "UNSAFE_PRIVATE_INPUT"
    if case == "hardlink":
        path = tmp_path / "hard.json"
        os.link(valid_path, path)
        return path, "UNSAFE_PRIVATE_INPUT"
    if case == "missing":
        return tmp_path / "missing.json", "PRIVATE_INPUT_MISSING"
    if case == "invalid_json":
        path = tmp_path / "bad.json"
        path.write_text("{bad")
        os.chmod(path, 0o600)
        return path, "PRIVATE_INPUT_INVALID"
    if case == "non_dict_list":
        return _write_private_json(tmp_path, [], name="list.json"), (
            "SETTLEMENT_EVIDENCE_SCHEMA_INVALID"
        )
    if case == "non_dict_str":
        path = tmp_path / "str.json"
        path.write_text(json.dumps("text"))
        os.chmod(path, 0o600)
        return path, "SETTLEMENT_EVIDENCE_SCHEMA_INVALID"
    if case == "directory":
        path = tmp_path / "folder"
        path.mkdir(mode=0o700)
        return path, "UNSAFE_PRIVATE_INPUT"
    if case == "symlink_parent":
        real_dir = tmp_path / "real"
        real_dir.mkdir(mode=0o700)
        _write_private_json(real_dir, _settlement_evidence(), name="inner.json")
        link_dir = tmp_path / "linkdir"
        link_dir.symlink_to(real_dir)
        return link_dir / "inner.json", "UNSAFE_PRIVATE_INPUT"
    raise AssertionError(f"unknown case {case}")


@pytest.mark.parametrize(
    "case",
    [
        "mode_0644",
        "symlink",
        "hardlink",
        "missing",
        "invalid_json",
        "non_dict_list",
        "non_dict_str",
        "directory",
        "symlink_parent",
    ],
)
def test_settlement_evidence_file_security_rejections(tmp_path, case):
    ledger, path = _settlement_ledger(tmp_path)
    raw_bytes = path.read_bytes()
    evidence_path, expected_code = _prepare_unsafe_evidence(tmp_path, case)
    code = _has_blocked_error(
        readiness.apply_and_save_settlement_evidence,
        path,
        evidence_path=evidence_path,
        request_time=REQUEST_TIME,
    )
    assert code == expected_code
    assert path.read_bytes() == raw_bytes


def test_settlement_evidence_wrapper_read_order_and_naive_request(tmp_path):
    ledger, path = _settlement_ledger(tmp_path)
    raw_bytes = path.read_bytes()
    evidence_path = _write_private_json(
        tmp_path, _settlement_evidence(), name="settlement.json"
    )
    code = _has_blocked_error(
        readiness.apply_and_save_settlement_evidence,
        path,
        evidence_path=evidence_path,
        request_time=datetime(2026, 12, 18, 16, 0),
    )
    assert code == "INVALID_TIMESTAMP"
    assert path.read_bytes() == raw_bytes
    missing_ledger = tmp_path / "missing-ledger.json"
    code = _has_blocked_error(
        readiness.apply_and_save_settlement_evidence,
        missing_ledger,
        evidence_path=evidence_path,
        request_time=REQUEST_TIME,
    )
    assert code == "LEDGER_UNAVAILABLE"
    code = _has_blocked_error(
        readiness.apply_and_save_settlement_evidence,
        missing_ledger,
        evidence_path=tmp_path / "missing-evidence.json",
        request_time=REQUEST_TIME,
    )
    assert code == "PRIVATE_INPUT_MISSING"


def test_settlement_evidence_cas_race_preserves_newer_file(tmp_path, monkeypatch):
    ledger, path = _settlement_ledger(tmp_path)
    evidence_path = _write_private_json(
        tmp_path, _settlement_evidence(), name="settlement.json"
    )
    real_reconcile = readiness.reconcile_settlement_evidence
    racing_bytes = {}

    def racing_reconcile(ledger_value, *, evidence, request_time):
        concurrent = readiness.load_ledger(path)
        concurrent["revision"] = int(concurrent["revision"]) + 3
        readiness.save_ledger(path, concurrent)
        racing_bytes["value"] = path.read_bytes()
        return real_reconcile(
            ledger_value, evidence=evidence, request_time=request_time
        )

    monkeypatch.setattr(readiness, "reconcile_settlement_evidence", racing_reconcile)
    code = _has_blocked_error(
        readiness.apply_and_save_settlement_evidence,
        path,
        evidence_path=evidence_path,
        request_time=REQUEST_TIME,
    )
    assert code == "LEDGER_CONCURRENT_MODIFICATION"
    assert path.read_bytes() == racing_bytes["value"]
    concurrent_loaded = readiness.load_ledger(path)
    assert concurrent_loaded["revision"] == int(ledger["revision"]) + 3
    monkeypatch.setattr(readiness, "reconcile_settlement_evidence", real_reconcile)
    retry = readiness.apply_and_save_settlement_evidence(
        path, evidence_path=evidence_path, request_time=REQUEST_TIME
    )
    assert retry["status"] == "SETTLEMENT_APPLIED"
    final = readiness.load_ledger(path)
    assert final["revision"] == int(ledger["revision"]) + 3 + 3
    assert final["allocations"]["0"]["unsettled_cash_paise"] == 0


@pytest.mark.parametrize("sale_day", ["2026-12-17", "2026-12-18"])
def test_settlement_evidence_authoritative_saturday_sale_release(tmp_path, sale_day):
    ledger, _ = _ledger(tmp_path)
    assert (
        _apply_manual_trade(
            ledger,
            trade_id="sell-sat-fill",
            order_id="ord-sell-sat",
            symbol=HOLDING,
            side="SELL",
            shares=5,
            allocation="0",
            price_paise=10_000,
            net_cash_paise=49_000,
            day=sale_day,
            source_receipt="sale-note",
        )["status"]
        == "RECONCILED_FILL_APPLIED"
    )
    saved_path = tmp_path / "ledger.json"
    os.chmod(tmp_path, 0o700)
    readiness.save_ledger(saved_path, ledger)
    document = _settlement_evidence(
        statement_reference="saturday-statement",
        statement_date="2026-12-19",
        settled_at="2026-12-19T10:00:00+05:30",
        purchase_settlements=[],
        sale_settlements=[{"fill_id": "sell-sat-fill"}],
    )
    evidence_path = _write_private_json(tmp_path, document, name="sat.json")
    request = datetime(2026, 12, 19, 16, 0, tzinfo=IST)
    result = readiness.apply_and_save_settlement_evidence(
        saved_path, evidence_path=evidence_path, request_time=request
    )
    assert result == {
        "status": "SETTLEMENT_APPLIED",
        "applied_count": 1,
        "skipped_duplicate_count": 0,
    }
    loaded = readiness.load_ledger(saved_path)
    assert loaded["allocations"]["0"]["pending_sales"] == []
    assert loaded["allocations"]["0"]["unsettled_cash_paise"] == 0
    assert loaded["allocations"]["0"]["cash_paise"] == 25_000_000 + 49_000
    assert loaded["settled_sales"]["sell-sat-fill"]["settlement_reference"] == (
        f"docset:{readiness.canonical_digest(document)}:s:0"
    )


def test_settlement_evidence_same_day_sale_still_before_t1(tmp_path):
    ledger, _ = _ledger(tmp_path)
    _apply_manual_trade(
        ledger,
        trade_id="sell-same-fill",
        order_id="ord-sell-same",
        symbol=HOLDING,
        side="SELL",
        shares=5,
        allocation="0",
        price_paise=10_000,
        net_cash_paise=49_000,
        day="2026-12-18",
        source_receipt="sale-note",
    )
    document = _settlement_evidence(
        purchase_settlements=[],
        sale_settlements=[{"fill_id": "sell-same-fill"}],
    )
    before = copy.deepcopy(ledger)
    code = _has_blocked_error(
        readiness.reconcile_settlement_evidence,
        ledger,
        evidence=document,
        request_time=REQUEST_TIME,
    )
    assert code == "SETTLEMENT_BEFORE_T1"
    assert ledger == before


# ---------------------------------------------------------------------------
# 6. Snapshot-bound buy share settlement only (R4P-06D)
# ---------------------------------------------------------------------------


def test_settlement_from_snapshot_releases_headroom_and_skips_today_lot(tmp_path):
    ledger, path = _snapshot_settlement_ledger(tmp_path)
    snapshot = _snapshot_settlement_snapshot(ledger)
    before = copy.deepcopy(ledger)
    before_snapshot = copy.deepcopy(snapshot)
    result = readiness.reconcile_settlement_from_snapshot(
        ledger, snapshot, request_time=REQUEST_TIME
    )
    assert result == {
        "status": "SETTLEMENT_APPLIED",
        "applied_count": 1,
        "skipped_duplicate_count": 0,
        "skipped": [
            {
                "symbol": "INFY",
                "allocation": "5",
                "reason_code": "PURCHASE_SETTLEMENT_BEFORE_T1",
            }
        ],
    }
    assert snapshot == before_snapshot
    lots = {
        lot["lot_id"]: lot
        for lot in ledger["strategy_lots"]
        if lot["lot_id"].startswith("fill:")
    }
    assert lots["fill:snap-buy-old"]["shares"] == 3
    assert lots["fill:snap-buy-old"]["unsettled_shares"] == 1
    assert lots["fill:snap-buy-today"]["shares"] == 2
    assert lots["fill:snap-buy-today"]["unsettled_shares"] == 2
    digest = snapshot.digest()
    expected_reference = f"snapset:{digest}:5:TCS:2"
    assert set(ledger["processed_purchase_settlements"]) == {expected_reference}
    assert ledger["purchase_settlement_events"][-1] == {
        "allocation": "5",
        "symbol": "TCS",
        "shares": 2,
        "settlement_reference": expected_reference,
        "settled_at": OBSERVED_AT.isoformat(),
    }
    assert ledger["revision"] == int(before["revision"]) + 1
    assert (
        ledger["allocations"]["0"]["pending_sales"]
        == before["allocations"]["0"]["pending_sales"]
    )
    assert ledger["allocations"]["0"]["unsettled_cash_paise"] == 9_900
    assert ledger["allocations"]["0"]["cash_paise"] == 25_000_000
    assert ledger["settled_sales"] == before["settled_sales"]
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    assert readiness.load_ledger(path) == before
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"


def test_settlement_from_snapshot_retry_is_no_changes_and_file_unchanged(tmp_path):
    ledger, path = _snapshot_settlement_ledger(tmp_path)
    snapshot = _snapshot_settlement_snapshot(ledger)
    applied = readiness.reconcile_settlement_from_snapshot(
        ledger, snapshot, request_time=REQUEST_TIME
    )
    assert applied["status"] == "SETTLEMENT_APPLIED"
    readiness.save_ledger(path, ledger)
    raw_bytes = path.read_bytes()
    saved = readiness.load_ledger(path)
    before = copy.deepcopy(saved)
    retry = readiness.reconcile_and_save_snapshot_settlement(
        tmp_path,
        ledger_path=path,
        request_time=REQUEST_TIME,
        snapshot_reader=lambda root, observed_at, account_id: snapshot,
    )
    assert retry["status"] == "SETTLEMENT_NO_CHANGES"
    assert retry["applied_count"] == 0
    assert retry["skipped_duplicate_count"] == 0
    assert {
        (item["symbol"], item["allocation"], item["reason_code"])
        for item in retry["skipped"]
    } == {
        ("INFY", "5", "PURCHASE_SETTLEMENT_BEFORE_T1"),
        ("TCS", "5", "PURCHASE_SETTLEMENT_NOT_IN_BROKER_SETTLED"),
    }
    assert path.read_bytes() == raw_bytes
    assert readiness.load_ledger(path) == before


def test_settlement_from_snapshot_headroom_decrement_across_allocations(tmp_path):
    ledger, _ = _ledger(tmp_path)
    _apply_manual_trade(
        ledger,
        trade_id="multi-a",
        order_id="ord-multi-a",
        symbol="TCS",
        shares=2,
        allocation="5",
        day="2026-12-17",
        source_receipt="multi-note-1",
    )
    _apply_manual_trade(
        ledger,
        trade_id="multi-b",
        order_id="ord-multi-b",
        symbol="TCS",
        shares=3,
        allocation="10",
        day="2026-12-17",
        source_receipt="multi-note-2",
    )
    snapshot = _snapshot_settlement_snapshot(
        ledger,
        tcs_settled=4,
        tcs_unsettled=1,
        infy_settled=0,
        infy_unsettled=0,
    )
    result = readiness.reconcile_settlement_from_snapshot(
        ledger, snapshot, request_time=REQUEST_TIME
    )
    assert result == {
        "status": "SETTLEMENT_APPLIED",
        "applied_count": 2,
        "skipped_duplicate_count": 0,
        "skipped": [],
    }
    lots = {
        lot["lot_id"]: lot
        for lot in ledger["strategy_lots"]
        if lot["lot_id"].startswith("fill:")
    }
    assert lots["fill:multi-a"]["unsettled_shares"] == 0
    assert lots["fill:multi-b"]["unsettled_shares"] == 1
    digest = snapshot.digest()
    assert set(ledger["processed_purchase_settlements"]) == {
        f"snapset:{digest}:5:TCS:2",
        f"snapset:{digest}:10:TCS:2",
    }
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"


def test_settlement_from_snapshot_insufficient_broker_settled_no_release(tmp_path):
    ledger, path = _snapshot_settlement_ledger(tmp_path)
    raw_bytes = path.read_bytes()
    before = copy.deepcopy(ledger)
    snapshot = _snapshot_settlement_snapshot(
        ledger,
        tcs_settled=0,
        tcs_unsettled=3,
        infy_settled=0,
        infy_unsettled=2,
    )
    result = readiness.reconcile_settlement_from_snapshot(
        ledger, snapshot, request_time=REQUEST_TIME
    )
    assert result["status"] == "SETTLEMENT_NO_CHANGES"
    assert result["applied_count"] == 0
    assert result["skipped_duplicate_count"] == 0
    assert {
        (item["symbol"], item["allocation"], item["reason_code"])
        for item in result["skipped"]
    } == {
        ("INFY", "5", "PURCHASE_SETTLEMENT_BEFORE_T1"),
        ("TCS", "5", "PURCHASE_SETTLEMENT_NOT_IN_BROKER_SETTLED"),
    }
    assert ledger == before
    assert path.read_bytes() == raw_bytes


def test_settlement_from_snapshot_symbol_filter_releases_only_requested(tmp_path):
    ledger, _ = _ledger(tmp_path)
    _apply_manual_trade(
        ledger,
        trade_id="filter-tcs",
        order_id="ord-filter-tcs",
        symbol="TCS",
        shares=2,
        allocation="5",
        day="2026-12-17",
        source_receipt="filter-note-1",
    )
    _apply_manual_trade(
        ledger,
        trade_id="filter-infy",
        order_id="ord-filter-infy",
        symbol="INFY",
        shares=2,
        allocation="5",
        day="2026-12-17",
        source_receipt="filter-note-2",
    )
    snapshot = _snapshot_settlement_snapshot(
        ledger,
        tcs_settled=2,
        tcs_unsettled=0,
        infy_settled=2,
        infy_unsettled=0,
    )
    result = readiness.reconcile_settlement_from_snapshot(
        ledger, snapshot, request_time=REQUEST_TIME, symbol="TCS"
    )
    assert result == {
        "status": "SETTLEMENT_APPLIED",
        "applied_count": 1,
        "skipped_duplicate_count": 0,
        "skipped": [],
    }
    lots = {
        lot["lot_id"]: lot
        for lot in ledger["strategy_lots"]
        if lot["lot_id"].startswith("fill:")
    }
    assert lots["fill:filter-tcs"]["unsettled_shares"] == 0
    assert lots["fill:filter-infy"]["unsettled_shares"] == 2
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"


def test_settlement_from_snapshot_isin_mismatch_skips_symbol(tmp_path):
    ledger, _ = _snapshot_settlement_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    rows = _holdings_rows_for_ledger(ledger)
    for row in rows:
        if row["symbol"] == "TCS":
            row["isin"] = SECURITIES["INFY"].isin
    snapshot = _snapshot_settlement_snapshot(
        ledger,
        holdings_rows=rows,
        tcs_settled=2,
        tcs_unsettled=1,
        infy_settled=0,
        infy_unsettled=2,
    )
    result = readiness.reconcile_settlement_from_snapshot(
        ledger, snapshot, request_time=REQUEST_TIME
    )
    assert result["status"] == "SETTLEMENT_NO_CHANGES"
    assert result["applied_count"] == 0
    assert any(
        item["symbol"] == "TCS"
        and item["allocation"] == "5"
        and item["reason_code"] == "SETTLEMENT_ISIN_MISMATCH"
        for item in result["skipped"]
    )
    assert ledger == before


def test_settlement_from_snapshot_holding_missing_skips(tmp_path):
    ledger, _ = _snapshot_settlement_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    rows = [row for row in _holdings_rows_for_ledger(ledger) if row["symbol"] != "TCS"]
    snapshot = _snapshot_settlement_snapshot(
        ledger, holdings_rows=rows, infy_settled=0, infy_unsettled=2
    )
    result = readiness.reconcile_settlement_from_snapshot(
        ledger, snapshot, request_time=REQUEST_TIME
    )
    assert result["status"] == "SETTLEMENT_NO_CHANGES"
    assert result["applied_count"] == 0
    assert any(
        item["symbol"] == "TCS"
        and item["allocation"] == "5"
        and item["reason_code"] == "SETTLEMENT_HOLDING_MISSING"
        for item in result["skipped"]
    )
    assert ledger == before


def test_settlement_from_snapshot_holding_ambiguous_skips(tmp_path):
    ledger, _ = _snapshot_settlement_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    rows = _holdings_rows_for_ledger(ledger)
    rows.append(
        {
            "symbol": "TCS",
            "isin": SECURITIES[OFF_LIST].isin,
            "settled_shares": 0,
            "unsettled_shares": 0,
        }
    )
    snapshot = _snapshot_settlement_snapshot(
        ledger,
        holdings_rows=rows,
        tcs_settled=2,
        tcs_unsettled=1,
        infy_settled=0,
        infy_unsettled=2,
    )
    result = readiness.reconcile_settlement_from_snapshot(
        ledger, snapshot, request_time=REQUEST_TIME
    )
    assert result["status"] == "SETTLEMENT_NO_CHANGES"
    assert result["applied_count"] == 0
    assert any(
        item["symbol"] == "TCS"
        and item["allocation"] == "5"
        and item["reason_code"] == "SETTLEMENT_HOLDING_AMBIGUOUS"
        for item in result["skipped"]
    )
    assert ledger == before


def test_settlement_from_snapshot_invalid_lot_date_skips(tmp_path):
    ledger, _ = _snapshot_settlement_ledger(tmp_path)
    snapshot = _snapshot_settlement_snapshot(ledger)
    for lot in ledger["strategy_lots"]:
        if lot["lot_id"] == "fill:snap-buy-old":
            lot["opened_session"] = "not-a-date"
    before = copy.deepcopy(ledger)
    result = readiness.reconcile_settlement_from_snapshot(
        ledger, snapshot, request_time=REQUEST_TIME
    )
    assert result["status"] == "SETTLEMENT_NO_CHANGES"
    assert result["applied_count"] == 0
    assert any(
        item["symbol"] == "TCS"
        and item["allocation"] == "5"
        and item["reason_code"] == "SETTLEMENT_LOT_DATE_INVALID"
        for item in result["skipped"]
    )
    assert ledger == before


SNAPSHOT_SETTLEMENT_SCOPE_CASES = [
    (
        "holdings_failed",
        "section",
        ("FAILED", "HOLDINGS_DOWN", True, ()),
        "SETTLEMENT_SNAPSHOT_INVALID",
    ),
    (
        "holdings_confirmed_empty",
        "section",
        ("CONFIRMED_EMPTY", None, True, ()),
        "SETTLEMENT_SNAPSHOT_INVALID",
    ),
    (
        "holdings_truncated",
        "section",
        ("TRUNCATED", "HOLDINGS_TRUNCATED", True, ()),
        "SETTLEMENT_SNAPSHOT_INVALID",
    ),
    (
        "holdings_pagination",
        "section",
        ("OK", None, False, ()),
        "SETTLEMENT_SNAPSHOT_INVALID",
    ),
    (
        "holdings_limitation",
        "section",
        ("OK", "HOLDINGS_PARTIAL", True, ()),
        "SETTLEMENT_SNAPSHOT_INVALID",
    ),
    ("holdings_rows_non_mapping", "rows", ("bad-row",), "SETTLEMENT_SNAPSHOT_INVALID"),
    (
        "settled_negative",
        "row_field",
        ("settled_shares", -1),
        "SETTLEMENT_SNAPSHOT_INVALID",
    ),
    (
        "settled_str",
        "row_field",
        ("settled_shares", "2"),
        "SETTLEMENT_SNAPSHOT_INVALID",
    ),
    (
        "settled_none",
        "row_field",
        ("settled_shares", None),
        "SETTLEMENT_SNAPSHOT_INVALID",
    ),
    (
        "unsettled_negative",
        "row_field",
        ("unsettled_shares", -1),
        "SETTLEMENT_SNAPSHOT_INVALID",
    ),
    (
        "unsettled_str",
        "row_field",
        ("unsettled_shares", "1"),
        "SETTLEMENT_SNAPSHOT_INVALID",
    ),
    (
        "unsettled_none",
        "row_field",
        ("unsettled_shares", None),
        "SETTLEMENT_SNAPSHOT_INVALID",
    ),
    (
        "account_mismatch",
        "override",
        {"account_id": "other-account"},
        "SETTLEMENT_ACCOUNT_MISMATCH",
    ),
    (
        "returned_account",
        "override",
        {"returned_account_ids": ("other-account",)},
        "SETTLEMENT_ACCOUNT_MISMATCH",
    ),
    (
        "observed_future",
        "observed",
        REQUEST_TIME + timedelta(hours=1),
        "SETTLEMENT_SNAPSHOT_INVALID",
    ),
    (
        "observed_stale",
        "observed",
        datetime(2026, 12, 17, 15, 45, tzinfo=IST),
        "SETTLEMENT_SNAPSHOT_INVALID",
    ),
    (
        "observed_naive",
        "observed",
        datetime(2026, 12, 18, 15, 45),
        "SETTLEMENT_SNAPSHOT_INVALID",
    ),
    ("naive_request", "normal", None, "INVALID_TIMESTAMP"),
]


def _settlement_scope_snapshot(ledger, kind, value):
    if kind == "section":
        status, limitation, pagination, limitations = value
        rows = (
            ()
            if status in {"FAILED", "CONFIRMED_EMPTY"}
            else tuple(_holdings_rows_for_ledger(ledger))
        )
        section = readiness.SectionRead(
            status=status,
            rows=rows,
            pagination_complete=pagination,
            limitation=limitation,
            limitations=tuple(limitations),
        )
        return _snapshot_for_ledger(ledger, holdings=section)
    if kind == "rows":
        return _snapshot_for_ledger(
            ledger, holdings=readiness.SectionRead(status="OK", rows=value)
        )
    if kind == "row_field":
        rows = _holdings_rows_for_ledger(ledger)
        field, field_value = value
        rows[0][field] = field_value
        return _snapshot_for_ledger(
            ledger, holdings=readiness.SectionRead(status="OK", rows=tuple(rows))
        )
    if kind == "override":
        return _snapshot_for_ledger(ledger, **value)
    if kind == "observed":
        return _snapshot_for_ledger(ledger, observed_at=value)
    return _snapshot_for_ledger(ledger)


@pytest.mark.parametrize(
    ("case", "kind", "value", "expected_code"), SNAPSHOT_SETTLEMENT_SCOPE_CASES
)
def test_settlement_from_snapshot_scope_rejections(
    tmp_path, case, kind, value, expected_code
):
    ledger, _ = _ledger(tmp_path)
    before = copy.deepcopy(ledger)
    snapshot = _settlement_scope_snapshot(ledger, kind, value)
    request_time = (
        datetime(2026, 12, 18, 16, 0) if case == "naive_request" else REQUEST_TIME
    )
    code = _has_blocked_error(
        readiness.reconcile_settlement_from_snapshot,
        ledger,
        snapshot,
        request_time=request_time,
    )
    assert code == expected_code
    assert ledger == before


@pytest.mark.parametrize("symbol", ["", "   ", " TCS", "TCS ", 123])
def test_settlement_from_snapshot_invalid_symbol(tmp_path, symbol):
    ledger, _ = _snapshot_settlement_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    snapshot = _snapshot_settlement_snapshot(ledger)
    code = _has_blocked_error(
        readiness.reconcile_settlement_from_snapshot,
        ledger,
        snapshot,
        request_time=REQUEST_TIME,
        symbol=symbol,
    )
    assert code == "SETTLEMENT_SYMBOL_INVALID"
    assert ledger == before


def test_settlement_from_snapshot_never_releases_sale_cash(tmp_path, monkeypatch):
    ledger, _ = _snapshot_settlement_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    huge_funds = _funds(
        available_paise=999_999_999,
        net_paise=999_999_999,
        withdrawable_paise=999_999_999,
        unsettled_credit_paise=0,
    )
    snapshot = _snapshot_settlement_snapshot(ledger, funds=huge_funds)

    def fail_sale(*args, **kwargs):
        raise AssertionError("snapshot settlement must never settle pending sales")

    monkeypatch.setattr(readiness, "settle_pending_sale", fail_sale)
    result = readiness.reconcile_settlement_from_snapshot(
        ledger, snapshot, request_time=REQUEST_TIME
    )
    assert result["status"] == "SETTLEMENT_APPLIED"
    assert result["applied_count"] == 1
    assert (
        ledger["allocations"]["0"]["pending_sales"]
        == before["allocations"]["0"]["pending_sales"]
    )
    assert ledger["allocations"]["0"]["unsettled_cash_paise"] == 9_900
    assert ledger["allocations"]["0"]["cash_paise"] == 25_000_000
    assert ledger["settled_sales"] == before["settled_sales"]
    assert ledger["settlement_events"] == before["settlement_events"]
    assert "sell-snapshot" not in ledger["settled_sales"]


def test_reconcile_and_save_snapshot_settlement_wrapper_retry_and_cas(tmp_path):
    ledger, path = _snapshot_settlement_ledger(tmp_path)
    snapshot = _snapshot_settlement_snapshot(ledger)
    result = readiness.reconcile_and_save_snapshot_settlement(
        tmp_path,
        ledger_path=path,
        request_time=REQUEST_TIME,
        snapshot_reader=lambda root, observed_at, account_id: snapshot,
    )
    assert result["status"] == "SETTLEMENT_APPLIED"
    assert result["applied_count"] == 1
    assert path.stat().st_mode & 0o777 == 0o600
    loaded = readiness.load_ledger(path)
    assert loaded["revision"] == int(ledger["revision"]) + 1
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"
    raw_bytes = path.read_bytes()
    retry = readiness.reconcile_and_save_snapshot_settlement(
        tmp_path,
        ledger_path=path,
        request_time=REQUEST_TIME,
        snapshot_reader=lambda root, observed_at, account_id: snapshot,
    )
    assert retry["status"] == "SETTLEMENT_NO_CHANGES"
    assert retry["applied_count"] == 0
    assert path.read_bytes() == raw_bytes
    fresh = tmp_path / "race"
    fresh.mkdir(mode=0o700)
    ledger2, path2 = _snapshot_settlement_ledger(fresh)
    snapshot2 = _snapshot_settlement_snapshot(ledger2)
    racing_bytes = {}

    def racing_reader(root, observed_at, account_id):
        concurrent = readiness.load_ledger(path2)
        concurrent["revision"] = int(concurrent["revision"]) + 4
        readiness.save_ledger(path2, concurrent)
        racing_bytes["value"] = path2.read_bytes()
        return snapshot2

    code = _has_blocked_error(
        readiness.reconcile_and_save_snapshot_settlement,
        fresh,
        ledger_path=path2,
        request_time=REQUEST_TIME,
        snapshot_reader=racing_reader,
    )
    assert code == "LEDGER_CONCURRENT_MODIFICATION"
    assert path2.read_bytes() == racing_bytes["value"]
    retry2 = readiness.reconcile_and_save_snapshot_settlement(
        fresh,
        ledger_path=path2,
        request_time=REQUEST_TIME,
        snapshot_reader=lambda root, observed_at, account_id: snapshot2,
    )
    assert retry2["status"] == "SETTLEMENT_APPLIED"
    final = readiness.load_ledger(path2)
    assert final["revision"] == int(ledger2["revision"]) + 4 + 1


def test_snapshot_settlement_wrapper_missing_ledger_before_root_and_reader(tmp_path):
    reader_calls = []

    def reader(root, observed_at, account_id):
        reader_calls.append(root)
        raise AssertionError("snapshot reader must not run for missing ledger")

    code = _has_blocked_error(
        readiness.reconcile_and_save_snapshot_settlement,
        tmp_path / "missing-root",
        ledger_path=tmp_path / "missing-ledger.json",
        request_time=REQUEST_TIME,
        snapshot_reader=reader,
    )
    assert code == "LEDGER_UNAVAILABLE"
    assert reader_calls == []


def test_review_settlement_reconciliation_flags_settled_overstatement(tmp_path):
    ledger, _ = _snapshot_settlement_ledger(tmp_path)
    base_snapshot = _snapshot_settlement_snapshot(ledger)
    readiness.reconcile_settlement_from_snapshot(
        ledger, base_snapshot, request_time=REQUEST_TIME
    )
    matched_snapshot = _snapshot_settlement_snapshot(
        ledger,
        tcs_settled=2,
        tcs_unsettled=1,
        infy_settled=0,
        infy_unsettled=2,
    )
    review = _review_for(ledger, matched_snapshot)
    assert review["assessment_status"] == "VERIFIED_REVIEW", review["blockers"]
    assert "LEDGER_SETTLED_SHARES_EXCEED_BROKER" not in review["blockers"]
    settlement_rec = review["settlement_reconciliation"]
    assert set(settlement_rec) == {
        "holdings_status",
        "symbols",
        "pending_sale_items",
        "pending_sale_count",
        "blockers",
    }
    assert settlement_rec["holdings_status"] == "OK"
    assert settlement_rec["pending_sale_count"] == 1
    assert settlement_rec["pending_sale_items"] == [
        {
            "fill_id": "sell-snapshot",
            "allocation": "0",
            "symbol": HOLDING,
            "shares": 1,
            "net_cash_paise": 9_900,
            "session": "2026-12-17",
        }
    ]
    tcs_entry = next(row for row in settlement_rec["symbols"] if row["symbol"] == "TCS")
    assert tcs_entry == {
        "symbol": "TCS",
        "ledger_strategy_shares": 3,
        "ledger_strategy_settled_shares": 2,
        "ledger_strategy_unsettled_shares": 1,
        "ledger_external_shares": 0,
        "broker_settled_shares": 2,
        "broker_unsettled_shares": 1,
        "settled_headroom_shares": 0,
        "broker_present": True,
    }
    unresolved = review["unresolved_activity"]
    assert unresolved["pending_sale_count"] == 1
    assert unresolved["unsettled_strategy_shares_total"] == 3
    assert unresolved["has_unresolved"] is True
    text = readiness.render_report_text(review)
    assert "## Unresolved activity and ambiguous fills" in text
    assert "pending_sale_count" in text
    assert "## GTT reconciliation" not in text
    assert "## Pending real strategy order reconciliation" not in text
    overstatement_snapshot = _snapshot_settlement_snapshot(
        ledger,
        tcs_settled=0,
        tcs_unsettled=3,
        infy_settled=0,
        infy_unsettled=2,
    )
    blocked = _review_for(ledger, overstatement_snapshot)
    assert blocked["assessment_status"] == "BLOCKED"
    assert "LEDGER_SETTLED_SHARES_EXCEED_BROKER" in blocked["blockers"]
    assert (
        "LEDGER_SETTLED_SHARES_EXCEED_BROKER"
        in blocked["settlement_reconciliation"]["blockers"]
    )
    over_entry = next(
        row
        for row in blocked["settlement_reconciliation"]["symbols"]
        if row["symbol"] == "TCS"
    )
    assert over_entry["ledger_strategy_settled_shares"] == 2
    assert over_entry["broker_settled_shares"] == 0
    assert over_entry["settled_headroom_shares"] == 0


def test_reconcile_settlement_state_without_ledger_exact_shape():
    snapshot = _snapshot()
    result = readiness._reconcile_settlement_state(None, snapshot)
    assert result == {
        "holdings_status": "OK",
        "symbols": [],
        "pending_sale_items": [],
        "pending_sale_count": 0,
        "blockers": [],
    }


def test_reconcile_settlement_state_is_pure(tmp_path):
    ledger, _ = _snapshot_settlement_ledger(tmp_path)
    snapshot = _snapshot_settlement_snapshot(ledger)
    before_ledger = copy.deepcopy(ledger)
    before_snapshot = copy.deepcopy(snapshot)
    result = readiness._reconcile_settlement_state(ledger, snapshot)
    assert result["pending_sale_count"] == 1
    assert {row["symbol"] for row in result["symbols"]} >= {"TCS", "INFY"}
    assert ledger == before_ledger
    assert snapshot == before_snapshot


# ---------------------------------------------------------------------------
# 7. Ambiguous fills, unresolved activity, strategy trade wrapper and recheck
#    (R4P-06E / R4P-06F)
# ---------------------------------------------------------------------------


def test_unresolved_activity_clean_report_keys_and_no_new_sections(tmp_path):
    ledger, _ = _ledger(tmp_path)
    snapshot = _snapshot_for_ledger(ledger)
    before = copy.deepcopy(ledger)
    before_snapshot = copy.deepcopy(snapshot)
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "VERIFIED_REVIEW", review["blockers"]
    assert set(review["gtt_reconciliation"]) == {
        "gtts_status",
        "pagination_complete",
        "section_readable",
        "broker_active_count",
        "ledger_gtt_count",
        "rules",
        "locked_sell_shares_by_symbol",
        "external_shares_by_symbol",
        "buy_gtt_commitments",
        "blockers",
    }
    assert set(review["order_reconciliation"]) == {
        "orders_status",
        "pagination_complete",
        "section_readable",
        "real_open_ledger_count",
        "skipped_simulated_open_count",
        "pending_orders",
        "untracked_open_broker_orders",
        "blockers",
    }
    assert set(review["settlement_reconciliation"]) == {
        "holdings_status",
        "symbols",
        "pending_sale_items",
        "pending_sale_count",
        "blockers",
    }
    unresolved = review["unresolved_activity"]
    assert set(unresolved) == {
        "ambiguous_fills",
        "unresolved_order_count",
        "unresolved_gtt_count",
        "pending_sale_count",
        "unsettled_strategy_shares_total",
        "has_unresolved",
    }
    assert unresolved == {
        "ambiguous_fills": [],
        "unresolved_order_count": 0,
        "unresolved_gtt_count": 0,
        "pending_sale_count": 0,
        "unsettled_strategy_shares_total": 0,
        "has_unresolved": False,
    }
    text = readiness.render_report_text(review)
    assert "## GTT reconciliation" not in text
    assert "## Pending real strategy order reconciliation" not in text
    assert "## Unresolved activity and ambiguous fills" not in text
    assert "## Manual vs strategy trade classification" not in text
    assert ledger == before
    assert snapshot == before_snapshot


def _external_activity(activity_id, trade_id, shares=1):
    return {
        "event_id": activity_id,
        "trade_id": trade_id,
        "managed_by": "EXTERNAL",
        "side": "SELL",
        "symbol": EXTERNAL,
        "isin": SECURITIES[EXTERNAL].isin,
        "shares": shares,
        "source_receipt": "manual-external-note",
    }


def test_unresolved_activity_lists_unattributed_and_conflict_fills(tmp_path):
    ledger, _ = _ledger(tmp_path)
    assert (
        _apply_manual_trade(
            ledger,
            trade_id="strat-1",
            order_id="o-strat",
            symbol="TCS",
            shares=2,
            allocation="0",
            net_cash_paise=20_000,
            day="2026-12-18",
            source_receipt="note-strat",
        )["status"]
        == "RECONCILED_FILL_APPLIED"
    )
    readiness.apply_external_activity(ledger, _external_activity("ev-ext", "ext-1"))
    readiness.apply_external_activity(
        ledger, _external_activity("ev-conflict", "conflict-1")
    )
    ledger["processed_fills"]["conflict-1"] = {
        "digest": "synthetic",
        "fill": {"fill_id": "conflict-1"},
    }
    trade_rows = (
        _trade_row("strat-1", "o-strat", symbol="TCS", quantity=2),
        _trade_row("ext-1", "o-ext", symbol=EXTERNAL, side="SELL", quantity=1),
        _trade_row("unattrib-1", "o-unattr", symbol=OFF_LIST, quantity=1),
        _trade_row("conflict-1", "o-conf", symbol=HOLDING, quantity=1),
    )
    order_rows = tuple(
        _order_row(
            row["order_id"],
            symbol=row["symbol"],
            side=row["side"],
            status="COMPLETE",
            quantity=row["quantity"],
            filled_quantity=row["quantity"],
            pending_quantity=0,
        )
        for row in trade_rows
    )
    snapshot = _snapshot_for_ledger(
        ledger,
        trades=readiness.SectionRead(status="OK", rows=trade_rows),
        orders=_orders_section(order_rows),
    )
    before = copy.deepcopy(ledger)
    review = _review_for(ledger, snapshot)
    assert ledger == before
    assert review["assessment_status"] == "BLOCKED"
    assert "TRADE_OWNERSHIP_CONFLICT" in review["blockers"]
    assert "UNRECONCILED_MANUAL_TRADES_PRESENT" in review["blockers"]
    manual = review["manual_activity"]
    assert manual["strategy_count"] == 1
    assert manual["external_count"] == 1
    assert manual["unattributed_count"] == 1
    assert manual["conflict_count"] == 1
    assert manual["ownership_conflict"] is True
    assert [row["classification"] for row in manual["trades"]] == [
        "STRATEGY",
        "EXTERNAL",
        "UNATTRIBUTED",
        "CONFLICT",
    ]
    unresolved = review["unresolved_activity"]
    ambiguous = unresolved["ambiguous_fills"]
    assert [row["trade_id"] for row in ambiguous] == ["unattrib-1", "conflict-1"]
    assert ambiguous == [
        {
            "trade_id": "unattrib-1",
            "order_id": "o-unattr",
            "symbol": OFF_LIST,
            "side": "BUY",
            "quantity": 1,
            "classification": "UNATTRIBUTED",
            "resolution_paths": RESOLUTION_PATHS,
        },
        {
            "trade_id": "conflict-1",
            "order_id": "o-conf",
            "symbol": HOLDING,
            "side": "BUY",
            "quantity": 1,
            "classification": "CONFLICT",
            "resolution_paths": RESOLUTION_PATHS,
        },
    ]
    assert unresolved["unresolved_order_count"] == 0
    assert unresolved["unresolved_gtt_count"] == 0
    assert unresolved["pending_sale_count"] == 0
    assert unresolved["unsettled_strategy_shares_total"] == 2
    assert unresolved["has_unresolved"] is True
    assert review["manual_entry_table"] == []
    text = readiness.render_report_text(review)
    assert "## Unresolved activity and ambiguous fills" in text
    assert "## Manual vs strategy trade classification" in text
    assert "## GTT reconciliation" not in text
    assert "## Pending real strategy order reconciliation" not in text
    assert "ambiguous_fills" in text
    assert "Resolution" in text
    assert "reconcile-external-trade" in text
    assert "reconcile-strategy-trade" in text
    assert "unattrib-1" in text
    assert "conflict-1" in text
    for path in RESOLUTION_PATHS:
        assert path in text


def test_manual_strategy_section_renders_without_unresolved_section(tmp_path):
    ledger, _ = _ledger(tmp_path)
    ledger["processed_fills"]["strat-inj"] = {
        "digest": "synthetic",
        "fill": {"fill_id": "strat-inj"},
    }
    trade_row = _trade_row("strat-inj", "o-inj", symbol=HOLDING, quantity=1)
    order_row = _order_row(
        "o-inj",
        symbol=HOLDING,
        status="COMPLETE",
        quantity=1,
        filled_quantity=1,
        pending_quantity=0,
    )
    snapshot = _snapshot_for_ledger(
        ledger,
        trades=readiness.SectionRead(status="OK", rows=(trade_row,)),
        orders=_orders_section((order_row,)),
    )
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "VERIFIED_REVIEW", review["blockers"]
    assert review["manual_activity"]["strategy_count"] == 1
    assert review["unresolved_activity"]["has_unresolved"] is False
    text = readiness.render_report_text(review)
    assert "## Manual vs strategy trade classification" in text
    assert "## Unresolved activity and ambiguous fills" not in text
    assert "strat-inj" in text


def _unresolved_unit_case(case):
    base_manual = {"trades": []}
    base_gtt = {"rules": []}
    base_order = {"pending_orders": []}
    base_settlement = {"pending_sale_count": 0, "symbols": []}
    if case == "empty":
        return base_manual, base_gtt, base_order, base_settlement
    if case == "ambiguous_fills":
        return (
            {
                "trades": [
                    {
                        "trade_id": "t1",
                        "order_id": "o1",
                        "symbol": "TCS",
                        "side": "BUY",
                        "quantity": 1,
                        "classification": "UNATTRIBUTED",
                    },
                    {
                        "trade_id": "t2",
                        "order_id": "o2",
                        "symbol": "TCS",
                        "side": "BUY",
                        "quantity": 1,
                        "classification": "CONFLICT",
                    },
                    {
                        "trade_id": "t3",
                        "order_id": "o3",
                        "symbol": "TCS",
                        "side": "BUY",
                        "quantity": 1,
                        "classification": "STRATEGY",
                    },
                ]
            },
            base_gtt,
            base_order,
            base_settlement,
        )
    if case == "unresolved_order":
        return (
            base_manual,
            base_gtt,
            {
                "pending_orders": [
                    {"classification": "STATUS_CHANGE"},
                    {"classification": "MATCHED_OPEN"},
                ]
            },
            base_settlement,
        )
    if case == "matched_open_order":
        return (
            base_manual,
            base_gtt,
            {"pending_orders": [{"classification": "MATCHED_OPEN"}]},
            base_settlement,
        )
    if case == "unresolved_gtt":
        return (
            base_manual,
            {
                "rules": [
                    {"classification": "STATUS_CHANGE"},
                    {"classification": "MATCHED"},
                    {"classification": "UNRECORDED_TERMINAL"},
                ]
            },
            base_order,
            base_settlement,
        )
    if case == "pending_sale":
        return (
            base_manual,
            base_gtt,
            base_order,
            {"pending_sale_count": 2, "symbols": []},
        )
    if case == "unsettled_shares":
        return (
            base_manual,
            base_gtt,
            base_order,
            {
                "pending_sale_count": 0,
                "symbols": [
                    {"ledger_strategy_unsettled_shares": 3},
                    {"ledger_strategy_unsettled_shares": 2},
                ],
            },
        )
    return (
        base_manual,
        base_gtt,
        base_order,
        {
            "pending_sale_count": 0,
            "symbols": [{"ledger_strategy_unsettled_shares": 0}],
        },
    )


@pytest.mark.parametrize(
    (
        "case",
        "expected_ambiguous",
        "expected_order",
        "expected_gtt",
        "expected_sale",
        "expected_shares",
        "expected_has",
    ),
    [
        ("empty", 0, 0, 0, 0, 0, False),
        ("ambiguous_fills", 2, 0, 0, 0, 0, True),
        ("unresolved_order", 0, 1, 0, 0, 0, True),
        ("matched_open_order", 0, 0, 0, 0, 0, False),
        ("unresolved_gtt", 0, 0, 1, 0, 0, True),
        ("pending_sale", 0, 0, 0, 2, 0, True),
        ("unsettled_shares", 0, 0, 0, 0, 5, True),
        ("zero_unsettled", 0, 0, 0, 0, 0, False),
    ],
)
def test_build_unresolved_activity_unit_matrix(
    case,
    expected_ambiguous,
    expected_order,
    expected_gtt,
    expected_sale,
    expected_shares,
    expected_has,
):
    manual, gtt, order, settlement = _unresolved_unit_case(case)
    result = readiness._build_unresolved_activity(None, manual, gtt, order, settlement)
    assert set(result) == {
        "ambiguous_fills",
        "unresolved_order_count",
        "unresolved_gtt_count",
        "pending_sale_count",
        "unsettled_strategy_shares_total",
        "has_unresolved",
    }
    assert len(result["ambiguous_fills"]) == expected_ambiguous
    assert result["unresolved_order_count"] == expected_order
    assert result["unresolved_gtt_count"] == expected_gtt
    assert result["pending_sale_count"] == expected_sale
    assert result["unsettled_strategy_shares_total"] == expected_shares
    assert result["has_unresolved"] is expected_has
    for row in result["ambiguous_fills"]:
        assert row["resolution_paths"] == RESOLUTION_PATHS


def _strategy_trade_fixture():
    trade = {
        "trade_id": "cli-strat-1",
        "order_id": "cli-order-1",
        "symbol": "TCS",
        "side": "BUY",
        "quantity": 2,
        "price_paise": 10_000,
        "exchange": "NSE",
    }
    trade_row = _trade_row(
        "cli-strat-1",
        "cli-order-1",
        symbol="TCS",
        side="BUY",
        quantity=2,
        price_paise=10_000,
        day="2026-12-18",
    )
    order_row = _order_row(
        "cli-order-1",
        symbol="TCS",
        side="BUY",
        status="COMPLETE",
        quantity=2,
        filled_quantity=2,
        pending_quantity=0,
        price_paise=10_000,
        day="2026-12-18",
    )
    snapshot = _snapshot(
        trades=readiness.SectionRead(status="OK", rows=(trade_row,)),
        orders=_orders_section((order_row,)),
    )
    return trade, trade_row, order_row, snapshot


def test_reconcile_strategy_trade_checked_clears_unattributed_blocker(tmp_path):
    ledger, _ = _ledger(tmp_path)
    trade, trade_row, order_row, snapshot = _strategy_trade_fixture()
    before_review = _review_for(ledger, snapshot)
    assert before_review["assessment_status"] == "BLOCKED"
    assert before_review["blockers"] == ["UNRECONCILED_MANUAL_TRADES_PRESENT"]
    before = copy.deepcopy(ledger)
    result = readiness.reconcile_strategy_trade_checked(
        ledger,
        trade=trade,
        allocation="0",
        isin=SECURITIES["TCS"].isin,
        net_cash_paise=20_040,
        source_receipt="contract-cli-1",
        snapshot=snapshot,
        request_time=REQUEST_TIME,
    )
    assert result == {
        "status": "RECONCILED_FILL_APPLIED",
        "fill_id": "cli-strat-1",
    }
    assert ledger["orders"][0]["session"] == "2026-12-18"
    assert ledger["strategy_lots"][-1]["opened_session"] == "2026-12-18"
    assert ledger["strategy_lots"][-1]["fill_id"] == "cli-strat-1"
    assert ledger["strategy_lots"][-1]["unsettled_shares"] == 2
    assert ledger["allocations"]["0"]["cash_paise"] == ALLOCATION_CASH - 20_040
    assert ledger["revision"] == int(before["revision"]) + 2
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    after_snapshot = _snapshot_for_ledger(
        ledger,
        trades=readiness.SectionRead(status="OK", rows=(trade_row,)),
        orders=_orders_section((order_row,)),
    )
    after_review = _review_for(ledger, after_snapshot)
    assert after_review["assessment_status"] == "VERIFIED_REVIEW"
    assert after_review["blockers"] == []
    assert "UNRECONCILED_MANUAL_TRADES_PRESENT" not in after_review["blockers"]
    assert after_review["manual_activity"]["trades"][0]["classification"] == (
        "STRATEGY"
    )
    assert after_review["unresolved_activity"]["ambiguous_fills"] == []
    duplicate_before = copy.deepcopy(ledger)
    duplicate = readiness.reconcile_strategy_trade_checked(
        ledger,
        trade=trade,
        allocation="0",
        isin=SECURITIES["TCS"].isin,
        net_cash_paise=20_040,
        source_receipt="contract-cli-1",
        snapshot=snapshot,
        request_time=REQUEST_TIME,
    )
    assert duplicate == {
        "status": "DUPLICATE_FILL_IGNORED",
        "fill_id": "cli-strat-1",
    }
    assert ledger == duplicate_before


@pytest.mark.parametrize("independent", ["cash", "open_order", "shares"])
def test_strategy_trade_reconciliation_preserves_independent_blockers(
    tmp_path, independent
):
    ledger, _ = _ledger(tmp_path)
    trade, trade_row, order_row, snapshot = _strategy_trade_fixture()
    readiness.reconcile_strategy_trade_checked(
        ledger,
        trade=trade,
        allocation="0",
        isin=SECURITIES["TCS"].isin,
        net_cash_paise=20_040,
        source_receipt="contract-cli-1",
        snapshot=snapshot,
        request_time=REQUEST_TIME,
    )
    orders = [order_row]
    funds = None
    holdings_rows = None
    expected_blocker = "LEDGER_CASH_MISMATCH"
    if independent == "cash":
        funds = _funds()
    elif independent == "open_order":
        orders.append(
            _order_row(
                "extra-open",
                symbol=OFF_LIST,
                side="SELL",
                status="OPEN",
                quantity=1,
                filled_quantity=0,
                pending_quantity=1,
                price_paise=10_000,
            )
        )
        expected_blocker = "OPEN_ORDER"
    else:
        holdings_rows = [
            row for row in _holdings_rows_for_ledger(ledger) if row["symbol"] != "TCS"
        ]
        expected_blocker = "LEDGER_BROKER_MISMATCH"
    snapshot = _snapshot_for_ledger(
        ledger,
        trades=readiness.SectionRead(status="OK", rows=(trade_row,)),
        orders=_orders_section(orders),
        funds=funds,
        holdings_rows=holdings_rows,
    )
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert expected_blocker in review["blockers"]
    assert "UNRECONCILED_MANUAL_TRADES_PRESENT" not in review["blockers"]
    assert review["manual_activity"]["trades"][0]["classification"] == "STRATEGY"
    assert review["unresolved_activity"]["ambiguous_fills"] == []


def test_reconcile_strategy_trade_checked_replay_failure_is_atomic(
    tmp_path, monkeypatch
):
    ledger, _ = _ledger(tmp_path)
    trade, _, _, snapshot = _strategy_trade_fixture()
    before = copy.deepcopy(ledger)

    def failing_replay(*args, **kwargs):
        return {
            "status": "REPLAY_MISMATCH",
            "differences": ["synthetic"],
            "events": 0,
        }

    monkeypatch.setattr(readiness, "replay_ledger", failing_replay)
    code = _has_blocked_error(
        readiness.reconcile_strategy_trade_checked,
        ledger,
        trade=trade,
        allocation="0",
        isin=SECURITIES["TCS"].isin,
        net_cash_paise=20_040,
        source_receipt="contract-cli-1",
        snapshot=snapshot,
        request_time=REQUEST_TIME,
    )
    assert code == "LEDGER_REPLAY_MISMATCH"
    assert ledger == before


def test_reconcile_strategy_trade_checked_evidence_failure_is_atomic(tmp_path):
    ledger, _ = _ledger(tmp_path)
    trade, _, _, snapshot = _strategy_trade_fixture()
    before = copy.deepcopy(ledger)
    code = _has_blocked_error(
        readiness.reconcile_strategy_trade_checked,
        ledger,
        trade=trade,
        allocation="0",
        isin=SECURITIES["TCS"].isin,
        net_cash_paise=20_000,
        source_receipt="",
        snapshot=snapshot,
        request_time=REQUEST_TIME,
    )
    assert code == "MANUAL_TRADE_EVIDENCE_INVALID"
    assert ledger == before


def test_reconcile_and_save_strategy_trade_wrapper_duplicate_and_cas(tmp_path):
    ledger, path = _ledger(tmp_path)
    trade, trade_row, order_row, snapshot = _strategy_trade_fixture()
    result = readiness.reconcile_and_save_strategy_trade(
        tmp_path,
        ledger_path=path,
        trade=trade,
        allocation="0",
        isin=SECURITIES["TCS"].isin,
        net_cash_paise=20_040,
        source_receipt="contract-cli-1",
        request_time=REQUEST_TIME,
        snapshot_reader=lambda root, observed_at, account_id: snapshot,
    )
    assert result == {
        "status": "RECONCILED_FILL_APPLIED",
        "fill_id": "cli-strat-1",
    }
    assert path.stat().st_mode & 0o777 == 0o600
    loaded = readiness.load_ledger(path)
    assert loaded["strategy_lots"][-1]["fill_id"] == "cli-strat-1"
    assert loaded["orders"][0]["order_id"] == "cli-order-1"
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"
    raw_bytes = path.read_bytes()
    retry = readiness.reconcile_and_save_strategy_trade(
        tmp_path,
        ledger_path=path,
        trade=trade,
        allocation="0",
        isin=SECURITIES["TCS"].isin,
        net_cash_paise=20_040,
        source_receipt="contract-cli-1",
        request_time=REQUEST_TIME,
        snapshot_reader=lambda root, observed_at, account_id: snapshot,
    )
    assert retry == {"status": "DUPLICATE_FILL_IGNORED", "fill_id": "cli-strat-1"}
    assert path.read_bytes() == raw_bytes
    fresh = tmp_path / "race"
    fresh.mkdir(mode=0o700)
    ledger2, path2 = _ledger(fresh)
    racing_bytes = {}

    def racing_reader(root, observed_at, account_id):
        concurrent = readiness.load_ledger(path2)
        concurrent["revision"] = int(concurrent["revision"]) + 6
        readiness.save_ledger(path2, concurrent)
        racing_bytes["value"] = path2.read_bytes()
        return snapshot

    code = _has_blocked_error(
        readiness.reconcile_and_save_strategy_trade,
        fresh,
        ledger_path=path2,
        trade=trade,
        allocation="0",
        isin=SECURITIES["TCS"].isin,
        net_cash_paise=20_040,
        source_receipt="contract-cli-1",
        request_time=REQUEST_TIME,
        snapshot_reader=racing_reader,
    )
    assert code == "LEDGER_CONCURRENT_MODIFICATION"
    assert path2.read_bytes() == racing_bytes["value"]
    retry2 = readiness.reconcile_and_save_strategy_trade(
        fresh,
        ledger_path=path2,
        trade=trade,
        allocation="0",
        isin=SECURITIES["TCS"].isin,
        net_cash_paise=20_040,
        source_receipt="contract-cli-1",
        request_time=REQUEST_TIME,
        snapshot_reader=lambda root, observed_at, account_id: snapshot,
    )
    assert retry2["status"] == "RECONCILED_FILL_APPLIED"
    final = readiness.load_ledger(path2)
    assert final["revision"] == int(ledger2["revision"]) + 6 + 2
    assert final["strategy_lots"][-1]["fill_id"] == "cli-strat-1"


def test_reconcile_and_save_strategy_trade_replay_failure_leaves_file(
    tmp_path, monkeypatch
):
    ledger, path = _ledger(tmp_path)
    trade, _, _, snapshot = _strategy_trade_fixture()
    raw_bytes = path.read_bytes()

    def failing_replay(*args, **kwargs):
        return {
            "status": "REPLAY_MISMATCH",
            "differences": ["synthetic"],
            "events": 0,
        }

    monkeypatch.setattr(readiness, "replay_ledger", failing_replay)
    code = _has_blocked_error(
        readiness.reconcile_and_save_strategy_trade,
        tmp_path,
        ledger_path=path,
        trade=trade,
        allocation="0",
        isin=SECURITIES["TCS"].isin,
        net_cash_paise=20_040,
        source_receipt="contract-cli-1",
        request_time=REQUEST_TIME,
        snapshot_reader=lambda root, observed_at, account_id: snapshot,
    )
    assert code == "LEDGER_REPLAY_MISMATCH"
    assert path.read_bytes() == raw_bytes


def test_private_review_summary_and_main_review_omit_private_tokens(
    tmp_path, capsys, monkeypatch
):
    ledger, _ = _ledger(tmp_path)
    _apply_manual_trade(
        ledger,
        trade_id="SECRET-TRADE-9",
        order_id="SECRET-ORDER-9",
        symbol="TCS",
        shares=2,
        allocation="0",
        net_cash_paise=20_000,
        day="2026-12-18",
        source_receipt="SECRET-RECEIPT-9",
    )
    trade_rows = (
        _trade_row(
            "SECRET-TRADE-9",
            "SECRET-ORDER-9",
            symbol="TCS",
            quantity=2,
        ),
        _trade_row(
            "SECRET-UNATTRIB-8",
            "SECRET-ORDER-8",
            symbol="OFF_LIST",
            quantity=1,
        ),
    )
    order_rows = tuple(
        _order_row(
            row["order_id"],
            symbol=row["symbol"],
            side=row["side"],
            status="COMPLETE",
            quantity=row["quantity"],
            filled_quantity=row["quantity"],
            pending_quantity=0,
        )
        for row in trade_rows
    )
    gtt_row = _gtt_row(
        "SECRET-RULE-7",
        symbol="SECRET-SYMBOL-7",
        side="SELL",
        status="NEW",
        quantity=1,
    )
    snapshot = _snapshot_for_ledger(
        ledger,
        trades=readiness.SectionRead(status="OK", rows=trade_rows),
        orders=_orders_section(order_rows),
        gtts=_gtts_section((gtt_row,)),
    )
    review = _review_for(ledger, snapshot)
    summary = readiness._private_review_summary(review)
    assert set(summary) == {
        "status",
        "review_id",
        "blockers",
        "recheck_performed",
        "ranking_session",
        "market_state",
    }
    summary_text = json.dumps(summary)
    for token in (
        "SECRET-TRADE-9",
        "SECRET-ORDER-9",
        "SECRET-UNATTRIB-8",
        "SECRET-ORDER-8",
        "SECRET-RULE-7",
        "SECRET-SYMBOL-7",
        "SECRET-RECEIPT-9",
        "SECRET-ISIN",
        "SECRET-AMOUNT",
    ):
        assert token not in summary_text
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(
        readiness,
        "run_private_review",
        lambda *args, **kwargs: {
            "report": review,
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
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    for token in (
        "SECRET-TRADE-9",
        "SECRET-ORDER-9",
        "SECRET-UNATTRIB-8",
        "SECRET-RULE-7",
        "SECRET-SYMBOL-7",
        "SECRET-RECEIPT-9",
        "SECRET-ISIN",
        "SECRET-AMOUNT",
    ):
        assert token not in captured.out
    assert json.loads(captured.out)["status"] == review["assessment_status"]
    json_path = output / "rotation4_review.json"
    text_path = output / "rotation4_review.txt"
    assert json_path.is_file() and text_path.is_file()
    assert json_path.stat().st_mode & 0o077 == 0
    assert text_path.stat().st_mode & 0o077 == 0
    text = text_path.read_text()
    assert "## GTT reconciliation" in text
    assert "## Unresolved activity and ambiguous fills" in text
    assert "SECRET-RULE-7" in text
    assert "SECRET-TRADE-9" in text
    assert "## Pending real strategy order reconciliation" not in text


@pytest.mark.parametrize("case", ["gtt", "order", "settlement"])
def test_recheck_changed_evidence_blocks_quantities_and_uses_final_reconcile(
    tmp_path, case
):
    if case == "gtt":
        ledger, _ = _gtt_ledger(tmp_path)
        first = _snapshot_for_ledger(
            ledger, gtts=_gtts_section((_gtt_row("g1", status="NEW"),))
        )
        second = _snapshot_for_ledger(
            ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
        )
    elif case == "order":
        ledger, _ = _partial_order_ledger(tmp_path)
        broker_open = _order_row(
            "mo-1",
            symbol="TCS",
            side="BUY",
            status="OPEN",
            quantity=5,
            filled_quantity=2,
            pending_quantity=3,
            price_paise=10_000,
        )
        broker_cancelled = _order_row(
            "mo-1",
            symbol="TCS",
            side="BUY",
            status="CANCELLED",
            quantity=5,
            filled_quantity=2,
            pending_quantity=3,
            price_paise=10_000,
        )
        first = _snapshot_for_ledger(ledger, orders=_orders_section((broker_open,)))
        second = _snapshot_for_ledger(
            ledger, orders=_orders_section((broker_cancelled,))
        )
    else:
        ledger, _ = _snapshot_settlement_ledger(tmp_path)
        first = _snapshot_settlement_snapshot(
            ledger,
            tcs_settled=0,
            tcs_unsettled=3,
            infy_settled=0,
            infy_unsettled=2,
        )
        second = _snapshot_settlement_snapshot(
            ledger,
            tcs_settled=2,
            tcs_unsettled=1,
            infy_settled=0,
            infy_unsettled=2,
        )
    before_ledger = copy.deepcopy(ledger)
    evidence = _evidence()
    review = _run_review(
        ledger,
        first,
        evidence,
        request_time=REQUEST_TIME,
        recheck=lambda: (second, evidence),
    )
    assert review["assessment_status"] == "BLOCKED"
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" in review["blockers"]
    assert review["manual_entry_table"] == []
    assert ledger == before_ledger
    if case == "gtt":
        assert "GTT_SYNC_REQUIRED" in review["blockers"]
        rule = review["gtt_reconciliation"]["rules"][0]
        assert rule["classification"] == "STATUS_CHANGE"
        assert review["unresolved_activity"]["unresolved_gtt_count"] == 1
    elif case == "order":
        assert "PENDING_ORDER_SYNC_REQUIRED" in review["blockers"]
        assert "OPEN_ORDER" not in review["blockers"]
        entry = review["order_reconciliation"]["pending_orders"][0]
        assert entry["classification"] == "STATUS_CHANGE"
        assert review["unresolved_activity"]["unresolved_order_count"] == 1
    else:
        tcs_entry = next(
            row
            for row in review["settlement_reconciliation"]["symbols"]
            if row["symbol"] == "TCS"
        )
        assert tcs_entry["broker_settled_shares"] == 2
        assert tcs_entry["settled_headroom_shares"] == 2
        assert tcs_entry["ledger_strategy_unsettled_shares"] == 3
        assert review["unresolved_activity"]["unsettled_strategy_shares_total"] == 5


# ---------------------------------------------------------------------------
# 8. CLI end-to-end privacy and subprocess contracts (R4P-06F)
# ---------------------------------------------------------------------------


def test_cli_sync_external_gtts_success_duplicate_error_privacy(
    tmp_path, capsys, monkeypatch
):
    ledger, path = _gtt_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
    )
    monkeypatch.setattr(
        readiness,
        "_default_private_snapshot_reader",
        lambda root, observed_at, account_id: snapshot,
    )
    args = [
        "sync-external-gtts",
        "--data-root",
        str(tmp_path),
        "--ledger",
        str(path),
        "--source-receipt",
        "receipt-secret-1",
        "--rule-id",
        "g1",
        "--requested-at",
        "2026-12-18T16:00:00+05:30",
    ]
    code = readiness.main(args)
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert json.loads(captured.out) == {"status": "EXTERNAL_GTT_SYNC_APPLIED"}
    for token in ("g1", "KOTAKBANK", "receipt-secret-1", "70000"):
        assert token not in captured.out
    assert path.stat().st_mode & 0o777 == 0o600
    loaded = readiness.load_ledger(path)
    assert loaded["external_gtts"][0]["status"] == "CANCELLED"
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"
    raw_bytes = path.read_bytes()
    duplicate_code = readiness.main(args)
    duplicate_out = capsys.readouterr()
    assert duplicate_code == 0
    assert duplicate_out.err == ""
    assert json.loads(duplicate_out.out) == {"status": "GTT_SYNC_NO_CHANGES"}
    for token in ("g1", "KOTAKBANK", "receipt-secret-1", "70000"):
        assert token not in duplicate_out.out
    assert path.read_bytes() == raw_bytes
    bad_snapshot = replace(snapshot, account_id="other-account")
    monkeypatch.setattr(
        readiness,
        "_default_private_snapshot_reader",
        lambda root, observed_at, account_id: bad_snapshot,
    )
    error_code = readiness.main(args)
    error_out = capsys.readouterr()
    assert error_code == 2
    assert error_out.err == ""
    assert json.loads(error_out.out) == {
        "status": "BLOCKED",
        "error": "GTT_SYNC_ACCOUNT_MISMATCH",
    }
    assert "receipt-secret-1" not in error_out.out
    assert path.read_bytes() == raw_bytes
    monkeypatch.setattr(
        readiness,
        "_default_private_snapshot_reader",
        lambda root, observed_at, account_id: snapshot,
    )
    unknown_args = [
        *args[:8],
        "missing-rule",
        *args[9:],
    ]
    unknown_code = readiness.main(unknown_args)
    unknown_out = capsys.readouterr()
    assert unknown_code == 2
    assert unknown_out.err == ""
    assert json.loads(unknown_out.out) == {
        "status": "BLOCKED",
        "error": "GTT_RULE_NOT_FOUND",
    }
    assert "missing-rule" not in unknown_out.out
    assert path.read_bytes() == raw_bytes


def test_cli_reconcile_order_status_success_duplicate_error_privacy(
    tmp_path, capsys, monkeypatch
):
    ledger, path = _partial_order_ledger(tmp_path)
    readiness.save_ledger(path, ledger)
    snapshot = _partial_cancelled_snapshot(ledger)
    monkeypatch.setattr(
        readiness,
        "_default_private_snapshot_reader",
        lambda root, observed_at, account_id: snapshot,
    )
    args = [
        "reconcile-order-status",
        "--data-root",
        str(tmp_path),
        "--ledger",
        str(path),
        "--source-receipt",
        "receipt-order-secret",
        "--order-id",
        "mo-1",
        "--requested-at",
        "2026-12-18T16:00:00+05:30",
    ]
    code = readiness.main(args)
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert json.loads(captured.out) == {"status": "ORDER_SYNC_APPLIED"}
    for token in ("mo-1", "TCS", "receipt-order-secret", "30626"):
        assert token not in captured.out
    assert path.stat().st_mode & 0o777 == 0o600
    loaded = readiness.load_ledger(path)
    assert loaded["orders"][0]["status"] == "CANCELLED"
    assert loaded["allocations"]["0"]["reservations_paise"] == 0
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"
    raw_bytes = path.read_bytes()
    duplicate_code = readiness.main(args)
    duplicate_out = capsys.readouterr()
    assert duplicate_code == 0
    assert duplicate_out.err == ""
    assert json.loads(duplicate_out.out) == {"status": "ORDER_SYNC_NO_CHANGES"}
    assert path.read_bytes() == raw_bytes
    monkeypatch.setattr(
        readiness,
        "_default_private_snapshot_reader",
        lambda root, observed_at, account_id: replace(
            snapshot, account_id="other-account"
        ),
    )
    error_code = readiness.main(args)
    error_out = capsys.readouterr()
    assert error_code == 2
    assert error_out.err == ""
    assert json.loads(error_out.out) == {
        "status": "BLOCKED",
        "error": "ORDER_SYNC_ACCOUNT_MISMATCH",
    }
    assert "mo-1" not in error_out.out
    assert path.read_bytes() == raw_bytes


def test_cli_reconcile_strategy_trade_success_duplicate_error_privacy(
    tmp_path, capsys, monkeypatch
):
    ledger, path = _ledger(tmp_path)
    trade, _, _, snapshot = _strategy_trade_fixture()
    monkeypatch.setattr(
        readiness,
        "_default_private_snapshot_reader",
        lambda root, observed_at, account_id: snapshot,
    )
    args = [
        "reconcile-strategy-trade",
        "--data-root",
        str(tmp_path),
        "--ledger",
        str(path),
        "--trade-id",
        "cli-strat-1",
        "--order-id",
        "cli-order-1",
        "--symbol",
        "TCS",
        "--side",
        "BUY",
        "--quantity",
        "2",
        "--price-paise",
        "10000",
        "--allocation",
        "0",
        "--isin",
        SECURITIES["TCS"].isin,
        "--net-cash-paise",
        "20040",
        "--source-receipt",
        "receipt-strategy-secret",
        "--requested-at",
        "2026-12-18T16:00:00+05:30",
    ]
    code = readiness.main(args)
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert json.loads(captured.out) == {"status": "RECONCILED_FILL_APPLIED"}
    for token in (
        "cli-strat-1",
        "cli-order-1",
        "TCS",
        SECURITIES["TCS"].isin,
        "receipt-strategy-secret",
        "20040",
    ):
        assert token not in captured.out
    assert path.stat().st_mode & 0o777 == 0o600
    loaded = readiness.load_ledger(path)
    assert loaded["strategy_lots"][-1]["fill_id"] == "cli-strat-1"
    assert loaded["strategy_lots"][-1]["opened_session"] == "2026-12-18"
    assert loaded["orders"][0]["session"] == "2026-12-18"
    assert loaded["orders"][0]["origin"] == "manual_strategy_trade"
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"
    raw_bytes = path.read_bytes()
    duplicate_code = readiness.main(args)
    duplicate_out = capsys.readouterr()
    assert duplicate_code == 0
    assert duplicate_out.err == ""
    assert json.loads(duplicate_out.out) == {"status": "DUPLICATE_FILL_IGNORED"}
    assert path.read_bytes() == raw_bytes
    monkeypatch.setattr(
        readiness,
        "_default_private_snapshot_reader",
        lambda root, observed_at, account_id: replace(
            snapshot, account_id="other-account"
        ),
    )
    error_code = readiness.main(args)
    error_out = capsys.readouterr()
    assert error_code == 2
    assert error_out.err == ""
    assert json.loads(error_out.out) == {
        "status": "BLOCKED",
        "error": "MANUAL_TRADE_ACCOUNT_MISMATCH",
    }
    assert "cli-strat-1" not in error_out.out
    assert path.read_bytes() == raw_bytes


def test_cli_reconcile_settlement_evidence_success_duplicate_error_privacy(
    tmp_path, capsys
):
    ledger, path = _settlement_ledger(tmp_path)
    evidence_path = _write_private_json(
        tmp_path, _settlement_evidence(), name="settlement.json"
    )
    args = [
        "reconcile-settlement",
        "--data-root",
        str(tmp_path),
        "--ledger",
        str(path),
        "--settlement-evidence",
        str(evidence_path),
        "--requested-at",
        "2026-12-18T16:00:00+05:30",
    ]
    code = readiness.main(args)
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert json.loads(captured.out) == {"status": "SETTLEMENT_APPLIED"}
    for token in (
        "sell-17-fill",
        "TCS",
        "INFY",
        "settlement-statement-1",
        "49000",
        "20000",
        "30000",
        "40000",
    ):
        assert token not in captured.out
    assert path.stat().st_mode & 0o777 == 0o600
    loaded = readiness.load_ledger(path)
    assert loaded["allocations"]["0"]["pending_sales"] == []
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"
    raw_bytes = path.read_bytes()
    duplicate_code = readiness.main(args)
    duplicate_out = capsys.readouterr()
    assert duplicate_code == 0
    assert duplicate_out.err == ""
    assert json.loads(duplicate_out.out) == {"status": "DUPLICATE_SETTLEMENT_IGNORED"}
    assert path.read_bytes() == raw_bytes
    bad_doc = _settlement_evidence(account_id="other-account")
    bad_path = _write_private_json(tmp_path, bad_doc, name="bad-settlement.json")
    bad_args = [
        *args[: args.index("--settlement-evidence") + 1],
        str(bad_path),
        "--requested-at",
        "2026-12-18T16:00:00+05:30",
    ]
    error_code = readiness.main(bad_args)
    error_out = capsys.readouterr()
    assert error_code == 2
    assert error_out.err == ""
    assert json.loads(error_out.out) == {
        "status": "BLOCKED",
        "error": "SETTLEMENT_EVIDENCE_ACCOUNT_MISMATCH",
    }
    assert "other-account" not in error_out.out
    assert path.read_bytes() == raw_bytes
    conflict_args = [*args, "--symbol", "TCS"]
    conflict_code = readiness.main(conflict_args)
    conflict_out = capsys.readouterr()
    assert conflict_code == 2
    assert conflict_out.err == ""
    assert json.loads(conflict_out.out) == {
        "status": "BLOCKED",
        "error": "SETTLEMENT_OPTIONS_CONFLICT",
    }
    assert "TCS" not in conflict_out.out
    assert path.read_bytes() == raw_bytes


def test_cli_reconcile_settlement_from_snapshot_success_no_changes_error(
    tmp_path, capsys, monkeypatch
):
    ledger, path = _snapshot_settlement_ledger(tmp_path)
    snapshot = _snapshot_settlement_snapshot(ledger)
    monkeypatch.setattr(
        readiness,
        "_default_private_snapshot_reader",
        lambda root, observed_at, account_id: snapshot,
    )
    args = [
        "reconcile-settlement",
        "--data-root",
        str(tmp_path),
        "--ledger",
        str(path),
        "--from-snapshot",
        "--symbol",
        "TCS",
        "--requested-at",
        "2026-12-18T16:00:00+05:30",
    ]
    code = readiness.main(args)
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert json.loads(captured.out) == {"status": "SETTLEMENT_APPLIED"}
    for token in ("TCS", "INFY", "snapset", "19000", "9000"):
        assert token not in captured.out
    assert path.stat().st_mode & 0o777 == 0o600
    loaded = readiness.load_ledger(path)
    assert loaded["allocations"]["0"]["pending_sales"] != []
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"
    raw_bytes = path.read_bytes()
    duplicate_code = readiness.main(args)
    duplicate_out = capsys.readouterr()
    assert duplicate_code == 0
    assert duplicate_out.err == ""
    assert json.loads(duplicate_out.out) == {"status": "SETTLEMENT_NO_CHANGES"}
    assert path.read_bytes() == raw_bytes
    failed_snapshot = replace(
        snapshot,
        holdings=readiness.SectionRead(
            status="FAILED", rows=(), limitation="HOLDINGS_DOWN"
        ),
    )
    monkeypatch.setattr(
        readiness,
        "_default_private_snapshot_reader",
        lambda root, observed_at, account_id: failed_snapshot,
    )
    error_code = readiness.main(args)
    error_out = capsys.readouterr()
    assert error_code == 2
    assert error_out.err == ""
    assert json.loads(error_out.out) == {
        "status": "BLOCKED",
        "error": "SETTLEMENT_SNAPSHOT_INVALID",
    }
    assert "TCS" not in error_out.out
    assert path.read_bytes() == raw_bytes


def test_cli_settlement_options_conflict_checked_before_any_read(tmp_path, capsys):
    _secure_tmp(tmp_path)
    missing_ledger = tmp_path / "missing-ledger.json"
    missing_evidence = tmp_path / "missing-evidence.json"
    code = readiness.main(
        [
            "reconcile-settlement",
            "--data-root",
            str(tmp_path),
            "--ledger",
            str(missing_ledger),
            "--settlement-evidence",
            str(missing_evidence),
            "--symbol",
            "TCS",
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert captured.err == ""
    assert json.loads(captured.out) == {
        "status": "BLOCKED",
        "error": "SETTLEMENT_OPTIONS_CONFLICT",
    }
    assert not missing_ledger.exists()
    assert not missing_evidence.exists()


def _run_cli_subprocess(args):
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    python_path = os.pathsep.join(
        [
            str(_ROOT / "research" / "rotation_challenger"),
            str(_ROOT / "src"),
            str(_ROOT),
        ]
    )
    if env.get("PYTHONPATH"):
        python_path = python_path + os.pathsep + env["PYTHONPATH"]
    env["PYTHONPATH"] = python_path
    return subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-B",
            str(_ROOT / "research" / "rotation_challenger" / "rotation4_readiness.py"),
            *args,
        ],
        cwd=_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


@pytest.mark.parametrize(
    "command",
    [
        "sync-external-gtts",
        "reconcile-order-status",
        "reconcile-strategy-trade",
        "reconcile-settlement",
        "review",
    ],
)
def test_cli_subprocess_help_exits_zero(command):
    result = _run_cli_subprocess([command, "--help"])
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "usage" in result.stdout.lower()


@pytest.mark.parametrize("mode", ["neither", "both"])
def test_cli_subprocess_reconcile_settlement_requires_one_mode(tmp_path, mode):
    _secure_tmp(tmp_path)
    args = ["reconcile-settlement", "--data-root", str(tmp_path)]
    if mode == "both":
        args.extend(
            [
                "--settlement-evidence",
                str(tmp_path / "evidence.json"),
                "--from-snapshot",
            ]
        )
    result = _run_cli_subprocess(args)
    assert result.returncode == 2
    assert result.stdout == ""
    assert "usage" in result.stderr.lower()


def _missing_ledger_command_args(tmp_path, command):
    base = [
        command,
        "--data-root",
        str(tmp_path),
        "--ledger",
        str(tmp_path / "missing-ledger.json"),
    ]
    if command in {"sync-external-gtts", "reconcile-order-status"}:
        return [*base, "--source-receipt", "receipt-1"]
    if command == "reconcile-strategy-trade":
        return [
            *base,
            "--trade-id",
            "t1",
            "--order-id",
            "o1",
            "--symbol",
            "TCS",
            "--side",
            "BUY",
            "--quantity",
            "2",
            "--price-paise",
            "10000",
            "--allocation",
            "0",
            "--isin",
            SECURITIES["TCS"].isin,
            "--net-cash-paise",
            "20040",
            "--source-receipt",
            "receipt-1",
        ]
    if command == "settlement-evidence":
        evidence_path = _write_private_json(
            tmp_path, _settlement_evidence(), name="subprocess-evidence.json"
        )
        return [
            "reconcile-settlement",
            *base[1:],
            "--settlement-evidence",
            str(evidence_path),
        ]
    return ["reconcile-settlement", *base[1:], "--from-snapshot"]


@pytest.mark.parametrize(
    "command",
    [
        "sync-external-gtts",
        "reconcile-order-status",
        "reconcile-strategy-trade",
        "settlement-evidence",
        "settlement-snapshot",
    ],
)
def test_cli_subprocess_missing_ledger_returns_ledger_unavailable(tmp_path, command):
    _secure_tmp(tmp_path)
    args = _missing_ledger_command_args(
        tmp_path,
        "settlement-snapshot" if command == "settlement-snapshot" else command,
    )
    result = _run_cli_subprocess(args)
    assert result.returncode == 2
    assert result.stderr == ""
    assert json.loads(result.stdout) == {
        "status": "BLOCKED",
        "error": "LEDGER_UNAVAILABLE",
    }
    assert not (tmp_path / "missing-ledger.json").exists()


def test_cli_subprocess_symbol_with_evidence_conflict(tmp_path):
    _secure_tmp(tmp_path)
    result = _run_cli_subprocess(
        [
            "reconcile-settlement",
            "--data-root",
            str(tmp_path),
            "--ledger",
            str(tmp_path / "missing-ledger.json"),
            "--settlement-evidence",
            str(tmp_path / "missing-evidence.json"),
            "--symbol",
            "TCS",
        ]
    )
    assert result.returncode == 2
    assert result.stderr == ""
    assert json.loads(result.stdout) == {
        "status": "BLOCKED",
        "error": "SETTLEMENT_OPTIONS_CONFLICT",
    }
    assert "missing-ledger" not in result.stdout
    assert "missing-evidence" not in result.stdout


def test_git_diff_has_no_forbidden_paths():
    git_binary = shutil.which("git") or "/usr/bin/git"
    result = subprocess.run(  # noqa: S603
        [git_binary, "diff", "--name-only", "origin/main"],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    changed = [line for line in result.stdout.splitlines() if line]
    assert not any(
        path.startswith(("src/", ".github/")) or path in {"pyproject.toml", "uv.lock"}
        for path in changed
    )


@pytest.mark.parametrize("case", ["clean", "gtt_blocked", "order_blocked"])
def test_reconcile_ledger_to_snapshot_pure_clean_and_blocked(tmp_path, case):
    if case == "clean":
        ledger, _ = _ledger(tmp_path)
        snapshot = _snapshot_for_ledger(ledger)
    elif case == "gtt_blocked":
        ledger, _ = _gtt_ledger(tmp_path)
        snapshot = _snapshot_for_ledger(
            ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
        )
    else:
        ledger, _ = _partial_order_ledger(tmp_path)
        snapshot = _partial_cancelled_snapshot(ledger)
    before_ledger = copy.deepcopy(ledger)
    before_snapshot = copy.deepcopy(snapshot)
    result = readiness.reconcile_ledger_to_snapshot(ledger, snapshot)
    assert set(result) >= {
        "gtt_reconciliation",
        "order_reconciliation",
        "settlement_reconciliation",
    }
    if case == "clean":
        assert result["status"] == "VERIFIED"
        assert result["blockers"] == []
    else:
        assert result["status"] == "BLOCKED"
    assert ledger == before_ledger
    assert snapshot == before_snapshot


# ---------------------------------------------------------------------------
# Phase 1.4 coordinator pre-review correction regressions
# ---------------------------------------------------------------------------


def _canonical_event_digest(event):
    return readiness.canonical_digest(
        {key: value for key, value in event.items() if key != "digest"}
    )


def _legacy_six_key_digest_event():
    core = {
        "rule_id": "g1",
        "kind": "STATUS_SYNC",
        "observed_at": "2026-12-18T15:45:00+05:30",
        "snapshot_digest": "b" * 64,
        "source_receipt": "receipt-1",
        "gtt": _gtt_6key("g1", "CANCELLED"),
    }
    digest = readiness.canonical_digest(core)
    return {**core, "event_id": f"gtt-evt:{digest}", "digest": digest}


def test_sync_external_gtts_emits_single_canonical_event_digest(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(
        ledger,
        gtts=_gtts_section(
            (
                _gtt_row("g1", status="CANCELLED"),
                _gtt_row("r2", symbol=EXTERNAL, side="SELL", status="NEW", quantity=1),
            )
        ),
    )
    result = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
    )
    assert result == {"status": "EXTERNAL_GTT_SYNC_APPLIED", "applied_count": 2}
    events = ledger["external_gtt_events"]
    assert len(events) == 2
    for event in events:
        assert isinstance(event["event_id"], str) and event["event_id"].strip()
        core = {
            key: value
            for key, value in event.items()
            if key not in {"digest", "event_id"}
        }
        core_digest = readiness.canonical_digest(core)
        assert event["event_id"] == f"gtt-evt:{core_digest}"
        assert event["digest"] == _canonical_event_digest(event)
        assert event["digest"] == readiness.canonical_digest(
            {**core, "event_id": event["event_id"]}
        )


def test_live_synced_event_id_rename_fails_replay_and_apply(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
    )
    result = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
    )
    assert result == {"status": "EXTERNAL_GTT_SYNC_APPLIED", "applied_count": 1}
    tampered = copy.deepcopy(ledger)
    tampered["external_gtt_events"][0]["event_id"] = "renamed-event-id"
    replay = readiness.replay_ledger(tampered)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "external_gtt_event_digest" in replay["differences"]
    code = _has_blocked_error(
        readiness._apply_external_gtt_event,
        ledger["external_gtts"],
        tampered["external_gtt_events"][0],
    )
    assert code == "EXTERNAL_GTT_EVENT_DIGEST_MISMATCH"


def test_legacy_six_key_only_digest_event_is_rejected(tmp_path):
    ledger, _, _ = _ledger_with_cancelled_event(tmp_path)
    ledger["external_gtt_events"] = [_legacy_six_key_digest_event()]
    replay = readiness.replay_ledger(ledger)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "external_gtt_event_digest" in replay["differences"]
    gtts = [
        {
            "rule_id": "g1",
            "symbol": EXTERNAL,
            "side": "SELL",
            "quantity": 7,
            "status": "NEW",
            "managed_by": "EXTERNAL",
        }
    ]
    code = _has_blocked_error(
        readiness._apply_external_gtt_event, gtts, _legacy_six_key_digest_event()
    )
    assert code == "EXTERNAL_GTT_EVENT_DIGEST_MISMATCH"


def _qty5_triggered_ledger(tmp_path):
    return _gtt_ledger(
        tmp_path, _gtt_row("g1", symbol=EXTERNAL, side="SELL", quantity=5)
    )


def _qty5_triggered_snapshot(ledger, order_rows):
    return _snapshot_for_ledger(
        ledger,
        gtts=_gtts_section(
            (
                _gtt_row(
                    "g1",
                    symbol=EXTERNAL,
                    side="SELL",
                    status="TRIGGERED",
                    quantity=5,
                ),
            )
        ),
        orders=_orders_section(order_rows),
    )


def test_triggered_gtt_ignores_child_of_different_parent(tmp_path):
    ledger, _ = _qty5_triggered_ledger(tmp_path)
    child = _order_row(
        "child-of-g2",
        symbol=EXTERNAL,
        side="SELL",
        quantity=5,
        filled_quantity=5,
        parent_order_id="g2-other",
        variety="GTT",
    )
    snapshot = _qty5_triggered_snapshot(ledger, (child,))
    direct = readiness._reconcile_gtts(ledger, snapshot)
    assert direct["rules"][0]["child_order_id"] is None
    assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" in direct["blockers"]
    reconcile = readiness.reconcile_ledger_to_snapshot(ledger, snapshot)
    rule = reconcile["gtt_reconciliation"]["rules"][0]
    assert rule["child_order_id"] is None
    assert (
        "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED"
        in reconcile["gtt_reconciliation"]["blockers"]
    )
    assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" in reconcile["blockers"]


def test_triggered_gtt_selects_exact_parent_child_among_siblings(tmp_path):
    ledger, _ = _qty5_triggered_ledger(tmp_path)
    child_g1 = _order_row(
        "child-of-g1",
        symbol=EXTERNAL,
        side="SELL",
        quantity=5,
        filled_quantity=5,
        parent_order_id="g1",
        variety="GTT",
    )
    child_g2 = _order_row(
        "child-of-g2",
        symbol=EXTERNAL,
        side="SELL",
        quantity=5,
        filled_quantity=5,
        parent_order_id="g2",
        variety="GTT",
    )
    snapshot = _qty5_triggered_snapshot(ledger, (child_g2, child_g1))
    direct = readiness._reconcile_gtts(ledger, snapshot)
    assert direct["rules"][0]["child_order_id"] == "child-of-g1"
    assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" not in direct["blockers"]
    reconcile = readiness.reconcile_ledger_to_snapshot(ledger, snapshot)
    rule = reconcile["gtt_reconciliation"]["rules"][0]
    assert rule["child_order_id"] == "child-of-g1"
    assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" not in reconcile["blockers"]
    assert (
        "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED"
        not in reconcile["gtt_reconciliation"]["blockers"]
    )


@pytest.mark.parametrize("parent_value", [None, ""])
def test_triggered_gtt_variety_fallback_with_blank_or_none_parent(
    tmp_path, parent_value
):
    ledger, _ = _qty5_triggered_ledger(tmp_path)
    child = _order_row(
        "child-fallback",
        symbol=EXTERNAL,
        side="SELL",
        quantity=5,
        filled_quantity=5,
        parent_order_id=parent_value,
        variety="GTT",
    )
    snapshot = _qty5_triggered_snapshot(ledger, (child,))
    reconcile = readiness.reconcile_ledger_to_snapshot(ledger, snapshot)
    rule = reconcile["gtt_reconciliation"]["rules"][0]
    assert rule["child_order_id"] == "child-fallback"
    assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" not in reconcile["blockers"]
    assert (
        "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED"
        not in reconcile["gtt_reconciliation"]["blockers"]
    )


@pytest.mark.parametrize("gtt_type", ["OCO", "BOOSTER"])
@pytest.mark.parametrize("explicit_rule", [False, True])
def test_sync_external_gtts_never_registers_oco_or_non_single(
    tmp_path, gtt_type, explicit_rule
):
    ledger, path = _ledger(tmp_path)
    row = _gtt_row(
        "r9",
        symbol=EXTERNAL,
        side="SELL",
        status="NEW",
        quantity=1,
        gtt_type=gtt_type,
    )
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((row,)))
    before = copy.deepcopy(ledger)
    result = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
        rule_ids=["r9"] if explicit_rule else None,
    )
    assert result == {"status": "GTT_SYNC_NO_CHANGES", "applied_count": 0}
    assert ledger == before
    assert ledger["external_gtts"] == []
    assert "external_gtt_events" not in ledger
    assert path.exists()
    review = _review_for(ledger, snapshot)
    assert "GTT_OCO_COMMITMENT_UNRESOLVED" in review["blockers"]
    assert "GTT_OCO_COMMITMENT_UNRESOLVED" in review["gtt_reconciliation"]["blockers"]
    assert review["gtt_reconciliation"]["rules"][0]["classification"] == (
        "OCO_OR_LINKED_UNRESOLVED"
    )


@pytest.mark.parametrize("gtt_type_mode", ["missing", "none", "single"])
def test_sync_external_gtts_registers_single_and_none_gtt_type(tmp_path, gtt_type_mode):
    ledger, path = _ledger(tmp_path)
    row = _gtt_row("r2", symbol=EXTERNAL, side="SELL", status="NEW", quantity=1)
    if gtt_type_mode == "none":
        row["gtt_type"] = None
    elif gtt_type_mode == "single":
        row["gtt_type"] = "SINGLE"
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((row,)))
    result = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
    )
    assert result == {"status": "EXTERNAL_GTT_SYNC_APPLIED", "applied_count": 1}
    assert len(ledger["external_gtts"]) == 1
    assert ledger["external_gtts"][0]["rule_id"] == "r2"
    assert ledger["external_gtts"][0]["managed_by"] == "EXTERNAL"
    assert len(ledger["external_gtt_events"]) == 1
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    readiness.save_ledger(path, ledger)
    loaded = readiness.load_ledger(path)
    assert loaded == ledger
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"


def test_sync_external_gtts_exact_retry_is_no_changes_and_ledger_equal(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
    )
    first = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
    )
    assert first == {"status": "EXTERNAL_GTT_SYNC_APPLIED", "applied_count": 1}
    before = copy.deepcopy(ledger)
    retry = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
    )
    assert retry == {"status": "GTT_SYNC_NO_CHANGES", "applied_count": 0}
    assert ledger == before
    assert len(ledger["external_gtt_events"]) == 1


def test_sync_external_gtts_requested_mismatched_rule_returns_no_changes(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    before = copy.deepcopy(ledger)
    snapshot = _snapshot_for_ledger(
        ledger,
        gtts=_gtts_section((_gtt_row("g1", status="CANCELLED", quantity=6),)),
    )
    result = readiness.sync_external_gtts(
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
        rule_ids=["g1"],
    )
    assert result == {"status": "GTT_SYNC_NO_CHANGES", "applied_count": 0}
    assert ledger == before
    review = _review_for(ledger, snapshot)
    assert "GTT_COMMITMENT_MISMATCH" in review["gtt_reconciliation"]["blockers"]
    assert review["gtt_reconciliation"]["rules"][0]["classification"] == (
        "COMMITMENT_MISMATCH"
    )


# ---------------------------------------------------------------------------
# Phase 1.4 unresolved GTT count/visibility invariant
# ---------------------------------------------------------------------------


def _clean_manual_activity():
    return {"trades": []}


def _clean_order_reconciliation():
    return {"pending_orders": []}


def _clean_settlement_reconciliation():
    return {"pending_sale_count": 0, "symbols": []}


def _triggered_synced_case(tmp_path):
    g1 = _gtt_row(rule_id="g-trig", status="NEW", quantity=5)
    ledger, _ = _gtt_ledger(tmp_path, gtt_row=g1)
    base_snapshot = _snapshot_for_ledger(ledger)
    assert base_snapshot.orders.status == "CONFIRMED_EMPTY"
    broker_gtt = dict(g1, status="TRIGGERED")
    child = _order_row(
        "child-ord-1",
        symbol=EXTERNAL,
        side="SELL",
        quantity=5,
        filled_quantity=5,
        parent_order_id="g-trig",
        variety="GTT",
    )
    sync_snapshot = _snapshot_for_ledger(
        ledger,
        gtts=_gtts_section((broker_gtt,)),
        orders=_orders_section((child,)),
    )
    result = readiness.sync_external_gtts(
        ledger,
        sync_snapshot,
        source_receipt="receipt-trig",
        request_time=REQUEST_TIME,
    )
    assert result == {"status": "EXTERNAL_GTT_SYNC_APPLIED", "applied_count": 1}
    missing_snapshot = _snapshot_for_ledger(
        ledger,
        gtts=_gtts_section((broker_gtt,)),
        orders=_orders_section(()),
    )
    return ledger, sync_snapshot, missing_snapshot


def test_unresolved_activity_gtt_triggered_synced_matched_missing_child(tmp_path):
    ledger, _, missing_snapshot = _triggered_synced_case(tmp_path)
    gtt_rec = readiness._reconcile_gtts(ledger, missing_snapshot)
    rule = gtt_rec["rules"][0]
    assert rule["classification"] == "MATCHED"
    assert rule["child_order_id"] is None
    assert "GTT_TRIGGER_CHILD_ORDER_UNRESOLVED" in gtt_rec["blockers"]
    activity = readiness._build_unresolved_activity(
        ledger,
        _clean_manual_activity(),
        gtt_rec,
        _clean_order_reconciliation(),
        _clean_settlement_reconciliation(),
    )
    assert activity["unresolved_gtt_count"] >= 1
    assert activity["has_unresolved"] is True
    report = {"unresolved_activity": activity}
    lines = readiness._unresolved_activity_text(report)
    assert lines[0] == "## Unresolved activity and ambiguous fills"
    assert "## Unresolved activity and ambiguous fills" in readiness.render_report_text(
        report
    )


def test_unresolved_gtt_count_matched_sell_lock_overdraw(tmp_path):
    ledger, _ = _ledger(tmp_path)
    ledger["external_gtts"] = [
        {
            "rule_id": "g-lock",
            "symbol": EXTERNAL,
            "side": "SELL",
            "quantity": 9,
            "status": "NEW",
            "managed_by": "EXTERNAL",
        }
    ]
    snapshot = _snapshot_for_ledger(
        ledger,
        gtts=_gtts_section(
            (
                _gtt_row(
                    "g-lock",
                    symbol=EXTERNAL,
                    side="SELL",
                    status="NEW",
                    quantity=9,
                ),
            )
        ),
    )
    gtt_rec = readiness._reconcile_gtts(ledger, snapshot)
    rule = gtt_rec["rules"][0]
    assert rule["classification"] == "MATCHED"
    assert gtt_rec["locked_sell_shares_by_symbol"] == {EXTERNAL: 9}
    assert gtt_rec["external_shares_by_symbol"] == {EXTERNAL: 7}
    assert "GTT_COMMITMENT_EXCEEDS_EXTERNAL_SHARES" in gtt_rec["blockers"]
    activity = readiness._build_unresolved_activity(
        ledger,
        _clean_manual_activity(),
        gtt_rec,
        _clean_order_reconciliation(),
        _clean_settlement_reconciliation(),
    )
    assert activity["unresolved_gtt_count"] >= 1
    assert activity["has_unresolved"] is True


def _scenario_clean_matched_new(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((_gtt_row(),)))
    return ledger, readiness._reconcile_gtts(ledger, snapshot)


def _scenario_triggered_resolved_child(tmp_path):
    ledger, sync_snapshot, _ = _triggered_synced_case(tmp_path)
    return ledger, readiness._reconcile_gtts(ledger, sync_snapshot)


def _scenario_status_change(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
    )
    return ledger, readiness._reconcile_gtts(ledger, snapshot)


def _scenario_missing_from_broker(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((), status="CONFIRMED_EMPTY")
    )
    return ledger, readiness._reconcile_gtts(ledger, snapshot)


def _scenario_oco_unresolved(tmp_path):
    ledger, _ = _ledger(tmp_path)
    row = _gtt_row(
        "oco-1",
        symbol=EXTERNAL,
        side="SELL",
        status="NEW",
        quantity=1,
        gtt_type="OCO",
    )
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((row,)))
    return ledger, readiness._reconcile_gtts(ledger, snapshot)


def _scenario_triggered_missing_child(tmp_path):
    ledger, _, missing_snapshot = _triggered_synced_case(tmp_path)
    return ledger, readiness._reconcile_gtts(ledger, missing_snapshot)


def _scenario_lock_overdraw(tmp_path):
    ledger, _ = _ledger(tmp_path)
    ledger["external_gtts"] = [
        {
            "rule_id": "g-lock",
            "symbol": EXTERNAL,
            "side": "SELL",
            "quantity": 9,
            "status": "NEW",
            "managed_by": "EXTERNAL",
        }
    ]
    snapshot = _snapshot_for_ledger(
        ledger,
        gtts=_gtts_section(
            (
                _gtt_row(
                    "g-lock",
                    symbol=EXTERNAL,
                    side="SELL",
                    status="NEW",
                    quantity=9,
                ),
            )
        ),
    )
    return ledger, readiness._reconcile_gtts(ledger, snapshot)


def _scenario_commitment_mismatch(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(
        ledger,
        gtts=_gtts_section((_gtt_row("g1", status="NEW", quantity=6),)),
    )
    return ledger, readiness._reconcile_gtts(ledger, snapshot)


GTT_UNRESOLVED_SCENARIOS = {
    "clean_matched_new": _scenario_clean_matched_new,
    "triggered_resolved_child": _scenario_triggered_resolved_child,
    "status_change": _scenario_status_change,
    "missing_from_broker": _scenario_missing_from_broker,
    "oco_unresolved": _scenario_oco_unresolved,
    "triggered_missing_child": _scenario_triggered_missing_child,
    "lock_overdraw": _scenario_lock_overdraw,
    "commitment_mismatch": _scenario_commitment_mismatch,
}


@pytest.mark.parametrize("case", list(GTT_UNRESOLVED_SCENARIOS))
def test_unresolved_gtt_count_matches_blockers_and_has_unresolved(tmp_path, case):
    os.chmod(tmp_path, 0o700)
    ledger, gtt_rec = GTT_UNRESOLVED_SCENARIOS[case](tmp_path)
    activity = readiness._build_unresolved_activity(
        ledger,
        _clean_manual_activity(),
        gtt_rec,
        _clean_order_reconciliation(),
        _clean_settlement_reconciliation(),
    )
    has_blockers = bool(gtt_rec["blockers"])
    assert (activity["unresolved_gtt_count"] > 0) == has_blockers
    if has_blockers:
        assert activity["unresolved_gtt_count"] > 0
        assert activity["has_unresolved"] is True
    else:
        assert activity["unresolved_gtt_count"] == 0
        assert activity["has_unresolved"] is False


# ---------------------------------------------------------------------------
# Phase 1.4 second review blockers: total GTT event validation + duplicate
# broker GTT rule IDs
# ---------------------------------------------------------------------------

JSON_FUZZ_VALUES = (
    None,
    True,
    False,
    0,
    -1,
    1.5,
    "",
    "NEW",
    "STATUS_SYNC",
    [],
    ["NEW"],
    {},
    {"x": 1},
)
GTT_EVENT_FUZZ_POSITIONS = (
    ("event", "event_id"),
    ("event", "rule_id"),
    ("event", "kind"),
    ("event", "observed_at"),
    ("event", "snapshot_digest"),
    ("event", "source_receipt"),
    ("event", "gtt"),
    ("event", "digest"),
    ("gtt", "rule_id"),
    ("gtt", "symbol"),
    ("gtt", "side"),
    ("gtt", "quantity"),
    ("gtt", "status"),
    ("gtt", "managed_by"),
)


@pytest.mark.parametrize("digest_mode", ["untouched", "recomputed"])
@pytest.mark.parametrize(
    ("scope", "field"),
    GTT_EVENT_FUZZ_POSITIONS,
    ids=[f"{scope}.{field}" for scope, field in GTT_EVENT_FUZZ_POSITIONS],
)
def test_gtt_event_json_type_matrix_total_booleans(tmp_path, scope, field, digest_mode):
    base_ledger, _, base_event = _ledger_with_cancelled_event(tmp_path)
    base_gtts = [
        {
            "rule_id": "g1",
            "symbol": EXTERNAL,
            "side": "SELL",
            "quantity": 7,
            "status": "NEW",
            "managed_by": "EXTERNAL",
        }
    ]
    for value in JSON_FUZZ_VALUES:
        event = copy.deepcopy(base_event)
        if scope == "event":
            event[field] = copy.deepcopy(value)
        else:
            event["gtt"][field] = copy.deepcopy(value)
        if digest_mode == "recomputed":
            event["digest"] = readiness.canonical_digest(
                {key: item for key, item in event.items() if key != "digest"}
            )
        context = f"{scope}.{field}={value!r} digest_mode={digest_mode}"
        try:
            applied = readiness._apply_external_gtt_event(
                copy.deepcopy(base_gtts), copy.deepcopy(event)
            )
        except readiness.ReadinessError:
            applied = None
        assert applied is None or isinstance(applied, list), context
        ledger_copy = copy.deepcopy(base_ledger)
        ledger_copy["external_gtt_events"] = [copy.deepcopy(event)]
        replay = readiness.replay_ledger(ledger_copy)
        assert isinstance(replay, dict), context
        assert replay["status"] in {"REPLAY_MATCH", "REPLAY_MISMATCH"}, context
        differences = replay["differences"]
        assert isinstance(differences, list) and all(
            isinstance(item, str) for item in differences
        ), context
        if digest_mode == "untouched" and event != base_event:
            assert replay["status"] == "REPLAY_MISMATCH", context


def _tampered_gtt_tamper_case(tmp_path, case):
    ledger, _, event = _ledger_with_cancelled_event(tmp_path)
    if case == "kind_list":
        event["kind"] = ["STATUS_SYNC"]
    elif case == "side_dict":
        event["gtt"]["side"] = {}
    else:
        event["gtt"]["status"] = ["NEW"]
    ledger["external_gtt_events"] = [event]
    raw_path = tmp_path / "tampered-ledger.json"
    raw_path.write_text(json.dumps(ledger))
    os.chmod(raw_path, 0o600)
    return ledger, raw_path


@pytest.mark.parametrize("case", ["kind_list", "side_dict", "status_list"])
def test_tampered_gtt_event_disk_load_and_replay_reject(tmp_path, case):
    ledger, raw_path = _tampered_gtt_tamper_case(tmp_path, case)
    with pytest.raises(readiness.ReadinessError) as excinfo:
        readiness.load_ledger(raw_path)
    assert excinfo.value.code == "LEDGER_REPLAY_MISMATCH"
    replay = readiness.replay_ledger(ledger)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "external_gtt_event_invalid" in replay["differences"]


@pytest.mark.parametrize("case", ["kind_list", "side_dict", "status_list"])
def test_cli_subprocess_tampered_gtt_event_returns_ledger_replay_mismatch(
    tmp_path, case
):
    _, raw_path = _tampered_gtt_tamper_case(tmp_path, case)
    raw_bytes = raw_path.read_bytes()
    missing_root = tmp_path / "missing-data-root"
    result = _run_cli_subprocess(
        [
            "sync-external-gtts",
            "--data-root",
            str(missing_root),
            "--ledger",
            str(raw_path),
            "--source-receipt",
            "receipt-1",
        ]
    )
    assert result.returncode == 2
    assert result.stderr == ""
    assert json.loads(result.stdout) == {
        "status": "BLOCKED",
        "error": "LEDGER_REPLAY_MISMATCH",
    }
    assert raw_path.read_bytes() == raw_bytes
    assert not missing_root.exists()


def _pending_order_non_string_status_guard(tmp_path):
    ledger = {
        "orders": [
            {
                "order_id": "bad-list",
                "origin": "manual_strategy_trade",
                "status": [],
            },
            {"order_id": "bad-dict", "origin": "simulated", "status": {}},
            {
                "order_id": "open-manual",
                "origin": "manual_strategy_trade",
                "status": "ACKNOWLEDGED",
            },
        ]
    }
    return readiness._reconcile_pending_orders(ledger, _snapshot())


def test_pending_orders_non_string_status_guard_never_type_errors(tmp_path):
    result = _pending_order_non_string_status_guard(tmp_path)
    assert result["real_open_ledger_count"] == 1
    assert result["skipped_simulated_open_count"] == 0
    assert len(result["pending_orders"]) == 1
    assert result["pending_orders"][0]["order_id"] == "open-manual"
    assert result["pending_orders"][0]["classification"] == "BROKER_ORDER_MISSING"


def test_sync_scope_non_string_section_status_is_snapshot_invalid(tmp_path):
    ledger, _ = _ledger(tmp_path)
    snapshot = _snapshot_for_ledger(
        ledger,
        gtts=readiness.SectionRead(status=[], rows=()),
    )
    code = _has_blocked_error(
        readiness.sync_external_gtts,
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
    )
    assert code == "GTT_SYNC_SNAPSHOT_INVALID"


def test_sync_external_gtts_existing_non_string_event_id_guard(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    ledger["external_gtt_events"] = [
        {"event_id": [], "observed_at": "2026-12-18T15:00:00+05:30"}
    ]
    snapshot = _snapshot_for_ledger(
        ledger, gtts=_gtts_section((_gtt_row("g1", status="CANCELLED"),))
    )
    before = copy.deepcopy(ledger)
    code = _has_blocked_error(
        readiness.sync_external_gtts,
        ledger,
        snapshot,
        source_receipt="receipt-1",
        request_time=REQUEST_TIME,
    )
    assert code == "LEDGER_REPLAY_MISMATCH"
    assert ledger == before


def _duplicate_gtt_case_data():
    def row(
        status="NEW",
        rule_id="g1",
        quantity=7,
        symbol=EXTERNAL,
        side="SELL",
        gtt_type=None,
    ):
        extra = {} if gtt_type is None else {"gtt_type": gtt_type}
        return _gtt_row(
            rule_id,
            symbol=symbol,
            side=side,
            status=status,
            quantity=quantity,
            **extra,
        )

    return {
        "new_triggered": ("recorded", (row("NEW"), row("TRIGGERED"))),
        "triggered_new": ("recorded", (row("TRIGGERED"), row("NEW"))),
        "new_cancelled": ("recorded", (row("NEW"), row("CANCELLED"))),
        "cancelled_new": ("recorded", (row("CANCELLED"), row("NEW"))),
        "qty_7_99": (
            "recorded",
            (row("NEW", quantity=7), row("NEW", quantity=99)),
        ),
        "qty_99_7": (
            "recorded",
            (row("NEW", quantity=99), row("NEW", quantity=7)),
        ),
        "qty_7_7": (
            "recorded",
            (row("NEW", quantity=7), row("NEW", quantity=7)),
        ),
        "unrecorded_single_oco": (
            "unrecorded",
            (
                row("NEW", rule_id="dup-1", quantity=1, gtt_type="SINGLE"),
                row("NEW", rule_id="dup-1", quantity=1, gtt_type="OCO"),
            ),
        ),
        "unrecorded_oco_single": (
            "unrecorded",
            (
                row("NEW", rule_id="dup-1", quantity=1, gtt_type="OCO"),
                row("NEW", rule_id="dup-1", quantity=1, gtt_type="SINGLE"),
            ),
        ),
    }


DUPLICATE_GTT_CASE_DATA = _duplicate_gtt_case_data()


def _duplicate_case_ledger(tmp_path, kind):
    if kind == "recorded":
        return _gtt_ledger(tmp_path)[0]
    return _ledger(tmp_path)[0]


@pytest.mark.parametrize("case", list(DUPLICATE_GTT_CASE_DATA))
def test_duplicate_gtt_rule_id_scenarios_block_review_and_reconcile(tmp_path, case):
    kind, rows = DUPLICATE_GTT_CASE_DATA[case]
    ledger = _duplicate_case_ledger(tmp_path, kind)
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section(rows))
    checked = readiness.verify_snapshot(snapshot, ledger["account_id"])
    assert checked["status"] == "BLOCKED"
    assert "DUPLICATE_GTT_RULE_ID" in checked["blockers"]
    checklist = next(
        item
        for item in checked["checklist"]
        if item.get("check") == "open_orders_and_gtt"
    )
    assert checklist["status"] == "BLOCKED"
    reconcile = readiness.reconcile_ledger_to_snapshot(ledger, snapshot)
    assert reconcile["status"] == "BLOCKED"
    assert "DUPLICATE_GTT_RULE_ID" in reconcile["blockers"]
    gtt_rec = reconcile["gtt_reconciliation"]
    rule_id = "g1" if kind == "recorded" else "dup-1"
    assert len(gtt_rec["rules"]) == 1
    rule = gtt_rec["rules"][0]
    assert rule["rule_id"] == rule_id
    assert rule["classification"] == "DUPLICATE_RULE_ID"
    assert rule["sync_eligible"] is False
    assert rule["child_order_id"] is None
    assert gtt_rec["blockers"] == ["DUPLICATE_GTT_RULE_ID"]
    assert "GTT_SYNC_REQUIRED" not in gtt_rec["blockers"]
    assert "GTT_OCO_COMMITMENT_UNRESOLVED" not in gtt_rec["blockers"]
    assert gtt_rec["locked_sell_shares_by_symbol"] == {}
    assert gtt_rec["buy_gtt_commitments"] == []
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "BLOCKED"
    assert review["manual_entry_table"] == []
    unresolved = review["unresolved_activity"]
    assert unresolved["unresolved_gtt_count"] >= 1
    assert unresolved["has_unresolved"] is True


@pytest.mark.parametrize("case", list(DUPLICATE_GTT_CASE_DATA))
@pytest.mark.parametrize("explicit_rule", [False, True])
def test_duplicate_gtt_rule_ids_sync_external_gtts_raises_atomic(
    tmp_path, case, explicit_rule
):
    kind, rows = DUPLICATE_GTT_CASE_DATA[case]
    ledger = _duplicate_case_ledger(tmp_path, kind)
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section(rows))
    before = copy.deepcopy(ledger)
    rule_id = "g1" if kind == "recorded" else "dup-1"
    rule_ids = [rule_id] if explicit_rule else None
    try:
        result = readiness.sync_external_gtts(
            ledger,
            snapshot,
            source_receipt="receipt-1",
            request_time=REQUEST_TIME,
            rule_ids=rule_ids,
        )
    except readiness.ReadinessError as exc:
        code = exc.code
    else:
        pytest.fail(
            f"expected DUPLICATE_GTT_RULE_ID, got {result} with rule_ids={rule_ids}"
        )
    assert code == "DUPLICATE_GTT_RULE_ID"
    assert ledger == before
    assert "external_gtt_events" not in ledger


def test_duplicate_gtt_buy_rule_excluded_from_commitments(tmp_path):
    ledger, _ = _ledger(tmp_path)
    rows = (
        _gtt_row(
            "dup-buy",
            symbol=HOLDING,
            side="BUY",
            status="NEW",
            quantity=2,
            price_paise=10_000,
        ),
        _gtt_row(
            "dup-buy",
            symbol=HOLDING,
            side="BUY",
            status="NEW",
            quantity=2,
            price_paise=10_000,
        ),
    )
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section(rows))
    gtt_rec = readiness._reconcile_gtts(ledger, snapshot)
    assert gtt_rec["buy_gtt_commitments"] == []
    assert gtt_rec["locked_sell_shares_by_symbol"] == {}
    assert gtt_rec["rules"][0]["classification"] == "DUPLICATE_RULE_ID"
    assert "DUPLICATE_GTT_RULE_ID" in gtt_rec["blockers"]


def test_cli_sync_external_gtts_duplicate_gtt_rule_id_blocked_atomic(
    tmp_path, capsys, monkeypatch
):
    ledger, path = _ledger(tmp_path)
    rows = (
        _gtt_row(
            "dup-1",
            symbol=EXTERNAL,
            side="SELL",
            status="NEW",
            quantity=1,
            gtt_type="SINGLE",
        ),
        _gtt_row(
            "dup-1",
            symbol=EXTERNAL,
            side="SELL",
            status="NEW",
            quantity=1,
            gtt_type="OCO",
        ),
    )
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section(rows))
    monkeypatch.setattr(
        readiness,
        "_default_private_snapshot_reader",
        lambda root, observed_at, account_id: snapshot,
    )
    raw_bytes = path.read_bytes()
    code = readiness.main(
        [
            "sync-external-gtts",
            "--data-root",
            str(tmp_path),
            "--ledger",
            str(path),
            "--source-receipt",
            "receipt-1",
            "--requested-at",
            "2026-12-18T16:00:00+05:30",
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert captured.err == ""
    assert json.loads(captured.out) == {
        "status": "BLOCKED",
        "error": "DUPLICATE_GTT_RULE_ID",
    }
    assert path.read_bytes() == raw_bytes


def test_unique_clean_gtt_review_stays_verified_and_checklist_pass(tmp_path):
    ledger, _ = _gtt_ledger(tmp_path)
    snapshot = _snapshot_for_ledger(ledger, gtts=_gtts_section((_gtt_row(),)))
    checked = readiness.verify_snapshot(snapshot, ledger["account_id"])
    assert checked["status"] == "VERIFIED"
    checklist = next(
        item
        for item in checked["checklist"]
        if item.get("check") == "open_orders_and_gtt"
    )
    assert checklist["status"] == "PASS"
    review = _review_for(ledger, snapshot)
    assert review["assessment_status"] == "VERIFIED_REVIEW"
    assert review["gtt_reconciliation"]["blockers"] == []
    assert review["gtt_reconciliation"]["rules"][0]["classification"] == "MATCHED"
    review_checklist = next(
        item
        for item in review["evidence_checklist"]
        if item.get("check") == "open_orders_and_gtt"
    )
    assert review_checklist["status"] == "PASS"


def test_distinct_gtt_rule_ids_order_shuffle_same_classifications_and_blockers(
    tmp_path,
):
    opening_rows = (
        _gtt_row("g1", symbol=EXTERNAL, side="SELL", quantity=3),
        _gtt_row("g2", symbol=EXTERNAL, side="SELL", quantity=4),
    )
    ledger, _ = _initialize_from_snapshot(
        tmp_path, _snapshot(gtts=_gtts_section(opening_rows))
    )
    row_g1 = _gtt_row("g1", symbol=EXTERNAL, side="SELL", status="NEW", quantity=3)
    row_g2 = _gtt_row(
        "g2", symbol=EXTERNAL, side="SELL", status="CANCELLED", quantity=4
    )
    snapshot_ab = _snapshot_for_ledger(ledger, gtts=_gtts_section((row_g1, row_g2)))
    snapshot_ba = _snapshot_for_ledger(ledger, gtts=_gtts_section((row_g2, row_g1)))
    rec_ab = readiness._reconcile_gtts(ledger, snapshot_ab)
    rec_ba = readiness._reconcile_gtts(ledger, snapshot_ba)
    assert rec_ab["rules"] == rec_ba["rules"]
    assert rec_ab["blockers"] == rec_ba["blockers"]
    assert (
        rec_ab["locked_sell_shares_by_symbol"]
        == (rec_ba["locked_sell_shares_by_symbol"])
    )
    classifications = {
        rule["rule_id"]: rule["classification"] for rule in rec_ab["rules"]
    }
    assert classifications == {"g1": "MATCHED", "g2": "STATUS_CHANGE"}
    assert rec_ab["blockers"] == ["GTT_SYNC_REQUIRED"]
