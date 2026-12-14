"""Tests for month-folder portfolio reporting and signal evidence."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa  # pyright: ignore[reportMissingImports]
import pyarrow.parquet as pq  # pyright: ignore[reportMissingImports]
import pytest

from swing_trading_ai_assistant.historical_evaluation import portfolio_report as report
from swing_trading_ai_assistant.historical_evaluation.portfolio_risk import RiskPolicy
from swing_trading_ai_assistant.historical_evaluation.walkforward_eval import (
    SimulatedTrade,
)

_PA: Any = pa
_PQ: Any = pq


def _trade(
    symbol: str,
    *,
    signal: date,
    entry: date,
    exit_: date,
    entry_price: float = 100.0,
    stop: float = 90.0,
    net_r: float = 1.0,
    rs: float = 1.0,
) -> SimulatedTrade:
    return SimulatedTrade(
        symbol=symbol,
        signal_session=signal,
        entry_session=entry,
        exit_session=exit_,
        entry_price=entry_price,
        stop_price=stop,
        target_price=entry_price + 3 * (entry_price - stop),
        exit_price=entry_price + net_r * (entry_price - stop),
        exit_reason="TARGET" if net_r > 0 else "STOP",
        gross_r=net_r,
        net_r=net_r,
        regime_label="HEALTHY_RECOVERY_THRUST",
        rs_score=rs,
    )


def test_taken_trades_respects_slot_cap_and_same_day_exit_rule() -> None:
    day = date(2026, 1, 5)
    trades = [
        _trade(
            f"S{index:02d}",
            signal=day - timedelta(days=1),
            entry=day,
            exit_=day + timedelta(days=5),
            rs=float(index),
        )
        for index in range(12)
    ]
    taken = report.taken_trades(trades)
    assert len(taken) == 10
    # Highest RS symbols win the tie-break.
    assert {trade.symbol for trade in taken} == {
        f"S{index:02d}" for index in range(2, 12)
    }


def test_calendar_portfolio_marks_open_positions_to_market() -> None:
    trades = [
        _trade(
            "OPEN",
            signal=date(2026, 1, 1),
            entry=date(2026, 1, 2),
            exit_=date(2026, 2, 10),
            net_r=2.0,
        ),
        _trade(
            "CLOSED",
            signal=date(2026, 1, 2),
            entry=date(2026, 1, 3),
            exit_=date(2026, 1, 20),
            net_r=-1.0,
        ),
    ]
    closes = {
        "OPEN": {date(2026, 1, 30): 105.0},
        "CLOSED": {date(2026, 1, 30): 100.0},
    }
    rows, ending, taken, _rejections = report.simulate_calendar_portfolio(
        trades,
        closes,
        year=2026,
        end_date=date(2026, 1, 31),
        risk_pct=1.0,
    )
    assert taken == 2
    assert rows[0].start_equity == 1_000_000.0
    # CLOSED loses 1R; OPEN is +0.5R marked at 105 minus round-trip cost.
    assert 990_000 < rows[0].end_equity < 1_005_000
    assert ending == rows[0].end_equity


def test_write_month_folder_produces_required_markdown_and_signals(
    tmp_path: Path,
) -> None:
    trades = [
        _trade(
            "WIN",
            signal=date(2026, 1, 2),
            entry=date(2026, 1, 3),
            exit_=date(2026, 1, 10),
            net_r=2.0,
            rs=5.0,
        ),
        _trade(
            "LOSS",
            signal=date(2026, 1, 5),
            entry=date(2026, 1, 6),
            exit_=date(2026, 1, 12),
            net_r=-1.0,
            rs=4.0,
        ),
    ]
    selected = report.taken_trades(trades)
    monthly = {
        "1": {
            "leadership_20d_bo": [
                report.MonthEquity("2026-01", 1_000_000.0, 1_010_000.0, 1.0)
            ]
        },
        "2": {
            "leadership_20d_bo": [
                report.MonthEquity("2026-01", 1_000_000.0, 1_020_000.0, 2.0)
            ]
        },
    }
    sizing = {
        "1": {
            "leadership_20d_bo": report.portfolio_sizing(
                trades, risk_pct=1.0, max_slots=10, starting_capital=1_000_000.0
            )
        },
        "2": {
            "leadership_20d_bo": report.portfolio_sizing(
                trades, risk_pct=2.0, max_slots=10, starting_capital=1_000_000.0
            )
        },
    }
    identity = {
        "WIN": ("INE000A01001", "Winner Ltd"),
        "LOSS": ("INE000A01002", "Loser Ltd"),
    }
    folder = tmp_path / "2026-01"
    report._write_month_folder(
        folder,
        "2026-01",
        year=2026,
        strategy_trades={"leadership_20d_bo": trades},
        selected_by_strategy={"leadership_20d_bo": selected},
        monthly_by_risk=monthly,
        sizing_by_risk=sizing,
        identity=identity,
        rejections_by_risk={"1": {}, "2": {}},
    )
    summary = (folder / "monthly-summary.md").read_text()
    assert (
        "| Strategy | Month | Starting equity | Ending equity | Portfolio return |"
        in summary
    )
    assert (
        "| `leadership_20d_bo` | 2026-01 | ₹1,000,000.00 | ₹1,010,000.00 | +1.00% |"
        in summary
    )
    details = (folder / "signals" / "leadership_20d_bo.md").read_text()
    assert "WIN" in details and "TAKEN" in details
    assert "LOSS" in details
    assert "Company" in details and "Winner Ltd" in details
    assert "Qty @1%" in details and "Qty @2%" in details
    assert "09:15 IST" in details
    loss = (folder / "loss-analysis.md").read_text()
    assert "10 worst taken trades" in loss
    assert (folder / "data" / "signals.json").is_file()
    assert (folder / "data" / "portfolio.json").is_file()
    assert (folder / "README.md").is_file()


def _write_bars(storage_root: Path, rows: list[dict[str, object]]) -> None:
    path = (
        storage_root
        / "adjusted_daily"
        / "provider=bharatstock"
        / "year=2026"
        / "data.parquet"
    )
    path.parent.mkdir(parents=True)
    _PQ.write_table(_PA.Table.from_pylist(rows), path)


def test_generate_report_library_end_to_end(tmp_path: Path) -> None:
    start = date(2026, 1, 1)
    rows: list[dict[str, object]] = []
    for i in range(170):
        d = start + timedelta(days=i)
        close = 100.0 + i * 0.3
        if i == 130:
            close = 180.0
        elif 131 <= i <= 145:
            close = 185.0 + (i - 130) * 1.2
        rows.append(
            {
                "symbol": "LEAD",
                "session": d,
                "open": close - 1.0,
                "high": close + 0.5,
                "low": close - 4.0,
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
    _write_bars(tmp_path, rows)
    output = report.generate_report_library(
        tmp_path,
        start_year=2026,
        end_year=2026,
        output_dir=tmp_path / "reports",
        end_date=date(2026, 6, 30),
    )
    assert (output / "README.md").is_file()
    assert (output / "2026-01" / "monthly-summary.md").is_file()
    assert (output / "2026-06" / "signals" / "leadership_20d_bo.md").is_file()
    assert not (output / "2026-07").exists()
    summary = (output / "2026-01" / "monthly-summary.md").read_text()
    assert "Portfolio return" in summary
    assert (output / "2026-01" / "data" / "portfolio.json").read_text().find(
        "start_equity"
    ) >= 0


def test_portfolio_report_supports_swing_growth_profile_and_dynamic_mtm(
    tmp_path: Path,
) -> None:
    start = date(2026, 1, 1)
    rows: list[dict[str, object]] = []
    for i in range(170):
        d = start + timedelta(days=i)
        close = 100.0 + i * 0.3
        if i == 130:
            close = 180.0
        elif 131 <= i <= 145:
            close = 185.0 + (i - 130) * 1.2
        rows.append(
            {
                "symbol": "LEAD",
                "session": d,
                "open": close - 1.0,
                "high": close + 0.5,
                "low": close - 4.0,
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
    _write_bars(tmp_path, rows)
    rc = report.main(
        [
            "--storage-root",
            str(tmp_path),
            "--output-dir",
            str(tmp_path / "growth_reports"),
            "--start-year",
            "2026",
            "--end-year",
            "2026",
            "--end-date",
            "2026-06-30",
            "--slippage-bps",
            "10",
            "--profile",
            "swing-growth-dynamic",
        ]
    )
    assert rc == 0
    readme = (tmp_path / "growth_reports" / "README.md").read_text()
    assert "swing-growth-dynamic" in readme
    assert (tmp_path / "growth_reports" / "2026-06" / "monthly-summary.md").is_file()
    summary_text = (
        tmp_path / "growth_reports" / "2026-06" / "monthly-summary.md"
    ).read_text()
    assert "Actual 6-slot portfolio" in summary_text

    # Invalid options fail closed before removing existing files under output_dir
    existing_dir = tmp_path / "growth_reports" / "2026-06"
    with pytest.raises(ValueError, match="trail_ema"):
        report.generate_report_library(
            tmp_path,
            start_year=2026,
            end_year=2026,
            output_dir=tmp_path / "growth_reports",
            trail_ema=1,
        )
    with pytest.raises(ValueError, match="trail_mode"):
        report.generate_report_library(
            tmp_path,
            start_year=2026,
            end_year=2026,
            output_dir=tmp_path / "growth_reports",
            trail_mode="bad_mode",
        )
    with pytest.raises(ValueError, match="cannot both be specified"):
        report.generate_report_library(
            tmp_path,
            start_year=2026,
            end_year=2026,
            output_dir=tmp_path / "growth_reports",
            trail_ema=20,
            trail_mode="swing_hl",
        )
    assert existing_dir.is_dir()

    rc_v2 = report.main(
        [
            "--storage-root",
            str(tmp_path),
            "--output-dir",
            str(tmp_path / "growth_v2_reports"),
            "--start-year",
            "2026",
            "--end-year",
            "2026",
            "--end-date",
            "2026-06-30",
            "--profile",
            "swing-growth-v2",
            "--continuous",
        ]
    )
    assert rc_v2 == 0
    v2_readme = (tmp_path / "growth_v2_reports" / "README.md").read_text()
    assert "swing-growth-v2" in v2_readme
    v2_summary = (
        tmp_path / "growth_v2_reports" / "2026-06" / "monthly-summary.md"
    ).read_text()
    assert "Actual 8-slot portfolio" in v2_summary
    assert "## 1.5% risk per trade" in v2_summary

    with pytest.raises(ValueError, match="start_year"):
        report.simulate_calendar_portfolio(
            [],
            {},
            start_year=2027,
            year=2026,
            end_date=date(2026, 6, 30),
            risk_pct=1.0,
        )


def test_portfolio_sizing_enforces_cash_cap_and_min_stop() -> None:
    t_cap = SimulatedTrade(
        symbol="CAP",
        signal_session=date(2026, 1, 2),
        entry_session=date(2026, 1, 5),
        exit_session=date(2026, 1, 10),
        entry_price=100.0,
        stop_price=98.0,
        target_price=0.0,
        exit_price=102.0,
        exit_reason="TARGET",
        gross_r=1.0,
        net_r=1.0,
        regime_label="BULL_TREND_POSITIVE",
        rs_score=1.0,
    )
    t_gap = SimulatedTrade(
        symbol="GAP",
        signal_session=date(2026, 1, 2),
        entry_session=date(2026, 1, 5),
        exit_session=date(2026, 1, 10),
        entry_price=1000.0,
        stop_price=998.0,
        target_price=0.0,
        exit_price=1010.0,
        exit_reason="TIME_STOP",
        gross_r=5.0,
        net_r=5.0,
        regime_label="BULL_TREND_POSITIVE",
        rs_score=1.0,
    )
    sized = report.portfolio_sizing(
        [t_cap, t_gap],
        risk_pct=2.0,
        max_slots=6,
        starting_capital=1_000_000.0,
        risk_policy=RiskPolicy(
            allow_unfiltered=True,
            max_sector_positions=None,
            max_correlation=None,
            max_heat_pct=None,
            enforce_cash_cap=True,
            max_position_pct=25.0,
            min_stop_pct=1.0,
        ),
    )
    assert t_gap not in sized
    assert sized[t_cap].capital_deployed <= 250_000.0
