"""Adapter and fresh replays for rotation-challenger research profiles.

The module deliberately reuses the existing research engine functions.  It
never changes signal, sizing or execution logic; it only dispatches a profile
name, builds the selected universe and returns a normalised research report.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import portfolio_research as research
import precommitted
import selective_universe_comparison as comparison
import study
from delivery_sideways_exposure import selective as selective_weights


def _fixture_panel(days: int = 36):
    dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(days)]
    series = {}
    for offset, symbol in enumerate(("A", "B", "C")):
        bars = [
            study.w.DailyBar(
                day,
                100.0 + offset * 5 + i * 0.5,
                101.0 + offset * 5 + i * 0.5,
                99.0 + offset * 5 + i * 0.5,
                100.0 + offset * 5 + i * 0.5,
                2_000_000 + i * 1000,
            )
            for i, day in enumerate(dates)
        ]
        series[symbol] = study.w.prepare_symbol_series(bars)
    cross = study.w.compute_daily_cross_section(series)
    sectors = {"A": "Industry A", "B": "Industry B", "C": "Industry C"}
    membership = SimpleNamespace(snapshot_for=lambda day: None)
    return (series, cross, sectors, membership, dates)


def _fixture_orders(panel, weights: dict[str, float]):
    rows = {}
    for i in range(len(panel[-1])):
        row = {"breadth": dict(weights), "fast": dict(weights)}
        for name in (
            "fast_guard",
            "breadth_buffer",
            "breadth_narrow75",
            "defensive",
            "defensive_recovery",
        ):
            row[name] = dict(weights)
        rows[i] = row
    return rows


def _fixture_review(profile: str):
    if profile == "rank-first-daily":

        def review(day, book, weights):
            return research.daily_chronology_weights(
                ("sideways", 0, 0, 0),
                book,
                weights,
                ["A", "B"],
                {"A": "Industry A", "B": "Industry B", "C": "Industry C"},
                set(),
            )

        return review
    if profile == "selective-sizing":
        stats = Counter()

        def review(day, book, weights):
            base = research.daily_chronology_weights(
                ("sideways", 0, 0, 0),
                book,
                weights,
                ["A", "B"],
                {"A": "Industry A", "B": "Industry B", "C": "Industry C"},
                set(),
            )
            return selective_weights(
                base,
                True,
                stats,
                lambda current: dict.fromkeys(current, 0.1),
            )

        return review
    return None


def _metrics(dates, curve, fills):
    peak = curve[0]
    dd = 0.0
    for value in curve:
        peak = max(peak, value)
        dd = min(dd, value / peak - 1)
    span = (dates[-1] - dates[0]).days + 1
    ratio = curve[-1] / curve[0]
    cagr = 0.0 if ratio <= 0 else 100.0 * (ratio ** (365.25 / max(span, 1)) - 1)
    return {
        "start": str(dates[0]),
        "end": str(dates[-1]),
        "sessions": len(dates),
        "starting_equity_inr": curve[0],
        "ending_equity_inr": curve[-1],
        "cumulative_return_pct": 100.0 * (ratio - 1),
        "cagr_pct": cagr,
        "max_drawdown_pct": 100.0 * dd,
        "fills": len(fills),
        "fees_inr": float(sum(row[6] for row in fills)),
    }


def _run_fixture(engine_profile: str) -> dict[str, Any]:
    panel = _fixture_panel()
    dates = panel[-1]
    weights = {"A": 0.1, "B": 0.1}
    orders = _fixture_orders(panel, weights)
    fills: list[tuple[Any, ...]] = []
    if engine_profile == "selective-sizing":
        # PRD whole-account pooled first-batch profile: one ledger, 95-100% target.
        schedule = dict.fromkeys(dates, 0)

        def retain(day, book, weights):
            return research.daily_chronology_weights(
                ("sideways", 0, 0, 0),
                book,
                weights,
                ["A", "B"],
                {"A": "Industry A", "B": "Industry B", "C": "Industry C"},
                set(),
            )

        steps = precommitted.simulation_steps(
            panel,
            orders,
            "breadth",
            0,
            25,
            {},
            fills=fills,
            capital=1_000_000,
            review_schedule=schedule,
            rebalance_weights=retain,
            reserve_by_rank=True,
            whole_shares=True,
        )
        part = precommitted.finish_simulation(steps)
        curve = part[0]
    elif engine_profile == "rank-first-daily":
        schedule = research.daily_rank_first_schedule(dates)
        review = _fixture_review(engine_profile)
        curve, fills = research.matrix_account(
            panel,
            panel,
            {},
            orders,
            "breadth_buffer",
            25,
            1_000_000,
            None,
            review_schedule=schedule,
            rebalance_weights=review,
            reserve_by_rank=True,
            whole_shares=True,
        )
    else:
        model = {
            "breadth_buffer": "breadth_buffer",
            "buffered-breadth": "breadth_buffer",
            "fast_guard": "fast_guard",
            "fast_40": "fast_40",
            "breadth_narrow75": "breadth_narrow75",
            "breadth_40": "breadth_40",
            "defensive_recovery": "defensive_recovery",
            "defensive_40": "defensive_40",
        }.get(engine_profile, engine_profile)
        if model not in {
            "fast",
            "breadth",
            "defensive",
            "breadth_buffer",
            "fast_guard",
            "fast_40",
            "breadth_narrow75",
            "breadth_40",
            "defensive_recovery",
            "defensive_40",
        }:
            raise ValueError(f"unsupported rotation fixture profile: {engine_profile}")
        curve, fills = research.matrix_account(
            panel,
            panel,
            {},
            orders,
            model,
            25,
            1_000_000,
            None,
            reserve_by_rank=True,
            whole_shares=True,
        )
    return {
        "engine": "rotation_challenger",
        "engine_profile": engine_profile,
        "status": "FIXTURE_COMPLETE",
        "synthetic": True,
        "metrics": _metrics(dates, curve, fills),
        "fills_digest": research.paper_digest(
            [[str(day), *row] for day, *row in fills]
        ),
        "nav_digest": research.paper_digest(curve),
        "research_only": True,
        "orders": [],
    }


def run_profile(
    profile: str,
    *,
    engine_profile: str,
    universe: str,
    storage_root: Any = None,
    fixture: bool = False,
    cost_bps: float = 25.0,
    capital_inr: float = 1_000_000.0,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if fixture:
        result = _run_fixture(engine_profile)
        result["universe"] = universe
        return result
    if engine_profile in {"rank-first-daily", "selective-sizing"}:
        metrics = run_daily_universe_comparison(
            storage_root,
            profile=engine_profile,
            universe=universe,
            cost_bps=cost_bps,
            capital_inr=capital_inr,
        )[engine_profile][universe]
        return {
            "engine": "rotation_challenger",
            "engine_profile": engine_profile,
            "status": "HISTORICAL_COMPLETE",
            "synthetic": False,
            "metrics": metrics,
            "research_only": True,
            "orders": [],
        }
    raise ValueError(f"historical replay not available for rotation profile {profile}")


def run_daily_universe_comparison(
    storage_root: Any,
    *,
    profile: str = "selective-sizing",
    universe: str | None = None,
    cost_bps: float = 25.0,
    capital_inr: float = 1_000_000.0,
):
    """Fresh matched daily profile replay for Nifty 200 and Nifty 500.

    Standard modeled Angel One delivery costs are used; the +25 bps stress
    arm is selected with cost_bps >= 50.  Both universes and cost arms are
    returned by the shared runner so a caller can inspect parity directly.
    """
    root = Path(storage_root).resolve()
    universes = (universe,) if universe else ("NIFTY_500", "NIFTY_200")
    payload = comparison.run(root, universes=universes)
    extra = 25 if float(cost_bps) >= 50 else 0
    out = {}
    for p in ("rank-first-daily", "selective-sizing"):
        out[p] = {}
        for u in universes:
            out[p][u] = payload["results"][u][f"{p}@{extra}"]
    return out
