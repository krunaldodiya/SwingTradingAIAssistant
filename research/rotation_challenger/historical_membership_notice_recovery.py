"""Bounded official NiftyIndices membership-notice recovery and extraction.

Only the explicit ``recover`` subcommand performs network requests.  Import,
parsing, roster lookup and artifact generation are network-free; tests inject
the HTTP transport and deterministic text extraction.

Discovery reads ``https://www.niftyindices.com/press-release`` with the
approved standard-library transport and accepts only official
``https://www.niftyindices.com/Press_Release/<safe-filename>.pdf`` links.
Validated PDF releases are retained atomically and exclusively under
``universe_snapshots/official-membership-notices-v1/{raw,receipts}/`` with
schema ``official-membership-notice-release@v1``.  Existing data-root paths are
never modified; only validated official roster captures under
``universe_snapshots/official-membership-captures-v2/{index}/`` and
``universe_snapshots/official-nifty500-archive/`` are read for unique
company-name-to-symbol resolution, and only captures dated on or before the
notice publication date are used (no current/static/later-only substitution).

Generated artifacts:

* ``--output-ledger``: standard notice ledger schema
  ``index,published,effective,state_change,symbol,source,source_text_line``
  combining the unchanged input ledger rows with recovered 2015-01-01..to-date
  rows.  Rows matching an existing row's notice identity are collapsed keeping
  the existing row unchanged; conflicts and orphan cancellations fail closed.
  Default sort key is
  ``(published, index, effective, state_change, symbol, source, source_text_line)``.
* ``--output-pre2015``: separate 2010-2014 extraction CSV with schema
  ``index,published,effective,state_change,symbol,company_name,source,source_text_line,resolution``.
  Symbols are blank only with ``UNRESOLVED_SYMBOL``.
* ``--output-json``: deterministic sanitized summary
  (``official-membership-notice-recovery@v1``).  Flags
  ``pre2015_proof_complete`` and ``2015_plus_complete`` require the selection
  to cover the corresponding window and every selected release in that window
  to be retained, text-extracted, parsed and symbol-resolved without failure;
  pre-2015 unresolved rows make ``pre2015_proof_complete`` false, and 2015+
  releases with any unresolved symbol are excluded whole from the ledger.

Exit codes: 0 success (sanitized summary on stdout), 2 validated failure,
3 unexpected sanitized failure.  ``--user-agent``, ``main(..., transport=...,
text_extractor=...)`` and ``--existing-ledger`` exist for bounded operation and
tests; tests never perform network access.
"""

from __future__ import annotations

import argparse
import base64
import csv
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Final
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SCHEMA: Final = "official-membership-notice-recovery@v1"
SUMMARY_SCHEMA: Final = SCHEMA
SUMMARY_VERSION: Final = 1
RECEIPT_SCHEMA: Final = "official-membership-notice-release@v1"
RECEIPT_KEYS: Final = frozenset(
    {
        "schema",
        "published",
        "source_url",
        "body_sha256",
        "byte_count",
        "raw_filename",
    }
)
CAPTURE_RECEIPT_SCHEMA: Final = "official-membership-capture@v1"
CAPTURE_RECEIPT_KEYS: Final = frozenset(
    {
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
)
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
INDEXES: Final = ("nifty200", "nifty500")
STATE_CHANGES: Final = ("add", "remove", "cancel_add", "cancel_remove")
RESOLUTIONS: Final = ("STATED", "ROSTER_UNIQUE", "NOTICE_UNIQUE", "UNRESOLVED_SYMBOL")
RESOLVED_RESOLUTIONS: Final = frozenset({"STATED", "ROSTER_UNIQUE", "NOTICE_UNIQUE"})
DISCOVERY_URL: Final = "https://www.niftyindices.com/press-release"
OFFICIAL_HOST: Final = "www.niftyindices.com"
OFFICIAL_ORIGIN: Final = f"https://{OFFICIAL_HOST}"
STORE_PARTS: Final = (
    "universe_snapshots",
    "official-membership-notices-v1",
)
PRE2015_START: Final = date(2010, 1, 1)
PRE2015_END: Final = date(2014, 12, 31)
WINDOW_2015_START: Final = date(2015, 1, 1)
MAX_HTML_BYTES: Final = 8_000_000
MAX_PDF_BYTES: Final = 4_000_000
MAX_TEXT_BYTES: Final = 8_000_000
MAX_RECEIPT_BYTES: Final = 64_000
MAX_JSON_BYTES: Final = 256_000
MAX_EXISTING_LEDGER_BYTES: Final = 5_000_000
MAX_ROSTER_BYTES: Final = 1_000_000
MAX_DISCOVERY_ENTRIES: Final = 10_000
REQUEST_TIMEOUT_SECONDS: Final = 30.0
PDFTOTEXT_TIMEOUT_SECONDS: Final = 30.0
DEFAULT_MAX_DOWNLOADS: Final = 200
MAX_DOWNLOAD_BATCH: Final = 1000
DEFAULT_USER_AGENT: Final = "SwingTradingAIAssistant/0.1"
DEFAULT_EXISTING_LEDGER: Final = (
    "research/rotation_challenger/historical_membership_notices.csv"
)
NULLIFICATION_DEPENDENCY_UNAVAILABLE: Final = "NULLIFICATION_DEPENDENCY_UNAVAILABLE"
REVOCATION_DEPENDENCY_UNAVAILABLE: Final = "REVOCATION_DEPENDENCY_UNAVAILABLE"
IST: Final = timezone(timedelta(hours=5, minutes=30))

_ISO_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_HASH_RE = re.compile(r"[0-9a-f]{64}\Z")
_SYMBOL_RE = re.compile(r"[A-Z0-9][A-Z0-9&-]{0,31}\Z")
_ISIN_RE = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
_RECEIPT_RAW_RE = re.compile(r"([0-9a-f]{64})\.pdf\Z")
_STORE_FILENAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}\.pdf\Z")
_NOTICE_SOURCE_RE = re.compile(
    r"https://(?:www\.)?niftyindices\.com/Press_Release/"
    r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}\.pdf\Z"
)
_NOTICE_PATH_RE = re.compile(r"/Press_Release/[A-Za-z0-9][A-Za-z0-9_-]{0,127}\.pdf\Z")
_V2_RECEIPT_FILENAME_RE = re.compile(r"([0-9]{14})-([0-9a-f]{64})\.json\Z")
_V2_RAW_FILENAME_RE = re.compile(r"([0-9a-f]{64})\.raw\Z")
_ARCHIVE_FILENAME_RE = re.compile(r"([0-9]{14})-([0-9a-f]{64})\.json\Z")
_CDX_DIGEST_RE = re.compile(r"[A-Z2-7]{32}\Z")
_RECEIPT_FILENAME_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2})-[A-Za-z0-9][A-Za-z0-9_-]{0,127}\.json\Z"
)
_DISPLAY_DATE_RE = re.compile(
    r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) "
    r"([0-9]{1,2}), ([0-9]{4})\Z"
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
_MONTH_PATTERN: Final = (
    r"(?:January|February|March|April|May|June|July|August|September|October|"
    r"November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
)
_DATE_TOKEN_PATTERN: Final = (
    rf"(?:{_MONTH_PATTERN}\.?\s+[0-9]{{1,2}}(?:st|nd|rd|th)?(?:\s*,\s*|\s+)[0-9]{{4}}"
    rf"|[0-9]{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH_PATTERN}\.?(?:\s*,\s*|\s+)[0-9]{{4}}"
    rf"|[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})"
)
_WEEKDAY_PATTERN: Final = (
    r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)"
)
_DATE_TOKEN_RE = re.compile(
    rf"(?<![A-Za-z0-9])(?P<date>{_DATE_TOKEN_PATTERN})(?![0-9])", re.IGNORECASE
)
_EFFECTIVE_PATTERNS: Final = (
    re.compile(
        rf"\beffective\s+date\b[^.\n]{{0,160}}?\b"
        rf"(?:would\s+be|will\s+be|shall\s+be|is\s+to\s+be|is|be)\s+"
        rf"(?P<date>{_DATE_TOKEN_PATTERN})",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b(?:(?:shall|will|would|to|is\s+to)\s+(?:now\s+)?(?:become|be)|"
        rf"become|to\s+be)\s+effective\s+(?:(?:from|on)\s+)?(?:the\s+)?"
        rf"(?:{_WEEKDAY_PATTERN}\s*,?\s*)?(?P<date>{_DATE_TOKEN_PATTERN})",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b(?:with\s+effect|come\s+into\s+effect|come\s+in\s+to\s+effect)\s+"
        rf"(?:from|on)?\s*(?:the\s+)?(?:{_WEEKDAY_PATTERN}\s*,?\s*)?"
        rf"(?P<date>{_DATE_TOKEN_PATTERN})",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b(?:effective\s+(?:from|on)|w\s*\.?\s*e\s*\.?\s*f\s*\.?|wef)"
        rf"\s*[:\-]?\s*(?:the\s+)?(?:{_WEEKDAY_PATTERN}\s*,?\s*)?"
        rf"(?P<date>{_DATE_TOKEN_PATTERN})",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\beffective\s*[:\-]?\s+(?:{_WEEKDAY_PATTERN}\s*,?\s*)?"
        rf"(?P<date>{_DATE_TOKEN_PATTERN})",
        re.IGNORECASE,
    ),
)
_TARGET_EXACT_RE = re.compile(
    r"^(?:(?:S&P\s+)?CNX|NIFTY)\s+(500|200)(?:\s+INDEX)?$", re.IGNORECASE
)
_TARGET_MENTION_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:(?:S&P\s+)?CNX|NIFTY)\s+(500|200)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_COMBINED_ALIAS_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:(?:S&P\s+)?CNX|NIFTY)\s+(500|200)(?:\s+INDEX)?"
    r"(?![A-Za-z0-9])(?!\s*(?:SHARIAH|EQUAL|MULTICAP|MIDCAP|SMALLCAP|"
    r"LARGEMID|LARGEMIDCAP|TOTAL|QUALITY|VALUE|MOMENTUM|DIVIDEND|GROWTH|"
    r"AHIMSA|HEALTHCARE|FLEXICAP|MULTIFACTOR|ALPHA|LOW|HIGH|BETA|"
    r"VOLATILITY|TOP|CONGLOMERATE|RURAL|MOBILITY|ENERGY|PHARMA|AUTO|FMCG|"
    r"REALTY|METAL|COMMODITIES|INFRASTRUCTURE|CONSUMPTION|MANUFACTURING|"
    r"CONSUMER|DURABLES|IPO|ESG|DIGITAL|INDIA|SELECT|MNC|PSE|PR|DEFTY)\b)",
    re.IGNORECASE,
)
_NUMBERED_HEADING_RE = re.compile(
    r"^\s*(?:\(\d{1,2}\)|\d{1,2}[.)]|[A-Za-z][.)])\s+(?P<title>\S.*?)\s*$"
)
_PLAIN_INDEX_HEADING_RE = re.compile(
    r"^(?:S&P\s+)?(?:CNX|NIFTY)\s+(?:[A-Za-z0-9&+:\-]+\s+){0,8}Index\s*:?\s*$",
    re.IGNORECASE,
)
_GROUP_HASH_HEADING_RE = re.compile(r"^\s*#{1,3}\s+\S.*$")
_CHANGE_PHRASE_RE = re.compile(
    r"\b(?:(?:the)\s+)?following\s+(?:compan(?:y|ies)|securit(?:y|ies)|stock(?:s)?|"
    r"scrip(?:s)?)\s+(?:is|are)\s+being\s+(excluded|included)\b",
    re.IGNORECASE,
)
_ROW_SUFFIX_ONLY_RE = re.compile(
    r"(?:Ltd\.?|Limited|Pvt\.?\s+Ltd\.?|Private\s+Limited)\Z",
    re.IGNORECASE,
)
_ALIAS_PARENTHETICAL_RE = re.compile(
    r"\s*\((?:formerly|previously|erstwhile|earlier)\b[^)]*\)\s*\Z",
    re.IGNORECASE,
)
_ALT_CHANGE_LINE_RE = re.compile(
    r"^\s*(Exclusion|Inclusion)\s+(?:from|in)\s+.+?\s*:?\s*$", re.IGNORECASE
)
_ROW_START_RE = re.compile(r"^\s*(\d{1,4})(?:\.\s+|\s+|$)(.*)$")
_PAGE_NUMBER_RE = re.compile(r"page\s+\d+(?:\s+of\s+\d+)?", re.IGNORECASE)
_TRAILING_DATE_RE = re.compile(rf"(?P<date>{_DATE_TOKEN_PATTERN})\s*$", re.IGNORECASE)
_COMBINED_ACTION_RE = re.compile(
    r"^(?:(?P<prefix>.*?)\s+)?(?P<symbol>[A-Z0-9][A-Z0-9&-]{0,31})\s+"
    r"(?P<remark>(?i:Inclusion(?:\s+revoked)?|Exclusion(?:\s+revoked)?))$"
)
_COMBINED_MALFORMED_REMARK_RE = re.compile(
    r"(?P<symbol>[A-Z][A-Z0-9&-]{0,31})\s+(?:Inclusion|Exclusion)\b"
)
_COMBINED_ANCHOR_RE = re.compile(r"^(\s{0,12})(\d{1,3})(?:\s+|$)(.*)$")
_V2_ORIGINS: Final = {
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
_ARCHIVE_ORIGINALS: Final = frozenset(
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
_ROSTER_HEADER: Final = (
    "Company Name",
    "Industry",
    "Symbol",
    "Series",
    "ISIN Code",
)
_ROSTER_BOUNDS: Final = {"nifty500": (495, 510), "nifty200": (195, 210)}
_ROSTER_SYMBOL_RE: Final = re.compile(r"[A-Z0-9][A-Z0-9.&_-]{0,31}\Z")
_ROSTER_TITLE_RE: Final = re.compile(
    r"constituents[ \t]+list[ \t]+of[ \t]+(.+?)\Z",
    re.IGNORECASE | re.ASCII,
)
_ROSTER_TITLE_ALIASES: Final = {
    "nifty500": frozenset({"s&p cnx 500", "cnx 500", "nifty 500"}),
    "nifty200": frozenset({"nifty 200"}),
}


class RecoveryError(ValueError):
    """Sanitized fail-closed recovery validation error."""


class _ClientFailure(RuntimeError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class _ParseFailure(RuntimeError):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise RecoveryError("invalid command line arguments")


@dataclass(frozen=True, slots=True)
class PressReleaseEntry:
    published: date
    source_url: str
    title: str


@dataclass(frozen=True, slots=True)
class DiscoveryResult:
    entries: tuple[PressReleaseEntry, ...]
    skipped_non_pdf_links: int
    skipped_invalid_links: int
    duplicates_collapsed: int
    conflicting_entries_rejected: int = 0


@dataclass(frozen=True, slots=True)
class ParsedRowDraft:
    index: str
    published: date
    effective: date
    state_change: str
    symbol: str | None
    company_name: str
    source: str
    source_text_line: int


@dataclass(frozen=True, slots=True)
class ResolvedNoticeRow:
    index: str
    published: date
    effective: date
    state_change: str
    symbol: str
    company_name: str
    source: str
    source_text_line: int
    resolution: str


@dataclass(frozen=True, slots=True)
class _NullificationDirective:
    effective: date
    reference_dates: tuple[date, ...]
    source_text_line: int


@dataclass(frozen=True, slots=True)
class _RevocationEntry:
    company_name: str
    symbol: str
    target_indexes: tuple[str, ...]
    source_text_line: int


@dataclass(frozen=True, slots=True)
class _RevocationDirective:
    reference_date: date
    effective: date | None
    action: str
    entries: tuple[_RevocationEntry, ...]
    source_text_line: int


@dataclass(frozen=True, slots=True)
class ReleaseParseResult:
    status: str
    rows: tuple[ParsedRowDraft, ...]
    failures: tuple[str, ...]
    nullifications: tuple[_NullificationDirective, ...] = ()
    revocations: tuple[_RevocationDirective, ...] = ()


@dataclass(frozen=True, slots=True)
class _RevisionPlan:
    earlier_release: date
    old_effective: date
    new_effective: date


@dataclass(frozen=True, slots=True)
class _ValidatedRelease:
    published: date
    source_url: str
    body_sha256: str
    raw_bytes: bytes
    receipt_bytes: bytes
    raw_filename: str
    receipt_filename: str


@dataclass(frozen=True, slots=True)
class _StoredRelease:
    published: date
    source_url: str
    body_sha256: str
    byte_count: int
    raw_filename: str
    receipt_filename: str
    raw_path: Path
    receipt_path: Path


@dataclass(slots=True)
class _FetchStats:
    selected: int = 0
    already_retained: int = 0
    fetched: int = 0
    remaining: int = 0
    failed: Counter[str] = field(default_factory=Counter)
    failed_by_year: Counter[int] = field(default_factory=Counter)


@dataclass(slots=True)
class _ParseState:
    target_releases: dict[str, dict[str, int]] = field(default_factory=dict)
    resolved_rows: list[ResolvedNoticeRow] = field(default_factory=list)
    artifact_rows: list[ResolvedNoticeRow] = field(default_factory=list)
    text_unavailable: Counter[int] = field(default_factory=Counter)
    parse_failures: dict[int, Counter[str]] = field(
        default_factory=lambda: defaultdict(Counter)
    )
    symbol_failures: Counter[int] = field(default_factory=Counter)
    failed_release_keys: set[tuple[date, str]] = field(default_factory=set)
    retained_release_keys: set[tuple[date, str]] = field(default_factory=set)


def _fail(message: str) -> None:
    raise RecoveryError(message)


def _require_date(value: object, context: str) -> date:
    if not isinstance(value, str) or _ISO_DATE_RE.fullmatch(value) is None:
        _fail(f"{context} date invalid")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        _fail(f"{context} date invalid")
    return parsed


def _parse_display_date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    match = _DISPLAY_DATE_RE.fullmatch(value.strip())
    if match is None:
        return None
    month_text, day_text, year_text = match.groups()
    month = _MONTH_NAMES.get(month_text.casefold())
    if month is None:
        return None
    try:
        return date(int(year_text), month, int(day_text))
    except ValueError:
        return None


def _parse_date_token(value: str) -> date | None:
    text = value.strip()
    match = re.fullmatch(
        rf"({_MONTH_PATTERN})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:\s*,\s*|\s+)(\d{{4}})",
        text,
        re.IGNORECASE,
    )
    if match is not None:
        month_text, day_text, year_text = match.groups()
        month = _MONTH_NAMES.get(month_text.casefold())
        if month is None:
            return None
        day_number, year_number = int(day_text), int(year_text)
    else:
        match = re.fullmatch(
            rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_PATTERN})\.?(?:\s*,\s*|\s+)(\d{{4}})",
            text,
            re.IGNORECASE,
        )
        if match is not None:
            day_text, month_text, year_text = match.groups()
            month = _MONTH_NAMES.get(month_text.casefold())
            if month is None:
                return None
            day_number, year_number = int(day_text), int(year_text)
        else:
            match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
            if match is None:
                return None
            year_number, month, day_number = (int(part) for part in match.groups())
    if not 1900 <= year_number <= 2100:
        return None
    try:
        return date(year_number, month, day_number)
    except ValueError:
        return None


def _extract_effective_dates(text: str) -> set[date]:
    found: set[date] = set()
    for pattern in _EFFECTIVE_PATTERNS:
        for match in pattern.finditer(text):
            parsed = _parse_date_token(match.group("date"))
            if parsed is not None:
                found.add(parsed)
    return found


_CHANGE_CONTEXT_RE = re.compile(
    r"\b(?:change|changes|changed|decided|sub-?committee|committee|indices|"
    r"constituent|inclusion|exclusion|included|excluded|replac\w*|"
    r"review|rebalanc\w*|revis\w*|announc\w*)\b",
    re.IGNORECASE,
)


def _extract_effective_dates_prefer_change(text: str) -> set[date]:
    preferred: set[date] = set()
    fallback: set[date] = set()
    for pattern in _EFFECTIVE_PATTERNS:
        for match in pattern.finditer(text):
            parsed = _parse_date_token(match.group("date"))
            if parsed is None:
                continue
            fallback.add(parsed)
            context = text[
                max(0, match.start() - 180) : min(len(text), match.end() + 60)
            ]
            if _CHANGE_CONTEXT_RE.search(context) is not None:
                preferred.add(parsed)
    return preferred if preferred else fallback


# ---------------------------------------------------------------------------
# Discovery HTML and URL allowlist
# ---------------------------------------------------------------------------


def normalize_notice_url(url: str) -> str | None:
    """Return canonical exact official PDF URL or None."""
    if not isinstance(url, str) or not url or len(url) > 2048:
        return None
    if url != url.strip() or any(character in url for character in "?#\\ \t\r\n"):
        return None
    if not url.startswith(f"https://{OFFICIAL_HOST}/"):
        return None
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if (
        parsed.scheme != "https"
        or parsed.netloc != OFFICIAL_HOST
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port is not None
        or parsed.query
        or parsed.fragment
    ):
        return None
    if _NOTICE_PATH_RE.fullmatch(parsed.path) is None:
        return None
    return f"{OFFICIAL_ORIGIN}{parsed.path}"


def resolve_notice_href(href: str) -> str | None:
    """Resolve a press-release anchor href to canonical official PDF URL."""
    if not isinstance(href, str) or not href or len(href) > 2048:
        return None
    if href != href.strip() or any(
        ord(character) < 32 or character == "\\" for character in href
    ):
        return None
    if any(character.isspace() for character in href):
        return None
    rest = href.split("://", 1)[1] if "://" in href else href
    if ".." in href or "/./" in href or "%" in href or "//" in rest:
        return None
    return normalize_notice_url(urljoin(DISCOVERY_URL, href))


def _looks_non_pdf_href(href: str) -> bool:
    try:
        parsed = urlsplit(urljoin(DISCOVERY_URL, href))
    except ValueError:
        return False
    return not parsed.path.lower().endswith(".pdf")


@dataclass(slots=True)
class _RawPressItem:
    data_date: str | None = None
    paragraphs: list[str] = field(default_factory=list)
    anchors: list[tuple[str | None, str]] = field(default_factory=list)
    depth: int = 0
    open_anchor: int | None = None
    open_paragraph: int | None = None
    text_buffer: list[str] = field(default_factory=list)


class _PressReleaseParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.items: list[_RawPressItem] = []
        self._current: _RawPressItem | None = None
        self._malformed = False
        self._tag_depth: list[str] = []

    def handle_starttag(  # noqa: C901
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        tag_name = tag.casefold()
        attributes = {name.casefold(): value for name, value in attrs}
        if tag_name == "div":
            class_text = attributes.get("class") or ""
            classes = class_text.split()
            if "pressItem" in classes:
                if self._current is not None:
                    self._malformed = True
                    return
                self._current = _RawPressItem(data_date=attributes.get("data-date"))
                self._current.depth = 1
                self._tag_depth.append("pressItem")
                return
            if self._current is not None:
                self._current.depth += 1
            return
        if self._current is None:
            return
        if tag_name == "p":
            if self._current.open_paragraph is not None:
                self._malformed = True
            self._current.paragraphs.append("")
            self._current.open_paragraph = len(self._current.paragraphs) - 1
            self._current.text_buffer = []
        elif tag_name == "a":
            if self._current.open_anchor is not None:
                self._malformed = True
            href = attributes.get("href")
            self._current.anchors.append((href, ""))
            self._current.open_anchor = len(self._current.anchors) - 1
            self._current.text_buffer = []
        else:
            if (
                self._current.open_paragraph is not None
                or self._current.open_anchor is not None
            ):
                self._tag_depth.append(tag_name)

    def handle_endtag(self, tag: str) -> None:
        tag_name = tag.casefold()
        if tag_name == "div":
            if self._current is None:
                return
            self._current.depth -= 1
            if self._current.depth == 0:
                if (
                    self._current.open_anchor is not None
                    or self._current.open_paragraph is not None
                ):
                    self._malformed = True
                self.items.append(self._current)
                self._current = None
                if self._tag_depth and self._tag_depth[-1] == "pressItem":
                    self._tag_depth.pop()
            return
        if self._current is None:
            return
        if tag_name == "p" and self._current.open_paragraph is not None:
            paragraph_index = self._current.open_paragraph
            self._current.paragraphs[paragraph_index] = "".join(
                self._current.text_buffer
            )
            self._current.open_paragraph = None
            self._current.text_buffer = []
        elif tag_name == "a" and self._current.open_anchor is not None:
            anchor_index = self._current.open_anchor
            href, _title = self._current.anchors[anchor_index]
            self._current.anchors[anchor_index] = (
                href,
                "".join(self._current.text_buffer),
            )
            self._current.open_anchor = None
            self._current.text_buffer = []
        elif self._tag_depth and self._tag_depth[-1] == tag_name:
            self._tag_depth.pop()

    def handle_data(self, data: str) -> None:
        if self._current is None:
            return
        if (
            self._current.open_anchor is not None
            or self._current.open_paragraph is not None
        ):
            self._current.text_buffer.append(data)
        elif data.strip():
            self._malformed = True

    def finish(self) -> list[_RawPressItem]:
        self.close()
        if self._current is not None or self._malformed:
            _fail("notice press release page malformed")
        return self.items


def _normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def parse_discovery_html(html: bytes) -> DiscoveryResult:  # noqa: C901
    """Parse and validate the official press-release index HTML page."""
    if not isinstance(html, (bytes, bytearray)) or not html:
        _fail("notice press release page invalid")
    raw = bytes(html)
    if len(raw) > MAX_HTML_BYTES:
        _fail("notice press release page too large")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        _fail("notice press release page encoding invalid")
    parser = _PressReleaseParser()
    try:
        parser.feed(text)
        items = parser.finish()
    except RecoveryError:
        raise
    except Exception:
        _fail("notice press release page malformed")
    if not items:
        _fail("notice press release page contains no entries")
    if len(items) > MAX_DISCOVERY_ENTRIES:
        _fail("notice press release page entry limit")
    entries_by_url: dict[str, PressReleaseEntry] = {}
    rejected_conflicts: set[str] = set()
    skipped_non_pdf = 0
    skipped_invalid = 0
    duplicates = 0
    conflict_rejections = 0
    for item in items:
        if item.data_date is None:
            _fail("notice press release entry malformed")
        displayed = _parse_display_date(item.data_date)
        if displayed is None or len(item.paragraphs) != 1:
            _fail("notice press release entry malformed")
        paragraph_date = _parse_display_date(_normalize_space(item.paragraphs[0]))
        if paragraph_date is None or paragraph_date != displayed:
            _fail("notice press release entry date conflict")
        if not item.anchors:
            _fail("notice press release entry malformed")
        for href, title in item.anchors:
            clean_title = _normalize_space(title)
            if href is None or not clean_title or len(clean_title) > 512:
                _fail("notice press release entry malformed")
            canonical = resolve_notice_href(href)
            if canonical is None:
                if _looks_non_pdf_href(href):
                    skipped_non_pdf += 1
                else:
                    skipped_invalid += 1
                continue
            candidate = PressReleaseEntry(displayed, canonical, clean_title)
            if canonical in rejected_conflicts:
                conflict_rejections += 1
                continue
            prior = entries_by_url.get(canonical)
            if prior is not None:
                if prior != candidate:
                    del entries_by_url[canonical]
                    rejected_conflicts.add(canonical)
                    conflict_rejections += 1
                else:
                    duplicates += 1
                continue
            entries_by_url[canonical] = candidate
    entries = tuple(
        sorted(
            entries_by_url.values(),
            key=lambda entry: (entry.published, entry.source_url),
        )
    )
    if not entries:
        _fail("notice press release page contains no entries")
    return DiscoveryResult(
        entries,
        skipped_non_pdf,
        skipped_invalid,
        duplicates,
        conflict_rejections,
    )


def select_entries(
    entries: tuple[PressReleaseEntry, ...],
    *,
    from_date: date,
    to_date: date,
    as_of: date,
) -> tuple[PressReleaseEntry, ...]:
    if from_date > to_date or to_date > as_of:
        _fail("date selection invalid")
    return tuple(
        entry
        for entry in entries
        if from_date <= entry.published <= to_date and entry.published <= as_of
    )


# ---------------------------------------------------------------------------
# Parser: headings, sections, tables, prose, revisions, combined tables
# ---------------------------------------------------------------------------


def _normalize_lines(text: str) -> list[str]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    return [line.rstrip() for line in normalized.split("\n")]


def _flatten_lines(lines: list[str]) -> str:
    return _normalize_space(" ".join(line.strip() for line in lines if line.strip()))


def _parse_index_heading(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 140:
        return None
    match_prefix = re.match(r"^(?:\(\d{1,2}\)|\d{1,2}[.)]|[A-Za-z][.)])\s*", stripped)
    title = stripped[match_prefix.end() :] if match_prefix else stripped
    title = _normalize_space(title.rstrip(":")).casefold()
    if _TARGET_EXACT_RE.fullmatch(title) is None:
        return None
    return "nifty500" if "500" in title else "nifty200"


def _parse_generic_heading(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 200:
        return None
    if _GROUP_HASH_HEADING_RE.match(line):
        return stripped
    match = _NUMBERED_HEADING_RE.match(line)
    if match is not None:
        title = match.group("title").strip()
        if not title:
            return None
        if re.search(
            r"\b(?:Company\s+Name|Security\s+Name|Symbol|Effective\s+Date)\b",
            title,
            re.IGNORECASE,
        ):
            return None
        return title
    if _PLAIN_INDEX_HEADING_RE.match(stripped):
        return stripped
    return None


def _headings(lines: list[str]) -> list[tuple[int, str | None, str | None]]:
    result: list[tuple[int, str | None, str | None]] = []
    for index, line in enumerate(lines):
        target = _parse_index_heading(line)
        generic = _parse_generic_heading(line)
        if target is not None or generic is not None:
            result.append((index, target, generic))
    return result


def _is_boilerplate(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    lowered = stripped.casefold()
    if lowered in {"iisl", "press release", "(pto)", "no.", "no", "sr.", "sr"}:
        return True
    if lowered.startswith("india index services & products limited"):
        return True
    if lowered.startswith("(a joint venture"):
        return True
    return bool(_PAGE_NUMBER_RE.fullmatch(stripped))


def _is_repeated_standard_header(line: str) -> bool:
    stripped = _normalize_space(line)
    lowered = stripped.casefold()
    if not lowered:
        return False
    if lowered in {"no.", "no", "sr.", "sr", "sr. no.", "sr no", "sr no."}:
        return True
    if re.fullmatch(r"sr\.?\s*no\.?", lowered):
        return True
    return bool(
        (
            "company name" in lowered
            or "security name" in lowered
            or "scrip name" in lowered
        )
        and ("symbol" in lowered or "sr" in lowered)
    )


def _is_combined_header(line: str) -> bool:
    lowered = _normalize_space(line).casefold()
    return (
        "index name" in lowered
        and ("security name" in lowered or "company name" in lowered)
        and "symbol" in lowered
        and "remarks" in lowered
    )


def _is_index_list_header(line: str) -> bool:
    lowered = _normalize_space(line).casefold()
    if "index name" not in lowered:
        return False
    if _is_combined_header(line):
        return False
    tokens = re.findall(r"[a-z0-9]+", lowered)
    if "sr" not in tokens or "no" not in tokens:
        return False
    remainder = [
        token for token in tokens if token not in {"sr", "no", "index", "name"}
    ]
    return not remainder


def _match_change_phrase(line: str) -> str | None:
    match = _CHANGE_PHRASE_RE.search(line)
    if match is not None:
        return "remove" if match.group(1).casefold().startswith("excl") else "add"
    match = _ALT_CHANGE_LINE_RE.match(line)
    if match is not None:
        return "remove" if match.group(1).casefold().startswith("excl") else "add"
    return None


def _is_table_stop_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if _match_change_phrase(line) is not None:
        return True
    if (
        _parse_index_heading(line) is not None
        or _parse_generic_heading(line) is not None
    ):
        return True
    return bool(
        re.match(
            r"^(?:\*|#|Note:|note:|Place:|Date:|This\s+press\s+release|The\s+above|"
            r"In\s+accordance|For\s+detailed|About\s+NSE|Press\s+contact|Email\s+ID:|"
            r"Consequently\b|Accordingly\b|Therefore\b|Further\b|Moreover\b|However\b)",
            stripped,
        )
    )


def _find_target_mentions_in_line(line: str) -> list[str]:
    mentions: list[str] = []
    for match in _TARGET_MENTION_RE.finditer(line):
        end = match.end()
        index = "nifty500" if match.group(1) == "500" else "nifty200"
        tail = line[end:]
        index_match = re.match(r"\s+Index\b", tail, re.IGNORECASE)
        if index_match is not None:
            tail = tail[index_match.end() :]
        if not tail:
            mentions.append(index)
            continue
        first = tail[0]
        if first.isspace():
            rest = tail.lstrip()
            if not rest or rest[0] in ".,;:()[]/-–—&":
                mentions.append(index)
                continue
            word_match = re.match(r"[A-Za-z0-9]+", rest)
            if word_match is None:
                mentions.append(index)
                continue
            word = word_match.group(0)
            if word[0].islower():
                mentions.append(index)
            continue
        if first in ".,;:()[]/-–—&":
            mentions.append(index)
    return mentions


def _find_target_mentions(text: str) -> list[str]:
    return _find_target_mentions_in_line(text)


_PRIMARY_EFFECTIVE_PATTERNS: Final = (
    re.compile(
        rf"\b(?:the|these)\s+changes?\b[^.;]{{0,200}}?\b(?:shall|will)\s+"
        rf"(?:now\s+)?(?:become|be)\s+effective\s+(?:from|on)?\s*"
        rf"(?P<date>{_DATE_TOKEN_PATTERN})",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b(?:the|these)\s+changes?\b[^.;]{{0,200}}?\b(?:is|are)\s+to\s+be\s+"
        rf"effective\s+(?:from|on)?\s*(?P<date>{_DATE_TOKEN_PATTERN})",
        re.IGNORECASE,
    ),
)
_LETTERED_GROUP_RE: Final = re.compile(r"^\s*[A-Z][.)]\s+\S")


def _effective_occurrences(text: str) -> list[tuple[date, int, int]]:
    found: dict[tuple[int, date], tuple[date, int, int]] = {}
    for pattern in _EFFECTIVE_PATTERNS:
        for match in pattern.finditer(text):
            parsed = _parse_date_token(match.group("date"))
            if parsed is None:
                continue
            start = match.start("date")
            end = match.end("date")
            found[(start, parsed)] = (parsed, start, end)
    return sorted(found.values(), key=lambda item: item[1])


def _target_mention_spans(text: str) -> list[tuple[str, int, int]]:
    spans: list[tuple[str, int, int]] = []
    for match in _TARGET_MENTION_RE.finditer(text):
        index = "nifty500" if match.group(1) == "500" else "nifty200"
        tail = text[match.end() :]
        extended_end = match.end()
        index_match = re.match(r"\s+Index\b", tail, re.IGNORECASE)
        if index_match is not None:
            extended_end += index_match.end()
            tail = tail[index_match.end() :]
        accepted = False
        if not tail:
            accepted = True
        else:
            first = tail[0]
            if first.isspace():
                rest = tail.lstrip()
                if not rest or rest[0] in ".,;:()[]/-–—&":
                    accepted = True
                else:
                    word_match = re.match(r"[A-Za-z0-9]+", rest)
                    if word_match is None or word_match.group(0)[0].islower():
                        accepted = True
            elif first in ".,;:()[]/-–—&":
                accepted = True
        if accepted:
            spans.append((index, match.start(), extended_end))
    return spans


def _prose_flat_text(lines: list[str], start: int, end: int) -> str:
    pieces: list[str] = []
    lower = max(0, start)
    upper = min(len(lines), end)
    for position in range(lower, upper):
        line = lines[position]
        stripped = line.strip()
        if not stripped or _is_boilerplate(line):
            continue
        if stripped.startswith(("*", "#")):
            continue
        if _is_index_list_header(line) or _is_combined_header(line):
            continue
        if _is_repeated_standard_header(line):
            continue
        if (
            _ROW_START_RE.match(line) is not None
            and _parse_index_heading(line) is None
            and _parse_generic_heading(line) is None
        ):
            continue
        pieces.append(stripped)
    return _normalize_space(" ".join(pieces))


def _target_specific_effective_dates(
    lines: list[str], start: int, end: int, target_index: str
) -> set[date]:
    text = _prose_flat_text(lines, start, end)
    occurrences = _effective_occurrences(text)
    mentions = [
        (mention_start, mention_end)
        for index, mention_start, mention_end in _target_mention_spans(text)
        if index == target_index
    ]
    if not occurrences or not mentions:
        return set()
    mapped: set[date] = set()
    for mention_start, mention_end in mentions:
        forward = [
            item
            for item in occurrences
            if item[1] >= mention_end and item[1] - mention_end <= 1500
        ]
        if forward:
            mapped.add(min(forward, key=lambda item: item[1])[0])
            continue
        backward = [
            item
            for item in occurrences
            if item[2] <= mention_start and mention_start - item[2] <= 1500
        ]
        if backward:
            mapped.add(max(backward, key=lambda item: item[2])[0])
    return mapped


def _primary_effective_dates(lines: list[str], start: int, end: int) -> set[date]:
    text = _prose_flat_text(lines, start, end)
    found: set[date] = set()
    for pattern in _PRIMARY_EFFECTIVE_PATTERNS:
        for match in pattern.finditer(text):
            parsed = _parse_date_token(match.group("date"))
            if parsed is not None:
                found.add(parsed)
    return found


def _lettered_group_region(
    lines: list[str],
    headings: list[tuple[int, str | None, str | None]],
    section_heading_index: int,
) -> tuple[int, int] | None:
    group_indices = [
        heading_index
        for heading_index, _target, _generic in headings
        if heading_index < section_heading_index
        and _parse_index_heading(lines[heading_index]) is None
        and _LETTERED_GROUP_RE.match(lines[heading_index]) is not None
    ]
    if not group_indices:
        return None
    start = group_indices[-1]
    later = [
        heading_index
        for heading_index, _target, _generic in headings
        if heading_index > start
        and _parse_index_heading(lines[heading_index]) is None
        and _LETTERED_GROUP_RE.match(lines[heading_index]) is not None
    ]
    return start, later[0] if later else len(lines)


def _effective_dates_are_historical_references(text: str, dates: set[date]) -> bool:
    occurrences = _effective_occurrences(text)
    for target_date in dates:
        dated = [item for item in occurrences if item[0] == target_date]
        if not dated:
            return False
        for _date, start, end in dated:
            context = text[max(0, start - 180) : min(len(text), end + 180)].casefold()
            if (
                re.search(
                    r"\b(?:was|were|had\s+been|earlier|previously|prior|"
                    r"instead\s+of)\b",
                    context,
                )
                is None
            ):
                return False
            if (
                re.search(
                    r"\b(?:shall|will|would|is\s+to\s+be|are\s+to|"
                    r"come\s+into\s+effect|become\s+effective)\b",
                    context,
                )
                is not None
            ):
                return False
    return True


def _resolve_section_context_dates(  # noqa: C901
    *,
    lines: list[str],
    headings: list[tuple[int, str | None, str | None]],
    heading_index: int,
    section_end: int,
    target: str,
    section_dates: set[date],
    preamble_dates: set[date],
    release_dates: set[date],
    primary_dates: set[date],
    revision: _RevisionPlan | None,
) -> set[date]:
    if len(section_dates) == 1:
        section_text = _flatten_lines(lines[heading_index + 1 : section_end])
        if len(preamble_dates) == 1 and _effective_dates_are_historical_references(
            section_text, section_dates
        ):
            return preamble_dates
        return section_dates
    if len(section_dates) > 1:
        mapped = _target_specific_effective_dates(
            lines, heading_index + 1, section_end, target
        )
        if len(mapped) == 1:
            return mapped
        if revision is not None and section_dates <= {
            revision.old_effective,
            revision.new_effective,
        }:
            return section_dates
        raise _ParseFailure("ambiguous_effective_date")
    group_region = _lettered_group_region(lines, headings, heading_index)
    if group_region is not None:
        group_start, group_end = group_region
        mapped = _target_specific_effective_dates(lines, group_start, group_end, target)
        if len(mapped) == 1:
            return mapped
        if len(mapped) > 1:
            raise _ParseFailure("ambiguous_effective_date")
        group_dates = _extract_effective_dates_prefer_change(
            _flatten_lines(lines[group_start:group_end])
        )
        if len(group_dates) == 1:
            return group_dates
        if len(group_dates) > 1:
            group_primary = _primary_effective_dates(lines, group_start, group_end)
            if len(group_primary) == 1:
                return group_primary
    if len(preamble_dates) == 1:
        return preamble_dates
    preamble_end = headings[0][0] if headings else len(lines)
    if len(preamble_dates) > 1:
        mapped = _target_specific_effective_dates(lines, 0, preamble_end, target)
        if len(mapped) == 1:
            return mapped
        if len(mapped) > 1:
            raise _ParseFailure("ambiguous_effective_date")
        if len(primary_dates) == 1:
            return primary_dates
        if revision is not None and preamble_dates <= {
            revision.old_effective,
            revision.new_effective,
        }:
            return preamble_dates
        if len(release_dates) == 1:
            return release_dates
        if (
            revision is not None
            and release_dates
            and release_dates <= {revision.old_effective, revision.new_effective}
        ):
            return release_dates
        return release_dates
    if len(release_dates) == 1:
        return release_dates
    if len(primary_dates) == 1:
        return primary_dates
    if (
        revision is not None
        and release_dates
        and release_dates <= {revision.old_effective, revision.new_effective}
    ):
        return release_dates
    return release_dates


def _clean_company_name(name: str) -> str:
    cleaned = _normalize_space(name).strip(" ,;")
    cleaned = re.sub(r"[*#]+\s*$", "", cleaned).strip()
    cleaned = _ALIAS_PARENTHETICAL_RE.sub("", cleaned).strip()
    return cleaned


def _clean_continuation_name(name: str) -> str:
    cleaned = _clean_company_name(name)
    return cleaned


def _resolve_effective(  # noqa: C901
    *,
    row_date: date | None,
    context_dates: set[date],
    release_dates: set[date],
    revision: _RevisionPlan | None,
    published: date,
) -> date:
    if row_date is not None:
        if published >= row_date:
            raise _ParseFailure("effective_not_after_published")
        return row_date
    candidates = context_dates if context_dates else release_dates
    if revision is not None:
        if not candidates or candidates <= {revision.new_effective}:
            chosen = revision.new_effective
        elif candidates == {revision.old_effective}:
            chosen = revision.old_effective
        elif candidates <= {revision.old_effective, revision.new_effective}:
            chosen = revision.new_effective
        elif len(candidates) == 1:
            chosen = next(iter(candidates))
        elif not candidates:
            chosen = revision.new_effective
        else:
            raise _ParseFailure("ambiguous_effective_date")
    else:
        if len(candidates) == 1:
            chosen = next(iter(candidates))
        elif not candidates:
            raise _ParseFailure("effective_date_missing")
        else:
            raise _ParseFailure("ambiguous_effective_date")
    if published >= chosen:
        raise _ParseFailure("effective_not_after_published")
    return chosen


def _find_standard_header(
    lines: list[str], trigger_index: int, end: int
) -> tuple[int, bool, bool]:
    for index in range(trigger_index + 1, min(end, trigger_index + 30)):
        line = lines[index]
        stripped = line.strip()
        if not stripped:
            continue
        if _is_boilerplate(line):
            continue
        lowered = _normalize_space(stripped).casefold()
        if (
            (
                "company name" in lowered
                or "security name" in lowered
                or "scrip name" in lowered
            )
            and "index name" not in lowered
            and "remarks" not in lowered
        ):
            symbol_column = "symbol" in lowered
            effective_column = "effective date" in lowered or "effective" in lowered
            return index, symbol_column, effective_column
        if _is_repeated_standard_header(line):
            continue
        if _is_combined_header(line) or _is_index_list_header(line):
            continue
        if (
            _match_change_phrase(line) is not None
            or _is_table_stop_line(line)
            or _parse_generic_heading(line) is not None
        ):
            raise _ParseFailure("malformed_table_header")
    raise _ParseFailure("malformed_table_header")


def _row_fields(
    rest: str, *, symbol_column: bool, effective_column: bool
) -> tuple[str, str | None, date | None, str]:
    row_date: date | None = None
    remaining = rest.strip()
    if effective_column:
        match = _TRAILING_DATE_RE.search(remaining)
        if match is None:
            raise _ParseFailure("malformed_effective_date")
        row_date = _parse_date_token(match.group("date"))
        if row_date is None:
            raise _ParseFailure("malformed_effective_date")
        remaining = remaining[: match.start()].rstrip()
    if symbol_column:
        parts = remaining.rsplit(None, 1)
        if len(parts) != 2:
            raise _ParseFailure("malformed_target_row")
        company_raw, symbol = parts[0].strip(), parts[1].strip()
        if _SYMBOL_RE.fullmatch(symbol) is None:
            raise _ParseFailure("malformed_target_row")
        marker_match = re.search(r"([*#])\s*$", company_raw)
        footnote_marker = marker_match.group(1) if marker_match else ""
        company = _clean_company_name(company_raw)
        if (
            not company
            or re.search(r"[A-Za-z]", company) is None
            or _ROW_SUFFIX_ONLY_RE.fullmatch(company) is not None
        ):
            raise _ParseFailure("malformed_target_row")
        return company, symbol, row_date, footnote_marker
    marker_match = re.search(r"([*#])\s*$", remaining)
    footnote_marker = marker_match.group(1) if marker_match else ""
    company = _clean_company_name(remaining)
    if (
        not company
        or re.search(r"[A-Za-z]", company) is None
        or _ROW_SUFFIX_ONLY_RE.fullmatch(company) is not None
    ):
        raise _ParseFailure("malformed_target_row")
    return company, None, row_date, footnote_marker


def _looks_like_continuation(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    indent = len(line) - len(line.lstrip())
    if indent < 2:
        return False
    if stripped.startswith(("*", "#")):
        return False
    if _is_boilerplate(line) or _is_repeated_standard_header(line):
        return False
    if _is_table_stop_line(line) or _match_change_phrase(line) is not None:
        return False
    return not re.match(
        r"^(?:The|This|Note|Place|Date|Annexure|Above|In\s+accordance)\b", stripped
    )


def _parse_standard_tables_range(
    lines: list[str],
    start: int,
    end: int,
    *,
    index: str,
    published: date,
    source_url: str,
    revision: _RevisionPlan | None,
    release_dates: set[date],
    context_dates: set[date],
) -> list[ParsedRowDraft]:
    rows: list[ParsedRowDraft] = []
    position = start
    while position < end:
        action = _match_change_phrase(lines[position])
        if action is None:
            position += 1
            continue
        header_index, symbol_column, effective_column = _find_standard_header(
            lines, position, end
        )
        current_rows, stop_index = _parse_standard_table(
            lines,
            header_index,
            end,
            action=action,
            index=index,
            published=published,
            source_url=source_url,
            symbol_column=symbol_column,
            effective_column=effective_column,
            revision=revision,
            release_dates=release_dates,
            context_dates=context_dates,
        )
        rows.extend(current_rows)
        position = max(stop_index, header_index + 1)
    return rows


def _next_row_is_symbol_only(lines: list[str], position: int, end: int) -> bool:
    scan = position + 1
    while scan < end:
        line = lines[scan]
        stripped = line.strip()
        if not stripped:
            scan += 1
            continue
        if _is_boilerplate(line) or _is_repeated_standard_header(line):
            scan += 1
            continue
        if _is_table_stop_line(line) or _match_change_phrase(line) is not None:
            return False
        row_match = _ROW_START_RE.match(line)
        if row_match is not None:
            rest = row_match.group(2).strip()
            if not rest:
                return False
            if _SYMBOL_RE.fullmatch(rest) is not None:
                return True
            parts = rest.rsplit(None, 1)
            if len(parts) != 2:
                return False
            suffix, symbol = parts[0].strip(), parts[1].strip()
            return bool(
                _SYMBOL_RE.fullmatch(symbol) is not None
                and _ROW_SUFFIX_ONLY_RE.fullmatch(suffix) is not None
            )
        indent = len(line) - len(line.lstrip())
        if indent >= 2:
            scan += 1
            continue
        return False
    return False


def _parse_standard_table(  # noqa: C901
    lines: list[str],
    header_index: int,
    end: int,
    *,
    action: str,
    index: str,
    published: date,
    source_url: str,
    symbol_column: bool,
    effective_column: bool,
    revision: _RevisionPlan | None,
    release_dates: set[date],
    context_dates: set[date],
) -> tuple[list[ParsedRowDraft], int]:
    parsed: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    pending_prefix: list[str] = []
    seen_numbers: set[int] = set()
    position = header_index + 1
    while position < end:
        raw = lines[position]
        stripped = raw.strip()
        if not stripped:
            lookahead = position + 1
            while lookahead < end and (
                not lines[lookahead].strip()
                or _is_boilerplate(lines[lookahead])
                or _is_repeated_standard_header(lines[lookahead])
            ):
                lookahead += 1
            if lookahead >= end:
                position = lookahead
                break
            next_line = lines[lookahead]
            if (
                _is_table_stop_line(next_line)
                or _match_change_phrase(next_line) is not None
            ):
                position = lookahead
                break
            if not (
                _ROW_START_RE.match(next_line) or _looks_like_continuation(next_line)
            ):
                position = lookahead
                break
            position = lookahead
            continue
        if _is_boilerplate(raw) or _is_repeated_standard_header(raw):
            position += 1
            continue
        if _is_table_stop_line(raw) or _match_change_phrase(raw) is not None:
            break
        if re.fullmatch(r"\s{20,}\d{1,4}\s*", raw) is not None:
            position += 1
            continue
        row_match = _ROW_START_RE.match(raw)
        if row_match is not None:
            number = int(row_match.group(1))
            if number <= 0 or number in seen_numbers:
                raise _ParseFailure("malformed_target_row")
            rest = row_match.group(2).strip()
            if not rest:
                raise _ParseFailure("malformed_target_row")
            combined_rest = (
                _normalize_space(f"{' '.join(pending_prefix)} {rest}")
                if pending_prefix
                else rest
            )
            company, symbol, row_date, footnote_marker = _row_fields(
                combined_rest,
                symbol_column=symbol_column,
                effective_column=effective_column,
            )
            pending_prefix.clear()
            current = {
                "number": number,
                "company": company,
                "symbol": symbol,
                "row_date": row_date,
                "footnote_marker": footnote_marker,
                "line_number": position + 1,
            }
            parsed.append(current)
            seen_numbers.add(number)
            position += 1
            continue
        if _looks_like_continuation(raw):
            continuation = _clean_continuation_name(stripped)
            if symbol_column and _next_row_is_symbol_only(lines, position, end):
                if continuation:
                    pending_prefix.append(continuation)
                position += 1
                continue
            if pending_prefix:
                if continuation:
                    pending_prefix.append(continuation)
                position += 1
                continue
            if current is not None:
                if continuation:
                    current["company"] = _normalize_space(
                        f"{current['company']} {continuation}"
                    )
                position += 1
                continue
        raise _ParseFailure("malformed_target_row")
    if pending_prefix:
        raise _ParseFailure("malformed_target_row")
    if not parsed:
        raise _ParseFailure("malformed_target_row")
    reversal_footnotes: dict[str, str] = {}
    scan = position
    while scan < end:
        footnote_line = lines[scan]
        footnote_stripped = footnote_line.strip()
        if not footnote_stripped or _is_boilerplate(footnote_line):
            scan += 1
            continue
        if footnote_stripped.startswith(("*", "#")):
            marker = footnote_stripped[0]
            lowered = footnote_stripped.casefold()
            if re.search(r"\brevers(?:ed|al|es|ing)?\b", lowered) is not None:
                reversed_action = ""
                if (
                    re.search(r"\b(?:exclusion|excluded|removal|removed)\b", lowered)
                    is not None
                ):
                    reversed_action = "remove"
                elif (
                    re.search(r"\b(?:inclusion|included|addition|added)\b", lowered)
                    is not None
                ):
                    reversed_action = "add"
                if reversed_action:
                    reversal_footnotes[marker] = reversed_action
            scan += 1
            continue
        break
    rows: list[ParsedRowDraft] = []
    for item in parsed:
        effective = _resolve_effective(
            row_date=item["row_date"],
            context_dates=context_dates,
            release_dates=release_dates,
            revision=revision,
            published=published,
        )
        state_change = action
        footnote_marker = item["footnote_marker"]
        if footnote_marker and footnote_marker in reversal_footnotes:
            reversed_action = reversal_footnotes[footnote_marker]
            if action == "add" and reversed_action == "remove":
                state_change = "cancel_remove"
            elif action == "remove" and reversed_action == "add":
                state_change = "cancel_add"
            else:
                raise _ParseFailure("malformed_target_row")
        rows.append(
            ParsedRowDraft(
                index=index,
                published=published,
                effective=effective,
                state_change=state_change,
                symbol=item["symbol"],
                company_name=_clean_company_name(item["company"]),
                source=source_url,
                source_text_line=item["line_number"],
            )
        )
    return rows, position


# ---------------------------------------------------------------------------
# Prose-only notices, index-list tables and combined revocation tables
# ---------------------------------------------------------------------------


def _parse_prose_only_standard(
    lines: list[str],
    *,
    published: date,
    source_url: str,
    revision: _RevisionPlan | None,
    release_dates: set[date],
) -> list[ParsedRowDraft]:
    trigger_positions = [
        position
        for position, line in enumerate(lines)
        if _match_change_phrase(line) is not None
    ]
    if not trigger_positions:
        return []
    prose_lines = [
        line
        for line in lines[: trigger_positions[0]]
        if not _is_boilerplate(line)
        and _parse_generic_heading(line) is None
        and _parse_index_heading(line) is None
    ]
    mentions = set(_find_target_mentions(_flatten_lines(prose_lines)))
    if not mentions:
        return []
    if len(mentions) > 1:
        raise _ParseFailure("ambiguous_target_index")
    target_index = next(iter(mentions))
    context_dates = release_dates
    if len(context_dates) != 1:
        mapped = _target_specific_effective_dates(lines, 0, len(lines), target_index)
        if len(mapped) == 1:
            context_dates = mapped
        else:
            primary = _primary_effective_dates(lines, 0, len(lines))
            if len(primary) == 1:
                context_dates = primary
    return _parse_standard_tables_range(
        lines,
        0,
        len(lines),
        index=target_index,
        published=published,
        source_url=source_url,
        revision=revision,
        release_dates=release_dates,
        context_dates=context_dates,
    )


_PROSE_CONSEQUENCE_RE = re.compile(
    r"(?:^|[.;:,\s])(?P<company>[A-Z][A-Za-z0-9&.'’()\-]*(?:\s+[A-Za-z0-9&.'’()\-]+){0,10}?\s+"
    r"(?:Ltd\.?|Limited|Pvt\.?\s+Ltd\.?|Private\s+Limited))\s+"
    r"(?i:will\s+(?:also\s+)?be\s+(?P<verb>included|excluded|added|removed)\s+in)\s+"
    r"((?i:(?P<index>(?:(?:S&P\s+)?CNX|NIFTY)\s+(?:500|200))))\b"
)


def _release_company_symbol(  # noqa: C901
    lines: list[str], company_name: str
) -> str | None:
    normalized = normalize_company_name(company_name)
    candidates: set[str] = set()
    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            continue
        row_match = _ROW_START_RE.match(raw)
        rest = row_match.group(2).strip() if row_match is not None else stripped
        divided = rest.rsplit(None, 1)
        if len(divided) != 2:
            continue
        company_raw, symbol = divided
        symbol = symbol.strip("*#.,;:")
        if _SYMBOL_RE.fullmatch(symbol) is None:
            continue
        company_candidate = _clean_company_name(company_raw)
        if not company_candidate:
            continue
        if normalize_company_name(company_candidate) == normalized:
            candidates.add(symbol)
    if len(candidates) == 1:
        return next(iter(candidates))
    inline = re.compile(
        rf"{re.escape(company_name)}\s*\(\s*(?:Symbol\s*:\s*)?"
        r"(?P<symbol>[A-Z][A-Z0-9&-]{0,31})\s*\)"
    )
    inline_candidates: set[str] = set()
    for raw in lines:
        for match in inline.finditer(raw):
            symbol = match.group("symbol")
            if _SYMBOL_RE.fullmatch(symbol) is not None:
                inline_candidates.add(symbol)
    if len(inline_candidates) == 1:
        return next(iter(inline_candidates))
    return None


def _parse_target_prose_consequences(
    lines: list[str],
    start: int,
    end: int,
    *,
    index: str,
    published: date,
    source_url: str,
    revision: _RevisionPlan | None,
    release_dates: set[date],
    context_dates: set[date],
) -> list[ParsedRowDraft]:
    text = _flatten_lines(lines[start:end])
    rows: list[ParsedRowDraft] = []
    for match in _PROSE_CONSEQUENCE_RE.finditer(text):
        mentioned = _parse_exact_index_cell(match.group("index"))
        if mentioned != index:
            continue
        company = _clean_company_name(match.group("company"))
        symbol = _release_company_symbol(lines[start:end], company)
        if symbol is None:
            symbol = _release_company_symbol(lines, company)
        if symbol is None:
            raise _ParseFailure("prose_change_unparseable")
        verb = match.group("verb").casefold()
        action = "add" if verb.startswith(("includ", "add")) else "remove"
        effective = _resolve_effective(
            row_date=None,
            context_dates=context_dates,
            release_dates=release_dates,
            revision=revision,
            published=published,
        )
        first_token = company.split()[0]
        source_line = start + 1
        for position in range(start, end):
            normalized = _normalize_space(lines[position])
            if "will be" in normalized.casefold() and first_token in normalized:
                source_line = position + 1
                break
        rows.append(
            ParsedRowDraft(
                index=index,
                published=published,
                effective=effective,
                state_change=action,
                symbol=symbol,
                company_name=company,
                source=source_url,
                source_text_line=source_line,
            )
        )
    return rows


def _parse_exact_index_cell(text: str) -> str | None:
    title = _normalize_space(text).strip(" :")
    if _TARGET_EXACT_RE.fullmatch(title) is None:
        return None
    return "nifty500" if "500" in title else "nifty200"


def _collect_index_list_table(  # noqa: C901
    lines: list[str], header_index: int, end: int
) -> tuple[list[tuple[str, int]], int, bool]:
    rows: list[tuple[str, int]] = []
    expected_number = 1
    malformed = False
    position = header_index + 1
    current_number: int | None = None
    while position < end:
        raw = lines[position]
        stripped = raw.strip()
        if not stripped:
            lookahead = position + 1
            while lookahead < end and (
                not lines[lookahead].strip()
                or _is_boilerplate(lines[lookahead])
                or _is_index_list_header(lines[lookahead])
            ):
                lookahead += 1
            if lookahead >= end:
                position = lookahead
                break
            next_line = lines[lookahead]
            if _is_table_stop_line(next_line) or _is_combined_header(next_line):
                position = lookahead
                break
            if _ROW_START_RE.match(next_line) is not None:
                position = lookahead
                continue
            if len(next_line) - len(next_line.lstrip()) >= 2:
                position = lookahead
                continue
            position = lookahead
            break
        if _is_boilerplate(raw) or _is_index_list_header(raw):
            position += 1
            continue
        if _is_table_stop_line(raw) or _is_combined_header(raw):
            break
        row_match = _ROW_START_RE.match(raw)
        if row_match is not None:
            number = int(row_match.group(1))
            rest = row_match.group(2).strip()
            if number != expected_number or not rest:
                malformed = True
                break
            rows.append((rest, position + 1))
            current_number = number
            expected_number += 1
            position += 1
            continue
        indent = len(raw) - len(raw.lstrip())
        if current_number is not None and indent >= 2:
            previous, previous_line = rows[-1]
            rows[-1] = (_normalize_space(f"{previous} {stripped}"), previous_line)
            position += 1
            continue
        break
    if not rows:
        malformed = True
    return rows, position, malformed


def _find_decision_matches(context_text: str) -> list[tuple[int, str, re.Match[str]]]:
    matches: list[tuple[int, str, re.Match[str]]] = []
    patterns = (
        (
            "decided",
            re.compile(
                r"\b(?:has|have|had)\s+decided\s+to\s+"
                r"(?P<verb>exclude|include|remove|add)\s+"
                r"(?P<subject>.+?)\s+from\s+"
                r"(?:various|the\s+following|following)?\s*"
                r"(?:Nifty\s+)?indices\b",
                re.IGNORECASE,
            ),
        ),
        (
            "decided_include",
            re.compile(
                r"\b(?:has|have|had)\s+decided\s+to\s+"
                r"(?P<verb>include|add)\s+"
                r"(?P<subject>.+?)\s+(?:in|into)\s+"
                r"(?:various|the\s+following|following)?\s*"
                r"(?:Nifty\s+)?indices\b",
                re.IGNORECASE,
            ),
        ),
        (
            "dummy",
            re.compile(
                r"\bdemerged\s+entit(?:y|ies)\s+(?P<subject>.+?)\s+"
                r"shall\s+be\s+included\b",
                re.IGNORECASE,
            ),
        ),
        (
            "shall_excluded",
            re.compile(
                r"(?:^|[.;:])\s*(?P<subject>.+?)\s+"
                r"shall\s+be\s+(?P<verb>excluded|included)\s+from\s+"
                r"(?:the\s+)?(?:following|various)?\s*(?:Nifty\s+)?indices\b",
                re.IGNORECASE,
            ),
        ),
        (
            "spun_off",
            re.compile(
                r"\bspun[\s-]*off\s+entity\s+shall\s+be\s+"
                r"(?P<verb>included|excluded)\b",
                re.IGNORECASE,
            ),
        ),
    )
    for kind, pattern in patterns:
        matches.extend(
            (match.start(), kind, match) for match in pattern.finditer(context_text)
        )
    return sorted(matches, key=lambda item: (item[0], item[1]))


def _parse_parenthesized_pairs(subject: str) -> list[tuple[str, str]]:
    symbol_matches = list(
        re.finditer(
            r"\(\s*(?:Symbol\s*:\s*)?(?P<symbol>[A-Z][A-Z0-9&-]{0,31})\s*\)",
            subject,
            re.IGNORECASE,
        )
    )
    pairs: list[tuple[str, str]] = []
    previous_end = 0
    for match in symbol_matches:
        raw_name = subject[previous_end : match.start()]
        name = re.sub(r"^(?:[\s,;]+|(?:and|or)\s+)+", "", raw_name, flags=re.IGNORECASE)
        name = _clean_company_name(name)
        if len(name) > 120:
            for separator in ",;":
                positions = [
                    index
                    for index, character in enumerate(name)
                    if character == separator
                ]
                for index in positions:
                    suffix = name[index + 1 :].strip()
                    if (
                        re.match(
                            r"^[A-Z][A-Za-z0-9&.,'’()\- ]*?"
                            r"\b(?:Ltd\.?|Limited)\b",
                            suffix,
                        )
                        is not None
                    ):
                        name = suffix
                        break
                else:
                    continue
                break
        symbol = match.group("symbol")
        if _SYMBOL_RE.fullmatch(symbol) is None:
            continue
        if name:
            pairs.append((name, symbol))
        previous_end = match.end()
    return pairs


def _split_names_list(text: str) -> list[str]:  # noqa: C901
    raw_parts: list[str] = []
    buffer: list[str] = []
    depth = 0
    index = 0
    while index < len(text):
        character = text[index]
        if character == "(":
            depth += 1
            buffer.append(character)
            index += 1
            continue
        if character == ")":
            depth = max(0, depth - 1)
            buffer.append(character)
            index += 1
            continue
        if depth == 0 and character == ",":
            raw_parts.append("".join(buffer))
            buffer = []
            index += 1
            continue
        buffer.append(character)
        index += 1
    raw_parts.append("".join(buffer))
    parts: list[str] = []
    for raw_part in raw_parts:
        part = raw_part.strip(" ,;")
        if not part:
            continue
        cursor = 0
        pieces: list[str] = []
        search_from = 0
        while True:
            match = re.search(r"\s+and\s+", part[search_from:], re.IGNORECASE)
            if match is None:
                break
            boundary = search_from + match.start()
            left = part[cursor:boundary].strip(" ,;")
            if left and re.search(
                r"(?:Ltd\.?|Limited|Pvt\.?|Private)\s*$", left, re.IGNORECASE
            ):
                pieces.append(left)
                cursor = search_from + match.end()
            search_from = search_from + match.end()
        tail = part[cursor:].strip(" ,;")
        if tail:
            pieces.append(tail)
        parts.extend(pieces)
    return parts


def _extract_company_name_from_context(
    context_text: str, fallback_text: str
) -> str | None:
    into_match = re.search(
        r"\b(?:into|namely)\s+(?:the\s+)?"
        r"(?P<name>[A-Z][A-Za-z0-9&.,'’()\- ]*?"
        r"(?:Ltd\.?|Limited|Pvt\.?\s+Ltd\.?|Private\s+Limited))",
        context_text,
    )
    if into_match is not None:
        return _clean_company_name(into_match.group("name"))
    title_match = re.search(
        r"(?:Exclusion|Inclusion|Corporate\s+Action\s+Adjustment)\s+"
        r"(?:of|for)\s+(?P<name>.+?)(?:\s+from\s+Nifty|\s+in\s+Nifty|"
        r"\s+from\s+the|\s+in\s+indices|\s+from\s+indices)",
        fallback_text,
        re.IGNORECASE,
    )
    if title_match is not None:
        return _clean_company_name(title_match.group("name"))
    return None


def _parse_dummy_inclusion_subject(
    subject: str, context_text: str, fallback_text: str
) -> list[tuple[str, str]]:
    text = _normalize_space(subject)
    dummy_match = re.search(
        r"\(?\s*with\s+(?:a\s+)?dummy\s+symbols?", text, re.IGNORECASE
    )
    if dummy_match is not None:
        names_part = text[: dummy_match.start()].strip(" ()")
        symbols_part = text[dummy_match.end() :].strip(" ()")
        symbols_part = re.sub(
            r"^(?:[“\"']|of\s+|s\s*)?", "", symbols_part, flags=re.IGNORECASE
        )
        symbols_part = symbols_part.strip("“”\"'() ")
        names = [
            name
            for name in _split_names_list(names_part)
            if name and re.search(r"[A-Za-z]", name)
        ]
        symbols = [
            value
            for value in re.findall(r"[A-Z][A-Z0-9&-]{0,31}", symbols_part)
            if _SYMBOL_RE.fullmatch(value) is not None
        ]
        if names and len(names) == len(symbols):
            return [(name, symbol) for name, symbol in zip(names, symbols, strict=True)]
    with_match = re.search(
        r"(?P<names>.+?)\s+with\s+(?:a\s+)?dummy\s+symbols?\s*"
        r"(?:[“\"'](?P<quoted>[^”\"']+)[”\"']|(?P<plain>[A-Za-z0-9,&“”\"' \-]+?))"
        r"\s+(?:respectively\s+)?$",
        text,
        re.IGNORECASE,
    )
    if with_match is not None:
        names = [
            name
            for name in _split_names_list(with_match.group("names"))
            if name and re.search(r"[A-Za-z]", name)
        ]
        symbol_text = with_match.group("quoted") or with_match.group("plain") or ""
        symbols = [
            value
            for value in re.findall(r"[A-Z][A-Z0-9&-]{0,31}", symbol_text)
            if _SYMBOL_RE.fullmatch(value) is not None
        ]
        if names and len(names) == len(symbols):
            return [(name, symbol) for name, symbol in zip(names, symbols, strict=True)]
    quoted_symbols = re.findall(r"[“\"']([A-Z][A-Z0-9&-]{0,31})[”\"']", text)
    if quoted_symbols:
        name = re.sub(
            r"\(?\s*with\s+(?:a\s+)?dummy\s+symbol.*$", "", text, flags=re.IGNORECASE
        ).strip(" ()")
        if not name:
            name = _extract_company_name_from_context(context_text, fallback_text) or ""
        if name and len(quoted_symbols) == 1:
            return [(name, quoted_symbols[0])]
    if "spun off entity" in text.casefold() or "spun-off entity" in text.casefold():
        name = _extract_company_name_from_context(context_text, fallback_text)
        if name is not None:
            return [(name, "")]
    raise _ParseFailure("prose_change_unparseable")


def _bounded_symbol_adjacent_company_name(  # noqa: C901
    lines: list[str], symbol: str
) -> str | None:
    symbol_pattern = re.compile(
        rf"\(\s*(?:Symbol\s*:\s*)?{re.escape(symbol)}\s*\)", re.IGNORECASE
    )
    sentence_break = re.compile(r"(?<=[.!?])[)»”\"’']?\s+(?=[A-Z])")
    boundary_re = re.compile(
        r"(?:[,;:]|\b(?:excludes?|excluded|excluding|includes?|included|including|"
        r"inclusion\s+of|exclusion\s+of|into|namely)\b)\s+",
        re.IGNORECASE,
    )
    company_re = re.compile(
        r"(?P<name>[A-Z][A-Za-z0-9&.'’()\-]*(?:\s+[A-Za-z0-9&.'’()\-]+){0,10}?"
        r"\s+(?:Ltd\.?|Limited|Pvt\.?\s+Ltd\.?|Private\s+Limited))\Z"
    )
    full_text = _flatten_lines(lines)
    if symbol_pattern.search(full_text) is None:
        return None
    for sentence in sentence_break.split(full_text):
        if symbol_pattern.search(sentence) is None:
            continue
        for match in symbol_pattern.finditer(sentence):
            prefix = sentence[: match.start()].strip(" ,;:-")
            if not prefix or len(prefix) > 220:
                continue
            boundaries = list(boundary_re.finditer(prefix))
            if boundaries:
                prefix = prefix[boundaries[-1].end() :].strip()
            if not prefix or len(prefix) > 160:
                continue
            if re.search(r"[;:!?]", prefix) is not None:
                continue
            company_match = company_re.fullmatch(prefix)
            if company_match is None:
                continue
            company = _clean_company_name(company_match.group("name"))
            if (
                company
                and re.search(r"[A-Za-z]", company) is not None
                and _ROW_SUFFIX_ONLY_RE.fullmatch(company) is None
            ):
                return company
    return None


def _parse_subject_entries(  # noqa: C901
    subject: str,
    context_text: str,
    full_text: str,
    lines: list[str],
) -> list[tuple[str, str]]:
    stripped = _normalize_space(subject).strip(" ,;")
    pairs = _parse_parenthesized_pairs(stripped)
    if pairs:
        return pairs
    if _SYMBOL_RE.fullmatch(stripped):
        symbol = stripped
        title_name = _extract_company_name_from_context(context_text, full_text)
        if title_name is not None:
            return [(_clean_company_name(title_name), symbol)]
        bounded_name = _bounded_symbol_adjacent_company_name(lines, symbol)
        if bounded_name is not None:
            return [(bounded_name, symbol)]
        raise _ParseFailure("prose_change_unparseable")
    if stripped.casefold() in {"the company", "the companies", "these companies"}:
        title_name = _extract_company_name_from_context(context_text, full_text)
        if title_name is None:
            title_name = _extract_company_name_from_context(full_text, full_text)
        if title_name is not None:
            symbol_match = re.search(
                rf"{re.escape(title_name)}\s*\(\s*(?:Symbol\s*:\s*)?"
                r"(?P<symbol>[A-Z][A-Z0-9&-]{0,31})\s*\)",
                full_text,
            )
            if symbol_match is not None:
                symbol = symbol_match.group("symbol")
                if _SYMBOL_RE.fullmatch(symbol) is not None:
                    return [(_clean_company_name(title_name), symbol)]
            # Require a stated symbol; never guess in an index-list notice.
        raise _ParseFailure("prose_change_unparseable")
    symbol_match = re.search(
        rf"{re.escape(stripped)}\s*\(\s*(?:Symbol\s*:\s*)?"
        r"(?P<symbol>[A-Z][A-Z0-9&-]{0,31})\s*\)",
        full_text,
    )
    if symbol_match is not None:
        symbol = symbol_match.group("symbol")
        if _SYMBOL_RE.fullmatch(symbol) is not None:
            return [(_clean_company_name(stripped), symbol)]
    raise _ParseFailure("prose_change_unparseable")


def _verb_to_action(verb: str) -> str:
    lowered = verb.casefold()
    if lowered in {"include", "add", "included"}:
        return "add"
    if lowered in {"exclude", "remove", "excluded"}:
        return "remove"
    raise _ParseFailure("prose_change_unparseable")


def _parse_index_list_decision(  # noqa: C901
    context_text: str, full_text: str, lines: list[str]
) -> tuple[str, list[tuple[str, str]], date]:
    matches = _find_decision_matches(context_text)
    if not matches:
        raise _ParseFailure("prose_change_unparseable")
    start, kind, match = matches[-1]
    if kind in {"decided", "decided_include", "shall_excluded"}:
        action = _verb_to_action(match.group("verb"))
        entries = _parse_subject_entries(
            match.group("subject"), context_text, full_text, lines
        )
    elif kind == "spun_off":
        action = _verb_to_action(match.group("verb"))
        name = _extract_company_name_from_context(context_text, full_text)
        if name is None:
            raise _ParseFailure("prose_change_unparseable")
        entries = [(name, "")]
    else:
        action = "add"
        entries = _parse_dummy_inclusion_subject(
            match.group("subject"), context_text, full_text
        )
    for name, symbol in entries:
        if kind == "spun_off":
            if not name:
                raise _ParseFailure("prose_change_unparseable")
            continue
        if _SYMBOL_RE.fullmatch(symbol) is None or not name:
            raise _ParseFailure("prose_change_unparseable")
    tail = context_text[match.end() :]
    dates = _extract_effective_dates(tail)
    if len(dates) > 1:
        dates = _extract_effective_dates(context_text[start:])
    if not dates:
        dates = _extract_effective_dates_prefer_change(full_text)
    if len(dates) > 1:
        raise _ParseFailure("ambiguous_effective_date")
    if not dates:
        raise _ParseFailure("effective_date_missing")
    effective = next(iter(dates))
    return action, entries, effective


def _parse_index_list_tables(  # noqa: C901
    lines: list[str],
    headings: list[tuple[int, str | None, str | None]],
    *,
    published: date,
    source_url: str,
) -> list[ParsedRowDraft]:
    rows: list[ParsedRowDraft] = []
    full_text = _flatten_lines(lines)
    position = 0
    while position < len(lines):
        if not _is_index_list_header(lines[position]):
            position += 1
            continue
        header_index = position
        table_rows, stop_index, malformed = _collect_index_list_table(
            lines, header_index, len(lines)
        )
        if malformed:
            context_start = _block_start(headings, header_index)
            context_text = _flatten_lines(lines[context_start:header_index])
            if re.search(
                r"\b(?:excluded|included|exclude|include)\b",
                context_text,
                re.IGNORECASE,
            ):
                raise _ParseFailure("malformed_index_list")
            position = max(stop_index, header_index + 1)
            continue
        target_rows: list[tuple[str, int]] = []
        seen_targets: set[str] = set()
        for index_name, line_number in table_rows:
            target = _parse_exact_index_cell(index_name)
            if target is None:
                continue
            if target in seen_targets:
                raise _ParseFailure("duplicate_index_list_entry")
            seen_targets.add(target)
            target_rows.append((target, line_number))
        if not target_rows:
            position = max(stop_index, header_index + 1)
            continue
        context_start = _block_start(headings, header_index)
        context_text = _flatten_lines(lines[context_start:header_index])
        action, entries, effective = _parse_index_list_decision(
            context_text, full_text, lines
        )
        if published >= effective:
            raise _ParseFailure("effective_not_after_published")
        for target_index, line_number in target_rows:
            for company_name, symbol in entries:
                rows.append(
                    ParsedRowDraft(
                        index=target_index,
                        published=published,
                        effective=effective,
                        state_change=action,
                        symbol=symbol or None,
                        company_name=_clean_company_name(company_name),
                        source=source_url,
                        source_text_line=line_number,
                    )
                )
        position = max(stop_index, header_index + 1)
    return rows


def _block_start(headings: list[tuple[int, str | None, str | None]], index: int) -> int:
    start = 0
    for heading_index, _target, _generic in headings:
        if heading_index < index:
            start = heading_index + 1
        else:
            break
    return start


def _block_bounds(
    headings: list[tuple[int, str | None, str | None]],
    index: int,
    line_count: int,
) -> tuple[int, int]:
    start = 0
    end = line_count
    for heading_index, _target, _generic in headings:
        if heading_index < index:
            start = heading_index + 1
        elif heading_index > index:
            end = heading_index
            break
    return start, end


def _collect_combined_table(
    lines: list[str], header_index: int, end: int
) -> tuple[list[tuple[int, str]], int]:
    included: list[tuple[int, str]] = []
    position = header_index + 1
    while position < end:
        raw = lines[position]
        stripped = raw.strip()
        if not stripped:
            lookahead = position + 1
            while lookahead < end and (
                not lines[lookahead].strip()
                or _is_boilerplate(lines[lookahead])
                or _is_combined_header(lines[lookahead])
            ):
                lookahead += 1
            if lookahead >= end:
                position = lookahead
                break
            next_line = lines[lookahead]
            if _is_combined_stop_line(next_line):
                position = lookahead
                break
            if (
                _COMBINED_ACTION_RE.match(next_line.strip()) is not None
                or _COMBINED_MALFORMED_REMARK_RE.search(next_line) is not None
                or _COMBINED_ANCHOR_RE.match(next_line) is not None
                or len(next_line) - len(next_line.lstrip()) >= 2
            ):
                position = lookahead
                continue
            position = lookahead
            break
        if _is_boilerplate(raw) or _is_combined_header(raw):
            position += 1
            continue
        if _is_combined_stop_line(raw):
            break
        included.append((position, raw))
        position += 1
    return included, position


def _is_combined_stop_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    if stripped.startswith(("*", "#")):
        return True
    if _is_table_stop_line(line):
        return True
    return bool(
        re.match(
            r"^(?:The\s+following|This\s+press\s+release|In\s+accordance|For\s+detailed|"
            r"About\s+NSE|Press\s+contact|Email\s+ID:|Place:|Date:|Note:)",
            stripped,
        )
    )


def _group_target_index(group_lines: list[tuple[int, str]]) -> str | None:
    targets: set[str] = set()
    for _position, raw in group_lines:
        for match in _COMBINED_ALIAS_RE.finditer(raw):
            targets.add("nifty500" if match.group(1) == "500" else "nifty200")
    if len(targets) > 1:
        raise _ParseFailure("ambiguous_target_index")
    return next(iter(targets)) if targets else None


def _combined_company_from_wraps(
    group_lines: list[tuple[int, str]],
    action_position: int,
    action_positions: set[int],
) -> str:
    action_order = sorted(action_positions)
    line_positions = [position for position, _raw in group_lines]
    if action_position not in line_positions:
        return ""
    cursor = line_positions.index(action_position)
    collected: list[str] = []
    index = cursor - 1
    while index >= 0:
        position, raw = group_lines[index]
        if position in action_positions:
            break
        collected.append(raw)
        index -= 1
    collected.reverse()
    index = cursor + 1
    while index < len(group_lines):
        position, raw = group_lines[index]
        if position in action_positions:
            break
        collected.append(raw)
        index += 1
    pieces: list[str] = []
    for raw in collected:
        text = raw.strip()
        text = re.sub(r"^\d{1,3}\s+", "", text)
        text = re.sub(
            r"\b(?:(?:S&P\s+)?CNX|NIFTY)\s+(?:500|200)(?:\s+Index)?\b",
            " ",
            text,
            flags=re.IGNORECASE,
        )
        text = _clean_company_name(text)
        if text and re.search(r"[A-Za-z]", text):
            pieces.append(text)
    del action_order
    return _normalize_space(" ".join(pieces))


def _parse_combined_tables(  # noqa: C901
    lines: list[str],
    headings: list[tuple[int, str | None, str | None]],
    *,
    published: date,
    source_url: str,
    release_dates: set[date],
    revision: _RevisionPlan | None,
) -> list[ParsedRowDraft]:
    rows: list[ParsedRowDraft] = []
    position = 0
    while position < len(lines):
        if not _is_combined_header(lines[position]):
            position += 1
            continue
        header_index = position
        included, stop_index = _collect_combined_table(lines, header_index, len(lines))
        if not included:
            raise _ParseFailure("malformed_combined_table")
        anchors: list[tuple[int, int]] = []
        expected = 1
        for line_position, (_line_index, raw) in enumerate(included):
            match = _COMBINED_ANCHOR_RE.match(raw)
            if match is None:
                continue
            number = int(match.group(2))
            if number == expected:
                anchors.append((line_position, number))
                expected += 1
        if not anchors:
            raise _ParseFailure("malformed_combined_table")
        actions: list[dict[str, Any]] = []
        for line_position, (line_index, raw) in enumerate(included):
            stripped = raw.strip()
            if not stripped:
                continue
            match = _COMBINED_ACTION_RE.match(stripped)
            if match is not None:
                symbol = match.group("symbol")
                if _SYMBOL_RE.fullmatch(symbol) is None:
                    raise _ParseFailure("malformed_combined_remark")
                actions.append(
                    {
                        "position": line_position,
                        "line_index": line_index,
                        "symbol": symbol,
                        "prefix": (match.group("prefix") or "").strip(),
                        "remark": _normalize_space(match.group("remark")).casefold(),
                    }
                )
                continue
            if _COMBINED_MALFORMED_REMARK_RE.search(stripped) is not None:
                raise _ParseFailure("malformed_combined_remark")
        if not actions:
            raise _ParseFailure("malformed_combined_table")
        anchor_positions = [item[0] for item in anchors]
        action_positions = {item["position"] for item in actions}
        nearest_anchor: dict[int, int] = {}
        for line_position in range(len(included)):
            nearest_anchor[line_position] = min(
                range(len(anchor_positions)),
                key=lambda index: (
                    abs(line_position - anchor_positions[index]),
                    index,
                ),
            )
        grouped_lines: dict[int, list[tuple[int, str]]] = defaultdict(list)
        grouped_actions: dict[int, list[dict[str, Any]]] = defaultdict(list)
        all_table_lines = [
            (line_position, raw)
            for line_position, (_line_index, raw) in enumerate(included)
        ]
        for line_position, (_line_index, raw) in enumerate(included):
            grouped_lines[nearest_anchor[line_position]].append((line_position, raw))
        for action in actions:
            grouped_actions[nearest_anchor[action["position"]]].append(action)

        block_start, block_end = _block_bounds(headings, header_index, len(lines))
        block_dates = _extract_effective_dates_prefer_change(
            _flatten_lines(lines[block_start:block_end])
        )
        remark_map = {
            "inclusion": "add",
            "exclusion": "remove",
            "inclusion revoked": "cancel_add",
            "exclusion revoked": "cancel_remove",
        }
        for anchor_index, (_anchor_pos, _number) in enumerate(anchors):
            group_lines = sorted(grouped_lines[anchor_index])
            target_index = _group_target_index(group_lines)
            if target_index is None:
                continue
            for action in sorted(
                grouped_actions[anchor_index], key=lambda item: item["position"]
            ):
                remark = action["remark"]
                if remark not in remark_map:
                    raise _ParseFailure("malformed_combined_remark")
                state_change = remark_map[remark]
                prefix = action["prefix"]
                prefix = re.sub(r"^\d{1,3}\s+", "", prefix).strip()
                prefix = re.sub(
                    r"^(?:(?:S&P\s+)?CNX|NIFTY)\s+(?:500|200)(?:\s+Index)?\s+",
                    "",
                    prefix,
                    flags=re.IGNORECASE,
                ).strip()
                if prefix and re.search(r"[A-Za-z]", prefix):
                    company = _clean_company_name(prefix)
                else:
                    company = _combined_company_from_wraps(
                        all_table_lines, action["position"], action_positions
                    )
                if not company:
                    raise _ParseFailure("malformed_combined_table")
                effective = _resolve_effective(
                    row_date=None,
                    context_dates=block_dates,
                    release_dates=release_dates,
                    revision=revision,
                    published=published,
                )
                rows.append(
                    ParsedRowDraft(
                        index=target_index,
                        published=published,
                        effective=effective,
                        state_change=state_change,
                        symbol=action["symbol"],
                        company_name=company,
                        source=source_url,
                        source_text_line=action["line_index"] + 1,
                    )
                )
        position = max(stop_index, header_index + 1)
    return rows


def _earlier_reference_dates(text: str) -> tuple[set[date], str | None]:
    dates: set[date] = set()
    patterns = (
        re.compile(
            rf"\bpress\s+release\s+(?:issued\s+by\s+IISL\s+)?(?:dated|on)\s+"
            rf"(?P<date>{_DATE_TOKEN_PATTERN})",
            re.IGNORECASE,
        ),
        re.compile(
            rf"\bOn\s+(?P<date>{_DATE_TOKEN_PATTERN}),?\s+"
            rf"(?:IISL|NSE\s+Indices(?:\s+Limited)?)\s+(?:had\s+)?announced\b",
            re.IGNORECASE,
        ),
    )
    for pattern in patterns:
        for match in pattern.finditer(text):
            parsed = _parse_date_token(match.group("date"))
            if parsed is None:
                return set(), "ambiguous_revision"
            dates.add(parsed)
    return dates, None


def _earlier_announcement_old_dates(text: str) -> set[date]:
    old_dates: set[date] = set()
    pattern = re.compile(
        rf"\bOn\s+(?P<date>{_DATE_TOKEN_PATTERN}),?\s+"
        rf"(?:IISL|NSE\s+Indices(?:\s+Limited)?)\s+(?:had\s+)?announced\b",
        re.IGNORECASE,
    )
    for match in pattern.finditer(text):
        window = text[match.start() : match.start() + 360]
        occurrences = _effective_occurrences(window)
        if occurrences:
            old_dates.add(occurrences[0][0])
    return old_dates


def _reschedule_trigger_new_dates(text: str) -> set[date]:
    triggers = (
        re.compile(r"\breschedul\w*\b", re.IGNORECASE),
        re.compile(
            r"\bdecided\s+to\s+(?:replace|reschedule|revise|change)\b",
            re.IGNORECASE,
        ),
    )
    new_dates: set[date] = set()
    seen_starts: set[int] = set()
    for pattern in triggers:
        for match in pattern.finditer(text):
            if match.start() in seen_starts:
                continue
            seen_starts.add(match.start())
            window = text[match.start() : match.start() + 420]
            occurrences = _effective_occurrences(window)
            if occurrences:
                new_dates.add(occurrences[0][0])
    return new_dates


def _validate_revision_plan(
    *,
    earlier: date,
    old_effective: date,
    new_effective: date,
    published: date,
) -> tuple[_RevisionPlan | None, str | None]:
    if (
        new_effective == old_effective
        or earlier >= published
        or published >= old_effective
        or published >= new_effective
        or earlier >= old_effective
    ):
        return None, "revision_effective_invalid"
    return _RevisionPlan(earlier, old_effective, new_effective), None


def _detect_revision(  # noqa: C901
    lines: list[str], published: date
) -> tuple[_RevisionPlan | None, str | None]:
    text = _flatten_lines(lines)
    reschedule_matches: list[tuple[date, date]] = []
    reschedule_patterns = (
        re.compile(
            rf"\beffective(?:\s+date)?(?:\s*(?:from|on))?\s+"
            rf"(?P<new>{_DATE_TOKEN_PATTERN})(?:\s*\([^)]*\))?\s+"
            rf"instead\s+of\s+(?P<old>{_DATE_TOKEN_PATTERN})",
            re.IGNORECASE,
        ),
        re.compile(
            rf"\beffective\b[^.]{{0,160}}?(?P<new>{_DATE_TOKEN_PATTERN})"
            rf"(?:\s*\([^)]*\))?\s+instead\s+of\s+"
            rf"(?P<old>{_DATE_TOKEN_PATTERN})",
            re.IGNORECASE,
        ),
    )
    for pattern in reschedule_patterns:
        for match in pattern.finditer(text):
            new_date = _parse_date_token(match.group("new"))
            old_date = _parse_date_token(match.group("old"))
            if new_date is not None and old_date is not None:
                reschedule_matches.append((new_date, old_date))
    if reschedule_matches:
        distinct_reschedules = set(reschedule_matches)
        if len(distinct_reschedules) != 1:
            return None, "ambiguous_revision"
        new_effective, old_effective = next(iter(distinct_reschedules))
        reference_dates, reference_error = _earlier_reference_dates(text)
        if reference_error is not None:
            return None, reference_error
        if not reference_dates:
            return None, None
        if len(reference_dates) != 1:
            return None, "ambiguous_revision"
        earlier = next(iter(reference_dates))
        return _validate_revision_plan(
            earlier=earlier,
            old_effective=old_effective,
            new_effective=new_effective,
            published=published,
        )
    old_dates = _earlier_announcement_old_dates(text)
    if not old_dates:
        return None, None
    new_dates = _reschedule_trigger_new_dates(text)
    if not new_dates:
        return None, None
    reference_dates, reference_error = _earlier_reference_dates(text)
    if reference_error is not None:
        return None, reference_error
    if not reference_dates:
        return None, None
    if len(reference_dates) != 1:
        return None, "ambiguous_revision"
    if len(old_dates) != 1:
        return None, "ambiguous_revision"
    if len(new_dates) != 1:
        return None, "ambiguous_revision"
    return _validate_revision_plan(
        earlier=next(iter(reference_dates)),
        old_effective=next(iter(old_dates)),
        new_effective=next(iter(new_dates)),
        published=published,
    )


def _parse_shared_year_dates(text: str) -> list[date] | None:
    pattern = re.compile(
        rf"(?P<month>{_MONTH_PATTERN})\.?\s+(?P<day>[0-9]{{1,2}})"
        r"(?:st|nd|rd|th)?(?:\s*,\s*(?P<year>[0-9]{4}))?",
        re.IGNORECASE,
    )
    matches = list(pattern.finditer(text))
    if not matches:
        return None
    leftover: list[str] = []
    cursor = 0
    for match in matches:
        leftover.append(text[cursor : match.start()])
        cursor = match.end()
    leftover.append(text[cursor:])
    if (
        re.fullmatch(
            r"[\s,;&]*(?:(?:and|respectively)[\s,;&]*)*",
            "".join(leftover),
            re.IGNORECASE,
        )
        is None
    ):
        return None
    explicit_years = [
        int(match.group("year")) for match in matches if match.group("year")
    ]
    if not explicit_years:
        return None
    if len(set(explicit_years)) > 1 and any(
        match.group("year") is None for match in matches
    ):
        return None
    default_year = explicit_years[-1]
    dates: list[date] = []
    for match in matches:
        year = int(match.group("year")) if match.group("year") else default_year
        parsed = _parse_date_token(
            f"{match.group('month')} {int(match.group('day'))}, {year}"
        )
        if parsed is None or parsed in dates:
            return None
        dates.append(parsed)
    return dates


_NULL_VOID_TRIGGER_RE = re.compile(
    r"\b(?:shall|will)\s+stand\s+null\s+and\s+void\b|"
    r"\bstands?\s+null\s+and\s+void\b",
    re.IGNORECASE,
)


def _detect_nullifications(  # noqa: C901
    lines: list[str], published: date
) -> tuple[_NullificationDirective, ...]:
    full_text = _flatten_lines(lines)
    if re.search(r"\bnull\s+and\s+void\b", full_text, re.IGNORECASE) is None:
        return ()
    triggers = list(_NULL_VOID_TRIGGER_RE.finditer(full_text))
    if not triggers:
        raise _ParseFailure("malformed_nullification")
    directives: list[_NullificationDirective] = []
    for trigger in triggers:
        window = full_text[max(0, trigger.start() - 700) : trigger.end()]
        starts = list(re.finditer(r"\breplacements?\b", window, re.IGNORECASE))
        if not starts:
            starts = list(re.finditer(r"\bchanges?\b", window, re.IGNORECASE))
        announced = [
            match
            for match in starts
            if re.search(
                r"\bannounced\b.{0,160}?\bdated\b",
                window[match.start() :],
                re.IGNORECASE,
            )
            is not None
        ]
        selected = announced or starts
        if not selected:
            raise _ParseFailure("malformed_nullification")
        body = window[selected[-1].start() :]
        without_parentheticals = re.sub(r"\([^)]*\)", " ", body)
        effective_matches = list(
            re.finditer(
                rf"\beffective\s+(?P<date>{_DATE_TOKEN_PATTERN})",
                without_parentheticals,
                re.IGNORECASE,
            )
        )
        if len(effective_matches) != 1:
            raise _ParseFailure("malformed_nullification")
        effective = _parse_date_token(effective_matches[0].group("date"))
        if effective is None:
            raise _ParseFailure("malformed_nullification")
        refs_match = re.search(
            r"\bdated\s+(?P<refs>.+?)\s*(?:shall|will)\s+stand\s+null\s+and\s+void\b",
            without_parentheticals,
            re.IGNORECASE,
        )
        if refs_match is None:
            raise _ParseFailure("malformed_nullification")
        reference_dates = _parse_shared_year_dates(refs_match.group("refs"))
        if not reference_dates or any(item >= published for item in reference_dates):
            raise _ParseFailure("malformed_nullification")
        source_line = 1
        for position, line in enumerate(lines):
            if re.search(r"\bnull\s+and\s+void\b", line, re.IGNORECASE):
                source_line = position + 1
                break
        directives.append(
            _NullificationDirective(
                effective=effective,
                reference_dates=tuple(sorted(set(reference_dates))),
                source_text_line=source_line,
            )
        )
    return tuple(directives)


def _is_revocation_table_header(line: str) -> bool:
    lowered = _normalize_space(line).casefold()
    return (
        "company name" in lowered
        and "symbol" in lowered
        and "index" in lowered
        and "remarks" not in lowered
        and "index name" not in lowered
    )


def _revocation_target_indexes(text: str) -> tuple[str, ...]:
    normalized = _normalize_space(text)
    targets: set[str] = set()
    for part in re.split(r",|\band\b", normalized, flags=re.IGNORECASE):
        token = _normalize_space(part).strip(" .:")
        token = re.sub(r"\s+index$", "", token, flags=re.IGNORECASE)
        target = _parse_exact_index_cell(token)
        if target is not None:
            targets.add(target)
    return tuple(sorted(targets))


def _parse_revocation_table(  # noqa: C901
    lines: list[str], header_index: int
) -> list[_RevocationEntry]:
    region: list[tuple[int, str]] = []
    position = header_index + 1
    while position < len(lines):
        raw = lines[position]
        stripped = raw.strip()
        if not stripped:
            if region:
                break
            position += 1
            continue
        if re.fullmatch(r"(?:Sr\.?\s*)?No\.?", stripped, re.IGNORECASE):
            position += 1
            continue
        if _is_revocation_table_header(raw):
            position += 1
            continue
        if _is_boilerplate(raw) or _is_repeated_standard_header(raw):
            position += 1
            continue
        if (
            _parse_index_heading(raw) is not None
            or _parse_generic_heading(raw) is not None
            or _is_table_stop_line(raw)
            or re.match(
                r"^(?:On\s+account|The\s+earlier|The\s+above|Accordingly\b|"
                r"Note:|Place:|Date:|\*)",
                stripped,
                re.IGNORECASE,
            )
        ):
            break
        region.append((position, raw))
        position += 1
    serial_lines = [
        (line_index, raw)
        for line_index, raw in region
        if re.match(r"^\s*\d{1,3}\s+", raw) is not None
    ]
    if not serial_lines:
        raise _ParseFailure("malformed_revocation_table")
    counts: Counter[int] = Counter()
    for _line_index, raw in serial_lines:
        for match in re.finditer(r"(?<!\S)([A-Z][A-Z0-9&-]{0,31})(?!\S)", raw):
            if match.start() >= 10:
                counts[match.start()] += 1
    if not counts:
        raise _ParseFailure("malformed_revocation_table")
    symbol_column = max(counts, key=lambda index: (counts[index], index))
    anchors: list[tuple[int, int, str, int]] = []
    for region_index, (line_index, raw) in enumerate(region):
        if len(raw) <= symbol_column:
            continue
        match = re.match(
            r"(?P<symbol>[A-Z][A-Z0-9&-]{0,31})(?=\s|$)", raw[symbol_column:]
        )
        if match is None:
            continue
        symbol = match.group("symbol")
        if _SYMBOL_RE.fullmatch(symbol) is None:
            continue
        anchors.append((region_index, line_index, symbol, symbol_column + match.end()))
    if not anchors:
        raise _ParseFailure("malformed_revocation_table")
    max_symbol_length = max(len(item[2]) for item in anchors)
    index_positions: list[int] = []
    for _region_index, line_index, _symbol, symbol_end in anchors:
        tail = lines[line_index][symbol_end:]
        match = re.search(r"\S", tail)
        if match is not None:
            index_positions.append(symbol_end + match.start())
    for _line_index, raw in region:
        start = symbol_column + max_symbol_length
        if len(raw) <= start:
            continue
        match = re.search(r"\S", raw[start:])
        if match is not None:
            index_positions.append(start + match.start())
    if not index_positions:
        raise _ParseFailure("malformed_revocation_table")
    index_column = min(index_positions)
    company_starts: list[int] = []
    for _line_index, raw in region:
        serial = re.match(r"^\s*\d{1,3}\s+", raw)
        if serial is not None:
            tail = raw[serial.end() :]
            match = re.search(r"\S", tail)
            if match is not None and serial.end() + match.start() < symbol_column:
                company_starts.append(serial.end() + match.start())
        else:
            match = re.search(r"\S", raw)
            if match is not None and match.start() < symbol_column:
                company_starts.append(match.start())
    company_column = min(company_starts) if company_starts else 0
    anchor_positions = [item[0] for item in anchors]
    grouped: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for region_index, (line_index, raw) in enumerate(region):
        nearest = min(
            anchor_positions,
            key=lambda value: (abs(region_index - value), value),
        )
        grouped[nearest].append((line_index, raw))
    entries: list[_RevocationEntry] = []
    for anchor_region, line_index, symbol, _symbol_end in anchors:
        company_pieces: list[str] = []
        index_pieces: list[str] = []
        for _group_line, raw in sorted(grouped[anchor_region]):
            if len(raw) > company_column:
                piece = raw[company_column:symbol_column].strip()
                if piece:
                    company_pieces.append(piece)
            if len(raw) > index_column:
                piece = raw[index_column:].strip()
                if piece:
                    index_pieces.append(piece)
        company = _clean_company_name(" ".join(company_pieces))
        if (
            not company
            or re.search(r"[A-Za-z]", company) is None
            or _ROW_SUFFIX_ONLY_RE.fullmatch(company) is not None
        ):
            raise _ParseFailure("malformed_revocation_table")
        entries.append(
            _RevocationEntry(
                company_name=company,
                symbol=symbol,
                target_indexes=_revocation_target_indexes(" ".join(index_pieces)),
                source_text_line=line_index + 1,
            )
        )
    if not entries:
        raise _ParseFailure("malformed_revocation_table")
    return entries


_REVOCATION_SENTENCE_RE = re.compile(
    r"\b(?P<kind>inclusion|exclusion)\s+of\s+following\s+securities\b"
    r".{0,500}?\bannounced\s+on\s+(?P<date>"
    + _DATE_TOKEN_PATTERN
    + r")\b.{0,120}?\bstands?\s+revoked\b",
    re.IGNORECASE,
)


def _detect_revocations(
    lines: list[str], published: date, release_dates: set[date]
) -> tuple[_RevocationDirective, ...]:
    full_text = _flatten_lines(lines)
    if re.search(r"\bstands?\s+revoked\b", full_text, re.IGNORECASE) is None:
        return ()
    directives: list[_RevocationDirective] = []
    for match in _REVOCATION_SENTENCE_RE.finditer(full_text):
        reference_date = _parse_date_token(match.group("date"))
        if reference_date is None or reference_date >= published:
            raise _ParseFailure("malformed_revocation")
        action = (
            "add"
            if match.group("kind").casefold().startswith("inclusion")
            else "remove"
        )
        trigger_line = 0
        for position, line in enumerate(lines):
            if re.search(r"\bstands?\s+revoked\b", line, re.IGNORECASE):
                trigger_line = position
                break
        header_index: int | None = None
        for position in range(trigger_line + 1, min(len(lines), trigger_line + 40)):
            if _is_revocation_table_header(lines[position]):
                header_index = position
                break
        if header_index is None:
            raise _ParseFailure("malformed_revocation_table")
        entries = _parse_revocation_table(lines, header_index)
        target_entries = tuple(entry for entry in entries if entry.target_indexes)
        effective = next(iter(release_dates)) if len(release_dates) == 1 else None
        directives.append(
            _RevocationDirective(
                reference_date=reference_date,
                effective=effective,
                action=action,
                entries=target_entries,
                source_text_line=trigger_line + 1,
            )
        )
    if not directives:
        raise _ParseFailure("malformed_revocation")
    return tuple(directives)


def _validate_parsed_rows(
    rows: list[ParsedRowDraft], published: date
) -> list[ParsedRowDraft]:
    seen: set[tuple[Any, ...]] = set()
    actions: dict[tuple[str, date, str], str] = {}
    result: list[ParsedRowDraft] = []
    for row in rows:
        if row.index not in INDEXES or row.state_change not in STATE_CHANGES:
            raise _ParseFailure("malformed_target_row")
        if row.source_text_line <= 0:
            raise _ParseFailure("malformed_target_row")
        if row.published >= row.effective and not row.state_change.startswith(
            "cancel_"
        ):
            raise _ParseFailure("effective_not_after_published")
        if row.symbol is not None and _SYMBOL_RE.fullmatch(row.symbol) is None:
            raise _ParseFailure("malformed_target_row")
        if not row.company_name or re.search(r"[A-Za-z]", row.company_name) is None:
            raise _ParseFailure("malformed_target_row")
        key = (
            row.index,
            row.published,
            row.effective,
            row.state_change,
            row.symbol,
            row.company_name,
            row.source,
            row.source_text_line,
        )
        if key in seen:
            continue
        seen.add(key)
        conflict_key = (
            row.index,
            row.effective,
            row.symbol or normalize_company_name(row.company_name),
        )
        prior = actions.get(conflict_key)
        if prior is not None and prior != row.state_change:
            raise _ParseFailure("conflicting_target_rows")
        actions[conflict_key] = row.state_change
        result.append(row)
    return result


def _parse_release_text_internal(  # noqa: C901
    text: str,
    *,
    published: date,
    source_url: str,
) -> tuple[
    ReleaseParseResult,
    tuple[_NullificationDirective, ...],
    tuple[_RevocationDirective, ...],
]:
    if not isinstance(text, str) or not isinstance(published, date):
        _fail("release parse input invalid")
    if not isinstance(source_url, str) or normalize_notice_url(source_url) is None:
        _fail("release source invalid")
    lines = _normalize_lines(text)
    headings = _headings(lines)
    preamble_end = headings[0][0] if headings else len(lines)
    preamble_dates = _extract_effective_dates_prefer_change(
        _flatten_lines(lines[:preamble_end])
    )
    global_dates = _extract_effective_dates_prefer_change(_flatten_lines(lines))
    release_dates = preamble_dates if preamble_dates else global_dates
    primary_dates = _primary_effective_dates(lines, 0, preamble_end)
    if not primary_dates:
        primary_dates = _primary_effective_dates(lines, 0, len(lines))
    revision, revision_error = _detect_revision(lines, published)
    try:
        rows: list[ParsedRowDraft] = []
        has_headings = bool(headings)
        for heading_number, (heading_index, target, _generic) in enumerate(headings):
            if target is None:
                continue
            section_end = (
                headings[heading_number + 1][0]
                if heading_number + 1 < len(headings)
                else len(lines)
            )
            section_text = _flatten_lines(lines[heading_index + 1 : section_end])
            section_dates = _extract_effective_dates_prefer_change(section_text)
            context_dates = _resolve_section_context_dates(
                lines=lines,
                headings=headings,
                heading_index=heading_index,
                section_end=section_end,
                target=target,
                section_dates=section_dates,
                preamble_dates=preamble_dates,
                release_dates=release_dates,
                primary_dates=primary_dates,
                revision=revision,
            )
            section_rows = _parse_standard_tables_range(
                lines,
                heading_index + 1,
                section_end,
                index=target,
                published=published,
                source_url=source_url,
                revision=revision,
                release_dates=release_dates,
                context_dates=context_dates,
            )
            if not section_rows:
                section_rows = _parse_target_prose_consequences(
                    lines,
                    heading_index + 1,
                    section_end,
                    index=target,
                    published=published,
                    source_url=source_url,
                    revision=revision,
                    release_dates=release_dates,
                    context_dates=context_dates,
                )
            rows.extend(section_rows)
        if not has_headings:
            rows.extend(
                _parse_prose_only_standard(
                    lines,
                    published=published,
                    source_url=source_url,
                    revision=revision,
                    release_dates=release_dates,
                )
            )
        rows.extend(
            _parse_index_list_tables(
                lines,
                headings,
                published=published,
                source_url=source_url,
            )
        )
        rows.extend(
            _parse_combined_tables(
                lines,
                headings,
                published=published,
                source_url=source_url,
                release_dates=release_dates,
                revision=revision,
            )
        )
        if revision_error is not None and rows:
            raise _ParseFailure(revision_error)
        if revision is not None and rows:
            base_rows = [row for row in rows if row.state_change in {"add", "remove"}]
            new_rows = [
                row for row in base_rows if row.effective == revision.new_effective
            ]
            old_rows = [
                row for row in base_rows if row.effective == revision.old_effective
            ]
            other_rows = [
                row
                for row in base_rows
                if row.effective not in {revision.old_effective, revision.new_effective}
            ]
            existing_cancels = [
                row
                for row in rows
                if row.state_change in {"cancel_add", "cancel_remove"}
            ]
            if new_rows and old_rows:
                raise _ParseFailure("revision_effective_mismatch")
            if new_rows:
                if old_rows or other_rows or existing_cancels:
                    raise _ParseFailure("revision_effective_mismatch")
                cancellations: list[ParsedRowDraft] = []
                for row in new_rows:
                    if row.state_change not in {"add", "remove"}:
                        raise _ParseFailure("revision_effective_mismatch")
                    cancellation_state = f"cancel_{row.state_change}"
                    cancellations.append(
                        ParsedRowDraft(
                            index=row.index,
                            published=published,
                            effective=revision.old_effective,
                            state_change=cancellation_state,
                            symbol=row.symbol,
                            company_name=row.company_name,
                            source=row.source,
                            source_text_line=row.source_text_line,
                        )
                    )
                rows.extend(cancellations)
        rows = _validate_parsed_rows(rows, published)
        nullifications = _detect_nullifications(lines, published)
        revocations = _detect_revocations(lines, published, release_dates)
        if not rows:
            return (
                ReleaseParseResult("non_target", (), ()),
                nullifications,
                revocations,
            )
        return (
            ReleaseParseResult("target", tuple(rows), ()),
            nullifications,
            revocations,
        )
    except _ParseFailure as error:
        return ReleaseParseResult("failed", (), (error.reason,)), (), ()


def parse_release_text(
    text: str,
    *,
    published: date,
    source_url: str,
) -> ReleaseParseResult:
    """Deterministically parse one officially dated release text.

    Releases with unresolved nullification/revocation dependencies fail closed
    when parsed in isolation; retained-corpus parsing resolves them against
    verified prior releases.
    """
    result, nullifications, revocations = _parse_release_text_internal(
        text, published=published, source_url=source_url
    )
    if nullifications or revocations:
        reasons: list[str] = []
        if nullifications:
            reasons.append(NULLIFICATION_DEPENDENCY_UNAVAILABLE)
        if revocations:
            reasons.append(REVOCATION_DEPENDENCY_UNAVAILABLE)
        return ReleaseParseResult("failed", (), tuple(reasons))
    return result


# ---------------------------------------------------------------------------
# Official roster lookup (read-only)
# ---------------------------------------------------------------------------


def normalize_company_name(name: str) -> str:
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


def _read_bounded_regular(path: Path, max_bytes: int, context: str) -> bytes:
    try:
        if path.is_symlink() or not path.is_file():
            _fail(f"{context} invalid")
        if path.stat().st_size > max_bytes:
            _fail(f"{context} too large")
        return path.read_bytes()
    except RecoveryError:
        raise
    except OSError:
        _fail(f"{context} unreadable")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _reject_nonfinite(value: str) -> Any:
    del value
    raise ValueError("nonfinite JSON constant")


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
    except (UnicodeDecodeError, ValueError):
        _fail(f"{context} invalid")
    if not isinstance(value, dict):
        _fail(f"{context} invalid")
    return value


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


def _parse_roster_pairs(  # noqa: C901
    body: bytes, *, index: str, context: str
) -> tuple[list[tuple[str, str]], int]:
    if index not in _ROSTER_BOUNDS:
        _fail(f"{context} roster index invalid")
    raw = body
    if len(raw) > MAX_ROSTER_BYTES:
        _fail(f"{context} roster too large")
    if raw[:2] == b"\x1f\x8b":
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as archive:
                raw = archive.read(MAX_ROSTER_BYTES + 1)
        except (OSError, EOFError, ValueError):
            _fail(f"{context} roster gzip invalid")
        if len(raw) > MAX_ROSTER_BYTES:
            _fail(f"{context} roster too large")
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
        if tuple(row) == _ROSTER_HEADER:
            header_index = position
            break
    if header_index is None:
        _fail(f"{context} roster CSV invalid")
    title_seen = False
    for row in rows[:header_index]:
        if blank(row):
            continue
        if len(row) != 1:
            _fail(f"{context} roster CSV invalid")
        title = row[0]
        if not title.isascii():
            _fail(f"{context} roster CSV invalid")
        match = _ROSTER_TITLE_RE.fullmatch(title.strip())
        if match is None:
            _fail(f"{context} roster CSV invalid")
        alias = match.group(1).strip().casefold()
        if alias not in _ROSTER_TITLE_ALIASES[index]:
            _fail(f"{context} roster CSV invalid")
        if title_seen:
            _fail(f"{context} roster CSV invalid")
        title_seen = True
    data = rows[header_index + 1 :]
    while data and blank(data[0]):
        data.pop(0)
    while data and blank(data[-1]):
        data.pop()
    if any(blank(row) for row in data):
        _fail(f"{context} roster CSV invalid")
    pairs: list[tuple[str, str]] = []
    symbols: set[str] = set()
    isins: set[str] = set()
    for row in data:
        if len(row) != 5:
            _fail(f"{context} roster row invalid")
        company, industry, symbol, series, isin = row
        if (
            not company.strip()
            or not industry.strip()
            or _ROSTER_SYMBOL_RE.fullmatch(symbol) is None
            or series not in {"EQ", "BE", "RR"}
            or _ISIN_RE.fullmatch(isin) is None
            or symbol in symbols
            or isin in isins
        ):
            _fail(f"{context} roster row invalid")
        symbols.add(symbol)
        isins.add(isin)
        pairs.append((company.strip(), symbol))
    low, high = _ROSTER_BOUNDS[index]
    if not low <= len(data) <= high:
        _fail(f"{context} roster row count invalid")
    return pairs, len(data)


class RosterLookup:
    """Read-only unique official roster name lookup constrained by date/index."""

    def __init__(self) -> None:
        self._entries: dict[str, dict[str, list[tuple[date, str]]]] = {
            index: defaultdict(list) for index in INDEXES
        }

    def add(self, index: str, capture_date: date, company: str, symbol: str) -> None:
        normalized = normalize_company_name(company)
        if normalized:
            self._entries[index][normalized].append((capture_date, symbol))

    def resolve(
        self, index: str, company: str, published: date
    ) -> tuple[str | None, bool]:
        normalized = normalize_company_name(company)
        if not normalized or index not in self._entries:
            return None, False
        matches = {
            symbol
            for capture_date, symbol in self._entries[index].get(normalized, [])
            if capture_date <= published
        }
        if not matches:
            return None, False
        if len(matches) == 1:
            return next(iter(matches)), False
        return None, True


def _load_v2_roster_captures(  # noqa: C901
    root: Path, lookup: RosterLookup
) -> None:
    base = root / "universe_snapshots" / "official-membership-captures-v2"
    if not base.exists():
        return
    if base.is_symlink() or not base.is_dir():
        _fail("roster capture directory invalid")
    try:
        entries = sorted(base.iterdir())
    except OSError:
        _fail("roster capture directory unreadable")
    for entry in entries:
        if entry.name not in INDEXES or entry.is_symlink() or not entry.is_dir():
            _fail("roster capture directory invalid")
    for index in INDEXES:
        directory = base / index
        if not directory.exists():
            continue
        if directory.is_symlink() or not directory.is_dir():
            _fail("roster capture directory invalid")
        try:
            files = sorted(directory.iterdir())
        except OSError:
            _fail("roster capture directory unreadable")
        receipt_paths: list[Path] = []
        raw_names: set[str] = set()
        for entry in files:
            if entry.is_symlink() or not entry.is_file():
                _fail("roster capture directory invalid")
            if _V2_RECEIPT_FILENAME_RE.fullmatch(entry.name):
                receipt_paths.append(entry)
            elif _V2_RAW_FILENAME_RE.fullmatch(entry.name):
                raw_names.add(entry.name)
            else:
                _fail("roster capture directory invalid")
        referenced: set[str] = set()
        for path in receipt_paths:
            raw = _read_bounded_regular(path, MAX_JSON_BYTES, "roster capture receipt")
            payload = _load_json_object(raw, "roster capture receipt")
            filename_match = _V2_RECEIPT_FILENAME_RE.fullmatch(path.name)
            if (
                set(payload) != CAPTURE_RECEIPT_KEYS
                or payload.get("schema") != CAPTURE_RECEIPT_SCHEMA
                or payload.get("index") != index
                or filename_match is None
            ):
                _fail("roster capture receipt invalid")
            captured = _parse_aware_datetime(
                payload.get("captured_at"), "roster capture"
            )
            stamp = captured.strftime("%Y%m%d%H%M%S")
            body_sha = payload.get("body_sha256")
            cdx = payload.get("cdx_sha1_base32")
            if (
                not isinstance(body_sha, str)
                or _HASH_RE.fullmatch(body_sha) is None
                or not isinstance(cdx, str)
                or _CDX_DIGEST_RE.fullmatch(cdx) is None
                or filename_match.group(1) != stamp
                or filename_match.group(2) != body_sha
            ):
                _fail("roster capture receipt invalid")
            original = payload.get("original")
            if not isinstance(original, str) or original not in _V2_ORIGINS[index]:
                _fail("roster capture source invalid")
            locator = original.split("://", 1)[1]
            expected_archived = f"https://web.archive.org/web/{stamp}id_/{locator}"
            if payload.get("archived_url") != expected_archived:
                _fail("roster capture archive URL invalid")
            memento_raw = payload.get("memento_datetime")
            if not isinstance(memento_raw, str):
                _fail("roster capture memento invalid")
            try:
                from email.utils import parsedate_to_datetime  # noqa: PLC0415

                memento = parsedate_to_datetime(memento_raw)
            except (TypeError, ValueError):
                _fail("roster capture memento invalid")
            if (
                memento is None
                or memento.utcoffset() is None
                or memento.astimezone(UTC) != captured
            ):
                _fail("roster capture memento mismatch")
            raw_name = payload.get("raw_filename")
            if (
                not isinstance(raw_name, str)
                or raw_name != f"{body_sha}.raw"
                or raw_name not in raw_names
            ):
                _fail("roster capture raw invalid")
            raw_path = directory / raw_name
            raw_bytes = _read_bounded_regular(
                raw_path, MAX_ROSTER_BYTES, "roster capture raw"
            )
            if hashlib.sha256(raw_bytes).hexdigest() != body_sha:
                _fail("roster capture digest mismatch")
            cdx_computed = base64.b32encode(
                hashlib.sha1(raw_bytes, usedforsecurity=False).digest()
            ).decode()
            if cdx_computed != cdx:
                _fail("roster capture CDX mismatch")
            pairs, row_count = _parse_roster_pairs(
                raw_bytes, index=index, context="roster capture"
            )
            official_count = payload.get("official_constituents")
            if type(official_count) is not int or official_count != row_count:
                _fail("roster capture constituent count invalid")
            referenced.add(raw_name)
            capture_date = captured.astimezone(IST).date()
            for company, symbol in pairs:
                lookup.add(index, capture_date, company, symbol)
        if raw_names != referenced:
            _fail("roster capture raw orphan")


def _load_archive_roster_captures(  # noqa: C901
    root: Path, lookup: RosterLookup
) -> None:
    directory = root / "universe_snapshots" / "official-nifty500-archive"
    if not directory.exists():
        return
    if directory.is_symlink() or not directory.is_dir():
        _fail("archive roster directory invalid")
    try:
        paths = sorted(directory.glob("2*.json"))
    except OSError:
        _fail("archive roster directory unreadable")
    for path in paths:
        if path.is_symlink() or not path.is_file():
            _fail("archive roster receipt invalid")
        raw_receipt = _read_bounded_regular(
            path, MAX_JSON_BYTES, "archive roster receipt"
        )
        payload = _load_json_object(raw_receipt, "archive roster receipt")
        required = {
            "original",
            "archived_url",
            "captured_at",
            "cdx_sha1_base32",
            "memento_datetime",
            "body_sha256",
            "official_constituents",
        }
        if not required <= set(payload) or set(payload) - (required | {"raw_filename"}):
            _fail("archive roster receipt invalid")
        body_sha = payload.get("body_sha256")
        cdx = payload.get("cdx_sha1_base32")
        filename_match = _ARCHIVE_FILENAME_RE.fullmatch(path.name)
        if (
            not isinstance(body_sha, str)
            or _HASH_RE.fullmatch(body_sha) is None
            or not isinstance(cdx, str)
            or _CDX_DIGEST_RE.fullmatch(cdx) is None
            or filename_match is None
        ):
            _fail("archive roster receipt invalid")
        captured = _parse_aware_datetime(payload.get("captured_at"), "archive roster")
        stamp = captured.strftime("%Y%m%d%H%M%S")
        if filename_match.group(1) != stamp or filename_match.group(2) != body_sha:
            _fail("archive roster receipt invalid")
        memento_raw = payload.get("memento_datetime")
        if not isinstance(memento_raw, str):
            _fail("archive roster receipt invalid")
        try:
            from email.utils import parsedate_to_datetime  # noqa: PLC0415

            memento = parsedate_to_datetime(memento_raw)
        except (TypeError, ValueError):
            _fail("archive roster receipt invalid")
        if (
            memento is None
            or memento.utcoffset() is None
            or memento.astimezone(UTC) != captured
        ):
            _fail("archive roster receipt invalid")
        original = payload.get("original")
        if not isinstance(original, str):
            _fail("archive roster source invalid")
        try:
            parsed_original = urlsplit(original)
        except ValueError:
            _fail("archive roster source invalid")
        locator = f"{parsed_original.netloc}{parsed_original.path}"
        if (
            parsed_original.scheme not in {"http", "https"}
            or locator not in _ARCHIVE_ORIGINALS
            or parsed_original.query
            or parsed_original.fragment
        ):
            _fail("archive roster source invalid")
        expected_prefix = f"https://web.archive.org/web/{stamp}id_/"
        archived_url = payload.get("archived_url")
        if not isinstance(archived_url, str) or archived_url not in {
            expected_prefix + locator,
            expected_prefix + original,
        }:
            _fail("archive roster archive URL invalid")
        raw_name = payload.get("raw_filename")
        valid_names = {
            f"{body_sha}.raw",
            f"{body_sha}.csv",
            f"{body_sha}.gz",
        }
        if raw_name is not None:
            if not isinstance(raw_name, str) or raw_name not in valid_names:
                _fail("archive roster raw invalid")
            candidates = [directory / raw_name]
        else:
            candidates = [directory / name for name in sorted(valid_names)]
        raw_path = next((path for path in candidates if path.exists()), None)
        if raw_path is None or raw_path.is_symlink() or not raw_path.is_file():
            _fail("archive roster raw missing")
        raw_bytes = _read_bounded_regular(
            raw_path, MAX_ROSTER_BYTES, "archive roster raw"
        )
        if hashlib.sha256(raw_bytes).hexdigest() != body_sha:
            _fail("archive roster digest mismatch")
        cdx_computed = base64.b32encode(
            hashlib.sha1(raw_bytes, usedforsecurity=False).digest()
        ).decode()
        if cdx_computed != cdx:
            _fail("archive roster CDX mismatch")
        pairs, row_count = _parse_roster_pairs(
            raw_bytes, index="nifty500", context="archive roster"
        )
        official_count = payload.get("official_constituents")
        if type(official_count) is not int or official_count != row_count:
            _fail("archive roster constituent count invalid")
        capture_date = captured.astimezone(IST).date()
        for company, symbol in pairs:
            lookup.add("nifty500", capture_date, company, symbol)


def load_official_roster_lookup(root: Path) -> RosterLookup:
    lookup = RosterLookup()
    _load_v2_roster_captures(root, lookup)
    _load_archive_roster_captures(root, lookup)
    return lookup


# ---------------------------------------------------------------------------
# Released PDF text extraction
# ---------------------------------------------------------------------------


def extract_pdf_text(path: Path) -> str | None:  # noqa: C901
    """Run installed ``pdftotext -layout`` with bounded timeout/output."""
    if not isinstance(path, Path) or path.is_symlink() or not path.is_file():
        return None
    executable = shutil.which("pdftotext")
    if executable is None:
        return None
    try:
        with tempfile.TemporaryFile() as output_file:
            process = subprocess.Popen(  # noqa: S603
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
            if size > MAX_TEXT_BYTES:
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


# ---------------------------------------------------------------------------
# Retained store validation, PDF fetch, receipt validation
# ---------------------------------------------------------------------------


def _check_directory_chain(root: Path, parts: tuple[str, ...], context: str) -> None:
    current = root
    for part in parts:
        current = current / part
        if not current.exists():
            return
        if current.is_symlink() or not current.is_dir():
            _fail(f"{context} directory invalid")


def _validate_receipt_path(
    payload: dict[str, Any], path: Path
) -> tuple[date, str, str, int, str]:
    if set(payload) != RECEIPT_KEYS or payload.get("schema") != RECEIPT_SCHEMA:
        _fail("notice release receipt invalid")
    published = _require_date(payload.get("published"), "notice release receipt")
    source_url = payload.get("source_url")
    if (
        not isinstance(source_url, str)
        or normalize_notice_url(source_url) != source_url
    ):
        _fail("notice release receipt invalid")
    body_sha = payload.get("body_sha256")
    byte_count = payload.get("byte_count")
    raw_filename = payload.get("raw_filename")
    if (
        not isinstance(body_sha, str)
        or _HASH_RE.fullmatch(body_sha) is None
        or type(byte_count) is not int
        or not 1 <= byte_count <= MAX_PDF_BYTES
        or raw_filename != f"{body_sha}.pdf"
    ):
        _fail("notice release receipt invalid")
    source_name = source_url.rsplit("/", 1)[-1]
    expected_name = f"{published.isoformat()}-{source_name.removesuffix('.pdf')}.json"
    if path.name != expected_name:
        _fail("notice release receipt invalid")
    return published, source_url, body_sha, byte_count, raw_filename


def _load_notice_store(  # noqa: C901
    root: Path,
) -> dict[tuple[date, str], _StoredRelease]:
    _check_directory_chain(root, ("universe_snapshots",), "notice store")
    base = root.joinpath(*STORE_PARTS)
    if not base.exists():
        return {}
    if base.is_symlink() or not base.is_dir():
        _fail("notice store directory invalid")
    try:
        root_entries = sorted(base.iterdir())
    except OSError:
        _fail("notice store directory unreadable")
    for entry in root_entries:
        if (
            entry.name not in {"raw", "receipts"}
            or entry.is_symlink()
            or not entry.is_dir()
        ):
            _fail("notice store directory invalid")
    raw_dir = base / "raw"
    receipts_dir = base / "receipts"
    raw_by_name: dict[str, tuple[str, int, Path]] = {}
    if raw_dir.exists():
        if raw_dir.is_symlink() or not raw_dir.is_dir():
            _fail("notice store directory invalid")
        try:
            raw_entries = sorted(raw_dir.iterdir())
        except OSError:
            _fail("notice store directory unreadable")
        for entry in raw_entries:
            if entry.is_symlink() or not entry.is_file():
                _fail("notice store raw invalid")
            if _RECEIPT_RAW_RE.fullmatch(entry.name) is None:
                _fail("notice store raw invalid")
            raw_bytes = _read_bounded_regular(entry, MAX_PDF_BYTES, "notice store raw")
            digest = hashlib.sha256(raw_bytes).hexdigest()
            if entry.name != f"{digest}.pdf" or not raw_bytes.startswith(b"%PDF-"):
                _fail("notice store raw invalid")
            raw_by_name[entry.name] = (digest, len(raw_bytes), entry)
    store: dict[tuple[date, str], _StoredRelease] = {}
    seen_urls: set[str] = set()
    referenced_raw: set[str] = set()
    if receipts_dir.exists():
        if receipts_dir.is_symlink() or not receipts_dir.is_dir():
            _fail("notice store directory invalid")
        try:
            receipt_entries = sorted(receipts_dir.iterdir())
        except OSError:
            _fail("notice store directory unreadable")
        for entry in receipt_entries:
            if entry.is_symlink() or not entry.is_file():
                _fail("notice release receipt invalid")
            if _RECEIPT_FILENAME_RE.fullmatch(entry.name) is None:
                _fail("notice release receipt invalid")
            raw_receipt = _read_bounded_regular(
                entry, MAX_RECEIPT_BYTES, "notice release receipt"
            )
            payload = _load_json_object(
                raw_receipt, "notice release receipt", max_bytes=MAX_RECEIPT_BYTES
            )
            published, source_url, body_sha, byte_count, raw_filename = (
                _validate_receipt_path(payload, entry)
            )
            if raw_filename not in raw_by_name:
                _fail("notice release raw missing")
            raw_digest, raw_size, raw_path = raw_by_name[raw_filename]
            if raw_digest != body_sha or raw_size != byte_count:
                _fail("notice release receipt raw mismatch")
            if source_url in seen_urls:
                _fail("notice release receipt conflict")
            seen_urls.add(source_url)
            key = (published, source_url)
            if key in store:
                _fail("notice release receipt conflict")
            referenced_raw.add(raw_filename)
            store[key] = _StoredRelease(
                published=published,
                source_url=source_url,
                body_sha256=body_sha,
                byte_count=byte_count,
                raw_filename=raw_filename,
                receipt_filename=entry.name,
                raw_path=raw_path,
                receipt_path=entry,
            )
    if set(raw_by_name) != referenced_raw:
        _fail("notice release raw orphan")
    return store


def _receipt_bytes(
    published: date, source_url: str, raw: bytes
) -> tuple[str, bytes, str, str]:
    body_sha = hashlib.sha256(raw).hexdigest()
    source_name = source_url.rsplit("/", 1)[-1]
    receipt = {
        "schema": RECEIPT_SCHEMA,
        "published": published.isoformat(),
        "source_url": source_url,
        "body_sha256": body_sha,
        "byte_count": len(raw),
        "raw_filename": f"{body_sha}.pdf",
    }
    receipt_bytes = (
        json.dumps(receipt, sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    ).encode("utf-8")
    return (
        body_sha,
        receipt_bytes,
        f"{body_sha}.pdf",
        f"{published.isoformat()}-{source_name.removesuffix('.pdf')}.json",
    )


def _validate_pdf_response(
    response: Any, entry: PressReleaseEntry
) -> _ValidatedRelease:
    if getattr(response, "status_code", None) != 200:
        raise _ClientFailure("http_status")
    request_url = getattr(response, "request_url", None)
    response_url = getattr(response, "response_url", None)
    if request_url != entry.source_url or response_url != entry.source_url:
        raise _ClientFailure("url_mismatch")
    raw = getattr(response, "body", None)
    if not isinstance(raw, (bytes, bytearray)):
        raise _ClientFailure("request_failed")
    payload = bytes(raw)
    if len(payload) > MAX_PDF_BYTES:
        raise _ClientFailure("body_too_large")
    if not payload.startswith(b"%PDF-"):
        raise _ClientFailure("invalid_pdf_signature")
    body_sha, receipt_bytes, raw_filename, receipt_filename = _receipt_bytes(
        entry.published, entry.source_url, payload
    )
    return _ValidatedRelease(
        published=entry.published,
        source_url=entry.source_url,
        body_sha256=body_sha,
        raw_bytes=payload,
        receipt_bytes=receipt_bytes,
        raw_filename=raw_filename,
        receipt_filename=receipt_filename,
    )


def _preflight_target(path: Path, payload: bytes) -> bool:
    if not path.exists():
        return True
    if path.is_symlink() or not path.is_file():
        _fail("conflicting notice store file")
    try:
        existing = path.read_bytes()
    except OSError:
        _fail("conflicting notice store file")
    if existing != payload:
        _fail("conflicting notice store file")
    return False


def _ensure_directory(root: Path, parts: tuple[str, ...]) -> list[Path]:
    created: list[Path] = []
    current = root
    for part in parts:
        current = current / part
        if current.exists():
            if current.is_symlink() or not current.is_dir():
                _fail("notice store directory invalid")
            continue
        try:
            current.mkdir()
        except OSError:
            _fail("notice store directory unwritable")
        created.append(current)
    return created


def _atomic_create(path: Path, payload: bytes) -> bool:  # noqa: C901
    if path.exists():
        if path.is_symlink() or not path.is_file():
            _fail("conflicting notice store file")
        try:
            if path.read_bytes() != payload:
                _fail("conflicting notice store file")
        except OSError:
            _fail("conflicting notice store file")
        return False
    temp_path: str | None = None
    try:
        descriptor, temp_path = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp_path, 0o644)
        try:
            os.link(temp_path, path)
        except FileExistsError:
            if path.is_symlink() or not path.is_file():
                _fail("conflicting notice store file")
            try:
                existing = path.read_bytes()
            except OSError:
                _fail("conflicting notice store file")
            if existing != payload:
                _fail("conflicting notice store file")
            return False
        return True
    except RecoveryError:
        raise
    except OSError:
        _fail("notice store file unwritable")
    finally:
        if temp_path is not None:
            with suppress(OSError):
                os.unlink(temp_path)
    return False


def _commit_releases(root: Path, pending: list[_ValidatedRelease]) -> int:  # noqa: C901
    if not pending:
        return 0
    _check_directory_chain(root, ("universe_snapshots",), "notice store")
    _check_directory_chain(root, STORE_PARTS, "notice store")
    planned: list[tuple[_ValidatedRelease, Path, bytes, Path, bytes, bool, bool]] = []
    for release in pending:
        raw_path = root.joinpath(*STORE_PARTS, "raw", release.raw_filename)
        receipt_path = root.joinpath(*STORE_PARTS, "receipts", release.receipt_filename)
        _preflight_target(raw_path, release.raw_bytes)
        _preflight_target(receipt_path, release.receipt_bytes)
        planned.append(
            (
                release,
                raw_path,
                release.raw_bytes,
                receipt_path,
                release.receipt_bytes,
                True,
                True,
            )
        )
    created_files: list[Path] = []
    created_dirs: list[Path] = []
    try:
        for (
            _release_item,
            raw_path,
            raw_payload,
            receipt_path,
            receipt_payload,
            _raw_needs,
            _receipt_needs,
        ) in planned:
            for part in ("raw", "receipts"):
                for directory in _ensure_directory(root, (*STORE_PARTS, part)):
                    if directory not in created_dirs:
                        created_dirs.append(directory)
            if _atomic_create(raw_path, raw_payload):
                created_files.append(raw_path)
            if _atomic_create(receipt_path, receipt_payload):
                created_files.append(receipt_path)
    except RecoveryError:
        for path in reversed(created_files):
            with suppress(OSError):
                os.unlink(path)
        for directory in reversed(created_dirs):
            with suppress(OSError):
                directory.rmdir()
        raise
    return len(pending)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(
        self,
        req: Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> Request | None:
        del req, fp, code, msg, headers, newurl
        return None


class _Client:
    """Approved transport wrapper with request budget and sanitized failures."""

    def __init__(
        self,
        transport: Any,
        *,
        max_requests: int,
        user_agent: str,
    ) -> None:
        if transport is None:
            from swing_trading_ai_assistant.market_data.http import (  # noqa: PLC0415
                UrllibHttpTransport,
            )

            transport = UrllibHttpTransport(
                timeout_seconds=REQUEST_TIMEOUT_SECONDS,
                max_body_bytes=MAX_HTML_BYTES,
                opener=build_opener(_NoRedirect()).open,
            )
        self._transport = transport
        self._max_requests = max_requests
        self._requests = 0
        self._user_agent = user_agent

    def get(self, url: str, accept: str) -> Any:
        if self._requests >= self._max_requests:
            raise _ClientFailure("request_budget_exhausted")
        self._requests += 1
        try:
            from swing_trading_ai_assistant.market_data.http import (  # noqa: PLC0415
                HttpResponseBodyTooLarge,
            )

            try:
                return self._transport.get(
                    url,
                    {"User-Agent": self._user_agent, "Accept": accept},
                )
            except HttpResponseBodyTooLarge:
                raise _ClientFailure("response_too_large") from None
        except _ClientFailure:
            raise
        except Exception:  # noqa: BLE001 - sanitized provider boundary
            raise _ClientFailure("request_failed") from None


# ---------------------------------------------------------------------------
# Output ledger validation/merge and CSV artifacts
# ---------------------------------------------------------------------------


def _validate_ledger_row(row: list[str], context: str) -> tuple[str, ...]:
    if len(row) != len(NOTICE_HEADER):
        _fail(f"{context} row invalid")
    index, published_raw, effective_raw, state_change, symbol, source, line = row
    published = _require_date(published_raw, context)
    effective = _require_date(effective_raw, context)
    if (
        index not in INDEXES
        or state_change not in STATE_CHANGES
        or (published >= effective and not state_change.startswith("cancel_"))
        or _SYMBOL_RE.fullmatch(symbol) is None
        or _NOTICE_SOURCE_RE.fullmatch(source) is None
        or (line != "" and re.fullmatch(r"[0-9]+", line) is None)
    ):
        _fail(f"{context} row invalid")
    return tuple(row)


def _load_existing_ledger(path: Path) -> tuple[bytes, list[tuple[str, ...]]]:
    raw = _read_bounded_regular(path, MAX_EXISTING_LEDGER_BYTES, "existing ledger")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        _fail("existing ledger invalid")
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error:
        _fail("existing ledger invalid")
    if not rows or rows[0] != NOTICE_HEADER:
        _fail("existing ledger header invalid")
    validated = [_validate_ledger_row(row, "existing ledger") for row in rows[1:]]
    return raw, validated


def _validate_pre2015_row(row: tuple[str, ...]) -> None:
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
    published = _require_date(published_raw, "pre-2015 extraction")
    effective = _require_date(effective_raw, "pre-2015 extraction")
    if (
        index not in INDEXES
        or state_change not in STATE_CHANGES
        or (published >= effective and not state_change.startswith("cancel_"))
        or _NOTICE_SOURCE_RE.fullmatch(source) is None
        or (line != "" and re.fullmatch(r"[0-9]+", line) is None)
        or not company
        or resolution not in RESOLUTIONS
    ):
        _fail("pre-2015 extraction row invalid")
    if resolution == "UNRESOLVED_SYMBOL":
        if symbol != "":
            _fail("pre-2015 extraction row invalid")
    elif _SYMBOL_RE.fullmatch(symbol) is None:
        _fail("pre-2015 extraction row invalid")


def _csv_bytes(header: list[str], rows: list[tuple[str, ...]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def _canonical_ledger_source(source: str) -> str:
    prefix = "https://niftyindices.com/"
    if source.startswith(prefix):
        return "https://www.niftyindices.com/" + source[len(prefix) :]
    return source


def _ledger_row_identity(row: tuple[str, ...]) -> tuple[str, ...]:
    return (row[0], row[1], row[2], row[3], row[4], _canonical_ledger_source(row[5]))


def _canonical_ledger_row(row: tuple[str, ...]) -> tuple[str, ...]:
    return (*row[:5], _canonical_ledger_source(row[5]), row[6])


def _ledger_choice_key(row: tuple[str, ...]) -> tuple[Any, ...]:
    line = row[6]
    return (
        0 if row[5].startswith("https://www.niftyindices.com/") else 1,
        int(line) if line.isdigit() else -1,
        row[5],
        row,
    )


def _combined_ledger_bytes(  # noqa: C901
    existing_rows: list[tuple[str, ...]],
    recovered_rows: list[tuple[str, ...]],
) -> bytes:
    combined_by_identity: dict[tuple[str, ...], tuple[str, ...]] = {}
    for row in existing_rows:
        validated = _validate_ledger_row(list(row), "combined ledger")
        identity = _ledger_row_identity(validated)
        prior = combined_by_identity.get(identity)
        if prior is not None and prior != validated:
            _fail("existing ledger duplicate conflict")
        combined_by_identity.setdefault(identity, validated)
    existing_identities = set(combined_by_identity)
    recovered_by_identity: dict[tuple[str, ...], tuple[str, ...]] = {}
    for row in recovered_rows:
        validated = _validate_ledger_row(list(row), "recovered ledger")
        identity = _ledger_row_identity(validated)
        if identity in existing_identities:
            # Preserve the existing row, including a non-www official host and
            # its original blank or stated source line.
            continue
        prior = recovered_by_identity.get(identity)
        if prior is None or _ledger_choice_key(validated) < _ledger_choice_key(prior):
            recovered_by_identity[identity] = validated
    combined_by_identity.update(recovered_by_identity)
    combined = list(combined_by_identity.values())
    # Conflict checks matching the existing ledger validation contract.
    same_day: dict[tuple[str, str, str, str], str] = {}
    revisions: dict[tuple[str, str, str, str, str], tuple[str, ...]] = {}
    effective_slots: dict[tuple[str, str, str, str, str], str] = {}
    ordered_by_key: dict[
        tuple[str, str, str, str], list[tuple[str, tuple[str, ...]]]
    ] = defaultdict(list)
    for row in combined:
        index, published, effective, state_change, symbol, source, line = row
        day_key = (index, symbol, effective, published)
        prior_state = same_day.get(day_key)
        if prior_state is not None and prior_state != state_change:
            _fail("combined ledger conflict")
        same_day[day_key] = state_change
        base_action = state_change.removeprefix("cancel_")
        revision_key = (index, symbol, effective, base_action, published)
        prior_row = revisions.get(revision_key)
        if prior_row is not None and _canonical_ledger_row(prior_row) != (
            _canonical_ledger_row(row)
        ):
            _fail("combined ledger conflict")
        revisions[revision_key] = row
        canonical_source = _canonical_ledger_source(source)
        effective_key = (index, symbol, state_change, published, canonical_source)
        prior_effective = effective_slots.get(effective_key)
        if prior_effective is not None and prior_effective != effective:
            _fail("combined ledger conflict")
        effective_slots[effective_key] = effective
        ordered_by_key[(index, symbol, effective, base_action)].append((published, row))
    for items in ordered_by_key.values():
        ordered = [row for _published, row in sorted(items)]
        for action in ordered:
            if not action[3].startswith("cancel_"):
                continue
            if not any(
                not other[3].startswith("cancel_") and other[1] < action[1]
                for other in ordered
            ):
                _fail("combined ledger cancellation conflict")

    def sort_key(row: tuple[str, ...]) -> tuple[Any, ...]:
        line = row[6]
        return (
            row[1],
            row[0],
            row[2],
            row[3],
            row[4],
            row[5],
            int(line) if line.isdigit() else -1,
        )

    sorted_rows = sorted(combined, key=sort_key)
    return _csv_bytes(NOTICE_HEADER, sorted_rows)


def _pre2015_sort_key(row: tuple[str, ...]) -> tuple[Any, ...]:
    line = row[7]
    return (
        row[1],
        row[0],
        row[2],
        row[3],
        row[4],
        row[5],
        row[6],
        int(line) if line.isdigit() else -1,
        row[8],
    )


# ---------------------------------------------------------------------------
# CLI invocation, recovery flow, summary
# ---------------------------------------------------------------------------


def _validate_invocation(  # noqa: C901
    args: argparse.Namespace,
) -> tuple[
    Path,
    date,
    date,
    date,
    int,
    str,
    Path,
    Path,
    Path | None,
    Path | None,
]:
    data_root = Path(args.data_root)
    if data_root.is_symlink() or not data_root.is_dir():
        _fail("data root unavailable")
    root = data_root.resolve()
    as_of = _require_date(args.as_of, "as-of")
    from_text = args.from_date if args.from_date is not None else "2010-01-01"
    from_date = _require_date(from_text, "from")
    to_text = args.to_date if args.to_date is not None else as_of.isoformat()
    to_date = _require_date(to_text, "to")
    if from_date > to_date or to_date > as_of or from_date > as_of:
        _fail("date selection invalid")
    max_downloads = args.max_downloads
    if (
        type(max_downloads) is not int
        or max_downloads <= 0
        or max_downloads > MAX_DOWNLOAD_BATCH
    ):
        _fail("max downloads invalid")
    user_agent = args.user_agent
    if user_agent is None:
        try:
            from swing_trading_ai_assistant.market_data.http import (  # noqa: PLC0415
                DEFAULT_USER_AGENT as approved_default_user_agent,
            )

            user_agent = approved_default_user_agent
        except Exception:  # noqa: BLE001 - fallback constant is sanitized
            user_agent = DEFAULT_USER_AGENT
    if (
        not isinstance(user_agent, str)
        or not user_agent
        or len(user_agent) > 200
        or user_agent != user_agent.strip()
        or any(ord(character) < 32 or ord(character) > 126 for character in user_agent)
    ):
        _fail("user agent invalid")
    candidate_existing = Path(
        args.existing_ledger
        if args.existing_ledger is not None
        else DEFAULT_EXISTING_LEDGER
    )
    if candidate_existing.is_symlink() or not candidate_existing.is_file():
        _fail("existing ledger unavailable")
    existing_resolved = candidate_existing.resolve()
    if existing_resolved == root or existing_resolved.is_relative_to(root):
        _fail("input path not permitted")
    existing_path = existing_resolved
    output_json = Path(args.output_json)
    output_ledger = Path(args.output_ledger) if args.output_ledger is not None else None
    output_pre2015 = (
        Path(args.output_pre2015) if args.output_pre2015 is not None else None
    )
    resolved_outputs: dict[str, Path] = {}
    for label, candidate in (
        ("json", output_json),
        ("ledger", output_ledger),
        ("pre2015", output_pre2015),
    ):
        if candidate is None:
            continue
        if candidate.is_symlink():
            _fail("output path invalid")
        if candidate.exists() and not candidate.is_file():
            _fail("output path invalid")
        resolved = candidate.resolve(strict=False)
        if resolved == root or resolved.is_relative_to(root):
            _fail("output path not permitted")
        if resolved == existing_path:
            _fail("output path overwrites input")
        if candidate.exists():
            try:
                if candidate.samefile(existing_path):
                    _fail("output path overwrites input")
            except OSError:
                _fail("output path invalid")
        for prior_label, prior_path in resolved_outputs.items():
            if resolved == prior_path:
                del prior_label
                _fail("output paths conflict")
            if candidate.exists() and prior_path.exists():
                try:
                    if candidate.samefile(prior_path):
                        _fail("output paths conflict")
                except OSError:
                    _fail("output path invalid")
        resolved_outputs[label] = resolved
    return (
        root,
        as_of,
        from_date,
        to_date,
        max_downloads,
        user_agent,
        existing_path,
        output_json,
        output_ledger,
        output_pre2015,
    )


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
    except RecoveryError:
        raise
    except OSError:
        _fail("output path unwritable")
    finally:
        if temp_path is not None:
            with suppress(OSError):
                os.unlink(temp_path)


def _selection_digest(entries: tuple[PressReleaseEntry, ...]) -> str:
    payload = [
        {
            "published": entry.published.isoformat(),
            "source_url": entry.source_url,
            "title": entry.title,
        }
        for entry in entries
    ]
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _resolve_release_dependencies(  # noqa: C901
    parsed_releases: list[
        tuple[
            _StoredRelease,
            ReleaseParseResult,
            tuple[_NullificationDirective, ...],
            tuple[_RevocationDirective, ...],
        ]
    ],
    outcomes_by_date: dict[date, list[str]],
) -> list[tuple[_StoredRelease, list[ParsedRowDraft], set[str]]]:
    resolved_by_date: dict[date, list[tuple[_StoredRelease, list[ParsedRowDraft]]]] = (
        defaultdict(list)
    )
    finalized: list[tuple[_StoredRelease, list[ParsedRowDraft], set[str]]] = []
    for release, result, nullifications, revocations in sorted(
        parsed_releases,
        key=lambda item: (item[0].published, item[0].source_url),
    ):
        rows = list(result.rows)
        failures: set[str] = set()
        for directive in nullifications:
            base_rows: list[ParsedRowDraft] = []
            for reference_date in directive.reference_dates:
                statuses = outcomes_by_date.get(reference_date, [])
                if (
                    not statuses
                    or any(status != "parsed" for status in statuses)
                    or reference_date >= release.published
                ):
                    failures.add(NULLIFICATION_DEPENDENCY_UNAVAILABLE)
                    continue
                for _base_release, base_release_rows in resolved_by_date.get(
                    reference_date, []
                ):
                    for row in base_release_rows:
                        if row.effective != directive.effective:
                            continue
                        if row.state_change not in {"add", "remove"}:
                            continue
                        if row.symbol is None:
                            failures.add(NULLIFICATION_DEPENDENCY_UNAVAILABLE)
                            continue
                        base_rows.append(row)
            keyed: dict[tuple[str, str, date, str], ParsedRowDraft] = {}
            for row in base_rows:
                if row.symbol is None:
                    continue
                key = (row.index, row.symbol, row.effective, row.state_change)
                prior = keyed.get(key)
                if prior is None or (
                    row.published,
                    row.source,
                    row.source_text_line,
                    row.company_name,
                ) > (
                    prior.published,
                    prior.source,
                    prior.source_text_line,
                    prior.company_name,
                ):
                    keyed[key] = row
            for key in sorted(keyed):
                base = keyed[key]
                if base.symbol is None:
                    continue
                rows.append(
                    ParsedRowDraft(
                        index=base.index,
                        published=release.published,
                        effective=base.effective,
                        state_change=f"cancel_{base.state_change}",
                        symbol=base.symbol,
                        company_name=base.company_name,
                        source=release.source_url,
                        source_text_line=directive.source_text_line,
                    )
                )
        for directive in revocations:
            reference_date = directive.reference_date
            statuses = outcomes_by_date.get(reference_date, [])
            if (
                not statuses
                or any(status != "parsed" for status in statuses)
                or reference_date >= release.published
            ):
                failures.add(REVOCATION_DEPENDENCY_UNAVAILABLE)
                continue
            base_release_rows = [
                row
                for _base_release, release_rows in resolved_by_date.get(
                    reference_date, []
                )
                for row in release_rows
            ]
            for entry in directive.entries:
                for target_index in entry.target_indexes:
                    matches = [
                        row
                        for row in base_release_rows
                        if row.index == target_index
                        and row.symbol == entry.symbol
                        and row.state_change == directive.action
                        and row.published < release.published
                    ]
                    if not matches:
                        failures.add(REVOCATION_DEPENDENCY_UNAVAILABLE)
                        continue
                    by_effective: dict[date, list[ParsedRowDraft]] = defaultdict(list)
                    for row in matches:
                        by_effective[row.effective].append(row)
                    for effective in sorted(by_effective):
                        candidates = sorted(
                            by_effective[effective],
                            key=lambda row: (
                                row.published,
                                row.source,
                                row.source_text_line,
                                row.company_name,
                            ),
                        )
                        base = candidates[-1]
                        rows.append(
                            ParsedRowDraft(
                                index=target_index,
                                published=release.published,
                                effective=effective,
                                state_change=f"cancel_{directive.action}",
                                symbol=entry.symbol,
                                company_name=base.company_name,
                                source=release.source_url,
                                source_text_line=entry.source_text_line,
                            )
                        )
        try:
            rows = _validate_parsed_rows(rows, release.published)
        except _ParseFailure as error:
            failures.add(error.reason)
            rows = []
        finalized.append((release, rows, failures))
        resolved_by_date[release.published].append((release, rows))
    return finalized


def _parse_retained_releases(  # noqa: C901
    root: Path,
    store: dict[tuple[date, str], _StoredRelease],
    *,
    from_date: date,
    to_date: date,
    as_of: date,
    text_extractor: Any,
) -> tuple[_ParseState, list[tuple[str, ...]], list[ResolvedNoticeRow]]:
    state = _ParseState()
    selected_retained = sorted(
        (
            release
            for release in store.values()
            if from_date <= release.published <= to_date and release.published <= as_of
        ),
        key=lambda release: (release.published, release.source_url),
    )
    parsed_releases: list[
        tuple[
            _StoredRelease,
            ReleaseParseResult,
            tuple[_NullificationDirective, ...],
            tuple[_RevocationDirective, ...],
        ]
    ] = []
    outcomes_by_date: dict[date, list[str]] = defaultdict(list)
    for release in selected_retained:
        state.retained_release_keys.add((release.published, release.source_url))
        raw_bytes = _read_bounded_regular(
            release.raw_path, MAX_PDF_BYTES, "notice release raw"
        )
        if (
            hashlib.sha256(raw_bytes).hexdigest() != release.body_sha256
            or len(raw_bytes) != release.byte_count
            or not raw_bytes.startswith(b"%PDF-")
        ):
            _fail("notice store raw invalid")
        try:
            if text_extractor is None:
                extracted = extract_pdf_text(release.raw_path)
            else:
                extracted = text_extractor(release.raw_path)
        except Exception:  # noqa: BLE001 - injected extractor failure is sanitized
            extracted = None
        if not isinstance(extracted, str) or not extracted.strip():
            state.text_unavailable[release.published.year] += 1
            state.failed_release_keys.add((release.published, release.source_url))
            outcomes_by_date[release.published].append("text_unavailable")
            continue
        result, nullifications, revocations = _parse_release_text_internal(
            extracted,
            published=release.published,
            source_url=release.source_url,
        )
        if result.status == "failed":
            state.parse_failures[release.published.year].update(result.failures)
            state.failed_release_keys.add((release.published, release.source_url))
            outcomes_by_date[release.published].append("failed")
            continue
        outcomes_by_date[release.published].append("parsed")
        parsed_releases.append((release, result, nullifications, revocations))

    finalized_releases = _resolve_release_dependencies(
        parsed_releases, outcomes_by_date
    )
    for release, rows, dependency_failures in finalized_releases:
        if dependency_failures:
            for reason in sorted(dependency_failures):
                state.parse_failures[release.published.year][reason] += 1
            state.failed_release_keys.add((release.published, release.source_url))
        if rows:
            year_text = str(release.published.year)
            year_entry = state.target_releases.setdefault(
                year_text, {"nifty200": 0, "nifty500": 0}
            )
            for index in INDEXES:
                if any(row.index == index for row in rows):
                    year_entry[index] += 1

    notice_symbols: dict[tuple[str, date], set[str]] = defaultdict(set)
    for _release, rows, _failures in finalized_releases:
        if not rows:
            continue
        for row in rows:
            if row.symbol is not None:
                notice_symbols[
                    (normalize_company_name(row.company_name), row.effective)
                ].add(row.symbol)

    roster_lookup = load_official_roster_lookup(root)
    for release, rows, _failures in finalized_releases:
        if not rows:
            continue
        resolved_for_release: list[ResolvedNoticeRow] = []
        for row in rows:
            resolution = "STATED"
            symbol = row.symbol
            if symbol is None:
                normalized = normalize_company_name(row.company_name)
                roster_symbol, ambiguous = roster_lookup.resolve(
                    row.index, row.company_name, row.published
                )
                if roster_symbol is not None:
                    symbol = roster_symbol
                    resolution = "ROSTER_UNIQUE"
                elif ambiguous:
                    symbol = None
                    resolution = "UNRESOLVED_SYMBOL"
                else:
                    candidates = notice_symbols.get((normalized, row.effective), set())
                    if len(candidates) == 1:
                        symbol = next(iter(candidates))
                        resolution = "NOTICE_UNIQUE"
                    else:
                        symbol = None
                        resolution = "UNRESOLVED_SYMBOL"
            if symbol is None or _SYMBOL_RE.fullmatch(symbol) is None:
                resolved = ResolvedNoticeRow(
                    index=row.index,
                    published=row.published,
                    effective=row.effective,
                    state_change=row.state_change,
                    symbol="",
                    company_name=row.company_name,
                    source=row.source,
                    source_text_line=row.source_text_line,
                    resolution="UNRESOLVED_SYMBOL",
                )
            else:
                resolved = ResolvedNoticeRow(
                    index=row.index,
                    published=row.published,
                    effective=row.effective,
                    state_change=row.state_change,
                    symbol=symbol,
                    company_name=row.company_name,
                    source=row.source,
                    source_text_line=row.source_text_line,
                    resolution=resolution,
                )
            resolved_for_release.append(resolved)
        unresolved = [
            row for row in resolved_for_release if row.resolution == "UNRESOLVED_SYMBOL"
        ]
        state.resolved_rows.extend(resolved_for_release)
        if release.published >= WINDOW_2015_START and unresolved:
            state.symbol_failures[release.published.year] += 1
            state.failed_release_keys.add((release.published, release.source_url))
            continue
        state.artifact_rows.extend(resolved_for_release)
    pre2015_tuples = sorted(
        (
            (
                row.index,
                row.published.isoformat(),
                row.effective.isoformat(),
                row.state_change,
                row.symbol,
                row.company_name,
                row.source,
                str(row.source_text_line),
                row.resolution,
            )
            for row in state.artifact_rows
            if PRE2015_START <= row.published <= PRE2015_END
        ),
        key=_pre2015_sort_key,
    )
    ledger_rows = [
        row for row in state.artifact_rows if row.published >= WINDOW_2015_START
    ]
    return state, pre2015_tuples, ledger_rows


def _build_summary(
    *,
    as_of: date,
    from_date: date,
    to_date: date,
    max_downloads: int,
    discovery: DiscoveryResult,
    page_sha256: str,
    selected_entries: tuple[PressReleaseEntry, ...],
    stats: _FetchStats,
    state: _ParseState,
    existing_ledger_sha256: str | None,
    ledger_sha256: str | None,
    pre2015_sha256: str | None,
) -> dict[str, Any]:
    failed_by_reason = {
        reason: int(stats.failed[reason]) for reason in sorted(stats.failed)
    }
    target_releases = {
        year: {
            "nifty200": int(counts.get("nifty200", 0)),
            "nifty500": int(counts.get("nifty500", 0)),
        }
        for year, counts in sorted(state.target_releases.items())
    }
    by_index: Counter[str] = Counter()
    by_state: Counter[str] = Counter()
    by_year: Counter[str] = Counter()
    by_resolution: Counter[str] = Counter()
    unresolved_by_year: Counter[str] = Counter()
    for row in state.resolved_rows:
        by_index[row.index] += 1
        by_state[row.state_change] += 1
        by_year[str(row.published.year)] += 1
        by_resolution[row.resolution] += 1
        if row.resolution == "UNRESOLVED_SYMBOL":
            unresolved_by_year[str(row.published.year)] += 1
    resolved_count = sum(
        count
        for resolution, count in by_resolution.items()
        if resolution in RESOLVED_RESOLUTIONS
    )
    unresolved_count = int(by_resolution["UNRESOLVED_SYMBOL"])
    parse_failures_by_year: dict[str, dict[str, int]] = {
        str(year): {reason: int(count) for reason, count in sorted(reasons.items())}
        for year, reasons in sorted(state.parse_failures.items())
    }
    summary: dict[str, Any] = {
        "schema": SCHEMA,
        "schema_version": SUMMARY_VERSION,
        "inputs": {
            "discovery_page_sha256": page_sha256,
            "selection_sha256": _selection_digest(selected_entries),
            "existing_ledger_sha256": existing_ledger_sha256,
        },
        "selection": {
            "from_date": from_date.isoformat(),
            "to_date": to_date.isoformat(),
            "as_of": as_of.isoformat(),
            "max_downloads": max_downloads,
        },
        "selected": stats.selected,
        "already_retained": stats.already_retained,
        "retained": stats.already_retained + stats.fetched,
        "fetched": stats.fetched,
        "remaining": stats.remaining,
        "unretained": stats.selected - stats.already_retained - stats.fetched,
        "failed_total": sum(failed_by_reason.values()),
        "failed_by_reason": failed_by_reason,
        "discovery": {
            "entries": len(discovery.entries),
            "skipped_non_pdf_links": discovery.skipped_non_pdf_links,
            "skipped_invalid_links": discovery.skipped_invalid_links,
            "duplicates_collapsed": discovery.duplicates_collapsed,
            "conflicting_entries_rejected": discovery.conflicting_entries_rejected,
        },
        "target_releases_by_year_index": target_releases,
        "change_rows": {
            "parsed_total": sum(by_index.values()),
            "by_index": {index: int(by_index[index]) for index in INDEXES},
            "by_state_change": {
                state_change: int(by_state[state_change])
                for state_change in STATE_CHANGES
            },
            "by_year": {year: int(by_year[year]) for year in sorted(by_year)},
        },
        "symbol_resolution": {
            "resolved": resolved_count,
            "unresolved": unresolved_count,
            "by_resolution": {
                resolution: int(by_resolution[resolution])
                for resolution in sorted(RESOLUTIONS)
            },
            "unresolved_by_year": {
                year: int(unresolved_by_year[year])
                for year in sorted(unresolved_by_year)
            },
        },
        "failures": {
            "download_failures_by_year": {
                str(year): int(stats.failed_by_year[year])
                for year in sorted(stats.failed_by_year)
            },
            "text_unavailable_by_year": {
                str(year): int(state.text_unavailable[year])
                for year in sorted(state.text_unavailable)
            },
            "parse_failures_by_year": parse_failures_by_year,
            "symbol_resolution_failures_by_year": {
                str(year): int(state.symbol_failures[year])
                for year in sorted(state.symbol_failures)
            },
        },
        "artifacts": {
            "ledger_sha256": ledger_sha256,
            "pre2015_sha256": pre2015_sha256,
        },
        "pre2015_proof_complete": False,
        "2015_plus_complete": False,
    }
    selected_pre = [
        entry for entry in selected_entries if entry.published <= PRE2015_END
    ]
    selected_2015 = [
        entry for entry in selected_entries if entry.published >= WINDOW_2015_START
    ]
    retained_keys = set(state.retained_release_keys)
    failed_keys = set(state.failed_release_keys)
    failure_years = {int(year) for year in state.text_unavailable}
    failure_years.update(int(year) for year in state.parse_failures)
    failure_years.update(int(year) for year in state.symbol_failures)

    def window_complete(
        entries: list[PressReleaseEntry], low_year: int, high_year: int
    ) -> bool:
        if any(
            (entry.published, entry.source_url) not in retained_keys
            for entry in entries
        ):
            return False
        if any((entry.published, entry.source_url) in failed_keys for entry in entries):
            return False
        return not any(low_year <= year <= high_year for year in failure_years)

    pre_coverage = (
        as_of >= PRE2015_START
        and from_date <= PRE2015_START
        and to_date >= min(PRE2015_END, as_of)
    )
    pre_unresolved = any(
        row.published <= PRE2015_END and row.resolution == "UNRESOLVED_SYMBOL"
        for row in state.resolved_rows
    )
    summary["pre2015_proof_complete"] = bool(
        pre_coverage
        and window_complete(selected_pre, 1900, 2014)
        and not pre_unresolved
    )
    coverage_2015 = (
        as_of >= WINDOW_2015_START
        and from_date <= WINDOW_2015_START
        and to_date == as_of
    )
    summary["2015_plus_complete"] = bool(
        coverage_2015 and window_complete(selected_2015, 2015, 9999)
    )
    return summary


def _run_recover(  # noqa: C901
    args: argparse.Namespace,
    *,
    transport: Any,
    text_extractor: Any,
) -> int:
    (
        root,
        as_of,
        from_date,
        to_date,
        max_downloads,
        user_agent,
        existing_path,
        output_json,
        output_ledger,
        output_pre2015,
    ) = _validate_invocation(args)
    existing_bytes: bytes | None = None
    existing_rows: list[tuple[str, ...]] = []
    if output_ledger is not None:
        existing_bytes, existing_rows = _load_existing_ledger(existing_path)
    store = _load_notice_store(root)
    client = _Client(
        transport,
        max_requests=1 + max_downloads,
        user_agent=user_agent,
    )
    try:
        discovery_response = client.get(DISCOVERY_URL, "text/html")
    except _ClientFailure:
        _fail("discovery request failed")
    if getattr(discovery_response, "status_code", None) != 200:
        _fail("discovery request failed")
    if (
        getattr(discovery_response, "request_url", None) != DISCOVERY_URL
        or getattr(discovery_response, "response_url", None) != DISCOVERY_URL
    ):
        _fail("discovery request failed")
    page_body = getattr(discovery_response, "body", None)
    if not isinstance(page_body, (bytes, bytearray)):
        _fail("discovery request failed")
    page_bytes = bytes(page_body)
    if len(page_bytes) > MAX_HTML_BYTES:
        _fail("discovery request failed")
    page_sha256 = hashlib.sha256(page_bytes).hexdigest()
    discovery = parse_discovery_html(page_bytes)
    selected_entries = select_entries(
        discovery.entries,
        from_date=from_date,
        to_date=to_date,
        as_of=as_of,
    )
    stats = _FetchStats(selected=len(selected_entries))
    retained_keys = set(store)
    missing: list[PressReleaseEntry] = []
    for entry in selected_entries:
        key = (entry.published, entry.source_url)
        if key in retained_keys:
            stats.already_retained += 1
        else:
            missing.append(entry)
    attempted = 0
    pending: list[_ValidatedRelease] = []
    for entry in missing:
        if attempted >= max_downloads:
            break
        attempted += 1
        try:
            response = client.get(entry.source_url, "application/pdf")
        except _ClientFailure as error:
            stats.failed[error.code] += 1
            stats.failed_by_year[entry.published.year] += 1
            continue
        try:
            pending.append(_validate_pdf_response(response, entry))
        except _ClientFailure as error:
            stats.failed[error.code] += 1
            stats.failed_by_year[entry.published.year] += 1
    stats.fetched = _commit_releases(root, pending)
    stats.remaining = len(missing) - attempted
    store = _load_notice_store(root)

    state, pre2015_tuples, ledger_rows_resolved = _parse_retained_releases(
        root,
        store,
        from_date=from_date,
        to_date=to_date,
        as_of=as_of,
        text_extractor=text_extractor,
    )
    for entry in selected_entries:
        key = (entry.published, entry.source_url)
        if key in store:
            state.retained_release_keys.add(key)
    pre2015_bytes = _csv_bytes(PRE2015_HEADER, pre2015_tuples)
    for row_tuple in pre2015_tuples:
        _validate_pre2015_row(row_tuple)
    ledger_bytes: bytes | None = None
    if output_ledger is not None:
        recovered_tuples = sorted(
            (
                (
                    row.index,
                    row.published.isoformat(),
                    row.effective.isoformat(),
                    row.state_change,
                    row.symbol,
                    row.source,
                    str(row.source_text_line),
                )
                for row in ledger_rows_resolved
            ),
            key=lambda row: (
                row[1],
                row[0],
                row[2],
                row[3],
                row[4],
                row[5],
                int(row[6]) if row[6].isdigit() else -1,
            ),
        )
        ledger_bytes = _combined_ledger_bytes(existing_rows, recovered_tuples)
    existing_ledger_sha256 = (
        hashlib.sha256(existing_bytes).hexdigest()
        if existing_bytes is not None
        else None
    )
    summary = _build_summary(
        as_of=as_of,
        from_date=from_date,
        to_date=to_date,
        max_downloads=max_downloads,
        discovery=discovery,
        page_sha256=page_sha256,
        selected_entries=selected_entries,
        stats=stats,
        state=state,
        existing_ledger_sha256=existing_ledger_sha256,
        ledger_sha256=(
            hashlib.sha256(ledger_bytes).hexdigest()
            if ledger_bytes is not None
            else None
        ),
        pre2015_sha256=(
            hashlib.sha256(pre2015_bytes).hexdigest()
            if output_pre2015 is not None
            else None
        ),
    )
    summary_bytes = (
        json.dumps(summary, sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    ).encode("utf-8")
    if output_ledger is not None and ledger_bytes is not None:
        _atomic_write_output(output_ledger, ledger_bytes)
    if output_pre2015 is not None:
        _atomic_write_output(output_pre2015, pre2015_bytes)
    _atomic_write_output(output_json, summary_bytes)
    stdout_payload = (
        json.dumps(summary, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    )
    sys.stdout.write(stdout_payload)
    return 0


def main(
    argv: list[str] | None = None,
    *,
    transport: Any = None,
    text_extractor: Any = None,
) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    try:
        if not raw or raw[0] != "recover":
            raise RecoveryError("invalid command line arguments")
        parser = _ArgumentParser(prog="historical-membership-notice-recovery recover")
        parser.add_argument("--data-root", required=True)
        parser.add_argument("--as-of", required=True)
        parser.add_argument("--output-json", required=True)
        parser.add_argument("--from-date")
        parser.add_argument("--to-date")
        parser.add_argument("--max-downloads", type=int, default=DEFAULT_MAX_DOWNLOADS)
        parser.add_argument("--output-ledger")
        parser.add_argument("--output-pre2015")
        parser.add_argument("--existing-ledger")
        parser.add_argument("--user-agent")
        args = parser.parse_args(raw[1:])
        return _run_recover(
            args,
            transport=transport,
            text_extractor=text_extractor,
        )
    except RecoveryError as error:
        sys.stderr.write(f"error: {error}\n")
        return 2
    except Exception:  # noqa: BLE001 - CLI fails closed with sanitized text
        sys.stderr.write("error: notice recovery validation failed\n")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
