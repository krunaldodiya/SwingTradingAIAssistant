from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "research" / "rotation_challenger"))

import reference_parity_runner as runner  # noqa: E402


def test_runner_reports_missing_private_data_and_polars_environment(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "absent-data-root"
    payload = runner.run_reference_parity(missing)
    assert payload["status"] == "INPUT_UNAVAILABLE"
    assert "PRIVATE_DATA_ROOT_ABSENT" in payload["reasons"]
    environment = payload["environment"]
    assert environment["polars_available"] in {True, False}
    assert environment["data_root_present"] is False
    assert environment["adjusted_daily_present"] is False
    assert payload["parity"] == {}
    json.dumps(payload, sort_keys=True, allow_nan=False)

    empty_root = tmp_path / "empty-root"
    empty_root.mkdir()
    empty = runner.run_reference_parity(empty_root)
    assert empty["status"] == "INPUT_UNAVAILABLE"
    assert "PRIVATE_ADJUSTED_OHLCV_ABSENT" in empty["reasons"]

    none_payload = runner.run_reference_parity(None)
    assert none_payload["status"] == "INPUT_UNAVAILABLE"
    assert "PRIVATE_DATA_ROOT_NOT_PROVIDED" in none_payload["reasons"]


def test_runner_cli_missing_inputs_prints_json_and_returns_two(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing-root"
    output = tmp_path / "summary.json"
    code = runner.main(["--data-root", str(missing), "--output", str(output)])
    assert code == 2
    printed = json.loads(capsys.readouterr().out)
    assert printed["status"] == "INPUT_UNAVAILABLE"
    assert json.loads(output.read_text(encoding="utf-8")) == printed
    assert str(missing) not in output.read_text(encoding="utf-8")


def test_profile_and_cost_normalization_and_expected_controls_override(
    tmp_path: Path,
) -> None:
    assert runner.normalize_profile("GATE_RANK_NOVOL_PLUS_RETAIN") == (
        runner.PROFILE_NOVOL
    )
    assert runner.normalize_profile("BASELINE_R4") == runner.PROFILE_BASELINE
    with pytest.raises(ValueError, match="unsupported reference profile"):
        runner.normalize_profile("UNKNOWN")
    assert runner.normalize_costs([50, 25, 50]) == (25, 50)
    with pytest.raises(ValueError, match="unsupported cost profile"):
        runner.normalize_costs([10])
    with pytest.raises(ValueError, match="at least one cost"):
        runner.normalize_costs([])

    defaults = runner.load_expected_controls(None)
    assert defaults[runner.PROFILE_BASELINE]["25"]["nav_sha256"].startswith("cc12a6a1")
    assert (
        defaults[runner.PROFILE_BASELINE]["25"]["fills_sha256"]
        == "95ca2c9262e65ec379fc71cef0fb4a7dd7e83003d471a7b78d078e05c30a59de"
    )
    assert (
        defaults[runner.PROFILE_NOVOL]["25"]["nav_sha256"]
        == "1f23f68574c31c74bf017b873342175f70c8241fa6cc182b25d68b93ef67f7b4"
    )
    assert (
        defaults[runner.PROFILE_NOVOL]["25"]["fills_sha256"]
        == "9e63e2e70f5b96a33f325ae05f4901a8814dd3068b7e8b15fef5952d649a88a4"
    )
    assert (
        defaults[runner.PROFILE_NOVOL]["50"]["nav_sha256"]
        == "843d8751b389526036ab868bd0ee8264215e431d5f652bb696e036f7a0283434"
    )
    assert (
        defaults[runner.PROFILE_NOVOL]["50"]["fills_sha256"]
        == "1475a5a763917efe12b2ed1aaa67f16172d9c7daecbe9a350368cf4b0ef6c71b"
    )

    override = tmp_path / "expected.json"
    override.write_text(
        json.dumps(
            {
                "GATE_RANK_NOVOL_PLUS_RETAIN": {
                    "25": {
                        "nav_sha256": "a" * 64,
                        "decisions_sha256_prefix": "1234abcd",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    loaded = runner.load_expected_controls(override)
    assert loaded[runner.PROFILE_NOVOL]["25"]["nav_sha256"] == "a" * 64
    assert (
        loaded[runner.PROFILE_NOVOL]["25"]["fills_sha256"]
        == "9e63e2e70f5b96a33f325ae05f4901a8814dd3068b7e8b15fef5952d649a88a4"
    )
    assert loaded[runner.PROFILE_NOVOL]["25"]["decisions_sha256_prefix"] == "1234abcd"

    bad = tmp_path / "bad-expected.json"
    bad.write_text(json.dumps({"BASELINE_R4": {"10": {}}}), encoding="utf-8")
    with pytest.raises(ValueError, match="unsupported expected cost"):
        runner.load_expected_controls(bad)
    bad.write_text(
        json.dumps({"BASELINE_R4": {"25": {"unexpected": "x"}}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unsupported expected hash field"):
        runner.load_expected_controls(bad)


def test_expected_field_verdict_supports_exact_prefix_and_unchecked() -> None:
    digest = "f" * 64
    assert (
        runner._expected_field_verdict(digest, {"nav_sha256": digest}, "nav_sha256")
        is True
    )
    assert (
        runner._expected_field_verdict(digest, {"nav_sha256": "0" * 64}, "nav_sha256")
        is False
    )
    assert (
        runner._expected_field_verdict(
            digest, {"nav_sha256_prefix": "ffff"}, "nav_sha256"
        )
        is True
    )
    assert (
        runner._expected_field_verdict(
            digest, {"nav_sha256_prefix": "0000"}, "nav_sha256"
        )
        is False
    )
    assert runner._expected_field_verdict(digest, {}, "nav_sha256") is None


def test_decision_digest_is_canonical_across_equivalent_mappings() -> None:
    rows = [
        {
            "day": date(2026, 12, 24),
            "book": {"B": 2, "A": 1},
            "input_weights": {"A": 0.1},
            "target_weights": {"B": 0.2, "A": 0.1},
            "target_exposure": 0.3,
        }
    ]
    reversed_keys = [
        {
            "day": date(2026, 12, 24),
            "book": {"A": 1, "B": 2},
            "input_weights": {"A": 0.1},
            "target_weights": {"A": 0.1, "B": 0.2},
            "target_exposure": 0.3,
        }
    ]
    changed = [{**rows[0], "target_weights": {"A": 0.1, "B": 0.3}}]
    first = runner.decision_digest(rows)
    assert first == runner.decision_digest(reversed_keys)
    assert first != runner.decision_digest(changed)
    assert len(first) == 64
    json.dumps(rows, default=str, sort_keys=True)


def test_summarize_replay_emits_hashes_and_verifies_expectations() -> None:
    context = SimpleNamespace(
        context_sha256="c" * 64,
        data_sha256="d" * 64,
    )
    replay = SimpleNamespace(
        days=[date(2026, 12, 23), date(2026, 12, 24)],
        curve=[1_000_000.0, 1_001_000.0, 1_002_000.0],
        fills=[(date(2026, 12, 24), "OPEN", "AAA", "BUY", 10, 100.0, 5.0, 0)],
        review_targets=[
            {
                "day": date(2026, 12, 24),
                "book": {},
                "input_weights": {},
                "target_weights": {"AAA": 0.1},
                "target_exposure": 0.1,
            }
        ],
    )
    recorded = runner.summarize_replay(
        context,
        replay,
        profile=runner.PROFILE_BASELINE,
        cost_bps=25,
        expected=None,
    )
    assert recorded["parity_status"] == "HASHES_RECORDED"
    assert recorded["fill_count"] == 1
    assert recorded["decision_count"] == 1
    assert set(recorded["unchecked_fields"]) == {
        "nav_sha256",
        "fills_sha256",
        "decisions_sha256",
    }
    hashes = recorded["hashes"]
    verified = runner.summarize_replay(
        context,
        replay,
        profile=runner.PROFILE_BASELINE,
        cost_bps=25,
        expected=hashes,
    )
    assert verified["parity_status"] == "PARITY_VERIFIED"
    assert verified["mismatched_fields"] == []
    mismatch = runner.summarize_replay(
        context,
        replay,
        profile=runner.PROFILE_BASELINE,
        cost_bps=25,
        expected={**hashes, "nav_sha256": "0" * 64},
    )
    assert mismatch["parity_status"] == "PARITY_MISMATCH"
    assert mismatch["mismatched_fields"] == ["nav_sha256"]


def test_novol25_rankings_causal_and_leave_rest_unchanged() -> None:
    sessions = [date(2025, 1, 1) + timedelta(days=index) for index in range(101)]
    symbols = [f"SYM{index:02d}" for index in range(20)]
    rest_symbol = "REST"
    features: dict[str, Any] = {}
    for symbol_index, symbol in enumerate(symbols):
        bars = []
        date_to_idx: dict[date, int] = {}
        for index, session in enumerate(sessions):
            close = (
                100.0
                + symbol_index * 2.0
                + index * 0.2
                + (0.05 if symbol_index % 2 else 0.0)
            )
            bar = SimpleNamespace(
                session=session,
                open=close,
                high=close * 1.01,
                low=close * 0.99,
                close=close,
                volume=1000.0,
            )
            bars.append(bar)
            date_to_idx[session] = len(bars) - 1
        features[symbol] = SimpleNamespace(bars=tuple(bars), date_to_idx=date_to_idx)
    rankings = {index: [*symbols, rest_symbol] for index in range(len(sessions))}
    context = SimpleNamespace(
        days=sessions,
        features=(features,),
        rankings=rankings,
        corrected_ctx=None,
    )
    reranked = runner._novol25_rankings(context)
    assert len(reranked) == len(sessions)
    assert reranked[0] == rankings[0]
    last_index = len(sessions) - 1
    assert sorted(reranked[last_index]) == sorted(rankings[last_index])
    assert len(reranked[last_index]) == 21
    assert reranked[last_index][20] == rest_symbol
    # Earlier rows are independent of future bars.
    assert (
        reranked[99]
        == runner._novol25_rankings(
            SimpleNamespace(
                days=sessions[:100],
                features=(features,),
                rankings=rankings,
                corrected_ctx=None,
            )
        )[99]
    )


def test_runner_has_no_hardcoded_private_paths() -> None:
    source = Path(runner.__file__).read_text(encoding="utf-8")
    assert str(Path.home()) not in source
    assert "/" + "home" + "/" not in source
    assert "SwingTrading" + "AIAssistant" + "Data" not in source


def test_novol25_scoring_starts_at_observation_100_and_uses_full_risk_universe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 100-session bars are enough for end_pos=99 but scoring starts at index 100
    # (101st observation) per the frozen historical NOVOL25 contract.
    sessions = [date(2025, 1, 1) + timedelta(days=index) for index in range(101)]
    bars = []
    date_to_idx: dict[date, int] = {}
    for index, session in enumerate(sessions):
        close = 100.0 + index * 0.25
        bars.append(
            SimpleNamespace(
                session=session,
                open=close,
                high=close * 1.01,
                low=close * 0.99,
                close=close,
                volume=1000.0,
            )
        )
        date_to_idx[session] = index
    series_map = {"SYM": SimpleNamespace(bars=tuple(bars), date_to_idx=date_to_idx)}
    assert runner._novol25_compute_features(series_map, sessions, 99, "SYM", {}) is None
    feature = runner._novol25_compute_features(series_map, sessions, 100, "SYM", {})
    assert feature is not None
    assert set(feature) == {"weekly", "candle", "extension", "risk_neg_vol"}

    base_list = [f"T{index:02d}" for index in range(20)] + ["X0", "X1"]
    controlled = {
        symbol: {"weekly": 0.0, "candle": 0.0, "extension": 0.0, "risk_neg_vol": -0.03}
        for symbol in base_list
    }
    controlled["T00"] = {
        "weekly": 1.0,
        "candle": 1.0,
        "extension": 0.0,
        "risk_neg_vol": -0.02,
    }
    controlled["T01"] = {
        "weekly": 0.5,
        "candle": 0.5,
        "extension": 1.0,
        "risk_neg_vol": -0.04,
    }
    controlled["T04"] = {
        "weekly": 0.0,
        "candle": 0.5,
        "extension": 0.0,
        "risk_neg_vol": -0.04,
    }
    controlled["X0"] = {
        "weekly": 0.0,
        "candle": 0.0,
        "extension": 0.0,
        "risk_neg_vol": 0.0,
    }
    controlled["X1"] = {
        "weekly": 0.0,
        "candle": 0.0,
        "extension": 0.0,
        "risk_neg_vol": -0.05,
    }

    def _fake_features(
        _series_map: Any,
        _days: Any,
        _idx: int,
        symbol: str,
        _uncertain: Any,
    ) -> dict[str, float] | None:
        return dict(controlled[symbol])

    monkeypatch.setattr(runner, "_novol25_compute_features", _fake_features)
    context = SimpleNamespace(
        days=[date(2025, 1, 1)],
        features=({},),
        rankings={0: list(base_list)},
        corrected_ctx=None,
    )
    result = runner._novol25_rankings(context)[0]
    # Tail symbols X0/X1 affect the full-base-list risk percentile, promoting
    # T04 above T02/T03; a top20-only denominator would leave original order.
    assert result == [
        "T00",
        "T01",
        "T04",
        *[f"T{index:02d}" for index in range(2, 20) if index != 4],
        "X0",
        "X1",
    ]
    top20_only = [
        "T00",
        "T01",
        *[f"T{index:02d}" for index in range(2, 20)],
        "X0",
        "X1",
    ]
    assert result != top20_only
