"""Fail-closed read-only loader for retained research scan sessions."""

from __future__ import annotations

import json
import math
import os
import re
import stat
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings

IST = ZoneInfo("Asia/Kolkata")
_SESSION_ID = re.compile(r"^scan-[A-Za-z0-9._-]{1,100}$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HEX_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
_SAFE_HANDLE = re.compile(r"^[A-Za-z0-9:_-]{1,128}$")
_SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9.&_-]{0,31}$")
_UNIVERSE = re.compile(r"^[A-Z0-9_]{1,64}$")
_SAFE_URL = re.compile(r"^https?://[^\s<>\"']+$")
_SOURCE_SUFFIX = re.compile(r"^[a-z0-9_]{1,64}$")
_SENSITIVE_KEY_PARTS = (
    "storage_root",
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
_PRIVATE_MARKERS = (
    "/home/",
    "/Users/",
    "c:\\users\\",
    "/root/",
    "SwingTradingAIAssistantData",
)


class SessionUnavailableError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class RetainedSession:
    session_id: str
    view: dict[str, Any]
    stocks: dict[str, dict[str, Any]]


def _mapping(value: object, code: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise SessionUnavailableError(code)
    return value


def _sequence(value: object, code: str) -> Sequence[Any]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise SessionUnavailableError(code)
    return value


def _redact_text(value: str) -> str:
    lowered = value.lower()
    if any(marker.lower() in lowered for marker in _PRIVATE_MARKERS):
        return "[redacted-private-value]"
    if len(value) > 1000:
        return value[:997] + "..."
    return value


def _clean_value(  # noqa: C901 - bounded recursive sanitizer
    value: object, *, depth: int = 0
) -> object:
    if depth > 6:
        return "[truncated]"
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise SessionUnavailableError("MALFORMED_RETAINED_SESSION")
        return value
    if isinstance(value, Mapping):
        result: dict[str, object] = {}
        for key, item in list(value.items())[:200]:
            if not isinstance(key, str):
                raise SessionUnavailableError("MALFORMED_RETAINED_SESSION")
            lowered = key.lower()
            if any(part in lowered for part in _SENSITIVE_KEY_PARTS):
                continue
            safe_key = _redact_text(key)
            if safe_key == "[redacted-private-value]":
                continue
            result[safe_key[:100]] = _clean_value(item, depth=depth + 1)
        return result
    if isinstance(value, Sequence):
        return [_clean_value(item, depth=depth + 1) for item in list(value)[:100]]
    return str(value)


def _safe_scalar(value: object) -> object:
    cleaned = _clean_value(value)
    return cleaned if not isinstance(cleaned, (dict, list)) else None


def _safe_sha256(value: object) -> str | None:
    if isinstance(value, str) and _HEX_SHA256.fullmatch(value):
        return value.lower()
    return None


def _safe_handle(value: object) -> str | None:
    if isinstance(value, str) and _SAFE_HANDLE.fullmatch(value):
        return _redact_text(value)
    return None


def _safe_url(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 1000:
        return None
    if _redact_text(value) != value or _SAFE_URL.fullmatch(value) is None:
        return None
    return value


def _safe_iso_timestamp(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 100:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return value


def _safe_iso_date(value: object) -> str | None:
    if not isinstance(value, str) or _ISO_DATE.fullmatch(value) is None:
        return None
    try:
        date.fromisoformat(value)
    except ValueError:
        return None
    return value


def _universe_provenance(value: object) -> dict[str, object]:
    evidence = {} if value is None else _mapping(value, "INCOMPLETE_RETAINED_SESSION")
    sources: dict[str, dict[str, object]] = {}
    for key, item in evidence.items():
        if not isinstance(key, str):
            raise SessionUnavailableError("MALFORMED_RETAINED_SESSION")
        name: str | None = None
        field: str | None = None
        if key.endswith("_source_url"):
            name = key.removesuffix("_source_url")
            field = "source_url"
        elif key.endswith("_source_sha256"):
            name = key.removesuffix("_source_sha256")
            field = "source_sha256"
        if name is not None and field is not None and _SOURCE_SUFFIX.fullmatch(name):
            entry = sources.setdefault(
                name,
                {"name": name, "source_url": None, "source_sha256": None},
            )
            entry[field] = (
                _safe_url(item) if field == "source_url" else _safe_sha256(item)
            )
    return {
        "universe": _safe_scalar(evidence.get("universe")),
        "retrieved_at": _safe_iso_timestamp(evidence.get("retrieved_at")),
        "window_start": _safe_iso_date(evidence.get("window_start")),
        "window_end": _safe_iso_date(evidence.get("window_end")),
        "same_session_record_sha256": _safe_sha256(
            evidence.get("same_session_record_sha256")
        ),
        "sources": [sources[name] for name in sorted(sources)],
    }


def _parse_timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise SessionUnavailableError("MALFORMED_RETAINED_SESSION")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SessionUnavailableError("MALFORMED_RETAINED_SESSION") from exc
    if parsed.tzinfo is None:
        raise SessionUnavailableError("MALFORMED_RETAINED_SESSION")
    return parsed.astimezone(IST)


def _parse_session_date(value: object) -> str:
    if not isinstance(value, str) or not _ISO_DATE.fullmatch(value):
        raise SessionUnavailableError("INCOMPLETE_RETAINED_SESSION")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise SessionUnavailableError("INCOMPLETE_RETAINED_SESSION") from exc
    return value


def _optional_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _required_count(scan: Mapping[str, Any], key: str) -> int:
    if key not in scan:
        raise SessionUnavailableError("INCOMPLETE_RETAINED_SESSION")
    value = _optional_int(scan[key])
    if value is None:
        raise SessionUnavailableError("MALFORMED_RETAINED_SESSION")
    return value


def _required_sha256(scan: Mapping[str, Any], key: str) -> str:
    if key not in scan:
        raise SessionUnavailableError("INCOMPLETE_RETAINED_SESSION")
    value = _safe_sha256(scan[key])
    if value is None:
        raise SessionUnavailableError("MALFORMED_RETAINED_SESSION")
    return value


def _research_directory() -> Path | None:
    directory = Path(settings.SWING_WEB_RESEARCH_DIR)
    if not directory.is_absolute():
        return None
    if directory.is_symlink() or not directory.is_dir():
        return None
    return directory


def latest_session_id() -> str | None:
    directory = _research_directory()
    if directory is None:
        return None
    try:
        entries = list(directory.iterdir())
    except OSError:
        return None
    entries = [
        entry
        for entry in entries
        if entry.name.startswith("scan-")
        and entry.name.endswith(".json")
        and _SESSION_ID.fullmatch(entry.stem)
    ]
    if not entries:
        return None
    return max(entries, key=lambda item: item.name).stem


def _selected_candidate(summary: Mapping[str, Any]) -> dict[str, object]:
    keys = (
        "age_completed_sessions",
        "breakout_distance",
        "broken_high_level_inr",
        "current_price_inr",
        "event_session",
        "industry",
        "invalidation_condition",
        "price_action_quality",
        "relative_strength",
        "risk_per_share_inr",
        "sector_participation",
        "setup_direction",
        "setup_event",
        "supporting_stop_reference_inr",
        "volume_analysis",
    )
    return {key: _clean_value(summary.get(key)) for key in keys if key in summary}


def _validated_symbol(value: object, code: str = "INCOMPLETE_RETAINED_SESSION") -> str:
    if not isinstance(value, str) or not value.strip():
        raise SessionUnavailableError(code)
    if _SYMBOL.fullmatch(value) is None:
        raise SessionUnavailableError("MALFORMED_RETAINED_SESSION")
    return value


def _candidate_row(index: int, candidate: Mapping[str, Any]) -> dict[str, object]:
    symbol = _validated_symbol(candidate.get("symbol"))
    summary_raw = candidate.get("candidate_summary")
    summary = summary_raw if isinstance(summary_raw, Mapping) else {}
    relative = summary.get("relative_strength")
    relative_map = relative if isinstance(relative, Mapping) else {}
    safety = candidate.get("safety_eligibility")
    safety_map = safety if isinstance(safety, Mapping) else {}
    return {
        "bucket": "candidate",
        "rank": index,
        "symbol": symbol,
        "isin": _safe_scalar(candidate.get("isin")),
        "exchange": _safe_scalar(candidate.get("exchange")),
        "universe_tier": _safe_scalar(candidate.get("universe_tier")),
        "industry": _safe_scalar(summary.get("industry")),
        "price_inr": _safe_scalar(summary.get("current_price_inr")),
        "decision": _safe_scalar(candidate.get("decision")),
        "safety_status": _safe_scalar(safety_map.get("status")),
        "setup_event": _safe_scalar(summary.get("setup_event")),
        "setup_direction": _safe_scalar(summary.get("setup_direction")),
        "event_session": _safe_scalar(summary.get("event_session")),
        "excess_return": _safe_scalar(relative_map.get("excess_return")),
        "performance_score": None,
    }


def _watchlist_row(item: Mapping[str, Any]) -> dict[str, object]:
    symbol = _validated_symbol(item.get("symbol"))
    rank = item.get("rank")
    if isinstance(rank, bool) or not isinstance(rank, int) or rank < 1:
        raise SessionUnavailableError("MALFORMED_RETAINED_SESSION")
    return {
        "bucket": "watchlist",
        "rank": rank,
        "symbol": symbol,
        "isin": _safe_scalar(item.get("isin")),
        "exchange": None,
        "universe_tier": _safe_scalar(item.get("universe_tier")),
        "industry": _safe_scalar(item.get("industry")),
        "price_inr": _safe_scalar(item.get("current_price_inr")),
        "decision": _safe_scalar(item.get("mode")),
        "safety_status": None,
        "setup_event": _safe_scalar(item.get("setup_tier")),
        "setup_direction": None,
        "event_session": None,
        "excess_return": _safe_scalar(item.get("excess_return_20d")),
        "performance_score": _safe_scalar(item.get("performance_score")),
    }


def _stock_detail(
    candidates: Sequence[Mapping[str, Any]],
    watchlist: Sequence[Mapping[str, Any]],
    others: Sequence[Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    stocks: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        symbol = str(candidate["symbol"])
        summary_raw = candidate.get("candidate_summary")
        summary = summary_raw if isinstance(summary_raw, Mapping) else {}
        detail = stocks.setdefault(symbol, {"symbol": symbol})
        detail["candidate"] = {
            "symbol": symbol,
            "schema": _safe_scalar(candidate.get("schema")),
            "decision": _safe_scalar(candidate.get("decision")),
            "isin": _safe_scalar(candidate.get("isin")),
            "exchange": _safe_scalar(candidate.get("exchange")),
            "universe_tier": _safe_scalar(candidate.get("universe_tier")),
            "summary": _selected_candidate(summary),
            "safety_eligibility": _clean_value(candidate.get("safety_eligibility")),
            "policy_decision": _clean_value(candidate.get("policy_decision")),
            "optional_context": _clean_value(candidate.get("optional_context")),
            "ai_guidance": _clean_value(candidate.get("ai_guidance")),
        }
    for item in watchlist:
        symbol = str(item["symbol"])
        detail = stocks.setdefault(symbol, {"symbol": symbol})
        detail["watchlist"] = _clean_value(item)
    for other in others:
        symbol = str(other["symbol"])
        detail = stocks.setdefault(symbol, {"symbol": symbol})
        detail["other"] = _clean_value(other)
    return stocks


def _build_session(session_id: str, raw: object) -> RetainedSession:
    raw_map = _mapping(raw, "MALFORMED_RETAINED_SESSION")
    raw_schema = raw_map.get("schema")
    if raw_schema == "scan-decision-evidence-envelope@v1":
        scan = _mapping(raw_map.get("scan"), "INCOMPLETE_RETAINED_SESSION")
        envelope_schema = raw_schema
        evidence_handle = raw_map.get("decision_evidence_handle")
        classification = _safe_scalar(raw_map.get("evidence_classification"))
    elif raw_schema == "swing-trade-scan@v3":
        scan = raw_map
        envelope_schema = "DIRECT_SCAN_OBJECT"
        evidence_handle = None
        classification = _safe_scalar(raw_map.get("evidence_classification"))
    else:
        raise SessionUnavailableError("UNSUPPORTED_SESSION_SCHEMA")
    if scan.get("schema") != "swing-trade-scan@v3":
        raise SessionUnavailableError("UNSUPPORTED_SESSION_SCHEMA")
    classification_text = (
        classification
        if isinstance(classification, str) and classification
        else "RETAINED_RESEARCH_SESSION"
    )
    fixture = classification_text == "SANITIZED_SYNTHETIC_FIXTURE"
    result_identity_sha256 = _required_sha256(scan, "result_identity_sha256")
    scan_timestamp = _parse_timestamp(scan.get("scan_timestamp"))
    universe_type = scan.get("universe_type")
    if not isinstance(universe_type, str) or not universe_type.strip():
        raise SessionUnavailableError("INCOMPLETE_RETAINED_SESSION")
    if _UNIVERSE.fullmatch(universe_type) is None:
        raise SessionUnavailableError("MALFORMED_RETAINED_SESSION")
    market_regime = _mapping(scan.get("market_regime"), "INCOMPLETE_RETAINED_SESSION")
    breadth = market_regime.get("breadth_v2")
    breadth_map = breadth if isinstance(breadth, Mapping) else {}
    decision_session = _parse_session_date(breadth_map.get("decision_session"))
    candidate_values = _sequence(scan.get("candidates"), "INCOMPLETE_RETAINED_SESSION")
    candidate_maps = [
        _mapping(value, "INCOMPLETE_RETAINED_SESSION") for value in candidate_values
    ]
    other_values = _sequence(scan.get("other_stocks"), "INCOMPLETE_RETAINED_SESSION")
    other_maps = [
        _mapping(value, "INCOMPLETE_RETAINED_SESSION") for value in other_values
    ]
    for item in other_maps:
        _validated_symbol(item.get("symbol"))
    watch_values = breadth_map.get("leadership_watchlist", [])
    watch_maps = [
        _mapping(value, "MALFORMED_RETAINED_SESSION")
        for value in _sequence(watch_values, "MALFORMED_RETAINED_SESSION")
    ]
    candidates = [
        _candidate_row(index, candidate)
        for index, candidate in enumerate(candidate_maps, start=1)
    ]
    watchlist = [_watchlist_row(item) for item in watch_maps]
    stocks = _stock_detail(candidate_maps, watch_maps, other_maps)
    directory_provenance = _universe_provenance(scan.get("universe_evidence"))
    request_display = scan_timestamp.strftime("%d %b %Y, %H:%M IST")
    timestamps = {
        "request_time_ist": request_display,
        "request_time_iso": scan_timestamp.isoformat(),
        "exchange_session": decision_session,
        "ranking_cutoff": f"{decision_session} session close",
        "price_time": f"{decision_session} session close",
        "source_fields": {
            "request_time": "scan.scan_timestamp",
            "exchange_session": "scan.market_regime.breadth_v2.decision_session",
            "ranking_cutoff": "scan.market_regime.breadth_v2.decision_session",
            "price_time": "scan.market_regime.breadth_v2.decision_session",
        },
    }
    regime = {
        "label": _safe_scalar(market_regime.get("regime")),
        "breadth_regime": _safe_scalar(breadth_map.get("regime_v2")),
        "uptrend_percent": _safe_scalar(market_regime.get("uptrend_percent")),
        "downtrend_percent": _safe_scalar(market_regime.get("downtrend_percent")),
        "benchmark_median_return_20d": _safe_scalar(
            scan.get("benchmark_median_return_20d")
        ),
        "pct_positive_20d": _safe_scalar(breadth_map.get("pct_positive_20d")),
        "pct_positive_60d": _safe_scalar(breadth_map.get("pct_positive_60d")),
        "pct_positive_100d": _safe_scalar(breadth_map.get("pct_positive_100d")),
        "cohort_size": _safe_scalar(breadth_map.get("cohort_size")),
    }
    counts = {
        "total_stocks_scanned": _required_count(scan, "total_stocks_scanned"),
        "candidate_count": _required_count(scan, "candidate_count"),
        "eligible_count": _required_count(scan, "eligible_count"),
        "ineligible_count": _required_count(scan, "ineligible_count"),
        "unknown_count": _required_count(scan, "unknown_count"),
        "other_stock_count": len(other_maps),
        "watchlist_count": len(watchlist),
    }
    provenance = {
        "source_envelope_schema": envelope_schema,
        "source_scan_schema": "swing-trade-scan@v3",
        "evidence_classification": classification_text,
        "fixture": fixture,
        "retained_file": f"{session_id}.json",
        "decision_evidence_handle": _safe_handle(evidence_handle),
        "runtime_code_identity_sha256": _safe_sha256(
            scan.get("runtime_code_identity_sha256")
        ),
        "result_identity_sha256": result_identity_sha256,
        "universe_evidence": directory_provenance,
        "storage_root_hash_omitted": "storage_root_sha256" in scan,
        "loader_status": "LOADED_READ_ONLY",
    }
    view: dict[str, Any] = {
        "session_id": session_id,
        "universe_type": universe_type,
        "classification": provenance["evidence_classification"],
        "fixture": fixture,
        "timestamps": timestamps,
        "regime": regime,
        "counts": counts,
        "candidates": candidates,
        "watchlist": watchlist,
        "provenance": provenance,
    }
    if not isinstance(view["classification"], str):
        raise SessionUnavailableError("MALFORMED_RETAINED_SESSION")
    return RetainedSession(session_id=session_id, view=view, stocks=stocks)


def _read_bounded_regular_file(path: Path, max_bytes: int) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        raise SessionUnavailableError("UNAVAILABLE_RETAINED_SESSION") from exc
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > max_bytes:
            raise SessionUnavailableError("MALFORMED_RETAINED_SESSION")
        with os.fdopen(descriptor, "rb") as handle:
            descriptor = -1
            raw_bytes = handle.read(max_bytes + 1)
    except OSError as exc:
        raise SessionUnavailableError("UNAVAILABLE_RETAINED_SESSION") from exc
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    if len(raw_bytes) > max_bytes:
        raise SessionUnavailableError("MALFORMED_RETAINED_SESSION")
    return raw_bytes


def load_session(session_id: str) -> RetainedSession:
    if _SESSION_ID.fullmatch(session_id) is None:
        raise SessionUnavailableError("SESSION_NOT_FOUND")
    directory = _research_directory()
    if directory is None:
        raise SessionUnavailableError("NO_RETAINED_SESSION")
    candidate = directory / f"{session_id}.json"
    try:
        metadata = candidate.lstat()
    except FileNotFoundError as exc:
        raise SessionUnavailableError("SESSION_NOT_FOUND") from exc
    except OSError as exc:
        raise SessionUnavailableError("UNAVAILABLE_RETAINED_SESSION") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise SessionUnavailableError("MALFORMED_RETAINED_SESSION")
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise SessionUnavailableError("UNAVAILABLE_RETAINED_SESSION") from exc
    if resolved.parent != directory.resolve():
        raise SessionUnavailableError("SESSION_NOT_FOUND")
    max_bytes = int(settings.SWING_WEB_RESEARCH_MAX_BYTES)
    raw_bytes = _read_bounded_regular_file(resolved, max_bytes)
    try:
        raw = json.loads(
            raw_bytes.decode("utf-8"),
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)),
        )
    except (
        UnicodeDecodeError,
        ValueError,
        RecursionError,
        json.JSONDecodeError,
    ) as exc:
        raise SessionUnavailableError("MALFORMED_RETAINED_SESSION") from exc
    return _build_session(session_id, raw)


def load_latest_session() -> RetainedSession:
    session_id = latest_session_id()
    if session_id is None:
        raise SessionUnavailableError("NO_RETAINED_SESSION")
    return load_session(session_id)
