"""Read-only Phase 7C-1 coverage and query snapshot views."""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET

from .inertia import render_inertia
from .market_data_source import (
    MarketDataError,
    is_request_error_code,
    load_coverage_report,
    load_query_report,
)
from .views import _base_props


def _single_query_values(request: HttpRequest, error_code: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for key in request.GET:
        entries = request.GET.getlist(key)
        if len(entries) != 1:
            raise MarketDataError(error_code)
        values[key] = entries[0]
    return values


def _unavailable(reason: str) -> dict[str, Any]:
    return {"status": "UNAVAILABLE", "reason": reason, "report": None}


def _coverage_result(request: HttpRequest) -> dict[str, Any]:
    try:
        params = _single_query_values(request, "INVALID_COVERAGE_REQUEST")
    except MarketDataError as exc:
        return _unavailable(exc.code)
    return load_coverage_report(params)


def _query_result(request: HttpRequest) -> dict[str, Any]:
    try:
        params = _single_query_values(request, "INVALID_QUERY_REQUEST")
    except MarketDataError as exc:
        return _unavailable(exc.code)
    return load_query_report(params)


def _response_status(result: dict[str, Any]) -> int:
    if result["status"] == "AVAILABLE":
        return 200
    reason = result["reason"]
    if is_request_error_code(reason):
        return 400
    if reason in {"COVERAGE_NOT_RETAINED", "QUERY_NOT_RETAINED"}:
        return 404
    return 503


@require_GET
def coverage_view(request: HttpRequest) -> HttpResponse:
    result = _coverage_result(request)
    return render_inertia(
        request,
        "Coverage",
        {
            **_base_props(request),
            "coverage": result,
        },
        status=_response_status(result),
    )


@require_GET
def query_view(request: HttpRequest) -> HttpResponse:
    result = _query_result(request)
    return render_inertia(
        request,
        "Query",
        {
            **_base_props(request),
            "query": result,
        },
        status=_response_status(result),
    )


@require_GET
def api_coverage(request: HttpRequest) -> JsonResponse:
    result = _coverage_result(request)
    return JsonResponse(result, status=_response_status(result))


@require_GET
def api_query(request: HttpRequest) -> JsonResponse:
    result = _query_result(request)
    return JsonResponse(result, status=_response_status(result))
