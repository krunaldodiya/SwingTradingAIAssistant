"""Deterministic pre-market projection over retained completed-session facts.

This module never acquires prices, computes indicators, or predicts a session.
It copies admitted facts from retained artifacts and records every absence
explicitly. The only derived value is the watchlist prior-session close
direction from two retained adjusted-daily bars.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import stat
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final, Literal, cast

import pyarrow.parquet as _pyarrow_parquet  # pyright: ignore[reportMissingImports]

from .storage_root_lease import LeaseOutcome, StorageRootLease, StorageRootLeaseError

_PARQUET: Any = cast(Any, _pyarrow_parquet)

SCHEMA: Final = "premarket-brief@v1"
WATCHLIST_SCHEMA: Final = "research-watchlist@v1"
SCAN_ENVELOPE_SCHEMA: Final = "scan-decision-evidence-envelope@v1"
SCAN_SCHEMA: Final = "swing-trade-scan@v3"
ANALYSIS_SCHEMA: Final = "swing-analysis@v2"
BREADTH_SCHEMA: Final = "market-breadth-trend@v1"
LIFECYCLE_SCHEMA: Final = "swing-lifecycle@v1"
BENCHMARK_SCHEMA: Final = "benchmark-freshness@v1"
NOTICE_SCHEMA: Final = "current-supplied-cohort-event-notice@v1"

MAX_ARTIFACT_BYTES: Final = 16 * 1024 * 1024
MAX_REPORT_BYTES: Final = 4 * 1024 * 1024
MAX_WATCHLIST_SYMBOLS: Final = 50
MAX_BAR_FILES: Final = 500
MAX_BAR_FILE_BYTES: Final = 512 * 1024 * 1024
MAX_CORPORATE_ACTION_SNAPSHOTS: Final = 200
MAX_EVENT_NOTICE_SNAPSHOTS: Final = 200
MAX_PROJECTED_EVENTS: Final = 200
MAX_PROJECTED_NOTICES: Final = 200

_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
_SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&-]{0,19}\Z")
_SAFE_COMPONENT = re.compile(r"[A-Za-z0-9._-]{1,128}\Z")

UNAVAILABLE_FAMILIES: Final = (
    {
        "family": "GLOBAL_MARKETS",
        "status": "NOT_IMPLEMENTED",
        "reason": "No retained global-market artifact family exists in this repository.",
    },
    {
        "family": "FII_DII",
        "status": "NOT_IMPLEMENTED",
        "reason": "No retained FII/DII artifact family exists in this repository.",
    },
    {
        "family": "NEWS_SENTIMENT",
        "status": "NOT_IMPLEMENTED",
        "reason": "No admitted news-sentiment model exists; event notices are not sentiment.",
    },
)

_LIMITATIONS: Final[tuple[str, ...]] = (
    "Pre-market is a projection of retained completed-session facts, not a live quote, pre-open price, or prediction.",
    "Global markets, FII/DII and news sentiment are not implemented and are not inferred.",
    "Watchlist direction is the latest two retained adjusted-daily closes strictly before the selected day.",
    "The projection does not compute new indicators, rankings, targets, advice, or position sizes.",
)

_STATUS_GENERATED: Final = "GENERATED"
_STATUS_BLOCKED: Final = "BLOCKED"
_STATUS_SKIPPED: Final = "SKIPPED_NON_TRADING_DAY"


class PremarketError(RuntimeError):
    """Base class for a typed premarket projection failure."""


class PremarketInvalidRequest(PremarketError):
    """The caller supplied an unusable request."""


class PremarketBlocked(PremarketError):
    """A required retained prerequisite is missing, mismatched, or unsupported."""

    def __init__(
        self, reason: str, context: Mapping[str, object] | None = None
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.context = dict(context or {})


class PremarketSkipped(PremarketError):
    """The selected day is not a trading day in the retained calendar."""


def runtime_code_identity() -> str:
    """Hash the exact source bytes of this projection module."""
    source = Path(__file__).read_bytes()
    return hashlib.sha256(source).hexdigest()


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    value: dict[str, object] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate object key")
        value[key] = item
    return value


def _read_bytes(path: Path, limit: int) -> bytes:
    if not path.is_absolute():
        raise ValueError("absolute retained path required")
    descriptor = os.open(
        path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    )
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.geteuid():
            raise ValueError("retained artifact is not an owner-owned regular file")
        if metadata.st_size > limit:
            raise ValueError("retained artifact exceeds the size limit")
        chunks: list[bytes] = []
        remaining = metadata.st_size
        while remaining:
            chunk = os.read(descriptor, min(remaining, 1024 * 1024))
            if not chunk:
                raise ValueError("retained artifact changed while reading")
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
        if len(raw) != metadata.st_size:
            raise ValueError("retained artifact changed while reading")
        return raw
    finally:
        os.close(descriptor)


def _bounded_depth(value: object, limit: int = 64) -> None:
    stack: list[tuple[object, int]] = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if depth > limit:
            raise ValueError("retained JSON nesting is too deep")
        if isinstance(item, dict):
            stack.extend(
                (child, depth + 1) for child in cast("dict[str, object]", item).values()
            )
        elif isinstance(item, list):
            stack.extend((child, depth + 1) for child in cast("list[object]", item))


def _read_json(
    path: Path, limit: int = MAX_ARTIFACT_BYTES
) -> tuple[dict[str, object], str]:
    raw = _read_bytes(path, limit)
    try:
        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        _bounded_depth(payload)
    except (
        UnicodeDecodeError,
        json.JSONDecodeError,
        ValueError,
        RecursionError,
    ) as error:
        raise ValueError("retained JSON is invalid") from error
    if not isinstance(payload, dict):
        raise ValueError("retained JSON is not an object")
    return cast("dict[str, object]", payload), hashlib.sha256(raw).hexdigest()


def _is_sha256(value: object) -> bool:
    return isinstance(value, str) and _SHA256.fullmatch(value) is not None


def _date_text(value: object) -> date | None:
    if not isinstance(value, str) or _DATE.fullmatch(value) is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _dict(value: object) -> dict[str, object] | None:
    return cast("dict[str, object]", value) if isinstance(value, dict) else None


def _list(value: object) -> list[object] | None:
    return cast("list[object]", value) if isinstance(value, list) else None


def _text(value: object, *, limit: int = 500) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value:
        return None
    return value[:limit]


def _missing(kind: str, name: str, reason: str) -> dict[str, object]:
    return {
        "availability": "MISSING",
        "kind": kind,
        "file": name,
        "reason": reason,
        "facts": {},
    }


def _unavailable(
    kind: str, name: str, availability: str, reason: str
) -> dict[str, object]:
    return {
        "availability": availability,
        "kind": kind,
        "file": name,
        "reason": reason,
        "facts": {},
    }


def _available(
    kind: str,
    name: str,
    schema: str,
    raw_sha256: str,
    facts: Mapping[str, object],
) -> dict[str, object]:
    return {
        "availability": "AVAILABLE",
        "kind": kind,
        "file": name,
        "schema": schema,
        "raw_file_sha256": raw_sha256,
        "facts": dict(facts),
    }


def _admitted_retained_directory(storage_root: Path, *parts: str) -> Path | None:
    current = storage_root
    for part in parts:
        if not _SAFE_COMPONENT.fullmatch(part):
            return None
        current = current / part
        try:
            metadata = os.lstat(current)
        except OSError:
            return None
        if (
            stat.S_ISLNK(metadata.st_mode)
            or not stat.S_ISDIR(metadata.st_mode)
            or metadata.st_uid != os.geteuid()
        ):
            return None
    try:
        if not current.resolve(strict=True).is_relative_to(
            storage_root.resolve(strict=True)
        ):
            return None
    except OSError:
        return None
    return current


def _contained_paths(base: Path, pattern: str, limit: int) -> list[Path]:
    try:
        base_resolved = base.resolve(strict=True)
    except OSError:
        return []
    paths: list[Path] = []
    for path in sorted(base.glob(pattern)):
        if len(paths) >= limit:
            break
        try:
            if not path.resolve(strict=True).is_relative_to(base_resolved):
                continue
        except OSError:
            continue
        paths.append(path)
    return paths


def _artifact_path(storage_root: Path, name: str) -> Path:
    if not _SAFE_COMPONENT.fullmatch(name):
        raise PremarketInvalidRequest("unsafe artifact name")
    daily = _admitted_retained_directory(storage_root, "daily-scan")
    if daily is None:
        raise PremarketInvalidRequest("daily-scan directory is unsafe")
    return daily / name


def _load_scan(storage_root: Path, session: str) -> dict[str, object]:
    name = f"scan-{session}.json"
    path = _artifact_path(storage_root, name)
    if not path.exists():
        return _missing("scan", name, "NO_RETAINED_SCAN")
    try:
        payload, raw_sha = _read_json(path)
    except (OSError, ValueError):
        return _unavailable("scan", name, "CORRUPT", "SCAN_UNREADABLE")
    schema = payload.get("schema")
    if schema == SCAN_ENVELOPE_SCHEMA:
        inner = _dict(payload.get("scan"))
        if not inner:
            return _unavailable("scan", name, "CORRUPT", "SCAN_ENVELOPE_BODY_MISSING")
        payload = inner
        schema = payload.get("schema")
    if schema != SCAN_SCHEMA:
        return _unavailable(
            "scan", name, "UNSUPPORTED_SCHEMA", "SCAN_SCHEMA_UNSUPPORTED"
        )
    identity = payload.get("result_identity_sha256")
    if not _is_sha256(identity):
        return _unavailable("scan", name, "CORRUPT", "SCAN_IDENTITY_MISSING")
    total = payload.get("total_stocks_scanned")
    candidates = payload.get("candidate_count")
    if type(total) is not int or type(candidates) is not int:
        return _unavailable("scan", name, "CORRUPT", "SCAN_COUNTS_MISSING")
    facts = {
        "session": session,
        "result_identity_sha256": identity,
        "runtime_code_identity_sha256": payload.get("runtime_code_identity_sha256"),
        "scan_timestamp": payload.get("scan_timestamp"),
        "universe_type": payload.get("universe_type"),
        "total_stocks_scanned": total,
        "candidate_count": candidates,
        "eligible_count": payload.get("eligible_count"),
        "ineligible_count": payload.get("ineligible_count"),
        "unknown_count": payload.get("unknown_count"),
        "market_regime": payload.get("market_regime"),
        "benchmark_median_return_20d": payload.get("benchmark_median_return_20d"),
    }
    return _available("scan", name, SCAN_SCHEMA, raw_sha, facts)


def _load_analysis(storage_root: Path, session: str) -> dict[str, object]:
    name = f"analysis-{session}.json"
    path = _artifact_path(storage_root, name)
    if not path.exists():
        return _missing("analysis", name, "NO_RETAINED_ANALYSIS")
    try:
        payload, raw_sha = _read_json(path)
    except (OSError, ValueError):
        return _unavailable("analysis", name, "CORRUPT", "ANALYSIS_UNREADABLE")
    if payload.get("schema") != ANALYSIS_SCHEMA:
        return _unavailable(
            "analysis", name, "UNSUPPORTED_SCHEMA", "ANALYSIS_SCHEMA_UNSUPPORTED"
        )
    if payload.get("latest_session") != session:
        return _unavailable(
            "analysis", name, "IDENTITY_MISMATCH", "ANALYSIS_SESSION_MISMATCH"
        )
    identity = payload.get("scan_result_identity_sha256")
    report_identity = payload.get("report_identity_sha256")
    if not _is_sha256(identity) or not _is_sha256(report_identity):
        return _unavailable("analysis", name, "CORRUPT", "ANALYSIS_IDENTITY_MISSING")
    policy = _dict(payload.get("policy"))
    research_tier = _dict(payload.get("research_tier"))
    members = _list(payload.get("members"))
    candidate_rows: list[dict[str, object]] = []
    research_watch: list[str] = []
    for item in (members or [])[:200]:
        member = _dict(item)
        if member is None:
            continue
        symbol = _text(member.get("symbol"), limit=20)
        if symbol is None:
            continue
        member_policy = _dict(member.get("policy")) or {}
        member_tier = _dict(member.get("research_tier")) or {}
        outcome = _text(member_policy.get("outcome"), limit=40)
        tier = _text(member_tier.get("tier"), limit=40)
        candidate_rows.append(
            {"symbol": symbol, "outcome": outcome, "research_tier": tier}
        )
        if tier in {"RESEARCH_WATCH", "RESEARCH_QUALIFIED"}:
            research_watch.append(symbol)
    facts = {
        "session": session,
        "scan_result_identity_sha256": identity,
        "report_identity_sha256": report_identity,
        "member_count": len(members) if members is not None else None,
        "policy_schema": policy.get("schema") if policy else None,
        "policy_outcome_counts": policy.get("outcome_counts") if policy else None,
        "research_tier_schema": research_tier.get("schema") if research_tier else None,
        "research_tier_counts": research_tier.get("tier_counts")
        if research_tier
        else None,
        "candidates": candidate_rows,
        "research_watch_symbols": research_watch,
    }
    return _available("analysis", name, ANALYSIS_SCHEMA, raw_sha, facts)


def _load_report(storage_root: Path, session: str) -> dict[str, object]:
    name = f"report-{session}.md"
    path = _artifact_path(storage_root, name)
    if not path.exists():
        return _missing("report", name, "NO_RETAINED_REPORT")
    try:
        raw = _read_bytes(path, MAX_REPORT_BYTES)
    except (OSError, ValueError):
        return _unavailable("report", name, "CORRUPT", "REPORT_UNREADABLE")
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        return _unavailable("report", name, "CORRUPT", "REPORT_NOT_UTF8")
    return {
        "availability": "AVAILABLE",
        "kind": "report",
        "file": name,
        "raw_file_sha256": hashlib.sha256(raw).hexdigest(),
        "facts": {"session": session, "bytes": len(raw)},
    }


def _load_breadth(storage_root: Path, session: str) -> dict[str, object]:
    name = f"breadth-{session}.json"
    path = _artifact_path(storage_root, name)
    if not path.exists():
        return _missing("breadth", name, "NO_RETAINED_BREADTH")
    try:
        payload, raw_sha = _read_json(path)
    except (OSError, ValueError):
        return _unavailable("breadth", name, "CORRUPT", "BREADTH_UNREADABLE")
    if payload.get("schema") != BREADTH_SCHEMA:
        return _unavailable(
            "breadth", name, "UNSUPPORTED_SCHEMA", "BREADTH_SCHEMA_UNSUPPORTED"
        )
    window = _dict(payload.get("window"))
    if window is None or window.get("last") != session:
        return _unavailable(
            "breadth", name, "IDENTITY_MISMATCH", "BREADTH_SESSION_MISMATCH"
        )
    facts = {
        "session": session,
        "sessions_observed": payload.get("sessions_observed"),
        "window_first": window.get("first"),
        "window_last": window.get("last"),
        "trend": payload.get("trend"),
        "uptrend_last_percent": payload.get("uptrend_last_percent"),
        "downtrend_last_percent": payload.get("downtrend_last_percent"),
        "caveat": _text(payload.get("caveat"), limit=400),
    }
    return _available("breadth", name, BREADTH_SCHEMA, raw_sha, facts)


def _load_lifecycle(storage_root: Path, session: str) -> dict[str, object]:
    name = f"lifecycle-{session}.json"
    path = _artifact_path(storage_root, name)
    if not path.exists():
        return _missing("lifecycle", name, "NO_RETAINED_LIFECYCLE")
    try:
        payload, raw_sha = _read_json(path)
    except (OSError, ValueError):
        return _unavailable("lifecycle", name, "CORRUPT", "LIFECYCLE_UNREADABLE")
    if payload.get("schema") != LIFECYCLE_SCHEMA:
        return _unavailable(
            "lifecycle", name, "UNSUPPORTED_SCHEMA", "LIFECYCLE_SCHEMA_UNSUPPORTED"
        )
    members = _list(payload.get("members"))
    facts = {
        "session": session,
        "member_count": len(members) if members is not None else None,
        "universe_type": payload.get("universe_type"),
        "scan_result_identity_sha256": payload.get("scan_result_identity_sha256"),
        "analysis_report_identity_sha256": payload.get(
            "analysis_report_identity_sha256"
        ),
    }
    return _available("lifecycle", name, LIFECYCLE_SCHEMA, raw_sha, facts)


def _load_benchmark(storage_root: Path, session: str) -> dict[str, object]:
    name = f"benchmark-freshness-{session}.json"
    path = _artifact_path(storage_root, name)
    if not path.exists():
        return _missing("benchmark", name, "NO_RETAINED_BENCHMARK_FRESHNESS")
    try:
        payload, raw_sha = _read_json(path)
    except (OSError, ValueError):
        return _unavailable("benchmark", name, "CORRUPT", "BENCHMARK_UNREADABLE")
    if payload.get("schema") != BENCHMARK_SCHEMA:
        return _unavailable(
            "benchmark", name, "UNSUPPORTED_SCHEMA", "BENCHMARK_SCHEMA_UNSUPPORTED"
        )
    facts = {
        "session": session,
        "state": payload.get("state"),
        "expected_session": payload.get("expected_session"),
        "store_last_session": payload.get("store_last_session"),
        "caveat": _text(payload.get("caveat"), limit=400),
    }
    return _available("benchmark", name, BENCHMARK_SCHEMA, raw_sha, facts)


def _load_calendar(storage_root: Path) -> list[dict[str, object]]:
    base = _admitted_retained_directory(storage_root, "calendar-schedules")
    if base is None:
        return []
    coverage: list[dict[str, object]] = []
    for path in _contained_paths(base, "**/*.json", 200):
        try:
            payload, _ = _read_json(path, limit=MAX_ARTIFACT_BYTES)
        except (OSError, ValueError):
            continue
        covered_from = _date_text(payload.get("covered_from"))
        covered_to = _date_text(payload.get("covered_to"))
        as_of = _text(payload.get("as_of"), limit=40)
        closures = _list(payload.get("closures"))
        sessions = _list(payload.get("sessions"))
        if (
            covered_from is None
            or covered_to is None
            or covered_from > covered_to
            or as_of is None
            or closures is None
            or sessions is None
        ):
            continue
        closure_dates: set[date] = set()
        for item in closures:
            entry = _dict(item)
            value = _date_text(entry.get("trade_date")) if entry else None
            if value is not None:
                closure_dates.add(value)
        session_dates: set[date] = set()
        for item in sessions:
            entry = _dict(item)
            value = _date_text(entry.get("trade_date")) if entry else None
            if value is not None:
                session_dates.add(value)
        coverage.append(
            {
                "covered_from": covered_from,
                "covered_to": covered_to,
                "as_of": as_of,
                "closures": closure_dates,
                "sessions": session_dates,
            }
        )
    coverage.sort(key=lambda item: cast("str", item["as_of"]), reverse=True)
    return coverage


def _calendar_decision(
    coverage: Sequence[dict[str, object]], target: date
) -> tuple[Literal["TRADING", "CLOSED", "UNKNOWN"], dict[str, object] | None]:
    for entry in coverage:
        covered_from = cast("date", entry["covered_from"])
        covered_to = cast("date", entry["covered_to"])
        if not covered_from <= target <= covered_to:
            continue
        if target in cast("set[date]", entry["closures"]):
            return "CLOSED", entry
        sessions = cast("set[date]", entry["sessions"])
        if sessions:
            return ("TRADING" if target in sessions else "CLOSED"), entry
        return ("TRADING" if target.weekday() < 5 else "CLOSED"), entry
    if target.weekday() >= 5:
        return "CLOSED", None
    return "UNKNOWN", None


def _prior_trading_session(
    coverage: Sequence[dict[str, object]], target: date
) -> date | None:
    cursor = target - timedelta(days=1)
    for _ in range(30):
        decision, _entry = _calendar_decision(coverage, cursor)
        if decision == "TRADING":
            return cursor
        if decision == "UNKNOWN":
            return None
        cursor -= timedelta(days=1)
    return None


def _discover_prior_session(
    storage_root: Path, target: date, coverage: Sequence[dict[str, object]]
) -> date | None:
    candidate = _prior_trading_session(coverage, target)
    if candidate is not None:
        return candidate
    best: date | None = None
    for path in (storage_root / "daily-scan").glob("scan-*.json"):
        name = path.name
        if not name.startswith("scan-") or not name.endswith(".json"):
            continue
        value = _date_text(name[5:-5])
        if value is None or value >= target:
            continue
        if not any(
            (storage_root / "daily-scan" / f"{kind}-{value.isoformat()}.json").is_file()
            for kind in ("analysis", "strategy")
        ):
            continue
        if best is None or value > best:
            best = value
    return best


def _read_watchlist(path: Path | None) -> dict[str, object]:
    if path is None:
        return {
            "availability": "NOT_CONFIGURED",
            "symbols": [],
            "reason": "NO_WATCHLIST_FILE",
        }
    if not path.is_absolute():
        raise PremarketInvalidRequest("watchlist path must be absolute")
    try:
        payload, raw_sha = _read_json(path, limit=1024 * 1024)
    except (OSError, ValueError) as error:
        raise PremarketInvalidRequest("watchlist file is unreadable") from error
    # Accept retained watchlists without rewriting private files.
    if payload.get("schema") not in (WATCHLIST_SCHEMA, "desktop-watchlist@v1"):
        raise PremarketInvalidRequest("watchlist schema is unsupported")
    raw_symbols = _list(payload.get("symbols"))
    if raw_symbols is None or len(raw_symbols) > MAX_WATCHLIST_SYMBOLS:
        raise PremarketInvalidRequest("watchlist symbols are invalid")
    symbols: list[str] = []
    for item in raw_symbols:
        if not isinstance(item, str) or _SYMBOL.fullmatch(item) is None:
            raise PremarketInvalidRequest("watchlist symbol is invalid")
        if item in symbols:
            raise PremarketInvalidRequest("watchlist symbol is duplicated")
        symbols.append(item)
    return {
        "availability": "AVAILABLE",
        "symbols": symbols,
        "raw_file_sha256": raw_sha,
    }


def _decimal(value: object) -> Decimal | None:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None
    if isinstance(value, str):
        try:
            return Decimal(value)
        except InvalidOperation:
            return None
    return None


def _session_value(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return _date_text(value)


def _admitted_bar_directory(storage_root: Path) -> Path | None:
    adjusted = storage_root / "adjusted_daily"
    base = adjusted / "provider=nse-bhavcopy"
    for path in (adjusted, base):
        try:
            metadata = os.lstat(path)
        except OSError:
            return None
        if (
            stat.S_ISLNK(metadata.st_mode)
            or not stat.S_ISDIR(metadata.st_mode)
            or metadata.st_uid != os.geteuid()
        ):
            return None
    try:
        if not base.resolve(strict=True).is_relative_to(
            storage_root.resolve(strict=True)
        ):
            return None
    except OSError:
        return None
    return base


def _read_bar_table(path: Path, remaining_bytes: int) -> tuple[Any, int]:
    descriptor = os.open(
        path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    )
    try:
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.geteuid()
            or metadata.st_size > remaining_bytes
        ):
            raise ValueError("unsafe retained bar file")
        with os.fdopen(descriptor, "rb") as handle:
            descriptor = -1
            table: Any = _PARQUET.read_table(
                handle, columns=["symbol", "session", "close"]
            )
        return table, metadata.st_size
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def _collect_bar_file(
    path: Path,
    wanted: set[str],
    before: date,
    by_symbol: dict[str, dict[date, tuple[Decimal, Path]]],
    conflicts: set[str],
    remaining_bytes: int,
) -> int:
    try:
        table, size = _read_bar_table(path, remaining_bytes)
    except (OSError, ValueError):
        return 0
    symbols_col = cast("list[object]", table["symbol"].to_pylist())
    sessions_col = cast("list[object]", table["session"].to_pylist())
    closes_col = cast("list[object]", table["close"].to_pylist())
    for symbol_value, session_value, close_value in zip(
        symbols_col, sessions_col, closes_col, strict=False
    ):
        if symbol_value not in wanted:
            continue
        session = _session_value(session_value)
        close = _decimal(close_value)
        if session is None or close is None or session >= before:
            continue
        symbol = cast("str", symbol_value)
        existing = by_symbol[symbol].get(session)
        if existing is not None and existing[0] != close:
            conflicts.add(symbol)
            continue
        by_symbol[symbol][session] = (close, path)
    return size


def _direction_row(
    symbol: str,
    bars: Mapping[date, tuple[Decimal, Path]],
    conflict: bool,
    storage_root: Path,
    as_of: date,
) -> dict[str, object]:
    if conflict:
        return {"direction": "UNAVAILABLE", "reason": "CONFLICTING_RETAINED_BARS"}
    sessions = sorted(bars, reverse=True)
    if len(sessions) < 2:
        return {"direction": "UNAVAILABLE", "reason": "NO_RETAINED_BARS"}
    latest_session, previous_session = sessions[0], sessions[1]
    if latest_session != as_of:
        return {
            "direction": "UNAVAILABLE",
            "reason": "BARS_NOT_AT_PRIOR_SESSION",
            "prior_session": latest_session.isoformat(),
        }
    latest_close, latest_file = bars[latest_session]
    previous_close, _previous_file = bars[previous_session]
    direction = "UNCHANGED"
    if latest_close > previous_close:
        direction = "UP"
    elif latest_close < previous_close:
        direction = "DOWN"
    try:
        source_sha = hashlib.sha256(
            _read_bytes(latest_file, MAX_BAR_FILE_BYTES)
        ).hexdigest()
    except (OSError, ValueError):
        return {"direction": "UNAVAILABLE", "reason": "UNREADABLE_BAR_SOURCE"}
    try:
        source_file = str(latest_file.relative_to(storage_root))
    except ValueError:
        source_file = str(latest_file)
    return {
        "direction": direction,
        "prior_session": latest_session.isoformat(),
        "previous_session": previous_session.isoformat(),
        "close": str(latest_close),
        "previous_close": str(previous_close),
        "source_file": source_file,
        "source_sha256": source_sha,
    }


def _bar_directions(
    storage_root: Path,
    symbols: Sequence[str],
    before: date,
    as_of: date,
) -> dict[str, dict[str, object]]:
    base = _admitted_bar_directory(storage_root)
    if not symbols or base is None:
        return {
            symbol: {"direction": "UNAVAILABLE", "reason": "NO_RETAINED_BARS"}
            for symbol in symbols
        }
    wanted = set(symbols)
    by_symbol: dict[str, dict[date, tuple[Decimal, Path]]] = {
        symbol: {} for symbol in symbols
    }
    conflicts: set[str] = set()
    files = sorted(base.glob("**/*.parquet"))
    if len(files) > MAX_BAR_FILES:
        return {
            symbol: {
                "direction": "UNAVAILABLE",
                "reason": "RETAINED_BAR_FILE_LIMIT_EXCEEDED",
            }
            for symbol in symbols
        }
    total_bytes = 0
    base_resolved = base.resolve(strict=True)
    for path in files:
        if total_bytes >= MAX_BAR_FILE_BYTES:
            break
        try:
            if not path.resolve(strict=True).is_relative_to(base_resolved):
                continue
        except OSError:
            continue
        total_bytes += _collect_bar_file(
            path,
            wanted,
            before,
            by_symbol,
            conflicts,
            MAX_BAR_FILE_BYTES - total_bytes,
        )
    return {
        symbol: _direction_row(
            symbol, by_symbol[symbol], symbol in conflicts, storage_root, as_of
        )
        for symbol in symbols
    }


def _corporate_event(
    isin: str,
    item: object,
    for_session: date,
    window_start: date,
    window_end: date,
) -> dict[str, object] | Literal["MALFORMED"] | None:
    event = _dict(item)
    if event is None:
        return "MALFORMED"
    effective = _date_text(event.get("effective_date"))
    record = _date_text(event.get("record_date"))
    if effective is None:
        return "MALFORMED"
    if not window_start <= effective <= window_end and record != for_session:
        return None
    return {
        "isin": isin,
        "kind": event.get("kind"),
        "announced_at": event.get("announced_at"),
        "effective_date": effective.isoformat(),
        "record_date": record.isoformat() if record else None,
        "cash_amount_inr": event.get("cash_amount_inr"),
        "ratio_numerator": event.get("ratio_numerator"),
        "ratio_denominator": event.get("ratio_denominator"),
    }


def _corporate_snapshot_events(
    path: Path,
    for_session: date,
    window_start: date,
    window_end: date,
) -> list[dict[str, object]] | None:
    try:
        payload, _raw_sha = _read_json(path)
    except (OSError, ValueError):
        return None
    if (
        payload.get("schema_version") != 1
        or payload.get("source") != "upstox-fundamentals-v2"
        or payload.get("source_release") != "corporate-actions-v1"
    ):
        return None
    isin = payload.get("isin")
    raw_events = _list(payload.get("events"))
    if not isinstance(isin, str) or raw_events is None:
        return None
    events: list[dict[str, object]] = []
    for item in raw_events:
        projected = _corporate_event(isin, item, for_session, window_start, window_end)
        if projected == "MALFORMED":
            return None
        if projected is not None:
            events.append(projected)
    return events


def _corporate_actions(storage_root: Path, for_session: date) -> dict[str, object]:
    base = _admitted_retained_directory(storage_root, "corporate_action_snapshots")
    paths = (
        _contained_paths(base, "isin=*/sha256=*/snapshot.json", 200)
        if base is not None
        else []
    )
    if not paths:
        return {
            "availability": "MISSING",
            "reason": "NO_RETAINED_CORPORATE_ACTION_SNAPSHOTS",
            "events": [],
        }
    events: list[dict[str, object]] = []
    malformed = 0
    window_start = for_session - timedelta(days=7)
    window_end = for_session + timedelta(days=30)
    for path in paths[:MAX_CORPORATE_ACTION_SNAPSHOTS]:
        snapshot_events = _corporate_snapshot_events(
            path, for_session, window_start, window_end
        )
        if snapshot_events is None:
            malformed += 1
            continue
        events.extend(snapshot_events)
        if len(events) >= MAX_PROJECTED_EVENTS:
            break
    events = events[:MAX_PROJECTED_EVENTS]
    events.sort(
        key=lambda event: (
            cast("str", event["effective_date"]),
            cast("str", event["isin"]),
        )
    )
    return {
        "availability": "PARTIAL" if malformed else "AVAILABLE",
        "reason": "SOME_RETAINED_SNAPSHOTS_UNREADABLE" if malformed else None,
        "malformed_snapshot_count": malformed,
        "events": events,
    }


def _notice_rows(
    member_value: object, for_session: date, window_start: date
) -> list[dict[str, object]] | None:
    member = _dict(member_value)
    if member is None:
        return None
    raw_notices = _list(member.get("notices"))
    if raw_notices is None:
        return []
    rows: list[dict[str, object]] = []
    for item in raw_notices:
        notice = _dict(item)
        if notice is None:
            return None
        affected = _dict(notice.get("affected_identity"))
        symbol = affected.get("symbol") if affected else None
        broadcast = _text(notice.get("broadcast_at"), limit=40)
        broadcast_date = _date_text(broadcast[:10]) if broadcast else None
        if (
            not isinstance(symbol, str)
            or _SYMBOL.fullmatch(symbol) is None
            or broadcast_date is None
            or not window_start <= broadcast_date <= for_session
        ):
            continue
        rows.append(
            {
                "symbol": symbol,
                "isin": affected.get("isin") if affected else None,
                "subject": _text(notice.get("subject"), limit=1000),
                "broadcast_at": broadcast,
                "observation_identity_sha256": notice.get(
                    "observation_identity_sha256"
                ),
            }
        )
    return rows


def _event_notices(storage_root: Path, for_session: date) -> dict[str, object]:
    base = _admitted_retained_directory(storage_root, ".current-event-notice-v1")
    paths = _contained_paths(base, "*.snapshot.json", 200) if base is not None else []
    if not paths:
        return {
            "availability": "MISSING",
            "reason": "NO_RETAINED_EVENT_NOTICE_SNAPSHOTS",
            "notices": [],
        }
    notices: list[dict[str, object]] = []
    malformed = 0
    window_start = for_session - timedelta(days=7)
    for path in paths[-MAX_EVENT_NOTICE_SNAPSHOTS:]:
        try:
            payload, _raw_sha = _read_json(path)
        except (OSError, ValueError):
            malformed += 1
            continue
        if payload.get("contract_version") != NOTICE_SCHEMA:
            malformed += 1
            continue
        members = _list(payload.get("members"))
        if members is None:
            malformed += 1
            continue
        for member in members:
            rows = _notice_rows(member, for_session, window_start)
            if rows is None:
                malformed += 1
                continue
            notices.extend(rows)
            if len(notices) >= MAX_PROJECTED_NOTICES:
                break
        if len(notices) >= MAX_PROJECTED_NOTICES:
            break
    notices.sort(
        key=lambda item: (
            cast("str", item["broadcast_at"]),
            cast("str", item["symbol"]),
        ),
        reverse=True,
    )
    return {
        "availability": "PARTIAL" if malformed else "AVAILABLE",
        "reason": "SOME_RETAINED_SNAPSHOTS_UNREADABLE" if malformed else None,
        "malformed_snapshot_count": malformed,
        "notices": notices[:MAX_PROJECTED_NOTICES],
    }


def _require_available(context: Mapping[str, object], key: str) -> dict[str, object]:
    record = _dict(context.get(key))
    if record is None or record.get("availability") != "AVAILABLE":
        reason = (
            record.get("reason") if record is not None else "ARTIFACT_NOT_EVALUATED"
        )
        reason_text = str(reason or "ARTIFACT_UNAVAILABLE")
        prefix = f"{key.upper()}_"
        if not reason_text.startswith(prefix):
            reason_text = prefix + reason_text
        raise PremarketBlocked(reason_text, context)
    return record


def _identity_check(
    context: Mapping[str, object], available: Mapping[str, object]
) -> None:
    scan = _require_available(context, "scan")
    scan_facts = _dict(scan.get("facts")) or {}
    if (
        available.get("empty_scan_with_strategy")
        and scan_facts.get("candidate_count") == 0
    ):
        analysis = {
            "facts": {
                "scan_result_identity_sha256": scan_facts.get("result_identity_sha256")
            }
        }
    else:
        analysis = _require_available(context, "analysis")
    analysis_facts = _dict(analysis.get("facts")) or {}
    scan_identity = scan_facts.get("result_identity_sha256")
    if analysis_facts.get("scan_result_identity_sha256") != scan_identity:
        raise PremarketBlocked("SCAN_ANALYSIS_IDENTITY_MISMATCH", context)
    lifecycle = _dict(context.get("lifecycle"))
    if lifecycle is not None and lifecycle.get("availability") == "AVAILABLE":
        facts = _dict(lifecycle.get("facts")) or {}
        if facts.get("scan_result_identity_sha256") != scan_identity:
            raise PremarketBlocked("LIFECYCLE_SCAN_IDENTITY_MISMATCH", context)
        if facts.get("analysis_report_identity_sha256") != analysis_facts.get(
            "report_identity_sha256"
        ):
            raise PremarketBlocked("LIFECYCLE_ANALYSIS_IDENTITY_MISMATCH", context)
    breadth = _dict(context.get("breadth"))
    if breadth is not None and breadth.get("availability") == "AVAILABLE":
        facts = _dict(breadth.get("facts")) or {}
        if facts.get("window_last") != available.get("session"):
            raise PremarketBlocked("BREADTH_SESSION_IDENTITY_MISMATCH", context)
    benchmark = _dict(context.get("benchmark"))
    if benchmark is not None and benchmark.get("availability") == "AVAILABLE":
        facts = _dict(benchmark.get("facts")) or {}
        if facts.get("expected_session") != available.get("session"):
            raise PremarketBlocked("BENCHMARK_SESSION_IDENTITY_MISMATCH", context)


def _payload(
    *,
    status: str,
    reason: str | None,
    for_session: date,
    as_of_session: date | None,
    prior_context: Mapping[str, object] | None,
    watchlist: Mapping[str, object] | None,
    event_context: Mapping[str, object] | None,
    calendar: Mapping[str, object],
    generated_at: str,
) -> dict[str, object]:
    return {
        "schema": SCHEMA,
        "status": status,
        "reason": reason,
        "for_session": for_session.isoformat(),
        "as_of_session": as_of_session.isoformat() if as_of_session else None,
        "latest_completed_session": as_of_session.isoformat()
        if as_of_session
        else None,
        "calendar": dict(calendar),
        "prior_context": dict(prior_context or {}),
        "watchlist": dict(
            watchlist or {"availability": "NOT_EVALUATED", "symbols": []}
        ),
        "event_context": dict(
            event_context
            or {
                "corporate_actions": {
                    "availability": "NOT_EVALUATED",
                    "events": [],
                },
                "notices": {"availability": "NOT_EVALUATED", "notices": []},
            }
        ),
        "unavailable_families": [dict(item) for item in UNAVAILABLE_FAMILIES],
        "limitations": list(_LIMITATIONS),
        "generated_at": generated_at,
        "runtime_code_identity_sha256": runtime_code_identity(),
    }


def _projection_context(storage_root: Path, session: date) -> dict[str, object]:
    text = session.isoformat()
    return {
        "scan": _load_scan(storage_root, text),
        "analysis": _load_analysis(storage_root, text),
        "report": _load_report(storage_root, text),
        "breadth": _load_breadth(storage_root, text),
        "lifecycle": _load_lifecycle(storage_root, text),
        "benchmark": _load_benchmark(storage_root, text),
    }


def _prior_strategy(
    storage_root: Path,
    prior: date,
    context: Mapping[str, object],
    target: date,
    calendar_known: bool,
) -> dict[str, object]:
    if not calendar_known and any(
        (prior + timedelta(days=i)).weekday() < 5
        for i in range(1, (target - prior).days)
    ):
        return {"status": "UNAVAILABLE"}
    universe = {"nifty500": "NIFTY_500", "nifty200": "NIFTY_200"}.get(
        os.environ.get("SWING_SCAN_UNIVERSE", "nifty500")
    )
    if universe is None:
        return {"status": "UNAVAILABLE"}
    # Project only the immutable close decision. Never rescore with morning bars.
    try:
        from ..historical_evaluation.strategy_report import projection  # noqa: PLC0415

        retained, _ = _read_json(
            _artifact_path(storage_root, f"strategy-{prior}.json"), 131072
        )
        report = _read_bytes(
            _artifact_path(storage_root, f"report-{prior}.md"), MAX_REPORT_BYTES
        )
        if (
            f"- Decision digest `{retained['digest']}`".encode()
            not in report.splitlines()
        ):
            raise ValueError("unbound report")
        scan_facts = _dict(_require_available(context, "scan").get("facts")) or {}
        if (
            os.environ.get("SWING_REQUIRE_STRATEGY") == "1"
            and scan_facts.get("universe_type") != universe
        ):
            raise ValueError("prior scan belongs to another universe")
        if os.environ.get("SWING_REQUIRE_STRATEGY") == "1":
            from .scan_decision_evidence import (  # noqa: PLC0415
                admit_retained_scan_document_v1,
            )

            scan_path = _artifact_path(storage_root, f"scan-{prior}.json")
            admitted = admit_retained_scan_document_v1(
                _read_bytes(scan_path, MAX_ARTIFACT_BYTES)
            )
            if admitted["result_identity_sha256"] != scan_facts.get(
                "result_identity_sha256"
            ):
                raise ValueError("prior scan changed during projection")
        analysis = _dict(context.get("analysis")) or {}
        analysis_facts = _dict(analysis.get("facts")) or {}
        expected = analysis_facts.get("report_identity_sha256")
        if not _is_sha256(expected) and not (
            analysis.get("availability") == "MISSING"
            and scan_facts.get("candidate_count") == 0
        ):
            raise ValueError("missing analysis")
        strategy: dict[str, object] = projection(
            retained,
            str(prior),
            str(scan_facts["result_identity_sha256"]),
            str(expected) if expected is not None else None,
            universe=universe,
        )
        strategy["phase"] = "PRIOR_CLOSE_ONLY"
    except (OSError, ValueError, KeyError, TypeError):
        strategy = {"status": "UNAVAILABLE"}
    return strategy


def _project_watch(context: Mapping[str, object], strategy: dict[str, object]) -> None:
    """Reports use this watch field. Keep prior tier labels as diagnostics."""
    analysis = _dict(context.get("analysis")) or {}
    facts = _dict(analysis.get("facts"))
    if facts is not None and (
        strategy.get("digest") or os.environ.get("SWING_REQUIRE_STRATEGY") == "1"
    ):
        facts["diagnostic_tier_watch"] = facts.get("research_watch_symbols", [])
        facts["research_watch_symbols"] = strategy.get("research_watch", [])
        facts["watch_profile"] = strategy.get("profile", "UNAVAILABLE")


def build_premarket_brief(
    storage_root: Path,
    for_session: date,
    *,
    watchlist_file: Path | None,
    generated_at: str,
    direction_reader: Callable[
        [Path, Sequence[str], date, date], dict[str, dict[str, object]]
    ]
    | None = None,
) -> dict[str, object]:
    """Build one deterministic projection; raises for invalid requests only."""
    if not storage_root.is_absolute():
        raise PremarketInvalidRequest("storage root must be absolute")
    daily = storage_root / "daily-scan"
    if not os.path.lexists(daily):
        return _payload(
            status=_STATUS_BLOCKED,
            reason="DAILY_SCAN_MISSING",
            for_session=for_session,
            as_of_session=None,
            prior_context=None,
            watchlist=None,
            event_context=None,
            calendar={"availability": "MISSING", "decision": "UNKNOWN"},
            generated_at=generated_at,
        )
    if _admitted_retained_directory(storage_root, "daily-scan") is None:
        return _payload(
            status=_STATUS_BLOCKED,
            reason="DAILY_SCAN_UNSAFE",
            for_session=for_session,
            as_of_session=None,
            prior_context=None,
            watchlist=None,
            event_context=None,
            calendar={"availability": "MISSING", "decision": "UNKNOWN"},
            generated_at=generated_at,
        )
    coverage = _load_calendar(storage_root)
    decision, entry = _calendar_decision(coverage, for_session)
    calendar = {
        "availability": "AVAILABLE" if entry is not None else "MISSING",
        "decision": decision,
        "coverage_as_of": entry.get("as_of") if entry else None,
        "covered_from": cast("date", entry["covered_from"]).isoformat()
        if entry
        else None,
        "covered_to": cast("date", entry["covered_to"]).isoformat() if entry else None,
    }
    if decision == "CLOSED":
        return _payload(
            status=_STATUS_SKIPPED,
            reason="NSE_CLOSED_OR_WEEKEND",
            for_session=for_session,
            as_of_session=None,
            prior_context=None,
            watchlist=None,
            event_context=None,
            calendar=calendar,
            generated_at=generated_at,
        )
    prior = _discover_prior_session(storage_root, for_session, coverage)
    if prior is None:
        calendar["assumption"] = "NO_TRADING_DAY_RESOLVED"
        return _payload(
            status=_STATUS_BLOCKED,
            reason="NO_PRIOR_COMPLETED_SESSION",
            for_session=for_session,
            as_of_session=None,
            prior_context=None,
            watchlist=None,
            event_context=None,
            calendar=calendar,
            generated_at=generated_at,
        )
    if decision == "UNKNOWN":
        calendar["assumption"] = "WEEKDAY_OR_RETAINED_ARTIFACT_FALLBACK"
    context = _projection_context(storage_root, prior)
    try:
        strategy = _prior_strategy(
            storage_root,
            prior,
            context,
            for_session,
            _prior_trading_session(coverage, for_session) == prior,
        )
        _identity_check(
            context,
            {
                "session": prior.isoformat(),
                "empty_scan_with_strategy": strategy.get("digest")
                and (_dict(context.get("analysis")) or {}).get("availability")
                == "MISSING",
            },
        )
    except PremarketBlocked as blocked:
        return _payload(
            status=_STATUS_BLOCKED,
            reason=blocked.reason,
            for_session=for_session,
            as_of_session=prior,
            prior_context=cast("Mapping[str, object]", blocked.context),
            watchlist=None,
            event_context=None,
            calendar=calendar,
            generated_at=generated_at,
        )
    _project_watch(context, strategy)
    watchlist = _read_watchlist(watchlist_file)
    symbols = cast("list[str]", watchlist.get("symbols"))
    directions = (direction_reader or _bar_directions)(
        storage_root, symbols, for_session, prior
    )
    rows: list[dict[str, object]] = []
    for symbol in symbols:
        row: dict[str, object] = {"symbol": symbol}
        row.update(directions.get(symbol, {"direction": "UNAVAILABLE"}))
        rows.append(row)
    watchlist["symbols"] = rows
    event_context = {
        "corporate_actions": _corporate_actions(storage_root, for_session),
        "notices": _event_notices(storage_root, for_session),
    }
    limitations: list[str] = list(_LIMITATIONS)
    if decision == "UNKNOWN":
        limitations.append(
            "No retained NSE calendar covers the selected day; the prior session was derived from retained artifacts."
        )
    return _payload(
        status=_STATUS_GENERATED,
        reason=None,
        for_session=for_session,
        as_of_session=prior,
        prior_context=context,
        watchlist=watchlist,
        event_context=event_context,
        calendar=calendar,
        generated_at=generated_at,
    ) | {"limitations": limitations, "strategy": strategy}


def _write_payload(storage_root: Path, payload: Mapping[str, object]) -> Path:
    daily = storage_root / "daily-scan"
    if daily.is_symlink():
        raise PremarketInvalidRequest("daily-scan directory is unavailable")
    if not daily.exists():
        os.mkdir(daily, 0o700)
    daily_metadata = os.lstat(daily)
    if (
        not stat.S_ISDIR(daily_metadata.st_mode)
        or daily_metadata.st_uid != os.geteuid()
    ):
        raise PremarketInvalidRequest("daily-scan directory is unavailable")
    report_dir = daily / "premarket"
    if report_dir.is_symlink():
        raise PremarketInvalidRequest("premarket directory must not be a symlink")
    if not report_dir.exists():
        os.mkdir(report_dir, 0o700)
    metadata = os.lstat(report_dir)
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.geteuid()
        or stat.S_IMODE(metadata.st_mode) != 0o700
    ):
        raise PremarketInvalidRequest("premarket directory must be owner-only")
    date_text = str(payload["for_session"])
    target = report_dir / f"premarket-{date_text}.json"
    raw = (
        json.dumps(
            payload, ensure_ascii=True, sort_keys=True, allow_nan=False, indent=1
        )
        + "\n"
    ).encode("utf-8")
    temporary = report_dir / f".premarket-{date_text}.tmp-{os.getpid()}"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
    descriptor = os.open(temporary, flags, 0o600)
    try:
        try:
            os.write(descriptor, raw)
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        os.replace(temporary, target)
        directory = os.open(report_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise
    return target


def write_premarket_brief(
    storage_root: Path,
    for_session: date,
    *,
    watchlist_file: Path | None,
    generated_at: str,
    direction_reader: Callable[
        [Path, Sequence[str], date, date], dict[str, dict[str, object]]
    ]
    | None = None,
    portfolio_heat: dict[str, object] | None = None,
) -> tuple[dict[str, object], Path]:
    """Build, persist, and return one projection and its artifact path."""
    metadata = os.lstat(storage_root)
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.geteuid()
        or stat.S_IMODE(metadata.st_mode) != 0o700
    ):
        raise PremarketInvalidRequest("storage root must be owner-only")
    try:
        lease_result = StorageRootLease.try_acquire(storage_root)
    except StorageRootLeaseError as error:
        raise PremarketInvalidRequest("storage lease unavailable") from error
    if lease_result.outcome is not LeaseOutcome.ACQUIRED or lease_result.lease is None:
        raise PremarketBlocked("STORAGE_LEASE_BUSY")
    lease = lease_result.lease
    try:
        payload = build_premarket_brief(
            storage_root,
            for_session,
            watchlist_file=watchlist_file,
            generated_at=generated_at,
            direction_reader=direction_reader,
        )
        if portfolio_heat is not None:
            payload["portfolio_heat"] = portfolio_heat
        path = _write_payload(storage_root, payload)
        return payload, path
    finally:
        lease.close()


__all__ = [
    "PremarketBlocked",
    "PremarketInvalidRequest",
    "PremarketSkipped",
    "SCHEMA",
    "WATCHLIST_SCHEMA",
    "build_premarket_brief",
    "runtime_code_identity",
    "write_premarket_brief",
]
