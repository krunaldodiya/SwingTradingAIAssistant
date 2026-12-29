"""Safe read-only auto-reconcile helper for Rotation-4 broker-evidenced fills.

The helper is dry-run by default.  ``--apply`` is required before it delegates
to the existing rotation4 readiness reconciliation functions and writes the
local private ledger.  It never places, modifies or cancels broker orders, and
it never fetches live data unless ``--live-read-only`` is explicitly passed.

For ``--live-read-only --attribution strategy``, dated ``--funds-evidence``
(or ``--owner-attestation``) is required and bound through the existing
readiness funds-evidence helpers before reconciliation; the CLI fails closed
with ``FUNDS_EVIDENCE_REQUIRED`` when absent.

Offline snapshots use a small owner-only (0600) JSON envelope
(``rotation4-auto-reconcile-snapshot@v1``) containing account id, observed
timestamp, optional funds evidence, and holdings/orders/trades sections (plus
optional positions/gtts).  Raw Angel One field aliases such as
``fillid``/``fillprice``/``fillsize``/``filltime`` and ``uniqueorderid`` are
accepted and normalized to the existing readiness snapshot rows.

Partial fills for one order are grouped so tariff charges are computed once
per executed order.  Every planned fee/cash row is explicitly labelled
``ESTIMATED_TARIFF_NOT_CONTRACT_NOTE`` with the frozen tariff version; it is an
estimate, not contract-note settlement truth.

The sell delivery DP/GST debit is assigned once per ``(session, ISIN)`` to the
first sell order actually reconciled.  Retries detect and reuse that order's
recorded DP assignment and per-fill fee/net-cash allocation from the ledger's
recorded net cash and tariff breakdown, while distinct orders reconciled later
(or out of chronological order) never leave all sell orders uncharged.

Order aliases are resolved through the shared Angel One alias helpers before
quantity derivation or price validation, so equivalent spellings agree and
conflicting populated aliases fail closed.  Angel One's supported read-only
order book exposes only the current order row and has no trustworthy price
revision history (Plan 85).  Limit fills are therefore checked against the
current limit only; explicit amendment evidence (modify status/text, linked
parent order, fill timestamps later than the order update, or fills straddling
the current limit) fails closed with ``ORDER_REVISION_UNVERIFIED`` instead of
assuming an earlier revision.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, NoReturn, cast
from zoneinfo import ZoneInfo

import delivery_costs
import rotation4_readiness as readiness

from swing_trading_ai_assistant.portfolio.angel_one import (
    ResolvedTradeAliases,
    resolve_order_aliases,
    resolve_order_quantities,
    resolve_order_timestamp_alias,
    resolve_trade_aliases,
    resolve_trade_timestamp_alias,
)

IST = ZoneInfo("Asia/Kolkata")
SNAPSHOT_SCHEMA = "rotation4-auto-reconcile-snapshot@v1"
PLAN_SCHEMA = "rotation4-auto-reconcile-plan@v1"
ESTIMATE_LABEL = "ESTIMATED_TARIFF_NOT_CONTRACT_NOTE"
TARIFF_VERSION = delivery_costs.TARIFF
SUPPORTED_EXCHANGES = frozenset({"NSE"})
SUPPORTED_PRODUCT_TYPES = frozenset({"DELIVERY", "CNC"})
FULL_FILL_ORDER_STATUSES = frozenset({"COMPLETE", "TRADED", "FILLED"})
CHARGE_COMPONENT_ORDER = (
    "brokerage",
    "exchange",
    "ipft",
    "sebi",
    "demat",
    "gst",
    "stt",
    "stamp",
)
MAX_JSON_BYTES = 2_000_000
MAX_ROWS = 5_000
_APPLIED_STATUSES = frozenset({"RECONCILED_FILL_APPLIED", "EXTERNAL_ACTIVITY_APPLIED"})
_ORDER_SECTION_KEYS = frozenset(
    {"status", "rows", "limitation", "limitations", "pagination_complete"}
)
_SNAPSHOT_KEYS = frozenset(
    {
        "schema",
        "account_id",
        "observed_at",
        "returned_account_ids",
        "funds",
        "sections",
    }
)
_REQUIRED_SECTIONS = frozenset({"holdings", "orders", "trades"})
_OPTIONAL_SECTIONS = frozenset({"positions", "gtts"})


def _raise(code: str, message: str) -> NoReturn:
    raise readiness.ReadinessError(code, message)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value: str) -> Any:
    raise ValueError(f"non-finite JSON constant: {value}")


def _bounded_int(value: str) -> int:
    digits = value[1:] if value.startswith("-") else value
    if len(digits) > 18:
        raise ValueError("integer too large")
    return int(value)


def _read_private_json(path: Path, *, label: str, error_code: str) -> object:
    """Read an owner-only regular JSON file with duplicate/non-finite rejection."""
    input_path = Path(path)
    try:
        _, _, raw = readiness._read_private_json_input(input_path, label)
    except readiness.ReadinessError as exc:
        raise readiness.ReadinessError(
            error_code, f"{label} file is missing or unsafe"
        ) from exc
    if not isinstance(raw, (bytes, bytearray)) or not 0 < len(raw) <= MAX_JSON_BYTES:
        _raise(error_code, f"{label} file is invalid")
    try:
        decoded = bytes(raw).decode("utf-8")
        parsed = json.loads(
            decoded,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
            parse_int=_bounded_int,
        )
    except (
        UnicodeDecodeError,
        ValueError,
        RecursionError,
        json.JSONDecodeError,
    ) as exc:
        raise readiness.ReadinessError(error_code, f"{label} JSON is invalid") from exc
    return parsed


def _strict_text(value: object, field: str, *, max_len: int = 128) -> str:
    if type(value) is not str:
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} must be a string")
    text = value.strip()
    if not text or len(text) > max_len or text != value:
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid")
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid")
    return text


def _identifier(value: object, field: str, *, max_len: int = 128) -> str:
    if isinstance(value, bool) or value is None:
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid")
    text = str(value).strip()
    if not text or len(text) > max_len or text != str(value):
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid")
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid")
    return text


def _optional_identifier(value: object, field: str) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return _identifier(value, field)


def _symbol(value: object, field: str = "symbol") -> str:
    text = _strict_text(value, field, max_len=64).upper().removesuffix("-EQ")
    if not text or not all(char.isascii() for char in text):
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid")
    return text


def _exchange(value: object) -> str:
    text = _strict_text(value, "exchange", max_len=16).upper()
    if not text:
        _raise("SNAPSHOT_SCHEMA_INVALID", "exchange is invalid")
    return text


def _side(value: object) -> str:
    text = _strict_text(value, "side", max_len=16).upper()
    if text not in {"BUY", "SELL"}:
        _raise("UNSUPPORTED_SIDE", "side must be BUY or SELL")
    return text


def _product_type(value: object) -> str:
    return _strict_text(value, "product_type", max_len=32).upper()


def _integer(value: object, field: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or value is None:
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid")
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise readiness.ReadinessError(
            "SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid"
        ) from exc
    if not number.is_finite() or number != number.to_integral_value():
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid")
    parsed = int(number)
    if parsed < minimum:
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is below bound")
    return parsed


def _optional_integer(value: object, field: str, *, minimum: int = 0) -> int | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return _integer(value, field, minimum=minimum)


def _paise_from_raw(
    value: object,
    field: str,
    *,
    positive: bool = False,
    zero_as_none: bool = False,
) -> int | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if zero_as_none:
            return None
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is required")
    if isinstance(value, bool):
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid")
    text = str(value).strip()
    if zero_as_none and text in {"0", "0.0", "0.00"}:
        return None
    try:
        amount = Decimal(text)
    except (InvalidOperation, ValueError) as exc:
        raise readiness.ReadinessError(
            "SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid"
        ) from exc
    if not amount.is_finite():
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid")
    paise = amount * Decimal(100)
    if paise != paise.to_integral_value():
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} has fractional paise")
    parsed = int(paise)
    if parsed < 0 or (positive and parsed <= 0):
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is out of range")
    return parsed


def _parse_timestamp(  # noqa: C901
    value: object, field: str
) -> tuple[str, date | time | datetime]:
    if type(value) is not str or not value or value != value.strip():
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid")
    if len(value) == 10:
        try:
            return "date", date.fromisoformat(value)
        except ValueError:
            pass
    if value.endswith("Z") or "T" in value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            parsed = None
        if parsed is not None:
            if parsed.utcoffset() is None:
                _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} must include timezone")
            return "datetime", parsed
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M:%S.%f"):
        try:
            return "datetime", datetime.strptime(value, fmt).replace(tzinfo=IST)
        except ValueError:
            pass
    if any(char == " " for char in value):
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid")
    try:
        return "time", time.fromisoformat(value)
    except ValueError as exc:
        raise readiness.ReadinessError(
            "SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid"
        ) from exc


def _iso_timestamp(value: object, field: str, *, allow_time: bool = False) -> str:
    kind, parsed = _parse_timestamp(value, field)
    if kind == "date":
        return cast(date, parsed).isoformat()
    if kind == "datetime":
        return cast(datetime, parsed).isoformat()
    if not allow_time:
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} must include date")
    return cast(time, parsed).isoformat()


def _aware_datetime(value: object, field: str = "observed_at") -> datetime:
    if type(value) is not str or not value or value != value.strip():
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise readiness.ReadinessError(
            "SNAPSHOT_SCHEMA_INVALID", f"{field} is invalid"
        ) from exc
    if parsed.utcoffset() is None:
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{field} must include timezone")
    return parsed


def _as_isin(value: object, field: str = "isin") -> str:
    if type(value) is not str:
        _raise("ISIN_INVALID", f"{field} is invalid")
    text = value.strip().upper()
    if not readiness.valid_isin(text):
        _raise("ISIN_INVALID", f"{field} is invalid")
    return text


def _optional_order_message(row: Mapping[str, object]) -> str | None:
    selected: str | None = None
    found = False
    for key in ("status_message", "text"):
        if key not in row:
            continue
        value = row[key]
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        text = str(value)
        if found and text != selected:
            _raise("SNAPSHOT_SCHEMA_INVALID", "status message aliases conflict")
        selected = text
        found = True
    return selected


def _snapshot_average_paise(value: Any) -> int | Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return value
    return int(value)


def _normalize_order_row(row: object) -> dict[str, Any]:
    if not isinstance(row, Mapping):
        _raise("SNAPSHOT_SCHEMA_INVALID", "order row must be an object")
    try:
        aliases = resolve_order_aliases(row, default_price_paise=0)
        order_timestamp = resolve_order_timestamp_alias(row, prefer_reported=True)
    except ValueError:
        _raise("SNAPSHOT_SCHEMA_INVALID", "order fields are invalid")
    order_id = _identifier(aliases.order_id, "order_id")
    trade_order_id = _optional_identifier(aliases.trade_order_id, "trade_order_id")
    status = aliases.status
    order_type = aliases.order_type
    quantity = int(aliases.quantity)
    try:
        resolved_filled, resolved_pending = resolve_order_quantities(
            status=status,
            quantity=aliases.quantity,
            filled_quantity=aliases.filled_quantity,
            pending_quantity=aliases.pending_quantity,
        )
    except ValueError:
        _raise("SNAPSHOT_SCHEMA_INVALID", "order quantities are invalid")
    if aliases.price_paise is None:
        _raise("SNAPSHOT_SCHEMA_INVALID", "price is invalid")
    price_paise = aliases.price_paise
    trigger = aliases.trigger_price_paise
    average = _snapshot_average_paise(aliases.average_fill_price_paise)
    reported_at = _iso_timestamp(order_timestamp, "order reported_at")
    return {
        "order_id": order_id,
        "exchange_order_id": _optional_identifier(
            aliases.exchange_order_id, "exchange_order_id"
        ),
        "parent_order_id": _optional_identifier(
            aliases.parent_order_id, "parent_order_id"
        ),
        "trade_order_id": trade_order_id,
        "symbol": _symbol(aliases.symbol),
        "exchange": _exchange(row.get("exchange")),
        "symbol_token": _optional_identifier(aliases.symbol_token, "symbol_token"),
        "side": _side(aliases.side),
        "order_type": order_type,
        "product_type": _product_type(aliases.product_type),
        "variety": (
            None
            if row.get("variety") is None
            else _strict_text(row.get("variety"), "variety", max_len=32).upper()
        ),
        "status": status,
        "status_message": _optional_order_message(row),
        "quantity": quantity,
        "filled_quantity": int(resolved_filled),
        "pending_quantity": int(resolved_pending),
        "price_paise": price_paise,
        "trigger_price_paise": trigger,
        "average_fill_price_paise": average,
        "validity": (
            None
            if row.get("validity") is None
            else _strict_text(row.get("validity"), "validity", max_len=32).upper()
        ),
        "reported_at": reported_at,
    }


def _normalize_holding_row(row: object) -> dict[str, Any]:
    if not isinstance(row, Mapping):
        _raise("SNAPSHOT_SCHEMA_INVALID", "holding row must be an object")
    raw_isin = row.get("isin")
    isin: str | None = None
    if raw_isin is not None and str(raw_isin).strip():
        isin = _as_isin(raw_isin, "holding isin")
    return {
        "symbol": _symbol(row.get("symbol", row.get("tradingsymbol"))),
        "isin": isin,
        "settled_shares": _integer(
            row.get("settled_shares", row.get("quantity")), "settled_shares"
        ),
        "unsettled_shares": _integer(
            row.get("unsettled_shares", row.get("t1quantity", 0)),
            "unsettled_shares",
        ),
    }


def _order_match_keys(order: Mapping[str, Any]) -> set[str]:
    keys = {str(order.get("order_id") or "")}
    if order.get("trade_order_id") is not None:
        keys.add(str(order["trade_order_id"]))
    return {key for key in keys if key}


def _normalize_trade_row(  # noqa: C901
    row: object,
    *,
    orders: Sequence[Mapping[str, Any]],
    observed_at: datetime,
) -> dict[str, Any]:
    if not isinstance(row, Mapping):
        _raise("SNAPSHOT_SCHEMA_INVALID", "trade row must be an object")
    try:
        aliases = resolve_trade_aliases(row)
    except ValueError:
        _raise("SNAPSHOT_SCHEMA_INVALID", "trade fields are invalid")
    matching_orders = [
        order for order in orders if aliases.order_id in _order_match_keys(order)
    ]
    if not matching_orders:
        _raise("SNAPSHOT_SCHEMA_INVALID", "trade order linkage is missing")
    session_date: date | None = None
    if len(matching_orders) == 1:
        order_reported = matching_orders[0].get("reported_at")
        if order_reported is not None:
            order_kind, order_parsed = _parse_timestamp(
                order_reported, "order reported_at"
            )
            if order_kind == "date":
                session_date = cast(date, order_parsed)
            elif order_kind == "datetime":
                session_date = cast(datetime, order_parsed).astimezone(IST).date()
    if session_date is None:
        session_date = observed_at.astimezone(IST).date()
    try:
        _raw_timestamp, timestamp = resolve_trade_timestamp_alias(
            row, session_date=session_date, prefer_reported=True
        )
    except ValueError:
        _raise("SNAPSHOT_SCHEMA_INVALID", "trade timestamp aliases conflict")
    if timestamp is None:
        _raise("SNAPSHOT_SCHEMA_INVALID", "trade reported_at is required")
    timestamp_kind, timestamp_value = timestamp
    if timestamp_kind == "time":
        combined = datetime.combine(
            session_date, cast(time, timestamp_value), tzinfo=IST
        )
        if combined > observed_at + timedelta(seconds=1):
            _raise("SNAPSHOT_TIME_FUTURE", "trade reported_at is in the future")
        reported_at = combined.isoformat()
    elif timestamp_kind == "date":
        timestamp_date = cast(date, timestamp_value)
        if timestamp_date != session_date:
            _raise(
                "SNAPSHOT_SCHEMA_INVALID",
                "trade timestamp date conflicts with order session",
            )
        reported_at = timestamp_date.isoformat()
    else:
        parsed_datetime = cast(datetime, timestamp_value)
        if parsed_datetime.astimezone(IST).date() != session_date:
            _raise(
                "SNAPSHOT_SCHEMA_INVALID",
                "trade timestamp date conflicts with order session",
            )
        if parsed_datetime > observed_at + timedelta(seconds=1):
            _raise("SNAPSHOT_TIME_FUTURE", "trade reported_at is in the future")
        reported_at = parsed_datetime.isoformat()
    return {
        "trade_id": _identifier(aliases.trade_id, "trade_id"),
        "order_id": _identifier(aliases.order_id, "order_id"),
        "symbol": _symbol(aliases.symbol),
        "exchange": _exchange(row.get("exchange")),
        "symbol_token": _optional_identifier(aliases.symbol_token, "symbol_token"),
        "side": _side(aliases.side),
        "product_type": _product_type(aliases.product_type),
        "quantity": int(aliases.quantity),
        "price_paise": aliases.price_paise,
        "trade_value_paise": aliases.trade_value_paise,
        "reported_at": reported_at,
    }


def _parse_section(
    name: str,
    value: object,
    normalizer: Any,
    *,
    required_statuses: frozenset[str] = frozenset({"OK", "CONFIRMED_EMPTY"}),
) -> readiness.SectionRead:
    if not isinstance(value, Mapping):
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{name} section must be an object")
    if not set(value).issubset(_ORDER_SECTION_KEYS):
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{name} section has unexpected keys")
    if "status" not in value or "rows" not in value:
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{name} section is incomplete")
    status = value.get("status")
    if status not in required_statuses:
        _raise("SNAPSHOT_INCOMPLETE", f"{name} section is not complete")
    limitations = value.get("limitations", [])
    if not isinstance(limitations, list) or any(
        type(item) is not str for item in limitations
    ):
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{name} limitations are invalid")
    if value.get("limitation") is not None or limitations:
        _raise("SNAPSHOT_INCOMPLETE", f"{name} section reports limitations")
    if value.get("pagination_complete", True) is not True:
        _raise("SNAPSHOT_INCOMPLETE", f"{name} section pagination is incomplete")
    rows = value.get("rows")
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        _raise("SNAPSHOT_SCHEMA_INVALID", f"{name} rows are invalid")
    if status == "CONFIRMED_EMPTY" and rows:
        _raise("SNAPSHOT_INCOMPLETE", f"{name} empty section has rows")
    normalized = tuple(normalizer(row) for row in rows)
    return readiness.SectionRead(
        status=status,
        rows=normalized,
        limitation=None,
        pagination_complete=True,
        limitations=(),
    )


def _raw_section_row(row: object) -> Mapping[str, Any]:
    if not isinstance(row, Mapping):
        _raise("SNAPSHOT_SCHEMA_INVALID", "section row must be an object")
    return dict(row)


def _funds_section(  # noqa: C901
    value: object, *, observed_at: datetime
) -> readiness.FundsSnapshot:
    if value is None:
        return readiness.FundsSnapshot(
            provider_status="OK", observed_at=observed_at.isoformat()
        )
    if not isinstance(value, Mapping):
        _raise("SNAPSHOT_SCHEMA_INVALID", "funds must be an object")
    allowed = {
        "provider_status",
        "available_paise",
        "net_paise",
        "utilised_payout_paise",
        "payout_status",
        "payout_resolved",
        "payout_reference",
        "unsettled_credit_paise",
        "blocked_paise",
        "reservation_paise",
        "borrowed_paise",
        "collateral_paise",
        "semantics",
        "observed_at",
        "statement_reference",
        "failure_code",
        "withdrawable_paise",
        "component_inclusion",
        "component_attested_paise",
        "rms_fields",
        "statement_date",
        "evidence_schema",
        "evidence_errors",
        "owner_attestation",
        "owner_attestation_reference",
        "owner_attestation_digest",
        "owner_attestation_reserve_bps",
        "owner_attestation_attested_at",
        "owner_attestation_gtt_confirmations",
        "owner_attestation_gtt_confirmations_digest",
    }
    if not set(value).issubset(allowed):
        _raise("SNAPSHOT_SCHEMA_INVALID", "funds has unexpected keys")
    observed_raw = value.get("observed_at", observed_at.isoformat())
    funds_observed = _aware_datetime(observed_raw, "funds observed_at").isoformat()
    semantics_raw = value.get("semantics")
    semantics: dict[str, bool] | None = None
    if semantics_raw is not None:
        if not isinstance(semantics_raw, Mapping) or any(
            type(item) is not bool for item in semantics_raw.values()
        ):
            _raise("SNAPSHOT_SCHEMA_INVALID", "funds semantics are invalid")
        semantics = {str(key): bool(item) for key, item in semantics_raw.items()}
    inclusion_raw = value.get("component_inclusion")
    inclusion: dict[str, str] | None = None
    if inclusion_raw is not None:
        if not isinstance(inclusion_raw, Mapping) or any(
            type(item) is not str for item in inclusion_raw.values()
        ):
            _raise("SNAPSHOT_SCHEMA_INVALID", "funds inclusion is invalid")
        inclusion = {str(key): str(item) for key, item in inclusion_raw.items()}
    attested_raw = value.get("component_attested_paise")
    attested: dict[str, int] | None = None
    if attested_raw is not None:
        if not isinstance(attested_raw, Mapping):
            _raise("SNAPSHOT_SCHEMA_INVALID", "funds attestation is invalid")
        attested = {
            str(key): _integer(item, "component_attested_paise")
            for key, item in attested_raw.items()
        }
    rms_raw = value.get("rms_fields")
    rms_fields: dict[str, tuple[str, int | None]] | None = None
    if rms_raw is not None:
        if not isinstance(rms_raw, Mapping):
            _raise("SNAPSHOT_SCHEMA_INVALID", "funds rms_fields are invalid")
        rms_fields = {}
        for key, entry in rms_raw.items():
            if (
                not isinstance(entry, (list, tuple))
                or len(entry) != 2
                or type(entry[0]) is not str
            ):
                _raise("SNAPSHOT_SCHEMA_INVALID", "funds rms field is invalid")
            amount = entry[1]
            if amount is not None:
                amount = _integer(amount, "rms field amount")
            rms_fields[str(key)] = (entry[0], amount)
    errors_raw = value.get("evidence_errors", [])
    if not isinstance(errors_raw, list) or any(
        type(item) is not str for item in errors_raw
    ):
        _raise("SNAPSHOT_SCHEMA_INVALID", "funds evidence errors are invalid")
    payout_status = _strict_text(
        value.get("payout_status", "NONE"), "payout_status", max_len=32
    ).upper()
    payout_resolved = value.get("payout_resolved", False)
    if type(payout_resolved) is not bool:
        _raise("SNAPSHOT_SCHEMA_INVALID", "payout_resolved must be a boolean")
    provider_status = _strict_text(
        value.get("provider_status", "OK"), "provider_status", max_len=32
    ).upper()
    failure_code = value.get("failure_code")
    if failure_code is not None and type(failure_code) is not str:
        _raise("SNAPSHOT_SCHEMA_INVALID", "failure_code is invalid")
    statement_date = value.get("statement_date")
    if statement_date is not None:
        if type(statement_date) is not str:
            _raise("SNAPSHOT_SCHEMA_INVALID", "statement_date is invalid")
        try:
            statement_date = date.fromisoformat(statement_date).isoformat()
        except ValueError as exc:
            raise readiness.ReadinessError(
                "SNAPSHOT_SCHEMA_INVALID", "statement_date is invalid"
            ) from exc
    evidence_schema = value.get("evidence_schema")
    if evidence_schema is not None and type(evidence_schema) is not str:
        _raise("SNAPSHOT_SCHEMA_INVALID", "evidence_schema is invalid")
    owner_attestation = value.get("owner_attestation", False)
    if type(owner_attestation) is not bool:
        _raise("SNAPSHOT_SCHEMA_INVALID", "owner_attestation must be a boolean")
    owner_reserve_bps = _optional_integer(
        value.get("owner_attestation_reserve_bps"), "owner_attestation_reserve_bps"
    )
    if owner_reserve_bps is not None and owner_reserve_bps > 9999:
        _raise("SNAPSHOT_SCHEMA_INVALID", "owner_attestation_reserve_bps is invalid")
    owner_confirmations_raw = value.get("owner_attestation_gtt_confirmations", [])
    if (
        not isinstance(owner_confirmations_raw, list)
        or len(owner_confirmations_raw) > 100
    ):
        _raise(
            "SNAPSHOT_SCHEMA_INVALID",
            "owner_attestation_gtt_confirmations is invalid",
        )
    owner_confirmations: list[tuple[str, str]] = []
    for item in owner_confirmations_raw:
        if (
            not isinstance(item, (list, tuple))
            or len(item) != 2
            or type(item[0]) is not str
            or type(item[1]) is not str
        ):
            _raise(
                "SNAPSHOT_SCHEMA_INVALID",
                "owner_attestation_gtt_confirmations is invalid",
            )
        owner_confirmations.append((item[0], item[1]))
    optional_fields = {
        "payout_reference": "payout_reference",
        "statement_reference": "statement_reference",
    }
    optional_owner_fields = {
        "owner_attestation_reference": "owner_attestation_reference",
        "owner_attestation_digest": "owner_attestation_digest",
        "owner_attestation_attested_at": "owner_attestation_attested_at",
        "owner_attestation_gtt_confirmations_digest": (
            "owner_attestation_gtt_confirmations_digest"
        ),
    }
    optional_fields.update(optional_owner_fields)
    strings: dict[str, str | None] = {}
    for key, field in optional_fields.items():
        raw = value.get(key)
        if raw is None:
            strings[field] = None
        else:
            strings[field] = _strict_text(raw, field, max_len=200)
    return readiness.FundsSnapshot(
        provider_status=provider_status,
        available_paise=_optional_integer(
            value.get("available_paise"), "available_paise"
        ),
        net_paise=_optional_integer(value.get("net_paise"), "net_paise"),
        utilised_payout_paise=_optional_integer(
            value.get("utilised_payout_paise"), "utilised_payout_paise"
        ),
        payout_status=payout_status,
        payout_resolved=payout_resolved,
        payout_reference=strings["payout_reference"],
        unsettled_credit_paise=_integer(
            value.get("unsettled_credit_paise", 0), "unsettled_credit_paise"
        ),
        blocked_paise=_integer(value.get("blocked_paise", 0), "blocked_paise"),
        reservation_paise=_integer(
            value.get("reservation_paise", 0), "reservation_paise"
        ),
        borrowed_paise=_integer(value.get("borrowed_paise", 0), "borrowed_paise"),
        collateral_paise=_integer(value.get("collateral_paise", 0), "collateral_paise"),
        semantics=semantics,
        observed_at=funds_observed,
        statement_reference=strings["statement_reference"],
        failure_code=failure_code,
        withdrawable_paise=_optional_integer(
            value.get("withdrawable_paise"), "withdrawable_paise"
        ),
        component_inclusion=inclusion,
        component_attested_paise=attested,
        rms_fields=rms_fields,
        statement_date=statement_date,
        evidence_schema=evidence_schema,
        evidence_errors=tuple(errors_raw),
        owner_attestation=owner_attestation,
        owner_attestation_reference=strings["owner_attestation_reference"],
        owner_attestation_digest=strings["owner_attestation_digest"],
        owner_attestation_reserve_bps=owner_reserve_bps,
        owner_attestation_attested_at=strings["owner_attestation_attested_at"],
        owner_attestation_gtt_confirmations=tuple(owner_confirmations),
        owner_attestation_gtt_confirmations_digest=strings[
            "owner_attestation_gtt_confirmations_digest"
        ],
    )


def snapshot_from_document(  # noqa: C901
    document: object,
) -> readiness.BrokerSnapshot:
    """Validate and normalize the offline snapshot JSON envelope."""
    if not isinstance(document, Mapping):
        _raise("SNAPSHOT_SCHEMA_INVALID", "snapshot must be an object")
    if not set(document).issubset(_SNAPSHOT_KEYS):
        _raise("SNAPSHOT_SCHEMA_INVALID", "snapshot has unexpected keys")
    if document.get("schema") != SNAPSHOT_SCHEMA:
        _raise("SNAPSHOT_SCHEMA_INVALID", "unsupported snapshot schema")
    account_id = _strict_text(document.get("account_id"), "account_id")
    observed_at = _aware_datetime(document.get("observed_at"))
    returned_raw = document.get("returned_account_ids", [])
    if not isinstance(returned_raw, list) or len(returned_raw) > 10:
        _raise("SNAPSHOT_SCHEMA_INVALID", "returned_account_ids is invalid")
    returned_account_ids = tuple(
        _strict_text(item, "returned account id") for item in returned_raw
    )
    sections = document.get("sections")
    if not isinstance(sections, Mapping):
        _raise("SNAPSHOT_SCHEMA_INVALID", "snapshot sections are required")
    if not set(sections).issubset(_REQUIRED_SECTIONS | _OPTIONAL_SECTIONS):
        _raise("SNAPSHOT_SCHEMA_INVALID", "snapshot has unexpected sections")
    if not set(sections) >= _REQUIRED_SECTIONS:
        _raise("SNAPSHOT_INCOMPLETE", "snapshot is missing required sections")
    holdings = _parse_section("holdings", sections["holdings"], _normalize_holding_row)
    orders = _parse_section("orders", sections["orders"], _normalize_order_row)
    trades = _parse_section(
        "trades",
        sections["trades"],
        lambda row: _normalize_trade_row(
            row, orders=orders.rows, observed_at=observed_at
        ),
    )
    empty = readiness.SectionRead(status="CONFIRMED_EMPTY")
    optional: dict[str, readiness.SectionRead] = {}
    for name in ("positions", "gtts"):
        if name not in sections:
            optional[name] = empty
            continue
        optional[name] = _parse_section(name, sections[name], _raw_section_row)
    return readiness.BrokerSnapshot(
        account_id=account_id,
        observed_at=observed_at,
        funds=_funds_section(document.get("funds"), observed_at=observed_at),
        holdings=holdings,
        positions=optional["positions"],
        orders=orders,
        trades=trades,
        gtts=optional["gtts"],
        returned_account_ids=returned_account_ids,
    )


def snapshot_to_document(snapshot: readiness.BrokerSnapshot) -> dict[str, Any]:
    """Serialize a readiness snapshot into the offline snapshot envelope."""

    def _section(section: readiness.SectionRead) -> dict[str, Any]:
        return {
            "status": section.status,
            "rows": [
                {
                    key: (format(value, "f") if isinstance(value, Decimal) else value)
                    for key, value in row.items()
                }
                for row in section.rows
            ],
            "limitation": section.limitation,
            "limitations": list(section.limitations),
            "pagination_complete": section.pagination_complete,
        }

    observed_at = (
        snapshot.observed_at.isoformat()
        if isinstance(snapshot.observed_at, datetime)
        else str(snapshot.observed_at)
    )
    funds = snapshot.funds
    funds_document: dict[str, Any] = {
        "provider_status": funds.provider_status,
        "available_paise": funds.available_paise,
        "net_paise": funds.net_paise,
        "utilised_payout_paise": funds.utilised_payout_paise,
        "payout_status": funds.payout_status,
        "payout_resolved": funds.payout_resolved,
        "payout_reference": funds.payout_reference,
        "unsettled_credit_paise": funds.unsettled_credit_paise,
        "blocked_paise": funds.blocked_paise,
        "reservation_paise": funds.reservation_paise,
        "borrowed_paise": funds.borrowed_paise,
        "collateral_paise": funds.collateral_paise,
        "semantics": (dict(funds.semantics) if funds.semantics is not None else None),
        "observed_at": funds.observed_at,
        "statement_reference": funds.statement_reference,
        "failure_code": funds.failure_code,
        "withdrawable_paise": funds.withdrawable_paise,
        "component_inclusion": (
            dict(funds.component_inclusion)
            if funds.component_inclusion is not None
            else None
        ),
        "component_attested_paise": (
            dict(funds.component_attested_paise)
            if funds.component_attested_paise is not None
            else None
        ),
        "rms_fields": (
            {key: [value[0], value[1]] for key, value in funds.rms_fields.items()}
            if funds.rms_fields is not None
            else None
        ),
        "statement_date": funds.statement_date,
        "evidence_schema": funds.evidence_schema,
        "evidence_errors": list(funds.evidence_errors),
        "owner_attestation": funds.owner_attestation,
        "owner_attestation_reference": funds.owner_attestation_reference,
        "owner_attestation_digest": funds.owner_attestation_digest,
        "owner_attestation_reserve_bps": funds.owner_attestation_reserve_bps,
        "owner_attestation_attested_at": funds.owner_attestation_attested_at,
        "owner_attestation_gtt_confirmations": [
            [rule_id, status]
            for rule_id, status in funds.owner_attestation_gtt_confirmations
        ],
        "owner_attestation_gtt_confirmations_digest": (
            funds.owner_attestation_gtt_confirmations_digest
        ),
    }
    return {
        "schema": SNAPSHOT_SCHEMA,
        "account_id": snapshot.account_id,
        "observed_at": observed_at,
        "returned_account_ids": list(snapshot.returned_account_ids),
        "funds": funds_document,
        "sections": {
            "holdings": _section(snapshot.holdings),
            "positions": _section(snapshot.positions),
            "orders": _section(snapshot.orders),
            "trades": _section(snapshot.trades),
            "gtts": _section(snapshot.gtts),
        },
    }


def load_snapshot_file(path: Path) -> readiness.BrokerSnapshot:
    document = _read_private_json(
        path, label="snapshot", error_code="SNAPSHOT_FILE_INVALID"
    )
    return snapshot_from_document(document)


def normalize_snapshot(snapshot: readiness.BrokerSnapshot) -> readiness.BrokerSnapshot:
    return snapshot_from_document(snapshot_to_document(snapshot))


def load_isin_map_file(path: Path) -> dict[str, str]:
    document = _read_private_json(path, label="ISIN map", error_code="ISIN_MAP_INVALID")
    return _normalize_isin_map(document)


def _normalize_isin_map(value: object) -> dict[str, str]:
    if not isinstance(value, Mapping):
        _raise("ISIN_MAP_INVALID", "ISIN map must be an object")
    result: dict[str, str] = {}
    for raw_symbol, raw_isin in value.items():
        if type(raw_symbol) is not str or not raw_symbol.strip():
            _raise("ISIN_MAP_INVALID", "ISIN map symbol is invalid")
        symbol = raw_symbol.strip().upper().removesuffix("-EQ")
        if symbol in result:
            _raise("ISIN_MAP_INVALID", "ISIN map has duplicate symbol")
        result[symbol] = _as_isin(raw_isin, "ISIN map value")
    return result


def _request_time(value: datetime | None) -> datetime:
    parsed = datetime.now(UTC) if value is None else value
    if not isinstance(parsed, datetime) or parsed.utcoffset() is None:
        _raise("INVALID_REQUEST_TIME", "request_time must be timezone-aware")
    return parsed


def _check_fresh_snapshot(
    snapshot: readiness.BrokerSnapshot, request_time: datetime
) -> None:
    observed_at = snapshot.observed_at
    if not isinstance(observed_at, datetime) or observed_at.utcoffset() is None:
        _raise("SNAPSHOT_INVALID", "snapshot observed_at is invalid")
    if observed_at > request_time + timedelta(seconds=1):
        _raise("SNAPSHOT_FUTURE", "snapshot observed_at is in the future")
    if observed_at.astimezone(IST).date() != request_time.astimezone(IST).date():
        _raise("SNAPSHOT_STALE", "snapshot is not from the request date")
    if any(item != snapshot.account_id for item in snapshot.returned_account_ids):
        _raise("SNAPSHOT_ACCOUNT_MISMATCH", "returned account mismatch")


def _session_for_trade(trade: Mapping[str, Any]) -> str:
    value = trade.get("reported_at")
    if type(value) is not str or not value:
        _raise("SNAPSHOT_INVALID", "trade reported_at is missing")
    kind, parsed = _parse_timestamp(value, "trade reported_at")
    if kind == "date":
        return cast(date, parsed).isoformat()
    if kind == "datetime":
        return cast(datetime, parsed).astimezone(IST).date().isoformat()
    _raise("SNAPSHOT_INVALID", "trade reported_at has no date")


def _resolve_selection(
    snapshot: readiness.BrokerSnapshot,
    *,
    trade_id: str | None,
    order_id: str | None,
) -> tuple[Mapping[str, Any], list[Mapping[str, Any]]]:
    if (trade_id is None) == (order_id is None):
        _raise("SELECTION_REQUIRED", "provide exactly one of trade_id or order_id")
    if trade_id is not None:
        trade_id_value = _strict_text(trade_id, "trade_id")
        matches = [
            row
            for row in snapshot.trades.rows
            if str(row.get("trade_id")) == trade_id_value
        ]
        if not matches:
            _raise("TRADE_NOT_FOUND", "trade_id not in snapshot trades")
        if len(matches) != 1:
            _raise("TRADE_AMBIGUOUS", "trade_id is not unique in snapshot")
        trade = matches[0]
        order_key = str(trade.get("order_id") or "")
        order_matches = [
            row for row in snapshot.orders.rows if order_key in _order_match_keys(row)
        ]
    else:
        order_id_value = _strict_text(order_id, "order_id")
        order_matches = [
            row
            for row in snapshot.orders.rows
            if order_id_value in _order_match_keys(row)
        ]
        if not order_matches:
            _raise("ORDER_NOT_FOUND", "order_id not in snapshot orders")
        if len(order_matches) != 1:
            _raise("ORDER_AMBIGUOUS", "order_id is not unique in snapshot orders")
    if not order_matches:
        _raise("ORDER_NOT_FOUND", "order_id not in snapshot orders")
    if len(order_matches) != 1:
        _raise("ORDER_AMBIGUOUS", "order_id is not unique in snapshot orders")
    order = order_matches[0]
    keys = _order_match_keys(order)
    fills = [
        row for row in snapshot.trades.rows if str(row.get("order_id") or "") in keys
    ]
    if not fills:
        _raise("TRADE_NOT_FOUND", "no snapshot trades match the order")
    fills.sort(key=lambda row: (str(row.get("reported_at")), str(row.get("trade_id"))))
    return order, fills


_AMENDMENT_STATUSES = frozenset(
    {
        "AMENDED",
        "AMENDMENT",
        "MODIFIED",
        "MODIFY_PENDING",
        "MODIFY_REQ_RECEIVED",
    }
)
_AMENDMENT_TEXT_TOKENS = frozenset(
    {
        "AMEND",
        "AMENDED",
        "AMENDMENT",
        "MODIFIED",
        "MODIFICATION",
        "MODIFY",
        "REVISED",
        "REVISION",
    }
)


def _fill_comparable_time(
    fill: Mapping[str, Any], order_time: datetime | None
) -> datetime | None:
    value = fill.get("reported_at")
    if value is None or (isinstance(value, str) and not value.strip()):
        value = fill.get("filltime")
    if type(value) is not str or not value.strip():
        return None
    try:
        kind, parsed = _parse_timestamp(value, "fill reported_at")
    except readiness.ReadinessError:
        return None
    if kind == "datetime":
        return cast(datetime, parsed)
    if kind == "time" and order_time is not None:
        return datetime.combine(
            order_time.astimezone(IST).date(),
            cast(time, parsed),
            tzinfo=IST,
        )
    return None


def _order_revision_evidence(  # noqa: C901
    order: Mapping[str, Any],
    status: str,
    fills: Sequence[Mapping[str, Any]],
) -> bool:
    """Return True when the input shows an order amendment/update ambiguity.

    The supported Angel One read-only order book exposes only the latest row
    (Plan 85): there is no trustworthy price-revision history. Explicit
    amendment statuses, amendment text, linked parent orders or fill times
    later than the recorded order update make the applicable revision
    unestablished, so reconciliation fails closed instead of guessing.
    """
    if status in _AMENDMENT_STATUSES:
        return True
    message = order.get("status_message")
    if message is None or (isinstance(message, str) and not message.strip()):
        message = order.get("text")
    if message is not None:
        tokens = set(re.findall(r"[A-Z0-9]+", str(message).upper()))
        if tokens & _AMENDMENT_TEXT_TOKENS:
            return True
    for key in ("parent_order_id", "parentorderid"):
        parent = order.get(key)
        if parent is not None and str(parent).strip():
            return True
    reported_raw = order.get("reported_at")
    if not (type(reported_raw) is str and reported_raw.strip()):
        for key in ("updatetime", "exchtime"):
            candidate = order.get(key)
            if type(candidate) is str and candidate.strip():
                reported_raw = candidate
                break
    if type(reported_raw) is str and reported_raw.strip():
        try:
            kind, order_parsed = _parse_timestamp(reported_raw, "order reported_at")
        except readiness.ReadinessError:
            kind, order_parsed = "invalid", None
        if kind == "datetime":
            order_time = cast(datetime, order_parsed)
            for fill in fills:
                fill_time = _fill_comparable_time(fill, order_time)
                if fill_time is not None and fill_time > order_time:
                    return True
    return False


def _validate_order_group(  # noqa: C901
    order: Mapping[str, Any],
    fills: Sequence[Mapping[str, Any]],
) -> None:
    exchange = _exchange(order.get("exchange"))
    if exchange not in SUPPORTED_EXCHANGES:
        _raise("UNSUPPORTED_EXCHANGE", "only NSE reconciliation is supported")
    if exchange != "NSE":
        _raise("UNSUPPORTED_EXCHANGE", "only NSE reconciliation is supported")
    side = _side(order.get("side"))
    product_type = _product_type(order.get("product_type"))
    if product_type not in SUPPORTED_PRODUCT_TYPES:
        _raise("UNSUPPORTED_PRODUCT", "only NSE delivery products are supported")
    try:
        aliases = resolve_order_aliases(order, default_price_paise=0)
        resolve_order_timestamp_alias(order, prefer_reported=True)
        resolved_fills: list[ResolvedTradeAliases] = []
        for fill in fills:
            resolved_fills.append(resolve_trade_aliases(fill))
            resolve_trade_timestamp_alias(fill, session_date=None, prefer_reported=True)
    except ValueError:
        _raise("SNAPSHOT_SCHEMA_INVALID", "order or fill fields are invalid")
    status = aliases.status
    if status == "UNKNOWN":
        _raise("ORDER_STATUS_UNKNOWN", "order status is unknown")
    if _order_revision_evidence(order, status, fills):
        _raise(
            "ORDER_REVISION_UNVERIFIED",
            "order amendment/revision cannot be established",
        )
    if status not in FULL_FILL_ORDER_STATUSES:
        _raise("ORDER_INCOMPLETE", "order is not complete/filled")
    order_type = aliases.order_type
    if order_type not in {"LIMIT", "MARKET"}:
        _raise("UNSUPPORTED_ORDER_TYPE", "only LIMIT and MARKET orders are supported")
    try:
        resolved_filled, resolved_pending = resolve_order_quantities(
            status=status,
            quantity=aliases.quantity,
            filled_quantity=aliases.filled_quantity,
            pending_quantity=aliases.pending_quantity,
        )
    except ValueError:
        _raise("ORDER_INCOMPLETE", "order quantities are invalid")
    quantity = int(aliases.quantity)
    filled_quantity = int(resolved_filled)
    pending_quantity = int(resolved_pending)
    if filled_quantity != quantity or pending_quantity != 0:
        _raise("ORDER_INCOMPLETE", "order is not fully filled")
    if sum(int(fill.quantity) for fill in resolved_fills) != filled_quantity:
        _raise("ORDER_FILL_MISMATCH", "fills do not sum to order filled quantity")
    symbol = _symbol(aliases.symbol)
    token = _optional_identifier(aliases.symbol_token, "symbol_token")
    if token is None:
        _raise("ORDER_MISMATCH", "order symbol_token is missing")
    order_keys = set(_order_match_keys(order))
    order_keys.add(aliases.order_id)
    if aliases.trade_order_id is not None:
        order_keys.add(aliases.trade_order_id)
    for fill, resolved_fill in zip(fills, resolved_fills, strict=True):
        if resolved_fill.order_id not in order_keys:
            _raise("ORDER_MISMATCH", "fill order linkage mismatch")
        if _exchange(fill.get("exchange")) != exchange:
            _raise("UNSUPPORTED_EXCHANGE", "fill exchange mismatch")
        if _side(resolved_fill.side) != side:
            _raise("ORDER_MISMATCH", "fill side mismatch")
        if _product_type(resolved_fill.product_type) != product_type:
            _raise("ORDER_MISMATCH", "fill product_type mismatch")
        if _symbol(resolved_fill.symbol) != symbol:
            _raise("ORDER_MISMATCH", "fill symbol mismatch")
        if _optional_identifier(resolved_fill.symbol_token, "symbol_token") != token:
            _raise("ORDER_MISMATCH", "fill symbol_token mismatch")
    if order_type == "LIMIT":
        limit = aliases.price_paise
        if limit is None or limit <= 0:
            _raise("ORDER_PRICE_MISSING", "limit order price is required")
        fill_prices = [fill.price_paise for fill in resolved_fills]
        violating = [
            fill_price
            for fill_price in fill_prices
            if (side == "BUY" and fill_price > limit)
            or (side == "SELL" and fill_price < limit)
        ]
        if violating:
            if len(violating) != len(fill_prices):
                _raise(
                    "ORDER_REVISION_UNVERIFIED",
                    "fills straddle the current limit across an unverified revision",
                )
            if side == "BUY":
                _raise("ORDER_MISMATCH", "buy fill price exceeds order limit")
            _raise("ORDER_MISMATCH", "sell fill price is below order limit")


def _resolve_isin(
    snapshot: readiness.BrokerSnapshot,
    symbol: str,
    isin_map: Mapping[str, str],
) -> str:
    holding_isins = {
        str(row.get("isin"))
        for row in snapshot.holdings.rows
        if str(row.get("symbol")) == symbol and row.get("isin")
    }
    if len(holding_isins) > 1:
        _raise("ISIN_AMBIGUOUS", "multiple holding ISINs match symbol")
    mapped = isin_map.get(symbol)
    if holding_isins:
        held = next(iter(holding_isins))
        if mapped is not None and mapped != held:
            _raise("ISIN_AMBIGUOUS", "explicit ISIN conflicts with holding ISIN")
        return held
    if mapped is not None:
        return mapped
    _raise("ISIN_MISSING", "no holding or explicit map ISIN for symbol")


def _charges_in_paise(
    gross_paise: int,
    *,
    side: str,
    debit: bool,
    quantity: int,
) -> tuple[dict[str, int], int]:
    value = Decimal(gross_paise) / Decimal(100)
    try:
        raw = delivery_costs.delivery_charges(
            value, side, debit=debit, quantity=quantity
        )
    except ValueError as exc:
        raise readiness.ReadinessError(
            "TARIFF_ESTIMATE_FAILED", "tariff estimate failed"
        ) from exc
    components: dict[str, int] = {}
    for key in CHARGE_COMPONENT_ORDER:
        amount = raw[key] * Decimal(100)
        components[f"{key}_paise"] = int(
            amount.to_integral_value(rounding=ROUND_CEILING)
        )
    return components, sum(components.values())


def _allocate_fees(
    fills: Sequence[Mapping[str, Any]], total_fees_paise: int
) -> list[int]:
    grosses = [
        _integer(fill.get("price_paise"), "price_paise", minimum=1)
        * _integer(fill.get("quantity"), "quantity", minimum=1)
        for fill in fills
    ]
    total_gross = sum(grosses)
    if total_gross <= 0:
        _raise("ORDER_MISMATCH", "order gross value is invalid")
    allocated: list[int] = []
    remainders: list[tuple[int, int]] = []
    for index, gross in enumerate(grosses):
        numerator = total_fees_paise * gross
        base, remainder = divmod(numerator, total_gross)
        allocated.append(base)
        remainders.append((remainder, index))
    remaining = total_fees_paise - sum(allocated)
    for _, index in sorted(remainders, key=lambda item: (-item[0], item[1]))[
        :remaining
    ]:
        allocated[index] += 1
    if sum(allocated) != total_fees_paise:  # pragma: no cover - invariant guard
        _raise("FEE_ALLOCATION_MISMATCH", "fee allocation did not conserve paise")
    return allocated


def _ledger_sell_events(
    ledger: Mapping[str, Any], *, session: str, isin: str, symbol: str
) -> list[tuple[str, Mapping[str, Any]]]:
    matches: list[tuple[str, Mapping[str, Any]]] = []
    for source_kind, field in (
        ("strategy", "fill_events"),
        ("external", "external_events"),
    ):
        events = ledger.get(field, [])
        if not isinstance(events, list):
            continue
        for event in events:
            if not isinstance(event, Mapping):
                continue
            if str(event.get("side") or "").upper() != "SELL":
                continue
            if str(event.get("session") or "") != session:
                continue
            event_isin = str(event.get("isin") or "")
            if event_isin:
                if event_isin != isin:
                    continue
            elif str(event.get("symbol") or "") != symbol:
                continue
            matches.append((source_kind, event))
    return matches


def _sell_events_by_order(
    events: Sequence[tuple[str, Mapping[str, Any]]],
) -> dict[str, tuple[str, list[Mapping[str, Any]]]]:
    grouped: dict[str, tuple[str, list[Mapping[str, Any]]]] = {}
    for source_kind, event in events:
        order_id = str(event.get("order_id") or "")
        if not order_id:
            _raise("LEDGER_INVALID", "recorded sell fill is missing order_id")
        existing = grouped.get(order_id)
        if existing is None:
            grouped[order_id] = (source_kind, [event])
            continue
        if existing[0] != source_kind:
            _raise(
                "TRADE_OWNERSHIP_CONFLICT",
                "recorded sell order spans strategy and external events",
            )
        existing[1].append(event)
    return grouped


def _classify_recorded_external_sell_order(
    *,
    account_id: str,
    isin: str,
    events: Sequence[Mapping[str, Any]],
) -> tuple[bool, dict[str, int]]:
    rows: list[dict[str, Any]] = []
    receipt_by_trade: dict[str, str] = {}
    total_gross = 0
    total_quantity = 0
    for event in events:
        trade_id = str(event.get("trade_id") or "")
        if not trade_id or trade_id in receipt_by_trade:
            _raise("LEDGER_INVALID", "recorded external sell trade id is invalid")
        price_paise = _integer(
            event.get("price_paise"), "recorded external sell price", minimum=1
        )
        shares = _integer(
            event.get("shares"), "recorded external sell shares", minimum=1
        )
        source_receipt = str(event.get("source_receipt") or "").strip()
        if not source_receipt:
            _raise(
                "DP_DEBIT_STATE_AMBIGUOUS",
                "recorded external sell is missing source_receipt",
            )
        gross = price_paise * shares
        receipt_by_trade[trade_id] = source_receipt
        total_gross += gross
        total_quantity += shares
        rows.append(
            {
                "trade_id": trade_id,
                "order_id": str(event.get("order_id") or ""),
                "symbol": _symbol(event.get("symbol")),
                "exchange": "NSE",
                "side": "SELL",
                "product_type": _product_type(event.get("product_type")),
                "quantity": shares,
                "price_paise": price_paise,
                "gross_value_paise": gross,
                "reported_at": str(event.get("reported_at") or ""),
            }
        )
    matched: list[bool] = []
    for candidate_debit in (True, False):
        _, candidate_total_fees = _charges_in_paise(
            total_gross,
            side="SELL",
            debit=candidate_debit,
            quantity=total_quantity,
        )
        allocated_fees = _allocate_fees(rows, candidate_total_fees)
        all_match = True
        for row, fee in zip(rows, allocated_fees, strict=True):
            net_cash = row["gross_value_paise"] - fee
            if net_cash <= 0:
                all_match = False
                break
            candidate_row = {
                **row,
                "allocated_fees_paise": fee,
                "net_cash_paise": net_cash,
            }
            expected_receipt = _stable_source_receipt(
                account_id=account_id,
                fill=candidate_row,
                isin=isin,
                attribution="external",
                allocation=None,
                dp_debit_applied=candidate_debit,
            )
            if receipt_by_trade[row["trade_id"]] != expected_receipt:
                all_match = False
                break
        if all_match:
            matched.append(candidate_debit)
    if len(matched) == 1:
        return matched[0], {}
    _raise(
        "DP_DEBIT_STATE_AMBIGUOUS",
        "recorded external sell source receipt does not uniquely determine DP debit",
    )


def _classify_recorded_sell_order(
    events: Sequence[Mapping[str, Any]],
) -> tuple[bool, dict[str, int]]:
    net_cash_by_trade: dict[str, int] = {}
    total_gross = 0
    total_quantity = 0
    total_net_cash = 0
    for event in events:
        trade_id = str(event.get("fill_id") or "")
        if not trade_id or trade_id in net_cash_by_trade:
            _raise("LEDGER_INVALID", "recorded sell fill id is invalid")
        price_paise = _integer(
            event.get("price_paise"), "recorded sell price", minimum=1
        )
        shares = _integer(event.get("shares"), "recorded sell shares", minimum=1)
        net_cash = _integer(
            event.get("net_cash_paise"), "recorded sell net cash", minimum=1
        )
        gross = price_paise * shares
        if net_cash > gross:
            _raise("LEDGER_INVALID", "recorded sell net cash exceeds gross")
        net_cash_by_trade[trade_id] = net_cash
        total_gross += gross
        total_quantity += shares
        total_net_cash += net_cash
    recorded_fees = total_gross - total_net_cash
    _, dp_total = _charges_in_paise(
        total_gross, side="SELL", debit=True, quantity=total_quantity
    )
    _, no_dp_total = _charges_in_paise(
        total_gross, side="SELL", debit=False, quantity=total_quantity
    )
    if recorded_fees == dp_total and dp_total != no_dp_total:
        return True, net_cash_by_trade
    if recorded_fees == no_dp_total:
        return False, net_cash_by_trade
    _raise(
        "DP_DEBIT_STATE_AMBIGUOUS",
        "recorded sell fees do not match estimated tariff breakdown",
    )


def _sell_debit_for_order(
    *,
    ledger: Mapping[str, Any],
    selected_order: Mapping[str, Any],
    fills: Sequence[Mapping[str, Any]],
    isin: str,
    session: str,
    attribution: str,
) -> tuple[bool, str, dict[str, int] | None]:
    """Assign or reuse the single session/ISIN delivery DP debit.

    Already reconciled strategy and external orders reuse their recorded DP
    classification (and per-fill net cash for strategy sells). Otherwise the
    first sell order actually reconciled for the session/ISIN takes the single
    DP charge, even when orders are applied out of chronological order or span
    strategy and external attribution.
    """
    symbol = _symbol(selected_order.get("symbol"))
    if _side(selected_order.get("side")) != "SELL":
        return False, "NOT_A_SELL_ORDER", None
    order_ids = {str(fill.get("order_id") or "") for fill in fills}
    if len(order_ids) != 1 or not next(iter(order_ids)):
        _raise("ORDER_MISMATCH", "selected sell fills do not share an order id")
    selected_key = next(iter(order_ids))
    groups = _sell_events_by_order(
        _ledger_sell_events(ledger, session=session, isin=isin, symbol=symbol)
    )
    account_id = str(ledger.get("account_id") or "")
    classified: dict[str, tuple[str, bool, dict[str, int]]] = {}
    for existing_order_id, (source_kind, group) in groups.items():
        if source_kind == "strategy":
            applied, net_cash_by_trade = _classify_recorded_sell_order(group)
        else:
            applied, net_cash_by_trade = _classify_recorded_external_sell_order(
                account_id=account_id,
                isin=isin,
                events=group,
            )
        classified[existing_order_id] = (source_kind, applied, net_cash_by_trade)
    dp_orders = {
        existing_order_id
        for existing_order_id, (_, applied, _) in classified.items()
        if applied
    }
    if len(dp_orders) > 1:
        _raise(
            "DP_DEBIT_STATE_AMBIGUOUS",
            "multiple sell orders recorded a session DP debit",
        )
    if selected_key in classified:
        source_kind, applied, net_cash_by_trade = classified[selected_key]
        if source_kind != attribution:
            _raise(
                "TRADE_OWNERSHIP_CONFLICT",
                "recorded sell order belongs to a different attribution path",
            )
        selected_trade_ids = {str(fill.get("trade_id") or "") for fill in fills}
        recorded_trade_ids = (
            set(net_cash_by_trade)
            if source_kind == "strategy"
            else {str(ev.get("trade_id") or "") for ev in groups[selected_key][1]}
        )
        if selected_trade_ids != recorded_trade_ids:
            conflict_code = (
                "DUPLICATE_FILL_CONFLICT"
                if source_kind == "strategy"
                else "DUPLICATE_EXTERNAL_EVENT_CONFLICT"
            )
            _raise(
                conflict_code,
                "recorded sell fills do not match selected order snapshot",
            )
        basis = (
            "FIRST_SELL_ORDER_FOR_SESSION_ISIN"
            if applied
            else "DP_DEBIT_ALREADY_RECORDED_FOR_SESSION_ISIN"
        )
        return applied, basis, net_cash_by_trade if source_kind == "strategy" else None
    if dp_orders:
        return False, "DP_DEBIT_ALREADY_RECORDED_FOR_SESSION_ISIN", None
    return True, "FIRST_SELL_ORDER_FOR_SESSION_ISIN", None


def _stable_source_receipt(
    *,
    account_id: str,
    fill: Mapping[str, Any],
    isin: str,
    attribution: str,
    allocation: str | None,
    dp_debit_applied: bool,
) -> str:
    payload = {
        "schema": PLAN_SCHEMA,
        "account_id": account_id,
        "trade_id": fill["trade_id"],
        "order_id": fill["order_id"],
        "symbol": fill["symbol"],
        "exchange": fill["exchange"],
        "side": fill["side"],
        "product_type": fill["product_type"],
        "quantity": fill["quantity"],
        "price_paise": fill["price_paise"],
        "reported_at": fill["reported_at"],
        "isin": isin,
        "attribution": attribution,
        "allocation": allocation,
        "tariff_version": TARIFF_VERSION,
        "estimate_label": ESTIMATE_LABEL,
        "dp_debit_applied": dp_debit_applied,
        "dp_debit_order_id": fill["order_id"] if dp_debit_applied else None,
        "allocated_fees_paise": fill["allocated_fees_paise"],
        "net_cash_paise": fill["net_cash_paise"],
    }
    digest = hashlib.sha256(
        json.dumps(
            payload, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    ).hexdigest()
    return f"{ESTIMATE_LABEL}:{TARIFF_VERSION}:auto-reconcile:{digest}"


def auto_reconcile(  # noqa: C901
    ledger: dict[str, Any],
    *,
    snapshot: readiness.BrokerSnapshot,
    attribution: str,
    allocation: str | None = None,
    trade_id: str | None = None,
    order_id: str | None = None,
    request_time: datetime | None = None,
    isin_map: Mapping[str, str] | None = None,
    apply: bool = False,
) -> dict[str, Any]:
    """Plan (dry-run) or apply reconciliation for one broker order group."""
    if attribution not in {"strategy", "external"}:
        _raise("ATTRIBUTION_REQUIRED", "attribution must be strategy or external")
    if attribution == "strategy":
        if allocation not in readiness.PHASE_KEYS:
            _raise("INVALID_ALLOCATION", "strategy attribution requires allocation")
    elif allocation is not None:
        _raise("INVALID_ALLOCATION", "external attribution does not use allocation")
    if type(apply) is not bool:
        _raise("INVALID_APPLY", "apply must be a boolean")
    now = _request_time(request_time)
    normalized_snapshot = normalize_snapshot(snapshot)
    _check_fresh_snapshot(normalized_snapshot, now)
    if not isinstance(ledger, Mapping) or not isinstance(ledger.get("account_id"), str):
        _raise("LEDGER_INVALID", "ledger account is missing")
    if normalized_snapshot.account_id != ledger["account_id"]:
        _raise("SNAPSHOT_ACCOUNT_MISMATCH", "snapshot account does not match ledger")
    normalized_map = _normalize_isin_map(isin_map or {})
    order, fills = _resolve_selection(
        normalized_snapshot, trade_id=trade_id, order_id=order_id
    )
    if order.get("exchange") != "NSE":
        _raise("UNSUPPORTED_EXCHANGE", "only NSE reconciliation is supported")
    _validate_order_group(order, fills)
    symbol = _symbol(order.get("symbol"))
    side = _side(order.get("side"))
    isin = _resolve_isin(normalized_snapshot, symbol, normalized_map)
    sessions = {_session_for_trade(fill) for fill in fills}
    if len(sessions) != 1:
        _raise("MULTI_SESSION_ORDER_UNSUPPORTED", "order fills span multiple sessions")
    session = next(iter(sessions))
    debit, debit_basis, recorded_net_cash = _sell_debit_for_order(
        ledger=ledger,
        selected_order=order,
        fills=fills,
        isin=isin,
        session=session,
        attribution=attribution,
    )
    fill_rows: list[dict[str, Any]] = []
    for fill in fills:
        quantity = _integer(fill.get("quantity"), "fill quantity", minimum=1)
        price_paise = _integer(fill.get("price_paise"), "fill price_paise", minimum=1)
        fill_rows.append(
            {
                "trade_id": fill["trade_id"],
                "order_id": fill["order_id"],
                "symbol": fill["symbol"],
                "exchange": fill["exchange"],
                "side": fill["side"],
                "product_type": fill["product_type"],
                "quantity": quantity,
                "price_paise": price_paise,
                "gross_value_paise": price_paise * quantity,
                "reported_at": fill["reported_at"],
                "session": session,
            }
        )
    total_gross = sum(row["gross_value_paise"] for row in fill_rows)
    total_quantity = sum(row["quantity"] for row in fill_rows)
    components, total_fees = _charges_in_paise(
        total_gross, side=side, debit=debit, quantity=total_quantity
    )
    if recorded_net_cash is not None:
        if side != "SELL":
            _raise("LEDGER_INVALID", "recorded net cash exists for a non-sell order")
        for row in fill_rows:
            recorded = recorded_net_cash.get(row["trade_id"])
            if recorded is None:
                _raise(
                    "DUPLICATE_FILL_CONFLICT",
                    "recorded sell fill net cash is incomplete",
                )
            fee = row["gross_value_paise"] - recorded
            if fee < 0:
                _raise("LEDGER_INVALID", "recorded sell fees are negative")
            row["allocated_fees_paise"] = fee
            row["net_cash_paise"] = recorded
        order_net_cash = sum(row["net_cash_paise"] for row in fill_rows)
    else:
        allocated_fees = _allocate_fees(fill_rows, total_fees)
        for row, fee in zip(fill_rows, allocated_fees, strict=True):
            row["allocated_fees_paise"] = fee
            row["net_cash_paise"] = (
                row["gross_value_paise"] + fee
                if side == "BUY"
                else row["gross_value_paise"] - fee
            )
        order_net_cash = (
            total_gross + total_fees if side == "BUY" else total_gross - total_fees
        )
    if sum(row["allocated_fees_paise"] for row in fill_rows) != total_fees:
        _raise("FEE_ALLOCATION_MISMATCH", "fill fees do not conserve tariff total")
    if order_net_cash <= 0:
        _raise("NET_CASH_INVALID", "estimated net cash is not positive")
    for row in fill_rows:
        if row["net_cash_paise"] <= 0:
            _raise("NET_CASH_INVALID", "estimated fill net cash is not positive")
        row["isin"] = isin
        row["estimate_label"] = ESTIMATE_LABEL
        row["tariff_version"] = TARIFF_VERSION
        row["source_receipt"] = _stable_source_receipt(
            account_id=normalized_snapshot.account_id,
            fill=row,
            isin=isin,
            attribution=str(attribution),
            allocation=allocation,
            dp_debit_applied=debit,
        )
    if sum(row["net_cash_paise"] for row in fill_rows) != order_net_cash:
        _raise("FEE_ALLOCATION_MISMATCH", "fill net cash does not conserve order cash")
    working = copy.deepcopy(dict(ledger))
    preview_results: list[dict[str, Any]] = []
    for row in fill_rows:
        if attribution == "strategy":
            trade = {
                "trade_id": row["trade_id"],
                "order_id": row["order_id"],
                "symbol": row["symbol"],
                "side": row["side"],
                "quantity": row["quantity"],
                "price_paise": row["price_paise"],
                "exchange": row["exchange"],
                "reported_at": row["reported_at"],
            }
            result = readiness.reconcile_strategy_trade_checked(
                working,
                trade=trade,
                allocation=str(allocation),
                isin=isin,
                net_cash_paise=row["net_cash_paise"],
                source_receipt=row["source_receipt"],
                snapshot=normalized_snapshot,
                request_time=now,
                session=session,
            )
        else:
            result = readiness.reconcile_external_manual_trade(
                working,
                trade_id=row["trade_id"],
                source_receipt=row["source_receipt"],
                snapshot=normalized_snapshot,
                request_time=now,
                isin=isin,
                session=session,
            )
        preview_results.append({"trade_id": row["trade_id"], "result": dict(result)})
    would_change = any(
        item["result"].get("status") in _APPLIED_STATUSES for item in preview_results
    )
    ledger_updated = False
    if apply and would_change:
        ledger.clear()
        ledger.update(working)
        ledger_updated = True
    plan: dict[str, Any] = {
        "schema": PLAN_SCHEMA,
        "status": (
            ("APPLIED" if ledger_updated else "NO_CHANGES") if apply else "DRY_RUN_OK"
        ),
        "apply": apply,
        "ledger_would_change": would_change,
        "ledger_updated": ledger_updated,
        "attribution": attribution,
        "allocation": allocation,
        "estimate_label": ESTIMATE_LABEL,
        "tariff_version": TARIFF_VERSION,
        "order": {
            "order_id": order["order_id"],
            "symbol": symbol,
            "side": side,
            "exchange": "NSE",
            "product_type": _product_type(order.get("product_type")),
            "session": session,
            "total_quantity": total_quantity,
            "gross_value_paise": total_gross,
            "estimated_charges_paise": {
                "label": ESTIMATE_LABEL,
                "tariff_version": TARIFF_VERSION,
                "components": components,
                "total_paise": total_fees,
            },
            "estimated_net_cash_paise": order_net_cash,
            "estimate_label": ESTIMATE_LABEL,
            "dp_debit_applied": debit,
            "dp_debit_basis": debit_basis,
            "fee_allocation_method": "LARGEST_REMAINDER_GROSS_WEIGHTED",
        },
        "fills": [
            {
                **row,
                "fee_allocation_method": "LARGEST_REMAINDER_GROSS_WEIGHTED",
            }
            for row in fill_rows
        ],
        "reconciliation_results": preview_results,
    }
    return plan


def _bind_supplementary_funds_evidence(
    snapshot: readiness.BrokerSnapshot,
    *,
    funds_evidence: Mapping[str, Any] | None,
    owner_attestation: Mapping[str, Any] | None,
) -> readiness.BrokerSnapshot:
    """Bind dated funds evidence or owner attestation through readiness gates."""
    if owner_attestation is not None:
        return readiness._apply_owner_attestation(snapshot, owner_attestation)
    if funds_evidence is not None:
        return readiness._apply_funds_evidence(snapshot, funds_evidence)
    return snapshot


def _parse_request_time(value: str | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    return _aware_datetime(value, "request_time")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Dry-run/apply Rotation-4 auto-reconcile from a fresh read-only snapshot."
        )
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--snapshot-file", type=Path)
    source.add_argument("--live-read-only", action="store_true")
    parser.add_argument("--data-root", type=Path)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument(
        "--attribution", choices=("strategy", "external"), required=True
    )
    parser.add_argument("--allocation")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--trade-id")
    target.add_argument("--order-id")
    parser.add_argument("--isin-map", type=Path)
    parser.add_argument("--funds-evidence", type=Path)
    parser.add_argument("--owner-attestation", type=Path)
    parser.add_argument("--request-time")
    parser.add_argument("--apply", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:  # noqa: C901 - CLI wiring
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.funds_evidence is not None and args.owner_attestation is not None:
            _raise(
                "OWNER_ATTESTATION_SOURCE_CONFLICT",
                "provide only one of --funds-evidence or --owner-attestation",
            )
        if (
            args.live_read_only
            and args.attribution == "strategy"
            and args.funds_evidence is None
            and args.owner_attestation is None
        ):
            _raise(
                "FUNDS_EVIDENCE_REQUIRED",
                "--live-read-only --attribution strategy requires --funds-evidence "
                "or --owner-attestation",
            )
        request_time = _parse_request_time(args.request_time)
        funds_evidence = (
            readiness._load_funds_evidence(Path(args.funds_evidence))
            if args.funds_evidence is not None
            else None
        )
        owner_attestation = (
            readiness._load_owner_attestation(
                Path(args.owner_attestation), now=request_time
            )
            if args.owner_attestation is not None
            else None
        )
        ledger_path = Path(args.ledger)
        ledger = readiness.load_ledger(ledger_path)
        expected_digest = readiness.canonical_digest(ledger)
        if args.snapshot_file is not None:
            snapshot = load_snapshot_file(Path(args.snapshot_file))
        else:
            if args.data_root is None:
                _raise("DATA_ROOT_REQUIRED", "--data-root is required for live read")
            snapshot = normalize_snapshot(
                readiness.read_registered_broker_snapshot(
                    Path(args.data_root),
                    observed_at=request_time,
                    expected_account_id=str(ledger["account_id"]),
                )
            )
        if owner_attestation is not None:
            owner_after = readiness._load_owner_attestation(
                Path(args.owner_attestation), now=request_time
            )
            if owner_after["digest"] != owner_attestation["digest"]:
                _raise(
                    "OWNER_ATTESTATION_CHANGED",
                    "owner attestation changed during snapshot read",
                )
            owner_attestation = owner_after
        elif funds_evidence is not None:
            funds_after = readiness._load_funds_evidence(Path(args.funds_evidence))
            if funds_after["digest"] != funds_evidence["digest"]:
                _raise(
                    "FUNDS_EVIDENCE_CHANGED",
                    "funds evidence changed during snapshot read",
                )
            funds_evidence = funds_after
        snapshot = _bind_supplementary_funds_evidence(
            snapshot,
            funds_evidence=funds_evidence,
            owner_attestation=owner_attestation,
        )
        isin_map = (
            load_isin_map_file(Path(args.isin_map)) if args.isin_map is not None else {}
        )
        plan = auto_reconcile(
            ledger,
            snapshot=snapshot,
            attribution=args.attribution,
            allocation=args.allocation,
            trade_id=args.trade_id,
            order_id=args.order_id,
            request_time=request_time,
            isin_map=isin_map,
            apply=bool(args.apply),
        )
        if args.apply and plan["ledger_updated"]:
            readiness.save_ledger(ledger_path, ledger, expected_digest=expected_digest)
        print(json.dumps(plan, sort_keys=True, separators=(",", ":"), allow_nan=False))
        return 0
    except readiness.ReadinessError as exc:
        print(
            json.dumps(
                {"status": "BLOCKED", "reason": exc.code},
                sort_keys=True,
                separators=(",", ":"),
            )
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
