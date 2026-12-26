"""CSV/Markdown publication for the Phase 3.3-3.5 exit/retention research."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import statistics
import tempfile
from collections.abc import Mapping, Sequence
from contextlib import suppress
from datetime import date
from pathlib import Path
from typing import Any

import phase3_backtest as backtest
import phase3_exit_retention as exit_retention
import phase3_selection_timing as selection_timing

SCHEMA = "phase3-exit-retention-diagnostics@v1"
INTERNAL_SCHEMA = "phase3-exit-retention-computed@v1"
ARM_SUMMARY_FILE = "phase3_exit_arm_summary.csv"
TRANSFORM_FILE = "phase3_exit_transform_stats.csv"
MONTHLY_FILE = "phase3_losing_month_attribution.csv"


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
    return (
        _finite(left)
        and _finite(right)
        and abs(float(left) - float(right)) <= tolerance
    )


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _validate_bootstrap(
    bootstrap: Any, *, expected_cagr: float, expected_dd: float, label: str
) -> None:
    _require(isinstance(bootstrap, Mapping), f"{label}: missing bootstrap")
    _require(bootstrap.get("days") == 2961, f"{label}: days mismatch")
    _require(bootstrap.get("block_sessions") == 20, f"{label}: block mismatch")
    _require(bootstrap.get("draws") == 1000, f"{label}: draws mismatch")
    _require(bootstrap.get("seed") == 20261226, f"{label}: seed mismatch")
    for key, expected in (
        ("cagr_pct", expected_cagr),
        ("max_drawdown_pct", expected_dd),
    ):
        block = bootstrap.get(key)
        _require(isinstance(block, Mapping), f"{label}: missing {key}")
        for field in ("observed", "ci95_low", "ci95_high"):
            _require(_finite(block.get(field)), f"{label}: non-finite {key}.{field}")
        _require(
            float(block["ci95_low"]) <= float(block["ci95_high"]),
            f"{label}: inverted {key} interval",
        )
        _require(
            abs(float(block["observed"]) - float(expected)) <= 0.01,
            f"{label}: bootstrap observed differs from metrics for {key}",
        )


def _validate_transform_stats(stats: Any, label: str, arm: str) -> None:
    _require(isinstance(stats, Mapping), f"{label}: missing transform stats")
    expected = set(exit_retention.new_transform_stats())
    _require(set(stats) == expected, f"{label}: transform stats keys mismatch")
    for key in (
        "reviews",
        "triggers",
        "unavailable_history",
        "no_new_target",
        "no_candidate",
        "missing_rank",
    ):
        _require(
            isinstance(stats[key], int)
            and not isinstance(stats[key], bool)
            and stats[key] >= 0,
            f"{label}: invalid {key}",
        )
    _require(stats["reviews"] == 2961, f"{label}: reviews mismatch")
    changed_days = stats["changed_days"]
    _require(
        isinstance(changed_days, list)
        and all(isinstance(day, str) for day in changed_days)
        and len(changed_days) == len(set(changed_days)),
        f"{label}: invalid changed_days",
    )
    parsed = []
    for day_text in changed_days:
        try:
            day_value = date.fromisoformat(day_text)
        except ValueError as exc:
            raise ValueError(f"{label}: invalid changed day {day_text}") from exc
        _require(
            date(2015, 1, 1) <= day_value <= date(2026, 12, 14),
            f"{label}: changed day outside window",
        )
        parsed.append(day_value)
    _require(
        len(changed_days) <= stats["reviews"], f"{label}: changed days exceed reviews"
    )
    _require(
        (stats["triggers"] == 0) == (not changed_days),
        f"{label}: trigger/changed-day mismatch",
    )
    _require(
        len(changed_days) <= stats["triggers"],
        f"{label}: changed days exceed triggers",
    )
    by_year = stats["by_year"]
    _require(
        isinstance(by_year, Mapping)
        and all(
            isinstance(year, str)
            and year.isdigit()
            and 2015 <= int(year) <= 2026
            and isinstance(value, int)
            and not isinstance(value, bool)
            and value > 0
            for year, value in by_year.items()
        ),
        f"{label}: invalid by_year",
    )
    _require(
        sum(by_year.values()) == stats["triggers"],
        f"{label}: by_year trigger total mismatch",
    )
    expected_years: dict[str, int] = {}
    for day_value in parsed:
        year = str(day_value.year)
        expected_years[year] = expected_years.get(year, 0) + 1
    _require(
        all(by_year.get(year, 0) >= count for year, count in expected_years.items()),
        f"{label}: by_year below changed-day counts",
    )
    if arm == "RETAIN_TOP20_REPLACEMENT":
        _require(stats["unavailable_history"] == 0, f"{label}: unexpected unavailable")
        _require(
            stats["triggers"] <= stats["reviews"], f"{label}: triggers exceed reviews"
        )
        _require(
            stats["no_candidate"] + stats["no_new_target"] + stats["missing_rank"]
            <= stats["reviews"],
            f"{label}: retention counters exceed reviews",
        )
    else:
        _require(
            stats["no_new_target"] == 0
            and stats["no_candidate"] == 0
            and stats["missing_rank"] == 0,
            f"{label}: unexpected retention counters",
        )


def _require_optional_close(
    value: Any,
    expected: float | None,
    *,
    tolerance: float,
    label: str,
) -> None:
    if expected is None:
        _require(value is None, f"{label} mismatch")
    else:
        _require(_close(value, expected, tolerance), f"{label} mismatch")


def _validate_monthly_attribution(  # noqa: C901 - explicit month/summary audit
    attribution: Any,
    *,
    expected_ending_equity: float | None,
    label: str,
    retained_months: Sequence[Mapping[str, Any]] | None = None,
) -> None:
    if isinstance(attribution, Mapping) and attribution.get("status") == "BLOCKED":
        _require(
            isinstance(attribution.get("reason"), str)
            and bool(attribution["reason"].strip()),
            f"{label}: missing BLOCKED monthly reason",
        )
        return
    _require(isinstance(attribution, Mapping), f"{label}: missing monthly attribution")
    _require(
        expected_ending_equity is not None and _finite(expected_ending_equity),
        f"{label}: missing expected ending equity",
    )
    months = attribution.get("months")
    summary = attribution.get("losing_summary")
    _require(isinstance(months, list) and months, f"{label}: missing monthly rows")
    _require(isinstance(summary, Mapping), f"{label}: missing losing summary")
    _require(attribution.get("cost_bps") in (25, 50), f"{label}: invalid cost_bps")
    _require(len(months) == 144, f"{label}: monthly row count mismatch")
    losing_rows = []
    previous_end = 1_000_000.0
    for month_index, row in enumerate(months):
        _require(isinstance(row, Mapping), f"{label}: malformed monthly row")
        required = {
            "month",
            "partial",
            "nav_start_inr",
            "nav_end_inr",
            "nav_change_inr",
            "existing_holdings_component_inr",
            "new_purchases_component_inr",
            "realized_existing_gross_inr",
            "realized_new_gross_inr",
            "unrealized_change_existing_inr",
            "unrealized_new_end_inr",
            "fees_inr",
            "residual_inr",
            "losing",
            "month_end_open_positions",
            "month_end_invested_inr",
            "open_holdings_unrealized_change_inr",
            "recovery_sessions_to_pre_month_nav",
        }
        _require(required <= set(row), f"{label}: incomplete monthly row")
        expected_month = f"{2015 + month_index // 12:04d}-{month_index % 12 + 1:02d}"
        _require(row["month"] == expected_month, f"{label}: monthly order mismatch")
        _require(
            row["partial"] is (month_index == len(months) - 1),
            f"{label}: partial flag mismatch",
        )
        _require(
            isinstance(row["month"], str)
            and isinstance(row["partial"], bool)
            and isinstance(row["losing"], bool)
            and isinstance(row["month_end_open_positions"], int)
            and not isinstance(row["month_end_open_positions"], bool)
            and row["month_end_open_positions"] >= 0,
            f"{label}: malformed monthly flags",
        )
        for key in (
            "nav_start_inr",
            "nav_end_inr",
            "nav_change_inr",
            "existing_holdings_component_inr",
            "new_purchases_component_inr",
            "realized_existing_gross_inr",
            "realized_new_gross_inr",
            "unrealized_change_existing_inr",
            "unrealized_new_end_inr",
            "fees_inr",
            "residual_inr",
            "month_end_invested_inr",
            "open_holdings_unrealized_change_inr",
        ):
            _require(_finite(row.get(key)), f"{label}: non-finite monthly {key}")
        _require(
            _close(row["nav_start_inr"], previous_end, tolerance=0.02),
            f"{label}: monthly NAV roll-forward mismatch",
        )
        previous_end = float(row["nav_end_inr"])
        _require(
            float(row["fees_inr"]) >= 0 and float(row["month_end_invested_inr"]) >= 0,
            f"{label}: negative monthly fees or invested value",
        )
        _require(
            _close(
                row["nav_end_inr"] - row["nav_start_inr"],
                row["nav_change_inr"],
                tolerance=0.02,
            ),
            f"{label}: monthly nav change mismatch",
        )
        _require(
            _close(
                row["existing_holdings_component_inr"]
                + row["new_purchases_component_inr"]
                - row["fees_inr"],
                row["nav_change_inr"],
                tolerance=0.06,
            ),
            f"{label}: monthly component reconciliation mismatch",
        )
        _require(
            abs(float(row["residual_inr"])) <= 0.05,
            f"{label}: monthly residual exceeds tolerance",
        )
        _require(
            row["losing"] == (float(row["nav_change_inr"]) < 0),
            f"{label}: losing flag mismatch",
        )
        _require(
            _close(
                row["open_holdings_unrealized_change_inr"],
                float(row["unrealized_change_existing_inr"])
                + float(row["unrealized_new_end_inr"]),
            ),
            f"{label}: open-holdings component mismatch",
        )
        recovery = row["recovery_sessions_to_pre_month_nav"]
        if row["losing"]:
            _require(
                recovery is None
                or (
                    isinstance(recovery, int)
                    and not isinstance(recovery, bool)
                    and recovery >= 1
                ),
                f"{label}: invalid recovery sessions",
            )
            losing_rows.append(row)
        else:
            _require(recovery is None, f"{label}: non-losing month has recovery")
    _require(
        _close(previous_end, expected_ending_equity, tolerance=0.02),
        f"{label}: monthly final NAV differs from ending equity",
    )
    _require(
        summary.get("months") == len(months),
        f"{label}: summary month count mismatch",
    )
    _require(
        summary.get("losing_months") == len(losing_rows),
        f"{label}: losing month count mismatch",
    )
    component_checks = (
        (
            "losing_months_existing_component_inr",
            "existing_holdings_component_inr",
        ),
        (
            "losing_months_new_purchases_component_inr",
            "new_purchases_component_inr",
        ),
        ("losing_months_fees_inr", "fees_inr"),
        ("losing_months_realized_existing_inr", "realized_existing_gross_inr"),
        ("losing_months_realized_new_inr", "realized_new_gross_inr"),
        (
            "losing_months_open_holdings_unrealized_component_inr",
            "open_holdings_unrealized_change_inr",
        ),
        ("losing_months_unrealized_existing_inr", "unrealized_change_existing_inr"),
        ("losing_months_unrealized_new_end_inr", "unrealized_new_end_inr"),
    )
    for summary_key, row_key in component_checks:
        _require(
            _close(
                summary.get(summary_key),
                sum(float(row[row_key]) for row in losing_rows),
                tolerance=0.05,
            ),
            f"{label}: losing summary {summary_key} mismatch",
        )
    _require(
        _close(
            summary.get("max_abs_residual_inr"),
            max(abs(float(row["residual_inr"])) for row in months),
            tolerance=0.05,
        ),
        f"{label}: max residual summary mismatch",
    )
    _require_optional_close(
        summary.get("losing_months_mean_month_end_open_positions"),
        statistics.mean(int(row["month_end_open_positions"]) for row in losing_rows)
        if losing_rows
        else None,
        tolerance=0.02,
        label=f"{label}: mean month-end open positions",
    )
    _require(
        summary.get("losing_months_max_month_end_open_positions")
        == (
            max(int(row["month_end_open_positions"]) for row in losing_rows)
            if losing_rows
            else None
        ),
        f"{label}: max month-end open positions mismatch",
    )
    _require_optional_close(
        summary.get("losing_months_mean_month_end_invested_inr"),
        statistics.mean(float(row["month_end_invested_inr"]) for row in losing_rows)
        if losing_rows
        else None,
        tolerance=0.05,
        label=f"{label}: mean month-end invested mismatch",
    )
    recovered = [
        int(row["recovery_sessions_to_pre_month_nav"])
        for row in losing_rows
        if row["recovery_sessions_to_pre_month_nav"] is not None
    ]
    _require(
        summary.get("losing_months_recovered_count") == len(recovered)
        and summary.get("losing_months_unrecovered_count")
        == len(losing_rows) - len(recovered),
        f"{label}: recovery counts mismatch",
    )
    _require(
        summary.get("median_recovery_sessions")
        == (statistics.median(recovered) if recovered else None)
        and summary.get("mean_recovery_sessions")
        == (statistics.mean(recovered) if recovered else None)
        and summary.get("max_recovery_sessions")
        == (max(recovered) if recovered else None)
        and summary.get("min_recovery_sessions")
        == (min(recovered) if recovered else None),
        f"{label}: recovery summary mismatch",
    )
    if retained_months is not None:
        _require(
            len(months) == len(retained_months),
            f"{label}: monthly row count differs from retained evidence",
        )
        for row, retained in zip(months, retained_months, strict=True):
            for key in (
                "month",
                "partial",
                "nav_start_inr",
                "nav_end_inr",
                "nav_change_inr",
                "existing_holdings_component_inr",
                "new_purchases_component_inr",
                "realized_existing_gross_inr",
                "realized_new_gross_inr",
                "unrealized_change_existing_inr",
                "unrealized_new_end_inr",
                "fees_inr",
                "residual_inr",
            ):
                left, right = row[key], retained[key]
                if isinstance(right, bool):
                    _require(left is right, f"{label}: retained {key} mismatch")
                elif isinstance(right, (int, float)):
                    _require(
                        _close(left, right, tolerance=0.02),
                        f"{label}: retained {key} mismatch",
                    )
                else:
                    _require(left == right, f"{label}: retained {key} mismatch")


def _validate_backtest(result: Mapping[str, Any], retained: Mapping[str, Any]) -> None:
    retained_baseline = retained["baseline_replay_metrics"]
    baseline_by_cost = {
        cost: backtest.compact_account_metrics(retained_baseline[cost])
        for cost in ("25", "50")
    }
    baseline = result.get("backtest_arms", {}).get("baseline", {})
    _require(set(baseline) == {"25", "50"}, "backtest baseline costs mismatch")
    for cost in ("25", "50"):
        block = baseline[cost]
        _require(
            block.get("metrics") == baseline_by_cost[cost],
            f"backtest baseline metrics mismatch at {cost}",
        )
        _require(
            block.get("annual_thresholds")
            == backtest.annual_thresholds(retained_baseline[cost]["annual_return_pct"]),
            f"backtest baseline thresholds mismatch at {cost}",
        )
        _validate_bootstrap(
            block.get("bootstrap"),
            expected_cagr=baseline_by_cost[cost]["net_cagr_pct"],
            expected_dd=baseline_by_cost[cost]["max_drawdown_pct"],
            label=f"baseline {cost}",
        )
        _validate_monthly_attribution(
            result["monthly_attribution"]["BASELINE_R4"][cost],
            expected_ending_equity=baseline_by_cost[cost]["ending_equity_inr"],
            label=f"baseline monthly {cost}",
            retained_months=retained["monthly_attribution"][cost]["months"],
        )
    arms = result.get("backtest_arms", {}).get("arms", {})
    _require(set(arms) == set(exit_retention.ARM_NAMES), "backtest arm set mismatch")
    for arm in exit_retention.ARM_NAMES:
        arm_block = arms[arm]
        _require(
            set(arm_block.get("costs", {})) == {"25", "50"},
            f"{arm}: cost set mismatch",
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
                    f"{arm}[{cost}]: missing blocked reason",
                )
                blocked[cost] = reason
                _validate_monthly_attribution(
                    result["monthly_attribution"].get(arm, {}).get(cost, {}),
                    expected_ending_equity=None,
                    label=f"{arm}[{cost}] monthly",
                )
                continue
            _require(status == "COMPLETE", f"{arm}[{cost}]: invalid status")
            _require(
                cost_block.get("cost_bps") == int(cost), f"{arm}[{cost}]: cost_bps"
            )
            _validate_transform_stats(
                cost_block.get("transform_stats"), f"{arm}[{cost}] transform", arm
            )
            metrics = cost_block.get("metrics")
            _require(
                isinstance(metrics, Mapping)
                and set(metrics) == set(baseline_by_cost[cost]),
                f"{arm}[{cost}]: metric keys mismatch",
            )
            for key in (
                "ending_equity_inr",
                "net_cagr_pct",
                "win_rate_pct",
                "max_drawdown_pct",
            ):
                _require(_finite(metrics.get(key)), f"{arm}[{cost}]: non-finite {key}")
            _require(
                0 <= float(metrics["win_rate_pct"]) <= 100
                and 0 <= float(metrics["max_drawdown_pct"]) <= 100
                and float(metrics["ending_equity_inr"]) > 0,
                f"{arm}[{cost}]: out-of-range metric",
            )
            _require(
                _is_sha256(metrics.get("nav_sha256"))
                and _is_sha256(metrics.get("fills_sha256")),
                f"{arm}[{cost}]: invalid hashes",
            )
            _require(
                cost_block.get("annual_thresholds")
                == backtest.annual_thresholds(metrics["annual_return_pct"]),
                f"{arm}[{cost}]: annual thresholds mismatch",
            )
            _validate_bootstrap(
                cost_block.get("bootstrap"),
                expected_cagr=metrics["net_cagr_pct"],
                expected_dd=metrics["max_drawdown_pct"],
                label=f"{arm}[{cost}]",
            )
            _validate_monthly_attribution(
                result["monthly_attribution"].get(arm, {}).get(cost, {}),
                expected_ending_equity=metrics["ending_equity_inr"],
                label=f"{arm}[{cost}] monthly",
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
            f"{arm}: gate summary mismatch",
        )


def validate_computed_result(
    internal: Any,
    *,
    stock_selection_artifact: Mapping[str, Any],
    rotation_evidence: Mapping[str, Any],
    expected_source_fingerprints: Mapping[str, str],
    stock_selection_evidence_file: str,
    stock_selection_evidence_sha256: str,
) -> None:
    """Internal publication validation for the in-process computed result.

    No untrusted partial-input render CLI exists; only ``run`` calls this
    immediately after the frozen engine completes.
    """
    _require(isinstance(internal, Mapping), "invalid Phase 3.3-3.5 internal payload")
    _require(internal.get("schema") == INTERNAL_SCHEMA, "invalid internal schema")
    _require(
        internal.get("source_fingerprints") == dict(expected_source_fingerprints),
        "Phase 3.3-3.5 source fingerprints differ from current files",
    )
    _require(isinstance(stock_selection_evidence_file, str), "invalid evidence file")
    _require(
        _is_sha256(stock_selection_evidence_sha256),
        "invalid retained stock-selection SHA-256",
    )
    expected_meta = {
        "file": stock_selection_evidence_file,
        "sha256": stock_selection_evidence_sha256,
        "schema": stock_selection_artifact.get("schema"),
    }
    _require(
        internal.get("stock_selection_evidence") == expected_meta,
        "stock-selection evidence metadata mismatch",
    )
    result = internal.get("result")
    _require(isinstance(result, Mapping), "missing internal result")
    try:
        json.dumps(result, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("non-finite or non-serializable Phase 3.3-3.5 result") from exc
    selection = selection_timing.selection_evidence(stock_selection_artifact)
    _require(
        result.get("selection_evidence") == selection,
        "selection evidence differs from retained #568 artifact",
    )
    stock_result = stock_selection_artifact.get("result", {})
    rotation_panel = rotation_evidence.get("panels", {}).get("corrected_nifty500", {})
    _require(
        result.get("panel_kind") == "corrected"
        and result.get("universe") == "NIFTY_500"
        and result.get("sessions") == 2961,
        "invalid panel identity",
    )
    for key in ("context_sha256", "data_content_sha256"):
        value = result.get(key)
        _require(
            _is_sha256(value)
            and value == stock_result.get(key)
            and value == rotation_panel.get(key),
            f"{key} does not match retained evidence",
        )
    retained = stock_result.get("baseline_replay_metrics", {})
    _require(
        set(result.get("baseline_checks", {})) == {"25", "50"},
        "baseline checks missing",
    )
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
            and check["fill_count"] > 0
            and check.get("review_event_count") == 2961
            and _close(
                check.get("ending_equity_inr"),
                retained_baseline.get("ending_equity_inr"),
                tolerance=0.01,
            ),
            f"baseline checks mismatch at {cost}",
        )
    _validate_backtest(result, stock_result)


def _arm_summary_rows(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    baseline = result["backtest_arms"]["baseline"]
    for cost in ("25", "50"):
        metrics = baseline[cost]["metrics"]
        monthly = result["monthly_attribution"]["BASELINE_R4"][cost]
        rows.append(
            {
                "account": "BASELINE_R4",
                "cost_bps": int(cost),
                "status": "COMPLETE",
                "net_cagr_pct": metrics.get("net_cagr_pct"),
                "win_rate_pct": metrics.get("win_rate_pct"),
                "max_drawdown_pct": metrics.get("max_drawdown_pct"),
                "ending_equity_inr": metrics.get("ending_equity_inr"),
                "mean_exposure_pct": metrics.get("mean_exposure_pct"),
                "median_exposure_pct": metrics.get("median_exposure_pct"),
                "sessions_95_100_pct": metrics.get("sessions_95_100_pct"),
                "fees_inr": metrics.get("fees_inr"),
                "turnover_inr": metrics.get("turnover_inr"),
                "closed_round_trips": metrics.get("closed_round_trips"),
                "drawdown_peak": metrics.get("drawdown_peak"),
                "drawdown_trough": metrics.get("drawdown_trough"),
                "drawdown_recovery": metrics.get("drawdown_recovery"),
                "drawdown_peak_to_trough_sessions": metrics.get(
                    "drawdown_peak_to_trough_sessions"
                ),
                "drawdown_trough_to_recovery_sessions": metrics.get(
                    "drawdown_trough_to_recovery_sessions"
                ),
                "drawdown_peak_to_recovery_sessions": metrics.get(
                    "drawdown_peak_to_recovery_sessions"
                ),
                "annual_return_pct": metrics.get("annual_return_pct"),
                "annual_thresholds": baseline[cost]["annual_thresholds"],
                "bootstrap": baseline[cost]["bootstrap"],
                "transform_stats": None,
                "deltas": None,
                "summary": None,
                "losing_summary": monthly.get("losing_summary"),
            }
        )
    for arm in exit_retention.ARM_NAMES:
        arm_block = result["backtest_arms"]["arms"][arm]
        summary = arm_block["summary"]
        for cost in ("25", "50"):
            cost_block = arm_block["costs"][cost]
            monthly = result["monthly_attribution"][arm][cost]
            if cost_block.get("status") == "BLOCKED":
                rows.append(
                    {
                        "account": arm,
                        "cost_bps": int(cost),
                        "status": "BLOCKED",
                        "reason": cost_block.get("reason"),
                        "losing_summary": monthly.get("losing_summary"),
                        "summary": {
                            "disposition": summary["disposition"],
                            "continuation_candidate": summary["continuation_candidate"],
                            "failed_gates": summary["failed_gates"],
                        },
                    }
                )
                continue
            metrics = cost_block["metrics"]
            gates = summary["per_cost"][cost]
            rows.append(
                {
                    "account": arm,
                    "cost_bps": int(cost),
                    "status": "COMPLETE",
                    "net_cagr_pct": metrics.get("net_cagr_pct"),
                    "win_rate_pct": metrics.get("win_rate_pct"),
                    "max_drawdown_pct": metrics.get("max_drawdown_pct"),
                    "ending_equity_inr": metrics.get("ending_equity_inr"),
                    "mean_exposure_pct": metrics.get("mean_exposure_pct"),
                    "median_exposure_pct": metrics.get("median_exposure_pct"),
                    "sessions_95_100_pct": metrics.get("sessions_95_100_pct"),
                    "fees_inr": metrics.get("fees_inr"),
                    "turnover_inr": metrics.get("turnover_inr"),
                    "closed_round_trips": metrics.get("closed_round_trips"),
                    "drawdown_peak": metrics.get("drawdown_peak"),
                    "drawdown_trough": metrics.get("drawdown_trough"),
                    "drawdown_recovery": metrics.get("drawdown_recovery"),
                    "drawdown_peak_to_trough_sessions": metrics.get(
                        "drawdown_peak_to_trough_sessions"
                    ),
                    "drawdown_trough_to_recovery_sessions": metrics.get(
                        "drawdown_trough_to_recovery_sessions"
                    ),
                    "drawdown_peak_to_recovery_sessions": metrics.get(
                        "drawdown_peak_to_recovery_sessions"
                    ),
                    "annual_return_pct": metrics.get("annual_return_pct"),
                    "annual_thresholds": cost_block["annual_thresholds"],
                    "bootstrap": cost_block["bootstrap"],
                    "transform_stats": cost_block["transform_stats"],
                    "deltas": {
                        "net_cagr_delta_pp": gates["net_cagr_delta_pp"],
                        "win_rate_delta_pp": gates["win_rate_delta_pp"],
                        "drawdown_improvement_pp": gates["drawdown_improvement_pp"],
                    },
                    "summary": {
                        "disposition": summary["disposition"],
                        "continuation_candidate": summary["continuation_candidate"],
                        "failed_gates": summary["failed_gates"],
                    },
                    "losing_summary": monthly.get("losing_summary"),
                }
            )
    return rows


def _transform_rows(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for arm in exit_retention.ARM_NAMES:
        for cost in ("25", "50"):
            block = result["backtest_arms"]["arms"][arm]["costs"][cost]
            if block.get("status") != "COMPLETE":
                continue
            stats = block["transform_stats"]
            rows.append(
                {
                    "arm": arm,
                    "cost_bps": int(cost),
                    **{key: stats[key] for key in stats if key != "changed_days"},
                    "changed_days": ";".join(stats["changed_days"]),
                }
            )
    return rows


def _monthly_rows(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for account in ("BASELINE_R4", *exit_retention.ARM_NAMES):
        for cost in ("25", "50"):
            attribution = result["monthly_attribution"].get(account, {}).get(cost, {})
            if attribution.get("status") == "BLOCKED":
                continue
            rows.extend(
                {"account": account, "cost_bps": int(cost), **row}
                for row in attribution["months"]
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


def _md_cell(value: Any) -> str:
    if isinstance(value, str):
        return value.replace("|", "\\|").replace("\r", " ").replace("\n", " ")
    return _fmt(value)


def _markdown_text(evidence: Mapping[str, Any]) -> str:  # noqa: C901 - report tables
    result = evidence["result"]
    rows = _arm_summary_rows(result)
    lines: list[str] = []
    add = lines.append
    add(
        "# Phase 3.3–3.5 exits, profit taking, trims, retention and losing-month attribution"
    )
    add("")
    add(
        "**Status: exploratory reconstructed-history research only (26 December 2026 IST). "
        "No promotion, default switch, scheduled paper, broker or live change; no "
        "baseline/strategy/policy change.**"
    )
    add("")
    add(
        "Window 2015-01-01–2026-12-14 (2,961 sessions, corrected Nifty 500, Rotation-4 "
        "Selective Sizing, ₹10,00,000, 25/50 bps; partial 2026 isolated)."
    )
    add("")
    add("## Full-account arm results (primary)")
    add("")
    add(
        "Frozen engine with only the pre-registered review target-weight transform; "
        "no ranking, cash, cost or execution changes. Bootstrap intervals are "
        "deterministic circular 20-session block resamples (1,000 draws, seed 20261226)."
    )
    add("")
    add(
        "| Account | Cost | Ending equity ₹ | Net CAGR % | Win % | Max DD % | Recovery sessions | Mean exp % | Median exp % | 95–100% sessions | Fees ₹ | Turnover ₹ | Closed trips | Status |"
    )
    add("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for row in rows:
        account = _md_cell(row["account"])
        cost = row["cost_bps"]
        if row["status"] == "BLOCKED":
            status = _md_cell(
                f"BLOCKED: {row.get('reason')}; disposition="
                f"{row['summary']['disposition']}"
            )
            add(
                f"| {account} | {cost} | - | - | - | - | - | - | - | - | - | - | - | {status} |"
            )
            continue
        if row["account"] == "BASELINE_R4":
            status = "baseline"
            deltas = ("-", "-", "-")
        else:
            status = _md_cell(row["summary"]["disposition"])
            deltas = (
                _fmt(row["deltas"]["net_cagr_delta_pp"]),
                _fmt(row["deltas"]["win_rate_delta_pp"]),
                _fmt(row["deltas"]["drawdown_improvement_pp"]),
            )
            status = (
                f"{status}; ΔCAGR={deltas[0]}pp ΔWin={deltas[1]}pp ΔDD={deltas[2]}pp"
            )
        add(
            f"| {account} | {cost} | {_fmt(row.get('ending_equity_inr'))} | "
            f"{_fmt(row.get('net_cagr_pct'))} | {_fmt(row.get('win_rate_pct'))} | "
            f"{_fmt(row.get('max_drawdown_pct'))} | "
            f"{_fmt(row.get('drawdown_peak_to_recovery_sessions'))} | "
            f"{_fmt(row.get('mean_exposure_pct'))} | "
            f"{_fmt(row.get('median_exposure_pct'))} | "
            f"{_fmt(row.get('sessions_95_100_pct'))} | "
            f"{_fmt(row.get('fees_inr'))} | {_fmt(row.get('turnover_inr'))} | "
            f"{_fmt(row.get('closed_round_trips'))} | {status} |"
        )
    add("")
    add("Arm dispositions and transform activity:")
    add("")
    for arm in exit_retention.ARM_NAMES:
        block = result["backtest_arms"]["arms"][arm]
        summary = block["summary"]
        stats = []
        for cost in ("25", "50"):
            cost_block = block["costs"][cost]
            if cost_block.get("status") == "COMPLETE":
                s = cost_block["transform_stats"]
                stats.append(
                    f"{cost}bps: triggers={s['triggers']}, "
                    f"changed_days={len(s['changed_days'])}, "
                    f"unavailable={s['unavailable_history']}, "
                    f"no_candidate={s['no_candidate']}, "
                    f"no_new_target={s['no_new_target']}, "
                    f"missing_rank={s['missing_rank']}"
                )
            else:
                stats.append(f"{cost}bps: BLOCKED ({cost_block.get('reason')})")
        add(
            f"- **{arm}**: `{summary['disposition']}`; "
            f"continuation_candidate={summary['continuation_candidate']}; "
            f"{'; '.join(stats)}; failed gates="
            f"{json.dumps(summary['failed_gates'])}; "
            f"promotion={summary['promotion']}."
        )
    add("")
    add("## Annual counts and bootstrap uncertainty")
    add("")
    add(
        "Complete years are 2015–2025 (11 years); partial 2026 is isolated. "
        "Annual counts use complete years only."
    )
    add("")
    add(
        "| Account | Cost | Positive years | ≥1% years | ≥2% years | ≥5% years | Worst year % | Best year % | CAGR 95% CI % | Max DD 95% CI % |"
    )
    add("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for row in rows:
        if row["status"] == "BLOCKED":
            continue
        thresholds = row["annual_thresholds"]
        bootstrap = row["bootstrap"]
        cagr_ci = bootstrap["cagr_pct"]
        dd_ci = bootstrap["max_drawdown_pct"]
        add(
            f"| {_md_cell(row['account'])} | {row['cost_bps']} | "
            f"{_fmt(thresholds.get('positive_years'))} / "
            f"{_fmt(thresholds.get('complete_year_count'))} | "
            f"{_fmt(thresholds.get('years_ge_1pct'))} | "
            f"{_fmt(thresholds.get('years_ge_2pct'))} | "
            f"{_fmt(thresholds.get('years_ge_5pct'))} | "
            f"{_fmt(thresholds.get('worst_complete_year_pct'))} | "
            f"{_fmt(thresholds.get('best_complete_year_pct'))} | "
            f"{_fmt(cagr_ci.get('ci95_low'))} to {_fmt(cagr_ci.get('ci95_high'))} | "
            f"{_fmt(dd_ci.get('ci95_low'))} to {_fmt(dd_ci.get('ci95_high'))} |"
        )
    add("")
    add("## Drawdown windows")
    add("")
    add(
        "| Account | Cost | Peak | Trough | Recovery | Peak→trough sessions | Trough→recovery sessions | Peak→recovery sessions |"
    )
    add("|---|---:|---|---|---|---:|---:|---:|")
    for row in rows:
        if row["status"] == "BLOCKED":
            continue
        add(
            f"| {_md_cell(row['account'])} | {row['cost_bps']} | "
            f"{_md_cell(_fmt(row.get('drawdown_peak')))} | "
            f"{_md_cell(_fmt(row.get('drawdown_trough')))} | "
            f"{_md_cell(_fmt(row.get('drawdown_recovery')))} | "
            f"{_fmt(row.get('drawdown_peak_to_trough_sessions'))} | "
            f"{_fmt(row.get('drawdown_trough_to_recovery_sessions'))} | "
            f"{_fmt(row.get('drawdown_peak_to_recovery_sessions'))} |"
        )
    add("")
    add("## Losing-month attribution including open holdings")
    add("")
    add(
        "FIFO monthly attribution reconciles NAV change to existing-holdings and "
        "new-purchase components minus fees; open-holdings contribution is "
        "unrealized_change_existing + unrealized_new_end, with month-end open "
        "positions and invested value from daily reconstruction. Recovery sessions "
        "are sessions after a losing month to reach pre-month NAV, or n/a if unrecovered."
    )
    add("")
    add(
        "| Account | Cost | Losing months | Existing component ₹ | New purchases ₹ | Fees ₹ | Realized existing ₹ | Realized new ₹ | Unrealized existing ₹ | Unrealized new ₹ | Open-holdings unrealized ₹ |"
    )
    add("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for account in ("BASELINE_R4", *exit_retention.ARM_NAMES):
        for cost in ("25", "50"):
            attribution = result["monthly_attribution"].get(account, {}).get(cost, {})
            if attribution.get("status") == "BLOCKED":
                continue
            summary = attribution["losing_summary"]
            add(
                f"| {_md_cell(account)} | {cost} | "
                f"{_fmt(summary.get('losing_months'))} | "
                f"{_fmt(summary.get('losing_months_existing_component_inr'))} | "
                f"{_fmt(summary.get('losing_months_new_purchases_component_inr'))} | "
                f"{_fmt(summary.get('losing_months_fees_inr'))} | "
                f"{_fmt(summary.get('losing_months_realized_existing_inr'))} | "
                f"{_fmt(summary.get('losing_months_realized_new_inr'))} | "
                f"{_fmt(summary.get('losing_months_unrealized_existing_inr'))} | "
                f"{_fmt(summary.get('losing_months_unrealized_new_end_inr'))} | "
                f"{_fmt(summary.get('losing_months_open_holdings_unrealized_component_inr'))} |"
            )
    add("")
    add(
        "| Account | Cost | Losing months | Recovered | Unrecovered | Median recovery | Mean recovery | Max recovery | Avg month-end open positions | Max month-end open positions | Avg month-end invested ₹ | Max abs residual ₹ |"
    )
    add("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for account in ("BASELINE_R4", *exit_retention.ARM_NAMES):
        for cost in ("25", "50"):
            attribution = result["monthly_attribution"].get(account, {}).get(cost, {})
            if attribution.get("status") == "BLOCKED":
                continue
            summary = attribution["losing_summary"]
            add(
                f"| {_md_cell(account)} | {cost} | "
                f"{_fmt(summary.get('losing_months'))} | "
                f"{_fmt(summary.get('losing_months_recovered_count'))} | "
                f"{_fmt(summary.get('losing_months_unrecovered_count'))} | "
                f"{_fmt(summary.get('median_recovery_sessions'))} | "
                f"{_fmt(summary.get('mean_recovery_sessions'))} | "
                f"{_fmt(summary.get('max_recovery_sessions'))} | "
                f"{_fmt(summary.get('losing_months_mean_month_end_open_positions'))} | "
                f"{_fmt(summary.get('losing_months_max_month_end_open_positions'))} | "
                f"{_fmt(summary.get('losing_months_mean_month_end_invested_inr'))} | "
                f"{_fmt(summary.get('max_abs_residual_inr'))} |"
            )
    add("")
    add(
        "Per-month rows (account, cost, month, NAV, components, realized/unrealized "
        "splits, open holdings, fees, residual and recovery sessions) are in "
        "`phase3_losing_month_attribution.csv` and the JSON artifact."
    )
    add("")
    add("## Limitations")
    add("")
    add(
        "- Exploratory reconstructed corrected Nifty 500 history; incomplete "
        "point-in-time membership/identity/actions/calendar and static October 2026 "
        "Industry proxy; no unseen walk-forward validation."
    )
    add(
        "- Transform rules are deterministic at review close using only the amended "
        "feature-panel adjusted closes; missing/misaligned/non-finite history and "
        "retained uncertain/unresolved corporate-action span days leave the baseline "
        "target unchanged and are counted as unavailable. No benchmark alpha claim; "
        "#592 owns benchmark reporting."
    )
    add(
        "- Bootstrap intervals resample daily returns in deterministic circular "
        "20-session blocks and are approximate descriptive intervals, not forward "
        "confidence guarantees."
    )
    add(
        "- No promotion; every arm requires separate pre-registered future validation "
        "even if a gate were met. No scheduled paper, broker, order/GTT or live change."
    )
    add("")
    add("## Evidence files")
    add("")
    for entry in evidence["evidence_files"]:
        add(f"- `{entry['path']}` — SHA-256 `{entry['sha256']}`")
    return "\n".join(lines) + "\n"


def publish_artifacts(
    internal: Mapping[str, Any],
    output_json: Path,
    *,
    stock_selection_artifact: Mapping[str, Any],
    rotation_evidence: Mapping[str, Any],
    expected_source_fingerprints: Mapping[str, str],
    stock_selection_evidence_file: str,
    stock_selection_evidence_sha256: str,
) -> dict[str, Path]:
    validate_computed_result(
        internal,
        stock_selection_artifact=stock_selection_artifact,
        rotation_evidence=rotation_evidence,
        expected_source_fingerprints=expected_source_fingerprints,
        stock_selection_evidence_file=stock_selection_evidence_file,
        stock_selection_evidence_sha256=stock_selection_evidence_sha256,
    )
    output_json = Path(output_json)
    result = internal["result"]
    csv_paths = {
        "arm_summary": output_json.parent / ARM_SUMMARY_FILE,
        "transform": output_json.parent / TRANSFORM_FILE,
        "monthly": output_json.parent / MONTHLY_FILE,
    }
    csv_texts = {
        "arm_summary": _csv_text(_arm_summary_rows(result)),
        "transform": _csv_text(_transform_rows(result)),
        "monthly": _csv_text(_monthly_rows(result)),
    }
    evidence_files = [
        {
            "path": csv_paths[key].name,
            "sha256": hashlib.sha256(csv_texts[key].encode("utf-8")).hexdigest(),
        }
        for key in ("arm_summary", "transform", "monthly")
    ]
    evidence = {
        "schema": SCHEMA,
        "status": "EXPLORATORY_RECONSTRUCTED_HISTORY_RESEARCH",
        "window": ["2015-01-01", "2026-12-14"],
        "capital_inr": 1_000_000.0,
        "cost_levels_bps": [25, 50],
        "panel": "corrected_nifty500",
        "result": result,
        "definitions": {
            "arms": "frozen Rotation-4 engine with only a post-review target-weight transform: PROFIT_TRIM_TRAIL20_15 caps held target weight at 5% when trailing 20-session return >= +15%; EXIT_TRAIL20_LOSS_10 removes held target when trailing 20-session return <= -10%; RETAIN_TOP20_REPLACEMENT swaps lowest-ranked new target for highest-ranked held incumbent in raw rank 11-20 at same weight",
            "trailing_return": "amended feature-panel adjusted close at review T divided by adjusted close 20 exchange sessions earlier minus one over the complete aligned 21-session span; missing/misaligned/non-finite history or retained uncertain corporate-action evidence leaves target unchanged and is counted",
            "monthly_attribution": "existing FIFO monthly attribution reconciling NAV change to existing/new components minus fees and rolling month-end NAV to replay ending equity; open-holdings contribution is unrealized_change_existing + unrealized_new_end, month-end holdings/invested from daily reconstruction; losing-month recovery sessions count future sessions to return to pre-month NAV or null",
            "gates": "same predeclared continuation gates as Phase 3.1-3.2 (both costs DD<=25%, CAGR>=15%, no >=1pp regression, >=1pp improvement at 25 bps; BLOCKED fail-closed); no promotion",
            "provenance": "single-step in-process run publishes artifacts directly with no untrusted partial-input render CLI; internal validation anchors retained stock-selection/rotation evidence, exact 78-module retained/83 runtime source fingerprints, baseline hashes/metrics, recomputed arm gates, monthly reconciliation/open-holding fields and CSV hashes before atomic staging; strict finite JSON input",
        },
        "disclosures": {
            "research_only": True,
            "promotion": "none; all arms require separate future validation",
            "partial_2026": "December 2026 through 14 December is partial and isolated",
            "membership": "reconstructed, incomplete dated membership; static October 2026 Industry proxy; not point-in-time or walk-forward",
            "corporate_actions": "partial retained action/lock evidence",
            "no_portfolio_claim": "historical exploratory research only; no scheduled paper/broker/live change",
        },
        "evidence_files": evidence_files,
        "metadata": {
            "source_fingerprints": internal["source_fingerprints"],
            "stock_selection_evidence": internal["stock_selection_evidence"],
            "internal_schema": INTERNAL_SCHEMA,
        },
    }
    json_text = json.dumps(evidence, indent=2, sort_keys=True, allow_nan=False) + "\n"
    markdown_text = _markdown_text(evidence)
    markdown_path = output_json.with_suffix(".md")
    items: list[tuple[Path, str]] = [
        (csv_paths[key], csv_texts[key])
        for key in ("arm_summary", "transform", "monthly")
    ]
    items.extend([(output_json, json_text), (markdown_path, markdown_text)])
    _atomic_write_all(items)
    return {
        "json": output_json,
        "markdown": markdown_path,
        **csv_paths,
    }
