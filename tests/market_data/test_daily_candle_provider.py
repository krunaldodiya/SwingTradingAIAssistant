"""Contract, Upstox daily, BharatStock daily, and Parquet-ledger tests."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pyarrow as pa  # pyright: ignore[reportMissingImports]
import pyarrow.parquet as pq  # pyright: ignore[reportMissingImports]
import pytest

import swing_trading_ai_assistant.market_data.bharatstock_daily as bharatstock_daily_module
import swing_trading_ai_assistant.market_data.upstox_daily as upstox_daily_module
from swing_trading_ai_assistant.market_data import daily_candle_provider as provider_api
from swing_trading_ai_assistant.market_data.bharatstock import (
    BharatStockDailyPrice,
    BharatStockError,
    BharatStockHistory,
    BharatStockInstrument,
)
from swing_trading_ai_assistant.market_data.bharatstock_daily import (
    BharatStockDailyProvider,
)
from swing_trading_ai_assistant.market_data.corporate_actions import (
    CorporateActionEventV1,
    CorporateActionKindV1,
    _event_digest_fields,
)
from swing_trading_ai_assistant.market_data.credentials import AccessToken
from swing_trading_ai_assistant.market_data.daily_candle_provider import (
    CanonicalEquityInstrument,
    DailyProviderBar,
    DailyProviderError,
    DailyProviderRateLimited,
    available_daily_candle_providers,
    create_daily_candle_provider,
    register_daily_candle_provider,
)
from swing_trading_ai_assistant.market_data.daily_candle_store import (
    file_mode_is_private,
    read_daily_ingestion_ledger,
    write_daily_candle_dataset,
)
from swing_trading_ai_assistant.market_data.historical import (
    HistoricalRequest,
    HistoricalResponse,
)
from swing_trading_ai_assistant.market_data.http import ProviderErrorCategory
from swing_trading_ai_assistant.market_data.upstox_daily import (
    ADJUSTMENT_BASIS,
    UpstoxDailyProvider,
    _bars_from_response,
    _chunks,
    _decimal,
    _price_multiplier,
    _session_from_timestamp,
    _volume,
    adjust_upstox_daily_bars,
)

_ISIN = "INE002A01018"
_START = date(2024, 1, 1)


def _instrument() -> CanonicalEquityInstrument:
    return CanonicalEquityInstrument(_ISIN, "NSE", "RELIANCE")


def _bar(
    session: date,
    close: Decimal,
    *,
    volume: int = 1_000,
) -> DailyProviderBar:
    return DailyProviderBar(
        isin=_ISIN,
        exchange="NSE",
        symbol="RELIANCE",
        session=session,
        open=close,
        high=close + Decimal("1"),
        low=close - Decimal("1"),
        close=close,
        volume=volume,
        source_open=close,
        source_high=close + Decimal("1"),
        source_low=close - Decimal("1"),
        source_close=close,
    )


def _event(
    kind: CorporateActionKindV1,
    effective: date,
    numerator: int,
    denominator: int,
) -> CorporateActionEventV1:
    announced = datetime(2024, 1, 1, tzinfo=UTC)
    return CorporateActionEventV1(
        event_digest_sha256=_event_digest_fields(
            kind, announced, effective, None, None, numerator, denominator
        ),
        kind=kind,
        announced_at=announced,
        effective_date=effective,
        record_date=None,
        cash_amount_inr=None,
        ratio_numerator=numerator,
        ratio_denominator=denominator,
    )


class _TokenProvider:
    def get_access_token(self) -> AccessToken:
        return AccessToken("test-token")


class _Historical:
    def __init__(self, responses: list[HistoricalResponse]) -> None:
        self._responses = responses
        self.requests: list[HistoricalRequest] = []

    def fetch(
        self, request: HistoricalRequest, token: AccessToken
    ) -> HistoricalResponse:
        self.requests.append(request)
        if len(self._responses) > 1:
            return self._responses.pop(0)
        return self._responses[0]


def _candle(day: date, close: float) -> list[object]:
    return [
        f"{day.isoformat()}T00:00:00+05:30",
        close,
        close + 1,
        close - 1,
        close,
        1_000,
        0,
    ]


def test_contract_registry_and_identity_validation() -> None:
    assert available_daily_candle_providers() == (
        "bharatstock",
        "nse-bhavcopy",
        "upstox",
    )
    with pytest.raises(ValueError):
        CanonicalEquityInstrument("bad", "NSE", "RELIANCE")
    with pytest.raises(ValueError):
        CanonicalEquityInstrument(_ISIN, "BSE", "RELIANCE")
    with pytest.raises(ValueError):
        register_daily_candle_provider("unknown", lambda: None)  # type: ignore[arg-type]

    provider = create_daily_candle_provider(
        "bharatstock", client=cast(Any, SimpleNamespace())
    )
    assert isinstance(provider, bharatstock_daily_module.BharatStockDailyProvider)
    with pytest.raises(ValueError):
        create_daily_candle_provider("unknown")


def test_bharatstock_adapter_preserves_source_and_provider_adjustment() -> None:
    class _Client:
        def history(
            self, instrument: BharatStockInstrument, start: date, end: date
        ) -> BharatStockHistory:
            assert (start, end) == (date(2024, 1, 1), date(2024, 1, 2))
            return BharatStockHistory(
                instrument,
                (
                    BharatStockDailyPrice(
                        date(2024, 1, 1),
                        Decimal("100"),
                        Decimal("102"),
                        Decimal("99"),
                        Decimal("101"),
                        1_000,
                        Decimal("50.5"),
                        Decimal("0.5"),
                    ),
                ),
                datetime(2024, 1, 3, tzinfo=UTC),
                ("a" * 64, "b" * 64),
                2,
            )

    provider = BharatStockDailyProvider(client=cast(Any, _Client()))
    bars = provider.fetch_daily_bars(_instrument(), date(2024, 1, 1), date(2024, 1, 2))
    assert len(bars) == 1
    assert bars[0].source_close == Decimal("101")
    assert bars[0].adjusted_close == Decimal("50.5")
    assert bars[0].adjustment_factor == Decimal("0.5")


def test_upstox_chunks_and_backward_adjusts_splits_and_bonuses() -> None:
    split = _event(CorporateActionKindV1.SPLIT, date(2024, 6, 1), 2, 1)
    bonus = _event(CorporateActionKindV1.BONUS, date(2024, 7, 1), 1, 1)
    client = _Historical(
        [
            HistoricalResponse(
                status_code=200,
                candles=[_candle(date(2024, 1, 2), 1_000.0)],
            ),
            HistoricalResponse(
                status_code=200,
                candles=[_candle(date(2024, 8, 1), 250.0)],
            ),
        ]
    )
    provider = UpstoxDailyProvider(
        historical_client=cast(Any, client),
        token_provider=_TokenProvider(),
        instrument_key_resolver=lambda instrument: instrument.instrument_key,
        corporate_action_resolver=lambda isin, as_of: (split, bonus),
        chunk_days=200,
        sleeper=lambda _delay: None,
    )
    bars = provider.fetch_daily_bars(_instrument(), date(2024, 1, 2), date(2024, 8, 1))
    assert len(client.requests) == 2
    assert client.requests[0].unit == "days"
    assert client.requests[0].interval == 1
    assert bars[0].source_close == Decimal("1000.0")
    assert bars[0].adjustment_factor == Decimal("0.25")
    assert bars[0].adjustment_basis == ADJUSTMENT_BASIS
    assert bars[0].corporate_action_sha256 is not None
    assert bars[-1].adjustment_factor == Decimal("1")


def test_upstox_adjustment_digest_and_unverified_splice() -> None:
    split = _event(CorporateActionKindV1.SPLIT, date(2024, 6, 1), 2, 1)
    result = adjust_upstox_daily_bars(
        (_bar(date(2024, 1, 1), Decimal("100")),),
        (split,),
        to_date=date(2024, 12, 31),
    )
    assert result.adjustment_basis == ADJUSTMENT_BASIS
    assert result.bars[0].close == Decimal("50")
    assert (
        result.corporate_action_sha256
        == hashlib.sha256(
            json.dumps(
                [split.event_digest_sha256],
                ensure_ascii=True,
                separators=(",", ":"),
            ).encode("ascii")
        ).hexdigest()
    )

    with pytest.raises(DailyProviderError, match="UNVERIFIED_SPLICE"):
        adjust_upstox_daily_bars(
            (
                _bar(date(2024, 1, 1), Decimal("100")),
                _bar(date(2024, 1, 2), Decimal("200")),
            ),
            (),
            to_date=date(2024, 12, 31),
        )


def test_upstox_retries_rate_limit_and_stops_cleanly() -> None:
    rate_limited = HistoricalResponse(
        status_code=429,
        candles=[],
        error_category=ProviderErrorCategory.RATE_LIMITED,
    )
    success = HistoricalResponse(
        status_code=200, candles=[_candle(date(2024, 1, 2), 100.0)]
    )
    sleeps: list[float] = []
    provider = UpstoxDailyProvider(
        historical_client=cast(Any, _Historical([rate_limited, success])),
        token_provider=_TokenProvider(),
        instrument_key_resolver=lambda instrument: instrument.instrument_key,
        corporate_action_resolver=lambda isin, as_of: (),
        sleeper=sleeps.append,
        max_attempts=2,
    )
    bars = provider.fetch_daily_bars(_instrument(), date(2024, 1, 2), date(2024, 1, 2))
    assert len(bars) == 1
    assert sleeps == [1.0]

    exhausted = UpstoxDailyProvider(
        historical_client=cast(Any, _Historical([rate_limited])),
        token_provider=_TokenProvider(),
        instrument_key_resolver=lambda instrument: instrument.instrument_key,
        corporate_action_resolver=lambda isin, as_of: (),
        sleeper=lambda _delay: None,
        max_attempts=2,
    )
    with pytest.raises(DailyProviderRateLimited):
        exhausted.fetch_daily_bars(_instrument(), date(2024, 1, 2), date(2024, 1, 2))


def test_store_writes_private_parquet_and_reads_ledger(tmp_path: Path) -> None:
    bars = (
        _bar(date(2024, 1, 1), Decimal("100")),
        _bar(date(2024, 1, 2), Decimal("101")),
    )
    receipt = write_daily_candle_dataset(
        tmp_path,
        "upstox",
        bars,
        retrieved_at=datetime(2024, 1, 3, tzinfo=UTC),
        adjustment_basis=ADJUSTMENT_BASIS,
        corporate_action_sha256="c" * 64,
    )
    path = tmp_path / receipt.relative_path
    assert path.is_file()
    assert file_mode_is_private(path)
    assert receipt.row_count == 2

    ledger = read_daily_ingestion_ledger(tmp_path)
    assert len(ledger) == 1
    assert ledger[0].provider == "upstox"
    assert ledger[0].isin == _ISIN
    assert ledger[0].row_count == 2
    assert ledger[0].corporate_action_sha256 == "c" * 64

    # Exact replay is stable; a conflicting payload is rejected.
    assert (
        write_daily_candle_dataset(
            tmp_path,
            "upstox",
            bars,
            retrieved_at=datetime(2024, 1, 3, tzinfo=UTC),
            adjustment_basis=ADJUSTMENT_BASIS,
            corporate_action_sha256="c" * 64,
        )
        == receipt
    )
    with pytest.raises(ValueError, match="already differs"):
        write_daily_candle_dataset(
            tmp_path,
            "upstox",
            (
                _bar(date(2024, 1, 1), Decimal("999")),
                _bar(date(2024, 1, 2), Decimal("999")),
            ),
            retrieved_at=datetime(2024, 1, 3, tzinfo=UTC),
            adjustment_basis=ADJUSTMENT_BASIS,
            corporate_action_sha256="c" * 64,
        )


@pytest.mark.parametrize(
    "bar",
    (
        _bar(date(2024, 1, 1), Decimal("100")),
        lambda: DailyProviderBar(
            isin=_ISIN,
            exchange="NSE",
            symbol="RELIANCE",
            session=date(2024, 1, 1),
            open=Decimal("100"),
            high=Decimal("99"),
            low=Decimal("98"),
            close=Decimal("100"),
            volume=1,
            source_open=Decimal("100"),
            source_high=Decimal("99"),
            source_low=Decimal("98"),
            source_close=Decimal("100"),
        ),
    ),
)
def test_daily_provider_bar_rejects_invalid_ohlc(bar: object) -> None:
    if callable(bar):
        with pytest.raises(ValueError):
            bar()
    else:
        assert isinstance(bar, DailyProviderBar)


def test_upstox_rejects_non_midnight_session_and_bad_range() -> None:
    client = _Historical(
        [
            HistoricalResponse(
                status_code=200,
                candles=[
                    [
                        "2024-01-02T09:15:00+05:30",
                        100,
                        101,
                        99,
                        100,
                        1000,
                        0,
                    ]
                ],
            )
        ]
    )
    provider = UpstoxDailyProvider(
        historical_client=cast(Any, client),
        token_provider=_TokenProvider(),
        instrument_key_resolver=lambda instrument: instrument.instrument_key,
        corporate_action_resolver=lambda isin, as_of: (),
    )
    with pytest.raises(DailyProviderError, match="SESSION_ALIGNMENT"):
        provider.fetch_daily_bars(_instrument(), date(2024, 1, 2), date(2024, 1, 2))
    with pytest.raises(ValueError):
        provider.fetch_daily_bars(_instrument(), date(2024, 1, 2), date(2024, 1, 1))


def test_provider_analytical_projection_and_missing_resolver() -> None:
    assert provider_api.analytical_float(Decimal("1.5")) == 1.5
    with pytest.raises(ValueError):
        provider_api.analytical_float(Decimal("Infinity"))
    with pytest.raises(ValueError):
        UpstoxDailyProvider(
            historical_client=cast(Any, _Historical([])),
            token_provider=_TokenProvider(),
        )


def test_upstox_adjustment_rejects_unsupported_ratio_and_parse_failures() -> None:
    rights = _event(CorporateActionKindV1.RIGHTS, date(2024, 6, 1), 1, 1)
    with pytest.raises(DailyProviderError, match="UNSUPPORTED_CORPORATE_ACTION_RATIO"):
        _price_multiplier(rights)

    with pytest.raises(ValueError):
        _chunks(date(2024, 1, 2), date(2024, 1, 1), 10)
    with pytest.raises(ValueError):
        _chunks(date(2024, 1, 1), date(2024, 1, 2), 0)
    for timestamp in ("not-a-date", "2024-01-02T00:00:00"):
        with pytest.raises(DailyProviderError, match="CANDLE_INVALID"):
            _session_from_timestamp(timestamp)
    with pytest.raises(DailyProviderError, match="CANDLE_INVALID"):
        _volume(Decimal("1.5"))
    with pytest.raises(DailyProviderError, match="CANDLE_INVALID"):
        _volume(-1)
    with pytest.raises(DailyProviderError, match="CANDLE_INVALID"):
        _volume("not-a-number")
    with pytest.raises(DailyProviderError, match="CANDLE_INVALID"):
        _volume(Decimal("9007199254740992"))
    with pytest.raises(DailyProviderError, match="CANDLE_INVALID"):
        _decimal(0)
    with pytest.raises(DailyProviderError, match="CANDLE_INVALID"):
        _decimal("not-a-number")
    with pytest.raises(DailyProviderError, match="CANDLE_INVALID"):
        _bars_from_response(_instrument(), [[None, 1, 2, 0.5, 1, 1]])
    with pytest.raises(DailyProviderError, match="CANDLE_INVALID"):
        _bars_from_response(_instrument(), [[None, 1, 2, 0.5, 1]])
    with pytest.raises(DailyProviderError, match="CANDLE_INVALID"):
        _bars_from_response(
            _instrument(), [["2024-01-02T00:00:00+05:30", "x", 2, 1, 1, 1]]
        )
    with pytest.raises(DailyProviderError, match="CANDLE_INVALID"):
        _bars_from_response(
            _instrument(), [["2024-01-02T00:00:00+05:30", 100, 99, 98, 100, 1]]
        )


def test_upstox_http_failure_and_empty_history() -> None:
    auth_failed = HistoricalResponse(
        status_code=401,
        candles=[],
        error_category=ProviderErrorCategory.AUTHENTICATION,
    )
    provider = UpstoxDailyProvider(
        historical_client=cast(Any, _Historical([auth_failed])),
        token_provider=_TokenProvider(),
        instrument_key_resolver=lambda instrument: instrument.instrument_key,
        corporate_action_resolver=lambda isin, as_of: (),
        max_attempts=1,
    )
    with pytest.raises(DailyProviderError, match="AUTHENTICATION"):
        provider.fetch_daily_bars(_instrument(), date(2024, 1, 2), date(2024, 1, 2))

    empty = UpstoxDailyProvider(
        historical_client=cast(Any, _Historical([])),
        token_provider=_TokenProvider(),
        instrument_key_resolver=lambda instrument: instrument.instrument_key,
        corporate_action_resolver=lambda isin, as_of: (),
    )
    empty._client = cast(Any, _Historical([HistoricalResponse(200, [])]))
    with pytest.raises(DailyProviderError, match="EMPTY_HISTORY"):
        empty.fetch_daily_bars(_instrument(), date(2024, 1, 2), date(2024, 1, 2))

    with pytest.raises(ValueError, match="multi-year"):
        empty.fetch_daily_bars(_instrument(), date(2000, 1, 1), date(2020, 1, 1))


def test_upstox_request_gate_identity_and_session_range_guards() -> None:
    success = HistoricalResponse(
        status_code=200,
        candles=[_candle(date(2024, 1, 2), 100.0)],
    )
    gates: list[int] = []
    provider = UpstoxDailyProvider(
        historical_client=cast(Any, _Historical([success])),
        token_provider=_TokenProvider(),
        instrument_key_resolver=lambda instrument: instrument.instrument_key,
        corporate_action_resolver=lambda isin, as_of: (),
        request_gate=lambda: gates.append(1),
    )
    provider.fetch_daily_bars(_instrument(), date(2024, 1, 2), date(2024, 1, 2))
    assert gates == [1]

    mismatch = UpstoxDailyProvider(
        historical_client=cast(Any, _Historical([success])),
        token_provider=_TokenProvider(),
        instrument_key_resolver=lambda instrument: "BSE_EQ|INE002A01018",
        corporate_action_resolver=lambda isin, as_of: (),
    )
    with pytest.raises(DailyProviderError, match="IDENTITY_MISMATCH"):
        mismatch.fetch_daily_bars(_instrument(), date(2024, 1, 2), date(2024, 1, 2))

    outside = UpstoxDailyProvider(
        historical_client=cast(
            Any,
            _Historical(
                [
                    HistoricalResponse(
                        status_code=200,
                        candles=[_candle(date(2024, 1, 3), 100.0)],
                    )
                ]
            ),
        ),
        token_provider=_TokenProvider(),
        instrument_key_resolver=lambda instrument: instrument.instrument_key,
        corporate_action_resolver=lambda isin, as_of: (),
        chunk_days=1,
    )
    with pytest.raises(DailyProviderError, match="OUTSIDE_RANGE"):
        outside.fetch_daily_bars(_instrument(), date(2024, 1, 2), date(2024, 1, 2))


def test_bharatstock_adapter_failure_paths() -> None:
    provider = BharatStockDailyProvider(client=cast(Any, SimpleNamespace()))
    with pytest.raises(ValueError):
        provider.fetch_daily_bars(_instrument(), date(2024, 1, 2), date(2024, 1, 1))

    class _ErrorClient:
        def history(self, *args: object, **kwargs: object) -> object:
            raise BharatStockError("PROVIDER_UNAVAILABLE", member_local=False)

    with pytest.raises(DailyProviderError, match="PROVIDER_UNAVAILABLE"):
        BharatStockDailyProvider(client=cast(Any, _ErrorClient())).fetch_daily_bars(
            _instrument(), date(2024, 1, 1), date(2024, 1, 2)
        )

    class _OutOfRangeClient:
        def history(
            self, instrument: BharatStockInstrument, start: date, end: date
        ) -> BharatStockHistory:
            return BharatStockHistory(
                instrument,
                (
                    BharatStockDailyPrice(
                        date(2023, 12, 31),
                        Decimal("100"),
                        Decimal("102"),
                        Decimal("99"),
                        Decimal("101"),
                        1_000,
                        None,
                        None,
                    ),
                ),
                datetime(2024, 1, 3, tzinfo=UTC),
                ("a" * 64, "b" * 64),
                2,
            )

    with pytest.raises(DailyProviderError, match="OUTSIDE_RANGE"):
        BharatStockDailyProvider(
            client=cast(Any, _OutOfRangeClient())
        ).fetch_daily_bars(_instrument(), date(2024, 1, 1), date(2024, 1, 2))


def test_retained_resolvers_use_snapshot_and_corporate_action_stores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = upstox_daily_module

    class _Lease:
        def close(self) -> None:
            pass

    class _Catalog:
        def __enter__(self) -> _Catalog:
            return self

        def __exit__(self, *args: object) -> None:
            pass

    class _Snapshots:
        def __init__(self, *args: object) -> None:
            pass

        def resolve_equity(self, **kwargs: object) -> object:
            return SimpleNamespace(
                instrument=SimpleNamespace(
                    isin=_ISIN,
                    exchange="NSE",
                    instrument_key=f"NSE_EQ|{_ISIN}",
                )
            )

    class _Actions:
        def __init__(self, *args: object) -> None:
            pass

        def resolve(self, **kwargs: object) -> tuple[object, object]:
            return (
                object(),
                SimpleNamespace(
                    events=(
                        _event(CorporateActionKindV1.SPLIT, date(2024, 6, 1), 2, 1),
                    )
                ),
            )

    monkeypatch.setattr(module, "_acquire_read_lease", lambda root: _Lease())
    monkeypatch.setattr(module, "DuckDBCatalog", lambda *args, **kwargs: _Catalog())
    monkeypatch.setattr(module, "InstrumentSnapshotStoreV1", _Snapshots)
    monkeypatch.setattr(module, "CorporateActionSnapshotStoreV1", _Actions)

    assert (
        module.resolve_retained_instrument_key(
            tmp_path, _instrument(), datetime(2024, 1, 1, tzinfo=UTC)
        )
        == f"NSE_EQ|{_ISIN}"
    )
    events = module.resolve_retained_corporate_actions(
        tmp_path, _ISIN, datetime(2024, 1, 1, tzinfo=UTC)
    )
    assert len(events) == 1

    class _MismatchSnapshots(_Snapshots):
        def resolve_equity(self, **kwargs: object) -> object:
            return SimpleNamespace(
                instrument=SimpleNamespace(
                    isin="INE000A01001",
                    exchange="NSE",
                    instrument_key="NSE_EQ|INE000A01001",
                )
            )

    monkeypatch.setattr(module, "InstrumentSnapshotStoreV1", _MismatchSnapshots)
    with pytest.raises(DailyProviderError, match="IDENTITY_MISMATCH"):
        module.resolve_retained_instrument_key(
            tmp_path, _instrument(), datetime(2024, 1, 1, tzinfo=UTC)
        )


def test_store_rejects_invalid_roots_empty_bars_and_unreadable_metadata(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="absolute"):
        write_daily_candle_dataset(
            Path("relative"),
            "upstox",
            (_bar(date(2024, 1, 1), Decimal("100")),),
            retrieved_at=datetime(2024, 1, 3, tzinfo=UTC),
            adjustment_basis=ADJUSTMENT_BASIS,
        )
    with pytest.raises(ValueError, match="required"):
        write_daily_candle_dataset(
            tmp_path,
            "upstox",
            (),
            retrieved_at=datetime(2024, 1, 3, tzinfo=UTC),
            adjustment_basis=ADJUSTMENT_BASIS,
        )
    assert read_daily_ingestion_ledger(tmp_path) == ()
    assert not file_mode_is_private(tmp_path / "missing.parquet")

    # An unrelated Parquet file without provider metadata is ignored.
    path = tmp_path / "adjusted_daily" / "provider=upstox" / "req=bad" / "data.parquet"
    path.parent.mkdir(parents=True)
    pq.write_table(pa.table({"symbol": ["X"]}), path)
    assert read_daily_ingestion_ledger(tmp_path) == ()


def test_store_rejects_mixed_identity_and_duplicate_sessions(tmp_path: Path) -> None:
    other = DailyProviderBar(
        isin="INE002A01018",
        exchange="NSE",
        symbol="TCS",
        session=date(2024, 1, 1),
        open=Decimal("100"),
        high=Decimal("101"),
        low=Decimal("99"),
        close=Decimal("100"),
        volume=1,
        source_open=Decimal("100"),
        source_high=Decimal("101"),
        source_low=Decimal("99"),
        source_close=Decimal("100"),
    )
    with pytest.raises(ValueError, match="canonical instrument"):
        write_daily_candle_dataset(
            tmp_path,
            "upstox",
            (_bar(date(2024, 1, 1), Decimal("100")), other),
            retrieved_at=datetime(2024, 1, 3, tzinfo=UTC),
            adjustment_basis=ADJUSTMENT_BASIS,
        )
    with pytest.raises(ValueError, match="duplicate"):
        write_daily_candle_dataset(
            tmp_path,
            "upstox",
            (
                _bar(date(2024, 1, 1), Decimal("100")),
                _bar(date(2024, 1, 1), Decimal("101")),
            ),
            retrieved_at=datetime(2024, 1, 3, tzinfo=UTC),
            adjustment_basis=ADJUSTMENT_BASIS,
        )
