"""Loader: retained raw XBRL -> PIT parquet store (Plan 98).

Reads a Plan 97 fetch layout (`<symbol>/lists/*.json` + `<symbol>/xbrl/<seq>.xml`)
and writes immutable parquet partitions mirroring the engine's proven
``adjusted_daily`` shelf pattern (metadata, atomic replace, 0o700 dirs).
Existing rows are never overwritten with different values: identical rows
dedupe (idempotent rerun), conflicting rows raise ``STORE_CONFLICT``.
"""

from __future__ import annotations

import io
import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pyarrow as pa  # pyright: ignore[reportMissingImports]
import pyarrow.parquet as pq  # pyright: ignore[reportMissingImports]

from .fetch import FundamentalsFetchError
from .parse import ParsedValue, parse_xbrl

_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]*$")
_BROADCAST_FORMAT = "%d-%b-%Y %H:%M:%S"
_SCHEMA_VERSION = "fundamentals-parquet-v1"

_PA: Any = pa
_PARQUET: Any = pq
RowIdentity = tuple[str, str, str, str, str, str, str]

_SCHEMA: Any = _PA.schema(
    (
        _PA.field("symbol", _PA.string(), nullable=False),
        _PA.field("isin", _PA.string(), nullable=False),
        _PA.field("basis", _PA.string(), nullable=False),
        _PA.field("seq_number", _PA.int64(), nullable=False),
        _PA.field("broadcast_at", _PA.string(), nullable=False),
        _PA.field("period_start", _PA.date32(), nullable=True),
        _PA.field("period_end", _PA.date32(), nullable=True),
        _PA.field("instant", _PA.date32(), nullable=True),
        _PA.field("period_kind", _PA.string(), nullable=False),
        _PA.field("relating_to", _PA.string(), nullable=False),
        _PA.field("audited", _PA.string(), nullable=True),
        _PA.field("concept", _PA.string(), nullable=False),
        _PA.field("context_id", _PA.string(), nullable=False),
        _PA.field("unit", _PA.string(), nullable=False),
        _PA.field("value", _PA.decimal128(38, 2), nullable=False),
    )
)


@dataclass(frozen=True)
class LoadReport:
    symbol: str
    filings_processed: int
    filings_failed: tuple[tuple[str, str], ...]
    rows_by_basis: dict[str, int]


def _basis_name(raw: object) -> str | None:
    if raw == "Consolidated":
        return "consolidated"
    if raw == "Non-Consolidated":
        return "standalone"
    return None


def _broadcast_key(record: dict[str, object]) -> tuple[datetime, str]:
    text = record.get("broadCastDate")
    seq = str(record.get("seqNumber") or "")
    parsed_dt = datetime.min
    if isinstance(text, str):
        try:
            parsed_dt = datetime.strptime(text.strip(), _BROADCAST_FORMAT)
        except ValueError:
            parsed_dt = datetime.min
    return parsed_dt, seq


def _row_identity(row: dict[str, object]) -> RowIdentity:
    return (
        str(row.get("seq_number")),
        str(row.get("concept")),
        str(row.get("context_id")),
        str(row.get("period_start")),
        str(row.get("period_end")),
        str(row.get("instant")),
        str(row.get("unit")),
    )


def _read_existing(path: Path) -> dict[RowIdentity, dict[str, object]]:
    if not path.is_file():
        return {}
    table = _PARQUET.read_table(path)
    rows = cast(list[dict[str, object]], table.to_pylist())
    return {_row_identity(row): row for row in rows}


def _write_partition(
    path: Path, rows: list[dict[str, object]], symbol: str, basis: str
) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    metadata = {
        b"schema_version": _SCHEMA_VERSION.encode("ascii"),
        b"provider": b"nse-xbrl",
        b"symbol": symbol.encode("ascii"),
        b"basis": basis.encode("ascii"),
        b"row_count": str(len(rows)).encode("ascii"),
    }
    table = _PA.Table.from_pylist(rows, schema=_SCHEMA).replace_schema_metadata(
        metadata
    )
    sink = io.BytesIO()
    _PARQUET.write_table(table, sink, compression="zstd")
    payload = sink.getvalue()
    descriptor, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=".fund-", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(temporary)
        raise


def _read_fetch_records(
    lists_dir: Path, normalized: str
) -> dict[str, dict[str, object]]:
    records_by_seq: dict[str, dict[str, object]] = {}
    for list_path in sorted(lists_dir.glob("*.json")):
        try:
            parsed: object = json.loads(list_path.read_text())
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise FundamentalsFetchError("LOAD_INVALID_JSON") from exc
        if not isinstance(parsed, list):
            raise FundamentalsFetchError("LOAD_INVALID_JSON")
        for item in cast(list[object], parsed):
            if not isinstance(item, dict):
                continue
            record = cast(dict[str, object], item)
            if str(record.get("symbol") or "") != normalized:
                continue
            seq = str(record.get("seqNumber") or "")
            if not seq:
                continue
            existing = records_by_seq.get(seq)
            if existing is not None and existing != record:
                raise FundamentalsFetchError("LOAD_CONFLICT")
            records_by_seq[seq] = record
    return records_by_seq


def _merge_value(
    merged: dict[RowIdentity, dict[str, object]],
    row: dict[str, object],
    value: ParsedValue,
    prior_quarter: dict[tuple[str, str], Decimal],
    basis: str,
) -> None:
    identity = _row_identity(row)
    existing_row = merged.get(identity)
    if existing_row is not None and existing_row.get("value") != value.value:
        raise FundamentalsFetchError("STORE_CONFLICT")
    merged[identity] = row
    if value.period_kind == "quarter":
        prior_quarter[(basis, value.concept)] = value.value


def _process_record(
    record: dict[str, object],
    *,
    sym_fetch: Path,
    normalized: str,
    merged: dict[str, dict[RowIdentity, dict[str, object]]],
    prior_quarter: dict[tuple[str, str], Decimal],
) -> tuple[str, str] | None:
    """Process one filing; return (seq, error_code) on failure, else None."""
    seq = str(record.get("seqNumber") or "")
    basis = _basis_name(record.get("consolidated"))
    if basis is None:
        return (seq, "BASIS_UNKNOWN")
    xbrl_path = sym_fetch / "xbrl" / f"{seq}.xml"
    if not xbrl_path.is_file():
        return (seq, "FILE_MISSING")
    prior = {
        concept: value for (b, concept), value in prior_quarter.items() if b == basis
    }
    relating = str(record.get("relatingTo") or "")
    try:
        values = parse_xbrl(
            xbrl_path.read_bytes(),
            relating_to=relating,
            prior_quarter=prior or None,
        )
    except ET.ParseError:
        return (seq, "PARSE_INVALID")
    for value in values:
        row: dict[str, object] = {
            "symbol": normalized,
            "isin": str(record.get("isin") or ""),
            "basis": basis,
            "seq_number": int(seq) if seq.isdigit() else 0,
            "broadcast_at": str(record.get("broadCastDate") or ""),
            "period_start": value.period_start,
            "period_end": value.period_end,
            "instant": value.instant,
            "period_kind": value.period_kind,
            "relating_to": relating,
            "audited": str(record.get("audited") or ""),
            "concept": value.concept,
            "context_id": value.context_id,
            "unit": value.unit,
            "value": value.value,
        }
        _merge_value(merged[basis], row, value, prior_quarter, basis)
    return None


def _write_bases(
    base_dir: Path,
    merged: dict[str, dict[RowIdentity, dict[str, object]]],
    touched: set[str],
    normalized: str,
) -> dict[str, int]:
    rows_by_basis: dict[str, int] = {}
    for basis in ("consolidated", "standalone"):
        rows = sorted(
            merged[basis].values(),
            key=lambda r: (
                str(r.get("period_end") or r.get("instant") or ""),
                str(r.get("broadcast_at") or ""),
                int(str(r.get("seq_number") or 0))
                if str(r.get("seq_number") or "").isdigit()
                else 0,
                str(r.get("concept") or ""),
                str(r.get("context_id") or ""),
            ),
        )
        if basis in touched or rows:
            _write_partition(
                base_dir / f"basis={basis}" / "data.parquet", rows, normalized, basis
            )
            rows_by_basis[basis] = len(rows)
    return rows_by_basis


def load_symbol(fetch_dir: Path, store_root: Path, symbol: str) -> LoadReport:
    """Load one symbol's retained fetch layout into the parsed store."""
    normalized = symbol.strip().upper()
    if not _SYMBOL_RE.match(normalized):
        raise FundamentalsFetchError("INVALID_SYMBOL")
    sym_fetch = fetch_dir / normalized
    lists_dir = sym_fetch / "lists"
    if not sym_fetch.is_dir() or not lists_dir.is_dir():
        raise FundamentalsFetchError("FETCH_NOT_FOUND")
    records_by_seq = _read_fetch_records(lists_dir, normalized)
    if not records_by_seq:
        raise FundamentalsFetchError("NO_RECORDS_FOUND")

    store_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    base_dir = (
        store_root / "fundamentals" / "provider=nse-xbrl" / f"symbol={normalized}"
    )
    merged: dict[str, dict[RowIdentity, dict[str, object]]] = {
        basis: _read_existing(base_dir / f"basis={basis}" / "data.parquet")
        for basis in ("consolidated", "standalone")
    }
    prior_quarter: dict[tuple[str, str], Decimal] = {}
    processed = 0
    failed: list[tuple[str, str]] = []
    touched: set[str] = set()
    for record in sorted(records_by_seq.values(), key=_broadcast_key):
        failure = _process_record(
            record,
            sym_fetch=sym_fetch,
            normalized=normalized,
            merged=merged,
            prior_quarter=prior_quarter,
        )
        if failure is not None:
            failed.append(failure)
        else:
            processed += 1
            basis = _basis_name(record.get("consolidated"))
            if basis is not None:
                touched.add(basis)
    rows_by_basis = _write_bases(base_dir, merged, touched, normalized)
    return LoadReport(
        symbol=normalized,
        filings_processed=processed,
        filings_failed=tuple(failed),
        rows_by_basis=rows_by_basis,
    )
