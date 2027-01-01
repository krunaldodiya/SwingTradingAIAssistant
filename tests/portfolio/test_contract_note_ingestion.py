"""Synthetic-only tests for contract-note email/offline ingestion and IMAP."""

from __future__ import annotations

import email
import email.message
import imaplib
import json
import os
import ssl
import stat
import subprocess
import sys
from datetime import date, datetime
from email.message import EmailMessage
from email.mime.nonmultipart import MIMENonMultipart
from pathlib import Path
from typing import Any

import pytest
from contract_note_test_helpers import (
    CANARY_CLIENT,
    CANARY_NAME,
    CANARY_PAN,
    CANARY_SUBJECT,
    FIXTURE_VALUE,
    FIXTURE_VALUE_ALT,
    TEST_EMAIL_ENV_NAME,
    TEST_EMAIL_PDF_ENV_NAME,
    TEST_ENV_NAME,
    build_contract_pdf,
    build_eml,
    build_pdf_eml,
    canned_lines,
    install_socket_guard,
    trade_row,
)

from swing_trading_ai_assistant.portfolio import (
    contract_note_ingestion as ingest,
)
from swing_trading_ai_assistant.portfolio import (
    statement_reconciliation as recon,
)
from swing_trading_ai_assistant.portfolio.errors import PortfolioError

ROOT = Path(__file__).resolve().parents[2]
CANARY_FILENAME = "CANARYFILE.pdf"


@pytest.fixture(autouse=True)
def _block_real_sockets(monkeypatch: pytest.MonkeyPatch) -> None:
    install_socket_guard(monkeypatch)


def _expect_error(func: Any, *args: Any, **kwargs: Any) -> PortfolioError:
    with pytest.raises(PortfolioError) as exc_info:
        func(*args, **kwargs)
    return exc_info.value


def _pdf_for_symbol(symbol: str, *, charge_label: str = "Brokerage: 20.00") -> bytes:
    lines = canned_lines(
        trade_lines=[trade_row(symbol=symbol, trade_id="TRD1", order_id="ORD1")],
        charge_lines=[
            charge_label,
            "Total Charges: 20.00",
        ],
    )
    return build_contract_pdf(lines=lines)


def _pdf_a() -> bytes:
    return _pdf_for_symbol("ALPHA-EQ")


def _pdf_b() -> bytes:
    return _pdf_for_symbol("BETA-EQ")


def _eml_pdf(
    pdf_bytes: bytes,
    *,
    from_header: str = "Contract Note <notices@angelbroking.com>",
    filename: str = "contract_note_18Dec2026.pdf",
) -> bytes:
    return build_pdf_eml(pdf_bytes, from_header=from_header, filename=filename)


class FakeImap:
    """Strict in-memory IMAP session that explodes on forbidden methods."""

    def __init__(self, raw_by_uid: dict[str, bytes] | None = None) -> None:
        self.raw_by_uid = raw_by_uid or {}
        self.calls: list[tuple[str, tuple[object, ...], dict[str, object]]] = []
        self.login_response: object = ("OK", [b"ok"])
        self.select_response: object = ("OK", [b"2"])
        self.search_response: object = ("OK", [b"101 102"])
        self.search_responses_by_domain: dict[str, object] | None = None
        self.fetch_responses: dict[str, object] = {}
        self.logout_response: object = ("OK", [b"bye"])
        self.login_error: Exception | None = None
        self.select_error: Exception | None = None
        self.search_error: Exception | None = None
        self.fetch_error: Exception | None = None
        self.logout_error: Exception | None = None

    def login(self, user: str, email_auth: str) -> Any:
        self.calls.append(("login", (user, email_auth), {}))
        if self.login_error is not None:
            raise self.login_error
        return self.login_response

    def select(self, mailbox: str = "INBOX", readonly: bool = False) -> Any:
        self.calls.append(("select", (mailbox,), {"readonly": readonly}))
        if self.select_error is not None:
            raise self.select_error
        return self.select_response

    def uid(self, command: str, *args: Any) -> Any:
        self.calls.append(("uid", (command, *args), {}))
        if command == "SEARCH":
            if self.search_error is not None:
                raise self.search_error
            if self.search_responses_by_domain is not None:
                domain = str(args[2]).strip('"')
                return self.search_responses_by_domain.get(domain, self.search_response)
            return self.search_response
        if command == "FETCH":
            if self.fetch_error is not None:
                raise self.fetch_error
            uid = str(args[0])
            if uid in self.fetch_responses:
                return self.fetch_responses[uid]
            raw = self.raw_by_uid.get(uid)
            if raw is None:
                return ("OK", [None])
            return ("OK", [(b"1 (UID " + uid.encode() + b" BODY[] {1})", raw), b")"])
        raise AssertionError(f"unexpected UID command: {command}")

    def logout(self) -> Any:
        self.calls.append(("logout", (), {}))
        if self.logout_error is not None:
            raise self.logout_error
        return self.logout_response

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"forbidden IMAP attribute access: {name}")

    def method_names(self) -> list[str]:
        return [call[0] for call in self.calls]


def _imap_args() -> dict[str, Any]:
    return {
        "email_user": "owner@example.invalid",
        "email_password": FIXTURE_VALUE,
        "session": date(2026, 12, 18),
    }


def test_constants_and_schema_match_frozen_contract() -> None:
    assert ingest.MAX_RAW_MESSAGE_BYTES == 30 * 1024 * 1024
    assert ingest.MAX_PDF_ATTACHMENT_BYTES == 16 * 1024 * 1024
    assert ingest.MAX_MIME_PARTS == 50
    assert ingest.MAX_ATTACHMENTS_PER_MESSAGE == 10
    assert ingest.MAX_MESSAGES_CAP == 100
    assert ingest.DEFAULT_MAX_MESSAGES == 20
    assert ingest.MAX_SEARCH_DAYS == 7
    assert ingest.MAX_ALLOWED_SENDER_DOMAINS == 4
    assert ingest.DEFAULT_ALLOWED_SENDER_DOMAINS == (
        "angelbroking.com",
        "angelone.in",
    )
    assert ingest.DEFAULT_IMAP_HOST == "imap.gmail.com"
    assert ingest.IMAP_PORT == 993
    assert ingest.IMAP_TIMEOUT_SECONDS == 30.0
    assert ingest.IMAP_FETCH_SPEC == "(BODY.PEEK[])"
    assert ingest.DEFAULT_EMAIL_PASSWORD_ENV == "ANGELONE_EMAIL_PASSWORD"  # noqa: S105
    assert recon.CONTRACT_NOTE_INGESTION_SCHEMA == "broker-contract-note-ingestion@v1"


def test_ingest_from_messages_clean_batch_sorted_and_privacy() -> None:
    pdf_a = _pdf_a()
    pdf_b = _pdf_b()
    eml_a = build_eml(
        subject=CANARY_SUBJECT,
        attachments=[
            (pdf_a, "application", "pdf", CANARY_FILENAME),
            (b"plain synthetic text", "text", "plain", "CANARYNOTE.txt"),
        ],
    )
    eml_b = _eml_pdf(
        pdf_b,
        from_header="Angel One <contracts@angelone.in>",
        filename="CANARYFILE2.pdf",
    )
    result = ingest.ingest_contract_notes_from_messages([eml_a, eml_b])
    assert result["schema"] == "broker-contract-note-ingestion@v1"
    assert result["mode"] == "offline_eml"
    assert result["allowed_sender_domains"] == ["angelbroking.com", "angelone.in"]
    assert result["expected_session"] is None
    assert result["account_label"] == "CONTRACT_NOTE"
    assert result["messages_scanned"] == 2
    assert result["duplicate_messages_skipped"] == 0
    assert result["pdf_attachments_seen"] == 2
    assert result["unique_pdfs"] == 2
    assert result["duplicate_pdfs_skipped"] == 0
    assert result["non_pdf_attachments_ignored"] == 1
    assert result["out_of_session_pdfs_skipped"] == 0
    assert result["parsed_count"] == 2
    assert result["failed_count"] == 0
    assert result["skipped_messages_by_reason"] == {
        "NO_PDF_ATTACHMENT": 0,
        "SENDER_DOMAIN_NOT_ALLOWED": 0,
    }
    assert result["failure_reason_counts"] == {}
    assert result["status"] == "COMPLETE"
    assert result["requires_human_confirmation"] is True
    assert result["ledger_mutated"] is False
    assert result["no_cloud_upload"] is True
    reports = result["reports"]
    assert len(reports) == 2
    assert reports == sorted(
        reports, key=lambda item: (item["statement_session"], item["source_sha256"])
    )
    for report in reports:
        assert recon.validate_contract_note_report(report) == report
    serialized = json.dumps(result, sort_keys=True)
    for canary in (
        CANARY_SUBJECT,
        CANARY_FILENAME,
        "CANARYFILE2.pdf",
        "CANARYNOTE.txt",
        CANARY_CLIENT,
        CANARY_PAN,
        CANARY_NAME,
        "notices@angelbroking.com",
        "contracts@angelone.in",
        "owner@example.invalid",
        FIXTURE_VALUE,
    ):
        assert canary not in serialized

    matched = ingest.ingest_contract_notes_from_messages(
        [eml_a], expected_session=date(2026, 12, 18), account_label="CN_ACCOUNT"
    )
    assert matched["status"] == "COMPLETE"
    assert matched["parsed_count"] == 1
    assert matched["expected_session"] == "2026-12-18"
    assert matched["account_label"] == "CN_ACCOUNT"
    assert matched["out_of_session_pdfs_skipped"] == 0

    mismatched = ingest.ingest_contract_notes_from_messages(
        [eml_a], expected_session=date(2026, 12, 19)
    )
    assert mismatched["status"] == "FAILED"
    assert mismatched["parsed_count"] == 0
    assert mismatched["failed_count"] == 0
    assert mismatched["out_of_session_pdfs_skipped"] == 1
    assert mismatched["reports"] == []

    mixed = ingest.ingest_contract_notes_from_messages(
        [eml_a, _eml_pdf(_pdf_for_symbol("GAMMA-EQ"), from_header="A <a@angelone.in>")],
        expected_session=date(2026, 12, 18),
    )
    assert mixed["parsed_count"] == 2

    bad_session = _expect_error(
        ingest.ingest_contract_notes_from_messages,
        [eml_a],
        expected_session=datetime(2026, 12, 18, 10, 0),
    )
    assert bad_session.code == "INVALID_ARGUMENT"
    assert bad_session.message == "expected session is invalid"


def test_message_and_pdf_dedupe_and_max_pdfs_limit() -> None:
    pdf_a = _pdf_a()
    pdf_b = _pdf_b()
    eml_a = _eml_pdf(pdf_a)
    eml_a_same = _eml_pdf(pdf_a, from_header="Other <x@angelone.in>")
    eml_b = _eml_pdf(pdf_b, from_header="Other <x@angelone.in>")
    result = ingest.ingest_contract_notes_from_messages(
        [eml_a, eml_a, eml_a_same, eml_b]
    )
    assert result["messages_scanned"] == 4
    assert result["duplicate_messages_skipped"] == 1
    assert result["pdf_attachments_seen"] == 3
    assert result["unique_pdfs"] == 2
    assert result["duplicate_pdfs_skipped"] == 1
    assert result["parsed_count"] == 2
    assert result["failed_count"] == 0
    assert result["status"] == "COMPLETE"

    only_one_unique = ingest.ingest_contract_notes_from_messages(
        [eml_a, eml_a_same], max_pdfs=1
    )
    assert only_one_unique["parsed_count"] == 1
    assert only_one_unique["duplicate_pdfs_skipped"] == 1
    assert only_one_unique["status"] == "COMPLETE"

    over_limit = _expect_error(
        ingest.ingest_contract_notes_from_messages,
        [eml_a, eml_b],
        max_pdfs=1,
    )
    assert over_limit.code == "MALFORMED_RESPONSE"
    assert over_limit.message == "PDF attachment limit exceeded"

    for bad_max in (0, 101, True, "2"):
        exc = _expect_error(
            ingest.ingest_contract_notes_from_messages,
            [eml_a],
            max_pdfs=bad_max,
        )
        assert exc.code == "INVALID_ARGUMENT"
        assert exc.message == "max pdfs is invalid"


def test_sender_domain_exact_match_spoofing_and_no_pdf() -> None:
    pdf = _pdf_a()
    spoof_senders = (
        "Attacker <attacker@evil.example>",
        "Spoof <fake@angelbroking.com.attacker.example>",
        "Sub <fake@sub.angelbroking.com>",
        "Suffix <fake@evilangelbroking.com>",
        "BadDomain <x@bad_domain.com>",
        "NoLocal <@angelbroking.com>",
        "not-an-address",
        "",
    )
    spoof_messages = [_eml_pdf(pdf, from_header=sender) for sender in spoof_senders]
    result = ingest.ingest_contract_notes_from_messages(spoof_messages)
    assert result["messages_scanned"] == len(spoof_messages)
    assert result["pdf_attachments_seen"] == 0
    assert result["parsed_count"] == 0
    assert result["status"] == "NO_CONTRACT_NOTES_FOUND"
    assert result["skipped_messages_by_reason"] == {
        "NO_PDF_ATTACHMENT": 0,
        "SENDER_DOMAIN_NOT_ALLOWED": len(spoof_messages),
    }
    assert result["reports"] == []

    allowed = ingest.ingest_contract_notes_from_messages(
        [
            _eml_pdf(pdf, from_header="UPPER <Notices@AngelBroking.COM>"),
            build_eml(from_header="Angel <x@angelone.in>"),
            build_eml(
                from_header="Angel <x@angelone.in>",
                attachments=[(b"text", "text", "plain", "note.txt")],
            ),
        ]
    )
    assert allowed["messages_scanned"] == 3
    assert allowed["parsed_count"] == 1
    assert allowed["pdf_attachments_seen"] == 1
    assert allowed["non_pdf_attachments_ignored"] == 1
    assert allowed["skipped_messages_by_reason"] == {
        "NO_PDF_ATTACHMENT": 2,
        "SENDER_DOMAIN_NOT_ALLOWED": 0,
    }
    assert allowed["status"] == "COMPLETE"

    empty_sender_result = ingest.ingest_contract_notes_from_messages(
        [b"Subject: missing sender\r\n\r\nbody"]
    )
    assert (
        empty_sender_result["skipped_messages_by_reason"]["SENDER_DOMAIN_NOT_ALLOWED"]
        == 1
    )

    for bad_domains in (
        (),
        ("angelbroking.com", "b.com", "c.com", "d.com", "e.com"),
        "angelbroking.com",
        ("bad domain.com",),
        ("https://angelbroking.com",),
        (123,),
        ("a" * 101 + ".com",),
    ):
        exc = _expect_error(
            ingest.ingest_contract_notes_from_messages,
            [build_eml()],
            allowed_sender_domains=bad_domains,
        )
        assert exc.code == "INVALID_ARGUMENT"
        assert exc.message == "allowed sender domains are invalid"


def test_attachment_isolation_statuses_and_encrypted_pdf_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    valid = _pdf_a()
    corrupt = b"%PDF-1.4\nnot-a-real-pdf-body-at-all"
    result = ingest.ingest_contract_notes_from_messages(
        [
            _eml_pdf(corrupt, filename="bad.pdf"),
            _eml_pdf(valid, filename="good.pdf"),
        ]
    )
    assert result["status"] == "PARTIAL_FAILURE"
    assert result["parsed_count"] == 1
    assert result["failed_count"] == 1
    assert result["failure_reason_counts"] == {"MALFORMED_RESPONSE": 1}
    assert result["unique_pdfs"] == 2
    assert len(result["reports"]) == 1
    serialized = json.dumps(result, sort_keys=True)
    assert "not-a-real" not in serialized
    assert "bad.pdf" not in serialized

    bad_magic = ingest.ingest_contract_note_pdfs([b"NOTPDF" + b"x" * 32])
    assert bad_magic["status"] == "FAILED"
    assert bad_magic["failed_count"] == 1
    assert bad_magic["failure_reason_counts"] == {"MALFORMED_RESPONSE": 1}

    octet_pdf = build_eml(
        from_header="Angel <x@angelone.in>",
        attachments=[(valid, "application", "octet-stream", "NOTE.PDF")],
    )
    octet_result = ingest.ingest_contract_notes_from_messages([octet_pdf])
    assert octet_result["status"] == "COMPLETE"
    assert octet_result["parsed_count"] == 1

    pdf_content_type = build_eml(
        from_header="Angel <x@angelone.in>",
        attachments=[(valid, "application", "pdf", "canary_attachment.bin")],
    )
    typed_result = ingest.ingest_contract_notes_from_messages([pdf_content_type])
    assert typed_result["status"] == "COMPLETE"
    assert typed_result["parsed_count"] == 1

    for algorithm in ("RC4-128", "AES-128"):
        encrypted = build_contract_pdf(
            lines=canned_lines(), password=FIXTURE_VALUE, algorithm=algorithm
        )
        if algorithm == "AES-128":
            assert b"/AESV2" in encrypted
        missing_pw = ingest.ingest_contract_notes_from_messages([_eml_pdf(encrypted)])
        assert missing_pw["status"] == "FAILED"
        assert missing_pw["failed_count"] == 1
        assert missing_pw["failure_reason_counts"] == {"INVALID_ARGUMENT": 1}
        wrong_pw = ingest.ingest_contract_notes_from_messages(
            [_eml_pdf(encrypted)], password=FIXTURE_VALUE_ALT
        )
        assert wrong_pw["failure_reason_counts"] == {"MALFORMED_RESPONSE": 1}
        assert FIXTURE_VALUE_ALT not in json.dumps(wrong_pw, sort_keys=True)
        good_pw = ingest.ingest_contract_notes_from_messages(
            [_eml_pdf(encrypted)], password=FIXTURE_VALUE
        )
        assert good_pw["status"] == "COMPLETE"
        assert good_pw["parsed_count"] == 1
        assert good_pw["reports"][0]["schema"] == (recon.CONTRACT_NOTE_REPORT_SCHEMA)
        assert (
            recon.validate_contract_note_report(good_pw["reports"][0])
            == (good_pw["reports"][0])
        )
        assert FIXTURE_VALUE not in json.dumps(good_pw, sort_keys=True)

    raw_base64_garbage = (
        b"From: Angel <x@angelone.in>\r\n"
        b"To: owner@example.invalid\r\n"
        b"Subject: SYNTH\r\n"
        b"MIME-Version: 1.0\r\n"
        b'Content-Type: multipart/mixed; boundary="bnd"\r\n'
        b"\r\n"
        b"--bnd\r\n"
        b'Content-Type: application/pdf; name="bad.pdf"\r\n'
        b'Content-Disposition: attachment; filename="bad.pdf"\r\n'
        b"Content-Transfer-Encoding: base64\r\n"
        b"\r\n"
        b"@@@@\r\n"
        b"--bnd--\r\n"
    )
    empty_payload = ingest.ingest_contract_notes_from_messages([raw_base64_garbage])
    assert empty_payload["status"] == "FAILED"
    assert empty_payload["failed_count"] == 1

    original_get_payload = email.message.Message.get_payload

    def raising_get_payload(self: email.message.Message, decode: bool = False) -> Any:
        if decode and self.get_content_type() == "application/pdf":
            raise RuntimeError("raw decode error")
        return original_get_payload(self, decode=decode)

    monkeypatch.setattr(email.message.Message, "get_payload", raising_get_payload)
    decode_error = ingest.ingest_contract_notes_from_messages(
        [_eml_pdf(valid, filename="good.pdf")], password=FIXTURE_VALUE
    )
    assert decode_error["status"] == "FAILED"
    assert decode_error["failed_count"] == 1
    assert decode_error["failure_reason_counts"] == {"MALFORMED_RESPONSE": 1}
    assert "raw decode error" not in json.dumps(decode_error, sort_keys=True)

    def none_get_payload(self: email.message.Message, decode: bool = False) -> Any:
        if decode and self.get_content_type() == "application/pdf":
            return None
        return original_get_payload(self, decode=decode)

    monkeypatch.setattr(email.message.Message, "get_payload", none_get_payload)
    none_payload = ingest.ingest_contract_notes_from_messages([_eml_pdf(valid)])
    assert none_payload["status"] == "FAILED"
    assert none_payload["failed_count"] == 1


def test_mime_and_message_bounds_and_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad_item = _expect_error(ingest.ingest_contract_notes_from_messages, ["not bytes"])
    assert bad_item.code == "MALFORMED_RESPONSE"
    assert bad_item.message == "contract note message is invalid"

    monkeypatch.setattr(ingest, "MAX_RAW_MESSAGE_BYTES", 100)
    oversized = _expect_error(ingest.ingest_contract_notes_from_messages, [b"x" * 101])
    assert oversized.code == "MALFORMED_RESPONSE"
    assert oversized.message == "contract note message exceeds the safe size bound"
    monkeypatch.undo()

    monkeypatch.setattr(
        ingest,
        "MAX_MIME_PARTS",
        ingest.MAX_MIME_PARTS,
    )
    many_parts = EmailMessage()
    many_parts["From"] = "Angel <x@angelone.in>"
    many_parts["To"] = "owner@example.invalid"
    many_parts["Subject"] = "SYNTH"
    many_parts.make_mixed()
    for _ in range(55):
        part = MIMENonMultipart("text", "plain")
        part.set_payload("x")
        many_parts.attach(part)
    many_parts_raw = many_parts.as_bytes()
    parts_error = _expect_error(
        ingest.ingest_contract_notes_from_messages, [many_parts_raw]
    )
    assert parts_error.code == "MALFORMED_RESPONSE"
    assert parts_error.message == "contract note message exceeds part limit"

    too_many_attachments = build_eml(
        from_header="Angel <x@angelone.in>",
        attachments=[
            (b"x", "text", "plain", f"note{index}.txt") for index in range(11)
        ],
    )
    att_error = _expect_error(
        ingest.ingest_contract_notes_from_messages, [too_many_attachments]
    )
    assert att_error.code == "MALFORMED_RESPONSE"
    assert att_error.message == "contract note message exceeds attachment limit"

    ten_attachments = build_eml(
        from_header="Angel <x@angelone.in>",
        attachments=[
            (b"x", "text", "plain", f"note{index}.txt") for index in range(10)
        ],
    )
    ten_result = ingest.ingest_contract_notes_from_messages([ten_attachments])
    assert ten_result["non_pdf_attachments_ignored"] == 10
    assert ten_result["status"] == "NO_CONTRACT_NOTES_FOUND"

    original_from_bytes = email.message_from_bytes

    def raising_from_bytes(*args: Any, **kwargs: Any) -> Any:
        raise ValueError("raw parse error")

    monkeypatch.setattr(email, "message_from_bytes", raising_from_bytes)
    parse_error = _expect_error(
        ingest.ingest_contract_notes_from_messages, [build_eml()]
    )
    assert parse_error.code == "MALFORMED_RESPONSE"
    assert parse_error.message == "contract note message is malformed"
    assert "raw parse error" not in parse_error.message
    monkeypatch.setattr(email, "message_from_bytes", original_from_bytes)

    original_walk = email.message.Message.walk

    def raising_walk(self: email.message.Message, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("raw walk error")

    monkeypatch.setattr(email.message.Message, "walk", raising_walk)
    walk_error = _expect_error(
        ingest.ingest_contract_notes_from_messages, [build_eml()]
    )
    assert walk_error.code == "MALFORMED_RESPONSE"
    assert walk_error.message == "contract note message is malformed"
    monkeypatch.setattr(email.message.Message, "walk", original_walk)

    bad_mode = _expect_error(
        ingest.ingest_contract_notes_from_messages,
        [build_eml()],
        mode="bad-mode",
    )
    assert bad_mode.code == "INVALID_ARGUMENT"
    assert bad_mode.message == "ingestion mode is invalid"
    bad_label = _expect_error(
        ingest.ingest_contract_notes_from_messages,
        [build_eml()],
        account_label="bad label",
    )
    assert bad_label.code == "INVALID_ARGUMENT"
    assert bad_label.message == "account label is invalid"
    bad_pw = _expect_error(
        ingest.ingest_contract_notes_from_messages,
        [build_eml()],
        password=123,
    )
    assert bad_pw.code == "INVALID_ARGUMENT"
    assert bad_pw.message == "contract note password is invalid"
    empty_pw = ingest.ingest_contract_notes_from_messages([build_eml()], password="")
    assert empty_pw["status"] == "NO_CONTRACT_NOTES_FOUND"


def test_offline_pdf_and_file_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_a = _pdf_a()
    pdf_b = _pdf_b()
    result = ingest.ingest_contract_note_pdfs([pdf_a, pdf_a, pdf_b])
    assert result["mode"] == "offline_pdf"
    assert result["messages_scanned"] == 0
    assert result["pdf_attachments_seen"] == 3
    assert result["unique_pdfs"] == 2
    assert result["duplicate_pdfs_skipped"] == 1
    assert result["parsed_count"] == 2
    assert result["status"] == "COMPLETE"
    assert result["allowed_sender_domains"] == ["angelbroking.com", "angelone.in"]

    bad_item = _expect_error(ingest.ingest_contract_note_pdfs, ["not bytes"])
    assert bad_item.code == "MALFORMED_RESPONSE"
    assert bad_item.message == "contract note pdf input is invalid"

    pdf_path = tmp_path / "note.pdf"
    pdf_path.write_bytes(pdf_a)
    eml_path = tmp_path / "note.eml"
    eml_path.write_bytes(_eml_pdf(pdf_a))
    eml_only = tmp_path / "eml_only.eml"
    eml_only.write_bytes(_eml_pdf(pdf_b))
    pdf_only = tmp_path / "pdf_only.pdf"
    pdf_only.write_bytes(pdf_b)

    mixed = ingest.ingest_contract_notes_offline(
        pdf_paths=[pdf_path], eml_paths=[eml_path]
    )
    assert mixed["mode"] == "offline_mixed"
    assert mixed["messages_scanned"] == 1
    assert mixed["pdf_attachments_seen"] == 2
    assert mixed["unique_pdfs"] == 1
    assert mixed["duplicate_pdfs_skipped"] == 1
    assert mixed["parsed_count"] == 1
    assert mixed["status"] == "COMPLETE"
    assert (
        ingest.ingest_contract_notes_offline(pdf_paths=[pdf_only])["mode"]
        == "offline_pdf"
    )
    assert (
        ingest.ingest_contract_notes_offline(eml_paths=[eml_only])["mode"]
        == "offline_eml"
    )
    no_input = _expect_error(ingest.ingest_contract_notes_offline)
    assert no_input.code == "INVALID_ARGUMENT"
    assert no_input.message == "offline input is required"

    missing = tmp_path / "SECRET_CANARY_DIR" / "missing.pdf"
    missing_error = _expect_error(
        ingest.ingest_contract_notes_offline, pdf_paths=[missing]
    )
    assert missing_error.code == "IO_ERROR"
    assert "SECRET_CANARY_DIR" not in missing_error.message

    link = tmp_path / "link.eml"
    os.symlink(eml_path, link)
    link_error = _expect_error(ingest.ingest_contract_notes_offline, eml_paths=[link])
    assert link_error.code == "INVALID_ARGUMENT"
    assert link_error.message == "input file must be a regular non-symlink file"

    garbage_path = tmp_path / "garbage.pdf"
    garbage_path.write_bytes(b"NOTPDF" + b"x" * 32)
    garbage = ingest.ingest_contract_notes_offline(pdf_paths=[garbage_path])
    assert garbage["status"] == "FAILED"
    assert garbage["failed_count"] == 1

    monkeypatch.setattr(ingest, "MAX_PDF_BYTES", 10)
    oversize = _expect_error(ingest.ingest_contract_notes_offline, pdf_paths=[pdf_path])
    assert oversize.code == "MALFORMED_RESPONSE"
    assert oversize.message == "input exceeds the safe size bound"


def test_fake_imap_read_only_success_and_call_contract() -> None:
    pdf_a = _pdf_a()
    pdf_b = _pdf_b()
    eml_a = _eml_pdf(pdf_a)
    eml_b = _eml_pdf(pdf_b, from_header="Angel <x@angelone.in>")
    fake = FakeImap({"101": eml_a, "102": eml_b})
    fake.search_response = ("OK", [b"102 101"])
    result = ingest.fetch_and_parse_contract_notes_imap(
        **_imap_args(),
        imap_client=fake,
        allow_network=False,
    )
    assert result["schema"] == "broker-contract-note-ingestion@v1"
    assert result["mode"] == "imap_read_only"
    assert result["expected_session"] == "2026-12-18"
    assert result["messages_scanned"] == 2
    assert result["parsed_count"] == 2
    assert result["status"] == "COMPLETE"
    assert result["allowed_sender_domains"] == ["angelbroking.com", "angelone.in"]
    assert len(result["reports"]) == 2
    assert fake.method_names() == [
        "login",
        "select",
        "uid",
        "uid",
        "uid",
        "uid",
        "logout",
    ]
    login_call, select_call = fake.calls[0], fake.calls[1]
    assert login_call[1] == ("owner@example.invalid", FIXTURE_VALUE)
    assert select_call[1] == ("INBOX",)
    assert select_call[2] == {"readonly": True}
    search_calls = fake.calls[2:4]
    assert search_calls[0][1] == (
        "SEARCH",
        None,
        "FROM",
        '"angelbroking.com"',
        "SINCE",
        '"16-Dec-2026"',
        "BEFORE",
        '"19-Dec-2026"',
    )
    assert search_calls[1][1] == (
        "SEARCH",
        None,
        "FROM",
        '"angelone.in"',
        "SINCE",
        '"16-Dec-2026"',
        "BEFORE",
        '"19-Dec-2026"',
    )
    fetch_calls = fake.calls[4:6]
    assert fetch_calls[0][1] == ("FETCH", "101", "(BODY.PEEK[])")
    assert fetch_calls[1][1] == ("FETCH", "102", "(BODY.PEEK[])")
    assert fake.calls[6][0] == "logout"
    for method, _args, _kwargs in fake.calls:
        assert method in {"login", "select", "uid", "logout"}
    serialized = json.dumps(result, sort_keys=True)
    for value in (
        FIXTURE_VALUE,
        "owner@example.invalid",
        "notices@angelbroking.com",
        "x@angelone.in",
        CANARY_SUBJECT,
        CANARY_FILENAME,
    ):
        assert value not in serialized

    fake_dup = FakeImap(
        {
            "101": eml_a,
            "102": _eml_pdf(pdf_a, from_header="Y <y@angelone.in>", filename="two.pdf"),
        }
    )
    fake_dup.search_response = ("OK", [b"101 102"])
    duplicate_result = ingest.fetch_and_parse_contract_notes_imap(
        **_imap_args(), imap_client=fake_dup
    )
    assert duplicate_result["unique_pdfs"] == 1
    assert duplicate_result["duplicate_pdfs_skipped"] == 1
    assert duplicate_result["parsed_count"] == 1
    assert duplicate_result["status"] == "COMPLETE"


def test_fake_imap_error_paths_limits_and_logout() -> None:
    for response, expected_message in (
        (("NO", [b"bad"]), "IMAP login failed"),
        ("OK", "IMAP login failed"),
        (("BAD", []), "IMAP login failed"),
        (("OK",), "IMAP login failed"),
    ):
        fake = FakeImap()
        fake.login_response = response
        exc = _expect_error(
            ingest.fetch_and_parse_contract_notes_imap,
            **_imap_args(),
            imap_client=fake,
        )
        assert exc.code == "PROVIDER_UNAVAILABLE"
        assert exc.message == expected_message
        assert fake.method_names() == ["login", "logout"]

    fake = FakeImap()
    fake.login_error = RuntimeError("raw secret login text")
    exc = _expect_error(
        ingest.fetch_and_parse_contract_notes_imap,
        **_imap_args(),
        imap_client=fake,
    )
    assert exc.code == "PROVIDER_UNAVAILABLE"
    assert exc.message == "IMAP login failed"
    assert "raw secret" not in exc.message
    assert fake.method_names() == ["login", "logout"]

    fake = FakeImap()
    fake.select_response = ("NO", [b"bad"])
    exc = _expect_error(
        ingest.fetch_and_parse_contract_notes_imap,
        **_imap_args(),
        imap_client=fake,
    )
    assert exc.code == "PROVIDER_UNAVAILABLE"
    assert exc.message == "IMAP mailbox select failed"
    assert fake.method_names() == ["login", "select", "logout"]

    fake = FakeImap()
    fake.select_error = RuntimeError("raw select")
    exc = _expect_error(
        ingest.fetch_and_parse_contract_notes_imap,
        **_imap_args(),
        imap_client=fake,
    )
    assert exc.message == "IMAP mailbox select failed"

    fake = FakeImap()
    fake.search_response = ("NO", [b"bad"])
    exc = _expect_error(
        ingest.fetch_and_parse_contract_notes_imap,
        **_imap_args(),
        imap_client=fake,
    )
    assert exc.code == "PROVIDER_UNAVAILABLE"
    assert exc.message == "IMAP search failed"
    assert fake.method_names() == ["login", "select", "uid", "logout"]

    fake = FakeImap()
    fake.search_error = RuntimeError("raw search")
    exc = _expect_error(
        ingest.fetch_and_parse_contract_notes_imap,
        **_imap_args(),
        imap_client=fake,
    )
    assert exc.message == "IMAP search failed"

    fake = FakeImap({"101": _eml_pdf(_pdf_a())})
    fake.search_response = ("OK", [b"101 102 103"])
    limit_error = _expect_error(
        ingest.fetch_and_parse_contract_notes_imap,
        **_imap_args(),
        imap_client=fake,
        max_messages=2,
    )
    assert limit_error.code == "MALFORMED_RESPONSE"
    assert limit_error.message == "IMAP search result exceeds message limit"
    assert fake.method_names() == [
        "login",
        "select",
        "uid",
        "uid",
        "logout",
    ]

    fake = FakeImap()
    fake.search_response = ("OK", [b"1 BADUID"])
    bad_uid = _expect_error(
        ingest.fetch_and_parse_contract_notes_imap,
        **_imap_args(),
        imap_client=fake,
    )
    assert bad_uid.code == "MALFORMED_RESPONSE"
    assert bad_uid.message == "IMAP search response is malformed"
    assert fake.method_names() == ["login", "select", "uid", "logout"]

    for bad_data in (
        "not-a-list",
        [123],
        [b"9999999999999"],
        [b"1", "x"],
    ):
        fake = FakeImap()
        fake.search_response = ("OK", bad_data)
        exc = _expect_error(
            ingest.fetch_and_parse_contract_notes_imap,
            **_imap_args(),
            imap_client=fake,
        )
        assert exc.code == "MALFORMED_RESPONSE"
        assert exc.message == "IMAP search response is malformed"

    for empty_data in (None, [None], [b""], [b"   "], []):
        fake = FakeImap()
        fake.search_response = ("OK", empty_data)
        result = ingest.fetch_and_parse_contract_notes_imap(
            **_imap_args(), imap_client=fake
        )
        assert result["status"] == "NO_CONTRACT_NOTES_FOUND"
        assert result["messages_scanned"] == 0
        assert result["reports"] == []
        assert fake.method_names() == ["login", "select", "uid", "uid", "logout"]

    fake = FakeImap({"101": _eml_pdf(_pdf_a())})
    fake.search_response = ("OK", [b"101"])
    fake.fetch_responses["101"] = ("NO", [b"bad"])
    exc = _expect_error(
        ingest.fetch_and_parse_contract_notes_imap,
        **_imap_args(),
        imap_client=fake,
    )
    assert exc.code == "PROVIDER_UNAVAILABLE"
    assert exc.message == "IMAP fetch failed"

    fake = FakeImap({"101": _eml_pdf(_pdf_a())})
    fake.search_response = ("OK", [b"101"])
    fake.fetch_error = RuntimeError("raw fetch")
    exc = _expect_error(
        ingest.fetch_and_parse_contract_notes_imap,
        **_imap_args(),
        imap_client=fake,
    )
    assert exc.message == "IMAP fetch failed"

    malformed_fetch_responses: list[object] = [
        ("OK", [None]),
        ("OK", [b")"]),
        ("OK", [(b"only-one",)]),
        ("OK", [(b"h", b"a"), (b"h2", b"b")]),
        ("OK", [(b"h", b"")]),
        ("OK", [(b"h", "notbytes")]),
        ("OK", [(123, b"a")]),
        ("OK", [123]),
        ("OK", "not-a-list"),
    ]
    for response in malformed_fetch_responses:
        fake = FakeImap()
        fake.search_response = ("OK", [b"101"])
        fake.fetch_responses["101"] = response
        exc = _expect_error(
            ingest.fetch_and_parse_contract_notes_imap,
            **_imap_args(),
            imap_client=fake,
        )
        assert exc.code == "MALFORMED_RESPONSE"
        assert exc.message == "IMAP fetch response is malformed"
        assert fake.method_names()[-1] == "logout"

    fake = FakeImap()
    fake.search_response = ("OK", [b""])
    fake.logout_error = RuntimeError("raw logout")
    result = ingest.fetch_and_parse_contract_notes_imap(
        **_imap_args(), imap_client=fake
    )
    assert result["status"] == "NO_CONTRACT_NOTES_FOUND"
    fake = FakeImap()
    fake.login_error = RuntimeError("login failed")
    fake.logout_error = RuntimeError("logout failed")
    exc = _expect_error(
        ingest.fetch_and_parse_contract_notes_imap,
        **_imap_args(),
        imap_client=fake,
    )
    assert exc.message == "IMAP login failed"

    fake = FakeImap({"101": b"x" * 70})
    fake.search_response = ("OK", [b"101"])
    original_max = ingest.MAX_RAW_MESSAGE_BYTES
    ingest.MAX_RAW_MESSAGE_BYTES = 50
    try:
        exc = _expect_error(
            ingest.fetch_and_parse_contract_notes_imap,
            **_imap_args(),
            imap_client=fake,
        )
    finally:
        ingest.MAX_RAW_MESSAGE_BYTES = original_max
    assert exc.code == "MALFORMED_RESPONSE"
    assert exc.message == "contract note message exceeds the safe size bound"

    fake = FakeImap(
        {"101": _eml_pdf(_pdf_a(), from_header="Attacker <a@evil.example>")}
    )
    fake.search_response = ("OK", [b"101"])
    rejected = ingest.fetch_and_parse_contract_notes_imap(
        **_imap_args(), imap_client=fake
    )
    assert rejected["status"] == "NO_CONTRACT_NOTES_FOUND"
    assert rejected["skipped_messages_by_reason"]["SENDER_DOMAIN_NOT_ALLOWED"] == 1


def test_imap_network_opt_in_factory_and_argument_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory_calls: list[str] = []
    real_factory = ingest._default_imap_factory

    def forbidden_factory(host: str) -> Any:
        factory_calls.append(host)
        raise AssertionError("factory must not be called without opt-in")

    monkeypatch.setattr(ingest, "_default_imap_factory", forbidden_factory)
    exc = _expect_error(ingest.fetch_and_parse_contract_notes_imap, **_imap_args())
    assert exc.code == "INVALID_ARGUMENT"
    assert exc.message == "network opt-in is required for IMAP ingestion"
    assert factory_calls == []

    fake = FakeImap({"101": _eml_pdf(_pdf_a())})
    fake.search_response = ("OK", [b"101"])
    monkeypatch.setattr(ingest, "_default_imap_factory", lambda host: fake)
    result = ingest.fetch_and_parse_contract_notes_imap(
        **_imap_args(), allow_network=True, host="imap.example.invalid"
    )
    assert result["status"] == "COMPLETE"
    assert fake.calls[0][0] == "login"
    assert fake.calls[1][2] == {"readonly": True}

    def failing_factory(host: str) -> Any:
        raise OSError("raw socket host")

    monkeypatch.setattr(ingest, "_default_imap_factory", failing_factory)
    exc = _expect_error(
        ingest.fetch_and_parse_contract_notes_imap, **_imap_args(), allow_network=True
    )
    assert exc.code == "PROVIDER_UNAVAILABLE"
    assert exc.message == "IMAP connection failed"
    assert "raw socket" not in exc.message

    captured: dict[str, object] = {}

    class SpySSL:
        def __init__(
            self,
            host: str,
            port: int = 0,
            ssl_context: Any = None,
            timeout: float | None = None,
        ) -> None:
            captured.update(
                host=host,
                port=port,
                ssl_context=ssl_context,
                timeout=timeout,
            )

    monkeypatch.setattr(ingest, "_default_imap_factory", real_factory)
    monkeypatch.setattr(ingest.imaplib, "IMAP4_SSL", SpySSL)
    client = ingest._default_imap_factory("imap.example.invalid")
    assert isinstance(client, SpySSL)
    assert captured["host"] == "imap.example.invalid"
    assert captured["port"] == 993
    assert captured["timeout"] == 30.0
    context = captured["ssl_context"]
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True

    source = Path(ingest.__file__).read_text(encoding="utf-8")
    assert "IMAP4_SSL(" in source
    assert "IMAP4(" not in source
    assert "create_default_context" in source

    base = {
        "email_user": "owner@example.invalid",
        "email_password": FIXTURE_VALUE,
        "session": date(2026, 12, 18),
        "imap_client": FakeImap(),
    }
    bad_cases: list[tuple[dict[str, object], str]] = [
        ({"host": "IMAP.GMAIL.COM"}, "IMAP host is invalid"),
        ({"host": "https://imap.gmail.com"}, "IMAP host is invalid"),
        ({"host": "imap.gmail.com:993"}, "IMAP host is invalid"),
        ({"host": "imap"}, "IMAP host is invalid"),
        ({"host": 123}, "IMAP host is invalid"),
        ({"email_user": ""}, "email user is invalid"),
        ({"email_user": "user name@example.invalid"}, "email user is invalid"),
        ({"email_user": 'user"x@example.invalid'}, "email user is invalid"),
        ({"email_user": "user\\x@example.invalid"}, "email user is invalid"),
        ({"email_user": "a" * 255}, "email user is invalid"),
        ({"email_user": "user@example.invalid\n"}, "email user is invalid"),
        ({"email_user": 123}, "email user is invalid"),
        ({"email_password": ""}, "email password is invalid"),
        ({"email_password": "bad\nline"}, "email password is invalid"),
        ({"email_password": 123}, "email password is invalid"),
        ({"email_password": "x" * 1025}, "email password is invalid"),
        ({"session": datetime(2026, 12, 18, 10, 0)}, "session must be a date"),
        ({"session": "2026-12-18"}, "session must be a date"),
        ({"search_days": 0}, "search days is invalid"),
        ({"search_days": 8}, "search days is invalid"),
        ({"search_days": True}, "search days is invalid"),
        ({"max_messages": 0}, "max messages is invalid"),
        ({"max_messages": 101}, "max messages is invalid"),
        ({"max_messages": True}, "max messages is invalid"),
        ({"account_label": "bad label"}, "account label is invalid"),
        (
            {"account_label": "CONTRACT_NOTE"},
            "__no_error__",
        ),
    ]
    for override, expected_message in bad_cases:
        call_kwargs = {**base, **override}
        if expected_message == "__no_error__":
            fake_ok = FakeImap()
            fake_ok.search_response = ("OK", [b""])
            call_kwargs["imap_client"] = fake_ok
            assert (
                ingest.fetch_and_parse_contract_notes_imap(**call_kwargs)["status"]
                == "NO_CONTRACT_NOTES_FOUND"
            )
            continue
        exc = _expect_error(ingest.fetch_and_parse_contract_notes_imap, **call_kwargs)
        assert exc.code == "INVALID_ARGUMENT"
        assert exc.message == expected_message

    bad_password_type = _expect_error(
        ingest.fetch_and_parse_contract_notes_imap,
        **base,
        password=123,
    )
    assert bad_password_type.code == "INVALID_ARGUMENT"
    assert bad_password_type.message == "contract note password is invalid"

    domain_cases = _expect_error(
        ingest.fetch_and_parse_contract_notes_imap,
        **base,
        allowed_sender_domains=("a.com", "b.com", "c.com", "d.com", "e.com"),
    )
    assert domain_cases.code == "INVALID_ARGUMENT"
    assert domain_cases.message == "allowed sender domains are invalid"

    upper_domains = FakeImap()
    upper_domains.search_response = ("OK", [b""])
    result = ingest.fetch_and_parse_contract_notes_imap(
        **{**base, "imap_client": upper_domains},
        allowed_sender_domains=("AngelBroking.COM", "angelone.in"),
    )
    assert result["allowed_sender_domains"] == ["angelbroking.com", "angelone.in"]


class _ScriptedImapSocket:
    """In-process IMAP server/socket double for real ``imaplib`` wire tests."""

    def __init__(self, raw_by_uid: dict[int, bytes]) -> None:
        self.raw_by_uid = raw_by_uid
        self.outgoing = bytearray()
        self.buffer = bytearray(b"* OK [CAPABILITY IMAP4rev1] scripted ready\r\n")
        self.position = 0
        self.closed = False

    def makefile(self, mode: str = "rb", buffering: int | None = None) -> Any:
        return self

    def readline(self, size: int = -1) -> bytes:
        newline = self.buffer.find(b"\n", self.position)
        if newline < 0:
            data = bytes(self.buffer[self.position :])
            self.position = len(self.buffer)
            return data
        data = bytes(self.buffer[self.position : newline + 1])
        self.position = newline + 1
        return data

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            data = bytes(self.buffer[self.position :])
            self.position = len(self.buffer)
            return data
        data = bytes(self.buffer[self.position : self.position + size])
        self.position += len(data)
        return data

    def sendall(self, data: bytes) -> None:
        self.outgoing.extend(data)
        text = data.decode("ascii", errors="replace").strip()
        parts = text.split(" ", 1)
        if len(parts) < 2:
            return
        tag, rest = parts
        upper = rest.upper()
        if upper.startswith("CAPABILITY"):
            self.buffer.extend(b"* CAPABILITY IMAP4rev1\r\n")
            self.buffer.extend(f"{tag} OK CAPABILITY completed\r\n".encode())
        elif upper.startswith("LOGIN "):
            self.buffer.extend(f"{tag} OK LOGIN completed\r\n".encode())
        elif upper.startswith("EXAMINE "):
            self.buffer.extend(b"* 2 EXISTS\r\n")
            self.buffer.extend(f"{tag} OK [READ-ONLY] EXAMINE completed\r\n".encode())
        elif upper.startswith("UID SEARCH "):
            self.buffer.extend(b"* SEARCH 101 102\r\n")
            self.buffer.extend(f"{tag} OK UID SEARCH completed\r\n".encode())
        elif upper.startswith("UID FETCH "):
            uid = int(rest.split()[2])
            raw = self.raw_by_uid[uid]
            self.buffer.extend(
                f"* {uid} FETCH (UID {uid} BODY[] {{{len(raw)}}}\r\n".encode()
            )
            self.buffer.extend(raw)
            self.buffer.extend(b")\r\n")
            self.buffer.extend(f"{tag} OK UID FETCH completed\r\n".encode())
        elif upper.startswith("LOGOUT"):
            self.buffer.extend(b"* BYE scripted logout\r\n")
            self.buffer.extend(f"{tag} OK LOGOUT completed\r\n".encode())
        else:
            self.buffer.extend(f"{tag} BAD unsupported scripted command\r\n".encode())

    def shutdown(self, how: int) -> None:
        return None

    def close(self) -> None:
        self.closed = True

    def settimeout(self, timeout: float | None) -> None:
        return None


class _ScriptedIMAP4(imaplib.IMAP4):
    def __init__(self, fake_socket: _ScriptedImapSocket) -> None:
        self._fake_socket = fake_socket
        super().__init__("imap.example.invalid", 143, timeout=None)

    def open(
        self, host: str = "", port: int = 143, timeout: float | None = None
    ) -> None:
        self.host = host
        self.port = port
        self.sock = self._fake_socket  # type: ignore[assignment]
        self.file = self._fake_socket.makefile("rb")  # type: ignore[assignment]


def test_real_imaplib_wire_commands_are_read_only_and_parse_literals() -> None:
    eml_a = _eml_pdf(_pdf_a())
    eml_b = _eml_pdf(_pdf_b(), from_header="Angel <x@angelone.in>")
    fake_socket = _ScriptedImapSocket({101: eml_a, 102: eml_b})
    client = _ScriptedIMAP4(fake_socket)
    result = ingest.fetch_and_parse_contract_notes_imap(
        **_imap_args(),
        imap_client=client,
        allow_network=False,
    )
    assert result["mode"] == "imap_read_only"
    assert result["messages_scanned"] == 2
    assert result["parsed_count"] == 2
    assert result["status"] == "COMPLETE"
    wire = bytes(fake_socket.outgoing)
    assert b"LOGIN owner@example.invalid" in wire
    assert b"EXAMINE INBOX" in wire
    assert b"SELECT" not in wire
    assert b"UID SEARCH " in wire
    assert b'FROM "angelbroking.com"' in wire
    assert b'FROM "angelone.in"' in wire
    assert b'SINCE "16-Dec-2026"' in wire
    assert b'BEFORE "19-Dec-2026"' in wire
    assert b"UID FETCH 101 (BODY.PEEK[])" in wire
    assert b"UID FETCH 102 (BODY.PEEK[])" in wire
    assert b"BODY[]" not in wire
    assert b"RFC822" not in wire
    assert b"STORE" not in wire
    assert b"EXPUNGE" not in wire
    assert b"CLOSE" not in wire
    assert b"LOGOUT" in wire
    assert fake_socket.closed is True
    assert FIXTURE_VALUE not in json.dumps(result, sort_keys=True)


def _run_module(
    *args: str, env_extra: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "PYTHONPATH": (f"{ROOT / 'src'}:{ROOT / 'research' / 'rotation_challenger'}"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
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
            "-m",
            "swing_trading_ai_assistant.portfolio.contract_note_ingestion",
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        cwd=str(ROOT),
        check=False,
    )


def test_ingestion_module_cli_offline_paths_and_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    pdf_a = _pdf_a()
    pdf_b = _pdf_b()
    pdf_path = tmp_path / "note.pdf"
    pdf_path.write_bytes(pdf_a)
    eml_path = tmp_path / "note.eml"
    eml_path.write_bytes(_eml_pdf(pdf_a))
    eml_b_path = tmp_path / "note_b.eml"
    eml_b_path.write_bytes(_eml_pdf(pdf_b))
    corrupt_path = tmp_path / "corrupt.pdf"
    corrupt_path.write_bytes(b"%PDF-1.4\ncorrupt-body")

    assert ingest.main(["--offline-pdf", str(pdf_path)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload["schema"] == "broker-contract-note-ingestion@v1"
    assert payload["mode"] == "offline_pdf"
    assert payload["status"] == "COMPLETE"
    assert payload["parsed_count"] == 1

    assert (
        ingest.main(
            [
                "--offline-pdf",
                str(pdf_path),
                "--offline-eml",
                str(eml_path),
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "offline_mixed"
    assert payload["duplicate_pdfs_skipped"] == 1
    assert payload["parsed_count"] == 1

    assert (
        ingest.main(
            [
                "--offline-eml",
                str(eml_b_path),
                "--session",
                "2026-12-18",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["parsed_count"] == 1

    assert (
        ingest.main(
            [
                "--offline-eml",
                str(eml_b_path),
                "--session",
                "2026-12-19",
            ]
        )
        == 1
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "FAILED"
    assert payload["out_of_session_pdfs_skipped"] == 1

    assert ingest.main(["--offline-pdf", str(corrupt_path)]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "FAILED"
    assert payload["failure_reason_counts"] == {"MALFORMED_RESPONSE": 1}

    assert (
        ingest.main(
            [
                "--offline-pdf",
                str(pdf_path),
                "--offline-pdf",
                str(corrupt_path),
            ]
        )
        == 1
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PARTIAL_FAILURE"
    assert payload["parsed_count"] == 1
    assert payload["failed_count"] == 1

    output = tmp_path / "ingestion.json"
    store_dir = tmp_path / "store"
    assert (
        ingest.main(
            [
                "--offline-pdf",
                str(pdf_path),
                "--store-dir",
                str(store_dir),
                "--output",
                str(output),
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    assert captured.out == ""
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    stored = list(store_dir.glob("contract-note-*.json"))
    assert len(stored) == 1
    assert stat.S_IMODE(store_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE(stored[0].stat().st_mode) == 0o600

    encrypted_path = tmp_path / "encrypted.pdf"
    encrypted_path.write_bytes(
        build_contract_pdf(lines=canned_lines(), password=FIXTURE_VALUE)
    )
    monkeypatch.setenv(TEST_ENV_NAME, FIXTURE_VALUE)
    assert (
        ingest.main(
            [
                "--offline-pdf",
                str(encrypted_path),
                "--password-env",
                TEST_ENV_NAME,
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["parsed_count"] == 1

    aes_path = tmp_path / "encrypted_aes.pdf"
    aes_path.write_bytes(
        build_contract_pdf(
            lines=canned_lines(), password=FIXTURE_VALUE, algorithm="AES-128"
        )
    )
    assert (
        ingest.main(
            [
                "--offline-pdf",
                str(aes_path),
                "--password-env",
                TEST_ENV_NAME,
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["parsed_count"] == 1
    monkeypatch.setenv(TEST_ENV_NAME, FIXTURE_VALUE_ALT)
    assert (
        ingest.main(
            [
                "--offline-pdf",
                str(encrypted_path),
                "--password-env",
                TEST_ENV_NAME,
            ]
        )
        == 1
    )
    assert json.loads(capsys.readouterr().out)["failure_reason_counts"] == {
        "MALFORMED_RESPONSE": 1
    }
    monkeypatch.delenv(TEST_ENV_NAME)
    assert (
        ingest.main(
            [
                "--offline-pdf",
                str(encrypted_path),
                "--password-env",
                TEST_ENV_NAME,
            ]
        )
        == 1
    )
    assert json.loads(capsys.readouterr().out)["failure_reason_counts"] == {
        "INVALID_ARGUMENT": 1
    }

    error_cases: list[tuple[list[str], str]] = [
        (["--imap", "--offline-pdf", str(pdf_path)], "conflicting ingestion modes"),
        ([], "offline input is required"),
        (["--imap"], "session is required for IMAP ingestion"),
        (
            ["--offline-pdf", str(pdf_path), "--session", "bad"],
            "session must be YYYY-MM-DD",
        ),
        (
            ["--offline-pdf", str(pdf_path), "--search-days", "0"],
            "search days is invalid",
        ),
        (
            ["--offline-pdf", str(pdf_path), "--max-messages", "0"],
            "max messages is invalid",
        ),
        (["--offline-pdf", str(pdf_path), "--max-pdfs", "0"], "max pdfs is invalid"),
        (
            ["--imap", "--session", "2026-12-18", "--max-pdfs", "0"],
            "max pdfs is invalid",
        ),
        (
            [
                "--offline-pdf",
                str(pdf_path),
                "--allowed-sender-domain",
                "bad domain",
            ],
            "allowed sender domains are invalid",
        ),
        (
            ["--offline-pdf", str(pdf_path), "--password-env", "bad-name"],
            "environment variable name is invalid",
        ),
        (
            ["--offline-pdf", str(pdf_path), "--account-label", "bad label"],
            "account label is invalid",
        ),
    ]
    for args, expected_message in error_cases:
        assert ingest.main(args) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        error = json.loads(captured.err)
        assert error["status"] == "ERROR"
        assert error["code"] == "INVALID_ARGUMENT"
        assert error["message"] == expected_message

    missing = tmp_path / "SECRET_CANARY_DIR" / "missing.eml"
    assert ingest.main(["--offline-eml", str(missing)]) == 2
    captured = capsys.readouterr()
    assert json.loads(captured.err)["code"] == "IO_ERROR"
    assert "SECRET_CANARY_DIR" not in captured.err
    assert "SECRET_CANARY_DIR" not in captured.out

    link = tmp_path / "link.pdf"
    os.symlink(pdf_path, link)
    assert ingest.main(["--offline-pdf", str(link)]) == 2
    assert json.loads(capsys.readouterr().err)["code"] == "INVALID_ARGUMENT"


def test_ingestion_module_cli_rejects_password_flag_abbreviations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    unencrypted = tmp_path / "plain.pdf"
    unencrypted.write_bytes(_pdf_a())
    aes = tmp_path / "aes.pdf"
    aes.write_bytes(
        build_contract_pdf(
            lines=canned_lines(),
            password="SYNTH",  # noqa: S106 - synthetic fixture password
            algorithm="AES-128",
        )
    )
    assert b"/AESV2" in aes.read_bytes()
    cases: list[tuple[list[str], dict[str, str]]] = [
        (["--offline-pdf", str(unencrypted), "--password", "FOO"], {}),
        (
            ["--offline-pdf", str(unencrypted), "--password", "FOO"],
            {"FOO": "SYNTH"},
        ),
        (["--offline-pdf", str(unencrypted), "--password=FOO"], {"FOO": "SYNTH"}),
        (["--offline-pdf", str(aes), "--password", "FOO"], {"FOO": "SYNTH"}),
        (["--offline-pdf", str(aes), "--password", "LEAKME"], {}),
        (["--offline-pdf", str(unencrypted), "--pass", "FOO"], {"FOO": "SYNTH"}),
    ]
    for args, env_vars in cases:
        monkeypatch.delenv("FOO", raising=False)
        monkeypatch.delenv("LEAKME", raising=False)
        for key, value in env_vars.items():
            monkeypatch.setenv(key, value)
        assert ingest.main(args) == 2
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
            lines=canned_lines(), password=FIXTURE_VALUE, algorithm="AES-128"
        )
    )
    monkeypatch.delenv("LEAKME", raising=False)
    monkeypatch.setenv("FOO", FIXTURE_VALUE)
    assert (
        ingest.main(["--offline-pdf", str(aes_positive), "--password-env", "FOO"]) == 0
    )
    captured = capsys.readouterr()
    assert captured.err == ""
    assert FIXTURE_VALUE not in captured.out
    assert json.loads(captured.out)["status"] == "COMPLETE"


def test_ingestion_module_cli_imap_via_monkeypatched_factory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake = FakeImap({"101": _eml_pdf(_pdf_a())})
    fake.search_response = ("OK", [b"101"])
    factory_calls: list[str] = []

    def fake_factory(host: str) -> FakeImap:
        factory_calls.append(host)
        return fake

    monkeypatch.setattr(ingest, "_default_imap_factory", fake_factory)
    monkeypatch.setenv(TEST_EMAIL_ENV_NAME, "owner@example.invalid")
    monkeypatch.setenv(TEST_EMAIL_PDF_ENV_NAME, FIXTURE_VALUE)
    monkeypatch.setenv(TEST_ENV_NAME, FIXTURE_VALUE)
    base_args = [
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
    assert ingest.main(base_args) == 2
    captured = capsys.readouterr()
    error = json.loads(captured.err)
    assert error["code"] == "INVALID_ARGUMENT"
    assert error["message"] == "network opt-in is required for IMAP ingestion"
    assert factory_calls == []

    assert ingest.main([*base_args, "--allow-network"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload["mode"] == "imap_read_only"
    assert payload["status"] == "COMPLETE"
    assert payload["parsed_count"] == 1
    assert factory_calls == ["imap.gmail.com"]
    assert fake.calls[0][1] == ("owner@example.invalid", FIXTURE_VALUE)
    assert FIXTURE_VALUE not in captured.out

    assert ingest.main([*base_args, "--email-user", "other@example.invalid"]) == 2
    assert (
        json.loads(capsys.readouterr().err)["message"] == "email user options conflict"
    )
    monkeypatch.delenv(TEST_EMAIL_ENV_NAME)
    assert ingest.main(base_args) == 2
    assert json.loads(capsys.readouterr().err)["message"] == "email user is required"
    monkeypatch.setenv(TEST_EMAIL_ENV_NAME, "owner@example.invalid")
    monkeypatch.delenv(TEST_EMAIL_PDF_ENV_NAME)
    assert ingest.main(base_args) == 2
    assert (
        json.loads(capsys.readouterr().err)["message"] == "email password is required"
    )
    assert ingest.main(["--imap", "--session", "2026-12-18"]) == 2
    assert json.loads(capsys.readouterr().err)["message"] == "email user is required"
    monkeypatch.setenv(TEST_EMAIL_PDF_ENV_NAME, FIXTURE_VALUE)
    assert (
        ingest.main(
            [
                "--imap",
                "--session",
                "2026-12-18",
                "--email-user",
                "owner@example.invalid",
                "--email-password-env",
                TEST_EMAIL_PDF_ENV_NAME,
                "--password-env",
                TEST_ENV_NAME,
                "--allow-network",
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out)["status"] == "COMPLETE"
    assert fake.calls[0][1] == ("owner@example.invalid", FIXTURE_VALUE)


def test_ingestion_module_cli_subprocess(tmp_path: Path) -> None:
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

    pdf_path = tmp_path / "SECRET_SOURCE_CANARY.pdf"
    pdf_path.write_bytes(_pdf_a())
    completed = _run_module("--offline-pdf", str(pdf_path))
    assert completed.returncode == 0
    assert completed.stderr == ""
    payload = json.loads(completed.stdout)
    assert payload["schema"] == "broker-contract-note-ingestion@v1"
    assert payload["parsed_count"] == 1
    assert "SECRET_SOURCE_CANARY" not in completed.stdout
    assert "SECRET_SOURCE_CANARY" not in completed.stderr

    corrupt = tmp_path / "corrupt.pdf"
    corrupt.write_bytes(b"NOTPDF" + b"x" * 32)
    completed = _run_module("--offline-pdf", str(corrupt))
    assert completed.returncode == 1
    assert json.loads(completed.stdout)["status"] == "FAILED"

    encrypted = tmp_path / "encrypted.pdf"
    encrypted.write_bytes(
        build_contract_pdf(lines=canned_lines(), password=FIXTURE_VALUE)
    )
    args = [
        "--offline-pdf",
        str(encrypted),
        "--password-env",
        TEST_ENV_NAME,
    ]
    assert FIXTURE_VALUE not in args
    completed = _run_module(*args, env_extra={TEST_ENV_NAME: FIXTURE_VALUE})
    assert completed.returncode == 0
    assert FIXTURE_VALUE not in completed.stdout
    assert FIXTURE_VALUE not in completed.stderr
    assert json.loads(completed.stdout)["parsed_count"] == 1

    missing = tmp_path / "SECRET_CANARY_DIR" / "missing.eml"
    completed = _run_module("--offline-eml", str(missing))
    assert completed.returncode == 2
    assert "SECRET_CANARY_DIR" not in completed.stderr
    assert "SECRET_CANARY_DIR" not in completed.stdout
    assert json.loads(completed.stderr)["code"] == "IO_ERROR"

    completed = _run_module(
        "--imap",
        "--session",
        "2026-12-18",
        "--email-user",
        "owner@example.invalid",
        "--email-password-env",
        TEST_EMAIL_PDF_ENV_NAME,
    )
    assert completed.returncode == 2
    assert json.loads(completed.stderr)["code"] == "INVALID_ARGUMENT"
