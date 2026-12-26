from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path

import run_rotation_allocation_diagnostics as diagnostics_cli

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research" / "rotation_challenger"

# Frozen historical artifacts predate the additive backtest-performance@v1
# reporting layer. These reporting-only adapter modules may differ from the
# recorded historical fingerprints; result-affecting modules and all legacy
# metrics/NAV/fill hashes remain verified below and in the #592 parity tests.
_ADDITIVE_REPORTING_FILES = frozenset(
    {
        "rotation_allocations.py",
        "rotation_allocations_report.py",
        "selective_universe_comparison.py",
    }
)
DIAGNOSTIC = RESEARCH / "rotation_allocations_diagnostics_v1.json"
MAIN = RESEARCH / "selective_rotation_allocations_v1.json"


def _load(path: Path):
    assert path.is_file(), f"missing evidence artifact: {path.name}"
    return json.loads(path.read_text())


def test_diagnostics_artifact_matches_main_simulation_and_issuer_contracts() -> None:  # noqa: C901
    evidence = _load(DIAGNOSTIC)
    main = _load(MAIN)
    assert evidence["schema"] == "selective-rotation-allocations-diagnostics@v1"
    assert evidence["status"] == "EXPLORATORY_RECONSTRUCTED_HISTORY"
    assert evidence["window"] == ["2015-01-01", "2026-12-14"]
    assert evidence["sessions"] == 2961
    assert evidence["cost_levels_bps"] == [25, 50]
    assert set(evidence["panels"]) == set(main["panels"])
    for panel_id, panel in evidence["panels"].items():
        main_panel = main["panels"][panel_id]
        assert panel["context_sha256"] == main_panel["context_sha256"]
        assert panel["data_content_sha256"] == main_panel["data_content_sha256"]
        assert len(panel["data_content_sha256"]) == 64
        assert panel["panel_kind"] == main_panel["panel_kind"]
        assert panel["sessions"] == 2961
        for cost in ("25", "50"):
            assert set(panel["results"][cost]) == set(main_panel["results"][cost])
            for variant, row in panel["results"][cost].items():
                main_account = main_panel["results"][cost][variant]
                assert row["nav_sha256"] == main_account["nav_sha256"]
                assert row["fills_sha256"] == main_account["fills_sha256"]
                assert math.isclose(
                    row["ending_equity_inr"],
                    main_account["ending_equity_inr"],
                    abs_tol=0.01,
                )
                ident = row["issuer_identity"]
                assert ident["validated_symbols"] > 0
                assert ident["distinct_issuers"] >= 1
                assert ident["distinct_issuers"] <= ident["validated_symbols"]
                assert ident["average_unique_issuers_held"] <= (
                    ident["average_unique_symbols_held"] + 1e-9
                )
                assert ident["maximum_issuer_concentration_pct"] >= (
                    ident["maximum_symbol_concentration_pct"] - 1e-9
                )
                assert (
                    ident["maximum_allocation_positions_held"]
                    == main_account["holdings"]["maximum_allocation_positions_held"]
                )
                overhang = row["position_overhang"]
                assert (
                    overhang["maximum_allocation_positions"]
                    == ident["maximum_allocation_positions_held"]
                )
                detail = overhang["max_day_detail"]
                assert (
                    detail["allocation_positions"]
                    == overhang["maximum_allocation_positions"]
                )
                assert (
                    sum(detail["per_sleeve_positions"].values())
                    == detail["allocation_positions"]
                )
                assert (
                    sum(detail.get("stale_reason_counts", {}).values())
                    == detail["stale_positions"]
                )
                multi = row["multi_allocation_profitability"]
                allocations = row["allocations"]
                expected_buckets = {str(k) for k in range(1, allocations + 1)}
                assert (
                    set(multi["closed_sleeve_trips_by_max_concurrent_allocations"])
                    >= expected_buckets
                )
                assert (
                    set(multi["daily_symbol_contribution_by_concurrent_allocations"])
                    == expected_buckets
                )
                assert (
                    set(
                        multi[
                            "symbol_lifetime_contribution_by_max_concurrent_allocations"
                        ]
                    )
                    <= expected_buckets
                )
                rep = row["repeated_qualification_accumulation"]
                rec = rep["reconciliation"]
                assert abs(rec["difference_inr"]) < 0.05
                assert rec["max_daily_reconciliation_error_inr"] < 0.05
                total_trips = rep["closed_trips_all"]["trips"]
                for grouping in (
                    "closed_trips_by_repeated_qualification",
                    "closed_trips_by_accumulation",
                    "closed_trips_by_combination",
                ):
                    assert (
                        sum(item["trips"] for item in rep[grouping].values())
                        == total_trips
                    )
    corrected = evidence["panels"]["corrected_nifty500"]["results"]
    for cost in ("25", "50"):
        r4 = corrected[cost]["Rotation-4"]
        assert r4["position_overhang"]["maximum_allocation_positions"] == 59
        assert r4["issuer_identity"]["validated_symbols"] > 0
        assert (
            r4["repeated_qualification_accumulation"]["closed_trips_all"]["trips"] > 0
        )
    metadata = evidence["metadata"]
    fingerprints = metadata["source_fingerprints"]
    assert set(fingerprints) == set(diagnostics_cli.EXPECTED_DIAGNOSTIC_SOURCE_FILES)
    current = diagnostics_cli.source_fingerprints()
    for name, digest in fingerprints.items():
        path = RESEARCH / name
        assert path.is_file(), name
        assert len(digest) == 64 and all(ch in "0123456789abcdef" for ch in digest)
        if name not in _ADDITIVE_REPORTING_FILES:
            assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, name
            assert current[name] == digest, name
    assert set(metadata["input_partials"]) == {"corrected", "symmetric"}
    for item in metadata["input_partials"].values():
        assert len(item["sha256"]) == 64
        assert all(ch in "0123456789abcdef" for ch in item["sha256"])
    recorded = metadata["recorded_partial_source_fingerprints"]
    assert set(recorded) == {"corrected", "symmetric"}
    for mapping in recorded.values():
        assert set(mapping) == set(current)
        for name, digest in mapping.items():
            assert len(digest) == 64
            if name not in _ADDITIVE_REPORTING_FILES:
                assert digest == current[name], name
    definitions = evidence["definitions"]
    for disclosure in (
        "classification_proxy",
        "partial_2026",
        "corporate_actions",
        "handbook_unavailable",
        "research_only",
    ):
        assert definitions[disclosure]


def test_diagnostics_csv_and_markdown_agree_with_json() -> None:
    evidence = _load(DIAGNOSTIC)
    expected_files = (
        "rotation_allocations_diagnostics_v1.md",
        "rotation_allocations_issuer_identity.csv",
        "rotation_allocations_position_overhang.csv",
        "rotation_allocations_multi_allocation_profitability.csv",
        "rotation_allocations_repeat_qualification.csv",
    )
    for name in expected_files:
        path = RESEARCH / name
        assert path.is_file() and path.stat().st_size > 0, name
    with (RESEARCH / "rotation_allocations_issuer_identity.csv").open() as stream:
        issuer_rows = list(csv.DictReader(stream))
    assert len(issuer_rows) == 3 * 2 * 7
    for row in issuer_rows:
        ident = evidence["panels"][row["panel"]]["results"][row["cost_bps"]][
            row["variant"]
        ]["issuer_identity"]
        assert row["issuer_code_definition"] == ident["definition"]
        assert int(row["validated_symbols"]) == ident["validated_symbols"]
        assert int(row["distinct_issuers"]) == ident["distinct_issuers"]
        assert math.isclose(
            float(row["maximum_issuer_concentration_pct"]),
            ident["maximum_issuer_concentration_pct"],
            abs_tol=1e-6,
        )
    with (RESEARCH / "rotation_allocations_position_overhang.csv").open() as stream:
        overhang_rows = list(csv.DictReader(stream))
    assert {row["panel"] for row in overhang_rows} == set(evidence["panels"])
    assert any(
        row["variant"] == "Rotation-4"
        and row["kind"] == "max_day_stale_reason"
        and row["panel"] == "corrected_nifty500"
        for row in overhang_rows
    )
    with (
        RESEARCH / "rotation_allocations_multi_allocation_profitability.csv"
    ).open() as stream:
        multi_rows = list(csv.DictReader(stream))
    assert {row["section"] for row in multi_rows} >= {
        "closed_sleeve_trips_by_max_concurrent_allocations",
        "daily_symbol_contribution_by_concurrent_allocations",
        "symbol_lifetime_contribution_by_max_concurrent_allocations",
    }
    with (RESEARCH / "rotation_allocations_repeat_qualification.csv").open() as stream:
        repeat_rows = list(csv.DictReader(stream))
    assert {row["grouping"] for row in repeat_rows} >= {
        "all",
        "repeated_qualification",
        "accumulation",
        "combination",
        "entry_type",
        "open_positions",
    }
    markdown = (RESEARCH / "rotation_allocations_diagnostics_v1.md").read_text()
    for text in (
        "Validated issuer identities and concentration",
        "Why Rotation-4 held more than 40 allocation positions",
        "Profitability by number of allocations holding a stock",
        "Repeated qualification and accumulation in Rotation-4",
        "no ranking, sizing, exposure, exit or cost rule changed",
    ):
        assert text in markdown
