"""Review regressions: missing-input alert identity and non-string symbols."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_scan_freshness import (
    COMPARISON,
    HELPER,
    PRIMARY,
    REPO,
    _calendar,
    _computed,
    _run_premarket,
    _write_canonical_watchlist,
)
from tests.test_scan_freshness_round3 import _premarket_repo

SESSION = "2026-12-02"
EXPECTED = "2026-12-01"


def _load_helper():
    spec = importlib.util.spec_from_file_location(
        "research_default_freshness_round5", HELPER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_morning(
    root: Path, premarket: Path, *, brief: Path | None = None
) -> subprocess.CompletedProcess[str]:
    out = premarket / f"research-default-{SESSION}.json"
    args = [
        sys.executable,
        str(HELPER),
        "morning",
        "--storage-root",
        str(root),
        "--for-session",
        SESSION,
        "--output",
        str(out),
        "--log",
        str(premarket / "premarket.log"),
        "--state",
        str(premarket / "freshness-alert-state.json"),
    ]
    if brief is not None:
        args += ["--brief", str(brief)]
    return subprocess.run(  # noqa: S603 - trusted repository test script
        args, capture_output=True, text=True, check=False
    )


def _base_root(tmp_path: Path) -> tuple[Path, Path, Path]:
    root = tmp_path / "data"
    root.mkdir(mode=0o700, parents=True)
    _calendar(
        root,
        ["2026-11-30", "2026-12-01", "2026-12-02"],
        ["2026-11-28", "2026-11-29"],
    )
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    premarket = daily / "premarket"
    premarket.mkdir(mode=0o700)
    return root, daily, premarket


def _write_valid_brief(premarket: Path) -> Path:
    brief = premarket / f"premarket-{SESSION}.json"
    brief.write_text(
        json.dumps(
            {
                "schema": "premarket-brief@v1",
                "status": "GENERATED",
                "for_session": SESSION,
                "as_of_session": EXPECTED,
                "latest_completed_session": EXPECTED,
            }
        ),
        encoding="utf-8",
    )
    return brief


def _write_failed_expected_artifact(
    daily: Path, missing_inputs: object, *, name: str | None = None
) -> None:
    payload = _computed(EXPECTED, status="NOT_COMPUTED", reason="missing_inputs")
    payload["profiles"] = None
    payload["missing_inputs"] = missing_inputs
    (daily / (name or f"research-default-{EXPECTED}.json")).write_text(
        json.dumps(payload), encoding="utf-8"
    )


def _run_after_close_missing(
    root: Path, daily: Path, *missing_values: str
) -> subprocess.CompletedProcess[str]:
    args = [
        sys.executable,
        str(HELPER),
        "after-close",
        "--storage-root",
        str(root),
        "--log-dir",
        str(daily),
        "--session",
        EXPECTED,
        "--output",
        str(daily / f"research-default-{EXPECTED}.json"),
        "--log",
        str(daily / f"scan-{EXPECTED}.err"),
        "--state",
        str(daily / "freshness-alert-state.json"),
    ]
    for value in missing_values:
        args += ["--missing-input", value]
    return subprocess.run(  # noqa: S603 - trusted repository test script
        args, capture_output=True, text=True, check=False
    )


def _after_close_fixture(tmp_path: Path) -> tuple[Path, Path, Path, Path, Path, Path]:
    root = tmp_path / "root"
    root.mkdir(mode=0o700, parents=True)
    canonical = _write_canonical_watchlist(root, EXPECTED)
    adjusted = root / "adjusted_daily"
    adjusted.mkdir(mode=0o700)
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    ledger = root / "forward-paper-shadow.jsonl"
    proc = subprocess.run(  # noqa: S603 - trusted repository test script
        [
            sys.executable,
            str(REPO / "research" / "rotation_challenger" / "forward_paper_shadow.py"),
            "--ledger",
            str(ledger),
            "record",
            "--session",
            EXPECTED,
            "--daily-scan-dir",
            str(daily),
            "--adjusted-daily-root",
            str(adjusted),
            "--ranked-watchlist",
            str(canonical),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    shadow = root / "shadow-summary.json"
    shadow.write_text(json.dumps(summary), encoding="utf-8")
    return root, daily, canonical, ledger, shadow, summary


def _run_after_close_full(
    root: Path, daily: Path, canonical: Path, ledger: Path, shadow: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - trusted repository test script
        [
            sys.executable,
            str(HELPER),
            "after-close",
            "--storage-root",
            str(root),
            "--log-dir",
            str(daily),
            "--session",
            EXPECTED,
            "--output",
            str(daily / f"research-default-{EXPECTED}.json"),
            "--report",
            str(daily / f"report-{EXPECTED}.md"),
            "--log",
            str(daily / f"scan-{EXPECTED}.err"),
            "--state",
            str(daily / "freshness-alert-state.json"),
            "--shadow-output",
            str(shadow),
            "--shadow-ledger",
            str(ledger),
            "--canonical-ranking",
            str(canonical),
            "--evidence-output",
            str(daily / f"research-default-evidence-{EXPECTED}.json"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_after_close_missing_input_identity_dedupes_and_alerts_on_change(
    tmp_path: Path,
) -> None:
    root = tmp_path / "data"
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700, parents=True)

    first = _run_after_close_missing(root, daily, "canonical_ranked_watchlist")
    assert first.returncode == 0, first.stderr
    payload = json.loads(
        (daily / f"research-default-{EXPECTED}.json").read_text(encoding="utf-8")
    )
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["reason"] == "missing_inputs"
    assert payload["missing_inputs"] == ["canonical_ranked_watchlist"]
    assert payload["alert"]["alert_emitted"] is True
    assert payload["alert"]["key"].endswith(
        "|missing_inputs=canonical_ranked_watchlist"
    )
    assert payload["alert"]["missing_inputs"] == ["canonical_ranked_watchlist"]
    state = json.loads(
        (daily / "freshness-alert-state.json").read_text(encoding="utf-8")
    )
    assert state["active"]["after_close"]["missing_inputs"] == [
        "canonical_ranked_watchlist"
    ]
    alerts = (daily / "freshness-alerts.log").read_text(encoding="utf-8")
    assert alerts.count("FRESHNESS_ALERT") == 1
    assert "missing_inputs=canonical_ranked_watchlist" in alerts

    # Changed blocker set for the same session is a distinct alert.
    second = _run_after_close_missing(root, daily, "adjusted_daily")
    assert second.returncode == 0, second.stderr
    payload = json.loads(
        (daily / f"research-default-{EXPECTED}.json").read_text(encoding="utf-8")
    )
    assert payload["alert"]["alert_emitted"] is True
    assert payload["alert"]["deduped"] is False
    assert payload["alert"]["key"].endswith("|missing_inputs=adjusted_daily")
    state = json.loads(
        (daily / "freshness-alert-state.json").read_text(encoding="utf-8")
    )
    assert state["active"]["after_close"]["missing_inputs"] == ["adjusted_daily"]
    alerts = (daily / "freshness-alerts.log").read_text(encoding="utf-8")
    assert alerts.count("FRESHNESS_ALERT") == 2
    assert "missing_inputs=adjusted_daily" in alerts

    # Identical set in any order or with duplicates stays deduped.
    ordered = _run_after_close_missing(
        root, daily, "canonical_ranked_watchlist", "adjusted_daily"
    )
    assert ordered.returncode == 0, ordered.stderr
    first_order = json.loads(
        (daily / f"research-default-{EXPECTED}.json").read_text(encoding="utf-8")
    )
    assert first_order["alert"]["alert_emitted"] is True
    assert first_order["alert"]["key"].endswith(
        "|missing_inputs=adjusted_daily,canonical_ranked_watchlist"
    )
    assert first_order["missing_inputs"] == [
        "adjusted_daily",
        "canonical_ranked_watchlist",
    ]
    reordered = _run_after_close_missing(
        root,
        daily,
        "canonical_ranked_watchlist",
        "adjusted_daily",
        "adjusted_daily",
    )
    assert reordered.returncode == 0, reordered.stderr
    second_order = json.loads(
        (daily / f"research-default-{EXPECTED}.json").read_text(encoding="utf-8")
    )
    assert second_order["alert"]["alert_emitted"] is False
    assert second_order["alert"]["deduped"] is True
    state = json.loads(
        (daily / "freshness-alert-state.json").read_text(encoding="utf-8")
    )
    assert state["active"]["after_close"]["seen_count"] == 2
    assert state["active"]["after_close"]["missing_inputs"] == [
        "adjusted_daily",
        "canonical_ranked_watchlist",
    ]
    alerts = (daily / "freshness-alerts.log").read_text(encoding="utf-8")
    assert alerts.count("FRESHNESS_ALERT") == 3

    # Unallowlisted raw values are dropped from identity, state, logs and artifacts.
    raw = _run_after_close_missing(
        root,
        daily,
        "PRIVATE_SECRET_VALUE",
        "adjusted_daily",
    )
    assert raw.returncode == 0, raw.stderr
    raw_text = (daily / f"research-default-{EXPECTED}.json").read_text(encoding="utf-8")
    alerts = (daily / "freshness-alerts.log").read_text(encoding="utf-8")
    state_text = (daily / "freshness-alert-state.json").read_text(encoding="utf-8")
    assert "PRIVATE_SECRET_VALUE" not in raw_text
    assert "PRIVATE_SECRET_VALUE" not in alerts
    assert "PRIVATE_SECRET_VALUE" not in state_text
    raw_payload = json.loads(raw_text)
    assert raw_payload["missing_inputs"] == ["adjusted_daily"]
    assert raw_payload["alert"]["key"].endswith("|missing_inputs=adjusted_daily")

    # Recovery with complete evidence clears active state once.
    full_root, full_daily, canonical, ledger, shadow, _summary = _after_close_fixture(
        tmp_path / "recovery"
    )
    seed = _run_after_close_missing(full_root, full_daily, "adjusted_daily")
    assert seed.returncode == 0, seed.stderr
    recovered = _run_after_close_full(full_root, full_daily, canonical, ledger, shadow)
    assert recovered.returncode == 0, recovered.stderr
    recovered_payload = json.loads(
        (full_daily / f"research-default-{EXPECTED}.json").read_text(encoding="utf-8")
    )
    assert recovered_payload["status"] == "COMPUTED"
    assert recovered_payload["alert"]["recovered"] is True
    state = json.loads(
        (full_daily / "freshness-alert-state.json").read_text(encoding="utf-8")
    )
    assert state["active"] == {}


def test_after_close_missing_inputs_rejects_unhashable_raw_inputs(
    tmp_path: Path,
) -> None:
    module = _load_helper()
    root = tmp_path / "root"
    root.mkdir(mode=0o700, parents=True)
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    payload = module.evaluate_after_close(
        storage_root=root,
        log_dir=daily,
        session=__import__("datetime").date(2026, 12, 1),
        output_path=daily / "research-default-2026-12-01.json",
        report_path=None,
        log_path=daily / "scan-2026-12-01.err",
        state_path=daily / "freshness-alert-state.json",
        shadow_output=None,
        shadow_ledger=None,
        canonical_ranking=None,
        evidence_output=daily / "research-default-evidence-2026-12-01.json",
        shadow_exit=0,
        shadow_not_run=False,
        missing_inputs=[
            "adjusted_daily",
            {"unhashable": "PRIVATE"},
            ["canonical_ranked_watchlist"],
            "PRIVATE_SECRET",
            "adjusted_daily",
        ],
    )
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["missing_inputs"] == ["adjusted_daily"]
    assert payload["alert"]["missing_inputs"] == ["adjusted_daily"]
    text = (daily / "research-default-2026-12-01.json").read_text(encoding="utf-8")
    assert "PRIVATE" not in text


def test_morning_missing_input_identity_dedupes_and_recovery(tmp_path: Path) -> None:
    root, daily, premarket = _base_root(tmp_path)
    brief = _write_valid_brief(premarket)
    _write_failed_expected_artifact(daily, ["canonical_ranked_watchlist"])

    first = _run_morning(root, premarket, brief=brief)
    assert first.returncode == 0, first.stderr
    out = premarket / f"research-default-{SESSION}.json"
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["reason"] == "missing_inputs"
    assert payload["missing_inputs"] == ["canonical_ranked_watchlist"]
    assert payload["alert"]["alert_emitted"] is True
    assert payload["alert"]["key"].endswith(
        "|missing_inputs=canonical_ranked_watchlist"
    )
    assert payload["alert"]["missing_inputs"] == ["canonical_ranked_watchlist"]
    alerts = (premarket / "freshness-alerts.log").read_text(encoding="utf-8")
    assert alerts.count("FRESHNESS_ALERT") == 1
    assert "missing_inputs=canonical_ranked_watchlist" in alerts

    # Changed missing-input set produces a new alert.
    _write_failed_expected_artifact(daily, ["adjusted_daily"])
    second = _run_morning(root, premarket, brief=brief)
    assert second.returncode == 0, second.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["missing_inputs"] == ["adjusted_daily"]
    assert payload["alert"]["alert_emitted"] is True
    assert payload["alert"]["key"].endswith("|missing_inputs=adjusted_daily")
    alerts = (premarket / "freshness-alerts.log").read_text(encoding="utf-8")
    assert alerts.count("FRESHNESS_ALERT") == 2

    # Same set, different order stays deduped.
    _write_failed_expected_artifact(
        daily, ["canonical_ranked_watchlist", "adjusted_daily"]
    )
    ordered = _run_morning(root, premarket, brief=brief)
    assert ordered.returncode == 0, ordered.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["missing_inputs"] == [
        "adjusted_daily",
        "canonical_ranked_watchlist",
    ]
    assert payload["alert"]["alert_emitted"] is True
    assert payload["alert"]["key"].endswith(
        "|missing_inputs=adjusted_daily,canonical_ranked_watchlist"
    )
    _write_failed_expected_artifact(
        daily, ["adjusted_daily", "canonical_ranked_watchlist"]
    )
    deduped = _run_morning(root, premarket, brief=brief)
    assert deduped.returncode == 0, deduped.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["alert"]["alert_emitted"] is False
    assert payload["alert"]["deduped"] is True
    state = json.loads(
        (premarket / "freshness-alert-state.json").read_text(encoding="utf-8")
    )
    assert state["active"]["morning"]["missing_inputs"] == [
        "adjusted_daily",
        "canonical_ranked_watchlist",
    ]
    assert state["active"]["morning"]["seen_count"] == 2

    # Raw unallowlisted values in evidence are not echoed into alert identity,
    # and the allowlisted set still dedupes against the previous alert.
    _write_failed_expected_artifact(
        daily,
        [
            "PRIVATE_SECRET",
            {"bad": []},
            "adjusted_daily",
            ["nested"],
            "canonical_ranked_watchlist",
        ],
    )
    raw = _run_morning(root, premarket, brief=brief)
    assert raw.returncode == 0, raw.stderr
    raw_text = out.read_text(encoding="utf-8")
    assert "PRIVATE_SECRET" not in raw_text
    raw_payload = json.loads(raw_text)
    assert raw_payload["missing_inputs"] == [
        "adjusted_daily",
        "canonical_ranked_watchlist",
    ]
    assert raw_payload["alert"]["deduped"] is True
    assert raw_payload["alert"]["key"].endswith(
        "|missing_inputs=adjusted_daily,canonical_ranked_watchlist"
    )
    alerts_text = (premarket / "freshness-alerts.log").read_text(encoding="utf-8")
    assert "PRIVATE_SECRET" not in alerts_text
    state_text = (premarket / "freshness-alert-state.json").read_text(encoding="utf-8")
    assert "PRIVATE_SECRET" not in state_text

    # Valid current evidence clears the alert once.
    (daily / f"research-default-{EXPECTED}.json").write_text(
        json.dumps(_computed(EXPECTED)), encoding="utf-8"
    )
    recovered = _run_morning(root, premarket, brief=brief)
    assert recovered.returncode == 0, recovered.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] == "COMPUTED"
    assert payload["current_eligibility"] is True
    assert payload["alert"]["recovered"] is True
    state = json.loads(
        (premarket / "freshness-alert-state.json").read_text(encoding="utf-8")
    )
    assert state["active"] == {}
    alerts = (premarket / "freshness-alerts.log").read_text(encoding="utf-8")
    assert alerts.count("FRESHNESS_RECOVERED") == 1


@pytest.mark.parametrize(
    "bad_symbols",
    [
        [{}],
        [[]],
        [{"symbol": "AAA"}],
        [["AAA"]],
        [123],
        [True],
        [None],
    ],
)
def test_morning_non_string_symbols_record_failure_artifact_and_alert(
    tmp_path: Path, bad_symbols: list[object]
) -> None:
    root, daily, premarket = _base_root(tmp_path)
    brief = _write_valid_brief(premarket)
    payload = _computed(EXPECTED)
    payload["profiles"][PRIMARY]["symbols"] = bad_symbols
    (daily / f"research-default-{EXPECTED}.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    out = premarket / f"research-default-{SESSION}.json"
    # Simulate a retry that already removed/overwrote any previous output.
    out.write_text('{"stale": true}\n', encoding="utf-8")

    result = _run_morning(root, premarket, brief=brief)

    assert result.returncode == 0, result.stderr
    assert out.exists()
    artifact = json.loads(out.read_text(encoding="utf-8"))
    assert artifact.get("stale") is not True
    assert artifact["status"] == "MISMATCHED"
    assert artifact["freshness_state"] == "MISMATCHED"
    assert artifact["reason"] == "source_profile_invalid"
    assert artifact["current_eligibility"] is False
    assert artifact["profiles"] is None
    assert artifact["profile_statuses"][PRIMARY]["status"] == "INVALID"
    assert artifact["profile_statuses"][PRIMARY]["current_eligibility"] is False
    assert all(
        status["current_eligibility"] is False
        for status in artifact["profile_statuses"].values()
    )
    assert artifact["alert"]["alert_emitted"] is True
    assert f"|{PRIMARY},{COMPARISON}" in artifact["alert"]["key"]
    alerts = (premarket / "freshness-alerts.log").read_text(encoding="utf-8")
    assert alerts.count("FRESHNESS_ALERT") == 1
    assert f"profiles={PRIMARY},{COMPARISON}" in alerts


@pytest.mark.parametrize("bad_symbols", [[{}], [[]]])
def test_wrapper_morning_retry_with_malformed_profile_writes_alert(
    tmp_path: Path, bad_symbols: list[object]
) -> None:
    repo = _premarket_repo(tmp_path)
    root, daily, _premarket = _base_root(tmp_path)
    brief_payload = json.dumps(
        {
            "schema": "premarket-brief@v1",
            "status": "GENERATED",
            "for_session": SESSION,
            "as_of_session": EXPECTED,
            "latest_completed_session": EXPECTED,
        }
    )
    valid_artifact = _computed(EXPECTED)
    (daily / f"research-default-{EXPECTED}.json").write_text(
        json.dumps(valid_artifact), encoding="utf-8"
    )
    first = _run_premarket(repo, root, SESSION, STUB_BRIEF_JSON=brief_payload)
    assert first.returncode == 0, first.stderr
    out = daily / "premarket" / f"research-default-{SESSION}.json"
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "COMPUTED"

    malformed = _computed(EXPECTED)
    malformed["profiles"][PRIMARY]["symbols"] = bad_symbols
    (daily / f"research-default-{EXPECTED}.json").write_text(
        json.dumps(malformed), encoding="utf-8"
    )
    retry = _run_premarket(repo, root, SESSION, STUB_BRIEF_JSON=brief_payload)

    assert retry.returncode == 0, retry.stderr
    artifact = json.loads(out.read_text(encoding="utf-8"))
    assert artifact["status"] == "MISMATCHED"
    assert artifact["reason"] == "source_profile_invalid"
    assert artifact["profile_statuses"][PRIMARY]["status"] == "INVALID"
    assert artifact["alert"]["alert_emitted"] is True
    alerts = (daily / "premarket" / "freshness-alerts.log").read_text(encoding="utf-8")
    assert alerts.count("FRESHNESS_ALERT") == 1


def test_duplicate_symbols_still_rejected_and_valid_control_current(
    tmp_path: Path,
) -> None:
    dup_root, dup_daily, dup_premarket = _base_root(tmp_path / "dup")
    dup_brief = _write_valid_brief(dup_premarket)
    duplicated = _computed(EXPECTED)
    duplicated["profiles"][PRIMARY]["symbols"] = ["AAA", "AAA"]
    (dup_daily / f"research-default-{EXPECTED}.json").write_text(
        json.dumps(duplicated), encoding="utf-8"
    )
    dup_result = _run_morning(dup_root, dup_premarket, brief=dup_brief)
    assert dup_result.returncode == 0, dup_result.stderr
    dup_payload = json.loads(
        (dup_premarket / f"research-default-{SESSION}.json").read_text(encoding="utf-8")
    )
    assert dup_payload["status"] == "MISMATCHED"
    assert dup_payload["reason"] == "source_profile_invalid"
    assert dup_payload["profile_statuses"][PRIMARY]["status"] == "INVALID"
    assert dup_payload["alert"]["alert_emitted"] is True

    valid_root, valid_daily, valid_premarket = _base_root(tmp_path / "valid")
    valid_brief = _write_valid_brief(valid_premarket)
    (valid_daily / f"research-default-{EXPECTED}.json").write_text(
        json.dumps(_computed(EXPECTED)), encoding="utf-8"
    )
    valid_result = _run_morning(valid_root, valid_premarket, brief=valid_brief)
    assert valid_result.returncode == 0, valid_result.stderr
    valid_payload = json.loads(
        (valid_premarket / f"research-default-{SESSION}.json").read_text(
            encoding="utf-8"
        )
    )
    assert valid_payload["status"] == "COMPUTED"
    assert valid_payload["current_eligibility"] is True
    assert set(valid_payload["profiles"]) == {PRIMARY, COMPARISON}
    assert valid_payload["profiles"][PRIMARY]["symbols"] == ["AAA", "BBB"]
    assert valid_payload["profiles"][COMPARISON]["symbols"] == ["AAA", "CCC"]
    assert valid_payload["alert"]["alert_emitted"] is False
    assert not (valid_premarket / "freshness-alerts.log").exists()
