"""BharatStock adapter for the provider-neutral daily candle boundary."""

from __future__ import annotations

from datetime import date
from typing import Final

from .bharatstock import BharatStockClient, BharatStockError, BharatStockInstrument
from .daily_candle_provider import (
    CanonicalEquityInstrument,
    DailyCandleProvider,
    DailyProviderBar,
    DailyProviderError,
)

PROVIDER_ID: Final = "bharatstock"


class BharatStockDailyProvider(DailyCandleProvider):
    """Thin identity-preserving adapter over the existing BharatStock client."""

    provider_id = PROVIDER_ID
    supports_native_adjustment = True

    def __init__(self, *, client: BharatStockClient | None = None) -> None:
        self._client = client

    def fetch_daily_bars(
        self,
        instrument: CanonicalEquityInstrument,
        start: date,
        end: date,
    ) -> tuple[DailyProviderBar, ...]:
        if start > end:
            raise ValueError("start must be on or before end")
        client = BharatStockClient() if self._client is None else self._client
        member = BharatStockInstrument(
            instrument.isin, instrument.exchange, instrument.symbol
        )
        try:
            history = client.history(member, start, end)
        except BharatStockError as error:
            raise DailyProviderError(error.category) from None
        if history.instrument != member:
            raise DailyProviderError("PROVIDER_IDENTITY_MISMATCH")
        bars: list[DailyProviderBar] = []
        for row in history.rows:
            if not start <= row.session <= end:
                raise DailyProviderError("PROVIDER_SESSION_OUTSIDE_RANGE")
            bars.append(
                DailyProviderBar(
                    isin=instrument.isin,
                    exchange=instrument.exchange,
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
                    adjusted_close=row.adjusted_close,
                    adjustment_factor=row.adjustment_factor,
                )
            )
        return tuple(bars)
