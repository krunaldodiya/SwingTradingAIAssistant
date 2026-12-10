"""Bounded NSE bhavcopy client for the immutable capture-revision store."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Final

from .bharatstock import (
    BharatStockDailyPrice,
    BharatStockError,
    BharatStockHistory,
    BharatStockInstrument,
)
from .bharatstock_capture import NSE_CAPTURE_PROFILE, CaptureProfile
from .daily_candle_provider import (
    CanonicalEquityInstrument,
    DailyProviderError,
    DailyProviderRateLimited,
)
from .nse_bhavcopy import NseBhavcopyProvider

_MAX_DIGESTS: Final = 512
_SHARED_CODES: Final = frozenset(
    {
        "RATE_LIMITED",
        "SOURCE_UNAVAILABLE",
        "SOURCE_AUTHORIZATION",
        "SOURCE_HTTP_ERROR",
        "SOURCE_NOT_PUBLISHED",
        "SOURCE_INVALID",
        "SOURCE_RESPONSE_LIMIT",
        "SOURCE_EMPTY",
        "CORPORATE_ACTION_UNAVAILABLE",
        "CORPORATE_ACTION_INVALID",
        "CORPORATE_ACTION_UNAUTHORIZED",
        "CORPORATE_ACTION_STORE_FAILED",
        "RAW_STORE_FAILED",
        "REQUEST_BUDGET_EXHAUSTED",
    }
)


class NseCaptureClient:
    """Adapt ``NseBhavcopyProvider`` to the capture evidence boundary."""

    capture_profile: CaptureProfile = NSE_CAPTURE_PROFILE
    supports_expected_sessions = True

    def __init__(
        self,
        *,
        storage_root: Path,
        sessions: Sequence[date] | None = None,
        provider: NseBhavcopyProvider | None = None,
        clock: Callable[[], datetime] | None = None,
        request_gate: Callable[[], None] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._request_gate = request_gate
        self._active_effect_guard: Callable[[], None] | None = None
        self._provider = (
            NseBhavcopyProvider(
                storage_root=storage_root,
                sessions=sessions,
                as_of=self._clock().date(),
                request_gate=self._gate,
            )
            if provider is None
            else provider
        )

    @property
    def requests_used(self) -> int:
        return self._provider.requests_used

    def _gate(self) -> None:
        if self._active_effect_guard is not None:
            self._active_effect_guard()
        if self._request_gate is not None:
            self._request_gate()

    def history(
        self,
        instrument: BharatStockInstrument,
        start: date,
        end: date,
        *,
        effect_guard: Callable[[], None] | None = None,
        expected_sessions: tuple[date, ...] | None = None,
    ) -> BharatStockHistory:
        if expected_sessions is not None and (
            not expected_sessions
            or tuple(sorted(set(expected_sessions))) != expected_sessions
        ):
            raise BharatStockError("HISTORY_INCOMPLETE", member_local=False)
        if effect_guard is not None:
            effect_guard()
        self._active_effect_guard = effect_guard
        try:
            bars = self._provider.fetch_daily_bars(
                instrument=_canonical(instrument), start=start, end=end
            )
        except DailyProviderRateLimited:
            raise BharatStockError("RATE_LIMITED", member_local=False) from None
        except DailyProviderError as error:
            raise BharatStockError(
                error.code, member_local=error.code not in _SHARED_CODES
            ) from None
        finally:
            self._active_effect_guard = None
        if not bars:
            raise BharatStockError("EMPTY_HISTORY", member_local=True)
        if (
            expected_sessions is not None
            and tuple(bar.session for bar in bars) != expected_sessions
        ):
            raise BharatStockError("HISTORY_INCOMPLETE", member_local=False)
        digests = self._provider.last_source_digests
        if not 2 <= len(digests) <= _MAX_DIGESTS:
            raise BharatStockError("EVIDENCE_LIMIT", member_local=True)
        rows = tuple(
            BharatStockDailyPrice(
                bar.session,
                bar.open,
                bar.high,
                bar.low,
                bar.close,
                bar.volume,
                bar.adjusted_close,
                bar.adjustment_factor,
            )
            for bar in bars
        )
        if effect_guard is not None:
            effect_guard()
        return BharatStockHistory(
            instrument=instrument,
            rows=rows,
            retrieved_at=self._clock().astimezone(UTC),
            response_sha256s=digests,
            request_count=len(digests),
        )


def _canonical(instrument: BharatStockInstrument) -> CanonicalEquityInstrument:
    return CanonicalEquityInstrument(
        instrument.isin, instrument.exchange, instrument.symbol
    )
