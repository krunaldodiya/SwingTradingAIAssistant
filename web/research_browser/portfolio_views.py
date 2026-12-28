"""Read-only Phase 7D portfolio snapshot page and API."""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET

from .inertia import render_inertia
from .portfolio_source import load_portfolio_snapshot
from .views import _base_props


@require_GET
def portfolio_view(request: HttpRequest) -> HttpResponse:
    return render_inertia(
        request,
        "Portfolio",
        {
            **_base_props(request),
            "portfolio": load_portfolio_snapshot(),
        },
    )


@require_GET
def api_portfolio(request: HttpRequest) -> JsonResponse:
    return JsonResponse(load_portfolio_snapshot())
