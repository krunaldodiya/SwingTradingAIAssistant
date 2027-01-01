from __future__ import annotations

import copy
import json
import stat
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from statement_test_helpers import (
    contract_charges,
    contract_fill,
    contract_note_document,
    smartapi_section_document,
    smartapi_trade_row,
    trades_report_document,
    trades_report_row,
)

from swing_trading_ai_assistant.portfolio import statement_reconciliation as recon
from swing_trading_ai_assistant.portfolio.errors import PortfolioError

SOURCE_TRADES = "b" * 64
SOURCE_CN = "a" * 64


def _ledger_doc(sha: str = "d" * 64) -> dict[str, Any]:
    return {
        "schema": "angel-one-ledger-statement@v1",
        "source_format": "xlsx",
        "source": {
            "format": "ANGEL_ONE_LEDGER_STATEMENT",
            "sha256": sha,
            "receipt": f"angel-one-ledger-statement-sha256:{sha}",
            "bytes": 10,
        },
        "entries": [],
    }


def _trades_doc(**row_overrides: Any) -> dict[str, Any]:
    return trades_report_document(rows=[trades_report_row(**row_overrides)])


def _smartapi_doc(**row_overrides: Any) -> dict[str, Any]:
    return smartapi_section_document(records=[smartapi_trade_row(**row_overrides)])


def _three_source_docs(
    *,
    cn_charges: dict[str, Any] | None = None,
    cn_overrides: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    return (
        trades_report_document(rows=[trades_report_row()], source_sha256=SOURCE_TRADES),
        smartapi_section_document(),
        contract_note_document(
            source_sha256=SOURCE_CN,
            charges=contract_charges() if cn_charges is None else cn_charges,
            **(cn_overrides or {}),
        ),
    )


def _error_code(doc: dict[str, Any]) -> str:
    with pytest.raises(PortfolioError) as exc:
        recon.validate_contract_note_report(doc)
    return exc.value.code


def test_contract_note_validator_accepts_valid_and_returns_copy() -> None:
    doc = contract_note_document()
    validated = recon.validate_contract_note_report(doc)
    assert validated == doc
    assert validated is not doc
    assert validated["fills"] is not doc["fills"]
    assert validated["charges"] is not doc["charges"]
    assert validated["schema"] == recon.CONTRACT_NOTE_REPORT_SCHEMA
    external = contract_note_document(
        fills=[
            contract_fill(
                broker_order_id=None,
                broker_trade_id=None,
                isin=None,
                symbol="FUT1",
                segment="FUTURES",
                series_or_product="FUT",
                classification="EXTERNAL",
                trade_timestamp_ist=None,
                date_only=True,
            )
        ]
    )
    assert (
        recon.validate_contract_note_report(external)["fills"][0]["allocation"] is None
    )
    incomplete = contract_note_document(
        charges=contract_charges(
            total_fee_paise=4000,
            fees_complete=False,
            brokerage_paise=2000,
            stt_paise=1000,
            gst_paise=360,
            stamp_paise=0,
            sebi_exchange_paise=0,
            dp_paise=0,
            other_paise=0,
        )
    )
    assert (
        recon.validate_contract_note_report(incomplete)["charges"]["total_fee_paise"]
        == 4000
    )


def test_contract_note_validator_rejects_schema_and_value_errors() -> None:
    base = contract_note_document()
    for key in ("schema", "source_type", "source_format"):
        bad = copy.deepcopy(base)
        bad[key] = "wrong"
        assert _error_code(bad) == "UNSUPPORTED_SCHEMA"
    bad = copy.deepcopy(base)
    bad["extra"] = 1
    assert _error_code(bad) == "UNSUPPORTED_SCHEMA"
    bad = copy.deepcopy(base)
    del bad["parser_version"]
    assert _error_code(bad) == "UNSUPPORTED_SCHEMA"
    mutations: list[Any] = [
        lambda d: d.__setitem__("source_sha256", "short"),
        lambda d: d.__setitem__("statement_session", "18-12-2026"),
        lambda d: d.__setitem__("account_label", "bad label"),
        lambda d: d.__setitem__("parser_version", "bad version!"),
        lambda d: d.__setitem__("no_cloud_upload", False),
        lambda d: d.__setitem__("no_cloud_upload", 1),
        lambda d: d.__setitem__("fills", {}),
        lambda d: d["fills"].__setitem__(0, "not-a-mapping"),
        lambda d: d["fills"][0].__setitem__("allocation", "SLV"),
        lambda d: d["fills"][0].__setitem__("quantity", 0),
        lambda d: d["fills"][0].__setitem__("quantity", True),
        lambda d: d["fills"][0].__setitem__("price_paise", 0),
        lambda d: d["fills"][0].__setitem__("price_paise", 1.5),
        lambda d: d["fills"][0].__setitem__("side", "HOLD"),
        lambda d: d["fills"][0].__setitem__("isin", "BAD"),
        lambda d: d["fills"][0].__setitem__("symbol", "bad symbol"),
        lambda d: d["fills"][0].__setitem__("segment", ""),
        lambda d: d["fills"][0].__setitem__("series_or_product", ""),
        lambda d: d["fills"][0].__setitem__("classification", "OTHER"),
        lambda d: d["fills"][0].__setitem__("broker_order_id", ""),
        lambda d: d["fills"][0].__setitem__("broker_trade_id", 5),
        lambda d: d["fills"][0].__setitem__("session", "bad"),
        lambda d: d["fills"][0].__setitem__("date_only", "yes"),
        lambda d: (
            d["fills"][0].__setitem__("classification", "EQUITY_CASH_DELIVERY")
            or d["fills"][0].__setitem__("segment", "FUTURES")
        ),
        lambda d: (
            d["fills"][0].__setitem__("classification", "EQUITY_CASH_DELIVERY")
            or d["fills"][0].__setitem__("series_or_product", "FUT")
        ),
        lambda d: d["fills"][0].__setitem__(
            "trade_timestamp_ist", "2026-12-18T10:15:00"
        ),
        lambda d: d["fills"][0].__setitem__(
            "trade_timestamp_ist", "2026-12-18T10:15:00+00:00"
        ),
        lambda d: d["fills"][0].__setitem__(
            "trade_timestamp_ist", "2026-12-19T10:15:00+05:30"
        ),
        lambda d: d["fills"][0].__setitem__("trade_timestamp_ist", None),
        lambda d: (
            d["fills"][0].__setitem__("date_only", True)
            or d["fills"][0].__setitem__(
                "trade_timestamp_ist", "2026-12-18T10:15:00+05:30"
            )
        ),
        lambda d: d["charges"].__setitem__("fee_scope", "PER_FILL"),
        lambda d: d["charges"].__setitem__("fees_complete", "yes"),
        lambda d: d["charges"].__setitem__("brokerage_paise", -1),
        lambda d: d["charges"].__setitem__("total_fee_paise", 1),
        lambda d: d["charges"].__setitem__("total_fee_paise", 100),
    ]
    for mutate in mutations:
        bad = copy.deepcopy(base)
        mutate(bad)
        assert _error_code(bad) == "MALFORMED_RESPONSE"
    missing_charges = copy.deepcopy(base)
    missing_charges.pop("charges")
    assert _error_code(missing_charges) == "UNSUPPORTED_SCHEMA"
    extra_fill = copy.deepcopy(base)
    extra_fill["fills"][0]["extra"] = 1
    assert _error_code(extra_fill) == "UNSUPPORTED_SCHEMA"
    missing_fill = copy.deepcopy(base)
    del missing_fill["fills"][0]["symbol"]
    assert _error_code(missing_fill) == "UNSUPPORTED_SCHEMA"
    extra_charges = copy.deepcopy(base)
    extra_charges["charges"]["extra"] = 1
    assert _error_code(extra_charges) == "UNSUPPORTED_SCHEMA"
    with pytest.raises(PortfolioError) as exc:
        recon.validate_contract_note_report("bad")  # type: ignore[arg-type]
    assert exc.value.code == "MALFORMED_RESPONSE"


def test_reconcile_three_sources_clean_records_equity_cost_calibration() -> None:
    trades, smartapi, contract = _three_source_docs()
    report = recon.reconcile_statement_sources(
        trades_reports=[trades],
        smartapi_trade_documents=[smartapi],
        contract_note_reports=[contract],
        account_label="SYNTH_ACC",
    )
    assert report["schema"] == recon.RECONCILIATION_REPORT_SCHEMA
    assert report["status"] == "RECONCILED"
    assert report["requires_human_confirmation"] is True
    assert report["ledger_mutated"] is False
    assert report["auto_ledger_write_supported"] is False
    assert report["equity_allocation_assigned"] is False
    assert report["account_label"] == "SYNTH_ACC"
    assert report["duplicate_input_artifacts_ignored"] == 0
    assert report["non_equity_external_count"] == 0
    assert report["counts"]["input_artifacts"] == 3
    assert report["counts"]["total_input_fills"] == 3
    assert report["counts"]["matched_groups"] == 1
    assert report["counts"]["cross_source_verified_groups"] == 1
    assert report["counts"]["single_source_groups"] == 0
    assert report["counts"]["non_equity_external_fills"] == 0
    assert report["source_digests"] == [
        {"source_type": "contract_note", "source_sha256": SOURCE_CN},
        {"source_type": "smartapi", "source_sha256": recon.canonical_sha256(smartapi)},
        {"source_type": "trades_report", "source_sha256": SOURCE_TRADES},
    ]
    groups = report["matched_groups"]
    assert len(groups) == 1
    group = groups[0]
    assert group["source_types"] == ["contract_note", "smartapi", "trades_report"]
    assert group["cross_source_verified"] is True
    assert group["ambiguous_multiplicity"] is False
    assert group["mismatch_flags"] == []
    assert group["session"] == "2026-12-18"
    assert group["symbol"] == "SYNTH1"
    assert group["side"] == "BUY"
    assert group["quantity"] == 10
    assert group["price_paise"] == 10_000
    assert group["notional_paise"] == 100_000
    assert group["is_external"] is False
    assert group["classification"] == "EQUITY_CASH_DELIVERY"
    assert group["allocation"] is None
    assert group["ownership_confirmation_required"] is False
    assert group["fees_available"] is True
    assert group["fee_total_paise"] == 3_360
    assert group["fee_source"] == "trades_report"
    assert group["fee_scope"] == "PER_FILL"
    assert group["fee_components_complete"] is True
    assert group["fee_components"] == {
        "brokerage_paise": 2_000,
        "stt_paise": 1_000,
        "gst_paise": 360,
        "stamp_paise": 0,
        "sebi_exchange_paise": 0,
        "other_paise": 0,
    }
    assert len(group["members"]) == 3
    assert all(member["allocation"] is None for member in group["members"])
    assert all(
        member["ownership_confirmation_required"] is False
        for member in group["members"]
    )
    assert report["single_source_groups"] == []
    assert report["mismatches"] == []
    assert report["mismatch_summary"] == {}
    assert len(report["session_fee_totals"]) == 1
    session_fee = report["session_fee_totals"][0]
    assert session_fee["session"] == "2026-12-18"
    assert session_fee["contract_note_count"] == 1
    assert session_fee["contract_note_total_fee_paise"] == 3_360
    assert session_fee["trades_report_sum_fee_paise"] == 3_360
    assert session_fee["difference_paise"] == 0
    assert session_fee["compared"] is True
    assert session_fee["matched_zero_diff"] is True
    assert session_fee["contract_note_revision_conflict"] is False
    assert session_fee["trades_report_coverage"] is True
    assert session_fee["scope_note"] == "ACCOUNT_SESSION_TOTAL_ALL_SEGMENTS"
    calibration = report["equity_cost_calibration"]
    assert calibration["status"] == "VERIFIED_SAMPLES"
    assert calibration["sample_groups"] == 1
    assert calibration["distinct_sessions"] == 1
    assert calibration["min_session"] == "2026-12-18"
    assert calibration["max_session"] == "2026-12-18"
    assert calibration["excluded_unverified_or_missing_fee_groups"] == 0
    assert calibration["total_notional_paise"] == 100_000
    assert calibration["total_fee_paise"] == 3_360
    assert calibration["aggregate_fee_bps_on_turnover"] == 336.0
    assert calibration["aggregate_fee_bps_ratio_exact"] == "336/1"
    assert calibration["buy_side_fee_bps_on_turnover"] == 336.0
    assert calibration["sell_side_fee_bps_on_turnover"] is None
    assert calibration["per_session_bps_distribution"] == {
        "count": 1,
        "min": 336.0,
        "p25": 336.0,
        "p50": 336.0,
        "p75": 336.0,
        "max": 336.0,
    }
    assert calibration["coverage_note"]
    diagnostic = report["non_equity_cost_diagnostic"]
    assert diagnostic["status"] == "INSUFFICIENT_VERIFIED_FEE_SAMPLES"
    assert diagnostic["sample_groups"] == 0
    assert diagnostic["aggregate_fee_bps_on_turnover"] is None
    assert diagnostic["total_notional_paise"] is None
    assert diagnostic["total_fee_paise"] is None
    assert diagnostic["per_session_bps_distribution"] is None
    assert (
        diagnostic["scope_note"]
        == "NON_EQUITY_DIAGNOSTIC_NEVER_MIXED_INTO_EQUITY_CALIBRATION"
    )
    validation = report["cost_model_validation"]
    assert validation["observed_aggregate_fee_bps_on_turnover"] == 336.0
    assert validation["reference_points_bps"] == {
        "baseline_r4_20_13": 20.13,
        "baseline_r4_34_06": 34.06,
    }
    assert validation["delta_vs_20_13_bps"] == 315.87
    assert validation["delta_vs_34_06_bps"] == 301.94
    assert validation["modeled_cost_labels_bps"] == [25, 50]
    assert "delivery-tariff" in validation["modeled_labels_note"]
    assert validation["reference_source"].endswith("§2.1")
    assert validation["research_cost_defaults_changed"] is False
    assert validation["promotion"] == "none"
    serialized = recon.canonical_json(report)
    assert "OWNER-CLIENT-SECRET" not in serialized


def test_calibration_multi_group_quantiles_and_external_diagnostic() -> None:
    def group(
        *,
        side: str,
        session: str,
        notional: int,
        fee: int,
        external: bool = False,
        verified: bool = True,
        fees: bool = True,
    ) -> dict[str, object]:
        return {
            "is_external": external,
            "classification": "EXTERNAL" if external else "EQUITY_CASH_DELIVERY",
            "cross_source_verified": verified,
            "fees_available": fees,
            "fee_scope": "PER_FILL" if fees else None,
            "fee_components_complete": fees,
            "notional_paise": notional,
            "fee_total_paise": fee if fees else None,
            "side": side,
            "session": session,
            "group_id": f"g-{session}-{side}",
        }

    groups = [
        group(side="BUY", session="2026-12-18", notional=100_000, fee=3_360),
        group(side="SELL", session="2026-12-19", notional=200_000, fee=4_000),
        group(side="BUY", session="2026-12-20", notional=50_000, fee=250),
        group(
            side="BUY", session="2026-12-21", notional=50_000, fee=250, verified=False
        ),
        group(
            side="BUY",
            session="2026-12-22",
            notional=100_000,
            fee=5_000,
            external=True,
        ),
        group(
            side="SELL",
            session="2026-12-23",
            notional=100_000,
            fee=4_000,
            external=True,
            fees=False,
        ),
    ]
    result = recon.calibrate_verified_costs(groups)
    calibration = result["equity_cost_calibration"]
    assert calibration["status"] == "VERIFIED_SAMPLES"
    assert calibration["sample_groups"] == 3
    assert calibration["excluded_unverified_or_missing_fee_groups"] == 1
    assert calibration["distinct_sessions"] == 3
    assert calibration["min_session"] == "2026-12-18"
    assert calibration["max_session"] == "2026-12-20"
    total_fee = 3_360 + 4_000 + 250
    total_notional = 350_000
    expected_fraction = Fraction(total_fee * 10_000, total_notional)
    assert calibration["total_notional_paise"] == total_notional
    assert calibration["total_fee_paise"] == total_fee
    assert calibration["aggregate_fee_bps_on_turnover"] == round(
        float(expected_fraction), 6
    )
    assert calibration["aggregate_fee_bps_ratio_exact"] == (
        f"{expected_fraction.numerator}/{expected_fraction.denominator}"
    )
    assert calibration["buy_side_fee_bps_on_turnover"] == round(
        float(Fraction((3_360 + 250) * 10_000, 150_000)), 6
    )
    assert calibration["sell_side_fee_bps_on_turnover"] == 200.0
    assert calibration["per_session_bps_distribution"] == {
        "count": 3,
        "min": 50.0,
        "p25": 125.0,
        "p50": 200.0,
        "p75": 268.0,
        "max": 336.0,
    }
    diagnostic = result["non_equity_cost_diagnostic"]
    assert diagnostic["status"] == "VERIFIED_SAMPLES"
    assert diagnostic["sample_groups"] == 1
    assert diagnostic["excluded_unverified_or_missing_fee_groups"] == 1
    assert diagnostic["aggregate_fee_bps_on_turnover"] == 500.0
    assert diagnostic["aggregate_fee_bps_ratio_exact"] == "500/1"
    assert diagnostic["buy_side_fee_bps_on_turnover"] == 500.0
    assert diagnostic["sell_side_fee_bps_on_turnover"] is None
    validation = result["cost_model_validation"]
    assert validation["observed_aggregate_fee_bps_on_turnover"] == round(
        float(expected_fraction), 6
    )
    assert validation["delta_vs_20_13_bps"] == round(
        round(float(expected_fraction), 6) - 20.13, 6
    )
    empty = recon.calibrate_verified_costs([])
    assert (
        empty["equity_cost_calibration"]["status"]
        == "INSUFFICIENT_VERIFIED_FEE_SAMPLES"
    )
    for key in (
        "total_notional_paise",
        "total_fee_paise",
        "aggregate_fee_bps_on_turnover",
        "aggregate_fee_bps_ratio_exact",
        "buy_side_fee_bps_on_turnover",
        "sell_side_fee_bps_on_turnover",
        "per_session_bps_distribution",
        "min_session",
        "max_session",
    ):
        assert empty["equity_cost_calibration"][key] is None
    assert empty["cost_model_validation"]["delta_vs_20_13_bps"] is None
    assert empty["cost_model_validation"]["delta_vs_34_06_bps"] is None


def test_smartapi_only_with_contract_note_never_reconciled_and_missing_fees_not_zero() -> (
    None
):
    smartapi = smartapi_section_document()
    contract = contract_note_document(source_sha256=SOURCE_CN)
    report = recon.reconcile_statement_sources(
        smartapi_trade_documents=[smartapi],
        contract_note_reports=[contract],
    )
    assert report["status"] == "MISMATCH_FOUND"
    group = report["matched_groups"][0]
    assert group["source_types"] == ["contract_note", "smartapi"]
    assert group["fees_available"] is False
    assert group["fee_total_paise"] is None
    assert group["fee_components"] is None
    assert group["fee_scope"] is None
    assert group["fee_components_complete"] is False
    assert group["fee_source"] is None
    assert group["cross_source_verified"] is True
    for member in group["members"]:
        assert member["fee_total_paise"] is None
        assert member["fee_components"] is None
        assert member["fees_available"] is False
    assert (
        report["equity_cost_calibration"]["status"]
        == "INSUFFICIENT_VERIFIED_FEE_SAMPLES"
    )
    fee_entry = report["session_fee_totals"][0]
    assert fee_entry["compared"] is False
    assert fee_entry["trades_report_coverage"] is False
    assert fee_entry["trades_report_sum_fee_paise"] is None
    assert fee_entry["difference_paise"] is None
    assert any(
        entry["code"] == "INSUFFICIENT_FEE_COMPARISON" for entry in report["mismatches"]
    )
    assert report["mismatch_summary"]["INSUFFICIENT_FEE_COMPARISON"] == 1
    assert 'fee_total_paise": null' in recon.canonical_json(report)


def test_session_fee_one_paisa_and_nonzero_mismatch() -> None:
    trades, smartapi, contract = _three_source_docs(
        cn_charges=contract_charges(total_fee_paise=3_361, brokerage_paise=2_001)
    )
    report = recon.reconcile_statement_sources(
        trades_reports=[trades],
        smartapi_trade_documents=[smartapi],
        contract_note_reports=[contract],
    )
    assert report["status"] == "MISMATCH_FOUND"
    entry = report["session_fee_totals"][0]
    assert entry["difference_paise"] == 1
    assert entry["compared"] is True
    assert entry["matched_zero_diff"] is False
    codes = {item["code"] for item in report["mismatches"]}
    assert "SESSION_FEE_TOTAL_MISMATCH" in codes
    assert "SESSION_FEE_ONE_PAISA_MISMATCH" in codes
    assert report["mismatch_summary"]["SESSION_FEE_TOTAL_MISMATCH"] == 1
    assert report["mismatch_summary"]["SESSION_FEE_ONE_PAISA_MISMATCH"] == 1
    assert report["matched_groups"][0]["cross_source_verified"] is True
    contract_big = contract_note_document(
        source_sha256=SOURCE_CN,
        charges=contract_charges(total_fee_paise=3_500, brokerage_paise=2_140),
    )
    report_big = recon.reconcile_statement_sources(
        trades_reports=[trades],
        smartapi_trade_documents=[smartapi],
        contract_note_reports=[contract_big],
    )
    codes_big = {item["code"] for item in report_big["mismatches"]}
    assert "SESSION_FEE_TOTAL_MISMATCH" in codes_big
    assert "SESSION_FEE_ONE_PAISA_MISMATCH" not in codes_big


def test_contract_note_revision_conflict_and_identical_revision_dedupe() -> None:
    trades, smartapi, _contract = _three_source_docs()
    cn_one = contract_note_document(
        source_sha256="1" * 64,
        fills=[],
        charges=contract_charges(total_fee_paise=3_360),
    )
    cn_two = contract_note_document(
        source_sha256="2" * 64,
        fills=[],
        charges=contract_charges(total_fee_paise=3_400, brokerage_paise=2_040),
    )
    conflict = recon.reconcile_statement_sources(
        trades_reports=[trades],
        smartapi_trade_documents=[smartapi],
        contract_note_reports=[cn_one, cn_two],
    )
    assert conflict["status"] == "MISMATCH_FOUND"
    entry = conflict["session_fee_totals"][0]
    assert entry["contract_note_count"] == 2
    assert entry["contract_note_revision_conflict"] is True
    assert entry["contract_note_total_fee_paise"] is None
    assert entry["compared"] is False
    codes = {item["code"] for item in conflict["mismatches"]}
    assert "CONTRACT_NOTE_REVISION_CONFLICT" in codes
    assert conflict["mismatch_summary"]["CONTRACT_NOTE_REVISION_CONFLICT"] == 1
    cn_dup = contract_note_document(
        source_sha256="3" * 64,
        fills=[],
        charges=contract_charges(total_fee_paise=3_360),
    )
    identical = recon.reconcile_statement_sources(
        trades_reports=[trades],
        smartapi_trade_documents=[smartapi],
        contract_note_reports=[cn_one, cn_dup],
    )
    assert identical["status"] == "RECONCILED"
    dedup_entry = identical["session_fee_totals"][0]
    assert dedup_entry["contract_note_count"] == 2
    assert dedup_entry["contract_note_total_fee_paise"] == 3_360
    assert dedup_entry["contract_note_revision_conflict"] is False
    assert dedup_entry["compared"] is True
    assert dedup_entry["matched_zero_diff"] is True


def test_duplicate_inputs_and_duplicate_rows_and_conflicting_duplicates() -> None:
    trades, smartapi, contract = _three_source_docs()
    duplicated_input = recon.reconcile_statement_sources(
        trades_reports=[trades, trades],
        smartapi_trade_documents=[smartapi, smartapi],
        contract_note_reports=[contract, contract],
    )
    assert duplicated_input["status"] == "RECONCILED"
    assert duplicated_input["duplicate_input_artifacts_ignored"] == 3
    assert duplicated_input["counts"]["input_artifacts"] == 3
    assert duplicated_input["counts"]["duplicate_input_artifacts_ignored"] == 3

    duplicate_rows = trades_report_document(
        rows=[trades_report_row(), trades_report_row()],
        source_sha256=SOURCE_TRADES,
    )
    deduped = recon.reconcile_statement_sources(
        trades_reports=[duplicate_rows],
        smartapi_trade_documents=[smartapi],
        contract_note_reports=[contract],
    )
    assert deduped["status"] == "RECONCILED"
    assert deduped["counts"]["duplicate_identical_rows_collapsed"] == 1
    assert deduped["counts"]["total_input_fills"] == 3

    conflicting_rows = trades_report_document(
        rows=[
            trades_report_row(),
            trades_report_row(price_paise=10_001, notional_paise=100_010),
        ],
        source_sha256=SOURCE_TRADES,
    )
    with pytest.raises(PortfolioError) as exc:
        recon.reconcile_statement_sources(
            trades_reports=[conflicting_rows],
            smartapi_trade_documents=[smartapi],
        )
    assert exc.value.code == "RECONCILIATION_MISMATCH"
    assert exc.value.message == "conflicting duplicate trade id"


def test_tier1_identity_mismatches_and_one_paisa_quantity_flags() -> None:
    trades = _trades_doc()
    smartapi = _smartapi_doc(
        symbol="OTHERSYM",
        side="SELL",
        order_id="ORD9",
        quantity=11.0,
        price=100.0,
    )
    report = recon.reconcile_statement_sources(
        trades_reports=[trades], smartapi_trade_documents=[smartapi]
    )
    group = report["matched_groups"][0]
    assert group["cross_source_verified"] is False
    for flag in (
        "SYMBOL_MISMATCH",
        "SIDE_MISMATCH",
        "ORDER_ID_MISMATCH",
        "QUANTITY_MISMATCH",
        "QUANTITY_ONE_SHARE_MISMATCH",
    ):
        assert flag in group["mismatch_flags"]
    assert report["status"] == "MISMATCH_FOUND"
    assert report["mismatch_summary"]["SYMBOL_MISMATCH"] == 1
    assert report["mismatch_summary"]["QUANTITY_ONE_SHARE_MISMATCH"] == 1

    price_mismatch = recon.reconcile_statement_sources(
        trades_reports=[trades],
        smartapi_trade_documents=[_smartapi_doc(price=100.01)],
    )
    price_group = price_mismatch["matched_groups"][0]
    assert "PRICE_PAISA_MISMATCH" in price_group["mismatch_flags"]
    assert "PRICE_ONE_PAISA_MISMATCH" in price_group["mismatch_flags"]
    assert "TRADE_ID_MISMATCH" not in price_group["mismatch_flags"]


def test_tier2_order_matching_and_ambiguity() -> None:
    trades = _trades_doc(trade_id="TRADES-T1")
    smartapi = _smartapi_doc(trade_id="SMART-T2")
    report = recon.reconcile_statement_sources(
        trades_reports=[trades], smartapi_trade_documents=[smartapi]
    )
    assert report["status"] == "RECONCILED"
    group = report["matched_groups"][0]
    assert group["cross_source_verified"] is True
    assert group["ambiguous_multiplicity"] is False
    assert group["fees_available"] is True
    assert group["fee_source"] == "trades_report"

    two_trades = trades_report_document(
        rows=[
            trades_report_row(trade_id="T-A"),
            trades_report_row(trade_id="T-B"),
        ],
        source_sha256=SOURCE_TRADES,
    )
    one_smart = _smartapi_doc(trade_id="S-1")
    ambiguous = recon.reconcile_statement_sources(
        trades_reports=[two_trades], smartapi_trade_documents=[one_smart]
    )
    assert ambiguous["status"] == "MISMATCH_FOUND"
    groups = ambiguous["matched_groups"]
    assert len(groups) == 1
    assert groups[0]["ambiguous_multiplicity"] is True
    assert groups[0]["cross_source_verified"] is False
    assert "AMBIGUOUS_MATCH" in groups[0]["mismatch_flags"]
    assert len(ambiguous["single_source_groups"]) == 1
    assert ambiguous["mismatch_summary"]["AMBIGUOUS_MATCH"] == 1
    assert ambiguous["mismatch_summary"]["UNMATCHED_FILL"] == 1


def test_tier3_contract_note_clean_and_ambiguous_matching() -> None:
    trades = _trades_doc(order_id="0", trade_id="TRD-NONE")
    contract = contract_note_document(
        source_sha256=SOURCE_CN,
        fills=[
            contract_fill(
                broker_order_id=None,
                broker_trade_id=None,
                trade_timestamp_ist=None,
                date_only=True,
            )
        ],
        charges=contract_charges(total_fee_paise=3_360),
    )
    report = recon.reconcile_statement_sources(
        trades_reports=[trades], contract_note_reports=[contract]
    )
    assert report["status"] == "RECONCILED"
    group = report["matched_groups"][0]
    assert group["source_types"] == ["contract_note", "trades_report"]
    assert group["cross_source_verified"] is True
    assert group["fees_available"] is True

    smart = _smartapi_doc(trade_id="SMART-NONE", order_id="0")
    ambiguous_contract = contract_note_document(
        source_sha256=SOURCE_CN,
        fills=[
            contract_fill(
                broker_order_id=None,
                broker_trade_id=None,
                trade_timestamp_ist=None,
                date_only=True,
            ),
            contract_fill(
                broker_order_id=None,
                broker_trade_id=None,
                symbol="SYNTH2",
                trade_timestamp_ist=None,
                date_only=True,
            ),
        ],
        charges=contract_charges(total_fee_paise=3_360),
    )
    ambiguous = recon.reconcile_statement_sources(
        smartapi_trade_documents=[smart],
        contract_note_reports=[ambiguous_contract],
        trades_reports=[trades],
    )
    assert ambiguous["status"] == "MISMATCH_FOUND"
    assert any(
        "AMBIGUOUS_MATCH" in group["mismatch_flags"]
        for group in ambiguous["matched_groups"]
    )


def test_unmatched_single_sources_and_external_diagnostic() -> None:
    trades = _trades_doc(
        trade_id="EXT-TRD",
        scrip="SYNTHFUT",
        exchange="NFO",
        segment="FUTURES",
        classification="EXTERNAL",
        managed_by="EXTERNAL",
        attribution=None,
        side="BUY",
        quantity=1,
        price_paise=100_000,
        gross_paise=100_000,
        notional_paise=100_000,
        net_cash_paise=-103_610,
        net_cash_effect_paise=-103_610,
        brokerage_paise=2_000,
        stt_paise=1_250,
        gst_paise=360,
        total_fee_paise=3_610,
        total_fees_paise=3_610,
        fee_breakdown_paise={
            "brokerage_paise": 2_000,
            "gst_paise": 360,
            "stt_paise": 1_250,
            "sebi_tax_paise": 0,
            "exchange_turnover_charges_paise": 0,
            "stamp_duty_paise": 0,
            "other_charges_paise": 0,
            "ipft_charges_paise": 0,
        },
    )
    smartapi = smartapi_section_document(
        records=[
            smartapi_trade_row(
                trade_id="EXT-TRD",
                order_id="ORD1",
                symbol="SYNTHFUT",
                exchange="NFO",
                product_type="FUTURES",
                side="BUY",
                quantity=1.0,
                price=1000.0,
                trade_value=1000.0,
            )
        ]
    )
    report = recon.reconcile_statement_sources(
        trades_reports=[trades], smartapi_trade_documents=[smartapi]
    )
    assert report["status"] == "RECONCILED"
    assert report["non_equity_external_count"] == 2
    group = report["matched_groups"][0]
    assert group["is_external"] is True
    assert group["classification"] == "EXTERNAL"
    assert group["allocation"] is None
    assert group["ownership_confirmation_required"] is False
    assert (
        report["equity_cost_calibration"]["status"]
        == "INSUFFICIENT_VERIFIED_FEE_SAMPLES"
    )
    diagnostic = report["non_equity_cost_diagnostic"]
    assert diagnostic["status"] == "VERIFIED_SAMPLES"
    assert diagnostic["sample_groups"] == 1
    assert diagnostic["total_fee_paise"] == 3_610
    assert diagnostic["aggregate_fee_bps_on_turnover"] == 361.0
    assert (
        diagnostic["scope_note"]
        == "NON_EQUITY_DIAGNOSTIC_NEVER_MIXED_INTO_EQUITY_CALIBRATION"
    )

    only_smart = recon.reconcile_statement_sources(
        smartapi_trade_documents=[_smartapi_doc(trade_id="ORPHAN", order_id="ORDX")],
        ledger_reports=[_ledger_doc()],
    )
    assert only_smart["status"] == "INSUFFICIENT_SOURCES"
    assert only_smart["single_source_groups"]
    single = only_smart["single_source_groups"][0]
    assert single["reason"] == "ABSENT_IN_OTHER_PROVIDED_SOURCES"
    assert single["present_in_source_types"] == ["smartapi"]
    assert single["allocation"] is None
    assert single["ownership_confirmation_required"] is False
    assert single["fee_total_paise"] is None
    assert single["fee_scope"] is None
    assert single["fees_available"] is False


def test_mixed_classification_mismatch_and_settlement_fee_component_flags() -> None:
    trades = _trades_doc()
    smartapi = _smartapi_doc(product_type="MIS")
    report = recon.reconcile_statement_sources(
        trades_reports=[trades], smartapi_trade_documents=[smartapi]
    )
    group = report["matched_groups"][0]
    assert "CLASSIFICATION_MISMATCH" in group["mismatch_flags"]
    assert group["is_external"] is False
    assert group["cross_source_verified"] is False
    assert report["status"] == "MISMATCH_FOUND"

    members = [
        recon.NormalizedFill(
            fill_key_id="trades_report:0:0",
            source_type="trades_report",
            source_sha256=SOURCE_TRADES,
            session="2026-12-18",
            session_unknown=False,
            broker_order_id="ORD1",
            broker_trade_id="TRD1",
            symbol="SYNTH1",
            isin="INE000A01001",
            exchange="NSE",
            segment_or_product="CAPITAL",
            is_external=False,
            classification="EQUITY_CASH_DELIVERY",
            side="BUY",
            quantity=10,
            price_paise=10_000,
            notional_paise=100_000,
            trade_timestamp_ist=None,
            precision="DATE_ONLY",
            fee_total_paise=3_360,
            fee_components={
                "brokerage_paise": 2_000,
                "stt_paise": 1_000,
                "gst_paise": 360,
                "stamp_paise": 0,
                "sebi_exchange_paise": 0,
                "other_paise": 0,
            },
            fee_components_complete=True,
            fee_scope="PER_FILL",
            settlement_date="2026-12-19",
        ),
        recon.NormalizedFill(
            fill_key_id="contract_note:0:0",
            source_type="contract_note",
            source_sha256=SOURCE_CN,
            session="2026-12-18",
            session_unknown=False,
            broker_order_id="ORD1",
            broker_trade_id="TRD1",
            symbol="SYNTH1",
            isin="INE000B01002",
            exchange="",
            segment_or_product="EQ",
            is_external=False,
            classification="EQUITY_CASH_DELIVERY",
            side="BUY",
            quantity=10,
            price_paise=10_000,
            notional_paise=100_000,
            trade_timestamp_ist=None,
            precision="DATE_ONLY",
            fee_total_paise=3_361,
            fee_components={
                "brokerage_paise": 2_001,
                "stt_paise": 1_000,
                "gst_paise": 360,
                "stamp_paise": 0,
                "sebi_exchange_paise": 0,
                "other_paise": 0,
            },
            fee_components_complete=True,
            fee_scope="PER_FILL",
            settlement_date="2026-12-20",
        ),
    ]
    flags = recon._group_mismatch_flags(members, False)  # noqa: SLF001
    assert "FEE_TOTAL_MISMATCH" in flags
    assert "FEE_ONE_PAISA_MISMATCH" in flags
    assert "BROKERAGE_MISMATCH" in flags
    assert "BROKERAGE_ONE_PAISA_MISMATCH" in flags
    assert "ISIN_MISMATCH" in flags
    assert "SETTLEMENT_DATE_MISMATCH" in flags
    assert recon._group_fee_info(members)["fees_available"] is False  # noqa: SLF001
    ambiguous_flags = recon._group_mismatch_flags(members, True)  # noqa: SLF001
    assert "AMBIGUOUS_MATCH" in ambiguous_flags


def test_session_fee_overlap_dedupe_and_conflict_and_frees_complete_flag() -> None:
    row = trades_report_row()
    first = trades_report_document(rows=[row], source_sha256="b" * 64)
    second = trades_report_document(
        rows=[row], source_sha256="c" * 64, source_format="csv"
    )
    contract = contract_note_document(
        source_sha256=SOURCE_CN, fills=[], charges=contract_charges()
    )
    deduped = recon.reconcile_statement_sources(
        trades_reports=[first, second], contract_note_reports=[contract]
    )
    entry = deduped["session_fee_totals"][0]
    assert entry["trades_report_fill_count"] == 1
    assert entry["trades_report_sum_fee_paise"] == 3_360
    assert entry["difference_paise"] == 0
    assert entry["compared"] is True
    assert deduped["status"] == "MISMATCH_FOUND"  # fills are unmatched single-source

    revised_row = trades_report_row(
        total_fee_paise=3_400,
        total_fees_paise=3_400,
        brokerage_paise=2_040,
    )
    revised_row["fee_breakdown_paise"]["brokerage_paise"] = 2_040
    revised = trades_report_document(
        rows=[revised_row],
        source_sha256="c" * 64,
        source_format="csv",
    )
    conflict = recon.reconcile_statement_sources(
        trades_reports=[first, revised], contract_note_reports=[contract]
    )
    conflict_entry = conflict["session_fee_totals"][0]
    assert conflict_entry["compared"] is False
    codes = {item["code"] for item in conflict["mismatches"]}
    assert "TRADES_REPORT_OVERLAP_CONFLICT" in codes

    incomplete_cn = contract_note_document(
        source_sha256=SOURCE_CN,
        fills=[],
        charges=contract_charges(total_fee_paise=4000, fees_complete=False),
    )
    incomplete = recon.reconcile_statement_sources(
        trades_reports=[first], contract_note_reports=[incomplete_cn]
    )
    assert incomplete["session_fee_totals"][0]["compared"] is False
    assert any(
        item["code"] == "INSUFFICIENT_FEE_COMPARISON"
        for item in incomplete["mismatches"]
    )


def test_smartapi_shapes_and_session_derivation_and_validation() -> None:
    base_row = smartapi_trade_row()
    shapes: list[dict[str, Any]] = [
        {
            "rows": [base_row],
            "schema": "tradebook-close-capture@v1",
            "row_classifications": [],
        },
        {"records": [base_row]},
        {"section_body": {"records": [base_row]}},
        {"tradebook_snapshot": {"rows": [base_row]}},
    ]
    for shape in shapes:
        report = recon.reconcile_statement_sources(
            smartapi_trade_documents=[shape],
            ledger_reports=[_ledger_doc()],
        )
        assert len(report["single_source_groups"]) == 1
        single = report["single_source_groups"][0]
        assert single["session"] == "2026-12-18"
        assert single["precision"] == "INTRADAY"
        assert single["trade_timestamp_ist"] == "2026-12-18T10:15:00+05:30"
        assert single["session_unknown"] is False
        assert single["side"] == "BUY"
        assert single["exchange"] == "NSE"
        assert single["segment_or_product"] == "DELIVERY"

    clock_rollover = recon.reconcile_statement_sources(
        smartapi_trade_documents=[
            {"rows": [smartapi_trade_row(reported_at="2026-12-18T20:00:00Z")]}
        ],
        ledger_reports=[_ledger_doc()],
    )
    assert clock_rollover["single_source_groups"][0]["session"] == "2026-12-19"
    for reported in (None, "", "13:27:53", "2026-12-18T10:15:00"):
        unknown = recon.reconcile_statement_sources(
            smartapi_trade_documents=[
                {"rows": [smartapi_trade_row(reported_at=reported)]}
            ],
            ledger_reports=[_ledger_doc()],
        )
        single = unknown["single_source_groups"][0]
        assert single["session"] is None
        assert single["session_unknown"] is True
        assert single["precision"] == "DATE_ONLY"
        assert single["trade_timestamp_ist"] is None
    short_side = recon.reconcile_statement_sources(
        smartapi_trade_documents=[
            {
                "rows": [
                    smartapi_trade_row(
                        side="B",
                        order_id="0",
                        trade_id="0",
                        symbol=" synth1 ",
                        reported_at="2026-12-18T10:15:00+05:30",
                    )
                ]
            }
        ],
        ledger_reports=[_ledger_doc()],
    )
    single = short_side["single_source_groups"][0]
    assert single["side"] == "BUY"
    assert single["broker_order_id"] is None
    assert single["broker_trade_id"] is None
    assert single["symbol"] == "SYNTH1"
    assert short_side["single_source_groups"][0]["reason"] == (
        "ABSENT_IN_OTHER_PROVIDED_SOURCES"
    )

    for bad in (
        {"records": "bad"},
        {},
        {"section": "orders", "records": [base_row]},
        {"section_body": "bad"},
        {"records": ["not-a-map"]},
        {
            "records": [
                {key: value for key, value in base_row.items() if key != "symbol"}
            ]
        },
        {"records": [smartapi_trade_row(quantity=1.5)]},
        {"records": [smartapi_trade_row(quantity="1")]},
        {"records": [smartapi_trade_row(price=0)]},
        {"records": [smartapi_trade_row(price=-1)]},
        {"records": [smartapi_trade_row(side="HOLD")]},
        {"records": [smartapi_trade_row(price=float("nan"))]},
        {"records": [smartapi_trade_row(product_type="")]},
        {"records": [smartapi_trade_row(product_type="   ")]},
    ):
        with pytest.raises(PortfolioError) as exc:
            recon.reconcile_statement_sources(
                smartapi_trade_documents=[bad], ledger_reports=[_ledger_doc()]
            )
        assert exc.value.code in {"MALFORMED_RESPONSE", "UNSUPPORTED_SCHEMA"}


def test_trades_and_ledger_report_validation_errors() -> None:
    good_trades = _trades_doc()
    bad_trades_cases = [
        lambda d: d.__setitem__("schema", "wrong"),
        lambda d: d.pop("source"),
        lambda d: d["source"].__setitem__("sha256", "bad"),
        lambda d: d["source"].__setitem__("receipt", "bad"),
        lambda d: d.__setitem__("source_format", "pdf"),
        lambda d: d.pop("summary"),
        lambda d: d["summary"].__setitem__("from_date", "bad"),
        lambda d: d["summary"].__setitem__("to_date", "2026-12-01"),
        lambda d: d.__setitem__("trades", {}),
        lambda d: d["trades"].__setitem__(0, "bad"),
        lambda d: d["trades"][0].__setitem__("trade_id", ""),
        lambda d: d["trades"][0].__setitem__("order_id", 5),
        lambda d: d["trades"][0].__setitem__("scrip", ""),
        lambda d: d["trades"][0].__setitem__("session", "bad"),
        lambda d: d["trades"][0].__setitem__("exchange", ""),
        lambda d: d["trades"][0].__setitem__("segment", ""),
        lambda d: d["trades"][0].__setitem__("side", "HOLD"),
        lambda d: d["trades"][0].__setitem__("classification", "OTHER"),
        lambda d: d["trades"][0].__setitem__("quantity", 0),
        lambda d: d["trades"][0].__setitem__("price_paise", 0),
        lambda d: d["trades"][0].__setitem__("total_fee_paise", 1),
        lambda d: d["trades"][0].__setitem__("fees_complete", False),
        lambda d: d["trades"][0].__setitem__("fee_scope", None),
        lambda d: d["trades"][0].__setitem__("notional_paise", 1),
        lambda d: d["trades"][0].__setitem__("settlement_date", "bad"),
    ]
    for mutate in bad_trades_cases:
        bad = copy.deepcopy(good_trades)
        mutate(bad)
        with pytest.raises(PortfolioError) as exc:
            recon.reconcile_statement_sources(trades_reports=[bad])
        assert exc.value.code in {"MALFORMED_RESPONSE", "UNSUPPORTED_SCHEMA"}

    good_ledger = _ledger_doc()
    for mutate in (
        lambda d: d.__setitem__("schema", "wrong"),
        lambda d: d.pop("source"),
        lambda d: d["source"].__setitem__("sha256", "bad"),
        lambda d: d["source"].__setitem__("receipt", "bad"),
        lambda d: d.__setitem__("source_format", "pdf"),
        lambda d: d.__setitem__("entries", {}),
    ):
        bad = copy.deepcopy(good_ledger)
        mutate(bad)
        with pytest.raises(PortfolioError) as exc:
            recon.reconcile_statement_sources(ledger_reports=[bad])
        assert exc.value.code in {"MALFORMED_RESPONSE", "UNSUPPORTED_SCHEMA"}
    with pytest.raises(PortfolioError) as exc:
        recon.reconcile_statement_sources(trades_reports=["bad"])  # type: ignore[list-item]
    assert exc.value.code == "MALFORMED_RESPONSE"


def test_insufficient_sources_and_single_input_type() -> None:
    empty = recon.reconcile_statement_sources()
    assert empty["status"] == "INSUFFICIENT_SOURCES"
    assert empty["matched_groups"] == []
    assert empty["single_source_groups"] == []
    one = recon.reconcile_statement_sources(trades_reports=[_trades_doc()])
    assert one["status"] == "INSUFFICIENT_SOURCES"
    ledger_only = recon.reconcile_statement_sources(
        ledger_reports=[_ledger_doc("d" * 64), _ledger_doc("e" * 64)]
    )
    assert ledger_only["status"] == "INSUFFICIENT_SOURCES"
    with_ledger = recon.reconcile_statement_sources(
        trades_reports=[_trades_doc()],
        ledger_reports=[_ledger_doc()],
    )
    assert with_ledger["status"] == "INSUFFICIENT_SOURCES"
    assert with_ledger["counts"]["input_artifacts"] == 2
    assert any(
        item["source_type"] == "ledger_report" for item in with_ledger["source_digests"]
    )
    reconciled = recon.reconcile_statement_sources(
        trades_reports=[_trades_doc()],
        smartapi_trade_documents=[_smartapi_doc()],
    )
    assert reconciled["status"] == "RECONCILED"
    with pytest.raises(PortfolioError) as exc:
        recon.reconcile_statement_sources(account_label="bad label")
    assert exc.value.code == "INVALID_ARGUMENT"


def test_invariant_enforcement_detects_bad_allocation() -> None:
    bad_group = {
        "allocation": "SLV",
        "ownership_confirmation_required": False,
        "members": [],
    }
    with pytest.raises(RuntimeError):
        recon._enforce_allocation_invariants([bad_group], [])  # noqa: SLF001
    bad_member_group = {
        "allocation": None,
        "ownership_confirmation_required": False,
        "members": [
            {
                "allocation": None,
                "ownership_confirmation_required": True,
                "classification": "EXTERNAL",
                "is_external": True,
            }
        ],
    }
    with pytest.raises(RuntimeError):
        recon._enforce_allocation_invariants([bad_member_group], [])  # noqa: SLF001
    with pytest.raises(RuntimeError):
        recon._enforce_allocation_invariants(
            [
                {
                    "allocation": None,
                    "ownership_confirmation_required": False,
                    "members": ["bad"],
                }
            ],
            [],
        )
    with pytest.raises(RuntimeError):
        recon._enforce_allocation_invariants(
            [
                {
                    "allocation": None,
                    "ownership_confirmation_required": False,
                    "members": "bad",
                }
            ],
            [],
        )
    with pytest.raises(RuntimeError):
        recon._enforce_allocation_invariants(
            [],
            [
                {
                    "allocation": None,
                    "ownership_confirmation_required": True,
                    "classification": "EXTERNAL",
                    "is_external": True,
                }
            ],
        )  # noqa: SLF001
    assert recon._enforce_allocation_invariants([], []) is None  # noqa: SLF001


def test_cli_and_output_dir_and_missing_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tmp_path.chmod(0o700)
    trades, smartapi, contract = _three_source_docs()
    trades_path = tmp_path / "trades.json"
    trades_path.write_text(json.dumps(trades), encoding="utf-8")
    smart_path = tmp_path / "smartapi.json"
    smart_path.write_text(json.dumps(smartapi), encoding="utf-8")
    contract_path = tmp_path / "contract.json"
    contract_path.write_text(json.dumps(contract), encoding="utf-8")
    ledger_path = tmp_path / "ledger.json"
    ledger_path.write_text(json.dumps(_ledger_doc()), encoding="utf-8")
    args = [
        "--trades-report",
        str(trades_path),
        "--smartapi-trades-json",
        str(smart_path),
        "--contract-note-report",
        str(contract_path),
        "--ledger-report",
        str(ledger_path),
        "--account-label",
        "SYNTH_ACC",
    ]
    assert recon.main(args) == 0
    first = capsys.readouterr().out
    payload = json.loads(first)
    assert payload["status"] == "RECONCILED"
    assert payload["account_label"] == "SYNTH_ACC"
    assert str(tmp_path) not in first
    out_dir = tmp_path / "recon-out"
    assert recon.main([*args, "--output-dir", str(out_dir)]) == 0
    assert capsys.readouterr().out == ""
    files = list(out_dir.glob("reconciliation-*.json"))
    assert len(files) == 1
    assert stat.S_IMODE(files[0].stat().st_mode) == 0o600
    assert files[0].read_text(encoding="utf-8") == first
    assert recon.main([*args, "--output-dir", str(out_dir)]) == 0
    assert len(list(out_dir.glob("reconciliation-*.json"))) == 1
    assert recon.main(["--trades-report", str(tmp_path / "missing.json")]) == 2
    err = capsys.readouterr().err
    assert str(tmp_path) not in err
    assert json.loads(err)["code"] == "IO_ERROR"
    assert recon.main(["--account-label", "bad label"]) == 2
    assert json.loads(capsys.readouterr().err)["code"] == "INVALID_ARGUMENT"
    assert recon.main(["--unknown"]) == 2
    assert json.loads(capsys.readouterr().err)["code"] == "INVALID_ARGUMENT"
    report = recon.run_statement_reconciliation(
        trades_report_paths=[trades_path],
        smartapi_trades_json_paths=[smart_path],
        contract_note_report_paths=[contract_path],
        ledger_report_paths=[ledger_path],
    )
    assert report["status"] == "RECONCILED"
    written = recon.write_reconciliation_report(report, out_dir)
    assert written.exists()


def test_ledger_report_is_not_a_fill_counterparty_source() -> None:
    trades_only = recon.reconcile_statement_sources(trades_reports=[_trades_doc()])
    assert trades_only["status"] == "INSUFFICIENT_SOURCES"
    trades_and_ledger = recon.reconcile_statement_sources(
        trades_reports=[_trades_doc()],
        ledger_reports=[_ledger_doc()],
    )
    assert trades_and_ledger["status"] == "INSUFFICIENT_SOURCES"
    assert trades_and_ledger["matched_groups"] == []
    assert trades_and_ledger["counts"]["input_artifacts"] == 2
    assert trades_and_ledger["source_digests"] == [
        {"source_type": "ledger_report", "source_sha256": "d" * 64},
        {"source_type": "trades_report", "source_sha256": SOURCE_TRADES},
    ]


def test_trades_json_classification_consistency_rejects_tampered_rows() -> None:
    forged_cases: list[dict[str, Any]] = [
        {
            "exchange": "NFO",
            "segment": "FUTURES",
            "classification": "EQUITY_CASH_DELIVERY",
        },
        {
            "classification": "EXTERNAL",
            "managed_by": "EXTERNAL",
            "attribution": None,
        },
        {"order_type": "MIS"},
        {"product": "MIS"},
        {"is_external": True},
        {
            "classification": "EXTERNAL",
            "managed_by": "EXTERNAL",
            "attribution": None,
            "is_external": False,
        },
        {"product": 123},
        {"order_type": 123},
    ]
    smartapi_cnc = smartapi_section_document(
        records=[smartapi_trade_row(product_type="CNC")]
    )
    for overrides in forged_cases:
        with pytest.raises(PortfolioError) as exc:
            recon.reconcile_statement_sources(
                trades_reports=[_trades_doc(**overrides)],
                smartapi_trade_documents=[smartapi_cnc],
            )
        assert exc.value.code == "MALFORMED_RESPONSE"

    for overrides in (
        {
            "exchange": "NFO",
            "segment": "FUTURES",
            "classification": "EQUITY_CASH_DELIVERY",
        },
        {"order_type": "MIS"},
        {
            "classification": "EXTERNAL",
            "managed_by": "EXTERNAL",
            "attribution": None,
        },
    ):
        with pytest.raises(PortfolioError) as exc:
            recon.reconcile_statement_sources(trades_reports=[_trades_doc(**overrides)])
        assert exc.value.message == "trade classification is inconsistent"

    consistent = recon.reconcile_statement_sources(
        trades_reports=[_trades_doc(is_external=False)],
        smartapi_trade_documents=[smartapi_section_document()],
    )
    assert consistent["status"] == "RECONCILED"

    external_trades = _trades_doc(
        order_type="MIS",
        product="CNC",
        classification="EXTERNAL",
        managed_by="EXTERNAL",
        attribution=None,
        is_external=True,
    )
    reconciled = recon.reconcile_statement_sources(
        trades_reports=[external_trades],
        smartapi_trade_documents=[_smartapi_doc(product_type="MIS")],
    )
    assert reconciled["status"] == "RECONCILED"
    group = reconciled["matched_groups"][0]
    assert group["classification"] == "EXTERNAL"
    assert group["is_external"] is True
    assert group["mismatch_flags"] == []


def test_exchange_mismatch_flag_between_matched_members() -> None:
    external_trades = _trades_doc(
        exchange="NFO",
        segment="FUTURES",
        classification="EXTERNAL",
        managed_by="EXTERNAL",
        attribution=None,
    )
    report = recon.reconcile_statement_sources(
        trades_reports=[external_trades],
        smartapi_trade_documents=[_smartapi_doc()],
    )
    group = report["matched_groups"][0]
    assert "EXCHANGE_MISMATCH" in group["mismatch_flags"]
    assert "CLASSIFICATION_MISMATCH" in group["mismatch_flags"]
    assert group["cross_source_verified"] is False
    assert report["status"] == "MISMATCH_FOUND"

    isolated = recon.reconcile_statement_sources(
        trades_reports=[external_trades],
        smartapi_trade_documents=[
            smartapi_section_document(
                records=[smartapi_trade_row(exchange="BSE", product_type="DELIVERY")]
            )
        ],
    )
    isolated_group = isolated["matched_groups"][0]
    assert "EXCHANGE_MISMATCH" in isolated_group["mismatch_flags"]
    assert "CLASSIFICATION_MISMATCH" not in isolated_group["mismatch_flags"]
    assert isolated_group["cross_source_verified"] is False
    assert isolated["status"] == "MISMATCH_FOUND"


def test_contract_note_fill_bound_limit_and_limit_plus_one() -> None:
    fill = contract_fill()
    limit = recon.MAX_CONTRACT_NOTE_FILLS
    assert limit == 20_000
    validated = recon.validate_contract_note_report(
        contract_note_document(fills=[fill] * limit)
    )
    assert len(validated["fills"]) == limit
    with pytest.raises(PortfolioError) as exc:
        recon.validate_contract_note_report(
            contract_note_document(fills=[fill] * (limit + 1))
        )
    assert exc.value.code == "MALFORMED_RESPONSE"
