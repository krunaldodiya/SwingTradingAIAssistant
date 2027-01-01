"""Shared synthetic-only fixtures for statement importer/reconciliation tests."""

from __future__ import annotations

import csv
import io
import zipfile
from typing import Any
from xml.sax.saxutils import escape

SERIAL_2026_12_18 = 46374
SYNTHETIC_CLIENT = "SYNTH-CLIENT-7Q"


def column_letter(index: int) -> str:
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
        if value.startswith("__inline__"):
            text = escape(value.removeprefix("__inline__"))
            return f'<c r="{reference}" t="inlineStr"><is><t>{text}</t></is></c>'
        if value not in string_index:
            string_index[value] = len(strings)
            strings.append(value)
        return f'<c r="{reference}" t="s"><v>{string_index[value]}</v></c>'
    raise AssertionError("unsupported synthetic cell value")


def _worksheet_xml(
    rows: list[list[Any]],
    string_index: dict[str, int],
    strings: list[str],
) -> str:
    sheet_rows: list[str] = []
    for row_number, row in enumerate(rows, start=1):
        cells = [
            _cell_xml(
                f"{column_letter(column)}{row_number}",
                value,
                string_index,
                strings,
            )
            for column, value in enumerate(row)
            if value is not None and value != ""
        ]
        sheet_rows.append(f'<row r="{row_number}">{"".join(cells)}</row>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(sheet_rows)}</sheetData>"
        "</worksheet>"
    )


def xlsx_bytes(
    sheets: list[tuple[str, list[list[Any]]]],
    *,
    date1904: str | None = None,
    include_workbook: bool = True,
    overrides: dict[str, str | bytes] | None = None,
) -> bytes:
    strings: list[str] = []
    string_index: dict[str, int] = {}
    worksheet_xml = [
        (f"xl/worksheets/sheet{index}.xml", _worksheet_xml(rows, string_index, strings))
        for index, (_name, rows) in enumerate(sheets, start=1)
    ]
    shared_xml = "".join(f"<si><t>{escape(value)}</t></si>" for value in strings)
    shared_strings_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'count="{len(strings)}" uniqueCount="{len(strings)}">'
        f"{shared_xml}</sst>"
    )
    output = io.BytesIO()
    entries: dict[str, str | bytes] = dict(worksheet_xml)
    if strings:
        entries["xl/sharedStrings.xml"] = shared_strings_xml
    if include_workbook:
        workbook_pr = (
            f'<workbookPr date1904="{date1904}"/>' if date1904 is not None else ""
        )
        sheet_entries = "".join(
            f'<sheet name="{escape(name)}" sheetId="{index}" r:id="rId{index}"/>'
            for index, (name, _rows) in enumerate(sheets, start=1)
        )
        relationships = "".join(
            f'<Relationship Id="rId{index}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{index}.xml"/>'
            for index in range(1, len(sheets) + 1)
        )
        entries["xl/workbook.xml"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f"{workbook_pr}<sheets>{sheet_entries}</sheets>"
            "</workbook>"
        )
        entries["xl/_rels/workbook.xml.rels"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f"{relationships}</Relationships>"
        )
    if overrides:
        entries.update(overrides)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in entries.items():
            stream = payload if isinstance(payload, bytes) else payload.encode("utf-8")
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, stream)
    return output.getvalue()


def single_sheet_xlsx(
    rows: list[list[Any]],
    *,
    sheet_name: str = "Sheet1",
    date1904: str | None = None,
    include_workbook: bool = True,
    overrides: dict[str, str | bytes] | None = None,
) -> bytes:
    return xlsx_bytes(
        [(sheet_name, rows)],
        date1904=date1904,
        include_workbook=include_workbook,
        overrides=overrides,
    )


def csv_bytes(rows: list[list[Any]]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    for row in rows:
        writer.writerow(["" if value is None else value for value in row])
    return stream.getvalue().encode("utf-8")


def contract_fill(**overrides: Any) -> dict[str, Any]:
    fill: dict[str, Any] = {
        "broker_order_id": "ORD1",
        "broker_trade_id": "TRD1",
        "session": "2026-12-18",
        "isin": "INE000A01001",
        "symbol": "SYNTH1",
        "segment": "EQUITY",
        "series_or_product": "EQ",
        "side": "BUY",
        "quantity": 10,
        "price_paise": 10000,
        "trade_timestamp_ist": "2026-12-18T10:15:00+05:30",
        "date_only": False,
        "classification": "EQUITY_CASH_DELIVERY",
        "allocation": None,
    }
    fill.update(overrides)
    return fill


def contract_charges(**overrides: Any) -> dict[str, Any]:
    charges: dict[str, Any] = {
        "fee_scope": "SESSION_TOTAL",
        "brokerage_paise": 2000,
        "stt_paise": 1000,
        "gst_paise": 360,
        "stamp_paise": 0,
        "sebi_exchange_paise": 0,
        "dp_paise": 0,
        "other_paise": 0,
        "total_fee_paise": 3360,
        "fees_complete": True,
    }
    charges.update(overrides)
    return charges


def contract_note_document(
    *,
    fills: list[dict[str, Any]] | None = None,
    charges: dict[str, Any] | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "schema": "broker-contract-note-report@v1",
        "source_type": "contract_note",
        "source_sha256": "a" * 64,
        "source_format": "pdf",
        "statement_session": "2026-12-18",
        "account_label": "CN_ACCOUNT",
        "fills": [contract_fill()] if fills is None else fills,
        "charges": contract_charges() if charges is None else charges,
        "parser_version": "local-pypdf-v1",
        "no_cloud_upload": True,
    }
    doc.update(overrides)
    return doc


def trades_report_row(*, product: str = "", **overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "trade_id": "TRD1",
        "order_id": "ORD1",
        "scrip": "SYNTH1",
        "side": "BUY",
        "order_type": "LIMIT",
        "product": product,
        "segment": "CAPITAL",
        "exchange": "NSE",
        "classification": "EQUITY_CASH_DELIVERY",
        "attribution": "UNATTRIBUTED_EQUITY",
        "allocation": None,
        "managed_by": None,
        "ownership_confirmation_required": False,
        "is_fill": True,
        "session": "2026-12-18",
        "quantity": 10,
        "price_paise": 10000,
        "gross_paise": 100000,
        "notional_paise": 100000,
        "fee_breakdown_paise": {
            "brokerage_paise": 2000,
            "gst_paise": 360,
            "stt_paise": 1000,
            "sebi_tax_paise": 0,
            "exchange_turnover_charges_paise": 0,
            "stamp_duty_paise": 0,
            "other_charges_paise": 0,
            "ipft_charges_paise": 0,
        },
        "brokerage_paise": 2000,
        "stt_paise": 1000,
        "gst_paise": 360,
        "stamp_paise": 0,
        "sebi_exchange_paise": 0,
        "other_paise": 0,
        "total_fee_paise": 3360,
        "total_fees_paise": 3360,
        "fees_complete": True,
        "fee_scope": "PER_FILL",
        "fee_components_complete": True,
        "net_cash_paise": -103360,
        "net_cash_effect_paise": -103360,
        "settlement_date": None,
    }
    row.update(overrides)
    return row


def trades_report_document(
    *,
    rows: list[dict[str, Any]] | None = None,
    source_sha256: str = "b" * 64,
    source_format: str = "xlsx",
    from_date: str = "2026-12-18",
    to_date: str = "2026-12-18",
) -> dict[str, Any]:
    return {
        "schema": "angel-one-trades-report@v1",
        "source_format": source_format,
        "source": {
            "format": "ANGEL_ONE_TRADES_AND_CHARGES",
            "sha256": source_sha256,
            "receipt": f"angel-one-trades-report-sha256:{source_sha256}",
            "bytes": 123,
        },
        "source_receipt": f"angel-one-trades-report-sha256:{source_sha256}",
        "requires_human_confirmation": True,
        "ledger_mutated": False,
        "auto_ledger_write_supported": False,
        "equity_allocation_assigned": False,
        "summary": {
            "from_date": from_date,
            "to_date": to_date,
        },
        "trades": [trades_report_row()] if rows is None else rows,
    }


def smartapi_trade_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "trade_id": "TRD1",
        "order_id": "ORD1",
        "symbol": "SYNTH1",
        "exchange": "NSE",
        "symbol_token": "1001",
        "side": "BUY",
        "product_type": "DELIVERY",
        "quantity": 10.0,
        "price": 100.0,
        "trade_value": 1000.0,
        "reported_at": "2026-12-18T10:15:00+05:30",
    }
    row.update(overrides)
    return row


def smartapi_section_document(
    records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "account_id": "synthetic-account",
        "broker": "ANGEL_ONE",
        "section": "trades",
        "retrieved_at": "2026-12-18T10:30:00+00:00",
        "status": "OK",
        "source": "ANGEL_ONE_TRADES",
        "records": [smartapi_trade_row()] if records is None else records,
        "limitations": ["BROKER_READ_ONLY", "POINT_IN_TIME_SNAPSHOT"],
    }
