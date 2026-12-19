"""Retain date-bounded NSE action responses without assuming completeness."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import urllib.request
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, TypeGuard, cast

BASE = "https://www.nseindia.in/api/corporates-corporateActions"


def _action_rows(value: object) -> TypeGuard[list[dict[str, object]]]:
    return isinstance(value, list) and all(
        isinstance(row, dict) for row in cast(list[object], value)
    )


def request_url(start: date, end: date) -> str:
    if start > end or (end - start).days > 31:
        raise ValueError("invalid action window")
    return f"{BASE}?index=equities&from_date={start:%d-%m-%Y}&to_date={end:%d-%m-%Y}"


def retain(  # noqa: C901 - explicit evidence checks
    root: Path,
    start: date,
    end: date,
    body: bytes,
    retrieved: datetime,
    source_date: str | None,
    *,
    prospective: bool = False,
) -> dict[str, Any]:
    if (
        retrieved.utcoffset() is None
        or retrieved > datetime.now(UTC)
        or (not prospective and retrieved.date() < end)
    ):
        raise ValueError("invalid source timestamp")
    if prospective:
        today = retrieved.astimezone(timezone(timedelta(hours=5, minutes=30))).date()
        if not today <= start <= end <= today + timedelta(days=4):
            raise ValueError("invalid prospective notice window")
    if not 1 <= len(body) <= 8_000_000:
        raise ValueError("invalid action response size")
    rows: object = json.loads(body)
    if not _action_rows(rows):
        raise ValueError("invalid action response")
    for row in rows:
        symbol = row.get("symbol")
        ex_date = row.get("exDate")
        if not isinstance(symbol, str) or not symbol or not isinstance(ex_date, str):
            raise ValueError("incomplete action response")
        try:
            effective = datetime.strptime(ex_date, "%d-%b-%Y").date()
        except ValueError:
            try:
                effective = datetime.strptime(ex_date, "%d-%m-%Y").date()
            except ValueError:
                raise ValueError("invalid action date") from None
        if not start <= effective <= end:
            raise ValueError("action outside requested range")
    manifest: dict[str, object] = {
        "schema": "nse-prospective-veto-only@v1"
        if prospective
        else "nse-bounded-action-response@v1",
        "request_url": request_url(start, end),
        "from": str(start),
        "through": str(end),
        "retrieved_at": retrieved.astimezone(UTC).isoformat(),
        "source_date_header": source_date,
        "response_sha256": hashlib.sha256(body).hexdigest(),
        "response_bytes": len(body),
        "row_count": len(rows),
        "completeness": "UNVERIFIED_NO_PAGINATION_OR_COVERAGE_ASSERTION",
    }
    encoded = json.dumps(
        {"manifest": manifest, "response_base64": base64.b64encode(body).decode()},
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    identity = hashlib.sha256(encoded).hexdigest()
    directory = root / (
        "strategy-action-veto-only" if prospective else "strategy-action-evidence"
    )
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or directory.stat().st_uid != os.geteuid():
        raise ValueError("unsafe action evidence directory")
    path = directory / f"{identity}.json"
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        if path.is_symlink() or path.read_bytes() != encoded:
            raise ValueError("conflicting action evidence") from None
        return {"identity": identity, "manifest": manifest, "rows": rows}
    with os.fdopen(fd, "wb") as out:
        out.write(encoded)
        out.flush()
        os.fsync(out.fileno())
    return {"identity": identity, "manifest": manifest, "rows": rows}


def capture(
    root: Path, start: date, end: date, *, prospective: bool = False
) -> dict[str, Any]:
    url = request_url(start, end)
    request = urllib.request.Request(  # noqa: S310 - fixed NSE endpoint
        url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310 - fixed NSE endpoint
        if response.geturl() != url or response.status != 200:
            raise ValueError("unexpected action source response")
        body = response.read(8_000_001)
        source_date = response.headers.get("Date")
    return retain(
        root, start, end, body, datetime.now(UTC), source_date, prospective=prospective
    )
