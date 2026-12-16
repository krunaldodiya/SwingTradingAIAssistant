"""Official NSE bhavcopy adapter tests."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from swing_trading_ai_assistant.market_data.daily_candle_provider import (
    CanonicalEquityInstrument,
    DailyProviderError,
    DailyProviderRateLimited,
    available_daily_candle_providers,
    create_daily_candle_provider,
)
from swing_trading_ai_assistant.market_data.http import HttpResponse
from swing_trading_ai_assistant.market_data.nse_bhavcopy import (
    _MAX_CSV_BYTES,
    NseBhavcopyProvider,
    _event_factor,
    _session_url,
)

_OLD_KOTAK_ISIN = "INE237A01028"
_NEW_KOTAK_ISIN = "INE237A01036"
_AS_OF = date(2026, 12, 9)


def _zip_csv(name: str, text: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, text)
    return buffer.getvalue()


def _legacy_csv(
    rows: list[tuple[str, str, str, str, str, str, str, str]],
    *,
    stamp: str = "02-JAN-2023",
) -> bytes:
    lines = [
        "SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,"
        "TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,"
    ]
    for symbol, series, open_, high, low, close, volume, isin in rows:
        lines.append(
            f"{symbol},{series},{open_},{high},{low},{close},{close},{open_},"
            f"{volume},1000000,{stamp},10,{isin},"
        )
    return _zip_csv("cm02JAN2023bhav.csv", "\n".join(lines) + "\n")


def _udiff_csv(rows: list[tuple[str, str, str, str, str, str, str, str]]) -> bytes:
    lines = [
        "TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,"
        "OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,TtlTradgVol,"
        "TtlTrfVal,TtlNbOfTxsExctd"
    ]
    for symbol, series, open_, high, low, close, volume, isin in rows:
        lines.append(
            f"2024-07-08,2024-07-08,CM,NSE,STK,1,{isin},{symbol},{series},"
            f"{open_},{high},{low},{close},{close},{open_},{volume},1000000,10"
        )
    return _zip_csv(
        "BhavCopy_NSE_CM_0_0_0_20240708_F_0000.csv", "\n".join(lines) + "\n"
    )


def _corporate_actions(year: int) -> bytes:
    if year == 2026:
        return json.dumps(
            [
                {
                    "symbol": "KOTAKBANK",
                    "isin": _NEW_KOTAK_ISIN,
                    "exDate": "14-Jan-2026",
                    "subject": (
                        "Face Value Split (Sub-Division) - From Rs 5/- Per Share "
                        "To Re 1/- Per Share"
                    ),
                    "series": "EQ",
                }
            ]
        ).encode()
    return b"[]"


class _Transport:
    def __init__(self, responses: dict[str, bytes | int]) -> None:
        self.responses = responses
        self.requests: list[str] = []

    def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
        del headers
        self.requests.append(url)
        value = self.responses.get(url)
        if value is None:
            return HttpResponse(404, b"")
        if type(value) is int:
            return HttpResponse(value, b"")
        return HttpResponse(200, value)


def _instrument() -> CanonicalEquityInstrument:
    return CanonicalEquityInstrument(_NEW_KOTAK_ISIN, "NSE", "KOTAKBANK")


def _responses_for_legacy_session(body: bytes) -> dict[str, bytes | int]:
    responses: dict[str, bytes | int] = {_session_url(date(2023, 1, 2)): body}
    for year in (2023, 2024, 2025, 2026):
        responses[
            "https://www.nseindia.in/api/corporates-corporateActions"
            f"?index=equities&from_date=01-01-{year}&to_date=31-12-{year}"
        ] = _corporate_actions(year)
    return responses


def _provider(transport: _Transport, **kwargs: object) -> NseBhavcopyProvider:
    return NseBhavcopyProvider(  # type: ignore[arg-type]
        transport=transport,
        sessions=(date(2023, 1, 2),),
        as_of=_AS_OF,
        **kwargs,
    )


def test_registry_includes_nse_bhavcopy() -> None:
    assert available_daily_candle_providers() == (
        "bharatstock",
        "nse-bhavcopy",
        "upstox",
    )
    provider = create_daily_candle_provider(
        "nse-bhavcopy",
        transport=_Transport({}),
        sessions=(date(2023, 1, 2),),
        as_of=_AS_OF,
    )
    assert isinstance(provider, NseBhavcopyProvider)


def test_legacy_identity_change_and_split_adjustment() -> None:
    body = _legacy_csv(
        [
            (
                "KOTAKBANK",
                "EQ",
                "1827.80",
                "1830.00",
                "1820.00",
                "1825.05",
                "1125001",
                _OLD_KOTAK_ISIN,
            ),
            (
                "RELIANCE",
                "EQ",
                "2550.00",
                "2580.00",
                "2545.00",
                "2575.90",
                "2453414",
                "INE002A01018",
            ),
        ]
    )
    provider = _provider(_Transport(_responses_for_legacy_session(body)))
    bars = provider.fetch_daily_bars(_instrument(), date(2023, 1, 2), date(2023, 1, 2))
    assert len(bars) == 1
    bar = bars[0]
    assert bar.isin == _NEW_KOTAK_ISIN
    assert bar.symbol == "KOTAKBANK"
    assert bar.source_isin == _OLD_KOTAK_ISIN
    assert bar.source_symbol == "KOTAKBANK"
    assert bar.source_series == "EQ"
    assert bar.close == Decimal("1825.05")
    assert bar.adjustment_factor == Decimal("0.2")
    assert bar.adjusted_close == Decimal("365.01")
    assert bar.as_of == _AS_OF
    assert bar.adjustment_basis == "SPLIT_AND_BONUS_ADJUSTED"


def test_udiff_parse() -> None:
    body = _udiff_csv(
        [
            (
                "RELIANCE",
                "EQ",
                "3100.00",
                "3120.00",
                "3090.00",
                "3110.00",
                "100000",
                "INE002A01018",
            )
        ]
    )
    responses = {_session_url(date(2024, 7, 8)): body}
    for year in (2024, 2025, 2026):
        responses[
            "https://www.nseindia.in/api/corporates-corporateActions"
            f"?index=equities&from_date=01-01-{year}&to_date=31-12-{year}"
        ] = b"[]"
    provider = NseBhavcopyProvider(
        transport=_Transport(responses),
        sessions=(date(2024, 7, 8),),
        as_of=_AS_OF,
    )
    bars = provider.fetch_daily_bars(
        CanonicalEquityInstrument("INE002A01018", "NSE", "RELIANCE"),
        date(2024, 7, 8),
        date(2024, 7, 8),
    )
    assert len(bars) == 1
    assert bars[0].close == Decimal("3110.00")
    assert bars[0].volume == 100000


def test_non_equity_series_rows_are_not_substituted() -> None:
    body = _legacy_csv(
        [
            (
                "KOTAKBANK",
                "BZ",
                "1827.80",
                "1830.00",
                "1820.00",
                "1825.05",
                "1125001",
                _OLD_KOTAK_ISIN,
            )
        ]
    )
    provider = _provider(_Transport(_responses_for_legacy_session(body)))
    with pytest.raises(DailyProviderError) as error:
        provider.fetch_daily_bars(_instrument(), date(2023, 1, 2), date(2023, 1, 2))
    assert error.value.code == "PROVIDER_EMPTY_HISTORY"


def test_be_series_is_admitted() -> None:
    body = _legacy_csv(
        [
            (
                "KOTAKBANK",
                "BE",
                "1827.80",
                "1830.00",
                "1820.00",
                "1825.05",
                "1125001",
                _OLD_KOTAK_ISIN,
            )
        ]
    )
    provider = _provider(_Transport(_responses_for_legacy_session(body)))
    bars = provider.fetch_daily_bars(_instrument(), date(2023, 1, 2), date(2023, 1, 2))
    assert len(bars) == 1
    assert bars[0].source_series == "BE"


def test_unpublished_expected_session_fails_closed() -> None:
    provider = NseBhavcopyProvider(
        transport=_Transport({}),
        sessions=(date(2023, 1, 2),),
        as_of=_AS_OF,
    )
    with pytest.raises(DailyProviderError) as error:
        provider.fetch_daily_bars(_instrument(), date(2023, 1, 2), date(2023, 1, 2))
    assert error.value.code == "SOURCE_NOT_PUBLISHED"


def test_event_factor_classification() -> None:
    assert _event_factor("Bonus 4:1") == Decimal("0.2")
    assert _event_factor(
        "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"
    ) == Decimal("0.2")
    assert _event_factor("Dividend - Rs 30 Per Share") is None
    # Official 2021 subjects with upstream spellings (CAMS/ASHAPURMIN/NEOGEN).
    assert _event_factor("Interim Divdend - Rs 7.60 Per Share") is None
    assert _event_factor("Div - Rs 0.50 Per Sh") is None
    assert _event_factor("Extra-Ordinary General Meting") is None
    # Official 2022 hyphen variant is a real bonus (AJANTPHARM).
    assert _event_factor("Bonus- 1:2") == Decimal(2) / Decimal(3)
    # Official 2020 subjects with upstream spellings/hyphens (EMBASSY/SHREEPUSHK/NESTLEIND/NTPC).
    assert _event_factor(" Distribution - Rs 6.10 Per Unit") is None
    assert _event_factor(" Int Div-Rs 0.5 Per Sh") is None
    assert _event_factor(" Interim Dividned - Rs 135 Per Share") is None
    assert _event_factor(" Buy-Back") is None
    with pytest.raises(DailyProviderError) as error:
        _event_factor("Unexplained reorganisation")
    assert error.value.code == "CORPORATE_ACTION_EVENT_INVALID"


def test_identity_ambiguity_fails_closed() -> None:
    body = _legacy_csv(
        [
            (
                "KOTAKBANK",
                "EQ",
                "1827.80",
                "1830.00",
                "1820.00",
                "1825.05",
                "1125001",
                _OLD_KOTAK_ISIN,
            ),
            (
                "KOTAKBANK",
                "EQ",
                "1827.80",
                "1830.00",
                "1820.00",
                "1825.05",
                "1125001",
                "INE999A01099",
            ),
        ]
    )
    provider = _provider(_Transport(_responses_for_legacy_session(body)))
    with pytest.raises(DailyProviderError) as error:
        provider.fetch_daily_bars(_instrument(), date(2023, 1, 2), date(2023, 1, 2))
    assert error.value.code == "IDENTITY_AMBIGUOUS"


def test_raw_cache_is_reused(tmp_path: Path) -> None:
    body = _legacy_csv(
        [
            (
                "KOTAKBANK",
                "EQ",
                "1827.80",
                "1830.00",
                "1820.00",
                "1825.05",
                "1125001",
                _OLD_KOTAK_ISIN,
            )
        ]
    )
    first = _provider(
        _Transport(_responses_for_legacy_session(body)),
        storage_root=tmp_path,
    )
    first.fetch_daily_bars(_instrument(), date(2023, 1, 2), date(2023, 1, 2))
    assert list((tmp_path / "bhavcopy-raw").rglob("*.zip"))
    second_responses = {
        url: value
        for url, value in _responses_for_legacy_session(body).items()
        if "corporateActions" in url
    }
    second = _provider(_Transport(second_responses), storage_root=tmp_path)
    bars = second.fetch_daily_bars(_instrument(), date(2023, 1, 2), date(2023, 1, 2))
    assert len(bars) == 1
    assert bars[0].source_isin == _OLD_KOTAK_ISIN


def test_request_gate_runs_before_every_request() -> None:
    body = _legacy_csv(
        [
            (
                "KOTAKBANK",
                "EQ",
                "1827.80",
                "1830.00",
                "1820.00",
                "1825.05",
                "1125001",
                _OLD_KOTAK_ISIN,
            )
        ]
    )
    calls: list[int] = []
    provider = NseBhavcopyProvider(
        transport=_Transport(_responses_for_legacy_session(body)),
        sessions=(date(2023, 1, 2),),
        as_of=_AS_OF,
        request_gate=lambda: calls.append(1),
    )
    provider.fetch_daily_bars(_instrument(), date(2023, 1, 2), date(2023, 1, 2))
    assert len(calls) == provider.requests_used


def test_identity_graph_refreshes_when_new_sessions_load() -> None:
    first = date(2023, 1, 2)
    second = date(2023, 1, 3)
    responses: dict[str, bytes | int] = {
        _session_url(first): _legacy_csv(
            [
                (
                    "KOTAKBANK",
                    "EQ",
                    "1827.80",
                    "1830.00",
                    "1820.00",
                    "1825.05",
                    "1125001",
                    _OLD_KOTAK_ISIN,
                )
            ]
        ),
        _session_url(second): _legacy_csv(
            [
                (
                    "KOTAKBANK",
                    "EQ",
                    "1825.05",
                    "1840.00",
                    "1815.00",
                    "1830.00",
                    "1000000",
                    _OLD_KOTAK_ISIN,
                )
            ],
            stamp="03-JAN-2023",
        ),
    }
    for year in (2023, 2024, 2025, 2026):
        responses[
            "https://www.nseindia.in/api/corporates-corporateActions"
            f"?index=equities&from_date=01-01-{year}&to_date=31-12-{year}"
        ] = _corporate_actions(year)
    provider = NseBhavcopyProvider(
        transport=_Transport(responses),
        sessions=(first, second),
        as_of=_AS_OF,
    )
    first_bars = provider.fetch_daily_bars(_instrument(), first, first)
    second_bars = provider.fetch_daily_bars(_instrument(), second, second)
    assert len(first_bars) == 1
    assert len(second_bars) == 1
    assert second_bars[0].session == second


def test_warm_sessions_retains_published_raw_sources_only(
    tmp_path: Path,
) -> None:
    first = date(2023, 1, 2)
    second = date(2023, 1, 3)
    body = _legacy_csv(
        [
            (
                "KOTAKBANK",
                "EQ",
                "1827.80",
                "1830.00",
                "1820.00",
                "1825.05",
                "1125001",
                _OLD_KOTAK_ISIN,
            )
        ]
    )
    responses: dict[str, bytes | int] = {
        _session_url(first): body,
        _session_url(second): 404,
    }
    for year in range(2023, 2027):
        responses[
            "https://www.nseindia.in/api/corporates-corporateActions"
            f"?index=equities&from_date=01-01-{year}&to_date=31-12-{year}"
        ] = _corporate_actions(year)
    provider = NseBhavcopyProvider(
        transport=_Transport(responses),
        sessions=(first, second),
        as_of=_AS_OF,
        storage_root=tmp_path,
    )
    assert provider.warm_sessions(first, second) == (first,)
    assert len(list((tmp_path / "bhavcopy-raw").rglob("*.zip"))) == 1
    assert len(provider.last_source_digests) == 2
    assert provider.requests_used == 6


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "SOURCE_AUTHORIZATION"),
        (403, "SOURCE_AUTHORIZATION"),
        (408, "SOURCE_UNAVAILABLE"),
        (500, "SOURCE_UNAVAILABLE"),
        (400, "SOURCE_HTTP_ERROR"),
        (404, "SOURCE_NOT_PUBLISHED"),
    ],
)
def test_session_http_errors_are_typed(status: int, code: str) -> None:
    session = date(2023, 1, 2)
    provider = _provider(_Transport({_session_url(session): status}))

    with pytest.raises(DailyProviderError) as error:
        provider.fetch_daily_bars(_instrument(), session, session)

    assert error.value.code == code


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"not-a-zip",
    ],
)
def test_invalid_session_bodies_are_typed(body: bytes) -> None:
    session = date(2023, 1, 2)
    provider = _provider(_Transport({_session_url(session): body}))

    with pytest.raises(DailyProviderError) as error:
        provider.fetch_daily_bars(_instrument(), session, session)

    assert error.value.code == "SOURCE_INVALID"


def test_multiple_csv_members_are_rejected() -> None:
    session = date(2023, 1, 2)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("one.csv", "a\n")
        archive.writestr("two.csv", "b\n")
    provider = _provider(_Transport({_session_url(session): buffer.getvalue()}))

    with pytest.raises(DailyProviderError) as error:
        provider.fetch_daily_bars(_instrument(), session, session)

    assert error.value.code == "SOURCE_INVALID"


def test_request_budget_exhaustion_is_typed() -> None:
    first = date(2023, 1, 2)
    second = date(2023, 1, 3)
    body = _legacy_csv(
        [
            (
                "KOTAKBANK",
                "EQ",
                "1827.80",
                "1830.00",
                "1820.00",
                "1825.05",
                "1125001",
                _OLD_KOTAK_ISIN,
            )
        ]
    )
    provider = NseBhavcopyProvider(
        transport=_Transport({_session_url(first): body}),
        sessions=(first, second),
        as_of=_AS_OF,
        max_requests=1,
    )

    with pytest.raises(DailyProviderError) as error:
        provider.fetch_daily_bars(_instrument(), first, second)

    assert error.value.code == "REQUEST_BUDGET_EXHAUSTED"


def test_rate_limit_is_typed() -> None:
    session = date(2023, 1, 2)
    provider = _provider(_Transport({_session_url(session): 429}))

    with pytest.raises(DailyProviderRateLimited) as error:
        provider.fetch_daily_bars(_instrument(), session, session)

    assert error.value.code == "RATE_LIMITED"


def test_missing_corporate_action_source_fails_closed() -> None:
    session = date(2023, 1, 2)
    body = _legacy_csv(
        [
            (
                "KOTAKBANK",
                "EQ",
                "1827.80",
                "1830.00",
                "1820.00",
                "1825.05",
                "1125001",
                _OLD_KOTAK_ISIN,
            )
        ]
    )
    provider = _provider(_Transport({_session_url(session): body}))

    with pytest.raises(DailyProviderError) as error:
        provider.fetch_daily_bars(_instrument(), session, session)

    assert error.value.code == "CORPORATE_ACTION_UNAVAILABLE"


def test_oversized_csv_member_is_rejected_before_reading_it() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("oversized.csv", b"x" * (_MAX_CSV_BYTES + 1))

    with pytest.raises(DailyProviderError) as error:
        NseBhavcopyProvider()._parse_session(  # pyright: ignore[reportPrivateUsage]
            _AS_OF, buffer.getvalue()
        )

    assert error.value.code == "SOURCE_RESPONSE_LIMIT"


@pytest.mark.parametrize(
    ("session", "member", "timestamp", "admitted"),
    [
        (
            date(2020, 7, 13),
            "cm13JUL2020bhav.csv/cm13JUL2020bhav.csv",
            "13-Jul-20",
            True,
        ),
        (date(2020, 7, 13), "cm13JUL2020bhav.csv", "14-Jul-20", False),
        (date(2020, 7, 13), "cm13JUL2020bhav.csv", "13-Jul-21", False),
        (date(1920, 7, 13), "cm13JUL2020bhav.csv", "13-Jul-20", False),
    ],
)
def test_legacy_short_year_requires_matching_exchange_member_and_session(
    session: date,
    member: str,
    timestamp: str,
    admitted: bool,
) -> None:
    columns = "SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,\n"
    row = f"RELIANCE,EQ,1800,1900,1790,1870,1870,1800,1000,1870000,{timestamp},10,INE002A01018,\n"
    provider = NseBhavcopyProvider()
    resolved = provider._parse_session(session, _zip_csv(member, columns + row))
    if admitted:
        assert len(resolved.rows) == 1 and resolved.rows[0].session == session
        assert not resolved.invalid_keys
    else:
        assert not resolved.rows
        assert {"RELIANCE", "INE002A01018"} <= resolved.invalid_keys
