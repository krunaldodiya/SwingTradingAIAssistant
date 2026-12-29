"""Redis/DB job worker lifecycle for Phase 7C-2."""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .job_executor import (
    JobCancelled,
    JobLeaseLost,
    LocalEngineError,
    LocalEngineNotWired,
    execute_operation,
)
from .jobs import (
    dequeue_job,
    log_job_audit_event,
    recover_stale_jobs,
    requeue_queued_jobs,
    sanitize_text,
)
from .market_data_source import sanitize_public_json
from .models import JobAuditEvent, ResearchJob

_WORKER_ID_RE = re.compile(r"[A-Za-z0-9._:-]{1,128}\Z")


def worker_identity() -> str:
    return f"worker-{uuid.uuid4().hex[:12]}"


def _safe_worker_id(value: object) -> str:
    if isinstance(value, str) and _WORKER_ID_RE.fullmatch(value):
        return value
    return worker_identity()


def _lease_deadline(now: datetime) -> datetime:
    seconds = int(getattr(settings, "SWING_WEB_JOB_LEASE_SECONDS", 30))
    return now + timedelta(seconds=seconds)


def _safe_result_summary(value: object) -> dict[str, Any]:
    try:
        sanitized = sanitize_public_json(value)
    except Exception:
        return {}
    return sanitized if isinstance(sanitized, dict) else {}


def claim_job(job_id: uuid.UUID, worker_id: str) -> ResearchJob | None:
    worker = _safe_worker_id(worker_id)
    with transaction.atomic():
        job = ResearchJob.objects.select_for_update().filter(pk=job_id).first()
        if job is None or job.status != ResearchJob.Status.QUEUED:
            return None
        now = timezone.now()
        if job.cancel_requested:
            job.status = ResearchJob.Status.CANCELLED
            job.progress_message = "Cancelled before start"
            job.finished_at = now
            job.lease_expires_at = None
            job.worker_id = ""
            job.save(
                update_fields=[
                    "status",
                    "progress_message",
                    "finished_at",
                    "lease_expires_at",
                    "worker_id",
                    "updated_at",
                ]
            )
            log_job_audit_event(
                job,
                JobAuditEvent.EventType.CANCELLED,
                details={"reason": "cancel_requested_before_start"},
            )
            return None
        job.status = ResearchJob.Status.RUNNING
        job.worker_id = worker
        job.lease_expires_at = _lease_deadline(now)
        job.attempt_count = int(job.attempt_count) + 1
        job.progress_percent = 0
        job.progress_message = "Started"
        if job.started_at is None:
            job.started_at = now
        job.finished_at = None
        job.error_code = ""
        job.error_message = ""
        job.save(
            update_fields=[
                "status",
                "worker_id",
                "lease_expires_at",
                "attempt_count",
                "progress_percent",
                "progress_message",
                "started_at",
                "finished_at",
                "error_code",
                "error_message",
                "updated_at",
            ]
        )
        log_job_audit_event(
            job,
            JobAuditEvent.EventType.STARTED,
            details={
                "attempt": int(job.attempt_count),
                "execution_mode": job.execution_mode,
            },
        )
        return job


def report_progress(
    job_id: uuid.UUID, worker_id: str, percent: int, message: str
) -> None:
    safe_message = sanitize_text(message, limit=240)
    bounded_percent = max(0, min(100, int(percent)))
    with transaction.atomic():
        job = ResearchJob.objects.select_for_update().filter(pk=job_id).first()
        if (
            job is None
            or job.status != ResearchJob.Status.RUNNING
            or job.worker_id != worker_id
        ):
            raise JobLeaseLost()
        if job.cancel_requested:
            raise JobCancelled()
        now = timezone.now()
        job.progress_percent = bounded_percent
        job.progress_message = safe_message
        job.lease_expires_at = _lease_deadline(now)
        job.save(
            update_fields=[
                "progress_percent",
                "progress_message",
                "lease_expires_at",
                "updated_at",
            ]
        )
        log_job_audit_event(
            job,
            JobAuditEvent.EventType.PROGRESS,
            details={"percent": bounded_percent, "message": safe_message},
        )


def _finish_cancelled(job: ResearchJob, *, reason: str) -> ResearchJob:
    job.status = ResearchJob.Status.CANCELLED
    job.cancel_requested = True
    job.progress_message = "Cancelled"
    job.finished_at = timezone.now()
    job.lease_expires_at = None
    job.save(
        update_fields=[
            "status",
            "cancel_requested",
            "progress_message",
            "finished_at",
            "lease_expires_at",
            "updated_at",
        ]
    )
    log_job_audit_event(
        job,
        JobAuditEvent.EventType.CANCELLED,
        details={"reason": reason},
    )
    return job


def cancel_running_job(job_id: uuid.UUID, worker_id: str) -> ResearchJob | None:
    with transaction.atomic():
        job = ResearchJob.objects.select_for_update().filter(pk=job_id).first()
        if (
            job is None
            or job.status != ResearchJob.Status.RUNNING
            or job.worker_id != worker_id
        ):
            return None
        return _finish_cancelled(job, reason="cancel_requested")


def failed_job(job_id: uuid.UUID, worker_id: str) -> ResearchJob | None:
    with transaction.atomic():
        job = ResearchJob.objects.select_for_update().filter(pk=job_id).first()
        if (
            job is None
            or job.status != ResearchJob.Status.RUNNING
            or job.worker_id != worker_id
        ):
            return None
        job.status = ResearchJob.Status.FAILED
        job.error_code = "EXECUTION_FAILED"
        job.error_message = "Sandboxed job execution failed."
        job.progress_message = "Failed"
        job.finished_at = timezone.now()
        job.lease_expires_at = None
        job.save(
            update_fields=[
                "status",
                "error_code",
                "error_message",
                "progress_message",
                "finished_at",
                "lease_expires_at",
                "updated_at",
            ]
        )
        log_job_audit_event(
            job,
            JobAuditEvent.EventType.FAILED,
            details={"error_code": "EXECUTION_FAILED"},
        )
        return job


def local_engine_unavailable(
    job_id: uuid.UUID,
    worker_id: str,
    *,
    code: str = "LOCAL_ENGINE_NOT_WIRED",
    message: str | None = None,
) -> ResearchJob | None:
    safe_code = (
        code
        if isinstance(code, str) and 1 <= len(code) <= 64
        else "LOCAL_ENGINE_FAILED"
    )
    if message is None:
        safe_message = (
            "Local engine execution is unavailable in this build; "
            "no fixture fallback was executed."
        )
    else:
        safe_message = sanitize_text(message, limit=480)
    with transaction.atomic():
        job = ResearchJob.objects.select_for_update().filter(pk=job_id).first()
        if (
            job is None
            or job.status != ResearchJob.Status.RUNNING
            or job.worker_id != worker_id
        ):
            return None
        job.status = ResearchJob.Status.FAILED
        job.execution_mode = ResearchJob.ExecutionMode.UNAVAILABLE.value
        job.error_code = safe_code
        job.error_message = safe_message
        job.progress_message = "Unavailable"
        job.finished_at = timezone.now()
        job.lease_expires_at = None
        job.save(
            update_fields=[
                "status",
                "execution_mode",
                "error_code",
                "error_message",
                "progress_message",
                "finished_at",
                "lease_expires_at",
                "updated_at",
            ]
        )
        log_job_audit_event(
            job,
            JobAuditEvent.EventType.FAILED,
            details={"error_code": safe_code},
        )
        return job


def complete_job(
    job_id: uuid.UUID, worker_id: str, result_summary: dict[str, Any]
) -> ResearchJob | None:
    safe_summary = _safe_result_summary(result_summary)
    with transaction.atomic():
        job = ResearchJob.objects.select_for_update().filter(pk=job_id).first()
        if (
            job is None
            or job.status != ResearchJob.Status.RUNNING
            or job.worker_id != worker_id
        ):
            return None
        if job.cancel_requested:
            return _finish_cancelled(job, reason="cancel_requested")
        job.status = ResearchJob.Status.COMPLETED
        job.progress_percent = 100
        job.progress_message = "Completed"
        job.result_summary = safe_summary
        job.error_code = ""
        job.error_message = ""
        job.finished_at = timezone.now()
        job.lease_expires_at = None
        job.save(
            update_fields=[
                "status",
                "progress_percent",
                "progress_message",
                "result_summary",
                "error_code",
                "error_message",
                "finished_at",
                "lease_expires_at",
                "updated_at",
            ]
        )
        log_job_audit_event(
            job,
            JobAuditEvent.EventType.COMPLETED,
            details={
                "execution_mode": job.execution_mode,
                "provider_requests": 0,
            },
        )
        return job


def process_job(job_id: uuid.UUID, worker_id: str | None = None) -> ResearchJob | None:
    worker = _safe_worker_id(worker_id)
    job = claim_job(job_id, worker)
    if job is None:
        return None
    try:
        summary = execute_operation(
            job,
            lambda percent, message: report_progress(job_id, worker, percent, message),
        )
    except JobCancelled:
        return cancel_running_job(job_id, worker)
    except JobLeaseLost:
        return None
    except LocalEngineNotWired as exc:
        return local_engine_unavailable(
            job_id, worker, code="LOCAL_ENGINE_NOT_WIRED", message=exc.message
        )
    except LocalEngineError as exc:
        return local_engine_unavailable(
            job_id, worker, code=exc.code, message=exc.message
        )
    except Exception:
        return failed_job(job_id, worker)
    return complete_job(job_id, worker, summary)


def _recovery_interval_seconds() -> float:
    lease_seconds = int(getattr(settings, "SWING_WEB_JOB_LEASE_SECONDS", 30))
    default_interval = max(1.0, min(float(lease_seconds) / 2.0, 5.0))
    configured = getattr(
        settings, "SWING_WEB_JOB_RECOVERY_INTERVAL_SECONDS", default_interval
    )
    return max(0.0, float(configured))


def _run_maintenance(*, recover: bool, requeue: bool) -> list[str]:
    recovered = recover_stale_jobs() if recover else []
    if requeue:
        requeue_queued_jobs()
    return recovered


def run_worker(
    *,
    once: bool = False,
    poll_timeout: int | None = None,
    worker_id: str | None = None,
    should_stop: Callable[[], bool] | None = None,
    recover: bool = True,
    requeue: bool = True,
    recovery_interval: float | None = None,
) -> int:
    worker = _safe_worker_id(worker_id)
    _run_maintenance(recover=recover, requeue=requeue)
    interval = (
        _recovery_interval_seconds()
        if recovery_interval is None
        else max(0.0, float(recovery_interval))
    )
    next_recovery_at = time.monotonic() + interval
    timeout = (
        int(getattr(settings, "SWING_WEB_JOB_POLL_TIMEOUT_SECONDS", 5))
        if poll_timeout is None
        else max(0, int(poll_timeout))
    )
    processed = 0
    while True:
        if should_stop is not None and should_stop():
            break
        if (recover or requeue) and time.monotonic() >= next_recovery_at:
            _run_maintenance(recover=recover, requeue=requeue)
            next_recovery_at = time.monotonic() + interval
        raw = dequeue_job(timeout if not once else min(timeout, 0))
        if raw is None:
            if once:
                break
            if (recover or requeue) and time.monotonic() >= next_recovery_at:
                _run_maintenance(recover=recover, requeue=requeue)
                next_recovery_at = time.monotonic() + interval
            continue
        try:
            job_id = uuid.UUID(str(raw))
        except (TypeError, ValueError):
            continue
        process_job(job_id, worker)
        processed += 1
        if once:
            break
    return processed
