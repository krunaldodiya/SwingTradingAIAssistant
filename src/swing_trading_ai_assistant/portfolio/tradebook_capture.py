"""Safe read-only after-close TradeBook capture with session binding.

This module never modifies the broker adapter or its allowlisted URLs: it only
calls the caller-supplied client's ``trades()`` read method, binds every row's
IST timestamp to the expected session inside the strict after-close window,
classifies non-equity rows as automatic ``EXTERNAL``, and persists an
idempotent private ``0600`` receipt through ``storage.atomic_write``.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final, cast

from .errors import PortfolioError
from .payloads import section_records
from .records import Section, TradeRecord, TradesSnapshot
from .statement_common import (
    EQUITY_CASH_DELIVERY_CLASSIFICATION,
    EXTERNAL_CLASSIFICATION,
    IST_TZ,
    UNATTRIBUTED_EQUITY_ATTRIBUTION,
    StatementArgumentParser,
    canonical_json,
    canonical_sha256,
    execute_cli,
    is_non_equity_external,
    parse_iso_aware_datetime,
    parse_iso_date_strict,
    read_json_object,
    to_ist,
    validate_account_label,
    write_immutable_receipt,
)
from .storage import validate_storage_root

TRADEBOOK_CAPTURE_SCHEMA: Final = "tradebook-close-capture@v1"
AFTER_CLOSE_WINDOW: Final = "AFTER_CLOSE_IST_1530_2359"
CAPTURE_DIRNAME: Final = "tradebook-close-captures"
_WINDOW_START: Final = time(15, 30)
_WINDOW_END: Final = time(23, 59, 59)
_SESSION_BIND_ERROR: Final = "captured trade book does not bind expected session"
_WINDOW_ERROR: Final = "capture is outside the after-close session window"
_WEEKEND_ERROR: Final = "expected session must be a weekday"


def parse_expected_session(value: str) -> date:
    """Parse a CLI session argument as a strict YYYY-MM-DD date."""
    try:
        return parse_iso_date_strict(value)
    except PortfolioError as exc:
        raise PortfolioError(
            "INVALID_ARGUMENT", "expected session must be YYYY-MM-DD"
        ) from exc


def _validate_expected_session(expected_session: date) -> None:
    if expected_session.weekday() >= 5:
        raise PortfolioError("INVALID_ARGUMENT", _WEEKEND_ERROR)


def _validate_clock_value(value: object) -> datetime:
    if not isinstance(value, datetime):
        raise PortfolioError(
            "INVALID_ARGUMENT", "clock must return a timezone-aware datetime"
        )
    if value.tzinfo is None or value.utcoffset() is None:
        raise PortfolioError(
            "INVALID_ARGUMENT", "clock must return a timezone-aware datetime"
        )
    return value


def _validate_window(*, expected_session: date, clock: Callable[[], datetime]) -> None:
    _validate_expected_session(expected_session)
    now = _validate_clock_value(clock())
    now_ist = now.astimezone(IST_TZ)
    if (
        now_ist.date() != expected_session
        or now_ist.time() < _WINDOW_START
        or now_ist.time() >= _WINDOW_END
    ):
        raise PortfolioError("INVALID_ARGUMENT", _WINDOW_ERROR)


def _validate_snapshot(snapshot: object) -> TradesSnapshot:
    if not isinstance(snapshot, TradesSnapshot):
        raise PortfolioError("MALFORMED_RESPONSE", "trade snapshot is invalid")
    for row in cast("tuple[object, ...]", snapshot.rows):
        if not isinstance(row, TradeRecord):
            raise PortfolioError("MALFORMED_RESPONSE", "trade snapshot is invalid")
    return snapshot


def _row_binds_session(row: TradeRecord, expected_session: date) -> bool:
    if not isinstance(row.reported_at, str) or not row.reported_at:
        return False
    try:
        parsed = parse_iso_aware_datetime(row.reported_at)
    except PortfolioError:
        return False
    return to_ist(parsed).date() == expected_session


def _row_classification(row: TradeRecord) -> dict[str, object]:
    external = is_non_equity_external(row.exchange, row.product_type)
    return {
        "trade_id": row.trade_id,
        "order_id": row.order_id,
        "classification": (
            EXTERNAL_CLASSIFICATION if external else EQUITY_CASH_DELIVERY_CLASSIFICATION
        ),
        "attribution": None if external else UNATTRIBUTED_EQUITY_ATTRIBUTION,
        "allocation": None,
        "ownership_confirmation_required": False,
        "managed_by": EXTERNAL_CLASSIFICATION if external else None,
    }


def build_tradebook_capture_receipt(
    *,
    snapshot: TradesSnapshot,
    expected_session: date,
    account_label: str | None = None,
) -> dict[str, Any]:
    """Build the deterministic after-close capture receipt without wall-clock."""
    _validate_expected_session(expected_session)
    validated_label = (
        validate_account_label(account_label) if account_label is not None else None
    )
    valid_snapshot = _validate_snapshot(snapshot)
    if any(
        not _row_binds_session(row, expected_session) for row in valid_snapshot.rows
    ):
        raise PortfolioError("MALFORMED_RESPONSE", _SESSION_BIND_ERROR)
    rows = section_records(Section.TRADES, valid_snapshot)
    row_classifications = [_row_classification(row) for row in valid_snapshot.rows]
    semantic_sha256 = canonical_sha256(
        {
            "expected_session": expected_session.isoformat(),
            "rows": rows,
            "row_classifications": row_classifications,
        }
    )
    external_count = sum(
        1
        for item in row_classifications
        if item["classification"] == EXTERNAL_CLASSIFICATION
    )
    return {
        "schema": TRADEBOOK_CAPTURE_SCHEMA,
        "expected_session": expected_session.isoformat(),
        "window": AFTER_CLOSE_WINDOW,
        "account_label": validated_label,
        "rows": rows,
        "row_classifications": row_classifications,
        "row_count": len(rows),
        "external_row_count": external_count,
        "semantic_sha256": semantic_sha256,
        "requires_human_confirmation": True,
        "ledger_mutated": False,
        "auto_ledger_write_supported": False,
        "equity_allocation_assigned": False,
        "broker_read_only": True,
    }


def _fetch_trades(client: Any) -> TradesSnapshot:
    try:
        snapshot = client.trades()
    except PortfolioError:
        raise
    except Exception as exc:
        raise PortfolioError(
            "PROVIDER_UNAVAILABLE", "trade book is unavailable"
        ) from exc
    return _validate_snapshot(snapshot)


def capture_after_close_tradebook(
    *,
    client: Any,
    storage_root: Path,
    expected_session: date,
    clock: Callable[[], datetime],
    account_label: str | None = None,
) -> dict[str, Any]:
    """Capture one after-close read-only trade book into a private receipt."""
    _validate_window(expected_session=expected_session, clock=clock)
    root = validate_storage_root(storage_root)
    validated_label = (
        validate_account_label(account_label) if account_label is not None else None
    )
    snapshot = _fetch_trades(client)
    receipt = build_tradebook_capture_receipt(
        snapshot=snapshot,
        expected_session=expected_session,
        account_label=validated_label,
    )
    semantic_sha256 = cast("str", receipt["semantic_sha256"])
    filename = (
        f"tradebook-close-{expected_session.isoformat()}-{semantic_sha256[:16]}.json"
    )
    write_immutable_receipt(
        receipt,
        root / CAPTURE_DIRNAME,
        filename,
        conflict_code="IO_ERROR",
        conflict_message="conflicting capture receipt",
    )
    return receipt


def _document_rows(doc: Mapping[str, object]) -> list[object]:
    for key in ("rows", "records"):
        if key in doc:
            value = doc[key]
            if not isinstance(value, list):
                raise PortfolioError(
                    "MALFORMED_RESPONSE", "records document is invalid"
                )
            return list(cast("list[object]", value))
    for key in ("tradebook_snapshot", "section_body"):
        if key in doc:
            nested = doc[key]
            if not isinstance(nested, Mapping):
                raise PortfolioError(
                    "MALFORMED_RESPONSE", "records document is invalid"
                )
            return _document_rows(cast("Mapping[str, object]", nested))
    raise PortfolioError("MALFORMED_RESPONSE", "records document is invalid")


def _json_decimal(value: object, message: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PortfolioError("MALFORMED_RESPONSE", message)
    if isinstance(value, float) and not math.isfinite(value):
        raise PortfolioError("MALFORMED_RESPONSE", message)
    try:
        parsed = Decimal(str(value))
    except InvalidOperation as exc:
        raise PortfolioError("MALFORMED_RESPONSE", message) from exc
    if not parsed.is_finite():
        raise PortfolioError("MALFORMED_RESPONSE", message)
    return parsed


def _optional_text(value: object, message: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise PortfolioError("MALFORMED_RESPONSE", message)
    return value


def _required_text(value: object, message: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise PortfolioError("MALFORMED_RESPONSE", message)
    return value


def _trade_record_from_row(raw: object) -> TradeRecord:
    message = "trade record field is invalid"
    row = cast("Mapping[str, object]", raw) if isinstance(raw, Mapping) else None
    if row is None:
        raise PortfolioError("MALFORMED_RESPONSE", message)
    quantity = _json_decimal(row.get("quantity"), message)
    price = _json_decimal(row.get("price"), message)
    raw_trade_value = row.get("trade_value")
    trade_value = (
        _json_decimal(raw_trade_value, message)
        if raw_trade_value is not None
        else quantity * price
    )
    return TradeRecord(
        trade_id=_required_text(row.get("trade_id"), message),
        order_id=_required_text(row.get("order_id"), message),
        symbol=_required_text(row.get("symbol"), message),
        exchange=_required_text(row.get("exchange"), message),
        symbol_token=_optional_text(row.get("symbol_token"), message),
        side=_required_text(row.get("side"), message),
        product_type=_required_text(row.get("product_type"), message),
        quantity=quantity,
        price=price,
        trade_value=trade_value,
        reported_at=_optional_text(row.get("reported_at"), message),
    )


def build_receipt_from_records_document(
    doc: Mapping[str, object], *, expected_session: date
) -> dict[str, Any]:
    """Convert an offline records JSON document into a capture receipt."""
    rows = [_trade_record_from_row(raw) for raw in _document_rows(doc)]
    snapshot = TradesSnapshot(
        rows=tuple(rows),
        limitations=(),
        retrieved_at=datetime(2000, 1, 1, tzinfo=UTC).isoformat(),
    )
    return build_tradebook_capture_receipt(
        snapshot=snapshot, expected_session=expected_session
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = StatementArgumentParser(
        prog="tradebook-capture",
        description="Build an offline after-close trade-book capture receipt.",
    )
    parser.add_argument("--expected-session", required=True)
    parser.add_argument("--from-records-json", type=Path, required=True)
    return parser


def _run(args: argparse.Namespace) -> int:
    expected_session = parse_expected_session(args.expected_session)
    doc = read_json_object(args.from_records_json)
    receipt = build_receipt_from_records_document(
        doc, expected_session=expected_session
    )
    sys.stdout.write(canonical_json(receipt))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    def action() -> int:
        return _run(_build_parser().parse_args(argv))

    return execute_cli(action)


__all__ = [
    "AFTER_CLOSE_WINDOW",
    "CAPTURE_DIRNAME",
    "TRADEBOOK_CAPTURE_SCHEMA",
    "build_receipt_from_records_document",
    "build_tradebook_capture_receipt",
    "capture_after_close_tradebook",
    "main",
    "parse_expected_session",
]


if __name__ == "__main__":
    raise SystemExit(main())
