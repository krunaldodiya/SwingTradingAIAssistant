# ruff: noqa: S101, S105
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, override_settings

from research_browser.session_source import (
    SessionUnavailableError,
    latest_session_id,
    load_latest_session,
    load_session,
)

pytestmark = pytest.mark.django_db
PASSWORD = "test-owner-passphrase"
FIXTURE = Path(settings.SWING_WEB_RESEARCH_DIR) / "scan-2026-12-24.json"


def _page(response: Any) -> dict[str, Any]:
    if response.get("X-Inertia") == "true":
        return json.loads(response.content)
    match = re.search(
        rb'<script data-page="app" type="application/json">(.*?)</script>',
        response.content,
        re.DOTALL,
    )
    assert match is not None
    return json.loads(match.group(1).decode())


def _props(response: Any) -> dict[str, Any]:
    return _page(response)["props"]


def _client() -> Client:
    get_user_model().objects.create_user(
        username="owner", email="owner@example.test", password=PASSWORD
    )
    client = Client()
    assert (
        client.post(
            "/login",
            {"identifier": "owner", "password": PASSWORD, "next": ""},
        ).status_code
        == 302
    )
    return client


def test_home_redirects_to_latest_retained_session_and_parses_inertia() -> None:
    client = _client()
    home = client.get("/")
    assert home.status_code == 302
    assert home.url == "/session/scan-2026-12-24/"
    response = client.get(home.url)
    assert response.status_code == 200
    props = _props(response)
    session = props["session"]
    assert session["session_id"] == "scan-2026-12-24"
    assert session["classification"] == "SANITIZED_SYNTHETIC_FIXTURE"
    assert session["fixture"] is True
    timestamps = session["timestamps"]
    assert timestamps["request_time_ist"].endswith("IST")
    assert timestamps["exchange_session"] == "2026-12-24"
    assert "2026-12-24" in timestamps["ranking_cutoff"]
    assert "2026-12-24" in timestamps["price_time"]
    assert session["counts"]["total_stocks_scanned"] == 12
    assert len(session["candidates"]) == 4
    assert len(session["watchlist"]) == 4
    assert [row["rank"] for row in session["candidates"]] == [1, 2, 3, 4]
    assert [row["rank"] for row in session["watchlist"]] == [1, 2, 3, 4]
    assert session["candidates"][0]["symbol"] == "NORTHSTAR"
    assert session["candidates"][0]["industry"] == "Technology"
    assert session["candidates"][0]["price_inr"] == "1,284.50"
    assert session["candidates"][0]["excess_return"] == "+18.4%"
    assert session["candidates"][0]["setup_event"] == "LEADERSHIP_BREAKOUT"
    assert session["provenance"]["storage_root_hash_omitted"] is True
    assert session["provenance"]["loader_status"] == "LOADED_READ_ONLY"
    raw = response.content.decode()
    assert "f" * 64 not in raw
    assert "storage_root_sha256" not in raw
    assert _page(response)["encryptHistory"] is True
    inertia = client.get(home.url, HTTP_X_INERTIA="true")
    assert inertia.status_code == 200
    assert inertia["X-Inertia"] == "true"
    assert "X-Inertia" in inertia["Vary"]
    assert inertia.json()["component"] == "Session"
    assert inertia.json()["props"]["session"]["session_id"] == "scan-2026-12-24"
    assert inertia.json()["encryptHistory"] is True
    detail_page = client.get("/session/scan-2026-12-24/stocks/NORTHSTAR/")
    assert _page(detail_page)["encryptHistory"] is True
    anonymous = Client()
    login_page = anonymous.get("/login")
    assert login_page.status_code == 200
    assert "encryptHistory" not in _page(login_page)


def test_fixture_parity_for_shortlist_detail_provenance_and_api() -> None:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    scan = raw["scan"]
    assert raw["schema"] == "scan-decision-evidence-envelope@v1"
    assert {"schema", "decision_evidence_handle", "scan"} <= set(raw)
    assert raw["evidence_classification"] == "SANITIZED_SYNTHETIC_FIXTURE"
    assert set(scan) == {
        "schema",
        "scan_timestamp",
        "storage_root_sha256",
        "universe_type",
        "universe_evidence",
        "priority_validated_candidate_count",
        "tier2_fallback_triggered",
        "market_regime",
        "benchmark_median_return_20d",
        "total_stocks_scanned",
        "evaluated_symbols",
        "candidate_count",
        "eligible_count",
        "ineligible_count",
        "unknown_count",
        "candidates",
        "other_stocks",
        "runtime_code_identity_sha256",
        "result_identity_sha256",
    }
    client = _client()
    props = _props(client.get("/session/scan-2026-12-24/", HTTP_X_INERTIA="true"))
    session = props["session"]
    summary_keys = (
        "age_completed_sessions",
        "breakout_distance",
        "broken_high_level_inr",
        "current_price_inr",
        "event_session",
        "industry",
        "invalidation_condition",
        "price_action_quality",
        "relative_strength",
        "risk_per_share_inr",
        "sector_participation",
        "setup_direction",
        "setup_event",
        "supporting_stop_reference_inr",
        "volume_analysis",
    )
    expected_candidates = []
    for index, item in enumerate(scan["candidates"], start=1):
        summary = item["candidate_summary"]
        expected_candidates.append(
            {
                "bucket": "candidate",
                "rank": index,
                "symbol": item["symbol"],
                "isin": item["isin"],
                "exchange": item["exchange"],
                "universe_tier": item["universe_tier"],
                "industry": summary["industry"],
                "price_inr": summary["current_price_inr"],
                "decision": item["decision"],
                "safety_status": item["safety_eligibility"]["status"],
                "setup_event": summary["setup_event"],
                "setup_direction": summary["setup_direction"],
                "event_session": summary["event_session"],
                "excess_return": summary["relative_strength"]["excess_return"],
                "performance_score": None,
            }
        )
    expected_watchlist = [
        {
            "bucket": "watchlist",
            "rank": item["rank"],
            "symbol": item["symbol"],
            "isin": item["isin"],
            "exchange": None,
            "universe_tier": item["universe_tier"],
            "industry": item["industry"],
            "price_inr": item["current_price_inr"],
            "decision": item["mode"],
            "safety_status": None,
            "setup_event": item["setup_tier"],
            "setup_direction": None,
            "event_session": None,
            "excess_return": item["excess_return_20d"],
            "performance_score": item["performance_score"],
        }
        for item in scan["market_regime"]["breadth_v2"]["leadership_watchlist"]
    ]
    assert session["candidates"] == expected_candidates
    assert session["watchlist"] == expected_watchlist
    assert session["universe_type"] == scan["universe_type"]
    assert session["timestamps"]["request_time_ist"] == "24 Dec 2026, 16:46 IST"
    assert (
        session["timestamps"]["request_time_iso"] == "2026-12-24T16:46:24.956436+05:30"
    )
    assert session["timestamps"]["exchange_session"] == "2026-12-24"
    assert session["timestamps"]["ranking_cutoff"] == "2026-12-24 session close"
    assert session["timestamps"]["price_time"] == "2026-12-24 session close"
    assert session["regime"] == {
        "label": scan["market_regime"]["regime"],
        "breadth_regime": scan["market_regime"]["breadth_v2"]["regime_v2"],
        "uptrend_percent": scan["market_regime"]["uptrend_percent"],
        "downtrend_percent": scan["market_regime"]["downtrend_percent"],
        "benchmark_median_return_20d": scan["benchmark_median_return_20d"],
        "pct_positive_20d": scan["market_regime"]["breadth_v2"]["pct_positive_20d"],
        "pct_positive_60d": scan["market_regime"]["breadth_v2"]["pct_positive_60d"],
        "pct_positive_100d": scan["market_regime"]["breadth_v2"]["pct_positive_100d"],
        "cohort_size": scan["market_regime"]["breadth_v2"]["cohort_size"],
    }
    assert session["counts"] == {
        "total_stocks_scanned": scan["total_stocks_scanned"],
        "candidate_count": scan["candidate_count"],
        "eligible_count": scan["eligible_count"],
        "ineligible_count": scan["ineligible_count"],
        "unknown_count": scan["unknown_count"],
        "other_stock_count": len(scan["other_stocks"]),
        "watchlist_count": len(
            scan["market_regime"]["breadth_v2"]["leadership_watchlist"]
        ),
    }
    assert session["provenance"] == {
        "source_envelope_schema": raw["schema"],
        "source_scan_schema": scan["schema"],
        "evidence_classification": raw["evidence_classification"],
        "fixture": raw["evidence_classification"] == "SANITIZED_SYNTHETIC_FIXTURE",
        "retained_file": "scan-2026-12-24.json",
        "decision_evidence_handle": raw["decision_evidence_handle"],
        "runtime_code_identity_sha256": scan["runtime_code_identity_sha256"],
        "result_identity_sha256": scan["result_identity_sha256"],
        "universe_evidence": {
            "universe": scan["universe_evidence"]["universe"],
            "retrieved_at": scan["universe_evidence"]["retrieved_at"],
            "window_start": None,
            "window_end": None,
            "same_session_record_sha256": scan["universe_evidence"][
                "same_session_record_sha256"
            ],
            "sources": [
                {
                    "name": "nifty500",
                    "source_url": scan["universe_evidence"]["nifty500_source_url"],
                    "source_sha256": scan["universe_evidence"][
                        "nifty500_source_sha256"
                    ],
                }
            ],
        },
        "storage_root_hash_omitted": True,
        "loader_status": "LOADED_READ_ONLY",
    }
    for item in scan["candidates"]:
        detail_props = _props(
            client.get(
                f"/session/scan-2026-12-24/stocks/{item['symbol']}/",
                HTTP_X_INERTIA="true",
            )
        )
        summary = item["candidate_summary"]
        assert detail_props["stock"]["candidate"] == {
            "symbol": item["symbol"],
            "schema": item["schema"],
            "decision": item["decision"],
            "isin": item["isin"],
            "exchange": item["exchange"],
            "universe_tier": item["universe_tier"],
            "summary": {key: summary[key] for key in summary_keys if key in summary},
            "safety_eligibility": item["safety_eligibility"],
            "policy_decision": item["policy_decision"],
            "optional_context": item["optional_context"],
            "ai_guidance": item["ai_guidance"],
        }
    for item in scan["market_regime"]["breadth_v2"]["leadership_watchlist"]:
        detail_props = _props(
            client.get(
                f"/session/scan-2026-12-24/stocks/{item['symbol']}/",
                HTTP_X_INERTIA="true",
            )
        )
        assert detail_props["stock"]["watchlist"] == item
    for item in scan["other_stocks"]:
        detail_props = _props(
            client.get(
                f"/session/scan-2026-12-24/stocks/{item['symbol']}/",
                HTTP_X_INERTIA="true",
            )
        )
        assert detail_props["stock"]["other"] == item
    api = client.get("/api/session/latest")
    assert api.status_code == 200
    assert api["Cache-Control"].startswith("no-store")
    assert api.json()["status"] == "AVAILABLE"
    assert api.json()["session"] == session
    assert client.get("/api/session/scan-2026-12-24").json()["session"] == session


def test_stock_detail_combines_candidate_and_watchlist_and_handles_unavailable() -> (
    None
):
    client = _client()
    response = client.get("/session/scan-2026-12-24/stocks/NORTHSTAR/")
    assert response.status_code == 200
    props = _props(response)
    assert props["stock"]["symbol"] == "NORTHSTAR"
    assert props["stock"]["candidate"]["decision"] == "RESEARCH_CANDIDATE"
    assert (
        props["stock"]["candidate"]["summary"]["setup_event"] == "LEADERSHIP_BREAKOUT"
    )
    assert props["stock"]["candidate"]["summary"]["risk_per_share_inr"] == "12.40"
    assert (
        props["stock"]["candidate"]["policy_decision"]["decision_code"]
        == "RESEARCH_CANDIDATE"
    )
    assert props["stock"]["watchlist"]["rank"] == 1
    assert props["stock"]["watchlist"]["setup_tier"] == "STANDARD_LEADER"
    other = client.get("/session/scan-2026-12-24/stocks/ORBITPHARM/")
    assert other.status_code == 200
    assert _props(other)["stock"]["other"]["safety_status"] == "INELIGIBLE"
    assert (
        _props(other)["stock"]["other"]["failed_rule"]
        == "LOW_PRICE_AND_CIRCUIT_DISTANCE"
    )
    missing = client.get("/session/scan-2026-12-24/stocks/NOPE/")
    assert missing.status_code == 404
    assert _props(missing)["reason"] == "STOCK_NOT_FOUND"
    unknown = client.get("/session/scan-1999-01-01/")
    assert unknown.status_code == 404
    assert _props(unknown)["reason"] == "SESSION_NOT_FOUND"


def test_loader_fail_closed_for_missing_malformed_oversized_symlink_and_traversal(
    tmp_path: Path,
) -> None:
    with override_settings(SWING_WEB_RESEARCH_DIR=tmp_path / "missing"):
        assert latest_session_id() is None
        with pytest.raises(SessionUnavailableError, match="NO_RETAINED_SESSION"):
            load_latest_session()
    empty = tmp_path / "empty"
    empty.mkdir()
    with override_settings(SWING_WEB_RESEARCH_DIR=empty):
        assert latest_session_id() is None
    malformed = tmp_path / "malformed"
    malformed.mkdir()
    (malformed / "scan-2026-12-24.json").write_text("{not json", encoding="utf-8")
    with override_settings(SWING_WEB_RESEARCH_DIR=malformed):
        with pytest.raises(SessionUnavailableError, match="MALFORMED_RETAINED_SESSION"):
            load_latest_session()
        with pytest.raises(SessionUnavailableError, match="MALFORMED_RETAINED_SESSION"):
            load_session("scan-2026-12-24")
    direct = tmp_path / "direct"
    direct.mkdir()
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    (direct / "scan-2026-12-23.json").write_text(json.dumps(fixture), encoding="utf-8")
    (direct / "scan-2026-12-24.json").write_text(
        json.dumps(fixture).replace("2026-12-24T11:16:24.956436Z", "not-a-date"),
        encoding="utf-8",
    )
    with override_settings(SWING_WEB_RESEARCH_DIR=direct):
        with pytest.raises(SessionUnavailableError, match="MALFORMED_RETAINED_SESSION"):
            load_latest_session()
        assert load_session("scan-2026-12-23").view["session_id"] == "scan-2026-12-23"
        with pytest.raises(SessionUnavailableError, match="SESSION_NOT_FOUND"):
            load_session("../scan-2026-12-23")
    symlink_dir = tmp_path / "symlink"
    symlink_dir.mkdir()
    target = tmp_path / "outside.json"
    target.write_text(json.dumps(fixture), encoding="utf-8")
    (symlink_dir / "scan-2026-12-24.json").symlink_to(target)
    with override_settings(SWING_WEB_RESEARCH_DIR=symlink_dir):
        assert latest_session_id() == "scan-2026-12-24"
        with pytest.raises(SessionUnavailableError, match="MALFORMED_RETAINED_SESSION"):
            load_session("scan-2026-12-24")
    with (
        override_settings(
            SWING_WEB_RESEARCH_DIR=direct, SWING_WEB_RESEARCH_MAX_BYTES=10
        ),
        pytest.raises(SessionUnavailableError, match="MALFORMED_RETAINED_SESSION"),
    ):
        load_session("scan-2026-12-23")
    linked_root = tmp_path / "linked-root"
    linked_root.symlink_to(direct, target_is_directory=True)
    with (
        override_settings(SWING_WEB_RESEARCH_DIR=linked_root),
        pytest.raises(SessionUnavailableError, match="NO_RETAINED_SESSION"),
    ):
        load_session("scan-2026-12-23")
    with override_settings(SWING_WEB_RESEARCH_DIR=Path("relative/research")):
        assert latest_session_id() is None


def test_session_loader_rejects_nonfinite_values_and_sanitizes_private_fields(
    tmp_path: Path,
) -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    scan = fixture["scan"]
    scan["storage_root_sha256"] = "f" * 64
    scan["candidates"][0]["candidate_summary"]["invalidation_condition"] = (
        "/home/private-owner/secret-path"
    )
    scan["candidates"][0]["candidate_summary"]["token"] = "must-not-leak"
    scan["market_regime"]["breadth_v2"]["leadership_watchlist"][0]["api_secret"] = (
        "hidden"
    )
    directory = tmp_path / "research"
    directory.mkdir()
    (directory / "scan-2026-12-24.json").write_text(
        json.dumps(fixture), encoding="utf-8"
    )
    with override_settings(SWING_WEB_RESEARCH_DIR=directory):
        loaded = load_latest_session()
        assert loaded.view["provenance"]["storage_root_hash_omitted"] is True
        serialized = json.dumps(loaded.view)
        assert "f" * 64 not in serialized
        assert "storage_root_sha256" not in serialized
        assert "/home/private-owner" not in serialized
        assert "must-not-leak" not in serialized
        assert "hidden" not in serialized
        detail = loaded.stocks["NORTHSTAR"]["candidate"]["summary"]
        assert detail["invalidation_condition"] == "[redacted-private-value]"
        assert "token" not in detail
    bad = tmp_path / "nonfinite"
    bad.mkdir()
    (bad / "scan-2026-12-24.json").write_text(
        json.dumps(fixture).replace('"1,284.50"', "NaN"), encoding="utf-8"
    )
    with (
        override_settings(SWING_WEB_RESEARCH_DIR=bad),
        pytest.raises(SessionUnavailableError, match="MALFORMED_RETAINED_SESSION"),
    ):
        load_latest_session()


def test_session_page_surfaces_malformed_latest_without_falling_back(
    tmp_path: Path,
) -> None:
    fixture = FIXTURE.read_text(encoding="utf-8")
    directory = tmp_path / "research"
    directory.mkdir()
    (directory / "scan-2026-12-23.json").write_text(fixture, encoding="utf-8")
    (directory / "scan-2026-12-24.json").write_text("{broken", encoding="utf-8")
    client = _client()
    with override_settings(SWING_WEB_RESEARCH_DIR=directory):
        home = client.get("/")
        assert home.status_code == 302
        assert home.url == "/session/scan-2026-12-24/"
        page = client.get(home.url)
        assert page.status_code == 503
        assert _props(page)["reason"] == "MALFORMED_RETAINED_SESSION"
        assert _props(page)["sessionId"] == "scan-2026-12-24"
        api = client.get("/api/session/latest")
        assert api.status_code == 503
        assert api.json()["reason"] == "MALFORMED_RETAINED_SESSION"


def test_no_retained_session_and_unsupported_schema_are_explicit(
    tmp_path: Path,
) -> None:
    client = _client()
    missing_root = tmp_path / "missing-root"
    with override_settings(SWING_WEB_RESEARCH_DIR=missing_root):
        response = client.get("/")
        assert response.status_code == 503
        assert _props(response)["reason"] == "NO_RETAINED_SESSION"
        api = client.get("/api/session/latest")
        assert api.status_code == 503
        assert api.json() == {"status": "UNAVAILABLE", "reason": "NO_RETAINED_SESSION"}
    unsupported_dir = tmp_path / "unsupported"
    unsupported_dir.mkdir()
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    fixture["scan"]["schema"] = "swing-trade-scan@v999"
    (unsupported_dir / "scan-2026-12-24.json").write_text(
        json.dumps(fixture), encoding="utf-8"
    )
    with override_settings(SWING_WEB_RESEARCH_DIR=unsupported_dir):
        with pytest.raises(SessionUnavailableError, match="UNSUPPORTED_SESSION_SCHEMA"):
            load_latest_session()
        api = client.get("/api/session/scan-2026-12-24")
        assert api.status_code == 503
        assert api.json()["reason"] == "UNSUPPORTED_SESSION_SCHEMA"


def test_inertia_page_json_escapes_script_breakout_values(tmp_path: Path) -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    payload = "</script><script>alert(1)</script><img src=x onerror=alert(1)>"
    fixture["scan"]["candidates"][0]["candidate_summary"]["invalidation_condition"] = (
        payload
    )
    directory = tmp_path / "script-breakout"
    directory.mkdir()
    (directory / "scan-2026-12-24.json").write_text(
        json.dumps(fixture), encoding="utf-8"
    )
    client = _client()
    with override_settings(SWING_WEB_RESEARCH_DIR=directory):
        session_response = client.get("/session/scan-2026-12-24/")
        assert session_response.status_code == 200
        assert payload not in session_response.content.decode()
        detail_response = client.get("/session/scan-2026-12-24/stocks/NORTHSTAR/")
        assert detail_response.status_code == 200
        detail_raw = detail_response.content.decode()
        assert payload not in detail_raw
        assert "\\u003c/script\\u003e" in detail_raw
        props = _props(detail_response)
        assert (
            props["stock"]["candidate"]["summary"]["invalidation_condition"] == payload
        )


def test_api_session_not_found_and_no_private_identity_leak() -> None:
    client = _client()
    missing = client.get("/api/session/scan-1999-01-01")
    assert missing.status_code == 404
    assert missing.json() == {"status": "UNAVAILABLE", "reason": "SESSION_NOT_FOUND"}
    me = client.get("/api/me")
    assert me.json() == {"username": "owner"}
    assert me["Cache-Control"].startswith("no-store")


def test_direct_scan_object_and_required_fields_fail_closed(tmp_path: Path) -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    direct = dict(fixture["scan"])
    direct["evidence_classification"] = "SANITIZED_SYNTHETIC_FIXTURE"
    direct_dir = tmp_path / "direct-scan"
    direct_dir.mkdir()
    (direct_dir / "scan-2026-12-24.json").write_text(
        json.dumps(direct), encoding="utf-8"
    )
    with override_settings(SWING_WEB_RESEARCH_DIR=direct_dir):
        loaded = load_latest_session()
        assert loaded.view["provenance"]["source_envelope_schema"] == (
            "DIRECT_SCAN_OBJECT"
        )
        assert loaded.view["provenance"]["decision_evidence_handle"] is None
        assert loaded.view["fixture"] is True
    for missing in (
        "result_identity_sha256",
        "total_stocks_scanned",
        "candidate_count",
    ):
        broken = dict(fixture["scan"])
        broken.pop(missing)
        directory = tmp_path / f"missing-{missing}"
        directory.mkdir()
        (directory / "scan-2026-12-24.json").write_text(
            json.dumps(broken), encoding="utf-8"
        )
        with (
            override_settings(SWING_WEB_RESEARCH_DIR=directory),
            pytest.raises(SessionUnavailableError, match="INCOMPLETE_RETAINED_SESSION"),
        ):
            load_latest_session()
    negative = json.loads(json.dumps(fixture["scan"]))
    negative["candidate_count"] = -1
    directory = tmp_path / "negative-count"
    directory.mkdir()
    (directory / "scan-2026-12-24.json").write_text(
        json.dumps(negative), encoding="utf-8"
    )
    with (
        override_settings(SWING_WEB_RESEARCH_DIR=directory),
        pytest.raises(SessionUnavailableError, match="MALFORMED_RETAINED_SESSION"),
    ):
        load_latest_session()


def test_newer_symlink_or_nonregular_scan_never_falls_back_to_older_valid_scan(
    tmp_path: Path,
) -> None:
    fixture = FIXTURE.read_text(encoding="utf-8")
    target = tmp_path / "outside.json"
    target.write_text(fixture, encoding="utf-8")
    directory = tmp_path / "research"
    directory.mkdir()
    (directory / "scan-2026-12-23.json").write_text(fixture, encoding="utf-8")
    (directory / "scan-2026-12-24.json").symlink_to(target)
    client = _client()
    with override_settings(SWING_WEB_RESEARCH_DIR=directory):
        assert latest_session_id() == "scan-2026-12-24"
        with pytest.raises(SessionUnavailableError, match="MALFORMED_RETAINED_SESSION"):
            load_latest_session()
        home = client.get("/")
        assert home.status_code == 302
        assert home.url == "/session/scan-2026-12-24/"
        page = client.get(home.url)
        assert page.status_code == 503
        assert _props(page)["reason"] == "MALFORMED_RETAINED_SESSION"
        api = client.get("/api/session/latest")
        assert api.status_code == 503
        assert api.json()["reason"] == "MALFORMED_RETAINED_SESSION"
    (directory / "scan-2026-12-24.json").unlink()
    (directory / "scan-2026-12-24.json").mkdir()
    with override_settings(SWING_WEB_RESEARCH_DIR=directory):
        assert latest_session_id() == "scan-2026-12-24"
        with pytest.raises(SessionUnavailableError, match="MALFORMED_RETAINED_SESSION"):
            load_latest_session()


def test_universe_provenance_handles_every_supported_retained_source_shape(
    tmp_path: Path,
) -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    client = _client()
    cases = (
        (
            "NIFTY_50",
            {
                "universe": "NIFTY_50",
                "retrieved_at": "2026-12-24T11:15:13+00:00",
                "window_start": "2025-01-01",
                "window_end": "2026-12-24",
                "nifty50_source_url": "https://fixture.invalid/nifty50.csv",
                "nifty50_source_sha256": "1" * 64,
            },
            [
                {
                    "name": "nifty50",
                    "source_url": "https://fixture.invalid/nifty50.csv",
                    "source_sha256": "1" * 64,
                }
            ],
        ),
        (
            "NIFTY_200",
            {
                "universe": "NIFTY_200",
                "retrieved_at": "2026-12-24T11:15:13+00:00",
                "window_start": "2025-01-01",
                "window_end": "2026-12-24",
                "nifty100_source_url": "https://fixture.invalid/nifty100.csv",
                "nifty100_source_sha256": "2" * 64,
                "nifty200_source_url": "https://fixture.invalid/nifty200.csv",
                "nifty200_source_sha256": "3" * 64,
            },
            [
                {
                    "name": "nifty100",
                    "source_url": "https://fixture.invalid/nifty100.csv",
                    "source_sha256": "2" * 64,
                },
                {
                    "name": "nifty200",
                    "source_url": "https://fixture.invalid/nifty200.csv",
                    "source_sha256": "3" * 64,
                },
            ],
        ),
    )
    for universe_type, evidence, expected_sources in cases:
        raw = json.loads(json.dumps(fixture))
        raw["scan"]["universe_type"] = universe_type
        raw["scan"]["universe_evidence"] = evidence
        directory = tmp_path / universe_type.lower()
        directory.mkdir()
        (directory / "scan-2026-12-24.json").write_text(
            json.dumps(raw), encoding="utf-8"
        )
        with override_settings(SWING_WEB_RESEARCH_DIR=directory):
            api = client.get("/api/session/latest")
            assert api.status_code == 200
            session = api.json()["session"]
            assert session["universe_type"] == universe_type
            assert session["provenance"]["universe_evidence"] == {
                "universe": universe_type,
                "retrieved_at": evidence["retrieved_at"],
                "window_start": evidence["window_start"],
                "window_end": evidence["window_end"],
                "same_session_record_sha256": None,
                "sources": expected_sources,
            }
            html_session = _props(client.get("/session/scan-2026-12-24/"))["session"]
            assert html_session["provenance"] == session["provenance"]


def test_loader_rejects_missing_decision_session_and_invalid_symbols(
    tmp_path: Path,
) -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    missing_session = json.loads(json.dumps(fixture))
    del missing_session["scan"]["market_regime"]["breadth_v2"]["decision_session"]
    directory = tmp_path / "missing-session"
    directory.mkdir()
    (directory / "scan-2026-12-24.json").write_text(
        json.dumps(missing_session), encoding="utf-8"
    )
    with (
        override_settings(SWING_WEB_RESEARCH_DIR=directory),
        pytest.raises(SessionUnavailableError, match="INCOMPLETE_RETAINED_SESSION"),
    ):
        load_latest_session()
    invalid_symbol = json.loads(json.dumps(fixture))
    invalid_symbol["scan"]["candidates"][0]["symbol"] = "../NORTHSTAR"
    invalid_dir = tmp_path / "invalid-symbol"
    invalid_dir.mkdir()
    (invalid_dir / "scan-2026-12-24.json").write_text(
        json.dumps(invalid_symbol), encoding="utf-8"
    )
    with (
        override_settings(SWING_WEB_RESEARCH_DIR=invalid_dir),
        pytest.raises(SessionUnavailableError, match="MALFORMED_RETAINED_SESSION"),
    ):
        load_latest_session()
