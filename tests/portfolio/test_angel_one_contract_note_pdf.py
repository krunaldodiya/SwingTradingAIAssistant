"""Synthetic-only tests for local contract-note PDF parsing."""

from __future__ import annotations

import io
import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pypdf
import pytest
from contract_note_test_helpers import (
    CANARY_CLIENT,
    CANARY_NAME,
    CANARY_PAN,
    DEFAULT_CHARGE_LINES,
    ENCRYPTION_ALGORITHMS,
    FIXTURE_VALUE,
    FIXTURE_VALUE_ALT,
    TEST_ENV_NAME,
    build_contract_pdf,
    canned_lines,
    install_socket_guard,
    trade_row,
)

from swing_trading_ai_assistant.portfolio import (
    angel_one_contract_note_pdf as pdf_mod,
)
from swing_trading_ai_assistant.portfolio import (
    statement_reconciliation as recon,
)
from swing_trading_ai_assistant.portfolio.errors import PortfolioError
from swing_trading_ai_assistant.portfolio.statement_common import sha256_hex

ROOT = Path(__file__).resolve().parents[2]
_FIXTURE_TEXT = "SYNTH_AES"


@pytest.fixture(autouse=True)
def _block_real_sockets(monkeypatch: pytest.MonkeyPatch) -> None:
    install_socket_guard(monkeypatch)


def _expect_error(func: Any, *args: Any, **kwargs: Any) -> PortfolioError:
    with pytest.raises(PortfolioError) as exc_info:
        func(*args, **kwargs)
    return exc_info.value


def _rich_lines() -> list[str]:
    return [
        "Synthetic Contract Note",
        f"Client Code: {CANARY_CLIENT}",
        f"PAN: {CANARY_PAN}",
        f"Name: {CANARY_NAME}",
        "Trade Date: 18-12-2026",
        "Contract Date: 2026-12-18",
        "TRADES",
        trade_row(
            date="18-12-2026",
            trade_id="TRD1",
            order_id="ORD1",
            time_text="09:15:00",
            symbol="SYNTH1-EQ",
            segment="CAPITAL",
            series="EQ",
            side="BUY",
            quantity="10",
            price="1500.00",
            exchange="NSE",
        ),
        trade_row(
            date="-",
            trade_id="-",
            order_id="ORD2",
            time_text="-",
            symbol="synth2",
            segment="EQ",
            series="DELIVERY",
            side="S",
            quantity="5",
            price="250.50",
            exchange="NSE",
            separator="  ",
        ),
        trade_row(
            date="18/12/2026",
            trade_id="TRD3",
            order_id="ORD3",
            time_text="10:00:00",
            symbol="FUT1",
            segment="FUTURES",
            series="FUTSTK",
            side="B",
            quantity="2",
            price="100.00",
            exchange="NSE",
        ),
        trade_row(
            date="-",
            trade_id="TRD4",
            order_id="ORD4",
            time_text="10:01:00",
            symbol="SYNTH3-EQ",
            segment="CAPITAL",
            series="EQ",
            side="BUY",
            quantity="1",
            price="50.00",
            exchange="BSE",
        ),
        "CHARGES",
        "Brokerage: 20.00",
        "STT: 10.00",
        "CGST: 1.80",
        "SGST: 1.80",
        "GST: 3.60",
        "Stamp Duty: 0.50",
        "SEBI: 0.10",
        "Exchange: 0.25",
        "DP Charges: 0.15",
        "IPFT: 0.05",
        "Other Charges: 0.05",
        "Total Charges: 34.70",
    ]


def _valid_minimal_lines() -> list[str]:
    return [
        "Contract Date: 18-12-2026",
        "TRADES",
        trade_row(time_text="-"),
        "CHARGES",
    ]


def test_constants_and_defaults_match_frozen_contract() -> None:
    assert pdf_mod.DEFAULT_ACCOUNT_LABEL == "CONTRACT_NOTE"
    assert pdf_mod.CONTRACT_NOTE_PDF_PARSER_VERSION == "contract-note-pdf-v1"
    assert (
        pdf_mod.CONTRACT_NOTE_PARSER_VERSION == pdf_mod.CONTRACT_NOTE_PDF_PARSER_VERSION
    )
    assert pdf_mod.PARSER_VERSION == pdf_mod.CONTRACT_NOTE_PDF_PARSER_VERSION
    assert pdf_mod.CONTRACT_NOTE_PDF_SCHEMA == "broker-contract-note-report@v1"
    assert pdf_mod.CONTRACT_NOTE_TEXT_GRAMMAR == "angel-one-contract-note-text@v1"
    assert pdf_mod.MAX_PDF_BYTES == 16 * 1024 * 1024
    assert pdf_mod.MIN_PDF_BYTES == 16
    assert pdf_mod.MAX_PDF_PAGES == 200
    assert pdf_mod.MAX_EXTRACTED_TEXT_CHARS == 4_000_000
    assert pdf_mod.MAX_PDF_LINES == 20_000
    assert pdf_mod.MAX_CONTRACT_NOTE_FILLS == 20_000
    assert pdf_mod.DEFAULT_PASSWORD_ENV == "ANGELONE_CONTRACT_NOTE_PASSWORD"  # noqa: S105 - env var name


def test_parse_unencrypted_pdf_happy_path_with_canaries_and_external_rows(
    tmp_path: Path,
) -> None:
    raw_lines = _rich_lines()
    raw_lines.insert(5, "   ")
    raw = build_contract_pdf(lines=raw_lines)
    pages_text, was_encrypted = pdf_mod.extract_pdf_text(raw)
    assert was_encrypted is False
    assert len(pages_text) == 1
    assert "SYNTH1-EQ" in pages_text[0]
    report = pdf_mod.parse_contract_note_pdf(raw)
    assert recon.validate_contract_note_report(report) == report
    assert report["schema"] == recon.CONTRACT_NOTE_REPORT_SCHEMA
    assert report["source_type"] == "contract_note"
    assert report["source_format"] == "pdf"
    assert report["source_sha256"] == sha256_hex(raw)
    assert report["statement_session"] == "2026-12-18"
    assert report["account_label"] == "CONTRACT_NOTE"
    assert report["parser_version"] == "contract-note-pdf-v1"
    assert report["no_cloud_upload"] is True
    fills = report["fills"]
    assert len(fills) == 4
    first = fills[0]
    assert first == {
        "broker_order_id": "ORD1",
        "broker_trade_id": "TRD1",
        "session": "2026-12-18",
        "isin": None,
        "symbol": "SYNTH1",
        "segment": "CAPITAL",
        "series_or_product": "EQ",
        "side": "BUY",
        "quantity": 10,
        "price_paise": 150000,
        "trade_timestamp_ist": "2026-12-18T09:15:00+05:30",
        "date_only": False,
        "classification": "EQUITY_CASH_DELIVERY",
        "allocation": None,
    }
    second = fills[1]
    assert second["broker_order_id"] == "ORD2"
    assert second["broker_trade_id"] is None
    assert second["symbol"] == "SYNTH2"
    assert second["segment"] == "EQ"
    assert second["series_or_product"] == "DELIVERY"
    assert second["side"] == "SELL"
    assert second["quantity"] == 5
    assert second["price_paise"] == 25050
    assert second["date_only"] is True
    assert second["trade_timestamp_ist"] is None
    assert second["classification"] == "EQUITY_CASH_DELIVERY"
    assert fills[2]["segment"] == "FUTURES"
    assert fills[2]["side"] == "BUY"
    assert fills[2]["classification"] == "EXTERNAL"
    assert fills[2]["allocation"] is None
    assert fills[3]["classification"] == "EXTERNAL"
    assert fills[3]["allocation"] is None
    assert fills[3]["symbol"] == "SYNTH3"
    charges = report["charges"]
    assert charges == {
        "fee_scope": "SESSION_TOTAL",
        "brokerage_paise": 2000,
        "stt_paise": 1000,
        "gst_paise": 360,
        "stamp_paise": 50,
        "sebi_exchange_paise": 35,
        "dp_paise": 15,
        "other_paise": 10,
        "total_fee_paise": 3470,
        "fees_complete": True,
    }
    serialized = json.dumps(report, sort_keys=True)
    for canary in (CANARY_CLIENT, CANARY_PAN, CANARY_NAME, "CANARY"):
        assert canary not in serialized
    custom = pdf_mod.parse_contract_note_pdf(raw, account_label="CN_ACCOUNT")
    assert custom["account_label"] == "CN_ACCOUNT"
    source = tmp_path / "note.pdf"
    source.write_bytes(raw)
    assert pdf_mod.load_contract_note_pdf(source) == report
    assert pdf_mod.parse_contract_note_pdf(raw, password=FIXTURE_VALUE) == report


def test_read_secret_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_SECRET_LOOKUP_ENV", FIXTURE_VALUE)
    assert pdf_mod.read_secret_env("TEST_SECRET_LOOKUP_ENV") == FIXTURE_VALUE
    monkeypatch.setenv("TEST_SECRET_LOOKUP_EMPTY", "")
    assert pdf_mod.read_secret_env("TEST_SECRET_LOOKUP_EMPTY") is None
    assert pdf_mod.read_secret_env("TEST_SECRET_LOOKUP_MISSING") is None
    for bad in ("bad-name", "lower", "", "1ABC", 123):
        exc = _expect_error(pdf_mod.read_secret_env, bad)
        assert exc.code == "INVALID_ARGUMENT"
        assert exc.message == "environment variable name is invalid"


@pytest.mark.parametrize(
    "date_text",
    ["18-12-2026", "18/12/2026", "2026-12-18", "18-Dec-2026", "18-dec-2026"],
)
@pytest.mark.parametrize("label", ["Trade Date", "Contract Date"])
def test_header_date_formats_and_aliases(date_text: str, label: str) -> None:
    lines = [
        f"{label}: {date_text}",
        "TRADES",
        trade_row(date=date_text, time_text="-"),
        "CHARGES",
    ]
    report = pdf_mod.parse_contract_note_pdf(build_contract_pdf(lines=lines))
    assert report["statement_session"] == "2026-12-18"
    assert report["charges"]["fees_complete"] is False
    assert report["charges"]["total_fee_paise"] == 0
    assert len(report["fills"]) == 1


@pytest.mark.parametrize(
    "bad_date",
    ["31-02-2026", "32/01/2026", "2026-13-01", "18-Foo-2026"],
)
def test_invalid_header_dates_fail_closed(bad_date: str) -> None:
    lines = [
        f"Trade Date: {bad_date}",
        "TRADES",
        trade_row(time_text="-"),
        "CHARGES",
    ]
    exc = _expect_error(
        pdf_mod.parse_contract_note_pdf, build_contract_pdf(lines=lines)
    )
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note date is invalid"


def test_header_and_section_structure_errors() -> None:
    conflict = canned_lines(
        date_lines=("Trade Date: 18-12-2026", "Contract Date: 19-12-2026")
    )
    exc = _expect_error(
        pdf_mod.parse_contract_note_pdf, build_contract_pdf(lines=conflict)
    )
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note dates conflict"

    missing_date = canned_lines(date_lines=())
    exc = _expect_error(
        pdf_mod.parse_contract_note_pdf, build_contract_pdf(lines=missing_date)
    )
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note trade date is missing"

    missing_trades = canned_lines(include_trades_marker=False)
    exc = _expect_error(
        pdf_mod.parse_contract_note_pdf, build_contract_pdf(lines=missing_trades)
    )
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note trade section is missing"

    missing_charges = canned_lines(include_charges_marker=False)
    exc = _expect_error(
        pdf_mod.parse_contract_note_pdf, build_contract_pdf(lines=missing_charges)
    )
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note charge section is missing"


def test_malformed_trade_rows_fail_closed_never_silently_skipped() -> None:
    cases = [
        (
            trade_row(date="17-12-2026"),
            "contract note row date conflicts with session",
        ),
        ("BUY malformed row in trade section", "contract note trade row is malformed"),
        (trade_row(separator=" "), "contract note trade row is malformed"),
        (
            "18-12-2026 | TRD1 | ORD1 | 09:15 | SYNTH1 | EQ | EQ | BUY | 10 | 1.00 | NSE",
            "contract note trade row is malformed",
        ),
        (trade_row(symbol="BAD$SYM"), "contract note trade row is malformed"),
        (trade_row(side="HOLD"), "contract note trade row is malformed"),
        (trade_row(quantity="1.5"), "contract note trade row is malformed"),
        (trade_row(quantity="-1"), "contract note trade row is malformed"),
        (trade_row(quantity="0"), "quantity value must be positive"),
        (trade_row(price="100.005"), "numeric value exceeds paise precision"),
        (trade_row(price="0.00"), "contract note price is invalid"),
        (trade_row(price="-10.00"), "contract note trade row is malformed"),
        (trade_row(time_text="25:00:00"), "contract note trade time is invalid"),
        (trade_row(exchange="NSE$"), "contract note trade row is malformed"),
    ]
    for row, expected_message in cases:
        lines = [
            "Trade Date: 18-12-2026",
            "TRADES",
            row,
            "CHARGES",
            *DEFAULT_CHARGE_LINES,
        ]
        exc = _expect_error(
            pdf_mod.parse_contract_note_pdf, build_contract_pdf(lines=lines)
        )
        assert exc.code == "MALFORMED_RESPONSE"
        assert exc.message == expected_message

    repeated_marker = [
        "Trade Date: 18-12-2026",
        "TRADES",
        "TRADES",
        trade_row(),
        "CHARGES",
    ]
    exc = _expect_error(
        pdf_mod.parse_contract_note_pdf, build_contract_pdf(lines=repeated_marker)
    )
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note trade row is malformed"

    exc = _expect_error(pdf_mod._normalize_symbol, "-EQ")
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note symbol is invalid"


def test_charges_aliases_separators_gst_and_incomplete_total() -> None:
    lines = [
        "Trade Date: 18-12-2026",
        "TRADES",
        trade_row(),
        "CHARGES",
        "Brokerage | Rs 20.00",
        "Securities Transaction Tax: 10.00",
        "CGST: 1.80",
        "SGST: 1.80",
        "IGST: 0.00",
        "Stamp Charges  Rs. 0.50",
        "Sebi Fees: 0.10",
        "Exchange Transaction Charges: 0.25",
        "DP: 0.15",
        "IPFT Charges: 0.05",
        "Other Fees | 0.05",
    ]
    report = pdf_mod.parse_contract_note_pdf(build_contract_pdf(lines=lines))
    assert recon.validate_contract_note_report(report) == report
    charges = report["charges"]
    assert charges["brokerage_paise"] == 2000
    assert charges["stt_paise"] == 1000
    assert charges["gst_paise"] == 360
    assert charges["stamp_paise"] == 50
    assert charges["sebi_exchange_paise"] == 35
    assert charges["dp_paise"] == 15
    assert charges["other_paise"] == 10
    assert charges["total_fee_paise"] == 3470
    assert charges["fees_complete"] is False

    gst_only = [
        "Trade Date: 18-12-2026",
        "TRADES",
        trade_row(),
        "CHARGES",
        "GST: 3.60",
        "Total Charges: 3.60",
    ]
    report = pdf_mod.parse_contract_note_pdf(build_contract_pdf(lines=gst_only))
    assert report["charges"]["gst_paise"] == 360
    assert report["charges"]["fees_complete"] is True
    assert report["charges"]["dp_paise"] == 0

    empty_charges = [
        "Trade Date: 18-12-2026",
        "TRADES",
        trade_row(),
        "CHARGES",
    ]
    report = pdf_mod.parse_contract_note_pdf(build_contract_pdf(lines=empty_charges))
    assert report["charges"]["fees_complete"] is False
    assert report["charges"]["total_fee_paise"] == 0


def test_charge_fail_closed_rules() -> None:
    cases = [
        (
            ["CGST: 1.80", "SGST: 1.80", "GST: 3.61"],
            "contract note GST breakdown conflicts",
        ),
        (
            ["Brokerage: 20.00", "Total Charges: 20.01"],
            "contract note charges do not reconcile",
        ),
        (
            ["Brokerage: 1.00", "Brokerage: 2.00"],
            "duplicate contract note charge line",
        ),
        (
            ["STT: 1.00", "Securities Transaction Tax: 1.00"],
            "duplicate contract note charge line",
        ),
        (
            ["Total Charges: 0.00", "Total Fees: 0.00"],
            "duplicate contract note charge line",
        ),
        (
            ["GST: 0.00", "GOODS AND SERVICES TAX: 0.00"],
            "duplicate contract note charge line",
        ),
        (["Weird Fee: 1.00"], "unrecognized contract note charge line"),
        (["Brokerage 1.00"], "unrecognized contract note charge line"),
        (["Brokerage: -1.00"], "unrecognized contract note charge line"),
        (["Brokerage: 1.005"], "numeric value exceeds paise precision"),
    ]
    for charge_lines, expected_message in cases:
        lines = [
            "Trade Date: 18-12-2026",
            "TRADES",
            trade_row(),
            "CHARGES",
            *charge_lines,
        ]
        exc = _expect_error(
            pdf_mod.parse_contract_note_pdf, build_contract_pdf(lines=lines)
        )
        assert exc.code == "MALFORMED_RESPONSE"
        assert exc.message == expected_message


def test_multipage_pdf_and_fill_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = [
        [
            "Trade Date: 18-12-2026",
            "TRADES",
            trade_row(trade_id="TRD1"),
        ],
        [
            trade_row(trade_id="TRD2", symbol="SYNTH2-EQ"),
            "CHARGES",
            "Brokerage: 20.00",
            "Total Charges: 20.00",
        ],
    ]
    report = pdf_mod.parse_contract_note_pdf(build_contract_pdf(pages=pages))
    assert len(report["fills"]) == 2
    assert [fill["broker_trade_id"] for fill in report["fills"]] == ["TRD1", "TRD2"]

    monkeypatch.setattr(pdf_mod, "MAX_CONTRACT_NOTE_FILLS", 1)
    exc = _expect_error(
        pdf_mod.parse_contract_note_pdf, build_contract_pdf(pages=pages)
    )
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note fills exceed the safe bound"


def test_pdf_input_validation_bounds_and_corrupt_bytes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for bad in ("not bytes", bytearray(b"x" * 20), b"", b"%PDF-1.4"):
        exc = _expect_error(pdf_mod.extract_pdf_text, bad)
        assert exc.code == "MALFORMED_RESPONSE"
        assert exc.message == "contract note pdf input is invalid"
    exc = _expect_error(pdf_mod.parse_contract_note_pdf, "not bytes")
    assert exc.code == "MALFORMED_RESPONSE"
    exc = _expect_error(pdf_mod.extract_pdf_text, b"NOTPDF" + b"x" * 20)
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note pdf header is invalid"
    exc = _expect_error(
        pdf_mod.extract_pdf_text, b"%PDF-1.4\nnot-a-real-pdf-body-at-all"
    )
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note pdf could not be read"
    assert "not-a-real" not in exc.message

    monkeypatch.setattr(pdf_mod, "MAX_PDF_BYTES", 100)
    oversized = b"%PDF-" + b"x" * 100
    exc = _expect_error(pdf_mod.extract_pdf_text, oversized)
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note pdf input exceeds the safe size bound"

    exc = _expect_error(
        pdf_mod.parse_contract_note_pdf,
        build_contract_pdf(lines=_valid_minimal_lines()),
        account_label="bad label",
    )
    assert exc.code == "INVALID_ARGUMENT"
    assert exc.message == "account label is invalid"


def test_encryption_algorithm_matrix_includes_rc4_and_aes() -> None:
    assert ENCRYPTION_ALGORITHMS == ("RC4-128", "RC4-40", "AES-128", "AES-256")


@pytest.mark.parametrize("algorithm", ENCRYPTION_ALGORITHMS)
def test_encrypted_pdf_algorithms_wrong_and_missing_password(
    algorithm: str,
) -> None:
    encrypted = build_contract_pdf(
        lines=_rich_lines(), password=FIXTURE_VALUE, algorithm=algorithm
    )
    if algorithm == "AES-128":
        assert b"/AESV2" in encrypted
    if algorithm == "AES-256":
        assert b"/AESV3" in encrypted
    pages_text, was_encrypted = pdf_mod.extract_pdf_text(
        encrypted, password=FIXTURE_VALUE
    )
    assert was_encrypted is True
    assert "SYNTH1-EQ" in pages_text[0]
    report = pdf_mod.parse_contract_note_pdf(encrypted, password=FIXTURE_VALUE)
    assert recon.validate_contract_note_report(report) == report
    assert report["source_sha256"] == sha256_hex(encrypted)
    assert len(report["fills"]) == 4
    assert report["charges"]["total_fee_paise"] == 3470

    wrong = _expect_error(
        pdf_mod.parse_contract_note_pdf, encrypted, password=FIXTURE_VALUE_ALT
    )
    assert wrong.code == "MALFORMED_RESPONSE"
    assert wrong.message == "contract note pdf decryption failed"
    assert FIXTURE_VALUE_ALT not in wrong.message
    for missing in (None, ""):
        exc = _expect_error(
            pdf_mod.parse_contract_note_pdf, encrypted, password=missing
        )
        assert exc.code == "INVALID_ARGUMENT"
        assert exc.message == "contract note password is required"
    bad_type = _expect_error(pdf_mod.parse_contract_note_pdf, encrypted, password=123)
    assert bad_type.code == "INVALID_ARGUMENT"
    assert bad_type.message == "contract note password is invalid"


@pytest.mark.parametrize("algorithm", ENCRYPTION_ALGORITHMS)
def test_encrypted_pdf_distinct_owner_and_user_password(algorithm: str) -> None:
    encrypted = build_contract_pdf(
        lines=_valid_minimal_lines(),
        password=FIXTURE_VALUE,
        owner_password=_FIXTURE_TEXT,
        algorithm=algorithm,
    )
    reader = pypdf.PdfReader(io.BytesIO(encrypted), strict=False)
    assert reader.decrypt(_FIXTURE_TEXT) == pypdf.PasswordType.OWNER_PASSWORD
    by_user = pdf_mod.parse_contract_note_pdf(encrypted, password=FIXTURE_VALUE)
    assert by_user["statement_session"] == "2026-12-18"
    by_owner = pdf_mod.parse_contract_note_pdf(encrypted, password=_FIXTURE_TEXT)
    assert by_owner["statement_session"] == "2026-12-18"
    wrong = _expect_error(
        pdf_mod.parse_contract_note_pdf, encrypted, password=FIXTURE_VALUE_ALT
    )
    assert wrong.code == "MALFORMED_RESPONSE"
    assert wrong.message == "contract note pdf decryption failed"


class _FakeReader:
    def __init__(
        self,
        *,
        encrypted: bool,
        decrypt_result: Any = 1,
        decrypt_error: Exception | None = None,
        pages: Any = None,
        pages_error: Exception | None = None,
        extract_error: Exception | None = None,
        extract_value: Any = "text",
    ) -> None:
        self.is_encrypted = encrypted
        self._decrypt_result = decrypt_result
        self._decrypt_error = decrypt_error
        self._pages = (
            pages if pages is not None else [_FakePage(extract_error, extract_value)]
        )
        self._pages_error = pages_error

    def decrypt(self, _password: str) -> Any:
        if self._decrypt_error is not None:
            raise self._decrypt_error
        return self._decrypt_result

    @property
    def pages(self) -> Any:
        if self._pages_error is not None:
            raise self._pages_error
        return self._pages


class _FakePage:
    def __init__(self, error: Exception | None, value: Any) -> None:
        self._error = error
        self._value = value

    def extract_text(self) -> Any:
        if self._error is not None:
            raise self._error
        return self._value


def test_reader_and_page_error_paths_with_fake_readers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = b"%PDF-1.4\n" + b"x" * 32

    def _patched(reader: Any) -> Any:
        def factory(*args: Any, **kwargs: Any) -> Any:
            return reader

        return factory

    monkeypatch.setattr(
        pdf_mod.pypdf,
        "PdfReader",
        _patched(_FakeReader(encrypted=True, decrypt_error=RuntimeError("raw"))),
    )
    exc = _expect_error(pdf_mod.extract_pdf_text, raw, password=FIXTURE_VALUE)
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note pdf decryption failed"
    assert "raw" not in exc.message

    monkeypatch.setattr(
        pdf_mod.pypdf,
        "PdfReader",
        _patched(_FakeReader(encrypted=True, decrypt_result=0)),
    )
    exc = _expect_error(pdf_mod.extract_pdf_text, raw, password=FIXTURE_VALUE)
    assert exc.message == "contract note pdf decryption failed"

    monkeypatch.setattr(
        pdf_mod.pypdf,
        "PdfReader",
        _patched(_FakeReader(encrypted=True, pages_error=RuntimeError("raw"))),
    )
    exc = _expect_error(pdf_mod.extract_pdf_text, raw, password=FIXTURE_VALUE)
    assert exc.message == "contract note pdf decryption failed"

    monkeypatch.setattr(
        pdf_mod.pypdf,
        "PdfReader",
        _patched(_FakeReader(encrypted=False, pages_error=RuntimeError("raw"))),
    )
    exc = _expect_error(pdf_mod.extract_pdf_text, raw)
    assert exc.message == "contract note pdf could not be read"

    monkeypatch.setattr(
        pdf_mod.pypdf, "PdfReader", _patched(_FakeReader(encrypted=False, pages=[]))
    )
    exc = _expect_error(pdf_mod.extract_pdf_text, raw)
    assert exc.code == "UNSUPPORTED_SCHEMA"
    assert exc.message == "contract note pdf page count is unsupported"

    monkeypatch.setattr(
        pdf_mod.pypdf,
        "PdfReader",
        _patched(_FakeReader(encrypted=False, extract_error=RuntimeError("raw"))),
    )
    exc = _expect_error(pdf_mod.extract_pdf_text, raw)
    assert exc.message == "contract note pdf text extraction failed"
    assert "raw" not in exc.message

    monkeypatch.setattr(
        pdf_mod.pypdf,
        "PdfReader",
        _patched(_FakeReader(encrypted=False, extract_value=123)),
    )
    exc = _expect_error(pdf_mod.extract_pdf_text, raw)
    assert exc.message == "contract note pdf text extraction failed"


def test_page_count_and_text_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    two_pages = build_contract_pdf(
        pages=[
            ["Trade Date: 18-12-2026", "TRADES", trade_row()],
            ["CHARGES", "Brokerage: 1.00", "Total Charges: 1.00"],
        ]
    )
    monkeypatch.setattr(pdf_mod, "MAX_PDF_PAGES", 1)
    exc = _expect_error(pdf_mod.extract_pdf_text, two_pages)
    assert exc.code == "UNSUPPORTED_SCHEMA"
    assert exc.message == "contract note pdf page count is unsupported"

    raw = build_contract_pdf(lines=_valid_minimal_lines())
    monkeypatch.setattr(pdf_mod, "MAX_EXTRACTED_TEXT_CHARS", 5)
    exc = _expect_error(pdf_mod.extract_pdf_text, raw)
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note pdf text exceeds the safe bound"

    monkeypatch.undo()
    monkeypatch.setattr(pdf_mod, "MAX_PDF_LINES", 2)
    exc = _expect_error(pdf_mod.extract_pdf_text, raw)
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note pdf text exceeds the line bound"


def test_load_contract_note_pdf_file_safety(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = build_contract_pdf(lines=_valid_minimal_lines())
    source = tmp_path / "note.pdf"
    source.write_bytes(raw)
    exc = _expect_error(
        pdf_mod.load_contract_note_pdf, tmp_path / "missing" / "SECRET_CANARY.pdf"
    )
    assert exc.code == "IO_ERROR"
    assert "SECRET_CANARY" not in exc.message

    link = tmp_path / "link.pdf"
    os.symlink(source, link)
    exc = _expect_error(pdf_mod.load_contract_note_pdf, link)
    assert exc.code == "INVALID_ARGUMENT"
    assert exc.message == "input file must be a regular non-symlink file"

    monkeypatch.setattr(pdf_mod, "MAX_PDF_BYTES", 10)
    exc = _expect_error(pdf_mod.load_contract_note_pdf, source)
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "input exceeds the safe size bound"


def _run_module(
    *args: str, env_extra: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "PYTHONPATH": (f"{ROOT / 'src'}:{ROOT / 'research' / 'rotation_challenger'}"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    for key in (TEST_ENV_NAME, "FOO", "LEAKME"):
        env.pop(key, None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(  # noqa: S603 - fixed interpreter and module flags
        [
            sys.executable,
            "-B",
            "-m",
            "swing_trading_ai_assistant.portfolio.angel_one_contract_note_pdf",
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        cwd=str(ROOT),
        check=False,
    )


def test_pdf_module_cli_in_process(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    raw = build_contract_pdf(lines=_valid_minimal_lines(), password=FIXTURE_VALUE)
    source = tmp_path / "note.pdf"
    source.write_bytes(raw)
    monkeypatch.setenv(TEST_ENV_NAME, FIXTURE_VALUE)
    assert (
        pdf_mod.main(
            [
                "--input",
                str(source),
                "--password-env",
                TEST_ENV_NAME,
                "--account-label",
                "CN_ACCOUNT",
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload["account_label"] == "CN_ACCOUNT"
    assert payload["schema"] == "broker-contract-note-report@v1"
    assert FIXTURE_VALUE not in captured.out

    output = tmp_path / "report.json"
    old_umask = os.umask(0)
    try:
        assert (
            pdf_mod.main(
                [
                    "--input",
                    str(source),
                    "--password-env",
                    TEST_ENV_NAME,
                    "--output",
                    str(output),
                ]
            )
            == 0
        )
    finally:
        os.umask(old_umask)
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert json.loads(output.read_text(encoding="utf-8"))["schema"] == (
        "broker-contract-note-report@v1"
    )

    assert pdf_mod.main(["--input", str(source), "--password", FIXTURE_VALUE]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    error = json.loads(captured.err)
    assert error["status"] == "ERROR"
    assert error["code"] == "INVALID_ARGUMENT"
    assert error["message"] == "invalid command arguments"

    assert pdf_mod.main(["--input", str(source), "--password-env", "bad-name"]) == 2
    assert json.loads(capsys.readouterr().err)["code"] == "INVALID_ARGUMENT"

    monkeypatch.delenv(TEST_ENV_NAME)
    assert pdf_mod.main(["--input", str(source), "--password-env", TEST_ENV_NAME]) == 2
    error = json.loads(capsys.readouterr().err)
    assert error["code"] == "INVALID_ARGUMENT"
    assert error["message"] == "contract note password is required"

    monkeypatch.setenv(TEST_ENV_NAME, FIXTURE_VALUE_ALT)
    assert pdf_mod.main(["--input", str(source), "--password-env", TEST_ENV_NAME]) == 2
    error = json.loads(capsys.readouterr().err)
    assert error["code"] == "MALFORMED_RESPONSE"
    assert error["message"] == "contract note pdf decryption failed"

    missing = tmp_path / "SECRET_CANARY_DIR" / "missing.pdf"
    assert pdf_mod.main(["--input", str(missing)]) == 2
    captured = capsys.readouterr()
    assert json.loads(captured.err)["code"] == "IO_ERROR"
    assert "SECRET_CANARY_DIR" not in captured.err
    assert "SECRET_CANARY_DIR" not in captured.out

    assert pdf_mod.main(["--input", str(source), "--account-label", "bad label"]) == 2
    assert json.loads(capsys.readouterr().err)["code"] == "INVALID_ARGUMENT"


def test_pdf_module_cli_subprocess(tmp_path: Path) -> None:
    completed = _run_module("--help")
    assert completed.returncode == 0
    assert "usage" in completed.stdout
    assert completed.stderr == ""

    completed = _run_module("--definitely-not-a-flag")
    assert completed.returncode == 2
    assert completed.stdout == ""
    assert "Traceback" not in completed.stderr
    payload = json.loads(completed.stderr)
    assert payload["status"] == "ERROR"
    assert payload["code"] == "INVALID_ARGUMENT"

    raw = build_contract_pdf(lines=_valid_minimal_lines(), password=FIXTURE_VALUE)
    source = tmp_path / "SECRET_SOURCE_CANARY.pdf"
    source.write_bytes(raw)
    args = [
        "--input",
        str(source),
        "--password-env",
        TEST_ENV_NAME,
    ]
    assert FIXTURE_VALUE not in args
    completed = _run_module(*args, env_extra={TEST_ENV_NAME: FIXTURE_VALUE})
    assert completed.returncode == 0
    assert completed.stderr == ""
    assert FIXTURE_VALUE not in completed.stdout
    assert FIXTURE_VALUE not in completed.stderr
    assert "SECRET_SOURCE_CANARY" not in completed.stdout
    payload = json.loads(completed.stdout)
    assert payload["schema"] == "broker-contract-note-report@v1"
    assert payload["account_label"] == "CONTRACT_NOTE"

    completed = _run_module("--input", str(source), "--password", FIXTURE_VALUE)
    assert completed.returncode == 2
    assert completed.stdout == ""
    error = json.loads(completed.stderr)
    assert error["status"] == "ERROR"
    assert error["code"] == "INVALID_ARGUMENT"
    assert error["message"] == "invalid command arguments"

    missing = tmp_path / "SECRET_CANARY_DIR" / "missing.pdf"
    completed = _run_module("--input", str(missing))
    assert completed.returncode == 2
    assert "SECRET_CANARY_DIR" not in completed.stderr
    assert "SECRET_CANARY_DIR" not in completed.stdout
    assert json.loads(completed.stderr)["code"] == "IO_ERROR"


def test_pdf_module_cli_rejects_password_flag_abbreviations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    unencrypted = tmp_path / "plain.pdf"
    unencrypted.write_bytes(build_contract_pdf(lines=_valid_minimal_lines()))
    aes = tmp_path / "aes.pdf"
    aes.write_bytes(
        build_contract_pdf(
            lines=_valid_minimal_lines(),
            password="SYNTH",  # noqa: S106 - synthetic fixture password
            algorithm="AES-128",
        )
    )
    assert b"/AESV2" in aes.read_bytes()
    cases: list[tuple[list[str], dict[str, str]]] = [
        (["--input", str(unencrypted), "--password", "FOO"], {}),
        (["--input", str(unencrypted), "--password", "FOO"], {"FOO": "SYNTH"}),
        (["--input", str(unencrypted), "--password=FOO"], {"FOO": "SYNTH"}),
        (["--input", str(aes), "--password", "FOO"], {"FOO": "SYNTH"}),
        (["--input", str(aes), "--password", "LEAKME"], {}),
        (["--input", str(unencrypted), "--pass", "FOO"], {"FOO": "SYNTH"}),
    ]
    for args, env_vars in cases:
        monkeypatch.delenv("FOO", raising=False)
        monkeypatch.delenv("LEAKME", raising=False)
        for key, value in env_vars.items():
            monkeypatch.setenv(key, value)
        assert pdf_mod.main(args) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        error = json.loads(captured.err)
        assert error["status"] == "ERROR"
        assert error["code"] == "INVALID_ARGUMENT"
        assert error["message"] == "invalid command arguments"
        for secret in ("FOO", "SYNTH", "LEAKME"):
            assert secret not in captured.out
            assert secret not in captured.err

    for args, env_vars in cases:
        completed = _run_module(*args, env_extra=env_vars)
        assert completed.returncode == 2
        assert completed.stdout == ""
        assert "Traceback" not in completed.stderr
        error = json.loads(completed.stderr)
        assert error["status"] == "ERROR"
        assert error["code"] == "INVALID_ARGUMENT"
        assert error["message"] == "invalid command arguments"
        for secret in ("FOO", "SYNTH", "LEAKME"):
            assert secret not in completed.stdout
            assert secret not in completed.stderr

    aes_positive = tmp_path / "aes-positive.pdf"
    aes_positive.write_bytes(
        build_contract_pdf(
            lines=_valid_minimal_lines(),
            password=FIXTURE_VALUE,
            algorithm="AES-128",
        )
    )
    monkeypatch.delenv("LEAKME", raising=False)
    monkeypatch.setenv("FOO", FIXTURE_VALUE)
    assert pdf_mod.main(["--input", str(aes_positive), "--password-env", "FOO"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert FIXTURE_VALUE not in captured.out
    assert json.loads(captured.out)["schema"] == "broker-contract-note-report@v1"


def test_pdf_module_cli_aes128_in_process_and_wrong_password_subprocess(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    aes_raw = build_contract_pdf(
        lines=_valid_minimal_lines(),
        password=FIXTURE_VALUE,
        algorithm="AES-128",
    )
    assert b"/AESV2" in aes_raw
    source = tmp_path / "SECRET_AES_SOURCE_CANARY.pdf"
    source.write_bytes(aes_raw)

    monkeypatch.setenv(TEST_ENV_NAME, FIXTURE_VALUE)
    assert pdf_mod.main(["--input", str(source), "--password-env", TEST_ENV_NAME]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out)["source_sha256"] == sha256_hex(aes_raw)
    assert FIXTURE_VALUE not in captured.out

    monkeypatch.setenv(TEST_ENV_NAME, FIXTURE_VALUE_ALT)
    assert pdf_mod.main(["--input", str(source), "--password-env", TEST_ENV_NAME]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    error = json.loads(captured.err)
    assert error["code"] == "MALFORMED_RESPONSE"
    assert error["message"] == "contract note pdf decryption failed"
    assert FIXTURE_VALUE_ALT not in captured.err

    args = ["--input", str(source), "--password-env", TEST_ENV_NAME]
    assert FIXTURE_VALUE_ALT not in args
    wrong = _run_module(*args, env_extra={TEST_ENV_NAME: FIXTURE_VALUE_ALT})
    assert wrong.returncode == 2
    assert wrong.stdout == ""
    assert "Traceback" not in wrong.stderr
    assert str(Path.home()) not in wrong.stderr
    assert str(Path.home()) not in wrong.stdout
    assert FIXTURE_VALUE_ALT not in wrong.stderr
    assert FIXTURE_VALUE_ALT not in wrong.stdout
    payload = json.loads(wrong.stderr)
    assert payload["status"] == "ERROR"
    assert payload["code"] == "MALFORMED_RESPONSE"
    assert payload["message"] == "contract note pdf decryption failed"

    good = _run_module(*args, env_extra={TEST_ENV_NAME: FIXTURE_VALUE})
    assert good.returncode == 0
    assert good.stderr == ""
    assert FIXTURE_VALUE not in good.stdout
    assert FIXTURE_VALUE not in good.stderr
    assert "SECRET_AES_SOURCE_CANARY" not in good.stdout
    assert "SECRET_AES_SOURCE_CANARY" not in good.stderr
    assert json.loads(good.stdout)["source_sha256"] == sha256_hex(aes_raw)
