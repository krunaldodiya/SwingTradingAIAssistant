from __future__ import annotations

import copy
import hashlib
import json
import stat
from pathlib import Path
from typing import Any

import pytest
from statement_test_helpers import (
    SERIAL_2026_12_18,
    csv_bytes,
    single_sheet_xlsx,
    xlsx_bytes,
)

from swing_trading_ai_assistant.portfolio import angel_one_trades_xlsx as trades_xlsx
from swing_trading_ai_assistant.portfolio.errors import PortfolioError

HEADER_ROWS = [
    ["Trades and Charges"],
    ["Client Code:", "SYNTH-CLIENT-7Q"],
    ["Client Name:", "Synthetic Owner"],
    ["From Date:", "2026-12-01", "To Date:", "2026-12-18"],
    [],
    ["TradeBook And Charges"],
]


def _headers(omit: str | None = None) -> list[str]:
    return [column for column in trades_xlsx.REQUIRED_COLUMNS if column != omit]


def _row(**values: Any) -> list[Any]:
    return [values.get(column, "") for column in trades_xlsx.REQUIRED_COLUMNS]


def _workbook(
    data_rows: list[list[Any]],
    *,
    header_rows: list[list[Any]] | None = None,
    omit_column: str | None = None,
    include_workbook: bool = True,
    date1904: str | None = None,
) -> bytes:
    header = _headers(omit_column)
    rows = [*(HEADER_ROWS if header_rows is None else header_rows), header, *data_rows]
    return single_sheet_xlsx(
        rows,
        sheet_name="TradeBook And Charges",
        date1904=date1904,
        include_workbook=include_workbook,
    )


def _custom_workbook(
    header: list[str],
    data_rows: list[list[Any]],
    *,
    header_rows: list[list[Any]] | None = None,
) -> bytes:
    rows = [*(HEADER_ROWS if header_rows is None else header_rows), header, *data_rows]
    return single_sheet_xlsx(rows, sheet_name="TradeBook And Charges")


def _base_rows() -> list[list[Any]]:
    return [
        _row(
            **{
                "Scrip/Contract": "SYNTHETIC STOCK",
                "Buy/Sell": "BUY",
                "Buy Price": "100.00",
                "Sell Price": "",
                "Quantity": 10,
                "Brokerage": "20.00",
                "GST": "3.60",
                "STT": "10.00",
                "Sebi Tax": "0.00",
                "Exchange Turnover Charges": "0.00",
                "Stamp Duty": "0.00",
                "Other Charges": "0.00",
                "IPFT Charges": "0.00",
                "Order Type": "LIMIT",
                "Segment": "CAPITAL",
                "Exchange": "NSE",
                "Order ID": "SYN-ORD-BASE",
                "Trade ID": "SYN-TRD-BASE",
                "Date": SERIAL_2026_12_18,
            }
        )
    ]


def test_equity_delivery_multi_fill_split_order_exact_paise_rollup() -> None:
    rows = [
        _row(
            **{
                "Scrip/Contract": "SYNTHETIC STOCK",
                "Buy/Sell": "BUY",
                "Buy Price": "100.00",
                "Quantity": 4,
                "STT": "10.00",
                "Order Type": "LIMIT",
                "Segment": "CAPITAL",
                "Exchange": "NSE",
                "Order ID": "SYN-ORD-EQ-1",
                "Trade ID": "SYN-TRD-EQ-1",
                "Date": SERIAL_2026_12_18,
            }
        ),
        _row(
            **{
                "Scrip/Contract": "SYNTHETIC STOCK",
                "Buy/Sell": "BUY",
                "Buy Price": "101.00",
                "Quantity": 6,
                "STT": "12.00",
                "Order Type": "LIMIT",
                "Segment": "CAPITAL",
                "Exchange": "NSE",
                "Order ID": "SYN-ORD-EQ-1",
                "Trade ID": "SYN-TRD-EQ-2",
                "Date": SERIAL_2026_12_18,
            }
        ),
        _row(
            **{
                "Scrip/Contract": "SYNTHETIC STOCK",
                "Buy/Sell": "BUY",
                "Buy Price": "",
                "Quantity": 0,
                "Brokerage": "20.00",
                "GST": "4.20",
                "Order Type": "LIMIT",
                "Segment": "CAPITAL",
                "Exchange": "NSE",
                "Order ID": "SYN-ORD-EQ-1",
                "Trade ID": "",
                "Date": SERIAL_2026_12_18,
            }
        ),
    ]
    report = trades_xlsx.parse_angel_one_trades_xlsx(
        _workbook(rows, include_workbook=True)
    )
    assert report["schema"] == trades_xlsx.TRADES_REPORT_SCHEMA
    assert report["source_format"] == "xlsx"
    assert report["requires_human_confirmation"] is True
    assert report["ledger_mutated"] is False
    assert report["summary"]["table_title"] == "TradeBook And Charges"
    assert report["summary"]["from_date"] == "2026-12-01"
    assert report["summary"]["to_date"] == "2026-12-18"
    assert report["summary"]["client_code_present"] is True
    assert report["summary"]["client_code_redacted"] is True
    assert report["summary"]["raw_header_values_echoed"] is False
    assert report["summary"]["trade_count"] == 2
    assert report["summary"]["order_count"] == 1
    assert report["summary"]["fee_split_row_count"] == 1
    assert report["summary"]["brought_forward_row_count"] == 0
    assert report["summary"]["equity_delivery_trade_count"] == 2
    assert report["summary"]["external_trade_count"] == 0
    assert report["summary"]["gross_paise"] == 100_600
    assert report["summary"]["total_fees_paise"] == 4_620
    assert report["summary"]["total_fee_paise"] == 4_620
    assert report["summary"]["fee_breakdown_paise"] == {
        "brokerage_paise": 2_000,
        "gst_paise": 420,
        "stt_paise": 2_200,
        "sebi_tax_paise": 0,
        "exchange_turnover_charges_paise": 0,
        "stamp_duty_paise": 0,
        "other_charges_paise": 0,
        "ipft_charges_paise": 0,
    }
    assert report["summary"]["canonical_fee_totals_paise"] == {
        "brokerage_paise": 2_000,
        "stt_paise": 2_200,
        "gst_paise": 420,
        "stamp_paise": 0,
        "sebi_exchange_paise": 0,
        "other_paise": 0,
    }
    assert report["summary"]["net_cash_paise"] == -105_220
    assert len(report["trades"]) == 2
    assert len(report["orders"]) == 1
    assert len(report["split_charge_rows"]) == 1
    order = report["orders"][0]
    assert order["order_id"] == "SYN-ORD-EQ-1"
    assert order["classification"] == trades_xlsx.EQUITY_CASH_DELIVERY_CLASSIFICATION
    assert order["attribution"] == "UNATTRIBUTED_EQUITY"
    assert order["allocation"] is None
    assert order["ownership_confirmation_required"] is False
    assert order["quantity"] == 10
    assert order["fill_count"] == 2
    assert order["total_fees_paise"] == 4_620
    assert order["fee_scope"] == "PER_FILL"
    assert order["fees_complete"] is True
    assert order["fee_components_complete"] is True
    assert order["net_cash_paise"] == -105_220
    assert order["fee_split_allocation_method"] == (
        "PROPORTIONAL_BY_QUANTITY_LARGEST_REMAINDER"
    )
    first, second = report["trades"]
    assert first["trade_id"] == "SYN-TRD-EQ-1"
    assert first["session"] == "2026-12-18"
    assert first["classification"] == "EQUITY_CASH_DELIVERY"
    assert first["attribution"] == "UNATTRIBUTED_EQUITY"
    assert first["allocation"] is None
    assert first["ownership_confirmation_required"] is False
    assert first["is_fill"] is True
    assert first["total_fees_paise"] == 1_968
    assert first["total_fee_paise"] == 1_968
    assert first["brokerage_paise"] == 800
    assert first["stt_paise"] == 1_000
    assert first["gst_paise"] == 168
    assert first["stamp_paise"] == 0
    assert first["sebi_exchange_paise"] == 0
    assert first["other_paise"] == 0
    assert first["fee_scope"] == "PER_FILL"
    assert first["fees_complete"] is True
    assert first["fee_components_complete"] is True
    assert first["notional_paise"] == 40_000
    assert first["allocated_fee_split_paise"] == 968
    assert first["net_cash_paise"] == -(40_000 + 1_968)
    assert first["net_cash_effect_paise"] == -(40_000 + 1_968)
    assert first["settlement_date"] is None
    assert second["trade_id"] == "SYN-TRD-EQ-2"
    assert second["total_fees_paise"] == 2_652
    assert second["allocated_fee_split_paise"] == 1_452
    assert second["net_cash_paise"] == -(60_600 + 2_652)
    assert sum(int(trade["quantity"]) for trade in report["trades"]) == 10
    split = report["split_charge_rows"][0]
    assert split["is_fill"] is False
    assert split["allocation"] is None
    assert split["ownership_confirmation_required"] is False
    assert "SYNTH-CLIENT-7Q" not in json.dumps(report, sort_keys=True)


def test_futures_zero_quantity_split_row_is_external_single_lot() -> None:
    rows = [
        _row(
            **{
                "Scrip/Contract": "SYNTHETIC FUTURES",
                "Buy/Sell": "BUY",
                "Buy Price": "1000.00",
                "Quantity": 1,
                "STT": "12.50",
                "Order Type": "LIMIT",
                "Segment": "FUTURES",
                "Exchange": "NFO",
                "Order ID": "SYN-ORD-FNO-1",
                "Trade ID": "SYN-TRD-FNO-1",
                "Date": SERIAL_2026_12_18,
            }
        ),
        _row(
            **{
                "Scrip/Contract": "SYNTHETIC FUTURES",
                "Buy/Sell": "BUY",
                "Buy Price": "",
                "Quantity": 0,
                "Brokerage": "20.00",
                "GST": "3.60",
                "Order Type": "LIMIT",
                "Segment": "FUTURES",
                "Exchange": "NFO",
                "Order ID": "SYN-ORD-FNO-1",
                "Trade ID": "",
                "Date": SERIAL_2026_12_18,
            }
        ),
    ]
    report = trades_xlsx.parse_angel_one_trades_xlsx(_workbook(rows))
    assert len(report["trades"]) == 1
    assert len(report["orders"]) == 1
    assert len(report["split_charge_rows"]) == 1
    trade = report["trades"][0]
    assert trade["quantity"] == 1
    assert trade["classification"] == trades_xlsx.EXTERNAL_CLASSIFICATION
    assert trade["attribution"] is None
    assert trade["allocation"] is None
    assert trade["managed_by"] == "EXTERNAL"
    assert trade["ownership_confirmation_required"] is False
    assert trade["gross_paise"] == 100_000
    assert trade["fee_breakdown_paise"] == {
        "brokerage_paise": 2_000,
        "gst_paise": 360,
        "stt_paise": 1_250,
        "sebi_tax_paise": 0,
        "exchange_turnover_charges_paise": 0,
        "stamp_duty_paise": 0,
        "other_charges_paise": 0,
        "ipft_charges_paise": 0,
    }
    assert trade["total_fees_paise"] == 3_610
    assert trade["net_cash_paise"] == -103_610
    order = report["orders"][0]
    assert order["classification"] == "EXTERNAL"
    assert order["allocation"] is None
    assert order["managed_by"] == "EXTERNAL"
    assert order["ownership_confirmation_required"] is False
    assert order["fill_count"] == 1
    assert order["fee_split_allocation_method"] == "EXACT_SINGLE_FILL_ORDER"
    assert report["summary"]["external_trade_count"] == 1
    assert report["summary"]["equity_delivery_trade_count"] == 0


def test_brought_forward_futures_row_is_external_and_excluded_from_totals() -> None:
    rows = [
        _row(
            **{
                "Scrip/Contract": "SYNTHETIC STOCK",
                "Buy/Sell": "BUY",
                "Buy Price": "100.00",
                "Quantity": 5,
                "Brokerage": "10.00",
                "GST": "1.80",
                "STT": "5.00",
                "Order Type": "LIMIT",
                "Segment": "CAPITAL",
                "Exchange": "NSE",
                "Order ID": "ORD1",
                "Trade ID": "TRD1",
                "Date": SERIAL_2026_12_18,
            }
        ),
        _row(
            **{
                "Scrip/Contract": "SYNTHETIC STOCK",
                "Buy/Sell": "BUY",
                "Buy Price": "",
                "Quantity": 0,
                "Brokerage": "5.00",
                "GST": "0.90",
                "Order Type": "LIMIT",
                "Segment": "CAPITAL",
                "Exchange": "NSE",
                "Order ID": "ORD1",
                "Trade ID": "",
                "Date": SERIAL_2026_12_18,
            }
        ),
        _row(
            **{
                "Scrip/Contract": "SYNTHETIC FUT (BF)  ",
                "Buy/Sell": "BUY",
                "Buy Price": "1000.00",
                "Quantity": 2,
                "Order Type": "LIMIT",
                "Segment": "FUTURES",
                "Exchange": "NFO",
                "Order ID": "",
                "Trade ID": "",
                "Date": SERIAL_2026_12_18,
            }
        ),
    ]
    report = trades_xlsx.parse_angel_one_trades_xlsx(_workbook(rows))
    assert len(report["trades"]) == 1
    assert len(report["orders"]) == 1
    assert len(report["split_charge_rows"]) == 1
    assert report["summary"]["trade_count"] == 1
    assert report["summary"]["order_count"] == 1
    assert report["summary"]["fee_split_row_count"] == 1
    assert report["summary"]["brought_forward_row_count"] == 1
    assert report["summary"]["gross_paise"] == 50_000
    assert report["summary"]["total_fees_paise"] == 2_270
    assert report["summary"]["net_cash_paise"] == -52_270
    assert len(report["brought_forward_rows"]) == 1
    borrowed = report["brought_forward_rows"][0]
    assert borrowed["scrip"] == "SYNTHETIC FUT (BF)"
    assert borrowed["classification"] == "EXTERNAL"
    assert borrowed["allocation"] is None
    assert borrowed["managed_by"] == "EXTERNAL"
    assert borrowed["ownership_confirmation_required"] is False
    assert borrowed["is_fill"] is False
    assert borrowed["total_fees_paise"] == 0
    assert borrowed["session"] == "2026-12-18"
    assert borrowed["quantity"] == 2
    assert borrowed["price_paise"] == 100_000
    assert borrowed["reason"] == "BROUGHT_FORWARD_BALANCE_ROW"


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"Brokerage": "1.00"}, "MALFORMED_RESPONSE"),
        ({"GST": "0.18"}, "MALFORMED_RESPONSE"),
        ({"Segment": "CAPITAL", "Exchange": "NSE"}, "MALFORMED_RESPONSE"),
        (
            {"Segment": "FUTURES", "Exchange": "NFO", "Order ID": "ORD1"},
            "MALFORMED_RESPONSE",
        ),
        (
            {"Segment": "FUTURES", "Exchange": "NFO", "Trade ID": "TRD1"},
            "MALFORMED_RESPONSE",
        ),
    ],
)
def test_brought_forward_negative_cases_fail_closed(
    overrides: dict[str, Any], code: str
) -> None:
    values: dict[str, Any] = {
        "Scrip/Contract": "SYNTHETIC FUT (BF)",
        "Buy/Sell": "BUY",
        "Buy Price": "1000.00",
        "Quantity": 1,
        "Order Type": "LIMIT",
        "Segment": "FUTURES",
        "Exchange": "NFO",
        "Order ID": "",
        "Trade ID": "",
        "Date": SERIAL_2026_12_18,
    }
    values.update(overrides)
    with pytest.raises(PortfolioError) as exc:
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook([_row(**values)]))
    assert exc.value.code == code


def test_brought_forward_label_without_bf_suffix_fails_closed() -> None:
    values: dict[str, Any] = {
        "Scrip/Contract": "SYNTHETIC FUT",
        "Buy/Sell": "BUY",
        "Buy Price": "1000.00",
        "Quantity": 1,
        "Order Type": "LIMIT",
        "Segment": "FUTURES",
        "Exchange": "NFO",
        "Order ID": "",
        "Trade ID": "",
        "Date": SERIAL_2026_12_18,
    }
    with pytest.raises(PortfolioError) as exc:
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook([_row(**values)]))
    assert exc.value.code == "MALFORMED_RESPONSE"


def test_replay_idempotence_deterministic_output_and_receipt_binding() -> None:
    payload = _workbook(_base_rows())
    first = trades_xlsx.parse_angel_one_trades_xlsx(payload)
    second = trades_xlsx.parse_angel_one_trades_xlsx(payload)
    assert first == second
    assert trades_xlsx.canonical_json(first) == trades_xlsx.canonical_json(second)
    digest = hashlib.sha256(payload).hexdigest()
    assert first["source"]["sha256"] == digest
    assert first["source"]["receipt"] == (f"angel-one-trades-report-sha256:{digest}")
    assert first["source"]["bytes"] == len(payload)
    other = trades_xlsx.parse_angel_one_trades_xlsx(
        _workbook(
            [
                _row(
                    **{
                        "Scrip/Contract": "SYNTHETIC STOCK",
                        "Buy/Sell": "SELL",
                        "Buy Price": "",
                        "Sell Price": "100.00",
                        "Quantity": 10,
                        "STT": "10.00",
                        "Order Type": "LIMIT",
                        "Segment": "CAPITAL",
                        "Exchange": "NSE",
                        "Order ID": "SYN-ORD-BASE",
                        "Trade ID": "SYN-TRD-BASE",
                        "Date": SERIAL_2026_12_18,
                    }
                )
            ]
        )
    )
    assert other["source"]["sha256"] != first["source"]["sha256"]
    assert other["source"]["receipt"] != first["source"]["receipt"]


@pytest.mark.parametrize(
    ("column", "value", "code"),
    [
        ("Quantity", "ten", "MALFORMED_RESPONSE"),
        ("Brokerage", "NaN", "MALFORMED_RESPONSE"),
        ("Quantity", "-1", "MALFORMED_RESPONSE"),
        ("Brokerage", "-0.01", "MALFORMED_RESPONSE"),
        ("Date", 60, "MALFORMED_RESPONSE"),
        ("Buy/Sell", "HOLD", "MALFORMED_RESPONSE"),
        ("Segment", "CRYPTO", "UNSUPPORTED_SCHEMA"),
        ("Buy Price", "100.001", "MALFORMED_RESPONSE"),
        ("Brokerage", "20.001", "MALFORMED_RESPONSE"),
        ("Exchange", "XYZ", "UNSUPPORTED_SCHEMA"),
        ("Scrip/Contract", "", "MALFORMED_RESPONSE"),
    ],
)
def test_fail_closed_cases(column: str, value: Any, code: str) -> None:
    rows = _base_rows()
    rows[0][trades_xlsx.REQUIRED_COLUMNS.index(column)] = value
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook(rows))
    assert exc_info.value.code == code


def test_fail_closed_duplicate_trade_id_and_conflicts() -> None:
    rows = _base_rows()
    duplicate = copy.deepcopy(rows[0])
    rows.append(duplicate)
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook(rows))
    assert exc_info.value.code == "MALFORMED_RESPONSE"

    conflict = _row(
        **{
            "Scrip/Contract": "OTHER STOCK",
            "Buy/Sell": "BUY",
            "Buy Price": "100.00",
            "Quantity": 1,
            "STT": "1.00",
            "Order Type": "LIMIT",
            "Segment": "CAPITAL",
            "Exchange": "NSE",
            "Order ID": "SYN-ORD-BASE",
            "Trade ID": "SYN-TRD-OTHER",
            "Date": SERIAL_2026_12_18,
        }
    )
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook([rows[0], conflict]))
    assert exc_info.value.code == "MALFORMED_RESPONSE"


def test_fail_closed_missing_side_price_and_split_errors() -> None:
    rows = _base_rows()
    rows[0][trades_xlsx.REQUIRED_COLUMNS.index("Buy Price")] = ""
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook(rows))
    assert exc_info.value.code == "MALFORMED_RESPONSE"

    orphan = _row(
        **{
            "Scrip/Contract": "SYNTHETIC STOCK",
            "Buy/Sell": "BUY",
            "Quantity": 0,
            "Brokerage": "20.00",
            "GST": "3.60",
            "Order Type": "LIMIT",
            "Segment": "CAPITAL",
            "Exchange": "NSE",
            "Order ID": "MISSING-ORDER",
            "Trade ID": "",
            "Date": SERIAL_2026_12_18,
        }
    )
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook([*_base_rows(), orphan]))
    assert exc_info.value.code == "MALFORMED_RESPONSE"

    missing_order = copy.deepcopy(orphan)
    missing_order[trades_xlsx.REQUIRED_COLUMNS.index("Order ID")] = ""
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(
            _workbook([*_base_rows(), missing_order])
        )
    assert exc_info.value.code == "MALFORMED_RESPONSE"

    with_trade_id = copy.deepcopy(orphan)
    with_trade_id[trades_xlsx.REQUIRED_COLUMNS.index("Trade ID")] = "TRD-X"
    with_trade_id[trades_xlsx.REQUIRED_COLUMNS.index("Order ID")] = "SYN-ORD-BASE"
    with_pytest_order = _workbook([*_base_rows(), with_trade_id])
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(with_pytest_order)
    assert exc_info.value.code == "MALFORMED_RESPONSE"

    zero_fee_split = _row(
        **{
            "Scrip/Contract": "SYNTHETIC STOCK",
            "Buy/Sell": "BUY",
            "Quantity": 0,
            "Order ID": "SYN-ORD-BASE",
            "Trade ID": "",
            "Segment": "CAPITAL",
            "Exchange": "NSE",
            "Order Type": "LIMIT",
            "Date": SERIAL_2026_12_18,
        }
    )
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(
            _workbook([*_base_rows(), zero_fee_split])
        )
    assert exc_info.value.code == "MALFORMED_RESPONSE"


def test_fail_closed_missing_required_column() -> None:
    for omit in ("GST", "STT"):
        with pytest.raises(PortfolioError) as exc_info:
            trades_xlsx.parse_angel_one_trades_xlsx(
                _workbook(_base_rows(), omit_column=omit)
            )
        assert exc_info.value.code == "UNSUPPORTED_SCHEMA"


def test_fail_closed_invalid_excel_serial_date_and_date1904() -> None:
    rows = _base_rows()
    rows[0][trades_xlsx.REQUIRED_COLUMNS.index("Date")] = 0
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook(rows))
    assert exc_info.value.code == "MALFORMED_RESPONSE"

    for flag in ("1", "true"):
        with pytest.raises(PortfolioError) as exc_info:
            trades_xlsx.parse_angel_one_trades_xlsx(
                _workbook(_base_rows(), date1904=flag)
            )
        assert exc_info.value.code == "UNSUPPORTED_SCHEMA"
        assert exc_info.value.message == "date1904 workbooks are not supported"
    assert (
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook(_base_rows(), date1904="0"))[
            "summary"
        ]["trade_count"]
        == 1
    )


def test_gst_components_product_column_and_csv_support() -> None:
    header = [column for column in trades_xlsx.REQUIRED_COLUMNS if column != "GST"] + [
        "CGST",
        "SGST",
        "IGST",
    ]
    values = {
        "Scrip/Contract": "SYNTHETIC STOCK",
        "Buy/Sell": "BUY",
        "Buy Price": "100.00",
        "Quantity": 10,
        "Brokerage": "20.00",
        "CGST": "1.80",
        "SGST": "1.80",
        "IGST": "0.50",
        "STT": "10.00",
        "Order Type": "LIMIT",
        "Segment": "CAPITAL",
        "Exchange": "NSE",
        "Order ID": "ORD1",
        "Trade ID": "TRD1",
        "Date": "2026-12-18",
    }
    row = [values.get(column, "") for column in header]
    report = trades_xlsx.parse_angel_one_trades_xlsx(_custom_workbook(header, [row]))
    trade = report["trades"][0]
    assert trade["gst_paise"] == 410
    assert trade["fee_breakdown_paise"]["gst_paise"] == 410
    assert trade["total_fee_paise"] == 3_410

    product_header = [*trades_xlsx.REQUIRED_COLUMNS, "Product"]
    product_values = {
        "Scrip/Contract": "SYNTHETIC STOCK",
        "Buy/Sell": "BUY",
        "Buy Price": "100.00",
        "Quantity": 10,
        "STT": "10.00",
        "Order Type": "LIMIT",
        "Segment": "CAPITAL",
        "Exchange": "NSE",
        "Order ID": "ORD2",
        "Trade ID": "TRD2",
        "Date": SERIAL_2026_12_18,
        "Product": "MIS",
    }
    product_row = [product_values.get(column, "") for column in product_header]
    product_report = trades_xlsx.parse_angel_one_trades_xlsx(
        _custom_workbook(product_header, [product_row])
    )
    assert product_report["trades"][0]["classification"] == "EXTERNAL"

    csv_payload = csv_bytes([trades_xlsx.REQUIRED_COLUMNS, _base_rows()[0]])
    csv_report = trades_xlsx.parse_trades_report(csv_payload, source_format="csv")
    assert csv_report["source_format"] == "csv"
    assert csv_report["summary"]["trade_count"] == 1
    assert csv_report["trades"][0]["scrip"] == "SYNTHETIC STOCK"
    csv_with_preamble = csv_bytes(
        [
            ["Trades and Charges"],
            ["Client Code:", "SYNTH-CLIENT-7Q"],
            ["From Date:", "2026-12-01", "To Date:", "2026-12-18"],
            trades_xlsx.REQUIRED_COLUMNS,
            _base_rows()[0],
        ]
    )
    preamble_report = trades_xlsx.parse_trades_report(
        csv_with_preamble, source_format="csv"
    )
    assert preamble_report["summary"]["from_date"] == "2026-12-01"
    assert "SYNTH-CLIENT-7Q" not in trades_xlsx.canonical_json(preamble_report)
    trailing_empty = csv_bytes(
        [trades_xlsx.REQUIRED_COLUMNS, [*_base_rows()[0], "", ""]]
    )
    assert (
        trades_xlsx.parse_trades_report(trailing_empty, source_format="csv")["summary"][
            "trade_count"
        ]
        == 1
    )
    extra_value = csv_bytes([trades_xlsx.REQUIRED_COLUMNS, [*_base_rows()[0], "x"]])
    with pytest.raises(PortfolioError) as exc:
        trades_xlsx.parse_trades_report(extra_value, source_format="csv")
    assert exc.value.code == "MALFORMED_RESPONSE"


def test_load_report_dispatch_and_csv_errors(tmp_path: Path) -> None:
    csv_path = tmp_path / "trades.csv"
    csv_path.write_bytes(csv_bytes([trades_xlsx.REQUIRED_COLUMNS, _base_rows()[0]]))
    report = trades_xlsx.load_trades_report(csv_path)
    assert report["source_format"] == "csv"
    txt_path = tmp_path / "trades.txt"
    txt_path.write_bytes(csv_path.read_bytes())
    with pytest.raises(PortfolioError) as exc:
        trades_xlsx.load_trades_report(txt_path)
    assert exc.value.code == "UNSUPPORTED_SCHEMA"
    assert trades_xlsx.load_trades_report(txt_path, fmt="csv")["source_format"] == "csv"
    xlsx_path = tmp_path / "trades.xlsx"
    xlsx_path.write_bytes(_workbook(_base_rows()))
    assert trades_xlsx.load_angel_one_trades_xlsx(xlsx_path)["source_format"] == "xlsx"
    malformed = tmp_path / "bad.csv"
    malformed.write_bytes(b'"unterminated\n')
    with pytest.raises(PortfolioError) as exc:
        trades_xlsx.load_trades_report(malformed)
    assert exc.value.code == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        trades_xlsx.parse_trades_report(b"x", source_format="pdf")
    assert exc.value.code == "UNSUPPORTED_SCHEMA"


def test_multisheet_and_fallback_workbook_reads() -> None:
    payload = xlsx_bytes(
        [
            ("Notes", [["hello"]]),
            (
                "TradeBook And Charges",
                [
                    *HEADER_ROWS,
                    trades_xlsx.REQUIRED_COLUMNS,
                    *_base_rows(),
                ],
            ),
        ]
    )
    report = trades_xlsx.parse_angel_one_trades_xlsx(payload)
    assert report["summary"]["trade_count"] == 1
    invalid = single_sheet_xlsx([["nothing"], ["here"]])
    with pytest.raises(PortfolioError) as exc:
        trades_xlsx.parse_angel_one_trades_xlsx(invalid)
    assert exc.value.code == "UNSUPPORTED_SCHEMA"
    assert trades_xlsx.read_xlsx_rows(_workbook([]))[0][0] == "Trades and Charges"
    fallback = single_sheet_xlsx(
        [*HEADER_ROWS, trades_xlsx.REQUIRED_COLUMNS, *_base_rows()],
        include_workbook=False,
    )
    assert len(trades_xlsx.read_xlsx_rows(fallback)) > 1


def test_redaction_privacy_client_code_not_in_summary_or_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    client_code_canary = "SYNTH-CLIENT-7Q"
    valid = _workbook(_base_rows())
    report = trades_xlsx.parse_angel_one_trades_xlsx(valid)
    assert client_code_canary not in json.dumps(report, sort_keys=True)
    assert client_code_canary not in trades_xlsx.canonical_json(report)
    assert report["summary"]["client_code_redacted"] is True
    assert report["summary"]["client_code_present"] is True
    malformed = _base_rows()
    malformed[0][trades_xlsx.REQUIRED_COLUMNS.index("Quantity")] = "not-a-number"
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook(malformed))
    assert client_code_canary not in str(exc_info.value)
    assert client_code_canary not in exc_info.value.message
    source = tmp_path / "malformed.xlsx"
    source.write_bytes(_workbook(malformed))
    tmp_path.chmod(0o700)
    assert trades_xlsx.main(["--input", str(source)]) == 2
    err = capsys.readouterr().err
    assert client_code_canary not in err
    assert str(tmp_path) not in err
    assert json.loads(err)["code"] == "MALFORMED_RESPONSE"


def test_reconciliation_feed_preserves_safety_gates_and_no_fabricated_times() -> None:
    rows = [
        *[_base_rows()[0]],
        _row(
            **{
                "Scrip/Contract": "SYNTHETIC FUTURES",
                "Buy/Sell": "SELL",
                "Sell Price": "2500.00",
                "Quantity": 2,
                "Brokerage": "20.00",
                "GST": "3.60",
                "STT": "15.00",
                "Order Type": "MARKET",
                "Segment": "OPTIONS",
                "Exchange": "BFO",
                "Order ID": "SYN-ORD-EXT-1",
                "Trade ID": "SYN-TRD-EXT-1",
                "Date": SERIAL_2026_12_18,
            }
        ),
    ]
    report = trades_xlsx.parse_angel_one_trades_xlsx(_workbook(rows))
    before = copy.deepcopy(report)
    feed = trades_xlsx.build_historical_fill_reconciliation_feed(report)
    assert report == before
    assert feed["schema"] == trades_xlsx.RECONCILIATION_FEED_SCHEMA
    assert feed["source"]["receipt"] == report["source"]["receipt"]
    assert feed["statement_only"] is True
    assert feed["mutates_ledger"] is False
    assert feed["ledger_mutated"] is False
    assert feed["requires_human_confirmation"] is True
    assert feed["fabricated_timestamps"] is False
    assert feed["existing_safety_checks_required"] is True
    assert len(feed["rows"]) == 2
    equity, external = feed["rows"]
    assert equity["classification"] == "EQUITY_CASH_DELIVERY"
    assert equity["attribution"] == "UNATTRIBUTED_EQUITY"
    assert equity["allocation"] is None
    assert equity["ownership_confirmation_required"] is False
    assert equity["requires_explicit_allocation"] is True
    assert equity["reported_at"] is None
    assert equity["timestamp_precision"] == "DATE_ONLY"
    assert equity["session_source"] == "STATEMENT_DATE_CELL"
    assert equity["fee_scope"] == "PER_FILL"
    assert equity["fees_complete"] is True
    assert equity["fee_components_complete"] is True
    assert equity["source_receipt"] == report["source"]["receipt"]
    assert equity["statement_reconciled"] is False
    assert equity["ledger_mutation_allowed"] is False
    assert external["classification"] == "EXTERNAL"
    assert external["attribution"] is None
    assert external["allocation"] is None
    assert external["managed_by"] == "EXTERNAL"
    assert external["requires_explicit_allocation"] is False
    assert external["ownership_confirmation_required"] is False
    assert external["reported_at"] is None
    assert external["net_cash_effect_paise"] == 496_140
    assert external["total_fee_paise"] == 3_860
    assert trades_xlsx.build_reconciliation_feed(report) == feed
    assert trades_xlsx.build_historical_fill_feed(report) == feed
    bad_report = copy.deepcopy(report)
    bad_report["schema"] = "other"
    with pytest.raises(PortfolioError) as exc:
        trades_xlsx.build_historical_fill_reconciliation_feed(bad_report)
    assert exc.value.code == "UNSUPPORTED_SCHEMA"


def test_feed_rejects_invalid_source_fee_and_rows() -> None:
    report = trades_xlsx.parse_angel_one_trades_xlsx(_workbook(_base_rows()))
    for mutate in (
        lambda item: item.pop("source"),
        lambda item: item["source"].__setitem__("sha256", "short"),
        lambda item: item["source"].__setitem__("receipt", "bad"),
        lambda item: item.__setitem__("trades", {}),
        lambda item: item["trades"].__setitem__(0, "not-a-map"),
        lambda item: item["trades"][0].__setitem__("classification", "OTHER"),
        lambda item: item["trades"][0].__setitem__("fee_breakdown_paise", {}),
        lambda item: item["trades"][0].__setitem__("total_fee_paise", 1),
    ):
        mutated = copy.deepcopy(report)
        mutate(mutated)
        with pytest.raises(PortfolioError) as exc:
            trades_xlsx.build_historical_fill_reconciliation_feed(mutated)
        assert exc.value.code in {"MALFORMED_RESPONSE", "UNSUPPORTED_SCHEMA"}


def test_cli_helpers_emit_deterministic_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tmp_path.chmod(0o700)
    payload = _workbook(_base_rows())
    source = tmp_path / "synthetic-trades.xlsx"
    source.write_bytes(payload)
    assert trades_xlsx.main(["--input", str(source)]) == 0
    first = capsys.readouterr().out
    assert json.loads(first) == trades_xlsx.parse_angel_one_trades_xlsx(payload)
    assert trades_xlsx.main(["--input", str(source)]) == 0
    assert capsys.readouterr().out == first
    output = tmp_path / "normalized.json"
    assert trades_xlsx.main(["--input", str(source), "--output", str(output)]) == 0
    assert output.read_text(encoding="utf-8") == first
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert (
        trades_xlsx.main(
            [
                "--input",
                str(source),
                "--output-kind",
                "reconciliation-feed",
                "--format",
                "xlsx",
            ]
        )
        == 0
    )
    feed = json.loads(capsys.readouterr().out)
    assert feed["schema"] == trades_xlsx.RECONCILIATION_FEED_SCHEMA
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"not an xlsx")
    assert trades_xlsx.main(["--input", str(bad)]) == 2
    error = capsys.readouterr().err
    assert "MALFORMED_RESPONSE" in error
    assert str(tmp_path) not in error
    assert trades_xlsx.main(["--bad-arg"]) == 2
    assert json.loads(capsys.readouterr().err)["code"] == "INVALID_ARGUMENT"


def test_product_alias_columns_agree_or_fail_conflicting_field_alias() -> None:
    base = dict(zip(trades_xlsx.REQUIRED_COLUMNS, _base_rows()[0], strict=True))
    for header_tail, values_tail in (
        (["Product", "Product Type"], {"Product": "CNC", "Product Type": "MIS"}),
        (["Product Type", "Product"], {"Product Type": "MIS", "Product": "CNC"}),
        (["Product", "Product Type"], {"Product": "CNC", "Product Type": ""}),
    ):
        header = [*trades_xlsx.REQUIRED_COLUMNS, *header_tail]
        row_values = {**base, **values_tail}
        row = [row_values.get(column, "") for column in header]
        with pytest.raises(PortfolioError) as exc:
            trades_xlsx.parse_angel_one_trades_xlsx(_custom_workbook(header, [row]))
        assert exc.value.code == "CONFLICTING_FIELD_ALIAS"

    for product_value, expected in (
        ("CNC", "EQUITY_CASH_DELIVERY"),
        ("MIS", "EXTERNAL"),
    ):
        header = [*trades_xlsx.REQUIRED_COLUMNS, "Product", "Product Type"]
        row_values = {
            **base,
            "Product": product_value,
            "Product Type": product_value,
        }
        row = [row_values.get(column, "") for column in header]
        report = trades_xlsx.parse_angel_one_trades_xlsx(
            _custom_workbook(header, [row])
        )
        assert report["trades"][0]["classification"] == expected

    single_header = [*trades_xlsx.REQUIRED_COLUMNS, "Product"]
    single_values = {**base, "Product": "MIS"}
    single_row = [single_values.get(column, "") for column in single_header]
    single_report = trades_xlsx.parse_angel_one_trades_xlsx(
        _custom_workbook(single_header, [single_row])
    )
    assert single_report["trades"][0]["classification"] == "EXTERNAL"


def test_brought_forward_both_ids_fail_closed_and_lowercase_suffix_valid() -> None:
    values: dict[str, Any] = {
        "Scrip/Contract": "SYNTHETIC FUT (BF)",
        "Buy/Sell": "BUY",
        "Buy Price": "1000.00",
        "Quantity": 1,
        "Order Type": "LIMIT",
        "Segment": "FUTURES",
        "Exchange": "NFO",
        "Order ID": "ORD-BF",
        "Trade ID": "TRD-BF",
        "Date": SERIAL_2026_12_18,
    }
    with pytest.raises(PortfolioError) as exc:
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook([_row(**values)]))
    assert exc.value.code == "MALFORMED_RESPONSE"
    assert exc.value.message == "brought-forward row is invalid"
    assert "ORD-BF" not in exc.value.message
    assert "TRD-BF" not in exc.value.message
    with pytest.raises(PortfolioError) as exc:
        trades_xlsx.parse_angel_one_trades_xlsx(
            _workbook([*_base_rows(), _row(**values)])
        )
    assert exc.value.code == "MALFORMED_RESPONSE"

    valid = {
        **values,
        "Scrip/Contract": "SYNTHETIC FUT (bf)  ",
        "Order ID": "",
        "Trade ID": "",
    }
    report = trades_xlsx.parse_angel_one_trades_xlsx(_workbook([_row(**valid)]))
    assert report["trades"] == []
    assert report["orders"] == []
    assert report["summary"]["brought_forward_row_count"] == 1
    assert report["summary"]["notional_paise"] == 0
    assert report["brought_forward_rows"][0]["classification"] == "EXTERNAL"


def test_order_type_external_tokens_classify_csv_rows_external() -> None:
    header = list(trades_xlsx.REQUIRED_COLUMNS)
    values = dict(zip(header, _base_rows()[0], strict=True))
    values["Order Type"] = "MIS"
    row = [values.get(column, "") for column in header]
    report = trades_xlsx.parse_trades_report(
        csv_bytes([header, row]), source_format="csv"
    )
    assert report["trades"][0]["classification"] == "EXTERNAL"
    assert report["summary"]["equity_delivery_trade_count"] == 0
    assert report["summary"]["external_trade_count"] == 1

    product_header = [*header, "Product"]
    product_values = {**values, "Product": "CNC", "Order Type": "NRML"}
    product_row = [product_values.get(column, "") for column in product_header]
    product_report = trades_xlsx.parse_trades_report(
        csv_bytes([product_header, product_row]), source_format="csv"
    )
    assert product_report["trades"][0]["classification"] == "EXTERNAL"
