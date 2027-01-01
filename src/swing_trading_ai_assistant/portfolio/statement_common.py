"""Shared bounded readers, exact paise arithmetic and safe output helpers.

This module is stdlib-only and offline.  It centralizes the XLSX/CSV bounds,
exact Decimal-integer paise parsing, header alias resolution, date handling,
privacy redaction, canonical JSON and atomic private writes used by every
broker statement importer and the reconciliation engine.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import posixpath
import re
import stat
import sys
import zipfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_FLOOR, Decimal, InvalidOperation
from pathlib import Path
from typing import Final, NoReturn, cast
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from .errors import PortfolioError
from .storage import (
    atomic_write,
    require_private_directory,
    require_private_file,
)

MAX_XLSX_BYTES: Final = 16_000_000
MAX_CSV_BYTES: Final = 50 * 1024 * 1024
MAX_XML_BYTES: Final = 64 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED_BYTES: Final = 256 * 1024 * 1024
MAX_ZIP_ENTRIES: Final = 256
MAX_XLSX_ROWS: Final = 50_000
MAX_CSV_ROWS: Final = 100_000
MAX_COLUMNS: Final = 200
MAX_SHARED_STRINGS: Final = 100_000
MAX_CELL_TEXT_LENGTH: Final = 4_096
MAX_TEXT_LENGTH: Final = 300
MAX_ID_LENGTH: Final = 256
MAX_DECIMAL_DIGITS: Final = 40
MAX_DECIMAL_EXPONENT: Final = 18
MAX_AMOUNT_PAISE: Final = 10**18
MAX_JSON_BYTES: Final = 50 * 1024 * 1024
MAX_RECEIPT_BYTES: Final = 64 * 1024 * 1024

ERROR_CODES: Final[frozenset[str]] = frozenset(
    {
        "INVALID_ARGUMENT",
        "UNSUPPORTED_SCHEMA",
        "MALFORMED_RESPONSE",
        "IO_ERROR",
        "REGISTRY_PERMISSIONS",
        "RECONCILIATION_MISMATCH",
        "PROVIDER_UNAVAILABLE",
        "CONFLICTING_FIELD_ALIAS",
        "LEDGER_BALANCE_MISMATCH",
    }
)
CLI_EXIT_TWO_CODES: Final[frozenset[str]] = frozenset(
    {
        "INVALID_ARGUMENT",
        "UNSUPPORTED_SCHEMA",
        "MALFORMED_RESPONSE",
        "IO_ERROR",
        "REGISTRY_PERMISSIONS",
    }
)

IST_TZ: Final = ZoneInfo("Asia/Kolkata")
EXTERNAL_CLASSIFICATION: Final = "EXTERNAL"
EQUITY_CASH_DELIVERY_CLASSIFICATION: Final = "EQUITY_CASH_DELIVERY"
UNATTRIBUTED_EQUITY_ATTRIBUTION: Final = "UNATTRIBUTED_EQUITY"
ACCOUNT_LABEL_PATTERN: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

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
_EXTERNAL_ORDER_TYPE_TOKENS: Final[frozenset[str]] = frozenset(
    {
        "MIS",
        "INTRADAY",
        "NRML",
        "MTF",
        "BO",
        "CO",
        "CARRY",
        "CARRYFORWARD",
        "FUTURE",
        "FUTURES",
        "OPTION",
        "OPTIONS",
    }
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
        "FUTCOM",
        "FUTCUR",
        "COMMODITY",
        "CURRENCY",
        "BOND",
        "MUTUALFUND",
        "MF",
        "N",
        "NO",
    }
)
_SMARTAPI_CASH_PRODUCT_TOKENS: Final[frozenset[str]] = frozenset(
    {"CNC", "EQ", "DELIVERY", "CASH"}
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
_SAFE_TABLE_TITLES: Final[tuple[str, str]] = (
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
_NUMERIC_PATTERN: Final = re.compile(r"^[+-]?[0-9]+(?:\.[0-9]+)?$")
_QUANTITY_PATTERN: Final = re.compile(r"^[+-]?[0-9]+(?:\.[0-9]+)?$")
_COMMA_GROUP_PATTERN: Final = re.compile(
    r"^(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,2}(?:,[0-9]{2})+,[0-9]{3})$"
)
_SHA256_HEX_PATTERN: Final = re.compile(r"^[0-9a-f]{64}$")
_ISO_DATE_PATTERN: Final = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_DMY_DASH_PATTERN: Final = re.compile(r"^[0-9]{2}-[0-9]{2}-[0-9]{4}$")
_DMY_SLASH_PATTERN: Final = re.compile(r"^[0-9]{2}/[0-9]{2}/[0-9]{4}$")
_SERIAL_PATTERN: Final = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")
_TIMESTAMP_PATTERN: Final = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2})?"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})$"
)


class StatementArgumentParser(argparse.ArgumentParser):
    """Argument parser that raises PortfolioError instead of printing usage."""

    def error(self, message: str) -> NoReturn:
        raise PortfolioError("INVALID_ARGUMENT", "invalid command arguments")


def canonical_json(payload: object) -> str:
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


def sha256_hex(payload: bytes) -> str:
    """Return the lowercase SHA-256 hex digest of bytes."""
    return hashlib.sha256(payload).hexdigest()


def validate_sha256_hex(
    value: object, message: str = "report digest is invalid"
) -> str:
    """Validate a lowercase 64-character SHA-256 hex digest."""
    if not isinstance(value, str) or _SHA256_HEX_PATTERN.fullmatch(value) is None:
        raise PortfolioError("MALFORMED_RESPONSE", message)
    return value


def canonical_sha256(payload: object) -> str:
    """Return the SHA-256 hex digest of canonical JSON bytes."""
    return sha256_hex(canonical_json(payload).encode("utf-8"))


def _validated_decimal(cleaned: str, *, label: str) -> tuple[int, tuple[int, ...], int]:
    if _NUMERIC_PATTERN.fullmatch(cleaned) is None:
        raise PortfolioError("MALFORMED_RESPONSE", f"{label} value is malformed")
    try:
        parsed = Decimal(cleaned)
    except InvalidOperation as exc:
        raise PortfolioError(
            "MALFORMED_RESPONSE", f"{label} value is malformed"
        ) from exc
    if not parsed.is_finite():
        raise PortfolioError("MALFORMED_RESPONSE", f"{label} value is malformed")
    sign, digits, exponent = parsed.as_tuple()
    if not isinstance(exponent, int):
        raise PortfolioError("MALFORMED_RESPONSE", f"{label} value is malformed")
    if len(digits) > MAX_DECIMAL_DIGITS or abs(exponent) > MAX_DECIMAL_EXPONENT:
        raise PortfolioError(
            "MALFORMED_RESPONSE", f"{label} value exceeds the safe bound"
        )
    return sign, digits, exponent


def _decimal_coefficient(digits: tuple[int, ...]) -> int:
    return int("".join(str(digit) for digit in digits))


def _scale_decimal_to_paise(digits: tuple[int, ...], exponent: int) -> int:
    coefficient = _decimal_coefficient(digits)
    shift = exponent + 2
    if shift < 0:
        coefficient, remainder = divmod(coefficient, 10 ** (-shift))
        if remainder:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "numeric value exceeds paise precision"
            )
    else:
        coefficient *= 10**shift
    if coefficient > MAX_AMOUNT_PAISE:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "numeric value exceeds the safe bound"
        )
    return coefficient


def _normalize_numeric_text(raw: str, *, label: str) -> str:
    """Validate optional thousands grouping and remove accepted commas."""
    text = raw.strip()
    if not text:
        return ""
    sign = ""
    body = text
    if body[0] in "+-":
        sign = body[0]
        body = body[1:]
    integer_part, dot, fractional_part = body.partition(".")
    if "," in fractional_part:
        raise PortfolioError("MALFORMED_RESPONSE", f"{label} value is malformed")
    if "," in integer_part:
        if _COMMA_GROUP_PATTERN.fullmatch(integer_part) is None:
            raise PortfolioError("MALFORMED_RESPONSE", f"{label} value is malformed")
        integer_part = integer_part.replace(",", "")
    return f"{sign}{integer_part}{dot}{fractional_part}"


def parse_decimal_exact(
    text: str,
    *,
    allow_sign: bool,
    allow_blank: bool = False,
) -> int:
    """Parse decimal text to exact integer paise without context rounding."""
    cleaned = _normalize_numeric_text(text, label="numeric")
    if not cleaned:
        if allow_blank:
            return 0
        raise PortfolioError("MALFORMED_RESPONSE", "required numeric value is missing")
    sign, digits, exponent = _validated_decimal(cleaned, label="numeric")
    paise_abs = _scale_decimal_to_paise(digits, exponent)
    if sign and paise_abs != 0:
        if not allow_sign:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "numeric value must not be negative"
            )
        return -paise_abs
    return paise_abs


def parse_paise_exact(value: str, *, allow_blank: bool = False) -> int:
    """Parse non-negative exact paise from statement text."""
    return parse_decimal_exact(value, allow_sign=False, allow_blank=allow_blank)


def parse_signed_paise_exact(value: str, *, allow_blank: bool = False) -> int:
    """Parse signed exact paise from statement text."""
    return parse_decimal_exact(value, allow_sign=True, allow_blank=allow_blank)


def _scale_quantity(digits: tuple[int, ...], exponent: int) -> int:
    coefficient = _decimal_coefficient(digits)
    if exponent >= 0:
        quantity = coefficient * 10**exponent
    else:
        quantity, remainder = divmod(coefficient, 10 ** (-exponent))
        if remainder:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "quantity value must be a whole number"
            )
    if quantity > MAX_AMOUNT_PAISE:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "quantity value exceeds the safe bound"
        )
    return quantity


def parse_quantity_exact(value: str, *, allow_zero: bool = False) -> int:
    """Parse an exact non-negative integral quantity from statement text."""
    cleaned = _normalize_numeric_text(value, label="quantity")
    if not cleaned:
        raise PortfolioError("MALFORMED_RESPONSE", "quantity value is missing")
    sign, digits, exponent = _validated_decimal(cleaned, label="quantity")
    quantity = _scale_quantity(digits, exponent)
    if sign and quantity != 0:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "quantity value must not be negative"
        )
    if quantity == 0 and not allow_zero:
        raise PortfolioError("MALFORMED_RESPONSE", "quantity value must be positive")
    return quantity


def parse_date_value(value: str) -> date:
    """Parse an ISO, DD-MM-YYYY, DD/MM/YYYY or Excel 1900 serial date."""
    text = value.strip()
    if not text:
        raise PortfolioError("MALFORMED_RESPONSE", "date value is required")
    if _ISO_DATE_PATTERN.fullmatch(text):
        try:
            return date.fromisoformat(text)
        except ValueError as exc:
            raise PortfolioError("MALFORMED_RESPONSE", "date value is invalid") from exc
    if _DMY_DASH_PATTERN.fullmatch(text) or _DMY_SLASH_PATTERN.fullmatch(text):
        pattern = "%d-%m-%Y" if "-" in text else "%d/%m/%Y"
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError as exc:
            raise PortfolioError("MALFORMED_RESPONSE", "date value is invalid") from exc
    if _SERIAL_PATTERN.fullmatch(text):
        return _excel_serial_date(text)
    raise PortfolioError("MALFORMED_RESPONSE", "date value is invalid")


def _excel_serial_date(text: str) -> date:
    try:
        serial_decimal = Decimal(text)
    except InvalidOperation as exc:
        raise PortfolioError("MALFORMED_RESPONSE", "date value is invalid") from exc
    if not serial_decimal.is_finite() or serial_decimal < 1:
        raise PortfolioError("MALFORMED_RESPONSE", "date serial value is invalid")
    serial = int(serial_decimal.to_integral_value(rounding=ROUND_FLOOR))
    if serial == 60 or serial > 2_958_465:
        raise PortfolioError("MALFORMED_RESPONSE", "date serial value is invalid")
    try:
        if serial <= 59:
            return date(1899, 12, 31) + timedelta(days=serial)
        return date(1899, 12, 30) + timedelta(days=serial)
    except (OverflowError, ValueError) as exc:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "date serial value is invalid"
        ) from exc


def parse_date_only(value: str) -> str:
    """Parse a date text value and return its ISO date string."""
    return parse_date_value(value).isoformat()


def parse_iso_date_strict(value: object) -> date:
    """Parse a strict YYYY-MM-DD date."""
    if not isinstance(value, str) or _ISO_DATE_PATTERN.fullmatch(value) is None:
        raise PortfolioError("MALFORMED_RESPONSE", "date must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise PortfolioError("MALFORMED_RESPONSE", "date must be YYYY-MM-DD") from exc


def parse_iso_aware_datetime(value: object) -> datetime:
    """Parse a full ISO-8601 timezone-aware timestamp."""
    if not isinstance(value, str) or len(value) > 64:
        raise PortfolioError("MALFORMED_RESPONSE", "timestamp value is invalid")
    text = value.strip()
    if _TIMESTAMP_PATTERN.fullmatch(text) is None:
        raise PortfolioError("MALFORMED_RESPONSE", "timestamp value is invalid")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "timestamp value is invalid"
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PortfolioError("MALFORMED_RESPONSE", "timestamp value is invalid")
    return parsed


def to_ist(value: datetime) -> datetime:
    """Convert an aware datetime to IST."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise PortfolioError("INVALID_ARGUMENT", "timestamp must be timezone-aware")
    return value.astimezone(IST_TZ)


def sanitize_text(value: str, *, max_length: int = MAX_TEXT_LENGTH) -> str:
    """Strip text, reject control characters and enforce a length bound."""
    text = value.strip()
    if len(text) > max_length:
        raise PortfolioError("MALFORMED_RESPONSE", "text value exceeds the safe bound")
    for character in text:
        codepoint = ord(character)
        if codepoint < 32 or codepoint == 127:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "text value contains control characters"
            )
    return text


def normalize_header(value: str) -> str:
    """Normalize a header cell for alias matching."""
    return re.sub(r"[^a-z0-9]+", " ", value.strip().casefold()).strip()


def tokenize_label(value: str) -> str:
    """Normalize a segment/exchange/product label to an uppercase token."""
    return re.sub(r"[^A-Z0-9]+", "", value.upper())


def validate_account_label(value: object) -> str:
    """Validate an optional safe account label (never a raw client code)."""
    if not isinstance(value, str) or ACCOUNT_LABEL_PATTERN.fullmatch(value) is None:
        raise PortfolioError("INVALID_ARGUMENT", "account label is invalid")
    return value


@dataclass(frozen=True)
class HeaderField:
    """One logical table column with its accepted header aliases."""

    name: str
    aliases: tuple[str, ...]
    required: bool = True

    def canonical_aliases(self) -> frozenset[str]:
        return frozenset(normalize_header(alias) for alias in self.aliases)


@dataclass(frozen=True)
class HeaderLayout:
    """Resolved table column indices for each logical field."""

    columns: Mapping[str, tuple[int, ...]]


def resolve_header(
    header: Sequence[str], fields: Sequence[HeaderField]
) -> HeaderLayout:
    """Resolve logical fields to column indices and reject duplicate headers."""
    normalized = [normalize_header(cell) for cell in header]
    seen: set[str] = set()
    for canonical in normalized:
        if not canonical:
            continue
        if canonical in seen:
            raise PortfolioError(
                "UNSUPPORTED_SCHEMA", "header contains a duplicate column"
            )
        seen.add(canonical)
    columns: dict[str, tuple[int, ...]] = {}
    for field in fields:
        aliases = field.canonical_aliases()
        matched = tuple(
            index
            for index, canonical in enumerate(normalized)
            if canonical and canonical in aliases
        )
        if field.required and not matched:
            raise PortfolioError(
                "UNSUPPORTED_SCHEMA", "required statement column is missing"
            )
        columns[field.name] = matched
    return HeaderLayout(columns=columns)


def find_header_row(
    rows: Sequence[Sequence[str]], fields: Sequence[HeaderField]
) -> tuple[int, HeaderLayout]:
    """Locate the best matching table header row and resolve its layout."""
    best_index = -1
    best_score = 0
    alias_sets = [(field, field.canonical_aliases()) for field in fields]
    for index, row in enumerate(rows):
        normalized_cells = {normalize_header(cell) for cell in row}
        normalized_cells.discard("")
        score = sum(1 for _field, aliases in alias_sets if normalized_cells & aliases)
        if score > best_score:
            best_index = index
            best_score = score
    if best_index < 0 or best_score == 0:
        raise PortfolioError("UNSUPPORTED_SCHEMA", "statement table header not found")
    layout = resolve_header(rows[best_index], fields)
    return best_index, layout


def extract_field_value(row: Sequence[str], layout: HeaderLayout, field: str) -> str:
    """Extract one field cell, failing closed when alias columns disagree."""
    indices = layout.columns.get(field, ())
    if not indices:
        return ""
    values = [row[index].strip() if index < len(row) else "" for index in indices]
    first = values[0]
    if any(value != first for value in values[1:]):
        raise PortfolioError(
            "CONFLICTING_FIELD_ALIAS", "conflicting statement column aliases"
        )
    return first


def validate_row_widths(rows: Sequence[Sequence[str]], header_index: int) -> None:
    """Reject data rows that carry non-empty cells beyond the header width."""
    header_width = len(rows[header_index])
    for row in rows[header_index + 1 :]:
        if len(row) <= header_width:
            continue
        if any(cell.strip() for cell in row[header_width:]):
            raise PortfolioError(
                "MALFORMED_RESPONSE", "row has more values than the header"
            )


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _xml_root(payload: bytes) -> ElementTree.Element:
    upper = payload.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise PortfolioError("MALFORMED_RESPONSE", "XML declarations are not allowed")
    try:
        return ElementTree.fromstring(payload)  # noqa: S314 - DTD/entities rejected
    except ElementTree.ParseError as exc:
        raise PortfolioError("MALFORMED_RESPONSE", "XML part is malformed") from exc


def _read_zip_entry(archive: zipfile.ZipFile, name: str) -> bytes | None:
    try:
        info = archive.getinfo(name)
    except KeyError:
        return None
    if info.is_dir() or info.file_size > MAX_XML_BYTES:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "workbook entry exceeds the safe size bound"
        )
    try:
        with archive.open(info) as handle:
            payload = handle.read(MAX_XML_BYTES + 1)
    except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "workbook entry is unreadable"
        ) from exc
    if len(payload) > MAX_XML_BYTES:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "workbook entry exceeds the safe size bound"
        )
    return payload


def _reject_date1904(workbook_root: ElementTree.Element) -> None:
    for element in workbook_root.iter():
        if _local_name(element.tag) != "workbookPr":
            continue
        value = element.attrib.get("date1904")
        if isinstance(value, str) and value.strip().casefold() in {"1", "true"}:
            raise PortfolioError(
                "UNSUPPORTED_SCHEMA", "date1904 workbooks are not supported"
            )


def _resolve_sheet_path(target: str, names: set[str]) -> str | None:
    clean = target.lstrip("/")
    candidate = (
        posixpath.normpath(clean)
        if clean.startswith("xl/")
        else posixpath.normpath(posixpath.join("xl", clean))
    )
    return candidate if candidate in names else None


def _workbook_targets(relationships: bytes | None) -> dict[str, str]:
    if relationships is None:
        return {}
    rel_root = _xml_root(relationships)
    targets: dict[str, str] = {}
    for rel in rel_root.iter():
        if _local_name(rel.tag) != "Relationship":
            continue
        rel_id = rel.attrib.get("Id")
        target = rel.attrib.get("Target")
        if rel_id and target:
            targets[rel_id] = target
    return targets


def _workbook_sheet_specs(
    workbook_root: ElementTree.Element,
    targets: Mapping[str, str],
    names: set[str],
) -> list[tuple[str, str]]:
    specs: list[tuple[str, str]] = []
    seen_paths: set[str] = set()
    sheet_number = 0
    for element in workbook_root.iter():
        if _local_name(element.tag) != "sheet":
            continue
        sheet_number += 1
        rel_id = next(
            (
                value
                for key, value in element.attrib.items()
                if key.endswith("}id") or key == "r:id"
            ),
            None,
        )
        target = targets.get(rel_id or "")
        if not target:
            continue
        candidate = _resolve_sheet_path(target, names)
        if candidate is None or candidate in seen_paths:
            continue
        name = element.attrib.get("name") or f"sheet{sheet_number}"
        specs.append((name, candidate))
        seen_paths.add(candidate)
    return specs


def _sheet_specs(archive: zipfile.ZipFile) -> list[tuple[str, str]]:
    names = set(archive.namelist())
    workbook = _read_zip_entry(archive, "xl/workbook.xml")
    relationships = _read_zip_entry(archive, "xl/_rels/workbook.xml.rels")
    specs: list[tuple[str, str]] = []
    if workbook is not None:
        workbook_root = _xml_root(workbook)
        _reject_date1904(workbook_root)
        specs = _workbook_sheet_specs(
            workbook_root, _workbook_targets(relationships), names
        )
    if not specs:
        fallback = sorted(
            name
            for name in names
            if name.startswith("xl/worksheets/")
            and name.endswith(".xml")
            and not name.endswith(".rels")
        )
        specs = [
            (Path(path).stem or f"sheet{index}", path)
            for index, path in enumerate(fallback, start=1)
        ]
    if not specs:
        raise PortfolioError("MALFORMED_RESPONSE", "workbook has no worksheet")
    return specs


def _collect_text(element: ElementTree.Element) -> str:
    return "".join(
        child.text or "" for child in element.iter() if _local_name(child.tag) == "t"
    )


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    payload = _read_zip_entry(archive, "xl/sharedStrings.xml")
    if payload is None:
        return []
    root = _xml_root(payload)
    strings: list[str] = []
    for child in root:
        if _local_name(child.tag) != "si":
            continue
        if len(strings) >= MAX_SHARED_STRINGS:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "workbook shared strings exceed the safe bound"
            )
        text = _collect_text(child)
        if len(text) > MAX_CELL_TEXT_LENGTH:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "workbook cell text exceeds the safe bound"
            )
        strings.append(text)
    return strings


def _column_index(reference: str) -> tuple[int, int]:
    match = re.fullmatch(r"([A-Za-z]+)([0-9]+)", reference)
    if match is None:
        raise PortfolioError("MALFORMED_RESPONSE", "cell reference is malformed")
    letters, row_text = match.groups()
    column = 0
    for character in letters.upper():
        column = column * 26 + (ord(character) - ord("A") + 1)
    row = int(row_text)
    if row < 1 or column < 1:
        raise PortfolioError("MALFORMED_RESPONSE", "cell reference is malformed")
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
            raise PortfolioError(
                "MALFORMED_RESPONSE", "shared string index is invalid"
            ) from exc
        if index < 0 or index >= len(shared):
            raise PortfolioError(
                "MALFORMED_RESPONSE", "shared string index is out of range"
            )
        return shared[index]
    if cell_type == "inlineStr":
        return "" if inline_node is None else _collect_text(inline_node)
    if cell_type == "b":
        raw = "" if value_node is None else (value_node.text or "").strip()
        return "TRUE" if raw == "1" else "FALSE" if raw == "0" else raw
    if value_node is None:
        return ""
    return value_node.text or ""


def _sheet_rows(
    archive: zipfile.ZipFile,
    shared: Sequence[str],
    path: str,
) -> list[list[str]]:
    payload = _read_zip_entry(archive, path)
    if payload is None:
        raise PortfolioError("MALFORMED_RESPONSE", "worksheet is missing")
    root = _xml_root(payload)
    sheet_data = next(
        (node for node in root.iter() if _local_name(node.tag) == "sheetData"),
        None,
    )
    if sheet_data is None:
        raise PortfolioError("MALFORMED_RESPONSE", "worksheet has no sheetData")
    rows_by_number: dict[int, dict[int, str]] = {}
    next_row = 0
    for row_node in sheet_data:
        if _local_name(row_node.tag) != "row":
            continue
        row_number, next_row = _row_number(row_node, next_row)
        cells = _row_cells(row_node, shared)
        if cells:
            rows_by_number[row_number] = cells
    rows: list[list[str]] = []
    for row_number in sorted(rows_by_number):
        cells = rows_by_number[row_number]
        width = max(cells) + 1
        rows.append([cells.get(index, "").strip() for index in range(width)])
    return rows


def _row_number(row_node: ElementTree.Element, next_row: int) -> tuple[int, int]:
    raw_row = row_node.attrib.get("r")
    if raw_row is None:
        row_number = next_row + 1
    else:
        try:
            row_number = int(raw_row)
        except ValueError as exc:
            raise PortfolioError("MALFORMED_RESPONSE", "row number is invalid") from exc
    if row_number < 1 or row_number > MAX_XLSX_ROWS:
        raise PortfolioError("MALFORMED_RESPONSE", "row number exceeds the safe bound")
    return row_number, row_number


def _row_cells(row_node: ElementTree.Element, shared: Sequence[str]) -> dict[int, str]:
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
            raise PortfolioError("MALFORMED_RESPONSE", "column exceeds the safe bound")
        next_column = column + 1
        value = _cell_value(cell, shared)
        if len(value) > MAX_CELL_TEXT_LENGTH:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "cell text exceeds the safe bound"
            )
        if value != "":
            cells[column] = value
    return cells


def _validate_zip_infos(infos: Sequence[zipfile.ZipInfo]) -> None:
    if len(infos) > MAX_ZIP_ENTRIES:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "workbook archive has too many entries"
        )
    total_size = 0
    for info in infos:
        if info.file_size > MAX_XML_BYTES:
            raise PortfolioError(
                "MALFORMED_RESPONSE",
                "workbook entry exceeds the safe size bound",
            )
        total_size += info.file_size
    if total_size > MAX_TOTAL_UNCOMPRESSED_BYTES:
        raise PortfolioError(
            "MALFORMED_RESPONSE",
            "workbook archive exceeds the uncompressed size bound",
        )


def read_xlsx_workbook(payload: bytes) -> dict[str, list[list[str]]]:
    """Read a bounded XLSX ZIP package into ordered sheet text rows."""
    if type(payload) is not bytes:
        raise PortfolioError("MALFORMED_RESPONSE", "workbook input must be bytes")
    if not payload:
        raise PortfolioError("MALFORMED_RESPONSE", "workbook input is empty")
    if len(payload) > MAX_XLSX_BYTES:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "workbook input exceeds the safe size bound"
        )
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            _validate_zip_infos(archive.infolist())
            shared = _shared_strings(archive)
            sheets: dict[str, list[list[str]]] = {}
            for index, (name, path) in enumerate(_sheet_specs(archive)):
                key = name if name not in sheets else f"{name}#{index}"
                sheets[key] = _sheet_rows(archive, shared, path)
            return sheets
    except PortfolioError:
        raise
    except (
        OSError,
        RuntimeError,
        ValueError,
        OverflowError,
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
    ) as exc:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "workbook input is not readable"
        ) from exc


def _parse_csv_text(text: str) -> list[list[str]]:
    rows: list[list[str]] = []
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        for row in reader:
            if len(rows) >= MAX_CSV_ROWS:
                raise PortfolioError(
                    "MALFORMED_RESPONSE", "CSV row count exceeds the safe bound"
                )
            if len(row) > MAX_COLUMNS:
                raise PortfolioError(
                    "MALFORMED_RESPONSE", "CSV column count exceeds the safe bound"
                )
            for cell in row:
                if len(cell) > MAX_CELL_TEXT_LENGTH:
                    raise PortfolioError(
                        "MALFORMED_RESPONSE", "CSV cell text exceeds the safe bound"
                    )
            rows.append(row)
    except csv.Error as exc:
        raise PortfolioError("MALFORMED_RESPONSE", "CSV input is malformed") from exc
    return rows


def read_csv_rows(payload: bytes) -> list[list[str]]:
    """Read bounded strict CSV bytes into text rows."""
    if type(payload) is not bytes:
        raise PortfolioError("MALFORMED_RESPONSE", "CSV input must be bytes")
    if not payload:
        raise PortfolioError("MALFORMED_RESPONSE", "statement input is empty")
    if len(payload) > MAX_CSV_BYTES:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "CSV input exceeds the safe size bound"
        )
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "CSV input is not valid UTF-8"
        ) from exc
    if "\x00" in text:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "CSV input contains control characters"
        )
    rows = _parse_csv_text(text)
    if not rows:
        raise PortfolioError("MALFORMED_RESPONSE", "statement input is empty")
    return rows


def read_statement_sheets(
    payload: bytes, source_format: str
) -> list[tuple[str, list[list[str]]]]:
    """Read statement bytes into ordered sheet/row tables."""
    if source_format == "xlsx":
        return list(read_xlsx_workbook(payload).items())
    if source_format == "csv":
        return [("csv", read_csv_rows(payload))]
    raise PortfolioError("UNSUPPORTED_SCHEMA", "unsupported statement source format")


def read_regular_file(path: Path, *, max_bytes: int) -> bytes:
    """Read a regular non-symlink input file within a size bound."""
    target = Path(path)
    try:
        info = target.lstat()
    except OSError as exc:
        raise PortfolioError("IO_ERROR", "input file is unavailable") from exc
    if not stat.S_ISREG(info.st_mode):
        raise PortfolioError(
            "INVALID_ARGUMENT", "input file must be a regular non-symlink file"
        )
    if info.st_size > max_bytes:
        raise PortfolioError("MALFORMED_RESPONSE", "input exceeds the safe size bound")
    try:
        return target.read_bytes()
    except OSError as exc:
        raise PortfolioError("IO_ERROR", "input file is unavailable") from exc


def resolve_source_format(path: Path, *, fmt: str | None) -> str:
    """Resolve xlsx/csv source format from an explicit flag or file suffix."""
    if fmt is not None:
        if fmt not in {"xlsx", "csv"}:
            raise PortfolioError("INVALID_ARGUMENT", "unsupported statement format")
        return fmt
    suffix = Path(path).suffix.casefold()
    if suffix == ".xlsx":
        return "xlsx"
    if suffix == ".csv":
        return "csv"
    raise PortfolioError("UNSUPPORTED_SCHEMA", "unsupported statement file format")


def read_statement_input(path: Path, *, fmt: str | None = None) -> tuple[bytes, str]:
    """Read a statement file and return its bytes plus resolved format."""
    source_format = resolve_source_format(path, fmt=fmt)
    max_bytes = MAX_XLSX_BYTES if source_format == "xlsx" else MAX_CSV_BYTES
    payload = read_regular_file(path, max_bytes=max_bytes)
    return payload, source_format


def parse_json_object(payload: bytes) -> dict[str, object]:
    """Decode strict UTF-8 JSON bytes into a JSON object."""
    if type(payload) is not bytes:
        raise PortfolioError("MALFORMED_RESPONSE", "JSON input must be bytes")
    if not payload or len(payload) > MAX_JSON_BYTES:
        raise PortfolioError("MALFORMED_RESPONSE", "JSON input size is invalid")
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "JSON input is not valid UTF-8"
        ) from exc

    def _reject_constant(value: str) -> object:
        raise ValueError(f"unsupported JSON constant: {value}")

    try:
        parsed = json.loads(text, parse_constant=_reject_constant)
    except ValueError as exc:
        raise PortfolioError("MALFORMED_RESPONSE", "JSON input is malformed") from exc
    if not isinstance(parsed, dict):
        raise PortfolioError("MALFORMED_RESPONSE", "JSON input must be an object")
    return cast("dict[str, object]", parsed)


def read_json_object(path: Path) -> dict[str, object]:
    """Read and decode one JSON object file within bounds."""
    payload = read_regular_file(path, max_bytes=MAX_JSON_BYTES)
    return parse_json_object(payload)


def write_private_json(
    payload: object,
    path: Path,
    *,
    overwrite: bool = True,
) -> Path:
    """Atomically write canonical JSON to a private 0600 file."""
    target = Path(path)
    content = canonical_json(payload)
    return atomic_write(
        target.parent,
        target.name,
        content,
        overwrite=overwrite,
        permission_code="REGISTRY_PERMISSIONS",
    )


def _read_private_receipt(path: Path) -> bytes:
    require_private_file(path)
    try:
        with path.open("rb") as handle:
            payload = handle.read(MAX_RECEIPT_BYTES + 1)
    except OSError as exc:
        raise PortfolioError("IO_ERROR", "private file is unavailable") from exc
    if len(payload) > MAX_RECEIPT_BYTES:
        raise PortfolioError("IO_ERROR", "private file exceeds the safe size bound")
    return payload


def _private_directory_exists(directory: Path) -> bool:
    try:
        directory.lstat()
        return True
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise PortfolioError("IO_ERROR", "private storage is unavailable") from exc


def _existing_receipt_matches(
    target: Path,
    encoded: bytes,
    conflict_code: str,
    conflict_message: str,
) -> bool:
    try:
        target.lstat()
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise PortfolioError("IO_ERROR", "private file is unavailable") from exc
    if _read_private_receipt(target) == encoded:
        return True
    raise PortfolioError(conflict_code, conflict_message)


def write_immutable_receipt(
    payload: object,
    directory: Path,
    filename: str,
    *,
    conflict_code: str = "IO_ERROR",
    conflict_message: str = "conflicting immutable receipt",
) -> tuple[Path, bool]:
    """Write a content-addressed immutable private receipt idempotently."""
    directory_path = Path(directory)
    content = canonical_json(payload)
    encoded = content.encode("utf-8")
    directory_exists = _private_directory_exists(directory_path)
    if directory_exists:
        require_private_directory(directory_path)
    target = directory_path / filename
    if directory_exists and _existing_receipt_matches(
        target, encoded, conflict_code, conflict_message
    ):
        return target, False
    try:
        written = atomic_write(
            directory_path,
            filename,
            content,
            overwrite=False,
            permission_code="REGISTRY_PERMISSIONS",
        )
        return written, True
    except PortfolioError as exc:
        if exc.code != "IO_ERROR":
            raise
        if _existing_receipt_matches(target, encoded, conflict_code, conflict_message):
            return target, False
        raise exc from None


def _parse_header_date(value: str) -> str | None:
    try:
        return parse_date_value(value).isoformat()
    except PortfolioError:
        return None


class _HeaderState:
    def __init__(self) -> None:
        self.redacted_fields: set[str] = set()
        self.table_title: str | None = None
        self.from_date: str | None = None
        self.to_date: str | None = None
        self.client_code_present = False


def _mark_header_sensitive(canonical: str, state: _HeaderState) -> None:
    for marker, label in _SENSITIVE_HEADER_MARKERS:
        if marker in canonical:
            state.redacted_fields.add(label)
            if label == "client_code":
                state.client_code_present = True


def _detect_table_title(canonical: str) -> str | None:
    if "tradebook" in canonical and "charge" in canonical:
        return _SAFE_TABLE_TITLES[0]
    if "trades" in canonical and "charges" in canonical:
        return _SAFE_TABLE_TITLES[1]
    return None


def _apply_header_date(label: str, value_text: str, state: _HeaderState) -> None:
    if label in {"from date", "from"}:
        parsed = _parse_header_date(value_text)
        if parsed is not None:
            state.from_date = parsed
    elif label in {"to date", "to"}:
        parsed = _parse_header_date(value_text)
        if parsed is not None:
            state.to_date = parsed


def _process_header_cell(
    value: str, row: Sequence[str], index: int, state: _HeaderState
) -> None:
    canonical = normalize_header(value)
    _mark_header_sensitive(canonical, state)
    title = _detect_table_title(canonical)
    if title is not None:
        state.table_title = title
    label = canonical
    inline_value = ""
    if ":" in value:
        left, right = value.split(":", 1)
        label = normalize_header(left)
        inline_value = right.strip()
    if label not in _HEADER_LABELS:
        return
    if label in {"client code", "client id"}:
        state.redacted_fields.add("client_code")
        state.client_code_present = True
        return
    if label == "client name":
        state.redacted_fields.add("client_name")
        return
    value_text = inline_value
    if not value_text and index + 1 < len(row):
        value_text = row[index + 1].strip()
    _apply_header_date(label, value_text, state)


def summarize_header_rows(
    rows: Sequence[Sequence[str]],
) -> dict[str, object]:
    """Summarize preamble rows while redacting all sensitive values."""
    state = _HeaderState()
    for row in rows:
        for index, raw_value in enumerate(row):
            value = raw_value.strip()
            if value:
                _process_header_cell(value, row, index, state)
    return {
        "header_row_count": len(rows),
        "table_title": state.table_title,
        "client_code_present": state.client_code_present,
        "client_code_redacted": True,
        "redacted_header_fields": sorted(state.redacted_fields),
        "from_date": state.from_date,
        "to_date": state.to_date,
        "raw_header_values_echoed": False,
    }


def classify_trade_row(
    *,
    segment: str,
    exchange: str,
    product: str,
    order_type: str,
) -> tuple[str, str, str]:
    """Classify one Trades & Charges row as equity delivery or EXTERNAL."""
    segment_token = tokenize_label(segment)
    exchange_code = tokenize_label(exchange)
    if not segment_token:
        raise PortfolioError("MALFORMED_RESPONSE", "segment is required")
    if not exchange_code:
        raise PortfolioError("MALFORMED_RESPONSE", "exchange is required")
    if exchange_code != "NSE" and exchange_code not in _EXTERNAL_EXCHANGE_TOKENS:
        raise PortfolioError("UNSUPPORTED_SCHEMA", "exchange is not recognised")
    if segment_token in _EXTERNAL_SEGMENT_TOKENS:
        return (
            EXTERNAL_CLASSIFICATION,
            segment.upper().strip(),
            exchange.upper().strip(),
        )
    if segment_token not in _EQUITY_SEGMENT_TOKENS:
        raise PortfolioError("UNSUPPORTED_SCHEMA", "segment is not recognised")
    if exchange_code != "NSE":
        return (
            EXTERNAL_CLASSIFICATION,
            segment.upper().strip(),
            exchange.upper().strip(),
        )
    product_token = tokenize_label(product)
    order_type_tokens = frozenset(re.findall(r"[A-Z0-9]+", order_type.upper()))
    if product_token and (
        product_token in _EXTERNAL_PRODUCT_TOKENS
        or product_token not in _DELIVERY_PRODUCT_TOKENS
    ):
        return (
            EXTERNAL_CLASSIFICATION,
            segment.upper().strip(),
            exchange.upper().strip(),
        )
    if order_type_tokens & _EXTERNAL_ORDER_TYPE_TOKENS:
        return (
            EXTERNAL_CLASSIFICATION,
            segment.upper().strip(),
            exchange.upper().strip(),
        )
    return (
        EQUITY_CASH_DELIVERY_CLASSIFICATION,
        segment.upper().strip(),
        exchange.upper().strip(),
    )


def is_non_equity_external(exchange: str, product_or_segment: str) -> bool:
    """Return True unless the row is NSE cash-delivery equity."""
    if tokenize_label(exchange) != "NSE":
        return True
    return tokenize_label(product_or_segment) not in _SMARTAPI_CASH_PRODUCT_TOKENS


def classify_statement_fill(segment: str, series_or_product: str) -> str:
    """Classify a statement segment/series label as equity delivery or EXTERNAL."""
    segment_token = tokenize_label(segment)
    product_token = tokenize_label(series_or_product)
    if (
        segment_token in _EQUITY_SEGMENT_TOKENS
        and product_token in _DELIVERY_PRODUCT_TOKENS
    ):
        return EQUITY_CASH_DELIVERY_CLASSIFICATION
    return EXTERNAL_CLASSIFICATION


def print_cli_error(code: str, message: str) -> None:
    """Print one fixed-shape privacy-safe CLI error to stderr."""
    print(
        json.dumps(
            {"status": "ERROR", "code": code, "message": message},
            sort_keys=True,
            allow_nan=False,
        ),
        file=sys.stderr,
    )


def cli_exit_code(code: str) -> int:
    """Return the documented module CLI exit code for one error code."""
    return 2 if code in CLI_EXIT_TWO_CODES else 1


def execute_cli(action: Callable[[], int]) -> int:
    """Run one module CLI action with the fixed privacy-safe error contract."""
    try:
        return action()
    except PortfolioError as exc:
        print_cli_error(exc.code, exc.message)
        return cli_exit_code(exc.code)
    except OSError:
        print_cli_error("IO_ERROR", "file operation failed")
        return 2
    except Exception:
        print_cli_error("INTERNAL_ERROR", "internal error")
        return 2
