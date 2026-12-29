from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class LoginAttempt(models.Model):
    """Hashed login throttle marker; raw identifiers and passwords are never stored."""

    key_hash = models.CharField(max_length=64, db_index=True)
    failed_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["key_hash", "failed_at"]),
        ]


class Watchlist(models.Model):
    """Owner-scoped research watchlist; isolated from scan inputs and eligibility."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="watchlists",
    )
    name = models.CharField(max_length=80)
    notes = models.TextField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                "owner",
                name="uniq_watchlist_owner_lower_name",
            ),
        ]


class WatchlistItem(models.Model):
    """Symbol tracked inside an owner's personal watchlist."""

    watchlist = models.ForeignKey(
        Watchlist,
        on_delete=models.CASCADE,
        related_name="items",
    )
    symbol = models.CharField(max_length=32)
    note = models.CharField(max_length=240, blank=True, default="")
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["symbol", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["watchlist", "symbol"],
                name="uniq_watchlist_item_symbol",
            ),
        ]


class ResearchJob(models.Model):
    """Owner-scoped bounded job record with explicit preview/confirmation state."""

    class Operation(models.TextChoices):
        COVERAGE_REFRESH = "coverage_refresh", "Coverage refresh"
        BOUNDED_SCAN = "bounded_scan", "Bounded scan"
        CUSTOM_RESEARCH = "custom_research", "Custom research"
        BOUNDED_DOWNLOAD = "bounded_download", "Bounded download"
        BACKTEST_RUN = "backtest_run", "Backtest run"

    class Status(models.TextChoices):
        QUEUED = "QUEUED", "Queued"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"
        CANCELLED = "CANCELLED", "Cancelled"

    class ExecutionMode(models.TextChoices):
        SANDBOXED_FIXTURE = "SANDBOXED_FIXTURE", "Sandboxed fixture"
        LOCAL_ENGINE = "LOCAL_ENGINE", "Local engine"
        UNAVAILABLE = "UNAVAILABLE", "Unavailable"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="research_jobs",
    )
    operation = models.CharField(max_length=32, choices=Operation.choices)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.QUEUED,
        db_index=True,
    )
    parameters = models.JSONField(default=dict)
    idempotency_key = models.CharField(max_length=64)
    impact_preview = models.JSONField(default=dict)
    provider_impact = models.BooleanField(default=False)
    confirmation_token_hash = models.CharField(max_length=64, blank=True, default="")
    confirmed_at = models.DateTimeField(null=True, blank=True)
    progress_percent = models.PositiveSmallIntegerField(default=0)
    progress_message = models.CharField(max_length=240, blank=True, default="")
    cancel_requested = models.BooleanField(default=False)
    attempt_count = models.PositiveSmallIntegerField(default=0)
    worker_id = models.CharField(max_length=128, blank=True, default="")
    lease_expires_at = models.DateTimeField(null=True, blank=True)
    result_summary = models.JSONField(default=dict)
    error_code = models.CharField(max_length=64, blank=True, default="")
    error_message = models.CharField(max_length=500, blank=True, default="")
    execution_mode = models.CharField(
        max_length=32,
        choices=ExecutionMode.choices,
        default=ExecutionMode.SANDBOXED_FIXTURE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["owner", "status", "created_at"],
                name="job_owner_status_created",
            ),
            models.Index(
                fields=["status", "lease_expires_at"],
                name="job_status_lease",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "idempotency_key"],
                name="uniq_job_owner_idempotency",
            ),
            models.CheckConstraint(
                condition=models.Q(progress_percent__gte=0, progress_percent__lte=100),
                name="job_progress_bounds",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    operation__in=[
                        "coverage_refresh",
                        "bounded_scan",
                        "custom_research",
                        "bounded_download",
                        "backtest_run",
                    ]
                ),
                name="job_operation_allowlist",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=[
                        "QUEUED",
                        "RUNNING",
                        "COMPLETED",
                        "FAILED",
                        "CANCELLED",
                    ]
                ),
                name="job_status_allowlist",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    execution_mode__in=[
                        "SANDBOXED_FIXTURE",
                        "LOCAL_ENGINE",
                        "UNAVAILABLE",
                    ]
                ),
                name="job_execution_mode_allowlist",
            ),
        ]


class JobAuditEvent(models.Model):
    """Append-only sanitized audit trail entry for one research job."""

    class EventType(models.TextChoices):
        PREVIEWED = "PREVIEWED", "Previewed"
        QUEUED = "QUEUED", "Queued"
        DUPLICATE_REJECTED = "DUPLICATE_REJECTED", "Duplicate rejected"
        STARTED = "STARTED", "Started"
        PROGRESS = "PROGRESS", "Progress"
        CANCEL_REQUESTED = "CANCEL_REQUESTED", "Cancel requested"
        CANCELLED = "CANCELLED", "Cancelled"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"
        RECOVERED = "RECOVERED", "Recovered"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.ForeignKey(
        ResearchJob,
        on_delete=models.CASCADE,
        related_name="audit_events",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="job_audit_events",
    )
    event_type = models.CharField(max_length=32, choices=EventType.choices)
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["job", "created_at"], name="audit_job_created"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    event_type__in=[
                        "PREVIEWED",
                        "QUEUED",
                        "DUPLICATE_REJECTED",
                        "STARTED",
                        "PROGRESS",
                        "CANCEL_REQUESTED",
                        "CANCELLED",
                        "COMPLETED",
                        "FAILED",
                        "RECOVERED",
                    ]
                ),
                name="audit_event_type_allowlist",
            ),
        ]
