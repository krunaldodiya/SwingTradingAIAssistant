# ruff: noqa: S101, S105, S106
from __future__ import annotations

import copy
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client

from research_browser import jobs
from research_browser.evaluation_source import (
    BACKTEST_CASH_MAX,
    BACKTEST_CASH_MIN,
    BACKTEST_CASH_PRESETS,
    BACKTEST_MAX_PROFILES,
    BACKTEST_PROFILES,
    load_backtest_performance_suite,
    load_backtest_report,
    load_paper_report,
    validate_backtest_performance_report,
    validate_backtest_performance_suite,
)
from research_browser.intelligence_source import (
    load_intelligence_snapshot,
    load_monitoring_snapshot,
)
from research_browser.models import ResearchJob
from research_browser.portfolio_source import load_portfolio_snapshot
from research_browser.tests.test_jobs_7c2 import FakeQueue

pytestmark = pytest.mark.django_db

PASSWORD = "ValidPass-7DEF-Test!"
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"

_ENGINE_METRIC_KEYS = (
    "starting_capital_inr",
    "ending_capital_inr",
    "net_profit_inr",
    "total_return_pct",
    "cagr_pct",
    "partial_period",
    "evaluation_sessions",
    "calendar_days_inclusive",
    "max_drawdown_pct",
    "max_drawdown_inr",
    "drawdown_peak_date",
    "drawdown_trough_date",
    "drawdown_peak_is_initial_capital",
    "drawdown_recovered",
    "drawdown_recovery_date",
    "drawdown_peak_to_trough_sessions",
    "drawdown_trough_to_recovery_sessions",
    "drawdown_peak_to_recovery_sessions",
    "top_drawdown_episodes",
    "annualized_volatility_pct",
    "ulcer_index_pct",
    "worst_day_return_pct",
    "worst_month_return_pct",
    "cvar_95_daily_pct",
    "sharpe_ratio",
    "sortino_ratio",
    "calmar_ratio",
    "longest_losing_streak_days",
    "longest_losing_streak_months",
    "sessions_with_exposure",
    "time_in_market_pct",
    "mean_exposure_pct",
    "median_exposure_pct",
    "minimum_exposure_pct",
    "maximum_exposure_pct",
    "mean_idle_cash_pct",
    "fees_inr",
    "turnover_inr",
    "open_positions",
    "fills",
    "closed_trades",
    "winning_trades",
    "losing_trades",
    "breakeven_trades",
    "win_rate_pct",
    "average_winning_trade_inr",
    "average_losing_trade_inr",
    "median_winning_trade_inr",
    "median_losing_trade_inr",
    "payoff_ratio",
    "profit_factor",
    "largest_winning_trade_inr",
    "largest_losing_trade_inr",
    "expectancy_per_trade_inr",
    "average_winning_trade_r",
    "average_losing_trade_r",
    "median_winning_trade_r",
    "median_losing_trade_r",
    "payoff_ratio_r",
    "profit_factor_r",
    "largest_winning_trade_r",
    "largest_losing_trade_r",
    "expectancy_r",
    "total_net_r",
    "max_drawdown_r",
    "net_r_to_max_drawdown_r",
    "longest_losing_streak_trades",
    "longest_winning_streak_trades",
    "average_holding_sessions",
    "median_holding_sessions",
)
_ENGINE_BENCHMARK_FIELDS = (
    "benchmark_total_return_pct",
    "matched_strategy_total_return_pct",
    "benchmark_cagr_pct",
    "matched_strategy_cagr_pct",
    "excess_total_return_pp",
    "excess_cagr_pp",
    "paired_return_count",
    "alpha_annualized_pct",
    "beta",
    "alpha_t_stat",
    "r_squared",
    "tracking_error_annualized_pct",
    "information_ratio",
    "up_capture_pct",
    "down_capture_pct",
    "up_capture_days",
    "down_capture_days",
    "static_exposure_matched_passive_return_pct",
    "excess_vs_static_exposure_matched_pp",
)
_PERIOD_RETURN_KEYS = {
    "period",
    "start_date",
    "end_date",
    "sessions",
    "return_pct",
    "partial_period",
}


@pytest.fixture(autouse=True)
def fake_queue(monkeypatch: pytest.MonkeyPatch) -> FakeQueue:
    queue = FakeQueue()
    monkeypatch.setattr(jobs, "_redis_client", lambda *_args, **_kwargs: queue)
    return queue


def _make_user(username: str = "owner7def") -> Any:
    return get_user_model().objects.create_user(
        username=username,
        email=f"{username}@example.test",
        password=PASSWORD,
    )


def _props(response: Any) -> dict[str, Any]:
    if response.get("X-Inertia") == "true":
        return json.loads(response.content)["props"]
    match = re.search(
        rb'<script data-page="app" type="application/json">(.*?)</script>',
        response.content,
        re.DOTALL,
    )
    assert match is not None
    return json.loads(match.group(1).decode())["props"]


def _client(username: str = "owner7def") -> tuple[Client, Any]:
    user = _make_user(username)
    client = Client()
    response = client.post(
        "/login",
        {"identifier": username, "password": PASSWORD, "next": ""},
    )
    assert response.status_code == 302
    return client, user


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _copy_fixture(source_rel: str, tmp_path: Path, name: str) -> dict[str, Any]:
    raw = json.loads((FIXTURES / source_rel).read_text(encoding="utf-8"))
    _write_json(tmp_path / name, raw)
    return raw


def test_portfolio_snapshot_fixture_parity_and_null_preservation(
    tmp_path: Path, settings: Any
) -> None:
    _copy_fixture("portfolio/portfolio.json", tmp_path, "portfolio.json")
    settings.SWING_WEB_PORTFOLIO_DIR = tmp_path
    result = load_portfolio_snapshot()
    assert result["status"] == "AVAILABLE"
    portfolio = result["portfolio"]
    assert portfolio["schema"] == "portfolio-snapshot@v1"
    assert portfolio["classification"] == "SANITIZED_SYNTHETIC_FIXTURE"
    assert portfolio["evidence_gate"]["status"] == "VERIFIED"
    assert portfolio["evidence_gate"]["issue"] == "#561"
    strategy = portfolio["strategy_holdings"]
    assert len(strategy) == 3
    withheld = next(row for row in strategy if row["symbol"] == "ORBITPHARM")
    assert withheld["quantity"] is None
    assert withheld["quantity_status"] == "WITHHELD"
    assert withheld["gate_status"] == "BLOCKED"
    external = portfolio["external_holdings"]
    assert external[0]["managed_by"] == "EXTERNAL"
    assert external[0]["ownership"] == "EXTERNAL"
    assert external[1]["quantity"] is None
    assert portfolio["commitments"][0]["kind"] == "GTT"
    assert portfolio["commitments"][1]["quantity"] is None
    assert all(row["quantity"] is None for row in portfolio["withheld_quantities"])
    assert portfolio["stock_blockers"][0]["reason_code"] == "PHASE1_GATE_BLOCKED"


def test_portfolio_routes_and_redaction_nulls(tmp_path: Path, settings: Any) -> None:
    raw = _copy_fixture("portfolio/portfolio.json", tmp_path, "portfolio.json")
    raw["strategy_holdings"][0]["blockers"] = []
    raw["strategy_holdings"][2]["blockers"] = ["PHASE1_GATE_BLOCKED"]
    raw["disclosure"] = (
        "Synthetic disclosure /home/alice/SwingTradingAIAssistantData/private.json"
    )
    _write_json(tmp_path / "portfolio.json", raw)
    settings.SWING_WEB_PORTFOLIO_DIR = tmp_path
    client, _ = _client()
    api = client.get("/api/portfolio")
    assert api.status_code == 200
    payload = api.json()
    assert payload["status"] == "AVAILABLE"
    assert payload["portfolio"]["strategy_holdings"][2]["quantity"] is None
    assert "/home/" not in api.content.decode()
    assert "alice" not in api.content.decode()
    assert "[redacted-path]" in payload["portfolio"]["disclosure"]
    page = client.get("/portfolio/")
    assert page.status_code == 200
    assert "encryptHistory" in page.content.decode()
    assert "/home/" not in page.content.decode()

    anonymous = Client()
    assert anonymous.get("/portfolio/").status_code == 302
    assert anonymous.get("/portfolio/", HTTP_X_INERTIA="true").status_code == 401
    assert anonymous.get("/api/portfolio").status_code == 401
    assert client.post("/portfolio/").status_code == 405
    assert client.post("/api/portfolio").status_code == 405
    assert client.put("/api/portfolio").status_code == 405
    assert api["Cache-Control"].startswith("no-store")
    assert api["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in api["Content-Security-Policy"]
    assert client.get("/portfolio/")["X-Content-Type-Options"] == "nosniff"


def test_snapshot_adapters_reject_fifo_nonfinite_duplicate_and_redact(
    tmp_path: Path, settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.SWING_WEB_PORTFOLIO_DIR = tmp_path
    settings.SWING_WEB_EVALUATION_DIR = tmp_path
    settings.SWING_WEB_INTELLIGENCE_DIR = tmp_path
    mkfifo = getattr(os, "mkfifo", None)
    if mkfifo is not None:
        try:
            mkfifo(tmp_path / "portfolio.json")
        except OSError:
            mkfifo = None
    if mkfifo is not None:
        results: list[Any] = []
        started = time.monotonic()
        worker = threading.Thread(
            target=lambda: results.append(load_portfolio_snapshot()), daemon=True
        )
        worker.start()
        worker.join(2.0)
        elapsed = time.monotonic() - started
        if worker.is_alive():
            try:
                writer = os.open(
                    tmp_path / "portfolio.json",
                    os.O_WRONLY | getattr(os, "O_NONBLOCK", 0),
                )
            except OSError:
                pass
            else:
                os.close(writer)
            worker.join(1.0)
        assert not worker.is_alive()
        assert elapsed < 2.0
        assert results == [
            {
                "status": "UNAVAILABLE",
                "reason": "MALFORMED_PORTFOLIO_SNAPSHOT",
                "portfolio": None,
            }
        ]
        (tmp_path / "portfolio.json").unlink()

    for filename, loader, malformed_reason in (
        ("portfolio.json", load_portfolio_snapshot, "MALFORMED_PORTFOLIO_SNAPSHOT"),
        ("backtest.json", load_backtest_report, "MALFORMED_BACKTEST_REPORT"),
        (
            "backtest-performance.json",
            load_backtest_performance_suite,
            "MALFORMED_BACKTEST_REPORT",
        ),
        ("paper.json", load_paper_report, "MALFORMED_PAPER_REPORT"),
        (
            "intelligence.json",
            load_intelligence_snapshot,
            "MALFORMED_INTELLIGENCE_SNAPSHOT",
        ),
        ("monitoring.json", load_monitoring_snapshot, "MALFORMED_MONITORING_SNAPSHOT"),
    ):
        for body in (
            '{"a":1,"a":2}',
            '{"schema":"portfolio-snapshot@v1","x":1e999}',
            '{"schema":"portfolio-snapshot@v1","x":NaN}',
            "{broken",
            "[]",
        ):
            (tmp_path / filename).write_text(body, encoding="utf-8")
            result = loader()
            assert result["status"] == "UNAVAILABLE", (filename, body)
            assert result["reason"] in {
                malformed_reason,
                "MALFORMED_PORTFOLIO_SNAPSHOT",
                "MALFORMED_BACKTEST_REPORT",
                "MALFORMED_PAPER_REPORT",
                "MALFORMED_INTELLIGENCE_SNAPSHOT",
                "MALFORMED_MONITORING_SNAPSHOT",
            }
            assert "1e999" not in json.dumps(result)
            assert "NaN" not in json.dumps(result)
        (tmp_path / filename).unlink()

    missing = load_portfolio_snapshot()
    assert missing == {
        "status": "UNAVAILABLE",
        "reason": "NO_RETAINED_PORTFOLIO",
        "portfolio": None,
    }
    assert load_backtest_report()["reason"] == "NO_RETAINED_BACKTEST_REPORT"
    assert load_backtest_performance_suite()["reason"] == "NO_RETAINED_BACKTEST_REPORT"
    assert load_paper_report()["reason"] == "NO_RETAINED_PAPER_REPORT"
    intel = load_intelligence_snapshot()
    assert intel["status"] == "UNAVAILABLE"
    assert intel["reason"] == "NO_RETAINED_INTELLIGENCE"
    assert {gate["status"] for gate in intel["gates"]} == {"UNAVAILABLE"}
    assert {gate["qualification"] for gate in intel["gates"]} == {"#571", "#567"}
    monitoring = load_monitoring_snapshot()
    assert monitoring["reason"] == "NO_RETAINED_MONITORING"
    assert monitoring["gates"][0]["qualification"] == "#567"
    assert monitoring["gates"][0]["status"] == "UNAVAILABLE"
    assert tmp_path.exists()


def test_evaluation_fixture_parity_and_paper_backtest_separation() -> None:
    backtest = load_backtest_report()
    paper = load_paper_report()
    assert backtest["status"] == "AVAILABLE"
    assert paper["status"] == "AVAILABLE"
    report = backtest["report"]
    assert report["schema"] == "backtest-report@v1"
    assert report["classification"] == "SANITIZED_SYNTHETIC_FIXTURE"
    assert report["metrics"]["recovery_days"] is None
    assert report["monthly_returns"][0]["partial"] is True
    assert report["annual_returns"][0]["partial"] is True
    assert report["open_positions"][0]["market_price_inr"] is None
    assert report["trades"][0]["symbol"] == "NORTHSTAR"
    assert set(report["metrics"]) == {
        "net_return_percent",
        "cagr_percent",
        "win_rate_percent",
        "trade_count",
        "winning_trades",
        "losing_trades",
        "profit_factor",
        "max_winning_streak",
        "max_losing_streak",
        "max_drawdown_percent",
        "recovery_days",
        "fees_inr",
        "turnover_inr",
        "invested_capital_inr",
        "benchmark_return_percent",
    }
    paper_report = paper["report"]
    assert paper_report["schema"] == "paper-report@v1"
    assert paper_report["promotion_status"] == "NONE"
    assert {row["profile"] for row in paper_report["profiles"]} == {
        "BASELINE_R4",
        "GATE_RANK_NOVOL_PLUS_RETAIN",
        "NOVOL15_CLENOW10_BREADTH42_CAP30",
        "NOVOL15_CL10_WEEKLY3D_B42C30",
    }
    assert all(row["promotion"] == "NONE" for row in paper_report["profiles"])
    assert any(
        row["metrics"]["net_return_percent"] is None for row in paper_report["profiles"]
    )
    assert "paper" in paper_report["schema"]
    assert report["schema"] != paper_report["schema"]


def _canonical_period_returns() -> dict[str, list[dict[str, Any]]]:
    return {
        "monthly_returns": [
            {
                "period": "2025-01",
                "start_date": "2025-01-15",
                "end_date": "2025-01-31",
                "sessions": 2,
                "return_pct": 2.885303,
                "partial_period": True,
            },
            {
                "period": "2025-02",
                "start_date": "2025-02-14",
                "end_date": "2025-02-28",
                "sessions": 2,
                "return_pct": 3.211962,
                "partial_period": False,
            },
        ],
        "annual_returns": [
            {
                "period": "2025",
                "start_date": "2025-01-15",
                "end_date": "2025-12-31",
                "sessions": 24,
                "return_pct": 9.520413,
                "partial_period": True,
            }
        ],
    }


def _canonical_benchmark_block(status: str) -> dict[str, Any]:
    block: dict[str, Any] = {
        "status": status,
        "reason": None if status == "AVAILABLE" else "BENCHMARK_UNAVAILABLE",
        "metadata": None,
    }
    if status == "AVAILABLE":
        block["metadata"] = {
            "benchmark_id": "NIFTY_500_TRI",
            "source": "synthetic test fixture",
            "sha256": "b" * 64,
            "basis": "TOTAL_RETURN",
            "portfolio_basis": "PRICE_RETURN_EXCLUDING_CASH_DIVIDENDS",
        }
        values: dict[str, Any] = {
            "benchmark_total_return_pct": 8.5,
            "matched_strategy_total_return_pct": 10.0,
            "benchmark_cagr_pct": 6.1,
            "matched_strategy_cagr_pct": 7.2,
            "excess_total_return_pp": 1.5,
            "excess_cagr_pp": 1.1,
            "paired_return_count": 47,
            "alpha_annualized_pct": 1.23,
            "beta": 0.91,
            "alpha_t_stat": 1.7,
            "r_squared": 0.82,
            "tracking_error_annualized_pct": 4.2,
            "information_ratio": 0.55,
            "up_capture_pct": 104.0,
            "down_capture_pct": 96.0,
            "up_capture_days": 25,
            "down_capture_days": 22,
            "static_exposure_matched_passive_return_pct": 6.4,
            "excess_vs_static_exposure_matched_pp": 3.6,
        }
    else:
        values = dict.fromkeys(_ENGINE_BENCHMARK_FIELDS)
    for field in _ENGINE_BENCHMARK_FIELDS:
        block[field] = values[field]
    return block


def test_canonical_backtest_performance_suite_fixture_shape() -> None:
    loaded = load_backtest_performance_suite()
    assert loaded["status"] == "AVAILABLE"
    suite = loaded["suite"]
    assert suite["schema"] == "backtest-performance-suite@v1"
    assert suite["synthetic"] is True
    reports = suite["reports"]
    assert [item["profile"] for item in reports] == list(BACKTEST_PROFILES)
    assert "swing-growth-v5" not in " ".join(BACKTEST_PROFILES)
    assert "swing-growth-v5" not in json.dumps(suite).lower()
    for report in reports:
        assert report["schema"] == "backtest-performance@v1"
        assert report["synthetic"] is True
        assert report["classification"] == "SANITIZED_SYNTHETIC_FIXTURE"
        assert report["scope"] == "ACCOUNT"
        assert report["status"] == "COMPLETE"
        assert report["monthly_drawdowns"]
        first_dd = report["monthly_drawdowns"][0]
        assert set(first_dd) == {
            "month",
            "peak_date",
            "trough_date",
            "recovery_date",
            "peak_to_trough_drawdown_pct",
            "end_of_month_drawdown_pct",
            "partial",
            "evaluated_sessions",
        }
        assert first_dd["peak_to_trough_drawdown_pct"] <= 0
        assert first_dd["end_of_month_drawdown_pct"] <= 0
        metrics = report["metrics"]
        assert set(metrics) == set(_ENGINE_METRIC_KEYS)
        assert "positive_years" not in metrics
        assert isinstance(metrics["top_drawdown_episodes"], list)
        for key in (
            "cagr_pct",
            "total_return_pct",
            "max_drawdown_pct",
            "drawdown_peak_to_recovery_sessions",
            "win_rate_pct",
            "profit_factor",
            "expectancy_per_trade_inr",
            "calmar_ratio",
            "sharpe_ratio",
            "sortino_ratio",
            "turnover_inr",
            "fees_inr",
            "mean_exposure_pct",
            "median_exposure_pct",
            "minimum_exposure_pct",
            "maximum_exposure_pct",
            "time_in_market_pct",
        ):
            assert key in metrics
        benchmark = report["benchmark_relative"]
        assert set(benchmark) == {
            "status",
            "reason",
            "metadata",
            *_ENGINE_BENCHMARK_FIELDS,
        }
        assert benchmark["status"] == "UNAVAILABLE"
        assert benchmark["reason"] == "BENCHMARK_UNAVAILABLE"
        assert benchmark["metadata"] is None
        assert all(benchmark[field] is None for field in _ENGINE_BENCHMARK_FIELDS)
        assert report["benchmark_unavailable_reason"] == "BENCHMARK_UNAVAILABLE"
        assert report["unavailable"]["benchmark_relative.alpha_annualized_pct"] == [
            "BENCHMARK_UNAVAILABLE"
        ]
        assert report["provenance"]["day_count_convention"]
        assert report["provenance"]["risk_free"]["basis"] == (
            "scalar_annual_rate_converted_to_daily"
        )
        for section in ("monthly_returns", "annual_returns"):
            rows = report["period_returns"][section]
            assert rows
            assert all(set(row) == _PERIOD_RETURN_KEYS for row in rows)
            assert all(row["start_date"] <= row["end_date"] for row in rows)
        assert report["synthetic"] is True
        assert len(report["series"]["session_dates"]) == len(
            report["series"]["nav_inr"]
        )
    missing_zero_trade = next(
        item
        for item in reports
        if item["profile"] == "NOVOL15_CLENOW10_BREADTH42_CAP30"
    )
    assert missing_zero_trade["metrics"]["profit_factor"] is None
    assert missing_zero_trade["metrics"]["expectancy_per_trade_inr"] is None
    assert missing_zero_trade["unavailable"]["profit_factor"] == ["NO_TRADES"]
    assert missing_zero_trade["unavailable"]["expectancy_per_trade_inr"] == [
        "NO_TRADES"
    ]
    assert missing_zero_trade["unavailable"]["win_rate_pct"] == ["NO_TRADES"]
    assert validate_backtest_performance_report(reports[0]) == reports[0]
    assert validate_backtest_performance_suite(suite) == suite
    assert BACKTEST_CASH_MIN == 50_000
    assert BACKTEST_CASH_MAX == 100_000_000
    assert BACKTEST_MAX_PROFILES == 4


def test_validate_accepts_canonical_engine_period_returns_and_benchmark_blocks() -> (
    None
):
    suite = _load_fixture_json("evaluation", "backtest-performance.json")
    base = copy.deepcopy(suite["reports"][0])
    for status in ("AVAILABLE", "UNAVAILABLE"):
        payload = copy.deepcopy(base)
        payload["period_returns"] = _canonical_period_returns()
        payload["benchmark_relative"] = _canonical_benchmark_block(status)
        if status == "AVAILABLE":
            payload["benchmark_unavailable_reason"] = None
            payload["unavailable"] = {
                key: value
                for key, value in payload["unavailable"].items()
                if not key.startswith("benchmark_relative.")
            }
        else:
            payload["benchmark_unavailable_reason"] = "BENCHMARK_UNAVAILABLE"
        validated = validate_backtest_performance_report(payload)
        assert validated == payload
        assert all(
            set(row) == _PERIOD_RETURN_KEYS
            for section in ("monthly_returns", "annual_returns")
            for row in validated["period_returns"][section]
        )
        assert set(validated["benchmark_relative"]) == {
            "status",
            "reason",
            "metadata",
            *_ENGINE_BENCHMARK_FIELDS,
        }
    legacy = copy.deepcopy(base)
    legacy["period_returns"]["monthly_returns"] = [
        {"period": "2025-01", "return_percent": 2.885303, "partial": True}
    ]
    with pytest.raises(ValueError):
        validate_backtest_performance_report(legacy)
    missing_benchmark_fields = copy.deepcopy(base)
    incomplete = _canonical_benchmark_block("AVAILABLE")
    del incomplete["metadata"]
    missing_benchmark_fields["benchmark_relative"] = incomplete
    missing_benchmark_fields["benchmark_unavailable_reason"] = None
    with pytest.raises(ValueError):
        validate_backtest_performance_report(missing_benchmark_fields)
    for bad_basis in ([], {"kind": "TOTAL_RETURN"}):
        bad_payload = copy.deepcopy(base)
        bad_payload["period_returns"] = _canonical_period_returns()
        bad_bench = _canonical_benchmark_block("AVAILABLE")
        bad_bench["metadata"]["basis"] = bad_basis
        bad_payload["benchmark_relative"] = bad_bench
        bad_payload["benchmark_unavailable_reason"] = None
        bad_payload["unavailable"] = {
            k: v
            for k, v in bad_payload["unavailable"].items()
            if not k.startswith("benchmark_relative")
        }
        with pytest.raises(ValueError):
            validate_backtest_performance_report(bad_payload)

    null_daily = copy.deepcopy(base)
    null_daily["status"] = "PARTIAL"
    null_daily["series"] = None
    null_daily["metrics"]["starting_capital_inr"] = None
    null_daily["metrics"]["partial_period"] = None
    null_daily["metrics"]["evaluation_sessions"] = None
    null_daily["unavailable"] = {
        **null_daily["unavailable"],
        "starting_capital_inr": ["NO_DAILY_SERIES"],
        "partial_period": ["NO_DAILY_SERIES"],
        "evaluation_sessions": ["NO_DAILY_SERIES"],
        "series": ["NO_DAILY_SERIES"],
    }
    validated_null_daily = validate_backtest_performance_report(null_daily)
    assert validated_null_daily["status"] == "PARTIAL"
    assert validated_null_daily["series"] is None
    assert validated_null_daily["metrics"]["starting_capital_inr"] is None

    null_series_no_reason = copy.deepcopy(null_daily)
    del null_series_no_reason["unavailable"]["series"]
    with pytest.raises(ValueError):
        validate_backtest_performance_report(null_series_no_reason)


def test_backtest_operation_validation_and_job_completion(
    fake_queue: FakeQueue,
) -> None:
    user = _make_user()
    params = {
        "profiles": ["NOVOL25_RETAIN", "BASELINE_R4"],
        "from_date": "2026-01-01",
        "to_date": "2026-12-31",
        "starting_cash_inr": 1_500_000,
        "cost_bps": 25,
    }
    preview = jobs.preview_job(
        user, {"operation": "backtest_run", "parameters": params}
    )
    assert preview["provider_impact"] is False
    assert preview["requires_confirmation"] is False
    assert preview["confirmation_token"] is None
    assert preview["parameters"]["profiles"] == ["BASELINE_R4", "NOVOL25_RETAIN"]
    assert preview["parameters"]["starting_cash_inr"] == 1_500_000
    assert preview["execution_mode"] == "SANDBOXED_FIXTURE"
    job = jobs.create_job(user, {"operation": "backtest_run", "parameters": params})
    assert job.operation == "backtest_run"
    assert job.parameters["profiles"] == ["BASELINE_R4", "NOVOL25_RETAIN"]
    assert job.parameters["starting_cash_inr"] == 1_500_000
    assert job.provider_impact is False
    assert job.execution_mode == "SANDBOXED_FIXTURE"
    fake_queue.items = [str(job.id)]
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-backtest",
    )
    job.refresh_from_db()
    assert job.status == "COMPLETED"
    summary = job.result_summary
    assert summary["execution_mode"] == "SANDBOXED_FIXTURE"
    assert summary["live_engine_execution"] is False
    assert summary["live_provider_effect"] is False
    assert summary["provider_requests"] == 0
    assert summary["fixture_label"] == "SANDBOXED_FIXTURE_REPLAY"
    assert summary["report_schema"] == "backtest-performance@v1"
    assert summary["requested_parameters"]["profiles"] == [
        "BASELINE_R4",
        "NOVOL25_RETAIN",
    ]
    assert summary["requested_parameters"]["starting_cash_inr"] == 1_500_000
    assert [item["profile"] for item in summary["reports"]] == [
        "BASELINE_R4",
        "NOVOL25_RETAIN",
    ]
    for report in summary["reports"]:
        assert validate_backtest_performance_report(report) == report
        assert report["schema"] == "backtest-performance@v1"
        assert report["synthetic"] is True
        assert report["monthly_drawdowns"]
    assert summary["reports"][0]["report_id"] == "BT-PERF-SYN-BASELINE-R4"

    # Order-independent canonicalization and single profile export compatibility.
    reordered = {**params, "profiles": ["BASELINE_R4", "NOVOL25_RETAIN"]}
    duplicate_preview = jobs.preview_job(
        user, {"operation": "backtest_run", "parameters": reordered}
    )
    assert duplicate_preview["duplicate"] is True
    assert duplicate_preview["existing_job"]["id"] == str(job.id)
    with pytest.raises(jobs.JobConflict) as exc_info:
        jobs.create_job(user, {"operation": "backtest_run", "parameters": reordered})
    assert exc_info.value.code == "DUPLICATE_JOB"
    assert ResearchJob.objects.count() == 1

    assert BACKTEST_PROFILES[0] == "BASELINE_R4"
    assert "V5" not in " ".join(BACKTEST_PROFILES)
    assert "swing-growth-v5" not in " ".join(BACKTEST_PROFILES)
    assert BACKTEST_CASH_PRESETS == (1_000_000, 2_500_000)

    custom_min = {**params, "profiles": ["BASELINE_R4"], "starting_cash_inr": 50_000}
    assert (
        jobs.preview_job(user, {"operation": "backtest_run", "parameters": custom_min})[
            "parameters"
        ]["starting_cash_inr"]
        == 50_000
    )
    custom_max = {
        **params,
        "profiles": ["BASELINE_R4"],
        "starting_cash_inr": 100_000_000,
    }
    assert (
        jobs.preview_job(user, {"operation": "backtest_run", "parameters": custom_max})[
            "parameters"
        ]["starting_cash_inr"]
        == 100_000_000
    )

    for bad_params, reason in (
        ({**params, "profile": "BASELINE_R4"}, "INVALID_PARAMETERS"),
        ({**params, "profiles": []}, "INVALID_PROFILES"),
        ({**params, "profiles": "BASELINE_R4"}, "INVALID_PROFILES"),
        (
            {**params, "profiles": ["BASELINE_R4", "BASELINE_R4"]},
            "INVALID_PROFILES",
        ),
        (
            {
                **params,
                "profiles": [
                    "BASELINE_R4",
                    "GATE_RANK_NOVOL_PLUS_RETAIN",
                    "NOVOL25_RETAIN",
                    "NOVOL15_CL10_WEEKLY3D_B42C30",
                    "NOVOL15_CL10_WEEKLY5D_B42C30",
                ],
            },
            "INVALID_PROFILES",
        ),
        ({**params, "profiles": [123]}, "INVALID_PROFILES"),
        ({**params, "profiles": ["swing-growth-v5"]}, "INVALID_PROFILE"),
        ({**params, "profiles": ["V5"]}, "INVALID_PROFILE"),
        ({**params, "profiles": ["../evil"]}, "INVALID_PROFILE"),
        ({**params, "starting_cash_inr": 0}, "INVALID_STARTING_CASH"),
        ({**params, "starting_cash_inr": 49_999}, "INVALID_STARTING_CASH"),
        ({**params, "starting_cash_inr": 100_000_001}, "INVALID_STARTING_CASH"),
        ({**params, "starting_cash_inr": True}, "INVALID_STARTING_CASH"),
        ({**params, "starting_cash_inr": "12.5"}, "INVALID_STARTING_CASH"),
        ({**params, "cost_bps": -1}, "INVALID_COST_BPS"),
        ({**params, "cost_bps": 501}, "INVALID_COST_BPS"),
        ({**params, "from_date": "1999-12-31"}, "UNSUPPORTED_DATE"),
        ({**params, "to_date": "2036-01-01"}, "UNSUPPORTED_DATE"),
        ({**params, "to_date": "2026-01-01"}, "INVALID_DATE_RANGE"),
        ({**params, "from_date": "2027-01-01"}, "INVALID_DATE_RANGE"),
        (
            {
                **params,
                "from_date": "2000-01-01",
                "to_date": "2020-01-01",
            },
            "DATE_RANGE_TOO_WIDE",
        ),
        ({**params, "extra": "x"}, "INVALID_PARAMETERS"),
        ({**params, "from_date": "bad"}, "INVALID_DATE"),
        ({**params, "to_date": "2026-02-31"}, "INVALID_DATE"),
    ):
        with pytest.raises(jobs.JobValidationError) as exc:
            jobs.preview_job(
                user, {"operation": "backtest_run", "parameters": bad_params}
            )
        assert exc.value.code == reason


def test_backtest_local_engine_flag_modes_and_fail_closed_forgery(
    settings: Any, fake_queue: FakeQueue
) -> None:
    assert settings.SWING_WEB_LOCAL_BACKTEST_ENABLED is False
    assert jobs.configured_backtest_execution_mode() == "SANDBOXED_FIXTURE"
    user = _make_user()
    params = {
        "profiles": ["BASELINE_R4"],
        "from_date": "2015-01-01",
        "to_date": "2026-12-14",
        "starting_cash_inr": 1_000_000,
        "cost_bps": 25,
    }

    # Forged/manually stored LOCAL_ENGINE job while feature flag is false must
    # fail closed with no fixture fallback and no persisted result summary.
    manual = ResearchJob.objects.create(
        owner=_make_user("manual-local-engine"),
        operation="backtest_run",
        parameters=params,
        idempotency_key="d" * 64,
        execution_mode="LOCAL_ENGINE",
    )
    fake_queue.items = [str(manual.id)]
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-local-engine",
    )
    manual.refresh_from_db()
    assert manual.status == "FAILED"
    assert manual.execution_mode == "UNAVAILABLE"
    assert manual.error_code == "LOCAL_ENGINE_DISABLED"
    assert manual.result_summary == {}
    assert "fixture" in manual.error_message.lower()

    # When explicitly enabled, validated LOCAL_ENGINE preview/create are
    # allowed for wired profiles and unsupported registered profiles fail with
    # an explicit UNSUPPORTED_PROFILE validation error (HTTP 400).
    settings.SWING_WEB_LOCAL_BACKTEST_ENABLED = True
    assert jobs.configured_backtest_execution_mode() == "LOCAL_ENGINE"
    preview = jobs.preview_job(
        user, {"operation": "backtest_run", "parameters": params}
    )
    assert preview["execution_mode"] == "LOCAL_ENGINE"
    assert preview["provider_impact"] is False
    assert (
        preview["impact_preview"]["provider_effect"] == "local_engine_isolated_worker"
    )
    created = jobs.create_job(user, {"operation": "backtest_run", "parameters": params})
    assert created.execution_mode == "LOCAL_ENGINE"
    assert created.status == "QUEUED"

    unsupported = {**params, "profiles": ["NIFTY_500"]}
    with pytest.raises(jobs.JobValidationError) as exc_info:
        jobs.preview_job(user, {"operation": "backtest_run", "parameters": unsupported})
    assert exc_info.value.code == "UNSUPPORTED_PROFILE"
    client, _ = _client("local-engine-owner")
    rejected = client.post(
        "/api/jobs/preview",
        data=json.dumps({"operation": "backtest_run", "parameters": unsupported}),
        content_type="application/json",
    )
    assert rejected.status_code == 400
    assert rejected.json()["reason"] == "UNSUPPORTED_PROFILE"

    # Slice 1 local domain rejects non-canonical window/capital/cost with
    # explicit actionable validation errors (never an opaque worker failure).
    for bad_params, expected_message in (
        (
            {**params, "from_date": "2025-01-01", "to_date": "2026-12-31"},
            "LOCAL_ENGINE in this build supports from_date 2015-01-01 and to_date 2026-12-14.",
        ),
        (
            {**params, "starting_cash_inr": 2_500_000},
            "LOCAL_ENGINE in this build supports starting_cash_inr 1000000.",
        ),
        (
            {**params, "cost_bps": 30},
            "LOCAL_ENGINE supports cost_bps 25 or 50.",
        ),
    ):
        with pytest.raises(jobs.JobValidationError) as exc_info:
            jobs.preview_job(
                user, {"operation": "backtest_run", "parameters": bad_params}
            )
        assert exc_info.value.code == "INVALID_PARAMETERS"
        assert exc_info.value.message == expected_message

    page = client.get("/backtests/")
    props = _props(page)
    assert props["options"]["execution_mode"] == "LOCAL_ENGINE"
    assert props["options"]["local_engine_wired"] is True
    assert props["options"]["local_engine"] == {
        "from_date": "2015-01-01",
        "to_date": "2026-12-14",
        "starting_cash_inr": 1_000_000,
        "cost_bps": [25, 50],
        "profiles": [
            "BASELINE_R4",
            "GATE_RANK_NOVOL_PLUS_RETAIN",
            "NOVOL25_RETAIN",
        ],
    }
    assert len(props["options"]["profile_registry"]) == 8


def test_evaluation_routes_csv_export_and_auth(
    tmp_path: Path, settings: Any, fake_queue: FakeQueue
) -> None:
    evaluation = tmp_path / "evaluation"
    evaluation.mkdir()
    suite = json.loads(
        (FIXTURES / "evaluation" / "backtest-performance.json").read_text(
            encoding="utf-8"
        )
    )
    suite["reports"][0]["trades"][0]["entry_reason"] = "=CMD() custom reason"
    _write_json(evaluation / "backtest-performance.json", suite)
    _write_json(
        evaluation / "paper.json",
        json.loads(
            (FIXTURES / "evaluation" / "paper.json").read_text(encoding="utf-8")
        ),
    )
    settings.SWING_WEB_EVALUATION_DIR = evaluation
    client, user = _client()
    params = {
        "profiles": ["BASELINE_R4", "NOVOL25_RETAIN"],
        "from_date": "2026-01-01",
        "to_date": "2026-12-31",
        "starting_cash_inr": 1_250_000,
        "cost_bps": 25,
    }
    preview = client.post(
        "/api/jobs/preview",
        data=json.dumps({"operation": "backtest_run", "parameters": params}),
        content_type="application/json",
    )
    assert preview.status_code == 200
    assert preview.json()["provider_impact"] is False
    assert preview.json()["parameters"]["profiles"] == [
        "BASELINE_R4",
        "NOVOL25_RETAIN",
    ]
    created = client.post(
        "/api/jobs",
        data=json.dumps({"operation": "backtest_run", "parameters": params}),
        content_type="application/json",
    )
    assert created.status_code == 201
    job_id = created.json()["job"]["id"]
    fake_queue.items = [job_id]
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-route",
    )

    backtests_page = client.get("/backtests/")
    assert backtests_page.status_code == 200
    page = _props(backtests_page)
    assert page["jobs"][0]["id"] == job_id
    assert page["jobs"][0]["parameters"]["profiles"] == [
        "BASELINE_R4",
        "NOVOL25_RETAIN",
    ]
    assert page["options"]["profiles"] == list(BACKTEST_PROFILES)
    assert page["options"]["max_profiles"] == BACKTEST_MAX_PROFILES
    assert page["options"]["cash_presets"] == [1_000_000, 2_500_000]
    assert page["options"]["cash_bounds"] == {
        "min": 50_000,
        "max": 100_000_000,
    }
    assert page["options"]["date_bounds"] == {
        "min_date": "2000-01-01",
        "max_date": "2035-12-31",
        "max_span_days": 5479,
    }
    assert page["options"]["execution_mode"] == "SANDBOXED_FIXTURE"
    detail_page = client.get(f"/backtests/{job_id}/")
    assert detail_page.status_code == 200
    detail = _props(detail_page)
    assert detail["job"]["id"] == job_id
    assert len(detail["reports"]) == 2
    assert [item["profile"] for item in detail["reports"]] == [
        "BASELINE_R4",
        "NOVOL25_RETAIN",
    ]
    assert [item["profile"] for item in detail["reportRefs"]] == [
        "BASELINE_R4",
        "NOVOL25_RETAIN",
    ]
    assert detail["reports"][0]["schema"] == "backtest-performance@v1"
    assert detail["reports"][0]["synthetic"] is True
    assert detail["reports"][0]["monthly_drawdowns"]
    assert detail["reports"][0]["benchmark_relative"]["status"] == "UNAVAILABLE"
    assert (
        detail["reports"][0]["benchmark_relative"]["reason"] == "BENCHMARK_UNAVAILABLE"
    )
    assert (
        detail["reports"][0]["benchmark_unavailable_reason"] == "BENCHMARK_UNAVAILABLE"
    )
    api = client.get("/api/backtests")
    assert api.status_code == 200
    assert api.json()["status"] == "AVAILABLE"
    assert api.json()["schema"] == "backtest-performance@v1"
    assert api.json()["reports"][0]["schema"] == "backtest-performance@v1"
    assert api.json()["jobs"][0]["id"] == job_id
    api_detail = client.get(f"/api/backtests/{job_id}")
    assert api_detail.status_code == 200
    assert api_detail["Cache-Control"].startswith("no-store")
    assert api_detail["X-Content-Type-Options"] == "nosniff"
    assert api_detail.json()["status"] == "AVAILABLE"
    assert len(api_detail.json()["reports"]) == 2
    assert len(api_detail.json()["reportRefs"]) == 2
    paper_page = client.get("/paper/")
    assert paper_page.status_code == 200
    assert _props(paper_page)["paper"]["status"] == "AVAILABLE"
    assert _props(paper_page)["paper"]["report"]["promotion_status"] == "NONE"
    assert client.get("/api/paper").json()["report"]["schema"] == "paper-report@v1"
    assert "SANDBOXED_FIXTURE_REPLAY" in detail_page.content.decode()

    missing_profile_csv = client.get(f"/exports/backtest/{job_id}/")
    assert missing_profile_csv.status_code == 400
    assert missing_profile_csv.json()["reason"] == "PROFILE_REQUIRED"

    csv_response = client.get(f"/exports/backtest/{job_id}/?profile=BASELINE_R4")
    assert csv_response.status_code == 200
    assert csv_response["Content-Type"].startswith("text/csv")
    assert "attachment" in csv_response["Content-Disposition"]
    assert "BASELINE_R4" in csv_response["Content-Disposition"]
    assert csv_response["X-Content-Type-Options"] == "nosniff"
    assert csv_response["Cache-Control"].startswith("no-store")
    csv_text = csv_response.content.decode()
    assert "'=CMD() custom reason" in csv_text
    assert "trade_id,position_id,symbol" in csv_text
    assert "T-SYN-001" in csv_text

    other_profile_csv = client.get(
        f"/exports/backtest/{job_id}/?profile=NOVOL25_RETAIN"
    )
    assert other_profile_csv.status_code == 200
    assert "'=CMD() custom reason" not in other_profile_csv.content.decode()
    assert (
        other_profile_csv["Content-Disposition"] != csv_response["Content-Disposition"]
    )
    invalid_profile_csv = client.get(
        f"/exports/backtest/{job_id}/?profile=swing-growth-v5"
    )
    assert invalid_profile_csv.status_code == 400
    assert invalid_profile_csv.json()["reason"] == "INVALID_PROFILE"
    duplicate_profile_csv = client.get(
        f"/exports/backtest/{job_id}/?profile=BASELINE_R4&profile=NOVOL25_RETAIN"
    )
    assert duplicate_profile_csv.status_code == 400
    assert duplicate_profile_csv.json()["reason"] == "INVALID_PROFILE"

    other_client, _ = _client("other-7def")
    assert other_client.get(f"/backtests/{job_id}/").status_code == 404
    assert other_client.get("/api/backtests").json()["jobs"] == []
    assert other_client.get(f"/api/backtests/{job_id}").status_code == 404
    assert (
        other_client.get(f"/exports/backtest/{job_id}/?profile=BASELINE_R4").status_code
        == 404
    )
    assert client.get(f"/backtests/{job_id}/", HTTP_X_INERTIA="true").status_code == 200
    assert "encryptHistory" in detail_page.content.decode()
    assert client.get("/backtests/")["Cache-Control"].startswith("no-store")
    assert client.get("/backtests/")["X-Content-Type-Options"] == "nosniff"

    pending = ResearchJob.objects.create(
        owner=user,
        operation="backtest_run",
        parameters={
            "profiles": ["BASELINE_R4"],
            "from_date": "2026-01-01",
            "to_date": "2026-12-31",
            "starting_cash_inr": 1_000_000,
            "cost_bps": 25,
        },
        idempotency_key="e" * 64,
    )
    pending_detail = client.get(f"/api/backtests/{pending.id}")
    assert pending_detail.status_code == 409
    assert pending_detail.json()["status"] == "UNAVAILABLE"
    assert pending_detail.json()["reason"] == "BACKTEST_NOT_COMPLETED"
    completed = ResearchJob.objects.filter(pk=job_id).first()
    assert completed is not None
    completed.result_summary = {"reports": []}
    completed.save(update_fields=["result_summary", "updated_at"])
    malformed_detail = client.get(f"/api/backtests/{job_id}")
    assert malformed_detail.status_code == 503
    assert malformed_detail.json()["reason"] == "BACKTEST_REPORT_NOT_RETAINED"

    anonymous = Client()
    for page_path, api_path in (
        ("/backtests/", "/api/backtests"),
        ("/paper/", "/api/paper"),
        ("/portfolio/", "/api/portfolio"),
        ("/intelligence/", "/api/intelligence"),
        ("/monitoring/", "/api/monitoring"),
    ):
        assert anonymous.get(page_path).status_code == 302
        assert anonymous.get(page_path, HTTP_X_INERTIA="true").status_code == 401
        assert anonymous.get(api_path).status_code == 401
        assert anonymous.post(page_path).status_code == 302
        assert anonymous.post(api_path).status_code == 401
        assert client.post(page_path).status_code == 405
        assert client.post(api_path).status_code == 405
    assert client.post(f"/api/backtests/{job_id}").status_code == 405
    assert anonymous.get(f"/api/backtests/{job_id}").status_code == 401
    assert client.post(f"/exports/backtest/{job_id}/").status_code == 405
    assert client.delete("/api/jobs").status_code == 405


def test_intelligence_and_monitoring_qualified_filtering(
    tmp_path: Path, settings: Any
) -> None:
    directory = tmp_path / "intelligence"
    directory.mkdir()
    intelligence = json.loads(
        (FIXTURES / "intelligence" / "intelligence.json").read_text(encoding="utf-8")
    )
    intelligence["gates"][0]["status"] = "QUALIFIED"
    intelligence["gates"][0]["reason_code"] = "PHASE5_QUALIFIED"
    intelligence["evidence"] = [
        {
            "id": "EV-1",
            "capability": "events_news_conditions",
            "title": "Qualified synthetic evidence",
            "summary": "Dated evidence qualified for display.",
            "observed_at": "2026-12-28T05:00:00.000000Z",
            "source_label": "Sanitized fixture",
            "qualified": True,
        },
        {
            "id": "EV-2",
            "capability": "events_news_conditions",
            "title": "Unqualified hidden evidence",
            "summary": "Must not display.",
            "observed_at": "2026-12-28T05:00:00.000000Z",
            "source_label": "Sanitized fixture",
            "qualified": False,
        },
        {
            "id": "EV-3",
            "capability": "regime_signal_decay_monitoring",
            "title": "Gate-blocked evidence",
            "summary": "Must not display while #567 is unavailable.",
            "observed_at": "2026-12-28T05:00:00.000000Z",
            "source_label": "Sanitized fixture",
            "qualified": True,
        },
    ]
    intelligence["alternative_explanations"] = [
        {
            "id": "ALT-1",
            "capability": "events_news_conditions",
            "topic": "Alternative explanation",
            "explanation": "Consider an alternative explanation.",
            "evidence_refs": ["EV-1"],
            "qualified": True,
        }
    ]
    intelligence["alerts"] = [
        {
            "id": "AL-1",
            "severity": "WARNING",
            "title": "Qualified alert",
            "detail": "Dated alert detail.",
            "observed_at": "2026-12-28T05:00:00.000000Z",
            "capability": "events_news_conditions",
            "qualified": True,
        }
    ]
    _write_json(directory / "intelligence.json", intelligence)
    monitoring = json.loads(
        (FIXTURES / "intelligence" / "monitoring.json").read_text(encoding="utf-8")
    )
    monitoring["statuses"] = [
        {
            "id": "MON-1",
            "name": "Signal decay desk check",
            "status": "STALE",
            "observed_at": "2026-12-28T05:00:00.000000Z",
            "detail": "Unqualified fixture status withheld.",
            "qualified": True,
        }
    ]
    _write_json(directory / "monitoring.json", monitoring)
    settings.SWING_WEB_INTELLIGENCE_DIR = directory

    loaded = load_intelligence_snapshot()
    assert loaded["status"] == "AVAILABLE"
    snapshot = loaded["snapshot"]
    assert [item["id"] for item in snapshot["evidence"]] == ["EV-1"]
    assert snapshot["withheld_counts"]["evidence"] == 2
    assert snapshot["alerts"][0]["id"] == "AL-1"
    assert snapshot["gates"][0]["status"] == "QUALIFIED"
    assert snapshot["gates"][1]["status"] == "UNAVAILABLE"
    monitoring_loaded = load_monitoring_snapshot()
    assert monitoring_loaded["status"] == "AVAILABLE"
    assert monitoring_loaded["snapshot"]["statuses"] == []
    assert monitoring_loaded["snapshot"]["withheld_counts"]["statuses"] == 1
    assert monitoring_loaded["snapshot"]["gate"]["status"] == "UNAVAILABLE"

    client, _ = _client()
    intelligence_page = client.get("/intelligence/")
    assert intelligence_page.status_code == 200
    assert "Qualified synthetic evidence" in intelligence_page.content.decode()
    assert "Unqualified hidden evidence" not in intelligence_page.content.decode()
    assert "Gate-blocked evidence" not in intelligence_page.content.decode()
    assert "#571" in intelligence_page.content.decode()
    assert "#567" in intelligence_page.content.decode()
    monitoring_page = client.get("/monitoring/")
    assert monitoring_page.status_code == 200
    assert "Signal decay desk check" not in monitoring_page.content.decode()
    assert "PHASE5_QUALIFICATION_UNAVAILABLE" in monitoring_page.content.decode()
    api = client.get("/api/intelligence").json()
    assert api["status"] == "AVAILABLE"
    assert api["snapshot"]["evidence"][0]["id"] == "EV-1"
    assert (
        client.get("/api/monitoring").json()["snapshot"]["gate"]["status"]
        == "UNAVAILABLE"
    )

    (directory / "intelligence.json").write_text(
        json.dumps({**intelligence, "schema": "wrong"}), encoding="utf-8"
    )
    broken = load_intelligence_snapshot()
    assert broken["status"] == "UNAVAILABLE"
    assert broken["reason"] == "MALFORMED_INTELLIGENCE_SNAPSHOT"
    assert {gate["status"] for gate in broken["gates"]} == {"UNAVAILABLE"}


def test_phase7def_default_fixtures_have_no_qualified_items_and_public_assets_safe() -> (
    None
):
    assert load_portfolio_snapshot()["status"] == "AVAILABLE"
    assert load_backtest_report()["status"] == "AVAILABLE"
    assert load_backtest_performance_suite()["status"] == "AVAILABLE"
    assert load_paper_report()["status"] == "AVAILABLE"
    intelligence = load_intelligence_snapshot()
    assert intelligence["status"] == "AVAILABLE"
    assert intelligence["snapshot"]["evidence"] == []
    assert intelligence["snapshot"]["alerts"] == []
    assert {gate["status"] for gate in intelligence["gates"]} == {"UNAVAILABLE"}
    monitoring = load_monitoring_snapshot()
    assert monitoring["status"] == "AVAILABLE"
    assert monitoring["snapshot"]["statuses"] == []
    assert monitoring["snapshot"]["gate"]["status"] == "UNAVAILABLE"
    assert copy.deepcopy(monitoring["gates"]) == monitoring["gates"]


def _load_fixture_json(folder: str, name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / folder / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("gate_status", ["BLOCKED", "UNPROVEN", "UNAVAILABLE"])
def test_portfolio_withholds_rows_until_phase1_gate_verified(
    tmp_path: Path, settings: Any, gate_status: str
) -> None:
    raw = _load_fixture_json("portfolio", "portfolio.json")
    raw["evidence_gate"]["status"] = gate_status
    _write_json(tmp_path / "portfolio.json", raw)
    settings.SWING_WEB_PORTFOLIO_DIR = tmp_path
    loaded = load_portfolio_snapshot()
    assert loaded == {
        "status": "UNAVAILABLE",
        "reason": "PHASE1_GATE_NOT_VERIFIED",
        "portfolio": None,
    }
    client, _ = _client()
    api = client.get("/api/portfolio")
    assert api.status_code == 200
    assert api.json()["status"] == "UNAVAILABLE"
    assert api.json()["reason"] == "PHASE1_GATE_NOT_VERIFIED"
    assert api.json()["portfolio"] is None
    assert "NORTHSTAR" not in api.content.decode()
    page = client.get("/portfolio/")
    assert page.status_code == 200
    assert "PHASE1_GATE_NOT_VERIFIED" in page.content.decode()
    assert "NORTHSTAR" not in page.content.decode()


def test_non_string_enums_fail_closed_across_all_five_loaders(
    tmp_path: Path, settings: Any
) -> None:
    portfolio = _load_fixture_json("portfolio", "portfolio.json")
    portfolio["classification"] = []
    _write_json(tmp_path / "portfolio.json", portfolio)
    settings.SWING_WEB_PORTFOLIO_DIR = tmp_path
    assert load_portfolio_snapshot() == {
        "status": "UNAVAILABLE",
        "reason": "MALFORMED_PORTFOLIO_SNAPSHOT",
        "portfolio": None,
    }

    portfolio_nested = _load_fixture_json("portfolio", "portfolio.json")
    portfolio_nested["commitments"][0]["kind"] = {}
    _write_json(tmp_path / "portfolio.json", portfolio_nested)
    assert load_portfolio_snapshot()["reason"] == "MALFORMED_PORTFOLIO_SNAPSHOT"

    backtest = _load_fixture_json("evaluation", "backtest.json")
    backtest["classification"] = []
    _write_json(tmp_path / "backtest.json", backtest)
    canonical = _load_fixture_json("evaluation", "backtest-performance.json")
    canonical["reports"][0]["synthetic"] = "yes"
    _write_json(tmp_path / "backtest-performance.json", canonical)
    canonical_status = _load_fixture_json("evaluation", "backtest-performance.json")
    canonical_status["reports"][0]["status"] = ["COMPLETE"]
    canonical_class = _load_fixture_json("evaluation", "backtest-performance.json")
    canonical_class["reports"][0]["classification"] = {"kind": "synthetic"}
    paper = _load_fixture_json("evaluation", "paper.json")
    paper["profiles"][0]["status"] = {}
    _write_json(tmp_path / "paper.json", paper)
    settings.SWING_WEB_EVALUATION_DIR = tmp_path
    assert load_backtest_report()["reason"] == "MALFORMED_BACKTEST_REPORT"
    assert load_backtest_performance_suite()["reason"] == "MALFORMED_BACKTEST_REPORT"
    _write_json(tmp_path / "backtest-performance.json", canonical_status)
    assert load_backtest_performance_suite()["reason"] == "MALFORMED_BACKTEST_REPORT"
    _write_json(tmp_path / "backtest-performance.json", canonical_class)
    assert load_backtest_performance_suite()["reason"] == "MALFORMED_BACKTEST_REPORT"
    assert load_paper_report()["reason"] == "MALFORMED_PAPER_REPORT"

    intelligence = _load_fixture_json("intelligence", "intelligence.json")
    intelligence["gates"][0]["status"] = []
    _write_json(tmp_path / "intelligence.json", intelligence)
    monitoring = _load_fixture_json("intelligence", "monitoring.json")
    monitoring["classification"] = {}
    _write_json(tmp_path / "monitoring.json", monitoring)
    settings.SWING_WEB_INTELLIGENCE_DIR = tmp_path
    assert load_intelligence_snapshot()["reason"] == "MALFORMED_INTELLIGENCE_SNAPSHOT"
    assert load_monitoring_snapshot()["reason"] == "MALFORMED_MONITORING_SNAPSHOT"


def test_legacy_stored_backtest_report_remains_readable_and_exportable() -> None:
    client, user = _client("legacy-641")
    legacy = _load_fixture_json("evaluation", "backtest.json")
    job = ResearchJob.objects.create(
        owner=user,
        operation="backtest_run",
        status=ResearchJob.Status.COMPLETED,
        parameters={
            "profile": legacy["profile"],
            "from_date": "2026-11-01",
            "to_date": "2026-12-24",
            "starting_cash_inr": legacy["starting_cash_inr"],
            "cost_bps": legacy["cost_bps"],
        },
        result_summary={"report": legacy},
        idempotency_key="f" * 64,
    )

    page = client.get(f"/backtests/{job.id}/")
    assert page.status_code == 200
    props = _props(page)
    assert props["reports"] == []
    assert props["legacyReport"]["schema"] == "backtest-report@v1"
    assert props["legacyReport"]["report_id"] == legacy["report_id"]
    assert props["reportReason"] is None

    api = client.get(f"/api/backtests/{job.id}")
    assert api.status_code == 200
    assert api["Cache-Control"].startswith("no-store")
    assert api["X-Content-Type-Options"] == "nosniff"
    assert api.json()["status"] == "AVAILABLE"
    assert api.json()["schema"] == "backtest-report@v1"
    assert api.json()["report"]["report_id"] == legacy["report_id"]

    exported = client.get(f"/exports/backtest/{job.id}/")
    assert exported.status_code == 200
    assert exported["Content-Type"].startswith("text/csv")
    assert exported["Cache-Control"].startswith("no-store")
    assert exported["X-Content-Type-Options"] == "nosniff"
    assert legacy["profile"] in exported["Content-Disposition"]
    assert legacy["trades"][0]["trade_id"] in exported.content.decode()

    wrong_profile = client.get(f"/exports/backtest/{job.id}/?profile=BASELINE_R4")
    assert wrong_profile.status_code == 400
    assert wrong_profile.json()["reason"] == "INVALID_PROFILE"

    job.result_summary = {"report": {**legacy, "schema": "unknown"}}
    job.save(update_fields=["result_summary", "updated_at"])
    broken = client.get(f"/api/backtests/{job.id}")
    assert broken.status_code == 503
    assert broken.json()["reason"] == "MALFORMED_BACKTEST_REPORT"


def test_legacy_queued_single_profile_backtest_job_executes(
    fake_queue: FakeQueue,
) -> None:
    client, user = _client("legacy-queued-641")
    queued = ResearchJob.objects.create(
        owner=user,
        operation="backtest_run",
        status=ResearchJob.Status.QUEUED,
        parameters={
            "profile": "NIFTY_500",
            "from_date": "2026-11-01",
            "to_date": "2026-12-24",
            "starting_cash_inr": 1_000_000,
            "cost_bps": 25,
        },
        idempotency_key="1" * 64,
    )
    fake_queue.items = [str(queued.id)]
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-legacy",
    )
    queued.refresh_from_db()
    assert queued.status == ResearchJob.Status.COMPLETED
    assert queued.result_summary["report_schema"] == "backtest-report@v1"
    assert queued.result_summary["report"]["schema"] == "backtest-report@v1"
    api = client.get(f"/api/backtests/{queued.id}")
    assert api.status_code == 200
    assert api.json()["schema"] == "backtest-report@v1"
