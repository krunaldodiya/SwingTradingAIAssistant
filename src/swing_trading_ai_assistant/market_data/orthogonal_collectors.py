"""Prospective free-source collectors for orthogonal evidence (Milestone A).

All sources are public/free official or public-institution endpoints. The module
never uses credentials, paid APIs, retries, CAPTCHA/proxy evasion or broker
access. An injected ``HttpFetch`` is used for tests; the default transport uses
the repository's bounded read-only HTTP layer with a fixed timeout and body cap.

Honest upstream assumptions:
- NSE archive URLs use the dated official filename conventions; NSE JSON APIs
  must return a JSON list or an object with a ``data``/``results`` list.
- NSE announcement/board-meeting rows must expose exact timestamp text when
  present; missing timestamps remain explicit unavailable/``None`` evidence and
  are never replaced by the collector's observation clock.
- NSE index close, FRED Brent (DCOILBRENTEU) and FRED USD/INR (DEXINUS) collectors
  expect structured CSV exports at the configured public URLs; the USD/INR record
  preserves that series/basis convention rather than claiming an RBI reference
  rate. HTML/challenge/malformed payloads fail closed rather than being scraped
  or retried.
- FII/FPI and DII rows that explicitly indicate PROVISIONAL or FINAL vintage
  (row or envelope vintage/type/is_provisional fields) preserve that label;
  conflicting or malformed indicators fail closed. When the upstream endpoint
  omits every vintage indicator, the evidence is recorded as explicit UNKNOWN
  instead of guessing PROVISIONAL or FINAL.
- Multiple populated aliases for one semantically equivalent field must agree
  after the existing normalization. Conflicting flow-vintage, symbol,
  board-meeting date, or publication/broadcast timestamp aliases fail closed
  with sanitized reason codes. Publication alias calendar days, including
  date-only values and the IST day of precise values, must also agree. Distinct
  provider fields such as purpose versus description, and publication time
  versus sorting metadata, remain separate; sorting metadata never fabricates a
  missing publication timestamp.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import http.client
import io
import json
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from math import isfinite
from pathlib import Path
from typing import Any, Final, Protocol, TypeAlias, cast

from .http import (
    DEFAULT_USER_AGENT,
    HttpResponseBodyTooLarge,
    HttpResponseHeadersInvalid,
    HttpTransportError,
    ProviderErrorCategory,
    UrllibHttpTransport,
)
from .orthogonal_evidence import (
    IST,
    ArtifactStatus,
    CorporateAnnouncement,
    CorporateAnnouncementUnavailable,
    FiiDiiFlowVintage,
    NseMtoDeliveryRow,
    NseSecBhavdataDeliveryRow,
    OrthogonalArtifact,
    OrthogonalEvidenceError,
    VintageType,
    parse_nse_mto_delivery,
    parse_nse_sec_bhavdata_delivery,
    write_orthogonal_artifact,
)

COVERAGE_SCHEMA: Final = "orthogonal-daily-collection@v1"
COVERAGE_SOURCE: Final = "orthogonal-daily-coverage"
COVERAGE_URL: Final = "urn:swing-trading-ai-assistant:orthogonal-daily-coverage@v1"
DEFAULT_HTTP_TIMEOUT_SECONDS: Final = 20.0
DEFAULT_MAX_RESPONSE_BYTES: Final = 8 * 1024 * 1024
DEFAULT_POLITE_SPACING_SECONDS: Final = 0.5
_MAX_TEXT_CHARS: Final = 500
_MAX_URL_CHARS: Final = 1000
_MAX_CONTENT_TYPE_CHARS: Final = 200

NSE_SEC_BHAVDATA_FULL_URL_TEMPLATE: Final = (
    "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{date}.csv"
)
NSE_MTO_DELIVERY_URL_TEMPLATE: Final = (
    "https://nsearchives.nseindia.com/archives/equities/mto/MTO_{date}.DAT"
)
NSE_ANNOUNCEMENTS_URL: Final = (
    "https://www.nseindia.com/api/corporate-announcements?index=equities"
)
NSE_BOARD_MEETINGS_URL: Final = (
    "https://www.nseindia.com/api/corporate-board-meetings?index=equities"
)
NSE_INDIA_VIX_URL_TEMPLATE: Final = (
    "https://nsearchives.nseindia.com/content/indices/ind_close_all_{date}.csv"
)
USD_INR_REFERENCE_URL: Final = (
    "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXINUS"
)
BRENT_CRUDE_URL: Final = (
    "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DCOILBRENTEU"
)
NSE_FII_DII_FLOWS_URL: Final = "https://www.nseindia.com/api/fiidiiTradeReact"

_SYMBOL: Final = re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,63}\Z")
_ISIN: Final = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
_URL: Final = re.compile(r"https?://\S+\Z")
_DIGEST: Final = re.compile(r"[0-9a-f]{64}\Z")
_ERROR_CODE: Final = re.compile(r"[A-Z][A-Z0-9_]{0,63}\Z")
_FLAG_CODE: Final = re.compile(r"[A-Z][A-Z0-9_:-]{0,63}\Z")
_MAX_DECIMAL: Final = Decimal("1e18")
_HTML_MARKERS: Final = (
    "captcha",
    "access denied",
    "enable javascript",
    "verify you are human",
    "cloudflare",
    "akamai",
    "incapsula",
    "request blocked",
    "bot protection",
    "challenge",
)
_DATE_FORMATS: Final = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%d %b %Y",
)
_DATETIME_FORMATS: Final = (
    "%d-%b-%Y %H:%M:%S",
    "%d-%b-%Y %H:%M:%S.%f",
    "%d-%m-%Y %H:%M:%S",
    "%d-%m-%Y %H:%M:%S.%f",
    "%d-%b-%Y %H:%M",
    "%Y-%m-%d %H:%M:%S",
)
_VIX_NAMES: Final = frozenset({"INDIA VIX", "INDIAVIX"})
_BRENT_SERIES_ID: Final = "DCOILBRENTEU"
_USD_INR_SERIES_ID: Final = "DEXINUS"
_USD_INR_REFERENCE_BASIS: Final = "FRED_DEXINUS_NOON_BUYING_RATE"


class HttpFetchError(RuntimeError):
    """Typed failure from an injectable HTTP boundary."""

    def __init__(self, code: str) -> None:
        if _ERROR_CODE.fullmatch(code) is None:
            raise ValueError("invalid HTTP failure code")
        self.code = code
        super().__init__(code)


class HttpFetch(Protocol):
    """Read-only bounded HTTP GET boundary returning status, type and bytes."""

    def __call__(
        self, url: str, *, timeout_seconds: float, max_bytes: int
    ) -> tuple[int, str, bytes]: ...


class UrllibHttpFetch:
    """Default free-source fetcher using the repository bounded transport."""

    def __init__(self, *, user_agent: str = DEFAULT_USER_AGENT) -> None:
        self._user_agent = user_agent

    def __call__(
        self, url: str, *, timeout_seconds: float, max_bytes: int
    ) -> tuple[int, str, bytes]:
        if not url.startswith("https://"):
            raise HttpFetchError("UNSAFE_URL")
        transport = UrllibHttpTransport(
            timeout_seconds=timeout_seconds,
            max_body_bytes=max_bytes,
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
        content_type = response.headers.get_single("Content-Type") or ""
        return response.status_code, content_type, response.body


class CollectionSource(StrEnum):
    NSE_SEC_BHAVDATA_FULL = "nse-sec-bhavdata-full"
    NSE_MTO_DELIVERY = "nse-mto-delivery"
    NSE_ANNOUNCEMENTS = "nse-announcements"
    NSE_BOARD_MEETINGS = "nse-board-meetings"
    NSE_INDIA_VIX = "nse-india-vix"
    USD_INR_REFERENCE = "usd-inr-reference"
    BRENT_CRUDE = "brent-crude"
    NSE_FII_DII_FLOWS = "nse-fii-dii-flows"


class CollectionStatus(StrEnum):
    COLLECTED = "COLLECTED"
    UNAVAILABLE = "UNAVAILABLE"
    BLOCKED_UPSTREAM = "BLOCKED_UPSTREAM"
    MALFORMED = "MALFORMED"


SOURCE_ORDER: Final[tuple[CollectionSource, ...]] = (
    CollectionSource.NSE_SEC_BHAVDATA_FULL,
    CollectionSource.NSE_MTO_DELIVERY,
    CollectionSource.NSE_ANNOUNCEMENTS,
    CollectionSource.NSE_BOARD_MEETINGS,
    CollectionSource.NSE_INDIA_VIX,
    CollectionSource.USD_INR_REFERENCE,
    CollectionSource.BRENT_CRUDE,
    CollectionSource.NSE_FII_DII_FLOWS,
)


def _require_aware_ist(value: object, field: str) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise OrthogonalEvidenceError(f"{field} must be timezone-aware")
    return value.astimezone(IST)


class _ClockOrderError(ValueError):
    """Clock observations are non-causal or reversed during collection."""


def _clock_observation(clock: Callable[[], datetime]) -> datetime:
    return _require_aware_ist(clock(), "clock")


def _require_text_value(value: object, field: str, *, max_len: int) -> str:
    if not isinstance(value, str):
        raise OrthogonalEvidenceError(f"{field} must be text")
    text = value.strip()
    if not text or len(text) > max_len:
        raise OrthogonalEvidenceError(f"invalid {field}")
    if any(ord(character) < 32 or ord(character) == 127 for character in text):
        raise OrthogonalEvidenceError(f"invalid {field}")
    return text


def _require_positive_decimal(value: object, field: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, Decimal):
        raise OrthogonalEvidenceError(f"invalid {field}")
    if not value.is_finite() or value <= 0 or abs(value) > _MAX_DECIMAL:
        raise OrthogonalEvidenceError(f"invalid {field}")
    return value


@dataclass(frozen=True, slots=True)
class BoardMeetingRecord:
    symbol: str
    isin: str | None
    meeting_date: date
    purpose: str
    broadcast_at_ist: datetime | None
    first_observed_at_ist: datetime
    attachment_url: str | None
    source: str

    def __post_init__(self) -> None:
        symbol = _require_text_value(self.symbol, "symbol", max_len=64)
        if _SYMBOL.fullmatch(symbol) is None:
            raise OrthogonalEvidenceError("invalid symbol")
        isin = self.isin
        if isin is not None:
            isin = _require_text_value(isin, "isin", max_len=12)
            if _ISIN.fullmatch(isin) is None:
                raise OrthogonalEvidenceError("invalid isin")
        if type(self.meeting_date) is not date:
            raise OrthogonalEvidenceError("invalid meeting_date")
        purpose = _require_text_value(self.purpose, "purpose", max_len=_MAX_TEXT_CHARS)
        observed = _require_aware_ist(
            self.first_observed_at_ist, "first_observed_at_ist"
        )
        broadcast = (
            None
            if self.broadcast_at_ist is None
            else _require_aware_ist(self.broadcast_at_ist, "broadcast_at_ist")
        )
        if broadcast is not None and observed < broadcast:
            raise OrthogonalEvidenceError("first_observed_at_ist precedes broadcast")
        attachment = self.attachment_url
        if attachment is not None:
            attachment = _require_text_value(
                attachment, "attachment_url", max_len=_MAX_URL_CHARS
            )
            if _URL.fullmatch(attachment) is None:
                raise OrthogonalEvidenceError("invalid attachment_url")
        source = _require_text_value(self.source, "source", max_len=128)
        object.__setattr__(self, "symbol", symbol)
        object.__setattr__(self, "isin", isin)
        object.__setattr__(self, "purpose", purpose)
        object.__setattr__(self, "first_observed_at_ist", observed)
        object.__setattr__(self, "broadcast_at_ist", broadcast)
        object.__setattr__(self, "attachment_url", attachment)
        object.__setattr__(self, "source", source)


@dataclass(frozen=True, slots=True)
class IndiaVixRecord:
    session: date
    open_value: Decimal
    high_value: Decimal
    low_value: Decimal
    close_value: Decimal
    source: str
    first_observed_at_ist: datetime
    source_published_at_ist: datetime | None = None

    def __post_init__(self) -> None:
        if type(self.session) is not date:
            raise OrthogonalEvidenceError("invalid session")
        open_value = _require_positive_decimal(self.open_value, "open_value")
        high_value = _require_positive_decimal(self.high_value, "high_value")
        low_value = _require_positive_decimal(self.low_value, "low_value")
        close_value = _require_positive_decimal(self.close_value, "close_value")
        if not (
            low_value <= open_value <= high_value
            and low_value <= close_value <= high_value
        ):
            raise OrthogonalEvidenceError("invalid VIX OHLC")
        source = _require_text_value(self.source, "source", max_len=128)
        observed = _require_aware_ist(
            self.first_observed_at_ist, "first_observed_at_ist"
        )
        published = (
            None
            if self.source_published_at_ist is None
            else _require_aware_ist(
                self.source_published_at_ist, "source_published_at_ist"
            )
        )
        object.__setattr__(self, "open_value", open_value)
        object.__setattr__(self, "high_value", high_value)
        object.__setattr__(self, "low_value", low_value)
        object.__setattr__(self, "close_value", close_value)
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "first_observed_at_ist", observed)
        object.__setattr__(self, "source_published_at_ist", published)


@dataclass(frozen=True, slots=True)
class UsdInrReferenceRecord:
    session: date
    rate: Decimal
    basis: str
    source: str
    first_observed_at_ist: datetime
    source_published_at_ist: datetime | None = None

    def __post_init__(self) -> None:
        if type(self.session) is not date:
            raise OrthogonalEvidenceError("invalid session")
        rate = _require_positive_decimal(self.rate, "rate")
        basis = _require_text_value(self.basis, "basis", max_len=128)
        source = _require_text_value(self.source, "source", max_len=128)
        observed = _require_aware_ist(
            self.first_observed_at_ist, "first_observed_at_ist"
        )
        published = (
            None
            if self.source_published_at_ist is None
            else _require_aware_ist(
                self.source_published_at_ist, "source_published_at_ist"
            )
        )
        object.__setattr__(self, "rate", rate)
        object.__setattr__(self, "basis", basis)
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "first_observed_at_ist", observed)
        object.__setattr__(self, "source_published_at_ist", published)


@dataclass(frozen=True, slots=True)
class BrentCrudeRecord:
    session: date
    close_usd_per_barrel: Decimal
    benchmark: str
    series_id: str
    unit: str
    source: str
    first_observed_at_ist: datetime
    source_published_at_ist: datetime | None = None

    def __post_init__(self) -> None:
        if type(self.session) is not date:
            raise OrthogonalEvidenceError("invalid session")
        close = _require_positive_decimal(
            self.close_usd_per_barrel, "close_usd_per_barrel"
        )
        benchmark = _require_text_value(self.benchmark, "benchmark", max_len=64)
        series_id = _require_text_value(self.series_id, "series_id", max_len=64)
        unit = _require_text_value(self.unit, "unit", max_len=64)
        source = _require_text_value(self.source, "source", max_len=128)
        observed = _require_aware_ist(
            self.first_observed_at_ist, "first_observed_at_ist"
        )
        published = (
            None
            if self.source_published_at_ist is None
            else _require_aware_ist(
                self.source_published_at_ist, "source_published_at_ist"
            )
        )
        object.__setattr__(self, "close_usd_per_barrel", close)
        object.__setattr__(self, "benchmark", benchmark)
        object.__setattr__(self, "series_id", series_id)
        object.__setattr__(self, "unit", unit)
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "first_observed_at_ist", observed)
        object.__setattr__(self, "source_published_at_ist", published)


OrthogonalRecord: TypeAlias = (
    NseSecBhavdataDeliveryRow
    | NseMtoDeliveryRow
    | CorporateAnnouncement
    | CorporateAnnouncementUnavailable
    | BoardMeetingRecord
    | IndiaVixRecord
    | UsdInrReferenceRecord
    | BrentCrudeRecord
    | FiiDiiFlowVintage
)


@dataclass(frozen=True, slots=True)
class SourceCollectionReceipt:
    source: CollectionSource
    session: date
    status: CollectionStatus
    observed_at_ist: datetime
    source_url: str
    vintage_type: VintageType
    row_count: int
    byte_length: int
    payload_sha256: str | None
    missing_day: bool = False
    missing_reason: str | None = None
    error_code: str | None = None
    content_type: str | None = None
    flags: tuple[str, ...] = ()
    artifact_manifest_path: str | None = None
    request_started_at_ist: datetime | None = None
    response_completed_at_ist: datetime | None = None
    first_usable_at_ist: datetime | None = None
    decision_cutoff_ist: datetime | None = None
    eligible_for_decision_cutoff: bool | None = None

    def __post_init__(self) -> None:  # noqa: C901 - closed receipt validation
        if type(self.session) is not date:
            raise ValueError("invalid receipt session")
        observed = _require_aware_ist(self.observed_at_ist, "observed_at_ist")
        request_started = (
            observed
            if self.request_started_at_ist is None
            else _require_aware_ist(
                self.request_started_at_ist, "request_started_at_ist"
            )
        )
        response_completed = (
            observed
            if self.response_completed_at_ist is None
            else _require_aware_ist(
                self.response_completed_at_ist, "response_completed_at_ist"
            )
        )
        if response_completed != observed:
            raise ValueError("observed_at_ist must match response_completed_at_ist")
        if request_started > response_completed:
            raise ValueError("request_started_at_ist must not follow response")
        if self.first_usable_at_ist is None:
            first_usable = (
                response_completed
                if self.status is CollectionStatus.COLLECTED
                else None
            )
        else:
            if self.status is not CollectionStatus.COLLECTED:
                raise ValueError(
                    "non-collected receipt cannot have first_usable_at_ist"
                )
            first_usable = _require_aware_ist(
                self.first_usable_at_ist, "first_usable_at_ist"
            )
            if first_usable != response_completed:
                raise ValueError("first_usable_at_ist must match response completion")
        decision_cutoff = (
            None
            if self.decision_cutoff_ist is None
            else _require_aware_ist(self.decision_cutoff_ist, "decision_cutoff_ist")
        )
        if decision_cutoff is None:
            if self.eligible_for_decision_cutoff is not None:
                raise ValueError("decision eligibility requires decision_cutoff_ist")
            eligible_for_cutoff = None
        else:
            expected_eligible = response_completed <= decision_cutoff
            if (
                type(self.eligible_for_decision_cutoff) is not bool
                or self.eligible_for_decision_cutoff is not expected_eligible
            ):
                raise ValueError("invalid decision cutoff eligibility")
            eligible_for_cutoff = expected_eligible
        source_url = _require_text_value(self.source_url, "source_url", max_len=2000)
        if type(self.row_count) is not int or self.row_count < 0:
            raise ValueError("invalid row_count")
        if type(self.byte_length) is not int or self.byte_length < 0:
            raise ValueError("invalid byte_length")
        if self.payload_sha256 is not None and (
            type(self.payload_sha256) is not str
            or _DIGEST.fullmatch(self.payload_sha256) is None
        ):
            raise ValueError("invalid payload digest")
        if type(self.missing_day) is not bool:
            raise ValueError("invalid missing_day flag")
        flags: list[str] = []
        for item in self.flags:
            if type(item) is not str or _FLAG_CODE.fullmatch(item) is None:
                raise ValueError("invalid receipt flag")
            if item not in flags:
                flags.append(item)
        if self.status is CollectionStatus.COLLECTED:
            if self.error_code is not None or self.missing_reason is not None:
                raise ValueError("collected receipt cannot carry failure reason")
        else:
            if (
                type(self.error_code) is not str
                or _ERROR_CODE.fullmatch(self.error_code) is None
            ):
                raise ValueError("missing error code")
            if type(self.missing_reason) is not str or not self.missing_reason.strip():
                raise ValueError("missing reason required")
        if self.content_type is not None and (
            type(self.content_type) is not str or len(self.content_type) > 200
        ):
            raise ValueError("invalid content_type")
        if self.artifact_manifest_path is not None and (
            type(self.artifact_manifest_path) is not str
            or not self.artifact_manifest_path
            or self.artifact_manifest_path.startswith("/")
            or ".." in Path(self.artifact_manifest_path).parts
        ):
            raise ValueError("invalid artifact path")
        object.__setattr__(self, "observed_at_ist", observed)
        object.__setattr__(self, "request_started_at_ist", request_started)
        object.__setattr__(self, "response_completed_at_ist", response_completed)
        object.__setattr__(self, "first_usable_at_ist", first_usable)
        object.__setattr__(self, "decision_cutoff_ist", decision_cutoff)
        object.__setattr__(self, "eligible_for_decision_cutoff", eligible_for_cutoff)
        object.__setattr__(self, "source_url", source_url)
        object.__setattr__(self, "flags", tuple(flags))


@dataclass(frozen=True, slots=True)
class SourceCollectionResult:
    receipt: SourceCollectionReceipt
    records: tuple[OrthogonalRecord, ...] = ()
    response_body: bytes | None = None
    artifact: OrthogonalArtifact | None = None


def is_usable_for_decision(receipt: SourceCollectionReceipt) -> bool:
    """Return True only for collected evidence available by the cutoff."""
    return (
        receipt.status is CollectionStatus.COLLECTED
        and receipt.first_usable_at_ist is not None
        and receipt.eligible_for_decision_cutoff is True
    )


@dataclass(frozen=True, slots=True)
class DailyOrthogonalBundle:
    session: date
    observed_at_ist: datetime
    dry_run: bool
    results: tuple[SourceCollectionResult, ...]
    coverage_document: dict[str, Any]
    coverage_artifact: OrthogonalArtifact | None = None
    coverage_manifest_path: str | None = None

    def to_document(self) -> dict[str, Any]:
        document = dict(self.coverage_document)
        document["dry_run"] = self.dry_run
        document["coverage_manifest_path"] = self.coverage_manifest_path
        return document


class CollectorPayloadError(ValueError):
    """A parsed source payload violated its strict contract."""

    def __init__(self, code: str) -> None:
        if _ERROR_CODE.fullmatch(code) is None:
            raise ValueError("invalid collector payload error code")
        self.code = code
        super().__init__(code)


class CollectorMissingData(ValueError):
    """A valid upstream response lacks the requested session/data row."""

    def __init__(self, code: str) -> None:
        if _ERROR_CODE.fullmatch(code) is None:
            raise ValueError("invalid collector missing-data code")
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class _ParsedPayload:
    records: tuple[OrthogonalRecord, ...]
    vintage_type: VintageType
    flags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _FetchedPayload:
    status: CollectionStatus
    body: bytes | None
    content_type: str
    byte_length: int
    payload_sha256: str | None
    missing_day: bool
    error_code: str | None


@dataclass(frozen=True, slots=True)
class _CsvTable:
    header: tuple[str, ...]
    rows: tuple[dict[str, str], ...]


@dataclass(frozen=True, slots=True)
class _JsonPayload:
    rows: tuple[dict[str, object], ...]
    metadata: dict[str, object]


def _coerce_session_value(value: date | str) -> date:
    if type(value) is date:
        return value
    if type(value) is str:
        try:
            return datetime.strptime(value.strip(), "%Y-%m-%d").date()
        except ValueError:
            pass
    raise ValueError("invalid session")


def _coerce_source_value(value: CollectionSource | str) -> CollectionSource:
    if isinstance(value, CollectionSource):
        return value
    if type(value) is str:
        try:
            return CollectionSource(value.strip())
        except ValueError:
            pass
    raise ValueError("invalid collection source")


def _source_url(source: CollectionSource, session: date) -> str:
    date_token = session.strftime("%d%m%Y")
    if source is CollectionSource.NSE_SEC_BHAVDATA_FULL:
        return NSE_SEC_BHAVDATA_FULL_URL_TEMPLATE.format(date=date_token)
    if source is CollectionSource.NSE_MTO_DELIVERY:
        return NSE_MTO_DELIVERY_URL_TEMPLATE.format(date=date_token)
    if source is CollectionSource.NSE_ANNOUNCEMENTS:
        return NSE_ANNOUNCEMENTS_URL
    if source is CollectionSource.NSE_BOARD_MEETINGS:
        return NSE_BOARD_MEETINGS_URL
    if source is CollectionSource.NSE_INDIA_VIX:
        return NSE_INDIA_VIX_URL_TEMPLATE.format(date=date_token)
    if source is CollectionSource.USD_INR_REFERENCE:
        return USD_INR_REFERENCE_URL
    if source is CollectionSource.BRENT_CRUDE:
        return BRENT_CRUDE_URL
    return NSE_FII_DII_FLOWS_URL


def _default_vintage(source: CollectionSource) -> VintageType:
    if source in {
        CollectionSource.NSE_SEC_BHAVDATA_FULL,
        CollectionSource.NSE_MTO_DELIVERY,
        CollectionSource.NSE_INDIA_VIX,
        CollectionSource.USD_INR_REFERENCE,
        CollectionSource.BRENT_CRUDE,
    }:
        return VintageType.FINAL
    return VintageType.SNAPSHOT


def _normalize_content_type(value: str) -> str:
    cleaned = "".join(
        character for character in value.strip() if 32 <= ord(character) < 127
    )
    return cleaned[:_MAX_CONTENT_TYPE_CHARS]


def _html_challenge_code(body: bytes, content_type: str) -> str | None:
    content_type_lower = content_type.lower()
    snippet = body[:4096].decode("utf-8", errors="ignore").lower()
    stripped = snippet.lstrip()
    is_html = (
        "text/html" in content_type_lower
        or stripped.startswith(("<!doctype html", "<html", "<head", "<body", "<script"))
        or "<html" in snippet
    )
    if not is_html:
        return None
    if "text/html" in content_type_lower or any(
        marker in snippet for marker in _HTML_MARKERS
    ):
        return "HTML_CHALLENGE"
    return "HTML_RESPONSE"


def _failure_payload(
    status: CollectionStatus, error_code: str, *, byte_length: int = 0
) -> _FetchedPayload:
    return _FetchedPayload(
        status=status,
        body=None,
        content_type="",
        byte_length=byte_length,
        payload_sha256=None,
        missing_day=status is CollectionStatus.UNAVAILABLE,
        error_code=error_code,
    )


def _fetch_source(  # noqa: C901 - explicit bounded HTTP failure taxonomy
    url: str,
    *,
    fetch: HttpFetch,
    timeout_seconds: float,
    max_bytes: int,
) -> _FetchedPayload:
    try:
        status_code, content_type, body = fetch(
            url, timeout_seconds=timeout_seconds, max_bytes=max_bytes
        )
    except HttpFetchError as exc:
        if exc.code == "RESPONSE_TOO_LARGE":
            return _failure_payload(CollectionStatus.MALFORMED, exc.code)
        return _failure_payload(CollectionStatus.BLOCKED_UPSTREAM, exc.code)
    except TimeoutError:
        return _failure_payload(CollectionStatus.BLOCKED_UPSTREAM, "TRANSPORT_TIMEOUT")
    except (
        ConnectionResetError,
        ConnectionAbortedError,
        BrokenPipeError,
        http.client.HTTPException,
        OSError,
    ):
        return _failure_payload(CollectionStatus.BLOCKED_UPSTREAM, "HTTP2_RESET")
    except (TypeError, ValueError):
        return _failure_payload(CollectionStatus.MALFORMED, "INVALID_FETCH_RESULT")
    except Exception:  # noqa: BLE001 - fetch boundary must fail closed explicitly
        return _failure_payload(CollectionStatus.BLOCKED_UPSTREAM, "TRANSPORT_ERROR")
    if not 100 <= status_code <= 599:
        return _failure_payload(CollectionStatus.MALFORMED, "INVALID_FETCH_RESULT")
    clean_type = _normalize_content_type(content_type)
    if len(body) > max_bytes:
        return _FetchedPayload(
            status=CollectionStatus.MALFORMED,
            body=None,
            content_type=clean_type,
            byte_length=len(body),
            payload_sha256=None,
            missing_day=False,
            error_code="RESPONSE_TOO_LARGE",
        )
    digest = hashlib.sha256(body).hexdigest()
    if status_code in {204, 205, 404, 410}:
        return _FetchedPayload(
            status=CollectionStatus.UNAVAILABLE,
            body=body,
            content_type=clean_type,
            byte_length=len(body),
            payload_sha256=digest,
            missing_day=True,
            error_code=f"HTTP_{status_code}",
        )
    if status_code != 200:
        error_code = f"HTTP_{status_code}"
        status = (
            CollectionStatus.BLOCKED_UPSTREAM
            if status_code in {401, 403, 407, 429}
            or 300 <= status_code < 400
            or status_code >= 500
            else CollectionStatus.MALFORMED
        )
        return _FetchedPayload(
            status=status,
            body=body if len(body) <= 4096 else None,
            content_type=clean_type,
            byte_length=len(body),
            payload_sha256=digest,
            missing_day=False,
            error_code=error_code,
        )
    if not body:
        return _FetchedPayload(
            status=CollectionStatus.UNAVAILABLE,
            body=body,
            content_type=clean_type,
            byte_length=0,
            payload_sha256=digest,
            missing_day=True,
            error_code="EMPTY_RESPONSE",
        )
    html_code = _html_challenge_code(body, clean_type)
    if html_code is not None:
        return _FetchedPayload(
            status=CollectionStatus.BLOCKED_UPSTREAM,
            body=body if len(body) <= 4096 else None,
            content_type=clean_type,
            byte_length=len(body),
            payload_sha256=digest,
            missing_day=False,
            error_code=html_code,
        )
    return _FetchedPayload(
        status=CollectionStatus.COLLECTED,
        body=body,
        content_type=clean_type,
        byte_length=len(body),
        payload_sha256=digest,
        missing_day=False,
        error_code=None,
    )


def _make_receipt(
    *,
    source: CollectionSource,
    session: date,
    status: CollectionStatus,
    request_started_at_ist: datetime,
    response_completed_at_ist: datetime,
    decision_cutoff_ist: datetime | None,
    source_url: str,
    vintage_type: VintageType,
    row_count: int,
    byte_length: int,
    payload_sha256: str | None,
    missing_day: bool,
    error_code: str | None,
    content_type: str | None,
    flags: tuple[str, ...] = (),
) -> SourceCollectionReceipt:
    missing_reason = (
        None
        if status is CollectionStatus.COLLECTED or error_code is None
        else f"{status.value}:{error_code}"
    )
    normalized_started = _require_aware_ist(
        request_started_at_ist, "request_started_at_ist"
    )
    normalized_completed = _require_aware_ist(
        response_completed_at_ist, "response_completed_at_ist"
    )
    normalized_cutoff = (
        None
        if decision_cutoff_ist is None
        else _require_aware_ist(decision_cutoff_ist, "decision_cutoff_ist")
    )
    first_usable = (
        normalized_completed if status is CollectionStatus.COLLECTED else None
    )
    eligible_for_cutoff = (
        None if normalized_cutoff is None else normalized_completed <= normalized_cutoff
    )
    return SourceCollectionReceipt(
        source=source,
        session=session,
        status=status,
        observed_at_ist=normalized_completed,
        request_started_at_ist=normalized_started,
        response_completed_at_ist=normalized_completed,
        first_usable_at_ist=first_usable,
        decision_cutoff_ist=normalized_cutoff,
        eligible_for_decision_cutoff=eligible_for_cutoff,
        source_url=source_url,
        vintage_type=vintage_type,
        row_count=row_count,
        byte_length=byte_length,
        payload_sha256=payload_sha256,
        missing_day=missing_day,
        missing_reason=missing_reason,
        error_code=error_code,
        content_type=content_type,
        flags=flags,
    )


def _resolve_collection_clock(
    *,
    observed_at: datetime | None,
    clock: Callable[[], datetime] | None,
) -> Callable[[], datetime]:
    if observed_at is not None:
        if clock is not None:
            raise ValueError("observed_at cannot be combined with clock")
        raise ValueError(
            "observed_at cannot override post-fetch timing; use clock instead"
        )
    if clock is None:
        return lambda: datetime.now(IST)
    return clock


def _normalize_decision_cutoff(value: datetime | None) -> datetime | None:
    return None if value is None else _require_aware_ist(value, "decision_cutoff_ist")


def _fetch_with_causal_clock(
    url: str,
    *,
    fetch: HttpFetch,
    clock: Callable[[], datetime],
    timeout_seconds: float,
    max_bytes: int,
) -> tuple[_FetchedPayload, datetime, datetime]:
    request_started_at = _clock_observation(clock)
    fetched = _fetch_source(
        url,
        fetch=fetch,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
    )
    response_completed_at = _clock_observation(clock)
    if response_completed_at < request_started_at:
        raise _ClockOrderError("clock moved backwards during fetch")
    return fetched, request_started_at, response_completed_at


def _collect_source(
    source: CollectionSource,
    session: date,
    *,
    fetch: HttpFetch,
    observed_at: datetime | None,
    clock: Callable[[], datetime] | None,
    decision_cutoff_ist: datetime | None,
    timeout_seconds: float,
    max_bytes: int,
    default_vintage: VintageType,
    parser: Callable[[bytes, date, datetime], _ParsedPayload],
    fallback_malformed_code: str,
) -> SourceCollectionResult:
    url = _source_url(source, session)
    cutoff = _normalize_decision_cutoff(decision_cutoff_ist)
    resolved_clock = _resolve_collection_clock(observed_at=observed_at, clock=clock)
    fetched, request_started_at, response_completed_at = _fetch_with_causal_clock(
        url,
        fetch=fetch,
        clock=resolved_clock,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
    )
    effective_observed = response_completed_at
    if fetched.status is not CollectionStatus.COLLECTED or fetched.body is None:
        status = (
            fetched.status
            if fetched.status is not CollectionStatus.COLLECTED
            else CollectionStatus.MALFORMED
        )
        error_code = fetched.error_code or "UPSTREAM_FAILURE"
        receipt = _make_receipt(
            source=source,
            session=session,
            status=status,
            request_started_at_ist=request_started_at,
            response_completed_at_ist=response_completed_at,
            decision_cutoff_ist=cutoff,
            source_url=url,
            vintage_type=default_vintage,
            row_count=0,
            byte_length=fetched.byte_length,
            payload_sha256=fetched.payload_sha256,
            missing_day=fetched.missing_day,
            error_code=error_code,
            content_type=fetched.content_type or None,
        )
        return SourceCollectionResult(receipt=receipt, response_body=fetched.body)
    body = fetched.body
    try:
        parsed = parser(body, session, effective_observed)
    except CollectorMissingData as exc:
        status = CollectionStatus.UNAVAILABLE
        error_code = exc.code
        missing_day = True
    except CollectorPayloadError as exc:
        status = CollectionStatus.MALFORMED
        error_code = exc.code
        missing_day = False
    except OrthogonalEvidenceError:
        status = CollectionStatus.MALFORMED
        error_code = fallback_malformed_code
        missing_day = False
    except (
        ValueError,
        UnicodeError,
        csv.Error,
        json.JSONDecodeError,
        InvalidOperation,
    ):
        status = CollectionStatus.MALFORMED
        error_code = fallback_malformed_code
        missing_day = False
    else:
        receipt = _make_receipt(
            source=source,
            session=session,
            status=CollectionStatus.COLLECTED,
            request_started_at_ist=request_started_at,
            response_completed_at_ist=response_completed_at,
            decision_cutoff_ist=cutoff,
            source_url=url,
            vintage_type=parsed.vintage_type,
            row_count=len(parsed.records),
            byte_length=fetched.byte_length,
            payload_sha256=fetched.payload_sha256,
            missing_day=False,
            error_code=None,
            content_type=fetched.content_type or None,
            flags=parsed.flags,
        )
        return SourceCollectionResult(
            receipt=receipt,
            records=parsed.records,
            response_body=body,
        )
    receipt = _make_receipt(
        source=source,
        session=session,
        status=status,
        request_started_at_ist=request_started_at,
        response_completed_at_ist=response_completed_at,
        decision_cutoff_ist=cutoff,
        source_url=url,
        vintage_type=default_vintage,
        row_count=0,
        byte_length=fetched.byte_length,
        payload_sha256=fetched.payload_sha256,
        missing_day=missing_day,
        error_code=error_code,
        content_type=fetched.content_type or None,
    )
    return SourceCollectionResult(receipt=receipt, response_body=body)


def _decode_text(body: bytes) -> str:
    try:
        return body.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CollectorPayloadError("MALFORMED_ENCODING") from None


def _reject_json_constant(value: str) -> object:
    raise CollectorPayloadError("MALFORMED_JSON")


def _json_rows_list(document: object) -> tuple[list[object], dict[str, object]]:
    if isinstance(document, list):
        return cast(list[object], document), {}
    if not isinstance(document, dict):
        raise CollectorPayloadError("MALFORMED_JSON_SCHEMA")
    mapping = cast(dict[str, object], document)
    raw_rows: object = None
    for key in ("data", "results"):
        if key in mapping:
            raw_rows = mapping[key]
            break
    if not isinstance(raw_rows, list):
        raise CollectorPayloadError("MALFORMED_JSON_SCHEMA")
    metadata = {
        key: value for key, value in mapping.items() if key not in {"data", "results"}
    }
    return cast(list[object], raw_rows), metadata


def _parse_json_payload(body: bytes) -> _JsonPayload:
    text = _decode_text(body)
    if not text.strip():
        raise CollectorPayloadError("MALFORMED_JSON")
    try:
        document = cast(
            object,
            json.loads(text, parse_constant=_reject_json_constant),
        )
    except CollectorPayloadError:
        raise
    except (json.JSONDecodeError, ValueError):
        raise CollectorPayloadError("MALFORMED_JSON") from None
    raw_rows, metadata = _json_rows_list(document)
    rows: list[dict[str, object]] = []
    for item in raw_rows:
        if not isinstance(item, dict):
            raise CollectorPayloadError("MALFORMED_JSON_SCHEMA")
        row = cast(dict[str, object], item)
        if any(type(key) is not str for key in row):
            raise CollectorPayloadError("MALFORMED_JSON_SCHEMA")
        rows.append(row)
    return _JsonPayload(rows=tuple(rows), metadata=metadata)


def _csv_table(body: bytes) -> _CsvTable:
    text = _decode_text(body)
    if not text.strip():
        raise CollectorPayloadError("MALFORMED_CSV")
    try:
        raw_rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error:
        raise CollectorPayloadError("MALFORMED_CSV") from None
    nonempty = [row for row in raw_rows if any(cell.strip() for cell in row)]
    if not nonempty:
        raise CollectorPayloadError("MALFORMED_CSV")
    header = [cell.strip().casefold() for cell in nonempty[0]]
    if any(not cell for cell in header) or len(set(header)) != len(header):
        raise CollectorPayloadError("MALFORMED_CSV")
    rows: list[dict[str, str]] = []
    for raw_row in nonempty[1:]:
        if len(raw_row) != len(header):
            raise CollectorPayloadError("MALFORMED_CSV")
        rows.append(
            {name: value.strip() for name, value in zip(header, raw_row, strict=True)}
        )
    return _CsvTable(header=tuple(header), rows=tuple(rows))


def _fold_key(value: str) -> str:
    return re.sub(r"[\s_-]+", "", value).casefold()


def _lookup(row: Mapping[str, object], aliases: Sequence[str]) -> tuple[bool, object]:
    folded: dict[str, object] = {}
    for raw_key, value in row.items():
        if type(raw_key) is not str:
            raise CollectorPayloadError("MALFORMED_JSON_SCHEMA")
        key = _fold_key(raw_key)
        if key in folded:
            raise CollectorPayloadError("MALFORMED_JSON_SCHEMA")
        folded[key] = value
    for alias in aliases:
        key = _fold_key(alias)
        if key in folded:
            return True, folded[key]
    return False, None


def _clean_text(raw: object, field: str, *, max_len: int = _MAX_TEXT_CHARS) -> str:
    if not isinstance(raw, str):
        raise CollectorPayloadError("MALFORMED_SCHEMA")
    text = raw.strip()
    if not text or len(text) > max_len:
        raise CollectorPayloadError("MALFORMED_SCHEMA")
    if any(ord(character) < 32 or ord(character) == 127 for character in text):
        raise CollectorPayloadError("MALFORMED_SCHEMA")
    return text


def _required_field(row: Mapping[str, object], aliases: Sequence[str]) -> object:
    found, value = _lookup(row, aliases)
    if not found or value is None:
        raise CollectorPayloadError("MISSING_FIELD")
    return value


def _required_text_field(
    row: Mapping[str, object],
    aliases: Sequence[str],
    *,
    max_len: int = _MAX_TEXT_CHARS,
) -> str:
    return _clean_text(_required_field(row, aliases), "field", max_len=max_len)


def _required_text_field_from_aliases(
    row: Mapping[str, object],
    aliases: Sequence[str],
    *,
    max_len: int = _MAX_TEXT_CHARS,
    conflict_code: str | None = None,
) -> str:
    saw_blank = False
    values: list[str] = []
    for alias in aliases:
        found, value = _lookup(row, (alias,))
        if not found or value is None:
            continue
        if isinstance(value, str) and not value.strip():
            saw_blank = True
            continue
        cleaned = _clean_text(value, "field", max_len=max_len)
        if conflict_code is None:
            return cleaned
        values.append(cleaned)
    if values:
        first = values[0]
        if any(value != first for value in values[1:]):
            raise CollectorPayloadError(conflict_code or "CONFLICTING_ALIASES")
        return first
    if saw_blank:
        raise CollectorPayloadError("MALFORMED_SCHEMA")
    raise CollectorPayloadError("MISSING_FIELD")


def _optional_text_field(
    row: Mapping[str, object],
    aliases: Sequence[str],
    *,
    max_len: int = _MAX_TEXT_CHARS,
) -> str | None:
    found, value = _lookup(row, aliases)
    if not found or value is None:
        return None
    if isinstance(value, str) and value.strip() in {"", "-"}:
        return None
    return _clean_text(value, "field", max_len=max_len)


def _is_date_only_text(text: str) -> bool:
    if ":" in text:
        return False
    try:
        _parse_date_value(text)
    except CollectorPayloadError:
        raise CollectorPayloadError("MALFORMED_TIMESTAMP") from None
    return True


def _parse_optional_datetime(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise CollectorPayloadError("MALFORMED_TIMESTAMP")
    text = value.strip()
    if not text or text == "-":
        return None
    # A date-only value has no exact broadcast time; preserve it as missing
    # rather than letting datetime.fromisoformat fabricate midnight IST.
    if _is_date_only_text(text):
        return None
    iso_text = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(iso_text)
    except ValueError:
        parsed = None
        for format_string in _DATETIME_FORMATS:
            try:
                parsed = datetime.strptime(text, format_string)
            except ValueError:
                continue
            break
    if parsed is None:
        raise CollectorPayloadError("MALFORMED_TIMESTAMP")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=IST)
    return parsed.astimezone(IST)


def _required_date_field_from_aliases(
    row: Mapping[str, object],
    aliases: Sequence[str],
    *,
    conflict_code: str,
) -> date:
    parsed_values: list[date] = []
    saw_blank = False
    for alias in aliases:
        found, value = _lookup(row, (alias,))
        if not found or value is None:
            continue
        if isinstance(value, str) and not value.strip():
            saw_blank = True
            continue
        parsed_values.append(_parse_date_value(value))
    if not parsed_values:
        if saw_blank:
            raise CollectorPayloadError("MALFORMED_DATE")
        raise CollectorPayloadError("MISSING_FIELD")
    first = parsed_values[0]
    if any(value != first for value in parsed_values[1:]):
        raise CollectorPayloadError(conflict_code)
    return first


def _parse_date_value(value: object) -> date:
    if not isinstance(value, str):
        raise CollectorPayloadError("MALFORMED_DATE")
    text = value.strip()
    for format_string in _DATE_FORMATS:
        try:
            return datetime.strptime(text, format_string).date()
        except ValueError:
            continue
    raise CollectorPayloadError("MALFORMED_DATE")


def _publication_alias_value(
    row: Mapping[str, object], alias: str
) -> tuple[date, datetime | None] | None:
    found, value = _lookup(row, (alias,))
    if not found or value is None:
        return None
    if not isinstance(value, str):
        raise CollectorPayloadError("MALFORMED_TIMESTAMP")
    text = value.strip()
    if not text or text == "-":
        return None
    if _is_date_only_text(text):
        return _parse_date_value(text), None
    parsed = _parse_optional_datetime(value)
    if parsed is None:
        return None
    # _parse_optional_datetime normalizes precise values into IST.
    return parsed.date(), parsed


def _optional_broadcast_timestamp_field(
    row: Mapping[str, object],
) -> datetime | None:
    calendar_days: set[date] = set()
    concrete: set[datetime] = set()
    for alias in (
        "broadcast_at_ist",
        "broadcast_at",
        "broadcastDate",
        "broadcast_date",
        "an_dt",
    ):
        parsed_alias = _publication_alias_value(row, alias)
        if parsed_alias is None:
            continue
        day, parsed = parsed_alias
        calendar_days.add(day)
        if parsed is not None:
            concrete.add(parsed)
    if len(calendar_days) > 1 or len(concrete) > 1:
        raise CollectorPayloadError("CONFLICTING_BROADCAST_TIMESTAMP")
    if not concrete:
        return None
    return next(iter(concrete))


def _parse_decimal_text(
    value: object,
    *,
    positive: bool = False,
    allow_negative: bool = False,
) -> Decimal:
    if not isinstance(value, str):
        raise CollectorPayloadError("MALFORMED_NUMBER")
    text = value.strip()
    if not text or text in {"-", ".", "NA", "N/A"}:
        raise CollectorPayloadError("MISSING_VALUE")
    try:
        parsed = Decimal(text)
    except (InvalidOperation, ValueError):
        raise CollectorPayloadError("MALFORMED_NUMBER") from None
    if not parsed.is_finite() or abs(parsed) > _MAX_DECIMAL:
        raise CollectorPayloadError("MALFORMED_NUMBER")
    if positive and parsed <= 0:
        raise CollectorPayloadError("MALFORMED_NUMBER")
    if not allow_negative and parsed < 0:
        raise CollectorPayloadError("MALFORMED_NUMBER")
    return parsed


def _json_decimal(
    value: object,
    *,
    allow_negative: bool = False,
) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise CollectorPayloadError("MALFORMED_NUMBER")
    return _parse_decimal_text(
        str(value),
        allow_negative=allow_negative,
    )


def _validate_limits(timeout_seconds: float, max_bytes: int) -> None:
    if (
        type(timeout_seconds) is bool
        or not isfinite(timeout_seconds)
        or timeout_seconds <= 0
    ):
        raise ValueError("timeout_seconds must be positive")
    if type(max_bytes) is not int or max_bytes <= 0:
        raise ValueError("max_bytes must be a positive integer")


def _parse_sec_delivery(
    body: bytes, session: date, observed: datetime
) -> _ParsedPayload:
    del observed
    try:
        result = parse_nse_sec_bhavdata_delivery(body, expected_session=session)
    except OrthogonalEvidenceError:
        raise CollectorPayloadError("MALFORMED_CSV") from None
    return _ParsedPayload(records=tuple(result.rows), vintage_type=VintageType.FINAL)


def _parse_mto_delivery(
    body: bytes, session: date, observed: datetime
) -> _ParsedPayload:
    del observed
    try:
        result = parse_nse_mto_delivery(body, expected_session=session)
    except OrthogonalEvidenceError:
        raise CollectorPayloadError("MALFORMED_DAT") from None
    return _ParsedPayload(records=tuple(result.rows), vintage_type=VintageType.FINAL)


def _parse_announcements(
    body: bytes, session: date, observed: datetime
) -> _ParsedPayload:
    del session
    payload = _parse_json_payload(body)
    records: list[OrthogonalRecord] = []
    missing_broadcast = False
    for row in payload.rows:
        symbol = _required_text_field_from_aliases(
            row,
            ("symbol", "tradingsymbol"),
            max_len=64,
            conflict_code="CONFLICTING_SYMBOL",
        )
        isin = _optional_text_field(row, ("isin", "isinCode"), max_len=12)
        subject = _required_text_field(
            row, ("subject", "desc", "description", "sm_desc")
        )
        attachment = _optional_text_field(
            row,
            ("attachment_url", "attachment", "attchmntFile", "attchmntFileUrl"),
            max_len=_MAX_URL_CHARS,
        )
        broadcast = _optional_broadcast_timestamp_field(row)
        try:
            if broadcast is None:
                missing_broadcast = True
                records.append(
                    CorporateAnnouncementUnavailable(
                        source=CollectionSource.NSE_ANNOUNCEMENTS.value,
                        symbol=symbol,
                        first_observed_at_ist=observed,
                        missing_reason="broadcast_at_ist_missing",
                        isin=isin,
                        subject=subject,
                        attachment_url=attachment,
                    )
                )
            else:
                records.append(
                    CorporateAnnouncement(
                        broadcast_at_ist=broadcast,
                        first_observed_at_ist=observed,
                        symbol=symbol,
                        isin=isin,
                        subject=subject,
                        attachment_url=attachment,
                        source=CollectionSource.NSE_ANNOUNCEMENTS.value,
                    )
                )
        except OrthogonalEvidenceError:
            raise CollectorPayloadError("MALFORMED_ANNOUNCEMENT") from None
    flags = ("MISSING_BROADCAST_TIMESTAMP",) if missing_broadcast else ()
    return _ParsedPayload(
        records=tuple(records),
        vintage_type=VintageType.SNAPSHOT,
        flags=flags,
    )


def _parse_board_meetings(
    body: bytes, session: date, observed: datetime
) -> _ParsedPayload:
    del session
    payload = _parse_json_payload(body)
    records: list[OrthogonalRecord] = []
    missing_broadcast = False
    for row in payload.rows:
        symbol = _required_text_field_from_aliases(
            row,
            ("bm_symbol", "symbol", "tradingsymbol"),
            max_len=64,
            conflict_code="CONFLICTING_BOARD_MEETING_SYMBOL",
        )
        isin = _optional_text_field(
            row, ("bm_isin", "sm_isin", "isin", "isinCode"), max_len=12
        )
        meeting_date = _required_date_field_from_aliases(
            row,
            ("bm_date", "meeting_date", "meetingDate", "board_meeting_date"),
            conflict_code="CONFLICTING_BOARD_MEETING_DATE",
        )
        purpose = _required_text_field_from_aliases(
            row,
            ("bm_purpose", "purpose", "subject", "bm_desc", "desc"),
        )
        attachment = _optional_text_field(
            row,
            ("attachment_url", "attachment", "attchmntFile", "attchmntFileUrl"),
            max_len=_MAX_URL_CHARS,
        )
        broadcast = _optional_broadcast_timestamp_field(row)
        if broadcast is None:
            missing_broadcast = True
        try:
            records.append(
                BoardMeetingRecord(
                    symbol=symbol,
                    isin=isin,
                    meeting_date=meeting_date,
                    purpose=purpose,
                    broadcast_at_ist=broadcast,
                    first_observed_at_ist=observed,
                    attachment_url=attachment,
                    source=CollectionSource.NSE_BOARD_MEETINGS.value,
                )
            )
        except OrthogonalEvidenceError:
            raise CollectorPayloadError("MALFORMED_BOARD_MEETING") from None
    flags = ("MISSING_BROADCAST_TIMESTAMP",) if missing_broadcast else ()
    return _ParsedPayload(
        records=tuple(records),
        vintage_type=VintageType.SNAPSHOT,
        flags=flags,
    )


def _required_header(table: _CsvTable, names: Sequence[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    header_set = set(table.header)
    for name in names:
        folded = name.casefold()
        if folded not in header_set:
            raise CollectorPayloadError("MALFORMED_CSV_SCHEMA")
        mapping[name] = folded
    return mapping


def _parse_india_vix(body: bytes, session: date, observed: datetime) -> _ParsedPayload:
    table = _csv_table(body)
    columns = _required_header(
        table,
        (
            "Index Name",
            "Index Date",
            "Open Index Value",
            "High Index Value",
            "Low Index Value",
            "Closing Index Value",
        ),
    )
    matching_rows = [
        row
        for row in table.rows
        if row.get(columns["Index Name"], "").strip().upper() in _VIX_NAMES
    ]
    if not matching_rows:
        raise CollectorMissingData("VIX_ROW_MISSING")
    if len(matching_rows) != 1:
        raise CollectorPayloadError("DUPLICATE_VIX_ROW")
    row = matching_rows[0]
    row_session = _parse_date_value(row.get(columns["Index Date"], ""))
    if row_session != session:
        raise CollectorPayloadError("VIX_SESSION_MISMATCH")
    try:
        record = IndiaVixRecord(
            session=session,
            open_value=_parse_decimal_text(row.get(columns["Open Index Value"], "")),
            high_value=_parse_decimal_text(row.get(columns["High Index Value"], "")),
            low_value=_parse_decimal_text(row.get(columns["Low Index Value"], "")),
            close_value=_parse_decimal_text(
                row.get(columns["Closing Index Value"], "")
            ),
            source=CollectionSource.NSE_INDIA_VIX.value,
            first_observed_at_ist=observed,
        )
    except OrthogonalEvidenceError:
        raise CollectorPayloadError("MALFORMED_VIX_ROW") from None
    return _ParsedPayload(records=(record,), vintage_type=VintageType.FINAL)


def _parse_usd_inr(body: bytes, session: date, observed: datetime) -> _ParsedPayload:
    table = _csv_table(body)
    date_column = _find_csv_column(table, ("date", "observation_date"))
    rate_column = _find_csv_column(
        table, ("usd_inr_reference_rate", _USD_INR_SERIES_ID)
    )
    if date_column is None or rate_column is None:
        raise CollectorPayloadError("MALFORMED_CSV_SCHEMA")
    if not table.rows:
        raise CollectorMissingData("FX_ROW_MISSING")
    matching = [
        row
        for row in table.rows
        if _parse_date_value(row.get(date_column, "")) == session
    ]
    if not matching:
        raise CollectorMissingData("FX_SESSION_MISSING")
    if len(matching) != 1:
        raise CollectorPayloadError("DUPLICATE_FX_ROW")
    row = matching[0]
    raw_rate = row.get(rate_column, "").strip()
    if raw_rate in {"", ".", "-"}:
        raise CollectorMissingData("FX_VALUE_MISSING")
    basis_raw = row.get("basis", "").strip()
    basis = basis_raw or _USD_INR_REFERENCE_BASIS
    publication_text = row.get("publication_time_ist", "").strip()
    published = _parse_optional_datetime(publication_text) if publication_text else None
    try:
        record = UsdInrReferenceRecord(
            session=session,
            rate=_parse_decimal_text(raw_rate, positive=True),
            basis=basis,
            source=CollectionSource.USD_INR_REFERENCE.value,
            first_observed_at_ist=observed,
            source_published_at_ist=published,
        )
    except OrthogonalEvidenceError:
        raise CollectorPayloadError("MALFORMED_FX_ROW") from None
    return _ParsedPayload(records=(record,), vintage_type=VintageType.FINAL)


def _find_csv_column(table: _CsvTable, candidates: Sequence[str]) -> str | None:
    header = set(table.header)
    for candidate in candidates:
        folded = candidate.casefold()
        if folded in header:
            return folded
    return None


def _parse_brent_crude(
    body: bytes, session: date, observed: datetime
) -> _ParsedPayload:
    table = _csv_table(body)
    date_column = _find_csv_column(table, ("observation_date", "date"))
    value_column = _find_csv_column(table, (_BRENT_SERIES_ID, "close_usd_per_barrel"))
    if date_column is None or value_column is None:
        raise CollectorPayloadError("MALFORMED_CSV_SCHEMA")
    if not table.rows:
        raise CollectorMissingData("BRENT_ROW_MISSING")
    matching = [
        row
        for row in table.rows
        if _parse_date_value(row.get(date_column, "")) == session
    ]
    if not matching:
        raise CollectorMissingData("BRENT_SESSION_MISSING")
    if len(matching) != 1:
        raise CollectorPayloadError("DUPLICATE_BRENT_ROW")
    raw_value = matching[0].get(value_column, "").strip()
    if raw_value in {"", ".", "-"}:
        raise CollectorMissingData("BRENT_VALUE_MISSING")
    try:
        record = BrentCrudeRecord(
            session=session,
            close_usd_per_barrel=_parse_decimal_text(raw_value, positive=True),
            benchmark="BRENT_CRUDE",
            series_id=_BRENT_SERIES_ID,
            unit="USD_PER_BARREL",
            source=CollectionSource.BRENT_CRUDE.value,
            first_observed_at_ist=observed,
        )
    except OrthogonalEvidenceError:
        raise CollectorPayloadError("MALFORMED_BRENT_ROW") from None
    return _ParsedPayload(records=(record,), vintage_type=VintageType.FINAL)


def _canonical_flow_category(value: str) -> str:
    upper = value.strip().upper().replace(" ", "")
    if upper in {"FII", "FPI", "FII/FPI", "FII/FPI/", "FII/FPI*"}:
        return "FII"
    if upper == "DII":
        return "DII"
    raise CollectorPayloadError("UNEXPECTED_FLOW_CATEGORY")


def _flow_json_decimal(value: object, *, allow_negative: bool = False) -> Decimal:
    if isinstance(value, str) and re.fullmatch(
        r"-?(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d+)?",
        value.strip(),
    ):
        value = value.strip().replace(",", "")
    return _json_decimal(value, allow_negative=allow_negative)


def _flow_vintage_indicator(  # noqa: C901 - explicit vintage field aliases
    row: Mapping[str, object],
) -> VintageType | None:
    candidates: list[VintageType] = []
    for aliases in (
        ("vintage_type", "vintage", "flow_vintage"),
        ("data_type", "report_type"),
    ):
        for alias in aliases:
            found, raw = _lookup(row, (alias,))
            if not found or raw is None:
                continue
            if isinstance(raw, str) and not raw.strip():
                continue
            if not isinstance(raw, str):
                raise CollectorPayloadError("MALFORMED_VINTAGE")
            vintage_text = raw.strip().upper()
            if vintage_text == "PROVISIONAL":
                candidates.append(VintageType.PROVISIONAL)
            elif vintage_text == "FINAL":
                candidates.append(VintageType.FINAL)
            elif vintage_text in {"UNKNOWN", "UNSPECIFIED"}:
                candidates.append(VintageType.UNKNOWN)
            else:
                raise CollectorPayloadError("MALFORMED_VINTAGE")
    for alias in ("provisional", "is_provisional"):
        found, raw = _lookup(row, (alias,))
        if not found or raw is None:
            continue
        if isinstance(raw, str) and not raw.strip():
            continue
        if type(raw) is not bool:
            raise CollectorPayloadError("MALFORMED_VINTAGE")
        candidates.append(VintageType.PROVISIONAL if raw else VintageType.FINAL)
    if not candidates:
        return None
    if len(set(candidates)) != 1:
        raise CollectorPayloadError("CONFLICTING_VINTAGE")
    return candidates[0]


def _parse_fii_dii_flows(
    body: bytes, session: date, observed: datetime
) -> _ParsedPayload:
    del observed
    payload = _parse_json_payload(body)
    if not payload.rows:
        raise CollectorMissingData("NO_ROWS")
    records: list[OrthogonalRecord] = []
    seen_categories: set[str] = set()
    vintages: set[VintageType] = set()
    envelope_vintage = _flow_vintage_indicator(payload.metadata)
    for row in payload.rows:
        row_session = _parse_date_value(
            _required_field(row, ("date", "session", "trade_date"))
        )
        if row_session != session:
            continue
        category = _canonical_flow_category(
            _required_text_field(row, ("category", "flow_type", "type"), max_len=64)
        )
        if category in seen_categories:
            raise CollectorPayloadError("DUPLICATE_FLOW_CATEGORY")
        seen_categories.add(category)
        row_vintage = _flow_vintage_indicator(row)
        if (
            envelope_vintage is not None
            and row_vintage is not None
            and row_vintage is not envelope_vintage
        ):
            raise CollectorPayloadError("CONFLICTING_VINTAGE")
        vintage = row_vintage if row_vintage is not None else envelope_vintage
        if vintage is None:
            # The live NSE endpoint omits any provisional/final tag; preserve
            # that absence as UNKNOWN rather than guessing a vintage.
            vintage = VintageType.UNKNOWN
        vintages.add(vintage)
        try:
            records.append(
                FiiDiiFlowVintage(
                    session=session,
                    category=category,
                    buy_value_cr=_flow_json_decimal(
                        _required_field(
                            row, ("buy_value_cr", "buyValue", "buyValueCr", "buy")
                        )
                    ),
                    sell_value_cr=_flow_json_decimal(
                        _required_field(
                            row,
                            ("sell_value_cr", "sellValue", "sellValueCr", "sell"),
                        )
                    ),
                    net_value_cr=_flow_json_decimal(
                        _required_field(
                            row, ("net_value_cr", "netValue", "netValueCr", "net")
                        ),
                        allow_negative=True,
                    ),
                    vintage_type=vintage,
                )
            )
        except OrthogonalEvidenceError:
            raise CollectorPayloadError("MALFORMED_FLOW_ROW") from None
    if not records:
        raise CollectorMissingData("FLOW_SESSION_MISSING")
    if len(vintages) != 1:
        raise CollectorPayloadError("MIXED_FLOW_VINTAGES")
    flags = tuple(
        f"MISSING_FLOW_CATEGORY_{category}"
        for category in ("FII", "DII")
        if category not in seen_categories
    )
    return _ParsedPayload(
        records=tuple(records),
        vintage_type=next(iter(vintages)),
        flags=flags,
    )


def collect_nse_sec_bhavdata_delivery(
    session: date | str,
    *,
    fetch: HttpFetch,
    observed_at: datetime | None = None,
    clock: Callable[[], datetime] | None = None,
    decision_cutoff_ist: datetime | None = None,
    timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
) -> SourceCollectionResult:
    _validate_limits(timeout_seconds, max_bytes)
    return _collect_source(
        CollectionSource.NSE_SEC_BHAVDATA_FULL,
        _coerce_session_value(session),
        fetch=fetch,
        observed_at=observed_at,
        clock=clock,
        decision_cutoff_ist=decision_cutoff_ist,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        default_vintage=VintageType.FINAL,
        parser=_parse_sec_delivery,
        fallback_malformed_code="MALFORMED_CSV",
    )


def collect_nse_mto_delivery(
    session: date | str,
    *,
    fetch: HttpFetch,
    observed_at: datetime | None = None,
    clock: Callable[[], datetime] | None = None,
    decision_cutoff_ist: datetime | None = None,
    timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
) -> SourceCollectionResult:
    _validate_limits(timeout_seconds, max_bytes)
    return _collect_source(
        CollectionSource.NSE_MTO_DELIVERY,
        _coerce_session_value(session),
        fetch=fetch,
        observed_at=observed_at,
        clock=clock,
        decision_cutoff_ist=decision_cutoff_ist,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        default_vintage=VintageType.FINAL,
        parser=_parse_mto_delivery,
        fallback_malformed_code="MALFORMED_DAT",
    )


def collect_nse_announcements(
    session: date | str,
    *,
    fetch: HttpFetch,
    observed_at: datetime | None = None,
    clock: Callable[[], datetime] | None = None,
    decision_cutoff_ist: datetime | None = None,
    timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
) -> SourceCollectionResult:
    _validate_limits(timeout_seconds, max_bytes)
    return _collect_source(
        CollectionSource.NSE_ANNOUNCEMENTS,
        _coerce_session_value(session),
        fetch=fetch,
        observed_at=observed_at,
        clock=clock,
        decision_cutoff_ist=decision_cutoff_ist,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        default_vintage=VintageType.SNAPSHOT,
        parser=_parse_announcements,
        fallback_malformed_code="MALFORMED_JSON",
    )


def collect_nse_board_meetings(
    session: date | str,
    *,
    fetch: HttpFetch,
    observed_at: datetime | None = None,
    clock: Callable[[], datetime] | None = None,
    decision_cutoff_ist: datetime | None = None,
    timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
) -> SourceCollectionResult:
    _validate_limits(timeout_seconds, max_bytes)
    return _collect_source(
        CollectionSource.NSE_BOARD_MEETINGS,
        _coerce_session_value(session),
        fetch=fetch,
        observed_at=observed_at,
        clock=clock,
        decision_cutoff_ist=decision_cutoff_ist,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        default_vintage=VintageType.SNAPSHOT,
        parser=_parse_board_meetings,
        fallback_malformed_code="MALFORMED_JSON",
    )


def collect_india_vix(
    session: date | str,
    *,
    fetch: HttpFetch,
    observed_at: datetime | None = None,
    clock: Callable[[], datetime] | None = None,
    decision_cutoff_ist: datetime | None = None,
    timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
) -> SourceCollectionResult:
    _validate_limits(timeout_seconds, max_bytes)
    return _collect_source(
        CollectionSource.NSE_INDIA_VIX,
        _coerce_session_value(session),
        fetch=fetch,
        observed_at=observed_at,
        clock=clock,
        decision_cutoff_ist=decision_cutoff_ist,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        default_vintage=VintageType.FINAL,
        parser=_parse_india_vix,
        fallback_malformed_code="MALFORMED_CSV",
    )


def collect_usd_inr_reference(
    session: date | str,
    *,
    fetch: HttpFetch,
    observed_at: datetime | None = None,
    clock: Callable[[], datetime] | None = None,
    decision_cutoff_ist: datetime | None = None,
    timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
) -> SourceCollectionResult:
    _validate_limits(timeout_seconds, max_bytes)
    return _collect_source(
        CollectionSource.USD_INR_REFERENCE,
        _coerce_session_value(session),
        fetch=fetch,
        observed_at=observed_at,
        clock=clock,
        decision_cutoff_ist=decision_cutoff_ist,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        default_vintage=VintageType.FINAL,
        parser=_parse_usd_inr,
        fallback_malformed_code="MALFORMED_CSV",
    )


def collect_brent_crude(
    session: date | str,
    *,
    fetch: HttpFetch,
    observed_at: datetime | None = None,
    clock: Callable[[], datetime] | None = None,
    decision_cutoff_ist: datetime | None = None,
    timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
) -> SourceCollectionResult:
    _validate_limits(timeout_seconds, max_bytes)
    return _collect_source(
        CollectionSource.BRENT_CRUDE,
        _coerce_session_value(session),
        fetch=fetch,
        observed_at=observed_at,
        clock=clock,
        decision_cutoff_ist=decision_cutoff_ist,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        default_vintage=VintageType.FINAL,
        parser=_parse_brent_crude,
        fallback_malformed_code="MALFORMED_CSV",
    )


def collect_fii_dii_flows(
    session: date | str,
    *,
    fetch: HttpFetch,
    observed_at: datetime | None = None,
    clock: Callable[[], datetime] | None = None,
    decision_cutoff_ist: datetime | None = None,
    timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
) -> SourceCollectionResult:
    _validate_limits(timeout_seconds, max_bytes)
    return _collect_source(
        CollectionSource.NSE_FII_DII_FLOWS,
        _coerce_session_value(session),
        fetch=fetch,
        observed_at=observed_at,
        clock=clock,
        decision_cutoff_ist=decision_cutoff_ist,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        default_vintage=VintageType.SNAPSHOT,
        parser=_parse_fii_dii_flows,
        fallback_malformed_code="MALFORMED_JSON",
    )


def _relative_manifest_path(root: Path, manifest_path: Path) -> str:
    try:
        return manifest_path.relative_to(root).as_posix()
    except ValueError:
        return manifest_path.name


def _receipt_document(receipt: SourceCollectionReceipt) -> dict[str, object]:
    return {
        "source": receipt.source.value,
        "session": receipt.session.isoformat(),
        "status": receipt.status.value,
        "request_started_at_ist": (
            receipt.request_started_at_ist.isoformat()
            if receipt.request_started_at_ist is not None
            else None
        ),
        "response_completed_at_ist": (
            receipt.response_completed_at_ist.isoformat()
            if receipt.response_completed_at_ist is not None
            else None
        ),
        "observed_at_ist": receipt.observed_at_ist.isoformat(),
        "first_usable_at_ist": (
            receipt.first_usable_at_ist.isoformat()
            if receipt.first_usable_at_ist is not None
            else None
        ),
        "decision_cutoff_ist": (
            receipt.decision_cutoff_ist.isoformat()
            if receipt.decision_cutoff_ist is not None
            else None
        ),
        "eligible_for_decision_cutoff": receipt.eligible_for_decision_cutoff,
        "source_url": receipt.source_url,
        "vintage_type": receipt.vintage_type.value,
        "row_count": receipt.row_count,
        "byte_length": receipt.byte_length,
        "payload_sha256": receipt.payload_sha256,
        "missing_day": receipt.missing_day,
        "missing_reason": receipt.missing_reason,
        "error_code": receipt.error_code,
        "content_type": receipt.content_type,
        "flags": list(receipt.flags),
        "artifact_manifest_path": receipt.artifact_manifest_path,
    }


def _unexpected_failure_result(
    source: CollectionSource,
    session: date,
    *,
    clock: Callable[[], datetime],
    decision_cutoff_ist: datetime | None,
) -> SourceCollectionResult:
    observed_at = _clock_observation(clock)
    url = _source_url(source, session)
    receipt = _make_receipt(
        source=source,
        session=session,
        status=CollectionStatus.MALFORMED,
        request_started_at_ist=observed_at,
        response_completed_at_ist=observed_at,
        decision_cutoff_ist=decision_cutoff_ist,
        source_url=url,
        vintage_type=_default_vintage(source),
        row_count=0,
        byte_length=0,
        payload_sha256=None,
        missing_day=False,
        error_code="COLLECTOR_EXCEPTION",
        content_type=None,
    )
    return SourceCollectionResult(receipt=receipt)


_SOURCE_SPECS: Final[
    dict[
        CollectionSource,
        tuple[VintageType, Callable[[bytes, date, datetime], _ParsedPayload], str],
    ]
] = {
    CollectionSource.NSE_SEC_BHAVDATA_FULL: (
        VintageType.FINAL,
        _parse_sec_delivery,
        "MALFORMED_CSV",
    ),
    CollectionSource.NSE_MTO_DELIVERY: (
        VintageType.FINAL,
        _parse_mto_delivery,
        "MALFORMED_CSV",
    ),
    CollectionSource.NSE_ANNOUNCEMENTS: (
        VintageType.SNAPSHOT,
        _parse_announcements,
        "MALFORMED_JSON",
    ),
    CollectionSource.NSE_BOARD_MEETINGS: (
        VintageType.SNAPSHOT,
        _parse_board_meetings,
        "MALFORMED_JSON",
    ),
    CollectionSource.NSE_INDIA_VIX: (
        VintageType.FINAL,
        _parse_india_vix,
        "MALFORMED_CSV",
    ),
    CollectionSource.USD_INR_REFERENCE: (
        VintageType.FINAL,
        _parse_usd_inr,
        "MALFORMED_CSV",
    ),
    CollectionSource.BRENT_CRUDE: (
        VintageType.FINAL,
        _parse_brent_crude,
        "MALFORMED_CSV",
    ),
    CollectionSource.NSE_FII_DII_FLOWS: (
        VintageType.SNAPSHOT,
        _parse_fii_dii_flows,
        "MALFORMED_JSON",
    ),
}


def _collect_one_after_fetch(
    source: CollectionSource,
    session: date,
    *,
    fetch: HttpFetch,
    clock: Callable[[], datetime],
    decision_cutoff_ist: datetime | None,
    timeout_seconds: float,
    max_bytes: int,
) -> SourceCollectionResult:
    default_vintage, parser, fallback_malformed_code = _SOURCE_SPECS[source]
    return _collect_source(
        source,
        session,
        fetch=fetch,
        observed_at=None,
        clock=clock,
        decision_cutoff_ist=decision_cutoff_ist,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        default_vintage=default_vintage,
        parser=parser,
        fallback_malformed_code=fallback_malformed_code,
    )


def _write_slot_or_reuse(
    root_path: Path,
    payload: bytes,
    *,
    source: str,
    url: str,
    session: date,
    vintage_type: VintageType,
    observed_at_ist: datetime,
) -> OrthogonalArtifact:
    try:
        return write_orthogonal_artifact(
            root_path,
            payload,
            source=source,
            url=url,
            session=session,
            vintage_type=vintage_type,
            status=ArtifactStatus.OK,
            fetched_at_ist=observed_at_ist,
        )
    except OrthogonalEvidenceError:
        # On a later same-session rerun with identical payload/metadata, reuse
        # the retained immutable artifact without altering its original fetch time.
        return write_orthogonal_artifact(
            root_path,
            payload,
            source=source,
            url=url,
            session=session,
            vintage_type=vintage_type,
            status=ArtifactStatus.OK,
            fetched_at_ist=None,
        )


def _write_or_reuse_artifact(
    root_path: Path,
    payload: bytes,
    *,
    source: str,
    url: str,
    session: date,
    vintage_type: VintageType,
    observed_at_ist: datetime,
) -> OrthogonalArtifact:
    try:
        return _write_slot_or_reuse(
            root_path,
            payload,
            source=source,
            url=url,
            session=session,
            vintage_type=vintage_type,
            observed_at_ist=observed_at_ist,
        )
    except OrthogonalEvidenceError:
        if vintage_type is not VintageType.SNAPSHOT:
            raise
        # Updated same-session SNAPSHOT payloads (e.g., new announcements
        # after an earlier capture) get a distinct digest-keyed slot so
        # neither snapshot is clobbered or dropped.
        digest = hashlib.sha256(payload).hexdigest()[:12]
        return _write_slot_or_reuse(
            root_path,
            payload,
            source=f"{source}-{digest}",
            url=url,
            session=session,
            vintage_type=vintage_type,
            observed_at_ist=observed_at_ist,
        )


def _write_coverage_artifact(
    root_path: Path,
    coverage_payload: bytes,
    *,
    session: date,
    observed_at_ist: datetime,
) -> OrthogonalArtifact:
    return _write_or_reuse_artifact(
        root_path,
        coverage_payload,
        source=COVERAGE_SOURCE,
        url=COVERAGE_URL,
        session=session,
        vintage_type=VintageType.SNAPSHOT,
        observed_at_ist=observed_at_ist,
    )


def collect_daily_orthogonal_bundle(  # noqa: C901 - sequential bundle assembly
    storage_root: Path | str,
    *,
    session: date | str,
    fetch: HttpFetch | None = None,
    clock: Callable[[], datetime] | None = None,
    sleep: Callable[[float], None] | None = None,
    sources: Sequence[CollectionSource | str] | None = None,
    spacing_seconds: float = DEFAULT_POLITE_SPACING_SECONDS,
    decision_cutoff_ist: datetime | None = None,
    timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
    dry_run: bool = False,
) -> DailyOrthogonalBundle:
    _validate_limits(timeout_seconds, max_bytes)
    if (
        type(spacing_seconds) is bool
        or not isfinite(spacing_seconds)
        or spacing_seconds < 0
    ):
        raise ValueError("spacing_seconds must be non-negative")
    session_date = _coerce_session_value(session)
    cutoff = _normalize_decision_cutoff(decision_cutoff_ist)
    fetch_fn: HttpFetch = UrllibHttpFetch() if fetch is None else fetch
    clock_fn: Callable[[], datetime] = (
        (lambda: datetime.now(IST)) if clock is None else clock
    )
    sleeper: Callable[[float], None] = time.sleep if sleep is None else sleep
    selected: list[CollectionSource] = []
    if sources is None:
        selected.extend(SOURCE_ORDER)
    else:
        for raw_source in sources:
            source = _coerce_source_value(raw_source)
            if source in selected:
                raise ValueError("duplicate collection source")
            selected.append(source)
    collected: list[SourceCollectionResult] = []
    for index, source in enumerate(selected):
        try:
            result = _collect_one_after_fetch(
                source,
                session_date,
                fetch=fetch_fn,
                clock=clock_fn,
                decision_cutoff_ist=cutoff,
                timeout_seconds=timeout_seconds,
                max_bytes=max_bytes,
            )
        except _ClockOrderError:
            raise
        except Exception:  # noqa: BLE001 - isolate one source from siblings
            result = _unexpected_failure_result(
                source,
                session_date,
                clock=clock_fn,
                decision_cutoff_ist=cutoff,
            )
        collected.append(result)
        if index < len(selected) - 1 and spacing_seconds > 0:
            sleeper(float(spacing_seconds))
    root_path = Path(storage_root)
    results: list[SourceCollectionResult] = []
    for result in collected:
        receipt = result.receipt
        artifact: OrthogonalArtifact | None = None
        records = result.records
        response_body = result.response_body
        if (
            not dry_run
            and receipt.status is CollectionStatus.COLLECTED
            and response_body is not None
        ):
            try:
                artifact = _write_or_reuse_artifact(
                    root_path,
                    response_body,
                    source=receipt.source.value,
                    url=receipt.source_url,
                    session=session_date,
                    vintage_type=receipt.vintage_type,
                    observed_at_ist=receipt.observed_at_ist,
                )
            except (OrthogonalEvidenceError, OSError):
                error_receipt = _make_receipt(
                    source=receipt.source,
                    session=session_date,
                    status=CollectionStatus.MALFORMED,
                    request_started_at_ist=(
                        receipt.request_started_at_ist or receipt.observed_at_ist
                    ),
                    response_completed_at_ist=receipt.observed_at_ist,
                    decision_cutoff_ist=receipt.decision_cutoff_ist,
                    source_url=receipt.source_url,
                    vintage_type=receipt.vintage_type,
                    row_count=0,
                    byte_length=receipt.byte_length,
                    payload_sha256=receipt.payload_sha256,
                    missing_day=False,
                    error_code="ARTIFACT_CONFLICT",
                    content_type=receipt.content_type,
                )
                results.append(
                    SourceCollectionResult(
                        receipt=error_receipt,
                        records=(),
                        response_body=None,
                    )
                )
                continue
            receipt = replace(
                receipt,
                artifact_manifest_path=_relative_manifest_path(
                    root_path, artifact.manifest_path
                ),
            )
        elif dry_run or receipt.status is not CollectionStatus.COLLECTED:
            artifact = None
        results.append(
            SourceCollectionResult(
                receipt=receipt,
                records=records,
                response_body=response_body,
                artifact=artifact,
            )
        )
    result_docs = [_receipt_document(result.receipt) for result in results]
    status_counts = {
        status.value: sum(1 for result in results if result.receipt.status is status)
        for status in CollectionStatus
    }
    if results:
        coverage_observed = max(result.receipt.observed_at_ist for result in results)
    else:
        coverage_observed = _clock_observation(clock_fn)
    coverage_document: dict[str, Any] = {
        "schema": COVERAGE_SCHEMA,
        "session": session_date.isoformat(),
        "observed_at_ist": coverage_observed.isoformat(),
        "all_collected": all(
            result.receipt.status is CollectionStatus.COLLECTED for result in results
        ),
        "source_count": len(results),
        "status_counts": status_counts,
        "missing_day_sources": sorted(
            result.receipt.source.value
            for result in results
            if result.receipt.missing_day
        ),
        "blocked_sources": sorted(
            result.receipt.source.value
            for result in results
            if result.receipt.status is CollectionStatus.BLOCKED_UPSTREAM
        ),
        "malformed_sources": sorted(
            result.receipt.source.value
            for result in results
            if result.receipt.status is CollectionStatus.MALFORMED
        ),
        "unavailable_sources": sorted(
            result.receipt.source.value
            for result in results
            if result.receipt.status is CollectionStatus.UNAVAILABLE
        ),
        "sources": result_docs,
    }
    coverage_artifact: OrthogonalArtifact | None = None
    coverage_manifest_path: str | None = None
    if not dry_run:
        coverage_payload = (
            json.dumps(
                coverage_document,
                allow_nan=False,
                ensure_ascii=True,
                separators=(",", ":"),
                sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")
        coverage_artifact = _write_coverage_artifact(
            root_path,
            coverage_payload,
            session=session_date,
            observed_at_ist=coverage_observed,
        )
        coverage_manifest_path = _relative_manifest_path(
            root_path, coverage_artifact.manifest_path
        )
    return DailyOrthogonalBundle(
        session=session_date,
        observed_at_ist=coverage_observed,
        dry_run=dry_run,
        results=tuple(results),
        coverage_document=coverage_document,
        coverage_artifact=coverage_artifact,
        coverage_manifest_path=coverage_manifest_path,
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    fetch: HttpFetch | None = None,
    clock: Callable[[], datetime] | None = None,
    sleep: Callable[[float], None] | None = None,
    spacing_seconds: float = DEFAULT_POLITE_SPACING_SECONDS,
    timeout_seconds: float = DEFAULT_HTTP_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
) -> int:
    parser = argparse.ArgumentParser(
        description="Collector for prospective free orthogonal evidence sources"
    )
    parser.add_argument("--storage-root", type=Path, required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--sources", nargs="+", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--output", choices=("json",), default="json")
    args = parser.parse_args(argv)
    try:
        session_date = _coerce_session_value(args.session)
        raw_sources = cast(list[str] | None, args.sources)
        selected: list[CollectionSource] | None = None
        if raw_sources is not None:
            selected = []
            for raw_token in raw_sources:
                for piece in raw_token.split(","):
                    if not piece.strip():
                        raise ValueError("invalid collection source")
                    selected.append(_coerce_source_value(piece))
        bundle = collect_daily_orthogonal_bundle(
            args.storage_root,
            session=session_date,
            fetch=fetch,
            clock=clock,
            sleep=sleep,
            sources=selected,
            spacing_seconds=spacing_seconds,
            timeout_seconds=timeout_seconds,
            max_bytes=max_bytes,
            dry_run=bool(args.dry_run),
        )
    except (OrthogonalEvidenceError, ValueError, OSError):
        print(
            json.dumps(
                {"status": "ERROR", "error": "COLLECTION_REQUEST_INVALID"},
                sort_keys=True,
            )
        )
        return 2
    print(json.dumps(bundle.to_document(), indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
