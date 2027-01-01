from __future__ import annotations

import io
import json
import os
import stat
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
from statement_test_helpers import csv_bytes, single_sheet_xlsx, xlsx_bytes

from swing_trading_ai_assistant.portfolio import statement_common as common
from swing_trading_ai_assistant.portfolio import storage as storage_module
from swing_trading_ai_assistant.portfolio.errors import PortfolioError


def _code(exc: pytest.ExceptionInfo[PortfolioError]) -> str:
    return exc.value.code


def test_exact_paise_parser_accepts_exact_values() -> None:
    assert common.parse_paise_exact("0.01") == 1
    assert common.parse_paise_exact("100.00") == 10_000
    assert common.parse_paise_exact("1,234.56") == 123_456
    assert common.parse_paise_exact("1,234") == 123_400
    assert common.parse_paise_exact("1,23,456.78") == 12_345_678
    assert common.parse_paise_exact("12,34,567") == 123_456_700
    assert common.parse_paise_exact("1,23,45,678") == 1_234_567_800
    assert common.parse_paise_exact("0") == 0
    assert common.parse_paise_exact("0.00") == 0
    assert common.parse_paise_exact("", allow_blank=True) == 0
    assert common.parse_paise_exact("10000000000000000.00") == 10**18
    assert common.parse_signed_paise_exact("-1234.56") == -123_456
    assert common.parse_signed_paise_exact("1234.56") == 123_456
    assert common.parse_signed_paise_exact("-1,234.56") == -123_456
    assert common.parse_signed_paise_exact("-1,23,456.78") == -12_345_678
    assert common.parse_signed_paise_exact("-0.00") == 0
    assert common.parse_decimal_exact("0.01", allow_sign=True) == 1


@pytest.mark.parametrize(
    "parser",
    [
        common.parse_paise_exact,
        common.parse_signed_paise_exact,
        common.parse_quantity_exact,
    ],
)
@pytest.mark.parametrize(
    "value",
    [
        "1,23",
        "1,2.34",
        "1,2345",
        "12,34",
        ",123",
        "123,",
        "1,,234",
        "1,2",
        "1,2.0",
        "1.2,34",
        "-1,23",
    ],
)
def test_exact_parsers_reject_malformed_comma_grouping(value: str, parser: Any) -> None:
    with pytest.raises(PortfolioError) as exc:
        parser(value)
    assert _code(exc) == "MALFORMED_RESPONSE"


def test_csv_cell_length_bound_limit_and_limit_plus_one() -> None:
    limit = common.MAX_CELL_TEXT_LENGTH
    assert common.read_csv_rows(("x" * limit + "\n").encode()) == [["x" * limit]]
    with pytest.raises(PortfolioError) as exc:
        common.read_csv_rows(("x" * (limit + 1) + "\n").encode())
    assert _code(exc) == "MALFORMED_RESPONSE"


def test_validate_sha256_hex() -> None:
    digest = "a" * 64
    assert common.validate_sha256_hex(digest) == digest
    for bad in ("short", "A" * 64, "g" * 64, "a" * 15 + "/", "../" * 20, 123):
        with pytest.raises(PortfolioError) as exc:
            common.validate_sha256_hex(bad)
        assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.validate_sha256_hex("bad", "custom message")
    assert exc.value.message == "custom message"


@pytest.mark.parametrize(
    "value",
    [
        "1.005",
        "0.0100000000000000000000000001",
        "0.0100000000000000000000000000001",
        "0.0100000000000000000000000000000000000000001",
        "1e2",
        "1E-2",
        "NaN",
        "Infinity",
        "inf",
        "not-a-number",
        "1_000.00",
        "1.2.3",
        "1" * 41 + ".00",
        "0." + "0" * 19,
    ],
)
def test_exact_paise_parser_rejects_malformed_or_imprecise(value: str) -> None:
    with pytest.raises(PortfolioError) as exc:
        common.parse_paise_exact(value)
    assert _code(exc) == "MALFORMED_RESPONSE"


def test_exact_paise_parser_rejects_missing_negative_and_overflow() -> None:
    with pytest.raises(PortfolioError) as exc:
        common.parse_paise_exact("")
    assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.parse_paise_exact("-0.01")
    assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.parse_paise_exact("10000000000000000.01")
    assert _code(exc) == "MALFORMED_RESPONSE"


def test_exact_quantity_parser() -> None:
    assert common.parse_quantity_exact("10") == 10
    assert common.parse_quantity_exact("10.00") == 10
    assert common.parse_quantity_exact("1,000") == 1000
    assert common.parse_quantity_exact("1,234") == 1234
    assert common.parse_quantity_exact("1,23,456") == 123_456
    assert common.parse_quantity_exact("12,34,567") == 1_234_567
    assert common.parse_quantity_exact("1,23,45,678") == 12_345_678
    assert common.parse_quantity_exact("1,234.00") == 1234
    assert common.parse_quantity_exact("0", allow_zero=True) == 0
    assert common.parse_quantity_exact("0.0", allow_zero=True) == 0
    for bad in ("10.5", "abc", "1e2", "NaN", "10.", ""):
        with pytest.raises(PortfolioError) as exc:
            common.parse_quantity_exact(bad, allow_zero=True)
        assert _code(exc) == "MALFORMED_RESPONSE"
    for bad in ("-5", "-0.5"):
        with pytest.raises(PortfolioError) as exc:
            common.parse_quantity_exact(bad)
        assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.parse_quantity_exact("0")
    assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.parse_quantity_exact("1000000000000000001")
    assert _code(exc) == "MALFORMED_RESPONSE"


def test_date_parsers_and_timestamp_helpers() -> None:
    assert common.parse_date_value("2026-12-18") == date(2026, 12, 18)
    assert common.parse_date_value("18-12-2026") == date(2026, 12, 18)
    assert common.parse_date_value("18/12/2026") == date(2026, 12, 18)
    assert common.parse_date_value("1") == date(1900, 1, 1)
    assert common.parse_date_value("59") == date(1900, 2, 28)
    assert common.parse_date_value("61") == date(1900, 3, 1)
    assert common.parse_date_value("46374") == date(2026, 12, 18)
    assert common.parse_date_value("46374.75") == date(2026, 12, 18)
    assert common.parse_date_only("2026-12-18") == "2026-12-18"
    for bad in ("", "60", "0", "2958466", "31-02-2026", "2026-13-01", "abc"):
        with pytest.raises(PortfolioError) as exc:
            common.parse_date_value(bad)
        assert _code(exc) == "MALFORMED_RESPONSE"
    assert common.parse_iso_date_strict("2026-12-18") == date(2026, 12, 18)
    for bad in ("2026-12-18 ", "18-12-2026", 123):
        with pytest.raises(PortfolioError) as exc:
            common.parse_iso_date_strict(bad)
        assert _code(exc) == "MALFORMED_RESPONSE"
    parsed = common.parse_iso_aware_datetime("2026-12-18T10:15:00Z")
    assert parsed.tzinfo is not None
    assert common.to_ist(parsed).date() == date(2026, 12, 18)
    late = common.parse_iso_aware_datetime("2026-12-18T20:00:00Z")
    assert common.to_ist(late).date() == date(2026, 12, 19)
    for bad in (
        "2026-12-18T10:15:00",
        "2026-12-18",
        "10:15:00",
        "2026-13-40T10:15:00+05:30",
        "x" * 70,
        123,
    ):
        with pytest.raises(PortfolioError) as exc:
            common.parse_iso_aware_datetime(bad)
        assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.to_ist(datetime(2026, 12, 18, 10, 0))
    assert _code(exc) == "INVALID_ARGUMENT"


def test_sanitize_account_label_and_tokens() -> None:
    assert common.sanitize_text("  safe text  ") == "safe text"
    with pytest.raises(PortfolioError) as exc:
        common.sanitize_text("bad\x00text")
    assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.sanitize_text("x" * (common.MAX_TEXT_LENGTH + 1))
    assert _code(exc) == "MALFORMED_RESPONSE"
    assert common.normalize_header("  Voucher  No. ") == "voucher no"
    assert common.tokenize_label("f&o intraday") == "FOINTRADAY"
    assert common.validate_account_label("CN_ACCOUNT") == "CN_ACCOUNT"
    for bad in ("", " has space", "-bad", 123):
        with pytest.raises(PortfolioError) as exc:
            common.validate_account_label(bad)
        assert _code(exc) == "INVALID_ARGUMENT"


def test_header_resolution_conflict_and_widths() -> None:
    fields = (
        common.HeaderField("date", ("Date", "Posting Date")),
        common.HeaderField("debit", ("Debit", "Dr")),
        common.HeaderField("note", ("Narration", "Description"), required=False),
    )
    layout = common.resolve_header(["Posting Date", "Debit", "Description"], fields)
    assert layout.columns == {"date": (0,), "debit": (1,), "note": (2,)}
    assert (
        common.extract_field_value(["18-12-2026", "10.00", "hello"], layout, "debit")
        == "10.00"
    )
    assert common.extract_field_value(["18-12-2026", "10.00"], layout, "note") == ""
    with pytest.raises(PortfolioError) as exc:
        common.resolve_header(["Date", "Narration"], fields)
    assert _code(exc) == "UNSUPPORTED_SCHEMA"
    with pytest.raises(PortfolioError) as exc:
        common.resolve_header(["Date", "Date", "Debit"], fields)
    assert _code(exc) == "UNSUPPORTED_SCHEMA"
    dual = common.resolve_header(["Date", "Posting Date", "Debit", "Dr"], fields)
    assert dual.columns["date"] == (0, 1)
    with pytest.raises(PortfolioError) as exc:
        common.extract_field_value(["2026-12-18", "2026-12-19", "1"], dual, "date")
    assert _code(exc) == "CONFLICTING_FIELD_ALIAS"
    assert (
        common.extract_field_value(["2026-12-18", "2026-12-18", "1", "1"], dual, "date")
        == "2026-12-18"
    )
    rows = [["title"], ["Date", "Debit", "Dr"], ["2026-12-18", "1", "1"]]
    header_index, found = common.find_header_row(rows, fields)
    assert header_index == 1
    assert found.columns["debit"] == (1, 2)
    with pytest.raises(PortfolioError) as exc:
        common.find_header_row([["nothing here"]], fields)
    assert _code(exc) == "UNSUPPORTED_SCHEMA"
    common.validate_row_widths([["a", "b"], ["1", "2"]], 0)
    common.validate_row_widths([["a", "b"], ["1", "2", ""]], 0)
    with pytest.raises(PortfolioError) as exc:
        common.validate_row_widths([["a", "b"], ["1", "2", "x"]], 0)
    assert _code(exc) == "MALFORMED_RESPONSE"


def test_csv_reader_and_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = common.read_csv_rows("\ufeffa,b\n1,2\n".encode())
    assert rows == [["a", "b"], ["1", "2"]]
    assert common.read_statement_sheets(b"a,b\n1,2\n", "csv")[0][0] == "csv"
    with pytest.raises(PortfolioError) as exc:
        common.read_csv_rows(123)  # type: ignore[arg-type]
    assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.read_csv_rows(b"")
    assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.read_csv_rows(b"\xff\xfe")
    assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.read_csv_rows(b"a\x00b\n")
    assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.read_csv_rows(b'"unterminated\n')
    assert _code(exc) == "MALFORMED_RESPONSE"
    assert common.read_csv_rows(b"\n") == [[]]
    monkeypatch.setattr(common, "MAX_CSV_BYTES", 5)
    with pytest.raises(PortfolioError) as exc:
        common.read_csv_rows(b"a,b\n1,2\n")
    assert _code(exc) == "MALFORMED_RESPONSE"
    monkeypatch.setattr(common, "MAX_CSV_BYTES", 50 * 1024 * 1024)
    monkeypatch.setattr(common, "MAX_CSV_ROWS", 1)
    with pytest.raises(PortfolioError) as exc:
        common.read_csv_rows(b"a,b\n1,2\n")
    assert _code(exc) == "MALFORMED_RESPONSE"
    monkeypatch.setattr(common, "MAX_CSV_ROWS", 100_000)
    monkeypatch.setattr(common, "MAX_COLUMNS", 1)
    with pytest.raises(PortfolioError) as exc:
        common.read_csv_rows(b"a,b\n")
    assert _code(exc) == "MALFORMED_RESPONSE"
    monkeypatch.setattr(common, "MAX_COLUMNS", 200)
    with pytest.raises(PortfolioError) as exc:
        common.read_statement_sheets(b"a", "txt")
    assert _code(exc) == "UNSUPPORTED_SCHEMA"


def test_xlsx_reader_features_and_fallback() -> None:
    payload = single_sheet_xlsx(
        [
            ["Header", True],
            ["inline", "__inline__hello"],
            [12.5, "text"],
        ],
        sheet_name="Data",
    )
    workbook = common.read_xlsx_workbook(payload)
    assert list(workbook) == ["Data"]
    assert workbook["Data"][1] == ["inline", "hello"]
    assert workbook["Data"][2] == ["12.5", "text"]
    fallback = single_sheet_xlsx([["a", "b"]], include_workbook=False)
    assert list(common.read_xlsx_workbook(fallback).values())[0] == [["a", "b"]]
    multi = xlsx_bytes([("One", [["a"]]), ("Two", [["b"]])])
    assert list(common.read_xlsx_workbook(multi)) == ["One", "Two"]
    sheets = common.read_statement_sheets(payload, "xlsx")
    assert sheets[0][0] == "Data"


def test_xlsx_reader_rejects_date1904_and_malformed_packages() -> None:
    for flag in ("1", "true", "TRUE", "True"):
        payload = single_sheet_xlsx([["a"]], date1904=flag)
        with pytest.raises(PortfolioError) as exc:
            common.read_xlsx_workbook(payload)
        assert _code(exc) == "UNSUPPORTED_SCHEMA"
        assert exc.value.message == "date1904 workbooks are not supported"
    assert list(
        common.read_xlsx_workbook(single_sheet_xlsx([["a"]], date1904="0")).values()
    )
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(b"")
    assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(b"not-a-zip")
    assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(123)  # type: ignore[arg-type]
    assert _code(exc) == "MALFORMED_RESPONSE"
    dtd = single_sheet_xlsx(
        [["a"]],
        overrides={
            "xl/worksheets/sheet1.xml": (
                '<!DOCTYPE x [<!ENTITY e "boom">]>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                "<sheetData/></worksheet>"
            )
        },
    )
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(dtd)
    assert _code(exc) == "MALFORMED_RESPONSE"
    malformed = single_sheet_xlsx(
        [["a"]],
        overrides={"xl/worksheets/sheet1.xml": "<worksheet>"},
    )
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(malformed)
    assert _code(exc) == "MALFORMED_RESPONSE"
    no_sheet_data = single_sheet_xlsx(
        [["a"]],
        overrides={
            "xl/worksheets/sheet1.xml": (
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"/>'
            )
        },
    )
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(no_sheet_data)
    assert _code(exc) == "MALFORMED_RESPONSE"
    no_worksheets = io.BytesIO()
    with zipfile.ZipFile(no_worksheets, "w") as archive:
        archive.writestr(
            "xl/workbook.xml",
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheets/></workbook>',
        )
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(no_worksheets.getvalue())
    assert _code(exc) == "MALFORMED_RESPONSE"


def test_xlsx_reader_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = single_sheet_xlsx([["a", "b"]])
    monkeypatch.setattr(common, "MAX_XLSX_BYTES", 10)
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(payload)
    assert _code(exc) == "MALFORMED_RESPONSE"
    monkeypatch.setattr(common, "MAX_XLSX_BYTES", 16_000_000)
    monkeypatch.setattr(common, "MAX_ZIP_ENTRIES", 2)
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(payload)
    assert _code(exc) == "MALFORMED_RESPONSE"
    monkeypatch.setattr(common, "MAX_ZIP_ENTRIES", 256)
    monkeypatch.setattr(common, "MAX_XML_BYTES", 10)
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(payload)
    assert _code(exc) == "MALFORMED_RESPONSE"
    monkeypatch.setattr(common, "MAX_XML_BYTES", 64 * 1024 * 1024)
    monkeypatch.setattr(common, "MAX_TOTAL_UNCOMPRESSED_BYTES", 10)
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(payload)
    assert _code(exc) == "MALFORMED_RESPONSE"
    monkeypatch.setattr(common, "MAX_TOTAL_UNCOMPRESSED_BYTES", 256 * 1024 * 1024)
    monkeypatch.setattr(common, "MAX_XLSX_ROWS", 1)
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(single_sheet_xlsx([["a"], ["b"]]))
    assert _code(exc) == "MALFORMED_RESPONSE"
    monkeypatch.setattr(common, "MAX_XLSX_ROWS", 50_000)
    monkeypatch.setattr(common, "MAX_COLUMNS", 1)
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(single_sheet_xlsx([["a", "b"]]))
    assert _code(exc) == "MALFORMED_RESPONSE"
    monkeypatch.setattr(common, "MAX_COLUMNS", 200)
    monkeypatch.setattr(common, "MAX_SHARED_STRINGS", 0)
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(single_sheet_xlsx([["a"]]))
    assert _code(exc) == "MALFORMED_RESPONSE"
    monkeypatch.setattr(common, "MAX_SHARED_STRINGS", 100_000)
    monkeypatch.setattr(common, "MAX_CELL_TEXT_LENGTH", 2)
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(single_sheet_xlsx([["long"]]))
    assert _code(exc) == "MALFORMED_RESPONSE"


def test_xlsx_reader_malformed_cells_and_shared_strings() -> None:
    bad_index = single_sheet_xlsx(
        [["a"]],
        overrides={
            "xl/worksheets/sheet1.xml": (
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheetData><row r="1"><c r="A1" t="s"><v>9</v></c></row></sheetData>'
                "</worksheet>"
            )
        },
    )
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(bad_index)
    assert _code(exc) == "MALFORMED_RESPONSE"
    bad_ref = single_sheet_xlsx(
        [["a"]],
        overrides={
            "xl/worksheets/sheet1.xml": (
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheetData><row r="1"><c r="A"><v>1</v></c></row></sheetData>'
                "</worksheet>"
            )
        },
    )
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(bad_ref)
    assert _code(exc) == "MALFORMED_RESPONSE"
    bad_row = single_sheet_xlsx(
        [["a"]],
        overrides={
            "xl/worksheets/sheet1.xml": (
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheetData><row r="x"><c r="A1"><v>1</v></c></row></sheetData>'
                "</worksheet>"
            )
        },
    )
    with pytest.raises(PortfolioError) as exc:
        common.read_xlsx_workbook(bad_row)
    assert _code(exc) == "MALFORMED_RESPONSE"
    no_ref = single_sheet_xlsx(
        [["a"]],
        overrides={
            "xl/worksheets/sheet1.xml": (
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                "<sheetData><row><c><v>1</v></c></row></sheetData>"
                "</worksheet>"
            )
        },
    )
    assert common.read_xlsx_workbook(no_ref)


def test_json_object_parsing_and_file_reads(tmp_path: Path) -> None:
    assert common.parse_json_object(b'{"a": 1}') == {"a": 1}
    for payload in (b"[]", b"{", b'{"a": NaN}', b"", b"\xff", 123):
        with pytest.raises(PortfolioError) as exc:
            common.parse_json_object(payload)  # type: ignore[arg-type]
        assert _code(exc) == "MALFORMED_RESPONSE"
    path = tmp_path / "doc.json"
    path.write_text('{"a": 1}', encoding="utf-8")
    assert common.read_json_object(path) == {"a": 1}
    with pytest.raises(PortfolioError) as exc:
        common.read_regular_file(tmp_path / "missing", max_bytes=10)
    assert _code(exc) == "IO_ERROR"
    with pytest.raises(PortfolioError) as exc:
        common.read_regular_file(path, max_bytes=1)
    assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.read_regular_file(tmp_path, max_bytes=10)
    assert _code(exc) == "INVALID_ARGUMENT"
    link = tmp_path / "link.json"
    link.symlink_to(path)
    with pytest.raises(PortfolioError) as exc:
        common.read_regular_file(link, max_bytes=100)
    assert _code(exc) == "INVALID_ARGUMENT"
    assert common.resolve_source_format(path, fmt="csv") == "csv"
    with pytest.raises(PortfolioError) as exc:
        common.resolve_source_format(path, fmt="pdf")
    assert _code(exc) == "INVALID_ARGUMENT"
    with pytest.raises(PortfolioError) as exc:
        common.resolve_source_format(tmp_path / "x.txt", fmt=None)
    assert _code(exc) == "UNSUPPORTED_SCHEMA"
    csv_path = tmp_path / "x.csv"
    csv_path.write_bytes(csv_bytes([["a"]]))
    assert common.read_statement_input(csv_path)[1] == "csv"
    assert common.read_statement_input(path, fmt="xlsx")[1] == "xlsx"


def test_private_json_write_modes_and_failure_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tmp_path.chmod(0o700)
    original_umask = os.umask(0o022)
    try:
        first = common.write_private_json({"a": 1}, tmp_path / "out" / "report.json")
    finally:
        os.umask(original_umask)
    assert stat.S_IMODE(first.stat().st_mode) == 0o600
    assert stat.S_IMODE(first.parent.stat().st_mode) == 0o700
    assert first.read_text(encoding="utf-8") == common.canonical_json({"a": 1})
    original_umask = os.umask(0)
    try:
        second = common.write_private_json({"b": 2}, tmp_path / "out2" / "report.json")
    finally:
        os.umask(original_umask)
    assert stat.S_IMODE(second.stat().st_mode) == 0o600
    assert stat.S_IMODE(second.parent.stat().st_mode) == 0o700

    def fail_replace(_source: object, _target: object) -> None:
        raise OSError("simulated failure")

    monkeypatch.setattr(storage_module.os, "replace", fail_replace)
    with pytest.raises(PortfolioError) as exc:
        common.write_private_json({"c": 3}, tmp_path / "out" / "failed.json")
    assert _code(exc) == "IO_ERROR"
    assert not (tmp_path / "out" / "failed.json").exists()
    assert not list((tmp_path / "out").glob(".portfolio-*"))


def test_immutable_receipt_idempotence_and_conflicts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tmp_path.chmod(0o700)
    target_dir = tmp_path / "receipts"
    path, created = common.write_immutable_receipt({"a": 1}, target_dir, "r.json")
    assert created is True
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    original = path.read_bytes()
    again, created_again = common.write_immutable_receipt(
        {"a": 1}, target_dir, "r.json"
    )
    assert created_again is False
    assert again == path
    assert path.read_bytes() == original
    with pytest.raises(PortfolioError) as exc:
        common.write_immutable_receipt({"a": 2}, target_dir, "r.json")
    assert _code(exc) == "IO_ERROR"
    assert path.read_bytes() == original
    with pytest.raises(PortfolioError) as exc:
        common.write_immutable_receipt(
            {"a": 2},
            target_dir,
            "r.json",
            conflict_code="RECONCILIATION_MISMATCH",
            conflict_message="conflict",
        )
    assert _code(exc) == "RECONCILIATION_MISMATCH"
    path.chmod(0o644)
    with pytest.raises(PortfolioError) as exc:
        common.write_immutable_receipt({"a": 1}, target_dir, "r.json")
    assert _code(exc) == "REGISTRY_PERMISSIONS"
    path.chmod(0o600)
    target_dir.chmod(0o755)
    with pytest.raises(PortfolioError) as exc:
        common.write_immutable_receipt({"a": 1}, target_dir, "r.json")
    assert _code(exc) == "REGISTRY_PERMISSIONS"
    target_dir.chmod(0o700)

    real_atomic_write = common.atomic_write

    def racing_atomic_write(*args: Any, **kwargs: Any) -> Path:
        real_atomic_write(*args, **kwargs)
        raise PortfolioError("IO_ERROR", "private file already exists")

    monkeypatch.setattr(common, "atomic_write", racing_atomic_write)
    result, created = common.write_immutable_receipt({"b": 2}, target_dir, "race.json")
    assert created is False
    assert result.exists()

    def failing_atomic_write(*args: Any, **kwargs: Any) -> Path:
        raise PortfolioError("IO_ERROR", "write failed")

    monkeypatch.setattr(common, "atomic_write", failing_atomic_write)
    with pytest.raises(PortfolioError) as exc:
        common.write_immutable_receipt({"c": 3}, target_dir, "missing.json")
    assert _code(exc) == "IO_ERROR"
    with pytest.raises(PortfolioError) as exc:
        common.write_immutable_receipt(
            {"c": 3}, Path("/proc/nonexistent-661"), "x.json"
        )
    assert _code(exc) == "IO_ERROR"


def test_header_summary_redaction_and_dates() -> None:
    rows = [
        ["Trades and Charges"],
        ["Client Code:", "SECRET-CLIENT-9", "Client Name:", "Secret Name"],
        ["PAN:", "SYNTH-PAN-TEXT", "Mobile:", "SYNTH-MOBILE"],
        ["From Date:", "2026-12-01", "To Date:", "18-12-2026"],
        ["Email:", "SYNTH-EMAIL-TEXT"],
        [],
    ]
    summary = common.summarize_header_rows(rows)
    serialized = json.dumps(summary, sort_keys=True)
    assert summary["client_code_present"] is True
    assert summary["client_code_redacted"] is True
    assert summary["raw_header_values_echoed"] is False
    assert summary["from_date"] == "2026-12-01"
    assert summary["to_date"] == "2026-12-18"
    assert "client_code" in summary["redacted_header_fields"]
    assert "client_name" in summary["redacted_header_fields"]
    assert "pan" in summary["redacted_header_fields"]
    for secret in (
        "SECRET-CLIENT-9",
        "Secret Name",
        "SYNTH-PAN-TEXT",
        "SYNTH-MOBILE",
        "SYNTH-EMAIL-TEXT",
    ):
        assert secret not in serialized
    titles = common.summarize_header_rows([["TradeBook And Charges"]])
    assert titles["table_title"] == "TradeBook And Charges"
    assert common.summarize_header_rows([["From", "bad-date"]])["from_date"] is None


def test_classification_helpers() -> None:
    assert common.classify_trade_row(
        segment="CAPITAL", exchange="NSE", product="", order_type="LIMIT"
    ) == ("EQUITY_CASH_DELIVERY", "CAPITAL", "NSE")
    assert (
        common.classify_trade_row(
            segment="FUTURES", exchange="NFO", product="", order_type="LIMIT"
        )[0]
        == "EXTERNAL"
    )
    assert (
        common.classify_trade_row(
            segment="CAPITAL", exchange="BSE", product="", order_type="LIMIT"
        )[0]
        == "EXTERNAL"
    )
    assert (
        common.classify_trade_row(
            segment="CAPITAL", exchange="NSE", product="MIS", order_type="LIMIT"
        )[0]
        == "EXTERNAL"
    )
    assert (
        common.classify_trade_row(
            segment="CAPITAL", exchange="NSE", product="", order_type="INTRADAY"
        )[0]
        == "EXTERNAL"
    )
    for external_order_type in (
        "MIS",
        "NRML",
        "MTF",
        "BO",
        "CO",
        "CARRY",
        "CARRYFORWARD",
        "MIS_LIMIT",
        "carry forward",
        "FUTURE",
        "OPTIONS",
    ):
        assert (
            common.classify_trade_row(
                segment="CAPITAL",
                exchange="NSE",
                product="",
                order_type=external_order_type,
            )[0]
            == "EXTERNAL"
        )
    assert (
        common.classify_trade_row(
            segment="CAPITAL", exchange="NSE", product="CNC", order_type="MIS"
        )[0]
        == "EXTERNAL"
    )
    for equity_order_type in ("LIMIT", "MARKET", "MISSING"):
        assert (
            common.classify_trade_row(
                segment="CAPITAL",
                exchange="NSE",
                product="CNC",
                order_type=equity_order_type,
            )[0]
            == "EQUITY_CASH_DELIVERY"
        )
    with pytest.raises(PortfolioError) as exc:
        common.classify_trade_row(segment="", exchange="NSE", product="", order_type="")
    assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.classify_trade_row(
            segment="CAPITAL", exchange="", product="", order_type=""
        )
    assert _code(exc) == "MALFORMED_RESPONSE"
    with pytest.raises(PortfolioError) as exc:
        common.classify_trade_row(
            segment="CRYPTO", exchange="NSE", product="", order_type=""
        )
    assert _code(exc) == "UNSUPPORTED_SCHEMA"
    with pytest.raises(PortfolioError) as exc:
        common.classify_trade_row(
            segment="CAPITAL", exchange="XYZ", product="", order_type=""
        )
    assert _code(exc) == "UNSUPPORTED_SCHEMA"
    assert common.is_non_equity_external("NSE", "CNC") is False
    assert common.is_non_equity_external("NSE", "EQ") is False
    assert common.is_non_equity_external("NSE", "DELIVERY") is False
    assert common.is_non_equity_external("NSE", "CASH") is False
    assert common.is_non_equity_external("NSE", "MIS") is True
    assert common.is_non_equity_external("NSE", "") is True
    assert common.is_non_equity_external("BSE", "CNC") is True
    assert common.classify_statement_fill("EQUITY", "EQ") == "EQUITY_CASH_DELIVERY"
    assert common.classify_statement_fill("FUTURES", "FUT") == "EXTERNAL"


def test_canonical_json_and_hashes() -> None:
    payload = {"b": 1, "a": [1, 2]}
    assert (
        common.canonical_json(payload)
        == '{\n  "a": [\n    1,\n    2\n  ],\n  "b": 1\n}\n'
    )
    assert len(common.sha256_hex(b"x")) == 64
    assert len(common.canonical_sha256(payload)) == 64
    with pytest.raises(ValueError):
        common.canonical_json({"x": float("nan")})


def test_module_cli_error_contract(capsys: pytest.CaptureFixture[str]) -> None:
    assert common.execute_cli(lambda: 0) == 0

    def raise_portfolio(code: str) -> int:
        raise PortfolioError(code, "fixed message")

    assert common.execute_cli(lambda: raise_portfolio("INVALID_ARGUMENT")) == 2
    err = json.loads(capsys.readouterr().err)
    assert err == {
        "status": "ERROR",
        "code": "INVALID_ARGUMENT",
        "message": "fixed message",
    }
    assert common.execute_cli(lambda: raise_portfolio("RECONCILIATION_MISMATCH")) == 1
    capsys.readouterr()
    assert common.cli_exit_code("IO_ERROR") == 2
    assert common.cli_exit_code("PROVIDER_UNAVAILABLE") == 1

    def raise_os() -> int:
        raise OSError("secret /private/path")

    assert common.execute_cli(raise_os) == 2
    err_text = capsys.readouterr().err
    assert "secret" not in err_text
    assert json.loads(err_text)["code"] == "IO_ERROR"

    def raise_internal() -> int:
        raise ValueError("raw internal secret")

    assert common.execute_cli(raise_internal) == 2
    err_text = capsys.readouterr().err
    assert "secret" not in err_text
    assert json.loads(err_text) == {
        "status": "ERROR",
        "code": "INTERNAL_ERROR",
        "message": "internal error",
    }
    parser = common.StatementArgumentParser(prog="x")
    parser.add_argument("--required", required=True)
    with pytest.raises(PortfolioError) as exc:
        parser.parse_args([])
    assert _code(exc) == "INVALID_ARGUMENT"
