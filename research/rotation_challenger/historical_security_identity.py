"""Deterministic read-only historical security identity and succession ledger.

The utility validates retained official NSE Bhavcopy raw sessions, dated
official constituent roster captures, released membership notice artifacts and
the retained official Dixon ISIN-change evidence.  It never performs network
requests and never mutates the data root or released notice inputs.

Only the explicit ``build`` subcommand is supported::

    historical_security_identity.py build \
        --data-root <root> --output-json <file> \
        [--output-transitions <file>] [--output-resolutions <file>] \
        [--output-gaps <file>]

Outputs must be outside the data root and cannot overwrite input files.  The
sanitized JSON summary schema is ``historical-security-identity@v1``.
Company names are normalized only for matching; original text is retained in
evidence rows.  Pre-2015 notice symbol resolutions are always retrospective
(``decision_time_proven=false``).  Explicit economic succession is emitted only
from validated official publisher/exchange documents; every other observed
identity change remains ``SUCCESSION_UNRESOLVED``.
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
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
import zipfile
from collections import Counter, defaultdict
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlsplit

SCHEMA: Final = "historical-security-identity@v1"
GAPS_SCHEMA: Final = "historical-security-identity-gaps@v1"
SUMMARY_VERSION: Final = 1
OBSERVED_EVIDENCE_LABEL: Final = "OBSERVED_OFFICIAL_IDENTITY"
EXPLICIT_SUCCESSION_EVIDENCE_LABEL: Final = "EXPLICIT_OFFICIAL_SUCCESSION"

BHAVCOPY_SIDECAR_SCHEMA: Final = "nse-bhavcopy-raw@v1"
BHAVCOPY_PARSERS: Final = frozenset(
    {"nse-bhavcopy-parser@v1", "nse-bhavcopy-parser@v2"}
)
BHAVCOPY_SIDECAR_REQUIRED_KEYS: Final = frozenset(
    {"schema", "session", "format", "sha256", "url"}
)
BHAVCOPY_SIDECAR_OPTIONAL_KEYS: Final = frozenset({"bytes", "parser", "retrieved_at"})
MIN_BHAVCOPY_SESSION: Final = date(2011, 6, 22)
UDIFF_START: Final = date(2024, 1, 1)
MAX_BHAVCOPY_SESSION: Final = date(2026, 12, 31)
PRE2015_START: Final = date(2010, 1, 1)
PRE2015_END: Final = date(2014, 12, 31)
IST: Final = timezone(timedelta(hours=5, minutes=30))

MAX_JSON_BYTES: Final = 2_000_000
MAX_SIDECAR_BYTES: Final = 1_000_000
MAX_RAW_ZIP_BYTES: Final = 16_000_000
MAX_CSV_BYTES: Final = 16_000_000
MAX_ROSTER_BYTES: Final = 1_000_000
MAX_PDF_BYTES: Final = 16_000_000
MAX_TEXT_BYTES: Final = 8_000_000
MAX_NOTICE_BYTES: Final = 5_000_000
MAX_RECEIPT_BYTES: Final = 64_000
PDFTOTEXT_TIMEOUT_SECONDS: Final = 30.0

INDEXES: Final = ("nifty200", "nifty500")
NOTICE_CHANGES: Final = frozenset({"add", "remove", "cancel_add", "cancel_remove"})
NOTICE_HEADER: Final = [
    "index",
    "published",
    "effective",
    "state_change",
    "symbol",
    "source",
    "source_text_line",
]
PRE2015_HEADER: Final = [
    "index",
    "published",
    "effective",
    "state_change",
    "symbol",
    "company_name",
    "source",
    "source_text_line",
    "resolution",
]
PRE2015_RESOLUTIONS: Final = frozenset(
    {"STATED", "ROSTER_UNIQUE", "NOTICE_UNIQUE", "UNRESOLVED_SYMBOL"}
)
RESOLVED_OFFICIAL_NAME_MATCH: Final = "RESOLVED_OFFICIAL_NAME_MATCH_RETROSPECTIVE"
AMBIGUOUS_NAME_MATCH: Final = "AMBIGUOUS_NAME_MATCH"
UNRESOLVED_SYMBOL: Final = "UNRESOLVED_SYMBOL"
RESOLUTION_STATUSES: Final = (
    RESOLVED_OFFICIAL_NAME_MATCH,
    AMBIGUOUS_NAME_MATCH,
    UNRESOLVED_SYMBOL,
)
RESOLUTIONS_CSV_HEADER: Final = [
    *PRE2015_HEADER,
    "resolution_status",
    "resolved_symbol",
    "resolved_isin",
    "resolution_reason",
    "evidence_date",
    "evidence_last_date",
    "evidence_source_kinds",
    "evidence_digests",
    "decision_time_proven",
]
TRANSITIONS_CSV_HEADER: Final = [
    "transition_type",
    "symbol",
    "related_symbol",
    "isin",
    "related_isin",
    "company_name",
    "normalized_name",
    "first_date",
    "last_date",
    "related_first_date",
    "related_last_date",
    "observation_count",
    "related_observation_count",
    "source_kinds",
    "related_source_kinds",
    "source_digests",
    "related_source_digests",
    "conflict_flag",
    "overlap_conflict",
    "succession_status",
    "decision_time_proven",
    "evidence_dates",
    "reason",
    "evidence_label",
]
ROSTER_HEADER: Final = (
    "Company Name",
    "Industry",
    "Symbol",
    "Series",
    "ISIN Code",
)
ROSTER_BOUNDS: Final = {"nifty500": (495, 510), "nifty200": (195, 210)}
ROSTER_TITLE_RE: Final = re.compile(
    r"constituents[ \t]+list[ \t]+of[ \t]+(.+?)\Z",
    re.IGNORECASE | re.ASCII,
)
ROSTER_TITLE_ALIASES: Final = {
    "nifty500": frozenset({"s&p cnx 500", "cnx 500", "nifty 500"}),
    "nifty200": frozenset({"nifty 200"}),
}
V2_ORIGINS: Final = {
    "nifty500": frozenset(
        {
            "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
            "https://niftyindices.com/IndexConstituent/ind_nifty500list.csv",
            "https://nseindia.com/content/indices/ind_cnx500list.csv",
            "https://www.nseindia.com/content/indices/ind_cnx500list.csv",
            "https://nseindia.com/content/indices/ind_nifty500list.csv",
            "https://www.nseindia.com/content/indices/ind_nifty500list.csv",
            "https://archives.nseindia.com/content/indices/ind_cnx500list.csv",
            "https://archives.nseindia.com/content/indices/ind_nifty500list.csv",
            "https://nsearchives.nseindia.com/content/indices/ind_cnx500list.csv",
            "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
            "http://niftyindices.com/IndexConstituent/ind_nifty500list.csv",
            "http://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
            "http://nseindia.com/content/indices/ind_cnx500list.csv",
            "http://www.nseindia.com/content/indices/ind_cnx500list.csv",
            "http://nseindia.com/content/indices/ind_nifty500list.csv",
            "http://www.nseindia.com/content/indices/ind_nifty500list.csv",
        }
    ),
    "nifty200": frozenset(
        {
            "https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv",
            "https://niftyindices.com/IndexConstituent/ind_nifty200list.csv",
            "https://nseindia.com/content/indices/ind_nifty200list.csv",
            "https://www.nseindia.com/content/indices/ind_nifty200list.csv",
            "https://archives.nseindia.com/content/indices/ind_nifty200list.csv",
            "https://nsearchives.nseindia.com/content/indices/ind_nifty200list.csv",
            "http://niftyindices.com/IndexConstituent/ind_nifty200list.csv",
            "http://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv",
            "http://nseindia.com/content/indices/ind_nifty200list.csv",
            "http://www.nseindia.com/content/indices/ind_nifty200list.csv",
        }
    ),
}
ARCHIVE_ORIGINALS: Final = frozenset(
    {
        "www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
        "www.nseindia.com/content/indices/ind_cnx500list.csv",
        "www.nseindia.com/content/indices/ind_nifty500list.csv",
        "archives.nseindia.com/content/indices/ind_cnx500list.csv",
        "archives.nseindia.com/content/indices/ind_nifty500list.csv",
        "nsearchives.nseindia.com/content/indices/ind_cnx500list.csv",
        "nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
    }
)
SAME_SESSION_URL: Final = (
    "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
)
MONTHLY_STATUSES: Final = frozenset(
    {
        "full_dated_report",
        "invalid_report",
        "archive_without_nifty500_report",
        "http_404",
        "ambiguous_archive_member",
    }
)
MONTHLY_RECEIPT_KEYS: Final = frozenset(
    {
        "source",
        "month",
        "retrieved_at",
        "http_status",
        "http_evidence",
        "origin_last_modified_at",
        "status",
        "archive_member",
        "zip_member_timestamp",
        "archive_sha256",
        "pdf_sha256",
        "report_as_of",
        "symbols",
        "weights_sum",
        "embedded_pdf_times",
        "error",
        "members",
    }
)
MONTH_ABBRS: Final = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
DIXON_EVIDENCE_DIR: Final = "official-dixon-successor"
DIXON_ISSUER_PREFIX: Final = "issuer-record-date"
DIXON_CIRCULAR_PREFIX: Final = "mse-isin-circular"
DIXON_ISSUER_URL: Final = (
    "https://nsearchives.nseindia.com/corporate/"
    "DIXON_08032021162220_IntimationofRecordDate.pdf"
)
DIXON_CIRCULAR_URL: Final = (
    "https://www.msei.in/SX-Content/Circulars/2021/March/Circular-10209.pdf"
)
DIXON_EXPECTED: Final = {
    "symbol": "DIXON",
    "company_name": "Dixon Technologies (India) Ltd.",
    "predecessor_isin": "INE935N01012",
    "successor_isin": "INE935N01020",
    "reason": "FACE_VALUE_SPLIT_1_TO_5",
    "issuer_filing_date": date(2021, 3, 8),
    "record_date": date(2021, 3, 19),
    "exchange_circular_date": date(2021, 3, 16),
    "ex_date": date(2021, 3, 18),
    "effective_date": date(2021, 3, 19),
}

NOTICE_SOURCE_RE: Final = re.compile(
    r"https://(?:www\.)?niftyindices\.com/Press_Release/[^/?#\s]+\.pdf\Z"
)
NOTICE_SYMBOL_RE: Final = re.compile(r"[A-Z0-9][A-Z0-9&-]{0,31}\Z")
ISIN_RE: Final = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
ROSTER_SYMBOL_RE: Final = re.compile(r"[A-Z0-9][A-Z0-9.&_-]{0,31}\Z")
SYMBOL_RE: Final = re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,63}\Z")
HASH_RE: Final = re.compile(r"[0-9a-f]{64}\Z")
CDX_RE: Final = re.compile(r"[A-Z2-7]{32}\Z")
ISO_DATE_RE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
YEAR_MONTH_RE: Final = re.compile(r"([0-9]{4})-([0-9]{2})\Z")
V2_RECEIPT_FILENAME_RE: Final = re.compile(r"([0-9]{14})-([0-9a-f]{64})\.json\Z")
V2_RAW_FILENAME_RE: Final = re.compile(r"([0-9a-f]{64})\.raw\Z")
ARCHIVE_FILENAME_RE: Final = re.compile(r"([0-9]{14})-([0-9a-f]{64})\.json\Z")
SAME_SESSION_FILENAME_RE: Final = re.compile(r"([0-9a-f]{64})\.json\Z")
DIXON_RECEIPT_FILENAME_RE: Final = re.compile(
    r"(issuer-record-date|mse-isin-circular)-([0-9a-f]{64})\.json\Z"
)
MONTHLY_SOURCE_RE: Final = re.compile(
    r"https://www\.niftyindices\.com/"
    r"Indices_-_Market_Capitalisation_and_Weightage/"
    r"indices_data(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
    r"([0-9]{4})\.zip\Z"
)
_MONTH_NAMES: Final = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}
_MONTH_WORD = (
    r"(?:January|February|March|April|May|June|July|August|September|October|"
    r"November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
)
_DATE_TOKEN_PATTERN: Final = (
    rf"(?:(?:\d{{1,2}})\s*(?:st|nd|rd|th)?\s+{_MONTH_WORD}\.?,?\s+\d{{4}}"
    rf"|{_MONTH_WORD}\.?\s+(?:\d{{1,2}})\s*(?:st|nd|rd|th)?,?\s+\d{{4}})"
)
_DATE_TOKEN_RE: Final = re.compile(rf"(?P<date>{_DATE_TOKEN_PATTERN})", re.IGNORECASE)


class IdentityError(ValueError):
    """Sanitized fail-closed validation error."""


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise IdentityError("invalid command line arguments")


def _fail(message: str) -> None:
    raise IdentityError(message)


def normalize_company_name(name: str) -> str:
    """Normalize a company name only for matching; original text is preserved."""
    if not isinstance(name, str):
        return ""
    text = unicodedata.normalize("NFKC", name).casefold()
    text = text.replace("&", " and ")
    text = re.sub(r"['’`]", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    tokens = [token for token in text.split() if token]
    while tokens and tokens[-1] in {"ltd", "limited", "pvt", "private"}:
        tokens.pop()
    return " ".join(tokens)


def _parse_aware_datetime(value: object, context: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        _fail(f"{context} timestamp invalid")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        _fail(f"{context} timestamp invalid")
    if parsed.utcoffset() is None:
        _fail(f"{context} timestamp invalid")
    return parsed.astimezone(UTC)


def _strict_date(value: object, context: str) -> date:
    if not isinstance(value, str) or ISO_DATE_RE.fullmatch(value) is None:
        _fail(f"{context} date invalid")
    try:
        return date.fromisoformat(value)
    except ValueError:
        _fail(f"{context} date invalid")


def _read_regular_file(path: Path, *, context: str, max_bytes: int) -> bytes:
    try:
        if path.is_symlink() or not path.is_file():
            _fail(f"{context} missing")
        if path.stat().st_size > max_bytes:
            _fail(f"{context} too large")
        return path.read_bytes()
    except IdentityError:
        raise
    except OSError:
        raise IdentityError(f"{context} unreadable") from None


def _require_directory(path: Path, context: str) -> bool:
    try:
        if not path.exists():
            return False
        if path.is_symlink() or not path.is_dir():
            _fail(f"{context} invalid")
        return True
    except OSError:
        raise IdentityError(f"{context} unreadable") from None


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            _fail("evidence JSON contains duplicate keys")
        result[key] = value
    return result


def _reject_nonfinite(value: str) -> Any:
    del value
    _fail("evidence JSON contains nonfinite constant")


def _load_json_object(
    raw: bytes, context: str, *, max_bytes: int = MAX_JSON_BYTES
) -> dict[str, Any]:
    if len(raw) > max_bytes:
        _fail(f"{context} too large")
    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_nonfinite,
        )
    except IdentityError:
        raise
    except (UnicodeDecodeError, ValueError):
        _fail(f"{context} invalid")
    if not isinstance(value, dict):
        _fail(f"{context} invalid")
    return value


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _digest_manifest(entries: list[dict[str, Any]]) -> str:
    return _sha256(_canonical_bytes(entries))


def _csv_bytes(header: list[str], rows: list[dict[str, str]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows([[row.get(column, "") for column in header] for row in rows])
    return buffer.getvalue().encode("utf-8")


# ---------------------------------------------------------------------------
# Bhavcopy raw sessions
# ---------------------------------------------------------------------------


def _bhavcopy_url(day: date, fmt: str) -> str:
    if fmt == "legacy":
        month = day.strftime("%b").upper()
        return (
            "https://nsearchives.nseindia.com/content/historical/EQUITIES/"
            f"{day:%Y}/{month}/cm{day:%d}{month}{day:%Y}bhav.csv.zip"
        )
    return (
        "https://nsearchives.nseindia.com/content/cm/"
        f"BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip"
    )


@dataclass(frozen=True, slots=True)
class _BhavcopySession:
    fmt: str
    day: date
    session: str
    zip_path: Path
    sidecar_path: Path
    sha256: str
    sidecar_sha256: str


def _discover_bhavcopy_sessions(root: Path) -> list[_BhavcopySession]:  # noqa: C901
    base = root / "bhavcopy-raw"
    if not base.exists():
        return []
    if base.is_symlink() or not base.is_dir():
        _fail("bhavcopy raw directory invalid")
    source = base / "source=nse-cm"
    if not source.exists():
        return []
    if source.is_symlink() or not source.is_dir():
        _fail("bhavcopy raw directory invalid")
    sessions: list[_BhavcopySession] = []
    seen_days: set[date] = set()
    for fmt in ("legacy", "udiff"):
        directory = source / f"format={fmt}"
        if not _require_directory(directory, "bhavcopy format directory"):
            continue
        try:
            entries = sorted(directory.iterdir())
        except OSError:
            _fail("bhavcopy format directory unreadable")
        for entry in entries:
            if entry.is_symlink() or not entry.is_dir():
                _fail("bhavcopy session directory invalid")
            if not entry.name.startswith("session="):
                _fail("bhavcopy session directory invalid")
            session_text = entry.name.removeprefix("session=")
            day = _strict_date(session_text, "bhavcopy session")
            if fmt == "legacy":
                if not (MIN_BHAVCOPY_SESSION <= day < UDIFF_START):
                    _fail("bhavcopy session out of range")
            elif not (UDIFF_START <= day <= MAX_BHAVCOPY_SESSION):
                _fail("bhavcopy session out of range")
            if day in seen_days:
                _fail("bhavcopy duplicate session")
            seen_days.add(day)
            try:
                files = sorted(entry.iterdir())
            except OSError:
                _fail("bhavcopy session directory unreadable")
            zip_files: list[Path] = []
            sidecar_files: list[Path] = []
            for child in files:
                if child.is_symlink() or not child.is_file():
                    _fail("bhavcopy session entry invalid")
                if re.fullmatch(r"[0-9a-f]{64}\.zip", child.name):
                    zip_files.append(child)
                elif re.fullmatch(r"[0-9a-f]{64}\.json", child.name):
                    sidecar_files.append(child)
                else:
                    _fail("bhavcopy session entry invalid")
            if len(zip_files) != 1 or len(sidecar_files) != 1:
                _fail("bhavcopy session files invalid")
            zip_path = zip_files[0]
            sidecar_path = sidecar_files[0]
            zip_sha = zip_path.name.removesuffix(".zip")
            sidecar_sha = sidecar_path.name.removesuffix(".json")
            if zip_sha != sidecar_sha:
                _fail("bhavcopy session files invalid")
            try:
                if (
                    zip_path.stat().st_size <= 0
                    or zip_path.stat().st_size > MAX_RAW_ZIP_BYTES
                ):
                    _fail("bhavcopy zip invalid")
            except OSError:
                _fail("bhavcopy zip unreadable")
            raw_sidecar = _read_regular_file(
                sidecar_path, context="bhavcopy sidecar", max_bytes=MAX_SIDECAR_BYTES
            )
            sidecar = _load_json_object(raw_sidecar, "bhavcopy sidecar")
            keys = set(sidecar)
            if keys < BHAVCOPY_SIDECAR_REQUIRED_KEYS or keys - (
                BHAVCOPY_SIDECAR_REQUIRED_KEYS | BHAVCOPY_SIDECAR_OPTIONAL_KEYS
            ):
                _fail("bhavcopy sidecar schema invalid")
            if (
                sidecar.get("schema") != BHAVCOPY_SIDECAR_SCHEMA
                or sidecar.get("format") != fmt
                or sidecar.get("session") != session_text
                or sidecar.get("sha256") != zip_sha
                or sidecar.get("url") != _bhavcopy_url(day, fmt)
            ):
                _fail("bhavcopy sidecar field mismatch")
            if "bytes" in sidecar:
                claimed_bytes = sidecar["bytes"]
                if (
                    type(claimed_bytes) is not int
                    or claimed_bytes != zip_path.stat().st_size
                ):
                    _fail("bhavcopy sidecar byte count mismatch")
            if "parser" in sidecar:
                parser = sidecar["parser"]
                if not isinstance(parser, str) or parser not in BHAVCOPY_PARSERS:
                    _fail("bhavcopy sidecar parser invalid")
            if "retrieved_at" in sidecar:
                _parse_aware_datetime(sidecar["retrieved_at"], "bhavcopy sidecar")
            sessions.append(
                _BhavcopySession(
                    fmt=fmt,
                    day=day,
                    session=session_text,
                    zip_path=zip_path,
                    sidecar_path=sidecar_path,
                    sha256=zip_sha,
                    sidecar_sha256=_sha256(raw_sidecar),
                )
            )
    sessions.sort(key=lambda item: (item.day, item.fmt))
    return sessions


def _header_indices(
    header: list[str], required: tuple[str, ...], context: str
) -> dict[str, int]:
    indices: dict[str, int] = {}
    seen: set[str] = set()
    for index, name in enumerate(header):
        if name == "":
            continue
        if name in seen:
            _fail(f"{context} header invalid")
        seen.add(name)
        indices[name] = index
    for name in required:
        if name not in indices:
            _fail(f"{context} header invalid")
    return indices


def _parse_bhavcopy_zip(  # noqa: C901
    body: bytes, *, fmt: str, session: date
) -> tuple[
    list[tuple[str, str, str | None, str | None, str]],
    int,
    int,
    int,
    Counter[str],
]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(body))
    except (zipfile.BadZipFile, OSError):
        _fail("bhavcopy zip invalid")
    with archive:
        infos = archive.infolist()
        if len(infos) != 1:
            _fail("bhavcopy zip invalid")
        info = infos[0]
        if (
            info.is_dir()
            or not info.filename.casefold().endswith(".csv")
            or info.file_size <= 0
            or info.file_size > MAX_CSV_BYTES
            or info.flag_bits & 1
            or stat.S_ISLNK(info.external_attr >> 16)
        ):
            _fail("bhavcopy zip member invalid")
        try:
            raw = archive.read(info)
        except (KeyError, OSError, RuntimeError, zipfile.BadZipFile):
            _fail("bhavcopy zip member invalid")
    if not raw or len(raw) > MAX_CSV_BYTES:
        _fail("bhavcopy zip member invalid")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        _fail("bhavcopy CSV encoding invalid")
    try:
        reader = csv.reader(io.StringIO(text, newline=""))
        header = next(reader, None)
        if header is None:
            _fail("bhavcopy CSV header invalid")
        if fmt == "legacy":
            indices = _header_indices(
                header, ("SYMBOL", "SERIES", "ISIN"), "bhavcopy legacy CSV"
            )
            sym_idx, series_idx, isin_idx = (
                indices["SYMBOL"],
                indices["SERIES"],
                indices["ISIN"],
            )
            type_idx: int | None = None
            name_idx: int | None = None
        else:
            indices = _header_indices(
                header,
                ("TckrSymb", "SctySrs", "ISIN", "FinInstrmNm"),
                "bhavcopy udiff CSV",
            )
            sym_idx, series_idx, isin_idx, name_idx = (
                indices["TckrSymb"],
                indices["SctySrs"],
                indices["ISIN"],
                indices["FinInstrmNm"],
            )
            type_idx = indices.get("FinInstrmTp")
        max_required = max(
            value
            for value in (sym_idx, series_idx, isin_idx, type_idx, name_idx)
            if value is not None
        )
        rows: list[tuple[str, str, str | None, str | None, str]] = []
        series_counts: Counter[str] = Counter()
        blank_isin = 0
        invalid_isin = 0
        missing_name = 0
        for row in reader:
            if not row:
                _fail("bhavcopy row invalid")
            if len(row) <= max_required:
                _fail("bhavcopy row invalid")
            series = row[series_idx].strip()
            if series not in {"EQ", "BE"}:
                continue
            if fmt == "udiff" and type_idx is not None:
                instrument_type = row[type_idx].strip()
                if instrument_type and instrument_type != "STK":
                    continue
            symbol = row[sym_idx].strip()
            if SYMBOL_RE.fullmatch(symbol) is None:
                _fail("bhavcopy row invalid")
            raw_isin = row[isin_idx].strip()
            if not raw_isin:
                isin: str | None = None
                isin_state = "BLANK"
                blank_isin += 1
            elif ISIN_RE.fullmatch(raw_isin) is not None:
                isin = raw_isin
                isin_state = "OK"
            else:
                isin = None
                isin_state = "INVALID"
                invalid_isin += 1
            name: str | None = None
            if fmt == "udiff":
                raw_name = row[name_idx].strip() if name_idx is not None else ""
                if raw_name:
                    name = raw_name
                else:
                    missing_name += 1
            else:
                missing_name += 1
            rows.append((symbol, series, isin, name, isin_state))
            series_counts[series] += 1
    except csv.Error:
        _fail("bhavcopy CSV invalid")
    return rows, blank_isin, invalid_isin, missing_name, series_counts


# ---------------------------------------------------------------------------
# Official dated constituent roster captures
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _RosterObservation:
    date: date
    symbol: str
    series: str
    isin: str
    company_name: str
    industry: str
    index: str
    family: str
    digest: str


@dataclass(slots=True)
class _RosterLoad:
    observations: list[_RosterObservation] = field(default_factory=list)
    captures: list[dict[str, Any]] = field(default_factory=list)


def _decode_roster_body(body: bytes, context: str) -> bytes:
    if len(body) > MAX_ROSTER_BYTES:
        _fail(f"{context} roster too large")
    if body[:2] != b"\x1f\x8b":
        return body
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(body)) as archive:
            decoded = archive.read(MAX_ROSTER_BYTES + 1)
    except (OSError, EOFError, ValueError):
        _fail(f"{context} roster gzip invalid")
    if len(decoded) > MAX_ROSTER_BYTES:
        _fail(f"{context} roster too large")
    return decoded


def _parse_roster_rows(  # noqa: C901
    body: bytes, *, index: str, context: str
) -> list[tuple[str, str, str, str, str]]:
    if index not in ROSTER_BOUNDS:
        _fail(f"{context} roster index invalid")
    raw = _decode_roster_body(body, context)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        _fail(f"{context} roster encoding invalid")
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error:
        _fail(f"{context} roster CSV invalid")

    def blank(row: list[str]) -> bool:
        return not row or (len(row) == 1 and row[0] == "")

    header_index: int | None = None
    for position, row in enumerate(rows[:5]):
        if tuple(row) == ROSTER_HEADER:
            header_index = position
            break
    if header_index is None:
        _fail(f"{context} roster header invalid")
    title_seen = False
    for row in rows[:header_index]:
        if blank(row):
            continue
        if len(row) != 1:
            _fail(f"{context} roster preamble invalid")
        title = row[0]
        if not title.isascii():
            _fail(f"{context} roster preamble invalid")
        match = ROSTER_TITLE_RE.fullmatch(title.strip())
        if match is None:
            _fail(f"{context} roster preamble invalid")
        alias = match.group(1).strip().casefold()
        if alias not in ROSTER_TITLE_ALIASES[index]:
            _fail(f"{context} roster title mismatch")
        if title_seen:
            _fail(f"{context} roster preamble invalid")
        title_seen = True
    data = rows[header_index + 1 :]
    while data and blank(data[0]):
        data.pop(0)
    while data and blank(data[-1]):
        data.pop()
    if any(blank(row) for row in data):
        _fail(f"{context} roster interior blank row")
    parsed: list[tuple[str, str, str, str, str]] = []
    symbols: set[str] = set()
    isins: set[str] = set()
    for row in data:
        if len(row) != 5:
            _fail(f"{context} roster row invalid")
        company, industry, symbol, series, isin = row
        if (
            not company.strip()
            or not industry.strip()
            or ROSTER_SYMBOL_RE.fullmatch(symbol) is None
            or series not in {"EQ", "BE", "RR"}
            or ISIN_RE.fullmatch(isin) is None
            or symbol in symbols
            or isin in isins
        ):
            _fail(f"{context} roster row invalid")
        symbols.add(symbol)
        isins.add(isin)
        parsed.append((company.strip(), industry.strip(), symbol, series, isin))
    low, high = ROSTER_BOUNDS[index]
    if not low <= len(parsed) <= high:
        _fail(f"{context} roster row count invalid")
    return parsed


def _load_v2_captures(root: Path) -> _RosterLoad:  # noqa: C901
    load = _RosterLoad()
    base = root / "universe_snapshots" / "official-membership-captures-v2"
    if not _require_directory(base, "v2 capture directory"):
        return load
    try:
        entries = sorted(base.iterdir())
    except OSError:
        _fail("v2 capture directory unreadable")
    for entry in entries:
        if entry.name not in INDEXES or entry.is_symlink() or not entry.is_dir():
            _fail("v2 capture directory invalid")
    for index in sorted(INDEXES):
        directory = base / index
        if not _require_directory(directory, "v2 capture directory"):
            continue
        try:
            files = sorted(directory.iterdir())
        except OSError:
            _fail("v2 capture directory unreadable")
        receipt_paths: list[Path] = []
        raw_names: set[str] = set()
        for entry in files:
            if entry.is_symlink() or not entry.is_file():
                _fail("v2 capture directory invalid")
            if V2_RECEIPT_FILENAME_RE.fullmatch(entry.name):
                receipt_paths.append(entry)
            elif V2_RAW_FILENAME_RE.fullmatch(entry.name):
                raw_names.add(entry.name)
            else:
                _fail("v2 capture directory invalid")
        referenced: set[str] = set()
        for path in receipt_paths:
            raw_receipt = _read_regular_file(
                path, context="v2 capture receipt", max_bytes=MAX_SIDECAR_BYTES
            )
            receipt_sha = _sha256(raw_receipt)
            payload = _load_json_object(raw_receipt, "v2 capture receipt")
            expected_keys = {
                "schema",
                "index",
                "original",
                "archived_url",
                "captured_at",
                "cdx_sha1_base32",
                "memento_datetime",
                "body_sha256",
                "raw_filename",
                "official_constituents",
            }
            filename_match = V2_RECEIPT_FILENAME_RE.fullmatch(path.name)
            if (
                set(payload) != expected_keys
                or payload.get("schema") != "official-membership-capture@v1"
                or payload.get("index") != index
                or filename_match is None
            ):
                _fail("v2 capture receipt invalid")
            body_sha = payload.get("body_sha256")
            cdx = payload.get("cdx_sha1_base32")
            if (
                not isinstance(body_sha, str)
                or HASH_RE.fullmatch(body_sha) is None
                or not isinstance(cdx, str)
                or CDX_RE.fullmatch(cdx) is None
            ):
                _fail("v2 capture receipt invalid")
            captured = _parse_aware_datetime(payload.get("captured_at"), "v2 capture")
            stamp = captured.strftime("%Y%m%d%H%M%S")
            if filename_match.group(1) != stamp or filename_match.group(2) != body_sha:
                _fail("v2 capture receipt filename invalid")
            original = payload.get("original")
            if not isinstance(original, str) or original not in V2_ORIGINS[index]:
                _fail("v2 capture source invalid")
            locator = original.split("://", 1)[1]
            expected_archived = f"https://web.archive.org/web/{stamp}id_/{locator}"
            if payload.get("archived_url") != expected_archived:
                _fail("v2 capture archive URL invalid")
            memento_raw = payload.get("memento_datetime")
            if not isinstance(memento_raw, str):
                _fail("v2 capture memento invalid")
            try:
                memento = parsedate_to_datetime(memento_raw)
            except (TypeError, ValueError):
                _fail("v2 capture memento invalid")
            if (
                memento is None
                or memento.utcoffset() is None
                or memento.astimezone(UTC) != captured
            ):
                _fail("v2 capture memento mismatch")
            raw_name = payload.get("raw_filename")
            if (
                not isinstance(raw_name, str)
                or raw_name != f"{body_sha}.raw"
                or raw_name not in raw_names
            ):
                _fail("v2 capture raw invalid")
            raw_bytes = _read_regular_file(
                directory / raw_name,
                context="v2 capture raw",
                max_bytes=MAX_ROSTER_BYTES,
            )
            if _sha256(raw_bytes) != body_sha:
                _fail("v2 capture digest mismatch")
            cdx_computed = base64.b32encode(
                hashlib.sha1(raw_bytes, usedforsecurity=False).digest()
            ).decode()
            if cdx_computed != cdx:
                _fail("v2 capture CDX mismatch")
            roster = _parse_roster_rows(raw_bytes, index=index, context="v2 capture")
            official_count = payload.get("official_constituents")
            if type(official_count) is not int or official_count != len(roster):
                _fail("v2 capture constituent count invalid")
            referenced.add(raw_name)
            capture_date = captured.astimezone(IST).date()
            for company, industry, symbol, series, isin in roster:
                load.observations.append(
                    _RosterObservation(
                        date=capture_date,
                        symbol=symbol,
                        series=series,
                        isin=isin,
                        company_name=company,
                        industry=industry,
                        index=index,
                        family="v2",
                        digest=body_sha,
                    )
                )
            load.captures.append(
                {
                    "family": "v2",
                    "index": index,
                    "date": capture_date.isoformat(),
                    "content_sha256": body_sha,
                    "receipt_sha256": receipt_sha,
                    "row_count": len(roster),
                }
            )
        if raw_names != referenced:
            _fail("v2 capture raw orphan")
    return load


def _load_archive_captures(root: Path) -> _RosterLoad:  # noqa: C901
    load = _RosterLoad()
    directory = root / "universe_snapshots" / "official-nifty500-archive"
    if not _require_directory(directory, "archive capture directory"):
        return load
    try:
        entries = sorted(directory.iterdir())
    except OSError:
        _fail("archive capture directory unreadable")
    for entry in entries:
        if entry.is_symlink():
            _fail("archive capture directory invalid")
    receipt_paths = [
        entry
        for entry in entries
        if entry.name.startswith("2") and entry.name.endswith(".json")
    ]
    required = {
        "original",
        "archived_url",
        "captured_at",
        "cdx_sha1_base32",
        "memento_datetime",
        "body_sha256",
        "official_constituents",
    }
    for path in receipt_paths:
        if path.is_symlink() or not path.is_file():
            _fail("archive capture receipt invalid")
        raw_receipt = _read_regular_file(
            path, context="archive capture receipt", max_bytes=MAX_SIDECAR_BYTES
        )
        receipt_sha = _sha256(raw_receipt)
        payload = _load_json_object(raw_receipt, "archive capture receipt")
        if not required <= set(payload) or set(payload) - (required | {"raw_filename"}):
            _fail("archive capture receipt schema invalid")
        body_sha = payload.get("body_sha256")
        cdx = payload.get("cdx_sha1_base32")
        filename_match = ARCHIVE_FILENAME_RE.fullmatch(path.name)
        if (
            not isinstance(body_sha, str)
            or HASH_RE.fullmatch(body_sha) is None
            or not isinstance(cdx, str)
            or CDX_RE.fullmatch(cdx) is None
            or filename_match is None
        ):
            _fail("archive capture receipt invalid")
        captured = _parse_aware_datetime(payload.get("captured_at"), "archive capture")
        stamp = captured.strftime("%Y%m%d%H%M%S")
        if filename_match.group(1) != stamp or filename_match.group(2) != body_sha:
            _fail("archive capture receipt filename invalid")
        memento_raw = payload.get("memento_datetime")
        if not isinstance(memento_raw, str):
            _fail("archive capture memento invalid")
        try:
            memento = parsedate_to_datetime(memento_raw)
        except (TypeError, ValueError):
            _fail("archive capture memento invalid")
        if (
            memento is None
            or memento.utcoffset() is None
            or memento.astimezone(UTC) != captured
        ):
            _fail("archive capture memento mismatch")
        original = payload.get("original")
        if not isinstance(original, str):
            _fail("archive capture source invalid")
        try:
            parsed_original = urlsplit(original)
        except ValueError:
            _fail("archive capture source invalid")
        locator = f"{parsed_original.netloc}{parsed_original.path}"
        if (
            parsed_original.scheme not in {"http", "https"}
            or locator not in ARCHIVE_ORIGINALS
            or parsed_original.query
            or parsed_original.fragment
        ):
            _fail("archive capture source invalid")
        expected_prefix = f"https://web.archive.org/web/{stamp}id_/"
        archived_url = payload.get("archived_url")
        if not isinstance(archived_url, str) or archived_url not in {
            expected_prefix + locator,
            expected_prefix + original,
        }:
            _fail("archive capture archive URL invalid")
        raw_name = payload.get("raw_filename")
        valid_names = {
            f"{body_sha}.raw",
            f"{body_sha}.csv",
            f"{body_sha}.gz",
        }
        if raw_name is not None:
            if not isinstance(raw_name, str) or raw_name not in valid_names:
                _fail("archive capture raw invalid")
            candidates = [directory / raw_name]
        else:
            candidates = [directory / name for name in sorted(valid_names)]
        raw_path = next(
            (candidate for candidate in candidates if candidate.exists()),
            None,
        )
        if raw_path is None:
            _fail("archive capture raw missing")
        raw_bytes = _read_regular_file(
            raw_path, context="archive capture raw", max_bytes=MAX_ROSTER_BYTES
        )
        if _sha256(raw_bytes) != body_sha:
            _fail("archive capture digest mismatch")
        cdx_computed = base64.b32encode(
            hashlib.sha1(raw_bytes, usedforsecurity=False).digest()
        ).decode()
        if cdx_computed != cdx:
            _fail("archive capture CDX mismatch")
        roster = _parse_roster_rows(
            raw_bytes, index="nifty500", context="archive capture"
        )
        official_count = payload.get("official_constituents")
        if type(official_count) is not int or official_count != len(roster):
            _fail("archive capture constituent count invalid")
        capture_date = captured.astimezone(IST).date()
        for company, industry, symbol, series, isin in roster:
            load.observations.append(
                _RosterObservation(
                    date=capture_date,
                    symbol=symbol,
                    series=series,
                    isin=isin,
                    company_name=company,
                    industry=industry,
                    index="nifty500",
                    family="archived",
                    digest=body_sha,
                )
            )
        load.captures.append(
            {
                "family": "archived",
                "index": "nifty500",
                "date": capture_date.isoformat(),
                "content_sha256": body_sha,
                "receipt_sha256": receipt_sha,
                "row_count": len(roster),
            }
        )
    return load


def _load_same_session_captures(root: Path) -> _RosterLoad:  # noqa: C901
    load = _RosterLoad()
    directory = root / "universe_snapshots" / "same-session-nifty500"
    if not _require_directory(directory, "same-session directory"):
        return load
    try:
        entries = sorted(directory.glob("*.json"))
    except OSError:
        _fail("same-session directory unreadable")
    required = {
        "schema",
        "session",
        "retrieved_at",
        "nifty500_source_url",
        "nifty500_source_csv_base64",
        "nifty500_source_sha256",
    }
    for path in entries:
        if path.is_symlink() or not path.is_file():
            _fail("same-session capture invalid")
        filename_match = SAME_SESSION_FILENAME_RE.fullmatch(path.name)
        if filename_match is None:
            _fail("same-session capture filename invalid")
        raw_file = _read_regular_file(
            path, context="same-session capture", max_bytes=MAX_SIDECAR_BYTES
        )
        receipt_sha = _sha256(raw_file)
        if receipt_sha != filename_match.group(1):
            _fail("same-session capture digest mismatch")
        payload = _load_json_object(raw_file, "same-session capture")
        if set(payload) != required:
            _fail("same-session capture schema invalid")
        if (
            payload["schema"] != "same-session-nifty500-source@v1"
            or payload["nifty500_source_url"] != SAME_SESSION_URL
        ):
            _fail("same-session capture schema invalid")
        encoded = payload["nifty500_source_csv_base64"]
        if not isinstance(encoded, str) or len(encoded) > 2_000_000:
            _fail("same-session capture base64 invalid")
        try:
            csv_bytes = base64.b64decode(encoded, validate=True)
        except (TypeError, ValueError):
            _fail("same-session capture base64 invalid")
        if len(csv_bytes) > MAX_ROSTER_BYTES:
            _fail("same-session capture body too large")
        source_sha = payload["nifty500_source_sha256"]
        if (
            not isinstance(source_sha, str)
            or HASH_RE.fullmatch(source_sha) is None
            or _sha256(csv_bytes) != source_sha
        ):
            _fail("same-session capture digest mismatch")
        roster = _parse_roster_rows(
            csv_bytes, index="nifty500", context="same-session capture"
        )
        retrieved = _parse_aware_datetime(
            payload["retrieved_at"], "same-session capture"
        )
        session_day = _strict_date(payload["session"], "same-session capture")
        if retrieved.astimezone(IST).date() != session_day:
            _fail("same-session capture session mismatch")
        for company, industry, symbol, series, isin in roster:
            load.observations.append(
                _RosterObservation(
                    date=session_day,
                    symbol=symbol,
                    series=series,
                    isin=isin,
                    company_name=company,
                    industry=industry,
                    index="nifty500",
                    family="same_session",
                    digest=source_sha,
                )
            )
        load.captures.append(
            {
                "family": "same_session",
                "index": "nifty500",
                "date": session_day.isoformat(),
                "content_sha256": source_sha,
                "receipt_sha256": receipt_sha,
                "row_count": len(roster),
            }
        )
    return load


def _load_official_rosters(root: Path) -> _RosterLoad:
    combined = _RosterLoad()
    for load in (
        _load_v2_captures(root),
        _load_archive_captures(root),
        _load_same_session_captures(root),
    ):
        combined.observations.extend(load.observations)
        combined.captures.extend(load.captures)
    return combined


# ---------------------------------------------------------------------------
# Validated symbol-only monthly report receipts
# ---------------------------------------------------------------------------


def _load_monthly_receipts(root: Path) -> dict[str, Any]:  # noqa: C901
    directory = root / "universe_snapshots" / "official-nifty500-monthly"
    empty = {
        "receipt_count": 0,
        "full_dated_symbol_only_count": 0,
        "by_status": {},
        "digest": _digest_manifest([]),
    }
    if not _require_directory(directory, "monthly report directory"):
        return empty
    try:
        entries = sorted(directory.glob("????-??.json"))
    except OSError:
        _fail("monthly report directory unreadable")
    records: list[dict[str, Any]] = []
    by_status: Counter[str] = Counter()
    full_count = 0
    for path in entries:
        if path.is_symlink() or not path.is_file():
            _fail("monthly report receipt invalid")
        month = path.stem
        match = YEAR_MONTH_RE.fullmatch(month)
        if match is None or not 1 <= int(match.group(2)) <= 12:
            _fail("monthly report receipt filename invalid")
        raw = _read_regular_file(
            path, context="monthly report receipt", max_bytes=MAX_SIDECAR_BYTES
        )
        receipt_sha = _sha256(raw)
        payload = _load_json_object(raw, "monthly report receipt")
        if set(payload) - MONTHLY_RECEIPT_KEYS:
            _fail("monthly report receipt schema invalid")
        if payload.get("month") != month:
            _fail("monthly report receipt month mismatch")
        source = payload.get("source")
        if not isinstance(source, str):
            _fail("monthly report receipt source invalid")
        source_match = MONTHLY_SOURCE_RE.fullmatch(source)
        if (
            source_match is None
            or int(source_match.group(2)) != int(match.group(1))
            or MONTH_ABBRS[int(match.group(2)) - 1] != source_match.group(1)
        ):
            _fail("monthly report receipt source invalid")
        _parse_aware_datetime(payload.get("retrieved_at"), "monthly report receipt")
        status = payload.get("status")
        http_status = payload.get("http_status")
        if status not in MONTHLY_STATUSES:
            _fail("monthly report receipt status invalid")
        if (
            type(http_status) is not int
            or not 100 <= http_status <= 599
            or (status == "http_404" and http_status != 404)
            or (status != "http_404" and http_status != 200)
        ):
            _fail("monthly report receipt status invalid")
        if "http_evidence" in payload and not isinstance(
            payload["http_evidence"], dict
        ):
            _fail("monthly report receipt schema invalid")
        if "origin_last_modified_at" in payload:
            _parse_aware_datetime(
                payload["origin_last_modified_at"], "monthly report receipt"
            )
        if "archive_member" in payload and (
            not isinstance(payload["archive_member"], str)
            or not payload["archive_member"].strip()
        ):
            _fail("monthly report receipt schema invalid")
        if "zip_member_timestamp" in payload:
            timestamp = payload["zip_member_timestamp"]
            if (
                not isinstance(timestamp, list)
                or len(timestamp) != 6
                or any(type(item) is not int for item in timestamp)
            ):
                _fail("monthly report receipt schema invalid")
        if "embedded_pdf_times" in payload and (
            not isinstance(payload["embedded_pdf_times"], list)
            or any(not isinstance(item, str) for item in payload["embedded_pdf_times"])
        ):
            _fail("monthly report receipt schema invalid")
        if "error" in payload and not isinstance(payload["error"], str):
            _fail("monthly report receipt schema invalid")
        if "members" in payload and (
            not isinstance(payload["members"], list)
            or any(not isinstance(item, str) for item in payload["members"])
        ):
            _fail("monthly report receipt schema invalid")
        for key in ("pdf_sha256", "archive_sha256"):
            if key in payload:
                value = payload[key]
                if not isinstance(value, str) or HASH_RE.fullmatch(value) is None:
                    _fail("monthly report receipt hash invalid")
        symbols_sha = ""
        if status == "full_dated_report":
            if "pdf_sha256" not in payload or "archive_sha256" not in payload:
                _fail("monthly report receipt schema invalid")
            report_as_of = _strict_date(
                payload.get("report_as_of"), "monthly report receipt"
            )
            if (report_as_of.year, report_as_of.month) != (
                int(match.group(1)),
                int(match.group(2)),
            ):
                _fail("monthly report receipt date mismatch")
            symbols = payload.get("symbols")
            if (
                not isinstance(symbols, list)
                or not 495 <= len(symbols) <= 510
                or any(
                    not isinstance(symbol, str) or SYMBOL_RE.fullmatch(symbol) is None
                    for symbol in symbols
                )
                or len(set(symbols)) != len(symbols)
            ):
                _fail("monthly report receipt symbols invalid")
            weights_sum = payload.get("weights_sum")
            if (
                isinstance(weights_sum, bool)
                or not isinstance(weights_sum, (int, float))
                or not math.isfinite(float(weights_sum))
                or not 97 <= float(weights_sum) <= 103
            ):
                _fail("monthly report receipt weights invalid")
            symbols_sha = _sha256(_canonical_bytes(sorted(symbols)))
            full_count += 1
        elif "pdf_sha256" not in payload:
            if status == "invalid_report" and (
                not isinstance(payload.get("error"), str)
                or not payload["error"].strip()
            ):
                _fail("monthly report receipt schema invalid")
        if "pdf_sha256" in payload:
            pdf_sha = payload["pdf_sha256"]
            if not isinstance(pdf_sha, str):
                _fail("monthly report receipt hash invalid")
            pdf_bytes = _read_regular_file(
                directory / f"{pdf_sha}.pdf",
                context="monthly report PDF",
                max_bytes=MAX_PDF_BYTES,
            )
            if _sha256(pdf_bytes) != pdf_sha or not pdf_bytes.startswith(b"%PDF-"):
                _fail("monthly report PDF mismatch")
        by_status[str(status)] += 1
        records.append(
            {
                "month": month,
                "status": status,
                "receipt_sha256": receipt_sha,
                "pdf_sha256": payload.get("pdf_sha256"),
                "symbols_sha256": symbols_sha,
            }
        )
    records.sort(key=lambda item: item["month"])
    return {
        "receipt_count": len(records),
        "full_dated_symbol_only_count": full_count,
        "by_status": {key: by_status[key] for key in sorted(by_status)},
        "digest": _digest_manifest(records),
    }


# ---------------------------------------------------------------------------
# Released membership notice inputs
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class _NoticeInputs:
    v2_row_count: int
    v2_sha256: str
    pre_rows: list[dict[str, str]]
    pre_sha256: str
    pre_by_resolution: dict[str, int]
    pre_unresolved_by_year: dict[str, int]
    pre_unresolved_count: int


def _read_notice_csv(path: Path, context: str) -> list[list[str]]:
    raw = _read_regular_file(path, context=context, max_bytes=MAX_NOTICE_BYTES)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        _fail(f"{context} encoding invalid")
    try:
        return list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error:
        _fail(f"{context} CSV invalid")


def _validate_v2_notice_row(row: list[str]) -> tuple[str, ...]:
    if len(row) != len(NOTICE_HEADER):
        _fail("membership notice v2 row invalid")
    index, published_raw, effective_raw, state_change, symbol, source, line = row
    published = _strict_date(published_raw, "membership notice v2")
    effective = _strict_date(effective_raw, "membership notice v2")
    if (
        index not in INDEXES
        or state_change not in NOTICE_CHANGES
        or (published >= effective and not state_change.startswith("cancel_"))
        or NOTICE_SYMBOL_RE.fullmatch(symbol) is None
        or NOTICE_SOURCE_RE.fullmatch(source) is None
        or (line != "" and re.fullmatch(r"[0-9]+", line) is None)
    ):
        _fail("membership notice v2 row invalid")
    return tuple(row)


def _validate_pre2015_row(row: list[str]) -> dict[str, str]:
    if len(row) != len(PRE2015_HEADER):
        _fail("pre-2015 extraction row invalid")
    (
        index,
        published_raw,
        effective_raw,
        state_change,
        symbol,
        company,
        source,
        line,
        resolution,
    ) = row
    published = _strict_date(published_raw, "pre-2015 extraction")
    effective = _strict_date(effective_raw, "pre-2015 extraction")
    if (
        index not in INDEXES
        or state_change not in NOTICE_CHANGES
        or (published >= effective and not state_change.startswith("cancel_"))
        or not (PRE2015_START <= published <= PRE2015_END)
        or NOTICE_SOURCE_RE.fullmatch(source) is None
        or (line != "" and re.fullmatch(r"[0-9]+", line) is None)
        or not company
        or resolution not in PRE2015_RESOLUTIONS
    ):
        _fail("pre-2015 extraction row invalid")
    if resolution == "UNRESOLVED_SYMBOL":
        if symbol != "":
            _fail("pre-2015 extraction row invalid")
    elif NOTICE_SYMBOL_RE.fullmatch(symbol) is None:
        _fail("pre-2015 extraction row invalid")
    return dict(zip(PRE2015_HEADER, row, strict=True))


def _load_notice_inputs(v2_path: Path, pre_path: Path) -> _NoticeInputs:
    v2_raw = _read_regular_file(
        v2_path, context="membership notice v2 input", max_bytes=MAX_NOTICE_BYTES
    )
    v2_sha = _sha256(v2_raw)
    v2_rows = _read_notice_csv(v2_path, "membership notice v2 input")
    if not v2_rows or v2_rows[0] != NOTICE_HEADER:
        _fail("membership notice v2 header invalid")
    v2_seen: set[tuple[str, ...]] = set()
    for row in v2_rows[1:]:
        validated = _validate_v2_notice_row(row)
        identity = validated[:5] + (
            validated[5].replace(
                "https://niftyindices.com/", "https://www.niftyindices.com/", 1
            ),
        )
        if identity in v2_seen:
            _fail("membership notice v2 duplicate row")
        v2_seen.add(identity)
    pre_raw = _read_regular_file(
        pre_path, context="pre-2015 notice input", max_bytes=MAX_NOTICE_BYTES
    )
    pre_sha = _sha256(pre_raw)
    pre_rows_raw = _read_notice_csv(pre_path, "pre-2015 notice input")
    if not pre_rows_raw or pre_rows_raw[0] != PRE2015_HEADER:
        _fail("pre-2015 notice header invalid")
    pre_rows: list[dict[str, str]] = []
    pre_seen: set[tuple[str, ...]] = set()
    by_resolution: Counter[str] = Counter()
    unresolved_by_year: Counter[str] = Counter()
    unresolved_count = 0
    for row in pre_rows_raw[1:]:
        validated = _validate_pre2015_row(row)
        identity = tuple(row)
        if identity in pre_seen:
            _fail("pre-2015 notice duplicate row")
        pre_seen.add(identity)
        pre_rows.append(validated)
        resolution = validated["resolution"]
        by_resolution[resolution] += 1
        if resolution == "UNRESOLVED_SYMBOL":
            unresolved_count += 1
            year = validated["published"][:4]
            unresolved_by_year[year] += 1
    return _NoticeInputs(
        v2_row_count=len(v2_rows) - 1,
        v2_sha256=v2_sha,
        pre_rows=pre_rows,
        pre_sha256=pre_sha,
        pre_by_resolution={key: by_resolution[key] for key in sorted(by_resolution)},
        pre_unresolved_by_year={
            key: unresolved_by_year[key] for key in sorted(unresolved_by_year)
        },
        pre_unresolved_count=unresolved_count,
    )


# ---------------------------------------------------------------------------
# Explicit official Dixon succession evidence
# ---------------------------------------------------------------------------


def _extract_pdf_text(path: Path) -> str | None:  # noqa: C901
    if path.is_symlink() or not path.is_file():
        return None
    executable = shutil.which("pdftotext")
    if executable is None:
        return None
    try:
        with tempfile.TemporaryFile() as output_file:
            process = subprocess.Popen(  # noqa: S603 - fixed installed parser flags
                [
                    executable,
                    "-layout",
                    "-enc",
                    "UTF-8",
                    str(path),
                    "-",
                ],
                stdin=subprocess.DEVNULL,
                stdout=output_file,
                stderr=subprocess.DEVNULL,
            )
            deadline = time.monotonic() + PDFTOTEXT_TIMEOUT_SECONDS
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    process.kill()
                    process.wait()
                    return None
                try:
                    process.wait(timeout=min(0.05, remaining))
                    break
                except subprocess.TimeoutExpired:
                    if os.fstat(output_file.fileno()).st_size > MAX_TEXT_BYTES:
                        process.kill()
                        process.wait()
                        return None
            if process.returncode != 0:
                return None
            size = os.fstat(output_file.fileno()).st_size
            if size > MAX_TEXT_BYTES or size <= 0:
                return None
            output_file.seek(0)
            raw = output_file.read(MAX_TEXT_BYTES + 1)
    except OSError:
        return None
    if len(raw) > MAX_TEXT_BYTES:
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not text.strip():
        return None
    return text


def _normalize_pdf_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).replace("\u00a0", " ")
    return re.sub(r"\s+", " ", normalized).strip()


def _parse_date_token_text(token: str) -> date | None:
    value = token.strip().rstrip(".,;")
    match = re.fullmatch(
        r"([0-9]{1,2})\s*(?:st|nd|rd|th)?\s+([A-Za-z]+)\.?,?\s+([0-9]{4})",
        value,
        re.IGNORECASE,
    )
    if match is not None:
        day_text, month_text, year_text = match.groups()
    else:
        match = re.fullmatch(
            r"([A-Za-z]+)\.?\s+([0-9]{1,2})\s*(?:st|nd|rd|th)?,?\s+([0-9]{4})",
            value,
            re.IGNORECASE,
        )
        if match is None:
            return None
        month_text, day_text, year_text = match.groups()
    month = _MONTH_NAMES.get(month_text.rstrip(".").casefold())
    if month is None:
        return None
    try:
        return date(int(year_text), month, int(day_text))
    except ValueError:
        return None


def _first_labeled_date(
    text: str, label_pattern: str, context: str
) -> tuple[date, str]:
    match = re.search(
        rf"(?<![A-Za-z])(?:{label_pattern})\s*[:\-]\s*(?P<date>{_DATE_TOKEN_PATTERN})",
        text,
        re.IGNORECASE,
    )
    if match is None:
        _fail(f"dixon {context} date unavailable")
    parsed = _parse_date_token_text(match.group("date"))
    if parsed is None:
        _fail(f"dixon {context} date invalid")
    return parsed, match.group(0)


def _sentence_containing(text: str, start: int, end: int) -> str:
    previous = text.rfind(". ", 0, start)
    sentence_start = previous + 2 if previous >= 0 else 0
    next_period = text.find(".", end)
    sentence_end = next_period + 1 if next_period >= 0 else len(text)
    return text[sentence_start:sentence_end].strip()


def _parse_dixon_issuer_text(text: str) -> dict[str, Any]:
    normalized = _normalize_pdf_text(text)
    if not re.search(
        r"Dixon\s+Technologies\s*\(India\)\s*Ltd\.?", normalized, re.IGNORECASE
    ):
        _fail("dixon issuer company mismatch")
    if re.search(r"\bDIXON\b", normalized) is None:
        _fail("dixon issuer symbol mismatch")
    filing_date, filing_wording = _first_labeled_date(
        normalized, "Date", "issuer filing"
    )
    if filing_date != DIXON_EXPECTED["issuer_filing_date"]:
        _fail("dixon issuer filing date mismatch")
    record_match = re.search(
        rf"Record\s*Date[^.]{{0,240}}?(?P<date>{_DATE_TOKEN_PATTERN})",
        normalized,
        re.IGNORECASE,
    )
    if record_match is None:
        _fail("dixon issuer record date unavailable")
    record_date = _parse_date_token_text(record_match.group("date"))
    if record_date != DIXON_EXPECTED["record_date"]:
        _fail("dixon issuer record date mismatch")
    if (
        re.search(
            r"sub[\s-]*divi\s*sion|stock\s+split|split", normalized, re.IGNORECASE
        )
        is None
        or re.search(r"\b1\s*:\s*5\b", normalized) is None
        or re.search(r"Rs\.?\s*10\b", normalized, re.IGNORECASE) is None
        or re.search(r"Rs\.?\s*2\b", normalized, re.IGNORECASE) is None
        or re.search(r"\bfive\b|\b5\b", normalized, re.IGNORECASE) is None
    ):
        _fail("dixon issuer split terms mismatch")
    return {
        "filing_date": filing_date,
        "filing_wording": filing_wording,
        "record_date": record_date,
        "record_wording": record_match.group(0),
    }


def _parse_dixon_circular_text(text: str) -> dict[str, Any]:  # noqa: C901
    normalized = _normalize_pdf_text(text)
    if not re.search(
        r"Dixon\s+Technologies\s*\(India\)\s+Limited", normalized, re.IGNORECASE
    ):
        _fail("dixon circular company mismatch")
    if re.search(r"\bDIXON\b", normalized) is None:
        _fail("dixon circular symbol mismatch")
    circular_date, _date_wording = _first_labeled_date(normalized, "Date", "circular")
    if circular_date != DIXON_EXPECTED["exchange_circular_date"]:
        _fail("dixon circular date mismatch")
    isins = re.findall(r"(?<![A-Z0-9])[A-Z]{2}[A-Z0-9]{9}[0-9](?![A-Z0-9])", normalized)
    if (
        not isins
        or set(isins)
        != {
            DIXON_EXPECTED["predecessor_isin"],
            DIXON_EXPECTED["successor_isin"],
        }
        or isins[0] != DIXON_EXPECTED["predecessor_isin"]
        or isins[1] != DIXON_EXPECTED["successor_isin"]
    ):
        _fail("dixon circular ISIN mismatch")
    if (
        re.search(r"face\s*value\s*split|split", normalized, re.IGNORECASE) is None
        or re.search(r"Rs\.?\s*10\b", normalized, re.IGNORECASE) is None
        or re.search(r"Rs\.?\s*2\b", normalized, re.IGNORECASE) is None
    ):
        _fail("dixon circular split reason mismatch")
    effective_matches = list(
        re.finditer(
            rf"(?:w\.?\s*e\.?\s*f\.?|with\s+effect\s+from|effective\s+from)"
            rf"\s*[:\-]?\s*(?P<date>{_DATE_TOKEN_PATTERN})",
            normalized,
            re.IGNORECASE,
        )
    )
    if not effective_matches:
        _fail("dixon circular effective date wording unavailable")
    effective_dates = {
        _parse_date_token_text(match.group("date")) for match in effective_matches
    }
    if effective_dates != {DIXON_EXPECTED["effective_date"]}:
        _fail("dixon circular effective date mismatch")
    effective_match = effective_matches[0]
    effective_wording = _sentence_containing(
        normalized, effective_match.start(), effective_match.end()
    )
    ex_matches = list(
        re.finditer(
            rf"Ex[\s-]*date\s*(?:i\.?\s*e\.?)?\s*[,:\-]?\s*(?P<date>{_DATE_TOKEN_PATTERN})",
            normalized,
            re.IGNORECASE,
        )
    )
    if not ex_matches:
        _fail("dixon circular ex-date wording unavailable")
    ex_dates = {_parse_date_token_text(match.group("date")) for match in ex_matches}
    if ex_dates != {DIXON_EXPECTED["ex_date"]}:
        _fail("dixon circular ex-date mismatch")
    ex_match = ex_matches[0]
    ex_wording = _sentence_containing(normalized, ex_match.start(), ex_match.end())
    if not ex_wording or ex_wording == effective_wording:
        _fail("dixon circular date wording ambiguous")
    return {
        "circular_date": circular_date,
        "effective_date": next(iter(effective_dates)),
        "effect_date_wording": effective_wording,
        "ex_date": next(iter(ex_dates)),
        "ex_date_wording": ex_wording,
    }


def _load_dixon_evidence(  # noqa: C901
    root: Path, text_extractor: Any = None
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    directory = root / "universe_snapshots" / DIXON_EVIDENCE_DIR
    empty_meta = {
        "available": False,
        "verified_document_count": 0,
        "verified_link_count": 0,
        "digest": None,
    }
    if not directory.exists():
        return None, empty_meta
    if directory.is_symlink() or not directory.is_dir():
        _fail("dixon evidence directory invalid")
    try:
        entries = sorted(directory.iterdir())
    except OSError:
        _fail("dixon evidence directory unreadable")
    for entry in entries:
        if entry.is_symlink() or not entry.is_file():
            _fail("dixon evidence file invalid")
    receipts: dict[str, dict[str, Any]] = {}
    referenced_pdfs: set[str] = set()
    for path in entries:
        match = DIXON_RECEIPT_FILENAME_RE.fullmatch(path.name)
        if match is None:
            continue
        prefix, sha = match.groups()
        if prefix in receipts:
            _fail("dixon evidence duplicate receipt")
        raw_receipt = _read_regular_file(
            path, context="dixon receipt", max_bytes=MAX_RECEIPT_BYTES
        )
        receipt_sha = _sha256(raw_receipt)
        payload = _load_json_object(
            raw_receipt, "dixon receipt", max_bytes=MAX_RECEIPT_BYTES
        )
        if set(payload) != {"source", "sha256", "retrieved_at"}:
            _fail("dixon receipt schema invalid")
        expected_url = (
            DIXON_ISSUER_URL if prefix == DIXON_ISSUER_PREFIX else DIXON_CIRCULAR_URL
        )
        if payload.get("sha256") != sha or payload.get("source") != expected_url:
            _fail("dixon receipt field mismatch")
        _parse_aware_datetime(payload.get("retrieved_at"), "dixon receipt")
        pdf_path = directory / f"{sha}.pdf"
        if pdf_path.is_symlink() or not pdf_path.is_file():
            _fail("dixon PDF missing")
        pdf_bytes = _read_regular_file(
            pdf_path, context="dixon PDF", max_bytes=MAX_PDF_BYTES
        )
        if not pdf_bytes.startswith(b"%PDF-") or _sha256(pdf_bytes) != sha:
            _fail("dixon PDF mismatch")
        referenced_pdfs.add(pdf_path.name)
        receipts[prefix] = {
            "path": pdf_path,
            "sha256": sha,
            "receipt_sha256": receipt_sha,
            "source": expected_url,
        }
    if set(receipts) != {DIXON_ISSUER_PREFIX, DIXON_CIRCULAR_PREFIX}:
        _fail("dixon evidence incomplete")
    all_files = {entry.name for entry in entries}
    expected_files = {
        *referenced_pdfs,
        *(f"{prefix}-{item['sha256']}.json" for prefix, item in receipts.items()),
    }
    if all_files != expected_files:
        _fail("dixon evidence unexpected file")
    texts: dict[str, str] = {}
    for prefix in (DIXON_ISSUER_PREFIX, DIXON_CIRCULAR_PREFIX):
        pdf_path = receipts[prefix]["path"]
        if text_extractor is not None:
            extracted = text_extractor(pdf_path)
        else:
            extracted = _extract_pdf_text(pdf_path)
        if not isinstance(extracted, str) or not extracted.strip():
            _fail("dixon PDF text unavailable")
        texts[prefix] = extracted
    issuer = _parse_dixon_issuer_text(texts[DIXON_ISSUER_PREFIX])
    circular = _parse_dixon_circular_text(texts[DIXON_CIRCULAR_PREFIX])
    if (
        issuer["record_date"] != circular["effective_date"]
        or circular["circular_date"] > circular["ex_date"]
        or circular["ex_date"] >= circular["effective_date"]
        or issuer["filing_date"] > circular["circular_date"]
    ):
        _fail("dixon evidence date conflict")
    source_digests = {
        "issuer_record_date_pdf_sha256": receipts[DIXON_ISSUER_PREFIX]["sha256"],
        "issuer_record_date_receipt_sha256": receipts[DIXON_ISSUER_PREFIX][
            "receipt_sha256"
        ],
        "mse_isin_circular_pdf_sha256": receipts[DIXON_CIRCULAR_PREFIX]["sha256"],
        "mse_isin_circular_receipt_sha256": receipts[DIXON_CIRCULAR_PREFIX][
            "receipt_sha256"
        ],
    }
    link = {
        "link_id": "DIXON:INE935N01012->INE935N01020",
        "symbol": DIXON_EXPECTED["symbol"],
        "company_name": DIXON_EXPECTED["company_name"],
        "predecessor_isin": DIXON_EXPECTED["predecessor_isin"],
        "successor_isin": DIXON_EXPECTED["successor_isin"],
        "reason": DIXON_EXPECTED["reason"],
        "issuer_filing_date": issuer["filing_date"].isoformat(),
        "record_date": issuer["record_date"].isoformat(),
        "exchange_circular_date": circular["circular_date"].isoformat(),
        "ex_date": circular["ex_date"].isoformat(),
        "effective_date": circular["effective_date"].isoformat(),
        "issuer_filing_wording": issuer["filing_wording"],
        "record_date_wording": issuer["record_wording"],
        "effective_date_wording": circular["effect_date_wording"],
        "ex_date_wording": circular["ex_date_wording"],
        "evidence_status": "EXPLICIT_OFFICIAL_SUCCESSION",
        "decision_time_proven": False,
        "source_digests": source_digests,
        "source_urls": {
            "issuer_record_date": DIXON_ISSUER_URL,
            "mse_isin_circular": DIXON_CIRCULAR_URL,
        },
    }
    meta_records = [
        {
            "prefix": prefix,
            "source": receipts[prefix]["source"],
            "pdf_sha256": receipts[prefix]["sha256"],
            "receipt_sha256": receipts[prefix]["receipt_sha256"],
        }
        for prefix in sorted(receipts)
    ]
    meta = {
        "available": True,
        "verified_document_count": 2,
        "verified_link_count": 1,
        "digest": _digest_manifest(meta_records),
    }
    return link, meta


# ---------------------------------------------------------------------------
# Identity aggregation and transition/resolution construction
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class _Agg:
    count: int
    first_date: date
    last_date: date
    first_digest: str
    last_digest: str
    kinds: set[str]
    conflict: bool = False

    @classmethod
    def create(cls, day: date, digest: str, kind: str) -> _Agg:
        return cls(
            count=1,
            first_date=day,
            last_date=day,
            first_digest=digest,
            last_digest=digest,
            kinds={kind},
        )

    def update(self, day: date, digest: str, kind: str) -> None:
        self.count += 1
        if (day, digest) < (self.first_date, self.first_digest):
            self.first_date = day
            self.first_digest = digest
        if (day, digest) > (self.last_date, self.last_digest):
            self.last_date = day
            self.last_digest = digest
        self.kinds.add(kind)


def _combine_aggs(aggs: list[_Agg]) -> _Agg:
    first = min(aggs, key=lambda item: (item.first_date, item.first_digest))
    last = max(aggs, key=lambda item: (item.last_date, item.last_digest))
    kinds: set[str] = set()
    for item in aggs:
        kinds.update(item.kinds)
    return _Agg(
        count=sum(item.count for item in aggs),
        first_date=first.first_date,
        last_date=last.last_date,
        first_digest=first.first_digest,
        last_digest=last.last_digest,
        kinds=kinds,
        conflict=any(item.conflict for item in aggs),
    )


def _agg_digests(agg: _Agg) -> str:
    return ";".join(sorted({agg.first_digest, agg.last_digest}))


def _agg_kinds(agg: _Agg) -> str:
    return ";".join(sorted(agg.kinds))


_KIND_RANK: Final = {
    "official_roster": 0,
    "bhavcopy_udiff": 1,
    "bhavcopy_legacy": 2,
}


def _obs_tuple(
    *,
    symbol: str,
    kind: str,
    series: str,
    isin: str | None,
    name: str | None,
    norm: str | None,
    industry: str | None,
    index: str | None,
    digest: str,
) -> tuple[
    str, int, str, str, str | None, str | None, str | None, str | None, str | None, str
]:
    return (
        symbol,
        _KIND_RANK[kind],
        kind,
        series,
        isin,
        name,
        norm,
        industry,
        index,
        digest,
    )


class _IdentityBuilder:
    def __init__(self) -> None:
        self.pair_agg: dict[tuple[str, str], _Agg] = {}
        self.name_identity_agg: dict[tuple[str, str, str | None], _Agg] = {}
        self.name_originals: dict[str, set[str]] = defaultdict(set)
        self.pair_names_by_source: dict[tuple[str, str], dict[str, set[str]]] = {}
        self.norm_cache: dict[str, str] = {}
        self.symbols_with_null_isin: set[str] = set()
        self.conflict_records: list[dict[str, Any]] = []
        self.canonical_counts: Counter[str] = Counter()
        self.symbol_conflict_types: dict[str, set[str]] = defaultdict(set)

    def normalize(self, name: str) -> str:
        cached = self.norm_cache.get(name)
        if cached is not None:
            return cached
        normalized = normalize_company_name(name)
        self.norm_cache[name] = normalized
        return normalized

    def _update_observation_aggregates(
        self, day: date, group: list[tuple[Any, ...]]
    ) -> None:
        for obs in group:
            (
                symbol,
                _rank,
                kind,
                _series,
                isin,
                name,
                norm,
                _industry,
                _index,
                digest,
            ) = obs
            if isin is not None:
                key = (isin, symbol)
                agg = self.pair_agg.get(key)
                if agg is None:
                    self.pair_agg[key] = _Agg.create(day, digest, kind)
                else:
                    agg.update(day, digest, kind)
                if name:
                    by_source = self.pair_names_by_source.setdefault(key, {})
                    by_source.setdefault(kind, set()).add(name)
            else:
                self.symbols_with_null_isin.add(symbol)
            if kind in {"official_roster", "bhavcopy_udiff"} and name and norm:
                name_key = (norm, symbol, isin)
                agg = self.name_identity_agg.get(name_key)
                if agg is None:
                    self.name_identity_agg[name_key] = _Agg.create(day, digest, kind)
                else:
                    agg.update(day, digest, kind)
                self.name_originals[norm].add(name)

    def pair_display_name(self, isin: str, symbol: str) -> str:
        by_source = self.pair_names_by_source.get((isin, symbol))
        if not by_source:
            return ""
        for kind in ("official_roster", "bhavcopy_udiff"):
            names = by_source.get(kind)
            if names:
                return "|".join(sorted(names))
        return ""

    def process_day(  # noqa: C901
        self,
        day: date,
        bhavcopy_obs: list[tuple[Any, ...]],
        roster_observations: list[_RosterObservation],
    ) -> None:
        self.symbol_conflict_types.clear()
        groups: dict[str, list[tuple[Any, ...]]] = defaultdict(list)
        for obs in bhavcopy_obs:
            groups[obs[0]].append(obs)
        for roster in roster_observations:
            norm = self.normalize(roster.company_name)
            groups[roster.symbol].append(
                _obs_tuple(
                    symbol=roster.symbol,
                    kind="official_roster",
                    series=roster.series,
                    isin=roster.isin,
                    name=roster.company_name,
                    norm=norm,
                    industry=roster.industry,
                    index=roster.index,
                    digest=roster.digest,
                )
            )
        if not groups:
            return
        day_text = day.isoformat()
        for symbol in sorted(groups):
            group = groups[symbol]
            self._update_observation_aggregates(day, group)
            valid_isins = sorted({obs[4] for obs in group if obs[4]})
            norm_names = sorted({obs[6] for obs in group if obs[6]})
            if len(valid_isins) > 1:
                evidence = [obs for obs in group if obs[4] in valid_isins]
                self._record_conflict(
                    conflict_type="SYMBOL_ISIN_CONFLICT",
                    day_text=day_text,
                    symbols=[symbol],
                    isins=valid_isins,
                    normalized_names=[],
                    evidence=evidence,
                )
                for isin in valid_isins:
                    agg = self.pair_agg.get((isin, symbol))
                    if agg is not None:
                        agg.conflict = True
                self.symbol_conflict_types[symbol].add("SYMBOL_ISIN_CONFLICT")
            if len(norm_names) > 1:
                evidence = [obs for obs in group if obs[6] in norm_names]
                self._record_conflict(
                    conflict_type="COMPANY_NAME_CONFLICT",
                    day_text=day_text,
                    symbols=[symbol],
                    isins=valid_isins,
                    normalized_names=norm_names,
                    evidence=evidence,
                )
                for obs in evidence:
                    if obs[6]:
                        key = (obs[6], symbol, obs[4])
                        agg = self.name_identity_agg.get(key)
                        if agg is not None:
                            agg.conflict = True
                self.symbol_conflict_types[symbol].add("COMPANY_NAME_CONFLICT")
        date_isin_groups: dict[str, set[str]] = defaultdict(set)
        for symbol, group in groups.items():
            for obs in group:
                if obs[4]:
                    date_isin_groups[obs[4]].add(symbol)
        for isin in sorted(date_isin_groups):
            symbols = sorted(date_isin_groups[isin])
            if len(symbols) <= 1:
                continue
            evidence: list[tuple[Any, ...]] = []
            for symbol in symbols:
                evidence.extend(obs for obs in groups[symbol] if obs[4] == isin)
            self._record_conflict(
                conflict_type="ISIN_SYMBOL_CONFLICT",
                day_text=day_text,
                symbols=symbols,
                isins=[isin],
                normalized_names=[],
                evidence=evidence,
            )
            for symbol in symbols:
                agg = self.pair_agg.get((isin, symbol))
                if agg is not None:
                    agg.conflict = True
                self.symbol_conflict_types[symbol].add("ISIN_SYMBOL_CONFLICT")
        for symbol in sorted(groups):
            group = groups[symbol]
            if self.symbol_conflict_types.get(symbol):
                self.canonical_counts["CONFLICT"] += 1
                continue
            chosen = min(
                group,
                key=lambda obs: (
                    obs[1],
                    obs[4] or "",
                    obs[5] or "",
                    obs[3],
                    obs[9],
                ),
            )
            self.canonical_counts[chosen[2]] += 1

    def _record_conflict(
        self,
        *,
        conflict_type: str,
        day_text: str,
        symbols: list[str],
        isins: list[str],
        normalized_names: list[str],
        evidence: list[tuple[Any, ...]],
    ) -> None:
        kinds = sorted({obs[2] for obs in evidence})
        digests = sorted({obs[9] for obs in evidence})
        original_names = sorted({obs[5] for obs in evidence if obs[5]})
        self.conflict_records.append(
            {
                "conflict_type": conflict_type,
                "date": day_text,
                "symbols": symbols,
                "isins": isins,
                "normalized_names": normalized_names,
                "original_names": original_names,
                "source_kinds": kinds,
                "source_digests": digests,
                "observation_count": len(evidence),
            }
        )


def _transition_row(**values: str) -> dict[str, str]:
    row = {column: values.get(column, "") for column in TRANSITIONS_CSV_HEADER}
    row["evidence_label"] = values.get("evidence_label", OBSERVED_EVIDENCE_LABEL)
    return row


def _bool_text(value: bool) -> str:
    return "true" if value else "false"


def _intervals_overlap(a: _Agg, b: _Agg) -> bool:
    return a.first_date <= b.last_date and b.first_date <= a.last_date


def _link_evidence_dates(link: dict[str, Any]) -> str:
    values = {
        "circular_date": link["exchange_circular_date"],
        "effective_date": link["effective_date"],
        "ex_date": link["ex_date"],
        "issuer_filing_date": link["issuer_filing_date"],
        "record_date": link["record_date"],
    }
    return ";".join(f"{key}={values[key]}" for key in sorted(values))


def _build_identity_artifacts(  # noqa: C901
    builder: _IdentityBuilder,
    link: dict[str, Any] | None,
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    rows: list[dict[str, str]] = []
    isin_to_symbols: dict[str, list[tuple[str, _Agg]]] = defaultdict(list)
    symbol_to_isins: dict[str, list[tuple[str, _Agg]]] = defaultdict(list)
    for (isin, symbol), agg in sorted(builder.pair_agg.items()):
        isin_to_symbols[isin].append((symbol, agg))
        symbol_to_isins[symbol].append((isin, agg))
    isin_clusters = 0
    for isin in sorted(isin_to_symbols):
        participants = sorted(
            isin_to_symbols[isin],
            key=lambda item: (item[1].first_date, item[1].last_date, item[0]),
        )
        if len(participants) <= 1:
            continue
        isin_clusters += 1
        for index in range(len(participants) - 1):
            left_symbol, left = participants[index]
            right_symbol, right = participants[index + 1]
            overlap = _intervals_overlap(left, right) or left.conflict or right.conflict
            names = [
                builder.pair_display_name(isin, symbol)
                for symbol in (left_symbol, right_symbol)
            ]
            company_name = "|".join(sorted({name for name in names if name}))
            rows.append(
                _transition_row(
                    transition_type="ISIN_MULTIPLE_SYMBOLS",
                    symbol=left_symbol,
                    related_symbol=right_symbol,
                    isin=isin,
                    related_isin=isin,
                    company_name=company_name,
                    normalized_name=norm_name
                    if (norm_name := normalize_company_name(company_name))
                    else "",
                    first_date=left.first_date.isoformat(),
                    last_date=left.last_date.isoformat(),
                    related_first_date=right.first_date.isoformat(),
                    related_last_date=right.last_date.isoformat(),
                    observation_count=str(left.count),
                    related_observation_count=str(right.count),
                    source_kinds=_agg_kinds(left),
                    related_source_kinds=_agg_kinds(right),
                    source_digests=_agg_digests(left),
                    related_source_digests=_agg_digests(right),
                    conflict_flag=_bool_text(overlap),
                    overlap_conflict=_bool_text(overlap),
                    succession_status="SUCCESSION_UNRESOLVED",
                    decision_time_proven="false",
                    reason="OBSERVED_IDENTITY_CHANGE_NO_EXPLICIT_SUCCESSION_EVIDENCE",
                )
            )
    symbol_clusters = 0
    for symbol in sorted(symbol_to_isins):
        participants = sorted(
            symbol_to_isins[symbol],
            key=lambda item: (item[1].first_date, item[1].last_date, item[0]),
        )
        if len(participants) <= 1:
            continue
        symbol_clusters += 1
        for index in range(len(participants) - 1):
            left_isin, left = participants[index]
            right_isin, right = participants[index + 1]
            overlap = _intervals_overlap(left, right) or left.conflict or right.conflict
            names = [
                builder.pair_display_name(isin, symbol)
                for isin in (left_isin, right_isin)
            ]
            company_name = "|".join(sorted({name for name in names if name}))
            explicit = bool(
                link is not None
                and symbol == link["symbol"]
                and left_isin == link["predecessor_isin"]
                and right_isin == link["successor_isin"]
            )
            rows.append(
                _transition_row(
                    transition_type="SYMBOL_MULTIPLE_ISINS",
                    symbol=symbol,
                    related_symbol=symbol,
                    isin=left_isin,
                    related_isin=right_isin,
                    company_name=company_name,
                    normalized_name=norm_name
                    if (norm_name := normalize_company_name(company_name))
                    else "",
                    first_date=left.first_date.isoformat(),
                    last_date=left.last_date.isoformat(),
                    related_first_date=right.first_date.isoformat(),
                    related_last_date=right.last_date.isoformat(),
                    observation_count=str(left.count),
                    related_observation_count=str(right.count),
                    source_kinds=_agg_kinds(left),
                    related_source_kinds=_agg_kinds(right),
                    source_digests=_agg_digests(left),
                    related_source_digests=_agg_digests(right),
                    conflict_flag=_bool_text(overlap),
                    overlap_conflict=_bool_text(overlap),
                    succession_status=(
                        "EXPLICIT_OFFICIAL_SUCCESSION"
                        if explicit
                        else "SUCCESSION_UNRESOLVED"
                    ),
                    decision_time_proven="false",
                    evidence_dates=(
                        _link_evidence_dates(link) if explicit and link else ""
                    ),
                    reason=(
                        link["reason"]
                        if explicit and link
                        else "OBSERVED_IDENTITY_CHANGE_NO_EXPLICIT_SUCCESSION_EVIDENCE"
                    ),
                )
            )
    name_by_symbol: dict[str, dict[str, list[_Agg]]] = defaultdict(
        lambda: defaultdict(list)
    )
    name_by_isin: dict[str, dict[str, list[_Agg]]] = defaultdict(
        lambda: defaultdict(list)
    )
    rep_isin_by_name_symbol: dict[tuple[str, str], str] = {}
    rep_symbol_by_name_isin: dict[tuple[str, str], str] = {}
    for (norm, symbol, isin), agg in sorted(
        builder.name_identity_agg.items(),
        key=lambda item: (item[0][0], item[0][1], item[0][2] or ""),
    ):
        name_by_symbol[norm][symbol].append(agg)
        if isin is not None:
            name_by_isin[norm][isin].append(agg)
            key = (norm, symbol)
            candidate = (agg.first_date, isin)
            existing_isin = rep_isin_by_name_symbol.get(key)
            if existing_isin is None or candidate < (
                builder.name_identity_agg[(norm, symbol, existing_isin)].first_date,
                existing_isin,
            ):
                rep_isin_by_name_symbol[key] = isin
            key2 = (norm, isin)
            existing_symbol = rep_symbol_by_name_isin.get(key2)
            if existing_symbol is None or candidate < (
                builder.name_identity_agg[(norm, existing_symbol, isin)].first_date,
                existing_symbol,
            ):
                rep_symbol_by_name_isin[key2] = symbol
    name_symbol_clusters = 0
    name_isin_clusters = 0
    for norm in sorted(name_by_symbol):
        originals = "|".join(sorted(builder.name_originals.get(norm, set())))
        symbols_parts = [
            (symbol, _combine_aggs(aggs))
            for symbol, aggs in name_by_symbol[norm].items()
        ]
        if len(symbols_parts) > 1:
            name_symbol_clusters += 1
            symbols_parts.sort(
                key=lambda item: (item[1].first_date, item[1].last_date, item[0])
            )
            for index in range(len(symbols_parts) - 1):
                left_symbol, left = symbols_parts[index]
                right_symbol, right = symbols_parts[index + 1]
                overlap = _intervals_overlap(left, right)
                rows.append(
                    _transition_row(
                        transition_type="NAME_MULTIPLE_SYMBOLS",
                        symbol=left_symbol,
                        related_symbol=right_symbol,
                        isin=rep_isin_by_name_symbol.get((norm, left_symbol), ""),
                        related_isin=rep_isin_by_name_symbol.get(
                            (norm, right_symbol), ""
                        ),
                        company_name=originals,
                        normalized_name=norm,
                        first_date=left.first_date.isoformat(),
                        last_date=left.last_date.isoformat(),
                        related_first_date=right.first_date.isoformat(),
                        related_last_date=right.last_date.isoformat(),
                        observation_count=str(left.count),
                        related_observation_count=str(right.count),
                        source_kinds=_agg_kinds(left),
                        related_source_kinds=_agg_kinds(right),
                        source_digests=_agg_digests(left),
                        related_source_digests=_agg_digests(right),
                        conflict_flag="true",
                        overlap_conflict=_bool_text(overlap),
                        succession_status="SUCCESSION_UNRESOLVED",
                        decision_time_proven="false",
                        reason="AMBIGUOUS_OFFICIAL_NAME_MULTIPLE_SYMBOLS",
                    )
                )
        isin_aggs = name_by_isin.get(norm, {})
        isin_parts = [(isin, _combine_aggs(aggs)) for isin, aggs in isin_aggs.items()]
        if len(isin_parts) > 1:
            name_isin_clusters += 1
            isin_parts.sort(
                key=lambda item: (item[1].first_date, item[1].last_date, item[0])
            )
            for index in range(len(isin_parts) - 1):
                left_isin, left = isin_parts[index]
                right_isin, right = isin_parts[index + 1]
                left_symbol = rep_symbol_by_name_isin.get((norm, left_isin), "")
                right_symbol = rep_symbol_by_name_isin.get((norm, right_isin), "")
                overlap = _intervals_overlap(left, right)
                explicit = bool(
                    link is not None
                    and left_symbol == link["symbol"]
                    and right_symbol == link["symbol"]
                    and left_isin == link["predecessor_isin"]
                    and right_isin == link["successor_isin"]
                )
                rows.append(
                    _transition_row(
                        transition_type="NAME_MULTIPLE_ISINS",
                        symbol=left_symbol,
                        related_symbol=right_symbol,
                        isin=left_isin,
                        related_isin=right_isin,
                        company_name=originals,
                        normalized_name=norm,
                        first_date=left.first_date.isoformat(),
                        last_date=left.last_date.isoformat(),
                        related_first_date=right.first_date.isoformat(),
                        related_last_date=right.last_date.isoformat(),
                        observation_count=str(left.count),
                        related_observation_count=str(right.count),
                        source_kinds=_agg_kinds(left),
                        related_source_kinds=_agg_kinds(right),
                        source_digests=_agg_digests(left),
                        related_source_digests=_agg_digests(right),
                        conflict_flag="true",
                        overlap_conflict=_bool_text(overlap),
                        succession_status=(
                            EXPLICIT_SUCCESSION_EVIDENCE_LABEL
                            if explicit
                            else "SUCCESSION_UNRESOLVED"
                        ),
                        decision_time_proven="false",
                        evidence_dates=(
                            _link_evidence_dates(link) if explicit and link else ""
                        ),
                        reason=(
                            link["reason"]
                            if explicit and link
                            else "AMBIGUOUS_OFFICIAL_NAME_MULTIPLE_ISINS"
                        ),
                    )
                )
    rows.extend(
        _transition_row(
            transition_type=conflict["conflict_type"],
            symbol="|".join(sorted(conflict["symbols"])),
            related_symbol="",
            isin="|".join(sorted(conflict["isins"])),
            related_isin="",
            company_name="|".join(conflict["original_names"]),
            normalized_name="|".join(sorted(conflict["normalized_names"])),
            first_date=conflict["date"],
            last_date=conflict["date"],
            related_first_date="",
            related_last_date="",
            observation_count=str(conflict["observation_count"]),
            related_observation_count="",
            source_kinds=";".join(conflict["source_kinds"]),
            related_source_kinds="",
            source_digests=";".join(conflict["source_digests"]),
            related_source_digests="",
            conflict_flag="true",
            overlap_conflict="true",
            succession_status="SUCCESSION_UNRESOLVED",
            decision_time_proven="false",
            evidence_dates=conflict["date"],
            reason="CONFLICT",
        )
        for conflict in builder.conflict_records
    )
    if link is not None:
        rows.append(
            _transition_row(
                transition_type="EXPLICIT_OFFICIAL_SUCCESSION",
                symbol=link["symbol"],
                related_symbol=link["symbol"],
                isin=link["predecessor_isin"],
                related_isin=link["successor_isin"],
                company_name=link["company_name"],
                normalized_name=normalize_company_name(link["company_name"]),
                first_date=link["ex_date"],
                last_date=link["effective_date"],
                related_first_date="",
                related_last_date="",
                observation_count="2",
                related_observation_count="",
                source_kinds="official_exchange_circular;official_issuer_filing",
                related_source_kinds="",
                source_digests=";".join(
                    sorted(
                        {
                            link["source_digests"]["issuer_record_date_pdf_sha256"],
                            link["source_digests"]["mse_isin_circular_pdf_sha256"],
                        }
                    )
                ),
                related_source_digests="",
                conflict_flag="false",
                overlap_conflict="false",
                succession_status="EXPLICIT_OFFICIAL_SUCCESSION",
                decision_time_proven="false",
                evidence_dates=_link_evidence_dates(link),
                reason=link["reason"],
                evidence_label=EXPLICIT_SUCCESSION_EVIDENCE_LABEL,
            )
        )
    rows.sort(
        key=lambda row: (
            row["transition_type"],
            row["symbol"],
            row["related_symbol"],
            row["isin"],
            row["related_isin"],
            row["normalized_name"],
            row["first_date"],
            row["last_date"],
            row["source_digests"],
        )
    )
    stats = {
        "row_count": len(rows),
        "by_type": dict(
            sorted(Counter(row["transition_type"] for row in rows).items())
        ),
        "by_succession_status": dict(
            sorted(Counter(row["succession_status"] for row in rows).items())
        ),
        "by_evidence_label": dict(
            sorted(Counter(row["evidence_label"] for row in rows).items())
        ),
        "isin_to_multiple_symbols": isin_clusters,
        "symbol_to_multiple_isins": symbol_clusters,
        "name_to_multiple_symbols": name_symbol_clusters,
        "name_to_multiple_isins": name_isin_clusters,
        "same_session_overlap_conflicts": sum(
            1
            for row in rows
            if row["overlap_conflict"] == "true"
            and row["transition_type"]
            in {"SYMBOL_ISIN_CONFLICT", "ISIN_SYMBOL_CONFLICT"}
        ),
    }
    return rows, stats


@dataclass(slots=True)
class _ResolutionResult:
    csv_rows: list[dict[str, str]]
    gap_rows: list[dict[str, Any]]
    by_status: dict[str, int]
    by_year_status: dict[str, dict[str, int]]
    resolved: int
    ambiguous: int
    unresolved: int


def _resolve_pre2015(
    builder: _IdentityBuilder, pre_rows: list[dict[str, str]]
) -> _ResolutionResult:
    name_pairs: dict[str, list[tuple[str, str | None, _Agg]]] = defaultdict(list)
    pair_keys: set[tuple[str, str]] = set()
    for (norm, symbol, isin), agg in builder.name_identity_agg.items():
        name_pairs[norm].append((symbol, isin, agg))
        if isin is not None:
            pair_keys.add((isin, symbol))
    symbol_isins: dict[str, set[str]] = defaultdict(set)
    isin_symbols: dict[str, set[str]] = defaultdict(set)
    for isin, symbol in pair_keys:
        symbol_isins[symbol].add(isin)
        isin_symbols[isin].add(symbol)

    unresolved_inputs = sorted(
        (row for row in pre_rows if row["resolution"] == "UNRESOLVED_SYMBOL"),
        key=lambda row: (
            row["published"],
            row["index"],
            row["effective"],
            row["state_change"],
            row["company_name"],
            row["source"],
            int(row["source_text_line"]) if row["source_text_line"].isdigit() else -1,
        ),
    )
    csv_rows: list[dict[str, str]] = []
    gap_rows: list[dict[str, Any]] = []
    by_status: Counter[str] = Counter()
    by_year_status: dict[str, Counter[str]] = defaultdict(Counter)
    for row in unresolved_inputs:
        norm = normalize_company_name(row["company_name"])
        candidates = name_pairs.get(norm, [])
        candidate_pairs = {(symbol, isin) for symbol, isin, _agg in candidates}
        status = UNRESOLVED_SYMBOL
        reason = "NO_OFFICIAL_NAME_MATCH"
        resolved_symbol = ""
        resolved_isin = ""
        evidence_date = ""
        evidence_last_date = ""
        evidence_kinds = ""
        evidence_digests = ""
        if len(candidate_pairs) > 1:
            status = AMBIGUOUS_NAME_MATCH
            reason = "MULTIPLE_OFFICIAL_NAME_MATCHES"
        elif len(candidate_pairs) == 1:
            symbol, isin, agg = candidates[0]
            if isin is None:
                status = UNRESOLVED_SYMBOL
                reason = "ISIN_UNAVAILABLE_FOR_NAME_MATCH"
            else:
                pair_agg = builder.pair_agg.get((isin, symbol))
                conflicting = (
                    symbol_isins[symbol] - {isin}
                    or isin_symbols[isin] - {symbol}
                    or (pair_agg is not None and pair_agg.conflict)
                )
                if conflicting:
                    status = AMBIGUOUS_NAME_MATCH
                    reason = "CONFLICTING_OFFICIAL_OBSERVATION"
                else:
                    status = RESOLVED_OFFICIAL_NAME_MATCH
                    reason = "UNIQUE_OFFICIAL_NAME_MATCH"
                    resolved_symbol = symbol
                    resolved_isin = isin
                    evidence_date = agg.first_date.isoformat()
                    evidence_last_date = agg.last_date.isoformat()
                    evidence_kinds = _agg_kinds(agg)
                    evidence_digests = _agg_digests(agg)
        output_row = {
            **row,
            "resolution_status": status,
            "resolved_symbol": resolved_symbol,
            "resolved_isin": resolved_isin,
            "resolution_reason": reason,
            "evidence_date": evidence_date,
            "evidence_last_date": evidence_last_date,
            "evidence_source_kinds": evidence_kinds,
            "evidence_digests": evidence_digests,
            "decision_time_proven": "false",
        }
        csv_rows.append(output_row)
        gap_rows.append(
            {
                "index": row["index"],
                "published": row["published"],
                "effective": row["effective"],
                "state_change": row["state_change"],
                "company_name": row["company_name"],
                "source": row["source"],
                "source_text_line": row["source_text_line"],
                "original_resolution": row["resolution"],
                "resolution_status": status,
                "resolved_symbol": resolved_symbol,
                "resolved_isin": resolved_isin,
                "resolution_reason": reason,
                "evidence_date": evidence_date,
                "evidence_last_date": evidence_last_date,
                "evidence_source_kinds": evidence_kinds,
                "evidence_digests": evidence_digests,
                "decision_time_proven": False,
            }
        )
        by_status[status] += 1
        year = row["published"][:4]
        by_year_status[year][status] += 1
    year_summary: dict[str, dict[str, int]] = {}
    for year in sorted(by_year_status):
        counts = by_year_status[year]
        year_summary[year] = {
            RESOLVED_OFFICIAL_NAME_MATCH: counts[RESOLVED_OFFICIAL_NAME_MATCH],
            AMBIGUOUS_NAME_MATCH: counts[AMBIGUOUS_NAME_MATCH],
            UNRESOLVED_SYMBOL: counts[UNRESOLVED_SYMBOL],
            "total": sum(counts.values()),
        }
    return _ResolutionResult(
        csv_rows=csv_rows,
        gap_rows=gap_rows,
        by_status={status: by_status[status] for status in RESOLUTION_STATUSES},
        by_year_status=year_summary,
        resolved=by_status[RESOLVED_OFFICIAL_NAME_MATCH],
        ambiguous=by_status[AMBIGUOUS_NAME_MATCH],
        unresolved=by_status[UNRESOLVED_SYMBOL],
    )


# ---------------------------------------------------------------------------
# Output validation, writing and build orchestration
# ---------------------------------------------------------------------------


def _default_notice_path(name: str) -> Path:
    module_candidate = Path(__file__).resolve().parent / name
    if module_candidate.exists():
        return module_candidate
    return Path("research") / "rotation_challenger" / name


def _validate_invocation(  # noqa: C901
    args: argparse.Namespace,
) -> tuple[Path, Path, Path, dict[str, Path | None]]:
    data_root = Path(args.data_root)
    if data_root.is_symlink() or not data_root.is_dir():
        _fail("data root unavailable")
    root = data_root.resolve()
    v2_candidate = (
        Path(args.notices_v2)
        if args.notices_v2 is not None
        else _default_notice_path("historical_membership_notices_v2.csv")
    )
    pre_candidate = (
        Path(args.notices_pre2015)
        if args.notices_pre2015 is not None
        else _default_notice_path("historical_membership_notices_pre2015.csv")
    )
    if v2_candidate.is_symlink() or not v2_candidate.is_file():
        _fail("membership notice v2 input unavailable")
    if pre_candidate.is_symlink() or not pre_candidate.is_file():
        _fail("pre-2015 notice input unavailable")
    v2_path = v2_candidate.resolve()
    pre_path = pre_candidate.resolve()
    output_candidates: dict[str, Path | None] = {
        "json": Path(args.output_json),
        "transitions": (
            Path(args.output_transitions)
            if args.output_transitions is not None
            else None
        ),
        "resolutions": (
            Path(args.output_resolutions)
            if args.output_resolutions is not None
            else None
        ),
        "gaps": Path(args.output_gaps) if args.output_gaps is not None else None,
    }
    resolved_outputs: dict[str, Path] = {}
    input_paths = (v2_path, pre_path)
    for label, candidate in output_candidates.items():
        if candidate is None:
            continue
        if candidate.is_symlink():
            _fail("output path invalid")
        if candidate.exists() and not candidate.is_file():
            _fail("output path invalid")
        resolved = candidate.resolve(strict=False)
        if resolved == root or resolved.is_relative_to(root):
            _fail("output path not permitted")
        for input_path in input_paths:
            if resolved == input_path:
                _fail("output path overwrites input")
            if candidate.exists():
                try:
                    if candidate.samefile(input_path):
                        _fail("output path overwrites input")
                except OSError:
                    _fail("output path invalid")
        for prior in resolved_outputs.values():
            if resolved == prior:
                _fail("output paths conflict")
            if candidate.exists() and prior.exists():
                try:
                    if candidate.samefile(prior):
                        _fail("output paths conflict")
                except OSError:
                    _fail("output path invalid")
        resolved_outputs[label] = resolved
        output_candidates[label] = resolved
    return root, v2_path, pre_path, output_candidates


def _atomic_write_output(path: Path, payload: bytes) -> None:
    if path.is_symlink():
        _fail("output path invalid")
    temp_path: str | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temp_path = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp_path, 0o644)
        os.replace(temp_path, path)
        temp_path = None
    except IdentityError:
        raise
    except OSError:
        _fail("output path unwritable")
    finally:
        if temp_path is not None:
            with suppress(OSError):
                os.unlink(temp_path)


def _run_build(args: argparse.Namespace, *, text_extractor: Any = None) -> int:  # noqa: C901
    root, v2_path, pre_path, outputs = _validate_invocation(args)
    notices = _load_notice_inputs(v2_path, pre_path)
    roster_load = _load_official_rosters(root)
    monthly = _load_monthly_receipts(root)
    link, dixon_meta = _load_dixon_evidence(root, text_extractor=text_extractor)
    sessions = _discover_bhavcopy_sessions(root)

    roster_by_date: dict[date, list[_RosterObservation]] = defaultdict(list)
    for observation in roster_load.observations:
        roster_by_date[observation.date].append(observation)
    for observations in roster_by_date.values():
        observations.sort(
            key=lambda item: (
                item.symbol,
                item.series,
                item.isin,
                item.company_name,
                item.index,
                item.family,
                item.digest,
            )
        )
    session_by_date = {session.day: session for session in sessions}
    all_dates = sorted(set(session_by_date) | set(roster_by_date))

    observation_total = 0
    by_kind: Counter[str] = Counter(
        {
            "bhavcopy_legacy": 0,
            "bhavcopy_udiff": 0,
            "official_roster": 0,
        }
    )
    by_kind_year: dict[str, Counter[str]] = {
        "bhavcopy_legacy": Counter(),
        "bhavcopy_udiff": Counter(),
        "official_roster": Counter(),
    }
    by_kind_series: dict[str, Counter[str]] = {
        "bhavcopy_legacy": Counter(),
        "bhavcopy_udiff": Counter(),
        "official_roster": Counter(),
    }
    roster_index_counts: Counter[str] = Counter()
    roster_family_counts: Counter[str] = Counter()
    format_stats: dict[str, dict[str, Any]] = {
        "legacy": {
            "session_count": 0,
            "first_session": None,
            "last_session": None,
            "row_count": 0,
            "isin_blank": 0,
            "isin_invalid": 0,
        },
        "udiff": {
            "session_count": 0,
            "first_session": None,
            "last_session": None,
            "row_count": 0,
            "isin_blank": 0,
            "isin_invalid": 0,
        },
    }
    isin_blank_count = 0
    isin_invalid_count = 0
    missing_name_count = 0
    legacy_missing_name_count = 0
    for observation in roster_load.observations:
        observation_total += 1
        by_kind["official_roster"] += 1
        by_kind_year["official_roster"][str(observation.date.year)] += 1
        by_kind_series["official_roster"][observation.series] += 1
        roster_index_counts[observation.index] += 1
        roster_family_counts[observation.family] += 1
    builder = _IdentityBuilder()
    for day in all_dates:
        session = session_by_date.get(day)
        bhavcopy_obs: list[tuple[Any, ...]] = []
        if session is not None:
            body = _read_regular_file(
                session.zip_path, context="bhavcopy zip", max_bytes=MAX_RAW_ZIP_BYTES
            )
            if _sha256(body) != session.sha256:
                _fail("bhavcopy zip digest mismatch")
            (
                parsed_rows,
                blank_isin,
                invalid_isin,
                missing_name,
                series_counts,
            ) = _parse_bhavcopy_zip(body, fmt=session.fmt, session=day)
            kind = "bhavcopy_legacy" if session.fmt == "legacy" else "bhavcopy_udiff"
            stats = format_stats[session.fmt]
            stats["session_count"] += 1
            if stats["first_session"] is None:
                stats["first_session"] = session.session
            stats["last_session"] = session.session
            stats["row_count"] += len(parsed_rows)
            stats["isin_blank"] += blank_isin
            stats["isin_invalid"] += invalid_isin
            observation_total += len(parsed_rows)
            by_kind[kind] += len(parsed_rows)
            by_kind_year[kind][str(day.year)] += len(parsed_rows)
            by_kind_series[kind].update(series_counts)
            isin_blank_count += blank_isin
            isin_invalid_count += invalid_isin
            missing_name_count += missing_name
            if kind == "bhavcopy_legacy":
                legacy_missing_name_count += len(parsed_rows)
            norm_cache = builder.norm_cache
            for symbol, series, isin, name, _isin_state in parsed_rows:
                norm: str | None = None
                if name:
                    norm = norm_cache.get(name)
                    if norm is None:
                        norm = normalize_company_name(name)
                        norm_cache[name] = norm
                bhavcopy_obs.append(
                    _obs_tuple(
                        symbol=symbol,
                        kind=kind,
                        series=series,
                        isin=isin,
                        name=name,
                        norm=norm,
                        industry=None,
                        index=None,
                        digest=session.sha256,
                    )
                )
        builder.process_day(day, bhavcopy_obs, roster_by_date.get(day, []))

    unique_isins = {isin for isin, _symbol in builder.pair_agg}
    unique_symbols = {symbol for _isin, symbol in builder.pair_agg}
    unique_symbols.update(builder.symbols_with_null_isin)
    unique_names = {norm for norm, _symbol, _isin in builder.name_identity_agg}
    resolutions = _resolve_pre2015(builder, notices.pre_rows)
    transitions_rows, transition_stats = _build_identity_artifacts(builder, link)
    transitions_csv = _csv_bytes(TRANSITIONS_CSV_HEADER, transitions_rows)
    resolutions_csv = _csv_bytes(RESOLUTIONS_CSV_HEADER, resolutions.csv_rows)
    transitions_sha = _sha256(transitions_csv)
    resolutions_sha = _sha256(resolutions_csv)

    conflict_by_type: Counter[str] = Counter()
    for conflict in builder.conflict_records:
        conflict_by_type[conflict["conflict_type"]] += 1
    conflict_type_counts = {
        conflict_type: conflict_by_type[conflict_type]
        for conflict_type in (
            "SYMBOL_ISIN_CONFLICT",
            "ISIN_SYMBOL_CONFLICT",
            "COMPANY_NAME_CONFLICT",
        )
    }
    first_legacy = format_stats["legacy"]["first_session"]
    first_udiff = format_stats["udiff"]["first_session"]
    earliest_session = min(
        [value for value in (first_legacy, first_udiff) if value is not None],
        default=None,
    )
    pre2015_2010_rows = sum(
        1 for row in notices.pre_rows if row["published"] < "2011-01-01"
    )
    gap_reasons: dict[str, int] = {"UNAVAILABLE_PRE_2011_06_22": 1}
    if not sessions:
        gap_reasons["BHAVCOPY_SESSIONS_UNAVAILABLE"] = 1
    if isin_blank_count + isin_invalid_count > 0:
        gap_reasons["ISIN_UNAVAILABLE"] = isin_blank_count + isin_invalid_count
    if missing_name_count > 0:
        gap_reasons["COMPANY_NAME_UNAVAILABLE"] = missing_name_count
    if resolutions.unresolved > 0:
        gap_reasons["PRE2015_UNRESOLVED_SYMBOL"] = resolutions.unresolved
    if resolutions.ambiguous > 0:
        gap_reasons["PRE2015_AMBIGUOUS_NAME_MATCH"] = resolutions.ambiguous
    for conflict_type, count in conflict_type_counts.items():
        if count > 0:
            gap_reasons[f"IDENTITY_CONFLICT_{conflict_type}"] = count
    unresolved_succession = sum(
        1
        for row in transitions_rows
        if row["succession_status"] == "SUCCESSION_UNRESOLVED"
    )
    if unresolved_succession > 0:
        gap_reasons["SUCCESSION_UNRESOLVED"] = unresolved_succession
    if monthly["full_dated_symbol_only_count"] > 0:
        gap_reasons["MONTHLY_REPORT_SYMBOL_ONLY_NOT_USED_FOR_IDENTITY"] = monthly[
            "full_dated_symbol_only_count"
        ]
    if not dixon_meta["available"]:
        gap_reasons["DIXON_EVIDENCE_UNAVAILABLE"] = 1
    gap_reasons = {key: gap_reasons[key] for key in sorted(gap_reasons)}

    bhavcopy_manifest = [
        {
            "format": session.fmt,
            "session": session.session,
            "sha256": session.sha256,
            "sidecar_sha256": session.sidecar_sha256,
        }
        for session in sessions
    ]
    roster_manifest = sorted(
        roster_load.captures,
        key=lambda item: (
            item["family"],
            item["index"],
            item["date"],
            item["receipt_sha256"],
        ),
    )

    def family_summary(family: str) -> dict[str, Any]:
        captures = [
            capture for capture in roster_manifest if capture["family"] == family
        ]
        return {
            "capture_count": len(captures),
            "observation_count": roster_family_counts.get(family, 0),
            "digest": _digest_manifest(captures),
        }

    gaps_payload: dict[str, Any] = {
        "schema": GAPS_SCHEMA,
        "schema_version": SUMMARY_VERSION,
        "pre2011_bhavcopy": {
            "reason": "UNAVAILABLE_PRE_2011_06_22",
            "earliest_bhavcopy_session": earliest_session,
            "min_supported_session": MIN_BHAVCOPY_SESSION.isoformat(),
            "pre2011_sessions_observed": sum(
                1 for session in sessions if session.day < MIN_BHAVCOPY_SESSION
            ),
            "pre2011_notice_rows": pre2015_2010_rows,
        },
        "gap_reasons": gap_reasons,
        "pre2015_resolutions": resolutions.gap_rows,
        "pre2015_resolution_counts": {
            "input_unresolved_rows": notices.pre_unresolved_count,
            "resolved": resolutions.resolved,
            "ambiguous": resolutions.ambiguous,
            "unresolved": resolutions.unresolved,
            "by_status": resolutions.by_status,
            "by_year_status": resolutions.by_year_status,
            "decision_time_proven": False,
        },
        "identity_conflict_counts": {
            "count": len(builder.conflict_records),
            "by_type": conflict_type_counts,
        },
        "observation_gaps": {
            "isin_blank": isin_blank_count,
            "isin_invalid": isin_invalid_count,
            "isin_unavailable": isin_blank_count + isin_invalid_count,
            "company_name_missing": missing_name_count,
            "company_name_available": observation_total - missing_name_count,
            "bhavcopy_legacy_missing_company_name": legacy_missing_name_count,
        },
        "monthly_reports": {
            "validated_symbol_only_count": monthly["full_dated_symbol_only_count"],
            "used_for_identity": False,
            "used_for_company_name_evidence": False,
        },
        "succession": {
            "verified_links": dixon_meta["verified_link_count"],
            "dixon_evidence_available": dixon_meta["available"],
        },
    }
    gaps_bytes = (
        json.dumps(gaps_payload, sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    ).encode("utf-8")
    gaps_sha = _sha256(gaps_bytes)

    summary: dict[str, Any] = {
        "schema": SCHEMA,
        "schema_version": SUMMARY_VERSION,
        "precedence": [
            "official_roster",
            "bhavcopy_udiff",
            "bhavcopy_legacy",
        ],
        "inputs": {
            "bhavcopy": {
                "legacy": {
                    **format_stats["legacy"],
                    "digest": _digest_manifest(
                        [
                            entry
                            for entry in bhavcopy_manifest
                            if entry["format"] == "legacy"
                        ]
                    ),
                },
                "udiff": {
                    **format_stats["udiff"],
                    "digest": _digest_manifest(
                        [
                            entry
                            for entry in bhavcopy_manifest
                            if entry["format"] == "udiff"
                        ]
                    ),
                },
                "session_count": len(sessions),
                "row_count": format_stats["legacy"]["row_count"]
                + format_stats["udiff"]["row_count"],
                "isin_blank": isin_blank_count,
                "isin_invalid": isin_invalid_count,
                "digest": _digest_manifest(bhavcopy_manifest),
            },
            "official_rosters": {
                "v2": family_summary("v2"),
                "archived": family_summary("archived"),
                "same_session": family_summary("same_session"),
                "capture_count": len(roster_manifest),
                "observation_count": len(roster_load.observations),
                "digest": _digest_manifest(roster_manifest),
            },
            "notices": {
                "v2": {
                    "row_count": notices.v2_row_count,
                    "sha256": notices.v2_sha256,
                },
                "pre2015": {
                    "row_count": len(notices.pre_rows),
                    "sha256": notices.pre_sha256,
                    "by_resolution": notices.pre_by_resolution,
                    "unresolved_symbol_by_year": notices.pre_unresolved_by_year,
                },
                "digest": _sha256(
                    _canonical_bytes([notices.v2_sha256, notices.pre_sha256])
                ),
            },
            "monthly_reports": {
                "receipt_count": monthly["receipt_count"],
                "full_dated_symbol_only_count": monthly["full_dated_symbol_only_count"],
                "by_status": monthly["by_status"],
                "symbol_only_used_for_identity": False,
                "used_for_company_name_evidence": False,
                "digest": monthly["digest"],
            },
            "explicit_succession": {
                "verified_document_count": dixon_meta["verified_document_count"],
                "verified_link_count": dixon_meta["verified_link_count"],
                "digest": dixon_meta["digest"],
            },
        },
        "observations": {
            "evidence_label": OBSERVED_EVIDENCE_LABEL,
            "total": observation_total,
            "by_source_kind": {
                kind: by_kind[kind]
                for kind in (
                    "bhavcopy_legacy",
                    "bhavcopy_udiff",
                    "official_roster",
                )
            },
            "by_source_kind_year": {
                kind: {
                    year: by_kind_year[kind][year]
                    for year in sorted(by_kind_year[kind])
                }
                for kind in (
                    "bhavcopy_legacy",
                    "bhavcopy_udiff",
                    "official_roster",
                )
            },
            "by_source_kind_series": {
                kind: {
                    series: by_kind_series[kind][series]
                    for series in sorted(by_kind_series[kind])
                }
                for kind in (
                    "bhavcopy_legacy",
                    "bhavcopy_udiff",
                    "official_roster",
                )
            },
            "official_roster_by_index": {
                index: roster_index_counts[index] for index in INDEXES
            },
            "official_roster_by_family": {
                family: roster_family_counts[family]
                for family in ("v2", "archived", "same_session")
            },
            "unique_isins": len(unique_isins),
            "unique_symbols": len(unique_symbols),
            "unique_normalized_names": len(unique_names),
            "isin_available": observation_total - isin_blank_count - isin_invalid_count,
            "isin_blank": isin_blank_count,
            "isin_invalid": isin_invalid_count,
            "isin_unavailable": isin_blank_count + isin_invalid_count,
            "company_name_available": observation_total - missing_name_count,
            "company_name_missing": missing_name_count,
            "bhavcopy_legacy_missing_company_name": legacy_missing_name_count,
        },
        "canonical_dated_observations": {
            "total": sum(builder.canonical_counts.values()),
            "by_source_kind": {
                kind: builder.canonical_counts[kind]
                for kind in (
                    "official_roster",
                    "bhavcopy_udiff",
                    "bhavcopy_legacy",
                    "CONFLICT",
                )
            },
        },
        "identity_conflicts": {
            "count": len(builder.conflict_records),
            "by_type": conflict_type_counts,
        },
        "transitions": {
            **transition_stats,
            "sha256": transitions_sha,
        },
        "pre2015_resolution": {
            "input_unresolved_rows": notices.pre_unresolved_count,
            "resolved": resolutions.resolved,
            "ambiguous": resolutions.ambiguous,
            "unresolved": resolutions.unresolved,
            "by_status": resolutions.by_status,
            "by_year_status": resolutions.by_year_status,
            "decision_time_proven": False,
            "retrospective_only": True,
        },
        "succession_links": [link] if link is not None else [],
        "gaps": {
            "by_reason": gap_reasons,
            "reason_count": len(gap_reasons),
            "report_sha256": gaps_sha if outputs["gaps"] is not None else None,
        },
        "artifacts": {
            "transitions_sha256": (
                transitions_sha if outputs["transitions"] is not None else None
            ),
            "resolutions_sha256": (
                resolutions_sha if outputs["resolutions"] is not None else None
            ),
            "gaps_sha256": gaps_sha if outputs["gaps"] is not None else None,
        },
    }
    summary_bytes = (
        json.dumps(summary, sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    ).encode("utf-8")
    if outputs["transitions"] is not None:
        _atomic_write_output(outputs["transitions"], transitions_csv)
    if outputs["resolutions"] is not None:
        _atomic_write_output(outputs["resolutions"], resolutions_csv)
    if outputs["gaps"] is not None:
        _atomic_write_output(outputs["gaps"], gaps_bytes)
    if outputs["json"] is None:
        _fail("output path invalid")
    _atomic_write_output(outputs["json"], summary_bytes)
    summary_sha = _sha256(summary_bytes)
    sys.stdout.write(
        " ".join(
            [
                "status=ok",
                f"schema={SCHEMA}",
                f"sessions={len(sessions)}",
                f"observations={observation_total}",
                f"transitions={len(transitions_rows)}",
                f"conflicts={len(builder.conflict_records)}",
                f"pre2015_resolved={resolutions.resolved}",
                f"pre2015_ambiguous={resolutions.ambiguous}",
                f"pre2015_unresolved={resolutions.unresolved}",
                f"succession_links={0 if link is None else 1}",
                f"summary_sha256={summary_sha}",
            ]
        )
        + "\n"
    )
    return 0


def main(argv: list[str] | None = None, *, text_extractor: Any = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    try:
        if not raw or raw[0] != "build":
            raise IdentityError("invalid command line arguments")
        parser = _ArgumentParser(prog="historical-security-identity build")
        parser.add_argument("--data-root", required=True)
        parser.add_argument("--output-json", required=True)
        parser.add_argument("--output-transitions")
        parser.add_argument("--output-resolutions")
        parser.add_argument("--output-gaps")
        parser.add_argument(
            "--notices-v2",
            "--notices",
            "--notice-ledger",
            dest="notices_v2",
        )
        parser.add_argument(
            "--notices-pre2015",
            "--pre2015-notices",
            dest="notices_pre2015",
        )
        args = parser.parse_args(raw[1:])
        return _run_build(args, text_extractor=text_extractor)
    except IdentityError as error:
        sys.stderr.write(f"error: {error}\n")
        return 2
    except Exception:  # noqa: BLE001 - CLI fails closed with sanitized text
        sys.stderr.write("error: historical security identity validation failed\n")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
