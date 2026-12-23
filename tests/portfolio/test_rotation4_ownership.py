from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "research" / "rotation_challenger"))

import rotation4_readiness as readiness  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
OPENING = "2026-12-18"
OBSERVED = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
REQUEST = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
TOTAL_CASH = 100_000_000  # ₹10,00,000 in paise
ALLOCATION_CASH = 25_000_000

SYMBOLS = ["SYNA", "SYNB", "SYNC", "SYND"]
EXTRA_SYMBOL = "SYNE"
ALL_SYMBOLS = [*SYMBOLS, EXTRA_SYMBOL]
INDUSTRIES = [
    "SyntheticEnergy",
    "SyntheticIT",
    "SyntheticBank",
    "SyntheticFMCG",
    "SyntheticAuto",
]
HOLDING = SYMBOLS[0]
OFF_LIST = SYMBOLS[1]
EXTERNAL = SYMBOLS[2]
NEW_SYMBOL = SYMBOLS[3]


def _valid_isin(index: int) -> str:
    for check in "0123456789":
        code = f"INE{index:04X}A010{check}"
        if readiness.valid_isin(code):
            return code
    raise AssertionError("no valid test ISIN")


SECURITIES = {
    symbol: readiness.Security(
        symbol=symbol,
        isin=_valid_isin(index + 1),
        industry=INDUSTRIES[index],
    )
    for index, symbol in enumerate(ALL_SYMBOLS)
}
RANKING = tuple(symbol for symbol in SYMBOLS if symbol != EXTERNAL)
SHORTLIST = tuple(
    readiness.rotation.choose(
        list(RANKING), {s: v.industry for s, v in SECURITIES.items()}
    )
)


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
    return readiness.FundsSnapshot(**base)


def _empty(status="CONFIRMED_EMPTY"):
    return readiness.SectionRead(status=status)


def _holdings_rows():
    return [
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
    ]


def _snapshot(**overrides):
    kwargs = {
        "account_id": "synthetic-account",
        "observed_at": OBSERVED,
        "funds": _funds(observed_at=OBSERVED.isoformat()),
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


def _base_proposal(account_id="synthetic-account", snapshot=None):
    snapshot = snapshot or _snapshot(account_id=account_id)
    return readiness.propose_opening_inventory(
        account_id=account_id,
        opening_session=OPENING,
        snapshot=snapshot,
        strategy_assignments=[
            {
                "lot_id": "open-syna",
                "symbol": HOLDING,
                "isin": SECURITIES[HOLDING].isin,
                "allocation": "0",
                "shares": 20,
            },
            {
                "lot_id": "open-synb",
                "symbol": OFF_LIST,
                "isin": SECURITIES[OFF_LIST].isin,
                "allocation": "0",
                "shares": 5,
            },
        ],
        external_holdings=[
            {
                "lot_id": "ext-sync",
                "symbol": EXTERNAL,
                "isin": SECURITIES[EXTERNAL].isin,
                "shares": 7,
                "source_receipt": "manual-statement-1",
            }
        ],
        source_receipts=["statement-receipt-1"],
    )


def _init_shared_ledger(
    tmp_path, *, account_id="synthetic-account", name="ledger.json"
):
    os.chmod(tmp_path, 0o700)
    snapshot = _snapshot(account_id=account_id)
    proposal = _base_proposal(account_id=account_id, snapshot=snapshot)
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION", proposal["blockers"]
    path = tmp_path / name
    ledger = readiness.initialize_ledger(
        proposal,
        readiness.Confirmation(
            approved=True,
            proposal_digest=proposal["proposal_digest"],
            confirmed_by="synthetic-owner",
            confirmed_at=REQUEST,
            reference="confirmation-1",
        ),
        path=path,
    )
    return ledger, path, snapshot


def _init_custom_shared_ledger(
    tmp_path,
    *,
    holdings_rows,
    strategy_assignments,
    external_holdings=(),
    name="custom-ledger.json",
    account_id="synthetic-account",
):
    os.chmod(tmp_path, 0o700)
    snapshot = replace(
        _snapshot(account_id=account_id),
        holdings=readiness.SectionRead(status="OK", rows=tuple(holdings_rows)),
    )
    proposal = readiness.propose_opening_inventory(
        account_id=account_id,
        opening_session=OPENING,
        snapshot=snapshot,
        strategy_assignments=list(strategy_assignments),
        external_holdings=list(external_holdings),
        source_receipts=["statement-receipt-1"],
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION", proposal["blockers"]
    path = tmp_path / name
    ledger = readiness.initialize_ledger(
        proposal,
        readiness.Confirmation(
            approved=True,
            proposal_digest=proposal["proposal_digest"],
            confirmed_by="synthetic-owner",
            confirmed_at=REQUEST,
            reference="confirmation-1",
        ),
        path=path,
    )
    return ledger, path, snapshot


def _all_assignments(snapshot, *, prefix="target-open-", allocation="0"):
    return [
        {
            "lot_id": f"{prefix}{row['symbol']}",
            "symbol": row["symbol"],
            "isin": row["isin"],
            "allocation": allocation,
            "shares": int(row["settled_shares"]),
        }
        for row in snapshot.holdings.rows
        if int(row.get("settled_shares", 0)) > 0
    ]


def _dedicated_snapshot(account_id="synthetic-account", funds=None, gtt_rows=()):
    kwargs = {
        "account_id": account_id,
        "funds": funds or _rms_funds(),
    }
    if gtt_rows:
        kwargs["gtts"] = readiness.SectionRead(status="OK", rows=tuple(gtt_rows))
    return _snapshot(**kwargs)


def _dedicated_proposal(
    snapshot=None,
    *,
    account_id="synthetic-account",
    assignments=None,
    transition_from=None,
    extra_blockers=(),
    source_receipts=("statement-receipt-1",),
):
    snapshot = snapshot or _dedicated_snapshot(account_id=account_id)
    if assignments is None:
        assignments = _all_assignments(snapshot)
    return readiness.propose_opening_inventory(
        account_id=account_id,
        opening_session=OPENING,
        snapshot=snapshot,
        strategy_assignments=assignments,
        source_receipts=list(source_receipts),
        account_mode="DEDICATED",
        transition_from=transition_from,
        extra_blockers=extra_blockers,
    )


def _init_dedicated_ledger(
    tmp_path,
    *,
    snapshot=None,
    account_id="synthetic-account",
    name="target-ledger.json",
    assignments=None,
    transition_from=None,
):
    os.chmod(tmp_path, 0o700)
    snapshot = snapshot or _dedicated_snapshot(account_id=account_id)
    proposal = _dedicated_proposal(
        snapshot,
        account_id=account_id,
        assignments=assignments,
        transition_from=transition_from,
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION", proposal["blockers"]
    path = tmp_path / name
    ledger = readiness.initialize_ledger(
        proposal,
        readiness.Confirmation(
            approved=True,
            proposal_digest=proposal["proposal_digest"],
            confirmed_by="synthetic-owner",
            confirmed_at=REQUEST,
            reference="target-confirmation-1",
        ),
        path=path,
    )
    return ledger, path, snapshot, proposal


def _trade_row(
    trade_id="ext-trade-1",
    order_id="ext-order-1",
    symbol=NEW_SYMBOL,
    side="BUY",
    quantity=2,
    price_paise=20_000,
    exchange="NSE",
    reported_at="2026-12-18T15:30:00+05:30",
    symbol_code="tok-synd",
    product_type="DELIVERY",
    **overrides,
):
    row = {
        "trade_id": trade_id,
        "order_id": order_id,
        "symbol": symbol,
        "side": side,
        "quantity": quantity,
        "price_paise": price_paise,
        "exchange": exchange,
        "reported_at": reported_at,
        "symbol_token": symbol_code,
        "product_type": product_type,
    }
    row.update(overrides)
    return row


def _order_row(
    order_id="ext-order-1",
    symbol=NEW_SYMBOL,
    side="BUY",
    status="COMPLETE",
    quantity=2,
    filled_quantity=None,
    pending_quantity=0,
    exchange="NSE",
    price_paise=20_000,
    reported_at="2026-12-18T15:30:00+05:30",
    symbol_code="tok-synd",
    product_type="DELIVERY",
    **overrides,
):
    row = {
        "order_id": order_id,
        "symbol": symbol,
        "side": side,
        "status": status,
        "quantity": quantity,
        "filled_quantity": quantity if filled_quantity is None else filled_quantity,
        "pending_quantity": pending_quantity,
        "exchange": exchange,
        "price_paise": price_paise,
        "reported_at": reported_at,
        "symbol_token": symbol_code,
        "product_type": product_type,
        "exchange_order_id": "ex-" + order_id,
    }
    row.update(overrides)
    return row


def _external_snapshot(
    trades,
    orders,
    *,
    account_id="synthetic-account",
    holdings_rows=None,
    observed_at=None,
    funds=None,
    **overrides,
):
    observed = observed_at or OBSERVED
    kwargs = {
        "account_id": account_id,
        "observed_at": observed,
        "holdings": readiness.SectionRead(
            status="OK", rows=tuple(holdings_rows or _holdings_rows())
        ),
        "trades": readiness.SectionRead(status="OK", rows=tuple(trades)),
        "orders": readiness.SectionRead(status="OK", rows=tuple(orders)),
    }
    if funds is not None:
        kwargs["funds"] = funds
    kwargs.update(overrides)
    return _snapshot(**kwargs)


def _apply_external_trade(
    ledger,
    *,
    trade=None,
    order=None,
    trade_id=None,
    source_receipt="external-note-1",
    isin=SECURITIES[NEW_SYMBOL].isin,
    session=OPENING,
    request_time=REQUEST,
    snapshot_kwargs=None,
    holdings_rows=None,
):
    trade = trade if trade is not None else _trade_row()
    order = order if order is not None else _order_row()
    trade_id = trade.get("trade_id") if trade_id is None else trade_id
    snapshot = _external_snapshot(
        (trade,),
        (order,),
        holdings_rows=holdings_rows,
        **(snapshot_kwargs or {}),
    )
    return readiness.reconcile_external_manual_trade(
        ledger,
        trade_id=trade_id,
        source_receipt=source_receipt,
        snapshot=snapshot,
        request_time=request_time,
        isin=isin,
        session=session,
    )


def _transition_provenance(**overrides):
    base = {
        "source_account_id": "source-account",
        "source_opening_session": OPENING,
        "source_ledger_sha256": "b" * 64,
        "source_proposal_digest": "c" * 64,
    }
    base.update(overrides)
    return base


def _write_private_json(path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    path.write_text(json.dumps(document))
    os.chmod(path, 0o600)
    return path


def _write_ledger_json(path, ledger):
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    path.write_text(json.dumps(ledger, sort_keys=True))
    os.chmod(path, 0o600)
    return path


def _returns():
    values = [0.01 if i % 2 else -0.009 for i in range(232)]
    values.extend((0.06 if i % 2 else -0.06) for i in range(20))
    return tuple(values)


def _scan():
    returns = _returns()
    sessions = readiness._reference_sessions(OPENING, len(returns))
    return readiness.SessionScan(
        session=OPENING,
        receipt="receipt-" + OPENING,
        ranking=RANKING,
        shortlist=SHORTLIST,
        securities=SECURITIES,
        closes_paise={
            symbol: (index + 1) * 10_000 for index, symbol in enumerate(ALL_SYMBOLS)
        },
        breadth_pct=60.0,
        median_pct=0.0,
        reference_history={
            "25": readiness.ReferenceHistory(
                extra_bps=0,
                sessions=sessions,
                returns=returns,
                account_receipt="synthetic-reference-receipt-25",
            ),
            "50": readiness.ReferenceHistory(
                extra_bps=25,
                sessions=sessions,
                returns=returns,
                account_receipt="synthetic-reference-receipt-50",
            ),
        },
        liquidity_reference_paise=dict.fromkeys(ALL_SYMBOLS, 10_000_000_000),
        action_checks={
            symbol: readiness.ActionCheck(
                symbol=symbol,
                isin=SECURITIES[symbol].isin,
                coverage="VERIFIED",
                checked_through=OPENING,
            )
            for symbol in ALL_SYMBOLS
        },
        calendar_verified=True,
    )


def _evidence():
    scan = _scan()
    sessions = set(scan.reference_history["25"].sessions)
    return readiness.MarketEvidence(
        request_time=REQUEST,
        market_state="AFTER_CLOSE",
        calendar_verified=True,
        latest_completed_session=OPENING,
        current_session_open=None,
        current_session_close=None,
        scans={OPENING: scan},
        quotes={},
        quote_provider_error=None,
        exchange_sessions=tuple(sorted(sessions)),
    )


def _run_review(ledger, snapshot, evidence):
    return readiness.run_review(
        ledger,
        snapshot,
        evidence,
        request_time=evidence.request_time,
        recheck=lambda: (snapshot, evidence),
    )


def _proposal_with_digest(proposal):
    updated = copy.deepcopy(proposal)
    updated["proposal_digest"] = readiness.canonical_digest(
        {key: value for key, value in updated.items() if key != "proposal_digest"}
    )
    return updated


def _confirm(proposal, *, reference="confirmation-1"):
    return readiness.Confirmation(
        approved=True,
        proposal_digest=proposal["proposal_digest"],
        confirmed_by="synthetic-owner",
        confirmed_at=REQUEST,
        reference=reference,
    )


# ---------------------------------------------------------------------------
# Shared external lot helper, apply_external_activity and replay consistency
# ---------------------------------------------------------------------------


def test_apply_external_lot_delta_sell_consumes_ascending_lot_ids_and_is_pure():
    lots = [
        {
            "lot_id": "lot-b",
            "symbol": NEW_SYMBOL,
            "isin": SECURITIES[NEW_SYMBOL].isin,
            "shares": 4,
            "managed_by": "EXTERNAL",
            "origin": "opening",
            "source_receipt": "r1",
        },
        {
            "lot_id": "lot-a",
            "symbol": NEW_SYMBOL,
            "isin": SECURITIES[NEW_SYMBOL].isin,
            "shares": 3,
            "managed_by": "EXTERNAL",
            "origin": "opening",
            "source_receipt": "r2",
        },
        {
            "lot_id": "other",
            "symbol": HOLDING,
            "isin": SECURITIES[HOLDING].isin,
            "shares": 9,
            "managed_by": "EXTERNAL",
            "origin": "opening",
            "source_receipt": "r3",
        },
    ]
    original = copy.deepcopy(lots)
    activity = {
        "event_id": "ev-sell",
        "managed_by": "EXTERNAL",
        "side": "SELL",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 5,
        "source_receipt": "manual-note",
    }
    result = readiness._apply_external_lot_delta(lots, activity)
    assert lots == original
    assert [(lot["lot_id"], lot["shares"]) for lot in result] == [
        ("lot-b", 2),
        ("other", 9),
    ]


def test_apply_external_lot_delta_sell_only_matching_and_exceeding_fails():
    lots = [
        {
            "lot_id": "lot-a",
            "symbol": NEW_SYMBOL,
            "isin": SECURITIES[NEW_SYMBOL].isin,
            "shares": 2,
            "managed_by": "EXTERNAL",
        },
        {
            "lot_id": "lot-b",
            "symbol": NEW_SYMBOL,
            "isin": SECURITIES[OFF_LIST].isin,
            "shares": 8,
            "managed_by": "EXTERNAL",
        },
    ]
    with pytest.raises(
        readiness.ReadinessError, match="EXTERNAL_SELL_EXCEEDS_EXTERNAL_HOLDINGS"
    ):
        readiness._apply_external_lot_delta(
            lots,
            {
                "event_id": "ev-exceed",
                "managed_by": "EXTERNAL",
                "side": "SELL",
                "symbol": NEW_SYMBOL,
                "isin": SECURITIES[NEW_SYMBOL].isin,
                "shares": 3,
                "source_receipt": "note",
            },
        )
    kept = readiness._apply_external_lot_delta(
        lots,
        {
            "event_id": "ev-sell",
            "managed_by": "EXTERNAL",
            "side": "SELL",
            "symbol": NEW_SYMBOL,
            "isin": SECURITIES[NEW_SYMBOL].isin,
            "shares": 2,
            "source_receipt": "note",
        },
    )
    assert [(lot["lot_id"], lot["shares"]) for lot in kept] == [("lot-b", 8)]
    assert lots[0]["shares"] == 2


def test_apply_external_lot_delta_buy_appends_exact_lot_and_checks_collision():
    lots = [
        {
            "lot_id": "lot-existing",
            "symbol": NEW_SYMBOL,
            "isin": SECURITIES[NEW_SYMBOL].isin,
            "shares": 2,
            "managed_by": "EXTERNAL",
        }
    ]
    activity = {
        "event_id": "ev-buy",
        "lot_id": "lot-new",
        "managed_by": "EXTERNAL",
        "side": "BUY",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 3,
        "source_receipt": "note-1",
    }
    result = readiness._apply_external_lot_delta(lots, activity)
    assert lots[0]["shares"] == 2 and len(lots) == 1
    assert result[-1] == {
        "lot_id": "lot-new",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 3,
        "managed_by": "EXTERNAL",
        "origin": "reconciled_external_trade",
        "source_receipt": "note-1",
    }
    assert list(result[-1]) == [
        "lot_id",
        "symbol",
        "isin",
        "shares",
        "managed_by",
        "origin",
        "source_receipt",
    ]
    with pytest.raises(readiness.ReadinessError, match="EXTERNAL_LOT_ID_CONFLICT"):
        readiness._apply_external_lot_delta(lots, dict(activity, lot_id="lot-existing"))
    default_lot = readiness._apply_external_lot_delta(
        lots, {k: v for k, v in activity.items() if k != "lot_id"}
    )
    assert default_lot[-1]["lot_id"] == "external:ev-buy"


@pytest.mark.parametrize(
    ("activity", "code"),
    [
        ({"event_id": None}, "EXTERNAL_EVENT_ID_MISSING"),
        ({"event_id": " "}, "EXTERNAL_EVENT_ID_MISSING"),
        ({"event_id": 3}, "EXTERNAL_EVENT_ID_MISSING"),
        ({"managed_by": "STRATEGY"}, "EXTERNAL_ACTIVITY_REQUIRES_EXTERNAL_OWNER"),
        ({"side": "HOLD"}, "INVALID_EXTERNAL_ACTIVITY"),
        ({"symbol": ""}, "INVALID_EXTERNAL_ACTIVITY"),
        ({"symbol": None}, "INVALID_EXTERNAL_ACTIVITY"),
        ({"isin": "BAD"}, "INVALID_EXTERNAL_ACTIVITY"),
        ({"shares": 0}, "INVALID_EXTERNAL_ACTIVITY"),
        ({"shares": True}, "INVALID_EXTERNAL_ACTIVITY"),
        ({"source_receipt": " "}, "INVALID_EXTERNAL_ACTIVITY"),
        ({"lot_id": 3}, "INVALID_EXTERNAL_ACTIVITY"),
        ({"lot_id": ["lot"]}, "INVALID_EXTERNAL_ACTIVITY"),
        ({"lot_id": " "}, "INVALID_EXTERNAL_ACTIVITY"),
    ],
)
def test_apply_external_lot_delta_validation_codes(activity, code):
    base = {
        "event_id": "ev-1",
        "managed_by": "EXTERNAL",
        "side": "BUY",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 1,
        "source_receipt": "note",
    }
    base.update(activity)
    with pytest.raises(readiness.ReadinessError, match=code):
        readiness._apply_external_lot_delta([], base)


def test_apply_external_activity_in_place_idempotent_and_atomic_on_failure(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    event = {
        "event_id": "manual-sell-1",
        "managed_by": "EXTERNAL",
        "side": "SELL",
        "symbol": EXTERNAL,
        "isin": SECURITIES[EXTERNAL].isin,
        "shares": 2,
        "source_receipt": "manual-note",
    }
    applied = readiness.apply_external_activity(ledger, event)
    assert applied == {
        "status": "EXTERNAL_ACTIVITY_APPLIED",
        "event_id": "manual-sell-1",
    }
    assert ledger["external_holdings"][0]["shares"] == 5
    assert ledger["processed_external_events"]["manual-sell-1"] == {
        "digest": readiness.canonical_digest(event),
        "side": "SELL",
        "shares": 2,
    }
    assert ledger["external_events"] == [event]
    duplicate = readiness.apply_external_activity(ledger, event)
    assert duplicate == {
        "status": "DUPLICATE_EXTERNAL_EVENT_IGNORED",
        "event_id": "manual-sell-1",
    }
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(
        readiness.ReadinessError, match="EXTERNAL_SELL_EXCEEDS_EXTERNAL_HOLDINGS"
    ):
        readiness.apply_external_activity(
            ledger, dict(event, event_id="manual-sell-2", shares=99)
        )
    assert json.dumps(ledger, sort_keys=True) == before
    with pytest.raises(readiness.ReadinessError, match="EXTERNAL_LOT_ID_CONFLICT"):
        readiness.apply_external_activity(
            ledger,
            {
                "event_id": "manual-buy-collide",
                "managed_by": "EXTERNAL",
                "side": "BUY",
                "symbol": NEW_SYMBOL,
                "isin": SECURITIES[NEW_SYMBOL].isin,
                "shares": 1,
                "lot_id": "open-syna",
                "source_receipt": "manual-note",
            },
        )
    assert json.dumps(ledger, sort_keys=True) == before
    with pytest.raises(
        readiness.ReadinessError, match="DUPLICATE_EXTERNAL_EVENT_CONFLICT"
    ):
        readiness.apply_external_activity(ledger, dict(event, shares=1))
    assert json.dumps(ledger, sort_keys=True) == before


def test_apply_external_activity_buy_lot_id_collision_and_replay(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    event = {
        "event_id": "manual-buy-1",
        "lot_id": "custom-external-lot",
        "managed_by": "EXTERNAL",
        "side": "BUY",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 3,
        "source_receipt": "manual-note",
    }
    applied = readiness.apply_external_activity(ledger, event)
    assert applied["status"] == "EXTERNAL_ACTIVITY_APPLIED"
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    with pytest.raises(readiness.ReadinessError, match="EXTERNAL_LOT_ID_CONFLICT"):
        readiness.apply_external_activity(
            ledger,
            dict(
                event,
                event_id="manual-buy-2",
                shares=1,
                lot_id="custom-external-lot",
            ),
        )
    with pytest.raises(readiness.ReadinessError, match="INVALID_EXTERNAL_ACTIVITY"):
        readiness.apply_external_activity(ledger, dict(event, event_id="bad", lot_id=4))


# ---------------------------------------------------------------------------
# reconcile_external_manual_trade: positive evidence binding and atomicity
# ---------------------------------------------------------------------------


def test_reconcile_external_buy_records_external_lot_only_and_replays(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before_strategy = json.dumps(ledger["strategy_lots"], sort_keys=True)
    before_allocations = json.dumps(ledger["allocations"], sort_keys=True)
    before_orders = json.dumps(ledger["orders"], sort_keys=True)
    trade = _trade_row()
    order = _order_row()
    result = _apply_external_trade(ledger, trade=trade, order=order)
    assert result == {
        "status": "EXTERNAL_ACTIVITY_APPLIED",
        "event_id": "external:ext-trade-1",
        "trade_id": "ext-trade-1",
    }
    assert json.dumps(ledger["strategy_lots"], sort_keys=True) == before_strategy
    assert json.dumps(ledger["allocations"], sort_keys=True) == before_allocations
    assert json.dumps(ledger["orders"], sort_keys=True) == before_orders
    new_lot = ledger["external_holdings"][-1]
    assert new_lot == {
        "lot_id": "external:ext-trade-1",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 2,
        "managed_by": "EXTERNAL",
        "origin": "reconciled_external_trade",
        "source_receipt": "external-note-1",
    }
    assert ledger["processed_external_events"]["external:ext-trade-1"] == {
        "digest": readiness.canonical_digest(ledger["external_events"][-1]),
        "side": "BUY",
        "shares": 2,
    }
    recorded = ledger["external_events"][-1]
    assert recorded == {
        "event_id": "external:ext-trade-1",
        "lot_id": "external:ext-trade-1",
        "trade_id": "ext-trade-1",
        "order_id": "ext-order-1",
        "managed_by": "EXTERNAL",
        "side": "BUY",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 2,
        "session": OPENING,
        "price_paise": 20_000,
        "source_receipt": "external-note-1",
        "reported_at": "2026-12-18T15:30:00+05:30",
        "order_reported_at": "2026-12-18T15:30:00+05:30",
        "symbol_token": "tok-synd",
        "product_type": "DELIVERY",
        "origin_kind": "BROKER_TRADE_SNAPSHOT",
    }
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    duplicate = _apply_external_trade(ledger, trade=trade, order=order)
    assert duplicate == {
        "status": "DUPLICATE_EXTERNAL_EVENT_IGNORED",
        "event_id": "external:ext-trade-1",
    }
    assert ledger["revision"] == 1


def test_reconcile_external_sell_reduces_only_external_lot(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    trade = _trade_row(
        trade_id="ext-sell-1",
        order_id="ext-sell-order-1",
        symbol=EXTERNAL,
        side="SELL",
        quantity=3,
        price_paise=15_000,
        symbol_code="tok-sync",
    )
    order = _order_row(
        order_id="ext-sell-order-1",
        symbol=EXTERNAL,
        side="SELL",
        quantity=3,
        price_paise=15_000,
        symbol_code="tok-sync",
    )
    before_strategy = json.dumps(ledger["strategy_lots"], sort_keys=True)
    before_cash = json.dumps(ledger["allocations"], sort_keys=True)
    result = _apply_external_trade(
        ledger,
        trade=trade,
        order=order,
        isin=SECURITIES[EXTERNAL].isin,
    )
    assert result["status"] == "EXTERNAL_ACTIVITY_APPLIED"
    assert json.dumps(ledger["strategy_lots"], sort_keys=True) == before_strategy
    assert json.dumps(ledger["allocations"], sort_keys=True) == before_cash
    assert ledger["external_holdings"][0]["lot_id"] == "ext-sync"
    assert ledger["external_holdings"][0]["shares"] == 4
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"


def test_reconcile_external_duplicate_conflict_and_whitespace_receipt(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    trade = _trade_row()
    order = _order_row()
    _apply_external_trade(ledger, trade=trade, order=order, source_receipt="note-1")
    before = json.dumps(ledger, sort_keys=True)
    # Same trade with only surrounding whitespace in receipt is the same digest.
    duplicate = _apply_external_trade(
        ledger, trade=trade, order=order, source_receipt="  note-1  "
    )
    assert duplicate["status"] == "DUPLICATE_EXTERNAL_EVENT_IGNORED"
    assert json.dumps(ledger, sort_keys=True) == before
    with pytest.raises(
        readiness.ReadinessError, match="DUPLICATE_EXTERNAL_EVENT_CONFLICT"
    ):
        _apply_external_trade(ledger, trade=trade, order=order, source_receipt="other")
    assert json.dumps(ledger, sort_keys=True) == before


def test_reconcile_external_trade_rejected_on_dedicated_ledger(tmp_path):
    ledger, _, _, _ = _init_dedicated_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(
        readiness.ReadinessError, match="EXTERNAL_TRADE_ON_DEDICATED_ACCOUNT"
    ):
        _apply_external_trade(ledger)
    assert json.dumps(ledger, sort_keys=True) == before


def test_reconcile_and_save_external_trade_writes_0600_and_duplicate_no_rewrite(
    tmp_path,
):
    os.chmod(tmp_path, 0o700)
    ledger, path, _ = _init_shared_ledger(tmp_path)
    readiness.save_ledger(path, ledger)
    assert path.stat().st_mode & 0o777 == 0o600
    trade = _trade_row()
    order = _order_row()
    snapshot = _external_snapshot((trade,), (order,))
    applied = readiness.reconcile_and_save_external_trade(
        tmp_path,
        ledger_path=path,
        trade_id="ext-trade-1",
        source_receipt="external-note-1",
        isin=SECURITIES[NEW_SYMBOL].isin,
        session=OPENING,
        request_time=REQUEST,
        snapshot_reader=lambda _root, _obs, _account: snapshot,
    )
    assert applied["status"] == "EXTERNAL_ACTIVITY_APPLIED"
    assert path.stat().st_mode & 0o777 == 0o600
    first_bytes = path.read_bytes()
    stored = readiness.load_ledger(path)
    assert readiness.replay_ledger(stored)["status"] == "REPLAY_MATCH"
    assert any(
        lot["lot_id"] == "external:ext-trade-1" for lot in stored["external_holdings"]
    )
    duplicate = readiness.reconcile_and_save_external_trade(
        tmp_path,
        ledger_path=path,
        trade_id="ext-trade-1",
        source_receipt="external-note-1",
        isin=SECURITIES[NEW_SYMBOL].isin,
        session=OPENING,
        request_time=REQUEST,
        snapshot_reader=lambda _root, _obs, _account: snapshot,
    )
    assert duplicate["status"] == "DUPLICATE_EXTERNAL_EVENT_IGNORED"
    assert path.read_bytes() == first_bytes


def test_reconcile_and_save_external_trade_validates_root_and_leaves_file_on_error(
    tmp_path,
):
    os.chmod(tmp_path, 0o700)
    ledger, path, _ = _init_shared_ledger(tmp_path)
    readiness.save_ledger(path, ledger)
    before = path.read_bytes()
    snapshot = _external_snapshot((_trade_row(),), (_order_row(),))
    with pytest.raises(
        readiness.ReadinessError, match="EXTERNAL_TRADE_SNAPSHOT_MISMATCH"
    ):
        readiness.reconcile_and_save_external_trade(
            tmp_path,
            ledger_path=path,
            trade_id="missing-trade",
            source_receipt="external-note-1",
            isin=SECURITIES[NEW_SYMBOL].isin,
            request_time=REQUEST,
            snapshot_reader=lambda _root, _obs, _account: snapshot,
        )
    assert path.read_bytes() == before
    with pytest.raises(
        readiness.ReadinessError, match="EXTERNAL_TRADE_EVIDENCE_INVALID"
    ):
        readiness.reconcile_and_save_external_trade(
            tmp_path,
            ledger_path=path,
            trade_id=" bad ",
            source_receipt="external-note-1",
            request_time=REQUEST,
            snapshot_reader=lambda _root, _obs, _account: snapshot,
        )
    assert path.read_bytes() == before
    loose = tmp_path / "loose"
    loose.mkdir()
    os.chmod(loose, 0o755)  # noqa: S103 - deliberate unsafe root fixture
    with pytest.raises(readiness.ReadinessError, match="UNSAFE_DATA_ROOT"):
        readiness.reconcile_and_save_external_trade(
            loose,
            ledger_path=path,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            request_time=REQUEST,
            snapshot_reader=lambda _root, _obs, _account: snapshot,
        )
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "changes",
    [
        {"trade_id": " bad "},
        {"trade_id": ""},
        {"trade_id": 7},
        {"source_receipt": ""},
        {"source_receipt": "   "},
        {"source_receipt": None},
    ],
)
def test_reconcile_external_manual_trade_rejects_bad_identity_inputs(tmp_path, changes):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    kwargs = {
        "trade_id": "ext-trade-1",
        "source_receipt": "external-note-1",
        "snapshot": _external_snapshot((_trade_row(),), (_order_row(),)),
        "request_time": REQUEST,
        "isin": SECURITIES[NEW_SYMBOL].isin,
    }
    kwargs.update(changes)
    with pytest.raises(
        readiness.ReadinessError, match="EXTERNAL_TRADE_EVIDENCE_INVALID"
    ):
        readiness.reconcile_external_manual_trade(ledger, **kwargs)
    assert json.dumps(ledger, sort_keys=True) == before


def test_reconcile_external_manual_trade_rejects_naive_request_time(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    with pytest.raises(readiness.ReadinessError, match="INVALID_TIMESTAMP"):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            snapshot=_external_snapshot((_trade_row(),), (_order_row(),)),
            request_time=datetime(2026, 12, 18, 16, 0),
            isin=SECURITIES[NEW_SYMBOL].isin,
        )


@pytest.mark.parametrize(
    ("snapshot_change", "expected"),
    [
        ({"account_id": "other-account"}, "EXTERNAL_TRADE_ACCOUNT_MISMATCH"),
        (
            {"returned_account_ids": ("other-account",)},
            "EXTERNAL_TRADE_ACCOUNT_MISMATCH",
        ),
        (
            {"trades": readiness.SectionRead(status="FAILED", rows=(_trade_row(),))},
            "EXTERNAL_TRADE_SNAPSHOT_INVALID",
        ),
        (
            {"trades": readiness.SectionRead(status="NULL", rows=(_trade_row(),))},
            "EXTERNAL_TRADE_SNAPSHOT_INVALID",
        ),
        (
            {
                "trades": readiness.SectionRead(
                    status="TRUNCATED", rows=(_trade_row(),), limitation="TRUNCATED"
                )
            },
            "EXTERNAL_TRADE_SNAPSHOT_INVALID",
        ),
        (
            {
                "trades": readiness.SectionRead(
                    status="OK", rows=(_trade_row(),), pagination_complete=False
                )
            },
            "EXTERNAL_TRADE_SNAPSHOT_INVALID",
        ),
        (
            {
                "trades": readiness.SectionRead(
                    status="OK", rows=(_trade_row(),), limitation="PARTIAL"
                )
            },
            "EXTERNAL_TRADE_SNAPSHOT_INVALID",
        ),
        (
            {
                "trades": readiness.SectionRead(
                    status="OK", rows=(_trade_row(),), limitations=("LIMIT",)
                )
            },
            "EXTERNAL_TRADE_SNAPSHOT_INVALID",
        ),
        (
            {"orders": readiness.SectionRead(status="FAILED", rows=(_order_row(),))},
            "EXTERNAL_TRADE_SNAPSHOT_INVALID",
        ),
        (
            {
                "orders": readiness.SectionRead(
                    status="OK", rows=(_order_row(),), pagination_complete=False
                )
            },
            "EXTERNAL_TRADE_SNAPSHOT_INVALID",
        ),
        (
            {"observed_at": datetime(2026, 12, 17, 15, 45, tzinfo=IST)},
            "EXTERNAL_TRADE_SNAPSHOT_INVALID",
        ),
        (
            {"observed_at": datetime(2026, 12, 18, 16, 5, tzinfo=IST)},
            "EXTERNAL_TRADE_SNAPSHOT_INVALID",
        ),
        (
            {"observed_at": datetime(2026, 12, 18, 15, 45)},
            "EXTERNAL_TRADE_SNAPSHOT_INVALID",
        ),
    ],
)
def test_reconcile_external_manual_trade_snapshot_section_and_account_checks(
    tmp_path, snapshot_change, expected
):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    base = {
        "trades": readiness.SectionRead(status="OK", rows=(_trade_row(),)),
        "orders": readiness.SectionRead(status="OK", rows=(_order_row(),)),
    }
    base.update(snapshot_change)
    snapshot = _snapshot(**base)
    with pytest.raises(readiness.ReadinessError, match=expected):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            isin=SECURITIES[NEW_SYMBOL].isin,
        )
    assert json.dumps(ledger, sort_keys=True) == before


@pytest.mark.parametrize(
    ("rows_override", "code"),
    [
        ((_trade_row(trade_id="other-trade"),), "EXTERNAL_TRADE_SNAPSHOT_MISMATCH"),
        (
            (_trade_row(), _trade_row(order_id="ext-order-2")),
            "EXTERNAL_TRADE_SNAPSHOT_MISMATCH",
        ),
        (
            (
                _trade_row(
                    symbol="",
                    symbol_code="tok-synd",
                ),
            ),
            "EXTERNAL_TRADE_EVIDENCE_INVALID",
        ),
        ((_trade_row(side="HOLD"),), "EXTERNAL_TRADE_EVIDENCE_INVALID"),
        ((_trade_row(quantity=0),), "EXTERNAL_TRADE_EVIDENCE_INVALID"),
        ((_trade_row(quantity="2"),), "EXTERNAL_TRADE_EVIDENCE_INVALID"),
        ((_trade_row(quantity=True),), "EXTERNAL_TRADE_EVIDENCE_INVALID"),
        ((_trade_row(price_paise=0),), "EXTERNAL_TRADE_EVIDENCE_INVALID"),
        ((_trade_row(price_paise=-5),), "EXTERNAL_TRADE_EVIDENCE_INVALID"),
        ((_trade_row(exchange="BSE"),), "EXTERNAL_TRADE_EVIDENCE_INVALID"),
        ((_trade_row(order_id=""),), "EXTERNAL_TRADE_EVIDENCE_INVALID"),
        ((_trade_row(order_id=None),), "EXTERNAL_TRADE_EVIDENCE_INVALID"),
    ],
)
def test_reconcile_external_manual_trade_trade_row_validation(
    tmp_path, rows_override, code
):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    snapshot = _external_snapshot(rows_override, (_order_row(),))
    with pytest.raises(readiness.ReadinessError, match=code):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            isin=SECURITIES[NEW_SYMBOL].isin,
        )
    assert json.dumps(ledger, sort_keys=True) == before


@pytest.mark.parametrize(
    ("trade_changes", "expected"),
    [
        ({"reported_at": None}, "EXTERNAL_TRADE_TIMESTAMP_MISSING"),
        ({"reported_at": ""}, "EXTERNAL_TRADE_TIMESTAMP_MISSING"),
        ({"reported_at": "15:30:00"}, "EXTERNAL_TRADE_TIMESTAMP_MISSING"),
        (
            {"reported_at": "2026-12-18T15:50:00+05:30"},
            "EXTERNAL_TRADE_SNAPSHOT_MISMATCH",
        ),
        ({"reported_at": "2026-12-19"}, "EXTERNAL_TRADE_SNAPSHOT_MISMATCH"),
        ({"reported_at": "not-a-timestamp"}, "MANUAL_TRADE_TIMESTAMP_INVALID"),
    ],
)
def test_reconcile_external_manual_trade_trade_timestamp_bounds(
    tmp_path, trade_changes, expected
):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    snapshot = _external_snapshot((_trade_row(**trade_changes),), (_order_row(),))
    with pytest.raises(readiness.ReadinessError, match=expected):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            isin=SECURITIES[NEW_SYMBOL].isin,
        )
    assert json.dumps(ledger, sort_keys=True) == before


def test_reconcile_external_manual_trade_session_argument_mismatch(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(
        readiness.ReadinessError, match="EXTERNAL_TRADE_SESSION_MISMATCH"
    ):
        _apply_external_trade(
            ledger,
            trade=_trade_row(),
            order=_order_row(),
            session="2026-12-17",
        )
    assert json.dumps(ledger, sort_keys=True) == before


@pytest.mark.parametrize(
    ("order_changes", "expected"),
    [
        ({"status": "ACKNOWLEDGED"}, "EXTERNAL_TRADE_ORDER_MISMATCH"),
        ({"status": "REJECTED"}, None),
        ({"symbol": "OTHER"}, "EXTERNAL_TRADE_ORDER_MISMATCH"),
        ({"side": "SELL"}, "EXTERNAL_TRADE_ORDER_MISMATCH"),
        ({"exchange": "BSE"}, "EXTERNAL_TRADE_ORDER_MISMATCH"),
        ({"order_id": "other-order"}, "EXTERNAL_TRADE_ORDER_MISMATCH"),
        ({"reported_at": None}, "EXTERNAL_TRADE_ORDER_MISMATCH"),
        ({"reported_at": "bad-time"}, "EXTERNAL_TRADE_ORDER_MISMATCH"),
        ({"reported_at": "15:30:00"}, "EXTERNAL_TRADE_ORDER_MISMATCH"),
        ({"reported_at": "2026-12-18T15:50:00+05:30"}, "EXTERNAL_TRADE_ORDER_MISMATCH"),
        ({"symbol_token": "other-token"}, "EXTERNAL_TRADE_SNAPSHOT_MISMATCH"),
        ({"symbol_token": ""}, "EXTERNAL_TRADE_SNAPSHOT_MISMATCH"),
        ({"product_type": "INTRADAY"}, "EXTERNAL_TRADE_SNAPSHOT_MISMATCH"),
    ],
)
def test_reconcile_external_manual_trade_order_evidence_validation(
    tmp_path, order_changes, expected
):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    if expected is None:
        # Terminal REJECTED orders are accepted order evidence.
        order = _order_row(**order_changes)
        result = _apply_external_trade(
            ledger, trade=_trade_row(quantity=1), order=order
        )
        assert result["status"] == "EXTERNAL_ACTIVITY_APPLIED"
        return
    before = json.dumps(ledger, sort_keys=True)
    snapshot = _external_snapshot((_trade_row(),), (_order_row(**order_changes),))
    with pytest.raises(readiness.ReadinessError, match=expected):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            isin=SECURITIES[NEW_SYMBOL].isin,
        )
    assert json.dumps(ledger, sort_keys=True) == before


@pytest.mark.parametrize(
    ("trade_field", "order_field"),
    [("symbol_token", "symbol_token"), ("product_type", "product_type")],
)
def test_reconcile_external_manual_trade_requires_tokens_on_both_rows(
    tmp_path, trade_field, order_field
):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    trade = _trade_row()
    trade.pop(trade_field)
    snapshot = _external_snapshot((trade,), (_order_row(),))
    with pytest.raises(
        readiness.ReadinessError, match="EXTERNAL_TRADE_SNAPSHOT_MISMATCH"
    ):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            isin=SECURITIES[NEW_SYMBOL].isin,
        )
    assert json.dumps(ledger, sort_keys=True) == before


def test_reconcile_external_manual_trade_quantities_cumulative_and_order_alias(
    tmp_path,
):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    shared_order = _order_row(
        order_id="order-4",
        symbol=NEW_SYMBOL,
        quantity=4,
        filled_quantity=4,
        price_paise=20_000,
    )
    first = _trade_row(
        trade_id="ext-fill-1",
        order_id="order-4",
        quantity=2,
    )
    second = _trade_row(
        trade_id="ext-fill-2",
        order_id="order-4",
        quantity=2,
    )
    third = _trade_row(
        trade_id="ext-fill-3",
        order_id="order-4",
        quantity=1,
    )
    assert (
        _apply_external_trade(ledger, trade=first, order=shared_order)["status"]
        == "EXTERNAL_ACTIVITY_APPLIED"
    )
    assert (
        _apply_external_trade(ledger, trade=second, order=shared_order)["status"]
        == "EXTERNAL_ACTIVITY_APPLIED"
    )
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError, match="EXTERNAL_TRADE_EXCEEDS_ORDER"):
        _apply_external_trade(ledger, trade=third, order=shared_order)
    assert json.dumps(ledger, sort_keys=True) == before
    # A different order does not contribute to this order's cumulative total.
    other_order = _order_row(
        order_id="order-other",
        symbol=NEW_SYMBOL,
        quantity=1,
        filled_quantity=1,
        price_paise=20_000,
    )
    other_trade = _trade_row(
        trade_id="ext-other-1",
        order_id="order-other",
        quantity=1,
    )
    assert (
        _apply_external_trade(ledger, trade=other_trade, order=other_order)["status"]
        == "EXTERNAL_ACTIVITY_APPLIED"
    )


def test_reconcile_external_manual_trade_exceeds_quantity_but_not_filled(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    order = _order_row(
        order_id="order-3",
        symbol=NEW_SYMBOL,
        quantity=3,
        filled_quantity=4,
        price_paise=20_000,
    )
    trade = _trade_row(
        trade_id="ext-over-qty",
        order_id="order-3",
        quantity=4,
    )
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError, match="EXTERNAL_TRADE_EXCEEDS_ORDER"):
        _apply_external_trade(ledger, trade=trade, order=order)
    assert json.dumps(ledger, sort_keys=True) == before
    order2 = _order_row(
        order_id="order-4",
        symbol=NEW_SYMBOL,
        quantity=4,
        filled_quantity=3,
        price_paise=20_000,
    )
    trade2 = _trade_row(
        trade_id="ext-over-filled",
        order_id="order-4",
        quantity=4,
    )
    with pytest.raises(readiness.ReadinessError, match="EXTERNAL_TRADE_EXCEEDS_ORDER"):
        _apply_external_trade(ledger, trade=trade2, order=order2)
    assert json.dumps(ledger, sort_keys=True) == before


def test_reconcile_external_manual_trade_prior_strategy_and_external_shares_count(
    tmp_path,
):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    order = _order_row(
        order_id="order-shared",
        symbol=NEW_SYMBOL,
        quantity=3,
        filled_quantity=3,
        price_paise=20_000,
    )
    # Existing external event on the same order consumes two shares.
    pre_external = _trade_row(
        trade_id="ext-prior",
        order_id="order-shared",
        quantity=2,
    )
    assert (
        _apply_external_trade(ledger, trade=pre_external, order=order)["status"]
        == "EXTERNAL_ACTIVITY_APPLIED"
    )
    # A strategy fill with the same order id also consumes shares (1 left).
    ledger_ok = dict(ledger)
    strategy_fill = {
        "fill_id": "strategy-prior",
        "order_id": "order-shared",
        "allocation": "0",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "side": "BUY",
        "shares": 1,
        "price_paise": 20_000,
        "net_cash_paise": 20_040,
        "session": OPENING,
        "reconciled": True,
    }
    ledger_ok["processed_fills"] = {
        "strategy-prior": {
            "digest": readiness.canonical_digest(strategy_fill),
            "fill": strategy_fill,
        }
    }
    candidate = _trade_row(
        trade_id="ext-after",
        order_id="order-shared",
        quantity=1,
    )
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError, match="EXTERNAL_TRADE_EXCEEDS_ORDER"):
        _apply_external_trade(ledger_ok, trade=candidate, order=order)
    assert json.dumps(ledger, sort_keys=True) == before


@pytest.mark.parametrize(
    "holding_rows",
    [
        [
            {
                "symbol": NEW_SYMBOL,
                "isin": SECURITIES[NEW_SYMBOL].isin,
                "settled_shares": 2,
                "unsettled_shares": 0,
            }
        ],
        [
            {
                "symbol": NEW_SYMBOL,
                "isin": SECURITIES[NEW_SYMBOL].isin,
                "settled_shares": 1,
                "unsettled_shares": 0,
            },
            {
                "symbol": NEW_SYMBOL,
                "isin": SECURITIES[HOLDING].isin,
                "settled_shares": 1,
                "unsettled_shares": 0,
            },
        ],
    ],
)
def test_reconcile_external_manual_trade_requires_hint_for_ambiguous_or_missing_isin(
    tmp_path, holding_rows
):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    snapshot = _external_snapshot(
        (_trade_row(quantity=1),),
        (_order_row(quantity=1),),
        holdings_rows=holding_rows,
    )
    if len(holding_rows) == 1:
        result = readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            isin=None,
        )
        assert result["status"] == "EXTERNAL_ACTIVITY_APPLIED"
        assert ledger["external_holdings"][-1]["isin"] == SECURITIES[NEW_SYMBOL].isin
    else:
        with pytest.raises(
            readiness.ReadinessError, match="EXTERNAL_TRADE_ISIN_REQUIRED"
        ):
            readiness.reconcile_external_manual_trade(
                ledger,
                trade_id="ext-trade-1",
                source_receipt="external-note-1",
                snapshot=snapshot,
                request_time=REQUEST,
                isin=None,
            )
        assert json.dumps(ledger, sort_keys=True) == before


def test_reconcile_external_manual_trade_missing_holding_isin_required(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    snapshot = _external_snapshot(
        (_trade_row(quantity=1),),
        (_order_row(quantity=1),),
        holdings_rows=[],
    )
    with pytest.raises(readiness.ReadinessError, match="EXTERNAL_TRADE_ISIN_REQUIRED"):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            isin=None,
        )
    assert json.dumps(ledger, sort_keys=True) == before


@pytest.mark.parametrize(
    ("isin", "holdings_rows", "code"),
    [
        ("BAD", None, "EXTERNAL_TRADE_EVIDENCE_INVALID"),
        (
            SECURITIES[HOLDING].isin,
            [
                {
                    "symbol": NEW_SYMBOL,
                    "isin": SECURITIES[NEW_SYMBOL].isin,
                    "settled_shares": 2,
                    "unsettled_shares": 0,
                }
            ],
            "EXTERNAL_TRADE_SNAPSHOT_MISMATCH",
        ),
        (
            SECURITIES[NEW_SYMBOL].isin,
            [
                {
                    "symbol": NEW_SYMBOL,
                    "isin": SECURITIES[NEW_SYMBOL].isin,
                    "settled_shares": 1,
                    "unsettled_shares": 0,
                },
                {
                    "symbol": NEW_SYMBOL,
                    "isin": SECURITIES[HOLDING].isin,
                    "settled_shares": 1,
                    "unsettled_shares": 0,
                },
            ],
            "EXTERNAL_TRADE_SNAPSHOT_MISMATCH",
        ),
    ],
)
def test_reconcile_external_manual_trade_explicit_isin_mismatch(
    tmp_path, isin, holdings_rows, code
):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    snapshot = _external_snapshot(
        (_trade_row(quantity=1),),
        (_order_row(quantity=1),),
        holdings_rows=holdings_rows,
    )
    with pytest.raises(readiness.ReadinessError, match=code):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            isin=isin,
        )
    assert json.dumps(ledger, sort_keys=True) == before


def test_reconcile_external_manual_trade_candidate_failure_leaves_ledger_untouched(
    tmp_path, monkeypatch
):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    monkeypatch.setattr(
        readiness,
        "replay_ledger",
        lambda _ledger: {"status": "REPLAY_MISMATCH", "differences": ["forced"]},
    )
    with pytest.raises(readiness.ReadinessError, match="LEDGER_REPLAY_MISMATCH"):
        _apply_external_trade(ledger)
    assert json.dumps(ledger, sort_keys=True) == before


def test_external_lot_id_collision_with_strategy_rejected_atomically(tmp_path):
    ledger, _, _ = _init_custom_shared_ledger(
        tmp_path,
        holdings_rows=_holdings_rows(),
        strategy_assignments=[
            {
                "lot_id": "external:ext-trade-1",
                "symbol": HOLDING,
                "isin": SECURITIES[HOLDING].isin,
                "allocation": "0",
                "shares": 20,
            },
            {
                "lot_id": "open-synb",
                "symbol": OFF_LIST,
                "isin": SECURITIES[OFF_LIST].isin,
                "allocation": "0",
                "shares": 5,
            },
        ],
        external_holdings=[
            {
                "lot_id": "ext-sync",
                "symbol": EXTERNAL,
                "isin": SECURITIES[EXTERNAL].isin,
                "shares": 7,
                "source_receipt": "manual-statement-1",
            }
        ],
    )
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError, match="EXTERNAL_LOT_ID_CONFLICT"):
        _apply_external_trade(ledger, trade=_trade_row(), order=_order_row())
    assert json.dumps(ledger, sort_keys=True) == before


# ---------------------------------------------------------------------------
# Ownership exclusivity in both directions and replay tamper detection
# ---------------------------------------------------------------------------


def test_strategy_then_external_same_trade_id_is_rejected(tmp_path):
    ledger, _, snapshot = _init_shared_ledger(tmp_path)
    trade = _trade_row(symbol=NEW_SYMBOL, quantity=1)
    order = _order_row(symbol=NEW_SYMBOL, quantity=1)
    strategy_snapshot = _external_snapshot((trade,), (order,))
    applied = readiness.reconcile_manual_strategy_trade(
        ledger,
        trade=trade,
        allocation="0",
        isin=SECURITIES[NEW_SYMBOL].isin,
        net_cash_paise=20_040,
        source_receipt="strategy-note-1",
        snapshot=strategy_snapshot,
        request_time=REQUEST,
        session=OPENING,
    )
    assert applied["status"] == "RECONCILED_FILL_APPLIED"
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError, match="TRADE_OWNERSHIP_CONFLICT"):
        _apply_external_trade(
            ledger, trade=trade, order=order, source_receipt="external-note-1"
        )
    assert json.dumps(ledger, sort_keys=True) == before


def test_external_then_strategy_same_trade_id_is_rejected(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    trade = _trade_row(symbol=NEW_SYMBOL, quantity=1)
    order = _order_row(symbol=NEW_SYMBOL, quantity=1)
    snapshot = _external_snapshot((trade,), (order,))
    applied = readiness.reconcile_external_manual_trade(
        ledger,
        trade_id=trade["trade_id"],
        source_receipt="external-note-1",
        snapshot=snapshot,
        request_time=REQUEST,
        isin=SECURITIES[NEW_SYMBOL].isin,
        session=OPENING,
    )
    assert applied["status"] == "EXTERNAL_ACTIVITY_APPLIED"
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError, match="TRADE_OWNERSHIP_CONFLICT"):
        readiness.reconcile_manual_strategy_trade(
            ledger,
            trade=trade,
            allocation="0",
            isin=SECURITIES[NEW_SYMBOL].isin,
            net_cash_paise=20_040,
            source_receipt="strategy-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            session=OPENING,
        )
    assert json.dumps(ledger, sort_keys=True) == before


def test_replay_detects_external_trade_id_in_strategy_fill_events(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    trade = _trade_row(symbol=NEW_SYMBOL, quantity=1)
    order = _order_row(symbol=NEW_SYMBOL, quantity=1)
    snapshot = _external_snapshot((trade,), (order,))
    readiness.reconcile_manual_strategy_trade(
        ledger,
        trade=trade,
        allocation="0",
        isin=SECURITIES[NEW_SYMBOL].isin,
        net_cash_paise=20_040,
        source_receipt="strategy-note-1",
        snapshot=snapshot,
        request_time=REQUEST,
        session=OPENING,
    )
    tampered = copy.deepcopy(ledger)
    event = {
        "event_id": "external:ext-trade-1",
        "managed_by": "EXTERNAL",
        "side": "BUY",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 1,
        "source_receipt": "external-note-1",
        "trade_id": "ext-trade-1",
    }
    tampered["external_events"].append(event)
    tampered["processed_external_events"]["external:ext-trade-1"] = {
        "digest": readiness.canonical_digest(event),
        "side": "BUY",
        "shares": 1,
    }
    replay = readiness.replay_ledger(tampered)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "trade_ownership_conflict" in replay["differences"]
    path = _write_ledger_json(tmp_path / "tampered-conflict.json", tampered)
    with pytest.raises(readiness.ReadinessError, match="LEDGER_REPLAY_MISMATCH"):
        readiness.load_ledger(path)


def test_replay_detects_duplicate_external_trade_ids(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    event = {
        "event_id": "manual-1",
        "managed_by": "EXTERNAL",
        "side": "BUY",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 1,
        "source_receipt": "note",
        "trade_id": "dup-trade",
    }
    readiness.apply_external_activity(ledger, event)
    tampered = copy.deepcopy(ledger)
    second = dict(event, event_id="manual-2")
    tampered["external_events"].append(second)
    tampered["processed_external_events"]["manual-2"] = {
        "digest": readiness.canonical_digest(second),
        "side": "BUY",
        "shares": 1,
    }
    replay = readiness.replay_ledger(tampered)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "external_trade_duplicate" in replay["differences"]
    path = _write_ledger_json(tmp_path / "tampered-dup.json", tampered)
    with pytest.raises(readiness.ReadinessError, match="LEDGER_REPLAY_MISMATCH"):
        readiness.load_ledger(path)


def test_replay_detects_lot_id_conflict_between_strategy_and_external(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    tampered = copy.deepcopy(ledger)
    event = {
        "event_id": "ev-lot-conflict",
        "lot_id": "open-syna",
        "managed_by": "EXTERNAL",
        "side": "BUY",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 1,
        "source_receipt": "note",
    }
    tampered["external_events"].append(event)
    tampered["processed_external_events"]["ev-lot-conflict"] = {
        "digest": readiness.canonical_digest(event),
        "side": "BUY",
        "shares": 1,
    }
    tampered["external_holdings"].append(
        {
            "lot_id": "open-syna",
            "symbol": NEW_SYMBOL,
            "isin": SECURITIES[NEW_SYMBOL].isin,
            "shares": 1,
            "managed_by": "EXTERNAL",
            "origin": "reconciled_external_trade",
            "source_receipt": "note",
        }
    )
    replay = readiness.replay_ledger(tampered)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "lot_id_conflict" in replay["differences"]
    path = _write_ledger_json(tmp_path / "tampered-lot.json", tampered)
    with pytest.raises(readiness.ReadinessError, match="LEDGER_REPLAY_MISMATCH"):
        readiness.load_ledger(path)


def test_replay_detects_duplicate_strategy_lot_ids_in_confirmed_proposal(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    tampered = copy.deepcopy(ledger)
    proposal = tampered["confirmed_proposal"]
    proposal["strategy_assignments"].append(
        copy.deepcopy(proposal["strategy_assignments"][0])
    )
    proposal["proposal_digest"] = readiness.canonical_digest(
        {k: v for k, v in proposal.items() if k != "proposal_digest"}
    )
    tampered["confirmation"]["proposal_digest"] = proposal["proposal_digest"]
    duplicate_lot = {
        "lot_id": "open-syna",
        "symbol": HOLDING,
        "isin": SECURITIES[HOLDING].isin,
        "allocation": "0",
        "shares": 20,
        "origin": "opening_statement",
        "opened_session": OPENING,
        "managed_by": "STRATEGY",
        "unsettled_shares": 0,
    }
    expected_lots = [
        {
            "lot_id": item["lot_id"],
            "symbol": item["symbol"],
            "isin": item["isin"],
            "allocation": item["allocation"],
            "shares": item["shares"],
            "origin": item.get("origin", "opening_statement"),
            "opened_session": OPENING,
            "managed_by": "STRATEGY",
            "unsettled_shares": 0,
        }
        for item in proposal["strategy_assignments"]
    ]
    tampered["opening_strategy_lots"] = copy.deepcopy(expected_lots)
    tampered["strategy_lots"] = [
        copy.deepcopy(lot)
        for lot in [expected_lots[0], copy.deepcopy(duplicate_lot), expected_lots[1]]
    ]
    replay = readiness.replay_ledger(tampered)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "lot_id_conflict" in replay["differences"]


def test_replay_detects_account_mode_and_transition_from_mismatches(tmp_path):
    source_ledger, source_path, _ = _init_shared_ledger(tmp_path)
    source_sha = hashlib.sha256(source_path.read_bytes()).hexdigest()
    transition_from = {
        "source_account_id": source_ledger["account_id"],
        "source_opening_session": OPENING,
        "source_ledger_sha256": source_sha,
        "source_proposal_digest": source_ledger["confirmation"]["proposal_digest"],
    }
    target_ledger, _, _, _ = _init_dedicated_ledger(
        tmp_path, account_id="target-account", transition_from=transition_from
    )
    assert readiness.replay_ledger(target_ledger)["status"] == "REPLAY_MATCH"
    mode_tampered = copy.deepcopy(target_ledger)
    mode_tampered["account_mode"] = "SHARED"
    replay = readiness.replay_ledger(mode_tampered)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "account_mode" in replay["differences"]
    transition_tampered = copy.deepcopy(target_ledger)
    transition_tampered["transition_from"]["source_ledger_sha256"] = "d" * 64
    replay2 = readiness.replay_ledger(transition_tampered)
    assert replay2["status"] == "REPLAY_MISMATCH"
    assert "transition_from" in replay2["differences"]
    proposal_invalid_mode = copy.deepcopy(target_ledger)
    proposal_invalid_mode["confirmed_proposal"]["account_mode"] = "HYBRID"
    proposal_invalid_mode["confirmed_proposal"]["proposal_digest"] = (
        readiness.canonical_digest(
            {
                k: v
                for k, v in proposal_invalid_mode["confirmed_proposal"].items()
                if k != "proposal_digest"
            }
        )
    )
    proposal_invalid_mode["confirmation"]["proposal_digest"] = proposal_invalid_mode[
        "confirmed_proposal"
    ]["proposal_digest"]
    proposal_invalid_mode["account_mode"] = "HYBRID"
    replay3 = readiness.replay_ledger(proposal_invalid_mode)
    assert replay3["status"] == "REPLAY_MISMATCH"
    assert "account_mode" in replay3["differences"]


# ---------------------------------------------------------------------------
# Bidirectional classification and review blockers
# ---------------------------------------------------------------------------


def test_classify_broker_trades_counts_conflict_pre_opening_and_unattributed():
    ledger = {
        "opening_session": OPENING,
        "processed_fills": {
            "trade-strategy": {"fill": {"fill_id": "trade-strategy"}},
            "trade-conflict": {},
        },
        "external_events": [
            {"trade_id": "trade-external"},
            {"trade_id": "trade-conflict"},
        ],
    }
    rows = [
        {
            "trade_id": "trade-strategy",
            "order_id": "o1",
            "symbol": HOLDING,
            "side": "BUY",
            "quantity": 1,
            "reported_at": "2026-12-18T15:20:00+05:30",
        },
        {
            "trade_id": "trade-external",
            "order_id": "o2",
            "symbol": HOLDING,
            "side": "BUY",
            "quantity": 1,
            "reported_at": "2026-12-18T15:21:00+05:30",
        },
        {
            "trade_id": "trade-unattributed",
            "order_id": "o3",
            "symbol": OFF_LIST,
            "side": "BUY",
            "quantity": 1,
            "reported_at": "2026-12-18T15:22:00+05:30",
        },
        {
            "trade_id": "trade-pre-opening",
            "order_id": "o4",
            "symbol": OFF_LIST,
            "side": "BUY",
            "quantity": 1,
            "reported_at": "2026-12-17T15:22:00+05:30",
        },
        {
            "trade_id": "trade-conflict",
            "order_id": "o5",
            "symbol": EXTERNAL,
            "side": "BUY",
            "quantity": 1,
            "reported_at": "2026-12-18T15:23:00+05:30",
        },
        {
            "trade_id": "trade-bad-time",
            "order_id": "o6",
            "symbol": EXTERNAL,
            "side": "BUY",
            "quantity": 1,
            "reported_at": None,
        },
    ]
    snapshot = _external_snapshot(tuple(rows), ())
    result = readiness._classify_broker_trades(ledger, snapshot)
    assert result["trades_status"] == "OK"
    assert result["strategy_count"] == 1
    assert result["external_count"] == 1
    assert result["unattributed_count"] == 2
    assert result["conflict_count"] == 1
    assert result["ownership_conflict"] is True
    assert result["unattributed"] is True
    by_id = {row["trade_id"]: row for row in result["trades"]}
    assert by_id["trade-strategy"]["classification"] == "STRATEGY"
    assert by_id["trade-external"]["classification"] == "EXTERNAL"
    assert by_id["trade-conflict"]["classification"] == "CONFLICT"
    assert by_id["trade-pre-opening"]["classification"] == "PRE_OPENING"
    assert by_id["trade-unattributed"]["classification"] == "UNATTRIBUTED"
    assert by_id["trade-bad-time"]["classification"] == "UNATTRIBUTED"
    assert all(
        list(row)
        == [
            "trade_id",
            "order_id",
            "symbol",
            "side",
            "quantity",
            "classification",
        ]
        for row in result["trades"]
    )


def test_classify_broker_trades_without_ledger_or_incomplete_section():
    rows = [
        {
            "trade_id": "t1",
            "order_id": "o1",
            "symbol": HOLDING,
            "side": "BUY",
            "quantity": 1,
            "reported_at": "2026-12-17T15:00:00+05:30",
        }
    ]
    snapshot = _external_snapshot(tuple(rows), ())
    classified = readiness._classify_broker_trades(None, snapshot)
    assert classified["unattributed_count"] == 1
    assert classified["unattributed"] is True
    assert classified["trades"][0]["classification"] == "UNATTRIBUTED"
    failed = replace(snapshot, trades=_empty("FAILED"))
    failed_result = readiness._classify_broker_trades(None, failed)
    assert failed_result["trades_status"] == "FAILED"
    assert failed_result["trades"] == []
    incomplete = replace(
        snapshot,
        trades=readiness.SectionRead(
            status="OK", rows=tuple(rows), pagination_complete=False
        ),
    )
    assert readiness._classify_broker_trades(None, incomplete)["trades"] == []


def test_reconcile_ledger_to_snapshot_adds_manual_activity_blockers(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    rows = (
        {
            "trade_id": "unknown-trade",
            "order_id": "unknown-order",
            "symbol": NEW_SYMBOL,
            "side": "BUY",
            "quantity": 1,
            "reported_at": "2026-12-18T15:30:00+05:30",
        },
    )
    order = {
        "order_id": "unknown-order",
        "symbol": NEW_SYMBOL,
        "side": "BUY",
        "status": "COMPLETE",
        "quantity": 1,
        "filled_quantity": 1,
        "pending_quantity": 0,
        "exchange": "NSE",
        "price_paise": 20_000,
        "reported_at": "2026-12-18T15:30:00+05:30",
        "symbol_token": "tok-synd",
        "product_type": "DELIVERY",
    }
    snapshot = _external_snapshot(rows, (order,))
    reconciled = readiness.reconcile_ledger_to_snapshot(ledger, snapshot)
    assert reconciled["status"] == "BLOCKED"
    assert "UNRECONCILED_MANUAL_TRADES_PRESENT" in reconciled["blockers"]
    assert reconciled["manual_activity"]["unattributed"] is True
    assert reconciled["manual_activity"]["unattributed_count"] == 1
    assert (
        reconciled["manual_activity"]["trades"][0]["classification"] == "UNATTRIBUTED"
    )


def _demo_classification_report():
    ledger, snapshot, evidence = readiness.synthetic_demo_fixture()
    symbol = str(snapshot.holdings.rows[0]["symbol"])
    isin = str(snapshot.holdings.rows[0]["isin"])
    trades = (
        {
            "trade_id": "trade-strategy-private",
            "order_id": "order-strategy",
            "symbol": symbol,
            "side": "BUY",
            "quantity": 1,
            "price_paise": 10_000,
            "exchange": "NSE",
            "reported_at": "2026-12-18T15:20:00+05:30",
            "symbol_token": "tok-demo",
            "product_type": "DELIVERY",
        },
        {
            "trade_id": "trade-external-private",
            "order_id": "order-external",
            "symbol": symbol,
            "side": "BUY",
            "quantity": 1,
            "price_paise": 10_000,
            "exchange": "NSE",
            "reported_at": "2026-12-18T15:21:00+05:30",
            "symbol_token": "tok-demo",
            "product_type": "DELIVERY",
        },
        {
            "trade_id": "trade-unattributed-private",
            "order_id": "order-unattributed",
            "symbol": symbol,
            "side": "BUY",
            "quantity": 1,
            "price_paise": 10_000,
            "exchange": "NSE",
            "reported_at": "2026-12-18T15:22:00+05:30",
            "symbol_token": "tok-demo",
            "product_type": "DELIVERY",
        },
    )
    orders = tuple(
        {
            "order_id": row["order_id"],
            "symbol": symbol,
            "side": "BUY",
            "status": "COMPLETE",
            "quantity": 1,
            "filled_quantity": 1,
            "pending_quantity": 0,
            "exchange": "NSE",
            "price_paise": 10_000,
            "reported_at": row["reported_at"],
            "symbol_token": "tok-demo",
            "product_type": "DELIVERY",
        }
        for row in trades
    )
    snapshot = replace(
        snapshot,
        trades=readiness.SectionRead(status="OK", rows=trades),
        orders=readiness.SectionRead(status="OK", rows=orders),
    )
    ledger = copy.deepcopy(ledger)
    ledger["processed_fills"]["trade-strategy-private"] = {
        "digest": "digest-strategy",
        "fill": {"fill_id": "trade-strategy-private"},
    }
    ledger["external_events"].append(
        {
            "event_id": "external:trade-external-private",
            "trade_id": "trade-external-private",
            "managed_by": "EXTERNAL",
        }
    )
    report = _run_review(ledger, snapshot, evidence)
    return report, trades, isin


def test_review_manual_activity_classification_blocks_planning_and_renders(tmp_path):
    report, trades, _ = _demo_classification_report()
    assert report["assessment_status"] == "BLOCKED"
    assert "UNRECONCILED_MANUAL_TRADES_PRESENT" in report["blockers"]
    assert report["manual_activity"]["unattributed_count"] == 1
    assert report["manual_activity"]["strategy_count"] == 1
    assert report["manual_activity"]["external_count"] == 1
    assert {row["classification"] for row in report["manual_activity"]["trades"]} == {
        "STRATEGY",
        "EXTERNAL",
        "UNATTRIBUTED",
    }
    assert report["manual_entry_table"] == []
    assert report["allocation_plan"] is None
    assert report["selective_sizing"] is None
    assert report["account_mode"] == "SHARED"
    text = readiness.render_report_text(report)
    assert "## Manual vs strategy trade classification" in text
    for row in trades:
        assert row["trade_id"] in text
    for header in ("Trade ID", "Order ID", "Symbol", "Side", "Qty", "Classification"):
        assert header in text
    assert "STRATEGY" in text and "EXTERNAL" in text and "UNATTRIBUTED" in text
    summary = readiness._private_review_summary(report)
    assert "manual_activity" not in summary and "trades" not in summary
    rendered_summary = json.dumps(summary, sort_keys=True)
    for row in trades:
        assert row["trade_id"] not in rendered_summary
        assert row["order_id"] not in rendered_summary


def test_render_report_text_omits_classification_section_when_empty(tmp_path):
    ledger, _, snapshot = _init_shared_ledger(tmp_path)
    report = _run_review(ledger, snapshot, _evidence())
    assert report["manual_activity"]["trades"] == []
    text = readiness.render_report_text(report)
    assert "## Manual vs strategy trade classification" not in text


def test_reconcile_unattributed_trade_clears_only_that_blocker(tmp_path):
    os.chmod(tmp_path, 0o700)
    ledger, _, _ = _init_shared_ledger(tmp_path, name="recon-base.json")
    strategy_trade = _trade_row(
        trade_id="strat-trade-1",
        order_id="strat-order-1",
        symbol=NEW_SYMBOL,
        quantity=1,
        price_paise=10_000,
        reported_at="2026-12-18T15:25:00+05:30",
    )
    external_trade = _trade_row(
        trade_id="ext-trade-1",
        order_id="ext-order-1",
        symbol=EXTERNAL,
        quantity=2,
        price_paise=20_000,
        reported_at="2026-12-18T15:28:00+05:30",
        symbol_code="tok-sync",
    )
    unattributed_trade = _trade_row(
        trade_id="unattr-trade-1",
        order_id="unattr-order-1",
        symbol=NEW_SYMBOL,
        quantity=1,
        price_paise=12_000,
        reported_at="2026-12-18T15:35:00+05:30",
    )
    strategy_order = _order_row(
        order_id="strat-order-1",
        symbol=NEW_SYMBOL,
        quantity=1,
        price_paise=10_000,
        reported_at="2026-12-18T15:25:00+05:30",
    )
    external_order = _order_row(
        order_id="ext-order-1",
        symbol=EXTERNAL,
        quantity=2,
        price_paise=20_000,
        reported_at="2026-12-18T15:28:00+05:30",
        symbol_code="tok-sync",
    )
    unattributed_order = _order_row(
        order_id="unattr-order-1",
        symbol=NEW_SYMBOL,
        quantity=1,
        price_paise=12_000,
        reported_at="2026-12-18T15:35:00+05:30",
    )
    holdings = [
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
            "settled_shares": 9,
            "unsettled_shares": 0,
        },
        {
            "symbol": NEW_SYMBOL,
            "isin": SECURITIES[NEW_SYMBOL].isin,
            "settled_shares": 2,
            "unsettled_shares": 0,
        },
    ]
    settled_total = TOTAL_CASH - 10_020
    funds = _funds(
        available_paise=settled_total - 500,
        net_paise=settled_total - 500,
        withdrawable_paise=settled_total - 500,
    )
    snapshot = _external_snapshot(
        (strategy_trade, external_trade, unattributed_trade),
        (strategy_order, external_order, unattributed_order),
        holdings_rows=holdings,
        funds=funds,
    )
    readiness.reconcile_manual_strategy_trade(
        ledger,
        trade=strategy_trade,
        allocation="0",
        isin=SECURITIES[NEW_SYMBOL].isin,
        net_cash_paise=10_020,
        source_receipt="strategy-note-1",
        snapshot=snapshot,
        request_time=REQUEST,
        session=OPENING,
    )
    readiness.reconcile_external_manual_trade(
        ledger,
        trade_id="ext-trade-1",
        source_receipt="external-note-1",
        snapshot=snapshot,
        request_time=REQUEST,
        isin=SECURITIES[EXTERNAL].isin,
        session=OPENING,
    )
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    evidence = _evidence()
    before_reconcile = _run_review(ledger, snapshot, evidence)
    assert before_reconcile["assessment_status"] == "BLOCKED"
    assert "UNRECONCILED_MANUAL_TRADES_PRESENT" in before_reconcile["blockers"]
    assert "LEDGER_BROKER_MISMATCH" in before_reconcile["blockers"]
    assert before_reconcile["manual_entry_table"] == []
    applied = readiness.reconcile_external_manual_trade(
        ledger,
        trade_id="unattr-trade-1",
        source_receipt="external-note-2",
        snapshot=snapshot,
        request_time=REQUEST,
        isin=SECURITIES[NEW_SYMBOL].isin,
        session=OPENING,
    )
    assert applied["status"] == "EXTERNAL_ACTIVITY_APPLIED"
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    after_reconcile = _run_review(ledger, snapshot, evidence)
    assert after_reconcile["assessment_status"] == "BLOCKED"
    assert "UNRECONCILED_MANUAL_TRADES_PRESENT" not in after_reconcile["blockers"]
    assert "LEDGER_CASH_MISMATCH" in after_reconcile["blockers"]
    assert after_reconcile["manual_activity"]["unattributed_count"] == 0
    assert after_reconcile["manual_activity"]["unattributed"] is False
    classifications = {
        row["trade_id"]: row["classification"]
        for row in after_reconcile["manual_activity"]["trades"]
    }
    assert classifications == {
        "strat-trade-1": "STRATEGY",
        "ext-trade-1": "EXTERNAL",
        "unattr-trade-1": "EXTERNAL",
    }


def test_recheck_changed_trade_rows_blocks_via_state_digest(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    evidence = _evidence()
    first_snapshot = _external_snapshot(
        (
            {
                "trade_id": "trade-one",
                "order_id": "order-one",
                "symbol": NEW_SYMBOL,
                "side": "BUY",
                "quantity": 1,
                "price_paise": 10_000,
                "exchange": "NSE",
                "reported_at": "2026-12-18T15:20:00+05:30",
                "symbol_token": "tok-synd",
                "product_type": "DELIVERY",
            },
        ),
        (),
    )
    second_snapshot = _external_snapshot(
        (
            {
                "trade_id": "trade-two",
                "order_id": "order-two",
                "symbol": NEW_SYMBOL,
                "side": "BUY",
                "quantity": 1,
                "price_paise": 10_000,
                "exchange": "NSE",
                "reported_at": "2026-12-18T15:21:00+05:30",
                "symbol_token": "tok-synd",
                "product_type": "DELIVERY",
            },
        ),
        (),
    )
    report = readiness.run_review(
        ledger,
        first_snapshot,
        evidence,
        request_time=evidence.request_time,
        recheck=lambda: (second_snapshot, evidence),
    )
    assert report["assessment_status"] == "BLOCKED"
    assert "EVIDENCE_CHANGED_DURING_CALCULATION" in report["blockers"]
    assert "UNRECONCILED_MANUAL_TRADES_PRESENT" in report["blockers"]


def test_manual_entry_table_and_strategy_rows_exclude_external_only_symbols(tmp_path):
    ledger, _, snapshot = _init_shared_ledger(tmp_path)
    report = _run_review(ledger, snapshot, _evidence())
    assert report["assessment_status"] == "VERIFIED_REVIEW"
    external_row = next(
        row for row in report["external_holdings"] if row["symbol"] == EXTERNAL
    )
    assert external_row["ownership"] == "EXTERNAL"
    assert external_row["action"] == "HOLD_EXTERNAL"
    assert external_row["managed_by"] == "EXTERNAL"
    assert all(
        not (
            row["symbol"] == EXTERNAL
            and row.get("action") in {"BUY", "ADD", "TRIM", "EXIT"}
        )
        for row in report["holdings"]
    )
    assert all(row["symbol"] != EXTERNAL for row in report["manual_entry_table"])
    assert report["account_mode"] == "SHARED"
    assert all(
        not (lot.get("symbol") == EXTERNAL and lot.get("owned_by") == "STRATEGY")
        for lot in report["simulation"]["strategy_lots"]
    )


def test_review_cli_stdout_omits_trade_ids_and_private_values(
    tmp_path, capsys, monkeypatch
):
    report, trades, isin = _demo_classification_report()
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    output = tmp_path / "cache" / "swing-trading-ai-assistant" / "tmp" / "review-out"
    monkeypatch.setattr(
        readiness,
        "run_private_review",
        lambda *_args, **_kwargs: {
            "report": report,
            "ledger_loaded": True,
            "record_status": None,
            "warnings": [],
        },
    )
    code = readiness.main(
        ["review", "--data-root", str(tmp_path / "root"), "--output", str(output)]
    )
    assert code == 0
    stdout = capsys.readouterr().out
    payload = json.loads(stdout)
    assert payload["status"] == "BLOCKED"
    assert "UNRECONCILED_MANUAL_TRADES_PRESENT" in payload["blockers"]
    for row in trades:
        assert row["trade_id"] not in stdout
        assert row["order_id"] not in stdout
        assert row["symbol"] not in stdout
    assert isin not in stdout
    assert "manual_activity" not in payload
    json_report = json.loads((output / "rotation4_review.json").read_text())
    assert json_report["manual_activity"]["unattributed_count"] == 1
    text = (output / "rotation4_review.txt").read_text()
    assert "Manual vs strategy trade classification" in text


def test_shared_symbol_external_sell_never_touches_strategy_lots(tmp_path):
    row = {
        "symbol": HOLDING,
        "isin": SECURITIES[HOLDING].isin,
        "settled_shares": 18,
        "unsettled_shares": 0,
    }
    ledger, path, _ = _init_custom_shared_ledger(
        tmp_path,
        holdings_rows=[row],
        strategy_assignments=[
            {
                "lot_id": "strat-open",
                "symbol": HOLDING,
                "isin": SECURITIES[HOLDING].isin,
                "allocation": "0",
                "shares": 10,
            }
        ],
        external_holdings=[
            {
                "lot_id": "ext-open",
                "symbol": HOLDING,
                "isin": SECURITIES[HOLDING].isin,
                "shares": 8,
                "source_receipt": "manual-statement-1",
            }
        ],
    )
    trade = _trade_row(
        trade_id="shared-sell-1",
        order_id="shared-order-1",
        symbol=HOLDING,
        side="SELL",
        quantity=5,
        price_paise=10_000,
        symbol_code="tok-syna",
    )
    order = _order_row(
        order_id="shared-order-1",
        symbol=HOLDING,
        side="SELL",
        quantity=5,
        price_paise=10_000,
        symbol_code="tok-syna",
    )
    snapshot = _external_snapshot((trade,), (order,), holdings_rows=[row])
    before_strategy = json.dumps(ledger["strategy_lots"], sort_keys=True)
    before_allocations = json.dumps(ledger["allocations"], sort_keys=True)
    result = readiness.reconcile_external_manual_trade(
        ledger,
        trade_id="shared-sell-1",
        source_receipt="external-note-1",
        snapshot=snapshot,
        request_time=REQUEST,
        isin=SECURITIES[HOLDING].isin,
        session=OPENING,
    )
    assert result["status"] == "EXTERNAL_ACTIVITY_APPLIED"
    assert json.dumps(ledger["strategy_lots"], sort_keys=True) == before_strategy
    assert json.dumps(ledger["allocations"], sort_keys=True) == before_allocations
    strategy_lot = next(
        lot for lot in ledger["strategy_lots"] if lot["lot_id"] == "strat-open"
    )
    external_lot = next(
        lot for lot in ledger["external_holdings"] if lot["lot_id"] == "ext-open"
    )
    assert strategy_lot["shares"] == 10
    assert external_lot["shares"] == 3
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    readiness.save_ledger(path, ledger)
    saved_bytes = path.read_bytes()
    excess_trade = _trade_row(
        trade_id="shared-sell-2",
        order_id="shared-order-2",
        symbol=HOLDING,
        side="SELL",
        quantity=4,
        price_paise=10_000,
        symbol_code="tok-syna",
    )
    excess_order = _order_row(
        order_id="shared-order-2",
        symbol=HOLDING,
        side="SELL",
        quantity=4,
        price_paise=10_000,
        symbol_code="tok-syna",
    )
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(
        readiness.ReadinessError, match="EXTERNAL_SELL_EXCEEDS_EXTERNAL_HOLDINGS"
    ):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="shared-sell-2",
            source_receipt="external-note-2",
            snapshot=_external_snapshot(
                (excess_trade,), (excess_order,), holdings_rows=[row]
            ),
            request_time=REQUEST,
            isin=SECURITIES[HOLDING].isin,
            session=OPENING,
        )
    assert json.dumps(ledger, sort_keys=True) == before
    assert path.read_bytes() == saved_bytes


def test_external_buy_new_symbol_never_creates_strategy_lot_or_manual_row(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    trade = _trade_row(
        trade_id="ext-newextra-1",
        order_id="ext-newextra-order-1",
        symbol=EXTRA_SYMBOL,
        quantity=2,
        symbol_code="tok-syne",
    )
    order = _order_row(
        order_id="ext-newextra-order-1",
        symbol=EXTRA_SYMBOL,
        quantity=2,
        symbol_code="tok-syne",
    )
    applied = _apply_external_trade(
        ledger,
        trade=trade,
        order=order,
        isin=SECURITIES[EXTRA_SYMBOL].isin,
    )
    assert applied["status"] == "EXTERNAL_ACTIVITY_APPLIED"
    assert all(lot["symbol"] != EXTRA_SYMBOL for lot in ledger["strategy_lots"])
    holdings = [
        *_holdings_rows(),
        {
            "symbol": EXTRA_SYMBOL,
            "isin": SECURITIES[EXTRA_SYMBOL].isin,
            "settled_shares": 2,
            "unsettled_shares": 0,
        },
    ]
    snapshot = replace(
        _snapshot(),
        holdings=readiness.SectionRead(status="OK", rows=tuple(holdings)),
    )
    report = _run_review(ledger, snapshot, _evidence())
    assert report["assessment_status"] == "VERIFIED_REVIEW"
    assert any(
        row["symbol"] == EXTRA_SYMBOL and row["ownership"] == "EXTERNAL"
        for row in report["external_holdings"]
    )
    assert all(row["symbol"] != EXTRA_SYMBOL for row in report["manual_entry_table"])
    assert all(
        not (
            row["symbol"] == EXTRA_SYMBOL
            and row.get("action") in {"BUY", "ADD", "TRIM", "EXIT"}
        )
        for row in report["holdings"]
    )


def test_apply_external_activity_multi_lot_sell_order_matches_replay(tmp_path):
    holdings = [
        {
            "symbol": EXTERNAL,
            "isin": SECURITIES[EXTERNAL].isin,
            "settled_shares": 7,
            "unsettled_shares": 0,
        }
    ]
    ledger, path, _ = _init_custom_shared_ledger(
        tmp_path,
        holdings_rows=holdings,
        strategy_assignments=[],
        external_holdings=[
            {
                "lot_id": "lot-b",
                "symbol": EXTERNAL,
                "isin": SECURITIES[EXTERNAL].isin,
                "shares": 4,
                "source_receipt": "manual-statement-1",
            },
            {
                "lot_id": "lot-a",
                "symbol": EXTERNAL,
                "isin": SECURITIES[EXTERNAL].isin,
                "shares": 3,
                "source_receipt": "manual-statement-2",
            },
        ],
    )
    event = {
        "event_id": "multi-sell",
        "managed_by": "EXTERNAL",
        "side": "SELL",
        "symbol": EXTERNAL,
        "isin": SECURITIES[EXTERNAL].isin,
        "shares": 5,
        "source_receipt": "manual-note",
    }
    assert readiness.apply_external_activity(ledger, event)["status"] == (
        "EXTERNAL_ACTIVITY_APPLIED"
    )
    assert [(lot["lot_id"], lot["shares"]) for lot in ledger["external_holdings"]] == [
        ("lot-b", 2)
    ]
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    readiness.save_ledger(path, ledger)
    loaded = readiness.load_ledger(path)
    assert [(lot["lot_id"], lot["shares"]) for lot in loaded["external_holdings"]] == [
        ("lot-b", 2)
    ]


def test_source_transition_blockers_detects_unsettled_cash_pending_sale_and_lot(
    tmp_path,
):
    sell_ledger, _ = _source_ledger_with(
        tmp_path, _full_sell_mutation, name="source-sell-unsettled.json"
    )
    assert sell_ledger["allocations"]["0"]["unsettled_cash_paise"] > 0
    assert sell_ledger["allocations"]["0"]["pending_sales"]
    assert readiness.source_transition_blockers(sell_ledger) == [
        "TRANSITION_SOURCE_UNSETTLED_STATE"
    ]
    buy_ledger, _ = _source_ledger_with(
        tmp_path, _full_buy_mutation, name="source-buy-unsettled.json"
    )
    assert buy_ledger["strategy_lots"][-1]["unsettled_shares"] == 2
    assert readiness.source_transition_blockers(buy_ledger) == [
        "TRANSITION_SOURCE_UNSETTLED_STATE"
    ]


def test_proposal_digest_binds_transition_from_and_confirmation(tmp_path):
    snapshot = _dedicated_snapshot()
    first = _dedicated_proposal(snapshot, transition_from=_transition_provenance())
    second = _dedicated_proposal(
        snapshot,
        transition_from=_transition_provenance(source_ledger_sha256="e" * 64),
    )
    assert first["proposal_digest"] != second["proposal_digest"]
    tampered = copy.deepcopy(first)
    tampered["transition_from"]["source_ledger_sha256"] = "f" * 64
    with pytest.raises(readiness.ReadinessError, match="PROPOSAL_DIGEST_INVALID"):
        readiness._validate_confirmed_proposal(tampered)
    with pytest.raises(readiness.ReadinessError, match="PROPOSAL_DIGEST_INVALID"):
        readiness.initialize_ledger(
            tampered, _confirm(first), path=tmp_path / "tampered-transition.json"
        )
    wrong_confirmation = readiness.Confirmation(
        approved=True,
        proposal_digest=second["proposal_digest"],
        confirmed_by="synthetic-owner",
        confirmed_at=REQUEST,
        reference="wrong-digest",
    )
    with pytest.raises(readiness.ReadinessError, match="PROPOSAL_DIGEST_MISMATCH"):
        readiness.initialize_ledger(
            first, wrong_confirmation, path=tmp_path / "wrong-digest.json"
        )


# ---------------------------------------------------------------------------
# Dedicated purity and opening proposals
# ---------------------------------------------------------------------------


def test_proposal_payload_optional_fields_only_when_non_default():
    base = {
        "account_id": "synthetic-account",
        "opening_session": OPENING,
        "policy_version": readiness.POLICY_VERSION,
        "cash_verification": {"usable_paise": TOTAL_CASH, "status": "VERIFIED"},
        "holdings": [],
        "strategy_assignments": [],
        "external_holdings": [],
        "external_gtts": [],
        "ambiguous_holdings": [],
        "source_receipts": ["receipt-1"],
    }
    shared = readiness._proposal_payload(**base)
    assert "account_mode" not in shared
    assert "transition_from" not in shared
    transition = _transition_provenance()
    dedicated = readiness._proposal_payload(
        **base, account_mode="DEDICATED", transition_from=transition
    )
    assert dedicated["account_mode"] == "DEDICATED"
    assert dedicated["transition_from"] == transition
    assert dedicated["transition_from"] is not transition
    transition["source_account_id"] = "mutated"
    assert dedicated["transition_from"]["source_account_id"] == "source-account"


def test_dedicated_default_shared_proposal_and_ledger_have_no_new_keys(tmp_path):
    ledger, path, snapshot = _init_shared_ledger(tmp_path)
    proposal = _base_proposal()
    assert "account_mode" not in proposal
    assert "transition_from" not in proposal
    explicit = _base_proposal()
    assert explicit == proposal
    assert "account_mode" not in ledger
    assert "transition_from" not in ledger
    loaded = readiness.load_ledger(path)
    assert "account_mode" not in loaded and "transition_from" not in loaded
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    raw = json.loads(path.read_text())
    assert "account_mode" not in raw and "transition_from" not in raw
    assert "account_mode" not in json.dumps(proposal, sort_keys=True)


def test_dedicated_proposal_requires_explicit_assignments_and_verified_v2_cash(
    tmp_path,
):
    os.chmod(tmp_path, 0o700)
    snapshot = _dedicated_snapshot()
    proposal = _dedicated_proposal(snapshot)
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION", proposal["blockers"]
    assert proposal["blockers"] == []
    assert proposal["account_mode"] == "DEDICATED"
    assert "transition_from" not in proposal
    assert proposal["opening_cash_paise"] == TOTAL_CASH
    assert proposal["allocations_paise"] == readiness.split_opening_cash(TOTAL_CASH)
    assert proposal["strategy_assignments"]
    assert proposal["external_holdings"] == []
    ledger = readiness.initialize_ledger(
        proposal, _confirm(proposal), path=tmp_path / "dedicated.json"
    )
    assert ledger["account_mode"] == "DEDICATED"
    assert "transition_from" not in ledger
    loaded = readiness.load_ledger(tmp_path / "dedicated.json")
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"
    remainder = TOTAL_CASH + 3
    remainder_funds = _rms_funds(
        available=remainder, net=remainder, withdrawable=remainder
    )
    remainder_snapshot = _dedicated_snapshot(funds=remainder_funds)
    remainder_proposal = _dedicated_proposal(remainder_snapshot)
    assert remainder_proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    assert remainder_proposal["opening_cash_paise"] == remainder
    assert remainder_proposal["allocations_paise"] == {
        "0": remainder // 4 + 1,
        "5": remainder // 4 + 1,
        "10": remainder // 4 + 1,
        "15": remainder // 4,
    }


def test_dedicated_unassigned_holding_blocks_with_ambiguous_opening_holdings(tmp_path):
    snapshot = _dedicated_snapshot()
    assignments = _all_assignments(snapshot)[:-1]
    proposal = _dedicated_proposal(snapshot, assignments=assignments)
    assert proposal["status"] == "BLOCKED"
    assert "AMBIGUOUS_OPENING_HOLDINGS" in proposal["blockers"]
    with pytest.raises(readiness.ReadinessError, match="PROPOSAL_NOT_CONFIRMABLE"):
        readiness.initialize_ledger(
            proposal, _confirm(proposal), path=tmp_path / "blocked.json"
        )
    assert not (tmp_path / "blocked.json").exists()


def test_dedicated_external_holdings_blocker_and_validator_rejection(tmp_path):
    snapshot = _dedicated_snapshot()
    proposal = _dedicated_proposal(snapshot)
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    tampered = copy.deepcopy(proposal)
    tampered["external_holdings"] = [
        {
            "lot_id": "ext-1",
            "symbol": EXTERNAL,
            "isin": SECURITIES[EXTERNAL].isin,
            "shares": 1,
            "managed_by": "EXTERNAL",
            "origin": "manual_statement",
            "source_receipt": "manual-note",
        }
    ]
    tampered = _proposal_with_digest(tampered)
    with pytest.raises(
        readiness.ReadinessError, match="DEDICATED_EXTERNAL_HOLDINGS_INVALID"
    ):
        readiness._validate_confirmed_proposal(tampered)
    with pytest.raises(
        readiness.ReadinessError, match="DEDICATED_EXTERNAL_HOLDINGS_INVALID"
    ):
        readiness.initialize_ledger(
            tampered, _confirm(tampered), path=tmp_path / "invalid.json"
        )
    assert not (tmp_path / "invalid.json").exists()
    external_rows = [
        {
            "lot_id": "ext-sync",
            "symbol": EXTERNAL,
            "isin": SECURITIES[EXTERNAL].isin,
            "shares": 7,
            "source_receipt": "manual-note",
        }
    ]
    assigned = _all_assignments(snapshot, prefix="target-open-")
    assigned = [row for row in assigned if row["symbol"] != EXTERNAL]
    # Produce the blocker through propose_opening_inventory's computed external list.
    blocked_proposal = readiness.propose_opening_inventory(
        account_id="synthetic-account",
        opening_session=OPENING,
        snapshot=snapshot,
        strategy_assignments=assigned,
        external_holdings=external_rows,
        source_receipts=["statement-receipt-1"],
        account_mode="DEDICATED",
    )
    assert blocked_proposal["status"] == "BLOCKED"
    assert "DEDICATED_EXTERNAL_HOLDINGS_PRESENT" in blocked_proposal["blockers"]
    with pytest.raises(readiness.ReadinessError, match="PROPOSAL_NOT_CONFIRMABLE"):
        readiness.initialize_ledger(
            blocked_proposal,
            _confirm(blocked_proposal),
            path=tmp_path / "dedicated-external.json",
        )
    assert not (tmp_path / "dedicated-external.json").exists()


def test_dedicated_requires_verified_target_cash(tmp_path):
    failed_funds = _funds(
        provider_status="FAILED",
        available_paise=None,
        net_paise=None,
        withdrawable_paise=None,
    )
    snapshot = replace(_snapshot(), funds=failed_funds)
    proposal = _dedicated_proposal(snapshot)
    assert proposal["status"] == "BLOCKED"
    assert proposal["opening_cash_paise"] is None
    assert proposal["allocations_paise"] is None
    assert proposal["blockers"]
    with pytest.raises(readiness.ReadinessError, match="PROPOSAL_NOT_CONFIRMABLE"):
        readiness.initialize_ledger(
            proposal, _confirm(proposal), path=tmp_path / "no-cash.json"
        )


@pytest.mark.parametrize(
    ("gtt_row", "expects_dedicated_blocker", "existing_blocker"),
    [
        (
            {
                "rule_id": "gtt-sell-new",
                "symbol": HOLDING,
                "side": "SELL",
                "status": "NEW",
                "quantity": 2,
            },
            True,
            "STRATEGY_GTT_COMMITMENT_UNRESOLVED",
        ),
        (
            {
                "rule_id": "gtt-buy-new",
                "symbol": HOLDING,
                "side": "BUY",
                "status": "NEW",
                "quantity": 2,
            },
            True,
            "EXTERNAL_GTT_BUY_CASH_UNRESOLVED",
        ),
        (
            {
                "rule_id": "gtt-unknown",
                "symbol": HOLDING,
                "side": "SELL",
                "status": "MYSTERY",
                "quantity": 2,
            },
            True,
            "GTT_STATUS_UNKNOWN",
        ),
        (
            {
                "rule_id": "gtt-cancelled",
                "symbol": HOLDING,
                "side": "SELL",
                "status": "CANCELLED",
                "quantity": 2,
            },
            False,
            None,
        ),
        (
            {
                "rule_id": "gtt-expired",
                "symbol": HOLDING,
                "side": "SELL",
                "status": "EXPIRED",
                "quantity": 2,
            },
            False,
            None,
        ),
        (
            {
                "rule_id": "gtt-triggered",
                "symbol": HOLDING,
                "side": "SELL",
                "status": "TRIGGERED",
                "quantity": 2,
            },
            False,
            None,
        ),
    ],
)
def test_dedicated_active_gtt_blocking_and_terminal_gtt_preservation(
    gtt_row, expects_dedicated_blocker, existing_blocker
):
    snapshot = _dedicated_snapshot(gtt_rows=(gtt_row,))
    proposal = _dedicated_proposal(snapshot)
    if expects_dedicated_blocker:
        assert proposal["status"] == "BLOCKED"
        assert "DEDICATED_ACTIVE_GTT_PRESENT" in proposal["blockers"]
    else:
        assert "DEDICATED_ACTIVE_GTT_PRESENT" not in proposal["blockers"]
    if existing_blocker:
        assert existing_blocker in proposal["blockers"]
    else:
        assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"


@pytest.mark.parametrize(
    ("account_mode", "all_external", "transition", "code"),
    [
        ("BOGUS", False, False, "ACCOUNT_MODE_INVALID"),
        ("SHARED", False, True, "TRANSITION_REQUIRES_DEDICATED_MODE"),
        ("DEDICATED", True, False, "DEDICATED_ALL_HOLDINGS_EXTERNAL_FORBIDDEN"),
    ],
)
def test_run_opening_proposal_early_validations_precede_data_root_and_reader(
    tmp_path, account_mode, all_external, transition, code
):
    calls = []

    def reader(*_args, **_kwargs):
        calls.append(1)
        raise AssertionError("snapshot reader must not be called")

    kwargs = {
        "opening_session": OPENING,
        "all_holdings_external": all_external,
        "account_mode": account_mode,
        "snapshot_reader": reader,
    }
    if transition:
        kwargs["transition_from_ledger_path"] = tmp_path / "missing-source.json"
    with pytest.raises(readiness.ReadinessError, match=code):
        readiness.run_opening_proposal(tmp_path / "missing-root", **kwargs)
    assert calls == []


def test_dedicated_propose_account_mode_and_transition_validation(tmp_path):
    snapshot = _dedicated_snapshot()
    with pytest.raises(readiness.ReadinessError, match="ACCOUNT_MODE_INVALID"):
        readiness.propose_opening_inventory(
            account_id="synthetic-account",
            opening_session=OPENING,
            snapshot=snapshot,
            account_mode="HYBRID",
        )
    with pytest.raises(
        readiness.ReadinessError, match="TRANSITION_REQUIRES_DEDICATED_MODE"
    ):
        readiness.propose_opening_inventory(
            account_id="synthetic-account",
            opening_session=OPENING,
            snapshot=snapshot,
            account_mode="SHARED",
            transition_from=_transition_provenance(),
        )
    with pytest.raises(readiness.ReadinessError, match="TRANSITION_PROVENANCE_INVALID"):
        readiness.propose_opening_inventory(
            account_id="synthetic-account",
            opening_session=OPENING,
            snapshot=snapshot,
            account_mode="DEDICATED",
            transition_from={"source_account_id": "source-account"},
        )


def test_dedicated_propose_deep_copies_transition_and_merges_extra_blockers(tmp_path):
    transition = _transition_provenance()
    snapshot = _dedicated_snapshot()
    proposal = _dedicated_proposal(
        snapshot,
        transition_from=transition,
        extra_blockers=["Z_BLOCKER", "A_BLOCKER", "A_BLOCKER", 3, None],
    )
    assert proposal["status"] == "BLOCKED"
    assert "A_BLOCKER" in proposal["blockers"]
    assert "Z_BLOCKER" in proposal["blockers"]
    assert "3" not in proposal["blockers"]
    assert None not in proposal["blockers"]
    assert proposal["transition_from"] == transition
    assert proposal["transition_from"] is not transition
    clean = _dedicated_proposal(
        _dedicated_snapshot(), transition_from=_transition_provenance()
    )
    assert clean["status"] == "AWAITING_OWNER_CONFIRMATION"
    transition_same = _transition_provenance(source_account_id="synthetic-account")
    blocked = _dedicated_proposal(
        _dedicated_snapshot(), transition_from=transition_same
    )
    assert blocked["status"] == "BLOCKED"
    assert "TRANSITION_SOURCE_ACCOUNT_SAME" in blocked["blockers"]


# ---------------------------------------------------------------------------
# Transition provenance, clean source gates and dedicated transition flow
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "transition_from",
    [
        None,
        [],
        "text",
        {},
        {
            "source_account_id": "source-account",
            "source_opening_session": OPENING,
            "source_ledger_sha256": "b" * 64,
        },
        {
            "source_account_id": "source-account",
            "source_opening_session": OPENING,
            "source_ledger_sha256": "b" * 64,
            "source_proposal_digest": "c" * 64,
            "extra": "x",
        },
        _transition_provenance(source_account_id=""),
        _transition_provenance(source_account_id=" "),
        _transition_provenance(source_account_id=" source "),
        _transition_provenance(source_account_id=3),
        _transition_provenance(source_opening_session="2026-12-32"),
        _transition_provenance(source_opening_session=None),
        _transition_provenance(source_ledger_sha256="B" * 64),
        _transition_provenance(source_ledger_sha256="b" * 63),
        _transition_provenance(source_ledger_sha256="g" * 64),
        _transition_provenance(source_proposal_digest="C" * 64),
        _transition_provenance(source_proposal_digest=None),
    ],
)
def test_validate_transition_provenance_rejects_malformed(transition_from):
    with pytest.raises(readiness.ReadinessError, match="TRANSITION_PROVENANCE_INVALID"):
        readiness._validate_transition_provenance("synthetic-account", transition_from)


def test_validate_transition_provenance_accepts_well_formed_and_equal_source():
    transition = _transition_provenance()
    assert (
        readiness._validate_transition_provenance("synthetic-account", transition)
        is None
    )
    equal = _transition_provenance(source_account_id="synthetic-account")
    assert readiness._validate_transition_provenance("synthetic-account", equal) is None


def test_validate_confirmed_proposal_mode_and_transition_checks(tmp_path):
    proposal = _dedicated_proposal(_dedicated_snapshot())
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    assert readiness._validate_confirmed_proposal(proposal) is None
    bad_mode = copy.deepcopy(proposal)
    bad_mode["account_mode"] = "HYBRID"
    bad_mode = _proposal_with_digest(bad_mode)
    with pytest.raises(readiness.ReadinessError, match="ACCOUNT_MODE_INVALID"):
        readiness._validate_confirmed_proposal(bad_mode)
    transition = _transition_provenance()
    with_transition = _dedicated_proposal(
        _dedicated_snapshot(), transition_from=transition
    )
    assert with_transition["status"] == "AWAITING_OWNER_CONFIRMATION"
    assert readiness._validate_confirmed_proposal(with_transition) is None
    shared_with_transition = copy.deepcopy(proposal)
    shared_with_transition["account_mode"] = "SHARED"
    shared_with_transition["transition_from"] = transition
    shared_with_transition = _proposal_with_digest(shared_with_transition)
    with pytest.raises(
        readiness.ReadinessError, match="TRANSITION_REQUIRES_DEDICATED_MODE"
    ):
        readiness._validate_confirmed_proposal(shared_with_transition)
    equal = _dedicated_proposal(
        _dedicated_snapshot(),
        transition_from=_transition_provenance(source_account_id="synthetic-account"),
    )
    assert equal["status"] == "BLOCKED"
    tampered = copy.deepcopy(equal)
    tampered["status"] = "AWAITING_OWNER_CONFIRMATION"
    tampered["blockers"] = []
    tampered = _proposal_with_digest(tampered)
    with pytest.raises(readiness.ReadinessError, match="TRANSITION_PROVENANCE_INVALID"):
        readiness._validate_confirmed_proposal(tampered)
    malformed = copy.deepcopy(with_transition)
    malformed["transition_from"] = {"source_account_id": "source-account"}
    malformed = _proposal_with_digest(malformed)
    with pytest.raises(readiness.ReadinessError, match="TRANSITION_PROVENANCE_INVALID"):
        readiness._validate_confirmed_proposal(malformed)


def _source_ledger_with(tmp_path, mutator, *, name):
    ledger, _, _ = _init_shared_ledger(tmp_path, name=f"base-{name}.json")
    mutator(ledger)
    path = tmp_path / name
    readiness.save_ledger(path, ledger)
    loaded = readiness.load_ledger(path)
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"
    return loaded, path


def _submit_sell_order(ledger):
    readiness.submit_simulated_order(
        ledger,
        order_id="source-sell-open",
        allocation="0",
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        side="SELL",
        quantity=5,
        limit_price_paise=None,
        session=OPENING,
    )


def _submit_buy_order(ledger, *, quantity=2, order_id="source-buy-open"):
    readiness.submit_simulated_order(
        ledger,
        order_id=order_id,
        allocation="0",
        symbol=HOLDING,
        isin=SECURITIES[HOLDING].isin,
        side="BUY",
        quantity=quantity,
        limit_price_paise=10_005,
        session=OPENING,
    )


def _fill_buy_order(
    ledger, *, shares=2, order_id="source-buy-open", fill_id="source-buy-fill"
):
    readiness.reconcile_fill(
        ledger,
        {
            "fill_id": fill_id,
            "order_id": order_id,
            "allocation": "0",
            "symbol": HOLDING,
            "isin": SECURITIES[HOLDING].isin,
            "side": "BUY",
            "shares": shares,
            "price_paise": 10_000,
            "net_cash_paise": 20_040,
            "session": OPENING,
            "reconciled": True,
        },
    )


def _fill_sell_order(
    ledger, *, shares=5, order_id="source-sell-open", fill_id="source-sell-fill"
):
    readiness.reconcile_fill(
        ledger,
        {
            "fill_id": fill_id,
            "order_id": order_id,
            "allocation": "0",
            "symbol": HOLDING,
            "isin": SECURITIES[HOLDING].isin,
            "side": "SELL",
            "shares": shares,
            "price_paise": 10_000,
            "net_cash_paise": 49_960,
            "session": OPENING,
            "reconciled": True,
        },
    )


def _unknown_order_mutation(ledger):
    _submit_buy_order(ledger)
    readiness.update_order_status(ledger, order_id="source-buy-open", status="UNKNOWN")


def _partial_buy_mutation(ledger):
    _submit_buy_order(ledger, quantity=4)
    _fill_buy_order(ledger, shares=2)


def _full_buy_mutation(ledger):
    _submit_buy_order(ledger, quantity=2)
    _fill_buy_order(ledger, shares=2)


def _full_sell_mutation(ledger):
    _submit_sell_order(ledger)
    _fill_sell_order(ledger, shares=5)


def test_source_transition_blockers_clean_source_is_empty_and_validates_replay(
    tmp_path,
):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    assert readiness.source_transition_blockers(ledger) == []
    assert (
        readiness.source_transition_blockers(ledger, target_account_id="other-account")
        == []
    )
    assert readiness.source_transition_blockers(
        ledger, target_account_id="synthetic-account"
    ) == ["TRANSITION_SOURCE_ACCOUNT_SAME"]
    with pytest.raises(
        readiness.ReadinessError, match="TRANSITION_SOURCE_LEDGER_INVALID"
    ):
        readiness.source_transition_blockers({})
    with pytest.raises(
        readiness.ReadinessError, match="TRANSITION_SOURCE_LEDGER_INVALID"
    ):
        readiness.source_transition_blockers("not-a-ledger")  # type: ignore[arg-type]
    tampered = copy.deepcopy(ledger)
    tampered["allocations"]["0"]["cash_paise"] += 1
    with pytest.raises(
        readiness.ReadinessError, match="TRANSITION_SOURCE_LEDGER_INVALID"
    ):
        readiness.source_transition_blockers(tampered)


def test_pending_external_markers_tamper_fails_replay_load_save_and_source_validation(
    tmp_path,
):
    ledger, path, _ = _init_shared_ledger(tmp_path)
    before_bytes = path.read_bytes()
    tampered = copy.deepcopy(ledger)
    tampered["pending_external_markers"] = [
        {
            "symbol": HOLDING,
            "isin": SECURITIES[HOLDING].isin,
            "reason": "UNASSIGNED_OR_MISMATCHED_HOLDING",
        }
    ]
    replay = readiness.replay_ledger(tampered)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "pending_external_markers" in replay["differences"]
    tampered_path = _write_ledger_json(tmp_path / "tampered-markers.json", tampered)
    with pytest.raises(readiness.ReadinessError, match="LEDGER_REPLAY_MISMATCH"):
        readiness.load_ledger(tampered_path)
    with pytest.raises(
        readiness.ReadinessError, match="TRANSITION_SOURCE_LEDGER_INVALID"
    ):
        readiness.source_transition_blockers(tampered)
    with pytest.raises(readiness.ReadinessError, match="LEDGER_REPLAY_MISMATCH"):
        readiness.save_ledger(path, tampered)
    assert path.read_bytes() == before_bytes
    assert (
        readiness.replay_ledger(readiness.load_ledger(path))["status"] == "REPLAY_MATCH"
    )


@pytest.mark.parametrize(
    ("mutator", "expected"),
    [
        (_submit_sell_order, ["TRANSITION_SOURCE_OPEN_ORDERS"]),
        (
            _submit_buy_order,
            [
                "TRANSITION_SOURCE_OPEN_ORDERS",
                "TRANSITION_SOURCE_RESERVATIONS_OPEN",
            ],
        ),
        (
            _unknown_order_mutation,
            [
                "TRANSITION_SOURCE_OPEN_ORDERS",
                "TRANSITION_SOURCE_RESERVATIONS_OPEN",
            ],
        ),
        (
            _partial_buy_mutation,
            [
                "TRANSITION_SOURCE_OPEN_ORDERS",
                "TRANSITION_SOURCE_RESERVATIONS_OPEN",
                "TRANSITION_SOURCE_UNSETTLED_STATE",
            ],
        ),
        (_full_buy_mutation, ["TRANSITION_SOURCE_UNSETTLED_STATE"]),
        (_full_sell_mutation, ["TRANSITION_SOURCE_UNSETTLED_STATE"]),
    ],
)
def test_source_transition_blockers_on_real_dirty_ledgers(tmp_path, mutator, expected):
    ledger, path = _source_ledger_with(tmp_path, mutator, name="source.json")
    assert readiness.load_ledger(path) == ledger
    assert readiness.source_transition_blockers(ledger) == expected


def _transition_assignments_file(tmp_path, snapshot, name="assignments.json"):
    return _write_private_json(
        tmp_path / name,
        {
            "strategy_assignments": _all_assignments(snapshot),
            "source_receipts": ["target-receipt-1"],
        },
    )


def test_run_opening_proposal_transition_clean_source_proposes_dedicated(tmp_path):
    os.chmod(tmp_path, 0o700)
    source_ledger, source_path, _ = _init_shared_ledger(tmp_path, name="source.json")
    source_sha = hashlib.sha256(source_path.read_bytes()).hexdigest()
    target_snapshot = _dedicated_snapshot(account_id="target-account")
    assignments_path = _transition_assignments_file(tmp_path, target_snapshot)
    proposal = readiness.run_opening_proposal(
        tmp_path,
        opening_session=OPENING,
        assignments_path=assignments_path,
        account_mode="DEDICATED",
        transition_from_ledger_path=source_path,
        now=REQUEST,
        snapshot_reader=lambda _root, _obs, _expected: target_snapshot,
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION", proposal["blockers"]
    assert proposal["blockers"] == []
    assert proposal["account_mode"] == "DEDICATED"
    assert proposal["transition_from"] == {
        "source_account_id": "synthetic-account",
        "source_opening_session": OPENING,
        "source_ledger_sha256": source_sha,
        "source_proposal_digest": source_ledger["confirmation"]["proposal_digest"],
    }
    assert proposal["opening_cash_paise"] == TOTAL_CASH
    assert proposal["allocations_paise"] == readiness.split_opening_cash(TOTAL_CASH)
    assert proposal["strategy_assignments"]
    assert proposal["external_holdings"] == []


@pytest.mark.parametrize(
    ("mutator", "blocker"),
    [
        (_submit_sell_order, "TRANSITION_SOURCE_OPEN_ORDERS"),
        (_partial_buy_mutation, "TRANSITION_SOURCE_RESERVATIONS_OPEN"),
        (_full_buy_mutation, "TRANSITION_SOURCE_UNSETTLED_STATE"),
        (_full_sell_mutation, "TRANSITION_SOURCE_UNSETTLED_STATE"),
    ],
)
def test_run_opening_proposal_dirty_source_blocks_and_leaves_source_unchanged(
    tmp_path, mutator, blocker
):
    os.chmod(tmp_path, 0o700)
    _, source_path = _source_ledger_with(tmp_path, mutator, name="source.json")
    before_bytes = source_path.read_bytes()
    target_snapshot = _dedicated_snapshot(account_id="target-account")
    assignments_path = _transition_assignments_file(tmp_path, target_snapshot)
    proposal = readiness.run_opening_proposal(
        tmp_path,
        opening_session=OPENING,
        assignments_path=assignments_path,
        account_mode="DEDICATED",
        transition_from_ledger_path=source_path,
        now=REQUEST,
        snapshot_reader=lambda _root, _obs, _expected: target_snapshot,
    )
    assert proposal["status"] == "BLOCKED"
    assert blocker in proposal["blockers"]
    assert source_path.read_bytes() == before_bytes
    loaded_source = readiness.load_ledger(source_path)
    assert readiness.replay_ledger(loaded_source)["status"] == "REPLAY_MATCH"
    target_path = tmp_path / "target-blocked.json"
    with pytest.raises(readiness.ReadinessError, match="PROPOSAL_NOT_CONFIRMABLE"):
        readiness.initialize_ledger(proposal, _confirm(proposal), path=target_path)
    assert not target_path.exists()
    assert source_path.read_bytes() == before_bytes


def test_run_opening_proposal_transition_same_source_account_blocks(tmp_path):
    os.chmod(tmp_path, 0o700)
    source_ledger, source_path = _source_ledger_with(
        tmp_path, lambda _ledger: None, name="source.json"
    )
    target_snapshot = _dedicated_snapshot(account_id="synthetic-account")
    assignments_path = _transition_assignments_file(
        tmp_path, target_snapshot, name="assignments-same.json"
    )
    before_bytes = source_path.read_bytes()
    proposal = readiness.run_opening_proposal(
        tmp_path,
        opening_session=OPENING,
        assignments_path=assignments_path,
        account_mode="DEDICATED",
        transition_from_ledger_path=source_path,
        now=REQUEST,
        snapshot_reader=lambda _root, _obs, _expected: target_snapshot,
    )
    assert proposal["status"] == "BLOCKED"
    assert "TRANSITION_SOURCE_ACCOUNT_SAME" in proposal["blockers"]
    assert source_path.read_bytes() == before_bytes
    with pytest.raises(readiness.ReadinessError, match="PROPOSAL_NOT_CONFIRMABLE"):
        readiness.initialize_ledger(
            proposal, _confirm(proposal), path=tmp_path / "same.json"
        )


def test_run_opening_proposal_dedicated_external_gtt_assignment_blocks(tmp_path):
    gtt_row = {
        "rule_id": "gtt-terminal",
        "symbol": HOLDING,
        "side": "SELL",
        "status": "CANCELLED",
        "quantity": 2,
    }
    snapshot = _dedicated_snapshot(gtt_rows=(gtt_row,))
    assignments_path = _write_private_json(
        tmp_path / "assignments-gtt.json",
        {
            "strategy_assignments": _all_assignments(snapshot),
            "external_gtts": [{"rule_id": "gtt-terminal"}],
            "source_receipts": ["target-receipt-1"],
        },
    )
    proposal = readiness.run_opening_proposal(
        tmp_path,
        opening_session=OPENING,
        assignments_path=assignments_path,
        account_mode="DEDICATED",
        now=REQUEST,
        snapshot_reader=lambda _root, _obs, _expected: snapshot,
    )
    assert proposal["status"] == "BLOCKED"
    assert "DEDICATED_EXTERNAL_GTT_PRESENT" in proposal["blockers"]


def test_run_opening_proposal_invalid_or_tampered_source_fails_before_target_reader(
    tmp_path,
):
    os.chmod(tmp_path, 0o700)
    source_ledger, source_path, _ = _init_shared_ledger(tmp_path, name="source.json")
    tampered = copy.deepcopy(source_ledger)
    tampered["allocations"]["0"]["cash_paise"] += 1
    _write_ledger_json(source_path, tampered)
    target_snapshot = _dedicated_snapshot(account_id="target-account")
    assignments_path = _transition_assignments_file(tmp_path, target_snapshot)
    calls = []

    def reader(*_args, **_kwargs):
        calls.append(1)
        return target_snapshot

    with pytest.raises(readiness.ReadinessError, match="LEDGER_REPLAY_MISMATCH"):
        readiness.run_opening_proposal(
            tmp_path,
            opening_session=OPENING,
            assignments_path=assignments_path,
            account_mode="DEDICATED",
            transition_from_ledger_path=source_path,
            now=REQUEST,
            snapshot_reader=reader,
        )
    assert calls == []
    with pytest.raises(readiness.ReadinessError, match="LEDGER_UNAVAILABLE"):
        readiness.run_opening_proposal(
            tmp_path,
            opening_session=OPENING,
            assignments_path=assignments_path,
            account_mode="DEDICATED",
            transition_from_ledger_path=tmp_path / "missing-source.json",
            now=REQUEST,
            snapshot_reader=reader,
        )
    assert calls == []


def test_happy_dedicated_transition_end_to_end_and_audit_chain(tmp_path):
    os.chmod(tmp_path, 0o700)
    # Clean settled SHARED source ledger on a different account.
    source_ledger, source_path, _ = _init_shared_ledger(
        tmp_path, account_id="source-account", name="source.json"
    )
    source_before = source_path.read_bytes()
    # Target snapshot uses verified v2 usable cash with a paise remainder.
    target_total = TOTAL_CASH + 3
    target_funds = _rms_funds(
        available=target_total, net=target_total, withdrawable=target_total
    )
    target_snapshot = _dedicated_snapshot(
        account_id="target-account", funds=target_funds
    )
    assignments_path = _transition_assignments_file(
        tmp_path, target_snapshot, name="target-assignments.json"
    )
    proposal = readiness.run_opening_proposal(
        tmp_path,
        opening_session=OPENING,
        assignments_path=assignments_path,
        account_mode="DEDICATED",
        transition_from_ledger_path=source_path,
        now=REQUEST,
        snapshot_reader=lambda _root, _obs, _expected: target_snapshot,
    )
    assert proposal["status"] == "AWAITING_OWNER_CONFIRMATION", proposal["blockers"]
    assert proposal["opening_cash_paise"] == target_total
    assert proposal["allocations_paise"] == {
        "0": target_total // 4 + 1,
        "5": target_total // 4 + 1,
        "10": target_total // 4 + 1,
        "15": target_total // 4,
    }
    assert (
        proposal["transition_from"]["source_ledger_sha256"]
        == hashlib.sha256(source_before).hexdigest()
    )
    assert (
        proposal["transition_from"]["source_proposal_digest"]
        == (source_ledger["confirmation"]["proposal_digest"])
    )
    target_path = tmp_path / "target-ledger.json"
    target_ledger = readiness.initialize_ledger(
        proposal,
        readiness.Confirmation(
            approved=True,
            proposal_digest=proposal["proposal_digest"],
            confirmed_by="synthetic-owner",
            confirmed_at=REQUEST,
            reference="synthetic-transition-confirm",
        ),
        path=target_path,
    )
    assert target_ledger["account_mode"] == "DEDICATED"
    assert target_ledger["transition_from"] == proposal["transition_from"]
    assert target_path.stat().st_mode & 0o777 == 0o600
    loaded_target = readiness.load_ledger(target_path)
    assert readiness.replay_ledger(loaded_target)["status"] == "REPLAY_MATCH"
    assert source_path.read_bytes() == source_before
    assert readiness.load_ledger(source_path) == source_ledger
    assert readiness.replay_ledger(source_ledger)["status"] == "REPLAY_MATCH"
    target_bytes = target_path.read_bytes()
    with pytest.raises(readiness.ReadinessError, match="LEDGER_ALREADY_EXISTS"):
        readiness.initialize_ledger(
            proposal,
            readiness.Confirmation(
                approved=True,
                proposal_digest=proposal["proposal_digest"],
                confirmed_by="synthetic-owner",
                confirmed_at=REQUEST,
                reference="second-confirm",
            ),
            path=target_path,
        )
    assert target_path.read_bytes() == target_bytes
    # Target ledger transition review has DEDICATED account_mode (synthetic market
    # evidence uses a matching snapshot/evidence pair on another symbol set; the
    # review function reads the ledger mode and reconciliation regardless).
    demo_ledger, demo_snapshot, demo_evidence = readiness.synthetic_demo_fixture()
    source_snapshot_demo = replace(demo_snapshot, account_id="source-demo-account")
    source_demo_proposal = readiness.propose_opening_inventory(
        account_id="source-demo-account",
        opening_session=OPENING,
        snapshot=source_snapshot_demo,
        strategy_assignments=_all_assignments(source_snapshot_demo),
        source_receipts=["statement-receipt-1"],
    )
    if source_demo_proposal["status"] != "AWAITING_OWNER_CONFIRMATION":
        source_demo_proposal = readiness.propose_opening_inventory(
            account_id="source-demo-account",
            opening_session=OPENING,
            snapshot=source_snapshot_demo,
            strategy_assignments=_all_assignments(source_snapshot_demo)[:-1],
            external_holdings=[
                {
                    "lot_id": "source-demo-ext",
                    "symbol": str(demo_snapshot.holdings.rows[-1]["symbol"]),
                    "isin": str(demo_snapshot.holdings.rows[-1]["isin"]),
                    "shares": int(demo_snapshot.holdings.rows[-1]["settled_shares"]),
                    "source_receipt": "manual-note",
                }
            ],
            source_receipts=["statement-receipt-1"],
        )
    assert source_demo_proposal["status"] == "AWAITING_OWNER_CONFIRMATION"
    source_demo_path = tmp_path / "source-demo.json"
    readiness.initialize_ledger(
        source_demo_proposal, _confirm(source_demo_proposal), path=source_demo_path
    )
    demo_assignments_path = _transition_assignments_file(
        tmp_path, demo_snapshot, name="demo-assignments.json"
    )
    demo_proposal = readiness.run_opening_proposal(
        tmp_path,
        opening_session=OPENING,
        assignments_path=demo_assignments_path,
        account_mode="DEDICATED",
        transition_from_ledger_path=source_demo_path,
        now=demo_evidence.request_time,
        snapshot_reader=lambda _root, _obs, _expected: demo_snapshot,
    )
    assert demo_proposal["status"] == "AWAITING_OWNER_CONFIRMATION", demo_proposal[
        "blockers"
    ]
    demo_target_path = tmp_path / "demo-target.json"
    demo_target = readiness.initialize_ledger(
        demo_proposal, _confirm(demo_proposal), path=demo_target_path
    )
    demo_report = _run_review(demo_target, demo_snapshot, demo_evidence)
    assert demo_report["account_mode"] == "DEDICATED"
    assert "OPENING_LEDGER_MISSING" not in demo_report["blockers"]


def test_replay_tampered_saved_target_ledger_raises_on_load(tmp_path):
    os.chmod(tmp_path, 0o700)
    source_ledger, source_path, _ = _init_shared_ledger(tmp_path, name="source.json")
    transition = {
        "source_account_id": "source-account",
        "source_opening_session": OPENING,
        "source_ledger_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
        "source_proposal_digest": source_ledger["confirmation"]["proposal_digest"],
    }
    target_ledger, target_path, _, _ = _init_dedicated_ledger(
        tmp_path, account_id="target-account", transition_from=transition
    )
    original_bytes = target_path.read_bytes()
    mode_tampered = copy.deepcopy(target_ledger)
    mode_tampered["account_mode"] = "SHARED"
    mode_path = _write_ledger_json(tmp_path / "mode-tampered.json", mode_tampered)
    with pytest.raises(readiness.ReadinessError, match="LEDGER_REPLAY_MISMATCH"):
        readiness.load_ledger(mode_path)
    transition_tampered = copy.deepcopy(target_ledger)
    transition_tampered["transition_from"]["source_opening_session"] = "2026-12-17"
    transition_path = _write_ledger_json(
        tmp_path / "transition-tampered.json", transition_tampered
    )
    with pytest.raises(readiness.ReadinessError, match="LEDGER_REPLAY_MISMATCH"):
        readiness.load_ledger(transition_path)
    assert target_path.read_bytes() == original_bytes
    assert readiness.load_ledger(target_path)["account_mode"] == "DEDICATED"


# ---------------------------------------------------------------------------
# CLI reconcile-external-trade, subprocess checks and sanitized stdout
# ---------------------------------------------------------------------------


def test_cli_reconcile_external_trade_in_process_forwards_options(
    tmp_path, capsys, monkeypatch
):
    calls = []

    def fake_wrapper(root, **kwargs):
        calls.append((root, kwargs))
        return {
            "status": "EXTERNAL_ACTIVITY_APPLIED",
            "event_id": "external:PRIVATE-TRADE-ID",
            "trade_id": "PRIVATE-TRADE-ID",
        }

    monkeypatch.setattr(readiness, "reconcile_and_save_external_trade", fake_wrapper)
    code = readiness.main(
        [
            "reconcile-external-trade",
            "--data-root",
            str(tmp_path),
            "--ledger",
            str(tmp_path / "ledger.json"),
            "--trade-id",
            "PRIVATE-TRADE-ID",
            "--source-receipt",
            "PRIVATE-RECEIPT",
            "--isin",
            SECURITIES[NEW_SYMBOL].isin,
            "--session",
            OPENING,
            "--requested-at",
            "2026-12-18T16:00:00+05:30",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert json.loads(out) == {"status": "EXTERNAL_ACTIVITY_APPLIED"}
    assert "PRIVATE-TRADE-ID" not in out
    assert "PRIVATE-RECEIPT" not in out
    assert SECURITIES[NEW_SYMBOL].isin not in out
    assert "ledger.json" not in out
    assert len(calls) == 1
    root, kwargs = calls[0]
    assert root == tmp_path
    assert kwargs["ledger_path"] == tmp_path / "ledger.json"
    assert kwargs["trade_id"] == "PRIVATE-TRADE-ID"
    assert kwargs["source_receipt"] == "PRIVATE-RECEIPT"
    assert kwargs["isin"] == SECURITIES[NEW_SYMBOL].isin
    assert kwargs["session"] == OPENING
    assert kwargs["request_time"] == datetime(2026, 12, 18, 16, 0, tzinfo=IST)
    # Default ledger path resolves under the data root.
    calls.clear()
    assert (
        readiness.main(
            [
                "reconcile-external-trade",
                "--data-root",
                str(tmp_path),
                "--trade-id",
                "PRIVATE-TRADE-ID",
                "--source-receipt",
                "PRIVATE-RECEIPT",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert calls[0][1]["ledger_path"] == (
        tmp_path / "rotation4-readiness" / "ledger.json"
    )
    assert calls[0][1]["request_time"] is None


def test_cli_reconcile_external_trade_sanitizes_errors(tmp_path, capsys, monkeypatch):
    def fail_wrapper(*_args, **_kwargs):
        raise readiness.ReadinessError(
            "EXTERNAL_TRADE_SNAPSHOT_MISMATCH", "PRIVATE-TRADE-ID"
        )

    monkeypatch.setattr(readiness, "reconcile_and_save_external_trade", fail_wrapper)
    code = readiness.main(
        [
            "reconcile-external-trade",
            "--data-root",
            str(tmp_path),
            "--trade-id",
            "PRIVATE-TRADE-ID",
            "--source-receipt",
            "PRIVATE-RECEIPT",
        ]
    )
    assert code == 2
    out = capsys.readouterr().out
    assert json.loads(out) == {
        "status": "BLOCKED",
        "error": "EXTERNAL_TRADE_SNAPSHOT_MISMATCH",
    }
    assert "PRIVATE-TRADE-ID" not in out
    assert "PRIVATE-RECEIPT" not in out


def test_cli_reconcile_external_trade_real_wrapper_writes_ledger_and_errors_cleanly(
    tmp_path, capsys, monkeypatch
):
    os.chmod(tmp_path, 0o700)
    ledger, path, _ = _init_shared_ledger(tmp_path, name="cli-ledger.json")
    readiness.save_ledger(path, ledger)
    trade = _trade_row(symbol=EXTERNAL, quantity=2, symbol_code="tok-sync")
    order = _order_row(symbol=EXTERNAL, quantity=2, symbol_code="tok-sync")
    snapshot = _external_snapshot((trade,), (order,))
    monkeypatch.setattr(
        readiness,
        "_default_private_snapshot_reader",
        lambda _root, _obs, _expected: snapshot,
    )
    base_args = [
        "reconcile-external-trade",
        "--data-root",
        str(tmp_path),
        "--ledger",
        str(path),
        "--trade-id",
        "ext-trade-1",
        "--source-receipt",
        "PRIVATE-RECEIPT",
        "--requested-at",
        "2026-12-18T16:00:00+05:30",
    ]
    assert readiness.main(base_args) == 0
    out = capsys.readouterr().out
    assert json.loads(out) == {"status": "EXTERNAL_ACTIVITY_APPLIED"}
    assert "PRIVATE-RECEIPT" not in out
    assert "ext-trade-1" not in out
    assert EXTERNAL not in out
    assert path.stat().st_mode & 0o777 == 0o600
    applied_bytes = path.read_bytes()
    loaded = readiness.load_ledger(path)
    assert loaded["processed_external_events"]["external:ext-trade-1"]["shares"] == 2
    assert readiness.main(base_args) == 0
    duplicate_out = capsys.readouterr().out
    assert json.loads(duplicate_out) == {"status": "DUPLICATE_EXTERNAL_EVENT_IGNORED"}
    assert path.read_bytes() == applied_bytes
    wrong_trade_args = list(base_args)
    index = wrong_trade_args.index("ext-trade-1")
    wrong_trade_args[index] = "wrong-trade-id"
    assert readiness.main(wrong_trade_args) == 2
    error_out = capsys.readouterr().out
    assert json.loads(error_out) == {
        "status": "BLOCKED",
        "error": "EXTERNAL_TRADE_SNAPSHOT_MISMATCH",
    }
    assert "wrong-trade-id" not in error_out
    assert path.read_bytes() == applied_bytes


def _subprocess_env():
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    parts = [str(_ROOT / "research" / "rotation_challenger"), str(_ROOT / "src")]
    if existing:
        parts.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _run_module(args, *, cwd=None, timeout=60):
    return subprocess.run(  # noqa: S603 - fixed interpreter and module
        [
            sys.executable,
            "-B",
            "-m",
            "research.rotation_challenger.rotation4_readiness",
            *args,
        ],
        cwd=str(cwd or _ROOT),
        env=_subprocess_env(),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def test_cli_help_subprocess_lists_external_reconcile_and_transition_flags():
    result = _run_module(["reconcile-external-trade", "--help"])
    assert result.returncode == 0
    for flag in (
        "--data-root",
        "--ledger",
        "--trade-id",
        "--source-receipt",
        "--isin",
        "--session",
        "--requested-at",
    ):
        assert flag in result.stdout
    opening = _run_module(["opening-proposal", "--help"])
    assert opening.returncode == 0
    assert "--account-mode" in opening.stdout
    assert "--transition-from-ledger" in opening.stdout


def test_cli_reconcile_external_trade_missing_ledger_subprocess(tmp_path):
    os.chmod(tmp_path, 0o700)
    result = _run_module(
        [
            "reconcile-external-trade",
            "--data-root",
            str(tmp_path),
            "--ledger",
            str(tmp_path / "missing-ledger.json"),
            "--trade-id",
            "PRIVATE-TRADE-ID",
            "--source-receipt",
            "PRIVATE-RECEIPT",
        ]
    )
    assert result.returncode == 2
    assert json.loads(result.stdout) == {
        "status": "BLOCKED",
        "error": "LEDGER_UNAVAILABLE",
    }
    assert "PRIVATE-TRADE-ID" not in result.stdout
    assert "PRIVATE-RECEIPT" not in result.stdout
    assert not (tmp_path / "missing-ledger.json").exists()


def test_cli_opening_proposal_dedicated_all_external_subprocess_fails_before_root():
    missing_root = Path("/nonexistent/synthetic-private-root-for-phase-1-3")
    result = _run_module(
        [
            "opening-proposal",
            "--data-root",
            str(missing_root),
            "--account-mode",
            "DEDICATED",
            "--all-holdings-external",
        ]
    )
    assert result.returncode == 2
    assert json.loads(result.stdout) == {
        "status": "BLOCKED",
        "error": "DEDICATED_ALL_HOLDINGS_EXTERNAL_FORBIDDEN",
    }
    assert result.stderr == ""


def test_cli_opening_proposal_invalid_account_mode_subprocess(
    tmp_path,
):
    result = _run_module(
        [
            "opening-proposal",
            "--data-root",
            str(tmp_path),
            "--account-mode",
            "HYBRID",
        ]
    )
    assert result.returncode == 2
    assert json.loads(result.stdout) == {
        "status": "BLOCKED",
        "error": "ACCOUNT_MODE_INVALID",
    }


def test_cli_reconcile_external_trade_bad_requested_at_subprocess(tmp_path):
    result = _run_module(
        [
            "reconcile-external-trade",
            "--data-root",
            str(tmp_path),
            "--trade-id",
            "PRIVATE-TRADE-ID",
            "--source-receipt",
            "PRIVATE-RECEIPT",
            "--requested-at",
            "not-a-time",
        ]
    )
    assert result.returncode == 2
    assert json.loads(result.stdout) == {
        "status": "BLOCKED",
        "error": "INVALID_TIMESTAMP",
    }
    assert "PRIVATE-TRADE-ID" not in result.stdout


# ---------------------------------------------------------------------------
# Coordinator pre-review correction contracts (items 1-5)
# ---------------------------------------------------------------------------


def _fill_payload(order_id, fill_id, **overrides):
    payload = {
        "fill_id": fill_id,
        "order_id": order_id,
        "allocation": "0",
        "symbol": HOLDING,
        "isin": SECURITIES[HOLDING].isin,
        "side": "BUY",
        "shares": 1,
        "price_paise": 10_000,
        "net_cash_paise": 10_020,
        "session": OPENING,
        "reconciled": True,
    }
    payload.update(overrides)
    return payload


def test_reconcile_fill_rejects_existing_strategy_lot_id_atomically(tmp_path):
    ledger, path, _ = _init_shared_ledger(tmp_path)
    _submit_buy_order(ledger, quantity=1, order_id="fill-order-1")
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError, match="LOT_ID_CONFLICT"):
        readiness.reconcile_fill(
            ledger,
            _fill_payload("fill-order-1", "fill-conflict-1", lot_id="open-syna"),
        )
    assert json.dumps(ledger, sort_keys=True) == before
    readiness.save_ledger(path, ledger)
    loaded = readiness.load_ledger(path)
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"


def test_reconcile_fill_rejects_existing_external_lot_id_atomically(tmp_path):
    ledger, path, _ = _init_shared_ledger(tmp_path)
    _submit_buy_order(ledger, quantity=1, order_id="fill-order-ext")
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError, match="LOT_ID_CONFLICT"):
        readiness.reconcile_fill(
            ledger,
            _fill_payload("fill-order-ext", "fill-ext-conflict", lot_id="ext-sync"),
        )
    assert json.dumps(ledger, sort_keys=True) == before
    readiness.save_ledger(path, ledger)
    assert readiness.replay_ledger(readiness.load_ledger(path))["status"] == (
        "REPLAY_MATCH"
    )


@pytest.mark.parametrize(
    "bad_lot_id",
    [123, ["lot"], True, "", "   ", " leading ", "trailing ", "  x  "],
)
def test_reconcile_fill_rejects_invalid_explicit_lot_ids(tmp_path, bad_lot_id):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    _submit_buy_order(ledger, quantity=1, order_id="fill-order-bad")
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError, match="INVALID_FILL_LOT_ID"):
        readiness.reconcile_fill(
            ledger,
            _fill_payload("fill-order-bad", "fill-bad-lot", lot_id=bad_lot_id),
        )
    assert json.dumps(ledger, sort_keys=True) == before


@pytest.mark.parametrize(
    ("lot_case", "expected_lot_id"),
    [
        ("omitted", "fill:fill-ok-omitted"),
        ("none", "fill:fill-ok-none"),
        ("custom", "custom-lot-ok"),
    ],
)
def test_reconcile_fill_accepts_default_and_custom_lot_ids(
    tmp_path, lot_case, expected_lot_id
):
    ledger, path, _ = _init_shared_ledger(tmp_path)
    fill_id = f"fill-ok-{lot_case}"
    _submit_buy_order(ledger, quantity=1, order_id=f"fill-order-{lot_case}")
    fill = _fill_payload(f"fill-order-{lot_case}", fill_id)
    if lot_case == "omitted":
        fill.pop("lot_id", None)
    elif lot_case == "none":
        fill["lot_id"] = None
    else:
        fill["lot_id"] = expected_lot_id
    result = readiness.reconcile_fill(ledger, fill)
    assert result == {
        "status": "RECONCILED_FILL_APPLIED",
        "fill_id": fill_id,
    }
    assert ledger["strategy_lots"][-1]["lot_id"] == expected_lot_id
    readiness.save_ledger(path, ledger)
    loaded = readiness.load_ledger(path)
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"
    assert loaded["strategy_lots"][-1]["lot_id"] == expected_lot_id


@pytest.mark.parametrize("bad_lot_id", [123, "   ", " leading "])
def test_replay_flags_invalid_fill_lot_id(tmp_path, bad_lot_id):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    _submit_buy_order(ledger, quantity=1, order_id="fill-order-tamper")
    readiness.reconcile_fill(
        ledger, _fill_payload("fill-order-tamper", "lot-tamper-fill")
    )
    tampered = copy.deepcopy(ledger)
    fill = tampered["processed_fills"]["lot-tamper-fill"]["fill"]
    fill["lot_id"] = bad_lot_id
    tampered["processed_fills"]["lot-tamper-fill"]["digest"] = (
        readiness.canonical_digest(fill)
    )
    tampered["fill_events"][-1]["lot_id"] = bad_lot_id
    tampered["strategy_lots"][-1]["lot_id"] = bad_lot_id
    replay = readiness.replay_ledger(tampered)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "fill_event_field:lot-tamper-fill:lot_id" in replay["differences"]


@pytest.mark.parametrize(
    "mutation", ["strategy_dup", "external_cross_dup", "external_dup"]
)
def test_validate_confirmed_proposal_rejects_duplicate_lot_ids(tmp_path, mutation):
    proposal = copy.deepcopy(_base_proposal())
    if mutation == "strategy_dup":
        proposal["strategy_assignments"][1]["lot_id"] = proposal[
            "strategy_assignments"
        ][0]["lot_id"]
    elif mutation == "external_cross_dup":
        proposal["external_holdings"][0]["lot_id"] = proposal["strategy_assignments"][
            0
        ]["lot_id"]
    else:
        proposal["external_holdings"].append(
            copy.deepcopy(proposal["external_holdings"][0])
        )
    proposal["proposal_digest"] = readiness._proposal_digest(proposal)
    with pytest.raises(readiness.ReadinessError, match="INVALID_OPENING_ASSIGNMENT"):
        readiness._validate_confirmed_proposal(proposal)
    with pytest.raises(readiness.ReadinessError, match="INVALID_OPENING_ASSIGNMENT"):
        readiness.initialize_ledger(
            proposal, _confirm(proposal), path=tmp_path / "dup-lot.json"
        )
    assert not (tmp_path / "dup-lot.json").exists()


def test_conflict_without_snapshot_row_counts_zero_but_still_blocks(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    hidden = copy.deepcopy(ledger)
    hidden["processed_fills"]["strategy-alias-key"] = {
        "digest": "d",
        "fill": {"fill_id": "conflict-hidden", "order_id": "order-x"},
    }
    hidden["external_events"].append(
        {
            "event_id": "external:conflict-hidden",
            "trade_id": "conflict-hidden",
            "managed_by": "EXTERNAL",
        }
    )
    snapshot = _snapshot()
    classified = readiness._classify_broker_trades(hidden, snapshot)
    assert classified["conflict_count"] == 0
    assert classified["ownership_conflict"] is True
    assert classified["trades"] == []
    reconciled = readiness.reconcile_ledger_to_snapshot(hidden, snapshot)
    assert "TRADE_OWNERSHIP_CONFLICT" in reconciled["blockers"]


@pytest.mark.parametrize("limit_kind", ["limitation", "limitations"])
def test_external_reconcile_rejects_order_section_limitations(tmp_path, limit_kind):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    if limit_kind == "limitation":
        orders = readiness.SectionRead(
            status="OK", rows=(_order_row(),), limitation="PARTIAL"
        )
    else:
        orders = readiness.SectionRead(
            status="OK", rows=(_order_row(),), limitations=("LIMIT",)
        )
    snapshot = _snapshot(
        trades=readiness.SectionRead(status="OK", rows=(_trade_row(),)),
        orders=orders,
    )
    with pytest.raises(
        readiness.ReadinessError, match="EXTERNAL_TRADE_SNAPSHOT_INVALID"
    ):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            isin=SECURITIES[NEW_SYMBOL].isin,
        )
    assert json.dumps(ledger, sort_keys=True) == before


@pytest.mark.parametrize("section_name", ["trades", "orders", "holdings"])
def test_external_reconcile_rejects_non_mapping_rows(tmp_path, section_name):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    kwargs = {
        "trades": readiness.SectionRead(status="OK", rows=(_trade_row(),)),
        "orders": readiness.SectionRead(status="OK", rows=(_order_row(),)),
        "holdings": readiness.SectionRead(status="OK", rows=tuple(_holdings_rows())),
    }
    kwargs[section_name] = readiness.SectionRead(status="OK", rows=("bad-row",))
    snapshot = _snapshot(**kwargs)
    with pytest.raises(
        readiness.ReadinessError, match="EXTERNAL_TRADE_SNAPSHOT_INVALID"
    ):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            isin=SECURITIES[NEW_SYMBOL].isin,
        )
    assert json.dumps(ledger, sort_keys=True) == before


def test_external_reconcile_rejects_order_day_after_trade_session(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    trade = _trade_row(reported_at="2026-12-17T15:30:00+05:30")
    order = _order_row(reported_at="2026-12-18T09:00:00+05:30")
    snapshot = _external_snapshot((trade,), (order,))
    with pytest.raises(readiness.ReadinessError, match="EXTERNAL_TRADE_ORDER_MISMATCH"):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            isin=SECURITIES[NEW_SYMBOL].isin,
        )
    assert json.dumps(ledger, sort_keys=True) == before


def test_external_reconcile_accepts_previous_evening_amo_order(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    trade = _trade_row(reported_at="2026-12-18T15:30:00+05:30")
    order = _order_row(reported_at="2026-12-17T20:00:00+05:30")
    result = _apply_external_trade(ledger, trade=trade, order=order)
    assert result["status"] == "EXTERNAL_ACTIVITY_APPLIED"
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    assert any(
        lot["lot_id"] == "external:ext-trade-1" for lot in ledger["external_holdings"]
    )


@pytest.mark.parametrize("field", ["quantity", "filled_quantity"])
@pytest.mark.parametrize("bad_value", ["10", 10.5, True, -1])
def test_external_reconcile_requires_strict_nonnegative_int_order_quantities(
    tmp_path, field, bad_value
):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    before = json.dumps(ledger, sort_keys=True)
    order = _order_row()
    order[field] = bad_value
    snapshot = _external_snapshot((_trade_row(quantity=2),), (order,))
    with pytest.raises(readiness.ReadinessError, match="EXTERNAL_TRADE_ORDER_MISMATCH"):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            isin=SECURITIES[NEW_SYMBOL].isin,
        )
    assert json.dumps(ledger, sort_keys=True) == before


def test_external_reconcile_cumulative_shares_include_trade_order_id_alias(
    tmp_path,
):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    prior_event = {
        "event_id": "prior-raw",
        "order_id": "raw-1",
        "managed_by": "EXTERNAL",
        "side": "BUY",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 9,
        "source_receipt": "prior-note",
    }
    readiness.apply_external_activity(ledger, prior_event)
    before = json.dumps(ledger, sort_keys=True)
    trade = _trade_row(
        trade_id="alias-new", order_id="uniq-1", symbol=NEW_SYMBOL, quantity=2
    )
    order = _order_row(
        order_id="uniq-1",
        symbol=NEW_SYMBOL,
        quantity=10,
        filled_quantity=10,
        trade_order_id="raw-1",
    )
    snapshot = _external_snapshot((trade,), (order,))
    with pytest.raises(readiness.ReadinessError, match="EXTERNAL_TRADE_EXCEEDS_ORDER"):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="alias-new",
            source_receipt="external-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            isin=SECURITIES[NEW_SYMBOL].isin,
        )
    assert json.dumps(ledger, sort_keys=True) == before


def test_external_reconcile_trade_order_id_alias_below_limit_succeeds(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    prior_event = {
        "event_id": "prior-raw-ok",
        "order_id": "raw-1",
        "managed_by": "EXTERNAL",
        "side": "BUY",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 8,
        "source_receipt": "prior-note",
    }
    readiness.apply_external_activity(ledger, prior_event)
    trade = _trade_row(
        trade_id="alias-ok", order_id="uniq-1", symbol=NEW_SYMBOL, quantity=2
    )
    order = _order_row(
        order_id="uniq-1",
        symbol=NEW_SYMBOL,
        quantity=10,
        filled_quantity=10,
        trade_order_id="raw-1",
    )
    result = _apply_external_trade(ledger, trade=trade, order=order)
    assert result["status"] == "EXTERNAL_ACTIVITY_APPLIED"
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    assert "external:alias-ok" in ledger["processed_external_events"]


def test_external_reconcile_ownership_guard_checks_processed_fill_ids(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    ledger["processed_fills"]["unrelated-key"] = {
        "digest": "d",
        "fill": {"fill_id": "trade-alias-id", "order_id": "order-alias"},
    }
    before = json.dumps(ledger, sort_keys=True)
    snapshot = _external_snapshot((), ())
    with pytest.raises(readiness.ReadinessError, match="TRADE_OWNERSHIP_CONFLICT"):
        readiness.reconcile_external_manual_trade(
            ledger,
            trade_id="trade-alias-id",
            source_receipt="external-note-1",
            snapshot=snapshot,
            request_time=REQUEST,
            isin=SECURITIES[NEW_SYMBOL].isin,
        )
    assert json.dumps(ledger, sort_keys=True) == before


def test_replay_detects_ownership_conflict_from_processed_fill_id_value(tmp_path):
    ledger, _, _ = _init_shared_ledger(tmp_path)
    tampered = copy.deepcopy(ledger)
    tampered["processed_fills"]["alias-key"] = {
        "digest": "d",
        "fill": {"fill_id": "ext-trade-1", "order_id": "order-x"},
    }
    event = {
        "event_id": "external:ext-trade-1",
        "managed_by": "EXTERNAL",
        "side": "BUY",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 1,
        "source_receipt": "external-note-1",
        "trade_id": "ext-trade-1",
    }
    tampered["external_events"].append(event)
    tampered["processed_external_events"]["external:ext-trade-1"] = {
        "digest": readiness.canonical_digest(event),
        "side": "BUY",
        "shares": 1,
    }
    replay = readiness.replay_ledger(tampered)
    assert replay["status"] == "REPLAY_MISMATCH"
    assert "trade_ownership_conflict" in replay["differences"]


def test_save_ledger_expected_digest_compare_and_swap(tmp_path):
    os.chmod(tmp_path, 0o700)
    ledger, path, _ = _init_shared_ledger(tmp_path)
    initial_digest = readiness.canonical_digest(readiness.load_ledger(path))
    mutated = copy.deepcopy(ledger)
    event = {
        "event_id": "cas-concurrent",
        "managed_by": "EXTERNAL",
        "side": "BUY",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 1,
        "source_receipt": "cas-note",
    }
    readiness.apply_external_activity(mutated, event)
    readiness.save_ledger(path, mutated, expected_digest=initial_digest)
    loaded = readiness.load_ledger(path)
    assert readiness.replay_ledger(loaded)["status"] == "REPLAY_MATCH"
    assert "cas-concurrent" in loaded["processed_external_events"]
    bytes_after = path.read_bytes()
    with pytest.raises(
        readiness.ReadinessError, match="LEDGER_CONCURRENT_MODIFICATION"
    ):
        readiness.save_ledger(path, ledger, expected_digest=initial_digest)
    assert path.read_bytes() == bytes_after
    current_digest = readiness.canonical_digest(loaded)
    missing_path = tmp_path / "deleted-ledger.json"
    with pytest.raises(
        readiness.ReadinessError, match="LEDGER_CONCURRENT_MODIFICATION"
    ):
        readiness.save_ledger(missing_path, ledger, expected_digest=current_digest)
    assert not missing_path.exists()


def test_reconcile_and_save_external_trade_detects_concurrent_writer_and_retries(
    tmp_path,
):
    os.chmod(tmp_path, 0o700)
    ledger, path, _ = _init_shared_ledger(tmp_path, name="concurrent-ledger.json")
    readiness.save_ledger(path, ledger)
    trade = _trade_row()
    order = _order_row()
    snapshot = _external_snapshot((trade,), (order,))
    concurrent_event = {
        "event_id": "concurrent-ext",
        "managed_by": "EXTERNAL",
        "side": "BUY",
        "symbol": NEW_SYMBOL,
        "isin": SECURITIES[NEW_SYMBOL].isin,
        "shares": 1,
        "source_receipt": "concurrent-note",
    }
    state = {"concurrent_bytes": None}

    def reader(_root, _obs, _account):
        if state["concurrent_bytes"] is None:
            fresh = readiness.load_ledger(path)
            readiness.apply_external_activity(fresh, concurrent_event)
            readiness.save_ledger(path, fresh)
            state["concurrent_bytes"] = path.read_bytes()
        return snapshot

    with pytest.raises(
        readiness.ReadinessError, match="LEDGER_CONCURRENT_MODIFICATION"
    ):
        readiness.reconcile_and_save_external_trade(
            tmp_path,
            ledger_path=path,
            trade_id="ext-trade-1",
            source_receipt="external-note-1",
            isin=SECURITIES[NEW_SYMBOL].isin,
            session=OPENING,
            request_time=REQUEST,
            snapshot_reader=reader,
        )
    concurrent_bytes = state["concurrent_bytes"]
    assert concurrent_bytes is not None
    assert path.read_bytes() == concurrent_bytes
    stored = readiness.load_ledger(path)
    assert readiness.replay_ledger(stored)["status"] == "REPLAY_MATCH"
    assert "concurrent-ext" in stored["processed_external_events"]
    assert "external:ext-trade-1" not in stored["processed_external_events"]
    assert not any(
        isinstance(event, dict) and event.get("trade_id") == "ext-trade-1"
        for event in stored["external_events"]
    )
    retry = readiness.reconcile_and_save_external_trade(
        tmp_path,
        ledger_path=path,
        trade_id="ext-trade-1",
        source_receipt="external-note-1",
        isin=SECURITIES[NEW_SYMBOL].isin,
        session=OPENING,
        request_time=REQUEST,
        snapshot_reader=lambda _root, _obs, _account: snapshot,
    )
    assert retry["status"] == "EXTERNAL_ACTIVITY_APPLIED"
    stored_after = readiness.load_ledger(path)
    assert readiness.replay_ledger(stored_after)["status"] == "REPLAY_MATCH"
    assert "concurrent-ext" in stored_after["processed_external_events"]
    assert "external:ext-trade-1" in stored_after["processed_external_events"]
    assert path.read_bytes() != concurrent_bytes


@pytest.mark.parametrize("modified_kind", ["different_json", "invalid_bytes"])
def test_run_opening_proposal_source_read_bytes_concurrent_change_rejected(
    tmp_path, monkeypatch, modified_kind
):
    os.chmod(tmp_path, 0o700)
    source_ledger, source_path, _ = _init_shared_ledger(
        tmp_path, account_id="source-account", name="source-toctou.json"
    )
    target_snapshot = _dedicated_snapshot(account_id="target-account")
    assignments_path = _transition_assignments_file(
        tmp_path, target_snapshot, name="assignments-toctou.json"
    )
    calls = []

    def reader(*_args, **_kwargs):
        calls.append(1)
        return target_snapshot

    original_read_bytes = Path.read_bytes
    if modified_kind == "different_json":
        changed = copy.deepcopy(source_ledger)
        changed["revision"] = 99
        replacement = json.dumps(changed).encode()
    else:
        replacement = b"not-json"

    def fake_read_bytes(self):
        if self == source_path:
            return replacement
        return original_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", fake_read_bytes)
    expected_code = (
        "LEDGER_CONCURRENT_MODIFICATION"
        if modified_kind == "different_json"
        else "TRANSITION_SOURCE_LEDGER_INVALID"
    )
    with pytest.raises(readiness.ReadinessError) as exc_info:
        readiness.run_opening_proposal(
            tmp_path,
            opening_session=OPENING,
            assignments_path=assignments_path,
            account_mode="DEDICATED",
            transition_from_ledger_path=source_path,
            now=REQUEST,
            snapshot_reader=reader,
        )
    assert exc_info.value.code == expected_code
    assert calls == []
