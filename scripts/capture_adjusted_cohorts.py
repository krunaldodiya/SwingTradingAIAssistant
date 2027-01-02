#!/usr/bin/env python3
"""Per-cohort adjusted-daily coverage planning for the capture preflight.

The adjusted store is keyed by exact request identity, so one global "newest
retained session" cannot tell whether every member is current. This module
reads the retained store per instrument, splits the governed Nifty 200
membership into fixed 100-member cohorts, and reports for each cohort whether
it is fully current, which members are missing, and the bounded newer range
that starts after its oldest missing instrument.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Final, cast

import pyarrow.parquet as pq  # pyright: ignore[reportMissingImports]

from swing_trading_ai_assistant.historical_evaluation.fresh_universe import (
    is_supported_eq,
    read_nifty500,
)
from swing_trading_ai_assistant.market_data.historical_nifty_universe import (
    read_historic_nifty_universe,
)
from swing_trading_ai_assistant.market_data.nse_bhavcopy import NseBhavcopyProvider
from swing_trading_ai_assistant.market_data.stock_eligibility_v3 import (
    nse_expected_sessions,
    nse_raw_session_published,
)

COHORT_SIZE: Final = 100
UNIVERSE_MEMBERS: Final = 200
_ADMITTED_PROVIDERS: Final = frozenset({"bharatstock", "nse-bhavcopy"})


def _adjusted_relative(provider: str) -> Path:
    if provider not in _ADMITTED_PROVIDERS:
        raise ValueError("unsupported provider")
    return Path("adjusted_daily") / f"provider={provider}"


SNAPSHOT_RELATIVE: Final = Path("universe_snapshots") / "nifty-universe-v3.json"


def _instrument_key(isin: str, exchange: str, symbol: str) -> str:
    return f"{isin}:{exchange}:{symbol}"


def _universe_members(
    storage_root: Path, universe_name: str = "nifty200"
) -> tuple[str, ...]:
    """Membership admitted only by the governed official-snapshot reader."""
    if universe_name == "nifty500":
        rows, _, _ = read_nifty500(storage_root)
        return tuple(
            _instrument_key(row[0], "NSE", symbol)
            for symbol, row in rows.items()
            if is_supported_eq(row)
        )
    universe = read_historic_nifty_universe(storage_root)
    try:
        rows = list(
            csv.DictReader(io.StringIO(universe.nifty200_source_csv.decode("utf-8")))
        )
    except (UnicodeDecodeError, csv.Error):
        raise ValueError("governed Nifty 200 CSV is invalid") from None
    members: list[str] = []
    for row in rows:
        isin = (row.get("ISIN Code") or "").strip()
        symbol = (row.get("Symbol") or "").strip()
        if not isin or not symbol:
            raise ValueError("governed Nifty 200 membership is invalid")
        members.append(_instrument_key(isin, "NSE", symbol))
    if (
        len(members) != UNIVERSE_MEMBERS
        or len(set(members)) != UNIVERSE_MEMBERS
        or tuple(universe.nifty200) != tuple(member.split(":")[2] for member in members)
    ):
        raise ValueError("governed Nifty 200 membership is invalid")
    return tuple(members)


def _runtime_identity() -> dict[str, object]:
    path = Path(__file__).resolve()
    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        digest = None
    return {
        "path": str(path),
        "sha256": digest,
        "python": sys.version.split()[0],
    }


def _snapshot_identity(
    storage_root: Path, universe_name: str = "nifty200"
) -> dict[str, object]:
    if universe_name == "nifty500":
        rows, evidence, path = read_nifty500(storage_root)
        return {
            "path": str(path),
            "schema": evidence["schema"],
            "members": len(rows),
            "nifty500_source_sha256": evidence["nifty500_source_sha256"],
            "sha256": evidence["same_session_record_sha256"],
            "retrieved_at": evidence["retrieved_at"],
        }
    universe = read_historic_nifty_universe(storage_root)
    path = storage_root / SNAPSHOT_RELATIVE
    try:
        raw = path.read_bytes()
        payload: object = json.loads(raw)
    except (OSError, ValueError):
        raise ValueError("retained universe snapshot is unreadable") from None
    if type(payload) is not dict:
        raise ValueError("retained universe snapshot schema is invalid")
    metadata = cast(dict[str, object], payload)
    if not isinstance(metadata.get("schema"), str):
        raise ValueError("retained universe snapshot schema is invalid")
    return {
        "path": str(path),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "schema": metadata["schema"],
        "members": len(universe.nifty200),
        "nifty200_source_sha256": universe.nifty200_source_sha256,
        "window_start": universe.window_start.isoformat(),
        "window_end": universe.window_end.isoformat(),
        "retrieved_at": universe.retrieved_at.isoformat(),
    }


def _session_date(value: object) -> date | None:
    if type(value) is date:
        return value
    if type(value) is datetime:
        return value.date()
    if type(value) is str:
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def _retained_session_sets(
    storage_root: Path, provider: str = "bharatstock"
) -> dict[str, set[date]]:
    """Retained adjusted sessions per composite instrument key.

    The production dataset stores ``isin``, ``exchange``, and ``symbol`` as
    separate columns; the universe key is their composite. Reading only
    ``symbol`` would never match a cohort member.
    """
    retained: dict[str, set[date]] = {}
    for path in sorted(
        (storage_root / _adjusted_relative(provider)).rglob("*.parquet"),
    ):
        try:
            reader: Any = pq
            table: Any = reader.read_table(
                path, columns=["isin", "exchange", "symbol", "session"]
            )
            isins: list[object] = table.column("isin").to_pylist()
            exchanges: list[object] = table.column("exchange").to_pylist()
            symbols: list[object] = table.column("symbol").to_pylist()
            sessions: list[object] = table.column("session").to_pylist()
        except Exception:  # noqa: BLE001, S112 - unreadable dataset is not coverage
            continue
        for isin, exchange, symbol, raw_session in zip(
            isins, exchanges, symbols, sessions, strict=True
        ):
            session = _session_date(raw_session)
            if (
                type(isin) is not str
                or not isin
                or type(exchange) is not str
                or not exchange
                or type(symbol) is not str
                or not symbol
                or session is None
            ):
                continue
            retained.setdefault(_instrument_key(isin, exchange, symbol), set()).add(
                session
            )
    return retained


def retained_sessions(
    storage_root: Path, provider: str = "bharatstock"
) -> dict[str, date]:
    """Newest retained adjusted session per composite instrument key."""
    return {
        key: max(sessions)
        for key, sessions in _retained_session_sets(storage_root, provider).items()
    }


def _cohorts(members: tuple[str, ...]) -> list[tuple[str, ...]]:
    return [
        members[offset : offset + COHORT_SIZE]
        for offset in range(0, len(members), COHORT_SIZE)
    ]


def _missing(
    cohort: tuple[str, ...], retained: dict[str, date], stamp: date
) -> list[str]:
    return [key for key in cohort if key not in retained or retained[key] < stamp]


def _missing_starts(
    missing: list[str], retained: dict[str, date], stage_start: date
) -> dict[str, date]:
    starts: dict[str, date] = {}
    for key in missing:
        observed = retained.get(key)
        starts[key] = (
            stage_start
            if observed is None
            else max(observed + timedelta(days=1), stage_start)
        )
    return starts


def _raw_coverage(
    storage_root: Path,
    expected: tuple[date, ...],
    stamp: date,
) -> dict[date, tuple[frozenset[tuple[str, str]], frozenset[str]]]:
    provider = NseBhavcopyProvider(storage_root=storage_root, as_of=stamp)
    return {
        day: coverage
        for day in expected
        if (coverage := provider.cached_instrument_coverage(day)) is not None
    }


def _requires_adjusted_print(
    day: date,
    key: str,
    coverage: dict[date, tuple[frozenset[tuple[str, str]], frozenset[str]]] | None,
) -> bool:
    if coverage is None or day not in coverage:
        return True
    isin, _, symbol = key.split(":")
    published, ambiguous = coverage[day]
    return (isin, symbol) in published or isin in ambiguous or symbol in ambiguous


def _nse_missing(
    cohort: tuple[str, ...],
    retained: dict[str, set[date]],
    expected: tuple[date, ...],
    raw_coverage: dict[date, tuple[frozenset[tuple[str, str]], frozenset[str]]]
    | None = None,
) -> tuple[list[str], dict[str, date]]:
    missing: list[str] = []
    starts: dict[str, date] = {}
    for key in cohort:
        sessions = retained.get(key, set())
        absent = [
            session
            for session in expected
            if session not in sessions
            and _requires_adjusted_print(session, key, raw_coverage)
        ]
        if absent:
            missing.append(key)
            starts[key] = absent[0]
    return missing, starts


def plan(
    storage_root: Path,
    stamp: date,
    stage_start: date,
    provider: str = "bharatstock",
    universe_name: str = "nifty200",
) -> dict[str, object]:
    if stage_start > stamp:
        raise ValueError("stage start is after the requested end")
    members = _universe_members(storage_root, universe_name)
    retained_sets = _retained_session_sets(storage_root, provider)
    retained = {key: max(sessions) for key, sessions in retained_sets.items()}
    expected: tuple[date, ...] | None = None
    if provider == "nse-bhavcopy":
        expected = nse_expected_sessions(
            storage_root, stage_start, stamp, require_end=False
        )
    raw_coverage = (
        _raw_coverage(storage_root, expected, stamp)
        if universe_name == "nifty500" and expected is not None
        else None
    )
    cohorts: list[dict[str, object]] = []
    for index, cohort in enumerate(_cohorts(members)):
        if expected is None:
            missing = _missing(cohort, retained, stamp)
            starts = _missing_starts(missing, retained, stage_start)
        else:
            missing, starts = _nse_missing(
                cohort, retained_sets, expected, raw_coverage
            )
        unretained = sum(1 for key in missing if key not in retained)
        if not missing:
            cohorts.append(
                {
                    "index": index,
                    "status": "SKIPPED",
                    "members": len(cohort),
                    "current": len(cohort),
                    "missing": [],
                    "unretained_missing": 0,
                    "start": None,
                    "oldest_missing": None,
                }
            )
            continue
        oldest_missing = min(missing, key=lambda key: (starts[key], key))
        start = starts[oldest_missing]
        if start > stamp:
            raise ValueError("cohort plan range is invalid")
        cohorts.append(
            {
                "index": index,
                "status": "PENDING",
                "members": len(cohort),
                "current": len(cohort) - len(missing),
                "missing": missing,
                "unretained_missing": unretained,
                "start": start.isoformat(),
                "oldest_missing": oldest_missing,
            }
        )
    return {
        "schema": "adjusted-cohort-plan@v1",
        "stamp": stamp.isoformat(),
        "stage_start": stage_start.isoformat(),
        "cohort_size": COHORT_SIZE,
        "members": len(members),
        "status": (
            "SKIPPED"
            if all(cohort["status"] == "SKIPPED" for cohort in cohorts)
            else "PENDING"
        ),
        "universe": _snapshot_identity(storage_root, universe_name),
        "runtime": _runtime_identity(),
        "cohorts": cohorts,
    }


def verify(
    storage_root: Path,
    stamp: date,
    cohort_index: int,
    provider: str = "bharatstock",
    start: date | None = None,
    universe_name: str = "nifty200",
) -> dict[str, object]:
    members = _universe_members(storage_root, universe_name)
    cohorts = _cohorts(members)
    if not 0 <= cohort_index < len(cohorts):
        raise ValueError("cohort index is out of range")
    retained_sets = _retained_session_sets(storage_root, provider)
    if provider == "nse-bhavcopy":
        if start is None or start > stamp:
            raise ValueError("start is required for nse-bhavcopy verification")
        expected = nse_expected_sessions(storage_root, start, stamp, require_end=False)
        expected_set = set(expected)
        raw_coverage = (
            _raw_coverage(storage_root, expected, stamp)
            if universe_name == "nifty500"
            else None
        )
        missing: list[str] = []
        for key in cohorts[cohort_index]:
            observed = {
                session
                for session in retained_sets.get(key, set())
                if start <= session <= stamp
            }
            required = {
                day
                for day in expected_set
                if _requires_adjusted_print(day, key, raw_coverage)
            }
            if required - observed or any(
                not nse_raw_session_published(storage_root, session)
                for session in observed - expected_set
            ):
                missing.append(key)
    else:
        retained = {key: max(sessions) for key, sessions in retained_sets.items()}
        missing = _missing(cohorts[cohort_index], retained, stamp)
    return {
        "index": cohort_index,
        "status": "COMPLETE" if not missing else "INCOMPLETE",
        "members": len(cohorts[cohort_index]),
        "missing": missing,
        "missing_count": len(missing),
    }


def _tsv(value: dict[str, object]) -> str:
    cohorts = cast(list[dict[str, object]], value["cohorts"])
    return "\n".join(
        "|".join(
            (
                str(cohort["index"]),
                str(cohort["status"]),
                str(cohort["members"]),
                str(cohort.get("start") or ""),
                str(len(cast(list[str], cohort["missing"]))),
                str(cohort["unretained_missing"]),
                ",".join(cast(list[str], cohort["missing"])),
                str(cohort["oldest_missing"] or ""),
            )
        )
        for cohort in cohorts
    )


def main(argv: list[str] | None = None) -> int:  # noqa: C901 - CLI dispatch
    parser = argparse.ArgumentParser(prog="capture-adjusted-cohorts")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("members", "identity", "plan", "verify"):
        command = sub.add_parser(name)
        command.add_argument("--storage-root", type=Path, required=True)
        command.add_argument(
            "--universe", choices=("nifty500", "nifty200"), default="nifty200"
        )
        if name == "plan":
            command.add_argument("--stamp", type=date.fromisoformat, required=True)
            command.add_argument(
                "--stage-start", type=date.fromisoformat, required=True
            )
            command.add_argument("--json-out", type=Path)
            command.add_argument("--format", choices=("json", "tsv"), default="json")
            command.add_argument(
                "--provider",
                choices=("bharatstock", "nse-bhavcopy"),
                default="bharatstock",
            )
        if name == "verify":
            command.add_argument("--stamp", type=date.fromisoformat, required=True)
            command.add_argument("--cohort-index", type=int, required=True)
            command.add_argument("--start", type=date.fromisoformat)
            command.add_argument("--format", choices=("json", "tsv"), default="json")
            command.add_argument(
                "--provider",
                choices=("bharatstock", "nse-bhavcopy"),
                default="bharatstock",
            )
    args = parser.parse_args(argv)
    root = args.storage_root
    try:
        if not root.is_absolute():
            raise ValueError("storage root must be absolute")
        if args.command == "members":
            for member in _universe_members(root, args.universe):
                print(member)
            return 0
        if args.command == "identity":
            print(json.dumps(_snapshot_identity(root, args.universe), sort_keys=True))
            return 0
        if args.command == "plan":
            value = plan(
                root,
                args.stamp,
                args.stage_start,
                getattr(args, "provider", "bharatstock"),
                args.universe,
            )
            if args.json_out is not None:
                args.json_out.write_text(
                    json.dumps(value, indent=2, sort_keys=True) + "\n"
                )
            print(
                json.dumps(value, sort_keys=True)
                if args.format == "json"
                else _tsv(value)
            )
            return 0
        value = verify(
            root,
            args.stamp,
            args.cohort_index,
            getattr(args, "provider", "bharatstock"),
            getattr(args, "start", None),
            args.universe,
        )
        if args.format == "json":
            print(json.dumps(value, sort_keys=True))
        else:
            print(
                "|".join(
                    (
                        str(value["index"]),
                        str(value["status"]),
                        str(value["missing_count"]),
                        ",".join(cast(list[str], value["missing"])),
                    )
                )
            )
        return 0
    except ValueError as error:
        sys.stderr.write(f"capture_invalid: {error}\n")
        return 2
    except KeyError as error:
        if args.command != "plan":
            raise
        sys.stderr.write(f"capture_invalid: {error}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
