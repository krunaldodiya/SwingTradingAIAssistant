"""Shared rotation-research adapter for the engine performance contract.

This module is reporting-only: it converts existing verified daily rows and
closed-trip ledgers into ``backtest-performance@v1`` and resolves the locally
retained official Nifty 500 total-return evidence fail-closed.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import date
from functools import lru_cache
from typing import Any

import portfolio_research as research
import study

from swing_trading_ai_assistant.historical_evaluation.backtest_performance import (
    compute_performance,
)

NIFTY500_TRI_SOURCE_URL = (
    "https://www.niftyindices.com/BackPage/getTotalReturnIndexString"
)
NIFTY500_TRI_EVIDENCE_FILE = "research/rotation_challenger/official_nifty500_tri.json"


@lru_cache(maxsize=256)
def _resolve_nifty500_benchmark_cached(
    days_tuple: tuple[date, ...],
) -> tuple[
    dict[date, float] | None,
    dict[str, Any] | None,
    str,
]:
    """Resolve official Nifty 500 TRI on exactly the evaluated session grid."""
    source = study.HERE / "official_nifty500_tri.json"
    if not source.is_file():
        return None, None, "BENCHMARK_UNAVAILABLE"
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    base_metadata: dict[str, Any] = {
        "benchmark_id": "NIFTY_500_TOTAL_RETURN",
        "label": "Nifty 500 Total Return Index (official NSE Indices)",
        "source": (
            "NSE Indices official getTotalReturnIndexString responses "
            "(12 annual responses; locally retained gitignored evidence)"
        ),
        "source_url": NIFTY500_TRI_SOURCE_URL,
        "evidence_file": NIFTY500_TRI_EVIDENCE_FILE,
        "sha256": digest,
        "basis": "TOTAL_RETURN",
        "portfolio_basis": "PRICE_RETURN_EXCLUDING_CASH_DIVIDENDS",
        "currency": "INR",
        "retention": (
            "Locally retained gitignored evidence; absent from a clean checkout. "
            "No benchmark acquisition or network call is performed here."
        ),
        "comparison_note": (
            "Total-return benchmark includes cash dividends; the portfolio replay "
            "is price-only excluding cash dividends, so comparison is conservative "
            "for omitted dividends and not dividend-equivalent."
        ),
    }
    last_error: Exception | None = None
    for allowed in (frozenset({date(2020, 7, 13)}), frozenset()):
        try:
            values = research.official_nifty500_total_return(
                list(days_tuple), source, allowed_extra=allowed
            )
        except (ValueError, OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
            last_error = exc
            continue
        closes = dict(zip(days_tuple, (float(value) for value in values), strict=True))
        metadata = dict(base_metadata)
        metadata["coverage"] = {
            "start": days_tuple[0].isoformat(),
            "end": days_tuple[-1].isoformat(),
            "sessions": len(days_tuple),
            "exact_sessions": True,
            "allowed_extra": sorted(day.isoformat() for day in allowed),
        }
        return closes, metadata, ""
    metadata = dict(base_metadata)
    metadata["availability"] = "UNAVAILABLE"
    metadata["reason"] = "BENCHMARK_COVERAGE_MISMATCH"
    metadata["coverage"] = {
        "start": days_tuple[0].isoformat() if days_tuple else None,
        "end": days_tuple[-1].isoformat() if days_tuple else None,
        "sessions": len(days_tuple),
        "exact_sessions": False,
        "error_type": type(last_error).__name__ if last_error is not None else None,
    }
    return None, metadata, "BENCHMARK_COVERAGE_MISMATCH"


def benchmark_inputs(
    universe: str, days: Sequence[date]
) -> tuple[dict[date, float] | None, dict[str, Any] | None, str]:
    if universe != "NIFTY_500":
        reason = (
            "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
            if universe == "NIFTY_200"
            else "BENCHMARK_UNAVAILABLE"
        )
        return (
            None,
            {
                "benchmark_id": f"{universe}_TOTAL_RETURN",
                "basis": "TOTAL_RETURN",
                "portfolio_basis": "PRICE_RETURN_EXCLUDING_CASH_DIVIDENDS",
                "availability": "UNAVAILABLE",
                "reason": reason,
            },
            reason,
        )
    return _resolve_nifty500_benchmark_cached(tuple(days))


def account_performance_contract(
    *,
    universe: str,
    days: Sequence[date],
    starting_capital_inr: float,
    daily: Sequence[Mapping[str, Any]],
    trips: Sequence[Mapping[str, Any]],
    open_positions: int,
    fills: int,
    fees_inr: float,
    turnover_inr: float,
    provenance: Mapping[str, Any],
    rf_annual_pct: float = 0.0,
    rf_basis: str = "ZERO_RATE",
    benchmark_closes: Mapping[date, float] | None = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
    benchmark_reason: str | None = None,
    resolve_benchmark: bool = True,
) -> dict[str, Any]:
    daily_rows = []
    for row in daily:
        nav = float(row["nav"])
        invested = float(row["invested"])
        daily_rows.append(
            {
                "session_date": row["day"],
                "nav_inr": nav,
                "invested_inr": invested,
                # Canonical residual cash must reconcile to nav - invested;
                # fixture reconstruction may carry a cost haircut in nav.
                "cash_inr": nav - invested,
            }
        )
    session_index = {day.isoformat(): idx for idx, day in enumerate(days)}
    trade_rows: list[dict[str, Any]] = []
    for trip in trips:
        entry = trip.get("entry")
        exit_ = trip.get("exit")
        row: dict[str, Any] = {
            "net_pnl_inr": float(trip["net_pnl"]),
            "entry_session": entry,
            "exit_session": exit_,
            "symbol": str(trip.get("symbol", "")),
            "trade_id": f"{trip.get('symbol', '')}:{entry}:{exit_}",
        }
        entry_idx = session_index.get(str(entry))
        exit_idx = session_index.get(str(exit_))
        if entry_idx is not None and exit_idx is not None and exit_idx >= entry_idx:
            row["holding_sessions"] = exit_idx - entry_idx + 1
        trade_rows.append(row)
    if resolve_benchmark and benchmark_closes is None and benchmark_reason is None:
        benchmark_closes, benchmark_metadata, benchmark_reason = benchmark_inputs(
            universe, days
        )
    return compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=float(starting_capital_inr),
        daily_rows=daily_rows,
        trades=trade_rows,
        open_positions=open_positions,
        fills=fills,
        fees_inr=float(fees_inr),
        turnover_inr=float(turnover_inr),
        benchmark_closes=benchmark_closes,
        benchmark_metadata=benchmark_metadata,
        benchmark_reason=benchmark_reason or "BENCHMARK_UNAVAILABLE",
        rf_annual_pct=rf_annual_pct,
        rf_basis=rf_basis,
        provenance=provenance,
    )
