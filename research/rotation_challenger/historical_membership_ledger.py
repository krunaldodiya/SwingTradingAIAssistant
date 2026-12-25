"""Deterministic, read-only historical membership evidence ledger.

The ledger validates retained official and third-party membership evidence and
classifies every supplied scored session for Nifty 500 and Nifty 200.  It never
mutates the data root, never accesses the network, and never promotes a current,
static, assumed-lag or third-party roster into decision-time proof.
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
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlsplit

import historical_membership_recovery as recovery

SCHEMA: Final = "historical-membership-ledger@v3"
IST: Final = timezone(timedelta(hours=5, minutes=30))
SESSION_OPEN: Final = time(9, 15)
CUTOFF: Final = time(15, 30)
MIN_ADMISSIBLE_DATE: Final = date(2010, 1, 1)
MIN_SESSION_DATE: Final = date(2011, 6, 22)
INDEXES: Final = ("nifty200", "nifty500")
STATES: Final = (
    "PROVEN_DECISION_TIME",
    "OFFICIAL_RETROSPECTIVE_ONLY",
    "THIRD_PARTY_ONLY",
    "UNKNOWN",
)
PROVEN: Final = "PROVEN_DECISION_TIME"
RETRO: Final = "OFFICIAL_RETROSPECTIVE_ONLY"
THIRD_PARTY: Final = "THIRD_PARTY_ONLY"
UNKNOWN: Final = "UNKNOWN"
DIRECT_REASON: Final = "SAME_SESSION_OFFICIAL_CAPTURE_BY_CUTOFF"
PRE_OPEN_REASON: Final = "PRE_OPEN_SESSION_CAPTURE_AMBIGUOUS"
CONTRADICTION_REASON: Final = "CAPTURE_CONTRADICTS_EFFECTIVE_NOTICE"
CHAIN_REASON: Final = "OFFICIAL_ANCHOR_RECONCILED_NOTICE_CHAIN"
AFTER_REASON: Final = "OFFICIAL_SAME_SESSION_CAPTURE_AFTER_CUTOFF"
MONTHLY_REASON: Final = "OFFICIAL_MONTHLY_REPORT_RETROSPECTIVE"
THIRD_REASON: Final = "THIRD_PARTY_POINT_IN_TIME_WINDOW"
UNKNOWN_REASON: Final = "NO_ADMISSIBLE_EVIDENCE"

NOTICE_HEADER: Final = [
    "index",
    "published",
    "effective",
    "state_change",
    "symbol",
    "source",
    "source_text_line",
]
NOTICE_CHANGES: Final = frozenset({"add", "remove", "cancel_add", "cancel_remove"})
MONTHLY_STATUSES: Final = frozenset(
    {
        "full_dated_report",
        "invalid_report",
        "archive_without_nifty500_report",
        "http_404",
        "ambiguous_archive_member",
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
ARCHIVED_ORIGINALS: Final = frozenset(
    {
        "www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
        "www.nseindia.com/content/indices/ind_cnx500list.csv",
        "www.nseindia.com/content/indices/ind_nifty500list.csv",
        "archives.nseindia.com/content/indices/ind_nifty500list.csv",
        "nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
    }
)
SAME_SESSION_URL: Final = (
    "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
)
ROSTER_HEADER: Final = [
    "Company Name",
    "Industry",
    "Symbol",
    "Series",
    "ISIN Code",
]
ADMITTED_DIRS: Final = (
    "official-nifty500-monthly",
    "official-nifty500-archive",
    "same-session-nifty500",
    "point-in-time",
    "official-membership-captures-v2",
)
EXCLUDED_STATIC: Final = {
    "nifty500-current.json": "STATIC_CURRENT_SNAPSHOT_NOT_PROOF",
    "nifty-universe-v3.json": "WINDOW_UNIVERSE_SNAPSHOT_NOT_SINGLE_SESSION_CAPTURE",
    "historical-nifty100-nifty500.json": "STATIC_HISTORICAL_WINDOW_SNAPSHOT_NOT_PROOF",
    "nifty100-nifty500.json": "RETAINED_WINDOW_SNAPSHOT_NOT_SINGLE_SESSION_CAPTURE",
}
EXCLUDED_DIRS: Final = {
    "official-dixon-successor": "SUCCESSOR_IDENTITY_EVIDENCE_OUT_OF_SCOPE",
    "nifty500-notice-supplement-v1": "NOTICE_SUPPLEMENT_EVIDENCE_OUT_OF_SCOPE",
}

_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_YEAR_MONTH = re.compile(r"([0-9]{4})-([0-9]{2})\Z")
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9.&_-]{0,31}\Z")
_NOTICE_SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&-]{0,31}\Z")
_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
_NOTICE_SOURCE = re.compile(
    r"https://(?:www\.)?niftyindices\.com/Press_Release/[^/?#\s]+\.pdf\Z"
)
_MONTHLY_SOURCE = re.compile(
    r"https://www\.niftyindices\.com/"
    r"Indices_-_Market_Capitalisation_and_Weightage/"
    r"indices_data(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
    r"([0-9]{4})\.zip\Z"
)
_ARCHIVE_FILENAME = re.compile(r"([0-9]{14})-([0-9a-f]{64})\.json\Z")
_V2_RECEIPT_FILENAME = re.compile(r"([0-9]{14})-([0-9a-f]{64})\.json\Z")
_V2_RAW_FILENAME = re.compile(r"([0-9a-f]{64})\.raw\Z")
_SAME_SESSION_FILENAME = re.compile(r"([0-9a-f]{64})\.json\Z")
_MAX_JSON = 2_000_000
_MAX_CSV_INPUT = 5_000_000
_MAX_ROSTER_BYTES = 1_000_000
_MAX_PDF_BYTES = 16_000_000
_MAX_EVIDENCE_FILE = 32_000_000


class LedgerError(ValueError):
    """Sanitized fail-closed validation error."""


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise LedgerError("invalid command line arguments")


def _fail(message: str) -> None:
    raise LedgerError(message)


def _parse_aware_datetime(value: object, context: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        _fail(f"{context} timestamp invalid")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        _fail(f"{context} timestamp invalid")
    if parsed.utcoffset() is None:
        _fail(f"{context} timestamp invalid")
    return parsed


def _strict_date(value: object, context: str) -> date:
    if not isinstance(value, str) or _ISO_DATE.fullmatch(value) is None:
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
    except LedgerError:
        raise
    except OSError:
        raise LedgerError(f"{context} unreadable") from None


def _require_directory(path: Path, context: str) -> bool:
    try:
        if not path.exists():
            return False
        if path.is_symlink() or not path.is_dir():
            _fail(f"{context} invalid")
        return True
    except OSError:
        raise LedgerError(f"{context} unreadable") from None


def _walk_files(directory: Path, context: str) -> list[Path]:
    files: list[Path] = []
    try:
        entries = sorted(directory.rglob("*"))
    except OSError:
        raise LedgerError(f"{context} unreadable") from None
    for entry in entries:
        if entry.is_symlink():
            _fail(f"{context} symlink invalid")
        if entry.is_dir():
            continue
        if not entry.is_file():
            _fail(f"{context} entry invalid")
        files.append(entry)
    return files


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            _fail("evidence JSON contains duplicate keys")
        result[key] = value
    return result


def _reject_nonfinite_json_constant(value: str) -> Any:
    del value
    _fail("evidence JSON contains nonfinite constant")


def _load_json_object(raw: bytes, context: str) -> dict[str, Any]:
    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_json_keys,
            parse_constant=_reject_nonfinite_json_constant,
        )
    except LedgerError:
        raise
    except (UnicodeDecodeError, ValueError):
        _fail(f"{context} unreadable")
    if not isinstance(value, dict):
        _fail(f"{context} invalid")
    return value


@dataclass(slots=True)
class EvidenceManifest:
    entries: dict[str, dict[str, Any]] = field(default_factory=dict)

    def add_path(self, root: Path, path: Path) -> dict[str, Any]:
        relative = path.relative_to(root).as_posix()
        existing = self.entries.get(relative)
        if existing is not None:
            return existing
        data = _read_regular_file(
            path, context="evidence file", max_bytes=_MAX_EVIDENCE_FILE
        )
        entry = {
            "path": relative,
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
        }
        self.entries[relative] = entry
        return entry

    def digest(self) -> str:
        canonical = [self.entries[key] for key in sorted(self.entries)]
        encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
        return hashlib.sha256(encoded).hexdigest()


def _scan_manifest(root: Path) -> tuple[EvidenceManifest, list[dict[str, Any]]]:  # noqa: C901
    manifest = EvidenceManifest()
    excluded: list[dict[str, Any]] = []
    base = root / "universe_snapshots"
    if not base.exists():
        return manifest, excluded
    if base.is_symlink() or not base.is_dir():
        _fail("universe snapshots invalid")
    for directory_name in ADMITTED_DIRS:
        directory = base / directory_name
        if not _require_directory(directory, "evidence directory"):
            continue
        for path in _walk_files(directory, "evidence directory"):
            manifest.add_path(root, path)
    for filename, reason in sorted(EXCLUDED_STATIC.items()):
        path = base / filename
        if not path.exists():
            continue
        if path.is_symlink() or not path.is_file():
            _fail("excluded evidence file invalid")
        entry = manifest.add_path(root, path)
        excluded.append(
            {
                "path": entry["path"],
                "reason": reason,
                "sha256": entry["sha256"],
                "size": entry["size"],
            }
        )
    for directory_name, reason in sorted(EXCLUDED_DIRS.items()):
        directory = base / directory_name
        if not directory.exists():
            continue
        if directory.is_symlink() or not directory.is_dir():
            _fail("excluded evidence directory invalid")
        tree_entries: list[dict[str, Any]] = []
        for path in _walk_files(directory, "excluded evidence"):
            entry = manifest.add_path(root, path)
            tree_entries.append(
                {
                    "path": path.relative_to(directory).as_posix(),
                    "sha256": entry["sha256"],
                    "size": entry["size"],
                }
            )
        tree_digest = hashlib.sha256(
            json.dumps(tree_entries, sort_keys=True, separators=(",", ":")).encode(
                "utf-8"
            )
        ).hexdigest()
        excluded.append(
            {
                "path": directory.relative_to(root).as_posix(),
                "reason": reason,
                "tree_sha256": tree_digest,
                "file_count": len(tree_entries),
            }
        )
    probe = base / "official-nifty500-archive" / "archive-probe.json"
    if probe.exists() and probe.relative_to(root).as_posix() in manifest.entries:
        entry = manifest.entries[probe.relative_to(root).as_posix()]
        excluded.append(
            {
                "path": entry["path"],
                "reason": "ARCHIVE_PROBE_NOT_MEMBERSHIP_EVIDENCE",
                "sha256": entry["sha256"],
                "size": entry["size"],
            }
        )
    excluded.sort(key=lambda item: (item["path"], item["reason"]))
    return manifest, excluded


@dataclass(slots=True)
class SessionInput:
    dates: list[date]
    sha256: str


def load_sessions(path: Path, as_of: date | None) -> SessionInput:  # noqa: C901
    raw = _read_regular_file(path, context="sessions input", max_bytes=_MAX_CSV_INPUT)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        _fail("sessions input invalid")
    lines = text.splitlines()
    if not lines or any(line == "" for line in lines):
        _fail("sessions input invalid")
    values: list[str]
    first = lines[0]
    if first == "session" or "," in first:
        try:
            rows = list(csv.reader(io.StringIO(text)))
        except csv.Error:
            _fail("sessions input invalid")
        if not rows:
            _fail("sessions input invalid")
        header = rows[0]
        if header.count("session") != 1:
            _fail("sessions header invalid")
        column = header.index("session")
        values = []
        for row in rows[1:]:
            if len(row) != len(header) or not row:
                _fail("sessions row invalid")
            values.append(row[column])
    else:
        values = lines
    if not values:
        _fail("sessions input empty")
    parsed: list[date] = []
    for value in values:
        day = _strict_date(value, "session")
        if day < MIN_SESSION_DATE:
            _fail("session before supported start date")
        if parsed and day <= parsed[-1]:
            _fail("sessions must be strictly increasing and unique")
        if as_of is not None and day > as_of:
            _fail("session after as-of date")
        parsed.append(day)
    return SessionInput(dates=parsed, sha256=hashlib.sha256(raw).hexdigest())


@dataclass(frozen=True, slots=True)
class ResolvedNotice:
    index: str
    published: date
    effective: date
    action: str
    symbol: str
    source: str


@dataclass(slots=True)
class NoticeLedger:
    sha256: str
    raw_rows: int
    duplicate_rows: int
    source_documents: int
    raw_by_index: dict[str, int]
    resolved_keys: int
    active_by_index: dict[str, list[ResolvedNotice]]
    cancelled_count: int
    cancelled_by_index: dict[str, int]


def _parse_notice_rows(raw: bytes) -> list[list[str]]:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        _fail("membership notice ledger invalid")
    try:
        rows = list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error:
        _fail("membership notice ledger invalid")
    if not rows or rows[0] != NOTICE_HEADER:
        _fail("membership notice ledger header invalid")
    return rows[1:]


def _validate_notice_row(
    row: list[str],
) -> tuple[str, date, date, str, str, str, str]:
    if len(row) != len(NOTICE_HEADER):
        _fail("membership notice row invalid")
    (
        index,
        published_raw,
        effective_raw,
        state_change,
        symbol,
        source,
        source_line,
    ) = row
    published = _strict_date(published_raw, "membership notice")
    effective = _strict_date(effective_raw, "membership notice")
    if (
        index not in INDEXES
        or state_change not in NOTICE_CHANGES
        or (published >= effective and not state_change.startswith("cancel_"))
        or _NOTICE_SYMBOL.fullmatch(symbol) is None
        or _NOTICE_SOURCE.fullmatch(source) is None
        or (source_line != "" and re.fullmatch(r"[0-9]+", source_line) is None)
    ):
        _fail("membership notice row invalid")
    return (
        index,
        published,
        effective,
        state_change,
        symbol,
        source,
        source_line,
    )


def load_notice_ledger(path: Path) -> NoticeLedger:  # noqa: C901
    raw = _read_regular_file(
        path, context="membership notice ledger", max_bytes=_MAX_CSV_INPUT
    )
    data_rows = _parse_notice_rows(raw)
    seen_rows: set[tuple[str, ...]] = set()
    duplicate_rows = 0
    raw_by_index = dict.fromkeys(sorted(INDEXES), 0)
    sources: set[str] = set()
    revisions: dict[tuple[str, str, date, str], dict[date, tuple[Any, ...]]] = (
        defaultdict(dict)
    )
    same_day_states: dict[tuple[str, str, date, date], str] = {}
    for row in data_rows:
        parsed = _validate_notice_row(row)
        index, published, effective, state_change, symbol, source, source_line = parsed
        raw_by_index[index] += 1
        sources.add(source)
        fingerprint = tuple(row)
        if fingerprint in seen_rows:
            duplicate_rows += 1
            continue
        seen_rows.add(fingerprint)
        day_key = (index, symbol, effective, published)
        prior_state = same_day_states.get(day_key)
        if prior_state is not None and prior_state != state_change:
            _fail("conflicting same-day membership notice revision")
        same_day_states[day_key] = state_change
        base_action = state_change.removeprefix("cancel_")
        key = (index, symbol, effective, base_action)
        if published in revisions[key]:
            _fail("conflicting same-key membership notice revision")
        revisions[key][published] = parsed
    active: dict[str, list[ResolvedNotice]] = {index: [] for index in sorted(INDEXES)}
    cancelled_by_index = dict.fromkeys(sorted(INDEXES), 0)
    cancelled_count = 0
    for key, by_published in sorted(revisions.items()):
        index, symbol, effective, base_action = key
        ordered = [by_published[item] for item in sorted(by_published)]
        for action in ordered:
            if not action[3].startswith("cancel_"):
                continue
            if not any(
                not other[3].startswith("cancel_") and other[1] < action[1]
                for other in ordered
            ):
                _fail("cancellation without matching membership notice")
        latest = ordered[-1]
        if latest[3].startswith("cancel_"):
            cancelled_count += 1
            cancelled_by_index[index] += 1
            continue
        active[index].append(
            ResolvedNotice(
                index=index,
                published=latest[1],
                effective=latest[2],
                action=latest[3],
                symbol=latest[4],
                source=latest[5],
            )
        )
    for index in sorted(INDEXES):
        by_symbol_effective: dict[tuple[str, date], set[str]] = defaultdict(set)
        for notice in active[index]:
            by_symbol_effective[(notice.symbol, notice.effective)].add(notice.action)
        if any(len(actions) > 1 for actions in by_symbol_effective.values()):
            _fail("conflicting membership notice actions")
        active[index].sort(key=lambda item: (item.effective, item.symbol, item.action))
    return NoticeLedger(
        sha256=hashlib.sha256(raw).hexdigest(),
        raw_rows=len(data_rows),
        duplicate_rows=duplicate_rows,
        source_documents=len(sources),
        raw_by_index=raw_by_index,
        resolved_keys=len(revisions),
        active_by_index=active,
        cancelled_count=cancelled_count,
        cancelled_by_index=cancelled_by_index,
    )


@dataclass(frozen=True, slots=True)
class MonthlyReport:
    month: str
    report_date: date
    pdf_sha256: str
    symbol_count: int
    recovered_wrapped: bool


@dataclass(slots=True)
class MonthlyEvidence:
    reports_by_date: dict[date, MonthlyReport]
    valid_count: int
    valid_in_baseline: int
    pre_baseline_count: int
    recovered_count: int
    gap_reasons: dict[str, str]
    pre_baseline_months: set[str]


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


def _parse_monthly_envelope(  # noqa: C901
    payload: dict[str, Any], month: str
) -> str:
    if set(payload) - MONTHLY_RECEIPT_KEYS:
        _fail("monthly report receipt schema invalid")
    if payload.get("month") != month:
        _fail("monthly report receipt month mismatch")
    match = _YEAR_MONTH.fullmatch(month)
    if match is None or not 1 <= int(match.group(2)) <= 12:
        _fail("monthly report receipt month invalid")
    source = payload.get("source")
    if not isinstance(source, str):
        _fail("monthly report receipt source invalid")
    source_match = _MONTHLY_SOURCE.fullmatch(source)
    if (
        source_match is None
        or int(source_match.group(2)) != int(match.group(1))
        or MONTH_ABBRS[int(match.group(2)) - 1] != source_match.group(1)
    ):
        _fail("monthly report receipt source invalid")
    _parse_aware_datetime(payload.get("retrieved_at"), "monthly report receipt")
    http_status = payload.get("http_status")
    status = payload.get("status")
    if status not in MONTHLY_STATUSES:
        _fail("monthly report receipt status invalid")
    if (
        type(http_status) is not int
        or not 100 <= http_status <= 599
        or (status == "http_404" and http_status != 404)
        or (status != "http_404" and http_status != 200)
    ):
        _fail("monthly report receipt schema invalid")
    if "http_evidence" in payload and not isinstance(payload["http_evidence"], dict):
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
            if not isinstance(value, str) or _HASH.fullmatch(value) is None:
                _fail("monthly report receipt hash invalid")
    return str(status)


def _parse_monthly_pdf_layout(  # noqa: C901
    pdf_bytes: bytes, month: str
) -> tuple[date, list[str], float, bool]:
    parser = shutil.which("pdftotext")
    if parser is None:
        _fail("PDF extraction tool unavailable")
    try:
        result = subprocess.run(  # noqa: S603 - fixed installed parser flags
            [parser, "-layout", "-", "-"],
            input=pdf_bytes,
            capture_output=True,
            check=True,
            timeout=20,
        )
        text = result.stdout.decode("utf-8")
    except (
        OSError,
        subprocess.SubprocessError,
        UnicodeDecodeError,
    ):
        _fail("monthly report PDF extraction failed")
    year, month_number = map(int, month.split("-"))
    headers = re.findall(
        r"Constituents of (?:CNX|NIFTY)\s*500[^\S\n]*\n\s*"
        r"(\w+ \d{1,2}, \d{4})",
        text,
        flags=re.IGNORECASE,
    )
    dates: set[date] = set()
    for header in headers:
        try:
            dates.add(datetime.strptime(header, "%B %d, %Y").date())
        except ValueError:
            _fail("monthly report date invalid")
    if len(dates) != 1:
        _fail("monthly report date missing or contradictory")
    report_date = next(iter(dates))
    if (report_date.year, report_date.month) != (year, month_number):
        _fail("monthly report period mismatch")
    pattern = re.compile(
        r"^[ \t]{0,10}([A-Z0-9][A-Z0-9.&_-]{0,39})[ \t]{2,}.+?"
        r"[ \t]{2,}[\d,.]+\.\d+[ \t]{2,}[\d,]+"
        r"(?:[ \t]{2,}\d+\.\d+)?[ \t]*$",
        re.MULTILINE,
    )
    weight_pattern = re.compile(
        r"^[ \t]*\S+[^\n]*?[ \t]{2,}(\d+\.\d{2})[ \t]*$",
        re.MULTILINE,
    )
    weights = weight_pattern.findall(text)
    pairs = pattern.findall(text)
    wrapped_used = False
    for block in re.split(r"\n[ \t]*\n", text):
        block_weights = weight_pattern.findall(block)
        block_pairs = pattern.findall(block)
        if len(block_weights) == len(block_pairs) + 1:
            standalone = re.findall(
                r"^[ \t]{0,10}([A-Z0-9][A-Z0-9.&_-]{0,39})[ \t]*$",
                block,
                re.MULTILINE,
            )
            if len(standalone) == 1:
                pairs.extend(standalone)
                wrapped_used = True
    symbols = sorted(set(pairs))
    if (
        len(pairs) != len(symbols)
        or any(_SYMBOL.fullmatch(symbol) is None for symbol in symbols)
        or len(weights) != len(symbols)
    ):
        _fail("monthly report roster invalid")
    weight = sum(float(value) for value in weights)
    if (
        not math.isfinite(weight)
        or not 495 <= len(symbols) <= 510
        or not 97 <= weight <= 103
    ):
        _fail("monthly report roster incomplete")
    return report_date, symbols, weight, wrapped_used


def _parse_monthly_pdf_bbox(  # noqa: C901
    pdf_bytes: bytes,
) -> tuple[list[str], list[Decimal]]:
    parser = shutil.which("pdftotext")
    if parser is None:
        _fail("PDF extraction tool unavailable")
    try:
        result = subprocess.run(  # noqa: S603 - fixed installed parser flags
            [parser, "-bbox", "-", "-"],
            input=pdf_bytes,
            capture_output=True,
            check=True,
            timeout=20,
        )
        xml_bytes = result.stdout
    except (OSError, subprocess.SubprocessError):
        _fail("monthly report PDF extraction failed")
    try:
        document = ET.fromstring(xml_bytes)  # noqa: S314 - local pdftotext XML
        symbols: list[str] = []
        weights: list[Decimal] = []
        for page in document.findall(".//{*}page"):
            words = page.findall(".//{*}word")
            headers = {
                word.text: word.attrib
                for word in words
                if word.text in {"Symbol", "Weightage"}
            }
            if set(headers) != {"Symbol", "Weightage"}:
                _fail("monthly report PDF column markers unavailable")
            symbol_edge = float(headers["Symbol"]["xMax"])
            weight_edge = float(headers["Weightage"]["xMin"])
            header_end = max(float(header["yMax"]) for header in headers.values())
            for word in words:
                label = word.text or ""
                x = float(word.attrib["xMin"])
                y = float(word.attrib["yMin"])
                if y <= header_end:
                    continue
                if (
                    x < symbol_edge
                    and label.isascii()
                    and label == label.upper()
                    and label[:1].isalnum()
                    and all(
                        character.isalnum() or character in "_&.-"
                        for character in label
                    )
                ):
                    symbols.append(label)
                if x > weight_edge:
                    whole, point, tail = label.partition(".")
                    if point and whole.isdigit() and tail.isdigit() and len(tail) == 2:
                        weights.append(Decimal(label))
    except LedgerError:
        raise
    except (
        ET.ParseError,
        KeyError,
        TypeError,
        ValueError,
        InvalidOperation,
    ):
        _fail("monthly report PDF columns invalid")
    return symbols, weights


def _validate_pdf_columns(pdf_bytes: bytes, symbols: list[str], weight: float) -> None:
    column_symbols, weights = _parse_monthly_pdf_bbox(pdf_bytes)
    if (
        len(column_symbols) != len(set(column_symbols))
        or sorted(column_symbols) != symbols
        or len(weights) != len(symbols)
        or not math.isclose(float(sum(weights, Decimal("0"))), weight, abs_tol=1e-8)
    ):
        _fail("monthly report PDF column verification failed")


def _validate_receipt_claimed_report(
    payload: dict[str, Any],
    report_date: date,
    symbols: list[str],
    weight: float,
) -> None:
    if "report_as_of" in payload and payload["report_as_of"] != report_date.isoformat():
        _fail("monthly report receipt date mismatch")
    if "symbols" in payload:
        claimed = payload["symbols"]
        if (
            not isinstance(claimed, list)
            or any(not isinstance(item, str) for item in claimed)
            or sorted(claimed) != symbols
        ):
            _fail("monthly report receipt symbols mismatch")
    if "weights_sum" in payload:
        claimed_weight = payload["weights_sum"]
        if (
            isinstance(claimed_weight, bool)
            or not isinstance(claimed_weight, (int, float))
            or not math.isclose(float(claimed_weight), weight, abs_tol=1e-6)
        ):
            _fail("monthly report receipt weights mismatch")


def _load_monthly_pdf(directory: Path, digest: object, context: str) -> bytes:
    if not isinstance(digest, str) or _HASH.fullmatch(digest) is None:
        _fail(f"{context} hash invalid")
    pdf_bytes = _read_regular_file(
        directory / f"{digest}.pdf",
        context="monthly report PDF",
        max_bytes=_MAX_PDF_BYTES,
    )
    if hashlib.sha256(pdf_bytes).hexdigest() != digest:
        _fail("monthly report PDF digest mismatch")
    return pdf_bytes


def _validate_monthly_report_receipt(
    payload: dict[str, Any],
    month: str,
    directory: Path,
    *,
    recovered: bool,
) -> tuple[MonthlyReport, bool]:
    pdf_digest = payload.get("pdf_sha256")
    if "archive_sha256" not in payload:
        _fail("monthly report receipt schema invalid")
    pdf_bytes = _load_monthly_pdf(directory, pdf_digest, "monthly report")
    report_date, symbols, weight, wrapped_used = _parse_monthly_pdf_layout(
        pdf_bytes, month
    )
    if recovered or wrapped_used:
        _validate_pdf_columns(pdf_bytes, symbols, weight)
    _validate_receipt_claimed_report(payload, report_date, symbols, weight)
    return (
        MonthlyReport(
            month=month,
            report_date=report_date,
            pdf_sha256=str(pdf_digest),
            symbol_count=len(symbols),
            recovered_wrapped=recovered,
        ),
        wrapped_used,
    )


def _validate_full_report_receipt(payload: dict[str, Any], month: str) -> None:
    if "pdf_sha256" not in payload or "archive_sha256" not in payload:
        _fail("monthly report receipt schema invalid")
    _strict_date(payload.get("report_as_of"), "monthly report receipt")
    symbols = payload.get("symbols")
    if (
        not isinstance(symbols, list)
        or not 495 <= len(symbols) <= 510
        or any(
            not isinstance(symbol, str) or _SYMBOL.fullmatch(symbol) is None
            for symbol in symbols
        )
        or len(set(symbols)) != len(symbols)
    ):
        _fail("monthly report receipt schema invalid")
    weights_sum = payload.get("weights_sum")
    if (
        isinstance(weights_sum, bool)
        or not isinstance(weights_sum, (int, float))
        or not math.isfinite(float(weights_sum))
        or not 97 <= float(weights_sum) <= 103
    ):
        _fail("monthly report receipt schema invalid")


def load_monthly_reports(root: Path) -> MonthlyEvidence:  # noqa: C901
    directory = root / "universe_snapshots" / "official-nifty500-monthly"
    reports: dict[date, MonthlyReport] = {}
    gap_reasons: dict[str, str] = {}
    pre_baseline_months: set[str] = set()
    valid_count = 0
    valid_in_baseline = 0
    pre_baseline_count = 0
    recovered_count = 0
    if not _require_directory(directory, "monthly report directory"):
        return MonthlyEvidence(
            reports_by_date={},
            valid_count=0,
            valid_in_baseline=0,
            pre_baseline_count=0,
            recovered_count=0,
            gap_reasons={},
            pre_baseline_months=set(),
        )
    for path in sorted(directory.glob("????-??.json")):
        if path.is_symlink() or not path.is_file():
            _fail("monthly report receipt invalid")
        match = _YEAR_MONTH.fullmatch(path.stem)
        if match is None or not 1 <= int(match.group(2)) <= 12:
            _fail("monthly report receipt filename invalid")
        month = path.stem
        raw = _read_regular_file(
            path, context="monthly report receipt", max_bytes=_MAX_JSON
        )
        payload = _load_json_object(raw, "monthly report receipt")
        status = _parse_monthly_envelope(payload, month)
        if status == "full_dated_report":
            _validate_full_report_receipt(payload, month)
            report, _ = _validate_monthly_report_receipt(
                payload, month, directory, recovered=False
            )
        elif "pdf_sha256" in payload:
            if status not in {"invalid_report", "full_dated_report"}:
                _fail("monthly report receipt schema invalid")
            report, _ = _validate_monthly_report_receipt(
                payload, month, directory, recovered=True
            )
            recovered_count += 1
        else:
            if status == "full_dated_report":
                _fail("monthly report receipt schema invalid")
            if status == "http_404" and payload.get("http_status") != 404:
                _fail("monthly report receipt schema invalid")
            if status == "invalid_report" and (
                not isinstance(payload.get("error"), str)
                or not payload["error"].strip()
            ):
                _fail("monthly report receipt schema invalid")
            gap_reasons[month] = {
                "invalid_report": "invalid_report_without_pdf",
                "archive_without_nifty500_report": ("archive_without_nifty500_report"),
                "http_404": "http_404",
                "ambiguous_archive_member": "ambiguous_archive_member",
            }[status]
            continue
        if report.report_date in reports:
            _fail("duplicate monthly report date")
        reports[report.report_date] = report
        valid_count += 1
        if report.report_date >= MIN_ADMISSIBLE_DATE:
            valid_in_baseline += 1
        else:
            pre_baseline_count += 1
            pre_baseline_months.add(month)
    return MonthlyEvidence(
        reports_by_date=reports,
        valid_count=valid_count,
        valid_in_baseline=valid_in_baseline,
        pre_baseline_count=pre_baseline_count,
        recovered_count=recovered_count,
        gap_reasons=gap_reasons,
        pre_baseline_months=pre_baseline_months,
    )


@dataclass(frozen=True, slots=True)
class OfficialCapture:
    kind: str
    index: str
    path: str
    content_digest: str
    captured_at_utc: datetime
    local_date: date
    local_time: time
    symbols: frozenset[str]
    row_count: int
    cdx_sha1_base32: str = ""


def _decode_json_time(value: datetime, context: str) -> datetime:
    if value.utcoffset() is None:
        _fail(f"{context} timestamp invalid")
    return value.astimezone(UTC)


def _parse_roster_csv(body: bytes, context: str) -> list[str]:
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        _fail(f"{context} decode invalid")
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error:
        _fail(f"{context} CSV invalid")
    if not rows or rows[0] != ROSTER_HEADER:
        _fail(f"{context} CSV header invalid")
    data_rows = rows[1:]
    if not 495 <= len(data_rows) <= 510:
        _fail(f"{context} roster size invalid")
    symbols: set[str] = set()
    isins: set[str] = set()
    for row in data_rows:
        if len(row) != 5:
            _fail(f"{context} roster row invalid")
        company, industry, symbol, series, isin = row
        if (
            not company
            or not industry
            or _SYMBOL.fullmatch(symbol) is None
            or series not in {"EQ", "BE", "RR"}
            or _ISIN.fullmatch(isin) is None
            or symbol in symbols
            or isin in isins
        ):
            _fail(f"{context} roster row invalid")
        symbols.add(symbol)
        isins.add(isin)
    return sorted(symbols)


def load_archived_captures(root: Path) -> list[OfficialCapture]:  # noqa: C901
    directory = root / "universe_snapshots" / "official-nifty500-archive"
    captures: list[OfficialCapture] = []
    if not _require_directory(directory, "archived capture directory"):
        return captures
    required = {
        "original",
        "archived_url",
        "captured_at",
        "cdx_sha1_base32",
        "memento_datetime",
        "body_sha256",
        "official_constituents",
    }
    for path in sorted(directory.glob("2*.json")):
        if path.is_symlink() or not path.is_file():
            _fail("archived capture receipt invalid")
        raw_receipt = _read_regular_file(
            path, context="archived capture receipt", max_bytes=_MAX_JSON
        )
        payload = _load_json_object(raw_receipt, "archived capture receipt")
        if not required <= set(payload) or set(payload) - (required | {"raw_filename"}):
            _fail("archived capture receipt schema invalid")
        body_sha = payload["body_sha256"]
        if not isinstance(body_sha, str) or _HASH.fullmatch(body_sha) is None:
            _fail("archived capture receipt digest invalid")
        cdx_digest = payload["cdx_sha1_base32"]
        if (
            not isinstance(cdx_digest, str)
            or re.fullmatch(r"[A-Z2-7]{32}", cdx_digest) is None
        ):
            _fail("archived capture receipt CDX invalid")
        captured = _parse_aware_datetime(payload["captured_at"], "archived capture")
        captured_utc = _decode_json_time(captured, "archived capture")
        stamp = captured_utc.strftime("%Y%m%d%H%M%S")
        filename_match = _ARCHIVE_FILENAME.fullmatch(path.name)
        if (
            filename_match is None
            or filename_match.group(1) != stamp
            or filename_match.group(2) != body_sha
        ):
            _fail("archived capture filename invalid")
        memento_raw = payload["memento_datetime"]
        if not isinstance(memento_raw, str):
            _fail("archived capture memento invalid")
        try:
            memento = parsedate_to_datetime(memento_raw)
        except (TypeError, ValueError):
            _fail("archived capture memento invalid")
        if (
            memento is None
            or memento.utcoffset() is None
            or memento.astimezone(UTC) != captured_utc
        ):
            _fail("archived capture memento mismatch")
        original = payload["original"]
        if not isinstance(original, str):
            _fail("archived capture source invalid")
        try:
            parsed_original = urlsplit(original)
        except ValueError:
            _fail("archived capture source invalid")
        locator = f"{parsed_original.netloc}{parsed_original.path}"
        if (
            parsed_original.scheme not in {"http", "https"}
            or locator not in ARCHIVED_ORIGINALS
            or parsed_original.query
            or parsed_original.fragment
        ):
            _fail("archived capture source invalid")
        expected_prefix = f"https://web.archive.org/web/{stamp}id_/"
        archived_url = payload["archived_url"]
        if not isinstance(archived_url, str) or archived_url not in {
            expected_prefix + locator,
            expected_prefix + original,
        }:
            _fail("archived capture archive URL mismatch")
        raw_name = payload.get("raw_filename")
        valid_names = {
            f"{body_sha}.raw",
            f"{body_sha}.csv",
            f"{body_sha}.gz",
        }
        if raw_name is not None:
            if not isinstance(raw_name, str) or raw_name not in valid_names:
                _fail("archived capture raw filename invalid")
            candidates = [directory / raw_name]
        else:
            candidates = [directory / name for name in sorted(valid_names)]
        raw_path = next(
            (candidate for candidate in candidates if candidate.exists()),
            None,
        )
        if raw_path is None:
            _fail("archived capture raw missing")
        raw_bytes = _read_regular_file(
            raw_path,
            context="archived capture raw",
            max_bytes=_MAX_ROSTER_BYTES,
        )
        if hashlib.sha256(raw_bytes).hexdigest() != body_sha:
            _fail("archived capture body digest mismatch")
        cdx_computed = base64.b32encode(
            hashlib.sha1(raw_bytes, usedforsecurity=False).digest()
        ).decode()
        if cdx_computed != cdx_digest:
            _fail("archived capture CDX mismatch")
        if raw_bytes[:2] == b"\x1f\x8b":
            try:
                with gzip.GzipFile(fileobj=io.BytesIO(raw_bytes)) as archive:
                    body = archive.read(_MAX_ROSTER_BYTES + 1)
            except (OSError, EOFError):
                _fail("archived capture gzip invalid")
        else:
            body = raw_bytes
        if len(body) > _MAX_ROSTER_BYTES:
            _fail("archived capture body too large")
        symbols = _parse_roster_csv(body, "archived capture")
        official_count = payload["official_constituents"]
        if type(official_count) is not int or official_count != len(symbols):
            _fail("archived capture constituent count mismatch")
        local = captured_utc.astimezone(IST)
        captures.append(
            OfficialCapture(
                kind="archived",
                index="nifty500",
                path=path.relative_to(root).as_posix(),
                content_digest=body_sha,
                captured_at_utc=captured_utc,
                local_date=local.date(),
                local_time=local.time(),
                symbols=frozenset(symbols),
                row_count=len(symbols),
                cdx_sha1_base32=cdx_digest,
            )
        )
    return captures


def load_v2_captures(root: Path) -> list[OfficialCapture]:  # noqa: C901
    base = root / "universe_snapshots" / "official-membership-captures-v2"
    captures: list[OfficialCapture] = []
    if not _require_directory(base, "v2 capture directory"):
        return captures
    try:
        root_entries = sorted(base.iterdir())
    except OSError:
        _fail("v2 capture directory unreadable")
    for entry in root_entries:
        if entry.name not in INDEXES or entry.is_symlink() or not entry.is_dir():
            _fail("v2 capture directory invalid")
    for index in sorted(INDEXES):
        directory = base / index
        if not _require_directory(directory, "v2 capture directory"):
            continue
        try:
            entries = sorted(directory.iterdir())
        except OSError:
            _fail("v2 capture directory unreadable")
        receipt_paths: list[Path] = []
        raw_names: set[str] = set()
        for entry in entries:
            if entry.is_symlink() or not entry.is_file():
                _fail("v2 capture directory invalid")
            if _V2_RECEIPT_FILENAME.fullmatch(entry.name):
                receipt_paths.append(entry)
            elif _V2_RAW_FILENAME.fullmatch(entry.name):
                raw_names.add(entry.name)
            else:
                _fail("v2 capture directory invalid")
        referenced_raw: set[str] = set()
        for path in receipt_paths:
            raw_receipt = _read_regular_file(
                path, context="v2 capture receipt", max_bytes=_MAX_JSON
            )
            payload = _load_json_object(raw_receipt, "v2 capture receipt")
            if set(payload) != recovery.RECEIPT_KEYS:
                _fail("v2 capture receipt schema invalid")
            if (
                payload.get("schema") != recovery.RECEIPT_SCHEMA
                or payload.get("index") != index
            ):
                _fail("v2 capture receipt schema invalid")
            filename_match = _V2_RECEIPT_FILENAME.fullmatch(path.name)
            body_sha = payload.get("body_sha256")
            if not isinstance(body_sha, str) or _HASH.fullmatch(body_sha) is None:
                _fail("v2 capture receipt digest invalid")
            captured = _parse_aware_datetime(payload.get("captured_at"), "v2 capture")
            captured_utc = _decode_json_time(captured, "v2 capture")
            stamp = captured_utc.strftime("%Y%m%d%H%M%S")
            if (
                filename_match is None
                or filename_match.group(1) != stamp
                or filename_match.group(2) != body_sha
            ):
                _fail("v2 capture filename invalid")
            cdx_digest = payload.get("cdx_sha1_base32")
            if (
                not isinstance(cdx_digest, str)
                or re.fullmatch(r"[A-Z2-7]{32}", cdx_digest) is None
            ):
                _fail("v2 capture receipt CDX invalid")
            original = payload.get("original")
            if (
                not isinstance(original, str)
                or recovery.normalize_official_url(original, index) != original
            ):
                _fail("v2 capture source invalid")
            locator = original.split("://", 1)[1]
            expected_archive = f"https://web.archive.org/web/{stamp}id_/{locator}"
            archived_url = payload.get("archived_url")
            if not isinstance(archived_url, str) or archived_url != expected_archive:
                _fail("v2 capture archive URL mismatch")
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
                or memento.astimezone(UTC) != captured_utc
            ):
                _fail("v2 capture memento mismatch")
            raw_name = payload.get("raw_filename")
            if (
                not isinstance(raw_name, str)
                or raw_name != f"{body_sha}.raw"
                or raw_name not in raw_names
            ):
                _fail("v2 capture raw filename invalid")
            raw_path = directory / raw_name
            raw_bytes = _read_regular_file(
                raw_path, context="v2 capture raw", max_bytes=_MAX_ROSTER_BYTES
            )
            if hashlib.sha256(raw_bytes).hexdigest() != body_sha:
                _fail("v2 capture body digest mismatch")
            cdx_computed = base64.b32encode(
                hashlib.sha1(raw_bytes, usedforsecurity=False).digest()
            ).decode()
            if cdx_computed != cdx_digest:
                _fail("v2 capture CDX mismatch")
            try:
                roster = recovery.parse_official_roster_csv(raw_bytes, index)
            except recovery.RecoveryError:
                _fail("v2 capture roster invalid")
            official_count = payload.get("official_constituents")
            if type(official_count) is not int or official_count != roster.row_count:
                _fail("v2 capture constituent count mismatch")
            referenced_raw.add(raw_name)
            local = captured_utc.astimezone(IST)
            captures.append(
                OfficialCapture(
                    kind="v2",
                    index=index,
                    path=path.relative_to(root).as_posix(),
                    content_digest=body_sha,
                    captured_at_utc=captured_utc,
                    local_date=local.date(),
                    local_time=local.time(),
                    symbols=frozenset(roster.symbols),
                    row_count=roster.row_count,
                    cdx_sha1_base32=cdx_digest,
                )
            )
        if raw_names != referenced_raw:
            _fail("v2 capture raw orphan")
    return captures


def load_same_session_captures(root: Path) -> list[OfficialCapture]:  # noqa: C901
    directory = root / "universe_snapshots" / "same-session-nifty500"
    captures: list[OfficialCapture] = []
    if not _require_directory(directory, "same-session directory"):
        return captures
    required = {
        "schema",
        "session",
        "retrieved_at",
        "nifty500_source_url",
        "nifty500_source_csv_base64",
        "nifty500_source_sha256",
    }
    for path in sorted(directory.glob("*.json")):
        if path.is_symlink() or not path.is_file():
            _fail("same-session capture invalid")
        filename_match = _SAME_SESSION_FILENAME.fullmatch(path.name)
        if filename_match is None:
            _fail("same-session capture filename invalid")
        raw_file = _read_regular_file(
            path, context="same-session capture", max_bytes=_MAX_JSON
        )
        if hashlib.sha256(raw_file).hexdigest() != filename_match.group(1):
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
        if len(csv_bytes) > _MAX_ROSTER_BYTES:
            _fail("same-session capture body too large")
        source_sha = payload["nifty500_source_sha256"]
        if (
            not isinstance(source_sha, str)
            or _HASH.fullmatch(source_sha) is None
            or hashlib.sha256(csv_bytes).hexdigest() != source_sha
        ):
            _fail("same-session capture digest mismatch")
        symbols = _parse_roster_csv(csv_bytes, "same-session capture")
        retrieved = _parse_aware_datetime(
            payload["retrieved_at"], "same-session capture"
        )
        retrieved_utc = _decode_json_time(retrieved, "same-session capture")
        session_day = _strict_date(payload["session"], "same-session capture")
        if retrieved_utc.astimezone(IST).date() != session_day:
            _fail("same-session capture session mismatch")
        local = retrieved_utc.astimezone(IST)
        captures.append(
            OfficialCapture(
                kind="same_session",
                index="nifty500",
                path=path.relative_to(root).as_posix(),
                content_digest=source_sha,
                captured_at_utc=retrieved_utc,
                local_date=local.date(),
                local_time=local.time(),
                symbols=frozenset(symbols),
                row_count=len(symbols),
            )
        )
    return captures


def _collapse_capture_receipts(
    captures: list[OfficialCapture],
) -> tuple[list[OfficialCapture], int]:
    grouped: dict[tuple[str, datetime], list[OfficialCapture]] = defaultdict(list)
    for capture in captures:
        grouped[(capture.index, capture.captured_at_utc)].append(capture)
    collapsed: list[OfficialCapture] = []
    duplicate_count = 0
    for key in sorted(grouped):
        group = grouped[key]
        signatures = {(capture.content_digest, capture.symbols) for capture in group}
        if len(signatures) > 1:
            _fail("conflicting official capture timestamps")
        representative = min(group, key=lambda capture: (capture.path, capture.kind))
        collapsed.append(representative)
        duplicate_count += len(group) - 1
    collapsed.sort(
        key=lambda capture: (
            capture.index,
            capture.captured_at_utc,
            capture.path,
        )
    )
    return collapsed, duplicate_count


@dataclass(frozen=True, slots=True)
class ThirdPartySnapshot:
    path: str
    sha256: str
    effective_from: date
    effective_to: date
    members: frozenset[str]


def load_point_in_time_snapshots(  # noqa: C901
    root: Path,
) -> tuple[list[ThirdPartySnapshot], int]:
    directory = root / "universe_snapshots" / "point-in-time"
    snapshots: list[ThirdPartySnapshot] = []
    if not _require_directory(directory, "point-in-time directory"):
        return snapshots, 0
    required = {
        "schema",
        "effective_from",
        "effective_to",
        "members",
        "evidence_quality",
        "source",
        "retrieved_at",
        "source_url",
    }
    for path in sorted(directory.glob("*.json")):
        if path.is_symlink() or not path.is_file():
            _fail("point-in-time snapshot invalid")
        if _ISO_DATE.fullmatch(path.stem) is None:
            _fail("point-in-time snapshot filename invalid")
        raw = _read_regular_file(
            path, context="point-in-time snapshot", max_bytes=_MAX_JSON
        )
        payload = _load_json_object(raw, "point-in-time snapshot")
        if set(payload) != required:
            _fail("point-in-time snapshot schema invalid")
        if (
            payload["schema"] != "nifty-point-in-time-universe@v1"
            or payload["evidence_quality"] != "THIRD_PARTY_DERIVED"
        ):
            _fail("point-in-time snapshot schema invalid")
        effective_from = _strict_date(
            payload["effective_from"], "point-in-time snapshot"
        )
        effective_to = _strict_date(payload["effective_to"], "point-in-time snapshot")
        if (
            effective_from > effective_to
            or path.stem != effective_from.isoformat()
            or not isinstance(payload["source"], str)
            or not payload["source"].strip()
        ):
            _fail("point-in-time snapshot invalid")
        _parse_aware_datetime(payload["retrieved_at"], "point-in-time snapshot")
        source_url = payload["source_url"]
        if not isinstance(source_url, str):
            _fail("point-in-time snapshot invalid")
        try:
            parsed_url = urlsplit(source_url)
        except ValueError:
            _fail("point-in-time snapshot invalid")
        host = (parsed_url.hostname or "").lower()
        if parsed_url.scheme != "https" or host not in {
            "niftyhistory.in",
            "www.niftyhistory.in",
        }:
            _fail("point-in-time snapshot source invalid")
        members = payload["members"]
        if (
            not isinstance(members, list)
            or len(members) != 200
            or any(
                not isinstance(symbol, str) or _SYMBOL.fullmatch(symbol) is None
                for symbol in members
            )
            or len(set(members)) != len(members)
        ):
            _fail("point-in-time snapshot roster invalid")
        snapshots.append(
            ThirdPartySnapshot(
                path=path.relative_to(root).as_posix(),
                sha256=hashlib.sha256(raw).hexdigest(),
                effective_from=effective_from,
                effective_to=effective_to,
                members=frozenset(members),
            )
        )
    snapshots.sort(key=lambda item: (item.effective_from, item.path))
    overlapping_identical = 0
    for index, left in enumerate(snapshots):
        for right in snapshots[index + 1 :]:
            if (
                left.effective_from <= right.effective_to
                and right.effective_from <= left.effective_to
            ):
                if left.members != right.members:
                    _fail("conflicting overlapping third-party snapshots")
                overlapping_identical += 1
    return snapshots, overlapping_identical


@dataclass(frozen=True, slots=True)
class ClassifiedSession:
    state: str
    reason: str
    evidence_digest: str
    segment_id: str


@dataclass(frozen=True, slots=True)
class PairProof:
    anchor: OfficialCapture
    checkpoint: OfficialCapture
    sessions: tuple[date, ...]
    segment: dict[str, Any]
    segment_id: str


def _segment_id(core: dict[str, Any]) -> str:
    encoded = json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "seg-" + hashlib.sha256(encoded).hexdigest()[:16]


def _first_visible_session(
    capture: OfficialCapture,
    sessions: list[date],
    session_set: set[date],
) -> date | None:
    if (
        SESSION_OPEN <= capture.local_time <= CUTOFF
        and capture.local_date in session_set
    ):
        return capture.local_date
    for session in sessions:
        if session > capture.local_date:
            return session
    return None


def _reconcile_pair(  # noqa: C901
    anchor: OfficialCapture,
    checkpoint: OfficialCapture,
    sessions: list[date],
    session_set: set[date],
    notices_by_effective: dict[date, list[ResolvedNotice]],
) -> tuple[list[date], str]:
    visible = _first_visible_session(anchor, sessions, session_set)
    if visible is None:
        return [], "EMPTY_CANDIDATE_INTERVAL"
    candidates = [
        session for session in sessions if visible <= session < checkpoint.local_date
    ]
    if not candidates:
        return [], "EMPTY_CANDIDATE_INTERVAL"
    working = set(anchor.symbols)
    effective_dates = sorted(
        effective
        for effective in notices_by_effective
        if anchor.local_date < effective <= checkpoint.local_date
    )
    for effective in effective_dates:
        by_symbol: dict[str, set[str]] = defaultdict(set)
        for notice in notices_by_effective[effective]:
            by_symbol[notice.symbol].add(notice.action)
        if any(len(actions) > 1 for actions in by_symbol.values()):
            return [], "SAME_SYMBOL_EFFECTIVE_CONFLICT"
        for symbol in sorted(by_symbol):
            action = next(iter(by_symbol[symbol]))
            if action == "add":
                if symbol in working:
                    return [], "ADD_EXISTING_MEMBER"
                working.add(symbol)
            elif action == "remove":
                if symbol not in working:
                    return [], "REMOVE_ABSENT_MEMBER"
                working.remove(symbol)
            else:
                return [], "INVALID_NOTICE_ACTION"
    if working != set(checkpoint.symbols):
        return [], "CHECKPOINT_SET_MISMATCH"
    return candidates, "RECONCILED"


def _last_day_of_month(day: date) -> date:
    if day.month == 12:
        return date(day.year, 12, 31)
    return date(day.year, day.month + 1, 1) - timedelta(days=1)


def _month_sequence(start: date, end: date) -> list[str]:
    year, month = start.year, start.month
    end_year, end_month = end.year, end.month
    months: list[str] = []
    while (year, month) <= (end_year, end_month):
        months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year += 1
            month = 1
    return months


def _validate_output_paths(  # noqa: C901
    *,
    data_root: Path,
    notice_path: Path,
    sessions_path: Path,
    output_json: Path,
    output_csv: Path | None,
) -> tuple[Path, Path, Path]:
    if data_root.is_symlink() or not data_root.is_dir():
        _fail("data root unavailable")
    root_resolved = data_root.resolve()
    notice_resolved = notice_path.resolve(strict=False)
    sessions_resolved = sessions_path.resolve(strict=False)
    outputs = [output_json]
    if output_csv is not None:
        outputs.append(output_csv)
    resolved_outputs: list[Path] = []
    for output in outputs:
        if output.is_symlink():
            _fail("output path invalid")
        resolved = output.resolve(strict=False)
        if (
            resolved == root_resolved
            or resolved.is_relative_to(root_resolved)
            or resolved in {notice_resolved, sessions_resolved}
        ):
            _fail("output path not permitted")
        if output.exists():
            for input_path in (notice_path, sessions_path):
                try:
                    if input_path.exists() and output.samefile(input_path):
                        _fail("output path would overwrite input")
                except OSError:
                    _fail("output path invalid")
        resolved_outputs.append(resolved)
    if len(resolved_outputs) == 2 and resolved_outputs[0] == resolved_outputs[1]:
        _fail("output paths must differ")
    return (
        root_resolved,
        notice_path,
        sessions_path,
    )


def _write_output(path: Path, payload: bytes) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    except OSError:
        raise LedgerError("output path unwritable") from None


def _proof_for_index(  # noqa: C901
    index: str,
    admissible_captures: list[OfficialCapture],
    sessions: list[date],
    session_set: set[date],
    notices_by_effective: dict[date, list[ResolvedNotice]],
) -> dict[str, Any]:
    index_captures = sorted(
        (capture for capture in admissible_captures if capture.index == index),
        key=lambda capture: (capture.captured_at_utc, capture.path),
    )
    direct_by_session: dict[date, OfficialCapture] = {}
    retro_capture_by_session: dict[date, OfficialCapture] = {}
    direct_capture_count = 0
    after_cutoff_capture_count = 0
    for capture in index_captures:
        if capture.local_date not in session_set:
            continue
        if SESSION_OPEN <= capture.local_time <= CUTOFF:
            direct_capture_count += 1
            current = direct_by_session.get(capture.local_date)
            if current is None or (
                capture.captured_at_utc,
                capture.path,
            ) < (current.captured_at_utc, current.path):
                direct_by_session[capture.local_date] = capture
        elif capture.local_time > CUTOFF:
            after_cutoff_capture_count += 1
            current = retro_capture_by_session.get(capture.local_date)
            if current is None or (
                capture.captured_at_utc,
                capture.path,
            ) < (current.captured_at_utc, current.path):
                retro_capture_by_session[capture.local_date] = capture
    pair_outcomes: Counter[str] = Counter()
    reconciled: list[tuple[OfficialCapture, OfficialCapture, list[date]]] = []
    for anchor, checkpoint in zip(index_captures, index_captures[1:], strict=False):
        candidates, outcome = _reconcile_pair(
            anchor,
            checkpoint,
            sessions,
            session_set,
            notices_by_effective,
        )
        pair_outcomes[outcome] += 1
        if outcome == "RECONCILED":
            reconciled.append((anchor, checkpoint, candidates))
    direct_segments: list[dict[str, Any]] = []
    direct_segment_ids: dict[date, str] = {}
    for session in sorted(direct_by_session):
        capture = direct_by_session[session]
        core: dict[str, Any] = {
            "capture_digest": capture.content_digest,
            "captured_at": capture.captured_at_utc.isoformat(),
            "end": session.isoformat(),
            "index": index,
            "path": capture.path,
            "reason": DIRECT_REASON,
            "session_count": 1,
            "start": session.isoformat(),
        }
        segment_id = _segment_id(core)
        direct_segment_ids[session] = segment_id
        direct_segments.append(core | {"segment_id": segment_id})
    chain_segments: list[dict[str, Any]] = []
    chain_segment_by_session: dict[date, dict[str, Any]] = {}
    for anchor, checkpoint, candidates in reconciled:
        chain_sessions = [
            session for session in candidates if session not in direct_by_session
        ]
        if not chain_sessions:
            continue
        core = {
            "anchor_captured_at": anchor.captured_at_utc.isoformat(),
            "anchor_digest": anchor.content_digest,
            "anchor_local_date": anchor.local_date.isoformat(),
            "anchor_path": anchor.path,
            "checkpoint_captured_at": checkpoint.captured_at_utc.isoformat(),
            "checkpoint_digest": checkpoint.content_digest,
            "checkpoint_local_date": checkpoint.local_date.isoformat(),
            "checkpoint_path": checkpoint.path,
            "end": max(chain_sessions).isoformat(),
            "index": index,
            "reason": CHAIN_REASON,
            "session_count": len(chain_sessions),
            "start": min(chain_sessions).isoformat(),
        }
        segment_id = _segment_id(core)
        segment = core | {"segment_id": segment_id}
        chain_segments.append(segment)
        for session in chain_sessions:
            chain_segment_by_session[session] = segment
    return {
        "after_cutoff_capture_count": after_cutoff_capture_count,
        "direct_by_session": direct_by_session,
        "direct_capture_count": direct_capture_count,
        "direct_segment_ids": direct_segment_ids,
        "direct_segments": direct_segments,
        "index_captures": index_captures,
        "chain_segment_by_session": chain_segment_by_session,
        "chain_segments": chain_segments,
        "pair_outcomes": pair_outcomes,
        "retro_capture_by_session": retro_capture_by_session,
    }


def _capture_counts_by_index(
    *,
    archived: list[OfficialCapture],
    same_session: list[OfficialCapture],
    v2: list[OfficialCapture],
    captures: list[OfficialCapture],
    admissible_captures: list[OfficialCapture],
    pre_open_captures: list[OfficialCapture],
    pre_baseline_captures: list[OfficialCapture],
    contradiction_captures: list[OfficialCapture],
    proof_by_index: dict[str, dict[str, Any]],
) -> dict[str, dict[str, int]]:
    validated_by_index: dict[str, list[OfficialCapture]] = {
        index: [] for index in INDEXES
    }
    for capture in [*archived, *same_session, *v2]:
        validated_by_index[capture.index].append(capture)
    result: dict[str, dict[str, int]] = {}
    for index in sorted(INDEXES):
        validated = validated_by_index[index]
        unique = [capture for capture in captures if capture.index == index]
        result[index] = {
            "admissible_captures": sum(
                1 for capture in admissible_captures if capture.index == index
            ),
            "archived_receipts_validated": sum(
                1 for capture in validated if capture.kind == "archived"
            ),
            "contradiction_excluded_captures": sum(
                1 for capture in contradiction_captures if capture.index == index
            ),
            "direct_same_session_cutoff_captures": proof_by_index[index][
                "direct_capture_count"
            ],
            "duplicate_receipts_collapsed": len(validated) - len(unique),
            "pre_baseline_excluded": sum(
                1 for capture in pre_baseline_captures if capture.index == index
            ),
            "pre_open_session_captures_excluded": sum(
                1 for capture in pre_open_captures if capture.index == index
            ),
            "same_session_after_cutoff_captures": proof_by_index[index][
                "after_cutoff_capture_count"
            ],
            "same_session_receipts_validated": sum(
                1 for capture in validated if capture.kind == "same_session"
            ),
            "total_valid_captures": len(validated),
            "unique_valid_captures": len(unique),
            "v2_receipts_validated": sum(
                1 for capture in validated if capture.kind == "v2"
            ),
        }
    return result


def _build_ledger_output(  # noqa: C901
    *,
    root: Path,
    sessions_input: SessionInput,
    notices: NoticeLedger,
    manifest: EvidenceManifest,
    excluded: list[dict[str, Any]],
    monthly: MonthlyEvidence,
    archived: list[OfficialCapture],
    same_session: list[OfficialCapture],
    v2: list[OfficialCapture],
    captures: list[OfficialCapture],
    duplicate_captures: int,
    snapshots: list[ThirdPartySnapshot],
    overlapping_identical: int,
    as_of: date | None,
) -> tuple[dict[str, Any], str]:
    del root
    sessions = sessions_input.dates
    session_set = set(sessions)
    pre_open_keys = {
        (capture.index, capture.path, capture.content_digest, capture.captured_at_utc)
        for capture in captures
        if capture.local_date in session_set and capture.local_time < SESSION_OPEN
    }

    def _pre_open(capture: OfficialCapture) -> bool:
        return (
            capture.index,
            capture.path,
            capture.content_digest,
            capture.captured_at_utc,
        ) in pre_open_keys

    pre_open_captures = [capture for capture in captures if _pre_open(capture)]
    pre_baseline_captures = [
        capture
        for capture in captures
        if capture.local_date < MIN_ADMISSIBLE_DATE and not _pre_open(capture)
    ]
    baseline_admissible_captures = [
        capture
        for capture in captures
        if capture.local_date >= MIN_ADMISSIBLE_DATE and not _pre_open(capture)
    ]
    admissible_reports = {
        report_date: report
        for report_date, report in monthly.reports_by_date.items()
        if report_date >= MIN_ADMISSIBLE_DATE
    }
    notices_by_effective_by_index: dict[str, dict[date, list[ResolvedNotice]]] = {}
    for index in sorted(INDEXES):
        by_effective: dict[date, list[ResolvedNotice]] = defaultdict(list)
        for notice in notices.active_by_index[index]:
            by_effective[notice.effective].append(notice)
        notices_by_effective_by_index[index] = by_effective
    contradiction_excluded: list[tuple[OfficialCapture, int, int]] = []
    admissible_captures: list[OfficialCapture] = []
    for capture in baseline_admissible_captures:
        missing_add_count = 0
        present_remove_count = 0
        for notice in notices_by_effective_by_index[capture.index].get(
            capture.local_date, ()
        ):
            if notice.action == "add":
                if notice.symbol not in capture.symbols:
                    missing_add_count += 1
            elif notice.action == "remove":
                if notice.symbol in capture.symbols:
                    present_remove_count += 1
            else:
                _fail("capture contradicts effective membership notice")
        if missing_add_count or present_remove_count:
            contradiction_excluded.append(
                (capture, missing_add_count, present_remove_count)
            )
        else:
            admissible_captures.append(capture)
    pre_open_exclusion_evidence = [
        {
            "index": capture.index,
            "path": capture.path,
            "content_digest": capture.content_digest,
            "captured_at_utc": capture.captured_at_utc.isoformat(),
            "reason": PRE_OPEN_REASON,
        }
        for capture in sorted(
            pre_open_captures,
            key=lambda item: (item.captured_at_utc, item.path),
        )
    ]
    contradiction_exclusion_evidence = [
        {
            "index": capture.index,
            "path": capture.path,
            "content_digest": capture.content_digest,
            "captured_at_utc": capture.captured_at_utc.isoformat(),
            "reason": CONTRADICTION_REASON,
            "missing_add_count": missing_add_count,
            "present_remove_count": present_remove_count,
        }
        for capture, missing_add_count, present_remove_count in sorted(
            contradiction_excluded,
            key=lambda item: (item[0].captured_at_utc, item[0].path),
        )
    ]
    excluded_capture_evidence = (
        pre_open_exclusion_evidence + contradiction_exclusion_evidence
    )
    contradiction_excluded_captures = [
        capture for capture, _missing, _present in contradiction_excluded
    ]
    proof_by_index = {
        index: _proof_for_index(
            index,
            admissible_captures,
            sessions,
            session_set,
            notices_by_effective_by_index[index],
        )
        for index in sorted(INDEXES)
    }
    direct_segments = [
        segment
        for index in sorted(INDEXES)
        for segment in proof_by_index[index]["direct_segments"]
    ]
    chain_segments = [
        segment
        for index in sorted(INDEXES)
        for segment in proof_by_index[index]["chain_segments"]
    ]
    classification: dict[tuple[date, str], ClassifiedSession] = {}
    for session in sessions:
        snapshot = next(
            (
                item
                for item in snapshots
                if item.effective_from <= session <= item.effective_to
            ),
            None,
        )
        for index in sorted(INDEXES):
            proof = proof_by_index[index]
            if session in proof["direct_by_session"]:
                capture = proof["direct_by_session"][session]
                classification[(session, index)] = ClassifiedSession(
                    PROVEN,
                    DIRECT_REASON,
                    capture.content_digest,
                    proof["direct_segment_ids"][session],
                )
            elif session in proof["chain_segment_by_session"]:
                segment = proof["chain_segment_by_session"][session]
                classification[(session, index)] = ClassifiedSession(
                    PROVEN,
                    CHAIN_REASON,
                    str(segment["anchor_digest"]),
                    str(segment["segment_id"]),
                )
            elif session in proof["retro_capture_by_session"]:
                capture = proof["retro_capture_by_session"][session]
                classification[(session, index)] = ClassifiedSession(
                    RETRO,
                    AFTER_REASON,
                    capture.content_digest,
                    "",
                )
            elif index == "nifty500" and session in admissible_reports:
                report = admissible_reports[session]
                classification[(session, index)] = ClassifiedSession(
                    RETRO,
                    MONTHLY_REASON,
                    report.pdf_sha256,
                    "",
                )
            elif index == "nifty200" and snapshot is not None:
                classification[(session, index)] = ClassifiedSession(
                    THIRD_PARTY,
                    THIRD_REASON,
                    snapshot.sha256,
                    "",
                )
            else:
                classification[(session, index)] = ClassifiedSession(
                    UNKNOWN, UNKNOWN_REASON, "", ""
                )
    indexes: dict[str, Any] = {}
    all_proven = True
    for index in sorted(INDEXES):
        state_counts = dict.fromkeys(STATES, 0)
        by_year: dict[str, dict[str, int]] = {}
        for session in sessions:
            year = str(session.year)
            year_counts = by_year.setdefault(year, dict.fromkeys(STATES, 0))
            state = classification[(session, index)].state
            state_counts[state] += 1
            year_counts[state] += 1
            if state != PROVEN:
                all_proven = False
        indexes[index] = {
            "all_sessions_proven": state_counts[PROVEN] == len(sessions),
            "by_year": {year: by_year[year] for year in sorted(by_year)},
            "session_count": len(sessions),
            "state_counts": state_counts,
        }
    covered_months = {report.month for report in admissible_reports.values()}
    expected_months = _month_sequence(sessions[0], sessions[-1])
    if sessions[-1] < _last_day_of_month(sessions[-1]):
        expected_months = expected_months[:-1]
    missing_months: list[str] = []
    missing_details: list[dict[str, str]] = []
    gap_counts: Counter[str] = Counter()
    for month in expected_months:
        if month in covered_months:
            continue
        if month in monthly.pre_baseline_months:
            reason = "pre_baseline_report_excluded"
        else:
            reason = monthly.gap_reasons.get(month, "missing_receipt")
        missing_months.append(month)
        missing_details.append({"month": month, "reason": reason})
        gap_counts[reason] += 1
    excluded_counts = Counter(str(entry["reason"]) for entry in excluded)
    proven_segments = sorted(
        direct_segments + chain_segments,
        key=lambda item: (
            str(item["index"]),
            str(item["start"]),
            str(item["end"]),
            str(item["reason"]),
            str(item["segment_id"]),
        ),
    )
    by_index_checkpoints: dict[str, dict[str, Any]] = {}
    for index in sorted(INDEXES):
        proof = proof_by_index[index]
        index_captures = proof["index_captures"]
        pair_outcomes = proof["pair_outcomes"]
        consecutive_pairs = max(0, len(index_captures) - 1)
        reconciled_pairs = pair_outcomes.get("RECONCILED", 0)
        empty_pairs = pair_outcomes.get("EMPTY_CANDIDATE_INTERVAL", 0)
        failed_pairs = consecutive_pairs - reconciled_pairs - empty_pairs
        direct_proven_sessions = sum(
            classification[(session, index)].reason == DIRECT_REASON
            for session in sessions
        )
        chain_proven_sessions = sum(
            classification[(session, index)].reason == CHAIN_REASON
            for session in sessions
        )
        by_index_checkpoints[index] = {
            "chain_proven_sessions": chain_proven_sessions,
            "consecutive_pairs": consecutive_pairs,
            "direct_proven_sessions": direct_proven_sessions,
            "empty_pairs": empty_pairs,
            "failed_pairs": failed_pairs,
            "pair_outcomes": {
                reason: pair_outcomes[reason] for reason in sorted(pair_outcomes)
            },
            "reconciled_pairs": reconciled_pairs,
        }
    total_pair_outcomes: Counter[str] = Counter()
    for index in sorted(INDEXES):
        total_pair_outcomes.update(by_index_checkpoints[index]["pair_outcomes"])
    capture_counts_by_index = _capture_counts_by_index(
        archived=archived,
        same_session=same_session,
        v2=v2,
        captures=captures,
        admissible_captures=admissible_captures,
        pre_open_captures=pre_open_captures,
        pre_baseline_captures=pre_baseline_captures,
        contradiction_captures=contradiction_excluded_captures,
        proof_by_index=proof_by_index,
    )
    recovery_entries = sorted(
        (
            {
                "index": capture.index,
                "path": capture.path,
                "captured_at_utc": capture.captured_at_utc.isoformat(),
                "body_sha256": capture.content_digest,
                "cdx_sha1_base32": capture.cdx_sha1_base32,
                "official_constituents": capture.row_count,
            }
            for capture in v2
        ),
        key=lambda item: (
            item["index"],
            item["captured_at_utc"],
            item["path"],
        ),
    )
    output: dict[str, Any] = {
        "all_sessions_proven": all_proven,
        "as_of": as_of.isoformat() if as_of is not None else None,
        "excluded_capture_evidence": excluded_capture_evidence,
        "excluded_evidence": excluded,
        "excluded_evidence_counts": {
            reason: excluded_counts[reason] for reason in sorted(excluded_counts)
        },
        "expected_monthly_report_month_count": len(expected_months),
        "indexes": indexes,
        "inputs": {
            "evidence_manifest_file_count": len(manifest.entries),
            "evidence_manifest_sha256": manifest.digest(),
            "notice_ledger_sha256": notices.sha256,
            "sessions_sha256": sessions_input.sha256,
        },
        "missing_monthly_report_month_count": len(missing_months),
        "missing_monthly_report_months": missing_months,
        "monthly_reports": {
            "gap_counts": {reason: gap_counts[reason] for reason in sorted(gap_counts)},
            "missing_months": missing_details,
            "pre_baseline_valid_excluded": monthly.pre_baseline_count,
            "recovered_wrapped_reports": monthly.recovered_count,
            "valid_reports_in_baseline": monthly.valid_in_baseline,
            "valid_reports_total": monthly.valid_count,
        },
        "notice_ledger": {
            "active_actions": sum(
                len(items) for items in notices.active_by_index.values()
            ),
            "active_by_index": {
                index: len(notices.active_by_index[index]) for index in sorted(INDEXES)
            },
            "cancelled_actions": notices.cancelled_count,
            "cancelled_by_index": {
                index: notices.cancelled_by_index[index] for index in sorted(INDEXES)
            },
            "duplicate_rows_collapsed": notices.duplicate_rows,
            "nifty200_notices_admitted_as_proof": False,
            "raw_by_index": notices.raw_by_index,
            "raw_rows": notices.raw_rows,
            "resolved_keys": notices.resolved_keys,
            "source_documents": notices.source_documents,
        },
        "official_capture_counts": {
            "admissible_captures": len(admissible_captures),
            "archived_receipts_validated": len(archived),
            "by_index": capture_counts_by_index,
            "contradiction_excluded_captures": len(contradiction_excluded_captures),
            "direct_same_session_cutoff_captures": sum(
                proof_by_index[index]["direct_capture_count"]
                for index in sorted(INDEXES)
            ),
            "duplicate_receipts_collapsed": duplicate_captures,
            "pre_baseline_excluded": len(pre_baseline_captures),
            "pre_open_session_captures_excluded": len(pre_open_captures),
            "same_session_after_cutoff_captures": sum(
                proof_by_index[index]["after_cutoff_capture_count"]
                for index in sorted(INDEXES)
            ),
            "same_session_receipts_validated": len(same_session),
            "total_valid_captures": len(archived) + len(same_session) + len(v2),
            "unique_valid_captures": len(captures),
            "v2_receipts_by_index": {
                index: sum(1 for capture in v2 if capture.index == index)
                for index in sorted(INDEXES)
            },
            "v2_receipts_validated": len(v2),
        },
        "official_checkpoint_counts": {
            "by_index": by_index_checkpoints,
            "chain_proven_sessions": sum(
                by_index_checkpoints[index]["chain_proven_sessions"]
                for index in sorted(INDEXES)
            ),
            "consecutive_pairs": sum(
                by_index_checkpoints[index]["consecutive_pairs"]
                for index in sorted(INDEXES)
            ),
            "direct_proven_sessions": sum(
                by_index_checkpoints[index]["direct_proven_sessions"]
                for index in sorted(INDEXES)
            ),
            "empty_pairs": sum(
                by_index_checkpoints[index]["empty_pairs"] for index in sorted(INDEXES)
            ),
            "failed_pairs": sum(
                by_index_checkpoints[index]["failed_pairs"] for index in sorted(INDEXES)
            ),
            "pair_outcomes": {
                reason: total_pair_outcomes[reason]
                for reason in sorted(total_pair_outcomes)
            },
            "reconciled_pairs": sum(
                by_index_checkpoints[index]["reconciled_pairs"]
                for index in sorted(INDEXES)
            ),
        },
        "proven_segments": proven_segments,
        "recovery_capture_digests": {
            "by_index": {
                index: sum(1 for capture in v2 if capture.index == index)
                for index in sorted(INDEXES)
            },
            "count": len(v2),
            "entries": recovery_entries,
        },
        "schema": SCHEMA,
        "sessions": {
            "count": len(sessions),
            "first": sessions[0].isoformat(),
            "last": sessions[-1].isoformat(),
        },
        "state_row_count": len(sessions) * len(INDEXES),
        "third_party": {
            "overlapping_identical_pairs": overlapping_identical,
            "valid_snapshots": len(snapshots),
        },
    }
    csv_stream = io.StringIO(newline="")
    writer = csv.writer(csv_stream, lineterminator="\n")
    writer.writerow(
        [
            "index",
            "session",
            "state",
            "reason",
            "evidence_digest",
            "segment_id",
        ]
    )
    for session in sessions:
        for index in ("nifty200", "nifty500"):
            row = classification[(session, index)]
            writer.writerow(
                [
                    index,
                    session.isoformat(),
                    row.state,
                    row.reason,
                    row.evidence_digest,
                    row.segment_id,
                ]
            )
    return output, csv_stream.getvalue()


def _summary_line(output: dict[str, Any]) -> str:
    counts = output["indexes"]
    parts = [
        "status=ok",
        f"schema={SCHEMA}",
        f"sessions={output['sessions']['count']}",
        f"rows={output['state_row_count']}",
        "all_sessions_proven=" + ("true" if output["all_sessions_proven"] else "false"),
    ]
    parts.extend(
        f"{index}_{state.lower()}={counts[index]['state_counts'][state]}"
        for index in ("nifty500", "nifty200")
        for state in STATES
    )
    return " ".join(parts) + "\n"


def _run_ledger(args: argparse.Namespace) -> int:
    data_root = Path(args.data_root)
    notice_path = Path(args.notice_ledger)
    sessions_path = Path(args.sessions)
    output_json = Path(args.output_json)
    output_csv = Path(args.output_csv) if args.output_csv else None
    as_of = _strict_date(args.as_of, "as-of") if args.as_of is not None else None
    root, notice_path, sessions_path = _validate_output_paths(
        data_root=data_root,
        notice_path=notice_path,
        sessions_path=sessions_path,
        output_json=output_json,
        output_csv=output_csv,
    )
    sessions_input = load_sessions(sessions_path, as_of)
    notices = load_notice_ledger(notice_path)
    manifest, excluded = _scan_manifest(root)
    monthly = load_monthly_reports(root)
    archived = load_archived_captures(root)
    same_session = load_same_session_captures(root)
    v2 = load_v2_captures(root)
    captures, duplicate_captures = _collapse_capture_receipts(
        archived + same_session + v2
    )
    snapshots, overlapping_identical = load_point_in_time_snapshots(root)
    output, csv_text = _build_ledger_output(
        root=root,
        sessions_input=sessions_input,
        notices=notices,
        manifest=manifest,
        excluded=excluded,
        monthly=monthly,
        archived=archived,
        same_session=same_session,
        v2=v2,
        captures=captures,
        duplicate_captures=duplicate_captures,
        snapshots=snapshots,
        overlapping_identical=overlapping_identical,
        as_of=as_of,
    )
    json_text = json.dumps(output, sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    _write_output(output_json, json_text.encode("utf-8"))
    if output_csv is not None:
        _write_output(output_csv, csv_text.encode("utf-8"))
    sys.stdout.write(_summary_line(output))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _ArgumentParser(prog="historical-membership-ledger")
    parser.add_argument("--data-root", required=True)
    parser.add_argument(
        "--notice-ledger",
        default="research/rotation_challenger/historical_membership_notices.csv",
    )
    parser.add_argument("--sessions", required=True)
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--output-csv")
    parser.add_argument("--as-of")
    try:
        args = parser.parse_args(argv)
        return _run_ledger(args)
    except LedgerError as error:
        sys.stderr.write(f"error: {error}\n")
        return 2
    except Exception:  # noqa: BLE001 - CLI must fail closed with sanitized text
        sys.stderr.write("error: ledger validation failed\n")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
