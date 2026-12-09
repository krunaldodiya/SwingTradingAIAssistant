"""Tests for point-in-time membership evidence and fallback."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

from swing_trading_ai_assistant.historical_evaluation.membership import (
    CURRENT_BIASED,
    POINT_IN_TIME,
    load_membership_evidence,
)


def _snapshot(
    root: Path,
    name: str,
    start: str,
    end: str,
    members: list[str],
) -> None:
    directory = root / "universe_snapshots" / "point-in-time"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{name}.json").write_text(
        json.dumps(
            {
                "schema": "nifty-point-in-time-universe@v1",
                "effective_from": start,
                "effective_to": end,
                "source": "official-nse-snapshot",
                "retrieved_at": datetime(2026, 1, 1, tzinfo=UTC).isoformat(),
                "members": members,
            }
        )
    )


def test_missing_snapshots_fall_back_explicitly(tmp_path: Path) -> None:
    evidence = load_membership_evidence(
        tmp_path, start=date(2023, 1, 1), end=date(2023, 12, 31)
    )
    assert evidence.basis == CURRENT_BIASED
    assert evidence.reason == "NO_POINT_IN_TIME_SNAPSHOTS"
    assert evidence.is_member("RELIANCE", date(2023, 6, 1)) is None


def test_complete_snapshots_enable_point_in_time_membership(tmp_path: Path) -> None:
    _snapshot(
        tmp_path,
        "2023-h1",
        "2023-01-01",
        "2023-06-30",
        ["RELIANCE", "TCS"],
    )
    _snapshot(
        tmp_path,
        "2023-h2",
        "2023-07-01",
        "2023-12-31",
        ["INFY", "TCS"],
    )
    evidence = load_membership_evidence(
        tmp_path, start=date(2023, 1, 1), end=date(2023, 12, 31)
    )
    assert evidence.basis == POINT_IN_TIME
    assert evidence.reason is None
    assert evidence.identity_sha256 is not None
    assert evidence.is_member("RELIANCE", date(2023, 6, 1)) is True
    assert evidence.is_member("RELIANCE", date(2023, 8, 1)) is False
    assert evidence.is_member("INFY", date(2023, 8, 1)) is True


def test_incomplete_or_invalid_snapshots_fall_back(tmp_path: Path) -> None:
    _snapshot(
        tmp_path,
        "2023-h1",
        "2023-01-01",
        "2023-06-30",
        ["RELIANCE"],
    )
    gap = load_membership_evidence(
        tmp_path, start=date(2023, 1, 1), end=date(2023, 12, 31)
    )
    assert gap.basis == CURRENT_BIASED
    assert gap.reason in {
        "POINT_IN_TIME_COVERAGE_GAP",
        "POINT_IN_TIME_COVERAGE_INCOMPLETE",
    }

    directory = tmp_path / "universe_snapshots" / "point-in-time"
    (directory / "2023-h1.json").write_text("{bad")
    invalid = load_membership_evidence(
        tmp_path, start=date(2023, 1, 1), end=date(2023, 6, 30)
    )
    assert invalid.basis == CURRENT_BIASED
    assert invalid.reason == "POINT_IN_TIME_SNAPSHOTS_INVALID"
