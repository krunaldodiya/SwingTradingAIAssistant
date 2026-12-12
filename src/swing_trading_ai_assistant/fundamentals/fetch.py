"""Permanent NSE financial-results fetch service (Plan 97, slice 1).

Fetches per-symbol list payloads plus bounded recent XBRL payloads from
official NSE endpoints and retains raw bytes immutably with a sha256
manifest. No parsing into models happens here (store slice follows).
Fail-closed rules from the Plan 96 probe:

- per-company lists require the ``symbol=`` parameter (``sym=`` is silently
  ignored by NSE and returns a market-wide list) — returned records are
  re-validated against the requested symbol before anything is fetched;
- XBRL payloads are fetched only from allowlisted NSE archives hosts.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit

from swing_trading_ai_assistant.market_data.http import (
    DEFAULT_USER_AGENT,
    HttpTransport,
    HttpTransportError,
)

LIST_API_URL = "https://www.nseindia.com/api/corporates-financial-results"
ALLOWED_XBRL_HOSTS = frozenset({"nsearchives.nseindia.in", "nsearchives.nseindia.com"})
LIST_PERIODS = ("Quarterly", "Annual")

_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]*$")
_HEADERS = {"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"}


class FundamentalsFetchError(RuntimeError):
    """Typed fetch failure; ``code`` is the stable machine token."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class FetchItem:
    kind: str  # "list" | "xbrl"
    url: str
    relative_path: str
    sha256: str | None
    status: str  # "stored" | "already_present" | "failed"
    error_code: str | None = None


@dataclass(frozen=True)
class FetchReport:
    symbol: str
    items: tuple[FetchItem, ...]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _store_bytes(dest: Path, data: bytes) -> tuple[str, str]:
    """Store immutable bytes; return (status, sha256). Never overwrites."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    digest = _sha256(data)
    if dest.exists():
        if _sha256(dest.read_bytes()) == digest:
            return "already_present", digest
        raise FundamentalsFetchError("STORE_CONFLICT")
    dest.write_bytes(data)
    return "stored", digest


def _str_field(record: dict[str, object], name: str) -> str:
    value = record.get(name)
    return value if isinstance(value, str) else ""


def _fetch_list_records(
    symbol: str, period: str, transport: HttpTransport
) -> tuple[bytes, list[dict[str, object]]]:
    url = f"{LIST_API_URL}?index=equities&symbol={symbol}&period={period}"
    try:
        response = transport.get(url, dict(_HEADERS))
    except HttpTransportError as exc:
        raise FundamentalsFetchError("LIST_FETCH_FAILED") from exc
    if response.status_code != 200:
        raise FundamentalsFetchError("LIST_FETCH_FAILED")
    try:
        parsed: object = json.loads(response.body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise FundamentalsFetchError("LIST_INVALID_JSON") from exc
    if not isinstance(parsed, list):
        raise FundamentalsFetchError("LIST_INVALID_JSON")
    records: list[dict[str, object]] = []
    for item in cast(list[object], parsed):
        if not isinstance(item, dict):
            raise FundamentalsFetchError("LIST_INVALID_JSON")
        item_dict = cast(dict[object, object], item)
        record: dict[str, object] = {}
        for key, value in item_dict.items():
            if not isinstance(key, str):
                raise FundamentalsFetchError("LIST_INVALID_JSON")
            record[key] = value
        records.append(record)
    if any(record.get("symbol") != symbol for record in records):
        raise FundamentalsFetchError("SYMBOL_MISMATCH")
    return response.body, records


def _select_records(
    records: list[dict[str, object]], max_periods: int
) -> list[dict[str, object]]:
    """Latest ``max_periods`` distinct periods, all bases/revisions kept."""
    selected_periods: list[tuple[object, object]] = []
    for record in records:
        key = (record.get("fromDate"), record.get("toDate"))
        if key not in selected_periods:
            selected_periods.append(key)
    wanted = set(selected_periods[:max_periods])
    return [r for r in records if (r.get("fromDate"), r.get("toDate")) in wanted]


def _fetch_xbrl_item(
    record: dict[str, object], symbol: str, sym_dir: Path, transport: HttpTransport
) -> FetchItem:
    url = _str_field(record, "xbrl")
    seq = _str_field(record, "seqNumber")
    relative_path = f"{symbol}/xbrl/{seq}.xml"
    if not seq:
        return FetchItem("xbrl", url, relative_path, None, "failed", "XBRL_SEQ_MISSING")
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_XBRL_HOSTS:
        return FetchItem(
            "xbrl", url, relative_path, None, "failed", "XBRL_URL_NOT_ALLOWED"
        )
    dest = sym_dir / "xbrl" / f"{seq}.xml"
    if dest.exists():
        return FetchItem(
            "xbrl", url, relative_path, _sha256(dest.read_bytes()), "already_present"
        )
    try:
        response = transport.get(url, dict(_HEADERS))
    except HttpTransportError:
        return FetchItem("xbrl", url, relative_path, None, "failed", "TRANSPORT_FAILED")
    if response.status_code != 200:
        return FetchItem(
            "xbrl", url, relative_path, None, "failed", f"HTTP_{response.status_code}"
        )
    status, digest = _store_bytes(dest, response.body)
    return FetchItem("xbrl", url, relative_path, digest, status)


def fetch_symbol(
    symbol: str,
    out_dir: Path,
    *,
    transport: HttpTransport,
    periods: tuple[str, ...] = LIST_PERIODS,
    max_periods: int = 8,
) -> FetchReport:
    """Fetch and retain raw list + XBRL payloads for one symbol.

    Raises :class:`FundamentalsFetchError` for list-level failures
    (fail-closed). Per-XBRL failures are recorded on the report items.
    """
    normalized = symbol.strip().upper()
    if not _SYMBOL_RE.match(normalized):
        raise FundamentalsFetchError("INVALID_SYMBOL")
    if max_periods < 1:
        raise FundamentalsFetchError("INVALID_ARGUMENT")
    if any(period not in LIST_PERIODS for period in periods):
        raise FundamentalsFetchError("INVALID_PERIOD")

    sym_dir = out_dir / normalized
    items: list[FetchItem] = []
    total_records = 0
    for period in periods:
        body, records = _fetch_list_records(normalized, period, transport)
        total_records += len(records)
        digest = _sha256(body)
        list_relative = f"{normalized}/lists/{period}-{digest[:12]}.json"
        status, _ = _store_bytes(
            sym_dir / "lists" / f"{period}-{digest[:12]}.json", body
        )
        list_url = f"{LIST_API_URL}?index=equities&symbol={normalized}&period={period}"
        items.append(FetchItem("list", list_url, list_relative, digest, status))
        items.extend(
            _fetch_xbrl_item(record, normalized, sym_dir, transport)
            for record in _select_records(records, max_periods)
        )

    if total_records == 0:
        # Wrong/short symbol (e.g. a group name): never report silent success.
        raise FundamentalsFetchError("NO_RECORDS_FOUND")

    manifest = {
        "symbol": normalized,
        "items": [asdict(item) for item in items],
    }
    sym_dir.mkdir(parents=True, exist_ok=True)
    (sym_dir / "fetch-manifest.json").write_text(
        json.dumps(manifest, indent=1, sort_keys=True) + "\n"
    )
    return FetchReport(symbol=normalized, items=tuple(items))
