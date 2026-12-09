#!/usr/bin/env python3
"""Compare retained daily provider stores for raw and adjusted parity.

The reference store is authoritative. The candidate must contain every
reference ``(symbol, session)`` row with equal raw OHLCV and, where present,
equal split/bonus adjusted close and factor. The script is read-only.
"""

from __future__ import annotations

import argparse
import base64
import csv
import io
import json
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final, cast

import pyarrow.parquet as _pyarrow_parquet  # pyright: ignore[reportMissingImports]

PARQUET: Any = _pyarrow_parquet
SCHEMA: Final = "daily-provider-parity@v1"
_RAW_FIELDS: Final = ("open", "high", "low", "close", "volume")


def _metadata_text(metadata: object, key: str) -> str | None:
    if not isinstance(metadata, dict):
        return None
    values = cast(dict[bytes, bytes], metadata)
    raw = values.get(key.encode("ascii"))
    return None if raw is None else raw.decode("ascii")


def _file_retrieved_at(path: Path) -> str:
    try:
        metadata = PARQUET.read_metadata(path).metadata
    except (OSError, ValueError):
        return ""
    return _metadata_text(metadata, "retrieved_at") or ""


def _load(
    root: Path, provider: str, start: date, end: date
) -> dict[tuple[str, date], dict[str, object]]:
    base = root / "adjusted_daily" / f"provider={provider}"
    rows: dict[tuple[str, date], dict[str, object]] = {}
    if not base.is_dir():
        return rows
    files = sorted(
        base.rglob("*.parquet"),
        key=lambda path: (_file_retrieved_at(path), str(path)),
    )
    for path in files:
        try:
            table: Any = PARQUET.read_table(path)
        except (OSError, ValueError):
            continue
        columns = set(table.column_names)
        if not {"symbol", "session", *_RAW_FIELDS}.issubset(columns):
            continue
        retrieved_at = _file_retrieved_at(path)
        for row in table.to_pylist():
            session = row.get("session")
            symbol = row.get("symbol")
            if not isinstance(session, date) or not isinstance(symbol, str):
                continue
            if not start <= session <= end:
                continue
            value = dict(row)
            value["_retrieved_at"] = retrieved_at
            rows[(symbol, session)] = value
    return rows


def _decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _adjusted_close_matches(
    reference: Decimal | None, candidate: Decimal | None
) -> bool:
    if reference is None or candidate is None:
        return False
    tolerance = max(Decimal("0.0001"), abs(reference) * Decimal("0.000001"))
    return abs(candidate - reference) <= tolerance


def _factor_matches(reference: Decimal | None, candidate: Decimal | None) -> bool:
    if reference is None or candidate is None:
        return reference is candidate
    return abs(candidate - reference) <= Decimal("1e-12")


def _is_reference_adjustment_missing(
    reference_adjusted: Decimal | None,
    candidate_adjusted: Decimal | None,
    reference_factor: Decimal | None,
    candidate_factor: Decimal | None,
) -> bool:
    if (
        reference_adjusted is None
        or candidate_adjusted is None
        or reference_factor != Decimal(1)
        or candidate_factor is None
        or candidate_factor >= Decimal(1)
    ):
        return False
    ratio = candidate_adjusted / reference_adjusted
    return abs(ratio - candidate_factor) <= Decimal("0.02")


def _price_is_reference_scaled(
    reference_price: object,
    candidate_price: object,
    candidate_factor: Decimal | None,
    reference_factor: Decimal | None,
) -> bool:
    if (
        type(reference_price) not in {int, float}
        or type(candidate_price) not in {int, float}
        or reference_price <= 0
        or candidate_price <= 0
    ):
        return False
    factor = candidate_factor
    if factor is None or factor <= 0:
        factor = reference_factor
    if factor is None or factor <= 0 or factor == Decimal(1):
        return False
    ratio = Decimal(str(reference_price)) / Decimal(str(candidate_price))
    return abs(ratio - factor) <= Decimal("0.02")


def _volume_is_reference_scaled(
    reference_volume: object,
    candidate_volume: object,
    candidate_factor: Decimal | None,
    reference_factor: Decimal | None,
) -> bool:
    if (
        type(reference_volume) is not int
        or type(candidate_volume) is not int
        or reference_volume < 0
        or candidate_volume <= 0
    ):
        return False
    factor = candidate_factor
    if factor is None or factor <= 0:
        factor = reference_factor
    if factor is None or factor <= 0 or factor == Decimal(1):
        return False
    actual = Decimal(reference_volume) / Decimal(candidate_volume)
    expected = Decimal(1) / factor
    return abs(actual - expected) <= Decimal("0.01")


def compare(  # noqa: C901 - explicit parity classification boundary
    storage_root: Path,
    *,
    reference: str,
    candidate: str,
    start: date,
    end: date,
    symbols: set[str] | None = None,
    max_examples: int = 20,
) -> dict[str, object]:
    if not storage_root.is_absolute():
        raise ValueError("storage root must be absolute")
    if reference == candidate:
        raise ValueError("reference and candidate must differ")
    if start > end or max_examples < 0:
        raise ValueError("invalid comparison bounds")
    if symbols is not None and (
        not symbols or any(type(symbol) is not str or not symbol for symbol in symbols)
    ):
        raise ValueError("invalid symbol filter")
    reference_rows = _load(storage_root, reference, start, end)
    candidate_rows = _load(storage_root, candidate, start, end)
    if symbols is not None:
        reference_rows = {
            key: value for key, value in reference_rows.items() if key[0] in symbols
        }
        candidate_rows = {
            key: value for key, value in candidate_rows.items() if key[0] in symbols
        }
    raw_mismatches: list[dict[str, object]] = []
    raw_scaled_mismatches: list[dict[str, object]] = []
    adjusted_mismatches: list[dict[str, object]] = []
    reference_adjustment_missing: list[dict[str, object]] = []
    missing: list[dict[str, object]] = []
    adjusted_compared = 0
    for key, reference_row in sorted(
        reference_rows.items(), key=lambda item: (item[0][1], item[0][0])
    ):
        symbol, session = key
        candidate_row = candidate_rows.get(key)
        if candidate_row is None:
            missing.append({"symbol": symbol, "session": session.isoformat()})
            continue
        reference_adjusted = _decimal(reference_row.get("source_adjusted_close"))
        candidate_adjusted = _decimal(candidate_row.get("source_adjusted_close"))
        reference_factor = _decimal(reference_row.get("source_adjustment_factor"))
        candidate_factor = _decimal(candidate_row.get("source_adjustment_factor"))
        adjusted_value_match = _adjusted_close_matches(
            reference_adjusted, candidate_adjusted
        )
        factor_match = _factor_matches(reference_factor, candidate_factor)
        reference_scaled = reference_factor == Decimal(1)
        adjusted_match = adjusted_value_match and (factor_match or reference_scaled)
        reference_gap = _is_reference_adjustment_missing(
            reference_adjusted,
            candidate_adjusted,
            reference_factor,
            candidate_factor,
        )
        if reference_adjusted is not None:
            adjusted_compared += 1
            if not adjusted_match:
                entry = {
                    "symbol": symbol,
                    "session": session.isoformat(),
                    "reference_adjusted_close": str(reference_adjusted),
                    "candidate_adjusted_close": (
                        None if candidate_adjusted is None else str(candidate_adjusted)
                    ),
                    "reference_factor": (
                        None if reference_factor is None else str(reference_factor)
                    ),
                    "candidate_factor": (
                        None if candidate_factor is None else str(candidate_factor)
                    ),
                }
                if reference_gap:
                    reference_adjustment_missing.append(entry)
                else:
                    adjusted_mismatches.append(entry)
        for field in _RAW_FIELDS:
            left = reference_row.get(field)
            right = candidate_row.get(field)
            if left == right:
                continue
            entry = {
                "symbol": symbol,
                "session": session.isoformat(),
                "field": field,
                "reference": left,
                "candidate": right,
            }
            if (
                adjusted_value_match
                and field in {"open", "high", "low", "close"}
                and _price_is_reference_scaled(
                    left, right, candidate_factor, reference_factor
                )
            ) or (
                adjusted_value_match
                and field == "volume"
                and _volume_is_reference_scaled(
                    left, right, candidate_factor, reference_factor
                )
            ):
                raw_scaled_mismatches.append(entry)
            else:
                raw_mismatches.append(entry)
    missing_in_reference = sorted(
        (
            {"symbol": symbol, "session": session.isoformat()}
            for symbol, session in candidate_rows
            if (symbol, session) not in reference_rows
        ),
        key=lambda item: (item["session"], item["symbol"]),
    )
    return {
        "schema": SCHEMA,
        "reference": reference,
        "candidate": candidate,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "reference_rows": len(reference_rows),
        "candidate_rows": len(candidate_rows),
        "universe_symbol_count": None if symbols is None else len(symbols),
        "matched": len(reference_rows) - len(missing),
        "raw_mismatches": len(raw_mismatches),
        "raw_scaled_mismatches": len(raw_scaled_mismatches),
        "adjusted_compared": adjusted_compared,
        "adjusted_mismatches": len(adjusted_mismatches),
        "reference_adjustment_missing": len(reference_adjustment_missing),
        "missing_in_candidate": len(missing),
        "missing_in_reference": len(missing_in_reference),
        "raw_mismatch_examples": raw_mismatches[:max_examples],
        "raw_scaled_examples": raw_scaled_mismatches[:max_examples],
        "adjusted_mismatch_examples": adjusted_mismatches[:max_examples],
        "reference_adjustment_missing_examples": reference_adjustment_missing[
            :max_examples
        ],
        "missing_examples": missing[:max_examples],
        "missing_in_reference_examples": missing_in_reference[:max_examples],
        "raw_scaled_rule": (
            "A raw difference is classified as REFERENCE_RAW_SCALED only when "
            "the adjusted close matches and the reference/candidate ratio equals "
            "the split/bonus factor for price fields or its inverse for volume."
        ),
        "reference_adjustment_rule": (
            "A reference adjusted close is classified as REFERENCE_ADJUSTMENT_MISSING "
            "when the reference factor is 1.0, the candidate factor is below 1.0, "
            "and the candidate adjusted close is the reference value times that factor."
        ),
        "status": (
            "PASS"
            if not raw_mismatches and not adjusted_mismatches and not missing
            else "FAIL"
        ),
    }


def _universe_symbols(path: Path) -> set[str]:
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        raise ValueError("universe snapshot is unreadable") from None
    if not isinstance(raw, dict):
        raise ValueError("universe snapshot is invalid")
    encoded = cast(dict[str, object], raw).get("nifty200_source_csv_base64")
    if not isinstance(encoded, str):
        raise ValueError("universe snapshot has no Nifty 200 CSV")
    try:
        text = base64.b64decode(encoded).decode("utf-8")
        rows = list(csv.DictReader(io.StringIO(text)))
    except (ValueError, UnicodeError, csv.Error):
        raise ValueError("universe snapshot CSV is invalid") from None
    symbols = {
        str(row.get("Symbol") or "").strip()
        for row in rows
        if str(row.get("Symbol") or "").strip()
    }
    if not symbols:
        raise ValueError("universe snapshot has no symbols")
    return symbols


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="compare-daily-providers")
    parser.add_argument("--storage-root", type=Path, required=True)
    parser.add_argument("--reference", default="bharatstock")
    parser.add_argument("--candidate", default="nse-bhavcopy")
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--universe-snapshot", type=Path)
    parser.add_argument("--max-examples", type=int, default=20)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        symbols = (
            None
            if args.universe_snapshot is None
            else _universe_symbols(args.universe_snapshot)
        )
        report = compare(
            args.storage_root,
            reference=args.reference,
            candidate=args.candidate,
            start=args.start,
            end=args.end,
            symbols=symbols,
            max_examples=args.max_examples,
        )
    except ValueError as error:
        sys.stderr.write(f"invalid comparison: {error}\n")
        return 2
    sys.stdout.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return 0 if cast(str, report["status"]) == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
