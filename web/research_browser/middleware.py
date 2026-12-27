from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect

from .inertia import add_private_headers

_EXEMPT_PREFIXES = ("/static/",)
_EXEMPT_PATHS = {"/login", "/favicon.ico"}


class PrivateNoStoreMiddleware:
    def __init__(self, get_response: Callable[[Any], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: Any) -> HttpResponse:
        response = self.get_response(request)
        if not request.path_info.startswith(_EXEMPT_PREFIXES):
            add_private_headers(response)
        return response


class AuthRequiredMiddleware:
    def __init__(self, get_response: Callable[[Any], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: Any) -> HttpResponse:
        path = request.path_info
        if path in _EXEMPT_PATHS or path.startswith(_EXEMPT_PREFIXES):
            return self.get_response(request)
        if not getattr(request.user, "is_authenticated", False):
            if path.startswith("/api/") or request.headers.get("X-Inertia") == "true":
                response = JsonResponse(
                    {"error": "authentication_required"}, status=401
                )
            else:
                response = redirect(
                    f"/login?next={quote(request.get_full_path(), safe='')}"
                )
            response["Vary"] = "X-Inertia"
            return response
        return self.get_response(request)
