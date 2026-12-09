"""Tests for the bounded multi-year daily OHLCV backfill runner."""

from __future__ import annotations

import base64
import importlib.util
import json
import sys
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import cast

import pytest

from swing_trading_ai_assistant.market_data.daily_candle_provider import (
    CanonicalEquityInstrument,
    DailyProviderBar,
    DailyProviderError,
    DailyProviderRateLimited,
)
from swing_trading_ai_assistant.market_data.daily_candle_store import (
    write_daily_candle_dataset,
)
from swing_trading_ai_assistant.market_data.nse_bhavcopy import (
    NseBhavcopyProvider,
)


def _module() -> ModuleType:
    path = Path(__file__).parents[1] / "scripts" / "backfill_daily_ohlcv.py"
    spec = importlib.util.spec_from_file_location("backfill_daily_ohlcv", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _universe(path: Path, rows: tuple[tuple[str, str], ...]) -> Path:
    csv_text = "Symbol,ISIN Code,Series\n" + "".join(
        f"{symbol},{isin},EQ\n" for isin, symbol in rows
    )
    path.write_text(
        json.dumps(
            {"nifty200_source_csv_base64": base64.b64encode(csv_text.encode()).decode()}
        )
    )
    return path


def _instruments(
    rows: tuple[tuple[str, str], ...],
) -> tuple[CanonicalEquityInstrument, ...]:
    return tuple(
        CanonicalEquityInstrument(isin, "NSE", symbol) for isin, symbol in rows
    )


def _bar(instrument: CanonicalEquityInstrument, session: date) -> DailyProviderBar:
    return DailyProviderBar(
        isin=instrument.isin,
        exchange="NSE",
        symbol=instrument.symbol,
        session=session,
        open=Decimal("100"),
        high=Decimal("101"),
        low=Decimal("99"),
        close=Decimal("100"),
        volume=1_000,
        source_open=Decimal("100"),
        source_high=Decimal("101"),
        source_low=Decimal("99"),
        source_close=Decimal("100"),
    )


class _Provider:
    provider_id = "upstox"
    supports_native_adjustment = False

    def __init__(self, *, rate_limit_once: bool = False) -> None:
        self.calls: list[tuple[str, date, date]] = []
        self.rate_limit_once = rate_limit_once

    def fetch_daily_bars(
        self, instrument: CanonicalEquityInstrument, start: date, end: date
    ) -> tuple[DailyProviderBar, ...]:
        self.calls.append((instrument.symbol, start, end))
        if self.rate_limit_once:
            self.rate_limit_once = False
            raise DailyProviderRateLimited("RATE_LIMITED")
        if start == end:
            return (_bar(instrument, start),)
        return (_bar(instrument, start), _bar(instrument, end))


_ROWS = (("INE002A01018", "RELIANCE"), ("INE000A01001", "AAA"))
_START = date(2023, 1, 1)
_END = date(2024, 12, 31)


def test_run_backfill_resumes_from_checkpoint_and_ledger(tmp_path: Path) -> None:
    module = _module()
    snapshot = _universe(tmp_path / "universe.json", _ROWS)
    instruments = _instruments(_ROWS)[:1]
    checkpoint = tmp_path / "checkpoint.json"
    provider = _Provider()
    first = module.run_backfill(
        provider_id="upstox",
        storage_root=tmp_path,
        instruments=instruments,
        start=_START,
        end=_END,
        checkpoint_path=checkpoint,
        provider=provider,
        limit=1,
        chunk_days=366,
    )
    assert first["status"] == "COMPLETE"
    assert first["chunks_completed"] == 1
    assert len(provider.calls) == 1
    assert checkpoint.is_file()
    assert oct(checkpoint.stat().st_mode & 0o777) == "0o600"

    resumed = module.run_backfill(
        provider_id="upstox",
        storage_root=tmp_path,
        instruments=instruments,
        start=_START,
        end=_END,
        checkpoint_path=checkpoint,
        provider=provider,
        chunk_days=366,
    )
    assert resumed["status"] == "COMPLETE"
    assert resumed["chunks_completed"] == 1
    assert len(provider.calls) == 2
    assert provider.calls[0][1] != provider.calls[1][1]

    dry = module.run_backfill(
        provider_id="upstox",
        storage_root=tmp_path,
        instruments=instruments,
        start=_START,
        end=_END,
        checkpoint_path=tmp_path / "other-checkpoint.json",
        dry_run=True,
        chunk_days=366,
    )
    assert dry["status"] == "DRY_RUN"
    assert dry["chunks_pending"] == 0
    assert snapshot.is_file()


def test_run_backfill_rate_limit_saves_checkpoint_then_resumes(
    tmp_path: Path,
) -> None:
    module = _module()
    instruments = _instruments(_ROWS)[:1]
    checkpoint = tmp_path / "checkpoint.json"
    limited = module.run_backfill(
        provider_id="upstox",
        storage_root=tmp_path,
        instruments=instruments,
        start=_START,
        end=_START,
        checkpoint_path=checkpoint,
        provider=_Provider(rate_limit_once=True),
    )
    assert limited["status"] == "RATE_LIMITED"
    assert checkpoint.is_file()

    completed = module.run_backfill(
        provider_id="upstox",
        storage_root=tmp_path,
        instruments=instruments,
        start=_START,
        end=_START,
        checkpoint_path=checkpoint,
        provider=_Provider(),
    )
    assert completed["status"] == "COMPLETE"
    assert completed["chunks_completed"] == 1


def test_run_backfill_records_failures_and_treats_empty_chunk_as_complete(
    tmp_path: Path,
) -> None:
    module = _module()
    instruments = _instruments(_ROWS)[:1]
    checkpoint = tmp_path / "checkpoint.json"

    class _Failing(_Provider):
        def __init__(self) -> None:
            super().__init__()
            self.count = 0

        def fetch_daily_bars(
            self, instrument: CanonicalEquityInstrument, start: date, end: date
        ) -> tuple[DailyProviderBar, ...]:
            self.count += 1
            if self.count == 1:
                raise DailyProviderError("PROVIDER_SESSION_ALIGNMENT_INVALID")
            raise DailyProviderError("PROVIDER_EMPTY_HISTORY")

    summary = module.run_backfill(
        provider_id="upstox",
        storage_root=tmp_path,
        instruments=instruments,
        start=date(2023, 1, 1),
        end=date(2024, 12, 31),
        checkpoint_path=checkpoint,
        provider=_Failing(),
        chunk_days=366,
    )
    assert summary["status"] == "COMPLETE_WITH_FAILURES"
    assert summary["chunks_failed"] == 1


def test_symbol_and_isin_filters_and_checkpoint_mismatch(tmp_path: Path) -> None:
    module = _module()
    snapshot = _universe(tmp_path / "universe.json", _ROWS)
    assert [
        item.symbol for item in module.resolve_instruments(snapshot, symbols=("AAA",))
    ] == ["AAA"]
    assert [
        item.symbol
        for item in module.resolve_instruments(snapshot, isins=("INE002A01018",))
    ] == ["RELIANCE"]
    with pytest.raises(ValueError, match="symbol filter"):
        module.resolve_instruments(snapshot, symbols=("MISSING",))
    with pytest.raises(ValueError, match="symbol filter"):
        module.resolve_instruments(snapshot, symbols=("",))
    with pytest.raises(ValueError, match="ISIN filter"):
        module.resolve_instruments(snapshot, isins=("INE999A01019",))

    instruments = _instruments(_ROWS)[:1]
    checkpoint = tmp_path / "checkpoint.json"
    module.run_backfill(
        provider_id="upstox",
        storage_root=tmp_path,
        instruments=instruments,
        start=_START,
        end=_START,
        checkpoint_path=checkpoint,
        provider=_Provider(),
    )
    with pytest.raises(ValueError, match="does not match"):
        module.run_backfill(
            provider_id="bharatstock",
            storage_root=tmp_path,
            instruments=instruments,
            start=_START,
            end=_START,
            checkpoint_path=checkpoint,
            provider=_Provider(),
        )


def test_probe_reports_exact_range_without_writing(tmp_path: Path) -> None:
    module = _module()
    instrument = _instruments(_ROWS)[0]
    provider = _Provider()
    result = module.probe(
        provider_id="upstox",
        storage_root=tmp_path,
        instrument=instrument,
        start=_START,
        end=_END,
        provider=provider,
    )
    assert result["earliest_session"] == _START.isoformat()
    assert result["latest_session"] == _END.isoformat()
    assert result["bar_count"] == 2
    assert not (tmp_path / "adjusted_daily").exists()


def test_cli_dry_run_does_not_need_a_provider(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _module()
    snapshot = _universe(tmp_path / "universe.json", _ROWS)
    code = module.main(
        [
            "--provider",
            "upstox",
            "--storage-root",
            str(tmp_path),
            "--universe-snapshot",
            str(snapshot),
            "--symbols",
            "RELIANCE",
            "--start",
            _START.isoformat(),
            "--end",
            _END.isoformat(),
            "--dry-run",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "DRY_RUN"
    assert payload["chunks_pending"] == 2


def test_chunk_and_checkpoint_validation(tmp_path: Path) -> None:
    module = _module()
    with pytest.raises(ValueError):
        module.chunk_ranges(_END, _START)
    with pytest.raises(ValueError):
        module.chunk_ranges(_START, _END, chunk_days=0)
    assert module.chunk_ranges(date(2024, 1, 1), date(2024, 1, 1)) == (
        (date(2024, 1, 1), date(2024, 1, 1)),
    )
    checkpoint = tmp_path / "checkpoint.json"
    checkpoint.write_text("{bad")
    with pytest.raises(ValueError, match="unreadable"):
        module.load_checkpoint(checkpoint, provider="upstox", start=_START, end=_END)
    checkpoint.write_text(json.dumps({"schema": "wrong"}))
    with pytest.raises(ValueError, match="does not match"):
        module.load_checkpoint(checkpoint, provider="upstox", start=_START, end=_END)
    checkpoint.write_text(
        json.dumps(
            {
                "schema": module.CHECKPOINT_SCHEMA,
                "provider": "upstox",
                "start": _START.isoformat(),
                "end": _END.isoformat(),
                "completed": "bad",
                "failed": {},
            }
        )
    )
    with pytest.raises(ValueError, match="invalid"):
        module.load_checkpoint(checkpoint, provider="upstox", start=_START, end=_END)


def test_run_backfill_rejects_invalid_options(tmp_path: Path) -> None:
    module = _module()
    instruments = _instruments(_ROWS)[:1]
    base = {
        "provider_id": "upstox",
        "storage_root": tmp_path,
        "instruments": instruments,
        "start": _START,
        "end": _END,
        "checkpoint_path": tmp_path / "c.json",
        "provider": _Provider(),
    }
    with pytest.raises(ValueError, match="unsupported provider"):
        module.run_backfill(**cast(dict, {**base, "provider_id": "bad"}))
    with pytest.raises(ValueError, match="absolute"):
        module.run_backfill(**cast(dict, {**base, "storage_root": Path("x")}))
    with pytest.raises(ValueError, match="limit"):
        module.run_backfill(**cast(dict, {**base, "limit": 0}))
    with pytest.raises(ValueError, match="delay"):
        module.run_backfill(**cast(dict, {**base, "delay": -1.0}))


def test_build_provider_supports_nse_bhavcopy(tmp_path: Path) -> None:
    provider = _module()._build_provider(
        "nse-bhavcopy", tmp_path, start=_START, end=_END
    )
    assert isinstance(provider, NseBhavcopyProvider)


def test_retained_sessions_reads_retained_calendar(tmp_path: Path) -> None:
    path = tmp_path / "calendar-schedules" / "sha256" / "calendar.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "covered_from": "2023-01-01",
                "covered_to": "2024-12-31",
                "sessions": [
                    {"trade_date": "2023-01-02"},
                    {"trade_date": "2023-01-03"},
                ],
            }
        )
    )
    assert _module()._retained_sessions(tmp_path, _START, _END) == (
        date(2023, 1, 2),
        date(2023, 1, 3),
    )


def test_retained_sessions_ignores_a_partial_calendar(tmp_path: Path) -> None:
    path = tmp_path / "calendar-schedules" / "sha256" / "partial.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "covered_from": "2023-01-01",
                "covered_to": "2023-12-31",
                "sessions": [{"trade_date": "2023-01-02"}],
            }
        )
    )
    assert _module()._retained_sessions(tmp_path, date(2023, 1, 1), _END) is None


def test_covered_keys_ignores_backup_provider_directory(tmp_path: Path) -> None:
    instrument = _instruments(_ROWS)[0]
    write_daily_candle_dataset(
        tmp_path,
        "nse-bhavcopy",
        (_bar(instrument, _START),),
        retrieved_at=datetime(2024, 1, 1, tzinfo=UTC),
        adjustment_basis="SPLIT_AND_BONUS_ADJUSTED",
    )
    source = tmp_path / "adjusted_daily" / "provider=nse-bhavcopy"
    target = tmp_path / "adjusted_daily" / "provider=nse-bhavcopy-partial"
    source.rename(target)
    assert _module()._covered_keys(tmp_path, "nse-bhavcopy") == set()
