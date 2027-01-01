"""Synthetic-only tests for contract-note store and Stage 4/CLI integration."""

from __future__ import annotations

import ast
import csv
import io
import json
import os
import stat
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from contract_note_test_helpers import (
    CANARY_SUBJECT,
    FIXTURE_VALUE,
    FIXTURE_VALUE_ALT,
    TEST_EMAIL_ENV_NAME,
    TEST_EMAIL_PDF_ENV_NAME,
    TEST_ENV_NAME,
    build_contract_pdf,
    build_eml,
    canned_lines,
    install_socket_guard,
    trade_row,
)

from swing_trading_ai_assistant.portfolio import (
    angel_one_contract_note_pdf as pdf_mod,
)
from swing_trading_ai_assistant.portfolio import (
    angel_one_trades_xlsx as trades_xlsx,
)
from swing_trading_ai_assistant.portfolio import cli as cli_module
from swing_trading_ai_assistant.portfolio import (
    contract_note_ingestion as ingest,
)
from swing_trading_ai_assistant.portfolio import (
    statement_common as common,
)
from swing_trading_ai_assistant.portfolio import (
    statement_reconciliation as recon,
)
from swing_trading_ai_assistant.portfolio.errors import PortfolioError

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _block_real_sockets(monkeypatch: pytest.MonkeyPatch) -> None:
    install_socket_guard(monkeypatch)


def _expect_error(func: Any, *args: Any, **kwargs: Any) -> PortfolioError:
    with pytest.raises(PortfolioError) as exc_info:
        func(*args, **kwargs)
    return exc_info.value


def _trades_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "Scrip/Contract": "ALPHA",
        "Buy/Sell": "BUY",
        "Buy Price": "1500.00",
        "Quantity": 10,
        "Brokerage": "20.00",
        "GST": "3.60",
        "STT": "10.00",
        "Order Type": "LIMIT",
        "Segment": "CAPITAL",
        "Exchange": "NSE",
        "Order ID": "ORD1",
        "Trade ID": "TRD1",
        "Date": "2026-12-18",
    }
    row.update(overrides)
    return row


def _trades_report(rows: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    header = list(trades_xlsx.REQUIRED_COLUMNS)
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(header)
    for row in rows if rows is not None else [_trades_row()]:
        writer.writerow([row.get(column, "") for column in header])
    payload = stream.getvalue().encode("utf-8")
    return trades_xlsx.parse_trades_report(payload, source_format="csv")


def _base_pdf_lines() -> list[str]:
    return canned_lines(
        trade_lines=[
            trade_row(
                symbol="ALPHA-EQ",
                trade_id="TRD1",
                order_id="ORD1",
                quantity="10",
                price="1500.00",
            )
        ]
    )


def _base_pdf_report(lines: list[str] | None = None) -> dict[str, Any]:
    raw = build_contract_pdf(lines=lines or _base_pdf_lines())
    return pdf_mod.parse_contract_note_pdf(raw)


def _base_ingestion_doc(lines: list[str] | None = None) -> dict[str, Any]:
    raw = build_contract_pdf(lines=lines or _base_pdf_lines())
    return ingest.ingest_contract_note_pdfs([raw])


def test_store_contract_note_reports_idempotent_private_and_safe(
    tmp_path: Path,
) -> None:
    report = _base_pdf_report()
    source_sha = report["source_sha256"]
    filename = f"contract-note-{source_sha}.json"
    store_dir = tmp_path / "store"
    names = ingest.store_contract_note_reports([report], store_dir)
    assert names == [filename]
    assert stat.S_IMODE(store_dir.stat().st_mode) == 0o700
    target = store_dir / filename
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert target.read_text(encoding="utf-8") == common.canonical_json(report)
    before_stat = target.stat()
    assert ingest.store_contract_note_reports([report], store_dir) == [filename]
    after_stat = target.stat()
    assert after_stat.st_ino == before_stat.st_ino
    assert after_stat.st_mtime_ns == before_stat.st_mtime_ns
    assert stat.S_IMODE(after_stat.st_mode) == 0o600
    assert ingest.store_contract_note_reports([], store_dir) == []

    invalid_dir = tmp_path / "invalid-store"
    exc = _expect_error(
        ingest.store_contract_note_reports, [{"schema": "bad"}], invalid_dir
    )
    assert exc.code == "UNSUPPORTED_SCHEMA"
    assert not invalid_dir.exists()

    victim = tmp_path / "victim.txt"
    victim.write_text("victim\n", encoding="utf-8")
    victim.chmod(0o600)
    victim_before = victim.read_bytes()
    symlink_dir = tmp_path / "symlink-store"
    symlink_dir.mkdir(mode=0o700)
    symlink_dir.chmod(0o700)
    link = symlink_dir / filename
    os.symlink(victim, link)
    exc = _expect_error(ingest.store_contract_note_reports, [report], symlink_dir)
    assert exc.code == "REGISTRY_PERMISSIONS"
    assert link.is_symlink()
    assert victim.read_bytes() == victim_before
    assert stat.S_IMODE(victim.stat().st_mode) == 0o600

    conflict_dir = tmp_path / "conflict-store"
    conflict_dir.mkdir(mode=0o700)
    conflict_dir.chmod(0o700)
    conflict_file = conflict_dir / filename
    conflict_file.write_text('{"different": true}\n', encoding="utf-8")
    conflict_file.chmod(0o600)
    conflict_before = conflict_file.read_bytes()
    exc = _expect_error(ingest.store_contract_note_reports, [report], conflict_dir)
    assert exc.code == "IO_ERROR"
    assert exc.message == "conflicting stored contract note"
    assert conflict_file.read_bytes() == conflict_before
    assert stat.S_IMODE(conflict_file.stat().st_mode) == 0o600

    wrong_mode_dir = tmp_path / "wrong-mode-store"
    wrong_mode_dir.mkdir(mode=0o700)
    wrong_mode_dir.chmod(0o700)
    wrong_mode_file = wrong_mode_dir / filename
    wrong_mode_file.write_text(common.canonical_json(report), encoding="utf-8")
    wrong_mode_file.chmod(0o644)
    wrong_mode_before = wrong_mode_file.read_bytes()
    exc = _expect_error(ingest.store_contract_note_reports, [report], wrong_mode_dir)
    assert exc.code == "REGISTRY_PERMISSIONS"
    assert wrong_mode_file.read_bytes() == wrong_mode_before

    real_dir = tmp_path / "real-store-dir"
    real_dir.mkdir(mode=0o700)
    real_dir.chmod(0o700)
    dir_link = tmp_path / "dir-link"
    os.symlink(real_dir, dir_link)
    exc = _expect_error(ingest.store_contract_note_reports, [report], dir_link)
    assert exc.code == "REGISTRY_PERMISSIONS"
    assert list(real_dir.iterdir()) == []


def test_extract_contract_notes_from_ingestion_validation() -> None:
    report = _base_pdf_report()
    ingestion = _base_ingestion_doc()
    assert ingestion["parsed_count"] == 1
    extracted = recon.extract_contract_notes_from_ingestion(ingestion)
    assert extracted == [report]
    assert extracted[0] is not report
    without_count = {
        key: value for key, value in ingestion.items() if key != "parsed_count"
    }
    assert recon.extract_contract_notes_from_ingestion(without_count) == [report]

    bad_doc = _expect_error(
        recon.extract_contract_notes_from_ingestion,
        "bad",  # type: ignore[arg-type]
    )
    assert bad_doc.code == "MALFORMED_RESPONSE"
    assert bad_doc.message == "contract note ingestion document is invalid"

    bad_schema = _expect_error(
        recon.extract_contract_notes_from_ingestion,
        {**ingestion, "schema": "wrong"},
    )
    assert bad_schema.code == "UNSUPPORTED_SCHEMA"
    assert bad_schema.message == "unsupported contract note ingestion schema"

    for bad_reports in (None, "bad", {}, 123):
        exc = _expect_error(
            recon.extract_contract_notes_from_ingestion,
            {**ingestion, "reports": bad_reports},
        )
        assert exc.code == "MALFORMED_RESPONSE"
        assert exc.message == "contract note ingestion reports are invalid"

    bad_item = _expect_error(
        recon.extract_contract_notes_from_ingestion,
        {**ingestion, "reports": ["not-a-mapping"]},
    )
    assert bad_item.code == "MALFORMED_RESPONSE"
    assert bad_item.message == "contract note ingestion report is invalid"

    bad_report = _expect_error(
        recon.extract_contract_notes_from_ingestion,
        {**ingestion, "reports": [{"schema": "broken"}]},
    )
    assert bad_report.code == "UNSUPPORTED_SCHEMA"

    for bad_count in (2, True, "1", None):
        exc = _expect_error(
            recon.extract_contract_notes_from_ingestion,
            {**ingestion, "parsed_count": bad_count},
        )
        assert exc.code == "MALFORMED_RESPONSE"
        assert exc.message == "contract note ingestion count is invalid"

    exc = _expect_error(
        recon.reconcile_statement_sources,
        contract_note_ingestion_documents=["bad"],  # type: ignore[list-item]
    )
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note ingestion document is invalid"


def test_reconcile_aes128_encrypted_pdf_end_to_end() -> None:
    aes_pdf = build_contract_pdf(
        lines=_base_pdf_lines(), password=FIXTURE_VALUE, algorithm="AES-128"
    )
    assert b"/AESV2" in aes_pdf
    eml = build_eml(attachments=[(aes_pdf, "application", "pdf", "note.pdf")])
    missing = ingest.ingest_contract_notes_from_messages([eml])
    assert missing["status"] == "FAILED"
    assert missing["failure_reason_counts"] == {"INVALID_ARGUMENT": 1}
    wrong = ingest.ingest_contract_notes_from_messages(
        [eml], password=FIXTURE_VALUE_ALT
    )
    assert wrong["status"] == "FAILED"
    assert wrong["failure_reason_counts"] == {"MALFORMED_RESPONSE": 1}
    assert FIXTURE_VALUE_ALT not in json.dumps(wrong, sort_keys=True)
    ingestion_doc = ingest.ingest_contract_notes_from_messages(
        [eml], password=FIXTURE_VALUE
    )
    assert ingestion_doc["status"] == "COMPLETE"
    assert ingestion_doc["parsed_count"] == 1
    report = ingestion_doc["reports"][0]
    assert report["source_sha256"] == common.sha256_hex(aes_pdf)
    assert recon.validate_contract_note_report(report) == report
    reconciled = recon.reconcile_statement_sources(
        trades_reports=[_trades_report()],
        contract_note_ingestion_documents=[ingestion_doc],
    )
    assert reconciled["status"] == "RECONCILED"
    assert reconciled["mismatches"] == []
    assert reconciled["mismatch_summary"] == {}
    assert reconciled["counts"]["matched_groups"] == 1
    assert reconciled["counts"]["cross_source_verified_groups"] == 1
    group = reconciled["matched_groups"][0]
    assert group["symbol"] == "ALPHA"
    assert group["quantity"] == 10
    assert group["price_paise"] == 150000
    assert group["source_types"] == ["contract_note", "trades_report"]
    assert group["allocation"] is None
    members = {member["source_type"]: member for member in group["members"]}
    assert members["contract_note"]["allocation"] is None
    assert members["contract_note"]["fee_total_paise"] is None
    assert members["trades_report"]["fee_scope"] == "PER_FILL"
    assert reconciled["requires_human_confirmation"] is True
    assert reconciled["ledger_mutated"] is False
    assert reconciled["equity_allocation_assigned"] is False
    assert FIXTURE_VALUE not in json.dumps(reconciled, sort_keys=True)


def test_reconcile_ingestion_end_to_end_reconciled_and_duplicate_dedupe() -> None:
    report = _base_pdf_report()
    trades = _trades_report()
    ingestion_doc = _base_ingestion_doc()
    baseline = recon.reconcile_statement_sources(
        trades_reports=[trades], contract_note_reports=[report]
    )
    via_ingestion = recon.reconcile_statement_sources(
        trades_reports=[trades], contract_note_ingestion_documents=[ingestion_doc]
    )
    both = recon.reconcile_statement_sources(
        trades_reports=[trades],
        contract_note_reports=[report],
        contract_note_ingestion_documents=[ingestion_doc],
    )
    for out in (baseline, via_ingestion, both):
        assert out["status"] == "RECONCILED"
        assert out["requires_human_confirmation"] is True
        assert out["ledger_mutated"] is False
        assert out["auto_ledger_write_supported"] is False
        assert out["equity_allocation_assigned"] is False
        assert out["mismatches"] == []
        assert out["mismatch_summary"] == {}
        assert out["counts"]["total_input_fills"] == 2
        assert out["counts"]["matched_groups"] == 1
        assert out["counts"]["cross_source_verified_groups"] == 1
        assert out["counts"]["single_source_groups"] == 0
        assert out["source_digests"] == baseline["source_digests"]
        group = out["matched_groups"][0]
        assert group["session"] == "2026-12-18"
        assert group["symbol"] == "ALPHA"
        assert group["side"] == "BUY"
        assert group["quantity"] == 10
        assert group["price_paise"] == 150000
        assert group["notional_paise"] == 1500000
        assert group["source_types"] == ["contract_note", "trades_report"]
        assert group["ambiguous_multiplicity"] is False
        assert group["mismatch_flags"] == []
        assert group["cross_source_verified"] is True
        assert group["allocation"] is None
        assert group["ownership_confirmation_required"] is False
        assert group["fees_available"] is True
        assert group["fee_source"] == "trades_report"
        assert group["fee_scope"] == "PER_FILL"
        assert group["fee_total_paise"] == 3360
        assert group["fee_components_complete"] is True
        members = {member["source_type"]: member for member in group["members"]}
        assert members["contract_note"]["fee_total_paise"] is None
        assert members["contract_note"]["fee_scope"] is None
        assert members["contract_note"]["allocation"] is None
        assert members["contract_note"]["ownership_confirmation_required"] is False
        assert members["trades_report"]["fee_scope"] == "PER_FILL"
        fee_totals = out["session_fee_totals"]
        assert len(fee_totals) == 1
        entry = fee_totals[0]
        assert entry["session"] == "2026-12-18"
        assert entry["contract_note_count"] == 1
        assert entry["contract_note_total_fee_paise"] == 3360
        assert entry["contract_note_fees_complete"] is True
        assert entry["contract_note_revision_conflict"] is False
        assert entry["trades_report_fill_count"] == 1
        assert entry["trades_report_sum_fee_paise"] == 3360
        assert entry["trades_report_coverage"] is True
        assert entry["difference_paise"] == 0
        assert entry["compared"] is True
        assert entry["matched_zero_diff"] is True
        calibration = out["equity_cost_calibration"]
        assert calibration["status"] == "VERIFIED_SAMPLES"
        assert calibration["sample_groups"] == 1
        assert calibration["total_fee_paise"] == 3360
        assert calibration["total_notional_paise"] == 1500000
        assert calibration["aggregate_fee_bps_on_turnover"] == 22.4
        assert calibration["aggregate_fee_bps_ratio_exact"] == "112/5"
        validation = out["cost_model_validation"]
        assert validation["observed_aggregate_fee_bps_on_turnover"] == 22.4
        assert validation["delta_vs_20_13_bps"] == 2.27
        assert validation["delta_vs_34_06_bps"] == -11.66
        assert validation["research_cost_defaults_changed"] is False
        assert validation["promotion"] == "none"
        assert out["non_equity_cost_diagnostic"]["status"] == (
            "INSUFFICIENT_VERIFIED_FEE_SAMPLES"
        )
        assert out["non_equity_external_count"] == 0
    assert via_ingestion["counts"] == baseline["counts"]
    assert via_ingestion["duplicate_input_artifacts_ignored"] == 0
    assert both["duplicate_input_artifacts_ignored"] == 1
    assert both["source_digests"] == baseline["source_digests"]


def test_reconcile_fee_mismatch_unmatched_and_non_equity_external() -> None:
    trades = _trades_report()

    one_paisa_lines = canned_lines(
        trade_lines=[
            trade_row(
                symbol="ALPHA-EQ",
                trade_id="TRD1",
                order_id="ORD1",
                quantity="10",
                price="1500.00",
            )
        ],
        charge_lines=[
            "Brokerage: 20.01",
            "STT: 10.00",
            "CGST: 1.80",
            "SGST: 1.80",
            "GST: 3.60",
            "Stamp Duty: 0.00",
            "SEBI: 0.00",
            "EXCHANGE: 0.00",
            "DP Charges: 0.00",
            "Other Charges: 0.00",
            "Total Charges: 33.61",
        ],
    )
    one_paisa_report = _base_pdf_report(one_paisa_lines)
    assert one_paisa_report["charges"]["total_fee_paise"] == 3361
    one_paisa = recon.reconcile_statement_sources(
        trades_reports=[trades], contract_note_reports=[one_paisa_report]
    )
    assert one_paisa["status"] == "MISMATCH_FOUND"
    assert one_paisa["mismatch_summary"] == {
        "SESSION_FEE_ONE_PAISA_MISMATCH": 1,
        "SESSION_FEE_TOTAL_MISMATCH": 1,
    }
    assert one_paisa["session_fee_totals"][0]["difference_paise"] == 1
    assert one_paisa["session_fee_totals"][0]["compared"] is True
    assert one_paisa["session_fee_totals"][0]["matched_zero_diff"] is False
    assert one_paisa["matched_groups"][0]["cross_source_verified"] is True

    extra_lines = canned_lines(
        trade_lines=[
            trade_row(
                symbol="ALPHA-EQ",
                trade_id="TRD1",
                order_id="ORD1",
                quantity="10",
                price="1500.00",
            ),
            trade_row(
                symbol="EXTRA-EQ",
                trade_id="TRD2",
                order_id="ORD2",
                quantity="5",
                price="100.00",
            ),
        ]
    )
    extra_report = _base_pdf_report(extra_lines)
    extra = recon.reconcile_statement_sources(
        trades_reports=[trades], contract_note_reports=[extra_report]
    )
    assert extra["status"] == "MISMATCH_FOUND"
    assert len(extra["single_source_groups"]) == 1
    assert extra["single_source_groups"][0]["symbol"] == "EXTRA"
    assert extra["single_source_groups"][0]["present_in_source_types"] == [
        "contract_note"
    ]
    assert extra["mismatch_summary"]["UNMATCHED_FILL"] == 1

    external_trades = _trades_report(
        [
            _trades_row(),
            _trades_row(
                **{
                    "Scrip/Contract": "FUT1",
                    "Buy Price": "100.00",
                    "Brokerage": "30.00",
                    "GST": "2.00",
                    "STT": "10.00",
                    "Segment": "FUTURES",
                    "Order ID": "ORD2",
                    "Trade ID": "TRD2",
                }
            ),
        ]
    )
    mixed_lines = canned_lines(
        trade_lines=[
            trade_row(
                symbol="ALPHA-EQ",
                trade_id="TRD1",
                order_id="ORD1",
                quantity="10",
                price="1500.00",
            ),
            trade_row(
                symbol="FUT1",
                trade_id="TRD2",
                order_id="ORD2",
                segment="FUTURES",
                series="FUTSTK",
                quantity="10",
                price="100.00",
            ),
        ],
        charge_lines=[
            "Brokerage: 50.00",
            "STT: 20.00",
            "CGST: 2.80",
            "SGST: 2.80",
            "GST: 5.60",
            "Stamp Duty: 0.00",
            "SEBI: 0.00",
            "EXCHANGE: 0.00",
            "DP Charges: 0.00",
            "Other Charges: 0.00",
            "Total Charges: 75.60",
        ],
    )
    mixed_report = _base_pdf_report(mixed_lines)
    assert mixed_report["fills"][1]["classification"] == "EXTERNAL"
    assert mixed_report["fills"][1]["allocation"] is None
    assert mixed_report["charges"]["total_fee_paise"] == 7560
    mixed = recon.reconcile_statement_sources(
        trades_reports=[external_trades], contract_note_reports=[mixed_report]
    )
    assert mixed["status"] == "RECONCILED"
    assert mixed["non_equity_external_count"] == 2
    assert mixed["counts"]["non_equity_external_fills"] == 2
    groups = {group["symbol"]: group for group in mixed["matched_groups"]}
    assert groups["ALPHA"]["classification"] == "EQUITY_CASH_DELIVERY"
    assert groups["ALPHA"]["is_external"] is False
    assert groups["FUT1"]["classification"] == "EXTERNAL"
    assert groups["FUT1"]["is_external"] is True
    assert groups["FUT1"]["allocation"] is None
    for group in mixed["matched_groups"]:
        assert group["allocation"] is None
        for member in group["members"]:
            assert member["allocation"] is None
            assert member["ownership_confirmation_required"] is False
    assert mixed["equity_cost_calibration"]["sample_groups"] == 1
    assert mixed["equity_cost_calibration"]["total_fee_paise"] == 3360
    assert mixed["non_equity_cost_diagnostic"]["sample_groups"] == 1
    assert mixed["non_equity_cost_diagnostic"]["total_fee_paise"] == 4200


def test_reconciliation_cli_module_and_portfolio_with_ingestion(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = _base_pdf_report()
    ingestion_doc = _base_ingestion_doc()
    trades = _trades_report()
    trades_path = tmp_path / "trades.json"
    report_path = tmp_path / "contract-report.json"
    ingestion_path = tmp_path / "ingestion.json"
    common.write_private_json(trades, trades_path)
    common.write_private_json(report, report_path)
    common.write_private_json(ingestion_doc, ingestion_path)

    for module_main in (recon.main,):
        assert (
            module_main(
                [
                    "--trades-report",
                    str(trades_path),
                    "--contract-note-report",
                    str(report_path),
                ]
            )
            == 0
        )
        direct = json.loads(capsys.readouterr().out)
        assert direct["status"] == "RECONCILED"
        assert (
            module_main(
                [
                    "--trades-report",
                    str(trades_path),
                    "--contract-note-ingestion",
                    str(ingestion_path),
                ]
            )
            == 0
        )
        ingested = json.loads(capsys.readouterr().out)
        assert ingested["status"] == "RECONCILED"
        assert ingested["counts"] == direct["counts"]
        assert ingested["source_digests"] == direct["source_digests"]
        assert (
            module_main(
                [
                    "--trades-report",
                    str(trades_path),
                    "--contract-note-report",
                    str(report_path),
                    "--contract-note-ingestion",
                    str(ingestion_path),
                ]
            )
            == 0
        )
        duplicated = json.loads(capsys.readouterr().out)
        assert duplicated["status"] == "RECONCILED"
        assert duplicated["duplicate_input_artifacts_ignored"] == 1
        assert duplicated["source_digests"] == direct["source_digests"]

    assert (
        cli_module.main(
            [
                "reconcile-statements",
                "--trades-report",
                str(trades_path),
                "--contract-note-report",
                str(report_path),
            ]
        )
        == 0
    )
    direct_portfolio = json.loads(capsys.readouterr().out)
    assert (
        cli_module.main(
            [
                "reconcile-statements",
                "--trades-report",
                str(trades_path),
                "--contract-note-ingestion",
                str(ingestion_path),
            ]
        )
        == 0
    )
    ingested_portfolio = json.loads(capsys.readouterr().out)
    assert ingested_portfolio["status"] == "RECONCILED"
    assert ingested_portfolio["counts"] == direct_portfolio["counts"]
    assert (
        cli_module.main(
            [
                "reconcile-statements",
                "--trades-report",
                str(trades_path),
                "--contract-note-report",
                str(report_path),
                "--contract-note-ingestion",
                str(ingestion_path),
            ]
        )
        == 0
    )
    duplicate_portfolio = json.loads(capsys.readouterr().out)
    assert duplicate_portfolio["duplicate_input_artifacts_ignored"] == 1

    bad_ingestion = tmp_path / "bad-ingestion.json"
    common.write_private_json({"schema": "wrong", "reports": []}, bad_ingestion)
    assert (
        cli_module.main(
            [
                "reconcile-statements",
                "--contract-note-ingestion",
                str(bad_ingestion),
            ]
        )
        == 2
    )
    captured = capsys.readouterr()
    assert captured.out == ""
    error = json.loads(captured.err)
    assert error["status"] == "error"
    assert error["error_code"] == "UNSUPPORTED_SCHEMA"
    assert str(tmp_path) not in captured.err

    assert cli_module.main(["reconcile-statements", "--password", "LEAKME"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    error = json.loads(captured.err)
    assert error["status"] == "error"
    assert error["error_code"] == "INVALID_ARGUMENT"
    assert error["message"] == "invalid command arguments"
    for secret in ("FOO", "SYNTH", "LEAKME"):
        assert secret not in captured.out
        assert secret not in captured.err


class _MinimalImap:
    def __init__(self, raw_by_uid: dict[str, bytes]) -> None:
        self.raw_by_uid = raw_by_uid
        self.calls: list[tuple[str, tuple[object, ...], dict[str, object]]] = []

    def login(self, user: str, email_auth: str) -> Any:
        self.calls.append(("login", (user, email_auth), {}))
        return ("OK", [b"ok"])

    def select(self, mailbox: str = "INBOX", readonly: bool = False) -> Any:
        self.calls.append(("select", (mailbox,), {"readonly": readonly}))
        return ("OK", [b"1"])

    def uid(self, command: str, *args: Any) -> Any:
        self.calls.append(("uid", (command, *args), {}))
        if command == "SEARCH":
            return ("OK", [b"101"])
        raw = self.raw_by_uid[str(args[0])]
        return ("OK", [(b"1 (BODY.PEEK[] {N}", raw), b")"])

    def logout(self) -> Any:
        self.calls.append(("logout", (), {}))
        return ("OK", [b"bye"])


def test_portfolio_cli_parse_and_ingest_commands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    raw_pdf = build_contract_pdf(lines=_base_pdf_lines(), password=FIXTURE_VALUE)
    pdf_path = tmp_path / "SECRET_SOURCE_CANARY.pdf"
    pdf_path.write_bytes(raw_pdf)
    eml_path = tmp_path / "note.eml"
    eml_path.write_bytes(
        build_eml(attachments=[(raw_pdf, "application", "pdf", "canary.pdf")])
    )
    monkeypatch.setenv(TEST_ENV_NAME, FIXTURE_VALUE)
    args = [
        "parse-contract-note-pdf",
        "--input",
        str(pdf_path),
        "--password-env",
        TEST_ENV_NAME,
        "--account-label",
        "CN_ACCOUNT",
    ]
    assert cli_module.main(args) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload["schema"] == "broker-contract-note-report@v1"
    assert payload["account_label"] == "CN_ACCOUNT"
    assert FIXTURE_VALUE not in captured.out

    aes_pdf = build_contract_pdf(
        lines=_base_pdf_lines(), password=FIXTURE_VALUE, algorithm="AES-128"
    )
    assert b"/AESV2" in aes_pdf
    aes_path = tmp_path / "aes_note.pdf"
    aes_path.write_bytes(aes_pdf)
    assert (
        cli_module.main(
            [
                "parse-contract-note-pdf",
                "--input",
                str(aes_path),
                "--password-env",
                TEST_ENV_NAME,
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    assert captured.err == ""
    aes_payload = json.loads(captured.out)
    assert aes_payload["source_sha256"] == common.sha256_hex(aes_pdf)
    assert FIXTURE_VALUE not in captured.out

    output = tmp_path / "parsed.json"
    assert cli_module.main([*args, "--output", str(output)]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert json.loads(output.read_text(encoding="utf-8"))["schema"] == (
        "broker-contract-note-report@v1"
    )

    assert (
        cli_module.main(
            [
                "parse-contract-note-pdf",
                "--input",
                str(pdf_path),
                "--password",
                FIXTURE_VALUE,
            ]
        )
        == 2
    )
    captured = capsys.readouterr()
    assert captured.out == ""
    error = json.loads(captured.err)
    assert error["error_code"] == "INVALID_ARGUMENT"
    assert error["message"] == "invalid command arguments"

    missing = tmp_path / "SECRET_CANARY_DIR" / "missing.pdf"
    assert cli_module.main(["parse-contract-note-pdf", "--input", str(missing)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    error = json.loads(captured.err)
    assert error["error_code"] == "IO_ERROR"
    assert "SECRET_CANARY_DIR" not in captured.err
    assert "SECRET_CANARY_DIR" not in captured.out

    assert (
        cli_module.main(
            [
                "parse-contract-note-pdf",
                "--input",
                str(pdf_path),
                "--password-env",
                TEST_ENV_NAME,
                "--account-label",
                "bad label",
            ]
        )
        == 2
    )
    assert json.loads(capsys.readouterr().err)["error_code"] == "INVALID_ARGUMENT"

    monkeypatch.setenv(TEST_ENV_NAME, FIXTURE_VALUE_ALT)
    assert (
        cli_module.main(
            [
                "parse-contract-note-pdf",
                "--input",
                str(pdf_path),
                "--password-env",
                TEST_ENV_NAME,
            ]
        )
        == 2
    )
    assert json.loads(capsys.readouterr().err)["error_code"] == "MALFORMED_RESPONSE"

    output_ingest = tmp_path / "ingested.json"
    store_dir = tmp_path / "store"
    assert (
        cli_module.main(
            [
                "ingest-contract-notes",
                "--offline-pdf",
                str(pdf_path),
                "--password-env",
                TEST_ENV_NAME,
                "--store-dir",
                str(store_dir),
                "--output",
                str(output_ingest),
            ]
        )
        == 1
    )
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""
    failed_output = json.loads(output_ingest.read_text(encoding="utf-8"))
    assert failed_output["status"] == "FAILED"
    assert failed_output["failure_reason_counts"] == {"MALFORMED_RESPONSE": 1}
    assert not store_dir.exists()

    monkeypatch.setenv(TEST_ENV_NAME, FIXTURE_VALUE)
    assert (
        cli_module.main(
            [
                "ingest-contract-notes",
                "--offline-pdf",
                str(pdf_path),
                "--offline-eml",
                str(eml_path),
                "--password-env",
                TEST_ENV_NAME,
                "--store-dir",
                str(store_dir),
                "--output",
                str(output_ingest),
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""
    assert stat.S_IMODE(output_ingest.stat().st_mode) == 0o600
    assert stat.S_IMODE(store_dir.stat().st_mode) == 0o700
    stored = list(store_dir.glob("contract-note-*.json"))
    assert len(stored) == 1
    assert stat.S_IMODE(stored[0].stat().st_mode) == 0o600
    ingested = json.loads(output_ingest.read_text(encoding="utf-8"))
    assert ingested["mode"] == "offline_mixed"
    assert ingested["parsed_count"] == 1
    assert ingested["duplicate_pdfs_skipped"] == 1

    assert (
        cli_module.main(
            [
                "ingest-contract-notes",
                "--offline-pdf",
                str(pdf_path),
                "--password-env",
                TEST_ENV_NAME,
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == "broker-contract-note-ingestion@v1"
    assert payload["mode"] == "offline_pdf"

    corrupt_path = tmp_path / "corrupt.pdf"
    corrupt_path.write_bytes(b"%PDF-1.4\ncorrupt-body")
    assert (
        cli_module.main(["ingest-contract-notes", "--offline-pdf", str(corrupt_path)])
        == 1
    )
    captured = capsys.readouterr()
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload["status"] == "FAILED"
    assert payload["failed_count"] == 1

    error_cases: list[tuple[list[str], str]] = [
        ([], "offline input is required"),
        (
            ["--imap", "--offline-pdf", str(pdf_path)],
            "conflicting ingestion modes",
        ),
        (["--imap"], "session is required for IMAP ingestion"),
        (
            ["--offline-pdf", str(pdf_path), "--session", "bad"],
            "session must be YYYY-MM-DD",
        ),
        (
            ["--offline-pdf", str(pdf_path), "--password-env", "bad-name"],
            "environment variable name is invalid",
        ),
        (
            ["--offline-pdf", str(pdf_path), "--account-label", "bad label"],
            "account label is invalid",
        ),
        (
            ["--imap", "--session", "2026-12-18", "--max-pdfs", "0"],
            "max pdfs is invalid",
        ),
    ]
    for args_list, expected_message in error_cases:
        assert cli_module.main(["ingest-contract-notes", *args_list]) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        error = json.loads(captured.err)
        assert error["status"] == "error"
        assert error["error_code"] == "INVALID_ARGUMENT"
        assert error["message"] == expected_message

    assert (
        cli_module.main(["ingest-contract-notes", "--offline-eml", str(missing)]) == 2
    )
    captured = capsys.readouterr()
    assert json.loads(captured.err)["error_code"] == "IO_ERROR"
    assert "SECRET_CANARY_DIR" not in captured.err

    fake = _MinimalImap({"101": eml_path.read_bytes()})
    factory_calls: list[str] = []

    def fake_factory(host: str) -> _MinimalImap:
        factory_calls.append(host)
        return fake

    monkeypatch.setattr(ingest, "_default_imap_factory", fake_factory)
    monkeypatch.setenv(TEST_EMAIL_ENV_NAME, "owner@example.invalid")
    monkeypatch.setenv(TEST_EMAIL_PDF_ENV_NAME, FIXTURE_VALUE)
    imap_args = [
        "ingest-contract-notes",
        "--imap",
        "--session",
        "2026-12-18",
        "--email-user-env",
        TEST_EMAIL_ENV_NAME,
        "--email-password-env",
        TEST_EMAIL_PDF_ENV_NAME,
        "--password-env",
        TEST_ENV_NAME,
    ]
    assert cli_module.main(imap_args) == 2
    captured = capsys.readouterr()
    error = json.loads(captured.err)
    assert error["error_code"] == "INVALID_ARGUMENT"
    assert error["message"] == "network opt-in is required for IMAP ingestion"
    assert factory_calls == []

    assert cli_module.main([*imap_args, "--allow-network"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload["mode"] == "imap_read_only"
    assert payload["parsed_count"] == 1
    assert payload["status"] == "COMPLETE"
    assert factory_calls == ["imap.gmail.com"]
    assert fake.calls[1][2] == {"readonly": True}
    assert FIXTURE_VALUE not in captured.out


def _run_portfolio_cli(
    *args: str, env_extra: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    python_path = f"{ROOT / 'src'}:{ROOT / 'research' / 'rotation_challenger'}"
    inherited_path = env.get("PYTHONPATH")
    if inherited_path:
        python_path = f"{python_path}{os.pathsep}{inherited_path}"
    env["PYTHONPATH"] = python_path
    for key in (
        TEST_ENV_NAME,
        TEST_EMAIL_ENV_NAME,
        TEST_EMAIL_PDF_ENV_NAME,
        "FOO",
        "LEAKME",
    ):
        env.pop(key, None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(  # noqa: S603 - fixed interpreter and module flags
        [
            sys.executable,
            "-B",
            "-c",
            (
                "import sys; "
                "from swing_trading_ai_assistant.portfolio.cli import main; "
                "raise SystemExit(main(sys.argv[1:]))"
            ),
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        cwd=str(ROOT),
        check=False,
    )


def test_portfolio_cli_rejects_password_flag_abbreviations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    unencrypted = tmp_path / "plain.pdf"
    unencrypted.write_bytes(build_contract_pdf(lines=_base_pdf_lines()))
    aes = tmp_path / "aes.pdf"
    aes.write_bytes(
        build_contract_pdf(
            lines=_base_pdf_lines(),
            password="SYNTH",  # noqa: S106 - synthetic fixture password
            algorithm="AES-128",
        )
    )
    assert b"/AESV2" in aes.read_bytes()
    flag_cases: list[tuple[str, list[str], dict[str, str]]] = [
        ("plain", ["--password", "FOO"], {}),
        ("plain", ["--password", "FOO"], {"FOO": "SYNTH"}),
        ("plain", ["--password=FOO"], {"FOO": "SYNTH"}),
        ("aes", ["--password", "FOO"], {"FOO": "SYNTH"}),
        ("aes", ["--password", "LEAKME"], {}),
        ("plain", ["--pass", "FOO"], {"FOO": "SYNTH"}),
    ]
    sources = {"plain": unencrypted, "aes": aes}
    args_cases: list[tuple[list[str], dict[str, str]]] = []
    for kind, flag_args, env_vars in flag_cases:
        source = sources[kind]
        args_cases.append(
            (
                ["parse-contract-note-pdf", "--input", str(source), *flag_args],
                env_vars,
            )
        )
        args_cases.append(
            (
                [
                    "ingest-contract-notes",
                    "--offline-pdf",
                    str(source),
                    *flag_args,
                ],
                env_vars,
            )
        )
    for args, env_vars in args_cases:
        monkeypatch.delenv("FOO", raising=False)
        monkeypatch.delenv("LEAKME", raising=False)
        for key, value in env_vars.items():
            monkeypatch.setenv(key, value)
        assert cli_module.main(args) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        error = json.loads(captured.err)
        assert error["status"] == "error"
        assert error["error_code"] == "INVALID_ARGUMENT"
        assert error["message"] == "invalid command arguments"
        for secret in ("FOO", "SYNTH", "LEAKME"):
            assert secret not in captured.out
            assert secret not in captured.err

    for args, env_vars in args_cases:
        completed = _run_portfolio_cli(*args, env_extra=env_vars)
        assert completed.returncode == 2
        assert completed.stdout == ""
        assert "Traceback" not in completed.stderr
        error = json.loads(completed.stderr)
        assert error["status"] == "error"
        assert error["error_code"] == "INVALID_ARGUMENT"
        assert error["message"] == "invalid command arguments"
        for secret in ("FOO", "SYNTH", "LEAKME"):
            assert secret not in completed.stdout
            assert secret not in completed.stderr

    aes_positive = tmp_path / "aes-positive.pdf"
    aes_positive.write_bytes(
        build_contract_pdf(
            lines=_base_pdf_lines(),
            password=FIXTURE_VALUE,
            algorithm="AES-128",
        )
    )
    monkeypatch.delenv("LEAKME", raising=False)
    monkeypatch.setenv("FOO", FIXTURE_VALUE)
    assert (
        cli_module.main(
            [
                "parse-contract-note-pdf",
                "--input",
                str(aes_positive),
                "--password-env",
                "FOO",
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    assert captured.err == ""
    assert FIXTURE_VALUE not in captured.out
    assert json.loads(captured.out)["schema"] == "broker-contract-note-report@v1"
    assert (
        cli_module.main(
            [
                "ingest-contract-notes",
                "--offline-pdf",
                str(aes_positive),
                "--password-env",
                "FOO",
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    assert captured.err == ""
    assert FIXTURE_VALUE not in captured.out
    assert json.loads(captured.out)["status"] == "COMPLETE"


def test_privacy_canaries_and_sentinel_ledger_untouched(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sentinel = tmp_path / "ledger.json"
    sentinel.write_text('{"sentinel": true}\n', encoding="utf-8")
    sentinel.chmod(0o600)
    sentinel_before = sentinel.read_bytes()
    sentinel_mode = stat.S_IMODE(sentinel.stat().st_mode)
    sentinel_mtime = sentinel.stat().st_mtime_ns
    original_open = Path.open

    def guarded_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        if self.resolve() == sentinel.resolve():
            raise AssertionError("sentinel ledger.json was opened")
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    raw_pdf = build_contract_pdf(lines=_base_pdf_lines())
    source = tmp_path / "note.pdf"
    source.write_bytes(raw_pdf)
    report = pdf_mod.load_contract_note_pdf(source)
    ingestion_doc = ingest.ingest_contract_note_pdfs([raw_pdf])
    ingest.store_contract_note_reports([report], tmp_path / "store")
    trades = _trades_report()
    output = recon.reconcile_statement_sources(
        trades_reports=[trades], contract_note_ingestion_documents=[ingestion_doc]
    )
    assert output["status"] == "RECONCILED"
    assert cli_module.main(["parse-contract-note-pdf", "--input", str(source)]) == 0
    parsed_cli = json.loads(capsys.readouterr().out)
    assert FIXTURE_VALUE not in json.dumps(parsed_cli, sort_keys=True)
    assert CANARY_SUBJECT not in json.dumps(parsed_cli, sort_keys=True)
    assert cli_module.main(["ingest-contract-notes", "--offline-pdf", str(source)]) == 0
    captured = capsys.readouterr()
    assert CANARY_SUBJECT not in captured.out
    assert CANARY_SUBJECT not in captured.err
    assert str(tmp_path) not in captured.out
    assert str(tmp_path) not in captured.err
    monkeypatch.setattr(Path, "open", original_open)
    assert sentinel.read_bytes() == sentinel_before
    assert stat.S_IMODE(sentinel.stat().st_mode) == sentinel_mode
    assert sentinel.stat().st_mtime_ns == sentinel_mtime


def test_pdf_module_imports_are_offline_by_construction() -> None:
    source_text = Path(pdf_mod.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source_text)
    imported_roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_roots.add(alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imported_roots.add(node.module.split(".", 1)[0])
    allowed = {
        "__future__",
        "argparse",
        "io",
        "logging",
        "os",
        "re",
        "sys",
        "collections",
        "dataclasses",
        "datetime",
        "pathlib",
        "typing",
        "pypdf",
    }
    forbidden = {
        "socket",
        "ssl",
        "urllib",
        "http",
        "httplib",
        "requests",
        "ftplib",
        "smtplib",
        "imaplib",
        "poplib",
        "nntplib",
        "telnetlib",
        "xmlrpc",
        "subprocess",
        "email",
        "asyncio",
        "websockets",
    }
    assert imported_roots <= allowed
    assert not (imported_roots & forbidden)
    assert "urlopen" not in source_text
    ingestion_text = Path(ingest.__file__).read_text(encoding="utf-8")
    ingestion_tree = ast.parse(ingestion_text)
    plain_imap4_calls = [
        node
        for node in ast.walk(ingestion_tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "IMAP4"
    ]
    assert plain_imap4_calls == []


def test_ingest_offline_session_filter_and_cli_exit_codes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    raw_pdf = build_contract_pdf(lines=_base_pdf_lines())
    pdf_path = tmp_path / "note.pdf"
    pdf_path.write_bytes(raw_pdf)
    matched = ingest.ingest_contract_notes_offline(
        pdf_paths=[pdf_path], expected_session=date(2026, 12, 18)
    )
    assert matched["status"] == "COMPLETE"
    mismatched = ingest.ingest_contract_notes_offline(
        pdf_paths=[pdf_path], expected_session=date(2026, 12, 19)
    )
    assert mismatched["status"] == "FAILED"
    assert mismatched["out_of_session_pdfs_skipped"] == 1
    assert (
        ingest.main(
            [
                "--offline-pdf",
                str(pdf_path),
                "--session",
                "2026-12-19",
            ]
        )
        == 1
    )
    assert json.loads(capsys.readouterr().out)["status"] == "FAILED"
    no_pdf_eml = tmp_path / "no_pdf.eml"
    no_pdf_eml.write_bytes(build_eml())
    assert ingest.main(["--offline-eml", str(no_pdf_eml)]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "NO_CONTRACT_NOTES_FOUND"
    assert payload["skipped_messages_by_reason"]["NO_PDF_ATTACHMENT"] == 1
