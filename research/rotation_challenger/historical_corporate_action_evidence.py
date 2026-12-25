"""Deterministic read-only historical corporate-action evidence ledger.

The utility validates retained official NSE annual corporate-action snapshots,
deduplicates identical events while preserving every snapshot face-value
observation, quarantines same-series term conflicts, and admits only
conflict-free, unambiguous retrospective equity split/bonus unit factors.

Only the explicit ``build`` subcommand is supported::

    historical_corporate_action_evidence.py build \
        --data-root <root> --output-json <file> \
        [--output-actions <file>] [--output-factors <file>] \
        [--output-gaps <file>]

Outputs must be outside the data root and cannot overwrite inputs.  The
utility performs no network calls and never mutates the data root.  All rows
carry retrospective evidence labels and ``decision_time_proven=false``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import stat
import sys
import tempfile
from collections import Counter, defaultdict
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

SCHEMA: Final = "historical-corporate-action-evidence@v1"
GAPS_SCHEMA: Final = "historical-corporate-action-gaps@v1"
SUMMARY_VERSION: Final = 1
ACTION_EVIDENCE_LABEL: Final = "RETROSPECTIVE_OFFICIAL_ACTION_SNAPSHOT"
UNIT_FACTOR_EVIDENCE_LABEL: Final = "RETROSPECTIVE_OFFICIAL_UNIT_FACTOR"

MAX_SNAPSHOT_BYTES: Final = 2_000_000
MAX_SNAPSHOT_EVENTS: Final = 20_000

EVENT_KEYS: Final = (
    "bcEndDate",
    "bcStartDate",
    "caBroadcastDate",
    "comp",
    "exDate",
    "faceVal",
    "ind",
    "isin",
    "ndEndDate",
    "ndStartDate",
    "recDate",
    "series",
    "subject",
    "symbol",
)
IDENTITY_KEYS: Final = tuple(key for key in EVENT_KEYS if key != "faceVal")
OPTIONAL_DATE_KEYS: Final = (
    "bcEndDate",
    "bcStartDate",
    "ndEndDate",
    "ndStartDate",
    "recDate",
)
REQUIRED_TEXT_KEYS: Final = ("comp", "exDate", "series", "subject", "symbol")
EQUITY_SERIES: Final = frozenset({"EQ", "BE"})

CATEGORIES: Final = (
    "NON_EQUITY_SERIES_OUT_OF_SCOPE",
    "TERMINAL_OR_SUSPENSION_EVENT",
    "EQUITY_SPLIT_UNIT_FACTOR",
    "EQUITY_BONUS_UNIT_FACTOR",
    "INVALID_UNIT_FACTOR_TERMS",
    "UNSUPPORTED_NON_EQUITY_UNIT_ACTION",
    "UNSUPPORTED_COMPOUND_ACTION",
    "CAPITAL_RECONSTRUCTION",
    "CASH_DIVIDEND_OR_DISTRIBUTION",
    "RIGHTS_OFFER",
    "BUYBACK",
    "RESTRUCTURING_SCHEME",
    "MEETING_ONLY",
    "UNCLASSIFIED_ACTION",
)
STATUSES: Final = (
    "RETROSPECTIVE_UNIT_FACTOR_ADMITTED",
    "ISIN_UNAVAILABLE_QUARANTINED",
    "SAME_DATE_UNIT_FACTOR_CONFLICT",
    "CONFLICT_QUARANTINED",
    "NON_EQUITY_SERIES_OUT_OF_SCOPE",
    "TERMINAL_PROCEEDS_UNAVAILABLE",
    "UNSUPPORTED_NON_EQUITY_UNIT_ACTION",
    "UNSUPPORTED_COMPOUND_ACTION",
    "INVALID_UNIT_FACTOR_TERMS",
    "UNSUPPORTED_TERMS",
    "ENTITLEMENT_NOT_ADMITTED_RETROSPECTIVE_ONLY",
    "ENTITLEMENT_NOT_ADMITTED_TERMS_UNVERIFIED",
    "NO_MANDATORY_HOLDING_ENTITLEMENT",
    "TERMS_AND_SUCCESSORS_UNRESOLVED",
    "NO_ECONOMIC_ENTITLEMENT",
    "REQUIRES_REVIEW",
)
GAP_REASON_KEYS: Final = (
    "UNAVAILABLE_PRE_2013_CORPORATE_ACTIONS",
    "RETROSPECTIVE_ONLY_NO_PUBLICATION_TIMESTAMPS",
    "ACTION_TERM_CONFLICT_GROUPS",
    "ACTION_TERM_CONFLICT_VARIANTS",
    "SAME_DATE_UNIT_FACTOR_CONFLICTS",
    "SAME_DATE_UNIT_FACTOR_CONFLICT_EVENTS",
    "DELISTING_SUSPENSION_TERMINAL_EVIDENCE_UNAVAILABLE",
    "LAST_PRICE_NOT_TERMINAL_PROCEEDS",
    "CASH_DIVIDEND_ENTITLEMENT_NOT_ADMITTED",
    "RIGHTS_ENTITLEMENT_NOT_ADMITTED",
    "RESTRUCTURING_TERMS_AND_SUCCESSORS_UNRESOLVED",
    "CAPITAL_RECONSTRUCTION_UNSUPPORTED",
    "INVALID_UNIT_FACTOR_TERMS",
    "UNSUPPORTED_NON_EQUITY_UNIT_ACTION",
    "UNSUPPORTED_COMPOUND_ACTION",
    "MISSING_ISIN",
    "UNCLASSIFIED_ACTION_REQUIRES_REVIEW",
)
TERMINAL_MARKERS: Final = (
    "delisting",
    "suspension",
    "struck_off",
    "winding_up",
    "liquidation",
    "dissolution",
)

SNAPSHOT_FILENAME_RE: Final = re.compile(r"[0-9a-f]{64}\.json\Z")
YEAR_DIR_RE: Final = re.compile(r"year=([0-9]{4})\Z")
ISIN_RE: Final = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
SYMBOL_RE: Final = re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,63}\Z")
SERIES_RE: Final = re.compile(r"[A-Z0-9]{1,8}\Z")
DECIMAL_RE: Final = re.compile(r"[0-9]+(?:\.[0-9]+)?\Z")
EX_DATE_RE: Final = re.compile(r"[0-9]{2}-[A-Z][a-z]{2}-[0-9]{4}\Z")

UNIT_BONUS_RE: Final = re.compile(r"\bbonus\b", re.IGNORECASE | re.ASCII)
UNIT_SPLIT_RE: Final = re.compile(
    r"\bsplit\b|sub[\s-]?division|\bfv\s+splt\b", re.IGNORECASE | re.ASCII
)
NON_EQUITY_RE: Final = re.compile(
    r"\b(?:preference|preferred|debentures?|ncrps|bonds?|units?)\b",
    re.IGNORECASE | re.ASCII,
)
OTHER_ACTION_RE: Final = re.compile(
    r"\b(?:"
    r"dividend\w*|dividned|divdend|divident|divided|div|"
    r"interim\s+div\w*|int\s+div\w*|ividend|"
    r"distribut\w*|interest\w*|"
    r"agm|egm|meeting|meeing|meeeting|meetig|meetin|meetng|meting|meteing|"
    r"general\s+meet\w*|e[-\s]?voting|postal\s+ballot|ballot|"
    r"scheme|sheme|arrangement|arangement|merger|demerger|de[-\s]?merger|"
    r"amalgamat\w*|rights?|buy[-\s]?back|buyback|"
    r"restructur\w*"
    r")\b",
    re.IGNORECASE | re.ASCII,
)
CAPITAL_RECONSTRUCTION_RE: Final = re.compile(
    r"\bconsolidat(?:e|ed|es|ing|ion)\b|"
    r"\breverse\s+split\b|"
    r"\bcapital\s+reduction\b|"
    r"\bcapital\s+reduc\w*\b|"
    r"\bcapital\s+reconstruction\b|"
    r"\breduction\s+of\s+capital\b",
    re.IGNORECASE | re.ASCII,
)
DIVIDEND_RE: Final = re.compile(
    r"\b(?:dividend\w*|dividned|divdend|dividdend|divident|divided|"
    r"ividend|div|distribut\w*|interest\w*)\b",
    re.IGNORECASE | re.ASCII,
)
RIGHTS_RE: Final = re.compile(r"\brights?\b", re.IGNORECASE | re.ASCII)
BUYBACK_RE: Final = re.compile(
    r"\bbuy[\s-]?back\b|\bbuyback\b", re.IGNORECASE | re.ASCII
)
RESTRUCTURING_RE: Final = re.compile(
    r"\bmerger\b|\bdemerger\b|\bde[\s-]?merger\b|\bamalgamat\w*\b|"
    r"\bscheme\b|\bsheme\b|\barangement\b|\brestructur\w*\b",
    re.IGNORECASE | re.ASCII,
)
MEETING_RE: Final = re.compile(
    r"\b(?:agm|egm|meeting|meeing|meeeting|meetig|meetin|meetng|meting|meteing|"
    r"general\s+meet\w*|e[-\s]?voting|postal\s+ballot|ballot)\b",
    re.IGNORECASE | re.ASCII,
)

_AMOUNT_PATTERN: Final = r"(?:(?:rs|re|inr)\.?\s*)?([0-9]+(?:\.[0-9]+)?)(?:\s*/\s*-)?"
_PER_SHARE_PATTERN: Final = r"(?:\s*(?:per(?:\s+(?:share|sh))?|each))?"
_REVISION_SUFFIX_PATTERN: Final = (
    r"(?:\s*\(\s*(?:(?:purpose|record\s+date)\s+)?revised\s*\))*"
)
_SPLIT_LEAD_PATTERN: Final = (
    r"(?:"
    r"face\s+val(?:ue|us)?\s+split(?:\s*\(\s*sub[\s-]?division\s*\))?"
    r"|sub[\s-]?division"
    r"|fv\s+splt"
    r")"
)
SPLIT_TERMS_RE: Final = re.compile(
    rf"^{_SPLIT_LEAD_PATTERN}\s*(?:[:\-]\s*)?(?:from\s+|frm\s+)?"
    rf"{_AMOUNT_PATTERN}{_PER_SHARE_PATTERN}\s+to\s+"
    rf"{_AMOUNT_PATTERN}{_PER_SHARE_PATTERN}"
    rf"{_REVISION_SUFFIX_PATTERN}\s*\.?$",
    re.IGNORECASE | re.ASCII,
)
BONUS_TERMS_RE: Final = re.compile(
    rf"^bonus(?:\s+issue)?(?:-\s*|\s+)([0-9]+)\s*:\s*([0-9]+)"
    rf"{_REVISION_SUFFIX_PATTERN}\s*\.?$",
    re.IGNORECASE | re.ASCII,
)

_TERMINAL_PATTERNS: Final = (
    ("delisting", re.compile(r"\bdelist(?:ed|ing|ment|s)?\b", re.IGNORECASE)),
    (
        "suspension",
        re.compile(r"\bsuspend(?:ed|ing|s)?\b|\bsuspension\b", re.IGNORECASE),
    ),
    ("struck_off", re.compile(r"\bstruck[\s-]+off\b", re.IGNORECASE)),
    ("winding_up", re.compile(r"\bwinding[\s-]+up\b", re.IGNORECASE)),
    (
        "liquidation",
        re.compile(r"\bliquidat(?:e|ed|es|ing|ion|ions|or|ors)\b", re.IGNORECASE),
    ),
    (
        "dissolution",
        re.compile(r"\bdissol(?:ve|ved|ves|ving|ution)\b", re.IGNORECASE),
    ),
)

ACTION_CSV_HEADER: Final = [
    "event_sha256",
    "ex_date",
    "symbol",
    "isin",
    "isin_normalized",
    "isin_available",
    "series",
    "company",
    "subject",
    "category",
    "status",
    "conflict_flag",
    "conflict_group_id",
    "conflict_variant_count",
    "same_date_factor_conflict_flag",
    "same_date_factor_conflict_group_id",
    "same_date_factor_conflict_peer_count",
    "factor_kind",
    "price_factor_numerator",
    "price_factor_denominator",
    "share_multiplier_numerator",
    "share_multiplier_denominator",
    "record_date",
    "book_closure_start_date",
    "book_closure_end_date",
    "next_date_start",
    "next_date_end",
    "ca_broadcast_date",
    "face_value_observations",
    "face_value_observation_count",
    "source_snapshot_indices",
    "evidence_label",
    "decision_time_proven",
]
UNIT_FACTOR_CSV_HEADER: Final = [
    "event_sha256",
    "ex_date",
    "symbol",
    "isin",
    "isin_normalized",
    "series",
    "company",
    "subject",
    "category",
    "factor_kind",
    "parsed_old_face_value",
    "parsed_new_face_value",
    "bonus_ratio_numerator",
    "bonus_ratio_denominator",
    "price_factor_numerator",
    "price_factor_denominator",
    "share_multiplier_numerator",
    "share_multiplier_denominator",
    "record_date",
    "face_value_observations",
    "face_value_observation_count",
    "source_snapshot_indices",
    "evidence_label",
    "decision_time_proven",
]


class CorporateActionEvidenceError(ValueError):
    """Sanitized fail-closed validation error."""


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise CorporateActionEvidenceError("invalid command line arguments")


def _fail(message: str) -> None:
    raise CorporateActionEvidenceError(message)


@dataclass(frozen=True, slots=True)
class _SnapshotSource:
    year: int
    sha256: str
    path: Path


@dataclass(frozen=True, slots=True)
class _FactorTerms:
    factor_kind: str
    parsed_old_face_value: str
    parsed_new_face_value: str
    bonus_ratio_numerator: str
    bonus_ratio_denominator: str
    price_factor_numerator: str
    price_factor_denominator: str
    share_multiplier_numerator: str
    share_multiplier_denominator: str


@dataclass(slots=True)
class _CanonicalEvent:
    event_sha256: str
    identity: dict[str, Any]
    ex_date: date
    observations: dict[Any, set[int]]
    source_indices: set[int]
    category: str = ""
    status: str = ""
    terms: _FactorTerms | None = None
    conflict_flag: bool = False
    conflict_group_id: str = ""
    conflict_variant_count: int = 0
    same_date_factor_conflict_flag: bool = False
    same_date_factor_conflict_group_id: str = ""
    same_date_factor_conflict_peer_count: int = 0


@dataclass(slots=True)
class _LoadedEvidence:
    manifest: list[dict[str, Any]]
    events: dict[str, _CanonicalEvent]
    full_field_record_count: int
    full_field_by_year: dict[int, int]
    raw_event_count: int
    raw_missing_isin_count: int
    raw_by_year: dict[int, int]
    manifest_digest: str
    raw_digest: str
    full_field_digest: str
    canonical_digest: str
    sources: list[_SnapshotSource]


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


def _bool_text(value: bool) -> str:
    return "true" if value else "false"


def _csv_bytes(header: list[str], rows: list[dict[str, str]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows([[row.get(column, "") for column in header] for row in rows])
    return buffer.getvalue().encode("utf-8")


def _has_control_chars(value: str) -> bool:
    return any(ord(char) < 32 or ord(char) == 127 for char in value)


def _require_text(value: object, context: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        _fail(f"{context} invalid")
    if _has_control_chars(value):
        _fail(f"{context} invalid")
    if not allow_empty and not value.strip():
        _fail(f"{context} invalid")
    return value


@lru_cache(maxsize=16384)
def _parse_date_text(value: str) -> date:
    parsed = datetime.strptime(value, "%d-%b-%Y").date()
    if parsed.strftime("%d-%b-%Y") != value:
        _fail("snapshot event date invalid")
    return parsed


def _parse_event_date(value: object, context: str) -> date:
    if not isinstance(value, str) or EX_DATE_RE.fullmatch(value) is None:
        _fail(f"{context} invalid")
    if _has_control_chars(value):
        _fail(f"{context} invalid")
    try:
        return _parse_date_text(value)
    except (ValueError, CorporateActionEvidenceError):
        _fail(f"{context} invalid")


def _validate_timestamp(value: object, context: str) -> None:
    if value is None:
        return
    if not isinstance(value, str) or not value or _has_control_chars(value):
        _fail(f"{context} invalid")
    text = value.strip()
    if text != value or "T" not in text:
        _fail(f"{context} invalid")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        _fail(f"{context} invalid")
    if parsed.utcoffset() is None:
        _fail(f"{context} invalid")


def _validate_face_value(value: object) -> None:
    if value is None:
        return
    if not isinstance(value, str) or DECIMAL_RE.fullmatch(value) is None:
        _fail("snapshot event face value invalid")
    try:
        parsed = Decimal(value)
    except InvalidOperation:
        _fail("snapshot event face value invalid")
    if not parsed.is_finite() or parsed <= 0:
        _fail("snapshot event face value invalid")


def _validate_isin(value: object) -> None:
    if not isinstance(value, str) or _has_control_chars(value):
        _fail("snapshot event ISIN invalid")
    if value.strip() in {"", "-"}:
        return
    if ISIN_RE.fullmatch(value) is None:
        _fail("snapshot event ISIN invalid")


def _validate_event(raw_event: object, year: int) -> dict[str, Any]:
    if not isinstance(raw_event, dict) or set(raw_event.keys()) != set(EVENT_KEYS):
        _fail("snapshot event schema invalid")
    event: dict[str, Any] = {}
    for key in REQUIRED_TEXT_KEYS:
        event[key] = _require_text(raw_event[key], "snapshot event field")
    if SYMBOL_RE.fullmatch(event["symbol"]) is None:
        _fail("snapshot event symbol invalid")
    if SERIES_RE.fullmatch(event["series"]) is None:
        _fail("snapshot event series invalid")
    parsed_ex_date = _parse_event_date(event["exDate"], "snapshot event exDate")
    if parsed_ex_date.year != year:
        _fail("snapshot event year invalid")
    event["ind"] = _require_text(
        raw_event["ind"], "snapshot event field", allow_empty=True
    )
    for key in OPTIONAL_DATE_KEYS:
        value = _require_text(raw_event[key], "snapshot event date", allow_empty=True)
        if value != "-":
            _parse_event_date(value, "snapshot event date")
        event[key] = value
    face_val = raw_event["faceVal"]
    _validate_face_value(face_val)
    event["faceVal"] = face_val
    isin = raw_event["isin"]
    _validate_isin(isin)
    event["isin"] = isin
    _validate_timestamp(raw_event["caBroadcastDate"], "snapshot broadcast timestamp")
    event["caBroadcastDate"] = raw_event["caBroadcastDate"]
    return event


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            _fail("snapshot JSON invalid")
        result[key] = value
    return result


def _reject_nonfinite(value: str) -> Any:
    del value
    _fail("snapshot JSON invalid")


def _parse_snapshot_json(raw: bytes) -> list[Any]:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        _fail("snapshot JSON invalid")
    try:
        value = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_nonfinite,
        )
    except CorporateActionEvidenceError:
        raise
    except ValueError:
        _fail("snapshot JSON invalid")
    if not isinstance(value, list):
        _fail("snapshot JSON invalid")
    if len(value) > MAX_SNAPSHOT_EVENTS:
        _fail("snapshot event count invalid")
    return value


def _check_directory(path: Path, missing_message: str) -> None:
    try:
        if path.is_symlink():
            _fail("action source path invalid")
        if not path.exists():
            _fail(missing_message)
        if not path.is_dir():
            _fail("action source path invalid")
    except CorporateActionEvidenceError:
        raise
    except OSError:
        _fail("action source path invalid")


def _discover_snapshot_sources(root: Path) -> list[_SnapshotSource]:  # noqa: C901
    corporate_dir = root / "corporate-actions"
    source_dir = corporate_dir / "source=nse"
    _check_directory(corporate_dir, "action source unavailable")
    try:
        corporate_entries = sorted(corporate_dir.iterdir(), key=lambda item: item.name)
    except OSError:
        _fail("action source unreadable")
    for entry in corporate_entries:
        try:
            if entry.name != "source=nse" or entry.is_symlink() or not entry.is_dir():
                _fail("unexpected action source entry")
        except OSError:
            _fail("action source entry invalid")
    _check_directory(source_dir, "action source unavailable")
    try:
        source_entries = sorted(source_dir.iterdir(), key=lambda item: item.name)
    except OSError:
        _fail("action source unreadable")
    if not source_entries:
        _fail("corporate action snapshots unavailable")
    year_directories: list[tuple[int, Path]] = []
    for entry in source_entries:
        try:
            if entry.is_symlink() or not entry.is_dir():
                _fail("action source entry invalid")
        except OSError:
            _fail("action source entry invalid")
        match = YEAR_DIR_RE.fullmatch(entry.name)
        if match is None:
            _fail("invalid year directory")
        year = int(match.group(1))
        if year < 1 or year > 9999:
            _fail("invalid year directory")
        year_directories.append((year, entry))
    if not year_directories:
        _fail("corporate action snapshots unavailable")
    sources: list[_SnapshotSource] = []
    seen_hashes: set[str] = set()
    for year, directory in sorted(year_directories, key=lambda item: item[0]):
        try:
            entries = sorted(directory.iterdir(), key=lambda item: item.name)
        except OSError:
            _fail("snapshot directory unreadable")
        if not entries:
            _fail("snapshot missing")
        for entry in entries:
            try:
                if entry.is_symlink():
                    _fail("snapshot path invalid")
                info = entry.lstat()
            except CorporateActionEvidenceError:
                raise
            except OSError:
                _fail("snapshot path invalid")
            if not stat.S_ISREG(info.st_mode):
                _fail("snapshot path invalid")
            match = SNAPSHOT_FILENAME_RE.fullmatch(entry.name)
            if match is None:
                _fail("snapshot filename invalid")
            sha = entry.name[:-5]
            if sha in seen_hashes:
                _fail("duplicate snapshot")
            seen_hashes.add(sha)
            sources.append(_SnapshotSource(year=year, sha256=sha, path=entry))
    sources.sort(key=lambda item: (item.year, item.sha256))
    return sources


def _read_snapshot(
    source: _SnapshotSource,
) -> tuple[list[dict[str, Any]], int]:
    try:
        if source.path.is_symlink():
            _fail("snapshot path invalid")
        info = source.path.lstat()
        if not stat.S_ISREG(info.st_mode):
            _fail("snapshot path invalid")
        if info.st_size > MAX_SNAPSHOT_BYTES:
            _fail("snapshot too large")
        raw = source.path.read_bytes()
    except CorporateActionEvidenceError:
        raise
    except OSError:
        _fail("snapshot unreadable")
    if len(raw) > MAX_SNAPSHOT_BYTES:
        _fail("snapshot too large")
    if _sha256(raw) != source.sha256:
        _fail("snapshot digest mismatch")
    parsed = _parse_snapshot_json(raw)
    events = [_validate_event(item, source.year) for item in parsed]
    return events, len(raw)


def _load_snapshots(sources: list[_SnapshotSource]) -> _LoadedEvidence:  # noqa: C901
    manifest: list[dict[str, Any]] = []
    events: dict[str, _CanonicalEvent] = {}
    full_hashes: set[str] = set()
    full_hash_years: dict[str, int] = {}
    raw_by_year: Counter[int] = Counter()
    raw_hasher = hashlib.sha256()
    raw_event_count = 0
    raw_missing_isin_count = 0
    for index, source in enumerate(sources):
        raw_events, raw_size = _read_snapshot(source)
        snapshot_full: set[str] = set()
        snapshot_canonical: set[str] = set()
        for event in raw_events:
            identity = {key: event[key] for key in IDENTITY_KEYS}
            identity_hash = _sha256(_canonical_bytes(identity))
            full_bytes = _canonical_bytes(event)
            full_hash = _sha256(full_bytes)
            snapshot_full.add(full_hash)
            snapshot_canonical.add(identity_hash)
            full_hashes.add(full_hash)
            if full_hash not in full_hash_years:
                full_hash_years[full_hash] = int(event["exDate"][-4:])
            raw_hasher.update(full_bytes)
            raw_hasher.update(b"\n")
            raw_event_count += 1
            raw_by_year[source.year] += 1
            if not _isin_available(event["isin"]):
                raw_missing_isin_count += 1
            record = events.get(identity_hash)
            if record is None:
                record = _CanonicalEvent(
                    event_sha256=identity_hash,
                    identity=identity,
                    ex_date=_parse_date_text(event["exDate"]),
                    observations={},
                    source_indices=set(),
                )
                events[identity_hash] = record
            elif record.identity != identity:
                _fail("snapshot event hash collision")
            face_value = event["faceVal"]
            record.observations.setdefault(face_value, set()).add(index)
            record.source_indices.add(index)
        manifest.append(
            {
                "index": index,
                "year": source.year,
                "sha256": source.sha256,
                "bytes": raw_size,
                "raw_event_count": len(raw_events),
                "full_field_record_count": len(snapshot_full),
                "canonical_event_count": len(snapshot_canonical),
            }
        )
    full_field_by_year = dict(Counter(full_hash_years.values()))
    return _LoadedEvidence(
        manifest=manifest,
        events=events,
        full_field_record_count=len(full_hashes),
        full_field_by_year=full_field_by_year,
        raw_event_count=raw_event_count,
        raw_missing_isin_count=raw_missing_isin_count,
        raw_by_year=dict(raw_by_year),
        manifest_digest=_sha256(_canonical_bytes(manifest)),
        raw_digest=raw_hasher.hexdigest(),
        full_field_digest=_sha256(_canonical_bytes(sorted(full_hashes))),
        canonical_digest=_sha256(_canonical_bytes(sorted(events))),
        sources=sources,
    )


def _normalized_isin(isin: str) -> str:
    if isin.strip() in {"", "-"}:
        return "UNAVAILABLE"
    return isin


def _isin_available(isin: str) -> bool:
    return _normalized_isin(isin) != "UNAVAILABLE"


def _render_face_value(value: Any) -> str:
    return "UNAVAILABLE" if value is None else str(value)


def _face_observation_string(record: _CanonicalEvent) -> tuple[str, int]:
    groups = [
        (_render_face_value(value), sorted(indices))
        for value, indices in record.observations.items()
    ]
    groups.sort(key=lambda item: item[0])
    encoded = ";".join(
        f"{value}:{','.join(str(index) for index in indices)}"
        for value, indices in groups
    )
    return encoded, len(groups)


def _source_indices_string(indices: set[int]) -> str:
    return ",".join(str(index) for index in sorted(indices))


def _fraction_strings(value: Fraction) -> tuple[str, str]:
    return str(value.numerator), str(value.denominator)


def _parse_bonus(subject: str) -> _FactorTerms | None:
    text = " ".join(subject.strip().split())
    match = BONUS_TERMS_RE.fullmatch(text)
    if match is None:
        return None
    try:
        numerator = int(match.group(1))
        denominator = int(match.group(2))
    except ValueError:
        return None
    if numerator <= 0 or denominator <= 0:
        return None
    price_num, price_den = _fraction_strings(
        Fraction(denominator, numerator + denominator)
    )
    mult_num, mult_den = _fraction_strings(
        Fraction(numerator + denominator, denominator)
    )
    return _FactorTerms(
        factor_kind="BONUS",
        parsed_old_face_value="",
        parsed_new_face_value="",
        bonus_ratio_numerator=str(numerator),
        bonus_ratio_denominator=str(denominator),
        price_factor_numerator=price_num,
        price_factor_denominator=price_den,
        share_multiplier_numerator=mult_num,
        share_multiplier_denominator=mult_den,
    )


def _parse_split(subject: str) -> _FactorTerms | None:
    text = " ".join(subject.strip().split())
    match = SPLIT_TERMS_RE.fullmatch(text)
    if match is None:
        return None
    old_text = match.group(1)
    new_text = match.group(2)
    try:
        old_value = Decimal(old_text)
        new_value = Decimal(new_text)
    except InvalidOperation:
        return None
    if (
        not old_value.is_finite()
        or not new_value.is_finite()
        or old_value <= 0
        or new_value <= 0
        or new_value >= old_value
    ):
        return None
    try:
        old_fraction = Fraction(old_value)
        new_fraction = Fraction(new_value)
        price_num, price_den = _fraction_strings(new_fraction / old_fraction)
        mult_num, mult_den = _fraction_strings(old_fraction / new_fraction)
    except (ValueError, ZeroDivisionError):
        return None
    return _FactorTerms(
        factor_kind="SPLIT",
        parsed_old_face_value=old_text,
        parsed_new_face_value=new_text,
        bonus_ratio_numerator="",
        bonus_ratio_denominator="",
        price_factor_numerator=price_num,
        price_factor_denominator=price_den,
        share_multiplier_numerator=mult_num,
        share_multiplier_denominator=mult_den,
    )


def _terminal_markers(subject: str, company: str) -> tuple[str, ...]:
    found: list[str] = []
    for name, pattern in _TERMINAL_PATTERNS:
        if pattern.search(subject) or pattern.search(company):
            found.append(name)
    return tuple(found)


def _terminal_scan_records(
    ordered_events: list[_CanonicalEvent],
) -> list[tuple[_CanonicalEvent, tuple[str, ...]]]:
    scanned: list[tuple[_CanonicalEvent, tuple[str, ...]]] = []
    for record in ordered_events:
        markers = _terminal_markers(record.identity["subject"], record.identity["comp"])
        if markers:
            scanned.append((record, markers))
    scanned.sort(key=lambda item: item[0].event_sha256)
    return scanned


def _classify_event(record: _CanonicalEvent) -> None:  # noqa: C901
    identity = record.identity
    if identity["series"] not in EQUITY_SERIES:
        record.category = "NON_EQUITY_SERIES_OUT_OF_SCOPE"
        record.status = "NON_EQUITY_SERIES_OUT_OF_SCOPE"
        return
    subject = identity["subject"]
    if _terminal_markers(subject, identity["comp"]):
        record.category = "TERMINAL_OR_SUSPENSION_EVENT"
        record.status = "TERMINAL_PROCEEDS_UNAVAILABLE"
        return
    has_bonus = UNIT_BONUS_RE.search(subject) is not None
    has_split = UNIT_SPLIT_RE.search(subject) is not None
    if has_bonus or has_split:
        if NON_EQUITY_RE.search(subject):
            record.category = "UNSUPPORTED_NON_EQUITY_UNIT_ACTION"
            record.status = "UNSUPPORTED_NON_EQUITY_UNIT_ACTION"
            return
        if (has_bonus and has_split) or OTHER_ACTION_RE.search(subject):
            record.category = "UNSUPPORTED_COMPOUND_ACTION"
            record.status = "UNSUPPORTED_COMPOUND_ACTION"
            return
        if CAPITAL_RECONSTRUCTION_RE.search(subject):
            record.category = "CAPITAL_RECONSTRUCTION"
            record.status = "UNSUPPORTED_TERMS"
            return
        terms = _parse_bonus(subject) if has_bonus else _parse_split(subject)
        if terms is None:
            record.category = "INVALID_UNIT_FACTOR_TERMS"
            record.status = "INVALID_UNIT_FACTOR_TERMS"
            return
        record.terms = terms
        record.category = (
            "EQUITY_BONUS_UNIT_FACTOR"
            if terms.factor_kind == "BONUS"
            else "EQUITY_SPLIT_UNIT_FACTOR"
        )
        return
    if DIVIDEND_RE.search(subject):
        record.category = "CASH_DIVIDEND_OR_DISTRIBUTION"
        record.status = "ENTITLEMENT_NOT_ADMITTED_RETROSPECTIVE_ONLY"
        return
    if RIGHTS_RE.search(subject):
        record.category = "RIGHTS_OFFER"
        record.status = "ENTITLEMENT_NOT_ADMITTED_TERMS_UNVERIFIED"
        return
    if BUYBACK_RE.search(subject):
        record.category = "BUYBACK"
        record.status = "NO_MANDATORY_HOLDING_ENTITLEMENT"
        return
    if RESTRUCTURING_RE.search(subject):
        record.category = "RESTRUCTURING_SCHEME"
        record.status = "TERMS_AND_SUCCESSORS_UNRESOLVED"
        return
    if CAPITAL_RECONSTRUCTION_RE.search(subject):
        record.category = "CAPITAL_RECONSTRUCTION"
        record.status = "UNSUPPORTED_TERMS"
        return
    if MEETING_RE.search(subject):
        record.category = "MEETING_ONLY"
        record.status = "NO_ECONOMIC_ENTITLEMENT"
        return
    record.category = "UNCLASSIFIED_ACTION"
    record.status = "REQUIRES_REVIEW"


def _group_id(fields: dict[str, str]) -> str:
    return _sha256(_canonical_bytes(fields))


def _distinct_key(value: Any) -> bytes:
    return _canonical_bytes(value)


def _build_exact_conflicts(
    ordered_events: list[_CanonicalEvent],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str, str, str], list[_CanonicalEvent]] = defaultdict(
        list
    )
    for record in ordered_events:
        identity = record.identity
        key = (
            _normalized_isin(identity["isin"]),
            identity["symbol"],
            identity["exDate"],
            identity["series"],
            identity["subject"],
        )
        grouped[key].append(record)
    groups: list[dict[str, Any]] = []
    for key in sorted(grouped):
        members = grouped[key]
        if len(members) <= 1:
            continue
        group_id = _group_id(
            {
                "normalized_isin": key[0],
                "symbol": key[1],
                "ex_date": key[2],
                "series": key[3],
                "subject": key[4],
            }
        )
        differing_fields = sorted(
            field
            for field in IDENTITY_KEYS
            if len({_distinct_key(member.identity[field]) for member in members}) > 1
        )
        source_indices: set[int] = set()
        variants: list[dict[str, Any]] = []
        for member in sorted(members, key=lambda item: item.event_sha256):
            member.conflict_flag = True
            member.conflict_group_id = group_id
            member.conflict_variant_count = len(members)
            member.status = "CONFLICT_QUARANTINED"
            source_indices.update(member.source_indices)
            observations, observation_count = _face_observation_string(member)
            variants.append(
                {
                    "event_sha256": member.event_sha256,
                    "differing_field_values": {
                        field: member.identity[field] for field in differing_fields
                    },
                    "face_value_observations": observations,
                    "face_value_observation_count": observation_count,
                    "source_snapshot_indices": sorted(member.source_indices),
                }
            )
        groups.append(
            {
                "conflict_group_id": group_id,
                "key": {
                    "normalized_isin": key[0],
                    "symbol": key[1],
                    "ex_date": key[2],
                    "series": key[3],
                    "subject": key[4],
                },
                "variant_count": len(members),
                "differing_fields": differing_fields,
                "source_snapshot_indices": sorted(source_indices),
                "variants": variants,
            }
        )
    groups.sort(key=lambda item: item["conflict_group_id"])
    return groups


def _apply_factor_overlays(
    ordered_events: list[_CanonicalEvent],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str, str, str], list[_CanonicalEvent]] = defaultdict(
        list
    )
    for record in ordered_events:
        if record.terms is None:
            continue
        if record.conflict_flag:
            continue
        identity = record.identity
        if not _isin_available(identity["isin"]):
            record.status = "ISIN_UNAVAILABLE_QUARANTINED"
            continue
        key = (
            _normalized_isin(identity["isin"]),
            identity["symbol"],
            identity["exDate"],
            identity["series"],
            record.terms.factor_kind,
        )
        grouped[key].append(record)
    groups: list[dict[str, Any]] = []
    for key in sorted(grouped):
        members = grouped[key]
        if len(members) == 1:
            members[0].status = "RETROSPECTIVE_UNIT_FACTOR_ADMITTED"
            continue
        group_id = _group_id(
            {
                "normalized_isin": key[0],
                "symbol": key[1],
                "ex_date": key[2],
                "series": key[3],
                "factor_kind": key[4],
            }
        )
        source_indices: set[int] = set()
        for member in members:
            member.status = "SAME_DATE_UNIT_FACTOR_CONFLICT"
            member.same_date_factor_conflict_flag = True
            member.same_date_factor_conflict_group_id = group_id
            member.same_date_factor_conflict_peer_count = len(members)
            source_indices.update(member.source_indices)
        groups.append(
            {
                "same_date_factor_conflict_group_id": group_id,
                "key": {
                    "normalized_isin": key[0],
                    "symbol": key[1],
                    "ex_date": key[2],
                    "series": key[3],
                    "factor_kind": key[4],
                },
                "event_count": len(members),
                "peer_count": len(members),
                "event_sha256s": sorted(member.event_sha256 for member in members),
                "source_snapshot_indices": sorted(source_indices),
            }
        )
    groups.sort(key=lambda item: item["same_date_factor_conflict_group_id"])
    return groups


def _build_multi_series_groups(
    ordered_events: list[_CanonicalEvent],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str, str], list[_CanonicalEvent]] = defaultdict(list)
    for record in ordered_events:
        identity = record.identity
        key = (
            _normalized_isin(identity["isin"]),
            identity["symbol"],
            identity["exDate"],
            identity["subject"],
        )
        grouped[key].append(record)
    groups: list[dict[str, Any]] = []
    for key in sorted(grouped):
        members = grouped[key]
        series = sorted({member.identity["series"] for member in members})
        if len(series) <= 1:
            continue
        groups.append(
            {
                "normalized_isin": key[0],
                "symbol": key[1],
                "ex_date": key[2],
                "subject": key[3],
                "series": series,
                "series_count": len(series),
                "event_sha256s": sorted(member.event_sha256 for member in members),
            }
        )
    return groups


def _action_row(record: _CanonicalEvent) -> dict[str, str]:
    identity = record.identity
    terms = record.terms
    observations, observation_count = _face_observation_string(record)
    broadcast = identity["caBroadcastDate"]
    return {
        "event_sha256": record.event_sha256,
        "ex_date": identity["exDate"],
        "symbol": identity["symbol"],
        "isin": identity["isin"],
        "isin_normalized": _normalized_isin(identity["isin"]),
        "isin_available": _bool_text(_isin_available(identity["isin"])),
        "series": identity["series"],
        "company": identity["comp"],
        "subject": identity["subject"],
        "category": record.category,
        "status": record.status,
        "conflict_flag": _bool_text(record.conflict_flag),
        "conflict_group_id": record.conflict_group_id,
        "conflict_variant_count": str(record.conflict_variant_count),
        "same_date_factor_conflict_flag": _bool_text(
            record.same_date_factor_conflict_flag
        ),
        "same_date_factor_conflict_group_id": (
            record.same_date_factor_conflict_group_id
        ),
        "same_date_factor_conflict_peer_count": str(
            record.same_date_factor_conflict_peer_count
        ),
        "factor_kind": terms.factor_kind if terms is not None else "",
        "price_factor_numerator": (
            terms.price_factor_numerator if terms is not None else ""
        ),
        "price_factor_denominator": (
            terms.price_factor_denominator if terms is not None else ""
        ),
        "share_multiplier_numerator": (
            terms.share_multiplier_numerator if terms is not None else ""
        ),
        "share_multiplier_denominator": (
            terms.share_multiplier_denominator if terms is not None else ""
        ),
        "record_date": identity["recDate"],
        "book_closure_start_date": identity["bcStartDate"],
        "book_closure_end_date": identity["bcEndDate"],
        "next_date_start": identity["ndStartDate"],
        "next_date_end": identity["ndEndDate"],
        "ca_broadcast_date": broadcast if isinstance(broadcast, str) else "",
        "face_value_observations": observations,
        "face_value_observation_count": str(observation_count),
        "source_snapshot_indices": _source_indices_string(record.source_indices),
        "evidence_label": ACTION_EVIDENCE_LABEL,
        "decision_time_proven": "false",
    }


def _unit_factor_row(record: _CanonicalEvent) -> dict[str, str]:
    identity = record.identity
    terms = record.terms
    if terms is None:
        _fail("unit factor state invalid")
    observations, observation_count = _face_observation_string(record)
    return {
        "event_sha256": record.event_sha256,
        "ex_date": identity["exDate"],
        "symbol": identity["symbol"],
        "isin": identity["isin"],
        "isin_normalized": _normalized_isin(identity["isin"]),
        "series": identity["series"],
        "company": identity["comp"],
        "subject": identity["subject"],
        "category": record.category,
        "factor_kind": terms.factor_kind,
        "parsed_old_face_value": terms.parsed_old_face_value,
        "parsed_new_face_value": terms.parsed_new_face_value,
        "bonus_ratio_numerator": terms.bonus_ratio_numerator,
        "bonus_ratio_denominator": terms.bonus_ratio_denominator,
        "price_factor_numerator": terms.price_factor_numerator,
        "price_factor_denominator": terms.price_factor_denominator,
        "share_multiplier_numerator": terms.share_multiplier_numerator,
        "share_multiplier_denominator": terms.share_multiplier_denominator,
        "record_date": identity["recDate"],
        "face_value_observations": observations,
        "face_value_observation_count": str(observation_count),
        "source_snapshot_indices": _source_indices_string(record.source_indices),
        "evidence_label": UNIT_FACTOR_EVIDENCE_LABEL,
        "decision_time_proven": "false",
    }


def _split_observation_bucket(record: _CanonicalEvent) -> str:
    if any(value is None for value in record.observations):
        return "missing"
    terms = record.terms
    if terms is None:
        _fail("unit factor state invalid")
    parsed_new = Decimal(terms.parsed_new_face_value)
    for value in record.observations:
        if Decimal(str(value)) != parsed_new:
            return "contains_differing_snapshot_current_face_value"
    return "all_observations_match_parsed_new_face_value"


def _summary_evidence() -> dict[str, Any]:
    return {
        "action_label": ACTION_EVIDENCE_LABEL,
        "unit_factor_label": UNIT_FACTOR_EVIDENCE_LABEL,
        "decision_time_proven": False,
        "retrospective_only": True,
    }


def _build_payloads(  # noqa: C901
    loaded: _LoadedEvidence, outputs: dict[str, Path | None]
) -> tuple[bytes, bytes, bytes, bytes]:
    ordered_events = sorted(
        loaded.events.values(),
        key=lambda record: (
            record.ex_date,
            record.identity["symbol"],
            record.identity["series"],
            record.identity["subject"],
            record.event_sha256,
        ),
    )
    for record in ordered_events:
        _classify_event(record)
    exact_groups = _build_exact_conflicts(ordered_events)
    same_date_groups = _apply_factor_overlays(ordered_events)
    multi_series_groups = _build_multi_series_groups(ordered_events)

    category_counts = dict.fromkeys(CATEGORIES, 0)
    status_counts = dict.fromkeys(STATUSES, 0)
    series_counter: Counter[str] = Counter()
    for record in ordered_events:
        category_counts[record.category] += 1
        status_counts[record.status] += 1
        series_counter[record.identity["series"]] += 1
    series_counts = {key: series_counter[key] for key in sorted(series_counter)}

    merged_events = [
        record for record in ordered_events if len(record.observations) > 1
    ]
    merged_count = len(merged_events)
    years = sorted({entry["year"] for entry in loaded.manifest})
    year_events: dict[int, list[_CanonicalEvent]] = {year: [] for year in years}
    for record in ordered_events:
        year_events.setdefault(record.ex_date.year, []).append(record)
    raw_by_year = loaded.raw_by_year
    year_counts: dict[str, Any] = {}
    for year in years:
        records = year_events.get(year, [])
        year_series: Counter[str] = Counter()
        year_categories = dict.fromkeys(CATEGORIES, 0)
        year_statuses = dict.fromkeys(STATUSES, 0)
        for record in records:
            year_series[record.identity["series"]] += 1
            year_categories[record.category] += 1
            year_statuses[record.status] += 1
        year_counts[str(year)] = {
            "snapshot_count": sum(
                1 for entry in loaded.manifest if entry["year"] == year
            ),
            "raw_event_count": raw_by_year.get(year, 0),
            "full_field_record_count": loaded.full_field_by_year.get(year, 0),
            "canonical_event_count": len(records),
            "merged_face_value_observation_event_count": sum(
                1 for record in records if len(record.observations) > 1
            ),
            "series_counts": {key: year_series[key] for key in sorted(year_series)},
            "category_counts": year_categories,
            "status_counts": year_statuses,
        }
    min_date = min((record.ex_date for record in ordered_events), default=None)
    max_date = max((record.ex_date for record in ordered_events), default=None)
    min_iso = min_date.isoformat() if min_date is not None else None
    max_iso = max_date.isoformat() if max_date is not None else None

    admitted = [
        record
        for record in ordered_events
        if record.status == "RETROSPECTIVE_UNIT_FACTOR_ADMITTED"
    ]
    admitted_splits = [
        record
        for record in admitted
        if record.terms and record.terms.factor_kind == "SPLIT"
    ]
    admitted_bonuses = [
        record
        for record in admitted
        if record.terms and record.terms.factor_kind == "BONUS"
    ]
    split_buckets = {
        "missing": 0,
        "contains_differing_snapshot_current_face_value": 0,
        "all_observations_match_parsed_new_face_value": 0,
    }
    for record in admitted_splits:
        split_buckets[_split_observation_bucket(record)] += 1
    bonus_buckets = {"missing": 0, "available": 0}
    for record in admitted_bonuses:
        if any(value is None for value in record.observations):
            bonus_buckets["missing"] += 1
        else:
            bonus_buckets["available"] += 1

    missing_events = [
        record
        for record in ordered_events
        if not _isin_available(record.identity["isin"])
    ]
    missing_factor_candidates = [
        record for record in missing_events if record.terms is not None
    ]
    missing_isin_section = {
        "canonical_event_count": len(missing_events),
        "raw_event_count": loaded.raw_missing_isin_count,
        "factor_candidate_event_count": len(missing_factor_candidates),
        "factor_quarantined_event_count": sum(
            1
            for record in ordered_events
            if record.status == "ISIN_UNAVAILABLE_QUARANTINED"
        ),
        "nonfactor_event_count": sum(
            1 for record in missing_events if record.terms is None
        ),
    }

    with_timestamp = sum(
        1 for record in ordered_events if record.identity["caBroadcastDate"] is not None
    )
    without_timestamp = len(ordered_events) - with_timestamp
    publication_section = {
        "canonical_event_count": len(ordered_events),
        "events_with_timestamp": with_timestamp,
        "events_without_timestamp": without_timestamp,
        "all_null": with_timestamp == 0,
    }

    terminal_records = _terminal_scan_records(ordered_events)
    terminal_events = [
        {
            "event_sha256": record.event_sha256,
            "ex_date": record.identity["exDate"],
            "symbol": record.identity["symbol"],
            "isin": record.identity["isin"],
            "isin_available": _isin_available(record.identity["isin"]),
            "series": record.identity["series"],
            "company": record.identity["comp"],
            "subject": record.identity["subject"],
            "category": record.category,
            "status": record.status,
            "markers": list(markers),
            "source_snapshot_indices": sorted(record.source_indices),
        }
        for record, markers in terminal_records
    ]

    gap_reasons = {
        "UNAVAILABLE_PRE_2013_CORPORATE_ACTIONS": 1,
        "RETROSPECTIVE_ONLY_NO_PUBLICATION_TIMESTAMPS": without_timestamp,
        "ACTION_TERM_CONFLICT_GROUPS": len(exact_groups),
        "ACTION_TERM_CONFLICT_VARIANTS": sum(
            group["variant_count"] for group in exact_groups
        ),
        "SAME_DATE_UNIT_FACTOR_CONFLICTS": len(same_date_groups),
        "SAME_DATE_UNIT_FACTOR_CONFLICT_EVENTS": sum(
            group["event_count"] for group in same_date_groups
        ),
        "DELISTING_SUSPENSION_TERMINAL_EVIDENCE_UNAVAILABLE": 1,
        "LAST_PRICE_NOT_TERMINAL_PROCEEDS": 1,
        "CASH_DIVIDEND_ENTITLEMENT_NOT_ADMITTED": category_counts[
            "CASH_DIVIDEND_OR_DISTRIBUTION"
        ],
        "RIGHTS_ENTITLEMENT_NOT_ADMITTED": category_counts["RIGHTS_OFFER"],
        "RESTRUCTURING_TERMS_AND_SUCCESSORS_UNRESOLVED": category_counts[
            "RESTRUCTURING_SCHEME"
        ],
        "CAPITAL_RECONSTRUCTION_UNSUPPORTED": category_counts["CAPITAL_RECONSTRUCTION"],
        "INVALID_UNIT_FACTOR_TERMS": category_counts["INVALID_UNIT_FACTOR_TERMS"],
        "UNSUPPORTED_NON_EQUITY_UNIT_ACTION": category_counts[
            "UNSUPPORTED_NON_EQUITY_UNIT_ACTION"
        ],
        "UNSUPPORTED_COMPOUND_ACTION": category_counts["UNSUPPORTED_COMPOUND_ACTION"],
        "MISSING_ISIN": len(missing_events),
        "UNCLASSIFIED_ACTION_REQUIRES_REVIEW": category_counts["UNCLASSIFIED_ACTION"],
    }
    ordered_gap_reasons = {key: gap_reasons[key] for key in sorted(GAP_REASON_KEYS)}
    observed_series = sorted(series_counter)
    out_of_scope_series = [
        series for series in observed_series if series not in EQUITY_SERIES
    ]
    pre2013_snapshots = sum(1 for entry in loaded.manifest if entry["year"] < 2013)
    pre2013_events = sum(1 for record in ordered_events if record.ex_date.year < 2013)
    terminal_proceeds = {
        "observed_terminal_event_count": len(terminal_events),
        "admitted_terminal_proceeds_count": 0,
        "terminal_proceeds_available": False,
        "last_price_not_terminal_proceeds": True,
    }
    unit_factors_section = {
        "admitted_count": len(admitted),
        "admitted_split_count": len(admitted_splits),
        "admitted_bonus_count": len(admitted_bonuses),
        "admitted_by_factor_kind": {
            "BONUS": len(admitted_bonuses),
            "SPLIT": len(admitted_splits),
        },
        "unit_factor_face_value_observation_counts": split_buckets,
        "unit_factor_bonus_face_value_observation_counts": bonus_buckets,
        "quarantined_isin_unavailable_count": sum(
            1
            for record in ordered_events
            if record.status == "ISIN_UNAVAILABLE_QUARANTINED"
        ),
        "quarantined_same_date_conflict_count": sum(
            1
            for record in ordered_events
            if record.status == "SAME_DATE_UNIT_FACTOR_CONFLICT"
        ),
        "quarantined_exact_conflict_count": sum(
            1
            for record in ordered_events
            if record.conflict_flag and record.terms is not None
        ),
        "face_value_admission_gate": False,
    }
    conflicts_section = {
        "action_term_conflict_group_count": len(exact_groups),
        "action_term_conflict_variant_count": sum(
            group["variant_count"] for group in exact_groups
        ),
        "action_term_conflict_group_ids": [
            group["conflict_group_id"] for group in exact_groups
        ],
        "same_date_unit_factor_conflict_group_count": len(same_date_groups),
        "same_date_unit_factor_conflict_event_count": sum(
            group["event_count"] for group in same_date_groups
        ),
        "same_date_unit_factor_conflict_group_ids": [
            group["same_date_factor_conflict_group_id"] for group in same_date_groups
        ],
        "multi_series_identity_group_count": len(multi_series_groups),
        "multi_series_identity_groups": multi_series_groups,
    }
    terminal_scan_section = {
        "scanned_event_count": len(ordered_events),
        "observed_terminal_event_count": len(terminal_events),
        "admitted_terminal_proceeds_count": 0,
        "terminal_proceeds_available": False,
        "markers": list(TERMINAL_MARKERS),
    }
    action_rows = [_action_row(record) for record in ordered_events]
    factor_rows = [_unit_factor_row(record) for record in admitted]
    actions_bytes = _csv_bytes(ACTION_CSV_HEADER, action_rows)
    factors_bytes = _csv_bytes(UNIT_FACTOR_CSV_HEADER, factor_rows)
    actions_sha = _sha256(actions_bytes)
    factors_sha = _sha256(factors_bytes)
    gaps_payload: dict[str, Any] = {
        "schema": GAPS_SCHEMA,
        "schema_version": SUMMARY_VERSION,
        "evidence": _summary_evidence(),
        "gap_reasons": ordered_gap_reasons,
        "pre2013_corporate_actions": {
            "reason": "UNAVAILABLE_PRE_2013_CORPORATE_ACTIONS",
            "pre2013_snapshot_count": pre2013_snapshots,
            "pre2013_canonical_event_count": pre2013_events,
            "earliest_retained_ex_date": min_iso,
            "earliest_retained_year": min_date.year if min_date is not None else None,
            "observed_years": years,
            "note": (
                "Pre-2013 annual NSE corporate-action snapshots are not retained; "
                "historical recovery is outside this evidence-only milestone."
            ),
        },
        "series_coverage": {
            "in_scope_series": sorted(EQUITY_SERIES),
            "observed_series": observed_series,
            "out_of_scope_series": out_of_scope_series,
            "out_of_scope_canonical_event_count": sum(
                series_counter[series] for series in out_of_scope_series
            ),
            "series_counts": series_counts,
            "note": (
                "Only EQ and BE series are in equity scope; non-equity series "
                "remain evidence-only and out of scope."
            ),
        },
        "publication_timestamps": {
            **publication_section,
            "gap_reason": "RETROSPECTIVE_ONLY_NO_PUBLICATION_TIMESTAMPS",
            "note": (
                "Retained annual snapshots are retrospective evidence; "
                "publication timestamps do not prove decision-time availability."
            ),
        },
        "action_term_conflict_group_count": len(exact_groups),
        "action_term_conflict_variant_count": sum(
            group["variant_count"] for group in exact_groups
        ),
        "action_term_conflict_groups": exact_groups,
        "same_date_unit_factor_conflict_group_count": len(same_date_groups),
        "same_date_unit_factor_conflict_event_count": sum(
            group["event_count"] for group in same_date_groups
        ),
        "same_date_unit_factor_conflict_groups": same_date_groups,
        "terminal_event_count": len(terminal_events),
        "terminal_proceeds": terminal_proceeds,
        "terminal_events": terminal_events,
        "missing_isin": missing_isin_section,
        "multi_series_identity_group_count": len(multi_series_groups),
        "multi_series_identity_groups": multi_series_groups,
    }
    gaps_bytes = (
        json.dumps(gaps_payload, sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    ).encode("utf-8")
    gaps_sha = _sha256(gaps_bytes)
    summary: dict[str, Any] = {
        "schema": SCHEMA,
        "schema_version": SUMMARY_VERSION,
        "evidence": _summary_evidence(),
        "precedence": [
            "NON_EQUITY_SERIES_OUT_OF_SCOPE",
            "TERMINAL_OR_SUSPENSION_EVENT",
            "UNSUPPORTED_NON_EQUITY_UNIT_ACTION",
            "UNSUPPORTED_COMPOUND_ACTION",
            "CAPITAL_RECONSTRUCTION",
            "EQUITY_SPLIT_UNIT_FACTOR",
            "EQUITY_BONUS_UNIT_FACTOR",
            "INVALID_UNIT_FACTOR_TERMS",
            "CASH_DIVIDEND_OR_DISTRIBUTION",
            "RIGHTS_OFFER",
            "BUYBACK",
            "RESTRUCTURING_SCHEME",
            "MEETING_ONLY",
            "UNCLASSIFIED_ACTION",
        ],
        "inputs": {
            "snapshot_count": len(loaded.manifest),
            "year_count": len(years),
            "years": years,
            "raw_event_count": loaded.raw_event_count,
            "full_field_record_count": loaded.full_field_record_count,
            "canonical_event_count": len(ordered_events),
            "merged_face_value_observation_event_count": merged_count,
            "manifest": loaded.manifest,
            "digests": {
                "manifest_sha256": loaded.manifest_digest,
                "raw_events_sha256": loaded.raw_digest,
                "full_field_records_sha256": loaded.full_field_digest,
                "canonical_events_sha256": loaded.canonical_digest,
            },
            "read_only": True,
            "network_access": False,
        },
        "coverage": {
            "canonical_event_count": len(ordered_events),
            "snapshot_count": len(loaded.manifest),
            "raw_event_count": loaded.raw_event_count,
            "full_field_record_count": loaded.full_field_record_count,
            "merged_face_value_observation_event_count": merged_count,
            "min_ex_date": min_iso,
            "max_ex_date": max_iso,
            "observed_years": years,
        },
        "year_counts": year_counts,
        "series_counts": series_counts,
        "category_counts": category_counts,
        "status_counts": status_counts,
        "conflicts": conflicts_section,
        "unit_factors": unit_factors_section,
        "publication_timestamps": publication_section,
        "terminal_scan": terminal_scan_section,
        "missing_isin": missing_isin_section,
        "gaps": {
            "by_reason": ordered_gap_reasons,
            "reason_count": len(ordered_gap_reasons),
            "report_sha256": gaps_sha if outputs.get("gaps") is not None else None,
        },
        "artifacts": {
            "actions_sha256": (
                actions_sha if outputs.get("actions") is not None else None
            ),
            "unit_factors_sha256": (
                factors_sha if outputs.get("factors") is not None else None
            ),
            "gaps_sha256": gaps_sha if outputs.get("gaps") is not None else None,
        },
    }
    summary_bytes = (
        json.dumps(summary, sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    ).encode("utf-8")
    return summary_bytes, actions_bytes, factors_bytes, gaps_bytes


def _validate_invocation(  # noqa: C901
    args: argparse.Namespace,
) -> tuple[Path, dict[str, Path | None]]:
    data_root = Path(args.data_root)
    try:
        if data_root.is_symlink() or not data_root.is_dir():
            _fail("data root unavailable")
    except OSError:
        _fail("data root unavailable")
    root = data_root.resolve()
    candidates: dict[str, Path | None] = {
        "json": Path(args.output_json),
        "actions": (
            Path(args.output_actions) if args.output_actions is not None else None
        ),
        "factors": (
            Path(args.output_factors) if args.output_factors is not None else None
        ),
        "gaps": Path(args.output_gaps) if args.output_gaps is not None else None,
    }
    resolved_outputs: dict[str, Path | None] = {}
    seen: dict[str, Path] = {}
    for label in ("json", "actions", "factors", "gaps"):
        candidate = candidates[label]
        if candidate is None:
            resolved_outputs[label] = None
            continue
        if candidate.is_symlink():
            _fail("output path invalid")
        if candidate.exists() and not candidate.is_file():
            _fail("output path invalid")
        resolved = candidate.resolve(strict=False)
        if resolved == root or resolved.is_relative_to(root):
            _fail("output path not permitted")
        for prior in seen.values():
            if resolved == prior:
                _fail("output paths conflict")
            if candidate.exists() and prior.exists():
                try:
                    if candidate.samefile(prior):
                        _fail("output paths conflict")
                except OSError:
                    _fail("output path invalid")
        seen[label] = resolved
        resolved_outputs[label] = resolved
    return root, resolved_outputs


def _check_outputs_against_inputs(
    outputs: dict[str, Path | None], sources: list[_SnapshotSource]
) -> None:
    for output in outputs.values():
        if output is None or not output.exists():
            continue
        for source in sources:
            try:
                if output.samefile(source.path):
                    _fail("output path overwrites input")
            except OSError:
                _fail("output path invalid")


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
    except CorporateActionEvidenceError:
        raise
    except OSError:
        _fail("output path unwritable")
    finally:
        if temp_path is not None:
            with suppress(OSError):
                os.unlink(temp_path)


def _run_build(args: argparse.Namespace) -> int:
    root, outputs = _validate_invocation(args)
    sources = _discover_snapshot_sources(root)
    _check_outputs_against_inputs(outputs, sources)
    loaded = _load_snapshots(sources)
    summary_bytes, actions_bytes, factors_bytes, gaps_bytes = _build_payloads(
        loaded, outputs
    )
    if outputs["actions"] is not None:
        _atomic_write_output(outputs["actions"], actions_bytes)
    if outputs["factors"] is not None:
        _atomic_write_output(outputs["factors"], factors_bytes)
    if outputs["gaps"] is not None:
        _atomic_write_output(outputs["gaps"], gaps_bytes)
    if outputs["json"] is None:
        _fail("output path invalid")
    _atomic_write_output(outputs["json"], summary_bytes)
    summary_sha = _sha256(summary_bytes)
    summary = json.loads(summary_bytes.decode("utf-8"))
    sys.stdout.write(
        " ".join(
            [
                "status=ok",
                f"schema={SCHEMA}",
                f"snapshots={summary['inputs']['snapshot_count']}",
                f"raw_events={summary['inputs']['raw_event_count']}",
                f"canonical_events={summary['inputs']['canonical_event_count']}",
                "merged_face_value_events="
                f"{summary['inputs']['merged_face_value_observation_event_count']}",
                "action_term_conflict_groups="
                f"{summary['conflicts']['action_term_conflict_group_count']}",
                "same_date_factor_conflicts="
                f"{summary['conflicts']['same_date_unit_factor_conflict_group_count']}",
                f"admitted_unit_factors={summary['unit_factors']['admitted_count']}",
                f"summary_sha256={summary_sha}",
            ]
        )
        + "\n"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    try:
        if not raw or raw[0] != "build":
            raise CorporateActionEvidenceError("invalid command line arguments")
        parser = _ArgumentParser(prog="historical_corporate_action_evidence build")
        parser.add_argument("--data-root", required=True)
        parser.add_argument("--output-json", required=True)
        parser.add_argument("--output-actions")
        parser.add_argument("--output-factors")
        parser.add_argument("--output-gaps")
        args = parser.parse_args(raw[1:])
        return _run_build(args)
    except CorporateActionEvidenceError as error:
        sys.stderr.write(f"error: {error}\n")
        return 2
    except Exception:  # noqa: BLE001 - sanitized fail-closed CLI boundary
        sys.stderr.write(
            "error: historical corporate action evidence validation failed\n"
        )
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
