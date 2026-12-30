"""Offline, stdlib-only Angel One Trades and Charges XLSX importer.

This module reads an Angel One ``Trades_History_*.xlsx`` report directly from
its ZIP/XML parts without third-party spreadsheet dependencies, validates every
monetary value in exact Decimal paise, rolls zero-quantity brokerage-split rows
onto their matching order, and emits a deterministic normalized report bound
to the SHA-256 digest of the input bytes.

It never writes a ledger, never calls a broker API, never fabricates a trade
time, and never prompts for ownership confirmation on non-equity activity:
non-equity rows are always classified ``EXTERNAL`` with ``allocation: null``
under the standing PR #660 rule.  Equity cash-delivery rows remain
unattributed until an explicit strategy allocation is supplied by an
authorised reconciliation step.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import posixpath
import re
import sys
import zipfile
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from decimal import ROUND_FLOOR, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final, cast
from xml.etree import ElementTree

from .errors import PortfolioError

TRADES_XLSX_SCHEMA: Final = "angel-one-trades-history-xlsx@v1"
RECONCILIATION_FEED_SCHEMA: Final = "angel-one-trades-history-reconciliation-feed@v1"
RECEIPT_PREFIX: Final = "angel-one-trades-history-xlsx-sha256:"
MAX_XLSX_BYTES: Final = 16_000_000
MAX_XML_BYTES: Final = 64_000_000
MAX_TOTAL_UNCOMPRESSED_BYTES: Final = 128_000_000
MAX_ZIP_ENTRIES: Final = 256
MAX_ROWS: Final = 50_000
MAX_COLUMNS: Final = 200
MAX_ID_LENGTH: Final = 256
MAX_TEXT_LENGTH: Final = 300
MAX_AMOUNT_PAISE: Final = 10**18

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
EQUITY_DELIVERY_CLASSIFICATION: Final = "EQUITY_DELIVERY"
EXTERNAL_CLASSIFICATION: Final = "EXTERNAL"
_NSE_EXCHANGE: Final = "NSE"

_EQUITY_SEGMENT_TOKENS: Final[frozenset[str]] = frozenset(
    {"CAPITAL", "DELIVERY", "EQUITY", "CASH", "EQ", "NSEEQ"}
)
_EXTERNAL_SEGMENT_TOKENS: Final[frozenset[str]] = frozenset(
    {
        "FUTURE",
        "FUTURES",
        "FUTURESANDOPTIONS",
        "FNO",
        "FO",
        "OPTION",
        "OPTIONS",
        "DERIVATIVE",
        "DERIVATIVES",
        "INTRADAY",
        "INTRADAYTRADING",
        "MIS",
        "CARRYFORWARD",
        "CARRY",
        "COMMODITY",
        "COMMODITIES",
        "CURRENCY",
        "CURRENCIES",
        "BOND",
        "BONDS",
        "MUTUALFUND",
        "MUTUALFUNDS",
        "MF",
        "NFO",
        "BFO",
        "MCX",
        "CDS",
        "NSEFO",
        "NSECOM",
        "NCDEX",
        "FUTIDX",
        "FUTSTK",
        "OPTIDX",
        "OPTSTK",
    }
)
_EXTERNAL_EXCHANGE_TOKENS: Final[frozenset[str]] = frozenset(
    {
        "BSE",
        "NFO",
        "BFO",
        "MCX",
        "CDS",
        "NSEFO",
        "NSECOM",
        "NCDEX",
        "NSECURRENCY",
        "NSECOMMODITY",
    }
)
_DELIVERY_PRODUCT_TOKENS: Final[frozenset[str]] = frozenset(
    {"DELIVERY", "CNC", "CASH", "EQ", "EQUITY", "NORMAL", "Y", "YES"}
)
_EXTERNAL_PRODUCT_TOKENS: Final[frozenset[str]] = frozenset(
    {
        "INTRADAY",
        "MIS",
        "CARRYFORWARD",
        "CARRY",
        "NRML",
        "BO",
        "CO",
        "MTF",
        "FUTURE",
        "FUTURES",
        "OPTION",
        "OPTIONS",
        "FNO",
        "FO",
        "FUTIDX",
        "FUTSTK",
        "OPTIDX",
        "OPTSTK",
        "COMMODITY",
        "CURRENCY",
        "BOND",
        "MUTUALFUND",
        "MF",
        "N",
        "NO",
    }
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
_SENSITIVE_HEADER_MARKERS: Final[tuple[tuple[str, str], ...]] = (
    ("client code", "client_code"),
    ("client id", "client_code"),
    ("client name", "client_name"),
    ("mobile", "mobile"),
    ("email", "email"),
    ("pan", "pan"),
    ("dp id", "dp_id"),
    ("account id", "account_id"),
    ("account", "account_id"),
)
_SAFE_TABLE_TITLES: Final[tuple[str, ...]] = (
    "TradeBook And Charges",
    "Trades and Charges",
)
_HEADER_LABELS: Final[frozenset[str]] = frozenset(
    {
        "client code",
        "client id",
        "client name",
        "from date",
        "to date",
        "from",
        "to",
        "period",
        "report",
        "tradebook and charges",
        "trades and charges",
    }
)


class TradesXlsxError(PortfolioError):
    """Typed fail-closed error with privacy-safe, fixed messages."""


AngelOneTradesXlsxError = TradesXlsxError


def _error(code: str, message: str) -> TradesXlsxError:
    return TradesXlsxError(code, message)


def _canonical_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def _token(value: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "", value.upper())


_REQUIRED_BY_CANONICAL: Final[dict[str, str]] = {
    _canonical_text(column): column for column in REQUIRED_COLUMNS
}


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _xml_root(payload: bytes) -> ElementTree.Element:
    upper = payload.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise _error("INVALID_XLSX", "XLSX XML declarations are not allowed")
    try:
        return ElementTree.fromstring(payload)  # noqa: S314 - no DTD/entities
    except ElementTree.ParseError as exc:
        raise _error("INVALID_XLSX", "XLSX XML part is malformed") from exc


def _read_zip_entry(archive: zipfile.ZipFile, name: str) -> bytes | None:
    try:
        info = archive.getinfo(name)
    except KeyError:
        return None
    if info.is_dir() or info.file_size > MAX_XML_BYTES:
        raise _error("INVALID_XLSX", "XLSX entry exceeds the safe size bound")
    try:
        with archive.open(info) as handle:
            payload = handle.read(MAX_XML_BYTES + 1)
    except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
        raise _error("INVALID_XLSX", "XLSX entry is unreadable") from exc
    if len(payload) > MAX_XML_BYTES:
        raise _error("INVALID_XLSX", "XLSX entry exceeds the safe size bound")
    return payload


def _worksheet_paths(archive: zipfile.ZipFile) -> list[str]:  # noqa: C901
    names = set(archive.namelist())
    paths: list[str] = []
    workbook = _read_zip_entry(archive, "xl/workbook.xml")
    relationships = _read_zip_entry(archive, "xl/_rels/workbook.xml.rels")
    if workbook is not None and relationships is not None:
        workbook_root = _xml_root(workbook)
        rel_root = _xml_root(relationships)
        targets: dict[str, str] = {}
        for rel in rel_root.iter():
            if _local_name(rel.tag) != "Relationship":
                continue
            rel_id = rel.attrib.get("Id")
            target = rel.attrib.get("Target")
            if rel_id and target:
                targets[rel_id] = target
        for element in workbook_root.iter():
            if _local_name(element.tag) != "sheet":
                continue
            rel_id = next(
                (
                    value
                    for key, value in element.attrib.items()
                    if key.endswith("}id") or key == "r:id"
                ),
                None,
            )
            target = targets.get(rel_id or "")
            if target:
                clean = target.lstrip("/")
                candidate = (
                    posixpath.normpath(clean)
                    if clean.startswith("xl/")
                    else posixpath.normpath(posixpath.join("xl", clean))
                )
                if candidate in names and candidate not in paths:
                    paths.append(candidate)
    if not paths:
        paths = sorted(
            name
            for name in names
            if name.startswith("xl/worksheets/")
            and name.endswith(".xml")
            and not name.endswith(".rels")
        )
    if not paths:
        raise _error("INVALID_XLSX", "XLSX workbook has no worksheet")
    return paths


def _collect_text(element: ElementTree.Element) -> str:
    return "".join(
        child.text or "" for child in element.iter() if _local_name(child.tag) == "t"
    )


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    payload = _read_zip_entry(archive, "xl/sharedStrings.xml")
    if payload is None:
        return []
    root = _xml_root(payload)
    return [_collect_text(child) for child in root if _local_name(child.tag) == "si"]


def _column_index(reference: str) -> tuple[int, int]:
    match = re.fullmatch(r"([A-Za-z]+)([0-9]+)", reference)
    if match is None:
        raise _error("INVALID_XLSX", "XLSX cell reference is malformed")
    letters, row_text = match.groups()
    column = 0
    for character in letters.upper():
        column = column * 26 + (ord(character) - ord("A") + 1)
    row = int(row_text)
    if row < 1 or column < 1:
        raise _error("INVALID_XLSX", "XLSX cell reference is malformed")
    return row, column - 1


def _cell_value(cell: ElementTree.Element, shared: Sequence[str]) -> str:
    cell_type = cell.attrib.get("t", "")
    value_node: ElementTree.Element | None = None
    inline_node: ElementTree.Element | None = None
    for child in cell:
        local = _local_name(child.tag)
        if local == "v":
            value_node = child
        elif local == "is":
            inline_node = child
    if cell_type == "s":
        raw = "" if value_node is None else (value_node.text or "")
        try:
            index = int(raw)
        except ValueError as exc:
            raise _error("INVALID_XLSX", "XLSX shared string index is invalid") from exc
        if index < 0 or index >= len(shared):
            raise _error("INVALID_XLSX", "XLSX shared string index is out of range")
        return shared[index]
    if cell_type == "inlineStr":
        return "" if inline_node is None else _collect_text(inline_node)
    if cell_type == "b":
        raw = "" if value_node is None else (value_node.text or "").strip()
        return "TRUE" if raw == "1" else "FALSE" if raw == "0" else raw
    if value_node is None:
        return ""
    return value_node.text or ""


def _sheet_rows(  # noqa: C901
    archive: zipfile.ZipFile,
    shared: Sequence[str],
    path: str,
) -> list[list[str]]:
    payload = _read_zip_entry(archive, path)
    if payload is None:
        raise _error("INVALID_XLSX", "XLSX worksheet is missing")
    root = _xml_root(payload)
    sheet_data = next(
        (node for node in root.iter() if _local_name(node.tag) == "sheetData"),
        None,
    )
    if sheet_data is None:
        raise _error("INVALID_XLSX", "XLSX worksheet has no sheetData")
    rows_by_number: dict[int, dict[int, str]] = {}
    next_row = 0
    for row_node in sheet_data:
        if _local_name(row_node.tag) != "row":
            continue
        raw_row = row_node.attrib.get("r")
        if raw_row is None:
            row_number = next_row + 1
        else:
            try:
                row_number = int(raw_row)
            except ValueError as exc:
                raise _error("INVALID_XLSX", "XLSX row number is invalid") from exc
        if row_number < 1 or row_number > MAX_ROWS:
            raise _error("INVALID_XLSX", "XLSX row number exceeds the safe bound")
        next_row = row_number
        cells: dict[int, str] = {}
        next_column = 0
        for cell in row_node:
            if _local_name(cell.tag) != "c":
                continue
            reference = cell.attrib.get("r")
            if reference is None:
                column = next_column
            else:
                _row, column = _column_index(reference)
            if column >= MAX_COLUMNS:
                raise _error("INVALID_XLSX", "XLSX column exceeds the safe bound")
            next_column = column + 1
            value = _cell_value(cell, shared)
            if value != "":
                cells[column] = value
        if cells:
            rows_by_number[row_number] = cells
    rows: list[list[str]] = []
    for row_number in sorted(rows_by_number):
        cells = rows_by_number[row_number]
        width = max(cells) + 1
        rows.append([cells.get(index, "").strip() for index in range(width)])
    return rows


def _read_xlsx_sheets(payload: bytes) -> list[list[list[str]]]:
    if type(payload) is not bytes:
        raise _error("INVALID_XLSX", "XLSX input must be bytes")
    if not payload:
        raise _error("INVALID_XLSX", "XLSX input is empty")
    if len(payload) > MAX_XLSX_BYTES:
        raise _error("INVALID_XLSX", "XLSX input exceeds the safe size bound")
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise _error("INVALID_XLSX", "XLSX archive has too many entries")
            total_size = sum(info.file_size for info in infos)
            if total_size > MAX_TOTAL_UNCOMPRESSED_BYTES:
                raise _error(
                    "INVALID_XLSX", "XLSX archive exceeds the uncompressed size bound"
                )
            shared = _shared_strings(archive)
            return [
                _sheet_rows(archive, shared, path) for path in _worksheet_paths(archive)
            ]
    except TradesXlsxError:
        raise
    except (OSError, RuntimeError, zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
        raise _error("INVALID_XLSX", "XLSX input is not a readable workbook") from exc


def read_xlsx_rows(payload: bytes) -> list[list[str]]:
    """Read the first worksheet of a bounded XLSX ZIP package as text rows."""
    sheets = _read_xlsx_sheets(payload)
    if not sheets:
        raise _error("INVALID_XLSX", "XLSX workbook has no worksheet")
    return sheets[0]


def _parse_header_date(value: str) -> str | None:
    text = value.strip()
    if not text:
        return None
    try:
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
            return date.fromisoformat(text).isoformat()
    except ValueError:
        return None
    for pattern in ("%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
    return None


def _header_summary(rows: list[list[str]]) -> dict[str, Any]:  # noqa: C901
    redacted_fields: set[str] = set()
    table_title: str | None = None
    from_date: str | None = None
    to_date: str | None = None
    client_code_present = False
    for row in rows:
        for index, raw_value in enumerate(row):
            value = raw_value.strip()
            if not value:
                continue
            canonical = _canonical_text(value)
            for marker, label in _SENSITIVE_HEADER_MARKERS:
                if marker in canonical:
                    redacted_fields.add(label)
                    if label == "client_code":
                        client_code_present = True
            if ("tradebook" in canonical and "charge" in canonical) or (
                "trades" in canonical and "charges" in canonical
            ):
                table_title = (
                    _SAFE_TABLE_TITLES[0]
                    if "tradebook" in canonical
                    else _SAFE_TABLE_TITLES[1]
                )
            label = canonical
            inline_value = ""
            if ":" in value:
                left, right = value.split(":", 1)
                label = _canonical_text(left)
                inline_value = right.strip()
            if label not in _HEADER_LABELS:
                continue
            if label in {"client code", "client id"}:
                redacted_fields.add("client_code")
                client_code_present = True
                continue
            if label == "client name":
                redacted_fields.add("client_name")
                continue
            value_text = inline_value
            if not value_text and index + 1 < len(row):
                value_text = row[index + 1].strip()
            if label in {"from date", "from"}:
                parsed = _parse_header_date(value_text)
                if parsed is not None:
                    from_date = parsed
            elif label in {"to date", "to"}:
                parsed = _parse_header_date(value_text)
                if parsed is not None:
                    to_date = parsed
    return {
        "header_row_count": len(rows),
        "table_title": table_title,
        "client_code_present": client_code_present,
        "client_code_redacted": True,
        "redacted_header_fields": sorted(redacted_fields),
        "from_date": from_date,
        "to_date": to_date,
        "raw_header_values_echoed": False,
    }


def _find_table_header(
    rows: list[list[str]],
) -> tuple[int, dict[str, int], dict[str, int], dict[str, str]]:
    best_index = -1
    best_matches: dict[str, int] = {}
    best_duplicates: dict[str, int] = {}
    best_count = 0
    for index, row in enumerate(rows):
        matches: dict[str, int] = {}
        duplicates: dict[str, int] = {}
        for column, raw in enumerate(row):
            canonical = _canonical_text(raw)
            required = _REQUIRED_BY_CANONICAL.get(canonical)
            if required is None:
                continue
            if required in matches:
                duplicates[required] = column
                continue
            matches[required] = column
        if len(matches) > best_count:
            best_index = index
            best_matches = matches
            best_duplicates = duplicates
            best_count = len(matches)
    if best_count < 4 or best_index < 0:
        raise _error("MISSING_TRADES_TABLE", "TradeBook And Charges table not found")
    if best_duplicates:
        raise _error(
            "DUPLICATE_REQUIRED_COLUMN",
            "TradeBook And Charges table has duplicate required columns",
        )
    missing = [column for column in REQUIRED_COLUMNS if column not in best_matches]
    if missing:
        raise _error(
            "MISSING_REQUIRED_COLUMN",
            "TradeBook And Charges table is missing required columns: "
            + ", ".join(missing),
        )
    header_row = rows[best_index]
    extra_columns = {
        canonical: column
        for column, raw in enumerate(header_row)
        for canonical in [_canonical_text(raw)]
        if canonical in _PRODUCT_COLUMN_ALIASES
    }
    return best_index, best_matches, extra_columns, _header_summary(rows[:best_index])


def _parse_paise(value: str, *, field: str, allow_blank: bool = True) -> int:
    text = value.strip().replace(",", "")
    if not text:
        if allow_blank:
            return 0
        raise _error("MALFORMED_NUMERIC", f"{field} is required")
    if text.casefold() in {"nan", "+nan", "-nan", "inf", "+inf", "-inf", "infinity"}:
        raise _error("MALFORMED_NUMERIC", f"{field} is not a finite number")
    try:
        numeric = Decimal(text)
    except InvalidOperation as exc:
        raise _error("MALFORMED_NUMERIC", f"{field} is not a number") from exc
    if not numeric.is_finite():
        raise _error("MALFORMED_NUMERIC", f"{field} is not a finite number")
    if numeric < 0:
        raise _error("NEGATIVE_NUMERIC", f"{field} must not be negative")
    scaled = numeric * Decimal(100)
    if scaled != scaled.to_integral_value():
        raise _error("INVALID_PAISE_PRECISION", f"{field} exceeds paise precision")
    paise = int(scaled)
    if abs(paise) > MAX_AMOUNT_PAISE:
        raise _error("MALFORMED_NUMERIC", f"{field} exceeds the safe bound")
    return paise


def _parse_quantity(value: str) -> int:
    text = value.strip().replace(",", "")
    if not text:
        raise _error("INVALID_QUANTITY", "quantity is required")
    if text.casefold() in {"nan", "+nan", "-nan", "inf", "+inf", "-inf", "infinity"}:
        raise _error("MALFORMED_NUMERIC", "quantity is not a finite number")
    try:
        numeric = Decimal(text)
    except InvalidOperation as exc:
        raise _error("MALFORMED_NUMERIC", "quantity is not a number") from exc
    if not numeric.is_finite():
        raise _error("MALFORMED_NUMERIC", "quantity is not a finite number")
    if numeric < 0:
        raise _error("INVALID_QUANTITY", "quantity must not be negative")
    if numeric != numeric.to_integral_value():
        raise _error("INVALID_QUANTITY", "quantity must be a whole number")
    quantity = int(numeric)
    if quantity > MAX_AMOUNT_PAISE:
        raise _error("INVALID_QUANTITY", "quantity exceeds the safe bound")
    return quantity


def _excel_date(value: str) -> tuple[str, date]:
    text = value.strip()
    if not text:
        raise _error("MISSING_DATE", "trade date is required")
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        try:
            parsed = date.fromisoformat(text)
        except ValueError as exc:
            raise _error("INVALID_DATE", "trade date is invalid") from exc
        return parsed.isoformat(), parsed
    if text.casefold() in {"nan", "+nan", "-nan", "inf", "+inf", "-inf", "infinity"}:
        raise _error("INVALID_DATE", "trade date is invalid")
    try:
        serial_decimal = Decimal(text.replace(",", ""))
    except InvalidOperation as exc:
        raise _error("INVALID_DATE", "trade date is invalid") from exc
    if not serial_decimal.is_finite() or serial_decimal < 1:
        raise _error("INVALID_DATE", "trade date is invalid")
    serial = int(serial_decimal.to_integral_value(rounding=ROUND_FLOOR))
    if serial == 60 or serial > 2_958_465:
        raise _error("INVALID_DATE", "trade date serial is invalid")
    try:
        if serial <= 59:
            parsed = date(1899, 12, 31) + timedelta(days=serial)
        else:
            parsed = date(1899, 12, 30) + timedelta(days=serial)
    except (OverflowError, ValueError) as exc:
        raise _error("INVALID_DATE", "trade date serial is invalid") from exc
    return parsed.isoformat(), parsed


def _classify_row(  # noqa: C901
    *,
    segment: str,
    exchange: str,
    product: str,
    order_type: str,
) -> tuple[str, str, str]:
    segment_token = _token(segment)
    exchange_code = _token(exchange)
    if not segment_token:
        raise _error("UNSUPPORTED_SEGMENT", "segment is required")
    if segment_token in _EXTERNAL_SEGMENT_TOKENS:
        if not exchange_code:
            raise _error("UNSUPPORTED_EXCHANGE", "exchange is required")
        if (
            exchange_code != _NSE_EXCHANGE
            and exchange_code not in _EXTERNAL_EXCHANGE_TOKENS
        ):
            raise _error("UNSUPPORTED_EXCHANGE", "exchange is not recognised")
        return (
            EXTERNAL_CLASSIFICATION,
            segment.upper().strip(),
            exchange.upper().strip(),
        )
    if segment_token not in _EQUITY_SEGMENT_TOKENS:
        raise _error("UNSUPPORTED_SEGMENT", "segment is not recognised")
    if not exchange_code:
        raise _error("UNSUPPORTED_EXCHANGE", "exchange is required")
    if exchange_code != _NSE_EXCHANGE:
        if exchange_code not in _EXTERNAL_EXCHANGE_TOKENS:
            raise _error("UNSUPPORTED_EXCHANGE", "exchange is not recognised")
        return (
            EXTERNAL_CLASSIFICATION,
            segment.upper().strip(),
            exchange.upper().strip(),
        )
    product_token = _token(product)
    order_type_token = _token(order_type)
    if product_token:
        if product_token in _EXTERNAL_PRODUCT_TOKENS:
            return (
                EXTERNAL_CLASSIFICATION,
                segment.upper().strip(),
                exchange.upper().strip(),
            )
        if product_token not in _DELIVERY_PRODUCT_TOKENS:
            return (
                EXTERNAL_CLASSIFICATION,
                segment.upper().strip(),
                exchange.upper().strip(),
            )
    if any(
        marker in order_type_token
        for marker in ("INTRADAY", "CARRYFORWARD", "FUTURE", "OPTION")
    ):
        return (
            EXTERNAL_CLASSIFICATION,
            segment.upper().strip(),
            exchange.upper().strip(),
        )
    return (
        EQUITY_DELIVERY_CLASSIFICATION,
        segment.upper().strip(),
        exchange.upper().strip(),
    )


def _id_text(value: str, *, field: str) -> str:
    text = value.strip()
    if len(text) > MAX_ID_LENGTH:
        raise _error("MALFORMED_IDENTIFIER", f"{field} exceeds the safe bound")
    return text


def _optional_text(value: str, *, field: str) -> str:
    text = value.strip()
    if len(text) > MAX_TEXT_LENGTH:
        raise _error("MALFORMED_TEXT", f"{field} exceeds the safe bound")
    return text


def _cell(
    row: Sequence[str],
    columns: Mapping[str, int],
    column: str,
) -> str:
    index = columns.get(column)
    if index is None or index >= len(row):
        return ""
    return row[index].strip()


def _parse_data_rows(  # noqa: C901
    rows: list[list[str]],
    header_index: int,
    columns: Mapping[str, int],
    product_columns: Mapping[str, int],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    trades: list[dict[str, Any]] = []
    split_rows: list[dict[str, Any]] = []
    seen_trade_ids: set[str] = set()
    for row in rows[header_index + 1 :]:
        if not any(cell.strip() for cell in row):
            continue
        scrip = _optional_text(
            _cell(row, columns, "Scrip/Contract"), field="Scrip/Contract"
        )
        if not scrip:
            raise _error("MISSING_REQUIRED_VALUE", "Scrip/Contract is required")
        side = _cell(row, columns, "Buy/Sell").strip().upper()
        if side not in {"BUY", "SELL"}:
            raise _error("UNSUPPORTED_SIDE", "Buy/Sell must be BUY or SELL")
        order_type = _optional_text(
            _cell(row, columns, "Order Type"), field="Order Type"
        )
        segment_raw = _optional_text(_cell(row, columns, "Segment"), field="Segment")
        exchange_raw = _optional_text(_cell(row, columns, "Exchange"), field="Exchange")
        product = ""
        for column in product_columns.values():
            if column < len(row) and row[column].strip():
                product = row[column].strip()
                break
        classification, segment, exchange = _classify_row(
            segment=segment_raw,
            exchange=exchange_raw,
            product=product,
            order_type=order_type,
        )
        quantity = _parse_quantity(_cell(row, columns, "Quantity"))
        fee_breakdown = {
            key: _parse_paise(_cell(row, columns, column), field=column)
            for column, key in FEE_COLUMN_KEYS
        }
        total_fees = sum(fee_breakdown.values())
        buy_price_paise = _parse_paise(
            _cell(row, columns, "Buy Price"), field="Buy Price"
        )
        sell_price_paise = _parse_paise(
            _cell(row, columns, "Sell Price"), field="Sell Price"
        )
        session, session_date = _excel_date(_cell(row, columns, "Date"))
        order_id = _id_text(_cell(row, columns, "Order ID"), field="Order ID")
        trade_id = _id_text(_cell(row, columns, "Trade ID"), field="Trade ID")
        if quantity == 0:
            if not order_id:
                raise _error(
                    "ORPHAN_FEE_SPLIT_ROW",
                    "zero-quantity charge row has no matching Order ID",
                )
            if trade_id:
                raise _error(
                    "INVALID_FEE_SPLIT_ROW",
                    "zero-quantity charge row must not carry a Trade ID",
                )
            if total_fees <= 0:
                raise _error(
                    "INVALID_FEE_SPLIT_ROW",
                    "zero-quantity charge row must carry a positive charge",
                )
            split_rows.append(
                {
                    "order_id": order_id,
                    "scrip": scrip,
                    "side": side,
                    "order_type": order_type,
                    "segment": segment,
                    "exchange": exchange,
                    "classification": classification,
                    "allocation": None,
                    "managed_by": (
                        EXTERNAL_CLASSIFICATION
                        if classification == EXTERNAL_CLASSIFICATION
                        else None
                    ),
                    "session": session,
                    "session_date": session_date,
                    "fee_breakdown_paise": dict(fee_breakdown),
                    "total_fees_paise": total_fees,
                }
            )
            continue
        if not order_id:
            raise _error("MISSING_ORDER_ID", "executed trade is missing Order ID")
        if not trade_id:
            raise _error("MISSING_TRADE_ID", "executed trade is missing Trade ID")
        if trade_id in seen_trade_ids:
            raise _error(
                "DUPLICATE_TRADE_ID", "executed trades contain a duplicate Trade ID"
            )
        seen_trade_ids.add(trade_id)
        price_paise = buy_price_paise if side == "BUY" else sell_price_paise
        if price_paise <= 0:
            raise _error("MISSING_PRICE", "executed trade is missing its side price")
        gross_paise = price_paise * quantity
        trades.append(
            {
                "trade_id": trade_id,
                "order_id": order_id,
                "scrip": scrip,
                "side": side,
                "order_type": order_type,
                "segment": segment,
                "exchange": exchange,
                "classification": classification,
                "allocation": None,
                "managed_by": (
                    EXTERNAL_CLASSIFICATION
                    if classification == EXTERNAL_CLASSIFICATION
                    else None
                ),
                "ownership_confirmation_required": (
                    classification != EXTERNAL_CLASSIFICATION
                ),
                "session": session,
                "session_date": session_date,
                "quantity": quantity,
                "price_paise": price_paise,
                "gross_paise": gross_paise,
                "own_fee_breakdown_paise": dict(fee_breakdown),
                "allocated_fee_split_paise": dict.fromkeys(FEE_BREAKDOWN_KEYS, 0),
            }
        )
    return trades, split_rows


def _allocate_paise(total: int, weights: Sequence[int]) -> list[int]:
    if total <= 0:
        return [0 for _ in weights]
    total_weight = sum(weights)
    if total_weight <= 0:
        raise _error("INVALID_QUANTITY", "fee allocation requires positive quantity")
    base = [total * weight // total_weight for weight in weights]
    remainder = total - sum(base)
    ranking = sorted(
        range(len(weights)),
        key=lambda index: (-(total * weights[index] % total_weight), index),
    )
    for index in ranking[:remainder]:
        base[index] += 1
    return base


def _build_orders(  # noqa: C901
    trades: list[dict[str, Any]],
    split_rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    records: list[dict[str, Any]] = []
    orders: dict[str, dict[str, Any]] = {}
    for trade in trades:
        record = {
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
                "ownership_confirmation_required": trade[
                    "ownership_confirmation_required"
                ],
                "session": trade["session"],
                "trades": [record],
                "split_rows": [],
            }
            continue
        for key in (
            "scrip",
            "side",
            "segment",
            "exchange",
            "classification",
            "session",
            "order_type",
        ):
            if order[key] != trade[key]:
                raise _error(
                    "ORDER_ROW_CONFLICT",
                    "rows sharing an Order ID disagree on order identity or side",
                )
        order["trades"].append(record)
    for split_row in split_rows:
        order_id = str(split_row["order_id"])
        order = orders.get(order_id)
        if order is None:
            raise _error(
                "ORPHAN_FEE_SPLIT_ROW",
                "zero-quantity charge row has no matching Order ID",
            )
        for key in (
            "scrip",
            "side",
            "segment",
            "exchange",
            "classification",
            "session",
        ):
            if order[key] != split_row[key]:
                raise _error(
                    "ORDER_ROW_CONFLICT",
                    "zero-quantity charge row disagrees with its Order ID rows",
                )
        order["split_rows"].append(split_row)

    normalized_orders: list[dict[str, Any]] = []
    for order in orders.values():
        order_trades: list[dict[str, Any]] = order["trades"]
        split_breakdown = {
            key: sum(
                int(row["fee_breakdown_paise"][key]) for row in order["split_rows"]
            )
            for key in FEE_BREAKDOWN_KEYS
        }
        if any(split_breakdown.values()):
            if len(order_trades) == 1:
                for key, amount in split_breakdown.items():
                    order_trades[0]["allocated_fee_breakdown_paise"][key] += amount
                allocation_method = "EXACT_SINGLE_FILL_ORDER"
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
        for trade in order_trades:
            fee_breakdown = {
                key: int(trade["own_fee_breakdown_paise"][key])
                + int(trade["allocated_fee_breakdown_paise"][key])
                for key in FEE_BREAKDOWN_KEYS
            }
            total_fees = sum(fee_breakdown.values())
            gross = int(trade["gross_paise"])
            net_cash = (
                -(gross + total_fees) if trade["side"] == "BUY" else gross - total_fees
            )
            trade["fee_breakdown_paise"] = fee_breakdown
            trade["allocated_fee_split_paise"] = int(
                sum(trade["allocated_fee_breakdown_paise"].values())
            )
            trade["total_fees_paise"] = total_fees
            trade["net_cash_paise"] = net_cash
        order_fee_breakdown = {
            key: sum(int(trade["fee_breakdown_paise"][key]) for trade in order_trades)
            for key in FEE_BREAKDOWN_KEYS
        }
        order_total_fees = sum(order_fee_breakdown.values())
        order_gross = sum(int(trade["gross_paise"]) for trade in order_trades)
        order_quantity = sum(int(trade["quantity"]) for trade in order_trades)
        order_net_cash = sum(int(trade["net_cash_paise"]) for trade in order_trades)
        expected_net = (
            -(order_gross + order_total_fees)
            if order["side"] == "BUY"
            else order_gross - order_total_fees
        )
        if order_net_cash != expected_net:
            raise _error("ORDER_ROW_CONFLICT", "order cash total did not reconcile")
        normalized_orders.append(
            {
                "order_id": order["order_id"],
                "scrip": order["scrip"],
                "side": order["side"],
                "order_type": order["order_type"],
                "segment": order["segment"],
                "exchange": order["exchange"],
                "classification": order["classification"],
                "allocation": None,
                "managed_by": order["managed_by"],
                "ownership_confirmation_required": order[
                    "ownership_confirmation_required"
                ],
                "session": order["session"],
                "trade_ids": [trade["trade_id"] for trade in order_trades],
                "fill_count": len(order_trades),
                "quantity": order_quantity,
                "gross_paise": order_gross,
                "fee_breakdown_paise": order_fee_breakdown,
                "total_fees_paise": order_total_fees,
                "net_cash_paise": order_net_cash,
                "fee_split_row_count": len(order["split_rows"]),
                "fee_split_allocation_method": allocation_method,
            }
        )
    normalized_trades = [
        {
            "trade_id": trade["trade_id"],
            "order_id": trade["order_id"],
            "scrip": trade["scrip"],
            "side": trade["side"],
            "order_type": trade["order_type"],
            "segment": trade["segment"],
            "exchange": trade["exchange"],
            "classification": trade["classification"],
            "allocation": None,
            "managed_by": trade["managed_by"],
            "ownership_confirmation_required": trade["ownership_confirmation_required"],
            "session": trade["session"],
            "quantity": int(trade["quantity"]),
            "price_paise": int(trade["price_paise"]),
            "gross_paise": int(trade["gross_paise"]),
            "fee_breakdown_paise": trade["fee_breakdown_paise"],
            "allocated_fee_split_paise": trade["allocated_fee_split_paise"],
            "total_fees_paise": trade["total_fees_paise"],
            "net_cash_paise": trade["net_cash_paise"],
        }
        for trade in records
    ]
    return normalized_orders, normalized_trades


def parse_angel_one_trades_xlsx(payload: bytes) -> dict[str, Any]:
    """Parse an Angel One Trades and Charges XLSX into a deterministic report."""
    if type(payload) is not bytes:
        raise _error("INVALID_XLSX", "XLSX input must be bytes")
    digest = hashlib.sha256(payload).hexdigest()
    receipt = f"{RECEIPT_PREFIX}{digest}"
    rows: list[list[str]] | None = None
    header_index = -1
    columns: dict[str, int] = {}
    product_columns: dict[str, int] = {}
    summary: dict[str, Any] = {}
    missing_error: TradesXlsxError | None = None
    for sheet_rows in _read_xlsx_sheets(payload):
        try:
            candidate = _find_table_header(sheet_rows)
        except TradesXlsxError as exc:
            if exc.code == "MISSING_TRADES_TABLE":
                continue
            if missing_error is None:
                missing_error = exc
            continue
        rows = sheet_rows
        header_index, columns, product_columns, summary = candidate
        break
    if rows is None:
        if missing_error is not None:
            raise missing_error
        raise _error("MISSING_TRADES_TABLE", "TradeBook And Charges table not found")
    trades, split_rows = _parse_data_rows(rows, header_index, columns, product_columns)
    normalized_orders, normalized_trades = _build_orders(trades, split_rows)
    summary_totals = {
        "order_count": len(normalized_orders),
        "trade_count": len(normalized_trades),
        "fee_split_row_count": len(split_rows),
        "equity_delivery_trade_count": sum(
            1
            for trade in normalized_trades
            if trade["classification"] == EQUITY_DELIVERY_CLASSIFICATION
        ),
        "external_trade_count": sum(
            1
            for trade in normalized_trades
            if trade["classification"] == EXTERNAL_CLASSIFICATION
        ),
        "gross_paise": sum(int(order["gross_paise"]) for order in normalized_orders),
        "total_fees_paise": sum(
            int(order["total_fees_paise"]) for order in normalized_orders
        ),
        "fee_breakdown_paise": {
            key: sum(
                int(order["fee_breakdown_paise"][key]) for order in normalized_orders
            )
            for key in FEE_BREAKDOWN_KEYS
        },
        "net_cash_paise": sum(
            int(order["net_cash_paise"]) for order in normalized_orders
        ),
        "limitations": [
            "DATE_ONLY_NO_INTRADAY_TIME",
            "EQUITY_DELIVERY_ROWS_REQUIRE_EXPLICIT_ALLOCATION",
            "NON_EQUITY_ROWS_AUTO_CLASSIFIED_EXTERNAL",
        ],
    }
    return {
        "schema": TRADES_XLSX_SCHEMA,
        "source": {
            "format": "ANGEL_ONE_TRADES_AND_CHARGES_XLSX",
            "sha256": digest,
            "receipt": receipt,
            "bytes": len(payload),
        },
        "source_receipt": receipt,
        "summary": {
            **summary,
            **summary_totals,
        },
        "orders": normalized_orders,
        "trades": normalized_trades,
        "split_charge_rows": [
            {
                "order_id": row["order_id"],
                "scrip": row["scrip"],
                "side": row["side"],
                "order_type": row["order_type"],
                "segment": row["segment"],
                "exchange": row["exchange"],
                "classification": row["classification"],
                "allocation": None,
                "managed_by": row["managed_by"],
                "session": row["session"],
                "fee_breakdown_paise": row["fee_breakdown_paise"],
                "total_fees_paise": row["total_fees_paise"],
            }
            for row in split_rows
        ],
    }


def load_angel_one_trades_xlsx(path: Path) -> dict[str, Any]:
    """Read and parse one local XLSX report path."""
    try:
        payload = Path(path).read_bytes()
    except OSError as exc:
        raise _error("IO_ERROR", "statement file is unavailable") from exc
    return parse_angel_one_trades_xlsx(payload)


def build_historical_fill_reconciliation_feed(
    report: Mapping[str, Any],
) -> dict[str, Any]:
    """Build statement evidence for a later explicit ledger reconciliation.

    The feed never claims a fill is reconciled, never assigns an allocation,
    never supplies a fabricated intraday timestamp, and keeps the existing
    safety and identity gates necessary before any ledger mutation.
    """
    if report.get("schema") != TRADES_XLSX_SCHEMA:
        raise _error("INVALID_REPORT", "unsupported trades XLSX report schema")
    raw_source = report.get("source")
    if not isinstance(raw_source, Mapping):
        raise _error("INVALID_REPORT", "trades XLSX report source is missing")
    source = cast("Mapping[str, Any]", raw_source)
    receipt = source.get("receipt")
    sha256 = source.get("sha256")
    if not isinstance(sha256, str) or re.fullmatch(r"[0-9a-f]{64}", sha256) is None:
        raise _error("INVALID_REPORT", "trades XLSX report digest is invalid")
    if not isinstance(receipt, str) or receipt != f"{RECEIPT_PREFIX}{sha256}":
        raise _error("INVALID_REPORT", "trades XLSX report receipt is invalid")
    rows: list[dict[str, Any]] = []
    raw_trades = report.get("trades")
    if not isinstance(raw_trades, list):
        raise _error("INVALID_REPORT", "trades XLSX report has no trade list")
    for raw_trade in cast("list[Any]", raw_trades):
        if not isinstance(raw_trade, Mapping):
            raise _error("INVALID_REPORT", "trades XLSX report row is invalid")
        trade = cast("Mapping[str, Any]", raw_trade)
        classification = trade.get("classification")
        if classification not in {
            EQUITY_DELIVERY_CLASSIFICATION,
            EXTERNAL_CLASSIFICATION,
        }:
            raise _error("INVALID_REPORT", "trades XLSX classification is invalid")
        external = classification == EXTERNAL_CLASSIFICATION
        fee_breakdown_raw = trade.get("fee_breakdown_paise")
        fee_breakdown = (
            dict(cast("Mapping[str, Any]", fee_breakdown_raw))
            if isinstance(fee_breakdown_raw, Mapping)
            else {}
        )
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
                "gross_paise": trade.get("gross_paise"),
                "fee_breakdown_paise": fee_breakdown,
                "total_fees_paise": trade.get("total_fees_paise"),
                "net_cash_paise": trade.get("net_cash_paise"),
                "session": trade.get("session"),
                "session_source": "EXCEL_SERIAL_DATE",
                "timestamp_precision": "DATE_ONLY",
                "reported_at": None,
                "exchange": trade.get("exchange"),
                "segment": trade.get("segment"),
                "classification": classification,
                "allocation": None,
                "managed_by": EXTERNAL_CLASSIFICATION if external else None,
                "requires_identity_mapping": True,
                "requires_explicit_allocation": not external,
                "ownership_confirmation_required": not external,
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
        "statement_only": True,
        "mutates_ledger": False,
        "fabricated_timestamps": False,
        "existing_safety_checks_required": True,
        "rows": rows,
    }


build_reconciliation_feed = build_historical_fill_reconciliation_feed
build_historical_fill_feed = build_historical_fill_reconciliation_feed


def canonical_json(payload: Mapping[str, Any]) -> str:
    """Return deterministic canonical JSON with a trailing newline."""
    return (
        json.dumps(
            payload,
            sort_keys=True,
            ensure_ascii=True,
            allow_nan=False,
            indent=2,
        )
        + "\n"
    )


def write_private_json(payload: Mapping[str, Any], path: Path) -> Path:
    """Write one normalized JSON report to a user-selected local path."""
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(canonical_json(payload), encoding="utf-8")
        with contextlib.suppress(OSError):
            os.chmod(target, 0o600)
    except OSError as exc:
        raise _error("IO_ERROR", "unable to write normalized report") from exc
    return target


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="angel-one-trades-xlsx",
        description=(
            "Parse an offline Angel One Trades and Charges XLSX into "
            "deterministic normalized JSON."
        ),
    )
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", "--report", dest="output", type=Path, default=None)
    parser.add_argument(
        "--output-kind",
        choices=("report", "reconciliation-feed"),
        default="report",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _build_parser().parse_args(argv)
        report = load_angel_one_trades_xlsx(args.input)
        payload: Mapping[str, Any]
        if args.output_kind == "reconciliation-feed":
            payload = build_historical_fill_reconciliation_feed(report)
        else:
            payload = report
        encoded = canonical_json(payload)
        if args.output is not None:
            write_private_json(payload, args.output)
        else:
            sys.stdout.write(encoded)
        return 0
    except PortfolioError as exc:
        print(
            json.dumps(
                {"status": "error", "error_code": exc.code, "message": exc.message},
                sort_keys=True,
                allow_nan=False,
            ),
            file=sys.stderr,
        )
        return 2 if exc.code not in {"IO_ERROR"} else 1
    except OSError:
        print(
            json.dumps(
                {"status": "error", "error_code": "IO_ERROR"},
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 1


__all__ = [
    "AngelOneTradesXlsxError",
    "EQUITY_DELIVERY_CLASSIFICATION",
    "EXTERNAL_CLASSIFICATION",
    "FEE_BREAKDOWN_KEYS",
    "FEE_COLUMN_KEYS",
    "RECONCILIATION_FEED_SCHEMA",
    "RECEIPT_PREFIX",
    "REQUIRED_COLUMNS",
    "TRADES_XLSX_SCHEMA",
    "TradesXlsxError",
    "build_historical_fill_feed",
    "build_historical_fill_reconciliation_feed",
    "build_reconciliation_feed",
    "canonical_json",
    "load_angel_one_trades_xlsx",
    "main",
    "parse_angel_one_trades_xlsx",
    "read_xlsx_rows",
    "write_private_json",
]


if __name__ == "__main__":
    raise SystemExit(main())
