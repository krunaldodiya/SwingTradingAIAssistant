"""Official company directory service (Plan 97 follow-up).

Lists every officially listed equity symbol from the NSE security master
(``EQUITY_L.csv``) so callers can discover the exact trading name to pass
to :mod:`.fetch` instead of guessing group names.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from swing_trading_ai_assistant.market_data.http import (
    DEFAULT_USER_AGENT,
    HttpTransport,
    HttpTransportError,
)

from .fetch import FundamentalsFetchError

DIRECTORY_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
_REQUIRED_HEADERS = {"SYMBOL", "NAME OF COMPANY", "SERIES", "ISIN NUMBER"}
_HEADERS = {"User-Agent": DEFAULT_USER_AGENT, "Accept": "text/csv, */*"}


@dataclass(frozen=True)
class CompanyRecord:
    symbol: str
    name: str
    series: str
    isin: str


def _parse_directory(text: str) -> tuple[CompanyRecord, ...]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise FundamentalsFetchError("DIRECTORY_INVALID")
    headers = {name.strip() for name in reader.fieldnames if name and name.strip()}
    if not _REQUIRED_HEADERS.issubset(headers):
        raise FundamentalsFetchError("DIRECTORY_INVALID")
    records: list[CompanyRecord] = []
    for raw in reader:
        row: dict[str, str] = {}
        for key, value in raw.items():
            if isinstance(key, str) and isinstance(value, str):
                row[key.strip()] = value.strip()
        symbol = row.get("SYMBOL", "")
        if not symbol:
            continue
        records.append(
            CompanyRecord(
                symbol=symbol,
                name=row.get("NAME OF COMPANY", ""),
                series=row.get("SERIES", ""),
                isin=row.get("ISIN NUMBER", ""),
            )
        )
    if not records:
        raise FundamentalsFetchError("DIRECTORY_INVALID")
    return tuple(records)


def list_companies(
    transport: HttpTransport,
    *,
    filter_text: str | None = None,
    series: str | None = "EQ",
) -> tuple[CompanyRecord, ...]:
    """Fetch, parse, and filter the official equity directory.

    ``series=None`` returns every listed series; the default ``"EQ"``
    restricts to the main equity segment used for research.
    """
    try:
        response = transport.get(DIRECTORY_URL, dict(_HEADERS))
    except HttpTransportError as exc:
        raise FundamentalsFetchError("DIRECTORY_FETCH_FAILED") from exc
    if response.status_code != 200:
        raise FundamentalsFetchError("DIRECTORY_FETCH_FAILED")
    try:
        text = response.body.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FundamentalsFetchError("DIRECTORY_INVALID") from exc
    records = _parse_directory(text)
    if series is not None:
        records = tuple(r for r in records if r.series == series)
    if filter_text:
        needle = filter_text.strip().upper()
        if needle:
            records = tuple(
                r
                for r in records
                if needle in r.symbol.upper() or needle in r.name.upper()
            )
    return records
