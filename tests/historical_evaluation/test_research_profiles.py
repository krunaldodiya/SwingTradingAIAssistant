from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from swing_trading_ai_assistant.historical_evaluation import (
    research_profiles as profiles,
)

CORE_DISPLAY = (
    "Swing Growth V3",
    "Swing Growth V4",
    "Fast",
    "Breadth",
    "Defensive",
    "Rank-First Daily",
    "Selective Sizing",
)


def test_core_catalog_has_seven_profiles_and_dynamic_alias() -> None:
    rows = profiles.list_profiles()
    assert len(rows) == 7
    assert tuple(row.id for row in rows) == profiles.CORE_PROFILE_IDS
    assert profiles.CORE_PROFILE_IDS[-1] == "selective-sizing-pooled"
    assert tuple(row.display_name for row in rows) == CORE_DISPLAY
    assert profiles.resolve_profile("dynamic-sizing").id == "selective-sizing-pooled"
    assert profiles.resolve_profile("Dynamic Sizing").id == "selective-sizing-pooled"
    assert all(not row.legacy for row in rows)
    assert "swing-growth-v5" not in {row.id for row in rows}
    legacy = {row.id: row for row in profiles.list_profiles(include_legacy=True)}
    assert legacy["selective-sizing"].legacy
    assert legacy["selective-sizing"].engine_profile == "selective-sizing-rotating"
    assert legacy["buffered-breadth"].display_name == "Buffered Breadth"
    assert legacy["buffered-breadth"].legacy
    assert legacy["swing-growth-v5"].legacy


def test_capabilities_report_unavailable_workflow_or_universe() -> None:
    support = profiles.profile_support("selective-sizing-pooled", "historical_backtest")
    assert support["supported"]
    assert support["universes"] == ["NIFTY_500", "NIFTY_200"]
    missing = profiles.profile_support("selective-sizing-pooled", "live_trading")
    assert not missing["supported"]
    assert "not registered" in missing["reason"]
    scheduled = profiles.profile_support("rank-first-daily", "scheduled_paper_control")
    assert scheduled["universes"] == ["NIFTY_500"]
    assert "only" in scheduled["unavailable"]["NIFTY_200"]
    with pytest.raises(profiles.ProfileError, match="only"):
        profiles.validate_selection(
            "rank-first-daily",
            universe="NIFTY_200",
            workflow="scheduled_paper_control",
        )
    with pytest.raises(profiles.ProfileError, match="unknown research profile"):
        profiles.resolve_profile("does-not-exist")
    with pytest.raises(profiles.ProfileError, match="excluded"):
        profiles.validate_selection(
            "swing-growth-v5", universe="NIFTY_500", workflow="historical_backtest"
        )


@pytest.mark.parametrize("profile_id", profiles.CORE_PROFILE_IDS)
def test_each_core_profile_dispatches_to_real_engine_on_fixture(
    profile_id: str,
) -> None:
    report = profiles.run_profile(profile_id, universe="NIFTY_500", fixture=True)
    assert report["schema"] == "research-profile-run@v1"
    assert report["identity"]["profile"] == profile_id
    expected = (
        "walkforward_eval"
        if profile_id.startswith("swing-growth")
        else "rotation_challenger"
    )
    assert report["engine"] == expected
    assert report["research_only"] is True
    assert report["scheduled_paper_changed"] is False
    assert report["broker_actions"] == []
    result = report["result"]
    assert result["status"] == "FIXTURE_COMPLETE"
    assert result["engine"] == expected


def test_selective_sizing_fixture_is_pooled_single_ledger_not_control() -> None:
    control_result = profiles.run_profile("rank-first-daily", fixture=True)["result"]
    pooled_result = profiles.run_profile("selective-sizing-pooled", fixture=True)[
        "result"
    ]
    control = control_result["metrics"]
    pooled = pooled_result["metrics"]
    assert pooled["ending_equity_inr"] != control["ending_equity_inr"]
    assert pooled_result["nav_digest"] != control_result["nav_digest"]


def test_legacy_rotating_selective_and_buffered_breadth_remain_available() -> None:
    report = profiles.run_profile("buffered-breadth", fixture=True)
    assert report["identity"]["profile"] == "buffered-breadth"
    assert report["result"]["engine"] == "rotation_challenger"
    assert report["result"]["engine_profile"] == "breadth_buffer"
    assert report["result"]["status"] == "FIXTURE_COMPLETE"
    rotating = profiles.run_profile("selective-sizing", fixture=True)
    assert rotating["identity"]["profile"] == "selective-sizing"
    assert rotating["result"]["engine_profile"] == "selective-sizing-rotating"
    assert rotating["result"]["status"] == "FIXTURE_COMPLETE"


def test_config_and_report_identity_survive_save_reopen(tmp_path: Path) -> None:
    config_path = tmp_path / "selector.json"
    saved = profiles.save_config(
        config_path,
        "selective-sizing-pooled",
        universe="NIFTY_200",
        options={"cost_bps": 25},
    )
    assert saved["profile"] == "selective-sizing-pooled"
    reopened = profiles.load_config(config_path)
    assert reopened["profile"] == "selective-sizing-pooled"
    assert reopened["universe"] == "NIFTY_200"
    assert reopened["resolved_profile"] == "selective-sizing-pooled"
    alias_path = tmp_path / "alias.json"
    alias = profiles.save_config(alias_path, "dynamic-sizing")
    assert alias["profile"] == "selective-sizing-pooled"
    assert profiles.load_config(alias_path)["profile"] == "selective-sizing-pooled"
    report = profiles.run_profile("fast", universe="NIFTY_500", fixture=True)
    report_path = tmp_path / "report.json"
    profiles.save_report(report_path, report)
    loaded = profiles.load_report(report_path)
    assert loaded["profile"] == "fast"
    assert loaded["identity"]["profile"] == "fast"
    assert loaded["identity"]["display_name"] == "Fast"
    assert loaded["result"]["status"] == "FIXTURE_COMPLETE"
    tampered = json.loads(report_path.read_text())
    tampered["identity"]["profile"] = "breadth"
    report_path.write_text(json.dumps(tampered))
    with pytest.raises(profiles.ProfileError, match="identity mismatch"):
        profiles.load_report(report_path)


def test_fresh_restart_cli_lists_all_seven_together() -> None:
    repo = Path(__file__).resolve().parents[2]
    env = {"PYTHONPATH": str(repo / "src")}
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "swing_trading_ai_assistant.historical_evaluation.research_profiles_cli",
            "list",
            "--output",
            "json",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["core_profile_ids"] == list(profiles.CORE_PROFILE_IDS)
    assert [row["display_name"] for row in payload["profiles"]] == list(CORE_DISPLAY)
    assert all("workflows" in row for row in payload["profiles"])
