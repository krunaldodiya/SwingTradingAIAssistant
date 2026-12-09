#!/usr/bin/env python3
"""Bounded, resumable multi-year daily OHLCV backfill for BharatStock/Upstox.

The runner is calendar-independent: it does not require retained exchange
calendars for historical dates, and it writes only through the provider-neutral
daily boundary plus the atomic Parquet store.
"""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import os
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Final, cast

from swing_trading_ai_assistant.market_data.catalog import (
    read_daily_ingestion_ledger,
)
from swing_trading_ai_assistant.market_data.credentials import (
    EnvironmentAccessTokenProvider,
)
from swing_trading_ai_assistant.market_data.daily_candle_provider import (
    CanonicalEquityInstrument,
    DailyCandleProvider,
    DailyProviderBar,
    DailyProviderError,
    DailyProviderRateLimited,
    create_daily_candle_provider,
)
from swing_trading_ai_assistant.market_data.daily_candle_store import (
    write_daily_candle_dataset,
)
from swing_trading_ai_assistant.market_data.historical import (
    UpstoxV3HistoricalClient,
)
from swing_trading_ai_assistant.market_data.http import (
    DEFAULT_MAX_HISTORICAL_RESPONSE_BYTES,
    UrllibHttpTransport,
)
from swing_trading_ai_assistant.market_data.nse_bhavcopy import (
    ADJUSTMENT_BASIS as NSE_ADJUSTMENT_BASIS,
)
from swing_trading_ai_assistant.market_data.upstox_daily import (
    ADJUSTMENT_BASIS,
    UpstoxDailyProvider,
)

CHECKPOINT_SCHEMA: Final = "daily-ohlcv-backfill-checkpoint@v1"
DEFAULT_CHUNK_DAYS: Final = 366
_NSE_REQUEST_DELAY_SECONDS: Final = 0.1
_PROVIDER_BASES: Final = {
    "bharatstock": "PROVIDER_REPORTED",
    "nse-bhavcopy": NSE_ADJUSTMENT_BASIS,
    "upstox": ADJUSTMENT_BASIS,
}


@dataclass(frozen=True, slots=True)
class BackfillItem:
    instrument: CanonicalEquityInstrument
    start: date
    end: date

    @property
    def key(self) -> str:
        return f"{self.instrument.isin}:{self.start.isoformat()}:{self.end.isoformat()}"


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _universe_path(value: Path) -> Path:
    if value.is_dir():
        return value / "universe_snapshots" / "nifty-universe-v3.json"
    return value


def load_universe_rows(value: Path) -> tuple[tuple[str, str], ...]:
    """Read symbol/ISIN pairs from a retained official universe snapshot."""
    path = _universe_path(value)
    try:
        payload = json.loads(path.read_text())
    except (OSError, ValueError):
        raise ValueError("universe snapshot is unreadable") from None
    if not isinstance(payload, dict):
        raise ValueError("universe snapshot is invalid")
    encoded = cast(dict[str, object], payload).get("nifty200_source_csv_base64")
    if not isinstance(encoded, str):
        raise ValueError("universe snapshot has no nifty200 CSV")
    try:
        rows = list(
            csv.DictReader(io.StringIO(base64.b64decode(encoded).decode("utf-8")))
        )
    except (ValueError, UnicodeError, csv.Error):
        raise ValueError("universe snapshot CSV is invalid") from None
    pairs: list[tuple[str, str]] = []
    for row in rows:
        symbol = (row.get("Symbol") or "").strip()
        isin = (row.get("ISIN Code") or "").strip()
        if not symbol or not isin:
            raise ValueError("universe snapshot membership is invalid")
        pairs.append((isin, symbol))
    if len(set(pairs)) != len(pairs):
        raise ValueError("universe snapshot membership is ambiguous")
    return tuple(pairs)


def resolve_instruments(
    universe_snapshot: Path,
    *,
    symbols: Sequence[str] | None = None,
    isins: Sequence[str] | None = None,
) -> tuple[CanonicalEquityInstrument, ...]:
    rows = load_universe_rows(universe_snapshot)
    wanted_symbols = None if symbols is None else {item.upper() for item in symbols}
    wanted_isins = None if isins is None else {item.upper() for item in isins}
    instruments = [
        CanonicalEquityInstrument(isin, "NSE", symbol)
        for isin, symbol in rows
        if (wanted_symbols is None or symbol in wanted_symbols)
        and (wanted_isins is None or isin in wanted_isins)
    ]
    if symbols is not None and len(instruments) != len(wanted_symbols or ()):
        raise ValueError("symbol filter did not resolve every requested member")
    if isins is not None and len(instruments) != len(wanted_isins or ()):
        raise ValueError("ISIN filter did not resolve every requested member")
    if not instruments:
        raise ValueError("no instruments selected")
    return tuple(instruments)


def chunk_ranges(
    start: date, end: date, *, chunk_days: int = DEFAULT_CHUNK_DAYS
) -> tuple[tuple[date, date], ...]:
    if type(start) is not date or type(end) is not date or start > end:
        raise ValueError("start must be on or before end")
    if not 1 <= chunk_days <= 3660:
        raise ValueError("chunk_days is outside the supported range")
    chunks: list[tuple[date, date]] = []
    cursor = start
    while cursor <= end:
        chunk_end = min(end, cursor + timedelta(days=chunk_days - 1))
        chunks.append((cursor, chunk_end))
        cursor = chunk_end + timedelta(days=1)
    return tuple(chunks)


def load_checkpoint(
    path: Path, *, provider: str, start: date, end: date
) -> tuple[set[str], dict[str, str]]:
    if not path.exists():
        return set(), {}
    try:
        payload = json.loads(path.read_text())
    except (OSError, ValueError):
        raise ValueError("checkpoint is unreadable") from None
    if not isinstance(payload, dict):
        raise ValueError("checkpoint is invalid")
    value = cast(dict[str, object], payload)
    if (
        value.get("schema") != CHECKPOINT_SCHEMA
        or value.get("provider") != provider
        or value.get("start") != start.isoformat()
        or value.get("end") != end.isoformat()
    ):
        raise ValueError("checkpoint does not match this request")
    completed = value.get("completed")
    failed = value.get("failed")
    if not isinstance(completed, list) or not isinstance(failed, dict):
        raise ValueError("checkpoint is invalid")
    completed_set = {
        item for item in cast(list[object], completed) if isinstance(item, str)
    }
    failed_set = {
        str(key): str(code)
        for key, code in cast(dict[object, object], failed).items()
        if isinstance(key, str) and isinstance(code, str)
    }
    return completed_set, failed_set


def save_checkpoint(
    path: Path,
    *,
    provider: str,
    start: date,
    end: date,
    completed: set[str],
    failed: dict[str, str],
) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    payload = {
        "schema": CHECKPOINT_SCHEMA,
        "provider": provider,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "completed": sorted(completed),
        "failed": dict(sorted(failed.items())),
        "updated_at": datetime.now(UTC).isoformat(),
    }
    descriptor, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=".checkpoint-", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(_canonical(payload))
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(temporary)
        raise


def _covered_keys(storage_root: Path, provider: str) -> set[tuple[str, date, date]]:
    prefix = f"adjusted_daily/provider={provider}/"
    return {
        (entry.isin, entry.from_session, entry.to_session)
        for entry in read_daily_ingestion_ledger(storage_root)
        if entry.provider == provider and entry.parquet_relative_path.startswith(prefix)
    }


def _pending_items(
    instruments: Sequence[CanonicalEquityInstrument],
    start: date,
    end: date,
    *,
    chunk_days: int,
    completed: set[str],
    covered: set[tuple[str, date, date]],
) -> tuple[BackfillItem, ...]:
    pending: list[BackfillItem] = []
    for instrument in instruments:
        for chunk_start, chunk_end in chunk_ranges(start, end, chunk_days=chunk_days):
            item = BackfillItem(instrument, chunk_start, chunk_end)
            if item.key in completed:
                continue
            if any(
                isin == instrument.isin
                and from_session <= chunk_start
                and to_session >= chunk_end
                for isin, from_session, to_session in covered
            ):
                completed.add(item.key)
                continue
            pending.append(item)
    return tuple(pending)


def _retained_sessions(  # noqa: C901 - explicit retained-calendar boundary
    storage_root: Path, start: date, end: date
) -> tuple[date, ...] | None:
    """Read retained NSE session dates only when one calendar covers the range.

    A partial calendar must not hide the uncovered dates. When no single record
    spans the full request, return ``None`` so the provider uses the weekday
    fallback and treats a 404 as a non-trading session.
    """
    base = storage_root / "calendar-schedules" / "sha256"
    if not base.is_dir():
        return None
    found: set[date] = set()
    for path in base.glob("*.json"):
        try:
            raw_value: object = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(raw_value, dict):
            continue
        value = cast(dict[str, object], raw_value)
        covered_from = value.get("covered_from")
        covered_to = value.get("covered_to")
        if not isinstance(covered_from, str) or not isinstance(covered_to, str):
            continue
        try:
            if (
                date.fromisoformat(covered_from) > start
                or date.fromisoformat(covered_to) < end
            ):
                continue
        except ValueError:
            continue
        raw_sessions = value.get("sessions")
        if not isinstance(raw_sessions, list):
            continue
        for item in cast(list[object], raw_sessions):
            if not isinstance(item, dict):
                continue
            record = cast(dict[str, object], item)
            raw = record.get("trade_date")
            if not isinstance(raw, str):
                continue
            try:
                session = date.fromisoformat(raw)
            except ValueError:
                continue
            if start <= session <= end:
                found.add(session)
    return tuple(sorted(found)) if found else None


def _build_provider(
    provider_id: str,
    storage_root: Path,
    *,
    start: date,
    end: date,
) -> DailyCandleProvider:
    if provider_id == "bharatstock":
        return create_daily_candle_provider("bharatstock")
    if provider_id == "nse-bhavcopy":
        return create_daily_candle_provider(
            "nse-bhavcopy",
            storage_root=storage_root,
            sessions=_retained_sessions(storage_root, start, end),
            request_gate=lambda: time.sleep(_NSE_REQUEST_DELAY_SECONDS),
        )
    if provider_id != "upstox":
        raise ValueError("unsupported provider")
    transport = UrllibHttpTransport(
        max_body_bytes=DEFAULT_MAX_HISTORICAL_RESPONSE_BYTES
    )
    return UpstoxDailyProvider(
        historical_client=UpstoxV3HistoricalClient(transport),
        token_provider=EnvironmentAccessTokenProvider(),
        storage_root=storage_root,
    )


def run_backfill(  # noqa: C901 - bounded checkpointed orchestration
    *,
    provider_id: str,
    storage_root: Path,
    instruments: Sequence[CanonicalEquityInstrument],
    start: date,
    end: date,
    checkpoint_path: Path,
    provider: DailyCandleProvider | None = None,
    dry_run: bool = False,
    limit: int | None = None,
    delay: float = 0.0,
    chunk_days: int = DEFAULT_CHUNK_DAYS,
    sleeper: Callable[[float], None] | None = None,
) -> dict[str, object]:
    """Run or plan one bounded, checkpointed multi-year daily backfill."""
    if provider_id not in _PROVIDER_BASES:
        raise ValueError("unsupported provider")
    if not storage_root.is_absolute():
        raise ValueError("storage root must be absolute")
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError("limit must be a positive integer")
    if delay < 0:
        raise ValueError("delay must be non-negative")
    completed, failed = load_checkpoint(
        checkpoint_path, provider=provider_id, start=start, end=end
    )
    pending = _pending_items(
        instruments,
        start,
        end,
        chunk_days=chunk_days,
        completed=completed,
        covered=_covered_keys(storage_root, provider_id),
    )
    selected = pending if limit is None else pending[:limit]
    summary: dict[str, object] = {
        "schema": CHECKPOINT_SCHEMA,
        "provider": provider_id,
        "storage_root_sha256": hashlib.sha256(str(storage_root).encode()).hexdigest(),
        "instruments": len(instruments),
        "chunks_total": len(pending) + len(completed),
        "chunks_pending": len(pending),
        "chunks_selected": len(selected),
        "dry_run": dry_run,
    }
    if dry_run:
        summary["status"] = "DRY_RUN"
        return summary
    active_provider = provider or _build_provider(
        provider_id, storage_root, start=start, end=end
    )
    sleep = sleeper or time.sleep
    inserted = 0
    for item in selected:
        try:
            bars = active_provider.fetch_daily_bars(
                item.instrument, item.start, item.end
            )
        except DailyProviderRateLimited:
            save_checkpoint(
                checkpoint_path,
                provider=provider_id,
                start=start,
                end=end,
                completed=completed,
                failed=failed,
            )
            summary.update({"status": "RATE_LIMITED", "chunks_completed": inserted})
            return summary
        except DailyProviderError as error:
            if error.code == "PROVIDER_EMPTY_HISTORY":
                completed.add(item.key)
                failed.pop(item.key, None)
                continue
            failed[item.key] = error.code
            save_checkpoint(
                checkpoint_path,
                provider=provider_id,
                start=start,
                end=end,
                completed=completed,
                failed=failed,
            )
            continue
        _write_bars(
            storage_root,
            provider_id,
            bars,
            adjustment_basis=_PROVIDER_BASES[provider_id],
        )
        completed.add(item.key)
        failed.pop(item.key, None)
        inserted += 1
        save_checkpoint(
            checkpoint_path,
            provider=provider_id,
            start=start,
            end=end,
            completed=completed,
            failed=failed,
        )
        if delay > 0 and inserted < len(selected):
            sleep(delay)
    save_checkpoint(
        checkpoint_path,
        provider=provider_id,
        start=start,
        end=end,
        completed=completed,
        failed=failed,
    )
    summary.update(
        {
            "status": "COMPLETE" if not failed else "COMPLETE_WITH_FAILURES",
            "chunks_completed": inserted,
            "chunks_failed": len(failed),
        }
    )
    return summary


def _write_bars(
    storage_root: Path,
    provider_id: str,
    bars: Sequence[DailyProviderBar],
    *,
    adjustment_basis: str,
) -> None:
    if not bars:
        raise DailyProviderError("PROVIDER_EMPTY_HISTORY")
    write_daily_candle_dataset(
        storage_root,
        provider_id,
        tuple(bars),
        retrieved_at=datetime.now(UTC),
        adjustment_basis=adjustment_basis,
        corporate_action_sha256=bars[0].corporate_action_sha256,
    )


def probe(
    *,
    provider_id: str,
    storage_root: Path,
    instrument: CanonicalEquityInstrument,
    start: date,
    end: date,
    provider: DailyCandleProvider | None = None,
) -> dict[str, object]:
    """Fetch one symbol's exact earliest/latest available session without writing."""
    active_provider = provider or _build_provider(
        provider_id, storage_root, start=start, end=end
    )
    bars = active_provider.fetch_daily_bars(instrument, start, end)
    if not bars:
        raise DailyProviderError("PROVIDER_EMPTY_HISTORY")
    return {
        "provider": provider_id,
        "symbol": instrument.symbol,
        "isin": instrument.isin,
        "requested_start": start.isoformat(),
        "requested_end": end.isoformat(),
        "earliest_session": bars[0].session.isoformat(),
        "latest_session": bars[-1].session.isoformat(),
        "bar_count": len(bars),
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="backfill-daily-ohlcv")
    parser.add_argument("--provider", choices=tuple(_PROVIDER_BASES), required=True)
    parser.add_argument("--storage-root", type=Path, required=True)
    parser.add_argument("--universe-snapshot", type=Path, required=True)
    parser.add_argument("--symbols")
    parser.add_argument("--isin-list", type=Path)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--delay", type=float, default=2.0)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--chunk-days", type=int, default=DEFAULT_CHUNK_DAYS)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true")
    group.add_argument("--probe", action="store_true")
    return parser


def _read_isin_list(path: Path) -> tuple[str, ...]:
    try:
        values = tuple(
            line.strip().upper()
            for line in path.read_text().splitlines()
            if line.strip()
        )
    except OSError:
        raise ValueError("ISIN list is unreadable") from None
    if not values:
        raise ValueError("ISIN list is empty")
    return values


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if not args.storage_root.is_absolute():
        sys.stderr.write("absolute storage root required\n")
        return 2
    try:
        symbols = (
            None
            if args.symbols is None
            else tuple(item.strip() for item in args.symbols.split(",") if item.strip())
        )
        isins = None if args.isin_list is None else _read_isin_list(args.isin_list)
        if args.symbols is not None and not symbols:
            raise ValueError("symbol filter is empty")
        instruments = resolve_instruments(
            args.universe_snapshot, symbols=symbols, isins=isins
        )
        checkpoint = args.checkpoint or (
            args.storage_root
            / "backfill"
            / f"daily-{args.provider}-{args.start.isoformat()}-{args.end.isoformat()}.json"
        )
        if args.probe:
            summary = probe(
                provider_id=args.provider,
                storage_root=args.storage_root,
                instrument=instruments[0],
                start=args.start,
                end=args.end,
            )
        else:
            summary = run_backfill(
                provider_id=args.provider,
                storage_root=args.storage_root,
                instruments=instruments,
                start=args.start,
                end=args.end,
                checkpoint_path=checkpoint,
                dry_run=args.dry_run,
                limit=args.limit,
                delay=args.delay,
                chunk_days=args.chunk_days,
            )
    except (OSError, ValueError) as error:
        sys.stderr.write(f"backfill_invalid: {error}\n")
        return 2
    except DailyProviderRateLimited:
        print(json.dumps({"status": "RATE_LIMITED"}, sort_keys=True))
        return 3
    except DailyProviderError as error:
        print(json.dumps({"status": error.code}, sort_keys=True))
        return 3
    print(json.dumps(summary, sort_keys=True))
    return 1 if summary.get("chunks_failed") else 0


if __name__ == "__main__":
    raise SystemExit(main())
