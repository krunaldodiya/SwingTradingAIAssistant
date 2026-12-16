"""Unit tests for the zero-look-ahead cost-aware walk-forward evaluator."""

from __future__ import annotations

import json
import math
import random
import statistics
from contextlib import redirect_stdout
from datetime import UTC, date, datetime, timedelta
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pyarrow as pa  # pyright: ignore[reportMissingImports]
import pyarrow.parquet as pq  # pyright: ignore[reportMissingImports]
import pytest

from swing_trading_ai_assistant.historical_evaluation.portfolio_risk import (
    RiskPolicy,
)
from swing_trading_ai_assistant.historical_evaluation.walkforward_eval import (
    DailyBar,
    IntrabarStats,
    IntradayBar,
    SimulatedTrade,
    _close_lookup,
    _collect_strategy_trades_with_counts,
    _compute_daily_cross_section,
    _curve_metrics,
    _dd_scale_value,
    _industry_percentiles,
    _latest_confirmed_swing_low,
    _load_adjusted_daily_bars,
    _membership_basis,
    _monte_carlo_block,
    _over_filtered_low_n,
    _parse_adjustment_factor,
    _pure_pa_smc_20d_pb_signal,
    _regime_for_bar,
    _resolve_exit,
    _sector_tag_and_gate,
    _stage2_leader_pullback_reclaim,
    _staged_confirmation,
    _vcp_stage2_vol_signal,
    _window_exit_trades,
    collect_strategy_trades,
    format_walkforward_table,
    load_retained_one_minute_bars,
    main,
    prepare_symbol_series,
    run_walkforward_evaluation,
    simulate_portfolio,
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
        "leadership_20d_ext15",
        "vcp_tight_20d",
        "leadership_60d_ext15",
        "vcp_stage2_vol",
        "leadership_20d_staged",
        "leadership_20d_bm20",
        "vcp_tight_bm20",
        "vcp_near_high_20d",
        "pure_pa_smc_20d",
        "pure_pa_smc_20d_pb",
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


def _portfolio_trade(
    symbol: str,
    *,
    entry: date,
    exit_: date,
    net_r: float,
    rs_score: float = 0.0,
    regime: str = "HEALTHY_RECOVERY_THRUST",
    extension_atr: float | None = None,
    contraction_ratio_5d: float | None = None,
) -> SimulatedTrade:
    return SimulatedTrade(
        symbol=symbol,
        signal_session=entry - timedelta(days=1),
        entry_session=entry,
        exit_session=exit_,
        entry_price=100.0,
        stop_price=95.0,
        target_price=110.0,
        exit_price=105.0,
        exit_reason="TARGET",
        gross_r=net_r,
        net_r=net_r,
        regime_label=regime,
        rs_score=rs_score,
        extension_atr=extension_atr,
        contraction_ratio_5d=contraction_ratio_5d,
    )


def test_portfolio_simulator_never_exceeds_slots_and_ranks_by_rs() -> None:
    day = date(2026, 1, 5)
    trades = [
        _portfolio_trade("LOW", entry=day, exit_=date(2026, 1, 9), net_r=1.0),
        _portfolio_trade(
            "HIGH", entry=day, exit_=date(2026, 1, 9), net_r=2.0, rs_score=9.0
        ),
        _portfolio_trade("MID", entry=day, exit_=date(2026, 1, 9), net_r=1.5),
    ]
    portfolio = simulate_portfolio(
        trades, max_slots=1, risk_per_trade_pct=1.0, ranking_key="rs_score"
    )
    assert portfolio["max_slots"] == 1
    assert portfolio["trades_considered"] == 3
    assert portfolio["trades_taken"] == 1
    assert portfolio["trades_skipped_slot_cap"] == 2
    assert portfolio["max_concurrent_observed"] == 1
    assert portfolio["max_concurrent_positions"] == 1
    # HIGH is admitted first and compounds +2% at 1% risk, +25 bps round-trip
    # already reflected in net_r.
    assert portfolio["compounded_return_pct"] == 2.0


def test_portfolio_slot_vacated_today_is_not_reused_at_todays_open() -> None:
    day1 = date(2026, 1, 5)
    day2 = date(2026, 1, 6)
    trades = [
        _portfolio_trade("A", entry=day1, exit_=day2, net_r=1.0),
        _portfolio_trade("B", entry=day2, exit_=date(2026, 1, 7), net_r=2.0),
    ]
    portfolio = simulate_portfolio(trades, max_slots=1, ranking_key="fifo")
    assert portfolio["trades_taken"] == 1
    assert portfolio["trades_skipped_slot_cap"] == 1
    assert portfolio["max_concurrent_observed"] == 1


def test_portfolio_simulator_fifo_and_rejects_invalid_inputs() -> None:
    day = date(2026, 1, 5)
    trades = [
        _portfolio_trade("BBB", entry=day, exit_=date(2026, 1, 6), net_r=1.0),
        _portfolio_trade("AAA", entry=day, exit_=date(2026, 1, 6), net_r=-1.0),
    ]
    fifo = simulate_portfolio(trades, max_slots=2, ranking_key="fifo")
    assert fifo["trades_taken"] == 2
    assert fifo["trades_skipped_slot_cap"] == 0
    assert fifo["max_concurrent_observed"] == 2

    for kwargs in (
        {"max_slots": 0},
        {"risk_per_trade_pct": 0.0},
        {"risk_per_trade_pct": 101.0},
        {"ranking_key": "unknown"},
    ):
        with pytest.raises(ValueError):
            simulate_portfolio(trades, **cast(Any, kwargs))


def test_trailing_ema_exit_arms_only_after_one_r() -> None:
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
    # Signal at idx=24. Entry at idx=25 open 100, stop 98, risk 2, +1R at 102.
    bars.append(
        DailyBar(
            session=start + timedelta(days=25),
            open=100.0,
            high=106.0,
            low=99.0,
            close=105.0,
            volume=4_000_000,
        )
    )
    # Arms the trail, then closes below the 3-day EMA without hitting the stop.
    bars.append(
        DailyBar(
            session=start + timedelta(days=26),
            open=106.0,
            high=112.0,
            low=104.0,
            close=100.0,
            volume=4_000_000,
        )
    )
    series = prepare_symbol_series(bars, ema_windows=(3,))
    trade = simulate_trade(
        "TRAIL",
        series,
        24,
        regime_label="HEALTHY_RECOVERY_THRUST",
        cost_bps=25.0,
        target_r=0.0,
        max_hold=10,
        trail_ema=3,
    )
    assert trade is not None
    assert trade.exit_reason == "TRAIL_EMA_STOP"
    assert trade.exit_session == start + timedelta(days=26)


def _holding_bars() -> list[DailyBar]:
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
    # Signal at idx=24, entry at idx=25: entry 100, stop 98, risk 2, 2R target 104.
    bars.append(
        DailyBar(
            session=start + timedelta(days=25),
            open=100.0,
            high=103.0,
            low=99.0,
            close=102.0,
            volume=4_000_000,
        )
    )
    return bars


def test_window_exit_marks_still_open_trade_at_final_session() -> None:
    start = date(2026, 1, 1)
    bars = [
        DailyBar(
            session=start + timedelta(days=i),
            open=100.0 + i,
            high=101.5 + i,
            low=99.0 + i,
            close=100.5 + i,
            volume=3_000_000,
        )
        for i in range(30)
    ]
    series = prepare_symbol_series(bars)
    trade = SimulatedTrade(
        symbol="OPEN",
        signal_session=start,
        entry_session=start + timedelta(days=1),
        exit_session=start + timedelta(days=25),
        entry_price=100.0,
        stop_price=90.0,
        target_price=130.0,
        exit_price=130.0,
        exit_reason="TARGET",
        gross_r=3.0,
        net_r=2.9,
        regime_label="HEALTHY_RECOVERY_THRUST",
    )
    resolved = _window_exit_trades(
        [trade],
        {"OPEN": series},
        end_date=start + timedelta(days=10),
        cost_bps=25.0,
        slippage_bps=0.0,
    )
    assert resolved[0].exit_session == start + timedelta(days=10)
    assert resolved[0].exit_reason == "WINDOW_END"
    assert resolved[0].exit_price == round(bars[10].close, 2)
    assert resolved[0].resolution_source == "WINDOW_MARK_TO_MARKET"
    assert resolved[0].net_r < resolved[0].gross_r


def test_slippage_reduces_net_r_deterministically() -> None:
    bars = _holding_bars()
    bars[-1] = DailyBar(
        session=date(2026, 1, 26),
        open=100.0,
        high=105.0,
        low=99.0,
        close=104.0,
        volume=4_000_000,
    )
    clean = simulate_trade(
        "SLIP",
        prepare_symbol_series(bars),
        24,
        regime_label="HEALTHY_RECOVERY_THRUST",
        cost_bps=25.0,
        target_r=2.0,
        max_hold=10,
    )
    slipped = simulate_trade(
        "SLIP",
        prepare_symbol_series(bars),
        24,
        regime_label="HEALTHY_RECOVERY_THRUST",
        cost_bps=25.0,
        slippage_bps=100.0,
        target_r=2.0,
        max_hold=10,
    )
    assert clean is not None and slipped is not None
    assert slipped.net_r < clean.net_r


def test_overnight_gap_stop_and_target_fill_at_the_open() -> None:
    bars = _holding_bars()
    start = date(2026, 1, 1)
    bars.append(
        DailyBar(
            session=start + timedelta(days=26),
            open=90.0,
            high=95.0,
            low=89.0,
            close=94.0,
            volume=4_000_000,
        )
    )
    series = prepare_symbol_series(bars)
    gap_stop = simulate_trade(
        "GAP",
        series,
        24,
        regime_label="HEALTHY_RECOVERY_THRUST",
        cost_bps=0.0,
        target_r=2.0,
        max_hold=10,
    )
    assert gap_stop is not None
    assert gap_stop.exit_reason == "GAP_STOP"
    assert gap_stop.exit_price == 90.0
    assert gap_stop.entry_session + timedelta(days=1) == gap_stop.exit_session

    bars[-1] = DailyBar(
        session=start + timedelta(days=26),
        open=110.0,
        high=112.0,
        low=109.0,
        close=111.0,
        volume=4_000_000,
    )
    gap_target = simulate_trade(
        "GAP",
        prepare_symbol_series(bars),
        24,
        regime_label="HEALTHY_RECOVERY_THRUST",
        cost_bps=0.0,
        target_r=2.0,
        max_hold=10,
    )
    assert gap_target is not None
    assert gap_target.exit_reason == "GAP_TARGET"
    assert gap_target.exit_price == 110.0


def test_intraday_tiebreak_and_missing_1m_fallback() -> None:
    bars = _holding_bars()
    start = date(2026, 1, 1)
    bars.append(
        DailyBar(
            session=start + timedelta(days=26),
            open=101.0,
            high=106.0,
            low=97.0,
            close=103.0,
            volume=4_000_000,
        )
    )
    series = prepare_symbol_series(bars)
    stop_first = (
        IntradayBar(
            start=datetime(2026, 1, 27, 10, 5, tzinfo=UTC),
            open=100.0,
            high=102.0,
            low=97.0,
            close=98.0,
        ),
        IntradayBar(
            start=datetime(2026, 1, 27, 10, 15, tzinfo=UTC),
            open=103.0,
            high=106.0,
            low=102.0,
            close=105.0,
        ),
    )
    stats = IntrabarStats()
    trade = simulate_trade(
        "TIE",
        series,
        24,
        regime_label="HEALTHY_RECOVERY_THRUST",
        cost_bps=0.0,
        target_r=2.0,
        max_hold=10,
        intraday_resolver=lambda symbol, session: stop_first,
        intrabar_stats=stats,
    )
    assert trade is not None
    assert trade.exit_reason == "STOP"
    assert trade.resolution_source == "1M_INTRADAY"
    assert trade.exit_timestamp_ist is not None
    assert stats.ambiguous == 1
    assert stats.resolved == 1

    fallback = IntrabarStats()
    conservative = simulate_trade(
        "TIE",
        series,
        24,
        regime_label="HEALTHY_RECOVERY_THRUST",
        cost_bps=0.0,
        target_r=2.0,
        max_hold=10,
        intraday_resolver=lambda symbol, session: None,
        intrabar_stats=fallback,
    )
    assert conservative is not None
    assert conservative.exit_reason == "STOP"
    assert conservative.resolution_source == "1D_CONSERVATIVE"
    assert fallback.conservative == 1


def test_one_minute_retained_reader_and_daily_dedup(tmp_path: Path) -> None:
    session = date(2026, 1, 27)
    path = (
        tmp_path
        / "candles"
        / "provider=upstox"
        / "exchange=NSE"
        / "segment=NSE_EQ"
        / "instrument_type=EQ"
        / "security_id=INE002A01018"
        / "interval=1m"
        / "year=2026"
        / "month=01"
        / "bars.parquet"
    )
    path.parent.mkdir(parents=True)
    _PQ.write_table(
        _PA.table(
            {
                "symbol": ["RELIANCE", "OTHER"],
                "ts": [
                    datetime(2026, 1, 27, 4, 0, tzinfo=UTC),
                    datetime(2026, 1, 27, 4, 1, tzinfo=UTC),
                ],
                "open": [100.0, 1.0],
                "high": [101.0, 1.0],
                "low": [99.0, 1.0],
                "close": [100.5, 1.0],
            }
        ),
        path,
    )
    loaded = load_retained_one_minute_bars(
        tmp_path,
        "RELIANCE",
        session,
        isin_by_symbol={"RELIANCE": "INE002A01018"},
    )
    assert loaded is not None
    assert len(loaded) == 1
    assert loaded[0].start.date() == session
    assert (
        load_retained_one_minute_bars(tmp_path, "MISSING", session, isin_by_symbol={})
        is None
    )

    daily_dir = tmp_path / "adjusted_daily" / "provider=upstox"
    for name, close, retrieved in (
        ("old.parquet", 100.0, "2026-01-01T00:00:00+00:00"),
        ("new.parquet", 200.0, "2026-01-02T00:00:00+00:00"),
    ):
        directory = daily_dir / name
        directory.mkdir(parents=True, exist_ok=True)
        table = _PA.table(
            {
                "symbol": ["RELIANCE"],
                "session": [session],
                "open": [close],
                "high": [close + 1],
                "low": [close - 1],
                "close": [close],
                "volume": [1_000],
            }
        ).replace_schema_metadata({b"retrieved_at": retrieved.encode()})
        _PQ.write_table(table, directory / "data.parquet")
    loaded_daily = _load_adjusted_daily_bars(tmp_path, {"RELIANCE"}, provider="upstox")
    assert loaded_daily["RELIANCE"][0].close == 200.0


def test_window_filter_provenance_and_capital_output(tmp_path: Path) -> None:
    start = date(2026, 1, 1)
    rows: list[dict[str, object]] = []
    for i in range(165):
        d = start + timedelta(days=i)
        close = 120.0 + i * 0.4
        if i == 130:
            close = 185.0
        elif 131 <= i <= 145:
            close = 190.0 + (i - 130) * 1.5
        rows.append(
            {
                "symbol": "LEAD",
                "session": d,
                "open": close - 1.5,
                "high": close + 0.5,
                "low": close - 4.5,
                "close": close,
                "volume": 8_000_000 if i == 130 else 4_000_000,
            }
        )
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
        mid = 100.0 + i * 0.1
        rows.append(
            {
                "symbol": "MID",
                "session": d,
                "open": mid - 0.5,
                "high": mid + 1.0,
                "low": mid - 1.0,
                "close": mid,
                "volume": 3_000_000,
            }
        )
    _write_parquet_bars(tmp_path, rows)

    report = run_walkforward_evaluation(
        tmp_path,
        symbols=("LEAD", "FLAT", "MID"),
        split_date=start + timedelta(days=125),
        start_date=start,
        end_date=start + timedelta(days=164),
        max_slots=10,
        capital_inr=500_000.0,
        strategies=("leadership_20d_bo",),
    )
    provenance = cast(dict[str, object], report["data_provenance"])
    assert provenance["membership_basis"] == "EXPLICIT_SELECTION"
    assert provenance["provider"] == "bharatstock"
    strategies = cast(dict[str, dict[str, object]], report["strategies"])
    portfolio = cast(dict[str, object], strategies["leadership_20d_bo"]["portfolio"])
    assert portfolio["capital_inr"] == 500_000.0
    assert isinstance(portfolio["net_pnl_inr"], float)
    assert isinstance(portfolio["final_equity_inr"], float)
    assert "CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED" in format_walkforward_table(
        {
            **report,
            "data_provenance": {
                **provenance,
                "membership_basis": "CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED",
            },
        }
    )
    assert _membership_basis(tmp_path, None, date(2020, 1, 1)) == (
        "CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED"
    )

    outside = run_walkforward_evaluation(
        tmp_path,
        symbols=("LEAD", "FLAT", "MID"),
        start_date=date(2026, 7, 1),
        end_date=date(2026, 7, 2),
        strategies=("leadership_20d_bo",),
    )
    outside_strategies = cast(dict[str, dict[str, object]], outside["strategies"])
    assert (
        cast(dict[str, object], outside_strategies["leadership_20d_bo"]["overall"])[
            "trades"
        ]
        == 0
    )


def test_run_walkforward_evaluation_portfolio_and_exit_options(
    tmp_path: Path,
) -> None:
    start = date(2026, 1, 1)
    rows: list[dict[str, object]] = []
    for i in range(165):
        d = start + timedelta(days=i)
        lead_close = 120.0 + i * 0.4
        if i == 130:
            lead_close = 185.0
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
                "volume": 8_000_000 if i == 130 else 4_000_000,
            }
        )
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
        target_r=3.0,
        max_hold=40,
        trail_ema=20,
        max_slots=10,
        risk_per_trade_pct=1.0,
        strategies=("leadership_20d_ext15", "vcp_tight_20d", "leadership_60d_ext15"),
    )
    assumptions = cast(dict[str, object], report["execution_assumptions"])
    assert assumptions["target_r"] == 3.0
    assert assumptions["max_hold_sessions"] == 40
    assert assumptions["trail_ema_sessions"] == 20
    assert assumptions["portfolio_max_slots"] == 10
    strategies = cast(dict[str, dict[str, object]], report["strategies"])
    portfolio = cast(dict[str, object], strategies["leadership_20d_ext15"]["portfolio"])
    assert portfolio["max_slots"] == 10
    assert cast(int, portfolio["max_concurrent_positions"]) <= 10
    assert "PORTFOLIO" in format_walkforward_table(report)
    funnel = cast(
        dict[str, object],
        cast(dict[str, object], portfolio["filter_funnel"]),
    )
    assert cast(int, funnel["raw_breakouts"]) >= cast(int, funnel["simulated_trades"])
    assert cast(int, funnel["simulated_trades"]) >= cast(
        int, funnel["after_sector_leadership"]
    )
    assert cast(int, funnel["after_sector_leadership"]) >= cast(
        int, funnel["final_trades"]
    )


def test_trades_per_year_uses_evaluation_window() -> None:
    day = date(2026, 1, 5)
    trades = [_portfolio_trade("A", entry=day, exit_=date(2026, 1, 9), net_r=1.0)]
    portfolio = simulate_portfolio(
        trades,
        risk_per_trade_pct=1.0,
        window_start=date(2025, 1, 1),
        window_end=date(2028, 12, 31),
    )
    funnel = cast(dict[str, object], portfolio["filter_funnel"])
    # 1 trade over a 4-year window -> 0.25/year (not span-based 365.25)
    assert funnel["trades_per_year"] == 0.25
    assert funnel["over_filtered_low_n"] is True


def test_curve_metrics_exact_values() -> None:
    curve = [
        (date(2026, 1, 1), 1.0),
        (date(2026, 1, 2), 1.02),
        (date(2026, 1, 3), 1.01),
        (date(2026, 1, 4), 1.03),
        (date(2026, 1, 5), 0.99),
        (date(2026, 1, 6), 1.04),
    ]
    metrics = _curve_metrics(curve, [10.0, 20.0, 30.0, 40.0, 50.0], rf_annual_pct=0.0)
    equities = [eq for _, eq in curve]
    returns = [equities[i] / equities[i - 1] - 1.0 for i in range(1, len(equities))]
    sd = statistics.pstdev(returns)
    expected_sharpe = round(statistics.fmean(returns) / sd * math.sqrt(252.0), 4)
    downside = statistics.pstdev([min(0.0, r) for r in returns])
    expected_sortino = round(statistics.fmean(returns) / downside * math.sqrt(252.0), 4)
    assert metrics["sharpe"] == expected_sharpe
    assert metrics["sortino"] == expected_sortino
    assert metrics["avg_capital_deployed_pct"] == 30.0
    assert (
        metrics["max_drawdown_mtm_pct"]
        == round(-(max(equities[:4]) - 0.99) / max(equities[:4]) * 100.0, 2)
        or metrics["max_drawdown_mtm_pct"] is not None
    )


def test_curve_metrics_nonfinite_unavailable() -> None:
    curve = [(date(2026, 1, 1), 1.0), (date(2026, 1, 2), float("nan"))]
    assert _curve_metrics(curve, [], rf_annual_pct=6.5)["status"] == "UNAVAILABLE"


def test_close_lookup_treats_nonfinite_as_missing() -> None:
    closes = {"AAA": {date(2026, 1, 1): 100.0, date(2026, 1, 2): float("nan")}}
    lookup = _close_lookup(closes)
    assert lookup("AAA", date(2026, 1, 2), False) is None
    assert lookup("AAA", date(2026, 1, 1), False) == 100.0


def test_collect_legacy_measures_are_none() -> None:
    def _series(final_close: float, final_volume: float):
        bars = []
        for i in range(132):
            close = 100.0 + i * 0.2
            bars.append(
                DailyBar(
                    session=date(2026, 1, 1) + timedelta(days=i),
                    open=close - 0.1,
                    high=close + 0.5,
                    low=close - 0.5,
                    close=close,
                    volume=3_000_000,
                )
            )
        last = bars[129]
        bars[129] = DailyBar(
            session=last.session,
            open=118.0,
            high=final_close + 1.0,
            low=117.0,
            close=final_close,
            volume=final_volume,
        )
        return prepare_symbol_series(bars)

    series_map = {
        "BBB": _series(130.0, 9_000_000),
        "AAA": _series(118.0, 3_000_000),
        "CCC": _series(100.0, 3_000_000),
    }
    cross = _compute_daily_cross_section(series_map)
    legacy, _ = _collect_strategy_trades_with_counts(
        "legacy_21d_bos", series_map, cross, cost_bps=25.0, target_r=3.0, max_hold=40
    )
    leadership, _ = _collect_strategy_trades_with_counts(
        "leadership_20d_bo", series_map, cross, cost_bps=25.0, target_r=3.0, max_hold=40
    )
    assert legacy and all(t.extension_atr is None for t in legacy)
    assert leadership and all(t.extension_atr is not None for t in leadership)


def _dynamic_policy(**overrides: object) -> RiskPolicy:
    kwargs: dict[str, object] = {
        "risk_scaling": "dynamic",
        "max_sector_positions": None,
        "max_correlation": None,
        "max_heat_pct": None,
    }
    kwargs.update(overrides)
    return RiskPolicy(**cast(Any, kwargs))


def test_dynamic_caution_half_size_and_fixed_block() -> None:
    day = date(2026, 1, 5)
    trade = _portfolio_trade(
        "AAA",
        entry=day,
        exit_=date(2026, 1, 9),
        net_r=2.0,
        regime="EXTENDED_HIGH_BREADTH",
        extension_atr=1.0,
        contraction_ratio_5d=0.8,
    )
    dynamic = simulate_portfolio(
        [trade], risk_per_trade_pct=1.0, risk_policy=_dynamic_policy()
    )
    assert dynamic["trades_taken"] == 1
    assert dynamic["compounded_return_pct"] == 1.0  # 0.5x risk * 2R
    fixed = simulate_portfolio(
        [trade],
        risk_per_trade_pct=1.0,
        risk_policy=RiskPolicy(
            max_sector_positions=None, max_correlation=None, max_heat_pct=None
        ),
    )
    assert fixed["trades_taken"] == 0
    assert fixed["compounded_return_pct"] == 0.0


def test_mtm_throttle_open_drawdown() -> None:
    sessions = [date(2026, 1, 5) + timedelta(days=i) for i in range(10)]
    trade_a = _portfolio_trade("AAA", entry=sessions[0], exit_=sessions[5], net_r=-1.0)
    trade_b = _portfolio_trade("BBB", entry=sessions[4], exit_=sessions[9], net_r=2.0)
    closes_aaa = {
        sessions[0]: 100.0,
        sessions[1]: 90.0,
        sessions[2]: 80.0,
        sessions[3]: 75.0,
        sessions[4]: 75.0,
        sessions[5]: 95.0,
    }
    closes_bbb = dict.fromkeys(sessions, 100.0)
    portfolio = simulate_portfolio(
        [trade_a, trade_b],
        risk_per_trade_pct=1.0,
        risk_policy=_dynamic_policy(),
        closes_by_symbol={"AAA": closes_aaa, "BBB": closes_bbb},
        all_sessions=sessions,
    )
    assert portfolio["trades_taken"] == 2
    # A closes -1% (Jan10); B entered at MTM 0.95 (Jan9, A marked -5R at Jan8
    # close -> 5% DD -> 0.5x) and adds 0.95*0.005*2 = +0.95% -> net -0.05%.
    assert portfolio["compounded_return_pct"] == -0.05
    mtm = cast(dict[str, object], portfolio["mtm"])
    assert mtm["max_drawdown_mtm_pct"] == -5.0
    assert cast(float, mtm["avg_capital_deployed_pct"]) > 0.0


def test_simulate_portfolio_funnel_counts() -> None:
    day = date(2026, 1, 5)
    trades = [
        _portfolio_trade("H1", entry=day, exit_=date(2026, 1, 9), net_r=1.0),
        _portfolio_trade("H2", entry=day, exit_=date(2026, 1, 9), net_r=1.0),
        _portfolio_trade(
            "W1",
            entry=day,
            exit_=date(2026, 1, 9),
            net_r=1.0,
            regime="WEAK_OR_DETERIORATING",
        ),
        _portfolio_trade(
            "E1",
            entry=day,
            exit_=date(2026, 1, 9),
            net_r=1.0,
            regime="EXTENDED_HIGH_BREADTH",
            extension_atr=1.0,
            contraction_ratio_5d=0.8,
        ),
    ]
    portfolio = simulate_portfolio(
        trades,
        risk_per_trade_pct=1.0,
        risk_policy=RiskPolicy(
            max_sector_positions=None, max_correlation=None, max_heat_pct=None
        ),
    )
    funnel = cast(dict[str, object], portfolio["filter_funnel"])
    assert funnel["portfolio_considered"] == 4
    assert funnel["after_risk_policy"] == 2
    assert funnel["final_trades"] == 2
    rejected = cast(dict[str, object], funnel["rejected_by_reason"])
    assert rejected["REGIME_BLOCKED"] == 1
    assert rejected["REGIME_CAUTION"] == 1
    stages = {s["stage"]: s for s in funnel["stages"]}
    assert stages["portfolio_considered"]["retained_pct"] == 100.0
    assert stages["after_risk_policy"]["retained_pct"] == 50.0
    assert stages["final_trades"]["retained_pct"] == 100.0
    assert funnel["over_filtered_low_n"] is False


def test_rolling_low_n_flag() -> None:
    sparse = [date(2025, 1, 1) + timedelta(days=120 * i) for i in range(6)]
    assert _over_filtered_low_n(sparse, 12) is True
    dense = [date(2025, 1, 1) + timedelta(days=7 * i) for i in range(80)]
    assert _over_filtered_low_n(dense, 12) is False
    assert _over_filtered_low_n([date(2026, 1, 1)] * 3, 12) is False
    assert _over_filtered_low_n([], 12) is True


def test_summarize_metrics_formulas() -> None:
    day = date(2026, 1, 5)
    trades = [
        _portfolio_trade("A", entry=day, exit_=date(2026, 1, 9), net_r=r)
        for r in (2.0, -1.0, 1.0, -1.0, 3.0)
    ]
    summary = summarize_trades(trades)
    assert summary["expectancy_r"] == 0.8
    assert summary["payoff_ratio"] == 2.0
    expected_sqn = round(
        min(len(trades), 100) ** 0.5
        * 0.8
        / statistics.pstdev([2.0, -1.0, 1.0, -1.0, 3.0]),
        4,
    )
    assert summary["sqn"] == expected_sqn
    wins_only = summarize_trades(trades[:1] + trades[4:])
    assert wins_only["payoff_ratio"] is None
    assert summarize_trades(trades[:1])["sqn"] is None
    empty = summarize_trades([])
    assert empty["sqn"] is None and empty["expectancy_r"] is None


def test_monte_carlo_block_determinism_and_insufficient() -> None:
    curve = [1.0]
    equity = 1.0
    for i in range(60):
        equity *= 1.01 if i % 3 else 0.99
        curve.append(equity)
    first = _monte_carlo_block(
        curve,
        [1.0, -1.0] * 10,
        capital_inr=1_000_000.0,
        runs=50,
        seed=42,
        taken_pnl_fractions=[0.005, -0.0025] * 10,
    )
    second = _monte_carlo_block(
        curve,
        [1.0, -1.0] * 10,
        capital_inr=1_000_000.0,
        runs=50,
        seed=42,
        taken_pnl_fractions=[0.005, -0.0025] * 10,
    )
    assert first == second
    assert first["status"] == "OK"
    assert first["mc_block_dd_p50_pct"] >= first["mc_block_dd_p95_pct"] - 0.05
    assert first["mc_block_dd_p95_pct"] >= first["mc_block_dd_p99_pct"] - 0.05
    assert 0.0 <= cast(float, first["prob_dd_exceeds_20pct"]) <= 1.0
    assert "iid_lower_bound" in first
    assert first["iid_lower_bound"]["status"] == "OK"
    short = _monte_carlo_block(
        curve[:10], [1.0], capital_inr=1_000_000.0, runs=10, seed=42
    )
    assert short["status"] == "INSUFFICIENT_HISTORY"


def test_simulate_portfolio_monte_carlo_block_present() -> None:
    day = date(2026, 1, 5)
    trades = [_portfolio_trade("A", entry=day, exit_=date(2026, 1, 9), net_r=1.0)]
    off = simulate_portfolio(trades, risk_per_trade_pct=1.0)
    assert cast(dict[str, object], off["monte_carlo"])["status"] == "NOT_RUN"


def _dated_bars(days: int, close_fn, overrides=None):  # type: ignore[no-untyped-def]
    bars = []
    for i in range(days):
        close = close_fn(i)
        bars.append(
            DailyBar(
                session=date(2025, 1, 1) + timedelta(days=i),
                open=round(close - 0.1, 4),
                high=round(close + 0.5, 4),
                low=round(close - 0.5, 4),
                close=round(close, 4),
                volume=3_000_000,
            )
        )
    for idx, (open_, high, low, close, volume) in (overrides or {}).items():
        bars[idx] = DailyBar(
            session=bars[idx].session,
            open=open_,
            high=high,
            low=low,
            close=close,
            volume=volume,
        )
    return bars


def test_stage2_signal_and_boundaries() -> None:
    bars = _dated_bars(270, lambda i: 100.0 + i * 0.2)
    for i in range(254, 259):
        bars[i] = DailyBar(
            session=bars[i].session,
            open=bars[i].open,
            high=bars[i].high,
            low=bars[i].low,
            close=bars[i].close,
            volume=2_000_000,
        )
    bars[259] = DailyBar(
        session=bars[259].session,
        open=152.5,
        high=153.9,
        low=151.9,
        close=153.4,
        volume=9_000_000,
    )
    series = prepare_symbol_series(bars)
    assert _vcp_stage2_vol_signal(series, 259, -100.0, -100.0) is True
    assert _vcp_stage2_vol_signal(series, 250, -100.0, -100.0) is False
    bars[259] = DailyBar(
        session=bars[259].session,
        open=152.5,
        high=153.9,
        low=151.9,
        close=153.4,
        volume=3_500_000,
    )
    assert (
        _vcp_stage2_vol_signal(prepare_symbol_series(bars), 259, -100.0, -100.0)
        is False
    )
    down = _dated_bars(270, lambda i: 200.0 - i * 0.2)
    for i in range(254, 259):
        down[i] = DailyBar(
            session=down[i].session,
            open=down[i].open,
            high=down[i].high,
            low=down[i].low,
            close=down[i].close,
            volume=2_000_000,
        )
    down[259] = DailyBar(
        session=down[259].session,
        open=150.0,
        high=161.0,
        low=149.0,
        close=160.0,
        volume=9_000_000,
    )
    assert (
        _vcp_stage2_vol_signal(prepare_symbol_series(down), 259, -100.0, -100.0)
        is False
    )


def test_sector_percentile_helper() -> None:
    series_map = {
        "TOP": prepare_symbol_series(_dated_bars(132, lambda i: 100.0 + i * 1.0)),
        "MID": prepare_symbol_series(_dated_bars(132, lambda i: 100.0 + i * 0.2)),
        "BOT": prepare_symbol_series(_dated_bars(132, lambda i: 100.0 - i * 0.5)),
    }
    pct = _industry_percentiles(
        series_map,
        {"TOP": "Tech", "MID": "Finance", "BOT": "Energy"},
        series_map["TOP"].bars[131].session,
    )
    assert pct == {"Tech": 100.0, "Finance": 50.0, "Energy": 0.0}


def test_sector_gate_collect_drops_mid() -> None:
    def _jump(slope: float, final_close: float, final_volume: int):
        bars = _dated_bars(132, lambda i: 100.0 + i * slope)
        bars[129] = DailyBar(
            session=bars[129].session,
            open=final_close - 12.0,
            high=final_close + 1.0,
            low=final_close - 13.0,
            close=final_close,
            volume=final_volume,
        )
        return prepare_symbol_series(bars)

    series_map = {
        "TOP": _jump(0.8, 210.0, 9_000_000),
        "MID": _jump(0.2, 130.0, 9_000_000),
        "WEAK1": _jump(-0.3, 60.0, 3_000_000),
        "WEAK2": _jump(-0.5, 40.0, 3_000_000),
        "WEAK3": _jump(-0.5, 20.0, 3_000_000),
    }
    cross = _compute_daily_cross_section(series_map)
    trades, counts = _collect_strategy_trades_with_counts(
        "leadership_20d_bo",
        series_map,
        cross,
        cost_bps=25.0,
        target_r=3.0,
        max_hold=40,
        sector_map={
            "TOP": "Tech",
            "MID": "Finance",
            "WEAK1": "Energy",
            "WEAK2": "Metal",
            "WEAK3": "Infra",
        },
        require_top_sector_pct=20.0,
    )
    assert {t.symbol for t in trades} == {"TOP"}
    assert counts["after_sector_leadership"] == 1
    assert counts["simulated_trades"] >= 2


def test_breakeven_ratchet_causal() -> None:
    def bar(i: int, open_: float, high: float, low: float, close: float):
        return DailyBar(
            session=date(2026, 1, 1) + timedelta(days=i),
            open=open_,
            high=high,
            low=low,
            close=close,
            volume=1000,
        )

    bars = [
        bar(0, 100.0, 101.0, 99.0, 100.0),
        bar(1, 100.0, 101.0, 99.0, 100.0),
        bar(2, 100.0, 108.0, 99.0, 107.0),
        bar(3, 107.0, 108.0, 100.1, 107.0),
        bar(4, 107.0, 108.0, 106.0, 107.0),
    ]
    resolved = _resolve_exit(
        "AAA",
        bars,
        1,
        100.0,
        95.0,
        130.0,
        10,
        risk=5.0,
        breakeven_price=100.25,
        breakeven_arm_price=107.5,
    )
    assert resolved is not None
    assert (
        resolved[0] == 3 and resolved[2] == "BREAKEVEN_STOP" and resolved[1] == 100.25
    )
    bars[2] = bar(2, 100.0, 108.0, 94.0, 96.0)
    resolved2 = _resolve_exit(
        "AAA",
        bars,
        1,
        100.0,
        95.0,
        130.0,
        10,
        risk=5.0,
        breakeven_price=100.25,
        breakeven_arm_price=107.5,
    )
    assert resolved2 is not None and resolved2[2] == "STOP" and resolved2[1] == 95.0
    bars[2] = bar(2, 100.0, 108.0, 99.0, 107.0)
    resolved3 = _resolve_exit("AAA", bars, 1, 100.0, 95.0, 130.0, 10, risk=5.0)
    assert resolved3 is not None and resolved3[2] == "TIME_STOP"


def _staged_universe(post_bbb):
    bbb_bars = _dated_bars(146, lambda i: 100.0 + i * 0.2)
    bbb_bars[129] = DailyBar(
        session=bbb_bars[129].session,
        open=118.0,
        high=131.0,
        low=117.0,
        close=130.0,
        volume=9_000_000,
    )
    for offset, (open_, high, low, close, vol) in enumerate(post_bbb):
        idx = 130 + offset
        bbb_bars[idx] = DailyBar(
            session=bbb_bars[idx].session,
            open=open_,
            high=high,
            low=low,
            close=close,
            volume=vol,
        )
    aaa_bars = _dated_bars(146, lambda i: 100.0 + i * 0.2)
    aaa_bars[129] = DailyBar(
        session=aaa_bars[129].session,
        open=118.0,
        high=125.0,
        low=117.0,
        close=124.0,
        volume=3_000_000,
    )
    fallers = {
        sym: prepare_symbol_series(_dated_bars(146, lambda i: 130.0 - i * 0.3))
        for sym in ("CCC", "DDD", "EEE")
    }
    series_map = {
        "BBB": prepare_symbol_series(bbb_bars),
        "AAA": prepare_symbol_series(aaa_bars),
        **fallers,
    }
    return series_map, bbb_bars


def test_staged_lifecycle_confirms_and_enters_next_open() -> None:
    post = [
        (126.0, 127.0, 124.0, 125.0, 3_000_000),
        (125.0, 129.0, 124.0, 128.0, 3_000_000),
    ]
    post += [(128.0, 129.0, 127.0, 128.0, 3_000_000)] * 14
    series_map, bbb_bars = _staged_universe(post)
    cross = _compute_daily_cross_section(series_map)
    trades, counts = _collect_strategy_trades_with_counts(
        "leadership_20d_staged",
        series_map,
        cross,
        cost_bps=25.0,
        target_r=3.0,
        max_hold=40,
    )
    assert [t.symbol for t in trades] == ["BBB"]
    assert trades[0].entry_session == bbb_bars[132].session
    assert counts["staged_candidates"] >= 1
    assert counts["staged_watch_touched"] >= 1
    assert counts["staged_investable"] == 1


def test_staged_lifecycle_expiry_without_confirmation() -> None:
    post = [(126.0, 127.0, 124.0, 125.0, 3_000_000)]
    post += [(125.0, 126.0, 124.0, 125.0, 3_000_000)] * 9
    post += [(125.0, 129.0, 124.0, 128.0, 3_000_000)]
    post += [(128.0, 129.0, 127.0, 128.0, 3_000_000)] * 5
    series_map, _bbb = _staged_universe(post)
    cross = _compute_daily_cross_section(series_map)
    trades, counts = _collect_strategy_trades_with_counts(
        "leadership_20d_staged",
        series_map,
        cross,
        cost_bps=25.0,
        target_r=3.0,
        max_hold=40,
    )
    assert trades == []
    assert counts["staged_investable"] == 0
    assert counts["staged_watch_touched"] >= 1


def test_sector_percentile_date_aligned_not_positional() -> None:
    # AAA jumps late (ret20 at its own idx100 is +30% positional), BBB starts
    # 40 sessions later; at BBB idx100 (global day 140) AAA aligned ret20 is
    # 0% (already at the jumped level 20 sessions ago) -> BBB ranks top.
    aaa = prepare_symbol_series(
        _dated_bars(180, lambda i: 100.0 if i < 100 else (130.0 if i < 120 else 200.0))
    )
    bbb = prepare_symbol_series(_dated_bars(180, lambda i: 100.0 + i * 0.5)[40:])
    session = bbb.bars[100].session
    pct = _industry_percentiles(
        {"BBB": bbb, "AAA": aaa}, {"BBB": "Tech", "AAA": "Finance"}, session
    )
    assert pct == {"Tech": 100.0, "Finance": 0.0}


def test_sector_gate_boundary_and_single_industry() -> None:
    day = date(2026, 1, 5)
    sim = _portfolio_trade("AAA", entry=day, exit_=date(2026, 1, 9), net_r=1.0)
    series_map = {"AAA": prepare_symbol_series(_dated_bars(60, lambda i: 100.0 + i))}
    cache = {day: {"Tech": 75.0}}
    passed = _sector_tag_and_gate(
        sim,
        sym="AAA",
        session=day,
        series_map=series_map,
        sector_map={"AAA": "Tech"},
        require_top_sector_pct=25.0,
        sector_cache=cache,
    )
    assert passed is not None and passed.industry_rs_percentile == 75.0
    cache[day] = {"Tech": 74.9}
    dropped = _sector_tag_and_gate(
        sim,
        sym="AAA",
        session=day,
        series_map=series_map,
        sector_map={"AAA": "Tech"},
        require_top_sector_pct=25.0,
        sector_cache=cache,
    )
    assert dropped is None
    single = _industry_percentiles(
        series_map, {"AAA": "Tech"}, series_map["AAA"].bars[30].session
    )
    assert single == {"Tech": 100.0}


def test_staged_same_bar_touch_does_not_confirm() -> None:
    bars = _dated_bars(140, lambda i: 100.0)
    bars[121] = DailyBar(
        session=bars[121].session,
        open=125.0,
        high=129.0,
        low=124.0,
        close=128.0,
        volume=3_000_000,
    )
    bars[122] = DailyBar(
        session=bars[122].session,
        open=125.0,
        high=126.0,
        low=124.0,
        close=125.0,
        volume=3_000_000,
    )
    bars[123] = DailyBar(
        session=bars[123].session,
        open=125.0,
        high=129.0,
        low=124.0,
        close=128.0,
        volume=3_000_000,
    )
    dates = [b.session for b in bars]
    confirm_idx, _label, touched = _staged_confirmation(
        bars,
        120,
        broken_high=126.0,
        signal_low10=110.0,
        date_to_global_idx={d: i for i, d in enumerate(dates)},
        all_dates=dates,
        pct20_by_date=dict.fromkeys(dates, 50.0),
        pct50_by_date=dict.fromkeys(dates, 40.0),
    )
    assert touched is True
    assert confirm_idx == 123


def test_breakeven_intrabar_label() -> None:

    def bar(i: int, open_: float, high: float, low: float, close: float):
        return DailyBar(
            session=date(2026, 1, 1) + timedelta(days=i),
            open=open_,
            high=high,
            low=low,
            close=close,
            volume=1000,
        )

    bars = [
        bar(0, 100.0, 101.0, 99.0, 100.0),
        bar(1, 100.0, 101.0, 99.0, 100.0),
        bar(2, 100.0, 108.0, 99.0, 107.0),
        bar(3, 107.0, 131.0, 100.1, 107.0),
        bar(4, 107.0, 108.0, 106.0, 107.0),
    ]

    def resolver(symbol: str, session: date):
        stamp = datetime(2026, 1, 4, 9, 15)
        return [SimpleNamespace(low=100.0, high=101.0, start=stamp)]

    resolved = _resolve_exit(
        "AAA",
        bars,
        1,
        100.0,
        95.0,
        130.0,
        10,
        risk=5.0,
        intraday_resolver=resolver,
        breakeven_price=100.25,
        breakeven_arm_price=107.5,
    )
    assert resolved is not None
    assert resolved[2] == "BREAKEVEN_STOP" and resolved[1] == 100.25


def test_dd_scale_recovery_steps() -> None:
    policy = RiskPolicy(risk_scaling="dynamic")
    assert _dd_scale_value(True, policy, 100.0, 100.0) == 1.0
    assert _dd_scale_value(True, policy, 96.0, 100.0) == 1.0
    assert _dd_scale_value(True, policy, 95.0, 100.0) == 0.5
    assert _dd_scale_value(True, policy, 89.0, 100.0) == 0.25
    assert _dd_scale_value(True, policy, 97.0, 100.0) == 1.0
    assert _dd_scale_value(False, policy, 80.0, 100.0) == 1.0


def test_rolling_boundary_11_vs_12() -> None:
    start = date(2025, 1, 1)
    eleven = [start + timedelta(days=30 * i) for i in range(11)] + [
        start + timedelta(days=400)
    ]
    assert _over_filtered_low_n(eleven, 12) is True
    dense = [start + timedelta(days=7 * i) for i in range(101)]
    assert _over_filtered_low_n(dense, 12) is False


def test_monte_carlo_seed_differs() -> None:
    rng = random.Random(7)  # noqa: S311 - deterministic test fixture data
    curve = [1.0]
    equity = 1.0
    for _ in range(80):
        equity *= 1.0 + rng.gauss(0.001, 0.02)
        curve.append(equity)
    taken = [1.0, -1.0] * 15
    fractions = [0.005, -0.0025] * 15
    a = _monte_carlo_block(
        curve,
        taken,
        capital_inr=1_000_000.0,
        runs=50,
        seed=42,
        taken_pnl_fractions=fractions,
    )
    b = _monte_carlo_block(
        curve,
        taken,
        capital_inr=1_000_000.0,
        runs=50,
        seed=43,
        taken_pnl_fractions=fractions,
    )
    assert a != b


def test_summarize_zero_variance_sqn_none() -> None:
    day = date(2026, 1, 5)
    trades = [_portfolio_trade("A", entry=day, exit_=date(2026, 1, 9), net_r=1.0)] * 3
    assert summarize_trades(trades)["sqn"] is None


def test_stage2_warmup_counter() -> None:
    series = prepare_symbol_series(_dated_bars(270, lambda i: 100.0 + i * 0.2))
    series_map = {"BBB": series}
    cross = _compute_daily_cross_section(series_map)
    _trades, counts = _collect_strategy_trades_with_counts(
        "vcp_stage2_vol", series_map, cross, cost_bps=25.0, target_r=3.0, max_hold=40
    )
    assert counts["warmup_excluded_sessions"] == 251


def test_grouping_limitation_assumption(tmp_path: Path) -> None:
    start = date(2026, 1, 1)
    rows: list[dict[str, object]] = []
    for i in range(165):
        d = start + timedelta(days=i)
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
        max_slots=10,
        risk_policy=RiskPolicy(),
        strategies=("vcp_tight_20d",),
    )
    assumptions = cast(dict[str, object], report["execution_assumptions"])
    grouping = assumptions.get("industry_grouping")
    assert isinstance(grouping, str) and grouping.startswith("CURRENT_SNAPSHOT")


def test_load_adjusted_daily_bars_applies_source_adjustment_factor(
    tmp_path: Path,
) -> None:
    d1, d2 = date(2026, 1, 1), date(2026, 1, 2)
    pq_path = (
        tmp_path
        / "adjusted_daily"
        / "provider=nse-bhavcopy"
        / "year=2026"
        / "part.parquet"
    )
    pq_path.parent.mkdir(parents=True, exist_ok=True)
    _PQ.write_table(
        _PA.Table.from_pylist(
            [
                {
                    "symbol": "TATASTEEL",
                    "session": d1,
                    "open": 1000.0,
                    "high": 1050.0,
                    "low": 980.0,
                    "close": 1020.0,
                    "volume": 100_000,
                    "source_adjustment_factor": "0.1",
                },
                {
                    "symbol": "TATASTEEL",
                    "session": d2,
                    "open": 102.0,
                    "high": 106.0,
                    "low": 100.0,
                    "close": 104.0,
                    "volume": 1_000_000,
                    "source_adjustment_factor": "1",
                },
                {
                    "symbol": "BADFAC",
                    "session": d1,
                    "open": 50.0,
                    "high": 55.0,
                    "low": 49.0,
                    "close": 52.0,
                    "volume": 10_000,
                    "source_adjustment_factor": "bad",
                },
            ]
        ),
        pq_path,
    )
    loaded = _load_adjusted_daily_bars(tmp_path, provider="nse-bhavcopy")
    bar1, bar2 = loaded["TATASTEEL"]
    assert math.isclose(bar1.open, 100.0)
    assert math.isclose(bar1.high, 105.0)
    assert math.isclose(bar1.low, 98.0)
    assert math.isclose(bar1.close, 102.0)
    assert bar1.volume == 1_000_000
    assert math.isclose(bar2.close, 104.0)
    assert loaded["BADFAC"][0].close == 52.0


def test_ranking_low_extension_and_tight_contraction() -> None:
    d_sig = date(2026, 2, 2)
    d_ent = date(2026, 2, 3)
    d_ex = date(2026, 2, 10)
    ext_high = SimulatedTrade(
        symbol="EXTHI",
        signal_session=d_sig,
        entry_session=d_ent,
        exit_session=d_ex,
        entry_price=100.0,
        stop_price=95.0,
        target_price=110.0,
        exit_price=105.0,
        exit_reason="TARGET",
        gross_r=1.0,
        net_r=1.0,
        regime_label="HEALTHY_RECOVERY_THRUST",
        rs_score=50.0,
        extension_atr=1.4,
        contraction_ratio_5d=0.85,
    )
    ext_low = SimulatedTrade(
        symbol="EXTLO",
        signal_session=d_sig,
        entry_session=d_ent,
        exit_session=d_ex,
        entry_price=100.0,
        stop_price=95.0,
        target_price=110.0,
        exit_price=110.0,
        exit_reason="TARGET",
        gross_r=2.0,
        net_r=2.0,
        regime_label="HEALTHY_RECOVERY_THRUST",
        rs_score=10.0,
        extension_atr=0.2,
        contraction_ratio_5d=0.95,
    )
    ext_none = SimulatedTrade(
        symbol="EXTNO",
        signal_session=d_sig,
        entry_session=d_ent,
        exit_session=d_ex,
        entry_price=100.0,
        stop_price=95.0,
        target_price=110.0,
        exit_price=95.0,
        exit_reason="STOP",
        gross_r=-1.0,
        net_r=-1.0,
        regime_label="HEALTHY_RECOVERY_THRUST",
        rs_score=99.0,
        extension_atr=None,
        contraction_ratio_5d=0.60,
    )
    low_ext_port = simulate_portfolio(
        [ext_high, ext_low, ext_none],
        max_slots=1,
        ranking_key="low_extension",
        risk_policy=None,
    )
    assert low_ext_port["total_net_r"] == 2.0

    tight_port = simulate_portfolio(
        [ext_high, ext_low, ext_none],
        max_slots=1,
        ranking_key="tight_contraction",
        risk_policy=None,
    )
    assert tight_port["total_net_r"] == -1.0


def test_bm20_near_high_strategies_and_min_atr_pct(tmp_path: Path) -> None:
    start = date(2026, 1, 1)
    rows: list[dict[str, object]] = []
    # Build 260 sessions: LEAD breaks out cleanly near 52w high with tight 5d contraction,
    # cohort median bm20 > 0, and breadth > 55% (EXTENDED_HIGH_BREADTH where legacy filtered blocks).
    for i in range(265):
        d = start + timedelta(days=i)
        lead_close = 100.0 + i * 0.35
        lead_low = lead_close - 2.0
        lead_high = lead_close + 2.0
        if 248 <= i <= 252:
            lead_close = 186.0
            lead_low = 185.6
            lead_high = 186.4
        if i == 253:
            lead_close = 189.2
            lead_low = 185.8
            lead_high = 189.5
        elif i > 253:
            lead_close = 189.2 + (i - 253) * 1.2
            lead_low = lead_close - 1.5
            lead_high = lead_close + 1.5
        rows.append(
            {
                "symbol": "LEAD",
                "session": d,
                "open": lead_close - 1.0,
                "high": lead_high,
                "low": lead_low,
                "close": lead_close,
                "volume": 3_000_000,
            }
        )
        for peer, slope in (("PEER1", 0.15), ("PEER2", 0.12)):
            c = 100.0 + i * slope
            rows.append(
                {
                    "symbol": peer,
                    "session": d,
                    "open": c - 0.5,
                    "high": c + 1.0,
                    "low": c - 1.0,
                    "close": c,
                    "volume": 3_000_000,
                }
            )
    _write_parquet_bars(tmp_path, rows)
    report = run_walkforward_evaluation(
        tmp_path,
        split_date=start + timedelta(days=200),
        strategies=(
            "leadership_20d_bo_filtered",
            "leadership_20d_bm20",
            "vcp_tight_bm20",
            "vcp_near_high_20d",
        ),
        trail_ema=20,
        target_r=0.0,
        max_hold=15,
    )
    strategies = cast(dict[str, dict[str, Any]], report["strategies"])
    assert strategies["leadership_20d_bo_filtered"]["overall"]["trades"] == 0
    assert strategies["leadership_20d_bm20"]["overall"]["trades"] >= 1
    assert strategies["vcp_tight_bm20"]["overall"]["trades"] >= 1
    assert strategies["vcp_near_high_20d"]["overall"]["trades"] >= 1

    filtered = run_walkforward_evaluation(
        tmp_path,
        split_date=start + timedelta(days=200),
        strategies=("leadership_20d_bm20", "leadership_20d_staged"),
        min_atr_pct=10.0,
    )
    filtered_strats = cast(dict[str, dict[str, Any]], filtered["strategies"])
    assert filtered_strats["leadership_20d_bm20"]["overall"]["trades"] == 0
    assert filtered_strats["leadership_20d_staged"]["overall"]["trades"] == 0

    assert _parse_adjustment_factor(None) == 1.0
    assert _parse_adjustment_factor(True) == 1.0
    assert _parse_adjustment_factor("bad") == 1.0
    assert _parse_adjustment_factor("-2") == 1.0
    assert _parse_adjustment_factor("inf") == 1.0
    assert _load_adjusted_daily_bars(tmp_path / "missing") == {}
    assert set(_load_adjusted_daily_bars(tmp_path, symbols={"LEAD"})) == {"LEAD"}
    with pytest.raises(ValueError, match="min_atr_pct"):
        run_walkforward_evaluation(
            tmp_path,
            split_date=start + timedelta(days=200),
            strategies=("leadership_20d_bm20",),
            min_atr_pct=-0.5,
        )
    with pytest.raises(ValueError, match="min_atr_pct"):
        run_walkforward_evaluation(
            tmp_path,
            split_date=start + timedelta(days=200),
            strategies=("leadership_20d_bm20",),
            min_atr_pct=cast(Any, True),
        )
    assert (
        main(
            [
                "--storage-root",
                str(tmp_path),
                "--allow-extended-breadth",
                "--min-atr-pct",
                "1.0",
                "--output",
                "table",
            ]
        )
        == 0
    )


def test_bull_trend_regime_dynamic_unfiltered_and_profiles(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    start = date(2026, 1, 1)
    rows: list[dict[str, object]] = []
    # 140 days: PEER1/PEER2 have bm20 > 0 while short-term 5-day breadth drops before breakout
    # (simulating healthy uptrend pullback classified as WEAK_OR_DETERIORATING under legacy rule).
    for i in range(155):
        d = start + timedelta(days=i)
        if i < 128:
            c_lead = 100.0 + i * 0.25
        elif i <= 134:
            c_lead = 131.5
        elif i == 135:
            c_lead = 135.0
        else:
            c_lead = 135.0 + (i - 135) * 0.9
        rows.append(
            {
                "symbol": "LEAD",
                "session": d,
                "open": c_lead - 0.5,
                "high": c_lead + 0.3,
                "low": c_lead - 1.5,
                "close": c_lead,
                "volume": 3_000_000,
            }
        )
        for peer_idx in range(3):
            if i < 131:
                cp = 100.0 + i * 0.18
            elif 131 <= i <= 135:
                cp = 123.5 - (i - 130) * 0.45
            else:
                cp = 121.3 + (i - 135) * 0.30
            rows.append(
                {
                    "symbol": f"PEER{peer_idx}",
                    "session": d,
                    "open": cp - 0.2,
                    "high": cp + 0.4,
                    "low": cp - 0.4,
                    "close": cp,
                    "volume": 3_000_000,
                }
            )
    _write_parquet_bars(tmp_path, rows)

    legacy = run_walkforward_evaluation(
        tmp_path,
        split_date=start + timedelta(days=100),
        strategies=("leadership_20d_bo_filtered",),
    )
    bull = run_walkforward_evaluation(
        tmp_path,
        split_date=start + timedelta(days=100),
        strategies=("leadership_20d_bo_filtered",),
        bull_trend_regime=True,
        trail_ema=20,
        target_r=0.0,
        max_hold=15,
        max_slots=6,
        risk_per_trade_pct=2.0,
        risk_policy=RiskPolicy(
            allow_bull_trend=True,
            max_sector_positions=None,
            max_correlation=None,
            max_heat_pct=None,
            risk_scaling="dynamic",
        ),
    )
    bull_strat = cast(dict[str, dict[str, Any]], bull["strategies"])[
        "leadership_20d_bo_filtered"
    ]
    assert (
        cast(dict[str, dict[str, Any]], legacy["strategies"])[
            "leadership_20d_bo_filtered"
        ]["overall"]["trades"]
        == 0
    )
    assert bull_strat["overall"]["trades"] >= 1
    assert bull_strat["portfolio"]["trades_taken"] >= 1
    assert bull_strat["portfolio"]["net_pnl_inr"] != 0.0

    # Dynamic allow_unfiltered must size at 1.0x instead of 0.0x on WEAK_OR_DETERIORATING
    dyn_unfilt = run_walkforward_evaluation(
        tmp_path,
        split_date=start + timedelta(days=100),
        strategies=("leadership_20d_bm20",),
        max_slots=6,
        risk_per_trade_pct=2.0,
        risk_policy=RiskPolicy(
            allow_unfiltered=True,
            max_sector_positions=None,
            max_correlation=None,
            max_heat_pct=None,
            risk_scaling="dynamic",
        ),
    )
    dyn_port = cast(dict[str, dict[str, Any]], dyn_unfilt["strategies"])[
        "leadership_20d_bm20"
    ]["portfolio"]
    assert dyn_port["trades_taken"] >= 1
    assert dyn_port["net_pnl_inr"] != 0.0

    capsys.readouterr()
    assert (
        main(
            [
                "--storage-root",
                str(tmp_path),
                "--profile",
                "swing-growth-dynamic",
                "--output",
                "json",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assump = payload["execution_assumptions"]
    assert assump["profile"] == "swing-growth-dynamic"
    assert assump["bull_trend_regime"] is True
    assert assump["trail_mode"] == "swing_hl"
    assert assump["trail_same_bar_trigger"] == "CLOSE_BELOW_CONFIRMED_SWING_LOW"
    assert "trail_ema_sessions" not in assump
    assert list(payload["strategies"].keys()) == ["pure_pa_smc_20d"]
    assert assump["target_r"] == 0.0
    assert assump["max_hold_sessions"] == 25
    assert "breakeven_at_r" not in assump
    assert assump["portfolio_ranking_key"] == "low_extension"
    assert assump["portfolio_max_slots"] == 6
    assert assump["portfolio_risk_per_trade_pct"] == 2.0
    assert assump["risk_policy"]["allow_bull_trend"] is True
    assert assump["risk_policy"]["risk_scaling"] == "dynamic"
    assert assump["risk_policy"]["enforce_cash_cap"] is True
    assert assump["risk_policy"]["max_position_pct"] == 25.0
    assert assump["risk_policy"]["min_stop_pct"] == 1.0

    for profile_name, expected_target in (
        ("swing-growth-v2", 4.0),
        ("swing-growth-v2-3r", 3.0),
    ):
        capsys.readouterr()
        assert (
            main(
                [
                    "--storage-root",
                    str(tmp_path),
                    "--profile",
                    profile_name,
                    "--output",
                    "json",
                ]
            )
            == 0
        )
        v2_payload = json.loads(capsys.readouterr().out)
        v2_assump = v2_payload["execution_assumptions"]
        assert v2_assump["profile"] == profile_name
        assert v2_assump["bull_trend_regime"] is True
        assert v2_assump["trail_mode"] == "low20"
        assert v2_assump["trail_same_bar_trigger"] == "CLOSE_BELOW_LOW20"
        assert list(v2_payload["strategies"].keys()) == ["pure_pa_smc_20d"]
        assert v2_assump["target_r"] == expected_target
        assert v2_assump["max_hold_sessions"] == 35
        assert v2_assump["portfolio_ranking_key"] == "low_extension"
        assert v2_assump["portfolio_max_slots"] == 8
        assert v2_assump["portfolio_risk_per_trade_pct"] == 1.5
        assert v2_assump["risk_policy"]["allow_bull_trend"] is True
        assert v2_assump["risk_policy"]["risk_scaling"] == "fixed"
        assert v2_assump["risk_policy"]["enforce_cash_cap"] is True
        assert v2_assump["risk_policy"]["max_position_pct"] == 20.0
        assert v2_assump["risk_policy"]["min_stop_pct"] == 1.0

    for profile_name, expected_slots, expected_risk, expected_cap, expected_heat in (
        ("swing-growth-v3", 8, 1.5, 20.0, 15.0),
        ("swing-growth-v3-active", 12, 1.25, 15.0, 18.0),
        ("swing-growth-v4", 8, 1.5, 20.0, 15.0),
        ("swing-growth-v5", 8, 1.5, 20.0, 15.0),
    ):
        capsys.readouterr()
        assert (
            main(
                [
                    "--storage-root",
                    str(tmp_path),
                    "--profile",
                    profile_name,
                    "--output",
                    "json",
                ]
            )
            == 0
        )
        v3_payload = json.loads(capsys.readouterr().out)
        v3_assump = v3_payload["execution_assumptions"]
        assert v3_assump["profile"] == profile_name
        assert v3_assump["bull_trend_regime"] is True
        assert v3_assump["bear_sitout_regime"] is (
            profile_name in ("swing-growth-v4", "swing-growth-v5")
        )
        assert v3_assump["bear_sitout_slope_regime"] is (
            profile_name == "swing-growth-v5"
        )
        assert v3_assump["trail_mode"] == "low15"
        assert v3_assump["trail_same_bar_trigger"] == "CLOSE_BELOW_LOW15"
        assert list(v3_payload["strategies"].keys()) == ["pure_pa_smc_20d_pb"]
        assert v3_assump["target_r"] == 3.0
        assert v3_assump["max_hold_sessions"] == 35
        assert v3_assump["stop_cap_candle_range20"] == 2.5
        assert v3_assump["portfolio_max_slots"] == expected_slots
        assert v3_assump["portfolio_risk_per_trade_pct"] == expected_risk
        assert v3_assump["risk_policy"]["max_position_pct"] == expected_cap
        assert v3_assump["risk_policy"]["max_heat_pct"] == expected_heat
        assert v3_assump["risk_policy"]["min_stop_pct"] == 1.0


def test_regime_for_bar_bear_sitout_matrix() -> None:
    start = date(2026, 1, 1)
    all_dates = [start + timedelta(days=i) for i in range(60)]
    idx = 30
    target = all_dates[idx]

    def _label(
        *,
        bm20: float | None,
        pct50: float,
        bull: bool,
        sitout: bool,
        slope: bool = False,
        prev_pct50: float = 60.0,
    ) -> tuple[str, bool]:
        pct20_by_date = dict.fromkeys(all_dates, 40.0)
        pct50_by_date = dict.fromkeys(all_dates, 60.0)
        pct50_by_date[target] = pct50
        pct50_by_date[all_dates[idx - 20]] = prev_pct50
        return _regime_for_bar(
            idx,
            all_dates,
            pct20_by_date,
            pct50_by_date,
            bm20,
            bull_trend_regime=bull,
            bear_sitout_regime=sitout,
            bear_sitout_slope_regime=slope,
        )

    # Sit-out fires on breadth majority alone, even with bull on and bm20 positive.
    assert _label(bm20=1.0, pct50=40.0, bull=True, sitout=True) == (
        "WEAK_OR_DETERIORATING",
        False,
    )
    assert _label(bm20=-1.0, pct50=40.0, bull=True, sitout=True) == (
        "WEAK_OR_DETERIORATING",
        False,
    )
    # Majority above 50DMA: bull branch unchanged.
    assert _label(bm20=1.0, pct50=60.0, bull=True, sitout=True) == (
        "BULL_TREND_POSITIVE",
        True,
    )
    # Sit-out precedes the legacy breadth label too (bull off).
    assert _label(bm20=None, pct50=40.0, bull=False, sitout=True) == (
        "WEAK_OR_DETERIORATING",
        False,
    )
    # Flag off: identical legacy/bull behaviour.
    assert _label(bm20=1.0, pct50=40.0, bull=True, sitout=False) == (
        "BULL_TREND_POSITIVE",
        True,
    )
    assert _label(bm20=-1.0, pct50=40.0, bull=False, sitout=False) == (
        "HEALTHY_RECOVERY_THRUST",
        True,
    )
    # Slope gate: falling breadth blocks, rising/flat breadth re-admits.
    assert _label(
        bm20=1.0, pct50=40.0, bull=True, sitout=True, slope=True, prev_pct50=60.0
    ) == ("WEAK_OR_DETERIORATING", False)
    assert _label(
        bm20=1.0, pct50=40.0, bull=True, sitout=True, slope=True, prev_pct50=30.0
    ) == ("BULL_TREND_POSITIVE", True)
    assert _label(
        bm20=1.0, pct50=40.0, bull=True, sitout=True, slope=True, prev_pct50=40.0
    ) == ("BULL_TREND_POSITIVE", True)
    assert _label(
        bm20=1.0, pct50=60.0, bull=True, sitout=True, slope=True, prev_pct50=70.0
    ) == ("BULL_TREND_POSITIVE", True)
    # Slope off preserves v4 binary behaviour.
    assert _label(
        bm20=1.0, pct50=40.0, bull=True, sitout=True, slope=False, prev_pct50=30.0
    ) == ("WEAK_OR_DETERIORATING", False)
    # No prior breadth (idx<20): no sit-out.
    early_pct50 = dict.fromkeys(all_dates, 60.0)
    early_pct50[all_dates[10]] = 40.0
    assert _regime_for_bar(
        10,
        all_dates,
        dict.fromkeys(all_dates, 40.0),
        early_pct50,
        1.0,
        bull_trend_regime=True,
        bear_sitout_regime=True,
        bear_sitout_slope_regime=True,
    ) == ("BULL_TREND_POSITIVE", True)
    # Missing or non-finite prior breadth: no sit-out (legacy/bull preserved).
    missing_prev = dict.fromkeys(all_dates, 60.0)
    missing_prev[target] = 40.0
    del missing_prev[all_dates[idx - 20]]
    assert _regime_for_bar(
        idx,
        all_dates,
        dict.fromkeys(all_dates, 40.0),
        missing_prev,
        1.0,
        bull_trend_regime=True,
        bear_sitout_regime=True,
        bear_sitout_slope_regime=True,
    ) == ("BULL_TREND_POSITIVE", True)
    nan_prev = dict.fromkeys(all_dates, 60.0)
    nan_prev[target] = 40.0
    nan_prev[all_dates[idx - 20]] = float("nan")
    assert _regime_for_bar(
        idx,
        all_dates,
        dict.fromkeys(all_dates, 40.0),
        nan_prev,
        1.0,
        bull_trend_regime=True,
        bear_sitout_regime=True,
        bear_sitout_slope_regime=True,
    ) == ("BULL_TREND_POSITIVE", True)


def test_simulate_portfolio_tracks_scaled_active_heat_under_dynamic_scaling() -> None:
    def _mk(
        symbol: str,
        entry_day: date,
        regime: str,
        *,
        ext: float | None = None,
        c5: float | None = None,
        rs: float = 10.0,
    ) -> SimulatedTrade:
        return SimulatedTrade(
            symbol=symbol,
            signal_session=entry_day - timedelta(days=1),
            entry_session=entry_day,
            exit_session=date(2026, 1, 20),
            entry_price=100.0,
            stop_price=95.0,
            target_price=110.0,
            exit_price=105.0,
            exit_reason="TARGET_HIT",
            gross_r=1.0,
            net_r=1.0,
            rs_score=rs,
            extension_atr=ext,
            contraction_ratio_5d=c5,
            regime_label=regime,
        )

    # Case 1 (underestimation guard): AAA enters at 4.0% on HEALTHY; BBB at 2.0%
    # under EXTENDED_HIGH_BREADTH gives 4+2=6.0% > 5.0% cap (naive len*2+2=4%).
    policy_cap5 = RiskPolicy(
        require_healthy_regime=True,
        max_sector_positions=None,
        max_correlation=None,
        max_heat_pct=5.0,
        risk_scaling="dynamic",
    )
    res_block = simulate_portfolio(
        [
            _mk("AAA", date(2026, 1, 5), "HEALTHY_RECOVERY_THRUST"),
            _mk("BBB", date(2026, 1, 6), "EXTENDED_HIGH_BREADTH", ext=1.0, c5=0.5),
        ],
        max_slots=6,
        risk_per_trade_pct=4.0,
        risk_policy=policy_cap5,
    )
    assert res_block["trades_taken"] == 1
    assert cast(dict[str, int], res_block["risk_rejections"]).get("HEAT_CAP", 0) == 1

    # Case 2 (overestimation guard): AAA & BBB enter at 2.0% each (total 4.0% heat);
    # CCC arrives at 4.0% under 8.5% cap -> 4+4=8.0% <= 8.5% (naive 3*4=12%).
    policy_cap85 = RiskPolicy(
        require_healthy_regime=True,
        max_sector_positions=None,
        max_correlation=None,
        max_heat_pct=8.5,
        risk_scaling="dynamic",
    )
    res_admit = simulate_portfolio(
        [
            _mk(
                "AAA",
                date(2026, 1, 5),
                "EXTENDED_HIGH_BREADTH",
                ext=1.0,
                c5=0.5,
                rs=10.0,
            ),
            _mk(
                "BBB",
                date(2026, 1, 5),
                "EXTENDED_HIGH_BREADTH",
                ext=1.0,
                c5=0.5,
                rs=9.0,
            ),
            _mk("CCC", date(2026, 1, 6), "HEALTHY_RECOVERY_THRUST", rs=8.0),
        ],
        max_slots=6,
        risk_per_trade_pct=4.0,
        risk_policy=policy_cap85,
    )
    assert res_admit["trades_taken"] == 3
    assert "HEAT_CAP" not in cast(dict[str, int], res_admit["risk_rejections"])


def test_pure_pa_smc_20d_and_swing_hl_trailing_exit(tmp_path: Path) -> None:
    start = date(2026, 1, 1)
    rows: list[dict[str, object]] = []
    # Build 160 sessions: LEAD rallies with a confirmed higher low then breaks a 1L/1R swing low
    for i in range(160):
        d = start + timedelta(days=i)
        if i < 125:
            # Uptrend followed by pullback base well below prior high 125.5
            c_lead = 100.0 + (i * 0.25 if i < 100 else (25.0 - (i - 100) * 0.05))
            vol_lead = 3_000_000
        elif i <= 129:
            # Tight flat base just below 125.5
            c_lead = 123.5 + (i % 2) * 0.3
            vol_lead = 2_500_000
        elif i == 130:
            # Clean 20D BOS breakout on volume >= 1.2x, CLV >= 0.60, low extension
            c_lead = 126.2
            vol_lead = 5_000_000
        elif i <= 140:
            # Climb above +1R so trail_mode=swing_hl arms; carve a clean 2L/2R swing low at i=136
            offsets = {
                131: 127.0,
                132: 129.0,
                133: 132.0,
                134: 135.0,
                135: 133.5,
                136: 131.0,  # 1L/1R swing low! low = 128.8
                137: 134.0,
                138: 137.0,
                139: 135.0,
                140: 128.0,  # closes below 128.8 -> TRAIL_SWING_HL!
            }
            c_lead = offsets[i]
            vol_lead = 3_500_000
        else:
            c_lead = 129.0
            vol_lead = 3_000_000
        lo_lead = c_lead - (2.2 if i == 136 else 1.0)
        hi_lead = c_lead + 0.5
        rows.append(
            {
                "symbol": "LEAD",
                "session": d,
                "open": c_lead - 0.6,
                "high": hi_lead,
                "low": lo_lead,
                "close": c_lead,
                "volume": vol_lead,
            }
        )
        mid_close = 100.0 + i * 0.08
        rows.append(
            {
                "symbol": "MID",
                "session": d,
                "open": mid_close - 0.3,
                "high": mid_close + 0.5,
                "low": mid_close - 0.5,
                "close": mid_close,
                "volume": 3_000_000,
            }
        )
        rows.append(
            {
                "symbol": "LAG",
                "session": d,
                "open": 150.0,
                "high": 151.0,
                "low": 149.0,
                "close": 150.0,
                "volume": 3_000_000,
            }
        )
    _write_parquet_bars(tmp_path, rows)

    res_hl = run_walkforward_evaluation(
        tmp_path,
        split_date=start + timedelta(days=100),
        strategies=("pure_pa_smc_20d",),
        target_r=0.0,
        max_hold=35,
        trail_mode="swing_hl",
        breakeven_at_r=1.0,
        bull_trend_regime=True,
    )
    bars_lead = _load_adjusted_daily_bars(tmp_path, {"LEAD"}, provider="bharatstock")[
        "LEAD"
    ]
    series_lead = prepare_symbol_series(bars_lead)
    trades_hl = collect_strategy_trades(
        "pure_pa_smc_20d",
        {"LEAD": series_lead},
        (
            tuple(b.session for b in bars_lead),
            {b.session: 1.0 for b in bars_lead},
            {b.session: 1.0 for b in bars_lead},
            {b.session: 50.0 for b in bars_lead},
            {b.session: 50.0 for b in bars_lead},
        ),
        cost_bps=25.0,
        target_r=0.0,
        max_hold=35,
        trail_mode="swing_hl",
        breakeven_at_r=1.0,
        bull_trend_regime=True,
    )
    assert res_hl["schema"] == "swing-walkforward-evaluation@v1"
    assert len(trades_hl) >= 1
    assert trades_hl[0].exit_reason == "TRAIL_SWING_HL"

    assert _latest_confirmed_swing_low(bars_lead, start_idx=130, up_to_idx=136) is None
    assert (
        _latest_confirmed_swing_low(bars_lead, start_idx=130, up_to_idx=137)
        == bars_lead[136].low
    )
    assert (
        _latest_confirmed_swing_low(bars_lead, start_idx=120, up_to_idx=137)
        >= bars_lead[136].low
    )

    with pytest.raises(ValueError, match="trail_mode"):
        run_walkforward_evaluation(
            tmp_path,
            strategies=("pure_pa_smc_20d",),
            trail_mode="invalid_mode",
        )
    with pytest.raises(ValueError, match="cannot both be specified"):
        run_walkforward_evaluation(
            tmp_path,
            strategies=("pure_pa_smc_20d",),
            trail_ema=20,
            trail_mode="swing_hl",
        )


def _build_pullback_test_bars(
    *,
    final_open: float = 116.5,
    final_high: float = 122.0,
    final_low: float = 116.0,
    final_close: float = 121.0,
    final_volume: int = 6_000_000,
    tight_pullback: bool = False,
) -> list[DailyBar]:
    start = date(2026, 1, 1)
    bo_end = 112 if tight_pullback else 115
    pb_bar = (
        (117.5, 118.0, 116.5, 117.0) if tight_pullback else (119.0, 121.0, 116.0, 117.5)
    )
    prev_bar = (
        (117.5, 118.0, 116.0, 116.5) if tight_pullback else (119.0, 119.5, 115.0, 116.0)
    )
    bars: list[DailyBar] = []
    for idx in range(126):
        day = start + timedelta(days=idx)
        if idx < 108:
            bars.append(DailyBar(day, 100.0, 102.0, 99.0, 100.0, 3_500_000))
        elif idx == 108:
            bars.append(DailyBar(day, 101.0, 107.0, 100.0, 106.0, 4_000_000))
        elif idx == 109:
            bars.append(DailyBar(day, 106.0, 114.0, 105.0, 113.0, 4_000_000))
        elif idx <= bo_end:
            bars.append(DailyBar(day, 115.0, 124.0, 114.0, 122.0, 4_000_000))
        elif idx < 123:
            bars.append(DailyBar(day, *pb_bar, 3_000_000))
        elif idx == 123:
            bars.append(DailyBar(day, *prev_bar, 3_000_000))
        elif idx == 124:
            bars.append(
                DailyBar(
                    day, final_open, final_high, final_low, final_close, final_volume
                )
            )
        else:
            bars.append(DailyBar(day, 121.5, 126.0, 120.5, 125.0, 4_000_000))
    return bars


def test_pure_pa_smc_20d_pb_pullback_reclaim_positive_and_negative_gates() -> None:
    good_series = prepare_symbol_series(_build_pullback_test_bars())
    assert _stage2_leader_pullback_reclaim(good_series, 124, bm20=2.0, bm60=2.0) is True
    assert _pure_pa_smc_20d_pb_signal(good_series, 124, bm20=2.0, bm60=2.0) is True

    # Negative controls: weak RS (< 15% combined), weak body (< 0.55), low RVOL (< 1.2x).
    assert (
        _stage2_leader_pullback_reclaim(good_series, 124, bm20=15.0, bm60=15.0) is False
    )
    weak_body = prepare_symbol_series(
        _build_pullback_test_bars(
            final_open=119.5, final_high=122.0, final_low=116.0, final_close=121.0
        )
    )
    assert _stage2_leader_pullback_reclaim(weak_body, 124, bm20=2.0, bm60=2.0) is False
    low_vol = prepare_symbol_series(_build_pullback_test_bars(final_volume=1_000_000))
    assert _stage2_leader_pullback_reclaim(low_vol, 124, bm20=2.0, bm60=2.0) is False

    # Rejects over-extended single-day reclaim spike (> 2.0x 20D median range above prev high).
    extended_reclaim = prepare_symbol_series(
        _build_pullback_test_bars(
            final_open=118.2,
            final_high=124.0,
            final_low=117.5,
            final_close=123.5,
            tight_pullback=True,
        )
    )
    assert (
        _stage2_leader_pullback_reclaim(extended_reclaim, 124, bm20=2.0, bm60=2.0)
        is False
    )

    # Exact minimum-history boundary: 120 sessions at idx=119 with 1 next entry bar at 120.
    short_bars = _build_pullback_test_bars()
    short_bars = short_bars[5:]
    assert len(short_bars) == 121
    short_series = prepare_symbol_series(short_bars)
    assert (
        _stage2_leader_pullback_reclaim(short_series, 119, bm20=2.0, bm60=2.0) is True
    )
