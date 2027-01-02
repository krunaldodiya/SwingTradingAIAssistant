"""Bounded Phase 7C-2 job contracts, previews, confirmation and queue access."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import json
import math
import re
import secrets
import time
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any

import redis
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .evaluation_source import (
    BACKTEST_CASH_MAX,
    BACKTEST_CASH_MIN,
    BACKTEST_CASH_PRESETS,
    BACKTEST_COST_BPS_MAX,
    BACKTEST_COST_BPS_MIN,
    BACKTEST_DEFAULT_CASH_INR,
    BACKTEST_DEFAULT_COST_BPS,
    BACKTEST_DEFAULT_EXECUTION_MODE,
    BACKTEST_LOCAL_EXECUTION_MODE,
    BACKTEST_LOCAL_UNWIRED_REASON,
    BACKTEST_MAX_DATE,
    BACKTEST_MAX_PROFILES,
    BACKTEST_MAX_SPAN_DAYS,
    BACKTEST_MIN_DATE,
    BACKTEST_PROFILES,
    LOCAL_ENGINE_SLICE1_CAPITAL_INR,
    LOCAL_ENGINE_SLICE1_WINDOW_END,
    LOCAL_ENGINE_SLICE1_WINDOW_START,
    LOCAL_ENGINE_SUPPORTED_COST_BPS,
    BacktestProfileError,
    backtest_profile_registry,
    resolve_backtest_profile,
)
from .market_data_source import redact_private_text, sanitize_public_json
from .models import JobAuditEvent, ResearchJob
from .session_source import _SYMBOL

EXECUTION_MODE = BACKTEST_DEFAULT_EXECUTION_MODE
SUPPORTED_PROFILES = ("NIFTY_50", "NIFTY_NEXT_50", "NIFTY_100", "NIFTY_200")
SUPPORTED_TIMEFRAMES = ("1m", "3m", "5m", "15m", "30m", "1h", "1d")
SUPPORTED_SEGMENTS = ("NSE_EQ",)
MIN_SUPPORTED_DATE = date(2022, 1, 1)
MAX_TOUCHED_MONTHS = 12
MAX_TOKEN_LENGTH = 2048
MAX_PARAM_VALUE_LENGTH = 128
_SIGNING_DOMAIN = "v1"
_ISO_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_TOKEN_PAYLOAD_KEYS = frozenset(
    {
        "v",
        "owner",
        "operation",
        "idempotency_key",
        "params_hash",
        "exp",
        "nonce",
    }
)

OPERATION_LABELS: dict[str, str] = {
    ResearchJob.Operation.COVERAGE_REFRESH.value: "Coverage refresh",
    ResearchJob.Operation.BOUNDED_SCAN.value: "Bounded scan",
    ResearchJob.Operation.CUSTOM_RESEARCH.value: "Custom research",
    ResearchJob.Operation.BOUNDED_DOWNLOAD.value: "Bounded download",
    ResearchJob.Operation.BACKTEST_RUN.value: "Backtest run",
}
OPERATION_PROVIDER_IMPACT: dict[str, bool] = {
    ResearchJob.Operation.COVERAGE_REFRESH.value: False,
    ResearchJob.Operation.BOUNDED_SCAN.value: True,
    ResearchJob.Operation.CUSTOM_RESEARCH.value: True,
    ResearchJob.Operation.BOUNDED_DOWNLOAD.value: True,
    ResearchJob.Operation.BACKTEST_RUN.value: False,
}
OPERATION_DESCRIPTIONS: dict[str, str] = {
    ResearchJob.Operation.COVERAGE_REFRESH.value: (
        "Inspect the retained coverage snapshot read-only with no provider call."
    ),
    ResearchJob.Operation.BOUNDED_SCAN.value: (
        "Allowlisted universe profile over a bounded date window up to 12 months."
    ),
    ResearchJob.Operation.CUSTOM_RESEARCH.value: (
        "Allowlisted NSE_EQ symbol research over a bounded date window up to 12 months."
    ),
    ResearchJob.Operation.BOUNDED_DOWNLOAD.value: (
        "Allowlisted NSE_EQ symbol download over a bounded date window up to 12 months."
    ),
    ResearchJob.Operation.BACKTEST_RUN.value: (
        "Bounded retained sandboxed fixture backtest replay with allowlisted multi-profile, cash and cost bounds."
    ),
}
_OPERATION_REQUIRED_KEYS: dict[str, frozenset[str]] = {
    ResearchJob.Operation.COVERAGE_REFRESH.value: frozenset(),
    ResearchJob.Operation.BOUNDED_SCAN.value: frozenset(
        {"profile", "from_date", "to_date"}
    ),
    ResearchJob.Operation.CUSTOM_RESEARCH.value: frozenset(
        {"symbol", "from_date", "to_date", "timeframe"}
    ),
    ResearchJob.Operation.BOUNDED_DOWNLOAD.value: frozenset(
        {"symbol", "from_date", "to_date"}
    ),
    ResearchJob.Operation.BACKTEST_RUN.value: frozenset(
        {"profiles", "from_date", "to_date"}
    ),
}
_OPERATION_OPTIONAL_KEYS: dict[str, frozenset[str]] = {
    ResearchJob.Operation.COVERAGE_REFRESH.value: frozenset(),
    ResearchJob.Operation.BOUNDED_SCAN.value: frozenset(),
    ResearchJob.Operation.CUSTOM_RESEARCH.value: frozenset({"segment"}),
    ResearchJob.Operation.BOUNDED_DOWNLOAD.value: frozenset({"segment"}),
    ResearchJob.Operation.BACKTEST_RUN.value: frozenset(
        {"starting_cash_inr", "cost_bps"}
    ),
}


class JobValidationError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(code)


class JobConflict(Exception):
    def __init__(
        self, code: str, message: str, existing_job: ResearchJob | None = None
    ) -> None:
        self.code = code
        self.message = message
        self.existing_job = existing_job
        super().__init__(code)


class JobQueueUnavailable(Exception):
    def __init__(self, existing_job: ResearchJob | None = None) -> None:
        self.existing_job = existing_job
        super().__init__("QUEUE_UNAVAILABLE")


class JobNotFound(Exception):
    pass


class JobEngineUnavailable(Exception):
    def __init__(
        self,
        code: str = BACKTEST_LOCAL_UNWIRED_REASON,
        message: str = (
            "Local backtest engine execution is not wired in this build; "
            "no fixture fallback was executed."
        ),
    ) -> None:
        self.code = code
        self.message = message
        super().__init__(code)


def configured_backtest_execution_mode() -> str:
    if bool(getattr(settings, "SWING_WEB_LOCAL_BACKTEST_ENABLED", False)):
        return BACKTEST_LOCAL_EXECUTION_MODE
    return EXECUTION_MODE


def _execution_mode_for(operation: str) -> str:
    if operation == ResearchJob.Operation.BACKTEST_RUN.value:
        return configured_backtest_execution_mode()
    return EXECUTION_MODE


def ensure_backtest_execution_available() -> None:
    """Validate mode-level availability; LOCAL_ENGINE wiring fails at execution.

    The feature flag defaults to false and keeps SANDBOXED_FIXTURE as the safe
    default. When explicitly enabled, validated LOCAL_ENGINE jobs run in an
    isolated subprocess and report concrete execution errors instead of
    falling back to fixture data.
    """
    mode = configured_backtest_execution_mode()
    if mode not in {BACKTEST_DEFAULT_EXECUTION_MODE, BACKTEST_LOCAL_EXECUTION_MODE}:
        raise JobEngineUnavailable(
            "LOCAL_ENGINE_DISABLED", "Unsupported execution mode."
        )


def sanitize_text(value: object, *, limit: int = 500) -> str:
    if value is None:
        return ""
    text = redact_private_text(str(value))
    return text[:limit]


def _safe_json_dict(value: object) -> dict[str, Any]:
    try:
        sanitized = sanitize_public_json(value)
    except Exception:
        return {}
    return sanitized if isinstance(sanitized, dict) else {}


def _iso_datetime(value: datetime | None) -> str | None:
    if value is None:
        return None
    return (
        value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
    )


def _canonical_json(value: object) -> str:
    return json.dumps(
        value,
        ensure_ascii=True,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _parse_iso_date(value: object, *, code: str = "INVALID_DATE") -> date:
    if type(value) is not str or _ISO_DATE_RE.fullmatch(value) is None:
        raise JobValidationError(code, "A valid ISO date is required.")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise JobValidationError(code, "A valid ISO date is required.") from exc
    if parsed.isoformat() != value:
        raise JobValidationError(code, "A valid ISO date is required.")
    return parsed


def _month_label_count(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month + 1


def _validate_date_bounds(from_value: object, to_value: object) -> tuple[str, str]:
    from_date = _parse_iso_date(from_value)
    to_date = _parse_iso_date(to_value)
    if from_date < MIN_SUPPORTED_DATE:
        raise JobValidationError(
            "UNSUPPORTED_DATE", "Request dates must start on or after 2022-01-01."
        )
    if from_date > to_date:
        raise JobValidationError(
            "INVALID_DATE_RANGE", "from_date must not be after to_date."
        )
    if _month_label_count(from_date, to_date) > MAX_TOUCHED_MONTHS:
        raise JobValidationError(
            "DATE_RANGE_TOO_WIDE", "Request spans more than 12 touched months."
        )
    return from_date.isoformat(), to_date.isoformat()


def _require_string_parameters(parameters: dict[str, Any]) -> dict[str, str]:
    if any(type(key) is not str for key in parameters):
        raise JobValidationError(
            "INVALID_PARAMETERS", "Parameter keys must be strings."
        )
    cleaned: dict[str, str] = {}
    for key, value in parameters.items():
        if type(value) is not str or len(value) > MAX_PARAM_VALUE_LENGTH or not value:
            raise JobValidationError(
                "INVALID_PARAMETERS", "Parameter values must be bounded strings."
            )
        cleaned[key] = value
    return cleaned


def _parse_backtest_int(
    value: object,
    *,
    default: int,
    minimum: int,
    maximum: int,
    code: str,
    message: str,
) -> int:
    if value is None:
        return default
    if type(value) is str and re.fullmatch(r"[0-9]{1,12}", value):
        parsed = int(value)
    elif type(value) is int and type(value) is not bool:
        parsed = value
    else:
        raise JobValidationError(code, message)
    if not minimum <= parsed <= maximum:
        raise JobValidationError(code, message)
    return parsed


def _validate_backtest_cash(value: object) -> int:
    return _parse_backtest_int(
        value,
        default=BACKTEST_DEFAULT_CASH_INR,
        minimum=BACKTEST_CASH_MIN,
        maximum=BACKTEST_CASH_MAX,
        code="INVALID_STARTING_CASH",
        message=(
            f"starting_cash_inr must be an integer between {BACKTEST_CASH_MIN} "
            f"and {BACKTEST_CASH_MAX}."
        ),
    )


def _validate_backtest_profiles(value: object) -> list[str]:
    if not isinstance(value, list):
        raise JobValidationError(
            "INVALID_PROFILES", "profiles must be a bounded non-empty list."
        )
    if not 1 <= len(value) <= BACKTEST_MAX_PROFILES:
        raise JobValidationError(
            "INVALID_PROFILES",
            f"profiles must contain between 1 and {BACKTEST_MAX_PROFILES} entries.",
        )
    seen_raw: set[str] = set()
    selected: list[str] = []
    seen_canonical: set[str] = set()
    local_mode = configured_backtest_execution_mode() == BACKTEST_LOCAL_EXECUTION_MODE
    for raw_profile in value:
        if type(raw_profile) is not str:
            raise JobValidationError(
                "INVALID_PROFILES", "profiles entries must be strings."
            )
        if raw_profile in seen_raw:
            raise JobValidationError(
                "INVALID_PROFILES", "profiles must not contain duplicates."
            )
        seen_raw.add(raw_profile)
        if raw_profile not in BACKTEST_PROFILES:
            raise JobValidationError("INVALID_PROFILE", "Unsupported backtest profile.")
        try:
            entry = resolve_backtest_profile(raw_profile)
        except BacktestProfileError as exc:
            raise JobValidationError("INVALID_PROFILE", exc.message) from None
        canonical = entry["canonical_profile"]
        if local_mode and (canonical is None or not entry["local_engine_supported"]):
            raise JobValidationError(
                "UNSUPPORTED_PROFILE",
                (
                    f"Profile {raw_profile} is not supported for LOCAL_ENGINE "
                    f"execution ({entry['reason'] or 'capability unavailable'})."
                ),
            )
        dedupe_key = canonical if canonical is not None else raw_profile
        if dedupe_key in seen_canonical:
            # Deduplicate aliases after canonical normalization. The first
            # requested web profile token is retained for fixture selection.
            continue
        seen_canonical.add(dedupe_key)
        selected.append(raw_profile)
    return [profile for profile in BACKTEST_PROFILES if profile in selected]


def _validate_backtest_parameters(parameters: dict[str, Any]) -> dict[str, Any]:
    if any(type(key) is not str for key in parameters):
        raise JobValidationError(
            "INVALID_PARAMETERS", "Parameter keys must be strings."
        )
    required = _OPERATION_REQUIRED_KEYS[ResearchJob.Operation.BACKTEST_RUN.value]
    allowed = (
        required | _OPERATION_OPTIONAL_KEYS[ResearchJob.Operation.BACKTEST_RUN.value]
    )
    keys = frozenset(parameters)
    if not required <= keys:
        raise JobValidationError(
            "INVALID_PARAMETERS", "Missing required parameter for this operation."
        )
    if not keys <= allowed:
        raise JobValidationError(
            "INVALID_PARAMETERS", "Unexpected parameter for this operation."
        )
    profiles = _validate_backtest_profiles(parameters["profiles"])
    from_raw = parameters["from_date"]
    to_raw = parameters["to_date"]
    if type(from_raw) is not str or type(to_raw) is not str:
        raise JobValidationError("INVALID_DATE", "A valid ISO date is required.")
    try:
        from_date = _parse_iso_date(from_raw)
        to_date = _parse_iso_date(to_raw)
    except ValueError as exc:
        raise JobValidationError(
            "INVALID_DATE", "A valid ISO date is required."
        ) from exc
    if from_date < BACKTEST_MIN_DATE or to_date > BACKTEST_MAX_DATE:
        raise JobValidationError(
            "UNSUPPORTED_DATE",
            (
                "Backtest dates must be between "
                f"{BACKTEST_MIN_DATE.isoformat()} and {BACKTEST_MAX_DATE.isoformat()}."
            ),
        )
    if from_date >= to_date:
        raise JobValidationError(
            "INVALID_DATE_RANGE", "from_date must be before to_date."
        )
    if (to_date - from_date).days > BACKTEST_MAX_SPAN_DAYS:
        raise JobValidationError(
            "DATE_RANGE_TOO_WIDE", "Backtest range exceeds the bounded 15-year span."
        )
    starting_cash = _validate_backtest_cash(parameters.get("starting_cash_inr"))
    cost_bps = _parse_backtest_int(
        parameters.get("cost_bps"),
        default=BACKTEST_DEFAULT_COST_BPS,
        minimum=BACKTEST_COST_BPS_MIN,
        maximum=BACKTEST_COST_BPS_MAX,
        code="INVALID_COST_BPS",
        message="cost_bps must be an integer within the bounded range.",
    )
    if configured_backtest_execution_mode() == BACKTEST_LOCAL_EXECUTION_MODE:
        _validate_local_backtest_domain(from_date, to_date, starting_cash, cost_bps)
    return {
        "profiles": profiles,
        "from_date": from_date.isoformat(),
        "to_date": to_date.isoformat(),
        "starting_cash_inr": starting_cash,
        "cost_bps": cost_bps,
    }


def _validate_local_backtest_domain(
    from_date: date,
    to_date: date,
    starting_cash: int,
    cost_bps: int,
) -> None:
    if (
        from_date.isoformat() != LOCAL_ENGINE_SLICE1_WINDOW_START
        or to_date.isoformat() != LOCAL_ENGINE_SLICE1_WINDOW_END
    ):
        raise JobValidationError(
            "INVALID_PARAMETERS",
            (
                "LOCAL_ENGINE in this build supports from_date "
                f"{LOCAL_ENGINE_SLICE1_WINDOW_START} and to_date "
                f"{LOCAL_ENGINE_SLICE1_WINDOW_END}."
            ),
        )
    if starting_cash != LOCAL_ENGINE_SLICE1_CAPITAL_INR:
        raise JobValidationError(
            "INVALID_PARAMETERS",
            (
                "LOCAL_ENGINE in this build supports starting_cash_inr "
                f"{LOCAL_ENGINE_SLICE1_CAPITAL_INR}."
            ),
        )
    if cost_bps not in LOCAL_ENGINE_SUPPORTED_COST_BPS:
        raise JobValidationError(
            "INVALID_PARAMETERS",
            (
                "LOCAL_ENGINE supports cost_bps "
                f"{LOCAL_ENGINE_SUPPORTED_COST_BPS[0]} or "
                f"{LOCAL_ENGINE_SUPPORTED_COST_BPS[1]}."
            ),
        )


def validate_operation_parameters(  # noqa: C901
    operation: object, parameters: object
) -> tuple[str, dict[str, Any]]:
    if type(operation) is not str or operation not in OPERATION_LABELS:
        raise JobValidationError("INVALID_OPERATION", "Unsupported job operation.")
    if not isinstance(parameters, dict):
        raise JobValidationError(
            "INVALID_PARAMETERS", "parameters must be a JSON object."
        )
    if operation == ResearchJob.Operation.BACKTEST_RUN.value:
        return operation, _validate_backtest_parameters(parameters)
    values = _require_string_parameters(parameters)
    required = _OPERATION_REQUIRED_KEYS[operation]
    allowed = required | _OPERATION_OPTIONAL_KEYS[operation]
    keys = frozenset(values)
    if not required <= keys:
        raise JobValidationError(
            "INVALID_PARAMETERS", "Missing required parameter for this operation."
        )
    if not keys <= allowed:
        raise JobValidationError(
            "INVALID_PARAMETERS", "Unexpected parameter for this operation."
        )
    if operation == ResearchJob.Operation.COVERAGE_REFRESH.value:
        return operation, {}
    if operation == ResearchJob.Operation.BOUNDED_SCAN.value:
        profile = values["profile"]
        if profile not in SUPPORTED_PROFILES:
            raise JobValidationError("INVALID_PROFILE", "Unsupported scan profile.")
        from_date, to_date = _validate_date_bounds(
            values["from_date"], values["to_date"]
        )
        return operation, {
            "profile": profile,
            "from_date": from_date,
            "to_date": to_date,
        }
    segment = values.get("segment", "NSE_EQ")
    if segment not in SUPPORTED_SEGMENTS:
        raise JobValidationError("UNSUPPORTED_SEGMENT", "Only NSE_EQ is supported.")
    symbol = values["symbol"]
    if _SYMBOL.fullmatch(symbol) is None:
        raise JobValidationError("INVALID_SYMBOL", "Invalid NSE equity symbol.")
    from_date, to_date = _validate_date_bounds(values["from_date"], values["to_date"])
    if operation == ResearchJob.Operation.CUSTOM_RESEARCH.value:
        timeframe = values["timeframe"]
        if timeframe not in SUPPORTED_TIMEFRAMES:
            raise JobValidationError(
                "UNSUPPORTED_TIMEFRAME", "Unsupported research timeframe."
            )
        return operation, {
            "segment": segment,
            "symbol": symbol,
            "from_date": from_date,
            "to_date": to_date,
            "timeframe": timeframe,
        }
    return operation, {
        "segment": segment,
        "symbol": symbol,
        "from_date": from_date,
        "to_date": to_date,
    }


def build_impact_preview(operation: str, parameters: dict[str, Any]) -> dict[str, Any]:
    provider_impact = OPERATION_PROVIDER_IMPACT[operation]
    if operation == ResearchJob.Operation.COVERAGE_REFRESH.value:
        summary = (
            "Reads the retained coverage snapshot only; no provider request, "
            "engine execution or market write occurs."
        )
        provider_effect = "none_retained_snapshot_read_only"
    elif operation == ResearchJob.Operation.BACKTEST_RUN.value:
        if _execution_mode_for(operation) == BACKTEST_LOCAL_EXECUTION_MODE:
            summary = (
                "Validated LOCAL_ENGINE execution runs in an isolated local "
                "subprocess worker with job-parameter binding, strict envelope "
                "validation and worker lease/cancellation checks; no fixture fallback, "
                "provider HTTP call, broker action, order or GTT change occurs."
            )
            provider_effect = "local_engine_isolated_worker"
        else:
            summary = (
                "Replays a bounded retained SANDBOXED_FIXTURE backtest report; no "
                "live engine execution, provider HTTP call, broker action, order or "
                "GTT change occurs."
            )
            provider_effect = "none_sandboxed_fixture_replay"
    else:
        summary = (
            "Requires explicit provider-impact confirmation. This web build runs "
            "the deterministic SANDBOXED_FIXTURE adapter only; no live provider "
            "HTTP call, broker action, order or GTT change is made."
        )
        provider_effect = "confirmation_required_sandboxed_fixture_only"
    return {
        "operation": operation,
        "operation_label": OPERATION_LABELS[operation],
        "provider_impact": provider_impact,
        "provider_effect": provider_effect,
        "confirmation_required": provider_impact,
        "execution_mode": _execution_mode_for(operation),
        "live_provider_calls": 0,
        "summary": summary,
        "bounded_scope": dict(parameters),
    }


def compute_idempotency_key(
    owner_id: int, operation: str, parameters: dict[str, Any]
) -> str:
    message = (
        f"v1\nowner={owner_id}\noperation={operation}\n"
        f"parameters={_canonical_json(parameters)}"
    )
    return hmac.new(
        str(settings.SECRET_KEY).encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    if re.fullmatch(r"[A-Za-z0-9_-]+", value) is None:
        raise ValueError("invalid base64url")
    padded = value + "=" * ((4 - len(value) % 4) % 4)
    return base64.b64decode(padded, altchars=b"-_", validate=True)


def _token_signature(payload_b64: str) -> bytes:
    return hmac.new(
        str(settings.SECRET_KEY).encode("utf-8"),
        f"{_SIGNING_DOMAIN}.{payload_b64}".encode("ascii"),
        hashlib.sha256,
    ).digest()


def _token_payload_hash(parameters: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(parameters).encode("utf-8")).hexdigest()


def issue_confirmation_token(
    owner_id: int,
    operation: str,
    parameters: dict[str, Any],
    *,
    now: float | None = None,
) -> tuple[str, str, datetime]:
    ttl = int(getattr(settings, "SWING_WEB_JOB_CONFIRMATION_TTL_SECONDS", 600))
    issued_at = time.time() if now is None else float(now)
    expires_epoch = int(issued_at) + ttl
    payload = {
        "v": 1,
        "owner": owner_id,
        "operation": operation,
        "idempotency_key": compute_idempotency_key(owner_id, operation, parameters),
        "params_hash": _token_payload_hash(parameters),
        "exp": expires_epoch,
        "nonce": secrets.token_urlsafe(12),
    }
    payload_b64 = _b64url_encode(_canonical_json(payload).encode("utf-8"))
    signature = _b64url_encode(_token_signature(payload_b64))
    token = f"{payload_b64}.{signature}"
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = datetime.fromtimestamp(expires_epoch, tz=UTC)
    return token, token_hash, expires_at


def _reject_token_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def verify_confirmation_token(
    token: object,
    owner_id: int,
    operation: str,
    parameters: dict[str, Any],
    *,
    now: float | None = None,
) -> str:
    if token is None or token == "":
        raise JobValidationError(
            "CONFIRMATION_REQUIRED",
            "Explicit provider-impact confirmation token is required.",
        )
    if type(token) is not str or len(token) > MAX_TOKEN_LENGTH:
        raise JobValidationError(
            "CONFIRMATION_INVALID", "Confirmation token is invalid."
        )
    parts = token.split(".")
    if len(parts) != 2 or not all(parts):
        raise JobValidationError(
            "CONFIRMATION_INVALID", "Confirmation token is invalid."
        )
    payload_b64, signature_b64 = parts
    try:
        signature = _b64url_decode(signature_b64)
        expected = _token_signature(payload_b64)
    except (ValueError, UnicodeError) as exc:
        raise JobValidationError(
            "CONFIRMATION_INVALID", "Confirmation token is invalid."
        ) from exc
    if len(signature) != len(expected) or not hmac.compare_digest(signature, expected):
        raise JobValidationError(
            "CONFIRMATION_INVALID", "Confirmation token is invalid."
        )
    try:
        raw_payload = _b64url_decode(payload_b64).decode("utf-8")
        payload = json.loads(
            raw_payload,
            object_pairs_hook=_reject_token_duplicate_keys,
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)),
            parse_float=lambda value: (_ for _ in ()).throw(ValueError(value)),
        )
    except (ValueError, UnicodeError, RecursionError, json.JSONDecodeError) as exc:
        raise JobValidationError(
            "CONFIRMATION_INVALID", "Confirmation token is invalid."
        ) from exc
    if not isinstance(payload, dict) or frozenset(payload) != _TOKEN_PAYLOAD_KEYS:
        raise JobValidationError(
            "CONFIRMATION_INVALID", "Confirmation token is invalid."
        )
    expected_idempotency = compute_idempotency_key(owner_id, operation, parameters)
    if (
        type(payload["v"]) is not int
        or payload["v"] != 1
        or type(payload["owner"]) is not int
        or payload["owner"] != owner_id
        or type(payload["operation"]) is not str
        or payload["operation"] != operation
        or type(payload["idempotency_key"]) is not str
        or not hmac.compare_digest(payload["idempotency_key"], expected_idempotency)
        or type(payload["params_hash"]) is not str
        or not hmac.compare_digest(
            payload["params_hash"], _token_payload_hash(parameters)
        )
        or type(payload["exp"]) is not int
        or type(payload["nonce"]) is not str
        or not 1 <= len(payload["nonce"]) <= 64
    ):
        raise JobValidationError(
            "CONFIRMATION_INVALID", "Confirmation token is invalid."
        )
    current = time.time() if now is None else float(now)
    if payload["exp"] <= int(current):
        raise JobValidationError(
            "CONFIRMATION_EXPIRED",
            "Confirmation token has expired. Preview the operation again.",
        )
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def log_job_audit_event(
    job: ResearchJob,
    event_type: str,
    *,
    actor: Any = None,
    details: Mapping[str, Any] | None = None,
) -> JobAuditEvent:
    safe_details = _safe_json_dict(dict(details or {}))
    return JobAuditEvent.objects.create(
        job=job,
        actor=actor,
        event_type=event_type,
        details=safe_details,
    )


def serialize_audit_event(event: JobAuditEvent) -> dict[str, Any]:
    actor_name = None
    if event.actor is not None:
        actor_name = sanitize_text(event.actor.get_username(), limit=150)
    return {
        "id": str(event.id),
        "event_type": event.event_type,
        "actor": actor_name,
        "details": _safe_json_dict(event.details),
        "created_at": _iso_datetime(event.created_at),
    }


def job_reference(job: ResearchJob) -> dict[str, Any]:
    return {
        "id": str(job.id),
        "operation": job.operation,
        "status": job.status,
        "progress_percent": int(job.progress_percent),
        "provider_impact": bool(job.provider_impact),
        "execution_mode": job.execution_mode,
        "created_at": _iso_datetime(job.created_at),
    }


def serialize_job(job: ResearchJob, *, include_events: bool = False) -> dict[str, Any]:
    try:
        operation_label = ResearchJob.Operation(job.operation).label
    except ValueError:
        operation_label = "Unknown operation"
    data: dict[str, Any] = {
        "id": str(job.id),
        "operation": job.operation,
        "operation_label": operation_label,
        "status": job.status,
        "parameters": _safe_json_dict(job.parameters),
        "idempotency_key": sanitize_text(job.idempotency_key, limit=64),
        "impact_preview": _safe_json_dict(job.impact_preview),
        "provider_impact": bool(job.provider_impact),
        "confirmation_required": bool(job.provider_impact),
        "confirmed_at": _iso_datetime(job.confirmed_at),
        "progress_percent": int(job.progress_percent),
        "progress_message": sanitize_text(job.progress_message, limit=240),
        "cancel_requested": bool(job.cancel_requested),
        "attempt_count": int(job.attempt_count),
        "worker_id": sanitize_text(job.worker_id, limit=128),
        "lease_expires_at": _iso_datetime(job.lease_expires_at),
        "result_summary": _safe_json_dict(job.result_summary),
        "error_code": sanitize_text(job.error_code, limit=64),
        "error_message": sanitize_text(job.error_message, limit=500),
        "execution_mode": job.execution_mode,
        "created_at": _iso_datetime(job.created_at),
        "started_at": _iso_datetime(job.started_at),
        "finished_at": _iso_datetime(job.finished_at),
        "updated_at": _iso_datetime(job.updated_at),
    }
    if include_events:
        events = (
            JobAuditEvent.objects.filter(job=job)
            .select_related("actor")
            .order_by("created_at", "id")
        )
        data["audit_events"] = [serialize_audit_event(event) for event in events]
    return data


def operations_metadata() -> list[dict[str, Any]]:
    return [
        {
            "key": operation,
            "label": OPERATION_LABELS[operation],
            "provider_impact": OPERATION_PROVIDER_IMPACT[operation],
            "confirmation_required": OPERATION_PROVIDER_IMPACT[operation],
            "description": OPERATION_DESCRIPTIONS[operation],
            "profiles": list(SUPPORTED_PROFILES)
            if operation == ResearchJob.Operation.BOUNDED_SCAN.value
            else [],
            "timeframes": list(SUPPORTED_TIMEFRAMES)
            if operation == ResearchJob.Operation.CUSTOM_RESEARCH.value
            else [],
            "backtest_profiles": list(BACKTEST_PROFILES)
            if operation == ResearchJob.Operation.BACKTEST_RUN.value
            else [],
            "max_backtest_profiles": BACKTEST_MAX_PROFILES
            if operation == ResearchJob.Operation.BACKTEST_RUN.value
            else None,
            "cash_presets": list(BACKTEST_CASH_PRESETS)
            if operation == ResearchJob.Operation.BACKTEST_RUN.value
            else [],
            "cash_bounds": (
                {"min": BACKTEST_CASH_MIN, "max": BACKTEST_CASH_MAX}
                if operation == ResearchJob.Operation.BACKTEST_RUN.value
                else None
            ),
            "date_bounds": (
                {
                    "min_date": BACKTEST_MIN_DATE.isoformat(),
                    "max_date": BACKTEST_MAX_DATE.isoformat(),
                    "max_span_days": BACKTEST_MAX_SPAN_DAYS,
                }
                if operation == ResearchJob.Operation.BACKTEST_RUN.value
                else None
            ),
            "cost_bps_min": BACKTEST_COST_BPS_MIN
            if operation == ResearchJob.Operation.BACKTEST_RUN.value
            else None,
            "cost_bps_max": BACKTEST_COST_BPS_MAX
            if operation == ResearchJob.Operation.BACKTEST_RUN.value
            else None,
            "backtest_profile_registry": list(backtest_profile_registry().values())
            if operation == ResearchJob.Operation.BACKTEST_RUN.value
            else [],
            "profile_registry": list(backtest_profile_registry().values())
            if operation == ResearchJob.Operation.BACKTEST_RUN.value
            else [],
            "execution_mode": _execution_mode_for(operation),
        }
        for operation in OPERATION_LABELS
    ]


def _parse_preview_body(payload: object) -> tuple[str, dict[str, Any]]:
    if not isinstance(payload, dict) or set(payload.keys()) != {
        "operation",
        "parameters",
    }:
        raise JobValidationError(
            "INVALID_REQUEST",
            "Preview request must contain exactly operation and parameters.",
        )
    return validate_operation_parameters(payload["operation"], payload["parameters"])


def _parse_create_body(
    payload: object,
) -> tuple[str, dict[str, Any], bool, object]:
    if not isinstance(payload, dict):
        raise JobValidationError("INVALID_REQUEST", "Request body must be an object.")
    allowed = {
        "operation",
        "parameters",
        "confirm_provider_impact",
        "confirmation_token",
    }
    if not {"operation", "parameters"} <= set(payload) or not set(payload) <= allowed:
        raise JobValidationError(
            "INVALID_REQUEST", "Unexpected or missing request field."
        )
    confirm = payload.get("confirm_provider_impact", False)
    if type(confirm) is not bool:
        raise JobValidationError(
            "INVALID_REQUEST", "confirm_provider_impact must be a boolean."
        )
    token = payload.get("confirmation_token")
    if token is not None and type(token) is not str:
        raise JobValidationError(
            "INVALID_REQUEST", "confirmation_token must be a string."
        )
    operation, parameters = validate_operation_parameters(
        payload["operation"], payload["parameters"]
    )
    return operation, parameters, confirm, token


def _existing_job_for_key(owner: Any, idempotency_key: str) -> ResearchJob | None:
    return ResearchJob.objects.filter(
        owner=owner, idempotency_key=idempotency_key
    ).first()


def preview_job(owner: Any, payload: object) -> dict[str, Any]:
    operation, parameters = _parse_preview_body(payload)
    if operation == ResearchJob.Operation.BACKTEST_RUN.value:
        ensure_backtest_execution_available()
    execution_mode = _execution_mode_for(operation)
    idempotency_key = compute_idempotency_key(int(owner.pk), operation, parameters)
    impact_preview = build_impact_preview(operation, parameters)
    provider_impact = OPERATION_PROVIDER_IMPACT[operation]
    existing = _existing_job_for_key(owner, idempotency_key)
    confirmation_token: str | None = None
    expires_at: datetime | None = None
    if provider_impact:
        confirmation_token, _, expires_at = issue_confirmation_token(
            int(owner.pk), operation, parameters
        )
    return {
        "status": "OK",
        "operation": operation,
        "operation_label": OPERATION_LABELS[operation],
        "parameters": parameters,
        "idempotency_key": idempotency_key,
        "provider_impact": provider_impact,
        "impact_preview": impact_preview,
        "duplicate": existing is not None,
        "existing_job": job_reference(existing) if existing is not None else None,
        "requires_confirmation": provider_impact,
        "execution_mode": execution_mode,
        "confirmation_token": confirmation_token,
        "confirmation_expires_at": _iso_datetime(expires_at),
    }


def _record_duplicate(existing: ResearchJob, owner: Any, operation: str) -> None:
    log_job_audit_event(
        existing,
        JobAuditEvent.EventType.DUPLICATE_REJECTED,
        actor=owner,
        details={"operation": operation, "status": existing.status},
    )


def create_job(owner: Any, payload: object) -> ResearchJob:
    operation, parameters, confirm, raw_token = _parse_create_body(payload)
    if operation == ResearchJob.Operation.BACKTEST_RUN.value:
        ensure_backtest_execution_available()
    execution_mode = _execution_mode_for(operation)
    idempotency_key = compute_idempotency_key(int(owner.pk), operation, parameters)
    impact_preview = build_impact_preview(operation, parameters)
    provider_impact = OPERATION_PROVIDER_IMPACT[operation]
    existing = _existing_job_for_key(owner, idempotency_key)
    if existing is not None:
        _record_duplicate(existing, owner, operation)
        raise JobConflict(
            "DUPLICATE_JOB",
            "An identical job already exists for this request.",
            existing,
        )
    token_hash = ""
    confirmed_at: datetime | None = None
    if provider_impact:
        if confirm is not True:
            raise JobValidationError(
                "CONFIRMATION_REQUIRED",
                "Explicit provider-impact confirmation is required.",
            )
        if raw_token is None or raw_token == "":
            raise JobValidationError(
                "CONFIRMATION_REQUIRED",
                "A preview confirmation token is required.",
            )
        token_hash = verify_confirmation_token(
            raw_token, int(owner.pk), operation, parameters
        )
        used = ResearchJob.objects.filter(
            owner=owner, confirmation_token_hash=token_hash
        ).first()
        if used is not None:
            _record_duplicate(used, owner, operation)
            raise JobConflict(
                "CONFIRMATION_REPLAYED",
                "This confirmation token has already been used.",
                used,
            )
        confirmed_at = timezone.now()
    try:
        with transaction.atomic():
            job = ResearchJob.objects.create(
                owner=owner,
                operation=operation,
                status=ResearchJob.Status.QUEUED,
                parameters=parameters,
                idempotency_key=idempotency_key,
                impact_preview=impact_preview,
                provider_impact=provider_impact,
                confirmation_token_hash=token_hash,
                confirmed_at=confirmed_at,
                execution_mode=execution_mode,
            )
            log_job_audit_event(
                job,
                JobAuditEvent.EventType.PREVIEWED,
                actor=owner,
                details={
                    "provider_impact": provider_impact,
                    "execution_mode": execution_mode,
                    "confirmed": confirmed_at is not None,
                },
            )
            log_job_audit_event(
                job,
                JobAuditEvent.EventType.QUEUED,
                actor=owner,
                details={"execution_mode": execution_mode, "queue": "redis"},
            )
    except IntegrityError:
        existing = ResearchJob.objects.filter(
            owner=owner, idempotency_key=idempotency_key
        ).first()
        if existing is not None:
            _record_duplicate(existing, owner, operation)
            raise JobConflict(
                "DUPLICATE_JOB",
                "An identical job already exists for this request.",
                existing,
            ) from None
        raise JobConflict(
            "DUPLICATE_JOB", "A duplicate job request was rejected.", None
        ) from None
    try:
        enqueue_job(str(job.id))
    except JobQueueUnavailable:
        log_job_audit_event(
            job,
            JobAuditEvent.EventType.QUEUED,
            actor=owner,
            details={
                "queue": "redis",
                "dispatch_status": "PENDING_RECOVERY",
            },
        )
        raise JobQueueUnavailable(existing_job=job) from None
    return job


def list_jobs_for_owner(
    owner: Any, *, limit: int | None = None
) -> tuple[list[ResearchJob], bool]:
    max_items = (
        int(getattr(settings, "SWING_WEB_JOB_MAX_LIST", 100))
        if limit is None
        else max(1, int(limit))
    )
    rows = list(
        ResearchJob.objects.filter(owner=owner).order_by("-created_at", "-id")[
            : max_items + 1
        ]
    )
    return rows[:max_items], len(rows) > max_items


def get_job_for_owner(owner: Any, job_id: Any) -> ResearchJob:
    job = (
        ResearchJob.objects.select_related("owner")
        .filter(pk=job_id, owner=owner)
        .first()
    )
    if job is None:
        raise JobNotFound()
    return job


def cancel_job(owner: Any, job_id: Any) -> ResearchJob:
    with transaction.atomic():
        job = (
            ResearchJob.objects.select_for_update()
            .filter(pk=job_id, owner=owner)
            .first()
        )
        if job is None:
            raise JobNotFound()
        if job.status in {
            ResearchJob.Status.COMPLETED,
            ResearchJob.Status.FAILED,
        }:
            raise JobConflict(
                "JOB_NOT_CANCELLABLE",
                "Finished jobs cannot be cancelled.",
                job,
            )
        if job.status == ResearchJob.Status.CANCELLED:
            return job
        now = timezone.now()
        if job.status == ResearchJob.Status.QUEUED:
            if not job.cancel_requested:
                job.cancel_requested = True
                log_job_audit_event(
                    job,
                    JobAuditEvent.EventType.CANCEL_REQUESTED,
                    actor=owner,
                    details={"status_at_request": ResearchJob.Status.QUEUED},
                )
            job.status = ResearchJob.Status.CANCELLED
            job.progress_message = "Cancelled before start"
            job.finished_at = now
            job.lease_expires_at = None
            job.worker_id = ""
            job.save(
                update_fields=[
                    "cancel_requested",
                    "status",
                    "progress_message",
                    "finished_at",
                    "lease_expires_at",
                    "worker_id",
                    "updated_at",
                ]
            )
            log_job_audit_event(
                job,
                JobAuditEvent.EventType.CANCELLED,
                actor=owner,
                details={"reason": "cancelled_before_start"},
            )
            return job
        if job.status == ResearchJob.Status.RUNNING:
            if not job.cancel_requested:
                job.cancel_requested = True
                job.save(update_fields=["cancel_requested", "updated_at"])
                log_job_audit_event(
                    job,
                    JobAuditEvent.EventType.CANCEL_REQUESTED,
                    actor=owner,
                    details={"status_at_request": ResearchJob.Status.RUNNING},
                )
            return job
        raise JobConflict("JOB_NOT_CANCELLABLE", "Job cannot be cancelled.", job)


def _redis_client(socket_timeout: float | None = None) -> Any:
    base_timeout = float(getattr(settings, "SWING_WEB_JOB_QUEUE_TIMEOUT_SECONDS", 2))
    timeout = (
        base_timeout
        if socket_timeout is None
        else max(base_timeout, float(socket_timeout))
    )
    return redis.Redis.from_url(
        str(settings.SWING_WEB_REDIS_URL),
        decode_responses=True,
        socket_connect_timeout=base_timeout,
        socket_timeout=timeout,
    )


def _close_redis(client: Any) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        with contextlib.suppress(Exception):
            close()


def enqueue_job(job_id: str) -> None:
    try:
        client = _redis_client()
    except Exception as exc:
        raise JobQueueUnavailable() from exc
    try:
        client.lpush(str(settings.SWING_WEB_JOB_QUEUE_KEY), str(job_id))
    except Exception as exc:
        raise JobQueueUnavailable() from exc
    finally:
        _close_redis(client)


def dequeue_job(timeout_seconds: int = 0) -> str | None:
    blocking_timeout = max(0, int(timeout_seconds))
    try:
        client = _redis_client(
            float(blocking_timeout) + 2.0 if blocking_timeout > 0 else None
        )
    except Exception as exc:
        raise JobQueueUnavailable() from exc
    queue_key = str(settings.SWING_WEB_JOB_QUEUE_KEY)
    try:
        if blocking_timeout <= 0:
            item = client.rpop(queue_key)
        else:
            item = client.brpop([queue_key], timeout=blocking_timeout)
    except Exception as exc:
        raise JobQueueUnavailable() from exc
    finally:
        _close_redis(client)
    if item is None:
        return None
    value = item[1] if isinstance(item, (tuple, list)) and len(item) == 2 else item
    return value if isinstance(value, str) else None


def requeue_queued_jobs() -> list[str]:
    job_ids = [
        str(job_id)
        for job_id in ResearchJob.objects.filter(status=ResearchJob.Status.QUEUED)
        .order_by("created_at", "id")
        .values_list("id", flat=True)
    ]
    if not job_ids:
        return []
    queue_key = str(settings.SWING_WEB_JOB_QUEUE_KEY)
    try:
        client = _redis_client()
    except Exception as exc:
        raise JobQueueUnavailable() from exc
    enqueued: list[str] = []
    try:
        existing_raw = client.lrange(queue_key, 0, -1)
        existing = {
            item.decode("utf-8", errors="ignore")
            if isinstance(item, bytes)
            else str(item)
            for item in (existing_raw or [])
        }
        for job_id in job_ids:
            if job_id in existing:
                continue
            client.lpush(queue_key, job_id)
            existing.add(job_id)
            enqueued.append(job_id)
    except Exception as exc:
        raise JobQueueUnavailable() from exc
    finally:
        _close_redis(client)
    return enqueued


def recover_stale_jobs(*, now: datetime | None = None) -> list[str]:
    current = timezone.now() if now is None else now
    recovered: list[str] = []
    with transaction.atomic():
        stale = (
            ResearchJob.objects.select_for_update(skip_locked=True)
            .filter(status=ResearchJob.Status.RUNNING)
            .filter(Q(lease_expires_at__lt=current) | Q(lease_expires_at__isnull=True))
            .order_by("created_at", "id")
        )
        for job in stale:
            previous_worker = sanitize_text(job.worker_id, limit=128)
            attempt_count = int(job.attempt_count)
            job.status = ResearchJob.Status.QUEUED
            job.worker_id = ""
            job.lease_expires_at = None
            job.progress_message = "Recovered after worker lease expiry"
            job.save(
                update_fields=[
                    "status",
                    "worker_id",
                    "lease_expires_at",
                    "progress_message",
                    "updated_at",
                ]
            )
            log_job_audit_event(
                job,
                JobAuditEvent.EventType.RECOVERED,
                details={
                    "previous_worker_id": previous_worker,
                    "attempt_count": attempt_count,
                },
            )
            recovered.append(str(job.id))
    return recovered


def _finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("non-finite JSON number")
    return parsed


def _bounded_int(value: str) -> int:
    if len(value) > 18:
        raise ValueError("integer too large")
    return int(value)


def parse_json_body(raw_body: bytes, *, max_bytes: int | None = None) -> Any:
    limit = (
        int(getattr(settings, "SWING_WEB_JOB_REQUEST_MAX_BYTES", 16_384))
        if max_bytes is None
        else int(max_bytes)
    )
    if len(raw_body) > limit:
        raise JobValidationError("REQUEST_TOO_LARGE", "Request body is too large.")
    try:
        decoded = raw_body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise JobValidationError(
            "INVALID_JSON", "Request body is not valid JSON."
        ) from exc
    try:
        return json.loads(
            decoded,
            object_pairs_hook=_reject_token_duplicate_keys,
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)),
            parse_float=_finite_float,
            parse_int=_bounded_int,
        )
    except (ValueError, RecursionError, json.JSONDecodeError) as exc:
        raise JobValidationError(
            "INVALID_JSON", "Request body is not valid JSON."
        ) from exc


__all__ = [
    "EXECUTION_MODE",
    "SUPPORTED_PROFILES",
    "SUPPORTED_SEGMENTS",
    "SUPPORTED_TIMEFRAMES",
    "JobConflict",
    "JobEngineUnavailable",
    "JobNotFound",
    "JobQueueUnavailable",
    "JobValidationError",
    "build_impact_preview",
    "cancel_job",
    "compute_idempotency_key",
    "configured_backtest_execution_mode",
    "create_job",
    "dequeue_job",
    "enqueue_job",
    "ensure_backtest_execution_available",
    "get_job_for_owner",
    "issue_confirmation_token",
    "job_reference",
    "list_jobs_for_owner",
    "log_job_audit_event",
    "operations_metadata",
    "parse_json_body",
    "preview_job",
    "recover_stale_jobs",
    "requeue_queued_jobs",
    "sanitize_text",
    "serialize_audit_event",
    "serialize_job",
    "validate_operation_parameters",
    "verify_confirmation_token",
]
