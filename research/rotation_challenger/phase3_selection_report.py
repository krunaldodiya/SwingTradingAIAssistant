"""CSV and Markdown report writer for Phase 3.1–3.2 diagnostics."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import statistics
import tempfile
from collections import Counter
from collections.abc import Mapping, Sequence
from contextlib import suppress
from datetime import date
from pathlib import Path
from typing import Any

import phase3_backtest as backtest
import phase3_selection_timing as phase3

SCHEMA = "phase3-selection-entry-diagnostics@v1"
PARTIAL_SCHEMA = "phase3-selection-entry-partial@v1"
UNFILLED_FILE = "phase3_unfilled_orders.csv"
MISSED_FILE = "phase3_missed_winners.csv"
TIMING_FILE = "phase3_entry_timing.csv"
SELECTION_FILE = "phase3_selection_evidence.csv"
BACKTEST_FILE = "phase3_backtest_arms.csv"


def _csv_value(value: Any) -> Any:
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return value


def _csv_text(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ""
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(
        {key: _csv_value(value) for key, value in row.items()} for row in rows
    )
    return stream.getvalue()


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_csv_text(rows), encoding="utf-8")


def _atomic_write_all(items: Sequence[tuple[Path, str]]) -> None:
    """Stage every output before replacing any target; clean temps on failure."""
    staged: list[tuple[str, Path]] = []
    try:
        for path, text in items:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(
                prefix=f".{path.name}.", dir=str(path.parent)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
                    stream.write(text)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.chmod(temp_name, 0o644)
            except BaseException:
                with suppress(FileNotFoundError):
                    os.unlink(temp_name)
                raise
            staged.append((temp_name, path))
        for temp_name, path in staged:
            os.replace(temp_name, path)
    except BaseException:
        for temp_name, _path in staged:
            with suppress(FileNotFoundError):
                os.unlink(temp_name)
        raise


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def _finite(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _close(left: Any, right: Any, tolerance: float = 1e-6) -> bool:
    if not _finite(left) or not _finite(right):
        return False
    return abs(float(left) - float(right)) <= tolerance


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _md_cell(value: Any) -> str:
    if isinstance(value, str):
        return value.replace("|", "\\|").replace("\r", " ").replace("\n", " ")
    return _fmt(value)


def _validate_bootstrap(
    bootstrap: Any, *, expected_cagr: float, expected_dd: float, label: str
) -> None:
    _require(isinstance(bootstrap, Mapping), f"{label}: missing bootstrap")
    _require(bootstrap.get("days") == 2961, f"{label}: bootstrap days mismatch")
    _require(
        bootstrap.get("block_sessions") == 20, f"{label}: bootstrap block mismatch"
    )
    _require(bootstrap.get("draws") == 1000, f"{label}: bootstrap draws mismatch")
    _require(bootstrap.get("seed") == 20261226, f"{label}: bootstrap seed mismatch")
    for key, expected in (
        ("cagr_pct", expected_cagr),
        ("max_drawdown_pct", expected_dd),
    ):
        block = bootstrap.get(key)
        _require(isinstance(block, Mapping), f"{label}: missing bootstrap {key}")
        observed = block.get("observed")
        low = block.get("ci95_low")
        high = block.get("ci95_high")
        _require(
            _finite(observed) and _finite(low) and _finite(high),
            f"{label}: non-finite bootstrap {key}",
        )
        _require(float(low) <= float(high), f"{label}: inverted bootstrap {key} CI")
        _require(
            abs(float(observed) - float(expected)) <= 0.01,
            f"{label}: bootstrap observed differs from metrics for {key}",
        )


def _validate_census_summary(summary: Any, label: str) -> None:
    _require(isinstance(summary, Mapping), f"{label}: missing summary")
    keys = {
        "requested_orders",
        "active_requested_orders",
        "censored_end_of_sample_orders",
        "fill_states",
        "shortfall_states",
        "active_shortfall_states",
        "requested_gt_reserved_orders",
        "active_requested_gt_reserved_orders",
        "reserved_unfilled_reasons",
        "shares",
    }
    _require(keys <= set(summary), f"{label}: incomplete census fields")
    states = summary["fill_states"]
    _require(
        isinstance(states, Mapping)
        and set(states)
        == {"filled_full", "partial_filled", "reserved_unfilled", "unfunded"},
        f"{label}: invalid fill_states",
    )
    _require(
        all(
            isinstance(v, int) and not isinstance(v, bool) and v >= 0
            for v in states.values()
        ),
        f"{label}: invalid fill state values",
    )
    _require(
        summary["active_requested_orders"] == sum(states.values()),
        f"{label}: active orders do not equal fill states",
    )
    _require(
        summary["requested_orders"]
        == summary["active_requested_orders"]
        + summary["censored_end_of_sample_orders"],
        f"{label}: requested/active/censored mismatch",
    )
    for field, expected_keys in (
        ("shortfall_states", {"fully_reserved", "partially_reserved", "unfunded"}),
        (
            "active_shortfall_states",
            {"fully_reserved", "partially_reserved", "unfunded"},
        ),
    ):
        block = summary[field]
        _require(
            isinstance(block, Mapping) and set(block) == expected_keys,
            f"{label}: invalid {field}",
        )
        _require(
            all(
                isinstance(v, int) and not isinstance(v, bool) and v >= 0
                for v in block.values()
            ),
            f"{label}: invalid {field} values",
        )
    shortfall = summary["shortfall_states"]
    active_shortfall = summary["active_shortfall_states"]
    _require(
        summary["requested_gt_reserved_orders"]
        == shortfall["partially_reserved"] + shortfall["unfunded"],
        f"{label}: requested>reserved mismatch",
    )
    _require(
        summary["active_requested_gt_reserved_orders"]
        == active_shortfall["partially_reserved"] + active_shortfall["unfunded"],
        f"{label}: active requested>reserved mismatch",
    )
    reasons = summary["reserved_unfilled_reasons"]
    _require(isinstance(reasons, Mapping), f"{label}: invalid reasons")
    _require(
        all(
            isinstance(k, str)
            and isinstance(v, int)
            and not isinstance(v, bool)
            and v >= 0
            for k, v in reasons.items()
        ),
        f"{label}: invalid reason values",
    )
    _require(
        sum(reasons.values()) == states["reserved_unfilled"],
        f"{label}: reason counts do not sum to reserved_unfilled",
    )
    shares = summary["shares"]
    _require(
        isinstance(shares, Mapping)
        and set(shares)
        == {
            "requested",
            "reserved",
            "filled",
            "unfilled",
            "clipped_before_reservation",
        },
        f"{label}: invalid shares",
    )
    _require(
        all(
            isinstance(v, int) and not isinstance(v, bool) and v >= 0
            for v in shares.values()
        ),
        f"{label}: invalid share values",
    )
    _require(
        shares["unfilled"] == shares["requested"] - shares["filled"],
        f"{label}: unfilled shares mismatch",
    )
    _require(
        shares["clipped_before_reservation"]
        == shares["requested"] - shares["reserved"],
        f"{label}: clipped shares mismatch",
    )


def _sum_census_groups(groups: Mapping[str, Any], field: str) -> int:
    return sum(int(block[field]) for block in groups.values())


def _validate_unfilled(
    result: Mapping[str, Any],
    cost: str,
    stock_selection_artifact: Mapping[str, Any],
) -> None:
    summary = result["unfilled_orders"][cost]
    _validate_census_summary(summary, f"unfilled[{cost}]")
    _require(
        summary.get("review_events") == 2961,
        f"unfilled[{cost}]: review count mismatch",
    )
    for dimension in ("by_kind", "by_year", "by_regime"):
        groups = summary.get(dimension)
        _require(
            isinstance(groups, Mapping) and groups,
            f"unfilled[{cost}]: missing {dimension}",
        )
        for value, block in groups.items():
            _validate_census_summary(block, f"unfilled[{cost}].{dimension}[{value}]")
            _require(
                block["requested_orders"]
                == block["active_requested_orders"]
                + block["censored_end_of_sample_orders"],
                f"unfilled[{cost}].{dimension}[{value}]: group mismatch",
            )
        _require(
            sum(block["requested_orders"] for block in groups.values())
            == summary["requested_orders"],
            f"unfilled[{cost}]: {dimension} requested total mismatch",
        )
        _require(
            sum(block["active_requested_orders"] for block in groups.values())
            == summary["active_requested_orders"],
            f"unfilled[{cost}]: {dimension} active total mismatch",
        )
        _require(
            sum(block["censored_end_of_sample_orders"] for block in groups.values())
            == summary["censored_end_of_sample_orders"],
            f"unfilled[{cost}]: {dimension} censored total mismatch",
        )
        for field in (
            "fill_states",
            "shortfall_states",
            "active_shortfall_states",
            "shares",
        ):
            for key in summary[field]:
                _require(
                    sum(block[field][key] for block in groups.values())
                    == summary[field][key],
                    f"unfilled[{cost}]: {dimension} {field}.{key} total mismatch",
                )
        for key in (
            "requested_gt_reserved_orders",
            "active_requested_gt_reserved_orders",
        ):
            _require(
                sum(block[key] for block in groups.values()) == summary[key],
                f"unfilled[{cost}]: {dimension} {key} total mismatch",
            )
    reasons = Counter()
    for block in summary["by_kind"].values():
        reasons.update(block["reserved_unfilled_reasons"])
    _require(
        dict(reasons) == summary["reserved_unfilled_reasons"],
        f"unfilled[{cost}]: reason totals mismatch",
    )
    reconciliation = result["unfilled_order_reconciliation"][cost]
    expected_reconciliation = phase3.reconcile_monthly_counters(
        stock_selection_artifact["result"]["monthly_attribution"][cost]["months"],
        summary,
    )
    _require(
        reconciliation == expected_reconciliation
        and reconciliation.get("passed") is True,
        f"unfilled[{cost}]: monthly reconciliation mismatch",
    )


def _validate_missed_winners(  # noqa: C901 - explicit detail/summary reconciliation
    partial: Mapping[str, Any], result: Mapping[str, Any], cost: str
) -> None:
    missed = result["missed_winners"][cost]
    _require(isinstance(missed, Mapping), f"missed[{cost}]: missing")
    summary = missed.get("summary")
    _require(isinstance(summary, Mapping), f"missed[{cost}]: missing summary")
    details = partial.get("detail_rows", {}).get("missed_winners")
    _require(isinstance(details, list), "partial: missing missed_winners detail rows")
    cost_rows = [row for row in details if row.get("cost_bps") == int(cost)]
    _require(
        all(row.get("cost_bps") in (25, 50) for row in details),
        "missed winners: invalid cost_bps in detail rows",
    )
    expected_categories = {"missed_order", "partial", "no_order"}
    for category in ("missed_order", "partial", "no_order"):
        _require(category in summary, f"missed[{cost}]: missing {category}")
        category_rows = []
        for row in cost_rows:
            _require(
                row.get("category") in expected_categories,
                f"missed[{cost}]: invalid category",
            )
            if row.get("category") != category:
                continue
            _require(
                isinstance(row.get("day"), str)
                and isinstance(row.get("symbol"), str)
                and isinstance(row.get("sleeve"), str)
                and bool(row["sleeve"])
                and isinstance(row.get("regime"), str)
                and bool(row["regime"])
                and isinstance(row.get("kind"), str)
                and row["kind"] in {"new_entry", "addition"}
                and row.get("fill_state")
                in {
                    "filled_full",
                    "partial_filled",
                    "reserved_unfilled",
                    "unfunded",
                    "no_order",
                }
                and row.get("shortfall_state")
                in {
                    "fully_reserved",
                    "partially_reserved",
                    "unfunded",
                    "not_requested",
                }
                and (row.get("reason") is None or isinstance(row.get("reason"), str))
                and isinstance(row.get("requested_qty"), int)
                and isinstance(row.get("reserved_qty"), int)
                and isinstance(row.get("filled_qty"), int),
                f"missed[{cost}]: malformed detail row",
            )
            _require(
                0 <= row["filled_qty"] <= row["reserved_qty"] <= row["requested_qty"],
                f"missed[{cost}]: invalid detail quantities",
            )
            outcomes = row.get("outcomes")
            _require(
                isinstance(outcomes, Mapping) and set(outcomes) == {"5", "10", "20"},
                f"missed[{cost}]: malformed detail outcomes",
            )
            for horizon, outcome in outcomes.items():
                _require(
                    isinstance(outcome, Mapping)
                    and outcome.get("status") in {"observed", "censored", "unknown"}
                    and {"status", "reason", "net_return_pct", "above_limit"}
                    <= set(outcome),
                    f"missed[{cost}]: invalid outcome status at {horizon}",
                )
                if outcome["status"] == "observed":
                    _require(
                        _finite(outcome.get("net_return_pct"))
                        and (
                            outcome.get("above_limit") is None
                            or isinstance(outcome.get("above_limit"), bool)
                        ),
                        f"missed[{cost}]: non-finite observed return",
                    )
                else:
                    _require(
                        outcome.get("net_return_pct") is None
                        and isinstance(outcome.get("reason"), str)
                        and bool(outcome["reason"]),
                        f"missed[{cost}]: unresolved outcome has return",
                    )
            category_rows.append(row)
        for horizon in ("5", "10", "20"):
            recomputed = phase3.summarize_outcome_rows(category_rows, int(horizon))
            _require(
                recomputed == summary[category][horizon],
                f"missed[{cost}]: detail/summary mismatch for {category}@{horizon}",
            )
    missed_kind_rows = [
        row for row in cost_rows if row.get("category") == "missed_order"
    ]
    active_new = missed.get("denominators", {}).get("active_requested_new_entry_orders")
    _require(
        isinstance(active_new, int) and active_new >= 0,
        f"missed[{cost}]: invalid active new-entry denominator",
    )
    _require(
        missed["denominators"].get("missed_new_entry_orders")
        == sum(1 for row in missed_kind_rows if row["kind"] == "new_entry"),
        f"missed[{cost}]: missed new-entry denominator mismatch",
    )
    _require(
        missed["denominators"].get("partial_new_entry_orders")
        == sum(
            1
            for row in cost_rows
            if row["category"] == "partial" and row["kind"] == "new_entry"
        ),
        f"missed[{cost}]: partial new-entry denominator mismatch",
    )
    _require(
        missed["denominators"].get("no_order_new_candidates")
        == sum(1 for row in cost_rows if row["category"] == "no_order"),
        f"missed[{cost}]: no-order denominator mismatch",
    )
    for kind in ("new_entry", "addition"):
        kind_rows = [row for row in missed_kind_rows if row["kind"] == kind]
        for horizon in ("5", "10", "20"):
            recomputed = phase3.summarize_outcome_rows(kind_rows, int(horizon))
            expected = dict(summary["missed_order_by_kind"][kind][horizon])
            share = expected.pop("share_of_active_requested_new_entry_orders_pct", None)
            _require(
                recomputed == expected,
                f"missed[{cost}]: by-kind mismatch for {kind}@{horizon}",
            )
            if kind == "new_entry" and active_new > 0:
                _require(
                    _close(
                        share,
                        100.0 * recomputed["winners"] / active_new,
                        tolerance=1e-9,
                    ),
                    f"missed[{cost}]: winner share mismatch for new_entry@{horizon}",
                )
            else:
                _require(
                    share is None,
                    f"missed[{cost}]: unexpected winner share for {kind}@{horizon}",
                )
    observed_20 = [
        row for row in missed_kind_rows if row["outcomes"]["20"]["status"] == "observed"
    ]
    expected_bootstrap = None
    if observed_20:
        day_values: dict[Any, list[float]] = {}
        for row in observed_20:
            day_values.setdefault(date.fromisoformat(row["day"]), []).append(
                float(row["outcomes"]["20"]["net_return_pct"])
            )
        values = {day: statistics.mean(diffs) for day, diffs in day_values.items()}
        expected_bootstrap = phase3.block_bootstrap_mean(sorted(values), values)
    _require(
        missed.get("bootstrap") == expected_bootstrap,
        f"missed[{cost}]: bootstrap does not match detail rows",
    )


def _validate_selection_missed(
    result: Mapping[str, Any], stock_selection_artifact: Mapping[str, Any]
) -> None:
    evenings = [
        row
        for row in stock_selection_artifact["result"]["evening_records"]
        if row.get("valid", True)
    ]
    expected_rows = sum(
        len(row.get("next_10_eligible_alternatives") or []) for row in evenings
    )
    expected_overlap = sum(
        1
        for row in evenings
        for symbol in (row.get("next_10_eligible_alternatives") or [])
        if str(symbol) in set(row.get("shortlist") or ())
    )
    for cost in ("25", "50"):
        block = result["selection_missed_winners"][cost]
        _require(
            block.get("evenings") == len(evenings),
            f"selection_missed[{cost}]: evenings mismatch",
        )
        _require(
            block.get("overlap_with_final10_rows") == expected_overlap,
            f"selection_missed[{cost}]: overlap mismatch",
        )
        expected_pct = (
            100.0 * expected_overlap / expected_rows if expected_rows else None
        )
        _require(
            (expected_pct is None and block.get("overlap_with_final10_pct") is None)
            or _close(
                block.get("overlap_with_final10_pct"), expected_pct, tolerance=1e-9
            ),
            f"selection_missed[{cost}]: overlap percent mismatch",
        )
        for horizon in ("5", "10", "20"):
            stats = block["summary"][horizon]
            _require(
                stats.get("rows") == expected_rows,
                f"selection_missed[{cost}]: rows mismatch at {horizon}",
            )
            _require(
                stats.get("rows")
                == stats.get("observed", 0)
                + stats.get("censored", 0)
                + stats.get("unknown", 0),
                f"selection_missed[{cost}]: status totals mismatch at {horizon}",
            )
            _require(
                0 <= stats.get("winners", -1) <= stats.get("observed", -1),
                f"selection_missed[{cost}]: winners mismatch at {horizon}",
            )
            _require(
                isinstance(stats.get("distinct_symbols"), int)
                and stats["distinct_symbols"] >= 1,
                f"selection_missed[{cost}]: distinct symbols mismatch",
            )


def _validate_entry_timing(result: Mapping[str, Any]) -> None:
    expected_screen = phase3.timing_screen(result["entry_timing"])
    _require(
        result["timing_screen"] == expected_screen,
        "entry_timing: timing screen summary mismatch",
    )
    for cost in ("25", "50"):
        timing = result["entry_timing"][cost]
        counts = timing["counts"]
        _require(
            counts["baseline_buy_fills"]
            == counts["baseline_new_entry_fills"]
            + counts["baseline_additions_excluded"],
            f"entry_timing[{cost}]: fill count mismatch",
        )
        for horizon in ("5", "10", "20"):
            for arm_name in ("T1", "C1"):
                for scope in ("equal", "common"):
                    block = timing["summary"][horizon][arm_name][scope]
                    arm_block = block["arm"]
                    all_opp = arm_block["all_opportunity"]
                    filled = arm_block["filled"]
                    _require(
                        all_opp["rows"]
                        == filled["rows"]
                        + sum(arm_block["resolved_nonfill_counts"].values()),
                        f"entry_timing[{cost}]: resolved row mismatch",
                    )
                    _require(
                        _close(
                            all_opp["mean_delta_pp"],
                            float(all_opp["mean_return_pct"])
                            - float(all_opp["baseline_mean_return_pct"]),
                        ),
                        f"entry_timing[{cost}]: mean delta mismatch",
                    )
                    _require(
                        _close(
                            all_opp["win_delta_pp"],
                            float(all_opp["win_rate_pct"])
                            - float(all_opp["baseline_win_rate_pct"]),
                        ),
                        f"entry_timing[{cost}]: win delta mismatch",
                    )
    for arm_name, screen in expected_screen.items():
        _require(
            screen["disposition"]
            in {"eligible_for_separate_validation", "rejected_for_this_milestone"},
            f"entry_timing: invalid screen disposition for {arm_name}",
        )
        _require(
            screen["promotion"].startswith("none"),
            "entry_timing: promotion must be none",
        )


def _validate_backtest(
    result: Mapping[str, Any], stock_selection_artifact: Mapping[str, Any]
) -> None:
    retained = stock_selection_artifact["result"]["baseline_replay_metrics"]
    baseline_by_cost = {
        cost: backtest.compact_account_metrics(retained[cost]) for cost in ("25", "50")
    }
    baseline_arm = result["backtest_arms"]["baseline"]
    _require(set(baseline_arm) == {"25", "50"}, "backtest: baseline cost keys mismatch")
    for cost in ("25", "50"):
        block = baseline_arm[cost]
        _require(
            block["metrics"] == baseline_by_cost[cost],
            f"backtest: baseline metrics mismatch at {cost}",
        )
        _require(
            block["annual_thresholds"]
            == backtest.annual_thresholds(retained[cost]["annual_return_pct"]),
            f"backtest: baseline annual thresholds mismatch at {cost}",
        )
        _validate_bootstrap(
            block["bootstrap"],
            expected_cagr=baseline_by_cost[cost]["net_cagr_pct"],
            expected_dd=baseline_by_cost[cost]["max_drawdown_pct"],
            label=f"backtest baseline {cost}",
        )
    arms = result["backtest_arms"]["arms"]
    _require(
        set(arms) == set(backtest.ARM_NAMES),
        "backtest: full-account arm names mismatch",
    )
    for arm_name in backtest.ARM_NAMES:
        arm_block = arms[arm_name]
        _require(
            isinstance(arm_block.get("block_stats"), Mapping)
            and set(arm_block["block_stats"])
            == {"blocked_dates", "blocked_symbol_days"}
            and all(
                isinstance(value, int) and not isinstance(value, bool) and value >= 0
                for value in arm_block["block_stats"].values()
            ),
            f"backtest {arm_name}: invalid block_stats",
        )
        _require(
            set(arm_block.get("costs", {})) == {"25", "50"},
            f"backtest {arm_name}: cost keys mismatch",
        )
        blocked: dict[str, str] = {}
        metrics_by_cost: dict[str, Mapping[str, Any]] = {}
        for cost in ("25", "50"):
            cost_block = arm_block["costs"][cost]
            status = cost_block.get("status")
            if status == "BLOCKED":
                reason = cost_block.get("reason")
                _require(
                    isinstance(reason, str) and bool(reason.strip()),
                    f"backtest {arm_name}[{cost}]: missing blocked reason",
                )
                blocked[cost] = reason
                continue
            _require(
                status == "COMPLETE",
                f"backtest {arm_name}[{cost}]: invalid status",
            )
            _require(
                cost_block.get("cost_bps") == int(cost),
                f"backtest {arm_name}[{cost}]: cost mismatch",
            )
            _require(
                cost_block.get("baseline_metrics") == baseline_by_cost[cost],
                f"backtest {arm_name}[{cost}]: baseline metrics mismatch",
            )
            _require(
                cost_block.get("baseline_annual_thresholds")
                == backtest.annual_thresholds(retained[cost]["annual_return_pct"]),
                f"backtest {arm_name}[{cost}]: baseline thresholds mismatch",
            )
            metrics = cost_block["metrics"]
            _require(
                set(metrics) == set(baseline_by_cost[cost]),
                f"backtest {arm_name}[{cost}]: metric keys mismatch",
            )
            for key in (
                "net_cagr_pct",
                "win_rate_pct",
                "max_drawdown_pct",
                "ending_equity_inr",
            ):
                _require(
                    _finite(metrics.get(key)),
                    f"backtest {arm_name}[{cost}]: non-finite {key}",
                )
            _require(
                0.0 <= float(metrics["win_rate_pct"]) <= 100.0
                and 0.0 <= float(metrics["max_drawdown_pct"]) <= 100.0
                and float(metrics["ending_equity_inr"]) > 0.0,
                f"backtest {arm_name}[{cost}]: out-of-range metric",
            )
            _require(
                _is_sha256(metrics.get("nav_sha256"))
                and _is_sha256(metrics.get("fills_sha256")),
                f"backtest {arm_name}[{cost}]: invalid hashes",
            )
            _require(
                cost_block.get("annual_thresholds")
                == backtest.annual_thresholds(metrics["annual_return_pct"]),
                f"backtest {arm_name}[{cost}]: annual thresholds mismatch",
            )
            _validate_bootstrap(
                cost_block["bootstrap"],
                expected_cagr=metrics["net_cagr_pct"],
                expected_dd=metrics["max_drawdown_pct"],
                label=f"backtest {arm_name} {cost}",
            )
            metrics_by_cost[cost] = metrics
        expected_summary = backtest.gate_summary(
            {
                cost: {
                    "net_cagr_pct": baseline_by_cost[cost]["net_cagr_pct"],
                    "win_rate_pct": baseline_by_cost[cost]["win_rate_pct"],
                    "max_drawdown_pct": baseline_by_cost[cost]["max_drawdown_pct"],
                }
                for cost in ("25", "50")
            },
            metrics_by_cost,
            blocked_reasons=blocked,
        )
        _require(
            arm_block.get("summary") == expected_summary,
            f"backtest {arm_name}: summary/gates mismatch",
        )


def validate_partial(
    partial: Any,
    *,
    stock_selection_artifact: Mapping[str, Any],
    rotation_evidence: Mapping[str, Any],
    expected_source_fingerprints: Mapping[str, str],
    stock_selection_evidence_file: str,
    stock_selection_evidence_sha256: str,
) -> None:
    """Internal publication validation for the in-process computed result.

    No untrusted partial-input render CLI exists: only ``run`` passes this
    computed result after executing the frozen replay. Checks anchor retained
    evidence, baselines, detail aggregates and output hashes before staging.
    """
    _require(isinstance(partial, Mapping), "invalid Phase 3 partial payload")
    _require(partial.get("schema") == PARTIAL_SCHEMA, "invalid Phase 3 partial schema")
    _require(
        partial.get("source_fingerprints") == dict(expected_source_fingerprints),
        "Phase 3 partial source fingerprints differ from current files",
    )
    _require(isinstance(stock_selection_evidence_file, str), "invalid evidence file")
    _require(
        _is_sha256(stock_selection_evidence_sha256),
        "invalid retained stock-selection evidence SHA-256",
    )
    expected_meta = {
        "file": stock_selection_evidence_file,
        "sha256": stock_selection_evidence_sha256,
        "schema": stock_selection_artifact.get("schema"),
    }
    _require(
        partial.get("stock_selection_evidence") == expected_meta,
        "partial stock-selection evidence metadata does not match retained file",
    )
    result = partial.get("result")
    _require(isinstance(result, Mapping), "missing Phase 3 partial result")
    try:
        json.dumps(result, allow_nan=False)
        json.dumps(partial.get("detail_rows"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("non-finite or non-serializable Phase 3 result") from exc
    selection = phase3.selection_evidence(stock_selection_artifact)
    _require(
        result.get("selection_evidence") == selection,
        "partial selection evidence does not match retained #568 artifact",
    )
    stock_result = stock_selection_artifact.get("result", {})
    rotation_panel = (
        rotation_evidence.get("panels", {}).get("corrected_nifty500", {})
        if isinstance(rotation_evidence, Mapping)
        else {}
    )
    _require(
        result.get("panel_kind") == "corrected"
        and result.get("universe") == "NIFTY_500"
        and result.get("sessions") == 2961,
        "invalid Phase 3 partial panel identity",
    )
    for key in ("context_sha256", "data_content_sha256"):
        value = result.get(key)
        _require(
            _is_sha256(value)
            and value == stock_result.get(key)
            and value == rotation_panel.get(key),
            f"Phase 3 partial {key} does not match retained evidence",
        )
    _require(
        set(result.get("baseline_checks", {})) == {"25", "50"},
        "partial baseline checks missing",
    )
    retained = stock_result.get("baseline_replay_metrics", {})
    for cost in ("25", "50"):
        check = result["baseline_checks"][cost]
        retained_baseline = retained[cost]
        _require(
            check.get("nav_sha256") == retained_baseline.get("nav_sha256")
            and check.get("fills_sha256") == retained_baseline.get("fills_sha256")
            and check.get("nav_sha256_matches_retained") is True
            and check.get("fills_sha256_matches_retained") is True
            and check.get("ending_equity_matches_retained") is True
            and isinstance(check.get("fill_count"), int)
            and check.get("fill_count") > 0
            and check.get("review_event_count") == 2961
            and _close(
                check.get("ending_equity_inr"),
                retained_baseline.get("ending_equity_inr"),
                tolerance=0.01,
            ),
            f"partial baseline hash/equity check mismatch at {cost}",
        )
    _validate_backtest(result, stock_selection_artifact)
    _require(
        set(result.get("unfilled_orders", {})) == {"25", "50"}
        and set(result.get("unfilled_order_reconciliation", {})) == {"25", "50"},
        "partial unfilled order evidence missing",
    )
    for cost in ("25", "50"):
        _validate_unfilled(result, cost, stock_selection_artifact)
        _validate_missed_winners(partial, result, cost)
    _validate_selection_missed(result, stock_selection_artifact)
    _validate_entry_timing(result)
    _require(
        set(result.get("missed_winners", {})) == {"25", "50"}
        and set(result.get("selection_missed_winners", {})) == {"25", "50"}
        and set(result.get("entry_timing", {})) == {"25", "50"}
        and set(result.get("timing_screen", {})) == {"T1", "C1"},
        "partial diagnostic sections incomplete",
    )


def _emit_unfilled_row(
    rows: list[dict[str, Any]],
    cost: str,
    dimension: str,
    value: str | None,
    block: dict[str, Any],
) -> None:
    states = block["fill_states"]
    shortfall = block["shortfall_states"]
    active_shortfall = block["active_shortfall_states"]
    shares = block["shares"]
    rows.append(
        {
            "cost_bps": int(cost),
            "dimension": dimension,
            "value": value,
            "requested_orders": block.get("requested_orders"),
            "active_requested_orders": block.get("active_requested_orders"),
            "censored_end_of_sample_orders": block.get("censored_end_of_sample_orders"),
            "filled_full": states.get("filled_full"),
            "partial_filled": states.get("partial_filled"),
            "reserved_unfilled": states.get("reserved_unfilled"),
            "unfunded": states.get("unfunded"),
            "fully_reserved": shortfall.get("fully_reserved"),
            "partially_reserved": shortfall.get("partially_reserved"),
            "unfunded_shortfall": shortfall.get("unfunded"),
            "requested_gt_reserved": block.get("requested_gt_reserved_orders"),
            "active_fully_reserved": active_shortfall.get("fully_reserved"),
            "active_partially_reserved": active_shortfall.get("partially_reserved"),
            "active_unfunded": active_shortfall.get("unfunded"),
            "active_requested_gt_reserved": block.get(
                "active_requested_gt_reserved_orders"
            ),
            "requested_shares": shares.get("requested"),
            "reserved_shares": shares.get("reserved"),
            "filled_shares": shares.get("filled"),
            "unfilled_shares": shares.get("unfilled"),
            "clipped_before_reservation_shares": shares.get(
                "clipped_before_reservation"
            ),
            "reserved_unfilled_reasons": block.get("reserved_unfilled_reasons"),
        }
    )


def unfilled_csv_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for cost in ("25", "50"):
        summary = result["unfilled_orders"][cost]
        _emit_unfilled_row(rows, cost, "overall", "all", summary)
        for dimension in ("by_kind", "by_year", "by_regime"):
            for value in sorted(summary.get(dimension, {})):
                _emit_unfilled_row(
                    rows, cost, dimension, value, summary[dimension][value]
                )
    return rows


def missed_csv_rows(detail_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in detail_rows:
        outcomes = row["outcomes"]
        flat = {
            key: row.get(key)
            for key in (
                "cost_bps",
                "category",
                "day",
                "sleeve",
                "symbol",
                "kind",
                "regime",
                "requested_qty",
                "reserved_qty",
                "filled_qty",
                "fill_state",
                "shortfall_state",
                "reason",
            )
        }
        for horizon in ("5", "10", "20"):
            outcome = outcomes[horizon]
            flat[f"outcome_{horizon}_status"] = outcome["status"]
            flat[f"outcome_{horizon}_reason"] = outcome["reason"]
            flat[f"outcome_{horizon}_net_return_pct"] = outcome["net_return_pct"]
            flat[f"outcome_{horizon}_above_limit"] = outcome.get("above_limit")
        rows.append(flat)
    return rows


def timing_csv_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for cost in ("25", "50"):
        timing = result["entry_timing"][cost]
        for horizon in ("5", "10", "20"):
            horizon_block = timing["summary"][horizon]
            for arm in ("T1", "C1"):
                for scope in ("equal", "common"):
                    block = horizon_block[arm][scope]
                    arm_block = block["arm"]
                    for metric_name in ("all_opportunity", "filled"):
                        metric = arm_block[metric_name]
                        rows.append(
                            {
                                "cost_bps": int(cost),
                                "horizon_sessions": int(horizon),
                                "arm": arm,
                                "exit_scope": scope,
                                "metric": metric_name,
                                "opportunities": block["opportunities"],
                                "rows": metric.get("rows"),
                                "mean_return_pct": metric.get("mean_return_pct"),
                                "median_return_pct": metric.get("median_return_pct"),
                                "win_rate_pct": metric.get("win_rate_pct"),
                                "baseline_rows": metric.get("baseline_rows"),
                                "baseline_mean_return_pct": metric.get(
                                    "baseline_mean_return_pct"
                                ),
                                "baseline_win_rate_pct": metric.get(
                                    "baseline_win_rate_pct"
                                ),
                                "mean_delta_pp": metric.get("mean_delta_pp"),
                                "win_delta_pp": metric.get("win_delta_pp"),
                                "resolved_nonfill_counts": arm_block[
                                    "resolved_nonfill_counts"
                                ],
                                "unknown_counts": arm_block["unknown_counts"],
                                "censored_counts": arm_block["censored_counts"],
                                "non_overlapping": arm_block.get("non_overlapping"),
                                "bootstrap": arm_block.get("bootstrap"),
                            }
                        )
    return rows


def backtest_csv_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    arms = result["backtest_arms"]
    for cost in ("25", "50"):
        base = arms["baseline"][cost]
        base_metrics = base["metrics"]
        rows.append(
            {
                "arm": "BASELINE_R4",
                "cost_bps": int(cost),
                "ending_equity_inr": base_metrics.get("ending_equity_inr"),
                "net_cagr_pct": base_metrics.get("net_cagr_pct"),
                "win_rate_pct": base_metrics.get("win_rate_pct"),
                "max_drawdown_pct": base_metrics.get("max_drawdown_pct"),
                "drawdown_peak": base_metrics.get("drawdown_peak"),
                "drawdown_trough": base_metrics.get("drawdown_trough"),
                "drawdown_recovery": base_metrics.get("drawdown_recovery"),
                "drawdown_peak_to_recovery_sessions": base_metrics.get(
                    "drawdown_peak_to_recovery_sessions"
                ),
                "mean_exposure_pct": base_metrics.get("mean_exposure_pct"),
                "median_exposure_pct": base_metrics.get("median_exposure_pct"),
                "sessions_95_100_pct": base_metrics.get("sessions_95_100_pct"),
                "fees_inr": base_metrics.get("fees_inr"),
                "turnover_inr": base_metrics.get("turnover_inr"),
                "closed_round_trips": base_metrics.get("closed_round_trips"),
                "sharpe_ratio_rf0": base_metrics.get("sharpe_ratio_rf0"),
                "annual_thresholds": base["annual_thresholds"],
                "bootstrap": base["bootstrap"],
                "deltas": None,
                "gates": None,
                "summary": None,
            }
        )
    for arm in sorted(arms["arms"]):
        arm_block = arms["arms"][arm]
        for cost in ("25", "50"):
            cost_block = arm_block.get("costs", {}).get(cost, {})
            summary = arm_block["summary"]
            if cost_block.get("status") == "BLOCKED":
                rows.append(
                    {
                        "arm": arm,
                        "cost_bps": int(cost),
                        "status": "BLOCKED",
                        "reason": cost_block.get("reason"),
                        "deltas": None,
                        "gates": None,
                        "summary": {
                            "block_stats": arm_block["block_stats"],
                            "disposition": summary["disposition"],
                            "continuation_candidate": summary["continuation_candidate"],
                            "failed_gates": summary["failed_gates"],
                        },
                    }
                )
                continue
            metrics = cost_block["metrics"]
            cost_gates = summary["per_cost"][cost]
            rows.append(
                {
                    "arm": arm,
                    "cost_bps": int(cost),
                    "status": "COMPLETE",
                    "ending_equity_inr": metrics.get("ending_equity_inr"),
                    "net_cagr_pct": metrics.get("net_cagr_pct"),
                    "win_rate_pct": metrics.get("win_rate_pct"),
                    "max_drawdown_pct": metrics.get("max_drawdown_pct"),
                    "drawdown_peak": metrics.get("drawdown_peak"),
                    "drawdown_trough": metrics.get("drawdown_trough"),
                    "drawdown_recovery": metrics.get("drawdown_recovery"),
                    "drawdown_peak_to_recovery_sessions": metrics.get(
                        "drawdown_peak_to_recovery_sessions"
                    ),
                    "mean_exposure_pct": metrics.get("mean_exposure_pct"),
                    "median_exposure_pct": metrics.get("median_exposure_pct"),
                    "sessions_95_100_pct": metrics.get("sessions_95_100_pct"),
                    "fees_inr": metrics.get("fees_inr"),
                    "turnover_inr": metrics.get("turnover_inr"),
                    "closed_round_trips": metrics.get("closed_round_trips"),
                    "sharpe_ratio_rf0": metrics.get("sharpe_ratio_rf0"),
                    "annual_thresholds": cost_block["annual_thresholds"],
                    "bootstrap": cost_block["bootstrap"],
                    "deltas": {
                        "net_cagr_delta_pp": cost_gates["net_cagr_delta_pp"],
                        "win_rate_delta_pp": cost_gates["win_rate_delta_pp"],
                        "drawdown_improvement_pp": cost_gates[
                            "drawdown_improvement_pp"
                        ],
                    },
                    "gates": cost_gates,
                    "summary": {
                        "block_stats": arm_block["block_stats"],
                        "disposition": summary["disposition"],
                        "continuation_candidate": summary["continuation_candidate"],
                        "failed_gates": summary["failed_gates"],
                    },
                }
            )
    return rows


def selection_csv_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    selection = result["selection_evidence"]
    for group, costs in selection.get("cohorts", {}).items():
        for cost, horizons in costs.items():
            for horizon, stats in horizons.items():
                rows.append(
                    {
                        "section": "cohort",
                        "key": f"{group}@{cost}bps@{horizon}s",
                        "detail": stats,
                    }
                )
    for key, costs in (selection.get("matched_final_minus_next") or {}).items():
        rows.append(
            {"section": "matched_final_minus_next", "key": key, "detail": costs}
        )
    for arm, data in (selection.get("arms") or {}).items():
        rows.append({"section": "scanner_arm", "key": arm, "detail": data})
    for cost, block in result["selection_missed_winners"].items():
        for horizon, stats in block["summary"].items():
            rows.append(
                {
                    "section": "selection_missed_winners",
                    "key": f"{cost}bps@{horizon}s",
                    "detail": stats,
                }
            )
    return rows


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        return f"{value:,.{digits}f}"
    return str(value)


def _markdown_text(evidence: dict[str, Any]) -> str:  # noqa: C901 - report tables
    result = evidence["result"]
    selection = result["selection_evidence"]
    lines: list[str] = []
    add = lines.append
    add("# Phase 3.1–3.2 selection, entry timing and unfilled-order diagnostics")
    add("")
    add(
        "**Status: exploratory reconstructed history diagnostic only (26 December "
        "2026 IST). No promotion, default switch, scheduled paper, broker or live "
        "change; no baseline or strategy change.**"
    )
    add("")
    add(
        "Window 2015-01-01–2026-12-14 (2,961 sessions, corrected Nifty 500, "
        "Rotation-4 Selective Sizing, ₹10,00,000, 25/50 bps; partial 2026 isolated)."
    )
    add("")
    add("## Baseline and retained #568 selection evidence")
    add("")
    add("| Cost bps | Net CAGR % | Win rate % | Max DD % | Parity |")
    add("|---:|---:|---:|---:|---|")
    for cost in ("25", "50"):
        metrics = (selection.get("baseline_metrics") or {}).get(cost, {})
        parity = (selection.get("baseline_parity") or {}).get(cost, {})
        add(
            f"| {cost} | {_fmt(metrics.get('net_cagr_pct'))} | "
            f"{_fmt(metrics.get('win_rate_pct'))} | "
            f"{_fmt(metrics.get('max_drawdown_pct'))} | "
            f"{_fmt(bool(parity.get('passed')))} |"
        )
    add("")
    add("| Cohort | Cost bps | H | Obs | Evenings | Mean net % | Win % |")
    add("|---|---:|---:|---:|---:|---:|---:|")
    for group in ("final_shortlist", "next_10_eligible_alternatives"):
        for cost in ("25", "50"):
            for horizon in ("5", "10", "20"):
                stats = (
                    selection.get("cohorts", {})
                    .get(group, {})
                    .get(cost, {})
                    .get(horizon)
                )
                if not stats:
                    continue
                add(
                    f"| {group} | {cost} | {horizon} | "
                    f"{_fmt(stats.get('observations'))} | "
                    f"{_fmt(stats.get('evenings'))} | "
                    f"{_fmt(stats.get('mean_return_pct'))} | "
                    f"{_fmt(stats.get('win_rate_pct'))} |"
                )
    add("")
    add("Matched final minus next-10 (carried from #568):")
    add("")
    add(
        "| Cost bps | H | Evening-weighted pp | Cell-equal pp | Cells ahead | Cell-days ahead |"
    )
    add("|---:|---:|---:|---:|---:|---:|")
    matched = selection.get("matched_final_minus_next") or {}
    for cost in ("25", "50"):
        for horizon in ("5", "10", "20"):
            row = (matched.get(cost) or {}).get(horizon) or {}
            if not row:
                continue
            add(
                f"| {cost} | {horizon} | "
                f"{_fmt(row.get('mean_final_minus_next_pp'))} | "
                f"{_fmt(row.get('cell_equal_weight_mean_final_minus_next_pp'))} | "
                f"{_fmt(row.get('cells_final_ahead'))}/"
                f"{_fmt(row.get('matched_distinct_cells'))} | "
                f"{_fmt(row.get('cell_days_final_ahead'))}/"
                f"{_fmt(row.get('matched_cell_days'))} |"
            )
    add("")
    add(
        "Carried #568 scanner arms (all failed the predeclared screen and account gates):"
    )
    add("")
    add("| Arm | Discarded trips 25 | Discard net P&L ₹ | Signal-only 25 CAGR/Win/DD |")
    add("|---|---:|---:|---|")
    for arm, data in sorted((selection.get("arms") or {}).items()):
        discard = data.get("discard_25") or {}
        accounts = data.get("accounts") or {}
        signal = (accounts.get("25") or {}).get("signal_only") or {}
        add(
            f"| {arm} | {_fmt(discard.get('discarded_trips'))} | "
            f"{_fmt(discard.get('discarded_net_pnl_inr'))} | "
            f"{_fmt(signal.get('net_cagr_pct'))} / "
            f"{_fmt(signal.get('win_rate_pct'))} / "
            f"{_fmt(signal.get('max_drawdown_pct'))} |"
        )
    add("")
    add("## Unfilled purchase orders")
    add("")
    add(
        "Disjoint fill states exclude end-of-sample reviews; `unfunded` means "
        "`reserved=0`; `shortfall` counts `requested > reserved` separately."
    )
    add("")
    for cost in ("25", "50"):
        summary = result["unfilled_orders"][cost]
        add(f"### Cost {cost} bps")
        add("")
        add(
            f"- Reviews: {_fmt(summary['review_events'])}; requested orders active: "
            f"{_fmt(summary['active_requested_orders'])}; censored end-of-sample: "
            f"{_fmt(summary['censored_end_of_sample_orders'])}; "
            f"requested > reserved: {_fmt(summary['requested_gt_reserved_orders'])}"
        )
        add(
            f"- Fill states: filled_full={_fmt(summary['fill_states']['filled_full'])}, "
            f"partial_filled={_fmt(summary['fill_states']['partial_filled'])}, "
            f"reserved_unfilled={_fmt(summary['fill_states']['reserved_unfilled'])}, "
            f"unfunded={_fmt(summary['fill_states']['unfunded'])}"
        )
        add(
            f"- Shortfall states: fully_reserved="
            f"{_fmt(summary['shortfall_states']['fully_reserved'])}, "
            f"partially_reserved={_fmt(summary['shortfall_states']['partially_reserved'])}, "
            f"unfunded={_fmt(summary['shortfall_states']['unfunded'])}"
        )
        add(
            f"- Shares: requested={_fmt(summary['shares']['requested'])}, "
            f"reserved={_fmt(summary['shares']['reserved'])}, "
            f"filled={_fmt(summary['shares']['filled'])}, "
            f"unfilled={_fmt(summary['shares']['unfilled'])}, "
            f"clipped_before_reservation="
            f"{_fmt(summary['shares']['clipped_before_reservation'])}"
        )
        add(
            f"- Reserved-unfilled reasons: "
            f"{json.dumps(summary['reserved_unfilled_reasons'], sort_keys=True)}"
        )
        add("")
        add(
            "| Kind | Requested | Active | Filled full | Partial | Reserved unfilled | Unfunded |"
        )
        add("|---|---:|---:|---:|---:|---:|---:|")
        for kind in ("new_entry", "addition"):
            block = summary["by_kind"].get(kind, {})
            states = block.get("fill_states", {})
            add(
                f"| {kind} | {_fmt(block.get('requested_orders'))} | "
                f"{_fmt(block.get('active_requested_orders'))} | "
                f"{_fmt(states.get('filled_full'))} | "
                f"{_fmt(states.get('partial_filled'))} | "
                f"{_fmt(states.get('reserved_unfilled'))} | "
                f"{_fmt(states.get('unfunded'))} |"
            )
        add("")
    add("## Full-account Phase 3 backtest arms (primary)")
    add("")
    add(
        "Frozen corrected Nifty 500 Rotation-4 Selective Sizing account with only "
        "the pre-registered next-open purchase pause applied (existing engine and "
        "all other rules unchanged). Metrics are full-account net results at "
        "25/50 bps; bootstrap intervals are deterministic circular 20-session "
        "block resamples (1,000 draws, seed 20261226) on the replay curve."
    )
    add("")
    arms = result["backtest_arms"]
    add(
        "| Arm | Cost | Net CAGR % | Win % | Max DD % | Peak-Recovery sessions | Mean exp % | Fees ₹ | Turnover ₹ | Closed trips | Positive years | CAGR delta pp | Win delta pp | DD improvement pp | Bootstrap CAGR 95% | Bootstrap DD 95% | Status |"
    )
    add(
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|"
    )
    for cost in ("25", "50"):
        base = arms["baseline"][cost]
        metrics = base["metrics"]
        thresholds = base["annual_thresholds"]
        boot = base["bootstrap"]
        add(
            f"| BASELINE_R4 | {cost} | {_fmt(metrics.get('net_cagr_pct'))} | "
            f"{_fmt(metrics.get('win_rate_pct'))} | "
            f"{_fmt(metrics.get('max_drawdown_pct'))} | "
            f"{_fmt(metrics.get('drawdown_peak_to_recovery_sessions'))} | "
            f"{_fmt(metrics.get('mean_exposure_pct'))} | "
            f"{_fmt(metrics.get('fees_inr'))} | "
            f"{_fmt(metrics.get('turnover_inr'))} | "
            f"{_fmt(metrics.get('closed_round_trips'))} | "
            f"{_fmt(thresholds.get('positive_years'))}/"
            f"{_fmt(thresholds.get('complete_year_count'))} | - | - | - | "
            f"[{_fmt(boot['cagr_pct']['ci95_low'])}, "
            f"{_fmt(boot['cagr_pct']['ci95_high'])}] | "
            f"[{_fmt(boot['max_drawdown_pct']['ci95_low'])}, "
            f"{_fmt(boot['max_drawdown_pct']['ci95_high'])}] | baseline |"
        )
    for arm in sorted(arms["arms"]):
        arm_block = arms["arms"][arm]
        summary = arm_block["summary"]
        for cost in ("25", "50"):
            cost_block = arm_block["costs"].get(cost, {})
            if cost_block.get("status") == "BLOCKED":
                reason = _md_cell(cost_block.get("reason"))
                add(
                    f"| {arm} | {cost} | BLOCKED: {reason} | - | - | - | - | - | - | - | - | - | - | - | - | - | {_md_cell(summary['disposition'])} |"
                )
                continue
            metrics = cost_block["metrics"]
            thresholds = cost_block["annual_thresholds"]
            boot = cost_block["bootstrap"]
            gates = summary["per_cost"][cost]
            add(
                f"| {arm} | {cost} | {_fmt(metrics.get('net_cagr_pct'))} | "
                f"{_fmt(metrics.get('win_rate_pct'))} | "
                f"{_fmt(metrics.get('max_drawdown_pct'))} | "
                f"{_fmt(metrics.get('drawdown_peak_to_recovery_sessions'))} | "
                f"{_fmt(metrics.get('mean_exposure_pct'))} | "
                f"{_fmt(metrics.get('fees_inr'))} | "
                f"{_fmt(metrics.get('turnover_inr'))} | "
                f"{_fmt(metrics.get('closed_round_trips'))} | "
                f"{_fmt(thresholds.get('positive_years'))}/"
                f"{_fmt(thresholds.get('complete_year_count'))} | "
                f"{_fmt(gates['net_cagr_delta_pp'])} | "
                f"{_fmt(gates['win_rate_delta_pp'])} | "
                f"{_fmt(gates['drawdown_improvement_pp'])} | "
                f"[{_fmt(boot['cagr_pct']['ci95_low'])}, "
                f"{_fmt(boot['cagr_pct']['ci95_high'])}] | "
                f"[{_fmt(boot['max_drawdown_pct']['ci95_low'])}, "
                f"{_fmt(boot['max_drawdown_pct']['ci95_high'])}] | "
                f"{summary['disposition']} |"
            )
    add("")
    add("Arm dispositions and failed predeclared gates:")
    add("")
    for arm in sorted(arms["arms"]):
        arm_block = arms["arms"][arm]
        summary = arm_block["summary"]
        add(
            f"- **{arm}**: `{summary['disposition']}`; blocked dates="
            f"{_fmt(arm_block['block_stats']['blocked_dates'])}, blocked symbol-days="
            f"{_fmt(arm_block['block_stats']['blocked_symbol_days'])}; failed gates="
            f"{json.dumps(summary['failed_gates'])}; promotion="
            f"{summary['promotion']}."
        )
    add("")
    add("Complete-year threshold counts (2015–2025; partial 2026 isolated):")
    add("")
    add("| Arm | Cost | Positive | ≥1% | ≥2% | ≥5% | Worst year % | Best year % |")
    add("|---|---:|---:|---:|---:|---:|---:|---:|")
    for cost in ("25", "50"):
        base = arms["baseline"][cost]
        thresholds = base["annual_thresholds"]
        add(
            f"| BASELINE_R4 | {cost} | {_fmt(thresholds['positive_years'])} | "
            f"{_fmt(thresholds['years_ge_1pct'])} | {_fmt(thresholds['years_ge_2pct'])} | "
            f"{_fmt(thresholds['years_ge_5pct'])} | "
            f"{_fmt(thresholds['worst_complete_year_pct'])} | "
            f"{_fmt(thresholds['best_complete_year_pct'])} |"
        )
    for arm in sorted(arms["arms"]):
        for cost in ("25", "50"):
            arm_block = arms["arms"][arm]
            cost_block = arm_block["costs"].get(cost, {})
            if cost_block.get("status") == "BLOCKED":
                continue
            thresholds = cost_block["annual_thresholds"]
            add(
                f"| {arm} | {cost} | {_fmt(thresholds['positive_years'])} | "
                f"{_fmt(thresholds['years_ge_1pct'])} | {_fmt(thresholds['years_ge_2pct'])} | "
                f"{_fmt(thresholds['years_ge_5pct'])} | "
                f"{_fmt(thresholds['worst_complete_year_pct'])} | "
                f"{_fmt(thresholds['best_complete_year_pct'])} |"
            )
    add("")
    add("## Missed winners")
    add("")
    add(
        "Execution-missed winner = active selected purchase order with filled=0 "
        "and observed positive 20-session normalized forward net return; partial "
        "orders and no-order new candidates are separate categories. No rupee NAV "
        "impact is claimed."
    )
    add("")
    add(
        "| Cost bps | Category | H | Rows | Observed | Winners | Win % | Mean net % | Median net % | Censored | Unknown |"
    )
    add("|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for cost in ("25", "50"):
        missed = result["missed_winners"][cost]
        for category in ("missed_order", "partial", "no_order"):
            for horizon in ("5", "10", "20"):
                stats = missed["summary"][category][horizon]
                add(
                    f"| {cost} | {category} | {horizon} | {_fmt(stats['rows'])} | "
                    f"{_fmt(stats['observed'])} | {_fmt(stats['winners'])} | "
                    f"{_fmt(stats['win_rate_pct'])} | "
                    f"{_fmt(stats['mean_return_pct'])} | "
                    f"{_fmt(stats['median_return_pct'])} | "
                    f"{_fmt(stats['censored'])} | {_fmt(stats['unknown'])} |"
                )
        denom = missed["denominators"]
        add(
            f"| {cost} | denominators | - | active new-entry requested="
            f"{_fmt(denom['active_requested_new_entry_orders'])}; missed new-entry="
            f"{_fmt(denom['missed_new_entry_orders'])}; partial="
            f"{_fmt(denom['partial_new_entry_orders'])}; no-order="
            f"{_fmt(denom['no_order_new_candidates'])} | | | | | | | |"
        )
    add("")
    add("Selection-missed next-10 alternatives (not unfilled orders):")
    add("")
    add(
        "| Cost bps | H | Rows | Observed | Winners | Win % | Mean net % | Median net % | Distinct symbols |"
    )
    add("|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for cost in ("25", "50"):
        selection_missed = result["selection_missed_winners"][cost]["summary"]
        for horizon in ("5", "10", "20"):
            stats = selection_missed[horizon]
            add(
                f"| {cost} | {horizon} | {_fmt(stats['rows'])} | "
                f"{_fmt(stats['observed'])} | {_fmt(stats['winners'])} | "
                f"{_fmt(stats['win_rate_pct'])} | "
                f"{_fmt(stats['mean_return_pct'])} | "
                f"{_fmt(stats['median_return_pct'])} | "
                f"{_fmt(stats['distinct_symbols'])} |"
            )
    add("")
    add(
        "Selection-missed next-10 rows are disjoint from the same-evening final-10 "
        "shortlist by construction (overlap rows: "
        f"{_fmt(result['selection_missed_winners']['25']['overlap_with_final10_rows'])}); "
        "they are not unfilled orders."
    )
    add("")
    add("## Entry timing and confirmation matched-order tests")
    add("")
    add(
        "Identical baseline R4 new-entry fills; T1 waits one session, C1 also "
        "requires T+1 close > decision close. Resolved rule non-fills count as 0% "
        "in all-opportunity means; unknown/censored rows are excluded. Diagnostic "
        "only; no whole-account NAV or promotion claim."
    )
    add("")
    for cost in ("25", "50"):
        timing = result["entry_timing"][cost]
        add(f"### Cost {cost} bps")
        add("")
        add(
            f"- Baseline buy fills: {_fmt(timing['counts']['baseline_buy_fills'])}; "
            f"new-entry fills: {_fmt(timing['counts']['baseline_new_entry_fills'])}; "
            f"additions excluded: {_fmt(timing['counts']['baseline_additions_excluded'])}"
        )
        add("")
        add(
            "| H | Arm | Scope | Opportunities | Arm rows | Arm mean % | Baseline mean % | Mean delta pp | Arm win % | Baseline win % | Filled rows | Non-fills | Unknown | Censored |"
        )
        add("|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|")
        for horizon in ("5", "10", "20"):
            for arm in ("T1", "C1"):
                for scope in ("equal", "common"):
                    block = timing["summary"][horizon][arm][scope]
                    metric = block["arm"]["all_opportunity"]
                    arm_block = block["arm"]
                    add(
                        f"| {horizon} | {arm} | {scope} | "
                        f"{_fmt(block['opportunities'])} | "
                        f"{_fmt(metric.get('rows'))} | "
                        f"{_fmt(metric.get('mean_return_pct'))} | "
                        f"{_fmt(metric.get('baseline_mean_return_pct'))} | "
                        f"{_fmt(metric.get('mean_delta_pp'))} | "
                        f"{_fmt(metric.get('win_rate_pct'))} | "
                        f"{_fmt(metric.get('baseline_win_rate_pct'))} | "
                        f"{_fmt(arm_block['filled'].get('rows'))} | "
                        f"{json.dumps(arm_block['resolved_nonfill_counts'], sort_keys=True)} | "
                        f"{_fmt(sum(arm_block['unknown_counts'].values()))} | "
                        f"{_fmt(sum(arm_block['censored_counts'].values()))} |"
                    )
        add("")
    add("Predeclared matched-order T1/C1 screen (20-session equal-hold, 25/50 bps):")
    add("")
    add(
        "| Arm | Count ok | 25 bps screen | 50 bps directional | Paired no material regression | Disposition |"
    )
    add("|---|---|---|---|---|---|")
    for arm in ("T1", "C1"):
        screen = result["timing_screen"][arm]
        add(
            f"| {arm} | {_fmt(screen['count_ok'])} | "
            f"{_fmt(screen['screen_25bps'])} | {_fmt(screen['directional_50bps'])} | "
            f"{_fmt(screen['paired_fill_no_material_regression'])} | "
            f"{_md_cell(screen['disposition'])} |"
        )
    add("")
    add("## Uncertainty and limitations")
    add("")
    add(
        "Deterministic circular block bootstrap over decision-day order "
        "(20-session blocks, 1,000 resamples, seed 20261226) is reported in JSON/CSV "
        "for primary 20-session missed-winner means and timing deltas."
    )
    add("")
    add(
        "- Exploratory reconstructed corrected Nifty 500 history; incomplete "
        "point-in-time membership/identity/actions/calendar and static October 2026 "
        "Industry proxy; no unseen walk-forward validation."
    )
    add(
        "- Bootstrap intervals resample decision-day order (20 observed decision days "
        "per block, not necessarily 20 consecutive exchange sessions); point estimates "
        "are evening-weighted day means and are descriptive, not row-weighted deltas."
    )
    add(
        "- Normalized missed-winner outcomes use a sleeve slot budget of 2.5% of "
        "baseline equity (₹1,00,000 fallback in isolated fixtures) rather than one "
        "share, because fixed delivery charges distort a single-share return. This "
        "is a disclosed post-review methodology correction; see the PRD deviation note."
    )
    add(
        "- Missed-winner and timing figures are normalized opportunity diagnostics, "
        "not portfolio P&L, not avoidable profit and not a promotion signal. No "
        "cash, replacement, compounding or tax modeling is performed."
    )
    add(
        "- Partial 2026 is isolated in year tables; benchmarks/alpha are out of "
        "scope and remain owned by backtest reporting. No scheduled/paper/broker/live change."
    )
    add("")
    add("## Evidence files")
    add("")
    for entry in evidence["evidence_files"]:
        add(f"- `{entry['path']}` — SHA-256 `{entry['sha256']}`")
    return "\n".join(lines) + "\n"


def write_artifacts(
    partial: dict[str, Any],
    output_json: Path,
    *,
    stock_selection_artifact: Mapping[str, Any],
    rotation_evidence: Mapping[str, Any],
    expected_source_fingerprints: Mapping[str, str],
    stock_selection_evidence_file: str,
    stock_selection_evidence_sha256: str,
) -> dict[str, Path]:
    validate_partial(
        partial,
        stock_selection_artifact=stock_selection_artifact,
        rotation_evidence=rotation_evidence,
        expected_source_fingerprints=expected_source_fingerprints,
        stock_selection_evidence_file=stock_selection_evidence_file,
        stock_selection_evidence_sha256=stock_selection_evidence_sha256,
    )
    output_json = Path(output_json)
    result = partial["result"]
    details = partial["detail_rows"]
    csv_paths = {
        "unfilled": output_json.parent / UNFILLED_FILE,
        "missed": output_json.parent / MISSED_FILE,
        "timing": output_json.parent / TIMING_FILE,
        "selection": output_json.parent / SELECTION_FILE,
        "backtest": output_json.parent / BACKTEST_FILE,
    }
    csv_texts = {
        "unfilled": _csv_text(unfilled_csv_rows(result)),
        "missed": _csv_text(missed_csv_rows(details.get("missed_winners", []))),
        "timing": _csv_text(timing_csv_rows(result)),
        "selection": _csv_text(selection_csv_rows(result)),
        "backtest": _csv_text(backtest_csv_rows(result)),
    }
    evidence_files = [
        {
            "path": csv_paths[key].name,
            "sha256": _sha256_bytes(csv_texts[key].encode("utf-8")),
        }
        for key in ("unfilled", "missed", "timing", "selection", "backtest")
    ]
    evidence = {
        "schema": SCHEMA,
        "status": "EXPLORATORY_RECONSTRUCTED_HISTORY_DIAGNOSTIC",
        "window": ["2015-01-01", "2026-12-14"],
        "capital_inr": 1_000_000.0,
        "cost_levels_bps": [25, 50],
        "panel": "corrected_nifty500",
        "result": result,
        "definitions": {
            "selection": "retained #568 E1-E4/matched controls and raw-rank cohorts carried and re-validated; no new selection arm",
            "unfilled_orders": "disjoint fill states (filled_full/partial_filled/reserved_unfilled/unfunded) among active requested purchase orders; all-row and active shortfall states and end-of-sample censoring reported and reconciled with retained #568 monthly counters; grouped rows carry group-specific totals",
            "missed_winners": "active requested execution-missed order filled=0 with observed positive 20-session normalized next-open-to-open after-cost return; partial and no-order candidates separate; no rupee portfolio impact",
            "normalized_outcome": "hypothetical T+1 open to T+1+H open return after modeled delivery costs on a 2.5%-of-baseline-equity sleeve slot budget (₹1,00,000 fallback without a curve); action/lock/missing/censored marked unknown/censored never zero; above-limit flagged separately",
            "methodology_deviation": "initial pre-registration b0885f14 described a one-share normalized outcome; independent review found fixed demat/brokerage charges distort a single share, so this regenerated artifact and corrected PRD use the phase-1-consistent 2.5%-equity sleeve slot budget with explicit deviation disclosure; counts/means remain the slot-budget results",
            "selection_missed_overlap": "next-10 eligible alternatives overlap with the same-evening final-10 shortlist by construction; overlap rows/pct recorded explicitly",
            "full_account_arms": "frozen R4 engine replayed with only next-open purchase pauses merged into existing entry_blocked dates; T_EXTENSION_PAUSE blocks close above trailing 20-session mean+2 population std; C_SMA20_CONFIRMATION blocks close <= 20-session SMA or unavailable history; sells/exits/rankings/sizing/cash unchanged; full portfolio_metrics, deterministic curve bootstrap and recomputed predeclared gates with no promotion",
            "entry_timing": "identical baseline R4 new-entry fills; T1 delays one session with refreshed 3% limit; C1 also requires T+1 close > decision close; resolved rule non-fills=0 in all-opportunity means; unknown/censored excluded; equal and common-calendar exits; row-weighted and non-overlapping date views; structured predeclared screen",
            "uncertainty": "deterministic circular block bootstrap, 20 observed decision days per block, 1000 resamples, seed 20261226 over decision-day order; point means are decision-day (evening-weighted) averages",
            "provenance_validation": "single-step run writes artifacts directly with no untrusted partial-input render CLI; internal pre-publication checks anchor retained stock-selection SHA/file/schema, context/data and rotation panel hashes, exact source fingerprints, baseline hashes/metrics, recomputed arm gates, detail/summary aggregates and CSV hashes; full-account arm replay numerics are trusted outputs of the in-process run covered by tracked artifact hashes, source fingerprints and independent review; retained inputs are strict finite JSON and the 78-module retained fingerprint set must match exactly",
        },
        "disclosures": {
            "research_only": True,
            "promotion": "none; diagnostic only; timing arms require separate pre-registered whole-account replay and gates",
            "partial_2026": "December 2026 through 14 December is partial and isolated",
            "membership": "reconstructed, incomplete dated membership; static October 2026 Industry proxy; not point-in-time or walk-forward",
            "corporate_actions": "partial retained action/lock evidence; in-window events censor normalized outcomes",
            "no_portfolio_claim": "normalized opportunity diagnostics do not model cash, replacement, compounding or taxes",
            "deviation": "normalized outcome slot-budget definition corrected after independent review before final regeneration; pre-registration deviation explicitly disclosed",
        },
        "evidence_files": evidence_files,
        "metadata": {
            "source_fingerprints": partial["source_fingerprints"],
            "stock_selection_evidence": partial["stock_selection_evidence"],
            "partial_schema": PARTIAL_SCHEMA,
        },
    }
    json_text = json.dumps(evidence, indent=2, sort_keys=True, allow_nan=False) + "\n"
    markdown_text = _markdown_text(evidence)
    markdown_path = output_json.with_suffix(".md")
    items: list[tuple[Path, str]] = [
        (csv_paths[key], csv_texts[key])
        for key in ("unfilled", "missed", "timing", "selection", "backtest")
    ]
    items.extend([(output_json, json_text), (markdown_path, markdown_text)])
    _atomic_write_all(items)
    return {
        "json": output_json,
        "markdown": markdown_path,
        **csv_paths,
    }
