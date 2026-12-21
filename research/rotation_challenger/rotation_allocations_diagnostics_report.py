"""CSV and readable Markdown renderer for rotation experiment diagnostics."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

PANEL_ORDER = ("corrected_nifty500", "symmetric_nifty500", "symmetric_nifty200")
PANEL_TITLES = {
    "corrected_nifty500": "Corrected Nifty 500",
    "symmetric_nifty500": "Symmetric reconstructed Nifty 500",
    "symmetric_nifty200": "Symmetric reconstructed Nifty 200",
}
COSTS = ("25", "50")
VARIANTS = (
    "Rotation-1",
    "Rotation-2",
    "Rotation-3",
    "Rotation-4",
    "Rotation-5",
    "Rotation-6",
    "Rotation-10",
)


def _g(mapping: Any, *keys: str, default: Any = None) -> Any:
    current = mapping
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return default
        current = current[key]
    return current


def _fmt(value: Any, digits: int = 2, suffix: str = "") -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        return f"{value:,.{digits}f}{suffix}"
    return str(value) + suffix


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("")
        return
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def issuer_identity_rows(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for panel_id in PANEL_ORDER:
        panel = _g(evidence, "panels", panel_id)
        if not panel:
            continue
        for cost in COSTS:
            for variant in VARIANTS:
                row = _g(panel, "results", cost, variant)
                if not row:
                    continue
                ident = row["issuer_identity"]
                rows.append(
                    {
                        "panel": panel_id,
                        "universe": panel.get("universe"),
                        "cost_bps": int(cost),
                        "variant": variant,
                        "allocations": row["allocations"],
                        "issuer_code_definition": ident["definition"],
                        "validated_symbols": ident["validated_symbols"],
                        "distinct_issuers": ident["distinct_issuers"],
                        "symbols_sharing_issuer": ident["symbols_sharing_issuer"],
                        "issuers_with_multiple_symbols": ident[
                            "symbols_sharing_issuer"
                        ],
                        "average_unique_symbols_held": ident[
                            "average_unique_symbols_held"
                        ],
                        "maximum_unique_symbols_held": ident[
                            "maximum_unique_symbols_held"
                        ],
                        "average_unique_issuers_held": ident[
                            "average_unique_issuers_held"
                        ],
                        "maximum_unique_issuers_held": ident[
                            "maximum_unique_issuers_held"
                        ],
                        "average_allocation_positions_held": ident[
                            "average_allocation_positions_held"
                        ],
                        "maximum_allocation_positions_held": ident[
                            "maximum_allocation_positions_held"
                        ],
                        "maximum_symbol_concentration_pct": ident[
                            "maximum_symbol_concentration_pct"
                        ],
                        "maximum_issuer_concentration_pct": ident[
                            "maximum_issuer_concentration_pct"
                        ],
                        "maximum_sector_and_industry_proxy_concentration_pct": ident[
                            "maximum_sector_and_industry_proxy_concentration_pct"
                        ],
                        "average_symbols_held_in_multiple_allocations": ident[
                            "average_symbols_held_in_multiple_allocations"
                        ],
                        "maximum_symbols_held_in_multiple_allocations": ident[
                            "maximum_symbols_held_in_multiple_allocations"
                        ],
                        "average_issuers_held_in_multiple_allocations": ident[
                            "average_issuers_held_in_multiple_allocations"
                        ],
                        "maximum_issuers_held_in_multiple_allocations": ident[
                            "maximum_issuers_held_in_multiple_allocations"
                        ],
                    }
                )
    return rows


def position_overhang_rows(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for panel_id in PANEL_ORDER:
        panel = _g(evidence, "panels", panel_id)
        if not panel:
            continue
        for cost in COSTS:
            for variant in VARIANTS:
                row = _g(panel, "results", cost, variant)
                if not row:
                    continue
                overhang = row["position_overhang"]
                detail = overhang["max_day_detail"]
                max_dates = overhang.get("maximum_days", [])
                max_dates_label = (
                    f"{len(max_dates)} sessions: {max_dates[0]} .. {max_dates[-1]}"
                    if len(max_dates) > 5
                    else ";".join(max_dates)
                )
                rows.append(
                    {
                        "panel": panel_id,
                        "cost_bps": int(cost),
                        "variant": variant,
                        "kind": "summary",
                        "label": "max_day",
                        "day": overhang["maximum_day"],
                        "maximum_days": max_dates_label,
                        "nominal_target_positions": overhang[
                            "nominal_target_positions"
                        ],
                        "allocation_positions": overhang[
                            "maximum_allocation_positions"
                        ],
                        "stale_positions": detail["stale_positions"],
                        "days_above_nominal_target": overhang[
                            "days_above_nominal_target"
                        ],
                        "share_of_sessions_above_nominal_pct": overhang[
                            "share_of_sessions_above_nominal_pct"
                        ],
                        "average_stale_positions_on_overhang_days": overhang[
                            "average_stale_positions_on_overhang_days"
                        ],
                        "reason": None,
                        "reason_count": None,
                        "reason_quantity": None,
                        "per_sleeve_positions": json.dumps(
                            detail["per_sleeve_positions"], sort_keys=True
                        ),
                    }
                )
                for reason, count in detail.get("stale_reason_counts", {}).items():
                    rows.append(
                        {
                            "panel": panel_id,
                            "cost_bps": int(cost),
                            "variant": variant,
                            "kind": "max_day_stale_reason",
                            "label": reason,
                            "day": overhang["maximum_day"],
                            "maximum_days": None,
                            "nominal_target_positions": overhang[
                                "nominal_target_positions"
                            ],
                            "allocation_positions": overhang[
                                "maximum_allocation_positions"
                            ],
                            "stale_positions": detail["stale_positions"],
                            "days_above_nominal_target": None,
                            "share_of_sessions_above_nominal_pct": None,
                            "average_stale_positions_on_overhang_days": None,
                            "reason": reason,
                            "reason_count": count,
                            "reason_quantity": detail.get(
                                "stale_reason_quantities", {}
                            ).get(reason),
                            "per_sleeve_positions": None,
                        }
                    )
                rows.extend(
                    {
                        "panel": panel_id,
                        "cost_bps": int(cost),
                        "variant": variant,
                        "kind": "max_day_stale_position",
                        "label": item["symbol"],
                        "day": overhang["maximum_day"],
                        "maximum_days": None,
                        "nominal_target_positions": overhang[
                            "nominal_target_positions"
                        ],
                        "allocation_positions": overhang[
                            "maximum_allocation_positions"
                        ],
                        "stale_positions": detail["stale_positions"],
                        "days_above_nominal_target": None,
                        "share_of_sessions_above_nominal_pct": None,
                        "average_stale_positions_on_overhang_days": None,
                        "reason": item["reason"],
                        "reason_count": None,
                        "reason_quantity": item["qty"],
                        "per_sleeve_positions": json.dumps(
                            {
                                "sleeve": item["sleeve"],
                                "issuer": item["issuer"],
                                "detail": {
                                    key: value
                                    for key, value in item.items()
                                    if key
                                    not in {
                                        "sleeve",
                                        "symbol",
                                        "issuer",
                                        "qty",
                                        "reason",
                                    }
                                },
                            },
                            sort_keys=True,
                        ),
                    }
                    for item in detail.get("stale_positions_detail", [])
                )
                rows.extend(
                    {
                        "panel": panel_id,
                        "cost_bps": int(cost),
                        "variant": variant,
                        "kind": "overhang_day",
                        "label": item["day"],
                        "day": item["day"],
                        "maximum_days": None,
                        "nominal_target_positions": overhang[
                            "nominal_target_positions"
                        ],
                        "allocation_positions": item["allocation_positions"],
                        "stale_positions": item["stale_positions"],
                        "days_above_nominal_target": None,
                        "share_of_sessions_above_nominal_pct": None,
                        "average_stale_positions_on_overhang_days": None,
                        "reason": None,
                        "reason_count": None,
                        "reason_quantity": None,
                        "per_sleeve_positions": None,
                    }
                    for item in overhang["top_overhang_days"]
                )
    return rows


def multi_allocation_rows(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for panel_id in PANEL_ORDER:
        panel = _g(evidence, "panels", panel_id)
        if not panel:
            continue
        for cost in COSTS:
            for variant in VARIANTS:
                row = _g(panel, "results", cost, variant)
                if not row:
                    continue
                data = row["multi_allocation_profitability"]
                for bucket, item in data[
                    "closed_sleeve_trips_by_max_concurrent_allocations"
                ].items():
                    rows.append(
                        {
                            "panel": panel_id,
                            "cost_bps": int(cost),
                            "variant": variant,
                            "section": "closed_sleeve_trips_by_max_concurrent_allocations",
                            "bucket": bucket,
                            "count": item["trips"],
                            "winners": item["winners"],
                            "win_rate_pct": item["win_rate_pct"],
                            "net_pnl_inr": item["net_pnl_inr"],
                            "net_pnl_share_pct": item["share_of_closed_pnl_pct"],
                            "share_of_total_nav_change_pct": item[
                                "share_of_total_nav_change_pct"
                            ],
                            "average_pnl_inr": item["average_pnl_inr"],
                            "return_on_bought_pct": item["return_on_bought_pct"],
                            "fees_inr": item["fees_inr"],
                            "total_bought_notional_inr": item[
                                "total_bought_notional_inr"
                            ],
                            "symbol_days": None,
                            "mean_aggregate_bucket_exposure_per_day_inr": None,
                        }
                    )
                for bucket, item in data[
                    "daily_symbol_contribution_by_concurrent_allocations"
                ].items():
                    rows.append(
                        {
                            "panel": panel_id,
                            "cost_bps": int(cost),
                            "variant": variant,
                            "section": "daily_symbol_contribution_by_concurrent_allocations",
                            "bucket": bucket,
                            "count": item["symbol_days"],
                            "winners": None,
                            "win_rate_pct": None,
                            "net_pnl_inr": item["net_pnl_contribution_inr"],
                            "net_pnl_share_pct": item["share_of_total_nav_change_pct"],
                            "share_of_total_nav_change_pct": item[
                                "share_of_total_nav_change_pct"
                            ],
                            "average_pnl_inr": None,
                            "return_on_bought_pct": None,
                            "fees_inr": None,
                            "total_bought_notional_inr": None,
                            "symbol_days": item["symbol_days"],
                            "mean_aggregate_bucket_exposure_per_day_inr": item[
                                "mean_aggregate_bucket_exposure_per_day_inr"
                            ],
                        }
                    )
                for bucket, item in data[
                    "symbol_lifetime_contribution_by_max_concurrent_allocations"
                ].items():
                    rows.append(
                        {
                            "panel": panel_id,
                            "cost_bps": int(cost),
                            "variant": variant,
                            "section": "symbol_lifetime_contribution_by_max_concurrent_allocations",
                            "bucket": bucket,
                            "count": item["symbols"],
                            "winners": item["winners"],
                            "win_rate_pct": (
                                100.0 * item["winners"] / item["symbols"]
                                if item["symbols"]
                                else None
                            ),
                            "net_pnl_inr": item["net_pnl_inr"],
                            "net_pnl_share_pct": item["share_of_total_nav_change_pct"],
                            "share_of_total_nav_change_pct": item[
                                "share_of_total_nav_change_pct"
                            ],
                            "average_pnl_inr": item["average_pnl_inr"],
                            "return_on_bought_pct": None,
                            "fees_inr": None,
                            "total_bought_notional_inr": None,
                            "symbol_days": None,
                            "mean_aggregate_bucket_exposure_per_day_inr": None,
                        }
                    )
    return rows


def repeat_qualification_rows(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for panel_id in PANEL_ORDER:
        panel = _g(evidence, "panels", panel_id)
        if not panel:
            continue
        for cost in COSTS:
            for variant in VARIANTS:
                row = _g(panel, "results", cost, variant)
                if not row:
                    continue
                data = row["repeated_qualification_accumulation"]
                groups = {
                    "all": {"all": data["closed_trips_all"]},
                    "repeated_qualification": data[
                        "closed_trips_by_repeated_qualification"
                    ],
                    "accumulation": data["closed_trips_by_accumulation"],
                    "combination": data["closed_trips_by_combination"],
                    "entry_type": data["closed_trips_by_entry_type"],
                }
                for grouping, buckets in groups.items():
                    for bucket, item in buckets.items():
                        rows.append(
                            {
                                "panel": panel_id,
                                "cost_bps": int(cost),
                                "variant": variant,
                                "grouping": grouping,
                                "bucket": bucket,
                                "unit": "closed_sleeve_trips",
                                "count": item["trips"],
                                "winners": item["winners"],
                                "win_rate_pct": item["win_rate_pct"],
                                "net_pnl_inr": item["net_pnl_inr"],
                                "share_of_closed_pnl_pct": item[
                                    "share_of_closed_pnl_pct"
                                ],
                                "share_of_total_nav_change_pct": item[
                                    "share_of_total_nav_change_pct"
                                ],
                                "average_pnl_inr": item["average_pnl_inr"],
                                "return_on_bought_pct": item["return_on_bought_pct"],
                                "fees_inr": item["fees_inr"],
                                "total_bought_notional_inr": item[
                                    "total_bought_notional_inr"
                                ],
                                "average_holding_sessions": item[
                                    "average_holding_sessions"
                                ],
                            }
                        )
                for bucket, item in data["open_positions"].items():
                    rows.append(
                        {
                            "panel": panel_id,
                            "cost_bps": int(cost),
                            "variant": variant,
                            "grouping": "open_positions",
                            "bucket": bucket,
                            "unit": "open_sleeve_positions",
                            "count": item["positions"],
                            "winners": item["winners"],
                            "win_rate_pct": (
                                100.0 * item["winners"] / item["positions"]
                                if item["positions"]
                                else None
                            ),
                            "net_pnl_inr": item["net_pnl_inr"],
                            "share_of_closed_pnl_pct": None,
                            "share_of_total_nav_change_pct": None,
                            "average_pnl_inr": (
                                item["net_pnl_inr"] / item["positions"]
                                if item["positions"]
                                else None
                            ),
                            "return_on_bought_pct": None,
                            "fees_inr": item["fees_inr"],
                            "total_bought_notional_inr": None,
                            "average_holding_sessions": None,
                        }
                    )
    return rows


def _r4(evidence: dict[str, Any], panel_id: str, cost: str) -> dict[str, Any]:
    return _g(evidence, "panels", panel_id, "results", cost, "Rotation-4", default={})


def render_markdown(evidence: dict[str, Any]) -> str:  # noqa: C901 - report template
    lines = [
        "# Rotation allocation diagnostics · identity, overhang, overlap and repetition",
        "",
        "**Status: exploratory reconstructed research diagnostics. Separate from original strategy logic; no ranking, sizing, exposure, exit or cost rule changed and no promotion follows.**",
        "",
        "Primary evidence: corrected Nifty 500; secondary: matched reconstructed symmetric Nifty 500/Nifty 200. Costs: 25 bps standard modeled scenario and 50 bps (+25 bps stress) scenario. These diagnostics inspect the completed Rotation-4 and variant replays; they do not feed selection or execution.",
        "",
        "## 1. Validated issuer identities and concentration",
        "",
        "Every held symbol is mapped through a checksum-valid ISIN to its validated NSE issuer code (`ISIN[3:7]`). Company counts and concentration below aggregate securities sharing an issuer code, rather than counting ticker symbols alone. Symbols with missing or invalid ISIN would fail closed; all held identities passed. The validated symbol/issuer counts cover the panel context's full validated security-ID map, so a mapped symbol need not be held in every replay.",
        "",
        "The rotating experiment applies the two-per-Industry-per-sleeve label on the static October 2026 Industry snapshot and does not apply the pooled planner's 25% portfolio sector cap. The maximum sector/industry proxy concentration column is a descriptive diagnostic on raw daily holdings, not an enforced limit.",
        "",
        "| Panel | Cost | Validated symbols / issuers | Avg symbols / issuers held | Max symbols / issuers held | Max allocation positions | Max symbol conc % | Max issuer conc % | Max sector/industry proxy conc % | Max symbol / issuer multi-allocation holdings |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for panel_id in PANEL_ORDER:
        for cost in COSTS:
            item = _g(
                evidence,
                "panels",
                panel_id,
                "results",
                cost,
                "Rotation-4",
                default=None,
            )
            if not item:
                continue
            ident = item["issuer_identity"]
            lines.append(
                f"| {PANEL_TITLES[panel_id]} | {cost} | {ident['validated_symbols']} / {ident['distinct_issuers']} "
                f"(multi-symbol issuers: {ident['symbols_sharing_issuer']}) | "
                f"{_fmt(ident['average_unique_symbols_held'])} / {_fmt(ident['average_unique_issuers_held'])} | "
                f"{ident['maximum_unique_symbols_held']} / {ident['maximum_unique_issuers_held']} | "
                f"{_fmt(ident['average_allocation_positions_held'])} avg / {ident['maximum_allocation_positions_held']} max | "
                f"{_fmt(ident['maximum_symbol_concentration_pct'])} | {_fmt(ident['maximum_issuer_concentration_pct'])} | "
                f"{_fmt(ident['maximum_sector_and_industry_proxy_concentration_pct'])} | "
                f"{ident['maximum_symbols_held_in_multiple_allocations']} / {ident['maximum_issuers_held_in_multiple_allocations']} |"
            )
    lines += [
        "",
        "All-variant issuer counts, concentration and multi-allocation counts are in `rotation_allocations_issuer_identity.csv`; symbol-level and issuer-level maxima match wherever one symbol maps to one issuer.",
        "",
        "## 2. Why Rotation-4 held more than 40 allocation positions",
        "",
        "Nominal target capacity is four sleeves × ten names = 40 sleeve-symbol positions. Holdings can exceed this when a sleeve holds a symbol that is no longer in the latest applicable review target. The table and stale-reason breakdown below identify every excess position on the maximum day from actual replay targets, fills, locks, actions, transfer/corporate-action evidence, missing quotes and liquidity capacity. No position is double-counted.",
        "",
    ]
    for panel_id in PANEL_ORDER:
        for cost in COSTS:
            item = _g(
                evidence,
                "panels",
                panel_id,
                "results",
                cost,
                "Rotation-4",
                default=None,
            )
            if not item:
                continue
            over = item["position_overhang"]
            detail = over["max_day_detail"]
            max_dates = over.get("maximum_days", [])
            max_dates_label = (
                f"{len(max_dates)} sessions ({max_dates[0]} through {max_dates[-1]})"
                if len(max_dates) > 5
                else ", ".join(max_dates)
            )
            lines += [
                f"### {PANEL_TITLES[panel_id]} · cost {cost} bps · maximum day {over['maximum_day']}",
                "",
                f"- Maximum allocation positions: **{over['maximum_allocation_positions']}** (nominal {over['nominal_target_positions']}; excess {over['maximum_allocation_positions'] - over['nominal_target_positions']}); maximum reached on {max_dates_label}.",
                f"- Sessions above nominal target: **{over['days_above_nominal_target']} / {item['sessions']}** ({_fmt(over['share_of_sessions_above_nominal_pct'])}%); average stale positions on those sessions {_fmt(over['average_stale_positions_on_overhang_days'])}.",
                f"- On the maximum day: allocation positions {detail['allocation_positions']}, stale {detail['stale_positions']}, active target positions {detail['allocation_positions'] - detail['stale_positions']}, unique symbols {detail['unique_symbols']}, unique issuers {detail['unique_issuers']}; per sleeve {detail['per_sleeve_positions']}.",
                f"- Stale reasons on that day: {detail.get('stale_reason_counts', {})}.",
                "",
            ]
            stale_detail = detail.get("stale_positions_detail", [])
            if stale_detail and panel_id == "corrected_nifty500" and cost == "25":
                lines += [
                    "Stale positions on the maximum day (sleeve / symbol / issuer / quantity / reason / drop review):",
                    "",
                    "| Sleeve | Symbol | Issuer | Qty | Reason | Last target review | Drop review | Missing review close |",
                    "|---|---|---|---:|---|---|---|---|",
                ]
                for item in stale_detail:
                    lines.append(
                        f"| {item['sleeve']} | {item['symbol']} | {item.get('issuer')} | {_fmt(item['qty'], 0)} | {item['reason']} | "
                        f"{item.get('last_target_review', 'n/a')} | {item.get('drop_review', 'n/a')} | {item.get('missing_review_close', 'n/a')} |"
                    )
                lines.append("")
    lines += [
        "Reason definitions: `partial_exit_residual` means at least one sell fill occurred after the drop review but some quantity remained; `locked_symbol_blocked_sell` means a lock overlapped a session after the drop; `missing_close_on_review` means the corrected EQ execution series had no close on the review session that removed the symbol (for example non-EQ/BE-series periods or quote gaps), so the engine's quoted-book plan did not create a sell order; `missing_open_quote_deferred` means no execution open existed; `liquidity_capacity_blocked` means 0.5% participation capacity was zero; `share_action_cancelled_sell`/`bonus_restricted_units` identify corporate-action barriers; `transferred_or_successor_holding`/`never_in_review_targets` capture transfer or target-history cases. A reason is assigned once per stale position on the maximum day, so the counts sum exactly to stale positions.",
        "",
        "`rotation_allocations_position_overhang.csv` contains maximum-day details, per-position stale reasons, stale reason counts/quantities, per-sleeve counts and top overhang sessions for every panel/cost/variant.",
        "",
        "## 3. Profitability by number of allocations holding a stock",
        "",
        "Three complementary lenses avoid confusing event, position and symbol: (a) sleeve-level closed trips grouped by the maximum number of sleeves holding that symbol concurrently during the trip; (b) daily exact symbol contribution to NAV change when held in 1–4 sleeves concurrently; (c) symbol lifetime contribution grouped by maximum simultaneous sleeves. Closed and open P&L reconcile to NAV change.",
        "",
        "### Corrected Nifty 500 · Rotation-4 · 25 bps",
        "",
    ]
    corrected = _r4(evidence, "corrected_nifty500", "25")
    if corrected:
        multi = corrected["multi_allocation_profitability"]
        lines += [
            "| Concurrent allocations (max during trip) | Closed sleeve trips | Winners | Win % | Net P&L ₹ | Share of closed P&L % | Avg return on bought % |",
            "|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for bucket, item in multi[
            "closed_sleeve_trips_by_max_concurrent_allocations"
        ].items():
            lines.append(
                f"| {bucket} | {item['trips']} | {item['winners']} | {_fmt(item['win_rate_pct'])} | "
                f"{_fmt(item['net_pnl_inr'], 0)} | {_fmt(item['share_of_closed_pnl_pct'])} | {_fmt(item['return_on_bought_pct'])} |"
            )
        lines += [
            "",
            "| Concurrent allocations (daily) | Symbol-days | Net contribution ₹ | Share of total NAV change % | Mean aggregate bucket exposure per day ₹ |",
            "|---:|---:|---:|---:|---:|",
        ]
        for bucket, item in multi[
            "daily_symbol_contribution_by_concurrent_allocations"
        ].items():
            lines.append(
                f"| {bucket} | {item['symbol_days']} | {_fmt(item['net_pnl_contribution_inr'], 0)} | "
                f"{_fmt(item['share_of_total_nav_change_pct'])} | {_fmt(item['mean_aggregate_bucket_exposure_per_day_inr'], 0)} |"
            )
        lines += [
            "",
            "| Max concurrent allocations (symbol lifetime) | Symbols | Winners | Net P&L ₹ | Share of total NAV change % |",
            "|---:|---:|---:|---:|---:|",
        ]
        for bucket, item in multi[
            "symbol_lifetime_contribution_by_max_concurrent_allocations"
        ].items():
            lines.append(
                f"| {bucket} | {item['symbols']} | {item['winners']} | {_fmt(item['net_pnl_inr'], 0)} | "
                f"{_fmt(item['share_of_total_nav_change_pct'])} |"
            )
    lines += [
        "",
        "All panel/cost/variant overlap tables are in `rotation_allocations_multi_allocation_profitability.csv`.",
        "",
        "## 4. Repeated qualification and accumulation in Rotation-4",
        "",
        "A repeated-qualification trip appears in the unchanged scanner shortlist on at least two decision closes while held (including entry decision). An accumulated trip has at least two BUY fills for the same sleeve/symbol trip (initial entry plus at least one add before a flat exit). Both are descriptive tags on completed trips and never change selection. Open positions are reported separately and included in reconciliation.",
        "",
    ]
    for panel_id in PANEL_ORDER:
        for cost in COSTS:
            item = _g(
                evidence,
                "panels",
                panel_id,
                "results",
                cost,
                "Rotation-4",
                default=None,
            )
            if not item:
                continue
            rep = item["repeated_qualification_accumulation"]
            rec = rep["reconciliation"]
            lines += [
                f"### {PANEL_TITLES[panel_id]} · Rotation-4 · cost {cost} bps",
                "",
                f"Reconciliation: closed trips ₹{_fmt(rec['closed_trip_pnl_inr'], 2)} + open positions ₹{_fmt(rec['open_position_net_pnl_inr'], 2)} = ₹{_fmt(rec['closed_trip_pnl_inr'] + rec['open_position_net_pnl_inr'], 2)} vs NAV change ₹{_fmt(rec['total_nav_change_inr'], 2)} (difference ₹{_fmt(rec['difference_inr'], 6)}; max daily reconciliation error ₹{_fmt(rec['max_daily_reconciliation_error_inr'], 6)}).",
                "",
                "| Group | Bucket | Trips | Win % | Net P&L ₹ | Share of closed P&L % | Share of total NAV change % | Avg P&L ₹ | Return on bought % |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
            groups = {
                "all": {"all": rep["closed_trips_all"]},
                "repeated_qualification": rep["closed_trips_by_repeated_qualification"],
                "accumulation": rep["closed_trips_by_accumulation"],
                "combination": rep["closed_trips_by_combination"],
                "entry_type": rep["closed_trips_by_entry_type"],
            }
            for grouping, buckets in groups.items():
                for bucket, row in buckets.items():
                    lines.append(
                        f"| {grouping} | {bucket} | {row['trips']} | {_fmt(row['win_rate_pct'])} | "
                        f"{_fmt(row['net_pnl_inr'], 0)} | {_fmt(row['share_of_closed_pnl_pct'])} | "
                        f"{_fmt(row['share_of_total_nav_change_pct'])} | {_fmt(row['average_pnl_inr'], 0)} | "
                        f"{_fmt(row['return_on_bought_pct'])} |"
                    )
            open_all = rep["open_positions"]["all"]
            lines += [
                "",
                f"Open positions at cutoff: {open_all['positions']} sleeve positions, net P&L ₹{_fmt(open_all['net_pnl_inr'], 2)} (unrealized ₹{_fmt(open_all['unrealized_pnl_inr'], 2)}, partial realized ₹{_fmt(open_all['realized_partial_pnl_inr'], 2)}).",
                "",
            ]
    lines += [
        "## Variant comparison for repeated qualification and accumulation (corrected Nifty 500, 25 bps)",
        "",
        "| Variant | Closed P&L ₹ | Repeated qualification trips / share of P&L % / win % | Non-repeated trips / share % / win % | Accumulated trips / share % / win % | Non-accumulated trips / share % / win % | Both repeat+accum trips / P&L ₹ |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for variant in VARIANTS:
        item = _g(
            evidence,
            "panels",
            "corrected_nifty500",
            "results",
            "25",
            variant,
            default=None,
        )
        if not item:
            continue
        rep = item["repeated_qualification_accumulation"]
        rt = rep["closed_trips_by_repeated_qualification"]
        ac = rep["closed_trips_by_accumulation"]
        bo = rep["closed_trips_by_combination"].get("both", {})
        lines.append(
            f"| {variant} | {_fmt(rep['closed_trips_all']['net_pnl_inr'], 0)} | "
            f"{rt.get('true', {}).get('trips', 0)} / {_fmt(rt.get('true', {}).get('share_of_closed_pnl_pct'))} / {_fmt(rt.get('true', {}).get('win_rate_pct'))} | "
            f"{rt.get('false', {}).get('trips', 0)} / {_fmt(rt.get('false', {}).get('share_of_closed_pnl_pct'))} / {_fmt(rt.get('false', {}).get('win_rate_pct'))} | "
            f"{ac.get('true', {}).get('trips', 0)} / {_fmt(ac.get('true', {}).get('share_of_closed_pnl_pct'))} / {_fmt(ac.get('true', {}).get('win_rate_pct'))} | "
            f"{ac.get('false', {}).get('trips', 0)} / {_fmt(ac.get('false', {}).get('share_of_closed_pnl_pct'))} / {_fmt(ac.get('false', {}).get('win_rate_pct'))} | "
            f"{bo.get('trips', 0)} / {_fmt(bo.get('net_pnl_inr'), 0)} |"
        )
    lines += [
        "",
        "All panel/cost/variant repeated-qualification, accumulation, combination, entry-type and open-position rows are in `rotation_allocations_repeat_qualification.csv`.",
        "",
        "## Evidence files and limitations",
        "",
        "- `rotation_allocations_diagnostics_v1.json` — complete machine-readable diagnostics, source and input fingerprints",
        "- `rotation_allocations_diagnostics_v1.md` — this report",
        "- `rotation_allocations_issuer_identity.csv` — validated issuer counts, concentration and multi-allocation holdings",
        "- `rotation_allocations_position_overhang.csv` — maximum-day explanations and top overhang sessions",
        "- `rotation_allocations_multi_allocation_profitability.csv` — trip, daily-contribution and symbol-lifetime overlap metrics",
        "- `rotation_allocations_repeat_qualification.csv` — repeated qualification, accumulation, combination, entry-type and open-position metrics",
        "",
        "These are retrospective exploratory diagnostics on reconstructed history, with incomplete point-in-time membership and static October 2026 Industry classification used for the two-per-industry-per-sleeve label and reported sector-proxy concentration diagnostics (no portfolio-wide 25% sector cap is applied in the rotating experiment). Payment/cost, corporate-action, gap-mark and execution assumptions are identical to the main rotation experiment and every replay hash is verified against that evidence. Repeated qualification and accumulation are observational associations, not causal effects or a promoted rule.",
    ]
    return "\n".join(lines) + "\n"


def write_artifacts(evidence: dict[str, Any], output_json: Path) -> dict[str, Path]:
    output_json = Path(output_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    prefix = output_json.with_suffix("")
    paths = {
        "json": output_json,
        "markdown": output_json.with_suffix(".md"),
        "issuer_identity": prefix.parent / "rotation_allocations_issuer_identity.csv",
        "position_overhang": prefix.parent
        / "rotation_allocations_position_overhang.csv",
        "multi_allocation": prefix.parent
        / "rotation_allocations_multi_allocation_profitability.csv",
        "repeat_qualification": prefix.parent
        / "rotation_allocations_repeat_qualification.csv",
    }
    output_json.write_text(
        json.dumps(evidence, sort_keys=False, separators=(",", ":"), allow_nan=False)
        + "\n"
    )
    paths["markdown"].write_text(render_markdown(evidence))
    _write_csv(paths["issuer_identity"], issuer_identity_rows(evidence))
    _write_csv(paths["position_overhang"], position_overhang_rows(evidence))
    _write_csv(paths["multi_allocation"], multi_allocation_rows(evidence))
    _write_csv(paths["repeat_qualification"], repeat_qualification_rows(evidence))
    return paths
