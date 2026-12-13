"""Unit, contract, and lifecycle tests for paper observation tracking (Outcome G11)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pyarrow as pa  # pyright: ignore[reportMissingImports]
import pyarrow.parquet as pq  # pyright: ignore[reportMissingImports]
import pytest

from swing_trading_ai_assistant.market_data.paper_tracking import (
    RECORD_SCHEMA,
    REPORT_SCHEMA,
    _drop_implausible_moves,
    _evaluate_forward_trade,
    _load_adjusted_bars_for_symbol,
    _load_retained_bars,
    format_tracking_table,
    generate_tracking_report,
    log_candidates_from_scan,
    update_paper_trades,
)
from swing_trading_ai_assistant.market_data.signal_decisions_v3_cli import (
    main as cli_main,
)

_NOW = datetime(2026, 10, 16, 10, 0, tzinfo=UTC)


def _write_session_cache(
    storage_root: Path, isin: str, rows: list[dict[str, object]]
) -> None:
    directory = (
        storage_root / "bharatstock-session-cache-v1" / f"isin={isin}" / "exchange=NSE"
    )
    directory.mkdir(parents=True, exist_ok=True)
    for row in rows:
        session = row["session"]
        (directory / f"session={session}.json").write_text(
            json.dumps(
                {
                    "schema": "bharatstock-session-cache@v1",
                    "isin": isin,
                    "exchange": "NSE",
                    "session": str(session),
                    "high": str(row["high"]),
                    "low": str(row["low"]),
                    "close": str(row["close"]),
                }
            )
        )


def test_load_retained_bars_reads_the_session_cache(tmp_path: Path) -> None:
    _write_session_cache(
        tmp_path,
        "INE000A01001",
        [
            {"session": "2026-10-12", "high": 110, "low": 90, "close": 105},
            {"session": "2026-10-13", "high": 115, "low": 95, "close": 112},
        ],
    )

    bars, rejected = _load_retained_bars(tmp_path, "INE000A01001", "NSE")

    assert rejected == 0
    assert bars[date(2026, 10, 12)] == {
        "high": Decimal("110"),
        "low": Decimal("90"),
        "close": Decimal("105"),
    }


def test_missing_isin_yields_no_bars_instead_of_borrowing_another_series(
    tmp_path: Path,
) -> None:
    _write_session_cache(
        tmp_path,
        "INE000A01001",
        [{"session": "2026-10-12", "high": 110, "low": 90, "close": 105}],
    )

    bars, rejected = _load_retained_bars(tmp_path, "", "NSE")

    assert bars == {}
    assert rejected == 0


def test_impossible_session_range_is_dropped() -> None:
    """A high far outside the circuit band is a splice, not price action."""
    bars = {
        date(2026, 10, 12): {
            "high": Decimal("110"),
            "low": Decimal("100"),
            "close": Decimal("105"),
        },
        date(2026, 10, 13): {
            "high": Decimal("1139"),
            "low": Decimal("104"),
            "close": Decimal("106"),
        },
    }

    kept, dropped = _drop_implausible_moves(bars)

    assert dropped == 1
    assert date(2026, 10, 13) not in kept


def _sample_scan_result() -> dict[str, object]:
    value: dict[str, object] = {
        "schema": "swing-trade-scan@v3",
        "scan_timestamp": "2026-10-16T09:30:00.000000Z",
        "storage_root_sha256": "a" * 64,
        "universe_type": "EXPLICIT",
        "universe_evidence": None,
        "priority_validated_candidate_count": 0,
        "tier2_fallback_triggered": False,
        "market_regime": {},
        "benchmark_median_return_20d": "+0.00%",
        "total_stocks_scanned": 1,
        "evaluated_symbols": ["PFC"],
        "candidate_count": 1,
        "eligible_count": 1,
        "ineligible_count": 0,
        "unknown_count": 0,
        "candidates": [
            {
                "schema": "swing-trade-brief@v1",
                "symbol": "PFC",
                "isin": "INE134E01011",
                "exchange": "NSE",
                "decision": "RESEARCH_CANDIDATE",
                "candidate_summary": {
                    "current_price_inr": "333.25",
                    "setup_event": "CHOCH",
                    "setup_direction": "UP",
                    "event_session": "2026-10-12",
                    "age_completed_sessions": 3,
                    "broken_high_level_inr": "332.25",
                    "supporting_stop_reference_inr": "313.35",
                    "risk_per_share_inr": "19.90",
                    "invalidation_condition": (
                        "Daily close strictly below supporting stop reference"
                    ),
                },
                "safety_eligibility": {"status": "ELIGIBLE"},
            }
        ],
        "other_stocks": [],
        "runtime_code_identity_sha256": "b" * 64,
    }
    unsigned = (
        json.dumps(
            value,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        + b"\n"
    )
    value["result_identity_sha256"] = hashlib.sha256(unsigned).hexdigest()
    return value


def _reseal(scan: dict[str, object]) -> dict[str, object]:
    scan.pop("result_identity_sha256", None)
    unsigned = (
        json.dumps(
            scan,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        + b"\n"
    )
    scan["result_identity_sha256"] = hashlib.sha256(unsigned).hexdigest()
    return scan


def test_log_candidates_from_scan_creates_active_paper_trade(tmp_path: Path) -> None:
    scan = _sample_scan_result()
    logged = log_candidates_from_scan(tmp_path, scan)
    assert len(logged) == 1
    trade = logged[0]

    assert trade["schema"] == RECORD_SCHEMA
    assert trade["symbol"] == "PFC"
    assert trade["status"] == "ACTIVE"
    assert trade["entry_price_inr"] == "333.25"
    assert trade["stop_reference_inr"] == "313.35"
    assert trade["risk_per_share_inr"] == "19.9"
    assert trade["target_1r_inr"] == "353.15"
    assert trade["target_2r_inr"] == "373.05"
    assert trade["target_3r_inr"] == "392.95"
    assert trade["sessions_held"] == 0

    # Idempotent logging: does not duplicate
    logged_again = log_candidates_from_scan(tmp_path, scan)
    assert len(logged_again) == 1
    assert logged_again[0]["trade_id"] == trade["trade_id"]


def test_evaluate_forward_trade_invalidation() -> None:
    trade_record: dict[str, object] = {
        "schema": RECORD_SCHEMA,
        "symbol": "PFC",
        "entry_session": "2026-10-12",
        "entry_price_inr": "333.25",
        "stop_reference_inr": "313.35",
        "risk_per_share_inr": "19.90",
        "target_2r_inr": "373.05",
        "status": "ACTIVE",
    }
    # Mock subsequent bars where bar 2 closes below stop
    mock_bars = {
        date(2026, 10, 13): {
            "high": Decimal("335.0"),
            "low": Decimal("320.0"),
            "close": Decimal("325.0"),
        },
        date(2026, 10, 14): {
            "high": Decimal("322.0"),
            "low": Decimal("310.0"),
            "close": Decimal("312.0"),
        },  # Closed below 313.35
    }

    updated = _evaluate_forward_trade(trade_record, mock_bars)
    assert updated["status"] == "INVALIDATED"
    assert updated["exit_session"] == "2026-10-14"
    assert updated["exit_price_inr"] == "312"
    assert str(updated["return_multiple_r"]).startswith("-1")


def test_evaluate_forward_trade_target_reached() -> None:
    trade_record: dict[str, object] = {
        "schema": RECORD_SCHEMA,
        "symbol": "PFC",
        "entry_session": "2026-10-12",
        "entry_price_inr": "333.25",
        "stop_reference_inr": "313.35",
        "risk_per_share_inr": "19.90",
        "target_2r_inr": "373.05",
        "status": "ACTIVE",
    }
    # Mock subsequent bars where bar 2 high reaches 2R target
    mock_bars = {
        date(2026, 10, 13): {
            "high": Decimal("350.0"),
            "low": Decimal("330.0"),
            "close": Decimal("345.0"),
        },
        date(2026, 10, 14): {
            "high": Decimal("375.0"),
            "low": Decimal("340.0"),
            "close": Decimal("370.0"),
        },  # Reached 373.05
    }

    updated = _evaluate_forward_trade(trade_record, mock_bars)
    assert updated["status"] == "TARGET_REACHED"
    assert updated["exit_session"] == "2026-10-14"
    assert updated["exit_price_inr"] == "373.05"
    assert updated["return_multiple_r"] == "+2.00R"


def test_evaluate_forward_trade_window_expired() -> None:
    trade_record: dict[str, object] = {
        "schema": RECORD_SCHEMA,
        "symbol": "PFC",
        "entry_session": "2026-10-12",
        "entry_price_inr": "333.25",
        "stop_reference_inr": "313.35",
        "risk_per_share_inr": "19.90",
        "target_2r_inr": "373.05",
        "status": "ACTIVE",
    }
    # Mock 10 forward bars without hitting stop or target
    mock_bars = {
        date(2026, 10, 13 + i): {
            "high": Decimal("340.0"),
            "low": Decimal("325.0"),
            "close": Decimal("335.0"),
        }
        for i in range(10)
    }

    updated = _evaluate_forward_trade(trade_record, mock_bars)
    assert updated["status"] == "WINDOW_EXPIRED"
    assert updated["sessions_held"] == 10
    assert updated["exit_session"] == "2026-10-22"


def test_format_tracking_table_renders_summary_and_rows(tmp_path: Path) -> None:
    scan = _sample_scan_result()
    log_candidates_from_scan(tmp_path, scan)
    report = generate_tracking_report(tmp_path, clock=lambda: _NOW)

    assert report["schema"] == REPORT_SCHEMA
    assert report["total_tracked_trades"] == 1
    assert report["active_trades_count"] == 1

    table_text = format_tracking_table(report)
    assert "FORWARD PAPER OBSERVATION TRACKER (G11)" in table_text
    assert "PFC" in table_text
    assert "ACTIVE" in table_text
    assert "333.25" in table_text
    assert "313.35" in table_text
    assert "373.05" in table_text


def test_cli_track_subcommand(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scan_file = tmp_path / "scan.json"
    scan_file.write_text(json.dumps(_sample_scan_result()))

    # Track with --log-scan and --output table
    code = cli_main(
        [
            "track",
            "--storage-root",
            str(tmp_path),
            "--provider",
            "bharatstock",
            "--log-scan",
            str(scan_file),
            "--output",
            "table",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert "FORWARD PAPER OBSERVATION TRACKER" in captured.out
    assert "PFC" in captured.out

    # Track status with --output json
    code = cli_main(
        [
            "track",
            "--storage-root",
            str(tmp_path),
            "--provider",
            "bharatstock",
            "--output",
            "json",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert "paper-tracking-report@v1" in captured.out


def test_close_outside_the_reported_range_is_rejected(tmp_path: Path) -> None:
    """The exit price drives the reported multiple, so it must lie inside the bar."""
    _write_session_cache(
        tmp_path,
        "INE000A01001",
        [{"session": "2026-10-12", "high": 110, "low": 100, "close": 400}],
    )

    bars, rejected = _load_retained_bars(tmp_path, "INE000A01001", "NSE")

    assert bars == {}
    assert rejected == 1


def test_non_finite_values_are_rejected(tmp_path: Path) -> None:
    _write_session_cache(
        tmp_path,
        "INE000A01001",
        [{"session": "2026-10-12", "high": "NaN", "low": 100, "close": 105}],
    )

    bars, rejected = _load_retained_bars(tmp_path, "INE000A01001", "NSE")

    assert bars == {}
    assert rejected == 1


def test_dropped_bar_does_not_become_the_next_anchor() -> None:
    """A distrusted close must not shift the band that judges later sessions."""
    bars = {
        date(2026, 10, 12): {
            "high": Decimal("110"),
            "low": Decimal("100"),
            "close": Decimal("105"),
        },
        date(2026, 10, 13): {
            "high": Decimal("130"),
            "low": Decimal("100"),
            "close": Decimal("200"),
        },
        date(2026, 10, 14): {
            "high": Decimal("104"),
            "low": Decimal("96"),
            "close": Decimal("100"),
        },
    }

    kept, dropped = _drop_implausible_moves(bars)

    assert dropped == 1
    assert date(2026, 10, 14) in kept


def test_rescan_same_event_different_price_deduplicates_and_avoids_lookahead(
    tmp_path: Path,
) -> None:
    scan_day1 = _sample_scan_result()
    scan_day1["scan_timestamp"] = "2026-10-14T15:00:00.000000Z"
    _reseal(scan_day1)
    logged1 = log_candidates_from_scan(tmp_path, scan_day1)
    assert len(logged1) == 1
    assert logged1[0]["discovery_session"] == "2026-10-14"

    # Same event_session 2026-10-12 re-scanned on 2026-10-15 at higher price
    scan_day2 = _sample_scan_result()
    scan_day2["scan_timestamp"] = "2026-10-15T15:00:00.000000Z"
    cand = scan_day2["candidates"][0]  # type: ignore[index]
    cand["candidate_summary"]["current_price_inr"] = "345.00"  # type: ignore[index]
    _reseal(scan_day2)
    logged2 = log_candidates_from_scan(tmp_path, scan_day2)
    assert len(logged2) == 1
    assert logged2[0]["trade_id"] == logged1[0]["trade_id"]
    assert logged2[0]["entry_price_inr"] == "333.25"

    # Bar on 2026-10-13 (between event_session and discovery_session) must not stop/fill trade
    _write_session_cache(
        tmp_path,
        "INE134E01011",
        [
            {"session": "2026-10-13", "high": 334, "low": 300, "close": 305},
            {"session": "2026-10-14", "high": 335, "low": 330, "close": 333.25},
            {"session": "2026-10-15", "high": 375, "low": 332, "close": 374},
        ],
    )
    report = generate_tracking_report(tmp_path, clock=lambda: _NOW)
    assert report["unique_events_count"] == 1
    trade = report["trades"][0]  # type: ignore[index]
    assert trade["status"] == "TARGET_REACHED"
    assert trade["exit_session"] == "2026-10-15"
    assert trade["net_return_multiple_r"] is not None
    assert Decimal(str(trade["net_return_multiple_r"]).rstrip("R")) < Decimal("2.00")
    assert report["unique_win_rate_percent"] == "100.0%"
    assert report["unique_profit_factor"] == "INF"


def test_pre_discovery_historical_gap_does_not_drop_post_discovery_bars(
    tmp_path: Path,
) -> None:
    """A large move months before discovery must not orphan forward tracking bars."""
    scan = _sample_scan_result()
    scan["scan_timestamp"] = "2026-11-25T15:00:00.000000Z"
    cand = scan["candidates"][0]  # type: ignore[index]
    cand["candidate_summary"]["event_session"] = "2026-11-25"  # type: ignore[index]
    _reseal(scan)
    log_candidates_from_scan(tmp_path, scan)

    _write_session_cache(
        tmp_path,
        "INE134E01011",
        [
            {"session": "2026-09-23", "high": 600, "low": 580, "close": 590},
            {"session": "2026-09-24", "high": 550, "low": 330, "close": 330},
            {"session": "2026-11-25", "high": 336, "low": 330, "close": 333.25},
            {"session": "2026-11-26", "high": 340, "low": 331, "close": 338},
        ],
    )
    report = generate_tracking_report(tmp_path, clock=lambda: _NOW)
    trade = report["trades"][0]  # type: ignore[index]
    assert trade["data_quality"]["implausible_bars"] == 0
    assert trade["sessions_held"] == 1


def test_leadership_watchlist_records_isin_and_quality_metadata(
    tmp_path: Path,
) -> None:
    scan: dict[str, object] = {
        "scan_timestamp": "2026-11-25T15:00:00.000000Z",
        "candidates": [],
        "market_regime": {
            "breadth_v2": {
                "decision_session": "2026-11-25",
                "leadership_watchlist": [
                    {
                        "symbol": "LEAD1",
                        "isin": "INE002A01018",
                        "current_price_inr": "150",
                        "atr_bounded_stop_inr": "138",
                        "setup_tier": "TIGHT_BASE_LEADER",
                        "regime_actionability": "ACTIONABLE_RECOVERY_THRUST",
                        "breakout_horizons": ["20D", "60D"],
                    }
                ],
            }
        },
    }
    logged = log_candidates_from_scan(tmp_path, scan)
    assert len(logged) == 1
    record = logged[0]
    assert record["isin"] == "INE002A01018"
    assert record["setup_tier"] == "TIGHT_BASE_LEADER"
    assert record["regime_actionability"] == "ACTIONABLE_RECOVERY_THRUST"
    assert record["breakout_horizons"] == ["20D", "60D"]

    _write_session_cache(
        tmp_path,
        "INE002A01018",
        [
            {"session": "2026-11-26", "high": 152, "low": 148, "close": 151},
        ],
    )
    report = generate_tracking_report(tmp_path, clock=lambda: _NOW)
    by_tier = cast(dict[str, dict[str, object]], report["by_setup_tier"])
    assert by_tier["TIGHT_BASE_LEADER"]["unique_events_count"] == 1
    by_regime = cast(dict[str, dict[str, object]], report["by_regime"])
    assert by_regime["ACTIONABLE_RECOVERY_THRUST"]["unique_events_count"] == 1
    assert "by_regime_actionability" not in report


def test_forward_evaluation_records_next_open_and_40d_horizon() -> None:
    trade_record: dict[str, object] = {
        "schema": RECORD_SCHEMA,
        "symbol": "PFC",
        "entry_session": "2026-10-12",
        "entry_price_inr": "333.25",
        "stop_reference_inr": "313.35",
        "risk_per_share_inr": "19.90",
        "target_2r_inr": "373.05",
        "status": "ACTIVE",
    }
    start = date(2026, 10, 13)
    bars: dict[date, dict[str, object]] = {}
    for i in range(40):
        bars[start + timedelta(days=i)] = {
            "open": Decimal("334.00") if i == 0 else Decimal("340.00"),
            "high": Decimal("341.0"),
            "low": Decimal("337.0"),
            "close": Decimal("340.0"),
        }
    updated = _evaluate_forward_trade(trade_record, bars)
    assert updated["open_next_session_entry"] == "334"
    assert updated["open_next_session_gap_r"] is not None
    assert updated["horizon_40d_r"] is not None
    assert str(updated["horizon_40d_r"]).endswith("R")


def test_horizon_40d_stops_at_an_early_invalidation() -> None:
    trade_record: dict[str, object] = {
        "schema": RECORD_SCHEMA,
        "symbol": "PFC",
        "entry_session": "2026-10-12",
        "entry_price_inr": "333.25",
        "stop_reference_inr": "313.35",
        "risk_per_share_inr": "19.90",
        "target_2r_inr": "373.05",
        "status": "ACTIVE",
    }
    start = date(2026, 10, 13)
    bars: dict[date, dict[str, object]] = {}
    for i in range(40):
        bars[start + timedelta(days=i)] = {
            "open": Decimal("333.00"),
            "high": Decimal("335.0"),
            "low": Decimal("300.0") if i == 1 else Decimal("330.0"),
            "close": Decimal("310.0") if i == 1 else Decimal("334.0"),
        }
    updated = _evaluate_forward_trade(trade_record, bars)
    horizon = Decimal(str(updated["horizon_40d_r"]).rstrip("R"))
    expected = (Decimal("310.0") - Decimal("333.25")) / Decimal("19.90")
    expected -= (Decimal("0.0025") * Decimal("333.25")) / Decimal("19.90")
    assert abs(horizon - expected) < Decimal("0.02")


def test_leadership_watchlist_is_logged_and_separated_by_source(tmp_path: Path) -> None:
    pq_path = (
        tmp_path
        / "adjusted_daily"
        / "provider=bharatstock"
        / "year=2026"
        / "lead.parquet"
    )
    pq_path.parent.mkdir(parents=True, exist_ok=True)
    cast(Any, pq).write_table(
        cast(Any, pa).Table.from_pylist(
            [
                {
                    "symbol": "LEAD1",
                    "session": date(2026, 11, 25),
                    "open": 148.0,
                    "high": 151.0,
                    "low": 147.0,
                    "close": 150.0,
                },
                {
                    "symbol": "LEAD1",
                    "session": date(2026, 11, 26),
                    "open": 150.0,
                    "high": 176.0,
                    "low": 149.0,
                    "close": 174.0,
                },
            ]
        ),
        pq_path,
    )

    scan: dict[str, object] = {
        "scan_timestamp": "2026-11-25T15:00:00.000000Z",
        "candidates": [],
        "market_regime": {
            "breadth_v2": {
                "decision_session": "2026-11-25",
                "leadership_watchlist": [
                    {
                        "symbol": "LEAD1",
                        "current_price_inr": "150",
                        "atr_bounded_stop_inr": "138",
                    }
                ],
            }
        },
    }
    logged = log_candidates_from_scan(tmp_path, scan)
    assert len(logged) == 1
    assert logged[0]["setup_source"] == "LEADERSHIP_20D_BO"

    report = generate_tracking_report(tmp_path, clock=lambda: _NOW)
    assert report["unique_events_count"] == 1
    trade = report["trades"][0]  # type: ignore[index]
    assert trade["status"] == "TARGET_REACHED"
    by_source = cast(dict[str, dict[str, object]], report["by_source"])
    assert by_source["LEADERSHIP_20D_BO"]["unique_events_count"] == 1
    assert by_source["LEADERSHIP_20D_BO"]["win_rate_percent"] == "100.0%"


def test_adjusted_bars_are_provider_scoped(tmp_path: Path) -> None:
    for provider, close in (("bharatstock", 100.0), ("nse-bhavcopy", 200.0)):
        directory = tmp_path / "adjusted_daily" / f"provider={provider}"
        directory.mkdir(parents=True)
        cast(Any, pq).write_table(
            cast(Any, pa).Table.from_pylist(
                [
                    {
                        "symbol": "AAA",
                        "session": date(2026, 10, 12),
                        "high": close + 1,
                        "low": close - 1,
                        "close": close,
                    }
                ]
            ),
            directory / "part.parquet",
        )

    bharatstock = _load_adjusted_bars_for_symbol(tmp_path, "AAA")
    nse = _load_adjusted_bars_for_symbol(tmp_path, "AAA", provider="nse-bhavcopy")

    assert bharatstock[date(2026, 10, 12)]["close"] == Decimal("100.0")
    assert nse[date(2026, 10, 12)]["close"] == Decimal("200.0")


def test_nse_session_cache_reader_does_not_borrow_bharatstock_rows(
    tmp_path: Path,
) -> None:
    _write_session_cache(
        tmp_path,
        "INE000A01001",
        [{"session": "2026-10-12", "high": 110, "low": 90, "close": 105}],
    )

    bars, rejected = _load_retained_bars(
        tmp_path, "INE000A01001", "NSE", provider="nse-bhavcopy"
    )

    assert bars == {}
    assert rejected == 0


def test_update_paper_trades_nse_provider_reads_the_matching_store(
    tmp_path: Path,
) -> None:
    logged = log_candidates_from_scan(
        tmp_path, _sample_scan_result(), provider="nse-bhavcopy"
    )
    assert logged[0]["price_provider"] == "nse-bhavcopy"
    directory = tmp_path / "adjusted_daily" / "provider=nse-bhavcopy"
    directory.mkdir(parents=True)
    cast(Any, pq).write_table(
        cast(Any, pa).Table.from_pylist(
            [
                {
                    "symbol": "PFC",
                    "session": date(2026, 10, 19),
                    "high": 340.0,
                    "low": 330.0,
                    "close": 335.0,
                },
                {
                    "symbol": "PFC",
                    "session": date(2026, 10, 20),
                    "high": 342.0,
                    "low": 331.0,
                    "close": 336.0,
                },
            ]
        ),
        directory / "part.parquet",
    )

    updated = update_paper_trades(tmp_path, provider="nse-bhavcopy")

    assert len(updated) == 1
    assert updated[0]["sessions_held"] == 2
    assert updated[0]["data_quality"] == {
        "unreadable_records": 0,
        "implausible_bars": 0,
    }


def test_update_paper_trades_rejects_an_unknown_provider(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unsupported provider"):
        update_paper_trades(tmp_path, provider="upstox")


def test_update_paper_trades_keeps_each_records_own_provider(tmp_path: Path) -> None:
    logged = log_candidates_from_scan(tmp_path, _sample_scan_result())
    assert logged[0]["price_provider"] == "bharatstock"
    directory = tmp_path / "adjusted_daily" / "provider=nse-bhavcopy"
    directory.mkdir(parents=True)
    cast(Any, pq).write_table(
        cast(Any, pa).Table.from_pylist(
            [
                {
                    "symbol": "PFC",
                    "session": date(2026, 10, 19),
                    "high": 340.0,
                    "low": 330.0,
                    "close": 335.0,
                }
            ]
        ),
        directory / "part.parquet",
    )

    updated = update_paper_trades(tmp_path, provider="nse-bhavcopy")

    assert updated[0]["sessions_held"] == 0
    assert updated[0]["data_quality"] == {
        "unreadable_records": 0,
        "implausible_bars": 0,
    }


def test_log_candidates_rejects_an_unknown_price_provider(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unsupported price provider"):
        log_candidates_from_scan(tmp_path, _sample_scan_result(), provider="upstox")


def test_update_paper_trades_skips_an_unknown_record_provider(tmp_path: Path) -> None:
    logged = log_candidates_from_scan(tmp_path, _sample_scan_result())
    trade_id = str(logged[0]["trade_id"])
    path = tmp_path / "paper-observations-v1" / f"{trade_id}.json"
    record = json.loads(path.read_text())
    record["price_provider"] = "upstox"
    path.write_text(json.dumps(record))

    updated = update_paper_trades(tmp_path, provider="nse-bhavcopy")

    assert updated[0]["price_provider"] == "upstox"
    assert "data_quality" not in updated[0]


def test_log_candidates_rejects_a_relative_storage_root() -> None:
    with pytest.raises(ValueError, match="invalid storage root"):
        log_candidates_from_scan(Path("relative"), _sample_scan_result())


def test_log_candidates_accepts_the_envelope_shape(tmp_path: Path) -> None:
    logged = log_candidates_from_scan(tmp_path, {"scan": _sample_scan_result()})

    assert len(logged) == 1
    assert logged[0]["symbol"] == "PFC"


def test_same_event_can_have_provider_specific_records(tmp_path: Path) -> None:
    scan = _sample_scan_result()
    bharatstock = log_candidates_from_scan(tmp_path, scan)
    nse = log_candidates_from_scan(tmp_path, scan, provider="nse-bhavcopy")

    assert len(bharatstock) == 1
    assert len(nse) == 1
    assert bharatstock[0]["trade_id"] != nse[0]["trade_id"]
    assert bharatstock[0]["price_provider"] == "bharatstock"
    assert nse[0]["price_provider"] == "nse-bhavcopy"


def test_tracking_report_is_provider_scoped(tmp_path: Path) -> None:
    scan = _sample_scan_result()
    log_candidates_from_scan(tmp_path, scan)
    log_candidates_from_scan(tmp_path, scan, provider="nse-bhavcopy")

    nse = generate_tracking_report(
        tmp_path, clock=lambda: _NOW, provider="nse-bhavcopy"
    )
    bharatstock = generate_tracking_report(
        tmp_path, clock=lambda: _NOW, provider="bharatstock"
    )

    assert nse["provider"] == "nse-bhavcopy"
    assert nse["total_tracked_trades"] == 1
    assert nse["trades"][0]["price_provider"] == "nse-bhavcopy"
    assert bharatstock["provider"] == "bharatstock"
    assert bharatstock["total_tracked_trades"] == 1
    assert bharatstock["trades"][0]["price_provider"] == "bharatstock"


def test_cli_track_requires_an_explicit_provider(tmp_path: Path) -> None:
    code = cli_main(["track", "--storage-root", str(tmp_path), "--output", "json"])

    assert code == 2


def test_load_adjusted_bars_for_symbol_applies_source_adjustment_factor(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "adjusted_daily" / "provider=nse-bhavcopy" / "req=sample"
    directory.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "symbol": ["TATASTEEL", "TATASTEEL", "OTHER"],
                "session": [date(2026, 10, 12), date(2026, 10, 13), date(2026, 10, 12)],
                "high": [1050.0, 105.0, 50.0],
                "low": [980.0, 99.0, 48.0],
                "close": [1020.0, 103.0, 49.0],
                "source_adjustment_factor": ["0.1", "bad", None],
            }
        ),
        directory / "data.parquet",
    )
    pq.write_table(
        pa.table(
            {
                "symbol": ["OTHER"],
                "session": [date(2026, 10, 12)],
                "high": [50.0],
                "low": [48.0],
                "close": [49.0],
                "source_adjustment_factor": ["-1"],
            }
        ),
        directory / "other.parquet",
    )
    bars = _load_adjusted_bars_for_symbol(
        tmp_path, "TATASTEEL", provider="nse-bhavcopy"
    )
    bar = bars[date(2026, 10, 12)]
    assert bar["high"] == Decimal("105.0")
    assert bar["low"] == Decimal("98.0")
    assert bar["close"] == Decimal("102.0")
    assert bars[date(2026, 10, 13)]["close"] == Decimal("103.0")
    assert _load_adjusted_bars_for_symbol(tmp_path / "missing", "TATASTEEL") == {}
