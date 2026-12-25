"""Synthetic, network-free tests for official membership notice recovery."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import socket
import sys
import threading
from datetime import UTC, date, datetime, timedelta, timezone
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.request import Request

import pytest

from swing_trading_ai_assistant.market_data.http import (
    HttpResponse,
    HttpResponseHeaders,
    HttpTransportError,
    ProviderErrorCategory,
)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "rotation_challenger"))

DISCOVERY_URL = "https://www.niftyindices.com/press-release"
OFFICIAL_BASE = "https://www.niftyindices.com"
IST = timezone(timedelta(hours=5, minutes=30))
SUMMARY_SCHEMA = "official-membership-notice-recovery@v1"
RECEIPT_SCHEMA = "official-membership-notice-release@v1"
RECEIPT_KEYS = {
    "schema",
    "published",
    "source_url",
    "body_sha256",
    "byte_count",
    "raw_filename",
}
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
STORE_PARTS = ("universe_snapshots", "official-membership-notices-v1")


def _module() -> Any:
    import historical_membership_notice_recovery as recovery  # noqa: PLC0415

    return recovery


def _ledger_module() -> Any:
    import historical_membership_ledger as ledger  # noqa: PLC0415

    return ledger


def _official(name: str) -> str:
    return f"{OFFICIAL_BASE}/Press_Release/{name}"


def _date_text(day: date) -> str:
    return f"{day:%b} {day.day:02d}, {day.year}"


def _press_block(
    day: date,
    links: list[tuple[str, str]],
    *,
    data_date: str | None = None,
    p_date: str | None = None,
) -> str:
    attr = _date_text(day) if data_date is None else data_date
    shown = _date_text(day) if p_date is None else p_date
    anchors = "".join(
        f"<a href='{href}' target=\"_blank\">{title}</a>" for href, title in links
    )
    return (
        f'<div class="pressItem" data-date="{attr}" hidden="true">'
        f"<p>{shown}</p>{anchors}</div>"
    )


def _press_html(
    entries: list[tuple[date, str, str]] | list[dict[str, Any]],
) -> str:
    blocks: list[str] = []
    for entry in entries:
        if isinstance(entry, dict):
            blocks.append(
                _press_block(
                    entry["published"],
                    entry["links"],
                    data_date=entry.get("data_date"),
                    p_date=entry.get("p_date"),
                )
            )
            continue
        published, name, title = entry
        blocks.append(_press_block(published, [(f"/Press_Release/{name}", title)]))
    return (
        "<html><head><title>Press Release</title></head><body>"
        '<div class="contentBlock">' + "".join(blocks) + "</div></body></html>"
    )


def _response(
    status: int = 200,
    body: bytes = b"",
    *,
    url: str | None = None,
    response_url: str | None = None,
    headers: list[tuple[str, str]] | None = None,
) -> HttpResponse:
    return HttpResponse(
        status_code=status,
        body=body,
        headers=HttpResponseHeaders.from_items(headers or []),
        request_url=url,
        response_url=url if response_url is None else response_url,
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


def _site_handler(
    entries: list[tuple[date, str, str]],
    pdfs: dict[str, bytes],
    *,
    html: str | None = None,
    overrides: dict[str, HttpResponse | Exception] | None = None,
) -> Any:
    page = _press_html(entries) if html is None else html
    overridden = overrides or {}

    def handle(url: str, _headers: dict[str, str]) -> HttpResponse | Exception:
        if url == DISCOVERY_URL:
            return _response(
                200,
                page.encode("utf-8"),
                url=url,
                headers=[("Content-Type", "text/html")],
            )
        if url in overridden:
            return overridden[url]
        body = pdfs.get(url)
        if body is None:
            return _response(
                404,
                b"<html>not found</html>",
                url=url,
                headers=[("Content-Type", "text/html")],
            )
        return _response(
            200,
            body,
            url=url,
            headers=[("Content-Type", "application/pdf")],
        )

    return handle


def _release(
    published: date,
    name: str,
    text: str,
    *,
    title: str = "Notice",
    magic: bytes = b"%PDF-1.4\n",
) -> tuple[tuple[date, str, str], str, bytes, str]:
    payload = magic + hashlib.sha256(f"{name}\0{text}".encode()).digest() + b"\n%%EOF\n"
    entry = (published, name, title)
    return entry, _official(name), payload, text


def _extractor_for(releases: list[tuple[str, bytes, str]]) -> Any:
    mapping = {
        f"{hashlib.sha256(payload).hexdigest()}.pdf": text
        for _url, payload, text in releases
    }

    def extract(path: Path) -> str | None:
        return mapping.get(path.name)

    return extract


def _write(path: Path, payload: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


def _tree(root: Path, *, prefix: str | None = None) -> dict[str, tuple[Any, ...]]:
    entries: dict[str, tuple[Any, ...]] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if prefix is not None and not relative.startswith(prefix):
            continue
        if path.is_symlink():
            entries[relative] = ("link", os.readlink(path))
        elif path.is_dir():
            entries[relative] = ("dir",)
        else:
            stat_result = path.stat()
            entries[relative] = (
                "file",
                hashlib.sha256(path.read_bytes()).hexdigest(),
                stat_result.st_mode & 0o777,
                stat_result.st_mtime_ns,
            )
    return entries


def _raw_path(root: Path, payload: bytes) -> Path:
    digest = hashlib.sha256(payload).hexdigest()
    return root.joinpath(*STORE_PARTS, "raw", f"{digest}.pdf")


def _receipt_path(root: Path, published: date, name: str) -> Path:
    return root.joinpath(
        *STORE_PARTS,
        "receipts",
        f"{published.isoformat()}-{name.removesuffix('.pdf')}.json",
    )


def _args(
    root: Path,
    output_json: Path | None,
    *,
    as_of: str = "2026-12-14",
    from_date: str | None = None,
    to_date: str | None = None,
    max_downloads: int | None = None,
    output_ledger: Path | None = None,
    output_pre2015: Path | None = None,
    existing_ledger: Path | None = None,
    user_agent: str | None = None,
) -> list[str]:
    args = ["recover", "--data-root", str(root), "--as-of", as_of]
    if output_json is not None:
        args.extend(["--output-json", str(output_json)])
    if from_date is not None:
        args.extend(["--from-date", from_date])
    if to_date is not None:
        args.extend(["--to-date", to_date])
    if max_downloads is not None:
        args.extend(["--max-downloads", str(max_downloads)])
    if output_ledger is not None:
        args.extend(["--output-ledger", str(output_ledger)])
    if output_pre2015 is not None:
        args.extend(["--output-pre2015", str(output_pre2015)])
    if existing_ledger is not None:
        args.extend(["--existing-ledger", str(existing_ledger)])
    if user_agent is not None:
        args.extend(["--user-agent", user_agent])
    return args


def _run(
    args: list[str],
    capsys: pytest.CaptureFixture[str],
    *,
    transport: FakeTransport,
    extractor: Any = None,
) -> tuple[int, str, str]:
    recovery = _module()
    code = recovery.main(args, transport=transport, text_extractor=extractor)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _data_root(tmp_path: Path) -> Path:
    root = tmp_path / "data-root"
    root.mkdir(parents=True)
    _write(root / "old-data.bin", b"must-stay-byte-identical")
    _write(root / "universe_snapshots" / "legacy" / "legacy.txt", b"unchanged")
    return root


def _existing_ledger(path: Path, rows: list[list[str]] | None = None) -> Path:
    lines = [",".join(NOTICE_HEADER)]
    lines.extend(",".join(row) for row in rows or [])
    return _write(path, ("\n".join(lines) + "\n").encode("utf-8"))


def _notice_row(
    index: str,
    published: str,
    effective: str,
    state_change: str,
    symbol: str,
    source: str,
    line: str = "",
) -> list[str]:
    return [index, published, effective, state_change, symbol, source, line]


# ---------------------------------------------------------------------------
# Discovery HTML, URL allowlist, selection bounds
# ---------------------------------------------------------------------------


def test_discovery_parses_entries_and_counts_skipped_links() -> None:
    recovery = _module()
    html = (
        "<html><body>"
        + _press_block(
            date(2026, 12, 24),
            [
                ("/Press_Release/ind_prs24122026.pdf", "Changes &amp; review"),
                ("/Press_Release/ind_prs24122026_1.pdf", "Second notice"),
                ("/companies/other.html", "Non PDF"),
                ("https://evil.example/Press_Release/ind_prs24122026.pdf", "Lookalike"),
                ("/Press_Release/../ind_prs24122026.pdf", "Traversal"),
                ("/Press_Release/ind_prs24122026.pdf?download=1", "Query"),
            ],
        )
        + _press_block(
            date(2010, 1, 4), [("/Press_Release/ind_prs04012010.pdf", "Old")]
        )
        + "</body></html>"
    )
    result = recovery.parse_discovery_html(html.encode("utf-8"))
    assert [
        (entry.published, entry.source_url, entry.title) for entry in result.entries
    ] == [
        (date(2010, 1, 4), _official("ind_prs04012010.pdf"), "Old"),
        (date(2026, 12, 24), _official("ind_prs24122026.pdf"), "Changes & review"),
        (
            date(2026, 12, 24),
            _official("ind_prs24122026_1.pdf"),
            "Second notice",
        ),
    ]
    assert result.skipped_non_pdf_links == 1
    assert result.skipped_invalid_links == 3
    assert result.duplicates_collapsed == 0


def test_discovery_dedupes_identical_entries() -> None:
    recovery = _module()
    block = _press_block(
        date(2020, 5, 7), [("/Press_Release/ind_prs07052020.pdf", "Same")]
    )
    result = recovery.parse_discovery_html(
        f"<html><body>{block}{block}</body></html>".encode()
    )
    assert len(result.entries) == 1
    assert result.duplicates_collapsed == 1


@pytest.mark.parametrize(
    "html",
    [
        b"<html><body><p>no press items</p></body></html>",
        b"<html><body><div class='pressItem'><p>Dec 24, 2026</p>"
        b"<a href='/Press_Release/ind_prs24122026.pdf'>x</a></div></body></html>",
        b"<html><body><div class='pressItem' data-date='Dec 32, 2026'>"
        b"<p>Dec 24, 2026</p>"
        b"<a href='/Press_Release/ind_prs24122026.pdf'>x</a></div></body></html>",
        b"<html><body><div class='pressItem' data-date='Dec 24, 2026'>"
        b"<p>Dec 23, 2026</p>"
        b"<a href='/Press_Release/ind_prs24122026.pdf'>x</a></div></body></html>",
        b"<html><body><div class='pressItem' data-date='Dec 24, 2026'>"
        b"<p>Dec 24, 2026</p></div></body></html>",
        b"\xff\xfe<html></html>",
    ],
)
def test_discovery_rejects_malformed_html(html: bytes) -> None:
    recovery = _module()
    with pytest.raises(recovery.RecoveryError):
        recovery.parse_discovery_html(html)


def test_discovery_rejects_conflicting_duplicate_entries_and_counts() -> None:
    recovery = _module()
    html = (
        "<html><body>"
        + _press_block(
            date(2026, 12, 24), [("/Press_Release/ind_prs24122026.pdf", "x")]
        )
        + "<div class='pressItem' data-date='Dec 23, 2026'>"
        + "<p>Dec 23, 2026</p>"
        + "<a href='/Press_Release/ind_prs24122026.pdf'>x</a></div>"
        + _press_block(date(2020, 5, 6), [("/Press_Release/ind_prs06052020.pdf", "ok")])
        + "</body></html>"
    )
    result = recovery.parse_discovery_html(html.encode())
    assert [entry.source_url for entry in result.entries] == [
        _official("ind_prs06052020.pdf")
    ]
    assert result.conflicting_entries_rejected == 1


def test_discovery_accepts_zero_padded_and_unpadded_display_dates() -> None:
    recovery = _module()
    html = (
        "<html><body>"
        "<div class='pressItem' data-date='May 06, 2010'><p>May 06, 2010</p>"
        "<a href='/Press_Release/ind_prs06052010.pdf'>zero padded</a></div>"
        "<div class='pressItem' data-date='May 7, 2010'><p>May 7, 2010</p>"
        "<a href='/Press_Release/ind_prs07052010.pdf'>unpadded</a></div>"
        "</body></html>"
    )
    result = recovery.parse_discovery_html(html.encode())
    assert [entry.published for entry in result.entries] == [
        date(2010, 5, 6),
        date(2010, 5, 7),
    ]


def test_select_entries_respects_date_bounds_and_as_of() -> None:
    recovery = _module()
    entries = tuple(
        recovery.PressReleaseEntry(
            published,
            _official(f"ind_prs{index:02d}012020.pdf"),
            "title",
        )
        for index, published in enumerate(
            [
                date(2009, 12, 31),
                date(2010, 1, 1),
                date(2015, 6, 1),
                date(2020, 1, 1),
            ],
            start=1,
        )
    )
    selected = recovery.select_entries(
        entries,
        from_date=date(2010, 1, 1),
        to_date=date(2019, 12, 31),
        as_of=date(2019, 12, 31),
    )
    assert [entry.published for entry in selected] == [
        date(2010, 1, 1),
        date(2015, 6, 1),
    ]
    with pytest.raises(recovery.RecoveryError):
        recovery.select_entries(
            entries,
            from_date=date(2020, 1, 1),
            to_date=date(2019, 1, 1),
            as_of=date(2020, 1, 1),
        )
    with pytest.raises(recovery.RecoveryError):
        recovery.select_entries(
            entries,
            from_date=date(2010, 1, 1),
            to_date=date(2020, 1, 1),
            as_of=date(2019, 12, 31),
        )


@pytest.mark.parametrize(
    ("href", "expected"),
    [
        ("/Press_Release/ind_prs24122026.pdf", "ind_prs24122026.pdf"),
        (
            "https://www.niftyindices.com/Press_Release/ind_prs24122026_1.pdf",
            "ind_prs24122026_1.pdf",
        ),
        (
            "https://www.niftyindices.com/Press_Release/ind_prs24122026.pdf",
            "ind_prs24122026.pdf",
        ),
    ],
)
def test_notice_url_accepts_exact_official_pdf_urls(href: str, expected: str) -> None:
    recovery = _module()
    assert recovery.resolve_notice_href(href) == _official(expected)


@pytest.mark.parametrize(
    "href",
    [
        "http://www.niftyindices.com/Press_Release/ind_prs24122026.pdf",
        "https://niftyindices.com/Press_Release/ind_prs24122026.pdf",
        "https://www.niftyindices.com.evil.test/Press_Release/ind_prs24122026.pdf",
        "https://user@www.niftyindices.com/Press_Release/ind_prs24122026.pdf",
        "https://www.niftyindices.com:444/Press_Release/ind_prs24122026.pdf",
        "/Press_Release/ind_prs24122026.pdf?x=1",
        "/Press_Release/ind_prs24122026.pdf#page=2",
        "/Press_Release/../Press_Release/ind_prs24122026.pdf",
        "/Press_Release/%2e%2e/ind_prs24122026.pdf",
        "/Press_Release/ind_prs24122026.PDF",
        "/Press_Release/ind%20prs24122026.pdf",
        "/Press_Release/ind_prs24122026.pdf/extra",
        "Press_Release\\ind_prs24122026.pdf",
        "",
    ],
)
def test_notice_url_rejects_lookalikes_userinfo_query_fragment_and_traversal(
    href: str,
) -> None:
    recovery = _module()
    assert recovery.resolve_notice_href(href) is None


# ---------------------------------------------------------------------------
# Retention, receipts, PDF validation, batching, containment
# ---------------------------------------------------------------------------


def test_recover_retains_valid_pdf_receipt_and_keeps_old_data_untouched(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _module()
    root = _data_root(tmp_path)
    before = _tree(root)
    entry_one, url_one, pdf_one, text_one = _release(
        date(2020, 5, 7), "ind_prs07052020.pdf", "methodology notice one"
    )
    entry_two, url_two, pdf_two, text_two = _release(
        date(2020, 6, 8), "ind_prs08062020.pdf", "methodology notice two"
    )
    outside, url_outside, pdf_outside, _ = _release(
        date(2019, 1, 2), "ind_prs02012019.pdf", "outside range"
    )
    entries = [entry_one, entry_two, outside]
    pdfs = {url_one: pdf_one, url_two: pdf_two, url_outside: pdf_outside}
    transport = FakeTransport(_site_handler(entries, pdfs))
    extractor = _extractor_for(
        [(url_one, pdf_one, text_one), (url_two, pdf_two, text_two)]
    )
    output_json = tmp_path / "out" / "summary.json"
    args = _args(
        root,
        output_json,
        as_of="2020-12-31",
        from_date="2020-01-01",
        to_date="2020-12-31",
        max_downloads=10,
        user_agent="TestAgent/1.0",
    )
    code, stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    assert stderr == ""
    summary = json.loads(stdout)
    assert summary["schema"] == SUMMARY_SCHEMA
    assert summary["selected"] == 2
    assert summary["already_retained"] == 0
    assert summary["retained"] == 2
    assert summary["fetched"] == 2
    assert summary["remaining"] == 0
    assert summary["failed_total"] == 0
    assert summary["failed_by_reason"] == {}
    assert json.loads(output_json.read_text(encoding="utf-8")) == summary
    assert str(root) not in stdout
    assert str(tmp_path) not in output_json.read_text(encoding="utf-8")
    assert [request[0] for request in transport.requests][0] == DISCOVERY_URL
    assert {url for url, _headers in transport.requests[1:]} == {url_one, url_two}
    assert all(
        headers.get("User-Agent") == "TestAgent/1.0"
        for _url, headers in transport.requests
    )
    for published, name, payload in (
        (date(2020, 5, 7), "ind_prs07052020.pdf", pdf_one),
        (date(2020, 6, 8), "ind_prs08062020.pdf", pdf_two),
    ):
        raw_path = _raw_path(root, payload)
        receipt_path = _receipt_path(root, published, name)
        assert raw_path.read_bytes() == payload
        assert receipt_path.exists()
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        assert set(receipt) == RECEIPT_KEYS
        assert receipt == {
            "schema": RECEIPT_SCHEMA,
            "published": published.isoformat(),
            "source_url": _official(name),
            "body_sha256": hashlib.sha256(payload).hexdigest(),
            "byte_count": len(payload),
            "raw_filename": f"{hashlib.sha256(payload).hexdigest()}.pdf",
        }
        assert raw_path.stat().st_mode & 0o777 == 0o644
        assert receipt_path.stat().st_mode & 0o777 == 0o644
    after = _tree(root, prefix="old-data.bin")
    assert after == {k: v for k, v in before.items() if k.startswith("old-data.bin")}
    assert _tree(root, prefix="universe_snapshots/legacy") == {
        k: v for k, v in before.items() if k.startswith("universe_snapshots/legacy")
    }
    created_top = sorted(path.name for path in (root / "universe_snapshots").iterdir())
    assert created_top == ["legacy", "official-membership-notices-v1"]


def test_recover_sanitizes_pdf_failures_and_stores_only_valid_releases(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    recovery = _module()
    root = _data_root(tmp_path)
    published = date(2020, 7, 1)
    entries = [
        (published, "ind_prs01072020.pdf", "valid"),
        (published, "ind_prs01072020_1.pdf", "404 html"),
        (published, "ind_prs01072020_2.pdf", "non pdf"),
        (published, "ind_prs01072020_3.pdf", "redirect"),
        (published, "ind_prs01072020_4.pdf", "too large"),
        (published, "ind_prs01072020_5.pdf", "transport error"),
    ]
    valid_url, html_url, nonpdf_url, redirect_url, large_url, error_url = (
        _official(name) for _, name, _ in entries
    )
    valid_body = b"%PDF-1.4\nvalid synthetic\n"
    pdfs = {valid_url: valid_body}
    overrides = {
        html_url: _response(
            404,
            b"<html>404</html>",
            url=html_url,
            headers=[("Content-Type", "text/html")],
        ),
        nonpdf_url: _response(
            200,
            b"<html>not a pdf</html>",
            url=nonpdf_url,
            headers=[("Content-Type", "text/html")],
        ),
        redirect_url: _response(
            200,
            b"%PDF-1.4\nredirected\n",
            url=redirect_url,
            response_url="https://evil.example/redirected.pdf",
        ),
        large_url: _response(
            200,
            b"%PDF-" + b"x" * (recovery.MAX_PDF_BYTES + 10),
            url=large_url,
        ),
        error_url: HttpTransportError(ProviderErrorCategory.NETWORK),
    }
    transport = FakeTransport(_site_handler(entries, pdfs, overrides=overrides))
    extractor = _extractor_for([(valid_url, valid_body, "methodology")])
    output_json = tmp_path / "summary.json"
    args = _args(
        root,
        output_json,
        as_of="2020-12-31",
        from_date="2020-07-01",
        to_date="2020-07-31",
        max_downloads=10,
    )
    code, stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    summary = json.loads(stdout)
    assert summary["selected"] == 6
    assert summary["fetched"] == 1
    assert summary["remaining"] == 0
    assert summary["failed_total"] == 5
    assert summary["failed_by_reason"] == {
        "body_too_large": 1,
        "http_status": 1,
        "invalid_pdf_signature": 1,
        "request_failed": 1,
        "url_mismatch": 1,
    }
    assert summary["retained"] == 1
    raw_files = sorted((root.joinpath(*STORE_PARTS, "raw")).iterdir())
    receipt_files = sorted((root.joinpath(*STORE_PARTS, "receipts")).iterdir())
    assert raw_files == [_raw_path(root, valid_body)]
    assert len(receipt_files) == 1
    assert "evil.example" not in stdout
    assert "404" not in json.dumps(summary["failed_by_reason"])
    assert str(root) not in stdout
    validation_output = output_json.read_text(encoding="utf-8")
    assert "evil.example" not in validation_output


def test_recovery_no_redirect_handler_rejects_redirect_targets() -> None:
    recovery = _module()
    handler = recovery._NoRedirect()
    request = Request("https://www.niftyindices.com/press-release")
    for code, location in (
        (301, "http://www.niftyindices.com/press-release"),
        (302, "https://evil.example/press-release"),
        (307, "http://127.0.0.1:9/press-release"),
    ):
        assert (
            handler.redirect_request(request, None, code, "redirect", {}, location)
            is None
        )


@pytest.mark.parametrize(
    "location_template",
    [
        "http://127.0.0.1:{port}/redirected",
        "https://127.0.0.1:{port}/redirected",
    ],
    ids=["non_allowlisted_host", "cross_scheme"],
)
def test_default_client_never_follows_redirects_and_counts_one_request(
    location_template: str,
) -> None:
    recovery = _module()
    target_connections: list[bytes] = []
    stop = threading.Event()
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    listener.settimeout(0.05)
    target_port = listener.getsockname()[1]

    def accept_target() -> None:
        while not stop.is_set():
            try:
                connection, _address = listener.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with connection:
                connection.settimeout(0.2)
                try:
                    target_connections.append(connection.recv(4096))
                except OSError:
                    target_connections.append(b"")
            break

    target_thread = threading.Thread(target=accept_target, daemon=True)
    target_thread.start()
    location = location_template.format(port=target_port)

    class RedirectHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(302)
            self.send_header("Location", location)
            self.end_headers()

        def log_message(self, *_: object) -> None:
            return None

    server = ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
    server_thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.05},
        daemon=True,
    )
    server_thread.start()
    source_url = f"http://127.0.0.1:{server.server_port}/press-release"
    try:
        client = recovery._Client(None, max_requests=1, user_agent="TestAgent/1.0")
        response = client.get(source_url, "text/html")
        assert response.status_code == 302
        assert response.request_url == source_url
        assert response.response_url == source_url
        with pytest.raises(recovery._ClientFailure) as exc_info:
            client.get(source_url, "text/html")
        assert exc_info.value.code == "request_budget_exhausted"
        assert target_connections == []
    finally:
        stop.set()
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=2)
        listener.close()
        target_thread.join(timeout=2)


@pytest.mark.parametrize(
    "location",
    [
        "https://evil.example/redirected.pdf",
        "http://127.0.0.1:9/redirected.pdf",
    ],
    ids=["non_allowlisted_host", "cross_scheme"],
)
def test_discovery_3xx_is_sanitized_failure_and_location_not_requested(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], location: str
) -> None:
    root = _data_root(tmp_path)
    output_json = tmp_path / "summary.json"
    transport = FakeTransport(
        lambda url, _headers: _response(
            302, b"", url=url, headers=[("Location", location)]
        )
    )
    args = _args(
        root,
        output_json,
        as_of="2020-12-31",
        from_date="2020-01-01",
        to_date="2020-12-31",
    )
    code, stdout, stderr = _run(args, capsys, transport=transport)
    assert code == 2
    assert stdout == ""
    assert stderr == "error: discovery request failed\n"
    assert [request[0] for request in transport.requests] == [DISCOVERY_URL]
    assert location not in stdout
    assert location not in stderr
    assert not output_json.exists()


@pytest.mark.parametrize(
    "location",
    [
        "https://evil.example/redirected.pdf",
        "http://127.0.0.1:9/redirected.pdf",
    ],
    ids=["non_allowlisted_host", "cross_scheme"],
)
def test_pdf_3xx_is_sanitized_failure_and_location_not_requested(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], location: str
) -> None:
    root = _data_root(tmp_path)
    entry, url, _payload, _text = _release(
        date(2020, 7, 1), "ind_prs01072020.pdf", "methodology"
    )
    transport = FakeTransport(
        _site_handler(
            [entry],
            {},
            overrides={
                url: _response(
                    302,
                    b"%PDF-1.4\nredirect body\n",
                    url=url,
                    headers=[("Location", location)],
                )
            },
        )
    )
    output_json = tmp_path / "summary.json"
    args = _args(
        root,
        output_json,
        as_of="2020-12-31",
        from_date="2020-07-01",
        to_date="2020-07-31",
        max_downloads=1,
    )
    code, stdout, stderr = _run(args, capsys, transport=transport)
    assert code == 0 and stderr == ""
    summary = json.loads(stdout)
    assert summary["selected"] == 1
    assert summary["fetched"] == 0
    assert summary["failed_total"] == 1
    assert summary["failed_by_reason"] == {"http_status": 1}
    assert [request[0] for request in transport.requests] == [DISCOVERY_URL, url]
    output_text = stdout + output_json.read_text(encoding="utf-8")
    assert location not in output_text
    assert not root.joinpath(*STORE_PARTS).exists()


def test_recover_batches_downloads_and_is_idempotent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _data_root(tmp_path)
    releases = [
        _release(date(2020, 1, day), f"ind_prs{day:02d}012020.pdf", f"text {day}")
        for day in (2, 3, 4)
    ]
    entries = [item[0] for item in releases]
    pdfs = {item[1]: item[2] for item in releases}
    transport = FakeTransport(_site_handler(entries, pdfs))
    extractor = _extractor_for(
        [(url, payload, text) for _, url, payload, text in releases]
    )
    output_json = tmp_path / "summary.json"
    base = _args(
        root,
        output_json,
        as_of="2020-12-31",
        from_date="2020-01-01",
        to_date="2020-12-31",
        max_downloads=2,
    )

    code, stdout, stderr = _run(base, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    first = json.loads(stdout)
    assert (first["selected"], first["fetched"], first["already_retained"]) == (3, 2, 0)
    assert first["remaining"] == 1
    assert len([r for r in transport.requests if r[0] != DISCOVERY_URL]) == 2
    assert {r[0] for r in transport.requests[1:]} == {
        releases[0][1],
        releases[1][1],
    }

    transport2 = FakeTransport(_site_handler(entries, pdfs))
    code, stdout, stderr = _run(base, capsys, transport=transport2, extractor=extractor)
    assert code == 0, stderr
    second = json.loads(stdout)
    assert (second["selected"], second["fetched"], second["already_retained"]) == (
        3,
        1,
        2,
    )
    assert second["remaining"] == 0
    assert {r[0] for r in transport2.requests[1:]} == {releases[2][1]}

    transport3 = FakeTransport(_site_handler(entries, pdfs))
    for _ in range(2):
        code, stdout, stderr = _run(
            base, capsys, transport=transport3, extractor=extractor
        )
        assert code == 0, stderr
        stable = json.loads(stdout)
        assert (stable["selected"], stable["fetched"], stable["already_retained"]) == (
            3,
            0,
            3,
        )
        assert stable["remaining"] == 0
        if _ == 0:
            first_summary_bytes = output_json.read_bytes()
        else:
            assert output_json.read_bytes() == first_summary_bytes
    assert len(transport3.requests) == 2
    assert all(url == DISCOVERY_URL for url, _headers in transport3.requests)


@pytest.mark.parametrize(
    "scenario",
    [
        "corrupt_raw",
        "corrupt_receipt_schema",
        "orphan_raw",
        "unexpected_file",
        "symlink_receipt",
        "symlink_store_dir",
    ],
)
def test_recover_validates_existing_store_before_network(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], scenario: str
) -> None:
    root = _data_root(tmp_path)
    entry, url, payload, text = _release(
        date(2020, 5, 7), "ind_prs07052020.pdf", "methodology"
    )
    transport = FakeTransport(_site_handler([entry], {url: payload}))
    extractor = _extractor_for([(url, payload, text)])
    output_json = tmp_path / "summary.json"
    base = _args(
        root,
        output_json,
        as_of="2020-12-31",
        from_date="2020-01-01",
        to_date="2020-12-31",
    )
    code, _stdout, stderr = _run(base, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    raw_path = _raw_path(root, payload)
    receipt_path = _receipt_path(root, date(2020, 5, 7), "ind_prs07052020.pdf")
    store = root.joinpath(*STORE_PARTS)
    if scenario == "corrupt_raw":
        raw_path.write_bytes(payload + b"tampered")
    elif scenario == "corrupt_receipt_schema":
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt["extra"] = "field"
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
    elif scenario == "orphan_raw":
        _write(store / "raw" / f"{'a' * 64}.pdf", b"%PDF-1.4\norphan")
    elif scenario == "unexpected_file":
        _write(store / "misc.txt", b"unexpected")
    elif scenario == "symlink_receipt":
        target = tmp_path / "outside-receipt.json"
        target.write_bytes(receipt_path.read_bytes())
        receipt_path.unlink()
        receipt_path.symlink_to(target)
    elif scenario == "symlink_store_dir":
        raw_path.unlink()
        receipt_path.unlink()
        (store / "raw").rmdir()
        outside = tmp_path / "outside-raw"
        outside.mkdir()
        (store / "raw").symlink_to(outside)
    snapshot = _tree(root)
    transport_after = FakeTransport(
        lambda _url, _headers: AssertionError("network called")
    )
    new_output = tmp_path / "summary2.json"
    args = _args(
        root,
        new_output,
        as_of="2020-12-31",
        from_date="2020-01-01",
        to_date="2020-12-31",
    )
    code, _stdout, stderr = _run(
        args, capsys, transport=transport_after, extractor=extractor
    )
    assert code == 2
    assert stderr.startswith("error: ")
    assert transport_after.requests == []
    assert not new_output.exists()
    assert _tree(root) == snapshot


@pytest.mark.parametrize(
    "case",
    [
        "inside_root",
        "symlink_output",
        "output_directory",
        "same_outputs",
        "overwrite_existing_ledger",
        "missing_data_root",
        "symlink_data_root",
    ],
)
def test_recover_rejects_output_containment_and_input_overwrites(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    root = _data_root(tmp_path)
    existing = _existing_ledger(tmp_path / "existing.csv")
    existing_bytes = existing.read_bytes()
    output_json = tmp_path / "summary.json"
    args = _args(
        root,
        output_json,
        as_of="2020-12-31",
        from_date="2020-01-01",
        to_date="2020-12-31",
    )
    if case == "inside_root":
        args = _args(
            root,
            root / "summary.json",
            as_of="2020-12-31",
            from_date="2020-01-01",
            to_date="2020-12-31",
        )
    elif case == "symlink_output":
        target = tmp_path / "target.json"
        target.write_bytes(b"old")
        link = tmp_path / "link.json"
        link.symlink_to(target)
        args = _args(
            root,
            link,
            as_of="2020-12-31",
            from_date="2020-01-01",
            to_date="2020-12-31",
        )
    elif case == "output_directory":
        directory = tmp_path / "outdir"
        directory.mkdir()
        args = _args(
            root,
            directory,
            as_of="2020-12-31",
            from_date="2020-01-01",
            to_date="2020-12-31",
        )
    elif case == "same_outputs":
        args = _args(
            root,
            output_json,
            as_of="2020-12-31",
            from_date="2020-01-01",
            to_date="2020-12-31",
            output_ledger=tmp_path / "combined.csv",
            output_pre2015=tmp_path / "combined.csv",
            existing_ledger=existing,
        )
    elif case == "overwrite_existing_ledger":
        args = _args(
            root,
            output_json,
            as_of="2020-12-31",
            from_date="2020-01-01",
            to_date="2020-12-31",
            output_ledger=existing,
            existing_ledger=existing,
        )
    elif case == "missing_data_root":
        args = _args(
            tmp_path / "missing-root",
            output_json,
            as_of="2020-12-31",
            from_date="2020-01-01",
            to_date="2020-12-31",
        )
    elif case == "symlink_data_root":
        link_root = tmp_path / "root-link"
        link_root.symlink_to(root)
        args = _args(
            link_root,
            output_json,
            as_of="2020-12-31",
            from_date="2020-01-01",
            to_date="2020-12-31",
        )
    transport = FakeTransport(lambda _url, _headers: AssertionError("network called"))
    code, stdout, stderr = _run(args, capsys, transport=transport)
    assert code == 2
    assert stdout == ""
    assert stderr.startswith("error: ")
    assert str(tmp_path) not in stderr
    assert transport.requests == []
    assert not output_json.exists()
    assert existing.read_bytes() == existing_bytes


@pytest.mark.parametrize(
    "output_name",
    ["output_json", "output_pre2015", "output_ledger"],
)
@pytest.mark.parametrize("ledger_kind", ["default", "explicit"])
def test_recover_rejects_all_outputs_colliding_with_protected_ledger(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    output_name: str,
    ledger_kind: str,
) -> None:
    recovery = _module()
    root = _data_root(tmp_path)
    explicit_existing = (
        _existing_ledger(tmp_path / "existing.csv")
        if ledger_kind == "explicit"
        else None
    )
    if explicit_existing is not None:
        protected = explicit_existing
    else:
        protected = Path(recovery.DEFAULT_EXISTING_LEDGER)
        assert protected.is_file()
    protected_before = protected.read_bytes()
    other_output = tmp_path / "other-output.json"
    output_json = other_output
    output_pre2015: Path | None = None
    output_ledger: Path | None = None
    if output_name == "output_json":
        output_json = protected
    elif output_name == "output_pre2015":
        output_pre2015 = protected
    else:
        output_ledger = protected
    args = _args(
        root,
        output_json,
        as_of="2020-12-31",
        from_date="2020-01-01",
        to_date="2020-12-31",
        output_ledger=output_ledger,
        output_pre2015=output_pre2015,
        existing_ledger=explicit_existing,
    )
    transport = FakeTransport(lambda _url, _headers: AssertionError("network called"))
    code, stdout, stderr = _run(args, capsys, transport=transport)
    assert code == 2
    assert stdout == ""
    assert stderr == "error: output path overwrites input\n"
    assert transport.requests == []
    assert protected.read_bytes() == protected_before
    if output_json != protected:
        assert not output_json.exists()


@pytest.mark.parametrize(
    "case",
    [
        "existing_hardlink_json_omitted",
        "existing_hardlink_pre2015",
        "existing_hardlink_ledger",
        "existing_parent_symlink_json_omitted",
        "output_symlink_existing",
        "output_symlink_default",
        "outputs_hardlink",
    ],
)
def test_recover_rejects_symlink_and_hardlink_output_collisions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    recovery = _module()
    root = _data_root(tmp_path)
    existing = _existing_ledger(tmp_path / "existing.csv")
    existing_before = existing.read_bytes()
    default_path = Path(recovery.DEFAULT_EXISTING_LEDGER)
    assert default_path.is_file()
    default_before = default_path.read_bytes()
    output_json = tmp_path / "summary.json"
    output_pre2015: Path | None = None
    output_ledger: Path | None = None
    existing_arg: Path | None = existing
    expected_error = "output path overwrites input"
    first_hardlink: Path | None = None
    if case == "existing_hardlink_json_omitted":
        alias = tmp_path / "existing-hardlink.csv"
        os.link(existing, alias)
        output_json = alias
    elif case == "existing_hardlink_pre2015":
        alias = tmp_path / "existing-hardlink.csv"
        os.link(existing, alias)
        output_pre2015 = alias
        output_ledger = tmp_path / "combined.csv"
    elif case == "existing_hardlink_ledger":
        alias = tmp_path / "existing-hardlink.csv"
        os.link(existing, alias)
        output_ledger = alias
    elif case == "existing_parent_symlink_json_omitted":
        link_dir = tmp_path / "data-link"
        link_dir.symlink_to(tmp_path)
        output_json = link_dir / "existing.csv"
    elif case == "output_symlink_existing":
        link = tmp_path / "existing-link.csv"
        link.symlink_to(existing)
        output_pre2015 = link
        output_ledger = tmp_path / "combined.csv"
        expected_error = "output path invalid"
    elif case == "output_symlink_default":
        link = tmp_path / "default-link.csv"
        link.symlink_to(default_path)
        output_json = link
        existing_arg = None
        expected_error = "output path invalid"
    elif case == "outputs_hardlink":
        first_hardlink = tmp_path / "first.csv"
        first_hardlink.write_bytes(b"first unchanged\n")
        second_hardlink = tmp_path / "second.csv"
        os.link(first_hardlink, second_hardlink)
        output_ledger = first_hardlink
        output_pre2015 = second_hardlink
        expected_error = "output paths conflict"
    args = _args(
        root,
        output_json,
        as_of="2020-12-31",
        from_date="2020-01-01",
        to_date="2020-12-31",
        output_ledger=output_ledger,
        output_pre2015=output_pre2015,
        existing_ledger=existing_arg,
    )
    transport = FakeTransport(lambda _url, _headers: AssertionError("network called"))
    code, stdout, stderr = _run(args, capsys, transport=transport)
    assert code == 2
    assert stdout == ""
    assert stderr == f"error: {expected_error}\n"
    assert transport.requests == []
    assert existing.read_bytes() == existing_before
    assert default_path.read_bytes() == default_before
    if output_json == tmp_path / "summary.json":
        assert not output_json.exists()
    if first_hardlink is not None:
        assert first_hardlink.read_bytes() == b"first unchanged\n"
        assert first_hardlink.read_bytes() == second_hardlink.read_bytes()


@pytest.mark.parametrize(
    "mutator",
    [
        lambda a: [],
        lambda a: ["fetch"],
        lambda a: ["recover"],
        lambda a: ["recover", "--data-root", "x"],
        lambda a: [
            "recover",
            "--data-root",
            "{root}",
            "--as-of",
            "2020-13-01",
            "--output-json",
            "{out}",
        ],
        lambda a: [
            "recover",
            "--data-root",
            "{root}",
            "--as-of",
            "2020-12-31",
            "--from-date",
            "2020-12-31",
            "--to-date",
            "2020-01-01",
            "--output-json",
            "{out}",
        ],
        lambda a: [
            "recover",
            "--data-root",
            "{root}",
            "--as-of",
            "2020-12-31",
            "--to-date",
            "2021-01-01",
            "--output-json",
            "{out}",
        ],
        lambda a: [
            "recover",
            "--data-root",
            "{root}",
            "--as-of",
            "2020-12-31",
            "--max-downloads",
            "0",
            "--output-json",
            "{out}",
        ],
        lambda a: [
            "recover",
            "--data-root",
            "{root}",
            "--as-of",
            "2020-12-31",
            "--max-downloads",
            "1001",
            "--output-json",
            "{out}",
        ],
        lambda a: [
            "recover",
            "--data-root",
            "{root}",
            "--as-of",
            "2020-12-31",
            "--user-agent",
            "bad\nheader",
            "--output-json",
            "{out}",
        ],
    ],
)
def test_cli_rejects_invalid_arguments_without_network(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mutator: Any
) -> None:
    root = _data_root(tmp_path)
    out = tmp_path / "summary.json"
    raw_args = mutator([])
    if raw_args:
        args = [
            item.replace("{root}", str(root)).replace("{out}", str(out))
            for item in raw_args
        ]
    else:
        args = []
    transport = FakeTransport(lambda _url, _headers: AssertionError("network called"))
    code, stdout, stderr = _run(args, capsys, transport=transport)
    assert code == 2
    assert stdout == ""
    assert stderr.startswith("error: ")
    assert "Traceback" not in stderr
    assert transport.requests == []
    assert not out.exists()


# ---------------------------------------------------------------------------
# Text extraction failure handling and parser behavior
# ---------------------------------------------------------------------------


def test_production_pdf_text_uses_pdftotext_layout_with_bounded_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recovery = _module()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "pdftotext"
    fake.write_text("#!/bin/sh\necho 'Synthetic layout text'\n", encoding="utf-8")
    fake.chmod(0o755)
    pdf = tmp_path / "synthetic.pdf"
    pdf.write_bytes(b"%PDF-1.4\nsynthetic\n")
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    assert recovery.extract_pdf_text(pdf) == "Synthetic layout text\n"

    slow = bin_dir / "pdftotext"
    slow.write_text("#!/bin/sh\nexec sleep 5\n", encoding="utf-8")
    slow.chmod(0o755)
    monkeypatch.setattr(recovery, "PDFTOTEXT_TIMEOUT_SECONDS", 0.1)
    assert recovery.extract_pdf_text(pdf) is None

    slow.unlink()
    assert recovery.extract_pdf_text(pdf) is None


@pytest.mark.parametrize("mode", ["none", "empty", "raises"])
def test_text_unavailable_is_counted_and_cannot_supply_proof_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mode: str
) -> None:
    root = _data_root(tmp_path)
    entry, url, payload, _text = _release(
        date(2013, 4, 1), "ind_prs01042013.pdf", "unused"
    )
    transport = FakeTransport(_site_handler([entry], {url: payload}))

    def extractor(_path: Path) -> str | None:
        if mode == "none":
            return None
        if mode == "empty":
            return "   \n\t"
        raise RuntimeError(f"secret {tmp_path}")

    output_json = tmp_path / "summary.json"
    pre2015 = tmp_path / "pre2015.csv"
    args = _args(
        root,
        output_json,
        as_of="2014-12-31",
        from_date="2010-01-01",
        to_date="2014-12-31",
        output_pre2015=pre2015,
    )
    code, stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    summary = json.loads(stdout)
    assert summary["failures"]["text_unavailable_by_year"] == {"2013": 1}
    assert summary["pre2015_proof_complete"] is False
    assert summary["2015_plus_complete"] is False
    assert summary["change_rows"]["parsed_total"] == 0
    assert pre2015.read_text(encoding="utf-8") == ",".join(PRE2015_HEADER) + "\n"
    assert str(tmp_path) not in stdout
    assert "secret" not in stdout


def test_parser_recognizes_target_aliases_and_rejects_lookalike_indices() -> None:
    recovery = _module()
    cases = [
        ("S&P CNX 500 Index", "nifty500"),
        ("CNX 500", "nifty500"),
        ("Nifty 500 index", "nifty500"),
        ("1) S&P CNX 200 Index", "nifty200"),
        ("a) CNX 200", "nifty200"),
        ("4. NIFTY 200 Index", "nifty200"),
    ]
    for heading, expected_index in cases:
        text = (
            f"{heading}\n\n"
            "The following company is being excluded:\n\n"
            " Sr. No.   Company Name   Symbol\n"
            "   1       Alpha Ltd.     ALPHA\n\n"
            "The Index Maintenance Sub-Committee decided the change shall become "
            "effective from June 15, 2020.\n"
        )
        result = recovery.parse_release_text(
            text,
            published=date(2020, 6, 1),
            source_url=_official("ind_prs01062020.pdf"),
        )
        assert result.status == "target", (heading, result)
        assert [row.index for row in result.rows] == [expected_index]
        assert [row.symbol for row in result.rows] == ["ALPHA"]

    for heading in (
        "1) CNX 500 Shariah Index",
        "2) CNX 500 Equal Weight Index",
        "3) Nifty 500 Shariah",
        "4) Nifty500 Multicap 50:25:25",
        "5) CNX 200 Equal Weight",
    ):
        text = (
            f"{heading}\n\n"
            "The following company is being excluded:\n\n"
            " Sr. No.   Company Name   Symbol\n"
            "   1       Alpha Ltd.     ALPHA\n\n"
            "The change shall become effective from June 15, 2020.\n"
        )
        result = recovery.parse_release_text(
            text,
            published=date(2020, 6, 1),
            source_url=_official("ind_prs01062020.pdf"),
        )
        assert result.status == "non_target", (heading, result)
        assert result.rows == ()
        assert result.failures == ()


def test_parser_multi_section_page_breaks_wrapped_names_and_other_indices() -> None:
    recovery = _module()
    text = """       IISL
       INDIA INDEX SERVICES & PRODUCTS LIMITED

                                  PRESS RELEASE

The Index Maintenance Sub-Committee has decided to make the following changes in
various indices in this regard which will become effective from December 7, 2011:

1) CNX 200 Index

The following company is being excluded:

  Sr. No.   Company Name                              Symbol
    1       Indiabulls Real Estate Limited               IBREALEST

The following company is being included:

  Sr. No.   Company Name                              Symbol
    1       Redington (India) Limited                    REDINGTON


2) S&P CNX 500 Index

The following companies are being excluded:

  Sr. No.   Company Name                                Symbol
    1       Zee Entertainment Enterprises Ltd.            ZEEL
    2       Reliance Natural Resources Ltd.               RNRL

The following companies are being included:

  Sr. No.   Company Name                                Symbol
   1        Jubilant Foodworks Ltd.                       JUBLFOOD
   2        Housing Development and Infrastructure        HDIL
            Ltd.
\x0c  Sr. No.   Company Name                              Symbol
   3        Wipro Limited                                 WIPRO

3) CNX Midcap Index

The following company is being excluded:

  Sr. No.   Company Name                              Symbol
    1       Indiabulls Real Estate Limited               IBREALEST

The following company is being included:

  Sr. No.   Company Name                              Symbol
    1       Dish TV India Limited                        DISHTV

4) CNX 500 Shariah Index

The following company is being excluded:

  Sr. No.   Company Name                              Symbol
    1       Indiabulls Real Estate Limited               IBREALEST

Place: Mumbai
Date: December 1, 2011
"""
    result = recovery.parse_release_text(
        text, published=date(2011, 12, 1), source_url=_official("ind_prs01122011.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    rows = result.rows
    assert [(row.index, row.state_change, row.symbol) for row in rows] == [
        ("nifty200", "remove", "IBREALEST"),
        ("nifty200", "add", "REDINGTON"),
        ("nifty500", "remove", "ZEEL"),
        ("nifty500", "remove", "RNRL"),
        ("nifty500", "add", "JUBLFOOD"),
        ("nifty500", "add", "HDIL"),
        ("nifty500", "add", "WIPRO"),
    ]
    hdil = rows[5]
    assert hdil.company_name == "Housing Development and Infrastructure Ltd."
    assert hdil.effective == date(2011, 12, 7)
    assert isinstance(hdil.source_text_line, int)
    assert hdil.source_text_line > 0
    assert all(row.effective == date(2011, 12, 7) for row in rows)


def test_parser_prose_only_optional_symbols_and_per_row_effective_dates() -> None:
    recovery = _module()
    text = """The Index Maintenance Sub-Committee has decided to make the following
changes in CNX 500 index as per the effective dates given below:

The following companies are being excluded:

 Sr. No.    Company Name                      Symbol           Effective Date
    1       Zuari Industries Limited          ZUARIAGRO        April 9, 2012
    2       Alfa Laval (India) Limited        ALFALAVAL        April 12, 2012

The following company is being included:

 Sr. No.    Company Name                      Effective Date
    1       United Breweries (Holdings)                        April 9, 2012
            Limited

Place: Mumbai
Date: April 4, 2012
"""
    result = recovery.parse_release_text(
        text, published=date(2012, 4, 4), source_url=_official("ind_prs04042012.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    rows = result.rows
    assert [(row.state_change, row.symbol, row.effective) for row in rows] == [
        ("remove", "ZUARIAGRO", date(2012, 4, 9)),
        ("remove", "ALFALAVAL", date(2012, 4, 12)),
        ("add", None, date(2012, 4, 9)),
    ]
    assert rows[2].company_name == "United Breweries (Holdings) Limited"
    assert all(row.index == "nifty500" for row in rows)


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("which will become effective from December 7, 2011.", date(2011, 12, 7)),
        ("w.e.f. January 23, 2013.", date(2013, 1, 23)),
        ("shall come into effect from September 8, 2014.", date(2014, 9, 8)),
        ("to be effective March 19,2013.", date(2013, 3, 19)),
        ("become effective from 31st January 2013.", date(2013, 1, 31)),
        ("with effect on October 7, 2010.", date(2010, 10, 7)),
    ],
)
def test_parser_effective_date_phrase_variants(phrase: str, expected: date) -> None:
    recovery = _module()
    text = f"""S&P CNX 500 Index

The following company is being excluded:

  Sr. No. Company Name            Symbol
    1     Alpha Ltd.              ALPHA

The Index Maintenance Sub-Committee decided the changes {phrase}
"""
    result = recovery.parse_release_text(
        text, published=date(2010, 1, 1), source_url=_official("ind_prs01012010.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [row.effective for row in result.rows] == [expected]


def test_parser_row_effective_date_overrides_release_effective_date() -> None:
    recovery = _module()
    text = """S&P CNX 500 Index

The Index Maintenance Sub-Committee decided the change shall become effective from
April 1, 2012.

The following company is being excluded:

  Sr. No. Company Name          Symbol      Effective Date
    1     Alpha Ltd.            ALPHA       April 9, 2012

Place: Mumbai
Date: March 30, 2012
"""
    result = recovery.parse_release_text(
        text, published=date(2012, 3, 30), source_url=_official("ind_prs30032012.pdf")
    )
    assert result.status == "target", result
    assert [row.effective for row in result.rows] == [date(2012, 4, 9)]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (
            "S&P CNX 500 Index\n\n"
            "The following company is being excluded:\n\n"
            " Sr. No. Company Name Symbol\n 1 Alpha Ltd. ALPHA\n",
            "effective_date_missing",
        ),
        (
            "S&P CNX 500 Index\n\n"
            "The Index Maintenance Sub-Committee decided changes shall be effective from "
            "June 15, 2020 and also effective from June 20, 2020.\n\n"
            "The following company is being excluded:\n\n"
            " Sr. No. Company Name Symbol\n 1 Alpha Ltd. ALPHA\n",
            "ambiguous_effective_date",
        ),
        (
            "S&P CNX 500 Index\n\n"
            "The changes shall become effective from June 1, 2020.\n\n"
            "The following company is being excluded:\n\n"
            " Sr. No. Company Name Symbol\n 1 Alpha Ltd. ALPHA\n",
            "effective_not_after_published",
        ),
        (
            "S&P CNX 500 Index\n\n"
            "The changes shall become effective from June 15, 2020.\n\n"
            "The following company is being excluded:\n\n"
            " Sr. No. Company Name Symbol\n 1 Alpha Ltd. not-a-symbol\n",
            "malformed_target_row",
        ),
        (
            "S&P CNX 500 Index\n\n"
            "The changes shall become effective from June 15, 2020.\n\n"
            "The following company is being excluded:\n\n"
            " Sr. No. Company Name Symbol Effective Date\n 1 Alpha Ltd. ALPHA someday\n",
            "malformed_effective_date",
        ),
        (
            "S&P CNX 500 Index\n\n"
            "The changes shall become effective from June 15, 2020.\n\n"
            "The following company is being excluded:\n\n"
            " Sr. No. Company Name Symbol\n 1\n",
            "malformed_target_row",
        ),
        (
            "S&P CNX 500 Index\n\n"
            "The changes shall become effective from June 15, 2020.\n\n"
            "The following companies are being excluded:\n\n"
            " Sr. No. Company Name Symbol\n"
            " 1 Alpha Ltd. ALPHA\n"
            " not a valid table line\n"
            " 2 Beta Ltd. BETA\n",
            "malformed_target_row",
        ),
    ],
)
def test_parser_fails_closed_on_missing_ambiguous_or_malformed_target_rows(
    body: str, reason: str
) -> None:
    recovery = _module()
    result = recovery.parse_release_text(
        body, published=date(2020, 6, 1), source_url=_official("ind_prs01062020.pdf")
    )
    assert result.status == "failed", result
    assert result.rows == ()
    assert reason in result.failures


def test_parser_failed_target_section_discards_all_rows_from_release() -> None:
    recovery = _module()
    text = """S&P CNX 500 Index

The changes shall become effective from June 15, 2020.

The following company is being excluded:

  Sr. No. Company Name    Symbol
    1     Alpha Ltd.      ALPHA

S&P CNX 200 Index

The changes shall become effective from June 15, 2020.

The following company is being excluded:

  Sr. No. Company Name    Symbol
    1     Beta Ltd.       beta
"""
    result = recovery.parse_release_text(
        text, published=date(2020, 6, 1), source_url=_official("ind_prs01062020.pdf")
    )
    assert result.status == "failed"
    assert result.rows == ()
    assert "malformed_target_row" in result.failures


def test_parser_ignores_methodology_licensing_screening_and_launch_prose() -> None:
    recovery = _module()
    notices = [
        """Change in Index computation methodology of various indices w.e.f. October 11, 2010
The following indices are currently computed by IISL using full market capitalization:

        1.   S&P CNX 500 Index
        2.   S&P CNX Industry Indices
        3.   CNX Energy Index

        11. S&P CNX 500 Shariah Index
        12. Nifty Midcap 50 Index

With effect from October 11, 2010, these indices will be calculated using free float
market capitalization methodology.
""",
        """The licensing arrangement between IISL and S&P has expired with effect from 31st January 2013.
Accordingly the following IISL indices have been renamed as follows:

Earlier Name                           Revised Name
S&P CNX 500 Index                      CNX 500 Index
S&P CNX 500 Shariah Index              CNX 500 Shariah Index
""",
        """Change in Screening Partner for CNX Shariah Indices
IISL owns and manages CNX Nifty Shariah and CNX 500 Shariah indices.
Effective May 27, 2013, Taqwaa Advisory would screen stocks for CNX 500 Shariah indices.
""",
        """LAUNCH OF CNX 200 AND CNX MEDIA INDEX
The CNX 200 Index is designed to provide exposure to 200 companies.
Selection Criteria:
The criteria for the CNX 200 Index include the following:
   1. Companies must rank within the top 500 companies.
The index will be launched with effect from July 19, 2011.
""",
        """No changes are being made to Nifty 500, Nifty 200 or Nifty 500 Shariah indices
on account of the semi-annual review. Other index changes are listed in the annexure.
""",
    ]
    for text in notices:
        result = recovery.parse_release_text(
            text,
            published=date(2013, 1, 1),
            source_url=_official("ind_prs01012013.pdf"),
        )
        assert result.status == "non_target", (result, text[:60])
        assert result.rows == ()
        assert result.failures == ()


def test_parser_revision_reschedules_with_cancellation_rows() -> None:
    recovery = _module()
    text = """       IISL
       INDIA INDEX SERVICES & PRODUCTS LIMITED

                                    PRESS RELEASE

This is with reference to the press release issued by IISL on May 07, 2020
regarding changes in various indices effective May 15, 2020.

Pursuant to a change in the trading holiday, the proposed changes in the indices shall be
effective May 18, 2020 instead of May 15, 2020.

The details of the changes are provided in annexure 1.

Place: Mumbai
Date: May 13, 2020

Annexure 1:

The following changes in various indices are to be effective from May 18, 2020:

1) CNX 200 Index

The following company is being excluded:

 Sr. No.                 Company Name                          Symbol
    1      Welspun Corp Limited                            WELCORP

The following company is being included:

 Sr. No.                  Company Name                          Symbol
    1      Indiabulls Housing Finance Limited              IBULHSGFIN

2) CNX 500 Index

The following companies are being excluded:

 Sr. No.                  Company Name                         Symbol
    1      Fresenius Kabi Oncology Limited                 FKONCO
    2      Welspun Corp Limited                            WELCORP

The following companies are being included:

 Sr. No.                   Company Name                         Symbol
    1      Future Retail Limited                           FRL
    2      Raj Television Network Limited                  RAJTV

4) CNX Metal Index

The following company is being excluded:

 Sr. No.                 Company Name          Symbol
    1      Welspun Corp Limited            WELCORP
"""
    result = recovery.parse_release_text(
        text, published=date(2020, 5, 13), source_url=_official("ind_prs13052020.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    rows = result.rows
    keyed = [(row.index, row.effective, row.state_change, row.symbol) for row in rows]
    assert keyed == [
        ("nifty200", date(2020, 5, 18), "remove", "WELCORP"),
        ("nifty200", date(2020, 5, 18), "add", "IBULHSGFIN"),
        ("nifty500", date(2020, 5, 18), "remove", "FKONCO"),
        ("nifty500", date(2020, 5, 18), "remove", "WELCORP"),
        ("nifty500", date(2020, 5, 18), "add", "FRL"),
        ("nifty500", date(2020, 5, 18), "add", "RAJTV"),
        ("nifty200", date(2020, 5, 15), "cancel_remove", "WELCORP"),
        ("nifty200", date(2020, 5, 15), "cancel_add", "IBULHSGFIN"),
        ("nifty500", date(2020, 5, 15), "cancel_remove", "FKONCO"),
        ("nifty500", date(2020, 5, 15), "cancel_remove", "WELCORP"),
        ("nifty500", date(2020, 5, 15), "cancel_add", "FRL"),
        ("nifty500", date(2020, 5, 15), "cancel_add", "RAJTV"),
    ]
    assert all(row.published == date(2020, 5, 13) for row in rows)
    assert {row.company_name for row in rows} == {
        "Welspun Corp Limited",
        "Indiabulls Housing Finance Limited",
        "Fresenius Kabi Oncology Limited",
        "Future Retail Limited",
        "Raj Television Network Limited",
    }


def test_parser_combined_revocation_table_handles_targets_and_wrapping() -> None:
    recovery = _module()
    text = """PRESS RELEASE
Mumbai, March 19, 2024

Replacements in indices

The Index Maintenance Sub-Committee (Equity) of NSE Indices Limited has decided to make
changes in various indices as listed hereunder. These changes shall become effective from
March 28, 2024 (close of March 27, 2024).

Following changes shall be made in various indices as a result of revocation:

      Sr.
          Index Name              Security Name                     Symbol            Remarks
      No.
                               Indian Renewable Energy Dev.
                                                                    IREDA             Inclusion revoked
       1    Nifty 500          Agency Ltd.
                               V-Guard Industries Ltd.              VGUARD            Exclusion revoked
      2     Nifty Midcap 150   BSE Ltd.                             BSE               Inclusion
\x0c Sr.
     Index Name               Security Name                    Symbol             Remarks
 No.
                            Indian Renewable Energy Dev.
                                                               IREDA              Inclusion revoked
     3   Nifty 200          Agency Ltd.
                            BSE Ltd.                           BSE                Inclusion
      4    Nifty 500 Shariah  Prism Johnson Ltd.                 PRSMJOHNSN         Exclusion

*On account of inclusion in Nifty Midcap 150.
"""
    result = recovery.parse_release_text(
        text, published=date(2024, 3, 19), source_url=_official("ind_prs19032024.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    rows = result.rows
    projected = [
        (row.index, row.effective, row.state_change, row.symbol) for row in rows
    ]
    assert projected == [
        ("nifty500", date(2024, 3, 28), "cancel_add", "IREDA"),
        ("nifty500", date(2024, 3, 28), "cancel_remove", "VGUARD"),
        ("nifty200", date(2024, 3, 28), "cancel_add", "IREDA"),
        ("nifty200", date(2024, 3, 28), "add", "BSE"),
    ]
    assert all(row.published == date(2024, 3, 19) for row in rows)
    assert rows[0].company_name == "Indian Renewable Energy Dev. Agency Ltd."
    assert rows[1].company_name == "V-Guard Industries Ltd."


def test_parser_combined_revocation_table_rejects_unknown_remark() -> None:
    recovery = _module()
    text = """PRESS RELEASE
Mumbai, March 19, 2024

These changes shall become effective from March 28, 2024.

 Sr.
     Index Name      Security Name       Symbol      Remarks
 No.
  1  Nifty 500       Alpha Ltd.          ALPHA       Inclusion maybe
"""
    result = recovery.parse_release_text(
        text, published=date(2024, 3, 19), source_url=_official("ind_prs19032024.pdf")
    )
    assert result.status == "failed"
    assert result.rows == ()
    assert "malformed_combined_remark" in result.failures


def test_parser_index_list_prose_notices() -> None:
    recovery = _module()
    exclusion = """PRESS RELEASE
Mumbai, February 06, 2025

Exclusion of ITC Hotels Ltd. from Nifty indices

NSE Indices Limited vide its press release dated December 30, 2024 had announced inclusion of
ITC Hotels Ltd. with a dummy symbol “DUMMYITC” on account of demerger of hotel business
in various indices effective from January 06, 2025 (close of January 03, 2025). After the
demerger, ITC Hotels Ltd. (ITCHOTELS) was listed on January 29, 2025 at NSE.

In accordance with the index methodology, the Index Maintenance Sub-Committee (Equity) of
NSE Indices Ltd. has decided to exclude ITC Hotels Ltd. (ITCHOTELS) from various indices
as listed hereunder effective from February 10, 2025 (close of February 07, 2025).

       Sr. No.   Index Name
          1      Nifty 50
          2      Nifty 200
          3      Nifty 500
          4      Nifty500 Multicap 50:25:25
          5      Nifty 500 Shariah
"""
    result = recovery.parse_release_text(
        exclusion,
        published=date(2025, 2, 6),
        source_url=_official("ind_prs06022025_1.pdf"),
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.effective, row.state_change, row.symbol, row.company_name)
        for row in result.rows
    ] == [
        ("nifty200", date(2025, 2, 10), "remove", "ITCHOTELS", "ITC Hotels Ltd."),
        ("nifty500", date(2025, 2, 10), "remove", "ITCHOTELS", "ITC Hotels Ltd."),
    ]

    inclusion = """PRESS RELEASE
Mumbai, April 02, 2025

Corporate Action Adjustment for Siemens Ltd. in Nifty indices

NSE vide its circular dated April 02, 2025 has announced special pre-open session for
Siemens Ltd. (SIEMENS) on account of demerger of company’s Energy business into the
Siemens Energy India Ltd.

In accordance with the index methodology, demerged entity Siemens Energy India Ltd. (with a
dummy Symbol “DUMMYSIEMS”) shall be included at zero price without divisor adjustment in
following indices effective from April 07, 2025 (close of April 04, 2025).

       Sr. No.                    Index Name
          1      Nifty 100
          2      Nifty 200
          3      Nifty 500
          4      Nifty500 Equal Weight
"""
    result = recovery.parse_release_text(
        inclusion,
        published=date(2025, 4, 2),
        source_url=_official("ind_prs02042025.pdf"),
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.effective, row.state_change, row.symbol, row.company_name)
        for row in result.rows
    ] == [
        (
            "nifty200",
            date(2025, 4, 7),
            "add",
            "DUMMYSIEMS",
            "Siemens Energy India Ltd.",
        ),
        (
            "nifty500",
            date(2025, 4, 7),
            "add",
            "DUMMYSIEMS",
            "Siemens Energy India Ltd.",
        ),
    ]

    multiple = """PRESS RELEASE
Mumbai, June 17, 2026

Exclusion of Vedanta Power Ltd. and Vedanta Iron and Steel Ltd. from Nifty Indices

The Index Maintenance Sub-Committee (Equity) of NSE Indices Ltd. has decided to exclude
Vedanta Power Ltd. (VEDPOWER) and Vedanta Iron and Steel Ltd. (VISL) from various indices
as listed hereunder effective from June 19, 2026 (close of June 18, 2026).

       Sr. No.                      Index Name
          1      Nifty 100
          2      Nifty 200
          3      Nifty 500
"""
    result = recovery.parse_release_text(
        multiple,
        published=date(2026, 6, 17),
        source_url=_official("ind_prs17062026.pdf"),
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.state_change, row.symbol, row.company_name)
        for row in result.rows
    ] == [
        ("nifty200", "remove", "VEDPOWER", "Vedanta Power Ltd."),
        ("nifty200", "remove", "VISL", "Vedanta Iron and Steel Ltd."),
        ("nifty500", "remove", "VEDPOWER", "Vedanta Power Ltd."),
        ("nifty500", "remove", "VISL", "Vedanta Iron and Steel Ltd."),
    ]

    non_target = """PRESS RELEASE
Mumbai, June 17, 2026

Exclusion of Example Ltd. (EXAMPLE) from Nifty indices

The Index Maintenance Sub-Committee has decided to exclude Example Ltd. (EXAMPLE) from
various indices as listed hereunder effective from June 19, 2026.

       Sr. No.                      Index Name
          1      Nifty 50
          2      Nifty Midcap 150
"""
    result = recovery.parse_release_text(
        non_target,
        published=date(2026, 6, 17),
        source_url=_official("ind_prs17062026_1.pdf"),
    )
    assert result.status == "non_target"
    assert result.rows == ()
    assert result.failures == ()


def test_parser_index_list_prose_failure_emits_no_partial_rows() -> None:
    recovery = _module()
    text = """PRESS RELEASE
Mumbai, February 06, 2025

Exclusion of ITC Hotels Ltd. from Nifty indices

The Index Maintenance Sub-Committee has decided to exclude ITC Hotels Ltd. from various
indices as listed hereunder effective from February 10, 2025.

       Sr. No.   Index Name
          1      Nifty 200
          2      Nifty 500
"""
    result = recovery.parse_release_text(
        text, published=date(2025, 2, 6), source_url=_official("ind_prs06022025_1.pdf")
    )
    assert result.status == "failed"
    assert result.rows == ()
    assert "prose_change_unparseable" in result.failures


def test_parser_accepts_scrip_name_header_and_scrips_phrasing() -> None:
    recovery = _module()
    text = """PRESS RELEASE
Date: August 12, 2016

1) Nifty 200 Index

The following scrips are being excluded:

 Sr. No.                   Scrip Name                        Symbol
    1    Alpha Industries Ltd.                            ALPHAIND
    2    Beta Holdings Ltd.                               BETAHOLD

The following scrips are being included:

 Sr. No.                   Scrip Name                        Symbol
    1    Gamma Enterprises Ltd.                           GAMMAENT

2) Nifty 500 Index

The following scrips are being excluded:

 Sr. No.                   Scrip Name                        Symbol
    1    Alpha Industries Ltd.                            ALPHAIND

The following scrips are being included:

 Sr. No.                   Scrip Name                        Symbol
    1    Gamma Enterprises Ltd.                           GAMMAENT

These changes shall become effective from September 30, 2016 (close of September 29, 2016).
"""
    result = recovery.parse_release_text(
        text, published=date(2016, 8, 12), source_url=_official("ind_prs12082016.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.state_change, row.symbol, row.company_name, row.effective)
        for row in result.rows
    ] == [
        ("nifty200", "remove", "ALPHAIND", "Alpha Industries Ltd.", date(2016, 9, 30)),
        ("nifty200", "remove", "BETAHOLD", "Beta Holdings Ltd.", date(2016, 9, 30)),
        ("nifty200", "add", "GAMMAENT", "Gamma Enterprises Ltd.", date(2016, 9, 30)),
        ("nifty500", "remove", "ALPHAIND", "Alpha Industries Ltd.", date(2016, 9, 30)),
        ("nifty500", "add", "GAMMAENT", "Gamma Enterprises Ltd.", date(2016, 9, 30)),
    ]


def test_parser_ignores_isolated_page_number_footer_lines_in_tables() -> None:
    recovery = _module()
    text = """Nifty 500 Index

The changes shall become effective from January 23, 2017.

The following companies are being excluded:

 Sr. No. Company Name                     Symbol
   1     Alpha Industries Ltd.             ALPHAIND
   2     Beta Holdings Ltd.                BETAHOLD
                                                                                1
\x0c
 Sr. No. Company Name                     Symbol
   3     Gamma Enterprises Ltd.            GAMMAENT
                                                                                2

Place: Mumbai
Date: January 16, 2017
"""
    result = recovery.parse_release_text(
        text, published=date(2017, 1, 16), source_url=_official("ind_prs16012017.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [(row.state_change, row.symbol) for row in result.rows] == [
        ("remove", "ALPHAIND"),
        ("remove", "BETAHOLD"),
        ("remove", "GAMMAENT"),
    ]
    malformed = """Nifty 500 Index

The changes shall become effective from January 23, 2017.

The following companies are being excluded:

 Sr. No. Company Name                     Symbol
   1     Alpha Industries Ltd.             ALPHAIND
   2
"""
    failed = recovery.parse_release_text(
        malformed,
        published=date(2017, 1, 16),
        source_url=_official("ind_prs16012017.pdf"),
    )
    assert failed.status == "failed"
    assert failed.rows == ()
    assert "malformed_target_row" in failed.failures


def test_parser_reassembles_row_serial_with_wrapped_company_around_symbol() -> None:
    recovery = _module()
    text = """Nifty 500 Index

The changes shall become effective from February 28, 2022.

The following companies are being excluded:

 Sr. No.                     Company Name                Symbol
    1       JK Tyre & Industries Ltd.                   JKTYRE
              Wrapped Controls - Hitachi Air Conditioning India
       2                                                           WRAPCO
              Ltd.
    3       Kaveri Seed Company Ltd.                    KSCL
"""
    result = recovery.parse_release_text(
        text, published=date(2022, 2, 24), source_url=_official("ind_prs24022022_1.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.state_change, row.symbol, row.company_name) for row in result.rows
    ] == [
        ("remove", "JKTYRE", "JK Tyre & Industries Ltd."),
        (
            "remove",
            "WRAPCO",
            "Wrapped Controls - Hitachi Air Conditioning India Ltd.",
        ),
        ("remove", "KSCL", "Kaveri Seed Company Ltd."),
    ]
    malformed = """Nifty 500 Index

The changes shall become effective from February 28, 2022.

The following company is being excluded:

 Sr. No.                     Company Name                Symbol
    1                                                           ONLYONE
"""
    failed = recovery.parse_release_text(
        malformed,
        published=date(2022, 2, 24),
        source_url=_official("ind_prs24022022_1.pdf"),
    )
    assert failed.status == "failed"
    assert failed.rows == ()
    assert "malformed_target_row" in failed.failures


def test_parser_target_sections_resolve_preamble_clause_dates_by_index_name() -> None:
    recovery = _module()
    text = """PRESS RELEASE
Date: January 23, 2015

The Index Maintenance Sub-Committee has decided to make the following change in the
indices on account of proposed scheme of demerger.

The changes in CNX 200, CNX 500, CNX Midcap and CNX Alpha index shall be effective
from February 2, 2015 (close of January 30, 2015) and change in Nifty Midcap 50 index
shall be effective from February 23, 2015 (close of February 20, 2015).

1. CNX 200 index:

The following company is being excluded:
 Sr. No.               Company Name                       Symbol
    1      Arvind Ltd.                                 ARVIND

The following company is being included:
 Sr. No.               Company Name                       Symbol
    1      CRISIL Ltd.                                 CRISIL

2. CNX 500 index:

The following company is being excluded:
 Sr. No.               Company Name                       Symbol
    1      Arvind Ltd.                                 ARVIND

The following company is being included:
 Sr. No.               Company Name                       Symbol
    1      La Opala RG Ltd.                            LAOPALA

3. Nifty Midcap 50 index:

The following company is being excluded:
 Sr. No.               Company Name                       Symbol
    1      Arvind Ltd.                                 ARVIND
"""
    result = recovery.parse_release_text(
        text, published=date(2015, 1, 23), source_url=_official("ind_prs23012015.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.state_change, row.symbol, row.effective) for row in result.rows
    ] == [
        ("nifty200", "remove", "ARVIND", date(2015, 2, 2)),
        ("nifty200", "add", "CRISIL", date(2015, 2, 2)),
        ("nifty500", "remove", "ARVIND", date(2015, 2, 2)),
        ("nifty500", "add", "LAOPALA", date(2015, 2, 2)),
    ]


def test_parser_target_sections_resolve_lettered_group_effective_dates() -> None:
    recovery = _module()
    text = """PRESS RELEASE
Date: March 18, 2015

A. Replacements effective March 24, 2015 (close of March 23, 2015):

(1)    CNX 500 Index:

The following company is being excluded:
 Sr. No. Company Name                                    Symbol
   1     Balkrishna Industries Ltd.                      BALKRISIND

The following company is being included:
 Sr. No. Company Name                                    Symbol
   1     ITD Cementation India Ltd.                      ITDCEM

B. Replacements effective March 27, 2015 (close of March 26, 2015):

(1)    CNX 200 Index

The following company is being excluded:
  Sr. No. Company Name                                 Symbol
     1    CMC Ltd.                                     CMC

The following company is being included:
  Sr. No. Company Name                                   Symbol
    1     Cox & Kings Ltd.                               COX&KINGS

(2)    CNX 500 Index

The following companies are being excluded:
 Sr. No.   Company Name                         Symbol
   1       CMC Ltd.                             CMC
   2       Mastek Ltd.                          MASTEK

The following companies are being included:
 Sr. No.   Company Name                         Symbol
   1       Mayur Uniquoters Ltd.                MAYURUNIQ
   2       Suven Life Sciences Ltd.             SUVEN
"""
    result = recovery.parse_release_text(
        text, published=date(2015, 3, 18), source_url=_official("ind_prs18032015_2.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.state_change, row.symbol, row.effective) for row in result.rows
    ] == [
        ("nifty500", "remove", "BALKRISIND", date(2015, 3, 24)),
        ("nifty500", "add", "ITDCEM", date(2015, 3, 24)),
        ("nifty200", "remove", "CMC", date(2015, 3, 27)),
        ("nifty200", "add", "COX&KINGS", date(2015, 3, 27)),
        ("nifty500", "remove", "CMC", date(2015, 3, 27)),
        ("nifty500", "remove", "MASTEK", date(2015, 3, 27)),
        ("nifty500", "add", "MAYURUNIQ", date(2015, 3, 27)),
        ("nifty500", "add", "SUVEN", date(2015, 3, 27)),
    ]


def test_parser_target_section_inherits_trailing_group_effective_date() -> None:
    recovery = _module()
    text = """PRESS RELEASE
September 07, 2020

A. Replacement of stock on account of shifting to Z category

NSE vide its circular dated September 04, 2020 has announced shifting of securities to Z
category effective from September 14, 2020.

1)         NIFTY 500

The following company is being excluded:
     Sr. No.                 Company Name                          Symbol
       1     Asahi India Glass Ltd.                            ASAHIINDIA

The following company is being included:
     Sr. No.                Company Name                            Symbol
       1     JTEKT India Ltd.                                  JTEKTINDIA

2)         NIFTY MidSmallcap 400

The following company is being excluded:
     Sr. No.                 Company Name                          Symbol
       1     Asahi India Glass Ltd.                            ASAHIINDIA

These changes shall become effective from September 14, 2020 (close of September 11, 2020).

4)         NIFTY SME EMERGE:

On August 20, 2020, inclusion of Fourth Dimension Solutions Ltd. was announced w.e.f.
September 25, 2020. The Committee has decided to revoke its earlier decision effective
September 25, 2020.

B. Replacement in NIFTY50 Value 20 index

The following company is being excluded:
     Sr. No.                Company Name                              Symbol
       1     Zee Entertainment Enterprises Ltd.                ZEEL

The changes shall become effective from September 25, 2020 (close of September 24, 2020).

C. Quarterly Review of indices:

D. On account of non-compliance of SEBI Portfolio Concentration Norms

1) NIFTY 500

The following company is being excluded:
     Sr. No.                 Company Name                          Symbol
       1     OLD HOLDING LTD                                   OLDHOLD

The following company is being included:
     Sr. No.                Company Name                            Symbol
       1     NEW HOLDING LTD                                   NEWHOLD

These changes shall become effective from September 25, 2020 (close of September 24, 2020).
"""
    result = recovery.parse_release_text(
        text, published=date(2020, 9, 7), source_url=_official("ind_prs07092020.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.state_change, row.symbol, row.effective) for row in result.rows
    ] == [
        ("nifty500", "remove", "ASAHIINDIA", date(2020, 9, 14)),
        ("nifty500", "add", "JTEKTINDIA", date(2020, 9, 14)),
        ("nifty500", "remove", "OLDHOLD", date(2020, 9, 25)),
        ("nifty500", "add", "NEWHOLD", date(2020, 9, 25)),
    ]


def test_parser_target_section_uses_group_date_not_later_non_target_group_date() -> (
    None
):
    recovery = _module()
    text = """PRESS RELEASE
July 02, 2020

A. Replacement on account of proposed voluntary delisting of Vedanta Ltd.:

The IMSC has decided to replace Vedanta Ltd. from various indices on account of
proposed voluntary delisting. The changes shall become effective from July 31, 2020 (close of
July 30, 2020).

1)      NIFTY 500

The following company is being excluded:
     Sr. No.                 Company Name                            Symbol
       1     Vedanta Ltd.                                     VEDL

The following company is being included:
     Sr. No.                Company Name                           Symbol
       1     SBI Cards and Payment Services Ltd.             SBICARD

6)      NIFTY 200

The following company is being excluded:
     Sr. No.                 Company Name                 Symbol
       1     Vedanta Ltd.                          VEDL

The following company is being included:
     Sr. No.                Company Name                Symbol
       1     SBI Cards and Payment Services Ltd.   SBICARD

B. Exclusions from NIFTY SME EMERGE Index:

The changes in NIFTY SME EMERGE index shall become effective from July 09, 2020 (close
of July 08, 2020).
"""
    result = recovery.parse_release_text(
        text, published=date(2020, 7, 2), source_url=_official("ind_prs02072020_1.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.state_change, row.symbol, row.effective) for row in result.rows
    ] == [
        ("nifty500", "remove", "VEDL", date(2020, 7, 31)),
        ("nifty500", "add", "SBICARD", date(2020, 7, 31)),
        ("nifty200", "remove", "VEDL", date(2020, 7, 31)),
        ("nifty200", "add", "SBICARD", date(2020, 7, 31)),
    ]


def test_parser_prefers_primary_effective_sentence_over_earlier_references() -> None:
    recovery = _module()
    text = """PRESS RELEASE
March 16, 2020

This has a reference to press releases issued by NSE Indices Ltd. on February 18 and March
12, 2020 announcing replacements in various NIFTY indices w.e.f. Friday, March 27, 2020
(close of March 26, 2020).

As per these press releases, Yes Bank Limited is to be excluded from NIFTY 50, NIFTY Bank,
and also to be included in & excluded from other Nifty indices w.e.f. Friday, March 27, 2020
(close of March 26, 2020). However, the Index Maintenance Sub-Committee (IMSC) has decided
to accelerate the removal of Yes Bank Limited from NIFTY 50 and NIFTY Bank and also remove
it from all NIFTY equity indices w.e.f. Thursday, March 19, 2020 (close of March 18, 2020).

The changes shall become effective from March 19, 2020 (close of March 18, 2020).

1)      NIFTY 500

The following company is being excluded:
     Sr. No.               Company Name                         Symbol
       1     Yes Bank Ltd.                                    YESBANK

The following company is being included:
     Sr. No.                Company Name                        Symbol
       1     Sterling And Wilson Solar Ltd.                   SWSOLAR

2)      NIFTY 200

The following company is being excluded:
     Sr. No.               Company Name           Symbol
       1     Yes Bank Ltd.                    YESBANK

The following company is being included:
     Sr. No.                Company Name          Symbol
       1     Adani Transmission Ltd.          ADANITRANS
"""
    result = recovery.parse_release_text(
        text, published=date(2020, 3, 16), source_url=_official("ind_prs16032020.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.state_change, row.symbol, row.effective) for row in result.rows
    ] == [
        ("nifty500", "remove", "YESBANK", date(2020, 3, 19)),
        ("nifty500", "add", "SWSOLAR", date(2020, 3, 19)),
        ("nifty200", "remove", "YESBANK", date(2020, 3, 19)),
        ("nifty200", "add", "ADANITRANS", date(2020, 3, 19)),
    ]


def test_parser_accepts_out_of_order_unique_serials_and_rejects_duplicates() -> None:
    recovery = _module()
    text = """Nifty 500 Index

The changes shall become effective from February 28, 2017.

The following companies are being excluded:

 Sr. No. Company Name                     Symbol
   1     Alpha Industries Ltd.             ALPHAIND
   2     Beta Holdings Ltd.                BETAHOLD
   4     Delta Enterprises Ltd.            DELTAENT
   3     Gamma Enterprises Ltd.            GAMMAENT
   5     Epsilon Traders Ltd.              EPSILON
"""
    result = recovery.parse_release_text(
        text, published=date(2017, 2, 16), source_url=_official("ind_prs16022017.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [row.symbol for row in result.rows] == [
        "ALPHAIND",
        "BETAHOLD",
        "DELTAENT",
        "GAMMAENT",
        "EPSILON",
    ]
    duplicate = """Nifty 500 Index

The changes shall become effective from February 28, 2017.

The following companies are being excluded:

 Sr. No. Company Name                     Symbol
   1     Alpha Industries Ltd.             ALPHAIND
   2     Beta Holdings Ltd.                BETAHOLD
   2     Gamma Enterprises Ltd.            GAMMAENT
"""
    failed = recovery.parse_release_text(
        duplicate,
        published=date(2017, 2, 16),
        source_url=_official("ind_prs16022017.pdf"),
    )
    assert failed.status == "failed"
    assert failed.rows == ()
    assert "malformed_target_row" in failed.failures


def test_parser_resolves_lettered_preamble_clause_dates_by_target_name() -> None:
    recovery = _module()
    text = """PRESS RELEASE
October 17, 2016

The Index Maintenance Sub-Committee (IMSC) has decided to make the following
replacements in,

A. Nifty Dividend Opportunities 50 and Nifty Quality 30 indices as part of the
   annual review, shall become effective from November 15, 2016,

B. Nifty Alpha 50 and Nifty Low Volatility 50 indices as part of the quarterly
   review, shall become effective from October 24, 2016, and

C. Nifty Next 50, Nifty 100, Nifty 200, Nifty 500 and Nifty Commodities indices on
   account of proposed scheme of arrangement shall become effective from November 15, 2016.

1) Nifty Dividend Opportunities 50 Index

The following companies are being excluded:

 Sr. No.                   Scrip Name                        Symbol
   1       Alpha Industries Ltd.                            ALPHAIND

9)     Nifty 200 Index

The following company is being excluded:

 Sr. No.                   Scrip Name                        Symbol
   1       Beta Holdings Ltd.                               BETAHOLD

10)    Nifty 500 Index

The following company is being included:

 Sr. No.                   Scrip Name                        Symbol
   1       Gamma Enterprises Ltd.                           GAMMAENT
"""
    result = recovery.parse_release_text(
        text, published=date(2016, 10, 17), source_url=_official("ind_prs17102016.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.state_change, row.symbol, row.effective) for row in result.rows
    ] == [
        ("nifty200", "remove", "BETAHOLD", date(2016, 11, 15)),
        ("nifty500", "add", "GAMMAENT", date(2016, 11, 15)),
    ]


def test_parser_revision_on_date_and_rescheduled_new_effective() -> None:
    recovery = _module()
    text = """PRESS RELEASE
August 29, 2020

On August 28, 2020 IISL announced replacement of Reliance Capital Ltd. along with other
securities in various indices that shall become effective from September 29, 2020.

Subsequently, Reliance Capital Ltd. has announced record date of September 06, 2020 for
the scheme of arrangement.

In view of above, the Index Maintenance Sub-Committee (IMSC) has decided to reschedule
replacement of Reliance Capital Ltd. in various indices as listed hereunder along with
replacement in other indices effective from September 05, 2020 (close of September 04, 2020).

1)         NIFTY 500 Index

The following company is being excluded:
     Sr. No.                                Company Name                        Symbol
      1      Reliance Capital Ltd.                              RELCAPITAL

The following company is being included:
     Sr. No.                                Company Name                        Symbol
      1      Max Financial Services Ltd.                        MFSL

2)         NIFTY 200

The following company is being excluded:
     Sr. No.                                Company Name      Symbol
      1       Reliance Capital Ltd.             RELCAPITAL

The following company is being included:
     Sr. No.                                Company Name     Symbol
      1       Max Financial Services Ltd.       MFSL
"""
    result = recovery.parse_release_text(
        text, published=date(2020, 8, 29), source_url=_official("ind_prs29082017.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.state_change, row.symbol, row.effective) for row in result.rows
    ] == [
        ("nifty500", "remove", "RELCAPITAL", date(2020, 9, 5)),
        ("nifty500", "add", "MFSL", date(2020, 9, 5)),
        ("nifty200", "remove", "RELCAPITAL", date(2020, 9, 5)),
        ("nifty200", "add", "MFSL", date(2020, 9, 5)),
        ("nifty500", "cancel_remove", "RELCAPITAL", date(2020, 9, 29)),
        ("nifty500", "cancel_add", "MFSL", date(2020, 9, 29)),
        ("nifty200", "cancel_remove", "RELCAPITAL", date(2020, 9, 29)),
        ("nifty200", "cancel_add", "MFSL", date(2020, 9, 29)),
    ]
    assert all(row.published == date(2020, 8, 29) for row in result.rows)


def test_parser_revision_on_date_had_announced_and_rescheduled_instead_of() -> None:
    recovery = _module()
    text = """Date: 7 March 2017

PRESS RELEASE
Replacements in Indices

On February 16, 2017 IISL had announced replacements in various indices on account of
semi-annual review that shall become effective from March 31, 2017.

NSE vide its circular NSE/CML/34332 dated March 6 has announced that trading in
State Bank of Bikaner & Jaipur (SBBJ) will be suspended with effect from March 16, 2017.

In view of the above, the proposed date for replacement of three companies has been
rescheduled as listed hereunder and shall become effective from March 16, 2017 (close
of March 15, 2017) instead of March 31, 2017.

1)         NIFTY 500 Index

The following companies are being excluded:
     Sr. No.                              Company Name                           Symbol
      1     State Bank of Bikaner & Jaipur Ltd.                  SBBJ

The following companies are being included:
     Sr. No.                              Company Name                           Symbol
      1     Future Retail Ltd.                                   FRETAIL
"""
    result = recovery.parse_release_text(
        text, published=date(2017, 3, 7), source_url=_official("ind_prs07032017.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.state_change, row.symbol, row.effective) for row in result.rows
    ] == [
        ("nifty500", "remove", "SBBJ", date(2017, 3, 16)),
        ("nifty500", "add", "FRETAIL", date(2017, 3, 16)),
        ("nifty500", "cancel_remove", "SBBJ", date(2017, 3, 31)),
        ("nifty500", "cancel_add", "FRETAIL", date(2017, 3, 31)),
    ]


def test_parser_revision_on_date_announced_and_decided_to_replace() -> None:
    recovery = _module()
    text = """Date: March 06, 2018

PRESS RELEASE
Replacements in Indices

On February 21, 2018, IISL announced replacement of Videocon Industries Ltd. along with
other securities in various indices that shall become effective from April 02, 2018.

Subsequently, NSE vide its circular NSE/CML/37115 dated March 5, 2018 has announced
shifting of Videocon Industries Ltd. to 'BZ' series effective from March 13, 2018.

In view of above, the Index Maintenance Sub-Committee (IMSC) has decided to replace
Videocon Industries Ltd. from various indices as listed hereunder effective from March 13,
2018 (close of March 12, 2018).

1)         NIFTY 500

The following company is being excluded:
     Sr. No.                   Company Name                           Symbol
       1       Videocon Industries Ltd.                        VIDEOIND

The following company is being included:
     Sr. No.                    Company Name                          Symbol
       1       Eris Lifesciences Ltd.                          ERIS
"""
    result = recovery.parse_release_text(
        text, published=date(2018, 3, 6), source_url=_official("ind_prs06032018.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.state_change, row.symbol, row.effective) for row in result.rows
    ] == [
        ("nifty500", "remove", "VIDEOIND", date(2018, 3, 13)),
        ("nifty500", "add", "ERIS", date(2018, 3, 13)),
        ("nifty500", "cancel_remove", "VIDEOIND", date(2018, 4, 2)),
        ("nifty500", "cancel_add", "ERIS", date(2018, 4, 2)),
    ]


def test_parser_ignores_multicolumn_annexure_index_name_header() -> None:
    recovery = _module()
    text = """PRESS RELEASE
April 04, 2022

NSE Indices launches 66 new Fixed Income Indices.

33 out of these 66 indices have been included in the list of benchmark indices.
\x0cAnnexure 1:

List of Nifty Fixed Income PRC Indices:

  Sr.      Debt Fund          PRC
                                                             Index Name
  No       Category          Bucket
  1                            A-I        Nifty Liquid Index A-I
  2           Liquid           B-I        Nifty Liquid Index B-I
"""
    result = recovery.parse_release_text(
        text, published=date(2022, 4, 4), source_url=_official("ind_prs04042022.pdf")
    )
    assert result.status == "non_target", result
    assert result.rows == ()
    assert result.failures == ()


def test_parser_following_company_prose_and_target_prose_consequence_20200319() -> None:
    recovery = _module()
    text = """Press Release
March 19, 2020

Replacement in indices

The Index Maintenance Sub-Committee (IMSC) has decided to make the following
changes in NIFTY Midcap 100 w.e.f. March 27, 2020 and consequent changes in other
Nifty indices.

The changes shall become effective from March 27, 2020 (close of March 26, 2020).

1) NIFTY 500

On February 18, 2020, inclusion of Sterling And Wilson Solar Ltd. was announced in NIFTY
500 index. The company was included in NIFTY 500 w.e.f. March 19, 2020 (instead of March
27, 2020 as announced earlier) as a replacement to Yes Bank Ltd. from NIFTY 500.

Following company is being included in NIFTY 500 index in place of vacancy created in
NIFTY 500 by removing Yes Bank:

     Sr. No.               Company Name                            Symbol
       1     Alkyl Amines Chemicals Ltd.                       ALKYLAMINE

2) NIFTY Midcap 100

The following company is being included:

     Sr. No.                   Company Name                           Symbol
       1     PVR Ltd.                                   PVR

8) NIFTY 200

NIFTY 200, being a super-set of NIFTY 100 and NIFTY Midcap 100, PVR Limited will be
included in NIFTY 200 index upon its proposed inclusion in NIFTY Midcap 100 index.
"""
    result = recovery.parse_release_text(
        text, published=date(2020, 3, 19), source_url=_official("ind_prs19032020.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.state_change, row.symbol, row.company_name, row.effective)
        for row in result.rows
    ] == [
        (
            "nifty500",
            "add",
            "ALKYLAMINE",
            "Alkyl Amines Chemicals Ltd.",
            date(2020, 3, 27),
        ),
        ("nifty200", "add", "PVR", "PVR Limited", date(2020, 3, 27)),
    ]


def test_parser_standard_table_joins_wrapped_suffix_symbol_rows() -> None:
    recovery = _module()
    text = """NIFTY 500 Index

The changes shall become effective from April 01, 2016.

The following companies are being excluded:

 Sr. No. Company Name                              Symbol
   1   Gujarat Industries Power Co. Ltd.           GIPCL
       Gujarat Narmada Valley Fertilizers and Chemicals
   2   Ltd.                                        GNFC
   3   Gulf Oil Lubricants India Ltd.              GULFOILLUB
   4   Jaiprakash Power Ventures Ltd.              JPPOWER
       Johnson Controls - Hitachi Air Conditioning India
  15   Ltd.                                        JCHAC
  16   Manpasand Beverages Ltd.                    MANPASAND
"""
    result = recovery.parse_release_text(
        text, published=date(2016, 2, 22), source_url=_official("ind_prs22022016_2.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [(row.symbol, row.company_name) for row in result.rows] == [
        ("GIPCL", "Gujarat Industries Power Co. Ltd."),
        (
            "GNFC",
            "Gujarat Narmada Valley Fertilizers and Chemicals Ltd.",
        ),
        ("GULFOILLUB", "Gulf Oil Lubricants India Ltd."),
        ("JPPOWER", "Jaiprakash Power Ventures Ltd."),
        (
            "JCHAC",
            "Johnson Controls - Hitachi Air Conditioning India Ltd.",
        ),
        ("MANPASAND", "Manpasand Beverages Ltd."),
    ]

    malformed = """NIFTY 500 Index

The changes shall become effective from April 01, 2016.

The following companies are being excluded:

 Sr. No. Company Name                              Symbol
   1   Ltd.                                        GNFC
"""
    failed = recovery.parse_release_text(
        malformed,
        published=date(2016, 2, 22),
        source_url=_official("ind_prs22022016_2.pdf"),
    )
    assert failed.status == "failed"
    assert failed.rows == ()
    assert "malformed_target_row" in failed.failures


def test_parser_combined_revocation_wrapped_nifty200_company_name_20240319() -> None:
    recovery = _module()
    text = """PRESS RELEASE
Mumbai, March 19, 2024

                                   Replacements in indices

     The Index Maintenance Sub-Committee (Equity) of NSE Indices Limited has decided to make changes
     in various indices as listed hereunder. These changes shall become effective from March 28, 2024 (close
     of March 27, 2024).

     A. Replacement on account of non-compliance of SEBI Portfolio Concentration Norms:

     On February 28, 2024, as part of periodic review of various indices, the Index Maintenance Sub-
     Committee (Equity) of NSE Indices Limited had announced inclusion of Indian Renewable Energy
     Development Agency Ltd. (IREDA) in Nifty 500, Nifty Midcap 150, Nifty Midcap 100, Nifty 200,
     Nifty LargeMidcap 250, Nifty MidSmallcap 400, Nifty Total Market and Nifty500 Multicap 50:25:25
     indices with effect from March 28, 2024.

     As IREDA breached one of the requirements of SEBI Portfolio Concentration Norms for Equity
     Exchange Traded Funds (ETFs) and Index Funds related to impact cost, the Committee has decided to
     revoke its earlier decision to include IREDA announced on February 28, 2024.

     Following changes shall be made in various indices as a result of revocation of IREDA’s inclusion in
     various indices:

      Sr.
          Index Name              Security Name                     Symbol            Remarks
      No.
                               Indian Renewable Energy Dev.
                                                                    IREDA             Inclusion revoked
       1    Nifty 500          Agency Ltd.
                               V-Guard Industries Ltd.              VGUARD            Exclusion revoked
                               Indian Renewable Energy Dev.
                                                                    IREDA             Inclusion revoked
       2    Nifty Midcap 150   Agency Ltd.
                               BSE Ltd.                             BSE               Inclusion
                               BSE Ltd.*                            BSE               Exclusion
       3    Nifty Smallcap 250
                               V-Guard Industries Ltd.              VGUARD            Exclusion revoked
                               Indian Renewable Energy Dev.
                                                                    IREDA             Inclusion revoked
       4    Nifty Midcap 100   Agency Ltd.
                               BSE Ltd.                             BSE               Inclusion
 Sr.
     Index Name               Security Name                    Symbol             Remarks
 No.
                            Indian Renewable Energy Dev.
                                                               IREDA              Inclusion revoked
     5   Nifty 200          Agency Ltd.
                            BSE Ltd.                           BSE                Inclusion
"""
    result = recovery.parse_release_text(
        text, published=date(2024, 3, 19), source_url=_official("ind_prs19032024.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    projected = [
        (row.index, row.state_change, row.symbol, row.company_name)
        for row in result.rows
    ]
    assert projected == [
        (
            "nifty500",
            "cancel_add",
            "IREDA",
            "Indian Renewable Energy Dev. Agency Ltd.",
        ),
        ("nifty500", "cancel_remove", "VGUARD", "V-Guard Industries Ltd."),
        (
            "nifty200",
            "cancel_add",
            "IREDA",
            "Indian Renewable Energy Dev. Agency Ltd.",
        ),
        ("nifty200", "add", "BSE", "BSE Ltd."),
    ]
    assert all(row.effective == date(2024, 3, 28) for row in result.rows)


def test_parser_index_list_symbol_only_prose_company_names_are_bounded() -> None:
    recovery = _module()
    cases = [
        (
            """PRESS RELEASE
Mumbai, November 13, 2025

       Exclusion of Tata Motors Ltd. (formerly known as TML Commercial
                         Vehicles Ltd.) from Nifty indices

     NSE Indices Limited vide its press release dated October 07, 2025 had announced inclusion of Tata
     Motors Ltd. (formerly known as TML Commercial Vehicles Ltd.) with a dummy symbol
     “DUMMYTATAM” on account of demerger of company’s commercial vehicles business from Tata
     Motors Passenger Vehicles Ltd.’s (formerly known as Tata Motors Ltd.) in various indices effective
     from October 14, 2025 (close of October 13, 2025). After the demerger, Tata Motors Ltd. (TMCV)
     was listed on November 12, 2025 at the National Stock Exchange of India Ltd. (NSE).

     In accordance with the index methodology, as TMCV has not hit the price band on two consecutive
     trading days on November 12, 2025 and November 13, 2025 at NSE, the Index Maintenance Sub-
     Committee (Equity) of NSE Indices Ltd. has decided to exclude TMCV from various indices as listed
     hereunder effective from November 17, 2025 (close of November 14, 2025).

       Sr. No.                          Index Name
          1      Nifty 50
          2      Nifty 500
          3      Nifty 100
          4      Nifty 200
""",
            date(2025, 11, 13),
            "ind_prs13112025.pdf",
            [
                ("nifty500", "remove", "TMCV", "Tata Motors Ltd.", date(2025, 11, 17)),
                ("nifty200", "remove", "TMCV", "Tata Motors Ltd.", date(2025, 11, 17)),
            ],
        ),
        (
            """PRESS RELEASE
Mumbai, December 03, 2026

       Exclusion of HEG Ltd. (formerly known as HEG Graphite Ltd.) from
                                  Nifty indices

     NSE Indices Limited vide its press release dated September 03, 2026 had announced inclusion of HEG
     Ltd. (formerly known as HEG Graphite Ltd.) with a dummy symbol “DUMMYHEG” on account of
     demerger of company’s Graphite business from HEG Advanced Materials Ltd.’s (formerly known as
     HEG Ltd.) in various indices effective from September 07, 2026 (close of September 04, 2026). After
     the demerger, HEG Ltd. (HEGRAPHITE) was listed on November 27, 2026 at the National Stock
     Exchange of India Ltd. (NSE).

     In accordance with the index methodology, as HEGRAPHITE has not hit the lower price band on two
     consecutive trading days on December 02, 2026 and December 03, 2026 at NSE, the Index Maintenance
     Sub-Committee (Equity) of NSE Indices Ltd. has decided to exclude HEGRAPHITE from various
     indices as listed hereunder effective from December 07, 2026 (close of December 04, 2026).

       Sr. No.                           Index Name
          1      Nifty 500
          2      Nifty Smallcap 250
          3      Nifty MidSmallcap 400
""",
            date(2026, 12, 3),
            "ind_prs03122026.pdf",
            [
                ("nifty500", "remove", "HEGRAPHITE", "HEG Ltd.", date(2026, 12, 7)),
            ],
        ),
    ]
    for text, published, name, expected in cases:
        result = recovery.parse_release_text(
            text, published=published, source_url=_official(name)
        )
        assert result.status == "target", result
        assert result.failures == ()
        assert [
            (row.index, row.state_change, row.symbol, row.company_name, row.effective)
            for row in result.rows
        ] == expected

    bounded = """PRESS RELEASE
Mumbai, June 17, 2026

Corporate action update

Earlier updates referenced Bar Industries Ltd. in a separate review. After the scheme, Foo
Industries Ltd. (FOO) was listed on June 16, 2026 at NSE.

The Index Maintenance Sub-Committee has decided to exclude FOO from various indices as
listed hereunder effective from June 19, 2026.

       Sr. No.                           Index Name
          1      Nifty 500
"""
    result = recovery.parse_release_text(
        bounded,
        published=date(2026, 6, 17),
        source_url=_official("ind_prs17062026.pdf"),
    )
    assert result.status == "target", result
    assert [(row.symbol, row.company_name) for row in result.rows] == [
        ("FOO", "Foo Industries Ltd.")
    ]
    assert "Earlier updates" not in result.rows[0].company_name


def _revocation_release_text() -> str:
    return """PRESS RELEASE
Mumbai, September 15, 2021

                     Replacements in indices and revision in criteria
The Index Maintenance Sub-Committee - Equity (IMSC) of NSE Indices Limited has decided to make
the following changes in various indices as given hereunder.

These changes shall become effective from September 30, 2021 (close of September 29, 2021).

C. Decision regarding inclusion of REITs/InvITs in NIFTY indices:

NSE Indices Limited vide press release dated August 23, 2021 announced revision in the eligibility
criteria for inclusion of stocks in NIFTY indices and replacement of stocks in various equity indices
as part of periodic review scheduled to come into effect from September 30, 2021 (close of September
29, 2021).

Accordingly, the inclusion of following securities (REITs and InvITs) in various equity indices which
was announced on August 23, 2021 stands revoked:

     Sr.       Company Name        Symbol                              Index
     No.
                                                 NIFTY 500, NIFTY Smallcap 250, NIFTY
            Brookfield India
     1                          BIRET            MidSmallcap 400, NIFTY500 Multicap 50:25:25
            Real Estate Trust
                                                 and NIFTY Realty
                                                 NIFTY 500, NIFTY Midcap 150, NIFTY
            Embassy Office
     2                          EMBASSY          LargeMidcap 250, NIFTY MidSmallcap 400,
            Parks REIT
                                                 NIFTY500 Multicap 50:25:25 and NIFTY Realty
            Mindspace                            NIFTY 500, NIFTY Midcap 150, NIFTY
     3      Business Parks      MINDSPACE        LargeMidcap 250, NIFTY MidSmallcap 400,
            REIT                                 NIFTY500 Multicap 50:25:25 and NIFTY Realty
     4      IRB InvIT Fund      IRBINVIT         NIFTY Microcap 250

1)         NIFTY 500

The following companies are being excluded:

     Sr. No.                   Company Name                            Symbol
       1        Akzo Nobel India Ltd.                             AKZOINDIA

The following companies are being included:

     Sr. No.                    Company Name                     Symbol
     1       Anupam Rasayan India Ltd.                    ANURAS
"""


def _nullification_release_text() -> str:
    return """PRESS RELEASE
May 13, 2020

Index reconstitution and revision in eligibility criteria

A. Replacement in indices:

The Index Maintenance Sub-Committee has decided the following:
   1. Replacements in various indices effective March 27, 2020 announced vide press
       release dated February 18 and March 12, 2020 (except replacements in NIFTY 50
       and NIFTY Bank index as they had been rebalanced effective March 19, 2020) shall
       stand null and void
   2. Review of all indices (except NIFTY 50 and NIFTY Bank index) announced earlier
       on February 18 and March 19, 2020 will be reinitiated with data cutoff May 31, 2020.
"""


def test_dependency_nullification_resolves_prior_actions_and_cancels_20200513(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _data_root(tmp_path)
    existing = _existing_ledger(tmp_path / "existing.csv")
    releases = [
        _release(
            date(2020, 2, 18),
            "ind_prs18022020.pdf",
            """NIFTY 500

The changes shall become effective from March 27, 2020.

The following company is being excluded:

  Sr. No. Company Name          Symbol
  1      Shilpa Medicare Ltd.   SHILPAMED

The following company is being included:

  Sr. No. Company Name          Symbol
  1      New Corp Ltd.          NEWCO

NIFTY 200

The changes shall become effective from March 27, 2020.

The following company is being excluded:

  Sr. No. Company Name           Symbol
  1      Old Two Hundred Ltd.    OLD200

The following company is being included:

  Sr. No. Company Name           Symbol
  1      New Two Hundred Ltd.    NEW200
""",
        ),
        _release(
            date(2020, 3, 12),
            "ind_prs12032020.pdf",
            """NIFTY 500

The changes shall become effective from March 27, 2020.

The following company is being excluded:

  Sr. No. Company Name              Symbol
  1      Gayatri Projects Ltd.      GAYAPROJ

The following company is being included:

  Sr. No. Company Name                  Symbol
  1      Shilpa Medicare Ltd.*          SHILPAMED
*Earlier announcement (dated February 18, 2020) on exclusion of a company is reversed.
""",
        ),
        _release(
            date(2020, 5, 13), "ind_prs13052020.pdf", _nullification_release_text()
        ),
    ]
    entries = [item[0] for item in releases]
    pdfs = {item[1]: item[2] for item in releases}
    extractor = _extractor_for(
        [(url, payload, text) for _, url, payload, text in releases]
    )
    ledger_out = tmp_path / "combined.csv"
    args = _args(
        root,
        tmp_path / "summary.json",
        as_of="2020-12-31",
        from_date="2020-01-01",
        to_date="2020-12-31",
        output_ledger=ledger_out,
        existing_ledger=existing,
    )
    transport = FakeTransport(_site_handler(entries, pdfs))
    code, stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    summary = json.loads(stdout)
    assert summary["failures"]["parse_failures_by_year"] == {}
    rows = list(csv.DictReader(ledger_out.open(encoding="utf-8", newline="")))
    projected = [
        (
            row["published"],
            row["effective"],
            row["index"],
            row["state_change"],
            row["symbol"],
            row["source"],
        )
        for row in rows
    ]
    nullification_url = _official("ind_prs13052020.pdf")
    assert [row for row in projected if row[0] == "2020-05-13"] == [
        (
            "2020-05-13",
            "2020-03-27",
            "nifty200",
            "cancel_add",
            "NEW200",
            nullification_url,
        ),
        (
            "2020-05-13",
            "2020-03-27",
            "nifty200",
            "cancel_remove",
            "OLD200",
            nullification_url,
        ),
        (
            "2020-05-13",
            "2020-03-27",
            "nifty500",
            "cancel_add",
            "NEWCO",
            nullification_url,
        ),
        (
            "2020-05-13",
            "2020-03-27",
            "nifty500",
            "cancel_remove",
            "GAYAPROJ",
            nullification_url,
        ),
        (
            "2020-05-13",
            "2020-03-27",
            "nifty500",
            "cancel_remove",
            "SHILPAMED",
            nullification_url,
        ),
    ]
    assert len(rows) == 11
    loaded = _ledger_module().load_notice_ledger(ledger_out)
    assert loaded.raw_rows == 11
    assert loaded.active_by_index == {"nifty200": [], "nifty500": []}
    assert loaded.cancelled_count == 5

    # Repeated processing of unchanged retained evidence stays byte-identical.
    first_bytes = ledger_out.read_bytes()
    code2, _stdout2, stderr2 = _run(
        args,
        capsys,
        transport=FakeTransport(_site_handler(entries, pdfs)),
        extractor=extractor,
    )
    assert code2 == 0 and stderr2 == ""
    assert ledger_out.read_bytes() == first_bytes


@pytest.mark.parametrize(
    "dependency_state", ["missing", "text_unavailable", "parse_failed"]
)
def test_dependency_nullification_missing_or_unavailable_gap_is_visible(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    dependency_state: str,
) -> None:
    root = _data_root(tmp_path)
    existing = _existing_ledger(tmp_path / "existing.csv")
    base = _release(
        date(2020, 2, 18),
        "ind_prs18022020.pdf",
        """NIFTY 500

The changes shall become effective from March 27, 2020.

The following company is being excluded:

  Sr. No. Company Name          Symbol
  1      Shilpa Medicare Ltd.   SHILPAMED
""",
    )
    nullification = _release(
        date(2020, 5, 13), "ind_prs13052020.pdf", _nullification_release_text()
    )
    if dependency_state == "missing":
        releases = [nullification]
        extractor = _extractor_for(
            [(nullification[1], nullification[2], nullification[3])]
        )
    else:
        base_text = (
            "NIFTY 500\n\nThe changes shall become effective from March 27, 2020.\n\n"
            "The following company is being excluded:\n\n"
            " Sr. No. Company Name Symbol\n  1 invalid row\n"
            if dependency_state == "parse_failed"
            else base[3]
        )
        releases = [
            (base[0], base[1], base[2], base_text),
            nullification,
        ]
        base_sha = hashlib.sha256(base[2]).hexdigest()
        null_sha = hashlib.sha256(nullification[2]).hexdigest()

        def extractor(path: Path) -> str | None:
            if path.name == f"{base_sha}.pdf":
                return None if dependency_state == "text_unavailable" else base_text
            if path.name == f"{null_sha}.pdf":
                return nullification[3]
            return None

    entries = [item[0] for item in releases]
    pdfs = {item[1]: item[2] for item in releases}
    ledger_out = tmp_path / "combined.csv"
    args = _args(
        root,
        tmp_path / "summary.json",
        as_of="2020-12-31",
        from_date="2020-01-01",
        to_date="2020-12-31",
        output_ledger=ledger_out,
        existing_ledger=existing,
    )
    code, stdout, stderr = _run(
        args,
        capsys,
        transport=FakeTransport(_site_handler(entries, pdfs)),
        extractor=extractor,
    )
    assert code == 0, stderr
    summary = json.loads(stdout)
    failures = summary["failures"]["parse_failures_by_year"]
    assert failures["2020"]["NULLIFICATION_DEPENDENCY_UNAVAILABLE"] == 1
    assert ledger_out.read_text(encoding="utf-8") == ",".join(NOTICE_HEADER) + "\n"
    assert "SHILPAMED" not in ledger_out.read_text(encoding="utf-8")
    assert summary["2015_plus_complete"] is False


def test_dependency_nullification_resolution_is_deterministic(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    outputs: list[tuple[str, bytes]] = []
    for name in ("first", "second"):
        root = _data_root(tmp_path / name)
        existing = _existing_ledger(tmp_path / name / "existing.csv")
        releases = [
            _release(
                date(2020, 2, 18),
                "ind_prs18022020.pdf",
                """NIFTY 500

The changes shall become effective from March 27, 2020.

The following company is being excluded:

  Sr. No. Company Name          Symbol
  1      Alpha Ltd.             ALPHA

The following company is being included:

  Sr. No. Company Name          Symbol
  1      Beta Ltd.              BETA
""",
            ),
            _release(
                date(2020, 5, 13), "ind_prs13052020.pdf", _nullification_release_text()
            ),
        ]
        entries = sorted(item[0] for item in releases)
        pdfs = {item[1]: item[2] for item in releases}
        extractor = _extractor_for(
            [(url, payload, text) for _, url, payload, text in releases]
        )
        ledger_out = tmp_path / name / "combined.csv"
        args = _args(
            root,
            tmp_path / name / "summary.json",
            as_of="2020-12-31",
            from_date="2020-01-01",
            to_date="2020-12-31",
            output_ledger=ledger_out,
            existing_ledger=existing,
        )
        code, stdout, stderr = _run(
            args,
            capsys,
            transport=FakeTransport(_site_handler(entries, pdfs)),
            extractor=extractor,
        )
        assert code == 0, stderr
        outputs.append((stdout, ledger_out.read_bytes()))
    assert outputs[0] == outputs[1]


def test_dependency_revocation_real_fixture_records_unavailable_base_gap(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _data_root(tmp_path)
    existing = _existing_ledger(tmp_path / "existing.csv")
    release = _release(
        date(2021, 9, 15), "ind_prs15092021.pdf", _revocation_release_text()
    )
    ledger_out = tmp_path / "combined.csv"
    args = _args(
        root,
        tmp_path / "summary.json",
        as_of="2021-12-31",
        from_date="2021-01-01",
        to_date="2021-12-31",
        output_ledger=ledger_out,
        existing_ledger=existing,
    )
    code, stdout, stderr = _run(
        args,
        capsys,
        transport=FakeTransport(_site_handler([release[0]], {release[1]: release[2]})),
        extractor=_extractor_for([(release[1], release[2], release[3])]),
    )
    assert code == 0, stderr
    summary = json.loads(stdout)
    assert summary["failures"]["parse_failures_by_year"] == {
        "2021": {"REVOCATION_DEPENDENCY_UNAVAILABLE": 1}
    }
    rows = list(csv.DictReader(ledger_out.open(encoding="utf-8", newline="")))
    assert [(row["index"], row["state_change"], row["symbol"]) for row in rows] == [
        ("nifty500", "add", "ANURAS"),
        ("nifty500", "remove", "AKZOINDIA"),
    ]
    ledger_text = ledger_out.read_text(encoding="utf-8")
    for symbol in ("BIRET", "EMBASSY", "MINDSPACE", "IRBINVIT"):
        assert symbol not in ledger_text
    assert summary["2015_plus_complete"] is False


def test_dependency_revocation_emits_cancels_only_for_verified_base_actions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _data_root(tmp_path)
    existing = _existing_ledger(tmp_path / "existing.csv")
    base = _release(
        date(2021, 8, 23),
        "ind_prs23082021.pdf",
        """PRESS RELEASE
Mumbai, August 23, 2021

NIFTY 500

The changes shall become effective from September 30, 2021 (close of September 29, 2021).

The following companies are being included:

     Sr. No.                   Company Name                          Symbol
       1        Brookfield India Real Estate Trust                  BIRET
       2        Embassy Office Parks REIT                           EMBASSY
       3        Mindspace Business Parks REIT                       MINDSPACE
""",
    )
    revocation = _release(
        date(2021, 9, 15), "ind_prs15092021.pdf", _revocation_release_text()
    )
    releases = [base, revocation]
    entries = [item[0] for item in releases]
    pdfs = {item[1]: item[2] for item in releases}
    extractor = _extractor_for(
        [(url, payload, text) for _, url, payload, text in releases]
    )
    ledger_out = tmp_path / "combined.csv"
    args = _args(
        root,
        tmp_path / "summary.json",
        as_of="2021-12-31",
        from_date="2021-01-01",
        to_date="2021-12-31",
        output_ledger=ledger_out,
        existing_ledger=existing,
    )
    code, stdout, stderr = _run(
        args,
        capsys,
        transport=FakeTransport(_site_handler(entries, pdfs)),
        extractor=extractor,
    )
    assert code == 0, stderr
    summary = json.loads(stdout)
    assert summary["failures"]["parse_failures_by_year"] == {}
    rows = list(csv.DictReader(ledger_out.open(encoding="utf-8", newline="")))
    projected = [
        (
            row["published"],
            row["effective"],
            row["index"],
            row["state_change"],
            row["symbol"],
        )
        for row in rows
    ]
    revocation_url = _official("ind_prs15092021.pdf")
    expected_cancels = [
        ("2021-09-15", "2021-09-30", "nifty500", "cancel_add", "BIRET"),
        ("2021-09-15", "2021-09-30", "nifty500", "cancel_add", "EMBASSY"),
        ("2021-09-15", "2021-09-30", "nifty500", "cancel_add", "MINDSPACE"),
    ]
    assert [
        row
        for row in projected
        if row[0] == "2021-09-15" and row[3].startswith("cancel_")
    ] == expected_cancels
    assert not any(row["symbol"] == "IRBINVIT" for row in rows)
    cancel_rows = [row for row in rows if row["state_change"].startswith("cancel_")]
    assert all(row["source"] == revocation_url for row in cancel_rows)
    assert ("2021-09-15", "2021-09-30", "nifty500", "remove", "AKZOINDIA") in projected
    assert ("2021-09-15", "2021-09-30", "nifty500", "add", "ANURAS") in projected
    loaded = _ledger_module().load_notice_ledger(ledger_out)
    assert loaded.cancelled_count == 3
    assert loaded.raw_rows == 8
    assert {row.symbol for row in loaded.active_by_index["nifty500"]} == {
        "AKZOINDIA",
        "ANURAS",
    }


# ---------------------------------------------------------------------------
# Symbol resolution, generated ledger, pre-2015 extraction, summary
# ---------------------------------------------------------------------------


def _roster_rows(
    pairs: list[tuple[str, str]],
    index: str,
) -> bytes:
    count = 500 if index == "nifty500" else 200
    rows = list(pairs)
    filler = 0
    while len(rows) < count:
        filler += 1
        symbol = f"FILL{filler:04d}"
        if any(existing == symbol for _name, existing in rows):
            continue
        rows.append((f"Filler Company {filler} Ltd.", symbol))
    rows = rows[:count]
    lines = ["Company Name,Industry,Symbol,Series,ISIN Code"]
    for position, (name, symbol) in enumerate(rows):
        lines.append(f"{name},Industry,{symbol},EQ,INE{position:05d}A010")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _roster_rows_with_layout(
    pairs: list[tuple[str, str]],
    index: str,
    *,
    preamble: list[str],
    post_header_blank_rows: int = 0,
    trailing_blank_rows: int = 0,
    bom: bool = False,
    newline: str = "\n",
) -> bytes:
    base_lines = _roster_rows(pairs, index).decode("utf-8").splitlines()
    header = base_lines[0]
    data = base_lines[1:]
    lines = [
        *preamble,
        header,
        *([""] * post_header_blank_rows),
        *data,
        *([""] * trailing_blank_rows),
    ]
    payload = newline.join(lines) + newline
    encoded = payload.encode("utf-8")
    return b"\xef\xbb\xbf" + encoded if bom else encoded


def _v2_capture(
    root: Path,
    *,
    index: str,
    pairs: list[tuple[str, str]] | None = None,
    captured_at: datetime,
    raw: bytes | None = None,
) -> Path:
    if raw is None:
        if pairs is None:
            raise AssertionError("pairs or raw required")
        raw = _roster_rows(pairs, index)
    captured_utc = captured_at.astimezone(UTC)
    stamp = captured_utc.strftime("%Y%m%d%H%M%S")
    sha = hashlib.sha256(raw).hexdigest()
    cdx = base64.b32encode(hashlib.sha1(raw, usedforsecurity=False).digest()).decode()
    original = f"https://www.niftyindices.com/IndexConstituent/ind_{index}list.csv"
    locator = original.split("://", 1)[1]
    receipt = {
        "schema": "official-membership-capture@v1",
        "index": index,
        "original": original,
        "archived_url": f"https://web.archive.org/web/{stamp}id_/{locator}",
        "captured_at": captured_utc.isoformat(),
        "cdx_sha1_base32": cdx,
        "memento_datetime": format_datetime(captured_utc, usegmt=True),
        "body_sha256": sha,
        "raw_filename": f"{sha}.raw",
        "official_constituents": 500 if index == "nifty500" else 200,
    }
    directory = root / "universe_snapshots" / "official-membership-captures-v2" / index
    _write(directory / f"{sha}.raw", raw)
    path = _write(
        directory / f"{stamp}-{sha}.json",
        (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode("utf-8"),
    )
    return path


def test_symbol_resolution_from_official_roster_is_read_only_and_index_scoped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _data_root(tmp_path)
    capture_path = _v2_capture(
        root,
        index="nifty500",
        pairs=[
            ("Asian Hotels Ltd.", "ASIANHOTEL"),
            ("Peninsula Land Ltd.", "PENINSULA"),
        ],
        captured_at=datetime(2010, 1, 15, tzinfo=UTC),
    )
    capture_dir = capture_path.parent
    capture_before = _tree(capture_dir)
    release = _release(
        date(2010, 2, 19),
        "ind_prs19022010.pdf",
        """S&P CNX 500 Index

The Index Maintenance Sub-Committee has decided the change shall become effective from
February 24, 2010.

The following company is being excluded:

  Sr. No.    Company Name
  1          Asian Hotels Ltd.

The following company is being included:

  Sr. No.    Company Name
  1          Peninsula Land Ltd.
""",
    )
    entry, url, payload, text = release
    transport = FakeTransport(_site_handler([entry], {url: payload}))
    extractor = _extractor_for([(url, payload, text)])
    output_json = tmp_path / "summary.json"
    pre2015 = tmp_path / "pre2015.csv"
    args = _args(
        root,
        output_json,
        as_of="2014-12-31",
        from_date="2010-01-01",
        to_date="2014-12-31",
        output_pre2015=pre2015,
    )
    code, stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    rows = list(csv.DictReader(pre2015.open(encoding="utf-8", newline="")))
    assert [
        (row["index"], row["symbol"], row["resolution"], row["company_name"])
        for row in rows
    ] == [
        ("nifty500", "PENINSULA", "ROSTER_UNIQUE", "Peninsula Land Ltd."),
        ("nifty500", "ASIANHOTEL", "ROSTER_UNIQUE", "Asian Hotels Ltd."),
    ]
    assert _tree(capture_dir) == capture_before
    summary = json.loads(stdout)
    assert summary["pre2015_proof_complete"] is True
    assert summary["symbol_resolution"]["by_resolution"] == {
        "ROSTER_UNIQUE": 2,
        "STATED": 0,
        "NOTICE_UNIQUE": 0,
        "UNRESOLVED_SYMBOL": 0,
    }


def test_roster_lookup_accepts_blank_title_preamble_bom_crlf_and_blank_rows(
    tmp_path: Path,
) -> None:
    recovery = _module()
    root = _data_root(tmp_path)
    raw = _roster_rows_with_layout(
        [
            ("Asian Hotels Ltd.", "ASIANHOTEL"),
            ("Bajaj Auto Ltd.", "BAJAJ.AUTO"),
        ],
        "nifty500",
        preamble=[
            "",
            "Constituents list of S&P CNX 500",
            "",
        ],
        post_header_blank_rows=2,
        trailing_blank_rows=2,
        bom=True,
        newline="\r\n",
    )
    capture_path = _v2_capture(
        root,
        index="nifty500",
        raw=raw,
        captured_at=datetime(2010, 1, 15, tzinfo=UTC),
    )
    before = _tree(capture_path.parent)
    lookup = recovery.load_official_roster_lookup(root)
    assert lookup.resolve("nifty500", "Asian Hotels Ltd.", date(2010, 2, 19)) == (
        "ASIANHOTEL",
        False,
    )
    assert lookup.resolve("nifty500", "Bajaj Auto Limited", date(2010, 2, 19)) == (
        "BAJAJ.AUTO",
        False,
    )
    assert _tree(capture_path.parent) == before


def test_roster_lookup_accepts_title_preamble_nifty200_alias(tmp_path: Path) -> None:
    recovery = _module()
    root = _data_root(tmp_path)
    raw = _roster_rows_with_layout(
        [("Asian Hotels Ltd.", "ASIANHOTEL")],
        "nifty200",
        preamble=["", "Constituents list of Nifty 200", ""],
        trailing_blank_rows=1,
    )
    _v2_capture(
        root,
        index="nifty200",
        raw=raw,
        captured_at=datetime(2017, 1, 15, tzinfo=UTC),
    )
    lookup = recovery.load_official_roster_lookup(root)
    assert lookup.resolve("nifty200", "Asian Hotels Ltd.", date(2017, 2, 19)) == (
        "ASIANHOTEL",
        False,
    )


@pytest.mark.parametrize(
    "case",
    [
        "invalid_title",
        "duplicate_title",
        "wrong_index_title",
        "title_row_outside_window",
        "non_ascii_title",
        "interior_blank",
        "malformed_row",
        "duplicate_symbol",
        "invalid_series",
    ],
)
def test_roster_lookup_rejects_invalid_preamble_and_rows(
    tmp_path: Path, case: str
) -> None:
    recovery = _module()
    root = _data_root(tmp_path)
    pairs = [
        ("Asian Hotels Ltd.", "ASIANHOTEL"),
        ("Bajaj Auto Ltd.", "BAJAJ.AUTO"),
    ]
    preamble = ["", "Constituents list of S&P CNX 500", ""]
    post_header = 0
    trailing = 0
    bom = False
    newline = "\n"
    if case == "invalid_title":
        preamble = ["", "Constituents list of Something Else", ""]
    elif case == "duplicate_title":
        preamble = [
            "Constituents list of S&P CNX 500",
            "Constituents list of S&P CNX 500",
            "",
        ]
    elif case == "wrong_index_title":
        preamble = ["", "Constituents list of Nifty 200", ""]
    elif case == "title_row_outside_window":
        preamble = ["", "", "", "", "Constituents list of S&P CNX 500", ""]
    elif case == "non_ascii_title":
        preamble = ["", "Constituents list of S&P CNX 500 \u00e9", ""]
    raw = _roster_rows_with_layout(
        pairs,
        "nifty500",
        preamble=preamble,
        post_header_blank_rows=post_header,
        trailing_blank_rows=trailing,
        bom=bom,
        newline=newline,
    )
    if case == "interior_blank":
        lines = raw.decode("utf-8").splitlines()
        header_index = lines.index("Company Name,Industry,Symbol,Series,ISIN Code")
        lines.insert(header_index + 3, "")
        raw = ("\n".join(lines) + "\n").encode("utf-8")
    elif case == "malformed_row":
        lines = raw.decode("utf-8").splitlines()
        header_index = lines.index("Company Name,Industry,Symbol,Series,ISIN Code")
        lines[header_index + 1] = "Malformed Row,Industry,ONLYTHREE"
        raw = ("\n".join(lines) + "\n").encode("utf-8")
    elif case == "duplicate_symbol":
        lines = raw.decode("utf-8").splitlines()
        header_index = lines.index("Company Name,Industry,Symbol,Series,ISIN Code")
        first = lines[header_index + 1].split(",")
        lines[header_index + 2] = ",".join(
            ["Other Ltd.", "Industry", first[2], "EQ", "INE00001A010"]
        )
        raw = ("\n".join(lines) + "\n").encode("utf-8")
    elif case == "invalid_series":
        lines = raw.decode("utf-8").splitlines()
        header_index = lines.index("Company Name,Industry,Symbol,Series,ISIN Code")
        fields = lines[header_index + 1].split(",")
        fields[3] = "XX"
        lines[header_index + 1] = ",".join(fields)
        raw = ("\n".join(lines) + "\n").encode("utf-8")
    _v2_capture(
        root,
        index="nifty500",
        raw=raw,
        captured_at=datetime(2010, 1, 15, tzinfo=UTC),
    )
    with pytest.raises(recovery.RecoveryError):
        recovery.load_official_roster_lookup(root)


def test_symbol_resolution_rejects_ambiguity_no_match_later_and_wrong_index(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _data_root(tmp_path)
    _v2_capture(
        root,
        index="nifty500",
        pairs=[
            ("Ambiguous Ltd.", "AMBIGA"),
            ("Ambiguous Limited", "AMBIGB"),
            ("Later Only Ltd.", "LATER"),
        ],
        captured_at=datetime(2010, 2, 1, tzinfo=UTC),
    )
    release = _release(
        date(2010, 1, 10),
        "ind_prs10012010.pdf",
        """S&P CNX 500 Index

The Index Maintenance Sub-Committee has decided the change shall become effective from
January 20, 2010.

The following companies are being excluded:

  Sr. No.    Company Name
  1          Ambiguous Ltd.
  2          Later Only Ltd.
  3          Missing Ltd.

CNX 200 Index

The following company is being excluded:

  Sr. No.    Company Name
  1          Ambiguous Ltd.
""",
    )
    entry, url, payload, text = release
    transport = FakeTransport(_site_handler([entry], {url: payload}))
    extractor = _extractor_for([(url, payload, text)])
    output_json = tmp_path / "summary.json"
    # Published before the roster capture: every missing symbol is unresolved.
    # The CNX 200 row must not use the Nifty 500 roster either.
    text = text.replace("January 20, 2010", "January 20, 2010")
    pre2015 = tmp_path / "pre2015.csv"
    args = _args(
        root,
        output_json,
        as_of="2014-12-31",
        from_date="2010-01-01",
        to_date="2014-12-31",
        output_pre2015=pre2015,
    )
    code, stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    rows = list(csv.DictReader(pre2015.open(encoding="utf-8", newline="")))
    assert len(rows) == 4
    assert all(row["symbol"] == "" for row in rows)
    assert all(row["resolution"] == "UNRESOLVED_SYMBOL" for row in rows)
    summary = json.loads(stdout)
    assert summary["symbol_resolution"]["unresolved"] == 4
    assert summary["pre2015_proof_complete"] is False

    # A release published after the capture resolves only the unambiguous name.
    later_root = _data_root(tmp_path / "later")
    _v2_capture(
        later_root,
        index="nifty500",
        pairs=[
            ("Ambiguous Ltd.", "AMBIGA"),
            ("Ambiguous Limited", "AMBIGB"),
            ("Later Only Ltd.", "LATER"),
        ],
        captured_at=datetime(2010, 1, 15, tzinfo=UTC),
    )
    later_release = _release(
        date(2010, 2, 19),
        "ind_prs19022010.pdf",
        """S&P CNX 500 Index

The changes shall become effective from February 24, 2010.

The following companies are being excluded:

  Sr. No.    Company Name
  1          Ambiguous Ltd.
  2          Later Only Ltd.
  3          Missing Ltd.
""",
    )
    entry2, url2, payload2, text2 = later_release
    transport2 = FakeTransport(_site_handler([entry2], {url2: payload2}))
    extractor2 = _extractor_for([(url2, payload2, text2)])
    pre2015_2 = tmp_path / "pre2015-2.csv"
    args2 = _args(
        later_root,
        tmp_path / "summary-2.json",
        as_of="2014-12-31",
        from_date="2010-01-01",
        to_date="2014-12-31",
        output_pre2015=pre2015_2,
    )
    code, stdout, stderr = _run(
        args2, capsys, transport=transport2, extractor=extractor2
    )
    assert code == 0, stderr
    rows2 = list(csv.DictReader(pre2015_2.open(encoding="utf-8", newline="")))
    by_name = {row["company_name"]: row for row in rows2}
    assert by_name["Later Only Ltd."]["symbol"] == "LATER"
    assert by_name["Later Only Ltd."]["resolution"] == "ROSTER_UNIQUE"
    assert by_name["Ambiguous Ltd."]["symbol"] == ""
    assert by_name["Ambiguous Ltd."]["resolution"] == "UNRESOLVED_SYMBOL"
    assert by_name["Missing Ltd."]["symbol"] == ""
    assert by_name["Missing Ltd."]["resolution"] == "UNRESOLVED_SYMBOL"
    assert json.loads(stdout)["symbol_resolution"]["unresolved"] == 2


def test_symbol_resolution_uses_same_transition_official_notice_row(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _data_root(tmp_path)
    first = _release(
        date(2010, 2, 1),
        "ind_prs01022010.pdf",
        """S&P CNX 500 Index

The changes shall become effective from February 15, 2010.

The following company is being excluded:

  Sr. No. Company Name          Symbol
    1     Gamma Industries Ltd.  GAMMA
""",
    )
    second = _release(
        date(2010, 2, 2),
        "ind_prs02022010.pdf",
        """CNX 200 Index

The changes shall become effective from February 15, 2010.

The following company is being excluded:

  Sr. No. Company Name
    1     Gamma Industries Ltd.
""",
    )
    other_date = _release(
        date(2010, 2, 3),
        "ind_prs03022010.pdf",
        """CNX 200 Index

The changes shall become effective from February 20, 2010.

The following company is being excluded:

  Sr. No. Company Name
    1     Gamma Industries Ltd.
""",
    )
    releases = [first, second, other_date]
    entries = [item[0] for item in releases]
    pdfs = {item[1]: item[2] for item in releases}
    transport = FakeTransport(_site_handler(entries, pdfs))
    extractor = _extractor_for(
        [(url, payload, text) for _, url, payload, text in releases]
    )
    pre2015 = tmp_path / "pre2015.csv"
    args = _args(
        root,
        tmp_path / "summary.json",
        as_of="2014-12-31",
        from_date="2010-01-01",
        to_date="2014-12-31",
        output_pre2015=pre2015,
    )
    code, stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    rows = list(csv.DictReader(pre2015.open(encoding="utf-8", newline="")))
    resolved = [row for row in rows if row["resolution"] == "NOTICE_UNIQUE"]
    unresolved = [row for row in rows if row["resolution"] == "UNRESOLVED_SYMBOL"]
    assert len(resolved) == 1
    assert resolved[0]["symbol"] == "GAMMA"
    assert resolved[0]["effective"] == "2010-02-15"
    assert len(unresolved) == 1
    assert unresolved[0]["effective"] == "2010-02-20"
    assert json.loads(stdout)["pre2015_proof_complete"] is False


def test_2015_plus_unresolved_release_is_excluded_whole_from_ledger(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _data_root(tmp_path)
    existing = _existing_ledger(tmp_path / "existing.csv")
    pre2015 = _release(
        date(2014, 12, 1),
        "ind_prs01122014.pdf",
        """S&P CNX 500 Index

The changes shall become effective from December 15, 2014.

The following company is being excluded:

  Sr. No. Company Name
    1     Old Missing Ltd.
""",
    )
    y2015 = _release(
        date(2015, 3, 1),
        "ind_prs01032015.pdf",
        """Nifty 500

The changes shall become effective from March 15, 2015.

The following company is being excluded:

  Sr. No. Company Name        Symbol
    1     Printed Ltd.        PRINTED

The following company is being excluded:

  Sr. No. Company Name
    1     Missing Ltd.
""",
    )
    releases = [pre2015, y2015]
    entries = [item[0] for item in releases]
    pdfs = {item[1]: item[2] for item in releases}
    transport = FakeTransport(_site_handler(entries, pdfs))
    extractor = _extractor_for(
        [(url, payload, text) for _, url, payload, text in releases]
    )
    ledger_out = tmp_path / "combined.csv"
    pre_out = tmp_path / "pre2015.csv"
    args = _args(
        root,
        tmp_path / "summary.json",
        as_of="2015-12-31",
        from_date="2014-01-01",
        to_date="2015-12-31",
        output_ledger=ledger_out,
        output_pre2015=pre_out,
        existing_ledger=existing,
    )
    code, stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    summary = json.loads(stdout)
    assert summary["failures"]["symbol_resolution_failures_by_year"] == {"2015": 1}
    assert summary["symbol_resolution"]["unresolved"] == 2
    assert summary["pre2015_proof_complete"] is False
    assert summary["2015_plus_complete"] is False
    pre_rows = list(csv.DictReader(pre_out.open(encoding="utf-8", newline="")))
    assert len(pre_rows) == 1
    assert pre_rows[0]["symbol"] == ""
    assert pre_rows[0]["resolution"] == "UNRESOLVED_SYMBOL"
    ledger_bytes = ledger_out.read_bytes()
    ledger_rows = list(csv.reader(io.StringIO(ledger_bytes.decode("utf-8"))))
    assert ledger_rows == [NOTICE_HEADER]


def test_combined_ledger_merges_preserves_existing_dedupes_and_validates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _module()
    root = _data_root(tmp_path)
    existing_path = _existing_ledger(
        tmp_path / "existing.csv",
        [
            _notice_row(
                "nifty500",
                "2015-02-20",
                "2015-03-27",
                "remove",
                "OLD",
                _official("ind_prs20022015.pdf"),
                "12",
            ),
            _notice_row(
                "nifty500",
                "2015-03-01",
                "2015-03-15",
                "remove",
                "DUP",
                _official("ind_prs01032015.pdf"),
                "",
            ),
        ],
    )
    existing_bytes = existing_path.read_bytes()
    release = _release(
        date(2015, 3, 1),
        "ind_prs01032015.pdf",
        """Nifty 500

The changes shall become effective from March 15, 2015.

The following companies are being excluded:

  Sr. No. Company Name        Symbol
    1     Dup Ltd.            DUP
    2     New Ltd.            NEW

The following company is being included:

  Sr. No. Company Name        Symbol
    1     Added Ltd.          ADDED
""",
    )
    entry, url, payload, text = release
    transport = FakeTransport(_site_handler([entry], {url: payload}))
    extractor = _extractor_for([(url, payload, text)])
    ledger_out = tmp_path / "combined.csv"
    pre_out = tmp_path / "pre2015.csv"
    summary_out = tmp_path / "summary.json"
    args = _args(
        root,
        summary_out,
        as_of="2015-12-31",
        from_date="2015-01-01",
        to_date="2015-12-31",
        output_ledger=ledger_out,
        output_pre2015=pre_out,
        existing_ledger=existing_path,
    )
    code, stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    assert existing_path.read_bytes() == existing_bytes
    rows = list(csv.reader(io.StringIO(ledger_out.read_text(encoding="utf-8"))))
    assert rows[0] == NOTICE_HEADER
    data_rows = rows[1:]
    assert len(data_rows) == 4
    by_symbol = {row[4]: row for row in data_rows}
    assert by_symbol["DUP"] == _notice_row(
        "nifty500",
        "2015-03-01",
        "2015-03-15",
        "remove",
        "DUP",
        _official("ind_prs01032015.pdf"),
        "",
    )
    assert by_symbol["OLD"][6] == "12"
    assert by_symbol["NEW"][3] == "remove"
    assert by_symbol["ADDED"][3] == "add"
    ledger = _ledger_module()
    loaded = ledger.load_notice_ledger(ledger_out)
    assert loaded.raw_rows == 4
    summary = json.loads(stdout)
    assert (
        summary["artifacts"]["ledger_sha256"]
        == hashlib.sha256(ledger_out.read_bytes()).hexdigest()
    )
    assert (
        summary["artifacts"]["pre2015_sha256"]
        == hashlib.sha256(pre_out.read_bytes()).hexdigest()
    )
    assert pre_out.read_text(encoding="utf-8") == ",".join(PRE2015_HEADER) + "\n"
    assert (
        summary["inputs"]["existing_ledger_sha256"]
        == hashlib.sha256(existing_bytes).hexdigest()
    )


def test_combined_ledger_rejects_conflict_with_existing_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _data_root(tmp_path)
    existing = _existing_ledger(
        tmp_path / "existing.csv",
        [
            _notice_row(
                "nifty500",
                "2015-03-01",
                "2015-03-15",
                "remove",
                "DUP",
                _official("ind_prs01032015_1.pdf"),
                "99",
            )
        ],
    )
    release = _release(
        date(2015, 3, 1),
        "ind_prs01032015.pdf",
        """Nifty 500

The changes shall become effective from March 15, 2015.

The following company is being excluded:

  Sr. No. Company Name        Symbol
    1     Dup Ltd.            DUP
""",
    )
    entry, url, payload, text = release
    transport = FakeTransport(_site_handler([entry], {url: payload}))
    extractor = _extractor_for([(url, payload, text)])
    ledger_out = tmp_path / "combined.csv"
    args = _args(
        root,
        tmp_path / "summary.json",
        as_of="2015-12-31",
        from_date="2015-01-01",
        to_date="2015-12-31",
        output_ledger=ledger_out,
        existing_ledger=existing,
    )
    code, stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 2
    assert stdout == ""
    assert stderr.startswith("error: ")
    assert str(tmp_path) not in stderr
    assert not ledger_out.exists()


def _combined_rows(raw: bytes) -> list[list[str]]:
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8"))))
    assert rows[0] == NOTICE_HEADER
    return rows[1:]


def test_combined_ledger_accepts_non_www_existing_source_alias_and_preserves_row(
    tmp_path: Path,
) -> None:
    recovery = _module()
    non_www = "https://niftyindices.com/Press_Release/ind_prs07122015.pdf"
    canonical = "https://www.niftyindices.com/Press_Release/ind_prs07122015.pdf"
    existing_rows = [
        _notice_row(
            "nifty500",
            "2015-12-07",
            "2015-12-14",
            "add",
            "ARVIND",
            non_www,
            "12",
        ),
        _notice_row(
            "nifty500",
            "2015-12-07",
            "2015-12-14",
            "remove",
            "FRL",
            non_www,
            "34",
        ),
    ]
    recovered_rows = [
        _notice_row(
            "nifty500",
            "2015-12-07",
            "2015-12-14",
            "add",
            "ARVIND",
            canonical,
            "91",
        ),
        _notice_row(
            "nifty500",
            "2015-12-07",
            "2015-12-14",
            "remove",
            "FRL",
            canonical,
            "92",
        ),
        _notice_row(
            "nifty500",
            "2015-12-07",
            "2015-12-14",
            "add",
            "GAYAPROJ",
            canonical,
            "93",
        ),
    ]
    combined = recovery._combined_ledger_bytes(
        [tuple(row) for row in existing_rows],
        [tuple(row) for row in recovered_rows],
    )
    rows = _combined_rows(combined)
    assert [row[4] for row in rows] == ["ARVIND", "GAYAPROJ", "FRL"]
    by_symbol = {row[4]: row for row in rows}
    assert by_symbol["ARVIND"] == existing_rows[0]
    assert by_symbol["FRL"] == existing_rows[1]
    assert by_symbol["GAYAPROJ"] == recovered_rows[2]
    ledger_path = _write(tmp_path / "combined.csv", combined)
    loaded = _ledger_module().load_notice_ledger(ledger_path)
    assert loaded.raw_rows == 3


@pytest.mark.parametrize(
    ("existing_line", "recovered_line", "state", "effective", "symbol"),
    [
        ("", "77", "remove", "2015-12-14", "ARVIND"),
        ("", "77", "add", "2015-12-15", "ARVIND"),
        ("", "77", "cancel_add", "2015-12-14", "ARVIND"),
    ],
)
def test_combined_ledger_canonical_host_alias_conflicts_still_fail_closed(
    existing_line: str,
    recovered_line: str,
    state: str,
    effective: str,
    symbol: str,
) -> None:
    recovery = _module()
    non_www = "https://niftyindices.com/Press_Release/ind_prs07122015.pdf"
    canonical = "https://www.niftyindices.com/Press_Release/ind_prs07122015.pdf"
    existing = _notice_row(
        "nifty500",
        "2015-12-07",
        "2015-12-14",
        "add",
        "ARVIND",
        non_www,
        existing_line,
    )
    recovered = _notice_row(
        "nifty500",
        "2015-12-07",
        effective,
        state,
        symbol,
        canonical,
        recovered_line,
    )
    with pytest.raises(recovery.RecoveryError):
        recovery._combined_ledger_bytes([tuple(existing)], [tuple(recovered)])


def test_combined_ledger_allows_same_line_multiple_recovered_symbols(
    tmp_path: Path,
) -> None:
    recovery = _module()
    canonical = "https://www.niftyindices.com/Press_Release/ind_prs23042026.pdf"
    recovered = [
        _notice_row(
            "nifty500", "2026-04-23", "2026-04-30", "add", symbol, canonical, "41"
        )
        for symbol in ("DUMMYVEDL1", "DUMMYVEDL2", "DUMMYVEDL3", "DUMMYVEDL4")
    ]
    combined = recovery._combined_ledger_bytes(
        [], [tuple(row) for row in reversed(recovered)]
    )
    rows = _combined_rows(combined)
    assert [(row[0], row[3], row[4], row[6]) for row in rows] == [
        ("nifty500", "add", "DUMMYVEDL1", "41"),
        ("nifty500", "add", "DUMMYVEDL2", "41"),
        ("nifty500", "add", "DUMMYVEDL3", "41"),
        ("nifty500", "add", "DUMMYVEDL4", "41"),
    ]
    ledger_path = _write(tmp_path / "combined.csv", combined)
    loaded = _ledger_module().load_notice_ledger(ledger_path)
    assert loaded.raw_rows == 4
    assert loaded.cancelled_count == 0


def test_combined_ledger_preserves_legacy_non_www_same_line_groups_and_adds_missing(
    tmp_path: Path,
) -> None:
    recovery = _module()
    non_www = "https://niftyindices.com/Press_Release/ind_prs07122015.pdf"
    canonical = "https://www.niftyindices.com/Press_Release/ind_prs07122015.pdf"
    existing_rows = [
        _notice_row(
            "nifty500", "2015-12-07", "2015-12-14", "add", "ARVIND", non_www, "60"
        ),
        _notice_row(
            "nifty500", "2015-12-07", "2015-12-14", "add", "GAYAPROJ", non_www, "60"
        ),
        _notice_row(
            "nifty500", "2015-12-07", "2015-12-14", "remove", "FRL", non_www, "60"
        ),
        _notice_row(
            "nifty500",
            "2015-12-07",
            "2015-12-14",
            "remove",
            "MANDHANA",
            non_www,
            "60",
        ),
    ]
    recovered_rows = [
        _notice_row(
            "nifty500", "2015-12-07", "2015-12-14", "add", "ARVIND", canonical, "91"
        ),
        _notice_row(
            "nifty500", "2015-12-07", "2015-12-14", "add", "GAYAPROJ", canonical, "92"
        ),
        _notice_row(
            "nifty500", "2015-12-07", "2015-12-14", "remove", "FRL", canonical, "93"
        ),
        _notice_row(
            "nifty500",
            "2015-12-07",
            "2015-12-14",
            "remove",
            "MANDHANA",
            canonical,
            "94",
        ),
        _notice_row(
            "nifty500", "2015-12-07", "2015-12-14", "add", "NEWONE", canonical, "95"
        ),
        _notice_row(
            "nifty500", "2015-12-07", "2015-12-14", "add", "NEWTWO", canonical, "95"
        ),
    ]
    combined = recovery._combined_ledger_bytes(
        [tuple(row) for row in existing_rows],
        [tuple(row) for row in recovered_rows],
    )
    rows = _combined_rows(combined)
    assert [(row[3], row[4], row[5], row[6]) for row in rows] == [
        ("add", "ARVIND", non_www, "60"),
        ("add", "GAYAPROJ", non_www, "60"),
        ("add", "NEWONE", canonical, "95"),
        ("add", "NEWTWO", canonical, "95"),
        ("remove", "FRL", non_www, "60"),
        ("remove", "MANDHANA", non_www, "60"),
    ]
    ledger_path = _write(tmp_path / "combined.csv", combined)
    loaded = _ledger_module().load_notice_ledger(ledger_path)
    assert loaded.raw_rows == 6


def test_combined_ledger_multisymbol_output_is_deterministic() -> None:
    recovery = _module()
    canonical = "https://www.niftyindices.com/Press_Release/ind_prs17062026.pdf"
    rows = [
        _notice_row(
            "nifty500", "2026-06-17", "2026-06-19", "remove", "VISL", canonical, "31"
        ),
        _notice_row(
            "nifty500",
            "2026-06-17",
            "2026-06-19",
            "remove",
            "VEDPOWER",
            canonical,
            "31",
        ),
        _notice_row(
            "nifty200",
            "2026-06-17",
            "2026-06-19",
            "remove",
            "VISL",
            canonical,
            "31",
        ),
        _notice_row(
            "nifty200",
            "2026-06-17",
            "2026-06-19",
            "remove",
            "VEDPOWER",
            canonical,
            "31",
        ),
    ]
    first = recovery._combined_ledger_bytes([], [tuple(row) for row in rows])
    second = recovery._combined_ledger_bytes([], [tuple(row) for row in reversed(rows)])
    assert first == second
    assert [(row[0], row[4]) for row in _combined_rows(first)] == [
        ("nifty200", "VEDPOWER"),
        ("nifty200", "VISL"),
        ("nifty500", "VEDPOWER"),
        ("nifty500", "VISL"),
    ]


def test_parser_reversal_footnote_emits_cancellation_row_instead_of_add() -> None:
    recovery = _module()
    text = """PRESS RELEASE
March 12, 2020

NIFTY 500

The following company is being excluded:

     Sr. No.                  Company Name                               Symbol
       1     Gayatri Projects Ltd.                                       GAYAPROJ

The following company is being included:

     Sr. No.                 Company Name                                 Symbol
       1     Shilpa Medicare Ltd.*                                       SHILPAMED
*Earlier announcement (dated February 18, 2020) on exclusion of a company is reversed.

These changes shall become effective from March 27, 2020 (close of March 26, 2020).
"""
    result = recovery.parse_release_text(
        text, published=date(2020, 3, 12), source_url=_official("ind_prs12032020.pdf")
    )
    assert result.status == "target", result
    assert result.failures == ()
    assert [
        (row.index, row.state_change, row.symbol, row.effective) for row in result.rows
    ] == [
        ("nifty500", "remove", "GAYAPROJ", date(2020, 3, 27)),
        ("nifty500", "cancel_remove", "SHILPAMED", date(2020, 3, 27)),
    ]


def test_combined_ledger_repeated_recovered_rows_and_sort_are_deterministic() -> None:
    recovery = _module()
    canonical = "https://www.niftyindices.com/Press_Release/ind_prs07122015.pdf"
    non_www = "https://niftyindices.com/Press_Release/ind_prs07122015.pdf"
    first = _notice_row(
        "nifty500", "2015-12-07", "2015-12-14", "add", "ALPHA", canonical, "99"
    )
    second = _notice_row(
        "nifty500", "2015-12-07", "2015-12-14", "add", "ALPHA", canonical, "5"
    )
    third = _notice_row(
        "nifty500", "2015-12-07", "2015-12-14", "add", "BETA", non_www, "20"
    )
    fourth = _notice_row(
        "nifty500", "2015-12-07", "2015-12-14", "add", "BETA", canonical, "7"
    )
    fifth = _notice_row(
        "nifty500", "2015-12-07", "2015-12-14", "remove", "GAMMA", canonical, "30"
    )
    order_one = [first, second, third, fourth, fifth, first]
    order_two = [fifth, fourth, third, second, first, fourth]
    output_a = recovery._combined_ledger_bytes([], [tuple(row) for row in order_one])
    output_b = recovery._combined_ledger_bytes([], [tuple(row) for row in order_two])
    assert output_a == output_b
    rows = _combined_rows(output_a)
    assert [(row[3], row[4], row[5], row[6]) for row in rows] == [
        ("add", "ALPHA", canonical, "5"),
        ("add", "BETA", canonical, "7"),
        ("remove", "GAMMA", canonical, "30"),
    ]
    assert (
        _combined_rows(
            recovery._combined_ledger_bytes([], [tuple(row) for row in order_two])
        )
        == rows
    )


def test_revision_cancellation_rows_are_accepted_by_existing_ledger_loader(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _data_root(tmp_path)
    existing = _existing_ledger(tmp_path / "existing.csv")
    original = _release(
        date(2023, 5, 7),
        "ind_prs07052023.pdf",
        """Nifty 500

The changes shall become effective from May 15, 2023.

The following company is being excluded:

  Sr. No. Company Name        Symbol
    1     Old Ltd.            OLD

The following company is being included:

  Sr. No. Company Name        Symbol
    1     New Ltd.            NEW
""",
    )
    revision = _release(
        date(2023, 5, 13),
        "ind_prs13052023.pdf",
        """This is with reference to the press release issued by IISL on May 07, 2023
regarding changes effective May 15, 2023.

Pursuant to a change in the trading holiday, the proposed changes in the indices shall be
effective May 18, 2023 instead of May 15, 2023.

The details of the changes are provided in annexure 1.

Annexure 1:

The following changes in various indices are to be effective from May 18, 2023:

1) Nifty 500

The following company is being excluded:

 Sr. No.                 Company Name                          Symbol
    1      Old Ltd.                                       OLD

The following company is being included:

 Sr. No.                  Company Name                          Symbol
    1      New Ltd.                                       NEW
""",
    )
    releases = [original, revision]
    entries = [item[0] for item in releases]
    pdfs = {item[1]: item[2] for item in releases}
    transport = FakeTransport(_site_handler(entries, pdfs))
    extractor = _extractor_for(
        [(url, payload, text) for _, url, payload, text in releases]
    )
    ledger_out = tmp_path / "combined.csv"
    args = _args(
        root,
        tmp_path / "summary.json",
        as_of="2023-12-31",
        from_date="2023-01-01",
        to_date="2023-12-31",
        output_ledger=ledger_out,
        output_pre2015=tmp_path / "pre2015.csv",
        existing_ledger=existing,
    )
    code, stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    rows = list(csv.DictReader(ledger_out.open(encoding="utf-8", newline="")))
    projected = [
        (row["published"], row["effective"], row["state_change"], row["symbol"])
        for row in rows
    ]
    assert ("2023-05-07", "2023-05-15", "remove", "OLD") in projected
    assert ("2023-05-07", "2023-05-15", "add", "NEW") in projected
    assert ("2023-05-13", "2023-05-15", "cancel_remove", "OLD") in projected
    assert ("2023-05-13", "2023-05-15", "cancel_add", "NEW") in projected
    assert ("2023-05-13", "2023-05-18", "remove", "OLD") in projected
    assert ("2023-05-13", "2023-05-18", "add", "NEW") in projected
    loaded = _ledger_module().load_notice_ledger(ledger_out)
    assert loaded.raw_rows == 6
    assert loaded.cancelled_count == 2


def test_pre2015_extraction_schema_ordering_and_pre2015_only_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _data_root(tmp_path)
    r2014 = _release(
        date(2014, 8, 1),
        "ind_prs01082014.pdf",
        """S&P CNX 500 Index

The changes shall become effective from August 14, 2014.

The following company is being excluded:

  Sr. No. Company Name        Symbol
    1     Zed Ltd.            ZED

The following company is being excluded:

  Sr. No. Company Name
    1     Missing Ltd.
""",
    )
    r2015 = _release(
        date(2015, 1, 2),
        "ind_prs02012015.pdf",
        """Nifty 500

The changes shall become effective from January 15, 2015.

The following company is being included:

  Sr. No. Company Name        Symbol
    1     New Ltd.            NEW
""",
    )
    releases = [r2014, r2015]
    entries = [item[0] for item in releases]
    pdfs = {item[1]: item[2] for item in releases}
    transport = FakeTransport(_site_handler(entries, pdfs))
    extractor = _extractor_for(
        [(url, payload, text) for _, url, payload, text in releases]
    )
    pre_out = tmp_path / "pre2015.csv"
    args = _args(
        root,
        tmp_path / "summary.json",
        as_of="2015-12-31",
        from_date="2014-01-01",
        to_date="2015-12-31",
        output_pre2015=pre_out,
    )
    code, _stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    raw = pre_out.read_bytes()
    assert raw.endswith(b"\n")
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8"))))
    assert rows[0] == PRE2015_HEADER
    assert len(rows) == 3
    assert {row[1] for row in rows[1:]} == {"2014-08-01"}
    by_company = {row[5]: row for row in rows[1:]}
    missing = by_company["Missing Ltd."]
    assert missing[4] == ""
    assert missing[6] == _official("ind_prs01082014.pdf")
    assert missing[7].isdigit()
    assert missing[8] == "UNRESOLVED_SYMBOL"
    zed = by_company["Zed Ltd."]
    assert zed[4] == "ZED"
    assert zed[8] == "STATED"
    first_bytes = raw
    args2 = _args(
        root,
        tmp_path / "summary-2.json",
        as_of="2015-12-31",
        from_date="2014-01-01",
        to_date="2015-12-31",
        output_pre2015=pre_out,
    )
    transport2 = FakeTransport(_site_handler(entries, pdfs))
    code, _stdout, stderr = _run(
        args2, capsys, transport=transport2, extractor=extractor
    )
    assert code == 0, stderr
    assert pre_out.read_bytes() == first_bytes


def test_summary_sanitized_deterministic_counts_and_completeness_flags(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _data_root(tmp_path)
    existing = _existing_ledger(tmp_path / "existing.csv")
    r2013 = _release(
        date(2013, 5, 1),
        "ind_prs01052013.pdf",
        """CNX 500 Index

The changes shall become effective from May 15, 2013.

The following company is being excluded:

  Sr. No. Company Name        Symbol
    1     Old Ltd.            OLD
""",
    )
    r2016 = _release(
        date(2016, 4, 1),
        "ind_prs01042016.pdf",
        """Nifty 500

The changes shall become effective from April 15, 2016.

The following company is being included:

  Sr. No. Company Name        Symbol
    1     New Ltd.            NEW

Nifty 200

The changes shall become effective from April 15, 2016.

The following company is being excluded:

  Sr. No. Company Name        Symbol
    1     Gone Ltd.           GONE
""",
    )
    non_target = _release(
        date(2016, 5, 1),
        "ind_prs01052016.pdf",
        "Methodology notice mentioning Nifty 500 never changes constituents.\n",
    )
    releases = [r2013, r2016, non_target]
    entries = [item[0] for item in releases]
    pdfs = {item[1]: item[2] for item in releases}
    extractor = _extractor_for(
        [(url, payload, text) for _, url, payload, text in releases]
    )
    ledger_out = tmp_path / "combined.csv"
    pre_out = tmp_path / "pre2015.csv"
    summary_out = tmp_path / "summary.json"
    args = _args(
        root,
        summary_out,
        as_of="2016-12-31",
        from_date="2010-01-01",
        to_date="2016-12-31",
        output_ledger=ledger_out,
        output_pre2015=pre_out,
        existing_ledger=existing,
    )
    transport = FakeTransport(_site_handler(entries, pdfs))
    code, stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    summary = json.loads(stdout)
    assert set(summary) >= {
        "schema",
        "inputs",
        "selection",
        "selected",
        "already_retained",
        "retained",
        "fetched",
        "remaining",
        "failed_total",
        "failed_by_reason",
        "target_releases_by_year_index",
        "change_rows",
        "symbol_resolution",
        "failures",
        "artifacts",
        "pre2015_proof_complete",
        "2015_plus_complete",
    }
    assert summary["schema"] == SUMMARY_SCHEMA
    assert summary["selection"] == {
        "from_date": "2010-01-01",
        "to_date": "2016-12-31",
        "as_of": "2016-12-31",
        "max_downloads": 200,
    }
    assert summary["selected"] == 3
    assert summary["retained"] == 3
    assert summary["fetched"] == 3
    assert summary["remaining"] == 0
    assert summary["failed_total"] == 0
    assert summary["target_releases_by_year_index"] == {
        "2013": {"nifty200": 0, "nifty500": 1},
        "2016": {"nifty200": 1, "nifty500": 1},
    }
    assert summary["change_rows"]["parsed_total"] == 3
    assert summary["change_rows"]["by_index"] == {"nifty200": 1, "nifty500": 2}
    assert summary["change_rows"]["by_state_change"] == {
        "add": 1,
        "cancel_add": 0,
        "cancel_remove": 0,
        "remove": 2,
    }
    assert summary["symbol_resolution"]["resolved"] == 3
    assert summary["symbol_resolution"]["unresolved"] == 0
    assert summary["symbol_resolution"]["by_resolution"]["STATED"] == 3
    assert summary["failures"] == {
        "download_failures_by_year": {},
        "text_unavailable_by_year": {},
        "parse_failures_by_year": {},
        "symbol_resolution_failures_by_year": {},
    }
    assert summary["pre2015_proof_complete"] is True
    assert summary["2015_plus_complete"] is True
    assert (
        summary["inputs"]["discovery_page_sha256"]
        == hashlib.sha256(_press_html(entries).encode("utf-8")).hexdigest()
    )
    assert len(summary["inputs"]["selection_sha256"]) == 64
    assert summary["artifacts"] == {
        "ledger_sha256": hashlib.sha256(ledger_out.read_bytes()).hexdigest(),
        "pre2015_sha256": hashlib.sha256(pre_out.read_bytes()).hexdigest(),
    }
    serialized = json.dumps(summary, sort_keys=True)
    assert str(root) not in serialized
    assert str(tmp_path) not in serialized
    assert "generated_at" not in summary
    assert "timestamp" not in serialized

    # Second and third runs on the unchanged retained corpus are byte-identical.
    transport2 = FakeTransport(_site_handler(entries, pdfs))
    code, stdout2, stderr = _run(
        args, capsys, transport=transport2, extractor=extractor
    )
    assert code == 0, stderr
    summary2 = json.loads(stdout2)
    assert summary2["fetched"] == 0
    assert summary2["already_retained"] == 3
    ledger_bytes = ledger_out.read_bytes()
    pre_bytes = pre_out.read_bytes()
    summary_bytes = summary_out.read_bytes()
    transport3 = FakeTransport(_site_handler(entries, pdfs))
    code, stdout3, stderr = _run(
        args, capsys, transport=transport3, extractor=extractor
    )
    assert code == 0, stderr
    assert json.loads(stdout3) == summary2
    assert summary_out.read_bytes() == summary_bytes
    assert ledger_out.read_bytes() == ledger_bytes
    assert pre_out.read_bytes() == pre_bytes


def test_completeness_flags_report_window_specific_gaps(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _data_root(tmp_path)
    existing = _existing_ledger(tmp_path / "existing.csv")
    good_2013 = _release(
        date(2013, 5, 1),
        "ind_prs01052013.pdf",
        """CNX 500 Index

The changes shall become effective from May 15, 2013.

The following company is being excluded:

  Sr. No. Company Name        Symbol
    1     Old Ltd.            OLD
""",
    )
    failed_2016_entry = (date(2016, 4, 1), "ind_prs01042016.pdf", "missing")
    good_2013_entry, url_2013, payload_2013, text_2013 = good_2013
    bad_url = _official("ind_prs01042016.pdf")
    transport = FakeTransport(
        _site_handler(
            [good_2013_entry, failed_2016_entry],
            {url_2013: payload_2013},
            overrides={
                bad_url: _response(
                    404,
                    b"<html>missing</html>",
                    url=bad_url,
                    headers=[("Content-Type", "text/html")],
                )
            },
        )
    )
    extractor = _extractor_for([(url_2013, payload_2013, text_2013)])
    args = _args(
        root,
        tmp_path / "summary.json",
        as_of="2016-12-31",
        from_date="2010-01-01",
        to_date="2016-12-31",
        output_ledger=tmp_path / "combined.csv",
        output_pre2015=tmp_path / "pre2015.csv",
        existing_ledger=existing,
    )
    code, stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    summary = json.loads(stdout)
    assert summary["failed_by_reason"] == {"http_status": 1}
    assert summary["pre2015_proof_complete"] is True
    assert summary["2015_plus_complete"] is False


def test_cli_never_prints_raw_html_pdf_or_credentials(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _data_root(tmp_path)
    release = _release(
        date(2013, 1, 2),
        "ind_prs02012013.pdf",
        "S&P CNX 500 Index\n\nThe changes shall become effective from January 15, 2013.\n\n"
        "The following company is being excluded:\n\n"
        "  Sr. No. Company Name Symbol\n 1 Secret Raw Constituent Ltd. SECRET\n",
    )
    entry, url, payload, text = release
    transport = FakeTransport(_site_handler([entry], {url: payload}))
    extractor = _extractor_for([(url, payload, text)])
    args = _args(
        root,
        tmp_path / "summary.json",
        as_of="2014-12-31",
        from_date="2010-01-01",
        to_date="2014-12-31",
        output_pre2015=tmp_path / "pre2015.csv",
    )
    code, stdout, stderr = _run(args, capsys, transport=transport, extractor=extractor)
    assert code == 0, stderr
    assert "SECRET" not in stdout
    assert "%PDF-" not in stdout
    assert "<html" not in stdout
    assert str(root) not in stdout
    assert str(tmp_path) not in stdout
    assert "User-Agent" not in stdout
    # The public pre-2015 extraction may contain company names and symbols, never full raw lists.
    rows = list(csv.DictReader((tmp_path / "pre2015.csv").open(encoding="utf-8")))
    assert len(rows) == 1
    assert rows[0]["symbol"] == "SECRET"
