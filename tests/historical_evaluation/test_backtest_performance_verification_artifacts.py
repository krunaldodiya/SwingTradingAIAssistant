from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research" / "rotation_challenger"
ARTIFACT = RESEARCH / "backtest_performance_verification_v1.json"


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _load() -> dict[str, Any]:
    assert ARTIFACT.is_file(), "backtest performance verification artifact missing"
    raw = json.loads(ARTIFACT.read_text())
    assert isinstance(raw, dict)
    return raw


def test_verification_artifact_is_deterministic_sanitized_and_reconciles() -> None:
    payload = _load()
    assert payload["schema"] == "backtest-performance-verification@v1"
    assert payload["contract_schema"] == "backtest-performance@v1"
    assert payload["read_only_data_root"] is True
    assert payload["no_network_or_provider_acquisition"] is True
    assert payload["no_artifact_rewrite"] is True
    assert payload["verification_date"] == "2026-12-26"
    without_digest = {
        key: value for key, value in payload.items() if key != "payload_sha256"
    }
    assert (
        payload["payload_sha256"]
        == hashlib.sha256(_canonical(without_digest).encode()).hexdigest()
    )
    raw_text = ARTIFACT.read_text()
    assert "/home/" not in raw_text
    assert "krunaldodiya" not in raw_text
    assert "SwingTradingAIAssistantData" not in raw_text
    assert ARTIFACT.stat().st_mode & 0o777 == 0o644

    rotation_artifact = RESEARCH / "selective_rotation_allocations_v1.json"
    rotation = json.loads(rotation_artifact.read_text())
    panel = rotation["panels"]["corrected_nifty500"]
    assert payload["window"] == {
        "start": "2015-01-01",
        "end": "2026-12-14",
        "sessions": 2961,
    }
    assert payload["context_sha256"] == panel["context_sha256"]
    assert payload["data_content_sha256"] == panel["data_content_sha256"]
    retained = payload["retained_evidence"]
    assert retained["file"] == "selective_rotation_allocations_v1.json"
    assert (
        retained["sha256"] == hashlib.sha256(rotation_artifact.read_bytes()).hexdigest()
    )
    assert payload["benchmark_required"] is True
    assert set(payload["costs"]) == {"25", "50"}
    for cost in ("25", "50"):
        block = payload["costs"][cost]
        legacy = panel["results"][cost]["Rotation-4"]
        assert block["legacy_metrics_match"] is True
        assert block["nav_and_fills_hashes_match"] is True
        assert block["canonical_reconciles_legacy"] is True
        assert block["nav_sha256"] == legacy["nav_sha256"]
        assert block["fills_sha256"] == legacy["fills_sha256"]
        assert block["sessions"] == 2961
        assert block["ending_equity_inr"] == pytest.approx(legacy["ending_equity_inr"])
        summary = block["canonical"]
        assert summary["status"] == "COMPLETE"
        assert summary["scope"] == "ACCOUNT"
        assert summary["cagr_pct"] == pytest.approx(legacy["net_cagr_pct"])
        assert summary["max_drawdown_pct"] == pytest.approx(-legacy["max_drawdown_pct"])
        assert summary["win_rate_pct"] == pytest.approx(legacy["win_rate_pct"])
        assert summary["risk_free"] == {
            "rf_annual_pct": 0.0,
            "rf_basis": "ZERO_RATE",
            "basis": "scalar_annual_rate_converted_to_daily",
        }
        assert summary["benchmark_status"] == "AVAILABLE"
        assert summary["benchmark_basis"] == "TOTAL_RETURN"
        assert summary["benchmark_portfolio_basis"] == (
            "PRICE_RETURN_EXCLUDING_CASH_DIVIDENDS"
        )
        assert summary["benchmark_evidence_file"] == (
            "research/rotation_challenger/official_nifty500_tri.json"
        )
        assert summary["benchmark_coverage"] == {
            "allowed_extra": [],
            "end": "2026-12-14",
            "exact_sessions": True,
            "sessions": 2961,
            "start": "2015-01-01",
        }
        assert summary["paired_return_count"] == 2960
        assert summary["beta"] is not None
        assert summary["alpha_annualized_pct"] is not None
        assert summary["total_net_r"] is None
        assert "total_net_r" in summary["unavailable_paths"]
        assert "series" not in summary["unavailable_paths"]
        assert "benchmark_relative" not in " ".join(summary["unavailable_paths"])


PROFILE_ARTIFACT = RESEARCH / "backtest_performance_profile_verification_v1.json"


def test_historical_profile_verification_artifact_reconciles_symmetric_baseline() -> (
    None
):
    assert PROFILE_ARTIFACT.is_file(), "profile verification artifact missing"
    payload = json.loads(PROFILE_ARTIFACT.read_text())
    assert payload["schema"] == "backtest-performance-profile-verification@v1"
    assert payload["contract_schema"] == "backtest-performance@v1"
    assert payload["read_only_data_root"] is True
    assert payload["no_network_or_provider_acquisition"] is True
    assert payload["no_artifact_rewrite"] is True
    assert payload["verification_date"] == "2026-12-26"
    without_digest = {
        key: value for key, value in payload.items() if key != "payload_sha256"
    }
    assert (
        payload["payload_sha256"]
        == hashlib.sha256(_canonical(without_digest).encode()).hexdigest()
    )
    raw_text = PROFILE_ARTIFACT.read_text()
    assert "/home/" not in raw_text
    assert "krunaldodiya" not in raw_text
    assert "SwingTradingAIAssistantData" not in raw_text
    assert PROFILE_ARTIFACT.stat().st_mode & 0o777 == 0o644

    rotation = json.loads(
        (RESEARCH / "selective_rotation_allocations_v1.json").read_text()
    )
    legacy = rotation["panels"]["symmetric_nifty500"]["results"]["25"]["Rotation-4"]
    block = payload["profile_report"]
    assert block["profile"] == "selective-sizing"
    assert block["engine"] == "rotation_challenger"
    assert block["engine_profile"] == "selective-sizing-rotating"
    assert block["status"] == "HISTORICAL_COMPLETE"
    assert block["synthetic"] is False
    assert block["research_only"] is True
    assert block["scheduled_paper_changed"] is False
    assert block["broker_actions"] == []
    assert block["panel"] == "symmetric_reconstructed_nifty500"
    assert block["sessions"] == 2961
    assert block["nav_sha256"] == legacy["nav_sha256"]
    assert block["fills_sha256"] == legacy["fills_sha256"]
    assert block["legacy_metrics_match"] is True
    assert block["canonical_reconciles_legacy"] is True
    summary = block["canonical"]
    assert summary["status"] == "COMPLETE"
    assert summary["scope"] == "ACCOUNT"
    assert summary["cagr_pct"] == pytest.approx(legacy["net_cagr_pct"])
    assert summary["max_drawdown_pct"] == pytest.approx(-legacy["max_drawdown_pct"])
    assert summary["win_rate_pct"] == pytest.approx(legacy["win_rate_pct"])
    assert summary["benchmark_status"] == "AVAILABLE"
    assert summary["benchmark_basis"] == "TOTAL_RETURN"
    assert summary["benchmark_portfolio_basis"] == (
        "PRICE_RETURN_EXCLUDING_CASH_DIVIDENDS"
    )
    assert summary["benchmark_coverage"]["exact_sessions"] is True
    assert summary["benchmark_coverage"]["sessions"] == 2961
    assert summary["paired_return_count"] == 2960
    assert summary["alpha_annualized_pct"] is not None
    assert summary["beta"] is not None
    assert summary["risk_free"] == {
        "rf_annual_pct": 0.0,
        "rf_basis": "ZERO_RATE",
        "basis": "scalar_annual_rate_converted_to_daily",
    }
