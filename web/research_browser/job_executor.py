"""Deterministic sandboxed executor with isolated LOCAL_ENGINE subprocesses.

SANDBOXED_FIXTURE remains the default and performs no live provider HTTP
requests, broker actions, order placement or GTT changes.  When the explicit
``SWING_WEB_LOCAL_BACKTEST_ENABLED`` feature flag is enabled, ``LOCAL_ENGINE``
backtest jobs run a scrubbed, timeout-bounded subprocess worker and persist
only a strictly validated engine report envelope bound to the job.
"""

from __future__ import annotations

import contextlib
import json
import os
import resource
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from django.conf import settings

from .evaluation_source import (
    BACKTEST_ENGINE_SCHEMA,
    BACKTEST_ENGINE_SCHEMA_ALIASES,
    BACKTEST_PERFORMANCE_SCHEMA,
    BACKTEST_SCHEMA,
    LOCAL_ENGINE_JOB_SCHEMA,
    LOCAL_ENGINE_REQUEST_SCHEMA,
    BacktestProfileError,
    load_backtest_performance_suite,
    load_backtest_report,
    resolve_backtest_profile,
    validate_backtest_engine_report,
    validate_backtest_performance_report,
)
from .market_data_source import load_coverage_report
from .models import ResearchJob

EXECUTION_MODE = ResearchJob.ExecutionMode.SANDBOXED_FIXTURE.value
WEB_ROOT = Path(__file__).resolve().parent.parent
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
_LOCAL_ENGINE_STEPS: tuple[tuple[int, str], ...] = (
    (15, "Validating bounded local engine request"),
    (35, "Preparing bound isolated local engine worker"),
    (65, "Running isolated local engine worker"),
    (85, "Validating local engine report envelope"),
    (95, "Sealing immutable local engine report envelope"),
)


class JobCancelled(Exception):
    pass


class JobLeaseLost(Exception):
    pass


class LocalEngineError(Exception):
    code = "LOCAL_ENGINE_FAILED"
    message = "Local engine execution failed safely."

    def __init__(self, code: str | None = None, message: str | None = None) -> None:
        if code is not None:
            self.code = code
        if message is not None:
            self.message = message
        super().__init__(self.code)


class LocalEngineDisabled(LocalEngineError):
    code = "LOCAL_ENGINE_DISABLED"
    message = (
        "Local engine execution is disabled by SWING_WEB_LOCAL_BACKTEST_ENABLED; "
        "no fixture fallback was executed."
    )


class LocalEngineNotWired(LocalEngineError):
    code = "LOCAL_ENGINE_NOT_WIRED"
    message = (
        "Local engine execution is not available in this build; "
        "no fixture fallback was executed."
    )


# Injectable seam for offline deterministic unit tests of the full LOCAL_ENGINE
# path. It receives the bound request dict and may return a dict, bytes or JSON
# text. The default path invokes the isolated subprocess worker below.
LOCAL_ENGINE_RUNNER: Callable[[dict[str, Any]], Any] | None = None

_LOCAL_ENGINE_ERROR_MESSAGES: dict[str, str] = {
    "LOCAL_ENGINE_DISABLED": (
        "Local engine execution is disabled by SWING_WEB_LOCAL_BACKTEST_ENABLED; "
        "no fixture fallback was executed."
    ),
    "LOCAL_ENGINE_NOT_WIRED": (
        "Local engine execution is not available in this build; "
        "no fixture fallback was executed."
    ),
    "LOCAL_ENGINE_TIMEOUT": (
        "Isolated local engine worker exceeded its execution timeout; "
        "no fixture fallback was executed."
    ),
    "LOCAL_ENGINE_OUTPUT_TOO_LARGE": (
        "Isolated local engine worker output exceeded the bounded stdout limit; "
        "no fixture fallback was executed."
    ),
    "LOCAL_ENGINE_WORKER_FAILED": (
        "Isolated local engine worker exited unsuccessfully; "
        "no fixture fallback was executed."
    ),
    "LOCAL_ENGINE_CORRUPT_OUTPUT": (
        "Isolated local engine worker output was malformed; "
        "no fixture fallback was executed."
    ),
    "LOCAL_ENGINE_REPORT_INVALID": (
        "Isolated local engine report envelope failed strict validation; "
        "no fixture fallback was executed."
    ),
    "LOCAL_ENGINE_REPORT_SUBSTITUTION": (
        "Isolated local engine report did not match the requesting job binding; "
        "no fixture fallback was executed."
    ),
    "LOCAL_ENGINE_UNSUPPORTED_PROFILE": (
        "Requested profile is not supported for LOCAL_ENGINE execution; "
        "no fixture fallback was executed."
    ),
    "LOCAL_ENGINE_INVALID_PARAMETERS": (
        "Backtest job parameters are invalid for LOCAL_ENGINE execution; "
        "no fixture fallback was executed."
    ),
}


def _local_error(code: str) -> LocalEngineError:
    message = _LOCAL_ENGINE_ERROR_MESSAGES.get(
        code, "Local engine execution failed safely."
    )
    return LocalEngineError(code, message)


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


def _scrubbed_worker_env() -> dict[str, str]:
    """Minimal environment for the isolated worker; no secrets or DB URLs."""
    return {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "PYTHONPATH": str(WEB_ROOT),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "LC_ALL": "C.UTF-8",
        "LANG": "C.UTF-8",
    }


def _parse_strict_json(raw: bytes | str) -> Any:
    def _reject_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def _reject_constant(value: str) -> Any:
        raise ValueError(f"non-finite JSON constant: {value}")

    def _bounded_int(value: str) -> int:
        digits = value[1:] if value.startswith("-") else value
        if len(digits) > 24:
            raise ValueError("JSON integer exceeds bound")
        return int(value)

    text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw
    if not isinstance(text, str):
        raise ValueError("invalid worker output type")
    return json.loads(
        text,
        object_pairs_hook=_reject_pairs,
        parse_constant=_reject_constant,
        parse_int=_bounded_int,
        parse_float=float,
    )


def _worker_resource_limits(max_rss_kb: int, timeout_seconds: float):  # type: ignore[no-untyped-def]
    def _apply() -> None:
        if max_rss_kb > 0:
            limit = int(max_rss_kb) * 1024
            with contextlib.suppress(ValueError, OSError):
                resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        if timeout_seconds > 0:
            cpu = max(1, int(timeout_seconds) + 1)
            with contextlib.suppress(ValueError, OSError):
                resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))

    return _apply


def _run_local_engine_subprocess(request: dict[str, Any]) -> bytes:
    """Run the isolated engine worker with explicit bounds and scrubbed env."""
    timeout_seconds = float(
        getattr(settings, "SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS", 900)
    )
    max_stdout_bytes = int(
        getattr(settings, "SWING_WEB_LOCAL_BACKTEST_MAX_STDOUT_BYTES", 8_000_000)
    )
    max_rss_kb = int(
        getattr(settings, "SWING_WEB_LOCAL_BACKTEST_MAX_RSS_KB", 6_000_000)
    )
    if timeout_seconds <= 0 or max_stdout_bytes <= 0 or max_rss_kb <= 0:
        raise _local_error("LOCAL_ENGINE_DISABLED")
    payload = json.dumps(
        request,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    command = [sys.executable, "-m", "research_browser.local_engine_worker"]
    preexec = _worker_resource_limits(max_rss_kb, timeout_seconds)
    try:
        completed = subprocess.run(  # noqa: S603 - fixed interpreter/module argv
            command,
            input=payload,
            capture_output=True,
            timeout=timeout_seconds,
            env=_scrubbed_worker_env(),
            cwd=str(WEB_ROOT),
            shell=False,
            check=False,
            preexec_fn=preexec if os.name == "posix" else None,
        )
    except subprocess.TimeoutExpired:
        raise _local_error("LOCAL_ENGINE_TIMEOUT") from None
    except OSError:
        raise _local_error("LOCAL_ENGINE_WORKER_FAILED") from None
    stdout = completed.stdout if isinstance(completed.stdout, bytes) else b""
    stderr = completed.stderr if isinstance(completed.stderr, bytes) else b""
    if len(stdout) > max_stdout_bytes:
        raise _local_error("LOCAL_ENGINE_OUTPUT_TOO_LARGE")
    if completed.returncode != 0:
        # Never echo raw stderr/tracebacks/private paths into persisted state.
        _ = stderr
        raise _local_error("LOCAL_ENGINE_WORKER_FAILED")
    if not stdout:
        raise _local_error("LOCAL_ENGINE_CORRUPT_OUTPUT")
    return stdout


def _invoke_local_engine_runner(request: dict[str, Any]) -> Any:
    runner = LOCAL_ENGINE_RUNNER
    if runner is not None:
        return runner(request)
    return _run_local_engine_subprocess(request)


def _expected_engine_bindings(
    job: ResearchJob, parameters: dict[str, Any], run_revision: str
) -> dict[str, Any]:
    return {
        "expected_job_id": str(job.id),
        "expected_job_parameters": parameters,
        "expected_run_revision": run_revision,
        "expected_start_date": parameters["from_date"],
        "expected_end_date": parameters["to_date"],
        "expected_starting_capital_inr": parameters["starting_cash_inr"],
        "expected_cost_bps": parameters["cost_bps"],
        "expected_universe": "NIFTY_500",
    }


def _validate_engine_output(  # noqa: C901
    job: ResearchJob,
    parameters: dict[str, Any],
    run_revision: str,
    raw_output: Any,
) -> list[dict[str, Any]]:
    if isinstance(raw_output, Mapping):
        payload = dict(raw_output)
    else:
        try:
            payload = _parse_strict_json(raw_output)
        except (UnicodeError, ValueError, TypeError, json.JSONDecodeError):
            raise _local_error("LOCAL_ENGINE_CORRUPT_OUTPUT") from None
    if not isinstance(payload, dict):
        raise _local_error("LOCAL_ENGINE_CORRUPT_OUTPUT")
    raw_reports: list[Any]
    schema = payload.get("schema")
    if schema in BACKTEST_ENGINE_SCHEMA_ALIASES:
        if "reports" in payload:
            raise _local_error("LOCAL_ENGINE_CORRUPT_OUTPUT")
        raw_reports = [payload]
    elif schema == LOCAL_ENGINE_JOB_SCHEMA:
        allowed = {
            "schema",
            "execution_mode",
            "job_id",
            "run_revision",
            "reports",
        }
        if set(payload) - allowed or any(
            key not in payload
            for key in ("execution_mode", "job_id", "run_revision", "reports")
        ):
            raise _local_error("LOCAL_ENGINE_CORRUPT_OUTPUT")
        if payload["execution_mode"] != "LOCAL_ENGINE":
            raise _local_error("LOCAL_ENGINE_REPORT_INVALID")
        if payload["job_id"] != str(job.id) or payload["run_revision"] != run_revision:
            raise _local_error("LOCAL_ENGINE_REPORT_SUBSTITUTION")
        raw_reports = payload["reports"]
        if not isinstance(raw_reports, list):
            raise _local_error("LOCAL_ENGINE_CORRUPT_OUTPUT")
        if len(raw_reports) > 4:
            raise _local_error("LOCAL_ENGINE_REPORT_INVALID")
    else:
        raise _local_error("LOCAL_ENGINE_CORRUPT_OUTPUT")
    if not isinstance(raw_reports, list) or not raw_reports:
        raise _local_error("LOCAL_ENGINE_REPORT_INVALID")
    if len(raw_reports) > 4:
        raise _local_error("LOCAL_ENGINE_REPORT_INVALID")

    requested_canonical: dict[str, str] = {}
    for raw_profile in parameters["profiles"]:
        entry = resolve_backtest_profile(raw_profile)
        if not entry["local_engine_supported"]:
            raise _local_error("LOCAL_ENGINE_UNSUPPORTED_PROFILE")
        requested_canonical[entry["canonical_profile"]] = raw_profile
    validated: list[dict[str, Any]] = []
    seen_canonical: set[str] = set()
    bindings = _expected_engine_bindings(job, parameters, run_revision)
    for raw_report in raw_reports:
        if not isinstance(raw_report, dict):
            raise _local_error("LOCAL_ENGINE_REPORT_INVALID")
        requested_profile = raw_report.get("requested_profile")
        if type(requested_profile) is not str:
            raise _local_error("LOCAL_ENGINE_REPORT_INVALID")
        try:
            entry = resolve_backtest_profile(requested_profile)
        except BacktestProfileError:
            raise _local_error("LOCAL_ENGINE_REPORT_INVALID") from None
        if entry["canonical_profile"] not in requested_canonical:
            raise _local_error("LOCAL_ENGINE_REPORT_SUBSTITUTION")
        if requested_profile != requested_canonical[entry["canonical_profile"]]:
            raise _local_error("LOCAL_ENGINE_REPORT_SUBSTITUTION")
        try:
            report = validate_backtest_engine_report(
                raw_report,
                expected_profile=requested_profile,
                **bindings,
            )
        except BacktestProfileError:
            raise _local_error("LOCAL_ENGINE_UNSUPPORTED_PROFILE") from None
        except ValueError as exc:
            text = str(exc)
            if any(
                marker in text
                for marker in (
                    "job_id mismatch",
                    "run_revision mismatch",
                    "start_date mismatch",
                    "end_date mismatch",
                    "starting capital mismatch",
                    "cost_bps mismatch",
                    "universe mismatch",
                    "requested_profile mismatch",
                    "profile substitution",
                    "job parameter mismatch",
                    "profile not requested",
                    "canonical profile mismatch",
                )
            ):
                raise _local_error("LOCAL_ENGINE_REPORT_SUBSTITUTION") from None
            raise _local_error("LOCAL_ENGINE_REPORT_INVALID") from None
        canonical = report["profile"]
        if canonical in seen_canonical:
            raise _local_error("LOCAL_ENGINE_REPORT_INVALID")
        seen_canonical.add(canonical)
        validated.append(report)
    if seen_canonical != set(requested_canonical):
        raise _local_error("LOCAL_ENGINE_REPORT_SUBSTITUTION")
    order = {
        resolve_backtest_profile(profile)["canonical_profile"]: index
        for index, profile in enumerate(parameters["profiles"])
    }
    validated.sort(key=lambda item: order[item["profile"]])
    return validated


def run_local_engine_job(  # noqa: C901
    job: ResearchJob,
    progress_callback: ProgressCallback,
    *,
    runner: Callable[[dict[str, Any]], Any] | None = None,
) -> dict[str, Any]:
    """Execute one LOCAL_ENGINE backtest job in an isolated worker process."""
    if not bool(getattr(settings, "SWING_WEB_LOCAL_BACKTEST_ENABLED", False)):
        raise LocalEngineDisabled()
    from .jobs import (  # noqa: PLC0415 - avoid import cycle
        validate_operation_parameters,
    )

    if job.execution_mode != ResearchJob.ExecutionMode.LOCAL_ENGINE.value:
        raise _local_error("LOCAL_ENGINE_DISABLED")
    raw_parameters = job.parameters if isinstance(job.parameters, dict) else {}
    try:
        operation, parameters = validate_operation_parameters(
            ResearchJob.Operation.BACKTEST_RUN.value, raw_parameters
        )
    except Exception as exc:
        if getattr(exc, "code", None) == "UNSUPPORTED_PROFILE":
            raise _local_error("LOCAL_ENGINE_UNSUPPORTED_PROFILE") from None
        raise _local_error("LOCAL_ENGINE_INVALID_PARAMETERS") from None
    if operation != ResearchJob.Operation.BACKTEST_RUN.value:
        raise _local_error("LOCAL_ENGINE_INVALID_PARAMETERS")
    for raw_profile in parameters["profiles"]:
        try:
            entry = resolve_backtest_profile(raw_profile)
        except BacktestProfileError:
            raise _local_error("LOCAL_ENGINE_UNSUPPORTED_PROFILE") from None
        if not entry["local_engine_supported"]:
            raise _local_error("LOCAL_ENGINE_UNSUPPORTED_PROFILE")
    run_revision = str(
        getattr(
            settings, "SWING_WEB_LOCAL_BACKTEST_RUN_REVISION", "local-engine-worker@v1"
        )
    )
    data_root = getattr(settings, "SWING_WEB_LOCAL_BACKTEST_DATA_ROOT", None)
    request = {
        "schema": LOCAL_ENGINE_REQUEST_SCHEMA,
        "job_id": str(job.id),
        "run_revision": run_revision,
        "parameters": parameters,
    }
    if isinstance(data_root, (str, os.PathLike)) and str(data_root).strip():
        request["data_root"] = str(data_root)

    # Pre-run lease/cancel check and progress heartbeat.
    for percent, message in _LOCAL_ENGINE_STEPS[:2]:
        _progress(progress_callback, percent, message)

    active_runner = runner if runner is not None else _invoke_local_engine_runner
    try:
        raw_output = active_runner(request)
    except LocalEngineError:
        raise
    except (JobCancelled, JobLeaseLost):
        raise
    except (TimeoutError, subprocess.TimeoutExpired):
        raise _local_error("LOCAL_ENGINE_TIMEOUT") from None
    except Exception:
        raise _local_error("LOCAL_ENGINE_WORKER_FAILED") from None

    # Check lease/cancel after the worker returns and before accepting output.
    _progress(progress_callback, _LOCAL_ENGINE_STEPS[2][0], _LOCAL_ENGINE_STEPS[2][1])
    reports = _validate_engine_output(job, parameters, run_revision, raw_output)
    _progress(progress_callback, _LOCAL_ENGINE_STEPS[3][0], _LOCAL_ENGINE_STEPS[3][1])
    _progress(progress_callback, _LOCAL_ENGINE_STEPS[4][0], _LOCAL_ENGINE_STEPS[4][1])
    return {
        "execution_mode": ResearchJob.ExecutionMode.LOCAL_ENGINE.value,
        "live_engine_execution": True,
        "live_provider_effect": False,
        "provider_requests": 0,
        "operation": job.operation,
        "engine_label": "ISOLATED_LOCAL_ENGINE_SUBPROCESS",
        "report_schema": BACKTEST_ENGINE_SCHEMA,
        "requested_parameters": {
            key: sanitize_parameter_value(value) for key, value in parameters.items()
        },
        "run_revision": run_revision,
        "reports": reports,
        "summary": (
            "Validated isolated local engine replay completed; no provider, broker, "
            "order or GTT action was executed."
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
        if job.execution_mode == ResearchJob.ExecutionMode.LOCAL_ENGINE.value:
            return run_local_engine_job(job, progress_callback)
        if job.execution_mode != ResearchJob.ExecutionMode.SANDBOXED_FIXTURE.value:
            raise _local_error("LOCAL_ENGINE_DISABLED")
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
