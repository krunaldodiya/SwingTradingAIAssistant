from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils.safestring import mark_safe


def _vite_assets() -> tuple[str | None, list[str]]:
    dist = Path(settings.SWING_WEB_FRONTEND_DIST)
    manifest_path = dist / ".vite" / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, []
    if not isinstance(manifest, dict):
        return None, []
    entry = manifest.get("src/main.tsx")
    if not isinstance(entry, dict):
        return None, []
    file_value = entry.get("file")
    if not isinstance(file_value, str):
        return None, []
    css_value = entry.get("css", [])
    css = (
        [value for value in css_value if isinstance(value, str)]
        if isinstance(css_value, list)
        else []
    )
    return file_value, css


def add_private_headers(response: HttpResponse) -> HttpResponse:
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response["Pragma"] = "no-cache"
    response["Expires"] = "0"
    response["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; font-src 'self'; "
        "style-src 'self'; script-src 'self'; base-uri 'self'; "
        "form-action 'self'; frame-ancestors 'none'"
    )
    return response


def render_inertia(
    request: HttpRequest,
    component: str,
    props: dict[str, Any],
    *,
    status: int = 200,
    encrypt_history: bool = True,
) -> HttpResponse:
    page: dict[str, Any] = {
        "component": component,
        "props": props,
        "url": request.get_full_path(),
        "version": str(settings.SWING_WEB_ASSET_VERSION),
    }
    if encrypt_history:
        page["encryptHistory"] = True
    if request.headers.get("X-Inertia") == "true":
        response = JsonResponse(page, status=status)
        response["X-Inertia"] = "true"
        response["Vary"] = "X-Inertia"
        return response
    js_file, css_files = _vite_assets()
    encoded = (
        json.dumps(page, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    response = render(
        request,
        "research_browser/app.html",
        {
            "page_json": mark_safe(encoded),  # noqa: S308 - escaped JSON script payload
            "vite_js": f"/static/{js_file}" if js_file else None,
            "vite_css": [f"/static/{item}" for item in css_files],
        },
        status=status,
    )
    response["Vary"] = "X-Inertia"
    return response
