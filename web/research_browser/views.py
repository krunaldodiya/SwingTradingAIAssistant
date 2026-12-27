from __future__ import annotations

import hashlib
import hmac
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import AbstractBaseUser
from django.db.models import Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .inertia import render_inertia
from .models import LoginAttempt
from .session_source import (
    RetainedSession,
    SessionUnavailableError,
    latest_session_id,
    load_latest_session,
    load_session,
)

_GENERIC_LOGIN_ERROR = "Sign-in failed. Check your details and try again."
_THROTTLE_ERROR = "Sign-in failed. Too many attempts; try again later."


def _base_props(request: HttpRequest) -> dict[str, Any]:
    return {
        "csrfToken": get_token(request),
        "currentUser": request.user.get_username(),
        "assetVersion": str(settings.SWING_WEB_ASSET_VERSION),
    }


def _safe_next(request: HttpRequest, value: object) -> str:
    if not isinstance(value, str) or not value:
        return ""
    if (
        not value.startswith("/")
        or value.startswith("//")
        or "\\" in value
        or any(ord(character) < 32 for character in value)
    ):
        return ""
    if not url_has_allowed_host_and_scheme(
        value,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return ""
    return value


def _client_ip(request: HttpRequest) -> str:
    return str(request.META.get("REMOTE_ADDR", "unknown"))


def _throttle_key(identifier: str, address: str) -> str:
    payload = f"{identifier.strip().lower()}|{address}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), payload, hashlib.sha256).hexdigest()


def _is_throttled(key: str) -> bool:
    cutoff = timezone.now() - timedelta(
        seconds=int(settings.SWING_WEB_LOGIN_WINDOW_SECONDS)
    )
    count = LoginAttempt.objects.filter(key_hash=key, failed_at__gte=cutoff).count()
    return count >= int(settings.SWING_WEB_LOGIN_MAX_FAILURES)


def _record_failed_attempt(key: str) -> None:
    cutoff = timezone.now() - timedelta(
        seconds=int(settings.SWING_WEB_LOGIN_WINDOW_SECONDS)
    )
    LoginAttempt.objects.filter(failed_at__lt=cutoff).delete()
    LoginAttempt.objects.create(key_hash=key)


def _resolve_user(identifier: str) -> AbstractBaseUser | None:
    user_model = get_user_model()
    matches = list(
        user_model.objects.filter(
            Q(username=identifier) | Q(email__iexact=identifier)
        ).distinct()[:3]
    )
    if len(matches) != 1:
        return None
    return matches[0]


def _render_login(
    request: HttpRequest,
    *,
    identifier: str,
    next_value: str,
    error: str | None,
    status: int = 200,
) -> HttpResponse:
    return render_inertia(
        request,
        "Login",
        {
            **_base_props(request),
            "identifier": identifier,
            "next": next_value,
            "errors": [error] if error else [],
            "appName": "Swing Research Desk",
        },
        status=status,
        encrypt_history=False,
    )


@require_http_methods(["GET", "POST"])
def login_view(request: HttpRequest) -> HttpResponse:
    next_value = _safe_next(
        request, request.POST.get("next") or request.GET.get("next") or ""
    )
    if request.method == "GET":
        if request.user.is_authenticated:
            return redirect(next_value or reverse("home"))
        return _render_login(request, identifier="", next_value=next_value, error=None)
    identifier = str(request.POST.get("identifier", "")).strip()
    password = str(request.POST.get("password", ""))
    key = _throttle_key(identifier, _client_ip(request))
    if _is_throttled(key):
        return _render_login(
            request,
            identifier=identifier,
            next_value=next_value,
            error=_THROTTLE_ERROR,
            status=429,
        )
    user = _resolve_user(identifier) if identifier else None
    # Always exercise Django's password hasher, even for unknown/ambiguous or
    # empty identifiers, so generic failures do not reveal account existence or
    # disabled status through response timing.
    if user is None:
        make_password(password)
        authenticated = None
    else:
        authenticated = authenticate(
            request, username=user.get_username(), password=password
        )
    if authenticated is not None:
        LoginAttempt.objects.filter(key_hash=key).delete()
        request.session.flush()
        login(request, authenticated)
        return redirect(next_value or reverse("home"))
    _record_failed_attempt(key)
    return _render_login(
        request,
        identifier=identifier,
        next_value=next_value,
        error=_GENERIC_LOGIN_ERROR,
    )


@require_POST
def logout_view(request: HttpRequest) -> HttpResponse:
    logout(request)
    return redirect(reverse("login"))


def _unavailable_page(
    request: HttpRequest,
    *,
    reason: str,
    session_id: str | None = None,
    status: int,
) -> HttpResponse:
    return render_inertia(
        request,
        "Unavailable",
        {
            **_base_props(request),
            "reason": reason,
            "sessionId": session_id,
        },
        status=status,
    )


def _session_or_error(
    session_id: str,
) -> tuple[RetainedSession | None, str | None]:
    try:
        return load_session(session_id), None
    except SessionUnavailableError as exc:
        return None, exc.code


@require_GET
def home_view(request: HttpRequest) -> HttpResponse:
    session_id = latest_session_id()
    if session_id is None:
        return _unavailable_page(request, reason="NO_RETAINED_SESSION", status=503)
    return redirect(reverse("session", args=[session_id]))


@require_GET
def session_view(request: HttpRequest, session_id: str) -> HttpResponse:
    loaded, reason = _session_or_error(session_id)
    if loaded is None:
        status = 404 if reason == "SESSION_NOT_FOUND" else 503
        return _unavailable_page(
            request,
            reason=reason or "UNAVAILABLE_RETAINED_SESSION",
            session_id=session_id,
            status=status,
        )
    return render_inertia(
        request,
        "Session",
        {
            **_base_props(request),
            "session": loaded.view,
        },
    )


@require_GET
def stock_view(request: HttpRequest, session_id: str, symbol: str) -> HttpResponse:
    loaded, reason = _session_or_error(session_id)
    if loaded is None:
        status = 404 if reason == "SESSION_NOT_FOUND" else 503
        return _unavailable_page(
            request,
            reason=reason or "UNAVAILABLE_RETAINED_SESSION",
            session_id=session_id,
            status=status,
        )
    stock = loaded.stocks.get(symbol)
    if stock is None:
        return render_inertia(
            request,
            "StockUnavailable",
            {
                **_base_props(request),
                "sessionId": session_id,
                "symbol": symbol,
                "reason": "STOCK_NOT_FOUND",
                "session": loaded.view,
            },
            status=404,
        )
    return render_inertia(
        request,
        "StockDetail",
        {
            **_base_props(request),
            "session": loaded.view,
            "stock": stock,
        },
    )


@require_GET
def api_me(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"username": request.user.get_username()})


@require_GET
def api_session_latest(request: HttpRequest) -> JsonResponse:
    try:
        loaded = load_latest_session()
    except SessionUnavailableError as exc:
        return JsonResponse({"status": "UNAVAILABLE", "reason": exc.code}, status=503)
    return JsonResponse({"status": "AVAILABLE", "session": loaded.view})


@require_GET
def api_session(request: HttpRequest, session_id: str) -> JsonResponse:
    loaded, reason = _session_or_error(session_id)
    if loaded is None:
        status = 404 if reason == "SESSION_NOT_FOUND" else 503
        return JsonResponse(
            {
                "status": "UNAVAILABLE",
                "reason": reason or "UNAVAILABLE_RETAINED_SESSION",
            },
            status=status,
        )
    return JsonResponse({"status": "AVAILABLE", "session": loaded.view})
