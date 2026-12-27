from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "check_rotation4_daily_review.py"
SESSION = "2026-12-24"
RECEIPT = "b" * 64


def _write_private(path: Path, value: object) -> Path:
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    path.chmod(0o600)
    return path


def _write_private_text(path: Path, value: str = "private readiness report\n") -> Path:
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.write_text(value)
    path.chmod(0o600)
    return path


def _cache_dir(tmp_path: Path) -> Path:
    path = (
        tmp_path
        / "cache"
        / "swing-trading-ai-assistant"
        / "tmp"
        / "rotation4-readiness"
    )
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    return path


def _cache_env(tmp_path: Path) -> dict[str, str]:
    return os.environ | {"XDG_CACHE_HOME": str(tmp_path / "cache")}


def _seal_report(report: dict[str, Any]) -> dict[str, Any]:
    body = {
        key: value
        for key, value in report.items()
        if key not in {"report_digest", "review_id", "status"}
    }
    digest = hashlib.sha256(
        json.dumps(
            body, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()
    report["report_digest"] = digest
    report["review_id"] = digest[:16]
    return report


def _run_cli(tmp_path: Path, *args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - trusted repository test script
        [sys.executable, str(SCRIPT), *[str(value) for value in args]],
        env=_cache_env(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )


def _base_report() -> dict[str, Any]:
    allocations = {}
    for key in ("0", "5", "10", "15"):
        allocations[key] = {
            "cash_paise": 23_750_000,
            "unsettled_cash_paise": 0,
            "reservations_paise": 0,
            "eligible_cash_paise": 23_750_000,
            "pending_sales": [],
            "active": key == "0",
        }
    return {
        "schema": "rotation4-readiness-report@v1",
        "review_id": "a" * 16,
        "status": "OWNER_ATTESTED_REVIEW",
        "assessment_status": "OWNER_ATTESTED_REVIEW",
        "blockers": [],
        "research_only": True,
        "live_trading_enabled": False,
        "manual_execution_only": True,
        "orders_submitted": 0,
        "recheck_performed": True,
        "ranking_session": SESSION,
        "ranking_receipt": RECEIPT,
        "market_state": "AFTER_CLOSE",
        "active_allocation": "0",
        "owner_attestation": {
            "applied": True,
            "cash_reserve_bps": 500,
            "reference": "synthetic-attestation",
            "attested_at": "2026-12-24T00:00:00+05:30",
            "digest": "c" * 64,
        },
        "warnings": [
            "OWNER_ATTESTED_FUNDS_MODE",
            "OWNER_ATTESTED_CASH_RESERVE_BPS:500",
        ],
        "cash": {
            "verified_cash": {
                "usable_paise": 95_000_000,
                "ceiling_paise": 100_000_000,
                "withdrawable_paise": 95_000_000,
                "headline_buying_power_paise": 100_000_000,
            },
            "settled_cash_paise": 95_000_000,
            "unsettled_cash_paise": 0,
            "broker_ceiling_paise": 100_000_000,
            "allocations": allocations,
        },
        "allocation_plan": {
            "allocation": "0",
            "rows": {
                "SYNONE": {
                    "action": "BUY",
                    "allocation": "0",
                    "planned_change": 3,
                    "symbol": "SYNONE",
                }
            },
        },
        "selective_sizing": {"targets": []},
        "simulation": {
            "mode": "SIMULATED_LEDGER_ONLY",
            "orders_submitted": 0,
            "orders_file": None,
            "status": "NOT_SUBMITTED_MANUAL_ONLY",
            "orders": [],
        },
        "holdings": [
            {
                "symbol": "SYNONE",
                "ownership": "STRATEGY",
                "held_shares": 1,
                "allocation": "0",
                "action": "BUY",
                "planned_change": 3,
            }
        ],
        "external_holdings": [
            {
                "lot_id": "external:1",
                "symbol": "SYNTWO",
                "shares": 5,
                "ownership": "EXTERNAL",
                "managed_by": "EXTERNAL",
                "action": "HOLD_EXTERNAL",
                "status": "EXTERNAL_MANAGED",
            }
        ],
        "external_gtts": [
            {
                "rule_id": "rule-1",
                "symbol": "SYNTWO",
                "side": "SELL",
                "quantity": 5,
                "status": "NEW",
                "managed_by": "EXTERNAL",
            }
        ],
        "gtt_reconciliation": {
            "blockers": [],
            "section_readable": True,
            "rules": [],
        },
        "unresolved_activity": {
            "has_unresolved": False,
            "ambiguous_fills": [],
            "unresolved_order_count": 0,
            "unresolved_gtt_count": 0,
            "pending_sale_count": 0,
            "unsettled_strategy_shares_total": 0,
        },
        "manual_entry_table": [
            {
                "allocation": "0",
                "symbol": "SYNONE",
                "action": "BUY",
                "side": "BUY",
                "quantity": 3,
            }
        ],
    }


def _report() -> dict[str, Any]:
    return _seal_report(_base_report())


def _file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "0" * 64


def _summary(report_path: Path, **overrides: object) -> dict[str, Any]:
    review_id = json.loads(report_path.read_text())["review_id"]
    text_path = report_path.with_suffix(".txt")
    summary: dict[str, Any] = {
        "status": "OWNER_ATTESTED_REVIEW",
        "review_id": review_id,
        "blockers": [],
        "recheck_performed": True,
        "ranking_session": SESSION,
        "market_state": "AFTER_CLOSE",
        "ledger_loaded": True,
        "record_status": None,
        "json": str(report_path),
        "text": str(text_path),
        "json_sha256": _file_sha(report_path),
        "text_sha256": _file_sha(text_path),
    }
    summary.update(overrides)
    return summary


def _seal(**overrides: object) -> dict[str, Any]:
    seal: dict[str, Any] = {
        "status": "RANKING_SEALED",
        "session": SESSION,
        "watchlist_digest": "a" * 64,
        "watchlist_receipt_digest": RECEIPT,
    }
    seal.update(overrides)
    return seal


def _text_for_report(report_doc: dict[str, Any]) -> str:
    lines = [
        f"Status: {report_doc.get('assessment_status')}  Review: {report_doc.get('review_id')}",
        f"Requested (IST): 2026-12-24T16:00:00+05:30  Ranking session: {report_doc.get('ranking_session')}",
        f"Ranking receipt: {report_doc.get('ranking_receipt')}",
        "",
        "## Manual Angel One entry table (active allocation)",
    ]
    manual = report_doc.get("manual_entry_table")
    if isinstance(manual, list) and manual:
        lines.append("Action | Symbol | Exchange | ISIN | Qty | Limit | Ref")
        lines.extend(
            f"{row.get('action')} | {row.get('symbol')} | NSE | - | "
            f"{row.get('quantity')} | - | -"
            for row in manual
            if isinstance(row, dict)
        )
    else:
        lines.append(
            "No verified manual entry rows (blocked, no change, or manual-only review)."
        )
    return "\n".join(lines) + "\n"


def _run(
    tmp_path: Path,
    summary: object,
    report: object | None = None,
    seal: object | None = None,
) -> tuple[subprocess.CompletedProcess[str], Path, Path, Path]:
    report_doc = _report() if report is None else report
    report_path = _cache_dir(tmp_path) / "rotation4_review.json"
    _write_private(report_path, report_doc)
    if isinstance(report_doc, dict):
        _write_private_text(
            report_path.with_suffix(".txt"), _text_for_report(report_doc)
        )
    summary_doc = _summary(report_path) if summary == {} else summary
    summary_path = _write_private(
        tmp_path / "rotation4-review-summary.json", summary_doc
    )
    seal_path = _write_private(
        tmp_path / "rotation4-ranking.json", _seal() if seal is None else seal
    )
    result = _run_cli(
        tmp_path,
        "--summary",
        summary_path,
        "--seal-summary",
        seal_path,
        "--expected-session",
        SESSION,
    )
    return result, summary_path, report_path, seal_path


def _mutate_report(mutator) -> dict[str, Any]:
    report = copy.deepcopy(_base_report())
    mutator(report)
    return _seal_report(report)


def _mutate_summary(mutator, report_path: Path) -> dict[str, Any]:
    summary = _summary(report_path)
    mutator(summary)
    return summary


def test_valid_owner_attested_report_is_verified_with_sanitized_stdout(
    tmp_path: Path,
) -> None:
    result, *_ = _run(tmp_path, {})

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload == {
        "status": "VERIFIED",
        "review_id": _report()["review_id"],
        "assessment_status": "OWNER_ATTESTED_REVIEW",
        "ranking_session": SESSION,
        "market_state": "AFTER_CLOSE",
    }
    assert result.stderr == ""
    assert "95000000" not in result.stdout
    assert "SYNONE" not in result.stdout
    assert str(tmp_path) not in result.stdout


def test_empty_manual_entry_table_is_allowed(tmp_path: Path) -> None:
    def clear_actions(report: dict[str, Any]) -> None:
        report["manual_entry_table"] = []
        report["allocation_plan"]["rows"]["SYNONE"].update(
            action="NO_ACTION", planned_change=0
        )
        report["holdings"][0].update(action="NO_ACTION", planned_change=0)

    report = _mutate_report(clear_actions)
    result, *_ = _run(tmp_path, {}, report)
    assert result.returncode == 0, result.stderr


def _cache_report(
    tmp_path: Path, report_doc: dict[str, Any] | None = None
) -> tuple[Path, Path]:
    report_path = _cache_dir(tmp_path) / "rotation4_review.json"
    document = _report() if report_doc is None else report_doc
    _write_private(report_path, document)
    text_path = _write_private_text(
        report_path.with_suffix(".txt"), _text_for_report(document)
    )
    return report_path, text_path


def test_seal_summary_is_optional_but_checked_when_present(tmp_path: Path) -> None:
    report_path, _ = _cache_report(tmp_path)
    summary_path = _write_private(tmp_path / "summary.json", _summary(report_path))
    result = _run_cli(
        tmp_path, "--summary", summary_path, "--expected-session", SESSION
    )
    assert result.returncode == 0, result.stderr

    seal_path = _write_private(tmp_path / "seal.json", _seal())
    mismatch = _run_cli(
        tmp_path,
        "--summary",
        summary_path,
        "--seal-summary",
        seal_path,
        "--expected-session",
        SESSION,
    )
    assert mismatch.returncode == 0, mismatch.stderr


@pytest.mark.parametrize(
    ("summary_case", "code"),
    [
        ({"status": "BLOCKED"}, "SUMMARY_STATUS_INVALID"),
        ({"ledger_loaded": False}, "SUMMARY_LEDGER_NOT_LOADED"),
        ({"recheck_performed": False}, "SUMMARY_RECHECK_MISSING"),
        ({"record_status": "REVIEW_RECORDED"}, "SUMMARY_RECORD_MUTATED"),
        ({"blockers": ["X"]}, "SUMMARY_BLOCKERS_PRESENT"),
        ({"ranking_session": "2026-12-23"}, "SESSION_MISMATCH"),
        ({"market_state": "OPEN"}, "MARKET_STATE_INVALID"),
        ({"review_id": ""}, "SUMMARY_INVALID"),
        ({"json": None}, "SUMMARY_INVALID"),
        ({"text": None}, "SUMMARY_INVALID"),
        ({"json_sha256": "short"}, "SUMMARY_INVALID"),
        ({"text_sha256": "0" * 63}, "SUMMARY_INVALID"),
    ],
)
def test_summary_rejections_are_sanitized(
    tmp_path: Path, summary_case: dict[str, object], code: str
) -> None:
    report_path, _ = _cache_report(tmp_path)
    summary = _summary(report_path)
    summary.update(summary_case)
    result, *_ = _run(tmp_path, summary)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {"status": "REJECTED", "error": code}
    assert result.stderr == ""


@pytest.mark.parametrize(
    ("mutator", "code"),
    [
        (lambda r: r.update(schema="wrong@v1"), "REPORT_SCHEMA_INVALID"),
        (lambda r: r.update(status="BLOCKED"), "REPORT_STATUS_INVALID"),
        (
            lambda r: r.update(assessment_status="VERIFIED_REVIEW"),
            "REPORT_STATUS_INVALID",
        ),
        (lambda r: r.update(blockers=["SOME_BLOCKER"]), "REPORT_BLOCKERS_PRESENT"),
        (lambda r: r.update(research_only=False), "REPORT_SAFETY_FLAG_INVALID"),
        (lambda r: r.update(live_trading_enabled=True), "REPORT_SAFETY_FLAG_INVALID"),
        (lambda r: r.update(manual_execution_only=False), "REPORT_SAFETY_FLAG_INVALID"),
        (lambda r: r.update(orders_submitted=1), "REPORT_SAFETY_FLAG_INVALID"),
        (lambda r: r.update(orders_submitted=False), "REPORT_SAFETY_FLAG_INVALID"),
        (lambda r: r.update(recheck_performed=False), "REPORT_RECHECK_MISSING"),
        (lambda r: r.update(ranking_session="2026-12-23"), "SESSION_MISMATCH"),
        (lambda r: r.update(market_state="OPEN"), "MARKET_STATE_INVALID"),
        (lambda r: r.update(allocation_plan=None), "REPORT_PLAN_MISSING"),
        (lambda r: r.update(allocation_plan={}), "REPORT_PLAN_MISSING"),
        (lambda r: r.update(selective_sizing=None), "REPORT_PLAN_MISSING"),
        (lambda r: r.update(selective_sizing={}), "REPORT_PLAN_MISSING"),
        (
            lambda r: r["simulation"].update(status="SUBMITTED"),
            "REPORT_SIMULATION_INVALID",
        ),
        (
            lambda r: r["simulation"].update(orders_submitted=1),
            "REPORT_SIMULATION_INVALID",
        ),
        (
            lambda r: r["simulation"].update(orders_submitted=False),
            "REPORT_SIMULATION_INVALID",
        ),
        (
            lambda r: r["simulation"].update(orders_file="/private/orders.json"),
            "REPORT_SIMULATION_INVALID",
        ),
        (
            lambda r: r["simulation"].update(mode="LIVE"),
            "REPORT_SIMULATION_INVALID",
        ),
        (
            lambda r: r.update(owner_attestation=None),
            "OWNER_ATTESTATION_INVALID",
        ),
        (
            lambda r: r["owner_attestation"].update(applied=False),
            "OWNER_ATTESTATION_INVALID",
        ),
        (
            lambda r: r["owner_attestation"].update(cash_reserve_bps=True),
            "OWNER_ATTESTATION_INVALID",
        ),
        (
            lambda r: r["owner_attestation"].update(cash_reserve_bps=10000),
            "OWNER_ATTESTATION_INVALID",
        ),
        (
            lambda r: r["owner_attestation"].update(cash_reserve_bps=600),
            "OWNER_ATTESTATION_WARNING_MISSING",
        ),
        (
            lambda r: r.update(warnings=["OWNER_ATTESTED_CASH_RESERVE_BPS:500"]),
            "OWNER_ATTESTATION_WARNING_MISSING",
        ),
        (
            lambda r: r.update(warnings=["OWNER_ATTESTED_FUNDS_MODE"]),
            "OWNER_ATTESTATION_WARNING_MISSING",
        ),
        (
            lambda r: r["cash"]["verified_cash"].update(usable_paise=90_000_000),
            "RESERVE_ARITHMETIC_MISMATCH",
        ),
        (
            lambda r: r["cash"]["verified_cash"].update(withdrawable_paise=94_000_000),
            "CASH_INVALID",
        ),
        (
            lambda r: r["cash"]["verified_cash"].update(ceiling_paise=99_000_000),
            "CASH_INVALID",
        ),
        (
            lambda r: r["cash"].update(settled_cash_paise=94_000_000),
            "SETTLED_CASH_MISMATCH",
        ),
        (
            lambda r: r["cash"].update(broker_ceiling_paise=99_000_000),
            "CASH_INVALID",
        ),
        (
            lambda r: r["cash"]["allocations"].pop("15"),
            "ALLOCATION_INVALID",
        ),
        (
            lambda r: r["cash"]["allocations"]["0"].update(cash_paise=23_740_000),
            "ALLOCATION_INVALID",
        ),
        (
            lambda r: r["cash"]["allocations"]["0"].update(eligible_cash_paise=1),
            "ALLOCATION_INVALID",
        ),
        (
            lambda r: r["cash"]["allocations"]["0"].update(
                reservations_paise=23_760_000
            ),
            "ALLOCATION_INVALID",
        ),
        (
            lambda r: r["cash"]["allocations"]["0"].update(active=False),
            "ALLOCATION_INVALID",
        ),
        (
            lambda r: r["cash"]["allocations"]["5"].update(active=True),
            "ALLOCATION_INVALID",
        ),
        (
            lambda r: r.update(active_allocation="5"),
            "ALLOCATION_INVALID",
        ),
        (
            lambda r: r["cash"]["allocations"]["0"].update(unsettled_cash_paise=1),
            "ALLOCATION_INVALID",
        ),
        (
            lambda r: r["holdings"][0].update(ownership="EXTERNAL"),
            "CUSTODY_INVALID",
        ),
        (
            lambda r: r["holdings"][0].pop("symbol"),
            "CUSTODY_INVALID",
        ),
        (
            lambda r: r["external_holdings"][0].update(managed_by="STRATEGY"),
            "CUSTODY_INVALID",
        ),
        (
            lambda r: r["external_holdings"][0].update(action="TRADE"),
            "CUSTODY_INVALID",
        ),
        (
            lambda r: r["external_holdings"][0].update(ownership="STRATEGY"),
            "CUSTODY_INVALID",
        ),
        (
            lambda r: r["external_holdings"][0].update(status="VERIFIED"),
            "CUSTODY_INVALID",
        ),
        (
            lambda r: r["external_holdings"][0].update(shares=0),
            "CUSTODY_INVALID",
        ),
        (
            lambda r: r["external_gtts"][0].update(managed_by="STRATEGY"),
            "CUSTODY_INVALID",
        ),
        (
            lambda r: r["external_gtts"][0].update(quantity=True),
            "CUSTODY_INVALID",
        ),
        (
            lambda r: r["unresolved_activity"].update(has_unresolved=True),
            "UNRESOLVED_ACTIVITY",
        ),
        (
            lambda r: r["manual_entry_table"][0].update(allocation="5"),
            "MANUAL_ROW_INVALID",
        ),
        (
            lambda r: r["manual_entry_table"][0].update(quantity=0),
            "MANUAL_ROW_INVALID",
        ),
        (
            lambda r: r["manual_entry_table"][0].update(action="HOLD"),
            "MANUAL_ROW_INVALID",
        ),
        (
            lambda r: r["manual_entry_table"][0].update(side="SELL"),
            "MANUAL_ROW_INVALID",
        ),
        (
            lambda r: r["manual_entry_table"][0].update(quantity=True),
            "MANUAL_ROW_INVALID",
        ),
        (
            lambda r: r["allocation_plan"].update(allocation="5"),
            "ALLOCATION_INVALID",
        ),
        (
            lambda r: r["allocation_plan"]["rows"]["SYNONE"].update(planned_change=4),
            "MANUAL_ROW_INVALID",
        ),
        (
            lambda r: r["allocation_plan"]["rows"]["SYNONE"].update(allocation="5"),
            "ALLOCATION_INVALID",
        ),
        (
            lambda r: r["holdings"][0].update(action="SELL"),
            "MANUAL_ROW_INVALID",
        ),
        (
            lambda r: r["holdings"][0].update(planned_change=4),
            "MANUAL_ROW_INVALID",
        ),
        (
            lambda r: r["holdings"][0].pop("allocation"),
            "MANUAL_ROW_INVALID",
        ),
        (
            lambda r: r["manual_entry_table"].append(
                {
                    "allocation": "0",
                    "symbol": "SYNTWO",
                    "action": "BUY",
                    "side": "BUY",
                    "quantity": 1,
                }
            ),
            "MANUAL_ROW_INVALID",
        ),
        (
            lambda r: r["manual_entry_table"].append(
                {
                    "allocation": "0",
                    "symbol": "SYNONE",
                    "action": "BUY",
                    "side": "BUY",
                    "quantity": 3,
                }
            ),
            "MANUAL_ROW_INVALID",
        ),
        (
            lambda r: r["allocation_plan"]["rows"].update(
                {
                    "SYNTHREE": {
                        "action": "BUY",
                        "allocation": "0",
                        "planned_change": 2,
                        "symbol": "SYNTHREE",
                    }
                }
            ),
            "MANUAL_ROW_INVALID",
        ),
    ],
)
def test_report_rejections_are_sanitized(tmp_path: Path, mutator, code: str) -> None:
    result, *_ = _run(tmp_path, {}, _mutate_report(mutator))
    assert result.returncode == 3, result.stdout
    payload = json.loads(result.stdout)
    assert payload == {"status": "REJECTED", "error": code}
    assert "95000000" not in result.stdout
    assert "SYNONE" not in result.stdout


@pytest.mark.parametrize(
    ("seal_case", "code"),
    [
        ({"status": "BLOCKED"}, "SEAL_STATUS_INVALID"),
        ({"session": "2026-12-23"}, "SESSION_MISMATCH"),
        ({"watchlist_digest": "short"}, "SEAL_DIGEST_INVALID"),
        ({"watchlist_receipt_digest": "0" * 64}, "REPORT_RECEIPT_MISMATCH"),
    ],
)
def test_seal_rejections(
    tmp_path: Path, seal_case: dict[str, object], code: str
) -> None:
    seal = _seal()
    seal.update(seal_case)
    result, *_ = _run(tmp_path, {}, seal=seal)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {"status": "REJECTED", "error": code}


def test_report_receipt_must_be_hex64(tmp_path: Path) -> None:
    report = _mutate_report(lambda value: value.update(ranking_receipt="short"))
    result, *_ = _run(tmp_path, {}, report)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "RANKING_RECEIPT_INVALID",
    }


def test_report_digest_tamper_is_rejected(tmp_path: Path) -> None:
    report = _report()
    report["warnings"] = [*report["warnings"], "APPENDED_AFTER_SEAL"]
    result, *_ = _run(tmp_path, {}, report)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_DIGEST_MISMATCH",
    }


def test_report_and_summary_review_id_are_bound(tmp_path: Path) -> None:
    report = _report()
    report["review_id"] = "0" * 16
    result, *_ = _run(tmp_path, {}, report)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_REVIEW_ID_MISMATCH",
    }

    report_path, _ = _cache_report(tmp_path)
    summary = _summary(report_path, review_id="0" * 16)
    result, *_ = _run(tmp_path, summary)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_REVIEW_ID_MISMATCH",
    }


def test_report_and_text_must_be_inside_private_cache(tmp_path: Path) -> None:
    outside_report = _write_private(tmp_path / "rotation4_review.json", _report())
    outside_text = _write_private_text(tmp_path / "rotation4_review.txt")
    summary = _write_private(
        tmp_path / "summary-outside.json",
        _summary(outside_report, text=str(outside_text)),
    )
    result = _run_cli(tmp_path, "--summary", summary, "--expected-session", SESSION)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_OUTSIDE_CACHE",
    }

    report_path, text_path = _cache_report(tmp_path)
    missing_text = tmp_path / "missing.txt"
    summary = _write_private(
        tmp_path / "summary-text.json",
        _summary(report_path, text=str(missing_text)),
    )
    result = _run_cli(tmp_path, "--summary", summary, "--expected-session", SESSION)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "SUMMARY_TEXT_UNSAFE",
    }

    text_path.chmod(0o644)
    summary = _write_private(tmp_path / "summary-text-mode.json", _summary(report_path))
    result = _run_cli(tmp_path, "--summary", summary, "--expected-session", SESSION)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "SUMMARY_TEXT_UNSAFE",
    }


def test_unsafe_summary_and_report_modes_and_symlinks_are_rejected(
    tmp_path: Path,
) -> None:
    report_path, _ = _cache_report(tmp_path)
    summary_path = _write_private(tmp_path / "summary.json", _summary(report_path))
    summary_path.chmod(0o644)
    result = _run_cli(
        tmp_path, "--summary", summary_path, "--expected-session", SESSION
    )
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "SUMMARY_UNSAFE",
    }

    summary_path.chmod(0o600)
    report_path.chmod(0o644)
    result = _run_cli(
        tmp_path, "--summary", summary_path, "--expected-session", SESSION
    )
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_UNSAFE",
    }

    report_path.chmod(0o600)
    link = _cache_dir(tmp_path) / "report-link.json"
    link.symlink_to(report_path)
    linked_summary = _write_private(
        tmp_path / "summary-link.json", _summary(report_path, json=str(link))
    )
    result = _run_cli(
        tmp_path, "--summary", linked_summary, "--expected-session", SESSION
    )
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_UNSAFE",
    }


def test_malformed_duplicate_and_nan_json_are_sanitized(tmp_path: Path) -> None:
    report_path, text_path = _cache_report(tmp_path)
    summary_path = _write_private(tmp_path / "summary.json", _summary(report_path))
    summary_path.write_text("{not json")
    summary_path.chmod(0o600)
    result = _run_cli(
        tmp_path, "--summary", summary_path, "--expected-session", SESSION
    )
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "SUMMARY_INVALID",
    }

    summary_path.write_text(
        '{"status":"OWNER_ATTESTED_REVIEW","status":"OWNER_ATTESTED_REVIEW"}'
    )
    summary_path.chmod(0o600)
    result = _run_cli(
        tmp_path, "--summary", summary_path, "--expected-session", SESSION
    )
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "SUMMARY_INVALID",
    }

    report_path.write_text("{not json")
    report_path.chmod(0o600)
    summary_path = _write_private(
        tmp_path / "summary2.json", _summary_from(report_path)
    )
    result = _run_cli(
        tmp_path, "--summary", summary_path, "--expected-session", SESSION
    )
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_INVALID",
    }

    nan_text = json.dumps(_report(), indent=2, sort_keys=True)
    nan_text = nan_text.replace('"cash": {', '"cash": NaN, "x": {', 1)
    report_path.write_text(nan_text)
    report_path.chmod(0o600)
    summary_path = _write_private(
        tmp_path / "summary3.json", _summary_from(report_path)
    )
    result = _run_cli(
        tmp_path, "--summary", summary_path, "--expected-session", SESSION
    )
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_INVALID",
    }

    missing = _run_cli(
        tmp_path,
        "--summary",
        tmp_path / "absent.json",
        "--expected-session",
        SESSION,
    )
    assert missing.returncode == 3
    assert json.loads(missing.stdout) == {
        "status": "REJECTED",
        "error": "SUMMARY_UNSAFE",
    }


def _summary_from(report_path: Path) -> dict[str, Any]:
    review_id = "0" * 16
    if report_path.exists():
        try:
            review_id = json.loads(report_path.read_text())["review_id"]
        except (KeyError, ValueError):
            review_id = "0" * 16
    text_path = report_path.with_suffix(".txt")
    return {
        "status": "OWNER_ATTESTED_REVIEW",
        "review_id": review_id,
        "blockers": [],
        "recheck_performed": True,
        "ranking_session": SESSION,
        "market_state": "AFTER_CLOSE",
        "ledger_loaded": True,
        "record_status": None,
        "json": str(report_path),
        "text": str(text_path),
        "json_sha256": _file_sha(report_path),
        "text_sha256": _file_sha(text_path),
    }


def test_hardlink_is_rejected(tmp_path: Path) -> None:
    report_path, _ = _cache_report(tmp_path)
    summary_path = _write_private(tmp_path / "summary.json", _summary(report_path))
    hardlink = tmp_path / "summary-hard.json"
    os.link(summary_path, hardlink)
    result = _run_cli(tmp_path, "--summary", hardlink, "--expected-session", SESSION)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "SUMMARY_UNSAFE",
    }


def test_scheduled_readiness_module_imports_with_runner_pythonpath() -> None:
    repo = Path(__file__).parents[1]
    env = os.environ | {
        "PYTHONPATH": f"{repo}:{repo / 'research' / 'rotation_challenger'}:{repo / 'src'}"
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [
            sys.executable,
            "-B",
            "-m",
            "research.rotation_challenger.rotation4_readiness",
            "--help",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "opening-proposal" in result.stdout
    assert "review" in result.stdout


def _gtt_limited_report():
    report = _base_report()
    report["gtt_reconciliation"] = {
        "blockers": [],
        "section_readable": False,
        "rules": [
            {
                "classification": "BROKER_SECTION_UNVERIFIED",
                "broker_status": "NEW",
                "child_order_id": None,
            }
            for _ in range(6)
        ],
    }
    report["unresolved_activity"] = {
        "has_unresolved": True,
        "ambiguous_fills": [],
        "unresolved_order_count": 0,
        "unresolved_gtt_count": 6,
        "pending_sale_count": 0,
        "unsettled_strategy_shares_total": 0,
    }
    report["warnings"] = [
        *report["warnings"],
        "OWNER_ATTESTED_GTT_CONFIRMATIONS:1",
    ]
    return _seal_report(report)


def test_owner_attested_gtt_section_limitation_is_allowed(tmp_path: Path) -> None:
    result, *_ = _run(tmp_path, {}, _gtt_limited_report())
    assert result.returncode == 0, result.stdout
    assert json.loads(result.stdout)["status"] == "VERIFIED"


@pytest.mark.parametrize(
    ("mutator", "code"),
    [
        (
            lambda r: r["unresolved_activity"].update(unresolved_order_count=1),
            "UNRESOLVED_ACTIVITY",
        ),
        (
            lambda r: r["unresolved_activity"].update(ambiguous_fills=[{"x": 1}]),
            "UNRESOLVED_ACTIVITY",
        ),
        (
            lambda r: r["unresolved_activity"].update(pending_sale_count=1),
            "UNRESOLVED_ACTIVITY",
        ),
        (
            lambda r: r["unresolved_activity"].update(
                unsettled_strategy_shares_total=1
            ),
            "UNRESOLVED_ACTIVITY",
        ),
        (
            lambda r: r["unresolved_activity"].update(unresolved_gtt_count=1),
            "UNRESOLVED_ACTIVITY",
        ),
        (
            lambda r: r["unresolved_activity"].update(has_unresolved=False),
            "UNRESOLVED_ACTIVITY",
        ),
        (
            lambda r: r["unresolved_activity"].update(unresolved_order_count=False),
            "UNRESOLVED_ACTIVITY",
        ),
        (
            lambda r: r["gtt_reconciliation"].update(blockers=["GTT_STATUS_UNKNOWN"]),
            "CUSTODY_INVALID",
        ),
        (
            lambda r: r["gtt_reconciliation"].update(section_readable=True),
            "UNRESOLVED_ACTIVITY",
        ),
        (
            lambda r: r["gtt_reconciliation"]["rules"][0].update(
                classification="UNVERIFIED_STATUS"
            ),
            "UNRESOLVED_ACTIVITY",
        ),
        (
            lambda r: r.update(
                warnings=[
                    item
                    for item in r["warnings"]
                    if not item.startswith("OWNER_ATTESTED_GTT_CONFIRMATIONS:")
                ]
            ),
            "UNRESOLVED_ACTIVITY",
        ),
        (
            lambda r: r.update(
                warnings=[
                    "OWNER_ATTESTED_GTT_CONFIRMATIONS:0"
                    if item.startswith("OWNER_ATTESTED_GTT_CONFIRMATIONS:")
                    else item
                    for item in r["warnings"]
                ]
            ),
            "UNRESOLVED_ACTIVITY",
        ),
        (
            lambda r: (
                r["gtt_reconciliation"]["rules"][0].update(classification="MATCHED"),
                r["unresolved_activity"].update(unresolved_gtt_count=5),
            ),
            "UNRESOLVED_ACTIVITY",
        ),
    ],
)
def test_gtt_and_unresolved_rejections(tmp_path: Path, mutator, code: str) -> None:
    report = _gtt_limited_report()
    mutator(report)
    _seal_report(report)
    result, *_ = _run(tmp_path, {}, report)
    assert result.returncode == 3, result.stdout
    assert json.loads(result.stdout) == {"status": "REJECTED", "error": code}


def test_text_report_must_be_the_report_sibling(tmp_path: Path) -> None:
    report_path, _ = _cache_report(tmp_path)
    other_text = _write_private_text(_cache_dir(tmp_path) / "other.txt")
    summary = _summary(report_path, text=str(other_text))
    result, *_ = _run(tmp_path, summary)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_TEXT_MISMATCH",
    }


@pytest.mark.parametrize(
    ("mutator", "code"),
    [
        (
            lambda r: r["cash"]["verified_cash"].update(
                withdrawable_paise=95_000_000.0
            ),
            "CASH_INVALID",
        ),
        (
            lambda r: r["cash"].update(settled_cash_paise=95_000_000.0),
            "SETTLED_CASH_MISMATCH",
        ),
        (
            lambda r: r["cash"].update(broker_ceiling_paise=100_000_000.0),
            "CASH_INVALID",
        ),
        (
            lambda r: r["cash"].update(unsettled_cash_paise=False),
            "CASH_INVALID",
        ),
        (
            lambda r: r["cash"].update(unsettled_cash_paise=0.0),
            "CASH_INVALID",
        ),
        (
            lambda r: r["cash"]["allocations"]["0"].update(cash_paise=23_750_000.0),
            "ALLOCATION_INVALID",
        ),
    ],
)
def test_strict_numeric_types_are_enforced(tmp_path: Path, mutator, code: str) -> None:
    result, *_ = _run(tmp_path, {}, _mutate_report(mutator))
    assert result.returncode == 3, result.stdout
    assert json.loads(result.stdout) == {"status": "REJECTED", "error": code}


def test_non_finite_json_number_is_rejected(tmp_path: Path) -> None:
    report_path, _ = _cache_report(tmp_path)
    text = json.dumps(_report(), indent=2, sort_keys=True)
    text = text.replace('"cash_paise": 23750000', '"cash_paise": 1e9999', 1)
    report_path.write_text(text)
    report_path.chmod(0o600)
    summary = _write_private(tmp_path / "summary.json", _summary_from(report_path))
    result = _run_cli(tmp_path, "--summary", summary, "--expected-session", SESSION)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_INVALID",
    }


def test_text_report_content_must_match_validated_report(tmp_path: Path) -> None:
    report_path, text_path = _cache_report(tmp_path)
    text_path.write_text("Status: BLOCKED  Review: different\n")
    text_path.chmod(0o600)
    summary = _write_private(tmp_path / "summary.json", _summary(report_path))
    result = _run_cli(tmp_path, "--summary", summary, "--expected-session", SESSION)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_TEXT_MISMATCH",
    }


def test_pinned_report_and_text_file_digests_are_enforced(tmp_path: Path) -> None:
    report_path, text_path = _cache_report(tmp_path)
    summary = _write_private(tmp_path / "summary.json", _summary(report_path))
    report_path.write_text(report_path.read_text() + " \n")
    report_path.chmod(0o600)
    result = _run_cli(tmp_path, "--summary", summary, "--expected-session", SESSION)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_FILE_DIGEST_MISMATCH",
    }

    report_path, text_path = _cache_report(tmp_path)
    summary = _write_private(tmp_path / "summary2.json", _summary(report_path))
    text_path.write_text(text_path.read_text() + " ")
    text_path.chmod(0o600)
    result = _run_cli(tmp_path, "--summary", summary, "--expected-session", SESSION)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_TEXT_MISMATCH",
    }


def test_manual_entry_text_rows_are_bound_to_report(tmp_path: Path) -> None:
    report_path, text_path = _cache_report(tmp_path)
    report_doc = json.loads(report_path.read_text())
    text_path.write_text(_text_for_report(report_doc).replace(" | 3 |", " | 9 |", 1))
    text_path.chmod(0o600)
    summary_doc = _summary(report_path)
    summary_doc["text_sha256"] = _file_sha(text_path)
    summary = _write_private(tmp_path / "summary-updated.json", summary_doc)
    result = _run_cli(tmp_path, "--summary", summary, "--expected-session", SESSION)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_TEXT_MISMATCH",
    }


def test_cache_path_with_dotdot_is_rejected(tmp_path: Path) -> None:
    report_path, _ = _cache_report(tmp_path)
    summary_doc = _summary(report_path)
    cache_tmp = tmp_path / "cache" / "swing-trading-ai-assistant" / "tmp"
    outside = tmp_path / "outside"
    outside.mkdir()
    (cache_tmp / "link").symlink_to(outside, target_is_directory=True)
    summary_doc["json"] = str(cache_tmp / "link" / ".." / "rotation4_review.json")
    summary = _write_private(tmp_path / "summary-dotdot.json", summary_doc)
    result = _run_cli(tmp_path, "--summary", summary, "--expected-session", SESSION)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_OUTSIDE_CACHE",
    }


def test_overdrawn_sell_gtt_is_unresolved(tmp_path: Path) -> None:
    report = _base_report()
    report["gtt_reconciliation"] = {
        "blockers": [],
        "section_readable": True,
        "rules": [
            {
                "classification": "MATCHED",
                "broker_status": "NEW",
                "child_order_id": None,
                "side": "SELL",
                "symbol": "SYNONE",
            }
        ],
        "locked_sell_shares_by_symbol": {"SYNONE": 5},
        "external_shares_by_symbol": {"SYNONE": 0},
    }
    report["unresolved_activity"] = {
        "has_unresolved": False,
        "ambiguous_fills": [],
        "unresolved_order_count": 0,
        "unresolved_gtt_count": 0,
        "pending_sale_count": 0,
        "unsettled_strategy_shares_total": 0,
    }
    result, *_ = _run(tmp_path, {}, _seal_report(report))
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "UNRESOLVED_ACTIVITY",
    }


def test_cache_path_with_raw_dot_component_is_rejected(tmp_path: Path) -> None:
    report_path, _ = _cache_report(tmp_path)
    summary_doc = _summary(report_path)
    summary_doc["json"] = f"{report_path.parent}/./{report_path.name}"
    summary = _write_private(tmp_path / "summary-dot.json", summary_doc)
    result = _run_cli(tmp_path, "--summary", summary, "--expected-session", SESSION)
    assert result.returncode == 3
    assert json.loads(result.stdout) == {
        "status": "REJECTED",
        "error": "REPORT_OUTSIDE_CACHE",
    }
