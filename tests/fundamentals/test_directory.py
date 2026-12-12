"""Companies directory command: parse/filter/table behaviour (fake transport).

Recorded-shape EQUITY_L.csv only — zero live network.
"""

from __future__ import annotations

import pytest

from swing_trading_ai_assistant.fundamentals import cli
from swing_trading_ai_assistant.fundamentals.directory import list_companies
from swing_trading_ai_assistant.fundamentals.fetch import FundamentalsFetchError
from swing_trading_ai_assistant.market_data.http import HttpResponse

DIRECTORY_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"

CSV_BODY = (
    b"SYMBOL,NAME OF COMPANY, SERIES, DATE OF LISTING, PAID UP VALUE,"
    b" MARKET LOT, ISIN NUMBER, FACE VALUE\n"
    b"ADANIENT,Adani Enterprises Limited,EQ,21-AUG-2000,1,1,INE423A01024,1\n"
    b"ADANIPORTS,Adani Ports and Special Economic Zone Limited,EQ,03-NOV-2008,2,1,INE742F01042,2\n"
    b"TATASTEEL,Tata Steel Limited,EQ,01-JAN-1990,1,1,INE081A01012,1\n"
    b"SOMECO,Some Smaller Company Limited,BE,01-JAN-2020,10,1,INE000B01000,10\n"
)


class FakeTransport:
    def __init__(self, body: bytes, status: int = 200) -> None:
        self._body = body
        self._status = status
        self.requested: list[str] = []

    def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
        self.requested.append(url)
        return HttpResponse(status_code=self._status, body=self._body)


def test_list_companies_parses_and_defaults_to_eq_series() -> None:
    transport = FakeTransport(CSV_BODY)
    records = list_companies(transport)

    assert [r.symbol for r in records] == ["ADANIENT", "ADANIPORTS", "TATASTEEL"]
    first = records[0]
    assert first.name == "Adani Enterprises Limited"
    assert first.series == "EQ"
    assert first.isin == "INE423A01024"
    assert transport.requested == [DIRECTORY_URL]


def test_list_companies_filter_is_case_insensitive_on_symbol_and_name() -> None:
    records = list_companies(FakeTransport(CSV_BODY), filter_text="adani")
    assert [r.symbol for r in records] == ["ADANIENT", "ADANIPORTS"]

    by_name = list_companies(FakeTransport(CSV_BODY), filter_text="STEEL")
    assert [r.symbol for r in by_name] == ["TATASTEEL"]


def test_list_companies_all_series_includes_be() -> None:
    records = list_companies(FakeTransport(CSV_BODY), series=None)
    assert [r.symbol for r in records][-1] == "SOMECO"
    assert records[-1].series == "BE"


def test_list_companies_invalid_header_fails_closed() -> None:
    with pytest.raises(FundamentalsFetchError) as excinfo:
        list_companies(FakeTransport(b"WRONG,HEADER\n1,2\n"))
    assert excinfo.value.code == "DIRECTORY_INVALID"


def test_list_companies_http_failure_fails_closed() -> None:
    with pytest.raises(FundamentalsFetchError) as excinfo:
        list_companies(FakeTransport(b"down", status=503))
    assert excinfo.value.code == "DIRECTORY_FETCH_FAILED"


def test_cli_companies_table_with_filter(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = cli.main(
        ["companies", "--filter", "adani"], transport=FakeTransport(CSV_BODY)
    )

    assert code == 0
    out = capsys.readouterr().out
    assert "SYMBOL" in out
    assert "ADANIENT" in out
    assert "ADANIPORTS" in out
    assert "TATASTEEL" not in out
    assert "SOMECO" not in out  # BE excluded by default


def test_cli_companies_all_series_flag(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = cli.main(
        ["companies", "--all-series", "--filter", "smaller"],
        transport=FakeTransport(CSV_BODY),
    )

    assert code == 0
    out = capsys.readouterr().out
    assert "SOMECO" in out
    assert "BE" in out
