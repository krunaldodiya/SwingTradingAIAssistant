"""Sanitized offline tests for loud Rotation-4 review health alerts."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "research" / "rotation_challenger"))

import rotation4_readiness as readiness  # noqa: E402


def test_review_health_alert_blocked_stale_counts_and_redacts_blockers() -> None:
    report = {
        "assessment_status": "BLOCKED",
        "status": "BLOCKED",
        "ranking_session": "2026-12-24",
        "blockers": [
            "TRADE_WITHOUT_ORDER",
            "SECTION_FAILED_ORDERS",
            "TRADE_WITHOUT_ORDER",
            "MALFORMED_RESPONSE",
            "PRIVATE order-id SECRET-123",
            "secret-account-token",
        ],
        "holdings": [{"symbol": "PRIVATE-SYMBOL", "quantity": 999}],
        "cash": {"verified_cash": {"usable_paise": 987654321}},
    }
    line = readiness.review_health_alert(report, latest_completed_session="2026-12-26")
    assert line is not None
    assert line.startswith("ROTATION4_REVIEW_ALERT ")
    assert "status=BLOCKED" in line
    assert "ranking_session=2026-12-24" in line
    assert "latest_completed_session=2026-12-26" in line
    assert "stale_vs_completed=true" in line
    assert (
        "top_blockers=TRADE_WITHOUT_ORDER:2,UNCLASSIFIED:2,MALFORMED_RESPONSE:1"
    ) in line
    assert "total_blockers=6" in line
    assert "\n" not in line
    for private in (
        "PRIVATE-SYMBOL",
        "SECRET-123",
        "secret-account-token",
        "987654321",
    ):
        assert private not in line


def test_review_health_alert_stale_non_blocked_still_alerts() -> None:
    line = readiness.review_health_alert(
        {
            "assessment_status": "OWNER_ATTESTED_REVIEW",
            "blockers": [],
            "ranking_session": "2026-12-24",
        },
        latest_completed_session="2026-12-26",
    )
    assert line is not None
    assert "status=OWNER_ATTESTED_REVIEW" in line
    assert "stale_vs_completed=true" in line
    assert "top_blockers=NONE" in line
    assert "total_blockers=0" in line


def test_review_health_alert_blocked_without_stale_still_alerts() -> None:
    line = readiness.review_health_alert(
        {
            "assessment_status": "BLOCKED",
            "blockers": ["OPENING_LEDGER_MISSING"],
            "ranking_session": "2026-12-26",
        },
        latest_completed_session="2026-12-26",
    )
    assert line is not None
    assert "status=BLOCKED" in line
    assert "stale_vs_completed=false" in line
    assert "top_blockers=OPENING_LEDGER_MISSING:1" in line


@pytest.mark.parametrize("status", ["OWNER_ATTESTED_REVIEW", "VERIFIED_REVIEW"])
def test_review_health_alert_clean_non_stale_review_has_no_false_alarm(
    status: str,
) -> None:
    assert (
        readiness.review_health_alert(
            {
                "assessment_status": status,
                "blockers": [],
                "ranking_session": "2026-12-26",
            },
            latest_completed_session="2026-12-26",
        )
        is None
    )


def test_run_private_review_returns_latest_completed_session(tmp_path) -> None:
    root = tmp_path / "root"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    _ledger, snapshot, evidence = readiness.synthetic_demo_fixture()
    result = readiness.run_private_review(
        root,
        ledger_path=tmp_path / "missing-ledger.json",
        now=evidence.request_time,
        snapshot_reader=lambda *_args: snapshot,
        market_builder=lambda **_kwargs: evidence,
    )
    assert result["latest_completed_session"] == "2026-12-18"
    assert result["report"]["assessment_status"] == "BLOCKED"


def test_cli_review_emits_stderr_alert_for_blocked_then_silent_when_clean(
    tmp_path, capsys, monkeypatch
) -> None:
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    ledger, snapshot, evidence = readiness.synthetic_demo_fixture()
    report = readiness.run_review(
        ledger,
        snapshot,
        evidence,
        request_time=evidence.request_time,
        recheck=lambda: (snapshot, evidence),
    )
    blocked = copy.deepcopy(report)
    blocked["assessment_status"] = "BLOCKED"
    blocked["status"] = "BLOCKED"
    blocked["ranking_session"] = "2026-12-24"
    blocked["blockers"] = ["SECTION_FAILED_ORDERS", "TRADE_WITHOUT_ORDER"]
    blocked["cash"]["settled_cash_paise"] = 987654321
    monkeypatch.setattr(
        readiness,
        "run_private_review",
        lambda *_args, **_kwargs: {
            "report": blocked,
            "ledger_loaded": True,
            "record_status": None,
            "latest_completed_session": "2026-12-26",
            "warnings": [],
        },
    )
    blocked_output = cache / "swing-trading-ai-assistant" / "tmp" / "blocked-review"
    assert (
        readiness.main(
            [
                "review",
                "--data-root",
                str(tmp_path),
                "--output",
                str(blocked_output),
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    assert json.loads(captured.out)["status"] == "BLOCKED"
    lines = captured.err.splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("ROTATION4_REVIEW_ALERT ")
    assert "status=BLOCKED" in lines[0]
    assert "ranking_session=2026-12-24" in lines[0]
    assert "stale_vs_completed=true" in lines[0]
    assert "top_blockers=SECTION_FAILED_ORDERS:1,TRADE_WITHOUT_ORDER:1" in lines[0]
    assert "987654321" not in captured.out + captured.err
    assert str(tmp_path) not in lines[0]

    clean = copy.deepcopy(report)
    clean["assessment_status"] = "OWNER_ATTESTED_REVIEW"
    clean["status"] = "OWNER_ATTESTED_REVIEW"
    clean["ranking_session"] = "2026-12-26"
    clean["blockers"] = []
    monkeypatch.setattr(
        readiness,
        "run_private_review",
        lambda *_args, **_kwargs: {
            "report": clean,
            "ledger_loaded": True,
            "record_status": None,
            "latest_completed_session": "2026-12-26",
            "warnings": [],
        },
    )
    clean_output = cache / "swing-trading-ai-assistant" / "tmp" / "clean-review"
    assert (
        readiness.main(
            [
                "review",
                "--data-root",
                str(tmp_path),
                "--output",
                str(clean_output),
            ]
        )
        == 0
    )
    clean_captured = capsys.readouterr()
    assert json.loads(clean_captured.out)["status"] == "OWNER_ATTESTED_REVIEW"
    assert clean_captured.err == ""


def test_review_health_alert_closed_enumeration_redacts_identifier_like_codes() -> None:
    report = {
        "assessment_status": "STATUS_CANARY_XYZ_123456",
        "ranking_session": "2026-12-24",
        "blockers": [
            "ACCT_XYZ123456",
            "ORDER_998877",
            "TRADE_WITHOUT_ORDER",
            "ACCT_XYZ123456",
            "SECTION_FAILED_ORDERS",
        ],
    }
    line = readiness.review_health_alert(report, latest_completed_session="2026-12-26")
    assert line is not None
    assert "status=UNKNOWN" in line
    assert "stale_vs_completed=true" in line
    assert (
        "top_blockers=UNCLASSIFIED:3,SECTION_FAILED_ORDERS:1,TRADE_WITHOUT_ORDER:1"
    ) in line
    assert "total_blockers=5" in line
    for canary in ("STATUS_CANARY_XYZ_123456", "ACCT_XYZ123456", "ORDER_998877"):
        assert canary not in line


def test_review_health_alert_accepts_known_generated_and_recheck_codes() -> None:
    report = {
        "assessment_status": "BLOCKED",
        "ranking_session": "2026-12-26",
        "blockers": [
            "FUNDS_COMPONENT_AMOUNT_MISMATCH_COLLATERAL",
            "RECHECK_FAILED_BROKER_AUTH_FAILED",
            "RECHECK_FAILED_ACCT_XYZ123456",
        ],
    }
    line = readiness.review_health_alert(report, latest_completed_session="2026-12-26")
    assert line is not None
    assert (
        "top_blockers=FUNDS_COMPONENT_AMOUNT_MISMATCH_COLLATERAL:1,"
        "RECHECK_FAILED_BROKER_AUTH_FAILED:1,UNCLASSIFIED:1"
    ) in line
    assert "total_blockers=3" in line
    assert "RECHECK_FAILED_ACCT_XYZ123456" not in line
