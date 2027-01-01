from __future__ import annotations

import hashlib
import json
import stat
from pathlib import Path
from typing import Any

import pytest
from statement_test_helpers import csv_bytes, single_sheet_xlsx, xlsx_bytes

from swing_trading_ai_assistant.portfolio import angel_one_pnl_statement as pnl_stmt
from swing_trading_ai_assistant.portfolio.errors import PortfolioError

HEADER = [
    "Segment",
    "Realized P&L",
    "Unrealized P&L",
    "Net P&L",
    "Total Charges",
    "Turnover",
]
PREAMBLE = [
    ["Profit and Loss Statement"],
    ["Client Code:", "SYNTH-CLIENT-7Q"],
    ["From Date:", "2026-12-01", "To Date:", "2026-12-18"],
]


def _rows() -> list[list[Any]]:
    return [
        ["EQUITY", "100.25", "-5.50", "94.75", "20.00", "10000.00"],
        ["NSE", "0.00", "0.00", "0.00", "0.00", "0.00"],
        ["DERIVATIVES", "-10.00", "2.00", "-8.00", "1.50", "500.00"],
        ["F&O", "-1.00", "-1.00", "-2.00", "0.25", "50.00"],
    ]


def _workbook(
    rows: list[list[Any]] | None = None, *, header: list[str] | None = None
) -> bytes:
    body = [
        *PREAMBLE,
        HEADER if header is None else header,
        *(_rows() if rows is None else rows),
    ]
    return single_sheet_xlsx(body, sheet_name="P&L")


def test_pnl_classification_metrics_and_privacy() -> None:
    payload = _workbook()
    report = pnl_stmt.parse_pnl_statement(payload, source_format="xlsx")
    assert report["schema"] == pnl_stmt.PNL_SUMMARY_SCHEMA
    assert report["source_format"] == "xlsx"
    assert report["requires_human_confirmation"] is True
    assert report["ledger_mutated"] is False
    digest = hashlib.sha256(payload).hexdigest()
    assert report["source"]["receipt"] == f"angel-one-pnl-summary-sha256:{digest}"
    assert report["equity_segment_count"] == 2
    assert report["external_segment_count"] == 2
    summary = report["summary"]
    assert summary["row_count"] == 4
    assert summary["equity_segment_count"] == 2
    assert summary["external_segment_count"] == 2
    assert summary["client_code_present"] is True
    assert summary["client_code_redacted"] is True
    assert summary["from_date"] == "2026-12-01"
    assert summary["to_date"] == "2026-12-18"
    rows = report["segment_rows"]
    assert len(rows) == 4
    equity = rows[0]
    assert equity["segment_label"] == "EQUITY"
    assert equity["classification"] == "EQUITY_SUMMARY_UNATTRIBUTED"
    assert equity["allocation"] is None
    assert equity["ownership_confirmation_required"] is False
    assert equity["summary_only"] is True
    assert equity["is_fill"] is False
    assert equity["realized_pnl_paise"] == 10_025
    assert equity["unrealized_pnl_paise"] == -550
    assert equity["net_pnl_paise"] == 9_475
    assert equity["total_charges_paise"] == 2_000
    assert equity["turnover_paise"] == 1_000_000
    assert rows[1]["classification"] == "EQUITY_SUMMARY_UNATTRIBUTED"
    assert rows[1]["net_pnl_paise"] == 0
    assert rows[2]["classification"] == "EXTERNAL"
    assert rows[2]["allocation"] is None
    assert rows[2]["ownership_confirmation_required"] is False
    assert rows[2]["net_pnl_paise"] == -800
    assert rows[3]["classification"] == "EXTERNAL"
    serialized = pnl_stmt.canonical_json(report)
    assert "SYNTH-CLIENT-7Q" not in serialized
    assert "SYNTH-CLIENT-7Q" not in json.dumps(report, sort_keys=True)


def test_pnl_missing_column_is_null_not_zero() -> None:
    header = ["Segment", "Net PnL"]
    rows = [["EQUITY", "0.00"], ["COMMODITY", "-5.00"]]
    report = pnl_stmt.parse_pnl_statement(
        _workbook(rows, header=header), source_format="xlsx"
    )
    equity = report["segment_rows"][0]
    assert equity["net_pnl_paise"] == 0
    assert equity["realized_pnl_paise"] is None
    assert equity["unrealized_pnl_paise"] is None
    assert equity["total_charges_paise"] is None
    assert equity["turnover_paise"] is None
    assert report["segment_rows"][1]["classification"] == "EXTERNAL"


def test_pnl_strict_unknown_columns_and_allow_flag() -> None:
    header = [*HEADER, "Extra Column"]
    rows = [["EQUITY", "1.00", "0.00", "1.00", "0.00", "100.00", "ignored"]]
    with pytest.raises(PortfolioError) as exc:
        pnl_stmt.parse_pnl_statement(
            _workbook(rows, header=header), source_format="xlsx"
        )
    assert exc.value.code == "UNSUPPORTED_SCHEMA"
    report = pnl_stmt.parse_pnl_statement(
        _workbook(rows, header=header),
        source_format="xlsx",
        allow_extra_columns=True,
    )
    assert report["summary"]["row_count"] == 1


def test_pnl_alias_conflict_and_schema_failures() -> None:
    header = ["Segment", "Realized P&L", "Realised P&L", "Net P&L"]
    equal = [["EQUITY", "1.00", "1.00", "1.00"]]
    assert (
        pnl_stmt.parse_pnl_statement(
            _workbook(equal, header=header), source_format="xlsx"
        )["segment_rows"][0]["realized_pnl_paise"]
        == 100
    )
    conflict = [["EQUITY", "1.00", "2.00", "1.00"]]
    with pytest.raises(PortfolioError) as exc:
        pnl_stmt.parse_pnl_statement(
            _workbook(conflict, header=header), source_format="xlsx"
        )
    assert exc.value.code == "CONFLICTING_FIELD_ALIAS"
    with pytest.raises(PortfolioError) as exc:
        pnl_stmt.parse_pnl_statement(
            _workbook([["1.00"]], header=["Net P&L"]), source_format="xlsx"
        )
    assert exc.value.code == "UNSUPPORTED_SCHEMA"
    with pytest.raises(PortfolioError) as exc:
        pnl_stmt.parse_pnl_statement(
            _workbook([["EQUITY"]], header=["Segment"]), source_format="xlsx"
        )
    assert exc.value.code == "UNSUPPORTED_SCHEMA"
    with pytest.raises(PortfolioError) as exc:
        pnl_stmt.parse_pnl_statement(
            _workbook([["", "1.00"]], header=["Segment", "Net P&L"]),
            source_format="xlsx",
        )
    assert exc.value.code == "UNSUPPORTED_SCHEMA"


def test_pnl_value_validation_and_empty_rows() -> None:
    for value, code in (
        ("not-a-number", "MALFORMED_RESPONSE"),
        ("1.001", "MALFORMED_RESPONSE"),
        ("-1.00", "MALFORMED_RESPONSE"),
        ("", "MALFORMED_RESPONSE"),
    ):
        with pytest.raises(PortfolioError) as exc:
            pnl_stmt.parse_pnl_statement(
                _workbook([["EQUITY", value]], header=["Segment", "Total Charges"]),
                source_format="xlsx",
            )
        assert exc.value.code == code
    with pytest.raises(PortfolioError) as exc:
        pnl_stmt.parse_pnl_statement(
            _workbook([], header=["Segment", "Net P&L"]), source_format="xlsx"
        )
    assert exc.value.code == "MALFORMED_RESPONSE"
    total_row = _workbook(
        [["TOTAL", "1.00", "0.00", "1.00", "0.00", "100.00"]],
        header=["Segment", "Net P&L"],
    )
    with pytest.raises(PortfolioError) as exc:
        pnl_stmt.parse_pnl_statement(total_row, source_format="xlsx")
    assert exc.value.code == "MALFORMED_RESPONSE"


def test_pnl_csv_multisheet_and_load(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_payload = csv_bytes([*PREAMBLE, HEADER, *_rows()])
    report = pnl_stmt.parse_pnl_statement(csv_payload, source_format="csv")
    assert report["source_format"] == "csv"
    assert report["summary"]["row_count"] == 4
    spread = xlsx_bytes(
        [("Notes", [["hello"]]), ("P&L", [*PREAMBLE, HEADER, *_rows()])]
    )
    assert (
        pnl_stmt.parse_pnl_statement(spread, source_format="xlsx")["summary"][
            "row_count"
        ]
        == 4
    )
    csv_path = tmp_path / "pnl.csv"
    csv_path.write_bytes(csv_payload)
    assert pnl_stmt.load_pnl_statement(csv_path)["source_format"] == "csv"
    with pytest.raises(PortfolioError) as exc:
        pnl_stmt.load_pnl_statement(csv_path, fmt="pdf")
    assert exc.value.code == "INVALID_ARGUMENT"
    with pytest.raises(PortfolioError) as exc:
        pnl_stmt.parse_pnl_statement(b"x", source_format="pdf")
    assert exc.value.code == "UNSUPPORTED_SCHEMA"

    xlsx_path = tmp_path / "pnl.xlsx"
    xlsx_path.write_bytes(_workbook())
    assert pnl_stmt.main(["--input", str(xlsx_path)]) == 0
    first = capsys.readouterr().out
    assert json.loads(first) == pnl_stmt.parse_pnl_statement(
        _workbook(), source_format="xlsx"
    )
    out_dir = tmp_path / "reports"
    tmp_path.chmod(0o700)
    assert pnl_stmt.main(["--input", str(xlsx_path), "--output-dir", str(out_dir)]) == 0
    digest = hashlib.sha256(_workbook()).hexdigest()
    written = out_dir / f"pnl-summary-{digest[:16]}.json"
    assert written.read_text(encoding="utf-8") == first
    assert stat.S_IMODE(written.stat().st_mode) == 0o600
    extra_header = [*HEADER, "Extra"]
    extra_source = tmp_path / "extra.xlsx"
    extra_source.write_bytes(
        _workbook(
            [["EQUITY", "1.00", "0.00", "1.00", "0.00", "100.00", "x"]],
            header=extra_header,
        )
    )
    assert pnl_stmt.main(["--input", str(extra_source)]) == 2
    assert capsys.readouterr().err
    assert pnl_stmt.main(["--input", str(extra_source), "--allow-extra-columns"]) == 0
    capsys.readouterr()
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"bad")
    assert pnl_stmt.main(["--input", str(bad)]) == 2
    err = capsys.readouterr().err
    assert str(tmp_path) not in err
    assert json.loads(err)["code"] == "MALFORMED_RESPONSE"


def test_pnl_report_writer_rejects_bad_digest(tmp_path: Path) -> None:
    out_dir = tmp_path / "out"
    for bad in (1, "short", "A" * 64, "g" * 64, "a" * 15 + "/", "../" * 20):
        with pytest.raises(PortfolioError) as exc:
            pnl_stmt.write_pnl_report({"source": {"sha256": bad}}, out_dir)
        assert exc.value.code == "MALFORMED_RESPONSE"
    assert not out_dir.exists()
    assert not any(tmp_path.iterdir())
    with pytest.raises(PortfolioError) as exc:
        pnl_stmt.write_pnl_report({"source": "bad"}, out_dir)
    assert exc.value.code == "MALFORMED_RESPONSE"
    assert not out_dir.exists()
    assert not any(tmp_path.iterdir())


def test_pnl_multisheet_header_matched_failures_do_not_skip_to_valid_sheet(
    tmp_path: Path,
) -> None:
    tmp_path.chmod(0o700)
    valid_body = [*PREAMBLE, HEADER, *_rows()]
    valid_path = tmp_path / "valid-pnl-multisheet.xlsx"
    valid_path.write_bytes(xlsx_bytes([("Title", [["hello"]]), ("P&L", valid_body)]))
    assert pnl_stmt.load_pnl_statement(valid_path)["summary"]["row_count"] == 4

    extra_column = xlsx_bytes(
        [
            (
                "Broken",
                [
                    *PREAMBLE,
                    [*HEADER, "Extra"],
                    ["EQUITY", "1.00", "0.00", "1.00", "0.00", "100.00", "x"],
                ],
            ),
            ("P&L", valid_body),
        ]
    )
    valid_path.write_bytes(extra_column)
    with pytest.raises(PortfolioError) as exc:
        pnl_stmt.load_pnl_statement(valid_path)
    assert exc.value.code == "UNSUPPORTED_SCHEMA"

    blank_rows = xlsx_bytes(
        [
            ("Broken", [*PREAMBLE, HEADER, ["", "1.00", "0.00", "1.00", "0.00", "1"]]),
            ("P&L", valid_body),
        ]
    )
    valid_path.write_bytes(blank_rows)
    with pytest.raises(PortfolioError) as exc:
        pnl_stmt.load_pnl_statement(valid_path)
    assert exc.value.code == "UNSUPPORTED_SCHEMA"

    invalid_value = xlsx_bytes(
        [
            (
                "Broken",
                [
                    *PREAMBLE,
                    HEADER,
                    ["EQUITY", "bad", "0.00", "1.00", "0.00", "100.00"],
                ],
            ),
            ("P&L", valid_body),
        ]
    )
    valid_path.write_bytes(invalid_value)
    with pytest.raises(PortfolioError) as exc:
        pnl_stmt.load_pnl_statement(valid_path)
    assert exc.value.code == "MALFORMED_RESPONSE"
