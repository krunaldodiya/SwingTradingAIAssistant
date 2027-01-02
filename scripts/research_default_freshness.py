#!/usr/bin/env python3
"""Explicit freshness and alert-dedupe projection for research-default output.

This helper is offline and privacy-safe. It compares the expected completed NSE
session with the actual artifact/session, validates sealed-ranking and shadow
ledger identity, evaluates required profiles independently, marks historical or
unverified output as non-current, and records one alert per distinct active
failure with recovery clearing. It never computes rankings, reads account data,
calls a provider, or changes trading rules/defaults.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import re
import stat
import sys
import tempfile
from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, cast

SCHEMA = "research-default-profile@v1"
STATE_SCHEMA = "scan-freshness-alert-state@v1"
EVIDENCE_SCHEMA = "research-default-evidence-reference@v1"
PRIMARY_PROFILE = "GATE_RANK_NOVOL_PLUS_RETAIN"
PRIMARY_ALIAS = "NOVOL25_RETAIN"
COMPARISON_PROFILE = "BASELINE_R4"
EXPECTED_PROFILES = (PRIMARY_PROFILE, COMPARISON_PROFILE)
EXPECTED_ROLES = {
    PRIMARY_PROFILE: "PRIMARY_DEFAULT_RESEARCH",
    COMPARISON_PROFILE: "COMPARISON_BASELINE",
}
PROMOTION = "owner_approved_research_default_2026_12_29"
BREADTH_POLICY = "DISPLAY_ONLY_NO_EXPOSURE_CAP"
BREADTH_PARITY = "EXACT_DISCREPANCY_DOCUMENTED"
CANONICAL_WATCHLIST_SCHEMA = "isolated-swing-paper-close@v1"
CANONICAL_WATCHLIST_PROFILE = "nifty500-industry-buffered-breadth-rank-first"
CANONICAL_UNIVERSE = "NIFTY_500"
SHADOW_ENTRY_SCHEMA = "forward-paper-shadow-entry@v1"
SHADOW_INPUT_SCHEMA = "forward-paper-shadow-input-identity@v1"
PREMARKET_BRIEF_SCHEMA = "premarket-brief@v1"
PREFLIGHT_EXIT = 5
_IST = timezone(timedelta(hours=5, minutes=30))
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")
_SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&-]{0,19}\Z")
_ARTIFACT_NAME = re.compile(r"research-default-(\d{4}-\d{2}-\d{2})\.json\Z")
_MAX_BYTES = 4 * 1024 * 1024
_MAX_REPORT_BYTES = 8 * 1024 * 1024
_MAX_LEDGER_BYTES = 64 * 1024 * 1024
_MAX_CANONICAL_BYTES = 512 * 1024
_MAX_PROFILE_SYMBOLS = 500
_ALLOWED_MISSING_INPUTS = frozenset({"canonical_ranked_watchlist", "adjusted_daily"})

_ALLOWED_REASONS = frozenset(
    {
        "missing_inputs",
        "shadow_not_run",
        "missing_shadow_output",
        "invalid_shadow_output",
        "shadow_summary_missing",
        "shadow_summary_invalid",
        "shadow_summary_unsafe",
        "shadow_ledger_missing",
        "shadow_ledger_corrupt",
        "shadow_ledger_unsafe",
        "shadow_entry_missing",
        "shadow_entry_duplicate",
        "shadow_entry_invalid",
        "shadow_summary_mismatch",
        "canonical_ranking_missing",
        "canonical_ranking_invalid",
        "canonical_ranking_unsafe",
        "input_identity_mismatch",
        "source_metadata_mismatch",
        "source_profiles_missing",
        "source_profile_invalid",
        "source_reason_unavailable",
        "no_profiles_valid",
        "profile_missing",
        "no_computed_research_default_found",
        "expected_session_unavailable",
        "expected_session_conflict",
        "invalid_decision_session",
        "decision_session_mismatch",
        "future_decision_session",
        "unsupported_status",
        "declared_mismatched",
        "declared_partial",
        "missing_artifact",
        "unreadable_artifact",
        "invalid_artifact",
        "unsafe_artifact",
        "brief_unreadable",
        "brief_unsafe",
        "brief_schema_mismatch",
        "brief_status_invalid",
        "brief_session_mismatch",
        "brief_as_of_mismatch",
        "premarket_cli_missing",
        "premarket_environment_missing",
        "premarket_environment_failed",
        "premarket_directory_unsafe",
        "legacy_daily_paper_removed",
        "daily_environment_missing",
        "daily_environment_failed",
        "daily_doppler_unavailable",
        "daily_universe_refresh_failed",
        "daily_capture_incomplete",
        "daily_ledger_failed",
        "daily_ledger_sync_failed",
        "daily_coverage_failed",
        "duplicate_page_requires_overwrite",
        "rotation4_config_invalid",
        "rotation4_ranking_failed",
        "rotation4_review_failed",
        "rotation4_review_rejected",
        "rotation4_status_not_verified",
        "daily_unknown_scan_universe",
        "expected_calendar_missing",
        "expected_calendar_stale",
        "brief_blocked_unspecified",
        "freshness_failure_unclassified",
        "state_corrupt",
    }
)
_BRIEF_REASON_PREFIXES = (
    "DAILY_SCAN_",
    "NO_PRIOR_",
    "STORAGE_LEASE_",
    "SCAN_",
    "ANALYSIS_",
    "LIFECYCLE_",
    "BREADTH_",
    "BENCHMARK_",
)
_BRIEF_REASON_RE = re.compile(r"[A-Z][A-Z0-9_]{2,79}\Z")
_ADJUSTED_STATUS_VALUES = frozenset({"PRESENT", "NO_FILES"})
_INPUT_SCHEMA_NAMES = frozenset(
    {"market-breadth-trend@v1", SHADOW_INPUT_SCHEMA, CANONICAL_WATCHLIST_SCHEMA}
)
_SAFE_FILE_RE = re.compile(r"[A-Za-z0-9._-]{1,128}\Z")
_REASON_PATTERN = re.compile(
    r"(?:shadow_exit|premarket_brief_exit|daily_scan_exit|daily_ledger_failed|"
    r"daily_ledger_sync_failed|daily_coverage_failed|rotation4_seal_exit|"
    r"rotation4_review_exit|rotation4_check_rejected)_\d{1,3}\Z"
)
_IDENTITY_REASONS = frozenset(
    {
        "schema_mismatch",
        "primary_alias_missing",
        "primary_profile_mismatch",
        "primary_alias_mismatch",
        "default_profile_mismatch",
        "default_profile_alias_mismatch",
        "comparison_profile_mismatch",
        "profile_order_mismatch",
        "research_flag_invalid",
        "breadth_policy_mismatch",
        "breadth_parity_mismatch",
        "research_default_contradiction",
        "entry_digest_invalid",
    }
)


def _as_dict(value: object) -> dict[str, Any] | None:
    return cast("dict[str, Any]", value) if isinstance(value, dict) else None


def _as_list(value: object) -> list[Any] | None:
    return cast("list[Any]", value) if isinstance(value, list) else None


def _normalize_missing_inputs(values: object) -> list[str]:
    if not isinstance(values, (list, tuple, set, frozenset)):
        return []
    items = cast("Iterable[object]", values)
    return sorted(
        {
            item
            for item in items
            if isinstance(item, str) and item in _ALLOWED_MISSING_INPUTS
        }
    )


class SessionDates(frozenset):
    """Frozenset of session dates carrying uncorroborated unresolved dates."""

    unresolved: frozenset

    def __new__(cls, items=(), *, unresolved=()):
        obj = frozenset.__new__(cls, items)
        obj.unresolved = frozenset(unresolved)
        return obj

    def __init__(self, items=(), *, unresolved=()):
        return


def _corroborate_unresolved_days(
    storage_root: Path, unresolved_map: dict[date, str]
) -> frozenset[date]:
    """Corroborate exact UNRESOLVED_SPECIAL_SESSION dates via official bhavcopy.

    ``stock_eligibility_v3.nse_raw_session_published`` wraps the exact same
    ``NseBhavcopyProvider(storage_root=..., as_of=day).cached_session_published``
    check, but importing ``stock_eligibility_v3`` transitively imports ``duckdb``
    which is unavailable under stdlib-only early-preflight ``python3``. The
    ``nse_bhavcopy`` module itself is standard-library-only.
    """
    candidates = [
        day
        for day, reason in unresolved_map.items()
        if reason == "UNRESOLVED_SPECIAL_SESSION"
    ]
    if not candidates:
        return frozenset()
    src_dir = str(Path(__file__).resolve().parents[1] / "src")
    inserted = src_dir not in sys.path
    if inserted:
        sys.path.insert(0, src_dir)
    try:
        from swing_trading_ai_assistant.market_data.nse_bhavcopy import (  # noqa: PLC0415 - lazy stdlib provider import
            NseBhavcopyProvider,
        )
    except ImportError:
        return frozenset()
    finally:
        if inserted and src_dir in sys.path:
            sys.path.remove(src_dir)
    corroborated: set[date] = set()
    for day in candidates:
        try:
            provider = NseBhavcopyProvider(storage_root=storage_root, as_of=day)
            if provider.cached_session_published(day):
                corroborated.add(day)
        except Exception:  # noqa: BLE001, S112 - corrupt cache date stays unresolved
            continue
    return frozenset(corroborated)


class FreshnessError(RuntimeError):
    """Typed, sanitized failure raised by the freshness boundary."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class StateCorrupt(FreshnessError):
    """The retained alert-dedupe state is damaged and must not be reset."""


def _closed_reason(
    value: object, default: str = "freshness_failure_unclassified"
) -> str:
    if isinstance(value, str) and (
        value in _ALLOWED_REASONS or _REASON_PATTERN.fullmatch(value) is not None
    ):
        return value
    return default


def _brief_safe_reason(value: object) -> str:
    if (
        isinstance(value, str)
        and _BRIEF_REASON_RE.fullmatch(value) is not None
        and value.startswith(_BRIEF_REASON_PREFIXES)
    ):
        return value
    return "brief_blocked_unspecified"


def _parse_date(value: object) -> date | None:
    if not isinstance(value, str) or _DATE.fullmatch(value) is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _is_hex64(value: object) -> bool:
    return isinstance(value, str) and _HEX64.fullmatch(value) is not None


def _is_number(value: object) -> bool:
    return (
        type(value) in (int, float) and math.isfinite(float(value))  # pyright: ignore[reportArgumentType]
    )


def _canonical_sha256(payload: object) -> str:
    raw = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _paper_digest(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _strict_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _parse_json(raw: bytes) -> object:
    return json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=_strict_json_object,
    )


def _require_absolute(path: Path) -> None:
    if not path.is_absolute():
        raise FreshnessError("unsafe_path")
    if any(part in {"", ".", ".."} for part in path.parts[1:]):
        raise FreshnessError("unsafe_path")


def _prepare_parent(path: Path, *, create: bool) -> Path:
    _require_absolute(path)
    current = Path(path.anchor)
    parent_parts = path.parent.parts[1:]
    for part in parent_parts:
        next_path = current / part
        try:
            info = os.lstat(next_path)
        except FileNotFoundError:
            if not create:
                raise FreshnessError("unsafe_path") from None
            ancestor = os.lstat(current)
            if ancestor.st_uid != os.geteuid() or ancestor.st_mode & 0o022:
                raise FreshnessError("unsafe_path") from None
            os.mkdir(next_path, 0o700)
            info = os.lstat(next_path)
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise FreshnessError("unsafe_path")
        current = next_path
    parent_info = os.lstat(path.parent)
    if (
        stat.S_ISLNK(parent_info.st_mode)
        or not stat.S_ISDIR(parent_info.st_mode)
        or parent_info.st_uid != os.geteuid()
        or parent_info.st_mode & 0o022
    ):
        raise FreshnessError("unsafe_path")
    return path.parent


def _check_replaceable(path: Path) -> None:
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return
    if (
        stat.S_ISLNK(info.st_mode)
        or not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.geteuid()
    ):
        raise FreshnessError("unsafe_path")


def _prepare_output_path(path: Path) -> None:
    _prepare_parent(path, create=True)
    _check_replaceable(path)


def _read_bytes_safe(path: Path, limit: int) -> bytes:
    _prepare_parent(path, create=False)
    try:
        before = os.lstat(path)
    except FileNotFoundError:
        raise
    except OSError:
        raise FreshnessError("unreadable_artifact") from None
    if (
        stat.S_ISLNK(before.st_mode)
        or not stat.S_ISREG(before.st_mode)
        or before.st_uid != os.geteuid()
    ):
        raise FreshnessError("unsafe_artifact")
    if before.st_size > limit:
        raise FreshnessError("unsafe_artifact")
    try:
        descriptor = os.open(
            path,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC,
        )
    except OSError:
        raise FreshnessError("unreadable_artifact") from None
    try:
        opened = os.fstat(descriptor)
        if (
            not stat.S_ISREG(opened.st_mode)
            or opened.st_uid != os.geteuid()
            or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino)
            or opened.st_size > limit
        ):
            raise FreshnessError("unsafe_artifact")
        chunks: list[bytes] = []
        remaining = opened.st_size
        while remaining:
            chunk = os.read(descriptor, min(remaining, 1024 * 1024))
            if not chunk:
                raise FreshnessError("unreadable_artifact")
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)
    finally:
        os.close(descriptor)


def _read_json_safe(
    path: Path, limit: int = _MAX_BYTES
) -> tuple[dict[str, Any] | None, str | None, bytes | None]:
    try:
        raw = _read_bytes_safe(path, limit)
    except FileNotFoundError:
        return None, "missing_artifact", None
    except FreshnessError as error:
        return None, error.code, None
    try:
        payload = _parse_json(raw)
    except (UnicodeDecodeError, ValueError):
        return None, "unreadable_artifact", None
    if _as_dict(payload) is None:
        return None, "invalid_artifact", None
    return cast("dict[str, Any]", payload), None, raw


def _write_json_safe(path: Path, payload: dict[str, Any]) -> None:
    _prepare_output_path(path)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.tmp-"
    )
    temporary = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            descriptor = -1
            json.dump(payload, handle, indent=2, sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        _check_replaceable(path)
        os.replace(temporary, path)
    except BaseException:
        if descriptor >= 0:
            os.close(descriptor)
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise


def _write_text_safe(path: Path, text: str) -> None:
    _prepare_output_path(path)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.tmp-"
    )
    temporary = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            descriptor = -1
            handle.write(text.encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        _check_replaceable(path)
        os.replace(temporary, path)
    except BaseException:
        if descriptor >= 0:
            os.close(descriptor)
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise


def _append_line_safe(path: Path, line: str) -> None:
    _prepare_parent(path, create=True)
    _check_replaceable(path)
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        descriptor = os.open(path, flags, 0o600)
    except OSError:
        raise FreshnessError("unsafe_path") from None
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode) or opened.st_uid != os.geteuid():
            raise FreshnessError("unsafe_path")
        os.fchmod(descriptor, 0o600)
        data = (line.rstrip("\n") + "\n").encode("utf-8")
        view = memoryview(data)
        while view:
            written = os.write(descriptor, view)
            view = view[written:]
    finally:
        os.close(descriptor)


def _remove_file_safe(path: Path) -> None:
    try:
        _prepare_parent(path, create=False)
    except FreshnessError:
        if not os.path.lexists(path):
            return
        raise
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return
    if (
        stat.S_ISLNK(info.st_mode)
        or not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.geteuid()
    ):
        raise FreshnessError("unsafe_path")
    os.unlink(path)


def _prepare_paths(*paths: Path | None) -> None:
    seen: set[Path] = set()
    for path in paths:
        if path is None or path in seen:
            continue
        seen.add(path)
        _prepare_output_path(path)


def _persistent_alert_log(state_path: Path | None) -> Path | None:
    if state_path is None:
        return None
    return state_path.with_name("freshness-alerts.log")


def _load_state(state_path: Path | None) -> dict[str, Any]:
    if state_path is None:
        return {"schema": STATE_SCHEMA, "active": {}, "events": []}
    if not os.path.lexists(state_path):
        return {"schema": STATE_SCHEMA, "active": {}, "events": []}
    payload, error, _raw = _read_json_safe(state_path)
    if error is not None or payload is None:
        raise StateCorrupt("state_corrupt")
    if (
        payload.get("schema") != STATE_SCHEMA
        or _as_dict(payload.get("active")) is None
        or _as_list(payload.get("events")) is None
    ):
        raise StateCorrupt("state_corrupt")
    for key, item in payload["active"].items():
        if (
            not isinstance(key, str)
            or _as_dict(item) is None
            or not isinstance(item.get("key"), str)
            or type(item.get("seen_count")) is not int
            or item["seen_count"] < 1
        ):
            raise StateCorrupt("state_corrupt")
    if any(_as_dict(item) is None for item in cast("list[Any]", payload["events"])):
        raise StateCorrupt("state_corrupt")
    return {
        "schema": STATE_SCHEMA,
        "active": dict(payload["active"]),
        "events": list(payload["events"]),
    }


def _update_alerts(  # noqa: C901 - closed alert dedupe projection
    state_path: Path | None,
    log_path: Path | None,
    *,
    view: str,
    expected_session: str | None,
    actual_session: str | None,
    status: str,
    freshness_state: str,
    reason: str | None,
    failed_profiles: list[str],
    missing_inputs: object = (),
    suppress_failure: bool = False,
) -> dict[str, Any]:
    normalized_missing = _normalize_missing_inputs(missing_inputs)
    now = datetime.now(_IST).isoformat(timespec="seconds")
    persistent_log = _persistent_alert_log(state_path)
    state = _load_state(state_path)
    active = cast("dict[str, Any]", state["active"])
    events = cast("list[Any]", state["events"])
    failure = freshness_state != "CURRENT"
    summary: dict[str, Any] = {
        "alert_emitted": False,
        "deduped": False,
        "recovered": False,
        "key": None,
        "active_count": len(active),
        "suppressed": False,
        "missing_inputs": normalized_missing,
    }

    def emit(line: str) -> None:
        if log_path is not None:
            _append_line_safe(log_path, line)
        if persistent_log is not None and persistent_log != log_path:
            _append_line_safe(persistent_log, line)

    if failure:
        key_parts = [
            view,
            expected_session or "-",
            status,
            freshness_state,
            actual_session or "-",
            reason or "-",
            ",".join(failed_profiles) or "-",
        ]
        if normalized_missing:
            key_parts.append(f"missing_inputs={','.join(normalized_missing)}")
        key = "|".join(key_parts)
        summary["key"] = key
        if suppress_failure:
            summary["suppressed"] = True
        else:
            current = active.get(view)
            if (curr := _as_dict(current)) is not None and curr.get("key") == key:
                curr["seen_count"] = int(curr.get("seen_count", 1)) + 1
                curr["last_seen_at"] = now
                summary["deduped"] = True
            else:
                active[view] = {
                    "key": key,
                    "view": view,
                    "expected_session": expected_session,
                    "actual_session": actual_session,
                    "status": status,
                    "freshness_state": freshness_state,
                    "reason": reason,
                    "failed_profiles": failed_profiles,
                    "missing_inputs": normalized_missing,
                    "seen_count": 1,
                    "first_recorded_at": now,
                    "last_seen_at": now,
                }
                events.append(
                    {
                        "event": "ALERTED",
                        "key": key,
                        "view": view,
                        "expected_session": expected_session,
                        "actual_session": actual_session,
                        "status": status,
                        "freshness_state": freshness_state,
                        "reason": reason,
                        "failed_profiles": failed_profiles,
                        "missing_inputs": normalized_missing,
                        "recorded_at": now,
                    }
                )
                summary["alert_emitted"] = True
                alert_line = (
                    "FRESHNESS_ALERT "
                    f"view={view} expected_session={expected_session or '-'} "
                    f"actual_session={actual_session or '-'} status={status} "
                    f"state={freshness_state} reason={reason or '-'} "
                    f"profiles={','.join(failed_profiles) or '-'}"
                )
                if normalized_missing:
                    alert_line += f" missing_inputs={','.join(normalized_missing)}"
                emit(alert_line)
    else:
        existing = active.pop(view, None)
        if existing is not None:
            summary["recovered"] = True
            summary["cleared_key"] = existing.get("key")
            events.append(
                {
                    "event": "RECOVERED",
                    "view": view,
                    "expected_session": expected_session,
                    "actual_session": actual_session,
                    "status": status,
                    "freshness_state": freshness_state,
                    "cleared_key": existing.get("key"),
                    "recorded_at": now,
                }
            )
            emit(
                "FRESHNESS_RECOVERED "
                f"view={view} expected_session={expected_session or '-'} "
                f"actual_session={actual_session or '-'} status={status}",
            )
    state["active"] = active
    state["events"] = events[-100:]
    summary["active_count"] = len(active)
    if state_path is not None:
        _write_json_safe(state_path, state)
    return summary


def _calendar_day_status(schedules: tuple[Any, ...], day: date, cutoff: date) -> str:
    latest: datetime | None = None
    state: str | None = None
    for stamp, _digest, start, end, sessions in reversed(schedules):
        stamp_date = stamp.astimezone(_IST).date()
        if stamp_date > cutoff:
            continue
        if latest is not None and stamp < latest:
            break
        if start <= day <= end:
            unresolved = getattr(sessions, "unresolved", frozenset())
            candidate = (
                "UNKNOWN"
                if day in unresolved
                else ("TRADING" if day in sessions else "CLOSED")
            )
            if latest is not None and candidate != state:
                return "CONFLICT"
            latest, state = stamp, candidate
    return state or "UNKNOWN"


def _resolve_expected_session(
    schedules: tuple[Any, ...], target: date
) -> tuple[date | None, str, str]:
    if not schedules:
        return None, "CALENDAR_MISSING", "UNKNOWN"
    cutoff_valid = [
        item for item in schedules if item[0].astimezone(_IST).date() <= target
    ]
    target_state = _calendar_day_status(schedules, target, target)
    if target_state == "CONFLICT":
        return None, "CALENDAR_CONFLICT", "UNKNOWN"
    if target_state == "UNKNOWN":
        if not cutoff_valid or max(item[3] for item in cutoff_valid) < target:
            return None, "CALENDAR_STALE", "UNKNOWN"
        return None, "CALENDAR_GAP", "UNKNOWN"
    cursor = target - timedelta(days=1)
    for _ in range(60):
        state = _calendar_day_status(schedules, cursor, target)
        if state == "TRADING":
            return cursor, "RETAINED_NSE_CALENDAR", target_state
        if state == "CONFLICT":
            return None, "CALENDAR_CONFLICT", target_state
        if state == "UNKNOWN":
            return None, "CALENDAR_GAP", target_state
        cursor -= timedelta(days=1)
    return None, "CALENDAR_GAP", target_state


def _age_sessions(
    schedules: tuple[Any, ...],
    actual: date | None,
    expected: date | None,
) -> tuple[int | None, str]:
    if actual is None or expected is None:
        return None, "UNAVAILABLE"
    if actual == expected:
        return 0, "SESSION_MATCH"
    if actual > expected:
        return None, "MISMATCHED"
    count = 0
    cursor = actual + timedelta(days=1)
    while cursor <= expected:
        state = _calendar_day_status(schedules, cursor, expected)
        if state == "CONFLICT":
            return None, "CALENDAR_CONFLICT"
        if state == "UNKNOWN":
            return None, "CALENDAR_UNAVAILABLE"
        if state == "TRADING":
            count += 1
        cursor += timedelta(days=1)
    return count, "RETAINED_NSE_CALENDAR"


def _profile_status(name: str, status: str, reason: str | None) -> dict[str, Any]:
    return {
        "expected_profile": name,
        "actual_profile": name if status == "VALID" else None,
        "status": status,
        "reason": _closed_reason(reason, "source_profile_invalid")
        if reason is not None
        else None,
        "current_eligibility": False,
    }


def _project_profile(  # noqa: C901 - closed profile projection
    name: str, raw: object
) -> tuple[dict[str, Any] | None, str | None]:
    row = _as_dict(raw)
    if row is None:
        return None, "profile_invalid"
    profile_name = row.get("profile")
    if profile_name is not None and profile_name != name:
        return None, "profile_name_mismatch"
    role = row.get("role")
    if role is None:
        return None, "profile_role_missing"
    if role != EXPECTED_ROLES[name]:
        return None, "profile_role_mismatch"
    symbols = row.get("symbols")
    symbol_list = _as_list(symbols)
    if (
        symbol_list is None
        or len(symbol_list) > _MAX_PROFILE_SYMBOLS
        or any(
            not isinstance(symbol, str) or _SYMBOL.fullmatch(symbol) is None
            for symbol in symbol_list
        )
    ):
        return None, "profile_symbols_invalid"
    if len(set(symbol_list)) != len(symbol_list):
        return None, "profile_symbols_invalid"
    projected: dict[str, Any] = {
        "role": role,
        "symbols": [str(symbol) for symbol in symbol_list],
    }
    for key in ("target_exposure", "idle_cash_fraction"):
        if key in row:
            if not _is_number(row[key]):
                return None, "profile_number_invalid"
            projected[key] = row[key]
    if "turnover_vs_prior" in row:
        value = row["turnover_vs_prior"]
        if value is not None and not _is_number(value):
            return None, "profile_number_invalid"
        projected["turnover_vs_prior"] = value
    for key in ("capped", "rebalanced"):
        if key in row:
            if type(row[key]) is not bool:
                return None, "profile_flag_invalid"
            projected[key] = row[key]
    if "target_weights" in row:
        weights = row["target_weights"]
        if (
            _as_dict(weights) is None
            or len(weights) > _MAX_PROFILE_SYMBOLS
            or any(
                not isinstance(symbol, str)
                or _SYMBOL.fullmatch(symbol) is None
                or not _is_number(weight)
                for symbol, weight in cast("dict[Any, Any]", weights).items()
            )
        ):
            return None, "profile_weights_invalid"
        projected["target_weights"] = dict(cast("dict[str, Any]", weights))
    return projected, None


def _validate_profiles(
    payload: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    raw_profiles = _as_dict(payload.get("profiles"))
    statuses: dict[str, dict[str, Any]] = {}
    valid: dict[str, dict[str, Any]] = {}
    if raw_profiles is None:
        for name in EXPECTED_PROFILES:
            statuses[name] = _profile_status(name, "MISSING", "profiles_missing")
        return valid, statuses
    for name in EXPECTED_PROFILES:
        if name not in raw_profiles:
            statuses[name] = _profile_status(name, "MISSING", "profile_missing")
            continue
        projected, error = _project_profile(name, raw_profiles[name])
        if error is not None or projected is None:
            statuses[name] = _profile_status(name, "INVALID", error)
            continue
        statuses[name] = _profile_status(name, "VALID", None)
        valid[name] = projected
    return valid, statuses


def _validate_identity(  # noqa: C901 - closed metadata identity matrix
    payload: dict[str, Any], *, schema: str = SCHEMA
) -> list[str]:
    reasons: list[str] = []
    if payload.get("schema") != schema:
        reasons.append("schema_mismatch")
    if payload.get("default_research_profile") != PRIMARY_PROFILE:
        reasons.append("default_profile_mismatch")
    default_alias = payload.get("default_research_profile_alias")
    primary_alias = payload.get("primary_profile_alias")
    if default_alias is None and primary_alias is None:
        reasons.append("primary_alias_missing")
    if default_alias is not None and default_alias != PRIMARY_ALIAS:
        reasons.append("default_profile_alias_mismatch")
    if primary_alias is not None and primary_alias != PRIMARY_ALIAS:
        reasons.append("primary_alias_mismatch")
    if (
        "primary_profile" in payload
        and payload.get("primary_profile") != PRIMARY_PROFILE
    ):
        reasons.append("primary_profile_mismatch")
    if payload.get("comparison_profile") != COMPARISON_PROFILE:
        reasons.append("default_profile_mismatch")
    profile_order = _as_list(payload.get("profile_order"))
    if (
        profile_order is None
        or len(profile_order) < 2
        or profile_order[:2] != [PRIMARY_PROFILE, COMPARISON_PROFILE]
        or any(not isinstance(item, str) for item in profile_order)
    ):
        reasons.append("profile_order_mismatch")

    flags_ok = (
        payload.get("research_only") is True
        and payload.get("promotion") == PROMOTION
        and _is_number(payload.get("historical_max_dd_25bps_pct"))
        and float(payload["historical_max_dd_25bps_pct"]) == 26.07
        and _is_number(payload.get("historical_max_dd_25bps_excess_pp"))
        and float(payload["historical_max_dd_25bps_excess_pp"]) == 1.07
        and _is_number(payload.get("historical_max_dd_ceiling_pct"))
        and float(payload["historical_max_dd_ceiling_pct"]) == 25.0
        and payload.get("no_auto_execution") is True
        and payload.get("breadth_policy") == BREADTH_POLICY
    )
    if not flags_ok:
        reasons.append("research_flag_invalid")
    parity = payload.get("breadth_parity")
    parity_map = _as_dict(parity)
    if not (
        parity == BREADTH_PARITY
        or (parity_map is not None and parity_map.get("status") == BREADTH_PARITY)
    ):
        reasons.append("breadth_parity_mismatch")
    nested = _as_dict(payload.get("research_default"))
    if nested is not None:
        nested_ok = (
            nested.get("primary_profile") == PRIMARY_PROFILE
            and nested.get("primary_profile_alias") == PRIMARY_ALIAS
            and nested.get("default_research_profile") == PRIMARY_PROFILE
            and nested.get("comparison_profile") == COMPARISON_PROFILE
            and nested.get("research_only") is True
            and nested.get("promotion") == PROMOTION
            and nested.get("no_auto_execution") is True
            and nested.get("historical_max_dd_25bps_pct") == 26.07
            and nested.get("historical_max_dd_25bps_excess_pp") == 1.07
            and nested.get("historical_max_dd_ceiling_pct") == 25.0
        )
        if (
            "breadth_policy" in nested
            and nested.get("breadth_policy") != BREADTH_POLICY
        ):
            nested_ok = False
        nested_parity_map = _as_dict(nested.get("breadth_parity"))
        nested_parity = nested.get("breadth_parity")
        if nested_parity_map is not None:
            nested_ok = nested_ok and nested_parity_map.get("status") == BREADTH_PARITY
        elif nested_parity is not None and nested_parity != BREADTH_PARITY:
            nested_ok = False
        if not nested_ok:
            reasons.append("research_default_contradiction")
    elif payload.get("research_default") is not None:
        reasons.append("research_default_contradiction")
    return sorted(set(reasons))


def _classify_artifact(  # noqa: C901 - explicit state precedence matrix
    payload: dict[str, Any],
    *,
    expected: date,
    filename_date: date | None,
) -> dict[str, Any]:
    declared_status = payload.get("status")
    decision = _parse_date(payload.get("decision_session"))
    result: dict[str, Any] = {
        "state": "MISMATCHED",
        "reason": None,
        "identity_reasons": [],
        "valid_profiles": {},
        "profile_statuses": {},
        "missing_inputs": [],
        "decision_session": None,
    }
    identity_reasons = _validate_identity(payload)
    valid, statuses = _validate_profiles(payload)
    result["identity_reasons"] = identity_reasons
    result["valid_profiles"] = valid
    result["profile_statuses"] = statuses
    if identity_reasons:
        result["reason"] = identity_reasons[0]
        return result
    if declared_status in {"NOT_COMPUTED", "FAILED"}:
        result["state"] = "FAILED"
        result["reason"] = _closed_reason(
            payload.get("reason"), "source_reason_unavailable"
        )
        result["missing_inputs"] = _normalize_missing_inputs(
            payload.get("missing_inputs")
        )
        return result
    if declared_status == "MISMATCHED":
        result["reason"] = _closed_reason(payload.get("reason"), "declared_mismatched")
        return result
    if declared_status not in {"COMPUTED", "PARTIAL"}:
        result["reason"] = "unsupported_status"
        return result
    if decision is None:
        result["reason"] = "invalid_decision_session"
        return result
    if filename_date is not None and decision != filename_date:
        result["reason"] = "decision_session_mismatch"
        return result
    if decision > expected:
        result["reason"] = "future_decision_session"
        return result
    if decision < expected:
        result["reason"] = "decision_session_mismatch"
        return result
    result["decision_session"] = decision.isoformat()
    if any(statuses[name]["status"] == "INVALID" for name in EXPECTED_PROFILES):
        result["state"] = "MISMATCHED"
        result["reason"] = "source_profile_invalid"
        return result
    missing_expected = [name for name in EXPECTED_PROFILES if name not in valid]
    if not valid:
        result["state"] = "FAILED"
        result["reason"] = "no_profiles_valid"
        return result
    if declared_status == "PARTIAL" or missing_expected:
        result["state"] = "PARTIAL"
        result["reason"] = (
            "declared_partial" if declared_status == "PARTIAL" else "profile_missing"
        )
        return result
    result["state"] = "CURRENT"
    result["reason"] = None
    return result


def _profile_freshness_map(
    statuses: dict[str, dict[str, Any]],
    *,
    session_current: bool,
    profile_state: str,
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for name in EXPECTED_PROFILES:
        status = dict(
            statuses.get(name) or _profile_status(name, "MISSING", "profile_missing")
        )
        valid = status["status"] == "VALID"
        if valid and session_current:
            status["status"] = "CURRENT"
            status["current_eligibility"] = True
            status["reason"] = None
        elif valid:
            status["status"] = profile_state
            status["current_eligibility"] = False
            status["reason"] = profile_state
        else:
            status["current_eligibility"] = False
            status["reason"] = _closed_reason(
                status.get("reason"), "source_profile_invalid"
            )
        result[name] = status
    return result


def _fixed_payload(*, legacy_key: str) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "default_research_profile": PRIMARY_PROFILE,
        "default_research_profile_alias": PRIMARY_ALIAS,
        "primary_profile": PRIMARY_PROFILE,
        "primary_profile_alias": PRIMARY_ALIAS,
        "comparison_profile": COMPARISON_PROFILE,
        "profile_order": [PRIMARY_PROFILE, COMPARISON_PROFILE],
        legacy_key: "swing-growth-v3",
        "research_only": True,
        "promotion": PROMOTION,
        "historical_max_dd_25bps_pct": 26.07,
        "historical_max_dd_25bps_excess_pp": 1.07,
        "historical_max_dd_ceiling_pct": 25.0,
        "no_auto_execution": True,
        "breadth_policy": BREADTH_POLICY,
        "breadth_parity": BREADTH_PARITY,
        "entry_sha256": None,
        "profiles": None,
    }


def _load_schedules(storage_root: Path) -> tuple[Any, ...]:  # noqa: C901 - closed schedule validation
    """Read digest-verified retained NSE schedules with date-local unresolved dates.

    Uses the same raw partition, full-classification, and exact
    ``UNRESOLVED_SPECIAL_SESSION`` official-bhavcopy corroboration rules as
    ``stock_eligibility_v3._retained_schedules`` while
    keeping this script's standard-library-only module import and lstat/no-follow
    safety checks for early preflight runs. Each record is a 5-tuple
    ``(as_of, digest, covered_from, covered_to, sessions)`` sorted oldest first
    by ``(as_of, digest)`` whose ``sessions`` frozenset carries ``.unresolved``.
    """
    _require_absolute(storage_root)
    calendar_dir = storage_root / "calendar-schedules"
    directory = calendar_dir / "sha256"
    for parent in (calendar_dir, directory):
        try:
            info = os.lstat(parent)
        except OSError:
            return ()
        if (
            stat.S_ISLNK(info.st_mode)
            or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid()
        ):
            return ()
    schedules: list[Any] = []
    try:
        paths = sorted(directory.glob("*.json"))
    except OSError:
        return ()
    for path in paths:
        digest = path.stem
        if _HEX64.fullmatch(digest) is None:
            continue
        try:
            info = os.lstat(path)
            if (
                stat.S_ISLNK(info.st_mode)
                or not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.geteuid()
                or info.st_size > _MAX_BYTES
            ):
                continue
            raw = _read_bytes_safe(path, _MAX_BYTES)
            if hashlib.sha256(raw).hexdigest() != digest:
                continue
            value = _parse_json(raw)
        except (OSError, ValueError, FreshnessError):
            continue
        schedule_doc = _as_dict(value)
        if schedule_doc is None:
            continue
        release = schedule_doc.get("source_release")
        if (
            type(schedule_doc.get("schema_version")) is not int
            or schedule_doc.get("schema_version") not in {1, 2, 3}
            or schedule_doc.get("source") != "nse-upstox-composed-calendar"
            or not isinstance(release, str)
            or re.fullmatch(r"composed-calendar@v1=[0-9a-f]{64}", release) is None
            or schedule_doc.get("timezone") != "Asia/Kolkata"
        ):
            continue
        covered_from = _parse_date(schedule_doc.get("covered_from"))
        covered_to = _parse_date(schedule_doc.get("covered_to"))
        if covered_from is None or covered_to is None or covered_from > covered_to:
            continue
        try:
            as_of_text = schedule_doc.get("as_of")
            if not isinstance(as_of_text, str):
                continue
            as_of = datetime.fromisoformat(as_of_text.replace("Z", "+00:00"))
        except ValueError:
            continue
        if as_of.tzinfo is None or as_of.utcoffset() != timedelta(0):
            continue
        sessions = _as_list(schedule_doc.get("sessions"))
        closures = _as_list(schedule_doc.get("closures"))
        if sessions is None or closures is None:
            continue
        trade_dates: set[date] = set()
        closed_dates: set[date] = set()
        unresolved_map: dict[date, str] = {}
        invalid = False
        for item in sessions:
            item_map = _as_dict(item)
            classified = (
                None if item_map is None else _parse_date(item_map.get("trade_date"))
            )
            if classified is None or not covered_from <= classified <= covered_to:
                invalid = True
                break
            trade_dates.add(classified)
        if invalid:
            continue
        for item in closures:
            item_map = _as_dict(item)
            classified = (
                None if item_map is None else _parse_date(item_map.get("trade_date"))
            )
            reason = None if item_map is None else item_map.get("reason")
            if (
                classified is None
                or not covered_from <= classified <= covered_to
                or not isinstance(reason, str)
                or not reason
            ):
                invalid = True
                break
            if reason.startswith("UNRESOLVED_"):
                unresolved_map[classified] = reason
            else:
                closed_dates.add(classified)
        if invalid:
            continue
        if (
            trade_dates & closed_dates
            or trade_dates & unresolved_map.keys()
            or closed_dates & unresolved_map.keys()
        ):
            continue
        classified_count = len(trade_dates) + len(closed_dates) + len(unresolved_map)
        if classified_count != (covered_to - covered_from).days + 1:
            continue
        corroborated = _corroborate_unresolved_days(storage_root, unresolved_map)
        schedules.append(
            (
                as_of,
                digest,
                covered_from,
                covered_to,
                SessionDates(
                    trade_dates | corroborated,
                    unresolved=set(unresolved_map) - corroborated,
                ),
            )
        )
    schedules.sort(key=lambda item: (item[0], item[1]))
    return tuple(schedules)


def _validate_brief(  # noqa: C901 - closed brief status matrix
    brief_path: Path | None,
    target: date,
    expected: date | None,
    market_state: str,
) -> dict[str, Any]:
    if brief_path is None:
        return {"present": False, "state": "ABSENT", "reason": None}
    try:
        payload, error, _raw = _read_json_safe(brief_path)
    except FreshnessError as exc:
        return {
            "present": True,
            "state": "INVALID",
            "reason": _closed_reason(exc.code, "brief_unsafe"),
        }
    if error == "missing_artifact":
        return {"present": False, "state": "ABSENT", "reason": None}
    if error is not None or payload is None:
        return {
            "present": True,
            "state": "INVALID",
            "reason": "brief_unreadable",
        }
    if payload.get("schema") != PREMARKET_BRIEF_SCHEMA:
        return {
            "present": True,
            "state": "INVALID",
            "reason": "brief_schema_mismatch",
        }
    if payload.get("for_session") != target.isoformat():
        return {
            "present": True,
            "state": "INVALID",
            "reason": "brief_session_mismatch",
        }
    status = payload.get("status")
    if status not in {"GENERATED", "BLOCKED", "SKIPPED_NON_TRADING_DAY"}:
        return {
            "present": True,
            "state": "INVALID",
            "reason": "brief_status_invalid",
        }
    if status == "BLOCKED":
        as_of = _parse_date(
            payload.get("as_of_session") or payload.get("latest_completed_session")
        )
        if as_of is not None and (
            as_of >= target or (expected is not None and as_of != expected)
        ):
            return {
                "present": True,
                "state": "INVALID",
                "reason": "brief_as_of_mismatch",
            }
        return {
            "present": True,
            "state": "BLOCKED",
            "reason": _brief_safe_reason(payload.get("reason")),
        }
    if status == "SKIPPED_NON_TRADING_DAY":
        if market_state not in {"CLOSED", "UNKNOWN"}:
            return {
                "present": True,
                "state": "INVALID",
                "reason": "brief_status_invalid",
            }
        return {"present": True, "state": "VALID", "reason": None}
    as_of = _parse_date(
        payload.get("as_of_session") or payload.get("latest_completed_session")
    )
    if expected is not None and as_of != expected:
        return {
            "present": True,
            "state": "INVALID",
            "reason": "brief_as_of_mismatch",
        }
    if market_state == "CLOSED":
        return {
            "present": True,
            "state": "INVALID",
            "reason": "brief_status_invalid",
        }
    return {"present": True, "state": "VALID", "reason": None}


def _find_reference(
    daily: Path, expected: date
) -> tuple[date | None, dict[str, Any] | None, str | None, dict[str, Any] | None]:
    best: tuple[date, dict[str, Any], str, dict[str, Any]] | None = None
    try:
        paths = sorted(daily.glob("research-default-*.json"))
    except OSError:
        paths = []
    for path in paths:
        match = _ARTIFACT_NAME.fullmatch(path.name)
        if match is None:
            continue
        file_date = _parse_date(match.group(1))
        if file_date is None or file_date >= expected:
            continue
        payload, error, _raw = _read_json_safe(path)
        if error is not None or payload is None:
            continue
        classified = _classify_artifact(
            payload,
            expected=file_date,
            filename_date=file_date,
        )
        if classified["state"] not in {"CURRENT", "PARTIAL"}:
            continue
        if classified["decision_session"] != file_date.isoformat():
            continue
        if best is None or file_date > best[0]:
            best = (file_date, payload, path.name, classified)
    if best is None:
        return None, None, None, None
    return best


def _expected_artifact_projection(
    expected_name: str | None,
    expected_class: dict[str, Any] | None,
    error: str | None,
) -> dict[str, Any]:
    if expected_class is None:
        state = "MISSING" if error == "missing_artifact" else "MISMATCHED"
        return {
            "status": state,
            "source_artifact": expected_name,
            "decision_session": None,
            "reason": _closed_reason(error, "invalid_artifact"),
            "missing_inputs": [],
        }
    status = expected_class["state"]
    return {
        "status": "COMPUTED" if status == "CURRENT" else status,
        "source_artifact": expected_name,
        "decision_session": expected_class["decision_session"],
        "reason": expected_class["reason"],
        "missing_inputs": list(expected_class["missing_inputs"]),
        "identity_reasons": [
            reason
            for reason in expected_class["identity_reasons"]
            if reason in _IDENTITY_REASONS
        ],
    }


def evaluate_morning(  # noqa: C901 - explicit artifact state projection
    *,
    storage_root: Path,
    for_session: date,
    output_path: Path,
    log_path: Path | None,
    state_path: Path | None,
    brief_path: Path | None = None,
    forced_failure: str | None = None,
    cli_exit: int = 0,
) -> dict[str, Any]:
    persistent_log = _persistent_alert_log(state_path)
    _prepare_paths(output_path, log_path, state_path, persistent_log)
    _load_state(state_path)
    schedules = _load_schedules(storage_root)
    expected, expected_basis, market_state = _resolve_expected_session(
        schedules, for_session
    )
    brief = _validate_brief(brief_path, for_session, expected, market_state)
    forced_reason = None
    if forced_failure is not None:
        forced_reason = _closed_reason(forced_failure, "freshness_failure_unclassified")
    elif cli_exit == 3 and brief["state"] != "BLOCKED":
        forced_reason = "premarket_brief_exit_3"
    elif cli_exit not in (0, 3, 4):
        forced_reason = _closed_reason(
            f"premarket_brief_exit_{cli_exit}", "premarket_brief_exit_1"
        )
    expected_name = (
        f"research-default-{expected.isoformat()}.json"
        if expected is not None
        else None
    )
    expected_path = (
        storage_root / "daily-scan" / expected_name if expected_name else None
    )
    expected_class: dict[str, Any] | None = None
    expected_read_error: str | None = None
    expected_payload: dict[str, Any] | None = None
    if expected_path is not None and forced_reason is None:
        try:
            expected_payload, expected_read_error, _raw = _read_json_safe(expected_path)
        except FreshnessError as error:
            expected_read_error = error.code
        if expected_payload is not None:
            expected_class = _classify_artifact(
                expected_payload,
                expected=expected or for_session,
                filename_date=expected,
            )
    expected_artifact: dict[str, Any] = (
        {
            "status": "NOT_EVALUATED",
            "source_artifact": expected_name,
            "decision_session": None,
            "reason": forced_reason,
            "missing_inputs": [],
        }
        if forced_reason is not None
        else _expected_artifact_projection(
            expected_name, expected_class, expected_read_error
        )
    )

    source_profiles: dict[str, dict[str, Any]] | None = None
    profile_statuses: dict[str, dict[str, Any]]
    source_artifact: str | None = None
    actual_session: str | None = None
    reason: str | None = None
    profiles: dict[str, dict[str, Any]] | None = None
    historical_only = False
    current_eligibility = False
    alert_suppressed = cli_exit == 4

    if forced_reason is not None:
        status = "NOT_COMPUTED"
        freshness_state = "FAILED"
        reason = forced_reason
        profile_statuses = _profile_freshness_map(
            {}, session_current=False, profile_state="UNAVAILABLE"
        )
        alert_suppressed = alert_suppressed or market_state == "CLOSED"
    elif brief["state"] == "BLOCKED":
        status = "BLOCKED"
        freshness_state = "BLOCKED"
        reason = brief["reason"]
        reference_source: dict[str, Any] | None = None
        reference_statuses: dict[str, dict[str, Any]] = {}
        if (
            expected is not None
            and expected_name is not None
            and expected_class is not None
            and expected_class["state"] in {"CURRENT", "PARTIAL"}
        ):
            actual_session = expected.isoformat()
            source_artifact = expected_name
            reference_source = expected_class["valid_profiles"]
            reference_statuses = expected_class["profile_statuses"]
        else:
            ref_date, _ref_payload, ref_name, ref_class = _find_reference(
                storage_root / "daily-scan", expected or for_session
            )
            if ref_name is not None and ref_date is not None and ref_class is not None:
                actual_session = ref_date.isoformat()
                source_artifact = ref_name
                reference_source = ref_class["valid_profiles"]
                reference_statuses = ref_class["profile_statuses"]
        if reference_source:
            profiles = reference_source
            historical_only = True
        profile_statuses = _profile_freshness_map(
            reference_statuses,
            session_current=False,
            profile_state="HISTORICAL_ONLY",
        )
    elif expected is None:
        status = "NOT_COMPUTED"
        freshness_state = (
            "MISMATCHED" if expected_basis == "CALENDAR_CONFLICT" else "MISSING"
        )
        reason = (
            "expected_session_conflict"
            if expected_basis == "CALENDAR_CONFLICT"
            else "expected_calendar_missing"
            if expected_basis == "CALENDAR_MISSING"
            else "expected_calendar_stale"
        )
        profile_statuses = _profile_freshness_map(
            {}, session_current=False, profile_state="UNAVAILABLE"
        )
    elif expected_class is not None and expected_class["state"] in {
        "CURRENT",
        "PARTIAL",
    }:
        actual_session = expected.isoformat()
        source_artifact = expected_name
        source_profiles = expected_class["valid_profiles"]
        if expected_class["state"] == "CURRENT":
            status = "COMPUTED"
            freshness_state = "CURRENT"
            current_eligibility = True
            profiles = source_profiles
            profile_statuses = _profile_freshness_map(
                expected_class["profile_statuses"],
                session_current=True,
                profile_state="CURRENT",
            )
        else:
            status = "PARTIAL"
            freshness_state = "PARTIAL"
            reason = "profile_missing"
            profiles = source_profiles or None
            profile_statuses = _profile_freshness_map(
                expected_class["profile_statuses"],
                session_current=False,
                profile_state="UNAVAILABLE",
            )
    else:
        ref_date, _ref_payload, ref_name, ref_class = _find_reference(
            storage_root / "daily-scan", expected
        )
        if ref_name is not None and ref_date is not None and ref_class is not None:
            status = "HISTORICAL_ONLY"
            actual_session = ref_date.isoformat()
            source_artifact = ref_name
            historical_only = True
            expected_state = (
                expected_class["state"] if expected_class is not None else None
            )
            if expected_state == "FAILED":
                freshness_state = "FAILED"
            elif expected_state is None or expected_state == "MISSING":
                freshness_state = "STALE"
            else:
                freshness_state = "MISMATCHED"
            expected_reason = (
                expected_artifact.get("reason")
                if isinstance(expected_artifact.get("reason"), str)
                else None
            )
            reason = (
                expected_reason
                if isinstance(expected_reason, str)
                else "no_computed_research_default_found"
            )
            source_profiles = ref_class["valid_profiles"]
            profiles = source_profiles or None
            profile_statuses = _profile_freshness_map(
                ref_class["profile_statuses"],
                session_current=False,
                profile_state="HISTORICAL_ONLY",
            )
        elif expected_class is not None and expected_class["state"] in {
            "FAILED",
            "MISMATCHED",
        }:
            status = (
                "NOT_COMPUTED" if expected_class["state"] == "FAILED" else "MISMATCHED"
            )
            freshness_state = expected_class["state"]
            reason = expected_class["reason"]
            profile_statuses = _profile_freshness_map(
                expected_class["profile_statuses"],
                session_current=False,
                profile_state="UNAVAILABLE",
            )
        else:
            status = "NOT_COMPUTED"
            freshness_state = "MISSING"
            reason = "no_computed_research_default_found"
            profile_statuses = _profile_freshness_map(
                {}, session_current=False, profile_state="UNAVAILABLE"
            )

    if forced_reason is None and brief["state"] == "INVALID":
        status = "MISMATCHED"
        freshness_state = "MISMATCHED"
        reason = _closed_reason(brief["reason"], "brief_status_invalid")
        profiles = None
        source_artifact = None
        actual_session = None
        current_eligibility = False
        historical_only = False
        profile_statuses = {
            name: _profile_status(name, "UNAVAILABLE", reason)
            for name in EXPECTED_PROFILES
        }

    payload = _fixed_payload(legacy_key="legacy_brief_profile")
    payload.update(
        {
            "for_session": for_session.isoformat(),
            "decision_session": actual_session,
            "expected_session": expected.isoformat() if expected is not None else None,
            "actual_session": actual_session,
            "expected_session_basis": expected_basis,
            "market_state": market_state,
            "brief_state": brief["state"],
            "brief_reason": brief["reason"],
            "status": status,
            "reason": reason,
            "missing_inputs": _normalize_missing_inputs(
                expected_artifact.get("missing_inputs")
            ),
            "freshness_state": freshness_state,
            "historical_only": historical_only,
            "current_eligibility": current_eligibility,
            "source_artifact": source_artifact,
            "expected_session_artifact": expected_artifact,
            "profiles": profiles,
            "profile_statuses": profile_statuses,
            "age_sessions": None,
            "age_calendar_days": None,
            "age_sessions_basis": "UNAVAILABLE",
            "expected_profile": PRIMARY_PROFILE,
            "expected_profiles": list(EXPECTED_PROFILES),
        }
    )
    actual_date = _parse_date(actual_session)
    age_sessions, age_basis = _age_sessions(schedules, actual_date, expected)
    payload["age_sessions"] = age_sessions
    payload["age_sessions_basis"] = age_basis
    if actual_date is not None and expected is not None:
        payload["age_calendar_days"] = (expected - actual_date).days
    failed_profiles = [
        name
        for name in EXPECTED_PROFILES
        if not profile_statuses[name]["current_eligibility"]
    ]
    alert = _update_alerts(
        state_path,
        log_path,
        view="morning",
        expected_session=expected.isoformat() if expected is not None else None,
        actual_session=actual_session,
        status=status,
        freshness_state=freshness_state,
        reason=reason,
        failed_profiles=failed_profiles,
        missing_inputs=_normalize_missing_inputs(
            expected_artifact.get("missing_inputs")
        ),
        suppress_failure=alert_suppressed,
    )
    payload["alert"] = alert
    _write_json_safe(output_path, payload)
    if log_path is not None:
        _append_line_safe(
            log_path,
            json.dumps(payload, sort_keys=True, separators=(",", ":")),
        )
    return payload


def _validate_canonical_ranking(  # noqa: C901 - closed sealed-ranking checks
    path: Path, expected: date, *, allow_empty_ranked_pool: bool = False
) -> dict[str, Any]:
    try:
        raw = _read_bytes_safe(path, _MAX_CANONICAL_BYTES)
    except FileNotFoundError:
        raise FreshnessError("canonical_ranking_missing") from None
    except FreshnessError as error:
        if error.code == "unsafe_artifact":
            raise FreshnessError("canonical_ranking_unsafe") from None
        raise FreshnessError("canonical_ranking_invalid") from None
    try:
        envelope = _as_dict(_parse_json(raw))
    except (UnicodeDecodeError, ValueError):
        raise FreshnessError("canonical_ranking_invalid") from None
    if envelope is None:
        raise FreshnessError("canonical_ranking_invalid")
    decision = _as_dict(envelope.get("decision"))
    recorded_at = envelope.get("recorded_at")
    receipt_digest = envelope.get("receipt_digest")
    if (
        decision is None
        or not isinstance(recorded_at, str)
        or not _is_hex64(receipt_digest)
    ):
        raise FreshnessError("canonical_ranking_invalid")
    if receipt_digest != _paper_digest(
        {"recorded_at": recorded_at, "decision": decision}
    ):
        raise FreshnessError("canonical_ranking_invalid")
    decision_raw = dict(decision)
    digest = decision_raw.pop("digest", None)
    if not _is_hex64(digest) or digest != _paper_digest(decision_raw):
        raise FreshnessError("canonical_ranking_invalid")
    if (
        decision.get("schema") != CANONICAL_WATCHLIST_SCHEMA
        or decision.get("profile") != CANONICAL_WATCHLIST_PROFILE
        or decision.get("status") != "WATCHLIST_ONLY"
        or decision.get("universe") != CANONICAL_UNIVERSE
        or decision.get("session") != expected.isoformat()
    ):
        raise FreshnessError("canonical_ranking_invalid")
    rows = _as_list(decision.get("ranked_pool"))
    shortlist = _as_list(decision.get("shortlist"))
    if rows is None or shortlist is None:
        raise FreshnessError("canonical_ranking_invalid")
    if not rows and (not allow_empty_ranked_pool or shortlist):
        raise FreshnessError("canonical_ranking_invalid")
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for rank, raw_row in enumerate(rows, 1):
        row = _as_dict(raw_row)
        if row is None:
            raise FreshnessError("canonical_ranking_invalid")
        symbol = row.get("symbol")
        if (
            not isinstance(symbol, str)
            or _SYMBOL.fullmatch(symbol) is None
            or symbol in seen
            or row.get("rank") != rank
            or not _is_number(row.get("score"))
        ):
            raise FreshnessError("canonical_ranking_invalid")
        seen.add(symbol)
        normalized.append(dict(row))
    if (rows and not shortlist) or len(shortlist) > 10:
        raise FreshnessError("canonical_ranking_invalid")
    shortlist_seen: set[str] = set()
    for symbol in shortlist:
        if (
            not isinstance(symbol, str)
            or _SYMBOL.fullmatch(symbol) is None
            or symbol in shortlist_seen
            or symbol not in seen
        ):
            raise FreshnessError("canonical_ranking_invalid")
        shortlist_seen.add(symbol)
    return {
        "schema": CANONICAL_WATCHLIST_SCHEMA,
        "profile": CANONICAL_WATCHLIST_PROFILE,
        "status": "WATCHLIST_ONLY",
        "universe": CANONICAL_UNIVERSE,
        "session": expected.isoformat(),
        "file": path.name,
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
        "decision_digest": digest,
        "receipt_digest": receipt_digest,
        "ranked_pool_sha256": _canonical_sha256(normalized),
    }


def _validate_seal_summary(
    path: Path, canonical: dict[str, Any], expected: date
) -> dict[str, Any]:
    payload, error, _raw = _read_json_safe(path, _MAX_CANONICAL_BYTES)
    if error is not None or payload is None:
        raise FreshnessError("rotation4_ranking_failed")
    watchlist_digest = payload.get("watchlist_digest")
    receipt_digest = payload.get("watchlist_receipt_digest")
    if (
        payload.get("status") != "RANKING_SEALED"
        or payload.get("session") != expected.isoformat()
        or not _is_hex64(watchlist_digest)
        or not _is_hex64(receipt_digest)
        or watchlist_digest != canonical.get("decision_digest")
        or receipt_digest != canonical.get("receipt_digest")
    ):
        raise FreshnessError("rotation4_ranking_failed")
    return {
        "watchlist_digest": str(watchlist_digest),
        "watchlist_receipt_digest": str(receipt_digest),
    }


def _check_seal_fingerprints(
    canonical: dict[str, Any],
    watchlist_digest: str | None,
    receipt_digest: str | None,
) -> None:
    if watchlist_digest is None and receipt_digest is None:
        return
    if not _is_hex64(watchlist_digest) or not _is_hex64(receipt_digest):
        raise FreshnessError("rotation4_ranking_failed")
    if watchlist_digest != canonical.get(
        "decision_digest"
    ) or receipt_digest != canonical.get("receipt_digest"):
        raise FreshnessError("rotation4_ranking_failed")


def _verify_shadow_entry(entry: dict[str, Any], *, target: bool) -> None:
    if target and entry.get("schema") != SHADOW_ENTRY_SCHEMA:
        raise FreshnessError("shadow_entry_invalid")
    recorded = entry.get("entry_sha256")
    if not _is_hex64(recorded):
        raise FreshnessError("shadow_entry_invalid")
    core = {
        key: value
        for key, value in entry.items()
        if key not in {"entry_sha256", "input_identity", "input_identity_sha256"}
    }
    if recorded != _canonical_sha256(core):
        raise FreshnessError("shadow_ledger_corrupt")
    has_identity = "input_identity" in entry
    has_identity_sha = "input_identity_sha256" in entry
    if not target and not has_identity and not has_identity_sha:
        return
    if not has_identity or not has_identity_sha:
        raise FreshnessError(
            "shadow_entry_invalid" if target else "shadow_ledger_corrupt"
        )
    identity = _as_dict(entry.get("input_identity"))
    identity_sha = entry.get("input_identity_sha256")
    if identity is None or not _is_hex64(identity_sha):
        raise FreshnessError("shadow_entry_invalid")
    if identity_sha != _canonical_sha256(identity):
        raise FreshnessError("shadow_ledger_corrupt")


def _load_shadow_entry(  # noqa: C901 - closed ledger validation
    ledger_path: Path, expected: date
) -> dict[str, Any]:
    try:
        raw = _read_bytes_safe(ledger_path, _MAX_LEDGER_BYTES)
    except FileNotFoundError:
        raise FreshnessError("shadow_ledger_missing") from None
    except FreshnessError as error:
        if error.code == "unsafe_artifact":
            raise FreshnessError("shadow_ledger_unsafe") from None
        raise FreshnessError("shadow_ledger_corrupt") from None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise FreshnessError("shadow_ledger_corrupt") from None
    matches: list[dict[str, Any]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            row = _as_dict(_parse_json(line.encode("utf-8")))
        except (UnicodeDecodeError, ValueError):
            raise FreshnessError("shadow_ledger_corrupt") from None
        if row is None:
            raise FreshnessError("shadow_ledger_corrupt")
        is_target = row.get("decision_session") == expected.isoformat()
        _verify_shadow_entry(row, target=is_target)
        if is_target:
            matches.append(row)
    if not matches:
        raise FreshnessError("shadow_entry_missing")
    if len(matches) > 1:
        raise FreshnessError("shadow_entry_duplicate")
    return matches[0]


def _validate_summary(
    summary: dict[str, Any],
    entry: dict[str, Any],
    expected: date,
    entry_profiles: dict[str, dict[str, Any]],
) -> None:
    if summary.get("schema") != SCHEMA:
        raise FreshnessError("shadow_summary_mismatch")
    if summary.get("status") not in {"RECORDED", "DUPLICATE_SKIPPED"}:
        raise FreshnessError("shadow_summary_mismatch")
    if summary.get("decision_session") != expected.isoformat():
        raise FreshnessError("shadow_summary_mismatch")
    if _validate_identity(summary):
        raise FreshnessError("shadow_summary_mismatch")
    if summary.get("entry_sha256") != entry.get("entry_sha256"):
        raise FreshnessError("shadow_summary_mismatch")
    if summary.get("input_identity_sha256") != entry.get("input_identity_sha256"):
        raise FreshnessError("shadow_summary_mismatch")
    valid, _statuses = _validate_profiles(summary)
    if set(valid) != set(entry_profiles):
        raise FreshnessError("shadow_summary_mismatch")
    for name in valid:
        if valid.get(name) != entry_profiles.get(name):
            raise FreshnessError("shadow_summary_mismatch")


def _bind_shadow_identity(  # noqa: C901 - closed input identity checks
    entry: dict[str, Any], canonical: dict[str, Any], expected: date
) -> dict[str, Any]:
    identity = _as_dict(entry.get("input_identity"))
    if (
        identity is None
        or identity.get("schema") != SHADOW_INPUT_SCHEMA
        or identity.get("decision_session") != expected.isoformat()
    ):
        raise FreshnessError("input_identity_mismatch")
    ranked = _as_dict(identity.get("ranked_pool"))
    if (
        ranked is None
        or ranked.get("source") != "canonical_sealed_ranked_watchlist"
        or ranked.get("session") != expected.isoformat()
        or ranked.get("file") != canonical["file"]
        or ranked.get("raw_sha256") != canonical["raw_sha256"]
        or ranked.get("receipt_digest") != canonical["receipt_digest"]
        or ranked.get("ranked_pool_sha256") != canonical["ranked_pool_sha256"]
    ):
        raise FreshnessError("input_identity_mismatch")
    adjusted = _as_dict(identity.get("adjusted_daily"))
    if (
        adjusted is None
        or adjusted.get("status") not in _ADJUSTED_STATUS_VALUES
        or not all(
            _is_hex64(adjusted.get(key))
            for key in ("files_sha256", "bars_sha256", "revision_id")
        )
        or not all(
            type(adjusted.get(key)) is int and 0 <= adjusted[key] <= 10_000_000
            for key in ("file_count", "bar_count")
        )
    ):
        raise FreshnessError("input_identity_mismatch")

    def safe_identity_part(value: object) -> dict[str, Any] | None:
        if value is None:
            return None
        value_map = _as_dict(value)
        if value_map is None:
            raise FreshnessError("input_identity_mismatch")
        result: dict[str, Any] = {}
        for key in ("file", "session", "schema"):
            item = value_map.get(key)
            if item is None:
                continue
            valid = (
                isinstance(item, str) and _SAFE_FILE_RE.fullmatch(item) is not None
                if key == "file"
                else _parse_date(item) is not None
                if key == "session"
                else item in _INPUT_SCHEMA_NAMES
            )
            if not valid:
                raise FreshnessError("input_identity_mismatch")
            result[key] = str(item)
        for key in (
            "raw_sha256",
            "receipt_digest",
            "ranked_pool_sha256",
            "revision_id",
        ):
            item = value_map.get(key)
            if item is None:
                continue
            if not _is_hex64(item):
                raise FreshnessError("input_identity_mismatch")
            result[key] = str(item)
        return result or None

    return {
        "schema": SHADOW_INPUT_SCHEMA,
        "decision_session": expected.isoformat(),
        "ranked_pool": safe_identity_part(ranked),
        "breadth": safe_identity_part(identity.get("breadth")),
        "adjusted_daily": {
            "status": str(adjusted["status"]),
            "file_count": int(adjusted["file_count"]),
            "bar_count": int(adjusted["bar_count"]),
            "files_sha256": str(adjusted["files_sha256"]),
            "bars_sha256": str(adjusted["bars_sha256"]),
            "revision_id": str(adjusted["revision_id"]),
        },
    }


_REPORT_HEADING = "## Default research profile (`#644`)"


def _report_section(payload: dict[str, Any]) -> str:
    lines = [
        _REPORT_HEADING,
        "",
        f"- Status: `{payload['status']}`"
        + (f" (`{payload['reason']}`)" if payload.get("reason") else ""),
        "- Retained `pass_report.py` ranking above uses legacy scheduled profile `swing-growth-v3` (NOT `NOVOL25_RETAIN`).",
        "- Primary research default: `GATE_RANK_NOVOL_PLUS_RETAIN` (`NOVOL25_RETAIN`); frozen comparison benchmark: `BASELINE_R4` (computed separately via `forward_paper_shadow.py`).",
        "- Research-only metadata: `research_only: true`, `promotion: owner_approved_research_default_2026_12_29`, `historical_max_dd_25bps_pct: 26.07` (`26.07%`, `+1.07 pp` above the strict `25%` ceiling), `no_auto_execution: true`. This research default does not relax any risk ceiling or change live/broker/GTT/order defaults.",
        "- Breadth is display-only for uncapped `NOVOL25_RETAIN` (no exposure cap); CLI `pct_positive_60d` and backtest `context.features[1][4]` are not identical metrics (documented in `docs/prd/2026-12-27-forward-paper-shadow-tracker.md`).",
        f"- Freshness: expected `{payload['expected_session']}`; actual `{payload['actual_session']}`; state `{payload['freshness_state']}`; current eligibility `{payload['current_eligibility']}`; historical-only `{payload['historical_only']}`; age sessions `{payload['age_sessions']}`.",
    ]
    if payload["status"] == "COMPUTED" and payload.get("current_eligibility"):
        profiles_map = cast("dict[str, Any]", payload["profiles"])
        for name in (PRIMARY_PROFILE, COMPARISON_PROFILE):
            pdata = _as_dict(profiles_map.get(name)) or {}
            raw_symbols = _as_list(pdata.get("symbols")) or []
            syms = ", ".join(str(s) for s in raw_symbols) or "(none)"
            lines.append(f"- `{name}` (`{payload.get('decision_session')}`): {syms}")
    elif _as_dict(payload.get("profile_statuses")) is not None:
        statuses = cast("dict[str, Any]", payload["profile_statuses"])
        summary = ", ".join(
            f"{name}={(_as_dict(statuses.get(name)) or {}).get('status', 'UNKNOWN')}"
            for name in EXPECTED_PROFILES
        )
        lines.append(
            f"- Non-current profile statuses (no current candidates): {summary}."
        )
    return "\n".join(lines) + "\n"


def _replace_report_section(existing: str, section: str) -> str:
    lines = existing.splitlines(keepends=True)
    starts = [
        index
        for index, line in enumerate(lines)
        if line.rstrip("\r\n") == _REPORT_HEADING
    ]
    if not starts:
        return existing + ("\n" if existing else "") + section
    ranges: list[tuple[int, int]] = []
    for start in starts:
        if ranges and start < ranges[-1][1]:
            continue
        end = start + 1
        if end < len(lines) and lines[end].strip() == "":
            end += 1
        while end < len(lines) and lines[end].startswith("- "):
            end += 1
        ranges.append((start, end))
    parts: list[str] = []
    position = 0
    for number, (start, end) in enumerate(ranges):
        parts.append("".join(lines[position:start]))
        if number == 0:
            parts.append(section)
        position = end
    parts.append("".join(lines[position:]))
    return "".join(parts)


def _append_report(report_path: Path | None, payload: dict[str, Any]) -> None:
    if report_path is None:
        return
    section = _report_section(payload)
    try:
        raw = _read_bytes_safe(report_path, _MAX_REPORT_BYTES)
    except FileNotFoundError:
        existing = ""
    else:
        try:
            existing = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise FreshnessError("unsafe_artifact") from None
    _write_text_safe(report_path, _replace_report_section(existing, section))


def evaluate_after_close(  # noqa: C901 - explicit artifact state projection
    *,
    storage_root: Path,
    log_dir: Path,
    session: date,
    output_path: Path,
    report_path: Path | None,
    log_path: Path | None,
    state_path: Path | None,
    shadow_output: Path | None,
    shadow_ledger: Path | None,
    canonical_ranking: Path | None,
    evidence_output: Path | None,
    shadow_exit: int,
    shadow_not_run: bool,
    missing_inputs: list[str],
    forced_failure: str | None = None,
    seal_watchlist_digest: str | None = None,
    seal_receipt_digest: str | None = None,
) -> dict[str, Any]:
    del storage_root  # only explicit paths below are read; no root walk
    expected = session.isoformat()
    if evidence_output is None:
        evidence_output = log_dir / f"research-default-evidence-{expected}.json"
    persistent_log = _persistent_alert_log(state_path)
    _prepare_paths(
        output_path,
        report_path,
        log_path,
        state_path,
        persistent_log,
        evidence_output,
    )
    _load_state(state_path)
    missing = _normalize_missing_inputs(missing_inputs)
    status = "NOT_COMPUTED"
    freshness_state = "MISSING"
    reason: str | None = None
    actual_session: str | None = None
    profiles: dict[str, dict[str, Any]] | None = None
    profile_statuses = _profile_freshness_map(
        {}, session_current=False, profile_state="UNAVAILABLE"
    )
    evidence_reference: dict[str, Any] | None = None
    evidence_sha256: str | None = None
    entry_sha256: str | None = None
    input_identity_sha256: str | None = None
    breadth_pct: object = None
    top20_scored: object = None
    source_artifact: str | None = None

    try:
        if forced_failure is not None:
            reason = _closed_reason(forced_failure, "freshness_failure_unclassified")
            freshness_state = "FAILED"
        elif missing:
            reason = "missing_inputs"
            freshness_state = "MISSING"
        elif shadow_not_run:
            reason = "shadow_not_run"
            freshness_state = "FAILED"
        elif shadow_exit != 0:
            reason = _closed_reason(
                f"shadow_exit_{shadow_exit}", "invalid_shadow_output"
            )
            freshness_state = "FAILED"
        else:
            if canonical_ranking is None:
                raise FreshnessError("canonical_ranking_missing")
            if shadow_ledger is None:
                raise FreshnessError("shadow_ledger_missing")
            if shadow_output is None:
                raise FreshnessError("missing_shadow_output")
            canonical = _validate_canonical_ranking(canonical_ranking, session)
            _check_seal_fingerprints(
                canonical, seal_watchlist_digest, seal_receipt_digest
            )
            entry = _load_shadow_entry(shadow_ledger, session)
            entry_identity_reasons = _validate_identity(
                entry, schema=SHADOW_ENTRY_SCHEMA
            )
            if entry_identity_reasons:
                raise FreshnessError("source_metadata_mismatch")
            entry_profiles, entry_statuses = _validate_profiles(entry)
            if not entry_profiles:
                raise FreshnessError("no_profiles_valid")
            bound_identity = _bind_shadow_identity(entry, canonical, session)
            summary, summary_error, _raw = _read_json_safe(shadow_output)
            if summary_error is not None or summary is None:
                if summary_error == "missing_artifact":
                    raise FreshnessError("shadow_summary_missing")
                if summary_error == "unsafe_artifact":
                    raise FreshnessError("shadow_summary_unsafe")
                raise FreshnessError("shadow_summary_invalid")
            _validate_summary(summary, entry, session, entry_profiles)
            actual_session = expected
            entry_sha256 = str(entry["entry_sha256"])
            input_identity_sha256 = str(entry["input_identity_sha256"])
            breadth_pct = entry.get("breadth_pct")
            top20_scored = entry.get("top20_scored")
            profiles = entry_profiles
            if len(entry_profiles) == len(EXPECTED_PROFILES):
                status = "COMPUTED"
                freshness_state = "CURRENT"
                reason = None
                profile_statuses = _profile_freshness_map(
                    entry_statuses,
                    session_current=True,
                    profile_state="CURRENT",
                )
                evidence_reference = {
                    "schema": EVIDENCE_SCHEMA,
                    "expected_session": expected,
                    "actual_session": expected,
                    "canonical_ranking": canonical,
                    "shadow_ledger_entry": {
                        "schema": SHADOW_ENTRY_SCHEMA,
                        "decision_session": expected,
                        "file": shadow_ledger.name,
                        "entry_sha256": entry_sha256,
                        "input_identity_sha256": input_identity_sha256,
                        "input_identity": bound_identity,
                        "primary_profile": PRIMARY_PROFILE,
                        "primary_profile_alias": PRIMARY_ALIAS,
                        "comparison_profile": COMPARISON_PROFILE,
                    },
                    "recorded_at": datetime.now(_IST).isoformat(timespec="seconds"),
                }
                evidence_sha256 = _canonical_sha256(evidence_reference)
                _write_json_safe(evidence_output, evidence_reference)
                source_artifact = evidence_output.name
            else:
                status = "PARTIAL"
                freshness_state = "PARTIAL"
                reason = "profile_missing"
                profile_statuses = _profile_freshness_map(
                    entry_statuses,
                    session_current=False,
                    profile_state="UNAVAILABLE",
                )
    except FreshnessError as error:
        status = (
            "NOT_COMPUTED"
            if error.code
            in {
                "no_profiles_valid",
                "shadow_ledger_missing",
                "shadow_entry_missing",
                "canonical_ranking_missing",
                "missing_shadow_output",
                "rotation4_ranking_failed",
            }
            else "MISMATCHED"
        )
        freshness_state = (
            "MISSING"
            if error.code
            in {
                "shadow_ledger_missing",
                "canonical_ranking_missing",
                "missing_shadow_output",
            }
            else "FAILED"
            if status == "NOT_COMPUTED"
            else "MISMATCHED"
        )
        reason = _closed_reason(error.code, "source_reason_unavailable")
        profiles = None
        actual_session = None
        profile_statuses = _profile_freshness_map(
            {}, session_current=False, profile_state="UNAVAILABLE"
        )
        evidence_reference = None
        evidence_sha256 = None
        entry_sha256 = None
        input_identity_sha256 = None
        source_artifact = None
        breadth_pct = None
        top20_scored = None

    is_current = (
        status == "COMPUTED"
        and freshness_state == "CURRENT"
        and source_artifact is not None
        and evidence_reference is not None
        and evidence_sha256 is not None
    )
    verified_partial = (
        status == "PARTIAL"
        and freshness_state == "PARTIAL"
        and actual_session == expected
    )
    if not is_current:
        if os.path.lexists(evidence_output):
            _remove_file_safe(evidence_output)
        evidence_reference = None
        evidence_sha256 = None
        entry_sha256 = None
        input_identity_sha256 = None
        source_artifact = None
        breadth_pct = None
        top20_scored = None
        if not verified_partial:
            actual_session = None
    payload = _fixed_payload(legacy_key="legacy_pass_report_profile")
    payload.update(
        {
            "decision_session": actual_session,
            "expected_session": expected,
            "actual_session": actual_session,
            "expected_session_basis": "EXPECTED_RUN_SESSION",
            "market_state": "AFTER_CLOSE",
            "status": status,
            "reason": reason,
            "missing_inputs": missing,
            "freshness_state": freshness_state,
            "historical_only": False,
            "current_eligibility": is_current,
            "source_artifact": source_artifact,
            "evidence_reference": evidence_reference,
            "evidence_sha256": evidence_sha256,
            "expected_session_artifact": {
                "status": "COMPUTED" if is_current else freshness_state,
                "source_artifact": source_artifact,
                "decision_session": actual_session,
                "reason": reason,
                "missing_inputs": missing,
            },
            "profiles": profiles,
            "profile_statuses": profile_statuses,
            "age_sessions": 0 if is_current else None,
            "age_sessions_basis": "SESSION_MATCH" if is_current else "UNAVAILABLE",
            "age_calendar_days": 0 if is_current else None,
            "expected_profile": PRIMARY_PROFILE,
            "expected_profiles": list(EXPECTED_PROFILES),
            "entry_sha256": entry_sha256,
            "input_identity_sha256": input_identity_sha256,
            "breadth_pct": breadth_pct
            if _is_number(breadth_pct) or breadth_pct is None
            else None,
            "top20_scored": top20_scored if type(top20_scored) is int else None,
        }
    )
    failed_profiles = [
        name
        for name in EXPECTED_PROFILES
        if not profile_statuses[name]["current_eligibility"]
    ]
    alert = _update_alerts(
        state_path,
        log_path,
        view="after_close",
        expected_session=expected,
        actual_session=actual_session,
        status=status,
        freshness_state=freshness_state,
        reason=reason,
        failed_profiles=failed_profiles,
        missing_inputs=missing,
    )
    payload["alert"] = alert
    _write_json_safe(output_path, payload)
    _append_report(report_path, payload)
    return payload


def _date_arg(value: str) -> date:
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise argparse.ArgumentTypeError("date must be YYYY-MM-DD")
    return parsed


def _run_failure(args: argparse.Namespace) -> int:
    reason = _closed_reason(args.reason, "freshness_failure_unclassified")
    if args.view == "morning":
        evaluate_morning(
            storage_root=args.storage_root,
            for_session=args.session,
            output_path=args.output,
            log_path=args.log,
            state_path=args.state,
            brief_path=args.brief,
            forced_failure=reason,
        )
    else:
        evaluate_after_close(
            storage_root=args.storage_root,
            log_dir=args.log_dir or args.output.parent,
            session=args.session,
            output_path=args.output,
            report_path=args.report,
            log_path=args.log,
            state_path=args.state,
            shadow_output=None,
            shadow_ledger=None,
            canonical_ranking=None,
            evidence_output=args.evidence_output,
            shadow_exit=0,
            shadow_not_run=False,
            missing_inputs=[],
            forced_failure=reason,
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    morning = sub.add_parser("morning")
    morning.add_argument("--storage-root", type=Path, required=True)
    morning.add_argument("--for-session", type=_date_arg, required=True)
    morning.add_argument("--output", type=Path, required=True)
    morning.add_argument("--log", type=Path)
    morning.add_argument("--state", type=Path)
    morning.add_argument("--brief", type=Path)
    morning.add_argument("--cli-exit", type=int, default=0)
    after = sub.add_parser("after-close")
    after.add_argument("--storage-root", type=Path, required=True)
    after.add_argument("--log-dir", type=Path, required=True)
    after.add_argument("--session", type=_date_arg, required=True)
    after.add_argument("--output", type=Path, required=True)
    after.add_argument("--report", type=Path)
    after.add_argument("--log", type=Path)
    after.add_argument("--state", type=Path)
    after.add_argument("--shadow-output", type=Path)
    after.add_argument("--shadow-ledger", type=Path)
    after.add_argument("--canonical-ranking", type=Path)
    after.add_argument("--evidence-output", type=Path)
    after.add_argument("--shadow-exit", type=int, default=0)
    after.add_argument("--shadow-not-run", action="store_true")
    after.add_argument("--missing-input", action="append", default=[])
    after.add_argument("--seal-watchlist-digest")
    after.add_argument("--seal-receipt-digest")
    validate_seal = sub.add_parser("validate-seal")
    validate_seal.add_argument("--seal-summary", type=Path, required=True)
    validate_seal.add_argument("--canonical-ranking", type=Path, required=True)
    validate_seal.add_argument("--session", type=_date_arg, required=True)
    calendar_status = sub.add_parser("calendar-status")
    calendar_status.add_argument("--storage-root", type=Path, required=True)
    calendar_status.add_argument("--date", type=_date_arg, required=True)
    failure = sub.add_parser("failure")
    failure.add_argument("--view", choices=("morning", "after-close"), required=True)
    failure.add_argument("--storage-root", type=Path, required=True)
    failure.add_argument("--session", type=_date_arg, required=True)
    failure.add_argument("--output", type=Path, required=True)
    failure.add_argument("--log-dir", type=Path)
    failure.add_argument("--report", type=Path)
    failure.add_argument("--log", type=Path)
    failure.add_argument("--state", type=Path)
    failure.add_argument("--brief", type=Path)
    failure.add_argument("--evidence-output", type=Path)
    failure.add_argument("--reason", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "calendar-status":
            schedules = _load_schedules(args.storage_root)
            state = (
                _calendar_day_status(schedules, args.date, args.date)
                if schedules
                else "UNKNOWN"
            )
            print(state if state in {"TRADING", "CLOSED"} else "UNKNOWN")
            return 0
        if args.command == "morning":
            evaluate_morning(
                storage_root=args.storage_root,
                for_session=args.for_session,
                output_path=args.output,
                log_path=args.log,
                state_path=args.state,
                brief_path=args.brief,
                cli_exit=args.cli_exit,
            )
            return 0
        if args.command == "validate-seal":
            canonical = _validate_canonical_ranking(
                args.canonical_ranking,
                args.session,
                allow_empty_ranked_pool=True,
            )
            seal = _validate_seal_summary(args.seal_summary, canonical, args.session)
            print(seal["watchlist_digest"], seal["watchlist_receipt_digest"])
            return 0
        if args.command == "failure":
            return _run_failure(args)
        evaluate_after_close(
            storage_root=args.storage_root,
            log_dir=args.log_dir,
            session=args.session,
            output_path=args.output,
            report_path=args.report,
            log_path=args.log,
            state_path=args.state,
            shadow_output=args.shadow_output,
            shadow_ledger=args.shadow_ledger,
            canonical_ranking=args.canonical_ranking,
            evidence_output=args.evidence_output,
            shadow_exit=args.shadow_exit,
            shadow_not_run=args.shadow_not_run,
            missing_inputs=list(args.missing_input),
            seal_watchlist_digest=args.seal_watchlist_digest,
            seal_receipt_digest=args.seal_receipt_digest,
        )
        return 0
    except StateCorrupt as error:
        print(f"freshness_state_corrupt: {error.code}", file=sys.stderr)
        return PREFLIGHT_EXIT
    except FreshnessError as error:
        code = _closed_reason(error.code, "unsafe_artifact")
        print(f"freshness_error: {code}", file=sys.stderr)
        return PREFLIGHT_EXIT


if __name__ == "__main__":
    raise SystemExit(main())
