"""Deterministic synthetic tests for the read-only historical data audit."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import sys
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from swing_trading_ai_assistant.historical_evaluation import research_profiles
from swing_trading_ai_assistant.market_data.schedule_evidence import (
    ExpectedSessionSchedule,
    ScheduleClosure,
    ScheduleSession,
    canonical_schedule_bytes,
)

RESEARCH = Path(__file__).resolve().parents[2] / "research" / "rotation_challenger"
sys.path.insert(0, str(RESEARCH))
import historical_data_audit as audit  # noqa: E402


def _checked_isin(base11: str) -> str:
    if len(base11) != 11:
        raise ValueError("ISIN base must contain eleven characters")
    for digit in "0123456789":
        candidate = base11 + digit
        digits = "".join(
            str(ord(character) - 55) if character.isalpha() else character
            for character in candidate
        )
        total = 0
        for index, character in enumerate(reversed(digits)):
            value = int(character)
            if index % 2:
                value *= 2
                value = value // 10 + value % 10
            total += value
        if total % 10 == 0:
            return candidate
    raise ValueError("no ISIN check digit found")


def _zip_bytes(member: str, lines: list[str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member, "\n".join(lines) + "\n")
    return buffer.getvalue()


def _write_raw_session(
    root: Path,
    *,
    session: str,
    format_name: str,
    member: str,
    lines: list[str],
    url: str,
) -> bytes:
    body = _zip_bytes(member, lines)
    digest = hashlib.sha256(body).hexdigest()
    folder = (
        root
        / "bhavcopy-raw"
        / "source=nse-cm"
        / f"format={format_name}"
        / f"session={session}"
    )
    folder.mkdir(parents=True)
    (folder / f"{digest}.zip").write_bytes(body)
    (folder / f"{digest}.json").write_text(
        json.dumps(
            {
                "bytes": len(body),
                "format": format_name,
                "schema": "nse-bhavcopy-raw@v1",
                "session": session,
                "sha256": digest,
                "url": url,
            }
        )
    )
    return body


def _write_action_snapshot(directory: Path, payload: object) -> Path:
    raw = json.dumps(payload).encode()
    digest = hashlib.sha256(raw).hexdigest()
    path = directory / f"{digest}.json"
    path.write_bytes(raw)
    return path


def _write_adjusted_request(
    root: Path,
    request_id: str,
    rows: list[dict[str, Any]],
    *,
    provider: str = "nse-bhavcopy",
    adjustment_basis: str = "SPLIT_AND_BONUS_ADJUSTED",
    corporate_action_sha256: str = "f" * 64,
    retrieved_at: str = "2026-12-14T16:59:32+00:00",
) -> Path:
    path = (
        root
        / "adjusted_daily"
        / f"provider={provider}"
        / f"req={request_id}"
        / "data.parquet"
    )
    path.parent.mkdir(parents=True)
    sessions = [row["session"] for row in rows]
    table = pa.Table.from_pylist(rows)
    metadata = {
        b"schema_version": b"1",
        b"provider": provider.encode(),
        b"request_identity_sha256": request_id.encode(),
        b"adjustment_basis": adjustment_basis.encode(),
        b"corporate_action_sha256": corporate_action_sha256.encode(),
        b"retrieved_at": retrieved_at.encode(),
        b"from_session": min(sessions).isoformat().encode(),
        b"to_session": max(sessions).isoformat().encode(),
        b"row_count": str(len(rows)).encode(),
        b"isin": str(rows[0]["isin"]).encode(),
        b"symbol": str(rows[0]["symbol"]).encode(),
    }
    pq.write_table(table.replace_schema_metadata(metadata), path)
    return path


def _legacy_lines(with_isin: bool, stamp: str, symbols: tuple[str, ...]) -> list[str]:
    if with_isin:
        header = (
            "SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,"
            "TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,"
        )
        rows = [
            f"{symbol},EQ,100,105,95,102,102,100,1000,102000,{stamp},5,{isin},"
            for symbol, isin in zip(
                symbols, ("INE0001A0103", "INE0002A0102"), strict=True
            )
        ]
    else:
        header = (
            "SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,"
            "TOTTRDVAL,TIMESTAMP,"
        )
        rows = [
            f"{symbol},EQ,100,105,95,102,102,100,1000,102000,{stamp},"
            for symbol in symbols
        ]
    return [header, *rows]


def _make_fixture(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    root = tmp_path / "data"
    cache = tmp_path / "cache"
    official_index_dir = tmp_path / "official"
    research = tmp_path / "research"
    for path in (root, cache, official_index_dir, research):
        path.mkdir(parents=True)

    _write_raw_session(
        root,
        session="2010-01-04",
        format_name="legacy",
        member="cm04JAN2010bhav.csv",
        lines=_legacy_lines(False, "04-JAN-2010", ("ABC",)),
        url="https://nsearchives.nseindia.com/content/historical/EQUITIES/2010/JAN/cm04JAN2010bhav.csv.zip",
    )
    _write_raw_session(
        root,
        session="2011-06-22",
        format_name="legacy",
        member="cm22JUN2011bhav.csv",
        lines=_legacy_lines(True, "22-JUN-2011", ("ABC", "XYZ")),
        url="https://nsearchives.nseindia.com/content/historical/EQUITIES/2011/JUN/cm22JUN2011bhav.csv.zip",
    )
    raw_2015 = _write_raw_session(
        root,
        session="2015-01-30",
        format_name="legacy",
        member="cm30JAN2015bhav.csv",
        lines=_legacy_lines(True, "30-JAN-2015", ("ABC", "XYZ")),
        url="https://nsearchives.nseindia.com/content/historical/EQUITIES/2015/JAN/cm30JAN2015bhav.csv.zip",
    )
    raw_2015_digest = hashlib.sha256(raw_2015).hexdigest()
    _write_raw_session(
        root,
        session="2020-07-13",
        format_name="legacy",
        member="cm13JUL2020bhav.csv",
        lines=_legacy_lines(True, "13-Jul-20", ("ABC", "XYZ")),
        url="https://nsearchives.nseindia.com/content/historical/EQUITIES/2020/JUL/cm13JUL2020bhav.csv.zip",
    )
    udiff_header = (
        "TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,"
        "XpryDt,FininstrmActlXpryDt,StrkPric,OptnTp,FinInstrmNm,OpnPric,HghPric,"
        "LwPric,ClsPric,LastPric,PrvsClsgPric,UndrlygPric,SttlmPric,OpnIntrst,"
        "ChngInOpnIntrst,TtlTradgVol,TtlTrfVal,TtlNbOfTxsExctd,SsnId,NewBrdLotQty,"
        "Rmks,Rsvd01,Rsvd02,Rsvd03,Rsvd04,"
    )
    udiff_row = (
        "2024-01-01,2024-01-01,CM,NSE,STK,1,INE0001A0103,ABC,EQ,,,"
        ",,ABC Ltd,100,105,95,102,102,100,,102,,,1000,102000,5,F1,1,,,,,"
    )
    derivative = (
        "2024-01-01,2024-01-01,CM,NSE,OPT,2,,,,,,100,,OPT,,,,,,,,,,,,0,0,0,F1,1,,,,,"
    )
    _write_raw_session(
        root,
        session="2024-01-01",
        format_name="udiff",
        member="BhavCopy_NSE_CM_0_0_0_20240101_F_0000.csv",
        lines=[udiff_header, udiff_row, derivative],
        url="https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20240101_F_0000.csv.zip",
    )
    _write_raw_session(
        root,
        session="2026-11-08",
        format_name="udiff",
        member="BhavCopy_NSE_CM_0_0_0_20261108_F_0000.csv",
        lines=[
            udiff_header,
            udiff_row.replace("2024-01-01", "2026-11-08"),
        ],
        url="https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20261108_F_0000.csv.zip",
    )

    # Optional legacy cache: one new 2009 session, one exact overlap, one bad hash.
    cache_raw = cache / "raw-2009"
    cache_raw.mkdir()
    old = _zip_bytes(
        "cm02JAN2009bhav.csv",
        _legacy_lines(False, "02-JAN-2009", ("OLD",)),
    )
    (cache_raw / "2009-01-02.zip").write_bytes(old)
    overlap_folder = (
        root / "bhavcopy-raw" / "source=nse-cm" / "format=legacy" / "session=2011-06-22"
    )
    overlap_body = next(overlap_folder.glob("*.zip")).read_bytes()
    cache_2011 = cache / "raw-2011"
    cache_2011.mkdir()
    (cache_2011 / "2011-06-22.zip").write_bytes(overlap_body)
    old_digest = hashlib.sha256(old).hexdigest()
    overlap_digest = hashlib.sha256(overlap_body).hexdigest()
    (cache / "inventory.json").write_text(
        json.dumps(
            {
                "status": "raw_only_not_identity_admitted",
                "sha256": {
                    "raw-2009/2009-01-02.zip": old_digest,
                    "raw-2011/2011-06-22.zip": overlap_digest,
                },
            }
        )
    )
    (cache / "fetch-2009.jsonl").write_text(
        json.dumps({"date": "2009-01-02", "status": "cached", "sha256": old_digest})
        + "\n"
        + json.dumps({"summary": {"cached": 1, "not_found": 0, "failed": 0}})
        + "\n"
    )
    (cache / "fetch-2011.jsonl").write_text(
        json.dumps(
            {
                "date": "2011-06-22",
                "status": "cached",
                "sha256": overlap_digest,
            }
        )
        + "\n"
        + json.dumps({"summary": {"cached": 1, "not_found": 0, "failed": 0}})
        + "\n"
    )

    # Corporate actions: duplicate snapshots and both parseable and non-price events.
    ca_dir = root / "corporate-actions" / "source=nse" / "year=2013"
    ca_dir.mkdir(parents=True)
    events = [
        {
            "symbol": "ABC",
            "series": "EQ",
            "isin": "INE0001A0103",
            "exDate": "03-Jan-2013",
            "subject": "Face Value Split From Rs 10 To Re 1",
        },
        {
            "symbol": "XYZ",
            "series": "EQ",
            "isin": "INE0002A0102",
            "exDate": "05-Jan-2013",
            "subject": "Dividend - Rs 2 Per Share",
        },
        {
            "symbol": "ABC",
            "series": "EQ",
            "isin": "INE0001A0103",
            "exDate": "10-Jan-2013",
            "subject": "Annual General Meeting",
        },
    ]
    _write_action_snapshot(ca_dir, events)
    _write_action_snapshot(ca_dir, events[:1])
    legacy_ca = cache / "corporate-actions" / "source=nse" / "year=2012"
    legacy_ca.mkdir(parents=True)
    _write_action_snapshot(
        legacy_ca,
        [
            {
                "symbol": "OLD",
                "series": "EQ",
                "isin": "INE0003A0101",
                "exDate": "02-Jan-2012",
                "subject": "Bonus 1:1",
            }
        ],
    )

    # Adjusted daily parquet files with metadata and both identity-change indicators.
    rows = [
        {
            "isin": "INE0001A0103",
            "exchange": "NSE",
            "symbol": "ABC",
            "session": date(2014, 1, 2),
            "open": 100.0,
            "high": 105.0,
            "low": 95.0,
            "close": 102.0,
            "volume": 1000,
            "source_open": "100",
            "source_high": "105",
            "source_low": "95",
            "source_close": "102",
            "source_adjusted_close": "51",
            "source_adjustment_factor": "0.5",
            "source_isin": "INE0001A0194",
            "source_symbol": "ABC-OLD",
            "source_series": "EQ",
            "as_of": date(2026, 12, 14),
        },
        {
            "isin": "INE0002A0102",
            "exchange": "NSE",
            "symbol": "XYZ",
            "session": date(2014, 1, 2),
            "open": 50.0,
            "high": 52.0,
            "low": 49.0,
            "close": 51.0,
            "volume": 500,
            "source_open": "50",
            "source_high": "52",
            "source_low": "49",
            "source_close": "51",
            "source_adjusted_close": "51",
            "source_adjustment_factor": "1.0",
            "source_isin": "INE0002A0102",
            "source_symbol": "XYZ",
            "source_series": "BE",
            "as_of": date(2026, 12, 14),
        },
    ]
    for index, row in enumerate(rows, start=1):
        request_id = f"{index:064x}"
        parquet = (
            root
            / "adjusted_daily"
            / "provider=nse-bhavcopy"
            / f"req={request_id}"
            / "data.parquet"
        )
        parquet.parent.mkdir(parents=True)
        table = pa.Table.from_pylist([row])
        table = table.replace_schema_metadata(
            {
                b"schema_version": b"1",
                b"provider": b"nse-bhavcopy",
                b"request_identity_sha256": request_id.encode(),
                b"adjustment_basis": b"SPLIT_AND_BONUS_ADJUSTED",
                b"corporate_action_sha256": b"f" * 64,
                b"retrieved_at": b"2026-12-14T16:59:32+00:00",
                b"from_session": b"2014-01-02",
                b"to_session": b"2014-01-02",
                b"row_count": b"1",
                b"isin": row["isin"].encode(),
                b"symbol": row["symbol"].encode(),
            }
        )
        pq.write_table(table, parquet)

    # Universe snapshots.
    monthly = root / "universe_snapshots" / "official-nifty500-monthly"
    monthly.mkdir(parents=True)
    monthly_symbols = [f"SYM{index:03d}" for index in range(500)]
    pdf_one = b"%PDF-1.4\nfirst\n"
    pdf_one_digest = hashlib.sha256(pdf_one).hexdigest()
    (monthly / f"{pdf_one_digest}.pdf").write_bytes(pdf_one)
    (monthly / "2013-05.json").write_text(
        json.dumps(
            {
                "month": "2013-05",
                "report_as_of": "2013-05-31",
                "status": "full_dated_report",
                "symbols": monthly_symbols,
                "pdf_sha256": pdf_one_digest,
                "source": "https://www.niftyindices.com/Indices_-_Market_Capitalisation_and_Weightage/indices_dataMay2013.zip",
                "retrieved_at": "2026-12-16T10:09:25+00:00",
                "http_status": 200,
            }
        )
    )
    (monthly / "2014-02.json").write_text(
        json.dumps(
            {
                "month": "2014-02",
                "status": "archive_without_nifty500_report",
                "source": "https://www.niftyindices.com/Indices_-_Market_Capitalisation_and_Weightage/indices_dataFeb2014.zip",
                "retrieved_at": "2026-12-16T10:09:25+00:00",
                "http_status": 200,
            }
        )
    )
    pdf_two = b"%PDF-1.4\nsecond\n"
    pdf_two_digest = hashlib.sha256(pdf_two).hexdigest()
    (monthly / f"{pdf_two_digest}.pdf").write_bytes(pdf_two)
    (monthly / "2014-02.nested-member-v1.json").write_text(
        json.dumps(
            {
                "month": "2014-02",
                "report_as_of": "2014-02-28",
                "status": "full_dated_report",
                "symbols": monthly_symbols,
                "pdf_sha256": pdf_two_digest,
                "source": "https://www.niftyindices.com/Indices_-_Market_Capitalisation_and_Weightage/indices_dataFeb2014.zip",
                "retrieved_at": "2026-12-16T10:09:25+00:00",
                "http_status": 200,
            }
        )
    )
    pdf_three = b"%PDF-1.4\nthird\n"
    pdf_three_digest = hashlib.sha256(pdf_three).hexdigest()
    (monthly / f"{pdf_three_digest}.pdf").write_bytes(pdf_three)
    (monthly / "2015-01.json").write_text(
        json.dumps(
            {
                "month": "2015-01",
                "report_as_of": "2015-01-30",
                "status": "full_dated_report",
                "symbols": monthly_symbols,
                "pdf_sha256": pdf_three_digest,
                "source": "https://www.niftyindices.com/Indices_-_Market_Capitalisation_and_Weightage/indices_dataJan2015.zip",
                "retrieved_at": "2026-12-16T10:09:25+00:00",
                "http_status": 200,
            }
        )
    )
    (monthly / "2021-03.json").write_text(
        json.dumps(
            {
                "month": "2021-03",
                "status": "invalid_report",
                "error": "invalid report",
                "source": "https://www.niftyindices.com/Indices_-_Market_Capitalisation_and_Weightage/indices_dataMar2021.zip",
                "retrieved_at": "2026-12-16T10:09:25+00:00",
                "http_status": 200,
            }
        )
    )
    recovered_lines = [
        "Date,Index Name,Symbol,Security Name,Industry,Close Price,"
        "Index MCap(Rs. Crores),Weightage(%)",
        *[
            f"18-04-2013,CNX 500,SYM{index:03d},Company {index},IT,100,1,1"
            for index in range(500)
        ],
    ]
    recovered_bytes = ("\n".join(recovered_lines) + "\n").encode()
    recovered_digest = hashlib.sha256(recovered_bytes).hexdigest()
    (monthly / f"{recovered_digest}.csv").write_bytes(recovered_bytes)
    captures = root / "universe_snapshots" / "official-nifty500-archive"
    captures.mkdir(parents=True)
    capture_lines = [
        "Company Name,Industry,Symbol,Series,ISIN Code",
        *[
            f"Company {index},IT,SYM{index:03d},EQ,"
            f"{_checked_isin(f'INE{index:04d}A{100 + index:03d}')}"
            for index in range(500)
        ],
    ]
    raw_capture = ("\n".join(capture_lines) + "\n").encode()
    capture_digest = hashlib.sha256(raw_capture).hexdigest()
    (captures / f"{capture_digest}.raw").write_bytes(raw_capture)
    capture_cdx = base64.b32encode(
        hashlib.sha1(raw_capture, usedforsecurity=False).digest()
    ).decode()
    (captures / f"20220504103923-{capture_digest}.json").write_text(
        json.dumps(
            {
                "captured_at": "2022-05-04T10:39:23+00:00",
                "memento_datetime": "Wed, 04 May 2022 10:39:23 GMT",
                "original": "https://archives.nseindia.com/content/indices/ind_nifty500list.csv",
                "cdx_sha1_base32": capture_cdx,
                "body_sha256": capture_digest,
                "raw_filename": f"{capture_digest}.raw",
                "official_constituents": 500,
            }
        )
    )
    same = root / "universe_snapshots" / "same-session-nifty500"
    same.mkdir(parents=True)
    csv_bytes = ("\n".join(capture_lines) + "\n").encode()
    same_record = {
        "schema": "same-session-nifty500-source@v1",
        "session": "2026-12-21",
        "retrieved_at": "2026-12-21T11:15:53.865097+00:00",
        "nifty500_source_url": "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
        "nifty500_source_csv_base64": base64.b64encode(csv_bytes).decode(),
        "nifty500_source_sha256": hashlib.sha256(csv_bytes).hexdigest(),
    }
    same_bytes = json.dumps(same_record, sort_keys=True, separators=(",", ":")).encode()
    same_digest = hashlib.sha256(same_bytes).hexdigest()
    (same / f"{same_digest}.json").write_bytes(same_bytes)
    (root / "universe_snapshots" / "nifty500-current.json").write_text(
        json.dumps({**same_record, "same_session_record_sha256": same_digest})
    )
    pit = root / "universe_snapshots" / "point-in-time"
    pit.mkdir(parents=True)
    (pit / "2021-03-31.json").write_text(
        json.dumps(
            {
                "schema": "nifty-point-in-time-universe@v1",
                "effective_from": "2021-03-31",
                "effective_to": "2021-09-29",
                "members": ["ABC", "XYZ"],
                "evidence_quality": "THIRD_PARTY_DERIVED",
                "source": "niftyhistory.in",
                "retrieved_at": "2026-12-18T00:00:00+00:00",
                "source_url": "https://niftyhistory.in/download?index_type=Nifty%20200",
            }
        )
    )
    current_rows = [
        (
            f"CUR{index:03d}",
            _checked_isin(f"INE{2000 + index:04d}A{100 + index:03d}"),
        )
        for index in range(200)
    ]

    def current_csv(indices: list[int]) -> bytes:
        lines = [
            "Company Name,Industry,Symbol,Series,ISIN Code",
            *[
                f"Company {index},IT,{current_rows[index][0]},EQ,{current_rows[index][1]}"
                for index in indices
            ],
        ]
        return ("\n".join(lines) + "\n").encode()

    universe_payload: dict[str, Any] = {
        "schema": "retained-nifty-universe@v3",
        "retrieved_at": "2026-10-19T07:06:31.244559Z",
        "window_start": "2026-09-09",
        "window_end": "2026-10-15",
    }
    for label, indices, url in (
        (
            "nifty200",
            list(range(200)),
            "https://nsearchives.nseindia.com/content/indices/ind_nifty200list.csv",
        ),
        (
            "nifty100",
            list(range(100)),
            "https://nsearchives.nseindia.com/content/indices/ind_nifty100list.csv",
        ),
        (
            "nifty50",
            list(range(50)),
            "https://nsearchives.nseindia.com/content/indices/ind_nifty50list.csv",
        ),
        (
            "niftynext50",
            list(range(50, 100)),
            "https://nsearchives.nseindia.com/content/indices/ind_niftynext50list.csv",
        ),
    ):
        raw = current_csv(indices)
        universe_payload[f"{label}_source_csv_base64"] = base64.b64encode(raw).decode()
        universe_payload[f"{label}_source_sha256"] = hashlib.sha256(raw).hexdigest()
        universe_payload[f"{label}_source_url"] = url
    (root / "universe_snapshots" / "nifty-universe-v3.json").write_text(
        json.dumps(universe_payload)
    )

    # Verified index warmup receipt.
    backfill = root / "backfill"
    backfill.mkdir()
    raw_response = json.dumps(
        {
            "data": [
                {
                    "EOD_TIMESTAMP": "22-JUN-2011",
                    "EOD_CLOSE_INDEX_VAL": 100.0,
                    "EOD_INDEX_NAME": "CNX 500",
                }
            ]
        }
    )
    (backfill / "nifty500-index-price-2011-h2-verified.json").write_text(
        json.dumps(
            {
                "schema": "official-nifty500-price-warmup@v1",
                "responses": [
                    {
                        "start": "2011-06-22",
                        "end": "2011-06-22",
                        "url": "https://www.nseindia.com/api/historicalOr/indicesHistory?indexType=NIFTY+500&from=22-06-2011&to=22-06-2011",
                        "raw_response": raw_response,
                        "sha256": hashlib.sha256(raw_response.encode()).hexdigest(),
                        "row_count": 1,
                    }
                ],
            }
        )
    )

    # Calendar schedule with a closure that conflicts with a raw session.
    calendar = root / "calendar-schedules" / "sha256"
    calendar.mkdir(parents=True)
    schedule = ExpectedSessionSchedule(
        schema_version=3,
        source="nse-upstox-composed-calendar",
        source_release="composed-calendar@v1=" + "a" * 64,
        as_of=datetime(2026, 12, 21, 12, 0, tzinfo=UTC),
        timezone="Asia/Kolkata",
        covered_from=date(2026, 8, 1),
        covered_to=date(2026, 12, 21),
        sessions=(
            ScheduleSession(
                trade_date=date(2026, 11, 9),
                open_at=datetime(2026, 11, 9, 3, 45, tzinfo=UTC),
                close_at=datetime(2026, 11, 9, 10, 0, tzinfo=UTC),
                kind="REGULAR",
            ),
        ),
        closures=(
            ScheduleClosure(
                trade_date=date(2026, 11, 8),
                reason="NSE_CM_HOLIDAY:Diwali Laxmi Pujan*",
            ),
        ),
    )
    schedule_bytes = canonical_schedule_bytes(schedule)
    schedule_digest = hashlib.sha256(schedule_bytes).hexdigest()
    (calendar / f"{schedule_digest}.json").write_bytes(schedule_bytes)

    # Official index receipt files passed separately.
    price_response = json.dumps(
        {
            "data": [
                {
                    "EOD_TIMESTAMP": "01-JAN-2015",
                    "EOD_CLOSE_INDEX_VAL": 7000.0,
                    "EOD_INDEX_NAME": "CNX 500",
                }
            ]
        }
    )
    (official_index_dir / "official_nifty500_price.json").write_text(
        json.dumps(
            [
                {
                    "url": "https://www.nseindia.com/api/historicalOr/indicesHistory?indexType=NIFTY+500&from=01-01-2015&to=01-01-2015",
                    "start": "01-01-2015",
                    "end": "01-01-2015",
                    "raw_response": price_response,
                    "sha256": hashlib.sha256(price_response.encode()).hexdigest(),
                    "row_count": 1,
                }
            ]
        )
    )
    tri_response = json.dumps(
        [
            {
                "Index Name": "Nifty 500",
                "Date": "01 Jan 2015",
                "TotalReturnsIndex": "9000",
            }
        ]
    )
    (official_index_dir / "official_nifty500_tri.json").write_text(
        json.dumps(
            [
                {
                    "url": "https://www.niftyindices.com/BackPage/getTotalReturnIndexString",
                    "start": "01-Jan-2015",
                    "end": "01-Jan-2015",
                    "raw_response": tri_response,
                    "sha256": hashlib.sha256(tri_response.encode()).hexdigest(),
                    "row_count": 1,
                }
            ]
        )
    )
    special_csv = (
        "Index Name,Index Date,Open Index Value,High Index Value,Low Index Value,"
        "Closing Index Value,Points Change,Change(%),Volume,Turnover (Rs. Cr.),"
        "P/E,P/B,Div Yield\n"
        "Nifty 500,02-03-2024,100,101,99,100.5,0.5,0.5,1,1,1,1,1\n"
    )
    (official_index_dir / "official_nifty500_special_session.json").write_text(
        json.dumps(
            {
                "url": "https://nsearchives.nseindia.com/content/indices/ind_close_all_02032024.csv",
                "raw_response": special_csv,
                "sha256": hashlib.sha256(special_csv.encode()).hexdigest(),
            }
        )
    )

    # Research aggregate inputs.
    extractor_text = b"# synthetic extractor identity\n"
    (research / "industry_archive_audit.py").write_bytes(extractor_text)
    runner_text = b"# synthetic runner identity\n"
    (research / "industry_month_end.py").write_bytes(runner_text)
    industry_months: dict[str, Any] = {}
    year, month = 2014, 12
    while (year, month) <= (2026, 11):
        industry_months[f"{year:04d}-{month:02d}"] = {"gap": "no report"}
        month += 1
        if month == 13:
            year += 1
            month = 1
    industry_months["2015-01"] = {
        "as_of": "2015-01-30",
        "count": 500,
        "industries": 2,
        "largest_industry": "IT",
        "largest_industry_pct": 50.0,
        "pdf_sha256": pdf_three_digest,
        "row_digest": "c" * 64,
        "top_ten_pct": 100.0,
    }
    industry_payload = {
        "use": "retrospective_only",
        "publication_dates_verified": False,
        "extractor_sha256": hashlib.sha256(extractor_text).hexdigest(),
        "months": industry_months,
    }
    industry_path = research / "industry_archive_audit_v1.json"
    industry_path.write_text(json.dumps(industry_payload))
    (research / "industry_month_end_v1.json").write_text(
        json.dumps(
            {
                "source": hashlib.sha256(industry_path.read_bytes()).hexdigest(),
                "runner": hashlib.sha256(runner_text).hexdigest(),
                "months": {
                    "2015-01-30": {
                        "month": "2015-01",
                        "report_date": "2015-01-30",
                        "bhavcopy_sha256": raw_2015_digest,
                        "matched": 500,
                        "total": 500,
                        "missing_pct": 0.0,
                        "binding_digest": "d" * 64,
                    }
                },
            }
        )
    )
    (research / "historical_membership_notices.csv").write_text(
        "index,published,effective,state_change,symbol,source\n"
        "nifty200,2015-02-20,2015-03-27,add,ABC,"
        "https://www.niftyindices.com/Press_Release/ind_prs20022015.pdf\n"
        "nifty500,2015-02-20,2015-03-27,remove,XYZ,"
        "https://www.niftyindices.com/Press_Release/ind_prs20022015.pdf\n"
    )
    (research / "membership_daily_coverage.csv").write_text(
        "universe,session,admitted_members,priced_members,added_to_baseline,"
        "removed_from_baseline,positive_evidence,negative_evidence,"
        "known_member_not_admitted,retained_default_without_evidence,official_snapshot\n"
        "nifty200,2015-01-01,200,100,0,0,1,0,0,199,False\n"
        "nifty500,2015-01-01,500,400,0,0,1,0,0,499,False\n"
    )
    return root, cache, official_index_dir, research


def test_audit_scans_actual_records_and_emits_sanitized_deterministic_output(
    tmp_path: Path,
) -> None:
    root, cache, official_index_dir, research = _make_fixture(tmp_path)
    payload = audit.run_audit(
        root,
        legacy_cache=cache,
        official_index_dir=official_index_dir,
        research_dir=research,
    )
    first = json.dumps(payload, sort_keys=True)
    second = json.dumps(
        audit.run_audit(
            root,
            legacy_cache=cache,
            official_index_dir=official_index_dir,
            research_dir=research,
        ),
        sort_keys=True,
    )
    assert first == second
    assert str(tmp_path) not in first
    assert str(Path.home()) not in first
    assert "C:\\" not in first
    for forbidden in (
        "ABC",
        "XYZ",
        "OLD",
        "INE0001A0103",
        "INE0002A0102",
        "INE0003A0101",
        "102000",
    ):
        assert forbidden not in first
    assert payload["scope"]["read_only"] is True

    raw = payload["raw_nse_bhavcopy"]
    data_root = raw["data_root"]
    assert data_root["sessions"] == 6
    assert data_root["integrity"]["sidecar_and_digest_errors"] == 0
    assert data_root["by_year"]["2010"]["sessions_without_isin"] == 1
    assert data_root["by_year"]["2010"]["missing_isin_rows"] == 1
    assert data_root["by_year"]["2011"]["distinct_eq_isins"] == 2
    assert data_root["by_year"]["2020"]["short_timestamp_rows"] == 2
    assert data_root["by_year"]["2024"]["formats"] == {"udiff": 1}
    assert data_root["by_year"]["2024"]["invalid_rows"] == 0
    assert data_root["by_year"]["2024"]["eq_rows"] == 1
    assert data_root["by_year"]["2026"]["eq_rows"] == 1
    assert data_root["weekend_session_dates"] == ["2026-11-08"]

    legacy = raw["legacy_cache"]
    assert legacy["overlap_with_data_root"]["overlapping_sessions"] == 1
    assert legacy["overlap_with_data_root"]["matching_sha256"] == 1
    assert legacy["overlap_with_data_root"]["unique_sessions_outside_data_root"] == 1
    assert legacy["manifest_verification"] == {
        "entries": 2,
        "matched": 2,
        "mismatches": 0,
    }
    assert legacy["fetch_log_digest_verification"] == {
        "checked": 2,
        "matched": 2,
        "mismatches": 0,
    }
    assert legacy["fetch_summaries"]["2009"]["reported_summary"]["failed"] == 0
    combined = raw["combined"]
    assert combined["sessions"] == 7
    assert combined["min_date"] == "2009-01-02"
    assert combined["max_date"] == "2026-11-08"
    assert combined["by_year"]["2009"]["sessions_without_isin"] == 1
    assert combined["verification"] == {
        "root_sidecar_digest_verified_sessions": 6,
        "cache_manifest_verified_zips": 2,
        "cache_fetch_log_verified_zips": 2,
        "overlap_root_sha256_matches": 1,
        "cache_only_sessions_without_provider_sidecar": 1,
    }

    adjusted = payload["adjusted_daily"]
    assert adjusted["files"] == 2
    assert adjusted["discovered_files"] == 2
    assert adjusted["unsupported_files"] == 0
    assert adjusted["unsupported_provider_counts"] == {}
    assert adjusted["unsupported_adjustment_basis_counts"] == {}
    assert adjusted["rows"] == 2
    assert adjusted["stored_rows"] == 2
    assert adjusted["distinct_isin_session_rows"] == 2
    assert adjusted["overlapping_isin_session_rows"] == 0
    assert adjusted["overlap_extra_rows"] == 0
    assert adjusted["overlap_differing_version_rows"] == 0
    assert adjusted["within_request_duplicate_rows"] == 0
    assert adjusted["by_year"]["2014"]["rows"] == 2
    assert adjusted["by_year"]["2014"]["stored_rows"] == 2
    assert adjusted["null_adjusted_close"] == 0
    assert adjusted["null_factor"] == 0
    assert adjusted["missing_source_series_rows"] == 0
    assert adjusted["missing_corporate_action_sha_rows"] == 0
    assert adjusted["distinct_symbols"] == 2
    assert adjusted["identity_changed_rows"] == 1
    assert adjusted["symbol_changed_rows"] == 1
    assert adjusted["non_unit_factor_rows"] == 1
    assert adjusted["series"] == {"BE": 1, "EQ": 1}
    assert adjusted["metadata_row_count_mismatches"] == 0

    actions = payload["corporate_actions"]
    assert actions["unique_events"] == 4
    assert actions["total_snapshot_rows"] == 5
    assert actions["categories"]["split_or_bonus_factor"] == 2
    assert actions["categories"]["dividend_or_agm"] == 2
    assert actions["by_year"]["2013"]["months_present"] == 1

    universe = payload["universe_snapshots"]
    monthly = universe["nifty500_monthly_archive"]
    assert monthly["dated_roster_months_present"] == 4
    assert monthly["present_month_ranges"] == [
        ["2013-04", "2013-05"],
        ["2014-02", "2014-02"],
        ["2015-01", "2015-01"],
    ]
    assert monthly["pdf_files"] == 3
    assert monthly["mapped_pdf_digests"] == 3
    assert monthly["unmatched_pdf_digests"] == []
    assert monthly["unreferenced_pdf_files"] == []
    assert monthly["roster_symbol_counts"] == {500: 4}
    assert universe["nifty500_web_archive_captures"]["captures"] == 1
    assert universe["nifty500_web_archive_captures"]["parsed_row_counts"] == {500: 1}
    assert universe["same_session_nifty500"]["member_counts"] == [500]
    assert universe["nifty200_point_in_time"]["evidence_quality"] == {
        "THIRD_PARTY_DERIVED": 1
    }
    assert (
        universe["current_snapshots"]["nifty-universe-v3.json:nifty200"]["rows"] == 200
    )
    assert (
        universe["current_snapshots"]["nifty500-current.json:nifty500"]["rows"] == 500
    )
    assert universe["historical_membership_notices"]["rows"] == 2
    assert universe["membership_daily_coverage"]["nifty200"]["sessions"] == 1
    assert universe["membership_daily_coverage"]["nifty500"]["sessions"] == 1

    index = payload["index_benchmarks"]
    assert index["verified_nifty500_price_warmup"]["2011_h2"]["unique_dates"] == 1
    assert index["official_nifty500_receipts"]["price_2015_2026"]["unique_dates"] == 1
    assert index["official_nifty500_receipts"]["tri_2015_2026"]["unique_dates"] == 1
    assert (
        index["official_nifty500_receipts"]["special_session"]["min_date"]
        == "2024-03-02"
    )
    assert index["nifty200_index_benchmark"] == {"retained": False}

    calendars = payload["calendars"]
    assert calendars["unique_session_dates"] == 1
    assert calendars["calendar_session_dates_missing_from_raw"] == ["2026-11-09"]
    assert calendars["raw_sessions_missing_from_calendar"] == ["2026-11-08"]
    assert calendars["holiday_closure_conflicts_with_raw"] == ["2026-11-08"]
    assert calendars["coverage_continuous"] is True
    assert calendars["cross_schedule_conflicts"] == 0
    assert calendars["authoritative_historical_calendar_retained"] is False

    industry = payload["sector_industry"]
    assert industry["archive_audit"]["verified_months"] == 1
    assert industry["archive_audit"]["gap_months"] == 143
    assert industry["archive_audit"]["months_total"] == 144
    assert industry["archive_audit"]["extractor_binding_verified"] is True
    assert industry["month_end_binding"]["months"] == 1
    assert industry["month_end_binding"]["source_binding_verified"] is True
    assert industry["early_monthly_csv_with_industry"] is True

    warmup = payload["profile_warmup"]
    assert set(warmup["profiles"]) == set(research_profiles.ALL_PROFILES)
    assert (
        warmup["profiles"]["swing-growth-v3"]["minimum_bars_including_decision"] == 120
    )
    assert warmup["profiles"]["default"]["minimum_bars_including_decision"] == 252
    assert warmup["profiles"]["fast"]["minimum_bars_including_decision"] == 241

    matrix = payload["coverage_matrix"]
    assert [row["year"] for row in matrix] == list(range(2004, 2027))
    row_2024 = next(row for row in matrix if row["year"] == 2024)
    assert row_2024["nifty500_index_price_sessions"] == 1
    assert row_2024["nifty500_tri_sessions"] == 0
    row_2010 = next(row for row in matrix if row["year"] == 2010)
    assert row_2010["raw_ohlcv_status"] == "observed_legacy_without_isin"


def test_sidecar_mismatch_fails_closed(tmp_path: Path) -> None:
    root, _cache, _official, _research = _make_fixture(tmp_path)
    sidecar = next(
        (
            root
            / "bhavcopy-raw"
            / "source=nse-cm"
            / "format=legacy"
            / "session=2011-06-22"
        ).glob("*.json")
    )
    payload = json.loads(sidecar.read_text())
    payload["sha256"] = "0" * 64
    sidecar.write_text(json.dumps(payload))
    with pytest.raises(audit.AuditError, match="SIDECAR_MISMATCH"):
        audit.run_audit(root, research_dir=_research)


def test_missing_required_inputs_fail_closed(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(audit.AuditError, match="required retained data"):
        audit.run_audit(empty)
    root, cache, official, research = _make_fixture(tmp_path / "fixture")
    with pytest.raises(ValueError, match="data root"):
        audit.run_audit(tmp_path / "does-not-exist")
    with pytest.raises(ValueError, match="legacy cache"):
        audit.run_audit(
            root,
            legacy_cache=tmp_path / "missing-cache",
            research_dir=research,
        )
    with pytest.raises(ValueError, match="official index"):
        audit.run_audit(
            root,
            legacy_cache=cache,
            official_index_dir=tmp_path / "missing-official",
            research_dir=research,
        )
    payload = audit.run_audit(root, research_dir=research)
    assert payload["raw_nse_bhavcopy"]["legacy_cache"]["status"] == "not_provided"
    assert payload["index_benchmarks"]["official_nifty500_receipts"] == {
        "status": "official_index_directory_not_provided"
    }


def test_cli_writes_json_and_csv(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, cache, official_index_dir, research = _make_fixture(tmp_path)
    output_json = tmp_path / "out" / "inventory.json"
    output_csv = tmp_path / "out" / "matrix.csv"
    exit_code = audit.main(
        [
            "--data-root",
            str(root),
            "--legacy-cache",
            str(cache),
            "--official-index-dir",
            str(official_index_dir),
            "--research-dir",
            str(research),
            "--output-json",
            str(output_json),
            "--output-csv",
            str(output_csv),
        ]
    )
    assert exit_code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["schema"] == audit.SCHEMA
    assert summary["raw_combined_sessions"] == 7
    assert json.loads(output_json.read_text())["schema"] == audit.SCHEMA
    assert output_csv.read_text().startswith("year,raw_ohlcv_sessions,")


def test_output_paths_must_stay_outside_inputs(tmp_path: Path) -> None:
    root, cache, official_index_dir, research = _make_fixture(tmp_path)
    output_json = tmp_path / "out" / "inventory.json"
    output_csv = tmp_path / "out" / "matrix.csv"
    base_args = [
        "--data-root",
        str(root),
        "--legacy-cache",
        str(cache),
        "--official-index-dir",
        str(official_index_dir),
        "--research-dir",
        str(research),
        "--output-json",
        str(output_json),
        "--output-csv",
        str(output_csv),
    ]
    with pytest.raises(ValueError, match="outside input storage roots"):
        audit.main(
            [
                *base_args[:8],
                "--output-json",
                str(root / "inside.json"),
                "--output-csv",
                str(output_csv),
            ]
        )
    assert not (root / "inside.json").exists()
    with pytest.raises(ValueError, match="output paths must differ"):
        audit.main(
            [
                *base_args[:8],
                "--output-json",
                str(output_json),
                "--output-csv",
                str(output_json),
            ]
        )
    protected = research / "industry_archive_audit_v1.json"
    with pytest.raises(ValueError, match="overwrite research input"):
        audit.main(
            [
                *base_args[:8],
                "--output-json",
                str(output_json),
                "--output-csv",
                str(protected),
            ]
        )
    assert protected.read_text()
    for protected_name in (
        "industry_archive_audit.py",
        "industry_month_end.py",
        "portfolio_research.py",
    ):
        with pytest.raises(ValueError, match="overwrite research input"):
            audit.main(
                [
                    *base_args[:8],
                    "--output-json",
                    str(output_json),
                    "--output-csv",
                    str(research / protected_name),
                ]
            )


def test_corrupt_adjusted_parquet_fails_closed(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path)
    parquet = next((root / "adjusted_daily").glob("provider=*/req=*/data.parquet"))
    parquet.write_bytes(b"not parquet")
    with pytest.raises(audit.AuditError, match="adjusted daily parquet unreadable"):
        audit.run_audit(root, research_dir=research)


def test_tampered_index_receipt_fails_closed(tmp_path: Path) -> None:
    root, cache, official, research = _make_fixture(tmp_path)
    receipt = official / "official_nifty500_price.json"
    payload = json.loads(receipt.read_text())
    payload[0]["sha256"] = "0" * 64
    receipt.write_text(json.dumps(payload))
    with pytest.raises(audit.AuditError, match="digest mismatch"):
        audit.run_audit(
            root,
            legacy_cache=cache,
            official_index_dir=official,
            research_dir=research,
        )


def test_duplicate_index_date_fails_closed(tmp_path: Path) -> None:
    root, cache, official, research = _make_fixture(tmp_path)
    receipt = official / "official_nifty500_price.json"
    payload = json.loads(receipt.read_text())
    raw = json.loads(payload[0]["raw_response"])
    duplicate = dict(raw["data"][0])
    duplicate["EOD_CLOSE_INDEX_VAL"] = 7001.0
    raw["data"].append(duplicate)
    raw_text = json.dumps(raw)
    payload[0]["raw_response"] = raw_text
    payload[0]["sha256"] = hashlib.sha256(raw_text.encode()).hexdigest()
    payload[0]["row_count"] = 2
    receipt.write_text(json.dumps(payload))
    with pytest.raises(audit.AuditError, match="duplicate date"):
        audit.run_audit(
            root,
            legacy_cache=cache,
            official_index_dir=official,
            research_dir=research,
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [("EOD_INDEX_NAME", "NIFTY 50"), ("EOD_CLOSE_INDEX_VAL", -100)],
)
def test_invalid_index_identity_or_level_fails_closed(
    tmp_path: Path, field: str, value: object
) -> None:
    root, cache, official, research = _make_fixture(tmp_path / "case")
    receipt = official / "official_nifty500_price.json"
    payload = json.loads(receipt.read_text())
    raw = json.loads(payload[0]["raw_response"])
    raw["data"][0][field] = value
    raw_text = json.dumps(raw)
    payload[0]["raw_response"] = raw_text
    payload[0]["sha256"] = hashlib.sha256(raw_text.encode()).hexdigest()
    receipt.write_text(json.dumps(payload))
    with pytest.raises(audit.AuditError, match="parse invalid"):
        audit.run_audit(
            root,
            legacy_cache=cache,
            official_index_dir=official,
            research_dir=research,
        )


def test_invalid_monthly_roster_receipt_fails_closed(tmp_path: Path) -> None:
    root, cache, _official, research = _make_fixture(tmp_path / "symbols")
    receipt = root / "universe_snapshots" / "official-nifty500-monthly" / "2013-05.json"
    payload = json.loads(receipt.read_text())
    payload["symbols"] = []
    receipt.write_text(json.dumps(payload))
    with pytest.raises(
        audit.AuditError, match="monthly roster receipt symbols invalid"
    ):
        audit.run_audit(root, legacy_cache=cache, research_dir=research)
    root2, cache2, _official2, research2 = _make_fixture(tmp_path / "pdf")
    receipt2 = (
        root2 / "universe_snapshots" / "official-nifty500-monthly" / "2013-05.json"
    )
    payload2 = json.loads(receipt2.read_text())
    payload2["pdf_sha256"] = "0" * 64
    receipt2.write_text(json.dumps(payload2))
    with pytest.raises(audit.AuditError, match="monthly roster PDF missing"):
        audit.run_audit(root2, legacy_cache=cache2, research_dir=research2)


def test_tampered_corporate_action_snapshot_fails_closed(tmp_path: Path) -> None:
    root, cache, _official, research = _make_fixture(tmp_path)
    snapshot = next(
        (root / "corporate-actions" / "source=nse" / "year=2013").glob("*.json")
    )
    payload = json.loads(snapshot.read_text())
    payload.append(
        {
            "symbol": "ABC",
            "series": "EQ",
            "isin": "INE0001A0103",
            "exDate": "15-Jan-2013",
            "subject": "Dividend - Rs 1 Per Share",
        }
    )
    snapshot.write_text(json.dumps(payload))
    with pytest.raises(
        audit.AuditError, match="corporate action snapshot digest mismatch"
    ):
        audit.run_audit(root, legacy_cache=cache, research_dir=research)


def test_invalid_calendar_receipts_fail_closed(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path / "digest")
    calendar = root / "calendar-schedules" / "sha256"
    path = next(calendar.glob("*.json"))
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(audit.AuditError, match="calendar schedule digest mismatch"):
        audit.run_audit(root, research_dir=research)
    root2, _cache2, _official2, research2 = _make_fixture(tmp_path / "schema")
    calendar2 = root2 / "calendar-schedules" / "sha256"
    for old in calendar2.glob("*.json"):
        old.unlink()
    invalid = b"{}"
    (calendar2 / f"{hashlib.sha256(invalid).hexdigest()}.json").write_bytes(invalid)
    with pytest.raises(audit.AuditError, match="calendar schedule invalid"):
        audit.run_audit(root2, research_dir=research2)


def test_duplicate_web_capture_roster_fails_closed(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path)
    capture_dir = root / "universe_snapshots" / "official-nifty500-archive"
    record_path = next(capture_dir.glob("2*.json"))
    record = json.loads(record_path.read_text())
    header = "Company Name,Industry,Symbol,Series,ISIN Code"
    row = "Company,IT,SYM000,EQ,INE0000A1000"
    raw = ("\n".join([header, *([row] * 500)]) + "\n").encode()
    digest = hashlib.sha256(raw).hexdigest()
    for old in capture_dir.glob("*.raw"):
        old.unlink()
    (capture_dir / f"{digest}.raw").write_bytes(raw)
    record["body_sha256"] = digest
    record["raw_filename"] = f"{digest}.raw"
    record["cdx_sha1_base32"] = base64.b32encode(
        hashlib.sha1(raw, usedforsecurity=False).digest()
    ).decode()
    record_path.unlink()
    (capture_dir / f"20220504103923-{digest}.json").write_text(json.dumps(record))
    with pytest.raises(audit.AuditError, match="member duplicate"):
        audit.run_audit(root, research_dir=research)


def test_missing_manifest_listed_cache_zip_fails_closed(tmp_path: Path) -> None:
    root, cache, _official, research = _make_fixture(tmp_path)
    (cache / "raw-2011" / "2011-06-22.zip").unlink()
    with pytest.raises(audit.AuditError, match="manifest-listed ZIP missing"):
        audit.run_audit(root, legacy_cache=cache, research_dir=research)


def test_tampered_capture_and_same_session_fail_closed(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path)
    capture = root / "universe_snapshots" / "official-nifty500-archive"
    raw = next(capture.glob("*.raw"))
    raw.write_bytes(b"changed")
    with pytest.raises(audit.AuditError, match="web archive capture digest mismatch"):
        audit.run_audit(root, research_dir=research)
    root2, _cache2, _official2, research2 = _make_fixture(tmp_path / "second")
    same = next((root2 / "universe_snapshots" / "same-session-nifty500").glob("*.json"))
    payload = json.loads(same.read_text())
    payload["nifty500_source_sha256"] = "0" * 64
    same.write_text(json.dumps(payload))
    with pytest.raises(audit.AuditError, match="same-session snapshot digest mismatch"):
        audit.run_audit(root2, research_dir=research2)


def test_tampered_cache_manifest_and_missing_official_file_fail_closed(
    tmp_path: Path,
) -> None:
    root, cache, official, research = _make_fixture(tmp_path)
    manifest_path = cache / "inventory.json"
    manifest = json.loads(manifest_path.read_text())
    first_key = next(iter(manifest["sha256"]))
    manifest["sha256"][first_key] = "0" * 64
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(audit.AuditError, match="manifest digest mismatch"):
        audit.run_audit(root, legacy_cache=cache, research_dir=research)
    root2, cache2, official2, research2 = _make_fixture(tmp_path / "missing")
    (official2 / "official_nifty500_tri.json").unlink()
    with pytest.raises(audit.AuditError, match="official index receipt missing"):
        audit.run_audit(
            root2,
            legacy_cache=cache2,
            official_index_dir=official2,
            research_dir=research2,
        )


def test_empty_or_invalid_raw_archive_fails_closed(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path)
    folder = (
        root / "bhavcopy-raw" / "source=nse-cm" / "format=legacy" / "session=2010-01-04"
    )
    for child in folder.iterdir():
        child.unlink()
    folder.rmdir()
    _write_raw_session(
        root,
        session="2010-01-04",
        format_name="legacy",
        member="cm04JAN2010bhav.csv",
        lines=_legacy_lines(False, "04-JAN-2010", ("ABC",))[:1],
        url="https://nsearchives.nseindia.com/content/historical/EQUITIES/2010/JAN/cm04JAN2010bhav.csv.zip",
    )
    with pytest.raises(audit.AuditError, match="CSV_EMPTY"):
        audit.run_audit(root, research_dir=research)


def test_invalid_legacy_fetch_log_fails_closed(tmp_path: Path) -> None:
    root, cache, _official, research = _make_fixture(tmp_path / "missing")
    (cache / "fetch-2011.jsonl").unlink()
    with pytest.raises(
        audit.AuditError, match="legacy cache fetch log missing ZIP entry"
    ):
        audit.run_audit(root, legacy_cache=cache, research_dir=research)
    root2, cache2, _official2, research2 = _make_fixture(tmp_path / "summary")
    fetch = cache2 / "fetch-2009.jsonl"
    payload = json.loads(fetch.read_text().splitlines()[-1])
    payload["summary"]["cached"] = 0
    fetch.write_text(
        "\n".join(fetch.read_text().splitlines()[:-1] + [json.dumps(payload)]) + "\n"
    )
    with pytest.raises(audit.AuditError, match="legacy cache fetch summary mismatch"):
        audit.run_audit(root2, legacy_cache=cache2, research_dir=research2)


def test_failed_legacy_fetch_records_are_reported_gaps(tmp_path: Path) -> None:
    root, cache, _official, research = _make_fixture(tmp_path / "gaps")
    fetch = cache / "fetch-2009.jsonl"
    lines = fetch.read_text().splitlines()
    summary = json.loads(lines[-1])
    summary["summary"]["failed"] = 2
    failed_records = [
        {"date": "2009-01-05", "http": 503, "status": "failed"},
        {"date": "2009-01-06", "status": "failed"},
    ]
    fetch.write_text(
        "\n".join(
            [
                lines[0],
                *(json.dumps(record) for record in failed_records),
                json.dumps(summary),
            ]
        )
        + "\n"
    )
    payload = audit.run_audit(root, legacy_cache=cache, research_dir=research)
    legacy = payload["raw_nse_bhavcopy"]["legacy_cache"]
    assert legacy["fetch_summaries"]["2009"]["logged_statuses"] == {
        "cached": 1,
        "failed": 2,
    }
    assert legacy["fetch_summaries"]["2009"]["reported_summary"]["failed"] == 2
    assert legacy["fetch_log_digest_verification"] == {
        "checked": 2,
        "matched": 2,
        "mismatches": 0,
    }
    assert payload["raw_nse_bhavcopy"]["combined"]["sessions"] == 7

    root2, cache2, _official2, research2 = _make_fixture(tmp_path / "malformed")
    fetch2 = cache2 / "fetch-2009.jsonl"
    lines2 = fetch2.read_text().splitlines()
    summary2 = json.loads(lines2[-1])
    summary2["summary"]["failed"] = 1
    fetch2.write_text(
        "\n".join(
            [
                lines2[0],
                json.dumps({"date": "2009-01-05", "http": 99, "status": "failed"}),
                json.dumps(summary2),
            ]
        )
        + "\n"
    )
    with pytest.raises(audit.AuditError, match="legacy cache fetch log invalid"):
        audit.run_audit(root2, legacy_cache=cache2, research_dir=research2)


def test_invalid_adjusted_daily_row_fails_closed(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path)
    parquet = next((root / "adjusted_daily").glob("provider=*/req=*/data.parquet"))
    table = pq.read_table(parquet)
    rows = table.to_pylist()
    rows[0]["close"] = -1.0
    updated = pa.Table.from_pylist(rows).replace_schema_metadata(table.schema.metadata)
    pq.write_table(updated, parquet)
    with pytest.raises(audit.AuditError, match="adjusted daily row invalid"):
        audit.run_audit(root, research_dir=research)


def test_adjusted_daily_duplicate_within_request_fails_closed(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path)
    parquet = next((root / "adjusted_daily").glob("provider=*/req=*/data.parquet"))
    table = pq.read_table(parquet)
    rows = table.to_pylist()
    duplicated = [rows[0], dict(rows[0])]
    metadata = dict(table.schema.metadata or {})
    metadata[b"row_count"] = str(len(duplicated)).encode()
    updated = pa.Table.from_pylist(duplicated).replace_schema_metadata(metadata)
    pq.write_table(updated, parquet)
    with pytest.raises(
        audit.AuditError, match="adjusted daily duplicate identity/session"
    ):
        audit.run_audit(root, research_dir=research)


def test_adjusted_daily_overlapping_requests_and_versions(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path / "ranges")
    first = sorted((root / "adjusted_daily").glob("provider=*/req=*/data.parquet"))[0]
    abc_row = pq.read_table(first).to_pylist()[0]
    next_row = dict(abc_row)
    next_row["session"] = date(2014, 1, 3)
    _write_adjusted_request(root, "3" * 64, [abc_row, next_row])
    payload = audit.run_audit(root, research_dir=research)
    adjusted = payload["adjusted_daily"]
    assert adjusted["files"] == 3
    assert adjusted["stored_rows"] == 4
    assert adjusted["rows"] == 3
    assert adjusted["distinct_isin_session_rows"] == 3
    assert adjusted["overlapping_isin_session_rows"] == 1
    assert adjusted["overlap_extra_rows"] == 1
    assert adjusted["overlap_differing_version_rows"] == 0
    assert adjusted["by_year"]["2014"]["rows"] == 3
    assert adjusted["by_year"]["2014"]["stored_rows"] == 4
    assert adjusted["by_year"]["2014"]["sessions"] == 2

    root2, _cache2, _official2, research2 = _make_fixture(tmp_path / "versions")
    first2 = sorted((root2 / "adjusted_daily").glob("provider=*/req=*/data.parquet"))[0]
    abc_row2 = pq.read_table(first2).to_pylist()[0]
    revised = dict(abc_row2)
    revised["as_of"] = date(2026, 12, 15)
    _write_adjusted_request(
        root2,
        "4" * 64,
        [revised],
        corporate_action_sha256="e" * 64,
        retrieved_at="2026-12-15T16:59:32+00:00",
    )
    payload2 = audit.run_audit(root2, research_dir=research2)
    adjusted2 = payload2["adjusted_daily"]
    assert adjusted2["files"] == 3
    assert adjusted2["stored_rows"] == 3
    assert adjusted2["rows"] == 2
    assert adjusted2["overlapping_isin_session_rows"] == 1
    assert adjusted2["overlap_extra_rows"] == 1
    assert adjusted2["overlap_differing_version_rows"] == 1
    assert adjusted2["by_year"]["2014"]["rows"] == 2
    assert adjusted2["by_year"]["2014"]["stored_rows"] == 3


def test_adjusted_daily_provider_contracts_and_unsupported_datasets(
    tmp_path: Path,
) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path)
    first = sorted((root / "adjusted_daily").glob("provider=*/req=*/data.parquet"))[0]
    abc_row = pq.read_table(first).to_pylist()[0]
    upstox_row = dict(abc_row)
    upstox_row.update(
        {
            "open": 50.0,
            "high": 52.5,
            "low": 47.5,
            "close": 51.0,
            "volume": 2000,
            "source_isin": None,
            "source_symbol": None,
            "source_series": None,
            "as_of": None,
            "source_adjusted_close": "51",
            "source_adjustment_factor": "0.5",
        }
    )
    _write_adjusted_request(
        root,
        "5" * 64,
        [upstox_row],
        provider="upstox",
        corporate_action_sha256="",
    )
    bharat_row = dict(abc_row)
    bharat_row.update(
        {
            "source_isin": None,
            "source_symbol": None,
            "source_series": None,
            "as_of": None,
            "source_adjusted_close": None,
            "source_adjustment_factor": None,
        }
    )
    _write_adjusted_request(
        root,
        "6" * 64,
        [bharat_row],
        provider="bharatstock",
        adjustment_basis="PROVIDER_REPORTED",
        corporate_action_sha256="",
    )
    _write_adjusted_request(
        root,
        "7" * 64,
        [dict(abc_row)],
        provider="unknown-provider",
        adjustment_basis="RAW",
        corporate_action_sha256="",
    )
    _write_adjusted_request(
        root,
        "8" * 64,
        [dict(abc_row)],
        provider="nse-bhavcopy",
        adjustment_basis="RAW",
    )
    payload = audit.run_audit(root, research_dir=research)
    adjusted = payload["adjusted_daily"]
    assert adjusted["files"] == 4
    assert adjusted["discovered_files"] == 6
    assert adjusted["unsupported_files"] == 2
    assert adjusted["unsupported_provider_counts"] == {
        "nse-bhavcopy": 1,
        "unknown-provider": 1,
    }
    assert adjusted["unsupported_adjustment_basis_counts"] == {"RAW": 2}
    assert adjusted["providers"] == {
        "bharatstock": 1,
        "nse-bhavcopy": 2,
        "upstox": 1,
    }
    assert adjusted["adjustment_basis"] == {
        "PROVIDER_REPORTED": 1,
        "SPLIT_AND_BONUS_ADJUSTED": 3,
    }
    assert adjusted["rows"] == 2
    assert adjusted["stored_rows"] == 4
    assert adjusted["overlapping_isin_session_rows"] == 1
    assert adjusted["overlap_extra_rows"] == 2
    assert adjusted["overlap_differing_version_rows"] == 1
    assert adjusted["missing_source_series_rows"] == 2
    assert adjusted["null_adjusted_close"] == 1
    assert adjusted["null_factor"] == 1
    assert adjusted["missing_corporate_action_sha_rows"] == 2
    assert adjusted["identity_changed_rows"] == 1
    assert adjusted["symbol_changed_rows"] == 1
    assert adjusted["non_eq_rows"] == 1
    assert adjusted["series"] == {"BE": 1, "EQ": 1}


def test_invalid_upstox_adjusted_row_fails_closed(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path)
    first = sorted((root / "adjusted_daily").glob("provider=*/req=*/data.parquet"))[0]
    abc_row = pq.read_table(first).to_pylist()[0]
    invalid_upstox = dict(abc_row)
    invalid_upstox.update(
        {
            "open": 100.0,
            "source_isin": None,
            "source_symbol": None,
            "source_series": None,
            "as_of": None,
            "source_adjusted_close": "51",
            "source_adjustment_factor": "0.5",
        }
    )
    _write_adjusted_request(
        root,
        "9" * 64,
        [invalid_upstox],
        provider="upstox",
        corporate_action_sha256="",
    )
    with pytest.raises(audit.AuditError, match="adjusted daily row invalid"):
        audit.run_audit(root, research_dir=research)


def test_corporate_action_year_and_event_validation_fail_closed(
    tmp_path: Path,
) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path / "year")
    ca_dir = root / "corporate-actions" / "source=nse" / "year=2014"
    ca_dir.mkdir(parents=True)
    _write_action_snapshot(
        ca_dir,
        [
            {
                "symbol": "ABC",
                "series": "EQ",
                "isin": "INE0001A0103",
                "exDate": "03-Jan-2013",
                "subject": "Dividend - Rs 1 Per Share",
            }
        ],
    )
    with pytest.raises(audit.AuditError, match="corporate action year mismatch"):
        audit.run_audit(root, research_dir=research)
    root2, _cache2, _official2, research2 = _make_fixture(tmp_path / "event")
    ca_dir2 = root2 / "corporate-actions" / "source=nse" / "year=2013"
    for old in ca_dir2.glob("*.json"):
        old.unlink()
    _write_action_snapshot(
        ca_dir2,
        [
            {
                "symbol": "ABC",
                "isin": "INE0001A0103",
                "exDate": "03-Jan-2013",
                "subject": "Dividend - Rs 1 Per Share",
            }
        ],
    )
    with pytest.raises(audit.AuditError, match="corporate action event invalid"):
        audit.run_audit(root2, research_dir=research2)


def test_point_in_time_snapshot_schema_fails_closed(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path)
    pit = root / "universe_snapshots" / "point-in-time" / "2021-03-31.json"
    pit.write_text("{}")
    with pytest.raises(audit.AuditError, match="point-in-time snapshot invalid"):
        audit.run_audit(root, research_dir=research)


def test_invalid_monthly_receipt_envelope_or_wrapped_pdf_fails_closed(
    tmp_path: Path,
) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path / "status")
    receipt = root / "universe_snapshots" / "official-nifty500-monthly" / "2013-05.json"
    payload = json.loads(receipt.read_text())
    payload["status"] = "unexpected_status"
    receipt.write_text(json.dumps(payload))
    with pytest.raises(audit.AuditError, match="monthly roster receipt status invalid"):
        audit.run_audit(root, research_dir=research)
    root2, _cache2, _official2, research2 = _make_fixture(tmp_path / "wrapped")
    wrapped = (
        root2 / "universe_snapshots" / "official-nifty500-monthly" / "2021-03.json"
    )
    wrapped_payload = json.loads(wrapped.read_text())
    pdf_digest = json.loads(
        (
            root2 / "universe_snapshots" / "official-nifty500-monthly" / "2013-05.json"
        ).read_text()
    )["pdf_sha256"]
    wrapped_payload["pdf_sha256"] = pdf_digest
    wrapped.write_text(json.dumps(wrapped_payload))
    with pytest.raises(audit.AuditError, match="wrapped roster PDF"):
        audit.run_audit(root2, research_dir=research2)


def test_web_capture_cdx_and_current_snapshot_fail_closed(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path / "cdx")
    capture_dir = root / "universe_snapshots" / "official-nifty500-archive"
    record_path = next(capture_dir.glob("2*.json"))
    record = json.loads(record_path.read_text())
    record["cdx_sha1_base32"] = "A" * 32
    record_path.write_text(json.dumps(record))
    with pytest.raises(audit.AuditError, match="web archive capture CDX mismatch"):
        audit.run_audit(root, research_dir=research)
    root2, _cache2, _official2, research2 = _make_fixture(tmp_path / "current")
    current = root2 / "universe_snapshots" / "nifty-universe-v3.json"
    payload = json.loads(current.read_text())
    payload["nifty100_source_url"] = "https://example.test/bad.csv"
    current.write_text(json.dumps(payload))
    with pytest.raises(audit.AuditError, match="current snapshot invalid"):
        audit.run_audit(root2, research_dir=research2)


def test_same_session_schema_fails_closed(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path)
    directory = root / "universe_snapshots" / "same-session-nifty500"
    old = next(directory.glob("*.json"))
    payload = json.loads(old.read_text())
    payload["schema"] = "different-schema"
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(raw).hexdigest()
    old.unlink()
    (directory / f"{digest}.json").write_bytes(raw)
    with pytest.raises(audit.AuditError, match="same-session snapshot invalid"):
        audit.run_audit(root, research_dir=research)


def test_notices_and_daily_membership_fail_closed(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path / "notice")
    notices = research / "historical_membership_notices.csv"
    notices.write_text(
        notices.read_text().replace(
            "https://www.niftyindices.com/Press_Release/ind_prs20022015.pdf",
            "https://example.test/a.pdf",
            1,
        )
    )
    with pytest.raises(audit.AuditError, match="membership notice invalid"):
        audit.run_audit(root, research_dir=research)
    root2, _cache2, _official2, research2 = _make_fixture(tmp_path / "daily")
    daily = research2 / "membership_daily_coverage.csv"
    daily.write_text(
        daily.read_text().replace(
            "nifty200,2015-01-01,200,100", "nifty200,2015-01-01,200,201"
        )
    )
    with pytest.raises(audit.AuditError, match="membership daily coverage row invalid"):
        audit.run_audit(root2, research_dir=research2)


def test_industry_record_and_month_end_binding_fail_closed(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path / "record")
    industry_path = research / "industry_archive_audit_v1.json"
    payload = json.loads(industry_path.read_text())
    payload["months"]["2015-01"] = {}
    industry_path.write_text(json.dumps(payload))
    with pytest.raises(audit.AuditError, match="industry archive record invalid"):
        audit.run_audit(root, research_dir=research)
    root2, _cache2, _official2, research2 = _make_fixture(tmp_path / "extractor")
    industry_path2 = research2 / "industry_archive_audit_v1.json"
    payload2 = json.loads(industry_path2.read_text())
    payload2["extractor_sha256"] = "0" * 64
    industry_path2.write_text(json.dumps(payload2))
    with pytest.raises(
        audit.AuditError, match="industry archive extractor binding mismatch"
    ):
        audit.run_audit(root2, research_dir=research2)
    root3, _cache3, _official3, research3 = _make_fixture(tmp_path / "month_end")
    month_end = research3 / "industry_month_end_v1.json"
    payload3 = json.loads(month_end.read_text())
    payload3["months"]["2015-01-30"] = {}
    month_end.write_text(json.dumps(payload3))
    with pytest.raises(audit.AuditError, match="industry month-end binding mismatch"):
        audit.run_audit(root3, research_dir=research3)


def test_index_window_and_special_session_validation_fail_closed(
    tmp_path: Path,
) -> None:
    root, _cache, official, research = _make_fixture(tmp_path / "warmup")
    warmup = root / "backfill" / "nifty500-index-price-2011-h2-verified.json"
    payload = json.loads(warmup.read_text())
    payload["responses"][0]["url"] = payload["responses"][0]["url"].replace(
        "to=22-06-2011", "to=23-06-2011"
    )
    warmup.write_text(json.dumps(payload))
    with pytest.raises(audit.AuditError, match="verified index receipt url mismatch"):
        audit.run_audit(root, official_index_dir=official, research_dir=research)
    root2, _cache2, official2, research2 = _make_fixture(tmp_path / "special")
    special_path = official2 / "official_nifty500_special_session.json"
    special = json.loads(special_path.read_text())
    raw = special["raw_response"].replace("02-03-2024", "03-03-2024")
    special["raw_response"] = raw
    special["sha256"] = hashlib.sha256(raw.encode()).hexdigest()
    special_path.write_text(json.dumps(special))
    with pytest.raises(audit.AuditError, match="special session date invalid"):
        audit.run_audit(root2, official_index_dir=official2, research_dir=research2)


def test_cross_schedule_calendar_conflict_fails_closed(tmp_path: Path) -> None:
    root, _cache, _official, research = _make_fixture(tmp_path)
    calendar = root / "calendar-schedules" / "sha256"
    conflict = ExpectedSessionSchedule(
        schema_version=3,
        source="nse-upstox-composed-calendar",
        source_release="composed-calendar@v1=" + "b" * 64,
        as_of=datetime(2026, 12, 21, 12, 0, tzinfo=UTC),
        timezone="Asia/Kolkata",
        covered_from=date(2026, 11, 8),
        covered_to=date(2026, 11, 9),
        sessions=(
            ScheduleSession(
                trade_date=date(2026, 11, 8),
                open_at=datetime(2026, 11, 8, 3, 45, tzinfo=UTC),
                close_at=datetime(2026, 11, 8, 10, 0, tzinfo=UTC),
                kind="REGULAR",
            ),
        ),
    )
    raw = canonical_schedule_bytes(conflict)
    (calendar / f"{hashlib.sha256(raw).hexdigest()}.json").write_bytes(raw)
    with pytest.raises(audit.AuditError, match="calendar schedule conflict"):
        audit.run_audit(root, research_dir=research)
