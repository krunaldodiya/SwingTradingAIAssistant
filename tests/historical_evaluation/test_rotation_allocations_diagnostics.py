from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from swing_trading_ai_assistant.historical_evaluation import (
    research_profiles as profiles,
)

profiles._ensure_repo_imports()

import precommitted  # noqa: E402
import rotation_allocations as allocation  # noqa: E402
import rotation_allocations_diagnostics as diagnostics  # noqa: E402
import rotation_allocations_diagnostics_report as report  # noqa: E402
import run_rotation_allocation_diagnostics as diag_cli  # noqa: E402
import study  # noqa: E402


def _valid_isins_for_issuer(issuer_code: str, count: int) -> list[str]:
    assert len(issuer_code) == 4
    output: list[str] = []
    for security in range(count):
        found = None
        for serial in range(100):
            for check in "0123456789":
                code = f"INE{issuer_code}{security:02d}{serial:02d}{check}"
                if len(code) == 12 and allocation.pooled._isin_checksum_valid(code):
                    found = code
                    break
            if found:
                break
        assert found is not None
        output.append(found)
    return output


def _fixture(days_count: int = 44, names_count: int = 10):
    dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(days_count)]
    names = [f"S{i:02d}" for i in range(names_count)]
    series = {}
    for idx, symbol in enumerate(names):
        price = 100.0 + idx * 2
        bars = [
            study.w.DailyBar(
                day,
                price + i * 0.15,
                price + 1.0 + i * 0.15,
                price - 1.0 + i * 0.15,
                price + i * 0.15,
                5_000_000,
            )
            for i, day in enumerate(dates)
        ]
        series[symbol] = study.w.prepare_symbol_series(bars)
    cross = study.w.compute_daily_cross_section(series)
    sectors = {symbol: f"Industry {idx // 3}" for idx, symbol in enumerate(names)}
    panel = (
        series,
        cross,
        sectors,
        SimpleNamespace(snapshot_for=lambda _day: None),
        dates,
    )
    weights = dict.fromkeys(names, 0.1)
    orders = {
        i: {
            key: dict(weights)
            for key in (
                "breadth",
                "fast",
                "fast_guard",
                "breadth_buffer",
                "breadth_narrow75",
                "defensive",
                "defensive_recovery",
            )
        }
        for i in range(len(dates))
    }
    rankings = {i: list(names) for i in range(len(dates))}
    indexes = {d: i for i, d in enumerate(dates)}
    regimes = dict.fromkeys(dates, ("sideways", 0, 0, 0.0))
    codes = _valid_isins_for_issuer("0001", names_count)
    symbols = {
        name: (code, f"Company {name}", "EQ")
        for name, code in zip(names, codes, strict=True)
    }
    prior = precommitted.prior_traded_value(panel[0], panel[1][0])
    context = allocation.RotationContext(
        panel_kind="symmetric",
        universe="NIFTY_500",
        panel=panel,
        features=panel,
        orders=orders,
        rankings=rankings,
        regimes=regimes,
        indices=indexes,
        days=list(dates),
        sectors=sectors,
        actions={},
        locks={},
        blocked={},
        announced={},
        transfers={},
        bonus={},
        marks=None,
        verified=None,
        security_ids={name: value[0] for name, value in symbols.items()},
        prior_reference=prior,
        cross=panel[1],
        symmetric_data={"symbols": symbols},
        context_sha256="fixture-diagnostics",
        data_sha256="cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
    )
    return context, names


def test_issuer_map_groups_validated_symbols_by_issuer_code() -> None:
    context, names = _fixture(names_count=6)
    codes = diagnostics.issuer_map(context)
    assert set(codes) == set(names)
    assert set(codes.values()) == {"0001"}
    bad = allocation.RotationContext(
        **{
            **context.__dict__,
            "security_ids": {**context.security_ids, names[0]: "BAD"},
        }
    )
    mapping = diagnostics.issuer_map(bad)
    assert names[0] not in mapping and len(mapping) == len(names) - 1
    with pytest.raises(ValueError, match="held symbols lack validated issuer identity"):
        diagnostics._validate_held_issuers(
            {("0", names[0]): {"qty": 1.0, "symbol": names[0], "sleeve": "0"}},
            mapping,
        )


def test_classify_stale_reasons_distinguish_partial_lock_missing_and_liquidity() -> (
    None
):
    context, names = _fixture(names_count=10)
    days = context.days
    symbol = names[0]
    reviews = {"0": [(0, {symbol}), (4, set()), (8, set())]}
    # Drop review at index 4; sell expected at index 5.
    fills_by_key = {
        ("0", symbol): [(6, (None, None, symbol, "SELL", 1, 100.0, 0.0, "0"))]
    }
    reason, _ = diagnostics._classify_stale(
        context=context,
        replay=SimpleNamespace(days=days),
        days=days,
        day_index=9,
        sleeve="0",
        symbol=symbol,
        reviews=reviews,
        fills_by_key=fills_by_key,
        actions_by_day={},
        locks={},
        bonus={},
        transfers={},
    )
    assert reason == "partial_exit_residual"
    locked = {days[5]: {symbol}}
    reason, detail = diagnostics._classify_stale(
        context=context,
        replay=SimpleNamespace(days=days),
        days=days,
        day_index=9,
        sleeve="0",
        symbol=symbol,
        reviews=reviews,
        fills_by_key={},
        actions_by_day={},
        locks=locked,
        bonus={},
        transfers={},
    )
    assert reason == "locked_symbol_blocked_sell"
    assert detail["locked_session_count"] == 1

    # Liquidity capacity zero by replacing prior reference.
    def zero_ref(_symbol: str, _day: object) -> float:
        return 0.0

    weak = allocation.RotationContext(
        **{**context.__dict__, "prior_reference": zero_ref}
    )
    reason, _ = diagnostics._classify_stale(
        context=weak,
        replay=SimpleNamespace(days=days),
        days=days,
        day_index=9,
        sleeve="0",
        symbol=symbol,
        reviews=reviews,
        fills_by_key={},
        actions_by_day={},
        locks={},
        bonus={},
        transfers={},
    )
    assert reason == "liquidity_capacity_blocked"


def test_analyze_replay_reconciles_overlap_qualification_and_accumulation() -> None:
    context, names = _fixture(days_count=44, names_count=10)
    flags = dict.fromkeys(context.days, False)
    replay = allocation.run_variant(context, 4, cost_bps=25, flags=flags)
    result = diagnostics.analyze_replay(
        context, replay, allocations=4, cost_bps=25, collect_overhang_detail=True
    )
    assert result["nav_sha256"] == allocation.research.paper_digest(replay.curve)
    assert result["fills_sha256"] == allocation.research.paper_digest(
        [[str(day), *row] for day, *row in replay.fills]
    )
    ident = result["issuer_identity"]
    assert ident["validated_symbols"] == len(names)
    assert ident["distinct_issuers"] == 1
    assert ident["average_unique_issuers_held"] <= ident["average_unique_symbols_held"]
    assert (
        ident["maximum_issuer_concentration_pct"]
        >= ident["maximum_symbol_concentration_pct"] - 1e-9
    )
    assert ident["maximum_allocation_positions_held"] > 0
    rec = result["repeated_qualification_accumulation"]["reconciliation"]
    assert abs(rec["difference_inr"]) < 0.05
    assert rec["max_daily_reconciliation_error_inr"] < 0.05
    all_trips = result["repeated_qualification_accumulation"]["closed_trips_all"][
        "trips"
    ]
    combo = result["repeated_qualification_accumulation"]["closed_trips_by_combination"]
    assert all_trips == sum(row["trips"] for row in combo.values())
    overlap = result["multi_allocation_profitability"]
    assert set(overlap["closed_sleeve_trips_by_max_concurrent_allocations"]) == {
        "1",
        "2",
        "3",
        "4",
    }
    assert set(overlap["daily_symbol_contribution_by_concurrent_allocations"]) == {
        "1",
        "2",
        "3",
        "4",
    }
    total_daily = sum(
        row["net_pnl_contribution_inr"]
        for row in overlap[
            "daily_symbol_contribution_by_concurrent_allocations"
        ].values()
    )
    assert total_daily == pytest.approx(rec["total_nav_change_inr"], abs=0.05)
    overhang = result["position_overhang"]
    detail = overhang["max_day_detail"]
    assert (
        sum(detail.get("stale_reason_counts", {}).values()) == detail["stale_positions"]
    )
    assert detail["allocation_positions"] == sum(
        detail["per_sleeve_positions"].values()
    )
    assert detail["stale_positions"] <= detail["allocation_positions"]


def test_diagnostics_artifact_render_and_csv_consistency(tmp_path: Path) -> None:
    context, _names = _fixture(days_count=44, names_count=10)
    flags = dict.fromkeys(context.days, False)
    replay = allocation.run_variant(context, 4, cost_bps=25, flags=flags)
    row = diagnostics.analyze_replay(
        context, replay, allocations=4, cost_bps=25, collect_overhang_detail=True
    )
    panel = {
        "panel_id": "corrected_nifty500",
        "panel_kind": "corrected",
        "universe": "NIFTY_500",
        "sessions": len(context.days),
        "context_sha256": context.context_sha256,
        "data_content_sha256": context.data_sha256,
        "results": {"25": {"Rotation-4": row}},
    }
    evidence = {
        "schema": "selective-rotation-allocations-diagnostics@v1",
        "status": "EXPLORATORY_RECONSTRUCTED_HISTORY",
        "window": ["2015-01-01", "2026-12-14"],
        "sessions": len(context.days),
        "capital_inr": 1_000_000.0,
        "cost_levels_bps": [25, 50],
        "variants": ["Rotation-4"],
        "panels": {"corrected_nifty500": panel},
        "definitions": {},
        "metadata": {},
    }
    paths = report.write_artifacts(evidence, tmp_path / "diag.json")
    markdown = paths["markdown"].read_text()
    assert "Validated issuer identities" in markdown
    assert "Why Rotation-4 held more than 40" in markdown
    assert "Profitability by number of allocations" in markdown
    assert "Repeated qualification and accumulation" in markdown
    loaded = json.loads(paths["json"].read_text())
    assert (
        loaded["panels"]["corrected_nifty500"]["results"]["25"]["Rotation-4"][
            "nav_sha256"
        ]
        == row["nav_sha256"]
    )
    for key in (
        "issuer_identity",
        "position_overhang",
        "multi_allocation",
        "repeat_qualification",
    ):
        path = paths[key]
        assert path.is_file() and path.stat().st_size > 0
    issuer_rows = report.issuer_identity_rows(evidence)
    assert (
        issuer_rows[0]["maximum_issuer_concentration_pct"]
        >= issuer_rows[0]["maximum_symbol_concentration_pct"] - 1e-9
    )
    assert report.multi_allocation_rows(evidence)
    assert report.repeat_qualification_rows(evidence)
    assert report.position_overhang_rows(evidence)


def test_diagnostics_runner_validates_panels_and_writes_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    context, _names = _fixture(days_count=44, names_count=10)
    flags = dict.fromkeys(context.days, False)
    replay = allocation.run_variant(context, 4, cost_bps=25, flags=flags)
    row = diagnostics.analyze_replay(
        context, replay, allocations=4, cost_bps=25, collect_overhang_detail=True
    )

    def panel(panel_id: str, kind: str, universe: str) -> dict[str, object]:
        return {
            "panel_id": panel_id,
            "panel_kind": kind,
            "universe": universe,
            "sessions": len(context.days),
            "context_sha256": context.context_sha256,
            "data_content_sha256": context.data_sha256,
            "results": {"25": {"Rotation-4": row}},
        }

    corrected = tmp_path / "corrected.json"
    symmetric = tmp_path / "symmetric.json"
    corrected.write_text(
        json.dumps(
            {
                "schema": "rotation-allocations-diagnostics-partial@v1",
                "panel_id": "corrected_nifty500",
                "panel": panel("corrected_nifty500", "corrected", "NIFTY_500"),
                "source_fingerprints": dict.fromkeys(
                    diag_cli.EXPECTED_DIAGNOSTIC_SOURCE_FILES, "a" * 64
                ),
            }
        )
    )
    symmetric.write_text(
        json.dumps(
            {
                "schema": "rotation-allocations-diagnostics-partial@v1",
                "panels": {
                    "symmetric_nifty500": panel(
                        "symmetric_nifty500", "symmetric", "NIFTY_500"
                    ),
                    "symmetric_nifty200": panel(
                        "symmetric_nifty200", "symmetric", "NIFTY_200"
                    ),
                },
                "source_fingerprints": dict.fromkeys(
                    diag_cli.EXPECTED_DIAGNOSTIC_SOURCE_FILES, "a" * 64
                ),
            }
        )
    )
    stub_fingerprints = dict.fromkeys(
        diag_cli.EXPECTED_DIAGNOSTIC_SOURCE_FILES, "a" * 64
    )
    monkeypatch.setattr(diag_cli, "source_fingerprints", lambda: stub_fingerprints)
    output = tmp_path / "rd" / "rotation_allocations_diagnostics_v1.json"
    assert (
        diag_cli.render(
            argparse.Namespace(corrected=corrected, symmetric=symmetric, output=output)
        )
        == 0
    )
    payload = json.loads(output.read_text())
    assert set(payload["panels"]) == {
        "corrected_nifty500",
        "symmetric_nifty500",
        "symmetric_nifty200",
    }
    assert payload["metadata"]["source_fingerprints"]["rotation_allocations.py"]
    assert (
        payload["metadata"]["recorded_partial_source_fingerprints"]["corrected"][
            "rotation_allocations.py"
        ]
        == "a" * 64
    )
    assert payload["metadata"]["input_partials"]["corrected"]["sha256"]
    assert output.with_suffix(".md").is_file()
    bad = json.loads(symmetric.read_text())
    bad["panels"]["nifty200"] = bad["panels"].pop("symmetric_nifty200")
    symmetric.write_text(json.dumps(bad))
    with pytest.raises(ValueError, match="invalid symmetric diagnostics panels"):
        diag_cli.render(
            argparse.Namespace(corrected=corrected, symmetric=symmetric, output=output)
        )
