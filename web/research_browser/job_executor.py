"""Deterministic sandboxed executor for Phase 7C-2 web jobs.

This adapter performs no live provider HTTP requests, broker actions, order
placement or GTT changes and never imports engine packages.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from django.conf import settings

from .evaluation_source import (
    BACKTEST_PERFORMANCE_SCHEMA,
    BACKTEST_SCHEMA,
    load_backtest_performance_suite,
    load_backtest_report,
    validate_backtest_performance_report,
)
from .market_data_source import load_coverage_report
from .models import ResearchJob

EXECUTION_MODE = ResearchJob.ExecutionMode.SANDBOXED_FIXTURE.value
ProgressCallback = Callable[[int, str], None]

_OPERATION_STEPS: dict[str, tuple[tuple[int, str], ...]] = {
    ResearchJob.Operation.BOUNDED_SCAN.value: (
        (15, "Validating bounded scan request"),
        (35, "Preparing allowlisted profile window"),
        (60, "Running deterministic sandbox scan fixture"),
        (85, "Summarizing sandbox scan fixture"),
    ),
    ResearchJob.Operation.CUSTOM_RESEARCH.value: (
        (15, "Validating custom research request"),
        (35, "Preparing allowlisted symbol window"),
        (60, "Running deterministic sandbox research fixture"),
        (85, "Summarizing sandbox research fixture"),
    ),
    ResearchJob.Operation.BOUNDED_DOWNLOAD.value: (
        (15, "Validating bounded download request"),
        (35, "Preparing allowlisted symbol window"),
        (60, "Running deterministic sandbox download fixture"),
        (85, "Summarizing sandbox download fixture"),
    ),
    ResearchJob.Operation.BACKTEST_RUN.value: (
        (15, "Validating bounded backtest request"),
        (35, "Preparing profile and cost assumptions"),
        (60, "Loading retained sandboxed backtest fixture"),
        (85, "Sealing immutable backtest report"),
    ),
}


class JobCancelled(Exception):
    pass


class JobLeaseLost(Exception):
    pass


class LocalEngineNotWired(Exception):
    """Raised when a LOCAL_ENGINE backtest is requested before Slice 3 wiring."""


def _backtest_reports(parameters: dict[str, Any]) -> list[dict[str, Any]]:
    requested = parameters.get("profiles")
    if not isinstance(requested, list) or not requested:
        raise ValueError("backtest profiles unavailable")
    retained = load_backtest_performance_suite()
    suite = retained.get("suite")
    if retained.get("status") != "AVAILABLE" or not isinstance(suite, dict):
        raise ValueError("retained backtest performance fixture unavailable")
    by_profile = {
        report["profile"]: report
        for report in suite["reports"]
        if isinstance(report, dict)
    }
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for profile in requested:
        if type(profile) is not str or profile in seen or profile not in by_profile:
            raise ValueError("requested backtest profile unavailable")
        seen.add(profile)
        selected.append(validate_backtest_performance_report(by_profile[profile]))
    return selected


def _step_sleep() -> None:
    delay = float(getattr(settings, "SWING_WEB_JOB_STEP_DELAY_SECONDS", 0.0))
    if delay > 0:
        time.sleep(delay)


def _progress(callback: ProgressCallback, percent: int, message: str) -> None:
    callback(percent, message)
    _step_sleep()


def _coverage_refresh_summary() -> dict[str, Any]:
    result = load_coverage_report()
    report = result.get("report")
    payload = report.get("payload") if isinstance(report, dict) else None
    payload_map = payload if isinstance(payload, dict) else {}
    report_map = report if isinstance(report, dict) else {}
    return {
        "execution_mode": EXECUTION_MODE,
        "live_provider_effect": False,
        "provider_requests": 0,
        "operation": ResearchJob.Operation.COVERAGE_REFRESH.value,
        "fixture_label": "RETAINED_SNAPSHOT_READ_ONLY",
        "snapshot_status": result.get("status"),
        "snapshot_reason": result.get("reason"),
        "report_status": report_map.get("status"),
        "overall_state": payload_map.get("overall_state"),
        "planned_count": payload_map.get("planned_count"),
        "verified_count": payload_map.get("verified_count"),
        "provisional_count": payload_map.get("provisional_count"),
        "missing_count": payload_map.get("missing_count"),
        "insufficient_count": payload_map.get("insufficient_count"),
        "stale_count": payload_map.get("stale_count"),
        "corrupt_count": payload_map.get("corrupt_count"),
        "schedule_unproven_count": payload_map.get("schedule_unproven_count"),
        "summary": (
            "Read-only retained coverage snapshot inspected; no provider request "
            "or market write occurred."
        ),
    }


def execute_operation(
    job: ResearchJob, progress_callback: ProgressCallback
) -> dict[str, Any]:
    """Run one bounded job deterministically with step progress and cancellation."""
    if job.operation == ResearchJob.Operation.COVERAGE_REFRESH.value:
        _progress(progress_callback, 20, "Inspecting retained coverage snapshot")
        summary = _coverage_refresh_summary()
        _progress(progress_callback, 55, "Summarizing retained month evidence")
        _progress(progress_callback, 85, "Sealing read-only coverage summary")
        summary["sandbox_steps_completed"] = 3
        return summary
    steps = _OPERATION_STEPS.get(job.operation)
    if steps is None:
        raise ValueError("unsupported job operation")
    if job.operation == ResearchJob.Operation.BACKTEST_RUN.value:
        if job.execution_mode != ResearchJob.ExecutionMode.SANDBOXED_FIXTURE.value:
            raise LocalEngineNotWired()
        for percent, message in steps:
            _progress(progress_callback, percent, message)
        parameters = job.parameters if isinstance(job.parameters, dict) else {}
        if "profiles" not in parameters and type(parameters.get("profile")) is str:
            legacy = load_backtest_report()
            report = legacy.get("report")
            if legacy.get("status") != "AVAILABLE" or not isinstance(report, dict):
                raise ValueError("retained legacy backtest fixture unavailable")
            return {
                "execution_mode": EXECUTION_MODE,
                "live_engine_execution": False,
                "live_provider_effect": False,
                "provider_requests": 0,
                "operation": job.operation,
                "fixture_label": "SANDBOXED_FIXTURE_REPLAY",
                "report_schema": BACKTEST_SCHEMA,
                "requested_parameters": {
                    key: sanitize_parameter_value(value)
                    for key, value in parameters.items()
                },
                "report": report,
                "summary": (
                    "Retained sandboxed legacy fixture backtest replay; no live "
                    "engine, provider, broker, order or GTT action was executed."
                ),
            }
        reports = _backtest_reports(parameters)
        return {
            "execution_mode": EXECUTION_MODE,
            "live_engine_execution": False,
            "live_provider_effect": False,
            "provider_requests": 0,
            "operation": job.operation,
            "fixture_label": "SANDBOXED_FIXTURE_REPLAY",
            "report_schema": BACKTEST_PERFORMANCE_SCHEMA,
            "requested_parameters": {
                key: sanitize_parameter_value(value)
                for key, value in parameters.items()
            },
            "reports": reports,
            "summary": (
                "Retained sandboxed fixture backtest replay; no live engine, "
                "provider, broker, order or GTT action was executed."
            ),
        }
    for percent, message in steps:
        _progress(progress_callback, percent, message)
    parameters = job.parameters if isinstance(job.parameters, dict) else {}
    return {
        "execution_mode": EXECUTION_MODE,
        "live_provider_effect": False,
        "provider_requests": 0,
        "operation": job.operation,
        "fixture_label": "SANDBOXED_FIXTURE_ONLY",
        "sandbox_steps_completed": len(steps),
        "parameters": {
            key: sanitize_parameter_value(value) for key, value in parameters.items()
        },
        "summary": (
            "Deterministic sandbox fixture completed; no live provider data was "
            "fetched and no broker, order or GTT action occurred."
        ),
    }


def sanitize_parameter_value(value: object) -> object:
    if isinstance(value, (str, int, bool)) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        return [sanitize_parameter_value(item) for item in value[:32]]
    if isinstance(value, dict):
        return {
            str(key)[:64]: sanitize_parameter_value(item)
            for key, item in list(value.items())[:32]
        }
    return str(value)
