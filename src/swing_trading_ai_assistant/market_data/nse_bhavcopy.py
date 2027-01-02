"""Official NSE bhavcopy daily OHLCV with split/bonus adjustment.

The adapter is provider-neutral: it returns ``DailyProviderBar`` values and
keeps raw source identity, raw bytes, and corporate-action evidence separate
from the adjusted projection. It never fabricates a missing session, identity,
or corporate action.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import stat
import tempfile
import zipfile
import zlib
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Final, Literal, cast

from .daily_candle_provider import (
    CanonicalEquityInstrument,
    DailyProviderBar,
    DailyProviderError,
    DailyProviderRateLimited,
)
from .http import (
    DEFAULT_USER_AGENT,
    HttpResponse,
    HttpResponseBodyTooLarge,
    HttpResponseHeadersInvalid,
    HttpTransport,
    HttpTransportError,
    ProviderErrorCategory,
    UrllibHttpTransport,
)

PROVIDER_ID: Final = "nse-bhavcopy"
PROVIDER_SOURCE: Final = "nse-bhavcopy-cm@v1"
PRICE_BASIS: Final = "NSE_BHAVCOPY_SOURCE_REPORTED_OHLC"
VOLUME_BASIS: Final = "NSE_BHAVCOPY_SOURCE_REPORTED_VOLUME"
ADJUSTMENT_BASIS: Final = "SPLIT_AND_BONUS_ADJUSTED"
UDIFF_START: Final = date(2024, 1, 1)
_SOURCE_PROFILE: Final = "nse-cm-bhavcopy@v1"
_PARSER_VERSION: Final = "nse-bhavcopy-parser@v2"

_MAX_BODY_BYTES: Final = 8 * 1024 * 1024
_MAX_CSV_BYTES: Final = 16 * 1024 * 1024
_MAX_CORPORATE_ACTION_BYTES: Final = 16 * 1024 * 1024
_MAX_RAW_ZIP_BYTES: Final = 16 * 1024 * 1024
_MAX_SIDECAR_BYTES: Final = 1024 * 1024
_MAX_EVENTS_PER_YEAR: Final = 20_000
_MAX_REQUESTS: Final = 5_000
_MAX_NUMBER: Final = Decimal("1e18")
_MAX_VOLUME: Final = (1 << 63) - 1
_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
_SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,63}\Z")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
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
_HEADERS: Final = {
    "User-Agent": DEFAULT_USER_AGENT,
    "Accept": "application/zip,text/csv,application/json",
}
_UDIFF_REQUIRED_COLUMNS: Final = frozenset(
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
_LEGACY_REQUIRED_COLUMNS: Final = frozenset(
    {
        "SYMBOL",
        "SERIES",
        "OPEN",
        "HIGH",
        "LOW",
        "CLOSE",
        "TOTTRDQTY",
        "TIMESTAMP",
        "ISIN",
    }
)


@dataclass(frozen=True, slots=True)
class _SourceRow:
    session: date
    isin: str
    symbol: str
    series: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


@dataclass(frozen=True, slots=True)
class _SourceSession:
    session: date
    format: Literal["legacy", "udiff"]
    url: str
    sha256: str
    rows: tuple[_SourceRow, ...]
    invalid_keys: frozenset[str]


@dataclass(frozen=True, slots=True)
class _CorporateAction:
    symbol: str
    isin: str | None
    ex_date: date
    subject: str
    factor: Decimal


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _parse_decimal(value: object, field: str) -> Decimal:
    if not isinstance(value, str):
        raise ValueError(f"invalid {field}")
    text = value.strip()
    if not text:
        raise ValueError(f"missing {field}")
    try:
        parsed = Decimal(text)
    except (InvalidOperation, ValueError):
        raise ValueError(f"invalid {field}") from None
    if not parsed.is_finite() or not 0 < parsed <= _MAX_NUMBER:
        raise ValueError(f"invalid {field}")
    return parsed


def _parse_volume(value: object) -> int:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("missing volume")
    try:
        parsed = Decimal(value.strip())
    except (InvalidOperation, ValueError):
        raise ValueError("invalid volume") from None
    if (
        not parsed.is_finite()
        or parsed < 0
        or parsed != parsed.to_integral_value()
        or parsed > _MAX_VOLUME
    ):
        raise ValueError("invalid volume")
    return int(parsed)


def _parse_session_date(value: object, formats: tuple[str, ...]) -> date:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("missing session date")
    for format_string in formats:
        try:
            return datetime.strptime(value.strip(), format_string).date()
        except ValueError:
            continue
    raise ValueError("invalid session date")


def _session_url(session: date) -> str:
    if session >= UDIFF_START:
        return (
            "https://nsearchives.nseindia.com/content/cm/"
            f"BhavCopy_NSE_CM_0_0_0_{session:%Y%m%d}_F_0000.csv.zip"
        )
    month = session.strftime("%b").upper()
    return (
        "https://nsearchives.nseindia.com/content/historical/EQUITIES/"
        f"{session:%Y}/{month}/cm{session:%d}{month}{session:%Y}bhav.csv.zip"
    )


def _corporate_action_url(year: int) -> str:
    return (
        "https://www.nseindia.in/api/corporates-corporateActions"
        f"?index=equities&from_date=01-01-{year:04d}&to_date=31-12-{year:04d}"
    )


def _valid_isin(value: str) -> bool:
    return _ISIN.fullmatch(value) is not None


def _valid_symbol(value: str) -> bool:
    return _SYMBOL.fullmatch(value) is not None


def _event_factor(subject: str) -> Decimal | None:
    """Return a split/bonus factor, ``None`` for a known non-price event."""
    text = subject.strip()
    folded = text.casefold()
    bonus = _BONUS.search(text)
    if bonus is not None:
        new, held = int(bonus.group(1)), int(bonus.group(2))
        if new <= 0 or held <= 0 or new + held > 1_000_000:
            raise DailyProviderError("CORPORATE_ACTION_EVENT_INVALID")
        return Decimal(held) / Decimal(new + held)
    split = _SPLIT.search(text)
    if split is not None:
        old = Decimal(split.group(1))
        new = Decimal(split.group(2))
        if not old.is_finite() or not new.is_finite() or old <= 0 or new <= 0:
            raise DailyProviderError("CORPORATE_ACTION_EVENT_INVALID")
        return new / old
    if any(marker in folded for marker in _NON_PRICE_MARKERS):
        return None
    if "bonus" in folded or "split" in folded or "sub-division" in folded:
        raise DailyProviderError("CORPORATE_ACTION_EVENT_INVALID")
    raise DailyProviderError("CORPORATE_ACTION_EVENT_INVALID")


class _UnionFind:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, value: str) -> str:
        parent = self.parent.get(value)
        if parent is None:
            self.parent[value] = value
            return value
        if parent == value:
            return value
        root = self.find(parent)
        self.parent[value] = root
        return root

    def union(self, left: str, right: str) -> None:
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root != right_root:
            self.parent[right_root] = left_root


class NseBhavcopyProvider:
    """Official NSE bhavcopy adapter behind the neutral daily boundary."""

    provider_id = PROVIDER_ID
    supports_native_adjustment = True

    def __init__(
        self,
        *,
        storage_root: Path | None = None,
        transport: HttpTransport | None = None,
        sessions: Sequence[date] | None = None,
        as_of: date | None = None,
        clock: Callable[[], datetime] | None = None,
        cache_raw: bool = True,
        max_requests: int = _MAX_REQUESTS,
        max_body_bytes: int = _MAX_BODY_BYTES,
        request_gate: Callable[[], None] | None = None,
    ) -> None:
        if storage_root is not None and (
            not storage_root.is_absolute() or not storage_root.is_dir()
        ):
            raise ValueError("storage root must be an absolute existing directory")
        if max_requests < 1:
            raise ValueError("max_requests must be positive")
        if max_body_bytes < 1:
            raise ValueError("max_body_bytes must be positive")
        if sessions is not None:
            ordered = tuple(sorted(set(sessions)))
            if not ordered or any(type(item) is not date for item in ordered):
                raise ValueError("invalid sessions")
        else:
            ordered = None
        now = (clock or (lambda: datetime.now(UTC)))().date()
        effective_as_of = now if as_of is None else as_of
        if type(effective_as_of) is not date or effective_as_of < (
            ordered[0] if ordered else effective_as_of
        ):
            raise ValueError("invalid as_of")
        self._storage_root = storage_root
        self._transport = (
            UrllibHttpTransport(max_body_bytes=max_body_bytes)
            if transport is None
            else transport
        )
        self._sessions = ordered
        self._as_of = effective_as_of
        self._cache_raw = cache_raw and storage_root is not None
        self._max_requests = max_requests
        self._request_gate = request_gate
        self._requests_used = 0
        self._last_source_digests: tuple[str, ...] = ()
        self._sessions_cache: dict[date, _SourceSession | None] = {}
        self._events_cache: dict[int, tuple[_CorporateAction, ...]] = {}
        self._parent: dict[str, str] | None = None
        self._rows_by_root: dict[date, dict[str, list[_SourceRow]]] | None = None
        self._identity_dirty = True

    @property
    def requests_used(self) -> int:
        return self._requests_used

    @property
    def last_source_digests(self) -> tuple[str, ...]:
        return self._last_source_digests

    def warm_sessions(self, start: date, end: date) -> tuple[date, ...]:
        """Fetch and retain raw source bytes for every published session.

        This is a bounded operator pre-warm: it writes only the immutable raw
        source cache and corporate-action evidence, never adjusted bars.
        """
        if type(start) is not date or type(end) is not date or start > end:
            raise ValueError("invalid daily range")
        if end > self._as_of:
            raise ValueError("daily range ends after the as_of date")
        sessions = self._sessions_for(start, end)
        published: list[date] = []
        for session in sessions:
            try:
                source = self._session(session)
            except DailyProviderError as error:
                if error.code != "SOURCE_NOT_PUBLISHED":
                    raise
                source = None
            if source is not None:
                published.append(session)
        self._ensure_identity()
        _events, events_sha = self._events(start, self._as_of)
        self._last_source_digests = tuple(
            source.sha256
            for session in published
            if (source := self._sessions_cache.get(session)) is not None
        ) + (events_sha,)
        return tuple(published)

    def fetch_daily_bars(  # noqa: C901 - explicit provider boundary
        self,
        instrument: CanonicalEquityInstrument,
        start: date,
        end: date,
    ) -> tuple[DailyProviderBar, ...]:
        if type(instrument) is not CanonicalEquityInstrument:
            raise ValueError("invalid canonical instrument")
        instrument.__post_init__()
        if type(start) is not date or type(end) is not date or start > end:
            raise ValueError("invalid daily range")
        if end > self._as_of:
            raise ValueError("daily range ends after the as_of date")
        sessions = self._sessions_for(start, end)
        if not sessions:
            raise DailyProviderError("PROVIDER_EMPTY_HISTORY")
        for session in sessions:
            self._session(session)
        self._ensure_identity()
        roots = self._canonical_roots(instrument)
        events, events_sha = self._events(start, self._as_of)
        instrument_events = tuple(
            event
            for event in events
            if event.symbol == instrument.symbol
            or (event.isin is not None and event.isin == instrument.isin)
        )
        self._last_source_digests = tuple(
            source.sha256
            for session in sessions
            if (source := self._sessions_cache.get(session)) is not None
        ) + (events_sha,)
        bars: list[DailyProviderBar] = []
        for session in sessions:
            source = self._sessions_cache.get(session)
            if source is None:
                continue
            candidates: list[_SourceRow] = []
            by_root = self._rows_by_root.get(session, {}) if self._rows_by_root else {}
            for root in roots:
                candidates.extend(by_root.get(root, ()))
            unique = {(row.isin, row.symbol): row for row in candidates}
            if not unique:
                continue
            if len(unique) > 1:
                raise DailyProviderError("IDENTITY_AMBIGUOUS")
            row = next(iter(unique.values()))
            if row.isin in source.invalid_keys or row.symbol in source.invalid_keys:
                raise DailyProviderError("ROW_INVALID")
            factor = self._factor_for(row, instrument_events)
            bars.append(self._bar(instrument, row, factor, events_sha))
        if not bars:
            raise DailyProviderError("PROVIDER_EMPTY_HISTORY")
        return tuple(sorted(bars, key=lambda bar: bar.session))

    def _sessions_for(self, start: date, end: date) -> tuple[date, ...]:
        if self._sessions is not None:
            return tuple(
                session for session in self._sessions if start <= session <= end
            )
        sessions: list[date] = []
        cursor = start
        while cursor <= end:
            # Special weekend sessions exist. Fetch every calendar date and let
            # a 404 identify a non-trading day rather than assuming Mon-Fri.
            sessions.append(cursor)
            cursor += timedelta(days=1)
        return tuple(sessions)

    def _session(self, session: date) -> _SourceSession | None:
        if session in self._sessions_cache:
            return self._sessions_cache[session]
        cached = self._read_cached_session(session)
        if cached is not None:
            self._sessions_cache[session] = cached
            self._identity_dirty = True
            return cached
        url = _session_url(session)
        response = self._get(url, "application/zip")
        if response.status_code == 404:
            if self._sessions is not None:
                raise DailyProviderError("SOURCE_NOT_PUBLISHED")
            self._sessions_cache[session] = None
            self._identity_dirty = True
            return None
        if response.status_code in {401, 403}:
            raise DailyProviderError("SOURCE_AUTHORIZATION")
        if response.status_code == 408 or response.status_code >= 500:
            raise DailyProviderError("SOURCE_UNAVAILABLE")
        if response.status_code != 200:
            raise DailyProviderError("SOURCE_HTTP_ERROR")
        if not response.body:
            raise DailyProviderError("SOURCE_INVALID")
        source = self._parse_session(session, response.body)
        self._write_cached_session(source, response.body)
        self._sessions_cache[session] = source
        self._identity_dirty = True
        return source

    def _get(self, url: str, accept: str) -> HttpResponse:
        if self._requests_used >= self._max_requests:
            raise DailyProviderError("REQUEST_BUDGET_EXHAUSTED")
        if self._request_gate is not None:
            self._request_gate()
        self._requests_used += 1
        headers = {"User-Agent": DEFAULT_USER_AGENT, "Accept": accept}
        try:
            response = self._transport.get(url, headers)
        except HttpTransportError as error:
            if error.category is ProviderErrorCategory.RATE_LIMITED:
                raise DailyProviderRateLimited("RATE_LIMITED") from None
            raise DailyProviderError("SOURCE_UNAVAILABLE") from None
        except (HttpResponseBodyTooLarge, HttpResponseHeadersInvalid):
            raise DailyProviderError("SOURCE_RESPONSE_LIMIT") from None
        if response.status_code == 429:
            raise DailyProviderRateLimited("RATE_LIMITED")
        return response

    def _parse_session(  # noqa: C901 - explicit format boundary
        self, session: date, body: bytes
    ) -> _SourceSession:
        use_udiff = session >= UDIFF_START
        format_name: Literal["legacy", "udiff"] = "udiff" if use_udiff else "legacy"
        try:
            archive = zipfile.ZipFile(io.BytesIO(body))
        except (zipfile.BadZipFile, EOFError, OSError, ValueError, zlib.error):
            raise DailyProviderError("SOURCE_INVALID") from None
        with archive:
            names = [
                name for name in archive.namelist() if name.casefold().endswith(".csv")
            ]
            if len(names) != 1:
                raise DailyProviderError("SOURCE_INVALID")
            expected_member = (
                _session_url(session).rsplit("/", 1)[-1].removesuffix(".zip")
            )
            dated_legacy_member = (
                not use_udiff
                and names[0].rsplit("/", 1)[-1].casefold() == expected_member.casefold()
            )
            try:
                info = archive.getinfo(names[0])
                if info.file_size <= 0:
                    raise DailyProviderError("SOURCE_INVALID")
                if info.file_size > _MAX_CSV_BYTES:
                    raise DailyProviderError("SOURCE_RESPONSE_LIMIT")
                raw = archive.read(info)
            except DailyProviderError:
                raise
            except (
                KeyError,
                OSError,
                RuntimeError,
                EOFError,
                ValueError,
                zipfile.BadZipFile,
                zlib.error,
            ):
                raise DailyProviderError("SOURCE_INVALID") from None
        if not raw or len(raw) > _MAX_CSV_BYTES:
            raise DailyProviderError("SOURCE_INVALID")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise DailyProviderError("SOURCE_INVALID") from None
        reader = csv.DictReader(io.StringIO(text))
        try:
            fieldnames = reader.fieldnames
        except csv.Error:
            raise DailyProviderError("SOURCE_INVALID") from None
        header: frozenset[str] = frozenset()
        if fieldnames is not None:
            header = frozenset(str(name) for name in fieldnames)
        required = _UDIFF_REQUIRED_COLUMNS if use_udiff else _LEGACY_REQUIRED_COLUMNS
        if not required.issubset(header):
            raise DailyProviderError("SOURCE_INVALID")
        rows: dict[str, _SourceRow] = {}
        invalid: set[str] = set()
        for record in reader:
            try:
                row = self._parse_row(
                    record, session, use_udiff, dated_legacy_member=dated_legacy_member
                )
            except ValueError:
                raw_isin = _text(record.get("ISIN"))
                raw_symbol = _text(
                    record.get("SYMBOL") if not use_udiff else record.get("TckrSymb")
                )
                if raw_isin:
                    invalid.add(raw_isin)
                if raw_symbol:
                    invalid.add(raw_symbol)
                continue
            if row is None:
                continue
            if row.isin in rows:
                invalid.add(row.isin)
                invalid.add(row.symbol)
                continue
            rows[row.isin] = row
        return _SourceSession(
            session,
            format_name,
            _session_url(session),
            hashlib.sha256(body).hexdigest(),
            tuple(rows.values()),
            frozenset(invalid),
        )

    def _parse_row(
        self,
        record: Mapping[str, object],
        session: date,
        use_udiff: bool,
        *,
        dated_legacy_member: bool = False,
    ) -> _SourceRow | None:
        if use_udiff:
            series = _text(record.get("SctySrs"))
            if series not in {"EQ", "BE"} or _text(record.get("FinInstrmTp")) != "STK":
                return None
            isin = _text(record.get("ISIN"))
            symbol = _text(record.get("TckrSymb"))
            open_ = _parse_decimal(record.get("OpnPric"), "open")
            high = _parse_decimal(record.get("HghPric"), "high")
            low = _parse_decimal(record.get("LwPric"), "low")
            close = _parse_decimal(record.get("ClsPric"), "close")
            volume = _parse_volume(record.get("TtlTradgVol"))
            row_session = _parse_session_date(record.get("TradDt"), ("%Y-%m-%d",))
        else:
            series = _text(record.get("SERIES"))
            if series not in {"EQ", "BE"}:
                return None
            isin = _text(record.get("ISIN"))
            symbol = _text(record.get("SYMBOL"))
            open_ = _parse_decimal(record.get("OPEN"), "open")
            high = _parse_decimal(record.get("HIGH"), "high")
            low = _parse_decimal(record.get("LOW"), "low")
            close = _parse_decimal(record.get("CLOSE"), "close")
            volume = _parse_volume(record.get("TOTTRDQTY"))
            stamp = _text(record.get("TIMESTAMP")).casefold()
            short_stamp = session.strftime("%d-%b-%y").casefold()
            # Match the requested session's spelling within a full-year archive
            # member rather than parsing a two-digit year with a century pivot.
            if dated_legacy_member and stamp in {short_stamp, short_stamp.lstrip("0")}:
                row_session = session
            else:
                row_session = _parse_session_date(
                    record.get("TIMESTAMP"), ("%d-%b-%Y", "%d-%m-%Y")
                )
        if not _valid_isin(isin) or not _valid_symbol(symbol):
            raise ValueError("invalid identity")
        if row_session != session:
            raise ValueError("session mismatch")
        if high < max(open_, close) or low > min(open_, close) or high < low:
            raise ValueError("invalid OHLC envelope")
        return _SourceRow(
            session, isin, symbol, series, open_, high, low, close, volume
        )

    def _ensure_identity(self) -> None:
        if self._parent is not None and not self._identity_dirty:
            return
        graph = _UnionFind()
        for session in self._sessions_for_all():
            source = self._sessions_cache.get(session)
            if source is None:
                continue
            for row in source.rows:
                graph.union(f"ISIN:{row.isin}", f"SYMBOL:{row.symbol}")
        rows_by_root: dict[date, dict[str, list[_SourceRow]]] = {}
        for session in self._sessions_for_all():
            source = self._sessions_cache.get(session)
            if source is None:
                continue
            for row in source.rows:
                root = graph.find(f"ISIN:{row.isin}")
                rows_by_root.setdefault(session, {}).setdefault(root, []).append(row)
        self._parent = graph.parent
        self._rows_by_root = rows_by_root
        self._identity_dirty = False

    def _sessions_for_all(self) -> tuple[date, ...]:
        if self._sessions is not None:
            return self._sessions
        return tuple(sorted(self._sessions_cache))

    def _find(self, value: str) -> str:
        parent = self._parent
        if parent is None:
            raise DailyProviderError("IDENTITY_UNAVAILABLE")
        current = value
        while True:
            next_value = parent.get(current)
            if next_value is None:
                parent[current] = current
                return current
            if next_value == current:
                return current
            current = next_value

    def _canonical_roots(self, instrument: CanonicalEquityInstrument) -> frozenset[str]:
        return frozenset(
            {
                self._find(f"ISIN:{instrument.isin}"),
                self._find(f"SYMBOL:{instrument.symbol}"),
            }
        )

    def _events(
        self, start: date, as_of: date
    ) -> tuple[tuple[_CorporateAction, ...], str]:
        events: list[_CorporateAction] = []
        for year in range(start.year, as_of.year + 1):
            events.extend(self._events_for_year(year))
        ordered = tuple(
            sorted(
                events,
                key=lambda event: (event.ex_date, event.symbol, event.subject),
            )
        )
        return ordered, _digest(
            [
                (
                    event.symbol,
                    event.isin,
                    event.ex_date.isoformat(),
                    event.subject,
                    str(event.factor),
                )
                for event in ordered
            ]
        )

    def _events_for_year(  # noqa: C901 - explicit event classification boundary
        self, year: int
    ) -> tuple[_CorporateAction, ...]:
        cached = self._events_cache.get(year)
        if cached is not None:
            return cached
        response = self._get(_corporate_action_url(year), "application/json")
        if response.status_code == 404:
            raise DailyProviderError("CORPORATE_ACTION_UNAVAILABLE")
        if response.status_code == 204:
            self._events_cache[year] = ()
            return ()
        if response.status_code in {401, 403}:
            raise DailyProviderError("CORPORATE_ACTION_UNAUTHORIZED")
        if response.status_code == 408 or response.status_code >= 500:
            raise DailyProviderError("CORPORATE_ACTION_UNAVAILABLE")
        if response.status_code != 200 or not response.body:
            raise DailyProviderError("CORPORATE_ACTION_UNAVAILABLE")
        try:
            raw_payload: object = json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise DailyProviderError("CORPORATE_ACTION_INVALID") from None
        if type(raw_payload) is not list:
            raise DailyProviderError("CORPORATE_ACTION_INVALID")
        payload = cast(list[object], raw_payload)
        if len(payload) > _MAX_EVENTS_PER_YEAR:
            raise DailyProviderError("CORPORATE_ACTION_INVALID")
        self._write_corporate_actions(year, response.body)
        events: list[_CorporateAction] = []
        for item in payload:
            if type(item) is not dict:
                raise DailyProviderError("CORPORATE_ACTION_INVALID")
            record = cast(dict[str, object], item)
            if _text(record.get("series")) != "EQ":
                continue
            symbol = _text(record.get("symbol"))
            subject = _text(record.get("subject"))
            raw_isin = _text(record.get("isin"))
            isin = raw_isin if _valid_isin(raw_isin) else None
            if not _valid_symbol(symbol) or not subject:
                continue
            factor = _event_factor(subject)
            if factor is None:
                continue
            try:
                ex_date = _parse_session_date(
                    record.get("exDate"), ("%d-%b-%Y", "%d-%m-%Y")
                )
            except ValueError:
                raise DailyProviderError("CORPORATE_ACTION_EVENT_INVALID") from None
            events.append(_CorporateAction(symbol, isin, ex_date, subject, factor))
        ordered = tuple(
            sorted(
                events, key=lambda event: (event.ex_date, event.symbol, event.subject)
            )
        )
        self._events_cache[year] = ordered
        return ordered

    def _factor_for(
        self, row: _SourceRow, events: Sequence[_CorporateAction]
    ) -> Decimal:
        factor = Decimal(1)
        for event in events:
            if not (row.session < event.ex_date <= self._as_of):
                continue
            if event.isin is not None and row.isin:
                matches = event.isin == row.isin or event.symbol == row.symbol
            else:
                matches = event.symbol == row.symbol
            if matches:
                factor *= event.factor
        return factor

    def _bar(
        self,
        instrument: CanonicalEquityInstrument,
        row: _SourceRow,
        factor: Decimal,
        events_sha: str,
    ) -> DailyProviderBar:
        adjusted_close = row.close * factor
        return DailyProviderBar(
            isin=instrument.isin,
            exchange="NSE",
            symbol=instrument.symbol,
            session=row.session,
            open=row.open,
            high=row.high,
            low=row.low,
            close=row.close,
            volume=row.volume,
            source_open=row.open,
            source_high=row.high,
            source_low=row.low,
            source_close=row.close,
            adjusted_close=adjusted_close,
            adjustment_factor=factor,
            adjustment_basis=ADJUSTMENT_BASIS,
            corporate_action_sha256=events_sha,
            source_isin=row.isin,
            source_symbol=row.symbol,
            source_series=row.series,
            as_of=self._as_of,
        )

    def _cache_directory(self, session: date) -> Path | None:
        root = self._storage_root
        if root is None or not self._cache_raw:
            return None
        format_name = "udiff" if session >= UDIFF_START else "legacy"
        return (
            root
            / "bhavcopy-raw"
            / "source=nse-cm"
            / f"format={format_name}"
            / f"session={session.isoformat()}"
        )

    def _read_cached_session(  # noqa: C901 - explicit raw cache boundary
        self, session: date
    ) -> _SourceSession | None:
        directory = self._cache_directory(session)
        if directory is None:
            return None
        try:
            directory_metadata = directory.lstat()
        except OSError:
            return None
        if not stat.S_ISDIR(directory_metadata.st_mode):
            return None
        candidates: list[tuple[float, Path]] = []
        for sidecar_path in directory.glob("*.json"):
            try:
                metadata = sidecar_path.lstat()
            except OSError:
                continue
            if (
                not stat.S_ISREG(metadata.st_mode)
                or metadata.st_size <= 0
                or metadata.st_size > _MAX_SIDECAR_BYTES
            ):
                continue
            candidates.append((metadata.st_mtime, sidecar_path))
        for _mtime, sidecar_path in sorted(candidates, reverse=True):
            try:
                raw = sidecar_path.read_bytes()
                payload = json.loads(raw.decode("utf-8"))
            except (OSError, UnicodeDecodeError, ValueError):
                continue
            if type(payload) is not dict:
                continue
            sidecar = cast(dict[str, object], payload)
            sha = sidecar.get("sha256")
            if (
                type(sha) is not str
                or _DIGEST.fullmatch(sha) is None
                or sidecar.get("schema") != "nse-bhavcopy-raw@v1"
                or sidecar.get("session") != session.isoformat()
                or sidecar.get("format")
                != ("udiff" if session >= UDIFF_START else "legacy")
            ):
                continue
            zip_path = directory / f"{sha}.zip"
            try:
                zip_metadata = zip_path.lstat()
            except OSError:
                continue
            if (
                not stat.S_ISREG(zip_metadata.st_mode)
                or zip_metadata.st_size <= 0
                or zip_metadata.st_size > _MAX_RAW_ZIP_BYTES
            ):
                continue
            try:
                body = zip_path.read_bytes()
            except OSError:
                continue
            if hashlib.sha256(body).hexdigest() != sha:
                continue
            try:
                source = self._parse_session(session, body)
            except (
                DailyProviderError,
                csv.Error,
                EOFError,
                OSError,
                ValueError,
                RuntimeError,
                zipfile.BadZipFile,
                zlib.error,
            ):
                continue
            return source
        return None

    def cached_session_published(self, session: date) -> bool:
        """True only when the retained raw cache parses as an official session."""
        if type(session) is not date:
            return False
        try:
            source = self._read_cached_session(session)
        except (
            OSError,
            ValueError,
            EOFError,
            RuntimeError,
            zipfile.BadZipFile,
            zlib.error,
            csv.Error,
        ):
            return False
        return source is not None and bool(source.rows)

    def cached_instrument_coverage(
        self, session: date
    ) -> tuple[frozenset[tuple[str, str]], frozenset[str]] | None:
        """Return exact ISIN/ticker prints and ambiguous identifiers from verified raw data."""
        source = self._read_cached_session(session)
        if source is None or not source.rows:
            return None
        return (
            frozenset((row.isin, row.symbol) for row in source.rows),
            source.invalid_keys,
        )

    def _write_cached_session(self, source: _SourceSession, body: bytes) -> None:
        directory = self._cache_directory(source.session)
        if directory is None:
            return
        try:
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            zip_path = directory / f"{source.sha256}.zip"
            sidecar_path = directory / f"{source.sha256}.json"
            sidecar = _canonical(
                {
                    "schema": "nse-bhavcopy-raw@v1",
                    "session": source.session.isoformat(),
                    "format": source.format,
                    "url": source.url,
                    "sha256": source.sha256,
                    "bytes": len(body),
                    "parser": _PARSER_VERSION,
                    "retrieved_at": datetime.now(UTC).isoformat(),
                }
            )
            _write_atomic(zip_path, body)
            _write_atomic(sidecar_path, sidecar)
        except OSError:
            raise DailyProviderError("RAW_STORE_FAILED") from None

    def _write_corporate_actions(self, year: int, body: bytes) -> None:
        root = self._storage_root
        if root is None or not self._cache_raw:
            return
        sha = hashlib.sha256(body).hexdigest()
        path = (
            root
            / "corporate-actions"
            / "source=nse"
            / f"year={year:04d}"
            / f"{sha}.json"
        )
        try:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            _write_atomic(path, body)
        except OSError:
            raise DailyProviderError("CORPORATE_ACTION_STORE_FAILED") from None


def _write_atomic(path: Path, body: bytes) -> None:
    if path.is_file():
        if path.read_bytes() == body:
            return
        raise OSError("retained file already differs")
    descriptor, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=".nse-", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(temporary)
        raise
