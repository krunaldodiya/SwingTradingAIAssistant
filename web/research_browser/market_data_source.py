"""Fail-closed read-only loader for retained coverage and query snapshots.

Snapshots are fixed, bounded JSON files under one configured data directory.
Values are validated against the public v1 report allowlist without importing
engine packages, provider clients, SQL, shell or network helpers. Missing or
malformed snapshots are returned as explicit unavailable states and never
filled or recomputed.
"""

from __future__ import annotations

import errno
import json
import math
import os
import re
import stat
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from django.conf import settings

from .session_source import _SYMBOL

_MIN_DATE = date(2022, 1, 1)
_MAX_MONTHS = 12
_MAX_QUERY_ROWS = 10_000
_MAX_DAILY_QUERY_ROWS = 366
_MAX_DAILY_VOLUME = 2**63 - 1
_MAX_JSON_DEPTH = 12
_MAX_JSON_LIST_ITEMS = 10_000
# Canonical backtest-performance@v1 metrics expose 70 keys and unavailable maps
# may carry per-metric plus per-benchmark reasons; keep a bounded but adequate cap.
_MAX_JSON_OBJECT_KEYS = 256
_MAX_JSON_KEY_LENGTH = 256
_IST = timezone(timedelta(hours=5, minutes=30))

_ISO_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_MONTH_RE = re.compile(r"[0-9]{4}-[0-9]{2}\Z")
_INSTANT_RE = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})T"
    r"([0-9]{2}):([0-9]{2}):([0-9]{2})\.([0-9]{6})Z\Z"
)
_DIGEST_RE = re.compile(r"[0-9a-f]{64}\Z")
_POLICY_RE = re.compile(r"nse-equity-month@v1(?:\+sessions-sha256:([0-9a-f]{64}))?\Z")
_MAX_INT_DIGITS = 24

SUPPORTED_SEGMENTS = frozenset({"NSE_EQ"})
CANDLE_FIELDS = ("ts", "open", "high", "low", "close", "volume")
SUPPORTED_TIMEFRAMES = ("1m", "3m", "5m", "15m", "30m", "1h", "1d")
DERIVED_BUCKET_MINUTES = {"3m": 3, "5m": 5, "15m": 15, "30m": 30, "1h": 60}
DAILY_CALCULATION_VERSION = "nse-session-ohlcv@v1"
DERIVED_INTRADAY_CALCULATION_VERSION = "nse-session-intraday-ohlcv@v1"

COMMAND_STATUSES = frozenset(
    {
        "SUCCEEDED",
        "PARTIAL",
        "INSUFFICIENT_EVIDENCE",
        "REJECTED",
        "UNAVAILABLE",
        "CANCELLED",
        "FAILED",
    }
)
FAILURE_CODES = frozenset(
    {
        "INVALID_INPUT",
        "UNSUPPORTED_PREVIEW_INSTRUMENT",
        "UNSUPPORTED_TIMEFRAME",
        "QUERY_BOUNDS_EXCEEDED",
        "SCHEDULE_EVIDENCE_UNAVAILABLE",
        "INSTRUMENT_SNAPSHOT_UNAVAILABLE",
        "INSTRUMENT_NOT_FOUND",
        "INSTRUMENT_AMBIGUOUS",
        "CREDENTIALS_UNAVAILABLE",
        "QUERY_CATALOG_UNAVAILABLE",
        "QUERY_RESOURCE_LIMIT_EXCEEDED",
        "QUERY_TIMEOUT",
        "OUTPUT_LIMIT_EXCEEDED",
        "COVERAGE_INSUFFICIENT",
        "INGESTION_REJECTED",
        "INGESTION_UNAVAILABLE",
        "INGESTION_FAILED",
        "INGESTION_CANCELLED",
        "UNCLASSIFIED_FAILURE",
    }
)
RUN_FAILURE_CODES = frozenset(
    {
        "NONE",
        "UNSUPPORTED_INTERVAL",
        "ALREADY_RUNNING",
        "PARTITION_NOT_CLOSED",
        "SCHEDULE_UNSUPPORTED",
        "STORAGE_UNSAFE",
        "CATALOG_UNAVAILABLE",
        "ATTEMPT_BUDGET_INSUFFICIENT",
        "ATTEMPT_BUDGET_EXHAUSTED",
        "MAPPING_MIGRATION_REQUIRED",
        "RETRY_WAIT_BOUND_EXCEEDED",
        "AUTHENTICATION_FAILED",
        "AUTHORIZATION_FAILED",
        "LOCAL_REPAIR_BLOCKED",
        "CANCELLED",
        "PARTITION_FAILURE",
    }
)
HISTORICAL_FETCH_CODES = frozenset(
    {
        "AUTHENTICATION_FAILED",
        "AUTHORIZATION_FAILED",
        "PROVIDER_CLIENT",
        "PROVIDER_CONTRACT",
        "PROVIDER_RETRYABLE",
        "ATTEMPT_BUDGET_EXHAUSTED",
        "RETRY_WAIT_BOUND_EXCEEDED",
        "CANCELLED",
    }
)
FAILURE_CATEGORIES = frozenset(
    {
        "INTERRUPTED",
        "EMPTY_RESPONSE",
        "PROVIDER_RETRYABLE",
        "PROVIDER_NON_RETRYABLE",
        "NORMALIZATION_FAILED",
        "VALIDATION_FAILED",
        "WRITE_FAILED",
        "PUBLICATION_FAILED",
        "FILE_MISSING",
        "PATH_INVALID_OR_MISMATCHED",
        "CHECKSUM_INVALID_OR_MISMATCHED",
        "SCHEMA_UNSUPPORTED_OR_INCOMPATIBLE",
        "COVERAGE_NOT_PASSED",
        "QUALITY_NOT_PASSED",
    }
)
VALIDATION_REASONS = frozenset(
    {
        "NONE",
        "SCHEDULE_DIGEST_MISSING",
        "SCHEDULE_DIGEST_MISMATCH",
        "SCHEDULE_RETAINED_BYTES_INVALID",
        "SCHEDULE_COVERAGE_INCOMPLETE",
        "COVERAGE_EXPECTED_BAR_MISSING",
        "COVERAGE_OFF_SESSION_BAR",
        "QUALITY_INVALID_OHLC",
        "QUALITY_INVALID_VOLUME",
    }
)
COVERAGE_STATES = frozenset(
    {
        "VERIFIED",
        "PROVISIONAL",
        "MISSING",
        "INSUFFICIENT",
        "STALE",
        "CORRUPT",
        "SCHEDULE_UNPROVEN",
    }
)

_QUERY_TERMINAL_FAILURES: dict[str, frozenset[str]] = {
    "REJECTED": frozenset(
        {
            "INVALID_INPUT",
            "UNSUPPORTED_PREVIEW_INSTRUMENT",
            "UNSUPPORTED_TIMEFRAME",
            "QUERY_BOUNDS_EXCEEDED",
            "INSTRUMENT_NOT_FOUND",
            "INSTRUMENT_AMBIGUOUS",
        }
    ),
    "UNAVAILABLE": frozenset(
        {"INSTRUMENT_SNAPSHOT_UNAVAILABLE", "QUERY_CATALOG_UNAVAILABLE"}
    ),
    "FAILED": frozenset(
        {
            "QUERY_RESOURCE_LIMIT_EXCEEDED",
            "QUERY_TIMEOUT",
            "OUTPUT_LIMIT_EXCEEDED",
            "UNCLASSIFIED_FAILURE",
        }
    ),
}

_REQUEST_ERROR_CODES = frozenset(
    {
        "INVALID_COVERAGE_REQUEST",
        "INVALID_QUERY_REQUEST",
        "UNSUPPORTED_SEGMENT",
        "INVALID_SYMBOL",
        "INVALID_DATE",
        "UNSUPPORTED_DATE",
        "INVALID_DATE_RANGE",
        "DATE_RANGE_TOO_WIDE",
        "UNSUPPORTED_TIMEFRAME",
        "INVALID_FIELDS",
        "INVALID_MAX_ROWS",
        "QUERY_BOUNDS_EXCEEDED",
    }
)

_PRIVATE_MARKERS_LOWER: tuple[str, ...] = (
    "swingtradingaiassistantdata",
    "/home/",
    "/users/",
    "/root/",
    "/private/",
    "c:\\users\\",
    "c:/users/",
    "users\\",
)
_PATH_TOKEN_RE = re.compile(r"[^\s'\"<>|,;)\]]+")
_SIMPLE_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)(?<![A-Za-z0-9_])/(?:home|users|root|private)/[^\s'\"<>|,;)\]]+"),
    re.compile(r"(?i)\b[A-Z]:[\\/]Users[\\/][^\s'\"<>|,;)\]]+"),
)
_SENSITIVE_KEY_PARTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "credential",
    "private_key",
    "api_key",
    "access_key",
    "authorization",
    "cookie",
)

_COVERAGE_REQUEST_KEYS = ("segment", "symbol", "from_date", "to_date")
_QUERY_REQUEST_KEYS = (
    "segment",
    "symbol",
    "from_date",
    "to_date",
    "timeframe",
    "fields",
    "max_rows",
)
_FAILURE_KEYS = (
    "code",
    "run_failure_code",
    "historical_fetch_code",
    "failure_category",
    "validation_reason",
    "months",
)
_MONTH_KEYS = (
    "month",
    "coverage_state",
    "actual_from_ts",
    "actual_to_ts",
    "row_count",
    "checksum_sha256",
    "candle_schema_version",
    "validation_policy_version",
    "schedule_digest_sha256",
    "failure_category",
    "validation_reason",
    "data_cutoff",
    "session_complete",
)
_COVERAGE_PAYLOAD_KEYS = (
    "request",
    "overall_state",
    "planned_count",
    "verified_count",
    "provisional_count",
    "missing_count",
    "insufficient_count",
    "stale_count",
    "corrupt_count",
    "schedule_unproven_count",
    "months",
)


class MarketDataError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _available(report: dict[str, Any]) -> dict[str, Any]:
    return {"status": "AVAILABLE", "reason": None, "report": report}


def _unavailable(code: str) -> dict[str, Any]:
    return {"status": "UNAVAILABLE", "reason": code, "report": None}


def redact_private_text(text: str) -> str:
    """Redact private path markers in linear time over bounded tokens."""
    if not text:
        return text
    lower = text.lower()
    has_marker = any(marker in lower for marker in _PRIVATE_MARKERS_LOWER)
    has_prefix = any(
        hint in lower
        for hint in ("/home/", "/users/", "/root/", "/private/", "users\\", "users/")
    )
    if not has_marker and not has_prefix:
        return text

    def replace_token(match: re.Match[str]) -> str:
        token = match.group(0)
        token_lower = token.lower()
        if any(marker in token_lower for marker in _PRIVATE_MARKERS_LOWER):
            return "[redacted-path]"
        for pattern in _SIMPLE_PATH_PATTERNS:
            if pattern.search(token):
                token = pattern.sub("[redacted-path]", token)
        return token

    return _PATH_TOKEN_RE.sub(replace_token, text)


def _sanitize_value(value: Any, *, depth: int = 0) -> Any:  # noqa: C901
    if depth > _MAX_JSON_DEPTH:
        raise ValueError("JSON nesting exceeds bound")
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("non-finite JSON number")
        return value
    if isinstance(value, str):
        return redact_private_text(value)
    if isinstance(value, list):
        if len(value) > _MAX_JSON_LIST_ITEMS:
            raise ValueError("JSON list exceeds bound")
        return [_sanitize_value(item, depth=depth + 1) for item in value]
    if isinstance(value, Mapping):
        if len(value) > _MAX_JSON_OBJECT_KEYS:
            raise ValueError("JSON object exceeds bound")
        sanitized: dict[str, Any] = {}
        for raw_key, item in value.items():
            if not isinstance(raw_key, str) or len(raw_key) > _MAX_JSON_KEY_LENGTH:
                raise ValueError("invalid JSON key")
            if any(part in raw_key.lower() for part in _SENSITIVE_KEY_PARTS):
                raise ValueError("sensitive JSON key rejected")
            safe_key = redact_private_text(raw_key)
            final_key = safe_key
            if final_key in sanitized:
                suffix = 2
                while f"{safe_key}#{suffix}" in sanitized:
                    suffix += 1
                final_key = f"{safe_key}#{suffix}"
            sanitized[final_key] = _sanitize_value(item, depth=depth + 1)
        return sanitized
    raise ValueError("unsupported JSON value")


def sanitize_public_json(value: Any) -> Any:
    """Return a redacted, collision-safe copy of arbitrary JSON-like input."""
    return _sanitize_value(value)


def _reject_constant(value: str) -> Any:
    raise ValueError(f"non-finite JSON constant: {value}")


def _finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("non-finite JSON number")
    return parsed


def _bounded_int(value: str) -> int:
    digits = value[1:] if value.startswith("-") else value
    if len(digits) > _MAX_INT_DIGITS:
        raise ValueError("JSON integer exceeds bound")
    return int(value)


def _reject_duplicate_keys(pairs: Sequence[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _data_directory(command: str) -> Path:
    configured = getattr(settings, "SWING_WEB_DATA_DIR", None)
    if not isinstance(configured, (str, Path)):
        raise MarketDataError(f"NO_RETAINED_{command.upper()}")
    directory = Path(configured)
    if not directory.is_absolute():
        raise MarketDataError(f"NO_RETAINED_{command.upper()}")
    try:
        metadata = directory.lstat()
    except FileNotFoundError as exc:
        raise MarketDataError(f"NO_RETAINED_{command.upper()}") from exc
    except OSError as exc:
        raise MarketDataError(f"UNAVAILABLE_{command.upper()}_REPORT") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
        raise MarketDataError(f"NO_RETAINED_{command.upper()}")
    return directory


def _read_snapshot_bytes(command: str, filename: str) -> bytes:  # noqa: C901
    directory = _data_directory(command)
    max_bytes = int(getattr(settings, "SWING_WEB_DATA_MAX_BYTES", 8_388_608))
    malformed = f"MALFORMED_{command.upper()}_REPORT"
    unavailable = f"UNAVAILABLE_{command.upper()}_REPORT"
    missing = f"NO_RETAINED_{command.upper()}"
    directory_flags = (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    try:
        dir_fd = os.open(directory, directory_flags)
    except FileNotFoundError as exc:
        raise MarketDataError(missing) from exc
    except OSError as exc:
        if exc.errno in {errno.ELOOP, errno.ENOTDIR}:
            raise MarketDataError(missing) from exc
        raise MarketDataError(unavailable) from exc
    try:
        try:
            dir_metadata = os.fstat(dir_fd)
        except OSError as exc:
            raise MarketDataError(unavailable) from exc
        if not stat.S_ISDIR(dir_metadata.st_mode):
            raise MarketDataError(missing)
        file_flags = (
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NONBLOCK", 0)
        )
        try:
            descriptor = os.open(filename, file_flags, dir_fd=dir_fd)
        except FileNotFoundError as exc:
            raise MarketDataError(missing) from exc
        except OSError as exc:
            if exc.errno in {errno.ELOOP, errno.EISDIR}:
                raise MarketDataError(malformed) from exc
            raise MarketDataError(unavailable) from exc
        try:
            metadata = os.fstat(descriptor)
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > max_bytes:
                raise MarketDataError(malformed)
            with os.fdopen(descriptor, "rb") as handle:
                descriptor = -1
                raw_bytes = handle.read(max_bytes + 1)
        except MarketDataError:
            raise
        except OSError as exc:
            raise MarketDataError(unavailable) from exc
        finally:
            if descriptor >= 0:
                os.close(descriptor)
        if len(raw_bytes) > max_bytes:
            raise MarketDataError(malformed)
        return raw_bytes
    finally:
        os.close(dir_fd)


def _load_raw_snapshot(command: str) -> Any:
    filename = f"{command}.json"
    raw_bytes = _read_snapshot_bytes(command, filename)
    malformed = f"MALFORMED_{command.upper()}_REPORT"
    try:
        decoded = raw_bytes.decode("utf-8")
        raw = json.loads(
            decoded,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
            parse_float=_finite_float,
            parse_int=_bounded_int,
        )
        return _sanitize_value(raw)
    except (
        UnicodeDecodeError,
        ValueError,
        RecursionError,
        json.JSONDecodeError,
    ) as exc:
        raise MarketDataError(malformed) from exc


def _require_mapping(value: object, keys: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value.keys()) != set(keys):
        raise ValueError("unexpected object shape")
    return value


def _require_list(value: object, *, minimum: int, maximum: int) -> list[Any]:
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise ValueError("unexpected list shape")
    return value


def _require_int(value: object, *, minimum: int, maximum: int | None = None) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError("invalid integer")
    if maximum is not None and value > maximum:
        raise ValueError("integer exceeds bound")
    return value


def _optional_int(value: object, *, minimum: int = 0) -> int | None:
    if value is None:
        return None
    return _require_int(value, minimum=minimum)


def _require_enum(value: object, allowed: frozenset[str]) -> str:
    if type(value) is not str or value not in allowed:
        raise ValueError("invalid enum value")
    return value


def _optional_enum(value: object, allowed: frozenset[str]) -> str | None:
    if value is None:
        return None
    return _require_enum(value, allowed)


def _optional_digest(value: object) -> str | None:
    if value is None:
        return None
    if type(value) is not str or _DIGEST_RE.fullmatch(value) is None:
        raise ValueError("invalid digest")
    return value


def _parse_iso_date(value: object) -> date:
    if type(value) is not str or _ISO_DATE_RE.fullmatch(value) is None:
        raise ValueError("invalid ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("invalid ISO date") from exc
    if parsed.isoformat() != value:
        raise ValueError("invalid ISO date")
    return parsed


def _parse_month_label(value: object) -> str:
    if type(value) is not str or _MONTH_RE.fullmatch(value) is None:
        raise ValueError("invalid month")
    year = int(value[:4])
    month = int(value[5:])
    if year < 1 or not 1 <= month <= 12:
        raise ValueError("invalid month")
    return value


def _parse_instant(value: object) -> datetime:
    if type(value) is not str:
        raise ValueError("invalid instant")
    match = _INSTANT_RE.fullmatch(value)
    if match is None:
        raise ValueError("invalid instant")
    try:
        parsed = datetime(
            int(match.group(1)),
            int(match.group(2)),
            int(match.group(3)),
            int(match.group(4)),
            int(match.group(5)),
            int(match.group(6)),
            int(match.group(7)),
            tzinfo=UTC,
        )
    except ValueError as exc:
        raise ValueError("invalid instant") from exc
    if parsed.strftime("%Y-%m-%dT%H:%M:%S.%fZ") != value:
        raise ValueError("invalid instant")
    return parsed


def _optional_instant(value: object) -> datetime | None:
    if value is None:
        return None
    return _parse_instant(value)


def _month_label_count(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month + 1


def _month_labels(start: date, end: date) -> tuple[str, ...]:
    count = _month_label_count(start, end)
    labels: list[str] = []
    year, month = start.year, start.month
    for _ in range(count):
        labels.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            month = 1
            year += 1
    return tuple(labels)


def _validate_request_dates(from_date: date, to_date: date) -> None:
    if from_date < _MIN_DATE:
        raise ValueError("request date predates supported window")
    if from_date > to_date:
        raise ValueError("from_date after to_date")
    if _month_label_count(from_date, to_date) > _MAX_MONTHS:
        raise ValueError("coverage request spans more than 12 months")


def _validate_segment(value: object) -> str:
    if type(value) is not str or value not in SUPPORTED_SEGMENTS:
        raise ValueError("unsupported segment")
    return value


def _validate_symbol(value: object) -> str:
    if type(value) is not str or _SYMBOL.fullmatch(value) is None:
        raise ValueError("invalid symbol")
    return value


def _validate_coverage_request(value: object) -> dict[str, Any]:
    request = _require_mapping(value, _COVERAGE_REQUEST_KEYS)
    segment = _validate_segment(request["segment"])
    symbol = _validate_symbol(request["symbol"])
    from_date = _parse_iso_date(request["from_date"])
    to_date = _parse_iso_date(request["to_date"])
    _validate_request_dates(from_date, to_date)
    return {
        "segment": segment,
        "symbol": symbol,
        "from_date": from_date.isoformat(),
        "to_date": to_date.isoformat(),
    }


def _validate_fields(value: object) -> list[str]:
    fields = _require_list(value, minimum=1, maximum=len(CANDLE_FIELDS))
    if any(type(item) is not str or item not in CANDLE_FIELDS for item in fields):
        raise ValueError("invalid query field")
    if len(set(fields)) != len(fields):
        raise ValueError("duplicate query field")
    declaration_order = {name: index for index, name in enumerate(CANDLE_FIELDS)}
    if sorted(fields, key=declaration_order.__getitem__) != fields:
        raise ValueError("query fields out of declaration order")
    return list(fields)


def _validate_query_request(value: object) -> dict[str, Any]:
    request = _require_mapping(value, _QUERY_REQUEST_KEYS)
    segment = _validate_segment(request["segment"])
    symbol = _validate_symbol(request["symbol"])
    from_date = _parse_iso_date(request["from_date"])
    to_date = _parse_iso_date(request["to_date"])
    _validate_request_dates(from_date, to_date)
    timeframe = request["timeframe"]
    if type(timeframe) is not str or timeframe not in SUPPORTED_TIMEFRAMES:
        raise ValueError("unsupported timeframe")
    fields = _validate_fields(request["fields"])
    max_rows = _require_int(request["max_rows"], minimum=1, maximum=_MAX_QUERY_ROWS)
    if timeframe == "1d" and max_rows > _MAX_DAILY_QUERY_ROWS:
        raise ValueError("daily query max_rows exceeds bound")
    return {
        "segment": segment,
        "symbol": symbol,
        "from_date": from_date.isoformat(),
        "to_date": to_date.isoformat(),
        "timeframe": timeframe,
        "fields": fields,
        "max_rows": max_rows,
    }


def _policy_digest(value: object) -> str | None:
    if value is None:
        return None
    if type(value) is not str:
        raise ValueError("invalid validation policy")
    match = _POLICY_RE.fullmatch(value)
    if match is None:
        raise ValueError("unsupported validation policy")
    return match.group(1)


def _validate_month(value: object) -> dict[str, Any]:
    month = _require_mapping(value, _MONTH_KEYS)
    label = _parse_month_label(month["month"])
    state = _require_enum(month["coverage_state"], COVERAGE_STATES)
    actual_from = _optional_instant(month["actual_from_ts"])
    actual_to = _optional_instant(month["actual_to_ts"])
    if (actual_from is None) != (actual_to is None):
        raise ValueError("incomplete actual range")
    row_count = _optional_int(month["row_count"])
    checksum = _optional_digest(month["checksum_sha256"])
    schema_version = month["candle_schema_version"]
    if schema_version is not None and type(schema_version) is not int:
        raise ValueError("invalid schema version")
    policy_value = month["validation_policy_version"]
    if policy_value is not None and (type(policy_value) is not str or not policy_value):
        raise ValueError("invalid validation policy")
    policy_digest = _policy_digest(policy_value)
    schedule_digest = _optional_digest(month["schedule_digest_sha256"])
    failure_category = _optional_enum(month["failure_category"], FAILURE_CATEGORIES)
    validation_reason = _optional_enum(month["validation_reason"], VALIDATION_REASONS)
    data_cutoff = _optional_instant(month["data_cutoff"])
    session_complete = month["session_complete"]
    if session_complete is not None and type(session_complete) is not bool:
        raise ValueError("invalid session_complete")
    facts = (
        actual_from,
        actual_to,
        row_count,
        checksum,
        schema_version,
        policy_value,
        schedule_digest,
    )
    if state != "PROVISIONAL" and schedule_digest != policy_digest:
        raise ValueError("schedule digest does not bind validation policy")
    if state == "VERIFIED" and (
        any(fact is None for fact in facts)
        or failure_category is not None
        or validation_reason != "NONE"
    ):
        raise ValueError("invalid verified month")
    if state == "MISSING" and (
        any(fact is not None for fact in facts)
        or failure_category is not None
        or validation_reason is not None
    ):
        raise ValueError("invalid missing month")
    if state == "PROVISIONAL" and (
        any(
            fact is None
            for fact in (
                actual_from,
                actual_to,
                row_count,
                checksum,
                schema_version,
                schedule_digest,
                data_cutoff,
                session_complete,
            )
        )
        or policy_value is not None
        or failure_category is not None
        or validation_reason is not None
        or data_cutoff != actual_to
    ):
        raise ValueError("invalid provisional month")
    if state != "PROVISIONAL" and (
        data_cutoff is not None or session_complete is not None
    ):
        raise ValueError("unexpected provisional fields")
    return {
        "month": label,
        "coverage_state": state,
        "actual_from_ts": month["actual_from_ts"],
        "actual_to_ts": month["actual_to_ts"],
        "row_count": row_count,
        "checksum_sha256": checksum,
        "candle_schema_version": schema_version,
        "validation_policy_version": policy_value,
        "schedule_digest_sha256": schedule_digest,
        "failure_category": failure_category,
        "validation_reason": validation_reason,
        "data_cutoff": month["data_cutoff"],
        "session_complete": session_complete,
    }


def _validate_failure(value: object) -> dict[str, Any] | None:
    if value is None:
        return None
    failure = _require_mapping(value, _FAILURE_KEYS)
    code = _require_enum(failure["code"], FAILURE_CODES)
    run_code = _optional_enum(failure["run_failure_code"], RUN_FAILURE_CODES)
    historical_code = _optional_enum(
        failure["historical_fetch_code"], HISTORICAL_FETCH_CODES
    )
    category = _optional_enum(failure["failure_category"], FAILURE_CATEGORIES)
    validation_reason = _optional_enum(failure["validation_reason"], VALIDATION_REASONS)
    months = _require_list(failure["months"], minimum=0, maximum=_MAX_MONTHS)
    parsed_months = [_parse_month_label(item) for item in months]
    if len(set(parsed_months)) != len(parsed_months):
        raise ValueError("duplicate failure month")
    return {
        "code": code,
        "run_failure_code": run_code,
        "historical_fetch_code": historical_code,
        "failure_category": category,
        "validation_reason": validation_reason,
        "months": parsed_months,
    }


def _validate_coverage_payload(value: object) -> dict[str, Any]:  # noqa: C901
    payload = _require_mapping(value, _COVERAGE_PAYLOAD_KEYS)
    request = _validate_coverage_request(payload["request"])
    overall_state = _require_enum(payload["overall_state"], COVERAGE_STATES)
    count_keys = (
        "planned_count",
        "verified_count",
        "provisional_count",
        "missing_count",
        "insufficient_count",
        "stale_count",
        "corrupt_count",
        "schedule_unproven_count",
    )
    counts: dict[str, int] = {}
    for key in count_keys:
        maximum = _MAX_MONTHS if key == "planned_count" else None
        counts[key] = _require_int(payload[key], minimum=0, maximum=maximum)
    if counts["planned_count"] == 0:
        raise ValueError("planned_count must be positive")
    raw_months = _require_list(payload["months"], minimum=1, maximum=_MAX_MONTHS)
    months = [_validate_month(item) for item in raw_months]
    if counts["planned_count"] != len(months):
        raise ValueError("planned_count does not match months")
    request_start = _parse_iso_date(request["from_date"])
    request_end = _parse_iso_date(request["to_date"])
    if tuple(item["month"] for item in months) != _month_labels(
        request_start, request_end
    ):
        raise ValueError("month labels do not match request")
    state_to_count = {
        "VERIFIED": "verified_count",
        "PROVISIONAL": "provisional_count",
        "MISSING": "missing_count",
        "INSUFFICIENT": "insufficient_count",
        "STALE": "stale_count",
        "CORRUPT": "corrupt_count",
        "SCHEDULE_UNPROVEN": "schedule_unproven_count",
    }
    for state, key in state_to_count.items():
        if counts[key] != sum(1 for item in months if item["coverage_state"] == state):
            raise ValueError("coverage count does not match months")
    if sum(counts[key] for key in state_to_count.values()) != counts["planned_count"]:
        raise ValueError("coverage counts do not sum to planned_count")
    if (
        overall_state == "VERIFIED"
        and counts["verified_count"] != counts["planned_count"]
    ):
        raise ValueError("verified overall state requires all verified months")
    if overall_state != "VERIFIED" and counts[state_to_count[overall_state]] == 0:
        raise ValueError("overall state has no matching month")
    first_unverified = next(
        (
            item["coverage_state"]
            for item in months
            if item["coverage_state"] != "VERIFIED"
        ),
        "VERIFIED",
    )
    if overall_state != first_unverified:
        raise ValueError("overall state does not match first unverified month")
    return {
        "request": request,
        "overall_state": overall_state,
        "planned_count": counts["planned_count"],
        "verified_count": counts["verified_count"],
        "provisional_count": counts["provisional_count"],
        "missing_count": counts["missing_count"],
        "insufficient_count": counts["insufficient_count"],
        "stale_count": counts["stale_count"],
        "corrupt_count": counts["corrupt_count"],
        "schedule_unproven_count": counts["schedule_unproven_count"],
        "months": months,
    }


def _validate_coverage_report(value: object) -> dict[str, Any]:
    report = _require_mapping(
        value,
        (
            "contract_version",
            "command",
            "status",
            "failure",
            "provider_attempt_count",
            "payload",
        ),
    )
    if report["contract_version"] != "v1" or report["command"] != "coverage":
        raise ValueError("unexpected coverage report envelope")
    status = _require_enum(report["status"], COMMAND_STATUSES)
    failure = _validate_failure(report["failure"])
    if (status == "SUCCEEDED") != (failure is None):
        raise ValueError("status and failure disagree")
    provider_attempts = _require_int(
        report["provider_attempt_count"], minimum=0, maximum=0
    )
    raw_payload = report["payload"]
    payload = None if raw_payload is None else _validate_coverage_payload(raw_payload)
    required_payload = status in {"SUCCEEDED", "PARTIAL"} or (
        status == "INSUFFICIENT_EVIDENCE"
    )
    if required_payload != (payload is not None):
        raise ValueError("payload presence does not match status")
    if payload is not None:
        if payload["overall_state"] in {"VERIFIED", "PROVISIONAL"}:
            if status != "SUCCEEDED" or failure is not None:
                raise ValueError("coverage success state disagrees with report")
        else:
            affected = [
                item["month"]
                for item in payload["months"]
                if item["coverage_state"] not in {"VERIFIED", "PROVISIONAL"}
            ]
            if (
                status != "INSUFFICIENT_EVIDENCE"
                or failure is None
                or failure["code"] != "COVERAGE_INSUFFICIENT"
                or any(
                    failure[key] is not None
                    for key in (
                        "run_failure_code",
                        "historical_fetch_code",
                        "failure_category",
                        "validation_reason",
                    )
                )
                or failure["months"] != affected
            ):
                raise ValueError("coverage gap failure does not match payload")
    return {
        "contract_version": "v1",
        "command": "coverage",
        "status": status,
        "failure": failure,
        "provider_attempt_count": provider_attempts,
        "payload": payload,
    }


def _validate_query_row(
    value: object,
    *,
    fields: list[str],
    daily_volume_bound: bool,
) -> tuple[dict[str, Any], datetime | None]:
    row = _require_mapping(value, tuple(fields))
    rendered: dict[str, Any] = {}
    timestamp: datetime | None = None
    for field in fields:
        item = row[field]
        if field == "ts":
            timestamp = _parse_instant(item)
            if timestamp.second != 0 or timestamp.microsecond != 0:
                raise ValueError("query timestamp must align to minute")
            rendered[field] = item
        elif field in {"open", "high", "low", "close"}:
            if type(item) is not float or not math.isfinite(item) or item < 0:
                raise ValueError("invalid query price")
            rendered[field] = item
        else:
            volume = _require_int(
                item,
                minimum=0,
                maximum=_MAX_DAILY_VOLUME if daily_volume_bound else None,
            )
            rendered[field] = volume
    return rendered, timestamp


def _validate_query_payload(  # noqa: C901
    value: object, request: dict[str, Any]
) -> tuple[dict[str, Any], str]:
    timeframe = request["timeframe"]
    if timeframe == "1m":
        keys = ("request", "row_count", "months", "rows")
        payload_kind = "minute"
    elif timeframe == "1d":
        keys = (
            "request",
            "calculation_version",
            "adjustment_state",
            "row_count",
            "months",
            "rows",
        )
        payload_kind = "daily"
    else:
        keys = (
            "request",
            "calculation_version",
            "adjustment_state",
            "bucket_minutes",
            "row_count",
            "months",
            "rows",
        )
        payload_kind = "derived"
    payload = _require_mapping(value, keys)
    if _validate_query_request(payload["request"]) != request:
        raise ValueError("query payload request mismatch")
    row_count = _require_int(payload["row_count"], minimum=0, maximum=_MAX_QUERY_ROWS)
    if row_count > request["max_rows"]:
        raise ValueError("row_count exceeds max_rows")
    from_date = _parse_iso_date(request["from_date"])
    to_date = _parse_iso_date(request["to_date"])
    expected_months = _month_labels(from_date, to_date)
    raw_months = _require_list(payload["months"], minimum=1, maximum=_MAX_MONTHS)
    months = [_validate_month(item) for item in raw_months]
    if tuple(item["month"] for item in months) != expected_months:
        raise ValueError("query months do not match request")
    raw_rows = _require_list(payload["rows"], minimum=0, maximum=request["max_rows"])
    if len(raw_rows) != row_count:
        raise ValueError("query row_count does not match rows")
    rows: list[dict[str, Any]] = []
    timestamps: list[datetime] = []
    daily_volume_bound = payload_kind in {"daily", "derived"}
    for item in raw_rows:
        rendered, timestamp = _validate_query_row(
            item, fields=request["fields"], daily_volume_bound=daily_volume_bound
        )
        rows.append(rendered)
        if timestamp is not None:
            timestamps.append(timestamp)
    if "ts" in request["fields"]:
        start = datetime(
            from_date.year,
            from_date.month,
            from_date.day,
            tzinfo=_IST,
        ).astimezone(UTC)
        end_of_day_ist = datetime(
            to_date.year,
            to_date.month,
            to_date.day,
            23,
            59,
            59,
            999999,
            tzinfo=_IST,
        ).astimezone(UTC)
        end = end_of_day_ist + timedelta(microseconds=1)
        if any(not start <= timestamp < end for timestamp in timestamps):
            raise ValueError("query row timestamp outside requested window")
        if any(
            left >= right
            for left, right in zip(timestamps, timestamps[1:], strict=False)
        ):
            raise ValueError("query rows are not strictly ordered")
        if payload_kind == "daily":
            try:
                trade_dates = [
                    timestamp.astimezone(_IST).date() for timestamp in timestamps
                ]
            except OverflowError as exc:
                raise ValueError(
                    "query row timestamp outside supported IST calendar"
                ) from exc
            if len(set(trade_dates)) != len(trade_dates):
                raise ValueError("duplicate daily query trade date")
    any_uncovered = any(
        item["coverage_state"] not in {"VERIFIED", "PROVISIONAL"} for item in months
    )
    if any_uncovered and rows:
        raise ValueError("uncovered months cannot return rows")
    if payload_kind == "minute":
        return (
            {
                "request": request,
                "row_count": row_count,
                "months": months,
                "rows": rows,
            },
            payload_kind,
        )
    calculation_version = payload["calculation_version"]
    adjustment_state = payload["adjustment_state"]
    if adjustment_state != "raw":
        raise ValueError("unsupported adjustment state")
    if payload_kind == "daily":
        if calculation_version != DAILY_CALCULATION_VERSION:
            raise ValueError("unsupported daily calculation version")
        return (
            {
                "request": request,
                "calculation_version": calculation_version,
                "adjustment_state": adjustment_state,
                "row_count": row_count,
                "months": months,
                "rows": rows,
            },
            payload_kind,
        )
    bucket_minutes = _require_int(payload["bucket_minutes"], minimum=1, maximum=60)
    if (
        calculation_version != DERIVED_INTRADAY_CALCULATION_VERSION
        or bucket_minutes != DERIVED_BUCKET_MINUTES.get(timeframe)
    ):
        raise ValueError("invalid derived intraday payload")
    return (
        {
            "request": request,
            "calculation_version": calculation_version,
            "adjustment_state": adjustment_state,
            "bucket_minutes": bucket_minutes,
            "row_count": row_count,
            "months": months,
            "rows": rows,
        },
        payload_kind,
    )


def _validate_query_report(value: object) -> dict[str, Any]:  # noqa: C901
    report = _require_mapping(
        value,
        (
            "contract_version",
            "command",
            "status",
            "failure",
            "provider_attempt_count",
            "payload",
        ),
    )
    if report["contract_version"] != "v1" or report["command"] != "query":
        raise ValueError("unexpected query report envelope")
    status = _require_enum(report["status"], COMMAND_STATUSES)
    failure = _validate_failure(report["failure"])
    if (status == "SUCCEEDED") != (failure is None):
        raise ValueError("status and failure disagree")
    provider_attempts = _require_int(
        report["provider_attempt_count"], minimum=0, maximum=0
    )
    raw_payload = report["payload"]
    if raw_payload is None:
        allowed = _QUERY_TERMINAL_FAILURES.get(status)
        if (
            allowed is None
            or failure is None
            or failure["code"] not in allowed
            or any(
                failure[key] is not None
                for key in (
                    "run_failure_code",
                    "historical_fetch_code",
                    "failure_category",
                    "validation_reason",
                )
            )
            or failure["months"] != []
        ):
            raise ValueError("invalid terminal query report")
        return {
            "contract_version": "v1",
            "command": "query",
            "status": status,
            "failure": failure,
            "provider_attempt_count": provider_attempts,
            "payload": None,
        }
    if not isinstance(raw_payload, dict) or "request" not in raw_payload:
        raise ValueError("invalid query payload")
    request = _validate_query_request(raw_payload["request"])
    payload, payload_kind = _validate_query_payload(raw_payload, request)
    affected = [
        item["month"]
        for item in payload["months"]
        if item["coverage_state"] not in {"VERIFIED", "PROVISIONAL"}
    ]
    if not affected:
        valid_success = status == "SUCCEEDED" and failure is None
        valid_gap = (
            status == "INSUFFICIENT_EVIDENCE"
            and failure is not None
            and failure["code"] == "COVERAGE_INSUFFICIENT"
            and all(
                failure[key] is None
                for key in (
                    "run_failure_code",
                    "historical_fetch_code",
                    "failure_category",
                    "validation_reason",
                )
            )
            and bool(failure["months"])
            and set(failure["months"]).issubset(
                {item["month"] for item in payload["months"]}
            )
            and payload["row_count"] == 0
        )
        if not (valid_success or valid_gap):
            raise ValueError("query report status disagrees with payload")
    else:
        if not (
            status == "INSUFFICIENT_EVIDENCE"
            and failure is not None
            and failure["code"] == "COVERAGE_INSUFFICIENT"
            and all(
                failure[key] is None
                for key in (
                    "run_failure_code",
                    "historical_fetch_code",
                    "failure_category",
                    "validation_reason",
                )
            )
            and failure["months"] == affected
            and payload["row_count"] == 0
        ):
            raise ValueError("query coverage gap disagrees with report")
    if payload_kind == "minute":
        rendered_payload: dict[str, Any] = {
            "request": payload["request"],
            "row_count": payload["row_count"],
            "months": payload["months"],
            "rows": payload["rows"],
        }
    elif payload_kind == "daily":
        rendered_payload = {
            "request": payload["request"],
            "calculation_version": payload["calculation_version"],
            "adjustment_state": payload["adjustment_state"],
            "row_count": payload["row_count"],
            "months": payload["months"],
            "rows": payload["rows"],
        }
    else:
        rendered_payload = {
            "request": payload["request"],
            "calculation_version": payload["calculation_version"],
            "adjustment_state": payload["adjustment_state"],
            "bucket_minutes": payload["bucket_minutes"],
            "row_count": payload["row_count"],
            "months": payload["months"],
            "rows": payload["rows"],
        }
    return {
        "contract_version": "v1",
        "command": "query",
        "status": status,
        "failure": failure,
        "provider_attempt_count": provider_attempts,
        "payload": rendered_payload,
    }


def _load_validated_report(command: str) -> dict[str, Any]:
    raw = _load_raw_snapshot(command)
    try:
        if command == "coverage":
            return _validate_coverage_report(raw)
        return _validate_query_report(raw)
    except ValueError as exc:
        raise MarketDataError(f"MALFORMED_{command.upper()}_REPORT") from exc


def _parse_filter_mapping(
    query: Mapping[str, object] | None,
    allowed_keys: tuple[str, ...],
    error_code: str,
) -> dict[str, Any]:
    if query is None:
        return {}
    if not isinstance(query, Mapping):
        raise MarketDataError(error_code)
    if any(key not in allowed_keys for key in query):
        raise MarketDataError(error_code)
    parsed: dict[str, Any] = {}
    for key, raw_value in query.items():
        if type(raw_value) is not str:
            raise MarketDataError(error_code)
        parsed[key] = raw_value
    return parsed


def _validate_public_segment(value: str) -> str:
    if value not in SUPPORTED_SEGMENTS:
        raise MarketDataError("UNSUPPORTED_SEGMENT")
    return value


def _validate_public_symbol(value: str) -> str:
    if _SYMBOL.fullmatch(value) is None:
        raise MarketDataError("INVALID_SYMBOL")
    return value


def _validate_public_date(value: str) -> date:
    if _ISO_DATE_RE.fullmatch(value) is None:
        raise MarketDataError("INVALID_DATE")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise MarketDataError("INVALID_DATE") from exc
    if parsed.isoformat() != value:
        raise MarketDataError("INVALID_DATE")
    return parsed


def _validate_public_range(from_date: date, to_date: date) -> None:
    if from_date < _MIN_DATE:
        raise MarketDataError("UNSUPPORTED_DATE")
    if from_date > to_date:
        raise MarketDataError("INVALID_DATE_RANGE")
    if _month_label_count(from_date, to_date) > _MAX_MONTHS:
        raise MarketDataError("DATE_RANGE_TOO_WIDE")


def _parse_common_filters(raw: dict[str, str]) -> dict[str, Any]:
    parsed: dict[str, Any] = {}
    if "segment" in raw:
        parsed["segment"] = _validate_public_segment(raw["segment"])
    if "symbol" in raw:
        parsed["symbol"] = _validate_public_symbol(raw["symbol"])
    from_date: date | None = None
    to_date: date | None = None
    if "from_date" in raw:
        from_date = _validate_public_date(raw["from_date"])
        parsed["from_date"] = from_date.isoformat()
    if "to_date" in raw:
        to_date = _validate_public_date(raw["to_date"])
        parsed["to_date"] = to_date.isoformat()
    if from_date is not None and to_date is not None:
        _validate_public_range(from_date, to_date)
    elif (from_date is not None and from_date < _MIN_DATE) or (
        to_date is not None and to_date < _MIN_DATE
    ):
        raise MarketDataError("UNSUPPORTED_DATE")
    return parsed


def _parse_coverage_filters(
    query: Mapping[str, object] | None,
) -> dict[str, Any]:
    raw = _parse_filter_mapping(
        query, _COVERAGE_REQUEST_KEYS, "INVALID_COVERAGE_REQUEST"
    )
    if not raw:
        return {}
    return _parse_common_filters(raw)


def _parse_fields_filter(value: str) -> list[str]:
    parts = value.split(",")
    if (
        not parts
        or any(part not in CANDLE_FIELDS for part in parts)
        or len(set(parts)) != len(parts)
    ):
        raise MarketDataError("INVALID_FIELDS")
    declaration_order = {name: index for index, name in enumerate(CANDLE_FIELDS)}
    if sorted(parts, key=declaration_order.__getitem__) != parts:
        raise MarketDataError("INVALID_FIELDS")
    return parts


def _parse_max_rows_filter(value: str, timeframe: str | None) -> int:
    if re.fullmatch(r"[0-9]{1,5}", value) is None:
        raise MarketDataError("INVALID_MAX_ROWS")
    max_rows = int(value)
    if not 1 <= max_rows <= _MAX_QUERY_ROWS:
        raise MarketDataError("INVALID_MAX_ROWS")
    if timeframe == "1d" and max_rows > _MAX_DAILY_QUERY_ROWS:
        raise MarketDataError("QUERY_BOUNDS_EXCEEDED")
    return max_rows


def _parse_query_filters(query: Mapping[str, object] | None) -> dict[str, Any]:
    raw = _parse_filter_mapping(query, _QUERY_REQUEST_KEYS, "INVALID_QUERY_REQUEST")
    if not raw:
        return {}
    parsed = _parse_common_filters(raw)
    timeframe: str | None = None
    if "timeframe" in raw:
        value = raw["timeframe"]
        if value not in SUPPORTED_TIMEFRAMES:
            raise MarketDataError("UNSUPPORTED_TIMEFRAME")
        timeframe = value
        parsed["timeframe"] = value
    if "fields" in raw:
        parsed["fields"] = _parse_fields_filter(raw["fields"])
    if "max_rows" in raw:
        parsed["max_rows"] = _parse_max_rows_filter(raw["max_rows"], timeframe)
    return parsed


def _merged_request_error(
    merged: dict[str, Any], *, validator: Any, request_error_code: str
) -> MarketDataError:
    if validator is _validate_query_request and (
        merged.get("timeframe") == "1d"
        and isinstance(merged.get("max_rows"), int)
        and merged["max_rows"] > _MAX_DAILY_QUERY_ROWS
    ):
        return MarketDataError("QUERY_BOUNDS_EXCEEDED")
    try:
        from_date = _parse_iso_date(merged.get("from_date"))
        to_date = _parse_iso_date(merged.get("to_date"))
    except ValueError:
        return MarketDataError(request_error_code)
    if from_date < _MIN_DATE:
        return MarketDataError("UNSUPPORTED_DATE")
    if from_date > to_date:
        return MarketDataError("INVALID_DATE_RANGE")
    if _month_label_count(from_date, to_date) > _MAX_MONTHS:
        return MarketDataError("DATE_RANGE_TOO_WIDE")
    return MarketDataError(request_error_code)


def _merge_and_match_request(
    snapshot_request: object,
    filters: dict[str, Any],
    *,
    validator: Any,
    mismatch_code: str,
    request_error_code: str,
) -> None:
    current = validator(snapshot_request)
    merged = {**current, **filters}
    try:
        validated = validator(merged)
    except ValueError as exc:
        raise _merged_request_error(
            merged,
            validator=validator,
            request_error_code=request_error_code,
        ) from exc
    if validated != current:
        raise MarketDataError(mismatch_code)


def load_coverage_report(
    query: Mapping[str, object] | None = None,
) -> dict[str, Any]:
    """Load the retained coverage snapshot, optionally matching a strict filter."""
    try:
        filters = _parse_coverage_filters(query)
        report = _load_validated_report("coverage")
        if filters:
            payload = report["payload"]
            if payload is None:
                raise MarketDataError("COVERAGE_NOT_RETAINED")
            _merge_and_match_request(
                payload["request"],
                filters,
                validator=_validate_coverage_request,
                mismatch_code="COVERAGE_NOT_RETAINED",
                request_error_code="INVALID_COVERAGE_REQUEST",
            )
        return _available(report)
    except MarketDataError as exc:
        return _unavailable(exc.code)


def load_query_report(
    query: Mapping[str, object] | None = None,
) -> dict[str, Any]:
    """Load the retained query snapshot, optionally matching a strict filter."""
    try:
        filters = _parse_query_filters(query)
        report = _load_validated_report("query")
        if filters:
            payload = report["payload"]
            if payload is None:
                raise MarketDataError("QUERY_NOT_RETAINED")
            _merge_and_match_request(
                payload["request"],
                filters,
                validator=_validate_query_request,
                mismatch_code="QUERY_NOT_RETAINED",
                request_error_code="INVALID_QUERY_REQUEST",
            )
        return _available(report)
    except MarketDataError as exc:
        return _unavailable(exc.code)


def is_request_error_code(code: str | None) -> bool:
    return code in _REQUEST_ERROR_CODES


__all__ = [
    "CANDLE_FIELDS",
    "COMMAND_STATUSES",
    "COVERAGE_STATES",
    "DAILY_CALCULATION_VERSION",
    "DERIVED_BUCKET_MINUTES",
    "DERIVED_INTRADAY_CALCULATION_VERSION",
    "FAILURE_CATEGORIES",
    "FAILURE_CODES",
    "HISTORICAL_FETCH_CODES",
    "MarketDataError",
    "RUN_FAILURE_CODES",
    "SUPPORTED_SEGMENTS",
    "SUPPORTED_TIMEFRAMES",
    "VALIDATION_REASONS",
    "is_request_error_code",
    "load_coverage_report",
    "load_query_report",
    "redact_private_text",
    "sanitize_public_json",
]
