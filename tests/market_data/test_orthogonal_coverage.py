from __future__ import annotations

import decimal
import hashlib
import json
import os
import stat
import subprocess
import sys
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from swing_trading_ai_assistant.market_data import orthogonal_collectors as collectors
from swing_trading_ai_assistant.market_data import orthogonal_coverage as coverage
from swing_trading_ai_assistant.market_data.orthogonal_collectors import (
    CollectionSource,
    CollectionStatus,
)
from swing_trading_ai_assistant.market_data.orthogonal_evidence import (
    IST,
    VintageType,
    write_orthogonal_artifact,
)
from swing_trading_ai_assistant.market_data.runtime_identity_manifest import (
    MARKET_DATA_RUNTIME_SOURCE_SHA256_V1,
)

_SESSION = date(2026, 12, 28)
_OBSERVED = datetime(2026, 12, 28, 18, 0, tzinfo=IST)
_AS_OF = datetime(2026, 12, 30, 12, 0, tzinfo=IST)
_FIXTURE_USERINFO = ":".join(("fixture-user", "fixture-key"))
_SIMPLE_USERINFO = ":".join(("user", "pass"))
_URLS = {
    source: collectors._source_url(source, _SESSION)
    for source in collectors.SOURCE_ORDER
}


def _sec_csv(session: date = _SESSION) -> bytes:
    token = session.strftime("%d-%b-%Y")
    header = (
        "SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, "
        "LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, "
        "NO_OF_TRADES, DELIV_QTY, DELIV_PER"
    )
    rows = [
        f"INFY,EQ,{token},100,101,102,99,101,100,100.5,1200,0.5,12,600,50.00",
        f"TCS,EQ,{token},200,201,202,199,201,200,200.5,2000,1.2,20,-,-",
    ]
    return ("\n".join([header, *rows]) + "\n").encode()


def _mto_dat(session: date = _SESSION) -> bytes:
    token_date = session.strftime("%d%m%Y")
    token_text = session.strftime("%d-%b-%Y").upper()
    return (
        b"Security Wise Delivery Position - Compulsory Rolling Settlement\n"
        + f"10,MTO,{token_date},3000,0000002\n".encode()
        + f"Trade Date <{token_text}>,Settlement Type \n".encode()
        + b"Record Type,Sr No,Name of Security,Quantity Traded,"
        b"Deliverable Quantity(gross across client level),"
        b"% of Deliverable Quantity to Traded Quantity\n"
        b"20,1,INFY,EQ,1000,400,40.00\n"
        b"20,2,TCS,EQ,2000,-,-\n"
    )


def _announcements_json(
    session: date = _SESSION, *, missing_broadcast: bool = False
) -> bytes:
    row: dict[str, object] = {
        "symbol": "INFY",
        "isin": "INE009A01021",
        "subject": "Board Meeting",
        "attachment_url": "https://nsearchives.nseindia.com/corporate/example.pdf",
    }
    if not missing_broadcast:
        row["broadcast_at_ist"] = (
            datetime.combine(session, datetime.min.time(), tzinfo=IST)
            + timedelta(hours=15, minutes=30)
        ).isoformat()
    return json.dumps([row]).encode()


def _board_meetings_json(session: date = _SESSION) -> bytes:
    return json.dumps(
        {
            "data": [
                {
                    "symbol": "TCS",
                    "isin": "INE467B01029",
                    "meeting_date": (session + timedelta(days=2)).isoformat(),
                    "purpose": "Financial Results",
                    "broadcast_at": f"{session.isoformat()} 16:00:00",
                    "attachment": "-",
                }
            ]
        }
    ).encode()


def _india_vix_csv(session: date = _SESSION) -> bytes:
    token = session.strftime("%d-%b-%Y")
    header = (
        "Index Name,Index Date,Open Index Value,High Index Value,Low Index Value,"
        "Closing Index Value,Points Change,Change(%),Volume,Turnover (Rs. Cr.),"
        "P/E,P/B,Div Yield"
    )
    row = f"India VIX,{token},13.10,13.45,12.90,13.25,0.15,1.15,0,0,0,0,0"
    return f"{header}\n{row}\n".encode()


def _usd_inr_csv(session: date = _SESSION, *, include_session: bool = True) -> bytes:
    row_date = session if include_session else session - timedelta(days=2)
    return f"observation_date,DEXINUS\n{row_date.isoformat()},84.2500\n".encode()


def _brent_csv(session: date = _SESSION, *, include_session: bool = True) -> bytes:
    row_date = session if include_session else session - timedelta(days=2)
    return f"observation_date,DCOILBRENTEU\n{row_date.isoformat()},72.80\n".encode()


def _fii_dii_json(
    session: date = _SESSION, *, vintage: str | None = "PROVISIONAL"
) -> bytes:
    rows = [
        {
            "date": session.strftime("%d-%b-%Y"),
            "category": "FII/FPI",
            "buyValue": "1234.56",
            "sellValue": "1200.00",
            "netValue": "34.56",
        },
        {
            "date": session.strftime("%d-%b-%Y"),
            "category": "DII",
            "buyValue": "900.00",
            "sellValue": "910.50",
            "netValue": "-10.50",
        },
    ]
    if vintage is None:
        return json.dumps(rows).encode()
    return json.dumps({"vintage": vintage, "data": rows}).encode()


def _happy_responses(session: date = _SESSION) -> dict[str, tuple[int, str, bytes]]:
    urls = {
        source: collectors._source_url(source, session)
        for source in collectors.SOURCE_ORDER
    }
    return {
        urls[CollectionSource.NSE_SEC_BHAVDATA_FULL]: (
            200,
            "text/csv",
            _sec_csv(session),
        ),
        urls[CollectionSource.NSE_MTO_DELIVERY]: (
            200,
            "text/plain",
            _mto_dat(session),
        ),
        urls[CollectionSource.NSE_ANNOUNCEMENTS]: (
            200,
            "application/json",
            _announcements_json(session),
        ),
        urls[CollectionSource.NSE_BOARD_MEETINGS]: (
            200,
            "application/json",
            _board_meetings_json(session),
        ),
        urls[CollectionSource.NSE_INDIA_VIX]: (
            200,
            "text/csv",
            _india_vix_csv(session),
        ),
        urls[CollectionSource.USD_INR_REFERENCE]: (
            200,
            "text/csv",
            _usd_inr_csv(session),
        ),
        urls[CollectionSource.BRENT_CRUDE]: (
            200,
            "text/csv",
            _brent_csv(session),
        ),
        urls[CollectionSource.NSE_FII_DII_FLOWS]: (
            200,
            "application/json",
            _fii_dii_json(session),
        ),
    }


class _FakeFetch:
    def __init__(self, responses: dict[str, tuple[int, str, bytes]]) -> None:
        self.responses = responses

    def __call__(
        self, url: str, *, timeout_seconds: float, max_bytes: int
    ) -> tuple[int, str, bytes]:
        return self.responses[url]


def _collect(
    root: Path,
    *,
    session: date = _SESSION,
    responses: dict[str, tuple[int, str, bytes]] | None = None,
    clock: datetime = _OBSERVED,
    cutoff: datetime | None = None,
    sources: Sequence[CollectionSource] | None = None,
) -> collectors.DailyOrthogonalBundle:
    return collectors.collect_daily_orthogonal_bundle(
        root,
        session=session,
        fetch=_FakeFetch(_happy_responses(session) if responses is None else responses),
        clock=lambda: clock,
        sleep=lambda _seconds: None,
        sources=sources,
        decision_cutoff_ist=cutoff,
    )


def _receipt_doc(
    source: CollectionSource,
    *,
    session: date,
    status: CollectionStatus,
    observed: datetime,
    row_count: int,
    byte_length: int,
    error_code: str | None = None,
    missing_day: bool = False,
    vintage: VintageType = VintageType.UNKNOWN,
    first_usable: datetime | None = None,
    cutoff: datetime | None = None,
    eligible: bool | None = None,
) -> dict[str, object]:
    return {
        "source": source.value,
        "session": session.isoformat(),
        "status": status.value,
        "request_started_at_ist": (observed - timedelta(seconds=1)).isoformat(),
        "response_completed_at_ist": observed.isoformat(),
        "observed_at_ist": observed.isoformat(),
        "first_usable_at_ist": (
            first_usable.isoformat() if first_usable is not None else None
        ),
        "decision_cutoff_ist": cutoff.isoformat() if cutoff is not None else None,
        "eligible_for_decision_cutoff": eligible,
        "source_url": collectors._source_url(source, session),
        "vintage_type": vintage.value,
        "row_count": row_count,
        "byte_length": byte_length,
        "payload_sha256": None,
        "missing_day": missing_day,
        "missing_reason": (
            None
            if status is CollectionStatus.COLLECTED
            else f"{status.value}:{error_code}"
        ),
        "error_code": error_code,
        "content_type": None,
        "flags": [],
        "artifact_manifest_path": None,
    }


def _coverage_document(
    session: date,
    observed: datetime,
    receipts: Sequence[dict[str, object]],
) -> bytes:
    document = {
        "schema": collectors.COVERAGE_SCHEMA,
        "session": session.isoformat(),
        "observed_at_ist": observed.isoformat(),
        "all_collected": all(
            receipt["status"] == CollectionStatus.COLLECTED.value
            for receipt in receipts
        ),
        "source_count": len(receipts),
        "status_counts": {
            status.value: sum(
                1 for receipt in receipts if receipt["status"] == status.value
            )
            for status in CollectionStatus
        },
        "missing_day_sources": sorted(
            str(receipt["source"])
            for receipt in receipts
            if receipt["missing_day"] is True
        ),
        "blocked_sources": [],
        "malformed_sources": [],
        "unavailable_sources": [],
        "sources": list(receipts),
    }
    return (
        json.dumps(
            document,
            allow_nan=False,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")


def _write_snapshot(
    store: Path,
    *,
    session: date,
    observed: datetime,
    receipts: Sequence[dict[str, object]],
    coverage_source: str | None = None,
) -> bytes:
    body = _coverage_document(session, observed, receipts)
    write_orthogonal_artifact(
        store,
        body,
        source=coverage_source or collectors.COVERAGE_SOURCE,
        url=collectors.COVERAGE_URL,
        session=session,
        vintage_type=VintageType.SNAPSHOT,
        fetched_at_ist=observed,
    )
    return body


def _artifact_receipt(
    store: Path,
    *,
    source: CollectionSource,
    session: date,
    observed: datetime,
    payload: bytes,
    vintage: VintageType = VintageType.FINAL,
    fetched_at: datetime | None = None,
    artifact_source: str | None = None,
    artifact_url: str | None = None,
    byte_length: int | None = None,
) -> tuple[dict[str, object], str]:
    url = artifact_url or collectors._source_url(source, session)
    artifact = write_orthogonal_artifact(
        store,
        payload,
        source=artifact_source or source.value,
        url=url,
        session=session,
        vintage_type=vintage,
        fetched_at_ist=fetched_at or observed,
    )
    receipt = _receipt_doc(
        source,
        session=session,
        status=CollectionStatus.COLLECTED,
        observed=observed,
        row_count=1,
        byte_length=len(payload) if byte_length is None else byte_length,
        vintage=vintage,
        first_usable=observed,
    )
    receipt["source_url"] = url
    receipt["payload_sha256"] = artifact.payload_sha256
    receipt["artifact_manifest_path"] = artifact.manifest_path.relative_to(
        store
    ).as_posix()
    return receipt, artifact.manifest_path.relative_to(store).as_posix()


def _published_summary_file(
    tmp_path: Path,
    *,
    url: str = "https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/652#issuecomment-8206078771",
) -> Path:
    session = date(2026, 12, 29)
    observed = datetime(2026, 12, 30, 6, 55, 27, 981000, tzinfo=IST)
    sources = [
        _receipt_doc(
            CollectionSource.NSE_SEC_BHAVDATA_FULL,
            session=session,
            status=CollectionStatus.COLLECTED,
            observed=observed,
            row_count=2833,
            byte_length=406397,
            first_usable=observed,
        ),
        _receipt_doc(
            CollectionSource.NSE_MTO_DELIVERY,
            session=session,
            status=CollectionStatus.COLLECTED,
            observed=observed,
            row_count=3593,
            byte_length=133215,
            first_usable=observed,
        ),
        _receipt_doc(
            CollectionSource.NSE_ANNOUNCEMENTS,
            session=session,
            status=CollectionStatus.COLLECTED,
            observed=observed,
            row_count=20,
            byte_length=32344,
            first_usable=observed,
        ),
        _receipt_doc(
            CollectionSource.NSE_INDIA_VIX,
            session=session,
            status=CollectionStatus.COLLECTED,
            observed=observed,
            row_count=1,
            byte_length=17851,
            first_usable=observed,
        ),
        _receipt_doc(
            CollectionSource.NSE_BOARD_MEETINGS,
            session=session,
            status=CollectionStatus.MALFORMED,
            observed=observed,
            row_count=0,
            byte_length=15598,
            error_code="MISSING_FIELD",
        ),
        _receipt_doc(
            CollectionSource.NSE_FII_DII_FLOWS,
            session=session,
            status=CollectionStatus.MALFORMED,
            observed=observed,
            row_count=0,
            byte_length=217,
            error_code="VINTAGE_INDICATOR_MISSING",
        ),
        _receipt_doc(
            CollectionSource.USD_INR_REFERENCE,
            session=session,
            status=CollectionStatus.UNAVAILABLE,
            observed=observed,
            row_count=0,
            byte_length=261137,
            error_code="FX_SESSION_MISSING",
            missing_day=True,
        ),
        _receipt_doc(
            CollectionSource.BRENT_CRUDE,
            session=session,
            status=CollectionStatus.UNAVAILABLE,
            observed=observed,
            row_count=0,
            byte_length=170960,
            error_code="BRENT_SESSION_MISSING",
            missing_day=True,
        ),
    ]
    document = {
        "schema": coverage.ORTHOGONAL_PUBLISHED_RECEIPTS_SCHEMA,
        "note": "Synthetic public issue-comment receipt summary for tests.",
        "evidence": [
            {
                "evidence_id": "public-issue-652-comment-8206078771",
                "evidence_kind": coverage.PUBLISHED_EVIDENCE_KIND,
                "verification": coverage.PUBLISHED_VERIFICATION,
                "provenance_url": url,
                "recorded_at_utc": "2026-12-30T01:26:47Z",
                "session": session.isoformat(),
                "note": "Synthetic test summary; not raw artifact.",
                "sources": sources,
            }
        ],
        "readonly_verifications": [],
    }
    path = tmp_path / "published-receipts.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_empty_store_covers_all_eight_sources_and_keeps_gate_not_met(
    tmp_path: Path,
) -> None:
    root = tmp_path / "empty-store"
    root.mkdir()
    report = coverage.build_orthogonal_coverage_report(
        root,
        as_of_ist=_AS_OF,
        storage_root_label="EMPTY_STORE",
    )

    assert report["schema"] == coverage.ORTHOGONAL_COVERAGE_REPORT_SCHEMA
    assert report["scope"]["strategy_test_preregistration_allowed"] is False
    assert report["scope"]["issue_636_disposition"] == (coverage.ISSUE_636_DISPOSITION)
    assert report["data_readiness"]["issue_636_disposition"] == (
        coverage.ISSUE_636_DISPOSITION
    )
    assert report["persisted_store"]["distinct_session_count"] == 0
    assert report["persisted_store"]["coverage_snapshot_count"] == 0
    assert report["data_readiness"]["data_ready"] is False
    assert report["data_readiness"]["engineering_ready"] is True
    assert report["delivery_01_readiness"]["gate_status"] == "NOT_MET"
    assert report["delivery_01_readiness"]["historical_backtest_claim_allowed"] is False
    assert set(report["sources"]) == {
        source.value for source in collectors.SOURCE_ORDER
    }
    for source_id, source in report["sources"].items():
        assert source["persisted_store"]["receipt_sessions_count"] == 0
        assert source["historical_depth"]["status"] in {
            "UNKNOWN_NOT_PROBED",
            "PROSPECTIVE_SNAPSHOT_ONLY_DEFERRED_DATA_GAP",
        }
        assert source_id in coverage.render_markdown_report(report)

    first = json.dumps(report, sort_keys=True, ensure_ascii=True)
    again = coverage.build_orthogonal_coverage_report(
        root,
        as_of_ist=_AS_OF,
        storage_root_label="EMPTY_STORE",
    )
    assert json.dumps(again, sort_keys=True, ensure_ascii=True) == first
    markdown = coverage.render_markdown_report(report)
    assert markdown == coverage.render_markdown_report(again)
    assert str(tmp_path) not in first
    assert str(tmp_path) not in markdown

    missing = coverage.build_orthogonal_coverage_report(
        tmp_path / "missing-store",
        as_of_ist=_AS_OF,
        storage_root_label="MISSING_STORE",
    )
    assert missing["persisted_store"]["storage_root_exists"] is False
    assert missing["persisted_store"]["distinct_session_count"] == 0
    assert missing["delivery_01_readiness"]["gate_status"] == "NOT_MET"


def test_persisted_bundle_verifies_artifacts_and_reports_all_sources(
    tmp_path: Path,
) -> None:
    store = tmp_path / "store"
    cutoff = _OBSERVED
    _collect(store, cutoff=cutoff)

    report = coverage.build_orthogonal_coverage_report(
        store,
        as_of_ist=_AS_OF,
        decision_cutoff_ist=cutoff,
        storage_root_label="TEST_STORE",
    )

    persisted = report["persisted_store"]
    assert persisted["coverage_snapshot_count"] == 1
    assert persisted["verified_source_artifact_count"] == 8
    assert persisted["distinct_session_count"] == 1
    assert persisted["first_session"] == "2026-12-28"
    assert persisted["last_session"] == "2026-12-28"
    assert persisted["sessions"][0]["missing_receipt_sources"] == []
    for source in report["sources"].values():
        summary = source["persisted_store"]
        assert summary["receipt_sessions_count"] == 1
        assert summary["status_counts"]["COLLECTED"] == 1
        assert summary["usable_as_of_report_time_count"] == 1
        assert summary["usable_for_stored_decision_count"] == 1
        assert summary["stored_cutoff_eligibility_counts"]["eligible_true"] == 1
        assert summary["report_cutoff_eligible_count"] == 1
        assert summary["latest_receipt"]["artifact_manifest_path"] is not None
        assert summary["collected_sessions"] == ["2026-12-28"]
    assert (
        report["delivery_01_readiness"]["persisted_verified"][
            "sessions_both_usable_as_of_report_time_count"
        ]
        == 1
    )
    assert (
        report["delivery_01_readiness"]["persisted_verified"][
            "sessions_both_usable_for_stored_decision_count"
        ]
        == 1
    )
    assert report["delivery_01_readiness"]["gate_status"] == "NOT_MET"
    vintages = report["sources"]["nse-fii-dii-flows"]["persisted_store"][
        "vintage_counts"
    ]
    assert vintages["PROVISIONAL"] == 1
    assert (
        report["sources"]["nse-sec-bhavdata-full"]["persisted_store"]["vintage_counts"][
            "FINAL"
        ]
        == 1
    )

    before = coverage.build_orthogonal_coverage_report(
        store,
        as_of_ist=_AS_OF,
        decision_cutoff_ist=cutoff - timedelta(microseconds=1),
        storage_root_label="TEST_STORE",
    )
    sec = before["sources"]["nse-sec-bhavdata-full"]["persisted_store"]
    assert sec["stored_cutoff_eligibility_counts"]["eligible_true"] == 1
    assert sec["report_cutoff_eligible_count"] == 0
    assert sec["usable_for_stored_decision_count"] == 1
    del before


def test_unavailable_malformed_blocked_missing_day_flags_and_vintages(
    tmp_path: Path,
) -> None:
    session = _SESSION
    responses = _happy_responses(session)
    responses[_URLS[CollectionSource.NSE_SEC_BHAVDATA_FULL]] = (404, "text/plain", b"")
    responses[_URLS[CollectionSource.NSE_MTO_DELIVERY]] = (
        200,
        "text/plain",
        _mto_dat(session),
    )
    responses[_URLS[CollectionSource.NSE_ANNOUNCEMENTS]] = (
        200,
        "application/json",
        _announcements_json(session, missing_broadcast=True),
    )
    responses[_URLS[CollectionSource.NSE_BOARD_MEETINGS]] = (
        200,
        "application/json",
        b"not-json",
    )
    responses[_URLS[CollectionSource.NSE_INDIA_VIX]] = (
        403,
        "text/html",
        b"<html>denied</html>",
    )
    responses[_URLS[CollectionSource.USD_INR_REFERENCE]] = (
        200,
        "text/csv",
        _usd_inr_csv(session, include_session=False),
    )
    responses[_URLS[CollectionSource.BRENT_CRUDE]] = (
        200,
        "text/csv",
        _brent_csv(session, include_session=False),
    )
    responses[_URLS[CollectionSource.NSE_FII_DII_FLOWS]] = (
        200,
        "application/json",
        _fii_dii_json(session, vintage=None),
    )
    store = tmp_path / "mixed-store"
    _collect(store, responses=responses, cutoff=None)
    report = coverage.build_orthogonal_coverage_report(
        store,
        as_of_ist=_AS_OF,
        storage_root_label="MIXED_STORE",
    )
    sources = report["sources"]
    sec = sources["nse-sec-bhavdata-full"]["persisted_store"]
    assert sec["status_counts"]["UNAVAILABLE"] == 1
    assert sec["missing_day_count"] == 1
    assert sec["missing_day_sessions"] == [session.isoformat()]
    assert sec["usable_for_stored_decision_count"] == 0
    assert sec["stored_cutoff_eligibility_counts"]["unevaluated"] == 1
    board = sources["nse-board-meetings"]["persisted_store"]
    assert board["status_counts"]["MALFORMED"] == 1
    assert board["error_code_counts"]["MALFORMED_JSON"] == 1
    vix = sources["nse-india-vix"]["persisted_store"]
    assert vix["status_counts"]["BLOCKED_UPSTREAM"] == 1
    assert vix["error_code_counts"]["HTTP_403"] == 1
    announcements = sources["nse-announcements"]["persisted_store"]
    assert announcements["flag_counts"]["MISSING_BROADCAST_TIMESTAMP"] == 1
    fx = sources["usd-inr-reference"]["persisted_store"]
    assert fx["missing_day_count"] == 1
    assert fx["error_code_counts"]["FX_SESSION_MISSING"] == 1
    flows = sources["nse-fii-dii-flows"]["persisted_store"]
    assert flows["vintage_counts"]["UNKNOWN"] == 1
    assert (
        report["delivery_01_readiness"]["persisted_verified"][
            "sessions_both_collected_count"
        ]
        == 0
    )
    assert report["delivery_01_readiness"]["gate_status"] == "NOT_MET"


def test_partial_bundle_and_duplicate_snapshot_handling(tmp_path: Path) -> None:
    store = tmp_path / "partial-store"
    _collect(store, clock=_OBSERVED)
    later = _OBSERVED + timedelta(hours=1)
    _collect(
        store,
        clock=later,
        sources=[
            CollectionSource.NSE_SEC_BHAVDATA_FULL,
            CollectionSource.NSE_MTO_DELIVERY,
        ],
    )
    report = coverage.build_orthogonal_coverage_report(
        store,
        as_of_ist=_AS_OF,
        storage_root_label="PARTIAL_STORE",
    )
    persisted = report["persisted_store"]
    assert persisted["coverage_snapshot_count"] == 2
    assert persisted["duplicate_session_snapshot_count"] == 1
    assert persisted["distinct_session_count"] == 1
    session_doc = persisted["sessions"][0]
    assert session_doc["snapshot_count"] == 2
    assert session_doc["missing_receipt_sources"] == []
    assert session_doc["sources"]["nse-sec-bhavdata-full"]["observed_at_ist"] == (
        later.isoformat()
    )
    assert session_doc["sources"]["nse-india-vix"]["observed_at_ist"] == (
        _OBSERVED.isoformat()
    )

    next_session = date(2026, 12, 29)
    next_store = tmp_path / "next-store"
    _collect(
        next_store,
        session=next_session,
        responses=_happy_responses(next_session),
        clock=later,
        sources=[
            CollectionSource.NSE_SEC_BHAVDATA_FULL,
            CollectionSource.NSE_MTO_DELIVERY,
        ],
    )
    next_report = coverage.build_orthogonal_coverage_report(
        next_store,
        as_of_ist=_AS_OF,
        storage_root_label="NEXT_STORE",
    )
    next_doc = next_report["persisted_store"]["sessions"][0]
    assert next_doc["missing_receipt_sources"] == [
        source.value
        for source in collectors.SOURCE_ORDER
        if source
        not in (
            CollectionSource.NSE_SEC_BHAVDATA_FULL,
            CollectionSource.NSE_MTO_DELIVERY,
        )
    ]
    assert next_report["sources"]["nse-announcements"]["persisted_store"][
        "missing_receipt_sessions"
    ] == ["2026-12-29"]


def test_tampered_raw_blob_and_symlink_fail_closed(tmp_path: Path) -> None:
    store = tmp_path / "tampered-store"
    bundle = _collect(store)
    artifact = bundle.results[0].artifact
    assert artifact is not None
    raw_path = artifact.raw_path
    raw_path.chmod(0o600)
    raw_path.write_bytes(b"tampered")
    with pytest.raises(coverage.OrthogonalCoverageError) as exc_info:
        coverage.build_orthogonal_coverage_report(
            store, as_of_ist=_AS_OF, storage_root_label="TAMPERED"
        )
    assert exc_info.value.code == "RAW_BLOB_DIGEST_MISMATCH"

    symlink_store = tmp_path / "symlink-store"
    symlink_bundle = _collect(symlink_store)
    raw = symlink_bundle.results[0].artifact
    assert raw is not None
    raw_path = raw.raw_path
    raw_path.unlink()
    raw_path.symlink_to(raw.manifest_path)
    with pytest.raises(coverage.OrthogonalCoverageError) as symlink_exc:
        coverage.build_orthogonal_coverage_report(
            symlink_store, as_of_ist=_AS_OF, storage_root_label="SYMLINK"
        )
    assert symlink_exc.value.code == "RAW_BLOB_MISSING"


def test_artifact_path_escape_and_manifest_mismatch_fail_closed(tmp_path: Path) -> None:
    store = tmp_path / "escape-store"
    session = _SESSION
    observed = _OBSERVED
    receipt = _receipt_doc(
        CollectionSource.NSE_SEC_BHAVDATA_FULL,
        session=session,
        status=CollectionStatus.COLLECTED,
        observed=observed,
        row_count=1,
        byte_length=10,
        first_usable=observed,
    )
    receipt["payload_sha256"] = "a" * 64
    receipt["artifact_manifest_path"] = "../escape.json"
    document = {
        "schema": collectors.COVERAGE_SCHEMA,
        "session": session.isoformat(),
        "observed_at_ist": observed.isoformat(),
        "all_collected": False,
        "source_count": 1,
        "status_counts": {"COLLECTED": 1},
        "missing_day_sources": [],
        "blocked_sources": [],
        "malformed_sources": [],
        "unavailable_sources": [],
        "sources": [receipt],
    }
    write_orthogonal_artifact(
        store,
        json.dumps(document).encode(),
        source=collectors.COVERAGE_SOURCE,
        url=collectors.COVERAGE_URL,
        session=session,
        vintage_type=VintageType.SNAPSHOT,
        fetched_at_ist=observed,
    )
    with pytest.raises(coverage.OrthogonalCoverageError) as exc_info:
        coverage.build_orthogonal_coverage_report(
            store, as_of_ist=_AS_OF, storage_root_label="ESCAPE"
        )
    assert exc_info.value.code == "MALFORMED_COVERAGE_RECEIPT"

    manifest_store = tmp_path / "manifest-tamper"
    bundle = _collect(manifest_store)
    sec_artifact = bundle.results[0].artifact
    assert sec_artifact is not None
    manifest_path = sec_artifact.manifest_path
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["source"] = "wrong-source"
    manifest_path.chmod(0o600)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(coverage.OrthogonalCoverageError) as manifest_exc:
        coverage.build_orthogonal_coverage_report(
            manifest_store, as_of_ist=_AS_OF, storage_root_label="MANIFEST_TAMPER"
        )
    assert manifest_exc.value.code in {
        "ARTIFACT_MANIFEST_MISMATCH",
        "MALFORMED_ARTIFACT_MANIFEST",
    }


def test_public_receipt_summary_is_separated_and_delivery_context_is_honest(
    tmp_path: Path,
) -> None:
    summary_path = _published_summary_file(tmp_path)
    report = coverage.build_orthogonal_coverage_report(
        tmp_path / "empty",
        as_of_ist=_AS_OF,
        storage_root_label="EMPTY_WITH_PUBLIC",
        published_receipts_path=summary_path,
    )
    assert report["published_receipts"]["present"] is True
    assert report["published_receipts"]["verification"] == (
        coverage.PUBLISHED_VERIFICATION
    )
    assert (
        report["published_receipts"]["input_sha256"]
        == hashlib.sha256(summary_path.read_bytes()).hexdigest()
    )
    assert report["persisted_store"]["distinct_session_count"] == 0
    assert report["data_readiness"]["published_public_receipt_session_count"] == 1
    assert report["data_readiness"]["data_ready"] is False
    published_sources = report["published_receipts"]["sources"]
    assert published_sources["nse-sec-bhavdata-full"]["status_counts"]["COLLECTED"] == 1
    assert published_sources["nse-board-meetings"]["status_counts"]["MALFORMED"] == 1
    assert published_sources["usd-inr-reference"]["missing_day_count"] == 1
    delivery = report["delivery_01_readiness"]
    assert delivery["gate_status"] == "NOT_MET"
    assert delivery["persisted_verified"]["sessions_both_collected_count"] == 0
    public_context = delivery["published_public_receipt_context"]
    assert public_context["sessions_both_collected"] == ["2026-12-29"]
    assert public_context["sessions_both_first_usable_after_session_1530_ist"] == [
        "2026-12-29"
    ]
    assert public_context["can_satisfy_persisted_gate"] is False
    assert (
        report["sources"]["nse-sec-bhavdata-full"]["published_public_receipts"][
            "row_count_total"
        ]
        == 2833
    )
    markdown = coverage.render_markdown_report(report)
    assert "PUBLIC_ISSUE_COMMENT_SUMMARY_NOT_HASH_VERIFIED" in markdown
    assert str(tmp_path) not in markdown


def test_public_receipt_summary_validation_fails_closed(tmp_path: Path) -> None:
    bad_url = _published_summary_file(tmp_path, url="file:///private/path")
    with pytest.raises(coverage.OrthogonalCoverageError):
        coverage.build_orthogonal_coverage_report(
            tmp_path / "empty",
            as_of_ist=_AS_OF,
            published_receipts_path=bad_url,
        )

    summary_path = _published_summary_file(tmp_path / "valid")
    raw = json.loads(summary_path.read_text(encoding="utf-8"))
    raw["evidence"][0]["sources"][4]["first_usable_at_ist"] = _OBSERVED.isoformat()
    summary_path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(coverage.OrthogonalCoverageError):
        coverage.build_orthogonal_coverage_report(
            tmp_path / "empty",
            as_of_ist=_AS_OF,
            published_receipts_path=summary_path,
        )

    schema_path = _published_summary_file(tmp_path / "bad-schema")
    raw = json.loads(schema_path.read_text(encoding="utf-8"))
    raw["schema"] = "wrong-schema"
    schema_path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(coverage.OrthogonalCoverageError):
        coverage.build_orthogonal_coverage_report(
            tmp_path / "empty",
            as_of_ist=_AS_OF,
            published_receipts_path=schema_path,
        )


def test_cli_json_markdown_error_and_no_private_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = tmp_path / "cli-store"
    _collect(store)
    code = coverage.main(
        [
            "--storage-root",
            str(store),
            "--as-of",
            _AS_OF.isoformat(),
            "--storage-root-label",
            "CLI_STORE",
            "--format",
            "json",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    report = json.loads(out)
    assert report["persisted_store"]["verified_source_artifact_count"] == 8
    assert str(tmp_path) not in out

    code_md = coverage.main(
        [
            "--storage-root",
            str(store),
            "--as-of",
            _AS_OF.isoformat(),
            "--storage-root-label",
            "CLI_STORE",
            "--format",
            "markdown",
        ]
    )
    assert code_md == 0
    markdown = capsys.readouterr().out
    assert markdown.startswith("# Orthogonal free-source coverage")
    assert str(tmp_path) not in markdown

    bad_code = coverage.main(
        [
            "--storage-root",
            str(store),
            "--as-of",
            _AS_OF.isoformat(),
            "--storage-root-label",
            "../private",
        ]
    )
    assert bad_code == 2
    error = json.loads(capsys.readouterr().out)
    assert error == {"error": "COVERAGE_REPORT_INVALID", "status": "ERROR"}

    missing_published_code = coverage.main(
        [
            "--storage-root",
            str(store),
            "--as-of",
            _AS_OF.isoformat(),
            "--published-receipts",
            str(tmp_path / "missing.json"),
        ]
    )
    assert missing_published_code == 2


def test_module_digest_is_bound_in_runtime_manifest() -> None:
    module_path = Path(coverage.__file__)
    digest = hashlib.sha256(module_path.read_bytes()).hexdigest()
    assert MARKET_DATA_RUNTIME_SOURCE_SHA256_V1["orthogonal_coverage.py"] == digest


@pytest.mark.parametrize("inside_root", [False, True])
def test_raw_parent_symlink_fails_closed(tmp_path: Path, inside_root: bool) -> None:
    store = tmp_path / "store"
    _collect(store)
    raw_dir = store / "raw"
    target = store / "relocated-raw" if inside_root else tmp_path / "outside-raw"
    raw_dir.rename(target)
    raw_dir.symlink_to(target, target_is_directory=True)
    with pytest.raises(coverage.OrthogonalCoverageError):
        coverage.build_orthogonal_coverage_report(
            store, as_of_ist=_AS_OF, storage_root_label="SYMLINK_PARENT"
        )


def test_untrusted_source_url_provenance_and_description_never_leak(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cases = [
        (
            "source_url",
            f"https://{_FIXTURE_USERINFO}@example.invalid/private?fixture=1",
        ),
        (
            "evidence_url",
            f"https://{_FIXTURE_USERINFO}@github.com/krunaldodiya/SwingTradingAIAssistant/issues/652",
        ),
        (
            "readonly_url",
            f"https://{_FIXTURE_USERINFO}@github.com/krunaldodiya/SwingTradingAIAssistant/issues/636",
        ),
        (
            "description",
            f"private /synthetic/private/fixture or https://{_FIXTURE_USERINFO}@host/x",
        ),
    ]
    for index, (case, bad_value) in enumerate(cases):
        summary = _published_summary_file(tmp_path / f"case-{index}")
        document = json.loads(summary.read_text(encoding="utf-8"))
        if case == "source_url":
            document["evidence"][0]["sources"][0]["source_url"] = bad_value
        elif case == "evidence_url":
            document["evidence"][0]["provenance_url"] = bad_value
        elif case == "readonly_url":
            document["readonly_verifications"] = [
                {
                    "evidence_id": "public-issue-636-comment-1",
                    "provenance_url": bad_value,
                    "recorded_at_utc": "2026-12-30T04:45:09Z",
                    "session": "2026-12-29",
                    "description": "Safe public summary text.",
                    "source_statuses": [],
                }
            ]
        else:
            document["readonly_verifications"] = [
                {
                    "evidence_id": "public-issue-636-comment-1",
                    "provenance_url": (
                        "https://github.com/krunaldodiya/SwingTradingAIAssistant/"
                        "issues/636#issuecomment-1"
                    ),
                    "recorded_at_utc": "2026-12-30T04:45:09Z",
                    "session": "2026-12-29",
                    "description": bad_value,
                    "source_statuses": [],
                }
            ]
        summary.write_text(json.dumps(document), encoding="utf-8")
        with pytest.raises(coverage.OrthogonalCoverageError):
            coverage.build_orthogonal_coverage_report(
                tmp_path / "empty",
                as_of_ist=_AS_OF,
                storage_root_label="PUBLIC_UNSAFE",
                published_receipts_path=summary,
            )
        for output_format in ("json", "markdown"):
            code = coverage.main(
                [
                    "--storage-root",
                    str(tmp_path / "empty"),
                    "--as-of",
                    _AS_OF.isoformat(),
                    "--storage-root-label",
                    "PUBLIC_UNSAFE",
                    "--published-receipts",
                    str(summary),
                    "--format",
                    output_format,
                ]
            )
            output = capsys.readouterr().out
            assert code == 2
            assert bad_value not in output
            assert "COVERAGE_REPORT_INVALID" in output

    persisted = tmp_path / "persisted-leak"
    bad_url = f"https://{_FIXTURE_USERINFO}@example.invalid/private?fixture=1"
    receipt, _ = _artifact_receipt(
        persisted,
        source=CollectionSource.NSE_SEC_BHAVDATA_FULL,
        session=_SESSION,
        observed=_OBSERVED,
        payload=b"collected-bytes",
        artifact_url=bad_url,
    )
    _write_snapshot(
        persisted,
        session=_SESSION,
        observed=_OBSERVED,
        receipts=[receipt],
    )
    with pytest.raises(coverage.OrthogonalCoverageError):
        coverage.build_orthogonal_coverage_report(
            persisted, as_of_ist=_AS_OF, storage_root_label="PERSISTED_UNSAFE"
        )


def test_receipt_requires_explicit_session_and_collection_timings(
    tmp_path: Path,
) -> None:
    mutations = [
        lambda doc: doc.__setitem__("session", "2026-12-27"),
        lambda doc: doc.pop("session"),
        lambda doc: doc.__setitem__("request_started_at_ist", None),
        lambda doc: doc.__setitem__("response_completed_at_ist", None),
        lambda doc: doc.__setitem__("first_usable_at_ist", None),
    ]
    for index, mutate in enumerate(mutations):
        store = tmp_path / f"timing-{index}"
        receipt, _ = _artifact_receipt(
            store,
            source=CollectionSource.NSE_SEC_BHAVDATA_FULL,
            session=_SESSION,
            observed=_OBSERVED,
            payload=b"collected-bytes",
        )
        copy = json.loads(json.dumps(receipt))
        mutate(copy)
        _write_snapshot(
            store,
            session=_SESSION,
            observed=_OBSERVED,
            receipts=[copy],
        )
        with pytest.raises(coverage.OrthogonalCoverageError):
            coverage.build_orthogonal_coverage_report(
                store, as_of_ist=_AS_OF, storage_root_label="TIMINGS"
            )


def test_digest_suffix_byte_length_fetched_time_and_snapshot_observation_bindings(
    tmp_path: Path,
) -> None:
    source = CollectionSource.NSE_SEC_BHAVDATA_FULL
    payload = b"snapshot-payload"
    digest = hashlib.sha256(payload).hexdigest()

    wrong_suffix = "0" * 12 if digest[:12] != "0" * 12 else "1" * 12
    wrong_store = tmp_path / "wrong-source-suffix"
    receipt, _ = _artifact_receipt(
        wrong_store,
        source=source,
        session=_SESSION,
        observed=_OBSERVED,
        payload=payload,
        vintage=VintageType.SNAPSHOT,
        artifact_source=f"{source.value}-{wrong_suffix}",
    )
    _write_snapshot(
        wrong_store,
        session=_SESSION,
        observed=_OBSERVED,
        receipts=[receipt],
    )
    with pytest.raises(coverage.OrthogonalCoverageError):
        coverage.build_orthogonal_coverage_report(
            wrong_store, as_of_ist=_AS_OF, storage_root_label="WRONG_SUFFIX"
        )

    good_store = tmp_path / "good-source-suffix"
    good_receipt, _ = _artifact_receipt(
        good_store,
        source=source,
        session=_SESSION,
        observed=_OBSERVED,
        payload=payload,
        vintage=VintageType.SNAPSHOT,
        artifact_source=f"{source.value}-{digest[:12]}",
    )
    _write_snapshot(
        good_store,
        session=_SESSION,
        observed=_OBSERVED,
        receipts=[good_receipt],
    )
    report = coverage.build_orthogonal_coverage_report(
        good_store, as_of_ist=_AS_OF, storage_root_label="GOOD_SUFFIX"
    )
    assert report["persisted_store"]["verified_source_artifact_count"] == 1

    wrong_snapshot = tmp_path / "wrong-snapshot-suffix"
    receipt, _ = _artifact_receipt(
        wrong_snapshot,
        source=source,
        session=_SESSION,
        observed=_OBSERVED,
        payload=payload,
    )
    body = _coverage_document(_SESSION, _OBSERVED, [receipt])
    wrong_coverage_suffix = (
        "0" * 12 if hashlib.sha256(body).hexdigest()[:12] != "0" * 12 else "1" * 12
    )
    _write_snapshot(
        wrong_snapshot,
        session=_SESSION,
        observed=_OBSERVED,
        receipts=[receipt],
        coverage_source=f"{collectors.COVERAGE_SOURCE}-{wrong_coverage_suffix}",
    )
    with pytest.raises(coverage.OrthogonalCoverageError):
        coverage.build_orthogonal_coverage_report(
            wrong_snapshot, as_of_ist=_AS_OF, storage_root_label="WRONG_COVERAGE_SUFFIX"
        )

    byte_store = tmp_path / "byte-length"
    byte_receipt, _ = _artifact_receipt(
        byte_store,
        source=source,
        session=_SESSION,
        observed=_OBSERVED,
        payload=payload,
        byte_length=len(payload) + 1,
    )
    _write_snapshot(
        byte_store,
        session=_SESSION,
        observed=_OBSERVED,
        receipts=[byte_receipt],
    )
    with pytest.raises(coverage.OrthogonalCoverageError):
        coverage.build_orthogonal_coverage_report(
            byte_store, as_of_ist=_AS_OF, storage_root_label="BYTE_LENGTH"
        )

    late_fetch = tmp_path / "late-fetch"
    late_receipt, _ = _artifact_receipt(
        late_fetch,
        source=source,
        session=_SESSION,
        observed=_OBSERVED,
        payload=payload,
        fetched_at=_OBSERVED + timedelta(hours=1),
    )
    _write_snapshot(
        late_fetch,
        session=_SESSION,
        observed=_OBSERVED,
        receipts=[late_receipt],
    )
    with pytest.raises(coverage.OrthogonalCoverageError):
        coverage.build_orthogonal_coverage_report(
            late_fetch, as_of_ist=_AS_OF, storage_root_label="LATE_FETCH"
        )

    early_fetch = tmp_path / "early-fetch"
    early_receipt, _ = _artifact_receipt(
        early_fetch,
        source=source,
        session=_SESSION,
        observed=_OBSERVED,
        payload=payload,
        fetched_at=_OBSERVED - timedelta(hours=1),
    )
    _write_snapshot(
        early_fetch,
        session=_SESSION,
        observed=_OBSERVED,
        receipts=[early_receipt],
    )
    early_report = coverage.build_orthogonal_coverage_report(
        early_fetch, as_of_ist=_AS_OF, storage_root_label="EARLY_FETCH"
    )
    assert early_report["persisted_store"]["verified_source_artifact_count"] == 1

    observation_store = tmp_path / "snapshot-observation"
    receipt, _ = _artifact_receipt(
        observation_store,
        source=source,
        session=_SESSION,
        observed=_OBSERVED,
        payload=payload,
    )
    _write_snapshot(
        observation_store,
        session=_SESSION,
        observed=_OBSERVED + timedelta(minutes=5),
        receipts=[receipt],
    )
    with pytest.raises(coverage.OrthogonalCoverageError):
        coverage.build_orthogonal_coverage_report(
            observation_store,
            as_of_ist=_AS_OF,
            storage_root_label="OBSERVATION_MISMATCH",
        )


def test_latest_inventory_is_separate_from_as_of_cutoff_vintage(
    tmp_path: Path,
) -> None:
    store = tmp_path / "vintage-store"
    _collect(
        store,
        clock=datetime(2026, 12, 28, 18, 0, tzinfo=IST),
    )
    retry_responses = _happy_responses(_SESSION)
    for source in (
        CollectionSource.NSE_SEC_BHAVDATA_FULL,
        CollectionSource.NSE_MTO_DELIVERY,
    ):
        retry_responses[_URLS[source]] = (404, "text/plain", b"")
    _collect(
        store,
        clock=datetime(2026, 12, 28, 19, 0, tzinfo=IST),
        responses=retry_responses,
        sources=[
            CollectionSource.NSE_SEC_BHAVDATA_FULL,
            CollectionSource.NSE_MTO_DELIVERY,
        ],
    )

    as_of_1830 = datetime(2026, 12, 28, 18, 30, tzinfo=IST)
    cutoff = as_of_1830
    report = coverage.build_orthogonal_coverage_report(
        store,
        as_of_ist=datetime(2026, 12, 28, 19, 30, tzinfo=IST),
        decision_cutoff_ist=cutoff,
        storage_root_label="VINTAGE",
    )
    sec = report["sources"]["nse-sec-bhavdata-full"]["persisted_store"]
    assert sec["status_counts"]["COLLECTED"] == 1
    assert sec["report_cutoff_eligible_count"] == 1
    assert sec["latest_receipt"]["timing_eligible_at_report_cutoff"] is True
    assert sec["latest_receipt"]["status"] == "COLLECTED"
    assert sec["latest_receipt"]["latest_inventory_receipt"]["status"] == (
        "UNAVAILABLE"
    )
    assert (
        sec["latest_receipt"]["as_of_requested_cutoff_receipt"]["status"] == "COLLECTED"
    )
    assert (
        report["persisted_store"]["latest_inventory"]["sources"][
            "nse-sec-bhavdata-full"
        ]["status_counts"]["UNAVAILABLE"]
        == 1
    )
    assert report["requested_decision_cutoff_ist"] == cutoff.isoformat()
    delivery = report["delivery_01_readiness"]["persisted_verified"]
    assert delivery["sessions_both_timing_eligible_at_report_cutoff"] == ["2026-12-28"]

    early_report = coverage.build_orthogonal_coverage_report(
        store,
        as_of_ist=as_of_1830,
        storage_root_label="NO_LOOKAHEAD",
    )
    early_sec = early_report["sources"]["nse-sec-bhavdata-full"]["persisted_store"]
    assert early_sec["status_counts"]["COLLECTED"] == 1
    assert early_sec["usable_as_of_report_time_count"] == 1
    assert early_report["delivery_01_readiness"]["persisted_verified"][
        "sessions_both_usable_as_of_report_time"
    ] == ["2026-12-28"]
    assert (
        early_report["persisted_store"]["sessions"][0]["sources"][
            "nse-sec-bhavdata-full"
        ]["latest_inventory_receipt"]["status"]
        == "UNAVAILABLE"
    )


def test_delivery_pair_requires_common_stored_cutoff_across_partial_snapshots(
    tmp_path: Path,
) -> None:
    session = _SESSION
    sec_clock = datetime(2026, 12, 28, 17, 0, tzinfo=IST)
    mto_clock = sec_clock + timedelta(minutes=10)
    for index, (sec_cutoff, mto_cutoff, expected) in enumerate(
        [
            (
                datetime(2026, 12, 28, 18, 0, tzinfo=IST),
                datetime(2026, 12, 28, 19, 0, tzinfo=IST),
                0,
            ),
            (
                datetime(2026, 12, 28, 18, 0, tzinfo=IST),
                datetime(2026, 12, 28, 18, 0, tzinfo=IST),
                1,
            ),
        ]
    ):
        store = tmp_path / f"partial-cutoff-{index}"
        _collect(
            store,
            session=session,
            clock=sec_clock,
            cutoff=sec_cutoff,
            sources=[CollectionSource.NSE_SEC_BHAVDATA_FULL],
        )
        _collect(
            store,
            session=session,
            clock=mto_clock,
            cutoff=mto_cutoff,
            sources=[CollectionSource.NSE_MTO_DELIVERY],
        )
        report = coverage.build_orthogonal_coverage_report(
            store,
            as_of_ist=_AS_OF,
            storage_root_label="COMMON_CUTOFF",
        )
        delivery = report["delivery_01_readiness"]["persisted_verified"]
        assert delivery["sessions_both_usable_for_stored_decision_count"] == expected
        assert len(delivery["sessions_both_usable_for_stored_decision"]) == expected


def test_top_level_and_detail_gates_share_usable_pair_count(
    tmp_path: Path,
) -> None:
    store = tmp_path / "single-source-200"
    observed = datetime(2026, 12, 28, 18, 0, tzinfo=IST)
    for offset in range(200):
        session = date(2026, 1, 1) + timedelta(days=offset)
        receipt, _ = _artifact_receipt(
            store,
            source=CollectionSource.NSE_SEC_BHAVDATA_FULL,
            session=session,
            observed=observed,
            payload=f"single-source-{offset}".encode(),
        )
        _write_snapshot(
            store,
            session=session,
            observed=observed,
            receipts=[receipt],
        )
    report = coverage.build_orthogonal_coverage_report(
        store, as_of_ist=_AS_OF, storage_root_label="SINGLE_SOURCE"
    )
    assert report["persisted_store"]["distinct_session_count"] == 200
    delivery = report["delivery_01_readiness"]
    assert (
        delivery["persisted_verified"]["sessions_both_usable_as_of_report_time_count"]
        == 0
    )
    assert delivery["gate_status"] == "NOT_MET"
    assert delivery["gate_reason"] == "INSUFFICIENT_PERSISTED_PROSPECTIVE_HISTORY"
    assert report["scope"]["strategy_test_gate_reason"] == (
        "DELIVERY_01_COVERAGE_NOT_MET"
    )
    assert report["data_readiness"]["status"] == "INSUFFICIENT_PROSPECTIVE_HISTORY"


def test_fred_language_reports_missing_dates_without_publication_claims(
    tmp_path: Path,
) -> None:
    report = coverage.build_orthogonal_coverage_report(
        tmp_path / "empty", as_of_ist=_AS_OF, storage_root_label="EMPTY_FRED"
    )
    text = json.dumps(report, sort_keys=True).lower()
    assert "publication lag" not in text
    assert "unavailable until a later publication" not in text
    for source in ("usd-inr-reference", "brent-crude"):
        limitations = " ".join(report["sources"][source]["known_limitations"]).lower()
        assert "missing" in limitations
        assert (
            "published afterward" in limitations
            or "later publication" not in limitations
        )


_PROBE_CLOCK = datetime(2027, 1, 1, 16, 30, tzinfo=IST)
_PROBE_AS_OF = datetime(2027, 1, 1, 18, 0, tzinfo=IST)


def _fred_window_csv(
    source: CollectionSource,
    window_start: date,
    window_end: date,
    *,
    available: bool,
) -> bytes:
    column = (
        "DEXINUS" if source is CollectionSource.USD_INR_REFERENCE else "DCOILBRENTEU"
    )
    if not available:
        return (f"observation_date,{column}\n{window_start.isoformat()},.\n").encode()
    value = "84.2500" if column == "DEXINUS" else "72.80"
    first = window_start + timedelta(days=1)
    second = window_start + timedelta(days=2)
    assert second <= window_end
    return (
        f"observation_date,{column}\n"
        f"{first.isoformat()},{value}\n"
        f"{second.isoformat()},{value}\n"
    ).encode()


class _FakeProbeFetch:
    def __init__(
        self,
        *,
        recent_fred_available: bool = False,
        overrides: dict[str, tuple[int, str, bytes]] | None = None,
        errors: dict[str, Exception] | None = None,
    ) -> None:
        self.calls: list[tuple[str, float, int]] = []
        self._overrides = overrides or {}
        self._errors = errors or {}
        self._recent_fred_available = recent_fred_available
        self._samples = {sample.url: sample for sample in coverage._DEFAULT_PROBE_PLAN}

    def __call__(
        self, url: str, *, timeout_seconds: float, max_bytes: int
    ) -> tuple[int, str, bytes]:
        self.calls.append((url, timeout_seconds, max_bytes))
        if url in self._errors:
            raise self._errors[url]
        if url in self._overrides:
            return self._overrides[url]
        sample = self._samples[url]
        if sample.source is CollectionSource.NSE_SEC_BHAVDATA_FULL:
            assert sample.session is not None
            if sample.session < date(2019, 10, 1):
                return 404, "text/html", b"not found"
            return 200, "text/csv", _sec_csv(sample.session)
        if sample.source is CollectionSource.NSE_MTO_DELIVERY:
            assert sample.session is not None
            return 200, "text/plain", _mto_dat(sample.session)
        if sample.source is CollectionSource.NSE_INDIA_VIX:
            assert sample.session is not None
            return 200, "text/csv", _india_vix_csv(sample.session)
        assert sample.window_start is not None
        assert sample.window_end is not None
        available = sample.window_start.year == 2015 or self._recent_fred_available
        return (
            200,
            "text/csv",
            _fred_window_csv(
                sample.source,
                sample.window_start,
                sample.window_end,
                available=available,
            ),
        )


def _run_fake_probe(
    *,
    recent_fred_available: bool = False,
    overrides: dict[str, tuple[int, str, bytes]] | None = None,
    errors: dict[str, Exception] | None = None,
    max_requests: int = 24,
) -> tuple[dict[str, object], _FakeProbeFetch, list[float]]:
    fetch = _FakeProbeFetch(
        recent_fred_available=recent_fred_available,
        overrides=overrides,
        errors=errors,
    )
    sleeps: list[float] = []
    document = coverage.run_archive_depth_probe(
        max_requests=max_requests,
        fetch=fetch,
        clock=lambda: _PROBE_CLOCK,
        sleep=sleeps.append,
    )
    return document, fetch, sleeps


def _probe_summary_file(
    tmp_path: Path, document: object, name: str = "probe-summary.json"
) -> Path:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(document, allow_nan=False, ensure_ascii=True, sort_keys=True),
        encoding="utf-8",
    )
    return path


def _probe_document_with_samples(
    full_document: object, samples: Sequence[object]
) -> dict[str, object]:
    document = json.loads(json.dumps(full_document))
    document["samples"] = sorted(
        samples,
        key=coverage._probe_sample_sort_key,  # pyright: ignore[reportPrivateUsage]
    )
    document["network_requests_made"] = len(document["samples"])
    document["samples_skipped_due_to_request_budget"] = len(
        coverage._DEFAULT_PROBE_PLAN  # pyright: ignore[reportPrivateUsage]
    ) - len(document["samples"])
    document["derived_depth"] = coverage._derive_probe_depth(  # pyright: ignore[reportPrivateUsage]
        document["samples"]
    )
    return document


def _probe_sample(
    document: dict[str, object], source_id: str, label: str
) -> dict[str, object]:
    for sample in document["samples"]:  # type: ignore[union-attr]
        if sample["source_id"] == source_id and (
            sample.get("session") == label
            or f"{sample.get('window_start')}..{sample.get('window_end')}" == label
        ):
            return sample  # type: ignore[return-value]
    raise AssertionError((source_id, label))


def test_archive_depth_probe_offline_fake_records_measured_outcomes_and_caution(
    tmp_path: Path,
) -> None:
    document, fetch, sleeps = _run_fake_probe()
    assert document["schema"] == coverage.ORTHOGONAL_ARCHIVE_DEPTH_PROBE_SCHEMA
    assert str(document["probed_at_ist"]) == "2027-01-01T16:30:00+05:30"
    assert document["max_requests"] == 24
    assert document["network_requests_made"] == 21
    assert document["samples_skipped_due_to_request_budget"] == 0
    assert len(fetch.calls) == 21
    assert len(sleeps) == 20
    assert all(delay == 1.0 for delay in sleeps)
    assert all(
        timeout == 20.0 and max_bytes == 8 * 1024 * 1024
        for _, timeout, max_bytes in fetch.calls
    )
    samples = document["samples"]
    assert isinstance(samples, list)
    sort_keys = [
        (
            sample["source_id"],
            sample.get("session")
            or f"{sample.get('window_start')}..{sample.get('window_end')}",
        )
        for sample in samples
    ]
    assert sort_keys == sorted(sort_keys)
    assert len(set(sort_keys)) == 21
    for sample in samples:
        assert set(sample) <= {
            "source_id",
            "session",
            "window_start",
            "window_end",
            "url",
            "http_status",
            "outcome",
            "row_count",
            "byte_count",
            "response_sha256",
            "reason_code",
        }
        assert isinstance(sample["response_sha256"], str)
        assert len(sample["response_sha256"]) == 64
    sec = _probe_sample(document, "nse-sec-bhavdata-full", "2015-07-01")
    assert sec["outcome"] == "NOT_FOUND"
    assert sec["http_status"] == 404
    assert sec["row_count"] == 0
    sec_late = _probe_sample(document, "nse-sec-bhavdata-full", "2019-10-01")
    assert sec_late["outcome"] == "AVAILABLE_PARSED"
    assert sec_late["http_status"] == 200
    assert sec_late["row_count"] == 2
    mto_early = _probe_sample(document, "nse-mto-delivery", "2015-01-05")
    assert mto_early["outcome"] == "AVAILABLE_PARSED"
    assert mto_early["row_count"] == 2
    vix = _probe_sample(document, "nse-india-vix", "2015-07-01")
    assert vix["outcome"] == "AVAILABLE_PARSED"
    assert vix["row_count"] == 1
    usd_hist = _probe_sample(document, "usd-inr-reference", "2015-01-01..2015-01-16")
    assert usd_hist["outcome"] == "AVAILABLE_PARSED"
    assert usd_hist["row_count"] == 2
    usd_recent = _probe_sample(document, "usd-inr-reference", "2026-12-20..2026-12-31")
    assert usd_recent["outcome"] == "UNAVAILABLE"
    assert usd_recent["row_count"] == 0
    assert usd_recent["reason_code"] == "FX_NO_VALID_OBSERVATIONS_IN_WINDOW"
    derived = document["derived_depth"]
    assert isinstance(derived, dict)
    sec_derived = derived["nse-sec-bhavdata-full"]
    assert sec_derived["outcome_counts"]["AVAILABLE_PARSED"] == 5
    assert sec_derived["outcome_counts"]["NOT_FOUND"] == 4
    assert sec_derived["earliest_available_sample"] == "2019-10-01"
    assert sec_derived["latest_available_sample"] == "2026-12-29"
    assert sec_derived["boundary"] == {
        "kind": "between_last_404_sample_and_first_200_sample",
        "last_not_found_sample": "2019-09-02",
        "first_available_sample": "2019-10-01",
    }
    assert sec_derived["caution"] == coverage.SPARSE_SAMPLES_CAUTION
    assert all(
        entry["caution"] == coverage.SPARSE_SAMPLES_CAUTION
        for entry in derived.values()
    )
    serialized = json.dumps(document, sort_keys=True)
    for forbidden in ("SECURITY", "SYMBOL", "observation_date", "not found"):
        assert forbidden not in serialized
    summary = _probe_summary_file(tmp_path, document)
    report = coverage.build_orthogonal_coverage_report(
        tmp_path / "missing-store",
        as_of_ist=_PROBE_AS_OF,
        storage_root_label="APPROVED_DATA_ROOT_NO_ORTHOGONAL_STORE",
        probe_summary_path=summary,
    )
    assert report["archive_depth_probe"]["present"] is True
    assert (
        report["archive_depth_probe"]["input_sha256"]
        == hashlib.sha256(summary.read_bytes()).hexdigest()
    )


def test_archive_depth_probe_outcome_taxonomy_bounds_and_budget() -> None:
    sec_samples = [
        sample
        for sample in coverage._DEFAULT_PROBE_PLAN
        if sample.source is CollectionSource.NSE_SEC_BHAVDATA_FULL
    ]
    overrides = {
        sec_samples[0].url: (403, "text/html", b"forbidden"),
        sec_samples[1].url: (429, "text/plain", b"slow down"),
        sec_samples[2].url: (
            200,
            "text/html",
            b"<html><body>captcha challenge</body></html>",
        ),
        sec_samples[3].url: (200, "text/csv", b"bad,header\nonly,one\n"),
        sec_samples[5].url: (302, "text/html", b"redirect body"),
        sec_samples[6].url: (204, "text/plain", b""),
    }
    errors = {
        sec_samples[4].url: coverage.HttpFetchError("TRANSPORT_TIMEOUT"),
        sec_samples[7].url: TimeoutError("timed out"),
        sec_samples[8].url: coverage.HttpFetchError("RESPONSE_TOO_LARGE"),
    }
    document, fetch, sleeps = _run_fake_probe(
        overrides=overrides,
        errors=errors,
        max_requests=9,
    )
    assert document["network_requests_made"] == 9
    assert document["samples_skipped_due_to_request_budget"] == 12
    assert len(fetch.calls) == 9
    assert len(sleeps) == 8
    samples = {
        sample["session"]: sample
        for sample in document["samples"]
        if sample["source_id"] == "nse-sec-bhavdata-full"
    }
    assert samples["2015-07-01"]["outcome"] == "BLOCKED_UPSTREAM"
    assert samples["2015-07-01"]["reason_code"] == "HTTP_403"
    assert samples["2018-01-02"]["outcome"] == "BLOCKED_UPSTREAM"
    assert samples["2018-01-02"]["reason_code"] == "HTTP_429"
    assert samples["2019-06-03"]["outcome"] == "BLOCKED_UPSTREAM"
    assert samples["2019-06-03"]["reason_code"] == "HTML_CHALLENGE"
    assert samples["2019-09-02"]["outcome"] == "MALFORMED"
    assert samples["2019-10-01"]["outcome"] == "TRANSPORT_ERROR"
    assert samples["2019-10-01"]["http_status"] is None
    assert samples["2019-10-01"]["response_sha256"] is None
    assert samples["2019-10-01"]["reason_code"] == "TRANSPORT_TIMEOUT"
    assert samples["2019-11-01"]["outcome"] == "BLOCKED_UPSTREAM"
    assert samples["2019-11-01"]["http_status"] == 302
    assert samples["2019-11-01"]["reason_code"] == ("HTTP_REDIRECT_NOT_FOLLOWED")
    assert samples["2019-12-02"]["outcome"] == "UNAVAILABLE"
    assert samples["2019-12-02"]["reason_code"] == "HTTP_204"
    assert samples["2020-03-02"]["outcome"] == "TRANSPORT_ERROR"
    assert samples["2020-03-02"]["reason_code"] == "TRANSPORT_TIMEOUT"
    assert samples["2026-12-29"]["outcome"] == "MALFORMED"
    assert samples["2026-12-29"]["reason_code"] == "RESPONSE_TOO_LARGE"
    assert (
        coverage._NoRedirectHandler().redirect_request(
            None, None, 302, "Found", None, "https://example.invalid/"
        )
        is None
    )
    for kwargs in (
        {"max_requests": 0},
        {"max_requests": 25},
        {"spacing_seconds": 0.5},
        {"spacing_seconds": 0.99},
        {"timeout_seconds": 20.5},
        {"max_bytes": 8 * 1024 * 1024 + 1},
    ):
        with pytest.raises(coverage.OrthogonalCoverageError):
            coverage.run_archive_depth_probe(
                fetch=_FakeProbeFetch(),
                clock=lambda: _PROBE_CLOCK,
                sleep=lambda _delay: None,
                **kwargs,
            )
    with pytest.raises(coverage.OrthogonalCoverageError):
        coverage.run_archive_depth_probe(
            fetch=_FakeProbeFetch(),
            clock=lambda: datetime(2027, 1, 1, 16, 30),
            sleep=lambda _delay: None,
        )


@pytest.mark.parametrize(
    ("source", "url", "session", "window"),
    [
        (
            CollectionSource.NSE_SEC_BHAVDATA_FULL,
            collectors._source_url(
                CollectionSource.NSE_SEC_BHAVDATA_FULL, date(2026, 12, 29)
            ),
            date(2026, 12, 29),
            None,
        ),
        (
            CollectionSource.USD_INR_REFERENCE,
            "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXINUS&cosd=2015-01-01&coed=2015-01-16",
            None,
            (date(2015, 1, 1), date(2015, 1, 16)),
        ),
        (
            CollectionSource.BRENT_CRUDE,
            "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DCOILBRENTEU",
            None,
            None,
        ),
    ],
)
def test_probe_url_allowlist_accepts_only_canonical_official_urls(
    source: CollectionSource,
    url: str,
    session: date | None,
    window: tuple[date, date] | None,
) -> None:
    validated = coverage._validate_probe_sample_url(
        source,
        url,
        session=session,
        window_start=None if window is None else window[0],
        window_end=None if window is None else window[1],
    )
    assert validated == url


@pytest.mark.parametrize(
    ("source", "bad_url", "session"),
    [
        (
            CollectionSource.NSE_SEC_BHAVDATA_FULL,
            "http://nsearchives.nseindia.com/products/content/sec_bhavdata_full_29122026.csv",
            date(2026, 12, 29),
        ),
        (
            CollectionSource.NSE_SEC_BHAVDATA_FULL,
            "https://example.invalid/products/content/sec_bhavdata_full_29122026.csv",
            date(2026, 12, 29),
        ),
        (
            CollectionSource.NSE_SEC_BHAVDATA_FULL,
            "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_28122026.csv",
            date(2026, 12, 29),
        ),
        (
            CollectionSource.NSE_SEC_BHAVDATA_FULL,
            f"https://{_SIMPLE_USERINFO}@nsearchives.nseindia.com/products/content/sec_bhavdata_full_29122026.csv",
            date(2026, 12, 29),
        ),
        (
            CollectionSource.USD_INR_REFERENCE,
            "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DCOILBRENTEU",
            None,
        ),
        (
            CollectionSource.USD_INR_REFERENCE,
            "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXINUS&foo=bar",
            None,
        ),
        (
            CollectionSource.USD_INR_REFERENCE,
            "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXINUS&cosd=2026-02-30",
            None,
        ),
        (
            CollectionSource.USD_INR_REFERENCE,
            "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXINUS&cosd=2015-01-16&coed=2015-01-01",
            None,
        ),
        (
            CollectionSource.BRENT_CRUDE,
            "https://example.invalid/graph/fredgraph.csv?id=DCOILBRENTEU",
            None,
        ),
    ],
)
def test_probe_url_allowlist_rejects_non_official_or_malformed_urls(
    source: CollectionSource, bad_url: str, session: date | None
) -> None:
    with pytest.raises(coverage.OrthogonalCoverageError):
        coverage._validate_probe_sample_url(source, bad_url, session=session)


def test_probe_cli_requires_opt_in_bounds_output_outside_store_and_writes_receipt(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_network(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("network fetch must not run")

    monkeypatch.setattr(coverage, "_ProbeHttpFetch", fail_if_network)
    output = tmp_path / "probe.json"
    assert coverage.main(["probe", "--output", str(output)]) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "NETWORK_OPT_IN_REQUIRED"
    assert not output.exists()

    for bad_value in ("0", "25"):
        assert (
            coverage.main(
                [
                    "probe",
                    "--allow-network",
                    "--max-requests",
                    bad_value,
                    "--output",
                    str(output),
                ]
            )
            == 2
        )
        assert json.loads(capsys.readouterr().out)["error"] == ("INVALID_MAX_REQUESTS")
        assert not output.exists()

    store = tmp_path / "standin-store"
    store.mkdir()
    inside = store / "probe.json"
    assert (
        coverage.main(
            [
                "probe",
                "--allow-network",
                "--storage-root",
                str(store),
                "--output",
                str(inside),
            ]
        )
        == 2
    )
    assert json.loads(capsys.readouterr().out)["error"] == (
        "OUTPUT_INSIDE_STORAGE_ROOT"
    )
    assert not inside.exists()

    assert coverage.main(["probe", "--allow-network"]) == 2
    assert json.loads(capsys.readouterr().out)["error"] == ("INVALID_CLI_ARGUMENTS")

    fake_fetch = _FakeProbeFetch()
    monkeypatch.setattr(coverage, "_ProbeHttpFetch", lambda: fake_fetch)
    monkeypatch.setattr(coverage.time, "sleep", lambda _delay: None)
    code = coverage.main(
        [
            "probe",
            "--allow-network",
            "--max-requests",
            "2",
            "--output",
            str(output),
        ]
    )
    assert code == 0
    printed = capsys.readouterr().out
    written = json.loads(output.read_text(encoding="utf-8"))
    assert written == json.loads(printed)
    assert written["network_requests_made"] == 2
    assert written["samples_skipped_due_to_request_budget"] == 19
    assert str(tmp_path) not in output.read_text(encoding="utf-8")
    assert len(fake_fetch.calls) == 2


def test_probe_report_integration_measured_depth_terms_and_markdown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    document, _, _ = _run_fake_probe()
    summary = _probe_summary_file(tmp_path, document)
    store = tmp_path / "missing-store"
    report = coverage.build_orthogonal_coverage_report(
        store,
        as_of_ist=_PROBE_AS_OF,
        generated_at_ist=_PROBE_AS_OF,
        storage_root_label="APPROVED_DATA_ROOT_NO_ORTHOGONAL_STORE",
        probe_summary_path=summary,
    )
    assert report["scope"]["issue_636_disposition"] == (coverage.ISSUE_636_DISPOSITION)
    assert report["scope"]["strategy_test_preregistration_allowed"] is False
    assert report["data_readiness"]["data_ready"] is False
    assert report["data_readiness"]["issue_636_close_on_pr_merge"] is True
    assert report["data_readiness"]["delivery_01_tracked_on_open_issues"] == [
        "#654",
        "#638",
    ]
    assert report["delivery_01_readiness"]["gate_status"] == "NOT_MET"
    assert report["delivery_01_readiness"]["gate_reason"] == (
        "INSUFFICIENT_PERSISTED_PROSPECTIVE_HISTORY"
    )
    assert report["delivery_01_readiness"]["historical_archive_depth"] != (
        "UNKNOWN_NOT_PROBED"
    )
    assert report["delivery_01_readiness"]["historical_backtest_claim_allowed"] is False
    sources = report["sources"]
    for source in collectors.SOURCE_ORDER:
        source_report = sources[source.value]
        assert source_report["historical_depth"]["status"] != "UNKNOWN_NOT_PROBED"
        assert source_report["source_terms_note"]
        assert source_report["terms_url"] in {
            "https://www.nseindia.com/terms-of-use",
            "https://fred.stlouisfed.org/docs/api/terms_of_use.html",
        }
        assert (
            source_report["historical_depth"]["historical_backtest_claim_allowed"]
            is False
        )
    sec = sources["nse-sec-bhavdata-full"]
    assert sec["historical_depth"]["status"] == (
        "PARTIAL_ARCHIVE_DEPTH_DEFERRED_DATA_GAP_PRE_BOUNDARY"
    )
    assert sec["historical_depth"]["probe_evidence"]["outcome_counts"] == {
        "AVAILABLE_PARSED": 5,
        "NOT_FOUND": 4,
        "UNAVAILABLE": 0,
        "BLOCKED_UPSTREAM": 0,
        "MALFORMED": 0,
        "TRANSPORT_ERROR": 0,
    }
    assert (
        "between_last_404_sample_and_first_200_sample"
        in (sec["historical_depth"]["evidence"])
    )
    sec_limitations = " ".join(sec["known_limitations"])
    assert "full 2015-2026 historical backtest is blocked" in sec_limitations
    assert "cross-check only where both layouts exist" in sec_limitations
    assert "between_last_404_sample_and_first_200_sample" in sec_limitations
    mto = sources["nse-mto-delivery"]
    assert mto["historical_depth"]["status"] == (
        "ARCHIVE_AVAILABLE_SAMPLED_PROSPECTIVE_CUTOFF_CAVEATS"
    )
    mto_limitations = " ".join(mto["known_limitations"])
    assert "cross-check against sec_bhavdata_full" in mto_limitations
    assert "common exchange origin" in mto_limitations
    assert "day t MTO" in mto_limitations
    assert "t-1" in mto_limitations
    assert "NOT contemporaneous capture receipts" in mto_limitations
    vix = sources["nse-india-vix"]
    assert vix["historical_depth"]["status"] == (
        "ARCHIVE_AVAILABLE_SAMPLED_SESSION_ALIGNMENT_REQUIRED"
    )
    vix_limitations = " ".join(vix["known_limitations"])
    assert "session/holiday calendar alignment" in vix_limitations
    assert "retrospective archive" in vix_limitations
    for source_id in ("usd-inr-reference", "brent-crude"):
        source_report = sources[source_id]
        depth = source_report["historical_depth"]
        assert depth["status"] == "ARCHIVE_ROWS_AVAILABLE_LATEST_VINTAGE_ONLY_NO_ALFRED"
        assert depth["prospective_only"] is True
        assert depth["deferred_data_gap"] is True
        assert depth["latest_vintage_only_no_alfred"] is True
        assert depth["recent_window"]["available_at_probe_time"] is False
        assert depth["recent_window"]["status"] == "NO_PARSED_ROWS_AT_PROBE_TIME"
        assert depth["recent_window"]["row_count"] == 0
        limitations = " ".join(source_report["known_limitations"])
        assert "DEFERRED_DATA_GAP" in limitations
        assert "ALFRED" in limitations
        assert "missing observation dates" in limitations
        assert "never infer" in limitations or "never imply" in limitations
    for source_id in (
        "nse-announcements",
        "nse-board-meetings",
        "nse-fii-dii-flows",
    ):
        status = sources[source_id]["historical_depth"]["status"]
        assert status == "PROSPECTIVE_SNAPSHOT_ONLY_DEFERRED_DATA_GAP"
        assert sources[source_id]["historical_depth"]["prospective_only"] is True
    top_limitations = " ".join(report["limitations"])
    assert coverage.SPARSE_SAMPLES_CAUTION in top_limitations
    assert "usd-inr-reference recent FRED probe window" in top_limitations
    assert "available_at_probe_time=false" in top_limitations
    markdown = coverage.render_markdown_report(report)
    assert "## Archive depth probe" in markdown
    assert "`AVAILABLE_PARSED`" in markdown
    assert "`NOT_FOUND`" in markdown
    assert "`PARTIAL_ARCHIVE_DEPTH_DEFERRED_DATA_GAP_PRE_BOUNDARY`" in markdown
    assert "## Source terms notes" in markdown
    assert coverage.ISSUE_636_DISPOSITION in markdown
    assert str(tmp_path) not in markdown
    first_json = json.dumps(report, sort_keys=True, ensure_ascii=True)
    again = coverage.build_orthogonal_coverage_report(
        store,
        as_of_ist=_PROBE_AS_OF,
        generated_at_ist=_PROBE_AS_OF,
        storage_root_label="APPROVED_DATA_ROOT_NO_ORTHOGONAL_STORE",
        probe_summary_path=summary,
    )
    assert json.dumps(again, sort_keys=True, ensure_ascii=True) == first_json
    assert coverage.render_markdown_report(again) == markdown
    code = coverage.main(
        [
            "--storage-root",
            str(store),
            "--as-of",
            _PROBE_AS_OF.isoformat(),
            "--generated-at",
            _PROBE_AS_OF.isoformat(),
            "--storage-root-label",
            "APPROVED_DATA_ROOT_NO_ORTHOGONAL_STORE",
            "--probe-summary",
            str(summary),
            "--format",
            "json",
        ]
    )
    assert code == 0
    cli_output = capsys.readouterr().out
    assert json.loads(cli_output) == report
    assert (
        coverage.main(
            [
                "--storage-root",
                str(store),
                "--as-of",
                _PROBE_AS_OF.isoformat(),
                "--generated-at",
                _PROBE_AS_OF.isoformat(),
                "--storage-root-label",
                "APPROVED_DATA_ROOT_NO_ORTHOGONAL_STORE",
                "--probe-summary",
                str(summary),
                "--format",
                "json",
            ]
        )
        == 0
    )
    assert capsys.readouterr().out == cli_output
    assert str(tmp_path) not in cli_output
    generated_report = coverage.build_orthogonal_coverage_report(
        store,
        as_of_ist=_PROBE_AS_OF + timedelta(hours=2),
        generated_at_ist=_PROBE_AS_OF,
        storage_root_label="EXPLICIT_GENERATED_AT",
    )
    assert generated_report["generated_at_ist"] == _PROBE_AS_OF.isoformat()
    assert (
        generated_report["as_of_report_time_ist"]
        == (_PROBE_AS_OF + timedelta(hours=2)).isoformat()
    )
    default_generated = coverage.build_orthogonal_coverage_report(
        store,
        as_of_ist=_PROBE_AS_OF,
        storage_root_label="DEFAULT_GENERATED_AT",
    )
    assert default_generated["generated_at_ist"] == _PROBE_AS_OF.isoformat()


def test_probe_report_recent_fred_window_availability_is_measured_not_hardcoded(
    tmp_path: Path,
) -> None:
    document, _, _ = _run_fake_probe(recent_fred_available=True)
    summary = _probe_summary_file(tmp_path, document)
    report = coverage.build_orthogonal_coverage_report(
        tmp_path / "missing-store",
        as_of_ist=_PROBE_AS_OF,
        storage_root_label="APPROVED_DATA_ROOT_NO_ORTHOGONAL_STORE",
        probe_summary_path=summary,
    )
    for source_id in ("usd-inr-reference", "brent-crude"):
        recent = report["sources"][source_id]["historical_depth"]["recent_window"]
        assert recent["available_at_probe_time"] is True
        assert recent["status"] == "AVAILABLE_PARSED_ROWS_AT_PROBE_TIME"
        assert recent["row_count"] == 2
    top_limitations = " ".join(report["limitations"])
    assert "available_at_probe_time=true" in top_limitations


def test_probe_summary_validation_fails_closed_on_malformed_inputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    document, _, _ = _run_fake_probe()
    base = json.loads(json.dumps(document))
    mutations: list[object] = []
    bad = json.loads(json.dumps(base))
    bad["schema"] = "wrong@v1"
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    bad["probed_at_ist"] = "2027-01-01T16:30:00Z"
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    bad["max_requests"] = 25
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    bad["network_requests_made"] = 99
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    bad["samples"] = list(reversed(bad["samples"]))
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    bad["samples"].append(json.loads(json.dumps(bad["samples"][0])))
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    bad["samples"][0]["url"] = "https://example.invalid/archive.csv"
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    bad["samples"][0]["raw_body"] = "raw body that must not be echoed"
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    not_found_index = next(
        index
        for index, sample in enumerate(bad["samples"])
        if sample["outcome"] == "NOT_FOUND"
    )
    bad["samples"][not_found_index]["row_count"] = 1
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    bad["samples"][0]["response_sha256"] = "not-a-sha"
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    bad["samples"][0]["byte_count"] = 0
    bad["samples"][0]["response_sha256"] = None
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    index = next(
        index
        for index, sample in enumerate(bad["samples"])
        if sample["outcome"] == "AVAILABLE_PARSED"
    )
    bad["samples"][index]["row_count"] = 0
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    bad["derived_depth"]["nse-sec-bhavdata-full"]["caution"] = "WRONG"
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    bad["derived_depth"]["nse-sec-bhavdata-full"]["earliest_available_sample"] = (
        "2015-07-01"
    )
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    bad["derived_depth"]["nse-sec-bhavdata-full"]["extra"] = "unexpected"
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    bad["unexpected_top_level"] = "x"
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    bad["samples"][0]["http_status"] = None
    mutations.append(bad)
    for bad_skipped in (1, -1, 22):
        bad = json.loads(json.dumps(base))
        bad["samples_skipped_due_to_request_budget"] = bad_skipped
        mutations.append(bad)
    bad = json.loads(json.dumps(base))
    not_found_index = next(
        index
        for index, sample in enumerate(bad["samples"])
        if sample["outcome"] == "NOT_FOUND"
    )
    bad["samples"][not_found_index]["outcome"] = "UNAVAILABLE"
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    available_index = next(
        index
        for index, sample in enumerate(bad["samples"])
        if sample["outcome"] == "AVAILABLE_PARSED"
    )
    bad["samples"][available_index]["reason_code"] = "HTTP_404"
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    not_found_index = next(
        index
        for index, sample in enumerate(bad["samples"])
        if sample["outcome"] == "NOT_FOUND"
    )
    bad["samples"][not_found_index]["reason_code"] = "PARSED"
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    not_found_index = next(
        index
        for index, sample in enumerate(bad["samples"])
        if sample["outcome"] == "NOT_FOUND"
    )
    bad["samples"][not_found_index]["outcome"] = "BLOCKED_UPSTREAM"
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    available_index = next(
        index
        for index, sample in enumerate(bad["samples"])
        if sample["outcome"] == "AVAILABLE_PARSED"
    )
    bad["samples"][available_index]["outcome"] = "UNAVAILABLE"
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    available_index = next(
        index
        for index, sample in enumerate(bad["samples"])
        if sample["outcome"] == "AVAILABLE_PARSED"
    )
    bad["samples"][available_index]["outcome"] = "MALFORMED"
    bad["samples"][available_index]["reason_code"] = "PARSED"
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    fred_index = next(
        index
        for index, sample in enumerate(bad["samples"])
        if sample["source_id"] == "brent-crude"
        and sample.get("window_start") == "2015-01-01"
    )
    bad["samples"][fred_index]["url"] = (
        "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DCOILBRENTEU"
    )
    mutations.append(bad)
    bad = json.loads(json.dumps(base))
    fred_index = next(
        index
        for index, sample in enumerate(bad["samples"])
        if sample["source_id"] == "brent-crude"
        and sample.get("window_start") == "2015-01-01"
    )
    bad["samples"][fred_index]["url"] = (
        "https://fred.stlouisfed.org/graph/fredgraph.csv?"
        "id=DCOILBRENTEU&cosd=2026-12-20&coed=2026-12-31"
    )
    mutations.append(bad)
    for index, bad_document in enumerate(mutations):
        path = _probe_summary_file(tmp_path, bad_document, f"bad-{index}.json")
        with pytest.raises(coverage.OrthogonalCoverageError):
            coverage.build_orthogonal_coverage_report(
                tmp_path / "missing-store",
                as_of_ist=_PROBE_AS_OF,
                storage_root_label="VALIDATION_FAIL_CLOSED",
                probe_summary_path=path,
            )
    bad_path = _probe_summary_file(tmp_path, mutations[0], "bad-cli.json")
    assert (
        coverage.main(
            [
                "--storage-root",
                str(tmp_path / "missing-store"),
                "--as-of",
                _PROBE_AS_OF.isoformat(),
                "--storage-root-label",
                "VALIDATION_FAIL_CLOSED",
                "--probe-summary",
                str(bad_path),
            ]
        )
        == 2
    )
    error_output = capsys.readouterr().out
    assert json.loads(error_output) == {
        "error": "COVERAGE_REPORT_INVALID",
        "status": "ERROR",
    }
    assert str(tmp_path) not in error_output
    assert (
        coverage.main(
            [
                "--storage-root",
                str(tmp_path / "missing-store"),
                "--as-of",
                _PROBE_AS_OF.isoformat(),
                "--storage-root-label",
                "VALIDATION_FAIL_CLOSED",
                "--probe-summary",
                str(tmp_path / "missing-probe.json"),
            ]
        )
        == 2
    )


def test_verify_mode_and_helper_verify_store_and_fail_closed_without_paths(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_network(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("verify must not touch the network")

    monkeypatch.setattr(coverage, "_ProbeHttpFetch", fail_if_network)
    store = tmp_path / "verify-store"
    _collect(store)
    result = coverage.verify_coverage_store(store, root_label="VERIFY_STORE")
    assert result["status"] == "VERIFIED"
    assert result["error_code"] is None
    assert result["root_label"] == "VERIFY_STORE"
    assert result["coverage_manifest_count"] == 1
    assert result["verified_coverage_snapshot_count"] == 1
    assert result["distinct_session_count"] == 1
    assert result["verified_receipt_count"] == 8
    assert result["verified_source_artifact_count"] == 8
    assert result["verified_raw_blob_count"] == 9
    assert (
        coverage.main(
            ["verify", "--storage-root", str(store), "--root-label", "VERIFY_STORE"]
        )
        == 0
    )
    first_out = capsys.readouterr().out
    assert json.loads(first_out) == result
    assert str(tmp_path) not in first_out
    assert (
        coverage.main(
            ["verify", "--storage-root", str(store), "--root-label", "VERIFY_STORE"]
        )
        == 0
    )
    assert capsys.readouterr().out == first_out

    empty = tmp_path / "empty-verify-store"
    empty.mkdir()
    empty_result = coverage.verify_coverage_store(empty, root_label="EMPTY_VERIFY")
    assert empty_result["status"] == "VERIFIED"
    assert empty_result["coverage_manifest_count"] == 0

    missing_result = coverage.verify_coverage_store(
        tmp_path / "missing-verify-store", root_label="MISSING_VERIFY"
    )
    assert missing_result["status"] == "VERIFICATION_FAILED"
    assert missing_result["error_code"] == "STORAGE_ROOT_MISSING"
    assert (
        coverage.main(
            [
                "verify",
                "--storage-root",
                str(tmp_path / "missing-verify-store"),
                "--root-label",
                "MISSING_VERIFY",
            ]
        )
        == 1
    )
    assert json.loads(capsys.readouterr().out)["status"] == "VERIFICATION_FAILED"

    raw_files = sorted((store / "raw").iterdir())
    assert raw_files
    tamper_path = raw_files[0]
    tamper_path.write_bytes(tamper_path.read_bytes() + b"tamper")
    failed = coverage.verify_coverage_store(store, root_label="VERIFY_STORE")
    assert failed["status"] == "VERIFICATION_FAILED"
    assert failed["error_code"] == "RAW_BLOB_DIGEST_MISMATCH"
    assert (
        coverage.main(
            ["verify", "--storage-root", str(store), "--root-label", "VERIFY_STORE"]
        )
        == 1
    )
    failed_out = capsys.readouterr().out
    assert json.loads(failed_out) == failed
    assert str(tmp_path) not in failed_out

    assert coverage.main(["verify"]) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "INVALID_CLI_ARGUMENTS"
    assert (
        coverage.main(
            [
                "verify",
                "--storage-root",
                str(tmp_path / "empty-verify-store"),
                "--root-label",
                "../private",
            ]
        )
        == 2
    )
    assert json.loads(capsys.readouterr().out)["error"] == "INVALID_CLI_ARGUMENTS"


def test_read_coverage_as_of_never_leaks_later_retry_and_honors_exact_cutoff(
    tmp_path: Path,
) -> None:
    source = CollectionSource.NSE_SEC_BHAVDATA_FULL
    url = collectors._source_url(source, _SESSION)
    t1 = datetime(2026, 12, 28, 17, 0, tzinfo=IST)
    t2 = t1 + timedelta(minutes=10)
    store = tmp_path / "retry-store"
    _collect(
        store,
        session=_SESSION,
        responses={url: (404, "text/html", b"not found")},
        clock=t1,
        sources=[source],
    )
    _collect(
        store,
        session=_SESSION,
        responses=_happy_responses(),
        clock=t2,
        sources=[source],
    )
    cutoff = t1 + timedelta(minutes=5)
    as_of_doc = coverage.read_coverage_as_of(store, cutoff, root_label="AS_OF_RETRY")
    assert as_of_doc["schema"] == coverage.ORTHOGONAL_COVERAGE_AS_OF_SCHEMA
    assert as_of_doc["root_label"] == "AS_OF_RETRY"
    assert as_of_doc["verified_manifest_count"] == 2
    assert as_of_doc["visible_manifest_count"] == 1
    assert as_of_doc["hidden_later_manifest_count"] == 1
    sec_as_of = as_of_doc["sources"][source.value]
    assert sec_as_of["latest_visible_receipt"]["status"] == "UNAVAILABLE"
    assert sec_as_of["visible_session_count"] == 1
    assert "COLLECTED" not in json.dumps(sec_as_of, sort_keys=True)
    assert json.dumps(
        coverage.read_coverage_as_of(store, cutoff, root_label="AS_OF_RETRY"),
        sort_keys=True,
    ) == json.dumps(as_of_doc, sort_keys=True)
    assert (
        coverage.read_coverage_as_of(store, t2, root_label="AS_OF_RETRY")["sources"][
            "nse-sec-bhavdata-full"
        ]["latest_visible_receipt"]["status"]
        == "COLLECTED"
    )
    report_at_cutoff = coverage.build_orthogonal_coverage_report(
        store,
        as_of_ist=cutoff,
        storage_root_label="REPORT_CUTOFF_RETRY",
    )
    session_doc = report_at_cutoff["persisted_store"]["sessions"][0]
    sec_session = session_doc["sources"]["nse-sec-bhavdata-full"]
    assert sec_session["status"] == "UNAVAILABLE"
    assert sec_session["latest_inventory_receipt"]["status"] == "COLLECTED"
    assert (
        report_at_cutoff["persisted_store"]["latest_inventory"]["sources"][
            "nse-sec-bhavdata-full"
        ]["latest_receipt"]["status"]
        == "COLLECTED"
    )
    report_later = coverage.build_orthogonal_coverage_report(
        store,
        as_of_ist=t2 + timedelta(minutes=1),
        storage_root_label="REPORT_LATEST_RETRY",
    )
    assert (
        report_later["persisted_store"]["sessions"][0]["sources"][
            "nse-sec-bhavdata-full"
        ]["status"]
        == "COLLECTED"
    )

    micro_store = tmp_path / "micro-cutoff-store"
    exact_t = datetime(2026, 12, 28, 18, 0, tzinfo=IST)
    _collect(
        micro_store,
        session=_SESSION,
        responses={url: (404, "text/html", b"not found")},
        clock=exact_t,
        sources=[source],
    )
    _collect(
        micro_store,
        session=_SESSION,
        responses=_happy_responses(),
        clock=exact_t + timedelta(microseconds=1),
        sources=[source],
    )
    exact_doc = coverage.read_coverage_as_of(micro_store, exact_t)
    assert exact_doc["visible_manifest_count"] == 1
    assert exact_doc["hidden_later_manifest_count"] == 1
    assert (
        exact_doc["sources"][source.value]["latest_visible_receipt"]["status"]
        == "UNAVAILABLE"
    )
    before_doc = coverage.read_coverage_as_of(
        micro_store, exact_t - timedelta(microseconds=1)
    )
    assert before_doc["visible_manifest_count"] == 0
    assert before_doc["sources"][source.value]["latest_visible_receipt"] is None
    after_doc = coverage.read_coverage_as_of(
        micro_store, exact_t + timedelta(microseconds=1)
    )
    assert after_doc["visible_manifest_count"] == 2
    assert (
        after_doc["sources"][source.value]["latest_visible_receipt"]["status"]
        == "COLLECTED"
    )


def test_duplicate_non_dry_run_bundle_collection_is_idempotent_and_verified(
    tmp_path: Path,
) -> None:
    store = tmp_path / "idempotent-store"
    fetch = _FakeFetch(_happy_responses())
    sleeps: list[float] = []
    first_bundle = collectors.collect_daily_orthogonal_bundle(
        store,
        session=_SESSION,
        fetch=fetch,
        clock=lambda: _OBSERVED,
        sleep=sleeps.append,
    )

    def snapshot_files() -> dict[str, tuple[int, int, str]]:
        return {
            path.relative_to(store).as_posix(): (
                path.stat().st_mode & 0o777,
                path.stat().st_size,
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
            for path in sorted(store.rglob("*"))
            if path.is_file()
        }

    before = snapshot_files()
    first_paths = [
        result.receipt.artifact_manifest_path for result in first_bundle.results
    ]
    second_bundle = collectors.collect_daily_orthogonal_bundle(
        store,
        session=_SESSION,
        fetch=fetch,
        clock=lambda: _OBSERVED,
        sleep=sleeps.append,
    )
    after = snapshot_files()
    assert after == before
    assert len(sleeps) == 14
    assert [
        result.receipt.artifact_manifest_path for result in second_bundle.results
    ] == first_paths
    assert all(path is not None for path in first_paths)
    verification = coverage.verify_coverage_store(store, root_label="IDEMPOTENT_STORE")
    assert verification["status"] == "VERIFIED"
    assert verification["coverage_manifest_count"] == 1
    assert verification["verified_receipt_count"] == 8
    assert (
        coverage.main(
            [
                "verify",
                "--storage-root",
                str(store),
                "--root-label",
                "IDEMPOTENT_STORE",
            ]
        )
        == 0
    )


def test_verify_fails_closed_for_artifact_conflict_blob_and_counts_only_verified(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = tmp_path / "conflict-store"
    _collect(store, clock=_OBSERVED)
    modified_csv = _sec_csv(_SESSION).replace(b",600,", b",700,")
    assert modified_csv != _sec_csv(_SESSION)
    responses = _happy_responses(_SESSION)
    responses[_URLS[CollectionSource.NSE_SEC_BHAVDATA_FULL]] = (
        200,
        "text/csv",
        modified_csv,
    )
    second_bundle = _collect(
        store,
        responses=responses,
        clock=_OBSERVED + timedelta(minutes=30),
    )
    sec_result = next(
        result
        for result in second_bundle.results
        if result.receipt.source is CollectionSource.NSE_SEC_BHAVDATA_FULL
    )
    conflict_receipt = sec_result.receipt
    assert conflict_receipt.status is CollectionStatus.MALFORMED
    assert conflict_receipt.error_code == "ARTIFACT_CONFLICT"
    assert conflict_receipt.artifact_manifest_path is None
    assert conflict_receipt.payload_sha256 is not None
    conflict_digest = conflict_receipt.payload_sha256
    assert conflict_digest == hashlib.sha256(modified_csv).hexdigest()
    conflict_blob = store / "raw" / f"sha256={conflict_digest}"
    assert not conflict_blob.exists()

    missing = coverage.verify_coverage_store(store, root_label="CONFLICT_MISSING")
    assert missing["status"] == "VERIFICATION_FAILED"
    assert missing["error_code"] == "RAW_BLOB_MISSING"
    assert missing["verified_raw_blob_count"] == 0
    assert (
        coverage.main(
            [
                "verify",
                "--storage-root",
                str(store),
                "--root-label",
                "CONFLICT_MISSING",
            ]
        )
        == 1
    )
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out) == missing
    assert str(tmp_path) not in captured.out

    conflict_blob.write_bytes(modified_csv)
    intact = coverage.verify_coverage_store(store, root_label="CONFLICT_INTACT")
    assert intact["status"] == "VERIFIED"
    actual_raw_blobs = [path for path in (store / "raw").iterdir() if path.is_file()]
    assert len(actual_raw_blobs) == 11
    assert intact["verified_raw_blob_count"] == len(actual_raw_blobs)
    assert intact["unverified_non_collected_payload_digest_count"] == 0
    assert (
        coverage.main(
            [
                "verify",
                "--storage-root",
                str(store),
                "--root-label",
                "CONFLICT_INTACT",
            ]
        )
        == 0
    )
    intact_capture = capsys.readouterr()
    assert intact_capture.err == ""
    assert json.loads(intact_capture.out) == intact

    conflict_blob.write_bytes(modified_csv + b"tampered")
    tampered = coverage.verify_coverage_store(store, root_label="CONFLICT_TAMPERED")
    assert tampered["status"] == "VERIFICATION_FAILED"
    assert tampered["error_code"] == "RAW_BLOB_DIGEST_MISMATCH"
    assert (
        coverage.main(
            [
                "verify",
                "--storage-root",
                str(store),
                "--root-label",
                "CONFLICT_TAMPERED",
            ]
        )
        == 1
    )
    tampered_capture = capsys.readouterr()
    assert tampered_capture.err == ""
    assert json.loads(tampered_capture.out)["status"] == "VERIFICATION_FAILED"

    conflict_blob.write_bytes(modified_csv)
    conflict_blob.unlink()
    deleted = coverage.verify_coverage_store(store, root_label="CONFLICT_DELETED")
    assert deleted["status"] == "VERIFICATION_FAILED"
    assert deleted["error_code"] == "RAW_BLOB_MISSING"
    assert (
        coverage.main(
            [
                "verify",
                "--storage-root",
                str(store),
                "--root-label",
                "CONFLICT_DELETED",
            ]
        )
        == 1
    )
    deleted_capture = capsys.readouterr()
    assert deleted_capture.err == ""
    assert json.loads(deleted_capture.out)["status"] == "VERIFICATION_FAILED"


def test_verify_does_not_count_missing_non_collected_failure_digest_as_blob(
    tmp_path: Path,
) -> None:
    store = tmp_path / "failure-digest-store"
    _collect(
        store,
        responses={
            _URLS[CollectionSource.NSE_SEC_BHAVDATA_FULL]: (
                404,
                "text/plain",
                b"not found",
            )
        },
        sources=[CollectionSource.NSE_SEC_BHAVDATA_FULL],
    )
    raw_blobs = [path for path in (store / "raw").iterdir() if path.is_file()]
    assert len(raw_blobs) == 1
    result = coverage.verify_coverage_store(store, root_label="FAILURE_DIGEST")
    assert result["status"] == "VERIFIED"
    assert result["verified_raw_blob_count"] == 1
    assert result["verified_raw_blob_count"] == len(raw_blobs)
    assert result["unverified_non_collected_payload_digest_count"] == 1


def test_deep_nested_json_and_cli_boundary_fail_closed_without_traceback(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    deep_store = tmp_path / "deep-json-store"
    manifest_path = (
        deep_store
        / "manifests"
        / "orthogonal-daily-coverage"
        / _SESSION.isoformat()
        / "SNAPSHOT.json"
    )
    manifest_path.parent.mkdir(parents=True)
    deep_bytes = b'{"a":' + b"[" * 2000 + b"1" + b"]" * 2000 + b"}"
    manifest_path.write_bytes(deep_bytes)

    failed = coverage.verify_coverage_store(deep_store, root_label="DEEP_JSON")
    assert failed["status"] == "VERIFICATION_FAILED"
    assert failed["error_code"] == "MALFORMED_COVERAGE_MANIFEST"
    assert (
        coverage.main(
            [
                "verify",
                "--storage-root",
                str(deep_store),
                "--root-label",
                "DEEP_JSON",
            ]
        )
        == 1
    )
    verify_capture = capsys.readouterr()
    assert verify_capture.err == ""
    verify_payload = json.loads(verify_capture.out)
    assert verify_payload["status"] == "VERIFICATION_FAILED"
    assert verify_payload["error_code"]
    assert str(tmp_path) not in verify_capture.out + verify_capture.err

    assert (
        coverage.main(
            [
                "--storage-root",
                str(deep_store),
                "--as-of",
                _PROBE_AS_OF.isoformat(),
                "--storage-root-label",
                "DEEP_JSON_REPORT",
            ]
        )
        == 2
    )
    report_capture = capsys.readouterr()
    assert report_capture.err == ""
    assert json.loads(report_capture.out) == {
        "error": "COVERAGE_REPORT_INVALID",
        "status": "ERROR",
    }
    assert str(tmp_path) not in report_capture.out + report_capture.err

    src_root = Path(coverage.__file__).resolve().parents[2]
    inherited_path = os.environ.get("PYTHONPATH", "")
    python_path = (
        f"{src_root}{os.pathsep}{inherited_path}" if inherited_path else str(src_root)
    )
    env = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": python_path,
    }
    for mode_args, expected_code in (
        (
            [
                "verify",
                "--storage-root",
                str(deep_store),
                "--root-label",
                "DEEP_JSON",
            ],
            1,
        ),
        (
            [
                "--storage-root",
                str(deep_store),
                "--as-of",
                _PROBE_AS_OF.isoformat(),
                "--storage-root-label",
                "DEEP_JSON_REPORT",
            ],
            2,
        ),
    ):
        completed = subprocess.run(  # noqa: S603 - fixed interpreter and module args
            [
                sys.executable,
                "-B",
                "-m",
                "swing_trading_ai_assistant.market_data.orthogonal_coverage",
                *mode_args,
            ],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        assert completed.returncode == expected_code
        assert completed.stderr == ""
        assert "Traceback" not in completed.stderr
        assert "/" not in completed.stderr
        assert str(tmp_path) not in completed.stdout + completed.stderr
        assert json.loads(completed.stdout)["status"] in {
            "VERIFICATION_FAILED",
            "ERROR",
        }

    def fail_probe(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError(f"unexpected private {tmp_path} traceback")

    monkeypatch.setattr(coverage, "run_archive_depth_probe", fail_probe)
    probe_output = tmp_path / "probe-out.json"
    assert (
        coverage.main(
            [
                "probe",
                "--allow-network",
                "--output",
                str(probe_output),
            ]
        )
        == 2
    )
    probe_capture = capsys.readouterr()
    assert probe_capture.err == ""
    assert json.loads(probe_capture.out) == {
        "error": "INTERNAL_OPERATION_FAILED",
        "status": "ERROR",
    }
    assert str(tmp_path) not in probe_capture.out + probe_capture.err
    assert not probe_output.exists()


@pytest.mark.parametrize(
    "error_factory",
    [
        lambda: TypeError("synthetic parser type failure"),
        lambda: decimal.Overflow("synthetic decimal overflow"),
    ],
)
def test_probe_parse_type_and_numeric_errors_map_to_malformed(
    monkeypatch: pytest.MonkeyPatch, error_factory: object
) -> None:
    sample = coverage._DEFAULT_PROBE_PLAN[0]  # pyright: ignore[reportPrivateUsage]
    assert sample.session is not None
    body = _sec_csv(sample.session)

    def fake_fetch(
        _url: str, *, timeout_seconds: float, max_bytes: int
    ) -> tuple[int, str, bytes]:
        del timeout_seconds, max_bytes
        return 200, "text/csv", body

    def fail_parser(*_args: object, **_kwargs: object) -> int:
        raise error_factory()  # type: ignore[operator]

    monkeypatch.setattr(coverage, "_parse_probe_body", fail_parser)
    result = coverage._probe_one_sample(  # pyright: ignore[reportPrivateUsage]
        sample,
        fetch=fake_fetch,
        observed=_PROBE_CLOCK,
        timeout_seconds=20.0,
        max_bytes=coverage.ARCHIVE_DEPTH_PROBE_MAX_BYTES_CAP,
    )
    assert result["outcome"] == "MALFORMED"
    assert result["reason_code"] == "MALFORMED_CSV"
    assert result["row_count"] == 0
    assert result["http_status"] == 200
    fetch = _FakeProbeFetch(overrides={sample.url: (200, "text/csv", body)})
    document = coverage.run_archive_depth_probe(
        max_requests=1,
        fetch=fetch,
        clock=lambda: _PROBE_CLOCK,
        sleep=lambda _delay: None,
    )
    assert document["samples"][0]["outcome"] == "MALFORMED"


def test_probe_output_atomic_permissions_ignore_umask_and_existing_mode(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_fetch = _FakeProbeFetch()
    monkeypatch.setattr(coverage, "_ProbeHttpFetch", lambda: fake_fetch)
    monkeypatch.setattr(coverage.time, "sleep", lambda _delay: None)
    output = tmp_path / "probe.json"
    previous_umask = os.umask(0)
    try:
        code = coverage.main(
            [
                "probe",
                "--allow-network",
                "--max-requests",
                "1",
                "--output",
                str(output),
            ]
        )
    finally:
        os.umask(previous_umask)
    assert code == 0
    capsys.readouterr()
    assert stat.S_IMODE(output.stat().st_mode) == 0o644
    output.write_bytes(b"existing-destination")
    output.chmod(0o666)
    code = coverage.main(
        [
            "probe",
            "--allow-network",
            "--max-requests",
            "1",
            "--output",
            str(output),
        ]
    )
    assert code == 0
    capsys.readouterr()
    assert stat.S_IMODE(output.stat().st_mode) == 0o644
    assert json.loads(output.read_text(encoding="utf-8"))["network_requests_made"] == 1
    assert [
        path.name
        for path in tmp_path.iterdir()
        if path.name.startswith(".orthogonal-probe-")
    ] == []


def test_probe_output_symlink_swap_inside_probe_fails_closed(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    victim = tmp_path / "victim.txt"
    victim.write_bytes(b"victim-contents")
    output = tmp_path / "probe.json"
    output.write_bytes(b"original-destination")
    document, _, _ = _run_fake_probe(max_requests=1)

    def swap_output(*, max_requests: int) -> dict[str, object]:
        assert max_requests == 1
        if output.exists() or output.is_symlink():
            output.unlink()
        output.symlink_to(victim)
        return document

    monkeypatch.setattr(coverage, "run_archive_depth_probe", swap_output)
    code = coverage.main(
        [
            "probe",
            "--allow-network",
            "--max-requests",
            "1",
            "--output",
            str(output),
        ]
    )
    assert code == 2
    captured = capsys.readouterr()
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload == {"error": "OUTPUT_CONFLICT", "status": "ERROR"}
    assert victim.read_bytes() == b"victim-contents"
    assert output.is_symlink()
    assert str(tmp_path) not in captured.out + captured.err


def test_probe_output_fsync_failure_preserves_existing_destination(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "probe.json"
    original = b"original-destination-bytes"
    output.write_bytes(original)
    fake_fetch = _FakeProbeFetch()
    monkeypatch.setattr(coverage, "_ProbeHttpFetch", lambda: fake_fetch)
    monkeypatch.setattr(coverage.time, "sleep", lambda _delay: None)

    def fail_fsync(_descriptor: int) -> None:
        raise OSError("synthetic fsync failure")

    monkeypatch.setattr(coverage.os, "fsync", fail_fsync)
    code = coverage.main(
        [
            "probe",
            "--allow-network",
            "--max-requests",
            "1",
            "--output",
            str(output),
        ]
    )
    assert code == 2
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out) == {
        "error": "OUTPUT_WRITE_FAILED",
        "status": "ERROR",
    }
    assert output.read_bytes() == original
    assert [
        path.name
        for path in tmp_path.iterdir()
        if path.name.startswith(".orthogonal-probe-")
    ] == []


def test_probe_output_rejects_symlink_destination_and_parent(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_network(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("network fetch must not run")

    monkeypatch.setattr(coverage, "_ProbeHttpFetch", fail_if_network)
    victim = tmp_path / "victim.txt"
    victim.write_bytes(b"victim-contents")
    output = tmp_path / "probe.json"
    output.symlink_to(victim)
    assert (
        coverage.main(
            [
                "probe",
                "--allow-network",
                "--output",
                str(output),
            ]
        )
        == 2
    )
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out)["error"] == "INVALID_OUTPUT_PATH"
    assert victim.read_bytes() == b"victim-contents"

    victim_dir = tmp_path / "victim-dir"
    victim_dir.mkdir()
    parent_link = tmp_path / "linked-dir"
    parent_link.symlink_to(victim_dir, target_is_directory=True)
    assert (
        coverage.main(
            [
                "probe",
                "--allow-network",
                "--output",
                str(parent_link / "probe.json"),
            ]
        )
        == 2
    )
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out)["error"] == "INVALID_OUTPUT_PATH"
    assert not (victim_dir / "probe.json").exists()


def test_probe_skipped_budget_field_is_derived_or_validated_consistently(
    tmp_path: Path,
) -> None:
    full_document, _, _ = _run_fake_probe()
    full_without_skipped = json.loads(json.dumps(full_document))
    full_without_skipped.pop("samples_skipped_due_to_request_budget")
    full_path = _probe_summary_file(
        tmp_path, full_without_skipped, "full-missing-skipped.json"
    )
    report = coverage.build_orthogonal_coverage_report(
        tmp_path / "missing-store",
        as_of_ist=_PROBE_AS_OF,
        storage_root_label="SKIPPED_DERIVED",
        probe_summary_path=full_path,
    )
    assert report["archive_depth_probe"]["samples_skipped_due_to_request_budget"] == 0

    truncated_document, _, _ = _run_fake_probe(max_requests=9)
    truncated_without_skipped = json.loads(json.dumps(truncated_document))
    truncated_without_skipped.pop("samples_skipped_due_to_request_budget")
    truncated_path = _probe_summary_file(
        tmp_path, truncated_without_skipped, "truncated-missing-skipped.json"
    )
    truncated_report = coverage.build_orthogonal_coverage_report(
        tmp_path / "missing-store",
        as_of_ist=_PROBE_AS_OF,
        storage_root_label="SKIPPED_DERIVED_TRUNCATED",
        probe_summary_path=truncated_path,
    )
    assert (
        truncated_report["archive_depth_probe"]["samples_skipped_due_to_request_budget"]
        == 12
    )
    for source_id, expected_skipped in (
        ("nse-sec-bhavdata-full", 0),
        ("nse-mto-delivery", 5),
        ("nse-india-vix", 3),
        ("usd-inr-reference", 2),
        ("brent-crude", 2),
    ):
        depth = truncated_report["sources"][source_id]["historical_depth"]
        assert depth["probe_evidence"]["skipped_samples_count"] == expected_skipped
        if expected_skipped > 0:
            assert any(
                "not probed (skipped due to request budget or not included in probe plan)"
                in caution
                for caution in depth["cautions"]
            )


def test_fred_window_binding_never_substitutes_other_samples(  # noqa: C901
    tmp_path: Path,
) -> None:
    for max_requests, expected_skipped in (
        (18, {"usd-inr-reference": 1, "brent-crude": 2}),
        (20, {"usd-inr-reference": 0, "brent-crude": 1}),
        (21, {"usd-inr-reference": 0, "brent-crude": 0}),
        (24, {"usd-inr-reference": 0, "brent-crude": 0}),
    ):
        document, _, _ = _run_fake_probe(max_requests=max_requests)
        expected_requests = min(
            max_requests,
            len(
                coverage._DEFAULT_PROBE_PLAN  # pyright: ignore[reportPrivateUsage]
            ),
        )
        assert document["network_requests_made"] == expected_requests
        assert document["samples_skipped_due_to_request_budget"] == (
            len(
                coverage._DEFAULT_PROBE_PLAN  # pyright: ignore[reportPrivateUsage]
            )
            - expected_requests
        )
        summary = _probe_summary_file(
            tmp_path, document, f"probe-budget-{max_requests}.json"
        )
        report = coverage.build_orthogonal_coverage_report(
            tmp_path / "missing-store",
            as_of_ist=_PROBE_AS_OF,
            storage_root_label=f"FRED_BUDGET_{max_requests}",
            probe_summary_path=summary,
        )
        serialized_report = json.dumps(report, sort_keys=True, ensure_ascii=True)
        markdown = coverage.render_markdown_report(report)
        assert (
            "recent FRED probe window 2015-01-01..2015-01-16" not in serialized_report
        )
        assert "recent FRED probe window 2015-01-01..2015-01-16" not in markdown
        for source_id in ("usd-inr-reference", "brent-crude"):
            depth = report["sources"][source_id]["historical_depth"]
            historical = depth["historical_window"]
            recent = depth["recent_window"]
            assert historical["role"] == "historical"
            assert historical["window_start"] == "2015-01-01"
            assert historical["window_end"] == "2015-01-16"
            assert recent["role"] == "recent"
            assert recent["window_start"] == "2026-12-20"
            assert recent["window_end"] == "2026-12-31"
            assert (
                depth["probe_evidence"]["skipped_samples_count"]
                == expected_skipped[source_id]
            )
            if expected_skipped[source_id] > 0:
                assert any(
                    "not probed (skipped due to request budget or not included in probe plan)"
                    in caution
                    for caution in depth["cautions"]
                )
            if recent["status"] == "NOT_PROBED":
                assert recent["outcome"] == "NOT_PROBED"
                assert recent["available_at_probe_time"] is None
                assert recent["row_count"] is None
                assert (
                    f"{source_id} recent FRED probe window "
                    "2026-12-20..2026-12-31 was not probed (skipped due to "
                    "request budget or not included in probe plan)"
                ) in serialized_report
                assert (
                    f"{source_id} recent FRED probe window "
                    "2026-12-20..2026-12-31 was not probed (skipped due to "
                    "request budget or not included in probe plan)"
                ) in markdown
                assert "available_at_probe_time=true" not in (
                    f"{source_id} recent FRED probe window 2026-12-20..2026-12-31 "
                    f"was not probed"
                )
        if max_requests == 18:
            brent_depth = report["sources"]["brent-crude"]["historical_depth"]
            assert brent_depth["status"] == "UNKNOWN_NOT_PROBED"
            assert brent_depth["historical_window"]["status"] == "NOT_PROBED"
            assert brent_depth["historical_window"]["outcome"] == "NOT_PROBED"
            assert brent_depth["historical_window"]["row_count"] is None
            assert brent_depth["historical_backtest_claim_allowed"] is False
            assert "historical window 2015-01-01..2015-01-16 was not probed" in (
                brent_depth["evidence"].lower()
            )
            usd_depth = report["sources"]["usd-inr-reference"]["historical_depth"]
            assert usd_depth["historical_window"]["status"] == (
                "AVAILABLE_PARSED_ROWS_AT_PROBE_TIME"
            )
            assert usd_depth["recent_window"]["status"] == "NOT_PROBED"
        if max_requests == 20:
            brent_depth = report["sources"]["brent-crude"]["historical_depth"]
            assert brent_depth["historical_window"]["status"] == (
                "AVAILABLE_PARSED_ROWS_AT_PROBE_TIME"
            )
            assert brent_depth["recent_window"]["status"] == "NOT_PROBED"
            assert "brent-crude recent FRED probe window 2015-01-01" not in (
                serialized_report
            )
        if max_requests in (21, 24):
            for source_id in ("usd-inr-reference", "brent-crude"):
                depth = report["sources"][source_id]["historical_depth"]
                assert depth["historical_window"]["status"] != "NOT_PROBED"
                assert depth["recent_window"]["status"] != "NOT_PROBED"

    full_document, _, _ = _run_fake_probe(recent_fred_available=True)
    full_samples = json.loads(json.dumps(full_document["samples"]))
    recent_only = _probe_document_with_samples(
        full_document,
        [
            sample
            for sample in full_samples
            if sample["source_id"] not in {"usd-inr-reference", "brent-crude"}
            or sample.get("window_start") == "2026-12-20"
        ],
    )
    recent_summary = _probe_summary_file(tmp_path, recent_only, "recent-only.json")
    recent_report = coverage.build_orthogonal_coverage_report(
        tmp_path / "missing-store",
        as_of_ist=_PROBE_AS_OF,
        storage_root_label="FRED_RECENT_ONLY",
        probe_summary_path=recent_summary,
    )
    for source_id in ("usd-inr-reference", "brent-crude"):
        depth = recent_report["sources"][source_id]["historical_depth"]
        assert depth["status"] == "UNKNOWN_NOT_PROBED"
        assert depth["historical_window"] == {
            **depth["historical_window"],
            "role": "historical",
            "window_start": "2015-01-01",
            "window_end": "2015-01-16",
            "status": "NOT_PROBED",
            "outcome": "NOT_PROBED",
            "available_at_probe_time": None,
            "row_count": None,
        }
        assert depth["recent_window"]["role"] == "recent"
        assert depth["recent_window"]["window_start"] == "2026-12-20"
        assert depth["recent_window"]["window_end"] == "2026-12-31"
        assert depth["recent_window"]["status"] == "AVAILABLE_PARSED_ROWS_AT_PROBE_TIME"
        assert depth["recent_window"]["available_at_probe_time"] is True
        assert depth["historical_backtest_claim_allowed"] is False
        assert "historical window 2015-01-01..2015-01-16 was not probed" in (
            depth["evidence"].lower()
        )
        assert depth["probe_evidence"]["skipped_samples_count"] == 1
        assert any(
            "not probed (skipped due to request budget or not included in probe plan)"
            in caution
            for caution in depth["cautions"]
        )

    historical_only = _probe_document_with_samples(
        full_document,
        [
            sample
            for sample in full_samples
            if sample["source_id"] not in {"usd-inr-reference", "brent-crude"}
            or sample.get("window_start") == "2015-01-01"
        ],
    )
    historical_summary = _probe_summary_file(
        tmp_path, historical_only, "historical-only.json"
    )
    historical_report = coverage.build_orthogonal_coverage_report(
        tmp_path / "missing-store",
        as_of_ist=_PROBE_AS_OF,
        storage_root_label="FRED_HISTORICAL_ONLY",
        probe_summary_path=historical_summary,
    )
    historical_serialized = json.dumps(
        historical_report, sort_keys=True, ensure_ascii=True
    )
    historical_markdown = coverage.render_markdown_report(historical_report)
    for source_id in ("usd-inr-reference", "brent-crude"):
        depth = historical_report["sources"][source_id]["historical_depth"]
        assert depth["status"] == "ARCHIVE_ROWS_AVAILABLE_LATEST_VINTAGE_ONLY_NO_ALFRED"
        assert depth["historical_window"]["status"] == (
            "AVAILABLE_PARSED_ROWS_AT_PROBE_TIME"
        )
        assert depth["recent_window"]["role"] == "recent"
        assert depth["recent_window"]["window_start"] == "2026-12-20"
        assert depth["recent_window"]["window_end"] == "2026-12-31"
        assert depth["recent_window"]["status"] == "NOT_PROBED"
        assert depth["recent_window"]["outcome"] == "NOT_PROBED"
        assert depth["recent_window"]["available_at_probe_time"] is None
        assert depth["recent_window"]["row_count"] is None
        assert depth["probe_evidence"]["skipped_samples_count"] == 1
        expected_text = (
            f"{source_id} recent FRED probe window 2026-12-20..2026-12-31 was not "
            "probed (skipped due to request budget or not included in probe plan)"
        )
        assert expected_text in historical_serialized
        assert expected_text in historical_markdown
        assert "recent window 2015-01-01..2015-01-16" not in depth["evidence"]
        assert "recent FRED probe window 2015-01-01..2015-01-16" not in (
            historical_serialized + historical_markdown
        )

    recent_sample = next(
        sample
        for sample in full_samples
        if sample["source_id"] == "brent-crude"
        and sample.get("window_start") == "2026-12-20"
    )
    with pytest.raises(coverage.OrthogonalCoverageError):
        coverage._fred_window_document(  # pyright: ignore[reportPrivateUsage]
            recent_sample, role="historical"
        )


def test_published_readonly_description_markdown_is_escaped(
    tmp_path: Path,
) -> None:
    summary = _published_summary_file(tmp_path)
    document = json.loads(summary.read_text(encoding="utf-8"))
    hostile_description = "<img src=x onerror=alert(1)> [x](relative-path)"
    document["readonly_verifications"] = [
        {
            "evidence_id": "public-issue-636-comment-1",
            "provenance_url": (
                "https://github.com/krunaldodiya/SwingTradingAIAssistant/"
                "issues/636#issuecomment-1"
            ),
            "recorded_at_utc": "2026-12-30T04:45:09Z",
            "session": "2026-12-29",
            "description": hostile_description,
            "source_statuses": [],
        }
    ]
    summary.write_text(json.dumps(document), encoding="utf-8")
    report = coverage.build_orthogonal_coverage_report(
        tmp_path / "empty",
        as_of_ist=_AS_OF,
        storage_root_label="PUBLIC_MARKDOWN_ESCAPE",
        published_receipts_path=summary,
    )
    assert (
        report["published_receipts"]["readonly_verifications"][0]["description"]
        == hostile_description
    )
    markdown = coverage.render_markdown_report(report)
    assert "<img" not in markdown
    assert "&lt;img src=x onerror=alert(1)&gt;" in markdown
    assert "[x](" not in markdown
    assert "\\[x\\](relative-path)" in markdown
    assert "onerror=alert(1)" in markdown
    render_line = next(
        line
        for line in markdown.splitlines()
        if "Read-only verification `public-issue-636-comment-1`" in line
    )
    assert "<img" not in render_line
    assert "onerror=alert(1)" in render_line
