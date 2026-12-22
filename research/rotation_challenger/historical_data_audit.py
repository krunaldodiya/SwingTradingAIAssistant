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
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final

import pyarrow.parquet as pq  # pyright: ignore[reportMissingImports]

from swing_trading_ai_assistant.market_data.schedule_evidence import (
    MAX_SCHEDULE_BYTES,
    ScheduleEvidenceValidationError,
    parse_canonical_schedule_bytes,
)

SCHEMA: Final = "historical-data-feasibility-audit@v1"
UDIFF_START: Final = date(2024, 1, 1)
_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
_SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,63}\Z")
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
            if "summary" in row and isinstance(row["summary"], dict):
                reported = {str(k): int(v) for k, v in row["summary"].items()}
            elif "status" in row:
                statuses[str(row["status"])] += 1
            if "date" in row and "sha256" in row:
                date_text = str(row["date"])
                digest_text = str(row["sha256"])
                if (
                    date_text in fetch_expected
                    and fetch_expected[date_text] != digest_text
                ):
                    raise AuditError("legacy cache fetch log conflicting hash")
                fetch_expected[date_text] = digest_text
        if invalid_lines:
            raise AuditError("legacy cache fetch log invalid")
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
    files = sorted(base.glob("provider=*/req=*/data.parquet"))
    required_columns = {
        "isin",
        "symbol",
        "session",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "source_series",
        "source_isin",
        "source_symbol",
    }
    years: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "rows": 0,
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
    all_symbols: set[str] = set()
    all_isins: set[str] = set()
    total_series: Counter[str] = Counter()
    rows = 0
    null_adjusted_close = 0
    null_factor = 0
    non_unit_factor = 0
    identity_changed = 0
    symbol_changed = 0
    invalid_ohlc = 0
    missing_ca_sha = 0
    seen: set[tuple[str, date]] = set()
    duplicates = 0
    min_session: date | None = None
    max_session: date | None = None
    non_eq_rows = 0
    for path in files:
        try:
            table = pq.read_table(path)
            metadata = pq.ParquetFile(path).metadata.metadata or {}
        except Exception:
            raise AuditError("adjusted daily parquet unreadable") from None
        meta = {
            key.decode("ascii", errors="ignore"): value.decode("utf-8", errors="ignore")
            for key, value in metadata.items()
        }
        if not meta.get("provider") or not meta.get("adjustment_basis"):
            raise AuditError("adjusted daily metadata missing")
        if meta.get("row_count") != str(table.num_rows):
            raise AuditError("adjusted daily metadata row count mismatch")
        if not required_columns.issubset(table.column_names):
            raise AuditError("adjusted daily schema missing required columns")
        providers[str(meta.get("provider", "<missing>"))] += 1
        bases[str(meta.get("adjustment_basis", "<missing>"))] += 1
        if not meta.get("corporate_action_sha256"):
            missing_ca_sha += 1
        for row in table.to_pylist():
            rows += 1
            session = row["session"]
            symbol = str(row["symbol"])
            isin = str(row["isin"])
            if min_session is None or session < min_session:
                min_session = session
            if max_session is None or session > max_session:
                max_session = session
            year = years[str(session.year)]
            year["rows"] += 1
            year["sessions"].add(str(session))
            year["symbols"].add(symbol)
            year["isins"].add(isin)
            all_symbols.add(symbol)
            all_isins.add(isin)
            series = str(row.get("source_series") or "")
            year["series"][series] += 1
            total_series[series] += 1
            if series != "EQ":
                non_eq_rows += 1
            key = (isin, session)
            if key in seen:
                duplicates += 1
            else:
                seen.add(key)
            factor_raw = row.get("source_adjustment_factor")
            if factor_raw is None:
                null_factor += 1
            else:
                if float(factor_raw) != 1.0:
                    non_unit_factor += 1
                    year["non_unit_factor_rows"] += 1
            if row.get("source_adjusted_close") is None:
                null_adjusted_close += 1
            source_isin = row.get("source_isin")
            if source_isin != isin:
                identity_changed += 1
                year["identity_changed_rows"] += 1
            source_symbol = row.get("source_symbol")
            if source_symbol != symbol:
                symbol_changed += 1
                year["symbol_changed_rows"] += 1
            open_, high, low, close = (
                row["open"],
                row["high"],
                row["low"],
                row["close"],
            )
            if (
                any(
                    not isinstance(value, (int, float))
                    or not math.isfinite(float(value))
                    or float(value) <= 0
                    for value in (open_, high, low, close)
                )
                or high < max(open_, close)
                or low > min(open_, close)
                or high < low
            ):
                invalid_ohlc += 1
    resolved_years: dict[str, Any] = {}
    for year, state in sorted(years.items()):
        resolved_years[year] = {
            "rows": state["rows"],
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
        "files": len(files),
        "rows": rows,
        "min_date": str(min_session) if min_session else None,
        "max_date": str(max_session) if max_session else None,
        "providers": dict(sorted(providers.items())),
        "adjustment_basis": dict(sorted(bases.items())),
        "distinct_symbols": len(all_symbols),
        "distinct_isins": len(all_isins),
        "series": dict(sorted(total_series.items())),
        "null_adjusted_close": null_adjusted_close,
        "null_factor": null_factor,
        "non_unit_factor_rows": non_unit_factor,
        "identity_changed_rows": identity_changed,
        "symbol_changed_rows": symbol_changed,
        "invalid_ohlc_rows": invalid_ohlc,
        "non_eq_rows": non_eq_rows,
        "duplicate_isin_session_rows": duplicates,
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
            year = path.parent.name.split("=", 1)[1]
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
                    or not event["symbol"].strip()
                    or not isinstance(event.get("subject"), str)
                    or not event["subject"].strip()
                ):
                    raise AuditError("corporate action event invalid")
                try:
                    datetime.strptime(str(event.get("exDate") or ""), "%d-%b-%Y")
                except ValueError:
                    raise AuditError("corporate action event invalid") from None
                total_rows += 1
                key = (
                    event.get("symbol"),
                    event.get("isin"),
                    event.get("exDate"),
                    event.get("subject"),
                )
                by_year[year][key] = event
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
) -> tuple[str, int]:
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
    required = {"Date", "Symbol", "Industry"}
    if not required.issubset(rows[0]):
        raise AuditError("recovered roster CSV header invalid")
    if not 495 <= len(rows) <= 510:
        raise AuditError("recovered roster CSV roster size invalid")
    months: set[str] = set()
    symbols: set[str] = set()
    for row in rows:
        try:
            day = datetime.strptime(str(row["Date"]), "%d-%m-%Y").date()
        except ValueError:
            raise AuditError("recovered roster CSV date invalid") from None
        symbol = str(row["Symbol"]).strip()
        if not symbol or not str(row["Industry"]).strip():
            raise AuditError("recovered roster CSV row invalid")
        if symbol in symbols:
            raise AuditError("recovered roster CSV member duplicate")
        months.add(f"{day.year:04d}-{day.month:02d}")
        symbols.add(symbol)
    if len(months) != 1:
        raise AuditError("recovered roster CSV month ambiguous")
    return next(iter(months)), len(symbols)


def _audit_web_capture(  # noqa: C901 - explicit hash and roster validation
    archive_dir: Path, record: dict[str, Any]
) -> int:
    body_digest = str(record.get("body_sha256", ""))
    if re.fullmatch(r"[0-9a-f]{64}", body_digest) is None:
        raise AuditError("web archive capture digest missing")
    raw_name = record.get("raw_filename")
    candidates = (
        [archive_dir / str(raw_name)]
        if isinstance(raw_name, str) and raw_name
        else [
            archive_dir / f"{body_digest}{suffix}" for suffix in (".raw", ".csv", ".gz")
        ]
    )
    raw_path = next((path for path in candidates if path.is_file()), None)
    if raw_path is None:
        raise AuditError("web archive capture raw file missing")
    raw = raw_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != body_digest:
        raise AuditError("web archive capture digest mismatch")
    body = raw
    if raw[:2] == b"\x1f\x8b":
        try:
            body = gzip.decompress(raw)
        except OSError:
            raise AuditError("web archive capture gzip invalid") from None
    rows = _validate_roster_payload(
        body,
        context="web archive capture",
        min_rows=495,
        max_rows=510,
    )
    return len(rows)


def _validate_monthly_roster_receipt(
    payload: dict[str, Any], expected_month: str
) -> tuple[str, int]:
    if payload.get("month") != expected_month:
        raise AuditError("monthly roster receipt month mismatch")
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
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        raise AuditError("monthly roster receipt PDF invalid")
    return digest, len(symbols)


def _audit_universe_snapshots(  # noqa: C901 - several snapshot families
    root: Path, research_dir: Path
) -> dict[str, Any]:
    monthly = root / "universe_snapshots" / "official-nifty500-monthly"
    statuses_by_year: dict[str, Counter[str]] = defaultdict(Counter)
    dated_months: set[str] = set()
    pending_months: dict[str, int] = {}
    pdf_digests: set[str] = set()
    symbol_counts: dict[str, int] = {}
    if monthly.exists():
        for path in sorted(monthly.glob("????-??.json")):
            try:
                payload = json.loads(path.read_text())
            except (OSError, ValueError):
                raise AuditError("monthly roster receipt unreadable") from None
            if not isinstance(payload, dict):
                raise AuditError("monthly roster receipt invalid")
            status = str(payload.get("status", "<missing>"))
            statuses_by_year[path.stem[:4]][status] += 1
            if status == "full_dated_report":
                digest, count = _validate_monthly_roster_receipt(payload, path.stem)
                pending_months[path.stem] = count
                pdf_digests.add(digest)
            elif "pdf_sha256" in payload:
                digest = payload["pdf_sha256"]
                if (
                    not isinstance(digest, str)
                    or re.fullmatch(r"[0-9a-f]{64}", digest) is None
                ):
                    raise AuditError("monthly roster receipt PDF invalid")
                pdf_digests.add(digest)
        nested = monthly / "2014-02.nested-member-v1.json"
        if nested.exists():
            try:
                payload = json.loads(nested.read_text())
            except (OSError, ValueError):
                raise AuditError("nested roster receipt unreadable") from None
            if not isinstance(payload, dict):
                raise AuditError("nested roster receipt invalid")
            if payload.get("status") == "full_dated_report":
                digest, count = _validate_monthly_roster_receipt(payload, "2014-02")
                pending_months["2014-02"] = count
                pdf_digests.add(digest)
            elif "pdf_sha256" in payload:
                digest = payload["pdf_sha256"]
                if (
                    not isinstance(digest, str)
                    or re.fullmatch(r"[0-9a-f]{64}", digest) is None
                ):
                    raise AuditError("nested roster receipt PDF invalid")
                pdf_digests.add(digest)
        for path in sorted(monthly.glob("*.csv")):
            if re.fullmatch(r"[0-9a-f]{64}\.csv", path.name):
                month, count = _audit_recovered_roster_csv(path)
                dated_months.add(month)
                symbol_counts[month] = count
        for digest in pdf_digests:
            pdf_path = monthly / f"{digest}.pdf"
            if not pdf_path.is_file():
                raise AuditError("monthly roster PDF missing")
            if hashlib.sha256(pdf_path.read_bytes()).hexdigest() != digest:
                raise AuditError("monthly roster PDF digest mismatch")
        dated_months.update(pending_months)
        symbol_counts.update(pending_months)
        pdfs = {p.name[: -len(".pdf")] for p in monthly.glob("*.pdf")}
    else:
        pdfs = set()
    expected_months: list[str] = []
    year, month = 2013, 4
    while (year, month) <= (2026, 11):
        expected_months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    missing_months = [m for m in expected_months if m not in dated_months]
    by_year: dict[str, dict[str, Any]] = {}
    for y in range(2013, 2027):
        expected = sum(1 for m in expected_months if m.startswith(f"{y}-"))
        present = sum(1 for m in dated_months if m.startswith(f"{y}-"))
        by_year[str(y)] = {
            "expected_months_in_audit_window": expected,
            "dated_roster_months_present": present,
            "missing_months": expected - present,
        }
    archive_dir = root / "universe_snapshots" / "official-nifty500-archive"
    captures: list[dict[str, Any]] = []
    if archive_dir.exists():
        for path in sorted(archive_dir.glob("*.json")):
            try:
                record = json.loads(path.read_text())
            except (OSError, ValueError):
                raise AuditError("web archive capture receipt unreadable") from None
            if not isinstance(record, dict) or "captured_at" not in record:
                continue
            row_count = _audit_web_capture(archive_dir, record)
            captures.append(
                {
                    "captured_at": str(record.get("captured_at")),
                    "official_constituents": record.get("official_constituents"),
                    "parsed_rows": row_count,
                }
            )
    same_session_dir = root / "universe_snapshots" / "same-session-nifty500"
    same_sessions: list[str] = []
    same_members: set[int] = set()
    if same_session_dir.exists():
        for path in sorted(same_session_dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text())
                raw = base64.b64decode(
                    payload["nifty500_source_csv_base64"], validate=True
                )
            except (OSError, ValueError, KeyError):
                raise AuditError("same-session snapshot unreadable") from None
            if hashlib.sha256(raw).hexdigest() != payload.get("nifty500_source_sha256"):
                raise AuditError("same-session snapshot digest mismatch")
            rows = _validate_roster_payload(
                raw,
                context="same-session snapshot",
                min_rows=495,
                max_rows=510,
            )
            same_sessions.append(str(payload.get("session")))
            same_members.add(len(rows))
    pit_dir = root / "universe_snapshots" / "point-in-time"
    pit_rows: list[dict[str, Any]] = []
    if pit_dir.exists():
        for path in sorted(pit_dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text())
            except (OSError, ValueError):
                raise AuditError("point-in-time snapshot unreadable") from None
            if not isinstance(payload, dict):
                raise AuditError("point-in-time snapshot invalid")
            pit_rows.append(
                {
                    "date": path.stem,
                    "effective_from": payload.get("effective_from"),
                    "effective_to": payload.get("effective_to"),
                    "members": len(payload.get("members", [])),
                    "evidence_quality": payload.get("evidence_quality"),
                    "source_host": str(payload.get("source_url", "")).split("/")[2]
                    if "://" in str(payload.get("source_url", ""))
                    else None,
                }
            )
    current: dict[str, Any] = {}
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
        try:
            rows = list(csv.DictReader(notices_path.open()))
        except OSError:
            raise AuditError("membership notices unreadable") from None
        by_index = Counter(row["index"] for row in rows)
        states = Counter(row["state_change"] for row in rows)
        notices = {
            "rows": len(rows),
            "by_index": dict(sorted(by_index.items())),
            "by_state": dict(sorted(states.items())),
            "distinct_symbols": len({row["symbol"] for row in rows}),
            "source_documents": len({row["source"] for row in rows}),
            "published_min": min((row["published"] for row in rows), default=None),
            "published_max": max((row["published"] for row in rows), default=None),
            "effective_min": min((row["effective"] for row in rows), default=None),
            "effective_max": max((row["effective"] for row in rows), default=None),
        }
    daily_path = research_dir / "membership_daily_coverage.csv"
    daily: dict[str, Any] = {}
    if daily_path.exists():
        try:
            rows = list(csv.DictReader(daily_path.open()))
        except OSError:
            raise AuditError("membership daily coverage unreadable") from None
        for universe in sorted({row["universe"] for row in rows}):
            subset = [row for row in rows if row["universe"] == universe]
            daily[universe] = {
                "sessions": len(subset),
                "min_date": min(row["session"] for row in subset),
                "max_date": max(row["session"] for row in subset),
                "official_snapshot_sessions": sum(
                    row["official_snapshot"] == "True" for row in subset
                ),
                "positive_evidence_sum": sum(
                    int(row["positive_evidence"]) for row in subset
                ),
                "negative_evidence_sum": sum(
                    int(row["negative_evidence"]) for row in subset
                ),
                "retained_default_without_evidence_sum": sum(
                    int(row["retained_default_without_evidence"]) for row in subset
                ),
                "mean_admitted_members": round(
                    sum(int(row["admitted_members"]) for row in subset) / len(subset),
                    2,
                ),
                "mean_priced_members": round(
                    sum(int(row["priced_members"]) for row in subset) / len(subset),
                    2,
                ),
            }
    return {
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
        seen_dates: set[date] = set()
        for response in responses:
            if not isinstance(response, dict):
                raise AuditError("verified index receipt entry invalid")
            if not str(response.get("url", "")).startswith(
                "https://www.nseindia.com/api/historicalOr/indicesHistory?"
            ):
                raise AuditError("verified index receipt url mismatch")
            parsed, _kind = _validated_index_rows(
                response, "price", "verified index receipt"
            )
            for day in parsed:
                if day in seen_dates:
                    raise AuditError("verified index duplicate date")
                seen_dates.add(day)
            dates.extend(parsed)
        unique = sorted(seen_dates)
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
                if not str(payload.get("url", "")).startswith(
                    "https://nsearchives.nseindia.com/content/indices/ind_close_all_"
                ):
                    raise AuditError("special session url mismatch")
                rows = [
                    row
                    for row in csv.DictReader(io.StringIO(raw))
                    if str(row.get("Index Name", "")).strip()
                    in {"Nifty 500", "CNX 500"}
                ]
                if len(rows) != 1:
                    raise AuditError("special session Nifty 500 row invalid")
                try:
                    day = datetime.strptime(
                        str(rows[0].get("Index Date")), "%d-%m-%Y"
                    ).date()
                except ValueError:
                    raise AuditError("special session date invalid") from None
                if day in price_dates:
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
                parsed, _kind = _validated_index_rows(
                    entry, kind, "official index receipt"
                )
                for day in parsed:
                    if day in seen_dates:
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
    valid = 0
    invalid = 0
    session_dates: set[str] = set()
    closure_dates: set[str] = set()
    covered_from: set[str] = set()
    covered_to: set[str] = set()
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
        for session in schedule.sessions:
            session_dates.add(session.trade_date.isoformat())
            kinds[session.kind] += 1
        for closure in schedule.closures:
            date_text = closure.trade_date.isoformat()
            reason = closure.reason
            if reason.startswith("COMPOSED_WEEKEND_POLICY"):
                closure_reasons["COMPOSED_WEEKEND_POLICY"] += 1
            elif reason.startswith("NSE_CM_HOLIDAY"):
                closure_reasons["NSE_CM_HOLIDAY"] += 1
                closure_dates.add(date_text)
            else:
                closure_reasons["OTHER"] += 1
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
        "authoritative_historical_calendar_retained": False,
        "note": (
            "No authoritative historical exchange calendar before 2026-08-03 "
            "is retained; observed archive dates are not a validated calendar."
        ),
    }


def _audit_sector_industry(  # noqa: C901 - explicit aggregate inputs
    root: Path, research_dir: Path
) -> dict[str, Any]:
    industry_path = research_dir / "industry_archive_audit_v1.json"
    month_end_path = research_dir / "industry_month_end_v1.json"
    output: dict[str, Any] = {
        "archive_audit_present": industry_path.exists(),
        "month_end_binding_present": month_end_path.exists(),
    }
    if industry_path.exists():
        try:
            payload = json.loads(industry_path.read_text())
            if not isinstance(payload, dict):
                raise ValueError
        except (OSError, ValueError):
            raise AuditError("industry archive audit unreadable") from None
        months = payload.get("months", {})
        if not isinstance(months, dict):
            raise AuditError("industry archive audit invalid")
        verified = [
            m
            for m, row in sorted(months.items())
            if isinstance(row, dict) and "gap" not in row
        ]
        gaps = [
            m
            for m, row in sorted(months.items())
            if isinstance(row, dict) and "gap" in row
        ]
        output["archive_audit"] = {
            "use": payload.get("use"),
            "publication_dates_verified": payload.get("publication_dates_verified"),
            "months_total": len(months),
            "verified_months": len(verified),
            "gap_months": len(gaps),
            "verified_min": min(verified) if verified else None,
            "verified_max": max(verified) if verified else None,
            "gap_min": min(gaps) if gaps else None,
            "gap_max": max(gaps) if gaps else None,
            "verified_ranges": _month_ranges(sorted(verified)),
            "gap_ranges": _month_ranges(sorted(gaps)),
            "gap_counts": dict(
                sorted(
                    Counter(
                        str(row.get("gap"))
                        for row in months.values()
                        if isinstance(row, dict) and "gap" in row
                    ).items()
                )
            ),
        }
    if month_end_path.exists():
        try:
            payload = json.loads(month_end_path.read_text())
            if not isinstance(payload, dict):
                raise ValueError
        except (OSError, ValueError):
            raise AuditError("industry month-end binding unreadable") from None
        months = payload.get("months", {})
        if not isinstance(months, dict):
            raise AuditError("industry month-end binding invalid")
        keys = sorted(months)
        output["month_end_binding"] = {
            "months": len(keys),
            "min_month": keys[0] if keys else None,
            "max_month": keys[-1] if keys else None,
        }
    monthly = root / "universe_snapshots" / "official-nifty500-monthly"
    if monthly.exists():
        has_early_industry = False
        csvs = sorted(monthly.glob("*.csv"))
        for path in csvs:
            header = path.read_text(errors="replace").splitlines()[:1]
            if header and "Industry" in header[0]:
                has_early_industry = True
                break
        output["early_monthly_csv_with_industry"] = has_early_industry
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
        "universe_snapshots": _audit_universe_snapshots(root, research),
        "index_benchmarks": _audit_index_benchmarks(root, official_path),
        "calendars": _audit_calendars(root, combined_session_dates),
        "sector_industry": _audit_sector_industry(root, research),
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
