# ruff: noqa: S101, S105
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections
from django.test import Client, override_settings
from django.utils import timezone

from research_browser.management.commands.provision_owner import (
    provision_owner_account,
)
from research_browser.models import LoginAttempt

pytestmark = pytest.mark.django_db

PASSWORD = "test-owner-passphrase"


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


def _owner(username: str = "owner", email: str = "owner@example.test") -> Any:
    return get_user_model().objects.create_user(
        username=username, email=email, password=PASSWORD
    )


def _login(client: Client, identifier: str, password: str = PASSWORD) -> Any:
    return client.post(
        "/login",
        {"identifier": identifier, "password": password, "next": ""},
    )


def test_login_accepts_username_or_unambiguous_email_and_hides_failures() -> None:
    owner = _owner()
    get_user_model().objects.create_user(
        username="ambiguous-one", email="shared@example.test", password=PASSWORD
    )
    get_user_model().objects.create_user(
        username="ambiguous-two", email="shared@example.test", password=PASSWORD
    )
    disabled = get_user_model().objects.create_user(
        username="disabled", email="disabled@example.test", password=PASSWORD
    )
    disabled.is_active = False
    disabled.save(update_fields=["is_active"])
    assert owner.is_active
    failures: list[str] = []
    for identifier, password in (
        ("unknown", PASSWORD),
        ("", PASSWORD),
        ("shared@example.test", PASSWORD),
        ("disabled", PASSWORD),
        ("owner", "Wrong-password!2026"),
    ):
        client = Client()
        response = _login(client, identifier, password)
        assert response.status_code == 200
        assert response.cookies.get("swing_web_session") is None
        failures.append(_props(response)["errors"][0])
    assert len(set(failures)) == 1
    for identifier in ("owner", "OWNER@EXAMPLE.TEST"):
        client = Client()
        response = _login(client, identifier)
        assert response.status_code == 302
        assert response.url == "/"


def test_login_rotates_session_and_rejects_unsafe_next() -> None:
    _owner()
    client = Client(enforce_csrf_checks=True)
    login_page = client.get("/login?next=https://evil.example/steal")
    assert login_page.status_code == 200
    assert _props(login_page)["next"] == ""
    token = _props(login_page)["csrfToken"]
    session = client.session
    session["probe"] = "stale"
    session.save()
    old_key = session.session_key
    response = client.post(
        "/login",
        {"identifier": "owner", "password": PASSWORD, "csrfmiddlewaretoken": token},
    )
    assert response.status_code == 302
    assert response.url == "/"
    new_key = client.cookies["swing_web_session"].value
    assert new_key and new_key != old_key
    assert "probe" not in client.session
    assert client.get("/api/me").json() == {"username": "owner"}


def test_login_preserves_safe_same_origin_next_and_rejects_backslash() -> None:
    _owner()
    client = Client()
    response = _login(client, "owner@example.test")
    assert response.status_code == 302
    response = client.post(
        "/login",
        {
            "identifier": "owner",
            "password": PASSWORD,
            "next": "/session/scan-2026-12-24/",
        },
    )
    assert response.status_code == 302
    assert response.url == "/session/scan-2026-12-24/"
    for unsafe in ("//evil.example/path", "/\\evil.example", "/\n/evil.example"):
        next_client = Client()
        rejected = next_client.post(
            "/login",
            {"identifier": "owner", "password": PASSWORD, "next": unsafe},
        )
        assert rejected.status_code == 302
        assert rejected.url == "/"


def test_login_requires_valid_csrf_token() -> None:
    _owner()
    client = Client(enforce_csrf_checks=True)
    missing = client.post(
        "/login", {"identifier": "owner", "password": PASSWORD, "next": ""}
    )
    assert missing.status_code == 403
    assert client.cookies.get("swing_web_session") is None
    page = client.get("/login")
    token = _props(page)["csrfToken"]
    invalid = client.post(
        "/login",
        {
            "identifier": "owner",
            "password": PASSWORD,
            "csrfmiddlewaretoken": "invalid-token",
        },
    )
    assert invalid.status_code == 403
    valid = client.post(
        "/login",
        {
            "identifier": "owner",
            "password": PASSWORD,
            "csrfmiddlewaretoken": token,
        },
    )
    assert valid.status_code == 302


def test_login_throttle_window_expires_and_clears_old_markers() -> None:
    _owner()
    with override_settings(
        SWING_WEB_LOGIN_MAX_FAILURES=2,
        SWING_WEB_LOGIN_WINDOW_SECONDS=60,
    ):
        client = Client()
        assert _login(client, "owner", "Wrong-password!2026").status_code == 200
        assert _login(client, "owner", "Wrong-password!2026").status_code == 200
        assert _login(client, "owner").status_code == 429
        LoginAttempt.objects.update(failed_at=timezone.now() - timedelta(seconds=61))
        assert _login(client, "owner").status_code == 302
        assert LoginAttempt.objects.count() == 0


def test_login_throttle_hashes_key_and_blocks_then_recovers() -> None:
    _owner()
    with override_settings(
        SWING_WEB_LOGIN_MAX_FAILURES=3,
        SWING_WEB_LOGIN_WINDOW_SECONDS=900,
    ):
        client = Client()
        for _ in range(3):
            assert _login(client, "owner", "Wrong-password!2026").status_code == 200
        attempts = list(LoginAttempt.objects.all())
        assert len(attempts) == 3
        assert all(len(item.key_hash) == 64 for item in attempts)
        assert all("owner" not in item.key_hash for item in attempts)
        blocked = _login(client, "owner", PASSWORD)
        assert blocked.status_code == 429
        assert _props(blocked)["errors"] == [
            "Sign-in failed. Too many attempts; try again later."
        ]
        assert client.cookies.get("swing_web_session") is None
        LoginAttempt.objects.all().delete()
        assert _login(client, "owner", PASSWORD).status_code == 302


def test_csrf_logout_post_only_and_session_flush() -> None:
    _owner()
    client = Client(enforce_csrf_checks=True)
    token = _props(client.get("/login"))["csrfToken"]
    assert (
        client.post(
            "/login",
            {"identifier": "owner", "password": PASSWORD, "csrfmiddlewaretoken": token},
        ).status_code
        == 302
    )
    csrf_cookie = client.cookies["swing_web_csrf"].value
    assert client.get("/logout").status_code == 405
    missing_csrf = client.post("/logout")
    assert missing_csrf.status_code == 403
    logout = client.post("/logout", {"csrfmiddlewaretoken": csrf_cookie})
    assert logout.status_code == 302
    assert logout.url == "/login"
    assert client.get("/").status_code == 302
    assert not client.cookies["swing_web_session"].value
    assert client.post("/logout", {"csrfmiddlewaretoken": csrf_cookie}).status_code in {
        302,
        403,
    }


def test_anonymous_pages_redirect_and_json_or_inertia_partials_return_401() -> None:
    anonymous = Client()
    page = anonymous.get("/session/scan-2026-12-24/")
    assert page.status_code == 302
    assert page.url.startswith("/login?next=")
    api = anonymous.get("/api/me")
    assert api.status_code == 401
    assert api.json() == {"error": "authentication_required"}
    assert b"owner" not in api.content
    partial = anonymous.get("/session/scan-2026-12-24/", HTTP_X_INERTIA="true")
    assert partial.status_code == 401
    assert partial.json() == {"error": "authentication_required"}
    assert b"NORTHSTAR" not in partial.content
    assert "X-Inertia" in page["Vary"]
    assert "X-Inertia" in api["Vary"]
    assert "X-Inertia" in partial["Vary"]


def test_anonymous_static_assets_are_served_without_protected_content(
    tmp_path: Path,
) -> None:
    (tmp_path / "public-probe.txt").write_text("public-static-probe", encoding="utf-8")
    with override_settings(DEBUG=True, STATICFILES_DIRS=[str(tmp_path)]):
        anonymous = Client()
        public = anonymous.get("/static/public-probe.txt")
        assert public.status_code == 200
        assert b"".join(public.streaming_content) == b"public-static-probe"
        assert "Location" not in public
        assert (
            anonymous.get("/static/public-probe.txt", HTTP_X_INERTIA="true").status_code
            == 200
        )
        assert anonymous.get("/static/missing-probe.txt").status_code == 404
        page = anonymous.get("/session/scan-2026-12-24/")
        assert page.status_code == 302
        assert anonymous.get("/api/me").status_code == 401
        partial = anonymous.get("/session/scan-2026-12-24/", HTTP_X_INERTIA="true")
        assert partial.status_code == 401
        assert b"public-static-probe" not in page.content
        assert b"NORTHSTAR" not in partial.content


def test_protected_responses_are_private_no_store_and_security_headers() -> None:
    _owner()
    client = Client()
    _login(client, "owner")
    response = client.get("/session/scan-2026-12-24/")
    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"]
    assert response["Pragma"] == "no-cache"
    assert response["X-Frame-Options"] == "DENY"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Referrer-Policy"] == "same-origin"
    assert "frame-ancestors 'none'" in response["Content-Security-Policy"]
    session_cookie = client.cookies["swing_web_session"]
    assert session_cookie["httponly"] is True
    assert session_cookie["samesite"] == "Lax"
    assert (
        _props(client.get("/session/scan-2026-12-24/", HTTP_X_INERTIA="true"))[
            "session"
        ]["session_id"]
        == "scan-2026-12-24"
    )


def test_explicit_allowed_hosts_reject_untrusted_host_header() -> None:
    _owner()
    client = Client()
    _login(client, "owner")
    with override_settings(ALLOWED_HOSTS=["research.internal"]):
        assert client.get("/api/me", HTTP_HOST="evil.example").status_code == 400
        assert client.get("/api/me", HTTP_HOST="research.internal").status_code == 200


def test_login_email_ambiguity_with_username_is_generic_failure() -> None:
    _owner("alpha", "shared@example.test")
    first = Client()
    response = first.post(
        "/login",
        {"identifier": "SHARED@EXAMPLE.TEST", "password": PASSWORD},
    )
    assert response.status_code == 302
    _owner("shared@example.test", "gamma@example.test")
    ambiguous = Client()
    response = ambiguous.post(
        "/login",
        {"identifier": "shared@example.test", "password": PASSWORD},
    )
    assert response.status_code == 200
    assert _props(response)["errors"] == [
        "Sign-in failed. Check your details and try again."
    ]
    assert ambiguous.cookies.get("swing_web_session") is None


def test_disabled_authenticated_user_is_treated_as_anonymous() -> None:
    owner = _owner()
    client = Client()
    _login(client, "owner")
    assert client.get("/api/me").status_code == 200
    owner.is_active = False
    owner.save(update_fields=["is_active"])
    response = client.get("/api/me")
    assert response.status_code == 401


def test_cross_user_session_isolation_and_logout_invalidation() -> None:
    _owner("first", "first@example.test")
    _owner("second", "second@example.test")
    first = Client()
    second = Client()
    _login(first, "first")
    _login(second, "second")
    assert first.get("/api/me").json() == {"username": "first"}
    assert second.get("/api/me").json() == {"username": "second"}
    first_error = _props(first.get("/login", follow=True))
    assert "first" in first_error.get("currentUser", "")
    first.logout()
    second.logout()
    assert first.get("/api/me").status_code == 401
    second = Client()
    _login(second, "second")
    assert second.get("/api/me").json() == {"username": "second"}
    assert b"first" not in second.get("/session/scan-2026-12-24/").content


def test_provision_owner_command_validates_inputs_and_never_takes_cli_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def invoke(**kwargs: object) -> None:
        monkeypatch.setattr(sys, "stdin", io.StringIO(str(kwargs.pop("input"))))
        call_command("provision_owner", password_stdin=True, **kwargs)

    invoke(
        username="provisioned",
        email="provisioned@example.test",
        input=PASSWORD + "\n",
    )
    provisioned = get_user_model().objects.get(username="provisioned")
    assert provisioned.check_password(PASSWORD)
    assert (
        provisioned.is_active
        and not provisioned.is_staff
        and not provisioned.is_superuser
    )
    for kwargs in (
        {"username": "provisioned", "email": "new@example.test"},
        {"username": "newuser", "email": "PROVISIONED@example.test"},
    ):
        with pytest.raises(CommandError):
            invoke(**kwargs, input=PASSWORD + "\n")
    with pytest.raises(CommandError):
        invoke(username="weak", email="weak@example.test", input="123\n")
    with pytest.raises(CommandError):
        invoke(username="empty", email="empty@example.test", input="\n")
    with pytest.raises(CommandError):
        invoke(username="bad-email", email="not-an-email", input=PASSWORD + "\n")
    with pytest.raises(CommandError):
        invoke(username="bad username", email="bad@example.test", input=PASSWORD + "\n")


def test_provision_owner_interactive_prompt_and_mismatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prompts = iter([PASSWORD, PASSWORD])
    monkeypatch.setattr(
        "research_browser.management.commands.provision_owner.getpass.getpass",
        lambda _prompt: next(prompts),
    )
    call_command(
        "provision_owner",
        username="interactive",
        email="interactive@example.test",
    )
    user = get_user_model().objects.get(username="interactive")
    assert user.check_password(PASSWORD)
    mismatch = iter([PASSWORD, PASSWORD + "-different"])
    monkeypatch.setattr(
        "research_browser.management.commands.provision_owner.getpass.getpass",
        lambda _prompt: next(mismatch),
    )
    with pytest.raises(CommandError, match="passwords do not match"):
        call_command(
            "provision_owner",
            username="mismatch",
            email="mismatch@example.test",
        )


def test_runtime_settings_fail_closed_and_secure_cookies_under_https() -> None:
    web_dir = Path(__file__).resolve().parents[2]
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in {"DJANGO_SECRET_KEY", "POSTGRES_PASSWORD", "DJANGO_USE_HTTPS"}
    }
    missing_key = subprocess.run(  # noqa: S603 - fixed interpreter/arguments
        [sys.executable, "-c", "import swing_web.settings"],
        cwd=web_dir,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert missing_key.returncode != 0
    assert "DJANGO_SECRET_KEY must be set" in missing_key.stderr
    environment["DJANGO_SECRET_KEY"] = "x" * 64
    missing_password = subprocess.run(  # noqa: S603 - fixed interpreter/arguments
        [sys.executable, "-c", "import swing_web.settings"],
        cwd=web_dir,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert missing_password.returncode != 0
    assert "POSTGRES_PASSWORD must be set" in missing_password.stderr
    environment["POSTGRES_PASSWORD"] = "testpass"
    environment["DJANGO_USE_HTTPS"] = "1"
    secure = subprocess.run(  # noqa: S603 - fixed interpreter/arguments
        [
            sys.executable,
            "-c",
            (
                "from swing_web import settings as s; "
                "print(s.SESSION_COOKIE_SECURE, s.CSRF_COOKIE_SECURE, "
                "s.SECURE_SSL_REDIRECT, s.SECURE_HSTS_SECONDS)"
            ),
        ],
        cwd=web_dir,
        env=environment,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert secure.stdout.strip() == "True True True 31536000"


def test_provision_owner_rejects_cross_field_username_email_collisions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _owner("owner", "owner@example.test")
    _owner("legacy@example.test", "other@example.test")

    def invoke(username: str, email: str) -> None:
        monkeypatch.setattr(sys, "stdin", io.StringIO(PASSWORD + "\n"))
        call_command(
            "provision_owner",
            username=username,
            email=email,
            password_stdin=True,
        )

    for username, email in (
        ("owner@example.test", "fresh@example.test"),
        ("fresh-two", "owner@example.test"),
        ("fresh-three", "LEGACY@EXAMPLE.TEST"),
        ("OWNER", "fresh-four@example.test"),
    ):
        with pytest.raises(CommandError, match="already exists|ambiguous"):
            invoke(username, email)
    assert get_user_model().objects.count() == 2


@pytest.mark.django_db(transaction=True)
def test_provision_owner_serializes_concurrent_duplicate_email() -> None:
    def attempt(username: str) -> str:
        try:
            provision_owner_account(
                username=username,
                email="race@example.test",
                password=PASSWORD,
            )
            return "ok"
        except CommandError:
            return "rejected"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ["race-one", "race-two"]))
    assert sorted(results) == ["ok", "rejected"]
    assert (
        get_user_model().objects.filter(email__iexact="race@example.test").count() == 1
    )
