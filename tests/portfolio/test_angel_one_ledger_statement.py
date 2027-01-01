from __future__ import annotations

import hashlib
import json
import stat
from pathlib import Path
from typing import Any

import pytest
from statement_test_helpers import csv_bytes, single_sheet_xlsx, xlsx_bytes

from swing_trading_ai_assistant.portfolio import (
    angel_one_ledger_statement as ledger_stmt,
)
from swing_trading_ai_assistant.portfolio.errors import PortfolioError

HEADER = ["Date", "Narration", "Voucher No", "Debit", "Credit", "Balance"]
PREAMBLE = [
    ["Ledger Statement"],
    ["Client Code:", "SYNTH-CLIENT-7Q"],
    ["From Date:", "2026-12-01", "To Date:", "2026-12-09"],
    [],
]


def _rows() -> list[list[Any]]:
    return [
        ["2026-12-01", "Opening balance", "", "", "", "1000.00"],
        ["2026-12-02", "NEFT DEPOSIT REF FUNDS", "V1", "", "500.00", "1500.00"],
        ["2026-12-03", "AMC CHARGES", "V2", "10.00", "", "1490.00"],
        ["2026-12-04", "DP CHRG FOR DEBIT", "V3", "5.00", "", "1485.00"],
        ["2026-12-05", "INTEREST CREDIT", "", "", "1.25", "1486.25"],
        ["2026-12-06", "BROKERAGE STT GST", "V4", "2.25", "", "1484.00"],
        ["2026-12-07", "DIVIDEND RECEIPT", "V5", "", "4.00", "1488.00"],
        ["2026-12-08", "UPI WITHDRAW", "V6", "88.00", "", "1400.00"],
        ["2026-12-09", "MISCELLANEOUS ENTRY", "", "", "", "1400.00"],
    ]


def _workbook(rows: list[list[Any]] | None = None, *, preamble: bool = True) -> bytes:
    data = _rows() if rows is None else rows
    body = [*(PREAMBLE if preamble else []), HEADER, *data]
    return single_sheet_xlsx(body, sheet_name="Ledger")


def test_ledger_chronological_classification_totals_and_privacy() -> None:
    payload = _workbook()
    report = ledger_stmt.parse_ledger_statement(payload, source_format="xlsx")
    assert report["schema"] == ledger_stmt.LEDGER_STATEMENT_SCHEMA
    assert report["source_format"] == "xlsx"
    assert report["requires_human_confirmation"] is True
    assert report["ledger_mutated"] is False
    digest = hashlib.sha256(payload).hexdigest()
    assert report["source"]["sha256"] == digest
    assert report["source"]["receipt"] == f"angel-one-ledger-statement-sha256:{digest}"
    summary = report["summary"]
    assert summary["row_count"] == 9
    assert summary["total_debit_paise"] == 10_525
    assert summary["total_credit_paise"] == 50_525
    assert summary["net_cash_flow_paise"] == 40_000
    assert summary["opening_balance_before_first_row_paise"] == 100_000
    assert summary["closing_balance_paise"] == 140_000
    assert summary["statement_date_order"] == "ASCENDING_OR_EQUAL_PRESENTED"
    assert summary["client_code_present"] is True
    assert summary["client_code_redacted"] is True
    assert summary["from_date"] == "2026-12-01"
    assert summary["to_date"] == "2026-12-09"
    assert summary["entry_kind_counts"] == {
        "AMC_CHARGE": 1,
        "BROKERAGE_OR_TRADING_CHARGE": 1,
        "DIVIDEND_OR_CORPORATE": 1,
        "DP_CHARGE": 1,
        "FUNDS_DEPOSIT": 1,
        "FUNDS_WITHDRAWAL": 1,
        "INTEREST": 1,
        "OTHER_LEDGER_ENTRY": 2,
    }
    entries = report["entries"]
    assert [entry["entry_kind"] for entry in entries] == [
        "OTHER_LEDGER_ENTRY",
        "FUNDS_DEPOSIT",
        "AMC_CHARGE",
        "DP_CHARGE",
        "INTEREST",
        "BROKERAGE_OR_TRADING_CHARGE",
        "DIVIDEND_OR_CORPORATE",
        "FUNDS_WITHDRAWAL",
        "OTHER_LEDGER_ENTRY",
    ]
    assert all(entry["allocation"] is None for entry in entries)
    assert all(entry["ownership_confirmation_required"] is False for entry in entries)
    assert all(entry["is_fill"] is False for entry in entries)
    assert all(entry["entry_scope"] == "ACCOUNT_CASH_LEDGER" for entry in entries)
    assert entries[1]["voucher_ref"] == "V1"
    assert entries[0]["voucher_ref"] is None
    assert entries[0]["entry_index"] == 1
    assert entries[0]["debit_paise"] == 0
    assert entries[0]["credit_paise"] == 0
    serialized = ledger_stmt.canonical_json(report)
    assert "SYNTH-CLIENT-7Q" not in serialized
    assert "NEFT DEPOSIT REF FUNDS" not in serialized
    assert "SYNTH-CLIENT-7Q" not in json.dumps(report, sort_keys=True)


def test_ledger_reverse_chronological_is_reversed_to_chronological() -> None:
    rows = list(reversed(_rows()))
    report = ledger_stmt.parse_ledger_statement(_workbook(rows), source_format="xlsx")
    summary = report["summary"]
    assert summary["statement_date_order"] == "DESCENDING_REVERSED"
    assert summary["opening_balance_before_first_row_paise"] == 100_000
    assert summary["closing_balance_paise"] == 140_000
    assert [entry["session"] for entry in report["entries"]] == [
        f"2026-12-{day:02d}" for day in range(1, 10)
    ]
    assert report["entries"][0]["entry_index"] == 1
    assert report["entries"][0]["entry_kind"] == "OTHER_LEDGER_ENTRY"


def test_ledger_equal_adjacent_dates_presented_chain_rules() -> None:
    rows = [
        ["2026-12-02", "SECOND DAY", "", "10.00", "", "990.00"],
        ["2026-12-02", "FIRST DAY", "", "", "20.00", "1010.00"],
        ["2026-12-01", "OPENING", "", "", "", "1000.00"],
    ]
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.parse_ledger_statement(_workbook(rows), source_format="xlsx")
    assert exc.value.code == "LEDGER_BALANCE_MISMATCH"
    presented = [
        ["2026-12-02", "EARLIER IN PRESENTED ORDER", "", "", "10.00", "1010.00"],
        ["2026-12-02", "LATER IN PRESENTED ORDER", "", "", "20.00", "1030.00"],
        ["2026-12-01", "OLDER ENTRY", "", "10.00", "", "1020.00"],
    ]
    report = ledger_stmt.parse_ledger_statement(
        _workbook(presented), source_format="xlsx"
    )
    assert (
        report["summary"]["statement_date_order"] == "DESCENDING_EQUAL_DATES_PRESENTED"
    )
    assert report["summary"]["closing_balance_paise"] == 102_000
    assert report["summary"]["opening_balance_before_first_row_paise"] == 100_000


def test_ledger_balance_chain_off_by_one_and_other_failures() -> None:
    rows = _rows()
    rows[3][5] = "1485.01"
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.parse_ledger_statement(_workbook(rows), source_format="xlsx")
    assert exc.value.code == "LEDGER_BALANCE_MISMATCH"

    non_monotonic = [
        ["2026-12-02", "A", "", "", "", "100.00"],
        ["2026-12-01", "B", "", "", "", "100.00"],
        ["2026-12-03", "C", "", "", "", "100.00"],
    ]
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.parse_ledger_statement(
            _workbook(non_monotonic), source_format="xlsx"
        )
    assert exc.value.code == "MALFORMED_RESPONSE"

    both_sides = [["2026-12-01", "BOTH", "", "1.00", "1.00", "1000.00"]]
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.parse_ledger_statement(_workbook(both_sides), source_format="xlsx")
    assert exc.value.code == "MALFORMED_RESPONSE"

    negative_debit = [["2026-12-01", "BAD", "", "-1.00", "", "1000.00"]]
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.parse_ledger_statement(
            _workbook(negative_debit), source_format="xlsx"
        )
    assert exc.value.code == "MALFORMED_RESPONSE"

    blank_narration = [["2026-12-01", "", "", "", "", "1000.00"]]
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.parse_ledger_statement(
            _workbook(blank_narration), source_format="xlsx"
        )
    assert exc.value.code == "MALFORMED_RESPONSE"

    no_rows = _workbook([])
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.parse_ledger_statement(no_rows, source_format="xlsx")
    assert exc.value.code == "MALFORMED_RESPONSE"

    trailing_total = [*_rows(), ["Total", "", "", "", "", "1400.00"]]
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.parse_ledger_statement(
            _workbook(trailing_total), source_format="xlsx"
        )
    assert exc.value.code == "MALFORMED_RESPONSE"

    bad_date = [["2026-13-01", "BAD", "", "", "", "1000.00"]]
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.parse_ledger_statement(_workbook(bad_date), source_format="xlsx")
    assert exc.value.code == "MALFORMED_RESPONSE"


def test_ledger_balance_suffixes_and_invalid_forms() -> None:
    rows = [
        ["2026-12-01", "OPENING", "", "", "", "1000.00 Cr"],
        ["2026-12-02", "DEBIT", "", "1001.00", "", "1.00 Dr"],
    ]
    report = ledger_stmt.parse_ledger_statement(_workbook(rows), source_format="xlsx")
    assert report["entries"][0]["balance_paise"] == 100_000
    assert report["entries"][1]["balance_paise"] == -100
    assert report["summary"]["opening_balance_before_first_row_paise"] == 100_000
    assert report["summary"]["closing_balance_paise"] == -100
    plain = [
        ["2026-12-01", "OPEN", "", "", "", "-1.00"],
        ["2026-12-02", "CREDIT", "", "", "2.00", "1.00"],
    ]
    assert (
        ledger_stmt.parse_ledger_statement(_workbook(plain), source_format="xlsx")[
            "entries"
        ][0]["balance_paise"]
        == -100
    )
    assert ledger_stmt.parse_ledger_balance("1.00CR") == 100
    assert ledger_stmt.parse_ledger_balance("1.00 Dr.") == -100
    for bad in ("", "100.00 XX", "-1.00 Cr", "NaN", "1.005"):
        with pytest.raises(PortfolioError) as exc:
            ledger_stmt.parse_ledger_balance(bad)
        assert exc.value.code == "MALFORMED_RESPONSE"


def test_ledger_alias_conflict_and_missing_columns() -> None:
    header = ["Date", "Description", "Debit", "Dr", "Credit", "Balance"]
    rows = [["2026-12-01", "ENTRY", "1.00", "1.00", "", "99.00"]]
    report = ledger_stmt.parse_ledger_statement(
        single_sheet_xlsx([header, *rows]), source_format="xlsx"
    )
    assert report["summary"]["row_count"] == 1
    conflict = [["2026-12-01", "ENTRY", "1.00", "2.00", "", "99.00"]]
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.parse_ledger_statement(
            single_sheet_xlsx([header, *conflict]), source_format="xlsx"
        )
    assert exc.value.code == "CONFLICTING_FIELD_ALIAS"
    for missing in ("Date", "Debit", "Credit", "Balance"):
        header_missing = [column for column in HEADER if column != missing]
        with pytest.raises(PortfolioError) as exc:
            ledger_stmt.parse_ledger_statement(
                single_sheet_xlsx([header_missing]), source_format="xlsx"
            )
        assert exc.value.code == "UNSUPPORTED_SCHEMA"


def test_ledger_csv_and_multisheet_and_load_dispatch(tmp_path: Path) -> None:
    csv_payload = csv_bytes([*PREAMBLE, HEADER, *_rows()])
    report = ledger_stmt.parse_ledger_statement(csv_payload, source_format="csv")
    assert report["source_format"] == "csv"
    assert report["summary"]["row_count"] == 9
    spread = xlsx_bytes(
        [("Notes", [["hello"]]), ("Ledger", [*PREAMBLE, HEADER, *_rows()])]
    )
    assert (
        ledger_stmt.parse_ledger_statement(spread, source_format="xlsx")["summary"][
            "row_count"
        ]
        == 9
    )
    csv_path = tmp_path / "ledger.csv"
    csv_path.write_bytes(csv_payload)
    assert ledger_stmt.load_ledger_statement(csv_path)["source_format"] == "csv"
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.parse_ledger_statement(b"x", source_format="pdf")
    assert exc.value.code == "UNSUPPORTED_SCHEMA"
    invalid = single_sheet_xlsx([["nothing"]])
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.parse_ledger_statement(invalid, source_format="xlsx")
    assert exc.value.code == "UNSUPPORTED_SCHEMA"


def test_ledger_entry_kind_direct_and_zero_direction_bank() -> None:
    assert (
        ledger_stmt.classify_ledger_entry(
            "BANK CHARGE ZERO", debit_paise=0, credit_paise=0
        )
        == "OTHER_LEDGER_ENTRY"
    )
    assert (
        ledger_stmt.classify_ledger_entry(
            "bank transfer deposit", debit_paise=0, credit_paise=10
        )
        == "FUNDS_DEPOSIT"
    )
    assert (
        ledger_stmt.classify_ledger_entry(
            "BANK TRANSFER WITHDRAW", debit_paise=10, credit_paise=0
        )
        == "FUNDS_WITHDRAWAL"
    )
    assert (
        ledger_stmt.classify_ledger_entry(
            "AMC DP CHARGE", debit_paise=10, credit_paise=0
        )
        == "AMC_CHARGE"
    )
    assert (
        ledger_stmt.classify_ledger_entry(
            "ANNUAL MAINTENANCE", debit_paise=10, credit_paise=0
        )
        == "AMC_CHARGE"
    )
    assert (
        ledger_stmt.classify_ledger_entry("DP CHARGE X", debit_paise=10, credit_paise=0)
        == "DP_CHARGE"
    )


def test_ledger_cli_and_output_dir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tmp_path.chmod(0o700)
    source = tmp_path / "ledger.xlsx"
    payload = _workbook()
    source.write_bytes(payload)
    assert ledger_stmt.main(["--input", str(source)]) == 0
    first = capsys.readouterr().out
    assert json.loads(first) == ledger_stmt.parse_ledger_statement(
        payload, source_format="xlsx"
    )
    assert ledger_stmt.main(["--input", str(source)]) == 0
    assert capsys.readouterr().out == first
    out_dir = tmp_path / "reports"
    assert ledger_stmt.main(["--input", str(source), "--output-dir", str(out_dir)]) == 0
    assert capsys.readouterr().out == ""
    digest = hashlib.sha256(payload).hexdigest()
    written = out_dir / f"ledger-statement-{digest[:16]}.json"
    assert written.read_text(encoding="utf-8") == first
    assert stat.S_IMODE(written.stat().st_mode) == 0o600
    assert stat.S_IMODE(out_dir.stat().st_mode) == 0o700
    assert ledger_stmt.main(["--input", str(source), "--output-dir", str(out_dir)]) == 0
    assert written.read_text(encoding="utf-8") == first
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"bad")
    assert ledger_stmt.main(["--input", str(bad)]) == 2
    err = capsys.readouterr().err
    assert str(tmp_path) not in err
    assert json.loads(err)["code"] == "MALFORMED_RESPONSE"


def test_ledger_report_writer_rejects_bad_digest(tmp_path: Path) -> None:
    out_dir = tmp_path / "out"
    for bad in (123, "short", "A" * 64, "g" * 64, "a" * 15 + "/", "../" * 20):
        with pytest.raises(PortfolioError) as exc:
            ledger_stmt.write_ledger_report({"source": {"sha256": bad}}, out_dir)
        assert exc.value.code == "MALFORMED_RESPONSE"
    assert not out_dir.exists()
    assert not any(tmp_path.iterdir())
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.write_ledger_report({"source": None}, out_dir)
    assert exc.value.code == "MALFORMED_RESPONSE"
    assert not out_dir.exists()
    assert not any(tmp_path.iterdir())


def test_ledger_multisheet_header_matched_failures_do_not_skip_to_valid_sheet(
    tmp_path: Path,
) -> None:
    tmp_path.chmod(0o700)
    valid_body = [*PREAMBLE, HEADER, *_rows()]
    valid_path = tmp_path / "valid-multisheet.xlsx"
    valid_path.write_bytes(xlsx_bytes([("Title", [["hello"]]), ("Ledger", valid_body)]))
    assert ledger_stmt.load_ledger_statement(valid_path)["summary"]["row_count"] == 9

    broken_debit = xlsx_bytes(
        [
            ("Broken", [HEADER, ["2026-12-01", "BAD", "", "-5.00", "", "1000.00"]]),
            ("Ledger", valid_body),
        ]
    )
    valid_path.write_bytes(broken_debit)
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.load_ledger_statement(valid_path)
    assert exc.value.code == "MALFORMED_RESPONSE"

    rows = _rows()
    rows[3][5] = "1485.01"
    broken_balance = xlsx_bytes(
        [("Broken", [*PREAMBLE, HEADER, *rows]), ("Ledger", valid_body)]
    )
    valid_path.write_bytes(broken_balance)
    with pytest.raises(PortfolioError) as exc:
        ledger_stmt.load_ledger_statement(valid_path)
    assert exc.value.code == "LEDGER_BALANCE_MISMATCH"
