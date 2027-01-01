"""Real subprocess smoke tests for the five offline statement module CLIs."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from statement_test_helpers import (
    SERIAL_2026_12_18,
    csv_bytes,
    smartapi_section_document,
    trades_report_document,
    trades_report_row,
)

from swing_trading_ai_assistant.portfolio import angel_one_trades_xlsx as trades_xlsx

ROOT = Path(__file__).resolve().parents[2]
MODULES = (
    "angel_one_trades_xlsx",
    "angel_one_ledger_statement",
    "angel_one_pnl_statement",
    "statement_reconciliation",
    "tradebook_capture",
)


def _run_module(module: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed interpreter and module flags
        [
            sys.executable,
            "-B",
            "-m",
            f"swing_trading_ai_assistant.portfolio.{module}",
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=60,
        env={
            **os.environ,
            "PYTHONPATH": (
                f"{ROOT / 'src'}:{ROOT / 'research' / 'rotation_challenger'}"
            ),
            "PYTHONDONTWRITEBYTECODE": "1",
        },
        cwd=str(ROOT),
        check=False,
    )


@pytest.mark.parametrize("module", MODULES)
def test_module_help_is_active(module: str) -> None:
    completed = _run_module(module, "--help")
    assert completed.returncode == 0
    assert "usage" in completed.stdout
    assert completed.stderr == ""


@pytest.mark.parametrize("module", MODULES)
def test_module_invalid_flag_emits_fixed_json_error(module: str) -> None:
    completed = _run_module(module, "--definitely-not-a-flag")
    assert completed.returncode == 2
    assert completed.stdout == ""
    assert "Traceback" not in completed.stderr
    payload = json.loads(completed.stderr)
    assert payload["status"] == "ERROR"
    assert payload["code"] == "INVALID_ARGUMENT"
    assert isinstance(payload["message"], str)


def _missing_input_args(module: str, missing_path: Path) -> list[str]:
    if module in {
        "angel_one_trades_xlsx",
        "angel_one_ledger_statement",
        "angel_one_pnl_statement",
    }:
        return ["--input", str(missing_path)]
    if module == "statement_reconciliation":
        return ["--trades-report", str(missing_path)]
    return [
        "--expected-session",
        "2026-12-18",
        "--from-records-json",
        str(missing_path),
    ]


@pytest.mark.parametrize("module", MODULES)
def test_module_missing_input_path_is_redacted(module: str, tmp_path: Path) -> None:
    suffix = (
        ".json"
        if module in {"statement_reconciliation", "tradebook_capture"}
        else ".xlsx"
    )
    missing = tmp_path / "SECRET_CANARY_DIR" / f"missing{suffix}"
    completed = _run_module(module, *_missing_input_args(module, missing))
    assert completed.returncode == 2
    assert completed.stdout == ""
    assert "Traceback" not in completed.stderr
    assert "SECRET_CANARY_DIR" not in completed.stderr
    assert "SECRET_CANARY_DIR" not in completed.stdout
    payload = json.loads(completed.stderr)
    assert set(payload) == {"status", "code", "message"}
    assert payload["status"] == "ERROR"
    assert payload["code"] == "IO_ERROR"


def _write_valid_inputs(
    module: str, tmp_path: Path
) -> tuple[list[str], dict[str, Any]]:
    if module == "angel_one_trades_xlsx":
        header = list(trades_xlsx.REQUIRED_COLUMNS)
        values: dict[str, Any] = {
            "Scrip/Contract": "SYNTH1",
            "Buy/Sell": "BUY",
            "Buy Price": "100.00",
            "Quantity": 10,
            "Brokerage": "20.00",
            "GST": "3.60",
            "STT": "10.00",
            "Order Type": "LIMIT",
            "Segment": "CAPITAL",
            "Exchange": "NSE",
            "Order ID": "ORD1",
            "Trade ID": "TRD1",
            "Date": SERIAL_2026_12_18,
        }
        row = [values.get(column, "") for column in header]
        path = tmp_path / "trades.csv"
        path.write_bytes(csv_bytes([header, row]))
        return ["--input", str(path)], {"schema": trades_xlsx.TRADES_REPORT_SCHEMA}
    if module == "angel_one_ledger_statement":
        path = tmp_path / "ledger.csv"
        path.write_bytes(
            csv_bytes(
                [
                    ["Date", "Narration", "Voucher No", "Debit", "Credit", "Balance"],
                    ["2026-12-01", "OPENING", "", "", "", "1000.00"],
                ]
            )
        )
        return ["--input", str(path)], {"schema": "angel-one-ledger-statement@v1"}
    if module == "angel_one_pnl_statement":
        path = tmp_path / "pnl.csv"
        path.write_bytes(csv_bytes([["Segment", "Net P&L"], ["EQUITY", "1.00"]]))
        return ["--input", str(path)], {"schema": "angel-one-pnl-summary@v1"}
    if module == "statement_reconciliation":
        trades_path = tmp_path / "trades.json"
        trades_path.write_text(
            json.dumps(trades_report_document(rows=[trades_report_row()])),
            encoding="utf-8",
        )
        smartapi_path = tmp_path / "smartapi.json"
        smartapi_path.write_text(
            json.dumps(smartapi_section_document()), encoding="utf-8"
        )
        return (
            [
                "--trades-report",
                str(trades_path),
                "--smartapi-trades-json",
                str(smartapi_path),
            ],
            {"schema": "statement-reconciliation-report@v1", "status": "RECONCILED"},
        )
    if module == "tradebook_capture":
        records_path = tmp_path / "records.json"
        records_path.write_text(
            json.dumps(smartapi_section_document()), encoding="utf-8"
        )
        return (
            [
                "--expected-session",
                "2026-12-18",
                "--from-records-json",
                str(records_path),
            ],
            {"schema": "tradebook-close-capture@v1"},
        )
    raise AssertionError(f"unknown module: {module}")


@pytest.mark.parametrize("module", MODULES)
def test_module_valid_input_prints_json(module: str, tmp_path: Path) -> None:
    tmp_path.chmod(0o700)
    args, expected = _write_valid_inputs(module, tmp_path)
    completed = _run_module(module, *args)
    assert completed.returncode == 0
    assert completed.stderr == ""
    payload = json.loads(completed.stdout)
    for key, value in expected.items():
        assert payload[key] == value
