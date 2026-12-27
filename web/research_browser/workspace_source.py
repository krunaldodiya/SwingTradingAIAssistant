"""Read-only Phase 7B workspace loaders: archive, reports, compare, history & status."""

from __future__ import annotations

import json
import math
import os
import re
import stat
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from django.conf import settings

from .session_source import (
    _PRIVATE_MARKERS,
    _SENSITIVE_KEY_PARTS,
    _SESSION_ID,
    _SYMBOL,
    RetainedSession,
    SessionUnavailableError,
    _read_bounded_regular_file,
    _research_directory,
    load_session,
)

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_MAX_REPORT_DEPTH = 6


def is_valid_symbol(symbol: str) -> bool:
    return bool(_SYMBOL.fullmatch(symbol))


def sanitize_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula injection and flatten newlines."""
    if value is None:
        return ""
    text = str(value).replace("\r", " ").replace("\n", " ")
    if text and text[0] in _FORMULA_PREFIXES:
        return "'" + text
    return text


_TOKEN_PATTERN = re.compile(r"[^\s'\"<>|,;)\]]+")
_SIMPLE_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)(?<![A-Za-z0-9_])/(?:home|users|root|private)/[^\s'\"<>|,;)\]]+"),
    re.compile(r"(?i)\b[A-Z]:[\\/]Users[\\/][^\s'\"<>|,;)\]]+"),
)
_REDACT_MARKERS_LOWER: tuple[str, ...] = tuple(
    dict.fromkeys(
        ("swingtradingaiassistantdata", *(m.lower() for m in _PRIVATE_MARKERS))
    )
)


def _redact_token(match: re.Match[str]) -> str:
    token = match.group(0)
    tok_lower = token.lower()
    if any(marker in tok_lower for marker in _REDACT_MARKERS_LOWER):
        return "[redacted-path]"
    for pattern in _SIMPLE_PATH_PATTERNS:
        if pattern.search(token):
            token = pattern.sub("[redacted-path]", token)
    return token


def _redact_text(text: str) -> str:
    if not text:
        return text
    lower = text.lower()
    has_marker = any(marker in lower for marker in _REDACT_MARKERS_LOWER)
    has_prefix = any(
        hint in lower
        for hint in ("/home/", "/users/", "/root/", "/private/", "users\\", "users/")
    )
    if not has_marker and not has_prefix:
        return text
    return _TOKEN_PATTERN.sub(_redact_token, text)


def _sanitize_mapping(value: Mapping[Any, Any], *, depth: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, item in value.items():
        key_text = str(key)
        if any(part in key_text.lower() for part in _SENSITIVE_KEY_PARTS):
            continue
        sanitized_key = _redact_text(key_text)
        final_key = sanitized_key
        if final_key in out:
            suffix = 2
            while f"{sanitized_key}#{suffix}" in out:
                suffix += 1
            final_key = f"{sanitized_key}#{suffix}"
        out[final_key] = _sanitize_json(item, depth=depth + 1)
    return out


def _sanitize_json(value: Any, *, depth: int = 0) -> Any:
    if depth > _MAX_REPORT_DEPTH:
        return "[truncated]"
    if isinstance(value, Mapping):
        return _sanitize_mapping(value, depth=depth)
    if isinstance(value, list):
        return [_sanitize_json(item, depth=depth + 1) for item in value[:200]]
    if isinstance(value, str):
        return _redact_text(value)
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("non-finite JSON number")
        return value
    return _redact_text(str(value))


def _session_date_from_id(session_id: str) -> str | None:
    if not session_id.startswith("scan-"):
        return None
    tail = session_id[5:]
    if _ISO_DATE.fullmatch(tail):
        return tail
    return None


def _safe_sibling_file(directory: Path, filename: str, max_bytes: int) -> bytes | None:
    candidate = directory / filename
    try:
        metadata = candidate.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise SessionUnavailableError("UNAVAILABLE_REPORT") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise SessionUnavailableError("MALFORMED_REPORT")
    resolved = candidate.resolve(strict=True)
    if resolved.parent != directory.resolve():
        raise SessionUnavailableError("MALFORMED_REPORT")
    return _read_bounded_regular_file(resolved, max_bytes)


def list_sessions() -> dict[str, Any]:
    """Enumerate all direct scan-*.json files, surfacing malformed ones explicitly."""
    directory = _research_directory()
    if directory is None:
        return {
            "status": "UNAVAILABLE",
            "reason": "NO_RETAINED_SESSION",
            "sessions": [],
            "truncated": False,
        }
    max_sessions = int(getattr(settings, "SWING_WEB_MAX_SESSIONS", 100))
    try:
        names = sorted(
            (
                name
                for name in os.listdir(directory)
                if name.startswith("scan-") and name.endswith(".json")
            ),
            reverse=True,
        )
    except OSError:
        return {
            "status": "UNAVAILABLE",
            "reason": "UNAVAILABLE_RETAINED_SESSION",
            "sessions": [],
            "truncated": False,
        }
    truncated = len(names) > max_sessions
    entries: list[dict[str, Any]] = []
    for filename in names[:max_sessions]:
        session_id = filename[:-5]
        if _SESSION_ID.fullmatch(session_id) is None:
            entries.append(
                {
                    "session_id": session_id[:100],
                    "status": "UNAVAILABLE",
                    "reason": "MALFORMED_RETAINED_SESSION",
                }
            )
            continue
        try:
            loaded = load_session(session_id)
        except SessionUnavailableError as exc:
            entries.append(
                {
                    "session_id": session_id,
                    "status": "UNAVAILABLE",
                    "reason": exc.code,
                }
            )
            continue
        view = loaded.view
        entries.append(
            {
                "session_id": session_id,
                "status": "AVAILABLE",
                "reason": None,
                "decision_session": view["timestamps"].get("exchange_session"),
                "request_time_ist": view["timestamps"].get("request_time_ist"),
                "universe_type": view["universe_type"],
                "classification": view["classification"],
                "fixture": view["fixture"],
                "regime": view["regime"].get("breadth_regime")
                or view["regime"].get("label"),
                "candidate_count": view["counts"]["candidate_count"],
                "watchlist_count": view["counts"]["watchlist_count"],
                "total_stocks_scanned": view["counts"]["total_stocks_scanned"],
                "has_reports": _has_any_report(directory, session_id),
            }
        )
    return {
        "status": "AVAILABLE" if entries else "UNAVAILABLE",
        "reason": None if entries else "NO_RETAINED_SESSION",
        "sessions": entries,
        "truncated": truncated,
    }


def _has_any_report(directory: Path, session_id: str) -> bool:
    session_date = _session_date_from_id(session_id)
    if session_date is None:
        return False
    return any(
        (directory / name).exists()
        for name in (f"premarket-{session_date}.json", f"report-{session_date}.md")
    )


def load_session_reports(session_id: str) -> dict[str, Any]:
    """Load optional sanitized premarket JSON and close Markdown report for a session."""
    loaded = load_session(session_id)
    session_date = _session_date_from_id(session_id) or loaded.view["timestamps"].get(
        "exchange_session"
    )
    directory = _research_directory()
    max_bytes = int(getattr(settings, "SWING_WEB_REPORT_MAX_BYTES", 1_000_000))
    premarket: dict[str, Any] = {
        "status": "UNAVAILABLE",
        "reason": "NO_PREMARKET_REPORT",
        "data": None,
    }
    close_report: dict[str, Any] = {
        "status": "UNAVAILABLE",
        "reason": "NO_CLOSE_REPORT",
        "text": None,
    }
    if (
        directory is None
        or not isinstance(session_date, str)
        or _ISO_DATE.fullmatch(session_date) is None
    ):
        return {
            "session": loaded.view,
            "premarket": premarket,
            "close_report": close_report,
        }

    try:
        pm_bytes = _safe_sibling_file(
            directory, f"premarket-{session_date}.json", max_bytes
        )
        if pm_bytes is not None:
            raw_pm = json.loads(
                pm_bytes.decode("utf-8"),
                parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)),
            )
            if not isinstance(raw_pm, Mapping):
                raise ValueError("premarket must be object")
            premarket = {
                "status": "AVAILABLE",
                "reason": None,
                "data": _sanitize_json(raw_pm),
            }
    except (
        SessionUnavailableError,
        UnicodeDecodeError,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        code = (
            exc.code if isinstance(exc, SessionUnavailableError) else "MALFORMED_REPORT"
        )
        premarket = {"status": "UNAVAILABLE", "reason": code, "data": None}

    try:
        md_bytes = _safe_sibling_file(directory, f"report-{session_date}.md", max_bytes)
        if md_bytes is not None:
            text = _redact_text(md_bytes.decode("utf-8"))
            close_report = {
                "status": "AVAILABLE",
                "reason": None,
                "text": text,
            }
    except (SessionUnavailableError, UnicodeDecodeError) as exc:
        code = (
            exc.code if isinstance(exc, SessionUnavailableError) else "MALFORMED_REPORT"
        )
        close_report = {"status": "UNAVAILABLE", "reason": code, "text": None}

    return {
        "session": loaded.view,
        "premarket": premarket,
        "close_report": close_report,
    }


def _ranked_rows(loaded: RetainedSession) -> dict[tuple[str, str], dict[str, Any]]:
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for group, items in (
        ("candidate", loaded.view.get("candidates") or []),
        ("watchlist", loaded.view.get("watchlist") or []),
    ):
        for idx, item in enumerate(items, start=1):
            sym = item.get("symbol")
            if not isinstance(sym, str) or not sym or (group, sym) in rows:
                continue
            raw_rank = item.get("rank")
            rank = (
                raw_rank
                if isinstance(raw_rank, int) and not isinstance(raw_rank, bool)
                else idx
            )
            rows[(group, sym)] = {
                "symbol": sym,
                "group": group,
                "rank": rank,
                "industry": item.get("industry"),
                "price_inr": item.get("price_inr"),
                "excess_return_20d": item.get("excess_return"),
                "setup_tier": item.get("setup_event"),
                "decision": item.get("decision") or item.get("safety_status"),
            }
    return rows


def company_history(symbol: str) -> dict[str, Any]:
    """Build cross-session appearance history for one symbol across retained scans."""
    norm = symbol.strip().upper()
    if not is_valid_symbol(norm):
        return {
            "symbol": norm,
            "status": "UNAVAILABLE",
            "reason": "INVALID_SYMBOL",
            "history": [],
        }
    index = list_sessions()
    history: list[dict[str, Any]] = []
    unavailable_sessions = 0
    for entry in index["sessions"]:
        if entry["status"] != "AVAILABLE":
            unavailable_sessions += 1
            continue
        try:
            loaded = load_session(entry["session_id"])
        except SessionUnavailableError:
            unavailable_sessions += 1
            continue
        ranked = _ranked_rows(loaded)
        matched_rows = [
            row
            for row in (
                ranked.get(("candidate", norm)),
                ranked.get(("watchlist", norm)),
            )
            if row is not None
        ]
        stock = loaded.stocks.get(norm)
        if not matched_rows and stock is None:
            continue
        other_stock = (stock or {}).get("other") or {}
        candidate_stock = (stock or {}).get("candidate") or {}
        candidate_summary = candidate_stock.get("summary") or {}
        watchlist_stock = (stock or {}).get("watchlist") or {}
        if not matched_rows:
            history.append(
                {
                    "session_id": entry["session_id"],
                    "decision_session": entry.get("decision_session"),
                    "classification": entry.get("classification"),
                    "group": "other",
                    "rank": None,
                    "industry": candidate_summary.get("industry")
                    or watchlist_stock.get("industry")
                    or other_stock.get("industry"),
                    "price_inr": None,
                    "excess_return_20d": None,
                    "setup_tier": None,
                    "decision": candidate_stock.get("decision")
                    or other_stock.get("decision"),
                }
            )
            continue
        history.extend(
            {
                "session_id": entry["session_id"],
                "decision_session": entry.get("decision_session"),
                "classification": entry.get("classification"),
                "group": row["group"],
                "rank": row["rank"],
                "industry": row["industry"]
                or candidate_summary.get("industry")
                or watchlist_stock.get("industry")
                or other_stock.get("industry"),
                "price_inr": row["price_inr"],
                "excess_return_20d": row["excess_return_20d"],
                "setup_tier": row["setup_tier"],
                "decision": row["decision"],
            }
            for row in matched_rows
        )
    return {
        "symbol": norm,
        "status": "AVAILABLE" if history else "UNAVAILABLE",
        "reason": None if history else "COMPANY_NOT_FOUND_IN_RETAINED_SESSIONS",
        "unavailable_sessions": unavailable_sessions,
        "sessions_scanned": len(index["sessions"]),
        "truncated": bool(index.get("truncated", False)),
        "history": history,
    }


def compare_sessions(session_a_id: str, session_b_id: str) -> dict[str, Any]:
    """Compare prior session A against newer session B, preserving original ranks."""
    a = load_session(session_a_id)
    b = load_session(session_b_id)
    rows_a = _ranked_rows(a)
    rows_b = _ranked_rows(b)
    all_keys = sorted(set(rows_a) | set(rows_b))
    entered: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    moved: list[dict[str, Any]] = []
    unchanged: list[dict[str, Any]] = []
    for key in all_keys:
        ra = rows_a.get(key)
        rb = rows_b.get(key)
        if ra is None and rb is not None:
            entered.append(
                {
                    **rb,
                    "old_rank": None,
                    "new_rank": rb["rank"],
                    "rank_delta": None,
                    "change": "ENTERED",
                }
            )
        elif rb is None and ra is not None:
            dropped.append(
                {
                    **ra,
                    "old_rank": ra["rank"],
                    "new_rank": None,
                    "rank_delta": None,
                    "change": "DROPPED",
                }
            )
        elif ra is not None and rb is not None:
            delta = ra["rank"] - rb["rank"]
            entry = {
                **rb,
                "old_rank": ra["rank"],
                "new_rank": rb["rank"],
                "old_price_inr": ra["price_inr"],
                "old_group": ra["group"],
                "rank_delta": delta,
                "change": "MOVED" if delta != 0 else "UNCHANGED",
            }
            (moved if entry["change"] == "MOVED" else unchanged).append(entry)
    entered.sort(key=lambda r: (r["group"], r["new_rank"] or 9999, r["symbol"]))
    moved.sort(key=lambda r: (r["group"], r["new_rank"] or 9999, r["symbol"]))
    unchanged.sort(key=lambda r: (r["group"], r["new_rank"] or 9999, r["symbol"]))
    dropped.sort(key=lambda r: (r["group"], r["old_rank"] or 9999, r["symbol"]))
    return {
        "session_a": {
            "session_id": a.session_id,
            "decision_session": a.view["timestamps"].get("exchange_session"),
            "classification": a.view["classification"],
        },
        "session_b": {
            "session_id": b.session_id,
            "decision_session": b.view["timestamps"].get("exchange_session"),
            "classification": b.view["classification"],
        },
        "counts": {
            "entered": len(entered),
            "dropped": len(dropped),
            "moved": len(moved),
            "unchanged": len(unchanged),
        },
        "entered": entered,
        "dropped": dropped,
        "moved": moved,
        "unchanged": unchanged,
    }


def load_timer_status() -> dict[str, Any]:
    """Read-only snapshot loader for timer status JSON; never invokes systemctl."""
    target: Path | None = getattr(settings, "SWING_WEB_TIMER_STATUS_FILE", None)
    if target is None:
        return {
            "status": "UNAVAILABLE",
            "reason": "TIMER_STATUS_UNAVAILABLE",
            "message": "No timer status snapshot is configured (read-only view; no jobs installed).",
            "data": None,
        }
    if not target.is_absolute():
        return {
            "status": "UNAVAILABLE",
            "reason": "TIMER_STATUS_INVALID_PATH",
            "message": "Configured timer status path must be absolute.",
            "data": None,
        }
    try:
        metadata = target.lstat()
    except FileNotFoundError:
        return {
            "status": "UNAVAILABLE",
            "reason": "TIMER_STATUS_UNAVAILABLE",
            "message": "Configured timer status snapshot file does not exist.",
            "data": None,
        }
    except OSError:
        return {
            "status": "UNAVAILABLE",
            "reason": "TIMER_STATUS_UNAVAILABLE",
            "message": "Unable to read timer status snapshot.",
            "data": None,
        }
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        return {
            "status": "UNAVAILABLE",
            "reason": "TIMER_STATUS_INVALID",
            "message": "Timer status snapshot must be a regular non-symlink file.",
            "data": None,
        }
    try:
        raw_bytes = _read_bounded_regular_file(target, 65_536)
        payload = json.loads(
            raw_bytes.decode("utf-8"),
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)),
        )
        if (
            not isinstance(payload, Mapping)
            or payload.get("schema") != "timer-status-snapshot@v1"
        ):
            raise ValueError("unsupported schema")
        sanitized = _sanitize_json(payload)
    except (
        SessionUnavailableError,
        UnicodeDecodeError,
        ValueError,
        json.JSONDecodeError,
    ):
        return {
            "status": "UNAVAILABLE",
            "reason": "TIMER_STATUS_INVALID",
            "message": "Timer status snapshot failed validation.",
            "data": None,
        }
    return {
        "status": "AVAILABLE",
        "reason": None,
        "message": None,
        "data": sanitized,
    }


__all__ = [
    "company_history",
    "compare_sessions",
    "is_valid_symbol",
    "list_sessions",
    "load_session_reports",
    "load_timer_status",
    "sanitize_csv_cell",
]
