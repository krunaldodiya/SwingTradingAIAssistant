"""Synthetic, network-free tests for official membership capture recovery."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import stat
from datetime import UTC, datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from swing_trading_ai_assistant.market_data.http import (
    DEFAULT_USER_AGENT,
    HttpResponse,
    HttpResponseBodyTooLarge,
    HttpResponseHeaders,
    HttpTransportError,
    ProviderErrorCategory,
)

IST = timezone(timedelta(hours=5, minutes=30))
RECEIPT_SCHEMA = "official-membership-capture@v1"
SUMMARY_SCHEMA = "official-membership-capture-recovery@v1"
RECEIPT_KEYS = {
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
NIFTY500_ORIGINS = {
    ("niftyindices.com", "/IndexConstituent/ind_nifty500list.csv"),
    ("www.niftyindices.com", "/IndexConstituent/ind_nifty500list.csv"),
    ("nseindia.com", "/content/indices/ind_cnx500list.csv"),
    ("nseindia.com", "/content/indices/ind_nifty500list.csv"),
    ("www.nseindia.com", "/content/indices/ind_cnx500list.csv"),
    ("www.nseindia.com", "/content/indices/ind_nifty500list.csv"),
    ("archives.nseindia.com", "/content/indices/ind_cnx500list.csv"),
    ("archives.nseindia.com", "/content/indices/ind_nifty500list.csv"),
    ("nsearchives.nseindia.com", "/content/indices/ind_cnx500list.csv"),
    ("nsearchives.nseindia.com", "/content/indices/ind_nifty500list.csv"),
}
NIFTY200_ORIGINS = {
    ("niftyindices.com", "/IndexConstituent/ind_nifty200list.csv"),
    ("www.niftyindices.com", "/IndexConstituent/ind_nifty200list.csv"),
    ("nseindia.com", "/content/indices/ind_nifty200list.csv"),
    ("www.nseindia.com", "/content/indices/ind_nifty200list.csv"),
    ("archives.nseindia.com", "/content/indices/ind_nifty200list.csv"),
    ("nsearchives.nseindia.com", "/content/indices/ind_nifty200list.csv"),
}
NIFTY500_ORIGINAL = "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv"
NIFTY200_ORIGINAL = "https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv"
CDX_HEADER = [
    "urlkey",
    "timestamp",
    "original",
    "mimetype",
    "statuscode",
    "digest",
    "length",
]


def _module() -> Any:
    import historical_membership_recovery as recovery  # noqa: PLC0415

    return recovery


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


def _symbols(count: int, prefix: str = "S") -> list[str]:
    return [f"{prefix}{index:04d}" for index in range(count)]


def _roster_body(
    symbols: list[str],
    *,
    series: str = "EQ",
    header: str = "Company Name,Industry,Symbol,Series,ISIN Code",
    title: str | None = None,
    leading_blanks: int = 0,
    trailing_blanks: int = 0,
    newline: str = "\n",
    bom: bool = False,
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
    text = newline.join(lines) + newline
    payload = text.encode("utf-8")
    return (b"\xef\xbb\xbf" + payload) if bom else payload


def _cdx_row(
    stamp: str,
    original: str,
    digest: str,
    *,
    statuscode: str = "200",
    urlkey: str = "com,example)/index.csv",
    mimetype: str = "text/csv",
    length: str = "100",
) -> list[str]:
    return [urlkey, stamp, original, mimetype, statuscode, digest, length]


def _cdx_body(rows: list[list[str]]) -> bytes:
    return json.dumps([CDX_HEADER, *rows]).encode("utf-8")


def _response(
    status: int = 200,
    body: bytes = b"",
    headers: list[tuple[str, str]] | None = None,
) -> HttpResponse:
    return HttpResponse(
        status_code=status,
        body=body,
        headers=HttpResponseHeaders.from_items(headers or []),
    )


class FakeTransport:
    def __init__(self, handler: Any) -> None:
        self.handler = handler
        self.requests: list[tuple[str, dict[str, str]]] = []

    def get(self, url: str, headers: dict[str, str]) -> HttpResponse:
        self.requests.append((url, dict(headers)))
        result = self.handler(url, dict(headers))
        if isinstance(result, Exception):
            raise result
        return result


def _capture_parts(raw: bytes, stamp: str) -> tuple[datetime, str, str, str]:
    captured = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    cdx = base64.b32encode(hashlib.sha1(raw, usedforsecurity=False).digest()).decode()
    sha = hashlib.sha256(raw).hexdigest()
    memento = format_datetime(captured, usegmt=True)
    return captured, cdx, sha, memento


def _replay_url(stamp: str, original: str) -> str:
    locator = original.split("://", 1)[1]
    return f"https://web.archive.org/web/{stamp}id_/{locator}"


def _handler(
    *,
    cdx_by_target: dict[str, bytes | HttpResponse],
    replays: dict[str, HttpResponse | Exception],
    cdx_targets: list[str] | None = None,
) -> Any:
    def handle(url: str, _headers: dict[str, str]) -> HttpResponse | Exception:
        parsed = urlsplit(url)
        if parsed.netloc == "web.archive.org" and parsed.path.startswith(
            "/cdx/search/cdx"
        ):
            target = parse_qs(parsed.query)["url"][0]
            if cdx_targets is not None:
                cdx_targets.append(target)
            response = cdx_by_target.get(target)
            if response is None:
                return _response(200, b"[]")
            if isinstance(response, (HttpResponse, Exception)):
                return response
            return _response(200, response)
        if parsed.netloc == "web.archive.org" and parsed.path.startswith("/web/"):
            response = replays.get(url)
            if response is None:
                return _response(404, b"missing")
            return response
        return _response(404, b"unexpected")

    return handle


def _args(
    root: Path,
    *,
    indexes: list[str] | None = None,
    as_of: str = "2026-12-25",
    output_json: Path | None = None,
) -> list[str]:
    args = ["recover", "--data-root", str(root)]
    for index in indexes or ["nifty500", "nifty200"]:
        args.extend(["--index", index])
    args.extend(["--as-of", as_of])
    if output_json is not None:
        args.extend(["--output-json", str(output_json)])
    return args


def _run(
    args: list[str],
    capsys: pytest.CaptureFixture[str],
    transport: FakeTransport | None = None,
) -> tuple[int, str, str]:
    recovery = _module()
    code = recovery.main(args, transport=transport)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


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


def _write(path: Path, payload: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


def _receipt_path(root: Path, index: str, stamp: str, sha: str) -> Path:
    return (
        root
        / "universe_snapshots"
        / "official-membership-captures-v2"
        / index
        / f"{stamp}-{sha}.json"
    )


def _raw_path(root: Path, index: str, sha: str) -> Path:
    return (
        root
        / "universe_snapshots"
        / "official-membership-captures-v2"
        / index
        / f"{sha}.raw"
    )


# ---------------------------------------------------------------------------
# CLI and URL allowlist
# ---------------------------------------------------------------------------


def test_cli_requires_explicit_recover_and_sanitizes_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    recovery = _module()
    root = tmp_path / "data"
    root.mkdir()
    for argv in (
        [],
        ["recover"],
        ["unknown", "--data-root", str(root)],
        [
            "recover",
            "--data-root",
            str(root),
            "--index",
            "nifty50",
            "--as-of",
            "2026-12-25",
        ],
        [
            "recover",
            "--data-root",
            str(root),
            "--index",
            "nifty500",
            "--as-of",
            "2026-1-1",
        ],
        [
            "recover",
            "--data-root",
            str(root),
            "--index",
            "nifty500",
            "--as-of",
            "2008-12-31",
        ],
        [
            "recover",
            "--data-root",
            str(tmp_path / "missing"),
            "--index",
            "nifty500",
            "--as-of",
            "2026-12-25",
        ],
    ):
        code = recovery.main(argv)
        captured = capsys.readouterr()
        assert code != 0
        assert captured.out == ""
        assert captured.err.startswith("error: ")
        assert captured.err.count("\n") == 1
        assert str(tmp_path) not in captured.err
        assert "Traceback" not in captured.err


def test_recovery_rejects_output_json_inside_data_root(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    (root / "universe_snapshots").mkdir(parents=True)
    transport = FakeTransport(_handler(cdx_by_target={}, replays={}))
    inside = root / "out.json"
    code, out, err = _run(_args(root, output_json=inside), capsys, transport=transport)
    assert code != 0
    assert out == ""
    assert err.startswith("error: ")
    assert not inside.exists()
    assert transport.requests == []


@pytest.mark.parametrize(
    ("url", "index", "expected"),
    [
        (
            "http://NIFTYINDICES.COM/IndexConstituent/ind_nifty500list.csv",
            "nifty500",
            "https://niftyindices.com/IndexConstituent/ind_nifty500list.csv",
        ),
        (
            "https://www.niftyindices.com:443/IndexConstituent/ind_nifty500list.csv",
            "nifty500",
            "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
        ),
        (
            "http://www.nseindia.com:80/content/indices/ind_cnx500list.csv",
            "nifty500",
            "https://www.nseindia.com/content/indices/ind_cnx500list.csv",
        ),
        (
            "https://nseindia.com:443/content/indices/ind_nifty500list.csv",
            "nifty500",
            "https://nseindia.com/content/indices/ind_nifty500list.csv",
        ),
        (
            "https://archives.nseindia.com/content/indices/ind_cnx500list.csv",
            "nifty500",
            "https://archives.nseindia.com/content/indices/ind_cnx500list.csv",
        ),
        (
            "http://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
            "nifty500",
            "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
        ),
        (
            "https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv",
            "nifty200",
            "https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv",
        ),
        (
            "http://nseindia.com:80/content/indices/ind_nifty200list.csv",
            "nifty200",
            "https://nseindia.com/content/indices/ind_nifty200list.csv",
        ),
        (
            "https://archives.nseindia.com/content/indices/ind_nifty200list.csv",
            "nifty200",
            "https://archives.nseindia.com/content/indices/ind_nifty200list.csv",
        ),
        (
            "https://nsearchives.nseindia.com:443/content/indices/ind_nifty200list.csv",
            "nifty200",
            "https://nsearchives.nseindia.com/content/indices/ind_nifty200list.csv",
        ),
    ],
)
def test_allowlist_normalizes_scheme_host_and_default_ports(
    url: str, index: str, expected: str
) -> None:
    recovery = _module()
    assert recovery.normalize_official_url(url, index) == expected


@pytest.mark.parametrize(
    ("url", "index"),
    [
        (
            "ftp://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
            "nifty500",
        ),
        ("javascript:alert(1)", "nifty500"),
        (
            "https://niftyindices.com.evil.example/IndexConstituent/ind_nifty500list.csv",
            "nifty500",
        ),
        (
            "https://evil-niftyindices.com/IndexConstituent/ind_nifty500list.csv",
            "nifty500",
        ),
        (
            "https://www.niftyindices.com.attacker.test/IndexConstituent/ind_nifty500list.csv",
            "nifty500",
        ),
        ("https://nseindia.co/content/indices/ind_nifty500list.csv", "nifty500"),
        (
            "https://user:pass@www.nseindia.com/content/indices/ind_nifty500list.csv",
            "nifty500",
        ),
        (
            "https://www.nseindia.com@evil.example/content/indices/ind_nifty500list.csv",
            "nifty500",
        ),
        (
            "https://www.nseindia.com/content/indices/ind_nifty500list.csv?x=1",
            "nifty500",
        ),
        ("https://www.nseindia.com/content/indices/ind_nifty500list.csv#x", "nifty500"),
        ("https://www.nseindia.com/content/indices/ind_nifty500list.csv?", "nifty500"),
        ("https://www.nseindia.com/content/indices/ind_nifty500list.csv#", "nifty500"),
        (
            "https://www.nseindia.com:8080/content/indices/ind_nifty500list.csv",
            "nifty500",
        ),
        (
            "https://www.nseindia.com/content/indices/../indices/ind_nifty500list.csv",
            "nifty500",
        ),
        ("https://www.nseindia.com/content/indices/ind_nifty500list.csv/", "nifty500"),
        ("https://www.nseindia.com/Content/Indices/ind_nifty500list.csv", "nifty500"),
        ("https://www.nseindia.com/content/indices/ind_nifty200list.csv", "nifty500"),
        (
            "https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv",
            "nifty500",
        ),
        ("https://www.nseindia.com/content/indices/ind_cnx500list.csv", "nifty200"),
        (
            "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
            "nifty200",
        ),
        ("https://nseindia.com/", "nifty500"),
        ("//www.nseindia.com/content/indices/ind_nifty500list.csv", "nifty500"),
        (" https://www.nseindia.com/content/indices/ind_nifty500list.csv", "nifty500"),
        ("https://www.nseindia.com/content/indices/ind_nifty500list.csv ", "nifty500"),
        (
            "https://www.nseindia.com/content/indices/ind_nifty500list.csv\x00",
            "nifty500",
        ),
    ],
)
def test_allowlist_rejects_lookalikes_userinfo_query_fragment_and_ports(
    url: str, index: str
) -> None:
    recovery = _module()
    assert recovery.normalize_official_url(url, index) is None


# ---------------------------------------------------------------------------
# Recovery success, bounds, idempotence, atomic writes, summary
# ---------------------------------------------------------------------------


def _success_fixture(
    *,
    nifty500_raw: bytes | None = None,
    nifty200_raw: bytes | None = None,
    nifty500_stamp: str = "20100105090000",
    nifty200_stamp: str = "20170105090000",
) -> dict[str, Any]:
    raw500 = nifty500_raw or _roster_body(
        _symbols(500),
        title="Constituents list of S&P CNX 500",
        leading_blanks=1,
        trailing_blanks=2,
        newline="\r\n",
        bom=True,
    )
    raw200 = nifty200_raw or gzip.compress(
        _roster_body(
            _symbols(201, "T"),
            title="Constituents list of NIFTY 200",
            trailing_blanks=1,
        )
    )
    _, cdx500, sha500, memento500 = _capture_parts(raw500, nifty500_stamp)
    _, cdx200, sha200, memento200 = _capture_parts(raw200, nifty200_stamp)
    original_variant = (
        "http://WWW.NIFTYINDICES.COM:80/IndexConstituent/ind_nifty500list.csv"
    )
    cdx_by_target: dict[str, bytes | HttpResponse] = {
        "niftyindices.com/IndexConstituent/ind_nifty500list.csv": _cdx_body(
            [
                _cdx_row(nifty500_stamp, original_variant, cdx500),
                _cdx_row(nifty500_stamp, NIFTY500_ORIGINAL, cdx500),
            ]
        ),
        "www.niftyindices.com/IndexConstituent/ind_nifty500list.csv": _cdx_body(
            [_cdx_row(nifty500_stamp, NIFTY500_ORIGINAL, cdx500)]
        ),
        "www.niftyindices.com/IndexConstituent/ind_nifty200list.csv": _cdx_body(
            [_cdx_row(nifty200_stamp, NIFTY200_ORIGINAL, cdx200)]
        ),
    }
    replay500 = _replay_url(nifty500_stamp, NIFTY500_ORIGINAL)
    replay200 = _replay_url(nifty200_stamp, NIFTY200_ORIGINAL)
    replays: dict[str, HttpResponse | Exception] = {
        replay500: _response(
            200,
            raw500,
            [("Memento-Datetime", memento500), ("Content-Type", "text/csv")],
        ),
        replay200: _response(
            200,
            raw200,
            [("Memento-Datetime", memento200), ("Content-Type", "text/csv")],
        ),
    }
    return {
        "raw500": raw500,
        "raw200": raw200,
        "cdx500": cdx500,
        "cdx200": cdx200,
        "sha500": sha500,
        "sha200": sha200,
        "memento500": memento500,
        "memento200": memento200,
        "stamp500": nifty500_stamp,
        "stamp200": nifty200_stamp,
        "replay500": replay500,
        "replay200": replay200,
        "cdx_by_target": cdx_by_target,
        "replays": replays,
    }


def test_recovery_success_writes_only_v2_subtree_and_deterministic_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fixture = _success_fixture()
    root = tmp_path / "data"
    legacy = root / "universe_snapshots" / "official-nifty500-archive"
    legacy.mkdir(parents=True)
    (legacy / "old.txt").write_text("legacy-evidence", encoding="utf-8")
    (root / "keep.txt").write_text("keep", encoding="utf-8")
    legacy_before = _tree(legacy)
    keep_before = (
        (root / "keep.txt").read_bytes(),
        (root / "keep.txt").stat().st_mtime_ns,
    )
    cdx_targets: list[str] = []
    transport = FakeTransport(
        _handler(
            cdx_by_target=fixture["cdx_by_target"],
            replays=fixture["replays"],
            cdx_targets=cdx_targets,
        )
    )
    out_json = tmp_path / "out" / "summary.json"
    code, out, err = _run(
        _args(root, output_json=out_json), capsys, transport=transport
    )
    assert code == 0, err
    assert err == ""
    summary = json.loads(out)
    assert summary["schema"] == SUMMARY_SCHEMA
    assert summary["as_of"] == "2026-12-25"
    assert summary == json.loads(out_json.read_text(encoding="utf-8"))
    assert summary["totals"]["captures_written"] == 2
    assert summary["totals"]["failed_candidates"] == 0
    assert summary["totals"]["skipped_existing"] == 0
    assert summary["indexes"]["nifty500"]["captures_written"] == 1
    assert summary["indexes"]["nifty200"]["captures_written"] == 1
    assert summary["indexes"]["nifty500"]["recovery_capture_digests"] == [
        {
            "body_sha256": fixture["sha500"],
            "captured_at": "2010-01-05T09:00:00+00:00",
            "cdx_sha1_base32": fixture["cdx500"],
            "official_constituents": 500,
        }
    ]
    assert summary["indexes"]["nifty200"]["recovery_capture_digests"] == [
        {
            "body_sha256": fixture["sha200"],
            "captured_at": "2017-01-05T09:00:00+00:00",
            "cdx_sha1_base32": fixture["cdx200"],
            "official_constituents": 201,
        }
    ]
    # Sanitized summary: no raw constituents, ISINs, paths, or credentials.
    for payload in (out, out_json.read_text(encoding="utf-8")):
        assert str(tmp_path) not in payload
        assert "/home/" not in payload
        assert "S0000" not in payload
        assert "T0000" not in payload
        assert "INE" not in payload
        assert "Company" not in payload
    # Every allowlisted origin was queried with bounded CDX parameters.
    expected_targets = {
        f"{host}{path}" for host, path in NIFTY500_ORIGINS | NIFTY200_ORIGINS
    }
    assert set(cdx_targets) == expected_targets
    assert len(cdx_targets) == 16
    cdx_requests = [
        urlsplit(url)
        for url, _ in transport.requests
        if urlsplit(url).path.startswith("/cdx/search/cdx")
    ]
    assert len(cdx_requests) == 16
    for parsed in cdx_requests:
        query = parse_qs(parsed.query)
        assert query["from"] == ["20090101"]
        assert query["to"] == ["20261225"]
        assert query["output"] == ["json"]
        assert query["filter"] == ["statuscode:200"]
        assert query["collapse"] == ["digest"]
        assert 1 <= int(query["limit"][0]) <= 500
    for _, headers in transport.requests:
        assert set(headers) == {"User-Agent", "Accept"}
        assert headers["User-Agent"] == DEFAULT_USER_AGENT
        assert headers["Accept"]
    # Dedupe across scheme/host/port and origins: exactly one replay per index.
    replay_requests = [
        url
        for url, _ in transport.requests
        if urlsplit(url).netloc == "web.archive.org"
        and not urlsplit(url).path.startswith("/cdx/")
    ]
    assert sorted(replay_requests) == sorted(
        [fixture["replay500"], fixture["replay200"]]
    )
    assert summary["indexes"]["nifty500"]["cdx_rows_valid"] == 3
    assert summary["indexes"]["nifty500"]["duplicates_collapsed"] == 2
    assert summary["indexes"]["nifty500"]["candidates_discovered"] == 1
    # Exact v2 receipt schema and raw bytes.
    for index, fixture_key, raw_key, original, count, captured in (
        (
            "nifty500",
            "500",
            "raw500",
            NIFTY500_ORIGINAL,
            500,
            "2010-01-05T09:00:00+00:00",
        ),
        (
            "nifty200",
            "200",
            "raw200",
            NIFTY200_ORIGINAL,
            201,
            "2017-01-05T09:00:00+00:00",
        ),
    ):
        sha = fixture[f"sha{fixture_key}"]
        stamp = fixture[f"stamp{fixture_key}"]
        receipt_path = _receipt_path(root, index, stamp, sha)
        raw_path = _raw_path(root, index, sha)
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        assert set(receipt) == RECEIPT_KEYS
        assert receipt == {
            "schema": RECEIPT_SCHEMA,
            "index": index,
            "original": original,
            "archived_url": _replay_url(stamp, original),
            "captured_at": captured,
            "cdx_sha1_base32": fixture[f"cdx{fixture_key}"],
            "memento_datetime": fixture[f"memento{fixture_key}"],
            "body_sha256": sha,
            "raw_filename": f"{sha}.raw",
            "official_constituents": count,
        }
        assert raw_path.read_bytes() == fixture[raw_key]
        assert stat.S_IMODE(receipt_path.stat().st_mode) == 0o644
        assert stat.S_IMODE(raw_path.stat().st_mode) == 0o644
    # Existing non-target dirs/files untouched and no other new paths.
    assert _tree(legacy) == legacy_before
    assert (
        (root / "keep.txt").read_bytes(),
        (root / "keep.txt").stat().st_mtime_ns,
    ) == keep_before
    v2_root = root / "universe_snapshots" / "official-membership-captures-v2"
    expected_files = {
        (v2_root / "nifty500" / f"{fixture['stamp500']}-{fixture['sha500']}.json"),
        (v2_root / "nifty500" / f"{fixture['sha500']}.raw"),
        (v2_root / "nifty200" / f"{fixture['stamp200']}-{fixture['sha200']}.json"),
        (v2_root / "nifty200" / f"{fixture['sha200']}.raw"),
    }
    actual_v2_files = {path for path in v2_root.rglob("*") if path.is_file()}
    assert actual_v2_files == expected_files
    # Second identical run is idempotent: no replay, no writes, mtimes preserved.
    tree_before_second = _tree(root)
    second_out = tmp_path / "out" / "summary2.json"
    second_transport = FakeTransport(
        _handler(
            cdx_by_target=fixture["cdx_by_target"],
            replays={},
        )
    )
    code2, out2, err2 = _run(
        _args(root, output_json=second_out),
        capsys,
        transport=second_transport,
    )
    assert code2 == 0, err2
    assert err2 == ""
    summary2 = json.loads(out2)
    assert summary2["indexes"]["nifty500"]["skipped_existing"] == 1
    assert summary2["indexes"]["nifty200"]["skipped_existing"] == 1
    assert summary2["totals"]["captures_written"] == 0
    assert summary2["totals"]["replay_attempted"] == 0
    replay_requests2 = [
        url
        for url, _ in second_transport.requests
        if urlsplit(url).netloc == "web.archive.org"
        and not urlsplit(url).path.startswith("/cdx/")
    ]
    assert replay_requests2 == []
    assert _tree(root) == tree_before_second


def test_recovery_skips_existing_old_archive_receipt(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    old_dir = root / "universe_snapshots" / "official-nifty500-archive"
    old_dir.mkdir(parents=True)
    stamp = "20100105090000"
    raw = _roster_body(_symbols(500), title="Constituents list of S&P CNX 500")
    _, cdx, sha, _ = _capture_parts(raw, stamp)
    old_receipt = {
        "original": NIFTY500_ORIGINAL,
        "archived_url": _replay_url(stamp, NIFTY500_ORIGINAL),
        "captured_at": "2010-01-05T09:00:00+00:00",
        "cdx_sha1_base32": cdx,
        "memento_datetime": "Tue, 05 Jan 2010 09:00:00 GMT",
        "body_sha256": sha,
        "raw_filename": f"{sha}.raw",
        "official_constituents": 500,
    }
    old_receipt_path = old_dir / f"{stamp}-{sha}.json"
    old_receipt_path.write_text(json.dumps(old_receipt), encoding="utf-8")
    (old_dir / f"{sha}.raw").write_bytes(raw)
    old_before = _tree(old_dir)
    fixture = _success_fixture(nifty500_stamp="20200105090000")
    fixture["cdx_by_target"][
        "niftyindices.com/IndexConstituent/ind_nifty500list.csv"
    ] = _cdx_body(
        [
            _cdx_row(stamp, NIFTY500_ORIGINAL, cdx),
            _cdx_row(
                "20200105090000",
                NIFTY500_ORIGINAL,
                fixture["cdx500"],
            ),
        ]
    )
    transport = FakeTransport(
        _handler(
            cdx_by_target=fixture["cdx_by_target"],
            replays=fixture["replays"],
        )
    )
    out_json = tmp_path / "out" / "summary.json"
    code, out, err = _run(
        _args(root, indexes=["nifty500"], output_json=out_json),
        capsys,
        transport=transport,
    )
    assert code == 0, err
    summary = json.loads(out)
    assert summary["indexes"]["nifty500"]["skipped_existing"] == 1
    assert summary["indexes"]["nifty500"]["replay_attempted"] == 1
    assert summary["indexes"]["nifty500"]["captures_written"] == 1
    assert summary["indexes"]["nifty200"]["origins_queried"] == 0
    assert _tree(old_dir) == old_before
    v2_root = root / "universe_snapshots" / "official-membership-captures-v2"
    written = sorted(
        path.relative_to(v2_root).as_posix()
        for path in v2_root.rglob("*")
        if path.is_file()
    )
    assert not any(stamp in path for path in written)
    assert any("20200105090000-" in path for path in written)
    assert len(written) == 2


def test_recovery_failed_replay_is_counted_sanitized_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    stamp = "20200105090000"
    csv = _roster_body(_symbols(500), title="Constituents list of S&P CNX 500")
    captured, cdx, _, memento = _capture_parts(csv, stamp)
    original = NIFTY500_ORIGINAL
    replay = _replay_url(stamp, original)
    cases: dict[str, tuple[HttpResponse | Exception, str]] = {
        "http_status": (
            _response(500, b"secret company S0000"),
            "replay_http_status",
        ),
        "request_failed": (
            HttpTransportError(ProviderErrorCategory.NETWORK),
            "replay_request_failed",
        ),
        "response_too_large": (
            HttpResponseBodyTooLarge("too large"),
            "replay_response_too_large",
        ),
        "body_too_large": (
            _response(
                200,
                b"x" * 1_000_001,
                [("Memento-Datetime", memento)],
            ),
            "replay_body_too_large",
        ),
        "memento_missing": (_response(200, csv), "replay_memento_missing"),
        "memento_duplicate": (
            _response(
                200,
                csv,
                [("Memento-Datetime", memento), ("Memento-Datetime", memento)],
            ),
            "replay_memento_invalid",
        ),
        "memento_invalid": (
            _response(200, csv, [("Memento-Datetime", "not-a-date")]),
            "replay_memento_invalid",
        ),
        "memento_mismatch": (
            _response(
                200,
                csv,
                [
                    (
                        "Memento-Datetime",
                        format_datetime(captured + timedelta(seconds=1), usegmt=True),
                    )
                ],
            ),
            "replay_memento_mismatch",
        ),
        "cdx_mismatch": (
            _response(
                200,
                csv + b"\n",
                [("Memento-Datetime", memento)],
            ),
            "replay_cdx_mismatch",
        ),
        "gzip_invalid": (
            _response(
                200,
                b"\x1f\x8bnot-a-gzip-stream",
                [("Memento-Datetime", memento)],
            ),
            "replay_gzip_invalid",
        ),
        "gzip_bomb": (
            _response(
                200,
                gzip.compress(b"A" * 2_000_000),
                [("Memento-Datetime", memento)],
            ),
            "replay_body_too_large",
        ),
        "roster_invalid": (
            _response(
                200,
                _roster_body(_symbols(500), title="Constituents list of NIFTY 200"),
                [("Memento-Datetime", memento)],
            ),
            "replay_roster_invalid",
        ),
    }
    for name, (replay_response, expected_reason) in cases.items():
        case_dir = tmp_path / name
        case_root = case_dir / "data"
        case_root.mkdir(parents=True)
        raw = replay_response.body if isinstance(replay_response, HttpResponse) else csv
        # Ensure CDX digest matches the replayed raw bytes except for the
        # deliberate cdx_mismatch case.
        row_digest = (
            cdx
            if name == "cdx_mismatch"
            else base64.b32encode(
                hashlib.sha1(raw, usedforsecurity=False).digest()
            ).decode()
        )
        transport = FakeTransport(
            _handler(
                cdx_by_target={
                    "www.niftyindices.com/IndexConstituent/ind_nifty500list.csv": (
                        _cdx_body([_cdx_row(stamp, original, row_digest)])
                    )
                },
                replays={replay: replay_response},
            )
        )
        out_json = case_dir / "out.json"
        code, out, err = _run(
            _args(case_root, indexes=["nifty500"], output_json=out_json),
            capsys,
            transport=transport,
        )
        assert code == 0, (name, err)
        assert err == ""
        summary = json.loads(out)
        assert summary["indexes"]["nifty500"]["failed_by_reason"] == {
            expected_reason: 1
        }, name
        assert summary["indexes"]["nifty500"]["captures_written"] == 0
        assert not (
            case_root / "universe_snapshots" / "official-membership-captures-v2"
        ).exists()
        for payload in (out, out_json.read_text(encoding="utf-8"), err):
            assert "S0000" not in payload
            assert "INE" not in payload
            assert str(tmp_path) not in payload


@pytest.mark.parametrize(
    ("cdx_response", "reason_key", "expected_reason"),
    [
        (_response(500, b"[]"), "discovery_failed_by_reason", "cdx_http_status"),
        (
            HttpTransportError(ProviderErrorCategory.NETWORK),
            "discovery_failed_by_reason",
            "cdx_request_failed",
        ),
        (
            _response(200, b"not-json"),
            "discovery_failed_by_reason",
            "cdx_invalid_response",
        ),
        (
            _response(200, json.dumps({"not": "list"}).encode()),
            "discovery_failed_by_reason",
            "cdx_invalid_response",
        ),
        (
            _response(200, json.dumps([["wrong", "header"]]).encode()),
            "discovery_failed_by_reason",
            "cdx_invalid_header",
        ),
    ],
)
def test_recovery_counts_cdx_discovery_failures_sanitized(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    cdx_response: HttpResponse | Exception,
    reason_key: str,
    expected_reason: str,
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    transport = FakeTransport(
        _handler(
            cdx_by_target={
                "www.niftyindices.com/IndexConstituent/ind_nifty500list.csv": (
                    cdx_response
                )
            },
            replays={},
        )
    )
    out_json = tmp_path / "out.json"
    code, out, err = _run(
        _args(root, indexes=["nifty500"], output_json=out_json),
        capsys,
        transport=transport,
    )
    assert code == 0, err
    summary = json.loads(out)
    assert summary["indexes"]["nifty500"][reason_key] == {expected_reason: 1}
    assert summary["totals"]["discovery_failures"] == 1
    assert not (root / "universe_snapshots").exists()
    assert str(tmp_path) not in out + err


@pytest.mark.parametrize(
    ("row", "expected_reason"),
    [
        (["only", "six", "cols"], "cdx_row_invalid"),
        (
            [
                "key",
                "2020010509000",
                NIFTY500_ORIGINAL,
                "text/csv",
                "200",
                "A" * 32,
                "1",
            ],
            "cdx_timestamp_invalid",
        ),
        (
            [
                "key",
                "20201305090000",
                NIFTY500_ORIGINAL,
                "text/csv",
                "200",
                "A" * 32,
                "1",
            ],
            "cdx_timestamp_invalid",
        ),
        (
            [
                "key",
                "20081231235959",
                NIFTY500_ORIGINAL,
                "text/csv",
                "200",
                "A" * 32,
                "1",
            ],
            "cdx_timestamp_invalid",
        ),
        (
            [
                "key",
                "20261226000000",
                NIFTY500_ORIGINAL,
                "text/csv",
                "200",
                "A" * 32,
                "1",
            ],
            "cdx_timestamp_invalid",
        ),
        (
            [
                "key",
                "20200105090000",
                NIFTY500_ORIGINAL,
                "text/csv",
                "404",
                "A" * 32,
                "1",
            ],
            "cdx_status_invalid",
        ),
        (
            [
                "key",
                "20200105090000",
                NIFTY500_ORIGINAL,
                "text/csv",
                "200",
                "not-base32",
                "1",
            ],
            "cdx_digest_invalid",
        ),
        (
            [
                "key",
                "20200105090000",
                "https://evil.example/ind_nifty500list.csv",
                "text/csv",
                "200",
                "A" * 32,
                "1",
            ],
            "cdx_origin_invalid",
        ),
        (
            [
                "key",
                "20200105090000",
                "https://www.nseindia.com/content/indices/ind_nifty200list.csv",
                "text/csv",
                "200",
                "A" * 32,
                "1",
            ],
            "cdx_origin_invalid",
        ),
        (
            [
                "key",
                "20200105090000",
                NIFTY500_ORIGINAL + "?x=1",
                "text/csv",
                "200",
                "A" * 32,
                "1",
            ],
            "cdx_origin_invalid",
        ),
        (
            [
                "key",
                "20200105090000",
                "https://u:p@www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
                "text/csv",
                "200",
                "A" * 32,
                "1",
            ],
            "cdx_origin_invalid",
        ),
        (
            [
                "key",
                "20200105090000",
                NIFTY500_ORIGINAL,
                "text/csv",
                "200",
                "A" * 32,
                "x" * 33,
            ],
            "cdx_row_invalid",
        ),
    ],
)
def test_recovery_rejects_malformed_cdx_rows_by_reason(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    row: list[str],
    expected_reason: str,
) -> None:
    root = tmp_path / "data"
    root.mkdir()
    transport = FakeTransport(
        _handler(
            cdx_by_target={
                "www.niftyindices.com/IndexConstituent/ind_nifty500list.csv": (
                    _cdx_body([row])
                )
            },
            replays={},
        )
    )
    code, out, err = _run(
        _args(root, indexes=["nifty500"]), capsys, transport=transport
    )
    assert code == 0, err
    summary = json.loads(out)
    assert summary["indexes"]["nifty500"]["rows_rejected_by_reason"] == {
        expected_reason: 1
    }
    assert summary["totals"]["rows_rejected"] == 1
    assert summary["indexes"]["nifty500"]["replay_attempted"] == 0
    assert not (root / "universe_snapshots").exists()


def test_recovery_rejects_cdx_row_overflow_and_candidate_overflow(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    recovery = _module()
    root = tmp_path / "data"
    root.mkdir()
    # Row limit overflow fails the whole discovery response sanitized.
    too_many = [
        _cdx_row(
            f"20200101{index:06d}",
            NIFTY500_ORIGINAL,
            "A" * 32,
        )
        for index in range(recovery.MAX_CDX_ROWS + 1)
    ]
    transport = FakeTransport(
        _handler(
            cdx_by_target={
                "www.niftyindices.com/IndexConstituent/ind_nifty500list.csv": (
                    _cdx_body(too_many)
                )
            },
            replays={},
        )
    )
    code, out, err = _run(
        _args(root, indexes=["nifty500"]), capsys, transport=transport
    )
    assert code == 0, err
    assert json.loads(out)["indexes"]["nifty500"]["discovery_failed_by_reason"] == {
        "cdx_row_limit": 1
    }
    # Candidate cap: only first 100 sorted candidates are attempted.
    root2 = tmp_path / "data2"
    root2.mkdir()
    rows = [
        _cdx_row(
            (datetime(2020, 1, 1) + timedelta(seconds=index)).strftime("%Y%m%d%H%M%S"),
            NIFTY500_ORIGINAL,
            base64.b32encode(
                hashlib.sha1(
                    f"candidate-{index}".encode(), usedforsecurity=False
                ).digest()
            ).decode(),
        )
        for index in range(recovery.MAX_CANDIDATES_PER_INDEX + 5)
    ]
    transport2 = FakeTransport(
        _handler(
            cdx_by_target={
                "www.niftyindices.com/IndexConstituent/ind_nifty500list.csv": (
                    _cdx_body(rows)
                )
            },
            replays={},
        )
    )
    code2, out2, err2 = _run(
        _args(root2, indexes=["nifty500"]), capsys, transport=transport2
    )
    assert code2 == 0, err2
    summary2 = json.loads(out2)
    assert summary2["indexes"]["nifty500"]["candidates_discovered"] == 105
    assert summary2["indexes"]["nifty500"]["over_limit_skipped"] == 5
    assert summary2["indexes"]["nifty500"]["replay_attempted"] == 100
    assert summary2["indexes"]["nifty500"]["failed_by_reason"] == {
        "replay_http_status": 100
    }
    replay_requests = [
        url for url, _ in transport2.requests if urlsplit(url).path.startswith("/web/")
    ]
    assert len(replay_requests) == 100


def test_recovery_conflicts_fail_closed_without_partial_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fixture = _success_fixture()
    for conflict_kind in ("raw", "receipt"):
        case_dir = tmp_path / conflict_kind
        root = case_dir / "data"
        raw_target = _raw_path(root, "nifty500", fixture["sha500"])
        receipt_target = _receipt_path(
            root, "nifty500", fixture["stamp500"], fixture["sha500"]
        )
        if conflict_kind == "raw":
            _write(raw_target, b"existing-different-raw")
            conflict_path = raw_target
        else:
            _write(receipt_target, b"existing-different-receipt")
            conflict_path = receipt_target
        conflict_before = (
            conflict_path.read_bytes(),
            conflict_path.stat().st_mtime_ns,
        )
        transport = FakeTransport(
            _handler(
                cdx_by_target=fixture["cdx_by_target"],
                replays=fixture["replays"],
            )
        )
        code, out, err = _run(
            _args(root, output_json=case_dir / "out.json"),
            capsys,
            transport=transport,
        )
        assert code != 0
        assert out == ""
        assert err.startswith("error: ")
        assert str(tmp_path) not in err
        assert "S0000" not in err
        assert (
            conflict_path.read_bytes(),
            conflict_path.stat().st_mtime_ns,
        ) == conflict_before
        # No partial write of the other index/pending capture or temp files.
        assert not _raw_path(root, "nifty200", fixture["sha200"]).exists()
        assert not _receipt_path(
            root, "nifty200", fixture["stamp200"], fixture["sha200"]
        ).exists()
        if conflict_kind == "receipt":
            assert not raw_target.exists()
        temp_files = [
            path
            for path in root.rglob("*")
            if path.is_file() and path.name.startswith(".tmp")
        ]
        assert temp_files == []


def test_recovery_rejects_corrupt_existing_receipt_before_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "data"
    old_dir = root / "universe_snapshots" / "official-nifty500-archive"
    old_dir.mkdir(parents=True)
    (old_dir / "20200101000000-deadbeef.json").write_text("not-json", encoding="utf-8")
    transport = FakeTransport(_handler(cdx_by_target={}, replays={}))
    code, out, err = _run(
        _args(root, indexes=["nifty500"]), capsys, transport=transport
    )
    assert code != 0
    assert out == ""
    assert err.startswith("error: ")
    assert str(tmp_path) not in err
    assert transport.requests == []
    assert not (
        root / "universe_snapshots" / "official-membership-captures-v2"
    ).exists()


# ---------------------------------------------------------------------------
# Legacy/current CSV roster parser
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("index", "symbols", "title", "kwargs"),
    [
        ("nifty500", _symbols(500), None, {}),
        (
            "nifty500",
            _symbols(495),
            "Constituents list of S&P CNX 500",
            {"leading_blanks": 1, "newline": "\r\n", "bom": True},
        ),
        (
            "nifty500",
            _symbols(510),
            "Constituents list of CNX 500",
            {"trailing_blanks": 3},
        ),
        (
            "nifty500",
            _symbols(500),
            "Constituents list of NIFTY 500",
            {"leading_blanks": 3},
        ),
        (
            "nifty200",
            _symbols(195, "T"),
            "Constituents list of NIFTY 200",
            {},
        ),
        (
            "nifty200",
            _symbols(201, "T"),
            "Constituents list of NIFTY 200",
            {"leading_blanks": 2, "trailing_blanks": 2, "newline": "\r\n"},
        ),
        ("nifty200", _symbols(210, "T"), None, {"bom": True}),
    ],
)
def test_legacy_roster_parser_accepts_preamble_bom_crlf_trailing_blanks(
    index: str,
    symbols: list[str],
    title: str | None,
    kwargs: dict[str, Any],
) -> None:
    recovery = _module()
    body = _roster_body(symbols, title=title, **kwargs)
    roster = recovery.parse_official_roster_csv(body, index)
    assert roster.row_count == len(symbols)
    assert roster.symbols == tuple(sorted(symbols))
    assert len(roster.symbols) == len(symbols)


def test_legacy_roster_parser_accepts_blank_rows_after_header_but_not_interior() -> (
    None
):
    recovery = _module()
    symbols = _symbols(500)
    lines = (
        _roster_body(
            symbols,
            title="Constituents list of S&P CNX 500",
            leading_blanks=1,
            trailing_blanks=1,
            newline="\r\n",
            bom=True,
        )
        .decode("utf-8-sig")
        .splitlines()
    )
    header_index = lines.index("Company Name,Industry,Symbol,Series,ISIN Code")
    lines.insert(header_index + 1, "")
    lines.insert(header_index + 2, "")
    accepted = b"\xef\xbb\xbf" + ("\r\n".join(lines) + "\r\n").encode("utf-8")
    roster = recovery.parse_official_roster_csv(accepted, "nifty500")
    assert roster.row_count == 500
    assert roster.symbols == tuple(sorted(symbols))

    # A blank row between two data rows remains an invalid interior blank.
    interior = list(lines)
    data_start = header_index + 3
    interior.insert(data_start + 2, "")
    rejected = ("\r\n".join(interior) + "\r\n").encode("utf-8")
    with pytest.raises(recovery.RecoveryError):
        recovery.parse_official_roster_csv(rejected, "nifty500")


@pytest.mark.parametrize(
    ("index", "symbols", "title", "kwargs", "case"),
    [
        ("nifty500", _symbols(500), None, {"leading_blanks": 5}, "too_many_leading"),
        (
            "nifty500",
            _symbols(500),
            "Constituents list of CNX 500",
            {"leading_blanks": 4},
            "title_pushes_header_to_5",
        ),
        ("nifty500", _symbols(500), "Unknown title", {}, "unknown_title"),
        (
            "nifty500",
            _symbols(500),
            "Constituents list of CNX 500\nConstituents list of CNX 500",
            {},
            "two_titles",
        ),
        (
            "nifty500",
            _symbols(500),
            "Constituents list of NIFTY 200",
            {},
            "wrong_index_title",
        ),
        (
            "nifty200",
            _symbols(200, "T"),
            "Constituents list of CNX 500",
            {},
            "wrong_index_title",
        ),
        (
            "nifty500",
            _symbols(500),
            "Constituents list of NIFTY 500 \u2013 test",
            {},
            "non_ascii_title",
        ),
        (
            "nifty500",
            _symbols(500),
            None,
            {"header": "Company,Industry,Symbol,Series,ISIN Code"},
            "bad_header",
        ),
        (
            "nifty500",
            _symbols(500),
            None,
            {"header": "Company Name,Industry,Symbol,Series,ISIN Code,Extra"},
            "extra_header_column",
        ),
        ("nifty500", _symbols(494), None, {}, "roster_below_min"),
        ("nifty500", _symbols(511), None, {}, "roster_above_max"),
        ("nifty200", _symbols(194, "T"), None, {}, "roster_below_min"),
        ("nifty200", _symbols(211, "T"), None, {}, "roster_above_max"),
        ("nifty500", _symbols(500), None, {"series": "XX"}, "bad_series"),
        ("nifty500", _symbols(500), None, {"series": "eq"}, "bad_series"),
    ],
)
def test_legacy_roster_parser_rejects_invalid_shapes(
    index: str,
    symbols: list[str],
    title: str | None,
    kwargs: dict[str, Any],
    case: str,
) -> None:
    del case
    recovery = _module()
    body = _roster_body(symbols, title=title, **kwargs)
    with pytest.raises(recovery.RecoveryError):
        recovery.parse_official_roster_csv(body, index)


def test_legacy_roster_parser_rejects_interior_blanks_duplicates_and_bad_values() -> (
    None
):
    recovery = _module()
    base = _roster_body(_symbols(500), title="Constituents list of CNX 500").decode()
    lines = base.splitlines()
    header_index = lines.index("Company Name,Industry,Symbol,Series,ISIN Code")
    data_start = header_index + 1
    # Interior blank row.
    interior = "\n".join(
        [*lines[: data_start + 2], "", *lines[data_start + 2 :]]
    ).encode()
    with pytest.raises(recovery.RecoveryError):
        recovery.parse_official_roster_csv(interior, "nifty500")
    # Extra/missing columns in a row.
    extra_rows = lines.copy()
    extra_rows[data_start] = extra_rows[data_start] + ",EXTRA"
    with pytest.raises(recovery.RecoveryError):
        recovery.parse_official_roster_csv("\n".join(extra_rows).encode(), "nifty500")
    missing_rows = lines.copy()
    missing_rows[data_start] = "Company,Industry,Symbol"
    with pytest.raises(recovery.RecoveryError):
        recovery.parse_official_roster_csv("\n".join(missing_rows).encode(), "nifty500")
    # Duplicate symbol.
    dup_symbol = lines.copy()
    first = dup_symbol[data_start].split(",")
    dup_symbol[data_start + 1] = ",".join(
        [
            dup_symbol[data_start + 1].split(",")[0],
            "Industry",
            first[2],
            "EQ",
            dup_symbol[data_start + 1].split(",")[4],
        ]
    )
    with pytest.raises(recovery.RecoveryError):
        recovery.parse_official_roster_csv("\n".join(dup_symbol).encode(), "nifty500")
    # Duplicate ISIN.
    dup_isin = lines.copy()
    first_fields = dup_isin[data_start].split(",")
    second_fields = dup_isin[data_start + 1].split(",")
    second_fields[4] = first_fields[4]
    dup_isin[data_start + 1] = ",".join(second_fields)
    with pytest.raises(recovery.RecoveryError):
        recovery.parse_official_roster_csv("\n".join(dup_isin).encode(), "nifty500")
    # Invalid symbol, invalid ISIN, empty company or industry.
    for col, value in (
        (2, "bad-symbol"),
        (2, "lower"),
        (4, "12E00000A01"),
        (0, ""),
        (0, "   "),
        (1, ""),
        (1, "   "),
    ):
        fields = lines[data_start].split(",")
        fields[col] = value
        rows = lines.copy()
        rows[data_start] = ",".join(fields)
        with pytest.raises(recovery.RecoveryError):
            recovery.parse_official_roster_csv("\n".join(rows).encode(), "nifty500")
    # Trailing non-empty whitespace row is not a completely blank row.
    whitespace_trailing = "\n".join([*lines, "   "]) + "\n"
    with pytest.raises(recovery.RecoveryError):
        recovery.parse_official_roster_csv(whitespace_trailing.encode(), "nifty500")
    # Non-UTF-8 bytes.
    with pytest.raises(recovery.RecoveryError):
        recovery.parse_official_roster_csv(b"\xff\xfe\x00", "nifty500")
    # Malformed CSV quoting.
    with pytest.raises(recovery.RecoveryError):
        recovery.parse_official_roster_csv(b'"unterminated\n', "nifty500")
    # Unknown index.
    with pytest.raises(recovery.RecoveryError):
        recovery.parse_official_roster_csv(_roster_body(_symbols(500)), "nifty50")


def test_recovery_accepts_current_exact_csv_via_parser_and_replay() -> None:
    recovery = _module()
    body = _roster_body(_symbols(200, "T"))
    roster = recovery.parse_official_roster_csv(body, "nifty200")
    assert roster.row_count == 200
