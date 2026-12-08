"""Upstox V3 ``days/1`` daily candles with split/bonus adjustment.

The adapter is offline-testable: HTTP transport, token, clock, instrument
resolution, corporate-action evidence, and throttling are injected. Raw
``source_*`` columns are retained; only the analytical OHLCV projection is
adjusted backward for splits and bonuses.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from datetime import time as clock_time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Final

from .catalog import DuckDBCatalog
from .corporate_actions import (
    CorporateActionEventV1,
    CorporateActionKindV1,
    CorporateActionSnapshotStoreV1,
)
from .credentials import AccessToken, AccessTokenProvider
from .daily_candle_provider import (
    CanonicalEquityInstrument,
    DailyCandleProvider,
    DailyProviderBar,
    DailyProviderError,
    DailyProviderRateLimited,
)
from .historical import (
    HistoricalRequest,
    HistoricalResponse,
    UpstoxV3HistoricalClient,
)
from .http import ProviderErrorCategory
from .instrument_snapshot import (
    SNAPSHOT_SOURCE_V1,
    InstrumentSnapshotStoreV1,
    SnapshotInstrumentNotFoundError,
)
from .storage_root_lease import LeaseOutcome, StorageRootLease, StorageRootLeaseError

PROVIDER_ID: Final = "upstox"
ADJUSTMENT_BASIS: Final = "SPLIT_AND_BONUS_ADJUSTED"
_IST: Final = timezone(timedelta(hours=5, minutes=30))
_MAX_DAILY_RANGE_YEARS: Final = 15
_DEFAULT_CHUNK_DAYS: Final = 366
_MAX_SINGLE_DAY_MOVE: Final = Decimal("0.50")
_RETRYABLE: Final = frozenset(
    {
        ProviderErrorCategory.RATE_LIMITED,
        ProviderErrorCategory.SERVER,
        ProviderErrorCategory.TIMEOUT,
        ProviderErrorCategory.NETWORK,
    }
)


@dataclass(frozen=True, slots=True)
class DailyAdjustmentResult:
    """Adjusted bars plus the exact corporate-action evidence used."""

    bars: tuple[DailyProviderBar, ...]
    adjustment_basis: str
    corporate_action_sha256: str | None


def _corporate_action_digest(events: Sequence[CorporateActionEventV1]) -> str | None:
    if not events:
        return None
    payload = json.dumps(
        sorted(event.event_digest_sha256 for event in events),
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("ascii")
    return hashlib.sha256(payload).hexdigest()


def _price_multiplier(event: CorporateActionEventV1) -> Decimal:
    if (
        event.kind is CorporateActionKindV1.SPLIT
        and event.ratio_numerator is not None
        and event.ratio_denominator is not None
    ):
        return Decimal(event.ratio_denominator) / Decimal(event.ratio_numerator)
    if (
        event.kind is CorporateActionKindV1.BONUS
        and event.ratio_numerator is not None
        and event.ratio_denominator is not None
    ):
        return Decimal(event.ratio_denominator) / Decimal(
            event.ratio_numerator + event.ratio_denominator
        )
    raise DailyProviderError("UNSUPPORTED_CORPORATE_ACTION_RATIO")


def adjust_upstox_daily_bars(
    bars: Sequence[DailyProviderBar],
    events: Sequence[CorporateActionEventV1],
    *,
    to_date: date,
) -> DailyAdjustmentResult:
    """Apply backward split/bonus factors and fail closed on splice gaps."""
    relevant = tuple(
        sorted(
            (
                event
                for event in events
                if event.kind
                in {CorporateActionKindV1.SPLIT, CorporateActionKindV1.BONUS}
                and event.effective_date <= to_date
                and event.ratio_numerator is not None
                and event.ratio_denominator is not None
            ),
            key=lambda event: (event.effective_date, event.event_digest_sha256),
        )
    )
    digest = _corporate_action_digest(relevant)
    adjusted: list[DailyProviderBar] = []
    for bar in sorted(bars, key=lambda item: item.session):
        factor = Decimal("1")
        for event in relevant:
            if event.effective_date > bar.session:
                factor *= _price_multiplier(event)
        if factor <= 0 or not factor.is_finite():
            raise DailyProviderError("UNSUPPORTED_CORPORATE_ACTION_RATIO")
        volume = int(
            (Decimal(bar.volume) / factor).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        adjusted.append(
            DailyProviderBar(
                isin=bar.isin,
                exchange=bar.exchange,
                symbol=bar.symbol,
                session=bar.session,
                open=bar.source_open * factor,
                high=bar.source_high * factor,
                low=bar.source_low * factor,
                close=bar.source_close * factor,
                volume=volume,
                source_open=bar.source_open,
                source_high=bar.source_high,
                source_low=bar.source_low,
                source_close=bar.source_close,
                adjusted_close=bar.source_close * factor,
                adjustment_factor=factor,
                adjustment_basis=ADJUSTMENT_BASIS,
                corporate_action_sha256=digest,
            )
        )
    _reject_unexplained_splices(adjusted, relevant)
    return DailyAdjustmentResult(tuple(adjusted), ADJUSTMENT_BASIS, digest)


def _reject_unexplained_splices(
    bars: Sequence[DailyProviderBar],
    events: Sequence[CorporateActionEventV1],
) -> None:
    for previous, current in zip(bars, bars[1:], strict=False):
        if previous.close <= 0:
            raise DailyProviderError("PROVIDER_VALUES_INVALID")
        if abs(
            current.close - previous.close
        ) / previous.close > _MAX_SINGLE_DAY_MOVE and not any(
            previous.session < event.effective_date <= current.session
            for event in events
        ):
            raise DailyProviderError("UNVERIFIED_SPLICE")


def _session_from_timestamp(value: object) -> date:
    if not isinstance(value, str):
        raise DailyProviderError("PROVIDER_CANDLE_INVALID")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise DailyProviderError("PROVIDER_CANDLE_INVALID") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise DailyProviderError("PROVIDER_CANDLE_INVALID")
    ist = parsed.astimezone(_IST)
    if ist.time().replace(tzinfo=None) != clock_time(0, 0):
        raise DailyProviderError("PROVIDER_SESSION_ALIGNMENT_INVALID")
    return ist.date()


def _decimal(value: object) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise DailyProviderError("PROVIDER_CANDLE_INVALID") from None
    if not parsed.is_finite() or parsed <= 0:
        raise DailyProviderError("PROVIDER_CANDLE_INVALID")
    return parsed


def _volume(value: object) -> int:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise DailyProviderError("PROVIDER_CANDLE_INVALID") from None
    if not parsed.is_finite() or parsed < 0 or parsed != parsed.to_integral_value():
        raise DailyProviderError("PROVIDER_CANDLE_INVALID")
    volume = int(parsed)
    if volume > 9_007_199_254_740_991:
        raise DailyProviderError("PROVIDER_CANDLE_INVALID")
    return volume


def _bars_from_response(
    instrument: CanonicalEquityInstrument,
    candles: Sequence[Sequence[object]],
) -> tuple[DailyProviderBar, ...]:
    bars: list[DailyProviderBar] = []
    for row in candles:
        if len(row) < 6:
            raise DailyProviderError("PROVIDER_CANDLE_INVALID")
        session = _session_from_timestamp(row[0])
        open_, high, low, close = (_decimal(value) for value in row[1:5])
        if high < max(open_, low, close) or low > min(open_, high, close):
            raise DailyProviderError("PROVIDER_CANDLE_INVALID")
        bars.append(
            DailyProviderBar(
                isin=instrument.isin,
                exchange=instrument.exchange,
                symbol=instrument.symbol,
                session=session,
                open=open_,
                high=high,
                low=low,
                close=close,
                volume=_volume(row[5]),
                source_open=open_,
                source_high=high,
                source_low=low,
                source_close=close,
            )
        )
    return tuple(bars)


def _chunks(start: date, end: date, chunk_days: int) -> tuple[tuple[date, date], ...]:
    if start > end:
        raise ValueError("start must be on or before end")
    if not 1 <= chunk_days <= 3660:
        raise ValueError("chunk_days is outside the supported range")
    chunks: list[tuple[date, date]] = []
    cursor = start
    while cursor <= end:
        chunk_end = min(end, cursor + timedelta(days=chunk_days - 1))
        chunks.append((cursor, chunk_end))
        cursor = chunk_end + timedelta(days=1)
    return tuple(chunks)


class UpstoxDailyProvider(DailyCandleProvider):
    """Upstox V3 daily adapter with deterministic identity and adjustment."""

    provider_id = PROVIDER_ID
    supports_native_adjustment = False

    def __init__(
        self,
        *,
        historical_client: UpstoxV3HistoricalClient,
        token_provider: AccessTokenProvider,
        instrument_key_resolver: Callable[[CanonicalEquityInstrument], str]
        | None = None,
        corporate_action_resolver: Callable[
            [str, datetime], Sequence[CorporateActionEventV1]
        ]
        | None = None,
        storage_root: Path | None = None,
        clock: Callable[[], datetime] | None = None,
        request_gate: Callable[[], None] | None = None,
        sleeper: Callable[[float], None] | None = None,
        max_attempts: int = 3,
        chunk_days: int = _DEFAULT_CHUNK_DAYS,
    ) -> None:
        if instrument_key_resolver is None and storage_root is None:
            raise ValueError("an instrument key resolver is required")
        if type(max_attempts) is not int or not 1 <= max_attempts <= 10:
            raise ValueError("max_attempts is outside the supported range")
        self._client = historical_client
        self._token_provider = token_provider
        self._storage_root = storage_root
        self._clock = clock or (lambda: datetime.now(UTC))
        self._instrument_key_resolver = instrument_key_resolver or self._resolve_key
        self._corporate_action_resolver = (
            corporate_action_resolver or self._resolve_corporate_actions
        )
        self._request_gate = request_gate
        self._sleeper = sleeper or time.sleep
        self._max_attempts = max_attempts
        self._chunk_days = chunk_days

    def fetch_daily_bars(
        self,
        instrument: CanonicalEquityInstrument,
        start: date,
        end: date,
    ) -> tuple[DailyProviderBar, ...]:
        if type(start) is not date or type(end) is not date or start > end:
            raise ValueError("start must be on or before end")
        if end.year - start.year >= _MAX_DAILY_RANGE_YEARS:
            raise ValueError("daily range exceeds the supported multi-year bound")
        instrument_key = self._instrument_key_resolver(instrument)
        if not instrument_key.startswith("NSE_EQ|"):
            raise DailyProviderError("PROVIDER_IDENTITY_MISMATCH")
        token = self._token_provider.get_access_token()
        raw: dict[date, DailyProviderBar] = {}
        for chunk_start, chunk_end in _chunks(start, end, self._chunk_days):
            response = self._fetch_chunk(
                HistoricalRequest(
                    instrument_key=instrument_key,
                    unit="days",
                    interval=1,
                    from_date=chunk_start,
                    to_date=chunk_end,
                ),
                token,
            )
            for bar in _bars_from_response(instrument, response.candles):
                if not chunk_start <= bar.session <= chunk_end:
                    raise DailyProviderError("PROVIDER_SESSION_OUTSIDE_RANGE")
                existing = raw.get(bar.session)
                if existing is not None and existing != bar:
                    raise DailyProviderError("PROVIDER_DUPLICATE_SESSION_CONFLICT")
                raw[bar.session] = bar
        if not raw:
            raise DailyProviderError("PROVIDER_EMPTY_HISTORY")
        events = tuple(self._corporate_action_resolver(instrument.isin, self._clock()))
        return adjust_upstox_daily_bars(tuple(raw.values()), events, to_date=end).bars

    def _fetch_chunk(
        self, request: HistoricalRequest, token: AccessToken
    ) -> HistoricalResponse:
        if type(token) is not AccessToken:
            raise DailyProviderError("PROVIDER_AUTHENTICATION_FAILED")
        last_category: ProviderErrorCategory | None = None
        for attempt in range(self._max_attempts):
            if self._request_gate is not None:
                self._request_gate()
            response = self._client.fetch(request, token)
            if 200 <= response.status_code < 300:
                return response
            last_category = response.error_category
            if last_category not in _RETRYABLE or attempt + 1 >= self._max_attempts:
                break
            self._sleeper(float(2**attempt))
        if last_category is ProviderErrorCategory.RATE_LIMITED:
            raise DailyProviderRateLimited("RATE_LIMITED")
        raise DailyProviderError(
            (last_category or "PROVIDER_HTTP").value.upper()
            if last_category is not None
            else "PROVIDER_HTTP"
        )

    def _resolve_key(self, instrument: CanonicalEquityInstrument) -> str:
        root = self._storage_root
        if root is None:
            raise DailyProviderError("PROVIDER_INSTRUMENT_RESOLUTION_UNAVAILABLE")
        return resolve_retained_instrument_key(root, instrument, self._clock())

    def _resolve_corporate_actions(
        self, isin: str, as_of: datetime
    ) -> tuple[CorporateActionEventV1, ...]:
        root = self._storage_root
        if root is None:
            raise DailyProviderError("PROVIDER_CORPORATE_ACTION_UNAVAILABLE")
        return resolve_retained_corporate_actions(root, isin, as_of)


def _acquire_read_lease(root: Path) -> StorageRootLease:
    identity = StorageRootLease.admit_existing_private_identity(root)
    if identity is None:
        raise DailyProviderError("STORAGE_ROOT_UNAVAILABLE")
    acquired = StorageRootLease.try_acquire_existing_identity(root, identity)
    if acquired.outcome is not LeaseOutcome.ACQUIRED or acquired.lease is None:
        raise DailyProviderError("STORAGE_ROOT_UNAVAILABLE")
    return acquired.lease


def resolve_retained_instrument_key(
    storage_root: Path, instrument: CanonicalEquityInstrument, as_of: datetime
) -> str:
    """Resolve ``NSE_EQ|ISIN`` from retained point-in-time instrument snapshots."""
    if not storage_root.is_absolute():
        raise ValueError("storage root must be absolute")
    lease = _acquire_read_lease(storage_root)
    try:
        with DuckDBCatalog(storage_root, read_only=True, lease=lease) as catalog:
            resolved = InstrumentSnapshotStoreV1(
                storage_root, lease, catalog
            ).resolve_equity(
                source=SNAPSHOT_SOURCE_V1,
                segment="NSE_EQ",
                symbol=instrument.symbol,
                as_of=as_of,
            )
        if (
            resolved.instrument.isin != instrument.isin
            or resolved.instrument.exchange != "NSE"
            or resolved.instrument.instrument_key != instrument.instrument_key
        ):
            raise DailyProviderError("PROVIDER_IDENTITY_MISMATCH")
        return resolved.instrument.instrument_key
    except DailyProviderError:
        raise
    except (SnapshotInstrumentNotFoundError, StorageRootLeaseError, OSError):
        raise DailyProviderError("PROVIDER_INSTRUMENT_UNRESOLVED") from None
    finally:
        lease.close()


def resolve_retained_corporate_actions(
    storage_root: Path, isin: str, as_of: datetime
) -> tuple[CorporateActionEventV1, ...]:
    """Read retained split/bonus evidence for one ISIN at a knowledge cutoff."""
    if not storage_root.is_absolute():
        raise ValueError("storage root must be absolute")
    lease = _acquire_read_lease(storage_root)
    try:
        with DuckDBCatalog(storage_root, read_only=True, lease=lease) as catalog:
            _, snapshot = CorporateActionSnapshotStoreV1(
                storage_root, lease, catalog
            ).resolve(isin=isin, knowledge_cutoff=as_of)
        return tuple(
            event
            for event in snapshot.events
            if event.kind in {CorporateActionKindV1.SPLIT, CorporateActionKindV1.BONUS}
        )
    except DailyProviderError:
        raise
    except Exception:  # noqa: BLE001 - sanitize corporate-action boundary
        raise DailyProviderError("PROVIDER_CORPORATE_ACTION_UNAVAILABLE") from None
    finally:
        lease.close()
