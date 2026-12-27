# ruff: noqa: S101, S107
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from research_browser.models import Watchlist, WatchlistItem
from research_browser.workspace_source import (
    company_history,
    compare_sessions,
    list_sessions,
    load_session_reports,
    load_timer_status,
    sanitize_csv_cell,
)

pytestmark = pytest.mark.django_db


def _make_user(
    username: str = "owner7b", password: str = "ValidPass-7B-Test!"
) -> object:
    user_model = get_user_model()
    return user_model.objects.create_user(
        username=username, email=f"{username}@example.test", password=password
    )


def _login(
    client: Client, username: str = "owner7b", password: str = "ValidPass-7B-Test!"
) -> None:
    resp = client.post("/login", {"identifier": username, "password": password})
    assert resp.status_code == 302


def test_list_sessions_includes_both_fixtures_and_surfaces_malformed(
    tmp_path: Path, settings
) -> None:
    fixtures = Path(__file__).resolve().parents[2] / "fixtures" / "research"
    for name in ("scan-2026-12-23.json", "scan-2026-12-24.json"):
        (tmp_path / name).write_text((fixtures / name).read_text())
    (tmp_path / "scan-2026-12-25.json").write_text("{broken json")
    settings.SWING_WEB_RESEARCH_DIR = tmp_path

    archive = list_sessions()
    assert archive["status"] == "AVAILABLE"
    ids = [s["session_id"] for s in archive["sessions"]]
    assert ids == ["scan-2026-12-25", "scan-2026-12-24", "scan-2026-12-23"]
    assert archive["sessions"][0]["status"] == "UNAVAILABLE"
    assert archive["sessions"][0]["reason"] == "MALFORMED_RETAINED_SESSION"
    assert archive["sessions"][1]["status"] == "AVAILABLE"
    assert archive["sessions"][2]["status"] == "AVAILABLE"


def test_compare_and_company_history_preserve_ranks() -> None:
    cmp_data = compare_sessions("scan-2026-12-23", "scan-2026-12-24")
    assert [(r["group"], r["symbol"]) for r in cmp_data["entered"]] == [
        ("watchlist", "URBANGRID")
    ]
    assert [(r["group"], r["symbol"]) for r in cmp_data["dropped"]] == [
        ("watchlist", "CANOPYLAB")
    ]
    moved = {(r["group"], r["symbol"]): r for r in cmp_data["moved"]}
    assert moved[("watchlist", "NORTHSTAR")]["old_rank"] == 2
    assert moved[("watchlist", "NORTHSTAR")]["new_rank"] == 1
    assert moved[("watchlist", "NORTHSTAR")]["rank_delta"] == 1
    assert moved[("watchlist", "MONSOONFIN")]["rank_delta"] == -1

    hist = company_history("NORTHSTAR")
    assert hist["status"] == "AVAILABLE"
    assert [(r["session_id"], r["group"], r["rank"]) for r in hist["history"]] == [
        ("scan-2026-12-24", "candidate", 1),
        ("scan-2026-12-24", "watchlist", 1),
        ("scan-2026-12-23", "candidate", 1),
        ("scan-2026-12-23", "watchlist", 2),
    ]

    missing = company_history("NOTAREAL")
    assert missing["status"] == "UNAVAILABLE"


def test_reports_redact_private_paths_and_reject_symlinks(
    tmp_path: Path, settings
) -> None:
    fixtures = Path(__file__).resolve().parents[2] / "fixtures" / "research"
    (tmp_path / "scan-2026-12-24.json").write_text(
        (fixtures / "scan-2026-12-24.json").read_text()
    )
    (tmp_path / "premarket-2026-12-24.json").write_text(
        json.dumps({"summary": "ok /home/secret/file", "api_key": "never-leak"})
    )
    outside = tmp_path.parent / f"outside-{os.getpid()}.md"
    outside.write_text("should not be read")
    try:
        (tmp_path / "report-2026-12-24.md").symlink_to(outside)
        settings.SWING_WEB_RESEARCH_DIR = tmp_path
        payload = load_session_reports("scan-2026-12-24")
        assert payload["premarket"]["status"] == "AVAILABLE"
        assert "api_key" not in payload["premarket"]["data"]
        assert "/home/" not in payload["premarket"]["data"]["summary"]
        assert payload["close_report"]["status"] == "UNAVAILABLE"
        assert payload["close_report"]["reason"] == "MALFORMED_REPORT"
    finally:
        outside.unlink(missing_ok=True)


def test_timer_status_missing_invalid_and_valid(tmp_path: Path, settings) -> None:
    settings.SWING_WEB_TIMER_STATUS_FILE = None
    assert load_timer_status()["reason"] == "TIMER_STATUS_UNAVAILABLE"

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"schema": "wrong"}))
    settings.SWING_WEB_TIMER_STATUS_FILE = bad
    assert load_timer_status()["reason"] == "TIMER_STATUS_INVALID"

    good = tmp_path / "timer.json"
    good.write_text(
        json.dumps(
            {
                "schema": "timer-status-snapshot@v1",
                "active": True,
                "secret_token": "hidden",
            }
        )
    )
    settings.SWING_WEB_TIMER_STATUS_FILE = good
    loaded = load_timer_status()
    assert loaded["status"] == "AVAILABLE"
    assert "secret_token" not in loaded["data"]


def test_sanitize_csv_cell_neutralizes_formulas() -> None:
    assert sanitize_csv_cell("=CMD()").startswith("'=")
    assert sanitize_csv_cell("+SUM(A1)").startswith("'+")
    assert sanitize_csv_cell("-1+1").startswith("'-")
    assert sanitize_csv_cell("@foo").startswith("'@")
    assert sanitize_csv_cell("NORTHSTAR") == "NORTHSTAR"


def test_phase7b_routes_require_auth() -> None:
    client = Client()
    for url in (
        "/sessions/",
        "/compare/",
        "/watchlists/",
        "/status/",
        "/api/sessions",
        "/api/compare?a=scan-2026-12-23&b=scan-2026-12-24",
        "/exports/session/scan-2026-12-24/",
    ):
        resp = client.get(url)
        if url.startswith("/api/"):
            assert resp.status_code == 401, url
        else:
            assert resp.status_code == 302, url
            assert "/login" in resp["Location"]


def test_watchlist_crud_isolation_and_no_scan_mutation(
    tmp_path: Path, settings
) -> None:
    fixtures = Path(__file__).resolve().parents[2] / "fixtures" / "research"
    scan_copy = tmp_path / "scan-2026-12-24.json"
    original_bytes = (fixtures / "scan-2026-12-24.json").read_bytes()
    scan_copy.write_bytes(original_bytes)
    settings.SWING_WEB_RESEARCH_DIR = tmp_path

    owner_a = _make_user("ownera")
    _make_user("ownerb")
    client_a = Client()
    client_b = Client()
    _login(client_a, "ownera")
    _login(client_b, "ownerb")

    # Create watchlist as owner A
    create = client_a.post("/watchlists/", {"name": "Leaders", "notes": "=SUM(1,2)"})
    assert create.status_code == 302
    wl = Watchlist.objects.get(owner=owner_a, name="Leaders")

    # Duplicate case-insensitive rejected
    dup = client_a.post("/watchlists/", {"name": "leaders"})
    assert dup.status_code == 409

    # Add valid + invalid + duplicate symbol
    assert (
        client_a.post(
            f"/watchlists/{wl.id}/items/", {"symbol": "northstar", "note": "=bad"}
        ).status_code
        == 302
    )
    assert WatchlistItem.objects.filter(watchlist=wl, symbol="NORTHSTAR").exists()
    bad_sym = client_a.post(f"/watchlists/{wl.id}/items/", {"symbol": "../evil"})
    assert "INVALID_SYMBOL" in bad_sym["Location"]

    # Cross-user isolation: owner B gets 404 on every read/write/delete/export
    assert client_b.get(f"/watchlists/{wl.id}/").status_code == 404
    assert (
        client_b.post(f"/watchlists/{wl.id}/items/", {"symbol": "MCX"}).status_code
        == 404
    )
    assert client_b.post(f"/watchlists/{wl.id}/delete/").status_code == 404
    assert client_b.get(f"/exports/watchlist/{wl.id}/").status_code == 404

    # Export neutralizes formula cells and enforces no-store
    exp = client_a.get(f"/exports/watchlist/{wl.id}/")
    assert exp.status_code == 200
    assert "no-store" in exp["Cache-Control"]
    assert exp["X-Content-Type-Options"] == "nosniff"
    assert "'=bad" in exp.content.decode("utf-8")

    # Session export works and enforces no-store
    sexp = client_a.get("/exports/session/scan-2026-12-24/")
    assert sexp.status_code == 200
    assert "no-store" in sexp["Cache-Control"]
    assert "NORTHSTAR" in sexp.content.decode("utf-8")

    # Remove item & delete watchlist
    assert (
        client_a.post(f"/watchlists/{wl.id}/items/NORTHSTAR/delete/").status_code == 302
    )
    assert not WatchlistItem.objects.filter(watchlist=wl).exists()
    assert client_a.post(f"/watchlists/{wl.id}/delete/").status_code == 302
    assert not Watchlist.objects.filter(id=wl.id).exists()

    # Scan file untouched byte-for-byte
    assert scan_copy.read_bytes() == original_bytes


def test_redacts_full_posix_windows_paths_and_json_keys(
    tmp_path: Path, settings
) -> None:
    fixtures = Path(__file__).resolve().parents[2] / "fixtures" / "research"
    (tmp_path / "scan-2026-12-24.json").write_text(
        (fixtures / "scan-2026-12-24.json").read_text()
    )
    (tmp_path / "premarket-2026-12-24.json").write_text(
        json.dumps(
            {
                "note": r"see /home/alice/secret/report.md and C:\Users\Bob\Desktop\priv.csv",
                "/home/alice/key": "value",
                "data_root": "c:/users/bob/SwingTradingAIAssistantData/daily-scan/x.json",
            }
        )
    )
    settings.SWING_WEB_RESEARCH_DIR = tmp_path
    payload = load_session_reports("scan-2026-12-24")
    assert payload["premarket"]["status"] == "AVAILABLE"
    serialized = json.dumps(payload["premarket"]["data"])
    assert "alice" not in serialized.lower()
    assert "bob" not in serialized.lower()
    assert "secret" not in serialized.lower()
    assert "priv.csv" not in serialized.lower()
    assert "swingtradingaiassistantdata" not in serialized.lower()
    assert "[redacted-path]" in serialized


def test_non_finite_json_numbers_rejected_as_unavailable(
    tmp_path: Path, settings
) -> None:
    fixtures = Path(__file__).resolve().parents[2] / "fixtures" / "research"
    (tmp_path / "scan-2026-12-24.json").write_text(
        (fixtures / "scan-2026-12-24.json").read_text()
    )
    (tmp_path / "premarket-2026-12-24.json").write_text('{"huge": 1e999}')
    timer_path = tmp_path / "timer.json"
    timer_path.write_text('{"schema": "timer-status-snapshot@v1", "val": 1e999}')
    settings.SWING_WEB_RESEARCH_DIR = tmp_path
    settings.SWING_WEB_TIMER_STATUS_FILE = timer_path

    reports = load_session_reports("scan-2026-12-24")
    assert reports["premarket"]["status"] == "UNAVAILABLE"
    assert reports["premarket"]["reason"] == "MALFORMED_REPORT"

    timer = load_timer_status()
    assert timer["status"] == "UNAVAILABLE"
    assert timer["reason"] == "TIMER_STATUS_INVALID"


def test_company_history_propagates_truncation_flag(tmp_path: Path, settings) -> None:
    fixtures = Path(__file__).resolve().parents[2] / "fixtures" / "research"
    for name in ("scan-2026-12-23.json", "scan-2026-12-24.json"):
        (tmp_path / name).write_text((fixtures / name).read_text())
    settings.SWING_WEB_RESEARCH_DIR = tmp_path
    settings.SWING_WEB_MAX_SESSIONS = 1

    hist = company_history("MISSINGCO")
    assert hist["status"] == "UNAVAILABLE"
    assert hist["truncated"] is True
    assert hist["sessions_scanned"] == 1


def test_redaction_is_linear_time_and_preserves_colliding_keys(
    tmp_path: Path, settings
) -> None:
    fixtures = Path(__file__).resolve().parents[2] / "fixtures" / "research"
    (tmp_path / "scan-2026-12-24.json").write_text(
        (fixtures / "scan-2026-12-24.json").read_text()
    )
    long_clean = "a" * 100_000
    long_marked = "p" * 20_000 + "/SwingTradingAIAssistantData/" + "q" * 20_000
    (tmp_path / "premarket-2026-12-24.json").write_text(
        json.dumps(
            {
                "long_clean": long_clean,
                "long_marked": long_marked,
                "/home/alice/a.json": {"count": 1},
                "/home/alice/b.json": {"count": 2},
                "[redacted-path]#2": {"count": 3},
            }
        )
    )
    settings.SWING_WEB_RESEARCH_DIR = tmp_path

    start = time.monotonic()
    payload = load_session_reports("scan-2026-12-24")
    elapsed = time.monotonic() - start
    assert elapsed < 1.0
    assert payload["premarket"]["status"] == "AVAILABLE"
    data = payload["premarket"]["data"]
    assert data["long_clean"] == long_clean
    assert data["long_marked"] == "[redacted-path]"
    counts = sorted(
        v["count"] for v in data.values() if isinstance(v, dict) and "count" in v
    )
    assert counts == [1, 2, 3]
    serialized = json.dumps(data).lower()
    assert "alice" not in serialized
    assert "swingtradingaiassistantdata" not in serialized
