# ruff: noqa: S101, S105, S106
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from datetime import timedelta
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connections, transaction
from django.test import Client
from django.utils import timezone

from research_browser import job_executor, job_worker, jobs
from research_browser.jobs import (
    JobConflict,
    JobNotFound,
    JobQueueUnavailable,
    JobValidationError,
)
from research_browser.models import JobAuditEvent, ResearchJob

pytestmark = pytest.mark.django_db

PASSWORD = "ValidPass-7C2-Test!"
SCAN_PARAMS = {
    "profile": "NIFTY_100",
    "from_date": "2026-10-01",
    "to_date": "2026-12-24",
}
RESEARCH_PARAMS = {
    "symbol": "NORTHSTAR",
    "from_date": "2026-10-01",
    "to_date": "2026-12-24",
    "timeframe": "1d",
}
DOWNLOAD_PARAMS = {
    "symbol": "NORTHSTAR",
    "from_date": "2026-10-01",
    "to_date": "2026-12-24",
}


class FakeQueue:
    def __init__(self) -> None:
        self.items: list[str] = []
        self.keys: list[str] = []

    def lpush(self, key: str, value: str) -> int:
        self.keys.append(key)
        self.items.insert(0, str(value))
        return len(self.items)

    def lrange(self, key: str, start: int, end: int) -> list[str]:
        if end == -1:
            return list(self.items[start:])
        return list(self.items[start : end + 1])

    def rpop(self, key: str) -> str | None:
        return self.items.pop() if self.items else None

    def brpop(self, keys: list[str], timeout: int = 0) -> tuple[str, str] | None:
        if not self.items:
            return None
        return (keys[0], self.items.pop())

    def close(self) -> None:
        return None


@pytest.fixture(autouse=True)
def fake_queue(monkeypatch: pytest.MonkeyPatch) -> FakeQueue:
    queue = FakeQueue()
    monkeypatch.setattr(jobs, "_redis_client", lambda *_args, **_kwargs: queue)
    return queue


def _make_user(username: str = "owner7c2") -> Any:
    return get_user_model().objects.create_user(
        username=username,
        email=f"{username}@example.test",
        password=PASSWORD,
    )


def _page(response: Any) -> dict[str, Any]:
    if response.get("X-Inertia") == "true":
        return json.loads(response.content)
    match = re.search(
        rb'<script data-page="app" type="application/json">(.*?)</script>',
        response.content,
        re.DOTALL,
    )
    assert match is not None
    return json.loads(match.group(1).decode())


def _props(response: Any) -> dict[str, Any]:
    return _page(response)["props"]


def _client(username: str = "owner7c2") -> tuple[Client, Any]:
    user = _make_user(username)
    client = Client()
    response = client.post(
        "/login",
        {"identifier": username, "password": PASSWORD, "next": ""},
    )
    assert response.status_code == 302
    return client, user


def _post_json(
    client: Client,
    path: str,
    payload: object,
    *,
    csrf: str | None = None,
) -> Any:
    headers = {"HTTP_X_CSRFTOKEN": csrf} if csrf is not None else {}
    return client.post(
        path,
        data=json.dumps(payload),
        content_type="application/json",
        **headers,
    )


def _preview(user: Any, operation: str, parameters: dict[str, Any]) -> dict[str, Any]:
    return jobs.preview_job(user, {"operation": operation, "parameters": parameters})


def _create_job(user: Any, operation: str, parameters: dict[str, Any]) -> ResearchJob:
    preview = _preview(user, operation, parameters)
    payload: dict[str, Any] = {
        "operation": operation,
        "parameters": parameters,
    }
    if preview["requires_confirmation"]:
        payload["confirm_provider_impact"] = True
        payload["confirmation_token"] = preview["confirmation_token"]
    return jobs.create_job(user, payload)


def test_preview_allowlists_canonicalization_and_idempotency(
    fake_queue: FakeQueue,
) -> None:
    user = _make_user()

    coverage_first = _preview(user, "coverage_refresh", {})
    coverage_second = _preview(user, "coverage_refresh", {})
    assert coverage_first == coverage_second
    assert coverage_first["provider_impact"] is False
    assert coverage_first["requires_confirmation"] is False
    assert coverage_first["confirmation_token"] is None
    assert coverage_first["duplicate"] is False
    assert coverage_first["execution_mode"] == "SANDBOXED_FIXTURE"
    assert coverage_first["impact_preview"]["live_provider_calls"] == 0
    assert coverage_first["impact_preview"]["provider_impact"] is False
    assert coverage_first["idempotency_key"] == jobs.compute_idempotency_key(
        int(user.pk), "coverage_refresh", {}
    )

    scan_preview = _preview(user, "bounded_scan", SCAN_PARAMS)
    assert scan_preview["provider_impact"] is True
    assert scan_preview["requires_confirmation"] is True
    assert scan_preview["duplicate"] is False
    assert isinstance(scan_preview["confirmation_token"], str)
    assert scan_preview["confirmation_token"]
    assert scan_preview["execution_mode"] == "SANDBOXED_FIXTURE"
    assert scan_preview["impact_preview"]["provider_impact"] is True
    assert scan_preview["impact_preview"]["confirmation_required"] is True
    assert scan_preview["impact_preview"]["live_provider_calls"] == 0

    research_preview = _preview(user, "custom_research", RESEARCH_PARAMS)
    assert research_preview["parameters"]["segment"] == "NSE_EQ"
    assert research_preview["parameters"]["symbol"] == "NORTHSTAR"
    research_with_segment = _preview(
        user, "custom_research", {**RESEARCH_PARAMS, "segment": "NSE_EQ"}
    )
    assert (
        research_with_segment["idempotency_key"] == research_preview["idempotency_key"]
    )
    download_preview = _preview(user, "bounded_download", DOWNLOAD_PARAMS)
    assert download_preview["parameters"]["segment"] == "NSE_EQ"
    assert download_preview["provider_impact"] is True

    other_user = _make_user("other-preview")
    other_scan = _preview(other_user, "bounded_scan", SCAN_PARAMS)
    assert other_scan["idempotency_key"] != scan_preview["idempotency_key"]
    assert fake_queue.items == []


@pytest.mark.parametrize(
    ("operation", "parameters", "code"),
    (
        ("unknown_operation", {}, "INVALID_OPERATION"),
        ("coverage_refresh", {"symbol": "NORTHSTAR"}, "INVALID_PARAMETERS"),
        ("bounded_scan", {"profile": "NIFTY_100"}, "INVALID_PARAMETERS"),
        (
            "bounded_scan",
            {**SCAN_PARAMS, "extra": "value"},
            "INVALID_PARAMETERS",
        ),
        (
            "bounded_scan",
            {**SCAN_PARAMS, "profile": "NIFTY_500"},
            "INVALID_PROFILE",
        ),
        (
            "bounded_scan",
            {**SCAN_PARAMS, "profile": "nifty_100"},
            "INVALID_PROFILE",
        ),
        (
            "bounded_scan",
            {**SCAN_PARAMS, "profile": "../evil"},
            "INVALID_PROFILE",
        ),
        (
            "bounded_scan",
            {**SCAN_PARAMS, "profile": "https://evil.invalid"},
            "INVALID_PROFILE",
        ),
        (
            "bounded_scan",
            {**SCAN_PARAMS, "from_date": "2026-2-01"},
            "INVALID_DATE",
        ),
        (
            "bounded_scan",
            {**SCAN_PARAMS, "from_date": "2026-02-30"},
            "INVALID_DATE",
        ),
        (
            "bounded_scan",
            {**SCAN_PARAMS, "from_date": "2021-12-31"},
            "UNSUPPORTED_DATE",
        ),
        (
            "bounded_scan",
            {
                "profile": "NIFTY_100",
                "from_date": "2026-12-24",
                "to_date": "2026-10-01",
            },
            "INVALID_DATE_RANGE",
        ),
        (
            "bounded_scan",
            {
                "profile": "NIFTY_100",
                "from_date": "2024-12-01",
                "to_date": "2025-12-31",
            },
            "DATE_RANGE_TOO_WIDE",
        ),
        (
            "custom_research",
            {**RESEARCH_PARAMS, "symbol": "../evil"},
            "INVALID_SYMBOL",
        ),
        (
            "custom_research",
            {**RESEARCH_PARAMS, "symbol": "northstar"},
            "INVALID_SYMBOL",
        ),
        (
            "custom_research",
            {**RESEARCH_PARAMS, "symbol": "NORTHSTAR;rm -rf /"},
            "INVALID_SYMBOL",
        ),
        (
            "custom_research",
            {**RESEARCH_PARAMS, "symbol": "https://evil.invalid"},
            "INVALID_SYMBOL",
        ),
        (
            "custom_research",
            {**RESEARCH_PARAMS, "timeframe": "2h"},
            "UNSUPPORTED_TIMEFRAME",
        ),
        (
            "custom_research",
            {**RESEARCH_PARAMS, "segment": "NSE_FO"},
            "UNSUPPORTED_SEGMENT",
        ),
        (
            "custom_research",
            {**RESEARCH_PARAMS, "extra": "x"},
            "INVALID_PARAMETERS",
        ),
        (
            "bounded_download",
            {**DOWNLOAD_PARAMS, "symbol": "/home/alice/file"},
            "INVALID_SYMBOL",
        ),
        (
            "bounded_download",
            {**DOWNLOAD_PARAMS, "from_date": "2024-12-01", "to_date": "2025-12-31"},
            "DATE_RANGE_TOO_WIDE",
        ),
        ("coverage_refresh", {"flag": True}, "INVALID_PARAMETERS"),
        ("coverage_refresh", {"count": 1}, "INVALID_PARAMETERS"),
        ("coverage_refresh", {"nested": {"x": "y"}}, "INVALID_PARAMETERS"),
        ("bounded_scan", [], "INVALID_PARAMETERS"),
    ),
)
def test_parameter_validation_rejects_bad_bounds_and_injection(
    operation: str, parameters: Any, code: str
) -> None:
    user = _make_user()
    with pytest.raises(JobValidationError) as exc_info:
        _preview(user, operation, parameters)
    assert exc_info.value.code == code


def test_preview_json_parsing_rejects_duplicates_nonfinite_and_oversize(
    settings: Any,
) -> None:
    client, _ = _client()
    invalid_bodies = (
        '{"operation":"coverage_refresh","parameters":{},"operation":"bounded_scan"}',
        '{"operation":"bounded_scan","parameters":{"profile":"NIFTY_100","from_date":"2026-01-01","to_date":"2026-12-31","x":NaN}}',
        '{"operation":"bounded_scan","parameters":{"profile":"NIFTY_100","from_date":"2026-01-01","to_date":"2026-12-31","x":1e999}}',
        "not-json",
        "[]",
    )
    for body in invalid_bodies:
        response = client.post(
            "/api/jobs/preview", data=body, content_type="application/json"
        )
        assert response.status_code == 400, body
        assert response.json()["status"] == "REJECTED"

    missing_key = _post_json(client, "/api/jobs/preview", {})
    assert missing_key.status_code == 400
    assert missing_key.json()["reason"] == "INVALID_REQUEST"
    extra_key = _post_json(
        client,
        "/api/jobs/preview",
        {"operation": "coverage_refresh", "parameters": {}, "extra": "x"},
    )
    assert extra_key.status_code == 400
    assert extra_key.json()["reason"] == "INVALID_REQUEST"
    wrong_content = client.post(
        "/api/jobs/preview", data="{}", content_type="text/plain"
    )
    assert wrong_content.status_code == 400
    assert wrong_content.json()["reason"] == "UNSUPPORTED_CONTENT_TYPE"
    settings.SWING_WEB_JOB_REQUEST_MAX_BYTES = 50
    too_large = client.post(
        "/api/jobs/preview",
        data=json.dumps({"operation": "coverage_refresh", "parameters": {}})
        + " " * 100,
        content_type="application/json",
    )
    assert too_large.status_code == 400
    assert too_large.json()["reason"] == "REQUEST_TOO_LARGE"
    assert ResearchJob.objects.count() == 0


def test_provider_confirmation_token_failures_and_success(
    fake_queue: FakeQueue, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = _make_user("token-owner")
    other = _make_user("token-other")
    preview = _preview(owner, "bounded_scan", SCAN_PARAMS)
    token = preview["confirmation_token"]
    assert isinstance(token, str)
    base_payload = {"operation": "bounded_scan", "parameters": SCAN_PARAMS}

    with pytest.raises(JobValidationError) as exc_info:
        jobs.create_job(owner, base_payload)
    assert exc_info.value.code == "CONFIRMATION_REQUIRED"
    with pytest.raises(JobValidationError) as exc_info:
        jobs.create_job(
            owner,
            {
                **base_payload,
                "confirm_provider_impact": False,
                "confirmation_token": token,
            },
        )
    assert exc_info.value.code == "CONFIRMATION_REQUIRED"
    with pytest.raises(JobValidationError) as exc_info:
        jobs.create_job(owner, {**base_payload, "confirm_provider_impact": True})
    assert exc_info.value.code == "CONFIRMATION_REQUIRED"
    for bad_token in ("bad", token + "x", token.replace(".", "x", 1), "a.b"):
        with pytest.raises(JobValidationError) as exc_info:
            jobs.create_job(
                owner,
                {
                    **base_payload,
                    "confirm_provider_impact": True,
                    "confirmation_token": bad_token,
                },
            )
        assert exc_info.value.code == "CONFIRMATION_INVALID"
    with pytest.raises(JobValidationError) as exc_info:
        jobs.create_job(
            other,
            {
                **base_payload,
                "confirm_provider_impact": True,
                "confirmation_token": token,
            },
        )
    assert exc_info.value.code == "CONFIRMATION_INVALID"
    with pytest.raises(JobValidationError) as exc_info:
        jobs.create_job(
            owner,
            {
                "operation": "bounded_scan",
                "parameters": {**SCAN_PARAMS, "profile": "NIFTY_200"},
                "confirm_provider_impact": True,
                "confirmation_token": token,
            },
        )
    assert exc_info.value.code == "CONFIRMATION_INVALID"
    future = time.time() + 10_000
    with monkeypatch.context() as scoped:
        scoped.setattr(jobs.time, "time", lambda: future)
        with pytest.raises(JobValidationError) as exc_info:
            jobs.create_job(
                owner,
                {
                    **base_payload,
                    "confirm_provider_impact": True,
                    "confirmation_token": token,
                },
            )
        assert exc_info.value.code == "CONFIRMATION_EXPIRED"
    assert ResearchJob.objects.count() == 0

    job = jobs.create_job(
        owner,
        {
            **base_payload,
            "confirm_provider_impact": True,
            "confirmation_token": token,
        },
    )
    assert job.status == "QUEUED"
    assert job.provider_impact is True
    assert job.confirmed_at is not None
    assert len(job.confirmation_token_hash) == 64
    assert job.confirmation_token_hash != token
    assert job.execution_mode == "SANDBOXED_FIXTURE"
    assert fake_queue.items == [str(job.id)]
    event_types = list(
        job.audit_events.order_by("created_at", "id").values_list(
            "event_type", flat=True
        )
    )
    assert event_types == ["PREVIEWED", "QUEUED"]

    with pytest.raises(JobConflict) as conflict:
        jobs.create_job(
            owner,
            {
                **base_payload,
                "confirm_provider_impact": True,
                "confirmation_token": token,
            },
        )
    assert conflict.value.code == "DUPLICATE_JOB"
    assert conflict.value.existing_job is not None
    assert conflict.value.existing_job.pk == job.pk
    serialized = jobs.serialize_job(job, include_events=True)
    assert "confirmation_token_hash" not in serialized
    assert token not in json.dumps(serialized)


def test_coverage_refresh_creation_and_duplicate_protection(
    fake_queue: FakeQueue,
) -> None:
    client, user = _client()
    preview = _post_json(
        client,
        "/api/jobs/preview",
        {"operation": "coverage_refresh", "parameters": {}},
    )
    assert preview.status_code == 200
    assert preview.json()["provider_impact"] is False
    assert preview.json()["confirmation_token"] is None

    created = _post_json(
        client,
        "/api/jobs",
        {"operation": "coverage_refresh", "parameters": {}},
    )
    assert created.status_code == 201
    created_job = created.json()["job"]
    assert created_job["status"] == "QUEUED"
    assert created_job["provider_impact"] is False
    assert created_job["confirmed_at"] is None
    assert created_job["execution_mode"] == "SANDBOXED_FIXTURE"
    assert created_job["parameters"] == {}
    assert fake_queue.items == [created_job["id"]]
    job = ResearchJob.objects.get(pk=created_job["id"])
    assert job.owner_id == user.pk

    duplicate_preview = _post_json(
        client,
        "/api/jobs/preview",
        {"operation": "coverage_refresh", "parameters": {}},
    )
    assert duplicate_preview.status_code == 200
    assert duplicate_preview.json()["duplicate"] is True
    assert duplicate_preview.json()["existing_job"]["id"] == str(job.id)
    assert duplicate_preview.json()["existing_job"]["status"] == "QUEUED"

    duplicate = _post_json(
        client,
        "/api/jobs",
        {"operation": "coverage_refresh", "parameters": {}},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["reason"] == "DUPLICATE_JOB"
    assert duplicate.json()["existing_job"]["id"] == str(job.id)
    assert duplicate.json()["existing_job"]["status"] == "QUEUED"
    assert ResearchJob.objects.count() == 1
    assert fake_queue.items == [str(job.id)]
    event_types = list(
        job.audit_events.order_by("created_at", "id").values_list(
            "event_type", flat=True
        )
    )
    assert event_types == ["PREVIEWED", "QUEUED", "DUPLICATE_REJECTED"]
    assert "NORTHSTAR" not in created.content.decode()


@pytest.mark.django_db(transaction=True)
def test_concurrent_duplicate_protection_uses_database_constraint(
    fake_queue: FakeQueue, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = _make_user()
    barrier = threading.Barrier(2)
    real_lookup = jobs._existing_job_for_key

    def _raced_lookup(owner: Any, key: str) -> ResearchJob | None:
        result = real_lookup(owner, key)
        barrier.wait(timeout=5)
        return result

    monkeypatch.setattr(jobs, "_existing_job_for_key", _raced_lookup)
    results: list[Any] = []
    errors: list[BaseException] = []

    def _worker() -> None:
        try:
            results.append(
                jobs.create_job(
                    user,
                    {"operation": "coverage_refresh", "parameters": {}},
                )
            )
        except BaseException as exc:  # pragma: no cover - asserted below
            errors.append(exc)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=_worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
        assert not thread.is_alive()
    assert len(results) == 1
    assert len(errors) == 1
    assert isinstance(errors[0], JobConflict)
    assert errors[0].code == "DUPLICATE_JOB"
    assert ResearchJob.objects.count() == 1
    assert len(fake_queue.items) == 1


def test_redis_unavailable_preserves_job_and_blocks_duplicate_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = _client()

    def _raise() -> Any:
        raise RuntimeError("redis://secret-user:secret-pass@redis:6379/0 down")

    monkeypatch.setattr(jobs, "_redis_client", _raise)
    response = _post_json(
        client,
        "/api/jobs",
        {"operation": "coverage_refresh", "parameters": {}},
    )
    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "UNAVAILABLE"
    assert payload["reason"] == "QUEUE_UNAVAILABLE"
    assert (
        payload["message"]
        == "Job record was saved, but queue dispatch could not be confirmed; do not resubmit until reconciled."
    )
    assert "secret" not in response.content.decode()
    assert ResearchJob.objects.count() == 1
    saved = ResearchJob.objects.get()
    assert payload["existing_job"]["id"] == str(saved.id)
    assert saved.status == ResearchJob.Status.QUEUED
    assert JobAuditEvent.objects.filter(job=saved).count() == 3
    preview = _post_json(
        client,
        "/api/jobs/preview",
        {"operation": "coverage_refresh", "parameters": {}},
    )
    assert preview.json()["duplicate"] is True
    retry = _post_json(
        client,
        "/api/jobs",
        {"operation": "coverage_refresh", "parameters": {}},
    )
    assert retry.status_code == 409
    assert retry.json()["reason"] == "DUPLICATE_JOB"
    assert ResearchJob.objects.count() == 1


def test_auth_csrf_methods_headers_and_owner_isolation() -> None:
    anonymous = Client()
    client, owner = _client("owner-a")
    job = _create_job(owner, "coverage_refresh", {})

    for page in ("/jobs/", f"/jobs/{job.id}/"):
        anon_page = anonymous.get(page)
        assert anon_page.status_code == 302
        assert "/login" in anon_page["Location"]
        assert anonymous.get(page, HTTP_X_INERTIA="true").status_code == 401
        assert anonymous.post(page).status_code == 302
    for api in (
        "/api/jobs",
        f"/api/jobs/{job.id}",
        f"/api/jobs/{job.id}/cancel",
    ):
        assert anonymous.get(api).status_code == 401
        assert anonymous.post(api).status_code == 401
    assert anonymous.post("/api/jobs/preview", data={}).status_code == 401
    assert anonymous.post("/api/jobs", data={}).status_code == 401

    for url, method in (
        ("/jobs/", "post"),
        (f"/jobs/{job.id}/", "post"),
        ("/api/jobs", "delete"),
        ("/api/jobs", "put"),
        (f"/api/jobs/{job.id}", "post"),
        ("/api/jobs/preview", "get"),
        (f"/api/jobs/{job.id}/cancel", "get"),
    ):
        method_call = getattr(client, method)
        response = method_call(url)
        assert response.status_code == 405, (method, url)
    assert client.delete(f"/api/jobs/{job.id}/cancel").status_code == 405
    assert client.put("/api/jobs/preview").status_code == 405

    for page_path in ("/jobs/", f"/jobs/{job.id}/"):
        response = client.get(page_path)
        assert response.status_code == 200
        page = _page(response)
        assert page["encryptHistory"] is True
        assert response["Cache-Control"].startswith("no-store")
        assert "frame-ancestors 'none'" in response["Content-Security-Policy"]
        assert response["X-Content-Type-Options"] == "nosniff"
        partial = client.get(page_path, HTTP_X_INERTIA="true")
        assert partial.status_code == 200
        assert partial["X-Inertia"] == "true"
        assert json.loads(partial.content)["encryptHistory"] is True
    api_response = client.get("/api/jobs")
    assert api_response.status_code == 200
    assert api_response["Cache-Control"].startswith("no-store")
    assert "frame-ancestors 'none'" in api_response["Content-Security-Policy"]
    assert api_response["X-Content-Type-Options"] == "nosniff"

    other_client, other = _client("owner-b")
    other_job = _create_job(other, "coverage_refresh", {})
    assert other_job.pk != job.pk
    denied_page = other_client.get(f"/jobs/{job.id}/")
    assert denied_page.status_code == 404
    denied_props = _page(denied_page)["props"]
    assert denied_props["job"] is None
    assert denied_props["reason"] == "JOB_NOT_FOUND"
    denied_api = other_client.get(f"/api/jobs/{job.id}")
    assert denied_api.status_code == 404
    assert denied_api.json()["reason"] == "JOB_NOT_FOUND"
    assert other_client.post(f"/api/jobs/{job.id}/cancel").status_code == 404
    listed = other_client.get("/api/jobs").json()
    assert [entry["id"] for entry in listed["jobs"]] == [str(other_job.id)]
    preview_other = _post_json(
        other_client,
        "/api/jobs/preview",
        {"operation": "coverage_refresh", "parameters": {}},
    )
    assert preview_other.json()["duplicate"] is True
    assert preview_other.json()["existing_job"]["id"] == str(other_job.id)
    assert other_client.get("/jobs/").status_code == 200

    csrf_client = Client(enforce_csrf_checks=True)
    csrf_user = _make_user("csrf-owner")
    login_page = csrf_client.get("/login")
    login_token = _props(login_page)["csrfToken"]
    login = csrf_client.post(
        "/login",
        {
            "identifier": "csrf-owner",
            "password": PASSWORD,
            "csrfmiddlewaretoken": login_token,
            "next": "",
        },
    )
    assert login.status_code == 302
    page_token = _props(csrf_client.get("/jobs/"))["csrfToken"]
    preview_payload = {"operation": "coverage_refresh", "parameters": {}}
    assert (
        _post_json(csrf_client, "/api/jobs/preview", preview_payload).status_code == 403
    )
    assert (
        _post_json(
            csrf_client,
            "/api/jobs/preview",
            preview_payload,
            csrf=page_token,
        ).status_code
        == 200
    )
    assert _post_json(csrf_client, "/api/jobs", preview_payload).status_code == 403
    created = _post_json(
        csrf_client,
        "/api/jobs",
        preview_payload,
        csrf=page_token,
    )
    assert created.status_code == 201
    created_id = created.json()["job"]["id"]
    assert (
        _post_json(csrf_client, f"/api/jobs/{created_id}/cancel", {}).status_code == 403
    )
    cancelled = _post_json(
        csrf_client,
        f"/api/jobs/{created_id}/cancel",
        {},
        csrf=page_token,
    )
    assert cancelled.status_code == 200
    assert csrf_user is not None


def test_worker_executes_sandboxed_jobs_with_progress_and_audit(
    fake_queue: FakeQueue,
) -> None:
    user = _make_user()
    coverage_job = _create_job(user, "coverage_refresh", {})
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-test-1",
    )
    coverage_job.refresh_from_db()
    assert coverage_job.status == "COMPLETED"
    assert coverage_job.progress_percent == 100
    assert coverage_job.progress_message == "Completed"
    assert coverage_job.attempt_count == 1
    assert coverage_job.worker_id == "worker-test-1"
    assert coverage_job.lease_expires_at is None
    assert coverage_job.started_at is not None
    assert coverage_job.finished_at is not None
    assert coverage_job.error_code == ""
    assert coverage_job.error_message == ""
    result = coverage_job.result_summary
    assert result["execution_mode"] == "SANDBOXED_FIXTURE"
    assert result["live_provider_effect"] is False
    assert result["provider_requests"] == 0
    assert result["fixture_label"] == "RETAINED_SNAPSHOT_READ_ONLY"
    assert result["snapshot_status"] == "AVAILABLE"
    assert result["overall_state"] == "PROVISIONAL"
    assert result["planned_count"] == 3
    events = list(
        coverage_job.audit_events.order_by("created_at", "id").values_list(
            "event_type", flat=True
        )
    )
    assert events[:4] == ["PREVIEWED", "QUEUED", "STARTED", "PROGRESS"]
    assert "COMPLETED" in events
    assert events[-1] == "COMPLETED"
    progress_events = list(
        coverage_job.audit_events.filter(event_type="PROGRESS")
        .order_by("created_at", "id")
        .values_list("details", flat=True)
    )
    assert [item["percent"] for item in progress_events] == [20, 55, 85]
    assert all(
        event.actor is None
        for event in coverage_job.audit_events.exclude(
            event_type__in=["PREVIEWED", "QUEUED"]
        )
    )

    scan_job = _create_job(user, "bounded_scan", SCAN_PARAMS)
    fake_queue.items = [str(scan_job.id)]
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-test-1",
    )
    scan_job.refresh_from_db()
    assert scan_job.status == "COMPLETED"
    assert scan_job.result_summary["execution_mode"] == "SANDBOXED_FIXTURE"
    assert scan_job.result_summary["live_provider_effect"] is False
    assert scan_job.result_summary["provider_requests"] == 0
    assert scan_job.result_summary["fixture_label"] == "SANDBOXED_FIXTURE_ONLY"
    assert scan_job.result_summary["parameters"]["profile"] == "NIFTY_100"
    assert scan_job.confirmed_at is not None
    assert fake_queue.keys


@pytest.mark.parametrize(
    ("operation", "parameters"),
    (
        ("bounded_scan", SCAN_PARAMS),
        ("custom_research", RESEARCH_PARAMS),
        ("bounded_download", DOWNLOAD_PARAMS),
    ),
)
def test_worker_completes_each_provider_impact_sandboxed_operation(
    fake_queue: FakeQueue,
    operation: str,
    parameters: dict[str, Any],
) -> None:
    user = _make_user()
    job = _create_job(user, operation, parameters)
    fake_queue.items = [str(job.id)]
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-op",
    )
    job.refresh_from_db()
    assert job.status == "COMPLETED"
    assert job.result_summary["execution_mode"] == "SANDBOXED_FIXTURE"
    assert job.result_summary["live_provider_effect"] is False
    assert job.result_summary["provider_requests"] == 0
    assert job.result_summary["fixture_label"] == "SANDBOXED_FIXTURE_ONLY"
    assert job.result_summary["operation"] == operation
    assert job.result_summary["parameters"]
    progress = list(
        job.audit_events.filter(event_type="PROGRESS")
        .order_by("created_at", "id")
        .values_list("details", flat=True)
    )
    assert len(progress) == 4
    assert progress[-1]["percent"] == 85


def test_worker_failure_is_sanitized_and_no_private_text_leaks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, user = _client()
    job = _create_job(user, "coverage_refresh", {})
    secret_text = (
        "failed at /home/alice/SwingTradingAIAssistantData/secret "
        "https://evil.invalid/x?token=never " + "a" * 50_000
    )

    def _explode(_job: Any, _callback: Any) -> dict[str, Any]:
        raise RuntimeError(secret_text)

    monkeypatch.setattr(job_worker, "execute_operation", _explode)
    started = time.monotonic()
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-fail",
    )
    assert time.monotonic() - started < 2.0
    job.refresh_from_db()
    assert job.status == "FAILED"
    assert job.error_code == "EXECUTION_FAILED"
    assert job.error_message == "Sandboxed job execution failed."
    assert job.progress_message == "Failed"
    assert job.finished_at is not None
    assert job.lease_expires_at is None
    failed_event = job.audit_events.filter(event_type="FAILED").get()
    assert failed_event.details == {"error_code": "EXECUTION_FAILED"}
    response = client.get(f"/api/jobs/{job.id}")
    body = response.content.decode()
    assert response.status_code == 200
    assert "alice" not in body.lower()
    assert "evil.invalid" not in body
    assert "token=never" not in body
    assert "SwingTradingAIAssistantData" not in body
    assert response.json()["job"]["error_message"] == "Sandboxed job execution failed."


def test_cancel_queued_job_immediately_and_finished_job_rejected(
    fake_queue: FakeQueue,
) -> None:
    client, user = _client()
    job = _create_job(user, "coverage_refresh", {})
    response = _post_json(client, f"/api/jobs/{job.id}/cancel", {})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "CANCELLED"
    assert body["job"]["status"] == "CANCELLED"
    assert body["job"]["cancel_requested"] is True
    assert body["job"]["finished_at"] is not None
    job.refresh_from_db()
    events = list(
        job.audit_events.order_by("created_at", "id").values_list(
            "event_type", flat=True
        )
    )
    assert events[-2:] == ["CANCEL_REQUESTED", "CANCELLED"]
    assert fake_queue.items

    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-cancel-skip",
    )
    job.refresh_from_db()
    assert job.status == "CANCELLED"
    assert job.attempt_count == 0

    idempotent = _post_json(client, f"/api/jobs/{job.id}/cancel", {})
    assert idempotent.status_code == 200
    assert idempotent.json()["job"]["status"] == "CANCELLED"

    completed = _create_job(user, "bounded_scan", SCAN_PARAMS)
    fake_queue.items = [str(completed.id)]
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-complete",
    )
    completed.refresh_from_db()
    assert completed.status == "COMPLETED"
    conflict = _post_json(client, f"/api/jobs/{completed.id}/cancel", {})
    assert conflict.status_code == 409
    assert conflict.json()["reason"] == "JOB_NOT_CANCELLABLE"


@pytest.mark.django_db(transaction=True)
def test_running_job_cooperative_cancellation(
    fake_queue: FakeQueue, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, user = _client("cancel-running-owner")
    job = _create_job(user, "coverage_refresh", {})
    paused = threading.Event()
    release = threading.Event()
    worker_errors: list[BaseException] = []

    def _pause() -> None:
        if not paused.is_set():
            paused.set()
            release.wait(5)

    monkeypatch.setattr(job_executor, "_step_sleep", _pause)

    def _run() -> None:
        try:
            job_worker.run_worker(
                once=True,
                poll_timeout=0,
                worker_id="worker-cancel-live",
                recover=False,
                requeue=False,
            )
        except BaseException as exc:  # pragma: no cover
            worker_errors.append(exc)
        finally:
            connections.close_all()

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    assert paused.wait(5)
    job.refresh_from_db()
    assert job.status == "RUNNING"
    assert job.progress_percent == 20
    assert job.cancel_requested is False
    cancelled = jobs.cancel_job(user, job.id)
    assert cancelled.status == "RUNNING"
    assert cancelled.cancel_requested is True
    release.set()
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert worker_errors == []
    job.refresh_from_db()
    assert job.status == "CANCELLED"
    assert job.cancel_requested is True
    assert job.finished_at is not None
    assert job.progress_percent == 20
    events = list(
        job.audit_events.order_by("created_at", "id").values_list(
            "event_type", flat=True
        )
    )
    assert "CANCEL_REQUESTED" in events
    assert "CANCELLED" in events
    assert "COMPLETED" not in events
    assert "FAILED" not in events


def test_worker_restart_recovers_stale_running_lease(
    fake_queue: FakeQueue,
) -> None:
    user = _make_user()
    job = _create_job(user, "coverage_refresh", {})
    ResearchJob.objects.filter(pk=job.pk).update(
        status=ResearchJob.Status.RUNNING,
        worker_id="dead-worker-1",
        lease_expires_at=timezone.now() - timedelta(seconds=10),
        attempt_count=1,
        progress_percent=40,
        progress_message="Interrupted",
    )
    other = _make_user("lease-owner")
    future_job = _create_job(other, "coverage_refresh", {})
    ResearchJob.objects.filter(pk=future_job.pk).update(
        status=ResearchJob.Status.RUNNING,
        worker_id="alive-worker",
        lease_expires_at=timezone.now() + timedelta(seconds=60),
        attempt_count=1,
    )
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-recovered",
    )
    job.refresh_from_db()
    assert job.status == "COMPLETED"
    assert job.attempt_count == 2
    assert job.progress_percent == 100
    assert job.lease_expires_at is None
    assert job.worker_id == "worker-recovered"
    events = list(
        job.audit_events.order_by("created_at", "id").values_list(
            "event_type", flat=True
        )
    )
    assert "RECOVERED" in events
    assert events.index("RECOVERED") < events.index("STARTED")
    recovered = job.audit_events.get(event_type="RECOVERED")
    assert recovered.details["previous_worker_id"] == "dead-worker-1"
    assert recovered.details["attempt_count"] == 1
    future_job.refresh_from_db()
    assert future_job.status == "RUNNING"
    assert future_job.worker_id == "alive-worker"


def test_job_list_and_detail_serialization_limits_and_timestamps(
    fake_queue: FakeQueue, settings: Any
) -> None:
    client, user = _client()
    first = _create_job(user, "coverage_refresh", {})
    second = _create_job(user, "bounded_download", DOWNLOAD_PARAMS)
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-serial",
    )
    jobs_page = client.get("/jobs/")
    assert jobs_page.status_code == 200
    assert _page(jobs_page)["component"] == "Jobs"
    props = _props(jobs_page)
    assert props["operations"]
    assert {item["key"] for item in props["operations"]} == {
        "coverage_refresh",
        "bounded_scan",
        "custom_research",
        "bounded_download",
        "backtest_run",
    }
    assert props["truncated"] is False
    listed_ids = [entry["id"] for entry in props["jobs"]]
    assert set(listed_ids) == {str(first.id), str(second.id)}

    detail_page = client.get(f"/jobs/{second.id}/")
    assert detail_page.status_code == 200
    detail_page_json = _page(detail_page)
    assert detail_page_json["component"] == "JobDetail"
    assert detail_page_json["encryptHistory"] is True
    detail = _props(detail_page)["job"]
    assert detail["id"] == str(second.id)
    assert detail["parameters"]["symbol"] == "NORTHSTAR"
    assert detail["execution_mode"] == "SANDBOXED_FIXTURE"
    assert detail["provider_impact"] is True
    assert detail["audit_events"]
    assert "confirmation_token_hash" not in detail
    assert detail["audit_events"][0]["created_at"].endswith("Z")
    assert detail["audit_events"][0]["event_type"] == "PREVIEWED"
    for forbidden in ("/home/", "storage_root_sha256", "secret", "token_hash"):
        assert forbidden not in detail_page.content.decode()

    api_detail = client.get(f"/api/jobs/{second.id}")
    assert api_detail.status_code == 200
    assert api_detail.json()["status"] == "AVAILABLE"
    assert api_detail.json()["job"]["id"] == str(second.id)
    missing = client.get(f"/api/jobs/{uuid.uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["reason"] == "JOB_NOT_FOUND"
    missing_page = client.get(f"/jobs/{uuid.uuid4()}/")
    assert missing_page.status_code == 404
    missing_page_json = _page(missing_page)
    assert missing_page_json["props"]["job"] is None
    assert missing_page_json["props"]["reason"] == "JOB_NOT_FOUND"

    settings.SWING_WEB_JOB_MAX_LIST = 1
    limited = client.get("/api/jobs").json()
    assert limited["truncated"] is True
    assert len(limited["jobs"]) == 1


def test_worker_redis_down_command_fails_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _raise() -> Any:
        raise RuntimeError("redis://secret@redis:6379/0")

    monkeypatch.setattr(jobs, "_redis_client", _raise)
    with pytest.raises(CommandError) as exc_info:
        call_command("run_job_worker", "--once", "--poll-timeout", "0")
    assert str(exc_info.value) == "Job queue unavailable."
    assert "secret" not in str(exc_info.value)


def test_model_constraints_and_sanitized_text(
    fake_queue: FakeQueue,
) -> None:
    user = _make_user()
    job = _create_job(user, "coverage_refresh", {})
    with pytest.raises(IntegrityError), transaction.atomic():
        ResearchJob.objects.create(
            owner=user,
            operation="coverage_refresh",
            status="QUEUED",
            parameters={},
            idempotency_key=job.idempotency_key,
        )
    with pytest.raises(JobNotFound):
        jobs.get_job_for_owner(user, uuid.uuid4())
    assert fake_queue.items == [str(job.id)]
    long_value = "b" * 50_000
    started = time.monotonic()
    sanitized = jobs.sanitize_text(long_value, limit=500)
    assert time.monotonic() - started < 1.0
    assert sanitized == "b" * 500
    assert jobs.sanitize_text("/home/alice/file") == "[redacted-path]"
    with (
        pytest.raises(JobQueueUnavailable),
        pytest.MonkeyPatch.context() as scoped,
    ):
        scoped.setattr(
            jobs,
            "_redis_client",
            lambda: (_ for _ in ()).throw(RuntimeError("down")),
        )
        jobs.enqueue_job(str(uuid.uuid4()))


def test_worker_requeue_skips_duplicate_queue_entries(
    fake_queue: FakeQueue,
) -> None:
    user = _make_user()
    job = _create_job(user, "coverage_refresh", {})
    fake_queue.items.append(str(job.id))
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-once",
    )
    call_command(
        "run_job_worker",
        "--once",
        "--poll-timeout",
        "0",
        "--worker-id",
        "worker-once",
    )
    job.refresh_from_db()
    assert job.status == "COMPLETED"
    assert job.attempt_count == 1


def test_worker_recovers_expired_lease_during_loop(
    fake_queue: FakeQueue,
) -> None:
    user = _make_user()
    job = _create_job(user, "coverage_refresh", {})
    fake_queue.items.clear()
    job.status = ResearchJob.Status.RUNNING
    job.worker_id = "worker-crashed"
    job.attempt_count = 1
    job.started_at = timezone.now()
    # Lease is still valid at worker startup, then expires before next loop sweep.
    job.lease_expires_at = timezone.now() + timedelta(milliseconds=150)
    job.save(
        update_fields=[
            "status",
            "worker_id",
            "attempt_count",
            "started_at",
            "lease_expires_at",
            "updated_at",
        ]
    )
    deadline = time.monotonic() + 2.0

    def _should_stop() -> bool:
        job.refresh_from_db()
        return (
            job.status == ResearchJob.Status.COMPLETED or time.monotonic() >= deadline
        )

    processed = job_worker.run_worker(
        once=False,
        poll_timeout=0,
        worker_id="worker-replacement",
        should_stop=_should_stop,
        recovery_interval=0.05,
    )
    job.refresh_from_db()
    assert processed >= 1
    assert job.status == ResearchJob.Status.COMPLETED
    assert job.attempt_count == 2
    assert JobAuditEvent.objects.filter(
        job=job, event_type=JobAuditEvent.EventType.RECOVERED
    ).exists()


def test_requeue_queued_jobs_deduplicates_existing_entries(
    fake_queue: FakeQueue,
) -> None:
    user = _make_user()
    job = _create_job(user, "coverage_refresh", {})
    assert fake_queue.items == [str(job.id)]
    assert jobs.requeue_queued_jobs() == []
    assert jobs.requeue_queued_jobs() == []
    assert fake_queue.items == [str(job.id)]
    fake_queue.items.clear()
    assert jobs.requeue_queued_jobs() == [str(job.id)]
    assert jobs.requeue_queued_jobs() == []
    assert fake_queue.items == [str(job.id)]
