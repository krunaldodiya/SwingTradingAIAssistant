"""Authenticated Phase 7B daily workspace views, watchlists and safe exports."""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .inertia import render_inertia
from .models import Watchlist, WatchlistItem
from .session_source import SessionUnavailableError, load_session
from .views import _base_props, _unavailable_page
from .workspace_source import (
    company_history,
    compare_sessions,
    is_valid_symbol,
    list_sessions,
    load_session_reports,
    load_timer_status,
    sanitize_csv_cell,
)

_SAFE_FILENAME = re.compile(r"[^A-Za-z0-9._-]+")


def _serialize_watchlist(
    watchlist: Watchlist, *, include_items: bool = False
) -> dict[str, Any]:
    item_qs = WatchlistItem.objects.filter(watchlist=watchlist)
    items = list(item_qs) if include_items else []
    payload: dict[str, Any] = {
        "id": watchlist.pk,
        "name": watchlist.name,
        "notes": watchlist.notes,
        "item_count": len(items) if include_items else item_qs.count(),
        "created_at": watchlist.created_at.isoformat(),
        "updated_at": watchlist.updated_at.isoformat(),
    }
    if include_items:
        payload["items"] = [
            {
                "id": item.pk,
                "symbol": item.symbol,
                "note": item.note,
                "added_at": item.added_at.isoformat(),
            }
            for item in items
        ]
    return payload


def _attachment_headers(response: HttpResponse, filename: str) -> HttpResponse:
    safe_name = _SAFE_FILENAME.sub("_", filename).strip("_") or "export"
    response["Content-Disposition"] = f'attachment; filename="{safe_name}"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "no-store"
    return response


@require_GET
def sessions_view(request: HttpRequest) -> HttpResponse:
    return render_inertia(
        request,
        "Sessions",
        {
            **_base_props(request),
            "archive": list_sessions(),
        },
    )


@require_GET
def session_reports_view(request: HttpRequest, session_id: str) -> HttpResponse:
    try:
        payload = load_session_reports(session_id)
    except SessionUnavailableError as exc:
        status = 404 if exc.code == "SESSION_NOT_FOUND" else 503
        return _unavailable_page(
            request, reason=exc.code, session_id=session_id, status=status
        )
    return render_inertia(
        request,
        "Reports",
        {
            **_base_props(request),
            **payload,
        },
    )


@require_GET
def company_view(request: HttpRequest, symbol: str) -> HttpResponse:
    data = company_history(symbol)
    status = 200 if data["status"] == "AVAILABLE" else 404
    return render_inertia(
        request,
        "CompanyHistory",
        {
            **_base_props(request),
            "company": data,
        },
        status=status,
    )


@require_GET
def compare_view(request: HttpRequest) -> HttpResponse:
    archive = list_sessions()
    available = [
        s["session_id"] for s in archive["sessions"] if s["status"] == "AVAILABLE"
    ]
    session_b = request.GET.get("b", "").strip() or (available[0] if available else "")
    session_a = request.GET.get("a", "").strip() or (
        available[1] if len(available) > 1 else (available[0] if available else "")
    )
    comparison: dict[str, Any] | None = None
    error: str | None = None
    if session_a and session_b:
        try:
            comparison = compare_sessions(session_a, session_b)
        except SessionUnavailableError as exc:
            error = exc.code
    else:
        error = "NO_RETAINED_SESSION"
    return render_inertia(
        request,
        "Compare",
        {
            **_base_props(request),
            "archive": archive,
            "sessionA": session_a,
            "sessionB": session_b,
            "comparison": comparison,
            "error": error,
        },
        status=200 if error is None else (404 if error == "SESSION_NOT_FOUND" else 503),
    )


@require_http_methods(["GET", "POST"])
def watchlists_view(request: HttpRequest) -> HttpResponse:
    error: str | None = None
    status = 200
    if request.method == "POST":
        name = str(request.POST.get("name", "")).strip()
        notes = str(request.POST.get("notes", "")).strip()[:500]
        if not name or len(name) > 80:
            error = "Watchlist name must be between 1 and 80 characters."
            status = 400
        else:
            try:
                with transaction.atomic():
                    created = Watchlist.objects.create(
                        owner=request.user,  # type: ignore[misc]
                        name=name,
                        notes=notes,
                    )
                return redirect(reverse("watchlist-detail", args=[created.pk]))
            except IntegrityError:
                error = "You already have a watchlist with that name."
                status = 409
    rows = [
        _serialize_watchlist(wl)
        for wl in Watchlist.objects.filter(owner=request.user)  # type: ignore[misc]
    ]
    return render_inertia(
        request,
        "Watchlists",
        {
            **_base_props(request),
            "watchlists": rows,
            "error": error,
        },
        status=status,
    )


@require_GET
def watchlist_detail_view(request: HttpRequest, watchlist_id: int) -> HttpResponse:
    wl = Watchlist.objects.filter(id=watchlist_id, owner=request.user).first()  # type: ignore[misc]
    if wl is None:
        return _unavailable_page(request, reason="WATCHLIST_NOT_FOUND", status=404)
    error = request.GET.get("error", "").strip() or None
    return render_inertia(
        request,
        "WatchlistDetail",
        {
            **_base_props(request),
            "watchlist": _serialize_watchlist(wl, include_items=True),
            "error": error,
        },
    )


@require_POST
def watchlist_add_item_view(request: HttpRequest, watchlist_id: int) -> HttpResponse:
    wl = Watchlist.objects.filter(id=watchlist_id, owner=request.user).first()  # type: ignore[misc]
    if wl is None:
        return _unavailable_page(request, reason="WATCHLIST_NOT_FOUND", status=404)
    symbol = str(request.POST.get("symbol", "")).strip().upper()
    note = str(request.POST.get("note", "")).strip()[:240]
    if not is_valid_symbol(symbol):
        return redirect(
            f"{reverse('watchlist-detail', args=[wl.pk])}?error=INVALID_SYMBOL"
        )
    try:
        with transaction.atomic():
            WatchlistItem.objects.create(watchlist=wl, symbol=symbol, note=note)
    except IntegrityError:
        return redirect(
            f"{reverse('watchlist-detail', args=[wl.pk])}?error=DUPLICATE_SYMBOL"
        )
    return redirect(reverse("watchlist-detail", args=[wl.pk]))


@require_POST
def watchlist_remove_item_view(
    request: HttpRequest, watchlist_id: int, symbol: str
) -> HttpResponse:
    wl = Watchlist.objects.filter(id=watchlist_id, owner=request.user).first()  # type: ignore[misc]
    if wl is None:
        return _unavailable_page(request, reason="WATCHLIST_NOT_FOUND", status=404)
    WatchlistItem.objects.filter(watchlist=wl, symbol=symbol.strip().upper()).delete()
    return redirect(reverse("watchlist-detail", args=[wl.pk]))


@require_POST
def watchlist_delete_view(request: HttpRequest, watchlist_id: int) -> HttpResponse:
    wl = Watchlist.objects.filter(id=watchlist_id, owner=request.user).first()  # type: ignore[misc]
    if wl is None:
        return _unavailable_page(request, reason="WATCHLIST_NOT_FOUND", status=404)
    wl.delete()
    return redirect(reverse("watchlists"))


@require_GET
def status_view(request: HttpRequest) -> HttpResponse:
    archive = list_sessions()
    gaps = [
        {"session_id": entry["session_id"], "reason": entry["reason"]}
        for entry in archive["sessions"]
        if entry["status"] != "AVAILABLE"
    ]
    return render_inertia(
        request,
        "Status",
        {
            **_base_props(request),
            "archiveSummary": {
                "total": len(archive["sessions"]),
                "available": sum(
                    1 for s in archive["sessions"] if s["status"] == "AVAILABLE"
                ),
                "unavailable": len(gaps),
                "truncated": archive["truncated"],
                "gaps": gaps,
            },
            "timerStatus": load_timer_status(),
        },
    )


@require_GET
def export_session_view(request: HttpRequest, session_id: str) -> HttpResponse:
    try:
        loaded = load_session(session_id)
    except SessionUnavailableError as exc:
        status = 404 if exc.code == "SESSION_NOT_FOUND" else 503
        return JsonResponse(
            {"status": "UNAVAILABLE", "reason": exc.code}, status=status
        )
    fmt = request.GET.get("format", "csv").strip().lower()
    if fmt == "json":
        body = json.dumps(
            {"session": loaded.view, "exported_read_only": True},
            indent=2,
            sort_keys=True,
        )
        return _attachment_headers(
            HttpResponse(body, content_type="application/json; charset=utf-8"),
            f"{loaded.session_id}.json",
        )
    if fmt != "csv":
        return JsonResponse({"error": "UNSUPPORTED_FORMAT"}, status=400)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "group",
            "rank",
            "symbol",
            "industry",
            "price_inr",
            "excess_return_20d",
            "setup",
            "decision",
        ]
    )
    for group, items in (
        ("candidate", loaded.view.get("candidates") or []),
        ("watchlist", loaded.view.get("watchlist") or []),
    ):
        for idx, item in enumerate(items, start=1):
            writer.writerow(
                [
                    sanitize_csv_cell(group),
                    sanitize_csv_cell(item.get("rank", idx)),
                    sanitize_csv_cell(item.get("symbol")),
                    sanitize_csv_cell(item.get("industry")),
                    sanitize_csv_cell(item.get("price_inr")),
                    sanitize_csv_cell(item.get("excess_return")),
                    sanitize_csv_cell(item.get("setup_event")),
                    sanitize_csv_cell(
                        item.get("decision") or item.get("safety_status")
                    ),
                ]
            )
    return _attachment_headers(
        HttpResponse(buffer.getvalue(), content_type="text/csv; charset=utf-8"),
        f"{loaded.session_id}.csv",
    )


@require_GET
def export_watchlist_view(request: HttpRequest, watchlist_id: int) -> HttpResponse:
    wl = Watchlist.objects.filter(id=watchlist_id, owner=request.user).first()  # type: ignore[misc]
    if wl is None:
        return JsonResponse(
            {"status": "UNAVAILABLE", "reason": "WATCHLIST_NOT_FOUND"}, status=404
        )
    fmt = request.GET.get("format", "csv").strip().lower()
    data = _serialize_watchlist(wl, include_items=True)
    if fmt == "json":
        return _attachment_headers(
            HttpResponse(
                json.dumps(data, indent=2, sort_keys=True),
                content_type="application/json; charset=utf-8",
            ),
            f"watchlist-{wl.pk}.json",
        )
    if fmt != "csv":
        return JsonResponse({"error": "UNSUPPORTED_FORMAT"}, status=400)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["watchlist", "symbol", "note", "added_at"])
    for item in data["items"]:
        writer.writerow(
            [
                sanitize_csv_cell(wl.name),
                sanitize_csv_cell(item["symbol"]),
                sanitize_csv_cell(item["note"]),
                sanitize_csv_cell(item["added_at"]),
            ]
        )
    return _attachment_headers(
        HttpResponse(buffer.getvalue(), content_type="text/csv; charset=utf-8"),
        f"watchlist-{wl.pk}.csv",
    )


@require_GET
def api_sessions(request: HttpRequest) -> JsonResponse:
    return JsonResponse(list_sessions())


@require_GET
def api_compare(request: HttpRequest) -> JsonResponse:
    session_a = request.GET.get("a", "").strip()
    session_b = request.GET.get("b", "").strip()
    if not session_a or not session_b:
        return JsonResponse(
            {"status": "UNAVAILABLE", "reason": "MISSING_SESSION_PARAMS"}, status=400
        )
    try:
        return JsonResponse(
            {
                "status": "AVAILABLE",
                "comparison": compare_sessions(session_a, session_b),
            }
        )
    except SessionUnavailableError as exc:
        status = 404 if exc.code == "SESSION_NOT_FOUND" else 503
        return JsonResponse(
            {"status": "UNAVAILABLE", "reason": exc.code}, status=status
        )
