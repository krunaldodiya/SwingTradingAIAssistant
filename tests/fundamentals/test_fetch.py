"""Plan 97 permanent fetch command: behaviour tests with fake transport.

Recorded-shape payloads only — zero live network. The fake exchange is
keyed by the exact URLs discovered in the Plan 96 probe
(``symbol=`` per-company lists; XBRL on the archives host).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import cast

import pytest

from swing_trading_ai_assistant.fundamentals import cli
from swing_trading_ai_assistant.fundamentals.fetch import (
    FundamentalsFetchError,
    fetch_symbol,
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
