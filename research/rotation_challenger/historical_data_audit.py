"""Read-only historical data availability and feasibility audit.

Scans actual retained archives, receipts and research artifacts and emits a
sanitized machine-readable inventory plus a year-by-year coverage matrix.  It
never writes into the storage root, never downloads data and never copies raw
market rows or owner-private paths into its output.
"""

from __future__ import annotations

import argparse
import base64
import csv
import gzip
import hashlib
import io
import json
import math
import re
import shutil
import subprocess
import zipfile
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Final
from urllib.parse import parse_qs, urlsplit

import pyarrow.parquet as pq  # pyright: ignore[reportMissingImports]

from swing_trading_ai_assistant.historical_evaluation.fresh_universe import (
    NIFTY500_URL,
    nifty500_rows,
    read_nifty500,
)
from swing_trading_ai_assistant.historical_evaluation.membership import (
    _parse_snapshot as _parse_membership_snapshot,
)
from swing_trading_ai_assistant.market_data.historical_nifty_universe import (
    read_historic_nifty_universe,
)
from swing_trading_ai_assistant.market_data.schedule_evidence import (
    MAX_SCHEDULE_BYTES,
    ScheduleEvidenceValidationError,
    parse_canonical_schedule_bytes,
)

SCHEMA: Final = "historical-data-feasibility-audit@v1"
UDIFF_START: Final = date(2024, 1, 1)
_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
_SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,63}\Z")
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_NOTICE_SOURCE = re.compile(
    r"https://(?:www\.)?niftyindices\.com/Press_Release/[^/]+\.pdf\Z"
)
_NOTICE_SYMBOL = re.compile(r"[A-Z0-9&-]+\Z")
_MONTHLY_STATUSES: Final = frozenset(
    {
        "full_dated_report",
        "archive_without_nifty500_report",
        "invalid_report",
        "http_404",
        "ambiguous_archive_member",
    }
)
_ARCHIVED_CONSTITUENT_URLS: Final = frozenset(
    {
        "www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
        "www.nseindia.com/content/indices/ind_cnx500list.csv",
        "www.nseindia.com/content/indices/ind_nifty500list.csv",
        "archives.nseindia.com/content/indices/ind_nifty500list.csv",
        "nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
    }
)
_IST: Final = timezone(timedelta(hours=5, minutes=30))
_ADJUSTED_PROVIDER_BASES: Final = {
    "nse-bhavcopy": "SPLIT_AND_BONUS_ADJUSTED",
    "upstox": "SPLIT_AND_BONUS_ADJUSTED",
    "bharatstock": "PROVIDER_REPORTED",
}
_SPECIAL_SESSION_URL: Final = (
    "https://nsearchives.nseindia.com/content/indices/ind_close_all_02032024.csv"
)
_SPECIAL_SESSION_DATE: Final = date(2024, 3, 2)
_ARCHIVE_ROW_LIMIT: Final = 1_000_000
_BONUS = re.compile(r"bonus[\s-]*(\d+)\s*:\s*(\d+)", re.IGNORECASE)
_SPLIT = re.compile(
    r"from\s+(?:rs\.?|re\.?)\s*([0-9.]+)\s*/?-?\s*.*?to\s+(?:rs\.?|re\.?)\s*([0-9.]+)",
    re.IGNORECASE,
)
_NON_PRICE_MARKERS: Final = (
    "dividend",
    "divdend",
    "dividned",
    "div - rs",
    "int div",
    "distribution",
    "interest",
    "meeting",
    "meting",
    "record date",
    "right",
    "rights",
    "demerger",
    "amalgamation",
    "merger",
    "buyback",
    "buy back",
    "buy-back",
    "scheme",
    "offer",
    "redemption",
    "conversion",
    "delisting",
    "listing",
    "name change",
    "symbol change",
    "reduction",
    "ncrps",
    "preference",
    "agm",
    "egm",
)
_LEGACY_REQUIRED: Final = frozenset(
    {
        "SYMBOL",
        "SERIES",
        "OPEN",
        "HIGH",
        "LOW",
        "CLOSE",
        "TOTTRDQTY",
        "TOTTRDVAL",
        "TIMESTAMP",
    }
)
_UDIFF_REQUIRED: Final = frozenset(
    {
        "TradDt",
        "FinInstrmTp",
        "ISIN",
        "TckrSymb",
        "SctySrs",
        "OpnPric",
        "HghPric",
        "LwPric",
        "ClsPric",
        "TtlTradgVol",
    }
)
_REGISTERED_PROFILES: Final = (
    "swing-growth-v3",
    "swing-growth-v4",
    "fast",
    "breadth",
    "defensive",
    "rank-first-daily",
    "selective-sizing-pooled",
    "selective-sizing",
    "buffered-breadth",
    "fast_guard",
    "fast_40",
    "breadth_narrow75",
    "breadth_40",
    "defensive_recovery",
    "defensive_40",
    "default",
    "swing-growth",
    "swing-growth-dynamic",
    "swing-growth-v2",
    "swing-growth-v2-3r",
    "swing-growth-v3-active",
    "swing-growth-v5",
)
_PROFILE_REQUIREMENTS: Final = {
    "swing-growth-v3": (120, "pure_pa_smc_20d_pb; common safety idx>=119"),
    "swing-growth-v4": (120, "pure_pa_smc_20d_pb; common safety idx>=119"),
    "fast": (241, "rotation engine: idx>=240, 240 prior aligned bars"),
    "breadth": (241, "rotation engine: idx>=240, 240 prior aligned bars"),
    "defensive": (241, "rotation engine: idx>=240, 240 prior aligned bars"),
    "rank-first-daily": (241, "rotation engine: 240 prior aligned bars"),
    "selective-sizing-pooled": (
        241,
        "rotation 240 prior bars; trigger first classified after 251 in-window reviews",
    ),
    "selective-sizing": (
        241,
        "rotation 240 prior bars; trigger first classified after 251 in-window reviews",
    ),
    "buffered-breadth": (241, "rotation engine: idx>=240"),
    "fast_guard": (241, "rotation engine: idx>=240"),
    "fast_40": (241, "rotation engine: idx>=240"),
    "breadth_narrow75": (241, "rotation engine: idx>=240"),
    "breadth_40": (241, "rotation engine: idx>=240"),
    "defensive_recovery": (241, "rotation engine: idx>=240"),
    "defensive_40": (241, "rotation engine: idx>=240"),
    "default": (252, "stage-2 strategies require idx>=251"),
    "swing-growth": (120, "pure_pa_smc_20d; common safety idx>=119"),
    "swing-growth-dynamic": (120, "pure_pa_smc_20d; common safety idx>=119"),
    "swing-growth-v2": (120, "pure_pa_smc_20d; common safety idx>=119"),
    "swing-growth-v2-3r": (120, "pure_pa_smc_20d; common safety idx>=119"),
    "swing-growth-v3-active": (120, "pure_pa_smc_20d_pb; common safety idx>=119"),
    "swing-growth-v5": (120, "pure_pa_smc_20d_pb; common safety idx>=119"),
}


class ArchiveError(ValueError):
    """Sanitized archive validation error code."""


class AuditError(ValueError):
    """Sanitized fail-closed audit integrity error."""


def _integrity_failure(family: str, errors: list[dict[str, str]]) -> None:
    if errors:
        codes = Counter(row["error"] for row in errors)
        raise AuditError(f"{family} integrity failure: {dict(sorted(codes.items()))}")


def _empty_year_state() -> dict[str, Any]:
    return {
        "sessions": 0,
        "sessions_with_isin": 0,
        "sessions_without_isin": 0,
        "formats": Counter(),
        "compressed_bytes": 0,
        "rows_total": 0,
        "eq_rows": 0,
        "be_rows": 0,
        "other_rows": 0,
        "invalid_rows": 0,
        "missing_isin_rows": 0,
        "invalid_isin_rows": 0,
        "invalid_symbol_rows": 0,
        "invalid_ohlc_rows": 0,
        "invalid_volume_rows": 0,
        "zero_volume_rows": 0,
        "invalid_turnover_rows": 0,
        "zero_turnover_rows": 0,
        "session_mismatch_rows": 0,
        "short_timestamp_rows": 0,
        "duplicate_identity_rows": 0,
        "positive_volume_eq_identities_sum": 0,
        "positive_volume_eq_identities_min": None,
        "positive_volume_eq_identities_max": None,
        "sessions_below_100_eq": 0,
        "low_row_sessions": [],
        "eq_isins": set(),
        "eq_symbols": set(),
    }


def _merge_year_state(target: dict[str, Any], source: dict[str, Any]) -> None:
    for key, value in source.items():
        if key in {"formats", "eq_isins", "eq_symbols"}:
            target[key].update(value)
        elif key == "low_row_sessions":
            target[key] = sorted({*target[key], *value})
        elif key in {
            "positive_volume_eq_identities_min",
            "positive_volume_eq_identities_max",
        }:
            if value is not None:
                current = target[key]
                target[key] = (
                    value
                    if current is None
                    else min(current, value)
                    if key.endswith("_min")
                    else max(current, value)
                )
        elif isinstance(value, int):
            target[key] += value


def _finalize_year_state(state: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in state.items():
        if key == "formats":
            out[key] = dict(sorted(value.items()))
        elif key in {"eq_isins", "eq_symbols"}:
            out[f"distinct_{key}"] = len(value)
        elif key == "low_row_sessions":
            out[key] = list(value)
        else:
            out[key] = value
    out["low_row_sessions"] = out["low_row_sessions"][:50]
    return out


def _parse_float(value: object, *, positive: bool = False) -> float | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        parsed = float(text)
    except ValueError:
        return None
    if not math.isfinite(parsed):
        return None
    if positive and parsed <= 0:
        return None
    return parsed if parsed >= 0 else None


def _parse_int(value: object) -> int | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        parsed = Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    if not parsed.is_finite() or parsed < 0 or parsed != parsed.to_integral_value():
        return None
    return int(parsed)


def _parse_aware_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.utcoffset() is not None else None


def _is_hex_digest(value: object) -> bool:
    return isinstance(value, str) and _HASH.fullmatch(value) is not None


def _month_sequence(start: str, end: str) -> list[str]:
    year, month = map(int, start.split("-"))
    end_year, end_month = map(int, end.split("-"))
    months: list[str] = []
    while (year, month) <= (end_year, end_month):
        months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year += 1
            month = 1
    return months


def _parse_positive_decimal(value: object) -> Decimal | None:
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() and parsed > 0 else None


def _parse_stamp(
    value: object, session: date, *, dated_legacy_member: bool
) -> tuple[date | None, bool]:
    if not isinstance(value, str) or not value.strip():
        return None, False
    text = value.strip()
    for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date(), False
        except ValueError:
            continue
    if dated_legacy_member:
        short = session.strftime("%d-%b-%y").casefold()
        if text.casefold() in {short, short.lstrip("0")}:
            return session, True
    return None, False


def _expected_member(session: date) -> str:
    return f"cm{session:%d%b%Y}bhav.csv".casefold()


def _event_classification(subject: str) -> tuple[str, Decimal | None]:  # noqa: C901
    text = subject.strip()
    folded = text.casefold()
    bonus = _BONUS.search(text)
    if bonus is not None:
        new, held = int(bonus.group(1)), int(bonus.group(2))
        if new <= 0 or held <= 0 or new + held > 1_000_000:
            return "invalid_split_or_bonus", None
        return "split_or_bonus_factor", Decimal(held) / Decimal(new + held)
    split = _SPLIT.search(text)
    if split is not None:
        old, new = Decimal(split.group(1)), Decimal(split.group(2))
        if not old.is_finite() or not new.is_finite() or old <= 0 or new <= 0:
            return "invalid_split_or_bonus", None
        return "split_or_bonus_factor", new / old
    if any(marker in folded for marker in _NON_PRICE_MARKERS):
        if any(
            k in folded
            for k in (
                "dividend",
                "interest",
                "meeting",
                "agm",
                "egm",
                "record",
            )
        ):
            return "dividend_or_agm", None
        if any(k in folded for k in ("merger", "amalgamation", "demerger", "scheme")):
            return "merger_or_scheme", None
        if "right" in folded:
            return "rights", None
        if "buyback" in folded or "buy back" in folded or "buy-back" in folded:
            return "buyback", None
        return "other_non_price", None
    if "bonus" in folded or "split" in folded or "sub-division" in folded:
        return "invalid_split_or_bonus", None
    return "unclassified", None


def _read_archive(  # noqa: C901 - explicit CSV schema boundary
    body: bytes, session: date, format_name: str
) -> tuple[dict[str, Any], set[str], set[str], set[str]]:
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            names = [
                name for name in archive.namelist() if name.casefold().endswith(".csv")
            ]
            if len(names) != 1:
                raise ArchiveError("ARCHIVE_INVALID")
            raw = archive.read(names[0])
    except (zipfile.BadZipFile, OSError, RuntimeError, KeyError):
        raise ArchiveError("ARCHIVE_INVALID") from None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ArchiveError("CSV_INVALID") from None
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration:
        raise ArchiveError("CSV_EMPTY") from None
    names_map = {name: idx for idx, name in enumerate(header)}
    if format_name == "udiff":
        if not _UDIFF_REQUIRED.issubset(names_map):
            raise ArchiveError("HEADER_INVALID")
        required_max = max(names_map[name] for name in _UDIFF_REQUIRED)
    elif not _LEGACY_REQUIRED.issubset(names_map):
        raise ArchiveError("HEADER_INVALID")
    else:
        required_max = max(names_map[name] for name in _LEGACY_REQUIRED)
    has_isin = "ISIN" in names_map and bool(names_map["ISIN"] < len(header))
    legacy_member = _expected_member(session)
    member_name = names[0].rsplit("/", 1)[-1].casefold()
    summary: dict[str, Any] = {
        "has_isin_column": has_isin,
        "rows_total": 0,
        "eq_rows": 0,
        "be_rows": 0,
        "other_rows": 0,
        "invalid_rows": 0,
        "missing_isin_rows": 0,
        "invalid_isin_rows": 0,
        "invalid_symbol_rows": 0,
        "invalid_ohlc_rows": 0,
        "invalid_volume_rows": 0,
        "zero_volume_rows": 0,
        "invalid_turnover_rows": 0,
        "zero_turnover_rows": 0,
        "session_mismatch_rows": 0,
        "short_timestamp_rows": 0,
        "duplicate_identity_rows": 0,
        "positive_volume_eq_identities": 0,
    }
    eq_isins: set[str] = set()
    eq_symbols: set[str] = set()
    positive_eq_isins: set[str] = set()
    seen: set[tuple[str, ...]] = set()
    for row in reader:
        summary["rows_total"] += 1
        if len(row) <= required_max:
            summary["invalid_rows"] += 1
            continue
        if format_name == "udiff":
            if row[names_map["FinInstrmTp"]].strip() != "STK":
                summary["other_rows"] += 1
                continue
            series = row[names_map["SctySrs"]].strip()
        else:
            series = row[names_map["SERIES"]].strip()
        if series not in {"EQ", "BE"}:
            summary["other_rows"] += 1
            continue
        if series == "EQ":
            summary["eq_rows"] += 1
        else:
            summary["be_rows"] += 1
        invalid = False
        if format_name == "udiff":
            isin = row[names_map["ISIN"]].strip()
            symbol = row[names_map["TckrSymb"]].strip()
            stamp, short = _parse_stamp(
                row[names_map["TradDt"]],
                session,
                dated_legacy_member=False,
            )
            open_ = _parse_float(row[names_map["OpnPric"]], positive=True)
            high = _parse_float(row[names_map["HghPric"]], positive=True)
            low = _parse_float(row[names_map["LwPric"]], positive=True)
            close = _parse_float(row[names_map["ClsPric"]], positive=True)
            volume = _parse_int(row[names_map["TtlTradgVol"]])
            turnover = _parse_float(
                row[names_map["TtlTrfVal"]]
                if "TtlTrfVal" in names_map and names_map["TtlTrfVal"] < len(row)
                else ""
            )
        else:
            isin = (
                row[names_map["ISIN"]].strip()
                if has_isin and names_map["ISIN"] < len(row)
                else ""
            )
            symbol = row[names_map["SYMBOL"]].strip()
            stamp, short = _parse_stamp(
                row[names_map["TIMESTAMP"]],
                session,
                dated_legacy_member=member_name == legacy_member,
            )
            open_ = _parse_float(row[names_map["OPEN"]], positive=True)
            high = _parse_float(row[names_map["HIGH"]], positive=True)
            low = _parse_float(row[names_map["LOW"]], positive=True)
            close = _parse_float(row[names_map["CLOSE"]], positive=True)
            volume = _parse_int(row[names_map["TOTTRDQTY"]])
            turnover = _parse_float(row[names_map["TOTTRDVAL"]])
        if short:
            summary["short_timestamp_rows"] += 1
        if stamp != session:
            summary["session_mismatch_rows"] += 1
            invalid = True
        if has_isin:
            if not isin:
                summary["missing_isin_rows"] += 1
                invalid = True
            elif _ISIN.fullmatch(isin) is None:
                summary["invalid_isin_rows"] += 1
                invalid = True
        else:
            summary["missing_isin_rows"] += 1
        if _SYMBOL.fullmatch(symbol) is None:
            summary["invalid_symbol_rows"] += 1
            invalid = True
        if (
            open_ is None
            or high is None
            or low is None
            or close is None
            or high < max(open_, close)
            or low > min(open_, close)
            or high < low
        ):
            summary["invalid_ohlc_rows"] += 1
            invalid = True
        if volume is None:
            summary["invalid_volume_rows"] += 1
            invalid = True
        elif volume == 0:
            summary["zero_volume_rows"] += 1
        if turnover is None:
            summary["invalid_turnover_rows"] += 1
            invalid = True
        elif turnover == 0:
            summary["zero_turnover_rows"] += 1
        key: tuple[str, ...] = (
            ("ISIN", isin) if has_isin else ("SYMBOL", symbol, series)
        )
        if key in seen:
            summary["duplicate_identity_rows"] += 1
            invalid = True
        else:
            seen.add(key)
        if invalid:
            summary["invalid_rows"] += 1
        identity_ok = _SYMBOL.fullmatch(symbol) is not None and (
            (has_isin and _ISIN.fullmatch(isin) is not None) or not has_isin
        )
        if identity_ok and series == "EQ":
            if has_isin:
                eq_isins.add(isin)
            eq_symbols.add(symbol)
            if volume is not None and volume > 0 and not invalid:
                positive_eq_isins.add(isin if has_isin else symbol)
    summary["positive_volume_eq_identities"] = len(positive_eq_isins)
    if summary["invalid_rows"]:
        raise ArchiveError("ROW_INVALID")
    if summary["rows_total"] == 0 or summary["eq_rows"] + summary["be_rows"] == 0:
        raise ArchiveError("CSV_EMPTY")
    return summary, eq_isins, eq_symbols, positive_eq_isins


def _accumulate(
    state: dict[str, Any],
    session: date,
    format_name: str,
    size: int,
    summary: dict[str, Any],
    eq_isins: set[str],
    eq_symbols: set[str],
) -> None:
    state["sessions"] += 1
    if summary["has_isin_column"]:
        state["sessions_with_isin"] += 1
    else:
        state["sessions_without_isin"] += 1
    state["formats"][format_name] += 1
    state["compressed_bytes"] += size
    for key in (
        "rows_total",
        "eq_rows",
        "be_rows",
        "other_rows",
        "invalid_rows",
        "missing_isin_rows",
        "invalid_isin_rows",
        "invalid_symbol_rows",
        "invalid_ohlc_rows",
        "invalid_volume_rows",
        "zero_volume_rows",
        "invalid_turnover_rows",
        "zero_turnover_rows",
        "session_mismatch_rows",
        "short_timestamp_rows",
        "duplicate_identity_rows",
    ):
        state[key] += summary[key]
    identities = summary["positive_volume_eq_identities"]
    state["positive_volume_eq_identities_sum"] += identities
    current_min = state["positive_volume_eq_identities_min"]
    current_max = state["positive_volume_eq_identities_max"]
    state["positive_volume_eq_identities_min"] = (
        identities if current_min is None else min(current_min, identities)
    )
    state["positive_volume_eq_identities_max"] = (
        identities if current_max is None else max(current_max, identities)
    )
    if identities < 100:
        state["sessions_below_100_eq"] += 1
        state["low_row_sessions"].append(str(session))
    state["eq_isins"].update(eq_isins)
    state["eq_symbols"].update(eq_symbols)


def _audit_raw_root(  # noqa: C901 - bounded local archive scan
    root: Path,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, str]]:
    raw_root = root / "bhavcopy-raw" / "source=nse-cm"
    by_year: dict[str, dict[str, Any]] = defaultdict(_empty_year_state)
    hashes: dict[str, str] = {}
    errors: list[dict[str, str]] = []
    first_seen: dict[str, str] = {}
    last_seen: dict[str, str] = {}
    weekend_dates: list[str] = []
    sessions: list[date] = []
    for session_dir in sorted(raw_root.glob("format=*/session=*")):
        format_name = session_dir.parent.name.split("=", 1)[1]
        session_text = session_dir.name.split("=", 1)[1]
        try:
            session = date.fromisoformat(session_text)
        except ValueError:
            errors.append({"session": session_text, "error": "SESSION_DIR_INVALID"})
            continue
        zips = sorted(session_dir.glob("*.zip"))
        sidecars = sorted(session_dir.glob("*.json"))
        if len(zips) != 1 or len(sidecars) != 1:
            errors.append({"session": session_text, "error": "FILES_INVALID"})
            continue
        zip_path, sidecar_path = zips[0], sidecars[0]
        try:
            body = zip_path.read_bytes()
            meta = json.loads(sidecar_path.read_text())
        except (OSError, ValueError):
            errors.append({"session": session_text, "error": "READ_INVALID"})
            continue
        if not isinstance(meta, dict):
            errors.append({"session": session_text, "error": "SIDECAR_MISMATCH"})
            continue
        digest = hashlib.sha256(body).hexdigest()
        expected_format = "udiff" if session >= UDIFF_START else "legacy"
        if (
            meta.get("schema") != "nse-bhavcopy-raw@v1"
            or meta.get("session") != session_text
            or meta.get("format") != format_name
            or format_name != expected_format
            or meta.get("sha256") != digest
            or meta.get("bytes") != len(body)
            or not str(meta.get("url", "")).startswith(
                "https://nsearchives.nseindia.com/"
            )
        ):
            errors.append({"session": session_text, "error": "SIDECAR_MISMATCH"})
            continue
        if session_text in hashes:
            errors.append({"session": session_text, "error": "DUPLICATE_SESSION"})
            continue
        hashes[session_text] = digest
        sessions.append(session)
        if session.weekday() >= 5:
            weekend_dates.append(session_text)
        try:
            summary, eq_isins, eq_symbols, positive = _read_archive(
                body, session, format_name
            )
        except ArchiveError as exc:
            errors.append({"session": session_text, "error": str(exc)})
            continue
        state = by_year[str(session.year)]
        _accumulate(
            state, session, format_name, len(body), summary, eq_isins, eq_symbols
        )
        for isin in positive:
            if not _has_isin(summary):
                continue
            first_seen.setdefault(isin, session_text)
            last_seen[isin] = session_text
    resolved = {
        year: _finalize_year_state(state) for year, state in sorted(by_year.items())
    }
    _integrity_failure("raw archive", errors)
    if not sessions:
        raise AuditError("raw archive missing")
    output = {
        "source": "bhavcopy-raw/source=nse-cm",
        "sessions": len(sessions),
        "min_date": str(min(sessions)) if sessions else None,
        "max_date": str(max(sessions)) if sessions else None,
        "formats": dict(
            Counter("udiff" if s >= UDIFF_START else "legacy" for s in sessions)
        ),
        "compressed_bytes": sum(row["compressed_bytes"] for row in resolved.values()),
        "integrity": {
            "sidecar_and_digest_errors": len(errors),
            "error_codes": dict(Counter(row["error"] for row in errors)),
        },
        "validation_errors": errors[:100],
        "by_year": resolved,
        "weekend_session_dates": sorted(weekend_dates),
        "identity_churn": {
            "first_observed_positive_eq_isin_by_year": dict(
                sorted(Counter(value[:4] for value in first_seen.values()).items())
            ),
            "last_observed_positive_eq_isin_by_year": dict(
                sorted(Counter(value[:4] for value in last_seen.values()).items())
            ),
            "distinct_positive_eq_isins": len(first_seen),
        },
    }
    return output, dict(by_year), hashes


def _has_isin(summary: dict[str, Any]) -> bool:
    return bool(summary["has_isin_column"])


def _audit_legacy_cache(  # noqa: C901 - bounded local archive scan
    cache: Path, root_hashes: dict[str, str]
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    raw_paths: list[Path] = [
        path
        for folder in sorted(cache.glob("raw-*"))
        for path in sorted(folder.glob("*.zip"))
    ]
    if not raw_paths:
        raise AuditError("legacy cache contains no raw ZIPs")
    manifest_path = cache / "inventory.json"
    if not manifest_path.is_file():
        raise AuditError("legacy cache inventory manifest missing")
    try:
        manifest_payload = json.loads(manifest_path.read_text())
    except (OSError, ValueError):
        raise AuditError("legacy cache inventory manifest unreadable") from None
    manifest = (
        manifest_payload.get("sha256") if isinstance(manifest_payload, dict) else None
    )
    if not isinstance(manifest, dict) or not manifest:
        raise AuditError("legacy cache inventory manifest invalid")
    if not all(isinstance(key, str) for key in manifest):
        raise AuditError("legacy cache inventory manifest invalid")
    expected_manifest_paths = {path.relative_to(cache).as_posix() for path in raw_paths}
    manifest_paths = set(manifest)
    if manifest_paths - expected_manifest_paths:
        raise AuditError("legacy cache manifest-listed ZIP missing")
    if expected_manifest_paths - manifest_paths:
        raise AuditError("legacy cache manifest missing entry")
    fetch_summaries: dict[str, dict[str, Any]] = {}
    fetch_expected: dict[str, str] = {}
    for path in sorted(cache.glob("fetch-*.jsonl")):
        year = path.stem.split("-", 1)[1]
        statuses: Counter[str] = Counter()
        reported: dict[str, int] = {}
        summary_seen = False
        invalid_lines = 0
        try:
            lines = path.read_text().splitlines()
        except OSError:
            raise AuditError("legacy cache fetch log unreadable") from None
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                invalid_lines += 1
                continue
            if not isinstance(row, dict):
                invalid_lines += 1
                continue
            if "summary" in row:
                summary = row.get("summary")
                if summary_seen or not isinstance(summary, dict) or not summary:
                    raise AuditError("legacy cache fetch summary invalid")
                if any(isinstance(value, bool) for value in summary.values()):
                    raise AuditError("legacy cache fetch summary invalid")
                try:
                    reported = {str(k): int(v) for k, v in summary.items()}
                except (TypeError, ValueError):
                    raise AuditError("legacy cache fetch summary invalid") from None
                if any(value < 0 for value in reported.values()):
                    raise AuditError("legacy cache fetch summary invalid")
                summary_seen = True
            elif "status" in row:
                status = row.get("status")
                date_text = row.get("date")
                if (
                    status not in {"cached", "failed"}
                    or not isinstance(date_text, str)
                    or _parse_iso_date(date_text) is None
                ):
                    invalid_lines += 1
                    continue
                statuses[status] += 1
                if status == "failed":
                    http_code = row.get("http")
                    error_text = row.get("error")
                    if (
                        (
                            "http" in row
                            and (
                                not isinstance(http_code, int)
                                or isinstance(http_code, bool)
                                or not 100 <= http_code <= 599
                            )
                        )
                        or (
                            "error" in row
                            and (
                                not isinstance(error_text, str)
                                or not error_text.strip()
                            )
                        )
                        or "sha256" in row
                        or "bytes" in row
                    ):
                        invalid_lines += 1
                    continue
                digest_text = row.get("sha256")
                byte_count = row.get("bytes")
                if (
                    not isinstance(digest_text, str)
                    or _HASH.fullmatch(digest_text) is None
                    or (
                        "bytes" in row
                        and (
                            not isinstance(byte_count, int)
                            or isinstance(byte_count, bool)
                            or byte_count < 0
                        )
                    )
                ):
                    invalid_lines += 1
                    continue
                if (
                    date_text in fetch_expected
                    and fetch_expected[date_text] != digest_text
                ):
                    raise AuditError("legacy cache fetch log conflicting hash")
                fetch_expected[date_text] = digest_text
            elif "date" in row or "sha256" in row:
                invalid_lines += 1
        if invalid_lines:
            raise AuditError("legacy cache fetch log invalid")
        if (
            not summary_seen
            or reported.get("cached") != statuses.get("cached", 0)
            or reported.get("failed", 0) != statuses.get("failed", 0)
        ):
            raise AuditError("legacy cache fetch summary mismatch")
        fetch_summaries[year] = {
            "logged_statuses": dict(sorted(statuses.items())),
            "reported_summary": reported,
            "invalid_lines": 0,
        }
    by_year: dict[str, dict[str, Any]] = defaultdict(_empty_year_state)
    cache_only: dict[str, dict[str, Any]] = defaultdict(_empty_year_state)
    errors: list[dict[str, str]] = []
    overlap_matches = 0
    overlap_mismatches = 0
    overlap_sessions = 0
    manifest_matches = 0
    fetch_matches = 0
    fetch_checked = 0
    unique_sessions: dict[str, str] = {}
    seen_cache: set[str] = set()
    first_seen: dict[str, str] = {}
    last_seen: dict[str, str] = {}
    weekend_dates: list[str] = []
    for path in raw_paths:
        relative = path.relative_to(cache).as_posix()
        session_text = path.stem
        try:
            session = date.fromisoformat(session_text)
        except ValueError:
            errors.append({"session": session_text, "error": "SESSION_NAME_INVALID"})
            continue
        if session_text in seen_cache:
            raise AuditError("legacy cache duplicate session")
        seen_cache.add(session_text)
        try:
            body = path.read_bytes()
        except OSError:
            errors.append({"session": session_text, "error": "READ_INVALID"})
            continue
        digest = hashlib.sha256(body).hexdigest()
        if relative not in manifest:
            raise AuditError("legacy cache manifest missing entry")
        if manifest[relative] != digest:
            raise AuditError("legacy cache manifest digest mismatch")
        manifest_matches += 1
        if session_text in fetch_expected:
            fetch_checked += 1
            if fetch_expected[session_text] != digest:
                raise AuditError("legacy cache fetch digest mismatch")
            fetch_matches += 1
        try:
            summary, eq_isins, eq_symbols, positive = _read_archive(
                body, session, "legacy"
            )
        except ArchiveError as exc:
            errors.append({"session": session_text, "error": str(exc)})
            continue
        _accumulate(
            by_year[str(session.year)],
            session,
            "legacy",
            len(body),
            summary,
            eq_isins,
            eq_symbols,
        )
        if session.weekday() >= 5:
            weekend_dates.append(session_text)
        if session_text in root_hashes:
            overlap_sessions += 1
            if root_hashes[session_text] == digest:
                overlap_matches += 1
            else:
                overlap_mismatches += 1
            continue
        unique_sessions[session_text] = digest
        _accumulate(
            cache_only[str(session.year)],
            session,
            "legacy",
            len(body),
            summary,
            eq_isins,
            eq_symbols,
        )
        if summary["has_isin_column"]:
            for isin in positive:
                first_seen.setdefault(isin, session_text)
                last_seen[isin] = session_text
    if overlap_mismatches:
        raise AuditError("legacy cache overlap digest mismatch")
    if set(fetch_expected) - seen_cache:
        raise AuditError("legacy cache fetch log missing ZIP")
    if seen_cache - set(fetch_expected):
        raise AuditError("legacy cache fetch log missing ZIP entry")
    _integrity_failure("legacy cache", errors)
    resolved = {
        year: _finalize_year_state(state) for year, state in sorted(by_year.items())
    }
    output = {
        "source": "legacy-cache/raw-*",
        "sessions": sum(row["sessions"] for row in resolved.values()),
        "compressed_bytes": sum(row["compressed_bytes"] for row in resolved.values()),
        "validation_errors": [],
        "manifest_verification": {
            "entries": len(manifest),
            "matched": manifest_matches,
            "mismatches": 0,
        },
        "fetch_log_digest_verification": {
            "checked": fetch_checked,
            "matched": fetch_matches,
            "mismatches": 0,
        },
        "by_year": resolved,
        "overlap_with_data_root": {
            "overlapping_sessions": overlap_sessions,
            "matching_sha256": overlap_matches,
            "mismatching_sha256": 0,
            "unique_sessions_outside_data_root": len(unique_sessions),
        },
        "fetch_summaries": fetch_summaries,
        "weekend_session_dates": sorted(set(weekend_dates)),
        "identity_churn": {
            "first_observed_positive_eq_isin_by_year": dict(
                sorted(Counter(value[:4] for value in first_seen.values()).items())
            ),
            "last_observed_positive_eq_isin_by_year": dict(
                sorted(Counter(value[:4] for value in last_seen.values()).items())
            ),
            "distinct_positive_eq_isins": len(first_seen),
        },
    }
    return output, dict(cache_only)


def _audit_adjusted_daily(root: Path) -> dict[str, Any]:  # noqa: C901 - one parquet scan
    base = root / "adjusted_daily"
    candidate_files = sorted(base.glob("provider=*/req=*/data.parquet"))
    if not candidate_files:
        raise AuditError("adjusted daily parquet missing")
    required_columns = {
        "isin",
        "exchange",
        "symbol",
        "session",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "source_open",
        "source_high",
        "source_low",
        "source_close",
        "source_adjusted_close",
        "source_adjustment_factor",
        "source_isin",
        "source_symbol",
        "source_series",
        "as_of",
    }
    years: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "stored_rows": 0,
            "sessions": set(),
            "symbols": set(),
            "isins": set(),
            "series": Counter(),
            "non_unit_factor_rows": 0,
            "identity_changed_rows": 0,
            "symbol_changed_rows": 0,
        }
    )
    providers: Counter[str] = Counter()
    bases: Counter[str] = Counter()
    unsupported_providers: Counter[str] = Counter()
    unsupported_bases: Counter[str] = Counter()
    supported_files = 0
    unsupported_files = 0
    all_symbols: set[str] = set()
    all_isins: set[str] = set()
    total_series: Counter[str] = Counter()
    stored_rows = 0
    null_adjusted_close = 0
    null_factor = 0
    missing_series_rows = 0
    missing_ca_sha = 0
    non_unit_factor = 0
    identity_changed = 0
    symbol_changed = 0
    observed_versions: dict[tuple[str, date], bytes] = {}
    overlapping_keys: set[tuple[str, date]] = set()
    overlap_differing_keys: set[tuple[str, date]] = set()
    min_session: date | None = None
    max_session: date | None = None
    non_eq_rows = 0
    for path in candidate_files:
        try:
            table = pq.read_table(path)
            metadata = pq.ParquetFile(path).metadata.metadata or {}
        except Exception:
            raise AuditError("adjusted daily parquet unreadable") from None
        meta = {
            key.decode("ascii", errors="ignore"): value.decode("utf-8", errors="ignore")
            for key, value in metadata.items()
        }
        provider_id = meta.get("provider")
        basis = meta.get("adjustment_basis")
        if (
            not isinstance(provider_id, str)
            or not provider_id
            or not isinstance(basis, str)
            or not basis
        ):
            raise AuditError("adjusted daily metadata invalid")
        provider_dir = path.parent.parent.name
        if provider_dir.startswith("provider="):
            provider_dir = provider_dir.removeprefix("provider=")
        expected_basis = _ADJUSTED_PROVIDER_BASES.get(provider_id)
        if (
            provider_dir != provider_id
            or expected_basis is None
            or basis != expected_basis
        ):
            unsupported_files += 1
            unsupported_providers[provider_dir] += 1
            unsupported_bases[basis] += 1
            continue
        supported_files += 1
        request_identity = path.parent.name.removeprefix("req=")
        corporate_action_sha = meta.get("corporate_action_sha256")
        if provider_id == "nse-bhavcopy":
            corporate_action_valid = _is_hex_digest(corporate_action_sha)
        else:
            corporate_action_valid = isinstance(corporate_action_sha, str) and (
                corporate_action_sha == "" or _is_hex_digest(corporate_action_sha)
            )
        if (
            meta.get("schema_version") != "1"
            or not corporate_action_valid
            or not _is_hex_digest(meta.get("request_identity_sha256"))
            or meta.get("request_identity_sha256") != request_identity
            or _parse_aware_datetime(meta.get("retrieved_at")) is None
            or _parse_iso_date(meta.get("from_session")) is None
            or _parse_iso_date(meta.get("to_session")) is None
            or not isinstance(meta.get("isin"), str)
            or _ISIN.fullmatch(meta["isin"]) is None
            or not isinstance(meta.get("symbol"), str)
            or _SYMBOL.fullmatch(meta["symbol"]) is None
        ):
            raise AuditError("adjusted daily metadata invalid")
        if meta.get("row_count") != str(table.num_rows) or table.num_rows == 0:
            raise AuditError("adjusted daily metadata row count mismatch")
        if not required_columns.issubset(table.column_names):
            raise AuditError("adjusted daily schema missing required columns")
        if corporate_action_sha == "":
            missing_ca_sha += table.num_rows
        from_session = date.fromisoformat(meta["from_session"])
        to_session = date.fromisoformat(meta["to_session"])
        file_sessions: list[date] = []
        file_seen: set[tuple[str, date]] = set()
        providers[provider_id] += 1
        bases[basis] += 1
        for row in table.to_pylist():
            session = row.get("session")
            symbol = row.get("symbol")
            isin = row.get("isin")
            if (
                not isinstance(session, date)
                or isinstance(session, datetime)
                or not isinstance(symbol, str)
                or _SYMBOL.fullmatch(symbol) is None
                or not isinstance(isin, str)
                or _ISIN.fullmatch(isin) is None
                or isin != meta["isin"]
                or symbol != meta["symbol"]
                or row.get("exchange") != "NSE"
            ):
                raise AuditError("adjusted daily row invalid")
            if not from_session <= session <= to_session:
                raise AuditError("adjusted daily row date invalid")
            volume = row.get("volume")
            if not isinstance(volume, int) or isinstance(volume, bool) or volume < 0:
                raise AuditError("adjusted daily row invalid")
            open_, high, low, close = (
                row.get("open"),
                row.get("high"),
                row.get("low"),
                row.get("close"),
            )
            if (
                any(
                    not isinstance(value, (int, float))
                    or isinstance(value, bool)
                    or not math.isfinite(float(value))
                    or float(value) <= 0
                    for value in (open_, high, low, close)
                )
                or high < max(open_, close)
                or low > min(open_, close)
                or high < low
            ):
                raise AuditError("adjusted daily row invalid")
            source_values = {
                key: _parse_positive_decimal(row.get(key))
                for key in (
                    "source_open",
                    "source_high",
                    "source_low",
                    "source_close",
                )
            }
            if any(value is None for value in source_values.values()):
                raise AuditError("adjusted daily row invalid")
            source_open = source_values["source_open"]
            source_high = source_values["source_high"]
            source_low = source_values["source_low"]
            source_close = source_values["source_close"]
            if (
                source_open is None
                or source_high is None
                or source_low is None
                or source_close is None
            ):
                raise AuditError("adjusted daily row invalid")
            if (
                source_high < max(source_open, source_close)
                or source_low > min(source_open, source_close)
                or source_high < source_low
            ):
                raise AuditError("adjusted daily row invalid")
            source_isin = row.get("source_isin")
            source_symbol = row.get("source_symbol")
            source_series = row.get("source_series")
            as_of = row.get("as_of")
            if provider_id == "nse-bhavcopy":
                if (
                    not isinstance(source_isin, str)
                    or _ISIN.fullmatch(source_isin) is None
                    or not isinstance(source_symbol, str)
                    or _SYMBOL.fullmatch(source_symbol) is None
                    or not isinstance(source_series, str)
                    or source_series not in {"EQ", "BE"}
                    or not isinstance(as_of, date)
                    or isinstance(as_of, datetime)
                ):
                    raise AuditError("adjusted daily row invalid")
            else:
                if source_isin is not None and (
                    not isinstance(source_isin, str)
                    or _ISIN.fullmatch(source_isin) is None
                ):
                    raise AuditError("adjusted daily row invalid")
                if source_symbol is not None and (
                    not isinstance(source_symbol, str)
                    or _SYMBOL.fullmatch(source_symbol) is None
                ):
                    raise AuditError("adjusted daily row invalid")
                if source_series is not None and (
                    not isinstance(source_series, str) or not source_series.strip()
                ):
                    raise AuditError("adjusted daily row invalid")
                if as_of is not None and (
                    not isinstance(as_of, date) or isinstance(as_of, datetime)
                ):
                    raise AuditError("adjusted daily row invalid")
            adjusted_raw = row.get("source_adjusted_close")
            factor_raw = row.get("source_adjustment_factor")
            adjusted_close = (
                None if adjusted_raw is None else _parse_positive_decimal(adjusted_raw)
            )
            factor = None if factor_raw is None else _parse_positive_decimal(factor_raw)
            if adjusted_raw is not None and adjusted_close is None:
                raise AuditError("adjusted daily row invalid")
            if factor_raw is not None and factor is None:
                raise AuditError("adjusted daily row invalid")
            tolerance = Decimal("0.000001")
            if provider_id == "nse-bhavcopy":
                if adjusted_close is None or factor is None or factor <= 0:
                    raise AuditError("adjusted daily row invalid")
                for raw_value, source_value in (
                    (open_, source_open),
                    (high, source_high),
                    (low, source_low),
                    (close, source_close),
                ):
                    if abs(Decimal(str(raw_value)) - source_value) > tolerance:
                        raise AuditError("adjusted daily row invalid")
                if abs(adjusted_close - source_close * factor) > tolerance:
                    raise AuditError("adjusted daily row invalid")
            elif provider_id == "upstox":
                if adjusted_close is None or factor is None or factor <= 0:
                    raise AuditError("adjusted daily row invalid")
                for raw_value, source_value in (
                    (open_, source_open),
                    (high, source_high),
                    (low, source_low),
                    (close, source_close),
                ):
                    if abs(Decimal(str(raw_value)) - source_value * factor) > tolerance:
                        raise AuditError("adjusted daily row invalid")
                if abs(adjusted_close - source_close * factor) > tolerance:
                    raise AuditError("adjusted daily row invalid")
            else:
                if adjusted_raw is None:
                    null_adjusted_close += 1
                if factor_raw is None:
                    null_factor += 1
                for raw_value, source_value in (
                    (open_, source_open),
                    (high, source_high),
                    (low, source_low),
                    (close, source_close),
                ):
                    if abs(Decimal(str(raw_value)) - source_value) > tolerance:
                        raise AuditError("adjusted daily row invalid")
            key = (isin, session)
            if key in file_seen:
                raise AuditError("adjusted daily duplicate identity/session")
            file_seen.add(key)
            version_payload = (
                provider_id,
                basis,
                str(corporate_action_sha),
                row["exchange"],
                isin,
                symbol,
                session.isoformat(),
                open_,
                high,
                low,
                close,
                volume,
                row["source_open"],
                row["source_high"],
                row["source_low"],
                row["source_close"],
                adjusted_raw,
                factor_raw,
                source_isin,
                source_symbol,
                source_series,
                None if as_of is None else as_of.isoformat(),
            )
            version_digest = hashlib.sha256(repr(version_payload).encode()).digest()
            existing_version = observed_versions.get(key)
            if existing_version is None:
                observed_versions[key] = version_digest
            else:
                overlapping_keys.add(key)
                if existing_version != version_digest:
                    overlap_differing_keys.add(key)
            stored_rows += 1
            file_sessions.append(session)
            if min_session is None or session < min_session:
                min_session = session
            if max_session is None or session > max_session:
                max_session = session
            year = years[str(session.year)]
            year["stored_rows"] += 1
            year["sessions"].add(str(session))
            year["symbols"].add(symbol)
            year["isins"].add(isin)
            all_symbols.add(symbol)
            all_isins.add(isin)
            if source_series is None:
                missing_series_rows += 1
            else:
                year["series"][source_series] += 1
                total_series[source_series] += 1
                if source_series != "EQ":
                    non_eq_rows += 1
            if factor is not None and factor != Decimal(1):
                non_unit_factor += 1
                year["non_unit_factor_rows"] += 1
            if source_isin is not None and source_isin != isin:
                identity_changed += 1
                year["identity_changed_rows"] += 1
            if source_symbol is not None and source_symbol != symbol:
                symbol_changed += 1
                year["symbol_changed_rows"] += 1
        if min(file_sessions) != from_session or max(file_sessions) != to_session:
            raise AuditError("adjusted daily metadata row count mismatch")
    distinct_rows = len(observed_versions)
    year_distinct_rows: Counter[str] = Counter(
        str(key[1].year) for key in observed_versions
    )
    resolved_years: dict[str, Any] = {}
    for year, state in sorted(years.items()):
        resolved_years[year] = {
            "rows": year_distinct_rows.get(year, 0),
            "stored_rows": state["stored_rows"],
            "sessions": len(state["sessions"]),
            "symbols": len(state["symbols"]),
            "isins": len(state["isins"]),
            "series": dict(sorted(state["series"].items())),
            "non_unit_factor_rows": state["non_unit_factor_rows"],
            "identity_changed_rows": state["identity_changed_rows"],
            "symbol_changed_rows": state["symbol_changed_rows"],
        }
    return {
        "source": "adjusted_daily",
        "files": supported_files,
        "discovered_files": len(candidate_files),
        "unsupported_files": unsupported_files,
        "unsupported_provider_counts": dict(sorted(unsupported_providers.items())),
        "unsupported_adjustment_basis_counts": dict(sorted(unsupported_bases.items())),
        "rows": distinct_rows,
        "stored_rows": stored_rows,
        "distinct_isin_session_rows": distinct_rows,
        "overlapping_isin_session_rows": len(overlapping_keys),
        "overlap_extra_rows": stored_rows - distinct_rows,
        "overlap_differing_version_rows": len(overlap_differing_keys),
        "min_date": str(min_session) if min_session else None,
        "max_date": str(max_session) if max_session else None,
        "providers": dict(sorted(providers.items())),
        "adjustment_basis": dict(sorted(bases.items())),
        "distinct_symbols": len(all_symbols),
        "distinct_isins": len(all_isins),
        "series": dict(sorted(total_series.items())),
        "null_adjusted_close": null_adjusted_close,
        "null_factor": null_factor,
        "missing_source_series_rows": missing_series_rows,
        "non_unit_factor_rows": non_unit_factor,
        "identity_changed_rows": identity_changed,
        "symbol_changed_rows": symbol_changed,
        "invalid_ohlc_rows": 0,
        "non_eq_rows": non_eq_rows,
        "within_request_duplicate_rows": 0,
        "metadata_row_count_mismatches": 0,
        "missing_corporate_action_sha_rows": missing_ca_sha,
        "by_year": resolved_years,
    }


def _parse_iso_date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _audit_corporate_actions(  # noqa: C901 - retrospective annual snapshots
    root: Path, legacy_cache: Path | None
) -> dict[str, Any]:
    roots = [root / "corporate-actions" / "source=nse"]
    if legacy_cache is not None:
        roots.append(legacy_cache / "corporate-actions" / "source=nse")
    by_year: dict[str, dict[tuple[Any, ...], dict[str, Any]]] = defaultdict(dict)
    total_rows = 0
    files = 0
    invalid_files = 0
    for base in roots:
        if not base.exists():
            continue
        for path in sorted(base.glob("year=*/*.json")):
            files += 1
            year_text = path.parent.name.split("=", 1)[1]
            if re.fullmatch(r"[0-9]{4}", year_text) is None:
                raise AuditError("corporate action snapshot year invalid")
            year = year_text
            if path.is_symlink() or re.fullmatch(r"[0-9a-f]{64}", path.stem) is None:
                raise AuditError("corporate action snapshot filename invalid")
            try:
                raw = path.read_bytes()
            except OSError:
                raise AuditError("corporate action snapshot unreadable") from None
            if hashlib.sha256(raw).hexdigest() != path.stem:
                raise AuditError("corporate action snapshot digest mismatch")
            try:
                payload = json.loads(raw)
            except ValueError:
                raise AuditError("corporate action snapshot unreadable") from None
            if not isinstance(payload, list):
                raise AuditError("corporate action snapshot invalid")
            for event in payload:
                if not isinstance(event, dict):
                    raise AuditError("corporate action event invalid")
                if (
                    not isinstance(event.get("symbol"), str)
                    or _SYMBOL.fullmatch(event["symbol"].strip()) is None
                    or not isinstance(event.get("subject"), str)
                    or not event["subject"].strip()
                    or not isinstance(event.get("series"), str)
                    or not event["series"].strip()
                    or not isinstance(event.get("isin"), str)
                ):
                    raise AuditError("corporate action event invalid")
                try:
                    ex_date = datetime.strptime(
                        str(event.get("exDate") or ""), "%d-%b-%Y"
                    ).date()
                except ValueError:
                    raise AuditError("corporate action event invalid") from None
                if str(ex_date.year) != year:
                    raise AuditError("corporate action year mismatch")
                total_rows += 1
                key = (
                    event.get("symbol"),
                    event.get("isin"),
                    event.get("exDate"),
                    event.get("subject"),
                )
                by_year[year][key] = event
    if files == 0:
        raise AuditError("corporate action snapshots missing")
    resolved: dict[str, Any] = {}
    overall_min: date | None = None
    overall_max: date | None = None
    totals = Counter()
    for year, events in sorted(by_year.items()):
        counts: Counter[str] = Counter()
        months: set[int] = set()
        min_ex: date | None = None
        max_ex: date | None = None
        for event in events.values():
            subject = str(event.get("subject") or "")
            category, _ = _event_classification(subject)
            counts[category] += 1
            totals[category] += 1
            if not str(event.get("isin") or "").strip():
                counts["missing_isin"] += 1
            try:
                ex_date = datetime.strptime(
                    str(event.get("exDate") or ""), "%d-%b-%Y"
                ).date()
            except ValueError:
                counts["unparsed_ex_date"] += 1
                continue
            months.add(ex_date.month)
            min_ex = ex_date if min_ex is None else min(min_ex, ex_date)
            max_ex = ex_date if max_ex is None else max(max_ex, ex_date)
            overall_min = ex_date if overall_min is None else min(overall_min, ex_date)
            overall_max = ex_date if overall_max is None else max(overall_max, ex_date)
        resolved[year] = {
            "unique_events": len(events),
            "min_ex_date": str(min_ex) if min_ex else None,
            "max_ex_date": str(max_ex) if max_ex else None,
            "months_present": len(months),
            "categories": dict(sorted(counts.items())),
        }
    return {
        "source": "corporate-actions/source=nse + optional legacy cache",
        "files": files,
        "invalid_files": invalid_files,
        "total_snapshot_rows": total_rows,
        "unique_events": sum(row["unique_events"] for row in resolved.values()),
        "min_ex_date": str(overall_min) if overall_min else None,
        "max_ex_date": str(overall_max) if overall_max else None,
        "categories": dict(sorted(totals.items())),
        "by_year": resolved,
        "point_in_time_note": (
            "Snapshot receipts are retrospective annual pulls; no publication "
            "or contemporaneous capture history is retained."
        ),
    }


def _validate_roster_payload(  # noqa: C901 - explicit roster schema and identity checks
    raw: bytes,
    *,
    context: str,
    min_rows: int | None = None,
    max_rows: int | None = None,
) -> list[dict[str, str]]:
    try:
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    except (UnicodeDecodeError, csv.Error):
        raise AuditError(f"{context} decode invalid") from None
    if not {
        "Company Name",
        "Industry",
        "Symbol",
        "Series",
        "ISIN Code",
    }.issubset(rows[0] if rows else {}):
        raise AuditError(f"{context} schema invalid")
    if (min_rows is not None and len(rows) < min_rows) or (
        max_rows is not None and len(rows) > max_rows
    ):
        raise AuditError(f"{context} roster size invalid")
    symbols: set[str] = set()
    isins: set[str] = set()
    for row in rows:
        symbol = str(row.get("Symbol") or "").strip()
        isin = str(row.get("ISIN Code") or "").strip()
        series = str(row.get("Series") or "").strip()
        if (
            not str(row.get("Company Name") or "").strip()
            or not str(row.get("Industry") or "").strip()
            or _SYMBOL.fullmatch(symbol) is None
            or _ISIN.fullmatch(isin) is None
            or series not in {"EQ", "BE", "RR"}
        ):
            raise AuditError(f"{context} member invalid")
        if symbol in symbols or isin in isins:
            raise AuditError(f"{context} member duplicate")
        symbols.add(symbol)
        isins.add(isin)
    return rows


def _audit_recovered_roster_csv(  # noqa: C901 - explicit recovered roster checks
    path: Path,
) -> tuple[str, int, str]:
    digest = path.stem
    body = path.read_bytes()
    if hashlib.sha256(body).hexdigest() != digest:
        raise AuditError("recovered roster CSV digest mismatch")
    try:
        rows = list(csv.DictReader(io.StringIO(body.decode("utf-8-sig"))))
    except (UnicodeDecodeError, csv.Error):
        raise AuditError("recovered roster CSV header invalid") from None
    if not rows:
        raise AuditError("recovered roster CSV empty")
    required = {
        "Date",
        "Index Name",
        "Symbol",
        "Security Name",
        "Industry",
        "Close Price",
        "Index MCap(Rs. Crores)",
        "Weightage(%)",
    }
    if not required.issubset(rows[0]):
        raise AuditError("recovered roster CSV header invalid")
    if not 495 <= len(rows) <= 510:
        raise AuditError("recovered roster CSV roster size invalid")
    days: set[date] = set()
    symbols: set[str] = set()
    for row in rows:
        try:
            day = datetime.strptime(str(row["Date"]), "%d-%m-%Y").date()
        except ValueError:
            raise AuditError("recovered roster CSV date invalid") from None
        symbol = str(row["Symbol"]).strip()
        if (
            _SYMBOL.fullmatch(symbol) is None
            or not str(row["Security Name"]).strip()
            or not str(row["Industry"]).strip()
            or str(row["Index Name"]).strip().upper() not in {"CNX 500", "NIFTY 500"}
            or _parse_positive_decimal(row["Close Price"]) is None
            or _parse_positive_decimal(row["Index MCap(Rs. Crores)"]) is None
            or _parse_positive_decimal(row["Weightage(%)"]) is None
        ):
            raise AuditError("recovered roster CSV row invalid")
        if symbol in symbols:
            raise AuditError("recovered roster CSV member duplicate")
        symbols.add(symbol)
        days.add(day)
    if len(days) != 1:
        raise AuditError("recovered roster CSV month ambiguous")
    report_date = next(iter(days))
    return report_date.isoformat()[:7], len(symbols), report_date.isoformat()


def _audit_web_capture(  # noqa: C901 - explicit hash and roster validation
    archive_dir: Path, path: Path, record: dict[str, Any]
) -> tuple[int, str]:
    body_digest = record.get("body_sha256")
    if not _is_hex_digest(body_digest):
        raise AuditError("web archive capture digest missing")
    captured = _parse_aware_datetime(record.get("captured_at"))
    if captured is None:
        raise AuditError("web archive capture time invalid")
    memento_raw = record.get("memento_datetime")
    if not isinstance(memento_raw, str):
        raise AuditError("web archive capture time mismatch")
    try:
        memento = parsedate_to_datetime(memento_raw)
    except (TypeError, ValueError):
        raise AuditError("web archive capture time mismatch") from None
    if memento is None or memento != captured:
        raise AuditError("web archive capture time mismatch")
    original = record.get("original")
    if not isinstance(original, str):
        raise AuditError("web archive capture source invalid")
    try:
        parsed_original = urlsplit(original)
    except ValueError:
        raise AuditError("web archive capture source invalid") from None
    if (
        parsed_original.scheme not in {"http", "https"}
        or f"{parsed_original.netloc}{parsed_original.path}"
        not in _ARCHIVED_CONSTITUENT_URLS
    ):
        raise AuditError("web archive capture source invalid")
    cdx_digest = record.get("cdx_sha1_base32")
    if (
        not isinstance(cdx_digest, str)
        or re.fullmatch(r"[A-Z2-7]{32}", cdx_digest) is None
    ):
        raise AuditError("web archive capture CDX invalid")
    raw_name = record.get("raw_filename")
    if raw_name is not None and (
        not isinstance(raw_name, str) or not raw_name or Path(raw_name).name != raw_name
    ):
        raise AuditError("web archive capture raw file invalid")
    candidates = (
        [archive_dir / raw_name]
        if isinstance(raw_name, str) and raw_name
        else [
            archive_dir / f"{body_digest}{suffix}" for suffix in (".raw", ".csv", ".gz")
        ]
    )
    raw_path = next(
        (candidate for candidate in candidates if candidate.is_file()), None
    )
    if raw_path is None or raw_path.is_symlink():
        raise AuditError("web archive capture raw file missing")
    raw = raw_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != body_digest:
        raise AuditError("web archive capture digest mismatch")
    if (
        base64.b32encode(hashlib.sha1(raw, usedforsecurity=False).digest()).decode()
        != cdx_digest
    ):
        raise AuditError("web archive capture CDX mismatch")
    stamp = captured.astimezone(UTC).strftime("%Y%m%d%H%M%S")
    if path.name != f"{stamp}-{body_digest}.json":
        raise AuditError("web archive capture filename invalid")
    body = raw
    if raw[:2] == b"\x1f\x8b":
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as archive:
                body = archive.read(_ARCHIVE_ROW_LIMIT + 1)
        except (OSError, EOFError):
            raise AuditError("web archive capture gzip invalid") from None
    if len(body) > _ARCHIVE_ROW_LIMIT:
        raise AuditError("web archive capture gzip invalid")
    rows = _validate_roster_payload(
        body,
        context="web archive capture",
        min_rows=495,
        max_rows=510,
    )
    official_count = record.get("official_constituents")
    if type(official_count) is not int or official_count != len(rows):
        raise AuditError("web archive capture constituent count mismatch")
    return len(rows), captured.isoformat()


def _validate_monthly_receipt_envelope(
    payload: dict[str, Any], expected_month: str, context: str
) -> str:
    if payload.get("month") != expected_month:
        raise AuditError(f"{context} month mismatch")
    status = payload.get("status")
    if status not in _MONTHLY_STATUSES:
        raise AuditError(f"{context} status invalid")
    source = payload.get("source")
    if not isinstance(source, str) or not source.startswith(
        "https://www.niftyindices.com/"
    ):
        raise AuditError(f"{context} source invalid")
    if _parse_aware_datetime(payload.get("retrieved_at")) is None:
        raise AuditError(f"{context} time invalid")
    http_status = payload.get("http_status")
    if type(http_status) is not int or not 100 <= http_status <= 599:
        raise AuditError(f"{context} status invalid")
    return status


def _validate_monthly_roster_receipt(
    payload: dict[str, Any], expected_month: str
) -> tuple[str, int]:
    if (
        _validate_monthly_receipt_envelope(
            payload, expected_month, "monthly roster receipt"
        )
        != "full_dated_report"
    ):
        raise AuditError("monthly roster receipt status invalid")
    try:
        report_date = date.fromisoformat(str(payload.get("report_as_of")))
    except ValueError:
        raise AuditError("monthly roster receipt date invalid") from None
    if report_date.isoformat()[:7] != expected_month:
        raise AuditError("monthly roster receipt date mismatch")
    symbols = payload.get("symbols")
    if not isinstance(symbols, list) or not 495 <= len(symbols) <= 510:
        raise AuditError("monthly roster receipt symbols invalid")
    if len(set(symbols)) != len(symbols) or any(
        not isinstance(symbol, str) or _SYMBOL.fullmatch(symbol) is None
        for symbol in symbols
    ):
        raise AuditError("monthly roster receipt symbols invalid")
    digest = payload.get("pdf_sha256")
    if not isinstance(digest, str) or _HASH.fullmatch(digest) is None:
        raise AuditError("monthly roster receipt PDF invalid")
    return digest, len(symbols)


def _validate_wrapped_roster_pdf(
    pdf_bytes: bytes, expected_month: str
) -> tuple[str, int]:
    parser = shutil.which("pdftotext")
    if parser is None:
        raise AuditError("wrapped roster PDF parser unavailable")
    try:
        from portfolio_research import (  # noqa: PLC0415 - lazy reuse of canonical parser
            parse_monthly_membership_pdf,
            verify_pdf_membership_columns,
        )

        year, month = map(int, expected_month.split("-"))
        layout = subprocess.run(  # noqa: S603 - fixed system parser arguments
            [parser, "-layout", "-", "-"],
            input=pdf_bytes,
            capture_output=True,
            check=True,
            timeout=20,
        ).stdout.decode()
        as_of, symbols, weight = parse_monthly_membership_pdf(layout, year, month)
        columns = subprocess.run(  # noqa: S603 - fixed system parser arguments
            [parser, "-bbox", "-", "-"],
            input=pdf_bytes,
            capture_output=True,
            check=True,
            timeout=20,
        ).stdout
        column_symbols, weights = verify_pdf_membership_columns(columns)
    except (
        ImportError,
        OSError,
        KeyError,
        TypeError,
        ValueError,
        subprocess.SubprocessError,
    ):
        raise AuditError("wrapped roster PDF invalid") from None
    if (
        len(column_symbols) != len(set(column_symbols))
        or sorted(column_symbols) != symbols
        or len(weights) != len(symbols)
        or not math.isclose(float(sum(weights)), weight, abs_tol=1e-8)
    ):
        raise AuditError("wrapped roster PDF invalid")
    return as_of.isoformat(), len(symbols)


def _audit_membership_notices_file(path: Path) -> dict[str, Any]:
    try:
        with path.open(newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames is None or not {
                "index",
                "published",
                "effective",
                "state_change",
                "symbol",
                "source",
            }.issubset(reader.fieldnames):
                raise AuditError("membership notices header invalid")
            rows = list(reader)
    except (OSError, csv.Error):
        raise AuditError("membership notices unreadable") from None
    if not rows:
        raise AuditError("membership notices empty")
    events: dict[str, dict[tuple[str, date, str], tuple[date, str, str]]] = defaultdict(
        dict
    )
    parsed_rows: list[tuple[str, date, date, str, str]] = []
    for row in rows:
        label = row.get("index")
        symbol = row.get("symbol")
        change = row.get("state_change")
        source = row.get("source")
        try:
            published = date.fromisoformat(str(row["published"]))
            effective = date.fromisoformat(str(row["effective"]))
        except ValueError:
            raise AuditError("membership notice date invalid") from None
        if (
            label not in {"nifty200", "nifty500"}
            or not isinstance(symbol, str)
            or _NOTICE_SYMBOL.fullmatch(symbol) is None
            or published >= effective
            or change not in {"add", "remove", "cancel_add", "cancel_remove"}
            or not isinstance(source, str)
            or _NOTICE_SOURCE.fullmatch(source) is None
        ):
            raise AuditError("membership notice invalid")
        key = (symbol, effective, change.removeprefix("cancel_"))
        previous = events[label].get(key)
        if previous is None or previous[0] < published:
            events[label][key] = (published, change, source)
        elif previous[0] == published and previous[1] != change:
            raise AuditError("membership notice ambiguous revision")
        parsed_rows.append((label, published, effective, change, source))
    return {
        "rows": len(parsed_rows),
        "by_index": dict(sorted(Counter(row[0] for row in parsed_rows).items())),
        "by_state": dict(sorted(Counter(row[3] for row in parsed_rows).items())),
        "distinct_symbols": len({row["symbol"] for row in rows}),
        "source_documents": len({row[4] for row in parsed_rows}),
        "published_min": min(row[1] for row in parsed_rows).isoformat(),
        "published_max": max(row[1] for row in parsed_rows).isoformat(),
        "effective_min": min(row[2] for row in parsed_rows).isoformat(),
        "effective_max": max(row[2] for row in parsed_rows).isoformat(),
    }


def _audit_daily_membership_file(path: Path) -> dict[str, Any]:  # noqa: C901 - explicit row validation
    try:
        with path.open(newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames is None or not {
                "universe",
                "session",
                "admitted_members",
                "priced_members",
                "added_to_baseline",
                "removed_from_baseline",
                "positive_evidence",
                "negative_evidence",
                "known_member_not_admitted",
                "retained_default_without_evidence",
                "official_snapshot",
            }.issubset(reader.fieldnames):
                raise AuditError("membership daily coverage header invalid")
            rows = list(reader)
    except (OSError, csv.Error):
        raise AuditError("membership daily coverage unreadable") from None
    if not rows:
        raise AuditError("membership daily coverage empty")
    seen: set[tuple[str, date]] = set()
    sessions: dict[str, set[date]] = defaultdict(set)
    parsed: list[dict[str, Any]] = []
    for row in rows:
        universe = row.get("universe")
        if universe not in {"nifty200", "nifty500"}:
            raise AuditError("membership daily coverage row invalid")
        try:
            session = date.fromisoformat(str(row["session"]))
        except ValueError:
            raise AuditError("membership daily coverage row invalid") from None
        if (universe, session) in seen:
            raise AuditError("membership daily coverage duplicate")
        seen.add((universe, session))
        sessions[universe].add(session)
        values: dict[str, int] = {}
        for key in (
            "admitted_members",
            "priced_members",
            "added_to_baseline",
            "removed_from_baseline",
            "positive_evidence",
            "negative_evidence",
            "known_member_not_admitted",
            "retained_default_without_evidence",
        ):
            raw = row.get(key)
            if not isinstance(raw, str) or raw != raw.strip() or not raw.isdigit():
                raise AuditError("membership daily coverage row invalid")
            values[key] = int(raw)
        official = row.get("official_snapshot")
        if official not in {"True", "False"}:
            raise AuditError("membership daily coverage row invalid")
        if (
            values["priced_members"] > values["admitted_members"]
            or values["retained_default_without_evidence"] > values["admitted_members"]
            or values["added_to_baseline"] > values["admitted_members"]
        ):
            raise AuditError("membership daily coverage row invalid")
        parsed.append(
            {
                "universe": universe,
                "session": session,
                "official_snapshot": official == "True",
                **values,
            }
        )
    if (
        set(sessions) != {"nifty200", "nifty500"}
        or sessions["nifty200"] != sessions["nifty500"]
    ):
        raise AuditError("membership daily coverage sessions invalid")
    output: dict[str, Any] = {}
    for universe in sorted(sessions):
        subset = [row for row in parsed if row["universe"] == universe]
        output[universe] = {
            "sessions": len(subset),
            "min_date": min(row["session"] for row in subset).isoformat(),
            "max_date": max(row["session"] for row in subset).isoformat(),
            "official_snapshot_sessions": sum(
                row["official_snapshot"] for row in subset
            ),
            "positive_evidence_sum": sum(row["positive_evidence"] for row in subset),
            "negative_evidence_sum": sum(row["negative_evidence"] for row in subset),
            "retained_default_without_evidence_sum": sum(
                row["retained_default_without_evidence"] for row in subset
            ),
            "mean_admitted_members": round(
                sum(row["admitted_members"] for row in subset) / len(subset),
                2,
            ),
            "mean_priced_members": round(
                sum(row["priced_members"] for row in subset) / len(subset),
                2,
            ),
        }
    return output


def _audit_universe_snapshots(  # noqa: C901 - several snapshot families
    root: Path, research_dir: Path
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    monthly = root / "universe_snapshots" / "official-nifty500-monthly"
    statuses_by_year: dict[str, Counter[str]] = defaultdict(Counter)
    dated_months: set[str] = set()
    monthly_evidence: dict[str, dict[str, Any]] = {}
    pdf_digests: set[str] = set()
    symbol_counts: dict[str, int] = {}
    wrapped_pdf_months: set[str] = set()
    recovered_csv_months: set[str] = set()

    def add_monthly_evidence(
        month: str,
        report_as_of: str,
        count: int,
        digest: str | None,
        source_kind: str,
    ) -> None:
        if month in monthly_evidence:
            raise AuditError("monthly roster month duplicate")
        monthly_evidence[month] = {
            "report_as_of": report_as_of,
            "count": count,
            "pdf_sha256": digest,
            "source_kind": source_kind,
        }
        dated_months.add(month)
        symbol_counts[month] = count

    def inspect_pdf_evidence(digest: object, month: str) -> bytes:
        if not isinstance(digest, str) or _HASH.fullmatch(digest) is None:
            raise AuditError("monthly roster PDF invalid")
        pdf_path = monthly / f"{digest}.pdf"
        if not pdf_path.is_file() or pdf_path.is_symlink():
            raise AuditError("monthly roster PDF missing")
        pdf_bytes = pdf_path.read_bytes()
        if hashlib.sha256(pdf_bytes).hexdigest() != digest:
            raise AuditError("monthly roster PDF digest mismatch")
        return pdf_bytes

    if monthly.exists():
        for path in sorted(monthly.glob("????-??.json")):
            if path.is_symlink():
                raise AuditError("monthly roster receipt invalid")
            try:
                payload = json.loads(path.read_text())
            except (OSError, ValueError):
                raise AuditError("monthly roster receipt unreadable") from None
            if not isinstance(payload, dict):
                raise AuditError("monthly roster receipt invalid")
            status = _validate_monthly_receipt_envelope(
                payload, path.stem, "monthly roster receipt"
            )
            statuses_by_year[path.stem[:4]][status] += 1
            if status == "full_dated_report":
                digest, count = _validate_monthly_roster_receipt(payload, path.stem)
                pending_monthly = digest
                pdf_digests.add(pending_monthly)
                report_as_of = date.fromisoformat(
                    str(payload["report_as_of"])
                ).isoformat()
                add_monthly_evidence(
                    path.stem, report_as_of, count, pending_monthly, "full_json"
                )
            else:
                if "pdf_sha256" in payload:
                    digest = payload["pdf_sha256"]
                    pdf_bytes = inspect_pdf_evidence(digest, path.stem)
                    pdf_digests.add(str(digest))
                    report_as_of, count = _validate_wrapped_roster_pdf(
                        pdf_bytes, path.stem
                    )
                    if (
                        payload.get("report_as_of") is not None
                        and payload.get("report_as_of") != report_as_of
                    ):
                        raise AuditError("wrapped roster PDF date mismatch")
                    add_monthly_evidence(
                        path.stem,
                        report_as_of,
                        count,
                        str(digest),
                        "wrapped_pdf",
                    )
                    wrapped_pdf_months.add(path.stem)
                elif status == "invalid_report" and (
                    not isinstance(payload.get("error"), str)
                    or not payload["error"].strip()
                ):
                    raise AuditError("monthly roster receipt invalid")
        nested = monthly / "2014-02.nested-member-v1.json"
        if nested.exists():
            if nested.is_symlink():
                raise AuditError("nested roster receipt invalid")
            try:
                payload = json.loads(nested.read_text())
            except (OSError, ValueError):
                raise AuditError("nested roster receipt unreadable") from None
            if not isinstance(payload, dict):
                raise AuditError("nested roster receipt invalid")
            status = _validate_monthly_receipt_envelope(
                payload, "2014-02", "nested roster receipt"
            )
            if status == "full_dated_report":
                digest, count = _validate_monthly_roster_receipt(payload, "2014-02")
                pdf_digests.add(digest)
                report_as_of = date.fromisoformat(
                    str(payload["report_as_of"])
                ).isoformat()
                add_monthly_evidence(
                    "2014-02", report_as_of, count, digest, "nested_pdf"
                )
            elif "pdf_sha256" in payload:
                digest = payload["pdf_sha256"]
                pdf_bytes = inspect_pdf_evidence(digest, "2014-02")
                pdf_digests.add(str(digest))
                report_as_of, count = _validate_wrapped_roster_pdf(pdf_bytes, "2014-02")
                add_monthly_evidence(
                    "2014-02", report_as_of, count, str(digest), "wrapped_pdf"
                )
                wrapped_pdf_months.add("2014-02")
            elif status == "invalid_report" and (
                not isinstance(payload.get("error"), str)
                or not payload["error"].strip()
            ):
                raise AuditError("nested roster receipt invalid")
        for path in sorted(monthly.glob("*.csv")):
            if re.fullmatch(r"[0-9a-f]{64}\.csv", path.name):
                if path.is_symlink():
                    raise AuditError("recovered roster CSV invalid")
                month, count, report_as_of = _audit_recovered_roster_csv(path)
                add_monthly_evidence(month, report_as_of, count, None, "recovered_csv")
                recovered_csv_months.add(month)
        for digest in pdf_digests:
            pdf_path = monthly / f"{digest}.pdf"
            if not pdf_path.is_file() or pdf_path.is_symlink():
                raise AuditError("monthly roster PDF missing")
            if hashlib.sha256(pdf_path.read_bytes()).hexdigest() != digest:
                raise AuditError("monthly roster PDF digest mismatch")
        pdfs = {p.name[: -len(".pdf")] for p in monthly.glob("*.pdf")}
    else:
        pdfs = set()
    expected_months = _month_sequence("2013-04", "2026-11")
    missing_months = [month for month in expected_months if month not in dated_months]
    by_year: dict[str, dict[str, Any]] = {}
    for year in range(2013, 2027):
        expected = sum(1 for month in expected_months if month.startswith(f"{year}-"))
        present = sum(1 for month in dated_months if month.startswith(f"{year}-"))
        by_year[str(year)] = {
            "expected_months_in_audit_window": expected,
            "dated_roster_months_present": present,
            "missing_months": expected - present,
        }
    archive_dir = root / "universe_snapshots" / "official-nifty500-archive"
    captures: list[dict[str, Any]] = []
    if archive_dir.exists():
        for path in sorted(archive_dir.glob("*.json")):
            if path.is_symlink():
                raise AuditError("web archive capture receipt invalid")
            try:
                record = json.loads(path.read_text())
            except (OSError, ValueError):
                raise AuditError("web archive capture receipt unreadable") from None
            if path.name == "archive-probe.json" and isinstance(record, dict):
                continue
            if not isinstance(record, dict) or "captured_at" not in record:
                raise AuditError("web archive capture receipt invalid")
            row_count, captured_at = _audit_web_capture(archive_dir, path, record)
            captures.append(
                {
                    "captured_at": captured_at,
                    "official_constituents": record.get("official_constituents"),
                    "parsed_rows": row_count,
                }
            )
    same_session_dir = root / "universe_snapshots" / "same-session-nifty500"
    same_sessions: list[str] = []
    same_members: set[int] = set()
    if same_session_dir.exists():
        for path in sorted(same_session_dir.glob("*.json")):
            if path.is_symlink() or _is_hex_digest(path.stem) is False:
                raise AuditError("same-session snapshot filename invalid")
            try:
                raw_file = path.read_bytes()
                payload = json.loads(raw_file)
            except (OSError, ValueError):
                raise AuditError("same-session snapshot unreadable") from None
            if not isinstance(payload, dict):
                raise AuditError("same-session snapshot invalid")
            if hashlib.sha256(raw_file).hexdigest() != path.stem:
                raise AuditError("same-session snapshot digest mismatch")
            try:
                raw = base64.b64decode(
                    payload["nifty500_source_csv_base64"], validate=True
                )
            except (KeyError, TypeError, ValueError):
                raise AuditError("same-session snapshot unreadable") from None
            if hashlib.sha256(raw).hexdigest() != payload.get("nifty500_source_sha256"):
                raise AuditError("same-session snapshot digest mismatch")
            retrieved = _parse_aware_datetime(payload.get("retrieved_at"))
            session_text = payload.get("session")
            try:
                session_day = date.fromisoformat(str(session_text))
            except ValueError:
                raise AuditError("same-session snapshot invalid") from None
            if (
                payload.get("schema") != "same-session-nifty500-source@v1"
                or payload.get("nifty500_source_url") != NIFTY500_URL
                or retrieved is None
                or retrieved.astimezone(_IST).date() != session_day
            ):
                raise AuditError("same-session snapshot invalid")
            try:
                nifty500_rows(raw)
            except (KeyError, TypeError, ValueError):
                raise AuditError("same-session snapshot roster invalid") from None
            rows = _validate_roster_payload(
                raw,
                context="same-session snapshot",
                min_rows=495,
                max_rows=510,
            )
            same_sessions.append(session_day.isoformat())
            same_members.add(len(rows))
    pit_dir = root / "universe_snapshots" / "point-in-time"
    pit_rows: list[dict[str, Any]] = []
    if pit_dir.exists():
        for path in sorted(pit_dir.glob("*.json")):
            if path.is_symlink():
                raise AuditError("point-in-time snapshot invalid")
            try:
                payload = json.loads(path.read_text())
                snapshot = _parse_membership_snapshot(path)
            except (OSError, ValueError, TypeError):
                raise AuditError("point-in-time snapshot invalid") from None
            if not isinstance(payload, dict):
                raise AuditError("point-in-time snapshot invalid")
            if snapshot.effective_from > snapshot.effective_to:
                raise AuditError("point-in-time snapshot invalid")
            if path.stem != snapshot.effective_from.isoformat():
                raise AuditError("point-in-time snapshot invalid")
            source_url = payload.get("source_url")
            if not isinstance(source_url, str):
                raise AuditError("point-in-time snapshot invalid")
            parsed_url = urlsplit(source_url)
            if parsed_url.scheme != "https" or not parsed_url.hostname:
                raise AuditError("point-in-time snapshot invalid")
            pit_rows.append(
                {
                    "date": path.stem,
                    "effective_from": snapshot.effective_from.isoformat(),
                    "effective_to": snapshot.effective_to.isoformat(),
                    "members": len(snapshot.members),
                    "evidence_quality": snapshot.evidence_quality,
                    "source_host": parsed_url.hostname,
                }
            )
    current: dict[str, Any] = {}
    if (root / "universe_snapshots" / "nifty-universe-v3.json").exists():
        try:
            read_historic_nifty_universe(root)
        except (OSError, TypeError, ValueError):
            raise AuditError("current snapshot invalid") from None
    if (root / "universe_snapshots" / "nifty500-current.json").exists():
        try:
            read_nifty500(root)
        except (OSError, TypeError, ValueError):
            raise AuditError("current snapshot invalid") from None
    for name, label in (
        ("nifty-universe-v3.json", "nifty200"),
        ("nifty-universe-v3.json", "nifty100"),
        ("nifty-universe-v3.json", "nifty50"),
        ("nifty-universe-v3.json", "niftynext50"),
        ("nifty500-current.json", "nifty500"),
    ):
        path = root / "universe_snapshots" / name
        if not path.exists():
            continue
        if path.is_symlink():
            raise AuditError("current snapshot invalid")
        try:
            payload = json.loads(path.read_text())
            if not isinstance(payload, dict):
                raise ValueError
            raw = base64.b64decode(payload[label + "_source_csv_base64"], validate=True)
        except (OSError, ValueError, KeyError):
            raise AuditError("current snapshot unreadable") from None
        digest = hashlib.sha256(raw).hexdigest()
        if digest != payload.get(label + "_source_sha256"):
            raise AuditError("current snapshot digest mismatch")
        rows = _validate_roster_payload(raw, context="current snapshot")
        current[f"{name}:{label}"] = {
            "rows": len(rows),
            "unique_symbols": len({r.get("Symbol") for r in rows}),
            "unique_isins": len({r.get("ISIN Code") for r in rows}),
            "nonempty_industry": sum(
                bool(str(r.get("Industry") or "").strip()) for r in rows
            ),
            "distinct_industry_labels": len(
                {str(r.get("Industry") or "").strip() for r in rows}
            ),
            "digest_matches": True,
            "retrieved_at": payload.get("retrieved_at"),
            "window_start": payload.get("window_start"),
            "window_end": payload.get("window_end"),
            "session": payload.get("session"),
        }
    notices_path = research_dir / "historical_membership_notices.csv"
    notices: dict[str, Any] = {}
    if notices_path.exists():
        notices = _audit_membership_notices_file(notices_path)
    daily_path = research_dir / "membership_daily_coverage.csv"
    daily: dict[str, Any] = {}
    if daily_path.exists():
        daily = _audit_daily_membership_file(daily_path)
    output = {
        "nifty500_monthly_archive": {
            "json_files": sum(
                sum(counter.values()) for counter in statuses_by_year.values()
            ),
            "statuses_by_year": {
                year: dict(sorted(counter.items()))
                for year, counter in sorted(statuses_by_year.items())
            },
            "dated_roster_months_present": len(dated_months),
            "expected_months": len(expected_months),
            "missing_months": len(missing_months),
            "present_month_ranges": _month_ranges(sorted(dated_months)),
            "missing_month_ranges": _month_ranges(missing_months),
            "wrapped_pdf_roster_months": sorted(wrapped_pdf_months),
            "recovered_csv_roster_months": sorted(recovered_csv_months),
            "by_year": by_year,
            "pdf_files": len(pdfs),
            "mapped_pdf_digests": len(pdf_digests),
            "unmatched_pdf_digests": sorted(pdf_digests - pdfs)[:10],
            "unreferenced_pdf_files": sorted(pdfs - pdf_digests)[:10],
            "roster_symbol_counts": dict(
                sorted(Counter(symbol_counts.values()).items())
            ),
        },
        "nifty500_web_archive_captures": {
            "captures": len(captures),
            "min_date": min((c["captured_at"][:10] for c in captures), default=None),
            "max_date": max((c["captured_at"][:10] for c in captures), default=None),
            "parsed_row_counts": dict(
                sorted(
                    Counter(
                        c["parsed_rows"]
                        for c in captures
                        if c["parsed_rows"] is not None
                    ).items()
                )
            ),
            "captures_list": captures,
        },
        "same_session_nifty500": {
            "snapshots": len(same_sessions),
            "sessions": sorted(same_sessions),
            "member_counts": sorted(same_members),
        },
        "nifty200_point_in_time": {
            "snapshots": len(pit_rows),
            "min_date": min((row["date"] for row in pit_rows), default=None),
            "max_date": max((row["date"] for row in pit_rows), default=None),
            "evidence_quality": dict(
                sorted(Counter(str(r["evidence_quality"]) for r in pit_rows).items())
            ),
            "source_hosts": dict(
                sorted(Counter(str(r["source_host"]) for r in pit_rows).items())
            ),
            "member_counts": dict(
                sorted(Counter(r["members"] for r in pit_rows).items())
            ),
            "rows": pit_rows,
        },
        "current_snapshots": current,
        "historical_membership_notices": notices,
        "membership_daily_coverage": daily,
    }
    return output, monthly_evidence


def _month_ranges(months: list[str]) -> list[list[str]]:
    if not months:
        return []
    ranges: list[list[str]] = []
    start = prev = months[0]
    for month in months[1:]:
        year, mon = map(int, prev.split("-"))
        mon += 1
        if mon == 13:
            year, mon = year + 1, 1
        expected = f"{year:04d}-{mon:02d}"
        if month != expected:
            ranges.append([start, prev])
            start = month
        prev = month
    ranges.append([start, prev])
    return ranges


def _parse_index_rows(  # noqa: C901 - explicit benchmark row validation
    raw_response: str, kind: str
) -> tuple[list[date], int]:
    try:
        payload = json.loads(raw_response)
    except ValueError:
        return [], 1
    data = payload.get("data", []) if isinstance(payload, dict) else payload
    if not isinstance(data, list):
        return [], 1
    dates: list[date] = []
    bad = 0
    for row in data:
        if not isinstance(row, dict):
            bad += 1
            continue
        if kind == "tri":
            if str(row.get("Index Name", "")).strip().upper() != "NIFTY 500":
                bad += 1
                continue
            try:
                level = float(str(row.get("TotalReturnsIndex")).strip())
            except (TypeError, ValueError):
                bad += 1
                continue
            if not math.isfinite(level) or level <= 0:
                bad += 1
                continue
            try:
                dates.append(datetime.strptime(str(row.get("Date")), "%d %b %Y").date())
            except ValueError:
                bad += 1
        else:
            if str(row.get("EOD_INDEX_NAME", "")).strip().upper() not in {
                "NIFTY 500",
                "CNX 500",
                "S&P CNX 500",
            }:
                bad += 1
                continue
            try:
                level = float(str(row.get("EOD_CLOSE_INDEX_VAL")).strip())
            except (TypeError, ValueError):
                bad += 1
                continue
            if not math.isfinite(level) or level <= 0:
                bad += 1
                continue
            try:
                dates.append(
                    datetime.strptime(str(row.get("EOD_TIMESTAMP")), "%d-%b-%Y").date()
                )
            except ValueError:
                bad += 1
    return dates, bad


def _validated_index_rows(
    entry: object, kind: str, context: str
) -> tuple[list[date], str]:
    if not isinstance(entry, dict):
        raise AuditError(f"{context} entry invalid")
    raw = entry.get("raw_response")
    if not isinstance(raw, str) or not raw:
        raise AuditError(f"{context} raw response missing")
    if hashlib.sha256(raw.encode()).hexdigest() != entry.get("sha256"):
        raise AuditError(f"{context} digest mismatch")
    kind_use = (
        "tri"
        if kind == "tri" or (kind == "price_or_tri" and "TotalReturnsIndex" in raw)
        else "price"
    )
    parsed, misses = _parse_index_rows(raw, kind_use)
    if misses or not parsed:
        raise AuditError(f"{context} parse invalid")
    row_count = entry.get("row_count")
    if type(row_count) is not int or row_count != len(parsed):
        raise AuditError(f"{context} row count mismatch")
    return parsed, kind_use


def _audit_index_benchmarks(  # noqa: C901 - bounded receipt validation
    root: Path, official_index_dir: Path | None
) -> dict[str, Any]:
    verified: dict[str, Any] = {}
    warmup_dates: set[date] = set()
    for label, filename in (
        ("2011_h2", "nifty500-index-price-2011-h2-verified.json"),
        ("2012_2014", "nifty500-index-price-2012-2014-verified.json"),
    ):
        path = root / "backfill" / filename
        if not path.exists():
            verified[label] = {"present": False}
            continue
        try:
            payload = json.loads(path.read_text())
        except (OSError, ValueError):
            raise AuditError("verified index receipt unreadable") from None
        if not isinstance(payload, dict):
            raise AuditError("verified index receipt invalid")
        if payload.get("schema") != "official-nifty500-price-warmup@v1":
            raise AuditError("verified index receipt schema mismatch")
        responses = payload.get("responses")
        if not isinstance(responses, list) or not responses:
            raise AuditError("verified index receipt responses missing")
        dates: list[date] = []
        for response in responses:
            if not isinstance(response, dict):
                raise AuditError("verified index receipt entry invalid")
            url = str(response.get("url", ""))
            if not url.startswith(
                "https://www.nseindia.com/api/historicalOr/indicesHistory?"
            ):
                raise AuditError("verified index receipt url mismatch")
            try:
                start = date.fromisoformat(str(response.get("start")))
                end = date.fromisoformat(str(response.get("end")))
            except ValueError:
                raise AuditError("verified index receipt window invalid") from None
            expected_query = {
                "indexType": ["NIFTY 500"],
                "from": [start.strftime("%d-%m-%Y")],
                "to": [end.strftime("%d-%m-%Y")],
            }
            if start > end or parse_qs(urlsplit(url).query) != expected_query:
                raise AuditError("verified index receipt url mismatch")
            parsed, _kind = _validated_index_rows(
                response, "price", "verified index receipt"
            )
            for day in parsed:
                if not start <= day <= end:
                    raise AuditError("verified index receipt date out of range")
                if day in warmup_dates:
                    raise AuditError("verified index duplicate date")
                warmup_dates.add(day)
            dates.extend(parsed)
        unique = sorted(set(dates))
        verified[label] = {
            "present": True,
            "schema": payload.get("schema"),
            "responses": len(responses),
            "rows": len(dates),
            "unique_dates": len(unique),
            "min_date": str(unique[0]) if unique else None,
            "max_date": str(unique[-1]) if unique else None,
            "by_year": dict(sorted(Counter(str(day.year) for day in unique).items())),
            "digest_mismatches": 0,
            "row_count_mismatches": 0,
            "parse_errors": 0,
        }
    official: dict[str, Any] = {}
    price_dates: set[date] = set()
    if official_index_dir is not None:
        for label, filename, kind in (
            ("price_2015_2026", "official_nifty500_price.json", "price"),
            ("tri_2015_2026", "official_nifty500_tri.json", "tri"),
            (
                "special_session",
                "official_nifty500_special_session.json",
                "price_or_tri",
            ),
        ):
            path = official_index_dir / filename
            if not path.exists():
                raise AuditError("official index receipt missing")
            try:
                payload = json.loads(path.read_text())
            except (OSError, ValueError):
                raise AuditError("official index receipt unreadable") from None
            if label == "special_session":
                if not isinstance(payload, dict):
                    raise AuditError("special session receipt invalid")
                raw = payload.get("raw_response")
                if not isinstance(raw, str) or not raw:
                    raise AuditError("special session response missing")
                if hashlib.sha256(raw.encode()).hexdigest() != payload.get("sha256"):
                    raise AuditError("special session digest mismatch")
                if payload.get("url") != _SPECIAL_SESSION_URL:
                    raise AuditError("special session url mismatch")
                rows = [
                    row
                    for row in csv.DictReader(io.StringIO(raw))
                    if str(row.get("Index Name", "")).strip().upper()
                    in {"NIFTY 500", "CNX 500"}
                ]
                if len(rows) != 1:
                    raise AuditError("special session Nifty 500 row invalid")
                try:
                    day = datetime.strptime(
                        str(rows[0].get("Index Date")), "%d-%m-%Y"
                    ).date()
                except ValueError:
                    raise AuditError("special session date invalid") from None
                if day != _SPECIAL_SESSION_DATE:
                    raise AuditError("special session date invalid")
                if day in price_dates or day in warmup_dates:
                    raise AuditError("special session duplicate date")
                try:
                    closing = float(str(rows[0].get("Closing Index Value")).strip())
                except (TypeError, ValueError):
                    raise AuditError("special session close invalid") from None
                if not math.isfinite(closing) or closing <= 0:
                    raise AuditError("special session close invalid")
                official[label] = {
                    "present": True,
                    "entries": 1,
                    "rows": 1,
                    "unique_dates": 1,
                    "min_date": str(day),
                    "max_date": str(day),
                    "by_year": {str(day.year): 1},
                    "digest_mismatches": 0,
                    "row_count_mismatches": 0,
                    "parse_errors": 0,
                }
                continue
            entries = payload if isinstance(payload, list) else [payload]
            if not entries:
                raise AuditError("official index receipt entries missing")
            dates: list[date] = []
            seen_dates: set[date] = set()
            rows = 0
            for entry in entries:
                if not isinstance(entry, dict):
                    raise AuditError("official index receipt entry invalid")
                url = str(entry.get("url", ""))
                if kind == "tri" and url != (
                    "https://www.niftyindices.com/BackPage/getTotalReturnIndexString"
                ):
                    raise AuditError("official tri receipt url mismatch")
                if kind == "price" and not url.startswith(
                    "https://www.nseindia.com/api/historicalOr/indicesHistory?"
                ):
                    raise AuditError("official price receipt url mismatch")
                try:
                    if kind == "price":
                        start = datetime.strptime(
                            str(entry.get("start")), "%d-%m-%Y"
                        ).date()
                        end = datetime.strptime(
                            str(entry.get("end")), "%d-%m-%Y"
                        ).date()
                    else:
                        start = datetime.strptime(
                            str(entry.get("start")), "%d-%b-%Y"
                        ).date()
                        end = datetime.strptime(
                            str(entry.get("end")), "%d-%b-%Y"
                        ).date()
                except ValueError:
                    raise AuditError("official index receipt window invalid") from None
                if kind == "price":
                    expected_query = {
                        "indexType": ["NIFTY 500"],
                        "from": [start.strftime("%d-%m-%Y")],
                        "to": [end.strftime("%d-%m-%Y")],
                    }
                    if parse_qs(urlsplit(url).query) != expected_query:
                        raise AuditError("official price receipt url mismatch")
                if start > end:
                    raise AuditError("official index receipt window invalid")
                parsed, _kind = _validated_index_rows(
                    entry, kind, "official index receipt"
                )
                for day in parsed:
                    if not start <= day <= end:
                        raise AuditError("official index receipt date out of range")
                    if day in seen_dates or day in warmup_dates:
                        raise AuditError("official index duplicate date")
                    seen_dates.add(day)
                dates.extend(parsed)
                rows += len(parsed)
            unique = sorted(seen_dates)
            if kind == "price":
                price_dates = seen_dates
            official[label] = {
                "present": True,
                "entries": len(entries),
                "rows": rows,
                "unique_dates": len(unique),
                "min_date": str(unique[0]) if unique else None,
                "max_date": str(unique[-1]) if unique else None,
                "by_year": dict(
                    sorted(Counter(str(day.year) for day in unique).items())
                ),
                "digest_mismatches": 0,
                "row_count_mismatches": 0,
                "parse_errors": 0,
            }
    else:
        official = {"status": "official_index_directory_not_provided"}
    return {
        "verified_nifty500_price_warmup": verified,
        "official_nifty500_receipts": official,
        "nifty200_index_benchmark": {"retained": False},
    }


def _audit_calendars(  # noqa: C901 - composed schedule inventory
    root: Path, raw_sessions: set[str]
) -> dict[str, Any]:
    calendar_dir = root / "calendar-schedules" / "sha256"
    files = sorted(calendar_dir.glob("*.json")) if calendar_dir.exists() else []
    if not files:
        raise AuditError("calendar schedules missing")
    valid = 0
    invalid = 0
    session_dates: set[str] = set()
    closure_dates: set[str] = set()
    all_closure_dates: set[str] = set()
    session_kinds_by_date: dict[str, set[str]] = defaultdict(set)
    covered_from: set[str] = set()
    covered_to: set[str] = set()
    coverage_ranges: list[tuple[date, date]] = []
    sources: Counter[str] = Counter()
    kinds: Counter[str] = Counter()
    closure_reasons: Counter[str] = Counter()
    for path in files:
        if path.is_symlink() or re.fullmatch(r"[0-9a-f]{64}", path.stem) is None:
            raise AuditError("calendar schedule filename invalid")
        try:
            raw = path.read_bytes()
        except OSError:
            raise AuditError("calendar schedule unreadable") from None
        if len(raw) > MAX_SCHEDULE_BYTES:
            raise AuditError("calendar schedule too large")
        if hashlib.sha256(raw).hexdigest() != path.stem:
            raise AuditError("calendar schedule digest mismatch")
        try:
            schedule = parse_canonical_schedule_bytes(raw)
        except ScheduleEvidenceValidationError:
            raise AuditError("calendar schedule invalid") from None
        valid += 1
        sources[schedule.source] += 1
        covered_from.add(schedule.covered_from.isoformat())
        covered_to.add(schedule.covered_to.isoformat())
        coverage_ranges.append((schedule.covered_from, schedule.covered_to))
        for session in schedule.sessions:
            date_text = session.trade_date.isoformat()
            session_dates.add(date_text)
            session_kinds_by_date[date_text].add(session.kind)
            kinds[session.kind] += 1
        for closure in schedule.closures:
            date_text = closure.trade_date.isoformat()
            all_closure_dates.add(date_text)
            reason = closure.reason
            if reason.startswith("COMPOSED_WEEKEND_POLICY"):
                closure_reasons["COMPOSED_WEEKEND_POLICY"] += 1
            elif reason.startswith("NSE_CM_HOLIDAY"):
                closure_reasons["NSE_CM_HOLIDAY"] += 1
                closure_dates.add(date_text)
            else:
                closure_reasons["OTHER"] += 1
    conflicting_dates = sorted(set(session_kinds_by_date) & all_closure_dates)
    conflicting_kinds = sorted(
        date_text
        for date_text, date_kinds in session_kinds_by_date.items()
        if len(date_kinds) > 1
    )
    if conflicting_dates or conflicting_kinds:
        raise AuditError("calendar schedule conflict")
    merged_coverage: list[list[date]] = []
    for start, end in sorted(coverage_ranges):
        if not merged_coverage or start > merged_coverage[-1][1] + timedelta(days=1):
            merged_coverage.append([start, end])
        elif end > merged_coverage[-1][1]:
            merged_coverage[-1][1] = end
    if len(merged_coverage) != 1:
        raise AuditError("calendar coverage gap")
    closure_conflicts = sorted(closure_dates & raw_sessions)
    min_covered = min(covered_from) if covered_from else None
    max_covered = max(covered_to) if covered_to else None
    raw_in_range = (
        {
            day
            for day in raw_sessions
            if min_covered is not None
            and max_covered is not None
            and min_covered <= day <= max_covered
        }
        if min_covered and max_covered
        else set()
    )
    calendar_in_range = (
        {
            day
            for day in session_dates
            if min_covered is not None
            and max_covered is not None
            and min_covered <= day <= max_covered
        }
        if min_covered and max_covered
        else set()
    )
    return {
        "source": "calendar-schedules/sha256",
        "files": len(files),
        "valid_files": valid,
        "invalid_files": invalid,
        "sources": dict(sorted(sources.items())),
        "covered_from_min": min_covered,
        "covered_to_max": max_covered,
        "coverage_continuous": True,
        "unique_session_dates": len(session_dates),
        "session_min": min(session_dates) if session_dates else None,
        "session_max": max(session_dates) if session_dates else None,
        "session_kinds": dict(sorted(kinds.items())),
        "closure_reason_classes": dict(sorted(closure_reasons.items())),
        "raw_sessions_in_calendar_range": len(raw_in_range),
        "calendar_session_dates_missing_from_raw": sorted(
            calendar_in_range - raw_sessions
        )[:20],
        "raw_sessions_missing_from_calendar": sorted(raw_in_range - session_dates)[:20],
        "holiday_closure_conflicts_with_raw": closure_conflicts[:20],
        "cross_schedule_conflicts": 0,
        "authoritative_historical_calendar_retained": False,
        "note": (
            "No authoritative historical exchange calendar before 2026-08-03 "
            "is retained; observed archive dates are not a validated calendar."
        ),
    }


def _audit_sector_industry(  # noqa: C901 - explicit aggregate inputs
    research_dir: Path,
    monthly_evidence: dict[str, dict[str, Any]],
    root_hashes: dict[str, str],
) -> dict[str, Any]:
    industry_path = research_dir / "industry_archive_audit_v1.json"
    month_end_path = research_dir / "industry_month_end_v1.json"
    output: dict[str, Any] = {
        "archive_audit_present": industry_path.exists(),
        "month_end_binding_present": month_end_path.exists(),
    }
    verified_months: list[str] = []
    archive_by_month: dict[str, dict[str, Any]] = {}
    if industry_path.exists():
        try:
            industry_raw = industry_path.read_bytes()
            payload = json.loads(industry_raw)
        except (OSError, ValueError):
            raise AuditError("industry archive audit unreadable") from None
        if not isinstance(payload, dict):
            raise AuditError("industry archive audit invalid")
        extractor_path = research_dir / "industry_archive_audit.py"
        if not extractor_path.is_file() or extractor_path.is_symlink():
            raise AuditError("industry archive extractor binding mismatch")
        if (
            payload.get("extractor_sha256")
            != hashlib.sha256(extractor_path.read_bytes()).hexdigest()
        ):
            raise AuditError("industry archive extractor binding mismatch")
        if (
            payload.get("use") != "retrospective_only"
            or payload.get("publication_dates_verified") is not False
        ):
            raise AuditError("industry archive audit invalid")
        months = payload.get("months")
        if not isinstance(months, dict):
            raise AuditError("industry archive audit invalid")
        expected = _month_sequence("2014-12", "2026-11")
        if sorted(months) != expected:
            raise AuditError("industry archive months invalid")
        gap_months: list[str] = []
        gap_counts: Counter[str] = Counter()
        required_fields = {
            "as_of",
            "count",
            "industries",
            "largest_industry",
            "largest_industry_pct",
            "pdf_sha256",
            "row_digest",
            "top_ten_pct",
        }
        for month in expected:
            row = months.get(month)
            if not isinstance(row, dict):
                raise AuditError("industry archive record invalid")
            if "gap" in row:
                if (
                    set(row) != {"gap"}
                    or not isinstance(row["gap"], str)
                    or not row["gap"].strip()
                ):
                    raise AuditError("industry archive record invalid")
                gap_months.append(month)
                gap_counts[row["gap"]] += 1
                continue
            if not required_fields.issubset(row):
                raise AuditError("industry archive record invalid")
            try:
                as_of = date.fromisoformat(str(row["as_of"]))
            except ValueError:
                raise AuditError("industry archive record invalid") from None
            if as_of.isoformat()[:7] != month:
                raise AuditError("industry archive record invalid")
            count = row["count"]
            industries = row["industries"]
            largest_industry = row["largest_industry"]
            largest_pct = row["largest_industry_pct"]
            top_ten_pct = row["top_ten_pct"]
            if (
                type(count) is not int
                or not 495 <= count <= 510
                or type(industries) is not int
                or not 1 <= industries <= count
                or not isinstance(largest_industry, str)
                or not largest_industry.strip()
                or type(largest_pct) not in {int, float}
                or isinstance(largest_pct, bool)
                or not math.isfinite(float(largest_pct))
                or not 0 < float(largest_pct) <= 100
                or type(top_ten_pct) not in {int, float}
                or isinstance(top_ten_pct, bool)
                or not math.isfinite(float(top_ten_pct))
                or not 0 < float(top_ten_pct) <= 100
                or float(largest_pct) > float(top_ten_pct) + 1e-9
                or not _is_hex_digest(row["pdf_sha256"])
                or not _is_hex_digest(row["row_digest"])
            ):
                raise AuditError("industry archive record invalid")
            evidence = monthly_evidence.get(month)
            if evidence is None or evidence.get("pdf_sha256") is None:
                raise AuditError("industry archive monthly report missing")
            if (
                evidence.get("report_as_of") != as_of.isoformat()
                or evidence.get("count") != count
                or evidence.get("pdf_sha256") != row["pdf_sha256"]
            ):
                raise AuditError("industry archive monthly report mismatch")
            verified_months.append(month)
            archive_by_month[month] = {
                "as_of": as_of.isoformat(),
                "count": count,
            }
        output["archive_audit"] = {
            "use": payload.get("use"),
            "publication_dates_verified": payload.get("publication_dates_verified"),
            "months_total": len(months),
            "verified_months": len(verified_months),
            "gap_months": len(gap_months),
            "verified_min": min(verified_months) if verified_months else None,
            "verified_max": max(verified_months) if verified_months else None,
            "gap_min": min(gap_months) if gap_months else None,
            "gap_max": max(gap_months) if gap_months else None,
            "verified_ranges": _month_ranges(sorted(verified_months)),
            "gap_ranges": _month_ranges(sorted(gap_months)),
            "gap_counts": dict(sorted(gap_counts.items())),
            "extractor_binding_verified": True,
            "monthly_report_bindings_verified": len(verified_months),
        }
    if month_end_path.exists():
        try:
            month_end_raw = month_end_path.read_bytes()
            payload = json.loads(month_end_raw)
        except (OSError, ValueError):
            raise AuditError("industry month-end binding unreadable") from None
        if not isinstance(payload, dict):
            raise AuditError("industry month-end binding invalid")
        runner_path = research_dir / "industry_month_end.py"
        if (
            not industry_path.is_file()
            or industry_path.is_symlink()
            or not runner_path.is_file()
            or runner_path.is_symlink()
            or payload.get("source")
            != hashlib.sha256(industry_path.read_bytes()).hexdigest()
            or payload.get("runner")
            != hashlib.sha256(runner_path.read_bytes()).hexdigest()
        ):
            raise AuditError("industry month-end binding mismatch")
        months = payload.get("months")
        if not isinstance(months, dict) or not months:
            raise AuditError("industry month-end binding invalid")
        expected_binding_months = {
            month for month in verified_months if month >= "2015-01"
        }
        bound_months: set[str] = set()
        for key, row in sorted(months.items()):
            try:
                date.fromisoformat(key)
            except ValueError:
                raise AuditError("industry month-end binding invalid") from None
            if not isinstance(row, dict):
                raise AuditError("industry month-end binding invalid")
            month = row.get("month")
            if (
                not isinstance(month, str)
                or month != key[:7]
                or month not in archive_by_month
                or key not in root_hashes
                or row.get("bhavcopy_sha256") != root_hashes.get(key)
            ):
                raise AuditError("industry month-end binding mismatch")
            archive = archive_by_month[month]
            if row.get("report_date") != archive["as_of"]:
                raise AuditError("industry month-end binding mismatch")
            total = row.get("total")
            matched = row.get("matched")
            missing_pct = row.get("missing_pct")
            if (
                type(total) is not int
                or total != archive["count"]
                or type(matched) is not int
                or not 0 <= matched <= total
                or type(missing_pct) not in {int, float}
                or isinstance(missing_pct, bool)
                or not math.isfinite(float(missing_pct))
                or not 0 <= float(missing_pct) <= 100
                or not _is_hex_digest(row.get("binding_digest"))
            ):
                raise AuditError("industry month-end binding invalid")
            if month in bound_months:
                raise AuditError("industry month-end binding duplicate")
            bound_months.add(month)
        if bound_months != expected_binding_months or len(months) != len(
            expected_binding_months
        ):
            raise AuditError("industry month-end binding mismatch")
        keys = sorted(months)
        output["month_end_binding"] = {
            "months": len(keys),
            "min_month": keys[0] if keys else None,
            "max_month": keys[-1] if keys else None,
            "source_binding_verified": True,
        }
    output["early_monthly_csv_with_industry"] = any(
        evidence.get("source_kind") == "recovered_csv"
        for evidence in monthly_evidence.values()
    )
    return output


def _profile_warmup_table(combined_sessions: list[str]) -> dict[str, Any]:
    sessions = [date.fromisoformat(text) for text in sorted(combined_sessions)]
    targets = ("2010-01-04", "2011-01-03", "2015-01-01")
    calendar: dict[str, Any] = {}
    for target_text in targets:
        try:
            target = date.fromisoformat(target_text)
        except ValueError:
            continue
        prior = [day for day in sessions if day < target]
        row: dict[str, Any] = {"prior_observed_sessions": len(prior)}
        for bars in (120, 241, 252):
            needed = bars - 1
            row[f"start_for_{bars}_bar_minimum"] = (
                str(prior[-needed]) if len(prior) >= needed else None
            )
        row["start_for_252_prior_sessions"] = (
            str(prior[-252]) if len(prior) >= 252 else None
        )
        calendar[target_text] = row
    profiles = {}
    for profile in _REGISTERED_PROFILES:
        bars, note = _PROFILE_REQUIREMENTS[profile]
        profiles[profile] = {
            "minimum_bars_including_decision": bars,
            "basis": note,
        }
    return {
        "profiles": profiles,
        "calendar_targets": calendar,
        "walk_forward_protocol_note": (
            "Promotion protocol requires at least 252 earlier sessions before "
            "development; profile feature minimums are separate."
        ),
    }


def _coverage_csv_rows(  # noqa: C901 - explicit year-by-year matrix
    payload: dict[str, Any],
) -> list[dict[str, Any]]:
    raw = payload["raw_nse_bhavcopy"]["combined"]["by_year"]
    adjusted = payload["adjusted_daily"]["by_year"]
    actions = payload["corporate_actions"]["by_year"]
    universe = payload["universe_snapshots"]["nifty500_monthly_archive"]["by_year"]
    index = payload["index_benchmarks"]
    index_years: dict[str, int] = defaultdict(int)
    for value in index.get("verified_nifty500_price_warmup", {}).values():
        if isinstance(value, dict):
            for year, count in value.get("by_year", {}).items():
                index_years[str(year)] += int(count)
    tri_years: dict[str, int] = {}
    official = index.get("official_nifty500_receipts", {})
    if isinstance(official, dict):
        price = official.get("price_2015_2026", {})
        if isinstance(price, dict):
            for year, count in price.get("by_year", {}).items():
                index_years[str(year)] += int(count)
        special = official.get("special_session", {})
        if isinstance(special, dict):
            for year, count in special.get("by_year", {}).items():
                index_years[str(year)] += int(count)
        tri = official.get("tri_2015_2026", {})
        if isinstance(tri, dict):
            tri_years = tri.get("by_year", {})
    pit_years = Counter(
        str(row["date"])[:4]
        for row in payload["universe_snapshots"]["nifty200_point_in_time"].get(
            "rows", []
        )
    )
    industry = (
        payload["sector_industry"].get("archive_audit", {}).get("verified_ranges", [])
    )
    industry_months: set[str] = set()
    for start, end in industry:
        y, m = map(int, start.split("-"))
        ey, em = map(int, end.split("-"))
        while (y, m) <= (ey, em):
            industry_months.add(f"{y:04d}-{m:02d}")
            m += 1
            if m == 13:
                y, m = y + 1, 1
    rows: list[dict[str, Any]] = []
    for year in range(2004, 2027):
        key = str(year)
        raw_row = raw.get(key, {})
        adj = adjusted.get(key, {})
        ca = actions.get(key, {})
        roster = universe.get(key, {})
        raw_sessions = raw_row.get("sessions", 0)
        if raw_sessions == 0:
            raw_status = "unavailable"
        elif raw_row.get("sessions_without_isin", 0) == raw_sessions:
            raw_status = "observed_legacy_without_isin"
        elif raw_row.get("sessions_without_isin", 0) > 0:
            raw_status = "partial_legacy_without_isin"
        else:
            raw_status = "observed_with_isin"
        rows.append(
            {
                "year": year,
                "raw_ohlcv_sessions": raw_sessions,
                "raw_ohlcv_sessions_with_isin": raw_row.get("sessions_with_isin", 0),
                "raw_ohlcv_eq_rows": raw_row.get("eq_rows", 0),
                "raw_ohlcv_status": raw_status,
                "nifty500_dated_roster_months": roster.get(
                    "dated_roster_months_present", 0
                ),
                "nifty500_expected_roster_months": roster.get(
                    "expected_months_in_audit_window", 0
                ),
                "nifty500_index_price_sessions": index_years.get(key, 0),
                "nifty500_tri_sessions": int(tri_years.get(key, 0)),
                "nifty200_pit_snapshots": pit_years.get(key, 0),
                "corporate_action_events": ca.get("unique_events", 0),
                "corporate_action_split_bonus_factors": ca.get("categories", {}).get(
                    "split_or_bonus_factor", 0
                ),
                "adjusted_daily_sessions": adj.get("sessions", 0),
                "adjusted_daily_symbols": adj.get("symbols", 0),
                "industry_verified_months": sum(
                    1 for month in industry_months if month.startswith(f"{year}-")
                ),
                "calendar_status": (
                    "partial_2026_only" if year == 2026 else "unavailable_historical"
                ),
                "breadth_liquidity_status": (
                    "exchange_eq_panel_observed" if raw_sessions else "unavailable"
                ),
            }
        )
    return rows


def run_audit(  # noqa: C901 - explicit path validation and family aggregation
    data_root: Path,
    *,
    legacy_cache: Path | None = None,
    official_index_dir: Path | None = None,
    research_dir: Path | None = None,
) -> dict[str, Any]:
    root = data_root.expanduser().resolve()
    if not root.is_dir():
        raise ValueError("data root must be an existing directory")
    required_paths = (
        root / "bhavcopy-raw" / "source=nse-cm",
        root / "adjusted_daily",
        root / "corporate-actions" / "source=nse",
        root / "universe_snapshots",
        root / "backfill",
        root / "calendar-schedules" / "sha256",
    )
    if any(not path.is_dir() for path in required_paths):
        raise AuditError("required retained data family directory missing")
    cache_path: Path | None = None
    if legacy_cache is not None:
        cache_path = legacy_cache.expanduser().resolve()
        if not cache_path.is_dir():
            raise ValueError("legacy cache must be an existing directory")
    official_path: Path | None = None
    if official_index_dir is not None:
        official_path = official_index_dir.expanduser().resolve()
        if not official_path.is_dir():
            raise ValueError("official index directory must be an existing directory")
    research = (
        research_dir.expanduser().resolve()
        if research_dir is not None
        else Path(__file__).resolve().parent
    )
    if not research.is_dir():
        raise ValueError("research directory must be an existing directory")
    raw_root, root_states, root_hashes = _audit_raw_root(root)
    cache_output: dict[str, Any]
    cache_only: dict[str, dict[str, Any]]
    if cache_path is not None:
        cache_output, cache_only = _audit_legacy_cache(cache_path, root_hashes)
    else:
        cache_output = {
            "status": "not_provided",
            "sessions": 0,
            "by_year": {},
            "weekend_session_dates": [],
        }
        cache_only = {}
    combined_years: dict[str, dict[str, Any]] = {}
    for year in sorted({*root_states, *cache_only}):
        state = _empty_year_state()
        if year in root_states:
            _merge_year_state(state, root_states[year])
        if year in cache_only:
            _merge_year_state(state, cache_only[year])
        combined_years[year] = _finalize_year_state(state)
    combined_session_dates = set(root_hashes)
    if cache_path is not None:
        for folder in sorted(cache_path.glob("raw-*")):
            for path in folder.glob("*.zip"):
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}", path.stem):
                    combined_session_dates.add(path.stem)
    combined = {
        "sessions": sum(year_row["sessions"] for year_row in combined_years.values()),
        "min_date": min(combined_session_dates, default=None),
        "max_date": max(combined_session_dates, default=None),
        "by_year": combined_years,
        "weekend_session_dates": sorted(
            {
                *raw_root["weekend_session_dates"],
                *cache_output.get("weekend_session_dates", []),
            }
        ),
        "unique_session_dates": len(combined_session_dates),
        "verification": {
            "root_sidecar_digest_verified_sessions": len(root_hashes),
            "cache_manifest_verified_zips": cache_output.get(
                "manifest_verification", {}
            ).get("matched", 0),
            "cache_fetch_log_verified_zips": cache_output.get(
                "fetch_log_digest_verification", {}
            ).get("matched", 0),
            "overlap_root_sha256_matches": cache_output.get(
                "overlap_with_data_root", {}
            ).get("matching_sha256", 0),
            "cache_only_sessions_without_provider_sidecar": cache_output.get(
                "overlap_with_data_root", {}
            ).get("unique_sessions_outside_data_root", 0),
        },
    }
    universe_output, monthly_evidence = _audit_universe_snapshots(root, research)
    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "scope": {
            "read_only": True,
            "inputs": {
                "data_root": "provided",
                "legacy_cache": "provided" if cache_path else "not_provided",
                "official_index_receipts": (
                    "provided" if official_path else "not_provided"
                ),
                "research_dir": "provided",
            },
            "sanitization": (
                "aggregate counts, dates and digests only; no raw rows or "
                "filesystem paths"
            ),
        },
        "raw_nse_bhavcopy": {
            "data_root": raw_root,
            "legacy_cache": cache_output,
            "combined": combined,
        },
        "adjusted_daily": _audit_adjusted_daily(root),
        "corporate_actions": _audit_corporate_actions(root, cache_path),
        "universe_snapshots": universe_output,
        "index_benchmarks": _audit_index_benchmarks(root, official_path),
        "calendars": _audit_calendars(root, combined_session_dates),
        "sector_industry": _audit_sector_industry(
            research, monthly_evidence, root_hashes
        ),
        "profile_warmup": _profile_warmup_table(sorted(combined_session_dates)),
    }
    payload["coverage_matrix"] = _coverage_csv_rows(payload)
    return payload


def _validate_output_paths(
    *,
    data_root: Path,
    legacy_cache: Path | None,
    official_index_dir: Path | None,
    research_dir: Path | None,
    output_json: Path,
    output_csv: Path,
) -> None:
    out_json = output_json.expanduser().resolve(strict=False)
    out_csv = output_csv.expanduser().resolve(strict=False)
    if out_json == out_csv:
        raise ValueError("output paths must differ")
    protected_roots = [data_root.expanduser().resolve(strict=False)]
    if legacy_cache is not None:
        protected_roots.append(legacy_cache.expanduser().resolve(strict=False))
    if official_index_dir is not None:
        protected_roots.append(official_index_dir.expanduser().resolve(strict=False))
    research = (
        research_dir.expanduser().resolve(strict=False)
        if research_dir is not None
        else Path(__file__).resolve().parent
    )
    protected_files = {
        research / "industry_archive_audit_v1.json",
        research / "industry_month_end_v1.json",
        research / "historical_membership_notices.csv",
        research / "membership_daily_coverage.csv",
        research / "industry_archive_audit.py",
        research / "industry_month_end.py",
        research / "portfolio_research.py",
    }
    for out in (out_json, out_csv):
        for root_path in protected_roots:
            if out == root_path or root_path in out.parents:
                raise ValueError("output path must be outside input storage roots")
        if out in protected_files:
            raise ValueError("output path must not overwrite research input")


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("")
        return
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", required=True)
    parser.add_argument("--legacy-cache")
    parser.add_argument("--official-index-dir")
    parser.add_argument("--research-dir")
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--output-csv", required=True)
    args = parser.parse_args(argv)
    data_root = Path(args.data_root)
    legacy_cache = Path(args.legacy_cache) if args.legacy_cache else None
    official_index_dir = (
        Path(args.official_index_dir) if args.official_index_dir else None
    )
    research_dir = Path(args.research_dir) if args.research_dir else None
    _validate_output_paths(
        data_root=data_root,
        legacy_cache=legacy_cache,
        official_index_dir=official_index_dir,
        research_dir=research_dir,
        output_json=Path(args.output_json),
        output_csv=Path(args.output_csv),
    )
    payload = run_audit(
        data_root,
        legacy_cache=legacy_cache,
        official_index_dir=official_index_dir,
        research_dir=research_dir,
    )
    _write_json(Path(args.output_json), payload)
    _write_csv(Path(args.output_csv), payload["coverage_matrix"])
    print(
        json.dumps(
            {
                "schema": payload["schema"],
                "raw_combined_sessions": payload["raw_nse_bhavcopy"]["combined"][
                    "sessions"
                ],
                "adjusted_daily_rows": payload["adjusted_daily"]["rows"],
                "corporate_action_events": payload["corporate_actions"][
                    "unique_events"
                ],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
