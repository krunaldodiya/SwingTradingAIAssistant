"""Synthetic, network-free tests for the historical membership evidence ledger."""

from __future__ import annotations

import base64
import csv
import gzip
import hashlib
import io
import json
import os
import sys
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "rotation_challenger"))
import historical_membership_ledger as ledger  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
SCHEMA = "historical-membership-ledger@v3"
SAME_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
ARCHIVE_ORIGINAL = "https://archives.nseindia.com/content/indices/ind_nifty500list.csv"
V2_ORIGINAL = {
    "nifty500": "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
    "nifty200": "https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv",
}
V2_RECEIPT_KEYS = {
    "schema",
    "index",
    "original",
    "archived_url",
    "captured_at",
    "cdx_sha1_base32",
    "memento_datetime",
    "body_sha256",
    "raw_filename",
    "official_constituents",
}
NOTICE_HEADER = "index,published,effective,state_change,symbol,source,source_text_line"
NOTICE_SOURCE = "https://www.niftyindices.com/Press_Release/ind_prs01012020.pdf"
MONTH_ABBR = [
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
PROVEN = "PROVEN_DECISION_TIME"
RETRO = "OFFICIAL_RETROSPECTIVE_ONLY"
THIRD_PARTY = "THIRD_PARTY_ONLY"
UNKNOWN = "UNKNOWN"
STATES = (PROVEN, RETRO, THIRD_PARTY, UNKNOWN)
DIRECT_REASON = "SAME_SESSION_OFFICIAL_CAPTURE_BY_CUTOFF"
CHAIN_REASON = "OFFICIAL_ANCHOR_RECONCILED_NOTICE_CHAIN"
AFTER_REASON = "OFFICIAL_SAME_SESSION_CAPTURE_AFTER_CUTOFF"
MONTHLY_REASON = "OFFICIAL_MONTHLY_REPORT_RETROSPECTIVE"
THIRD_REASON = "THIRD_PARTY_POINT_IN_TIME_WINDOW"
UNKNOWN_REASON = "NO_ADMISSIBLE_EVIDENCE"


def _checked_isin(base11: str) -> str:
    assert len(base11) == 11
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
    raise AssertionError("no ISIN check digit")


def _symbols(count: int = 500, start: int = 0) -> list[str]:
    return [f"S{start + index:04d}" for index in range(count)]


def _roster_csv_bytes(
    symbols: list[str],
    *,
    series: str = "EQ",
    header: str = "Company Name,Industry,Symbol,Series,ISIN Code",
) -> bytes:
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(header.split(","))
    for index, symbol in enumerate(symbols):
        writer.writerow(
            [
                f"Company {symbol}",
                "Industry",
                symbol,
                series,
                _checked_isin(f"INE{index:05d}A01"),
            ]
        )
    return stream.getvalue().encode()


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _write_bytes(path: Path, payload: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


def _write_sessions(path: Path, sessions: list[str], *, header: bool = False) -> Path:
    lines = (["session"] if header else []) + sessions
    return _write(path, "\n".join(lines) + "\n")


def _notice_row(**overrides: str) -> list[str]:
    row = {
        "index": "nifty500",
        "published": "2020-01-01",
        "effective": "2020-01-08",
        "state_change": "remove",
        "symbol": "S0499",
        "source": NOTICE_SOURCE,
        "source_text_line": "10",
    }
    row.update(overrides)
    return [
        row["index"],
        row["published"],
        row["effective"],
        row["state_change"],
        row["symbol"],
        row["source"],
        row["source_text_line"],
    ]


def _write_notices(
    path: Path, rows: list[list[str]], *, header: str = NOTICE_HEADER
) -> Path:
    lines = [header]
    for row in rows:
        stream = io.StringIO()
        csv.writer(stream, lineterminator="").writerow(row)
        lines.append(stream.getvalue())
    return _write(path, "\n".join(lines) + "\n")


def _write_notice_header_only(path: Path) -> Path:
    return _write(path, NOTICE_HEADER + "\n")


def _fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    root = tmp_path / "data"
    (root / "universe_snapshots").mkdir(parents=True)
    notices = _write_notice_header_only(tmp_path / "notices.csv")
    return root, notices, tmp_path / "sessions.csv"


def _args(
    root: Path,
    notices: Path,
    sessions: Path,
    output_json: Path,
    *,
    output_csv: Path | None = None,
    as_of: str | None = None,
) -> list[str]:
    args = [
        "--data-root",
        str(root),
        "--notice-ledger",
        str(notices),
        "--sessions",
        str(sessions),
        "--output-json",
        str(output_json),
    ]
    if output_csv is not None:
        args.extend(["--output-csv", str(output_csv)])
    if as_of is not None:
        args.extend(["--as-of", as_of])
    return args


def _run(args: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = ledger.main(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _read_output(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def _session_map(output_csv: Path) -> dict[tuple[str, str], dict[str, str]]:
    rows = _csv_rows(output_csv)
    return {(row["index"], row["session"]): row for row in rows}


def _tree(root: Path) -> dict[str, tuple[Any, ...]]:
    entries: dict[str, tuple[Any, ...]] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            entries[relative] = ("link", os.readlink(path))
        elif path.is_dir():
            entries[relative] = ("dir",)
        else:
            entries[relative] = (
                "file",
                hashlib.sha256(path.read_bytes()).hexdigest(),
                path.stat().st_mtime_ns,
            )
    return entries


def _pdf_bytes(layout: str, bbox: str) -> bytes:
    return b"FAKEPDF\n@@LAYOUT@@\n" + layout.encode() + b"\n@@BBOX@@\n" + bbox.encode()


def _install_fake_pdftotext(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_dir = tmp_path / "fakebin"
    bin_dir.mkdir(exist_ok=True)
    script = bin_dir / "pdftotext"
    script.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        "raw = sys.stdin.buffer.read().decode('utf-8', 'replace')\n"
        "rc = os.environ.get('FAKE_PDFTOTEXT_RC')\n"
        "if rc: sys.exit(int(rc))\n"
        "if '-bbox' in sys.argv:\n"
        "    part = raw.split('@@BBOX@@\\n', 1)[1] if '@@BBOX@@\\n' in raw else ''\n"
        "else:\n"
        "    part = raw.split('@@LAYOUT@@\\n', 1)[1]\n"
        "    part = part.split('\\n@@BBOX@@', 1)[0]\n"
        "sys.stdout.write(part)\n",
        encoding="utf-8",
    )
    script.chmod(0o755)  # noqa: S103 - executable test shim
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ.get('PATH', '')}")
    monkeypatch.delenv("FAKE_PDFTOTEXT_RC", raising=False)


def _report_date_text(day: date) -> str:
    months = [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ]
    return f"{months[day.month - 1]} {day.day}, {day.year}"


def _layout(
    report_day: date,
    symbols: list[str],
    weights: list[str] | None = None,
    *,
    wrapped: bool = False,
) -> str:
    weights = weights or ["0.20"] * len(symbols)
    lines = [
        "Constituents of NIFTY 500",
        f"      {_report_date_text(report_day)}",
        "",
        "Symbol   Security Name   Industry   Close Price   Index Mcap   Weightage",
        "",
    ]
    for index, (symbol, weight) in enumerate(zip(symbols, weights, strict=True)):
        if wrapped and index == len(symbols) - 1:
            lines.append(f"               Company {index} Wrapped        {weight}")
            lines.append(symbol)
            lines.append("")
        else:
            lines.append(
                f"{symbol}    Company {index}    Industry    "
                f"{100 + index:.2f}    {1000 + index}    {weight}"
            )
            lines.append("")
    return "\n".join(lines) + "\n"


def _bbox_xml(symbols: list[str], weights: list[str] | None = None) -> str:
    weights = weights or ["0.20"] * len(symbols)
    parts = [
        '<html xmlns="http://www.w3.org/1999/xhtml"><body><doc>',
        '<page width="595" height="842">',
        '<word xMin="10" yMin="10" xMax="40" yMax="20">Symbol</word>',
        '<word xMin="90" yMin="10" xMax="120" yMax="20">Weightage</word>',
    ]
    for symbol, weight in zip(symbols, weights, strict=True):
        escaped = symbol.replace("&", "&amp;")
        parts.append(f'<word xMin="5" yMin="30" xMax="35" yMax="40">{escaped}</word>')
        parts.append(f'<word xMin="95" yMin="30" xMax="120" yMax="40">{weight}</word>')
    parts.append("</page></doc></body></html>")
    return "".join(parts)


def _write_monthly_report(
    root: Path,
    month: str,
    *,
    report_day: date,
    symbols: list[str] | None = None,
    weights: list[str] | None = None,
    status: str = "full_dated_report",
    wrapped: bool = False,
    layout_override: str | None = None,
    bbox_override: str | None = None,
    bbox_symbols: list[str] | None = None,
    bbox_weights: list[str] | None = None,
    pdf_present: bool = True,
    claim_pdf: bool = False,
    pdf_bytes_override: bytes | None = None,
    pdf_digest_override: str | None = None,
    receipt_overrides: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    directory = root / "universe_snapshots" / "official-nifty500-monthly"
    directory.mkdir(parents=True, exist_ok=True)
    symbols = symbols or _symbols(500)
    weights = weights or ["0.20"] * len(symbols)
    layout = (
        layout_override
        if layout_override is not None
        else _layout(report_day, symbols, weights, wrapped=wrapped)
    )
    bbox = (
        bbox_override
        if bbox_override is not None
        else _bbox_xml(
            bbox_symbols if bbox_symbols is not None else symbols,
            bbox_weights if bbox_weights is not None else weights,
        )
    )
    pdf = (
        pdf_bytes_override
        if pdf_bytes_override is not None
        else _pdf_bytes(layout, bbox)
    )
    digest = hashlib.sha256(pdf).hexdigest()
    if pdf_present:
        _write_bytes(directory / f"{digest}.pdf", pdf)
    year, month_number = map(int, month.split("-"))
    source = (
        "https://www.niftyindices.com/"
        "Indices_-_Market_Capitalisation_and_Weightage/"
        f"indices_data{MONTH_ABBR[month_number - 1]}{year}.zip"
    )
    receipt: dict[str, Any] = {
        "source": source,
        "month": month,
        "retrieved_at": "2026-12-16T09:02:34+00:00",
        "http_status": 200,
        "http_evidence": {},
        "origin_last_modified_at": "2026-01-01T00:00:00+00:00",
        "status": status,
    }
    if status == "full_dated_report":
        receipt.update(
            archive_member=f"NIFTY_500_{MONTH_ABBR[month_number - 1]}{year}.pdf",
            zip_member_timestamp=[year, month_number, 1, 12, 0, 0],
            archive_sha256="a" * 64,
            pdf_sha256=pdf_digest_override or digest,
            report_as_of=report_day.isoformat(),
            symbols=sorted(symbols),
            weights_sum=float(sum(Decimal(weight) for weight in weights)),
        )
    elif status == "invalid_report":
        receipt["error"] = "previous strict parser rejected wrapped rows"
        if pdf_present or claim_pdf:
            receipt.update(
                archive_member=(f"NIFTY_500_{MONTH_ABBR[month_number - 1]}{year}.pdf"),
                zip_member_timestamp=[year, month_number, 1, 12, 0, 0],
                archive_sha256="a" * 64,
                pdf_sha256=pdf_digest_override or digest,
            )
    elif status == "archive_without_nifty500_report":
        receipt["members"] = ["NIFTY_50.pdf"]
    elif status == "http_404":
        receipt["http_status"] = 404
    elif status == "ambiguous_archive_member":
        receipt["error"] = "ambiguous archive member"
    if receipt_overrides:
        receipt.update(receipt_overrides)
    _write(
        directory / f"{month}.json",
        json.dumps(receipt, indent=2) + "\n",
    )
    return digest, receipt


def _write_archive_capture(
    root: Path,
    *,
    captured_at: datetime,
    symbols: list[str] | None = None,
    gzip_body: bool = False,
    raw_bytes_override: bytes | None = None,
    write_raw: bool = True,
    receipt_overrides: dict[str, Any] | None = None,
    filename_override: str | None = None,
    omit_raw_filename: bool = False,
    raw_body_digest_for_name: str | None = None,
) -> dict[str, Any]:
    directory = root / "universe_snapshots" / "official-nifty500-archive"
    directory.mkdir(parents=True, exist_ok=True)
    symbols = symbols or _symbols(500)
    csv_bytes = _roster_csv_bytes(symbols)
    raw = (
        raw_bytes_override
        if raw_bytes_override is not None
        else gzip.compress(csv_bytes)
        if gzip_body
        else csv_bytes
    )
    body_sha = hashlib.sha256(raw).hexdigest()
    cdx = base64.b32encode(hashlib.sha1(raw, usedforsecurity=False).digest()).decode()
    captured_utc = captured_at.astimezone(UTC)
    stamp = captured_utc.strftime("%Y%m%d%H%M%S")
    locator = ARCHIVE_ORIGINAL.split("://", 1)[1]
    raw_name = f"{body_sha}.raw"
    if write_raw:
        _write_bytes(directory / raw_name, raw)
    receipt: dict[str, Any] = {
        "original": ARCHIVE_ORIGINAL,
        "archived_url": f"https://web.archive.org/web/{stamp}id_/{locator}",
        "captured_at": captured_utc.isoformat(),
        "cdx_sha1_base32": cdx,
        "memento_datetime": format_datetime(captured_utc, usegmt=True),
        "body_sha256": body_sha,
        "official_constituents": len(symbols),
    }
    if not omit_raw_filename:
        receipt["raw_filename"] = raw_name
    if receipt_overrides:
        receipt.update(receipt_overrides)
    name_sha = raw_body_digest_for_name or body_sha
    filename = filename_override or f"{stamp}-{name_sha}.json"
    _write(directory / filename, json.dumps(receipt, indent=2) + "\n")
    return {
        "body_sha256": body_sha,
        "stamp": stamp,
        "path": directory / filename,
        "raw": raw,
        "receipt": receipt,
    }


def _write_same_session_capture(
    root: Path,
    *,
    retrieved_at: datetime,
    symbols: list[str] | None = None,
    session: date | None = None,
    record_overrides: dict[str, Any] | None = None,
    raw_csv_override: bytes | None = None,
    file_bytes_override: bytes | None = None,
    filename_override: str | None = None,
) -> dict[str, Any]:
    directory = root / "universe_snapshots" / "same-session-nifty500"
    directory.mkdir(parents=True, exist_ok=True)
    symbols = symbols or _symbols(500)
    csv_bytes = raw_csv_override or _roster_csv_bytes(symbols)
    session_day = session or retrieved_at.astimezone(IST).date()
    record: dict[str, Any] = {
        "schema": "same-session-nifty500-source@v1",
        "session": session_day.isoformat(),
        "retrieved_at": retrieved_at.astimezone(UTC).isoformat(),
        "nifty500_source_url": SAME_URL,
        "nifty500_source_csv_base64": base64.b64encode(csv_bytes).decode(),
        "nifty500_source_sha256": hashlib.sha256(csv_bytes).hexdigest(),
    }
    if record_overrides:
        record.update(record_overrides)
    record_bytes = (
        file_bytes_override
        or json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
    )
    digest = hashlib.sha256(record_bytes).hexdigest()
    filename = filename_override or f"{digest}.json"
    _write_bytes(directory / filename, record_bytes)
    return {
        "source_sha256": record.get("nifty500_source_sha256"),
        "path": directory / filename,
        "record": record,
    }


def _v2_roster_bytes(
    symbols: list[str],
    *,
    series: str = "EQ",
    title: str | None = None,
    leading_blanks: int = 0,
    trailing_blanks: int = 0,
    newline: str = "\n",
    bom: bool = False,
    header: str = "Company Name,Industry,Symbol,Series,ISIN Code",
) -> bytes:
    lines: list[str] = [""] * leading_blanks
    if title is not None:
        lines.append(title)
    lines.append(header)
    for index, symbol in enumerate(symbols):
        lines.append(
            ",".join(
                [
                    f"Company {symbol}",
                    "Industry",
                    symbol,
                    series,
                    _checked_isin(f"INE{index:05d}A01"),
                ]
            )
        )
    lines.extend([""] * trailing_blanks)
    payload = (newline.join(lines) + newline).encode("utf-8")
    return (b"\xef\xbb\xbf" + payload) if bom else payload


def _write_v2_capture(
    root: Path,
    *,
    index: str = "nifty500",
    captured_at: datetime,
    symbols: list[str] | None = None,
    gzip_body: bool = False,
    raw_bytes_override: bytes | None = None,
    roster_kwargs: dict[str, Any] | None = None,
    receipt_overrides: dict[str, Any] | None = None,
    omit_receipt_keys: set[str] | None = None,
    write_raw: bool = True,
    filename_override: str | None = None,
    tamper_raw_after: bytes | None = None,
) -> dict[str, Any]:
    if symbols is None:
        symbols = _symbols(500) if index == "nifty500" else _symbols(200, start=5000)
    directory = root / "universe_snapshots" / "official-membership-captures-v2" / index
    directory.mkdir(parents=True, exist_ok=True)
    csv_bytes = (
        raw_bytes_override
        if raw_bytes_override is not None
        else gzip.compress(_v2_roster_bytes(symbols, **(roster_kwargs or {})))
        if gzip_body
        else _v2_roster_bytes(symbols, **(roster_kwargs or {}))
    )
    raw = csv_bytes
    body_sha = hashlib.sha256(raw).hexdigest()
    cdx = base64.b32encode(hashlib.sha1(raw, usedforsecurity=False).digest()).decode()
    captured_utc = captured_at.astimezone(UTC)
    stamp = captured_utc.strftime("%Y%m%d%H%M%S")
    original = V2_ORIGINAL[index]
    locator = original.split("://", 1)[1]
    raw_name = f"{body_sha}.raw"
    raw_path = directory / raw_name
    if write_raw:
        _write_bytes(raw_path, raw)
    receipt: dict[str, Any] = {
        "schema": "official-membership-capture@v1",
        "index": index,
        "original": original,
        "archived_url": f"https://web.archive.org/web/{stamp}id_/{locator}",
        "captured_at": captured_utc.isoformat(),
        "cdx_sha1_base32": cdx,
        "memento_datetime": format_datetime(captured_utc, usegmt=True),
        "body_sha256": body_sha,
        "raw_filename": raw_name,
        "official_constituents": len(symbols),
    }
    if omit_receipt_keys:
        for key in omit_receipt_keys:
            receipt.pop(key, None)
    if receipt_overrides:
        receipt.update(receipt_overrides)
    filename = filename_override or f"{stamp}-{body_sha}.json"
    receipt_path = directory / filename
    _write(receipt_path, json.dumps(receipt, indent=2) + "\n")
    if tamper_raw_after is not None and write_raw:
        raw_path.write_bytes(raw + tamper_raw_after)
    return {
        "directory": directory,
        "body_sha256": body_sha,
        "cdx_sha1_base32": cdx,
        "stamp": stamp,
        "path": receipt_path,
        "raw_path": raw_path,
        "raw": raw,
        "receipt": receipt,
        "original": original,
    }


def _write_pit(
    root: Path,
    effective_from: str,
    effective_to: str,
    members: list[str],
    *,
    filename: str | None = None,
    overrides: dict[str, Any] | None = None,
) -> Path:
    directory = root / "universe_snapshots" / "point-in-time"
    directory.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "schema": "nifty-point-in-time-universe@v1",
        "effective_from": effective_from,
        "effective_to": effective_to,
        "members": members,
        "evidence_quality": "THIRD_PARTY_DERIVED",
        "source": "niftyhistory.in (third-party derived from NSE index notices)",
        "retrieved_at": "2026-12-09T13:25:31.441409Z",
        "source_url": "https://niftyhistory.in/download?index_type=Nifty%20200",
    }
    if overrides:
        payload.update(overrides)
    return _write(
        directory / (filename or f"{effective_from}.json"),
        json.dumps(payload),
    )


def test_valid_empty_evidence_run_is_deterministic_and_emits_csv(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    session_dates = ["2020-01-02", "2020-01-03", "2020-01-06"]
    _write_sessions(sessions, session_dates)
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    args = _args(root, notices, sessions, out_json, output_csv=out_csv)
    tree_before = _tree(root)
    code, out, err = _run(args, capsys)
    assert code == 0 and err == ""
    assert out.startswith("status=ok ")
    assert f"schema={SCHEMA}" in out
    assert "sessions=3" in out
    assert "rows=6" in out
    data = _read_output(out_json)
    assert data["schema"] == SCHEMA
    assert data["sessions"] == {
        "count": 3,
        "first": "2020-01-02",
        "last": "2020-01-06",
    }
    assert data["state_row_count"] == 6
    assert data["all_sessions_proven"] is False
    assert data["as_of"] is None
    for index in ("nifty200", "nifty500"):
        info = data["indexes"][index]
        assert info["session_count"] == 3
        assert info["state_counts"] == dict.fromkeys(STATES, 0) | {UNKNOWN: 3}
        assert info["by_year"]["2020"] == dict.fromkeys(STATES, 0) | {UNKNOWN: 3}
        assert info["all_sessions_proven"] is False
    assert data["expected_monthly_report_month_count"] == 0
    assert data["missing_monthly_report_month_count"] == 0
    assert data["missing_monthly_report_months"] == []
    assert data["monthly_reports"]["gap_counts"] == {}
    assert data["proven_segments"] == []
    assert data["official_capture_counts"]["unique_valid_captures"] == 0
    assert data["official_checkpoint_counts"]["consecutive_pairs"] == 0
    assert data["excluded_evidence"] == []
    assert data["excluded_evidence_counts"] == {}
    assert len(data["inputs"]["notice_ledger_sha256"]) == 64
    assert len(data["inputs"]["sessions_sha256"]) == 64
    assert len(data["inputs"]["evidence_manifest_sha256"]) == 64
    assert (
        data["inputs"]["notice_ledger_sha256"]
        == hashlib.sha256(notices.read_bytes()).hexdigest()
    )
    assert (
        data["inputs"]["sessions_sha256"]
        == hashlib.sha256(sessions.read_bytes()).hexdigest()
    )
    rows = _csv_rows(out_csv)
    assert len(rows) == 6
    assert list(rows[0]) == [
        "index",
        "session",
        "state",
        "reason",
        "evidence_digest",
        "segment_id",
    ]
    assert [(row["session"], row["index"]) for row in rows] == [
        ("2020-01-02", "nifty200"),
        ("2020-01-02", "nifty500"),
        ("2020-01-03", "nifty200"),
        ("2020-01-03", "nifty500"),
        ("2020-01-06", "nifty200"),
        ("2020-01-06", "nifty500"),
    ]
    assert all(
        row["state"] == UNKNOWN and row["reason"] == UNKNOWN_REASON for row in rows
    )
    json_bytes = out_json.read_bytes()
    csv_bytes = out_csv.read_bytes()
    assert json_bytes.endswith(b"\n") and b"\r\n" not in json_bytes
    assert csv_bytes.endswith(b"\n") and b"\r\n" not in csv_bytes
    assert list(data) == sorted(data)
    assert str(tmp_path) not in json_bytes.decode()
    assert str(tmp_path) not in csv_bytes.decode()
    # Repeat into separate paths produces identical bytes.
    out_json2 = tmp_path / "out" / "ledger2.json"
    out_csv2 = tmp_path / "out" / "ledger2.csv"
    code2, out2, err2 = _run(
        _args(root, notices, sessions, out_json2, output_csv=out_csv2),
        capsys,
    )
    assert code2 == 0 and err2 == ""
    assert out2 == out
    assert out_json2.read_bytes() == json_bytes
    assert out_csv2.read_bytes() == csv_bytes
    assert _tree(root) == tree_before


def test_sessions_accept_csv_header_and_plain_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_sessions(sessions, ["2020-01-02", "2020-01-03"], header=True)
    out_json = tmp_path / "out" / "ledger.json"
    code, _, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code == 0 and err == ""
    assert _read_output(out_json)["sessions"]["count"] == 2


@pytest.mark.parametrize(
    "content",
    [
        "",
        "\n",
        "2020-01-02\n2020-01-02\n",
        "2020-01-03\n2020-01-02\n",
        "2020-1-2\n",
        "2020-02-30\n",
        "2020-01-02\n\n2020-01-03\n",
        "session,session\n2020-01-02,x\n",
        "date\n2020-01-02\n",
    ],
)
def test_sessions_reject_malformed_or_unordered_input(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    content: str,
) -> None:
    data_dir = tmp_path / "case"
    root, notices, sessions = _fixture(data_dir)
    _write(sessions, content)
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0
    assert out == ""
    assert err.startswith("error: ")
    assert str(tmp_path) not in err
    assert not out_json.exists()


def test_sessions_as_of_boundary_and_rejection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_sessions(sessions, ["2020-01-02", "2020-01-03"])
    ok_json = tmp_path / "out" / "ok.json"
    code, _, err = _run(
        _args(root, notices, sessions, ok_json, as_of="2020-01-03"), capsys
    )
    assert code == 0 and err == ""
    bad_json = tmp_path / "out" / "bad.json"
    code, out, err = _run(
        _args(root, notices, sessions, bad_json, as_of="2020-01-02"), capsys
    )
    assert code != 0 and out == "" and err.startswith("error: ")
    assert not bad_json.exists()
    code, _, _ = _run(
        _args(root, notices, sessions, tmp_path / "out" / "bad2.json", as_of="x"),
        capsys,
    )
    assert code != 0


def test_notice_duplicates_collapse_and_cancellation_resolution(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_sessions(sessions, ["2020-01-10"])
    base = _notice_row(
        state_change="add",
        symbol="NEWONE",
        published="2020-01-01",
        effective="2020-01-08",
    )
    cancel = _notice_row(
        state_change="cancel_add",
        symbol="NEWONE",
        published="2020-01-02",
        effective="2020-01-08",
        source_text_line="",
    )
    _write_notices(notices, [base, base, cancel])
    out_json = tmp_path / "out" / "ledger.json"
    code, _, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert data["notice_ledger"]["raw_rows"] == 3
    assert data["notice_ledger"]["duplicate_rows_collapsed"] == 1
    assert data["notice_ledger"]["cancelled_actions"] == 1
    assert data["notice_ledger"]["active_actions"] == 0


def test_notice_latest_published_revision_wins(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_sessions(sessions, ["2020-01-10"])
    _write_notices(
        notices,
        [
            _notice_row(published="2020-01-02", state_change="add"),
            _notice_row(published="2020-01-03", state_change="cancel_add"),
        ],
    )
    out_json = tmp_path / "out" / "ledger.json"
    code, _, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert data["notice_ledger"]["active_actions"] == 0
    assert data["notice_ledger"]["cancelled_actions"] == 1


@pytest.mark.parametrize(
    "mutator",
    [
        lambda rows: ("header", "index,published,effective,state_change,symbol,source"),
        lambda rows: ("header", NOTICE_HEADER + ",extra"),
        lambda rows: (
            "header",
            "index,index,published,effective,state_change,symbol,source,source_text_line",
        ),
        lambda rows: ("rows", [_notice_row(index="nifty50")]),
        lambda rows: ("rows", [_notice_row(published="2020-1-1")]),
        lambda rows: (
            "rows",
            [_notice_row(published="2020-02-01", effective="2020-01-01")],
        ),
        lambda rows: ("rows", [_notice_row(effective="2020-01-01")]),
        lambda rows: ("rows", [_notice_row(symbol="lower")]),
        lambda rows: ("rows", [_notice_row(state_change="replace")]),
        lambda rows: (
            "rows",
            [_notice_row(source="http://www.niftyindices.com/Press_Release/x.pdf")],
        ),
        lambda rows: (
            "rows",
            [
                _notice_row(
                    source="https://example.com/Press_Release/ind_prs01012020.pdf"
                )
            ],
        ),
        lambda rows: (
            "rows",
            [_notice_row(source="https://www.niftyindices.com/Press_Release/x.txt")],
        ),
        lambda rows: ("rows", [_notice_row(source_text_line="abc")]),
        lambda rows: ("rows", [_notice_row() + ["extra"]]),
        lambda rows: ("rows", [_notice_row()[:-1]]),
        lambda rows: (
            "rows",
            [
                _notice_row(state_change="cancel_add", symbol="NOPE"),
            ],
        ),
        lambda rows: (
            "rows",
            [
                _notice_row(published="2020-01-02", state_change="add"),
                _notice_row(
                    published="2020-01-02",
                    state_change="cancel_add",
                    source="https://www.niftyindices.com/Press_Release/ind_prs02012020.pdf",
                ),
            ],
        ),
        lambda rows: (
            "rows",
            [
                _notice_row(published="2020-01-02", state_change="add"),
                _notice_row(published="2020-01-01", state_change="cancel_add"),
            ],
        ),
        lambda rows: (
            "rows",
            [
                _notice_row(published="2020-01-02", state_change="add", symbol="DUP"),
                _notice_row(
                    published="2020-01-02", state_change="remove", symbol="DUP"
                ),
            ],
        ),
        lambda rows: (
            "rows",
            [
                _notice_row(published="2020-01-02", state_change="add", symbol="DUP"),
                _notice_row(
                    published="2020-01-02", state_change="remove", symbol="DUP"
                ),
                _notice_row(
                    published="2020-01-03",
                    state_change="cancel_remove",
                    symbol="DUP",
                ),
            ],
        ),
    ],
)
def test_notice_ledger_rejects_invalid_or_conflicting_rows(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    mutator: Any,
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_sessions(sessions, ["2020-01-10"])
    kind, value = mutator([])
    if kind == "header":
        _write_notices(notices, [_notice_row()], header=value)
    else:
        _write_notices(notices, value)
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0
    assert out == ""
    assert err.startswith("error: ")
    assert "S0499" not in err and str(tmp_path) not in err
    assert not out_json.exists()


def test_notice_source_text_line_blank_is_valid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_sessions(sessions, ["2020-01-10"])
    _write_notices(notices, [_notice_row(source_text_line="")])
    out_json = tmp_path / "out" / "ledger.json"
    code, _, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code == 0 and err == ""


def test_monthly_report_valid_retrospective_and_missing_month_gap(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_fake_pdftotext(tmp_path, monkeypatch)
    root, notices, sessions = _fixture(tmp_path)
    report_day = date(2020, 1, 31)
    _write_monthly_report(root, "2020-01", report_day=report_day)
    _write_sessions(sessions, ["2020-01-30", "2020-01-31", "2020-02-03", "2020-02-29"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert data["monthly_reports"]["valid_reports_total"] == 1
    assert data["monthly_reports"]["valid_reports_in_baseline"] == 1
    assert data["expected_monthly_report_month_count"] == 2
    assert data["missing_monthly_report_month_count"] == 1
    assert data["missing_monthly_report_months"] == ["2020-02"]
    assert data["monthly_reports"]["gap_counts"] == {"missing_receipt": 1}
    rows = _session_map(out_csv)
    assert rows[("nifty500", "2020-01-31")]["state"] == RETRO
    assert rows[("nifty500", "2020-01-31")]["reason"] == MONTHLY_REASON
    assert rows[("nifty500", "2020-01-30")]["state"] == UNKNOWN
    assert rows[("nifty500", "2020-02-03")]["state"] == UNKNOWN
    assert rows[("nifty500", "2020-02-29")]["state"] == UNKNOWN
    assert rows[("nifty200", "2020-01-31")]["state"] == UNKNOWN
    digest = rows[("nifty500", "2020-01-31")]["evidence_digest"]
    assert len(digest) == 64
    assert (
        root / "universe_snapshots" / "official-nifty500-monthly" / f"{digest}.pdf"
    ).is_file()


def test_monthly_pre_baseline_report_is_not_admitted(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_fake_pdftotext(tmp_path, monkeypatch)
    root, notices, sessions = _fixture(tmp_path)
    _write_monthly_report(root, "2009-12", report_day=date(2009, 12, 31))
    _write_sessions(sessions, ["2011-06-22", "2011-06-23"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert data["monthly_reports"]["valid_reports_total"] == 1
    assert data["monthly_reports"]["valid_reports_in_baseline"] == 0
    assert data["monthly_reports"]["pre_baseline_valid_excluded"] == 1
    rows = _session_map(out_csv)
    assert rows[("nifty500", "2011-06-22")]["state"] == UNKNOWN
    assert rows[("nifty500", "2011-06-23")]["state"] == UNKNOWN


def test_monthly_absence_statuses_are_gaps_not_failures(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_fake_pdftotext(tmp_path, monkeypatch)
    root, notices, sessions = _fixture(tmp_path)
    _write_monthly_report(
        root,
        "2020-01",
        report_day=date(2020, 1, 31),
        status="archive_without_nifty500_report",
        pdf_present=False,
    )
    _write_monthly_report(
        root,
        "2020-02",
        report_day=date(2020, 2, 28),
        status="http_404",
        pdf_present=False,
    )
    _write_monthly_report(
        root,
        "2020-03",
        report_day=date(2020, 3, 31),
        status="invalid_report",
        pdf_present=False,
        receipt_overrides={"error": "File is not a zip file"},
    )
    _write_sessions(sessions, ["2020-01-31", "2020-02-28", "2020-03-31"])
    out_json = tmp_path / "out" / "ledger.json"
    code, _, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert data["missing_monthly_report_month_count"] == 3
    assert data["missing_monthly_report_months"] == [
        "2020-01",
        "2020-02",
        "2020-03",
    ]
    assert data["monthly_reports"]["gap_counts"] == {
        "archive_without_nifty500_report": 1,
        "http_404": 1,
        "invalid_report_without_pdf": 1,
    }
    assert data["indexes"]["nifty500"]["state_counts"][UNKNOWN] == 3


def test_wrapped_invalid_report_is_recovered_with_bbox_verification(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_fake_pdftotext(tmp_path, monkeypatch)
    root, notices, sessions = _fixture(tmp_path)
    report_day = date(2021, 3, 31)
    _write_monthly_report(
        root,
        "2021-03",
        report_day=report_day,
        wrapped=True,
        status="invalid_report",
    )
    _write_sessions(sessions, ["2021-03-31"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert data["monthly_reports"]["recovered_wrapped_reports"] == 1
    assert data["monthly_reports"]["valid_reports_in_baseline"] == 1
    assert data["missing_monthly_report_month_count"] == 0
    row = _session_map(out_csv)[("nifty500", "2021-03-31")]
    assert row["state"] == RETRO
    assert row["reason"] == MONTHLY_REASON


def test_wrapped_receipt_claimed_fields_are_not_trusted(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_fake_pdftotext(tmp_path, monkeypatch)
    root, notices, sessions = _fixture(tmp_path)
    _write_monthly_report(
        root,
        "2021-03",
        report_day=date(2021, 3, 31),
        wrapped=True,
        status="invalid_report",
        receipt_overrides={"report_as_of": "2021-03-30"},
    )
    _write_sessions(sessions, ["2021-03-31"])
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0 and out == "" and err.startswith("error: ")
    assert not out_json.exists()


@pytest.mark.parametrize(
    ("kwargs", "env_rc"),
    [
        ({"bbox_symbols": _symbols(499)}, None),
        ({"bbox_weights": ["0.10"] + ["0.20"] * 499}, None),
        ({"bbox_override": ""}, None),
        ({"bbox_override": "<broken"}, None),
        ({"layout_override": "no report header\n"}, None),
        ({"pdf_present": False, "claim_pdf": True}, None),
        ({"pdf_bytes_override": b"tampered"}, None),
        ({}, "1"),
    ],
)
def test_wrapped_invalid_report_requires_independent_verified_pdf(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    kwargs: dict[str, Any],
    env_rc: str | None,
) -> None:
    _install_fake_pdftotext(tmp_path, monkeypatch)
    if env_rc is not None:
        monkeypatch.setenv("FAKE_PDFTOTEXT_RC", env_rc)
    root, notices, sessions = _fixture(tmp_path)
    if "layout_override" not in kwargs:
        kwargs = dict(kwargs)
        kwargs.setdefault("wrapped", True)
        kwargs.setdefault("status", "invalid_report")
        kwargs.setdefault("report_day", date(2021, 3, 31))
        if "bbox_symbols" in kwargs:
            kwargs["bbox_symbols"] = _symbols(499)
            if "bbox_weights" not in kwargs:
                kwargs["bbox_weights"] = ["0.20"] * 499
    _write_monthly_report(
        root,
        "2021-03",
        report_day=kwargs.pop("report_day", date(2021, 3, 31)),
        wrapped=kwargs.pop("wrapped", True),
        status=kwargs.pop("status", "invalid_report"),
        **kwargs,
    )
    _write_sessions(sessions, ["2021-03-31"])
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0
    assert out == ""
    assert err.startswith("error: ")
    assert not out_json.exists()


@pytest.mark.parametrize(
    "case",
    [
        "pdf_digest_mismatch",
        "month_mismatch",
        "bad_source",
        "report_date_month_mismatch",
        "symbol_count_494",
        "symbol_count_511",
        "duplicate_symbols",
        "weight_low",
        "weight_high",
        "receipt_symbols_tampered",
        "receipt_report_date_tampered",
        "receipt_weights_tampered",
        "unknown_status",
        "missing_receipt_pdf",
        "unknown_receipt_field",
        "inconsistent_http_status",
    ],
)
def test_monthly_receipt_and_pdf_validation_failures(  # noqa: C901
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    _install_fake_pdftotext(tmp_path, monkeypatch)
    root, notices, sessions = _fixture(tmp_path)
    report_day = date(2020, 1, 31)
    symbols = _symbols(500)
    weights = ["0.20"] * 500
    status = "full_dated_report"
    kwargs: dict[str, Any] = {
        "report_day": report_day,
        "symbols": symbols,
        "weights": weights,
    }
    if case == "pdf_digest_mismatch":
        kwargs["pdf_digest_override"] = "b" * 64
    elif case == "month_mismatch":
        _write_monthly_report(root, "2020-01", **kwargs)
        receipt_path = (
            root / "universe_snapshots" / "official-nifty500-monthly" / "2020-01.json"
        )
        receipt = json.loads(receipt_path.read_text())
        receipt["month"] = "2020-02"
        receipt_path.write_text(json.dumps(receipt))
    elif case == "bad_source":
        kwargs["receipt_overrides"] = {
            "source": "https://example.com/indices_dataJan2020.zip"
        }
    elif case == "report_date_month_mismatch":
        kwargs["layout_override"] = _layout(date(2020, 2, 29), symbols, weights)
        kwargs["bbox_override"] = _bbox_xml(symbols, weights)
    elif case == "symbol_count_494":
        symbols = _symbols(494)
        kwargs["symbols"] = symbols
        kwargs["weights"] = ["0.20"] * 494
    elif case == "symbol_count_511":
        symbols = _symbols(511)
        kwargs["symbols"] = symbols
        kwargs["weights"] = ["0.20"] * 511
    elif case == "duplicate_symbols":
        symbols = _symbols(499) + ["S0000"]
        kwargs["symbols"] = symbols
        kwargs["weights"] = ["0.20"] * 500
    elif case == "weight_low":
        kwargs["weights"] = ["0.10"] * 500
    elif case == "weight_high":
        kwargs["weights"] = ["1.00"] * 500
    elif case == "receipt_symbols_tampered":
        kwargs["receipt_overrides"] = {
            "symbols": sorted(_symbols(500))[::-1][:-1] + ["ZZZZ"]
        }
    elif case == "receipt_report_date_tampered":
        kwargs["receipt_overrides"] = {"report_as_of": "2020-01-30"}
    elif case == "receipt_weights_tampered":
        kwargs["receipt_overrides"] = {"weights_sum": 90.0}
    elif case == "unknown_status":
        status = "unexpected_status"
        kwargs["status"] = status
    elif case == "missing_receipt_pdf":
        kwargs["pdf_present"] = False
    elif case == "unknown_receipt_field":
        kwargs["receipt_overrides"] = {"unexpected": 1}
    elif case == "inconsistent_http_status":
        kwargs["receipt_overrides"] = {"http_status": 404}
    if case != "month_mismatch":
        kwargs.setdefault("status", status)
        _write_monthly_report(root, "2020-01", **kwargs)
    _write_sessions(sessions, ["2020-01-31"])
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0
    assert out == ""
    assert err.startswith("error: ")
    assert str(tmp_path) not in err
    assert not out_json.exists()


def test_missing_pdftotext_fails_closed(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_bin = tmp_path / "emptybin"
    empty_bin.mkdir()
    monkeypatch.setenv("PATH", str(empty_bin))
    root, notices, sessions = _fixture(tmp_path)
    _write_monthly_report(root, "2020-01", report_day=date(2020, 1, 31))
    _write_sessions(sessions, ["2020-01-31"])
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0 and out == "" and err.startswith("error: ")
    assert not out_json.exists()


@pytest.mark.parametrize(
    ("captured_at", "expected_state", "expected_reason"),
    [
        (
            datetime(2024, 1, 15, 4, 29, 59, tzinfo=UTC),
            PROVEN,
            DIRECT_REASON,
        ),
        (
            datetime(2024, 1, 15, 10, 0, 0, tzinfo=UTC),
            PROVEN,
            DIRECT_REASON,
        ),
        (
            datetime(2024, 1, 15, 10, 0, 1, tzinfo=UTC),
            RETRO,
            AFTER_REASON,
        ),
    ],
)
def test_archive_capture_1530_ist_boundary(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    captured_at: datetime,
    expected_state: str,
    expected_reason: str,
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_archive_capture(root, captured_at=captured_at)
    _write_sessions(sessions, ["2024-01-15"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    row = _session_map(out_csv)[("nifty500", "2024-01-15")]
    assert row["state"] == expected_state
    assert row["reason"] == expected_reason


def test_capture_timestamp_converts_to_ist_local_date(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    # 23:00 UTC on 7 Feb is 04:30 IST on 8 Feb: pre-open on scored 8 Feb,
    # so it is validated but excluded from proof for both sessions.
    capture = _write_archive_capture(
        root,
        captured_at=datetime(2024, 2, 7, 23, 0, tzinfo=UTC),
    )
    _write_sessions(sessions, ["2024-02-07", "2024-02-08"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert data["official_capture_counts"]["pre_open_session_captures_excluded"] == 1
    assert data["excluded_capture_evidence"] == [
        {
            "index": "nifty500",
            "path": capture["path"].relative_to(root).as_posix(),
            "content_digest": capture["body_sha256"],
            "captured_at_utc": "2024-02-07T23:00:00+00:00",
            "reason": "PRE_OPEN_SESSION_CAPTURE_AMBIGUOUS",
        }
    ]
    rows = _session_map(out_csv)
    assert rows[("nifty500", "2024-02-08")]["state"] == UNKNOWN
    assert rows[("nifty500", "2024-02-07")]["state"] == UNKNOWN


def test_gzip_archive_capture_is_bounded_and_accepted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_archive_capture(
        root,
        captured_at=datetime(2024, 1, 15, 5, 0, tzinfo=UTC),
        gzip_body=True,
    )
    _write_sessions(sessions, ["2024-01-15"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    assert _session_map(out_csv)[("nifty500", "2024-01-15")]["state"] == PROVEN


def test_archive_capture_accepts_full_original_archive_url_variant(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    captured = datetime(2024, 1, 15, 5, 0, tzinfo=UTC)
    stamp = captured.strftime("%Y%m%d%H%M%S")
    _write_archive_capture(
        root,
        captured_at=captured,
        receipt_overrides={
            "archived_url": (
                f"https://web.archive.org/web/{stamp}id_/{ARCHIVE_ORIGINAL}"
            )
        },
    )
    _write_sessions(sessions, ["2024-01-15"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    assert _session_map(out_csv)[("nifty500", "2024-01-15")]["state"] == PROVEN


@pytest.mark.parametrize(
    "case",
    [
        "body_digest",
        "cdx_digest",
        "memento",
        "naive_timestamp",
        "bad_original",
        "bad_filename",
        "bad_archived_url",
        "raw_filename_traversal",
        "constituent_count",
        "missing_raw",
        "bad_gzip",
        "bad_csv_header",
        "invalid_isin",
        "invalid_series",
        "duplicate_symbol",
        "invalid_symbol",
        "roster_494",
        "roster_511",
    ],
)
def test_archived_capture_validation_failures(  # noqa: C901
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    case: str,
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    captured_at = datetime(2024, 1, 15, 5, 0, tzinfo=UTC)
    kwargs: dict[str, Any] = {"captured_at": captured_at}
    if case == "body_digest":
        kwargs["receipt_overrides"] = {"body_sha256": "b" * 64}
        kwargs["filename_override"] = f"20240115050000-{'b' * 64}.json"
    elif case == "cdx_digest":
        kwargs["receipt_overrides"] = {"cdx_sha1_base32": "A" * 32}
    elif case == "memento":
        kwargs["receipt_overrides"] = {
            "memento_datetime": "Mon, 15 Jan 2024 05:00:01 GMT"
        }
    elif case == "naive_timestamp":
        kwargs["receipt_overrides"] = {"captured_at": "2024-01-15T05:00:00"}
    elif case == "bad_original":
        kwargs["receipt_overrides"] = {
            "original": "https://example.com/content/indices/ind_nifty500list.csv"
        }
    elif case == "bad_filename":
        kwargs["filename_override"] = "20240115050001-deadbeef.json"
    elif case == "bad_archived_url":
        kwargs["receipt_overrides"] = {
            "archived_url": "https://web.archive.org/web/20240115050000id_/evil.csv"
        }
    elif case == "raw_filename_traversal":
        kwargs["receipt_overrides"] = {"raw_filename": "../outside.raw"}
    elif case == "constituent_count":
        kwargs["receipt_overrides"] = {"official_constituents": 499}
    elif case == "missing_raw":
        kwargs["write_raw"] = False
    elif case == "bad_gzip":
        kwargs["raw_bytes_override"] = b"\x1f\x8bnot-a-gzip-stream"
    elif case == "bad_csv_header":
        bad_csv = _roster_csv_bytes(_symbols(500)).replace(
            b"Company Name,Industry,Symbol,Series,ISIN Code",
            b"Company,Industry,Symbol,Series,ISIN",
        )
        kwargs["raw_bytes_override"] = bad_csv
    elif case == "invalid_isin":
        bad_csv = _roster_csv_bytes(_symbols(500)).replace(
            b"INE00000A01", b"12E00000A01", 1
        )
        kwargs["raw_bytes_override"] = bad_csv
    elif case == "invalid_series":
        kwargs["raw_bytes_override"] = _roster_csv_bytes(_symbols(500), series="XX")
    elif case == "duplicate_symbol":
        symbols = _symbols(499) + ["S0000"]
        kwargs["symbols"] = symbols
    elif case == "invalid_symbol":
        symbols = _symbols(499) + ["bad-symbol"]
        kwargs["symbols"] = symbols
    elif case == "roster_494":
        kwargs["symbols"] = _symbols(494)
    elif case == "roster_511":
        kwargs["symbols"] = _symbols(511)
    _write_archive_capture(root, **kwargs)
    _write_sessions(sessions, ["2024-01-15"])
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0
    assert out == ""
    assert err.startswith("error: ")
    assert str(tmp_path) not in err
    assert not out_json.exists()


@pytest.mark.parametrize(
    ("retrieved_at", "expected_state", "expected_reason"),
    [
        (
            datetime(2024, 1, 15, 9, 59, 59, tzinfo=UTC),
            PROVEN,
            DIRECT_REASON,
        ),
        (
            datetime(2024, 1, 15, 10, 0, 0, tzinfo=UTC),
            PROVEN,
            DIRECT_REASON,
        ),
        (
            datetime(2024, 1, 15, 10, 0, 1, tzinfo=UTC),
            RETRO,
            AFTER_REASON,
        ),
    ],
)
def test_same_session_capture_boundary(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    retrieved_at: datetime,
    expected_state: str,
    expected_reason: str,
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_same_session_capture(root, retrieved_at=retrieved_at)
    _write_sessions(sessions, ["2024-01-15"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    row = _session_map(out_csv)[("nifty500", "2024-01-15")]
    assert row["state"] == expected_state
    assert row["reason"] == expected_reason


def test_same_session_capture_after_cutoff_is_retrospective(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_same_session_capture(
        root,
        retrieved_at=datetime(2024, 1, 15, 11, 15, tzinfo=UTC),
    )
    _write_sessions(sessions, ["2024-01-15"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert data["official_capture_counts"]["same_session_after_cutoff_captures"] == 1
    row = _session_map(out_csv)[("nifty500", "2024-01-15")]
    assert row["state"] == RETRO
    assert row["reason"] == AFTER_REASON


@pytest.mark.parametrize(
    "case",
    [
        "file_digest",
        "base64",
        "source_sha",
        "schema",
        "source_url",
        "session_mismatch",
        "naive_timestamp",
        "bad_isin",
        "bad_series",
        "duplicate_symbol",
        "roster_199",
        "roster_511",
        "extra_field",
        "bad_filename",
    ],
)
def test_same_session_capture_validation_failures(  # noqa: C901
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    case: str,
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    retrieved_at = datetime(2024, 1, 15, 2, 0, tzinfo=UTC)
    kwargs: dict[str, Any] = {"retrieved_at": retrieved_at}
    if case == "file_digest":
        kwargs["filename_override"] = "f" * 64 + ".json"
    elif case == "base64":
        kwargs["record_overrides"] = {"nifty500_source_csv_base64": "!!!not-base64"}
    elif case == "source_sha":
        kwargs["record_overrides"] = {"nifty500_source_sha256": "b" * 64}
    elif case == "schema":
        kwargs["record_overrides"] = {"schema": "wrong@v1"}
    elif case == "source_url":
        kwargs["record_overrides"] = {
            "nifty500_source_url": "https://example.com/ind_nifty500list.csv"
        }
    elif case == "session_mismatch":
        kwargs["session"] = date(2024, 1, 16)
    elif case == "naive_timestamp":
        kwargs["record_overrides"] = {"retrieved_at": "2024-01-15T02:00:00"}
    elif case == "bad_isin":
        bad = _roster_csv_bytes(_symbols(500)).replace(
            b"INE00000A01", b"12E00000A01", 1
        )
        kwargs["record_overrides"] = {
            "nifty500_source_csv_base64": base64.b64encode(bad).decode(),
            "nifty500_source_sha256": hashlib.sha256(bad).hexdigest(),
        }
    elif case == "bad_series":
        bad = _roster_csv_bytes(_symbols(500), series="XX")
        kwargs["record_overrides"] = {
            "nifty500_source_csv_base64": base64.b64encode(bad).decode(),
            "nifty500_source_sha256": hashlib.sha256(bad).hexdigest(),
        }
    elif case == "duplicate_symbol":
        bad = _roster_csv_bytes(_symbols(499) + ["S0000"])
        kwargs["record_overrides"] = {
            "nifty500_source_csv_base64": base64.b64encode(bad).decode(),
            "nifty500_source_sha256": hashlib.sha256(bad).hexdigest(),
        }
    elif case == "roster_199":
        bad = _roster_csv_bytes(_symbols(199))
        kwargs["record_overrides"] = {
            "nifty500_source_csv_base64": base64.b64encode(bad).decode(),
            "nifty500_source_sha256": hashlib.sha256(bad).hexdigest(),
        }
    elif case == "roster_511":
        bad = _roster_csv_bytes(_symbols(511))
        kwargs["record_overrides"] = {
            "nifty500_source_csv_base64": base64.b64encode(bad).decode(),
            "nifty500_source_sha256": hashlib.sha256(bad).hexdigest(),
        }
    elif case == "extra_field":
        kwargs["record_overrides"] = {"unexpected": "field"}
    elif case == "bad_filename":
        kwargs["filename_override"] = "not-a-digest.json"
    _write_same_session_capture(root, **kwargs)
    _write_sessions(sessions, ["2024-01-15"])
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0
    assert out == ""
    assert err.startswith("error: ")
    assert str(tmp_path) not in err
    assert not out_json.exists()


def test_identical_duplicate_capture_receipts_collapse(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    when = datetime(2024, 1, 15, 5, 0, tzinfo=UTC)
    symbols = _symbols(500)
    archive = _write_archive_capture(
        root, captured_at=when, symbols=symbols, gzip_body=False
    )
    _write_same_session_capture(
        root,
        retrieved_at=when,
        symbols=symbols,
        session=date(2024, 1, 15),
    )
    _write_sessions(sessions, ["2024-01-15"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    counts = data["official_capture_counts"]
    assert counts["archived_receipts_validated"] == 1
    assert counts["same_session_receipts_validated"] == 1
    assert counts["duplicate_receipts_collapsed"] == 1
    assert counts["unique_valid_captures"] == 1
    row = _session_map(out_csv)[("nifty500", "2024-01-15")]
    assert row["state"] == PROVEN
    assert row["reason"] == DIRECT_REASON
    assert row["evidence_digest"] == archive["body_sha256"]


def test_conflicting_capture_at_same_timestamp_fails_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    when = datetime(2024, 1, 15, 5, 0, tzinfo=UTC)
    _write_archive_capture(root, captured_at=when, symbols=_symbols(500))
    _write_same_session_capture(
        root,
        retrieved_at=when,
        symbols=_symbols(499) + ["OTHER"],
        session=date(2024, 1, 15),
    )
    _write_sessions(sessions, ["2024-01-15"])
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0 and out == "" and err.startswith("error: ")
    assert not out_json.exists()


def _chain_setup(
    tmp_path: Path,
    *,
    anchor_at: datetime = datetime(2020, 1, 5, 4, 30, tzinfo=UTC),
    checkpoint_at: datetime = datetime(2020, 1, 10, 10, 30, tzinfo=UTC),
    anchor_symbols: list[str] | None = None,
    checkpoint_symbols: list[str] | None = None,
    notices_rows: list[list[str]] | None = None,
    sessions: list[str] | None = None,
) -> tuple[Path, Path, Path, dict[str, Any], dict[str, Any]]:
    root, notice_path, session_path = _fixture(tmp_path)
    anchor_symbols = anchor_symbols or _symbols(500)
    checkpoint_symbols = (
        checkpoint_symbols
        if checkpoint_symbols is not None
        else _symbols(499) + ["NEW500"]
    )
    anchor = _write_archive_capture(root, captured_at=anchor_at, symbols=anchor_symbols)
    checkpoint = _write_archive_capture(
        root, captured_at=checkpoint_at, symbols=checkpoint_symbols
    )
    if notices_rows is None:
        notices_rows = [
            _notice_row(state_change="remove", symbol="S0499", effective="2020-01-08"),
            _notice_row(state_change="add", symbol="NEW500", effective="2020-01-08"),
        ]
    _write_notices(notice_path, notices_rows)
    _write_sessions(
        session_path,
        sessions
        or [
            "2020-01-03",
            "2020-01-06",
            "2020-01-07",
            "2020-01-08",
            "2020-01-09",
            "2020-01-10",
        ],
    )
    return root, notice_path, session_path, anchor, checkpoint


def test_anchored_chain_exact_reconciliation_proves_interval(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions, anchor, checkpoint = _chain_setup(tmp_path)
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    rows = _session_map(out_csv)
    assert rows[("nifty500", "2020-01-03")]["state"] == UNKNOWN
    for day in ("2020-01-06", "2020-01-07", "2020-01-08", "2020-01-09"):
        row = rows[("nifty500", day)]
        assert row["state"] == PROVEN
        assert row["reason"] == CHAIN_REASON
        assert len(row["segment_id"]) > 0
    assert rows[("nifty500", "2020-01-10")]["state"] == RETRO
    assert rows[("nifty500", "2020-01-10")]["reason"] == AFTER_REASON
    assert rows[("nifty200", "2020-01-06")]["state"] == UNKNOWN
    assert data["official_checkpoint_counts"]["reconciled_pairs"] == 1
    assert data["official_checkpoint_counts"]["chain_proven_sessions"] == 4
    assert data["official_capture_counts"]["direct_same_session_cutoff_captures"] == 0
    segments = data["proven_segments"]
    assert len(segments) == 1
    segment = segments[0]
    assert segment["index"] == "nifty500"
    assert segment["start"] == "2020-01-06"
    assert segment["end"] == "2020-01-09"
    assert segment["session_count"] == 4
    assert segment["reason"] == CHAIN_REASON
    assert segment["anchor_digest"] == anchor["body_sha256"]
    assert segment["checkpoint_digest"] == checkpoint["body_sha256"]
    assert segment["anchor_path"].startswith("universe_snapshots/")
    assert segment["checkpoint_path"].startswith("universe_snapshots/")
    assert rows[("nifty500", "2020-01-06")]["segment_id"] == segment["segment_id"]
    assert rows[("nifty500", "2020-01-06")]["evidence_digest"] == anchor["body_sha256"]


def test_anchored_chain_checkpoint_mismatch_proves_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions, _, _ = _chain_setup(
        tmp_path,
        notices_rows=[
            _notice_row(state_change="remove", symbol="S0499", effective="2020-01-08")
        ],
    )
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    rows = _session_map(out_csv)
    for day in ("2020-01-06", "2020-01-07", "2020-01-08", "2020-01-09"):
        assert rows[("nifty500", day)]["state"] == UNKNOWN
    assert data["official_checkpoint_counts"]["reconciled_pairs"] == 0
    assert data["official_checkpoint_counts"]["failed_pairs"] == 1
    assert data["official_checkpoint_counts"]["pair_outcomes"] == {
        "CHECKPOINT_SET_MISMATCH": 1
    }
    assert rows[("nifty500", "2020-01-10")]["state"] == RETRO


def test_anchored_chain_rejects_add_existing_and_remove_absent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for case, outcome in (
        ("add_existing", "ADD_EXISTING_MEMBER"),
        ("remove_absent", "REMOVE_ABSENT_MEMBER"),
    ):
        case_dir = tmp_path / case
        if case == "add_existing":
            row = _notice_row(
                state_change="add", symbol="S0000", effective="2020-01-08"
            )
        else:
            row = _notice_row(
                state_change="remove", symbol="ABSENT", effective="2020-01-08"
            )
        root, notices, sessions, _, _ = _chain_setup(
            case_dir,
            anchor_symbols=_symbols(500),
            checkpoint_symbols=_symbols(500),
            notices_rows=[row],
        )
        out_json = case_dir / "out" / "ledger.json"
        out_csv = case_dir / "out" / "ledger.csv"
        code, _, err = _run(
            _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
        )
        assert code == 0 and err == ""
        data = _read_output(out_json)
        assert data["official_checkpoint_counts"]["pair_outcomes"] == {outcome: 1}
        rows = _session_map(out_csv)
        assert rows[("nifty500", "2020-01-08")]["state"] == UNKNOWN


def test_anchored_chain_handles_cancellations_and_effective_bounds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Cancelled base actions leave B equal to A.
    cancel_rows = [
        _notice_row(
            state_change="remove",
            symbol="S0499",
            effective="2020-01-08",
        ),
        _notice_row(
            state_change="cancel_remove",
            symbol="S0499",
            effective="2020-01-08",
            published="2020-01-02",
        ),
        _notice_row(
            state_change="add",
            symbol="NEW500",
            effective="2020-01-08",
        ),
        _notice_row(
            state_change="cancel_add",
            symbol="NEW500",
            effective="2020-01-08",
            published="2020-01-02",
        ),
    ]
    root, notices, sessions, _, _ = _chain_setup(
        tmp_path / "cancel",
        anchor_symbols=_symbols(500),
        checkpoint_symbols=_symbols(500),
        notices_rows=cancel_rows,
    )
    out_json = tmp_path / "cancel" / "out" / "ledger.json"
    out_csv = tmp_path / "cancel" / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    rows = _session_map(out_csv)
    assert rows[("nifty500", "2020-01-06")]["state"] == PROVEN

    # Effective on A.local_date is not applied; effective on B.local_date is.
    equal_a_root, equal_a_notices, equal_a_sessions, _, _ = _chain_setup(
        tmp_path / "equal_a",
        anchor_symbols=_symbols(499),
        checkpoint_symbols=_symbols(499),
        notices_rows=[
            _notice_row(
                state_change="remove",
                symbol="S0499",
                effective="2020-01-05",
            )
        ],
    )
    out_json2 = tmp_path / "equal_a" / "out" / "ledger.json"
    code, _, err = _run(
        _args(equal_a_root, equal_a_notices, equal_a_sessions, out_json2),
        capsys,
    )
    assert code == 0 and err == ""
    assert (
        _read_output(out_json2)["official_checkpoint_counts"]["reconciled_pairs"] == 1
    )

    equal_b_root, equal_b_notices, equal_b_sessions, _, _ = _chain_setup(
        tmp_path / "equal_b",
        anchor_symbols=_symbols(500),
        checkpoint_symbols=_symbols(499) + ["NEW500"],
        notices_rows=[
            _notice_row(
                state_change="remove",
                symbol="S0499",
                effective="2020-01-10",
            ),
            _notice_row(
                state_change="add",
                symbol="NEW500",
                effective="2020-01-10",
            ),
        ],
    )
    out_json3 = tmp_path / "equal_b" / "out" / "ledger.json"
    code, _, err = _run(
        _args(equal_b_root, equal_b_notices, equal_b_sessions, out_json3),
        capsys,
    )
    assert code == 0 and err == ""
    assert (
        _read_output(out_json3)["official_checkpoint_counts"]["reconciled_pairs"] == 1
    )


def test_chain_anchor_after_cutoff_and_direct_anchor_precedence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Anchor captured after close on 6 Jan is visible from 7 Jan onward.
    late_anchor = datetime(2020, 1, 6, 10, 30, tzinfo=UTC)
    root, notices, sessions, _, _ = _chain_setup(
        tmp_path / "late",
        anchor_at=late_anchor,
        checkpoint_at=datetime(2020, 1, 10, 10, 30, tzinfo=UTC),
        anchor_symbols=_symbols(500),
        checkpoint_symbols=_symbols(499) + ["NEW500"],
        sessions=[
            "2020-01-06",
            "2020-01-07",
            "2020-01-08",
            "2020-01-09",
            "2020-01-10",
        ],
    )
    out_json = tmp_path / "late" / "out" / "ledger.json"
    out_csv = tmp_path / "late" / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    rows = _session_map(out_csv)
    assert rows[("nifty500", "2020-01-06")]["state"] == RETRO
    assert rows[("nifty500", "2020-01-06")]["reason"] == AFTER_REASON
    for day in ("2020-01-07", "2020-01-08", "2020-01-09"):
        assert rows[("nifty500", day)]["reason"] == CHAIN_REASON
    assert data["proven_segments"][0]["start"] == "2020-01-07"

    # Anchor captured before cutoff proves 6 Jan directly; chain starts after it.
    early_anchor = datetime(2020, 1, 6, 3, 45, tzinfo=UTC)
    root2, notices2, sessions2, _, _ = _chain_setup(
        tmp_path / "early",
        anchor_at=early_anchor,
        checkpoint_at=datetime(2020, 1, 10, 10, 30, tzinfo=UTC),
        anchor_symbols=_symbols(500),
        checkpoint_symbols=_symbols(499) + ["NEW500"],
        sessions=[
            "2020-01-06",
            "2020-01-07",
            "2020-01-08",
            "2020-01-09",
            "2020-01-10",
        ],
    )
    out_json2 = tmp_path / "early" / "out" / "ledger.json"
    out_csv2 = tmp_path / "early" / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root2, notices2, sessions2, out_json2, output_csv=out_csv2),
        capsys,
    )
    assert code == 0 and err == ""
    data2 = _read_output(out_json2)
    rows2 = _session_map(out_csv2)
    assert rows2[("nifty500", "2020-01-06")]["reason"] == DIRECT_REASON
    for day in ("2020-01-07", "2020-01-08", "2020-01-09"):
        assert rows2[("nifty500", day)]["reason"] == CHAIN_REASON
    chain_segments = [
        segment
        for segment in data2["proven_segments"]
        if segment["reason"] == CHAIN_REASON
    ]
    assert len(chain_segments) == 1
    assert chain_segments[0]["start"] == "2020-01-07"
    assert chain_segments[0]["end"] == "2020-01-09"
    assert data2["official_checkpoint_counts"]["direct_proven_sessions"] == 1
    assert data2["official_checkpoint_counts"]["chain_proven_sessions"] == 3


def test_chain_does_not_extend_unmatched_or_unbracketed_intervals(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Single capture provides no later checkpoint; it never extends.
    single_root, single_notices, single_sessions = _fixture(tmp_path / "single2")
    _write_archive_capture(
        single_root,
        captured_at=datetime(2020, 1, 5, 4, 30, tzinfo=UTC),
        symbols=_symbols(500),
    )
    _write_sessions(
        single_sessions,
        ["2020-01-06", "2020-01-07", "2020-01-08", "2020-01-09"],
    )
    out_json = tmp_path / "single2" / "out" / "ledger.json"
    out_csv = tmp_path / "single2" / "out" / "ledger.csv"
    code, _, err = _run(
        _args(
            single_root,
            single_notices,
            single_sessions,
            out_json,
            output_csv=out_csv,
        ),
        capsys,
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert data["official_checkpoint_counts"]["consecutive_pairs"] == 0
    assert all(row["state"] == UNKNOWN for row in _session_map(out_csv).values())

    # A-B mismatch is not rescued by a later C; A is never paired with C.
    root3, notices3, sessions3 = _fixture(tmp_path / "triple")
    a = _write_archive_capture(
        root3,
        captured_at=datetime(2020, 1, 5, 4, 30, tzinfo=UTC),
        symbols=_symbols(500),
    )
    _write_archive_capture(
        root3,
        captured_at=datetime(2020, 1, 10, 10, 30, tzinfo=UTC),
        symbols=_symbols(499) + ["NEW500"],
    )
    _write_archive_capture(
        root3,
        captured_at=datetime(2020, 1, 15, 10, 30, tzinfo=UTC),
        symbols=_symbols(499) + ["NEW500"],
    )
    _write_notices(notices3, [])
    _write_sessions(
        sessions3,
        [
            "2020-01-06",
            "2020-01-07",
            "2020-01-08",
            "2020-01-09",
            "2020-01-10",
            "2020-01-13",
            "2020-01-14",
        ],
    )
    out_json3 = tmp_path / "triple" / "out" / "ledger.json"
    out_csv3 = tmp_path / "triple" / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root3, notices3, sessions3, out_json3, output_csv=out_csv3),
        capsys,
    )
    assert code == 0 and err == ""
    data3 = _read_output(out_json3)
    rows3 = _session_map(out_csv3)
    for day in ("2020-01-06", "2020-01-07", "2020-01-08", "2020-01-09"):
        assert rows3[("nifty500", day)]["state"] == UNKNOWN
    assert rows3[("nifty500", "2020-01-10")]["state"] == RETRO
    assert data3["official_checkpoint_counts"]["failed_pairs"] == 1
    assert data3["official_checkpoint_counts"]["reconciled_pairs"] == 1
    assert any(
        segment["start"] == "2020-01-13" and segment["end"] == "2020-01-14"
        for segment in data3["proven_segments"]
        if segment["reason"] == CHAIN_REASON
    )
    assert a["body_sha256"]


def test_chain_same_local_date_pair_has_empty_interval(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions, _, _ = _chain_setup(
        tmp_path,
        anchor_at=datetime(2020, 1, 6, 3, 45, tzinfo=UTC),
        checkpoint_at=datetime(2020, 1, 6, 10, 30, tzinfo=UTC),
        anchor_symbols=_symbols(500),
        checkpoint_symbols=_symbols(500),
        notices_rows=[],
        sessions=["2020-01-06"],
    )
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert data["official_checkpoint_counts"]["empty_pairs"] == 1
    assert data["official_checkpoint_counts"]["chain_proven_sessions"] == 0
    row = _session_map(out_csv)[("nifty500", "2020-01-06")]
    assert row["state"] == PROVEN
    assert row["reason"] == DIRECT_REASON
    assert data["proven_segments"][0]["reason"] == DIRECT_REASON


def test_precedence_direct_over_monthly_and_same_date_after_cutoff(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_fake_pdftotext(tmp_path, monkeypatch)
    root, notices, sessions = _fixture(tmp_path)
    _write_monthly_report(root, "2024-01", report_day=date(2024, 1, 15))
    _write_archive_capture(
        root,
        captured_at=datetime(2024, 1, 15, 3, 45, tzinfo=UTC),
    )
    _write_sessions(sessions, ["2024-01-15"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    row = _session_map(out_csv)[("nifty500", "2024-01-15")]
    assert row["state"] == PROVEN
    assert row["reason"] == DIRECT_REASON

    root2, notices2, sessions2 = _fixture(tmp_path / "after")
    _write_monthly_report(root2, "2024-01", report_day=date(2024, 1, 15))
    _write_archive_capture(
        root2,
        captured_at=datetime(2024, 1, 15, 12, 0, tzinfo=UTC),
    )
    _write_sessions(sessions2, ["2024-01-15"])
    out_json2 = tmp_path / "after" / "out" / "ledger.json"
    out_csv2 = tmp_path / "after" / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root2, notices2, sessions2, out_json2, output_csv=out_csv2),
        capsys,
    )
    assert code == 0 and err == ""
    row2 = _session_map(out_csv2)[("nifty500", "2024-01-15")]
    assert row2["state"] == RETRO
    assert row2["reason"] == AFTER_REASON


def test_point_in_time_third_party_classification_and_no_nifty500_promotion(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    members = _symbols(200, start=5000)
    _write_pit(root, "2021-03-31", "2021-09-29", members)
    _write_sessions(sessions, ["2021-03-30", "2021-03-31", "2021-09-29", "2021-09-30"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    rows = _session_map(out_csv)
    for day in ("2021-03-31", "2021-09-29"):
        row = rows[("nifty200", day)]
        assert row["state"] == THIRD_PARTY
        assert row["reason"] == THIRD_REASON
        assert len(row["evidence_digest"]) == 64
        assert rows[("nifty500", day)]["state"] == UNKNOWN
    for day in ("2021-03-30", "2021-09-30"):
        assert rows[("nifty200", day)]["state"] == UNKNOWN
    assert data["third_party"]["valid_snapshots"] == 1
    assert data["all_sessions_proven"] is False


def test_point_in_time_identical_overlap_allowed_and_conflict_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path / "same")
    members = _symbols(200, start=5000)
    _write_pit(root, "2021-03-31", "2021-09-29", members)
    _write_pit(root, "2021-06-01", "2021-12-31", members)
    _write_sessions(sessions, ["2021-06-01"])
    out_json = tmp_path / "same" / "out" / "ledger.json"
    code, _, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code == 0 and err == ""
    assert _read_output(out_json)["third_party"]["overlapping_identical_pairs"] == 1

    root2, notices2, sessions2 = _fixture(tmp_path / "conflict")
    _write_pit(root2, "2021-03-31", "2021-09-29", members)
    _write_pit(
        root2,
        "2021-06-01",
        "2021-12-31",
        _symbols(199, start=5000) + ["DIFFERENT"],
    )
    _write_sessions(sessions2, ["2021-06-01"])
    out_json2 = tmp_path / "conflict" / "out" / "ledger.json"
    code, out, err = _run(_args(root2, notices2, sessions2, out_json2), capsys)
    assert code != 0 and out == "" and err.startswith("error: ")
    assert not out_json2.exists()


@pytest.mark.parametrize(
    "case",
    [
        "schema",
        "filename_mismatch",
        "date_order",
        "naive_retrieved",
        "empty_source",
        "bad_source_url",
        "bad_quality",
        "members_199",
        "duplicate_member",
        "invalid_symbol",
    ],
)
def test_point_in_time_validation_failures(  # noqa: C901
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    case: str,
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    members = _symbols(200, start=5000)
    kwargs: dict[str, Any] = {}
    filename: str | None = None
    effective_from = "2021-03-31"
    effective_to = "2021-09-29"
    overrides: dict[str, Any] = {}
    if case == "schema":
        overrides["schema"] = "wrong@v1"
    elif case == "filename_mismatch":
        filename = "2021-03-30.json"
    elif case == "date_order":
        effective_to = "2021-03-30"
    elif case == "naive_retrieved":
        overrides["retrieved_at"] = "2026-12-09T13:25:31"
    elif case == "empty_source":
        overrides["source"] = ""
    elif case == "bad_source_url":
        overrides["source_url"] = "http://niftyhistory.in/download"
    elif case == "bad_quality":
        overrides["evidence_quality"] = "OFFICIAL"
    elif case == "members_199":
        members = _symbols(199, start=5000)
    elif case == "duplicate_member":
        members = _symbols(199, start=5000) + ["S5000"]
    elif case == "invalid_symbol":
        members = _symbols(199, start=5000) + ["bad symbol"]
    _write_pit(
        root,
        effective_from,
        effective_to,
        members,
        filename=filename,
        overrides=overrides,
        **kwargs,
    )
    _write_sessions(sessions, ["2021-03-31"])
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0
    assert out == ""
    assert err.startswith("error: ")
    assert str(tmp_path) not in err
    assert not out_json.exists()


def test_nifty200_notices_without_official_anchor_are_not_proof(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_notices(
        notices,
        [
            _notice_row(
                index="nifty200",
                state_change="add",
                symbol="NEWONE",
                effective="2020-01-08",
            ),
            _notice_row(
                index="nifty500",
                state_change="remove",
                symbol="S0499",
                effective="2020-01-08",
            ),
        ],
    )
    _write_sessions(sessions, ["2020-01-09"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    rows = _session_map(out_csv)
    assert rows[("nifty200", "2020-01-09")]["state"] == UNKNOWN
    assert rows[("nifty500", "2020-01-09")]["state"] == UNKNOWN
    assert data["notice_ledger"]["active_by_index"] == {
        "nifty200": 1,
        "nifty500": 1,
    }
    assert data["all_sessions_proven"] is False


def test_current_static_snapshots_are_excluded_and_never_backdated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    members = _symbols(200, start=5000)
    _write_pit(root, "2021-03-31", "2021-09-29", members)
    _write(
        root / "universe_snapshots" / "nifty500-current.json",
        json.dumps({"schema": "same-session-nifty500-source@v1"}),
    )
    _write(
        root / "universe_snapshots" / "nifty-universe-v3.json",
        json.dumps({"schema": "retained-nifty-universe@v3"}),
    )
    _write(
        root / "universe_snapshots" / "historical-nifty100-nifty500.json",
        json.dumps({"schema": "historical-nifty-universe@v1"}),
    )
    _write_sessions(sessions, ["2021-03-31"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    rows = _session_map(out_csv)
    assert rows[("nifty500", "2021-03-31")]["state"] == UNKNOWN
    assert rows[("nifty200", "2021-03-31")]["state"] == THIRD_PARTY
    paths = {entry["path"]: entry for entry in data["excluded_evidence"]}
    assert "universe_snapshots/nifty500-current.json" in paths
    assert "universe_snapshots/nifty-universe-v3.json" in paths
    assert "universe_snapshots/historical-nifty100-nifty500.json" in paths
    for entry in paths.values():
        assert entry["reason"]
        assert len(entry["sha256"]) == 64
    assert sum(data["excluded_evidence_counts"].values()) == 3


def test_output_containment_and_no_overwrite_of_inputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_sessions(sessions, ["2020-01-02"])
    inside = root / "out.json"
    code, out, err = _run(_args(root, notices, sessions, inside), capsys)
    assert code != 0 and out == "" and err.startswith("error: ")
    assert not inside.exists()
    code, _, _ = _run(_args(root, notices, sessions, notices), capsys)
    assert code != 0
    assert notices.read_text(encoding="utf-8") == NOTICE_HEADER + "\n"
    hardlink = tmp_path / "notice-hardlink"
    os.link(notices, hardlink)
    code, _, _ = _run(_args(root, notices, sessions, hardlink), capsys)
    assert code != 0
    assert notices.read_text(encoding="utf-8") == NOTICE_HEADER + "\n"
    code, _, _ = _run(_args(root, notices, sessions, sessions), capsys)
    assert code != 0
    assert sessions.read_text(encoding="utf-8") == "2020-01-02\n"
    same = tmp_path / "out" / "same"
    code, _, _ = _run(_args(root, notices, sessions, same, output_csv=same), capsys)
    assert code != 0
    assert not same.exists()


def test_input_immutability_and_sanitized_outputs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_fake_pdftotext(tmp_path, monkeypatch)
    root, notices, sessions = _fixture(tmp_path)
    _write_archive_capture(
        root,
        captured_at=datetime(2024, 1, 15, 5, 0, tzinfo=UTC),
        symbols=_symbols(500),
    )
    _write_sessions(sessions, ["2024-01-15"])
    _write_notices(
        notices,
        [
            _notice_row(
                index="nifty500",
                state_change="remove",
                symbol="SECRETSYM",
                effective="2024-01-08",
            )
        ],
    )
    tree_before = _tree(root)
    notices_before = (notices.read_bytes(), notices.stat().st_mtime_ns)
    sessions_before = (sessions.read_bytes(), sessions.stat().st_mtime_ns)
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, out, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    assert str(tmp_path) not in out
    assert "SECRETSYM" not in out
    assert "/home/" not in out
    text = out_json.read_text(encoding="utf-8")
    csv_text = out_csv.read_text(encoding="utf-8")
    for payload in (text, csv_text):
        assert str(tmp_path) not in payload
        assert "/home/" not in payload
        assert "SECRETSYM" not in payload
        assert "S0000" not in payload
        assert "INE" not in payload
    assert _tree(root) == tree_before
    assert (notices.read_bytes(), notices.stat().st_mtime_ns) == notices_before
    assert (sessions.read_bytes(), sessions.stat().st_mtime_ns) == sessions_before


def test_cli_errors_are_sanitized(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_sessions(sessions, ["2024-01-15"])
    _write_notices(notices, [_notice_row(symbol="SECRETSYM")])
    _write(
        root / "universe_snapshots" / "point-in-time" / "2024-01-15.json",
        "not-json",
    )
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0
    assert out == ""
    assert err.startswith("error: ")
    assert str(tmp_path) not in err
    assert "/home/" not in err
    assert "SECRETSYM" not in err
    assert "Traceback" not in err
    assert not out_json.exists()
    # Missing required output-json also fails sanitized.
    code2 = ledger.main([])
    captured = capsys.readouterr()
    assert code2 != 0
    assert captured.out == ""
    assert captured.err.startswith("error: ")
    assert captured.err.count("\n") == 1


def test_output_json_contains_expected_manifest_and_counts(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_fake_pdftotext(tmp_path, monkeypatch)
    root, notices, sessions = _fixture(tmp_path)
    _write_monthly_report(root, "2020-01", report_day=date(2020, 1, 31))
    _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 15, 5, 0, tzinfo=UTC),
    )
    _write_sessions(sessions, ["2020-01-15", "2020-01-31"])
    out_json = tmp_path / "out" / "ledger.json"
    code, _, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert data["official_capture_counts"]["total_valid_captures"] == 1
    assert data["official_capture_counts"]["admissible_captures"] == 1
    assert data["official_checkpoint_counts"]["consecutive_pairs"] == 0
    assert data["inputs"]["evidence_manifest_file_count"] == 4
    assert len(data["inputs"]["evidence_manifest_sha256"]) == 64
    assert data["monthly_reports"]["valid_reports_total"] == 1
    assert data["indexes"]["nifty500"]["state_counts"][PROVEN] == 1
    assert data["indexes"]["nifty500"]["state_counts"][RETRO] == 1
    assert data["indexes"]["nifty500"]["by_year"]["2020"][PROVEN] == 1
    assert data["indexes"]["nifty500"]["by_year"]["2020"][RETRO] == 1
    assert data["schema"] == SCHEMA
    assert data["state_row_count"] == 4


@pytest.mark.parametrize(
    ("dates", "expected_count", "expected_missing"),
    [
        (["2020-01-02", "2020-01-30"], 0, []),
        (["2020-01-02", "2020-01-31"], 1, ["2020-01"]),
        (["2020-01-31", "2020-02-28"], 1, ["2020-01"]),
        (["2020-02-01", "2020-02-29"], 1, ["2020-02"]),
    ],
)
def test_expected_monthly_report_months_cover_complete_calendar_months(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    dates: list[str],
    expected_count: int,
    expected_missing: list[str],
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_sessions(sessions, dates)
    out_json = tmp_path / "out" / "ledger.json"
    code, _, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert data["expected_monthly_report_month_count"] == expected_count
    assert data["missing_monthly_report_month_count"] == len(expected_missing)
    assert data["missing_monthly_report_months"] == expected_missing
    if expected_missing:
        assert data["monthly_reports"]["gap_counts"] == {
            "missing_receipt": len(expected_missing)
        }
        assert data["monthly_reports"]["missing_months"] == [
            {"month": month, "reason": "missing_receipt"} for month in expected_missing
        ]
    else:
        assert data["monthly_reports"]["gap_counts"] == {}
        assert data["monthly_reports"]["missing_months"] == []


@pytest.mark.parametrize(
    ("captured_at", "expected_state", "expected_reason", "expected_pre_open"),
    [
        (datetime(2020, 1, 6, 3, 44, 59, tzinfo=UTC), UNKNOWN, UNKNOWN_REASON, 1),
        (datetime(2020, 1, 6, 3, 45, 0, tzinfo=UTC), PROVEN, DIRECT_REASON, 0),
        (datetime(2020, 1, 6, 3, 45, 1, tzinfo=UTC), PROVEN, DIRECT_REASON, 0),
    ],
)
def test_session_open_0915_boundary_for_captures(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    captured_at: datetime,
    expected_state: str,
    expected_reason: str,
    expected_pre_open: int,
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    capture = _write_archive_capture(root, captured_at=captured_at)
    _write_sessions(sessions, ["2020-01-06"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert (
        data["official_capture_counts"]["pre_open_session_captures_excluded"]
        == expected_pre_open
    )
    assert data["official_capture_counts"]["admissible_captures"] == (
        1 - expected_pre_open
    )
    if expected_pre_open:
        assert data["excluded_capture_evidence"] == [
            {
                "index": "nifty500",
                "path": capture["path"].relative_to(root).as_posix(),
                "content_digest": capture["body_sha256"],
                "captured_at_utc": captured_at.astimezone(UTC).isoformat(),
                "reason": "PRE_OPEN_SESSION_CAPTURE_AMBIGUOUS",
            }
        ]
    else:
        assert data["excluded_capture_evidence"] == []
    row = _session_map(out_csv)[("nifty500", "2020-01-06")]
    assert row["state"] == expected_state
    assert row["reason"] == expected_reason


def test_pre_open_stale_capture_excluded_after_close_remains_chain_anchor(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_notices(
        notices,
        [
            _notice_row(
                state_change="remove",
                symbol="S0499",
                effective="2020-01-06",
            ),
            _notice_row(
                state_change="add",
                symbol="NEW500",
                effective="2020-01-06",
            ),
        ],
    )
    stale = _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 6, 2, 0, tzinfo=UTC),
        symbols=_symbols(500),
    )
    after_close = _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 6, 10, 30, tzinfo=UTC),
        symbols=_symbols(499) + ["NEW500"],
    )
    checkpoint = _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 10, 10, 30, tzinfo=UTC),
        symbols=_symbols(499) + ["NEW500"],
    )
    _write_sessions(
        sessions,
        [
            "2020-01-06",
            "2020-01-07",
            "2020-01-08",
            "2020-01-09",
            "2020-01-10",
        ],
    )
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    counts = data["official_capture_counts"]
    assert counts["pre_open_session_captures_excluded"] == 1
    assert counts["admissible_captures"] == 2
    assert counts["unique_valid_captures"] == 3
    assert data["excluded_capture_evidence"] == [
        {
            "index": "nifty500",
            "path": stale["path"].relative_to(root).as_posix(),
            "content_digest": stale["body_sha256"],
            "captured_at_utc": "2020-01-06T02:00:00+00:00",
            "reason": "PRE_OPEN_SESSION_CAPTURE_AMBIGUOUS",
        }
    ]
    checkpoints = data["official_checkpoint_counts"]
    assert checkpoints["consecutive_pairs"] == 1
    assert checkpoints["reconciled_pairs"] == 1
    assert checkpoints["failed_pairs"] == 0
    assert checkpoints["empty_pairs"] == 0
    assert checkpoints["pair_outcomes"] == {"RECONCILED": 1}
    rows = _session_map(out_csv)
    assert rows[("nifty500", "2020-01-06")]["state"] == RETRO
    assert rows[("nifty500", "2020-01-06")]["reason"] == AFTER_REASON
    for day in ("2020-01-07", "2020-01-08", "2020-01-09"):
        assert rows[("nifty500", day)]["state"] == PROVEN
        assert rows[("nifty500", day)]["reason"] == CHAIN_REASON
    assert rows[("nifty500", "2020-01-10")]["state"] == RETRO
    assert rows[("nifty500", "2020-01-10")]["reason"] == AFTER_REASON
    chain_segments = [
        segment
        for segment in data["proven_segments"]
        if segment["reason"] == CHAIN_REASON
    ]
    assert len(chain_segments) == 1
    assert chain_segments[0]["start"] == "2020-01-07"
    assert chain_segments[0]["end"] == "2020-01-09"
    assert chain_segments[0]["anchor_digest"] == after_close["body_sha256"]
    assert chain_segments[0]["checkpoint_digest"] == checkpoint["body_sha256"]


@pytest.mark.parametrize(
    (
        "captured_at",
        "notice",
        "expected_missing_add_count",
        "expected_present_remove_count",
    ),
    [
        (
            datetime(2020, 1, 6, 4, 30, tzinfo=UTC),
            _notice_row(
                state_change="add",
                symbol="NEW500",
                effective="2020-01-06",
                published="2020-01-01",
            ),
            1,
            0,
        ),
        (
            datetime(2020, 1, 6, 10, 30, tzinfo=UTC),
            _notice_row(
                state_change="remove",
                symbol="S0499",
                effective="2020-01-06",
                published="2020-01-01",
            ),
            0,
            1,
        ),
        (
            datetime(2020, 1, 5, 4, 30, tzinfo=UTC),
            _notice_row(
                state_change="add",
                symbol="NEW500",
                effective="2020-01-05",
                published="2020-01-01",
            ),
            1,
            0,
        ),
    ],
    ids=[
        "intraday_add_missing",
        "after_close_remove_present",
        "non_session_add_missing",
    ],
)
def test_proof_admissible_capture_contradicting_effective_notice_is_quarantined(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    captured_at: datetime,
    notice: list[str],
    expected_missing_add_count: int,
    expected_present_remove_count: int,
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_notices(notices, [notice])
    capture = _write_archive_capture(
        root, captured_at=captured_at, symbols=_symbols(500)
    )
    _write_sessions(sessions, ["2020-01-06"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, out, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    assert out.startswith("status=ok ")
    data = _read_output(out_json)
    counts = data["official_capture_counts"]
    assert counts["contradiction_excluded_captures"] == 1
    assert counts["by_index"]["nifty500"]["contradiction_excluded_captures"] == 1
    assert counts["by_index"]["nifty200"]["contradiction_excluded_captures"] == 0
    assert counts["admissible_captures"] == 0
    assert counts["total_valid_captures"] == 1
    assert counts["unique_valid_captures"] == 1
    assert counts["pre_open_session_captures_excluded"] == 0
    assert counts["direct_same_session_cutoff_captures"] == 0
    assert counts["same_session_after_cutoff_captures"] == 0
    assert data["excluded_capture_evidence"] == [
        {
            "index": "nifty500",
            "path": capture["path"].relative_to(root).as_posix(),
            "content_digest": capture["body_sha256"],
            "captured_at_utc": captured_at.astimezone(UTC).isoformat(),
            "reason": "CAPTURE_CONTRADICTS_EFFECTIVE_NOTICE",
            "missing_add_count": expected_missing_add_count,
            "present_remove_count": expected_present_remove_count,
        }
    ]
    assert data["proven_segments"] == []
    assert data["official_checkpoint_counts"]["consecutive_pairs"] == 0
    row = _session_map(out_csv)[("nifty500", "2020-01-06")]
    assert row["state"] == UNKNOWN
    assert row["reason"] == UNKNOWN_REASON
    assert row["evidence_digest"] == ""
    assert row["segment_id"] == ""
    payload = out_json.read_text(encoding="utf-8")
    assert str(tmp_path) not in payload
    assert "NEW500" not in payload
    assert "S0499" not in payload


def test_quarantined_capture_is_not_chain_anchor_or_checkpoint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_notices(
        notices,
        [
            _notice_row(
                state_change="remove",
                symbol="S0499",
                effective="2020-01-06",
            ),
            _notice_row(
                state_change="add",
                symbol="NEW500",
                effective="2020-01-06",
            ),
            _notice_row(
                state_change="add",
                symbol="NEW600",
                effective="2020-01-07",
            ),
        ],
    )
    valid_anchor = _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 6, 10, 30, tzinfo=UTC),
        symbols=_symbols(499) + ["NEW500"],
    )
    quarantined = _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 7, 10, 30, tzinfo=UTC),
        symbols=_symbols(500),
    )
    checkpoint = _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 10, 10, 30, tzinfo=UTC),
        symbols=_symbols(499) + ["NEW500", "NEW600"],
    )
    _write_sessions(
        sessions,
        [
            "2020-01-06",
            "2020-01-07",
            "2020-01-08",
            "2020-01-09",
            "2020-01-10",
        ],
    )
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    counts = data["official_capture_counts"]
    assert counts["contradiction_excluded_captures"] == 1
    assert counts["by_index"]["nifty500"]["contradiction_excluded_captures"] == 1
    assert counts["admissible_captures"] == 2
    assert counts["total_valid_captures"] == 3
    assert counts["unique_valid_captures"] == 3
    assert counts["same_session_after_cutoff_captures"] == 2
    assert data["excluded_capture_evidence"] == [
        {
            "index": "nifty500",
            "path": quarantined["path"].relative_to(root).as_posix(),
            "content_digest": quarantined["body_sha256"],
            "captured_at_utc": "2020-01-07T10:30:00+00:00",
            "reason": "CAPTURE_CONTRADICTS_EFFECTIVE_NOTICE",
            "missing_add_count": 1,
            "present_remove_count": 0,
        }
    ]
    checkpoints = data["official_checkpoint_counts"]
    assert checkpoints["consecutive_pairs"] == 1
    assert checkpoints["reconciled_pairs"] == 1
    assert checkpoints["failed_pairs"] == 0
    assert checkpoints["empty_pairs"] == 0
    assert checkpoints["pair_outcomes"] == {"RECONCILED": 1}
    chain_segments = [
        segment
        for segment in data["proven_segments"]
        if segment["reason"] == CHAIN_REASON
    ]
    assert len(chain_segments) == 1
    segment = chain_segments[0]
    assert segment["anchor_digest"] == valid_anchor["body_sha256"]
    assert segment["checkpoint_digest"] == checkpoint["body_sha256"]
    assert segment["anchor_path"] == valid_anchor["path"].relative_to(root).as_posix()
    assert segment["checkpoint_path"] == checkpoint["path"].relative_to(root).as_posix()
    assert segment["start"] == "2020-01-07"
    assert segment["end"] == "2020-01-09"
    rows = _session_map(out_csv)
    assert rows[("nifty500", "2020-01-06")]["state"] == RETRO
    assert rows[("nifty500", "2020-01-06")]["reason"] == AFTER_REASON
    assert (
        rows[("nifty500", "2020-01-06")]["evidence_digest"]
        == valid_anchor["body_sha256"]
    )
    for day in ("2020-01-07", "2020-01-08", "2020-01-09"):
        row = rows[("nifty500", day)]
        assert row["state"] == PROVEN
        assert row["reason"] == CHAIN_REASON
        assert row["evidence_digest"] == valid_anchor["body_sha256"]
        assert row["segment_id"] == segment["segment_id"]
    assert rows[("nifty500", "2020-01-10")]["state"] == RETRO
    assert rows[("nifty500", "2020-01-10")]["reason"] == AFTER_REASON
    assert (
        rows[("nifty500", "2020-01-10")]["evidence_digest"] == checkpoint["body_sha256"]
    )
    for proven in data["proven_segments"]:
        assert proven.get("anchor_digest") != quarantined["body_sha256"]
        assert proven.get("checkpoint_digest") != quarantined["body_sha256"]
        assert proven.get("capture_digest") != quarantined["body_sha256"]


def test_contradicted_capture_does_not_block_valid_same_date_capture(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_notices(
        notices,
        [
            _notice_row(
                state_change="remove",
                symbol="S0499",
                effective="2020-01-06",
            ),
            _notice_row(
                state_change="add",
                symbol="NEW500",
                effective="2020-01-06",
            ),
        ],
    )
    valid = _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 6, 4, 30, tzinfo=UTC),
        symbols=_symbols(499) + ["NEW500"],
    )
    contradicted = _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 6, 5, 0, tzinfo=UTC),
        symbols=_symbols(500),
    )
    _write_sessions(sessions, ["2020-01-06"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    counts = data["official_capture_counts"]
    assert counts["contradiction_excluded_captures"] == 1
    assert counts["by_index"]["nifty500"]["contradiction_excluded_captures"] == 1
    assert counts["admissible_captures"] == 1
    assert counts["direct_same_session_cutoff_captures"] == 1
    assert counts["total_valid_captures"] == 2
    assert counts["unique_valid_captures"] == 2
    assert data["excluded_capture_evidence"] == [
        {
            "index": "nifty500",
            "path": contradicted["path"].relative_to(root).as_posix(),
            "content_digest": contradicted["body_sha256"],
            "captured_at_utc": "2020-01-06T05:00:00+00:00",
            "reason": "CAPTURE_CONTRADICTS_EFFECTIVE_NOTICE",
            "missing_add_count": 1,
            "present_remove_count": 1,
        }
    ]
    row = _session_map(out_csv)[("nifty500", "2020-01-06")]
    assert row["state"] == PROVEN
    assert row["reason"] == DIRECT_REASON
    assert row["evidence_digest"] == valid["body_sha256"]
    direct_segments = [
        segment
        for segment in data["proven_segments"]
        if segment["reason"] == DIRECT_REASON
    ]
    assert len(direct_segments) == 1
    assert direct_segments[0]["capture_digest"] == valid["body_sha256"]


def test_pre_open_capture_contradicting_notice_remains_pre_open_exclusion(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_notices(
        notices,
        [
            _notice_row(
                state_change="remove",
                symbol="S0499",
                effective="2020-01-06",
            ),
            _notice_row(
                state_change="add",
                symbol="NEW500",
                effective="2020-01-06",
            ),
        ],
    )
    pre_open = _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 6, 2, 0, tzinfo=UTC),
        symbols=_symbols(500),
    )
    _write_sessions(sessions, ["2020-01-06"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    counts = data["official_capture_counts"]
    assert counts["pre_open_session_captures_excluded"] == 1
    assert counts["contradiction_excluded_captures"] == 0
    assert counts["admissible_captures"] == 0
    assert data["excluded_capture_evidence"] == [
        {
            "index": "nifty500",
            "path": pre_open["path"].relative_to(root).as_posix(),
            "content_digest": pre_open["body_sha256"],
            "captured_at_utc": "2020-01-06T02:00:00+00:00",
            "reason": "PRE_OPEN_SESSION_CAPTURE_AMBIGUOUS",
        }
    ]
    row = _session_map(out_csv)[("nifty500", "2020-01-06")]
    assert row["state"] == UNKNOWN


def test_contradiction_exclusion_ordering_and_output_are_deterministic(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_notices(
        notices,
        [
            _notice_row(
                index="nifty500",
                state_change="remove",
                symbol="S0499",
                effective="2020-01-06",
            ),
            _notice_row(
                index="nifty500",
                state_change="add",
                symbol="NEW500",
                effective="2020-01-06",
            ),
            _notice_row(
                index="nifty200",
                state_change="add",
                symbol="NEW200",
                effective="2020-01-06",
            ),
        ],
    )
    pre_open = _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 6, 2, 0, tzinfo=UTC),
        symbols=_symbols(500),
    )
    v2_contradiction = _write_v2_capture(
        root,
        index="nifty200",
        captured_at=datetime(2020, 1, 6, 4, 30, tzinfo=UTC),
        symbols=_symbols(200, start=5000),
    )
    archive_contradiction = _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 6, 10, 30, tzinfo=UTC),
        symbols=_symbols(500),
    )
    _write_sessions(sessions, ["2020-01-06"])
    tree_before = _tree(root)
    outputs: list[tuple[bytes, bytes]] = []
    for suffix in ("1", "2"):
        out_json = tmp_path / "out" / f"ledger{suffix}.json"
        out_csv = tmp_path / "out" / f"ledger{suffix}.csv"
        code, out, err = _run(
            _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
        )
        assert code == 0 and err == ""
        assert f"schema={SCHEMA}" in out
        outputs.append((out_json.read_bytes(), out_csv.read_bytes()))
    assert outputs[0] == outputs[1]
    assert _tree(root) == tree_before
    json_bytes, csv_bytes = outputs[0]
    data = json.loads(json_bytes)
    assert data["schema"] == SCHEMA
    assert "NEW500" not in json_bytes.decode()
    assert "NEW200" not in json_bytes.decode()
    assert "S0499" not in json_bytes.decode()
    counts = data["official_capture_counts"]
    assert counts["pre_open_session_captures_excluded"] == 1
    assert counts["contradiction_excluded_captures"] == 2
    assert counts["admissible_captures"] == 0
    assert counts["total_valid_captures"] == 3
    assert counts["unique_valid_captures"] == 3
    assert counts["archived_receipts_validated"] == 2
    assert counts["v2_receipts_validated"] == 1
    assert counts["by_index"]["nifty500"]["contradiction_excluded_captures"] == 1
    assert counts["by_index"]["nifty200"]["contradiction_excluded_captures"] == 1
    assert counts["by_index"]["nifty500"]["pre_open_session_captures_excluded"] == 1
    assert counts["by_index"]["nifty200"]["pre_open_session_captures_excluded"] == 0
    assert data["excluded_capture_evidence"] == [
        {
            "index": "nifty500",
            "path": pre_open["path"].relative_to(root).as_posix(),
            "content_digest": pre_open["body_sha256"],
            "captured_at_utc": "2020-01-06T02:00:00+00:00",
            "reason": "PRE_OPEN_SESSION_CAPTURE_AMBIGUOUS",
        },
        {
            "index": "nifty200",
            "path": v2_contradiction["path"].relative_to(root).as_posix(),
            "content_digest": v2_contradiction["body_sha256"],
            "captured_at_utc": "2020-01-06T04:30:00+00:00",
            "reason": "CAPTURE_CONTRADICTS_EFFECTIVE_NOTICE",
            "missing_add_count": 1,
            "present_remove_count": 0,
        },
        {
            "index": "nifty500",
            "path": archive_contradiction["path"].relative_to(root).as_posix(),
            "content_digest": archive_contradiction["body_sha256"],
            "captured_at_utc": "2020-01-06T10:30:00+00:00",
            "reason": "CAPTURE_CONTRADICTS_EFFECTIVE_NOTICE",
            "missing_add_count": 1,
            "present_remove_count": 1,
        },
    ]
    rows = _session_map(tmp_path / "out" / "ledger1.csv")
    for index in ("nifty200", "nifty500"):
        assert rows[(index, "2020-01-06")]["state"] == UNKNOWN
    assert data["proven_segments"] == []
    assert data["official_checkpoint_counts"]["consecutive_pairs"] == 0
    assert json_bytes.endswith(b"\n") and b"\r\n" not in json_bytes
    assert csv_bytes.endswith(b"\n") and b"\r\n" not in csv_bytes


def test_proof_admissible_capture_reflecting_effective_notice_is_direct(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_notices(
        notices,
        [
            _notice_row(
                state_change="remove",
                symbol="S0499",
                effective="2020-01-06",
            ),
            _notice_row(
                state_change="add",
                symbol="NEW500",
                effective="2020-01-06",
            ),
        ],
    )
    _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 6, 4, 30, tzinfo=UTC),
        symbols=_symbols(499) + ["NEW500"],
    )
    _write_sessions(sessions, ["2020-01-06"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert data["official_capture_counts"]["pre_open_session_captures_excluded"] == 0
    row = _session_map(out_csv)[("nifty500", "2020-01-06")]
    assert row["state"] == PROVEN
    assert row["reason"] == DIRECT_REASON


def test_non_session_capture_any_time_is_proof_admissible(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 4, 20, 30, tzinfo=UTC),
        symbols=_symbols(500),
    )
    _write_sessions(sessions, ["2020-01-06"])
    out_json = tmp_path / "out" / "ledger.json"
    code, _, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code == 0 and err == ""
    data = _read_output(out_json)
    counts = data["official_capture_counts"]
    assert counts["pre_open_session_captures_excluded"] == 0
    assert counts["admissible_captures"] == 1
    assert data["excluded_capture_evidence"] == []


@pytest.mark.parametrize(
    "family",
    [
        "monthly_receipt",
        "archived_capture",
        "same_session_capture",
        "point_in_time_snapshot",
        "v2_capture",
    ],
)
def test_json_evidence_rejects_duplicate_object_keys(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], family: str
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_sessions(sessions, ["2020-01-06"])
    base = root / "universe_snapshots"
    if family == "monthly_receipt":
        _write(
            base / "official-nifty500-monthly" / "2020-01.json",
            '{"source": "https://www.niftyindices.com/'
            "Indices_-_Market_Capitalisation_and_Weightage/"
            'indices_dataJan2020.zip", "month": "2020-01", '
            '"retrieved_at": "2026-12-16T09:02:34+00:00", '
            '"http_status": 200, "status": "wrong", '
            '"status": "archive_without_nifty500_report", "members": []}',
        )
    elif family == "archived_capture":
        created = _write_archive_capture(
            root,
            captured_at=datetime(2020, 1, 6, 4, 30, tzinfo=UTC),
            symbols=_symbols(500),
        )
        path = created["path"]
        text = path.read_text(encoding="utf-8").strip()
        path.write_text(
            text[:-1].rstrip() + ', "official_constituents": 500}\n',
            encoding="utf-8",
        )
    elif family == "same_session_capture":
        csv_bytes = _roster_csv_bytes(_symbols(500))
        record = {
            "schema": "same-session-nifty500-source@v1",
            "session": "2020-01-06",
            "retrieved_at": "2020-01-06T04:30:00+00:00",
            "nifty500_source_url": SAME_URL,
            "nifty500_source_csv_base64": base64.b64encode(csv_bytes).decode(),
            "nifty500_source_sha256": hashlib.sha256(csv_bytes).hexdigest(),
        }
        encoded = json.dumps(record, sort_keys=True, separators=(",", ":"))
        raw = (encoded[:-1] + ',"schema":"same-session-nifty500-source@v1"}').encode()
        directory = base / "same-session-nifty500"
        directory.mkdir(parents=True, exist_ok=True)
        _write_bytes(directory / f"{hashlib.sha256(raw).hexdigest()}.json", raw)
    elif family == "v2_capture":
        created = _write_v2_capture(
            root,
            index="nifty500",
            captured_at=datetime(2020, 1, 6, 4, 30, tzinfo=UTC),
            symbols=_symbols(500),
        )
        path = created["path"]
        text = path.read_text(encoding="utf-8").strip()
        path.write_text(
            text[:-1].rstrip() + ', "official_constituents": 500}\n',
            encoding="utf-8",
        )
    else:
        path = _write_pit(root, "2021-03-31", "2021-09-29", _symbols(200, start=5000))
        text = path.read_text(encoding="utf-8").strip()
        path.write_text(
            text[:-1].rstrip()
            + ',"source":"niftyhistory.in (third-party derived from NSE index notices)"}\n',
            encoding="utf-8",
        )
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0
    assert out == ""
    assert err.startswith("error: ")
    assert str(tmp_path) not in err
    assert not out_json.exists()


@pytest.mark.parametrize(
    "family",
    [
        "monthly_receipt",
        "archived_capture",
        "same_session_capture",
        "point_in_time_snapshot",
        "v2_capture",
    ],
)
@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_json_evidence_rejects_nonfinite_constants(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    family: str,
    constant: str,
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_sessions(sessions, ["2020-01-06"])
    base = root / "universe_snapshots"
    if family == "monthly_receipt":
        _write(
            base / "official-nifty500-monthly" / "2020-01.json",
            '{"source": "https://www.niftyindices.com/'
            "Indices_-_Market_Capitalisation_and_Weightage/"
            'indices_dataJan2020.zip", "month": "2020-01", '
            '"retrieved_at": "2026-12-16T09:02:34+00:00", '
            '"http_status": 200, "http_evidence": {"value": '
            f"{constant}"
            '}, "status": "archive_without_nifty500_report", "members": []}',
        )
    elif family == "archived_capture":
        _write(
            base / "official-nifty500-archive" / "2020-01-06.json",
            '{"official_constituents": ' + constant + "}",
        )
    elif family == "same_session_capture":
        raw = ('{"schema": ' + constant + "}").encode()
        directory = base / "same-session-nifty500"
        directory.mkdir(parents=True, exist_ok=True)
        _write_bytes(directory / f"{hashlib.sha256(raw).hexdigest()}.json", raw)
    elif family == "v2_capture":
        created = _write_v2_capture(
            root,
            index="nifty500",
            captured_at=datetime(2020, 1, 6, 4, 30, tzinfo=UTC),
            symbols=_symbols(500),
        )
        created["path"].write_text(
            '{"official_constituents": ' + constant + "}",
            encoding="utf-8",
        )
    else:
        _write(
            base / "point-in-time" / "2020-01-06.json",
            '{"source_url": ' + constant + "}",
        )
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0
    assert out == ""
    assert err.startswith("error: ")
    assert str(tmp_path) not in err
    assert not out_json.exists()


@pytest.mark.parametrize(
    "source_url",
    [
        "https://niftyhistory.in/download?index_type=Nifty%20200",
        "https://www.niftyhistory.in/download?index_type=Nifty%20200",
        "https://WWW.NIFTYHISTORY.IN/download?index_type=Nifty%20200",
    ],
)
def test_point_in_time_source_host_exact_allowed(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    source_url: str,
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_pit(
        root,
        "2021-03-31",
        "2021-09-29",
        _symbols(200, start=5000),
        overrides={"source_url": source_url},
    )
    _write_sessions(sessions, ["2021-03-31"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    row = _session_map(out_csv)[("nifty200", "2021-03-31")]
    assert row["state"] == THIRD_PARTY
    assert row["reason"] == THIRD_REASON


@pytest.mark.parametrize(
    "source_url",
    [
        "https://niftyhistory.in.evil.example/download",
        "https://evil-niftyhistory.in/download",
        "https://niftyhistory.com/download",
        "https://www.niftyhistory.in.attacker.test/download",
        "https://niftyhistory.in@evil.example/download",
    ],
)
def test_point_in_time_source_host_rejects_lookalikes(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    source_url: str,
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_pit(
        root,
        "2021-03-31",
        "2021-09-29",
        _symbols(200, start=5000),
        overrides={"source_url": source_url},
    )
    _write_sessions(sessions, ["2021-03-31"])
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0
    assert out == ""
    assert err.startswith("error: ")
    assert str(tmp_path) not in err
    assert not out_json.exists()


# ---------------------------------------------------------------------------
# Phase 2.3a v2 recovered capture evidence
# ---------------------------------------------------------------------------


def test_v2_direct_proof_for_both_indexes_and_output_digests(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    when = datetime(2020, 1, 6, 4, 30, tzinfo=UTC)
    v500 = _write_v2_capture(
        root,
        index="nifty500",
        captured_at=when,
        symbols=_symbols(500),
    )
    v200 = _write_v2_capture(
        root,
        index="nifty200",
        captured_at=when,
        symbols=_symbols(200, start=5000),
    )
    _write_sessions(sessions, ["2020-01-06"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, out, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    assert f"schema={SCHEMA}" in out
    data = _read_output(out_json)
    assert data["schema"] == SCHEMA
    rows = _session_map(out_csv)
    assert rows[("nifty500", "2020-01-06")]["state"] == PROVEN
    assert rows[("nifty500", "2020-01-06")]["reason"] == DIRECT_REASON
    assert rows[("nifty500", "2020-01-06")]["evidence_digest"] == v500["body_sha256"]
    assert rows[("nifty200", "2020-01-06")]["state"] == PROVEN
    assert rows[("nifty200", "2020-01-06")]["reason"] == DIRECT_REASON
    assert rows[("nifty200", "2020-01-06")]["evidence_digest"] == v200["body_sha256"]
    assert data["all_sessions_proven"] is True
    for index in ("nifty500", "nifty200"):
        assert data["indexes"][index]["all_sessions_proven"] is True
        assert data["indexes"][index]["state_counts"][PROVEN] == 1
        assert data["indexes"][index]["by_year"]["2020"][PROVEN] == 1
    counts = data["official_capture_counts"]
    assert counts["v2_receipts_validated"] == 2
    assert counts["v2_receipts_by_index"] == {"nifty200": 1, "nifty500": 1}
    assert counts["total_valid_captures"] == 2
    assert counts["admissible_captures"] == 2
    assert counts["unique_valid_captures"] == 2
    assert counts["duplicate_receipts_collapsed"] == 0
    assert counts["by_index"]["nifty500"]["v2_receipts_validated"] == 1
    assert counts["by_index"]["nifty200"]["admissible_captures"] == 1
    checkpoints = data["official_checkpoint_counts"]
    assert checkpoints["by_index"]["nifty500"]["direct_proven_sessions"] == 1
    assert checkpoints["by_index"]["nifty200"]["direct_proven_sessions"] == 1
    assert checkpoints["direct_proven_sessions"] == 2
    assert checkpoints["chain_proven_sessions"] == 0
    assert len(data["proven_segments"]) == 2
    assert {segment["index"] for segment in data["proven_segments"]} == {
        "nifty500",
        "nifty200",
    }
    recovery = data["recovery_capture_digests"]
    assert recovery["count"] == 2
    assert recovery["by_index"] == {"nifty200": 1, "nifty500": 1}
    entries = recovery["entries"]
    assert len(entries) == 2
    assert {entry["index"] for entry in entries} == {"nifty500", "nifty200"}
    assert entries == sorted(
        entries,
        key=lambda item: (
            item["index"],
            item["captured_at_utc"],
            item["path"],
        ),
    )
    by_index = {entry["index"]: entry for entry in entries}
    assert by_index["nifty500"]["body_sha256"] == v500["body_sha256"]
    assert by_index["nifty500"]["cdx_sha1_base32"] == v500["cdx_sha1_base32"]
    assert by_index["nifty500"]["path"] == v500["path"].relative_to(root).as_posix()
    assert by_index["nifty500"]["official_constituents"] == 500
    assert by_index["nifty200"]["official_constituents"] == 200
    assert data["inputs"]["evidence_manifest_file_count"] == 4
    assert len(data["inputs"]["evidence_manifest_sha256"]) == 64
    assert data["notice_ledger"]["nifty200_notices_admitted_as_proof"] is False


def test_v2_chain_proof_both_indexes_uses_that_index_notices(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_v2_capture(
        root,
        index="nifty500",
        captured_at=datetime(2020, 1, 5, 4, 30, tzinfo=UTC),
        symbols=_symbols(500),
    )
    _write_v2_capture(
        root,
        index="nifty500",
        captured_at=datetime(2020, 1, 10, 10, 30, tzinfo=UTC),
        symbols=_symbols(499) + ["NEW500"],
    )
    _write_v2_capture(
        root,
        index="nifty200",
        captured_at=datetime(2020, 1, 5, 4, 30, tzinfo=UTC),
        symbols=_symbols(200, start=5000),
    )
    _write_v2_capture(
        root,
        index="nifty200",
        captured_at=datetime(2020, 1, 10, 10, 30, tzinfo=UTC),
        symbols=_symbols(199, start=5000) + ["NEW200"],
    )
    _write_notices(
        notices,
        [
            _notice_row(
                index="nifty500",
                state_change="remove",
                symbol="S0499",
                effective="2020-01-08",
            ),
            _notice_row(
                index="nifty500",
                state_change="add",
                symbol="NEW500",
                effective="2020-01-08",
            ),
            _notice_row(
                index="nifty200",
                state_change="remove",
                symbol="S5199",
                effective="2020-01-08",
            ),
            _notice_row(
                index="nifty200",
                state_change="add",
                symbol="NEW200",
                effective="2020-01-08",
            ),
        ],
    )
    _write_pit(root, "2020-01-01", "2020-12-31", _symbols(200, start=5000))
    _write_sessions(
        sessions,
        [
            "2020-01-06",
            "2020-01-07",
            "2020-01-08",
            "2020-01-09",
            "2020-01-10",
        ],
    )
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    rows = _session_map(out_csv)
    for index in ("nifty500", "nifty200"):
        for day in ("2020-01-06", "2020-01-07", "2020-01-08", "2020-01-09"):
            assert rows[(index, day)]["state"] == PROVEN
            assert rows[(index, day)]["reason"] == CHAIN_REASON
        assert rows[(index, "2020-01-10")]["state"] == RETRO
        assert rows[(index, "2020-01-10")]["reason"] == AFTER_REASON
    assert data["third_party"]["valid_snapshots"] == 1
    checkpoints = data["official_checkpoint_counts"]
    for index in ("nifty500", "nifty200"):
        info = checkpoints["by_index"][index]
        assert info["consecutive_pairs"] == 1
        assert info["reconciled_pairs"] == 1
        assert info["failed_pairs"] == 0
        assert info["chain_proven_sessions"] == 4
        assert info["pair_outcomes"] == {"RECONCILED": 1}
    assert checkpoints["by_index"]["nifty200"]["chain_proven_sessions"] == 4
    assert checkpoints["reconciled_pairs"] == 2
    assert checkpoints["chain_proven_sessions"] == 8
    assert checkpoints["pair_outcomes"] == {"RECONCILED": 2}
    chain_segments = [
        segment
        for segment in data["proven_segments"]
        if segment["reason"] == CHAIN_REASON
    ]
    assert len(chain_segments) == 2
    assert {segment["index"] for segment in chain_segments} == {
        "nifty500",
        "nifty200",
    }
    for segment in chain_segments:
        assert segment["start"] == "2020-01-06"
        assert segment["end"] == "2020-01-09"
        assert segment["session_count"] == 4
    assert data["all_sessions_proven"] is False
    assert data["notice_ledger"]["active_by_index"] == {
        "nifty200": 2,
        "nifty500": 2,
    }


def test_legacy_archive_and_v2_capture_chain_together(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    anchor = _write_archive_capture(
        root,
        captured_at=datetime(2020, 1, 5, 4, 30, tzinfo=UTC),
        symbols=_symbols(500),
    )
    checkpoint = _write_v2_capture(
        root,
        index="nifty500",
        captured_at=datetime(2020, 1, 10, 10, 30, tzinfo=UTC),
        symbols=_symbols(499) + ["NEW500"],
    )
    _write_notices(
        notices,
        [
            _notice_row(state_change="remove", symbol="S0499", effective="2020-01-08"),
            _notice_row(state_change="add", symbol="NEW500", effective="2020-01-08"),
        ],
    )
    _write_sessions(
        sessions,
        ["2020-01-06", "2020-01-07", "2020-01-08", "2020-01-09", "2020-01-10"],
    )
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    rows = _session_map(out_csv)
    for day in ("2020-01-06", "2020-01-07", "2020-01-08", "2020-01-09"):
        assert rows[("nifty500", day)]["state"] == PROVEN
        assert rows[("nifty500", day)]["reason"] == CHAIN_REASON
    segment = next(
        item for item in data["proven_segments"] if item["reason"] == CHAIN_REASON
    )
    assert segment["anchor_digest"] == anchor["body_sha256"]
    assert segment["anchor_path"].startswith(
        "universe_snapshots/official-nifty500-archive/"
    )
    assert segment["checkpoint_digest"] == checkpoint["body_sha256"]
    assert segment["checkpoint_path"].startswith(
        "universe_snapshots/official-membership-captures-v2/nifty500/"
    )
    assert data["official_capture_counts"]["v2_receipts_validated"] == 1
    assert data["official_capture_counts"]["archived_receipts_validated"] == 1
    assert data["official_capture_counts"]["total_valid_captures"] == 2
    assert (
        data["official_capture_counts"]["by_index"]["nifty500"]["v2_receipts_validated"]
        == 1
    )


def test_pre_2015_capture_and_session_admission_and_baseline_exclusion(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_v2_capture(
        root,
        index="nifty500",
        captured_at=datetime(2009, 12, 31, 10, 0, tzinfo=UTC),
        symbols=_symbols(500),
    )
    anchor = _write_v2_capture(
        root,
        index="nifty500",
        captured_at=datetime(2010, 1, 4, 4, 30, tzinfo=UTC),
        symbols=_symbols(500),
    )
    checkpoint = _write_v2_capture(
        root,
        index="nifty500",
        captured_at=datetime(2011, 6, 24, 10, 30, tzinfo=UTC),
        symbols=_symbols(499) + ["NEW500"],
    )
    _write_notices(
        notices,
        [
            _notice_row(
                published="2011-06-01",
                effective="2011-06-22",
                state_change="remove",
                symbol="S0499",
            ),
            _notice_row(
                published="2011-06-01",
                effective="2011-06-22",
                state_change="add",
                symbol="NEW500",
            ),
        ],
    )
    _write_sessions(sessions, ["2011-06-22", "2011-06-23", "2011-06-24"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    counts = data["official_capture_counts"]
    assert counts["pre_baseline_excluded"] == 1
    assert counts["admissible_captures"] == 2
    assert counts["total_valid_captures"] == 3
    rows = _session_map(out_csv)
    for day in ("2011-06-22", "2011-06-23"):
        assert rows[("nifty500", day)]["state"] == PROVEN
        assert rows[("nifty500", day)]["reason"] == CHAIN_REASON
    assert rows[("nifty500", "2011-06-24")]["state"] == RETRO
    assert rows[("nifty500", "2011-06-24")]["reason"] == AFTER_REASON
    segment = next(
        item for item in data["proven_segments"] if item["reason"] == CHAIN_REASON
    )
    assert segment["anchor_digest"] == anchor["body_sha256"]
    assert segment["anchor_captured_at"] == "2010-01-04T04:30:00+00:00"
    assert segment["checkpoint_digest"] == checkpoint["body_sha256"]
    assert segment["start"] == "2011-06-22"
    assert segment["end"] == "2011-06-23"
    assert data["indexes"]["nifty500"]["by_year"]["2011"][PROVEN] == 2


def test_sessions_before_supported_start_are_rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    _write_sessions(sessions, ["2011-06-21"])
    out_json = tmp_path / "out" / "ledger.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0
    assert out == ""
    assert err.startswith("error: ")
    assert not out_json.exists()
    _write_sessions(sessions, ["2011-06-22"])
    code2, _, err2 = _run(_args(root, notices, sessions, out_json), capsys)
    assert code2 == 0 and err2 == ""


def test_pre_2015_direct_capture_and_monthly_report_precedence(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_fake_pdftotext(tmp_path, monkeypatch)
    root, notices, sessions = _fixture(tmp_path / "direct")
    _write_monthly_report(root, "2014-12", report_day=date(2014, 12, 31))
    _write_v2_capture(
        root,
        index="nifty500",
        captured_at=datetime(2014, 12, 31, 4, 30, tzinfo=UTC),
        symbols=_symbols(500),
    )
    _write_sessions(sessions, ["2014-12-31"])
    out_json = tmp_path / "direct" / "out.json"
    out_csv = tmp_path / "direct" / "out.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert data["monthly_reports"]["valid_reports_in_baseline"] == 1
    row = _session_map(out_csv)[("nifty500", "2014-12-31")]
    assert row["state"] == PROVEN
    assert row["reason"] == DIRECT_REASON

    monthly_root, monthly_notices, monthly_sessions = _fixture(tmp_path / "monthly")
    _write_monthly_report(monthly_root, "2014-12", report_day=date(2014, 12, 31))
    _write_sessions(monthly_sessions, ["2014-12-31"])
    monthly_json = tmp_path / "monthly" / "out.json"
    monthly_csv = tmp_path / "monthly" / "out.csv"
    code2, _, err2 = _run(
        _args(
            monthly_root,
            monthly_notices,
            monthly_sessions,
            monthly_json,
            output_csv=monthly_csv,
        ),
        capsys,
    )
    assert code2 == 0 and err2 == ""
    row2 = _session_map(monthly_csv)[("nifty500", "2014-12-31")]
    assert row2["state"] == RETRO
    assert row2["reason"] == MONTHLY_REASON
    assert (
        _read_output(monthly_json)["indexes"]["nifty500"]["by_year"]["2014"][RETRO] == 1
    )


def test_v2_pre_open_excluded_both_indexes_and_after_close_precedence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    pre_open = datetime(2020, 1, 6, 3, 44, 59, tzinfo=UTC)
    symbols200 = _symbols(200, start=5000)
    pre500 = _write_v2_capture(
        root, index="nifty500", captured_at=pre_open, symbols=_symbols(500)
    )
    pre200 = _write_v2_capture(
        root, index="nifty200", captured_at=pre_open, symbols=symbols200
    )
    after = _write_v2_capture(
        root,
        index="nifty200",
        captured_at=datetime(2020, 1, 6, 10, 0, 1, tzinfo=UTC),
        symbols=symbols200,
    )
    _write_pit(root, "2020-01-01", "2020-12-31", symbols200)
    _write_sessions(sessions, ["2020-01-06"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    counts = data["official_capture_counts"]
    assert counts["pre_open_session_captures_excluded"] == 2
    assert counts["admissible_captures"] == 1
    assert counts["total_valid_captures"] == 3
    assert counts["by_index"]["nifty500"]["pre_open_session_captures_excluded"] == 1
    assert counts["by_index"]["nifty200"]["pre_open_session_captures_excluded"] == 1
    assert counts["by_index"]["nifty200"]["same_session_after_cutoff_captures"] == 1
    excluded = data["excluded_capture_evidence"]
    assert [entry["index"] for entry in excluded] == ["nifty200", "nifty500"]
    assert excluded[0]["path"] == pre200["path"].relative_to(root).as_posix()
    assert excluded[1]["path"] == pre500["path"].relative_to(root).as_posix()
    assert all(
        entry["reason"] == "PRE_OPEN_SESSION_CAPTURE_AMBIGUOUS" for entry in excluded
    )
    rows = _session_map(out_csv)
    assert rows[("nifty500", "2020-01-06")]["state"] == UNKNOWN
    assert rows[("nifty200", "2020-01-06")]["state"] == RETRO
    assert rows[("nifty200", "2020-01-06")]["reason"] == AFTER_REASON
    assert rows[("nifty200", "2020-01-06")]["evidence_digest"] == after["body_sha256"]
    assert data["third_party"]["valid_snapshots"] == 1


@pytest.mark.parametrize(
    ("captured_at", "expected_state", "expected_reason", "expected_pre_open"),
    [
        (datetime(2020, 1, 6, 3, 44, 59, tzinfo=UTC), UNKNOWN, UNKNOWN_REASON, 1),
        (datetime(2020, 1, 6, 3, 45, 0, tzinfo=UTC), PROVEN, DIRECT_REASON, 0),
        (datetime(2020, 1, 6, 10, 0, 0, tzinfo=UTC), PROVEN, DIRECT_REASON, 0),
        (datetime(2020, 1, 6, 10, 0, 1, tzinfo=UTC), RETRO, AFTER_REASON, 0),
    ],
)
def test_v2_nifty200_0915_and_1530_boundaries(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    captured_at: datetime,
    expected_state: str,
    expected_reason: str,
    expected_pre_open: int,
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    capture = _write_v2_capture(
        root,
        index="nifty200",
        captured_at=captured_at,
        symbols=_symbols(200, start=5000),
    )
    _write_sessions(sessions, ["2020-01-06"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    assert (
        data["official_capture_counts"]["pre_open_session_captures_excluded"]
        == expected_pre_open
    )
    row = _session_map(out_csv)[("nifty200", "2020-01-06")]
    assert row["state"] == expected_state
    assert row["reason"] == expected_reason
    if expected_pre_open:
        assert (
            data["excluded_capture_evidence"][0]["path"]
            == capture["path"].relative_to(root).as_posix()
        )
        assert data["excluded_capture_evidence"][0]["index"] == "nifty200"


def test_nifty200_notice_reflection_required_and_index_isolated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A Nifty 500 notice does not constrain a Nifty 200 capture.
    root, notices, sessions = _fixture(tmp_path / "isolated")
    _write_notices(
        notices,
        [
            _notice_row(
                index="nifty500",
                state_change="remove",
                symbol="S0499",
                effective="2020-01-06",
            )
        ],
    )
    _write_v2_capture(
        root,
        index="nifty200",
        captured_at=datetime(2020, 1, 6, 4, 30, tzinfo=UTC),
        symbols=_symbols(200, start=5000),
    )
    _write_sessions(sessions, ["2020-01-06"])
    out_json = tmp_path / "isolated" / "out.json"
    out_csv = tmp_path / "isolated" / "out.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    rows = _session_map(out_csv)
    assert rows[("nifty200", "2020-01-06")]["state"] == PROVEN
    assert rows[("nifty200", "2020-01-06")]["reason"] == DIRECT_REASON
    assert rows[("nifty500", "2020-01-06")]["state"] == UNKNOWN

    # Reflecting the Nifty 200 effective notice is direct proof.
    reflected_root, reflected_notices, reflected_sessions = _fixture(
        tmp_path / "reflected"
    )
    _write_notices(
        reflected_notices,
        [
            _notice_row(
                index="nifty200",
                state_change="remove",
                symbol="S5199",
                effective="2020-01-06",
            ),
            _notice_row(
                index="nifty200",
                state_change="add",
                symbol="NEW200",
                effective="2020-01-06",
            ),
        ],
    )
    reflected_body = _v2_roster_bytes(_symbols(199, start=5000) + ["NEW200"])
    _write_v2_capture(
        reflected_root,
        index="nifty200",
        captured_at=datetime(2020, 1, 6, 4, 30, tzinfo=UTC),
        raw_bytes_override=reflected_body,
    )
    _write_sessions(reflected_sessions, ["2020-01-06"])
    reflected_csv = tmp_path / "reflected" / "out.csv"
    code2, _, err2 = _run(
        _args(
            reflected_root,
            reflected_notices,
            reflected_sessions,
            tmp_path / "reflected" / "out.json",
            output_csv=reflected_csv,
        ),
        capsys,
    )
    assert code2 == 0 and err2 == ""
    assert _session_map(reflected_csv)[("nifty200", "2020-01-06")]["state"] == PROVEN

    # Missing an effective Nifty 200 add quarantines the capture sanitized.
    bad_root, bad_notices, bad_sessions = _fixture(tmp_path / "bad_notice")
    _write_notices(
        bad_notices,
        [
            _notice_row(
                index="nifty200",
                state_change="add",
                symbol="NEW200",
                effective="2020-01-06",
            )
        ],
    )
    bad_capture = _write_v2_capture(
        bad_root,
        index="nifty200",
        captured_at=datetime(2020, 1, 6, 4, 30, tzinfo=UTC),
        symbols=_symbols(200, start=5000),
    )
    _write_sessions(bad_sessions, ["2020-01-06"])
    bad_json = tmp_path / "bad_notice" / "out.json"
    bad_csv = tmp_path / "bad_notice" / "out.csv"
    code3, out3, err3 = _run(
        _args(bad_root, bad_notices, bad_sessions, bad_json, output_csv=bad_csv),
        capsys,
    )
    assert code3 == 0 and err3 == ""
    assert out3.startswith("status=ok ")
    assert "NEW200" not in out3
    data3 = _read_output(bad_json)
    counts3 = data3["official_capture_counts"]
    assert counts3["contradiction_excluded_captures"] == 1
    assert counts3["by_index"]["nifty200"]["contradiction_excluded_captures"] == 1
    assert counts3["admissible_captures"] == 0
    assert data3["excluded_capture_evidence"] == [
        {
            "index": "nifty200",
            "path": bad_capture["path"].relative_to(bad_root).as_posix(),
            "content_digest": bad_capture["body_sha256"],
            "captured_at_utc": "2020-01-06T04:30:00+00:00",
            "reason": "CAPTURE_CONTRADICTS_EFFECTIVE_NOTICE",
            "missing_add_count": 1,
            "present_remove_count": 0,
        }
    ]
    assert "NEW200" not in bad_json.read_text(encoding="utf-8")
    assert _session_map(bad_csv)[("nifty200", "2020-01-06")]["state"] == UNKNOWN


def test_nifty200_chain_cancellations_and_effective_bounds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    symbols = _symbols(200, start=5000)
    _write_v2_capture(
        root,
        index="nifty200",
        captured_at=datetime(2020, 1, 5, 4, 30, tzinfo=UTC),
        symbols=symbols,
    )
    _write_v2_capture(
        root,
        index="nifty200",
        captured_at=datetime(2020, 1, 10, 10, 30, tzinfo=UTC),
        symbols=symbols,
    )
    _write_notices(
        notices,
        [
            _notice_row(
                index="nifty200",
                state_change="remove",
                symbol="S5199",
                effective="2020-01-08",
            ),
            _notice_row(
                index="nifty200",
                state_change="cancel_remove",
                symbol="S5199",
                published="2020-01-02",
                effective="2020-01-08",
            ),
            _notice_row(
                index="nifty200",
                state_change="add",
                symbol="NEW200",
                effective="2020-01-08",
            ),
            _notice_row(
                index="nifty200",
                state_change="cancel_add",
                symbol="NEW200",
                published="2020-01-02",
                effective="2020-01-08",
            ),
        ],
    )
    _write_sessions(
        sessions,
        ["2020-01-06", "2020-01-07", "2020-01-08", "2020-01-09", "2020-01-10"],
    )
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, _, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    rows = _session_map(out_csv)
    for day in ("2020-01-06", "2020-01-07", "2020-01-08", "2020-01-09"):
        assert rows[("nifty200", day)]["state"] == PROVEN
        assert rows[("nifty200", day)]["reason"] == CHAIN_REASON
    assert data["notice_ledger"]["cancelled_by_index"] == {
        "nifty200": 2,
        "nifty500": 0,
    }
    assert (
        data["official_checkpoint_counts"]["by_index"]["nifty200"]["reconciled_pairs"]
        == 1
    )


@pytest.mark.parametrize(
    ("index", "case"),
    [
        ("nifty500", "missing_schema"),
        ("nifty500", "extra_field"),
        ("nifty500", "wrong_schema"),
        ("nifty500", "wrong_index"),
        ("nifty500", "wrong_original_host"),
        ("nifty500", "wrong_index_original"),
        ("nifty500", "original_query"),
        ("nifty500", "original_userinfo"),
        ("nifty500", "original_uppercase"),
        ("nifty500", "original_http"),
        ("nifty500", "bad_archived_host"),
        ("nifty500", "bad_archived_url"),
        ("nifty500", "bad_memento"),
        ("nifty500", "naive_captured"),
        ("nifty500", "missing_raw"),
        ("nifty500", "raw_traversal"),
        ("nifty500", "raw_filename_mismatch"),
        ("nifty500", "body_sha_shape"),
        ("nifty500", "cdx_shape"),
        ("nifty500", "cdx_mismatch"),
        ("nifty500", "official_constituents_mismatch"),
        ("nifty500", "official_constituents_bool"),
        ("nifty500", "bad_gzip"),
        ("nifty500", "roster_bad_header"),
        ("nifty500", "roster_title_wrong_index"),
        ("nifty500", "roster_non_ascii_title"),
        ("nifty500", "roster_too_many_preamble"),
        ("nifty500", "roster_interior_blank"),
        ("nifty500", "roster_duplicate_symbol"),
        ("nifty500", "roster_duplicate_isin"),
        ("nifty500", "roster_invalid_series"),
        ("nifty500", "roster_invalid_isin"),
        ("nifty500", "roster_invalid_symbol"),
        ("nifty500", "roster_empty_company"),
        ("nifty500", "roster_nifty500_494"),
        ("nifty500", "roster_nifty500_511"),
        ("nifty200", "roster_nifty200_194"),
        ("nifty200", "roster_nifty200_211"),
        ("nifty200", "roster_nifty200_wrong_title"),
    ],
)
def test_v2_receipt_validation_failures(  # noqa: C901
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    index: str,
    case: str,
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    when = datetime(2024, 1, 15, 5, 0, tzinfo=UTC)
    kwargs: dict[str, Any] = {
        "index": index,
        "captured_at": when,
    }
    post_rename: tuple[str, str] | None = None
    if case == "missing_schema":
        kwargs["omit_receipt_keys"] = {"schema"}
    elif case == "extra_field":
        kwargs["receipt_overrides"] = {"unexpected": 1}
    elif case == "wrong_schema":
        kwargs["receipt_overrides"] = {"schema": "wrong@v1"}
    elif case == "wrong_index":
        kwargs["receipt_overrides"] = {"index": "nifty200"}
    elif case == "wrong_original_host":
        kwargs["receipt_overrides"] = {
            "original": "https://example.com/IndexConstituent/ind_nifty500list.csv"
        }
    elif case == "wrong_index_original":
        kwargs["receipt_overrides"] = {"original": V2_ORIGINAL["nifty200"]}
    elif case == "original_query":
        kwargs["receipt_overrides"] = {"original": V2_ORIGINAL[index] + "?x=1"}
    elif case == "original_userinfo":
        kwargs["receipt_overrides"] = {
            "original": (
                "https://user:pass@www.niftyindices.com/"
                "IndexConstituent/ind_nifty500list.csv"
            )
        }
    elif case == "original_uppercase":
        kwargs["receipt_overrides"] = {
            "original": (
                "https://WWW.NIFTYINDICES.COM/IndexConstituent/ind_nifty500list.csv"
            )
        }
    elif case == "original_http":
        kwargs["receipt_overrides"] = {
            "original": (
                "http://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv"
            )
        }
    elif case == "bad_archived_host":
        kwargs["receipt_overrides"] = {
            "archived_url": (
                "https://web.archive.org.evil.example/web/"
                "20240115050000id_/www.niftyindices.com/"
                "IndexConstituent/ind_nifty500list.csv"
            )
        }
    elif case == "bad_archived_url":
        kwargs["receipt_overrides"] = {
            "archived_url": "https://web.archive.org/web/20240115050000id_/evil.csv"
        }
    elif case == "bad_memento":
        kwargs["receipt_overrides"] = {
            "memento_datetime": "Mon, 15 Jan 2024 05:00:01 GMT"
        }
    elif case == "naive_captured":
        kwargs["receipt_overrides"] = {"captured_at": "2024-01-15T05:00:00"}
    elif case == "missing_raw":
        kwargs["write_raw"] = False
    elif case == "raw_traversal":
        kwargs["receipt_overrides"] = {"raw_filename": "../outside.raw"}
    elif case == "raw_filename_mismatch":
        kwargs["receipt_overrides"] = {"raw_filename": "other.raw"}
    elif case == "body_sha_shape":
        kwargs["receipt_overrides"] = {"body_sha256": "not-hex"}
    elif case == "cdx_shape":
        kwargs["receipt_overrides"] = {"cdx_sha1_base32": "not-base32"}
    elif case == "cdx_mismatch":
        kwargs["receipt_overrides"] = {"cdx_sha1_base32": "A" * 32}
    elif case == "official_constituents_mismatch":
        kwargs["receipt_overrides"] = {"official_constituents": 499}
    elif case == "official_constituents_bool":
        kwargs["receipt_overrides"] = {"official_constituents": True}
    elif case == "bad_gzip":
        kwargs["raw_bytes_override"] = b"\x1f\x8bnot-a-gzip-stream"
    elif case == "roster_bad_header":
        kwargs["roster_kwargs"] = {"header": "Company,Industry,Symbol,Series,ISIN Code"}
    elif case == "roster_title_wrong_index":
        kwargs["roster_kwargs"] = {"title": "Constituents list of NIFTY 200"}
    elif case == "roster_non_ascii_title":
        kwargs["roster_kwargs"] = {
            "title": "Constituents list of NIFTY 500 \u2013 test"
        }
    elif case == "roster_too_many_preamble":
        kwargs["roster_kwargs"] = {"leading_blanks": 5}
    elif case == "roster_interior_blank":
        symbols = _symbols(500) if index == "nifty500" else _symbols(200, start=5000)
        lines = _v2_roster_bytes(symbols).decode().splitlines()
        header_index = lines.index("Company Name,Industry,Symbol,Series,ISIN Code")
        lines.insert(header_index + 2, "")
        kwargs["raw_bytes_override"] = ("\n".join(lines) + "\n").encode()
    elif case == "roster_duplicate_symbol":
        symbols = (
            _symbols(499) + ["S0000"]
            if index == "nifty500"
            else _symbols(199, start=5000) + ["S5000"]
        )
        kwargs["symbols"] = symbols
    elif case == "roster_duplicate_isin":
        symbols = _symbols(500) if index == "nifty500" else _symbols(200, start=5000)
        lines = _v2_roster_bytes(symbols).decode().splitlines()
        header_index = lines.index("Company Name,Industry,Symbol,Series,ISIN Code")
        first = lines[header_index + 1].split(",")
        second = lines[header_index + 2].split(",")
        second[4] = first[4]
        lines[header_index + 2] = ",".join(second)
        kwargs["raw_bytes_override"] = ("\n".join(lines) + "\n").encode()
    elif case == "roster_invalid_series":
        kwargs["roster_kwargs"] = {"series": "XX"}
    elif case == "roster_invalid_isin":
        symbols = _symbols(500) if index == "nifty500" else _symbols(200, start=5000)
        raw = _v2_roster_bytes(symbols).replace(b"INE00000A01", b"12E00000A01", 1)
        kwargs["raw_bytes_override"] = raw
    elif case == "roster_invalid_symbol":
        symbols = (
            _symbols(499) + ["bad-symbol"]
            if index == "nifty500"
            else _symbols(199, start=5000) + ["bad-symbol"]
        )
        kwargs["symbols"] = symbols
    elif case == "roster_empty_company":
        symbols = _symbols(500) if index == "nifty500" else _symbols(200, start=5000)
        raw = _v2_roster_bytes(symbols).replace(b"Company S0000", b"", 1)
        kwargs["raw_bytes_override"] = raw
    elif case == "roster_nifty500_494":
        kwargs["symbols"] = _symbols(494)
    elif case == "roster_nifty500_511":
        kwargs["symbols"] = _symbols(511)
    elif case == "roster_nifty200_194":
        kwargs["symbols"] = _symbols(194, start=5000)
    elif case == "roster_nifty200_211":
        kwargs["symbols"] = _symbols(211, start=5000)
    elif case == "roster_nifty200_wrong_title":
        kwargs["roster_kwargs"] = {"title": "Constituents list of CNX 500"}
    created = _write_v2_capture(root, **kwargs)
    if post_rename is not None:
        created["path"].rename(created["directory"] / post_rename)
    _write_sessions(sessions, ["2024-01-15"])
    out_json = tmp_path / "out" / "ledger.json"
    tree_before = _tree(root)
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0, case
    assert out == ""
    assert err.startswith("error: ")
    assert str(tmp_path) not in err
    assert "S0000" not in err
    assert "INE" not in err
    assert not out_json.exists()
    assert _tree(root) == tree_before


def test_v2_raw_tamper_gzip_bomb_and_orphan_files_fail_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Tampered raw bytes no longer match the receipt body digest.
    root, notices, sessions = _fixture(tmp_path / "tamper")
    created = _write_v2_capture(
        root,
        index="nifty500",
        captured_at=datetime(2024, 1, 15, 5, 0, tzinfo=UTC),
    )
    created["raw_path"].write_bytes(created["raw"] + b"tampered")
    _write_sessions(sessions, ["2024-01-15"])
    out_json = tmp_path / "tamper" / "out.json"
    code, out, err = _run(_args(root, notices, sessions, out_json), capsys)
    assert code != 0 and out == "" and err.startswith("error: ")
    assert str(tmp_path) not in err
    assert not out_json.exists()

    # Bounded gzip decode rejects a high-expansion payload.
    bomb_root, bomb_notices, bomb_sessions = _fixture(tmp_path / "bomb")
    _write_v2_capture(
        bomb_root,
        index="nifty500",
        captured_at=datetime(2024, 1, 15, 5, 0, tzinfo=UTC),
        raw_bytes_override=gzip.compress(b"A" * 2_000_000),
    )
    _write_sessions(bomb_sessions, ["2024-01-15"])
    code2, out2, err2 = _run(
        _args(bomb_root, bomb_notices, bomb_sessions, tmp_path / "bomb" / "out.json"),
        capsys,
    )
    assert code2 != 0 and out2 == "" and err2.startswith("error: ")

    # Orphan raw file in a v2 index directory fails closed.
    orphan_root, orphan_notices, orphan_sessions = _fixture(tmp_path / "orphan")
    orphan = _write_v2_capture(
        orphan_root,
        index="nifty500",
        captured_at=datetime(2024, 1, 15, 5, 0, tzinfo=UTC),
    )
    (orphan["directory"] / f"{'b' * 64}.raw").write_bytes(b"orphan")
    _write_sessions(orphan_sessions, ["2024-01-15"])
    code3, out3, err3 = _run(
        _args(
            orphan_root,
            orphan_notices,
            orphan_sessions,
            tmp_path / "orphan" / "out.json",
        ),
        capsys,
    )
    assert code3 != 0 and out3 == "" and err3.startswith("error: ")

    # Unexpected file in an index directory fails closed.
    stray_root, stray_notices, stray_sessions = _fixture(tmp_path / "stray")
    stray = _write_v2_capture(
        stray_root,
        index="nifty500",
        captured_at=datetime(2024, 1, 15, 5, 0, tzinfo=UTC),
    )
    (stray["directory"] / "notes.txt").write_text("unexpected", encoding="utf-8")
    _write_sessions(stray_sessions, ["2024-01-15"])
    code4, out4, err4 = _run(
        _args(
            stray_root,
            stray_notices,
            stray_sessions,
            tmp_path / "stray" / "out.json",
        ),
        capsys,
    )
    assert code4 != 0 and out4 == "" and err4.startswith("error: ")

    # Unexpected v2 index directory fails closed.
    unexpected_root, unexpected_notices, unexpected_sessions = _fixture(
        tmp_path / "unexpected"
    )
    (
        unexpected_root
        / "universe_snapshots"
        / "official-membership-captures-v2"
        / "nifty50"
    ).mkdir(parents=True)
    _write_sessions(unexpected_sessions, ["2024-01-15"])
    code5, out5, err5 = _run(
        _args(
            unexpected_root,
            unexpected_notices,
            unexpected_sessions,
            tmp_path / "unexpected" / "out.json",
        ),
        capsys,
    )
    assert code5 != 0 and out5 == "" and err5.startswith("error: ")

    # Two different captures at the same timestamp fail closed.
    conflict_root, conflict_notices, conflict_sessions = _fixture(tmp_path / "conflict")
    when = datetime(2024, 1, 15, 5, 0, tzinfo=UTC)
    _write_v2_capture(
        conflict_root,
        index="nifty500",
        captured_at=when,
        symbols=_symbols(500),
    )
    _write_v2_capture(
        conflict_root,
        index="nifty500",
        captured_at=when,
        symbols=_symbols(499) + ["OTHER"],
    )
    _write_sessions(conflict_sessions, ["2024-01-15"])
    code6, out6, err6 = _run(
        _args(
            conflict_root,
            conflict_notices,
            conflict_sessions,
            tmp_path / "conflict" / "out.json",
        ),
        capsys,
    )
    assert code6 != 0 and out6 == "" and err6.startswith("error: ")


def test_v2_accepts_legacy_preamble_bom_crlf_gzip_and_nifty200_201_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    when = datetime(2024, 1, 15, 4, 30, tzinfo=UTC)
    _write_v2_capture(
        root,
        index="nifty500",
        captured_at=when,
        symbols=_symbols(500),
        gzip_body=True,
        roster_kwargs={
            "title": "Constituents list of S&P CNX 500",
            "leading_blanks": 1,
            "trailing_blanks": 2,
            "newline": "\r\n",
            "bom": True,
        },
    )
    _write_v2_capture(
        root,
        index="nifty200",
        captured_at=when,
        symbols=_symbols(201, start=6000),
        roster_kwargs={
            "title": "Constituents list of NIFTY 200",
            "trailing_blanks": 1,
        },
    )
    _write_sessions(sessions, ["2024-01-15"])
    out_json = tmp_path / "out" / "ledger.json"
    out_csv = tmp_path / "out" / "ledger.csv"
    code, out, err = _run(
        _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
    )
    assert code == 0 and err == ""
    data = _read_output(out_json)
    rows = _session_map(out_csv)
    assert rows[("nifty500", "2024-01-15")]["state"] == PROVEN
    assert rows[("nifty200", "2024-01-15")]["state"] == PROVEN
    assert data["official_capture_counts"]["v2_receipts_validated"] == 2
    entries = {
        entry["index"]: entry for entry in data["recovery_capture_digests"]["entries"]
    }
    assert entries["nifty500"]["official_constituents"] == 500
    assert entries["nifty200"]["official_constituents"] == 201
    for payload in (
        out,
        out_json.read_text(encoding="utf-8"),
        out_csv.read_text(encoding="utf-8"),
    ):
        assert str(tmp_path) not in payload
        assert "S0000" not in payload
        assert "T6000" not in payload
        assert "INE" not in payload


def test_v2_output_determinism_manifest_sanitization_and_containment(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, notices, sessions = _fixture(tmp_path)
    when = datetime(2020, 1, 6, 4, 30, tzinfo=UTC)
    v500 = _write_v2_capture(
        root,
        index="nifty500",
        captured_at=when,
        symbols=_symbols(500),
    )
    v200 = _write_v2_capture(
        root,
        index="nifty200",
        captured_at=when,
        symbols=_symbols(200, start=5000),
    )
    _write_sessions(sessions, ["2020-01-06"])
    tree_before = _tree(root)
    outputs: list[tuple[bytes, bytes]] = []
    for suffix in ("1", "2"):
        out_json = tmp_path / "out" / f"ledger{suffix}.json"
        out_csv = tmp_path / "out" / f"ledger{suffix}.csv"
        code, out, err = _run(
            _args(root, notices, sessions, out_json, output_csv=out_csv), capsys
        )
        assert code == 0 and err == ""
        assert str(tmp_path) not in out
        assert "S0000" not in out
        assert "T5000" not in out
        outputs.append((out_json.read_bytes(), out_csv.read_bytes()))
    assert outputs[0] == outputs[1]
    assert outputs[0][0].endswith(b"\n")
    assert b"\r\n" not in outputs[0][0]
    assert outputs[0][1].endswith(b"\n")
    assert b"\r\n" not in outputs[0][1]
    data = json.loads(outputs[0][0])
    assert data["schema"] == SCHEMA
    assert list(data) == sorted(data)
    assert data["inputs"]["evidence_manifest_file_count"] == 4
    assert len(data["inputs"]["evidence_manifest_sha256"]) == 64
    assert data["recovery_capture_digests"]["count"] == 2
    entries = data["recovery_capture_digests"]["entries"]
    assert [entry["path"] for entry in entries] == [
        v200["path"].relative_to(root).as_posix(),
        v500["path"].relative_to(root).as_posix(),
    ]
    assert _tree(root) == tree_before
    for family in ("recovery_capture_digests",):
        text = json.dumps(data[family], sort_keys=True)
        assert str(tmp_path) not in text
        assert "S0000" not in text
        assert "T5000" not in text
        assert "INE" not in text
    inside = root / "out.json"
    code, out, err = _run(_args(root, notices, sessions, inside), capsys)
    assert code != 0 and out == "" and err.startswith("error: ")
    assert not inside.exists()
    assert _tree(root) == tree_before
