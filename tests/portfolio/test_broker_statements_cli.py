from __future__ import annotations

import json
import stat
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from statement_test_helpers import (
    contract_charges,
    contract_note_document,
    csv_bytes,
    single_sheet_xlsx,
    smartapi_section_document,
    trades_report_document,
    trades_report_row,
)

from swing_trading_ai_assistant.portfolio import (
    angel_one_ledger_statement as ledger_stmt,
)
from swing_trading_ai_assistant.portfolio import (
    angel_one_pnl_statement as pnl_stmt,
)
from swing_trading_ai_assistant.portfolio import (
    angel_one_trades_xlsx as trades_xlsx,
)
from swing_trading_ai_assistant.portfolio import cli as cli_module
from swing_trading_ai_assistant.portfolio import statement_common as common
from swing_trading_ai_assistant.portfolio import tradebook_capture as capture
from swing_trading_ai_assistant.portfolio.records import TradeRecord, TradesSnapshot

SESSION_TEXT = "2026-12-18"


def _trades_xlsx() -> bytes:
    header = list(trades_xlsx.REQUIRED_COLUMNS)
    values = {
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
        "Date": "2026-12-18",
    }
    row = [values.get(column, "") for column in header]
    return single_sheet_xlsx([header, row], sheet_name="TradeBook And Charges")


def _ledger_xlsx() -> bytes:
    rows = [
        ["Date", "Narration", "Voucher No", "Debit", "Credit", "Balance"],
        ["2026-12-18", "NEFT DEPOSIT", "V1", "", "100.00", "100.00"],
    ]
    return single_sheet_xlsx(rows, sheet_name="Ledger")


def _pnl_xlsx() -> bytes:
    rows = [
        ["Segment", "Net P&L", "Turnover"],
        ["EQUITY", "50.00", "1000.00"],
        ["FUTURES", "-10.00", "200.00"],
    ]
    return single_sheet_xlsx(rows, sheet_name="P&L")


def _tradebook_snapshot() -> TradesSnapshot:
    return TradesSnapshot(
        rows=(
            TradeRecord(
                trade_id="TRD1",
                order_id="ORD1",
                symbol="SYNTH1",
                exchange="NSE",
                symbol_token="1001",  # noqa: S106 - synthetic token
                side="BUY",
                product_type="DELIVERY",
                quantity=Decimal("10"),
                price=Decimal("100.00"),
                trade_value=Decimal("1000.00"),
                reported_at="2026-12-18T10:15:00+05:30",
            ),
        ),
        limitations=(),
        retrieved_at="2026-12-18T10:30:00+00:00",
    )


class _OnlyTradesClient:
    def __init__(self, snapshot: Any) -> None:
        self._snapshot = snapshot
        self.calls: list[str] = []

    def trades(self) -> TradesSnapshot:
        self.calls.append("trades")
        if isinstance(self._snapshot, Exception):
            raise self._snapshot
        return self._snapshot

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"forbidden attribute access: {name}")


def _patch_open_client(
    monkeypatch: pytest.MonkeyPatch, client: _OnlyTradesClient
) -> SimpleNamespace:
    account = SimpleNamespace(account_id="angel-main", broker="ANGEL_ONE")
    monkeypatch.setattr(
        cli_module,
        "_open_client",
        lambda storage_root, account_id: (account, client),
    )
    return account


def test_import_trades_report_cli_and_alias(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tmp_path.chmod(0o700)
    source = tmp_path / "trades.xlsx"
    source.write_bytes(_trades_xlsx())
    for command in ("import-trades-report", "import-trades-xlsx"):
        assert cli_module.main([command, "--input", str(source)]) == 0
        output = capsys.readouterr().out
        report = json.loads(output)
        assert report["schema"] == trades_xlsx.TRADES_REPORT_SCHEMA
        assert report["source_format"] == "xlsx"
    output_file = tmp_path / "trades-report.json"
    assert (
        cli_module.main(
            [
                "import-trades-report",
                "--input",
                str(source),
                "--output",
                str(output_file),
                "--output-kind",
                "reconciliation-feed",
            ]
        )
        == 0
    )
    assert stat.S_IMODE(output_file.stat().st_mode) == 0o600
    feed = json.loads(output_file.read_text(encoding="utf-8"))
    assert feed["schema"] == trades_xlsx.RECONCILIATION_FEED_SCHEMA
    assert capsys.readouterr().out == ""
    assert (
        cli_module.main(
            ["import-trades-report", "--input", str(tmp_path / "missing.xlsx")]
        )
        == 2
    )
    err = capsys.readouterr().err
    assert json.loads(err)["error_code"] == "IO_ERROR"
    assert str(tmp_path) not in err


def test_import_ledger_and_pnl_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tmp_path.chmod(0o700)
    ledger_source = tmp_path / "ledger.xlsx"
    ledger_source.write_bytes(_ledger_xlsx())
    assert (
        cli_module.main(["import-ledger-statement", "--input", str(ledger_source)]) == 0
    )
    ledger_report = json.loads(capsys.readouterr().out)
    assert ledger_report["schema"] == ledger_stmt.LEDGER_STATEMENT_SCHEMA
    ledger_dir = tmp_path / "ledger-out"
    assert (
        cli_module.main(
            [
                "import-ledger-statement",
                "--input",
                str(ledger_source),
                "--output-dir",
                str(ledger_dir),
            ]
        )
        == 0
    )
    assert capsys.readouterr().out == ""
    ledger_files = list(ledger_dir.glob("ledger-statement-*.json"))
    assert len(ledger_files) == 1
    assert stat.S_IMODE(ledger_files[0].stat().st_mode) == 0o600

    pnl_source = tmp_path / "pnl.xlsx"
    pnl_source.write_bytes(_pnl_xlsx())
    assert cli_module.main(["import-pnl-summary", "--input", str(pnl_source)]) == 0
    pnl_report = json.loads(capsys.readouterr().out)
    assert pnl_report["schema"] == pnl_stmt.PNL_SUMMARY_SCHEMA
    assert pnl_report["equity_segment_count"] == 1
    assert pnl_report["external_segment_count"] == 1
    pnl_dir = tmp_path / "pnl-out"
    assert (
        cli_module.main(
            [
                "import-pnl-summary",
                "--input",
                str(pnl_source),
                "--output-dir",
                str(pnl_dir),
            ]
        )
        == 0
    )
    assert capsys.readouterr().out == ""
    assert len(list(pnl_dir.glob("pnl-summary-*.json"))) == 1


def test_reconcile_statements_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tmp_path.chmod(0o700)
    trades = trades_report_document(rows=[trades_report_row()])
    smartapi = smartapi_section_document()
    contract = contract_note_document()
    trades_path = tmp_path / "trades-report.json"
    trades_path.write_text(json.dumps(trades), encoding="utf-8")
    smart_path = tmp_path / "smartapi.json"
    smart_path.write_text(json.dumps(smartapi), encoding="utf-8")
    contract_path = tmp_path / "contract.json"
    contract_path.write_text(json.dumps(contract), encoding="utf-8")
    args = [
        "reconcile-statements",
        "--trades-report",
        str(trades_path),
        "--smartapi-trades-json",
        str(smart_path),
        "--contract-note-report",
        str(contract_path),
        "--account-label",
        "SYNTH_ACC",
    ]
    assert cli_module.main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "RECONCILED"
    assert report["account_label"] == "SYNTH_ACC"
    out_dir = tmp_path / "recon-out"
    assert cli_module.main([*args, "--output-dir", str(out_dir)]) == 0
    assert capsys.readouterr().out == ""
    files = list(out_dir.glob("reconciliation-*.json"))
    assert len(files) == 1
    assert stat.S_IMODE(files[0].stat().st_mode) == 0o600
    assert json.loads(files[0].read_text(encoding="utf-8"))["status"] == "RECONCILED"
    assert (
        cli_module.main(["reconcile-statements", "--account-label", "bad label"]) == 2
    )
    err = capsys.readouterr().err
    assert json.loads(err)["error_code"] == "INVALID_ARGUMENT"
    assert (
        cli_module.main(
            ["reconcile-statements", "--trades-report", str(tmp_path / "missing.json")]
        )
        == 2
    )
    err = capsys.readouterr().err
    assert json.loads(err)["error_code"] == "IO_ERROR"
    assert str(tmp_path) not in err


def test_capture_tradebook_close_cli_via_open_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tmp_path.chmod(0o700)
    client = _OnlyTradesClient(_tradebook_snapshot())
    account = _patch_open_client(monkeypatch, client)
    monkeypatch.setattr(
        cli_module,
        "_now_utc",
        lambda: datetime(2026, 12, 18, 16, 0, tzinfo=capture.IST_TZ),
    )
    args = [
        "capture-tradebook-close",
        "--storage-root",
        str(tmp_path),
        "--account",
        "angel-main",
        "--session",
        SESSION_TEXT,
    ]
    assert cli_module.main(args) == 0
    receipt = json.loads(capsys.readouterr().out)
    assert account.account_id == "angel-main"
    assert receipt["schema"] == capture.TRADEBOOK_CAPTURE_SCHEMA
    assert receipt["account_label"] == "angel-main"
    assert receipt["row_count"] == 1
    assert client.calls == ["trades"]
    capture_dir = tmp_path / "tradebook-close-captures"
    files = list(capture_dir.glob("tradebook-close-2026-12-18-*.json"))
    assert len(files) == 1
    assert stat.S_IMODE(files[0].stat().st_mode) == 0o600
    assert files[0].read_text(encoding="utf-8") == common.canonical_json(receipt)
    assert cli_module.main(args) == 0
    assert json.loads(capsys.readouterr().out) == receipt
    assert len(list(capture_dir.glob("tradebook-close-*.json"))) == 1

    monkeypatch.setattr(
        cli_module,
        "_now_utc",
        lambda: datetime(2026, 12, 18, 15, 0, tzinfo=capture.IST_TZ),
    )
    assert cli_module.main(args) == 2
    assert json.loads(capsys.readouterr().err)["error_code"] == "INVALID_ARGUMENT"
    assert len(list(capture_dir.glob("tradebook-close-*.json"))) == 1
    monkeypatch.setattr(
        cli_module,
        "_now_utc",
        lambda: datetime(2026, 12, 18, 16, 0, tzinfo=capture.IST_TZ),
    )
    bad_session = [*args[:-1], "not-a-date"]
    assert cli_module.main(bad_session) == 2
    assert json.loads(capsys.readouterr().err)["error_code"] == "INVALID_ARGUMENT"
    weekend = [*args[:-1], "2026-12-19"]
    assert cli_module.main(weekend) == 2
    err = capsys.readouterr().err
    assert json.loads(err)["error_code"] == "INVALID_ARGUMENT"
    assert "weekday" in json.loads(err)["message"]


def test_sentinel_ledger_json_never_opened_or_mutated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tmp_path.chmod(0o700)
    sentinel = tmp_path / "ledger.json"
    sentinel.write_text('{"sentinel": true}\n', encoding="utf-8")
    sentinel.chmod(0o600)
    before_bytes = sentinel.read_bytes()
    before_mode = stat.S_IMODE(sentinel.stat().st_mode)
    before_mtime = sentinel.stat().st_mtime_ns

    trades_payload = _trades_xlsx()
    ledger_payload = _ledger_xlsx()
    pnl_payload = _pnl_xlsx()
    trades_doc = trades_report_document(rows=[trades_report_row()])
    contract_doc = contract_note_document(
        charges=contract_charges(total_fee_paise=3_360)
    )
    smartapi_doc = smartapi_section_document()
    from swing_trading_ai_assistant.portfolio import (  # noqa: PLC0415
        statement_reconciliation as recon,
    )

    original_open = Path.open

    def guarded_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        if self.resolve() == sentinel.resolve():
            raise AssertionError("sentinel ledger.json was opened")
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    trades_report = trades_xlsx.parse_trades_report(
        trades_payload, source_format="xlsx"
    )
    ledger_stmt.parse_ledger_statement(ledger_payload, source_format="xlsx")
    pnl_stmt.parse_pnl_statement(pnl_payload, source_format="xlsx")
    recon_report = recon.reconcile_statement_sources(
        trades_reports=[trades_doc],
        contract_note_reports=[contract_doc],
        smartapi_trade_documents=[smartapi_doc],
    )
    assert recon_report["status"] == "RECONCILED"
    common.write_private_json(trades_report, tmp_path / "out" / "trades.json")
    common.write_immutable_receipt(
        recon_report, tmp_path / "out" / "recon", "report.json"
    )
    monkeypatch.undo()
    assert sentinel.read_bytes() == before_bytes
    assert stat.S_IMODE(sentinel.stat().st_mode) == before_mode
    assert sentinel.stat().st_mtime_ns == before_mtime


def test_sentinel_guard_script_style_ledger_mismatch_exit_two(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tmp_path.chmod(0o700)
    csv_payload = csv_bytes(
        [
            ["Date", "Narration", "Debit", "Credit", "Balance"],
            ["2026-12-01", "OPEN", "", "", "100.00"],
            ["2026-12-02", "MOVE", "1.00", "", "98.99"],
        ]
    )
    source = tmp_path / "ledger.csv"
    source.write_bytes(csv_payload)
    assert cli_module.main(["import-ledger-statement", "--input", str(source)]) == 2
    err = capsys.readouterr().err
    assert json.loads(err)["error_code"] == "LEDGER_BALANCE_MISMATCH"
    assert str(tmp_path) not in err
    conflict_payload = csv_bytes(
        [
            ["Date", "Narration", "Debit", "Dr", "Credit", "Balance"],
            ["2026-12-01", "OPEN", "1.00", "2.00", "", "100.00"],
        ]
    )
    conflict_source = tmp_path / "conflict.csv"
    conflict_source.write_bytes(conflict_payload)
    assert (
        cli_module.main(["import-ledger-statement", "--input", str(conflict_source)])
        == 2
    )
    assert (
        json.loads(capsys.readouterr().err)["error_code"] == "CONFLICTING_FIELD_ALIAS"
    )
