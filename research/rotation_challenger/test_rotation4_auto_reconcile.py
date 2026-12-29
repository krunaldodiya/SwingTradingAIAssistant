from __future__ import annotations

import copy
import json
import os
from dataclasses import replace
from datetime import datetime
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import delivery_costs
import pytest
import rotation4_auto_reconcile as auto
import rotation4_readiness as readiness

from swing_trading_ai_assistant.portfolio import angel_one
from swing_trading_ai_assistant.portfolio.errors import PortfolioError

IST = ZoneInfo("Asia/Kolkata")
OBSERVED = datetime(2026, 12, 18, 15, 45, tzinfo=IST)
REQUEST = datetime(2026, 12, 18, 16, 0, tzinfo=IST)
ACCOUNT_ID = "synthetic-account"


def _valid_test_isin(seed: int) -> str:
    for check in "0123456789":
        code = f"INE{seed:04X}A010{check}"
        if readiness.valid_isin(code):
            return code
    raise AssertionError("no valid synthetic ISIN")


def _error_code(exc_info: pytest.ExceptionInfo[readiness.ReadinessError]) -> str:
    return exc_info.value.code


def _write_private_json(path: Path, payload: object) -> Path:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    path.write_text(json.dumps(payload), encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def _ledger(tmp_path: Path) -> tuple[dict[str, object], Path]:
    ready_ledger, _, _ = readiness.synthetic_demo_fixture()
    ledger = copy.deepcopy(ready_ledger)
    private_dir = tmp_path / "private"
    private_dir.mkdir(mode=0o700, exist_ok=True)
    os.chmod(private_dir, 0o700)
    path = private_dir / "ledger.json"
    readiness.save_ledger(path, ledger)
    return ledger, path


def _base_holding(ledger: dict[str, object]) -> dict[str, object]:
    first_lot = ledger["strategy_lots"][0]
    assert isinstance(first_lot, dict)
    return {
        "symbol": first_lot["symbol"],
        "isin": first_lot["isin"],
        "settled_shares": 50,
        "unsettled_shares": 0,
    }


def _raw_order(
    *,
    unique_order_id: str,
    trade_order_id: str,
    symbol: str,
    side: str,
    quantity: int,
    filled: int,
    price: str,
    product: str = "DELIVERY",
    exchange: str = "NSE",
    status: str = "complete",
    symbol_token: str = "tok-syn-1",  # noqa: S107 - synthetic token
    updated_at: str = "18-Dec-2026 15:30:00",
) -> dict[str, object]:
    return {
        "uniqueorderid": unique_order_id,
        "orderid": trade_order_id,
        "exchangeorderid": "ex-" + trade_order_id,
        "parentorderid": None,
        "tradingsymbol": symbol + "-EQ",
        "exchange": exchange,
        "symboltoken": symbol_token,
        "transactiontype": side,
        "ordertype": "LIMIT",
        "producttype": product,
        "variety": "NORMAL",
        "orderstatus": status,
        "text": "",
        "quantity": str(quantity),
        "filledshares": str(filled),
        "unfilledshares": str(quantity - filled),
        "price": price,
        "triggerprice": "0",
        "averageprice": price,
        "duration": "DAY",
        "updatetime": updated_at,
    }


def _raw_trade(
    *,
    fill_id: str,
    order_id: str,
    symbol: str,
    side: str,
    quantity: int,
    price: str,
    product: str = "DELIVERY",
    exchange: str = "NSE",
    symbol_token: str = "tok-syn-1",  # noqa: S107 - synthetic token
    fill_time: str = "15:20:00",
) -> dict[str, object]:
    return {
        "fillid": fill_id,
        "orderid": order_id,
        "tradingsymbol": symbol + "-EQ",
        "exchange": exchange,
        "symboltoken": symbol_token,
        "transactiontype": side,
        "producttype": product,
        "fillsize": str(quantity),
        "fillprice": price,
        "tradevalue": str(Decimal(price) * quantity),
        "filltime": fill_time,
    }


def _snapshot_document(
    *,
    orders: list[dict[str, object]],
    trades: list[dict[str, object]],
    holdings: list[dict[str, object]],
    observed_at: str = OBSERVED.isoformat(),
) -> dict[str, object]:
    return {
        "schema": auto.SNAPSHOT_SCHEMA,
        "account_id": ACCOUNT_ID,
        "observed_at": observed_at,
        "returned_account_ids": [ACCOUNT_ID],
        "funds": {
            "provider_status": "OK",
            "available_paise": 100_000_000,
            "net_paise": 100_000_000,
            "utilised_payout_paise": 0,
            "payout_status": "NONE",
            "payout_resolved": False,
            "payout_reference": None,
            "unsettled_credit_paise": 0,
            "blocked_paise": 0,
            "reservation_paise": 0,
            "borrowed_paise": 0,
            "collateral_paise": 0,
            "semantics": {
                "available_includes_unsettled_credits": False,
                "available_includes_blocked": False,
                "available_includes_reservations": False,
                "available_includes_borrowings": False,
                "available_includes_collateral": False,
            },
            "observed_at": observed_at,
            "statement_reference": "synthetic-statement",
            "withdrawable_paise": 100_000_000,
        },
        "sections": {
            "holdings": {"status": "OK", "rows": holdings},
            "orders": {"status": "OK", "rows": orders},
            "trades": {"status": "OK", "rows": trades},
        },
    }


def _rms_fields(
    *,
    available: int = 100_000_000,
    net: int = 100_000_000,
    payout: int = 0,
) -> dict[str, list[object]]:
    fields: dict[str, list[object]] = {
        field: ["PRESENT", 0] for field in readiness._RMS_FIELD_NAMES
    }
    fields["availablecash"] = ["PRESENT", available]
    fields["net"] = ["PRESENT", net]
    fields["utilisedpayout"] = ["PRESENT", payout]
    return fields


def _raw_live_snapshot_document(
    *,
    orders: list[dict[str, object]],
    trades: list[dict[str, object]],
    holdings: list[dict[str, object]],
    observed_at: str = OBSERVED.isoformat(),
) -> dict[str, object]:
    document = _snapshot_document(
        orders=orders, trades=trades, holdings=holdings, observed_at=observed_at
    )
    document["funds"] = {
        "provider_status": "OK",
        "available_paise": 100_000_000,
        "net_paise": 100_000_000,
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
        "observed_at": observed_at,
        "statement_reference": "raw-getrms-read",
        "withdrawable_paise": None,
        "rms_fields": _rms_fields(),
    }
    return document


def _funds_evidence_document(
    *,
    statement_date: str = OBSERVED.astimezone(IST).date().isoformat(),
    withdrawable_paise: int = 100_000_000,
) -> dict[str, object]:
    return {
        "schema": "rotation4-funds-evidence@v2",
        "account_id": ACCOUNT_ID,
        "statement_reference": "synthetic-broker-statement-2026-12-18",
        "statement_date": statement_date,
        "withdrawable_paise": withdrawable_paise,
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


def _owner_attestation_document(
    *,
    reserve_bps: int = 500,
) -> dict[str, object]:
    return {
        "schema": "rotation4-owner-attestation@v1",
        "account_id": ACCOUNT_ID,
        "confirmed_by": "synthetic-owner",
        "attested_at": "2026-12-18T15:50:00+05:30",
        "reference": "synthetic-owner-attestation-644",
        "cash_reserve_bps": reserve_bps,
        "attested_utilised_payout_paise": 0,
        "accept_null_utilised_as_zero": True,
        "accept_warning_only_action_coverage": True,
    }


def _estimate_components(gross_paise: int, side: str, debit: bool, quantity: int):
    raw = delivery_costs.delivery_charges(
        Decimal(gross_paise) / Decimal(100),
        side,
        debit=debit,
        quantity=quantity,
    )
    components = {
        f"{key}_paise": int(
            (raw[key] * Decimal(100)).to_integral_value(rounding=ROUND_CEILING)
        )
        for key in auto.CHARGE_COMPONENT_ORDER
    }
    return components, sum(components.values())


def test_partial_fills_group_by_order_and_conserve_paise(tmp_path, capsys):
    ledger, ledger_path = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    allocation = "0"
    order = _raw_order(
        unique_order_id="order-uuid-buy",
        trade_order_id="1001",
        symbol=symbol,
        side="BUY",
        quantity=10,
        filled=10,
        price="101.00",
    )
    trades = [
        _raw_trade(
            fill_id="fill-buy-1",
            order_id="1001",
            symbol=symbol,
            side="BUY",
            quantity=4,
            price="100.00",
            fill_time="15:20:00",
        ),
        _raw_trade(
            fill_id="fill-buy-2",
            order_id="1001",
            symbol=symbol,
            side="BUY",
            quantity=6,
            price="101.00",
            fill_time="15:25:00",
        ),
    ]
    document = _snapshot_document(orders=[order], trades=trades, holdings=[holding])
    snapshot = auto.snapshot_from_document(document)
    before = copy.deepcopy(ledger)
    plan = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="strategy",
        allocation=allocation,
        trade_id="fill-buy-1",
        request_time=REQUEST,
        apply=False,
    )
    assert ledger == before
    assert plan["status"] == "DRY_RUN_OK"
    assert plan["apply"] is False
    assert plan["ledger_would_change"] is True
    assert plan["estimate_label"] == auto.ESTIMATE_LABEL
    assert plan["tariff_version"] == delivery_costs.TARIFF
    assert len(plan["fills"]) == 2
    assert [row["trade_id"] for row in plan["fills"]] == [
        "fill-buy-1",
        "fill-buy-2",
    ]
    assert plan["order"]["total_quantity"] == 10
    assert plan["order"]["gross_value_paise"] == 100_600
    expected_components, expected_total = _estimate_components(
        100_600, "BUY", False, 10
    )
    assert plan["order"]["estimated_charges_paise"] == {
        "label": auto.ESTIMATE_LABEL,
        "tariff_version": delivery_costs.TARIFF,
        "components": expected_components,
        "total_paise": expected_total,
    }
    assert plan["order"]["estimated_net_cash_paise"] == 100_600 + expected_total
    fills = plan["fills"]
    assert sum(row["allocated_fees_paise"] for row in fills) == expected_total
    assert sum(row["gross_value_paise"] for row in fills) == 100_600
    assert sum(row["net_cash_paise"] for row in fills) == 100_600 + expected_total
    for row in fills:
        assert row["estimate_label"] == auto.ESTIMATE_LABEL
        assert row["tariff_version"] == delivery_costs.TARIFF
        assert (
            row["net_cash_paise"]
            == row["gross_value_paise"] + row["allocated_fees_paise"]
        )
        assert row["source_receipt"].startswith(auto.ESTIMATE_LABEL + ":")
    assert plan["order"]["estimated_charges_paise"]["components"]["demat_paise"] == 0
    assert "snapshot_file" not in json.dumps(plan)

    # CLI dry-run must not touch the ledger bytes.
    private_snapshot = _write_private_json(tmp_path / "snapshot.json", document)
    ledger_bytes = ledger_path.read_bytes()
    assert (
        auto.main(
            [
                "--snapshot-file",
                str(private_snapshot),
                "--ledger",
                str(ledger_path),
                "--trade-id",
                "fill-buy-1",
                "--attribution",
                "strategy",
                "--allocation",
                allocation,
                "--request-time",
                REQUEST.isoformat(),
            ]
        )
        == 0
    )
    cli_plan = json.loads(capsys.readouterr().out)
    assert cli_plan["status"] == "DRY_RUN_OK"
    assert cli_plan["estimate_label"] == auto.ESTIMATE_LABEL
    assert ledger_path.read_bytes() == ledger_bytes

    # Explicit apply writes both fills atomically and replay validates.
    applied_plan = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="strategy",
        allocation=allocation,
        trade_id="fill-buy-1",
        request_time=REQUEST,
        apply=True,
    )
    assert applied_plan["status"] == "APPLIED"
    assert applied_plan["ledger_updated"] is True
    assert set(ledger["processed_fills"]) == {"fill-buy-1", "fill-buy-2"}
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"
    assert (
        sum(event["net_cash_paise"] for event in ledger["fill_events"])
        == 100_600 + expected_total
    )
    assert all(
        event["source_receipt"].startswith(auto.ESTIMATE_LABEL + ":")
        for event in ledger["fill_events"]
    )
    applied_bytes = json.dumps(ledger, sort_keys=True)

    # Re-run is idempotent and rejects cross-attribution ownership changes.
    repeated = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="strategy",
        allocation=allocation,
        trade_id="fill-buy-1",
        request_time=REQUEST,
        apply=True,
    )
    assert repeated["status"] == "NO_CHANGES"
    assert repeated["ledger_updated"] is False
    assert all(
        result["result"]["status"] == "DUPLICATE_FILL_IGNORED"
        for result in repeated["reconciliation_results"]
    )
    assert json.dumps(ledger, sort_keys=True) == applied_bytes
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto.auto_reconcile(
            ledger,
            snapshot=snapshot,
            attribution="external",
            trade_id="fill-buy-1",
            request_time=REQUEST,
            apply=False,
        )
    assert _error_code(exc_info) == "TRADE_OWNERSHIP_CONFLICT"
    assert json.dumps(ledger, sort_keys=True) == applied_bytes


def test_sell_partial_fills_charge_dp_debit_once_per_session_isin(tmp_path):
    ledger, _ = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-sell-1",
        trade_order_id="2001",
        symbol=symbol,
        side="SELL",
        quantity=5,
        filled=5,
        price="120.00",
    )
    trades = [
        _raw_trade(
            fill_id="fill-sell-1a",
            order_id="2001",
            symbol=symbol,
            side="SELL",
            quantity=2,
            price="120.00",
            fill_time="15:10:00",
        ),
        _raw_trade(
            fill_id="fill-sell-1b",
            order_id="2001",
            symbol=symbol,
            side="SELL",
            quantity=3,
            price="121.00",
            fill_time="15:15:00",
        ),
    ]
    snapshot = auto.snapshot_from_document(
        _snapshot_document(orders=[order], trades=trades, holdings=[holding])
    )
    plan = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="strategy",
        allocation="0",
        trade_id="fill-sell-1a",
        request_time=REQUEST,
        apply=True,
    )
    assert plan["order"]["dp_debit_applied"] is True
    assert plan["order"]["dp_debit_basis"] == "FIRST_SELL_ORDER_FOR_SESSION_ISIN"
    components, total = _estimate_components(60_300, "SELL", True, 5)
    assert plan["order"]["estimated_charges_paise"]["components"] == components
    assert components["demat_paise"] == 2_000
    assert plan["order"]["estimated_charges_paise"]["total_paise"] == total
    assert sum(row["allocated_fees_paise"] for row in plan["fills"]) == total
    assert sum(row["net_cash_paise"] for row in plan["fills"]) == 60_300 - total
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"

    # A second sell order for the same session/ISIN must not pay DP twice.
    order2 = _raw_order(
        unique_order_id="order-uuid-sell-2",
        trade_order_id="2002",
        symbol=symbol,
        side="SELL",
        quantity=2,
        filled=2,
        price="122.00",
        updated_at="18-Dec-2026 15:35:00",
    )
    trade2 = _raw_trade(
        fill_id="fill-sell-2",
        order_id="2002",
        symbol=symbol,
        side="SELL",
        quantity=2,
        price="122.00",
        fill_time="15:33:00",
    )
    snapshot2 = auto.snapshot_from_document(
        _snapshot_document(orders=[order2], trades=[trade2], holdings=[holding])
    )
    plan2 = auto.auto_reconcile(
        ledger,
        snapshot=snapshot2,
        attribution="strategy",
        allocation="0",
        trade_id="fill-sell-2",
        request_time=REQUEST,
        apply=False,
    )
    assert plan2["order"]["dp_debit_applied"] is False
    assert (
        plan2["order"]["dp_debit_basis"] == "DP_DEBIT_ALREADY_RECORDED_FOR_SESSION_ISIN"
    )
    assert plan2["order"]["estimated_charges_paise"]["components"]["demat_paise"] == 0


def test_sell_order_retry_reuses_recorded_dp_assignment_and_fee_allocation(tmp_path):
    ledger, _ = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-sell-retry",
        trade_order_id="2051",
        symbol=symbol,
        side="SELL",
        quantity=5,
        filled=5,
        price="120.00",
    )
    trades = [
        _raw_trade(
            fill_id="fill-sell-retry-1a",
            order_id="2051",
            symbol=symbol,
            side="SELL",
            quantity=2,
            price="120.00",
            fill_time="15:10:00",
        ),
        _raw_trade(
            fill_id="fill-sell-retry-1b",
            order_id="2051",
            symbol=symbol,
            side="SELL",
            quantity=3,
            price="121.00",
            fill_time="15:15:00",
        ),
    ]
    snapshot = auto.snapshot_from_document(
        _snapshot_document(orders=[order], trades=trades, holdings=[holding])
    )
    first = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="strategy",
        allocation="0",
        trade_id="fill-sell-retry-1a",
        request_time=REQUEST,
        apply=True,
    )
    assert first["status"] == "APPLIED"
    assert first["order"]["dp_debit_applied"] is True
    first_fills = first["fills"]
    first_net_cash = [row["net_cash_paise"] for row in first_fills]
    first_fees = [row["allocated_fees_paise"] for row in first_fills]
    first_receipts = [row["source_receipt"] for row in first_fills]
    recorded_fees = sum(
        event["price_paise"] * event["shares"] - event["net_cash_paise"]
        for event in ledger["fill_events"]
    )
    _, expected_dp_total = _estimate_components(60_300, "SELL", True, 5)
    _, expected_no_dp_total = _estimate_components(60_300, "SELL", False, 5)
    assert recorded_fees == expected_dp_total
    assert expected_dp_total - expected_no_dp_total == 2_360
    ledger_bytes = json.dumps(ledger, sort_keys=True)

    retry = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="strategy",
        allocation="0",
        trade_id="fill-sell-retry-1a",
        request_time=REQUEST,
        apply=True,
    )
    assert retry["status"] == "NO_CHANGES"
    assert retry["ledger_would_change"] is False
    assert retry["ledger_updated"] is False
    assert retry["order"]["dp_debit_applied"] is True
    assert retry["order"]["dp_debit_basis"] == "FIRST_SELL_ORDER_FOR_SESSION_ISIN"
    assert [row["net_cash_paise"] for row in retry["fills"]] == first_net_cash
    assert [row["allocated_fees_paise"] for row in retry["fills"]] == first_fees
    assert [row["source_receipt"] for row in retry["fills"]] == first_receipts
    assert all(
        result["result"]["status"] == "DUPLICATE_FILL_IGNORED"
        for result in retry["reconciliation_results"]
    )
    assert json.dumps(ledger, sort_keys=True) == ledger_bytes
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"


def test_out_of_order_sell_orders_charge_single_dp_debit_exactly_once(tmp_path):
    ledger, _ = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    early_order = _raw_order(
        unique_order_id="order-uuid-sell-early",
        trade_order_id="2101",
        symbol=symbol,
        side="SELL",
        quantity=3,
        filled=3,
        price="120.00",
        updated_at="18-Dec-2026 15:30:00",
    )
    late_order = _raw_order(
        unique_order_id="order-uuid-sell-late",
        trade_order_id="2102",
        symbol=symbol,
        side="SELL",
        quantity=2,
        filled=2,
        price="122.00",
        updated_at="18-Dec-2026 15:40:00",
    )
    early_trade = _raw_trade(
        fill_id="fill-sell-early",
        order_id="2101",
        symbol=symbol,
        side="SELL",
        quantity=3,
        price="120.00",
        fill_time="15:10:00",
    )
    late_trade = _raw_trade(
        fill_id="fill-sell-late",
        order_id="2102",
        symbol=symbol,
        side="SELL",
        quantity=2,
        price="122.00",
        fill_time="15:35:00",
    )
    snapshot = auto.snapshot_from_document(
        _snapshot_document(
            orders=[early_order, late_order],
            trades=[early_trade, late_trade],
            holdings=[holding],
        )
    )
    late_plan = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="strategy",
        allocation="0",
        trade_id="fill-sell-late",
        request_time=REQUEST,
        apply=True,
    )
    assert late_plan["status"] == "APPLIED"
    assert late_plan["order"]["dp_debit_applied"] is True
    late_components, late_total = _estimate_components(24_400, "SELL", True, 2)
    assert (
        late_plan["order"]["estimated_charges_paise"]["components"] == late_components
    )
    assert late_components["demat_paise"] == 2_000

    early_plan = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="strategy",
        allocation="0",
        trade_id="fill-sell-early",
        request_time=REQUEST,
        apply=True,
    )
    assert early_plan["status"] == "APPLIED"
    assert early_plan["order"]["dp_debit_applied"] is False
    assert (
        early_plan["order"]["dp_debit_basis"]
        == "DP_DEBIT_ALREADY_RECORDED_FOR_SESSION_ISIN"
    )
    early_components, early_total = _estimate_components(36_000, "SELL", False, 3)
    assert (
        early_plan["order"]["estimated_charges_paise"]["components"] == early_components
    )
    assert early_components["demat_paise"] == 0

    _, late_no_dp_total = _estimate_components(24_400, "SELL", False, 2)
    assert late_total - late_no_dp_total == 2_360
    expected_proceeds = (24_400 - late_total) + (36_000 - early_total)
    recorded_proceeds = sum(event["net_cash_paise"] for event in ledger["fill_events"])
    assert recorded_proceeds == expected_proceeds
    naive_no_dp_proceeds = (24_400 - late_no_dp_total) + (36_000 - early_total)
    assert recorded_proceeds == naive_no_dp_proceeds - 2_360
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"

    ledger_bytes = json.dumps(ledger, sort_keys=True)
    for trade_id in ("fill-sell-late", "fill-sell-early"):
        retry = auto.auto_reconcile(
            ledger,
            snapshot=snapshot,
            attribution="strategy",
            allocation="0",
            trade_id=trade_id,
            request_time=REQUEST,
            apply=True,
        )
        assert retry["status"] == "NO_CHANGES"
        assert retry["ledger_updated"] is False
        assert json.dumps(ledger, sort_keys=True) == ledger_bytes


def test_strategy_vs_external_attribution_and_idempotent_apply(tmp_path, capsys):
    ledger, ledger_path = _ledger(tmp_path)
    base_holding = _base_holding(ledger)
    external_symbol = "SYNEXT"
    external_isin = _valid_test_isin(0x7E1)
    order = _raw_order(
        unique_order_id="order-uuid-ext",
        trade_order_id="3001",
        symbol=external_symbol,
        side="BUY",
        quantity=3,
        filled=3,
        price="45.00",
    )
    trade = _raw_trade(
        fill_id="fill-ext-1",
        order_id="3001",
        symbol=external_symbol,
        side="BUY",
        quantity=3,
        price="45.00",
        fill_time="15:12:00",
    )
    document = _snapshot_document(
        orders=[order], trades=[trade], holdings=[base_holding]
    )
    snapshot = auto.snapshot_from_document(document)
    strategy_lots_before = copy.deepcopy(ledger["strategy_lots"])
    plan = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="external",
        trade_id="fill-ext-1",
        request_time=REQUEST,
        isin_map={external_symbol: external_isin},
        apply=False,
    )
    assert plan["attribution"] == "external"
    assert plan["allocation"] is None
    assert plan["estimate_label"] == auto.ESTIMATE_LABEL
    assert plan["fills"][0]["isin"] == external_isin
    assert plan["fills"][0]["estimate_label"] == auto.ESTIMATE_LABEL
    assert plan["reconciliation_results"][0]["result"]["status"] == (
        "EXTERNAL_ACTIVITY_APPLIED"
    )
    assert ledger == readiness.load_ledger(ledger_path)
    applied = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="external",
        trade_id="fill-ext-1",
        request_time=REQUEST,
        isin_map={external_symbol: external_isin},
        apply=True,
    )
    assert applied["status"] == "APPLIED"
    assert ledger["strategy_lots"] == strategy_lots_before
    assert ledger["external_events"][-1]["trade_id"] == "fill-ext-1"
    assert ledger["external_events"][-1]["isin"] == external_isin
    assert ledger["external_events"][-1]["source_receipt"].startswith(
        auto.ESTIMATE_LABEL + ":"
    )
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"

    # CLI apply is idempotent on re-run and leaves bytes unchanged.
    private_ledger = tmp_path / "private" / "cli-ledger.json"
    cli_ledger = copy.deepcopy(readiness.synthetic_demo_fixture()[0])
    readiness.save_ledger(private_ledger, cli_ledger)
    snapshot_file = _write_private_json(tmp_path / "external-snapshot.json", document)
    isin_file = _write_private_json(
        tmp_path / "isin-map.json", {external_symbol: external_isin}
    )
    args = [
        "--snapshot-file",
        str(snapshot_file),
        "--ledger",
        str(private_ledger),
        "--trade-id",
        "fill-ext-1",
        "--attribution",
        "external",
        "--isin-map",
        str(isin_file),
        "--request-time",
        REQUEST.isoformat(),
    ]
    assert auto.main(args + ["--apply"]) == 0
    first = json.loads(capsys.readouterr().out)
    assert first["status"] == "APPLIED"
    after_first = private_ledger.read_bytes()
    assert auto.main(args + ["--apply"]) == 0
    second = json.loads(capsys.readouterr().out)
    assert second["status"] == "NO_CHANGES"
    assert private_ledger.read_bytes() == after_first
    loaded = readiness.load_ledger(private_ledger)
    assert len(loaded["external_events"]) == 1
    assert len(loaded["external_events"]) == len(
        [e for e in loaded["external_events"] if e["trade_id"] == "fill-ext-1"]
    )


def test_ownership_conflict_strategy_trade_id_rejected_for_external(tmp_path):
    ledger, _ = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-own",
        trade_order_id="4001",
        symbol=symbol,
        side="BUY",
        quantity=1,
        filled=1,
        price="50.00",
    )
    trade = _raw_trade(
        fill_id="fill-own-1",
        order_id="4001",
        symbol=symbol,
        side="BUY",
        quantity=1,
        price="50.00",
    )
    snapshot = auto.snapshot_from_document(
        _snapshot_document(orders=[order], trades=[trade], holdings=[holding])
    )
    auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="strategy",
        allocation="0",
        trade_id="fill-own-1",
        request_time=REQUEST,
        apply=True,
    )
    assert ledger["processed_fills"]
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto.auto_reconcile(
            ledger,
            snapshot=snapshot,
            attribution="external",
            trade_id="fill-own-1",
            request_time=REQUEST,
            apply=False,
        )
    assert _error_code(exc_info) == "TRADE_OWNERSHIP_CONFLICT"


def test_missing_ambiguous_and_conflicting_isin_fail_closed(tmp_path):
    ledger, _ = _ledger(tmp_path)
    symbol = "SYNNOISIN"
    order = _raw_order(
        unique_order_id="order-uuid-isin",
        trade_order_id="5001",
        symbol=symbol,
        side="BUY",
        quantity=1,
        filled=1,
        price="10.00",
    )
    trade = _raw_trade(
        fill_id="fill-isin-1",
        order_id="5001",
        symbol=symbol,
        side="BUY",
        quantity=1,
        price="10.00",
    )
    base_holding = _base_holding(ledger)
    snapshot_without = auto.snapshot_from_document(
        _snapshot_document(orders=[order], trades=[trade], holdings=[base_holding])
    )
    with pytest.raises(readiness.ReadinessError) as missing:
        auto.auto_reconcile(
            ledger,
            snapshot=snapshot_without,
            attribution="external",
            trade_id="fill-isin-1",
            request_time=REQUEST,
            apply=False,
        )
    assert _error_code(missing) == "ISIN_MISSING"

    isin_a = _valid_test_isin(0x8A1)
    isin_b = _valid_test_isin(0x8B2)
    ambiguous_rows = [
        {"symbol": symbol, "isin": isin_a, "settled_shares": 1, "unsettled_shares": 0},
        {"symbol": symbol, "isin": isin_b, "settled_shares": 1, "unsettled_shares": 0},
    ]
    snapshot_ambiguous = auto.snapshot_from_document(
        _snapshot_document(orders=[order], trades=[trade], holdings=ambiguous_rows)
    )
    with pytest.raises(readiness.ReadinessError) as ambiguous:
        auto.auto_reconcile(
            ledger,
            snapshot=snapshot_ambiguous,
            attribution="external",
            trade_id="fill-isin-1",
            request_time=REQUEST,
            apply=False,
        )
    assert _error_code(ambiguous) == "ISIN_AMBIGUOUS"

    one_holding = {
        "symbol": symbol,
        "isin": isin_a,
        "settled_shares": 1,
        "unsettled_shares": 0,
    }
    snapshot_one = auto.snapshot_from_document(
        _snapshot_document(orders=[order], trades=[trade], holdings=[one_holding])
    )
    with pytest.raises(readiness.ReadinessError) as conflict:
        auto.auto_reconcile(
            ledger,
            snapshot=snapshot_one,
            attribution="external",
            trade_id="fill-isin-1",
            request_time=REQUEST,
            isin_map={symbol: isin_b},
            apply=False,
        )
    assert _error_code(conflict) == "ISIN_AMBIGUOUS"


@pytest.mark.parametrize(
    ("order_changes", "trade_changes", "expected_code"),
    [
        ({"exchange": "BSE"}, {"exchange": "BSE"}, "UNSUPPORTED_EXCHANGE"),
        ({"exchange": "NFO"}, {"exchange": "NFO"}, "UNSUPPORTED_EXCHANGE"),
        ({"product": "MIS"}, {"product": "MIS"}, "UNSUPPORTED_PRODUCT"),
        ({"product": "NRML"}, {"product": "NRML"}, "UNSUPPORTED_PRODUCT"),
    ],
)
def test_non_nse_fo_and_intraday_rejected(
    tmp_path, order_changes, trade_changes, expected_code
):
    ledger, _ = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-scope",
        trade_order_id="6001",
        symbol=symbol,
        side="BUY",
        quantity=1,
        filled=1,
        price="10.00",
        **order_changes,
    )
    trade = _raw_trade(
        fill_id="fill-scope-1",
        order_id="6001",
        symbol=symbol,
        side="BUY",
        quantity=1,
        price="10.00",
        **trade_changes,
    )
    snapshot = auto.snapshot_from_document(
        _snapshot_document(orders=[order], trades=[trade], holdings=[holding])
    )
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto.auto_reconcile(
            ledger,
            snapshot=snapshot,
            attribution="strategy",
            allocation="0",
            trade_id="fill-scope-1",
            request_time=REQUEST,
            apply=False,
        )
    assert _error_code(exc_info) == expected_code


def test_stale_incomplete_snapshot_and_private_file_fail_closed(tmp_path):
    ledger, _ = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-fresh",
        trade_order_id="7001",
        symbol=symbol,
        side="BUY",
        quantity=1,
        filled=1,
        price="20.00",
        updated_at="17-Dec-2026 15:30:00",
    )
    trade = _raw_trade(
        fill_id="fill-fresh-1",
        order_id="7001",
        symbol=symbol,
        side="BUY",
        quantity=1,
        price="20.00",
    )
    stale_snapshot = auto.snapshot_from_document(
        _snapshot_document(
            orders=[order],
            trades=[trade],
            holdings=[holding],
            observed_at="2026-12-17T15:45:00+05:30",
        )
    )
    with pytest.raises(readiness.ReadinessError) as stale:
        auto.auto_reconcile(
            ledger,
            snapshot=stale_snapshot,
            attribution="strategy",
            allocation="0",
            trade_id="fill-fresh-1",
            request_time=REQUEST,
            apply=False,
        )
    assert _error_code(stale) == "SNAPSHOT_STALE"

    incomplete_doc = _snapshot_document(
        orders=[order], trades=[trade], holdings=[holding]
    )
    incomplete_doc["sections"]["trades"]["limitations"] = ["PARTIAL"]
    with pytest.raises(readiness.ReadinessError) as incomplete:
        auto.snapshot_from_document(incomplete_doc)
    assert _error_code(incomplete) == "SNAPSHOT_INCOMPLETE"

    public_file = tmp_path / "public-snapshot.json"
    public_file.write_text(
        json.dumps(
            _snapshot_document(orders=[order], trades=[trade], holdings=[holding])
        ),
        encoding="utf-8",
    )
    os.chmod(public_file, 0o644)
    with pytest.raises(readiness.ReadinessError) as unsafe:
        auto.load_snapshot_file(public_file)
    assert _error_code(unsafe) == "SNAPSHOT_FILE_INVALID"


def test_live_read_only_requires_data_root_and_is_decoupled(
    tmp_path, monkeypatch, capsys
):
    ledger, ledger_path = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-live",
        trade_order_id="8001",
        symbol=symbol,
        side="BUY",
        quantity=1,
        filled=1,
        price="30.00",
    )
    trade = _raw_trade(
        fill_id="fill-live-1",
        order_id="8001",
        symbol=symbol,
        side="BUY",
        quantity=1,
        price="30.00",
    )
    snapshot = auto.snapshot_from_document(
        _raw_live_snapshot_document(orders=[order], trades=[trade], holdings=[holding])
    )
    assert snapshot.funds.withdrawable_paise is None
    called: list[dict[str, object]] = []

    def fake_reader(data_root: Path, *, observed_at, expected_account_id=None):
        called.append(
            {
                "data_root": data_root,
                "observed_at": observed_at,
                "expected_account_id": expected_account_id,
            }
        )
        return snapshot

    monkeypatch.setattr(readiness, "read_registered_broker_snapshot", fake_reader)
    funds_path = _write_private_json(
        tmp_path / "funds-evidence.json", _funds_evidence_document()
    )
    base_args = [
        "--live-read-only",
        "--ledger",
        str(ledger_path),
        "--trade-id",
        "fill-live-1",
        "--attribution",
        "strategy",
        "--allocation",
        "0",
        "--request-time",
        REQUEST.isoformat(),
    ]
    # Missing supplementary evidence fails closed before any ledger/broker read.
    before_bytes = ledger_path.read_bytes()
    assert auto.main(base_args) == 2
    assert called == []
    assert ledger_path.read_bytes() == before_bytes
    assert json.loads(capsys.readouterr().out) == {
        "reason": "FUNDS_EVIDENCE_REQUIRED",
        "status": "BLOCKED",
    }
    assert auto.main([*base_args, "--funds-evidence", str(funds_path)]) == 2
    assert called == []
    assert ledger_path.read_bytes() == before_bytes
    assert json.loads(capsys.readouterr().out) == {
        "reason": "DATA_ROOT_REQUIRED",
        "status": "BLOCKED",
    }
    live_args = [
        *base_args,
        "--funds-evidence",
        str(funds_path),
        "--data-root",
        str(tmp_path / "data-root"),
    ]
    assert auto.main(live_args) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "DRY_RUN_OK"
    assert output["apply"] is False
    assert called == [
        {
            "data_root": tmp_path / "data-root",
            "observed_at": REQUEST,
            "expected_account_id": ledger["account_id"],
        }
    ]
    assert ledger_path.read_bytes() == before_bytes


def test_live_strategy_missing_funds_evidence_fails_before_ledger_or_broker(
    tmp_path, monkeypatch, capsys
):
    ledger, ledger_path = _ledger(tmp_path)
    before_bytes = ledger_path.read_bytes()
    called: list[object] = []

    def fake_reader(*args, **kwargs):
        called.append((args, kwargs))
        return auto.snapshot_from_document(
            _raw_live_snapshot_document(orders=[], trades=[], holdings=[])
        )

    monkeypatch.setattr(readiness, "read_registered_broker_snapshot", fake_reader)
    args = [
        "--live-read-only",
        "--data-root",
        str(tmp_path / "data-root"),
        "--ledger",
        str(ledger_path),
        "--trade-id",
        "fill-missing",
        "--attribution",
        "strategy",
        "--allocation",
        "0",
        "--request-time",
        REQUEST.isoformat(),
    ]
    assert auto.main(args) == 2
    assert called == []
    assert ledger_path.read_bytes() == before_bytes
    assert json.loads(capsys.readouterr().out) == {
        "reason": "FUNDS_EVIDENCE_REQUIRED",
        "status": "BLOCKED",
    }


def test_live_strategy_binds_funds_evidence_dry_run_and_apply_idempotently(
    tmp_path, monkeypatch, capsys
):
    ledger, ledger_path = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-live-evidence",
        trade_order_id="8101",
        symbol=symbol,
        side="BUY",
        quantity=1,
        filled=1,
        price="30.00",
    )
    trade = _raw_trade(
        fill_id="fill-live-evidence",
        order_id="8101",
        symbol=symbol,
        side="BUY",
        quantity=1,
        price="30.00",
    )
    raw_snapshot = auto.snapshot_from_document(
        _raw_live_snapshot_document(orders=[order], trades=[trade], holdings=[holding])
    )
    assert raw_snapshot.funds.withdrawable_paise is None
    assert raw_snapshot.funds.semantics is None

    def fake_reader(data_root: Path, *, observed_at, expected_account_id=None):
        assert data_root == tmp_path / "data-root"
        assert observed_at == REQUEST
        assert expected_account_id == ledger["account_id"]
        assert raw_snapshot.funds.withdrawable_paise is None
        return raw_snapshot

    monkeypatch.setattr(readiness, "read_registered_broker_snapshot", fake_reader)
    funds_path = _write_private_json(
        tmp_path / "funds-evidence.json", _funds_evidence_document()
    )
    args = [
        "--live-read-only",
        "--data-root",
        str(tmp_path / "data-root"),
        "--ledger",
        str(ledger_path),
        "--trade-id",
        "fill-live-evidence",
        "--attribution",
        "strategy",
        "--allocation",
        "0",
        "--funds-evidence",
        str(funds_path),
        "--request-time",
        REQUEST.isoformat(),
    ]
    before_bytes = ledger_path.read_bytes()
    assert auto.main(args) == 0
    dry_run = json.loads(capsys.readouterr().out)
    assert dry_run["status"] == "DRY_RUN_OK"
    assert dry_run["ledger_updated"] is False
    assert ledger_path.read_bytes() == before_bytes

    assert auto.main(args + ["--apply"]) == 0
    applied = json.loads(capsys.readouterr().out)
    assert applied["status"] == "APPLIED"
    assert applied["ledger_updated"] is True
    updated_ledger = readiness.load_ledger(ledger_path)
    assert "fill-live-evidence" in updated_ledger["processed_fills"]
    assert readiness.replay_ledger(updated_ledger)["status"] == "REPLAY_MATCH"
    after_apply = ledger_path.read_bytes()
    assert after_apply != before_bytes

    assert auto.main(args + ["--apply"]) == 0
    repeated = json.loads(capsys.readouterr().out)
    assert repeated["status"] == "NO_CHANGES"
    assert repeated["ledger_updated"] is False
    assert [
        result["result"]["status"] for result in repeated["reconciliation_results"]
    ] == ["DUPLICATE_FILL_IGNORED"]
    assert ledger_path.read_bytes() == after_apply


def test_live_strategy_binds_owner_attestation_and_rejects_stale_evidence(
    tmp_path, monkeypatch, capsys
):
    ledger, ledger_path = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-live-owner",
        trade_order_id="8201",
        symbol=symbol,
        side="BUY",
        quantity=1,
        filled=1,
        price="30.00",
    )
    trade = _raw_trade(
        fill_id="fill-live-owner",
        order_id="8201",
        symbol=symbol,
        side="BUY",
        quantity=1,
        price="30.00",
    )
    raw_snapshot = auto.snapshot_from_document(
        _raw_live_snapshot_document(orders=[order], trades=[trade], holdings=[holding])
    )

    def fake_reader(data_root: Path, *, observed_at, expected_account_id=None):
        return raw_snapshot

    monkeypatch.setattr(readiness, "read_registered_broker_snapshot", fake_reader)
    owner_path = _write_private_json(
        tmp_path / "owner-attestation.json", _owner_attestation_document()
    )
    base_args = [
        "--live-read-only",
        "--data-root",
        str(tmp_path / "data-root"),
        "--ledger",
        str(ledger_path),
        "--trade-id",
        "fill-live-owner",
        "--attribution",
        "strategy",
        "--allocation",
        "0",
        "--request-time",
        REQUEST.isoformat(),
    ]
    before_bytes = ledger_path.read_bytes()
    assert auto.main([*base_args, "--owner-attestation", str(owner_path)]) == 0
    owner_output = json.loads(capsys.readouterr().out)
    assert owner_output["status"] == "DRY_RUN_OK"
    assert ledger_path.read_bytes() == before_bytes

    stale_path = _write_private_json(
        tmp_path / "stale-funds.json",
        _funds_evidence_document(statement_date="2026-12-01"),
    )
    assert auto.main([*base_args, "--funds-evidence", str(stale_path)]) == 2
    stale_output = json.loads(capsys.readouterr().out)
    assert stale_output["reason"] == "MANUAL_TRADE_SNAPSHOT_INVALID"
    assert ledger_path.read_bytes() == before_bytes


def test_dry_run_default_apply_requires_flag_and_tariff_marker(tmp_path):
    ledger, ledger_path = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-marker",
        trade_order_id="9001",
        symbol=symbol,
        side="BUY",
        quantity=2,
        filled=2,
        price="60.00",
    )
    trade = _raw_trade(
        fill_id="fill-marker-1",
        order_id="9001",
        symbol=symbol,
        side="BUY",
        quantity=2,
        price="60.00",
    )
    snapshot = auto.snapshot_from_document(
        _snapshot_document(orders=[order], trades=[trade], holdings=[holding])
    )
    ledger_before = ledger_path.read_bytes()
    plan = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="strategy",
        allocation="0",
        trade_id="fill-marker-1",
        request_time=REQUEST,
    )
    assert plan["apply"] is False
    assert plan["status"] == "DRY_RUN_OK"
    assert plan["ledger_would_change"] is True
    assert plan["order"]["estimate_label"] == "ESTIMATED_TARIFF_NOT_CONTRACT_NOTE"
    assert (
        plan["order"]["estimated_charges_paise"]["label"]
        == "ESTIMATED_TARIFF_NOT_CONTRACT_NOTE"
    )
    assert all(
        row["estimate_label"] == "ESTIMATED_TARIFF_NOT_CONTRACT_NOTE"
        for row in plan["fills"]
    )
    assert ledger_path.read_bytes() == ledger_before
    assert "account_id" not in plan


# Keep an explicit marker for the local private snapshot fixture convention.
def test_private_snapshot_serialization_round_trip(tmp_path):
    ledger, _ = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-round",
        trade_order_id="9101",
        symbol=symbol,
        side="BUY",
        quantity=1,
        filled=1,
        price="11.00",
    )
    trade = _raw_trade(
        fill_id="fill-round-1",
        order_id="9101",
        symbol=symbol,
        side="BUY",
        quantity=1,
        price="11.00",
    )
    document = _snapshot_document(orders=[order], trades=[trade], holdings=[holding])
    snapshot = auto.snapshot_from_document(document)
    output = auto.snapshot_to_document(snapshot)
    reparsed = auto.snapshot_from_document(output)
    assert reparsed.account_id == snapshot.account_id
    assert reparsed.trades.rows == snapshot.trades.rows
    assert reparsed.orders.rows == snapshot.orders.rows


def test_external_and_strategy_sells_share_single_dp_debit_and_retry(tmp_path):
    ledger, _ = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    ext_buy_order = _raw_order(
        unique_order_id="order-uuid-ext-buy-0",
        trade_order_id="9200",
        symbol=symbol,
        side="BUY",
        quantity=4,
        filled=4,
        price="119.00",
        updated_at="18-Dec-2026 15:00:00",
    )
    ext_buy_trade = _raw_trade(
        fill_id="fill-ext-buy-0",
        order_id="9200",
        symbol=symbol,
        side="BUY",
        quantity=4,
        price="119.00",
        fill_time="14:59:00",
    )
    ext_order = _raw_order(
        unique_order_id="order-uuid-ext-sell-1",
        trade_order_id="9201",
        symbol=symbol,
        side="SELL",
        quantity=2,
        filled=2,
        price="120.00",
        updated_at="18-Dec-2026 15:10:00",
    )
    ext_trade = _raw_trade(
        fill_id="fill-ext-sell-1",
        order_id="9201",
        symbol=symbol,
        side="SELL",
        quantity=2,
        price="120.00",
        fill_time="15:09:00",
    )
    strat_order = _raw_order(
        unique_order_id="order-uuid-strat-sell-2",
        trade_order_id="9202",
        symbol=symbol,
        side="SELL",
        quantity=2,
        filled=2,
        price="121.00",
        updated_at="18-Dec-2026 15:20:00",
    )
    strat_trade = _raw_trade(
        fill_id="fill-strat-sell-2",
        order_id="9202",
        symbol=symbol,
        side="SELL",
        quantity=2,
        price="121.00",
        fill_time="15:19:00",
    )
    snapshot = auto.snapshot_from_document(
        _snapshot_document(
            orders=[ext_buy_order, ext_order, strat_order],
            trades=[ext_buy_trade, ext_trade, strat_trade],
            holdings=[holding],
        )
    )

    ext_buy_plan = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="external",
        order_id="9200",
        request_time=REQUEST,
        apply=True,
    )
    assert ext_buy_plan["status"] == "APPLIED"
    assert readiness.replay_ledger(ledger)["status"] == "REPLAY_MATCH"

    ext_plan = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="external",
        order_id="9201",
        request_time=REQUEST,
        apply=True,
    )
    assert ext_plan["status"] == "APPLIED"
    assert ext_plan["order"]["dp_debit_applied"] is True
    assert ext_plan["order"]["dp_debit_basis"] == "FIRST_SELL_ORDER_FOR_SESSION_ISIN"
    ext_receipt = ext_plan["fills"][0]["source_receipt"]
    ledger_after_ext = json.dumps(ledger, sort_keys=True)

    strat_plan = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="strategy",
        allocation="0",
        order_id="9202",
        request_time=REQUEST,
        apply=True,
    )
    assert strat_plan["status"] == "APPLIED"
    assert strat_plan["order"]["dp_debit_applied"] is False
    assert (
        strat_plan["order"]["dp_debit_basis"]
        == "DP_DEBIT_ALREADY_RECORDED_FOR_SESSION_ISIN"
    )
    strat_components, strat_total = _estimate_components(24_200, "SELL", False, 2)
    assert strat_plan["order"]["estimated_charges_paise"]["components"] == (
        strat_components
    )
    assert strat_components["demat_paise"] == 0
    assert strat_plan["order"]["estimated_charges_paise"]["total_paise"] == strat_total
    ledger_after_both = json.dumps(ledger, sort_keys=True)

    # Retrying the external sell must reuse DP=True and the identical receipt (no-op).
    ext_retry = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="external",
        order_id="9201",
        request_time=REQUEST,
        apply=True,
    )
    assert ext_retry["status"] == "NO_CHANGES"
    assert ext_retry["ledger_would_change"] is False
    assert ext_retry["order"]["dp_debit_applied"] is True
    assert ext_retry["fills"][0]["source_receipt"] == ext_receipt
    assert json.dumps(ledger, sort_keys=True) == ledger_after_both

    # Retrying the strategy sell must also stay an idempotent no-op with DP=False.
    strat_retry = auto.auto_reconcile(
        ledger,
        snapshot=snapshot,
        attribution="strategy",
        allocation="0",
        order_id="9202",
        request_time=REQUEST,
        apply=True,
    )
    assert strat_retry["status"] == "NO_CHANGES"
    assert strat_retry["order"]["dp_debit_applied"] is False
    assert json.dumps(ledger, sort_keys=True) == ledger_after_both
    assert ledger_after_ext != ledger_after_both


def test_external_sell_unrecognized_receipt_fails_closed(tmp_path):
    ledger, _ = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    isin = str(holding["isin"])
    ledger["external_events"].append(
        {
            "event_id": "external:fill-legacy",
            "lot_id": "external:fill-legacy",
            "trade_id": "fill-legacy",
            "order_id": "9301",
            "managed_by": "EXTERNAL",
            "side": "SELL",
            "symbol": symbol,
            "isin": isin,
            "shares": 1,
            "session": "2026-12-18",
            "price_paise": 12_000,
            "source_receipt": "manual:legacy-non-tariff-receipt",
            "reported_at": "2026-12-18T09:35:00+00:00",
            "product_type": "DELIVERY",
        }
    )
    strat_order = _raw_order(
        unique_order_id="order-uuid-strat-9302",
        trade_order_id="9302",
        symbol=symbol,
        side="SELL",
        quantity=1,
        filled=1,
        price="121.00",
    )
    strat_trade = _raw_trade(
        fill_id="fill-strat-9302",
        order_id="9302",
        symbol=symbol,
        side="SELL",
        quantity=1,
        price="121.00",
    )
    snapshot = auto.snapshot_from_document(
        _snapshot_document(
            orders=[strat_order], trades=[strat_trade], holdings=[holding]
        )
    )
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto.auto_reconcile(
            ledger,
            snapshot=snapshot,
            attribution="strategy",
            allocation="0",
            order_id="9302",
            request_time=REQUEST,
            apply=False,
        )
    assert _error_code(exc_info) == "DP_DEBIT_STATE_AMBIGUOUS"


def _direct_order(**overrides):
    base = {
        "order_id": "order-direct-1",
        "symbol": "SYNEXAMPLE",
        "exchange": "NSE",
        "symbol_token": "tok-syn-direct",
        "side": "SELL",
        "product_type": "DELIVERY",
        "order_type": "LIMIT",
        "status": "COMPLETE",
        "quantity": 1,
        "filled_quantity": 1,
        "pending_quantity": 0,
        "price_paise": 10_000,
    }
    base.update(overrides)
    return base


def _direct_fill(**overrides):
    base = {
        "trade_id": "fill-direct-1",
        "order_id": "order-direct-1",
        "symbol": "SYNEXAMPLE",
        "exchange": "NSE",
        "symbol_token": "tok-syn-direct",
        "side": "SELL",
        "product_type": "DELIVERY",
        "quantity": 1,
        "price_paise": 10_000,
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    ("order_changes", "fill_price_paise", "expected_code"),
    [
        ({"side": "SELL", "price_paise": 10_000}, 9_000, "ORDER_MISMATCH"),
        ({"side": "BUY", "price_paise": 10_000}, 10_001, "ORDER_MISMATCH"),
        ({"side": "SELL", "price_paise": 0}, 10_000, "ORDER_PRICE_MISSING"),
        ({"side": "BUY", "price_paise": 0}, 10_000, "ORDER_PRICE_MISSING"),
    ],
)
def test_limit_sell_floor_and_buy_cap_enforced(
    order_changes, fill_price_paise, expected_code
):
    order = _direct_order(**order_changes)
    fill = _direct_fill(side=order["side"], price_paise=fill_price_paise)
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto._validate_order_group(order, [fill])
    assert _error_code(exc_info) == expected_code


@pytest.mark.parametrize("fill_price_paise", [10_000, 10_500])
def test_limit_sell_at_or_above_floor_accepted(fill_price_paise):
    auto._validate_order_group(
        _direct_order(side="SELL", price_paise=10_000),
        [_direct_fill(side="SELL", price_paise=fill_price_paise)],
    )


def test_market_and_unsupported_order_types():
    auto._validate_order_group(
        _direct_order(
            side="SELL",
            order_type="MARKET",
            price_paise=0,
        ),
        [_direct_fill(side="SELL", price_paise=9_000)],
    )
    auto._validate_order_group(
        _direct_order(
            side="BUY",
            order_type="MARKET",
            price_paise=0,
        ),
        [
            _direct_fill(
                trade_id="fill-buy-market",
                side="BUY",
                price_paise=10_500,
            )
        ],
    )
    for order_type in ("UNKNOWN", None, "AMENDED", "STOPLOSS_LIMIT"):
        with pytest.raises(readiness.ReadinessError) as exc_info:
            auto._validate_order_group(
                _direct_order(order_type=order_type),
                [_direct_fill()],
            )
        assert _error_code(exc_info) == "UNSUPPORTED_ORDER_TYPE"


def test_unknown_order_status_refused_with_explicit_code():
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto._validate_order_group(
            _direct_order(status="UNKNOWN"),
            [_direct_fill()],
        )
    assert _error_code(exc_info) == "ORDER_STATUS_UNKNOWN"


@pytest.mark.parametrize(
    "order_changes",
    [
        {"quantity": 50, "filled_quantity": 51, "pending_quantity": 0},
        {"quantity": 50, "filled_quantity": 10, "pending_quantity": 50},
        {"quantity": 50, "filled_quantity": 40, "pending_quantity": 0},
        {"quantity": 50, "filled_quantity": 50, "pending_quantity": 1},
    ],
)
def test_inconsistent_complete_order_quantities_rejected(order_changes):
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto._validate_order_group(
            _direct_order(**order_changes),
            [_direct_fill(quantity=order_changes["filled_quantity"])],
        )
    assert _error_code(exc_info) == "ORDER_INCOMPLETE"


@pytest.mark.parametrize(
    "order_changes",
    [
        {"quantity": 50, "filled_quantity": "51", "pending_quantity": 0},
        {"quantity": 50, "filled_quantity": "10", "pending_quantity": 50},
        {"quantity": 50, "filled_quantity": "1.5", "pending_quantity": "48.5"},
        {"quantity": "50.5", "filled_quantity": "50.5", "pending_quantity": 0},
    ],
)
def test_fractional_or_malformed_snapshot_order_quantities_fail_closed(
    order_changes,
):
    order = _direct_order(**order_changes)
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto._validate_order_group(order, [_direct_fill(quantity=1)])
    assert _error_code(exc_info) in {"SNAPSHOT_SCHEMA_INVALID", "ORDER_INCOMPLETE"}

    raw = dict(
        _raw_order(
            unique_order_id="order-uuid-bad-qty",
            trade_order_id="9401",
            symbol="SYNEXAMPLE",
            side="SELL",
            quantity=1,
            filled=1,
            price="100.00",
        )
    )
    for key in ("quantity", "filledshares", "unfilledshares", "orderstatus"):
        if key == "quantity":
            raw[key] = str(order_changes["quantity"])
        elif key == "filledshares":
            raw[key] = str(order_changes["filled_quantity"])
        elif key == "unfilledshares":
            raw[key] = str(order_changes["pending_quantity"])
        else:
            raw[key] = "complete"
    document = _snapshot_document(
        orders=[raw], trades=[], holdings=[_base_holding(_ledger_minimal())]
    )
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto.snapshot_from_document(document)
    assert _error_code(exc_info) in {"SNAPSHOT_SCHEMA_INVALID", "ORDER_INCOMPLETE"}


def _ledger_minimal():
    # Lightweight helper avoiding private ledger writes for schema rejection tests.
    return readiness.synthetic_demo_fixture()[0]


def test_cancelled_order_missing_filled_is_not_inferred_as_full_fill():
    raw = dict(
        _raw_order(
            unique_order_id="order-uuid-cancelled",
            trade_order_id="9402",
            symbol="SYNEXAMPLE",
            side="SELL",
            quantity=50,
            filled=50,
            price="100.00",
            status="cancelled",
        )
    )
    raw["filledshares"] = None
    raw["unfilledshares"] = "0"
    document = _snapshot_document(
        orders=[raw], trades=[], holdings=[_base_holding(_ledger_minimal())]
    )
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto.snapshot_from_document(document)
    assert _error_code(exc_info) == "SNAPSHOT_SCHEMA_INVALID"


def test_live_unknown_order_type_and_status_refused_end_to_end(tmp_path):
    ledger, _ = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    live_order = _raw_order(
        unique_order_id="order-uuid-live-unknown",
        trade_order_id="9403",
        symbol=symbol,
        side="SELL",
        quantity=1,
        filled=1,
        price="120.00",
    )
    live_order["ordertype"] = None
    live_order["orderstatus"] = ""
    live_order["status"] = ""
    trade = _raw_trade(
        fill_id="fill-live-unknown",
        order_id="9403",
        symbol=symbol,
        side="SELL",
        quantity=1,
        price="120.00",
    )
    snapshot = auto.snapshot_from_document(
        _snapshot_document(orders=[live_order], trades=[trade], holdings=[holding])
    )
    assert snapshot.orders.rows[0]["order_type"] == "UNKNOWN"
    assert snapshot.orders.rows[0]["status"] == "UNKNOWN"
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto.auto_reconcile(
            ledger,
            snapshot=snapshot,
            attribution="external",
            trade_id="fill-live-unknown",
            request_time=REQUEST,
            apply=False,
        )
    assert _error_code(exc_info) == "ORDER_STATUS_UNKNOWN"


def _snapshot_for_order_tests(
    orders: list[dict[str, object]],
    trades: list[dict[str, object]],
):
    return auto.snapshot_from_document(
        _snapshot_document(
            orders=orders,
            trades=trades,
            holdings=[_base_holding(_ledger_minimal())],
        )
    )


@pytest.mark.parametrize(
    ("base_changes", "alias_changes"),
    [
        ({}, {"status": "CANCELLED"}),
        ({}, {"orderstatus": "CANCELLED", "status": "COMPLETE"}),
        ({}, {"order_type": "MARKET"}),
        ({}, {"ordertype": "MARKET", "order_type": "LIMIT"}),
        ({}, {"filled_quantity": "0"}),
        ({}, {"filledshares": "0", "filled_quantity": "1"}),
        ({"status": "open", "filled": 0}, {"pending_quantity": "0"}),
        (
            {"status": "open", "filled": 0},
            {"unfilledshares": "0", "pending_quantity": "1"},
        ),
        ({}, {"price_paise": "9999"}),
        ({}, {"price": "99.99", "price_paise": "10000"}),
        ({}, {"limit_price": "99.99"}),
        ({}, {"price": "99.99", "limit_price": "100.00"}),
    ],
)
def test_conflicting_order_aliases_rejected_in_snapshot(base_changes, alias_changes):
    kwargs = {
        "unique_order_id": "order-uuid-alias-conflict",
        "trade_order_id": "9601",
        "symbol": "SYNEXAMPLE",
        "side": "SELL",
        "quantity": 1,
        "filled": 1,
        "price": "100.00",
    }
    kwargs.update(base_changes)
    order = _raw_order(**kwargs)
    order.update(alias_changes)
    with pytest.raises(readiness.ReadinessError) as exc_info:
        _snapshot_for_order_tests([order], [])
    assert _error_code(exc_info) == "SNAPSHOT_SCHEMA_INVALID"


@pytest.mark.parametrize(
    "alias_changes",
    [
        {"orderstatus": "CANCELLED"},
        {"status": "CANCELLED", "orderstatus": "COMPLETE"},
        {"ordertype": "MARKET"},
        {"order_type": "MARKET", "ordertype": "LIMIT"},
        {"filledshares": "0"},
        {"filled_quantity": "0", "filledshares": "1"},
        {"unfilledshares": "1"},
        {"pending_quantity": "1", "unfilledshares": "0"},
        {"price": "99.99"},
        {"limit_price": "99.99"},
    ],
)
def test_direct_order_validation_rejects_conflicting_aliases(alias_changes):
    order = _direct_order()
    order.update(alias_changes)
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto._validate_order_group(order, [_direct_fill()])
    assert _error_code(exc_info) == "SNAPSHOT_SCHEMA_INVALID"


def test_direct_order_validation_accepts_equivalent_aliases():
    order = _direct_order()
    order.update(
        status=" complete ",
        orderstatus="COMPLETE",
        order_type=" limit ",
        ordertype="LIMIT",
        filled_quantity=1,
        filledshares="1.0",
        pending_quantity=0,
        unfilledshares="0",
        price_paise=10_000,
        price="100.00",
        limit_price="100.0",
    )
    fill = _direct_fill(price_paise=10_000, fillprice="100.00", price="100")
    auto._validate_order_group(order, [fill])


def test_direct_order_validation_rejects_conflicting_fill_price_aliases():
    fill = _direct_fill(price_paise=10_000, fillprice="99.99")
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto._validate_order_group(_direct_order(), [fill])
    assert _error_code(exc_info) == "SNAPSHOT_SCHEMA_INVALID"


def test_equivalent_order_aliases_accepted_in_snapshot_and_validator():
    order = _raw_order(
        unique_order_id="order-uuid-alias-equivalent",
        trade_order_id="9602",
        symbol="SYNEXAMPLE",
        side="SELL",
        quantity=1,
        filled=1,
        price="100.00",
    )
    order.update(
        status=" complete ",
        order_type=" limit ",
        filled_quantity="1.0",
        pending_quantity=0,
        price_paise=10_000,
        limit_price="100.0",
        limit_price_paise=10_000,
        trigger_price="0",
        trigger_price_paise=0,
        average_fill_price="100.0",
        average_fill_price_paise=10_000,
    )
    trade = _raw_trade(
        fill_id="fill-alias-equivalent",
        order_id="9602",
        symbol="SYNEXAMPLE",
        side="SELL",
        quantity=1,
        price="100.00",
    )
    trade.update(price_paise=10_000, price="100.0")
    snapshot = _snapshot_for_order_tests([order], [trade])
    row = snapshot.orders.rows[0]
    assert row["status"] == "COMPLETE"
    assert row["order_type"] == "LIMIT"
    assert row["quantity"] == 1
    assert row["filled_quantity"] == 1
    assert row["pending_quantity"] == 0
    assert row["price_paise"] == 10_000
    assert row["trigger_price_paise"] is None
    assert row["average_fill_price_paise"] == 10_000
    assert snapshot.trades.rows[0]["price_paise"] == 10_000
    auto._validate_order_group(row, snapshot.trades.rows)


def test_blank_order_alias_fallbacks_preserved_in_snapshot():
    order = _raw_order(
        unique_order_id="order-uuid-alias-blank",
        trade_order_id="9603",
        symbol="SYNEXAMPLE",
        side="SELL",
        quantity=1,
        filled=1,
        price="100.00",
    )
    order.update(
        status="",
        order_type=None,
        filled_quantity="",
        pending_quantity=None,
        price_paise=None,
        limit_price="",
    )
    snapshot = _snapshot_for_order_tests([order], [])
    row = snapshot.orders.rows[0]
    assert row["status"] == "COMPLETE"
    assert row["order_type"] == "LIMIT"
    assert row["filled_quantity"] == 1
    assert row["pending_quantity"] == 0
    assert row["price_paise"] == 10_000


def test_astra_status_alias_conflict_with_missing_filled_cannot_derive_fill():
    order = _raw_order(
        unique_order_id="order-uuid-status-conflict",
        trade_order_id="9604",
        symbol="SYNEXAMPLE",
        side="SELL",
        quantity=1,
        filled=1,
        price="100.00",
    )
    order["orderstatus"] = "CANCELLED"
    order["status"] = "COMPLETE"
    order.pop("filledshares")
    order["unfilledshares"] = "0"
    trade = _raw_trade(
        fill_id="fill-status-conflict",
        order_id="9604",
        symbol="SYNEXAMPLE",
        side="SELL",
        quantity=1,
        price="100.00",
    )
    with pytest.raises(readiness.ReadinessError) as exc_info:
        _snapshot_for_order_tests([order], [trade])
    assert _error_code(exc_info) == "SNAPSHOT_SCHEMA_INVALID"


def test_astra_order_type_alias_conflict_cannot_bypass_sell_limit():
    order = _raw_order(
        unique_order_id="order-uuid-type-conflict",
        trade_order_id="9605",
        symbol="SYNEXAMPLE",
        side="SELL",
        quantity=1,
        filled=1,
        price="100.00",
    )
    order["order_type"] = "MARKET"
    trade = _raw_trade(
        fill_id="fill-type-conflict",
        order_id="9605",
        symbol="SYNEXAMPLE",
        side="SELL",
        quantity=1,
        price="90.00",
    )
    with pytest.raises(readiness.ReadinessError) as exc_info:
        _snapshot_for_order_tests([order], [trade])
    assert _error_code(exc_info) == "SNAPSHOT_SCHEMA_INVALID"


def test_zero_total_order_quantity_rejected_in_auto_paths():
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto._validate_order_group(
            _direct_order(quantity=0, filled_quantity=0, pending_quantity=0),
            [],
        )
    assert _error_code(exc_info) == "ORDER_INCOMPLETE"

    order = _raw_order(
        unique_order_id="order-uuid-zero-total",
        trade_order_id="9606",
        symbol="SYNEXAMPLE",
        side="SELL",
        quantity=0,
        filled=0,
        price="100.00",
    )
    with pytest.raises(readiness.ReadinessError) as exc_info:
        _snapshot_for_order_tests([order], [])
    assert _error_code(exc_info) == "SNAPSHOT_SCHEMA_INVALID"


@pytest.mark.parametrize("status", ["cancelled", "rejected", "expired", "failed"])
def test_terminal_order_missing_pending_quantity_rejected_in_snapshot(status):
    order = _raw_order(
        unique_order_id="order-uuid-terminal-no-pending",
        trade_order_id="9607",
        symbol="SYNEXAMPLE",
        side="SELL",
        quantity=1,
        filled=0,
        price="100.00",
        status=status,
    )
    order.pop("unfilledshares")
    with pytest.raises(readiness.ReadinessError) as exc_info:
        _snapshot_for_order_tests([order], [])
    assert _error_code(exc_info) == "SNAPSHOT_SCHEMA_INVALID"


@pytest.mark.parametrize(
    "order_changes",
    [
        {"status_message": "Order modified"},
        {"status": "MODIFY_PENDING"},
        {"parent_order_id": "gtt-parent-synthetic-1"},
    ],
)
def test_explicit_amendment_evidence_fails_closed_with_structured_code(
    order_changes,
):
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto._validate_order_group(
            _direct_order(**order_changes),
            [_direct_fill()],
        )
    assert _error_code(exc_info) == "ORDER_REVISION_UNVERIFIED"


def test_fill_after_order_update_time_fails_closed_as_unverified_revision():
    order = _direct_order(
        quantity=2,
        filled_quantity=2,
        pending_quantity=0,
        price_paise=10_000,
        reported_at="2026-12-18T15:30:00+05:30",
    )
    fills = [
        _direct_fill(
            trade_id="fill-before-update",
            quantity=1,
            price_paise=10_000,
            reported_at="2026-12-18T15:00:00+05:30",
        ),
        _direct_fill(
            trade_id="fill-after-update",
            quantity=1,
            price_paise=10_000,
            reported_at="2026-12-18T15:40:00+05:30",
        ),
    ]
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto._validate_order_group(order, fills)
    assert _error_code(exc_info) == "ORDER_REVISION_UNVERIFIED"


def test_direct_order_raw_update_timestamp_fill_after_fails_closed():
    order = _direct_order(
        quantity=2,
        filled_quantity=2,
        pending_quantity=0,
        price_paise=10_000,
    )
    order.pop("reported_at", None)
    order["updatetime"] = "2026-12-18T15:30:00+05:30"
    fills = [
        _direct_fill(
            trade_id="fill-before-update",
            quantity=1,
            price_paise=10_000,
            reported_at="2026-12-18T15:00:00+05:30",
        ),
        _direct_fill(
            trade_id="fill-after-update",
            quantity=1,
            price_paise=10_000,
            reported_at="2026-12-18T15:40:00+05:30",
        ),
    ]
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto._validate_order_group(order, fills)
    assert _error_code(exc_info) == "ORDER_REVISION_UNVERIFIED"


@pytest.mark.parametrize(
    ("side", "violating_price", "compliant_price"),
    [("SELL", 9_900, 10_000), ("BUY", 10_100, 10_000)],
)
def test_partial_fills_straddling_current_limit_fail_closed_as_revision(
    side, violating_price, compliant_price
):
    order = _direct_order(
        side=side,
        quantity=2,
        filled_quantity=2,
        pending_quantity=0,
        price_paise=10_000,
    )
    fills = [
        _direct_fill(
            trade_id="fill-violating",
            side=side,
            quantity=1,
            price_paise=violating_price,
        ),
        _direct_fill(
            trade_id="fill-compliant",
            side=side,
            quantity=1,
            price_paise=compliant_price,
        ),
    ]
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto._validate_order_group(order, fills)
    assert _error_code(exc_info) == "ORDER_REVISION_UNVERIFIED"


@pytest.mark.parametrize(
    ("side", "fill_prices"),
    [("SELL", [9_900, 9_800]), ("BUY", [10_100, 10_200])],
)
def test_all_fills_violating_limit_without_amendment_evidence_still_mismatch(
    side, fill_prices
):
    order = _direct_order(
        side=side,
        quantity=2,
        filled_quantity=2,
        pending_quantity=0,
        price_paise=10_000,
    )
    fills = [
        _direct_fill(
            trade_id=f"fill-violating-{index}",
            side=side,
            quantity=1,
            price_paise=price,
        )
        for index, price in enumerate(fill_prices)
    ]
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto._validate_order_group(order, fills)
    assert _error_code(exc_info) == "ORDER_MISMATCH"


def test_raw_amendment_text_fails_closed_without_mutating_ledger(tmp_path):
    ledger, _ = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-amend-text",
        trade_order_id="9608",
        symbol=symbol,
        side="SELL",
        quantity=1,
        filled=1,
        price="100.00",
    )
    order["text"] = "Order modified"
    trade = _raw_trade(
        fill_id="fill-amend-text",
        order_id="9608",
        symbol=symbol,
        side="SELL",
        quantity=1,
        price="100.00",
    )
    snapshot = auto.snapshot_from_document(
        _snapshot_document(orders=[order], trades=[trade], holdings=[holding])
    )
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto.auto_reconcile(
            ledger,
            snapshot=snapshot,
            attribution="external",
            trade_id="fill-amend-text",
            request_time=REQUEST,
            apply=False,
        )
    assert _error_code(exc_info) == "ORDER_REVISION_UNVERIFIED"
    assert symbol not in str(exc_info.value)
    assert "order-uuid-amend-text" not in str(exc_info.value)
    assert json.dumps(ledger, sort_keys=True) == before


def test_raw_amended_limit_partial_fills_before_and_after_price_change_fail_closed(
    tmp_path,
):
    ledger, _ = _ledger(tmp_path)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-amend-limit",
        trade_order_id="9609",
        symbol=symbol,
        side="SELL",
        quantity=2,
        filled=2,
        price="100.00",
    )
    trades = [
        _raw_trade(
            fill_id="fill-amend-before",
            order_id="9609",
            symbol=symbol,
            side="SELL",
            quantity=1,
            price="95.00",
            fill_time="15:10:00",
        ),
        _raw_trade(
            fill_id="fill-amend-after",
            order_id="9609",
            symbol=symbol,
            side="SELL",
            quantity=1,
            price="100.00",
            fill_time="15:20:00",
        ),
    ]
    snapshot = auto.snapshot_from_document(
        _snapshot_document(orders=[order], trades=trades, holdings=[holding])
    )
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError) as exc_info:
        auto.auto_reconcile(
            ledger,
            snapshot=snapshot,
            attribution="external",
            trade_id="fill-amend-before",
            request_time=REQUEST,
            apply=False,
        )
    assert _error_code(exc_info) == "ORDER_REVISION_UNVERIFIED"
    assert json.dumps(ledger, sort_keys=True) == before


def _run_probe(
    tmp_path,
    *,
    order_mutator=None,
    trade_mutator=None,
):
    case_dir = tmp_path / f"probe-{len(list(tmp_path.glob('probe-*')))}"
    case_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    ledger, _ = _ledger(case_dir)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-probe",
        trade_order_id="9701",
        symbol=symbol,
        side="SELL",
        quantity=1,
        filled=1,
        price="100.00",
    )
    trade = _raw_trade(
        fill_id="fill-probe-1",
        order_id="9701",
        symbol=symbol,
        side="SELL",
        quantity=1,
        price="100.00",
    )
    base_snapshot = auto.snapshot_from_document(
        _snapshot_document(
            orders=[dict(order)], trades=[dict(trade)], holdings=[holding]
        )
    )
    if order_mutator is not None:
        order_mutator(order, symbol)
    if trade_mutator is not None:
        trade_mutator(trade, symbol)
    snapshot = replace(
        base_snapshot,
        orders=readiness.SectionRead(status="OK", rows=(order,)),
        trades=readiness.SectionRead(status="OK", rows=(trade,)),
    )
    before = json.dumps(ledger, sort_keys=True)
    result = None
    error: readiness.ReadinessError | None = None
    try:
        result = auto.auto_reconcile(
            ledger,
            snapshot=snapshot,
            attribution="strategy",
            allocation="0",
            trade_id="fill-probe-1",
            request_time=REQUEST,
            apply=False,
        )
    except readiness.ReadinessError as exc:
        error = exc
    assert json.dumps(ledger, sort_keys=True) == before
    return ledger, holding, symbol, order, trade, result, error


def _direct_probe_document(holding, order, trade):
    return _snapshot_document(orders=[order], trades=[trade], holdings=[holding])


def test_parent_alias_masking_conflict_roundtrip_and_auto_reconcile(tmp_path):
    ledger, holding, _symbol, order, trade, result, error = _run_probe(
        tmp_path,
        order_mutator=lambda o, _s: o.update(parentorderid="parent-syn-1"),
    )
    assert result is None
    assert error is not None
    assert error.code == "ORDER_REVISION_UNVERIFIED"
    snapshot = auto.snapshot_from_document(
        _direct_probe_document(holding, order, trade)
    )
    assert snapshot.orders.rows[0]["parent_order_id"] == "parent-syn-1"
    output = auto.snapshot_to_document(snapshot)
    json.dumps(output)
    reparsed = auto.snapshot_from_document(output)
    assert reparsed.orders.rows == snapshot.orders.rows
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError) as replays:
        auto.auto_reconcile(
            ledger,
            snapshot=reparsed,
            attribution="external",
            trade_id="fill-probe-1",
            request_time=REQUEST,
            apply=False,
        )
    assert _error_code(replays) == "ORDER_REVISION_UNVERIFIED"
    assert json.dumps(ledger, sort_keys=True) == before

    for nullish in (None, ""):
        _ledger_result, _holding, _symbol, _order, _trade, result, error = _run_probe(
            tmp_path,
            order_mutator=lambda o, _s, nullish=nullish: o.update(
                parentorderid="parent-syn-1", parent_order_id=nullish
            ),
        )
        assert result is None
        assert error is not None and error.code == "ORDER_REVISION_UNVERIFIED"

    _ledger_result, _holding, _symbol, _order, _trade, result, error = _run_probe(
        tmp_path,
        order_mutator=lambda o, _s: o.update(
            parent_order_id="parent-syn-1", parentorderid="parent-syn-1"
        ),
    )
    assert result is None
    assert error is not None and error.code == "ORDER_REVISION_UNVERIFIED"

    for first, second in (("parent-a", "parent-b"), ("parent-b", "parent-a")):
        (
            _ledger_result,
            holding_case,
            _symbol,
            order_case,
            trade_case,
            result,
            error,
        ) = _run_probe(
            tmp_path,
            order_mutator=lambda o, _s, first=first, second=second: o.update(
                parent_order_id=first, parentorderid=second
            ),
        )
        assert result is None
        assert error is not None and error.code == "SNAPSHOT_SCHEMA_INVALID"
        with pytest.raises(readiness.ReadinessError) as direct:
            auto.snapshot_from_document(
                _direct_probe_document(holding_case, order_case, trade_case)
            )
        assert _error_code(direct) == "SNAPSHOT_SCHEMA_INVALID"


def test_order_timestamp_alias_masking_equivalence_and_distinct_exchtime(tmp_path):
    _l, _h, _s, order, trade, result, error = _run_probe(
        tmp_path,
        order_mutator=lambda o, _s: o.update(updatetime="18-Dec-2026 15:00:00"),
        trade_mutator=lambda t, _s: t.update(filltime="15:10:00"),
    )
    assert result is None
    assert error is not None and error.code == "ORDER_REVISION_UNVERIFIED"

    _l, _h, _s, order, trade, result, error = _run_probe(
        tmp_path,
        order_mutator=lambda o, _s: o.update(
            updatetime="18-Dec-2026 15:00:00",
            reported_at="2026-12-18T16:00:00+05:30",
        ),
        trade_mutator=lambda t, _s: t.update(filltime="15:10:00"),
    )
    assert result is None
    assert error is not None and error.code == "SNAPSHOT_SCHEMA_INVALID"

    _l, _h, _s, order, trade, result, error = _run_probe(
        tmp_path,
        order_mutator=lambda o, _s: o.update(
            updatetime="18-Dec-2026 16:00:00",
            reported_at="2026-12-18T15:00:00+05:30",
        ),
        trade_mutator=lambda t, _s: t.update(filltime="15:10:00"),
    )
    assert result is None
    assert error is not None and error.code == "SNAPSHOT_SCHEMA_INVALID"

    _l, _h, _s, order, trade, result, error = _run_probe(
        tmp_path,
        order_mutator=lambda o, _s: o.update(
            updatetime="18-Dec-2026 15:00:00", reported_at=None
        ),
        trade_mutator=lambda t, _s: t.update(filltime="15:10:00"),
    )
    assert result is None
    assert error is not None and error.code == "ORDER_REVISION_UNVERIFIED"

    ledger, holding, _s, order, trade, result, error = _run_probe(
        tmp_path,
        order_mutator=lambda o, _s: o.update(
            updatetime="18-Dec-2026 15:00:00",
            reported_at="2026-12-18T09:30:00Z",
        ),
        trade_mutator=lambda t, _s: t.update(filltime="15:10:00"),
    )
    assert result is None
    assert error is not None and error.code == "ORDER_REVISION_UNVERIFIED"
    snapshot = auto.snapshot_from_document(
        _direct_probe_document(holding, order, trade)
    )
    assert snapshot.orders.rows[0]["reported_at"] == "2026-12-18T09:30:00+00:00"
    roundtrip = auto.snapshot_from_document(
        json.loads(json.dumps(auto.snapshot_to_document(snapshot)))
    )
    assert roundtrip.orders.rows == snapshot.orders.rows
    before = json.dumps(ledger, sort_keys=True)
    with pytest.raises(readiness.ReadinessError) as replayed:
        auto.auto_reconcile(
            ledger,
            snapshot=roundtrip,
            attribution="strategy",
            allocation="0",
            trade_id="fill-probe-1",
            request_time=REQUEST,
            apply=False,
        )
    assert _error_code(replayed) == "ORDER_REVISION_UNVERIFIED"
    assert json.dumps(ledger, sort_keys=True) == before

    _l, holding, _s, order, trade, result, error = _run_probe(
        tmp_path,
        order_mutator=lambda o, _s: o.update(
            updatetime="18-Dec-2026 15:30:00",
            exchtime="18-Dec-2026 14:00:00",
        ),
        trade_mutator=lambda t, _s: t.update(filltime="15:10:00"),
    )
    assert error is None and result is not None
    assert result["status"] == "DRY_RUN_OK"
    snapshot = auto.snapshot_from_document(
        _direct_probe_document(holding, order, trade)
    )
    assert snapshot.orders.rows[0]["reported_at"] == "2026-12-18T15:30:00+05:30"


def test_trade_timestamp_alias_masking_equivalence_and_date_context(tmp_path):
    _l, _h, _s, _order, _trade, result, error = _run_probe(
        tmp_path,
        trade_mutator=lambda t, _s: t.update(filltime="15:40:00"),
    )
    assert result is None
    assert error is not None and error.code == "ORDER_REVISION_UNVERIFIED"

    _l, _h, _s, order, trade, result, error = _run_probe(
        tmp_path,
        trade_mutator=lambda t, _s: t.update(
            filltime="15:40:00", reported_at="2026-12-18T15:00:00+05:30"
        ),
    )
    assert result is None
    assert error is not None and error.code == "SNAPSHOT_SCHEMA_INVALID"

    _l, _h, _s, order, trade, result, error = _run_probe(
        tmp_path,
        trade_mutator=lambda t, _s: t.update(
            filltime="15:00:00", reported_at="2026-12-18T15:40:00+05:30"
        ),
    )
    assert result is None
    assert error is not None and error.code == "SNAPSHOT_SCHEMA_INVALID"

    _l, _h, _s, _order, _trade, result, error = _run_probe(
        tmp_path,
        trade_mutator=lambda t, _s: t.update(filltime="15:40:00", reported_at=None),
    )
    assert result is None
    assert error is not None and error.code == "ORDER_REVISION_UNVERIFIED"

    _l, _h, _s, order, trade, result, error = _run_probe(
        tmp_path,
        trade_mutator=lambda t, _s: t.update(
            filltime="15:40:00", reported_at="2026-12-18T10:10:00Z"
        ),
    )
    assert result is None
    assert error is not None and error.code == "ORDER_REVISION_UNVERIFIED"

    _l, _h, _s, _order, _trade, result, error = _run_probe(
        tmp_path,
        trade_mutator=lambda t, _s: t.update(
            filltime="15:40:00", reported_at="2026-12-17T15:40:00+05:30"
        ),
    )
    assert result is None
    assert error is not None and error.code == "SNAPSHOT_SCHEMA_INVALID"

    _l, holding, _s, order, trade, result, error = _run_probe(
        tmp_path,
        trade_mutator=lambda t, _s: t.update(
            filltime="15:20:00", reported_at="2026-12-18T09:50:00Z"
        ),
    )
    assert error is None and result is not None
    assert result["status"] == "DRY_RUN_OK"
    snapshot = auto.snapshot_from_document(
        _direct_probe_document(holding, order, trade)
    )
    assert snapshot.trades.rows[0]["reported_at"] == "2026-12-18T09:50:00+00:00"


@pytest.mark.parametrize(
    "trade_mutator",
    [
        lambda t, _s: t.update(quantity="2"),
        lambda t, _s: t.update(quantity="1", fillsize="2"),
        lambda t, _s: t.update(side="SELL", transactiontype="BUY"),
        lambda t, _s: t.update(side="BUY", transactiontype="SELL"),
        lambda t, _s: t.update(product_type="INTRADAY"),
        lambda t, _s: t.update(product_type="DELIVERY", producttype="INTRADAY"),
        lambda t, _s: t.update(symbol="OTHER"),
        lambda t, s: t.update(symbol=s, tradingsymbol="OTHER-EQ"),
        lambda t, _s: t.update(
            symboltoken="tok-a",
            symbol_token="tok-b",  # noqa: S106 - synthetic token
        ),
        lambda t, _s: t.update(
            symboltoken="tok-b",
            symbol_token="tok-a",  # noqa: S106 - synthetic token
        ),
        lambda t, _s: t.update(trade_id="other", fillid="fill-probe-1"),
        lambda t, _s: t.update(trade_id="fill-probe-1", fillid="other"),
        lambda t, _s: t.update(order_id="other", orderid="9701"),
        lambda t, _s: t.update(order_id="9701", orderid="other"),
        lambda t, _s: t.update(price_paise="9999"),
        lambda t, _s: t.update(price_paise="10000", fillprice="99.00"),
        lambda t, _s: t.update(tradevalue="99.99"),
        lambda t, _s: t.update(trade_value_paise="9999"),
        lambda t, _s: t.update(tradevalue="100.00", trade_value_paise="9999"),
        lambda t, _s: t.update(trade_value_paise="10000", tradevalue="99.99"),
        lambda t, _s: t.update(reported_at="2026-12-18T15:00:00+05:30"),
        lambda t, _s: t.update(
            reported_at="2026-12-18T15:20:00+05:30", filltime="15:21:00"
        ),
        lambda t, _s: t.update(tradevalue="100.005"),
        lambda t, _s: t.update(fillprice="100.005"),
        lambda t, _s: t.update(quantity="1.5"),
    ],
)
def test_trade_alias_conflicts_rejected_through_snapshot_and_auto(
    tmp_path, trade_mutator
):
    _l, holding, _s, order, trade, result, error = _run_probe(
        tmp_path, trade_mutator=trade_mutator
    )
    assert result is None
    assert error is not None and error.code == "SNAPSHOT_SCHEMA_INVALID"
    with pytest.raises(readiness.ReadinessError) as direct:
        auto.snapshot_from_document(_direct_probe_document(holding, order, trade))
    assert _error_code(direct) == "SNAPSHOT_SCHEMA_INVALID"


def test_trade_order_linkage_mismatch_rejected(tmp_path):
    _l, holding, _s, order, trade, result, error = _run_probe(
        tmp_path,
        trade_mutator=lambda t, _s: t.update(orderid="9999"),
    )
    assert result is None
    assert error is not None and error.code == "SNAPSHOT_SCHEMA_INVALID"
    with pytest.raises(readiness.ReadinessError) as direct:
        auto.snapshot_from_document(_direct_probe_document(holding, order, trade))
    assert _error_code(direct) == "SNAPSHOT_SCHEMA_INVALID"
    with pytest.raises(readiness.ReadinessError) as direct_group:
        auto._validate_order_group(
            _direct_order(), [_direct_fill(order_id="different-order")]
        )
    assert _error_code(direct_group) == "ORDER_MISMATCH"


def test_equivalent_trade_aliases_missing_value_and_roundtrip(tmp_path):
    def mutate_trade(trade, symbol):
        trade.update(
            quantity="1.0",
            side=" sell ",
            product_type="DELIVERY",
            symbol=symbol,
            symbol_token="tok-syn-1",  # noqa: S106 - synthetic token
            symboltoken="tok-syn-1",
            trade_id="fill-probe-1",
            order_id="9701",
            price_paise="10000",
            price="100.0",
            trade_value_paise="10000",
            tradevalue="100.00",
            reported_at="2026-12-18T09:50:00Z",
        )

    _l, holding, _s, order, trade, result, error = _run_probe(
        tmp_path, trade_mutator=mutate_trade
    )
    assert error is None and result is not None
    assert result["status"] == "DRY_RUN_OK"
    snapshot = auto.snapshot_from_document(
        _direct_probe_document(holding, order, trade)
    )
    row = snapshot.trades.rows[0]
    assert row["trade_id"] == "fill-probe-1"
    assert row["order_id"] == "9701"
    assert row["quantity"] == 1
    assert row["price_paise"] == 10_000
    assert row["trade_value_paise"] == 10_000
    assert row["reported_at"] == "2026-12-18T09:50:00+00:00"
    output = auto.snapshot_to_document(snapshot)
    json.dumps(output)
    assert auto.snapshot_from_document(output).trades.rows == snapshot.trades.rows

    _l, holding, _s, order, trade, result, error = _run_probe(
        tmp_path,
        trade_mutator=lambda t, _s: t.pop("tradevalue"),
    )
    assert error is None and result is not None
    assert result["status"] == "DRY_RUN_OK"
    snapshot = auto.snapshot_from_document(
        _direct_probe_document(holding, order, trade)
    )
    assert snapshot.trades.rows[0]["trade_value_paise"] is None


def test_trade_gross_value_exact_decimal_math_in_auto_snapshot():
    holding = _base_holding(_ledger_minimal())
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-gross",
        trade_order_id="9702",
        symbol=symbol,
        side="SELL",
        quantity=3,
        filled=3,
        price="33.33",
    )
    trade = _raw_trade(
        fill_id="fill-gross-1",
        order_id="9702",
        symbol=symbol,
        side="SELL",
        quantity=3,
        price="33.33",
    )
    trade["tradevalue"] = "99.99"
    accepted = auto.snapshot_from_document(
        _snapshot_document(orders=[order], trades=[trade], holdings=[holding])
    )
    assert accepted.trades.rows[0]["trade_value_paise"] == 9_999
    for bad_value in ("100.00", "99.999"):
        bad = dict(trade, tradevalue=bad_value)
        with pytest.raises(readiness.ReadinessError) as error:
            auto.snapshot_from_document(
                _snapshot_document(orders=[order], trades=[bad], holdings=[holding])
            )
        assert _error_code(error) == "SNAPSHOT_SCHEMA_INVALID"


def test_fractional_weighted_averageprice_preserved_and_roundtrip_in_auto(tmp_path):
    _l, holding, _s, order, trade, result, error = _run_probe(
        tmp_path,
        order_mutator=lambda o, _s: o.update(
            averageprice="100.125",
            average_fill_price="100.125",
            average_fill_price_paise="10012.5",
        ),
    )
    assert error is None and result is not None
    assert result["status"] == "DRY_RUN_OK"
    snapshot = auto.snapshot_from_document(
        _direct_probe_document(holding, order, trade)
    )
    assert snapshot.orders.rows[0]["average_fill_price_paise"] == Decimal("10012.5")
    output = auto.snapshot_to_document(snapshot)
    json.dumps(output)
    reparsed = auto.snapshot_from_document(output)
    assert reparsed.orders.rows == snapshot.orders.rows

    for updates in (
        {"averageprice": "100.125", "average_fill_price_paise": "10012.4"},
        {"averageprice": "100.125", "average_fill_price": "100126"},
    ):
        _l, _holding, _s, _order, _trade, result, error = _run_probe(
            tmp_path,
            order_mutator=lambda o, _s, updates=updates: o.update(updates),
        )
        assert result is None
        assert error is not None and error.code == "SNAPSHOT_SCHEMA_INVALID"

    auto._validate_order_group(
        _direct_order(averageprice="100.125"),
        [_direct_fill()],
    )
    with pytest.raises(readiness.ReadinessError) as bad_price:
        auto._validate_order_group(
            _direct_order(price_paise="10000.5"),
            [_direct_fill()],
        )
    assert _error_code(bad_price) == "SNAPSHOT_SCHEMA_INVALID"


def _adapter_client(holding, order_record, trade_record):
    class _Client:
        def funds_evidence(self):
            return SimpleNamespace(
                available=Decimal("1000000.00"),
                net=Decimal("1000000.00"),
                payout=Decimal("0"),
            )

        @staticmethod
        def _empty():
            return SimpleNamespace(rows=(), limitations=())

        def holdings(self):
            return SimpleNamespace(
                rows=(
                    SimpleNamespace(
                        symbol=str(holding["symbol"]) + "-EQ",
                        quantity=Decimal("50"),
                        t1_quantity=Decimal("0"),
                        isin=holding["isin"],
                    ),
                ),
                limitations=(),
            )

        def positions(self):
            return self._empty()

        def orders(self):
            return SimpleNamespace(rows=(order_record,), limitations=())

        def trades(self):
            return SimpleNamespace(rows=(trade_record,), limitations=())

        def gtt_rules(self):
            return self._empty()

    return _Client()


def _direct_path_reconcile(ledger, holding, order, trade):
    before = json.dumps(ledger, sort_keys=True)
    result = None
    error: readiness.ReadinessError | None = None
    try:
        snapshot = auto.snapshot_from_document(
            _snapshot_document(orders=[order], trades=[trade], holdings=[holding])
        )
        result = auto.auto_reconcile(
            ledger,
            snapshot=snapshot,
            attribution="strategy",
            allocation="0",
            trade_id="fill-probe-1",
            request_time=REQUEST,
            apply=False,
        )
    except readiness.ReadinessError as exc:
        error = exc
    assert json.dumps(ledger, sort_keys=True) == before
    return result, error


def _adapter_path_reconcile(ledger, holding, order, trade):
    before = json.dumps(ledger, sort_keys=True)
    result = None
    error: readiness.ReadinessError | PortfolioError | None = None
    try:
        order_record, _order_limitations = angel_one._order_row(order)
        trade_record, _trade_limitations = angel_one._trade_row(trade)
        client = _adapter_client(holding, order_record, trade_record)
        adapter_snapshot = readiness.snapshot_from_angel_one_client(
            client,
            account_id=ACCOUNT_ID,
            observed_at=OBSERVED,
            funds_semantics={
                "available_includes_unsettled_credits": False,
                "available_includes_blocked": False,
                "available_includes_reservations": False,
                "available_includes_borrowings": False,
                "available_includes_collateral": False,
            },
            returned_account_ids=(),
        )
        document = json.loads(json.dumps(auto.snapshot_to_document(adapter_snapshot)))
        normalized = auto.snapshot_from_document(document)
        result = auto.auto_reconcile(
            ledger,
            snapshot=normalized,
            attribution="external",
            trade_id="fill-probe-1",
            request_time=REQUEST,
            apply=False,
        )
    except (readiness.ReadinessError, PortfolioError) as exc:
        error = exc
    assert json.dumps(ledger, sort_keys=True) == before
    return result, error


def _paired_timestamp_fixture(tmp_path, *, order_updates=None, trade_updates=None):
    case_dir = tmp_path / f"paired-{len(list(tmp_path.glob('paired-*')))}"
    case_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    ledger, _ = _ledger(case_dir)
    holding = _base_holding(ledger)
    symbol = str(holding["symbol"])
    order = _raw_order(
        unique_order_id="order-uuid-probe",
        trade_order_id="9701",
        symbol=symbol,
        side="BUY",
        quantity=1,
        filled=1,
        price="100.00",
    )
    trade = _raw_trade(
        fill_id="fill-probe-1",
        order_id="9701",
        symbol=symbol,
        side="BUY",
        quantity=1,
        price="100.00",
    )
    if order_updates:
        order.update(order_updates)
    if trade_updates:
        trade.update(trade_updates)
    return ledger, holding, order, trade


def test_paired_paths_wrong_session_date_rejected_and_equivalent_accepted(tmp_path):
    ledger, holding, order, trade = _paired_timestamp_fixture(
        tmp_path,
        trade_updates={
            "filltime": "15:20:00",
            "reported_at": "2026-12-17T15:20:00+05:30",
        },
    )
    direct_result, direct_error = _direct_path_reconcile(ledger, holding, order, trade)
    adapter_result, adapter_error = _adapter_path_reconcile(
        ledger, holding, order, trade
    )
    assert direct_result is None and direct_error is not None
    assert direct_error.code == "SNAPSHOT_SCHEMA_INVALID"
    assert adapter_result is None and adapter_error is not None
    assert getattr(adapter_error, "code", None) == "SNAPSHOT_SCHEMA_INVALID"

    for reported_at in (
        "2026-12-18T15:20:00+05:30",
        "2026-12-18T09:50:00Z",
    ):
        ledger_case, holding_case, order_case, trade_case = _paired_timestamp_fixture(
            tmp_path,
            trade_updates={
                "filltime": "15:20:00",
                "reported_at": reported_at,
            },
        )
        direct_ok, direct_none = _direct_path_reconcile(
            ledger_case, holding_case, order_case, trade_case
        )
        adapter_ok, adapter_none = _adapter_path_reconcile(
            ledger_case, holding_case, order_case, trade_case
        )
        assert direct_none is None and direct_ok is not None
        assert direct_ok["status"] == "DRY_RUN_OK"
        assert adapter_none is None and adapter_ok is not None
        assert adapter_ok["status"] == "DRY_RUN_OK"


def test_paired_paths_offset_contradictions_rejected_and_equivalent_accepted(
    tmp_path,
):
    contradictions = (
        {
            "filltime": "15:20:00+05:30",
            "reported_at": "15:20:00+00:00",
        },
        {
            "filltime": "15:20:00",
            "reported_at": "15:20:00+00:00",
        },
        {
            "filltime": "15:20:00",
            "reported_at": "2026-12-18T15:20:00-05:00",
        },
    )
    for trade_updates in contradictions:
        ledger, holding, order, trade = _paired_timestamp_fixture(
            tmp_path, trade_updates=trade_updates
        )
        direct_result, direct_error = _direct_path_reconcile(
            ledger, holding, order, trade
        )
        adapter_result, adapter_error = _adapter_path_reconcile(
            ledger, holding, order, trade
        )
        assert direct_result is None and direct_error is not None
        assert direct_error.code == "SNAPSHOT_SCHEMA_INVALID"
        assert adapter_result is None and adapter_error is not None
        assert getattr(adapter_error, "code", None) in {
            "MALFORMED_RESPONSE",
            "SNAPSHOT_SCHEMA_INVALID",
        }

    controls = (
        {
            "filltime": "15:20:00+05:30",
            "reported_at": "15:20:00+05:30",
        },
        {
            "filltime": "15:20:00+05:30",
            "reported_at": "09:50:00+00:00",
        },
        {
            "filltime": "15:20:00",
            "reported_at": None,
        },
    )
    for trade_updates in controls:
        ledger, holding, order, trade = _paired_timestamp_fixture(
            tmp_path, trade_updates=trade_updates
        )
        direct_result, direct_error = _direct_path_reconcile(
            ledger, holding, order, trade
        )
        adapter_result, adapter_error = _adapter_path_reconcile(
            ledger, holding, order, trade
        )
        assert direct_error is None and direct_result is not None
        assert direct_result["status"] == "DRY_RUN_OK"
        assert adapter_error is None and adapter_result is not None
        assert adapter_result["status"] == "DRY_RUN_OK"


def test_paired_paths_reported_at_precedes_exchtime_when_updatetime_missing(
    tmp_path,
):
    ledger, holding, order, trade = _paired_timestamp_fixture(
        tmp_path,
        order_updates={
            "updatetime": "",
            "reported_at": "2026-12-18T15:00:00+05:30",
            "exchtime": "2026-12-18T15:30:00+05:30",
        },
        trade_updates={"filltime": "15:20:00"},
    )
    direct_result, direct_error = _direct_path_reconcile(ledger, holding, order, trade)
    adapter_result, adapter_error = _adapter_path_reconcile(
        ledger, holding, order, trade
    )
    assert direct_result is None and direct_error is not None
    assert direct_error.code == "ORDER_REVISION_UNVERIFIED"
    assert adapter_result is None and adapter_error is not None
    assert getattr(adapter_error, "code", None) == "ORDER_REVISION_UNVERIFIED"

    ledger_case, holding_case, order_case, trade_case = _paired_timestamp_fixture(
        tmp_path,
        order_updates={
            "updatetime": "",
            "reported_at": "2026-12-18T15:30:00+05:30",
            "exchtime": "2026-12-18T15:00:00+05:30",
        },
        trade_updates={"filltime": "15:20:00"},
    )
    direct_ok, direct_none = _direct_path_reconcile(
        ledger_case, holding_case, order_case, trade_case
    )
    adapter_ok, adapter_none = _adapter_path_reconcile(
        ledger_case, holding_case, order_case, trade_case
    )
    assert direct_none is None and direct_ok is not None
    assert direct_ok["status"] == "DRY_RUN_OK"
    assert adapter_none is None and adapter_ok is not None
    assert adapter_ok["status"] == "DRY_RUN_OK"


@pytest.mark.parametrize(
    ("label", "time_only", "full_datetime", "accepted"),
    [
        (
            "incorrect_session_date",
            "15:20:00",
            "2026-12-17T15:20:00+05:30",
            False,
        ),
        (
            "valid_same_session_datetime",
            "15:20:00",
            "2026-12-18T15:20:00+05:30",
            True,
        ),
        (
            "equivalent_utc_ist_datetime",
            "15:20:00",
            "2026-12-18T09:50:00Z",
            True,
        ),
        (
            "valid_offset_conversion_crossing_midnight",
            "00:10:00+05:30",
            "2026-12-17T18:40:00Z",
            True,
        ),
        (
            "contradictory_offset_conversion_crossing_midnight",
            "18:40:00+00:00",
            "2026-12-18T00:10:00+05:30",
            False,
        ),
    ],
)
@pytest.mark.parametrize(
    "full_in_filltime",
    [False, True],
    ids=["full_in_reported_at", "full_in_filltime"],
)
def test_paired_paths_timestamp_alias_directions(
    tmp_path, label, time_only, full_datetime, accepted, full_in_filltime
):
    trade_updates = (
        {"filltime": full_datetime, "reported_at": time_only}
        if full_in_filltime
        else {"filltime": time_only, "reported_at": full_datetime}
    )
    ledger, holding, order, trade = _paired_timestamp_fixture(
        tmp_path, trade_updates=trade_updates
    )
    direct_result, direct_error = _direct_path_reconcile(ledger, holding, order, trade)
    adapter_result, adapter_error = _adapter_path_reconcile(
        ledger, holding, order, trade
    )
    if accepted:
        assert direct_error is None and direct_result is not None
        assert direct_result["status"] == "DRY_RUN_OK"
        assert adapter_error is None and adapter_result is not None
        assert adapter_result["status"] == "DRY_RUN_OK"
    else:
        assert direct_result is None and direct_error is not None
        assert direct_error.code == "SNAPSHOT_SCHEMA_INVALID"
        assert adapter_result is None and adapter_error is not None
        assert getattr(adapter_error, "code", None) in {
            "SNAPSHOT_SCHEMA_INVALID",
            "MALFORMED_RESPONSE",
        }
