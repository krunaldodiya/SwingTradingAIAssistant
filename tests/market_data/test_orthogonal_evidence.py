from __future__ import annotations

import hashlib
import json
import stat
import threading
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from swing_trading_ai_assistant.market_data.orthogonal_evidence import (
    ArtifactStatus,
    CorporateAnnouncement,
    CorporateAnnouncementUnavailable,
    EvidenceStatus,
    FiiDiiFlowVintage,
    NseMtoDeliveryRow,
    OrthogonalArtifactConflictError,
    OrthogonalEvidenceError,
    VintageType,
    parse_nse_mto_delivery,
    parse_nse_sec_bhavdata_delivery,
    write_orthogonal_artifact,
)

_IST = timezone(timedelta(hours=5, minutes=30))
_SESSION = date(2015, 1, 2)
_SOURCE = "nse-sec-bhavdata-full"
_URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full.csv"


def _sec_csv(rows: list[str]) -> str:
    header = (
        "SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, "
        "LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, "
        "NO_OF_TRADES, DELIV_QTY, DELIV_PER"
    )
    return "\n".join([header, *rows]) + "\n"


def _sec_row(
    symbol: str = "INFY",
    series: str = "EQ",
    *,
    session: str = "02-Jan-2015",
    deliv_qty: str = "600",
    deliv_per: str = "50.00",
) -> str:
    return (
        f"{symbol},{series},{session},100,101,102,99,101,100,100.5,1200,0.5,12,"
        f"{deliv_qty},{deliv_per}"
    )


def _mto_text(
    rows: list[str],
    *,
    record_count: int | None = None,
    header_date: str = "02012015",
    trade_date: str = "02-JAN-2015",
) -> str:
    count = len(rows) if record_count is None else record_count
    return "\n".join(
        [
            "Security Wise Delivery Position - Compulsory Rolling Settlement",
            f"10,MTO,{header_date},3000,{count:07d}",
            f"Trade Date <{trade_date}>,Settlement Type ",
            "Record Type,Sr No,Name of Security,Quantity Traded,"
            "Deliverable Quantity(gross across client level),"
            "% of Deliverable Quantity to Traded Quantity",
            *rows,
        ]
    )


def test_parse_nse_sec_bhavdata_delivery_filters_eq_and_sentinels() -> None:
    text = _sec_csv(
        [
            " INFY , EQ , 02-Jan-2015 , 100 , 101 , 102 , 99 , 101 , 100 , "
            "100.5 , 1200 , 0.5 , 12 , 600 , 50.00 ",
            " TCS , EQ , 02-Jan-2015 , 200 , 201 , 202 , 199 , 201 , 200 , "
            "200.5 , 2000 , 1.2 , 20 , - , - ",
            " GOLDBEES , BE , 02-Jan-2015 , 10 , 10.1 , 10.2 , 9.9 , 10 , 10 , "
            "10 , 100 , 0.1 , 2 , 10 , 10.00 ",
            " NIFTYBEES , EQ , 02-Jan-2015 , 20 , 20.1 , 20.2 , 19.9 , 20 , 20 , "
            "20 , 500 , 0.2 , 4 , , ",
        ]
    )

    result = parse_nse_sec_bhavdata_delivery(text, expected_session=_SESSION)

    assert result.session == _SESSION
    assert result.total_rows == 4
    assert len(result.rows) == 3
    assert result.non_eq_rejected_count == 1
    assert result.non_eq_rejected_rows == (("GOLDBEES", "BE"),)
    infy, tcs, niftybees = result.rows
    assert infy.symbol == "INFY"
    assert infy.series == "EQ"
    assert infy.deliverable_qty == 600
    assert infy.delivery_percent == Decimal("50.00")
    assert infy.deliv_qty == 600
    assert infy.deliv_per == Decimal("50.00")
    assert tcs.deliverable_qty is None
    assert tcs.delivery_percent is None
    assert niftybees.deliverable_qty is None
    assert niftybees.delivery_percent is None


def test_parse_nse_sec_bhavdata_delivery_rejects_date_mismatch_and_duplicates() -> None:
    text = _sec_csv(
        [
            " INFY , EQ , 02-Jan-2015 , 100 , 101 , 102 , 99 , 101 , 100 , "
            "100.5 , 1200 , 0.5 , 12 , 600 , 50.00 ",
        ]
    )
    with pytest.raises(OrthogonalEvidenceError, match="session mismatch"):
        parse_nse_sec_bhavdata_delivery(text, expected_session=date(2015, 1, 5))

    duplicate = _sec_csv(
        [
            " INFY , EQ , 02-Jan-2015 , 100 , 101 , 102 , 99 , 101 , 100 , "
            "100.5 , 1200 , 0.5 , 12 , 600 , 50.00 ",
            " INFY , EQ , 02-Jan-2015 , 100 , 101 , 102 , 99 , 101 , 100 , "
            "100.5 , 1200 , 0.5 , 12 , 600 , 50.00 ",
        ]
    )
    with pytest.raises(OrthogonalEvidenceError, match="duplicate EQ symbol"):
        parse_nse_sec_bhavdata_delivery(duplicate, expected_session=_SESSION)


def test_parse_nse_sec_bhavdata_delivery_rejects_truncated_quoted_field() -> None:
    row = _sec_row(deliv_per='"50.00')
    with pytest.raises(OrthogonalEvidenceError, match="malformed NSE delivery CSV"):
        parse_nse_sec_bhavdata_delivery(_sec_csv([row]), expected_session=_SESSION)


def test_parse_nse_mto_delivery_valid_and_count_checked() -> None:
    text = _mto_text(
        [
            "20,1,INFY,EQ,1000,400,40.00",
            "20,2,TCS,EQ,2000,-,-",
        ]
    )

    result = parse_nse_mto_delivery(text, expected_session="2015-01-02")

    assert result.session == _SESSION
    assert result.declared_total_qty == 3000
    assert result.declared_record_count == 2
    assert result.parsed_record_count == 2
    assert result.rows == (
        NseMtoDeliveryRow(
            sequence=1,
            symbol="INFY",
            series="EQ",
            traded_qty=1000,
            deliverable_qty=400,
            delivery_percent=Decimal("40.00"),
        ),
        NseMtoDeliveryRow(
            sequence=2,
            symbol="TCS",
            series="EQ",
            traded_qty=2000,
            deliverable_qty=None,
            delivery_percent=None,
        ),
    )


@pytest.mark.parametrize(
    ("text", "match"),
    [
        (
            _mto_text(["20,1,INFY,EQ,1000,400,40.00"], record_count=2),
            "record count mismatch",
        ),
        (
            _mto_text(["20,1,INFY,EQ,1000,400"]),
            "malformed MTO data row",
        ),
        (
            _mto_text(["21,1,INFY,EQ,1000,400,40.00"]),
            "unexpected MTO record type",
        ),
        (
            _mto_text(["20,1,INFY,EQ,1000,400,40.00"], header_date="03012015"),
            "MTO session mismatch",
        ),
    ],
)
def test_parse_nse_mto_delivery_rejects_malformed_or_wrong(
    text: str, match: str
) -> None:
    with pytest.raises(OrthogonalEvidenceError, match=match):
        parse_nse_mto_delivery(text, expected_session=_SESSION)


def test_write_orthogonal_artifact_is_immutable_and_hashes_payload(
    tmp_path: Path,
) -> None:
    root = tmp_path / "orthogonal-store"
    payload = b"SYMBOL, SERIES\nINFY, EQ\n"
    fetched_utc = datetime(2026, 12, 29, 4, 15, tzinfo=UTC)

    artifact = write_orthogonal_artifact(
        root,
        payload,
        source=_SOURCE,
        url=_URL,
        session=_SESSION,
        vintage_type=VintageType.FINAL,
        status=ArtifactStatus.OK,
        fetched_at_ist=fetched_utc,
    )

    raw_digest = hashlib.sha256(payload).hexdigest()
    assert artifact.raw_path == root / "raw" / f"sha256={raw_digest}"
    assert artifact.raw_path.read_bytes() == payload
    assert stat.S_IMODE(artifact.raw_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(artifact.manifest_path.stat().st_mode) == 0o600
    manifest_bytes = artifact.manifest_path.read_bytes()
    assert artifact.manifest_sha256 == hashlib.sha256(manifest_bytes).hexdigest()
    manifest = json.loads(manifest_bytes)
    assert manifest == {
        "schema": "orthogonal-evidence-artifact@v1",
        "source": _SOURCE,
        "url": _URL,
        "session": "2015-01-02",
        "fetched_at_ist": "2026-12-29T09:45:00+05:30",
        "vintage_type": "FINAL",
        "payload_sha256": raw_digest,
        "status": "OK",
        "missing_reason": None,
    }
    assert manifest["fetched_at_ist"].endswith("+05:30")

    again = write_orthogonal_artifact(
        root,
        payload,
        source=_SOURCE,
        url=_URL,
        session=_SESSION,
        vintage_type=VintageType.FINAL,
        status=ArtifactStatus.OK,
    )
    assert again.raw_path == artifact.raw_path
    assert again.manifest_path == artifact.manifest_path
    assert again.manifest == artifact.manifest
    assert again.manifest_sha256 == artifact.manifest_sha256
    assert artifact.manifest_path.read_bytes() == manifest_bytes

    with pytest.raises(OrthogonalArtifactConflictError):
        write_orthogonal_artifact(
            root,
            b"different payload",
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
            status=ArtifactStatus.OK,
            fetched_at_ist=fetched_utc,
        )
    assert artifact.raw_path.read_bytes() == payload
    assert artifact.manifest_path.read_bytes() == manifest_bytes


def test_write_orthogonal_artifact_concurrent_conflicts_never_clobber(
    tmp_path: Path,
) -> None:
    payloads = (b"winner-payload-a", b"winner-payload-b")
    timestamps = (
        datetime(2026, 12, 29, 9, 15, tzinfo=_IST),
        datetime(2026, 12, 29, 9, 16, tzinfo=_IST),
    )

    def worker(
        root: Path,
        barrier: threading.Barrier,
        results: list[tuple[str, Any]],
        payload: bytes,
        fetched: datetime,
    ) -> None:
        barrier.wait(timeout=5)
        try:
            artifact = write_orthogonal_artifact(
                root,
                payload,
                source=_SOURCE,
                url=_URL,
                session=_SESSION,
                vintage_type=VintageType.FINAL,
                fetched_at_ist=fetched,
            )
        except BaseException as exc:
            results.append(("error", exc))
        else:
            results.append(("ok", artifact))

    for round_index in range(5):
        root = tmp_path / f"concurrent-store-{round_index}"
        barrier = threading.Barrier(2)
        results: list[tuple[str, Any]] = []
        threads = [
            threading.Thread(
                target=worker,
                args=(root, barrier, results, payloads[index], timestamps[index]),
            )
            for index in range(2)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        assert all(not thread.is_alive() for thread in threads)
        assert len(results) == 2
        successes = [value for kind, value in results if kind == "ok"]
        failures = [value for kind, value in results if kind == "error"]
        assert len(successes) == 1
        assert len(failures) == 1
        assert isinstance(failures[0], OrthogonalArtifactConflictError)
        artifact = successes[0]
        manifest_bytes = artifact.manifest_path.read_bytes()
        manifest = json.loads(manifest_bytes)
        winner_payload = (
            payloads[0]
            if manifest["payload_sha256"] == hashlib.sha256(payloads[0]).hexdigest()
            else payloads[1]
        )
        loser_payload = payloads[1] if winner_payload == payloads[0] else payloads[0]
        assert manifest["payload_sha256"] == hashlib.sha256(winner_payload).hexdigest()
        assert (
            artifact.raw_path == root / "raw" / f"sha256={manifest['payload_sha256']}"
        )
        assert artifact.raw_path.read_bytes() == winner_payload
        assert manifest["fetched_at_ist"] in {
            timestamps[0].isoformat(),
            timestamps[1].isoformat(),
        }
        assert not list(root.rglob(".orthogonal-*.tmp"))

        with pytest.raises(OrthogonalArtifactConflictError):
            write_orthogonal_artifact(
                root,
                loser_payload,
                source=_SOURCE,
                url=_URL,
                session=_SESSION,
                vintage_type=VintageType.FINAL,
                fetched_at_ist=timestamps[0],
            )
        assert artifact.manifest_path.read_bytes() == manifest_bytes
        assert artifact.raw_path.read_bytes() == winner_payload


def test_write_orthogonal_artifact_unavailable_and_validation(tmp_path: Path) -> None:
    artifact = write_orthogonal_artifact(
        tmp_path,
        b"",
        source="nse-sec-bhavdata-full",
        url=_URL,
        session=_SESSION,
        vintage_type=VintageType.SNAPSHOT,
        status="UNAVAILABLE",
        missing_reason="HTTP 404",
        fetched_at_ist=datetime(2026, 12, 29, 9, 15, tzinfo=_IST),
    )
    assert artifact.manifest["status"] == "UNAVAILABLE"
    assert artifact.manifest["missing_reason"] == "HTTP 404"
    assert artifact.manifest["vintage_type"] == "SNAPSHOT"

    with pytest.raises(OrthogonalEvidenceError, match="missing_reason"):
        write_orthogonal_artifact(
            tmp_path,
            b"",
            source="nse-sec-bhavdata-full",
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
            status="MISSING_DATA",
        )
    with pytest.raises(OrthogonalEvidenceError, match="missing_reason"):
        write_orthogonal_artifact(
            tmp_path,
            b"x",
            source="other-source",
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
            status="OK",
            missing_reason="should not be set",
        )
    with pytest.raises(OrthogonalEvidenceError, match="timezone-aware"):
        write_orthogonal_artifact(
            tmp_path,
            b"x",
            source="other-source",
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
            fetched_at_ist=datetime(2026, 12, 29, 9, 15),
        )


def test_corporate_announcement_contract_and_explicit_unavailable() -> None:
    broadcast = datetime(2026, 12, 29, 9, 15, tzinfo=_IST)
    observed = broadcast + timedelta(minutes=2)
    announcement = CorporateAnnouncement(
        broadcast_at_ist=datetime(2026, 12, 29, 3, 45, tzinfo=UTC),
        first_observed_at_ist=observed,
        symbol="INFY",
        isin="INE009A01021",
        subject="Board Meeting",
        attachment_url="https://nsearchives.nseindia.com/corporate/example.pdf",
        source="nse-announcements",
    )
    assert announcement.broadcast_at_ist.utcoffset() == timedelta(hours=5, minutes=30)
    assert announcement.broadcast_at_ist == broadcast

    missing_timestamp: dict[str, Any] = {
        "broadcast_at_ist": None,
        "first_observed_at_ist": observed,
        "symbol": "INFY",
        "isin": "INE009A01021",
        "subject": "Board Meeting",
        "attachment_url": None,
        "source": "nse-announcements",
    }
    with pytest.raises(OrthogonalEvidenceError, match="broadcast_at_ist"):
        CorporateAnnouncement(**missing_timestamp)
    with pytest.raises(OrthogonalEvidenceError, match="timezone-aware"):
        CorporateAnnouncement(
            broadcast_at_ist=datetime(2026, 12, 29, 9, 15),
            first_observed_at_ist=observed,
            symbol="INFY",
            isin=None,
            subject="Board Meeting",
            attachment_url=None,
            source="nse-announcements",
        )
    with pytest.raises(OrthogonalEvidenceError, match="precedes"):
        CorporateAnnouncement(
            broadcast_at_ist=observed,
            first_observed_at_ist=broadcast,
            symbol="INFY",
            isin=None,
            subject="Board Meeting",
            attachment_url=None,
            source="nse-announcements",
        )

    unavailable = CorporateAnnouncementUnavailable(
        source="nse-announcements",
        symbol="INFY",
        first_observed_at_ist=observed,
        missing_reason="broadcast timestamp unavailable",
    )
    assert unavailable.status == EvidenceStatus.UNAVAILABLE
    assert unavailable.broadcast_at_ist is None
    with pytest.raises(OrthogonalEvidenceError, match="missing_reason"):
        CorporateAnnouncementUnavailable(
            source="nse-announcements",
            symbol="INFY",
            first_observed_at_ist=observed,
            missing_reason=" ",
        )


def test_fii_dii_flow_vintages_are_separate_and_fail_closed() -> None:
    common = {
        "session": date(2026, 12, 28),
        "category": "FII",
        "buy_value_cr": Decimal("1000.50"),
        "sell_value_cr": Decimal("900.25"),
        "net_value_cr": Decimal("100.25"),
    }
    provisional = FiiDiiFlowVintage(**common, vintage_type=VintageType.PROVISIONAL)
    final = FiiDiiFlowVintage(**common, vintage_type="FINAL")
    unknown = FiiDiiFlowVintage(**common, vintage_type="unknown")

    assert provisional.vintage_type is VintageType.PROVISIONAL
    assert final.vintage_type is VintageType.FINAL
    assert unknown.vintage_type is VintageType.UNKNOWN
    assert provisional != final
    assert unknown != provisional
    assert unknown != final

    bad_values: dict[str, Any] = {
        **common,
        "buy_value_cr": None,
        "vintage_type": VintageType.PROVISIONAL,
    }
    with pytest.raises(OrthogonalEvidenceError, match="buy_value_cr"):
        FiiDiiFlowVintage(**bad_values)
    with pytest.raises(OrthogonalEvidenceError, match="PROVISIONAL or FINAL"):
        FiiDiiFlowVintage(**{**common, "vintage_type": VintageType.SNAPSHOT})
    with pytest.raises(OrthogonalEvidenceError, match="buy minus sell"):
        FiiDiiFlowVintage(
            **{**common, "net_value_cr": Decimal("999.00")},
            vintage_type=VintageType.FINAL,
        )


def test_parse_nse_sec_bhavdata_delivery_accepts_bom_bytes_and_date_formats() -> None:
    text = _sec_csv(
        [
            " INFY , EQ , 02-01-2015 , 100 , 101 , 102 , 99 , 101 , 100 , "
            "100.5 , 1200 , 0.5 , 12 , 600 , 50.00 ",
        ]
    ).replace("SYMBOL, SERIES", " symbol , series ")
    result = parse_nse_sec_bhavdata_delivery(
        text.encode("utf-8-sig"), expected_session="2015-01-02"
    )
    assert len(result.rows) == 1
    assert result.rows[0].session == _SESSION

    iso_text = _sec_csv(
        [
            " INFY , EQ , 2015-01-02 , 100 , 101 , 102 , 99 , 101 , 100 , "
            "100.5 , 1200 , 0.5 , 12 , 600 , 50.00 ",
        ]
    )
    assert (
        parse_nse_sec_bhavdata_delivery(iso_text, expected_session=_SESSION)
        .rows[0]
        .session
        == _SESSION
    )


@pytest.mark.parametrize(
    ("csv_text", "match"),
    [
        (" \n", "empty NSE delivery CSV"),
        ("SYMBOL,SERIES\n", "missing NSE delivery columns"),
        (
            "SYMBOL,SERIES,DATE1,DELIV_QTY,DELIV_PER,DELIV_QTY\n",
            "duplicate NSE delivery header column",
        ),
        (_sec_csv([]), "no data rows"),
        (
            _sec_csv(["INFY,EQ,02-Jan-2015,1"]),
            "malformed NSE delivery CSV row",
        ),
        (
            _sec_csv([_sec_row(" ", "EQ")]),
            "missing NSE delivery symbol or series",
        ),
        (
            _sec_csv([_sec_row(session="not-a-date")]),
            "invalid DATE1",
        ),
        (
            _sec_csv([_sec_row(deliv_qty="-1")]),
            "invalid DELIV_QTY",
        ),
        (
            _sec_csv([_sec_row(deliv_qty="1.5")]),
            "invalid DELIV_QTY",
        ),
        (
            _sec_csv([_sec_row(deliv_qty="abc")]),
            "invalid DELIV_QTY",
        ),
        (
            _sec_csv([_sec_row(deliv_qty="999999999999999999999999999")]),
            "invalid DELIV_QTY",
        ),
        (
            _sec_csv([_sec_row(deliv_per="-1")]),
            "invalid DELIV_PER",
        ),
        (
            _sec_csv([_sec_row(deliv_per="101")]),
            "invalid DELIV_PER",
        ),
        (
            _sec_csv([_sec_row(deliv_per="abc")]),
            "invalid DELIV_PER",
        ),
        (
            _sec_csv([_sec_row(deliv_per="NaN")]),
            "invalid DELIV_PER",
        ),
        (
            _sec_csv([_sec_row(symbol="infy")]),
            "invalid NSE delivery row",
        ),
    ],
)
def test_parse_nse_sec_bhavdata_delivery_rejects_malformed_rows(
    csv_text: str, match: str
) -> None:
    with pytest.raises(OrthogonalEvidenceError, match=match):
        parse_nse_sec_bhavdata_delivery(csv_text, expected_session=_SESSION)


def test_parse_nse_delivery_encoders_and_sessions_fail_closed() -> None:
    with pytest.raises(OrthogonalEvidenceError, match="encoding"):
        parse_nse_sec_bhavdata_delivery(b"\xff", expected_session=_SESSION)
    with pytest.raises(OrthogonalEvidenceError, match="invalid expected_session"):
        parse_nse_sec_bhavdata_delivery(_sec_csv([]), expected_session="bad")
    with pytest.raises(OrthogonalEvidenceError, match="encoding"):
        parse_nse_mto_delivery(b"\xff", expected_session=_SESSION)
    with pytest.raises(OrthogonalEvidenceError, match="invalid expected_session"):
        parse_nse_mto_delivery("", expected_session="bad")


def test_parse_nse_mto_delivery_accepts_minimal_and_bom_bytes() -> None:
    minimal = "10,MTO,02012015,3000,0000001\n20,1,INFY,EQ,1000,400,40.00\n"
    result = parse_nse_mto_delivery(minimal, expected_session=_SESSION)
    assert result.rows[0].deliv_qty == 400
    assert result.rows[0].deliv_per == Decimal("40.00")

    result_bytes = parse_nse_mto_delivery(
        _mto_text(["20,1,INFY,EQ,1000,400,40.00"]).encode("utf-8-sig"),
        expected_session="2015-01-02",
    )
    assert result_bytes.session == _SESSION


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("Security Wise Delivery Position\n", "missing MTO header"),
        ("90,ignored\n", "unexpected MTO record type: 90"),
        (
            "10,MTO,02012015,3000,0000001\n10,MTO,02012015,3000,0000001\n",
            "duplicate MTO header",
        ),
        (
            "10,MTO,02012015,3000\n",
            "malformed MTO header",
        ),
        (
            "10,MTO,notadate,3000,0000001\n",
            "invalid MTO application date",
        ),
        (
            "Security Wise Delivery Position\n"
            "10,MTO,02012015,3000,0000001\n"
            "Security Wise Delivery Position\n",
            "unexpected MTO preamble",
        ),
        (
            "Record Type,Sr No\n",
            "MTO column header before header record",
        ),
        (
            "10,MTO,02012015,3000,0000001\nTrade Date <bogus>\n",
            "invalid MTO trade date",
        ),
        (
            "10,MTO,02012015,3000,0000001\n"
            "Trade Date <03-JAN-2015>,Settlement Type \n"
            "20,1,INFY,EQ,1000,400,40.00\n",
            "conflicting MTO trade date",
        ),
        (
            "Trade Date <03-JAN-2015>\n"
            "10,MTO,02012015,3000,0000001\n"
            "Trade Date <02-JAN-2015>\n",
            "conflicting MTO trade date",
        ),
        (
            "10,MTO,02012015,3000,0000000\n",
            "MTO file has no data rows",
        ),
        (
            "20,1,INFY,EQ,1000,400,40.00\n",
            "MTO data before header",
        ),
        (
            "10,MTO,02012015,3000,0000001\n20,1,infy,EQ,1000,400,40.00\n",
            "invalid MTO symbol or series",
        ),
        (
            "10,MTO,02012015,3000,0000001\n20,1,INFY,EQ,100,400,40.00\n",
            "invalid NSE MTO row",
        ),
        (
            "10,MTO,02012015,3000,0000001\n20,1,INFY,EQ,1000,-5,40.00\n",
            "invalid MTO deliverable quantity",
        ),
        (
            "10,MTO,02012015,3000,0000001\n20,-1,INFY,EQ,1000,400,40.00\n",
            "invalid MTO sequence",
        ),
        (
            "10,MTO,02012015,3000,0000001\n20,1,INFY,EQ,-,400,40.00\n",
            "missing MTO traded quantity",
        ),
        (
            "10,MTO,02012015,3000,0000001\n20,1,INFY,EQ,1000,400,101.00\n",
            "invalid MTO delivery percent",
        ),
        (
            "10,MTO,02012015,3000,0000002\n"
            "20,1,INFY,EQ,1000,400,40.00\n"
            "20,2,INFY,EQ,1000,400,40.00\n",
            "duplicate MTO symbol/series",
        ),
    ],
)
def test_parse_nse_mto_delivery_rejects_malformed_rows(text: str, match: str) -> None:
    with pytest.raises(OrthogonalEvidenceError, match=match):
        parse_nse_mto_delivery(text, expected_session=_SESSION)


def test_write_orthogonal_artifact_creates_private_layout_and_reuses_blob(
    tmp_path: Path,
) -> None:
    root = tmp_path / "nested" / "orthogonal-store"
    first = write_orthogonal_artifact(
        root,
        b"same-payload",
        source=_SOURCE,
        url=_URL,
        session=_SESSION,
        vintage_type="final",
        fetched_at_ist=datetime(2026, 12, 29, 9, 15, tzinfo=_IST),
    )
    for directory in (
        root,
        root / "raw",
        root / "manifests",
        root / "manifests" / _SOURCE,
        root / "manifests" / _SOURCE / "2015-01-02",
    ):
        assert stat.S_IMODE(directory.stat().st_mode) == 0o700

    second = write_orthogonal_artifact(
        root,
        b"same-payload",
        source=_SOURCE,
        url=_URL,
        session=_SESSION,
        vintage_type=VintageType.PROVISIONAL,
    )
    assert second.raw_path == first.raw_path
    assert second.manifest_path != first.manifest_path
    assert second.manifest["fetched_at_ist"].endswith("+05:30")
    assert datetime.fromisoformat(
        second.manifest["fetched_at_ist"]
    ).utcoffset() == timedelta(hours=5, minutes=30)

    missing = write_orthogonal_artifact(
        tmp_path / "missing-store",
        b"",
        source="nse-mto-delivery",
        url=_URL,
        session=_SESSION,
        vintage_type=VintageType.SNAPSHOT,
        status="missing_data",
        missing_reason="source file absent",
    )
    assert missing.manifest["status"] == "MISSING_DATA"
    assert missing.manifest["missing_reason"] == "source file absent"


def test_write_orthogonal_artifact_rejects_invalid_inputs(tmp_path: Path) -> None:
    file_root = tmp_path / "file-root"
    file_root.write_bytes(b"not a directory")
    with pytest.raises(OrthogonalEvidenceError, match="root must be a directory"):
        write_orthogonal_artifact(
            file_root,
            b"x",
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
        )
    with pytest.raises(OrthogonalEvidenceError, match="payload must be bytes"):
        write_orthogonal_artifact(
            tmp_path,
            "text",  # type: ignore[arg-type]
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
        )
    with pytest.raises(OrthogonalEvidenceError, match="invalid source"):
        write_orthogonal_artifact(
            tmp_path,
            b"x",
            source="../escape",
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
        )
    with pytest.raises(OrthogonalEvidenceError, match="url must be a non-empty"):
        write_orthogonal_artifact(
            tmp_path,
            b"x",
            source=_SOURCE,
            url=" ",
            session=_SESSION,
            vintage_type=VintageType.FINAL,
        )
    with pytest.raises(OrthogonalEvidenceError, match="invalid session"):
        write_orthogonal_artifact(
            tmp_path,
            b"x",
            source=_SOURCE,
            url=_URL,
            session="not-a-date",
            vintage_type=VintageType.FINAL,
        )
    with pytest.raises(OrthogonalEvidenceError, match="invalid vintage_type"):
        write_orthogonal_artifact(
            tmp_path,
            b"x",
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type="BOGUS",
        )
    with pytest.raises(OrthogonalEvidenceError, match="invalid status"):
        write_orthogonal_artifact(
            tmp_path,
            b"x",
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
            status="UNKNOWN",
        )
    with pytest.raises(OrthogonalEvidenceError, match="artifact directory"):
        blocked = tmp_path / "blocked"
        blocked.mkdir()
        (blocked / "raw").write_bytes(b"file")
        write_orthogonal_artifact(
            blocked,
            b"x",
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
        )


def test_write_orthogonal_artifact_detects_existing_slot_conflicts(
    tmp_path: Path,
) -> None:
    root = tmp_path / "store"
    first_time = datetime(2026, 12, 29, 9, 15, tzinfo=_IST)
    second_time = datetime(2026, 12, 29, 9, 16, tzinfo=_IST)
    artifact = write_orthogonal_artifact(
        root,
        b"payload",
        source=_SOURCE,
        url=_URL,
        session=_SESSION,
        vintage_type=VintageType.FINAL,
        fetched_at_ist=first_time,
    )
    with pytest.raises(OrthogonalEvidenceError, match="conflicts with existing"):
        write_orthogonal_artifact(
            root,
            b"payload",
            source=_SOURCE,
            url="https://example.test/different.csv",
            session=_SESSION,
            vintage_type=VintageType.FINAL,
            fetched_at_ist=first_time,
        )
    with pytest.raises(OrthogonalEvidenceError, match="fetched timestamp"):
        write_orthogonal_artifact(
            root,
            b"payload",
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
            fetched_at_ist=second_time,
        )

    manifest_path = artifact.manifest_path
    original_manifest = manifest_path.read_bytes()
    manifest_path.write_text("{broken", encoding="utf-8")
    with pytest.raises(OrthogonalArtifactConflictError, match="unreadable"):
        write_orthogonal_artifact(
            root,
            b"payload",
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
        )

    corrupted = json.loads(original_manifest)
    corrupted.pop("fetched_at_ist")
    manifest_path.write_text(json.dumps(corrupted), encoding="utf-8")
    with pytest.raises(OrthogonalArtifactConflictError, match="malformed"):
        write_orthogonal_artifact(
            root,
            b"payload",
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
        )

    manifest_path.write_bytes(original_manifest)
    artifact.raw_path.unlink()
    with pytest.raises(OrthogonalArtifactConflictError, match="raw payload"):
        write_orthogonal_artifact(
            root,
            b"payload",
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
        )
    artifact.raw_path.write_bytes(b"tampered")
    with pytest.raises(OrthogonalArtifactConflictError, match="raw payload"):
        write_orthogonal_artifact(
            root,
            b"payload",
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
        )

    artifact.raw_path.unlink()
    target = tmp_path / "outside"
    target.write_bytes(b"payload")
    artifact.raw_path.symlink_to(target)
    with pytest.raises(OrthogonalArtifactConflictError, match="raw payload"):
        write_orthogonal_artifact(
            root,
            b"payload",
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
        )

    artifact.manifest_path.unlink()
    manifest_target = tmp_path / "manifest-outside.json"
    manifest_target.write_bytes(original_manifest)
    artifact.manifest_path.symlink_to(manifest_target)
    with pytest.raises(OrthogonalArtifactConflictError, match="regular file"):
        write_orthogonal_artifact(
            root,
            b"payload",
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
        )


def test_write_orthogonal_artifact_rejects_corrupted_raw_and_manifest(
    tmp_path: Path,
) -> None:
    root = tmp_path / "store"
    payload = b"expected"
    digest = hashlib.sha256(payload).hexdigest()
    raw_path = root / "raw" / f"sha256={digest}"
    raw_path.parent.mkdir(parents=True)
    raw_path.write_bytes(b"corrupt")
    with pytest.raises(OrthogonalArtifactConflictError, match="bytes differ"):
        write_orthogonal_artifact(
            root,
            payload,
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
        )
    assert raw_path.read_bytes() == b"corrupt"

    other = tmp_path / "other-store"
    artifact = write_orthogonal_artifact(
        other,
        b"payload",
        source=_SOURCE,
        url=_URL,
        session=_SESSION,
        vintage_type=VintageType.FINAL,
    )
    artifact.manifest_path.write_text("[]", encoding="utf-8")
    with pytest.raises(OrthogonalArtifactConflictError, match="malformed"):
        write_orthogonal_artifact(
            other,
            b"payload",
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
        )
    artifact.manifest_path.write_text('{"schema": 1}', encoding="utf-8")
    with pytest.raises(OrthogonalArtifactConflictError, match="malformed"):
        write_orthogonal_artifact(
            other,
            b"payload",
            source=_SOURCE,
            url=_URL,
            session=_SESSION,
            vintage_type=VintageType.FINAL,
        )


def test_corporate_announcement_rejects_invalid_fields() -> None:
    broadcast = datetime(2026, 12, 29, 9, 15, tzinfo=_IST)
    observed = broadcast + timedelta(minutes=1)
    with pytest.raises(OrthogonalEvidenceError, match="invalid symbol"):
        CorporateAnnouncement(
            broadcast,
            observed,
            "infy",
            None,
            "Board Meeting",
            None,
            "nse-announcements",
        )
    with pytest.raises(OrthogonalEvidenceError, match="invalid isin"):
        CorporateAnnouncement(
            broadcast,
            observed,
            "INFY",
            "BAD",
            "Board Meeting",
            None,
            "nse-announcements",
        )
    with pytest.raises(OrthogonalEvidenceError, match="invalid attachment_url"):
        CorporateAnnouncement(
            broadcast,
            observed,
            "INFY",
            None,
            "Board Meeting",
            "ftp://example.test/a.pdf",
            "nse-announcements",
        )
    with pytest.raises(OrthogonalEvidenceError, match="subject"):
        CorporateAnnouncement(
            broadcast,
            observed,
            "INFY",
            None,
            " ",
            None,
            "nse-announcements",
        )
    with pytest.raises(OrthogonalEvidenceError, match="source"):
        CorporateAnnouncement(
            broadcast,
            observed,
            "INFY",
            None,
            "Board Meeting",
            None,
            " ",
        )
    with pytest.raises(OrthogonalEvidenceError, match="timezone-aware"):
        CorporateAnnouncement(
            broadcast,
            datetime(2026, 12, 29, 9, 16),
            "INFY",
            None,
            "Board Meeting",
            None,
            "nse-announcements",
        )

    unavailable = CorporateAnnouncementUnavailable(
        source="nse-announcements",
        symbol="INFY",
        first_observed_at_ist=observed,
        missing_reason="broadcast timestamp unavailable",
        isin="INE009A01021",
        subject="Board Meeting",
        attachment_url="https://nsearchives.nseindia.com/corporate/example.pdf",
        status="unavailable",
    )
    assert unavailable.status is EvidenceStatus.UNAVAILABLE
    assert unavailable.isin == "INE009A01021"
    assert unavailable.subject == "Board Meeting"
    assert unavailable.attachment_url is not None
    with pytest.raises(OrthogonalEvidenceError, match="invalid unavailable"):
        CorporateAnnouncementUnavailable(
            source="nse-announcements",
            symbol="INFY",
            first_observed_at_ist=observed,
            missing_reason="broadcast timestamp unavailable",
            status="AVAILABLE",
        )
    with pytest.raises(OrthogonalEvidenceError, match="invalid symbol"):
        CorporateAnnouncementUnavailable(
            source="nse-announcements",
            symbol="bad symbol",
            first_observed_at_ist=observed,
            missing_reason="broadcast timestamp unavailable",
        )
    with pytest.raises(OrthogonalEvidenceError, match="invalid isin"):
        CorporateAnnouncementUnavailable(
            source="nse-announcements",
            symbol="INFY",
            first_observed_at_ist=observed,
            missing_reason="broadcast timestamp unavailable",
            isin="BAD",
        )
    with pytest.raises(OrthogonalEvidenceError, match="invalid attachment_url"):
        CorporateAnnouncementUnavailable(
            source="nse-announcements",
            symbol="INFY",
            first_observed_at_ist=observed,
            missing_reason="broadcast timestamp unavailable",
            attachment_url="notaurl",
        )
    with pytest.raises(OrthogonalEvidenceError, match="subject"):
        CorporateAnnouncementUnavailable(
            source="nse-announcements",
            symbol="INFY",
            first_observed_at_ist=observed,
            missing_reason="broadcast timestamp unavailable",
            subject=" ",
        )
    with pytest.raises(OrthogonalEvidenceError, match="timezone-aware"):
        CorporateAnnouncementUnavailable(
            source="nse-announcements",
            symbol="INFY",
            first_observed_at_ist=datetime(2026, 12, 29, 9, 16),
            missing_reason="broadcast timestamp unavailable",
        )


def test_fii_dii_flow_accepts_decimal_inputs_and_tolerance() -> None:
    flow = FiiDiiFlowVintage(
        session=date(2026, 12, 28),
        category=" DII ",
        buy_value_cr="100",
        sell_value_cr=150,
        net_value_cr=Decimal("-50.00"),
        vintage_type="final",
    )
    assert flow.category == "DII"
    assert flow.buy_value_cr == Decimal("100")
    assert flow.sell_value_cr == Decimal("150")
    assert flow.net_value_cr == Decimal("-50.00")
    assert flow.vintage_type is VintageType.FINAL
    rounded = FiiDiiFlowVintage(
        session=date(2026, 12, 28),
        category="FII",
        buy_value_cr=100,
        sell_value_cr=50,
        net_value_cr=50.01,
        vintage_type=VintageType.PROVISIONAL,
    )
    assert rounded.net_value_cr == Decimal("50.01")

    bad_cases: list[tuple[dict[str, Any], str]] = [
        (
            {
                "session": datetime(2026, 12, 28),
                "category": "FII",
                "buy_value_cr": 1,
                "sell_value_cr": 1,
                "net_value_cr": 0,
                "vintage_type": "FINAL",
            },
            "invalid flow session",
        ),
        (
            {
                "session": date(2026, 12, 28),
                "category": " ",
                "buy_value_cr": 1,
                "sell_value_cr": 1,
                "net_value_cr": 0,
                "vintage_type": "FINAL",
            },
            "category",
        ),
        (
            {
                "session": date(2026, 12, 28),
                "category": "FII",
                "buy_value_cr": True,
                "sell_value_cr": 1,
                "net_value_cr": 0,
                "vintage_type": "FINAL",
            },
            "buy_value_cr",
        ),
        (
            {
                "session": date(2026, 12, 28),
                "category": "FII",
                "buy_value_cr": "NaN",
                "sell_value_cr": 1,
                "net_value_cr": 0,
                "vintage_type": "FINAL",
            },
            "buy_value_cr",
        ),
        (
            {
                "session": date(2026, 12, 28),
                "category": "FII",
                "buy_value_cr": 1,
                "sell_value_cr": -1,
                "net_value_cr": 0,
                "vintage_type": "FINAL",
            },
            "buy or sell",
        ),
        (
            {
                "session": date(2026, 12, 28),
                "category": "FII",
                "buy_value_cr": 1,
                "sell_value_cr": 1,
                "net_value_cr": "Infinity",
                "vintage_type": "FINAL",
            },
            "net_value_cr",
        ),
        (
            {
                "session": date(2026, 12, 28),
                "category": "FII",
                "buy_value_cr": 2,
                "sell_value_cr": 1,
                "net_value_cr": 1,
                "vintage_type": "REVISED",
            },
            "invalid vintage_type",
        ),
        (
            {
                "session": date(2026, 12, 28),
                "category": "FII",
                "buy_value_cr": 2,
                "sell_value_cr": 1,
                "net_value_cr": 1.02,
                "vintage_type": "FINAL",
            },
            "buy minus sell",
        ),
    ]
    for values, match in bad_cases:
        with pytest.raises(OrthogonalEvidenceError, match=match):
            FiiDiiFlowVintage(**values)
