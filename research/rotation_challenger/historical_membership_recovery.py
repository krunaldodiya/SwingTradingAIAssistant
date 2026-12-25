"""Bounded official archived membership capture recovery.

The recovery command is the only network-capable path in this module.  Import
and ledger execution are network-free; synthetic tests inject the HTTP
transport.  Only validated official Wayback captures for Nifty 500 and Nifty
200 are written, atomically and exclusively under the new data-root subtree
``universe_snapshots/official-membership-captures-v2/{index}/``.
"""

from __future__ import annotations

import argparse
import base64
import csv
import gzip
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import zlib
from collections import Counter
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlencode, urlsplit

SCHEMA: Final = "official-membership-capture-recovery@v1"
RECEIPT_SCHEMA: Final = "official-membership-capture@v1"
RECEIPT_KEYS: Final = frozenset(
    {
        "schema",
        "index",
        "original",
        "archived_url",
        "captured_at",
        "cdx_sha1_base32",
        "memento_datetime",
        "body_sha256",
        "raw_filename",
        "official_constituents",
    }
)
INDEXES: Final = ("nifty200", "nifty500")
ROSTER_HEADER: Final = [
    "Company Name",
    "Industry",
    "Symbol",
    "Series",
    "ISIN Code",
]
ROSTER_BOUNDS: Final = {"nifty500": (495, 510), "nifty200": (195, 210)}
ROSTER_TITLE_ALIASES: Final = {
    "nifty500": frozenset({"s&p cnx 500", "cnx 500", "nifty 500"}),
    "nifty200": frozenset({"nifty 200"}),
}
MAX_CANDIDATES_PER_INDEX: Final = 100
MAX_CDX_ROWS: Final = 500
MAX_RESPONSE_BODY_BYTES: Final = 1_000_000
MAX_ROSTER_BYTES: Final = 1_000_000
REQUEST_TIMEOUT_SECONDS: Final = 30.0
CDX_MIN_DATE: Final = date(2009, 1, 1)
CDX_BASE_URL: Final = "https://web.archive.org/cdx/search/cdx"
WEB_ARCHIVE_BASE_URL: Final = "https://web.archive.org"
CDX_COLUMNS: Final = [
    "urlkey",
    "timestamp",
    "original",
    "mimetype",
    "statuscode",
    "digest",
    "length",
]
ALLOWED_HOSTS: Final = frozenset(
    {
        "niftyindices.com",
        "www.niftyindices.com",
        "nseindia.com",
        "www.nseindia.com",
        "archives.nseindia.com",
        "nsearchives.nseindia.com",
    }
)
NIFTY_INDICES_HOSTS: Final = ("niftyindices.com", "www.niftyindices.com")
NSE_HOSTS: Final = (
    "nseindia.com",
    "www.nseindia.com",
    "archives.nseindia.com",
    "nsearchives.nseindia.com",
)
OFFICIAL_ORIGINS: Final = {
    "nifty500": tuple(
        sorted(
            {
                *(
                    (host, "/IndexConstituent/ind_nifty500list.csv")
                    for host in NIFTY_INDICES_HOSTS
                ),
                *(
                    (host, path)
                    for host in NSE_HOSTS
                    for path in (
                        "/content/indices/ind_cnx500list.csv",
                        "/content/indices/ind_nifty500list.csv",
                    )
                ),
            }
        )
    ),
    "nifty200": tuple(
        sorted(
            {
                *(
                    (host, "/IndexConstituent/ind_nifty200list.csv")
                    for host in NIFTY_INDICES_HOSTS
                ),
                *(
                    (host, "/content/indices/ind_nifty200list.csv")
                    for host in NSE_HOSTS
                ),
            }
        )
    ),
}
_ORIGIN_SETS: Final = {
    index: frozenset(origins) for index, origins in OFFICIAL_ORIGINS.items()
}

_SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9.&_-]{0,31}\Z")
_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_TIMESTAMP = re.compile(r"[0-9]{14}\Z")
_CDX_DIGEST = re.compile(r"[A-Z2-7]{32}\Z")
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_V2_RECEIPT_FILENAME = re.compile(r"([0-9]{14})-([0-9a-f]{64})\.json\Z")
_V2_RAW_FILENAME = re.compile(r"([0-9a-f]{64})\.raw\Z")
_TITLE = re.compile(
    r"constituents[ \t]+list[ \t]+of[ \t]+(.+?)\Z",
    re.IGNORECASE | re.ASCII,
)
_JSON_MAX_DEPTH = 16


class RecoveryError(ValueError):
    """Sanitized fail-closed recovery validation error."""


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        del message
        raise RecoveryError("invalid command line arguments")


class _ClientFailure(RuntimeError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class _DiscoveryFailure(RuntimeError):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


class _RowRejected(RuntimeError):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


class _ReplayFailure(RuntimeError):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True, slots=True)
class OfficialRoster:
    symbols: tuple[str, ...]
    row_count: int


@dataclass(frozen=True, slots=True)
class _Candidate:
    stamp: str
    captured_at_utc: datetime
    cdx_sha1_base32: str
    original: str


@dataclass(frozen=True, slots=True)
class _ValidatedCapture:
    index: str
    original: str
    archived_url: str
    captured_at_utc: datetime
    cdx_sha1_base32: str
    memento_datetime: str
    body_sha256: str
    raw_bytes: bytes
    raw_filename: str
    receipt_filename: str
    receipt_bytes: bytes
    row_count: int


def _fail(message: str) -> None:
    raise RecoveryError(message)


def normalize_official_url(url: str, index: str) -> str | None:  # noqa: C901
    """Return canonical official URL for an allowlisted index origin."""
    if index not in _ORIGIN_SETS or not isinstance(url, str):
        return None
    if not url or len(url) > 2048 or url != url.strip():
        return None
    if any(character in url for character in "?#"):
        return None
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"}:
        return None
    if (
        "@" in parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
    ):
        return None
    host = parsed.hostname
    if host is None:
        return None
    host = host.lower()
    if host not in ALLOWED_HOSTS:
        return None
    netloc = parsed.netloc.lower()
    if netloc not in {host, f"{host}:80", f"{host}:443"}:
        return None
    path = parsed.path
    if (host, path) not in _ORIGIN_SETS[index]:
        return None
    return f"https://{host}{path}"


def _decode_roster_body(body: bytes, context: str) -> bytes:
    if not isinstance(body, (bytes, bytearray)) or not body:
        _fail(f"{context} CSV empty")
    raw = bytes(body)
    if len(raw) > MAX_ROSTER_BYTES:
        _fail(f"{context} body too large")
    if raw[:2] != b"\x1f\x8b":
        return raw
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as archive:
            decoded = archive.read(MAX_ROSTER_BYTES + 1)
    except (OSError, EOFError, ValueError, zlib.error):
        _fail(f"{context} gzip invalid")
    if len(decoded) > MAX_ROSTER_BYTES:
        _fail(f"{context} body too large")
    return decoded


def parse_official_roster_csv(body: bytes, index: str) -> OfficialRoster:  # noqa: C901
    """Validate a current or legacy official constituent CSV roster."""
    if index not in ROSTER_BOUNDS:
        _fail("roster index invalid")
    raw = _decode_roster_body(body, "roster")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        _fail("roster CSV encoding invalid")
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error:
        _fail("roster CSV malformed")

    def blank(row: list[str]) -> bool:
        return not row or (len(row) == 1 and row[0] == "")

    header_index: int | None = None
    for position, row in enumerate(rows[:5]):
        if row == ROSTER_HEADER:
            header_index = position
            break
    if header_index is None:
        _fail("roster CSV header invalid")
    title_seen = False
    for row in rows[:header_index]:
        if blank(row):
            continue
        if len(row) != 1:
            _fail("roster CSV preamble invalid")
        title = row[0]
        if not title.isascii():
            _fail("roster CSV preamble invalid")
        match = _TITLE.fullmatch(title.strip())
        if match is None:
            _fail("roster CSV preamble invalid")
        alias = match.group(1).strip().casefold()
        if alias not in ROSTER_TITLE_ALIASES[index]:
            _fail("roster CSV title index mismatch")
        if title_seen:
            _fail("roster CSV preamble invalid")
        title_seen = True

    data = rows[header_index + 1 :]
    while data and blank(data[0]):
        data.pop(0)
    while data and blank(data[-1]):
        data.pop()
    if any(blank(row) for row in data):
        _fail("roster CSV interior blank row")
    symbols: set[str] = set()
    isins: set[str] = set()
    for row in data:
        if len(row) != 5:
            _fail("roster CSV row invalid")
        company, industry, symbol, series, isin = row
        if (
            not company.strip()
            or not industry.strip()
            or _SYMBOL.fullmatch(symbol) is None
            or series not in {"EQ", "BE", "RR"}
            or _ISIN.fullmatch(isin) is None
            or symbol in symbols
            or isin in isins
        ):
            _fail("roster CSV row invalid")
        symbols.add(symbol)
        isins.add(isin)
    low, high = ROSTER_BOUNDS[index]
    if not low <= len(data) <= high:
        _fail("roster CSV row count invalid")
    return OfficialRoster(tuple(sorted(symbols)), len(data))


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _reject_nonfinite_json_constant(value: str) -> Any:
    del value
    raise ValueError("nonfinite constant")


def _load_json_object(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_RESPONSE_BODY_BYTES:
        _fail("JSON response too large")
    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_json_keys,
            parse_constant=_reject_nonfinite_json_constant,
        )
    except (UnicodeDecodeError, ValueError):
        raise RecoveryError("existing capture receipt invalid") from None
    if not isinstance(value, dict):
        raise RecoveryError("existing capture receipt invalid")
    return value


def _parse_aware_datetime(value: object) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise RecoveryError("existing capture receipt invalid")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise RecoveryError("existing capture receipt invalid") from None
    if parsed.utcoffset() is None:
        raise RecoveryError("existing capture receipt invalid")
    return parsed.astimezone(UTC)


def _read_bounded_regular(path: Path, max_bytes: int) -> bytes:
    try:
        if path.is_symlink() or not path.is_file():
            raise RecoveryError("existing capture file invalid")
        if path.stat().st_size > max_bytes:
            raise RecoveryError("existing capture file too large")
        return path.read_bytes()
    except RecoveryError:
        raise
    except OSError:
        raise RecoveryError("existing capture file unreadable") from None


class _Client:
    """Thin wrapper over the approved NSE provider/transport boundary."""

    def __init__(self, root: Path, transport: Any, max_requests: int) -> None:
        from swing_trading_ai_assistant.market_data.http import (  # noqa: PLC0415
            UrllibHttpTransport,
        )
        from swing_trading_ai_assistant.market_data.nse_bhavcopy import (  # noqa: PLC0415
            NseBhavcopyProvider,
        )

        if transport is None:
            transport = UrllibHttpTransport(
                timeout_seconds=REQUEST_TIMEOUT_SECONDS,
                max_body_bytes=MAX_RESPONSE_BODY_BYTES,
            )
        self._provider = NseBhavcopyProvider(
            storage_root=root,
            transport=transport,
            max_requests=max_requests,
            max_body_bytes=MAX_RESPONSE_BODY_BYTES,
            cache_raw=False,
        )

    def get(self, url: str, accept: str) -> Any:
        try:
            return self._provider._get(url, accept)  # noqa: SLF001
        except Exception as error:  # noqa: BLE001 - sanitized provider boundary
            code = getattr(error, "code", None)
            if code == "SOURCE_RESPONSE_LIMIT":
                raise _ClientFailure("response_too_large") from None
            if code == "REQUEST_BUDGET_EXHAUSTED":
                raise _ClientFailure("request_budget_exhausted") from None
            if code == "RATE_LIMITED":
                raise _ClientFailure("rate_limited") from None
            raise _ClientFailure("request_failed") from None


def _load_old_archive_keys(
    root: Path,
    keys: dict[str, set[tuple[str, str]]],
    stamps: dict[str, set[str]],
) -> None:
    directory = root / "universe_snapshots" / "official-nifty500-archive"
    if not directory.exists():
        return
    if directory.is_symlink() or not directory.is_dir():
        raise RecoveryError("existing capture directory invalid")
    try:
        paths = sorted(directory.glob("2*.json"))
    except OSError:
        raise RecoveryError("existing capture directory unreadable") from None
    for path in paths:
        raw = _read_bounded_regular(path, MAX_RESPONSE_BODY_BYTES)
        payload = _load_json_object(raw)
        captured = _parse_aware_datetime(payload.get("captured_at"))
        cdx = payload.get("cdx_sha1_base32")
        if not isinstance(cdx, str) or _CDX_DIGEST.fullmatch(cdx) is None:
            raise RecoveryError("existing capture receipt invalid")
        stamp = captured.strftime("%Y%m%d%H%M%S")
        keys["nifty500"].add((stamp, cdx))
        stamps["nifty500"].add(stamp)


def _validate_existing_v2_receipt(  # noqa: C901
    directory: Path,
    path: Path,
    payload: dict[str, Any],
    index: str,
    raw_names: set[str],
) -> tuple[str, str]:
    if set(payload) != RECEIPT_KEYS:
        raise RecoveryError("existing capture receipt invalid")
    if payload.get("schema") != RECEIPT_SCHEMA or payload.get("index") != index:
        raise RecoveryError("existing capture receipt invalid")
    filename_match = _V2_RECEIPT_FILENAME.fullmatch(path.name)
    if filename_match is None:
        raise RecoveryError("existing capture receipt invalid")
    captured = _parse_aware_datetime(payload.get("captured_at"))
    stamp = captured.strftime("%Y%m%d%H%M%S")
    body_sha = payload.get("body_sha256")
    cdx = payload.get("cdx_sha1_base32")
    if (
        not isinstance(body_sha, str)
        or _HASH.fullmatch(body_sha) is None
        or not isinstance(cdx, str)
        or _CDX_DIGEST.fullmatch(cdx) is None
        or filename_match.group(1) != stamp
        or filename_match.group(2) != body_sha
    ):
        raise RecoveryError("existing capture receipt invalid")
    original = payload.get("original")
    if (
        not isinstance(original, str)
        or normalize_official_url(original, index) != original
    ):
        raise RecoveryError("existing capture receipt invalid")
    memento_raw = payload.get("memento_datetime")
    if not isinstance(memento_raw, str):
        raise RecoveryError("existing capture receipt invalid")
    try:
        memento = parsedate_to_datetime(memento_raw)
    except (TypeError, ValueError):
        raise RecoveryError("existing capture receipt invalid") from None
    if memento is None or memento.utcoffset() is None:
        raise RecoveryError("existing capture receipt invalid")
    if memento.astimezone(UTC) != captured:
        raise RecoveryError("existing capture receipt invalid")
    locator = original.split("://", 1)[1]
    expected_archive = f"{WEB_ARCHIVE_BASE_URL}/web/{stamp}id_/{locator}"
    if payload.get("archived_url") != expected_archive:
        raise RecoveryError("existing capture receipt invalid")
    raw_filename = payload.get("raw_filename")
    if raw_filename != f"{body_sha}.raw" or raw_filename not in raw_names:
        raise RecoveryError("existing capture receipt invalid")
    raw_path = directory / raw_filename
    raw_bytes = _read_bounded_regular(raw_path, MAX_ROSTER_BYTES)
    if hashlib.sha256(raw_bytes).hexdigest() != body_sha:
        raise RecoveryError("existing capture receipt invalid")
    computed = base64.b32encode(
        hashlib.sha1(raw_bytes, usedforsecurity=False).digest()
    ).decode()
    if computed != cdx:
        raise RecoveryError("existing capture receipt invalid")
    try:
        roster = parse_official_roster_csv(raw_bytes, index)
    except RecoveryError:
        raise RecoveryError("existing capture receipt invalid") from None
    official_count = payload.get("official_constituents")
    if type(official_count) is not int or official_count != roster.row_count:
        raise RecoveryError("existing capture receipt invalid")
    return stamp, cdx


def _load_v2_keys(  # noqa: C901
    root: Path,
    selected: tuple[str, ...],
    keys: dict[str, set[tuple[str, str]]],
    stamps: dict[str, set[str]],
) -> None:
    base = root / "universe_snapshots" / "official-membership-captures-v2"
    if not base.exists():
        return
    if base.is_symlink() or not base.is_dir():
        raise RecoveryError("v2 capture directory invalid")
    try:
        entries = sorted(base.iterdir())
    except OSError:
        raise RecoveryError("v2 capture directory unreadable") from None
    for entry in entries:
        if entry.name not in INDEXES or entry.is_symlink() or not entry.is_dir():
            raise RecoveryError("v2 capture directory invalid")
    for index in selected:
        directory = base / index
        if not directory.exists():
            continue
        if directory.is_symlink() or not directory.is_dir():
            raise RecoveryError("v2 capture directory invalid")
        receipt_paths: list[Path] = []
        raw_paths: set[str] = set()
        try:
            files = sorted(directory.iterdir())
        except OSError:
            raise RecoveryError("v2 capture directory unreadable") from None
        for entry in files:
            if entry.is_symlink() or not entry.is_file():
                raise RecoveryError("v2 capture directory invalid")
            if _V2_RECEIPT_FILENAME.fullmatch(entry.name):
                receipt_paths.append(entry)
            elif _V2_RAW_FILENAME.fullmatch(entry.name):
                raw_paths.add(entry.name)
            else:
                raise RecoveryError("v2 capture directory invalid")
        referenced: set[str] = set()
        for path in receipt_paths:
            payload = _load_json_object(
                _read_bounded_regular(path, MAX_RESPONSE_BODY_BYTES)
            )
            stamp, cdx = _validate_existing_v2_receipt(
                directory, path, payload, index, raw_paths
            )
            keys[index].add((stamp, cdx))
            stamps[index].add(stamp)
            raw_name = payload["raw_filename"]
            if not isinstance(raw_name, str):
                raise RecoveryError("existing capture receipt invalid")
            referenced.add(raw_name)
        if raw_paths != referenced:
            raise RecoveryError("v2 capture directory invalid")


def _discovery_failure_reason(code: str) -> str:
    if code == "response_too_large":
        return "cdx_response_too_large"
    return "cdx_request_failed"


def _parse_cdx_row(row: object, index: str, as_of: date) -> _Candidate:
    if (
        not isinstance(row, list)
        or len(row) != 7
        or any(type(value) is not str for value in row)
    ):
        raise _RowRejected("cdx_row_invalid")
    urlkey, stamp, original, mimetype, statuscode, digest, length = row
    if (
        not urlkey
        or len(urlkey) > 2048
        or len(original) > 2048
        or len(mimetype) > 128
        or len(length) > 20
        or not (length.isdigit() or length == "-")
    ):
        raise _RowRejected("cdx_row_invalid")
    if _TIMESTAMP.fullmatch(stamp) is None:
        raise _RowRejected("cdx_timestamp_invalid")
    try:
        captured = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    except ValueError:
        raise _RowRejected("cdx_timestamp_invalid") from None
    if captured.date() < CDX_MIN_DATE or captured.date() > as_of:
        raise _RowRejected("cdx_timestamp_invalid")
    if statuscode != "200":
        raise _RowRejected("cdx_status_invalid")
    if _CDX_DIGEST.fullmatch(digest) is None:
        raise _RowRejected("cdx_digest_invalid")
    canonical = normalize_official_url(original, index)
    if canonical is None:
        raise _RowRejected("cdx_origin_invalid")
    return _Candidate(stamp, captured, digest, canonical)


def _parse_cdx_payload(
    body: bytes,
    index: str,
    as_of: date,
    rejected: Counter[str],
) -> list[_Candidate]:
    if len(body) > MAX_RESPONSE_BODY_BYTES:
        raise _DiscoveryFailure("cdx_response_too_large")
    try:
        records = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_json_keys,
            parse_constant=_reject_nonfinite_json_constant,
        )
    except (UnicodeDecodeError, ValueError):
        raise _DiscoveryFailure("cdx_invalid_response") from None
    if not isinstance(records, list):
        raise _DiscoveryFailure("cdx_invalid_response")
    if not records:
        return []
    if records[0] != CDX_COLUMNS:
        raise _DiscoveryFailure("cdx_invalid_header")
    rows = records[1:]
    if len(rows) > MAX_CDX_ROWS:
        raise _DiscoveryFailure("cdx_row_limit")
    candidates: list[_Candidate] = []
    for row in rows:
        try:
            candidates.append(_parse_cdx_row(row, index, as_of))
        except _RowRejected as error:
            rejected[error.reason] += 1
    return candidates


@dataclass(slots=True)
class _DiscoveryResult:
    origins_queried: int
    rows_valid: int
    rejected: Counter[str]
    discovery_failed: Counter[str]
    candidates: list[_Candidate]
    duplicates_collapsed: int
    candidates_discovered: int
    over_limit_skipped: int


def _discover_index(client: _Client, index: str, as_of: date) -> _DiscoveryResult:
    rejected: Counter[str] = Counter()
    discovery_failed: Counter[str] = Counter()
    seen: dict[tuple[str, str], _Candidate] = {}
    rows_valid = 0
    duplicates = 0
    origins_queried = 0
    for host, path in OFFICIAL_ORIGINS[index]:
        locator = f"{host}{path}"
        query = urlencode(
            {
                "url": locator,
                "from": CDX_MIN_DATE.strftime("%Y%m%d"),
                "to": as_of.strftime("%Y%m%d"),
                "output": "json",
                "filter": "statuscode:200",
                "collapse": "digest",
                "limit": MAX_CDX_ROWS,
            }
        )
        url = f"{CDX_BASE_URL}?{query}"
        origins_queried += 1
        try:
            response = client.get(url, "application/json")
        except _ClientFailure as error:
            discovery_failed[_discovery_failure_reason(error.code)] += 1
            continue
        if response.status_code != 200:
            discovery_failed["cdx_http_status"] += 1
            continue
        try:
            rows = _parse_cdx_payload(response.body, index, as_of, rejected)
        except _DiscoveryFailure as error:
            discovery_failed[error.reason] += 1
            continue
        for candidate in rows:
            rows_valid += 1
            key = (candidate.stamp, candidate.cdx_sha1_base32)
            prior = seen.get(key)
            if prior is None:
                seen[key] = candidate
                continue
            duplicates += 1
            if candidate.original < prior.original:
                seen[key] = candidate
    ordered = sorted(
        seen.values(),
        key=lambda candidate: (
            candidate.captured_at_utc,
            candidate.stamp,
            candidate.cdx_sha1_base32,
            candidate.original,
        ),
    )
    over_limit = max(0, len(ordered) - MAX_CANDIDATES_PER_INDEX)
    return _DiscoveryResult(
        origins_queried=origins_queried,
        rows_valid=rows_valid,
        rejected=rejected,
        discovery_failed=discovery_failed,
        candidates=ordered[:MAX_CANDIDATES_PER_INDEX],
        duplicates_collapsed=duplicates,
        candidates_discovered=len(ordered),
        over_limit_skipped=over_limit,
    )


def _archived_url(stamp: str, original: str) -> str:
    locator = original.split("://", 1)[1]
    return f"{WEB_ARCHIVE_BASE_URL}/web/{stamp}id_/{locator}"


def _validate_replay(  # noqa: C901
    response: Any,
    index: str,
    candidate: _Candidate,
) -> _ValidatedCapture:
    if response.status_code != 200:
        raise _ReplayFailure("replay_http_status")
    raw_bytes = response.body
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise _ReplayFailure("replay_request_failed")
    raw = bytes(raw_bytes)
    if len(raw) > MAX_ROSTER_BYTES:
        raise _ReplayFailure("replay_body_too_large")
    try:
        mementos = response.headers.get_all("Memento-Datetime")
    except (AttributeError, TypeError):
        raise _ReplayFailure("replay_memento_invalid") from None
    if not mementos:
        raise _ReplayFailure("replay_memento_missing")
    if len(mementos) != 1:
        raise _ReplayFailure("replay_memento_invalid")
    memento_raw = mementos[0].strip()
    if not memento_raw:
        raise _ReplayFailure("replay_memento_invalid")
    try:
        memento = parsedate_to_datetime(memento_raw)
    except (TypeError, ValueError):
        raise _ReplayFailure("replay_memento_invalid") from None
    if memento is None or memento.utcoffset() is None:
        raise _ReplayFailure("replay_memento_invalid")
    if memento.astimezone(UTC) != candidate.captured_at_utc:
        raise _ReplayFailure("replay_memento_mismatch")
    computed = base64.b32encode(
        hashlib.sha1(raw, usedforsecurity=False).digest()
    ).decode()
    if computed != candidate.cdx_sha1_base32:
        raise _ReplayFailure("replay_cdx_mismatch")
    body_sha = hashlib.sha256(raw).hexdigest()
    try:
        roster = parse_official_roster_csv(raw, index)
    except RecoveryError as error:
        message = str(error)
        if "gzip invalid" in message:
            raise _ReplayFailure("replay_gzip_invalid") from None
        if "body too large" in message:
            raise _ReplayFailure("replay_body_too_large") from None
        raise _ReplayFailure("replay_roster_invalid") from None
    original = candidate.original
    archived_url = _archived_url(candidate.stamp, original)
    receipt: dict[str, Any] = {
        "schema": RECEIPT_SCHEMA,
        "index": index,
        "original": original,
        "archived_url": archived_url,
        "captured_at": candidate.captured_at_utc.isoformat(),
        "cdx_sha1_base32": candidate.cdx_sha1_base32,
        "memento_datetime": memento_raw,
        "body_sha256": body_sha,
        "raw_filename": f"{body_sha}.raw",
        "official_constituents": roster.row_count,
    }
    receipt_bytes = (
        json.dumps(receipt, sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    ).encode("utf-8")
    return _ValidatedCapture(
        index=index,
        original=original,
        archived_url=archived_url,
        captured_at_utc=candidate.captured_at_utc,
        cdx_sha1_base32=candidate.cdx_sha1_base32,
        memento_datetime=memento_raw,
        body_sha256=body_sha,
        raw_bytes=raw,
        raw_filename=f"{body_sha}.raw",
        receipt_filename=f"{candidate.stamp}-{body_sha}.json",
        receipt_bytes=receipt_bytes,
        row_count=roster.row_count,
    )


def _replay_client_failure(code: str) -> str:
    if code == "response_too_large":
        return "replay_response_too_large"
    return "replay_request_failed"


def _summary_index_totals() -> dict[str, Any]:
    return {
        "origins_queried": 0,
        "cdx_rows_valid": 0,
        "rows_rejected_by_reason": {},
        "duplicates_collapsed": 0,
        "candidates_discovered": 0,
        "over_limit_skipped": 0,
        "skipped_existing": 0,
        "replay_attempted": 0,
        "failed_by_reason": {},
        "discovery_failed_by_reason": {},
        "captures_written": 0,
        "captures_already_identical": 0,
        "recovery_capture_digests": [],
        "_rejected_counter": Counter(),
        "_discovery_counter": Counter(),
        "_failed_counter": Counter(),
    }


def _empty_summary(as_of: date) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "as_of": as_of.isoformat(),
        "indexes": {index: _summary_index_totals() for index in INDEXES},
    }


def _finalize_index_stats(stats: dict[str, Any]) -> None:
    rejected = stats.pop("_rejected_counter")
    stats["rows_rejected_by_reason"] = {
        reason: int(rejected[reason]) for reason in sorted(rejected)
    }
    discovery_counter = stats.pop("_discovery_counter")
    stats["discovery_failed_by_reason"] = {
        reason: int(discovery_counter[reason]) for reason in sorted(discovery_counter)
    }
    failed_counter = stats.pop("_failed_counter")
    stats["failed_by_reason"] = {
        reason: int(failed_counter[reason]) for reason in sorted(failed_counter)
    }
    stats["recovery_capture_digests"] = sorted(
        stats["recovery_capture_digests"],
        key=lambda item: (
            item["captured_at"],
            item["body_sha256"],
            item["cdx_sha1_base32"],
        ),
    )


def _build_totals(indexes: dict[str, dict[str, Any]]) -> dict[str, Any]:
    totals: dict[str, Any] = {
        "origins_queried": 0,
        "cdx_rows_valid": 0,
        "rows_rejected": 0,
        "duplicates_collapsed": 0,
        "candidates_discovered": 0,
        "over_limit_skipped": 0,
        "skipped_existing": 0,
        "replay_attempted": 0,
        "failed_candidates": 0,
        "discovery_failures": 0,
        "captures_written": 0,
        "captures_already_identical": 0,
    }
    for stats in indexes.values():
        for key in (
            "origins_queried",
            "cdx_rows_valid",
            "duplicates_collapsed",
            "candidates_discovered",
            "over_limit_skipped",
            "skipped_existing",
            "replay_attempted",
            "captures_written",
            "captures_already_identical",
        ):
            totals[key] += int(stats[key])
        totals["rows_rejected"] += sum(stats["rows_rejected_by_reason"].values())
        totals["failed_candidates"] += sum(stats["failed_by_reason"].values())
        totals["discovery_failures"] += sum(
            stats["discovery_failed_by_reason"].values()
        )
    return totals


def _aggregate_reasons(indexes: dict[str, dict[str, Any]], key: str) -> dict[str, int]:
    aggregate: Counter[str] = Counter()
    for stats in indexes.values():
        aggregate.update(stats[key])
    return {reason: int(aggregate[reason]) for reason in sorted(aggregate)}


def _check_directory_chain(root: Path, parts: tuple[str, ...]) -> None:
    current = root
    for part in parts:
        current = current / part
        if not current.exists():
            return
        if current.is_symlink() or not current.is_dir():
            raise RecoveryError("capture directory invalid")


def _preflight_target(path: Path, payload: bytes) -> bool:
    if not path.exists():
        return True
    if path.is_symlink() or not path.is_file():
        raise RecoveryError("conflicting capture file")
    try:
        existing = path.read_bytes()
    except OSError:
        raise RecoveryError("conflicting capture file") from None
    if existing != payload:
        raise RecoveryError("conflicting capture file")
    return False


def _ensure_directory(root: Path, parts: tuple[str, ...]) -> list[Path]:
    created: list[Path] = []
    current = root
    for part in parts:
        current = current / part
        if current.exists():
            if current.is_symlink() or not current.is_dir():
                raise RecoveryError("capture directory invalid")
            continue
        try:
            current.mkdir()
        except OSError:
            raise RecoveryError("capture directory unwritable") from None
        created.append(current)
    return created


def _atomic_create(path: Path, payload: bytes) -> bool:  # noqa: C901
    if path.exists():
        if path.is_symlink() or not path.is_file():
            raise RecoveryError("conflicting capture file")
        try:
            if path.read_bytes() != payload:
                raise RecoveryError("conflicting capture file")
        except OSError:
            raise RecoveryError("conflicting capture file") from None
        return False
    tmp_path: str | None = None
    try:
        fd, tmp_path = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(tmp_path, 0o644)
        try:
            os.link(tmp_path, path)
        except FileExistsError:
            if path.is_symlink() or not path.is_file():
                raise RecoveryError("conflicting capture file") from None
            try:
                existing = path.read_bytes()
            except OSError:
                raise RecoveryError("conflicting capture file") from None
            if existing != payload:
                raise RecoveryError("conflicting capture file") from None
            return False
        return True
    except RecoveryError:
        raise
    except OSError:
        raise RecoveryError("capture file unwritable") from None
    finally:
        if tmp_path is not None:
            with suppress(OSError):
                os.unlink(tmp_path)


def _commit_captures(  # noqa: C901
    root: Path, pending: list[_ValidatedCapture]
) -> list[tuple[_ValidatedCapture, bool]]:
    if not pending:
        return []
    by_stamp: dict[tuple[str, str], _ValidatedCapture] = {}
    for capture in pending:
        key = (capture.index, capture.captured_at_utc.isoformat())
        prior = by_stamp.get(key)
        if prior is not None and (
            prior.body_sha256 != capture.body_sha256
            or prior.raw_bytes != capture.raw_bytes
        ):
            raise RecoveryError("conflicting capture timestamps")
        by_stamp[key] = capture
    planned: list[tuple[_ValidatedCapture, Path, bytes, Path, bytes, bool, bool]] = []
    root_parts = ("universe_snapshots", "official-membership-captures-v2")
    _check_directory_chain(root, root_parts)
    for capture in pending:
        parts = (*root_parts, capture.index)
        _check_directory_chain(root, parts)
        directory = root.joinpath(*parts)
        raw_path = directory / capture.raw_filename
        receipt_path = directory / capture.receipt_filename
        raw_needs_write = _preflight_target(raw_path, capture.raw_bytes)
        receipt_needs_write = _preflight_target(receipt_path, capture.receipt_bytes)
        planned.append(
            (
                capture,
                raw_path,
                capture.raw_bytes,
                receipt_path,
                capture.receipt_bytes,
                raw_needs_write,
                receipt_needs_write,
            )
        )
    created_files: list[Path] = []
    created_dirs: list[Path] = []
    results: list[tuple[_ValidatedCapture, bool]] = []
    try:
        for (
            capture,
            raw_path,
            raw_payload,
            receipt_path,
            receipt_payload,
            raw_needs_write,
            receipt_needs_write,
        ) in planned:
            parts = (*root_parts, capture.index)
            for directory in _ensure_directory(root, parts):
                if directory not in created_dirs:
                    created_dirs.append(directory)
            wrote = False
            if raw_needs_write and _atomic_create(raw_path, raw_payload):
                created_files.append(raw_path)
                wrote = True
            if receipt_needs_write and _atomic_create(receipt_path, receipt_payload):
                created_files.append(receipt_path)
                wrote = True
            results.append((capture, wrote))
    except RecoveryError:
        for path in reversed(created_files):
            with suppress(OSError):
                os.unlink(path)
        for directory in reversed(created_dirs):
            with suppress(OSError):
                directory.rmdir()
        raise
    return results


def _run_recovery(  # noqa: C901
    *,
    root: Path,
    selected: tuple[str, ...],
    as_of: date,
    transport: Any,
) -> dict[str, Any]:
    summary = _empty_summary(as_of)
    existing_keys: dict[str, set[tuple[str, str]]] = {index: set() for index in INDEXES}
    existing_stamps: dict[str, set[str]] = {index: set() for index in INDEXES}
    if "nifty500" in selected:
        _load_old_archive_keys(root, existing_keys, existing_stamps)
    _load_v2_keys(root, selected, existing_keys, existing_stamps)
    max_requests = sum(
        len(OFFICIAL_ORIGINS[index]) + MAX_CANDIDATES_PER_INDEX for index in selected
    )
    client = _Client(root, transport, max_requests)
    pending: list[_ValidatedCapture] = []
    pending_stamps: dict[str, set[str]] = {index: set() for index in INDEXES}
    for index in selected:
        stats = summary["indexes"][index]
        discovery = _discover_index(client, index, as_of)
        stats["origins_queried"] = discovery.origins_queried
        stats["cdx_rows_valid"] = discovery.rows_valid
        stats["_rejected_counter"].update(discovery.rejected)
        stats["_discovery_counter"].update(discovery.discovery_failed)
        stats["duplicates_collapsed"] = discovery.duplicates_collapsed
        stats["candidates_discovered"] = discovery.candidates_discovered
        stats["over_limit_skipped"] = discovery.over_limit_skipped
        failed: Counter[str] = stats["_failed_counter"]
        for candidate in discovery.candidates:
            key = (candidate.stamp, candidate.cdx_sha1_base32)
            if key in existing_keys[index]:
                stats["skipped_existing"] += 1
                continue
            if (
                candidate.stamp in existing_stamps[index]
                or candidate.stamp in pending_stamps[index]
            ):
                failed["capture_timestamp_conflict"] += 1
                continue
            stats["replay_attempted"] += 1
            try:
                response = client.get(
                    _archived_url(candidate.stamp, candidate.original),
                    "text/csv,*/*",
                )
            except _ClientFailure as error:
                failed[_replay_client_failure(error.code)] += 1
                continue
            try:
                validated = _validate_replay(response, index, candidate)
            except _ReplayFailure as error:
                failed[error.reason] += 1
                continue
            pending.append(validated)
            pending_stamps[index].add(candidate.stamp)
    committed = _commit_captures(root, pending)
    for capture, wrote in committed:
        stats = summary["indexes"][capture.index]
        if wrote:
            stats["captures_written"] += 1
        else:
            stats["captures_already_identical"] += 1
        stats["recovery_capture_digests"].append(
            {
                "captured_at": capture.captured_at_utc.isoformat(),
                "body_sha256": capture.body_sha256,
                "cdx_sha1_base32": capture.cdx_sha1_base32,
                "official_constituents": capture.row_count,
            }
        )
    for stats in summary["indexes"].values():
        _finalize_index_stats(stats)
    summary["totals"] = _build_totals(summary["indexes"])
    summary["failed_by_reason"] = _aggregate_reasons(
        summary["indexes"], "failed_by_reason"
    )
    summary["discovery_failed_by_reason"] = _aggregate_reasons(
        summary["indexes"], "discovery_failed_by_reason"
    )
    summary["rows_rejected_by_reason"] = _aggregate_reasons(
        summary["indexes"], "rows_rejected_by_reason"
    )
    return summary


def _validate_invocation(
    args: argparse.Namespace,
) -> tuple[Path, tuple[str, ...], date, Path | None]:
    data_root = Path(args.data_root)
    if data_root.is_symlink() or not data_root.is_dir():
        raise RecoveryError("data root unavailable")
    root = data_root.resolve()
    if not isinstance(args.as_of, str) or _ISO_DATE.fullmatch(args.as_of) is None:
        raise RecoveryError("as-of date invalid")
    try:
        as_of = date.fromisoformat(args.as_of)
    except ValueError:
        raise RecoveryError("as-of date invalid") from None
    if as_of < CDX_MIN_DATE:
        raise RecoveryError("as-of date invalid")
    selected = tuple(index for index in INDEXES if index in set(args.index))
    if not selected:
        raise RecoveryError("index selection invalid")
    output_path: Path | None = None
    if args.output_json is not None:
        candidate = Path(args.output_json)
        if candidate.is_symlink():
            raise RecoveryError("output path invalid")
        resolved = candidate.resolve(strict=False)
        if resolved == root or resolved.is_relative_to(root):
            raise RecoveryError("output path not permitted")
        if candidate.exists() and not candidate.is_file():
            raise RecoveryError("output path invalid")
        output_path = candidate
    return root, selected, as_of, output_path


def _write_summary(path: Path, summary: dict[str, Any]) -> None:
    payload = (
        json.dumps(summary, sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    ).encode("utf-8")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    except OSError:
        raise RecoveryError("output path unwritable") from None


def _run_recover(args: argparse.Namespace, transport: Any) -> int:
    root, selected, as_of, output_path = _validate_invocation(args)
    summary = _run_recovery(
        root=root,
        selected=selected,
        as_of=as_of,
        transport=transport,
    )
    if output_path is not None:
        _write_summary(output_path, summary)
    sys.stdout.write(
        json.dumps(summary, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    )
    return 0


def main(argv: list[str] | None = None, *, transport: Any = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    try:
        if not raw or raw[0] != "recover":
            raise RecoveryError("invalid command line arguments")
        parser = _ArgumentParser(prog="historical-membership-recovery recover")
        parser.add_argument("--data-root", required=True)
        parser.add_argument("--index", action="append", choices=INDEXES, required=True)
        parser.add_argument("--as-of", required=True)
        parser.add_argument("--output-json")
        args = parser.parse_args(raw[1:])
        return _run_recover(args, transport)
    except RecoveryError as error:
        sys.stderr.write(f"error: {error}\n")
        return 2
    except Exception:  # noqa: BLE001 - CLI fails closed with sanitized text
        sys.stderr.write("error: recovery validation failed\n")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
