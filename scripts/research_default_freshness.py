#!/usr/bin/env python3
"""Explicit freshness and alert-dedupe projection for research-default output.

This helper is deliberately standard-library only and offline. It compares the
expected completed NSE session with the actual artifact/session, evaluates the
research-default profiles independently, marks historical/reference output as
non-current, and records one alert per distinct active failure with recovery
clearing. It never computes rankings, reads private account data, calls a
provider, or changes trading rules/defaults.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SCHEMA = "research-default-profile@v1"
STATE_SCHEMA = "scan-freshness-alert-state@v1"
PRIMARY_PROFILE = "GATE_RANK_NOVOL_PLUS_RETAIN"
PRIMARY_ALIAS = "NOVOL25_RETAIN"
COMPARISON_PROFILE = "BASELINE_R4"
EXPECTED_PROFILES = (PRIMARY_PROFILE, COMPARISON_PROFILE)
EXPECTED_ROLES = {
    PRIMARY_PROFILE: "PRIMARY_DEFAULT_RESEARCH",
    COMPARISON_PROFILE: "COMPARISON_BASELINE",
}
_IST = timezone(timedelta(hours=5, minutes=30))
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
_ARTIFACT_NAME = re.compile(r"research-default-(\d{4}-\d{2}-\d{2})\.json\Z")
_MAX_BYTES = 4 * 1024 * 1024


def _parse_date(value: object) -> date | None:
    if not isinstance(value, str) or _DATE.fullmatch(value) is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _read_json(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    try:
        if path.is_symlink():
            return None, "unsafe_artifact"
        if not path.exists():
            return None, "missing_artifact"
        if not path.is_file() or path.stat().st_size > _MAX_BYTES:
            return None, "unsafe_artifact"
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None, "unreadable_artifact"
    if not isinstance(payload, dict):
        return None, "invalid_artifact"
    return payload, None


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        prefix=f".{path.name}.",
        delete=False,
    ) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(payload, handle, indent=2, sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            with contextlib.suppress(OSError):
                temporary.unlink()
            raise
    try:
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise


def _append_log(path: Path | None, line: str) -> None:
    if path is None:
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line.rstrip("\n") + "\n")


def _calendar_coverage(storage_root: Path) -> list[dict[str, Any]]:
    coverage: list[dict[str, Any]] = []
    for path in sorted(storage_root.rglob("*.json")):
        if "calendar-schedules" not in path.parts:
            continue
        if len(coverage) >= 200:
            break
        payload, error = _read_json(path)
        if error is not None or payload is None:
            continue
        covered_from = _parse_date(payload.get("covered_from"))
        covered_to = _parse_date(payload.get("covered_to"))
        as_of = payload.get("as_of")
        closures = payload.get("closures")
        sessions = payload.get("sessions")
        if (
            covered_from is None
            or covered_to is None
            or covered_from > covered_to
            or not isinstance(as_of, str)
            or not isinstance(closures, list)
            or not isinstance(sessions, list)
        ):
            continue
        closure_dates = {
            day
            for item in closures
            if isinstance(item, dict)
            and (day := _parse_date(item.get("trade_date"))) is not None
        }
        session_dates = {
            day
            for item in sessions
            if isinstance(item, dict)
            and (day := _parse_date(item.get("trade_date"))) is not None
        }
        coverage.append(
            {
                "as_of": as_of,
                "covered_from": covered_from,
                "covered_to": covered_to,
                "closures": closure_dates,
                "sessions": session_dates,
            }
        )
    coverage.sort(key=lambda item: str(item["as_of"]), reverse=True)
    return coverage


def _calendar_decision(
    coverage: list[dict[str, Any]], target: date
) -> tuple[str, dict[str, Any] | None]:
    for entry in coverage:
        if not entry["covered_from"] <= target <= entry["covered_to"]:
            continue
        if target in entry["closures"]:
            return "CLOSED", entry
        if entry["sessions"]:
            return ("TRADING" if target in entry["sessions"] else "CLOSED"), entry
        return ("TRADING" if target.weekday() < 5 else "CLOSED"), entry
    if target.weekday() >= 5:
        return "CLOSED", None
    return "UNKNOWN", None


def _prior_trading_session(coverage: list[dict[str, Any]], target: date) -> date | None:
    cursor = target - timedelta(days=1)
    for _ in range(45):
        decision, _entry = _calendar_decision(coverage, cursor)
        if decision == "TRADING":
            return cursor
        if decision == "UNKNOWN":
            return None
        cursor -= timedelta(days=1)
    return None


def _prior_weekday(target: date) -> date:
    cursor = target - timedelta(days=1)
    while cursor.weekday() >= 5:
        cursor -= timedelta(days=1)
    return cursor


def _age_sessions(
    actual: date | None,
    expected: date | None,
    coverage: list[dict[str, Any]],
) -> tuple[int | None, str]:
    if actual is None or expected is None:
        return None, "UNAVAILABLE"
    if actual == expected:
        return 0, "SESSION_MATCH"
    if actual > expected:
        return None, "MISMATCHED"
    cursor = actual + timedelta(days=1)
    count = 0
    basis = "RETAINED_NSE_CALENDAR"
    while cursor <= expected:
        decision, _entry = _calendar_decision(coverage, cursor)
        if decision == "UNKNOWN":
            basis = "WEEKDAY_FALLBACK"
            break
        if decision == "TRADING":
            count += 1
        cursor += timedelta(days=1)
    else:
        return count, basis
    fallback = sum(
        1
        for offset in range(1, (expected - actual).days + 1)
        if (actual + timedelta(days=offset)).weekday() < 5
    )
    return fallback, basis


def _profile_status(name: str, status: str, reason: str | None) -> dict[str, Any]:
    return {
        "expected_profile": name,
        "actual_profile": name if status == "VALID" else None,
        "status": status,
        "reason": reason,
        "current_eligibility": False,
    }


def _validate_profiles(  # noqa: C901 - closed profile identity matrix
    payload: dict[str, Any], *, require_schema: bool
) -> tuple[list[str], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    identity_reasons: list[str] = []
    schema = payload.get("schema")
    if (require_schema and schema != SCHEMA) or (
        schema is not None and schema != SCHEMA
    ):
        identity_reasons.append("schema_mismatch")
    declared_default = payload.get("default_research_profile")
    primary_other = payload.get("primary_profile")
    if declared_default is None and primary_other is None:
        identity_reasons.append("default_profile_missing")
    identity_reasons.extend(
        "default_profile_mismatch"
        for value in (declared_default, primary_other)
        if value is not None and value != PRIMARY_PROFILE
    )
    alias = payload.get("default_research_profile_alias")
    if alias is not None and alias != PRIMARY_ALIAS:
        identity_reasons.append("default_profile_alias_mismatch")
    comparison = payload.get("comparison_profile")
    if comparison is None:
        identity_reasons.append("comparison_profile_missing")
    elif comparison != COMPARISON_PROFILE:
        identity_reasons.append("comparison_profile_mismatch")

    statuses: dict[str, dict[str, Any]] = {}
    valid: dict[str, dict[str, Any]] = {}
    raw_profiles = payload.get("profiles")
    if not isinstance(raw_profiles, dict):
        for name in EXPECTED_PROFILES:
            statuses[name] = _profile_status(name, "MISSING", "profiles_missing")
        return sorted(set(identity_reasons)), valid, statuses
    for name in EXPECTED_PROFILES:
        raw = raw_profiles.get(name)
        if not isinstance(raw, dict):
            statuses[name] = _profile_status(name, "MISSING", "profile_missing")
            continue
        raw_name = raw.get("profile")
        if raw_name is not None and raw_name != name:
            statuses[name] = _profile_status(name, "INVALID", "profile_name_mismatch")
            continue
        role = raw.get("role")
        if role is not None and role != EXPECTED_ROLES[name]:
            statuses[name] = _profile_status(name, "INVALID", "profile_role_mismatch")
            continue
        symbols = raw.get("symbols")
        if not isinstance(symbols, list) or any(
            not isinstance(symbol, str) or not symbol for symbol in symbols
        ):
            statuses[name] = _profile_status(name, "INVALID", "profile_symbols_invalid")
            continue
        statuses[name] = _profile_status(name, "VALID", None)
        valid[name] = raw
    return sorted(set(identity_reasons)), valid, statuses


def _classify_artifact(  # noqa: C901 - explicit state precedence matrix
    payload: dict[str, Any],
    *,
    expected: date,
    filename_date: date | None,
    require_schema: bool,
) -> dict[str, Any]:
    declared_status = payload.get("status")
    decision = _parse_date(payload.get("decision_session"))
    result: dict[str, Any] = {
        "state": "MISMATCHED",
        "reason": None,
        "identity_reasons": [],
        "valid_profiles": {},
        "profile_statuses": {},
        "decision_session": decision.isoformat() if decision else None,
        "declared_status": declared_status,
        "missing_inputs": [],
    }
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
    if declared_status in {"NOT_COMPUTED", "FAILED"}:
        result["state"] = "FAILED"
        reason = payload.get("reason")
        result["reason"] = (
            reason if isinstance(reason, str) and reason else "not_computed"
        )
        missing = payload.get("missing_inputs")
        if isinstance(missing, list):
            result["missing_inputs"] = [
                str(item) for item in missing if isinstance(item, str)
            ]
        identity_reasons, valid, statuses = _validate_profiles(
            payload, require_schema=require_schema
        )
        result["identity_reasons"] = identity_reasons
        result["valid_profiles"] = valid
        result["profile_statuses"] = statuses
        return result
    identity_reasons, valid, statuses = _validate_profiles(
        payload, require_schema=require_schema
    )
    result["identity_reasons"] = identity_reasons
    result["valid_profiles"] = valid
    result["profile_statuses"] = statuses
    if identity_reasons:
        result["state"] = "MISMATCHED"
        result["reason"] = identity_reasons[0]
        return result
    if declared_status == "MISMATCHED":
        result["state"] = "MISMATCHED"
        reason = payload.get("reason")
        result["reason"] = (
            reason if isinstance(reason, str) and reason else "declared_mismatched"
        )
        return result
    missing = [
        f"{name}:{statuses[name]['status'].lower()}"
        for name in EXPECTED_PROFILES
        if name not in valid
    ]
    if not valid:
        result["state"] = "FAILED"
        result["reason"] = missing[0] if missing else "profile_missing"
        return result
    if declared_status == "PARTIAL" or missing:
        result["state"] = "PARTIAL"
        reason = payload.get("reason")
        if not isinstance(reason, str) or not reason:
            reason = ",".join(missing) if missing else "declared_partial"
        result["reason"] = reason
        return result
    if declared_status not in (None, "COMPUTED"):
        result["state"] = "MISMATCHED"
        result["reason"] = "unsupported_status"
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
        result[name] = status
    return result


def _metadata_defaults(*, legacy_key: str) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "default_research_profile": PRIMARY_PROFILE,
        "default_research_profile_alias": PRIMARY_ALIAS,
        "comparison_profile": COMPARISON_PROFILE,
        "profile_order": [PRIMARY_PROFILE, COMPARISON_PROFILE],
        legacy_key: "swing-growth-v3",
        "research_only": True,
        "promotion": "owner_approved_research_default_2026_12_29",
        "historical_max_dd_25bps_pct": 26.07,
        "historical_max_dd_25bps_excess_pp": 1.07,
        "historical_max_dd_ceiling_pct": 25.0,
        "no_auto_execution": True,
        "breadth_policy": "DISPLAY_ONLY_NO_EXPOSURE_CAP",
        "breadth_parity": "EXACT_DISCREPANCY_DOCUMENTED",
        "entry_sha256": None,
        "profiles": None,
    }


def _base_payload(source: dict[str, Any] | None, *, legacy_key: str) -> dict[str, Any]:
    payload = _metadata_defaults(legacy_key=legacy_key)
    if source is not None:
        for key, value in source.items():
            if key in {
                "schema",
                "default_research_profile",
                "default_research_profile_alias",
                "comparison_profile",
                "profile_order",
                "research_only",
                "promotion",
                "historical_max_dd_25bps_pct",
                "historical_max_dd_25bps_excess_pp",
                "historical_max_dd_ceiling_pct",
                "no_auto_execution",
                "breadth_policy",
                "breadth_parity",
                "entry_sha256",
                "profiles",
            }:
                continue
            payload[key] = value
    for key, value in _metadata_defaults(legacy_key=legacy_key).items():
        if key in {
            "schema",
            "default_research_profile",
            "default_research_profile_alias",
            "comparison_profile",
            "profile_order",
            legacy_key,
            "research_only",
            "promotion",
            "historical_max_dd_25bps_pct",
            "historical_max_dd_25bps_excess_pp",
            "historical_max_dd_ceiling_pct",
            "no_auto_execution",
            "breadth_policy",
            "breadth_parity",
        }:
            payload[key] = value
    if source is not None:
        for key in (
            "legacy_brief_profile",
            "legacy_pass_report_profile",
            "default_research_profile_alias",
            "comparison_profile",
        ):
            if key in source and isinstance(source[key], str):
                payload[key] = source[key]
    return payload


def _update_alerts(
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
) -> dict[str, Any]:
    now = datetime.now(_IST).isoformat(timespec="seconds")
    persistent_log = (
        state_path.with_name("freshness-alerts.log") if state_path is not None else None
    )

    def emit(line: str) -> None:
        _append_log(log_path, line)
        if persistent_log is not None and persistent_log != log_path:
            _append_log(persistent_log, line)

    state: dict[str, Any] = {"schema": STATE_SCHEMA, "active": {}, "events": []}
    if state_path is not None:
        loaded, error = _read_json(state_path)
        if error is None and loaded is not None:
            active = loaded.get("active")
            events = loaded.get("events")
            state = {
                "schema": STATE_SCHEMA,
                "active": active if isinstance(active, dict) else {},
                "events": events if isinstance(events, list) else [],
            }
    active = state["active"]
    events = state["events"]
    failure = freshness_state != "CURRENT"
    summary: dict[str, Any] = {
        "alert_emitted": False,
        "deduped": False,
        "recovered": False,
        "key": None,
        "active_count": len(active),
    }
    if failure:
        key = "|".join(
            [
                view,
                expected_session or "-",
                status,
                freshness_state,
                actual_session or "-",
                reason or "-",
                ",".join(failed_profiles) or "-",
            ]
        )
        summary["key"] = key
        current = active.get(view)
        if isinstance(current, dict) and current.get("key") == key:
            current["seen_count"] = int(current.get("seen_count", 1)) + 1
            current["last_seen_at"] = now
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
                    "recorded_at": now,
                }
            )
            summary["alert_emitted"] = True
            emit(
                "FRESHNESS_ALERT "
                f"view={view} expected_session={expected_session or '-'} "
                f"actual_session={actual_session or '-'} status={status} "
                f"state={freshness_state} reason={reason or '-'} "
                f"profiles={','.join(failed_profiles) or '-'}",
            )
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
        _write_json(state_path, state)
    return summary


def _resolve_expected_morning(
    storage_root: Path,
    target: date,
    coverage: list[dict[str, Any]],
) -> tuple[date, str, str]:
    market_state, _entry = _calendar_decision(coverage, target)
    prior = _prior_trading_session(coverage, target)
    if prior is not None:
        return prior, "RETAINED_NSE_CALENDAR", market_state
    premarket_path = (
        storage_root / "daily-scan" / "premarket" / f"premarket-{target}.json"
    )
    premarket, error = _read_json(premarket_path)
    if error is None and premarket is not None:
        as_of = _parse_date(
            premarket.get("latest_completed_session") or premarket.get("as_of_session")
        )
        if as_of is not None and as_of < target:
            return as_of, "PREMARKET_BRIEF_AS_OF", market_state
    return _prior_weekday(target), "PRIOR_WEEKDAY_FALLBACK", market_state


def _find_reference(
    daily: Path, expected: date
) -> tuple[date | None, dict[str, Any] | None, str | None, dict[str, Any] | None]:
    best: tuple[date, dict[str, Any], str, dict[str, Any]] | None = None
    for path in sorted(daily.glob("research-default-*.json")):
        match = _ARTIFACT_NAME.fullmatch(path.name)
        if match is None:
            continue
        file_date = _parse_date(match.group(1))
        if file_date is None or file_date >= expected:
            continue
        payload, error = _read_json(path)
        if error is not None or payload is None:
            continue
        classified = _classify_artifact(
            payload,
            expected=file_date,
            filename_date=file_date,
            require_schema=True,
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


def evaluate_morning(  # noqa: C901 - explicit artifact state projection
    *,
    storage_root: Path,
    for_session: date,
    output_path: Path,
    log_path: Path | None,
    state_path: Path | None,
) -> dict[str, Any]:
    daily = storage_root / "daily-scan"
    coverage = _calendar_coverage(storage_root)
    expected, expected_basis, market_state = _resolve_expected_morning(
        storage_root, for_session, coverage
    )
    expected_name = f"research-default-{expected.isoformat()}.json"
    expected_path = daily / expected_name
    expected_payload, read_error = _read_json(expected_path)
    expected_artifact: dict[str, Any]
    expected_class: dict[str, Any] | None = None
    if read_error is not None or expected_payload is None:
        expected_state = "MISSING" if read_error == "missing_artifact" else "MISMATCHED"
        expected_reason = read_error or "invalid_artifact"
        expected_artifact = {
            "status": expected_state,
            "source_artifact": expected_name,
            "decision_session": None,
            "reason": expected_reason,
            "missing_inputs": [],
        }
    else:
        expected_class = _classify_artifact(
            expected_payload,
            expected=expected,
            filename_date=expected,
            require_schema=True,
        )
        expected_state = expected_class["state"]
        expected_reason = expected_class["reason"]
        expected_artifact = {
            "status": expected_state if expected_state != "CURRENT" else "COMPUTED",
            "source_artifact": expected_name,
            "decision_session": expected_class["decision_session"],
            "reason": expected_reason,
            "missing_inputs": expected_class["missing_inputs"],
        }
        if expected_class["identity_reasons"]:
            expected_artifact["identity_reasons"] = expected_class["identity_reasons"]

    payload: dict[str, Any]
    if expected_class is not None and expected_state in {"CURRENT", "PARTIAL"}:
        source = expected_payload
        actual = expected
        result_state = expected_state
        status = "COMPUTED" if result_state == "CURRENT" else "PARTIAL"
        freshness_state = "CURRENT" if result_state == "CURRENT" else "PARTIAL"
        profiles = expected_class["valid_profiles"] or None
        profile_statuses = _profile_freshness_map(
            expected_class["profile_statuses"],
            session_current=True,
            profile_state="CURRENT",
        )
        reason = expected_class["reason"] if result_state != "CURRENT" else None
        historical_only = False
        current_eligibility = result_state == "CURRENT"
        source_artifact = expected_name
        actual_session = actual.isoformat()
    else:
        ref_date, ref_payload, ref_name, ref_class = _find_reference(daily, expected)
        if expected_state == "PARTIAL" and expected_class is not None:
            actual_date: date | None = expected
        else:
            actual_date = ref_date
        if ref_name is not None and ref_payload is not None and ref_class is not None:
            source = ref_payload
            actual = actual_date or ref_date
            status = "HISTORICAL_ONLY"
            if expected_state == "FAILED":
                freshness_state = "FAILED"
            elif expected_state == "MISSING":
                freshness_state = "STALE"
            else:
                freshness_state = "MISMATCHED"
            profiles = ref_class["valid_profiles"] or None
            profile_statuses = _profile_freshness_map(
                ref_class["profile_statuses"],
                session_current=False,
                profile_state="HISTORICAL_ONLY",
            )
            reason = (
                expected_reason if expected_reason else "expected_session_not_current"
            )
            historical_only = True
            current_eligibility = False
            source_artifact = ref_name
            actual_session = actual.isoformat()
        elif expected_class is not None and expected_state in {"FAILED", "MISMATCHED"}:
            source = expected_payload
            actual = None
            status = "NOT_COMPUTED" if expected_state == "FAILED" else "MISMATCHED"
            freshness_state = expected_state
            profiles = None
            profile_statuses = _profile_freshness_map(
                expected_class["profile_statuses"],
                session_current=False,
                profile_state="UNAVAILABLE",
            )
            reason = expected_reason
            historical_only = False
            current_eligibility = False
            source_artifact = expected_name
            actual_session = None
        else:
            source = None
            actual = None
            status = "NOT_COMPUTED"
            if expected_state == "MISSING":
                freshness_state = "MISSING"
                reason = "no_computed_research_default_found"
            else:
                freshness_state = expected_state
                reason = (
                    expected_reason
                    if expected_reason
                    else "no_computed_research_default_found"
                )
            profiles = None
            profile_statuses = _profile_freshness_map(
                {},
                session_current=False,
                profile_state="UNAVAILABLE",
            )
            historical_only = False
            current_eligibility = False
            source_artifact = None
            actual_session = None

    payload = _base_payload(source, legacy_key="legacy_brief_profile")
    payload.update(
        {
            "for_session": for_session.isoformat(),
            "decision_session": actual_session,
            "expected_session": expected.isoformat(),
            "actual_session": actual_session,
            "expected_session_basis": expected_basis,
            "market_state": market_state,
            "status": status,
            "reason": reason,
            "missing_inputs": list(expected_artifact.get("missing_inputs") or []),
            "freshness_state": freshness_state,
            "historical_only": historical_only,
            "current_eligibility": current_eligibility,
            "source_artifact": source_artifact,
            "expected_session_artifact": expected_artifact,
            "profiles": profiles,
            "profile_statuses": profile_statuses,
            "age_sessions": None,
            "age_calendar_days": None,
            "expected_profile": PRIMARY_PROFILE,
            "expected_profiles": list(EXPECTED_PROFILES),
            "source_default_profile": (
                source.get("default_research_profile") if source else None
            ),
        }
    )
    actual_date = _parse_date(actual_session)
    age_sessions, age_basis = _age_sessions(actual_date, expected, coverage)
    payload["age_sessions"] = age_sessions
    payload["age_sessions_basis"] = age_basis
    if actual_date is not None:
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
        expected_session=expected.isoformat(),
        actual_session=actual_session,
        status=status,
        freshness_state=freshness_state,
        reason=reason,
        failed_profiles=failed_profiles,
    )
    payload["alert"] = alert
    _write_json(output_path, payload)
    if log_path is not None:
        _append_log(
            log_path,
            json.dumps(payload, sort_keys=True, separators=(",", ":")),
        )
    return payload


def _append_report(report_path: Path | None, payload: dict[str, Any]) -> None:
    if report_path is None:
        return
    lines = [
        "",
        "## Default research profile (`#644`)",
        "",
        f"- Status: `{payload['status']}`"
        + (f" (`{payload['reason']}`)" if payload.get("reason") else ""),
        "- Retained `pass_report.py` ranking above uses legacy scheduled profile `swing-growth-v3` (NOT `NOVOL25_RETAIN`).",
        "- Primary research default: `GATE_RANK_NOVOL_PLUS_RETAIN` (`NOVOL25_RETAIN`); frozen comparison benchmark: `BASELINE_R4` (computed separately via `forward_paper_shadow.py`).",
        "- Research-only metadata: `research_only: true`, `promotion: owner_approved_research_default_2026_12_29`, `historical_max_dd_25bps_pct: 26.07` (`26.07%`, `+1.07 pp` above the strict `25%` ceiling), `no_auto_execution: true`. This research default does not relax any risk ceiling or change live/broker/GTT/order defaults.",
        "- Breadth is display-only for uncapped `NOVOL25_RETAIN` (no exposure cap); CLI `pct_positive_60d` and backtest `context.features[1][4]` are not identical metrics (documented in `docs/prd/2026-12-27-forward-paper-shadow-tracker.md`).",
        f"- Freshness: expected `{payload['expected_session']}`; actual `{payload['actual_session']}`; state `{payload['freshness_state']}`; current eligibility `{payload['current_eligibility']}`; historical-only `{payload['historical_only']}`; age sessions `{payload['age_sessions']}`.",
    ]
    if payload["status"] in {"COMPUTED", "HISTORICAL_ONLY", "PARTIAL"} and isinstance(
        payload.get("profiles"), dict
    ):
        for name in (PRIMARY_PROFILE, COMPARISON_PROFILE):
            pdata = payload["profiles"].get(name) or {}
            syms = ", ".join(pdata.get("symbols") or []) or "(none)"
            lines.append(f"- `{name}` (`{payload.get('decision_session')}`): {syms}")
    with report_path.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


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
    shadow_exit: int,
    shadow_not_run: bool,
    missing_inputs: list[str],
) -> dict[str, Any]:
    del storage_root, log_dir  # paths are supplied directly; no extra reads
    expected = session.isoformat()
    source: dict[str, Any] | None = None
    status = "NOT_COMPUTED"
    freshness_state = "MISSING"
    reason: str | None = None
    profiles: dict[str, Any] | None = None
    profile_statuses = _profile_freshness_map(
        {}, session_current=False, profile_state="UNAVAILABLE"
    )
    actual_session: str | None = None
    source_artifact: str | None = None
    if missing_inputs:
        reason = "missing_inputs"
        freshness_state = "MISSING"
        profile_statuses = _profile_freshness_map(
            {}, session_current=False, profile_state="UNAVAILABLE"
        )
    elif shadow_not_run:
        reason = "shadow_not_run"
        freshness_state = "FAILED"
    elif shadow_exit != 0:
        reason = f"shadow_exit_{shadow_exit}"
        freshness_state = "FAILED"
    else:
        shadow_payload: dict[str, Any] | None = None
        read_error: str | None = None
        if shadow_output is None:
            read_error = "missing_shadow_output"
        else:
            shadow_payload, read_error = _read_json(shadow_output)
        if read_error is not None or shadow_payload is None:
            reason = read_error or "invalid_shadow_output"
            freshness_state = "FAILED"
        else:
            normalized_shadow = dict(shadow_payload)
            if normalized_shadow.get("status") in {"RECORDED", "DUPLICATE_SKIPPED"}:
                normalized_shadow.pop("status", None)
            classified = _classify_artifact(
                normalized_shadow,
                expected=session,
                filename_date=None,
                require_schema=False,
            )
            actual_session = classified["decision_session"]
            status_state = classified["state"]
            if status_state == "CURRENT":
                source = shadow_payload
                status = "COMPUTED"
                freshness_state = "CURRENT"
                reason = None
                profiles = classified["valid_profiles"]
                profile_statuses = _profile_freshness_map(
                    classified["profile_statuses"],
                    session_current=True,
                    profile_state="CURRENT",
                )
                actual_session = expected
                source_artifact = (
                    shadow_output.name if shadow_output is not None else None
                )
            elif status_state == "PARTIAL":
                source = shadow_payload
                status = "PARTIAL"
                freshness_state = "PARTIAL"
                reason = classified["reason"]
                profiles = classified["valid_profiles"] or None
                profile_statuses = _profile_freshness_map(
                    classified["profile_statuses"],
                    session_current=True,
                    profile_state="CURRENT",
                )
                actual_session = expected
                source_artifact = (
                    shadow_output.name if shadow_output is not None else None
                )
            elif status_state == "MISMATCHED":
                status = "MISMATCHED"
                freshness_state = "MISMATCHED"
                reason = classified["reason"]
                profile_statuses = _profile_freshness_map(
                    classified["profile_statuses"],
                    session_current=False,
                    profile_state="UNAVAILABLE",
                )
                source_artifact = (
                    shadow_output.name if shadow_output is not None else None
                )
            else:
                status = "NOT_COMPUTED"
                freshness_state = "FAILED"
                reason = classified["reason"]
                profile_statuses = _profile_freshness_map(
                    classified["profile_statuses"],
                    session_current=False,
                    profile_state="UNAVAILABLE",
                )
                source_artifact = (
                    shadow_output.name if shadow_output is not None else None
                )
                if classified["decision_session"] != expected:
                    actual_session = classified["decision_session"]
    payload = _base_payload(source, legacy_key="legacy_pass_report_profile")
    payload.update(
        {
            "decision_session": actual_session or expected,
            "expected_session": expected,
            "actual_session": actual_session,
            "expected_session_basis": "EXPECTED_RUN_SESSION",
            "market_state": "AFTER_CLOSE",
            "status": status,
            "reason": reason,
            "missing_inputs": list(missing_inputs),
            "freshness_state": freshness_state,
            "historical_only": False,
            "current_eligibility": freshness_state == "CURRENT",
            "source_artifact": source_artifact,
            "expected_session_artifact": {
                "status": "COMPUTED"
                if freshness_state == "CURRENT"
                else freshness_state,
                "source_artifact": source_artifact,
                "decision_session": actual_session,
                "reason": reason,
                "missing_inputs": list(missing_inputs),
            },
            "profiles": profiles,
            "profile_statuses": profile_statuses,
            "age_sessions": 0 if freshness_state == "CURRENT" else None,
            "age_sessions_basis": (
                "SESSION_MATCH" if freshness_state == "CURRENT" else "UNAVAILABLE"
            ),
            "age_calendar_days": 0 if freshness_state == "CURRENT" else None,
            "expected_profile": PRIMARY_PROFILE,
            "expected_profiles": list(EXPECTED_PROFILES),
            "source_default_profile": (
                source.get("default_research_profile") if source else None
            ),
        }
    )
    if source is not None:
        for key in (
            "entry_sha256",
            "top20_scored",
            "breadth_pct",
            "primary_profile",
            "primary_profile_alias",
            "input_identity_sha256",
        ):
            if key in source:
                payload[key] = source[key]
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
    )
    payload["alert"] = alert
    _write_json(output_path, payload)
    _append_report(report_path, payload)
    return payload


def _date_arg(value: str) -> date:
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise argparse.ArgumentTypeError("date must be YYYY-MM-DD")
    return parsed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    morning = sub.add_parser("morning")
    morning.add_argument("--storage-root", type=Path, required=True)
    morning.add_argument("--for-session", type=_date_arg, required=True)
    morning.add_argument("--output", type=Path, required=True)
    morning.add_argument("--log", type=Path)
    morning.add_argument("--state", type=Path)
    after = sub.add_parser("after-close")
    after.add_argument("--storage-root", type=Path, required=True)
    after.add_argument("--log-dir", type=Path, required=True)
    after.add_argument("--session", type=_date_arg, required=True)
    after.add_argument("--output", type=Path, required=True)
    after.add_argument("--report", type=Path)
    after.add_argument("--log", type=Path)
    after.add_argument("--state", type=Path)
    after.add_argument("--shadow-output", type=Path)
    after.add_argument("--shadow-exit", type=int, default=0)
    after.add_argument("--shadow-not-run", action="store_true")
    after.add_argument("--missing-input", action="append", default=[])
    after.add_argument("--canonical-ranking")
    args = parser.parse_args(argv)
    if args.command == "morning":
        evaluate_morning(
            storage_root=args.storage_root,
            for_session=args.for_session,
            output_path=args.output,
            log_path=args.log,
            state_path=args.state,
        )
        return 0
    evaluate_after_close(
        storage_root=args.storage_root,
        log_dir=args.log_dir,
        session=args.session,
        output_path=args.output,
        report_path=args.report,
        log_path=args.log,
        state_path=args.state,
        shadow_output=args.shadow_output,
        shadow_exit=args.shadow_exit,
        shadow_not_run=args.shadow_not_run,
        missing_inputs=list(args.missing_input),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
