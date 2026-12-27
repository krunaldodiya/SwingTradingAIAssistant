"""CSV/Markdown publication for the Phase 3.6-3.8 risk/pooled/financial milestone."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import tempfile
from collections.abc import Mapping, Sequence
from contextlib import suppress
from datetime import date
from pathlib import Path
from typing import Any

import phase3_backtest as backtest
import phase3_risk_pooled as risk_pooled
import phase3_selection_timing as selection_timing

SCHEMA = "phase3-risk-pooled-financial@v1"
INTERNAL_SCHEMA = "phase3-risk-pooled-computed@v1"
ARM_SUMMARY_FILE = "phase3_risk_arm_summary.csv"
POOLED_FILE = "phase3_pooled_comparison.csv"
FINANCIAL_FILE = "phase3_financial_evidence_boundary.csv"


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
        _require(isinstance(block, Mapping), f"{label}: missing bootstrap {key}")
        for field in ("observed", "ci95_low", "ci95_high"):
            _require(
                _finite(block.get(field)),
                f"{label}: non-finite bootstrap {key}.{field}",
            )
        _require(
            float(block["ci95_low"]) <= float(block["ci95_high"]),
            f"{label}: inverted bootstrap {key}",
        )
        _require(
            abs(float(block["observed"]) - float(expected)) <= 0.01,
            f"{label}: bootstrap observed differs for {key}",
        )


def _validate_transform_stats(stats: Any, label: str) -> None:
    _require(isinstance(stats, Mapping), f"{label}: missing transform stats")
    _require(
        set(stats) == set(risk_pooled.new_transform_stats()),
        f"{label}: transform stats keys mismatch",
    )
    for key in ("reviews", "triggers", "unavailable_history", "zero_volatility"):
        _require(
            isinstance(stats[key], int)
            and not isinstance(stats[key], bool)
            and stats[key] >= 0,
            f"{label}: invalid {key}",
        )
    _require(stats["reviews"] == 2961, f"{label}: reviews mismatch")
    changed = stats["changed_days"]
    _require(
        isinstance(changed, list) and all(isinstance(day, str) for day in changed),
        f"{label}: invalid changed_days",
    )
    _require(len(changed) == len(set(changed)), f"{label}: duplicate changed days")
    for text in changed:
        try:
            day_value = date.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"{label}: invalid changed day {text}") from exc
        _require(
            date(2015, 1, 1) <= day_value <= date(2026, 12, 14),
            f"{label}: changed day outside window",
        )
    _require(len(changed) <= stats["reviews"], f"{label}: changed days exceed reviews")
    _require(
        len(changed) <= stats["triggers"], f"{label}: changed days exceed triggers"
    )
    _require(
        (stats["triggers"] == 0) == (not changed), f"{label}: trigger/day mismatch"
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
        )
        and sum(by_year.values()) == stats["triggers"],
        f"{label}: invalid by_year",
    )
    expected_years: dict[str, int] = {}
    for text in changed:
        year = str(date.fromisoformat(text).year)
        expected_years[year] = expected_years.get(year, 0) + 1
    _require(
        all(by_year.get(year, 0) >= count for year, count in expected_years.items()),
        f"{label}: by_year below day counts",
    )


def _validate_metrics(metrics: Any, expected_keys: set[str], label: str) -> None:
    _require(
        isinstance(metrics, Mapping) and set(metrics) == expected_keys,
        f"{label}: metric keys mismatch",
    )
    for key in (
        "ending_equity_inr",
        "net_cagr_pct",
        "win_rate_pct",
        "max_drawdown_pct",
    ):
        _require(_finite(metrics.get(key)), f"{label}: non-finite {key}")
    _require(
        0 <= float(metrics["win_rate_pct"]) <= 100
        and 0 <= float(metrics["max_drawdown_pct"]) <= 100
        and float(metrics["ending_equity_inr"]) > 0,
        f"{label}: out-of-range metric",
    )
    _require(
        _is_sha256(metrics.get("nav_sha256"))
        and _is_sha256(metrics.get("fills_sha256")),
        f"{label}: invalid hashes",
    )
    annual = metrics.get("annual_return_pct")
    _require(
        isinstance(annual, Mapping) and len(annual) == 12,
        f"{label}: invalid annual returns",
    )


def _validate_arm_or_baseline(block: Mapping[str, Any], label: str) -> None:
    _require(block.get("cost_bps") in (25, 50), f"{label}: invalid cost_bps")
    metrics = block.get("metrics")
    _validate_metrics(metrics, set(metrics or {}), label)
    _require(
        block.get("annual_thresholds")
        == backtest.annual_thresholds(metrics["annual_return_pct"]),
        f"{label}: annual thresholds mismatch",
    )
    _validate_bootstrap(
        block.get("bootstrap"),
        expected_cagr=metrics["net_cagr_pct"],
        expected_dd=metrics["max_drawdown_pct"],
        label=label,
    )


def _validate_pooled_comparison(
    pooled: Any, baseline_by_cost: Mapping[str, Mapping[str, Any]]
) -> None:
    _require(isinstance(pooled, Mapping), "missing pooled comparison")
    _require(
        pooled.get("schema") == risk_pooled.POOLED_SCHEMA, "pooled schema mismatch"
    )
    _require(pooled.get("sessions") == 2961, "pooled sessions mismatch")
    _require(pooled.get("universes") == ["NIFTY_500"], "pooled universe mismatch")
    _require(
        _is_sha256(pooled.get("source_file_sha256")), "pooled source file hash missing"
    )
    pairs = pooled.get("pairs")
    _require(
        isinstance(pairs, Mapping) and set(pairs) == {"25", "50"},
        "pooled pairs missing",
    )
    pooled_metrics_by_cost: dict[str, Mapping[str, Any]] = {}
    for cost in ("25", "50"):
        pair = pairs[cost]
        _require(
            isinstance(pair, Mapping) and set(pair) == {"rotating", "pooled"},
            f"pooled pair {cost} malformed",
        )
        for role in ("rotating", "pooled"):
            m = pair[role]
            _require(
                isinstance(m, Mapping) and m.get("cost_bps") == int(cost),
                f"pooled {cost} {role}: cost mismatch",
            )
            for key in (
                "ending_equity_inr",
                "net_cagr_pct",
                "win_rate_pct",
                "max_drawdown_pct",
                "mean_exposure_pct",
                "median_exposure_pct",
                "fees_inr",
                "turnover_inr",
                "closed_round_trips",
            ):
                _require(
                    key in m and _finite(m.get(key)),
                    f"pooled {cost} {role}: invalid {key}",
                )
            _require(
                _is_sha256(m.get("nav_sha256")) and _is_sha256(m.get("fills_sha256")),
                f"pooled {cost} {role}: invalid hashes",
            )
            _require(
                isinstance(m.get("annual_return_pct"), Mapping)
                and len(m["annual_return_pct"]) == 12,
                f"pooled {cost} {role}: annual missing",
            )
        rotating = pair["rotating"]
        base = baseline_by_cost[cost]
        _require(
            rotating["nav_sha256"] == base["nav_sha256"]
            and rotating["fills_sha256"] == base["fills_sha256"]
            and _close(rotating["ending_equity_inr"], base["ending_equity_inr"], 0.01)
            and _close(rotating["net_cagr_pct"], base["net_cagr_pct"], 0.01)
            and _close(rotating["win_rate_pct"], base["win_rate_pct"], 0.01)
            and _close(rotating["max_drawdown_pct"], base["max_drawdown_pct"], 0.01),
            f"pooled {cost} rotating baseline mismatch",
        )
        pooled_metrics_by_cost[cost] = pair["pooled"]
    expected_summary = backtest.gate_summary(
        {
            cost: {
                key: pairs[cost]["rotating"][key]
                for key in ("net_cagr_pct", "win_rate_pct", "max_drawdown_pct")
            }
            for cost in ("25", "50")
        },
        {
            cost: {
                key: pairs[cost]["pooled"][key]
                for key in ("net_cagr_pct", "win_rate_pct", "max_drawdown_pct")
            }
            for cost in ("25", "50")
        },
    )
    _require(pooled.get("summary") == expected_summary, "pooled gate summary mismatch")


def _validate_financial_boundary(boundary: Any) -> None:
    _require(isinstance(boundary, Mapping), "missing financial boundary")
    _require(
        boundary.get("decision")
        == "KEEP_SEPARATE_NO_ACTIVE_FINANCIAL_ARM_INSUFFICIENT_POINT_IN_TIME_COVERAGE"
        and boundary.get("active_swing_scoring_uses_financial_evidence") is False
        and boundary.get("new_financial_arm_run") is False,
        "invalid financial boundary decision",
    )
    artifacts = boundary.get("artifacts")
    _require(
        isinstance(artifacts, list)
        and len(artifacts) == len(risk_pooled.QUALITY_ARTIFACT_FILES),
        "financial artifacts mismatch",
    )
    expected_files = set(risk_pooled.QUALITY_ARTIFACT_FILES)
    seen = set()
    for row in artifacts:
        _require(isinstance(row, Mapping), "invalid financial artifact row")
        name = row.get("file")
        _require(
            name in expected_files and name not in seen,
            "financial artifact file mismatch",
        )
        seen.add(name)
        _require(
            row.get("scope") == risk_pooled.QUALITY_SCOPE
            and row.get("window") == risk_pooled.QUALITY_WINDOW,
            f"financial {name}: scope/window mismatch",
        )
        _require(
            row.get("status") == risk_pooled.QUALITY_STATUS,
            f"financial {name}: status mismatch",
        )
        _require(_is_sha256(row.get("sha256")), f"financial {name}: hash missing")
        for key in (
            "momentum_opportunities",
            "quality_opportunities",
            "triple_available",
            "blocked_rank_dates",
        ):
            _require(
                isinstance(row.get(key), int)
                and not isinstance(row.get(key), bool)
                and row[key] >= 0,
                f"financial {name}: invalid {key}",
            )
        _require(
            row["quality_opportunities"] <= row["momentum_opportunities"],
            f"financial {name}: quality exceeds momentum",
        )
    v5 = boundary.get("v5_gate")
    _require(
        isinstance(v5, Mapping)
        and v5.get("issue") == 560
        and v5.get("revisited") is False
        and v5.get("status") == "NOT_REVISITED_VALIDATION_UNRESOLVED_ISSUE_OPEN",
        "invalid V5 gate",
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
    _require(isinstance(internal, Mapping), "invalid internal payload")
    _require(internal.get("schema") == INTERNAL_SCHEMA, "invalid internal schema")
    _require(
        internal.get("source_fingerprints") == dict(expected_source_fingerprints),
        "source fingerprints differ",
    )
    _require(isinstance(stock_selection_evidence_file, str), "invalid evidence file")
    _require(
        _is_sha256(stock_selection_evidence_sha256),
        "invalid retained stock evidence hash",
    )
    expected_meta = {
        "file": stock_selection_evidence_file,
        "sha256": stock_selection_evidence_sha256,
        "schema": stock_selection_artifact.get("schema"),
    }
    _require(
        internal.get("stock_selection_evidence") == expected_meta,
        "stock evidence metadata mismatch",
    )
    result = internal.get("result")
    _require(isinstance(result, Mapping), "missing internal result")
    try:
        json.dumps(result, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("non-finite result") from exc
    selection = selection_timing.selection_evidence(stock_selection_artifact)
    _require(
        result.get("selection_evidence") == selection, "selection evidence mismatch"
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
        _require(
            _is_sha256(result.get(key))
            and result[key] == stock_result.get(key) == rotation_panel.get(key),
            f"{key} mismatch",
        )
    retained = stock_result.get("baseline_replay_metrics", {})
    baseline_by_cost = {
        cost: backtest.compact_account_metrics(retained[cost]) for cost in ("25", "50")
    }
    _require(
        set(result.get("baseline_checks", {})) == {"25", "50"},
        "baseline checks missing",
    )
    for cost in ("25", "50"):
        check = result["baseline_checks"][cost]
        rb = retained[cost]
        _require(
            check.get("nav_sha256") == rb.get("nav_sha256")
            and check.get("fills_sha256") == rb.get("fills_sha256")
            and check.get("nav_sha256_matches_retained") is True
            and check.get("fills_sha256_matches_retained") is True
            and check.get("ending_equity_matches_retained") is True
            and check.get("fill_count", 0) > 0
            and check.get("review_event_count") == 2961
            and _close(
                check.get("ending_equity_inr"), rb.get("ending_equity_inr"), 0.01
            ),
            f"baseline checks mismatch at {cost}",
        )
        base_block = result["baseline"][cost]
        _validate_arm_or_baseline(base_block, f"baseline {cost}")
        _require(
            base_block["metrics"] == baseline_by_cost[cost],
            f"baseline metrics mismatch at {cost}",
        )
    arm = result.get("risk_arm")
    _require(isinstance(arm, Mapping), "missing risk arm")
    _require(set(arm.get("costs", {})) == {"25", "50"}, "risk arm costs missing")
    arm_metrics: dict[str, Mapping[str, Any]] = {}
    blocked: dict[str, str] = {}
    for cost in ("25", "50"):
        block = arm["costs"][cost]
        status = block.get("status")
        if status == "BLOCKED":
            reason = block.get("reason")
            _require(
                isinstance(reason, str) and bool(reason.strip()),
                f"risk {cost}: blocked reason missing",
            )
            blocked[cost] = reason
            continue
        _require(status == "COMPLETE", f"risk {cost}: invalid status")
        _require(block.get("cost_bps") == int(cost), f"risk {cost}: cost mismatch")
        _validate_transform_stats(
            block.get("transform_stats"), f"risk {cost} transform"
        )
        _validate_arm_or_baseline(block, f"risk {cost}")
        _require(
            set(block["metrics"]) == set(baseline_by_cost[cost]),
            f"risk {cost}: metric keys differ",
        )
        arm_metrics[cost] = block["metrics"]
    expected_summary = backtest.gate_summary(
        {
            cost: {
                key: baseline_by_cost[cost][key]
                for key in ("net_cagr_pct", "win_rate_pct", "max_drawdown_pct")
            }
            for cost in ("25", "50")
        },
        {
            cost: {
                key: arm_metrics[cost][key]
                for key in ("net_cagr_pct", "win_rate_pct", "max_drawdown_pct")
            }
            for cost in arm_metrics
        },
        blocked_reasons=blocked,
    )
    _require(arm.get("summary") == expected_summary, "risk arm gate summary mismatch")
    _validate_pooled_comparison(result.get("pooled_comparison"), baseline_by_cost)
    _validate_financial_boundary(result.get("financial_boundary"))


def _arm_row(
    label: str, cost: str, block: Mapping[str, Any], baseline: Mapping[str, Any] | None
) -> dict[str, Any]:
    if block.get("status") == "BLOCKED":
        return {
            "account": label,
            "cost_bps": int(cost),
            "status": "BLOCKED",
            "reason": block.get("reason"),
        }
    m = block["metrics"]
    row = {
        "account": label,
        "cost_bps": int(cost),
        "status": "COMPLETE",
        "ending_equity_inr": m["ending_equity_inr"],
        "net_cagr_pct": m["net_cagr_pct"],
        "win_rate_pct": m["win_rate_pct"],
        "max_drawdown_pct": m["max_drawdown_pct"],
        "mean_exposure_pct": m["mean_exposure_pct"],
        "median_exposure_pct": m["median_exposure_pct"],
        "sessions_95_100_pct": m["sessions_95_100_pct"],
        "fees_inr": m["fees_inr"],
        "turnover_inr": m["turnover_inr"],
        "closed_round_trips": m["closed_round_trips"],
        "drawdown_peak": m["drawdown_peak"],
        "drawdown_trough": m["drawdown_trough"],
        "drawdown_recovery": m["drawdown_recovery"],
        "drawdown_peak_to_recovery_sessions": m["drawdown_peak_to_recovery_sessions"],
        "annual_return_pct": m["annual_return_pct"],
        "annual_thresholds": block["annual_thresholds"],
        "bootstrap": block["bootstrap"],
    }
    if baseline is not None:
        row["deltas"] = {
            "net_cagr_delta_pp": m["net_cagr_pct"] - baseline["net_cagr_pct"],
            "win_rate_delta_pp": m["win_rate_pct"] - baseline["win_rate_pct"],
            "drawdown_improvement_pp": baseline["max_drawdown_pct"]
            - m["max_drawdown_pct"],
        }
    return row


def _arm_rows(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows = [
        _arm_row("BASELINE_R4", cost, result["baseline"][cost], None)
        for cost in ("25", "50")
    ]
    rows.extend(
        _arm_row(
            risk_pooled.ARM_NAME,
            cost,
            result["risk_arm"]["costs"][cost],
            result["baseline"][cost]["metrics"],
        )
        for cost in ("25", "50")
    )
    return rows


def _pooled_rows(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for cost in ("25", "50"):
        pair = result["pooled_comparison"]["pairs"][cost]
        for role in ("rotating", "pooled"):
            m = pair[role]
            rows.append(
                {
                    "comparison": "corrected_nifty500_retained_pooled_vs_rotating",
                    "cost_bps": int(cost),
                    "account": role,
                    "ending_equity_inr": m["ending_equity_inr"],
                    "net_cagr_pct": m["net_cagr_pct"],
                    "win_rate_pct": m["win_rate_pct"],
                    "max_drawdown_pct": m["max_drawdown_pct"],
                    "mean_exposure_pct": m["mean_exposure_pct"],
                    "median_exposure_pct": m["median_exposure_pct"],
                    "sessions_95_100_pct": m["sessions_95_100_pct"],
                    "fees_inr": m["fees_inr"],
                    "turnover_inr": m["turnover_inr"],
                    "closed_round_trips": m["closed_round_trips"],
                    "recovery": {
                        "peak": m["drawdown_peak"],
                        "trough": m["drawdown_trough"],
                        "recovery": m["drawdown_recovery"],
                        "peak_to_recovery_sessions": m[
                            "drawdown_peak_to_recovery_sessions"
                        ],
                    },
                    "annual_return_pct": m["annual_return_pct"],
                    "nav_sha256": m["nav_sha256"],
                    "fills_sha256": m["fills_sha256"],
                }
            )
    return rows


def _financial_rows(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "file": row["file"],
            "scope": row["scope"],
            "status": row["status"],
            "coverage_only": row["coverage_only"],
            "momentum_opportunities": row["momentum_opportunities"],
            "quality_opportunities": row["quality_opportunities"],
            "triple_available": row["triple_available"],
            "blocked_rank_dates": row["blocked_rank_dates"],
            "source_sha256": row["sha256"],
            "limitations": row["limitations"],
        }
        for row in result["financial_boundary"]["artifacts"]
    ]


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
    rows = _arm_rows(result)
    lines: list[str] = []
    add = lines.append
    add(
        "# Phase 3.6–3.8 risk-aware sizing, matched pooled deployment, financial boundary and V5 gate"
    )
    add("")
    add(
        "**Status: exploratory reconstructed-history research only (26 December 2026 IST). No promotion, default switch, scheduled paper, broker or live change; no baseline/strategy/policy change.**"
    )
    add("")
    add(
        "Window 2015-01-01–2026-12-14 (2,961 sessions, corrected Nifty 500, Rotation-4 Selective Sizing, ₹10,00,000, 25/50 bps; partial 2026 isolated)."
    )
    add("")
    add("## 3.6 Risk-aware sizing arm (`RISK_VOL_TARGET_20`)")
    add("")
    add(
        "Only a post-review target-weight transform is applied on the frozen engine: each baseline target weight is scaled by `min(1, 0.20 / trailing 20-session annualized adjusted-close volatility)`; weights never increase, no target is added/removed and freed cash stays idle. Missing/aligned/uncertain history leaves the target unchanged and is counted."
    )
    add("")
    add(
        "| Account | Cost | Ending equity ₹ | Net CAGR % | Win % | Max DD % | Recovery sessions | Mean exp % | Median exp % | 95–100% sessions | Fees ₹ | Turnover ₹ | Closed trips | Status |"
    )
    add("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for row in rows:
        if row["status"] == "BLOCKED":
            add(
                f"| {_md_cell(row['account'])} | {row['cost_bps']} | - | - | - | - | - | - | - | - | - | - | - | BLOCKED: {_md_cell(row.get('reason'))} |"
            )
            continue
        status = (
            "baseline"
            if row["account"] == "BASELINE_R4"
            else _md_cell(result["risk_arm"]["summary"]["disposition"])
        )
        if row["account"] != "BASELINE_R4":
            d = row["deltas"]
            status = f"{status}; ΔCAGR={_fmt(d['net_cagr_delta_pp'])}pp ΔWin={_fmt(d['win_rate_delta_pp'])}pp ΔDD={_fmt(d['drawdown_improvement_pp'])}pp"
        add(
            f"| {_md_cell(row['account'])} | {row['cost_bps']} | {_fmt(row.get('ending_equity_inr'))} | {_fmt(row.get('net_cagr_pct'))} | {_fmt(row.get('win_rate_pct'))} | {_fmt(row.get('max_drawdown_pct'))} | {_fmt(row.get('drawdown_peak_to_recovery_sessions'))} | {_fmt(row.get('mean_exposure_pct'))} | {_fmt(row.get('median_exposure_pct'))} | {_fmt(row.get('sessions_95_100_pct'))} | {_fmt(row.get('fees_inr'))} | {_fmt(row.get('turnover_inr'))} | {_fmt(row.get('closed_round_trips'))} | {status} |"
        )
    add("")
    arm = result["risk_arm"]
    for cost in ("25", "50"):
        block = arm["costs"][cost]
        if block.get("status") == "COMPLETE":
            s = block["transform_stats"]
            add(
                f"- {cost} bps transform: reviews={s['reviews']}, triggers={s['triggers']}, changed_days={len(s['changed_days'])}, unavailable={s['unavailable_history']}, zero_volatility={s['zero_volatility']}; failed gates={json.dumps(arm['summary']['failed_gates'])}; promotion={arm['summary']['promotion']}."
            )
        else:
            add(
                f"- {cost} bps: BLOCKED ({block.get('reason')}); failed gates={json.dumps(arm['summary']['failed_gates'])}."
            )
    add("")
    add(
        "## 3.7 Matched pooled deployment comparison (validated retained corrected full-account evidence)"
    )
    add("")
    add(
        "Reuses the retained corrected 3-notice Nifty 500 pooled and rotating full-account measurements (not a new pooled replay) on identical dates, capital, marks, ranks, caps, tariffs and cost stress; actual exposure is reported, not forcibly equalized."
    )
    add("")
    add(
        "| Cost | Account | Ending equity ₹ | Net CAGR % | Win % | Max DD % | Mean exp % | Median exp % | Fees ₹ | Turnover ₹ | Closed trips | Recovery sessions |"
    )
    add("|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    pooled_rows = _pooled_rows(result)
    for row in pooled_rows:
        add(
            f"| {row['cost_bps']} | {row['account']} | {_fmt(row['ending_equity_inr'])} | {_fmt(row['net_cagr_pct'])} | {_fmt(row['win_rate_pct'])} | {_fmt(row['max_drawdown_pct'])} | {_fmt(row['mean_exposure_pct'])} | {_fmt(row['median_exposure_pct'])} | {_fmt(row['fees_inr'])} | {_fmt(row['turnover_inr'])} | {_fmt(row['closed_round_trips'])} | {_fmt(row['recovery']['peak_to_recovery_sessions'])} |"
        )
    add("")
    add(
        f"Pooled gate disposition: `{result['pooled_comparison']['summary']['disposition']}`; failed gates={json.dumps(result['pooled_comparison']['summary']['failed_gates'])}; promotion={result['pooled_comparison']['summary']['promotion']}."
    )
    add("")
    add("## 3.8 Company financial evidence boundary and V5 gate")
    add("")
    add(
        "Company financial evidence remains separate from active swing scoring; no financial scoring or ranking arm is run. Retained coverage evidence status is `INSUFFICIENT_POINT_IN_TIME_COVERAGE` at every nonempty rank; V5 `#560` is not revisited because its failed validation remains unresolved and the issue remains open."
    )
    add("")
    add(
        "| Artifact | Scope | Status | Momentum opportunities | Quality opportunities | Triple available | Blocked rank dates | SHA-256 |"
    )
    add("|---|---|---|---:|---:|---:|---:|---|")
    for row in result["financial_boundary"]["artifacts"]:
        add(
            f"| {_md_cell(row['file'])} | {row['scope']} | {row['status']} | {_fmt(row['momentum_opportunities'])} | {_fmt(row['quality_opportunities'])} | {_fmt(row['triple_available'])} | {_fmt(row['blocked_rank_dates'])} | `{row['sha256']}` |"
        )
    add("")
    add("## Limitations")
    add("")
    add(
        "- Exploratory reconstructed corrected Nifty 500 history; incomplete point-in-time membership/identity/actions/calendar and static October 2026 Industry proxy; no unseen walk-forward validation."
    )
    add(
        "- Risk-aware sizing uses only amended feature-panel adjusted closes with complete aligned 21-session spans and fail-closed uncertain/ corporate-action handling; no redistribution, no leverage and no promotion."
    )
    add(
        "- Pooled comparison reuses retained verified corrected full-account evidence with matched inputs/costs; actual exposure differs and is reported, not equalized; no new daily-curve bootstrap is claimed for the retained comparison."
    )
    add(
        "- Company financial coverage is insufficient for point-in-time active scoring; V5 `#560` remains gated/unresolved. No benchmark alpha claim; `#592` owns benchmark reporting."
    )
    add(
        "- No promotion; every arm requires separate future validation even if a gate were met. No scheduled paper, broker, order/GTT or live change."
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
        "pooled": output_json.parent / POOLED_FILE,
        "financial": output_json.parent / FINANCIAL_FILE,
    }
    csv_texts = {
        "arm_summary": _csv_text(_arm_rows(result)),
        "pooled": _csv_text(_pooled_rows(result)),
        "financial": _csv_text(_financial_rows(result)),
    }
    evidence_files = [
        {
            "path": csv_paths[key].name,
            "sha256": hashlib.sha256(csv_texts[key].encode("utf-8")).hexdigest(),
        }
        for key in ("arm_summary", "pooled", "financial")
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
            "risk_arm": "frozen Rotation-4 engine with only a post-review target-weight transform: scale each baseline target by min(1, 0.20 / trailing 20-session annualized adjusted-close return population volatility); no increase, removal, addition or redistribution; missing/misaligned/uncertain history leaves target unchanged and is counted",
            "pooled_comparison": "validated retained corrected 3-notice Nifty 500 pooled and rotating full-account measurements from selective_sizing_corrected_comparison_v1.json at matched dates, capital, marks, ranks, caps, tariffs and 25/50 bps costs; actual exposure reported, not equalized; no new pooled replay",
            "financial_boundary": "retained quality coverage artifacts are coverage-only with INSUFFICIENT_POINT_IN_TIME_COVERAGE; company financial evidence stays separate from active swing scoring; no financial arm run; V5 #560 not revisited while failed validation unresolved",
            "gates": "same predeclared continuation gates as Phase 3.1-3.5 (both costs DD<=25%, CAGR>=15%, no >=1pp regression, >=1pp improvement at 25 bps, no >=1pp regression at 50 bps; BLOCKED fail-closed); no promotion",
            "provenance": "single-step in-process run publishes artifacts directly with no untrusted partial-input render CLI; internal validation anchors retained stock-selection/rotation/pooled/quality evidence, exact 78-module retained and 83 runtime source fingerprints, baseline hashes/metrics, arm gates/transform stats/bootstrap, pooled comparison hashes/gates and CSV hashes before atomic staging; strict finite JSON input",
        },
        "disclosures": {
            "research_only": True,
            "promotion": "none; all arms require separate future validation",
            "partial_2026": "December 2026 through 14 December is partial and isolated",
            "membership": "reconstructed incomplete dated membership; static October 2026 Industry proxy; not point-in-time or walk-forward",
            "pooled_evidence": "retained corrected pooled/rotating full-account evidence validated and compared; not a new pooled replay",
            "financial_evidence": "coverage-only insufficient point-in-time coverage; kept separate from active swing scoring; V5 #560 gated and not revisited",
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
    items = [
        (csv_paths[key], csv_texts[key])
        for key in ("arm_summary", "pooled", "financial")
    ]
    items.extend([(output_json, json_text), (markdown_path, markdown_text)])
    _atomic_write_all(items)
    return {"json": output_json, "markdown": markdown_path, **csv_paths}
