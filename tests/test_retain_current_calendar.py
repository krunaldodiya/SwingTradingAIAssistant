"""The capture preflight retains today's schedule before any provider work."""

from __future__ import annotations

import importlib.util
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from swing_trading_ai_assistant.market_data.schedule_evidence import (
    ScheduleFailureCode,
    ScheduleOutcome,
)

_SPEC = importlib.util.spec_from_file_location(
    "retain_current_calendar",
    Path(__file__).parents[1] / "scripts" / "retain_current_calendar.py",
)
assert _SPEC is not None and _SPEC.loader is not None
calendar_script = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(calendar_script)


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "store"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    return root


def test_preflight_retains_the_current_schedule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    schedule = SimpleNamespace(
        covered_from=date(2026, 10, 1),
        covered_to=date(2026, 11, 8),
        source="nse-upstox-composed-calendar",
    )

    class FakeStore:
        def __init__(self, root: Path, lease: object) -> None:
            del root, lease

        def retain(self, value: object) -> object:
            return SimpleNamespace(
                outcome=ScheduleOutcome.RETAINED,
                failure_code=ScheduleFailureCode.NONE,
                schedule=value,
                canonical_bytes=b"",
                digest="a" * 64,
                relative_path="calendar-schedules/sha256/" + "a" * 64 + ".json",
            )

    monkeypatch.setattr(
        calendar_script,
        "acquire_current_calendar_evidence_v1",
        lambda **kwargs: SimpleNamespace(schedule=schedule),
    )
    monkeypatch.setattr(calendar_script, "ScheduleEvidenceStore", FakeStore)

    result = calendar_script.main(
        ["--storage-root", str(_root(tmp_path)), "--coverage-days", "40"]
    )

    payload = json.loads(capsys.readouterr().out)
    assert result == 0
    assert payload["digest"] == "a" * 64
    assert payload["coverage_to"] == "2026-11-08"


def test_preflight_reports_an_unavailable_calendar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(**kwargs: object) -> object:
        del kwargs
        raise RuntimeError("unavailable")

    monkeypatch.setattr(calendar_script, "acquire_current_calendar_evidence_v1", fail)

    result = calendar_script.main(
        ["--storage-root", str(_root(tmp_path)), "--coverage-days", "40"]
    )

    assert result == 3
    assert "calendar_unavailable" in capsys.readouterr().err


def test_preflight_rejects_a_relative_root(tmp_path: Path) -> None:
    result = calendar_script.main(["--storage-root", "relative"])

    assert result == 2
