"""Atomic Parquet persistence and read-only ledger for daily provider datasets."""

from __future__ import annotations

import hashlib
import io
import json
import os
import stat
import tempfile
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Final, cast

import pyarrow as pa  # pyright: ignore[reportMissingImports]
import pyarrow.parquet as _pyarrow_parquet  # pyright: ignore[reportMissingImports]

from .daily_candle_provider import DailyProviderBar

_SCHEMA_VERSION: Final = "1"
_MAX_METADATA_BYTES: Final = 1_000_000
_PARQUET: Any = _pyarrow_parquet
_PA: Any = pa


@dataclass(frozen=True, slots=True)
class DailyDatasetReceipt:
    """Verified identity of one retained daily Parquet dataset."""

    provider: str
    relative_path: str
    request_identity_sha256: str
    row_count: int
    from_session: date
    to_session: date
    adjustment_basis: str
    corporate_action_sha256: str | None


@dataclass(frozen=True, slots=True)
class DailyIngestionLedgerEntry:
    """One provider dataset summarised for ingestion review."""

    provider: str
    isin: str
    symbol: str
    from_session: date
    to_session: date
    row_count: int
    adjustment_basis: str
    corporate_action_sha256: str | None
    parquet_relative_path: str


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _table(bars: tuple[DailyProviderBar, ...]) -> Any:
    return _PA.table(
        {
            "isin": [bar.isin for bar in bars],
            "exchange": [bar.exchange for bar in bars],
            "symbol": [bar.symbol for bar in bars],
            "session": [bar.session for bar in bars],
            "open": [float(bar.open) for bar in bars],
            "high": [float(bar.high) for bar in bars],
            "low": [float(bar.low) for bar in bars],
            "close": [float(bar.close) for bar in bars],
            "volume": [bar.volume for bar in bars],
            "source_open": [str(bar.source_open) for bar in bars],
            "source_high": [str(bar.source_high) for bar in bars],
            "source_low": [str(bar.source_low) for bar in bars],
            "source_close": [str(bar.source_close) for bar in bars],
            "source_adjusted_close": [
                None if bar.adjusted_close is None else str(bar.adjusted_close)
                for bar in bars
            ],
            "source_adjustment_factor": [
                None if bar.adjustment_factor is None else str(bar.adjustment_factor)
                for bar in bars
            ],
            "source_isin": [bar.source_isin for bar in bars],
            "source_symbol": [bar.source_symbol for bar in bars],
            "source_series": [bar.source_series for bar in bars],
            "as_of": [bar.as_of for bar in bars],
        },
        schema=_schema(),
    )


def _schema() -> Any:
    return _PA.schema(
        (
            _PA.field("isin", _PA.string(), nullable=False),
            _PA.field("exchange", _PA.string(), nullable=False),
            _PA.field("symbol", _PA.string(), nullable=False),
            _PA.field("session", _PA.date32(), nullable=False),
            _PA.field("open", _PA.float64(), nullable=False),
            _PA.field("high", _PA.float64(), nullable=False),
            _PA.field("low", _PA.float64(), nullable=False),
            _PA.field("close", _PA.float64(), nullable=False),
            _PA.field("volume", _PA.int64(), nullable=False),
            _PA.field("source_open", _PA.string(), nullable=False),
            _PA.field("source_high", _PA.string(), nullable=False),
            _PA.field("source_low", _PA.string(), nullable=False),
            _PA.field("source_close", _PA.string(), nullable=False),
            _PA.field("source_adjusted_close", _PA.string(), nullable=True),
            _PA.field("source_adjustment_factor", _PA.string(), nullable=True),
            _PA.field("source_isin", _PA.string(), nullable=True),
            _PA.field("source_symbol", _PA.string(), nullable=True),
            _PA.field("source_series", _PA.string(), nullable=True),
            _PA.field("as_of", _PA.date32(), nullable=True),
        )
    )


def write_daily_candle_dataset(
    storage_root: Path,
    provider_id: str,
    bars: tuple[DailyProviderBar, ...],
    *,
    retrieved_at: datetime,
    adjustment_basis: str,
    corporate_action_sha256: str | None = None,
) -> DailyDatasetReceipt:
    """Persist one immutable instrument/range dataset under the provider root."""
    if not storage_root.is_absolute() or not storage_root.is_dir():
        raise ValueError("storage root must be an absolute existing directory")
    if not bars:
        raise ValueError("daily bars are required")
    identity = bars[0].identity
    if any(bar.identity != identity for bar in bars):
        raise ValueError("one dataset must bind one canonical instrument")
    sessions = tuple(bar.session for bar in bars)
    if len(set(sessions)) != len(sessions):
        raise ValueError("duplicate daily session")
    ordered = tuple(sorted(bars, key=lambda bar: bar.session))
    start, end = ordered[0].session, ordered[-1].session
    as_of = ordered[0].as_of
    if any(bar.as_of != as_of for bar in ordered):
        raise ValueError("one dataset must bind one as_of date")
    identity_payload: dict[str, object] = {
        "provider": provider_id,
        "isin": identity.isin,
        "exchange": identity.exchange,
        "symbol": identity.symbol,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "adjustment_basis": adjustment_basis,
        "corporate_action_sha256": corporate_action_sha256,
    }
    if as_of is not None:
        identity_payload["as_of"] = as_of.isoformat()
    request_identity = _digest(identity_payload)
    relative = (
        f"adjusted_daily/provider={provider_id}/req={request_identity}/data.parquet"
    )
    destination = storage_root / relative
    parent = destination.parent
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    metadata = {
        b"schema_version": _SCHEMA_VERSION.encode("ascii"),
        b"provider": provider_id.encode("ascii"),
        b"request_identity_sha256": request_identity.encode("ascii"),
        b"adjustment_basis": adjustment_basis.encode("ascii"),
        b"corporate_action_sha256": (
            b"" if corporate_action_sha256 is None else corporate_action_sha256.encode()
        ),
        b"retrieved_at": retrieved_at.astimezone(UTC).isoformat().encode("ascii"),
        b"from_session": start.isoformat().encode("ascii"),
        b"to_session": end.isoformat().encode("ascii"),
        b"row_count": str(len(ordered)).encode("ascii"),
        b"isin": identity.isin.encode("ascii"),
        b"symbol": identity.symbol.encode("ascii"),
    }
    table = _table(ordered).replace_schema_metadata(metadata)
    sink = io.BytesIO()
    _PARQUET.write_table(table, sink, compression="zstd")
    payload = sink.getvalue()
    if destination.is_file():
        if destination.read_bytes() != payload:
            raise ValueError("retained daily dataset already differs")
    else:
        descriptor, temporary = tempfile.mkstemp(
            dir=parent, prefix=".daily-", suffix=".tmp"
        )
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, destination)
        except BaseException:
            with suppress(OSError):
                os.unlink(temporary)
            raise
    return DailyDatasetReceipt(
        provider=provider_id,
        relative_path=relative,
        request_identity_sha256=request_identity,
        row_count=len(ordered),
        from_session=start,
        to_session=end,
        adjustment_basis=adjustment_basis,
        corporate_action_sha256=corporate_action_sha256,
    )


def _metadata_text(metadata: dict[bytes, bytes], key: str) -> str | None:
    raw = metadata.get(key.encode("ascii"))
    return None if raw is None else raw.decode("ascii")


def read_daily_ingestion_ledger(
    storage_root: Path,
) -> tuple[DailyIngestionLedgerEntry, ...]:
    """Read retained provider datasets as a migration-free ingestion ledger."""
    if not storage_root.is_absolute():
        raise ValueError("storage root must be absolute")
    base = storage_root / "adjusted_daily"
    if not base.is_dir():
        return ()
    entries: list[DailyIngestionLedgerEntry] = []
    for parquet_path in sorted(base.glob("provider=*/req=*/data.parquet")):
        if parquet_path.is_symlink() or not parquet_path.is_file():
            continue
        if parquet_path.stat().st_size > 512 * 1024 * 1024:
            raise ValueError("daily dataset exceeds the read bound")
        try:
            with parquet_path.open("rb") as stream:
                table: Any = _PARQUET.read_table(stream)
        except (OSError, ValueError):
            continue
        metadata = cast(dict[bytes, bytes], table.schema.metadata or {})
        provider = _metadata_text(metadata, "provider")
        basis = _metadata_text(metadata, "adjustment_basis")
        isin = _metadata_text(metadata, "isin")
        symbol = _metadata_text(metadata, "symbol")
        from_session = _metadata_text(metadata, "from_session")
        to_session = _metadata_text(metadata, "to_session")
        row_count = _metadata_text(metadata, "row_count")
        if not all((provider, basis, isin, symbol, from_session, to_session)):
            continue
        try:
            rows = table.num_rows if row_count is None else int(row_count)
            entries.append(
                DailyIngestionLedgerEntry(
                    provider=cast(str, provider),
                    isin=cast(str, isin),
                    symbol=cast(str, symbol),
                    from_session=date.fromisoformat(cast(str, from_session)),
                    to_session=date.fromisoformat(cast(str, to_session)),
                    row_count=rows,
                    adjustment_basis=cast(str, basis),
                    corporate_action_sha256=(
                        _metadata_text(metadata, "corporate_action_sha256") or None
                    ),
                    parquet_relative_path=str(parquet_path.relative_to(storage_root)),
                )
            )
        except (TypeError, ValueError):
            continue
    return tuple(entries)


def file_mode_is_private(path: Path) -> bool:
    """Small test/verification helper for retained dataset file permissions."""
    try:
        mode = path.stat().st_mode
    except OSError:
        return False
    return stat.S_ISREG(mode) and (mode & 0o077) == 0
