"""Parity harness tests for retained daily provider stores."""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import ModuleType

from swing_trading_ai_assistant.market_data.daily_candle_provider import (
    DailyProviderBar,
)
from swing_trading_ai_assistant.market_data.daily_candle_store import (
    write_daily_candle_dataset,
)

_START = date(2024, 1, 1)
_END = date(2024, 1, 31)


def _module() -> ModuleType:
    path = Path(__file__).parents[1] / "scripts" / "compare_daily_providers.py"
    spec = importlib.util.spec_from_file_location("compare_daily_providers", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _bar(
    *,
    provider: str,
    close: Decimal,
    adjusted: Decimal,
    factor: Decimal,
) -> DailyProviderBar:
    return DailyProviderBar(
        isin="INE002A01018",
        exchange="NSE",
        symbol="RELIANCE",
        session=_START,
        open=close,
        high=close + Decimal("1"),
        low=close - Decimal("1"),
        close=close,
        volume=1_000,
        source_open=close,
        source_high=close + Decimal("1"),
        source_low=close - Decimal("1"),
        source_close=close,
        adjusted_close=adjusted,
        adjustment_factor=factor,
        adjustment_basis=(
            "SPLIT_AND_BONUS_ADJUSTED"
            if provider == "nse-bhavcopy"
            else "PROVIDER_REPORTED"
        ),
        source_isin="INE002A01018" if provider == "nse-bhavcopy" else None,
        source_symbol="RELIANCE" if provider == "nse-bhavcopy" else None,
        source_series="EQ" if provider == "nse-bhavcopy" else None,
        as_of=_END if provider == "nse-bhavcopy" else None,
    )


def _write(
    root: Path,
    provider: str,
    *,
    close: str = "100",
    adjusted: str = "50",
    factor: str = "0.5",
    retrieved_at: datetime = datetime(2024, 2, 1, tzinfo=UTC),
) -> None:
    write_daily_candle_dataset(
        root,
        provider,
        (
            _bar(
                provider=provider,
                close=Decimal(close),
                adjusted=Decimal(adjusted),
                factor=Decimal(factor),
            ),
        ),
        retrieved_at=retrieved_at,
        adjustment_basis=(
            "SPLIT_AND_BONUS_ADJUSTED"
            if provider == "nse-bhavcopy"
            else "PROVIDER_REPORTED"
        ),
        corporate_action_sha256=("a" * 64 if provider == "nse-bhavcopy" else None),
    )


def test_parity_pass(tmp_path: Path) -> None:
    _write(tmp_path, "bharatstock")
    _write(tmp_path, "nse-bhavcopy")
    report = _module().compare(
        tmp_path,
        reference="bharatstock",
        candidate="nse-bhavcopy",
        start=_START,
        end=_END,
    )
    assert report["status"] == "PASS"
    assert report["matched"] == 1
    assert report["adjusted_compared"] == 1
    assert report["raw_mismatches"] == 0
    assert report["adjusted_mismatches"] == 0


def test_parity_detects_raw_and_adjusted_mismatch(tmp_path: Path) -> None:
    _write(tmp_path, "bharatstock")
    _write(
        tmp_path,
        "nse-bhavcopy",
        close="101",
        adjusted="50.5",
        factor="0.5",
        retrieved_at=datetime(2024, 2, 2, tzinfo=UTC),
    )
    report = _module().compare(
        tmp_path,
        reference="bharatstock",
        candidate="nse-bhavcopy",
        start=_START,
        end=_END,
    )
    assert report["status"] == "FAIL"
    assert report["raw_mismatches"] >= 1
    assert report["adjusted_mismatches"] >= 1


def test_parity_classifies_reference_raw_scaled_rows(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "bharatstock",
        close="50",
        adjusted="50",
        factor="1",
    )
    _write(
        tmp_path,
        "nse-bhavcopy",
        close="100",
        adjusted="50",
        factor="0.5",
        retrieved_at=datetime(2024, 2, 2, tzinfo=UTC),
    )
    report = _module().compare(
        tmp_path,
        reference="bharatstock",
        candidate="nse-bhavcopy",
        start=_START,
        end=_END,
    )
    assert report["status"] == "PASS"
    assert report["raw_scaled_mismatches"] >= 1
    assert report["raw_mismatches"] == 0
    assert report["adjusted_mismatches"] == 0


def test_parity_accepts_adjusted_rounding(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "bharatstock",
        close="556.1",
        adjusted="185.3667",
        factor="0.3333333333333333",
    )
    _write(
        tmp_path,
        "nse-bhavcopy",
        close="556.1",
        adjusted="185.3666666666666666666666667",
        factor="0.3333333333333333333333333333",
        retrieved_at=datetime(2024, 2, 2, tzinfo=UTC),
    )
    report = _module().compare(
        tmp_path,
        reference="bharatstock",
        candidate="nse-bhavcopy",
        start=_START,
        end=_END,
    )
    assert report["status"] == "PASS"
    assert report["adjusted_mismatches"] == 0


def test_parity_classifies_reference_missing_adjustment(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "bharatstock",
        close="100",
        adjusted="100",
        factor="1",
    )
    _write(
        tmp_path,
        "nse-bhavcopy",
        close="100",
        adjusted="50",
        factor="0.5",
        retrieved_at=datetime(2024, 2, 2, tzinfo=UTC),
    )
    report = _module().compare(
        tmp_path,
        reference="bharatstock",
        candidate="nse-bhavcopy",
        start=_START,
        end=_END,
    )
    assert report["status"] == "PASS"
    assert report["reference_adjustment_missing"] == 1
    assert report["adjusted_mismatches"] == 0


def test_parity_filters_to_the_requested_universe(tmp_path: Path) -> None:
    _write(tmp_path, "bharatstock")
    _write(tmp_path, "nse-bhavcopy")
    included = _module().compare(
        tmp_path,
        reference="bharatstock",
        candidate="nse-bhavcopy",
        start=_START,
        end=_END,
        symbols={"RELIANCE"},
    )
    assert included["reference_rows"] == 1
    assert included["universe_symbol_count"] == 1
    excluded = _module().compare(
        tmp_path,
        reference="bharatstock",
        candidate="nse-bhavcopy",
        start=_START,
        end=_END,
        symbols={"OTHER"},
    )
    assert excluded["reference_rows"] == 0
    assert excluded["status"] == "PASS"
