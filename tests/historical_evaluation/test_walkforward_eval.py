"""Unit tests for the zero-look-ahead cost-aware walk-forward evaluator."""

from __future__ import annotations

import json
from contextlib import redirect_stdout
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from typing import Any, cast

import pyarrow as pa  # pyright: ignore[reportMissingImports]
import pyarrow.parquet as pq  # pyright: ignore[reportMissingImports]

from swing_trading_ai_assistant.historical_evaluation.walkforward_eval import (
    DailyBar,
    format_walkforward_table,
    main,
    prepare_symbol_series,
    run_walkforward_evaluation,
    simulate_trade,
    summarize_trades,
)

_PA: Any = pa
_PQ: Any = pq


def _write_parquet_bars(
    storage_root: Path,
    rows: list[dict[str, object]],
) -> None:
    pq_path = (
        storage_root
        / "adjusted_daily"
        / "provider=bharatstock"
        / "year=2026"
        / "data.parquet"
    )
    pq_path.parent.mkdir(parents=True, exist_ok=True)
    _PQ.write_table(_PA.Table.from_pylist(rows), pq_path)


def test_simulate_trade_uses_next_open_and_conservative_tiebreak() -> None:
    start = date(2026, 1, 1)
    bars = [
        DailyBar(
            session=start + timedelta(days=i),
            open=100.0,
            high=102.0,
            low=98.0,
            close=100.0,
            volume=3_000_000,
        )
        for i in range(25)
    ]
    # Signal bar idx=24: close=100, low=98, atr20=4.0
    # Entry on idx=25 opens at 105.0; stop = max(98, 105 - 10) = 98 -> risk=7.0 -> target=119.0
    # Same bar idx=25 touches BOTH low=97 (stop) and high=120 (target) -> STOP must win!
    bars.append(
        DailyBar(
            session=start + timedelta(days=25),
            open=105.0,
            high=120.0,
            low=97.0,
            close=118.0,
            volume=4_000_000,
        )
    )
    series = prepare_symbol_series(bars)
    trade = simulate_trade(
        "TEST",
        series,
        24,
        regime_label="HEALTHY_RECOVERY_THRUST",
        cost_bps=25.0,
        target_r=2.0,
        max_hold=20,
    )
    assert trade is not None
    assert trade.entry_session == start + timedelta(days=25)
    assert trade.entry_price == 105.0
    assert trade.exit_reason == "STOP"
    assert trade.exit_price == 98.0
    assert trade.gross_r == -1.0
    assert trade.net_r < -1.0  # 25 bps transaction cost deducted


def test_simulate_trade_excludes_corrupt_splice_jump() -> None:
    start = date(2026, 1, 1)
    bars = [
        DailyBar(
            session=start + timedelta(days=i),
            open=100.0,
            high=102.0,
            low=98.0,
            close=100.0,
            volume=3_000_000,
        )
        for i in range(25)
    ]
    # Corrupt +50% split jump on entry day
    bars.append(
        DailyBar(
            session=start + timedelta(days=25),
            open=100.0,
            high=155.0,
            low=99.0,
            close=150.0,
            volume=3_000_000,
        )
    )
    series = prepare_symbol_series(bars)
    trade = simulate_trade(
        "SPLICE",
        series,
        24,
        regime_label="UNKNOWN",
        cost_bps=25.0,
        target_r=2.0,
        max_hold=20,
    )
    assert trade is None


def test_run_walkforward_evaluation_end_to_end_and_cli(tmp_path: Path) -> None:
    start = date(2026, 1, 1)
    rows: list[dict[str, object]] = []
    # Build 165 sessions for 3 symbols so 20D/60D RS + 120-bar minimum + OOS split trigger
    for i in range(165):
        d = start + timedelta(days=i)
        # LEAD breaks out strongly after consolidation around idx=130 and idx=150
        lead_close = 120.0 + i * 0.4
        lead_vol = 4_000_000
        if i == 130:
            lead_close = 185.0
            lead_vol = 8_000_000
        elif 131 <= i <= 145:
            lead_close = 190.0 + (i - 130) * 1.5
        rows.append(
            {
                "symbol": "LEAD",
                "session": d,
                "open": lead_close - 1.5,
                "high": lead_close + 0.5,
                "low": lead_close - 4.5,
                "close": lead_close,
                "volume": lead_vol,
            }
        )
        # FLAT lags relative strength
        rows.append(
            {
                "symbol": "FLAT",
                "session": d,
                "open": 200.0,
                "high": 202.0,
                "low": 198.0,
                "close": 200.0,
                "volume": 3_000_000,
            }
        )
        # MID grows slowly so LEAD has strictly positive RS20 & RS60 vs median
        mid_close = 100.0 + i * 0.1
        rows.append(
            {
                "symbol": "MID",
                "session": d,
                "open": mid_close - 0.5,
                "high": mid_close + 1.0,
                "low": mid_close - 1.0,
                "close": mid_close,
                "volume": 3_000_000,
            }
        )
    _write_parquet_bars(tmp_path, rows)

    report = run_walkforward_evaluation(
        tmp_path,
        split_date=start + timedelta(days=125),
    )
    assert report["schema"] == "swing-walkforward-evaluation@v1"
    assert report["symbols_evaluated"] == 3
    strategies = cast(dict[str, dict[str, object]], report["strategies"])
    assert set(strategies.keys()) == {
        "legacy_21d_bos",
        "leadership_20d_bo",
        "leadership_20d_bo_filtered",
    }
    overall_lead = cast(dict[str, object], strategies["leadership_20d_bo"]["overall"])
    assert cast(int, overall_lead["trades"]) >= 1
    assert "IN_SAMPLE" in format_walkforward_table(report)

    buf = StringIO()
    with redirect_stdout(buf):
        assert main(["--storage-root", str(tmp_path), "--output", "json"]) == 0
    parsed = json.loads(buf.getvalue())
    assert parsed["schema"] == "swing-walkforward-evaluation@v1"


def test_summarize_trades_empty_returns_zeroed_metrics() -> None:
    empty = summarize_trades(())
    assert empty["trades"] == 0
    assert empty["total_net_r"] == 0.0
    assert empty["win_rate_pct"] is None
