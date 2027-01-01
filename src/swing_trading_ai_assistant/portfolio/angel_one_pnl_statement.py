"""Offline Angel One P&L summary importer (XLSX and CSV).

The summary is evidence-only: rows are NEVER fills, every row keeps
``allocation: null``, non-equity segments are automatically ``EXTERNAL`` and
unrecognized extra table columns fail closed unless the caller explicitly
allows them.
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
    EXTERNAL_CLASSIFICATION,
    HeaderField,
    HeaderLayout,
    StatementArgumentParser,
    canonical_json,
    execute_cli,
    extract_field_value,
    find_header_row,
    normalize_header,
    parse_paise_exact,
    parse_signed_paise_exact,
    read_statement_input,
    read_statement_sheets,
    sanitize_text,
    sha256_hex,
    summarize_header_rows,
    tokenize_label,
    validate_row_widths,
    write_immutable_receipt,
)

PNL_SUMMARY_SCHEMA: Final = "angel-one-pnl-summary@v1"
RECEIPT_PREFIX: Final = "angel-one-pnl-summary-sha256:"
SOURCE_FORMAT_LABEL: Final = "ANGEL_ONE_PNL_SUMMARY"
EQUITY_SUMMARY_CLASSIFICATION: Final = "EQUITY_SUMMARY_UNATTRIBUTED"
METRIC_NAMES: Final[tuple[str, ...]] = (
    "realized_pnl_paise",
    "unrealized_pnl_paise",
    "net_pnl_paise",
    "total_charges_paise",
    "turnover_paise",
)
SIGNED_METRICS: Final[frozenset[str]] = frozenset(
    {"realized_pnl_paise", "unrealized_pnl_paise", "net_pnl_paise"}
)
PNL_HEADER_FIELDS: Final[tuple[HeaderField, ...]] = (
    HeaderField(
        name="segment",
        aliases=("Segment", "Segment Name", "Product"),
        required=True,
    ),
    HeaderField(
        name="realized_pnl_paise",
        aliases=("Realized P&L", "Realised P&L", "Realized PnL"),
        required=False,
    ),
    HeaderField(
        name="unrealized_pnl_paise",
        aliases=("Unrealized P&L", "Unrealised P&L", "Unrealized PnL"),
        required=False,
    ),
    HeaderField(
        name="net_pnl_paise",
        aliases=("Net P&L", "Net PnL", "Net Realized P&L"),
        required=False,
    ),
    HeaderField(
        name="total_charges_paise",
        aliases=(
            "Total Charges",
            "Charges",
            "Total Tax & Charges",
            "Brokerage & Charges",
        ),
        required=False,
    ),
    HeaderField(
        name="turnover_paise",
        aliases=("Turnover", "Gross Turnover"),
        required=False,
    ),
)
_KNOWN_HEADER_CANONICALS: Final[frozenset[str]] = frozenset(
    normalize_header(alias) for field in PNL_HEADER_FIELDS for alias in field.aliases
)
_EQUITY_SEGMENT_TOKENS: Final[frozenset[str]] = frozenset(
    {"EQUITY", "NSE", "CASH", "CAPITAL"}
)


@dataclass(frozen=True)
class _SummaryRow:
    segment_label: str
    classification: str
    metrics: dict[str, int | None]


def _check_unknown_columns(header: Sequence[str], *, allow_extra_columns: bool) -> None:
    if allow_extra_columns:
        return
    for raw in header:
        if not raw.strip():
            continue
        if normalize_header(raw) not in _KNOWN_HEADER_CANONICALS:
            raise PortfolioError("UNSUPPORTED_SCHEMA", "unexpected statement column")


def _require_metric_column(layout: HeaderLayout) -> None:
    if not any(layout.columns.get(name) for name in METRIC_NAMES):
        raise PortfolioError(
            "UNSUPPORTED_SCHEMA", "required statement column is missing"
        )


def _parse_metrics(row: Sequence[str], layout: HeaderLayout) -> dict[str, int | None]:
    metrics: dict[str, int | None] = {}
    for name in METRIC_NAMES:
        if not layout.columns.get(name):
            metrics[name] = None
            continue
        raw = extract_field_value(row, layout, name)
        if name in SIGNED_METRICS:
            metrics[name] = parse_signed_paise_exact(raw)
        else:
            metrics[name] = parse_paise_exact(raw)
    return metrics


def _classify_segment(segment_label: str) -> str:
    if not segment_label:
        raise PortfolioError("UNSUPPORTED_SCHEMA", "segment label is required")
    if tokenize_label(segment_label) in _EQUITY_SEGMENT_TOKENS:
        return EQUITY_SUMMARY_CLASSIFICATION
    return EXTERNAL_CLASSIFICATION


def _parse_summary_row(row: Sequence[str], layout: HeaderLayout) -> _SummaryRow:
    raw_segment = sanitize_text(extract_field_value(row, layout, "segment"))
    label = raw_segment.upper()
    return _SummaryRow(
        segment_label=label,
        classification=_classify_segment(label),
        metrics=_parse_metrics(row, layout),
    )


def _parse_rows(
    rows: Sequence[Sequence[str]], header_index: int, layout: HeaderLayout
) -> list[_SummaryRow]:
    parsed: list[_SummaryRow] = []
    for row in rows[header_index + 1 :]:
        if not any(cell.strip() for cell in row):
            continue
        parsed.append(_parse_summary_row(row, layout))
    if not parsed:
        raise PortfolioError("MALFORMED_RESPONSE", "P&L summary has no data rows")
    return parsed


def _find_and_parse_sheet(
    rows: Sequence[Sequence[str]], *, allow_extra_columns: bool
) -> tuple[list[_SummaryRow], dict[str, object]]:
    header_index, layout = find_header_row(rows, PNL_HEADER_FIELDS)
    _require_metric_column(layout)
    _check_unknown_columns(rows[header_index], allow_extra_columns=allow_extra_columns)
    validate_row_widths(rows, header_index)
    summary = summarize_header_rows(rows[:header_index])
    return _parse_rows(rows, header_index, layout), summary


def _locate_summary(
    sheets: Sequence[tuple[str, list[list[str]]]], *, allow_extra_columns: bool
) -> tuple[list[_SummaryRow], dict[str, object]]:
    first_error: PortfolioError | None = None
    for _name, sheet_rows in sheets:
        try:
            return _find_and_parse_sheet(
                sheet_rows, allow_extra_columns=allow_extra_columns
            )
        except PortfolioError as exc:
            if exc.code in {"UNSUPPORTED_SCHEMA", "MALFORMED_RESPONSE"}:
                if first_error is None:
                    first_error = exc
                continue
            raise
    if first_error is not None:
        raise first_error
    raise PortfolioError("UNSUPPORTED_SCHEMA", "statement table header not found")


def _row_output(row: _SummaryRow) -> dict[str, object]:
    return {
        "segment_label": row.segment_label,
        "classification": row.classification,
        "allocation": None,
        "ownership_confirmation_required": False,
        "summary_only": True,
        "is_fill": False,
        **row.metrics,
    }


def parse_pnl_statement(
    payload: bytes, *, source_format: str, allow_extra_columns: bool = False
) -> dict[str, Any]:
    """Parse one Angel One P&L summary statement from bytes."""
    if source_format not in {"xlsx", "csv"}:
        raise PortfolioError(
            "UNSUPPORTED_SCHEMA", "unsupported statement source format"
        )
    digest = sha256_hex(payload)
    receipt = f"{RECEIPT_PREFIX}{digest}"
    sheets = read_statement_sheets(payload, source_format)
    parsed, header_summary = _locate_summary(
        sheets, allow_extra_columns=allow_extra_columns
    )
    segment_rows = [_row_output(row) for row in parsed]
    equity_count = sum(
        1
        for row in segment_rows
        if row["classification"] == EQUITY_SUMMARY_CLASSIFICATION
    )
    external_count = len(segment_rows) - equity_count
    summary: dict[str, object] = {
        **header_summary,
        "row_count": len(segment_rows),
        "equity_segment_count": equity_count,
        "external_segment_count": external_count,
        "limitations": [
            "SUMMARY_ONLY_NOT_FILLS",
            "EQUITY_SUMMARY_UNATTRIBUTED",
            "NON_EQUITY_SEGMENTS_AUTO_CLASSIFIED_EXTERNAL",
            "MISSING_METRIC_COLUMN_IS_NULL_NOT_ZERO",
        ],
    }
    return {
        "schema": PNL_SUMMARY_SCHEMA,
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
        "segment_rows": segment_rows,
        "equity_segment_count": equity_count,
        "external_segment_count": external_count,
    }


def load_pnl_statement(
    path: Path, *, fmt: str | None = None, allow_extra_columns: bool = False
) -> dict[str, Any]:
    """Read and parse one local Angel One P&L summary statement."""
    payload, source_format = read_statement_input(path, fmt=fmt)
    return parse_pnl_statement(
        payload, source_format=source_format, allow_extra_columns=allow_extra_columns
    )


def write_pnl_report(report: Mapping[str, Any], output_dir: Path) -> Path:
    """Write one immutable private P&L report into output_dir."""
    raw_source = report.get("source")
    if not isinstance(raw_source, Mapping):
        raise PortfolioError("MALFORMED_RESPONSE", "P&L report source is invalid")
    source = cast("Mapping[str, object]", raw_source)
    sha256 = source.get("sha256")
    if not isinstance(sha256, str):
        raise PortfolioError("MALFORMED_RESPONSE", "P&L report digest is invalid")
    filename = f"pnl-summary-{sha256[:16]}.json"
    path, _created = write_immutable_receipt(report, output_dir, filename)
    return path


def _build_parser() -> argparse.ArgumentParser:
    parser = StatementArgumentParser(
        prog="angel-one-pnl-statement",
        description="Parse an offline Angel One P&L summary into JSON.",
    )
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--format", choices=("xlsx", "csv"), default=None)
    parser.add_argument("--allow-extra-columns", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=None)
    return parser


def _run(args: argparse.Namespace) -> int:
    report = load_pnl_statement(
        args.input, fmt=args.format, allow_extra_columns=args.allow_extra_columns
    )
    if args.output_dir is not None:
        write_pnl_report(report, args.output_dir)
        return 0
    sys.stdout.write(canonical_json(report))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    def action() -> int:
        return _run(_build_parser().parse_args(argv))

    return execute_cli(action)


__all__ = [
    "EQUITY_SUMMARY_CLASSIFICATION",
    "METRIC_NAMES",
    "PNL_HEADER_FIELDS",
    "PNL_SUMMARY_SCHEMA",
    "RECEIPT_PREFIX",
    "load_pnl_statement",
    "main",
    "parse_pnl_statement",
    "write_pnl_report",
]
