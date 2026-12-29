"""Authenticated Phase 7C-2 job pages and narrowly scoped JSON endpoints."""

from __future__ import annotations

import uuid
from typing import Any

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .inertia import render_inertia
from .jobs import (
    JobConflict,
    JobEngineUnavailable,
    JobNotFound,
    JobQueueUnavailable,
    JobValidationError,
    cancel_job,
    create_job,
    get_job_for_owner,
    job_reference,
    list_jobs_for_owner,
    operations_metadata,
    parse_json_body,
    preview_job,
    serialize_job,
)
from .views import _base_props


def _json_error(
    status: int,
    code: str,
    message: str,
    *,
    existing_job: Any = None,
    job: Any = None,
) -> JsonResponse:
    if status == 400:
        status_label = "REJECTED"
    elif status == 404:
        status_label = "UNAVAILABLE"
    elif status == 409:
        status_label = "CONFLICT"
    else:
        status_label = "UNAVAILABLE"
    payload: dict[str, Any] = {
        "status": status_label,
        "reason": code,
        "message": message,
    }
    if existing_job is not None:
        payload["existing_job"] = job_reference(existing_job)
    if job is not None:
        payload["job"] = serialize_job(job, include_events=True)
    return JsonResponse(payload, status=status)


def _parse_json_request(request: HttpRequest) -> Any:
    content_type = (request.content_type or "").split(";")[0].strip().lower()
    if content_type != "application/json":
        raise JobValidationError(
            "UNSUPPORTED_CONTENT_TYPE", "Content-Type must be application/json."
        )
    max_bytes = int(getattr(settings, "SWING_WEB_JOB_REQUEST_MAX_BYTES", 16_384))
    raw_length = request.META.get("CONTENT_LENGTH")
    if raw_length:
        try:
            if int(raw_length) > max_bytes:
                raise JobValidationError(
                    "REQUEST_TOO_LARGE", "Request body is too large."
                )
        except ValueError:
            pass
    return parse_json_body(request.body, max_bytes=max_bytes)


@require_GET
def jobs_view(request: HttpRequest) -> HttpResponse:
    jobs, truncated = list_jobs_for_owner(request.user)
    return render_inertia(
        request,
        "Jobs",
        {
            **_base_props(request),
            "jobs": [serialize_job(job) for job in jobs],
            "truncated": truncated,
            "operations": operations_metadata(),
        },
    )


@require_GET
def job_detail_view(request: HttpRequest, job_id: uuid.UUID) -> HttpResponse:
    try:
        job = get_job_for_owner(request.user, job_id)
    except JobNotFound:
        return render_inertia(
            request,
            "JobDetail",
            {
                **_base_props(request),
                "job": None,
                "reason": "JOB_NOT_FOUND",
            },
            status=404,
        )
    return render_inertia(
        request,
        "JobDetail",
        {
            **_base_props(request),
            "job": serialize_job(job, include_events=True),
            "reason": None,
        },
    )


@require_http_methods(["GET", "POST"])
def api_jobs(request: HttpRequest) -> JsonResponse:
    if request.method == "POST":
        return api_job_create(request)
    jobs, truncated = list_jobs_for_owner(request.user)
    return JsonResponse(
        {
            "status": "AVAILABLE",
            "reason": None,
            "jobs": [serialize_job(job) for job in jobs],
            "truncated": truncated,
        }
    )


@require_GET
def api_job_detail(request: HttpRequest, job_id: uuid.UUID) -> JsonResponse:
    try:
        job = get_job_for_owner(request.user, job_id)
    except JobNotFound:
        return _json_error(404, "JOB_NOT_FOUND", "Job not found.")
    return JsonResponse(
        {
            "status": "AVAILABLE",
            "reason": None,
            "job": serialize_job(job, include_events=True),
        }
    )


@require_POST
def api_job_preview(request: HttpRequest) -> JsonResponse:
    try:
        body = _parse_json_request(request)
        preview = preview_job(request.user, body)
    except JobValidationError as exc:
        return _json_error(400, exc.code, exc.message)
    except JobEngineUnavailable as exc:
        return _json_error(503, exc.code, exc.message)
    return JsonResponse(preview, status=200)


@require_POST
def api_job_create(request: HttpRequest) -> JsonResponse:
    try:
        body = _parse_json_request(request)
        job = create_job(request.user, body)
    except JobValidationError as exc:
        return _json_error(400, exc.code, exc.message)
    except JobConflict as exc:
        return _json_error(
            409,
            exc.code,
            exc.message,
            existing_job=exc.existing_job,
        )
    except JobEngineUnavailable as exc:
        return _json_error(503, exc.code, exc.message)
    except JobQueueUnavailable as exc:
        return _json_error(
            503,
            "QUEUE_UNAVAILABLE",
            "Job record was saved, but queue dispatch could not be confirmed; do not resubmit until reconciled.",
            existing_job=exc.existing_job,
        )
    return JsonResponse(
        {
            "status": "QUEUED",
            "reason": None,
            "job": serialize_job(job, include_events=True),
        },
        status=201,
    )


@require_POST
def api_job_cancel(request: HttpRequest, job_id: uuid.UUID) -> JsonResponse:
    try:
        job = cancel_job(request.user, job_id)
    except JobNotFound:
        return _json_error(404, "JOB_NOT_FOUND", "Job not found.")
    except JobConflict as exc:
        return _json_error(
            409,
            exc.code,
            exc.message,
            existing_job=exc.existing_job,
        )
    status_label = "CANCELLED" if job.status == "CANCELLED" else "CANCEL_REQUESTED"
    return JsonResponse(
        {
            "status": status_label,
            "reason": None,
            "job": serialize_job(job, include_events=True),
        }
    )
