"""Plan 97 permanent fetch command: behaviour tests with fake transport.

Recorded-shape payloads only — zero live network. The fake exchange is
keyed by the exact URLs discovered in the Plan 96 probe
(``symbol=`` per-company lists; XBRL on the archives host).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from typing import cast

import pytest

from swing_trading_ai_assistant.fundamentals import cli
from swing_trading_ai_assistant.fundamentals.fetch import (
    AnnualQualityFacts,
    FundamentalsFetchError,
    annual_quality_facts,
    fetch_retained_annual_report,
    fetch_symbol,
    filing_inventory_audit,
    inspect_annual_quality,
    point_in_time_quality,
    point_in_time_roe,
    public_filing_time,
    retained_annual_quality,
)
from swing_trading_ai_assistant.market_data.http import HttpResponse

LIST_API = "https://www.nseindia.com/api/corporates-financial-results"
ARCHIVE = "https://nsearchives.nseindia.in/corporate/xbrl"


def _list_url(symbol: str, period: str) -> str:
    return f"{LIST_API}?index=equities&symbol={symbol}&period={period}"


def _record(
    symbol: str,
    *,
    seq: str,
    from_date: str,
    to_date: str,
    basis: str,
    xbrl_url: str,
    relating: str = "Third Quarter",
) -> dict[str, str]:
    return {
        "symbol": symbol,
        "isin": "INE000A01000",
        "companyName": "Test Company Limited",
        "fromDate": from_date,
        "toDate": to_date,
        "financialYear": "01-Apr-2024 To 31-Mar-2025",
        "relatingTo": relating,
        "consolidated": basis,
        "audited": "Un-Audited",
        "bank": "N",
        "broadCastDate": "27-Jan-2025 19:15:59",
        "seqNumber": seq,
        "xbrl": xbrl_url,
    }


def _xbrl_url(seq: str) -> str:
    return f"{ARCHIVE}/INDAS_TEST_{seq}_27012025071559.xml"


class FakeTransport:
    """URL-keyed fake exchange. Records every requested URL."""

    def __init__(self, responses: dict[str, HttpResponse]) -> None:
        self.responses = responses
        self.requested: list[str] = []

    def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
        self.requested.append(url)
        return self.responses.get(url, HttpResponse(status_code=404, body=b"missing"))


def _happy_transport() -> FakeTransport:
    q_records = [
        _record(
            "TATASTEEL",
            seq="11",
            from_date="01-Oct-2024",
            to_date="31-Dec-2024",
            basis="Consolidated",
            xbrl_url=_xbrl_url("11"),
        ),
        _record(
            "TATASTEEL",
            seq="12",
            from_date="01-Oct-2024",
            to_date="31-Dec-2024",
            basis="Non-Consolidated",
            xbrl_url=_xbrl_url("12"),
        ),
        _record(
            "TATASTEEL",
            seq="9",
            from_date="01-Jul-2024",
            to_date="30-Sep-2024",
            basis="Consolidated",
            xbrl_url=_xbrl_url("9"),
            relating="Second Quarter",
        ),
        _record(
            "TATASTEEL",
            seq="10",
            from_date="01-Jul-2024",
            to_date="30-Sep-2024",
            basis="Non-Consolidated",
            xbrl_url=_xbrl_url("10"),
            relating="Second Quarter",
        ),
    ]
    a_records = [
        _record(
            "TATASTEEL",
            seq="21",
            from_date="01-Apr-2023",
            to_date="31-Mar-2024",
            basis="Consolidated",
            xbrl_url=_xbrl_url("21"),
            relating="Annual",
        ),
        _record(
            "TATASTEEL",
            seq="22",
            from_date="01-Apr-2023",
            to_date="31-Mar-2024",
            basis="Non-Consolidated",
            xbrl_url=_xbrl_url("22"),
            relating="Annual",
        ),
    ]
    responses = {
        _list_url("TATASTEEL", "Quarterly"): HttpResponse(
            status_code=200, body=json.dumps(q_records).encode()
        ),
        _list_url("TATASTEEL", "Annual"): HttpResponse(
            status_code=200, body=json.dumps(a_records).encode()
        ),
    }
    for seq in ("11", "12", "9", "10", "21", "22"):
        responses[_xbrl_url(seq)] = HttpResponse(
            status_code=200, body=f"<xbrl seq={seq}/>".encode()
        )
    return FakeTransport(responses)


def test_fetch_stores_lists_xbrl_and_manifest(tmp_path: Path) -> None:
    transport = _happy_transport()
    report = fetch_symbol("TATASTEEL", tmp_path, transport=transport, max_periods=1)

    kinds = [(i.kind, i.status) for i in report.items]
    # 2 lists + (1 quarterly period + 1 annual period) x 2 bases = 6 stored
    assert kinds.count(("list", "stored")) == 2
    assert kinds.count(("xbrl", "stored")) == 4
    assert all(i.error_code is None for i in report.items)

    sym_dir = tmp_path / "TATASTEEL"
    for seq in ("11", "12", "21", "22"):
        stored = sym_dir / "xbrl" / f"{seq}.xml"
        assert stored.read_bytes() == f"<xbrl seq={seq}/>".encode()
    # older period beyond max_periods=1 must not be fetched
    assert _xbrl_url("9") not in transport.requested

    manifest = json.loads((sym_dir / "fetch-manifest.json").read_text())
    assert len(manifest["items"]) == len(report.items)
    for item in manifest["items"]:
        data = (tmp_path / item["relative_path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == item["sha256"]


def test_rerun_is_idempotent_without_refetching_xbrl(tmp_path: Path) -> None:
    transport = _happy_transport()
    first = fetch_symbol("TATASTEEL", tmp_path, transport=transport, max_periods=1)
    calls_after_first = list(transport.requested)

    second = fetch_symbol("TATASTEEL", tmp_path, transport=transport, max_periods=1)

    assert {i.status for i in second.items} <= {"stored", "already_present"}
    xbrl_second_run = [
        u for u in transport.requested[len(calls_after_first) :] if "xbrl" in u
    ]
    assert xbrl_second_run == []
    assert len(second.items) == len(first.items)


def test_symbol_mismatch_fails_closed(tmp_path: Path) -> None:
    transport = _happy_transport()
    bad = _record(
        "OTHERCO",
        seq="99",
        from_date="01-Oct-2024",
        to_date="31-Dec-2024",
        basis="Consolidated",
        xbrl_url=_xbrl_url("99"),
    )
    transport.responses[_list_url("TATASTEEL", "Quarterly")] = HttpResponse(
        status_code=200, body=json.dumps([bad]).encode()
    )

    with pytest.raises(FundamentalsFetchError) as excinfo:
        fetch_symbol("TATASTEEL", tmp_path, transport=transport)

    assert excinfo.value.code == "SYMBOL_MISMATCH"
    assert not list(tmp_path.rglob("*.xml"))
    assert not any("xbrl" in u for u in transport.requested)


def test_disallowed_xbrl_host_recorded_not_fetched(tmp_path: Path) -> None:
    transport = _happy_transport()
    evil = "https://evil.example/steal.xml"
    q = cast(
        list[dict[str, object]],
        json.loads(transport.responses[_list_url("TATASTEEL", "Quarterly")].body),
    )
    q[0]["xbrl"] = evil
    transport.responses[_list_url("TATASTEEL", "Quarterly")] = HttpResponse(
        status_code=200, body=json.dumps(q).encode()
    )

    report = fetch_symbol("TATASTEEL", tmp_path, transport=transport, max_periods=1)

    failed = [i for i in report.items if i.status == "failed"]
    assert len(failed) == 1
    assert failed[0].error_code == "XBRL_URL_NOT_ALLOWED"
    assert evil not in transport.requested


def test_xbrl_http_failure_recorded_per_item(tmp_path: Path) -> None:
    transport = _happy_transport()
    transport.responses[_xbrl_url("11")] = HttpResponse(status_code=404, body=b"gone")

    report = fetch_symbol("TATASTEEL", tmp_path, transport=transport, max_periods=1)

    failed = [i for i in report.items if i.status == "failed"]
    assert len(failed) == 1
    assert failed[0].error_code == "HTTP_404"
    assert (tmp_path / "TATASTEEL" / "xbrl" / "12.xml").exists()


def test_list_http_failure_is_typed(tmp_path: Path) -> None:
    transport = FakeTransport(
        {
            _list_url("TATASTEEL", "Quarterly"): HttpResponse(
                status_code=503, body=b"down"
            )
        }
    )

    with pytest.raises(FundamentalsFetchError) as excinfo:
        fetch_symbol("TATASTEEL", tmp_path, transport=transport)

    assert excinfo.value.code == "LIST_FETCH_FAILED"


def test_invalid_symbol_rejected_before_network(tmp_path: Path) -> None:
    transport = FakeTransport({})

    with pytest.raises(FundamentalsFetchError) as excinfo:
        fetch_symbol("BAD SYM!", tmp_path, transport=transport)

    assert excinfo.value.code == "INVALID_SYMBOL"
    assert transport.requested == []


def test_cli_success_prints_json_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    transport = _happy_transport()
    code = cli.main(
        [
            "fetch",
            "--symbol",
            "TATASTEEL",
            "--out-dir",
            str(tmp_path),
            "--max-periods",
            "1",
        ],
        transport=transport,
    )

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["symbol"] == "TATASTEEL"
    assert payload["stored"] == 6
    assert payload["failed"] == 0


def test_cli_typed_failure_exit_code_and_token(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    transport = FakeTransport(
        {
            _list_url("TATASTEEL", "Quarterly"): HttpResponse(
                status_code=503, body=b"down"
            )
        }
    )
    code = cli.main(
        ["fetch", "--symbol", "TATASTEEL", "--out-dir", str(tmp_path)],
        transport=transport,
    )

    captured = capsys.readouterr()
    assert code == 3
    assert "LIST_FETCH_FAILED" in captured.err


def test_no_records_found_when_all_lists_empty(tmp_path: Path) -> None:
    responses = {
        _list_url("ADANI", "Quarterly"): HttpResponse(status_code=200, body=b"[]"),
        _list_url("ADANI", "Annual"): HttpResponse(status_code=200, body=b"[]"),
    }
    transport = FakeTransport(responses)

    with pytest.raises(FundamentalsFetchError) as excinfo:
        fetch_symbol("ADANI", tmp_path, transport=transport)

    assert excinfo.value.code == "NO_RECORDS_FOUND"
    assert not any("xbrl" in u for u in transport.requested)


def test_partial_empty_period_still_proceeds(tmp_path: Path) -> None:
    transport = _happy_transport()
    transport.responses[_list_url("TATASTEEL", "Quarterly")] = HttpResponse(
        status_code=200, body=b"[]"
    )

    report = fetch_symbol("TATASTEEL", tmp_path, transport=transport, max_periods=1)

    assert any(i.kind == "xbrl" and i.status == "stored" for i in report.items)


def test_cli_no_records_found_exit3(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    responses = {
        _list_url("ADANI", "Quarterly"): HttpResponse(status_code=200, body=b"[]"),
        _list_url("ADANI", "Annual"): HttpResponse(status_code=200, body=b"[]"),
    }
    code = cli.main(
        ["fetch", "--symbol", "ADANI", "--out-dir", str(tmp_path)],
        transport=FakeTransport(responses),
    )

    captured = capsys.readouterr()
    assert code == 3
    assert "NO_RECORDS_FOUND" in captured.err


def test_quality_uses_dissemination_timestamp_and_exact_annual_contexts(tmp_path):
    record = {
        "isin": "INE002A01018",
        "audited": "Audited",
        "consolidated": "Consolidated",
        "fromDate": "01-Apr-2022",
        "toDate": "31-Mar-2023",
        "broadCastDate": "24-Apr-2023 19:00:00",
        "exchdisstime": "25-Apr-2023 09:30:00",
    }
    raw = b"""
    <xbrl>
      <context id="annual"><period><startDate>2022-04-01</startDate><endDate>2023-03-31</endDate></period></context>
      <context id="year-end"><period><instant>2023-03-31</instant></period></context>
      <ProfitLossAttributableToOwnersOfParent contextRef="annual" unitRef="INR">100</ProfitLossAttributableToOwnersOfParent>
      <EquityAttributableToOwnersOfParent contextRef="year-end" unitRef="INR">1000</EquityAttributableToOwnersOfParent>
      <DebtEquityRatio contextRef="year-end" unitRef="pure">0.4</DebtEquityRatio>
    </xbrl>"""
    fact = annual_quality_facts(record, raw)
    assert fact is not None
    assert (
        annual_quality_facts(record, raw.replace(b"2022-04-01", b"2023-01-01")) is None
    )
    issuer, sequence = "RELIANCE", "99"
    row = record | {
        "symbol": issuer,
        "seqNumber": sequence,
        "xbrl": _xbrl_url(sequence),
    }
    transport = FakeTransport(
        {
            _list_url(issuer, "Annual"): HttpResponse(
                status_code=200, body=json.dumps([row]).encode()
            ),
            _xbrl_url(sequence): HttpResponse(status_code=200, body=raw),
        }
    )
    fetch_symbol(issuer, tmp_path, transport=transport, periods=("Annual",))
    assert retained_annual_quality(tmp_path, issuer) == (fact,)
    (tmp_path / issuer / "xbrl" / f"{sequence}.xml").write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="digest mismatch"):
        retained_annual_quality(tmp_path, issuer)
    years = (
        replace(
            fact,
            period_end=date(2021, 3, 31),
            published=datetime.fromisoformat("2021-05-10T16:00:00+05:30"),
        ),
        replace(
            fact,
            period_end=date(2022, 3, 31),
            published=datetime.fromisoformat("2022-05-10T16:00:00+05:30"),
        ),
        fact,
    )
    cutoff = datetime.fromisoformat("2023-04-25T15:30:00+05:30")
    assert point_in_time_quality(years, fact.isin, cutoff, financial=False) == (
        0.1,
        0.1,
        -0.4,
    )
    before_dissemination = datetime.fromisoformat("2023-04-24T20:00:00+05:30")
    assert (
        point_in_time_quality(years, fact.isin, before_dissemination, financial=False)
        is None
    )
    no_strength = years[:2] + (replace(fact, debt_equity=None),)
    assert (
        point_in_time_quality(no_strength, fact.isin, cutoff, financial=False) is None
    )
    assert point_in_time_quality(no_strength, fact.isin, cutoff, financial=True) == (
        0.1,
        0.1,
        None,
    )
    assert point_in_time_quality(years, "INE000000000", cutoff, financial=False) is None


@pytest.mark.parametrize("bank", ["N", "B"])
def test_exchange_quality_binds_audited_year_despite_quarter_context(bank):
    record = {
        "symbol": "RELIANCE",
        "isin": "INE002A01018",
        "audited": "Audited",
        "consolidated": "Consolidated",
        "fromDate": "01-Apr-2022",
        "toDate": "31-Mar-2023",
        "broadCastDate": "24-Apr-2023 19:00:00",
        "exchdisstime": "24-Apr-2023 19:03:00",
        "bank": bank,
    }
    raw = b"""
    <xbrl xmlns:f="http://www.bseindia.com/xbrl/fin/2022-04-01/in-bse-fin">
      <context id="quarter"><entity><identifier>RELIANCE</identifier></entity>
        <period><startDate>2023-01-01</startDate><endDate>2023-03-31</endDate></period>
      </context>
      <context id="annual"><entity><identifier>RELIANCE</identifier></entity>
        <period><startDate>2023-01-01</startDate><endDate>2023-03-31</endDate></period>
      </context>
      <context id="year-end"><entity><identifier>RELIANCE</identifier></entity>
        <period><instant>2023-03-31</instant></period>
      </context>
      <f:DateOfStartOfReportingPeriod contextRef="annual">2022-04-01</f:DateOfStartOfReportingPeriod>
      <f:DateOfEndOfReportingPeriod contextRef="annual">2023-03-31</f:DateOfEndOfReportingPeriod>
      <f:WhetherResultsAreAuditedOrUnaudited contextRef="annual">Audited</f:WhetherResultsAreAuditedOrUnaudited>
      <f:NatureOfReportStandaloneConsolidated contextRef="annual">Consolidated</f:NatureOfReportStandaloneConsolidated>
      <f:ProfitOrLossAttributableToOwnersOfParent contextRef="annual" unitRef="INR">100</f:ProfitOrLossAttributableToOwnersOfParent>
      <f:ProfitOrLossAttributableToOwnersOfParent contextRef="quarter" unitRef="INR">999</f:ProfitOrLossAttributableToOwnersOfParent>
      <f:EquityAttributableToOwnersOfParent contextRef="year-end" unitRef="INR">1000</f:EquityAttributableToOwnersOfParent>
      <f:BorrowingsCurrent contextRef="year-end" unitRef="INR">100</f:BorrowingsCurrent>
      <f:BorrowingsNoncurrent contextRef="year-end" unitRef="INR">300</f:BorrowingsNoncurrent>
      <f:DebtEquityRatio contextRef="year-end" unitRef="pure">0</f:DebtEquityRatio>
      <f:ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates contextRef="annual" unitRef="INR">88</f:ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates>
      <f:Capital contextRef="year-end" unitRef="INR">100</f:Capital>
      <f:ReservesAndSurplus contextRef="year-end" unitRef="INR">800</f:ReservesAndSurplus>
    </xbrl>"""
    result = inspect_annual_quality(record, raw)
    assert result.status == "FACTS_VERIFIED"
    assert result.fact is not None
    expected = (88, 900, None) if bank == "B" else (100, 1000, 0.4)
    assert (
        result.fact.profit_inr,
        result.fact.equity_inr,
        result.fact.debt_equity,
    ) == expected
    assert inspect_annual_quality(record | {"symbol": "INFY"}, raw).fact is None
    assert (
        inspect_annual_quality(
            record, raw.replace(b"2022-04-01</f:", b"2023-01-01</f:")
        ).fact
        is None
    )
    if bank == "N":
        partial = inspect_annual_quality(
            record, raw.replace(b"BorrowingsNoncurrent", b"AnotherInstant")
        )
        assert partial.status == "PARTIAL_FACTS"
        assert partial.missing_fields == ("debt_equity",)
        zero = raw.replace(
            b">100</f:ProfitOrLossAttributableToOwnersOfParent>",
            b">0</f:ProfitOrLossAttributableToOwnersOfParent>",
        )
        assert inspect_annual_quality(record, zero).fact.profit_inr == 0.0
        inconsistent = zero.replace(
            b"</xbrl>",
            b'<f:ProfitLossForPeriod contextRef="annual" unitRef="INR">100</f:ProfitLossForPeriod>'
            b'<f:ProfitOrLossAttributableToNonControllingInterests contextRef="annual" unitRef="INR">0</f:ProfitOrLossAttributableToNonControllingInterests></xbrl>',
        )
        assert inspect_annual_quality(record, inconsistent).missing_fields == (
            "parent_profit",
        )


def test_quality_revisions_use_latest_unique_publication_known_at_decision():
    isin = "INE002A01018"
    first, second, third = (
        AnnualQualityFacts(
            isin,
            date(year, 3, 31),
            datetime.fromisoformat(f"{year}-04-23T16:00:00+05:30"),
            10,
            100,
            0.1,
        )
        for year in (2021, 2022, 2023)
    )
    conflict = replace(third, profit_inr=11)
    revision = replace(
        third,
        profit_inr=30,
        published=datetime.fromisoformat("2023-05-01T16:00:00+05:30"),
    )
    cutoff = datetime.fromisoformat("2023-05-01T15:30:00+05:30")
    after = datetime.fromisoformat("2023-05-02T15:30:00+05:30")
    assert (
        point_in_time_quality(
            (revision, second, first, third), isin, cutoff, financial=False
        )[0]
        == 0.1
    )
    all_versions = (revision, second, first, conflict, third)
    assert point_in_time_quality(all_versions, isin, cutoff, financial=False) is None
    assert point_in_time_quality(all_versions, isin, after, financial=False)[0] == 0.3
    assert point_in_time_roe((revision, third), isin, cutoff) == 0.1
    assert point_in_time_roe((conflict, third), isin, cutoff) is None
    assert point_in_time_roe(all_versions, isin, after) == 0.3
    assert point_in_time_roe(all_versions, isin, after.replace(year=2026)) is None


def test_one_public_dissemination_stamp_is_enough_and_date_only_defers():
    assert (
        public_filing_time("19-Jun-2014 12:05:03").isoformat()
        == "2014-06-19T12:05:03+05:30"
    )
    assert public_filing_time("19-Jun-2014").isoformat() == "2014-06-20T00:00:00+05:30"
    assert (
        public_filing_time("19-Jun-2014 12:05:03", "19-Jun-2014 12:07:04").isoformat()
        == "2014-06-19T12:07:04+05:30"
    )
    assert public_filing_time("-", "19-Jun-2014 12:07:04") is None


def test_annual_report_capture_requires_verified_dissemination_and_digest(tmp_path):
    directory = tmp_path / "annual_pdf"
    directory.mkdir()
    listing = directory / "INFY.json"
    url = "https://nsearchives.nseindia.in/annual_reports/INFY-2014.pdf"
    row = {
        "toYr": "2014",
        "fileName": url,
        "disseminationDateTime": "19-Jun-2014 12:05:03",
    }
    transport = FakeTransport(
        {url: HttpResponse(status_code=200, body=b"%PDF-1.4 sample")}
    )

    def retain(rows):
        raw = json.dumps({"data": rows})
        listing.write_text(
            json.dumps(
                {
                    "status": 200,
                    "raw_response": raw,
                    "sha256": hashlib.sha256(raw.encode()).hexdigest(),
                }
            )
        )

    retain([row | {"disseminationDateTime": "-"}])
    with pytest.raises(FundamentalsFetchError, match="REPORT_PUBLICATION_UNVERIFIED"):
        fetch_retained_annual_report(tmp_path, "INFY", 2014, transport=transport)
    assert transport.requested == []
    retain([row])
    assert (
        fetch_retained_annual_report(tmp_path, "INFY", 2014, transport=transport)[
            "status"
        ]
        == "stored"
    )
    assert (
        fetch_retained_annual_report(tmp_path, "INFY", 2014, transport=transport)[
            "status"
        ]
        == "already_present"
    )
    retain([row, row])
    with pytest.raises(FundamentalsFetchError, match="REPORT_VERSIONS_AMBIGUOUS"):
        fetch_retained_annual_report(tmp_path, "INFY", 2014, transport=transport)


def test_inventory_distinguishes_dated_reports_from_missing_structured_attachments(
    tmp_path,
):
    (tmp_path / "cohort.json").write_text(
        json.dumps({"roster": {"INFY": "INE009A01021"}})
    )
    packets = {
        "legacy": [
            {
                "symbol": "INFY",
                "toDate": "31-Mar-2014",
                "audited": "Audited",
                "consolidated": "Consolidated",
                "xbrl": "https://nsearchives.nseindia.in/corporate/xbrl/-",
            }
        ],
        "annual_pdf": {
            "data": [
                {
                    "toYr": "2014",
                    "fileName": "https://nsearchives.nseindia.in/annual_reports/AR_INFY.zip",
                    "broadcast_dttm": "10-JUN-2014 12:00:00",
                    "disseminationDateTime": "10-JUN-2014 12:05:00",
                }
            ]
        },
    }
    for surface, payload in packets.items():
        directory = tmp_path / surface
        directory.mkdir()
        raw = json.dumps(payload)
        (directory / "INFY.json").write_text(
            json.dumps(
                {
                    "status": 200,
                    "row_count": 1,
                    "raw_response": raw,
                    "sha256": hashlib.sha256(raw.encode()).hexdigest(),
                }
            )
        )

    annual = filing_inventory_audit(tmp_path)["annual"][2014]["unique_tickers"]
    assert annual == {
        "annual_pdf_attachment": 1,
        "annual_pdf_dated_attachment": 1,
        "annual_pdf_listed": 1,
        "legacy_listed": 1,
    }
    ledger = tmp_path / "legacy" / "INFY.json"
    packet = json.loads(ledger.read_bytes())
    ledger.write_text(json.dumps(packet | {"raw_response": "[]"}))
    with pytest.raises(ValueError, match="inventory response digest mismatch"):
        filing_inventory_audit(tmp_path)
