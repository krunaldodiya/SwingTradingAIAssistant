"""Coverage, verification and opt-in bounded archive-depth probes.

The report and verification paths are strictly offline: they never perform
network calls, never mutate an evidence store and never copy raw payload bytes
into their output. The optional ``probe`` mode requires explicit
``--allow-network`` opt-in, follows only canonical official public URLs with a
hard request/byte/time bound, and records sanitized outcomes only. The module
verifies immutable retained manifests and content-addressed blobs, aggregates
the eight prospective free-source inputs, keeps persisted evidence distinct from
sanitized public issue-comment receipt summaries, and supports point-in-time
``as_of`` reads without future-retry leakage.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import http.client
import io
import json
import os
import re
import stat
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, datetime
from datetime import time as datetime_time
from decimal import InvalidOperation
from math import isfinite
from pathlib import Path, PurePosixPath
from typing import Any, Final, NoReturn, cast
from urllib.request import HTTPRedirectHandler, build_opener

from .http import (
    DEFAULT_USER_AGENT,
    HttpResponseBodyTooLarge,
    HttpResponseHeadersInvalid,
    HttpTransportError,
    ProviderErrorCategory,
    UrllibHttpTransport,
)
from .orthogonal_collectors import (
    BRENT_CRUDE_URL,
    COVERAGE_SCHEMA,
    COVERAGE_SOURCE,
    COVERAGE_URL,
    NSE_ANNOUNCEMENTS_URL,
    NSE_BOARD_MEETINGS_URL,
    NSE_FII_DII_FLOWS_URL,
    NSE_INDIA_VIX_URL_TEMPLATE,
    NSE_MTO_DELIVERY_URL_TEMPLATE,
    NSE_SEC_BHAVDATA_FULL_URL_TEMPLATE,
    SOURCE_ORDER,
    USD_INR_REFERENCE_URL,
    CollectionSource,
    CollectionStatus,
    CollectorMissingData,
    CollectorPayloadError,
    HttpFetch,
    HttpFetchError,
    SourceCollectionReceipt,
    _csv_table,  # pyright: ignore[reportPrivateUsage]
    _find_csv_column,  # pyright: ignore[reportPrivateUsage]
    _html_challenge_code,  # pyright: ignore[reportPrivateUsage]
    _normalize_content_type,  # pyright: ignore[reportPrivateUsage]
    _parse_brent_crude,  # pyright: ignore[reportPrivateUsage]
    _parse_date_value,  # pyright: ignore[reportPrivateUsage]
    _parse_india_vix,  # pyright: ignore[reportPrivateUsage]
    _parse_mto_delivery,  # pyright: ignore[reportPrivateUsage]
    _parse_sec_delivery,  # pyright: ignore[reportPrivateUsage]
    _parse_usd_inr,  # pyright: ignore[reportPrivateUsage]
)
from .orthogonal_evidence import (
    IST,
    ORTHOGONAL_ARTIFACT_SCHEMA,
    OrthogonalEvidenceError,
    VintageType,
)

ORTHOGONAL_COVERAGE_REPORT_SCHEMA: Final = "orthogonal-coverage-feasibility@v1"
ORTHOGONAL_PUBLISHED_RECEIPTS_SCHEMA: Final = "orthogonal-published-receipt-summary@v1"
ORTHOGONAL_COVERAGE_AS_OF_SCHEMA: Final = "orthogonal-coverage-as-of@v1"
ORTHOGONAL_ARCHIVE_DEPTH_PROBE_SCHEMA: Final = "orthogonal-archive-depth-probe@v1"
ISSUE_636_DISPOSITION: Final = (
    "CLOSE_ON_PR_MERGE_ENGINEERING_AND_COVERAGE_REPORT_COMPLETE_"
    "DELIVERY_01_TRACKED_IN_654"
)
PROBE_RECEIPT_VERIFICATION: Final = "PROBE_RECEIPT_SCHEMA_VALIDATED_NO_RAW_BODIES"
SPARSE_SAMPLES_CAUTION: Final = "SPARSE_SAMPLES_NOT_CONTINUOUS_COVERAGE_PROOF"
ARCHIVE_DEPTH_PROBE_MAX_REQUESTS_CAP: Final = 24
ARCHIVE_DEPTH_PROBE_TIMEOUT_SECONDS_CAP: Final = 20.0
ARCHIVE_DEPTH_PROBE_MAX_BYTES_CAP: Final = 8 * 1024 * 1024
ARCHIVE_DEPTH_PROBE_MIN_SPACING_SECONDS: Final = 1.0
_PROBE_OUTCOMES: Final = (
    "AVAILABLE_PARSED",
    "NOT_FOUND",
    "UNAVAILABLE",
    "BLOCKED_UPSTREAM",
    "MALFORMED",
    "TRANSPORT_ERROR",
)
_NSE_DATED_PROBE_SOURCES: Final = frozenset(
    {
        CollectionSource.NSE_SEC_BHAVDATA_FULL,
        CollectionSource.NSE_MTO_DELIVERY,
        CollectionSource.NSE_INDIA_VIX,
    }
)
_FRED_PROBE_SERIES: Final = {
    CollectionSource.USD_INR_REFERENCE: "DEXINUS",
    CollectionSource.BRENT_CRUDE: "DCOILBRENTEU",
}
_PROBEABLE_SOURCES: Final = frozenset(
    set(_NSE_DATED_PROBE_SOURCES) | set(_FRED_PROBE_SERIES)
)
_FRED_CSV_URL_PATTERN: Final = re.compile(
    r"https://fred\.stlouisfed\.org/graph/fredgraph\.csv\?"
    r"id=(?P<series>DEXINUS|DCOILBRENTEU)"
    r"(?:&cosd=(?P<cosd>\d{4}-\d{2}-\d{2}))?"
    r"(?:&coed=(?P<coed>\d{4}-\d{2}-\d{2}))?\Z"
)
_FRED_WINDOW_BOUNDS: Final[dict[str, tuple[str, str]]] = {
    "historical": ("2015-01-01", "2015-01-16"),
    "recent": ("2026-12-20", "2026-12-31"),
}
_PROBE_TRANSPORT_REASON_CODES: Final = frozenset(
    {
        "TRANSPORT_ERROR",
        "TRANSPORT_TIMEOUT",
        "TRANSPORT_NETWORK",
        "TRANSPORT_INVALID_HEADERS",
        "HTTP2_RESET",
        "UNSAFE_URL",
    }
)
_PROBE_UNAVAILABLE_REASON_CODES: Final = frozenset(
    {
        "VIX_ROW_MISSING",
        "FX_ROW_MISSING",
        "FX_SESSION_MISSING",
        "FX_VALUE_MISSING",
        "BRENT_ROW_MISSING",
        "BRENT_SESSION_MISSING",
        "BRENT_VALUE_MISSING",
        "NO_ROWS",
        "FLOW_SESSION_MISSING",
        "FX_NO_VALID_OBSERVATIONS_IN_WINDOW",
        "BRENT_NO_VALID_OBSERVATIONS_IN_WINDOW",
    }
)
_PROBE_MALFORMED_BODY_REASON_CODES: Final = frozenset(
    {
        "MALFORMED_ENCODING",
        "MALFORMED_JSON",
        "MALFORMED_JSON_SCHEMA",
        "MALFORMED_CSV",
        "MALFORMED_CSV_SCHEMA",
        "MALFORMED_DAT",
        "MALFORMED_SCHEMA",
        "MISSING_FIELD",
        "MALFORMED_TIMESTAMP",
        "MALFORMED_DATE",
        "CONFLICTING_BROADCAST_TIMESTAMP",
        "MALFORMED_NUMBER",
        "MISSING_VALUE",
        "CONFLICTING_SYMBOL",
        "CONFLICTING_ALIASES",
        "MALFORMED_ANNOUNCEMENT",
        "CONFLICTING_BOARD_MEETING_SYMBOL",
        "CONFLICTING_BOARD_MEETING_DATE",
        "MALFORMED_BOARD_MEETING",
        "DUPLICATE_VIX_ROW",
        "VIX_SESSION_MISMATCH",
        "MALFORMED_VIX_ROW",
        "DUPLICATE_FX_ROW",
        "MALFORMED_FX_ROW",
        "DUPLICATE_BRENT_ROW",
        "MALFORMED_BRENT_ROW",
        "MALFORMED_VINTAGE",
        "CONFLICTING_VINTAGE",
        "UNEXPECTED_FLOW_CATEGORY",
        "DUPLICATE_FLOW_CATEGORY",
        "MALFORMED_FLOW_ROW",
        "MIXED_FLOW_VINTAGES",
    }
)
_PROBE_BLOCKED_HTML_REASON_CODES: Final = frozenset({"HTML_CHALLENGE", "HTML_RESPONSE"})
PUBLISHED_EVIDENCE_KIND: Final = "PUBLIC_ISSUE_COMMENT"
PUBLISHED_VERIFICATION: Final = "PUBLIC_ISSUE_COMMENT_SUMMARY_NOT_HASH_VERIFIED"
COVERAGE_MANIFEST_PATTERN: Final = (
    "manifests/orthogonal-daily-coverage*/*/SNAPSHOT.json"
)
DELIVERY_01_SOURCES: Final[tuple[CollectionSource, ...]] = (
    CollectionSource.NSE_SEC_BHAVDATA_FULL,
    CollectionSource.NSE_MTO_DELIVERY,
)
DELIVERY_01_MIN_USABLE_COVERAGE_PCT: Final = 95
DELIVERY_01_MIN_MATCHED_EVENINGS_PER_HALF: Final = 100
DELIVERY_01_MIN_ELIGIBLE_SESSIONS_FOR_FLOOR: Final = (
    DELIVERY_01_MIN_MATCHED_EVENINGS_PER_HALF * 2
)

_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_SAFE_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
_SAFE_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
_ERROR_CODE = re.compile(r"[A-Z][A-Z0-9_]{0,63}\Z")
_ISSUE_PROVENANCE_URL = re.compile(
    r"https://github\.com/krunaldodiya/SwingTradingAIAssistant/issues/"
    r"[1-9][0-9]{0,9}(?:#issuecomment-[1-9][0-9]{0,19})?\Z"
)
_TEXT_LIMIT = 1_000
_SESSION_CLOSE_TIME: Final = datetime_time(15, 30, tzinfo=IST)
_CANONICAL_SOURCE_URL_TEMPLATES: Final[dict[CollectionSource, str]] = {
    CollectionSource.NSE_SEC_BHAVDATA_FULL: NSE_SEC_BHAVDATA_FULL_URL_TEMPLATE,
    CollectionSource.NSE_MTO_DELIVERY: NSE_MTO_DELIVERY_URL_TEMPLATE,
    CollectionSource.NSE_INDIA_VIX: NSE_INDIA_VIX_URL_TEMPLATE,
}
_CANONICAL_SOURCE_URLS: Final[dict[CollectionSource, str]] = {
    CollectionSource.NSE_ANNOUNCEMENTS: NSE_ANNOUNCEMENTS_URL,
    CollectionSource.NSE_BOARD_MEETINGS: NSE_BOARD_MEETINGS_URL,
    CollectionSource.USD_INR_REFERENCE: USD_INR_REFERENCE_URL,
    CollectionSource.BRENT_CRUDE: BRENT_CRUDE_URL,
    CollectionSource.NSE_FII_DII_FLOWS: NSE_FII_DII_FLOWS_URL,
}


def _canonical_source_url(source: CollectionSource, session: date) -> str:
    template = _CANONICAL_SOURCE_URL_TEMPLATES.get(source)
    if template is not None:
        return template.format(date=session.strftime("%d%m%Y"))
    return _CANONICAL_SOURCE_URLS[source]


class OrthogonalCoverageError(ValueError):
    """Sanitized fail-closed coverage report error."""

    def __init__(self, code: str) -> None:
        if _ERROR_CODE.fullmatch(code) is None:
            raise ValueError("invalid coverage error code")
        self.code = code
        super().__init__(code)


_NSE_TERMS_URL: Final = "https://www.nseindia.com/terms-of-use"
_FRED_TERMS_URL: Final = "https://fred.stlouisfed.org/docs/api/terms_of_use.html"


@dataclass(frozen=True, slots=True)
class SourceFeasibility:
    display_name: str
    official_scope: str
    source_rule: str
    historical_depth_status: str
    historical_evidence: str
    known_limitations: tuple[str, ...]
    source_terms_note: str
    terms_url: str


_SOURCE_METADATA: Final[dict[CollectionSource, SourceFeasibility]] = {
    CollectionSource.NSE_SEC_BHAVDATA_FULL: SourceFeasibility(
        display_name="NSE security-wise delivery (sec_bhavdata_full)",
        official_scope="Daily deliverable quantity and delivery percentage by EQ symbol/session.",
        source_rule="Official free NSE dated archive CSV; no credentials, paid APIs or anti-bot bypass.",
        historical_depth_status="UNKNOWN_NOT_PROBED",
        historical_evidence="No bounded official archive-depth probe receipt is present in permitted evidence; multi-year depth must not be claimed.",
        known_limitations=(
            "Delivery % is distinct from raw volume and must not be inferred from OHLCV or Bhavcopy.",
            "Historical 2015-2026 archive depth and layout changes must be checked against a bounded official probe before any backtest claim.",
        ),
        source_terms_note=(
            "Official free NSE sec_bhavdata_full dated archive CSV; public NSE "
            "website terms apply; no credentials, paid API, CAPTCHA/proxy/anti-bot "
            "bypass, or retry of blocked/rate-limited responses."
        ),
        terms_url=_NSE_TERMS_URL,
    ),
    CollectionSource.NSE_MTO_DELIVERY: SourceFeasibility(
        display_name="NSE MTO delivery",
        official_scope="Daily MTO traded/deliverable quantity and delivery percentage by symbol/series.",
        source_rule="Official free NSE dated archive DAT file; no credentials, paid APIs or anti-bot bypass.",
        historical_depth_status="UNKNOWN_NOT_PROBED",
        historical_evidence="No bounded official archive-depth probe receipt is present in permitted evidence; multi-year depth must not be claimed.",
        known_limitations=(
            "Cross-check EQ delivery quantity and traded quantity against sec_bhavdata_full while noting the common exchange origin.",
            "Historical archive depth must be checked against a bounded official probe and is not contemporaneous prospective capture.",
        ),
        source_terms_note=(
            "Official free NSE MTO dated archive DAT file; public NSE website "
            "terms apply; no credentials, paid API, CAPTCHA/proxy/anti-bot "
            "bypass, or retry of blocked/rate-limited responses."
        ),
        terms_url=_NSE_TERMS_URL,
    ),
    CollectionSource.NSE_ANNOUNCEMENTS: SourceFeasibility(
        display_name="NSE corporate announcements",
        official_scope="Timestamped corporate announcements from the current NSE JSON endpoint.",
        source_rule="Official free public NSE endpoint snapshot; no historical backfill, credentials or bypass.",
        historical_depth_status="PROSPECTIVE_SNAPSHOT_ONLY_DEFERRED_DATA_GAP",
        historical_evidence="Current endpoint snapshot only; historical as-published announcement depth is DEFERRED_DATA_GAP and prospective-only.",
        known_limitations=(
            "Missing or date-only broadcast timestamps remain explicit unavailable records.",
            "Snapshots are first-observed evidence and cannot provide historical as-published coverage.",
        ),
        source_terms_note=(
            "Official free NSE current corporate-announcements JSON endpoint; "
            "public NSE website terms apply; prospective snapshot only and no "
            "credentials, paid API or bypass."
        ),
        terms_url=_NSE_TERMS_URL,
    ),
    CollectionSource.NSE_BOARD_MEETINGS: SourceFeasibility(
        display_name="NSE board meetings",
        official_scope="Scheduled board-meeting dates and purposes from the current NSE JSON endpoint.",
        source_rule="Official free public NSE endpoint snapshot; no historical backfill, credentials or bypass.",
        historical_depth_status="PROSPECTIVE_SNAPSHOT_ONLY_DEFERRED_DATA_GAP",
        historical_evidence="Current endpoint snapshot only; historical as-published board-meeting depth is DEFERRED_DATA_GAP and prospective-only.",
        known_limitations=(
            "Scheduled meeting notices are separate from outcomes; missing broadcast timestamps stay explicit.",
            "Snapshots are first-observed evidence and cannot provide historical as-published coverage.",
        ),
        source_terms_note=(
            "Official free NSE current corporate-board-meetings JSON endpoint; "
            "public NSE website terms apply; prospective snapshot only and no "
            "credentials, paid API or bypass."
        ),
        terms_url=_NSE_TERMS_URL,
    ),
    CollectionSource.NSE_INDIA_VIX: SourceFeasibility(
        display_name="NSE India VIX",
        official_scope="Daily India VIX OHLC/close from the NSE dated index-close archive.",
        source_rule="Official free NSE dated archive CSV; no credentials, paid APIs or anti-bot bypass.",
        historical_depth_status="UNKNOWN_NOT_PROBED",
        historical_evidence="No bounded official archive-depth probe receipt is present in permitted evidence.",
        known_limitations=(
            "Session and holiday alignment must be verified before any causal use.",
            "Historical archive depth and revision policy require bounded official probe evidence and session alignment.",
        ),
        source_terms_note=(
            "Official free NSE ind_close_all dated archive CSV; public NSE "
            "website terms apply; no credentials, paid API, CAPTCHA/proxy/anti-bot "
            "bypass, or retry of blocked/rate-limited responses."
        ),
        terms_url=_NSE_TERMS_URL,
    ),
    CollectionSource.USD_INR_REFERENCE: SourceFeasibility(
        display_name="USD/INR reference (FRED DEXINUS)",
        official_scope="FRED DEXINUS noon buying rate CSV series.",
        source_rule="Public FRED CSV export; no credentials, paid APIs or alternate-series substitution.",
        historical_depth_status="UNKNOWN_NOT_PROBED",
        historical_evidence="Historical rows exist in the public CSV, but no causal vintage/depth probe receipt is recorded.",
        known_limitations=(
            "Public FRED CSV receipt for session 2026-12-29 shows only that the observation date was missing; it does not establish when or whether that value was published afterward.",
            "FRED CSV exports expose the latest revised series without ALFRED real-time vintage history; source_published_at is absent unless the CSV explicitly provides it.",
            "Do not treat later-acquired revisions as historically known at an earlier cutoff.",
        ),
        source_terms_note=(
            "Official free FRED graph CSV export for DEXINUS; FRED/St. Louis Fed "
            "terms apply; latest-vintage series only with no ALFRED real-time "
            "vintages and no credentials or paid API."
        ),
        terms_url=_FRED_TERMS_URL,
    ),
    CollectionSource.BRENT_CRUDE: SourceFeasibility(
        display_name="Brent crude (FRED DCOILBRENTEU)",
        official_scope="FRED DCOILBRENTEU spot benchmark price CSV series in USD per barrel.",
        source_rule="Public FRED CSV export; no credentials, paid APIs or futures-roll substitution.",
        historical_depth_status="UNKNOWN_NOT_PROBED",
        historical_evidence="Historical rows exist in the public CSV, but no causal vintage/depth probe receipt is recorded.",
        known_limitations=(
            "Public FRED CSV receipt for session 2026-12-29 shows only that the observation date was missing; it does not establish when or whether that value was published afterward.",
            "FRED CSV exports expose the latest revised series without ALFRED real-time vintage history; source_published_at is absent unless the CSV explicitly provides it.",
            "Spot benchmark identity is not a continuous futures roll series.",
        ),
        source_terms_note=(
            "Official free FRED graph CSV export for DCOILBRENTEU; FRED/St. Louis "
            "Fed terms apply; latest-vintage series only with no ALFRED real-time "
            "vintages and no credentials or paid API."
        ),
        terms_url=_FRED_TERMS_URL,
    ),
    CollectionSource.NSE_FII_DII_FLOWS: SourceFeasibility(
        display_name="NSE FII/FPI and DII daily flows",
        official_scope="Daily cash-market buy/sell/net flow snapshot values by FII/FPI and DII category.",
        source_rule="Official free public NSE JSON endpoint snapshot; no historical backfill, credentials or bypass.",
        historical_depth_status="PROSPECTIVE_SNAPSHOT_ONLY_DEFERRED_DATA_GAP",
        historical_evidence="Current endpoint snapshot only; historical as-published flow-vintage depth is DEFERRED_DATA_GAP and prospective-only.",
        known_limitations=(
            "Untagged upstream rows preserve explicit UNKNOWN vintage; PROVISIONAL versus FINAL must not be guessed.",
            "Snapshots are first-observed evidence; historical revision chains remain unavailable.",
        ),
        source_terms_note=(
            "Official free NSE current FII/FPI and DII flows JSON endpoint; public "
            "NSE website terms apply; prospective snapshot only and no credentials, "
            "paid API or bypass."
        ),
        terms_url=_NSE_TERMS_URL,
    ),
}


def _require_mapping(value: object, code: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise OrthogonalCoverageError(code)
    return cast(Mapping[str, object], value)


def _field(mapping: Mapping[str, object], key: str, code: str) -> object:
    if key not in mapping:
        raise OrthogonalCoverageError(code)
    return mapping[key]


def _require_text(value: object, code: str, *, max_len: int = _TEXT_LIMIT) -> str:
    if type(value) is not str:
        raise OrthogonalCoverageError(code)
    text = value.strip()
    if not text or len(text) > max_len:
        raise OrthogonalCoverageError(code)
    if any(ord(character) < 32 or ord(character) == 127 for character in text):
        raise OrthogonalCoverageError(code)
    return text


def _optional_text(
    value: object, code: str, *, max_len: int = _TEXT_LIMIT
) -> str | None:
    if value is None:
        return None
    return _require_text(value, code, max_len=max_len)


def _require_safe_public_text(
    value: object, code: str, *, max_len: int = _TEXT_LIMIT
) -> str:
    text = _require_text(value, code, max_len=max_len)
    lowered = text.casefold()
    if (
        any(token in text for token in ("/", "\\", "@", "~", "://"))
        or re.search(
            r"(?:^|[^a-z0-9])(?:https?|file|ftp|mailto|javascript|data):",
            lowered,
        )
        is not None
    ):
        raise OrthogonalCoverageError(code)
    if any(
        text[index].isalpha()
        and text[index + 1] == ":"
        and index + 2 < len(text)
        and text[index + 2] in {"/", "\\"}
        for index in range(len(text) - 2)
    ):
        raise OrthogonalCoverageError(code)
    return text


def _optional_safe_public_text(
    value: object, code: str, *, max_len: int = _TEXT_LIMIT
) -> str | None:
    if value is None:
        return None
    return _require_safe_public_text(value, code, max_len=max_len)


def _require_issue_provenance_url(value: object, code: str) -> str:
    url = _require_text(value, code, max_len=2_000)
    if _ISSUE_PROVENANCE_URL.fullmatch(url) is None:
        raise OrthogonalCoverageError(code)
    return url


def _require_identifier(value: object, code: str, *, max_len: int = 128) -> str:
    text = _require_text(value, code, max_len=max_len)
    if _SAFE_IDENTIFIER.fullmatch(text) is None:
        raise OrthogonalCoverageError(code)
    return text


def _require_int(value: object, code: str) -> int:
    if type(value) is not int or value < 0:
        raise OrthogonalCoverageError(code)
    return value


def _require_bool(value: object, code: str) -> bool:
    if type(value) is not bool:
        raise OrthogonalCoverageError(code)
    return value


def _parse_date(value: object, code: str) -> date:
    text = _require_text(value, code, max_len=32)
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise OrthogonalCoverageError(code) from None


def _parse_datetime(value: object, code: str) -> datetime:
    text = _require_text(value, code, max_len=64)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise OrthogonalCoverageError(code) from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise OrthogonalCoverageError(code)
    return parsed.astimezone(IST)


def _optional_datetime(value: object, code: str) -> datetime | None:
    if value is None:
        return None
    return _parse_datetime(value, code)


def _parse_json_object(body: bytes, code: str) -> Mapping[str, object]:
    try:
        parsed = cast(object, json.loads(body.decode("utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise OrthogonalCoverageError(code) from None
    return _require_mapping(parsed, code)


def _read_regular_file(path: Path, code: str) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise OrthogonalCoverageError(code)
    try:
        return path.read_bytes()
    except OSError:
        raise OrthogonalCoverageError(code) from None


def _sha256_hex(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _require_digest(value: object, code: str) -> str:
    if type(value) is not str or _DIGEST.fullmatch(value) is None:
        raise OrthogonalCoverageError(code)
    return value


def _resolve_within_root(root: Path, relative: object) -> Path:
    code = "INVALID_ARTIFACT_PATH"
    text = _require_text(relative, code, max_len=500)
    if text.startswith("/") or "\\" in text:
        raise OrthogonalCoverageError(code)
    pure = PurePosixPath(text)
    if pure.is_absolute() or any(part in {"", ".", ".."} for part in pure.parts):
        raise OrthogonalCoverageError(code)
    current = root
    for part in pure.parts:
        current = current / part
        if current.is_symlink():
            raise OrthogonalCoverageError("ARTIFACT_PATH_SYMLINK")
    try:
        resolved = current.resolve(strict=True)
        resolved.relative_to(root.resolve(strict=True))
    except (OSError, ValueError):
        raise OrthogonalCoverageError("ARTIFACT_PATH_ESCAPE") from None
    if not resolved.is_file():
        raise OrthogonalCoverageError("ARTIFACT_FILE_MISSING")
    return current


def _verify_raw_blob(root: Path, payload_sha256: str) -> bytes:
    try:
        raw_path = _resolve_within_root(root, f"raw/sha256={payload_sha256}")
    except OrthogonalCoverageError:
        raise OrthogonalCoverageError("RAW_BLOB_MISSING") from None
    body = _read_regular_file(raw_path, "RAW_BLOB_MISSING")
    if _sha256_hex(body) != payload_sha256:
        raise OrthogonalCoverageError("RAW_BLOB_DIGEST_MISMATCH")
    return body


def _raw_blob_missing_cleanly(root: Path, payload_sha256: str) -> bool:
    """Return True only when no raw directory/file or symlink exists for digest."""
    raw_dir = root / "raw"
    raw_path = raw_dir / f"sha256={payload_sha256}"
    for candidate in (raw_dir, raw_path):
        try:
            info = os.lstat(candidate)
        except FileNotFoundError:
            continue
        except OSError:
            return False
        if stat.S_ISLNK(info.st_mode):
            return False
    try:
        os.lstat(raw_path)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return False


def _parse_receipt(  # noqa: C901 - explicit receipt validation
    source_doc: Mapping[str, object], snapshot_session: date
) -> SourceCollectionReceipt:
    code = "MALFORMED_COVERAGE_RECEIPT"
    try:
        source_raw = _field(source_doc, "source", code)
        source_text = _require_text(source_raw, code, max_len=128)
        source = CollectionSource(source_text)
        if source_text != source_raw:
            raise OrthogonalCoverageError(code)
        session_raw = _field(source_doc, "session", code)
        if session_raw != snapshot_session.isoformat():
            raise OrthogonalCoverageError(code)
        status = CollectionStatus(
            _require_text(_field(source_doc, "status", code), code)
        )
        vintage = VintageType(
            _require_text(_field(source_doc, "vintage_type", code), code)
        )
        source_url = _require_text(
            _field(source_doc, "source_url", code), code, max_len=2_000
        )
        if source_url != _canonical_source_url(source, snapshot_session):
            raise OrthogonalCoverageError(code)
        request_started = _parse_datetime(
            _field(source_doc, "request_started_at_ist", code), code
        )
        response_completed = _parse_datetime(
            _field(source_doc, "response_completed_at_ist", code), code
        )
        observed = _parse_datetime(_field(source_doc, "observed_at_ist", code), code)
        first_usable_raw = _field(source_doc, "first_usable_at_ist", code)
        if status is CollectionStatus.COLLECTED:
            if first_usable_raw is None:
                raise OrthogonalCoverageError(code)
            first_usable: datetime | None = _parse_datetime(first_usable_raw, code)
        else:
            if first_usable_raw is not None:
                raise OrthogonalCoverageError(code)
            first_usable = None
        decision_cutoff = _optional_datetime(
            _field(source_doc, "decision_cutoff_ist", code), code
        )
        eligible_value = _field(source_doc, "eligible_for_decision_cutoff", code)
        if eligible_value is not None and type(eligible_value) is not bool:
            raise OrthogonalCoverageError(code)
        payload_sha = _field(source_doc, "payload_sha256", code)
        payload_text = (
            None if payload_sha is None else _require_digest(payload_sha, code)
        )
        artifact_path = _optional_text(
            _field(source_doc, "artifact_manifest_path", code), code, max_len=500
        )
        flags_raw = _field(source_doc, "flags", code)
        if not isinstance(flags_raw, list) or any(
            type(item) is not str for item in cast(list[object], flags_raw)
        ):
            raise OrthogonalCoverageError(code)
        flags = tuple(cast(list[str], flags_raw))
        receipt = SourceCollectionReceipt(
            source=source,
            session=snapshot_session,
            status=status,
            observed_at_ist=observed,
            source_url=source_url,
            vintage_type=vintage,
            row_count=_require_int(_field(source_doc, "row_count", code), code),
            byte_length=_require_int(_field(source_doc, "byte_length", code), code),
            payload_sha256=payload_text,
            missing_day=_require_bool(_field(source_doc, "missing_day", code), code),
            missing_reason=_optional_safe_public_text(
                _field(source_doc, "missing_reason", code), code
            ),
            error_code=_optional_text(_field(source_doc, "error_code", code), code),
            content_type=_optional_text(
                _field(source_doc, "content_type", code), code, max_len=200
            ),
            flags=flags,
            artifact_manifest_path=artifact_path,
            request_started_at_ist=request_started,
            response_completed_at_ist=response_completed,
            first_usable_at_ist=first_usable,
            decision_cutoff_ist=decision_cutoff,
            eligible_for_decision_cutoff=eligible_value,
        )
    except OrthogonalCoverageError:
        raise
    except (ValueError, TypeError):
        raise OrthogonalCoverageError(code) from None
    if receipt.session != snapshot_session or receipt.source.value != source_text:
        raise OrthogonalCoverageError(code)
    return receipt


def _verify_source_artifact(  # noqa: C901 - explicit manifest verification
    root: Path,
    receipt: SourceCollectionReceipt,
    *,
    snapshot_session: date,
) -> tuple[str, str | None, str | None]:
    """Verify one receipt artifact reference and return digest accounting.

    Returns ``(manifest_path, verified_payload_sha256, unverified_failure_digest)``.
    Every non-null payload digest is either hash-verified against a real raw blob or,
    only for ordinary non-collected failure receipts whose raw failure bodies are not
    persisted by the collector, recorded as an explicit unverified digest. Artifact
    conflicts must have a persisted verifiable blob or fail closed.
    """
    if receipt.status is CollectionStatus.COLLECTED and receipt.payload_sha256 is None:
        raise OrthogonalCoverageError("MISSING_COLLECTED_PAYLOAD_DIGEST")
    path_text = receipt.artifact_manifest_path
    if receipt.status is not CollectionStatus.COLLECTED:
        if path_text is not None:
            raise OrthogonalCoverageError("INVALID_ARTIFACT_REFERENCE")
        payload_sha = receipt.payload_sha256
        if payload_sha is None:
            return "", None, None
        try:
            raw_body = _verify_raw_blob(root, payload_sha)
        except OrthogonalCoverageError as exc:
            if (
                exc.code == "RAW_BLOB_MISSING"
                and receipt.error_code != "ARTIFACT_CONFLICT"
                and _raw_blob_missing_cleanly(root, payload_sha)
            ):
                return "", None, payload_sha
            raise
        if len(raw_body) != receipt.byte_length:
            raise OrthogonalCoverageError("ARTIFACT_BYTE_LENGTH_MISMATCH")
        return "", payload_sha, None
    if path_text is None:
        raise OrthogonalCoverageError("MISSING_COLLECTED_ARTIFACT")
    manifest_path = _resolve_within_root(root, path_text)
    manifest_body = _read_regular_file(manifest_path, "ARTIFACT_MANIFEST_MISSING")
    manifest = _parse_json_object(manifest_body, "MALFORMED_ARTIFACT_MANIFEST")
    code = "ARTIFACT_MANIFEST_MISMATCH"
    if _field(manifest, "schema", code) != ORTHOGONAL_ARTIFACT_SCHEMA:
        raise OrthogonalCoverageError(code)
    manifest_source = _require_text(_field(manifest, "source", code), code, max_len=128)
    expected_source = receipt.source.value
    payload_sha = _require_digest(_field(manifest, "payload_sha256", code), code)
    if payload_sha != receipt.payload_sha256:
        raise OrthogonalCoverageError(code)
    if not (
        manifest_source == expected_source
        or (
            receipt.vintage_type is VintageType.SNAPSHOT
            and manifest_source == f"{expected_source}-{payload_sha[:12]}"
        )
    ):
        raise OrthogonalCoverageError(code)
    expected_path = (
        f"manifests/{manifest_source}/{snapshot_session.isoformat()}/"
        f"{receipt.vintage_type.value}.json"
    )
    if path_text != expected_path:
        raise OrthogonalCoverageError(code)
    if _field(manifest, "session", code) != snapshot_session.isoformat():
        raise OrthogonalCoverageError(code)
    if _field(manifest, "status", code) != "OK":
        raise OrthogonalCoverageError(code)
    if _field(manifest, "missing_reason", code) is not None:
        raise OrthogonalCoverageError(code)
    if _field(manifest, "vintage_type", code) != receipt.vintage_type.value:
        raise OrthogonalCoverageError(code)
    if _field(manifest, "url", code) != receipt.source_url:
        raise OrthogonalCoverageError(code)
    fetched_at = _parse_datetime(_field(manifest, "fetched_at_ist", code), code)
    if fetched_at > receipt.observed_at_ist:
        raise OrthogonalCoverageError(code)
    raw_body = _verify_raw_blob(root, payload_sha)
    if len(raw_body) != receipt.byte_length:
        raise OrthogonalCoverageError("ARTIFACT_BYTE_LENGTH_MISMATCH")
    return path_text, payload_sha, None


_PROBE_SAMPLE_COMMON_KEYS: Final = frozenset(
    {
        "source_id",
        "url",
        "http_status",
        "outcome",
        "row_count",
        "byte_count",
        "response_sha256",
        "reason_code",
    }
)
_PROBE_SESSION_SAMPLE_KEYS: Final = _PROBE_SAMPLE_COMMON_KEYS | {"session"}
_PROBE_WINDOW_SAMPLE_KEYS: Final = _PROBE_SAMPLE_COMMON_KEYS | {
    "window_start",
    "window_end",
}
_PROBE_TOP_LEVEL_REQUIRED_KEYS: Final = frozenset(
    {
        "schema",
        "probed_at_ist",
        "max_requests",
        "network_requests_made",
        "samples",
        "derived_depth",
    }
)
_PROBE_TOP_LEVEL_OPTIONAL_KEYS: Final = frozenset(
    {"samples_skipped_due_to_request_budget"}
)
_FRED_CSV_URL_BASE: Final = "https://fred.stlouisfed.org/graph/fredgraph.csv"


@dataclass(frozen=True, slots=True)
class _ProbeSample:
    source: CollectionSource
    session: date | None
    window_start: date | None
    window_end: date | None
    url: str

    @property
    def label(self) -> str:
        if self.session is not None:
            return self.session.isoformat()
        if self.window_start is None or self.window_end is None:
            raise OrthogonalCoverageError("INVALID_PROBE_PLAN")
        return f"{self.window_start.isoformat()}..{self.window_end.isoformat()}"


def _probe_session_sample(source: CollectionSource, session: date) -> _ProbeSample:
    if source not in _NSE_DATED_PROBE_SOURCES:
        raise OrthogonalCoverageError("INVALID_PROBE_PLAN")
    return _ProbeSample(
        source=source,
        session=session,
        window_start=None,
        window_end=None,
        url=_canonical_source_url(source, session),
    )


def _probe_window_sample(
    source: CollectionSource, window_start: date, window_end: date
) -> _ProbeSample:
    series_id = _FRED_PROBE_SERIES.get(source)
    if series_id is None or window_end < window_start:
        raise OrthogonalCoverageError("INVALID_PROBE_PLAN")
    url = (
        f"{_FRED_CSV_URL_BASE}?id={series_id}"
        f"&cosd={window_start.isoformat()}&coed={window_end.isoformat()}"
    )
    return _ProbeSample(
        source=source,
        session=None,
        window_start=window_start,
        window_end=window_end,
        url=url,
    )


def _build_default_probe_plan() -> tuple[_ProbeSample, ...]:
    samples: list[_ProbeSample] = []
    for source, raw_dates in (
        (
            CollectionSource.NSE_SEC_BHAVDATA_FULL,
            (
                "2015-07-01",
                "2018-01-02",
                "2019-06-03",
                "2019-09-02",
                "2019-10-01",
                "2019-11-01",
                "2019-12-02",
                "2020-03-02",
                "2026-12-29",
            ),
        ),
        (
            CollectionSource.NSE_MTO_DELIVERY,
            ("2015-01-05", "2015-07-01", "2018-01-02", "2020-03-02", "2026-12-29"),
        ),
        (
            CollectionSource.NSE_INDIA_VIX,
            ("2015-07-01", "2020-03-02", "2026-12-29"),
        ),
    ):
        samples.extend(
            _probe_session_sample(source, date.fromisoformat(raw_date))
            for raw_date in raw_dates
        )
    for source in (
        CollectionSource.USD_INR_REFERENCE,
        CollectionSource.BRENT_CRUDE,
    ):
        for role in ("historical", "recent"):
            start_text, end_text = _FRED_WINDOW_BOUNDS[role]
            samples.append(
                _probe_window_sample(
                    source,
                    date.fromisoformat(start_text),
                    date.fromisoformat(end_text),
                )
            )
    return tuple(samples)


_DEFAULT_PROBE_PLAN: Final = _build_default_probe_plan()


def _validate_probe_sample_url(
    source: CollectionSource,
    url: object,
    *,
    session: date | None = None,
    window_start: date | None = None,
    window_end: date | None = None,
) -> str:
    text = _require_text(url, "INVALID_PROBE_URL", max_len=500)
    if source in _NSE_DATED_PROBE_SOURCES:
        if session is None or text != _canonical_source_url(source, session):
            raise OrthogonalCoverageError("INVALID_PROBE_URL")
        return text
    expected_series = _FRED_PROBE_SERIES.get(source)
    if expected_series is None:
        raise OrthogonalCoverageError("INVALID_PROBE_URL")
    match = _FRED_CSV_URL_PATTERN.fullmatch(text)
    if match is None or match.group("series") != expected_series:
        raise OrthogonalCoverageError("INVALID_PROBE_URL")
    cosd_raw = match.group("cosd")
    coed_raw = match.group("coed")
    try:
        cosd = None if cosd_raw is None else date.fromisoformat(cosd_raw)
        coed = None if coed_raw is None else date.fromisoformat(coed_raw)
    except ValueError:
        raise OrthogonalCoverageError("INVALID_PROBE_URL") from None
    if cosd is not None and coed is not None and coed < cosd:
        raise OrthogonalCoverageError("INVALID_PROBE_URL")
    if window_start is not None and (cosd is None or cosd != window_start):
        raise OrthogonalCoverageError("INVALID_PROBE_URL")
    if window_end is not None and (coed is None or coed != window_end):
        raise OrthogonalCoverageError("INVALID_PROBE_URL")
    return text


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(
        self,
        req: Any,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        del req, fp, code, msg, headers, newurl
        return None


class _ProbeHttpFetch:
    """Bounded official-URL fetch that never follows redirects."""

    def __init__(self, *, user_agent: str = DEFAULT_USER_AGENT) -> None:
        self._user_agent = user_agent
        self._opener = build_opener(_NoRedirectHandler()).open

    def __call__(
        self, url: str, *, timeout_seconds: float, max_bytes: int
    ) -> tuple[int, str, bytes]:
        if not url.startswith("https://"):
            raise HttpFetchError("UNSAFE_URL")
        transport = UrllibHttpTransport(
            timeout_seconds=timeout_seconds,
            max_body_bytes=max_bytes,
            opener=self._opener,
        )
        try:
            response = transport.get(
                url,
                {
                    "User-Agent": self._user_agent,
                    "Accept": "application/json,text/csv,text/plain,*/*",
                },
            )
        except HttpResponseBodyTooLarge:
            raise HttpFetchError("RESPONSE_TOO_LARGE") from None
        except HttpResponseHeadersInvalid:
            raise HttpFetchError("TRANSPORT_INVALID_HEADERS") from None
        except HttpTransportError as exc:
            code = "TRANSPORT_ERROR"
            if exc.category is ProviderErrorCategory.TIMEOUT:
                code = "TRANSPORT_TIMEOUT"
            elif exc.category is ProviderErrorCategory.NETWORK:
                code = "TRANSPORT_NETWORK"
            elif exc.category is ProviderErrorCategory.RATE_LIMITED:
                code = "HTTP_429"
            raise HttpFetchError(code) from None
        return (
            response.status_code,
            response.headers.get_single("Content-Type") or "",
            response.body,
        )


def _probe_sample_label_from_doc(sample: Mapping[str, object]) -> str:
    session = sample.get("session")
    if type(session) is str:
        return session
    return f"{sample.get('window_start')}..{sample.get('window_end')}"


def _probe_sample_sort_key(sample: Mapping[str, object]) -> tuple[str, str]:
    source_id = sample.get("source_id")
    if type(source_id) is not str:
        raise OrthogonalCoverageError("INVALID_PROBE_SUMMARY")
    return source_id, _probe_sample_label_from_doc(sample)


def _derive_probe_depth(
    samples: Sequence[Mapping[str, object]],
) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, object]]] = {}
    for sample in samples:
        source_id = sample.get("source_id")
        if type(source_id) is not str:
            raise OrthogonalCoverageError("INVALID_PROBE_SUMMARY")
        grouped.setdefault(source_id, []).append(sample)
    derived: dict[str, dict[str, Any]] = {}
    for source_id in sorted(grouped):
        ordered = sorted(grouped[source_id], key=_probe_sample_sort_key)
        outcome_counts = dict.fromkeys(_PROBE_OUTCOMES, 0)
        for sample in ordered:
            outcome = sample.get("outcome")
            if type(outcome) is not str or outcome not in outcome_counts:
                raise OrthogonalCoverageError("INVALID_PROBE_SUMMARY")
            outcome_counts[outcome] += 1
        available = [
            sample for sample in ordered if sample.get("outcome") == "AVAILABLE_PARSED"
        ]
        earliest = _probe_sample_label_from_doc(available[0]) if available else None
        latest = _probe_sample_label_from_doc(available[-1]) if available else None
        boundary: dict[str, str] | None = None
        if available:
            first_index = ordered.index(available[0])
            prior_not_found = [
                sample
                for sample in ordered[:first_index]
                if sample.get("outcome") == "NOT_FOUND"
            ]
            if prior_not_found and earliest is not None:
                boundary = {
                    "kind": "between_last_404_sample_and_first_200_sample",
                    "last_not_found_sample": _probe_sample_label_from_doc(
                        prior_not_found[-1]
                    ),
                    "first_available_sample": earliest,
                }
        derived[source_id] = {
            "source_id": source_id,
            "sample_count": len(ordered),
            "outcome_counts": outcome_counts,
            "earliest_available_sample": earliest,
            "latest_available_sample": latest,
            "boundary": boundary,
            "caution": SPARSE_SAMPLES_CAUTION,
        }
    return derived


def _probe_result_document(
    sample: _ProbeSample,
    *,
    http_status: int | None,
    outcome: str,
    row_count: int,
    byte_count: int,
    response_sha256: str | None,
    reason_code: str,
) -> dict[str, Any]:
    document: dict[str, Any] = {"source_id": sample.source.value}
    if sample.session is not None:
        document["session"] = sample.session.isoformat()
    else:
        if sample.window_start is None or sample.window_end is None:
            raise OrthogonalCoverageError("INVALID_PROBE_PLAN")
        document["window_start"] = sample.window_start.isoformat()
        document["window_end"] = sample.window_end.isoformat()
    document.update(
        {
            "url": sample.url,
            "http_status": http_status,
            "outcome": outcome,
            "row_count": row_count,
            "byte_count": byte_count,
            "response_sha256": response_sha256,
            "reason_code": reason_code,
        }
    )
    return document


def _outcome_for_http_status(status_code: int) -> str:
    if status_code in {404, 410}:
        return "NOT_FOUND"
    if status_code in {204, 205}:
        return "UNAVAILABLE"
    if (
        status_code in {401, 403, 407, 429}
        or 300 <= status_code < 400
        or status_code >= 500
    ):
        return "BLOCKED_UPSTREAM"
    return "MALFORMED"


def _probe_reason_for_http_status(status_code: int) -> str:
    if 300 <= status_code < 400:
        return "HTTP_REDIRECT_NOT_FOLLOWED"
    return f"HTTP_{status_code}"


def _probe_malformed_fallback(source: CollectionSource) -> str:
    if source is CollectionSource.NSE_MTO_DELIVERY:
        return "MALFORMED_DAT"
    return "MALFORMED_CSV"


def _single_row_csv(
    date_column: str, value_column: str, row_date: date, raw_value: str
) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([date_column, value_column])
    writer.writerow([row_date.isoformat(), raw_value])
    return buffer.getvalue().encode("utf-8")


def _parse_fred_window(
    source: CollectionSource,
    body: bytes,
    window_start: date,
    window_end: date,
    observed: datetime,
) -> int:
    table = _csv_table(body)
    if source is CollectionSource.USD_INR_REFERENCE:
        date_column = _find_csv_column(table, ("date", "observation_date"))
        value_column = _find_csv_column(table, ("usd_inr_reference_rate", "DEXINUS"))
        parser = _parse_usd_inr
        duplicate_code = "DUPLICATE_FX_ROW"
        missing_row_code = "FX_ROW_MISSING"
        missing_observations_code = "FX_NO_VALID_OBSERVATIONS_IN_WINDOW"
    else:
        date_column = _find_csv_column(table, ("observation_date", "date"))
        value_column = _find_csv_column(table, ("DCOILBRENTEU", "close_usd_per_barrel"))
        parser = _parse_brent_crude
        duplicate_code = "DUPLICATE_BRENT_ROW"
        missing_row_code = "BRENT_ROW_MISSING"
        missing_observations_code = "BRENT_NO_VALID_OBSERVATIONS_IN_WINDOW"
    if date_column is None or value_column is None:
        raise CollectorPayloadError("MALFORMED_CSV_SCHEMA")
    if not table.rows:
        raise CollectorMissingData(missing_row_code)
    seen_dates: set[date] = set()
    valid_count = 0
    for row in table.rows:
        row_date = _parse_date_value(row.get(date_column, ""))
        if row_date < window_start or row_date > window_end:
            continue
        if row_date in seen_dates:
            raise CollectorPayloadError(duplicate_code)
        seen_dates.add(row_date)
        raw_value = row.get(value_column, "").strip()
        if raw_value in {"", ".", "-"}:
            continue
        row_body = _single_row_csv(date_column, value_column, row_date, raw_value)
        parser(row_body, row_date, observed)
        valid_count += 1
    if valid_count == 0:
        raise CollectorMissingData(missing_observations_code)
    return valid_count


def _parse_probe_body(sample: _ProbeSample, body: bytes, observed: datetime) -> int:
    if sample.source is CollectionSource.NSE_SEC_BHAVDATA_FULL:
        if sample.session is None:
            raise OrthogonalCoverageError("INVALID_PROBE_PLAN")
        parsed = _parse_sec_delivery(body, sample.session, observed)
        return len(parsed.records)
    if sample.source is CollectionSource.NSE_MTO_DELIVERY:
        if sample.session is None:
            raise OrthogonalCoverageError("INVALID_PROBE_PLAN")
        parsed = _parse_mto_delivery(body, sample.session, observed)
        return len(parsed.records)
    if sample.source is CollectionSource.NSE_INDIA_VIX:
        if sample.session is None:
            raise OrthogonalCoverageError("INVALID_PROBE_PLAN")
        parsed = _parse_india_vix(body, sample.session, observed)
        return len(parsed.records)
    if (
        sample.window_start is None
        or sample.window_end is None
        or sample.source not in _FRED_PROBE_SERIES
    ):
        raise OrthogonalCoverageError("INVALID_PROBE_PLAN")
    return _parse_fred_window(
        sample.source,
        body,
        sample.window_start,
        sample.window_end,
        observed,
    )


def _probe_one_sample(  # noqa: C901 - explicit bounded HTTP/parse outcome taxonomy
    sample: _ProbeSample,
    *,
    fetch: HttpFetch,
    observed: datetime,
    timeout_seconds: float,
    max_bytes: int,
) -> dict[str, Any]:
    _validate_probe_sample_url(
        sample.source,
        sample.url,
        session=sample.session,
        window_start=sample.window_start,
        window_end=sample.window_end,
    )

    def failure(
        *,
        http_status: int | None,
        outcome: str,
        byte_count: int = 0,
        response_sha256: str | None = None,
        reason_code: str,
    ) -> dict[str, Any]:
        return _probe_result_document(
            sample,
            http_status=http_status,
            outcome=outcome,
            row_count=0,
            byte_count=byte_count,
            response_sha256=response_sha256,
            reason_code=reason_code,
        )

    try:
        raw_result: Any = fetch(
            sample.url,
            timeout_seconds=timeout_seconds,
            max_bytes=max_bytes,
        )
    except HttpFetchError as exc:
        if exc.code == "RESPONSE_TOO_LARGE":
            return failure(
                http_status=None,
                outcome="MALFORMED",
                reason_code="RESPONSE_TOO_LARGE",
            )
        match = re.fullmatch(r"HTTP_(\d{3})", exc.code)
        if match is not None:
            status_code = int(match.group(1))
            return failure(
                http_status=status_code,
                outcome=_outcome_for_http_status(status_code),
                reason_code=_probe_reason_for_http_status(status_code),
            )
        return failure(
            http_status=None,
            outcome="TRANSPORT_ERROR",
            reason_code=exc.code,
        )
    except TimeoutError:
        return failure(
            http_status=None,
            outcome="TRANSPORT_ERROR",
            reason_code="TRANSPORT_TIMEOUT",
        )
    except (
        ConnectionResetError,
        ConnectionAbortedError,
        BrokenPipeError,
        http.client.HTTPException,
        OSError,
    ):
        return failure(
            http_status=None,
            outcome="TRANSPORT_ERROR",
            reason_code="HTTP2_RESET",
        )
    except (TypeError, ValueError):
        return failure(
            http_status=None,
            outcome="MALFORMED",
            reason_code="INVALID_FETCH_RESULT",
        )
    except Exception:  # noqa: BLE001 - fetch boundary must fail closed explicitly
        return failure(
            http_status=None,
            outcome="TRANSPORT_ERROR",
            reason_code="TRANSPORT_ERROR",
        )
    if not isinstance(raw_result, tuple):
        return failure(
            http_status=None,
            outcome="MALFORMED",
            reason_code="INVALID_FETCH_RESULT",
        )
    result_tuple = cast(tuple[object, ...], raw_result)
    if len(result_tuple) != 3:
        return failure(
            http_status=None,
            outcome="MALFORMED",
            reason_code="INVALID_FETCH_RESULT",
        )
    status_value, content_type_value, body_value = result_tuple
    if (
        type(status_value) is not int
        or not 100 <= status_value <= 599
        or type(content_type_value) is not str
        or not isinstance(body_value, (bytes, bytearray))
    ):
        return failure(
            http_status=None,
            outcome="MALFORMED",
            reason_code="INVALID_FETCH_RESULT",
        )
    status_code = status_value
    content_type = content_type_value
    body = bytes(body_value)
    byte_count = len(body)
    response_sha256 = _sha256_hex(body) if byte_count > 0 else None
    if byte_count > max_bytes:
        return failure(
            http_status=status_code,
            outcome="MALFORMED",
            byte_count=byte_count,
            response_sha256=response_sha256,
            reason_code="RESPONSE_TOO_LARGE",
        )
    if status_code in {204, 205, 404, 410}:
        outcome = "NOT_FOUND" if status_code in {404, 410} else "UNAVAILABLE"
        return failure(
            http_status=status_code,
            outcome=outcome,
            byte_count=byte_count,
            response_sha256=response_sha256,
            reason_code=f"HTTP_{status_code}",
        )
    if status_code != 200:
        return failure(
            http_status=status_code,
            outcome=_outcome_for_http_status(status_code),
            byte_count=byte_count,
            response_sha256=response_sha256,
            reason_code=_probe_reason_for_http_status(status_code),
        )
    if byte_count == 0:
        return failure(
            http_status=200,
            outcome="UNAVAILABLE",
            reason_code="EMPTY_RESPONSE",
        )
    clean_type = _normalize_content_type(content_type)
    html_code = _html_challenge_code(body, clean_type)
    if html_code is not None:
        return failure(
            http_status=200,
            outcome="BLOCKED_UPSTREAM",
            byte_count=byte_count,
            response_sha256=response_sha256,
            reason_code=html_code,
        )
    try:
        row_count = _parse_probe_body(sample, body, observed)
    except CollectorMissingData as exc:
        outcome = "UNAVAILABLE"
        reason_code = exc.code
        row_count = 0
    except CollectorPayloadError as exc:
        outcome = "MALFORMED"
        reason_code = exc.code
        row_count = 0
    except OrthogonalEvidenceError:
        outcome = "MALFORMED"
        reason_code = _probe_malformed_fallback(sample.source)
        row_count = 0
    except (
        ArithmeticError,
        TypeError,
        ValueError,
        UnicodeError,
        csv.Error,
        json.JSONDecodeError,
        InvalidOperation,
    ):
        outcome = "MALFORMED"
        reason_code = _probe_malformed_fallback(sample.source)
        row_count = 0
    else:
        outcome = "AVAILABLE_PARSED"
        reason_code = "PARSED"
    return _probe_result_document(
        sample,
        http_status=200,
        outcome=outcome,
        row_count=row_count,
        byte_count=byte_count,
        response_sha256=response_sha256,
        reason_code=reason_code,
    )


def _validate_probe_runtime_limits(
    *,
    max_requests: int,
    spacing_seconds: float,
    timeout_seconds: float,
    max_bytes: int,
) -> None:
    if type(max_requests) is not int or not (
        1 <= max_requests <= ARCHIVE_DEPTH_PROBE_MAX_REQUESTS_CAP
    ):
        raise OrthogonalCoverageError("INVALID_PROBE_MAX_REQUESTS")
    if (
        type(spacing_seconds) is bool
        or not isfinite(spacing_seconds)
        or spacing_seconds < ARCHIVE_DEPTH_PROBE_MIN_SPACING_SECONDS
    ):
        raise OrthogonalCoverageError("INVALID_PROBE_SPACING")
    if (
        type(timeout_seconds) is bool
        or not isfinite(timeout_seconds)
        or not 0 < timeout_seconds <= ARCHIVE_DEPTH_PROBE_TIMEOUT_SECONDS_CAP
    ):
        raise OrthogonalCoverageError("INVALID_PROBE_TIMEOUT")
    if type(max_bytes) is not int or not (
        0 < max_bytes <= ARCHIVE_DEPTH_PROBE_MAX_BYTES_CAP
    ):
        raise OrthogonalCoverageError("INVALID_PROBE_MAX_BYTES")


def _require_probe_clock(clock: Callable[[], datetime]) -> datetime:
    try:
        value: Any = clock()
    except Exception:  # noqa: BLE001 - injected clock boundary fails closed
        raise OrthogonalCoverageError("INVALID_PROBE_CLOCK") from None
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise OrthogonalCoverageError("INVALID_PROBE_CLOCK")
    return value.astimezone(IST)


def run_archive_depth_probe(
    *,
    max_requests: int = ARCHIVE_DEPTH_PROBE_MAX_REQUESTS_CAP,
    fetch: HttpFetch | None = None,
    clock: Callable[[], datetime] | None = None,
    sleep: Callable[[float], None] | None = None,
    spacing_seconds: float = ARCHIVE_DEPTH_PROBE_MIN_SPACING_SECONDS,
    timeout_seconds: float = ARCHIVE_DEPTH_PROBE_TIMEOUT_SECONDS_CAP,
    max_bytes: int = ARCHIVE_DEPTH_PROBE_MAX_BYTES_CAP,
) -> dict[str, Any]:
    """Run the frozen bounded archive-depth probe and return sanitized JSON."""
    _validate_probe_runtime_limits(
        max_requests=max_requests,
        spacing_seconds=spacing_seconds,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
    )
    fetch_fn: HttpFetch = _ProbeHttpFetch() if fetch is None else fetch
    clock_fn: Callable[[], datetime] = (
        (lambda: datetime.now(IST)) if clock is None else clock
    )
    sleep_fn: Callable[[float], None] = time.sleep if sleep is None else sleep
    probed_at = _require_probe_clock(clock_fn)
    samples: list[dict[str, Any]] = []
    for sample in _DEFAULT_PROBE_PLAN:
        if len(samples) >= max_requests:
            break
        if samples:
            sleep_fn(float(spacing_seconds))
        samples.append(
            _probe_one_sample(
                sample,
                fetch=fetch_fn,
                observed=probed_at,
                timeout_seconds=timeout_seconds,
                max_bytes=max_bytes,
            )
        )
    samples.sort(key=_probe_sample_sort_key)
    document: dict[str, Any] = {
        "schema": ORTHOGONAL_ARCHIVE_DEPTH_PROBE_SCHEMA,
        "probed_at_ist": probed_at.isoformat(),
        "max_requests": max_requests,
        "network_requests_made": len(samples),
        "samples": samples,
        "derived_depth": _derive_probe_depth(samples),
        "samples_skipped_due_to_request_budget": (
            len(_DEFAULT_PROBE_PLAN) - len(samples)
        ),
    }
    return _validate_probe_document(document)


def _probe_outcome_consistent(  # noqa: C901 - explicit outcome/taxonomy table
    *,
    http_status: int | None,
    outcome: str,
    reason_code: str,
    row_count: int,
    byte_count: int,
) -> bool:
    if outcome == "AVAILABLE_PARSED":
        return (
            http_status == 200
            and reason_code == "PARSED"
            and row_count > 0
            and byte_count > 0
        )
    if outcome == "NOT_FOUND":
        return http_status in {404, 410} and reason_code == f"HTTP_{http_status}"
    if outcome == "UNAVAILABLE":
        if http_status in {204, 205}:
            return reason_code == f"HTTP_{http_status}"
        if http_status == 200:
            if reason_code == "EMPTY_RESPONSE":
                return byte_count == 0
            return byte_count > 0 and reason_code in _PROBE_UNAVAILABLE_REASON_CODES
        return False
    if outcome == "BLOCKED_UPSTREAM":
        if http_status == 200:
            return reason_code in _PROBE_BLOCKED_HTML_REASON_CODES and byte_count > 0
        if http_status is None:
            return False
        if 300 <= http_status < 400:
            return reason_code == "HTTP_REDIRECT_NOT_FOLLOWED"
        if http_status in {401, 403, 407, 429} or 500 <= http_status <= 599:
            return reason_code == f"HTTP_{http_status}"
        return False
    if outcome == "MALFORMED":
        if http_status is None:
            return byte_count == 0 and reason_code in {
                "RESPONSE_TOO_LARGE",
                "INVALID_FETCH_RESULT",
            }
        if reason_code == "RESPONSE_TOO_LARGE":
            return byte_count > 0
        if http_status == 200:
            if reason_code == "HTTP_200":
                return byte_count == 0
            return byte_count > 0 and reason_code in _PROBE_MALFORMED_BODY_REASON_CODES
        return (
            _outcome_for_http_status(http_status) == "MALFORMED"
            and reason_code == f"HTTP_{http_status}"
        )
    if outcome == "TRANSPORT_ERROR":
        return (
            http_status is None
            and byte_count == 0
            and reason_code in _PROBE_TRANSPORT_REASON_CODES
        )
    return False


def _validate_probe_sample_document(  # noqa: C901 - explicit sample invariants
    sample_map: Mapping[str, object],
    source: CollectionSource,
    code: str,
) -> dict[str, Any]:
    if source in _NSE_DATED_PROBE_SOURCES:
        if set(sample_map.keys()) != set(_PROBE_SESSION_SAMPLE_KEYS):
            raise OrthogonalCoverageError(code)
        session = _parse_date(_field(sample_map, "session", code), code)
        url = _validate_probe_sample_url(
            source, _field(sample_map, "url", code), session=session
        )
        normalized: dict[str, Any] = {
            "source_id": source.value,
            "session": session.isoformat(),
            "url": url,
        }
    else:
        if set(sample_map.keys()) != set(_PROBE_WINDOW_SAMPLE_KEYS):
            raise OrthogonalCoverageError(code)
        window_start = _parse_date(_field(sample_map, "window_start", code), code)
        window_end = _parse_date(_field(sample_map, "window_end", code), code)
        if window_end < window_start:
            raise OrthogonalCoverageError(code)
        url = _validate_probe_sample_url(
            source,
            _field(sample_map, "url", code),
            window_start=window_start,
            window_end=window_end,
        )
        normalized = {
            "source_id": source.value,
            "window_start": window_start.isoformat(),
            "window_end": window_end.isoformat(),
            "url": url,
        }
    http_status_raw = _field(sample_map, "http_status", code)
    if http_status_raw is None:
        http_status: int | None = None
    elif type(http_status_raw) is int and 100 <= http_status_raw <= 599:
        http_status = http_status_raw
    else:
        raise OrthogonalCoverageError(code)
    outcome = _require_text(_field(sample_map, "outcome", code), code, max_len=64)
    if outcome not in _PROBE_OUTCOMES:
        raise OrthogonalCoverageError(code)
    row_count = _require_int(_field(sample_map, "row_count", code), code)
    byte_count = _require_int(_field(sample_map, "byte_count", code), code)
    response_sha_raw = _field(sample_map, "response_sha256", code)
    response_sha = (
        None if response_sha_raw is None else _require_digest(response_sha_raw, code)
    )
    reason_code = _require_text(
        _field(sample_map, "reason_code", code), code, max_len=64
    )
    if _ERROR_CODE.fullmatch(reason_code) is None:
        raise OrthogonalCoverageError(code)
    if (byte_count == 0) != (response_sha is None):
        raise OrthogonalCoverageError(code)
    if outcome != "AVAILABLE_PARSED" and row_count != 0:
        raise OrthogonalCoverageError(code)
    if not _probe_outcome_consistent(
        http_status=http_status,
        outcome=outcome,
        reason_code=reason_code,
        row_count=row_count,
        byte_count=byte_count,
    ):
        raise OrthogonalCoverageError(code)
    normalized.update(
        {
            "http_status": http_status,
            "outcome": outcome,
            "row_count": row_count,
            "byte_count": byte_count,
            "response_sha256": response_sha,
            "reason_code": reason_code,
        }
    )
    return normalized


def _validate_probe_document(document: object) -> dict[str, Any]:  # noqa: C901
    code = "INVALID_PROBE_SUMMARY"
    doc = _require_mapping(document, code)
    keys = set(doc.keys())
    if not keys.issuperset(_PROBE_TOP_LEVEL_REQUIRED_KEYS) or not keys.issubset(
        _PROBE_TOP_LEVEL_REQUIRED_KEYS | _PROBE_TOP_LEVEL_OPTIONAL_KEYS
    ):
        raise OrthogonalCoverageError(code)
    if _field(doc, "schema", code) != ORTHOGONAL_ARCHIVE_DEPTH_PROBE_SCHEMA:
        raise OrthogonalCoverageError(code)
    probed_raw = _require_text(_field(doc, "probed_at_ist", code), code, max_len=64)
    if not probed_raw.endswith("+05:30"):
        raise OrthogonalCoverageError(code)
    probed_at = _parse_datetime(probed_raw, code)
    max_requests = _require_int(_field(doc, "max_requests", code), code)
    if not 1 <= max_requests <= ARCHIVE_DEPTH_PROBE_MAX_REQUESTS_CAP:
        raise OrthogonalCoverageError(code)
    network_requests = _require_int(_field(doc, "network_requests_made", code), code)
    plan_total = len(_build_default_probe_plan())
    if network_requests > max_requests or network_requests > plan_total:
        raise OrthogonalCoverageError(code)
    raw_samples_value: Any = _field(doc, "samples", code)
    if not isinstance(raw_samples_value, list) or not raw_samples_value:
        raise OrthogonalCoverageError(code)
    raw_samples = cast(list[object], raw_samples_value)
    if network_requests != len(raw_samples):
        raise OrthogonalCoverageError(code)
    expected_skipped = plan_total - network_requests
    if "samples_skipped_due_to_request_budget" in doc:
        skipped = _require_int(
            doc["samples_skipped_due_to_request_budget"],
            code,
        )
        if skipped > plan_total or skipped != expected_skipped:
            raise OrthogonalCoverageError(code)
    else:
        skipped = expected_skipped
    samples: list[dict[str, Any]] = []
    for item in raw_samples:
        sample_map = _require_mapping(item, code)
        source_id_raw = _require_text(
            _field(sample_map, "source_id", code), code, max_len=128
        )
        try:
            source = CollectionSource(source_id_raw)
        except ValueError:
            raise OrthogonalCoverageError(code) from None
        if source not in _PROBEABLE_SOURCES:
            raise OrthogonalCoverageError(code)
        samples.append(_validate_probe_sample_document(sample_map, source, code))
    sort_keys = [_probe_sample_sort_key(sample) for sample in samples]
    if sort_keys != sorted(sort_keys) or len(set(sort_keys)) != len(sort_keys):
        raise OrthogonalCoverageError(code)
    derived_raw = _require_mapping(_field(doc, "derived_depth", code), code)
    computed_derived = _derive_probe_depth(samples)
    if set(derived_raw.keys()) != set(computed_derived.keys()):
        raise OrthogonalCoverageError(code)
    for source_id, expected in computed_derived.items():
        provided = _require_mapping(_field(derived_raw, source_id, code), code)
        if not set(provided.keys()) <= set(expected.keys()):
            raise OrthogonalCoverageError(code)
        caution = _require_text(_field(provided, "caution", code), code, max_len=128)
        if caution != expected["caution"]:
            raise OrthogonalCoverageError(code)
        for key in (
            "source_id",
            "sample_count",
            "outcome_counts",
            "earliest_available_sample",
            "latest_available_sample",
            "boundary",
        ):
            if key in provided and provided[key] != expected[key]:
                raise OrthogonalCoverageError(code)
    return {
        "schema": ORTHOGONAL_ARCHIVE_DEPTH_PROBE_SCHEMA,
        "probed_at_ist": probed_at.isoformat(),
        "max_requests": max_requests,
        "network_requests_made": network_requests,
        "samples": samples,
        "derived_depth": computed_derived,
        "samples_skipped_due_to_request_budget": skipped,
    }


def _parse_probe_summary(path: Path) -> dict[str, Any]:
    body = _read_regular_file(path, "PROBE_SUMMARY_MISSING")
    document = _parse_json_object(body, "MALFORMED_PROBE_SUMMARY")
    validated = _validate_probe_document(document)
    validated["input_sha256"] = _sha256_hex(body)
    return validated


@dataclass(frozen=True, slots=True)
class _LoadedSnapshot:
    manifest_relative_path: str
    manifest_sha256: str
    coverage_payload_sha256: str
    session: date
    observed_at: datetime
    receipts: tuple[tuple[CollectionSource, SourceCollectionReceipt], ...]
    verified_artifacts: tuple[str, ...]
    verified_blob_digests: tuple[str, ...]
    unverified_failure_payload_digests: tuple[str, ...]


def _discover_coverage_manifests(root: Path) -> list[Path]:  # noqa: C901 - explicit path validation
    manifests_dir = root / "manifests"
    if not manifests_dir.exists() and not manifests_dir.is_symlink():
        return []
    if manifests_dir.is_symlink() or not manifests_dir.is_dir():
        raise OrthogonalCoverageError("INVALID_MANIFESTS_DIRECTORY")
    paths: list[Path] = []
    for source_dir in sorted(manifests_dir.iterdir(), key=lambda item: item.name):
        is_coverage = source_dir.name == COVERAGE_SOURCE or source_dir.name.startswith(
            f"{COVERAGE_SOURCE}-"
        )
        if not is_coverage:
            continue
        if source_dir.is_symlink() or not source_dir.is_dir():
            raise OrthogonalCoverageError("INVALID_COVERAGE_MANIFEST_PATH")
        if source_dir.name != COVERAGE_SOURCE:
            suffix = source_dir.name[len(COVERAGE_SOURCE) + 1 :]
            if re.fullmatch(r"[0-9a-f]{12}", suffix) is None:
                raise OrthogonalCoverageError("INVALID_COVERAGE_MANIFEST_PATH")
        for session_dir in sorted(source_dir.iterdir(), key=lambda item: item.name):
            if session_dir.is_symlink() or not session_dir.is_dir():
                raise OrthogonalCoverageError("INVALID_COVERAGE_MANIFEST_PATH")
            manifest_path = session_dir / "SNAPSHOT.json"
            if manifest_path.exists() or manifest_path.is_symlink():
                paths.append(manifest_path)
    return paths


def _load_coverage_snapshot(  # noqa: C901 - explicit manifest/document validation
    root: Path, manifest_path: Path
) -> _LoadedSnapshot:
    manifest_relative = manifest_path.relative_to(root).as_posix()
    manifest_body = _read_regular_file(manifest_path, "COVERAGE_MANIFEST_MISSING")
    manifest_sha = _sha256_hex(manifest_body)
    manifest = _parse_json_object(manifest_body, "MALFORMED_COVERAGE_MANIFEST")
    code = "COVERAGE_MANIFEST_MISMATCH"
    if _field(manifest, "schema", code) != ORTHOGONAL_ARTIFACT_SCHEMA:
        raise OrthogonalCoverageError(code)
    source_dir_name = manifest_path.parent.parent.name
    if _field(manifest, "source", code) != source_dir_name:
        raise OrthogonalCoverageError(code)
    session_dir_name = manifest_path.parent.name
    session = _parse_date(session_dir_name, "INVALID_COVERAGE_SESSION")
    if _field(manifest, "session", code) != session_dir_name:
        raise OrthogonalCoverageError(code)
    if _field(manifest, "vintage_type", code) != VintageType.SNAPSHOT.value:
        raise OrthogonalCoverageError(code)
    if _field(manifest, "status", code) != "OK":
        raise OrthogonalCoverageError(code)
    if _field(manifest, "missing_reason", code) is not None:
        raise OrthogonalCoverageError(code)
    if _field(manifest, "url", code) != COVERAGE_URL:
        raise OrthogonalCoverageError(code)
    fetched_at = _parse_datetime(_field(manifest, "fetched_at_ist", code), code)
    payload_sha = _require_digest(_field(manifest, "payload_sha256", code), code)
    if source_dir_name != COVERAGE_SOURCE and source_dir_name != (
        f"{COVERAGE_SOURCE}-{payload_sha[:12]}"
    ):
        raise OrthogonalCoverageError(code)
    raw_body = _verify_raw_blob(root, payload_sha)
    document = _parse_json_object(raw_body, "MALFORMED_COVERAGE_DOCUMENT")
    doc_code = "COVERAGE_DOCUMENT_MISMATCH"
    if _field(document, "schema", doc_code) != COVERAGE_SCHEMA:
        raise OrthogonalCoverageError(doc_code)
    if _field(document, "session", doc_code) != session_dir_name:
        raise OrthogonalCoverageError(doc_code)
    observed = _parse_datetime(_field(document, "observed_at_ist", doc_code), doc_code)
    if observed != fetched_at:
        raise OrthogonalCoverageError(doc_code)
    sources_raw = _field(document, "sources", doc_code)
    if not isinstance(sources_raw, list) or not sources_raw:
        raise OrthogonalCoverageError(doc_code)
    receipts: list[tuple[CollectionSource, SourceCollectionReceipt]] = []
    seen: set[CollectionSource] = set()
    artifacts: list[str] = []
    verified_blob_digests: list[str] = [payload_sha]
    unverified_failure_digests: list[str] = []
    for item in cast(list[object], sources_raw):
        source_doc = _require_mapping(item, doc_code)
        receipt = _parse_receipt(source_doc, session)
        if receipt.source in seen:
            raise OrthogonalCoverageError("DUPLICATE_COVERAGE_SOURCE_RECEIPT")
        seen.add(receipt.source)
        verified_path, verified_digest, unverified_digest = _verify_source_artifact(
            root, receipt, snapshot_session=session
        )
        if verified_path:
            artifacts.append(verified_path)
        if verified_digest is not None:
            verified_blob_digests.append(verified_digest)
        if unverified_digest is not None:
            unverified_failure_digests.append(unverified_digest)
        receipts.append((receipt.source, receipt))
    latest_receipt_observed = max(receipt.observed_at_ist for _, receipt in receipts)
    if observed != latest_receipt_observed:
        raise OrthogonalCoverageError(doc_code)
    return _LoadedSnapshot(
        manifest_relative_path=manifest_relative,
        manifest_sha256=manifest_sha,
        coverage_payload_sha256=payload_sha,
        session=session,
        observed_at=observed,
        receipts=tuple(receipts),
        verified_artifacts=tuple(artifacts),
        verified_blob_digests=tuple(dict.fromkeys(verified_blob_digests)),
        unverified_failure_payload_digests=tuple(
            dict.fromkeys(unverified_failure_digests)
        ),
    )


def _receipt_summary(
    receipt: SourceCollectionReceipt,
    *,
    as_of_ist: datetime,
    decision_cutoff_ist: datetime | None,
) -> dict[str, Any]:
    first_usable = receipt.first_usable_at_ist
    collected = receipt.status is CollectionStatus.COLLECTED
    usable_as_of = collected and first_usable is not None and first_usable <= as_of_ist
    report_cutoff_usable = (
        None
        if decision_cutoff_ist is None
        else collected
        and first_usable is not None
        and first_usable <= decision_cutoff_ist
    )
    session_close = datetime.combine(receipt.session, _SESSION_CLOSE_TIME, tzinfo=IST)
    response_completed = receipt.response_completed_at_ist
    if response_completed is None:
        raise OrthogonalCoverageError("MALFORMED_COVERAGE_RECEIPT")
    latency: float | None = None
    if receipt.request_started_at_ist is not None:
        latency = (response_completed - receipt.request_started_at_ist).total_seconds()
    return {
        "source": receipt.source.value,
        "session": receipt.session.isoformat(),
        "status": receipt.status.value,
        "row_count": receipt.row_count,
        "byte_length": receipt.byte_length,
        "payload_sha256": receipt.payload_sha256,
        "vintage_type": receipt.vintage_type.value,
        "missing_day": receipt.missing_day,
        "missing_reason": receipt.missing_reason,
        "error_code": receipt.error_code,
        "flags": list(receipt.flags),
        "source_url": receipt.source_url,
        "artifact_manifest_path": receipt.artifact_manifest_path,
        "request_started_at_ist": (
            receipt.request_started_at_ist.isoformat()
            if receipt.request_started_at_ist is not None
            else None
        ),
        "response_completed_at_ist": response_completed.isoformat(),
        "observed_at_ist": receipt.observed_at_ist.isoformat(),
        "first_usable_at_ist": (
            first_usable.isoformat() if first_usable is not None else None
        ),
        "decision_cutoff_ist": (
            receipt.decision_cutoff_ist.isoformat()
            if receipt.decision_cutoff_ist is not None
            else None
        ),
        "stored_decision_cutoff_ist": (
            receipt.decision_cutoff_ist.isoformat()
            if receipt.decision_cutoff_ist is not None
            else None
        ),
        "stored_eligible_for_decision_cutoff": receipt.eligible_for_decision_cutoff,
        "usable_for_stored_decision": (
            collected
            and first_usable is not None
            and receipt.eligible_for_decision_cutoff is True
        ),
        "usable_as_of_report_time": usable_as_of,
        "timing_eligible_at_report_cutoff": report_cutoff_usable,
        "collection_latency_seconds": (
            round(latency, 6) if latency is not None else None
        ),
        "first_usable_after_session_1530_ist": (
            None if first_usable is None else first_usable > session_close
        ),
    }


def _empty_vintage_counts() -> dict[str, int]:
    return {vintage.value: 0 for vintage in VintageType}


def _empty_status_counts() -> dict[str, int]:
    return {status.value: 0 for status in CollectionStatus}


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def _summarize_receipts(  # noqa: C901 - explicit deterministic aggregation
    source: CollectionSource,
    per_session: Sequence[tuple[date, dict[str, Any]]],
    *,
    all_sessions: Sequence[date],
    evidence_basis: str,
) -> dict[str, Any]:
    status_counts = _empty_status_counts()
    vintage_counts = _empty_vintage_counts()
    error_codes: Counter[str] = Counter()
    flags: Counter[str] = Counter()
    missing_days: list[str] = []
    missing_receipt_sessions: list[str] = []
    collected_sessions: list[str] = []
    usable_as_of_sessions: list[str] = []
    cutoff_true = 0
    cutoff_false = 0
    cutoff_unevaluated = 0
    stored_decision_usable = 0
    report_cutoff_usable = 0
    report_cutoff_evaluated = False
    after_close_count = 0
    latencies: list[float] = []
    row_total = 0
    byte_total = 0
    latest_summary: dict[str, Any] | None = None
    by_session = dict(per_session)
    latest_session_present: date | None = None
    for session_date in all_sessions:
        summary = by_session.get(session_date)
        if summary is None:
            missing_receipt_sessions.append(session_date.isoformat())
            continue
        latest_session_present = session_date
        latest_summary = summary
        status_counts[str(summary["status"])] += 1
        vintage_counts[str(summary["vintage_type"])] += 1
        if summary["error_code"] is not None:
            error_codes[str(summary["error_code"])] += 1
        for flag in cast(list[str], summary["flags"]):
            flags[flag] += 1
        if summary["missing_day"] is True:
            missing_days.append(session_date.isoformat())
        row_total += cast(int, summary["row_count"])
        byte_total += cast(int, summary["byte_length"])
        if summary["status"] == CollectionStatus.COLLECTED.value:
            collected_sessions.append(session_date.isoformat())
        if summary["usable_as_of_report_time"] is True:
            usable_as_of_sessions.append(session_date.isoformat())
        stored = summary["stored_eligible_for_decision_cutoff"]
        if stored is True:
            cutoff_true += 1
        elif stored is False:
            cutoff_false += 1
        else:
            cutoff_unevaluated += 1
        if summary["usable_for_stored_decision"] is True:
            stored_decision_usable += 1
        cutoff_value = summary["timing_eligible_at_report_cutoff"]
        if cutoff_value is not None:
            report_cutoff_evaluated = True
            if cutoff_value is True:
                report_cutoff_usable += 1
        if summary["first_usable_after_session_1530_ist"] is True:
            after_close_count += 1
        latency = summary["collection_latency_seconds"]
        if latency is not None:
            latencies.append(cast(float, latency))
    return {
        "source": source.value,
        "evidence_basis": evidence_basis,
        "receipt_sessions_count": len(per_session),
        "missing_receipt_sessions": missing_receipt_sessions,
        "status_counts": status_counts,
        "vintage_counts": vintage_counts,
        "error_code_counts": dict(sorted(error_codes.items())),
        "flag_counts": dict(sorted(flags.items())),
        "missing_day_count": len(missing_days),
        "missing_day_sessions": missing_days,
        "row_count_total": row_total,
        "byte_length_total": byte_total,
        "collected_sessions": collected_sessions,
        "usable_as_of_report_time_sessions": usable_as_of_sessions,
        "usable_as_of_report_time_count": len(usable_as_of_sessions),
        "stored_cutoff_eligibility_counts": {
            "eligible_true": cutoff_true,
            "eligible_false": cutoff_false,
            "unevaluated": cutoff_unevaluated,
        },
        "usable_for_stored_decision_count": stored_decision_usable,
        "report_cutoff_eligible_count": (
            report_cutoff_usable if report_cutoff_evaluated else None
        ),
        "first_usable_after_session_1530_ist_count": after_close_count,
        "collection_latency_seconds": {
            "count": len(latencies),
            "min": min(latencies) if latencies else None,
            "median": _median(latencies) if latencies else None,
            "max": max(latencies) if latencies else None,
        },
        "first_collected_session": collected_sessions[0]
        if collected_sessions
        else None,
        "last_collected_session": (
            collected_sessions[-1] if collected_sessions else None
        ),
        "latest_receipt_session": (
            latest_session_present.isoformat()
            if latest_session_present is not None
            else None
        ),
        "latest_receipt": latest_summary,
    }


@dataclass(frozen=True, slots=True)
class _ReceiptVersion:
    snapshot_observed_at: datetime
    receipt: SourceCollectionReceipt


def _select_receipt_version(
    versions: Sequence[_ReceiptVersion], cutoff: datetime | None
) -> SourceCollectionReceipt | None:
    candidates = [
        version
        for version in versions
        if cutoff is None or version.snapshot_observed_at <= cutoff
    ]
    if not candidates:
        return None
    selected = max(
        candidates,
        key=lambda item: (item.snapshot_observed_at, item.receipt.observed_at_ist),
    )
    return selected.receipt


def _load_verified_snapshots(root: Path) -> list[_LoadedSnapshot]:
    if root.is_symlink():
        raise OrthogonalCoverageError("INVALID_STORAGE_ROOT")
    if not root.exists():
        return []
    if not root.is_dir():
        raise OrthogonalCoverageError("INVALID_STORAGE_ROOT")
    manifest_paths = _discover_coverage_manifests(root)
    snapshots = [_load_coverage_snapshot(root, path) for path in manifest_paths]
    seen: dict[tuple[date, CollectionSource, datetime], SourceCollectionReceipt] = {}
    for snapshot in snapshots:
        for source, receipt in snapshot.receipts:
            key = (snapshot.session, source, snapshot.observed_at)
            existing = seen.get(key)
            if existing is not None and existing != receipt:
                raise OrthogonalCoverageError("CONFLICTING_SESSION_RECEIPTS")
            seen[key] = receipt
    return snapshots


def _empty_verification_result(
    *, root_label: str, status: str, error_code: str | None
) -> dict[str, Any]:
    return {
        "status": status,
        "root_label": root_label,
        "coverage_manifest_count": 0,
        "verified_coverage_snapshot_count": 0,
        "distinct_session_count": 0,
        "verified_receipt_count": 0,
        "verified_source_artifact_count": 0,
        "verified_raw_blob_count": 0,
        "unverified_non_collected_payload_digest_count": 0,
        "error_code": error_code,
    }


def verify_coverage_store(
    storage_root: Path | str, *, root_label: str = "VERIFICATION_STORE"
) -> dict[str, Any]:
    """Strictly verify every discovered manifest, receipt and raw blob."""
    if type(root_label) is not str or _SAFE_LABEL.fullmatch(root_label) is None:
        raise OrthogonalCoverageError("INVALID_STORAGE_ROOT_LABEL")
    root = Path(storage_root)
    try:
        if root.is_symlink():
            raise OrthogonalCoverageError("INVALID_STORAGE_ROOT")
        if not root.exists():
            raise OrthogonalCoverageError("STORAGE_ROOT_MISSING")
        if not root.is_dir():
            raise OrthogonalCoverageError("INVALID_STORAGE_ROOT")
        snapshots = _load_verified_snapshots(root)
    except OrthogonalCoverageError as exc:
        return _empty_verification_result(
            root_label=root_label,
            status="VERIFICATION_FAILED",
            error_code=exc.code,
        )
    except OSError:
        return _empty_verification_result(
            root_label=root_label,
            status="VERIFICATION_FAILED",
            error_code="STORAGE_UNREADABLE",
        )
    except (RecursionError, TypeError, ValueError):
        return _empty_verification_result(
            root_label=root_label,
            status="VERIFICATION_FAILED",
            error_code="VERIFICATION_INPUT_INVALID",
        )
    artifact_paths = {
        path for snapshot in snapshots for path in snapshot.verified_artifacts
    }
    payload_digests = {
        digest for snapshot in snapshots for digest in snapshot.verified_blob_digests
    }
    unverified_digests = {
        digest
        for snapshot in snapshots
        for digest in snapshot.unverified_failure_payload_digests
    } - payload_digests
    return {
        "status": "VERIFIED",
        "root_label": root_label,
        "coverage_manifest_count": len(snapshots),
        "verified_coverage_snapshot_count": len(snapshots),
        "distinct_session_count": len({snapshot.session for snapshot in snapshots}),
        "verified_receipt_count": sum(len(snapshot.receipts) for snapshot in snapshots),
        "verified_source_artifact_count": len(artifact_paths),
        "verified_raw_blob_count": len(payload_digests),
        "unverified_non_collected_payload_digest_count": len(unverified_digests),
        "error_code": None,
    }


def read_coverage_as_of(  # noqa: C901 - explicit point-in-time aggregation
    storage_root: Path | str,
    cutoff_ist: datetime,
    *,
    root_label: str = "AS_OF_STORE",
) -> dict[str, Any]:
    """Read per-source verified coverage visible at ``cutoff_ist`` only."""
    if cutoff_ist.tzinfo is None or cutoff_ist.utcoffset() is None:
        raise OrthogonalCoverageError("INVALID_AS_OF_CUTOFF")
    cutoff = cutoff_ist.astimezone(IST)
    if type(root_label) is not str or _SAFE_LABEL.fullmatch(root_label) is None:
        raise OrthogonalCoverageError("INVALID_STORAGE_ROOT_LABEL")
    root = Path(storage_root)
    root_exists = root.exists()
    snapshots = _load_verified_snapshots(root)
    visible_snapshots = [
        snapshot for snapshot in snapshots if snapshot.observed_at <= cutoff
    ]
    versions_by_key: dict[tuple[date, CollectionSource], list[_ReceiptVersion]] = {}
    for snapshot in visible_snapshots:
        for source, receipt in snapshot.receipts:
            key = (snapshot.session, source)
            versions_by_key.setdefault(key, []).append(
                _ReceiptVersion(snapshot.observed_at, receipt)
            )
    source_documents: dict[str, Any] = {}
    visible_sessions: set[date] = set()
    for source in SOURCE_ORDER:
        session_documents: list[dict[str, Any]] = []
        latest_selected: dict[str, Any] | None = None
        latest_receipt_observed: datetime | None = None
        latest_session: date | None = None
        source_sessions = sorted(
            session for session, source_key in versions_by_key if source_key is source
        )
        for session_date in source_sessions:
            selected = _select_receipt_version(
                versions_by_key[(session_date, source)], cutoff
            )
            if selected is None:
                continue
            summary = _receipt_summary(
                selected,
                as_of_ist=cutoff,
                decision_cutoff_ist=None,
            )
            session_documents.append(
                {
                    "session": session_date.isoformat(),
                    "observed_at_ist": selected.observed_at_ist.isoformat(),
                    "receipt": summary,
                }
            )
            visible_sessions.add(session_date)
            if (
                latest_selected is None
                or latest_receipt_observed is None
                or (
                    (selected.observed_at_ist, session_date)
                    > (latest_receipt_observed, cast(date, latest_session))
                )
            ):
                latest_selected = summary
                latest_receipt_observed = selected.observed_at_ist
                latest_session = session_date
        source_documents[source.value] = {
            "source": source.value,
            "visible_session_count": len(session_documents),
            "latest_visible_session": (
                latest_session.isoformat() if latest_session is not None else None
            ),
            "latest_visible_observed_at_ist": (
                latest_receipt_observed.isoformat()
                if latest_receipt_observed is not None
                else None
            ),
            "latest_visible_receipt": latest_selected,
            "visible_sessions": session_documents,
        }
    return {
        "schema": ORTHOGONAL_COVERAGE_AS_OF_SCHEMA,
        "root_label": root_label,
        "cutoff_ist": cutoff.isoformat(),
        "storage_root_exists": root_exists,
        "verified_manifest_count": len(snapshots),
        "visible_manifest_count": len(visible_snapshots),
        "hidden_later_manifest_count": len(snapshots) - len(visible_snapshots),
        "visible_session_count": len(visible_sessions),
        "sources": source_documents,
    }


def _inspect_persisted_store(  # noqa: C901 - explicit store aggregation
    root: Path,
    *,
    storage_root_label: str,
    as_of_ist: datetime,
    decision_cutoff_ist: datetime | None,
) -> tuple[dict[str, Any], dict[CollectionSource, dict[str, Any]]]:
    root_exists = root.exists()
    snapshots = _load_verified_snapshots(root)
    artifacts: set[str] = set()
    sessions_snapshots: Counter[date] = Counter()
    visible_sessions_snapshots: Counter[date] = Counter()
    versions_by_key: dict[tuple[date, CollectionSource], list[_ReceiptVersion]] = {}
    for snapshot in snapshots:
        sessions_snapshots[snapshot.session] += 1
        if snapshot.observed_at <= as_of_ist:
            visible_sessions_snapshots[snapshot.session] += 1
        artifacts.update(snapshot.verified_artifacts)
        for source, receipt in snapshot.receipts:
            key = (snapshot.session, source)
            entries = versions_by_key.setdefault(key, [])
            entries.append(_ReceiptVersion(snapshot.observed_at, receipt))
    inventory_sessions = sorted({session for session, _ in versions_by_key})
    as_of_sessions = sorted(
        {
            session
            for (session, _), entries in versions_by_key.items()
            if any(entry.snapshot_observed_at <= as_of_ist for entry in entries)
        }
    )
    cutoff_sessions = (
        []
        if decision_cutoff_ist is None
        else sorted(
            {
                session
                for (session, _), entries in versions_by_key.items()
                if any(
                    entry.snapshot_observed_at <= decision_cutoff_ist
                    for entry in entries
                )
            }
        )
    )
    session_docs: list[dict[str, Any]] = []
    per_source_session_summaries: dict[
        CollectionSource, list[tuple[date, dict[str, Any]]]
    ] = {source: [] for source in SOURCE_ORDER}
    for session_date in as_of_sessions:
        source_docs: dict[str, Any] = {}
        missing_sources: list[str] = []
        missing_day_sources: list[str] = []
        for source in SOURCE_ORDER:
            versions = versions_by_key.get((session_date, source), [])
            as_of_receipt = _select_receipt_version(versions, as_of_ist)
            if as_of_receipt is None:
                missing_sources.append(source.value)
                continue
            as_of_summary = _receipt_summary(
                as_of_receipt,
                as_of_ist=as_of_ist,
                decision_cutoff_ist=decision_cutoff_ist,
            )
            inventory_receipt = _select_receipt_version(versions, None)
            cutoff_receipt = (
                None
                if decision_cutoff_ist is None
                else _select_receipt_version(
                    versions, min(decision_cutoff_ist, as_of_ist)
                )
            )
            cutoff_summary = (
                None
                if cutoff_receipt is None
                else _receipt_summary(
                    cutoff_receipt,
                    as_of_ist=as_of_ist,
                    decision_cutoff_ist=decision_cutoff_ist,
                )
            )
            main_receipt = (
                cutoff_receipt if cutoff_receipt is not None else as_of_receipt
            )
            summary = _receipt_summary(
                main_receipt,
                as_of_ist=as_of_ist,
                decision_cutoff_ist=decision_cutoff_ist,
            )
            summary["as_of_report_time_receipt"] = as_of_summary
            summary["latest_inventory_receipt"] = (
                None
                if inventory_receipt is None
                else _receipt_summary(
                    inventory_receipt,
                    as_of_ist=as_of_ist,
                    decision_cutoff_ist=decision_cutoff_ist,
                )
            )
            summary["as_of_requested_cutoff_receipt"] = cutoff_summary
            if decision_cutoff_ist is None:
                summary["timing_eligible_at_report_cutoff"] = None
            elif cutoff_summary is None:
                summary["timing_eligible_at_report_cutoff"] = False
            else:
                summary["timing_eligible_at_report_cutoff"] = cutoff_summary[
                    "timing_eligible_at_report_cutoff"
                ]
            source_docs[source.value] = summary
            per_source_session_summaries[source].append((session_date, summary))
            if summary["missing_day"] is True:
                missing_day_sources.append(source.value)
        session_docs.append(
            {
                "session": session_date.isoformat(),
                "snapshot_count": visible_sessions_snapshots[session_date],
                "missing_receipt_sources": missing_sources,
                "missing_day_sources": sorted(missing_day_sources),
                "sources": source_docs,
            }
        )
    source_summaries = {
        source: _summarize_receipts(
            source,
            per_source_session_summaries[source],
            all_sessions=as_of_sessions,
            evidence_basis="PERSISTED_VERIFIED_MANIFESTS",
        )
        for source in SOURCE_ORDER
    }
    inventory_per_source: dict[CollectionSource, list[tuple[date, dict[str, Any]]]] = {
        source: [] for source in SOURCE_ORDER
    }
    for session_date in inventory_sessions:
        for source in SOURCE_ORDER:
            versions = versions_by_key.get((session_date, source), [])
            receipt = _select_receipt_version(versions, None)
            if receipt is None:
                continue
            inventory_per_source[source].append(
                (
                    session_date,
                    _receipt_summary(
                        receipt,
                        as_of_ist=as_of_ist,
                        decision_cutoff_ist=decision_cutoff_ist,
                    ),
                )
            )
    inventory_source_summaries = {
        source: _summarize_receipts(
            source,
            inventory_per_source[source],
            all_sessions=inventory_sessions,
            evidence_basis="PERSISTED_VERIFIED_MANIFESTS_LATEST_INVENTORY",
        )
        for source in SOURCE_ORDER
    }
    cutoff_source_summaries: dict[CollectionSource, dict[str, Any]] = {}
    if decision_cutoff_ist is not None:
        cutoff_per_source: dict[CollectionSource, list[tuple[date, dict[str, Any]]]] = {
            source: [] for source in SOURCE_ORDER
        }
        for session_date in cutoff_sessions:
            for source in SOURCE_ORDER:
                versions = versions_by_key.get((session_date, source), [])
                receipt = _select_receipt_version(versions, decision_cutoff_ist)
                if receipt is None:
                    continue
                cutoff_per_source[source].append(
                    (
                        session_date,
                        _receipt_summary(
                            receipt,
                            as_of_ist=as_of_ist,
                            decision_cutoff_ist=decision_cutoff_ist,
                        ),
                    )
                )
        cutoff_source_summaries = {
            source: _summarize_receipts(
                source,
                cutoff_per_source[source],
                all_sessions=cutoff_sessions,
                evidence_basis=("PERSISTED_VERIFIED_MANIFESTS_AS_OF_REQUESTED_CUTOFF"),
            )
            for source in SOURCE_ORDER
        }
    document: dict[str, Any] = {
        "storage_root_label": storage_root_label,
        "as_of_report_time_ist": as_of_ist.isoformat(),
        "requested_decision_cutoff_ist": (
            None if decision_cutoff_ist is None else decision_cutoff_ist.isoformat()
        ),
        "storage_root_exists": root_exists,
        "manifest_pattern": COVERAGE_MANIFEST_PATTERN,
        "coverage_snapshot_count": len(snapshots),
        "verified_coverage_snapshot_count": len(snapshots),
        "coverage_manifest_sha256": {
            snapshot.manifest_relative_path: snapshot.manifest_sha256
            for snapshot in snapshots
        },
        "verified_source_artifact_count": len(artifacts),
        "verified_source_artifact_paths": sorted(artifacts),
        "duplicate_session_snapshot_count": sum(
            max(0, count - 1) for count in sessions_snapshots.values()
        ),
        "distinct_session_count": len(as_of_sessions),
        "first_session": (as_of_sessions[0].isoformat() if as_of_sessions else None),
        "last_session": as_of_sessions[-1].isoformat() if as_of_sessions else None,
        "session_gap_analysis": (
            "OBSERVED_SESSION_RANGE_ONLY_OFFICIAL_CALENDAR_NOT_SUPPLIED"
        ),
        "sessions": session_docs,
        "sources": {source.value: source_summaries[source] for source in SOURCE_ORDER},
        "latest_inventory": {
            "distinct_session_count": len(inventory_sessions),
            "sources": {
                source.value: inventory_source_summaries[source]
                for source in SOURCE_ORDER
            },
        },
        "as_of_requested_cutoff": (
            None
            if decision_cutoff_ist is None
            else {
                "decision_cutoff_ist": decision_cutoff_ist.isoformat(),
                "distinct_session_count": len(cutoff_sessions),
                "sources": {
                    source.value: cutoff_source_summaries[source]
                    for source in SOURCE_ORDER
                },
            }
        ),
    }
    return document, source_summaries


def _parse_published_receipts(  # noqa: C901 - explicit public summary validation
    path: Path,
) -> dict[str, Any]:
    body = _read_regular_file(path, "PUBLISHED_RECEIPTS_MISSING")
    document = _parse_json_object(body, "MALFORMED_PUBLISHED_RECEIPTS")
    code = "INVALID_PUBLISHED_RECEIPTS"
    if _field(document, "schema", code) != ORTHOGONAL_PUBLISHED_RECEIPTS_SCHEMA:
        raise OrthogonalCoverageError(code)
    note = _optional_safe_public_text(_field(document, "note", code), code)
    evidence_raw = _field(document, "evidence", code)
    if not isinstance(evidence_raw, list):
        raise OrthogonalCoverageError(code)
    verifications_raw = _field(document, "readonly_verifications", code)
    if not isinstance(verifications_raw, list):
        raise OrthogonalCoverageError(code)
    evidence: list[dict[str, Any]] = []
    for item in cast(list[object], evidence_raw):
        entry = _require_mapping(item, code)
        if _field(entry, "evidence_kind", code) != PUBLISHED_EVIDENCE_KIND:
            raise OrthogonalCoverageError(code)
        if _field(entry, "verification", code) != PUBLISHED_VERIFICATION:
            raise OrthogonalCoverageError(code)
        evidence_id = _require_identifier(
            _field(entry, "evidence_id", code), code, max_len=128
        )
        url = _require_issue_provenance_url(_field(entry, "provenance_url", code), code)
        recorded_at = _parse_datetime(_field(entry, "recorded_at_utc", code), code)
        session = _parse_date(_field(entry, "session", code), code)
        entry_note = _optional_safe_public_text(_field(entry, "note", code), code)
        sources_raw = _field(entry, "sources", code)
        if not isinstance(sources_raw, list) or not sources_raw:
            raise OrthogonalCoverageError(code)
        receipts: list[SourceCollectionReceipt] = []
        seen: set[CollectionSource] = set()
        for source_item in cast(list[object], sources_raw):
            source_doc = _require_mapping(source_item, code)
            if _field(source_doc, "session", code) != session.isoformat():
                raise OrthogonalCoverageError(code)
            receipt = _parse_receipt(source_doc, session)
            if receipt.artifact_manifest_path is not None:
                raise OrthogonalCoverageError(code)
            if receipt.source in seen:
                raise OrthogonalCoverageError("DUPLICATE_PUBLISHED_SOURCE_RECEIPT")
            seen.add(receipt.source)
            receipts.append(receipt)
        evidence.append(
            {
                "evidence_id": evidence_id,
                "evidence_kind": PUBLISHED_EVIDENCE_KIND,
                "verification": PUBLISHED_VERIFICATION,
                "provenance_url": url,
                "recorded_at_utc": recorded_at.isoformat(),
                "session": session.isoformat(),
                "note": entry_note,
                "receipts": receipts,
            }
        )
    verifications: list[dict[str, Any]] = []
    for item in cast(list[object], verifications_raw):
        entry = _require_mapping(item, code)
        url = _require_issue_provenance_url(_field(entry, "provenance_url", code), code)
        source_statuses_raw = _field(entry, "source_statuses", code)
        if not isinstance(source_statuses_raw, list):
            raise OrthogonalCoverageError(code)
        source_statuses: list[dict[str, Any]] = []
        for status_item in cast(list[object], source_statuses_raw):
            status_doc = _require_mapping(status_item, code)
            source = CollectionSource(
                _require_text(_field(status_doc, "source", code), code)
            )
            status = CollectionStatus(
                _require_text(_field(status_doc, "status", code), code)
            )
            row_count_raw = _field(status_doc, "row_count", code)
            row_count = (
                None if row_count_raw is None else _require_int(row_count_raw, code)
            )
            source_statuses.append(
                {
                    "source": source.value,
                    "status": status.value,
                    "row_count": row_count,
                }
            )
        verifications.append(
            {
                "evidence_id": _require_identifier(
                    _field(entry, "evidence_id", code), code, max_len=128
                ),
                "provenance_url": url,
                "recorded_at_utc": _parse_datetime(
                    _field(entry, "recorded_at_utc", code), code
                ).isoformat(),
                "session": _parse_date(
                    _field(entry, "session", code), code
                ).isoformat(),
                "description": _require_safe_public_text(
                    _field(entry, "description", code), code, max_len=500
                ),
                "source_statuses": source_statuses,
            }
        )
    return {
        "input_sha256": _sha256_hex(body),
        "note": note,
        "evidence": evidence,
        "readonly_verifications": verifications,
    }


def _summarize_published_receipts(
    parsed: dict[str, Any] | None,
    *,
    as_of_ist: datetime,
    decision_cutoff_ist: datetime | None,
) -> tuple[dict[str, Any], dict[CollectionSource, dict[str, Any]]]:
    if parsed is None:
        return (
            {
                "present": False,
                "verification": PUBLISHED_VERIFICATION,
                "input_sha256": None,
                "note": "No sanitized published-receipt summary supplied.",
                "evidence": [],
                "sessions": [],
                "readonly_verifications": [],
            },
            {},
        )
    evidence = cast(list[dict[str, Any]], parsed["evidence"])
    latest: dict[
        tuple[date, CollectionSource], tuple[datetime, str, SourceCollectionReceipt]
    ] = {}
    sessions_seen: set[date] = set()
    evidence_docs: list[dict[str, Any]] = []
    for entry in evidence:
        session = date.fromisoformat(cast(str, entry["session"]))
        recorded = _parse_datetime(
            cast(str, entry["recorded_at_utc"]), "INVALID_PUBLISHED_RECEIPTS"
        )
        sessions_seen.add(session)
        source_docs: dict[str, Any] = {}
        for receipt in cast(list[SourceCollectionReceipt], entry["receipts"]):
            summary = _receipt_summary(
                receipt,
                as_of_ist=as_of_ist,
                decision_cutoff_ist=decision_cutoff_ist,
            )
            source_docs[receipt.source.value] = summary
            key = (session, receipt.source)
            previous = latest.get(key)
            if previous is None or (recorded, cast(str, entry["evidence_id"])) >= (
                previous[0],
                previous[1],
            ):
                latest[key] = (recorded, cast(str, entry["evidence_id"]), receipt)
        evidence_docs.append(
            {
                "evidence_id": entry["evidence_id"],
                "evidence_kind": entry["evidence_kind"],
                "verification": entry["verification"],
                "provenance_url": entry["provenance_url"],
                "recorded_at_utc": entry["recorded_at_utc"],
                "session": entry["session"],
                "note": entry["note"],
                "sources": source_docs,
            }
        )
    sessions = sorted(sessions_seen)
    per_source: dict[CollectionSource, list[tuple[date, dict[str, Any]]]] = {
        source: [] for source in SOURCE_ORDER
    }
    session_docs: list[dict[str, Any]] = []
    for session_date in sessions:
        source_docs = {}
        missing_sources: list[str] = []
        for source in SOURCE_ORDER:
            entry = latest.get((session_date, source))
            if entry is None:
                missing_sources.append(source.value)
                continue
            summary = _receipt_summary(
                entry[2],
                as_of_ist=as_of_ist,
                decision_cutoff_ist=decision_cutoff_ist,
            )
            source_docs[source.value] = summary
            per_source[source].append((session_date, summary))
        session_docs.append(
            {
                "session": session_date.isoformat(),
                "evidence_ids": [
                    doc["evidence_id"]
                    for doc in evidence_docs
                    if doc["session"] == session_date.isoformat()
                ],
                "missing_receipt_sources": missing_sources,
                "sources": source_docs,
            }
        )
    source_summaries = {
        source: _summarize_receipts(
            source,
            per_source[source],
            all_sessions=sessions,
            evidence_basis="PUBLISHED_PUBLIC_ISSUE_COMMENT_SUMMARY_NOT_HASH_VERIFIED",
        )
        for source in SOURCE_ORDER
    }
    document: dict[str, Any] = {
        "present": True,
        "verification": PUBLISHED_VERIFICATION,
        "input_sha256": parsed["input_sha256"],
        "note": parsed["note"],
        "evidence": evidence_docs,
        "sessions": session_docs,
        "readonly_verifications": parsed["readonly_verifications"],
        "sources": {source.value: source_summaries[source] for source in SOURCE_ORDER},
    }
    return document, source_summaries


def _probe_report_document(
    parsed: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if parsed is None:
        return {
            "present": False,
            "verification": "NO_PROBE_SUMMARY_SUPPLIED",
            "input_sha256": None,
            "probed_at_ist": None,
            "max_requests": None,
            "network_requests_made": 0,
            "samples": [],
            "derived_depth": {},
            "samples_skipped_due_to_request_budget": 0,
        }
    return {
        "present": True,
        "verification": PROBE_RECEIPT_VERIFICATION,
        "input_sha256": parsed["input_sha256"],
        "probed_at_ist": parsed["probed_at_ist"],
        "max_requests": parsed["max_requests"],
        "network_requests_made": parsed["network_requests_made"],
        "samples": parsed["samples"],
        "derived_depth": parsed["derived_depth"],
        "samples_skipped_due_to_request_budget": parsed[
            "samples_skipped_due_to_request_budget"
        ],
    }


def _probe_samples_for_source(
    probe_parsed: Mapping[str, Any] | None, source: CollectionSource
) -> list[dict[str, Any]]:
    if probe_parsed is None:
        return []
    raw_samples = cast(list[dict[str, Any]], probe_parsed["samples"])
    return [sample for sample in raw_samples if sample["source_id"] == source.value]


def _planned_probe_sample_count(source: CollectionSource) -> int:
    return sum(1 for sample in _DEFAULT_PROBE_PLAN if sample.source is source)


def _probe_evidence_for_source(
    probe_parsed: Mapping[str, Any] | None,
    source: CollectionSource,
    samples: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    if probe_parsed is None:
        return None
    derived_map = cast(Mapping[str, dict[str, Any]], probe_parsed["derived_depth"])
    derived = derived_map.get(source.value)
    if derived is None:
        if samples:
            raise OrthogonalCoverageError("INVALID_PROBE_SUMMARY")
        derived = {
            "source_id": source.value,
            "sample_count": 0,
            "outcome_counts": dict.fromkeys(_PROBE_OUTCOMES, 0),
            "earliest_available_sample": None,
            "latest_available_sample": None,
            "boundary": None,
            "caution": SPARSE_SAMPLES_CAUTION,
        }
    skipped_samples_count = max(0, _planned_probe_sample_count(source) - len(samples))
    return {
        "present": True,
        "input_sha256": probe_parsed["input_sha256"],
        "probed_at_ist": probe_parsed["probed_at_ist"],
        "sample_count": derived["sample_count"],
        "skipped_samples_count": skipped_samples_count,
        "outcome_counts": derived["outcome_counts"],
        "earliest_available_sample": derived["earliest_available_sample"],
        "latest_available_sample": derived["latest_available_sample"],
        "boundary": derived["boundary"],
        "caution": derived["caution"],
        "samples": list(samples),
    }


def _probe_outcome_summary(derived: Mapping[str, Any]) -> str:
    counts = cast(Mapping[str, int], derived["outcome_counts"])
    return ", ".join(
        f"{outcome}={counts.get(outcome, 0)}" for outcome in _PROBE_OUTCOMES
    )


def _probe_samples_summary(samples: Sequence[Mapping[str, Any]]) -> str:
    return ", ".join(
        "{label}:{outcome}(rows={rows})".format(
            label=_probe_sample_label_from_doc(sample),
            outcome=sample["outcome"],
            rows=sample["row_count"],
        )
        for sample in samples
    )


def _fred_window_document(sample: Mapping[str, Any], *, role: str) -> dict[str, Any]:
    expected_bounds = _FRED_WINDOW_BOUNDS.get(role)
    if expected_bounds is None:
        raise OrthogonalCoverageError("INVALID_PROBE_SUMMARY")
    if (
        sample.get("window_start") != expected_bounds[0]
        or sample.get("window_end") != expected_bounds[1]
    ):
        raise OrthogonalCoverageError("INVALID_PROBE_SUMMARY")
    available = (
        sample["outcome"] == "AVAILABLE_PARSED" and cast(int, sample["row_count"]) > 0
    )
    if role == "historical":
        note = (
            "Historical-window rows parsed at probe time; FRED CSV is latest-vintage "
            "only with no ALFRED real-time vintages and source_published_at is absent, "
            "so causal historical backtests remain DEFERRED_DATA_GAP/prospective-only."
            if available
            else "No parsed observations were available for the historical window at "
            "probe time; missing observation dates are recorded only as missing "
            "observation dates and never infer publication."
        )
    else:
        note = (
            "Parsed rows were returned for the recent window at probe time; this records "
            "probe-time archive availability only and never establishes publication timing."
            if available
            else "No parsed observations were available for the recent window at probe "
            "time; missing observation dates are recorded only as missing observation "
            "dates and never imply when or whether a later publication occurred."
        )
    return {
        "role": role,
        "window_start": sample["window_start"],
        "window_end": sample["window_end"],
        "outcome": sample["outcome"],
        "http_status": sample["http_status"],
        "row_count": sample["row_count"],
        "reason_code": sample["reason_code"],
        "available_at_probe_time": available,
        "status": (
            "AVAILABLE_PARSED_ROWS_AT_PROBE_TIME"
            if available
            else "NO_PARSED_ROWS_AT_PROBE_TIME"
        ),
        "note": note,
    }


def _matching_fred_window_sample(
    samples: Sequence[Mapping[str, Any]], *, role: str
) -> Mapping[str, Any] | None:
    expected_start, expected_end = _FRED_WINDOW_BOUNDS[role]
    matches = [
        sample
        for sample in samples
        if sample.get("window_start") == expected_start
        and sample.get("window_end") == expected_end
    ]
    if len(matches) > 1:
        raise OrthogonalCoverageError("INVALID_PROBE_SUMMARY")
    return matches[0] if matches else None


def _not_probed_fred_window_document(*, role: str) -> dict[str, Any]:
    expected_start, expected_end = _FRED_WINDOW_BOUNDS[role]
    return {
        "role": role,
        "window_start": expected_start,
        "window_end": expected_end,
        "outcome": "NOT_PROBED",
        "http_status": None,
        "row_count": None,
        "reason_code": "NOT_PROBED",
        "available_at_probe_time": None,
        "status": "NOT_PROBED",
        "note": (
            f"{role.capitalize()} FRED window {expected_start}..{expected_end} was not "
            "probed (skipped due to request budget or not included in probe plan); no "
            "probe-time availability is claimed."
        ),
    }


def _probe_skipped_caution(skipped_samples_count: int) -> str | None:
    if skipped_samples_count <= 0:
        return None
    return (
        f"{skipped_samples_count} planned sample(s) for this source were not probed "
        "(skipped due to request budget or not included in probe plan)."
    )


def _historical_depth_and_limitations(  # noqa: C901 - explicit per-source feasibility
    source: CollectionSource,
    probe_parsed: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], list[str]]:
    metadata = _SOURCE_METADATA[source]
    limitations = list(metadata.known_limitations)
    if source not in _PROBEABLE_SOURCES:
        cautions = [
            "Historical as-published depth is prospective-snapshot-only and "
            "DEFERRED_DATA_GAP; no historical archive probe applies.",
            f"Sparse/archive caution: {SPARSE_SAMPLES_CAUTION}.",
        ]
        return (
            {
                "status": metadata.historical_depth_status,
                "evidence": metadata.historical_evidence,
                "causal_historical_backtest_status": "DEFERRED_DATA_GAP",
                "prospective_only": True,
                "deferred_data_gap": True,
                "historical_backtest_claim_allowed": False,
                "cautions": cautions,
                "probe_evidence": None,
            },
            limitations,
        )
    samples = _probe_samples_for_source(probe_parsed, source)
    probe_evidence = _probe_evidence_for_source(probe_parsed, source, samples)
    if probe_parsed is None or probe_evidence is None:
        return (
            {
                "status": "UNKNOWN_NOT_PROBED",
                "evidence": metadata.historical_evidence,
                "causal_historical_backtest_status": "DEFERRED_DATA_GAP_UNPROBED",
                "prospective_only": True,
                "deferred_data_gap": True,
                "historical_backtest_claim_allowed": False,
                "cautions": [
                    "No bounded official archive-depth probe evidence exists for this source."
                ],
                "probe_evidence": None,
            },
            limitations,
        )
    skipped_samples_count = cast(int, probe_evidence["skipped_samples_count"])
    skip_caution = _probe_skipped_caution(skipped_samples_count)
    derived_map = cast(Mapping[str, dict[str, Any]], probe_parsed["derived_depth"])
    derived = derived_map.get(source.value)
    if derived is None:
        derived = {
            "source_id": source.value,
            "sample_count": 0,
            "outcome_counts": dict.fromkeys(_PROBE_OUTCOMES, 0),
            "earliest_available_sample": None,
            "latest_available_sample": None,
            "boundary": None,
            "caution": SPARSE_SAMPLES_CAUTION,
        }
    counts = cast(Mapping[str, int], derived["outcome_counts"])
    outcome_text = _probe_outcome_summary(derived)
    sample_text = _probe_samples_summary(samples)
    if samples:
        base_evidence = (
            f"Bounded official probe at {probe_parsed['probed_at_ist']} sampled "
            f"{derived['sample_count']} item(s): {outcome_text}; samples "
            f"[{sample_text}]. Caution: {SPARSE_SAMPLES_CAUTION}."
        )
    else:
        base_evidence = (
            f"Bounded official probe at {probe_parsed['probed_at_ist']} included no "
            f"samples for {source.value}; {skipped_samples_count} planned sample(s) "
            "were not probed (skipped due to request budget or not included in probe "
            f"plan). Caution: {SPARSE_SAMPLES_CAUTION}."
        )
    if (
        not samples
        and source is not CollectionSource.USD_INR_REFERENCE
        and source is not CollectionSource.BRENT_CRUDE
    ):
        cautions = [SPARSE_SAMPLES_CAUTION]
        if skip_caution is not None:
            cautions.append(skip_caution)
            limitations.append(skip_caution)
        return (
            {
                "status": "UNKNOWN_NOT_PROBED",
                "evidence": base_evidence,
                "causal_historical_backtest_status": "DEFERRED_DATA_GAP_UNPROBED",
                "prospective_only": True,
                "deferred_data_gap": True,
                "historical_backtest_claim_allowed": False,
                "cautions": cautions,
                "probe_evidence": probe_evidence,
            },
            limitations,
        )
    if source is CollectionSource.NSE_SEC_BHAVDATA_FULL:
        earliest = derived["earliest_available_sample"]
        boundary_raw: Any = derived["boundary"]
        boundary_table: Mapping[str, Any] | None = (
            cast(Mapping[str, Any], boundary_raw)
            if isinstance(boundary_raw, Mapping)
            else None
        )
        if counts.get("AVAILABLE_PARSED", 0) > 0 and boundary_table is not None:
            status = "PARTIAL_ARCHIVE_DEPTH_DEFERRED_DATA_GAP_PRE_BOUNDARY"
            causal_status = "DEFERRED_DATA_GAP_PRE_BOUNDARY_HISTORICAL_BACKTEST_BLOCKED"
        elif counts.get("AVAILABLE_PARSED", 0) > 0:
            status = "ARCHIVE_AVAILABLE_SAMPLED_CROSSCHECK_REQUIRED"
            causal_status = "RETROSPECTIVE_ARCHIVE_SAMPLED_ONLY_NOT_CONTINUOUS_PROOF"
        else:
            status = "ARCHIVE_UNAVAILABLE_AT_PROBED_DATES_DEFERRED_DATA_GAP"
            causal_status = "DEFERRED_DATA_GAP"
        cautions = [
            SPARSE_SAMPLES_CAUTION,
            "Full 2015-2026 sec_bhavdata_full historical backtest is blocked when "
            "pre-boundary samples are NOT_FOUND; cross-check only where both layouts exist.",
        ]
        if skip_caution is not None:
            cautions.append(skip_caution)
            limitations.append(skip_caution)
        evidence = base_evidence
        if boundary_table is not None:
            boundary_text = (
                "between_last_404_sample_and_first_200_sample"
                f"(last_not_found={boundary_table['last_not_found_sample']}, "
                f"first_available={boundary_table['first_available_sample']})"
            )
            evidence += (
                f" Boundary is {boundary_text}, not an inferred exact boundary date."
            )
            cautions.append(f"Archive boundary is {boundary_text}, not an exact date.")
            limitations.append(
                "Bounded official archive probe sampled NOT_FOUND before first "
                f"AVAILABLE_PARSED sec_bhavdata_full sample; full 2015-2026 historical "
                f"backtest is blocked ({status}); boundary is {boundary_text} rather "
                "than an exact date; cross-check only where both layouts exist; sparse "
                f"samples are {SPARSE_SAMPLES_CAUTION}."
            )
        elif earliest is not None:
            limitations.append(
                "Bounded official archive probe parsed sampled sec_bhavdata_full "
                f"sessions ({outcome_text}); sparse samples are {SPARSE_SAMPLES_CAUTION} "
                "and full 2015-2026 historical backtest still requires layout cross-checks."
            )
        else:
            limitations.append(
                "Bounded official archive probe found no AVAILABLE_PARSED "
                f"sec_bhavdata_full sample ({outcome_text}); historical backtest is blocked."
            )
        return (
            {
                "status": status,
                "evidence": evidence,
                "causal_historical_backtest_status": causal_status,
                "prospective_only": False,
                "deferred_data_gap": "DEFERRED_DATA_GAP" in status,
                "historical_backtest_claim_allowed": False,
                "cautions": cautions,
                "probe_evidence": probe_evidence,
            },
            limitations,
        )
    if source is CollectionSource.NSE_MTO_DELIVERY:
        available = counts.get("AVAILABLE_PARSED", 0) > 0
        status = (
            "ARCHIVE_AVAILABLE_SAMPLED_PROSPECTIVE_CUTOFF_CAVEATS"
            if available
            else "ARCHIVE_UNAVAILABLE_AT_PROBED_DATES_DEFERRED_DATA_GAP"
        )
        causal_status = (
            "ARCHIVE_AVAILABILITY_ONLY_NOT_CONTEMPORANEOUS_PROSPECTIVE_CUTOFF_CAVEATS"
            if available
            else "DEFERRED_DATA_GAP"
        )
        cautions = [
            SPARSE_SAMPLES_CAUTION,
            "Cross-check against sec_bhavdata_full required on overlapping layout; "
            "common exchange origin noted.",
            "MTO publication time after close means an intraday-close t signal cannot "
            "use day t MTO; the late-feed rule uses t-1 uniformly, and no publication "
            "proof exists, so this is descriptive only.",
            "Historical depth is archive availability, NOT contemporaneous capture receipts.",
        ]
        if skip_caution is not None:
            cautions.append(skip_caution)
        limitations.extend(
            [
                "Historical depth is archive availability, NOT contemporaneous capture receipts.",
                "Required cross-check against sec_bhavdata_full on the overlapping layout; "
                "the common exchange origin is noted.",
                "MTO publication time after close means an intraday-close t signal cannot "
                "use day t MTO; the late-feed rule uses t-1 uniformly and no publication "
                "proof exists (descriptive only).",
                f"Bounded official MTO probe outcomes: {outcome_text}; sparse samples "
                f"are {SPARSE_SAMPLES_CAUTION}.",
            ]
        )
        if skip_caution is not None:
            limitations.append(skip_caution)
        return (
            {
                "status": status,
                "evidence": base_evidence,
                "causal_historical_backtest_status": causal_status,
                "prospective_only": True,
                "deferred_data_gap": "DEFERRED_DATA_GAP" in status,
                "historical_backtest_claim_allowed": False,
                "cautions": cautions,
                "probe_evidence": probe_evidence,
            },
            limitations,
        )
    if source is CollectionSource.NSE_INDIA_VIX:
        available = counts.get("AVAILABLE_PARSED", 0) > 0
        status = (
            "ARCHIVE_AVAILABLE_SAMPLED_SESSION_ALIGNMENT_REQUIRED"
            if available
            else "ARCHIVE_UNAVAILABLE_AT_PROBED_DATES_DEFERRED_DATA_GAP"
        )
        causal_status = (
            "RETROSPECTIVE_ARCHIVE_SESSION_ALIGNMENT_REQUIRED"
            if available
            else "DEFERRED_DATA_GAP"
        )
        cautions = [
            SPARSE_SAMPLES_CAUTION,
            "Verify India VIX index row presence via the collector parser and session/"
            "calendar alignment before causal use.",
            "Retrospective archive rows are not contemporaneous capture evidence.",
        ]
        if skip_caution is not None:
            cautions.append(skip_caution)
        limitations.extend(
            [
                "India VIX archive availability was sampled with the collector parser; "
                "index-row presence, session/holiday calendar alignment and retrospective "
                "archive caveats must be verified before any causal use.",
                f"Bounded official India VIX probe outcomes: {outcome_text}; sparse "
                f"samples are {SPARSE_SAMPLES_CAUTION}.",
            ]
        )
        if skip_caution is not None:
            limitations.append(skip_caution)
        return (
            {
                "status": status,
                "evidence": base_evidence,
                "causal_historical_backtest_status": causal_status,
                "prospective_only": False,
                "deferred_data_gap": "DEFERRED_DATA_GAP" in status,
                "historical_backtest_claim_allowed": False,
                "cautions": cautions,
                "probe_evidence": probe_evidence,
            },
            limitations,
        )
    historical_sample = _matching_fred_window_sample(samples, role="historical")
    recent_sample = _matching_fred_window_sample(samples, role="recent")
    historical_doc = (
        _not_probed_fred_window_document(role="historical")
        if historical_sample is None
        else _fred_window_document(historical_sample, role="historical")
    )
    recent_doc = (
        _not_probed_fred_window_document(role="recent")
        if recent_sample is None
        else _fred_window_document(recent_sample, role="recent")
    )
    historical_probed = historical_doc["status"] != "NOT_PROBED"
    recent_probed = recent_doc["status"] != "NOT_PROBED"
    historical_available = historical_doc["available_at_probe_time"] is True
    recent_available = recent_doc["available_at_probe_time"] is True
    if not historical_probed:
        status = "UNKNOWN_NOT_PROBED"
        causal_status = "DEFERRED_DATA_GAP_UNPROBED"
    elif historical_available:
        status = "ARCHIVE_ROWS_AVAILABLE_LATEST_VINTAGE_ONLY_NO_ALFRED"
        causal_status = "DEFERRED_DATA_GAP_LATEST_VINTAGE_ONLY_NO_ALFRED"
    else:
        status = "ARCHIVE_ROWS_UNAVAILABLE_AT_PROBED_WINDOWS_DEFERRED_DATA_GAP"
        causal_status = "DEFERRED_DATA_GAP"
    historical_window_text = (
        f"Historical window {historical_doc['window_start']}.."
        f"{historical_doc['window_end']} outcome {historical_doc['outcome']} "
        f"rows={historical_doc['row_count']}"
        if historical_probed
        else f"Historical window {historical_doc['window_start']}.."
        f"{historical_doc['window_end']} was not probed (skipped due to request budget "
        "or not included in probe plan)"
    )
    recent_window_text = (
        f"recent window {recent_doc['window_start']}..{recent_doc['window_end']} "
        f"outcome {recent_doc['outcome']} rows={recent_doc['row_count']} "
        f"(available_at_probe_time={str(recent_available).lower()})"
        if recent_probed
        else f"recent window {recent_doc['window_start']}..{recent_doc['window_end']} "
        "was not probed (skipped due to request budget or not included in probe plan)"
    )
    evidence = (
        f"{base_evidence} {historical_window_text}; {recent_window_text}. FRED CSV is "
        "latest-vintage only with no ALFRED real-time vintages and source_published_at "
        "is absent; causal historical backtests remain DEFERRED_DATA_GAP/prospective-only."
    )
    cautions = [
        SPARSE_SAMPLES_CAUTION,
        "FRED CSV is latest-vintage only; no ALFRED real-time vintage history and "
        "source_published_at is absent.",
        "Causal historical backtests remain DEFERRED_DATA_GAP/prospective_only.",
        "Missing observation dates are recorded only as missing observation dates and "
        "never infer when or whether publication occurred.",
    ]
    if skip_caution is not None:
        cautions.append(skip_caution)
    if historical_probed:
        if historical_available:
            limitations.append(
                "Bounded official FRED probe parsed historical-window rows "
                f"({historical_doc['window_start']}..{historical_doc['window_end']}); latest "
                "vintage only, no ALFRED real-time vintages, source_published_at absent, and "
                "causal historical backtests remain DEFERRED_DATA_GAP/prospective-only."
            )
    else:
        limitations.append(
            "Bounded official FRED probe historical window "
            f"{historical_doc['window_start']}..{historical_doc['window_end']} was not "
            "probed (skipped due to request budget or not included in probe plan); "
            "historical archive depth remains UNKNOWN_NOT_PROBED and causal historical "
            "backtests remain blocked."
        )
    if recent_probed:
        limitations.append(
            f"Bounded official FRED probe recent window "
            f"{recent_doc['window_start']}..{recent_doc['window_end']} at probe time "
            f"returned {recent_doc['outcome']} with {recent_doc['row_count']} parsed row(s) "
            f"(available_at_probe_time={str(recent_available).lower()}); missing observation "
            "dates are recorded only as missing observation dates and never infer when or "
            "whether a later publication occurred."
        )
    else:
        limitations.append(
            "Bounded official FRED probe recent window "
            f"{recent_doc['window_start']}..{recent_doc['window_end']} was not probed "
            "(skipped due to request budget or not included in probe plan); recent-window "
            "availability at probe time is unknown and missing observation dates are never "
            "inferred from another sample."
        )
    if skip_caution is not None:
        limitations.append(skip_caution)
    return (
        {
            "status": status,
            "evidence": evidence,
            "causal_historical_backtest_status": causal_status,
            "prospective_only": True,
            "deferred_data_gap": True,
            "latest_vintage_only_no_alfred": True,
            "historical_backtest_claim_allowed": False,
            "historical_window": historical_doc,
            "recent_window": recent_doc,
            "cautions": cautions,
            "probe_evidence": probe_evidence,
        },
        limitations,
    )


def _source_report(
    persisted_sources: Mapping[CollectionSource, dict[str, Any]],
    published_sources: Mapping[CollectionSource, dict[str, Any]],
    published_present: bool,
    *,
    probe_parsed: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], dict[CollectionSource, dict[str, Any]]]:
    report: dict[str, Any] = {}
    historical_depths: dict[CollectionSource, dict[str, Any]] = {}
    for source in SOURCE_ORDER:
        metadata = _SOURCE_METADATA[source]
        historical_depth, limitations = _historical_depth_and_limitations(
            source, probe_parsed
        )
        historical_depths[source] = historical_depth
        report[source.value] = {
            "source": source.value,
            "display_name": metadata.display_name,
            "official_scope": metadata.official_scope,
            "source_rule": metadata.source_rule,
            "source_terms_note": metadata.source_terms_note,
            "terms_url": metadata.terms_url,
            "historical_depth": historical_depth,
            "known_limitations": limitations,
            "delivery_01_source": source in DELIVERY_01_SOURCES,
            "persisted_store": persisted_sources[source],
            "published_public_receipts": (
                published_sources.get(source) if published_present else None
            ),
        }
    return report, historical_depths


def _delivery_01_readiness(  # noqa: C901 - explicit gate/evidence separation
    persisted_doc: Mapping[str, Any],
    published_doc: Mapping[str, Any],
    *,
    decision_cutoff_ist: datetime | None,
    historical_depths: Mapping[CollectionSource, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    persisted_sessions = cast(list[dict[str, Any]], persisted_doc["sessions"])
    both_collected: list[str] = []
    both_usable_as_of: list[str] = []
    both_stored_decision: list[str] = []
    both_report_cutoff: list[str] = []
    both_after_close: list[str] = []
    for session_doc in persisted_sessions:
        sources = cast(dict[str, Any], session_doc["sources"])
        delivery_receipts = [
            sources.get(source.value) for source in DELIVERY_01_SOURCES
        ]
        if any(item is None for item in delivery_receipts):
            continue
        if all(
            cast(dict[str, Any], item)["status"] == CollectionStatus.COLLECTED.value
            for item in delivery_receipts
        ):
            both_collected.append(cast(str, session_doc["session"]))
        if all(
            cast(dict[str, Any], item)["usable_as_of_report_time"] is True
            for item in delivery_receipts
        ):
            both_usable_as_of.append(cast(str, session_doc["session"]))
        stored_cutoffs = [
            cast(dict[str, Any], item)["decision_cutoff_ist"]
            for item in delivery_receipts
        ]
        if (
            all(
                cast(dict[str, Any], item)["usable_for_stored_decision"] is True
                for item in delivery_receipts
            )
            and stored_cutoffs[0] is not None
            and all(cutoff == stored_cutoffs[0] for cutoff in stored_cutoffs)
        ):
            both_stored_decision.append(cast(str, session_doc["session"]))
        cutoff_receipts = [
            cast(dict[str, Any], item).get("as_of_requested_cutoff_receipt")
            for item in delivery_receipts
        ]
        if (
            decision_cutoff_ist is not None
            and all(isinstance(item, Mapping) for item in cutoff_receipts)
            and all(
                cast(dict[str, Any], item)["timing_eligible_at_report_cutoff"] is True
                for item in cutoff_receipts
                if item is not None
            )
        ):
            both_report_cutoff.append(cast(str, session_doc["session"]))
        if all(
            cast(dict[str, Any], item)["first_usable_after_session_1530_ist"] is True
            for item in delivery_receipts
        ):
            both_after_close.append(cast(str, session_doc["session"]))
    public_both_collected: list[str] = []
    public_after_close: list[str] = []
    public_stored_decision: list[str] = []
    for session_doc in cast(list[dict[str, Any]], published_doc["sessions"]):
        sources = cast(dict[str, Any], session_doc["sources"])
        receipts = [sources.get(source.value) for source in DELIVERY_01_SOURCES]
        if any(item is None for item in receipts):
            continue
        if all(
            cast(dict[str, Any], item)["status"] == CollectionStatus.COLLECTED.value
            for item in receipts
        ):
            public_both_collected.append(cast(str, session_doc["session"]))
        if all(
            cast(dict[str, Any], item)["first_usable_after_session_1530_ist"] is True
            for item in receipts
        ):
            public_after_close.append(cast(str, session_doc["session"]))
        public_stored_cutoffs = [
            cast(dict[str, Any], item)["decision_cutoff_ist"] for item in receipts
        ]
        if (
            all(
                cast(dict[str, Any], item)["usable_for_stored_decision"] is True
                for item in receipts
            )
            and public_stored_cutoffs[0] is not None
            and all(
                cutoff == public_stored_cutoffs[0] for cutoff in public_stored_cutoffs
            )
        ):
            public_stored_decision.append(cast(str, session_doc["session"]))
    gate_met = False
    if len(both_usable_as_of) >= DELIVERY_01_MIN_ELIGIBLE_SESSIONS_FOR_FLOOR:
        gate_reason = (
            "REQUIRES_OFFICIAL_SESSION_CALENDAR_HALF_AND_MATCHED_EVENING_EVALUATION"
        )
    else:
        gate_reason = "INSUFFICIENT_PERSISTED_PROSPECTIVE_HISTORY"
    sec_depth = (
        None
        if historical_depths is None
        else historical_depths.get(CollectionSource.NSE_SEC_BHAVDATA_FULL)
    )
    mto_depth = (
        None
        if historical_depths is None
        else historical_depths.get(CollectionSource.NSE_MTO_DELIVERY)
    )
    if (
        isinstance(sec_depth, Mapping)
        and isinstance(mto_depth, Mapping)
        and (
            isinstance(sec_depth.get("probe_evidence"), Mapping)
            or isinstance(mto_depth.get("probe_evidence"), Mapping)
        )
    ):
        historical_archive_depth = (
            f"sec_bhavdata_full={sec_depth['status']}; "
            f"nse-mto-delivery={mto_depth['status']}"
        )
        historical_backtest_block_reason = (
            "PARTIAL_ARCHIVE_DEPTH_AND_PROSPECTIVE_CUTOFF_CAVEATS"
        )
    else:
        historical_archive_depth = "UNKNOWN_NOT_PROBED"
        historical_backtest_block_reason = "ARCHIVE_DEPTH_UNPROBED"
    return {
        "gate": "DELIVERY-01",
        "required_usable_coverage_pct": DELIVERY_01_MIN_USABLE_COVERAGE_PCT,
        "required_matched_evenings_per_half": DELIVERY_01_MIN_MATCHED_EVENINGS_PER_HALF,
        "minimum_eligible_sessions_for_sample_floor": (
            DELIVERY_01_MIN_ELIGIBLE_SESSIONS_FOR_FLOOR
        ),
        "gate_status": "MET" if gate_met else "NOT_MET",
        "gate_reason": gate_reason,
        "historical_archive_depth": historical_archive_depth,
        "historical_archive_depth_statuses": {
            "nse-sec-bhavdata-full": (
                sec_depth["status"] if isinstance(sec_depth, Mapping) else None
            ),
            "nse-mto-delivery": (
                mto_depth["status"] if isinstance(mto_depth, Mapping) else None
            ),
        },
        "historical_backtest_claim_allowed": False,
        "historical_backtest_block_reason": historical_backtest_block_reason,
        "prospective_only": True,
        "persisted_verified": {
            "required_sources": [source.value for source in DELIVERY_01_SOURCES],
            "sessions_both_collected_count": len(both_collected),
            "sessions_both_collected": both_collected,
            "sessions_both_usable_as_of_report_time_count": len(both_usable_as_of),
            "sessions_both_usable_as_of_report_time": both_usable_as_of,
            "sessions_both_usable_for_stored_decision_count": len(both_stored_decision),
            "sessions_both_usable_for_stored_decision": both_stored_decision,
            "sessions_both_timing_eligible_at_report_cutoff": (
                both_report_cutoff if decision_cutoff_ist is not None else None
            ),
            "sessions_both_first_usable_after_session_1530_ist": both_after_close,
        },
        "usable_candidate_day_coverage_pct": None,
        "usable_candidate_day_coverage_reason": (
            "OFFICIAL_SESSION_CALENDAR_AND_CANDIDATE_DAY_DENOMINATOR_NOT_PROVIDED"
        ),
        "matched_evenings_per_half": None,
        "matched_evenings_reason": (
            "NO_PREREGISTERED_DELIVERY_STUDY_OR_MATCHED_CANDIDATE_PANEL"
        ),
        "published_public_receipt_context": {
            "hash_verified_persisted": False,
            "sessions_both_collected_count": len(public_both_collected),
            "sessions_both_collected": public_both_collected,
            "sessions_both_usable_for_stored_decision_count": len(
                public_stored_decision
            ),
            "sessions_both_first_usable_after_session_1530_ist": public_after_close,
            "can_satisfy_persisted_gate": False,
        },
    }


def _engineering_status(persisted_doc: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "collector_module_available": True,
        "persistence_supported_when_dry_run_false": True,
        "scheduled_daily_capture_present": False,
        "scheduled_daily_capture_note": (
            "No scheduler/service/script in the repository invokes the orthogonal "
            "collector; the collector CLI is manual and no scheduler change was made."
        ),
        "manual_collector_cli_available": True,
        "collector_cli_decision_cutoff_option_present": False,
        "report_tool_offline_only": True,
        "report_tool_verifies_immutable_hashes": True,
        "persisted_manifests_found": cast(
            int, persisted_doc["coverage_snapshot_count"]
        ),
        "engineering_status": "IMPLEMENTED_OFFLINE_VERIFIED",
    }


def build_orthogonal_coverage_report(  # noqa: C901 - explicit report assembly
    storage_root: Path | str,
    *,
    as_of_ist: datetime,
    decision_cutoff_ist: datetime | None = None,
    storage_root_label: str = "ORTHOGONAL_STORE",
    published_receipts_path: Path | str | None = None,
    probe_summary_path: Path | str | None = None,
    generated_at_ist: datetime | None = None,
) -> dict[str, Any]:
    """Build a deterministic offline coverage/feasibility report dictionary."""
    if as_of_ist.tzinfo is None or as_of_ist.utcoffset() is None:
        raise OrthogonalCoverageError("INVALID_REPORT_AS_OF")
    as_of = as_of_ist.astimezone(IST)
    if generated_at_ist is None:
        generated = as_of
    else:
        if generated_at_ist.tzinfo is None or generated_at_ist.utcoffset() is None:
            raise OrthogonalCoverageError("INVALID_REPORT_GENERATED_AT")
        generated = generated_at_ist.astimezone(IST)
    cutoff: datetime | None = None
    if decision_cutoff_ist is not None:
        if (
            decision_cutoff_ist.tzinfo is None
            or decision_cutoff_ist.utcoffset() is None
        ):
            raise OrthogonalCoverageError("INVALID_DECISION_CUTOFF")
        cutoff = decision_cutoff_ist.astimezone(IST)
    if (
        type(storage_root_label) is not str
        or _SAFE_LABEL.fullmatch(storage_root_label) is None
    ):
        raise OrthogonalCoverageError("INVALID_STORAGE_ROOT_LABEL")
    root = Path(storage_root)
    persisted_doc, persisted_sources = _inspect_persisted_store(
        root,
        storage_root_label=storage_root_label,
        as_of_ist=as_of,
        decision_cutoff_ist=cutoff,
    )
    published_parsed = (
        None
        if published_receipts_path is None
        else _parse_published_receipts(Path(published_receipts_path))
    )
    published_doc, published_sources = _summarize_published_receipts(
        published_parsed, as_of_ist=as_of, decision_cutoff_ist=cutoff
    )
    probe_parsed = (
        None
        if probe_summary_path is None
        else _parse_probe_summary(Path(probe_summary_path))
    )
    probe_document = _probe_report_document(probe_parsed)
    source_report, historical_depths = _source_report(
        persisted_sources,
        published_sources,
        bool(published_doc["present"]),
        probe_parsed=probe_parsed,
    )
    delivery = _delivery_01_readiness(
        persisted_doc,
        published_doc,
        decision_cutoff_ist=cutoff,
        historical_depths=historical_depths,
    )
    persisted_sessions_count = cast(int, persisted_doc["distinct_session_count"])
    public_sessions_count = len(cast(list[dict[str, Any]], published_doc["sessions"]))
    usable_pair_count = cast(
        int,
        delivery["persisted_verified"]["sessions_both_usable_as_of_report_time_count"],
    )
    if usable_pair_count < DELIVERY_01_MIN_ELIGIBLE_SESSIONS_FOR_FLOOR:
        strategy_gate_reason = "DELIVERY_01_COVERAGE_NOT_MET"
        data_status = "INSUFFICIENT_PROSPECTIVE_HISTORY"
    else:
        strategy_gate_reason = "DELIVERY_01_REQUIRES_OFFICIAL_SESSION_CALENDAR_AND_MATCHED_EVENING_EVALUATION"
        data_status = "REQUIRES_CALENDAR_HALF_AND_MATCHED_EVENING_EVALUATION"
    limitations = [
        "No persisted hash-verified orthogonal capture session is present."
        if persisted_sessions_count == 0
        else "Persisted session count is limited to the verified manifests listed in this report.",
        "Public issue-comment receipt summaries are not hash-verified raw artifacts and cannot satisfy a persisted coverage gate.",
        "FRED CSV exports are latest-revision series without ALFRED real-time vintage history; public 2026-12-29 macro receipts show only missing observation dates and do not establish when or whether those values were published afterward.",
        "Non-collected failure payload bytes are represented by receipt counts/digests/reasons only; raw failure bodies are not persisted by the collector, so their digests are never counted as verified raw blobs (ordinary missing failure blobs are recorded as explicit unverified digests, while a present blob is hash-verified and ARTIFACT_CONFLICT references fail closed unless their raw blob matches).",
        "Missing-day calendar gap analysis requires an official session calendar; no weekday-based gap is inferred.",
        "The manual collector CLI does not accept a decision-cutoff argument; stored captures can record receipt-level cutoff eligibility as unevaluated unless called programmatically with a cutoff. The report-requested cutoff is recorded explicitly and evaluated against the as-of vintage at that cutoff.",
    ]
    if probe_parsed is None:
        limitations.append(
            "Official free archive depth for NSE delivery, India VIX and FRED series is UNKNOWN_NOT_PROBED in permitted evidence."
        )
    else:
        limitations.append(
            "Bounded official archive-depth probe present ("
            f"probed_at_ist={probe_parsed['probed_at_ist']}, "
            f"input_sha256={probe_parsed['input_sha256']}, "
            f"network_requests_made={probe_parsed['network_requests_made']}/"
            f"max_requests={probe_parsed['max_requests']}, "
            f"samples={len(cast(list[dict[str, Any]], probe_parsed['samples']))}); "
            f"sparse samples are {SPARSE_SAMPLES_CAUTION} and do not prove continuous "
            "coverage between sampled dates or exact archive boundaries."
        )
        limitations.append(
            "Measured archive availability is distinct from causal point-in-time "
            "usability: sec_bhavdata_full full 2015-2026 historical backtest remains "
            "blocked when pre-boundary samples are NOT_FOUND; MTO archive depth has "
            "prospective cutoff/publication caveats and uses the t-1 late-feed rule; "
            "India VIX archive samples require session/calendar alignment; FRED rows "
            "are latest-vintage only without ALFRED real-time vintages and remain "
            "DEFERRED_DATA_GAP/prospective-only for causal historical backtests."
        )
        for fred_source in (
            CollectionSource.USD_INR_REFERENCE,
            CollectionSource.BRENT_CRUDE,
        ):
            historical_raw: Any = historical_depths[fred_source].get(
                "historical_window"
            )
            if isinstance(historical_raw, Mapping):
                historical = cast(Mapping[str, Any], historical_raw)
                if historical.get("status") == "NOT_PROBED":
                    limitations.append(
                        f"{fred_source.value} historical FRED probe window "
                        f"{historical['window_start']}..{historical['window_end']} was "
                        "not probed (skipped due to request budget or not included in "
                        "probe plan); available_at_probe_time=None."
                    )
            recent_raw: Any = historical_depths[fred_source].get("recent_window")
            if isinstance(recent_raw, Mapping):
                recent = cast(Mapping[str, Any], recent_raw)
                if recent.get("status") == "NOT_PROBED":
                    limitations.append(
                        f"{fred_source.value} recent FRED probe window "
                        f"{recent['window_start']}..{recent['window_end']} was not "
                        "probed (skipped due to request budget or not included in "
                        "probe plan); available_at_probe_time=None."
                    )
                else:
                    limitations.append(
                        f"{fred_source.value} recent FRED probe window "
                        f"{recent['window_start']}..{recent['window_end']} at probe time: "
                        f"outcome={recent['outcome']}, row_count={recent['row_count']}, "
                        "available_at_probe_time="
                        f"{str(recent['available_at_probe_time']).lower()}; missing "
                        "observation dates are recorded only as missing observation dates "
                        "and never infer when or whether publication occurred."
                    )
    return {
        "schema": ORTHOGONAL_COVERAGE_REPORT_SCHEMA,
        "generated_at_ist": generated.isoformat(),
        "report_date_ist": generated.date().isoformat(),
        "as_of_report_time_ist": as_of.isoformat(),
        "requested_decision_cutoff_ist": (
            None if cutoff is None else cutoff.isoformat()
        ),
        "scope": {
            "issue": "636",
            "milestone": "A",
            "purpose": "prospective free-source coverage and feasibility closeout",
            "strategy_test_preregistration_allowed": False,
            "strategy_test_gate_reason": strategy_gate_reason,
            "usable_delivery_pair_session_count": usable_pair_count,
            "issue_636_disposition": ISSUE_636_DISPOSITION,
            "issue_636_closure_condition": (
                "PR_MERGE_AFTER_HOSTED_CI_AND_INDEPENDENT_FUNCTIONAL_AND_"
                "SECURITY_PRIVACY_PROVENANCE_REVIEWS"
            ),
            "delivery_01_tracked_on_open_issues": ["#654", "#638"],
            "no_strategy_or_backtest_authorized": True,
        },
        "persisted_store": persisted_doc,
        "published_receipts": published_doc,
        "archive_depth_probe": probe_document,
        "sources": source_report,
        "delivery_01_readiness": delivery,
        "engineering_status": _engineering_status(persisted_doc),
        "data_readiness": {
            "status": data_status,
            "issue_636_open": True,
            "issue_636_close_on_pr_merge": True,
            "issue_636_disposition": ISSUE_636_DISPOSITION,
            "delivery_01_tracked_on_open_issues": ["#654", "#638"],
            "strategy_pre_registration_allowed": False,
            "historical_delivery_backtest_allowed": False,
            "prospective_only": True,
            "persisted_verified_session_count": persisted_sessions_count,
            "usable_delivery_pair_session_count": usable_pair_count,
            "published_public_receipt_session_count": public_sessions_count,
            "engineering_ready": True,
            "data_ready": False,
        },
        "limitations": limitations,
    }


def _escape_markdown_inline(text: str) -> str:
    escaped = text.replace("\\", "\\\\")
    escaped = html.escape(escaped, quote=False)
    for character in ("`", "[", "]"):
        escaped = escaped.replace(character, f"\\{character}")
    return escaped


def render_markdown_report(  # noqa: C901 - deterministic Markdown assembly
    report: Mapping[str, Any],
) -> str:
    """Render a deterministic Markdown view from a coverage report dict."""
    scope = cast(Mapping[str, Any], report["scope"])
    persisted = cast(Mapping[str, Any], report["persisted_store"])
    published = cast(Mapping[str, Any], report["published_receipts"])
    probe = cast(Mapping[str, Any], report.get("archive_depth_probe", {}))
    delivery = cast(Mapping[str, Any], report["delivery_01_readiness"])
    engineering = cast(Mapping[str, Any], report["engineering_status"])
    data_readiness = cast(Mapping[str, Any], report["data_readiness"])
    lines = [
        "# Orthogonal free-source coverage and feasibility report",
        "",
        f"- Report date (IST): `{report['report_date_ist']}`",
        f"- Generated at (IST): `{report['generated_at_ist']}`",
        f"- Requested decision cutoff (IST): `{report.get('requested_decision_cutoff_ist')}`",
        f"- Schema: `{report['schema']}`",
        f"- Issue #636 disposition: `{scope['issue_636_disposition']}`",
        f"- Strategy pre-registration allowed: `{str(scope['strategy_test_preregistration_allowed']).lower()}`",
        f"- Storage root label: `{persisted['storage_root_label']}`",
        "",
        "## Readiness separation",
        "",
        f"- Engineering status: `{engineering['engineering_status']}`",
        f"- Data readiness: `{data_readiness['status']}` (`data_ready={str(data_readiness['data_ready']).lower()}`)",
        f"- Persisted verified sessions: `{persisted['distinct_session_count']}`",
        f"- Published public-receipt sessions (not hash-verified): `{data_readiness['published_public_receipt_session_count']}`",
        f"- Delivery-01 gate: `{delivery['gate_status']}` (`{delivery['gate_reason']}`)",
        "",
        "## Persisted verified store",
        "",
        f"- Coverage manifests: `{persisted['coverage_snapshot_count']}`",
        f"- Verified source artifacts: `{persisted['verified_source_artifact_count']}`",
        f"- Session range: `{persisted['first_session']}` .. `{persisted['last_session']}`",
        f"- Duplicate same-session snapshots: `{persisted['duplicate_session_snapshot_count']}`",
        "",
        "## All eight inputs",
        "",
        "| Source | Persisted receipts | Persisted statuses | Published summary status | Historical depth | Key limitations |",
        "|---|---:|---|---|---|---|",
    ]
    sources = cast(Mapping[str, Mapping[str, Any]], report["sources"])
    for source_id, source in sources.items():
        persisted_source = cast(Mapping[str, Any], source["persisted_store"])
        published_source_raw = source["published_public_receipts"]
        if isinstance(published_source_raw, Mapping):
            published_counts = cast(
                Mapping[str, int],
                cast(Mapping[str, Any], published_source_raw)["status_counts"],
            )
            published_text = ", ".join(
                f"{key}={value}" for key, value in published_counts.items()
            )
        else:
            published_text = "not supplied"
        persisted_counts = cast(Mapping[str, int], persisted_source["status_counts"])
        persisted_text = ", ".join(
            f"{key}={value}" for key, value in persisted_counts.items()
        )
        depth = cast(Mapping[str, Any], source["historical_depth"])
        depth_text = f"`{depth['status']}`"
        probe_evidence_raw: Any = depth.get("probe_evidence")
        if isinstance(probe_evidence_raw, Mapping):
            probe_evidence = cast(Mapping[str, Any], probe_evidence_raw)
            outcome_counts_raw: Any = probe_evidence.get("outcome_counts")
            if isinstance(outcome_counts_raw, Mapping):
                outcome_counts = cast(Mapping[str, int], outcome_counts_raw)
                depth_text += (
                    f" (AVAILABLE_PARSED={outcome_counts.get('AVAILABLE_PARSED', 0)}, "
                    f"NOT_FOUND={outcome_counts.get('NOT_FOUND', 0)})"
                )
        limitations_text = "; ".join(cast(Sequence[str], source["known_limitations"]))
        lines.append(
            "| `{}` | {} | {} | {} | {} | {} |".format(
                source_id,
                persisted_source["receipt_sessions_count"],
                persisted_text,
                published_text,
                depth_text,
                limitations_text.replace("|", "/").replace("\n", " "),
            )
        )
    lines.extend(
        [
            "",
            "## Archive depth probe",
            "",
            f"- Present: `{str(probe.get('present', False)).lower()}`",
            f"- Verification: `{probe.get('verification', 'NO_PROBE_SUMMARY_SUPPLIED')}`",
            f"- Input SHA-256: `{probe.get('input_sha256')}`",
            f"- Probed at (IST): `{probe.get('probed_at_ist')}`",
            f"- Requests: `{probe.get('network_requests_made', 0)}` / max `{probe.get('max_requests')}`",
            f"- Samples skipped due to request budget: `{probe.get('samples_skipped_due_to_request_budget', 0)}`",
            f"- Caution: `{SPARSE_SAMPLES_CAUTION}`",
        ]
    )
    if probe.get("present") is True:
        probe_samples = cast(Sequence[Mapping[str, Any]], probe.get("samples", []))
        if probe_samples:
            lines.extend(
                [
                    "",
                    "| Source | Sample | Outcome | HTTP status | Rows | Reason |",
                    "|---|---|---|---:|---:|---|",
                ]
            )
            lines.extend(
                "| `{}` | `{}` | `{}` | `{}` | {} | `{}` |".format(
                    sample["source_id"],
                    _probe_sample_label_from_doc(sample),
                    sample["outcome"],
                    sample["http_status"],
                    sample["row_count"],
                    sample["reason_code"],
                )
                for sample in probe_samples
            )
        derived_depth = cast(
            Mapping[str, Mapping[str, Any]], probe.get("derived_depth", {})
        )
        if derived_depth:
            lines.extend(
                [
                    "",
                    "Derived sampled depth (sparse samples; not continuous coverage proof):",
                    "",
                ]
            )
            for source_id in sorted(derived_depth):
                entry = derived_depth[source_id]
                outcome_counts = cast(Mapping[str, int], entry["outcome_counts"])
                counts_text = ", ".join(
                    f"{outcome}={outcome_counts.get(outcome, 0)}"
                    for outcome in _PROBE_OUTCOMES
                )
                boundary_text = (
                    "None"
                    if entry["boundary"] is None
                    else json.dumps(
                        entry["boundary"],
                        allow_nan=False,
                        ensure_ascii=True,
                        sort_keys=True,
                    )
                )
                lines.append(
                    f"- `{source_id}`: samples={entry['sample_count']}; "
                    f"{counts_text}; earliest_available="
                    f"`{entry['earliest_available_sample']}`; latest_available="
                    f"`{entry['latest_available_sample']}`; boundary={boundary_text}; "
                    f"caution=`{entry['caution']}`"
                )
    lines.extend(
        [
            "",
            "## Source terms notes",
            "",
            "| Source | Terms URL | Note |",
            "|---|---|---|",
        ]
    )
    for source_id, source in sources.items():
        lines.append(
            "| `{}` | {} | {} |".format(
                source_id,
                source["terms_url"],
                str(source["source_terms_note"]).replace("|", "/").replace("\n", " "),
            )
        )
    lines.extend(
        [
            "",
            "## Delivery-01 gate detail",
            "",
            f"- Required: `{delivery['required_usable_coverage_pct']}%` usable candidate-day coverage in each half and at least `{delivery['required_matched_evenings_per_half']}` matched evenings per half.",
            f"- Persisted delivery-pair collected sessions: `{delivery['persisted_verified']['sessions_both_collected_count']}`",
            f"- Persisted delivery-pair usable as of report time: `{delivery['persisted_verified']['sessions_both_usable_as_of_report_time_count']}`",
            f"- Persisted delivery-pair stored-decision-usable sessions: `{delivery['persisted_verified']['sessions_both_usable_for_stored_decision_count']}`",
            f"- Persisted delivery-pair timing-eligible at requested cutoff: `{None if delivery['persisted_verified']['sessions_both_timing_eligible_at_report_cutoff'] is None else len(delivery['persisted_verified']['sessions_both_timing_eligible_at_report_cutoff'])}`",
            f"- Usable candidate-day coverage: `{delivery['usable_candidate_day_coverage_pct']}` (`{delivery['usable_candidate_day_coverage_reason']}`)",
            f"- Historical archive depth: `{delivery['historical_archive_depth']}`; historical backtest allowed: `{str(delivery['historical_backtest_claim_allowed']).lower()}`",
            f"- Historical archive backtest block reason: `{delivery.get('historical_backtest_block_reason')}`",
            f"- Published public-receipt delivery pair collected sessions: `{delivery['published_public_receipt_context']['sessions_both_collected']}`",
            f"- Published public-receipt delivery pair first-usable after session 15:30 IST: `{delivery['published_public_receipt_context']['sessions_both_first_usable_after_session_1530_ist']}`",
            "",
            "## Published public receipts",
            "",
            f"- Present: `{str(published['present']).lower()}`",
            f"- Verification: `{published['verification']}`",
            f"- Input SHA-256: `{published['input_sha256']}`",
        ]
    )
    lines.extend(
        f"- `{entry['evidence_id']}` session `{entry['session']}` recorded `{entry['recorded_at_utc']}`: {entry['provenance_url']}"
        for entry in cast(list[dict[str, Any]], published["evidence"])
    )
    lines.extend(
        f"- Read-only verification `{verification['evidence_id']}` session `{verification['session']}` recorded `{verification['recorded_at_utc']}`: {_escape_markdown_inline(cast(str, verification['description']))} ({verification['provenance_url']})"
        for verification in cast(
            list[dict[str, Any]], published["readonly_verifications"]
        )
    )
    lines.extend(
        [
            "",
            "## Limitations",
            "",
        ]
    )
    lines.extend(
        f"- {limitation}" for limitation in cast(Sequence[str], report["limitations"])
    )
    return "\n".join(lines) + "\n"


class _CliArgumentError(ValueError):
    """Sanitized CLI parsing failure without echoing arbitrary arguments."""


class _SanitizedArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        del message
        raise _CliArgumentError("invalid CLI arguments")


def _print_cli_error(error: str) -> None:
    print(
        json.dumps(
            {"status": "ERROR", "error": error},
            ensure_ascii=True,
            sort_keys=True,
        )
    )


def _parse_cli_datetime(value: str, code: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise OrthogonalCoverageError(code) from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise OrthogonalCoverageError(code)
    return parsed


_ProbeOutputLstat = tuple[int, int, int, int, int]


def _probe_output_lstat(path: Path) -> _ProbeOutputLstat | None:
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None
    return (
        info.st_dev,
        info.st_ino,
        info.st_mode,
        info.st_size,
        info.st_mtime_ns,
    )


def _validate_probe_output_parent(output_path: Path, *, create_missing: bool) -> None:
    parent = output_path.parent
    invalid_code = "INVALID_OUTPUT_PATH" if create_missing else "OUTPUT_CONFLICT"
    try:
        parent_info = os.lstat(parent)
    except FileNotFoundError:
        if not create_missing:
            raise OrthogonalCoverageError("OUTPUT_CONFLICT") from None
        try:
            parent.mkdir(parents=True, exist_ok=True)
            parent_info = os.lstat(parent)
        except OSError:
            raise OrthogonalCoverageError("OUTPUT_WRITE_FAILED") from None
    except OSError:
        raise OrthogonalCoverageError("OUTPUT_WRITE_FAILED") from None
    if stat.S_ISLNK(parent_info.st_mode) or not stat.S_ISDIR(parent_info.st_mode):
        raise OrthogonalCoverageError(invalid_code)
    try:
        resolved_parent = parent.resolve(strict=True)
    except OSError:
        raise OrthogonalCoverageError(
            "OUTPUT_WRITE_FAILED" if create_missing else "OUTPUT_CONFLICT"
        ) from None
    if not resolved_parent.is_dir():
        raise OrthogonalCoverageError(invalid_code)


def _prepare_probe_output(output_path: Path) -> _ProbeOutputLstat | None:
    _validate_probe_output_parent(output_path, create_missing=True)
    try:
        initial_state = _probe_output_lstat(output_path)
    except OSError:
        raise OrthogonalCoverageError("INVALID_OUTPUT_PATH") from None
    if initial_state is not None and (
        stat.S_ISLNK(initial_state[2]) or not stat.S_ISREG(initial_state[2])
    ):
        raise OrthogonalCoverageError("INVALID_OUTPUT_PATH")
    return initial_state


def _write_probe_receipt_atomic(
    output_path: Path,
    serialized: bytes,
    *,
    initial_state: _ProbeOutputLstat | None,
) -> None:
    _validate_probe_output_parent(output_path, create_missing=False)
    try:
        current_state = _probe_output_lstat(output_path)
    except OSError:
        raise OrthogonalCoverageError("OUTPUT_CONFLICT") from None
    if current_state != initial_state:
        raise OrthogonalCoverageError("OUTPUT_CONFLICT")
    if current_state is not None and (
        stat.S_ISLNK(current_state[2]) or not stat.S_ISREG(current_state[2])
    ):
        raise OrthogonalCoverageError("OUTPUT_CONFLICT")
    parent = output_path.parent
    temporary_path: Path | None = None
    try:
        descriptor, temporary_name = tempfile.mkstemp(
            dir=str(parent), prefix=".orthogonal-probe-"
        )
        temporary_path = Path(temporary_name)
        with os.fdopen(descriptor, "wb") as stream:
            view = memoryview(serialized)
            offset = 0
            while offset < len(view):
                written = stream.write(view[offset:])
                if written <= 0:
                    raise OSError("short write")
                offset += written
            stream.flush()
            os.fsync(stream.fileno())
            os.fchmod(stream.fileno(), 0o644)
        os.replace(temporary_path, output_path)
        temporary_path = None
    except OSError:
        raise OrthogonalCoverageError("OUTPUT_WRITE_FAILED") from None
    finally:
        if temporary_path is not None:
            with suppress(OSError):
                temporary_path.unlink()


def _main_report(args_list: Sequence[str]) -> int:
    parser = _SanitizedArgumentParser(
        description="Offline coverage and feasibility report for orthogonal free sources"
    )
    parser.add_argument("--storage-root", type=Path, required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--decision-cutoff-ist", default=None)
    parser.add_argument("--published-receipts", type=Path, default=None)
    parser.add_argument("--probe-summary", type=Path, default=None)
    parser.add_argument("--generated-at", default=None)
    parser.add_argument("--storage-root-label", default="ORTHOGONAL_STORE")
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    try:
        args = parser.parse_args(list(args_list))
    except _CliArgumentError:
        _print_cli_error("INVALID_CLI_ARGUMENTS")
        return 2
    try:
        as_of = _parse_cli_datetime(cast(str, args.as_of), "INVALID_REPORT_AS_OF")
        cutoff = (
            None
            if args.decision_cutoff_ist is None
            else _parse_cli_datetime(
                cast(str, args.decision_cutoff_ist),
                "INVALID_DECISION_CUTOFF",
            )
        )
        generated_at = (
            None
            if args.generated_at is None
            else _parse_cli_datetime(
                cast(str, args.generated_at), "INVALID_REPORT_GENERATED_AT"
            )
        )
        report = build_orthogonal_coverage_report(
            cast(Path, args.storage_root),
            as_of_ist=as_of,
            decision_cutoff_ist=cutoff,
            storage_root_label=cast(str, args.storage_root_label),
            published_receipts_path=cast(Path | None, args.published_receipts),
            probe_summary_path=cast(Path | None, args.probe_summary),
            generated_at_ist=generated_at,
        )
        if args.format == "markdown":
            print(render_markdown_report(report), end="")
        else:
            print(
                json.dumps(
                    report,
                    allow_nan=False,
                    ensure_ascii=True,
                    indent=2,
                    sort_keys=True,
                )
            )
    except (OrthogonalCoverageError, ValueError, OSError, TypeError, RecursionError):
        _print_cli_error("COVERAGE_REPORT_INVALID")
        return 2
    return 0


def _main_verify(args_list: Sequence[str]) -> int:
    parser = _SanitizedArgumentParser(
        description="Strictly verify retained orthogonal coverage manifests and blobs"
    )
    parser.add_argument("--storage-root", type=Path, required=True)
    parser.add_argument("--root-label", default="VERIFICATION_STORE")
    try:
        args = parser.parse_args(list(args_list))
    except _CliArgumentError:
        _print_cli_error("INVALID_CLI_ARGUMENTS")
        return 2
    root_label = cast(str, args.root_label)
    try:
        result = verify_coverage_store(
            cast(Path, args.storage_root),
            root_label=root_label,
        )
    except OrthogonalCoverageError:
        _print_cli_error("INVALID_CLI_ARGUMENTS")
        return 2
    except (RecursionError, ValueError, TypeError, OSError):
        safe_label = (
            root_label
            if type(root_label) is str and _SAFE_LABEL.fullmatch(root_label) is not None
            else "VERIFICATION_STORE"
        )
        result = _empty_verification_result(
            root_label=safe_label,
            status="VERIFICATION_FAILED",
            error_code="VERIFICATION_INPUT_INVALID",
        )
    print(
        json.dumps(
            result,
            allow_nan=False,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
    )
    return 0 if result["status"] == "VERIFIED" else 1


def _main_probe(args_list: Sequence[str]) -> int:
    parser = _SanitizedArgumentParser(
        description="Bounded opt-in official archive-depth probe (sanitized receipt only)"
    )
    parser.add_argument("--allow-network", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--max-requests",
        type=int,
        default=ARCHIVE_DEPTH_PROBE_MAX_REQUESTS_CAP,
    )
    parser.add_argument("--storage-root", type=Path, default=None)
    try:
        args = parser.parse_args(list(args_list))
    except _CliArgumentError:
        _print_cli_error("INVALID_CLI_ARGUMENTS")
        return 2
    if not bool(args.allow_network):
        _print_cli_error("NETWORK_OPT_IN_REQUIRED")
        return 2
    max_requests = cast(int, args.max_requests)
    if not 1 <= max_requests <= ARCHIVE_DEPTH_PROBE_MAX_REQUESTS_CAP:
        _print_cli_error("INVALID_MAX_REQUESTS")
        return 2
    output_path = cast(Path, args.output)
    storage_root = cast(Path | None, args.storage_root)
    if storage_root is not None:
        root_resolved = storage_root.resolve(strict=False)
        output_resolved = output_path.resolve(strict=False)
        if output_resolved == root_resolved or root_resolved in output_resolved.parents:
            _print_cli_error("OUTPUT_INSIDE_STORAGE_ROOT")
            return 2
    try:
        initial_output_state = _prepare_probe_output(output_path)
    except OrthogonalCoverageError as exc:
        _print_cli_error(exc.code)
        return 2
    try:
        receipt = run_archive_depth_probe(max_requests=max_requests)
    except OrthogonalCoverageError as exc:
        print(
            json.dumps(
                {
                    "status": "ERROR",
                    "error": "PROBE_FAILED",
                    "error_code": exc.code,
                },
                ensure_ascii=True,
                sort_keys=True,
            )
        )
        return 2
    serialized = (
        json.dumps(
            receipt,
            allow_nan=False,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    try:
        _write_probe_receipt_atomic(
            output_path,
            serialized.encode("utf-8"),
            initial_state=initial_output_state,
        )
    except OrthogonalCoverageError as exc:
        _print_cli_error(exc.code)
        return 2
    print(serialized, end="")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    try:
        if raw_args and raw_args[0] == "verify":
            return _main_verify(raw_args[1:])
        if raw_args and raw_args[0] == "probe":
            return _main_probe(raw_args[1:])
        return _main_report(raw_args)
    except Exception:  # noqa: BLE001 - CLI boundary must fail closed without tracebacks
        _print_cli_error("INTERNAL_OPERATION_FAILED")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
