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
    BACKTEST_CASH_PRESETS,
    BACKTEST_COST_BPS_MAX,
    BACKTEST_COST_BPS_MIN,
    BACKTEST_PROFILES,
    load_backtest_report,
    load_paper_report,
    validate_backtest_report,
)
from .inertia import render_inertia
from .jobs import serialize_job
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


def _stored_report(job: ResearchJob) -> tuple[dict[str, Any] | None, str | None]:
    if job.status != ResearchJob.Status.COMPLETED:
        return None, None
    summary = job.result_summary if isinstance(job.result_summary, dict) else {}
    raw_report = summary.get("report")
    if not isinstance(raw_report, dict):
        return None, "BACKTEST_REPORT_NOT_RETAINED"
    try:
        return validate_backtest_report(raw_report), None
    except ValueError:
        return None, "MALFORMED_BACKTEST_REPORT"


def _backtest_form_options() -> dict[str, Any]:
    return {
        "profiles": list(BACKTEST_PROFILES),
        "cash_presets": list(BACKTEST_CASH_PRESETS),
        "cost_bps_min": BACKTEST_COST_BPS_MIN,
        "cost_bps_max": BACKTEST_COST_BPS_MAX,
        "default_profile": "NIFTY_500",
        "default_cash_inr": 1_000_000,
        "default_cost_bps": 25,
        "execution_mode": "SANDBOXED_FIXTURE",
    }


@require_GET
def backtests_view(request: HttpRequest) -> HttpResponse:
    jobs, truncated = _backtest_jobs(request.user)
    retained = load_backtest_report()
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
                "report": None,
                "reportReason": "JOB_NOT_FOUND",
            },
            status=404,
        )
    report, report_reason = _stored_report(job)
    return render_inertia(
        request,
        "BacktestDetail",
        {
            **_base_props(request),
            "job": serialize_job(job),
            "report": report,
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
    retained = load_backtest_report()
    return JsonResponse(
        {
            "status": retained["status"],
            "reason": retained["reason"],
            "report": retained["report"],
            "jobs": [serialize_job(job) for job in jobs],
            "truncated": truncated,
            "execution_mode": "SANDBOXED_FIXTURE",
        }
    )


@require_GET
def api_paper(request: HttpRequest) -> JsonResponse:
    return JsonResponse(load_paper_report())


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
    report, report_reason = _stored_report(job)
    if report is None:
        return JsonResponse(
            {
                "status": "UNAVAILABLE",
                "reason": report_reason or "BACKTEST_REPORT_NOT_RETAINED",
            },
            status=503,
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
    response["Content-Disposition"] = f'attachment; filename="backtest-{job.id}.csv"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "no-store"
    return response
