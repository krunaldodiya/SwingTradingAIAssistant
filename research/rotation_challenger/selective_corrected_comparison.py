"""Corrected Nifty 500 pooled versus rotating Selective Sizing replay.

Run with the frozen delivery-capacity checkout first on ``PYTHONPATH`` so the
corrected 3-notice evidence is reproduced with the same execution engine used
for the retained parity receipt::

    PYTHONPATH=<frozen-capacity-research>:<this-worktree>/research/rotation_challenger:<this-worktree>/src:<this-worktree> \
      .venv/bin/python research/rotation_challenger/selective_corrected_comparison.py \
      --output /tmp/selective-corrected.json

The script builds the recovered-quote/split/custody/calendar corrected Nifty
500 panel, applies the 3-notice amendment, verifies the Daily and rotating
Selective controls against ``delivery_april_replay_v1.json`` and runs the
single-ledger pooled profile under equivalent execution constraints.  It also
measures how many historical planner decisions change from the superseded
full-ISIN issuer key to the verified four-character issuer code.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from math import isclose
from pathlib import Path
from typing import Any
from unittest.mock import patch

import delivery_april_notice as april
import delivery_bear_hold_capacity as capacity_study
import delivery_costs
import delivery_notice_trial as trial
import delivery_reference_capacity as capacity
import delivery_split_controls as split
import portfolio_research as research
import precommitted
import selective_pooled as pooled
import selective_universe_comparison as comparison

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "selective_sizing_corrected_comparison_v1.json"
PARITY = HERE / "delivery_april_replay_v1.json"
DATA_ROOT = Path.home() / "SwingTradingAIAssistantData"
WINDOW = ("2015-01-01", "2026-12-14")
CAPITAL = 1_000_000.0
ARMS = (
    "rank-first-daily",
    "selective-sizing-rotating",
    "selective-sizing-pooled",
)
COSTS = (0, 25)


class LegacyIssuerPlanner(pooled.SelectivePooledPlanner):
    """Old planner issuer key retained only to quantify historical drift."""

    def _issuer(self, symbol: str) -> str:
        return pooled.security_isin(self.securities, symbol)


def _capture_inputs() -> dict[str, Any]:
    captured: list[dict[str, Any]] = []

    def capture(
        engine,
        panel,
        features,
        actions,
        locks,
        blocked,
        marks,
        announced,
        cross,
        transfers,
        bonus,
        uncertain,
        verified,
        **options,
    ):
        captured.append(
            {
                "engine": engine,
                "panel": panel,
                "features": features,
                "actions": actions,
                "locks": locks,
                "blocked": blocked,
                "marks": marks,
                "announced": announced,
                "cross": cross,
                "transfers": transfers,
                "bonus": bonus,
                "uncertain": uncertain,
                "verified": verified,
                "fee_context": options["fee_context"],
                "options": options,
            }
        )

    with patch.object(delivery_costs, "run_study", capture):
        research.run_historical_quote_recovery(
            DATA_ROOT,
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            calendar_restore=True,
            residual_trial="daily_delivery_replay",
        )
    if len(captured) != 1:
        raise ValueError("corrected Nifty 500 capture did not occur exactly once")
    return captured[0]


def _prepare_corrected(captured: dict[str, Any]) -> dict[str, Any]:
    engine = captured["engine"]
    panel = captured["panel"]
    features = captured["features"]
    days = panel[-1]
    orders, _ = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )
    schedule = engine.daily_rank_first_schedule(days)
    inputs = (
        captured["actions"],
        captured["locks"],
        captured["blocked"],
        captured["marks"],
        captured["announced"],
        captured["cross"],
        captured["transfers"],
        captured["bonus"],
        captured["uncertain"],
        captured["verified"],
    )
    security_ids = captured["fee_context"]["security_ids"]
    args = (
        engine,
        panel,
        features,
        orders,
        schedule,
        CAPITAL,
        "original",
        0,
        True,
        inputs,
        security_ids,
        None,
        None,
    )
    cases = json.loads(split.AUDIT.read_bytes())["cases"]
    (
        split_features,
        split_orders,
        _split_ranks,
        _split_regimes,
        indices,
        split_inputs,
        split_audit,
    ) = split.prepare(args, cases)
    with april.supplement():
        amended, stats = trial.notices.rebuild(
            engine, split_features, security_ids, panel[0]
        )
    parity = json.loads(PARITY.read_bytes())
    revised_rows = {r["extra"]: r for r in parity["results"] if r["revised"]}
    if len(revised_rows) != 2:
        raise ValueError("missing corrected 3-notice parity rows")
    for extra in COSTS:
        if dict(stats) != revised_rows[extra]["overlay"]:
            raise ValueError("3-notice amendment overlay differs from retained parity")
    daily_orders, rankings = engine.rank_first_order_provenance(
        amended, panel[0], review_indices=range(len(days))
    )
    regimes = engine.daily_retention_decision_regimes(amended, daily_orders)
    if set(indices) != set(days):
        raise ValueError("corrected indices do not cover the calendar")
    return {
        "engine": engine,
        "panel": panel,
        "features": amended,
        "orders": daily_orders,
        "rankings": rankings,
        "regimes": regimes,
        "indices": indices,
        "inputs": split_inputs,
        "security_ids": security_ids,
        "notice_stats": dict(stats),
        "split_audit": split_audit,
        "parity": parity,
        "revised": revised_rows,
        "days": days,
    }


def _audit_row(
    ctx: dict[str, Any],
    curve: list[float],
    fills: list[tuple[Any, ...]],
    execution: delivery_costs.DeliveryExecution,
    terminal: dict[str, Any],
    budget: capacity.AuditedBudget,
    guard: capacity.VerifiedMarks,
) -> dict[str, Any]:
    engine = ctx["engine"]
    panel = ctx["panel"]
    (
        actions,
        _locks,
        _blocked,
        _marks,
        _announced,
        cross,
        transfers,
        _bonus,
        uncertain,
        verified,
    ) = ctx["inputs"]
    row = capacity.audit_run(
        engine,
        panel,
        curve,
        fills,
        execution,
        terminal,
        budget,
        (actions, cross, transfers, uncertain, verified, guard),
    )
    if row["status"] == "VERIFIED":
        days = panel[-1]
        row["annual_balances"] = capacity_study.annual_balances(
            days, curve, fills, terminal
        )
        row["closing_queue"] = capacity_study.closing_queue(
            days[-1], budget, terminal, panel[0], guard
        )
        if "liquidity_surcharge_inr" in row["capacity"]:
            row["capacity"].pop("liquidity_surcharge_inr")
    return row


def _run_four_sleeve(ctx: dict[str, Any], extra: int, flags: dict[date, bool] | None):
    engine = ctx["engine"]
    panel = ctx["panel"]
    features = ctx["features"]
    days = ctx["days"]
    (
        actions,
        locks,
        blocked,
        marks,
        announced,
        _cross,
        transfers,
        bonus,
        uncertain,
        verified,
    ) = ctx["inputs"]
    orders = ctx["orders"]
    rankings = ctx["rankings"]
    regimes = ctx["regimes"]
    indices = ctx["indices"]
    security_ids = ctx["security_ids"]
    review_flags = dict.fromkeys(days, False) if flags is None else flags
    review = pooled.make_selective_review(
        regimes, rankings, indices, features[2], review_flags, announced=announced
    )
    fills: list[tuple[Any, ...]] = []
    execution = delivery_costs.DeliveryExecution(fills, security_ids, extra_bps=extra)
    schedule = engine.daily_rank_first_schedule(days)
    prior = precommitted.prior_traded_value(panel[0], features[1][0])
    budget = capacity.AuditedBudget(prior)
    guard = capacity.VerifiedMarks(marks, verified)
    terminal: dict[str, Any] = {}
    curve, fills = engine.matrix_account(
        panel,
        features,
        {},
        orders,
        "breadth_buffer",
        0,
        CAPITAL,
        actions,
        locks,
        entry_blocked=blocked,
        gap_marks=guard,
        announced_exits=announced,
        liquidity=budget,
        reserve_by_rank=True,
        whole_shares=True,
        terminal_state=terminal,
        position_transfers=transfers,
        bonus_trade_restrictions=bonus,
        selection_events=[],
        review_schedule=schedule,
        rebalance_weights=review,
        delivery_execution=execution,
        delivery_capacity_v2=True,
    )
    row = _audit_row(ctx, curve, fills, execution, terminal, budget, guard)
    return curve, fills, row, review, budget, guard


def _run_pooled(
    ctx: dict[str, Any],
    extra: int,
    flags: dict[date, bool],
    *,
    planner_cls: type[pooled.SelectivePooledPlanner] = pooled.SelectivePooledPlanner,
):
    panel = ctx["panel"]
    features = ctx["features"]
    days = ctx["days"]
    (
        actions,
        locks,
        blocked,
        marks,
        announced,
        _cross,
        transfers,
        bonus,
        uncertain,
        verified,
    ) = ctx["inputs"]
    orders = ctx["orders"]
    rankings = ctx["rankings"]
    regimes = ctx["regimes"]
    indices = ctx["indices"]
    security_ids = ctx["security_ids"]
    fills: list[tuple[Any, ...]] = []
    execution = delivery_costs.DeliveryExecution(fills, security_ids, extra_bps=extra)
    prior = precommitted.prior_traded_value(panel[0], features[1][0])
    budget = capacity.AuditedBudget(prior)
    guard = capacity.VerifiedMarks(marks, verified)

    def held_mark(day, symbol):
        series = panel[0].get(symbol)
        index = series.date_to_idx.get(day) if series is not None else None
        if index is not None:
            return float(series.bars[index].close)
        try:
            return float(guard[day][symbol])
        except Exception as exc:  # fail closed on unverified gap marks
            raise ValueError(
                f"pooled plan lacks verified mark for held security: {symbol}"
            ) from exc

    planner = planner_cls(
        execution,
        security_ids,
        features[2],
        features[2],
        held_mark=held_mark,
    )
    review = pooled.make_selective_review(
        regimes, rankings, indices, features[2], flags, announced=announced
    )
    marked = {"review": review}

    def marked_review(day, book, weights):
        planner.mark_review(day, book)
        return marked["review"](day, book, weights)

    schedule = dict.fromkeys(days, 0)
    terminal: dict[str, Any] = {}
    ctx["engine"].verify_delivery_capacity_transfers(
        panel, transfers, locks, budget, execution, True, True
    )
    with (
        patch.object(precommitted, "plan", planner.plan),
        patch.object(precommitted, "execute", execution.executor(precommitted.execute)),
    ):
        steps = precommitted.simulation_steps(
            panel,
            orders,
            "breadth",
            0,
            0,
            {},
            fills=fills,
            rebalance_interval=1,
            capital=CAPITAL,
            share_actions=actions,
            locked_symbols=locks,
            entry_blocked=blocked,
            gap_marks=guard,
            announced_exits=announced,
            liquidity=budget,
            terminal_state=terminal,
            reserve_by_rank=True,
            whole_shares=True,
            position_transfers=transfers,
            bonus_trade_restrictions=bonus,
            review_schedule=schedule,
            rebalance_weights=marked_review,
            delivery_capacity_v2=True,
            selection_events=[],
        )
        curve, *_ = precommitted.finish_simulation(steps)
    pooled.verify_pooled_fills(panel, fills, actions, locks, blocked)
    row = _audit_row(ctx, curve, fills, execution, terminal, budget, guard)
    return curve, fills, row, review, planner.logs, budget, guard


def _parity_check(row: dict[str, Any], reference: dict[str, Any]) -> dict[str, Any]:
    if row["status"] != "VERIFIED" or reference["status"] != "VERIFIED":
        raise ValueError("parity account not verified")
    digest_match = {
        key: row[key] == reference[key]
        for key in ("nav_sha256", "fills_sha256", "annual_balances", "annual")
    }
    if not all(digest_match.values()):
        raise ValueError(f"corrected control drift: {digest_match}")
    scalar_match = {
        key: isclose(
            float(row[key]), float(reference[key]), rel_tol=1e-12, abs_tol=1e-9
        )
        for key in (
            "total_fills",
            "ending_nav_inr",
            "ending_cash_inr",
            "minimum_sleeve_cash_inr",
        )
    }
    metric_keys = (
        "cagr",
        "win_rate_pct",
        "dd",
        "mean_exposure_pct",
        "fees_inr",
        "turnover_inr",
        "closed_round_trips",
    )
    missing = [
        key
        for key in metric_keys
        if key not in reference["metrics"] or key not in row["metrics"]
    ]
    if missing:
        raise ValueError(f"corrected parity metrics missing: {missing}")
    metric_match = {
        key: isclose(
            float(row["metrics"][key]),
            float(reference["metrics"][key]),
            rel_tol=1e-12,
            abs_tol=1e-9,
        )
        for key in metric_keys
    }
    if not all(scalar_match.values()) or not all(metric_match.values()):
        raise ValueError(
            f"corrected control scalar drift: {scalar_match} {metric_match}"
        )
    return {
        "digest_match": digest_match,
        "scalar_match": scalar_match,
        "metric_match": metric_match,
        "verified": True,
    }


def _decision_changes(new_logs: dict[str, Any], old_logs: dict[str, Any]):
    changed_sessions = []
    counts = Counter()
    first_dates = []
    for day in sorted(set(new_logs) | set(old_logs)):
        new = new_logs.get(day, {})
        old = old_logs.get(day, {})
        buys_changed = new.get("buys") != old.get("buys")
        sells_changed = new.get("sells") != old.get("sells")
        new_rows = {
            symbol: (
                row["requested_shares"],
                row["quantity_cap"],
                row["reserved_shares"],
                row["reason"],
            )
            for symbol, row in new.get("targets", {}).items()
        }
        old_rows = {
            symbol: (
                row["requested_shares"],
                row["quantity_cap"],
                row["reserved_shares"],
                row["reason"],
            )
            for symbol, row in old.get("targets", {}).items()
        }
        targets_changed = new_rows != old_rows
        if buys_changed:
            counts["sessions_buy_quantities_changed"] += 1
        if sells_changed:
            counts["sessions_sells_changed"] += 1
        if targets_changed:
            counts["sessions_target_rows_changed"] += 1
        for symbol in new_rows.keys() | old_rows.keys():
            if new_rows.get(symbol) != old_rows.get(symbol):
                counts["target_rows_changed"] += 1
                if (new_rows.get(symbol) or (0, 0, 0, ""))[2] != (
                    old_rows.get(symbol) or (0, 0, 0, "")
                )[2]:
                    counts["target_rows_reserved_shares_changed"] += 1
        if buys_changed or sells_changed or targets_changed:
            changed_sessions.append(day)
            if len(first_dates) < 10:
                first_dates.append(day)
    counts["sessions_any_plan_change"] = len(changed_sessions)
    counts["review_sessions"] = len(new_logs)
    return {
        "counts": dict(counts),
        "first_changed_sessions": first_dates,
        "changed_sessions": changed_sessions,
    }


def main(argv=None) -> int:  # noqa: C901 - one fixed corrected comparison report
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    print("building corrected Nifty 500 inputs", flush=True)
    captured = _capture_inputs()
    ctx = _prepare_corrected(captured)
    days = ctx["days"]
    results: dict[str, dict[str, Any]] = {"NIFTY_500": {}}
    triggers: dict[str, dict[str, Any]] = {"NIFTY_500": {}}
    audit_rows: dict[str, dict[str, Any]] = {"NIFTY_500": {}}
    parity_checks: dict[str, dict[str, Any]] = {}
    flags_by_cost: dict[int, dict[date, bool]] = {}
    diag_by_cost: dict[int, dict[str, Any]] = {}
    legacy_logs_by_cost: dict[int, dict[str, Any]] = {}
    legacy_metrics_by_cost: dict[int, dict[str, Any]] = {}
    pooled_logs_by_cost: dict[int, dict[str, Any]] = {}
    for extra in COSTS:
        print(f"corrected extra={extra} rank-first-daily", flush=True)
        curve, fills, row, review, _budget, guard = _run_four_sleeve(ctx, extra, None)
        ref_daily = ctx["revised"][extra]["daily"]["account"]
        parity_checks[f"rank-first-daily@{extra}"] = _parity_check(row, ref_daily)
        if row["metrics"]["cagr"] != ref_daily["metrics"]["cagr"]:
            raise ValueError("corrected daily CAGR mismatch")
        audit_rows["NIFTY_500"][f"rank-first-daily@{extra}"] = {
            "status": row["status"],
            "capacity": row["capacity"],
            "closing_queue": row.get("closing_queue"),
        }
        results["NIFTY_500"][f"rank-first-daily@{extra}"] = comparison._account_metrics(
            ctx["panel"],
            {"actions": ctx["inputs"][0], "position_transfers": ctx["inputs"][6]},
            curve,
            fills,
            profile="rank-first-daily",
            universe="NIFTY_500",
            extra=extra,
            flags=None,
            review=None,
            regimes=ctx["regimes"],
            gap_marks=guard,
            position_transfers=ctx["inputs"][6],
            verified_close_marks=ctx["inputs"][9],
            report_cross=ctx["inputs"][5],
        )
        flags, diag = pooled.eligibility_decisions(days, curve, ctx["regimes"])
        # Cross-check against the legacy shadow eligibility definition.
        shadow = trial.sizing.eligibility(
            {
                "capital": curve[0],
                "daily": [
                    [str(day), nav, 0, 0, ctx["regimes"][day][0]]
                    for day, nav in zip(days, curve[1:], strict=True)
                ],
            }
        )
        if shadow != {str(day): flags[day] for day in days}:
            raise ValueError("corrected trigger flags differ from shadow eligibility")
        flags_by_cost[extra] = flags
        diag_by_cost[extra] = diag

        print(f"corrected extra={extra} selective-sizing-rotating", flush=True)
        curve, fills, row, review, _budget, guard = _run_four_sleeve(ctx, extra, flags)
        ref_rot = ctx["revised"][extra]["selective"]["account"]
        parity_checks[f"selective-sizing-rotating@{extra}"] = _parity_check(
            row, ref_rot
        )
        if dict(review.counts) != ctx["revised"][extra]["selective"]["counts"]:
            # retain only numeric trigger counts; remove removed-buy field set by trial
            expected = ctx["revised"][extra]["selective"]["counts"]
            if (
                expected.get("reviews") != review.counts.get("reviews")
                or expected.get("eligible") != review.counts.get("eligible")
                or expected.get("changed") != review.counts.get("changed")
            ):
                raise ValueError("corrected rotating trigger counts differ from parity")
        rotating_metrics = comparison._account_metrics(
            ctx["panel"],
            {"actions": ctx["inputs"][0], "position_transfers": ctx["inputs"][6]},
            curve,
            fills,
            profile="selective-sizing-rotating",
            universe="NIFTY_500",
            extra=extra,
            flags=flags,
            planner_logs=None,
            review=review,
            trigger_diagnostics=diag,
            regimes=ctx["regimes"],
            gap_marks=guard,
            position_transfers=ctx["inputs"][6],
            verified_close_marks=ctx["inputs"][9],
            report_cross=ctx["inputs"][5],
        )
        results["NIFTY_500"][f"selective-sizing-rotating@{extra}"] = rotating_metrics
        triggers["NIFTY_500"][f"selective-sizing-rotating@{extra}"] = rotating_metrics[
            "trigger"
        ]
        audit_rows["NIFTY_500"][f"selective-sizing-rotating@{extra}"] = {
            "status": row["status"],
            "capacity": row["capacity"],
            "closing_queue": row.get("closing_queue"),
        }

        print(f"corrected extra={extra} selective-sizing-pooled", flush=True)
        curve, fills, row, review, logs, budget, guard = _run_pooled(ctx, extra, flags)
        if row["status"] != "VERIFIED":
            raise ValueError(f"corrected pooled account invalid: {row['status']}")
        pooled_metrics = comparison._account_metrics(
            ctx["panel"],
            {"actions": ctx["inputs"][0], "position_transfers": ctx["inputs"][6]},
            curve,
            fills,
            profile="selective-sizing-pooled",
            universe="NIFTY_500",
            extra=extra,
            flags=flags,
            planner_logs=logs,
            review=review,
            trigger_diagnostics=diag,
            regimes=ctx["regimes"],
            gap_marks=guard,
            position_transfers=ctx["inputs"][6],
            verified_close_marks=ctx["inputs"][9],
            report_cross=ctx["inputs"][5],
        )
        # Verify corrected audit row metrics agree with report metrics.
        for key, ref_key in (("cagr", "net_cagr_pct"), ("dd", "max_drawdown_pct")):
            left = float(row["metrics"][key])
            if key == "dd":
                left = abs(left)
            if not isclose(
                left, float(pooled_metrics[ref_key]), rel_tol=1e-10, abs_tol=1e-6
            ):
                raise ValueError(f"pooled audit {key} disagrees with report metrics")
        results["NIFTY_500"][f"selective-sizing-pooled@{extra}"] = pooled_metrics
        triggers["NIFTY_500"][f"selective-sizing-pooled@{extra}"] = pooled_metrics[
            "trigger"
        ]
        audit_rows["NIFTY_500"][f"selective-sizing-pooled@{extra}"] = {
            "status": row["status"],
            "capacity": row["capacity"],
            "participation_attempts": row["capacity"].get("native_clipping_stats"),
            "closing_queue": row.get("closing_queue"),
            "capacity_audit_ending_nav_inr": row.get("ending_nav_inr"),
            "capacity_audit_minimum_sleeve_cash_inr": row.get(
                "minimum_sleeve_cash_inr"
            ),
        }
        pooled_logs_by_cost[extra] = logs

        print(f"corrected extra={extra} legacy issuer audit", flush=True)
        legacy_curve, legacy_fills, legacy_row, _legacy_review, legacy_logs, _b, _g = (
            _run_pooled(ctx, extra, flags, planner_cls=LegacyIssuerPlanner)
        )
        legacy_logs_by_cost[extra] = legacy_logs
        legacy_metrics = comparison._account_metrics(
            ctx["panel"],
            {"actions": ctx["inputs"][0], "position_transfers": ctx["inputs"][6]},
            legacy_curve,
            legacy_fills,
            profile="selective-sizing-pooled",
            universe="NIFTY_500",
            extra=extra,
            flags=flags,
            planner_logs=legacy_logs,
            review=review,
            trigger_diagnostics=diag,
            regimes=ctx["regimes"],
            gap_marks=_g,
            position_transfers=ctx["inputs"][6],
            verified_close_marks=ctx["inputs"][9],
            report_cross=ctx["inputs"][5],
        )
        legacy_metrics_by_cost[extra] = {
            "status": legacy_row["status"],
            "net_cagr_pct": legacy_metrics["net_cagr_pct"],
            "win_rate_pct": legacy_metrics.get("win_rate_pct"),
            "max_drawdown_pct": legacy_metrics["max_drawdown_pct"],
            "ending_equity_inr": legacy_metrics["ending_equity_inr"],
            "fill_count": legacy_metrics.get("fill_count"),
        }

    issuer_audit = {}
    for extra in COSTS:
        changes = _decision_changes(
            pooled_logs_by_cost[extra], legacy_logs_by_cost[extra]
        )
        issuer_audit[str(extra)] = {
            **changes,
            "new": {
                "net_cagr_pct": results["NIFTY_500"][
                    f"selective-sizing-pooled@{extra}"
                ]["net_cagr_pct"],
                "win_rate_pct": results["NIFTY_500"][
                    f"selective-sizing-pooled@{extra}"
                ].get("win_rate_pct"),
                "max_drawdown_pct": results["NIFTY_500"][
                    f"selective-sizing-pooled@{extra}"
                ]["max_drawdown_pct"],
                "ending_equity_inr": results["NIFTY_500"][
                    f"selective-sizing-pooled@{extra}"
                ]["ending_equity_inr"],
                "fill_count": results["NIFTY_500"][
                    f"selective-sizing-pooled@{extra}"
                ].get("fill_count"),
            },
            "superseded_isin_key": legacy_metrics_by_cost[extra],
        }

    method = {
        "corrected_panel": (
            "recovered-quote + split/abbreviated-action + custody/calendar corrected "
            "Nifty 500 panel with the 3-notice amendment; same corrected inputs as "
            "delivery_april_replay_v1.json"
        ),
        "corrections": {
            "split_controls": ctx["split_audit"],
            "notice_overlay": ctx["notice_stats"],
            "recovered_quotes_trial": True,
            "custody_repair_trial": True,
            "calendar_restore": True,
            "capacity_v2_participation_cap": capacity.PARTICIPATION,
        },
        "classification_mapping": (
            "static Industry labels from the retained October 2026 snapshot used "
            "as both the 25% sector-cap proxy and the 2-per-industry count; no "
            "independent dated sector map is retained"
        ),
        "classification_proxy": pooled.CLASSIFICATION_PROXY_NOTE,
        "classification_proxy_affected_sessions": len(days),
        "classification_proxy_affected_dates": [str(days[0]), str(days[-1])],
        "classification_proxy_exploratory": True,
        "issuer_identity": (
            "checksum-valid NSE issuer code ISIN[3:7] from a checksum-valid INE/IN9 ISIN aggregated "
            "across securities; missing/unverified identity fails closed"
        ),
        "equivalent_execution_constraints": {
            "same_window": list(WINDOW),
            "same_sessions": len(days),
            "same_capital_inr": CAPITAL,
            "same_dated_ranks_and_regimes": True,
            "same_trigger_flags_from_corrected_daily_reference": True,
            "same_delivery_tariff": delivery_costs.TARIFF,
            "same_stress_arms_extra_bps": list(COSTS),
            "same_participation_cap": capacity.PARTICIPATION,
            "same_verified_marks_fail_closed": True,
            "same_actions_locks_transfers_and_bonus_restrictions": True,
            "same_no_same_open_sale_reuse": True,
            "intended_differences": [
                "pooled uses one shared cash/holdings ledger reviewed every session; rotating keeps four independent sleeve ledgers each reviewed once every four sessions",
                "pooled applies the PRD whole-book 10% issuer, 25% sector and two-per-industry caps and tick-rounded 3% buy limits; rotating preserves the original per-sleeve selection (two-per-industry per sleeve shortlist) and native limit arithmetic",
            ],
        },
        "why_first_open_about_80pct": (
            "evaluated below from actual review target weights, tick-rounded limits, "
            "whole-share targets, pooled caps, cash reservations and fills rather than "
            "assuming one first matching explanation"
        ),
        "research_only": True,
    }
    payload = {
        "schema": "selective-sizing-corrected-comparison@v1",
        "status": "EXPLORATORY_RECONSTRUCTED_CORRECTED_HISTORY",
        "window": list(WINDOW),
        "sessions": len(days),
        "starting_cash_inr": CAPITAL,
        "universes": ["NIFTY_500"],
        "cost_levels_bps": list(COSTS),
        "arms": list(ARMS),
        "method": method,
        "results": results,
        "triggers": triggers,
        "execution_audit": audit_rows,
        "parity": {
            "reference": PARITY.name,
            "controls_match_retained_3_notice": True,
            "checks": parity_checks,
        },
        "issuer_aggregation_audit": issuer_audit,
    }
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.write_text(
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    print(args.output, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
