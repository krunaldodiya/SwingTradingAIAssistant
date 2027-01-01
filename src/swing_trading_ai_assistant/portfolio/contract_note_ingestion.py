"""Read-only contract-note ingestion from IMAP or offline eml/pdf inputs.

IMAP access is TLS-only (``imaplib.IMAP4_SSL`` with default certificate
verification and fixed port 993), mailbox select is read-only (``EXAMINE`` via
``select(..., readonly=True)``), and message fetch uses ``BODY.PEEK[]`` only so
no ``\\Seen`` flag is set.  Offline input modes perform zero network access.
Every PDF is parsed locally by ``angel_one_contract_note_pdf``; outputs contain
only fixed strings, counts, dates, hashes, validated contract-note reports, and
a safe account label.  It never opens or mutates a ledger.
"""

from __future__ import annotations

import argparse
import email
import email.policy
import imaplib
import re
import ssl
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from email.message import Message
from email.utils import parseaddr
from pathlib import Path
from typing import Any, Final, Protocol, cast

from .angel_one_contract_note_pdf import (
    DEFAULT_ACCOUNT_LABEL,
    DEFAULT_PASSWORD_ENV,
    MAX_PDF_BYTES,
    parse_contract_note_pdf,
    read_secret_env,
)
from .errors import PortfolioError
from .statement_common import (
    StatementArgumentParser,
    canonical_json,
    execute_cli,
    parse_iso_date_strict,
    read_regular_file,
    sha256_hex,
    validate_account_label,
    write_immutable_receipt,
    write_private_json,
)
from .statement_reconciliation import (
    CONTRACT_NOTE_INGESTION_SCHEMA,
    validate_contract_note_report,
)

MAX_RAW_MESSAGE_BYTES: Final = 30 * 1024 * 1024
MAX_PDF_ATTACHMENT_BYTES: Final = MAX_PDF_BYTES
MAX_MIME_PARTS: Final = 50
MAX_ATTACHMENTS_PER_MESSAGE: Final = 10
MAX_MESSAGES_CAP: Final = 100
DEFAULT_MAX_MESSAGES: Final = 20
MAX_SEARCH_DAYS: Final = 7
MAX_ALLOWED_SENDER_DOMAINS: Final = 4
DEFAULT_ALLOWED_SENDER_DOMAINS: Final[tuple[str, ...]] = (
    "angelbroking.com",
    "angelone.in",
)
DEFAULT_IMAP_HOST: Final = "imap.gmail.com"
DEFAULT_EMAIL_PASSWORD_ENV: Final = "ANGELONE_EMAIL_PASSWORD"  # noqa: S105 - env var name
IMAP_PORT: Final = 993
IMAP_TIMEOUT_SECONDS: Final = 30.0
IMAP_FETCH_SPEC: Final = "(BODY.PEEK[])"

_INGESTION_MODES: Final = frozenset(
    {"offline_pdf", "offline_eml", "offline_mixed", "imap_read_only"}
)
_SKIP_REASONS: Final = ("NO_PDF_ATTACHMENT", "SENDER_DOMAIN_NOT_ALLOWED")
_DOMAIN_PATTERN: Final = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)
_IMAP_HOST_PATTERN: Final = re.compile(r"^[a-z0-9][a-z0-9.-]{0,252}\.[a-z]{2,}$")
_UID_TOKEN_PATTERN: Final = re.compile(rb"[0-9]{1,12}")
_IMAP_MONTHS: Final[tuple[str, ...]] = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


class ImapSession(Protocol):
    """Minimal read-only IMAP transport surface used by this module."""

    def login(self, user: str, password: str) -> Any:
        _ = (user, password)
        return None

    def select(self, mailbox: str = "INBOX", readonly: bool = False) -> Any:
        _ = (mailbox, readonly)
        return None

    def uid(self, command: str, *args: Any) -> Any:
        _ = (command, args)
        return None

    def logout(self) -> Any:
        return None


@dataclass
class _IngestionState:
    password: str | None
    expected_session: str | None
    account_label: str
    max_pdfs: int
    allowed_domains: frozenset[str]
    messages_scanned: int = 0
    duplicate_messages_skipped: int = 0
    pdf_attachments_seen: int = 0
    unique_pdfs: int = 0
    duplicate_pdfs_skipped: int = 0
    non_pdf_attachments_ignored: int = 0
    out_of_session_pdfs_skipped: int = 0
    parsed_count: int = 0
    failed_count: int = 0
    seen_message_digests: set[str] = field(default_factory=set[str])
    seen_pdf_digests: set[str] = field(default_factory=set[str])
    skipped_messages_by_reason: dict[str, int] = field(
        default_factory=lambda: dict.fromkeys(_SKIP_REASONS, 0)
    )
    failure_reason_counts: dict[str, int] = field(default_factory=dict[str, int])
    reports: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])


def _validate_allowed_domains(domains: object) -> tuple[str, ...]:
    if isinstance(domains, (str, bytes)) or not isinstance(domains, Sequence):
        raise PortfolioError("INVALID_ARGUMENT", "allowed sender domains are invalid")
    items = list(cast("Sequence[object]", domains))
    if not items or len(items) > MAX_ALLOWED_SENDER_DOMAINS:
        raise PortfolioError("INVALID_ARGUMENT", "allowed sender domains are invalid")
    normalized: set[str] = set()
    for item in items:
        if not isinstance(item, str):
            raise PortfolioError(
                "INVALID_ARGUMENT", "allowed sender domains are invalid"
            )
        domain = item.strip().lower()
        if len(domain) > 100 or _DOMAIN_PATTERN.fullmatch(domain) is None:
            raise PortfolioError(
                "INVALID_ARGUMENT", "allowed sender domains are invalid"
            )
        normalized.add(domain)
    return tuple(sorted(normalized))


def _validate_expected_session(expected_session: object) -> str | None:
    if expected_session is None:
        return None
    if not isinstance(expected_session, date) or isinstance(expected_session, datetime):
        raise PortfolioError("INVALID_ARGUMENT", "expected session is invalid")
    return expected_session.isoformat()


def _validate_password(password: object) -> str | None:
    if password is None or password == "":
        return None
    if not isinstance(password, str):
        raise PortfolioError("INVALID_ARGUMENT", "contract note password is invalid")
    return password


def _validate_max_pdfs(max_pdfs: object) -> int:
    if (
        not isinstance(max_pdfs, int)
        or isinstance(max_pdfs, bool)
        or max_pdfs < 1
        or max_pdfs > MAX_MESSAGES_CAP
    ):
        raise PortfolioError("INVALID_ARGUMENT", "max pdfs is invalid")
    return max_pdfs


def _increment(mapping: dict[str, int], key: str) -> None:
    mapping[key] = mapping.get(key, 0) + 1


def _record_pdf_failure(state: _IngestionState, code: str) -> None:
    state.failed_count += 1
    _increment(state.failure_reason_counts, code)


def _sender_allowed(raw_from: object, allowed: frozenset[str]) -> bool:
    if raw_from is None:
        return False
    _, address = parseaddr(str(raw_from))
    if "@" not in address:
        return False
    local, domain = address.rsplit("@", 1)
    if not local or not domain:
        return False
    normalized = domain.strip().lower()
    if len(normalized) > 100 or _DOMAIN_PATTERN.fullmatch(normalized) is None:
        return False
    return normalized in allowed


def _process_pdf_payload(payload: bytes, state: _IngestionState) -> None:
    digest = sha256_hex(payload)
    if digest in state.seen_pdf_digests:
        state.duplicate_pdfs_skipped += 1
        return
    if len(state.seen_pdf_digests) >= state.max_pdfs:
        raise PortfolioError("MALFORMED_RESPONSE", "PDF attachment limit exceeded")
    state.seen_pdf_digests.add(digest)
    state.unique_pdfs += 1
    try:
        report = parse_contract_note_pdf(
            payload,
            password=state.password,
            account_label=state.account_label,
        )
    except PortfolioError as exc:
        _record_pdf_failure(state, exc.code)
        return
    if (
        state.expected_session is not None
        and report["statement_session"] != state.expected_session
    ):
        state.out_of_session_pdfs_skipped += 1
        return
    state.parsed_count += 1
    state.reports.append(report)


def _process_pdf_attachment(part: Message, state: _IngestionState) -> None:
    try:
        payload = part.get_payload(decode=True)
    except Exception:
        _record_pdf_failure(state, "MALFORMED_RESPONSE")
        return
    if not isinstance(payload, bytes) or len(payload) == 0:
        _record_pdf_failure(state, "MALFORMED_RESPONSE")
        return
    _process_pdf_payload(payload, state)


def _scan_message_parts(
    parts: Sequence[Message], state: _IngestionState
) -> list[Message]:
    pdf_parts: list[Message] = []
    attachments = 0
    for part in parts:
        if part.is_multipart():
            continue
        content_type = part.get_content_type()
        raw_filename = part.get_filename()
        filename = raw_filename if isinstance(raw_filename, str) else None
        is_pdf = content_type == "application/pdf" or (
            filename is not None and filename.lower().endswith(".pdf")
        )
        if filename is None and not is_pdf:
            continue
        attachments += 1
        if attachments > MAX_ATTACHMENTS_PER_MESSAGE:
            raise PortfolioError(
                "MALFORMED_RESPONSE",
                "contract note message exceeds attachment limit",
            )
        if is_pdf:
            pdf_parts.append(part)
        else:
            state.non_pdf_attachments_ignored += 1
    return pdf_parts


def _process_message(raw: object, state: _IngestionState) -> None:
    state.messages_scanned += 1
    if type(raw) is not bytes:
        raise PortfolioError("MALFORMED_RESPONSE", "contract note message is invalid")
    if len(raw) > MAX_RAW_MESSAGE_BYTES:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note message exceeds the safe size bound"
        )
    digest = sha256_hex(raw)
    if digest in state.seen_message_digests:
        state.duplicate_messages_skipped += 1
        return
    state.seen_message_digests.add(digest)
    try:
        message = email.message_from_bytes(raw, policy=email.policy.default)
    except Exception:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note message is malformed"
        ) from None
    if not _sender_allowed(message.get("From"), state.allowed_domains):
        _increment(state.skipped_messages_by_reason, "SENDER_DOMAIN_NOT_ALLOWED")
        return
    try:
        parts = list(message.walk())
    except Exception:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note message is malformed"
        ) from None
    if len(parts) > MAX_MIME_PARTS:
        raise PortfolioError(
            "MALFORMED_RESPONSE", "contract note message exceeds part limit"
        )
    pdf_parts = _scan_message_parts(parts, state)
    if not pdf_parts:
        _increment(state.skipped_messages_by_reason, "NO_PDF_ATTACHMENT")
        return
    for part in pdf_parts:
        state.pdf_attachments_seen += 1
        _process_pdf_attachment(part, state)


def _process_direct_pdf(raw: object, state: _IngestionState) -> None:
    if type(raw) is not bytes:
        raise PortfolioError("MALFORMED_RESPONSE", "contract note pdf input is invalid")
    state.pdf_attachments_seen += 1
    _process_pdf_payload(raw, state)


def _build_result(
    state: _IngestionState,
    *,
    mode: str,
    allowed_domains: tuple[str, ...],
    expected_session: str | None,
) -> dict[str, Any]:
    if state.pdf_attachments_seen == 0:
        status = "NO_CONTRACT_NOTES_FOUND"
    elif state.parsed_count == 0:
        status = "FAILED"
    elif state.failed_count == 0:
        status = "COMPLETE"
    else:
        status = "PARTIAL_FAILURE"
    reports = sorted(
        state.reports,
        key=lambda report: (
            cast("str", report["statement_session"]),
            cast("str", report["source_sha256"]),
        ),
    )
    return {
        "schema": CONTRACT_NOTE_INGESTION_SCHEMA,
        "mode": mode,
        "allowed_sender_domains": list(allowed_domains),
        "expected_session": expected_session,
        "account_label": state.account_label,
        "messages_scanned": state.messages_scanned,
        "duplicate_messages_skipped": state.duplicate_messages_skipped,
        "pdf_attachments_seen": state.pdf_attachments_seen,
        "unique_pdfs": state.unique_pdfs,
        "duplicate_pdfs_skipped": state.duplicate_pdfs_skipped,
        "non_pdf_attachments_ignored": state.non_pdf_attachments_ignored,
        "out_of_session_pdfs_skipped": state.out_of_session_pdfs_skipped,
        "parsed_count": state.parsed_count,
        "failed_count": state.failed_count,
        "skipped_messages_by_reason": {
            reason: state.skipped_messages_by_reason[reason]
            for reason in sorted(state.skipped_messages_by_reason)
        },
        "failure_reason_counts": {
            code: state.failure_reason_counts[code]
            for code in sorted(state.failure_reason_counts)
        },
        "status": status,
        "reports": reports,
        "requires_human_confirmation": True,
        "ledger_mutated": False,
        "no_cloud_upload": True,
    }


def _run_ingestion(
    *,
    messages: Sequence[object],
    direct_pdfs: Sequence[object],
    mode: object,
    password: object,
    allowed_sender_domains: object,
    expected_session: object,
    account_label: object,
    max_pdfs: object,
) -> dict[str, Any]:
    if not isinstance(mode, str) or mode not in _INGESTION_MODES:
        raise PortfolioError("INVALID_ARGUMENT", "ingestion mode is invalid")
    domains = _validate_allowed_domains(allowed_sender_domains)
    session_iso = _validate_expected_session(expected_session)
    validated_label = validate_account_label(account_label)
    normalized_password = _validate_password(password)
    validated_max_pdfs = _validate_max_pdfs(max_pdfs)
    state = _IngestionState(
        password=normalized_password,
        expected_session=session_iso,
        account_label=validated_label,
        max_pdfs=validated_max_pdfs,
        allowed_domains=frozenset(domains),
    )
    for raw in messages:
        _process_message(raw, state)
    for raw in direct_pdfs:
        _process_direct_pdf(raw, state)
    return _build_result(
        state,
        mode=mode,
        allowed_domains=domains,
        expected_session=session_iso,
    )


def ingest_contract_notes_from_messages(
    message_bytes_list: Sequence[bytes],
    *,
    password: str | None = None,
    allowed_sender_domains: Sequence[str] = DEFAULT_ALLOWED_SENDER_DOMAINS,
    expected_session: date | None = None,
    account_label: str = DEFAULT_ACCOUNT_LABEL,
    max_pdfs: int = DEFAULT_MAX_MESSAGES,
    mode: str = "offline_eml",
) -> dict[str, Any]:
    """Process raw RFC822 message bytes into a deterministic ingestion result."""
    return _run_ingestion(
        messages=message_bytes_list,
        direct_pdfs=(),
        mode=mode,
        password=password,
        allowed_sender_domains=allowed_sender_domains,
        expected_session=expected_session,
        account_label=account_label,
        max_pdfs=max_pdfs,
    )


def ingest_contract_note_pdfs(
    pdf_bytes_list: Sequence[bytes],
    *,
    password: str | None = None,
    expected_session: date | None = None,
    account_label: str = DEFAULT_ACCOUNT_LABEL,
    max_pdfs: int = DEFAULT_MAX_MESSAGES,
) -> dict[str, Any]:
    """Process direct local PDF bytes without any email or network layer."""
    return _run_ingestion(
        messages=(),
        direct_pdfs=pdf_bytes_list,
        mode="offline_pdf",
        password=password,
        allowed_sender_domains=DEFAULT_ALLOWED_SENDER_DOMAINS,
        expected_session=expected_session,
        account_label=account_label,
        max_pdfs=max_pdfs,
    )


def ingest_contract_notes_offline(
    pdf_paths: Sequence[Path] = (),
    eml_paths: Sequence[Path] = (),
    *,
    password: str | None = None,
    allowed_sender_domains: Sequence[str] = DEFAULT_ALLOWED_SENDER_DOMAINS,
    expected_session: date | None = None,
    account_label: str = DEFAULT_ACCOUNT_LABEL,
    max_pdfs: int = DEFAULT_MAX_MESSAGES,
) -> dict[str, Any]:
    """Read bounded offline PDF/EML files and ingest them with zero network."""
    pdf_targets = [Path(path) for path in pdf_paths]
    eml_targets = [Path(path) for path in eml_paths]
    if not pdf_targets and not eml_targets:
        raise PortfolioError("INVALID_ARGUMENT", "offline input is required")
    if pdf_targets and eml_targets:
        mode = "offline_mixed"
    elif pdf_targets:
        mode = "offline_pdf"
    else:
        mode = "offline_eml"
    direct_pdfs = [
        read_regular_file(target, max_bytes=MAX_PDF_BYTES) for target in pdf_targets
    ]
    messages = [
        read_regular_file(target, max_bytes=MAX_RAW_MESSAGE_BYTES)
        for target in eml_targets
    ]
    return _run_ingestion(
        messages=messages,
        direct_pdfs=direct_pdfs,
        mode=mode,
        password=password,
        allowed_sender_domains=allowed_sender_domains,
        expected_session=expected_session,
        account_label=account_label,
        max_pdfs=max_pdfs,
    )


def store_contract_note_reports(
    reports: Sequence[Mapping[str, object]], store_dir: Path
) -> list[str]:
    """Store validated reports as immutable content-addressed private files."""
    directory = Path(store_dir)
    filenames: list[str] = []
    for raw_report in reports:
        report = validate_contract_note_report(raw_report)
        source_sha256 = cast("str", report["source_sha256"])
        filename = f"contract-note-{source_sha256}.json"
        write_immutable_receipt(
            report,
            directory,
            filename,
            conflict_code="IO_ERROR",
            conflict_message="conflicting stored contract note",
        )
        filenames.append(filename)
    return filenames


def _validate_imap_host(host: object) -> str:
    if not isinstance(host, str) or _IMAP_HOST_PATTERN.fullmatch(host) is None:
        raise PortfolioError("INVALID_ARGUMENT", "IMAP host is invalid")
    return host


def _validate_email_user(email_user: object) -> str:
    if not isinstance(email_user, str) or not email_user or len(email_user) > 254:
        raise PortfolioError("INVALID_ARGUMENT", "email user is invalid")
    for character in email_user:
        codepoint = ord(character)
        if codepoint <= 32 or codepoint == 127 or character in ('"', "\\"):
            raise PortfolioError("INVALID_ARGUMENT", "email user is invalid")
    return email_user


def _validate_email_password(email_password: object) -> str:
    if (
        not isinstance(email_password, str)
        or not email_password
        or len(email_password) > 1024
    ):
        raise PortfolioError("INVALID_ARGUMENT", "email password is invalid")
    for character in email_password:
        codepoint = ord(character)
        if codepoint < 32 or codepoint == 127:
            raise PortfolioError("INVALID_ARGUMENT", "email password is invalid")
    return email_password


def _validate_session_date(session: object) -> date:
    if not isinstance(session, date) or isinstance(session, datetime):
        raise PortfolioError("INVALID_ARGUMENT", "session must be a date")
    return session


def _validate_search_days(search_days: object) -> int:
    if (
        not isinstance(search_days, int)
        or isinstance(search_days, bool)
        or search_days < 1
        or search_days > MAX_SEARCH_DAYS
    ):
        raise PortfolioError("INVALID_ARGUMENT", "search days is invalid")
    return search_days


def _validate_max_messages(max_messages: object) -> int:
    if (
        not isinstance(max_messages, int)
        or isinstance(max_messages, bool)
        or max_messages < 1
        or max_messages > MAX_MESSAGES_CAP
    ):
        raise PortfolioError("INVALID_ARGUMENT", "max messages is invalid")
    return max_messages


def _default_imap_factory(host: str) -> ImapSession:
    context = ssl.create_default_context()
    return cast(
        "ImapSession",
        imaplib.IMAP4_SSL(
            host,
            port=IMAP_PORT,
            ssl_context=context,
            timeout=IMAP_TIMEOUT_SECONDS,
        ),
    )


def _imap_call(operation: Callable[[], object], message: str) -> tuple[object, object]:
    try:
        result = operation()
    except Exception:
        raise PortfolioError("PROVIDER_UNAVAILABLE", message) from None
    if not isinstance(result, tuple):
        raise PortfolioError("PROVIDER_UNAVAILABLE", message)
    entry = cast("tuple[object, ...]", result)
    if len(entry) != 2:
        raise PortfolioError("PROVIDER_UNAVAILABLE", message)
    status = entry[0]
    if not isinstance(status, str) or status != "OK":
        raise PortfolioError("PROVIDER_UNAVAILABLE", message)
    return status, entry[1]


def _imap_uid_call(
    client: ImapSession, command: str, *args: object, message: str
) -> tuple[object, object]:
    return _imap_call(lambda: client.uid(command, *args), message)


def _format_imap_date(value: date) -> str:
    return f"{value.day:02d}-{_IMAP_MONTHS[value.month - 1]}-{value.year:04d}"


def _parse_search_response(data: object) -> list[int]:
    if data is None:
        return []
    if not isinstance(data, (list, tuple)):
        raise PortfolioError("MALFORMED_RESPONSE", "IMAP search response is malformed")
    chunks: list[bytes] = []
    for item in cast("Sequence[object]", data):
        if item is None:
            continue
        if not isinstance(item, bytes):
            raise PortfolioError(
                "MALFORMED_RESPONSE", "IMAP search response is malformed"
            )
        chunks.append(item)
    joined = b" ".join(chunks).strip()
    if not joined:
        return []
    uids: set[int] = set()
    for token in joined.split():
        if _UID_TOKEN_PATTERN.fullmatch(token) is None:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "IMAP search response is malformed"
            )
        uids.add(int(token))
    return sorted(uids)


def _search_uids(
    client: ImapSession,
    *,
    domains: Sequence[str],
    since: date,
    before: date,
) -> list[int]:
    since_text = _format_imap_date(since)
    before_text = _format_imap_date(before)
    uids: set[int] = set()
    for domain in sorted(domains):
        result = _imap_uid_call(
            client,
            "SEARCH",
            None,
            "FROM",
            f'"{domain}"',
            "SINCE",
            f'"{since_text}"',
            "BEFORE",
            f'"{before_text}"',
            message="IMAP search failed",
        )
        uids.update(_parse_search_response(result[1]))
    return sorted(uids)


def _extract_fetch_bytes(data: object) -> bytes:
    if not isinstance(data, (list, tuple)):
        raise PortfolioError("MALFORMED_RESPONSE", "IMAP fetch response is malformed")
    payloads: list[bytes] = []
    for item in cast("Sequence[object]", data):
        if isinstance(item, tuple):
            entry = cast("tuple[object, ...]", item)
            if len(entry) != 2:
                raise PortfolioError(
                    "MALFORMED_RESPONSE", "IMAP fetch response is malformed"
                )
            header, payload = entry
            if not isinstance(header, bytes) or not isinstance(payload, bytes):
                raise PortfolioError(
                    "MALFORMED_RESPONSE", "IMAP fetch response is malformed"
                )
            payloads.append(payload)
        elif not isinstance(item, bytes):
            raise PortfolioError(
                "MALFORMED_RESPONSE", "IMAP fetch response is malformed"
            )
    if len(payloads) != 1 or not payloads[0]:
        raise PortfolioError("MALFORMED_RESPONSE", "IMAP fetch response is malformed")
    return payloads[0]


def _fetch_all_messages(client: ImapSession, uids: Sequence[int]) -> list[bytes]:
    raw_messages: list[bytes] = []
    for uid in uids:
        result = _imap_uid_call(
            client,
            "FETCH",
            str(uid),
            IMAP_FETCH_SPEC,
            message="IMAP fetch failed",
        )
        raw_messages.append(_extract_fetch_bytes(result[1]))
    return raw_messages


def _best_effort_logout(client: ImapSession) -> None:
    try:
        client.logout()
    except Exception:
        return


def fetch_and_parse_contract_notes_imap(
    *,
    email_user: str,
    email_password: str,
    session: date,
    host: str = DEFAULT_IMAP_HOST,
    password: str | None = None,
    allowed_sender_domains: Sequence[str] = DEFAULT_ALLOWED_SENDER_DOMAINS,
    search_days: int = 2,
    max_messages: int = DEFAULT_MAX_MESSAGES,
    imap_client: ImapSession | None = None,
    allow_network: bool = False,
    account_label: str = DEFAULT_ACCOUNT_LABEL,
) -> dict[str, Any]:
    """Read-only IMAP ingest bounded by sender domain, date window and limits."""
    validated_host = _validate_imap_host(host)
    validated_user = _validate_email_user(email_user)
    validated_email_password = _validate_email_password(email_password)
    validated_session = _validate_session_date(session)
    validated_domains = _validate_allowed_domains(allowed_sender_domains)
    validated_search_days = _validate_search_days(search_days)
    validated_max_messages = _validate_max_messages(max_messages)
    validated_label = validate_account_label(account_label)
    validated_password = _validate_password(password)
    client: ImapSession
    if imap_client is None:
        if allow_network is not True:
            raise PortfolioError(
                "INVALID_ARGUMENT",
                "network opt-in is required for IMAP ingestion",
            )
        try:
            client = _default_imap_factory(validated_host)
        except Exception:
            raise PortfolioError(
                "PROVIDER_UNAVAILABLE", "IMAP connection failed"
            ) from None
    else:
        client = imap_client
    try:
        _imap_call(
            lambda: client.login(validated_user, validated_email_password),
            "IMAP login failed",
        )
        _imap_call(
            lambda: client.select("INBOX", readonly=True),
            "IMAP mailbox select failed",
        )
        since = validated_session - timedelta(days=validated_search_days)
        before = validated_session + timedelta(days=1)
        uids = _search_uids(
            client,
            domains=validated_domains,
            since=since,
            before=before,
        )
        if len(uids) > validated_max_messages:
            raise PortfolioError(
                "MALFORMED_RESPONSE", "IMAP search result exceeds message limit"
            )
        raw_messages = _fetch_all_messages(client, uids) if uids else []
        return ingest_contract_notes_from_messages(
            raw_messages,
            password=validated_password,
            allowed_sender_domains=validated_domains,
            expected_session=validated_session,
            account_label=validated_label,
            max_pdfs=MAX_MESSAGES_CAP,
            mode="imap_read_only",
        )
    finally:
        _best_effort_logout(client)


def _parse_cli_session(value: object) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise PortfolioError("INVALID_ARGUMENT", "session must be YYYY-MM-DD")
    try:
        return parse_iso_date_strict(value)
    except PortfolioError:
        raise PortfolioError("INVALID_ARGUMENT", "session must be YYYY-MM-DD") from None


def _resolve_cli_email_user(email_user: str | None, email_user_env: str | None) -> str:
    if email_user is not None and email_user_env is not None:
        raise PortfolioError("INVALID_ARGUMENT", "email user options conflict")
    if email_user_env is not None:
        resolved = read_secret_env(email_user_env)
        if not resolved:
            raise PortfolioError("INVALID_ARGUMENT", "email user is required")
        return resolved
    if email_user is None:
        raise PortfolioError("INVALID_ARGUMENT", "email user is required")
    return email_user


def execute_contract_note_ingestion(
    *,
    imap: bool = False,
    offline_pdf: Sequence[Path] = (),
    offline_eml: Sequence[Path] = (),
    session: str | None = None,
    imap_host: str = DEFAULT_IMAP_HOST,
    email_user: str | None = None,
    email_user_env: str | None = None,
    email_password_env: str = DEFAULT_EMAIL_PASSWORD_ENV,
    password_env: str = DEFAULT_PASSWORD_ENV,
    allowed_sender_domains: Sequence[str] | None = None,
    search_days: int = 2,
    max_messages: int = DEFAULT_MAX_MESSAGES,
    max_pdfs: int = DEFAULT_MAX_MESSAGES,
    account_label: str = DEFAULT_ACCOUNT_LABEL,
    allow_network: bool = False,
    store_dir: Path | None = None,
    output: Path | None = None,
) -> dict[str, Any]:
    """Shared CLI action for module and installed ``portfolio`` ingestion."""
    has_offline = bool(offline_pdf or offline_eml)
    if imap and has_offline:
        raise PortfolioError("INVALID_ARGUMENT", "conflicting ingestion modes")
    if not imap and not has_offline:
        raise PortfolioError("INVALID_ARGUMENT", "offline input is required")
    session_value = _parse_cli_session(session)
    contract_password = read_secret_env(password_env)
    _validate_search_days(search_days)
    _validate_max_messages(max_messages)
    _validate_max_pdfs(max_pdfs)
    domains: Sequence[str] = (
        DEFAULT_ALLOWED_SENDER_DOMAINS
        if allowed_sender_domains is None
        else allowed_sender_domains
    )
    if imap:
        if session_value is None:
            raise PortfolioError(
                "INVALID_ARGUMENT", "session is required for IMAP ingestion"
            )
        resolved_user = _resolve_cli_email_user(email_user, email_user_env)
        email_secret = read_secret_env(email_password_env)
        if not email_secret:
            raise PortfolioError("INVALID_ARGUMENT", "email password is required")
        result = fetch_and_parse_contract_notes_imap(
            email_user=resolved_user,
            email_password=email_secret,
            session=session_value,
            host=imap_host,
            password=contract_password,
            allowed_sender_domains=domains,
            search_days=search_days,
            max_messages=max_messages,
            allow_network=allow_network,
            account_label=account_label,
        )
    else:
        result = ingest_contract_notes_offline(
            pdf_paths=offline_pdf,
            eml_paths=offline_eml,
            password=contract_password,
            allowed_sender_domains=domains,
            expected_session=session_value,
            account_label=account_label,
            max_pdfs=max_pdfs,
        )
    if store_dir is not None:
        store_contract_note_reports(
            cast("Sequence[Mapping[str, object]]", result["reports"]), store_dir
        )
    if output is not None:
        write_private_json(result, output)
    return result


def add_contract_note_ingestion_arguments(parser: argparse.ArgumentParser) -> None:
    """Register the shared ingestion CLI flags on one argument parser."""
    parser.add_argument("--offline-pdf", action="append", type=Path, default=[])
    parser.add_argument("--offline-eml", action="append", type=Path, default=[])
    parser.add_argument("--imap", action="store_true")
    parser.add_argument("--imap-host", default=DEFAULT_IMAP_HOST)
    parser.add_argument("--email-user", default=None)
    parser.add_argument("--email-user-env", default=None)
    parser.add_argument("--email-password-env", default=DEFAULT_EMAIL_PASSWORD_ENV)
    parser.add_argument("--password-env", default=DEFAULT_PASSWORD_ENV)
    parser.add_argument("--session", default=None)
    parser.add_argument("--allowed-sender-domain", action="append", default=None)
    parser.add_argument("--search-days", type=int, default=2)
    parser.add_argument("--max-messages", type=int, default=DEFAULT_MAX_MESSAGES)
    parser.add_argument("--max-pdfs", type=int, default=DEFAULT_MAX_MESSAGES)
    parser.add_argument("--account-label", default=DEFAULT_ACCOUNT_LABEL)
    parser.add_argument("--allow-network", action="store_true")
    parser.add_argument("--store-dir", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)


def _build_parser() -> StatementArgumentParser:
    parser = StatementArgumentParser(
        prog="contract-note-ingestion",
        description="Read-only contract-note ingestion from IMAP or offline files.",
        allow_abbrev=False,
    )
    add_contract_note_ingestion_arguments(parser)
    return parser


def _run(args: argparse.Namespace) -> int:
    output = cast("Path | None", args.output)
    result = execute_contract_note_ingestion(
        imap=cast("bool", args.imap),
        offline_pdf=cast("list[Path]", args.offline_pdf),
        offline_eml=cast("list[Path]", args.offline_eml),
        session=cast("str | None", args.session),
        imap_host=cast("str", args.imap_host),
        email_user=cast("str | None", args.email_user),
        email_user_env=cast("str | None", args.email_user_env),
        email_password_env=cast("str", args.email_password_env),
        password_env=cast("str", args.password_env),
        allowed_sender_domains=cast("list[str] | None", args.allowed_sender_domain),
        search_days=cast("int", args.search_days),
        max_messages=cast("int", args.max_messages),
        max_pdfs=cast("int", args.max_pdfs),
        account_label=cast("str", args.account_label),
        allow_network=cast("bool", args.allow_network),
        store_dir=cast("Path | None", args.store_dir),
        output=output,
    )
    if output is None:
        sys.stdout.write(canonical_json(result))
    return 0 if result["status"] == "COMPLETE" else 1


def main(argv: Sequence[str] | None = None) -> int:
    def action() -> int:
        return _run(_build_parser().parse_args(argv))

    return execute_cli(action)


__all__ = [
    "DEFAULT_ALLOWED_SENDER_DOMAINS",
    "DEFAULT_EMAIL_PASSWORD_ENV",
    "DEFAULT_IMAP_HOST",
    "DEFAULT_MAX_MESSAGES",
    "IMAP_FETCH_SPEC",
    "MAX_ALLOWED_SENDER_DOMAINS",
    "MAX_ATTACHMENTS_PER_MESSAGE",
    "MAX_MESSAGES_CAP",
    "MAX_MIME_PARTS",
    "MAX_PDF_ATTACHMENT_BYTES",
    "MAX_RAW_MESSAGE_BYTES",
    "MAX_SEARCH_DAYS",
    "ImapSession",
    "add_contract_note_ingestion_arguments",
    "execute_contract_note_ingestion",
    "fetch_and_parse_contract_notes_imap",
    "ingest_contract_note_pdfs",
    "ingest_contract_notes_from_messages",
    "ingest_contract_notes_offline",
    "main",
    "store_contract_note_reports",
]


if __name__ == "__main__":
    raise SystemExit(main())
