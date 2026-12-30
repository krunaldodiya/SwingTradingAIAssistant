from __future__ import annotations

import copy
import hashlib
import json
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import pytest

from swing_trading_ai_assistant.portfolio import angel_one_trades_xlsx as trades_xlsx
from swing_trading_ai_assistant.portfolio.errors import PortfolioError

SERIAL_2026_12_18 = 46374
HEADER_ROWS = [
    ["Trades and Charges"],
    ["Client Code:", "SYNTHETIC-CLIENT-SECRET-7Q"],
    ["Client Name:", "Synthetic Owner"],
    ["From Date:", "2026-12-01", "To Date:", "2026-12-18"],
    [],
    ["TradeBook And Charges"],
]


def _column_letter(index: int) -> str:
    result = ""
    current = index + 1
    while current:
        current, remainder = divmod(current - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _cell_xml(
    reference: str,
    value: Any,
    string_index: dict[str, int],
    strings: list[str],
) -> str:
    if isinstance(value, bool):
        text = "1" if value else "0"
        return f'<c r="{reference}" t="b"><v>{text}</v></c>'
    if isinstance(value, (int, float)):
        return f'<c r="{reference}"><v>{value}</v></c>'
    if isinstance(value, str):
        if value not in string_index:
            string_index[value] = len(strings)
            strings.append(value)
        return f'<c r="{reference}" t="s"><v>{string_index[value]}</v></c>'
    raise AssertionError("unsupported synthetic cell value")


def _xlsx_bytes(
    rows: list[list[Any]],
    *,
    headers: list[str] | None = None,
    include_workbook: bool = True,
) -> bytes:
    _ = headers
    strings: list[str] = []
    string_index: dict[str, int] = {}
    sheet_rows: list[str] = []
    for row_number, row in enumerate(rows, start=1):
        cells = [
            _cell_xml(
                f"{_column_letter(column)}{row_number}",
                value,
                string_index,
                strings,
            )
            for column, value in enumerate(row)
            if value is not None and value != ""
        ]
        sheet_rows.append(f'<row r="{row_number}">{"".join(cells)}</row>')
    shared_xml = "".join(f"<si><t>{escape(value)}</t></si>" for value in strings)
    worksheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(sheet_rows)}</sheetData>"
        "</worksheet>"
    )
    shared_strings_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'count="{len(strings)}" uniqueCount="{len(strings)}">'
        f"{shared_xml}</sst>"
    )
    output = BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/worksheets/sheet1.xml", worksheet_xml)
        if strings:
            archive.writestr("xl/sharedStrings.xml", shared_strings_xml)
        if include_workbook:
            archive.writestr(
                "xl/workbook.xml",
                (
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                    '<sheets><sheet name="TradeBook And Charges" sheetId="1" r:id="rId1"/></sheets>'
                    "</workbook>"
                ),
            )
            archive.writestr(
                "xl/_rels/workbook.xml.rels",
                (
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" '
                    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                    'Target="worksheets/sheet1.xml"/></Relationships>'
                ),
            )
    return output.getvalue()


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
) -> bytes:
    header = _headers(omit_column)
    rows = [
        *(HEADER_ROWS if header_rows is None else header_rows),
        header,
        *data_rows,
    ]
    return _xlsx_bytes(rows, include_workbook=include_workbook)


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
    assert report["schema"] == trades_xlsx.TRADES_XLSX_SCHEMA
    assert report["summary"]["table_title"] == "TradeBook And Charges"
    assert report["summary"]["from_date"] == "2026-12-01"
    assert report["summary"]["to_date"] == "2026-12-18"
    assert report["summary"]["client_code_present"] is True
    assert report["summary"]["client_code_redacted"] is True
    assert report["summary"]["raw_header_values_echoed"] is False
    assert report["summary"]["trade_count"] == 2
    assert report["summary"]["order_count"] == 1
    assert report["summary"]["fee_split_row_count"] == 1
    assert report["summary"]["equity_delivery_trade_count"] == 2
    assert report["summary"]["external_trade_count"] == 0
    assert report["summary"]["gross_paise"] == 100_600
    assert report["summary"]["total_fees_paise"] == 4_620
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
    assert report["summary"]["net_cash_paise"] == -105_220
    assert len(report["trades"]) == 2
    assert len(report["orders"]) == 1
    assert len(report["split_charge_rows"]) == 1
    order = report["orders"][0]
    assert order["order_id"] == "SYN-ORD-EQ-1"
    assert order["classification"] == trades_xlsx.EQUITY_DELIVERY_CLASSIFICATION
    assert order["allocation"] is None
    assert order["ownership_confirmation_required"] is True
    assert order["quantity"] == 10
    assert order["fill_count"] == 2
    assert order["total_fees_paise"] == 4_620
    assert order["net_cash_paise"] == -105_220
    assert order["fee_split_allocation_method"] == (
        "PROPORTIONAL_BY_QUANTITY_LARGEST_REMAINDER"
    )
    first, second = report["trades"]
    assert first["trade_id"] == "SYN-TRD-EQ-1"
    assert first["session"] == "2026-12-18"
    assert first["total_fees_paise"] == 1_968
    assert first["allocated_fee_split_paise"] == 968
    assert first["net_cash_paise"] == -(40_000 + 1_968)
    assert second["trade_id"] == "SYN-TRD-EQ-2"
    assert second["total_fees_paise"] == 2_652
    assert second["allocated_fee_split_paise"] == 1_452
    assert second["net_cash_paise"] == -(60_600 + 2_652)
    assert sum(int(trade["quantity"]) for trade in report["trades"]) == 10
    assert "SYNTHETIC-CLIENT-SECRET-7Q" not in json.dumps(report, sort_keys=True)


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


def test_replay_idempotence_deterministic_output_and_receipt_binding() -> None:
    payload = _workbook(_base_rows())
    first = trades_xlsx.parse_angel_one_trades_xlsx(payload)
    second = trades_xlsx.parse_angel_one_trades_xlsx(payload)
    assert first == second
    assert trades_xlsx.canonical_json(first) == trades_xlsx.canonical_json(second)
    digest = hashlib.sha256(payload).hexdigest()
    assert first["source"]["sha256"] == digest
    assert first["source"]["receipt"] == (
        f"angel-one-trades-history-xlsx-sha256:{digest}"
    )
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
        ("Quantity", "ten", "MALFORMED_NUMERIC"),
        ("Brokerage", "NaN", "MALFORMED_NUMERIC"),
        ("Quantity", "-1", "INVALID_QUANTITY"),
        ("Brokerage", "-0.01", "NEGATIVE_NUMERIC"),
        ("Date", 60, "INVALID_DATE"),
        ("Buy/Sell", "HOLD", "UNSUPPORTED_SIDE"),
        ("Segment", "CRYPTO", "UNSUPPORTED_SEGMENT"),
    ],
)
def test_fail_closed_cases(column: str, value: Any, code: str) -> None:
    rows = _base_rows()
    rows[0][trades_xlsx.REQUIRED_COLUMNS.index(column)] = value
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook(rows))
    assert exc_info.value.code == code


def test_fail_closed_duplicate_trade_id() -> None:
    rows = _base_rows()
    duplicate = copy.deepcopy(rows[0])
    rows.append(duplicate)
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook(rows))
    assert exc_info.value.code == "DUPLICATE_TRADE_ID"


def test_fail_closed_orphan_zero_quantity_charge_row() -> None:
    rows = _base_rows()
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
    rows.append(orphan)
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook(rows))
    assert exc_info.value.code == "ORPHAN_FEE_SPLIT_ROW"

    missing_order = copy.deepcopy(orphan)
    missing_order[trades_xlsx.REQUIRED_COLUMNS.index("Order ID")] = ""
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(
            _workbook([*_base_rows(), missing_order])
        )
    assert exc_info.value.code == "ORPHAN_FEE_SPLIT_ROW"


def test_fail_closed_missing_required_column() -> None:
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(
            _workbook(_base_rows(), omit_column="GST")
        )
    assert exc_info.value.code == "MISSING_REQUIRED_COLUMN"


def test_fail_closed_invalid_excel_serial_date() -> None:
    rows = _base_rows()
    rows[0][trades_xlsx.REQUIRED_COLUMNS.index("Date")] = 0
    with pytest.raises(PortfolioError) as exc_info:
        trades_xlsx.parse_angel_one_trades_xlsx(_workbook(rows))
    assert exc_info.value.code == "INVALID_DATE"


def test_redaction_privacy_client_code_not_in_summary_or_errors(
    tmp_path: Path, capsys: Any
) -> None:
    client_code_canary = "SYNTHETIC-CLIENT-SECRET-7Q"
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
    assert trades_xlsx.main(["--input", str(source)]) == 2
    assert client_code_canary not in capsys.readouterr().err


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
    assert feed["fabricated_timestamps"] is False
    assert feed["existing_safety_checks_required"] is True
    assert len(feed["rows"]) == 2
    equity, external = feed["rows"]
    assert equity["classification"] == trades_xlsx.EQUITY_DELIVERY_CLASSIFICATION
    assert equity["allocation"] is None
    assert equity["requires_explicit_allocation"] is True
    assert equity["ownership_confirmation_required"] is True
    assert equity["reported_at"] is None
    assert equity["timestamp_precision"] == "DATE_ONLY"
    assert equity["source_receipt"] == report["source"]["receipt"]
    assert equity["statement_reconciled"] is False
    assert equity["ledger_mutation_allowed"] is False
    assert external["classification"] == trades_xlsx.EXTERNAL_CLASSIFICATION
    assert external["allocation"] is None
    assert external["managed_by"] == "EXTERNAL"
    assert external["requires_explicit_allocation"] is False
    assert external["ownership_confirmation_required"] is False
    assert external["reported_at"] is None
    assert external["net_cash_paise"] == 500_000 - 3_860
    assert trades_xlsx.build_reconciliation_feed(report) == feed


def test_cli_helpers_emit_deterministic_json(tmp_path: Path, capsys: Any) -> None:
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

    from swing_trading_ai_assistant.portfolio import cli  # noqa: PLC0415

    assert cli.main(["import-trades-xlsx", "--input", str(source)]) == 0
    assert capsys.readouterr().out == first
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"not an xlsx")
    assert trades_xlsx.main(["--input", str(bad)]) == 2
    error = capsys.readouterr().err
    assert "INVALID_XLSX" in error
    assert str(tmp_path) not in error
    assert cli.main(["import-trades-xlsx", "--input", str(bad)]) == 2
    assert "INVALID_XLSX" in capsys.readouterr().err
