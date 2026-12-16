import json
from datetime import date
from types import SimpleNamespace

import pytest

from legacy_asof_provider import LegacyAsOfProvider
from swing_trading_ai_assistant.market_data.daily_candle_provider import (
    DailyProviderError,
)


def test_unrecognized_future_event_skipped_but_past_event_quarantined(monkeypatch):
    provider = LegacyAsOfProvider(as_of=date(2012, 1, 6), cache_raw=False)
    rows = [
        {
            "series": "EQ",
            "symbol": "CCCL",
            "isin": "INE002A01018",
            "exDate": "12-Dec-2012",
            "subject": "General Corporate Purposes",
        }
    ]
    monkeypatch.setattr(
        provider,
        "_get",
        lambda *_: SimpleNamespace(status_code=200, body=json.dumps(rows).encode()),
    )
    assert provider._events_for_year(2012) == ()
    provider._events_cache.clear()
    rows[0]["exDate"] = "05-Jan-2012"
    assert provider._events_for_year(2012) == ()
    assert provider._unknown_notices == [(date(2012, 1, 5), "CCCL", "INE002A01018")]


def test_unparseable_action_date_is_quarantined(monkeypatch):
    provider = LegacyAsOfProvider(as_of=date(2012, 1, 6), cache_raw=False)
    rows = [
        {
            "series": "EQ",
            "symbol": "ABC",
            "isin": "INE002A01018",
            "exDate": "not-a-date",
            "subject": "Annual Closure",
        }
    ]
    monkeypatch.setattr(
        provider,
        "_get",
        lambda *_: SimpleNamespace(status_code=200, body=json.dumps(rows).encode()),
    )
    with pytest.raises(DailyProviderError, match="CORPORATE_ACTION_EVENT_INVALID"):
        provider._events_for_year(2012)


def test_exact_historical_face_value_split_is_parsed(monkeypatch):
    provider = LegacyAsOfProvider(as_of=date(2012, 12, 31), cache_raw=False)
    rows = [
        {
            "series": "EQ",
            "symbol": "SYMPHONY",
            "isin": "INE225D01027",
            "exDate": "10-Oct-2012",
            "subject": "Face Value Split Rs.10/- To Rs.2/-",
        }
    ]
    monkeypatch.setattr(
        provider,
        "_get",
        lambda *_: SimpleNamespace(status_code=200, body=json.dumps(rows).encode()),
    )
    assert str(provider._events_for_year(2012)[0].factor) == "0.2"


def test_target_unbooked_dividend_is_quarantined(monkeypatch):
    from swing_trading_ai_assistant.market_data import nse_bhavcopy

    provider = LegacyAsOfProvider(as_of=date(2012, 1, 6), cache_raw=False)
    instrument = SimpleNamespace(symbol="ABC", isin="INE002A01018")
    bar = SimpleNamespace(source_symbol="ABC", source_isin="INE002A01018")
    monkeypatch.setattr(
        nse_bhavcopy.NseBhavcopyProvider, "fetch_daily_bars", lambda *a: (bar,)
    )
    provider._unresolved_entitlements = [(date(2012, 1, 5), "OTHER", "INE225D01027")]
    assert provider.fetch_daily_bars(
        instrument, date(2012, 1, 2), date(2012, 1, 6)
    ) == (bar,)
    provider._unresolved_entitlements.append((date(2012, 1, 5), "ABC", "INE002A01018"))
    with pytest.raises(DailyProviderError, match="ENTITLEMENT_UNRESOLVED"):
        provider.fetch_daily_bars(instrument, date(2012, 1, 2), date(2012, 1, 6))


def test_unknown_action_quarantines_affected_identity_only(monkeypatch):
    from swing_trading_ai_assistant.market_data import nse_bhavcopy

    provider = LegacyAsOfProvider(as_of=date(2012, 1, 6), cache_raw=False)
    instrument = SimpleNamespace(symbol="ABC", isin="INE002A01018")
    bar = SimpleNamespace(source_symbol="ABC", source_isin="INE002A01018")
    monkeypatch.setattr(
        nse_bhavcopy.NseBhavcopyProvider, "fetch_daily_bars", lambda *a: (bar,)
    )
    provider._unknown_notices = [(date(2012, 1, 5), "OTHER", "INE225D01027")]
    assert provider.fetch_daily_bars(
        instrument, date(2012, 1, 2), date(2012, 1, 6)
    ) == (bar,)
    provider._unknown_notices.append((date(2012, 1, 5), "ABC", "INE002A01018"))
    with pytest.raises(DailyProviderError, match="CORPORATE_ACTION_EVENT_INVALID"):
        provider.fetch_daily_bars(instrument, date(2012, 1, 2), date(2012, 1, 6))


def test_be_series_unrecognized_actions_are_quarantined(monkeypatch):
    provider = LegacyAsOfProvider(as_of=date(2012, 1, 6), cache_raw=False)
    rows = [
        {
            "series": "BE",
            "symbol": "ABC",
            "isin": "INE002A01018",
            "exDate": "05-Jan-2012",
            "subject": "General Corporate Purposes",
        }
    ]
    monkeypatch.setattr(
        provider,
        "_get",
        lambda *_: SimpleNamespace(status_code=200, body=json.dumps(rows).encode()),
    )
    assert provider._events_for_year(2012) == ()
    assert provider._unknown_notices == [(date(2012, 1, 5), "ABC", "INE002A01018")]
