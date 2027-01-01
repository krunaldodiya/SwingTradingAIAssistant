"""Offline Angel One Ledger statement importer (XLSX and CSV).

Parses the cash ledger into deterministic entries with exact integer paise,
verifies the running-balance chain (chronological or reversed descending),
classifies each entry from narration keywords without echoing narration text,
and never treats a ledger entry as a trade fill or mutates any ledger file.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Final, cast

from .errors import PortfolioError
from .statement_common import (
    MAX_ID_LENGTH,
    HeaderField,
    HeaderLayout,
    StatementArgumentParser,
    canonical_json,
    execute_cli,
    extract_field_value,
    find_header_row,
    parse_date_value,
    parse_paise_exact,
    parse_signed_paise_exact,
    read_statement_input,
    read_statement_sheets,
    sanitize_text,
    sha256_hex,
    summarize_header_rows,
    validate_row_widths,
    write_immutable_receipt,
)

LEDGER_STATEMENT_SCHEMA: Final = "angel-one-ledger-statement@v1"
RECEIPT_PREFIX: Final = "angel-one-ledger-statement-sha256:"
SOURCE_FORMAT_LABEL: Final = "ANGEL_ONE_LEDGER_STATEMENT"
ENTRY_SCOPE: Final = "ACCOUNT_CASH_LEDGER"
ENTRY_KINDS: Final[tuple[str, ...]] = (
    "AMC_CHARGE",
    "BROKERAGE_OR_TRADING_CHARGE",
    "DIVIDEND_OR_CORPORATE",
    "DP_CHARGE",
    "FUNDS_DEPOSIT",
    "FUNDS_WITHDRAWAL",
    "INTEREST",
    "OTHER_LEDGER_ENTRY",
)
LEDGER_HEADER_FIELDS: Final[tuple[HeaderField, ...]] = (
    HeaderField(
        name="date",
        aliases=(
            "Date",
            "Posting Date",
            "Voucher Date",
            "Trans Date",
            "Transaction Date",
        ),
    ),
    HeaderField(
        name="narration",
        aliases=("Narration", "Description", "Particulars", "Remarks"),
    ),
    HeaderField(
        name="voucher",
        aliases=(
            "Voucher No",
            "Voucher No.",
            "Reference",
            "Reference No",
            "Ref No",
            "Ref No.",
        ),
        required=False,
    ),
    HeaderField(
        name="debit",
        aliases=("Debit", "Debit (Dr)", "Dr", "Debit Amount"),
    ),
    HeaderField(
        name="credit",
        aliases=("Credit", "Credit (Cr)", "Cr", "Credit Amount"),
    ),
    HeaderField(
        name="balance",
        aliases=("Balance", "Closing Balance", "Balance (Cr/Dr)"),
    ),
)
_BALANCE_SUFFIX = re.compile(r"^(.+?)\s*(dr|cr)\.?$", re.IGNORECASE)


@dataclass(frozen=True)
class _LedgerRow:
    session: str
    parsed_date: date
    narration: str
    voucher_ref: str | None
    debit_paise: int
    credit_paise: int
    balance_paise: int


def parse_ledger_balance(value: str) -> int:
    """Parse a signed/bracketed balance with optional Dr/Cr suffix."""
    text = value.strip()
    if not text:
        raise PortfolioError("MALFORMED_RESPONSE", "required numeric value is missing")
    match = _BALANCE_SUFFIX.fullmatch(text)
    if match is not None:
        number_text = match.group(1).strip()
        suffix = match.group(2).casefold()
        magnitude = parse_paise_exact(number_text)
        return -magnitude if suffix == "dr" else magnitude
    return parse_signed_paise_exact(text)


def _parse_ledger_row(row: Sequence[str], layout: HeaderLayout) -> _LedgerRow:
    date_value = parse_date_value(extract_field_value(row, layout, "date"))
    narration = sanitize_text(extract_field_value(row, layout, "narration"))
    if not narration:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "required ledger narration is missing"
        )
    voucher_text = sanitize_text(
        extract_field_value(row, layout, "voucher"), max_length=MAX_ID_LENGTH
    )
    debit_paise = parse_paise_exact(
        extract_field_value(row, layout, "debit"), allow_blank=True
    )
    credit_paise = parse_paise_exact(
        extract_field_value(row, layout, "credit"), allow_blank=True
    )
    if debit_paise > 0 and credit_paise > 0:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "ledger entry cannot have both debit and credit"
        )
    balance_paise = parse_ledger_balance(extract_field_value(row, layout, "balance"))
    return _LedgerRow(
        session=date_value.isoformat(),
        parsed_date=date_value,
        narration=narration,
        voucher_ref=voucher_text or None,
        debit_paise=debit_paise,
        credit_paise=credit_paise,
        balance_paise=balance_paise,
    )


def _parse_rows(
    rows: Sequence[Sequence[str]], header_index: int, layout: HeaderLayout
) -> list[_LedgerRow]:
    parsed: list[_LedgerRow] = []
    for row in rows[header_index + 1 :]:
        if not any(cell.strip() for cell in row):
            continue
        parsed.append(_parse_ledger_row(row, layout))
    if not parsed:
        raise PortfolioError("MALFORMED_RESPONSE", "ledger statement has no data rows")
    return parsed


def _verify_balance_chain(rows: Sequence[_LedgerRow]) -> None:
    for index in range(1, len(rows)):
        previous = rows[index - 1]
        current = rows[index]
        expected = previous.balance_paise + current.credit_paise - current.debit_paise
        if current.balance_paise != expected:
            raise PortfolioError(
                "LEDGER_BALANCE_MISMATCH", "ledger running balance does not reconcile"
            )


def _order_rows(rows: list[_LedgerRow]) -> tuple[list[_LedgerRow], str]:
    dates = [row.parsed_date for row in rows]
    non_decreasing = all(
        dates[index] >= dates[index - 1] for index in range(1, len(dates))
    )
    non_increasing = all(
        dates[index] <= dates[index - 1] for index in range(1, len(dates))
    )
    if not non_decreasing and not non_increasing:
        raise PortfolioError("MALFORMED_RESPONSE", "ledger dates must be monotonic")
    if non_decreasing:
        _verify_balance_chain(rows)
        return rows, "ASCENDING_OR_EQUAL_PRESENTED"
    has_equal_adjacent = any(
        dates[index] == dates[index - 1] for index in range(1, len(dates))
    )
    if has_equal_adjacent:
        _verify_balance_chain(rows)
        return rows, "DESCENDING_EQUAL_DATES_PRESENTED"
    ordered = list(reversed(rows))
    _verify_balance_chain(ordered)
    return ordered, "DESCENDING_REVERSED"


def classify_ledger_entry(
    narration: str, *, debit_paise: int, credit_paise: int
) -> str:
    """Classify one ledger narration using the frozen precedence list."""
    upper = " ".join(narration.upper().split())
    if "AMC" in upper or "ANNUAL MAINTENANCE" in upper:
        return "AMC_CHARGE"
    if "DP CHARGE" in upper or "DP CHRG" in upper or "DP " in upper:
        return "DP_CHARGE"
    if "INTEREST" in upper:
        return "INTEREST"
    if any(
        keyword in upper
        for keyword in (
            "NEFT",
            "RTGS",
            "IMPS",
            "UPI",
            "BANK",
            "TRANSFER",
            "DEPOSIT",
            "WITHDRAW",
            "FUND",
        )
    ):
        if credit_paise > 0 and debit_paise == 0:
            return "FUNDS_DEPOSIT"
        if debit_paise > 0 and credit_paise == 0:
            return "FUNDS_WITHDRAWAL"
    if any(keyword in upper for keyword in ("BROKERAGE", "STT", "TAX", "GST")):
        return "BROKERAGE_OR_TRADING_CHARGE"
    if "DIVIDEND" in upper:
        return "DIVIDEND_OR_CORPORATE"
    return "OTHER_LEDGER_ENTRY"


def _entry_output(index: int, row: _LedgerRow) -> dict[str, object]:
    return {
        "entry_index": index,
        "session": row.session,
        "voucher_ref": row.voucher_ref,
        "debit_paise": row.debit_paise,
        "credit_paise": row.credit_paise,
        "balance_paise": row.balance_paise,
        "entry_kind": classify_ledger_entry(
            row.narration, debit_paise=row.debit_paise, credit_paise=row.credit_paise
        ),
        "entry_scope": ENTRY_SCOPE,
        "allocation": None,
        "ownership_confirmation_required": False,
        "is_fill": False,
    }


def _build_summary(
    ordered: Sequence[_LedgerRow],
    entries: Sequence[Mapping[str, object]],
    header_summary: Mapping[str, object],
    date_order: str,
) -> dict[str, object]:
    opening = ordered[0].balance_paise - (
        ordered[0].credit_paise - ordered[0].debit_paise
    )
    closing = ordered[-1].balance_paise
    total_debit = sum(row.debit_paise for row in ordered)
    total_credit = sum(row.credit_paise for row in ordered)
    net_flow = total_credit - total_debit
    if closing - opening != net_flow:
        raise PortfolioError(
            "LEDGER_BALANCE_MISMATCH", "ledger opening and closing balances disagree"
        )
    kind_counts: dict[str, int] = dict.fromkeys(ENTRY_KINDS, 0)
    for entry in entries:
        kind = str(entry["entry_kind"])
        kind_counts[kind] = kind_counts.get(kind, 0) + 1
    return {
        **header_summary,
        "row_count": len(ordered),
        "total_debit_paise": total_debit,
        "total_credit_paise": total_credit,
        "net_cash_flow_paise": net_flow,
        "opening_balance_before_first_row_paise": opening,
        "closing_balance_paise": closing,
        "statement_date_order": date_order,
        "entry_kind_counts": kind_counts,
        "limitations": [
            "CASH_LEDGER_ONLY_NOT_FILLS",
            "DATE_ONLY_NO_INTRADAY_TIME",
            "NARRATION_TEXT_NOT_ECHOED",
            "LEDGER_NEVER_MUTATED",
        ],
    }


def _parse_sheet_rows(
    rows: Sequence[Sequence[str]],
) -> tuple[list[_LedgerRow], dict[str, object]]:
    header_index, layout = find_header_row(rows, LEDGER_HEADER_FIELDS)
    validate_row_widths(rows, header_index)
    header_summary = summarize_header_rows(rows[:header_index])
    return _parse_rows(rows, header_index, layout), header_summary


def _locate_ledger(
    sheets: Sequence[tuple[str, list[list[str]]]],
) -> tuple[list[_LedgerRow], dict[str, object]]:
    first_error: PortfolioError | None = None
    for _name, sheet_rows in sheets:
        try:
            return _parse_sheet_rows(sheet_rows)
        except PortfolioError as exc:
            if exc.code in {"UNSUPPORTED_SCHEMA", "MALFORMED_RESPONSE"}:
                if first_error is None:
                    first_error = exc
                continue
            raise
    if first_error is not None:
        raise first_error
    raise PortfolioError("UNSUPPORTED_SCHEMA", "statement table header not found")


def parse_ledger_statement(payload: bytes, *, source_format: str) -> dict[str, Any]:
    """Parse one Angel One Ledger statement from bytes."""
    if source_format not in {"xlsx", "csv"}:
        raise PortfolioError(
            "UNSUPPORTED_SCHEMA", "unsupported statement source format"
        )
    digest = sha256_hex(payload)
    receipt = f"{RECEIPT_PREFIX}{digest}"
    sheets = read_statement_sheets(payload, source_format)
    rows, header_summary = _locate_ledger(sheets)
    ordered, date_order = _order_rows(rows)
    entries = [_entry_output(index, row) for index, row in enumerate(ordered, start=1)]
    summary = _build_summary(ordered, entries, header_summary, date_order)
    return {
        "schema": LEDGER_STATEMENT_SCHEMA,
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
        "entries": entries,
    }


def load_ledger_statement(path: Path, *, fmt: str | None = None) -> dict[str, Any]:
    """Read and parse one local Angel One Ledger statement."""
    payload, source_format = read_statement_input(path, fmt=fmt)
    return parse_ledger_statement(payload, source_format=source_format)


def write_ledger_report(report: Mapping[str, Any], output_dir: Path) -> Path:
    """Write one immutable private ledger report into output_dir."""
    raw_source = report.get("source")
    if not isinstance(raw_source, Mapping):
        raise PortfolioError("MALFORMED_RESPONSE", "ledger report source is invalid")
    source = cast("Mapping[str, object]", raw_source)
    sha256 = source.get("sha256")
    if not isinstance(sha256, str):
        raise PortfolioError("MALFORMED_RESPONSE", "ledger report digest is invalid")
    filename = f"ledger-statement-{sha256[:16]}.json"
    path, _created = write_immutable_receipt(report, output_dir, filename)
    return path


def _build_parser() -> argparse.ArgumentParser:
    parser = StatementArgumentParser(
        prog="angel-one-ledger-statement",
        description="Parse an offline Angel One Ledger statement into JSON.",
    )
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--format", choices=("xlsx", "csv"), default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    return parser


def _run(args: argparse.Namespace) -> int:
    report = load_ledger_statement(args.input, fmt=args.format)
    if args.output_dir is not None:
        write_ledger_report(report, args.output_dir)
        return 0
    sys.stdout.write(canonical_json(report))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    def action() -> int:
        return _run(_build_parser().parse_args(argv))

    return execute_cli(action)


__all__ = [
    "ENTRY_KINDS",
    "LEDGER_HEADER_FIELDS",
    "LEDGER_STATEMENT_SCHEMA",
    "RECEIPT_PREFIX",
    "classify_ledger_entry",
    "load_ledger_statement",
    "main",
    "parse_ledger_balance",
    "parse_ledger_statement",
    "write_ledger_report",
]
