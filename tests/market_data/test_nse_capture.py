"""Tests for the NSE capture-revision adapter."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from swing_trading_ai_assistant.market_data.bharatstock import (
    BharatStockError,
    BharatStockInstrument,
)
from swing_trading_ai_assistant.market_data.daily_candle_provider import (
    CanonicalEquityInstrument,
    DailyProviderBar,
    DailyProviderError,
    DailyProviderRateLimited,
)
from swing_trading_ai_assistant.market_data.nse_bhavcopy import (
    ADJUSTMENT_BASIS,
)
from swing_trading_ai_assistant.market_data.nse_capture import NseCaptureClient

_SESSION = date(2026, 12, 9)
_INSTRUMENT = BharatStockInstrument("INE002A01018", "NSE", "RELIANCE")


def _bar() -> DailyProviderBar:
    return DailyProviderBar(
        isin="INE002A01018",
        exchange="NSE",
        symbol="RELIANCE",
        session=_SESSION,
        open=Decimal("100"),
        high=Decimal("102"),
        low=Decimal("99"),
        close=Decimal("101"),
        volume=1_000,
        source_open=Decimal("100"),
        source_high=Decimal("102"),
        source_low=Decimal("99"),
        source_close=Decimal("101"),
        adjusted_close=Decimal("50.5"),
        adjustment_factor=Decimal("0.5"),
        adjustment_basis=ADJUSTMENT_BASIS,
        source_isin="INE002A01018",
        source_symbol="RELIANCE",
        source_series="EQ",
        as_of=_SESSION,
    )


class _Provider:
    requests_used = 7

    def __init__(
        self,
        *,
        bars: tuple[DailyProviderBar, ...] | None = None,
        digests: tuple[str, ...] = ("a" * 64, "b" * 64),
        error: Exception | None = None,
    ) -> None:
        self._bars = (_bar(),) if bars is None else bars
        self.last_source_digests = digests
        self._error = error

    def fetch_daily_bars(
        self, instrument: CanonicalEquityInstrument, start: date, end: date
    ) -> tuple[DailyProviderBar, ...]:
        del instrument, start, end
        if self._error is not None:
            raise self._error
        return self._bars


def _client(tmp_path: Path, provider: _Provider) -> NseCaptureClient:
    return NseCaptureClient(
        storage_root=tmp_path,
        provider=provider,  # type: ignore[arg-type]
        clock=lambda: datetime(2026, 12, 9, 12, 0, tzinfo=UTC),
    )


def test_nse_client_preserves_raw_and_adjusted_evidence(tmp_path: Path) -> None:
    client = _client(tmp_path, _Provider())
    history = client.history(_INSTRUMENT, _SESSION, _SESSION)
    assert client.capture_profile.provider_source == "nse-bhavcopy-cm@v1"
    assert history.instrument == _INSTRUMENT
    assert len(history.rows) == 1
    assert history.rows[0].close == Decimal("101")
    assert history.rows[0].adjusted_close == Decimal("50.5")
    assert history.rows[0].adjustment_factor == Decimal("0.5")
    assert history.response_sha256s == ("a" * 64, "b" * 64)
    assert history.request_count == 2


def test_nse_client_maps_shared_and_local_errors(tmp_path: Path) -> None:
    shared = _client(
        tmp_path,
        _Provider(error=DailyProviderRateLimited("RATE_LIMITED")),
    )
    with pytest.raises(BharatStockError) as error:
        shared.history(_INSTRUMENT, _SESSION, _SESSION)
    assert error.value.category == "RATE_LIMITED"
    assert error.value.member_local is False

    local = _client(
        tmp_path,
        _Provider(error=DailyProviderError("IDENTITY_AMBIGUOUS")),
    )
    with pytest.raises(BharatStockError) as error:
        local.history(_INSTRUMENT, _SESSION, _SESSION)
    assert error.value.category == "IDENTITY_AMBIGUOUS"
    assert error.value.member_local is True


def test_nse_client_requires_bounded_evidence_digests(tmp_path: Path) -> None:
    client = _client(tmp_path, _Provider(digests=("a" * 64,)))
    with pytest.raises(BharatStockError) as error:
        client.history(_INSTRUMENT, _SESSION, _SESSION)
    assert error.value.category == "EVIDENCE_LIMIT"
    assert error.value.member_local is True


def test_nse_client_reports_requests_and_gates_effects(tmp_path: Path) -> None:
    class _GuardedProvider(_Provider):
        def __init__(self) -> None:
            super().__init__()
            self.gates = 0
            self.effect_guards = 0

        def fetch_daily_bars(self, instrument, start, end):  # noqa: ANN001
            self.gates += 1
            return super().fetch_daily_bars(instrument, start, end)

    provider = _GuardedProvider()
    guard_calls: list[int] = []

    def guard() -> None:
        guard_calls.append(1)

    client = NseCaptureClient(
        storage_root=tmp_path,
        provider=provider,  # type: ignore[arg-type]
        clock=lambda: datetime(2026, 12, 9, 12, 0, tzinfo=UTC),
        request_gate=lambda: None,
    )
    client.history(_INSTRUMENT, _SESSION, _SESSION, effect_guard=guard)
    assert client.requests_used == provider.requests_used == 7
    assert len(guard_calls) == 2
    assert provider.gates == 1


def test_nse_client_rejects_empty_provider_bars(tmp_path: Path) -> None:
    client = _client(tmp_path, _Provider(bars=()))
    with pytest.raises(BharatStockError) as error:
        client.history(_INSTRUMENT, _SESSION, _SESSION)
    assert error.value.category == "EMPTY_HISTORY"
    assert error.value.member_local is True


def test_nse_client_constructs_provider_with_request_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    class _ConstructedProvider(_Provider):
        def __init__(self, **kwargs: object) -> None:
            super().__init__()
            seen.update(kwargs)
            self._request_gate = kwargs["request_gate"]

        def fetch_daily_bars(self, instrument, start, end):  # noqa: ANN001
            self._request_gate()
            return super().fetch_daily_bars(instrument, start, end)

    monkeypatch.setattr(
        "swing_trading_ai_assistant.market_data.nse_capture.NseBhavcopyProvider",
        _ConstructedProvider,
    )
    client = NseCaptureClient(
        storage_root=tmp_path,
        sessions=(_SESSION,),
        clock=lambda: datetime(2026, 12, 9, 12, 0, tzinfo=UTC),
        request_gate=lambda: None,
    )
    client._gate()
    client.history(_INSTRUMENT, _SESSION, _SESSION, effect_guard=lambda: None)
    _client(tmp_path, _Provider())._gate()
    assert seen["storage_root"] == tmp_path
    assert seen["sessions"] == (_SESSION,)
    assert callable(seen["request_gate"])


def test_nse_client_fails_closed_on_inexact_expected_sessions(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path, _Provider())
    with pytest.raises(BharatStockError) as error:
        client.history(
            _INSTRUMENT,
            date(2026, 12, 8),
            _SESSION,
            expected_sessions=(date(2026, 12, 8), _SESSION),
        )
    assert error.value.category == "HISTORY_INCOMPLETE"
    assert error.value.member_local is False

    unordered = _client(tmp_path, _Provider())
    with pytest.raises(BharatStockError) as error:
        unordered.history(
            _INSTRUMENT,
            _SESSION,
            _SESSION,
            expected_sessions=(_SESSION, _SESSION),
        )
    assert error.value.category == "HISTORY_INCOMPLETE"
    assert error.value.member_local is False
