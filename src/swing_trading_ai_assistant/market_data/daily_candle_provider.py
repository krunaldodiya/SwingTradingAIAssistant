"""Provider-neutral multi-year daily OHLCV contract and registry.

The boundary is deliberately independent of ``portfolio/``. A provider returns
canonical equity identity plus source and adjusted OHLCV; analytical callers
project the values to float only at their own edge.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Final, Protocol, runtime_checkable

_ISIN: Final = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
_SYMBOL: Final = re.compile(r"[A-Z0-9][A-Z0-9.&_-]{0,63}\Z")
_PROVIDER_IDS: Final = frozenset({"bharatstock", "nse-bhavcopy", "upstox"})
_MAX_VOLUME: Final = 9_007_199_254_740_991


class DailyProviderError(RuntimeError):
    """Sanitized daily provider failure with a stable code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class DailyProviderRateLimited(DailyProviderError):
    """Provider asked the caller to stop; progress must be checkpointed."""


@dataclass(frozen=True, slots=True)
class CanonicalEquityInstrument:
    """Canonical listed-equity identity used by the daily provider boundary."""

    isin: str
    exchange: str
    symbol: str

    def __post_init__(self) -> None:
        if (
            type(self.isin) is not str
            or _ISIN.fullmatch(self.isin) is None
            or self.exchange != "NSE"
            or type(self.symbol) is not str
            or _SYMBOL.fullmatch(self.symbol) is None
        ):
            raise ValueError("invalid canonical equity identity")

    @property
    def instrument_key(self) -> str:
        return f"{self.exchange}_EQ|{self.isin}"


@dataclass(frozen=True, slots=True)
class DailyProviderBar:
    """One validated daily bar with source fields retained verbatim."""

    isin: str
    exchange: str
    symbol: str
    session: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    source_open: Decimal
    source_high: Decimal
    source_low: Decimal
    source_close: Decimal
    adjusted_close: Decimal | None = None
    adjustment_factor: Decimal | None = None
    adjustment_basis: str = "RAW"
    corporate_action_sha256: str | None = None
    source_isin: str | None = None
    source_symbol: str | None = None
    source_series: str | None = None
    as_of: date | None = None

    def __post_init__(self) -> None:
        values = (
            self.open,
            self.high,
            self.low,
            self.close,
            self.source_open,
            self.source_high,
            self.source_low,
            self.source_close,
            *(
                value
                for value in (self.adjusted_close, self.adjustment_factor)
                if value is not None
            ),
        )
        if (
            type(self.isin) is not str
            or _ISIN.fullmatch(self.isin) is None
            or self.exchange != "NSE"
            or type(self.symbol) is not str
            or _SYMBOL.fullmatch(self.symbol) is None
            or type(self.session) is not date
            or type(self.volume) is not int
            or not 0 <= self.volume <= _MAX_VOLUME
            or any(type(value) is not Decimal for value in values)
            or any(not value.is_finite() or value <= 0 for value in values)
            or self.high < max(self.open, self.close)
            or self.low > min(self.open, self.close)
            or self.high < self.low
            or self.source_high < max(self.source_open, self.source_close)
            or self.source_low > min(self.source_open, self.source_close)
            or self.source_high < self.source_low
            or type(self.adjustment_basis) is not str
            or not self.adjustment_basis
            or (
                self.corporate_action_sha256 is not None
                and (
                    type(self.corporate_action_sha256) is not str
                    or re.fullmatch(r"[0-9a-f]{64}", self.corporate_action_sha256)
                    is None
                )
            )
        ):
            raise ValueError("invalid daily provider bar")
        if (
            self.source_isin is not None
            and (
                type(self.source_isin) is not str
                or _ISIN.fullmatch(self.source_isin) is None
            )
            or self.source_symbol is not None
            and (
                type(self.source_symbol) is not str
                or _SYMBOL.fullmatch(self.source_symbol) is None
            )
            or self.source_series is not None
            and (type(self.source_series) is not str or not self.source_series)
            or self.as_of is not None
            and type(self.as_of) is not date
        ):
            raise ValueError("invalid daily provider bar source identity")

    @property
    def identity(self) -> CanonicalEquityInstrument:
        return CanonicalEquityInstrument(self.isin, self.exchange, self.symbol)


@runtime_checkable
class DailyCandleProvider(Protocol):
    """Provider-neutral daily candle retrieval boundary."""

    provider_id: str
    supports_native_adjustment: bool

    def fetch_daily_bars(
        self,
        instrument: CanonicalEquityInstrument,
        start: date,
        end: date,
    ) -> tuple[DailyProviderBar, ...]:
        """Return validated daily bars for an inclusive session range."""
        ...


_FACTORIES: dict[str, Callable[..., DailyCandleProvider]] = {}


def register_daily_candle_provider(
    provider_id: str, factory: Callable[..., DailyCandleProvider]
) -> None:
    """Register or replace one provider factory under its stable identifier."""
    if provider_id not in _PROVIDER_IDS:
        raise ValueError("unsupported daily candle provider")
    _FACTORIES[provider_id] = factory


def available_daily_candle_providers() -> tuple[str, ...]:
    return tuple(sorted(_PROVIDER_IDS))


def create_daily_candle_provider(
    provider_id: str, **options: Any
) -> DailyCandleProvider:
    """Create a provider by identifier, importing its adapter lazily."""
    if provider_id not in _PROVIDER_IDS:
        raise ValueError("unsupported daily candle provider")
    factory = _FACTORIES.get(provider_id)
    if factory is not None:
        return factory(**options)
    if provider_id == "bharatstock":
        from .bharatstock_daily import BharatStockDailyProvider  # noqa: PLC0415

        return BharatStockDailyProvider(**options)
    if provider_id == "nse-bhavcopy":
        from .nse_bhavcopy import NseBhavcopyProvider  # noqa: PLC0415

        return NseBhavcopyProvider(**options)
    from .upstox_daily import UpstoxDailyProvider  # noqa: PLC0415

    return UpstoxDailyProvider(**options)


def analytical_float(value: Decimal) -> float:
    """Project a provider Decimal to the analytical float edge."""
    if not value.is_finite():
        raise ValueError("non-finite analytical value")
    projected = float(value)
    if not math.isfinite(projected):
        raise ValueError("analytical projection overflow")
    return projected
