"""Read-only Phase 7F qualified intelligence and monitoring pages and APIs."""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET

from .inertia import render_inertia
from .intelligence_source import (
    load_intelligence_snapshot,
    load_monitoring_snapshot,
)
from .views import _base_props


@require_GET
def intelligence_view(request: HttpRequest) -> HttpResponse:
    return render_inertia(
        request,
        "Intelligence",
        {
            **_base_props(request),
            "intelligence": load_intelligence_snapshot(),
        },
    )


@require_GET
def monitoring_view(request: HttpRequest) -> HttpResponse:
    return render_inertia(
        request,
        "Monitoring",
        {
            **_base_props(request),
            "monitoring": load_monitoring_snapshot(),
        },
    )


@require_GET
def api_intelligence(request: HttpRequest) -> JsonResponse:
    return JsonResponse(load_intelligence_snapshot())


@require_GET
def api_monitoring(request: HttpRequest) -> JsonResponse:
    return JsonResponse(load_monitoring_snapshot())
