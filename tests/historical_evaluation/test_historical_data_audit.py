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

    # Corporate actions: duplicate snapshots and both parseable and non-price events.
    ca_dir = root / "corporate-actions" / "source=nse" / "year=2013"
    ca_dir.mkdir(parents=True)
    events = [
        {
            "symbol": "ABC",
            "isin": "INE0001A0103",
            "exDate": "03-Jan-2013",
            "subject": "Face Value Split From Rs 10 To Re 1",
        },
        {
            "symbol": "XYZ",
            "isin": "INE0002A0102",
            "exDate": "05-Jan-2013",
            "subject": "Dividend - Rs 2 Per Share",
        },
        {
            "symbol": "ABC",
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
                "isin": "INE0003A0101",
                "exDate": "02-Jan-2012",
                "subject": "Bonus 1:1",
            }
        ],
    )

    # Adjusted daily parquet with metadata and both identity-change indicators.
    parquet = (
        root / "adjusted_daily" / "provider=nse-bhavcopy" / "req=r1" / "data.parquet"
    )
    parquet.parent.mkdir(parents=True)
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
            "source_open": "200",
            "source_high": "210",
            "source_low": "190",
            "source_close": "204",
            "source_adjusted_close": "102",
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
    table = pa.Table.from_pylist(rows)
    table = table.replace_schema_metadata(
        {
            b"provider": b"nse-bhavcopy",
            b"adjustment_basis": b"SPLIT_AND_BONUS_ADJUSTED",
            b"corporate_action_sha256": b"abc",
            b"row_count": b"2",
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
            }
        )
    )
    (monthly / "2014-02.json").write_text(
        json.dumps({"status": "archive_without_nifty500_report"})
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
            }
        )
    )
    (monthly / "2021-03.json").write_text(json.dumps({"status": "invalid_report"}))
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
            f"Company {index},IT,SYM{index:03d},EQ,INE{index:04d}A{1000 + index:04d}"
            for index in range(500)
        ],
    ]
    raw_capture = ("\n".join(capture_lines) + "\n").encode()
    capture_digest = hashlib.sha256(raw_capture).hexdigest()
    (captures / f"{capture_digest}.raw").write_bytes(raw_capture)
    (captures / "capture.json").write_text(
        json.dumps(
            {
                "captured_at": "2022-05-04T10:39:23+00:00",
                "original": "https://archives.nseindia.com/content/indices/ind_nifty500list.csv",
                "body_sha256": capture_digest,
                "raw_filename": f"{capture_digest}.raw",
                "official_constituents": 500,
            }
        )
    )
    same = root / "universe_snapshots" / "same-session-nifty500"
    same.mkdir(parents=True)
    csv_bytes = ("\n".join(capture_lines) + "\n").encode()
    (same / "s.json").write_text(
        json.dumps(
            {
                "session": "2026-12-21",
                "nifty500_source_csv_base64": base64.b64encode(csv_bytes).decode(),
                "nifty500_source_sha256": hashlib.sha256(csv_bytes).hexdigest(),
            }
        )
    )
    pit = root / "universe_snapshots" / "point-in-time"
    pit.mkdir(parents=True)
    (pit / "2021-03-31.json").write_text(
        json.dumps(
            {
                "effective_from": "2021-03-31",
                "effective_to": "2021-09-29",
                "members": ["ABC", "XYZ"],
                "evidence_quality": "THIRD_PARTY_DERIVED",
                "source_url": "https://niftyhistory.in/download?index_type=Nifty%20200",
            }
        )
    )
    snapshot_csv = (
        b"Company Name,Industry,Symbol,Series,ISIN Code\n"
        b"ABC Ltd,IT,ABC,EQ,INE0001A0103\nXYZ Ltd,Energy,XYZ,EQ,INE0002A0102\n"
    )
    universe_payload: dict[str, Any] = {
        "retrieved_at": "2026-10-19T07:06:31Z",
        "window_start": "2026-09-09",
        "window_end": "2026-10-15",
    }
    universe_digest = hashlib.sha256(snapshot_csv).hexdigest()
    universe_b64 = base64.b64encode(snapshot_csv).decode()
    for label in ("nifty200", "nifty100", "nifty50", "niftynext50"):
        universe_payload[f"{label}_source_csv_base64"] = universe_b64
        universe_payload[f"{label}_source_sha256"] = universe_digest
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
    (research / "industry_archive_audit_v1.json").write_text(
        json.dumps(
            {
                "use": "retrospective_only",
                "publication_dates_verified": False,
                "months": {
                    "2014-12": {"as_of": "2014-12-31"},
                    "2022-04": {"gap": "no report"},
                },
            }
        )
    )
    (research / "industry_month_end_v1.json").write_text(
        json.dumps({"months": {"2015-01-30": {"as_of": "2015-01-30"}}})
    )
    (research / "historical_membership_notices.csv").write_text(
        "index,published,effective,state_change,symbol,source\n"
        "nifty200,2015-02-20,2015-03-27,add,ABC,https://example.test/a.pdf\n"
        "nifty500,2015-02-20,2015-03-27,remove,XYZ,https://example.test/a.pdf\n"
    )
    (research / "membership_daily_coverage.csv").write_text(
        "universe,session,admitted_members,priced_members,added_to_baseline,"
        "removed_from_baseline,positive_evidence,negative_evidence,"
        "known_member_not_admitted,retained_default_without_evidence,official_snapshot\n"
        "nifty200,2015-01-01,200,100,0,0,1,0,0,199,False\n"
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
    assert data_root["sessions"] == 5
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
        "checked": 1,
        "matched": 1,
        "mismatches": 0,
    }
    assert legacy["fetch_summaries"]["2009"]["reported_summary"]["failed"] == 0
    combined = raw["combined"]
    assert combined["sessions"] == 6
    assert combined["min_date"] == "2009-01-02"
    assert combined["max_date"] == "2026-11-08"
    assert combined["by_year"]["2009"]["sessions_without_isin"] == 1
    assert combined["verification"] == {
        "root_sidecar_digest_verified_sessions": 5,
        "cache_manifest_verified_zips": 2,
        "cache_fetch_log_verified_zips": 1,
        "overlap_root_sha256_matches": 1,
        "cache_only_sessions_without_provider_sidecar": 1,
    }

    adjusted = payload["adjusted_daily"]
    assert adjusted["files"] == 1
    assert adjusted["rows"] == 2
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
    assert monthly["dated_roster_months_present"] == 3
    assert monthly["present_month_ranges"] == [
        ["2013-04", "2013-05"],
        ["2014-02", "2014-02"],
    ]
    assert monthly["pdf_files"] == 2
    assert monthly["mapped_pdf_digests"] == 2
    assert monthly["unmatched_pdf_digests"] == []
    assert monthly["unreferenced_pdf_files"] == []
    assert monthly["roster_symbol_counts"] == {500: 3}
    assert universe["nifty500_web_archive_captures"]["captures"] == 1
    assert universe["nifty500_web_archive_captures"]["parsed_row_counts"] == {500: 1}
    assert universe["same_session_nifty500"]["member_counts"] == [500]
    assert universe["nifty200_point_in_time"]["evidence_quality"] == {
        "THIRD_PARTY_DERIVED": 1
    }
    assert universe["current_snapshots"]["nifty-universe-v3.json:nifty200"]["rows"] == 2
    assert universe["historical_membership_notices"]["rows"] == 2
    assert universe["membership_daily_coverage"]["nifty200"]["sessions"] == 1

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
    assert calendars["authoritative_historical_calendar_retained"] is False

    industry = payload["sector_industry"]
    assert industry["archive_audit"]["verified_months"] == 1
    assert industry["archive_audit"]["gap_months"] == 1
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
    assert summary["raw_combined_sessions"] == 6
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
    record_path = capture_dir / "capture.json"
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
    record_path.write_text(json.dumps(record))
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
    same = root2 / "universe_snapshots" / "same-session-nifty500" / "s.json"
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
