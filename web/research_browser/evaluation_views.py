"""Read-only Phase 7E backtest and separate paper report views."""

from __future__ import annotations

import csv
import io
import uuid
from typing import Any

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET

from .evaluation_source import (
    BACKTEST_CASH_MAX,
    BACKTEST_CASH_MIN,
    BACKTEST_CASH_PRESETS,
    BACKTEST_COST_BPS_MAX,
    BACKTEST_COST_BPS_MIN,
    BACKTEST_DEFAULT_CASH_INR,
    BACKTEST_DEFAULT_COST_BPS,
    BACKTEST_DEFAULT_PROFILES,
    BACKTEST_LOCAL_EXECUTION_MODE,
    BACKTEST_MAX_DATE,
    BACKTEST_MAX_PROFILES,
    BACKTEST_MAX_SPAN_DAYS,
    BACKTEST_MIN_DATE,
    BACKTEST_PERFORMANCE_SCHEMA,
    BACKTEST_PROFILES,
    load_backtest_performance_suite,
    load_paper_report,
    validate_backtest_performance_report,
    validate_backtest_report,
)
from .inertia import render_inertia
from .jobs import configured_backtest_execution_mode, serialize_job
from .models import ResearchJob
from .views import _base_props
from .workspace_source import sanitize_csv_cell


def _backtest_jobs(owner: Any) -> tuple[list[ResearchJob], bool]:
    max_items = int(getattr(settings, "SWING_WEB_JOB_MAX_LIST", 100))
    rows = list(
        ResearchJob.objects.filter(owner=owner, operation="backtest_run").order_by(
            "-created_at", "-id"
        )[: max_items + 1]
    )
    return rows[:max_items], len(rows) > max_items


def _stored_reports(
    job: ResearchJob,
) -> tuple[list[dict[str, Any]] | None, dict[str, Any] | None, str | None]:
    if job.status != ResearchJob.Status.COMPLETED:
        return None, None, None
    summary = job.result_summary if isinstance(job.result_summary, dict) else {}
    raw_reports = summary.get("reports")
    if isinstance(raw_reports, list):
        if not raw_reports:
            return None, None, "BACKTEST_REPORT_NOT_RETAINED"
        if len(raw_reports) > BACKTEST_MAX_PROFILES:
            return None, None, "MALFORMED_BACKTEST_REPORT"
        try:
            reports = [
                validate_backtest_performance_report(item) for item in raw_reports
            ]
        except ValueError:
            return None, None, "MALFORMED_BACKTEST_REPORT"
        if len({item["profile"] for item in reports}) != len(reports):
            return None, None, "MALFORMED_BACKTEST_REPORT"
        return reports, None, None
    legacy_raw = summary.get("report")
    if isinstance(legacy_raw, dict):
        try:
            legacy = validate_backtest_report(legacy_raw)
        except ValueError:
            return None, None, "MALFORMED_BACKTEST_REPORT"
        return None, legacy, None
    return None, None, "BACKTEST_REPORT_NOT_RETAINED"


def _report_refs(
    reports: list[dict[str, Any]],
    legacy_report: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if legacy_report is not None:
        return [
            {
                "profile": legacy_report["profile"],
                "report_id": legacy_report["report_id"],
                "status": "COMPLETE",
                "synthetic": legacy_report["classification"]
                == "SANITIZED_SYNTHETIC_FIXTURE",
            }
        ]
    return [
        {
            "profile": report["profile"],
            "report_id": report["report_id"],
            "status": report["status"],
            "synthetic": report["synthetic"],
        }
        for report in reports
    ]


def _backtest_form_options() -> dict[str, Any]:
    execution_mode = configured_backtest_execution_mode()
    return {
        "profiles": list(BACKTEST_PROFILES),
        "max_profiles": BACKTEST_MAX_PROFILES,
        "cash_presets": list(BACKTEST_CASH_PRESETS),
        "cash_bounds": {
            "min": BACKTEST_CASH_MIN,
            "max": BACKTEST_CASH_MAX,
        },
        "date_bounds": {
            "min_date": BACKTEST_MIN_DATE.isoformat(),
            "max_date": BACKTEST_MAX_DATE.isoformat(),
            "max_span_days": BACKTEST_MAX_SPAN_DAYS,
        },
        "cost_bps_min": BACKTEST_COST_BPS_MIN,
        "cost_bps_max": BACKTEST_COST_BPS_MAX,
        "default_profile": BACKTEST_DEFAULT_PROFILES[0],
        "default_profiles": list(BACKTEST_DEFAULT_PROFILES),
        "default_cash_inr": BACKTEST_DEFAULT_CASH_INR,
        "default_cost_bps": BACKTEST_DEFAULT_COST_BPS,
        "execution_mode": execution_mode,
        "local_engine_enabled": execution_mode == BACKTEST_LOCAL_EXECUTION_MODE,
        "local_engine_wired": False,
    }


@require_GET
def backtests_view(request: HttpRequest) -> HttpResponse:
    jobs, truncated = _backtest_jobs(request.user)
    retained = load_backtest_performance_suite()
    return render_inertia(
        request,
        "Backtests",
        {
            **_base_props(request),
            "jobs": [serialize_job(job) for job in jobs],
            "truncated": truncated,
            "options": _backtest_form_options(),
            "retainedStatus": retained["status"],
            "retainedReason": retained["reason"],
        },
    )


@require_GET
def backtest_detail_view(request: HttpRequest, job_id: uuid.UUID) -> HttpResponse:
    job = (
        ResearchJob.objects.filter(
            pk=job_id,
            owner=request.user,
            operation="backtest_run",
        )
        .select_related("owner")
        .first()
    )
    if job is None:
        return render_inertia(
            request,
            "BacktestDetail",
            {
                **_base_props(request),
                "job": None,
                "reports": [],
                "legacyReport": None,
                "reportRefs": [],
                "reportReason": "JOB_NOT_FOUND",
            },
            status=404,
        )
    reports, legacy_report, report_reason = _stored_reports(job)
    resolved = reports or []
    return render_inertia(
        request,
        "BacktestDetail",
        {
            **_base_props(request),
            "job": serialize_job(job),
            "reports": resolved,
            "legacyReport": legacy_report,
            "reportRefs": _report_refs(resolved, legacy_report),
            "reportReason": report_reason,
        },
    )


@require_GET
def paper_view(request: HttpRequest) -> HttpResponse:
    return render_inertia(
        request,
        "Paper",
        {
            **_base_props(request),
            "paper": load_paper_report(),
        },
    )


@require_GET
def api_backtests(request: HttpRequest) -> JsonResponse:
    jobs, truncated = _backtest_jobs(request.user)
    retained = load_backtest_performance_suite()
    suite = retained.get("suite")
    reports = suite["reports"] if isinstance(suite, dict) else []
    return JsonResponse(
        {
            "status": retained["status"],
            "reason": retained["reason"],
            "schema": BACKTEST_PERFORMANCE_SCHEMA,
            "reports": reports,
            "jobs": [serialize_job(job) for job in jobs],
            "truncated": truncated,
            "execution_mode": configured_backtest_execution_mode(),
        }
    )


@require_GET
def api_backtest_detail(request: HttpRequest, job_id: uuid.UUID) -> JsonResponse:
    job = (
        ResearchJob.objects.filter(
            pk=job_id,
            owner=request.user,
            operation="backtest_run",
        )
        .select_related("owner")
        .first()
    )
    if job is None:
        return JsonResponse(
            {"status": "UNAVAILABLE", "reason": "JOB_NOT_FOUND"}, status=404
        )
    if job.status != ResearchJob.Status.COMPLETED:
        return JsonResponse(
            {
                "status": "UNAVAILABLE",
                "reason": "BACKTEST_NOT_COMPLETED",
                "job": serialize_job(job),
                "reports": [],
                "reportRefs": [],
            },
            status=409,
        )
    reports, legacy_report, report_reason = _stored_reports(job)
    if reports is None and legacy_report is None:
        return JsonResponse(
            {
                "status": "UNAVAILABLE",
                "reason": report_reason or "BACKTEST_REPORT_NOT_RETAINED",
                "job": serialize_job(job),
                "reports": [],
                "reportRefs": [],
            },
            status=503,
        )
    if legacy_report is not None:
        return JsonResponse(
            {
                "status": "AVAILABLE",
                "reason": None,
                "schema": legacy_report["schema"],
                "job": serialize_job(job),
                "report": legacy_report,
                "reports": [],
                "reportRefs": _report_refs([], legacy_report),
                "execution_mode": job.execution_mode,
            }
        )
    if reports is None:
        return JsonResponse(
            {
                "status": "UNAVAILABLE",
                "reason": report_reason or "BACKTEST_REPORT_NOT_RETAINED",
                "job": serialize_job(job),
                "reports": [],
                "reportRefs": [],
            },
            status=503,
        )
    return JsonResponse(
        {
            "status": "AVAILABLE",
            "reason": None,
            "schema": BACKTEST_PERFORMANCE_SCHEMA,
            "job": serialize_job(job),
            "reports": reports,
            "reportRefs": _report_refs(reports),
            "execution_mode": job.execution_mode,
        }
    )


@require_GET
def api_paper(request: HttpRequest) -> JsonResponse:
    return JsonResponse(load_paper_report())


def _select_export_report(
    raw_profiles: list[str],
    reports: list[dict[str, Any]] | None,
    legacy_report: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, tuple[int, str] | None]:
    if len(raw_profiles) > 1:
        return None, (400, "INVALID_PROFILE")
    if legacy_report is not None:
        if raw_profiles and raw_profiles[0] != legacy_report["profile"]:
            return None, (400, "INVALID_PROFILE")
        return legacy_report, None
    if reports is None:
        return None, (503, "BACKTEST_REPORT_NOT_RETAINED")
    if raw_profiles:
        requested_profile = raw_profiles[0]
        if requested_profile not in BACKTEST_PROFILES:
            return None, (400, "INVALID_PROFILE")
        found_report = next(
            (item for item in reports if item["profile"] == requested_profile),
            None,
        )
        if found_report is None:
            return None, (400, "INVALID_PROFILE")
        return found_report, None
    if len(reports) == 1:
        return reports[0], None
    return None, (400, "PROFILE_REQUIRED")


@require_GET
def export_backtest_trades_view(
    request: HttpRequest, job_id: uuid.UUID
) -> HttpResponse:
    job = ResearchJob.objects.filter(
        pk=job_id,
        owner=request.user,
        operation="backtest_run",
    ).first()
    if job is None:
        return JsonResponse(
            {"status": "UNAVAILABLE", "reason": "JOB_NOT_FOUND"}, status=404
        )
    if job.status != ResearchJob.Status.COMPLETED:
        return JsonResponse(
            {
                "status": "UNAVAILABLE",
                "reason": "BACKTEST_NOT_COMPLETED",
            },
            status=409,
        )
    reports, legacy_report, report_reason = _stored_reports(job)
    if reports is None and legacy_report is None:
        return JsonResponse(
            {
                "status": "UNAVAILABLE",
                "reason": report_reason or "BACKTEST_REPORT_NOT_RETAINED",
            },
            status=503,
        )
    report, err = _select_export_report(
        request.GET.getlist("profile"), reports, legacy_report
    )
    if err is not None or report is None:
        status_code, reason = err or (503, "BACKTEST_REPORT_NOT_RETAINED")
        return JsonResponse(
            {"status": "UNAVAILABLE", "reason": reason}, status=status_code
        )
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "trade_id",
            "position_id",
            "symbol",
            "entry_date",
            "exit_date",
            "entry_price_inr",
            "exit_price_inr",
            "quantity",
            "fees_inr",
            "net_pnl_inr",
            "holding_days",
            "entry_reason",
            "exit_reason",
            "entry_fill_ref",
            "exit_fill_ref",
        ]
    )
    for trade in report["trades"]:
        writer.writerow(
            [
                sanitize_csv_cell(trade.get("trade_id")),
                sanitize_csv_cell(trade.get("position_id")),
                sanitize_csv_cell(trade.get("symbol")),
                sanitize_csv_cell(trade.get("entry_date")),
                sanitize_csv_cell(trade.get("exit_date")),
                sanitize_csv_cell(trade.get("entry_price_inr")),
                sanitize_csv_cell(trade.get("exit_price_inr")),
                sanitize_csv_cell(trade.get("quantity")),
                sanitize_csv_cell(trade.get("fees_inr")),
                sanitize_csv_cell(trade.get("net_pnl_inr")),
                sanitize_csv_cell(trade.get("holding_days")),
                sanitize_csv_cell(trade.get("entry_reason")),
                sanitize_csv_cell(trade.get("exit_reason")),
                sanitize_csv_cell(trade.get("entry_fill_ref")),
                sanitize_csv_cell(trade.get("exit_fill_ref")),
            ]
        )
    response = HttpResponse(buffer.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="backtest-{job.id}-{report["profile"]}.csv"'
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "no-store"
    return response
