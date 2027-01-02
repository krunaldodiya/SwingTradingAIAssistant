# ruff: noqa: S101, S105, S106
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from django.contrib.auth import get_user_model

from research_browser import (
    engine_benchmark,
    evaluation_source,
    job_executor,
    job_worker,
    jobs,
)
from research_browser.models import ResearchJob
from research_browser.tests.test_jobs_7c2 import FakeQueue

pytestmark = pytest.mark.django_db

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
JOB_ID = "12345678-1234-1234-1234-123456789abc"
START_DATE = "2025-01-01"
END_DATE = "2026-12-31"
CANONICAL_START = "2015-01-01"
CANONICAL_END = "2026-12-14"


@pytest.fixture(autouse=True)
def fake_queue(monkeypatch: pytest.MonkeyPatch) -> FakeQueue:
    queue = FakeQueue()
    monkeypatch.setattr(jobs, "_redis_client", lambda *_args, **_kwargs: queue)
    monkeypatch.setattr(job_executor, "LOCAL_ENGINE_RUNNER", None)
    return queue


def _make_user(username: str = "item5-owner") -> Any:
    return get_user_model().objects.create_user(
        username=username,
        email=f"{username}@example.test",
        password="ValidPass-Item5-Test!",
    )


def _suite() -> dict[str, Any]:
    return json.loads(
        (FIXTURES / "evaluation" / "backtest-performance.json").read_text(
            encoding="utf-8"
        )
    )


def _base_report(profile: str = "BASELINE_R4") -> dict[str, Any]:
    suite = _suite()
    source = (
        "NOVOL25_RETAIN"
        if profile == "NOVOL25_RETAIN"
        else "GATE_RANK_NOVOL_PLUS_RETAIN"
        if profile == "GATE_RANK_NOVOL_PLUS_RETAIN"
        else "BASELINE_R4"
    )
    report = copy.deepcopy(
        next(item for item in suite["reports"] if item["profile"] == source)
    )
    report["profile"] = profile
    return report


def _engine_report(profile: str = "BASELINE_R4") -> dict[str, Any]:
    report = _base_report(profile)
    report["classification"] = "RETAINED_ENGINE_REPORT"
    report["synthetic"] = False
    report["report_id"] = "ENG-BT-ITEM5"
    report["engine_revision"] = "local-engine-worker@v1"
    report["research_label"] = "Isolated local engine historical replay"
    report["supported_history"] = "Verified local corrected panel window"
    report["calendar"] = "NSE verified historical session calendar"
    report["accounting_policy"] = "FIFO_ADJUSTED_PRICE_DELIVERY_TARIFF"
    report["disclosure"] = (
        "Validated LOCAL_ENGINE historical replay output; research only."
    )
    return report


def _digests() -> dict[str, str]:
    return {
        "panel_sha256": "a" * 64,
        "data_sha256": "b" * 64,
        "context_sha256": "c" * 64,
    }


def _job_parameters(
    profile: str = "BASELINE_R4", *, cash: int = 1_000_000, cost: int = 25
) -> dict[str, Any]:
    return {
        "profiles": [profile],
        "from_date": START_DATE,
        "to_date": END_DATE,
        "starting_cash_inr": cash,
        "cost_bps": cost,
    }


def _canonical_job_parameters(
    profile: str = "BASELINE_R4", *, cash: int = 1_000_000, cost: int = 25
) -> dict[str, Any]:
    return {
        "profiles": [profile],
        "from_date": CANONICAL_START,
        "to_date": CANONICAL_END,
        "starting_cash_inr": cash,
        "cost_bps": cost,
    }


def _canonical_engine_report(
    profile: str = "BASELINE_R4", *, cost_bps: int = 25
) -> dict[str, Any]:
    """Minimal integrity-valid engine report inside the canonical window."""
    metric_keys = evaluation_source._BACKTEST_PERFORMANCE_METRIC_KEYS
    computed: dict[str, Any] = {
        "starting_capital_inr": 1_000_000.0,
        "ending_capital_inr": 1_000_000.0,
        "net_profit_inr": 0.0,
        "total_return_pct": 0.0,
        "cagr_pct": 0.0,
        "partial_period": True,
        "evaluation_sessions": 3,
        "calendar_days_inclusive": 5,
        "max_drawdown_pct": 0.0,
        "max_drawdown_inr": 0.0,
        "top_drawdown_episodes": [],
        "sessions_with_exposure": 0,
        "time_in_market_pct": 0.0,
        "mean_exposure_pct": 0.0,
        "median_exposure_pct": 0.0,
        "minimum_exposure_pct": 0.0,
        "maximum_exposure_pct": 0.0,
        "mean_idle_cash_pct": 100.0,
        "fees_inr": 0.0,
        "turnover_inr": 0.0,
        "open_positions": 0,
        "closed_trades": 0,
        "winning_trades": 0,
        "losing_trades": 0,
        "breakeven_trades": 0,
    }
    metrics = {key: computed.get(key) for key in metric_keys}
    unavailable = {
        key: ["SYNTHETIC_TEST_UNAVAILABLE"]
        for key in metric_keys
        if metrics[key] is None
    }
    fixture_report = _base_report("BASELINE_R4")
    return {
        "schema": evaluation_source.BACKTEST_PERFORMANCE_SCHEMA,
        "scope": "ACCOUNT",
        "status": "COMPLETE",
        "report_id": f"ENG-{profile[:16].upper()}",
        "classification": "RETAINED_ENGINE_REPORT",
        "synthetic": False,
        "generated_at": "2025-01-01T00:00:00.000000Z",
        "engine_revision": "local-engine-worker@v1",
        "profile": profile,
        "profile_version": "local-engine@v1",
        "research_label": "Isolated local engine historical replay",
        "supported_history": "Verified local corrected panel window",
        "calendar": "NSE verified historical session calendar",
        "actual_sessions": 3,
        "indicator_warmup_sessions": 0,
        "starting_cash_inr": 1_000_000,
        "cost_bps": cost_bps,
        "accounting_policy": "FIFO_ADJUSTED_PRICE_DELIVERY_TARIFF",
        "input_fingerprints": [{"name": "nav", "sha256": "a" * 64}],
        "provenance": {"metric_contract_version": "backtest-performance@v1"},
        "metrics": metrics,
        "unavailable": unavailable,
        "series": {
            "starting_capital_inr": 1_000_000.0,
            "basis": "CLOSE_MARK_TO_MARKET",
            "session_dates": ["2026-12-10", "2026-12-11", "2026-12-14"],
            "nav_inr": [1_000_000.0, 1_000_000.0, 1_000_000.0],
            "invested_inr": [0.0, 0.0, 0.0],
            "cash_inr": [1_000_000.0, 1_000_000.0, 1_000_000.0],
            "exposure_pct": [0.0, 0.0, 0.0],
            "drawdown_pct": [0.0, 0.0, 0.0],
        },
        "monthly_drawdowns": [
            {
                "month": "2026-12",
                "peak_date": "2026-12-10",
                "trough_date": "2026-12-10",
                "recovery_date": "2026-12-10",
                "peak_to_trough_drawdown_pct": 0.0,
                "end_of_month_drawdown_pct": 0.0,
                "partial": True,
                "evaluated_sessions": 3,
            }
        ],
        "benchmark_relative": copy.deepcopy(fixture_report["benchmark_relative"]),
        "benchmark_unavailable_reason": fixture_report["benchmark_unavailable_reason"],
        "period_returns": {"monthly_returns": [], "annual_returns": []},
        "regime_breakdown": [],
        "trades": [],
        "open_positions": [],
        "unfilled_signals": [],
        "disclosure": (
            "Validated LOCAL_ENGINE historical replay output; research only, "
            "not investment advice, not a sandboxed synthetic fixture."
        ),
    }


def _canonical_envelope(
    profile: str = "BASELINE_R4",
    *,
    job_id: str,
    run_revision: str,
    parameters: dict[str, Any],
    **overrides: Any,
) -> dict[str, Any]:
    report_payload = _canonical_engine_report(
        profile, cost_bps=int(parameters["cost_bps"])
    )
    kwargs: dict[str, Any] = {
        "requested_profile": profile,
        "start_date": parameters["from_date"],
        "end_date": parameters["to_date"],
        "starting_capital_inr": parameters["starting_cash_inr"],
        "cost_bps": parameters["cost_bps"],
        "universe": "NIFTY_500",
        "input_digests": _digests(),
        "run_revision": run_revision,
        "engine_version": "local-engine-worker@v1",
        "kernel_version": "python-reference-local@v1",
        "job_id": job_id,
        "job_parameters": parameters,
        "benchmark": engine_benchmark.make_benchmark_telemetry(
            cold={"query_ms": 1.25, "total_ms": 4.5},
            warm=None,
        ),
    }
    kwargs.update(overrides)
    return evaluation_source.build_backtest_engine_envelope(report_payload, **kwargs)


def _envelope(
    profile: str = "BASELINE_R4",
    *,
    job_id: str = JOB_ID,
    run_revision: str = "local-engine-worker@v1",
    parameters: dict[str, Any] | None = None,
    report: dict[str, Any] | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    params = parameters or _job_parameters(profile)
    report_payload = report or _engine_report(profile)
    if "profile" not in report_payload:
        report_payload["profile"] = profile
    kwargs: dict[str, Any] = {
        "requested_profile": profile,
        "start_date": START_DATE,
        "end_date": END_DATE,
        "starting_capital_inr": params["starting_cash_inr"],
        "cost_bps": params["cost_bps"],
        "universe": "NIFTY_500",
        "input_digests": _digests(),
        "run_revision": run_revision,
        "engine_version": "local-engine-worker@v1",
        "kernel_version": "polars-backtest-kernel@v2",
        "job_id": job_id,
        "job_parameters": params,
        "benchmark": engine_benchmark.make_benchmark_telemetry(
            cold={"query_ms": 1.25, "total_ms": 4.5},
            warm=None,
        ),
    }
    kwargs.update(overrides)
    return evaluation_source.build_backtest_engine_envelope(report_payload, **kwargs)


def _job_wrapper(reports: list[dict[str, Any]], **overrides: Any) -> dict[str, Any]:
    payload = {
        "schema": job_executor.LOCAL_ENGINE_JOB_SCHEMA,
        "execution_mode": "LOCAL_ENGINE",
        "job_id": JOB_ID,
        "run_revision": "local-engine-worker@v1",
        "reports": reports,
    }
    payload.update(overrides)
    return payload


def test_profile_registry_canonical_aliases_capabilities_and_alias_dedup(
    settings: Any,
) -> None:
    assert evaluation_source.BACKTEST_PROFILES == (
        "BASELINE_R4",
        "GATE_RANK_NOVOL_PLUS_RETAIN",
        "NOVOL25_RETAIN",
        "NOVOL15_CLENOW10_BREADTH42_CAP30",
        "NOVOL15_CL10_WEEKLY3D_B42C30",
        "NOVOL15_CL10_WEEKLY5D_B42C30",
        "NIFTY_500",
        "RANK_FIRST_R4",
    )
    registry = evaluation_source.backtest_profile_registry()
    assert set(registry) == set(evaluation_source.BACKTEST_PROFILES)
    assert registry["BASELINE_R4"]["canonical_profile"] == "BASELINE_R4"
    assert (
        registry["NOVOL25_RETAIN"]["canonical_profile"] == "GATE_RANK_NOVOL_PLUS_RETAIN"
    )
    assert registry["NOVOL25_RETAIN"]["alias_of"] == "GATE_RANK_NOVOL_PLUS_RETAIN"
    assert set(registry["GATE_RANK_NOVOL_PLUS_RETAIN"]["profile_aliases_resolved"]) == {
        "GATE_RANK_NOVOL_PLUS_RETAIN",
        "NOVOL25_RETAIN",
    }
    assert registry["BASELINE_R4"]["local_engine_supported"] is True
    assert registry["NOVOL25_RETAIN"]["local_engine_supported"] is True
    assert (
        registry["NOVOL15_CLENOW10_BREADTH42_CAP30"]["local_engine_supported"] is False
    )
    assert registry["NOVOL15_CLENOW10_BREADTH42_CAP30"]["capability_status"] == (
        "UNSUPPORTED_PROFILE"
    )
    assert registry["NIFTY_500"]["canonical_profile"] is None
    assert registry["NIFTY_500"]["kernel_supported"] is False
    assert registry["RANK_FIRST_R4"]["local_engine_supported"] is False
    assert registry["NOVOL15_CL10_WEEKLY5D_B42C30"]["kernel_supported"] is False

    resolved = evaluation_source.resolve_backtest_profiles(
        ["NOVOL25_RETAIN", "GATE_RANK_NOVOL_PLUS_RETAIN"]
    )
    assert [item["canonical_profile"] for item in resolved] == [
        "GATE_RANK_NOVOL_PLUS_RETAIN"
    ]
    with pytest.raises(evaluation_source.BacktestProfileError) as exc_info:
        evaluation_source.resolve_backtest_profiles(
            ["NOVOL25_RETAIN", "GATE_RANK_NOVOL_PLUS_RETAIN"], deduplicate=False
        )
    assert exc_info.value.code == "INVALID_PROFILES"

    user = _make_user()
    settings.SWING_WEB_LOCAL_BACKTEST_ENABLED = False
    preview = jobs.preview_job(
        user,
        {
            "operation": "backtest_run",
            "parameters": {
                "profiles": [
                    "NOVOL25_RETAIN",
                    "GATE_RANK_NOVOL_PLUS_RETAIN",
                    "BASELINE_R4",
                ],
                "from_date": START_DATE,
                "to_date": END_DATE,
                "starting_cash_inr": 1_000_000,
                "cost_bps": 25,
            },
        },
    )
    assert preview["parameters"]["profiles"] == ["BASELINE_R4", "NOVOL25_RETAIN"]
    settings.SWING_WEB_LOCAL_BACKTEST_ENABLED = True
    for unsupported in (
        "NOVOL15_CLENOW10_BREADTH42_CAP30",
        "NOVOL15_CL10_WEEKLY3D_B42C30",
        "NOVOL15_CL10_WEEKLY5D_B42C30",
        "NIFTY_500",
        "RANK_FIRST_R4",
    ):
        with pytest.raises(jobs.JobValidationError) as exc_info:
            jobs.preview_job(
                user,
                {
                    "operation": "backtest_run",
                    "parameters": {
                        "profiles": [unsupported],
                        "from_date": START_DATE,
                        "to_date": END_DATE,
                        "starting_cash_inr": 1_000_000,
                        "cost_bps": 25,
                    },
                },
            )
        assert exc_info.value.code == "UNSUPPORTED_PROFILE"


def test_fixture_performance_and_legacy_integrity_rejections() -> None:
    assert evaluation_source.load_backtest_report()["status"] == "AVAILABLE"
    assert evaluation_source.load_backtest_performance_suite()["status"] == "AVAILABLE"
    report = _base_report("BASELINE_R4")
    assert evaluation_source.validate_backtest_performance_report(report) == report
    legacy = json.loads(
        (FIXTURES / "evaluation" / "backtest.json").read_text(encoding="utf-8")
    )
    assert evaluation_source.validate_backtest_report(legacy)["schema"] == (
        "backtest-report@v1"
    )

    mutations: list[tuple[str, Any]] = [
        ("ending", lambda r: r["metrics"].__setitem__("ending_capital_inr", 9_999_999)),
        ("cagr", lambda r: r["metrics"].__setitem__("cagr_pct", 9_999_999)),
        ("nav_identity", lambda r: r["series"]["cash_inr"].__setitem__(0, 1.0)),
        ("exposure", lambda r: r["series"]["exposure_pct"].__setitem__(0, 99.0)),
        ("drawdown_series", lambda r: r["series"]["drawdown_pct"].__setitem__(5, -9.0)),
        ("max_drawdown", lambda r: r["metrics"].__setitem__("max_drawdown_pct", -99.0)),
        (
            "max_drawdown_inr",
            lambda r: r["metrics"].__setitem__("max_drawdown_inr", -999999.0),
        ),
        (
            "drawdown_episode",
            lambda r: r["metrics"]["top_drawdown_episodes"][0].__setitem__(
                "trough_date", "2026-06-01"
            ),
        ),
        (
            "mean_exposure",
            lambda r: r["metrics"].__setitem__("mean_exposure_pct", 12.5),
        ),
        (
            "trade_bounds",
            lambda r: r["trades"][0].__setitem__("entry_date", "2024-12-31"),
        ),
        (
            "open_position_bounds",
            lambda r: r["open_positions"][0].__setitem__("entry_date", "2027-01-02"),
        ),
        (
            "missing_core_metric",
            lambda r: (
                r["metrics"].__setitem__("ending_capital_inr", None),
                r["unavailable"].__setitem__("ending_capital_inr", ["SYNTHETIC_TEST"]),
            ),
        ),
        (
            "session_dates",
            lambda r: r["series"]["session_dates"].__setitem__(
                1, r["series"]["session_dates"][0]
            ),
        ),
        (
            "session_bounds",
            lambda r: (
                r["series"]["session_dates"].__setitem__(0, "2024-12-31"),
                r["series"]["session_dates"].__setitem__(
                    1, r["series"]["session_dates"][1]
                ),
            ),
        ),
        (
            "effective_window",
            lambda r: r["provenance"].__setitem__(
                "effective_window", ["2025-01-16", r["series"]["session_dates"][-1]]
            ),
        ),
        (
            "trade_pnl",
            lambda r: r["trades"][0].__setitem__("net_pnl_inr", 9_999_999),
        ),
        ("trade_count", lambda r: r["metrics"].__setitem__("closed_trades", 99)),
        ("fees_low", lambda r: r["metrics"].__setitem__("fees_inr", 0.0)),
        (
            "relabel_retained",
            lambda r: (
                r.__setitem__("classification", "RETAINED_ENGINE_REPORT"),
                r.__setitem__("synthetic", False),
            ),
        ),
        (
            "fixture_engine_provenance",
            lambda r: r["provenance"].__setitem__("execution_mode", "LOCAL_ENGINE"),
        ),
    ]
    for _label, mutate in mutations:
        mutated = copy.deepcopy(report)
        mutate(mutated)
        with pytest.raises(ValueError):
            evaluation_source.validate_backtest_performance_report(mutated)

    legacy_mutations: list[tuple[str, Any]] = [
        ("legacy_cagr", lambda r: r["metrics"].__setitem__("cagr_percent", 9_999_999)),
        (
            "legacy_ending",
            lambda r: r["equity_curve"][-1].__setitem__("equity_inr", 9_999_999),
        ),
        (
            "legacy_drawdown",
            lambda r: r["equity_curve"][3].__setitem__("drawdown_percent", -99.0),
        ),
        (
            "legacy_max_dd",
            lambda r: r["metrics"].__setitem__("max_drawdown_percent", -99.0),
        ),
        (
            "legacy_trade_pnl",
            lambda r: r["trades"][0].__setitem__("net_pnl_inr", 9_999_999),
        ),
        ("legacy_trade_count", lambda r: r["metrics"].__setitem__("trade_count", 99)),
        (
            "legacy_win_rate",
            lambda r: r["metrics"].__setitem__("win_rate_percent", 99.0),
        ),
        (
            "legacy_profit_factor",
            lambda r: r["metrics"].__setitem__("profit_factor", 99.0),
        ),
        ("legacy_fees", lambda r: r["metrics"].__setitem__("fees_inr", 0.0)),
        (
            "legacy_relabel",
            lambda r: r.__setitem__("classification", "RETAINED_ENGINE_REPORT"),
        ),
    ]
    for _label, mutate in legacy_mutations:
        mutated = copy.deepcopy(legacy)
        mutate(mutated)
        with pytest.raises(ValueError):
            evaluation_source.validate_backtest_report(mutated)


def test_engine_envelope_validation_binding_relabel_and_truncation_guards() -> None:
    envelope = _envelope("BASELINE_R4")
    assert evaluation_source.validate_backtest_engine_report(envelope) == envelope
    assert envelope["execution_mode"] == "LOCAL_ENGINE"
    assert envelope["provenance"] == "LOCAL_ENGINE"
    assert envelope["synthetic"] is False
    assert envelope["classification"] == "LOCAL_ENGINE_REPORT"
    assert envelope["profile"] == "BASELINE_R4"
    assert envelope["benchmark"]["cold"]["query_ms"] == 1.25
    assert envelope["benchmark"]["cold"]["features_ms"] is None
    assert envelope["benchmark"]["warm"]["total_ms"] is None

    envelope_alias = _envelope("NOVOL25_RETAIN")
    assert envelope_alias["profile"] == "GATE_RANK_NOVOL_PLUS_RETAIN"
    assert envelope_alias["requested_profile"] == "NOVOL25_RETAIN"
    assert (
        evaluation_source.validate_backtest_engine_report(envelope_alias)["profile"]
        == "GATE_RANK_NOVOL_PLUS_RETAIN"
    )

    # Fixture relabeling into engine envelope must fail in both directions.
    fixture_report = _base_report("BASELINE_R4")
    with pytest.raises(ValueError):
        evaluation_source.build_backtest_engine_envelope(
            fixture_report,
            requested_profile="BASELINE_R4",
            start_date=START_DATE,
            end_date=END_DATE,
            starting_capital_inr=1_000_000,
            cost_bps=25,
            input_digests=_digests(),
            run_revision="local-engine-worker@v1",
            engine_version="local-engine-worker@v1",
            kernel_version="polars-backtest-kernel@v2",
            job_id=JOB_ID,
            job_parameters=_job_parameters(),
        )
    mixed = copy.deepcopy(envelope)
    mixed["report"] = copy.deepcopy(fixture_report)
    with pytest.raises(ValueError):
        evaluation_source.validate_backtest_engine_report(mixed)
    mixed = copy.deepcopy(envelope)
    mixed["report"]["research_label"] = "Sandboxed synthetic fixture replay"
    with pytest.raises(ValueError):
        evaluation_source.validate_backtest_engine_report(mixed)
    mixed = copy.deepcopy(envelope)
    mixed["report"]["provenance"]["synthetic"] = True
    with pytest.raises(ValueError):
        evaluation_source.validate_backtest_engine_report(mixed)

    mutations: list[tuple[str, Any]] = [
        ("synthetic_true", lambda e: e.__setitem__("synthetic", True)),
        (
            "classification_fixture",
            lambda e: e.__setitem__("classification", "SANITIZED_SYNTHETIC_FIXTURE"),
        ),
        (
            "execution_mode",
            lambda e: e.__setitem__("execution_mode", "SANDBOXED_FIXTURE"),
        ),
        ("provenance_synthetic", lambda e: e.__setitem__("provenance", "SYNTHETIC")),
        (
            "profile",
            lambda e: e.__setitem__("profile", "NOVOL15_CLENOW10_BREADTH42_CAP30"),
        ),
        (
            "profile_alias_top",
            lambda e: e.__setitem__("profile", "NOVOL25_RETAIN"),
        ),
        (
            "requested_alias_mismatch",
            lambda e: e.__setitem__("requested_profile", "NOVOL25_RETAIN"),
        ),
        ("aliases_incomplete", lambda e: e.__setitem__("profile_aliases_resolved", [])),
        ("start_date", lambda e: e.__setitem__("start_date", "2024-12-31")),
        ("end_date", lambda e: e.__setitem__("end_date", "2027-01-01")),
        (
            "starting_capital",
            lambda e: e.__setitem__("starting_capital_inr", 2_000_000),
        ),
        ("cost_bps", lambda e: e.__setitem__("cost_bps", 50)),
        (
            "cost_model_cost",
            lambda e: e["cost_model"].__setitem__("cost_bps", 50),
        ),
        ("cost_model_tariff", lambda e: e["cost_model"].__setitem__("tariff", "")),
        ("universe", lambda e: e.__setitem__("universe", "NIFTY_200")),
        (
            "input_digest_invalid",
            lambda e: e["input_digests"].__setitem__("panel_sha256", "bad"),
        ),
        (
            "input_digest_missing",
            lambda e: e["input_digests"].pop("context_sha256"),
        ),
        ("run_revision", lambda e: e.__setitem__("run_revision", "")),
        ("engine_version", lambda e: e.__setitem__("engine_version", "")),
        ("kernel_version", lambda e: e.__setitem__("kernel_version", "")),
        ("job_id", lambda e: e.__setitem__("job_id", "../bad")),
        (
            "job_params_date",
            lambda e: e["job_parameters"].__setitem__("from_date", "2024-12-31"),
        ),
        (
            "job_params_cash",
            lambda e: e["job_parameters"].__setitem__("starting_cash_inr", 900_000),
        ),
        (
            "job_params_profile_missing",
            lambda e: e["job_parameters"].__setitem__("profiles", ["NOVOL25_RETAIN"]),
        ),
        (
            "report_profile_mismatch",
            lambda e: e["report"].__setitem__("profile", "NOVOL25_RETAIN"),
        ),
        (
            "embedded_ending",
            lambda e: e["report"]["metrics"].__setitem__(
                "ending_capital_inr", 9_999_999
            ),
        ),
        (
            "embedded_cagr",
            lambda e: e["report"]["metrics"].__setitem__("cagr_pct", 9_999_999),
        ),
        (
            "embedded_nav",
            lambda e: e["report"]["series"]["cash_inr"].__setitem__(0, 1.0),
        ),
        (
            "embedded_max_dd",
            lambda e: e["report"]["metrics"].__setitem__("max_drawdown_pct", -99.0),
        ),
        (
            "embedded_date_bound",
            lambda e: (
                e["report"]["series"]["session_dates"].__setitem__(0, "2024-12-31"),
                e["report"]["provenance"].__setitem__(
                    "effective_window",
                    ["2024-12-31", e["report"]["series"]["session_dates"][-1]],
                ),
                e["report"]["provenance"].__setitem__(
                    "requested_window",
                    ["2024-01-01", END_DATE],
                ),
            ),
        ),
        ("wrong_status", lambda e: e.__setitem__("status", "PARTIAL")),
        (
            "benchmark_bad",
            lambda e: e["benchmark"].__setitem__("query_ms", -1.0),
        ),
        (
            "report_id_mismatch",
            lambda e: e.__setitem__("report_id", "ENG-OTHER"),
        ),
        (
            "generated_at_mismatch",
            lambda e: e.__setitem__("generated_at", "2025-01-01T00:00:00.000000Z"),
        ),
        (
            "is_truncated_without_omission",
            lambda e: e.__setitem__("is_truncated", True),
        ),
    ]
    for _label, mutate in mutations:
        mutated = copy.deepcopy(envelope)
        mutate(mutated)
        with pytest.raises(ValueError):
            evaluation_source.validate_backtest_engine_report(mutated)

    # Expected job-parameter binding catches report substitution.
    expected_params = _job_parameters("BASELINE_R4")
    evaluation_source.validate_backtest_engine_report(
        envelope,
        expected_job_id=JOB_ID,
        expected_job_parameters=expected_params,
        expected_run_revision="local-engine-worker@v1",
        expected_profile="BASELINE_R4",
        expected_start_date=START_DATE,
        expected_end_date=END_DATE,
        expected_starting_capital_inr=1_000_000,
        expected_cost_bps=25,
        expected_universe="NIFTY_500",
    )
    for kwargs in (
        {"expected_job_id": "other"},
        {"expected_run_revision": "other"},
        {"expected_profile": "NOVOL25_RETAIN"},
        {"expected_start_date": "2024-01-01"},
        {"expected_end_date": "2027-12-31"},
        {"expected_starting_capital_inr": 2_000_000},
        {"expected_cost_bps": 50},
        {"expected_universe": "NIFTY_200"},
        {
            "expected_job_parameters": {
                **_job_parameters("BASELINE_R4"),
                "cost_bps": 50,
            }
        },
    ):
        with pytest.raises(ValueError):
            evaluation_source.validate_backtest_engine_report(envelope, **kwargs)
    job_stub = SimpleNamespace(
        id=JOB_ID,
        parameters=expected_params,
        result_summary={"run_revision": "local-engine-worker@v1"},
    )
    assert (
        evaluation_source.validate_stored_backtest_report(envelope, job=job_stub)
        == envelope
    )
    bad_job_stub = SimpleNamespace(
        id="other",
        parameters=expected_params,
        result_summary={"run_revision": "local-engine-worker@v1"},
    )
    with pytest.raises(ValueError):
        evaluation_source.validate_stored_backtest_report(envelope, job=bad_job_stub)
    local_fixture_job = SimpleNamespace(
        id=JOB_ID,
        execution_mode="LOCAL_ENGINE",
        parameters=expected_params,
        result_summary={"run_revision": "local-engine-worker@v1"},
    )
    with pytest.raises(ValueError):
        evaluation_source.validate_stored_backtest_report(
            fixture_report, job=local_fixture_job
        )
    with pytest.raises(ValueError):
        evaluation_source.validate_backtest_engine_report(
            envelope, expected_job_parameters={"profiles": ["BASELINE_R4"]}
        )
    with pytest.raises(ValueError):
        evaluation_source.build_backtest_engine_envelope(
            _engine_report("BASELINE_R4"),
            requested_profile="BASELINE_R4",
            start_date=START_DATE,
            end_date=END_DATE,
            starting_capital_inr=1_000_000.5,
            cost_bps=25,
            input_digests=_digests(),
            run_revision="local-engine-worker@v1",
            engine_version="local-engine-worker@v1",
            kernel_version="polars-backtest-kernel@v2",
            job_id=JOB_ID,
            job_parameters=_job_parameters(),
        )

    # >500 unfilled signals are bounded in detail with exact aggregate counts.
    many_unfilled = copy.deepcopy(_engine_report("BASELINE_R4"))
    many_unfilled["unfilled_signals"] = [
        {
            "signal_id": f"SIG-{index:06d}",
            "symbol": "NORTHSTAR",
            "signal_date": "2026-12-19",
            "reason": "synthetic test row",
        }
        for index in range(501)
    ]
    truncated = _envelope("BASELINE_R4", report=many_unfilled)
    assert truncated["is_truncated"] is True
    assert truncated["total_unfilled_signals"] == 501
    assert len(truncated["report"]["unfilled_signals"]) == 500
    assert evaluation_source.validate_backtest_engine_report(truncated) == truncated
    unrequested = copy.deepcopy(truncated)
    unrequested["is_truncated"] = False
    with pytest.raises(ValueError):
        evaluation_source.validate_backtest_engine_report(unrequested)
    oversized_detail = copy.deepcopy(truncated)
    oversized_detail["report"]["unfilled_signals"] = [
        *many_unfilled["unfilled_signals"]
    ]
    with pytest.raises(ValueError):
        evaluation_source.validate_backtest_engine_report(oversized_detail)


def test_benchmark_telemetry_helper_nullable_stages_and_no_fabrication() -> None:
    cold = engine_benchmark.make_benchmark_telemetry(
        cold={
            "query_ms": 1.5,
            "hash_ms": None,
            "features_ms": None,
            "rank_ms": None,
            "simulation_ms": 10.0,
            "serialization_ms": None,
            "total_ms": 11.5,
        },
        warm=None,
    )
    assert cold["schema"] == engine_benchmark.BENCHMARK_TELEMETRY_SCHEMA
    assert cold["cold"]["query_ms"] == 1.5
    assert cold["cold"]["hash_ms"] is None
    assert cold["cold"]["features_ms"] is None
    assert cold["cold"]["rank_ms"] is None
    assert cold["cold"]["simulation_ms"] == 10.0
    assert cold["cold"]["serialization_ms"] is None
    assert cold["cold"]["total_ms"] == 11.5
    assert cold["cold"]["measured"] is True
    assert cold["warm"]["measured"] is False
    assert all(cold["warm"][field] is None for field in engine_benchmark.STAGE_FIELDS)
    assert type(cold["peak_rss_kb"]) is int and cold["peak_rss_kb"] >= 0
    assert evaluation_source.validate_benchmark_telemetry(cold) == cold
    both = engine_benchmark.make_benchmark_telemetry(
        cold={"query_ms": 1.0, "total_ms": 2.0},
        warm={"query_ms": 0.5, "total_ms": 1.0},
    )
    assert both["warm"]["total_ms"] == 1.0
    assert evaluation_source.validate_benchmark_telemetry(both) == both

    for bad in (
        {
            "cold": {"query_ms": -1.0, "total_ms": 1.0},
            "warm": {"total_ms": None},
            "peak_rss_kb": 1,
        },
        {
            "cold": {"query_ms": True, "total_ms": 1.0},
            "warm": {"total_ms": None},
            "peak_rss_kb": 1,
        },
        {
            "cold": {"query_ms": None, "total_ms": None, "measured": True},
            "warm": {"total_ms": None},
            "peak_rss_kb": 1,
        },
    ):
        with pytest.raises(ValueError):
            evaluation_source.validate_benchmark_telemetry(bad)
    with pytest.raises(ValueError):
        engine_benchmark.make_benchmark_telemetry(cold={"query_ms": -1.0})

    samples = engine_benchmark.summarize_stage_samples(
        {"query_ms": [10.0, 20.0, 30.0, 40.0], "total_ms": [12.0, 24.0]}
    )
    assert engine_benchmark.percentile_ms([10.0, 20.0, 30.0, 40.0], 50.0) == 25.0
    assert engine_benchmark.percentile_ms([10.0, 20.0, 30.0, 40.0], 95.0) == 38.5
    assert samples["p50"]["query_ms"] == 25.0
    assert samples["p95"]["query_ms"] == 38.5
    assert samples["p50"]["hash_ms"] is None
    assert samples["sample_counts"]["query_ms"] == 4
    assert samples["sample_counts"]["hash_ms"] == 0
    with_percentiles = engine_benchmark.make_benchmark_telemetry(
        cold={"query_ms": 25.0, "total_ms": 18.0},
        cold_samples={"query_ms": [10.0, 20.0, 30.0, 40.0]},
        warm_samples=None,
    )
    assert with_percentiles["cold_percentiles"]["p95"]["query_ms"] == 38.5
    assert with_percentiles["warm_percentiles"]["p95"]["query_ms"] is None
    assert evaluation_source.validate_benchmark_telemetry(with_percentiles) == (
        with_percentiles
    )
    bad_pct = copy.deepcopy(with_percentiles)
    bad_pct["cold_percentiles"]["p50"]["query_ms"] = 50.0
    with pytest.raises(ValueError):
        evaluation_source.validate_benchmark_telemetry(bad_pct)
    for bad_telemetry in (
        {**cold, "schema": "wrong"},
        {**cold, "cold": "not-a-block"},
    ):
        with pytest.raises(ValueError):
            evaluation_source.validate_benchmark_telemetry(bad_telemetry)


def test_local_engine_job_execution_envelope_views_lease_and_timeout(  # noqa: C901
    settings: Any,
    fake_queue: FakeQueue,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    settings.SWING_WEB_LOCAL_BACKTEST_ENABLED = True
    settings.SWING_WEB_JOB_STEP_DELAY_SECONDS = 0.0
    settings.SWING_WEB_LOCAL_BACKTEST_DATA_ROOT = str(tmp_path)
    counter = {"value": 0}

    def _new_job(parameters: dict[str, Any]) -> ResearchJob:
        counter["value"] += 1
        owner = _make_user(f"item5-exec-{counter['value']}")
        return jobs.create_job(
            owner, {"operation": "backtest_run", "parameters": parameters}
        )

    def _queue_and_run(parameters: dict[str, Any], runner: Any) -> ResearchJob:
        job = _new_job(parameters)
        fake_queue.items = [str(job.id)]
        monkeypatch.setattr(job_executor, "LOCAL_ENGINE_RUNNER", runner)
        result = job_worker.process_job(job.id, "worker-item5")
        assert result is not None
        result.refresh_from_db()
        return result

    params = _canonical_job_parameters("BASELINE_R4")

    # Build envelope dynamically bound to the actual job id inside the runner seam.
    def runner(request: dict[str, Any]) -> dict[str, Any]:
        profile = request["parameters"]["profiles"][0]
        return _canonical_envelope(
            profile,
            job_id=request["job_id"],
            run_revision=request["run_revision"],
            parameters=request["parameters"],
        )

    job = _queue_and_run(params, runner)
    assert job.status == "COMPLETED"
    assert job.execution_mode == "LOCAL_ENGINE"
    summary = job.result_summary
    assert summary["execution_mode"] == "LOCAL_ENGINE"
    assert summary["live_engine_execution"] is True
    assert summary["report_schema"] == "backtest-engine-report@v1"
    assert summary["reports"][0]["schema"] == "backtest-engine-report@v1"
    assert summary["reports"][0]["job_id"] == str(job.id)
    assert (
        evaluation_source.validate_stored_backtest_report(
            summary["reports"][0], job=job
        )["profile"]
        == "BASELINE_R4"
    )

    # API/view unwrap the validated envelope into canonical report display data
    # while retaining the validated engine envelope for binding/truncation.
    from django.test import Client  # noqa: PLC0415

    client = Client()
    login = client.post(
        "/login",
        {
            "identifier": job.owner.username,
            "password": "ValidPass-Item5-Test!",
            "next": "",
        },
    )
    assert login.status_code == 302
    api = client.get(f"/api/backtests/{job.id}")
    assert api.status_code == 200
    payload = api.json()
    assert payload["execution_mode"] == "LOCAL_ENGINE"
    assert payload["reports"][0]["schema"] == "backtest-performance@v1"
    assert payload["engineEnvelopes"][0]["schema"] == "backtest-engine-report@v1"
    assert payload["engineEnvelopes"][0]["job_id"] == str(job.id)
    exported = client.get(f"/exports/backtest/{job.id}/?profile=BASELINE_R4")
    assert exported.status_code == 200
    assert "trade_id,position_id,symbol" in exported.content.decode()

    # Alias deduplication and multi-profile job wrapper.
    alias_params = {
        "profiles": ["BASELINE_R4", "NOVOL25_RETAIN", "GATE_RANK_NOVOL_PLUS_RETAIN"],
        "from_date": CANONICAL_START,
        "to_date": CANONICAL_END,
        "starting_cash_inr": 1_000_000,
        "cost_bps": 25,
    }

    def alias_runner(request: dict[str, Any]) -> dict[str, Any]:
        reports = [
            _canonical_envelope(
                profile,
                job_id=request["job_id"],
                run_revision=request["run_revision"],
                parameters=request["parameters"],
            )
            for profile in request["parameters"]["profiles"]
        ]
        return _job_wrapper(
            reports,
            job_id=request["job_id"],
            run_revision=request["run_revision"],
        )

    alias_job = _queue_and_run(alias_params, alias_runner)
    assert alias_job.status == "COMPLETED"
    assert alias_job.parameters["profiles"] == ["BASELINE_R4", "NOVOL25_RETAIN"]
    assert [r["profile"] for r in alias_job.result_summary["reports"]] == [
        "BASELINE_R4",
        "GATE_RANK_NOVOL_PLUS_RETAIN",
    ]

    # Report substitution: wrong profile/job_id/run_revision rejected and no
    # fixture fallback occurs.
    def substituted_runner(request: dict[str, Any]) -> dict[str, Any]:
        return _canonical_envelope(
            "BASELINE_R4",
            job_id="99999999-9999-9999-9999-999999999999",
            run_revision=request["run_revision"],
            parameters=request["parameters"],
        )

    bad_job = _new_job(params)
    fake_queue.items = [str(bad_job.id)]
    monkeypatch.setattr(job_executor, "LOCAL_ENGINE_RUNNER", substituted_runner)
    assert job_worker.process_job(bad_job.id, "worker-sub") is not None
    bad_job.refresh_from_db()
    assert bad_job.status == "FAILED"
    assert bad_job.error_code == "LOCAL_ENGINE_REPORT_SUBSTITUTION"
    assert bad_job.result_summary == {}

    # Truncated/corrupt stdout and fixture-relabeled envelopes are rejected.
    def raw_runner_factory(payload: Any):
        def _runner(_request: dict[str, Any]) -> Any:
            return payload

        return _runner

    job_corrupt = _new_job(params)
    fake_queue.items = [str(job_corrupt.id)]
    monkeypatch.setattr(
        job_executor, "LOCAL_ENGINE_RUNNER", raw_runner_factory(b"{broken")
    )
    job_worker.process_job(job_corrupt.id, "worker-corrupt")
    job_corrupt.refresh_from_db()
    assert job_corrupt.status == "FAILED"
    assert job_corrupt.error_code == "LOCAL_ENGINE_CORRUPT_OUTPUT"
    assert job_corrupt.result_summary == {}

    job_relabel = _new_job(params)
    fake_queue.items = [str(job_relabel.id)]
    monkeypatch.setattr(
        job_executor,
        "LOCAL_ENGINE_RUNNER",
        raw_runner_factory(
            _job_wrapper(
                [copy.deepcopy(_base_report("BASELINE_R4"))],
                job_id=str(job_relabel.id),
            )
        ),
    )
    job_worker.process_job(job_relabel.id, "worker-relabel")
    job_relabel.refresh_from_db()
    assert job_relabel.status == "FAILED"
    assert job_relabel.error_code == "LOCAL_ENGINE_REPORT_INVALID"
    assert job_relabel.result_summary == {}

    # Subprocess timeout through the supervised worker path (fake interpreter).
    job_timeout = _new_job(params)
    fake_queue.items = [str(job_timeout.id)]
    monkeypatch.setattr(job_executor, "LOCAL_ENGINE_RUNNER", None)
    timeout_script = tmp_path / "timeout-worker.sh"
    timeout_script.write_text("#!/bin/sh\nsleep 5\n", encoding="utf-8")
    timeout_script.chmod(0o755)
    monkeypatch.setattr(job_executor.sys, "executable", str(timeout_script))
    monkeypatch.setattr(settings, "SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS", 0.25)
    job_worker.process_job(job_timeout.id, "worker-timeout")
    job_timeout.refresh_from_db()
    assert job_timeout.status == "FAILED"
    assert job_timeout.error_code == "LOCAL_ENGINE_TIMEOUT"
    assert job_timeout.result_summary == {}

    # Pre-spawn validation rejects out-of-domain bounds before launching.
    request_payload = {
        "schema": job_executor.LOCAL_ENGINE_REQUEST_SCHEMA,
        "job_id": str(job_timeout.id),
        "run_revision": "local-engine-worker@v1",
        "parameters": params,
        "data_root": str(tmp_path),
    }
    for bad_parameters, expected_code in (
        ({**params, "from_date": START_DATE}, "LOCAL_ENGINE_UNSUPPORTED_WINDOW"),
        (
            {**params, "starting_cash_inr": 2_500_000},
            "LOCAL_ENGINE_UNSUPPORTED_CAPITAL",
        ),
        ({**params, "cost_bps": 30}, "LOCAL_ENGINE_UNSUPPORTED_COST_BPS"),
    ):
        with pytest.raises(job_executor.LocalEngineError) as exc_info:
            job_executor._run_local_engine_subprocess(
                {**request_payload, "parameters": bad_parameters}
            )
        assert exc_info.value.code == expected_code
    with pytest.raises(job_executor.LocalEngineError) as exc_info:
        job_executor._run_local_engine_subprocess(
            {key: value for key, value in request_payload.items() if key != "data_root"}
        )
    assert exc_info.value.code == "LOCAL_ENGINE_DATA_ROOT_REQUIRED"

    # Scrub environment keys and reject oversized stdout from a real child.
    env = job_executor._scrubbed_worker_env()
    assert set(env) == {
        "PATH",
        "PYTHONPATH",
        "PYTHONIOENCODING",
        "PYTHONDONTWRITEBYTECODE",
        "LC_ALL",
        "LANG",
        "TMPDIR",
        "POLARS_MAX_THREADS",
        "OMP_NUM_THREADS",
        "SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT",
    }
    assert "HOME" not in env
    assert "DJANGO_SECRET_KEY" not in env
    assert "POSTGRES_PASSWORD" not in env
    assert "SWING_WEB_REDIS_URL" not in env
    assert os.path.isabs(env["SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT"])
    assert env["SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT"] == str(
        job_executor._engine_root()
    )
    env_paths = env["PYTHONPATH"].split(os.pathsep)
    assert env_paths[-1] == str(job_executor.WEB_ROOT)
    assert env_paths[-2].endswith(os.path.join("research", "rotation_challenger"))

    success_script = tmp_path / "success-worker.sh"
    wrapper = _job_wrapper(
        [
            _canonical_envelope(
                "BASELINE_R4",
                job_id=str(job_timeout.id),
                run_revision="local-engine-worker@v1",
                parameters=params,
            )
        ],
        job_id=str(job_timeout.id),
    )
    success_script.write_text(
        "#!/bin/sh\ncat >/dev/null\nprintf '%s' '" + json.dumps(wrapper) + "'\n",
        encoding="utf-8",
    )
    success_script.chmod(0o755)
    monkeypatch.setattr(job_executor.sys, "executable", str(success_script))
    monkeypatch.setattr(settings, "SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS", 5.0)
    result = job_executor._run_local_engine_subprocess(request_payload)
    assert json.loads(result.decode("utf-8"))["execution_mode"] == "LOCAL_ENGINE"
    assert (
        job_executor._run_local_engine_subprocess(
            request_payload, poll_interval=0.01, heartbeat_interval=0.05
        )
        == result
    )

    flood_script = tmp_path / "flood-worker.sh"
    flood_script.write_text(
        "#!/bin/sh\ncat >/dev/null\nprintf '%0200d' 0\n",
        encoding="utf-8",
    )
    flood_script.chmod(0o755)
    monkeypatch.setattr(job_executor.sys, "executable", str(flood_script))
    monkeypatch.setattr(settings, "SWING_WEB_LOCAL_BACKTEST_MAX_STDOUT_BYTES", 64)
    with pytest.raises(job_executor.LocalEngineError) as exc_info:
        job_executor._run_local_engine_subprocess(request_payload, poll_interval=0.01)
    assert exc_info.value.code == "LOCAL_ENGINE_OUTPUT_TOO_LARGE"
    monkeypatch.setattr(
        settings,
        "SWING_WEB_LOCAL_BACKTEST_MAX_STDOUT_BYTES",
        8_000_000,
    )

    # Stale worker lease after runner returns must reject before persistence.
    job_stale = _new_job(params)

    def stealing_runner(request: dict[str, Any]) -> dict[str, Any]:
        ResearchJob.objects.filter(pk=job_stale.id).update(worker_id="stolen-worker")
        return _canonical_envelope(
            "BASELINE_R4",
            job_id=request["job_id"],
            run_revision=request["run_revision"],
            parameters=request["parameters"],
        )

    fake_queue.items = [str(job_stale.id)]
    monkeypatch.setattr(job_executor, "LOCAL_ENGINE_RUNNER", stealing_runner)
    assert job_worker.process_job(job_stale.id, "worker-stale") is None
    job_stale.refresh_from_db()
    assert job_stale.status == "RUNNING"
    assert job_stale.worker_id == "stolen-worker"
    assert job_stale.result_summary == {}

    # Cooperative cancellation while the isolated runner is active rejects
    # before accepting/persisting the envelope.
    job_cancel = _new_job(params)

    def cancelling_runner(request: dict[str, Any]) -> dict[str, Any]:
        ResearchJob.objects.filter(pk=job_cancel.id).update(cancel_requested=True)
        return _canonical_envelope(
            "BASELINE_R4",
            job_id=request["job_id"],
            run_revision=request["run_revision"],
            parameters=request["parameters"],
        )

    fake_queue.items = [str(job_cancel.id)]
    monkeypatch.setattr(job_executor, "LOCAL_ENGINE_RUNNER", cancelling_runner)
    result_cancel = job_worker.process_job(job_cancel.id, "worker-cancel")
    assert result_cancel is not None
    job_cancel.refresh_from_db()
    assert job_cancel.status == "CANCELLED"
    assert job_cancel.result_summary == {}

    # Forged local jobs with unsupported/invalid parameters fail closed with
    # concrete error codes and never fall back to fixture reports.
    job_unsupported = ResearchJob.objects.create(
        owner=_make_user("item5-unsupported"),
        operation="backtest_run",
        parameters={**params, "profiles": ["NOVOL15_CLENOW10_BREADTH42_CAP30"]},
        idempotency_key="e" * 64,
        execution_mode="LOCAL_ENGINE",
    )
    fake_queue.items = [str(job_unsupported.id)]
    monkeypatch.setattr(job_executor, "LOCAL_ENGINE_RUNNER", runner)
    job_worker.process_job(job_unsupported.id, "worker-unsupported")
    job_unsupported.refresh_from_db()
    assert job_unsupported.status == "FAILED"
    assert job_unsupported.error_code == "LOCAL_ENGINE_UNSUPPORTED_PROFILE"
    assert job_unsupported.result_summary == {}

    job_invalid = ResearchJob.objects.create(
        owner=_make_user("item5-invalid"),
        operation="backtest_run",
        parameters={"profiles": ["BASELINE_R4"]},
        idempotency_key="f" * 64,
        execution_mode="LOCAL_ENGINE",
    )
    fake_queue.items = [str(job_invalid.id)]
    job_worker.process_job(job_invalid.id, "worker-invalid")
    job_invalid.refresh_from_db()
    assert job_invalid.status == "FAILED"
    assert job_invalid.error_code == "LOCAL_ENGINE_INVALID_PARAMETERS"
    assert job_invalid.result_summary == {}

    # A completed LOCAL_ENGINE job cannot display a relabeled fixture report.
    job_forged_fixture = _new_job(params)
    job_forged_fixture.status = ResearchJob.Status.COMPLETED
    job_forged_fixture.execution_mode = ResearchJob.ExecutionMode.LOCAL_ENGINE.value
    job_forged_fixture.result_summary = {
        "execution_mode": "LOCAL_ENGINE",
        "reports": [copy.deepcopy(_base_report("BASELINE_R4"))],
    }
    job_forged_fixture.save(
        update_fields=["status", "execution_mode", "result_summary", "updated_at"]
    )
    forged_client = Client()
    forged_login = forged_client.post(
        "/login",
        {
            "identifier": job_forged_fixture.owner.username,
            "password": "ValidPass-Item5-Test!",
            "next": "",
        },
    )
    assert forged_login.status_code == 302
    forged = forged_client.get(f"/api/backtests/{job_forged_fixture.id}")
    assert forged.status_code == 503
    assert forged.json()["reason"] == "MALFORMED_BACKTEST_REPORT"
    assert forged.json()["reports"] == []
