"""Local password-protected Angel One contract-note PDF parser.

This module reads PDF bytes in memory through ``pypdf`` only: no network module
is imported and no cloud upload is possible.  It implements the frozen
``angel-one-contract-note-text@v1`` grammar, validates every value in exact
paise arithmetic, never echoes preamble identifiers, passwords, or raw text,
and emits exactly ``broker-contract-note-report@v1`` validated by
``validate_contract_note_report`` before returning.
"""

from __future__ import annotations

import argparse
import io
import logging
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path
from typing import Any, Final, cast

import pypdf

from .errors import PortfolioError
from .statement_common import (
    EQUITY_CASH_DELIVERY_CLASSIFICATION,
    EXTERNAL_CLASSIFICATION,
    StatementArgumentParser,
    canonical_json,
    classify_statement_fill,
    execute_cli,
    parse_paise_exact,
    parse_quantity_exact,
    read_regular_file,
    sha256_hex,
    tokenize_label,
    validate_account_label,
    write_private_json,
)
from .statement_reconciliation import validate_contract_note_report

CONTRACT_NOTE_PDF_SCHEMA: Final = "broker-contract-note-report@v1"
CONTRACT_NOTE_PDF_PARSER_VERSION: Final = "contract-note-pdf-v1"
CONTRACT_NOTE_PARSER_VERSION: Final = CONTRACT_NOTE_PDF_PARSER_VERSION
PARSER_VERSION: Final = CONTRACT_NOTE_PDF_PARSER_VERSION
CONTRACT_NOTE_TEXT_GRAMMAR: Final = "angel-one-contract-note-text@v1"
DEFAULT_ACCOUNT_LABEL: Final = "CONTRACT_NOTE"
DEFAULT_PASSWORD_ENV: Final = "ANGELONE_CONTRACT_NOTE_PASSWORD"  # noqa: S105 - env var name
MAX_PDF_BYTES: Final = 16 * 1024 * 1024
MIN_PDF_BYTES: Final = 16
MAX_PDF_PAGES: Final = 200
MAX_EXTRACTED_TEXT_CHARS: Final = 4_000_000
MAX_PDF_LINES: Final = 20_000
MAX_CONTRACT_NOTE_FILLS: Final = 20_000

_SECRET_ENV_PATTERN: Final = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
_SYMBOL_PATTERN: Final = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,63}$")
_DATE_FRAGMENT: Final = (
    r"(?:[0-9]{2}-[0-9]{2}-[0-9]{4}|[0-9]{2}/[0-9]{2}/[0-9]{4}"
    r"|[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{2}-[A-Za-z]{3}-[0-9]{4})"
)
_MONTHS: Final[dict[str, int]] = {
    "JAN": 1,
    "FEB": 2,
    "MAR": 3,
    "APR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AUG": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}
_ISO_DATE_PATTERN: Final = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_DMY_DASH_PATTERN: Final = re.compile(r"^[0-9]{2}-[0-9]{2}-[0-9]{4}$")
_DMY_SLASH_PATTERN: Final = re.compile(r"^[0-9]{2}/[0-9]{2}/[0-9]{4}$")
_DMY_MONTH_PATTERN: Final = re.compile(r"^([0-9]{2})-([A-Za-z]{3})-([0-9]{4})$")
_HEADER_DATE_LINE_PATTERN: Final = re.compile(
    r"^(?:Trade\s+Date|Contract\s+Date)\s*:\s*(?P<date>" + _DATE_FRAGMENT + r")\s*$",
    re.IGNORECASE,
)
_TRADE_SECTION_MARKER: Final = re.compile(
    r"^(?:TRADES|TRADE\s+DETAILS)$", re.IGNORECASE
)
_CHARGE_SECTION_MARKER: Final = re.compile(
    r"^(?:CHARGES|CHARGES\s+SUMMARY|CHARGE\s+DETAILS)$", re.IGNORECASE
)
_ID_FRAGMENT: Final = r"(?:-|[A-Za-z0-9][A-Za-z0-9._-]{0,127})"
_TIME_FRAGMENT: Final = r"(?:-|[0-9]{2}:[0-9]{2}:[0-9]{2})"
_SYMBOL_FRAGMENT: Final = r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
_CODE_FRAGMENT: Final = r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}"
_SIDE_FRAGMENT: Final = r"(?:BUY|SELL|B|S)"
_QTY_FRAGMENT: Final = r"[0-9]+"
_PRICE_FRAGMENT: Final = r"[0-9][0-9,]*(?:\.[0-9]+)?"
_EXCHANGE_FRAGMENT: Final = r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}"
_TRADE_ROW_FIELDS: Final[tuple[tuple[str, str], ...]] = (
    ("date", r"-|" + _DATE_FRAGMENT),
    ("trade_id", _ID_FRAGMENT),
    ("order_id", _ID_FRAGMENT),
    ("time", _TIME_FRAGMENT),
    ("symbol", _SYMBOL_FRAGMENT),
    ("segment", _CODE_FRAGMENT),
    ("series", _CODE_FRAGMENT),
    ("side", _SIDE_FRAGMENT),
    ("quantity", _QTY_FRAGMENT),
    ("price", _PRICE_FRAGMENT),
    ("exchange", _EXCHANGE_FRAGMENT),
)
_CHARGE_LINE_PATTERN: Final = re.compile(
    r"^(?P<label>[A-Za-z][A-Za-z /&.-]{0,63}?)"
    r"(?:\s*\|\s*|\s*:\s*|[ \t]{2,})\s*"
    r"(?:Rs\.?\s*)?(?P<amount>[0-9][0-9,]*(?:\.[0-9]+)?)\s*$",
    re.IGNORECASE,
)
_CHARGE_LABEL_BUCKETS: Final[dict[str, str]] = {
    "BROKERAGE": "brokerage",
    "STT": "stt",
    "SECURITIES TRANSACTION TAX": "stt",
    "GST": "gst_total",
    "GOODS AND SERVICES TAX": "gst_total",
    "CGST": "gst_leaf",
    "SGST": "gst_leaf",
    "IGST": "gst_leaf",
    "STAMP DUTY": "stamp",
    "STAMP CHARGES": "stamp",
    "SEBI": "sebi_exchange",
    "SEBI FEES": "sebi_exchange",
    "SEBI CHARGES": "sebi_exchange",
    "SEBI TURNOVER FEE": "sebi_exchange",
    "EXCHANGE": "sebi_exchange",
    "EXCHANGE CHARGES": "sebi_exchange",
    "EXCHANGE TRANSACTION CHARGES": "sebi_exchange",
    "TRANSACTION CHARGES": "sebi_exchange",
    "TURNOVER CHARGES": "sebi_exchange",
    "EXCHANGE TURNOVER CHARGES": "sebi_exchange",
    "DP": "dp",
    "DP CHARGES": "dp",
    "DEPOSITORY CHARGES": "dp",
    "IPFT": "other",
    "IPFT CHARGES": "other",
    "INVESTOR PROTECTION": "other",
    "INVESTOR PROTECTION FUND": "other",
    "OTHER": "other",
    "OTHER CHARGES": "other",
    "OTHER FEES": "other",
    "TOTAL": "total",
    "TOTAL CHARGES": "total",
    "TOTAL TAXES AND CHARGES": "total",
    "TOTAL FEES": "total",
}


def _build_trade_row_pattern(separator: str) -> re.Pattern[str]:
    groups = [f"(?P<{name}>{fragment})" for name, fragment in _TRADE_ROW_FIELDS]
    return re.compile(r"^\s*" + separator.join(groups) + r"\s*$", re.IGNORECASE)


_TRADE_ROW_PIPE_PATTERN: Final = _build_trade_row_pattern(r"\s*\|\s*")
_TRADE_ROW_SPACE_PATTERN: Final = _build_trade_row_pattern(r"[ \t]{2,}")


@dataclass
class _ChargeAccumulator:
    seen_labels: set[str] = field(default_factory=set[str])
    single_values: dict[str, int] = field(default_factory=dict[str, int])
    summed_values: dict[str, int] = field(default_factory=dict[str, int])
    gst_leaves: list[int] = field(default_factory=list[int])
    gst_total: int | None = None
    explicit_total: int | None = None


def read_secret_env(env_name: object) -> str | None:
    """Return one non-empty environment secret without echoing its value."""
    if not isinstance(env_name, str) or _SECRET_ENV_PATTERN.fullmatch(env_name) is None:
        raise PortfolioError("INVALID_ARGUMENT", "environment variable name is invalid")
    value = os.environ.get(env_name)
    return value if value else None


def _normalize_password_value(password: object) -> str | None:
    if password is None or password == "":
        return None
    if not isinstance(password, str):
        raise PortfolioError("INVALID_ARGUMENT", "contract note password is invalid")
    return password


def _validate_pdf_input(pdf_bytes: object) -> bytes:
    if type(pdf_bytes) is not bytes:
        raise PortfolioError("MALFORMED_RESPONSE", "contract note pdf input is invalid")
    raw = pdf_bytes
    if len(raw) < MIN_PDF_BYTES:
        raise PortfolioError("MALFORMED_RESPONSE", "contract note pdf input is invalid")
    if len(raw) > MAX_PDF_BYTES:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note pdf input exceeds the safe size bound"
        )
    if raw[:5] != b"%PDF-":
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note pdf header is invalid"
        )
    return raw


def _open_pdf_reader(raw: bytes) -> pypdf.PdfReader:
    try:
        return pypdf.PdfReader(io.BytesIO(raw), strict=False)
    except Exception:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note pdf could not be read"
        ) from None


def _decrypt_pdf_reader(reader: pypdf.PdfReader, password: str | None) -> None:
    if not password:
        raise PortfolioError("INVALID_ARGUMENT", "contract note password is required")
    try:
        decrypted = reader.decrypt(password)
    except Exception:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note pdf decryption failed"
        ) from None
    if not decrypted:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note pdf decryption failed"
        )


def _reader_page_count(reader: pypdf.PdfReader, *, encrypted: bool) -> int:
    message = (
        "contract note pdf decryption failed"
        if encrypted
        else "contract note pdf could not be read"
    )
    try:
        page_count = len(reader.pages)
    except Exception:
        raise PortfolioError("MALFORMED_RESPONSE", message) from None
    if page_count < 1 or page_count > MAX_PDF_PAGES:
        raise PortfolioError(
            "UNSUPPORTED_SCHEMA", "contract note pdf page count is unsupported"
        )
    return page_count


def _extract_page_texts(reader: pypdf.PdfReader, page_count: int) -> list[str]:
    pages_text: list[str] = []
    total_chars = 0
    total_lines = 0
    for index in range(page_count):
        text_value: object
        try:
            text_value = cast("object", reader.pages[index].extract_text())
        except Exception:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "contract note pdf text extraction failed"
            ) from None
        if not isinstance(text_value, str):
            raise PortfolioError(
                "MALFORMED_RESPONSE", "contract note pdf text extraction failed"
            )
        total_chars += len(text_value)
        if total_chars > MAX_EXTRACTED_TEXT_CHARS:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "contract note pdf text exceeds the safe bound"
            )
        total_lines += len(text_value.splitlines())
        if total_lines > MAX_PDF_LINES:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "contract note pdf text exceeds the line bound"
            )
        pages_text.append(text_value)
    return pages_text


def _extract_pdf_pages_with_reader(
    raw: bytes, password: str | None
) -> tuple[list[str], bool]:
    reader = _open_pdf_reader(raw)
    was_encrypted = bool(reader.is_encrypted)
    if was_encrypted:
        _decrypt_pdf_reader(reader, password)
    page_count = _reader_page_count(reader, encrypted=was_encrypted)
    return _extract_page_texts(reader, page_count), was_encrypted


def _extract_pdf_pages(raw: bytes, password: str | None) -> tuple[list[str], bool]:
    logger = logging.getLogger("pypdf")
    previous_level = logger.level
    logger.setLevel(logging.CRITICAL)
    try:
        return _extract_pdf_pages_with_reader(raw, password)
    finally:
        logger.setLevel(previous_level)


def extract_pdf_text(
    pdf_bytes: bytes, *, password: str | None = None
) -> tuple[list[str], bool]:
    """Extract per-page text locally from bounded PDF bytes."""
    normalized_password = _normalize_password_value(password)
    raw = _validate_pdf_input(pdf_bytes)
    try:
        return _extract_pdf_pages(raw, normalized_password)
    finally:
        normalized_password = None
        password = None


def _parse_date_token(raw_date: str) -> date:
    text = raw_date.strip()
    try:
        if _ISO_DATE_PATTERN.fullmatch(text):
            return date.fromisoformat(text)
        if _DMY_DASH_PATTERN.fullmatch(text):
            return datetime.strptime(text, "%d-%m-%Y").date()
        if _DMY_SLASH_PATTERN.fullmatch(text):
            return datetime.strptime(text, "%d/%m/%Y").date()
        match = _DMY_MONTH_PATTERN.fullmatch(text)
        if match is not None:
            month = _MONTHS.get(match.group(2).upper())
            if month is not None:
                return date(int(match.group(3)), month, int(match.group(1)))
    except ValueError:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note date is invalid"
        ) from None
    raise PortfolioError("MALFORMED_RESPONSE", "contract note date is invalid")


def _split_sections(lines: Sequence[str]) -> tuple[list[date], list[str], list[str]]:
    dates: list[date] = []
    trade_lines: list[str] = []
    charge_lines: list[str] = []
    state = "preamble"
    for raw_line in lines:
        line = raw_line.strip(" \t")
        if not line:
            continue
        if state == "preamble":
            header = _HEADER_DATE_LINE_PATTERN.fullmatch(line)
            if header is not None:
                dates.append(_parse_date_token(header.group("date")))
            elif _TRADE_SECTION_MARKER.fullmatch(line) is not None:
                state = "trades"
            continue
        if state == "trades" and _CHARGE_SECTION_MARKER.fullmatch(line) is None:
            trade_lines.append(line)
            continue
        if state == "trades":
            state = "charges"
            continue
        charge_lines.append(line)
    if state == "preamble":
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note trade section is missing"
        )
    if state == "trades":
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note charge section is missing"
        )
    return dates, trade_lines, charge_lines


def _resolve_header_date(dates: Sequence[date]) -> date:
    if not dates:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note trade date is missing"
        )
    if len(set(dates)) > 1:
        raise PortfolioError("MALFORMED_RESPONSE", "contract note dates conflict")
    return dates[0]


def _normalize_symbol(raw: str) -> str:
    symbol = raw.strip().upper()
    if symbol.endswith("-EQ"):
        symbol = symbol[:-3]
    if not symbol or _SYMBOL_PATTERN.fullmatch(symbol) is None:
        raise PortfolioError("MALFORMED_RESPONSE", "contract note symbol is invalid")
    return symbol


def _parse_time_token(raw_time: str, session_iso: str) -> tuple[str | None, bool]:
    if raw_time == "-":
        return None, True
    try:
        time.fromisoformat(raw_time)
    except ValueError:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note trade time is invalid"
        ) from None
    return f"{session_iso}T{raw_time}+05:30", False


def _normalize_side(raw: str) -> str:
    upper = raw.upper()
    if upper == "B":
        return "BUY"
    if upper == "S":
        return "SELL"
    return upper


def _match_trade_row(line: str) -> re.Match[str]:
    match = _TRADE_ROW_PIPE_PATTERN.fullmatch(line)
    if match is None:
        match = _TRADE_ROW_SPACE_PATTERN.fullmatch(line)
    if match is None:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note trade row is malformed"
        )
    return match


def _parse_trade_row(line: str, *, statement_session: date) -> dict[str, object]:
    match = _match_trade_row(line)
    date_text = match.group("date")
    if date_text != "-" and _parse_date_token(date_text) != statement_session:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note row date conflicts with session"
        )
    session_iso = statement_session.isoformat()
    timestamp, date_only = _parse_time_token(match.group("time"), session_iso)
    segment = match.group("segment").upper()
    series = match.group("series").upper()
    exchange = match.group("exchange").upper()
    classification = classify_statement_fill(segment, series)
    if (
        classification != EQUITY_CASH_DELIVERY_CLASSIFICATION
        or tokenize_label(exchange) != "NSE"
    ):
        classification = EXTERNAL_CLASSIFICATION
    price_paise = parse_paise_exact(match.group("price"))
    if price_paise <= 0:
        raise PortfolioError("MALFORMED_RESPONSE", "contract note price is invalid")
    trade_id = match.group("trade_id")
    order_id = match.group("order_id")
    return {
        "broker_order_id": None if order_id == "-" else order_id,
        "broker_trade_id": None if trade_id == "-" else trade_id,
        "session": session_iso,
        "isin": None,
        "symbol": _normalize_symbol(match.group("symbol")),
        "segment": segment,
        "series_or_product": series,
        "side": _normalize_side(match.group("side")),
        "quantity": parse_quantity_exact(match.group("quantity")),
        "price_paise": price_paise,
        "trade_timestamp_ist": timestamp,
        "date_only": date_only,
        "classification": classification,
        "allocation": None,
    }


def _parse_fills(
    trade_lines: Sequence[str], *, statement_session: date
) -> list[dict[str, object]]:
    fills: list[dict[str, object]] = []
    for line in trade_lines:
        if len(fills) >= MAX_CONTRACT_NOTE_FILLS:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "contract note fills exceed the safe bound"
            )
        fills.append(_parse_trade_row(line, statement_session=statement_session))
    return fills


def _parse_charge_line(line: str) -> tuple[str, str, int]:
    match = _CHARGE_LINE_PATTERN.fullmatch(line)
    if match is None:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "unrecognized contract note charge line"
        )
    label = re.sub(r"\s+", " ", match.group("label").strip()).strip().upper()
    bucket = _CHARGE_LABEL_BUCKETS.get(label)
    if bucket is None:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "unrecognized contract note charge line"
        )
    return label, bucket, parse_paise_exact(match.group("amount"))


def _add_charge_line(
    accumulator: _ChargeAccumulator, label: str, bucket: str, amount: int
) -> None:
    if label in accumulator.seen_labels:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "duplicate contract note charge line"
        )
    accumulator.seen_labels.add(label)
    if bucket == "gst_leaf":
        accumulator.gst_leaves.append(amount)
    elif bucket == "gst_total":
        if accumulator.gst_total is not None:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "duplicate contract note charge line"
            )
        accumulator.gst_total = amount
    elif bucket == "total":
        if accumulator.explicit_total is not None:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "duplicate contract note charge line"
            )
        accumulator.explicit_total = amount
    elif bucket in {"sebi_exchange", "other"}:
        accumulator.summed_values[bucket] = (
            accumulator.summed_values.get(bucket, 0) + amount
        )
    else:
        if bucket in accumulator.single_values:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "duplicate contract note charge line"
            )
        accumulator.single_values[bucket] = amount


def _resolve_gst(accumulator: _ChargeAccumulator) -> int:
    if accumulator.gst_leaves:
        leaf_sum = sum(accumulator.gst_leaves)
        if accumulator.gst_total is not None and accumulator.gst_total != leaf_sum:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "contract note GST breakdown conflicts"
            )
        return leaf_sum
    return accumulator.gst_total if accumulator.gst_total is not None else 0


def _build_charges(charge_lines: Sequence[str]) -> dict[str, object]:
    accumulator = _ChargeAccumulator()
    for line in charge_lines:
        label, bucket, amount = _parse_charge_line(line)
        _add_charge_line(accumulator, label, bucket, amount)
    components: dict[str, int] = {
        "brokerage_paise": accumulator.single_values.get("brokerage", 0),
        "stt_paise": accumulator.single_values.get("stt", 0),
        "gst_paise": _resolve_gst(accumulator),
        "stamp_paise": accumulator.single_values.get("stamp", 0),
        "sebi_exchange_paise": accumulator.summed_values.get("sebi_exchange", 0),
        "dp_paise": accumulator.single_values.get("dp", 0),
        "other_paise": accumulator.summed_values.get("other", 0),
    }
    component_sum = sum(components.values())
    explicit_total = accumulator.explicit_total
    if explicit_total is None:
        fees_complete = False
        total_fee_paise = component_sum
    elif explicit_total != component_sum:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note charges do not reconcile"
        )
    else:
        fees_complete = True
        total_fee_paise = explicit_total
    return {
        "fee_scope": "SESSION_TOTAL",
        **components,
        "total_fee_paise": total_fee_paise,
        "fees_complete": fees_complete,
    }


def _parse_contract_lines(
    lines: Sequence[str], *, source_sha256: str, account_label: str
) -> dict[str, Any]:
    dates, trade_lines, charge_lines = _split_sections(lines)
    statement_session = _resolve_header_date(dates)
    fills = _parse_fills(trade_lines, statement_session=statement_session)
    charges = _build_charges(charge_lines)
    report: dict[str, object] = {
        "schema": CONTRACT_NOTE_PDF_SCHEMA,
        "source_type": "contract_note",
        "source_sha256": source_sha256,
        "source_format": "pdf",
        "statement_session": statement_session.isoformat(),
        "account_label": account_label,
        "fills": fills,
        "charges": charges,
        "parser_version": CONTRACT_NOTE_PDF_PARSER_VERSION,
        "no_cloud_upload": True,
    }
    return validate_contract_note_report(report)


def parse_contract_note_pdf(
    pdf_bytes: bytes,
    *,
    password: str | None = None,
    account_label: str = DEFAULT_ACCOUNT_LABEL,
) -> dict[str, Any]:
    """Parse local PDF bytes into a validated contract-note report."""
    if type(pdf_bytes) is not bytes:
        raise PortfolioError("MALFORMED_RESPONSE", "contract note pdf input is invalid")
    validated_label = validate_account_label(account_label)
    source_sha256 = sha256_hex(pdf_bytes)
    pages_text, _was_encrypted = extract_pdf_text(pdf_bytes, password=password)
    lines: list[str] = []
    for page_text in pages_text:
        lines.extend(page_text.splitlines())
    return _parse_contract_lines(
        lines, source_sha256=source_sha256, account_label=validated_label
    )


def load_contract_note_pdf(
    path: Path,
    *,
    password: str | None = None,
    account_label: str = DEFAULT_ACCOUNT_LABEL,
) -> dict[str, Any]:
    """Read one regular non-symlink PDF file and parse it locally."""
    payload = read_regular_file(Path(path), max_bytes=MAX_PDF_BYTES)
    return parse_contract_note_pdf(
        payload, password=password, account_label=account_label
    )


def _build_parser() -> StatementArgumentParser:
    parser = StatementArgumentParser(
        prog="contract-note-pdf",
        description="Parse one local password-protected contract-note PDF.",
        allow_abbrev=False,
    )
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--password-env", default=DEFAULT_PASSWORD_ENV)
    parser.add_argument("--account-label", default=DEFAULT_ACCOUNT_LABEL)
    parser.add_argument("--output", type=Path, default=None)
    return parser


def _run(args: argparse.Namespace) -> int:
    password = read_secret_env(cast("str", args.password_env))
    report = load_contract_note_pdf(
        cast("Path", args.input),
        password=password,
        account_label=cast("str", args.account_label),
    )
    output = cast("Path | None", args.output)
    if output is not None:
        write_private_json(report, output)
    else:
        sys.stdout.write(canonical_json(report))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    def action() -> int:
        return _run(_build_parser().parse_args(argv))

    return execute_cli(action)


__all__ = [
    "CONTRACT_NOTE_PDF_PARSER_VERSION",
    "CONTRACT_NOTE_PDF_SCHEMA",
    "CONTRACT_NOTE_PARSER_VERSION",
    "CONTRACT_NOTE_TEXT_GRAMMAR",
    "DEFAULT_ACCOUNT_LABEL",
    "DEFAULT_PASSWORD_ENV",
    "MAX_EXTRACTED_TEXT_CHARS",
    "MAX_PDF_BYTES",
    "MAX_PDF_LINES",
    "MAX_PDF_PAGES",
    "PARSER_VERSION",
    "extract_pdf_text",
    "load_contract_note_pdf",
    "main",
    "parse_contract_note_pdf",
    "read_secret_env",
]


if __name__ == "__main__":
    raise SystemExit(main())
