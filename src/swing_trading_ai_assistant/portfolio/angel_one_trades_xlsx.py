"""Offline Angel One Trades and Charges report importer (XLSX and CSV).

Reads an Angel One ``Trades_History`` report from bounded stdlib-only XLSX or
CSV bytes, validates every monetary value in exact integer paise, rolls
zero-quantity charge-split rows onto their order, recognizes brought-forward
``(BF)`` non-equity balance rows, and emits a deterministic report bound to
the SHA-256 digest of the input bytes.

It never writes a ledger, never calls a broker API, never fabricates a trade
time, and never prompts for ownership confirmation on non-equity activity:
non-equity rows are always classified ``EXTERNAL`` with ``allocation: null``
under the standing PR #660 rule.  Equity cash-delivery rows remain
unattributed until an explicit authorised reconciliation step.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, cast

from .errors import PortfolioError
from .statement_common import (
    EQUITY_CASH_DELIVERY_CLASSIFICATION,
    EXTERNAL_CLASSIFICATION,
    MAX_ID_LENGTH,
    UNATTRIBUTED_EQUITY_ATTRIBUTION,
    HeaderField,
    HeaderLayout,
    StatementArgumentParser,
    canonical_json,
    classify_trade_row,
    execute_cli,
    extract_field_value,
    find_header_row,
    normalize_header,
    parse_date_only,
    parse_paise_exact,
    parse_quantity_exact,
    read_statement_input,
    read_statement_sheets,
    read_xlsx_workbook,
    sanitize_text,
    sha256_hex,
    summarize_header_rows,
    validate_row_widths,
    write_private_json,
)

TRADES_REPORT_SCHEMA: Final = "angel-one-trades-report@v1"
TRADES_XLSX_SCHEMA: Final = TRADES_REPORT_SCHEMA
RECONCILIATION_FEED_SCHEMA: Final = "angel-one-trades-history-reconciliation-feed@v1"
RECEIPT_PREFIX: Final = "angel-one-trades-report-sha256:"
SOURCE_FORMAT_LABEL: Final = "ANGEL_ONE_TRADES_AND_CHARGES"

CORE_REQUIRED_COLUMNS: Final[tuple[str, ...]] = (
    "Scrip/Contract",
    "Buy/Sell",
    "Buy Price",
    "Sell Price",
    "Quantity",
    "Brokerage",
    "STT",
    "Sebi Tax",
    "Exchange Turnover Charges",
    "Stamp Duty",
    "Other Charges",
    "IPFT Charges",
    "Order Type",
    "Segment",
    "Exchange",
    "Order ID",
    "Trade ID",
    "Date",
)
REQUIRED_COLUMNS: Final[tuple[str, ...]] = (
    "Scrip/Contract",
    "Buy/Sell",
    "Buy Price",
    "Sell Price",
    "Quantity",
    "Brokerage",
    "GST",
    "STT",
    "Sebi Tax",
    "Exchange Turnover Charges",
    "Stamp Duty",
    "Other Charges",
    "IPFT Charges",
    "Order Type",
    "Segment",
    "Exchange",
    "Order ID",
    "Trade ID",
    "Date",
)
GST_SOURCE_COLUMNS: Final[tuple[str, ...]] = ("GST", "CGST", "SGST", "IGST")
FEE_COLUMN_KEYS: Final[tuple[tuple[str, str], ...]] = (
    ("Brokerage", "brokerage_paise"),
    ("GST", "gst_paise"),
    ("STT", "stt_paise"),
    ("Sebi Tax", "sebi_tax_paise"),
    ("Exchange Turnover Charges", "exchange_turnover_charges_paise"),
    ("Stamp Duty", "stamp_duty_paise"),
    ("Other Charges", "other_charges_paise"),
    ("IPFT Charges", "ipft_charges_paise"),
)
FEE_BREAKDOWN_KEYS: Final[tuple[str, ...]] = tuple(key for _, key in FEE_COLUMN_KEYS)
CANONICAL_FEE_KEYS: Final[tuple[str, ...]] = (
    "brokerage_paise",
    "stt_paise",
    "gst_paise",
    "stamp_paise",
    "sebi_exchange_paise",
    "other_paise",
)
_PRODUCT_COLUMN_ALIASES: Final[frozenset[str]] = frozenset(
    {
        "product",
        "product type",
        "producttype",
        "delivery",
        "delivery type",
        "trade type",
    }
)
_HEADER_FIELDS: Final[tuple[HeaderField, ...]] = tuple(
    HeaderField(name=column, aliases=(column,), required=True)
    for column in CORE_REQUIRED_COLUMNS
) + tuple(
    HeaderField(name=column, aliases=(column,), required=False)
    for column in GST_SOURCE_COLUMNS
)


@dataclass(frozen=True)
class _ParsedFields:
    scrip: str
    side: str
    order_type: str
    segment: str
    exchange: str
    classification: str
    quantity: int
    fee_breakdown: dict[str, int]
    buy_price_paise: int
    sell_price_paise: int
    session: str
    order_id: str
    trade_id: str


def _first_product(row: Sequence[str], product_columns: Sequence[int]) -> str:
    for column in product_columns:
        if column < len(row) and row[column].strip():
            return sanitize_text(row[column])
    return ""


def _parse_fee_breakdown(row: Sequence[str], layout: HeaderLayout) -> dict[str, int]:
    breakdown: dict[str, int] = {}
    for column, key in FEE_COLUMN_KEYS:
        if column == "GST":
            breakdown[key] = sum(
                parse_paise_exact(
                    extract_field_value(row, layout, source), allow_blank=True
                )
                for source in GST_SOURCE_COLUMNS
            )
        else:
            breakdown[key] = parse_paise_exact(
                extract_field_value(row, layout, column), allow_blank=True
            )
    return breakdown


def _parse_row_fields(
    row: Sequence[str],
    layout: HeaderLayout,
    product_columns: Sequence[int],
) -> _ParsedFields:
    scrip = sanitize_text(extract_field_value(row, layout, "Scrip/Contract"))
    if not scrip:
        raise PortfolioError("MALFORMED_RESPONSE", "required trade field is missing")
    side = extract_field_value(row, layout, "Buy/Sell").strip().upper()
    if side not in {"BUY", "SELL"}:
        raise PortfolioError("MALFORMED_RESPONSE", "side must be BUY or SELL")
    order_type = sanitize_text(extract_field_value(row, layout, "Order Type"))
    segment_raw = sanitize_text(extract_field_value(row, layout, "Segment"))
    exchange_raw = sanitize_text(extract_field_value(row, layout, "Exchange"))
    classification, segment, exchange = classify_trade_row(
        segment=segment_raw,
        exchange=exchange_raw,
        product=_first_product(row, product_columns),
        order_type=order_type,
    )
    quantity = parse_quantity_exact(
        extract_field_value(row, layout, "Quantity"), allow_zero=True
    )
    return _ParsedFields(
        scrip=scrip,
        side=side,
        order_type=order_type,
        segment=segment,
        exchange=exchange,
        classification=classification,
        quantity=quantity,
        fee_breakdown=_parse_fee_breakdown(row, layout),
        buy_price_paise=parse_paise_exact(
            extract_field_value(row, layout, "Buy Price"), allow_blank=True
        ),
        sell_price_paise=parse_paise_exact(
            extract_field_value(row, layout, "Sell Price"), allow_blank=True
        ),
        session=parse_date_only(extract_field_value(row, layout, "Date")),
        order_id=sanitize_text(
            extract_field_value(row, layout, "Order ID"), max_length=MAX_ID_LENGTH
        ),
        trade_id=sanitize_text(
            extract_field_value(row, layout, "Trade ID"), max_length=MAX_ID_LENGTH
        ),
    )


def _is_brought_forward(fields: _ParsedFields, total_fees: int) -> bool:
    return (
        not fields.order_id
        and not fields.trade_id
        and total_fees == 0
        and fields.classification == EXTERNAL_CLASSIFICATION
        and fields.scrip.casefold().endswith("(bf)")
    )


def _ownership_fields(classification: str) -> dict[str, object]:
    external = classification == EXTERNAL_CLASSIFICATION
    return {
        "classification": classification,
        "attribution": (None if external else UNATTRIBUTED_EQUITY_ATTRIBUTION),
        "allocation": None,
        "managed_by": EXTERNAL_CLASSIFICATION if external else None,
        "ownership_confirmation_required": False,
    }


def _append_brought_forward(
    fields: _ParsedFields,
    side_price: int,
    brought_forward_rows: list[dict[str, object]],
) -> None:
    brought_forward_rows.append(
        {
            "scrip": fields.scrip,
            "side": fields.side,
            "order_type": fields.order_type,
            "segment": fields.segment,
            "exchange": fields.exchange,
            **_ownership_fields(fields.classification),
            "is_fill": False,
            "session": fields.session,
            "quantity": fields.quantity,
            "price_paise": side_price,
            "fee_breakdown_paise": dict(fields.fee_breakdown),
            "total_fees_paise": 0,
            "reason": "BROUGHT_FORWARD_BALANCE_ROW",
        }
    )


def _append_split_row(
    fields: _ParsedFields,
    total_fees: int,
    split_rows: list[dict[str, object]],
) -> None:
    if not fields.order_id:
        raise PortfolioError(
            "MALFORMED_RESPONSE",
            "zero-quantity charge row has no matching order id",
        )
    if fields.trade_id:
        raise PortfolioError(
            "MALFORMED_RESPONSE",
            "zero-quantity charge row must not carry a trade id",
        )
    if total_fees <= 0:
        raise PortfolioError(
            "MALFORMED_RESPONSE",
            "zero-quantity charge row must carry a positive charge",
        )
    split_rows.append(
        {
            "order_id": fields.order_id,
            "scrip": fields.scrip,
            "side": fields.side,
            "order_type": fields.order_type,
            "segment": fields.segment,
            "exchange": fields.exchange,
            **_ownership_fields(fields.classification),
            "is_fill": False,
            "session": fields.session,
            "fee_breakdown_paise": dict(fields.fee_breakdown),
            "total_fees_paise": total_fees,
        }
    )


def _append_executed_trade(
    fields: _ParsedFields,
    side_price: int,
    trades: list[dict[str, object]],
    seen_trade_ids: set[str],
) -> None:
    if not fields.order_id:
        raise PortfolioError("MALFORMED_RESPONSE", "executed trade is missing order id")
    if not fields.trade_id:
        raise PortfolioError("MALFORMED_RESPONSE", "executed trade is missing trade id")
    if fields.trade_id in seen_trade_ids:
        raise PortfolioError("MALFORMED_RESPONSE", "duplicate trade id in report")
    seen_trade_ids.add(fields.trade_id)
    if side_price <= 0:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "executed trade is missing its side price"
        )
    trades.append(
        {
            "trade_id": fields.trade_id,
            "order_id": fields.order_id,
            "scrip": fields.scrip,
            "side": fields.side,
            "order_type": fields.order_type,
            "segment": fields.segment,
            "exchange": fields.exchange,
            **_ownership_fields(fields.classification),
            "is_fill": True,
            "session": fields.session,
            "quantity": fields.quantity,
            "price_paise": side_price,
            "gross_paise": side_price * fields.quantity,
            "own_fee_breakdown_paise": dict(fields.fee_breakdown),
            "allocated_fee_split_paise": dict.fromkeys(FEE_BREAKDOWN_KEYS, 0),
        }
    )


def _append_parsed_row(
    fields: _ParsedFields,
    trades: list[dict[str, object]],
    split_rows: list[dict[str, object]],
    brought_forward_rows: list[dict[str, object]],
    seen_trade_ids: set[str],
) -> None:
    side_price = (
        fields.buy_price_paise if fields.side == "BUY" else fields.sell_price_paise
    )
    total_fees = sum(fields.fee_breakdown.values())
    if _is_brought_forward(fields, total_fees):
        _append_brought_forward(fields, side_price, brought_forward_rows)
        return
    if fields.quantity == 0:
        _append_split_row(fields, total_fees, split_rows)
        return
    _append_executed_trade(fields, side_price, trades, seen_trade_ids)


def _parse_data_rows(
    rows: Sequence[Sequence[str]],
    header_index: int,
    layout: HeaderLayout,
    product_columns: Sequence[int],
) -> tuple[
    list[dict[str, object]],
    list[dict[str, object]],
    list[dict[str, object]],
]:
    trades: list[dict[str, object]] = []
    split_rows: list[dict[str, object]] = []
    brought_forward_rows: list[dict[str, object]] = []
    seen_trade_ids: set[str] = set()
    for row in rows[header_index + 1 :]:
        if not any(cell.strip() for cell in row):
            continue
        fields = _parse_row_fields(row, layout, product_columns)
        _append_parsed_row(
            fields, trades, split_rows, brought_forward_rows, seen_trade_ids
        )
    return trades, split_rows, brought_forward_rows


def _gst_source_present(layout: HeaderLayout) -> bool:
    return any(layout.columns.get(column) for column in GST_SOURCE_COLUMNS)


def _product_columns(
    header: Sequence[str],
) -> list[int]:
    return [
        index
        for index, raw in enumerate(header)
        if normalize_header(raw) in _PRODUCT_COLUMN_ALIASES
    ]


def _find_table_header(
    rows: Sequence[Sequence[str]],
) -> tuple[int, HeaderLayout, list[int], dict[str, object]]:
    header_index, layout = find_header_row(rows, _HEADER_FIELDS)
    if not _gst_source_present(layout):
        raise PortfolioError(
            "UNSUPPORTED_SCHEMA", "required statement column is missing"
        )
    return (
        header_index,
        layout,
        _product_columns(rows[header_index]),
        summarize_header_rows(rows[:header_index]),
    )


def _locate_table(
    sheets: Sequence[tuple[str, list[list[str]]]],
) -> tuple[
    list[list[str]],
    int,
    HeaderLayout,
    list[int],
    dict[str, object],
]:
    first_error: PortfolioError | None = None
    for _name, sheet_rows in sheets:
        try:
            header_index, layout, products, summary = _find_table_header(sheet_rows)
        except PortfolioError as exc:
            if exc.code == "UNSUPPORTED_SCHEMA":
                if first_error is None:
                    first_error = exc
                continue
            raise
        return sheet_rows, header_index, layout, products, summary
    if first_error is not None:
        raise first_error
    raise PortfolioError("UNSUPPORTED_SCHEMA", "statement table header not found")


def _canonical_fee_fields(fee_breakdown: Mapping[str, int]) -> dict[str, int]:
    return {
        "brokerage_paise": int(fee_breakdown["brokerage_paise"]),
        "stt_paise": int(fee_breakdown["stt_paise"]),
        "gst_paise": int(fee_breakdown["gst_paise"]),
        "stamp_paise": int(fee_breakdown["stamp_duty_paise"]),
        "sebi_exchange_paise": (
            int(fee_breakdown["sebi_tax_paise"])
            + int(fee_breakdown["exchange_turnover_charges_paise"])
        ),
        "other_paise": (
            int(fee_breakdown["other_charges_paise"])
            + int(fee_breakdown["ipft_charges_paise"])
        ),
    }


def _allocate_paise(total: int, weights: Sequence[int]) -> list[int]:
    if total <= 0:
        return [0 for _ in weights]
    total_weight = sum(weights)
    if total_weight <= 0:
        raise PortfolioError("MALFORMED_RESPONSE", "fee allocation requires quantity")
    base = [total * weight // total_weight for weight in weights]
    remainder = total - sum(base)
    ranking = sorted(
        range(len(weights)),
        key=lambda index: (-(total * weights[index] % total_weight), index),
    )
    for index in ranking[:remainder]:
        base[index] += 1
    return base


def _register_orders(
    trades: Sequence[dict[str, object]],
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    records: list[dict[str, Any]] = []
    orders: dict[str, dict[str, Any]] = {}
    for trade in trades:
        record: dict[str, Any] = {
            **trade,
            "allocated_fee_breakdown_paise": dict.fromkeys(FEE_BREAKDOWN_KEYS, 0),
        }
        records.append(record)
        order_id = str(trade["order_id"])
        order = orders.get(order_id)
        if order is None:
            orders[order_id] = {
                "order_id": order_id,
                "scrip": trade["scrip"],
                "side": trade["side"],
                "order_type": trade["order_type"],
                "segment": trade["segment"],
                "exchange": trade["exchange"],
                "classification": trade["classification"],
                "allocation": None,
                "managed_by": trade["managed_by"],
                "ownership_confirmation_required": False,
                "session": trade["session"],
                "trades": [record],
                "split_rows": [],
            }
            continue
        _assert_order_identity(order, trade)
        cast("list[dict[str, Any]]", order["trades"]).append(record)
    return records, orders


def _assert_order_identity(
    order: Mapping[str, object], row: Mapping[str, object]
) -> None:
    for key in (
        "scrip",
        "side",
        "segment",
        "exchange",
        "classification",
        "session",
        "order_type",
    ):
        if order[key] != row[key]:
            raise PortfolioError(
                "MALFORMED_RESPONSE",
                "rows sharing an order id disagree on order identity or side",
            )


def _attach_split_rows(
    orders: dict[str, dict[str, Any]],
    split_rows: Sequence[dict[str, object]],
) -> None:
    for split_row in split_rows:
        order_id = str(split_row["order_id"])
        order = orders.get(order_id)
        if order is None:
            raise PortfolioError(
                "MALFORMED_RESPONSE",
                "zero-quantity charge row has no matching order id",
            )
        _assert_order_identity(order, split_row)
        cast("list[dict[str, Any]]", order["split_rows"]).append(dict(split_row))


def _apply_order_fees(
    order: dict[str, Any],
) -> tuple[str | None, list[int]]:
    order_trades = cast("list[dict[str, Any]]", order["trades"])
    split_rows = cast("list[dict[str, Any]]", order["split_rows"])
    split_breakdown = {
        key: sum(
            int(cast("Mapping[str, Any]", row["fee_breakdown_paise"])[key])
            for row in split_rows
        )
        for key in FEE_BREAKDOWN_KEYS
    }
    if any(split_breakdown.values()):
        if len(order_trades) == 1:
            for key, amount in split_breakdown.items():
                order_trades[0]["allocated_fee_breakdown_paise"][key] += amount
            allocation_method: str | None = "EXACT_SINGLE_FILL_ORDER"
        else:
            quantities = [int(row["quantity"]) for row in order_trades]
            allocations = {
                key: _allocate_paise(amount, quantities)
                for key, amount in split_breakdown.items()
            }
            for index, target in enumerate(order_trades):
                for key, values in allocations.items():
                    target["allocated_fee_breakdown_paise"][key] += values[index]
            allocation_method = "PROPORTIONAL_BY_QUANTITY_LARGEST_REMAINDER"
    else:
        allocation_method = None
    return allocation_method, [int(row["quantity"]) for row in order_trades]


def _finalize_trade_fees(
    trade: dict[str, Any],
) -> tuple[dict[str, int], int, int]:
    own = cast("Mapping[str, Any]", trade["own_fee_breakdown_paise"])
    allocated = cast("Mapping[str, Any]", trade["allocated_fee_breakdown_paise"])
    fee_breakdown = {
        key: int(own[key]) + int(allocated[key]) for key in FEE_BREAKDOWN_KEYS
    }
    total_fees = sum(fee_breakdown.values())
    gross = int(trade["gross_paise"])
    net_cash = -(gross + total_fees) if trade["side"] == "BUY" else gross - total_fees
    trade["fee_breakdown_paise"] = fee_breakdown
    trade["allocated_fee_split_paise"] = int(
        sum(cast("Mapping[str, Any]", trade["allocated_fee_breakdown_paise"]).values())
    )
    trade["total_fees_paise"] = total_fees
    trade["net_cash_paise"] = net_cash
    return fee_breakdown, total_fees, net_cash


def _orders_fee_conflict(
    order: Mapping[str, Any],
    order_fee_breakdown: Mapping[str, int],
) -> bool:
    order_trades = cast("list[dict[str, Any]]", order["trades"])
    order_total = sum(order_fee_breakdown.values())
    order_gross = sum(int(trade["gross_paise"]) for trade in order_trades)
    order_net = sum(int(trade["net_cash_paise"]) for trade in order_trades)
    expected_net = (
        -(order_gross + order_total)
        if order["side"] == "BUY"
        else order_gross - order_total
    )
    return order_net != expected_net


def _normalize_orders(
    orders: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    normalized_orders: list[dict[str, object]] = []
    normalized_trades: list[dict[str, object]] = []
    for order in orders.values():
        allocation_method, _quantities = _apply_order_fees(order)
        order_trades = cast("list[dict[str, Any]]", order["trades"])
        for trade in order_trades:
            _finalize_trade_fees(trade)
        order_fee_breakdown = {
            key: sum(
                int(cast("Mapping[str, int]", trade["fee_breakdown_paise"])[key])
                for trade in order_trades
            )
            for key in FEE_BREAKDOWN_KEYS
        }
        if _orders_fee_conflict(order, order_fee_breakdown):
            raise PortfolioError(
                "MALFORMED_RESPONSE", "order cash total did not reconcile"
            )
        total_fees = sum(order_fee_breakdown.values())
        canonical_fees = _canonical_fee_fields(order_fee_breakdown)
        normalized_orders.append(
            {
                "order_id": order["order_id"],
                "scrip": order["scrip"],
                "side": order["side"],
                "order_type": order["order_type"],
                "segment": order["segment"],
                "exchange": order["exchange"],
                **{
                    "classification": order["classification"],
                    "attribution": (
                        None
                        if order["classification"] == EXTERNAL_CLASSIFICATION
                        else UNATTRIBUTED_EQUITY_ATTRIBUTION
                    ),
                    "allocation": None,
                    "managed_by": order["managed_by"],
                    "ownership_confirmation_required": False,
                },
                "session": order["session"],
                "trade_ids": [trade["trade_id"] for trade in order_trades],
                "fill_count": len(order_trades),
                "quantity": sum(int(trade["quantity"]) for trade in order_trades),
                "gross_paise": sum(int(trade["gross_paise"]) for trade in order_trades),
                "notional_paise": sum(
                    int(trade["gross_paise"]) for trade in order_trades
                ),
                "fee_breakdown_paise": order_fee_breakdown,
                **canonical_fees,
                "total_fees_paise": total_fees,
                "total_fee_paise": total_fees,
                "fees_complete": True,
                "fee_scope": "PER_FILL",
                "fee_components_complete": True,
                "net_cash_paise": sum(
                    int(trade["net_cash_paise"]) for trade in order_trades
                ),
                "net_cash_effect_paise": sum(
                    int(trade["net_cash_paise"]) for trade in order_trades
                ),
                "fee_split_row_count": len(
                    cast("list[dict[str, Any]]", order["split_rows"])
                ),
                "fee_split_allocation_method": allocation_method,
                "settlement_date": None,
            }
        )
        normalized_trades.extend(_normalize_trade_rows(order_trades))
    return normalized_orders, normalized_trades


def _normalize_trade_rows(
    order_trades: Sequence[dict[str, Any]],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for trade in order_trades:
        fee_breakdown = cast("Mapping[str, int]", trade["fee_breakdown_paise"])
        canonical_fees = _canonical_fee_fields(fee_breakdown)
        total_fees = int(trade["total_fees_paise"])
        rows.append(
            {
                "trade_id": trade["trade_id"],
                "order_id": trade["order_id"],
                "scrip": trade["scrip"],
                "side": trade["side"],
                "order_type": trade["order_type"],
                "segment": trade["segment"],
                "exchange": trade["exchange"],
                **{
                    "classification": trade["classification"],
                    "attribution": (
                        None
                        if trade["classification"] == EXTERNAL_CLASSIFICATION
                        else UNATTRIBUTED_EQUITY_ATTRIBUTION
                    ),
                    "allocation": None,
                    "managed_by": trade["managed_by"],
                    "ownership_confirmation_required": False,
                },
                "is_fill": True,
                "session": trade["session"],
                "quantity": int(trade["quantity"]),
                "price_paise": int(trade["price_paise"]),
                "gross_paise": int(trade["gross_paise"]),
                "notional_paise": int(trade["gross_paise"]),
                "fee_breakdown_paise": dict(fee_breakdown),
                "allocated_fee_split_paise": int(trade["allocated_fee_split_paise"]),
                **canonical_fees,
                "total_fees_paise": total_fees,
                "total_fee_paise": total_fees,
                "fees_complete": True,
                "fee_scope": "PER_FILL",
                "fee_components_complete": True,
                "net_cash_paise": int(trade["net_cash_paise"]),
                "net_cash_effect_paise": int(trade["net_cash_paise"]),
                "settlement_date": None,
            }
        )
    return rows


def _build_orders(
    trades: list[dict[str, object]],
    split_rows: list[dict[str, object]],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    _records, orders = _register_orders(trades)
    _attach_split_rows(orders, split_rows)
    return _normalize_orders(orders)


def _summary_totals(
    orders: Sequence[Mapping[str, object]],
    trades: Sequence[Mapping[str, object]],
    split_rows: Sequence[Mapping[str, object]],
    brought_forward_rows: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    return {
        "order_count": len(orders),
        "trade_count": len(trades),
        "fee_split_row_count": len(split_rows),
        "brought_forward_row_count": len(brought_forward_rows),
        "equity_delivery_trade_count": sum(
            1
            for trade in trades
            if trade["classification"] == EQUITY_CASH_DELIVERY_CLASSIFICATION
        ),
        "external_trade_count": sum(
            1 for trade in trades if trade["classification"] == EXTERNAL_CLASSIFICATION
        ),
        "gross_paise": sum(int(cast("int", order["gross_paise"])) for order in orders),
        "notional_paise": sum(
            int(cast("int", order["notional_paise"])) for order in orders
        ),
        "total_fees_paise": sum(
            int(cast("int", order["total_fees_paise"])) for order in orders
        ),
        "total_fee_paise": sum(
            int(cast("int", order["total_fee_paise"])) for order in orders
        ),
        "fee_breakdown_paise": {
            key: sum(
                int(cast("Mapping[str, int]", order["fee_breakdown_paise"])[key])
                for order in orders
            )
            for key in FEE_BREAKDOWN_KEYS
        },
        "canonical_fee_totals_paise": {
            key: sum(int(cast("int", order[key])) for order in orders)
            for key in CANONICAL_FEE_KEYS
        },
        "net_cash_paise": sum(
            int(cast("int", order["net_cash_paise"])) for order in orders
        ),
        "net_cash_effect_paise": sum(
            int(cast("int", order["net_cash_effect_paise"])) for order in orders
        ),
        "limitations": [
            "DATE_ONLY_NO_INTRADAY_TIME",
            "EQUITY_DELIVERY_ROWS_REQUIRE_EXPLICIT_ALLOCATION",
            "NON_EQUITY_ROWS_AUTO_CLASSIFIED_EXTERNAL",
            "BROUGHT_FORWARD_ROWS_EXCLUDED_FROM_TOTALS",
        ],
    }


def parse_trades_report(payload: bytes, *, source_format: str) -> dict[str, Any]:
    """Parse one Angel One Trades and Charges report from bytes."""
    if source_format not in {"xlsx", "csv"}:
        raise PortfolioError(
            "UNSUPPORTED_SCHEMA", "unsupported statement source format"
        )
    digest = sha256_hex(payload)
    receipt = f"{RECEIPT_PREFIX}{digest}"
    sheets = read_statement_sheets(payload, source_format)
    rows, header_index, layout, products, header_summary = _locate_table(sheets)
    validate_row_widths(rows, header_index)
    raw_trades, split_rows, brought_forward_rows = _parse_data_rows(
        rows, header_index, layout, products
    )
    orders, trades = _build_orders(raw_trades, split_rows)
    summary = {
        **header_summary,
        **_summary_totals(orders, trades, split_rows, brought_forward_rows),
    }
    split_output = [
        {
            "order_id": row["order_id"],
            "scrip": row["scrip"],
            "side": row["side"],
            "order_type": row["order_type"],
            "segment": row["segment"],
            "exchange": row["exchange"],
            **{
                "classification": row["classification"],
                "attribution": row["attribution"],
                "allocation": None,
                "managed_by": row["managed_by"],
                "ownership_confirmation_required": False,
            },
            "is_fill": False,
            "session": row["session"],
            "fee_breakdown_paise": row["fee_breakdown_paise"],
            "total_fees_paise": row["total_fees_paise"],
        }
        for row in split_rows
    ]
    return {
        "schema": TRADES_REPORT_SCHEMA,
        "source_format": source_format,
        "source": {
            "format": SOURCE_FORMAT_LABEL,
            "sha256": digest,
            "receipt": receipt,
            "bytes": len(payload),
        },
        "source_receipt": receipt,
        "requires_human_confirmation": True,
        "ledger_mutated": False,
        "auto_ledger_write_supported": False,
        "equity_allocation_assigned": False,
        "summary": summary,
        "orders": orders,
        "trades": trades,
        "split_charge_rows": split_output,
        "brought_forward_rows": brought_forward_rows,
    }


def parse_angel_one_trades_xlsx(payload: bytes) -> dict[str, Any]:
    """Parse an Angel One Trades and Charges XLSX into a deterministic report."""
    return parse_trades_report(payload, source_format="xlsx")


def load_trades_report(path: Path, *, fmt: str | None = None) -> dict[str, Any]:
    """Read and parse one local XLSX or CSV Trades and Charges report."""
    payload, source_format = read_statement_input(path, fmt=fmt)
    return parse_trades_report(payload, source_format=source_format)


def load_angel_one_trades_xlsx(path: Path) -> dict[str, Any]:
    """Read and parse one local XLSX Trades and Charges report (compat helper)."""
    return load_trades_report(path, fmt="xlsx")


def _feed_fee_fields(trade: Mapping[str, Any]) -> dict[str, object]:
    channel = "MALFORMED_RESPONSE"
    breakdown_raw = trade.get("fee_breakdown_paise")
    if not isinstance(breakdown_raw, Mapping):
        raise PortfolioError(channel, "trades report fee fields are invalid")
    breakdown = cast("Mapping[str, object]", breakdown_raw)
    fee_breakdown: dict[str, int] = {}
    for key in FEE_BREAKDOWN_KEYS:
        amount = breakdown.get(key)
        if type(amount) is not int or amount < 0:
            raise PortfolioError(channel, "trades report fee fields are invalid")
        fee_breakdown[key] = amount
    canonical: dict[str, int] = {}
    for key in CANONICAL_FEE_KEYS:
        amount = trade.get(key)
        if type(amount) is not int or amount < 0:
            raise PortfolioError(channel, "trades report fee fields are invalid")
        canonical[key] = amount
    total = trade.get("total_fee_paise")
    if (
        type(total) is not int
        or sum(canonical.values()) != total
        or sum(fee_breakdown.values()) != total
    ):
        raise PortfolioError(channel, "trades report fee fields are invalid")
    return {
        "fee_breakdown_paise": fee_breakdown,
        **canonical,
        "total_fee_paise": total,
        "total_fees_paise": total,
        "fee_scope": "PER_FILL",
        "fees_complete": True,
        "fee_components_complete": True,
    }


def build_historical_fill_reconciliation_feed(
    report: Mapping[str, Any],
) -> dict[str, Any]:
    """Build statement evidence for a later explicit ledger reconciliation.

    The feed never claims a fill is reconciled, never assigns an allocation,
    never supplies a fabricated intraday timestamp, and keeps the existing
    safety and identity gates necessary before any ledger mutation.
    """
    if report.get("schema") != TRADES_REPORT_SCHEMA:
        raise PortfolioError("UNSUPPORTED_SCHEMA", "unsupported trades report schema")
    raw_source = report.get("source")
    if not isinstance(raw_source, Mapping):
        raise PortfolioError("MALFORMED_RESPONSE", "trades report source is missing")
    source = cast("Mapping[str, Any]", raw_source)
    receipt = source.get("receipt")
    sha256 = source.get("sha256")
    if not isinstance(sha256, str) or len(sha256) != 64:
        raise PortfolioError("MALFORMED_RESPONSE", "trades report digest is invalid")
    if not isinstance(receipt, str) or receipt != f"{RECEIPT_PREFIX}{sha256}":
        raise PortfolioError("MALFORMED_RESPONSE", "trades report receipt is invalid")
    raw_trades = report.get("trades")
    if not isinstance(raw_trades, list):
        raise PortfolioError("MALFORMED_RESPONSE", "trades report has no trade list")
    rows: list[dict[str, object]] = []
    for raw_trade in cast("list[Any]", raw_trades):
        if not isinstance(raw_trade, Mapping):
            raise PortfolioError("MALFORMED_RESPONSE", "trades report row is invalid")
        trade = cast("Mapping[str, Any]", raw_trade)
        classification = trade.get("classification")
        if classification not in {
            EQUITY_CASH_DELIVERY_CLASSIFICATION,
            EXTERNAL_CLASSIFICATION,
        }:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "trades report classification is invalid"
            )
        external = classification == EXTERNAL_CLASSIFICATION
        fee_fields = _feed_fee_fields(trade)
        rows.append(
            {
                "source_receipt": receipt,
                "source_sha256": sha256,
                "trade_id": trade.get("trade_id"),
                "order_id": trade.get("order_id"),
                "instrument_label": trade.get("scrip"),
                "symbol": None,
                "isin": None,
                "side": trade.get("side"),
                "shares": trade.get("quantity"),
                "quantity": trade.get("quantity"),
                "price_paise": trade.get("price_paise"),
                "notional_paise": trade.get("notional_paise"),
                "gross_paise": trade.get("gross_paise"),
                "net_cash_effect_paise": trade.get("net_cash_effect_paise"),
                "net_cash_paise": trade.get("net_cash_paise"),
                **fee_fields,
                "session": trade.get("session"),
                "session_source": "STATEMENT_DATE_CELL",
                "timestamp_precision": "DATE_ONLY",
                "reported_at": None,
                "exchange": trade.get("exchange"),
                "segment": trade.get("segment"),
                "classification": classification,
                "attribution": (None if external else UNATTRIBUTED_EQUITY_ATTRIBUTION),
                "allocation": None,
                "managed_by": EXTERNAL_CLASSIFICATION if external else None,
                "ownership_confirmation_required": False,
                "is_fill": True,
                "requires_identity_mapping": True,
                "requires_explicit_allocation": not external,
                "statement_reconciled": False,
                "ledger_mutation_allowed": False,
                "safety_status": "EXISTING_LEDGER_RECONCILIATION_GATES_REQUIRED",
            }
        )
    return {
        "schema": RECONCILIATION_FEED_SCHEMA,
        "source": {
            "format": source.get("format"),
            "sha256": sha256,
            "receipt": receipt,
        },
        "source_format": report.get("source_format"),
        "requires_human_confirmation": True,
        "statement_only": True,
        "mutates_ledger": False,
        "ledger_mutated": False,
        "fabricated_timestamps": False,
        "existing_safety_checks_required": True,
        "rows": rows,
    }


build_reconciliation_feed = build_historical_fill_reconciliation_feed
build_historical_fill_feed = build_historical_fill_reconciliation_feed


def read_xlsx_rows(payload: bytes) -> list[list[str]]:
    """Read the first worksheet of a bounded XLSX package as text rows."""
    sheets = read_xlsx_workbook(payload)
    first = next(iter(sheets.values()), None)
    if first is None:
        raise PortfolioError("MALFORMED_RESPONSE", "workbook has no worksheet")
    return first


def _build_parser() -> argparse.ArgumentParser:
    parser = StatementArgumentParser(
        prog="angel-one-trades-xlsx",
        description=(
            "Parse an offline Angel One Trades and Charges report into "
            "deterministic normalized JSON."
        ),
    )
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", "--report", dest="output", type=Path, default=None)
    parser.add_argument("--format", choices=("xlsx", "csv"), default=None)
    parser.add_argument(
        "--output-kind",
        choices=("report", "reconciliation-feed"),
        default="report",
    )
    return parser


def _run(args: argparse.Namespace) -> int:
    report = load_trades_report(args.input, fmt=args.format)
    payload: Mapping[str, Any]
    if args.output_kind == "reconciliation-feed":
        payload = build_historical_fill_reconciliation_feed(report)
    else:
        payload = report
    if args.output is not None:
        write_private_json(payload, args.output)
    else:
        sys.stdout.write(canonical_json(payload))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    def action() -> int:
        return _run(_build_parser().parse_args(argv))

    return execute_cli(action)


__all__ = [
    "CANONICAL_FEE_KEYS",
    "CORE_REQUIRED_COLUMNS",
    "EQUITY_CASH_DELIVERY_CLASSIFICATION",
    "EXTERNAL_CLASSIFICATION",
    "FEE_BREAKDOWN_KEYS",
    "FEE_COLUMN_KEYS",
    "RECONCILIATION_FEED_SCHEMA",
    "RECEIPT_PREFIX",
    "REQUIRED_COLUMNS",
    "TRADES_REPORT_SCHEMA",
    "TRADES_XLSX_SCHEMA",
    "build_historical_fill_feed",
    "build_historical_fill_reconciliation_feed",
    "build_reconciliation_feed",
    "canonical_json",
    "load_angel_one_trades_xlsx",
    "load_trades_report",
    "main",
    "parse_angel_one_trades_xlsx",
    "parse_trades_report",
    "read_xlsx_rows",
]
