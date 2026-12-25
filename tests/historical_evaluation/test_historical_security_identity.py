"""Synthetic, network-free tests for historical security identity succession."""

from __future__ import annotations

import base64
import csv
import gzip
import hashlib
import io
import json
import os
import shutil
import stat
import sys
import zipfile
from datetime import UTC, date, datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "rotation_challenger"))
import historical_security_identity as identity  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
SCHEMA = "historical-security-identity@v1"
GAPS_SCHEMA = "historical-security-identity-gaps@v1"
NOTICE_SOURCE = "https://www.niftyindices.com/Press_Release/ind_prs19022010.pdf"
V2_ORIGINAL_500 = "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv"
V2_ORIGINAL_200 = "https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv"
ARCHIVE_ORIGINAL = "https://archives.nseindia.com/content/indices/ind_nifty500list.csv"
SAME_SESSION_URL = (
    "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
)
DIXON_ISSUER_URL = (
    "https://nsearchives.nseindia.com/corporate/"
    "DIXON_08032021162220_IntimationofRecordDate.pdf"
)
DIXON_CIRCULAR_URL = (
    "https://www.msei.in/SX-Content/Circulars/2021/March/Circular-10209.pdf"
)
NOTICE_HEADER = [
    "index",
    "published",
    "effective",
    "state_change",
    "symbol",
    "source",
    "source_text_line",
]
PRE2015_HEADER = [
    "index",
    "published",
    "effective",
    "state_change",
    "symbol",
    "company_name",
    "source",
    "source_text_line",
    "resolution",
]


def _module() -> Any:
    return identity


def _isin(number: int) -> str:
    return f"INE{number:03d}A0101{number % 10}"


# ---------------------------------------------------------------------------
# Synthetic fixture builders
# ---------------------------------------------------------------------------


def _write(path: Path, payload: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    return _write(
        path,
        (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode("utf-8"),
    )


def _session_url(session: date, fmt: str) -> str:
    if fmt == "legacy":
        month = session.strftime("%b").upper()
        return (
            "https://nsearchives.nseindia.com/content/historical/EQUITIES/"
            f"{session:%Y}/{month}/cm{session:%d}{month}{session:%Y}bhav.csv.zip"
        )
    return (
        "https://nsearchives.nseindia.com/content/cm/"
        f"BhavCopy_NSE_CM_0_0_0_{session:%Y%m%d}_F_0000.csv.zip"
    )


def _legacy_csv(rows: list[tuple[str, str, str]], *, session: str) -> bytes:
    header = (
        "SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,"
        "TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,"
    )
    lines = [header]
    stamp = date.fromisoformat(session).strftime("%d-%b-%Y").upper()
    for symbol, series, isin in rows:
        lines.append(
            f"{symbol},{series},10,11,9,10.5,10.5,10,100,1050,{stamp},5,{isin},"
        )
    return ("\n".join(lines) + "\n").encode("utf-8")


def _udiff_csv(
    rows: list[tuple[str, str, str, str]], *, session: str, header: str | None = None
) -> bytes:
    header = header or "TradDt,FinInstrmTp,ISIN,TckrSymb,SctySrs,FinInstrmNm,"
    lines = [header]
    for symbol, series, isin, name in rows:
        lines.append(f"{session},STK,{isin},{symbol},{series},{name},")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _bhavcopy_session(
    root: Path,
    fmt: str,
    session: str,
    csv_bytes: bytes,
    *,
    member_name: str | None = None,
    sidecar_overrides: dict[str, Any] | None = None,
    zip_bytes: bytes | None = None,
    sidecar_bytes_override: bytes | None = None,
    write_zip: bool = True,
    write_sidecar: bool = True,
) -> dict[str, Any]:
    day = date.fromisoformat(session)
    if zip_bytes is None:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            if member_name is None:
                if fmt == "legacy":
                    month = day.strftime("%b").upper()
                    member_name = f"cm{day:%d}{month}{day:%Y}bhav.csv"
                else:
                    member_name = f"BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv"
            archive.writestr(member_name, csv_bytes)
        zip_bytes = buffer.getvalue()
    digest = hashlib.sha256(zip_bytes).hexdigest()
    directory = (
        root / "bhavcopy-raw" / "source=nse-cm" / f"format={fmt}" / f"session={session}"
    )
    directory.mkdir(parents=True, exist_ok=True)
    if write_zip:
        _write(directory / f"{digest}.zip", zip_bytes)
    sidecar: dict[str, Any] = {
        "schema": "nse-bhavcopy-raw@v1",
        "session": session,
        "format": fmt,
        "url": _session_url(day, fmt),
        "sha256": digest,
        "bytes": len(zip_bytes),
        "parser": "nse-bhavcopy-parser@v1",
        "retrieved_at": "2026-12-16T10:09:39.140769+00:00",
    }
    if sidecar_overrides:
        sidecar.update(sidecar_overrides)
    sidecar_bytes = (
        sidecar_bytes_override
        if sidecar_bytes_override is not None
        else (json.dumps(sidecar, sort_keys=True) + "\n").encode("utf-8")
    )
    if write_sidecar:
        (directory / f"{digest}.json").write_bytes(sidecar_bytes)
    return {
        "directory": directory,
        "zip_path": directory / f"{digest}.zip",
        "sidecar_path": directory / f"{digest}.json",
        "sha256": digest,
        "sidecar": sidecar,
        "zip_bytes": zip_bytes,
    }


def _roster_rows(
    index: str, rows: list[tuple[Any, ...]]
) -> list[tuple[str, str, str, str, str]]:
    count = 500 if index == "nifty500" else 200
    parsed: list[tuple[str, str, str, str, str]] = []
    for row in rows:
        if len(row) == 3:
            company, symbol, isin = row
            parsed.append((company, "Capital Goods", symbol, "EQ", isin))
        elif len(row) == 5:
            parsed.append(tuple(row))  # type: ignore[arg-type]
        else:
            raise AssertionError("invalid roster row")
    position = 0
    while len(parsed) < count:
        symbol = f"FILL{position:04d}"
        position += 1
        if any(existing[2] == symbol for existing in parsed):
            continue
        parsed.append(
            (
                f"Filler Company {position} Ltd.",
                "Financial Services",
                symbol,
                "EQ",
                _isin(100 + position),
            )
        )
    if len(parsed) > count:
        raise AssertionError("too many roster rows")
    return parsed


def _roster_csv_bytes(
    index: str,
    rows: list[tuple[Any, ...]],
    *,
    preamble: list[str] | None = None,
    bom: bool = False,
    newline: str = "\n",
    header: str = "Company Name,Industry,Symbol,Series,ISIN Code",
    post_header_blank: int = 0,
    trailing_blank: int = 0,
) -> tuple[bytes, list[tuple[str, str, str, str, str]]]:
    roster = _roster_rows(index, rows)
    lines = [
        *(preamble or []),
        header,
        *([""] * post_header_blank),
    ]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    for row in roster:
        writer.writerow(row)
    lines.extend(buffer.getvalue().splitlines())
    lines.extend([""] * trailing_blank)
    payload = (newline.join(lines) + newline).encode("utf-8")
    if bom:
        payload = b"\xef\xbb\xbf" + payload
    return payload, roster


def _v2_capture(
    root: Path,
    *,
    index: str = "nifty500",
    rows: list[tuple[Any, ...]] | None = None,
    captured_at: datetime = datetime(2014, 1, 22, 9, 16, 41, tzinfo=UTC),
    raw: bytes | None = None,
    roster_rows: list[tuple[str, str, str, str, str]] | None = None,
    receipt_overrides: dict[str, Any] | None = None,
    other_original: str | None = None,
) -> dict[str, Any]:
    if raw is None:
        raw, roster = _roster_csv_bytes(index, rows or [])
    else:
        roster = roster_rows or []
    captured_utc = captured_at.astimezone(UTC)
    stamp = captured_utc.strftime("%Y%m%d%H%M%S")
    sha = hashlib.sha256(raw).hexdigest()
    cdx = base64.b32encode(hashlib.sha1(raw, usedforsecurity=False).digest()).decode()
    original = other_original or (
        V2_ORIGINAL_500 if index == "nifty500" else V2_ORIGINAL_200
    )
    locator = original.split("://", 1)[1]
    receipt: dict[str, Any] = {
        "schema": "official-membership-capture@v1",
        "index": index,
        "original": original,
        "archived_url": f"https://web.archive.org/web/{stamp}id_/{locator}",
        "captured_at": captured_utc.isoformat(),
        "cdx_sha1_base32": cdx,
        "memento_datetime": format_datetime(captured_utc, usegmt=True),
        "body_sha256": sha,
        "raw_filename": f"{sha}.raw",
        "official_constituents": len(roster) or (500 if index == "nifty500" else 200),
    }
    if receipt_overrides:
        receipt.update(receipt_overrides)
    directory = root / "universe_snapshots" / "official-membership-captures-v2" / index
    _write(directory / f"{sha}.raw", raw)
    path = _write_json(directory / f"{stamp}-{sha}.json", receipt)
    return {
        "directory": directory,
        "path": path,
        "raw_path": directory / f"{sha}.raw",
        "receipt": receipt,
        "sha256": sha,
        "stamp": stamp,
        "raw": raw,
    }


def _archive_capture(
    root: Path,
    *,
    rows: list[tuple[Any, ...]] | None = None,
    captured_at: datetime = datetime(2022, 5, 4, 10, 39, 23, tzinfo=UTC),
    gzip_body: bool = False,
    raw: bytes | None = None,
    receipt_overrides: dict[str, Any] | None = None,
    omit_raw_filename: bool = False,
    raw_filename: str | None = None,
    original: str = ARCHIVE_ORIGINAL,
) -> dict[str, Any]:
    if raw is None:
        csv_bytes, roster = _roster_csv_bytes("nifty500", rows or [])
        raw = gzip.compress(csv_bytes, mtime=0) if gzip_body else csv_bytes
    else:
        roster = []
    captured_utc = captured_at.astimezone(UTC)
    stamp = captured_utc.strftime("%Y%m%d%H%M%S")
    body_sha = hashlib.sha256(raw).hexdigest()
    cdx = base64.b32encode(hashlib.sha1(raw, usedforsecurity=False).digest()).decode()
    locator = original.split("://", 1)[1]
    receipt: dict[str, Any] = {
        "original": original,
        "archived_url": f"https://web.archive.org/web/{stamp}id_/{locator}",
        "captured_at": captured_utc.isoformat(),
        "cdx_sha1_base32": cdx,
        "memento_datetime": format_datetime(captured_utc, usegmt=True),
        "body_sha256": body_sha,
        "official_constituents": len(roster) or 500,
    }
    if not omit_raw_filename:
        receipt["raw_filename"] = raw_filename or f"{body_sha}.raw"
    if receipt_overrides:
        receipt.update(receipt_overrides)
    directory = root / "universe_snapshots" / "official-nifty500-archive"
    raw_name = raw_filename or f"{body_sha}.raw"
    _write(directory / raw_name, raw)
    path = _write_json(directory / f"{stamp}-{body_sha}.json", receipt)
    return {
        "directory": directory,
        "path": path,
        "raw_path": directory / raw_name,
        "receipt": receipt,
        "sha256": body_sha,
        "stamp": stamp,
        "raw": raw,
    }


def _same_session_capture(
    root: Path,
    *,
    session: date = date(2026, 12, 22),
    retrieved_at: datetime = datetime(2026, 12, 22, 11, 15, 11, tzinfo=IST),
    rows: list[tuple[Any, ...]] | None = None,
    raw_csv: bytes | None = None,
    record_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if raw_csv is None:
        raw_csv, roster = _roster_csv_bytes("nifty500", rows or [])
    else:
        roster = []
    record: dict[str, Any] = {
        "schema": "same-session-nifty500-source@v1",
        "session": session.isoformat(),
        "retrieved_at": retrieved_at.astimezone(UTC).isoformat(),
        "nifty500_source_url": SAME_SESSION_URL,
        "nifty500_source_csv_base64": base64.b64encode(raw_csv).decode("ascii"),
        "nifty500_source_sha256": hashlib.sha256(raw_csv).hexdigest(),
    }
    if record_overrides:
        record.update(record_overrides)
    record_bytes = (
        json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode("utf-8")
    digest = hashlib.sha256(record_bytes).hexdigest()
    directory = root / "universe_snapshots" / "same-session-nifty500"
    path = directory / f"{digest}.json"
    _write(path, record_bytes)
    return {
        "directory": directory,
        "path": path,
        "record": record,
        "sha256": digest,
        "source_sha256": record["nifty500_source_sha256"],
        "roster_count": len(roster),
    }


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(buffer.getvalue(), encoding="utf-8")
    return path


def _notice_v2_rows() -> list[list[str]]:
    return [
        [
            "nifty200",
            "2015-01-21",
            "2015-02-02",
            "add",
            "BAJAJFINSV",
            NOTICE_SOURCE,
            "42",
        ]
    ]


def _pre2015_rows() -> list[list[str]]:
    return [
        [
            "nifty500",
            "2010-02-19",
            "2010-02-24",
            "add",
            "PENINSULA",
            "Peninsula Land Ltd.",
            NOTICE_SOURCE,
            "27",
            "STATED",
        ],
        [
            "nifty500",
            "2010-02-19",
            "2010-02-24",
            "add",
            "",
            "No Match Ltd.",
            NOTICE_SOURCE,
            "28",
            "UNRESOLVED_SYMBOL",
        ],
    ]


def _write_notices(
    tmp_path: Path,
    *,
    v2_rows: list[list[str]] | None = None,
    pre_rows: list[list[str]] | None = None,
    v2_header: list[str] | None = None,
    pre_header: list[str] | None = None,
) -> tuple[Path, Path]:
    v2 = _write_csv(
        tmp_path / "notices_v2.csv",
        v2_header or NOTICE_HEADER,
        _notice_v2_rows() if v2_rows is None else v2_rows,
    )
    pre = _write_csv(
        tmp_path / "notices_pre2015.csv",
        pre_header or PRE2015_HEADER,
        _pre2015_rows() if pre_rows is None else pre_rows,
    )
    return v2, pre


def _basic_root(tmp_path: Path) -> tuple[Path, Path, Path]:
    root = tmp_path / "data"
    root.mkdir(parents=True)
    _write(root / "unrelated.bin", b"must-stay-byte-identical")
    _bhavcopy_session(
        root,
        "legacy",
        "2011-06-22",
        _legacy_csv(
            [
                ("ALPHA", "EQ", _isin(1)),
                ("BETA", "BE", _isin(2)),
                ("DEBTY", "DEBT", _isin(3)),
            ],
            session="2011-06-22",
        ),
    )
    _bhavcopy_session(
        root,
        "udiff",
        "2024-01-01",
        _udiff_csv(
            [
                ("ALPHA", "EQ", _isin(1), "Alpha Industries Limited"),
                ("GAMMA", "EQ", _isin(4), "Gamma Ltd."),
            ],
            session="2024-01-01",
        ),
    )
    v2, pre = _write_notices(tmp_path)
    return root, v2, pre


def _dixon_issuer_text() -> str:
    return """Dixon Technologies (India) Ltd.
Date: 08 th March, 2021
Scrip Code: 540699                                    Symbol: DIXON
This is to inform that members approved sub-division of Equity shares of the
Company from One (1) Equity Share having face value of Rs. 10/- each into Five (5)
equity share having face value of Rs. 2/- each fully paid up.
Record Date                   Purpose                 Ratio
19 th March 2021              Stock Split             1:5 i.e. , Sub-division of
one share into five shares.
"""


def _dixon_circular_text() -> str:
    return """Circular No: MSE/LIST/10209/2021                   Date : March 16, 2021

Subject: Change in ISIN of Dixon Technologies (India) Limited

Members are informed that the ISIN code for the equity shares of Dixon Technologies
(India) Limited (DIXON) shall be changed w.e.f. March 19, 2021.

 Symbol     Existing ISIN No.    New ISIN No.      Reason
  DIXON      INE935N01012         INE935N01020
             Face value Split of Equity Shares on Primary Stock Exchanges from Rs. 10/- to Rs. 2/-

The New ISIN shall be effective for all trades done on and from the Ex-date i.e. March 18, 2021.
"""


def _dixon_evidence(
    root: Path,
    *,
    issuer_text: str | None = None,
    circular_text: str | None = None,
    issuer_pdf: bytes | None = None,
    circular_pdf: bytes | None = None,
    issuer_source: str = DIXON_ISSUER_URL,
    circular_source: str = DIXON_CIRCULAR_URL,
    issuer_receipt_overrides: dict[str, Any] | None = None,
    circular_receipt_overrides: dict[str, Any] | None = None,
) -> tuple[dict[str, str], list[dict[str, str]]]:
    directory = root / "universe_snapshots" / "official-dixon-successor"
    directory.mkdir(parents=True, exist_ok=True)
    issuer_text_value = issuer_text or _dixon_issuer_text()
    circular_text_value = circular_text or _dixon_circular_text()
    issuer_pdf_bytes = issuer_pdf or (
        b"%PDF-1.4\n" + issuer_text_value.encode("utf-8") + b"\n%%EOF\n"
    )
    circular_pdf_bytes = circular_pdf or (
        b"%PDF-1.4\n" + circular_text_value.encode("utf-8") + b"\n%%EOF\n"
    )
    issuer_sha = hashlib.sha256(issuer_pdf_bytes).hexdigest()
    circular_sha = hashlib.sha256(circular_pdf_bytes).hexdigest()
    texts: dict[str, str] = {}
    if issuer_text is None or issuer_text == _dixon_issuer_text():
        texts[issuer_sha] = issuer_text_value
    else:
        texts[issuer_sha] = issuer_text_value
    texts[circular_sha] = circular_text_value
    receipts: list[dict[str, str]] = []
    for prefix, source, sha, pdf_bytes, overrides in (
        (
            "issuer-record-date",
            issuer_source,
            issuer_sha,
            issuer_pdf_bytes,
            issuer_receipt_overrides,
        ),
        (
            "mse-isin-circular",
            circular_source,
            circular_sha,
            circular_pdf_bytes,
            circular_receipt_overrides,
        ),
    ):
        receipt: dict[str, Any] = {
            "source": source,
            "sha256": sha,
            "retrieved_at": "2026-12-16T09:36:47.132718+00:00",
        }
        if overrides:
            receipt.update(overrides)
        _write(directory / f"{sha}.pdf", pdf_bytes)
        _write_json(directory / f"{prefix}-{sha}.json", receipt)
        receipts.append(
            {
                "prefix": prefix,
                "sha256": sha,
                "pdf_sha256": hashlib.sha256(pdf_bytes).hexdigest(),
            }
        )
    return texts, receipts


def _extractor_for(texts: dict[str, str]) -> Any:
    def extract(path: Path) -> str | None:
        digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        return texts.get(digest)

    return extract


def _monthly_receipt(
    root: Path,
    *,
    month: str = "2024-01",
    status: str = "full_dated_report",
    symbols: list[str] | None = None,
    overrides: dict[str, Any] | None = None,
    write_pdf: bool = True,
    pdf_bytes: bytes | None = None,
) -> Path:
    directory = root / "universe_snapshots" / "official-nifty500-monthly"
    directory.mkdir(parents=True, exist_ok=True)
    year, month_number = map(int, month.split("-"))
    months = [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ]
    symbols = symbols or [f"S{index:04d}" for index in range(500)]
    payload = pdf_bytes or (b"%PDF-1.4\n" + month.encode() + b"\n%%EOF\n")
    digest = hashlib.sha256(payload).hexdigest()
    receipt: dict[str, Any] = {
        "source": (
            "https://www.niftyindices.com/"
            "Indices_-_Market_Capitalisation_and_Weightage/"
            f"indices_data{months[month_number - 1]}{year}.zip"
        ),
        "month": month,
        "retrieved_at": "2026-12-16T09:02:31.824149+00:00",
        "http_status": 200,
        "http_evidence": {},
        "origin_last_modified_at": "2024-02-01T03:40:00+00:00",
        "status": status,
    }
    if status == "full_dated_report":
        receipt.update(
            {
                "archive_member": f"NIFTY_500_{months[month_number - 1]}{year}.pdf",
                "zip_member_timestamp": [year, month_number, 1, 12, 0, 0],
                "archive_sha256": "a" * 64,
                "pdf_sha256": digest,
                "report_as_of": f"{year:04d}-{month_number:02d}-28",
                "symbols": symbols,
                "weights_sum": 100.0,
            }
        )
        if write_pdf:
            _write(directory / f"{digest}.pdf", payload)
    elif status == "invalid_report":
        receipt["error"] = "previous strict parser rejected wrapped rows"
    elif status == "archive_without_nifty500_report":
        receipt["members"] = ["NIFTY_50.pdf"]
    if overrides:
        receipt.update(overrides)
    return _write_json(directory / f"{month}.json", receipt)


def _args(
    root: Path,
    v2: Path,
    pre: Path,
    out: Path,
    *,
    outputs: tuple[str, ...] = (
        "json",
        "transitions",
        "resolutions",
        "gaps",
    ),
    extra: list[str] | None = None,
) -> list[str]:
    out.mkdir(parents=True, exist_ok=True)
    args = [
        "build",
        "--data-root",
        str(root),
        "--notices-v2",
        str(v2),
        "--notices-pre2015",
        str(pre),
        "--output-json",
        str(out / "summary.json"),
    ]
    if "transitions" in outputs:
        args.extend(["--output-transitions", str(out / "transitions.csv")])
    if "resolutions" in outputs:
        args.extend(["--output-resolutions", str(out / "resolutions.csv")])
    if "gaps" in outputs:
        args.extend(["--output-gaps", str(out / "gaps.json")])
    if extra:
        args.extend(extra)
    return args


def _run(
    args: list[str],
    capsys: pytest.CaptureFixture[str],
    *,
    text_extractor: Any = None,
) -> tuple[int, str, str]:
    code = identity.main(args, text_extractor=text_extractor)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def _csv_header(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8") as stream:
        return next(csv.reader(stream))


def _tree(root: Path) -> dict[str, tuple[Any, ...]]:
    entries: dict[str, tuple[Any, ...]] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            entries[relative] = ("link", os.readlink(path))
        elif path.is_dir():
            entries[relative] = ("dir", stat.S_IMODE(path.stat().st_mode))
        else:
            info = path.stat()
            entries[relative] = (
                "file",
                hashlib.sha256(path.read_bytes()).hexdigest(),
                stat.S_IMODE(info.st_mode),
                info.st_mtime_ns,
            )
    return entries


def _assert_no_private_path(payload: str, *paths: Path) -> None:
    for path in paths:
        text = str(path)
        assert text not in payload
        assert Path(path).resolve().as_posix() not in payload
    assert "/home/" not in payload
    assert "/tmp/" not in payload  # noqa: S108


# ---------------------------------------------------------------------------
# Bhavcopy parsing and validation
# ---------------------------------------------------------------------------


def test_build_parses_legacy_and_udiff_and_reports_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    out = tmp_path / "out"
    code, stdout, stderr = _run(_args(root, v2, pre, out), capsys)
    assert code == 0, stderr
    assert stderr == ""
    assert str(root) not in stdout
    summary = _read_json(out / "summary.json")
    assert summary["schema"] == SCHEMA
    assert summary["inputs"]["bhavcopy"]["legacy"]["session_count"] == 1
    assert summary["inputs"]["bhavcopy"]["udiff"]["session_count"] == 1
    assert summary["inputs"]["bhavcopy"]["legacy"]["row_count"] == 2
    assert summary["inputs"]["bhavcopy"]["udiff"]["row_count"] == 2
    observations = summary["observations"]
    assert observations["total"] == 4
    assert observations["by_source_kind"] == {
        "bhavcopy_legacy": 2,
        "bhavcopy_udiff": 2,
        "official_roster": 0,
    }
    assert observations["by_source_kind_year"]["bhavcopy_legacy"] == {"2011": 2}
    assert observations["by_source_kind_year"]["bhavcopy_udiff"] == {"2024": 2}
    assert observations["by_source_kind_series"]["bhavcopy_legacy"] == {
        "BE": 1,
        "EQ": 1,
    }
    assert observations["by_source_kind_series"]["bhavcopy_udiff"] == {"EQ": 2}
    assert observations["unique_isins"] == 3
    assert observations["unique_symbols"] == 3
    assert observations["unique_normalized_names"] == 2
    assert observations["company_name_available"] == 2
    assert observations["company_name_missing"] == 2
    assert summary["pre2015_resolution"]["input_unresolved_rows"] == 1
    gaps = _read_json(out / "gaps.json")
    assert gaps["schema"] == GAPS_SCHEMA
    assert "UNAVAILABLE_PRE_2011_06_22" in gaps["gap_reasons"]
    assert gaps["gap_reasons"]["UNAVAILABLE_PRE_2011_06_22"] == 1
    assert (out / "transitions.csv").exists()
    assert (out / "resolutions.csv").exists()
    assert stat.S_IMODE((out / "summary.json").stat().st_mode) == 0o644
    assert stat.S_IMODE((out / "transitions.csv").stat().st_mode) == 0o644


def test_bhavcopy_minimal_and_reordered_headers_are_accepted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "legacy",
        "2011-06-22",
        b"ISIN,SERIES,SYMBOL\n" + f"{_isin(1)},EQ,ALPHA\n".encode(),
    )
    _bhavcopy_session(
        root,
        "udiff",
        "2024-01-01",
        b"FinInstrmNm,TckrSymb,SctySrs,ISIN\n"
        + f"Gamma Ltd.,GAMMA,BE,{_isin(4)}\n".encode(),
    )
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["observations"]["by_source_kind"] == {
        "bhavcopy_legacy": 1,
        "bhavcopy_udiff": 1,
        "official_roster": 0,
    }


def test_bhavcopy_blank_and_invalid_isin_become_unavailable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "legacy",
        "2011-06-22",
        _legacy_csv(
            [("ALPHA", "EQ", _isin(1)), ("BLANKISIN", "EQ", "")]
            + [("BAD", "EQ", "BADISIN")]
            + [("BETA", "BE", _isin(2))],
            session="2011-06-22",
        ),
    )
    _bhavcopy_session(
        root,
        "udiff",
        "2024-01-01",
        _udiff_csv(
            [("ALPHA", "EQ", _isin(1), "Alpha Limited")],
            session="2024-01-01",
        ),
    )
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    observations = summary["observations"]
    assert observations["isin_blank"] == 1
    assert observations["isin_invalid"] == 1
    assert observations["isin_unavailable"] == 2
    assert observations["unique_isins"] == 2
    gaps = _read_json(tmp_path / "out" / "gaps.json")
    assert gaps["gap_reasons"]["ISIN_UNAVAILABLE"] == 2
    transitions = _read_csv(tmp_path / "out" / "transitions.csv")
    joined = "\n".join(",".join(row.values()) for row in transitions)
    assert "NOTANISIN123" not in joined
    assert "BLANKISIN" not in joined or "UNAVAILABLE" in joined


def test_udiff_mixed_blank_and_invalid_isin_with_valid_evidence_is_stable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "udiff",
        "2024-01-01",
        _udiff_csv(
            [
                ("MIXCO", "EQ", _isin(90), "Mix Co Limited"),
                ("MIXCO", "BE", "", "Mix Co Limited"),
                ("MIXCO", "EQ", "BADISIN", "Mix Co Limited"),
                ("MIXA", "EQ", _isin(91), "Mix Co Limited"),
            ],
            session="2024-01-01",
        ),
    )
    rows = [
        [
            "nifty500",
            "2011-01-04",
            "2011-01-11",
            "add",
            "",
            "Mix Co Ltd",
            NOTICE_SOURCE,
            "1",
            "UNRESOLVED_SYMBOL",
        ]
    ]
    v2, pre = _write_notices(tmp_path, pre_rows=rows)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    observations = summary["observations"]
    assert observations["total"] == 4
    assert observations["isin_blank"] == 1
    assert observations["isin_invalid"] == 1
    assert observations["isin_unavailable"] == 2
    assert observations["unique_isins"] == 2
    gaps = _read_json(tmp_path / "out" / "gaps.json")
    assert gaps["gap_reasons"]["ISIN_UNAVAILABLE"] == 2
    transitions = _read_csv(tmp_path / "out" / "transitions.csv")
    assert transitions
    for row in transitions:
        assert all(value != "None" for value in row.values())
    name_symbol_rows = [
        row
        for row in transitions
        if row["transition_type"] == "NAME_MULTIPLE_SYMBOLS"
        and row["normalized_name"] == "mix co"
    ]
    assert len(name_symbol_rows) == 1
    assert {name_symbol_rows[0]["isin"], name_symbol_rows[0]["related_isin"]} == {
        _isin(90),
        _isin(91),
    }
    name_isin_rows = [
        row
        for row in transitions
        if row["transition_type"] == "NAME_MULTIPLE_ISINS"
        and row["normalized_name"] == "mix co"
    ]
    assert len(name_isin_rows) == 1
    assert {name_isin_rows[0]["isin"], name_isin_rows[0]["related_isin"]} == {
        _isin(90),
        _isin(91),
    }
    resolution = _read_csv(tmp_path / "out" / "resolutions.csv")[0]
    assert resolution["resolution_status"] == "AMBIGUOUS_NAME_MATCH"
    assert resolution["resolution_reason"] == "MULTIPLE_OFFICIAL_NAME_MATCHES"


@pytest.mark.parametrize(
    ("isin_value", "blank", "invalid"),
    [("", 1, 0), ("BADISIN", 0, 1)],
)
def test_udiff_blank_or_invalid_isin_alongside_valid_isin_does_not_crash(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    isin_value: str,
    blank: int,
    invalid: int,
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "udiff",
        "2024-01-01",
        _udiff_csv(
            [
                ("SAME", "EQ", _isin(92), "Same Name Limited"),
                ("SAME", "BE", isin_value, "Same Name Limited"),
            ],
            session="2024-01-01",
        ),
    )
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["observations"]["isin_blank"] == blank
    assert summary["observations"]["isin_invalid"] == invalid
    assert summary["observations"]["isin_unavailable"] == 1
    assert summary["observations"]["unique_isins"] == 1
    transitions = _read_csv(tmp_path / "out" / "transitions.csv")
    for row in transitions:
        assert all(value != "None" for value in row.values())
    gaps = _read_json(tmp_path / "out" / "gaps.json")
    assert gaps["gap_reasons"]["ISIN_UNAVAILABLE"] == 1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema", "nse-bhavcopy-raw@v2"),
        ("format", "udiff"),
        ("session", "2011-06-23"),
        ("sha256", "0" * 64),
        ("url", "https://example.com/bhav.zip"),
        ("bytes", 1),
    ],
)
def test_bhavcopy_sidecar_rejects_mismatched_fields(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    field: str,
    value: Any,
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    session = _bhavcopy_session(
        root,
        "legacy",
        "2011-06-22",
        _legacy_csv([("ALPHA", "EQ", _isin(1))], session="2011-06-22"),
    )
    session["sidecar_path"].unlink()
    sidecar = dict(session["sidecar"])
    sidecar[field] = value
    session["sidecar_path"].write_text(json.dumps(sidecar) + "\n", encoding="utf-8")
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")
    _assert_no_private_path(stderr, root, tmp_path)


@pytest.mark.parametrize(
    "sidecar_bytes",
    [
        b"{not json",
        b'{"schema":"a","schema":"b"}',
        b'{"value": NaN}',
        b"[]",
    ],
)
def test_bhavcopy_rejects_malformed_sidecar_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], sidecar_bytes: bytes
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    session = _bhavcopy_session(
        root,
        "legacy",
        "2011-06-22",
        _legacy_csv([("ALPHA", "EQ", _isin(1))], session="2011-06-22"),
    )
    session["sidecar_path"].write_bytes(sidecar_bytes)
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")


def test_bhavcopy_rejects_zip_hash_tamper(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    session = _bhavcopy_session(
        root,
        "legacy",
        "2011-06-22",
        _legacy_csv([("ALPHA", "EQ", _isin(1))], session="2011-06-22"),
    )
    session["zip_path"].write_bytes(session["zip_bytes"] + b"tamper")
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")


def test_bhavcopy_rejects_symlinks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    session = _bhavcopy_session(
        tmp_path / "data",
        "legacy",
        "2011-06-22",
        _legacy_csv([("ALPHA", "EQ", _isin(1))], session="2011-06-22"),
    )
    target = tmp_path / "target.zip"
    target.write_bytes(session["zip_bytes"])
    session["zip_path"].unlink()
    session["zip_path"].symlink_to(target)
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")


def test_bhavcopy_rejects_symlink_sidecar_and_session_directory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    session_dir = (
        root / "bhavcopy-raw" / "source=nse-cm" / "format=legacy" / "session=2011-06-22"
    )
    moved = tmp_path / "moved-session"
    shutil.move(str(session_dir), str(moved))
    session_dir.symlink_to(moved)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")


def test_bhavcopy_rejects_duplicate_files_and_duplicate_sessions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    session_dir = (
        root / "bhavcopy-raw" / "source=nse-cm" / "format=legacy" / "session=2011-06-22"
    )
    (session_dir / "extra.json").write_text("{}", encoding="utf-8")
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")

    root2, v22, pre2 = _basic_root(tmp_path / "dup")
    _bhavcopy_session(
        root2,
        "udiff",
        "2011-06-22",
        _udiff_csv([("ALPHA", "EQ", _isin(1), "Alpha")], session="2011-06-22"),
    )
    code, _stdout, stderr = _run(_args(root2, v22, pre2, tmp_path / "out2"), capsys)
    assert code == 2


@pytest.mark.parametrize(
    ("fmt", "session"),
    [
        ("legacy", "2010-01-01"),
        ("legacy", "2024-01-01"),
        ("udiff", "2023-12-29"),
        ("udiff", "2030-01-01"),
        ("legacy", "not-a-date"),
    ],
)
def test_bhavcopy_rejects_out_of_range_or_mismatched_format_sessions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], fmt: str, session: str
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    if session == "not-a-date":
        directory = (
            root
            / "bhavcopy-raw"
            / "source=nse-cm"
            / f"format={fmt}"
            / "session=not-a-date"
        )
        directory.mkdir(parents=True)
        (directory / "x").write_text("x", encoding="utf-8")
    else:
        csv_bytes = (
            _legacy_csv([("ALPHA", "EQ", _isin(1))], session=session)
            if fmt == "legacy"
            else _udiff_csv([("ALPHA", "EQ", _isin(1), "Alpha Ltd.")], session=session)
        )
        _bhavcopy_session(root, fmt, session, csv_bytes)
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")


def test_bhavcopy_rejects_corrupt_zip_multiple_members_and_missing_csv(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    session = _bhavcopy_session(
        root,
        "legacy",
        "2011-06-22",
        _legacy_csv([("ALPHA", "EQ", _isin(1))], session="2011-06-22"),
    )
    session["zip_path"].write_bytes(b"not a zip")

    v2, pre = _write_notices(tmp_path)
    code, _stdout, _stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2

    root2 = tmp_path / "data2"
    root2.mkdir()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "a.csv", _legacy_csv([("ALPHA", "EQ", _isin(1))], session="2011-06-22")
        )
        archive.writestr("b.csv", "SYMBOL,SERIES,ISIN\n")
    _bhavcopy_session(
        root2,
        "legacy",
        "2011-06-22",
        b"",
        zip_bytes=buffer.getvalue(),
    )
    code, _stdout, _stderr = _run(_args(root2, v2, pre, tmp_path / "out2"), capsys)
    assert code == 2

    root3 = tmp_path / "data3"
    root3.mkdir()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("readme.txt", "x")
    _bhavcopy_session(root3, "legacy", "2011-06-22", b"", zip_bytes=buffer.getvalue())
    code, _stdout, _stderr = _run(_args(root3, v2, pre, tmp_path / "out3"), capsys)
    assert code == 2


@pytest.mark.parametrize(
    "bad_kind",
    [
        "legacy_missing_isin",
        "legacy_short_row",
        "legacy_bad_symbol",
        "udiff_missing_name",
    ],
)
def test_bhavcopy_rejects_bad_headers_and_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], bad_kind: str
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    if bad_kind.startswith("legacy"):
        if bad_kind == "legacy_missing_isin":
            csv_bytes = b"SYMBOL,SERIES,CLOSE\nALPHA,EQ,10\n"
        elif bad_kind == "legacy_short_row":
            csv_bytes = b"SYMBOL,SERIES,ISIN\nALPHA,EQ\n"
        else:
            csv_bytes = b"SYMBOL,SERIES,ISIN\nbad!,EQ,INE001A01011\n"
        _bhavcopy_session(root, "legacy", "2011-06-22", csv_bytes)
    else:
        csv_bytes = b"TckrSymb,SctySrs,ISIN\nALPHA,EQ,INE001A01011\n"
        _bhavcopy_session(root, "udiff", "2024-01-01", csv_bytes)
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")


def test_bhavcopy_parser_v2_sidecar_is_accepted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    session_dir = (
        root / "bhavcopy-raw" / "source=nse-cm" / "format=legacy" / "session=2011-06-22"
    )
    sidecar_path = next(session_dir.glob("*.json"))
    payload = json.loads(sidecar_path.read_text(encoding="utf-8"))
    payload["parser"] = "nse-bhavcopy-parser@v2"
    sidecar_path.write_text(
        json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8"
    )
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr


# ---------------------------------------------------------------------------
# Official roster captures and monthly receipts
# ---------------------------------------------------------------------------


def test_v2_roster_capture_preamble_bom_crlf_is_validated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    raw, roster = _roster_csv_bytes(
        "nifty500",
        [("Alpha Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(1))],
        preamble=["Constituents List of NIFTY 500"],
        bom=True,
        newline="\r\n",
        post_header_blank=1,
        trailing_blank=1,
    )
    capture = _v2_capture(root, raw=raw, roster_rows=roster)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    rosters = summary["inputs"]["official_rosters"]
    assert rosters["v2"]["capture_count"] == 1
    assert rosters["v2"]["observation_count"] == 500
    assert rosters["capture_count"] == 1
    observations = summary["observations"]
    assert observations["by_source_kind"]["official_roster"] == 500
    assert observations["official_roster_by_family"]["v2"] == 500
    assert observations["official_roster_by_index"]["nifty500"] == 500
    assert "official_roster" in observations["by_source_kind_series"]
    assert len(summary["inputs"]["official_rosters"]["v2"]["digest"]) == 64
    assert capture["sha256"]


def test_v2_roster_nifty200_alias_preamble_is_validated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    raw, roster = _roster_csv_bytes(
        "nifty200",
        [("Alpha Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(1))],
        preamble=["Constituents List of NIFTY 200"],
    )
    _v2_capture(
        root,
        index="nifty200",
        raw=raw,
        roster_rows=roster,
        captured_at=datetime(2017, 11, 13, 10, 59, 17, tzinfo=UTC),
    )
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["observations"]["official_roster_by_index"]["nifty200"] == 200


@pytest.mark.parametrize(
    "mutation",
    [
        "schema_missing",
        "schema_wrong",
        "index_wrong",
        "archived_url",
        "memento",
        "body_sha",
        "cdx",
        "official_count",
        "raw_orphan",
        "extra_key",
        "bad_raw_gzip",
        "title_index_mismatch",
    ],
)
def test_v2_roster_rejects_receipt_and_raw_violations(  # noqa: C901
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mutation: str
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    raw, roster = _roster_csv_bytes(
        "nifty500",
        [("Alpha Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(1))],
    )
    capture = _v2_capture(root, raw=raw, roster_rows=roster)
    receipt_path = capture["path"]
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if mutation == "schema_missing":
        del receipt["schema"]
    elif mutation == "schema_wrong":
        receipt["schema"] = "official-membership-capture@v0"
    elif mutation == "index_wrong":
        receipt["index"] = "nifty200"
    elif mutation == "archived_url":
        receipt["archived_url"] = "https://evil.example/archive"
    elif mutation == "memento":
        receipt["memento_datetime"] = "Mon, 13 Nov 2017 10:59:17 GMT"
    elif mutation == "body_sha":
        receipt["body_sha256"] = "0" * 64
    elif mutation == "cdx":
        receipt["cdx_sha1_base32"] = "A" * 32
    elif mutation == "official_count":
        receipt["official_constituents"] = 499
    elif mutation == "raw_orphan":
        (capture["directory"] / ("0" * 64 + ".raw")).write_bytes(b"orphan")
    elif mutation == "extra_key":
        receipt["unexpected"] = "x"
    elif mutation == "bad_raw_gzip":
        bad = b"\x1f\x8b" + b"not gzip"
        bad_sha = hashlib.sha256(bad).hexdigest()
        capture["raw_path"].unlink()
        (capture["directory"] / f"{bad_sha}.raw").write_bytes(bad)
        old_receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        old_receipt["body_sha256"] = bad_sha
        old_receipt["raw_filename"] = f"{bad_sha}.raw"
        new_receipt = capture["directory"] / f"{capture['stamp']}-{bad_sha}.json"
        receipt_path.unlink()
        receipt = old_receipt
        receipt_path = new_receipt
        receipt_path.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
    elif mutation == "title_index_mismatch":
        raw2, _ = _roster_csv_bytes(
            "nifty500",
            [("Alpha Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(1))],
            preamble=["Constituents List of NIFTY 200"],
        )
        capture["raw_path"].write_bytes(raw2)
        sha = hashlib.sha256(raw2).hexdigest()
        receipt["body_sha256"] = sha
        receipt["raw_filename"] = f"{sha}.raw"
        (capture["directory"] / f"{sha}.raw").write_bytes(raw2)
        capture["raw_path"].unlink()
        receipt["cdx_sha1_base32"] = base64.b32encode(
            hashlib.sha1(raw2, usedforsecurity=False).digest()
        ).decode()
        capture["raw_path"] = capture["directory"] / f"{sha}.raw"
    if mutation != "title_index_mismatch":
        receipt_path.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
    else:
        # Recreate receipt path with the new body digest filename.
        old_name = receipt_path.name
        receipt_path.unlink(missing_ok=True)
        capture["path"] = capture["directory"] / f"{capture['stamp']}-{sha}.json"
        capture["path"].write_text(json.dumps(receipt) + "\n", encoding="utf-8")
        del old_name
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")


@pytest.mark.parametrize(
    "mutation",
    [
        "duplicate_symbol",
        "duplicate_isin",
        "bad_isin",
        "blank_company",
        "bad_series",
        "too_few_rows",
        "bad_header",
        "interior_blank",
        "bad_symbol",
    ],
)
def test_v2_roster_rejects_invalid_roster_csv(  # noqa: C901
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mutation: str
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    base = [
        ("Alpha Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(1)),
        ("Beta Industries Limited", "Capital Goods", "BETA", "EQ", _isin(2)),
    ]
    if mutation == "duplicate_symbol":
        base[1] = ("Beta Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(3))
    elif mutation == "duplicate_isin":
        base[1] = ("Beta Industries Limited", "Capital Goods", "BETA", "EQ", _isin(1))
    elif mutation == "bad_isin":
        base[1] = ("Beta Industries Limited", "Capital Goods", "BETA", "EQ", "BADISIN")
    elif mutation == "blank_company":
        base[1] = (" ", "Capital Goods", "BETA", "EQ", _isin(2))
    elif mutation == "bad_series":
        base[1] = ("Beta Industries Limited", "Capital Goods", "BETA", "ZZ", _isin(2))
    elif mutation == "bad_symbol":
        base[1] = ("Beta Industries Limited", "Capital Goods", "bad!", "EQ", _isin(2))
    rows = base if mutation != "too_few_rows" else base
    raw, roster = _roster_csv_bytes("nifty500", rows)
    if mutation == "too_few_rows":
        raw, roster = _roster_csv_bytes("nifty200", rows)
        index = "nifty500"
    else:
        index = "nifty500"
    if mutation == "bad_header":
        raw, roster = _roster_csv_bytes(
            index, base, header="Company,Industry,Symbol,Series,ISIN Code"
        )
    if mutation == "interior_blank":
        lines = raw.decode("utf-8").splitlines()
        lines.insert(10, "")
        raw = ("\n".join(lines) + "\n").encode("utf-8")
    if mutation == "too_few_rows":
        # Move a valid 200-row nifty200 body into the nifty500 directory.
        raw_200, roster_200 = _roster_csv_bytes("nifty200", rows)
        _v2_capture(root, index="nifty500", raw=raw_200, roster_rows=roster_200)
    else:
        _v2_capture(root, index=index, raw=raw, roster_rows=roster)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")


def test_archived_capture_plain_and_gzip_without_schema_are_validated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    plain = _archive_capture(
        root,
        rows=[("Alpha Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(1))],
        captured_at=datetime(2022, 5, 4, 10, 39, 23, tzinfo=UTC),
    )
    gzip_capture = _archive_capture(
        root,
        rows=[("Beta Industries Limited", "Capital Goods", "BETA", "EQ", _isin(2))],
        captured_at=datetime(2022, 10, 9, 16, 9, 59, tzinfo=UTC),
        gzip_body=True,
        omit_raw_filename=True,
    )
    assert "schema" not in plain["receipt"]
    assert "schema" not in gzip_capture["receipt"]
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["inputs"]["official_rosters"]["archived"]["capture_count"] == 2
    assert (
        summary["inputs"]["official_rosters"]["archived"]["observation_count"] == 1000
    )
    assert summary["observations"]["official_roster_by_family"]["archived"] == 1000


@pytest.mark.parametrize(
    "mutation",
    [
        "schema_key",
        "bad_filename",
        "body_sha",
        "cdx",
        "archive_url",
        "memento",
        "official_count",
        "missing_raw",
        "bad_gzip",
        "unknown_original",
        "raw_mismatch",
    ],
)
def test_archived_capture_rejects_contract_violations(  # noqa: C901
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mutation: str
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    capture = _archive_capture(
        root,
        rows=[("Alpha Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(1))],
    )
    receipt_path = capture["path"]
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if mutation == "schema_key":
        receipt["schema"] = "official-membership-capture@v1"
    elif mutation == "bad_filename":
        new_path = receipt_path.with_name("20220504103923-" + "0" * 64 + ".json")
        receipt_path.rename(new_path)
        receipt_path = new_path
    elif mutation == "body_sha":
        receipt["body_sha256"] = "0" * 64
    elif mutation == "cdx":
        receipt["cdx_sha1_base32"] = "A" * 32
    elif mutation == "archive_url":
        receipt["archived_url"] = "https://web.archive.org/web/20220504103923id_/evil"
    elif mutation == "memento":
        receipt["memento_datetime"] = "Wed, 04 May 2022 10:39:24 GMT"
    elif mutation == "official_count":
        receipt["official_constituents"] = 499
    elif mutation == "missing_raw":
        capture["raw_path"].unlink()
    elif mutation == "bad_gzip":
        bad = b"\x1f\x8b" + b"broken"
        bad_sha = hashlib.sha256(bad).hexdigest()
        capture["raw_path"].unlink()
        (capture["directory"] / f"{bad_sha}.raw").write_bytes(bad)
        receipt["body_sha256"] = bad_sha
        receipt["raw_filename"] = f"{bad_sha}.raw"
        receipt["cdx_sha1_base32"] = base64.b32encode(
            hashlib.sha1(bad, usedforsecurity=False).digest()
        ).decode()
        new_path = capture["directory"] / f"{capture['stamp']}-{bad_sha}.json"
        receipt_path.unlink()
        receipt_path = new_path
    elif mutation == "unknown_original":
        receipt["original"] = "https://evil.example/ind_nifty500list.csv"
    elif mutation == "raw_mismatch":
        capture["raw_path"].write_bytes(capture["raw"] + b"x")
    receipt_path.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")


def test_same_session_capture_base64_is_validated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    capture = _same_session_capture(
        root,
        rows=[("Alpha Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(1))],
    )
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["inputs"]["official_rosters"]["same_session"]["capture_count"] == 1
    assert (
        summary["inputs"]["official_rosters"]["same_session"]["observation_count"]
        == 500
    )
    assert summary["observations"]["official_roster_by_family"]["same_session"] == 500
    assert capture["source_sha256"]


@pytest.mark.parametrize(
    "mutation",
    [
        "file_digest",
        "bad_base64",
        "source_sha",
        "url",
        "schema",
        "date_mismatch",
        "missing_key",
        "bad_roster",
        "symlink",
    ],
)
def test_same_session_capture_rejects_violations(  # noqa: C901
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mutation: str
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    raw_csv, _roster = _roster_csv_bytes(
        "nifty500",
        [("Alpha Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(1))],
    )
    capture = _same_session_capture(root, raw_csv=raw_csv)
    path = capture["path"]
    record = json.loads(path.read_text(encoding="utf-8"))
    if mutation == "file_digest":
        path.write_bytes(path.read_bytes() + b" ")
    elif mutation == "bad_base64":
        record["nifty500_source_csv_base64"] = "not base64!!!"
    elif mutation == "source_sha":
        record["nifty500_source_sha256"] = "0" * 64
    elif mutation == "url":
        record["nifty500_source_url"] = "https://evil.example/list.csv"
    elif mutation == "schema":
        record["schema"] = "wrong"
    elif mutation == "date_mismatch":
        record["session"] = "2026-12-23"
    elif mutation == "missing_key":
        del record["retrieved_at"]
    elif mutation == "bad_roster":
        bad = raw_csv.replace(b"Company Name", b"Company")
        record["nifty500_source_csv_base64"] = base64.b64encode(bad).decode()
        record["nifty500_source_sha256"] = hashlib.sha256(bad).hexdigest()
    elif mutation == "symlink":
        moved = path.with_name("moved.json")
        path.rename(moved)
        path.symlink_to(moved)
    if mutation not in {"file_digest", "symlink"}:
        path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")


def test_current_static_and_third_party_rosters_are_not_promoted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    (root / "universe_snapshots").mkdir(parents=True, exist_ok=True)
    _write_json(
        root / "universe_snapshots" / "nifty500-current.json",
        {"symbols": [{"company_name": "No Match Ltd.", "symbol": "NO_MATCH"}]},
    )
    _write_json(
        root / "universe_snapshots" / "point-in-time" / "third-party.json",
        {"company_name": "No Match Ltd.", "symbol": "NO_MATCH"},
    )
    _write_json(
        root / "universe_snapshots" / "nifty-universe-v3.json",
        {"constituents": [{"name": "No Match Ltd.", "symbol": "NO_MATCH"}]},
    )
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["inputs"]["official_rosters"]["capture_count"] == 0
    resolutions = _read_csv(tmp_path / "out" / "resolutions.csv")
    assert resolutions[0]["resolution_status"] == "UNRESOLVED_SYMBOL"
    assert resolutions[0]["resolved_symbol"] == ""


def test_monthly_report_receipts_are_symbol_only_and_validated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    _monthly_receipt(root, month="2024-01", status="full_dated_report")
    _monthly_receipt(root, month="2024-02", status="invalid_report")
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    monthly = summary["inputs"]["monthly_reports"]
    assert monthly["receipt_count"] == 2
    assert monthly["full_dated_symbol_only_count"] == 1
    assert monthly["by_status"] == {"full_dated_report": 1, "invalid_report": 1}
    assert monthly["symbol_only_used_for_identity"] is False
    assert monthly["used_for_company_name_evidence"] is False
    assert summary["observations"]["by_source_kind"]["official_roster"] == 0
    gaps = _read_json(tmp_path / "out" / "gaps.json")
    assert gaps["gap_reasons"]["MONTHLY_REPORT_SYMBOL_ONLY_NOT_USED_FOR_IDENTITY"] == 1


@pytest.mark.parametrize(
    "mutation",
    ["bad_source", "missing_pdf", "pdf_hash", "bad_symbols", "bad_status"],
)
def test_monthly_report_receipt_rejects_invalid_receipts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mutation: str
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    if mutation == "bad_source":
        _monthly_receipt(root, overrides={"source": "https://evil.example/x.zip"})
    elif mutation == "missing_pdf":
        _monthly_receipt(root, write_pdf=False)
    elif mutation == "pdf_hash":
        path = _monthly_receipt(root)
        receipt = json.loads(path.read_text(encoding="utf-8"))
        receipt["pdf_sha256"] = "0" * 64
        path.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
    elif mutation == "bad_symbols":
        _monthly_receipt(root, symbols=["bad symbol!"])
    else:
        _monthly_receipt(root, overrides={"status": "unknown_status"})
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")


# ---------------------------------------------------------------------------
# Notice inputs validation
# ---------------------------------------------------------------------------


def test_released_notice_inputs_are_validated_and_hashed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    before_v2 = v2.read_bytes()
    before_pre = pre.read_bytes()
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    notices = summary["inputs"]["notices"]
    assert notices["v2"]["row_count"] == 1
    assert notices["v2"]["sha256"] == hashlib.sha256(before_v2).hexdigest()
    assert notices["pre2015"]["row_count"] == 2
    assert notices["pre2015"]["sha256"] == hashlib.sha256(before_pre).hexdigest()
    assert notices["pre2015"]["by_resolution"] == {
        "STATED": 1,
        "UNRESOLVED_SYMBOL": 1,
    }
    assert notices["pre2015"]["unresolved_symbol_by_year"] == {"2010": 1}
    assert v2.read_bytes() == before_v2
    assert pre.read_bytes() == before_pre


@pytest.mark.parametrize(
    "mutation",
    [
        "bad_header",
        "bad_column_count",
        "bad_date",
        "bad_state",
        "bad_source",
        "bad_line",
        "bad_symbol",
        "cancel_removed_rule",
    ],
)
def test_released_v2_notices_reject_malformed_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mutation: str
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    rows = _notice_v2_rows()
    header = NOTICE_HEADER
    if mutation == "bad_header":
        header = NOTICE_HEADER[:-1] + ["line"]
    elif mutation == "bad_column_count":
        rows[0] = rows[0][:-1]
    elif mutation == "bad_date":
        rows[0][1] = "2015-13-40"
    elif mutation == "bad_state":
        rows[0][3] = "replace"
    elif mutation == "bad_source":
        rows[0][5] = "https://evil.example/notice.pdf"
    elif mutation == "bad_line":
        rows[0][6] = "not-a-line"
    elif mutation == "bad_symbol":
        rows[0][4] = "bad symbol!"
    else:
        rows[0][3] = "add"
        rows[0][1] = "2015-02-02"
        rows[0][2] = "2015-01-21"
    v2, _ = _write_notices(
        tmp_path / "bad", v2_rows=rows, v2_header=header, pre_rows=_pre2015_rows()
    )
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")


@pytest.mark.parametrize(
    "mutation",
    [
        "bad_header",
        "bad_column_count",
        "unresolved_with_symbol",
        "resolved_without_symbol",
        "bad_resolution",
        "bad_company",
        "bad_source",
        "out_of_range",
        "bad_date",
        "bad_line",
    ],
)
def test_released_pre2015_notices_reject_malformed_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mutation: str
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    rows = _pre2015_rows()
    header = PRE2015_HEADER
    if mutation == "bad_header":
        header = PRE2015_HEADER[:-1] + ["state"]
    elif mutation == "bad_column_count":
        rows[1] = rows[1][:-1]
    elif mutation == "unresolved_with_symbol":
        rows[1][4] = "SYMBOL"
    elif mutation == "resolved_without_symbol":
        rows[0][4] = ""
    elif mutation == "bad_resolution":
        rows[0][8] = "GUESSED"
    elif mutation == "bad_company":
        rows[1][5] = ""
    elif mutation == "bad_source":
        rows[1][6] = "https://evil.example/notice.pdf"
    elif mutation == "out_of_range":
        rows[1][1] = "2015-01-01"
    elif mutation == "bad_date":
        rows[1][2] = "not-a-date"
    else:
        rows[1][7] = "not-line"
    pre = _write_csv(tmp_path / "bad_pre2015.csv", header, rows)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")


# ---------------------------------------------------------------------------
# Pre-2015 retrospective resolution
# ---------------------------------------------------------------------------


def test_pre2015_unique_official_name_match_is_retrospective(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    _v2_capture(
        root,
        rows=[("Alpha Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(1))],
        captured_at=datetime(2014, 1, 22, 9, 16, 41, tzinfo=UTC),
    )
    # Replace the unresolved notice name with a normalized roster match.
    rows = [
        [
            "nifty500",
            "2010-02-19",
            "2010-02-24",
            "add",
            "",
            "Alpha Industries Ltd.",
            NOTICE_SOURCE,
            "28",
            "UNRESOLVED_SYMBOL",
        ]
    ]
    pre = _write_csv(tmp_path / "pre_match.csv", PRE2015_HEADER, rows)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    resolutions = _read_csv(tmp_path / "out" / "resolutions.csv")
    assert len(resolutions) == 1
    row = resolutions[0]
    assert row["company_name"] == "Alpha Industries Ltd."
    assert row["symbol"] == ""
    assert row["resolution"] == "UNRESOLVED_SYMBOL"
    assert row["resolution_status"] == "RESOLVED_OFFICIAL_NAME_MATCH_RETROSPECTIVE"
    assert row["resolved_symbol"] == "ALPHA"
    assert row["resolved_isin"] == _isin(1)
    assert row["decision_time_proven"] == "false"
    assert row["evidence_date"] == "2014-01-22"
    assert "official_roster" in row["evidence_source_kinds"]
    assert all(len(item) == 64 for item in row["evidence_digests"].split(";"))
    summary = _read_json(tmp_path / "out" / "summary.json")
    resolution = summary["pre2015_resolution"]
    assert resolution["input_unresolved_rows"] == 1
    assert resolution["resolved"] == 1
    assert resolution["ambiguous"] == 0
    assert resolution["unresolved"] == 0
    assert resolution["decision_time_proven"] is False
    assert resolution["by_year_status"]["2010"] == {
        "RESOLVED_OFFICIAL_NAME_MATCH_RETROSPECTIVE": 1,
        "AMBIGUOUS_NAME_MATCH": 0,
        "UNRESOLVED_SYMBOL": 0,
        "total": 1,
    }


def test_pre2015_unique_udiff_name_match_is_retrospective(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    rows = [
        [
            "nifty500",
            "2011-02-10",
            "2011-02-17",
            "add",
            "",
            "Gamma Ltd",
            NOTICE_SOURCE,
            "11",
            "UNRESOLVED_SYMBOL",
        ]
    ]
    pre = _write_csv(tmp_path / "pre_udiff.csv", PRE2015_HEADER, rows)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    row = _read_csv(tmp_path / "out" / "resolutions.csv")[0]
    assert row["resolution_status"] == "RESOLVED_OFFICIAL_NAME_MATCH_RETROSPECTIVE"
    assert row["resolved_symbol"] == "GAMMA"
    assert row["resolved_isin"] == _isin(4)
    assert row["evidence_date"] == "2024-01-01"
    assert row["evidence_source_kinds"] == "bhavcopy_udiff"
    assert row["decision_time_proven"] == "false"


def test_normalize_company_name_variants_and_no_partial_matches() -> None:
    module = _module()
    assert module.normalize_company_name("Acme & Co. (India) Ltd.") == (
        module.normalize_company_name("ACME and Co India Limited")
    )
    assert module.normalize_company_name("  Beta   Ltd  ") == (
        module.normalize_company_name("beta limited")
    )
    assert module.normalize_company_name("Alpha") != module.normalize_company_name(
        "Alpha Industries Ltd."
    )


def test_pre2015_normalized_name_match_resolves_and_partial_stays_unknown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    _v2_capture(
        root,
        rows=[("Acme & Co. (India) Ltd.", "Capital Goods", "ACME", "EQ", _isin(20))],
    )
    rows = [
        [
            "nifty500",
            "2010-03-01",
            "2010-03-10",
            "add",
            "",
            "ACME and Co India Limited",
            NOTICE_SOURCE,
            "5",
            "UNRESOLVED_SYMBOL",
        ],
        [
            "nifty500",
            "2011-03-01",
            "2011-03-10",
            "add",
            "",
            "Acme",
            NOTICE_SOURCE,
            "6",
            "UNRESOLVED_SYMBOL",
        ],
    ]
    pre = _write_csv(tmp_path / "pre_norm.csv", PRE2015_HEADER, rows)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    by_name = {
        row["company_name"]: row
        for row in _read_csv(tmp_path / "out" / "resolutions.csv")
    }
    assert by_name["ACME and Co India Limited"]["resolution_status"] == (
        "RESOLVED_OFFICIAL_NAME_MATCH_RETROSPECTIVE"
    )
    assert by_name["ACME and Co India Limited"]["resolved_symbol"] == "ACME"
    assert by_name["Acme"]["resolution_status"] == "UNRESOLVED_SYMBOL"
    assert by_name["Acme"]["resolution_reason"] == "NO_OFFICIAL_NAME_MATCH"


def test_pre2015_ambiguous_name_across_symbols_is_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    _v2_capture(
        root,
        rows=[
            ("Twin Corp Ltd.", "Capital Goods", "TWINA", "EQ", _isin(31)),
            ("Twin Corp Limited", "Capital Goods", "TWINB", "EQ", _isin(32)),
        ],
    )
    rows = [
        [
            "nifty500",
            "2010-04-01",
            "2010-04-08",
            "add",
            "",
            "Twin Corp Ltd",
            NOTICE_SOURCE,
            "77",
            "UNRESOLVED_SYMBOL",
        ]
    ]
    pre = _write_csv(tmp_path / "pre_amb.csv", PRE2015_HEADER, rows)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    row = _read_csv(tmp_path / "out" / "resolutions.csv")[0]
    assert row["resolution_status"] == "AMBIGUOUS_NAME_MATCH"
    assert row["resolved_symbol"] == ""
    assert row["resolved_isin"] == ""
    assert row["resolution_reason"] == "MULTIPLE_OFFICIAL_NAME_MATCHES"
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["pre2015_resolution"]["ambiguous"] == 1
    gaps = _read_json(tmp_path / "out" / "gaps.json")
    assert gaps["gap_reasons"]["PRE2015_AMBIGUOUS_NAME_MATCH"] == 1
    assert any(
        item["company_name"] == "Twin Corp Ltd"
        and item["resolution_status"] == "AMBIGUOUS_NAME_MATCH"
        for item in gaps["pre2015_resolutions"]
    )


def test_pre2015_conflicting_official_isin_observation_blocks_resolution(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    # Roster names ALPHA and binds it to _isin(1); udiff on a later date has the
    # same symbol with a different ISIN, which contradicts unique identity.
    _v2_capture(
        root,
        rows=[("Unique Name Ltd.", "Capital Goods", "UNIQ", "EQ", _isin(40))],
    )
    _bhavcopy_session(
        root,
        "udiff",
        "2024-01-02",
        _udiff_csv(
            [("UNIQ", "EQ", _isin(41), "Unique Name Ltd.")],
            session="2024-01-02",
        ),
    )
    rows = [
        [
            "nifty500",
            "2011-05-01",
            "2011-05-10",
            "add",
            "",
            "Unique Name Limited",
            NOTICE_SOURCE,
            "9",
            "UNRESOLVED_SYMBOL",
        ]
    ]
    pre = _write_csv(tmp_path / "pre_conflict.csv", PRE2015_HEADER, rows)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    row = _read_csv(tmp_path / "out" / "resolutions.csv")[0]
    assert row["resolution_status"] == "AMBIGUOUS_NAME_MATCH"
    assert row["resolved_symbol"] == ""
    assert row["resolution_reason"] in {
        "MULTIPLE_OFFICIAL_NAME_MATCHES",
        "CONFLICTING_OFFICIAL_OBSERVATION",
    }


def test_pre2015_same_name_multiple_isins_same_symbol_is_ambiguous(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    _v2_capture(
        root,
        rows=[("Split Co Ltd.", "Capital Goods", "SPLITCO", "EQ", _isin(50))],
        captured_at=datetime(2014, 1, 22, 9, 16, 41, tzinfo=UTC),
    )
    _v2_capture(
        root,
        rows=[("Split Co Limited", "Capital Goods", "SPLITCO", "EQ", _isin(51))],
        captured_at=datetime(2015, 3, 25, 11, 21, 54, tzinfo=UTC),
    )
    rows = [
        [
            "nifty500",
            "2011-06-01",
            "2011-06-10",
            "add",
            "",
            "Split Co Ltd.",
            NOTICE_SOURCE,
            "10",
            "UNRESOLVED_SYMBOL",
        ]
    ]
    pre = _write_csv(tmp_path / "pre_split.csv", PRE2015_HEADER, rows)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    row = _read_csv(tmp_path / "out" / "resolutions.csv")[0]
    assert row["resolution_status"] == "AMBIGUOUS_NAME_MATCH"
    assert row["resolution_reason"] == "MULTIPLE_OFFICIAL_NAME_MATCHES"


def test_pre2015_name_variant_conflict_on_same_pair_still_resolves_identity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "udiff",
        "2024-02-08",
        _udiff_csv(
            [("BRIGADE", "EQ", _isin(3), "BRIGADE ENTERPRISES L")],
            session="2024-02-08",
        ),
    )
    raw, roster = _roster_csv_bytes(
        "nifty500",
        [
            (
                "Brigade Enterprises Limited",
                "Construction Materials",
                "BRIGADE",
                "EQ",
                _isin(3),
            )
        ],
    )
    _v2_capture(
        root,
        raw=raw,
        roster_rows=roster,
        captured_at=datetime(2024, 2, 8, 12, 0, 0, tzinfo=IST),
    )
    v2, _pre = _write_notices(tmp_path)
    rows = [
        [
            "nifty500",
            "2010-03-04",
            "2010-03-11",
            "add",
            "",
            "Brigade Enterprises Ltd.",
            NOTICE_SOURCE,
            "2",
            "UNRESOLVED_SYMBOL",
        ]
    ]
    pre = _write_csv(tmp_path / "pre_brigade.csv", PRE2015_HEADER, rows)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["identity_conflicts"]["by_type"]["COMPANY_NAME_CONFLICT"] == 1
    resolution = _read_csv(tmp_path / "out" / "resolutions.csv")[0]
    assert (
        resolution["resolution_status"] == "RESOLVED_OFFICIAL_NAME_MATCH_RETROSPECTIVE"
    )
    assert resolution["resolved_symbol"] == "BRIGADE"
    assert resolution["resolved_isin"] == _isin(3)
    assert resolution["decision_time_proven"] == "false"


def test_pre2015_resolution_counts_by_original_year_and_status(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    _v2_capture(
        root,
        rows=[
            ("Resolved One Ltd.", "Capital Goods", "RESONE", "EQ", _isin(60)),
            ("Ambig One Ltd.", "Capital Goods", "AMBIGA", "EQ", _isin(61)),
            ("Ambig One Limited", "Capital Goods", "AMBIGB", "EQ", _isin(62)),
        ],
    )
    rows = [
        [
            "nifty500",
            "2010-01-04",
            "2010-01-12",
            "add",
            "",
            "Resolved One Ltd",
            NOTICE_SOURCE,
            "1",
            "UNRESOLVED_SYMBOL",
        ],
        [
            "nifty500",
            "2010-02-04",
            "2010-02-12",
            "add",
            "",
            "Ambig One Ltd",
            NOTICE_SOURCE,
            "2",
            "UNRESOLVED_SYMBOL",
        ],
        [
            "nifty500",
            "2011-02-10",
            "2011-02-17",
            "add",
            "",
            "Unknown Co Ltd",
            NOTICE_SOURCE,
            "3",
            "UNRESOLVED_SYMBOL",
        ],
    ]
    pre = _write_csv(tmp_path / "pre_counts.csv", PRE2015_HEADER, rows)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    resolution = summary["pre2015_resolution"]
    assert resolution["input_unresolved_rows"] == 3
    assert resolution["resolved"] == 1
    assert resolution["ambiguous"] == 1
    assert resolution["unresolved"] == 1
    assert resolution["by_status"] == {
        "RESOLVED_OFFICIAL_NAME_MATCH_RETROSPECTIVE": 1,
        "AMBIGUOUS_NAME_MATCH": 1,
        "UNRESOLVED_SYMBOL": 1,
    }
    assert resolution["by_year_status"]["2010"] == {
        "RESOLVED_OFFICIAL_NAME_MATCH_RETROSPECTIVE": 1,
        "AMBIGUOUS_NAME_MATCH": 1,
        "UNRESOLVED_SYMBOL": 0,
        "total": 2,
    }
    assert resolution["by_year_status"]["2011"] == {
        "RESOLVED_OFFICIAL_NAME_MATCH_RETROSPECTIVE": 0,
        "AMBIGUOUS_NAME_MATCH": 0,
        "UNRESOLVED_SYMBOL": 1,
        "total": 1,
    }
    rows_out = _read_csv(tmp_path / "out" / "resolutions.csv")
    assert len(rows_out) == 3
    assert [row["published"] for row in rows_out] == sorted(
        row["published"] for row in rows_out
    )
    assert all(row["resolution"] == "UNRESOLVED_SYMBOL" for row in rows_out)
    assert all(row["symbol"] == "" for row in rows_out)
    assert _csv_header(tmp_path / "out" / "resolutions.csv")[:9] == PRE2015_HEADER


# ---------------------------------------------------------------------------
# Dixon explicit succession evidence
# ---------------------------------------------------------------------------


def test_dixon_evidence_verifies_and_emits_explicit_succession_link(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    _bhavcopy_session(
        root,
        "legacy",
        "2021-03-17",
        _legacy_csv([("DIXON", "EQ", "INE935N01012")], session="2021-03-17"),
    )
    _bhavcopy_session(
        root,
        "legacy",
        "2021-03-18",
        _legacy_csv([("DIXON", "EQ", "INE935N01020")], session="2021-03-18"),
    )
    texts, receipts = _dixon_evidence(root)
    code, _stdout, stderr = _run(
        _args(root, v2, pre, tmp_path / "out"),
        capsys,
        text_extractor=_extractor_for(texts),
    )
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    links = summary["succession_links"]
    assert len(links) == 1
    link = links[0]
    assert link["symbol"] == "DIXON"
    assert link["predecessor_isin"] == "INE935N01012"
    assert link["successor_isin"] == "INE935N01020"
    assert link["reason"] == "FACE_VALUE_SPLIT_1_TO_5"
    assert link["issuer_filing_date"] == "2021-03-08"
    assert link["record_date"] == "2021-03-19"
    assert link["exchange_circular_date"] == "2021-03-16"
    assert link["ex_date"] == "2021-03-18"
    assert link["effective_date"] == "2021-03-19"
    assert "w.e.f. March 19, 2021" in link["effective_date_wording"]
    assert "Ex-date i.e. March 18, 2021" in link["ex_date_wording"]
    assert link["effective_date_wording"] != link["ex_date_wording"]
    assert link["evidence_status"] == "EXPLICIT_OFFICIAL_SUCCESSION"
    assert link["decision_time_proven"] is False
    assert (
        link["source_digests"]["issuer_record_date_pdf_sha256"] == receipts[0]["sha256"]
    )
    assert (
        link["source_digests"]["mse_isin_circular_pdf_sha256"] == receipts[1]["sha256"]
    )
    assert link["source_urls"]["issuer_record_date"] == DIXON_ISSUER_URL
    assert link["source_urls"]["mse_isin_circular"] == DIXON_CIRCULAR_URL
    transitions = _read_csv(tmp_path / "out" / "transitions.csv")
    explicit = [
        row
        for row in transitions
        if row["transition_type"] == "EXPLICIT_OFFICIAL_SUCCESSION"
    ]
    assert len(explicit) == 1
    assert explicit[0]["symbol"] == "DIXON"
    assert explicit[0]["isin"] == "INE935N01012"
    assert explicit[0]["related_isin"] == "INE935N01020"
    assert explicit[0]["succession_status"] == "EXPLICIT_OFFICIAL_SUCCESSION"
    assert explicit[0]["decision_time_proven"] == "false"
    dixon_rows = [
        row
        for row in transitions
        if row["transition_type"] == "SYMBOL_MULTIPLE_ISINS"
        and row["symbol"] == "DIXON"
    ]
    assert len(dixon_rows) == 1
    assert dixon_rows[0]["succession_status"] == "EXPLICIT_OFFICIAL_SUCCESSION"
    summary_inputs = summary["inputs"]["explicit_succession"]
    assert summary_inputs["verified_document_count"] == 2
    assert summary_inputs["verified_link_count"] == 1
    assert len(summary_inputs["digest"]) == 64
    gaps = _read_json(tmp_path / "out" / "gaps.json")
    assert "DIXON_EVIDENCE_UNAVAILABLE" not in gaps["gap_reasons"]


@pytest.mark.parametrize(
    "mutation",
    [
        "pdf_tamper",
        "receipt_sha",
        "receipt_url",
        "receipt_missing_key",
        "missing_pdf",
        "not_pdf_magic",
        "extra_file",
        "symlink_pdf",
    ],
)
def test_dixon_evidence_rejects_receipt_and_pdf_tamper(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mutation: str
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    texts, receipts = _dixon_evidence(root)
    directory = root / "universe_snapshots" / "official-dixon-successor"
    issuer_receipt = directory / f"issuer-record-date-{receipts[0]['sha256']}.json"
    issuer_pdf = directory / f"{receipts[0]['sha256']}.pdf"
    if mutation == "pdf_tamper":
        issuer_pdf.write_bytes(issuer_pdf.read_bytes() + b"tamper")
    elif mutation == "receipt_sha":
        payload = json.loads(issuer_receipt.read_text(encoding="utf-8"))
        payload["sha256"] = "0" * 64
        issuer_receipt.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    elif mutation == "receipt_url":
        payload = json.loads(issuer_receipt.read_text(encoding="utf-8"))
        payload["source"] = "https://evil.example/record-date.pdf"
        issuer_receipt.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    elif mutation == "receipt_missing_key":
        payload = json.loads(issuer_receipt.read_text(encoding="utf-8"))
        del payload["retrieved_at"]
        issuer_receipt.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    elif mutation == "missing_pdf":
        issuer_pdf.unlink()
    elif mutation == "not_pdf_magic":
        bad = b"not a pdf"
        payload = json.loads(issuer_receipt.read_text(encoding="utf-8"))
        sha = hashlib.sha256(bad).hexdigest()
        issuer_pdf.unlink()
        (directory / f"{sha}.pdf").write_bytes(bad)
        payload["sha256"] = sha
        issuer_receipt.unlink()
        issuer_receipt = directory / f"issuer-record-date-{sha}.json"
        issuer_receipt.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    elif mutation == "extra_file":
        (directory / "unexpected.txt").write_text("x", encoding="utf-8")
    else:
        moved = directory / "moved.pdf"
        issuer_pdf.rename(moved)
        issuer_pdf.symlink_to(moved)
    code, _stdout, stderr = _run(
        _args(root, v2, pre, tmp_path / "out"),
        capsys,
        text_extractor=_extractor_for(texts),
    )
    assert code == 2, stderr
    assert stderr.startswith("error: ")


@pytest.mark.parametrize(
    "mutation",
    [
        "issuer_filing_date",
        "record_date",
        "circular_date",
        "effective_date_shift",
        "ex_date_shift",
        "missing_ex_date_wording",
        "wrong_isin",
        "wrong_ratio",
        "wrong_symbol",
        "missing_company",
    ],
)
def test_dixon_evidence_rejects_text_and_date_mismatches(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mutation: str
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    issuer = _dixon_issuer_text()
    circular = _dixon_circular_text()
    if mutation == "issuer_filing_date":
        issuer = issuer.replace("08 th March, 2021", "09 th March, 2021")
    elif mutation == "record_date":
        issuer = issuer.replace("19 th March 2021", "20 th March 2021")
    elif mutation == "circular_date":
        circular = circular.replace("March 16, 2021", "March 17, 2021")
    elif mutation == "effective_date_shift":
        circular = circular.replace("March 19, 2021", "March 18, 2021")
    elif mutation == "ex_date_shift":
        circular = circular.replace("March 18, 2021", "March 19, 2021")
    elif mutation == "missing_ex_date_wording":
        circular = circular.replace(
            "The New ISIN shall be effective for all trades done on and from the Ex-date i.e. March 18, 2021.",
            "The new ISIN is effective March 18, 2021.",
        )
    elif mutation == "wrong_isin":
        circular = circular.replace("INE935N01020", "INE935N01099")
    elif mutation == "wrong_ratio":
        issuer = issuer.replace("1:5", "1:10")
    elif mutation == "wrong_symbol":
        circular = circular.replace("(DIXON)", "(DIX1)").replace("  DIXON ", "  DIX1  ")
    else:
        circular = circular.replace("Dixon Technologies", "Unknown Technologies")
    texts, _receipts = _dixon_evidence(root, issuer_text=issuer, circular_text=circular)
    code, _stdout, stderr = _run(
        _args(root, v2, pre, tmp_path / "out"),
        capsys,
        text_extractor=_extractor_for(texts),
    )
    assert code == 2, stderr
    assert stderr.startswith("error: ")


def test_dixon_evidence_uses_bounded_pdftotext_layout_when_not_injected(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    directory = root / "universe_snapshots" / "official-dixon-successor"
    directory.mkdir(parents=True, exist_ok=True)
    issuer_text = _dixon_issuer_text()
    circular_text = _dixon_circular_text()
    issuer_pdf = b"%PDF-1.4\n@@TEXT@@\n" + issuer_text.encode() + b"\n%%EOF\n"
    circular_pdf = b"%PDF-1.4\n@@TEXT@@\n" + circular_text.encode() + b"\n%%EOF\n"
    for prefix, url, pdf_bytes in (
        ("issuer-record-date", DIXON_ISSUER_URL, issuer_pdf),
        ("mse-isin-circular", DIXON_CIRCULAR_URL, circular_pdf),
    ):
        sha = hashlib.sha256(pdf_bytes).hexdigest()
        (directory / f"{sha}.pdf").write_bytes(pdf_bytes)
        _write_json(
            directory / f"{prefix}-{sha}.json",
            {
                "source": url,
                "sha256": sha,
                "retrieved_at": "2026-12-16T09:36:47.132718+00:00",
            },
        )
    bin_dir = tmp_path / "fakebin"
    bin_dir.mkdir()
    script = bin_dir / "pdftotext"
    script.write_text(
        f"#!{sys.executable}\n"
        "import sys\n"
        "from pathlib import Path\n"
        "if '-layout' not in sys.argv or '-enc' not in sys.argv:\n"
        "    sys.exit(9)\n"
        "pdf = [a for a in sys.argv[1:] if a.endswith('.pdf')]\n"
        "if len(pdf) != 1:\n"
        "    sys.exit(8)\n"
        "raw = Path(pdf[0]).read_bytes()\n"
        "text = raw.split(b'@@TEXT@@\\n', 1)[1].split(b'\\n%%EOF', 1)[0]\n"
        "sys.stdout.buffer.write(text)\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ.get('PATH', '')}")
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    link = _read_json(tmp_path / "out" / "summary.json")["succession_links"][0]
    assert link["successor_isin"] == "INE935N01020"

    # Making the helper fail must fail closed and sanitized.
    script.write_text("#!/bin/sh\nexit 7\n", encoding="utf-8")
    script.chmod(0o755)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out_fail"), capsys)
    assert code == 2
    assert stderr.startswith("error: ")
    _assert_no_private_path(stderr, root, tmp_path)


def test_dixon_explicit_succession_marks_name_transition_and_uses_roster_legal_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "legacy",
        "2021-03-17",
        _legacy_csv([("DIXON", "EQ", "INE935N01012")], session="2021-03-17"),
    )
    _bhavcopy_session(
        root,
        "legacy",
        "2021-03-18",
        _legacy_csv([("DIXON", "EQ", "INE935N01020")], session="2021-03-18"),
    )
    _bhavcopy_session(
        root,
        "udiff",
        "2024-01-01",
        _udiff_csv(
            [("DIXON", "EQ", "INE935N01020", "DIXON TECHNO (INDIA) LTD")],
            session="2024-01-01",
        ),
    )
    _v2_capture(
        root,
        rows=[
            (
                "Dixon Technologies (India) Ltd.",
                "Capital Goods",
                "DIXON",
                "EQ",
                "INE935N01012",
            )
        ],
        captured_at=datetime(2019, 2, 1, 12, 0, 0, tzinfo=IST),
    )
    _v2_capture(
        root,
        rows=[
            (
                "Dixon Technologies (India) Ltd.",
                "Capital Goods",
                "DIXON",
                "EQ",
                "INE935N01020",
            )
        ],
        captured_at=datetime(2024, 2, 8, 12, 0, 0, tzinfo=IST),
    )
    texts, _receipts = _dixon_evidence(root)
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(
        _args(root, v2, pre, tmp_path / "out"),
        capsys,
        text_extractor=_extractor_for(texts),
    )
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["observations"]["evidence_label"] == "OBSERVED_OFFICIAL_IDENTITY"
    assert summary["transitions"]["row_count"] == 3
    assert summary["transitions"]["by_succession_status"] == {
        "EXPLICIT_OFFICIAL_SUCCESSION": 3
    }
    assert summary["transitions"]["by_evidence_label"] == {
        "EXPLICIT_OFFICIAL_SUCCESSION": 1,
        "OBSERVED_OFFICIAL_IDENTITY": 2,
    }
    link = summary["succession_links"][0]
    assert link["evidence_status"] == "EXPLICIT_OFFICIAL_SUCCESSION"
    expected_evidence_dates = ";".join(
        f"{key}={value}"
        for key, value in sorted(
            {
                "circular_date": link["exchange_circular_date"],
                "effective_date": link["effective_date"],
                "ex_date": link["ex_date"],
                "issuer_filing_date": link["issuer_filing_date"],
                "record_date": link["record_date"],
            }.items()
        )
    )
    header = _csv_header(tmp_path / "out" / "transitions.csv")
    assert "evidence_label" in header
    rows = _read_csv(tmp_path / "out" / "transitions.csv")
    dedicated = [
        row for row in rows if row["transition_type"] == "EXPLICIT_OFFICIAL_SUCCESSION"
    ]
    assert len(dedicated) == 1
    assert dedicated[0]["evidence_label"] == "EXPLICIT_OFFICIAL_SUCCESSION"
    assert dedicated[0]["succession_status"] == "EXPLICIT_OFFICIAL_SUCCESSION"
    assert dedicated[0]["company_name"] == "Dixon Technologies (India) Ltd."
    symbol_rows = [
        row for row in rows if row["transition_type"] == "SYMBOL_MULTIPLE_ISINS"
    ]
    assert len(symbol_rows) == 1
    assert symbol_rows[0]["evidence_label"] == "OBSERVED_OFFICIAL_IDENTITY"
    assert symbol_rows[0]["succession_status"] == "EXPLICIT_OFFICIAL_SUCCESSION"
    assert symbol_rows[0]["evidence_dates"] == expected_evidence_dates
    assert symbol_rows[0]["reason"] == "FACE_VALUE_SPLIT_1_TO_5"
    assert symbol_rows[0]["company_name"] == "Dixon Technologies (India) Ltd."
    assert "DIXON TECHNO" not in symbol_rows[0]["company_name"]
    name_rows = [row for row in rows if row["transition_type"] == "NAME_MULTIPLE_ISINS"]
    assert len(name_rows) == 1
    assert name_rows[0]["symbol"] == "DIXON"
    assert name_rows[0]["related_symbol"] == "DIXON"
    assert name_rows[0]["isin"] == "INE935N01012"
    assert name_rows[0]["related_isin"] == "INE935N01020"
    assert name_rows[0]["evidence_label"] == "OBSERVED_OFFICIAL_IDENTITY"
    assert name_rows[0]["succession_status"] == "EXPLICIT_OFFICIAL_SUCCESSION"
    assert name_rows[0]["evidence_dates"] == expected_evidence_dates
    assert name_rows[0]["reason"] == "FACE_VALUE_SPLIT_1_TO_5"
    assert name_rows[0]["company_name"] == "Dixon Technologies (India) Ltd."


# ---------------------------------------------------------------------------
# Identity transitions, conflicts, precedence and unresolved succession
# ---------------------------------------------------------------------------


def test_artifacts_emit_observed_official_identity_label(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "legacy",
        "2011-06-22",
        _legacy_csv([("OLDSYM", "EQ", _isin(70))], session="2011-06-22"),
    )
    _bhavcopy_session(
        root,
        "legacy",
        "2011-06-23",
        _legacy_csv([("NEWSYM", "EQ", _isin(70))], session="2011-06-23"),
    )
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["observations"]["evidence_label"] == "OBSERVED_OFFICIAL_IDENTITY"
    assert summary["transitions"]["by_evidence_label"] == {
        "OBSERVED_OFFICIAL_IDENTITY": 1
    }
    header = _csv_header(tmp_path / "out" / "transitions.csv")
    assert "evidence_label" in header
    rows = _read_csv(tmp_path / "out" / "transitions.csv")
    assert len(rows) == 1
    assert rows[0]["evidence_label"] == "OBSERVED_OFFICIAL_IDENTITY"


def test_isin_to_multiple_symbols_transition_is_succession_unresolved(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "legacy",
        "2011-06-22",
        _legacy_csv([("OLDSYM", "EQ", _isin(70))], session="2011-06-22"),
    )
    _bhavcopy_session(
        root,
        "legacy",
        "2011-06-23",
        _legacy_csv([("NEWSYM", "EQ", _isin(70))], session="2011-06-23"),
    )
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    rows = _read_csv(tmp_path / "out" / "transitions.csv")
    matches = [row for row in rows if row["transition_type"] == "ISIN_MULTIPLE_SYMBOLS"]
    assert len(matches) == 1
    row = matches[0]
    assert row["isin"] == _isin(70)
    assert row["related_isin"] == _isin(70)
    assert (row["symbol"], row["related_symbol"]) == ("OLDSYM", "NEWSYM")
    assert row["first_date"] == "2011-06-22"
    assert row["last_date"] == "2011-06-22"
    assert row["related_first_date"] == "2011-06-23"
    assert row["related_last_date"] == "2011-06-23"
    assert row["observation_count"] == "1"
    assert row["related_observation_count"] == "1"
    assert row["source_kinds"] == "bhavcopy_legacy"
    assert row["conflict_flag"] == "false"
    assert row["overlap_conflict"] == "false"
    assert row["succession_status"] == "SUCCESSION_UNRESOLVED"
    assert len(row["source_digests"]) == 64
    assert len(row["related_source_digests"]) == 64
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["transitions"]["isin_to_multiple_symbols"] == 1
    assert summary["transitions"]["by_succession_status"]["SUCCESSION_UNRESOLVED"] >= 1
    assert summary["succession_links"] == []


def test_symbol_to_multiple_isins_clean_handoff_is_unresolved_not_overlap(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "legacy",
        "2011-06-22",
        _legacy_csv([("SWITCH", "EQ", _isin(71))], session="2011-06-22"),
    )
    _bhavcopy_session(
        root,
        "legacy",
        "2011-06-23",
        _legacy_csv([("SWITCH", "EQ", _isin(72))], session="2011-06-23"),
    )
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    rows = _read_csv(tmp_path / "out" / "transitions.csv")
    matches = [row for row in rows if row["transition_type"] == "SYMBOL_MULTIPLE_ISINS"]
    assert len(matches) == 1
    row = matches[0]
    assert row["symbol"] == "SWITCH"
    assert row["isin"] == _isin(71)
    assert row["related_isin"] == _isin(72)
    assert row["overlap_conflict"] == "false"
    assert row["conflict_flag"] == "false"
    assert row["succession_status"] == "SUCCESSION_UNRESOLVED"
    assert row["reason"] == "OBSERVED_IDENTITY_CHANGE_NO_EXPLICIT_SUCCESSION_EVIDENCE"


def test_same_session_symbol_isin_overlap_conflict_is_explicit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "legacy",
        "2011-06-22",
        _legacy_csv(
            [
                ("OVERLAP", "EQ", _isin(73)),
                ("OVERLAP", "EQ", _isin(74)),
            ],
            session="2011-06-22",
        ),
    )
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["identity_conflicts"]["by_type"]["SYMBOL_ISIN_CONFLICT"] == 1
    assert summary["canonical_dated_observations"]["by_source_kind"]["CONFLICT"] >= 1
    rows = _read_csv(tmp_path / "out" / "transitions.csv")
    conflicts = [
        row for row in rows if row["transition_type"] == "SYMBOL_ISIN_CONFLICT"
    ]
    assert len(conflicts) == 1
    conflict = conflicts[0]
    assert conflict["conflict_flag"] == "true"
    assert conflict["overlap_conflict"] == "true"
    assert conflict["first_date"] == "2011-06-22"
    assert len(conflict["source_digests"].split(";")) == 1
    overlap_rows = [
        row
        for row in rows
        if row["transition_type"] == "SYMBOL_MULTIPLE_ISINS"
        and row["symbol"] == "OVERLAP"
    ]
    assert len(overlap_rows) == 1
    assert overlap_rows[0]["overlap_conflict"] == "true"
    assert overlap_rows[0]["conflict_flag"] == "true"


def test_same_date_conflicting_official_sources_report_conflict_not_silent_choice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    # Official roster captured on the same date as the legacy Bhavcopy session
    # binds ALPHA to a different ISIN; the conflict must not be silently resolved
    # by precedence.
    roster_capture = _v2_capture(
        root,
        rows=[("Alpha Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(80))],
        captured_at=datetime(2011, 6, 22, 9, 0, 0, tzinfo=IST),
    )
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    conflicts = summary["identity_conflicts"]
    assert conflicts["count"] >= 1
    assert conflicts["by_type"]["SYMBOL_ISIN_CONFLICT"] >= 1
    assert summary["canonical_dated_observations"]["by_source_kind"]["CONFLICT"] >= 1
    rows = _read_csv(tmp_path / "out" / "transitions.csv")
    conflict_rows = [
        row for row in rows if row["transition_type"] == "SYMBOL_ISIN_CONFLICT"
    ]
    assert any(
        row["first_date"] == "2011-06-22"
        and "bhavcopy_legacy" in row["source_kinds"]
        and "official_roster" in row["source_kinds"]
        and len(row["source_digests"].split(";")) >= 2
        and roster_capture["sha256"] in row["source_digests"].split(";")
        for row in conflict_rows
    )


def test_official_precedence_selects_roster_when_same_date_sources_agree(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "udiff",
        "2024-01-01",
        _udiff_csv(
            [("ALPHA", "EQ", _isin(1), "Alpha Industries Ltd")],
            session="2024-01-01",
        ),
    )
    raw, roster = _roster_csv_bytes(
        "nifty500",
        [
            (
                "Alpha Industries Limited",
                "Capital Goods",
                "ALPHA",
                "EQ",
                _isin(1),
            )
        ],
    )
    _v2_capture(
        root,
        raw=raw,
        roster_rows=roster,
        captured_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=IST),
    )
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["identity_conflicts"]["count"] == 0
    canonical = summary["canonical_dated_observations"]["by_source_kind"]
    assert canonical["official_roster"] == 500
    assert canonical["bhavcopy_udiff"] == 0
    assert canonical["CONFLICT"] == 0
    assert summary["observations"]["by_source_kind"]["bhavcopy_udiff"] == 1
    assert summary["observations"]["by_source_kind"]["official_roster"] == 500


def test_company_name_conflict_at_same_date_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "udiff",
        "2024-01-01",
        _udiff_csv(
            [("ALPHA", "EQ", _isin(1), "Totally Different Name Ltd")],
            session="2024-01-01",
        ),
    )
    raw, roster = _roster_csv_bytes(
        "nifty500",
        [("Alpha Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(1))],
    )
    _v2_capture(
        root,
        raw=raw,
        roster_rows=roster,
        captured_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=IST),
    )
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["identity_conflicts"]["by_type"]["COMPANY_NAME_CONFLICT"] == 1
    rows = _read_csv(tmp_path / "out" / "transitions.csv")
    matches = [row for row in rows if row["transition_type"] == "COMPANY_NAME_CONFLICT"]
    assert len(matches) == 1
    assert "totally different name" in matches[0]["normalized_name"]
    assert "alpha industries" in matches[0]["normalized_name"]
    assert matches[0]["company_name"] == (
        "Alpha Industries Limited|Totally Different Name Ltd"
    )


def test_isin_symbol_conflict_row_preserves_original_company_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "udiff",
        "2024-01-01",
        _udiff_csv(
            [("DCBBANK", "EQ", _isin(95), "DCB Bank Limited")],
            session="2024-01-01",
        ),
    )
    _v2_capture(
        root,
        rows=[
            (
                "Development Credit Bank Ltd.",
                "Financial Services",
                "DCB",
                "EQ",
                _isin(95),
            )
        ],
        captured_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=IST),
    )
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    rows = _read_csv(tmp_path / "out" / "transitions.csv")
    conflict = next(
        row for row in rows if row["transition_type"] == "ISIN_SYMBOL_CONFLICT"
    )
    assert conflict["company_name"] == ("DCB Bank Limited|Development Credit Bank Ltd.")
    assert conflict["succession_status"] == "SUCCESSION_UNRESOLVED"


def test_pair_display_name_prefers_official_roster_and_joins_originals(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "legacy",
        "2011-06-22",
        _legacy_csv(
            [
                ("PREC", "EQ", _isin(700)),
                ("UDONLY", "EQ", _isin(702)),
            ],
            session="2011-06-22",
        ),
    )
    _bhavcopy_session(
        root,
        "udiff",
        "2024-01-01",
        _udiff_csv(
            [
                ("PREC", "EQ", _isin(701), "PREC UDIIFF SHORT"),
                ("UDONLY", "EQ", _isin(703), "Udon Only Ltd."),
            ],
            session="2024-01-01",
        ),
    )
    for captured_at, company in (
        (datetime(2024, 1, 1, 12, 0, 0, tzinfo=IST), "Prec Official Alpha Ltd."),
        (datetime(2024, 2, 8, 12, 0, 0, tzinfo=IST), "Prec Official Beta Ltd."),
    ):
        _v2_capture(
            root,
            rows=[(company, "Capital Goods", "PREC", "EQ", _isin(701))],
            captured_at=captured_at,
        )
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    rows = _read_csv(tmp_path / "out" / "transitions.csv")
    prec_rows = [
        row
        for row in rows
        if row["transition_type"] == "SYMBOL_MULTIPLE_ISINS" and row["symbol"] == "PREC"
    ]
    assert len(prec_rows) == 1
    assert prec_rows[0]["company_name"] == (
        "Prec Official Alpha Ltd.|Prec Official Beta Ltd."
    )
    assert "PREC UDIIFF SHORT" not in prec_rows[0]["company_name"]
    udonly_rows = [
        row
        for row in rows
        if row["transition_type"] == "SYMBOL_MULTIPLE_ISINS"
        and row["symbol"] == "UDONLY"
    ]
    assert len(udonly_rows) == 1
    assert udonly_rows[0]["company_name"] == "Udon Only Ltd."


def test_name_to_multiple_symbols_and_isins_only_from_official_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    # Two different symbols carrying the same normalized official name on
    # different dates, plus the same symbol on two ISINs under that name.
    _bhavcopy_session(
        root,
        "udiff",
        "2024-01-01",
        _udiff_csv(
            [
                ("DUPA", "EQ", _isin(85), "Twin Name Ltd."),
                ("DUPB", "EQ", _isin(85), "Twin Name Limited"),
            ],
            session="2024-01-01",
        ),
    )
    _bhavcopy_session(
        root,
        "udiff",
        "2024-01-02",
        _udiff_csv(
            [
                ("DUPA", "EQ", _isin(86), "Twin Name Limited"),
                ("LEGACYNOISE", "EQ", _isin(87), "Other Name Ltd."),
            ],
            session="2024-01-02",
        ),
    )
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    rows = _read_csv(tmp_path / "out" / "transitions.csv")
    name_symbol_rows = [
        row for row in rows if row["transition_type"] == "NAME_MULTIPLE_SYMBOLS"
    ]
    assert any(
        row["normalized_name"] == "twin name"
        and {row["symbol"], row["related_symbol"]} == {"DUPA", "DUPB"}
        and row["conflict_flag"] == "true"
        and row["succession_status"] == "SUCCESSION_UNRESOLVED"
        for row in name_symbol_rows
    )
    name_isin_rows = [
        row for row in rows if row["transition_type"] == "NAME_MULTIPLE_ISINS"
    ]
    assert any(
        row["normalized_name"] == "twin name"
        and {row["isin"], row["related_isin"]} == {_isin(85), _isin(86)}
        and row["conflict_flag"] == "true"
        for row in name_isin_rows
    )
    # No names exist in legacy rows, so names cannot leak from a symbol-only row.
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["observations"]["unique_normalized_names"] == 2


def test_transition_dates_are_not_filled_across_observed_gap(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    _bhavcopy_session(
        root,
        "legacy",
        "2011-06-22",
        _legacy_csv([("GAPCO", "EQ", _isin(88))], session="2011-06-22"),
    )
    _bhavcopy_session(
        root,
        "udiff",
        "2024-01-01",
        _udiff_csv([("GAPCO", "EQ", _isin(89), "Gap Co Ltd.")], session="2024-01-01"),
    )
    v2, pre = _write_notices(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    rows = _read_csv(tmp_path / "out" / "transitions.csv")
    row = next(
        row
        for row in rows
        if row["transition_type"] == "SYMBOL_MULTIPLE_ISINS"
        and row["symbol"] == "GAPCO"
    )
    assert row["first_date"] == "2011-06-22"
    assert row["last_date"] == "2011-06-22"
    assert row["related_first_date"] == "2024-01-01"
    assert row["related_last_date"] == "2024-01-01"
    assert row["succession_status"] == "SUCCESSION_UNRESOLVED"


# ---------------------------------------------------------------------------
# Determinism, sanitization, containment and immutability
# ---------------------------------------------------------------------------


def test_outputs_are_byte_identical_sorted_sanitized_and_lf_terminated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    texts, _receipts = _dixon_evidence(root)
    first = tmp_path / "out-one"
    second = tmp_path / "out-two"
    code, stdout1, stderr1 = _run(
        _args(root, v2, pre, first), capsys, text_extractor=_extractor_for(texts)
    )
    assert code == 0, stderr1
    code, stdout2, stderr2 = _run(
        _args(root, v2, pre, second), capsys, text_extractor=_extractor_for(texts)
    )
    assert code == 0, stderr2
    assert stdout1 == stdout2
    for name in ("summary.json", "transitions.csv", "resolutions.csv", "gaps.json"):
        left = (first / name).read_bytes()
        right = (second / name).read_bytes()
        assert left == right
        assert left.endswith(b"\n")
        assert b"\r\n" not in left
        text = left.decode("utf-8")
        _assert_no_private_path(text, root, tmp_path, first, second)
        assert "retrieved_at" not in text
        assert "2026-12-25T" not in text
        assert stat.S_IMODE((first / name).stat().st_mode) == 0o644
    summary = _read_json(first / "summary.json")
    assert summary["schema"] == SCHEMA
    assert (
        summary["artifacts"]["transitions_sha256"]
        == hashlib.sha256((first / "transitions.csv").read_bytes()).hexdigest()
    )
    assert (
        summary["artifacts"]["resolutions_sha256"]
        == hashlib.sha256((first / "resolutions.csv").read_bytes()).hexdigest()
    )
    assert (
        summary["artifacts"]["gaps_sha256"]
        == hashlib.sha256((first / "gaps.json").read_bytes()).hexdigest()
    )
    # Raw filler roster names must not be dumped into summary/gaps/transitions.
    summary_text = (first / "summary.json").read_text(encoding="utf-8")
    assert "Filler Company" not in summary_text
    raw = (first / "summary.json").read_text(encoding="utf-8").splitlines()
    assert raw[0].strip() in {"{", '"artifacts": {'} or raw[0].startswith("{")


def test_outputs_must_be_outside_data_root_and_never_overwrite_inputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    inside = root / "summary.json"
    code, _stdout, stderr = _run(
        [
            "build",
            "--data-root",
            str(root),
            "--notices-v2",
            str(v2),
            "--notices-pre2015",
            str(pre),
            "--output-json",
            str(inside),
        ],
        capsys,
    )
    assert code == 2
    assert stderr.startswith("error: ")
    assert not inside.exists()
    _assert_no_private_path(stderr, root, tmp_path)

    for target in (v2, pre):
        code, _stdout, stderr = _run(
            [
                "build",
                "--data-root",
                str(root),
                "--notices-v2",
                str(v2),
                "--notices-pre2015",
                str(pre),
                "--output-json",
                str(target),
            ],
            capsys,
        )
        assert code == 2
    code, _stdout, stderr = _run(
        [
            "build",
            "--data-root",
            str(root),
            "--notices-v2",
            str(v2),
            "--notices-pre2015",
            str(pre),
            "--output-json",
            str(out / "same"),
            "--output-transitions",
            str(out / "same"),
        ],
        capsys,
    )
    assert code == 2
    link = out / "link.json"
    link.symlink_to(out / "target.json")
    code, _stdout, stderr = _run(
        [
            "build",
            "--data-root",
            str(root),
            "--notices-v2",
            str(v2),
            "--notices-pre2015",
            str(pre),
            "--output-json",
            str(link),
        ],
        capsys,
    )
    assert code == 2
    assert v2.exists() and pre.exists()


def test_cli_prints_only_sanitized_status_and_failures_are_sanitized(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    out = tmp_path / "out"
    args = _args(root, v2, pre, out)
    code, stdout, stderr = _run(args, capsys)
    assert code == 0
    assert stderr == ""
    assert "status=ok" in stdout
    assert f"schema={SCHEMA}" in stdout
    assert "summary_sha256=" in stdout
    _assert_no_private_path(stdout + stderr, root, tmp_path, out)
    lines = stdout.splitlines()
    assert len(lines) == 1
    assert "retrieved_at" not in stdout
    assert "Filler Company" not in stdout
    for bad_args in (
        [],
        ["wrong"],
        ["build", "--data-root", str(root)],
        [
            "build",
            "--data-root",
            str(tmp_path / "missing"),
            "--output-json",
            str(out / "x.json"),
        ],
    ):
        code = identity.main(bad_args)
        captured = capsys.readouterr()
        assert code == 2
        assert captured.err.startswith("error: ")
        _assert_no_private_path(captured.err, root, tmp_path)


def test_data_root_and_notice_inputs_are_immutable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    _v2_capture(
        root,
        rows=[("Alpha Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(1))],
    )
    _dixon_evidence(root)
    before_root = _tree(root)
    before_v2 = (v2.read_bytes(), v2.stat().st_mode, v2.stat().st_mtime_ns)
    before_pre = (pre.read_bytes(), pre.stat().st_mode, pre.stat().st_mtime_ns)
    code, _stdout, stderr = _run(
        _args(root, v2, pre, tmp_path / "out"),
        capsys,
        text_extractor=lambda _path: None,
    )
    # Dixon directory exists but text extraction fails closed; the root and
    # notices must still be byte/mtime identical after the failed run.
    assert code == 2
    assert _tree(root) == before_root
    assert (v2.read_bytes(), v2.stat().st_mode, v2.stat().st_mtime_ns) == before_v2
    assert (pre.read_bytes(), pre.stat().st_mode, pre.stat().st_mtime_ns) == before_pre


def test_successful_run_leaves_data_root_and_notice_inputs_unchanged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    _v2_capture(
        root,
        rows=[("Alpha Industries Limited", "Capital Goods", "ALPHA", "EQ", _isin(1))],
    )
    texts, _receipts = _dixon_evidence(root)
    before_root = _tree(root)
    before_notices = {v2: v2.read_bytes(), pre: pre.read_bytes()}
    record_modes = {path: stat.S_IMODE(path.stat().st_mode) for path in before_notices}
    code, _stdout, stderr = _run(
        _args(root, v2, pre, tmp_path / "out"),
        capsys,
        text_extractor=_extractor_for(texts),
    )
    assert code == 0, stderr
    assert _tree(root) == before_root
    for path, payload in before_notices.items():
        assert path.read_bytes() == payload
        assert stat.S_IMODE(path.stat().st_mode) == record_modes[path]


def test_only_json_output_is_required_and_absent_artifacts_are_null(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    out = tmp_path / "only"
    code, _stdout, stderr = _run(_args(root, v2, pre, out, outputs=("json",)), capsys)
    assert code == 0, stderr
    assert sorted(path.name for path in out.iterdir()) == ["summary.json"]
    summary = _read_json(out / "summary.json")
    assert summary["artifacts"] == {
        "transitions_sha256": None,
        "resolutions_sha256": None,
        "gaps_sha256": None,
    }
    assert summary["gaps"]["report_sha256"] is None
    assert summary["transitions"]["row_count"] == 0
    assert summary["pre2015_resolution"]["input_unresolved_rows"] == 1


def test_gaps_report_contains_pre2011_and_pre2015_details(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    gaps = _read_json(tmp_path / "out" / "gaps.json")
    assert gaps["schema"] == GAPS_SCHEMA
    assert gaps["pre2011_bhavcopy"]["reason"] == "UNAVAILABLE_PRE_2011_06_22"
    assert gaps["pre2011_bhavcopy"]["pre2011_sessions_observed"] == 0
    assert len(gaps["pre2015_resolutions"]) == 1
    item = gaps["pre2015_resolutions"][0]
    assert item["company_name"] == "No Match Ltd."
    assert item["resolution_status"] == "UNRESOLVED_SYMBOL"
    assert item["resolution_reason"] == "NO_OFFICIAL_NAME_MATCH"
    assert item["decision_time_proven"] is False
    assert gaps["gap_reasons"]["PRE2015_UNRESOLVED_SYMBOL"] == 1
    assert gaps["observation_gaps"]["company_name_missing"] == 2
    _assert_no_private_path(json.dumps(gaps), root, tmp_path)


def test_dixon_missing_directory_is_explicit_gap_not_fabricated_link(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, v2, pre = _basic_root(tmp_path)
    code, _stdout, stderr = _run(_args(root, v2, pre, tmp_path / "out"), capsys)
    assert code == 0, stderr
    summary = _read_json(tmp_path / "out" / "summary.json")
    assert summary["succession_links"] == []
    assert summary["inputs"]["explicit_succession"]["verified_document_count"] == 0
    gaps = _read_json(tmp_path / "out" / "gaps.json")
    assert gaps["gap_reasons"]["DIXON_EVIDENCE_UNAVAILABLE"] == 1
