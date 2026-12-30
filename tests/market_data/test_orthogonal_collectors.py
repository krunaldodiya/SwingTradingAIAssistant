from __future__ import annotations

import hashlib
import json
import stat
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from swing_trading_ai_assistant.market_data import orthogonal_collectors as collectors
from swing_trading_ai_assistant.market_data.orthogonal_collectors import (
    BoardMeetingRecord,
    BrentCrudeRecord,
    CollectionSource,
    CollectionStatus,
    IndiaVixRecord,
    UsdInrReferenceRecord,
)
from swing_trading_ai_assistant.market_data.orthogonal_evidence import (
    IST,
    CorporateAnnouncement,
    CorporateAnnouncementUnavailable,
    EvidenceStatus,
    FiiDiiFlowVintage,
    NseMtoDeliveryRow,
    NseSecBhavdataDeliveryRow,
    VintageType,
)
from swing_trading_ai_assistant.market_data.runtime_identity_manifest import (
    MARKET_DATA_RUNTIME_SOURCE_SHA256_V1,
)

_SESSION = date(2026, 12, 28)
_OBSERVED = datetime(2026, 12, 28, 18, 0, tzinfo=IST)
_BASE_URLS = {
    source: collectors._source_url(source, _SESSION)
    for source in collectors.SOURCE_ORDER
}


def _sec_csv(*, session_text: str = "28-Dec-2026") -> bytes:
    header = (
        "SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, "
        "LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, "
        "NO_OF_TRADES, DELIV_QTY, DELIV_PER"
    )
    rows = [
        f"INFY,EQ,{session_text},100,101,102,99,101,100,100.5,1200,0.5,12,600,50.00",
        f"TCS,EQ,{session_text},200,201,202,199,201,200,200.5,2000,1.2,20,-,-",
    ]
    return ("\n".join([header, *rows]) + "\n").encode()


def _mto_dat() -> bytes:
    return (
        b"Security Wise Delivery Position - Compulsory Rolling Settlement\n"
        b"10,MTO,28122026,3000,0000002\n"
        b"Trade Date <28-DEC-2026>,Settlement Type \n"
        b"Record Type,Sr No,Name of Security,Quantity Traded,"
        b"Deliverable Quantity(gross across client level),"
        b"% of Deliverable Quantity to Traded Quantity\n"
        b"20,1,INFY,EQ,1000,400,40.00\n"
        b"20,2,TCS,EQ,2000,-,-\n"
    )


def _announcements_json() -> bytes:
    return json.dumps(
        [
            {
                "symbol": "INFY",
                "isin": "INE009A01021",
                "subject": "Board Meeting",
                "broadcast_at_ist": "2026-12-28T15:30:00+05:30",
                "attachment_url": "https://nsearchives.nseindia.com/corporate/example.pdf",
            }
        ]
    ).encode()


def _board_meetings_json() -> bytes:
    return json.dumps(
        {
            "data": [
                {
                    "symbol": "TCS",
                    "isin": "INE467B01029",
                    "meeting_date": "2026-12-30",
                    "purpose": "Financial Results",
                    "broadcast_at": "2026-12-28 16:00:00",
                    "attachment": "-",
                }
            ]
        }
    ).encode()


def _india_vix_csv() -> bytes:
    header = (
        "Index Name,Index Date,Open Index Value,High Index Value,Low Index Value,"
        "Closing Index Value,Points Change,Change(%),Volume,Turnover (Rs. Cr.),"
        "P/E,P/B,Div Yield"
    )
    row = "India VIX,28-Dec-2026,13.10,13.45,12.90,13.25,0.15,1.15,0,0,0,0,0"
    return f"{header}\n{row}\n".encode()


def _usd_inr_csv() -> bytes:
    return b"observation_date,DEXINUS\n2026-12-28,84.2500\n"


def _brent_csv() -> bytes:
    return b"observation_date,DCOILBRENTEU\n2026-12-27,72.15\n2026-12-28,72.80\n"


def _live_board_meetings_json() -> bytes:
    return json.dumps(
        [
            {
                "bm_symbol": "TCS",
                "bm_date": "30-Dec-2026",
                "bm_purpose": "Financial Results",
                "bm_desc": "",
                "attchmntFile": "https://nsearchives.nseindia.com/corporate/example.pdf",
                "an_dt": "28-Dec-2026 16:00:00",
                "sort_date": "2026-12-28 16:00:00",
            },
            {
                "bm_symbol": "INFY",
                "bm_date": "31-Dec-2026",
                "bm_purpose": "",
                "bm_desc": "Dividend",
                "attchmntFile": "-",
            },
        ]
    ).encode()


def _live_fii_dii_json() -> bytes:
    return json.dumps(
        [
            {
                "category": "DII",
                "date": "28-Dec-2026",
                "buyValue": "15,180.14",
                "sellValue": "13,682.35",
                "netValue": "1,497.79",
            },
            {
                "category": "FII/FPI *",
                "date": "28-Dec-2026",
                "buyValue": "20,302.84",
                "sellValue": "20,803.36",
                "netValue": "-500.52",
            },
        ]
    ).encode()


def _fii_dii_json(*, vintage: str = "PROVISIONAL") -> bytes:
    return json.dumps(
        {
            "vintage": vintage,
            "data": [
                {
                    "date": "28-Dec-2026",
                    "category": "FII/FPI",
                    "buyValue": "1234.56",
                    "sellValue": "1200.00",
                    "netValue": "34.56",
                },
                {
                    "date": "28-Dec-2026",
                    "category": "DII",
                    "buyValue": "900.00",
                    "sellValue": "910.50",
                    "netValue": "-10.50",
                },
            ],
        }
    ).encode()


def _happy_responses() -> dict[str, tuple[int, str, bytes]]:
    return {
        _BASE_URLS[CollectionSource.NSE_SEC_BHAVDATA_FULL]: (
            200,
            "text/csv",
            _sec_csv(),
        ),
        _BASE_URLS[CollectionSource.NSE_MTO_DELIVERY]: (
            200,
            "text/plain",
            _mto_dat(),
        ),
        _BASE_URLS[CollectionSource.NSE_ANNOUNCEMENTS]: (
            200,
            "application/json",
            _announcements_json(),
        ),
        _BASE_URLS[CollectionSource.NSE_BOARD_MEETINGS]: (
            200,
            "application/json",
            _board_meetings_json(),
        ),
        _BASE_URLS[CollectionSource.NSE_INDIA_VIX]: (
            200,
            "text/csv",
            _india_vix_csv(),
        ),
        _BASE_URLS[CollectionSource.USD_INR_REFERENCE]: (
            200,
            "text/csv",
            _usd_inr_csv(),
        ),
        _BASE_URLS[CollectionSource.BRENT_CRUDE]: (
            200,
            "text/csv",
            _brent_csv(),
        ),
        _BASE_URLS[CollectionSource.NSE_FII_DII_FLOWS]: (
            200,
            "application/json",
            _fii_dii_json(),
        ),
    }


class _FetchCall:
    def __init__(self, url: str, timeout_seconds: float, max_bytes: int) -> None:
        self.url = url
        self.timeout_seconds = timeout_seconds
        self.max_bytes = max_bytes


class _FakeFetch:
    def __init__(
        self,
        responses: dict[str, tuple[int, str, bytes] | Exception],
    ) -> None:
        self.responses = responses
        self.calls: list[_FetchCall] = []

    def __call__(
        self, url: str, *, timeout_seconds: float, max_bytes: int
    ) -> tuple[int, str, bytes]:
        self.calls.append(_FetchCall(url, timeout_seconds, max_bytes))
        response = self.responses[url]
        if isinstance(response, Exception):
            raise response
        return response


def _results_by_source(
    bundle: collectors.DailyOrthogonalBundle,
) -> dict[CollectionSource, collectors.SourceCollectionResult]:
    return {result.receipt.source: result for result in bundle.results}


def _collect_json(
    source: CollectionSource, payload: object
) -> collectors.SourceCollectionResult:
    if source is CollectionSource.NSE_ANNOUNCEMENTS:
        collector = collectors.collect_nse_announcements
    elif source is CollectionSource.NSE_BOARD_MEETINGS:
        collector = collectors.collect_nse_board_meetings
    else:
        assert source is CollectionSource.NSE_FII_DII_FLOWS
        collector = collectors.collect_fii_dii_flows
    return collector(
        _SESSION,
        fetch=_FakeFetch(
            {
                _BASE_URLS[source]: (
                    200,
                    "application/json",
                    json.dumps(payload).encode(),
                )
            }
        ),
        clock=lambda: _OBSERVED,
    )


def _broadcast_row(
    source: CollectionSource, aliases: list[tuple[str, object]]
) -> dict[str, object]:
    if source is CollectionSource.NSE_ANNOUNCEMENTS:
        row: dict[str, object] = {"symbol": "TCS", "subject": "Board Meeting"}
    else:
        assert source is CollectionSource.NSE_BOARD_MEETINGS
        row = {
            "bm_symbol": "TCS",
            "bm_date": "30-Dec-2026",
            "bm_purpose": "Financial Results",
        }
    for key, value in aliases:
        row[key] = value
    return row


def _file_snapshot(root: Path) -> dict[str, tuple[int, int, bytes, int]]:
    snapshot: dict[str, tuple[int, int, bytes, int]] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            info = path.stat()
            snapshot[path.relative_to(root).as_posix()] = (
                info.st_ino,
                info.st_mtime_ns,
                path.read_bytes(),
                stat.S_IMODE(info.st_mode),
            )
    return snapshot


def test_happy_bundle_collects_all_sources_with_immutable_provenance(
    tmp_path: Path,
) -> None:
    responses = _happy_responses()
    fetch = _FakeFetch(responses)
    sleeps: list[float] = []
    root = tmp_path / "orthogonal-store"

    bundle = collectors.collect_daily_orthogonal_bundle(
        root,
        session=_SESSION,
        fetch=fetch,
        clock=lambda: _OBSERVED,
        sleep=sleeps.append,
        spacing_seconds=0.25,
    )

    assert [result.receipt.source for result in bundle.results] == list(
        collectors.SOURCE_ORDER
    )
    assert len(fetch.calls) == 8
    assert [call.url for call in fetch.calls] == [
        _BASE_URLS[source] for source in collectors.SOURCE_ORDER
    ]
    assert all(call.timeout_seconds == 20.0 for call in fetch.calls)
    assert all(call.max_bytes == 8 * 1024 * 1024 for call in fetch.calls)
    assert sleeps == [0.25] * 7
    assert bundle.observed_at_ist == _OBSERVED
    assert bundle.coverage_document["all_collected"] is True
    assert bundle.coverage_document["source_count"] == 8
    assert bundle.coverage_document["status_counts"] == {
        "COLLECTED": 8,
        "UNAVAILABLE": 0,
        "BLOCKED_UPSTREAM": 0,
        "MALFORMED": 0,
    }
    assert bundle.coverage_document["missing_day_sources"] == []
    assert bundle.coverage_manifest_path == (
        "manifests/orthogonal-daily-coverage/2026-12-28/SNAPSHOT.json"
    )

    by_source = _results_by_source(bundle)
    expected_vintages = {
        CollectionSource.NSE_SEC_BHAVDATA_FULL: VintageType.FINAL,
        CollectionSource.NSE_MTO_DELIVERY: VintageType.FINAL,
        CollectionSource.NSE_ANNOUNCEMENTS: VintageType.SNAPSHOT,
        CollectionSource.NSE_BOARD_MEETINGS: VintageType.SNAPSHOT,
        CollectionSource.NSE_INDIA_VIX: VintageType.FINAL,
        CollectionSource.USD_INR_REFERENCE: VintageType.FINAL,
        CollectionSource.BRENT_CRUDE: VintageType.FINAL,
        CollectionSource.NSE_FII_DII_FLOWS: VintageType.PROVISIONAL,
    }
    for source in collectors.SOURCE_ORDER:
        result = by_source[source]
        body = responses[_BASE_URLS[source]][2]
        receipt = result.receipt
        assert receipt.status is CollectionStatus.COLLECTED
        assert receipt.observed_at_ist == _OBSERVED
        assert receipt.missing_day is False
        assert receipt.missing_reason is None
        assert receipt.error_code is None
        assert receipt.byte_length == len(body)
        assert receipt.payload_sha256 == hashlib.sha256(body).hexdigest()
        assert receipt.vintage_type is expected_vintages[source]
        assert receipt.row_count == len(result.records)
        assert result.artifact is not None
        assert receipt.artifact_manifest_path == (
            f"manifests/{source.value}/2026-12-28/"
            f"{expected_vintages[source].value}.json"
        )
        assert result.artifact.raw_path.read_bytes() == body
        assert stat.S_IMODE(result.artifact.raw_path.stat().st_mode) == 0o600
        assert stat.S_IMODE(result.artifact.manifest_path.stat().st_mode) == 0o600
        manifest = json.loads(result.artifact.manifest_path.read_text())
        assert manifest["source"] == source.value
        assert manifest["url"] == _BASE_URLS[source]
        assert manifest["session"] == "2026-12-28"
        assert manifest["vintage_type"] == expected_vintages[source].value
        assert manifest["status"] == "OK"
        assert manifest["missing_reason"] is None
        assert manifest["fetched_at_ist"] == _OBSERVED.isoformat()
        assert manifest["payload_sha256"] == receipt.payload_sha256

    sec = by_source[CollectionSource.NSE_SEC_BHAVDATA_FULL]
    assert sec.records[0] == NseSecBhavdataDeliveryRow(
        symbol="INFY",
        series="EQ",
        session=_SESSION,
        deliverable_qty=600,
        delivery_percent=Decimal("50.00"),
    )
    mto = by_source[CollectionSource.NSE_MTO_DELIVERY]
    assert len(mto.records) == 2
    assert isinstance(mto.records[0], NseMtoDeliveryRow)
    announcements = by_source[CollectionSource.NSE_ANNOUNCEMENTS]
    assert len(announcements.records) == 1
    announcement = announcements.records[0]
    assert isinstance(announcement, CorporateAnnouncement)
    assert announcement.broadcast_at_ist == datetime(2026, 12, 28, 15, 30, tzinfo=IST)
    assert announcement.first_observed_at_ist == _OBSERVED
    board = by_source[CollectionSource.NSE_BOARD_MEETINGS]
    meeting = board.records[0]
    assert isinstance(meeting, BoardMeetingRecord)
    assert meeting.meeting_date == date(2026, 12, 30)
    assert meeting.purpose == "Financial Results"
    assert meeting.broadcast_at_ist == datetime(2026, 12, 28, 16, 0, tzinfo=IST)
    vix = by_source[CollectionSource.NSE_INDIA_VIX]
    vix_record = vix.records[0]
    assert isinstance(vix_record, IndiaVixRecord)
    assert vix_record.close_value == Decimal("13.25")
    assert vix_record.open_value == Decimal("13.10")
    fx = by_source[CollectionSource.USD_INR_REFERENCE]
    fx_record = fx.records[0]
    assert isinstance(fx_record, UsdInrReferenceRecord)
    assert fx_record.rate == Decimal("84.25")
    assert fx_record.basis == "FRED_DEXINUS_NOON_BUYING_RATE"
    assert fx_record.source_published_at_ist is None
    brent = by_source[CollectionSource.BRENT_CRUDE]
    brent_record = brent.records[0]
    assert isinstance(brent_record, BrentCrudeRecord)
    assert brent_record.close_usd_per_barrel == Decimal("72.80")
    assert brent_record.series_id == "DCOILBRENTEU"
    flows = by_source[CollectionSource.NSE_FII_DII_FLOWS]
    assert len(flows.records) == 2
    assert {record.category for record in flows.records} == {"FII", "DII"}
    assert all(
        isinstance(record, FiiDiiFlowVintage)
        and record.vintage_type is VintageType.PROVISIONAL
        for record in flows.records
    )

    assert bundle.coverage_artifact is not None
    coverage_manifest = json.loads(bundle.coverage_artifact.manifest_path.read_text())
    assert coverage_manifest["source"] == collectors.COVERAGE_SOURCE
    assert coverage_manifest["session"] == "2026-12-28"
    assert coverage_manifest["fetched_at_ist"] == _OBSERVED.isoformat()
    assert (
        coverage_manifest["payload_sha256"]
        == hashlib.sha256(bundle.coverage_artifact.raw_path.read_bytes()).hexdigest()
    )
    assert json.loads(bundle.coverage_artifact.raw_path.read_text()) == (
        bundle.coverage_document
    )
    assert bundle.to_document()["dry_run"] is False
    assert bundle.to_document()["coverage_manifest_path"] == (
        "manifests/orthogonal-daily-coverage/2026-12-28/SNAPSHOT.json"
    )


def test_rerun_same_session_is_idempotent_without_clobber(tmp_path: Path) -> None:
    root = tmp_path / "orthogonal-store"
    responses = _happy_responses()
    first = collectors.collect_daily_orthogonal_bundle(
        root,
        session=_SESSION,
        fetch=_FakeFetch(responses),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
    )
    before = _file_snapshot(root)
    second = collectors.collect_daily_orthogonal_bundle(
        root,
        session=_SESSION,
        fetch=_FakeFetch(responses),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
    )
    after = _file_snapshot(root)
    assert after == before
    assert not list(root.rglob(".orthogonal-*.tmp"))
    assert second.coverage_artifact is not None
    assert first.coverage_artifact is not None
    assert second.coverage_artifact.manifest_path == (
        first.coverage_artifact.manifest_path
    )
    assert second.coverage_artifact.manifest_sha256 == (
        first.coverage_artifact.manifest_sha256
    )
    assert [result.receipt for result in second.results] == [
        result.receipt for result in first.results
    ]


def test_blocked_upstream_and_missing_day_do_not_hide_siblings(
    tmp_path: Path,
) -> None:
    responses: dict[str, tuple[int, str, bytes] | Exception] = dict(_happy_responses())
    responses[_BASE_URLS[CollectionSource.NSE_SEC_BHAVDATA_FULL]] = (
        403,
        "application/json",
        b'{"status":false}',
    )
    responses[_BASE_URLS[CollectionSource.NSE_MTO_DELIVERY]] = (
        429,
        "application/json",
        b'{"status":false}',
    )
    responses[_BASE_URLS[CollectionSource.NSE_ANNOUNCEMENTS]] = (
        200,
        "text/html",
        b"<html><body>Verify you are human - CAPTCHA challenge</body></html>",
    )
    responses[_BASE_URLS[CollectionSource.NSE_BOARD_MEETINGS]] = (
        collectors.HttpFetchError("HTTP2_RESET")
    )
    responses[_BASE_URLS[CollectionSource.NSE_INDIA_VIX]] = (
        503,
        "text/plain",
        b"temporarily unavailable",
    )
    responses[_BASE_URLS[CollectionSource.USD_INR_REFERENCE]] = (
        404,
        "text/plain",
        b"not found",
    )
    fetch = _FakeFetch(responses)
    sleeps: list[float] = []
    root = tmp_path / "orthogonal-store"

    bundle = collectors.collect_daily_orthogonal_bundle(
        root,
        session=_SESSION,
        fetch=fetch,
        clock=lambda: _OBSERVED,
        sleep=sleeps.append,
        spacing_seconds=0.5,
    )
    by_source = _results_by_source(bundle)
    expected_errors = {
        CollectionSource.NSE_SEC_BHAVDATA_FULL: (
            CollectionStatus.BLOCKED_UPSTREAM,
            "HTTP_403",
        ),
        CollectionSource.NSE_MTO_DELIVERY: (
            CollectionStatus.BLOCKED_UPSTREAM,
            "HTTP_429",
        ),
        CollectionSource.NSE_ANNOUNCEMENTS: (
            CollectionStatus.BLOCKED_UPSTREAM,
            "HTML_CHALLENGE",
        ),
        CollectionSource.NSE_BOARD_MEETINGS: (
            CollectionStatus.BLOCKED_UPSTREAM,
            "HTTP2_RESET",
        ),
        CollectionSource.NSE_INDIA_VIX: (
            CollectionStatus.BLOCKED_UPSTREAM,
            "HTTP_503",
        ),
        CollectionSource.USD_INR_REFERENCE: (
            CollectionStatus.UNAVAILABLE,
            "HTTP_404",
        ),
    }
    for source, (status, error_code) in expected_errors.items():
        result = by_source[source]
        assert result.receipt.status is status
        assert result.receipt.error_code == error_code
        assert result.artifact is None
        assert result.records == ()
    assert by_source[CollectionSource.USD_INR_REFERENCE].receipt.missing_day is True
    assert (
        by_source[CollectionSource.NSE_SEC_BHAVDATA_FULL].receipt.missing_day is False
    )
    assert by_source[CollectionSource.BRENT_CRUDE].receipt.status is (
        CollectionStatus.COLLECTED
    )
    assert by_source[CollectionSource.NSE_FII_DII_FLOWS].receipt.status is (
        CollectionStatus.COLLECTED
    )
    assert by_source[CollectionSource.BRENT_CRUDE].artifact is not None
    assert by_source[CollectionSource.NSE_FII_DII_FLOWS].artifact is not None
    assert len(fetch.calls) == 8
    assert len({call.url for call in fetch.calls}) == 8
    assert sleeps == [0.5] * 7
    assert bundle.coverage_document["all_collected"] is False
    assert bundle.coverage_document["blocked_sources"] == [
        "nse-announcements",
        "nse-board-meetings",
        "nse-india-vix",
        "nse-mto-delivery",
        "nse-sec-bhavdata-full",
    ]
    assert bundle.coverage_document["unavailable_sources"] == ["usd-inr-reference"]
    assert bundle.coverage_document["missing_day_sources"] == ["usd-inr-reference"]
    assert bundle.coverage_document["status_counts"] == {
        "COLLECTED": 2,
        "UNAVAILABLE": 1,
        "BLOCKED_UPSTREAM": 5,
        "MALFORMED": 0,
    }


def test_missing_broadcast_at_stays_none_and_is_not_backfilled(
    tmp_path: Path,
) -> None:
    responses = _happy_responses()
    responses[_BASE_URLS[CollectionSource.NSE_ANNOUNCEMENTS]] = (
        200,
        "application/json",
        json.dumps(
            [
                {
                    "symbol": "INFY",
                    "isin": "INE009A01021",
                    "subject": "Board Meeting",
                    "attachment_url": "-",
                }
            ]
        ).encode(),
    )
    responses[_BASE_URLS[CollectionSource.NSE_BOARD_MEETINGS]] = (
        200,
        "application/json",
        json.dumps(
            [
                {
                    "symbol": "TCS",
                    "isin": "INE467B01029",
                    "meeting_date": "2026-12-30",
                    "purpose": "Financial Results",
                }
            ]
        ).encode(),
    )
    bundle = collectors.collect_daily_orthogonal_bundle(
        tmp_path / "store",
        session=_SESSION,
        fetch=_FakeFetch(responses),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
        sources=[
            CollectionSource.NSE_ANNOUNCEMENTS,
            CollectionSource.NSE_BOARD_MEETINGS,
        ],
    )
    by_source = _results_by_source(bundle)
    announcement_result = by_source[CollectionSource.NSE_ANNOUNCEMENTS]
    announcement = announcement_result.records[0]
    assert isinstance(announcement, CorporateAnnouncementUnavailable)
    assert announcement.broadcast_at_ist is None
    assert announcement.first_observed_at_ist == _OBSERVED
    assert announcement.status is EvidenceStatus.UNAVAILABLE
    assert announcement.subject == "Board Meeting"
    assert announcement_result.receipt.flags == ("MISSING_BROADCAST_TIMESTAMP",)
    meeting_result = by_source[CollectionSource.NSE_BOARD_MEETINGS]
    meeting = meeting_result.records[0]
    assert isinstance(meeting, BoardMeetingRecord)
    assert meeting.broadcast_at_ist is None
    assert meeting.first_observed_at_ist == _OBSERVED
    assert meeting.meeting_date == date(2026, 12, 30)
    assert meeting.purpose == "Financial Results"
    assert meeting_result.receipt.flags == ("MISSING_BROADCAST_TIMESTAMP",)


def test_oversized_and_malformed_payloads_fail_closed_without_hiding_siblings(
    tmp_path: Path,
) -> None:
    responses: dict[str, tuple[int, str, bytes] | Exception] = dict(_happy_responses())
    responses[_BASE_URLS[CollectionSource.NSE_SEC_BHAVDATA_FULL]] = (
        200,
        "text/csv",
        b"x" * 2000,
    )
    responses[_BASE_URLS[CollectionSource.NSE_MTO_DELIVERY]] = (
        200,
        "text/plain",
        b"not an MTO file",
    )
    responses[_BASE_URLS[CollectionSource.NSE_ANNOUNCEMENTS]] = (
        200,
        "application/json",
        b"{not-json",
    )
    responses[_BASE_URLS[CollectionSource.NSE_BOARD_MEETINGS]] = (
        200,
        "application/json",
        b"[",
    )
    responses[_BASE_URLS[CollectionSource.NSE_INDIA_VIX]] = (
        200,
        "text/csv",
        b"wrong,header\n1,2\n",
    )
    responses[_BASE_URLS[CollectionSource.NSE_FII_DII_FLOWS]] = (
        200,
        "application/json",
        b'{"data":"not-a-list"}',
    )
    bundle = collectors.collect_daily_orthogonal_bundle(
        tmp_path / "store",
        session=_SESSION,
        fetch=_FakeFetch(responses),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
        max_bytes=1500,
    )
    by_source = _results_by_source(bundle)
    sec = by_source[CollectionSource.NSE_SEC_BHAVDATA_FULL]
    assert sec.receipt.status is CollectionStatus.MALFORMED
    assert sec.receipt.error_code == "RESPONSE_TOO_LARGE"
    assert sec.receipt.byte_length == 2000
    assert sec.receipt.payload_sha256 is None
    assert sec.artifact is None
    assert by_source[CollectionSource.NSE_MTO_DELIVERY].receipt.error_code == (
        "MALFORMED_DAT"
    )
    assert by_source[CollectionSource.NSE_ANNOUNCEMENTS].receipt.error_code == (
        "MALFORMED_JSON"
    )
    assert by_source[CollectionSource.NSE_BOARD_MEETINGS].receipt.error_code == (
        "MALFORMED_JSON"
    )
    assert by_source[CollectionSource.NSE_INDIA_VIX].receipt.status is (
        CollectionStatus.MALFORMED
    )
    assert by_source[CollectionSource.NSE_INDIA_VIX].receipt.error_code in {
        "MALFORMED_CSV",
        "MALFORMED_CSV_SCHEMA",
    }
    assert by_source[CollectionSource.NSE_FII_DII_FLOWS].receipt.error_code == (
        "MALFORMED_JSON_SCHEMA"
    )
    assert by_source[CollectionSource.USD_INR_REFERENCE].receipt.status is (
        CollectionStatus.COLLECTED
    )
    assert by_source[CollectionSource.BRENT_CRUDE].receipt.status is (
        CollectionStatus.COLLECTED
    )
    assert by_source[CollectionSource.USD_INR_REFERENCE].artifact is not None
    assert by_source[CollectionSource.BRENT_CRUDE].artifact is not None
    assert bundle.coverage_document["malformed_sources"] == [
        "nse-announcements",
        "nse-board-meetings",
        "nse-fii-dii-flows",
        "nse-india-vix",
        "nse-mto-delivery",
        "nse-sec-bhavdata-full",
    ]


def test_cli_dry_run_performs_zero_filesystem_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "never-created-store"
    fetch = _FakeFetch(_happy_responses())
    code = collectors.main(
        [
            "--storage-root",
            str(root),
            "--session",
            "2026-12-28",
            "--dry-run",
            "--output",
            "json",
        ],
        fetch=fetch,
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
    )
    assert code == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    document = json.loads(captured.out)
    assert document["dry_run"] is True
    assert document["all_collected"] is True
    assert document["source_count"] == 8
    assert document["coverage_manifest_path"] is None
    assert not root.exists()
    assert list(tmp_path.iterdir()) == []
    assert len(fetch.calls) == 8

    subset_fetch = _FakeFetch(_happy_responses())
    subset_code = collectors.main(
        [
            "--storage-root",
            str(root),
            "--session",
            "2026-12-28",
            "--sources",
            "nse-announcements",
            "nse-india-vix",
            "--dry-run",
        ],
        fetch=subset_fetch,
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
    )
    assert subset_code == 0
    subset_document = json.loads(capsys.readouterr().out)
    assert subset_document["source_count"] == 2
    assert [source["source"] for source in subset_document["sources"]] == [
        "nse-announcements",
        "nse-india-vix",
    ]
    assert len(subset_fetch.calls) == 2
    assert not root.exists()


def test_live_nse_board_meeting_shape_parses_without_fabricating_broadcast() -> None:
    responses = _happy_responses()
    responses[_BASE_URLS[CollectionSource.NSE_BOARD_MEETINGS]] = (
        200,
        "application/json",
        _live_board_meetings_json(),
    )
    result = collectors.collect_nse_board_meetings(
        _SESSION,
        fetch=_FakeFetch(responses),
        clock=lambda: _OBSERVED,
    )
    assert result.receipt.status is CollectionStatus.COLLECTED
    assert result.receipt.row_count == 2
    assert result.receipt.flags == ("MISSING_BROADCAST_TIMESTAMP",)
    first, second = result.records
    assert isinstance(first, BoardMeetingRecord)
    assert isinstance(second, BoardMeetingRecord)
    assert first.symbol == "TCS"
    assert first.meeting_date == date(2026, 12, 30)
    assert first.purpose == "Financial Results"
    assert first.broadcast_at_ist == datetime(2026, 12, 28, 16, 0, tzinfo=IST)
    assert second.symbol == "INFY"
    assert second.meeting_date == date(2026, 12, 31)
    assert second.purpose == "Dividend"
    assert second.broadcast_at_ist is None
    assert second.attachment_url is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("bm_symbol", None),
        ("bm_date", None),
        ("bm_purpose", None),
        ("bm_date", "not-a-date"),
        ("bm_symbol", " "),
    ],
)
def test_board_meetings_fail_closed_on_missing_or_invalid_mandatory_fields(
    field: str, value: object
) -> None:
    row: dict[str, object] = {
        "bm_symbol": "TCS",
        "bm_date": "30-Dec-2026",
        "bm_purpose": "Financial Results",
    }
    if value is None:
        row.pop(field)
    else:
        row[field] = value
    responses = _happy_responses()
    responses[_BASE_URLS[CollectionSource.NSE_BOARD_MEETINGS]] = (
        200,
        "application/json",
        json.dumps([row]).encode(),
    )
    result = collectors.collect_nse_board_meetings(
        _SESSION,
        fetch=_FakeFetch(responses),
        clock=lambda: _OBSERVED,
    )
    assert result.receipt.status is CollectionStatus.MALFORMED
    assert result.records == ()


def test_live_nse_fii_dii_untagged_shape_records_explicit_unknown_vintage(
    tmp_path: Path,
) -> None:
    responses = _happy_responses()
    responses[_BASE_URLS[CollectionSource.NSE_FII_DII_FLOWS]] = (
        200,
        "application/json",
        _live_fii_dii_json(),
    )
    bundle = collectors.collect_daily_orthogonal_bundle(
        tmp_path / "flows",
        session=_SESSION,
        fetch=_FakeFetch(responses),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
        sources=[CollectionSource.NSE_FII_DII_FLOWS],
    )
    result = bundle.results[0]
    assert result.receipt.status is CollectionStatus.COLLECTED
    assert result.receipt.vintage_type is VintageType.UNKNOWN
    assert result.receipt.row_count == 2
    assert len(result.records) == 2
    assert all(
        isinstance(record, FiiDiiFlowVintage)
        and record.vintage_type is VintageType.UNKNOWN
        for record in result.records
    )
    by_category = {
        record.category: record
        for record in result.records
        if isinstance(record, FiiDiiFlowVintage)
    }
    assert set(by_category) == {"FII", "DII"}
    assert by_category["FII"].buy_value_cr == Decimal("20302.84")
    assert by_category["FII"].net_value_cr == Decimal("-500.52")
    assert by_category["DII"].net_value_cr == Decimal("1497.79")
    assert result.artifact is not None
    assert (
        result.receipt.artifact_manifest_path
        == "manifests/nse-fii-dii-flows/2026-12-28/UNKNOWN.json"
    )
    assert result.artifact.manifest["vintage_type"] == "UNKNOWN"


def test_fii_dii_vintage_variants_and_untagged_default_to_unknown(
    tmp_path: Path,
) -> None:
    responses = _happy_responses()
    responses[_BASE_URLS[CollectionSource.NSE_FII_DII_FLOWS]] = (
        200,
        "application/json",
        json.dumps(
            [
                {
                    "date": "2026-12-28",
                    "category": "FII/FPI",
                    "buyValue": "10.00",
                    "sellValue": "8.00",
                    "netValue": "2.00",
                    "provisional": False,
                },
                {
                    "date": "2026-12-28",
                    "category": "DII",
                    "buyValue": "5.00",
                    "sellValue": "5.00",
                    "netValue": "0.00",
                    "vintage_type": "FINAL",
                },
            ]
        ).encode(),
    )
    final_bundle = collectors.collect_daily_orthogonal_bundle(
        tmp_path / "final",
        session=_SESSION,
        fetch=_FakeFetch(responses),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
        sources=[CollectionSource.NSE_FII_DII_FLOWS],
    )
    final_result = final_bundle.results[0]
    assert final_result.receipt.status is CollectionStatus.COLLECTED
    assert final_result.receipt.vintage_type is VintageType.FINAL
    assert all(
        isinstance(record, FiiDiiFlowVintage)
        and record.vintage_type is VintageType.FINAL
        for record in final_result.records
    )

    untagged = dict(responses)
    untagged[_BASE_URLS[CollectionSource.NSE_FII_DII_FLOWS]] = (
        200,
        "application/json",
        json.dumps(
            [
                {
                    "date": "2026-12-28",
                    "category": "FII",
                    "buyValue": "10.00",
                    "sellValue": "8.00",
                    "netValue": "2.00",
                }
            ]
        ).encode(),
    )
    untagged_bundle = collectors.collect_daily_orthogonal_bundle(
        tmp_path / "untagged-vintage",
        session=_SESSION,
        fetch=_FakeFetch(untagged),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
        sources=[CollectionSource.NSE_FII_DII_FLOWS],
        dry_run=True,
    )
    untagged_result = untagged_bundle.results[0]
    assert untagged_result.receipt.status is CollectionStatus.COLLECTED
    assert untagged_result.receipt.vintage_type is VintageType.UNKNOWN
    assert all(
        isinstance(record, FiiDiiFlowVintage)
        and record.vintage_type is VintageType.UNKNOWN
        for record in untagged_result.records
    )

    malformed_indicator = dict(responses)
    malformed_indicator[_BASE_URLS[CollectionSource.NSE_FII_DII_FLOWS]] = (
        200,
        "application/json",
        json.dumps(
            [
                {
                    "date": "2026-12-28",
                    "category": "FII",
                    "buyValue": "10.00",
                    "sellValue": "8.00",
                    "netValue": "2.00",
                    "vintage_type": "REVISED",
                }
            ]
        ).encode(),
    )
    malformed_bundle = collectors.collect_daily_orthogonal_bundle(
        tmp_path / "malformed-vintage",
        session=_SESSION,
        fetch=_FakeFetch(malformed_indicator),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
        sources=[CollectionSource.NSE_FII_DII_FLOWS],
        dry_run=True,
    )
    malformed_result = malformed_bundle.results[0]
    assert malformed_result.receipt.status is CollectionStatus.MALFORMED
    assert malformed_result.receipt.error_code == "MALFORMED_VINTAGE"


def test_connection_reset_and_fetch_error_map_to_blocked_upstream(
    tmp_path: Path,
) -> None:
    responses: dict[str, tuple[int, str, bytes] | Exception] = dict(_happy_responses())
    responses[_BASE_URLS[CollectionSource.NSE_ANNOUNCEMENTS]] = ConnectionResetError(
        "HTTP/2 stream reset"
    )
    responses[_BASE_URLS[CollectionSource.NSE_BOARD_MEETINGS]] = (
        collectors.HttpFetchError("HTTP2_RESET")
    )
    bundle = collectors.collect_daily_orthogonal_bundle(
        tmp_path / "store",
        session=_SESSION,
        fetch=_FakeFetch(responses),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
        sources=[
            CollectionSource.NSE_ANNOUNCEMENTS,
            CollectionSource.NSE_BOARD_MEETINGS,
        ],
    )
    by_source = _results_by_source(bundle)
    for source in (
        CollectionSource.NSE_ANNOUNCEMENTS,
        CollectionSource.NSE_BOARD_MEETINGS,
    ):
        result = by_source[source]
        assert result.receipt.status is CollectionStatus.BLOCKED_UPSTREAM
        assert result.receipt.error_code == "HTTP2_RESET"
        assert result.artifact is None


def test_collectors_module_is_bound_in_runtime_identity_manifest() -> None:
    module_path = Path(collectors.__file__)
    digest = hashlib.sha256(module_path.read_bytes()).hexdigest()
    assert MARKET_DATA_RUNTIME_SOURCE_SHA256_V1["orthogonal_collectors.py"] == digest
    assert "orthogonal_evidence.py" in MARKET_DATA_RUNTIME_SOURCE_SHA256_V1


def test_same_session_rerun_with_later_clock_reuses_identical_artifacts(
    tmp_path: Path,
) -> None:
    store = tmp_path / "store"
    responses = _happy_responses()
    sources = [CollectionSource.NSE_INDIA_VIX, CollectionSource.USD_INR_REFERENCE]
    first = collectors.collect_daily_orthogonal_bundle(
        store,
        session=_SESSION,
        fetch=_FakeFetch(responses),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
        sources=sources,
    )
    later = _OBSERVED + timedelta(minutes=1)
    second = collectors.collect_daily_orthogonal_bundle(
        store,
        session=_SESSION,
        fetch=_FakeFetch(responses),
        clock=lambda: later,
        sleep=lambda _seconds: None,
        sources=sources,
    )
    assert first.coverage_document["all_collected"] is True
    assert second.coverage_document["all_collected"] is True
    assert first.coverage_manifest_path != second.coverage_manifest_path
    first_by_source = _results_by_source(first)
    second_by_source = _results_by_source(second)
    for source in sources:
        assert second_by_source[source].receipt.status is CollectionStatus.COLLECTED
        assert (
            second_by_source[source].receipt.artifact_manifest_path
            == first_by_source[source].receipt.artifact_manifest_path
        )
        # Original manifest fetch timestamp must stay untouched.
        assert second_by_source[source].artifact is not None
        assert (
            second_by_source[source].artifact.manifest["fetched_at_ist"]
            == _OBSERVED.isoformat()
        )


def test_fii_dii_rejects_conflicting_envelope_and_row_vintages(tmp_path: Path) -> None:
    conflicting = {
        _BASE_URLS[CollectionSource.NSE_FII_DII_FLOWS]: (
            200,
            "application/json",
            json.dumps(
                {
                    "vintage": "PROVISIONAL",
                    "data": [
                        {
                            "date": _SESSION.isoformat(),
                            "category": "FII",
                            "buyValue": "100.0",
                            "sellValue": "90.0",
                            "netValue": "10.0",
                            "vintage": "FINAL",
                        }
                    ],
                }
            ).encode("utf-8"),
        )
    }
    bundle = collectors.collect_daily_orthogonal_bundle(
        tmp_path / "conflict",
        session=_SESSION,
        fetch=_FakeFetch(conflicting),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
        sources=[CollectionSource.NSE_FII_DII_FLOWS],
        dry_run=True,
    )
    result = bundle.results[0]
    assert result.receipt.status is CollectionStatus.MALFORMED
    assert result.receipt.error_code == "CONFLICTING_VINTAGE"


@pytest.mark.parametrize(
    "aliases",
    [
        {"vintage_type": "FINAL", "vintage": "PROVISIONAL"},
        {"vintage": "PROVISIONAL", "vintage_type": "FINAL"},
        {"flow_vintage": "FINAL", "vintage_type": "PROVISIONAL"},
        {"vintage_type": "PROVISIONAL", "flow_vintage": "FINAL"},
        {"data_type": "FINAL", "report_type": "PROVISIONAL"},
        {"report_type": "PROVISIONAL", "data_type": "FINAL"},
        {"provisional": True, "is_provisional": False},
        {"is_provisional": False, "provisional": True},
        {"vintage_type": "FINAL", "provisional": True},
        {"provisional": False, "vintage": "PROVISIONAL"},
    ],
)
def test_fii_dii_rejects_conflicting_row_vintage_aliases(
    aliases: dict[str, object],
) -> None:
    row = {
        "date": _SESSION.isoformat(),
        "category": "FII",
        "buyValue": "10.00",
        "sellValue": "8.00",
        "netValue": "2.00",
        **aliases,
    }
    result = _collect_json(CollectionSource.NSE_FII_DII_FLOWS, {"data": [row]})
    assert result.receipt.status is CollectionStatus.MALFORMED
    assert result.receipt.error_code == "CONFLICTING_VINTAGE"
    assert result.receipt.missing_reason == "MALFORMED:CONFLICTING_VINTAGE"
    assert result.receipt.row_count == 0
    assert result.records == ()
    assert result.artifact is None


@pytest.mark.parametrize(
    "metadata",
    [
        {"vintage_type": "FINAL", "vintage": "PROVISIONAL"},
        {"vintage": "PROVISIONAL", "vintage_type": "FINAL"},
        {"data_type": "FINAL", "report_type": "PROVISIONAL"},
        {"report_type": "PROVISIONAL", "data_type": "FINAL"},
    ],
)
def test_fii_dii_rejects_conflicting_envelope_vintage_aliases(
    metadata: dict[str, object],
) -> None:
    payload = {
        **metadata,
        "data": [
            {
                "date": _SESSION.isoformat(),
                "category": "DII",
                "buyValue": "5.00",
                "sellValue": "5.00",
                "netValue": "0.00",
            }
        ],
    }
    result = _collect_json(CollectionSource.NSE_FII_DII_FLOWS, payload)
    assert result.receipt.status is CollectionStatus.MALFORMED
    assert result.receipt.error_code == "CONFLICTING_VINTAGE"
    assert result.receipt.missing_reason == "MALFORMED:CONFLICTING_VINTAGE"
    assert result.receipt.row_count == 0
    assert result.records == ()


@pytest.mark.parametrize(
    ("aliases", "expected"),
    [
        (
            {
                "vintage_type": " final ",
                "vintage": "FINAL",
                "flow_vintage": "Final",
                "data_type": "final",
                "report_type": "FINAL",
                "provisional": False,
                "is_provisional": False,
            },
            VintageType.FINAL,
        ),
        (
            {
                "vintage": "provisional",
                "vintage_type": "PROVISIONAL",
                "provisional": True,
            },
            VintageType.PROVISIONAL,
        ),
        (
            {
                "vintage_type": "UNKNOWN",
                "vintage": "unspecified",
                "data_type": "Unknown",
            },
            VintageType.UNKNOWN,
        ),
        (
            {"vintage_type": None, "vintage": "FINAL", "provisional": None},
            VintageType.FINAL,
        ),
        (
            {"vintage_type": "", "vintage": "PROVISIONAL"},
            VintageType.PROVISIONAL,
        ),
        (
            {"vintage_type": None, "vintage": " ", "provisional": None},
            VintageType.UNKNOWN,
        ),
    ],
)
def test_fii_dii_accepts_equivalent_or_fallback_vintage_aliases(
    aliases: dict[str, object], expected: VintageType
) -> None:
    row = {
        "date": _SESSION.isoformat(),
        "category": "FII",
        "buyValue": "10.00",
        "sellValue": "8.00",
        "netValue": "2.00",
        **aliases,
    }
    result = _collect_json(CollectionSource.NSE_FII_DII_FLOWS, {"data": [row]})
    assert result.receipt.status is CollectionStatus.COLLECTED
    assert result.receipt.vintage_type is expected
    assert len(result.records) == 1
    record = result.records[0]
    assert isinstance(record, FiiDiiFlowVintage)
    assert record.vintage_type is expected


@pytest.mark.parametrize(
    "aliases",
    [
        {"bm_symbol": "TCS", "symbol": "INFY"},
        {"symbol": "INFY", "bm_symbol": "TCS"},
        {"bm_symbol": "TCS", "tradingsymbol": "INFY"},
        {"tradingsymbol": "INFY", "symbol": "TCS"},
    ],
)
def test_board_meetings_reject_conflicting_symbol_aliases(
    aliases: dict[str, object],
) -> None:
    row = {
        "bm_date": "30-Dec-2026",
        "bm_purpose": "Financial Results",
        **aliases,
    }
    result = _collect_json(CollectionSource.NSE_BOARD_MEETINGS, {"data": [row]})
    assert result.receipt.status is CollectionStatus.MALFORMED
    assert result.receipt.error_code == "CONFLICTING_BOARD_MEETING_SYMBOL"
    assert result.receipt.missing_reason == "MALFORMED:CONFLICTING_BOARD_MEETING_SYMBOL"
    assert result.receipt.row_count == 0
    assert result.records == ()


@pytest.mark.parametrize(
    "aliases",
    [
        {"bm_symbol": " TCS ", "symbol": "TCS", "tradingsymbol": "TCS"},
        {"bm_symbol": None, "symbol": "TCS"},
        {"bm_symbol": "", "symbol": "TCS"},
        {"symbol": "TCS", "bm_symbol": " "},
    ],
)
def test_board_meetings_accept_equivalent_or_fallback_symbol_aliases(
    aliases: dict[str, object],
) -> None:
    row = {
        "bm_date": "30-Dec-2026",
        "bm_purpose": "Financial Results",
        **aliases,
    }
    result = _collect_json(CollectionSource.NSE_BOARD_MEETINGS, {"data": [row]})
    assert result.receipt.status is CollectionStatus.COLLECTED
    assert len(result.records) == 1
    record = result.records[0]
    assert isinstance(record, BoardMeetingRecord)
    assert record.symbol == "TCS"


@pytest.mark.parametrize(
    "aliases",
    [
        {"bm_date": "30-Dec-2026", "meeting_date": "31-Dec-2026"},
        {"meeting_date": "31-Dec-2026", "bm_date": "30-Dec-2026"},
        {"bm_date": "30-Dec-2026", "board_meeting_date": "31-Dec-2026"},
        {"board_meeting_date": "31-Dec-2026", "meeting_date": "30-12-2026"},
    ],
)
def test_board_meetings_reject_conflicting_meeting_date_aliases(
    aliases: dict[str, object],
) -> None:
    row = {
        "bm_symbol": "TCS",
        "bm_purpose": "Financial Results",
        **aliases,
    }
    result = _collect_json(CollectionSource.NSE_BOARD_MEETINGS, {"data": [row]})
    assert result.receipt.status is CollectionStatus.MALFORMED
    assert result.receipt.error_code == "CONFLICTING_BOARD_MEETING_DATE"
    assert result.receipt.missing_reason == "MALFORMED:CONFLICTING_BOARD_MEETING_DATE"
    assert result.receipt.row_count == 0
    assert result.records == ()


@pytest.mark.parametrize(
    "aliases",
    [
        {
            "bm_date": "30-Dec-2026",
            "meeting_date": "2026-12-30",
            "board_meeting_date": "30-12-2026",
        },
        {"bm_date": None, "meeting_date": "2026-12-30"},
        {"bm_date": "", "meeting_date": "30-Dec-2026"},
    ],
)
def test_board_meetings_accept_equivalent_or_fallback_meeting_date_aliases(
    aliases: dict[str, object],
) -> None:
    row = {
        "bm_symbol": "TCS",
        "bm_purpose": "Financial Results",
        **aliases,
    }
    result = _collect_json(CollectionSource.NSE_BOARD_MEETINGS, {"data": [row]})
    assert result.receipt.status is CollectionStatus.COLLECTED
    assert len(result.records) == 1
    record = result.records[0]
    assert isinstance(record, BoardMeetingRecord)
    assert record.meeting_date == date(2026, 12, 30)


def test_board_meeting_lower_priority_date_alias_is_validated() -> None:
    row = {
        "bm_symbol": "TCS",
        "bm_purpose": "Financial Results",
        "bm_date": "30-Dec-2026",
        "meeting_date": "not-a-date",
    }
    result = _collect_json(CollectionSource.NSE_BOARD_MEETINGS, {"data": [row]})
    assert result.receipt.status is CollectionStatus.MALFORMED
    assert result.receipt.error_code == "MALFORMED_DATE"
    assert result.records == ()


@pytest.mark.parametrize(
    ("source", "row"),
    [
        (
            CollectionSource.NSE_ANNOUNCEMENTS,
            {
                "symbol": "TCS",
                "subject": "Board Meeting",
                "broadcast_at": "2026-12-28 16:00:00",
                "broadcastDate": "2026-12-28 17:00:00",
            },
        ),
        (
            CollectionSource.NSE_ANNOUNCEMENTS,
            {
                "broadcastDate": "2026-12-28 17:00:00",
                "broadcast_at": "2026-12-28 16:00:00",
                "symbol": "TCS",
                "subject": "Board Meeting",
            },
        ),
        (
            CollectionSource.NSE_ANNOUNCEMENTS,
            {
                "symbol": "TCS",
                "subject": "Board Meeting",
                "broadcast_at_ist": "2026-12-28T16:00:00+05:30",
                "broadcast_date": "2026-12-28 17:00:00",
            },
        ),
        (
            CollectionSource.NSE_BOARD_MEETINGS,
            {
                "bm_symbol": "TCS",
                "bm_date": "30-Dec-2026",
                "bm_purpose": "Financial Results",
                "broadcast_at": "2026-12-28 16:00:00",
                "an_dt": "28-Dec-2026 17:00:00",
            },
        ),
        (
            CollectionSource.NSE_BOARD_MEETINGS,
            {
                "an_dt": "28-Dec-2026 17:00:00",
                "broadcast_at": "2026-12-28 16:00:00",
                "bm_symbol": "TCS",
                "bm_date": "30-Dec-2026",
                "bm_purpose": "Financial Results",
            },
        ),
        (
            CollectionSource.NSE_BOARD_MEETINGS,
            {
                "bm_symbol": "TCS",
                "bm_date": "30-Dec-2026",
                "bm_purpose": "Financial Results",
                "broadcastDate": "2026-12-28 16:00:00",
                "broadcast_at_ist": "2026-12-28T17:00:00+05:30",
            },
        ),
    ],
)
def test_shared_broadcast_rejects_conflicting_publication_aliases(
    source: CollectionSource, row: dict[str, object]
) -> None:
    result = _collect_json(source, {"data": [row]})
    assert result.receipt.status is CollectionStatus.MALFORMED
    assert result.receipt.error_code == "CONFLICTING_BROADCAST_TIMESTAMP"
    assert result.receipt.missing_reason == "MALFORMED:CONFLICTING_BROADCAST_TIMESTAMP"
    assert result.receipt.row_count == 0
    assert result.records == ()


@pytest.mark.parametrize(
    ("source", "row"),
    [
        (
            CollectionSource.NSE_ANNOUNCEMENTS,
            {
                "symbol": "TCS",
                "subject": "Board Meeting",
                "broadcast_at_ist": "2026-12-28T16:00:00+05:30",
                "broadcastDate": "28-Dec-2026 16:00:00",
                "an_dt": "2026-12-28T10:30:00Z",
            },
        ),
        (
            CollectionSource.NSE_BOARD_MEETINGS,
            {
                "an_dt": "2026-12-28T10:30:00Z",
                "broadcastDate": "28-Dec-2026 16:00:00",
                "bm_symbol": "TCS",
                "bm_date": "30-Dec-2026",
                "bm_purpose": "Financial Results",
            },
        ),
        (
            CollectionSource.NSE_ANNOUNCEMENTS,
            {
                "symbol": "TCS",
                "subject": "Board Meeting",
                "broadcast_at": None,
                "an_dt": "28-Dec-2026 16:00:00",
            },
        ),
        (
            CollectionSource.NSE_BOARD_MEETINGS,
            {
                "bm_symbol": "TCS",
                "bm_date": "30-Dec-2026",
                "bm_purpose": "Financial Results",
                "broadcast_at": "",
                "broadcastDate": "2026-12-28 16:00:00",
            },
        ),
        (
            CollectionSource.NSE_BOARD_MEETINGS,
            {
                "broadcastDate": "2026-12-28 16:00:00",
                "broadcast_at": None,
                "bm_symbol": "TCS",
                "bm_date": "30-Dec-2026",
                "bm_purpose": "Financial Results",
            },
        ),
    ],
)
def test_shared_broadcast_accepts_equivalent_or_fallback_aliases(
    source: CollectionSource, row: dict[str, object]
) -> None:
    result = _collect_json(source, {"data": [row]})
    assert result.receipt.status is CollectionStatus.COLLECTED
    assert len(result.records) == 1
    record = result.records[0]
    assert record.broadcast_at_ist == datetime(2026, 12, 28, 16, 0, tzinfo=IST)
    assert "MISSING_BROADCAST_TIMESTAMP" not in result.receipt.flags


@pytest.mark.parametrize(
    "source",
    [CollectionSource.NSE_ANNOUNCEMENTS, CollectionSource.NSE_BOARD_MEETINGS],
)
@pytest.mark.parametrize("reverse_keys", [False, True])
@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("2026-12-27", "2026-12-28 00:15:00"),
        ("2026-12-27", "2026-12-28"),
        ("2026-12-27", "2026-12-27T20:00:00Z"),
        ("2026-12-27 23:59:59", "2026-12-27T18:30:00Z"),
    ],
)
def test_shared_broadcast_rejects_conflicting_publication_calendar_days(
    source: CollectionSource,
    reverse_keys: bool,
    first: str,
    second: str,
) -> None:
    aliases: list[tuple[str, object]] = [
        ("broadcastDate", first),
        ("an_dt", second),
    ]
    if reverse_keys:
        aliases.reverse()
    row = _broadcast_row(source, aliases)
    result = _collect_json(source, {"data": [row]})
    assert result.receipt.status is CollectionStatus.MALFORMED
    assert result.receipt.error_code == "CONFLICTING_BROADCAST_TIMESTAMP"
    assert result.receipt.missing_reason == "MALFORMED:CONFLICTING_BROADCAST_TIMESTAMP"
    assert result.receipt.row_count == 0
    assert result.records == ()


@pytest.mark.parametrize(
    "source",
    [CollectionSource.NSE_ANNOUNCEMENTS, CollectionSource.NSE_BOARD_MEETINGS],
)
@pytest.mark.parametrize("reverse_keys", [False, True])
@pytest.mark.parametrize(
    ("date_only", "precise", "expected"),
    [
        (
            "2026-12-28",
            "2026-12-28 16:00:00",
            datetime(2026, 12, 28, 16, 0, tzinfo=IST),
        ),
        (
            "2026-12-28",
            "2026-12-27T20:00:00Z",
            datetime(2026, 12, 28, 1, 30, tzinfo=IST),
        ),
        (
            "2026-12-28",
            "2026-12-27T18:30:00Z",
            datetime(2026, 12, 28, 0, 0, tzinfo=IST),
        ),
    ],
)
def test_shared_broadcast_uses_precise_time_for_same_day_date_only_alias(
    source: CollectionSource,
    reverse_keys: bool,
    date_only: str,
    precise: str,
    expected: datetime,
) -> None:
    aliases: list[tuple[str, object]] = [
        ("broadcastDate", date_only),
        ("an_dt", precise),
    ]
    if reverse_keys:
        aliases.reverse()
    row = _broadcast_row(source, aliases)
    result = _collect_json(source, {"data": [row]})
    assert result.receipt.status is CollectionStatus.COLLECTED
    assert len(result.records) == 1
    assert result.records[0].broadcast_at_ist == expected
    assert "MISSING_BROADCAST_TIMESTAMP" not in result.receipt.flags


def test_shared_broadcast_does_not_conflate_publication_and_sort_times() -> None:
    board = {
        "bm_symbol": "TCS",
        "bm_date": "30-Dec-2026",
        "bm_purpose": "Financial Results",
        "an_dt": "28-Dec-2026 16:00:00",
        "sort_date": "2026-12-27 09:00:00",
    }
    result = _collect_json(CollectionSource.NSE_BOARD_MEETINGS, {"data": [board]})
    assert result.receipt.status is CollectionStatus.COLLECTED
    record = result.records[0]
    assert isinstance(record, BoardMeetingRecord)
    assert record.broadcast_at_ist == datetime(2026, 12, 28, 16, 0, tzinfo=IST)

    announcement = {
        "symbol": "TCS",
        "subject": "Board Meeting",
        "broadcastDate": "2026-12-28 16:00:00",
        "sort_date": "2026-12-20 09:00:00",
    }
    result = _collect_json(CollectionSource.NSE_ANNOUNCEMENTS, {"data": [announcement]})
    assert result.receipt.status is CollectionStatus.COLLECTED
    record = result.records[0]
    assert isinstance(record, CorporateAnnouncement)
    assert record.broadcast_at_ist == datetime(2026, 12, 28, 16, 0, tzinfo=IST)


def test_board_meeting_does_not_conflate_purpose_and_description() -> None:
    row = {
        "bm_symbol": "TCS",
        "bm_date": "30-Dec-2026",
        "bm_purpose": "Financial Results",
        "bm_desc": "Separate explanatory description",
    }
    result = _collect_json(CollectionSource.NSE_BOARD_MEETINGS, {"data": [row]})
    assert result.receipt.status is CollectionStatus.COLLECTED
    record = result.records[0]
    assert isinstance(record, BoardMeetingRecord)
    assert record.purpose == "Financial Results"


@pytest.mark.parametrize(
    "source",
    [CollectionSource.NSE_ANNOUNCEMENTS, CollectionSource.NSE_BOARD_MEETINGS],
)
@pytest.mark.parametrize("sort_first", [False, True])
@pytest.mark.parametrize(
    "publication_aliases",
    [
        [],
        [("broadcast_at", None)],
        [("broadcast_at", "")],
        [("broadcast_at", " ")],
        [("broadcastDate", "2026-12-28")],
        [("broadcastDate", "2026-12-28"), ("an_dt", "28-Dec-2026")],
    ],
)
def test_publication_missing_or_sort_only_preserves_missing_treatment(
    source: CollectionSource,
    sort_first: bool,
    publication_aliases: list[tuple[str, object]],
) -> None:
    sort_alias: tuple[str, object] = ("sort_date", "2026-12-28 16:00:00")
    aliases = (
        [sort_alias, *publication_aliases]
        if sort_first
        else [*publication_aliases, sort_alias]
    )
    row = _broadcast_row(source, aliases)
    result = _collect_json(source, {"data": [row]})
    assert result.receipt.status is CollectionStatus.COLLECTED
    assert "MISSING_BROADCAST_TIMESTAMP" in result.receipt.flags
    assert result.receipt.first_usable_at_ist == _OBSERVED
    assert len(result.records) == 1
    record = result.records[0]
    assert record.broadcast_at_ist is None
    if source is CollectionSource.NSE_ANNOUNCEMENTS:
        assert isinstance(record, CorporateAnnouncementUnavailable)
        assert record.status is EvidenceStatus.UNAVAILABLE
        assert record.missing_reason == "broadcast_at_ist_missing"
    else:
        assert isinstance(record, BoardMeetingRecord)


@pytest.mark.parametrize(
    "symbols",
    [
        {"symbol": "TCS", "tradingsymbol": "INFY"},
        {"tradingsymbol": "INFY", "symbol": "TCS"},
    ],
)
def test_announcements_reject_conflicting_symbol_aliases(
    symbols: dict[str, object],
) -> None:
    row = {
        "subject": "Board Meeting",
        **symbols,
    }
    result = _collect_json(CollectionSource.NSE_ANNOUNCEMENTS, {"data": [row]})
    assert result.receipt.status is CollectionStatus.MALFORMED
    assert result.receipt.error_code == "CONFLICTING_SYMBOL"
    assert result.receipt.missing_reason == "MALFORMED:CONFLICTING_SYMBOL"
    assert result.records == ()


def test_conflicting_alias_sources_fail_closed_without_losing_bundle_siblings(
    tmp_path: Path,
) -> None:
    responses = _happy_responses()
    responses[_BASE_URLS[CollectionSource.NSE_BOARD_MEETINGS]] = (
        200,
        "application/json",
        json.dumps(
            {
                "data": [
                    {
                        "bm_symbol": "TCS",
                        "bm_date": "30-Dec-2026",
                        "bm_purpose": "Financial Results",
                    },
                    {
                        "bm_symbol": "TCS",
                        "symbol": "INFY",
                        "bm_date": "31-Dec-2026",
                        "bm_purpose": "Financial Results",
                    },
                ]
            }
        ).encode(),
    )
    responses[_BASE_URLS[CollectionSource.NSE_FII_DII_FLOWS]] = (
        200,
        "application/json",
        json.dumps(
            {
                "data": [
                    {
                        "date": _SESSION.isoformat(),
                        "category": "DII",
                        "buyValue": "5.00",
                        "sellValue": "5.00",
                        "netValue": "0.00",
                        "vintage_type": "FINAL",
                    },
                    {
                        "date": _SESSION.isoformat(),
                        "category": "FII",
                        "buyValue": "10.00",
                        "sellValue": "8.00",
                        "netValue": "2.00",
                        "vintage_type": "FINAL",
                        "vintage": "PROVISIONAL",
                    },
                ]
            }
        ).encode(),
    )
    store = tmp_path / "bundle-isolation"
    bundle = collectors.collect_daily_orthogonal_bundle(
        store,
        session=_SESSION,
        fetch=_FakeFetch(responses),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
        decision_cutoff_ist=_OBSERVED + timedelta(seconds=1),
        sources=[
            CollectionSource.NSE_BOARD_MEETINGS,
            CollectionSource.NSE_ANNOUNCEMENTS,
            CollectionSource.NSE_FII_DII_FLOWS,
            CollectionSource.NSE_INDIA_VIX,
        ],
    )
    by_source = _results_by_source(bundle)
    for source, error_code in (
        (CollectionSource.NSE_BOARD_MEETINGS, "CONFLICTING_BOARD_MEETING_SYMBOL"),
        (CollectionSource.NSE_FII_DII_FLOWS, "CONFLICTING_VINTAGE"),
    ):
        result = by_source[source]
        assert result.receipt.status is CollectionStatus.MALFORMED
        assert result.receipt.error_code == error_code
        assert result.receipt.missing_reason == f"MALFORMED:{error_code}"
        assert result.receipt.row_count == 0
        assert result.records == ()
        assert result.artifact is None
        assert result.receipt.artifact_manifest_path is None
        assert result.receipt.first_usable_at_ist is None
        assert collectors.is_usable_for_decision(result.receipt) is False
    for source in (
        CollectionSource.NSE_ANNOUNCEMENTS,
        CollectionSource.NSE_INDIA_VIX,
    ):
        result = by_source[source]
        assert result.receipt.status is CollectionStatus.COLLECTED
        assert result.records
        assert result.artifact is not None
        assert result.receipt.first_usable_at_ist == _OBSERVED
        assert collectors.is_usable_for_decision(result.receipt) is True
        assert result.artifact.raw_path.is_file()
        assert result.artifact.manifest_path.is_file()
    assert not (
        store / "manifests" / CollectionSource.NSE_BOARD_MEETINGS.value
    ).exists()
    assert not (store / "manifests" / CollectionSource.NSE_FII_DII_FLOWS.value).exists()
    assert bundle.coverage_document["status_counts"] == {
        "COLLECTED": 2,
        "UNAVAILABLE": 0,
        "BLOCKED_UPSTREAM": 0,
        "MALFORMED": 2,
    }
    assert bundle.coverage_document["malformed_sources"] == [
        CollectionSource.NSE_BOARD_MEETINGS.value,
        CollectionSource.NSE_FII_DII_FLOWS.value,
    ]


@pytest.mark.parametrize(
    "source",
    [CollectionSource.NSE_ANNOUNCEMENTS, CollectionSource.NSE_BOARD_MEETINGS],
)
def test_broadcast_conflict_fails_closed_without_losing_bundle_sibling(
    tmp_path: Path, source: CollectionSource
) -> None:
    responses = _happy_responses()
    bad_row = _broadcast_row(
        source,
        [
            ("broadcastDate", "2026-12-28"),
            ("an_dt", "2026-12-29 00:15:00"),
        ],
    )
    responses[_BASE_URLS[source]] = (
        200,
        "application/json",
        json.dumps({"data": [bad_row]}).encode(),
    )
    store = tmp_path / f"broadcast-conflict-{source.value}"
    bundle = collectors.collect_daily_orthogonal_bundle(
        store,
        session=_SESSION,
        fetch=_FakeFetch(responses),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
        decision_cutoff_ist=_OBSERVED + timedelta(seconds=1),
        sources=[source, CollectionSource.NSE_INDIA_VIX],
    )
    by_source = _results_by_source(bundle)
    bad = by_source[source]
    assert bad.receipt.status is CollectionStatus.MALFORMED
    assert bad.receipt.error_code == "CONFLICTING_BROADCAST_TIMESTAMP"
    assert bad.receipt.missing_reason == "MALFORMED:CONFLICTING_BROADCAST_TIMESTAMP"
    assert bad.receipt.row_count == 0
    assert bad.records == ()
    assert bad.artifact is None
    assert bad.receipt.artifact_manifest_path is None
    assert bad.receipt.first_usable_at_ist is None
    assert collectors.is_usable_for_decision(bad.receipt) is False
    sibling = by_source[CollectionSource.NSE_INDIA_VIX]
    assert sibling.receipt.status is CollectionStatus.COLLECTED
    assert sibling.records
    assert sibling.artifact is not None
    assert sibling.receipt.first_usable_at_ist == _OBSERVED
    assert collectors.is_usable_for_decision(sibling.receipt) is True
    assert sibling.artifact.raw_path.is_file()
    assert sibling.artifact.manifest_path.is_file()
    assert not (store / "manifests" / source.value).exists()
    assert bundle.coverage_document["status_counts"] == {
        "COLLECTED": 1,
        "UNAVAILABLE": 0,
        "BLOCKED_UPSTREAM": 0,
        "MALFORMED": 1,
    }
    assert bundle.coverage_document["malformed_sources"] == [source.value]


def test_observation_time_is_sampled_after_fetch_returns(tmp_path: Path) -> None:
    start = _OBSERVED
    during_fetch = _OBSERVED + timedelta(seconds=1)
    after_fetch = _OBSERVED + timedelta(seconds=2)
    clock_values = iter([start, after_fetch])

    def _advancing_clock() -> datetime:
        return next(clock_values)

    payload = {
        "data": [
            {
                "symbol": "EXAMPLE",
                "subject": "Board meeting outcome",
                "broadcastDateTime": during_fetch.isoformat(),
            }
        ]
    }
    responses = {
        _BASE_URLS[CollectionSource.NSE_ANNOUNCEMENTS]: (
            200,
            "application/json",
            json.dumps(payload).encode("utf-8"),
        )
    }

    bundle = collectors.collect_daily_orthogonal_bundle(
        tmp_path / "after-fetch",
        session=_SESSION,
        fetch=_FakeFetch(responses),
        clock=_advancing_clock,
        sleep=lambda _seconds: None,
        sources=[CollectionSource.NSE_ANNOUNCEMENTS],
        dry_run=True,
    )
    result = bundle.results[0]
    assert result.receipt.status is CollectionStatus.COLLECTED
    assert result.receipt.observed_at_ist == after_fetch
    assert result.receipt.row_count == 1


def test_changed_same_session_snapshot_is_preserved_under_distinct_slot(
    tmp_path: Path,
) -> None:
    store = tmp_path / "store"
    url = _BASE_URLS[CollectionSource.NSE_ANNOUNCEMENTS]
    first_payload = {
        "data": [
            {
                "symbol": "FIRST",
                "subject": "Initial notice",
                "broadcastDateTime": _OBSERVED.isoformat(),
            }
        ]
    }
    second_payload = {
        "data": [
            *first_payload["data"],
            {
                "symbol": "SECOND",
                "subject": "Later update",
                "broadcastDateTime": (_OBSERVED + timedelta(seconds=30)).isoformat(),
            },
        ]
    }
    first = collectors.collect_daily_orthogonal_bundle(
        store,
        session=_SESSION,
        fetch=_FakeFetch(
            {url: (200, "application/json", json.dumps(first_payload).encode("utf-8"))}
        ),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
        sources=[CollectionSource.NSE_ANNOUNCEMENTS],
    )
    later = _OBSERVED + timedelta(minutes=1)
    second = collectors.collect_daily_orthogonal_bundle(
        store,
        session=_SESSION,
        fetch=_FakeFetch(
            {url: (200, "application/json", json.dumps(second_payload).encode("utf-8"))}
        ),
        clock=lambda: later,
        sleep=lambda _seconds: None,
        sources=[CollectionSource.NSE_ANNOUNCEMENTS],
    )
    r1 = first.results[0]
    r2 = second.results[0]
    assert r1.receipt.status is CollectionStatus.COLLECTED
    assert r2.receipt.status is CollectionStatus.COLLECTED
    assert r2.receipt.row_count == 2
    assert r1.receipt.artifact_manifest_path != r2.receipt.artifact_manifest_path
    assert r1.artifact is not None and r2.artifact is not None
    assert r1.artifact.manifest_path.exists()
    assert r2.artifact.manifest_path.exists()
    # Replaying the second changed snapshot deduplicates cleanly.
    third = collectors.collect_daily_orthogonal_bundle(
        store,
        session=_SESSION,
        fetch=_FakeFetch(
            {url: (200, "application/json", json.dumps(second_payload).encode("utf-8"))}
        ),
        clock=lambda: later + timedelta(minutes=1),
        sleep=lambda _seconds: None,
        sources=[CollectionSource.NSE_ANNOUNCEMENTS],
    )
    assert (
        third.results[0].receipt.artifact_manifest_path
        == r2.receipt.artifact_manifest_path
    )


def test_date_only_broadcast_value_is_treated_as_missing_timestamp(
    tmp_path: Path,
) -> None:
    payload = {
        "data": [
            {
                "symbol": "EXAMPLE",
                "subject": "Date only disclosure",
                "broadcastDate": _SESSION.isoformat(),
            }
        ]
    }
    bundle = collectors.collect_daily_orthogonal_bundle(
        tmp_path / "date-only",
        session=_SESSION,
        fetch=_FakeFetch(
            {
                _BASE_URLS[CollectionSource.NSE_ANNOUNCEMENTS]: (
                    200,
                    "application/json",
                    json.dumps(payload).encode("utf-8"),
                )
            }
        ),
        clock=lambda: _OBSERVED,
        sleep=lambda _seconds: None,
        sources=[CollectionSource.NSE_ANNOUNCEMENTS],
        dry_run=True,
    )
    result = bundle.results[0]
    assert result.receipt.status is CollectionStatus.COLLECTED
    assert len(result.records) == 1
    assert isinstance(result.records[0], CorporateAnnouncementUnavailable)
    assert "MISSING_BROADCAST_TIMESTAMP" in result.receipt.flags


_STANDALONE_COLLECTORS = {
    CollectionSource.NSE_SEC_BHAVDATA_FULL: (
        collectors.collect_nse_sec_bhavdata_delivery
    ),
    CollectionSource.NSE_MTO_DELIVERY: collectors.collect_nse_mto_delivery,
    CollectionSource.NSE_ANNOUNCEMENTS: collectors.collect_nse_announcements,
    CollectionSource.NSE_BOARD_MEETINGS: collectors.collect_nse_board_meetings,
    CollectionSource.NSE_INDIA_VIX: collectors.collect_india_vix,
    CollectionSource.USD_INR_REFERENCE: collectors.collect_usd_inr_reference,
    CollectionSource.BRENT_CRUDE: collectors.collect_brent_crude,
    CollectionSource.NSE_FII_DII_FLOWS: collectors.collect_fii_dii_flows,
}


def _iter_clock(values: list[datetime]) -> Callable[[], datetime]:
    iterator = iter(values)

    def _clock() -> datetime:
        return next(iterator)

    return _clock


def test_standalone_default_clock_observed_at_is_sampled_after_fetch_returns() -> None:
    fetch_completed_at: datetime | None = None

    def _fetch(
        url: str, *, timeout_seconds: float, max_bytes: int
    ) -> tuple[int, str, bytes]:
        nonlocal fetch_completed_at
        assert url.endswith(".csv")
        assert timeout_seconds > 0
        assert max_bytes > 0
        time.sleep(0.002)
        fetch_completed_at = datetime.now(IST)
        return (200, "text/csv", _sec_csv())

    result = collectors.collect_nse_sec_bhavdata_delivery(_SESSION, fetch=_fetch)
    receipt = result.receipt
    assert receipt.status is CollectionStatus.COLLECTED
    assert fetch_completed_at is not None
    assert receipt.request_started_at_ist < receipt.observed_at_ist
    assert receipt.observed_at_ist >= fetch_completed_at
    assert receipt.response_completed_at_ist == receipt.observed_at_ist
    assert receipt.first_usable_at_ist == receipt.response_completed_at_ist
    assert receipt.decision_cutoff_ist is None
    assert receipt.eligible_for_decision_cutoff is None


def test_in_flight_fetch_spanning_cutoff_is_ineligible_in_standalone_and_bundle(
    tmp_path: Path,
) -> None:
    start = _OBSERVED
    cutoff = _OBSERVED + timedelta(seconds=5)
    finish = _OBSERVED + timedelta(seconds=10)
    source = CollectionSource.NSE_SEC_BHAVDATA_FULL

    standalone = collectors.collect_nse_sec_bhavdata_delivery(
        _SESSION,
        fetch=_FakeFetch(_happy_responses()),
        clock=_iter_clock([start, finish]),
        decision_cutoff_ist=cutoff,
    )
    bundle = collectors.collect_daily_orthogonal_bundle(
        tmp_path / "cutoff-span",
        session=_SESSION,
        fetch=_FakeFetch(_happy_responses()),
        clock=_iter_clock([start, finish]),
        sleep=lambda _seconds: None,
        sources=[source],
        decision_cutoff_ist=cutoff,
        dry_run=True,
    )
    for receipt in (standalone.receipt, bundle.results[0].receipt):
        assert receipt.status is CollectionStatus.COLLECTED
        assert receipt.request_started_at_ist == start
        assert receipt.response_completed_at_ist == finish
        assert receipt.observed_at_ist == finish
        assert receipt.first_usable_at_ist == finish
        assert receipt.decision_cutoff_ist == cutoff
        assert (
            receipt.request_started_at_ist < cutoff < receipt.response_completed_at_ist
        )
        assert receipt.eligible_for_decision_cutoff is False

    early_finish = cutoff - timedelta(seconds=1)
    early = collectors.collect_nse_sec_bhavdata_delivery(
        _SESSION,
        fetch=_FakeFetch(_happy_responses()),
        clock=_iter_clock([start, early_finish]),
        decision_cutoff_ist=cutoff,
    )
    assert early.receipt.eligible_for_decision_cutoff is True
    assert early.receipt.request_started_at_ist == start
    assert early.receipt.response_completed_at_ist == early_finish


def test_bundle_and_standalone_share_timing_invariants_for_all_sources(
    tmp_path: Path,
) -> None:
    base = _OBSERVED
    paired_times = [
        (base + timedelta(seconds=2 * index), base + timedelta(seconds=2 * index + 1))
        for index in range(len(collectors.SOURCE_ORDER))
    ]
    cutoff = base + timedelta(seconds=5)
    bundle_timeline = [value for pair in paired_times for value in pair]
    bundle = collectors.collect_daily_orthogonal_bundle(
        tmp_path / "parity",
        session=_SESSION,
        fetch=_FakeFetch(_happy_responses()),
        clock=_iter_clock(bundle_timeline),
        sleep=lambda _seconds: None,
        decision_cutoff_ist=cutoff,
        dry_run=True,
    )
    by_source = _results_by_source(bundle)
    assert bundle.observed_at_ist == paired_times[-1][1]
    assert len(bundle.coverage_document["sources"]) == len(collectors.SOURCE_ORDER)

    for index, source in enumerate(collectors.SOURCE_ORDER):
        before, after = paired_times[index]
        standalone = _STANDALONE_COLLECTORS[source](
            _SESSION,
            fetch=_FakeFetch(_happy_responses()),
            clock=_iter_clock([before, after]),
            decision_cutoff_ist=cutoff,
        )
        bundle_receipt = by_source[source].receipt
        for receipt in (standalone.receipt, bundle_receipt):
            assert receipt.source is source
            assert receipt.status is CollectionStatus.COLLECTED
            assert receipt.request_started_at_ist == before
            assert receipt.response_completed_at_ist == after
            assert receipt.observed_at_ist == after
            assert receipt.first_usable_at_ist == after
            assert receipt.decision_cutoff_ist == cutoff
            assert receipt.eligible_for_decision_cutoff is (after <= cutoff)
            assert collectors.is_usable_for_decision(receipt) is (after <= cutoff)
        assert standalone.receipt == bundle_receipt

    first_document = bundle.coverage_document["sources"][0]
    assert first_document["request_started_at_ist"] == paired_times[0][0].isoformat()
    assert first_document["response_completed_at_ist"] == paired_times[0][1].isoformat()
    assert first_document["observed_at_ist"] == paired_times[0][1].isoformat()
    assert first_document["first_usable_at_ist"] == paired_times[0][1].isoformat()
    assert first_document["decision_cutoff_ist"] == cutoff.isoformat()
    assert first_document["eligible_for_decision_cutoff"] is True


def test_non_collected_receipt_has_explicit_null_first_usable_time() -> None:
    start = _OBSERVED
    finish = _OBSERVED + timedelta(seconds=1)
    source = CollectionSource.NSE_ANNOUNCEMENTS
    responses: dict[str, tuple[int, str, bytes] | Exception] = {
        _BASE_URLS[source]: (404, "text/plain", b"not found"),
    }
    result = collectors.collect_nse_announcements(
        _SESSION,
        fetch=_FakeFetch(responses),
        clock=_iter_clock([start, finish]),
        decision_cutoff_ist=_OBSERVED + timedelta(seconds=5),
    )
    receipt = result.receipt
    assert receipt.status is CollectionStatus.UNAVAILABLE
    assert receipt.request_started_at_ist == start
    assert receipt.response_completed_at_ist == finish
    assert receipt.observed_at_ist == finish
    assert receipt.first_usable_at_ist is None
    assert receipt.eligible_for_decision_cutoff is True


@pytest.mark.parametrize(
    ("source", "payload", "collector"),
    [
        (
            CollectionSource.NSE_ANNOUNCEMENTS,
            [
                {
                    "symbol": "INFY",
                    "isin": "INE009A01021",
                    "subject": "Board Meeting",
                    "attachment_url": "-",
                }
            ],
            collectors.collect_nse_announcements,
        ),
        (
            CollectionSource.NSE_BOARD_MEETINGS,
            [
                {
                    "symbol": "TCS",
                    "isin": "INE467B01029",
                    "meeting_date": "2026-12-30",
                    "purpose": "Financial Results",
                }
            ],
            collectors.collect_nse_board_meetings,
        ),
    ],
)
def test_missing_broadcast_at_stays_null_with_distinct_collector_timing(
    source: CollectionSource,
    payload: list[dict[str, str]],
    collector: Callable[..., collectors.SourceCollectionResult],
) -> None:
    start = _OBSERVED
    finish = _OBSERVED + timedelta(seconds=3)
    responses = {
        _BASE_URLS[source]: (
            200,
            "application/json",
            json.dumps(payload).encode("utf-8"),
        )
    }
    result = collector(
        _SESSION,
        fetch=_FakeFetch(responses),
        clock=_iter_clock([start, finish]),
    )
    receipt = result.receipt
    record = result.records[0]
    assert receipt.status is CollectionStatus.COLLECTED
    assert receipt.request_started_at_ist == start
    assert receipt.response_completed_at_ist == finish
    assert receipt.observed_at_ist == finish
    assert receipt.first_usable_at_ist == finish
    assert record.broadcast_at_ist is None
    assert record.first_observed_at_ist == finish
    assert record.first_observed_at_ist != receipt.request_started_at_ist
    assert "MISSING_BROADCAST_TIMESTAMP" in receipt.flags


def _malformed_responses() -> dict[str, tuple[int, str, bytes]]:
    return {
        _BASE_URLS[CollectionSource.NSE_SEC_BHAVDATA_FULL]: (
            200,
            "text/csv",
            b"bad",
        ),
        _BASE_URLS[CollectionSource.NSE_MTO_DELIVERY]: (
            200,
            "text/plain",
            b"not an MTO file",
        ),
        _BASE_URLS[CollectionSource.NSE_ANNOUNCEMENTS]: (
            200,
            "application/json",
            b"{not-json",
        ),
        _BASE_URLS[CollectionSource.NSE_BOARD_MEETINGS]: (
            200,
            "application/json",
            b"[",
        ),
        _BASE_URLS[CollectionSource.NSE_INDIA_VIX]: (
            200,
            "text/csv",
            b"wrong,header\n1,2\n",
        ),
        _BASE_URLS[CollectionSource.USD_INR_REFERENCE]: (
            200,
            "text/csv",
            b"wrong,header\n1,2\n",
        ),
        _BASE_URLS[CollectionSource.BRENT_CRUDE]: (
            200,
            "text/csv",
            b"wrong,header\n1,2\n",
        ),
        _BASE_URLS[CollectionSource.NSE_FII_DII_FLOWS]: (
            200,
            "application/json",
            b'{"data":"not-a-list"}',
        ),
    }


def _unavailable_responses() -> dict[str, tuple[int, str, bytes]]:
    return {
        _BASE_URLS[source]: (404, "text/plain", b"not found")
        for source in collectors.SOURCE_ORDER
    }


@pytest.mark.parametrize("source", list(collectors.SOURCE_ORDER))
def test_explicit_observed_at_cannot_backdate_fetched_evidence(
    source: CollectionSource,
) -> None:
    cutoff = _OBSERVED + timedelta(seconds=5)
    fetch = _FakeFetch(_happy_responses())
    with pytest.raises(ValueError, match="observed_at"):
        _STANDALONE_COLLECTORS[source](
            _SESSION,
            fetch=fetch,
            observed_at=cutoff - timedelta(seconds=1),
            decision_cutoff_ist=cutoff,
        )
    assert fetch.calls == []


@pytest.mark.parametrize("source", list(collectors.SOURCE_ORDER))
def test_observed_at_with_clock_is_rejected_cleanly(
    source: CollectionSource,
) -> None:
    cutoff = _OBSERVED + timedelta(seconds=5)
    fetch = _FakeFetch(_happy_responses())
    with pytest.raises(ValueError, match="observed_at cannot be combined with clock"):
        _STANDALONE_COLLECTORS[source](
            _SESSION,
            fetch=fetch,
            observed_at=cutoff - timedelta(seconds=1),
            clock=_iter_clock([_OBSERVED, cutoff]),
            decision_cutoff_ist=cutoff,
        )
    assert fetch.calls == []


@pytest.mark.parametrize("source", list(collectors.SOURCE_ORDER))
def test_exact_cutoff_boundary_across_all_standalone_collectors(
    source: CollectionSource,
) -> None:
    start = _OBSERVED
    cutoff = _OBSERVED + timedelta(seconds=5)
    on_time = _STANDALONE_COLLECTORS[source](
        _SESSION,
        fetch=_FakeFetch(_happy_responses()),
        clock=_iter_clock([start, cutoff]),
        decision_cutoff_ist=cutoff,
    )
    receipt = on_time.receipt
    assert receipt.status is CollectionStatus.COLLECTED
    assert receipt.request_started_at_ist == start
    assert receipt.response_completed_at_ist == cutoff
    assert receipt.first_usable_at_ist == cutoff
    assert receipt.eligible_for_decision_cutoff is True
    assert collectors.is_usable_for_decision(receipt) is True

    just_late = _STANDALONE_COLLECTORS[source](
        _SESSION,
        fetch=_FakeFetch(_happy_responses()),
        clock=_iter_clock([start, cutoff + timedelta(microseconds=1)]),
        decision_cutoff_ist=cutoff,
    )
    late_receipt = just_late.receipt
    assert late_receipt.status is CollectionStatus.COLLECTED
    assert late_receipt.response_completed_at_ist == cutoff + timedelta(microseconds=1)
    assert late_receipt.first_usable_at_ist == cutoff + timedelta(microseconds=1)
    assert late_receipt.eligible_for_decision_cutoff is False
    assert collectors.is_usable_for_decision(late_receipt) is False


@pytest.mark.parametrize("source", list(collectors.SOURCE_ORDER))
def test_reversed_clock_fails_closed_across_all_standalone_collectors(
    source: CollectionSource,
) -> None:
    with pytest.raises(ValueError, match="clock moved backwards"):
        _STANDALONE_COLLECTORS[source](
            _SESSION,
            fetch=_FakeFetch(_happy_responses()),
            clock=_iter_clock(
                [_OBSERVED + timedelta(seconds=2), _OBSERVED + timedelta(seconds=1)]
            ),
        )


def test_bundle_reversed_clock_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="clock moved backwards"):
        collectors.collect_daily_orthogonal_bundle(
            tmp_path / "reversed-clock",
            session=_SESSION,
            fetch=_FakeFetch(_happy_responses()),
            clock=_iter_clock(
                [_OBSERVED + timedelta(seconds=2), _OBSERVED + timedelta(seconds=1)]
            ),
            sleep=lambda _seconds: None,
            sources=[CollectionSource.NSE_INDIA_VIX],
            dry_run=True,
        )


@pytest.mark.parametrize("source", list(collectors.SOURCE_ORDER))
def test_non_collected_receipts_are_not_usable_for_decisions_even_when_on_time(
    source: CollectionSource,
) -> None:
    start = _OBSERVED
    finish = _OBSERVED + timedelta(seconds=1)
    cutoff = _OBSERVED + timedelta(seconds=5)
    unavail_receipt = _STANDALONE_COLLECTORS[source](
        _SESSION,
        fetch=_FakeFetch(_unavailable_responses()),
        clock=_iter_clock([start, finish]),
        decision_cutoff_ist=cutoff,
    ).receipt
    assert unavail_receipt.status is CollectionStatus.UNAVAILABLE
    assert unavail_receipt.first_usable_at_ist is None
    assert unavail_receipt.eligible_for_decision_cutoff is True
    assert collectors.is_usable_for_decision(unavail_receipt) is False

    malformed_receipt = _STANDALONE_COLLECTORS[source](
        _SESSION,
        fetch=_FakeFetch(_malformed_responses()),
        clock=_iter_clock([start, finish]),
        decision_cutoff_ist=cutoff,
    ).receipt
    assert malformed_receipt.status is CollectionStatus.MALFORMED
    assert malformed_receipt.first_usable_at_ist is None
    assert malformed_receipt.eligible_for_decision_cutoff is True
    assert collectors.is_usable_for_decision(malformed_receipt) is False
