"""Research-only adapter that excludes provably future action events.

It retains original response bytes. Unknown or unparseable relevant events still
abort the whole request. It does not resolve pre-ISIN symbols or dividends.
"""

import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from historical_action_diagnosis import classify

from swing_trading_ai_assistant.market_data import nse_bhavcopy as nse
from swing_trading_ai_assistant.market_data.corporate_actions import _valid_isin
from swing_trading_ai_assistant.market_data.daily_candle_provider import (
    DailyProviderError,
)


class LegacyAsOfProvider(nse.NseBhavcopyProvider):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._unresolved_entitlements = []
        self._unknown_notices = []

    def retained_action_notices(
        self, year: int, *, retained_before: datetime | None = None
    ) -> dict[str, tuple[dict[str, object], ...]]:
        """Read immutable, digest-checked annual action responses without network access.

        Separate revisions stay visible so research can require agreement.
        The archive alone does not attest coverage or announcement time.
        """
        if self._storage_root is None:
            return {}
        directory = (
            self._storage_root / "corporate-actions" / "source=nse" / f"year={year:04d}"
        )
        revisions = {}
        for path in sorted(directory.glob("*.json")):
            if not nse._DIGEST.fullmatch(path.stem):
                continue
            if (
                retained_before is not None
                and path.stat().st_mtime >= retained_before.timestamp()
            ):
                continue
            if (
                not path.is_file()
                or path.is_symlink()
                or path.stat().st_size > nse._MAX_BODY_BYTES
            ):
                raise DailyProviderError("CORPORATE_ACTION_INVALID")
            body = path.read_bytes()
            if hashlib.sha256(body).hexdigest() != path.stem:
                raise DailyProviderError("CORPORATE_ACTION_INVALID")
            try:
                payload = json.loads(body)
            except (UnicodeDecodeError, ValueError):
                raise DailyProviderError("CORPORATE_ACTION_INVALID") from None
            if (
                not isinstance(payload, list)
                or len(payload) > nse._MAX_EVENTS_PER_YEAR
                or not all(isinstance(row, dict) for row in payload)
            ):
                raise DailyProviderError("CORPORATE_ACTION_INVALID")
            revisions[path.stem] = tuple(payload)
        return revisions

    def fetch_daily_bars(self, instrument, start, end):
        bars = super().fetch_daily_bars(instrument, start, end)
        symbols = {instrument.symbol, *(bar.source_symbol for bar in bars)}
        isins = {instrument.isin, *(bar.source_isin for bar in bars)}
        if any(
            start < day <= self._as_of
            and (not _valid_isin(isin) or symbol in symbols or isin in isins)
            for day, symbol, isin in self._unknown_notices
        ):
            raise DailyProviderError("CORPORATE_ACTION_EVENT_INVALID")
        if any(
            start < day <= self._as_of and (symbol in symbols or isin in isins)
            for day, symbol, isin in self._unresolved_entitlements
        ):
            raise DailyProviderError("CORPORATE_ACTION_ENTITLEMENT_UNRESOLVED")
        return bars

    def _events_for_year(self, year):  # noqa: C901 - strict action evidence checks
        cached = self._events_cache.get(year)
        if cached is not None:
            return cached
        response = self._get(nse._corporate_action_url(year), "application/json")
        if response.status_code != 200 or not response.body:
            raise DailyProviderError("CORPORATE_ACTION_UNAVAILABLE")
        try:
            data = json.loads(response.body)
        except (ValueError, UnicodeDecodeError):
            raise DailyProviderError("CORPORATE_ACTION_INVALID") from None
        if type(data) is not list or len(data) > nse._MAX_EVENTS_PER_YEAR:
            raise DailyProviderError("CORPORATE_ACTION_INVALID")
        self._write_corporate_actions(year, response.body)
        events = []
        for row in data:
            if type(row) is not dict:
                raise DailyProviderError("CORPORATE_ACTION_INVALID")
            if nse._text(row.get("series")) not in {"EQ", "BE"}:
                continue
            symbol = nse._text(row.get("symbol"))
            subject = nse._text(row.get("subject"))
            if not nse._valid_symbol(symbol) or not subject:
                continue
            try:
                ex_day = nse._parse_session_date(
                    row.get("exDate"), ("%d-%b-%Y", "%d-%m-%Y")
                )
            except ValueError:
                raise DailyProviderError("CORPORATE_ACTION_EVENT_INVALID") from None
            if ex_day > self._as_of:
                continue
            lower = subject.casefold()
            if any(
                marker in lower
                for marker in (
                    "dividend",
                    "divdend",
                    "dividned",
                    "div of",
                    "div -",
                    "demerger",
                    "merger",
                    "amalgamation",
                    "scheme",
                    "right",
                    "distribution",
                    "reduction",
                    "delisting",
                )
            ):
                self._unresolved_entitlements.append(
                    (ex_day, symbol, nse._text(row.get("isin")))
                )
            category, factor_text = classify(subject)
            if category == "unresolved":
                self._unknown_notices.append(
                    (ex_day, symbol, nse._text(row.get("isin")))
                )
                continue
            factor = None if factor_text is None else Decimal(factor_text)
            if factor is None:
                continue
            raw_isin = nse._text(row.get("isin"))
            isin = raw_isin if _valid_isin(raw_isin) else None
            events.append(nse._CorporateAction(symbol, isin, ex_day, subject, factor))
        result = tuple(sorted(events, key=lambda x: (x.ex_date, x.symbol, x.subject)))
        self._events_cache[year] = result
        return result


def probe(root: Path, instrument, start: date, end: date):
    provider = LegacyAsOfProvider(storage_root=root, as_of=end)
    return provider.fetch_daily_bars(instrument, start, end)
