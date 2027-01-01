"""Synthetic-only PDF, MIME and socket-guard helpers for PR B tests."""

from __future__ import annotations

import io
import socket
from email.message import EmailMessage
from typing import Any, cast

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

FIXTURE_VALUE = "TESTONLY"
FIXTURE_VALUE_ALT = "TESTBAD"
CANARY_CLIENT = "CANARYCLIENT9"
CANARY_PAN = "CANARYPAN"
CANARY_NAME = "CANARY PERSON NAME"
CANARY_SUBJECT = "CANARYSUBJECT"
SESSION_ISO = "2026-12-18"
SESSION_DMY = "18-12-2026"
TEST_ENV_NAME = "TEST_CN_PASS_ENV"
TEST_EMAIL_ENV_NAME = "TEST_CN_EMAIL_ENV"
TEST_EMAIL_PDF_ENV_NAME = "TEST_CN_EMAIL_PDF_ENV"


def install_socket_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    def _deny(*args: object, **kwargs: object) -> None:
        raise AssertionError("network is forbidden in contract-note tests")

    monkeypatch.setattr(socket.socket, "connect", _deny)
    monkeypatch.setattr(socket.socket, "connect_ex", _deny)
    monkeypatch.setattr(socket, "create_connection", _deny)


def _escape_pdf_text(line: str) -> str:
    return line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_pdf_bytes(
    pages: list[list[str]],
    *,
    password: str | None = None,
    algorithm: str = "RC4-128",
) -> bytes:
    writer = PdfWriter()
    writer_any = cast("Any", writer)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer_any._add_object(font)
    for page_lines in pages:
        page = writer.add_blank_page(width=595, height=842)
        operators: list[str] = []
        for index, line in enumerate(page_lines):
            y = 800 - 12 * index
            operators.append(
                f"BT /F1 9 Tf 1 0 0 1 40 {y} Tm ({_escape_pdf_text(line)}) Tj ET"
            )
        stream = DecodedStreamObject()
        stream.set_data("\n".join(operators).encode("ascii"))
        stream_ref = writer_any._add_object(stream)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
        )
        page[NameObject("/Contents")] = stream_ref
    if password is not None:
        writer.encrypt(
            user_password=password,
            owner_password=password,
            algorithm=algorithm,
        )
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def _can_encrypt(algorithm: str) -> bool:
    probe_lines = [["Trade Date: 18-12-2026", "TRADES", "CHARGES"]]
    try:
        build_pdf_bytes(probe_lines, password=FIXTURE_VALUE, algorithm=algorithm)
    except Exception:
        return False
    return True


def available_encryption_algorithms() -> list[str]:
    return [
        algorithm
        for algorithm in ("RC4-128", "RC4-40", "AES-128", "AES-256")
        if _can_encrypt(algorithm)
    ]


def trade_row(
    *,
    date: str = "-",
    trade_id: str = "TRD1",
    order_id: str = "ORD1",
    time_text: str = "09:15:00",
    symbol: str = "SYNTH1-EQ",
    segment: str = "CAPITAL",
    series: str = "EQ",
    side: str = "BUY",
    quantity: str = "10",
    price: str = "1500.00",
    exchange: str = "NSE",
    separator: str = " | ",
) -> str:
    return separator.join(
        [
            date,
            trade_id,
            order_id,
            time_text,
            symbol,
            segment,
            series,
            side,
            quantity,
            price,
            exchange,
        ]
    )


def charge_line(label: str, amount: str, *, separator: str = ": ") -> str:
    return f"{label}{separator}{amount}"


DEFAULT_CHARGE_LINES: tuple[str, ...] = (
    "Brokerage: 20.00",
    "STT: 10.00",
    "CGST: 1.80",
    "SGST: 1.80",
    "GST: 3.60",
    "Stamp Duty: 0.00",
    "SEBI: 0.00",
    "EXCHANGE: 0.00",
    "DP Charges: 0.00",
    "Other Charges: 0.00",
    "Total Charges: 33.60",
)


def canned_lines(
    *,
    date_lines: tuple[str, ...] | list[str] = (
        "Trade Date: 18-12-2026",
        "Contract Date: 18-12-2026",
    ),
    header_lines: tuple[str, ...] | list[str] = (
        "Synthetic Contract Note",
        f"Client Code: {CANARY_CLIENT}",
        f"PAN: {CANARY_PAN}",
        f"Name: {CANARY_NAME}",
    ),
    trade_lines: tuple[str, ...] | list[str] | None = None,
    charge_lines: tuple[str, ...] | list[str] | None = None,
    include_trades_marker: bool = True,
    include_charges_marker: bool = True,
) -> list[str]:
    lines: list[str] = [*header_lines, *date_lines]
    if include_trades_marker:
        lines.append("TRADES")
    rows = (
        [
            trade_row(
                date="18-12-2026",
                trade_id="TRD1",
                order_id="ORD1",
                time_text="09:15:00",
                symbol="SYNTH1-EQ",
                side="BUY",
            )
        ]
        if trade_lines is None
        else list(trade_lines)
    )
    lines.extend(rows)
    if include_charges_marker:
        lines.append("CHARGES")
    charges = list(DEFAULT_CHARGE_LINES) if charge_lines is None else list(charge_lines)
    lines.extend(charges)
    return lines


def build_contract_pdf(
    *,
    lines: list[str] | None = None,
    pages: list[list[str]] | None = None,
    password: str | None = None,
    algorithm: str = "RC4-128",
) -> bytes:
    if pages is None:
        pages = [canned_lines() if lines is None else lines]
    return build_pdf_bytes(pages, password=password, algorithm=algorithm)


def build_eml(
    *,
    from_header: str = "Contract Note <notices@angelbroking.com>",
    subject: str = CANARY_SUBJECT,
    body: str = "Synthetic statement email body.",
    attachments: list[tuple[bytes, str, str, str]] | None = None,
) -> bytes:
    message = EmailMessage()
    message["From"] = from_header
    message["To"] = "owner@example.invalid"
    message["Subject"] = subject
    message.set_content(body)
    for payload, maintype, subtype, filename in attachments or []:
        message.add_attachment(
            payload,
            maintype=maintype,
            subtype=subtype,
            filename=filename,
        )
    return message.as_bytes()


def build_pdf_eml(
    pdf_bytes: bytes,
    *,
    from_header: str = "Contract Note <notices@angelbroking.com>",
    filename: str = "contract_note_18Dec2026.pdf",
) -> bytes:
    return build_eml(
        from_header=from_header,
        attachments=[(pdf_bytes, "application", "pdf", filename)],
    )
