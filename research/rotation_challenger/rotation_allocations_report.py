"""Artifact, Markdown and interactive HTML reporting for allocation study."""

from __future__ import annotations

import csv
import html
import json
import statistics
from pathlib import Path
from typing import Any

VARIANTS = (
    "Rotation-1",
    "Rotation-2",
    "Rotation-3",
    "Rotation-4",
    "Rotation-5",
    "Rotation-6",
    "Rotation-10",
)
PANEL_ORDER = (
    "corrected_nifty500",
    "symmetric_nifty500",
    "symmetric_nifty200",
)
PANEL_TITLES = {
    "corrected_nifty500": "Corrected Nifty 500",
    "symmetric_nifty500": "Symmetric reconstructed Nifty 500",
    "symmetric_nifty200": "Symmetric reconstructed Nifty 200",
}
COSTS = ("25", "50")
COST_TITLES = {
    "25": "25 bps standard modeled delivery tariff",
    "50": "50 bps (standard + 25 bps stress)",
}


def _get(mapping: Any, *keys: str, default: Any = None) -> Any:
    current = mapping
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return default
        current = current[key]
    return current


CANONICAL_METRIC_COLUMNS: tuple[tuple[str, str], ...] = (
    ("canonical_total_return_pct", "total_return_pct"),
    ("canonical_cagr_pct", "cagr_pct"),
    ("canonical_ending_capital_inr", "ending_capital_inr"),
    ("canonical_net_profit_inr", "net_profit_inr"),
    ("canonical_partial_period", "partial_period"),
    ("canonical_evaluation_sessions", "evaluation_sessions"),
    ("canonical_calendar_days_inclusive", "calendar_days_inclusive"),
    ("canonical_fees_inr", "fees_inr"),
    ("canonical_turnover_inr", "turnover_inr"),
    ("canonical_max_drawdown_pct", "max_drawdown_pct"),
    ("canonical_max_drawdown_inr", "max_drawdown_inr"),
    ("canonical_drawdown_peak_date", "drawdown_peak_date"),
    ("canonical_drawdown_trough_date", "drawdown_trough_date"),
    ("canonical_drawdown_recovery_date", "drawdown_recovery_date"),
    ("canonical_drawdown_recovered", "drawdown_recovered"),
    ("canonical_drawdown_peak_is_initial_capital", "drawdown_peak_is_initial_capital"),
    ("canonical_drawdown_peak_to_trough_sessions", "drawdown_peak_to_trough_sessions"),
    (
        "canonical_drawdown_trough_to_recovery_sessions",
        "drawdown_trough_to_recovery_sessions",
    ),
    (
        "canonical_drawdown_peak_to_recovery_sessions",
        "drawdown_peak_to_recovery_sessions",
    ),
    ("canonical_annualized_volatility_pct", "annualized_volatility_pct"),
    ("canonical_ulcer_index_pct", "ulcer_index_pct"),
    ("canonical_worst_day_return_pct", "worst_day_return_pct"),
    ("canonical_worst_month_return_pct", "worst_month_return_pct"),
    ("canonical_cvar_95_daily_pct", "cvar_95_daily_pct"),
    ("canonical_sharpe_ratio", "sharpe_ratio"),
    ("canonical_sortino_ratio", "sortino_ratio"),
    ("canonical_calmar_ratio", "calmar_ratio"),
    ("canonical_closed_trades", "closed_trades"),
    ("canonical_winning_trades", "winning_trades"),
    ("canonical_losing_trades", "losing_trades"),
    ("canonical_breakeven_trades", "breakeven_trades"),
    ("canonical_open_positions", "open_positions"),
    ("canonical_fills", "fills"),
    ("canonical_win_rate_pct", "win_rate_pct"),
    ("canonical_average_winning_trade_inr", "average_winning_trade_inr"),
    ("canonical_average_losing_trade_inr", "average_losing_trade_inr"),
    ("canonical_median_winning_trade_inr", "median_winning_trade_inr"),
    ("canonical_median_losing_trade_inr", "median_losing_trade_inr"),
    ("canonical_payoff_ratio", "payoff_ratio"),
    ("canonical_profit_factor", "profit_factor"),
    ("canonical_expectancy_per_trade_inr", "expectancy_per_trade_inr"),
    ("canonical_largest_winning_trade_inr", "largest_winning_trade_inr"),
    ("canonical_largest_losing_trade_inr", "largest_losing_trade_inr"),
    ("canonical_total_net_r", "total_net_r"),
    ("canonical_max_drawdown_r", "max_drawdown_r"),
    ("canonical_net_r_to_max_drawdown_r", "net_r_to_max_drawdown_r"),
    ("canonical_longest_losing_streak_trades", "longest_losing_streak_trades"),
    ("canonical_longest_winning_streak_trades", "longest_winning_streak_trades"),
    ("canonical_longest_losing_streak_days", "longest_losing_streak_days"),
    ("canonical_longest_losing_streak_months", "longest_losing_streak_months"),
    ("canonical_average_holding_sessions", "average_holding_sessions"),
    ("canonical_median_holding_sessions", "median_holding_sessions"),
    ("canonical_sessions_with_exposure", "sessions_with_exposure"),
    ("canonical_time_in_market_pct", "time_in_market_pct"),
    ("canonical_mean_exposure_pct", "mean_exposure_pct"),
    ("canonical_median_exposure_pct", "median_exposure_pct"),
    ("canonical_minimum_exposure_pct", "minimum_exposure_pct"),
    ("canonical_maximum_exposure_pct", "maximum_exposure_pct"),
    ("canonical_mean_idle_cash_pct", "mean_idle_cash_pct"),
)
BENCHMARK_SUMMARY_COLUMNS: tuple[tuple[str, str], ...] = (
    ("canonical_benchmark_status", "status"),
    ("canonical_benchmark_reason", "reason"),
    ("canonical_benchmark_total_return_pct", "benchmark_total_return_pct"),
    (
        "canonical_matched_strategy_total_return_pct",
        "matched_strategy_total_return_pct",
    ),
    ("canonical_benchmark_cagr_pct", "benchmark_cagr_pct"),
    ("canonical_matched_strategy_cagr_pct", "matched_strategy_cagr_pct"),
    ("canonical_excess_total_return_pp", "excess_total_return_pp"),
    ("canonical_excess_cagr_pp", "excess_cagr_pp"),
    ("canonical_paired_return_count", "paired_return_count"),
    ("canonical_alpha_annualized_pct", "alpha_annualized_pct"),
    ("canonical_beta", "beta"),
    ("canonical_alpha_t_stat", "alpha_t_stat"),
    ("canonical_r_squared", "r_squared"),
    ("canonical_tracking_error_annualized_pct", "tracking_error_annualized_pct"),
    ("canonical_information_ratio", "information_ratio"),
    ("canonical_up_capture_pct", "up_capture_pct"),
    ("canonical_down_capture_pct", "down_capture_pct"),
    ("canonical_up_capture_days", "up_capture_days"),
    ("canonical_down_capture_days", "down_capture_days"),
    (
        "canonical_static_exposure_matched_passive_return_pct",
        "static_exposure_matched_passive_return_pct",
    ),
    (
        "canonical_excess_vs_static_exposure_matched_pp",
        "excess_vs_static_exposure_matched_pp",
    ),
)


def _canonical_summary_fields(account: dict[str, Any]) -> dict[str, Any]:
    contract = account.get("performance_contract")
    if not isinstance(contract, dict):
        contract = {}
    metrics = contract.get("metrics") if isinstance(contract, dict) else {}
    if not isinstance(metrics, dict):
        metrics = {}
    benchmark = contract.get("benchmark_relative") if contract else {}
    if not isinstance(benchmark, dict):
        benchmark = {}
    provenance = contract.get("provenance") if contract else {}
    if not isinstance(provenance, dict):
        provenance = {}
    risk_free = provenance.get("risk_free") if isinstance(provenance, dict) else {}
    if not isinstance(risk_free, dict):
        risk_free = {}

    def display(value: Any) -> Any:
        return "n/a" if value is None else value

    out: dict[str, Any] = {
        "canonical_schema": display(contract.get("schema")),
        "canonical_scope": display(contract.get("scope")),
        "canonical_status": display(contract.get("status")),
        "canonical_rf_annual_pct": display(risk_free.get("rf_annual_pct")),
        "canonical_rf_basis": display(risk_free.get("rf_basis")),
    }
    for output_key, metric_key in CANONICAL_METRIC_COLUMNS:
        out[output_key] = display(metrics.get(metric_key))
    for output_key, bench_key in BENCHMARK_SUMMARY_COLUMNS:
        out[output_key] = display(benchmark.get(bench_key))
    return out


def _contract_metric(account: dict[str, Any], key: str) -> Any:
    contract = account.get("performance_contract")
    if not isinstance(contract, dict):
        return None
    metrics = contract.get("metrics")
    return metrics.get(key) if isinstance(metrics, dict) else None


def _contract_benchmark(account: dict[str, Any], key: str) -> Any:
    contract = account.get("performance_contract")
    if not isinstance(contract, dict):
        return None
    benchmark = contract.get("benchmark_relative")
    return benchmark.get(key) if isinstance(benchmark, dict) else None


def _contract_rf(account: dict[str, Any], key: str) -> Any:
    contract = account.get("performance_contract")
    if not isinstance(contract, dict):
        return None
    provenance = contract.get("provenance")
    if not isinstance(provenance, dict):
        return None
    risk_free = provenance.get("risk_free")
    return risk_free.get(key) if isinstance(risk_free, dict) else None


def summary_rows(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for panel_id in PANEL_ORDER:
        panel = _get(evidence, "panels", panel_id)
        if not panel:
            continue
        for cost in COSTS:
            results = _get(panel, "results", cost, default={})
            for variant in VARIANTS:
                account = results.get(variant)
                if not account:
                    continue
                perf = account.get("performance", {})
                costs = account.get("costs", {})
                util = account.get("utilization_extended", {})
                holdings = account.get("holdings", {})
                trigger = account.get("trigger_summary", {})
                rolling = perf.get("rolling_returns", {})
                row = {
                    "panel": panel_id,
                    "panel_kind": panel.get("panel_kind"),
                    "universe": panel.get("universe"),
                    "cost_bps": int(cost),
                    "variant": variant,
                    "allocations": account.get("allocations"),
                    "start": account.get("start"),
                    "end": account.get("end"),
                    "sessions": account.get("sessions"),
                    "starting_equity_inr": perf.get("starting_capital_inr"),
                    "ending_equity_inr": account.get("ending_equity_inr"),
                    "net_profit_inr": perf.get("total_net_profit_inr"),
                    "cumulative_return_pct": perf.get("cumulative_return_pct"),
                    "gross_cagr_pct": account.get("gross_cagr_pct"),
                    "net_cagr_pct": account.get("net_cagr_pct"),
                    "estimated_cost_drag_cagr_pp": account.get(
                        "estimated_cost_drag_cagr_pp"
                    ),
                    "win_rate_pct": account.get("win_rate_pct"),
                    "max_drawdown_pct": account.get("max_drawdown_pct"),
                    "drawdown_peak": perf.get("drawdown_peak"),
                    "drawdown_trough": perf.get("drawdown_trough"),
                    "drawdown_recovery": perf.get("drawdown_recovery"),
                    "drawdown_peak_to_recovery_sessions": perf.get(
                        "drawdown_peak_to_recovery_sessions"
                    ),
                    "drawdown_trough_to_recovery_sessions": perf.get(
                        "drawdown_trough_to_recovery_sessions"
                    ),
                    "mean_exposure_pct": account.get("mean_exposure_pct"),
                    "median_exposure_pct": account.get("median_exposure_pct"),
                    "minimum_invested_pct": util.get("minimum_invested_pct"),
                    "maximum_invested_pct": util.get("maximum_invested_pct"),
                    "first_purchase_session": util.get("first_purchase_session"),
                    "first_purchase_close_utilization_pct": util.get(
                        "first_purchase_close_utilization_pct"
                    ),
                    "sessions_75_90_pct": util.get("sessions_75_90_pct"),
                    "sessions_90_95_pct": util.get("sessions_90_95_pct"),
                    "sessions_95_100_pct": util.get("sessions_95_100_pct"),
                    "time_to_first_95_sessions": util.get("time_to_first_95_sessions"),
                    "longest_below_95_sessions": util.get("longest_below_95_sessions"),
                    "average_idle_cash_pct": util.get("average_idle_cash_pct"),
                    "mean_cash_unavailable_to_rotation_pct": util.get(
                        "mean_cash_unavailable_to_rotation_pct"
                    ),
                    "mean_same_open_sale_proceeds_settlement_proxy_pct": util.get(
                        "mean_same_open_sale_proceeds_settlement_proxy_pct"
                    ),
                    "executed_purchase_orders": costs.get("executed_purchase_orders"),
                    "executed_sale_orders": costs.get("executed_sale_orders"),
                    "executed_orders": costs.get("executed_orders"),
                    "fills": account.get("fill_count"),
                    "partial_purchase_orders": util.get("partial_purchase_orders"),
                    "cancelled_unfilled_purchase_orders": util.get(
                        "unfilled_purchase_orders"
                    ),
                    "closed_round_trips": account.get("closed_round_trips"),
                    "total_purchase_value_inr": costs.get("total_purchase_value_inr"),
                    "total_sale_value_inr": costs.get("total_sale_value_inr"),
                    "gross_turnover_inr": costs.get("gross_turnover_inr"),
                    "turnover_inr": account.get("turnover_inr"),
                    "annualized_turnover_x_average_portfolio": costs.get(
                        "annualized_turnover_x_average_portfolio"
                    ),
                    "brokerage_inr": _get(costs, "components_inr", "brokerage"),
                    "stt_inr": _get(costs, "components_inr", "stt"),
                    "gst_inr": _get(costs, "components_inr", "gst"),
                    "exchange_inr": _get(costs, "components_inr", "exchange"),
                    "sebi_inr": _get(costs, "components_inr", "sebi"),
                    "stamp_duty_inr": _get(costs, "components_inr", "stamp_duty"),
                    "dp_charges_inr": _get(costs, "components_inr", "dp_charges"),
                    "additional_stress_inr": _get(
                        costs, "components_inr", "additional_execution_stress"
                    ),
                    "ipft_inr": _get(costs, "components_inr", "ipft"),
                    "total_transaction_costs_inr": costs.get(
                        "total_transaction_costs_inr"
                    ),
                    "fees_inr": account.get("fees_inr"),
                    "average_cost_per_executed_order_inr": costs.get(
                        "average_cost_per_executed_order_inr"
                    ),
                    "transaction_costs_pct_average_equity": costs.get(
                        "transaction_costs_pct_average_equity"
                    ),
                    "annualized_costs_pct_average_equity": costs.get(
                        "annualized_costs_pct_average_equity"
                    ),
                    "average_winning_trade_inr": perf.get("average_winning_trade_inr"),
                    "average_losing_trade_inr": perf.get("average_losing_trade_inr"),
                    "reward_to_risk_ratio": perf.get("reward_to_risk_ratio"),
                    "profit_factor": perf.get("profit_factor"),
                    "expectancy_per_trade_inr": perf.get("expectancy_per_trade_inr"),
                    "sharpe_ratio_rf0": perf.get("sharpe_ratio_rf0"),
                    "sortino_ratio_rf0": perf.get("sortino_ratio_rf0"),
                    "calmar_ratio": perf.get("calmar_ratio"),
                    "maximum_consecutive_losing_trades": perf.get(
                        "maximum_consecutive_losing_trades"
                    ),
                    "maximum_consecutive_losing_days": perf.get(
                        "maximum_consecutive_losing_days"
                    ),
                    "maximum_consecutive_losing_months": perf.get(
                        "maximum_consecutive_losing_months"
                    ),
                    "positive_years": perf.get("positive_years"),
                    "negative_years": perf.get("negative_years"),
                    "years_above_1pct": perf.get("years_above_1pct"),
                    "years_above_2pct": perf.get("years_above_2pct"),
                    "years_above_5pct": perf.get("years_above_5pct"),
                    "worst_annual_return_pct": perf.get("worst_annual_return_pct"),
                    "best_annual_return_pct": perf.get("best_annual_return_pct"),
                    "median_annual_return_pct": perf.get("median_annual_return_pct"),
                    "rolling_1y_min_cagr_pct": _get(rolling, "1y", "min_cagr_pct"),
                    "rolling_1y_median_cagr_pct": _get(
                        rolling, "1y", "median_cagr_pct"
                    ),
                    "rolling_3y_min_cagr_pct": _get(rolling, "3y", "min_cagr_pct"),
                    "rolling_3y_median_cagr_pct": _get(
                        rolling, "3y", "median_cagr_pct"
                    ),
                    "rolling_5y_min_cagr_pct": _get(rolling, "5y", "min_cagr_pct"),
                    "rolling_5y_median_cagr_pct": _get(
                        rolling, "5y", "median_cagr_pct"
                    ),
                    "performance_excluding_2021_cagr_pct": _get(
                        perf, "performance_excluding_2021", "annualized_cagr_pct"
                    ),
                    "fd_7_5pct_final_value_inr": _get(
                        perf, "fd_7_5pct_comparison", "fd_final_value_inr"
                    ),
                    "strategy_minus_fd_final_inr": _get(
                        perf, "fd_7_5pct_comparison", "strategy_minus_fd_final_inr"
                    ),
                    "fd_excess_cagr_pp": _get(
                        perf, "fd_7_5pct_comparison", "strategy_cagr_minus_fd_pp"
                    ),
                    "average_unique_companies_held": holdings.get(
                        "average_unique_companies_held"
                    ),
                    "maximum_unique_companies_held": holdings.get(
                        "maximum_unique_companies_held"
                    ),
                    "average_allocation_positions_held": holdings.get(
                        "average_allocation_positions_held"
                    ),
                    "maximum_allocation_positions_held": holdings.get(
                        "maximum_allocation_positions_held"
                    ),
                    "average_holding_sessions_closed_trips": holdings.get(
                        "average_holding_sessions_closed_trips"
                    ),
                    "median_holding_sessions_closed_trips": holdings.get(
                        "median_holding_sessions_closed_trips"
                    ),
                    "maximum_companies_in_multiple_allocations": holdings.get(
                        "maximum_companies_in_multiple_allocations"
                    ),
                    "maximum_company_concentration_pct": holdings.get(
                        "maximum_company_concentration_pct"
                    ),
                    "maximum_sector_and_industry_proxy_concentration_pct": holdings.get(
                        "maximum_sector_and_industry_proxy_concentration_pct"
                    ),
                    "maximum_industry_and_sector_proxy_concentration_pct": holdings.get(
                        "maximum_sector_and_industry_proxy_concentration_pct"
                    ),
                    "new_company_purchases": _get(
                        holdings,
                        "activity_categories",
                        "new_company_purchase",
                        default=0,
                    ),
                    "repeat_company_purchases": _get(
                        holdings,
                        "activity_categories",
                        "repeat_purchase_existing_company",
                        default=0,
                    ),
                    "addition_within_allocation": _get(
                        holdings,
                        "activity_categories",
                        "addition_within_allocation",
                        default=0,
                    ),
                    "averaging_up_frequency": _get(
                        holdings,
                        "activity_categories",
                        "addition_averaging_up",
                        default=0,
                    ),
                    "averaging_down_frequency": _get(
                        holdings,
                        "activity_categories",
                        "addition_averaging_down",
                        default=0,
                    ),
                    "partial_reductions": _get(
                        holdings,
                        "activity_categories",
                        "partial_reductions",
                        default=0,
                    ),
                    "complete_exits": _get(
                        holdings,
                        "activity_categories",
                        "complete_exits",
                        default=0,
                    ),
                    "complete_company_exits": _get(
                        holdings,
                        "activity_categories",
                        "complete_company_exits",
                        default=0,
                    ),
                    "replacement_trade_events": _get(
                        holdings, "activity_categories", "replacement_trade_events"
                    ),
                    "rebalancing_buy_events": _get(
                        holdings, "activity_categories", "rebalancing_buy_events"
                    ),
                    "rebalancing_sell_events": _get(
                        holdings, "activity_categories", "rebalancing_sell_events"
                    ),
                    "first_10_sessions_utilization_pct": ";".join(
                        f"{x:.4f}"
                        for x in util.get("first_10_sessions_utilization_pct", [])
                    ),
                    "requested_buy_shares": util.get("requested_buy_shares"),
                    "reserved_buy_shares": util.get("reserved_buy_shares"),
                    "next_open_filled_buy_shares": util.get(
                        "next_open_filled_buy_shares"
                    ),
                    "reservation_clipped_shares": util.get(
                        "reservation_clipped_shares"
                    ),
                    "unfilled_or_unexecuted_reserved_shares": util.get(
                        "unfilled_or_unexecuted_reserved_shares"
                    ),
                    "insufficient_eligible_names_sessions": util.get(
                        "insufficient_eligible_names_sessions"
                    ),
                    "market_risk_reduction_target_sessions": util.get(
                        "market_risk_reduction_target_sessions"
                    ),
                    "liquidity_buy_partial_attempts": _get(
                        util,
                        "budget_liquidity_stats",
                        "buy_partial_attempts",
                        default=0,
                    ),
                    "liquidity_sell_partial_attempts": _get(
                        util,
                        "budget_liquidity_stats",
                        "sell_partial_attempts",
                        default=0,
                    ),
                    "reviews": trigger.get("reviews"),
                    "trigger_invoked": trigger.get("trigger_invoked"),
                    "nav_sha256": account.get("nav_sha256"),
                    "fills_sha256": account.get("fills_sha256"),
                }
                row.update(_canonical_summary_fields(account))
                rows.append(row)
    return rows


def annual_reset_rows(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for panel_id in PANEL_ORDER:
        panel = _get(evidence, "panels", panel_id)
        if not panel:
            continue
        for cost in COSTS:
            for variant in VARIANTS:
                years = _get(panel, "annual_resets", cost, variant, default={})
                for year in sorted(years, key=int):
                    row = years[year]
                    rows.append(
                        {
                            "panel": panel_id,
                            "panel_kind": panel.get("panel_kind"),
                            "universe": panel.get("universe"),
                            "cost_bps": int(cost),
                            "variant": variant,
                            "allocations": _get(
                                evidence, "variants_by_label", variant, "allocations"
                            ),
                            "year": int(year),
                            "start": row.get("start"),
                            "end": row.get("end"),
                            "sessions": row.get("sessions"),
                            "starting_equity_inr": row.get("starting_equity_inr"),
                            "ending_equity_inr": row.get("ending_equity_inr"),
                            "net_profit_inr": row.get("net_profit_inr"),
                            "cumulative_return_pct": row.get("cumulative_return_pct"),
                            "net_cagr_pct": row.get("net_cagr_pct"),
                            "max_drawdown_pct": row.get("max_drawdown_pct"),
                            "win_rate_pct": row.get("win_rate_pct"),
                            "closed_round_trips": row.get("closed_round_trips"),
                            "mean_exposure_pct": row.get("mean_exposure_pct"),
                            "fees_inr": row.get("fees_inr"),
                            "turnover_inr": row.get("turnover_inr"),
                            "fills": row.get("fill_count"),
                            "profit_factor": row.get("profit_factor"),
                            "sharpe_ratio_rf0": row.get("sharpe_ratio_rf0"),
                            "sortino_ratio_rf0": row.get("sortino_ratio_rf0"),
                            "fd_7_5pct_final_value_inr": row.get(
                                "fd_7_5pct_final_value_inr"
                            ),
                            "strategy_minus_fd_final_inr": row.get(
                                "strategy_minus_fd_final_inr"
                            ),
                            "partial_year": row.get("partial_year"),
                            "nav_sha256": row.get("nav_sha256"),
                            "fills_sha256": row.get("fills_sha256"),
                        }
                    )
                    canonical = _canonical_summary_fields(row)
                    for key in (
                        "canonical_status",
                        "canonical_max_drawdown_pct",
                        "canonical_largest_losing_trade_inr",
                        "canonical_time_in_market_pct",
                        "canonical_sharpe_ratio",
                        "canonical_sortino_ratio",
                        "canonical_calmar_ratio",
                        "canonical_rf_annual_pct",
                        "canonical_rf_basis",
                        "canonical_benchmark_status",
                        "canonical_benchmark_reason",
                    ):
                        rows[-1][key] = canonical.get(key, "n/a")
    return rows


def monthly_rows(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for panel_id in PANEL_ORDER:
        panel = _get(evidence, "panels", panel_id)
        if not panel:
            continue
        for cost in COSTS:
            for variant in VARIANTS:
                account = _get(panel, "results", cost, variant)
                if not account:
                    continue
                rows.extend(
                    {
                        "panel": panel_id,
                        "universe": panel.get("universe"),
                        "cost_bps": int(cost),
                        "variant": variant,
                        "month": row.get("month"),
                        "partial": row.get("partial"),
                        "net_return_pct": row.get("net_return_pct"),
                        "mean_exposure_pct": row.get("mean_exposure_pct"),
                        "ending_nav_inr": row.get("ending_nav_inr"),
                        "ending_cash_inr": row.get("ending_cash_inr"),
                        "ending_marked_inr": row.get("ending_marked_inr"),
                        "fees_inr": row.get("fees_inr"),
                        "turnover_inr": row.get("turnover_inr"),
                    }
                    for row in account.get("monthly_returns", [])
                )
    return rows


def annual_rows(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for panel_id in PANEL_ORDER:
        panel = _get(evidence, "panels", panel_id)
        if not panel:
            continue
        for cost in COSTS:
            for variant in VARIANTS:
                account = _get(panel, "results", cost, variant)
                if not account:
                    continue
                rows.extend(
                    {
                        "panel": panel_id,
                        "universe": panel.get("universe"),
                        "cost_bps": int(cost),
                        "variant": variant,
                        "year": row.get("year"),
                        "first_session": row.get("first_session"),
                        "last_session": row.get("last_session"),
                        "partial": row.get("partial"),
                        "sessions": row.get("sessions"),
                        "starting_nav_inr": row.get("starting_nav_inr"),
                        "ending_nav_inr": row.get("ending_nav_inr"),
                        "net_return_pct": row.get("net_return_pct"),
                        "max_drawdown_pct": row.get("max_drawdown_pct"),
                        "mean_exposure_pct": row.get("mean_exposure_pct"),
                        "fees_inr": row.get("fees_inr"),
                        "turnover_inr": row.get("turnover_inr"),
                    }
                    for row in account.get("annual_returns", [])
                )
    return rows


def streak_rows(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for panel_id in PANEL_ORDER:
        panel = _get(evidence, "panels", panel_id)
        if not panel:
            continue
        streaks = panel.get("qualification_streaks", {})
        for bucket, bucket_data in streaks.get("buckets", {}).items():
            for horizon, hdata in bucket_data.get("horizons", {}).items():
                rows.append(
                    {
                        "panel": panel_id,
                        "universe": panel.get("universe"),
                        "streak_bucket": bucket,
                        "horizon": horizon,
                        "qualification_observations": bucket_data.get(
                            "qualification_observations"
                        ),
                        "distinct_symbols_in_bucket": bucket_data.get(
                            "distinct_symbols"
                        ),
                        "observations": hdata.get("observations"),
                        "distinct_symbols": hdata.get("distinct_symbols"),
                        "mean_return_pct": hdata.get("mean_return_pct"),
                        "median_return_pct": hdata.get("median_return_pct"),
                        "win_rate_pct": hdata.get("win_rate_pct"),
                        "trimmed_mean_pct_excluding_top_bottom_1pct": hdata.get(
                            "trimmed_mean_pct_excluding_top_bottom_1pct"
                        ),
                        "symbol_equal_weight_mean_pct": hdata.get(
                            "symbol_equal_weight_mean_pct"
                        ),
                        "entry": hdata.get("entry"),
                        "exit": hdata.get("exit"),
                    }
                )
    return rows


def robustness_rows(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for panel_id in PANEL_ORDER:
        panel = _get(evidence, "panels", panel_id)
        if not panel:
            continue
        for cost in COSTS:
            for variant in VARIANTS:
                account = _get(panel, "results", cost, variant)
                if not account:
                    continue
                robust = account.get("robustness", {})
                for period, data in robust.get("periods", {}).items():
                    if isinstance(data, dict):
                        rows.append(
                            {
                                "panel": panel_id,
                                "cost_bps": int(cost),
                                "variant": variant,
                                "kind": "period",
                                "label": period,
                                "sessions": data.get("sessions"),
                                "compounded_or_cagr_pct": data.get(
                                    "net_cagr_pct", data.get("annualized_cagr_pct")
                                ),
                                "max_drawdown_pct": data.get("max_drawdown_pct"),
                                "win_rate_pct": data.get("win_rate_pct"),
                                "mean_exposure_pct": data.get("mean_exposure_pct"),
                            }
                        )
                for kind, key in (
                    ("regime", "market_regimes"),
                    ("volatility", "volatility_states"),
                ):
                    for label, data in robust.get(key, {}).items():
                        rows.append(
                            {
                                "panel": panel_id,
                                "cost_bps": int(cost),
                                "variant": variant,
                                "kind": kind,
                                "label": label,
                                "sessions": data.get("sessions"),
                                "compounded_or_cagr_pct": data.get(
                                    "compounded_conditional_return_pct"
                                ),
                                "max_drawdown_pct": None,
                                "win_rate_pct": None,
                                "mean_exposure_pct": data.get(
                                    "mean_same_day_exposure_pct"
                                ),
                            }
                        )
    return rows


def sensitivity_rows(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for panel_id in PANEL_ORDER:
        panel = _get(evidence, "panels", panel_id)
        if not panel:
            continue
        sensitivity = panel.get("sensitivity") or {}
        for start, variants_data in sensitivity.get("fresh_start_dates", {}).items():
            for variant, row in variants_data.items():
                rows.append(
                    {
                        "panel": panel_id,
                        "kind": "fresh_start",
                        "label": start,
                        "variant": variant,
                        "net_cagr_pct": row.get("net_cagr_pct"),
                        "win_rate_pct": row.get("win_rate_pct"),
                        "max_drawdown_pct": row.get("max_drawdown_pct"),
                        "mean_exposure_pct": row.get("mean_exposure_pct"),
                        "ending_equity_inr": row.get("ending_equity_inr"),
                    }
                )
        for variant, offsets in sensitivity.get("rotation_phase_offsets", {}).items():
            for offset, row in offsets.items():
                rows.append(
                    {
                        "panel": panel_id,
                        "kind": "phase_offset",
                        "label": offset,
                        "variant": variant,
                        "net_cagr_pct": row.get("net_cagr_pct"),
                        "win_rate_pct": row.get("win_rate_pct"),
                        "max_drawdown_pct": row.get("max_drawdown_pct"),
                        "mean_exposure_pct": row.get("mean_exposure_pct"),
                        "ending_equity_inr": row.get("ending_equity_inr"),
                    }
                )
    return rows


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("")
        return
    fieldnames = list(rows[0].keys())
    for row in rows[1:]:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _fmt(value: Any, digits: int = 2, suffix: str = "") -> str:
    if value is None:
        return "n/a"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, int):
            return f"{value:,}{suffix}"
        return f"{value:,.{digits}f}{suffix}"
    return html.escape(str(value)) + suffix


def _variant_matrix_table(
    evidence: dict[str, Any], panel_id: str, cost: str
) -> list[str]:
    panel = _get(evidence, "panels", panel_id)
    if not panel:
        return []
    results = _get(panel, "results", cost, default={})
    header = "| Metric | " + " | ".join(VARIANTS) + " |"
    sep = "|---|" + "---:|" * len(VARIANTS)
    lines = [
        f"### {PANEL_TITLES.get(panel_id, panel_id)} · {COST_TITLES[cost]}",
        "",
        header,
        sep,
    ]

    def cell(
        variant: str,
        getter: Any,
        digits: int = 2,
        suffix: str = "",
        results: dict[str, Any] = results,
    ) -> str:
        account = results.get(variant)
        if not account:
            return "n/a"
        return _fmt(getter(account), digits, suffix)

    metrics = [
        ("Net CAGR %", lambda a: a.get("net_cagr_pct"), 4, ""),
        ("Gross CAGR before costs %", lambda a: a.get("gross_cagr_pct"), 4, ""),
        ("Win rate %", lambda a: a.get("win_rate_pct"), 4, ""),
        ("Maximum drawdown %", lambda a: a.get("max_drawdown_pct"), 4, ""),
        ("Ending capital ₹", lambda a: a.get("ending_equity_inr"), 2, ""),
        ("Average capital utilization %", lambda a: a.get("mean_exposure_pct"), 2, ""),
        ("Total fees ₹", lambda a: a.get("fees_inr"), 2, ""),
        ("Gross turnover ₹", lambda a: a.get("turnover_inr"), 2, ""),
        (
            "Average holding days (sessions)",
            lambda a: _get(a, "holdings", "average_holding_sessions_closed_trips"),
            2,
            "",
        ),
        (
            "Average unique symbols",
            lambda a: _get(a, "holdings", "average_unique_companies_held"),
            2,
            "",
        ),
        (
            "Positive complete years",
            lambda a: _get(a, "performance", "positive_years"),
            0,
            "",
        ),
        (
            "Recovery duration (peak→recovery sessions)",
            lambda a: _get(a, "performance", "drawdown_peak_to_recovery_sessions"),
            0,
            "",
        ),
        ("Sharpe (rf=0)", lambda a: _get(a, "performance", "sharpe_ratio_rf0"), 3, ""),
        (
            "Sortino (rf=0)",
            lambda a: _get(a, "performance", "sortino_ratio_rf0"),
            3,
            "",
        ),
        ("Profit factor", lambda a: _get(a, "performance", "profit_factor"), 3, ""),
        (
            "Average winning trade ₹",
            lambda a: _get(a, "performance", "average_winning_trade_inr"),
            2,
            "",
        ),
        (
            "Average losing trade ₹",
            lambda a: _get(a, "performance", "average_losing_trade_inr"),
            2,
            "",
        ),
        (
            "Reward-to-risk ratio",
            lambda a: _get(a, "performance", "reward_to_risk_ratio"),
            3,
            "",
        ),
        (
            "Expectancy per trade ₹",
            lambda a: _get(a, "performance", "expectancy_per_trade_inr"),
            2,
            "",
        ),
        ("Calmar ratio", lambda a: _get(a, "performance", "calmar_ratio"), 3, ""),
        (
            "Max consecutive losing trades/days/months",
            lambda a: (
                f"{_get(a, 'performance', 'maximum_consecutive_losing_trades')}/{_get(a, 'performance', 'maximum_consecutive_losing_days')}/{_get(a, 'performance', 'maximum_consecutive_losing_months')}"
            ),
            0,
            "",
        ),
        (
            "Worst / median / best complete-year return %",
            lambda a: (
                f"{_fmt(_get(a, 'performance', 'worst_annual_return_pct'), 2)} / {_fmt(_get(a, 'performance', 'median_annual_return_pct'), 2)} / {_fmt(_get(a, 'performance', 'best_annual_return_pct'), 2)}"
            ),
            0,
            "",
        ),
        (
            "Rolling 1y min / median CAGR %",
            lambda a: (
                f"{_fmt(_get(a, 'performance', 'rolling_returns', '1y', 'min_cagr_pct'), 2)} / {_fmt(_get(a, 'performance', 'rolling_returns', '1y', 'median_cagr_pct'), 2)}"
            ),
            0,
            "",
        ),
        (
            "Rolling 3y min / median CAGR %",
            lambda a: (
                f"{_fmt(_get(a, 'performance', 'rolling_returns', '3y', 'min_cagr_pct'), 2)} / {_fmt(_get(a, 'performance', 'rolling_returns', '3y', 'median_cagr_pct'), 2)}"
            ),
            0,
            "",
        ),
        (
            "Rolling 5y min / median CAGR %",
            lambda a: (
                f"{_fmt(_get(a, 'performance', 'rolling_returns', '5y', 'min_cagr_pct'), 2)} / {_fmt(_get(a, 'performance', 'rolling_returns', '5y', 'median_cagr_pct'), 2)}"
            ),
            0,
            "",
        ),
        (
            "Performance excluding 2021 CAGR %",
            lambda a: _get(
                a, "performance", "performance_excluding_2021", "annualized_cagr_pct"
            ),
            2,
            "",
        ),
        (
            "FD 7.5% final ₹ / strategy excess ₹",
            lambda a: (
                f"{_fmt(_get(a, 'performance', 'fd_7_5pct_comparison', 'fd_final_value_inr'), 0)} / {_fmt(_get(a, 'performance', 'fd_7_5pct_comparison', 'strategy_minus_fd_final_inr'), 0)}"
            ),
            0,
            "",
        ),
        (
            "Transaction costs % average equity",
            lambda a: _get(a, "costs", "transaction_costs_pct_average_equity"),
            4,
            "",
        ),
        ("Closed round trips", lambda a: a.get("closed_round_trips"), 0, ""),
        (
            "25% or lower DD ceiling",
            lambda a: "PASS" if (a.get("max_drawdown_pct") or 99) <= 25 else "FAIL",
            0,
            "",
        ),
    ]
    metrics.extend(
        [
            (
                "Canonical max drawdown % (signed)",
                lambda a: _contract_metric(a, "max_drawdown_pct"),
                4,
                "",
            ),
            (
                "Canonical max drawdown ₹ (signed)",
                lambda a: _contract_metric(a, "max_drawdown_inr"),
                2,
                "",
            ),
            (
                "Canonical largest winning / losing trade ₹",
                lambda a: (
                    f"{_fmt(_contract_metric(a, 'largest_winning_trade_inr'), 2)} / "
                    f"{_fmt(_contract_metric(a, 'largest_losing_trade_inr'), 2)}"
                ),
                0,
                "",
            ),
            (
                "Canonical median winning / losing trade ₹",
                lambda a: (
                    f"{_fmt(_contract_metric(a, 'median_winning_trade_inr'), 2)} / "
                    f"{_fmt(_contract_metric(a, 'median_losing_trade_inr'), 2)}"
                ),
                0,
                "",
            ),
            (
                "Canonical Sharpe / Sortino / Calmar",
                lambda a: (
                    f"{_fmt(_contract_metric(a, 'sharpe_ratio'), 3)} / "
                    f"{_fmt(_contract_metric(a, 'sortino_ratio'), 3)} / "
                    f"{_fmt(_contract_metric(a, 'calmar_ratio'), 3)}"
                ),
                0,
                "",
            ),
            (
                "Canonical time in market % (exposed sessions)",
                lambda a: (
                    f"{_fmt(_contract_metric(a, 'time_in_market_pct'), 2)} "
                    f"({_fmt(_contract_metric(a, 'sessions_with_exposure'), 0)})"
                ),
                0,
                "",
            ),
            (
                "Canonical mean / median / min / max exposure %",
                lambda a: (
                    f"{_fmt(_contract_metric(a, 'mean_exposure_pct'), 2)} / "
                    f"{_fmt(_contract_metric(a, 'median_exposure_pct'), 2)} / "
                    f"{_fmt(_contract_metric(a, 'minimum_exposure_pct'), 2)} / "
                    f"{_fmt(_contract_metric(a, 'maximum_exposure_pct'), 2)}"
                ),
                0,
                "",
            ),
            (
                "Canonical longest losing streak trades/days/months",
                lambda a: (
                    f"{_fmt(_contract_metric(a, 'longest_losing_streak_trades'), 0)} / "
                    f"{_fmt(_contract_metric(a, 'longest_losing_streak_days'), 0)} / "
                    f"{_fmt(_contract_metric(a, 'longest_losing_streak_months'), 0)}"
                ),
                0,
                "",
            ),
            (
                "Canonical risk-free annual % / basis",
                lambda a: (
                    f"{_fmt(_contract_rf(a, 'rf_annual_pct'), 2)} / "
                    f"{_contract_rf(a, 'rf_basis') or 'n/a'}"
                ),
                0,
                "",
            ),
            (
                "Canonical benchmark status / reason",
                lambda a: (
                    f"{_contract_benchmark(a, 'status') or 'n/a'} / "
                    f"{_contract_benchmark(a, 'reason') or 'n/a'}"
                ),
                0,
                "",
            ),
            (
                "Canonical benchmark alpha % / beta / R²",
                lambda a: (
                    f"{_fmt(_contract_benchmark(a, 'alpha_annualized_pct'), 2)} / "
                    f"{_fmt(_contract_benchmark(a, 'beta'), 3)} / "
                    f"{_fmt(_contract_benchmark(a, 'r_squared'), 3)}"
                ),
                0,
                "",
            ),
            (
                "Canonical benchmark tracking error % / info ratio",
                lambda a: (
                    f"{_fmt(_contract_benchmark(a, 'tracking_error_annualized_pct'), 2)} / "
                    f"{_fmt(_contract_benchmark(a, 'information_ratio'), 3)}"
                ),
                0,
                "",
            ),
            (
                "Canonical up / down capture %",
                lambda a: (
                    f"{_fmt(_contract_benchmark(a, 'up_capture_pct'), 2)} / "
                    f"{_fmt(_contract_benchmark(a, 'down_capture_pct'), 2)}"
                ),
                0,
                "",
            ),
        ]
    )
    for label, getter, digits, suffix in metrics:
        if label == "25% or lower DD ceiling":
            cells = [
                "PASS"
                if (
                    results.get(v, {}).get("max_drawdown_pct") is not None
                    and results[v]["max_drawdown_pct"] <= 25.0
                )
                else "FAIL"
                for v in VARIANTS
            ]
        else:
            cells = [cell(v, getter, digits, suffix) for v in VARIANTS]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines.append("")
    return lines


def annual_reset_summary(
    evidence: dict[str, Any], panel_id: str, cost: str
) -> dict[str, Any]:
    panel = _get(evidence, "panels", panel_id)
    out: dict[str, Any] = {}
    for variant in VARIANTS:
        years = _get(panel, "annual_resets", cost, variant, default={})
        rows = list(years.values())
        returns = [float(r["cumulative_return_pct"]) for r in rows]
        complete = [r for r in rows if not r.get("partial_year")]
        complete_returns = [float(r["cumulative_return_pct"]) for r in complete]
        partial = [r for r in rows if r.get("partial_year")]
        out[variant] = {
            "years": len(rows),
            "mean_calendar_return_pct": statistics.mean(returns) if returns else None,
            "median_calendar_return_pct": statistics.median(returns)
            if returns
            else None,
            "complete_year_mean_return_pct": statistics.mean(complete_returns)
            if complete_returns
            else None,
            "complete_year_median_return_pct": statistics.median(complete_returns)
            if complete_returns
            else None,
            "partial_2026_return_pct": float(partial[-1]["cumulative_return_pct"])
            if partial
            else None,
            "positive_years": sum(r > 0 for r in returns),
            "positive_complete_years": sum(
                float(r["cumulative_return_pct"]) > 0 for r in complete
            ),
            "complete_years": len(complete),
            "worst_year_return_pct": min(complete_returns)
            if complete_returns
            else None,
            "best_year_return_pct": max(complete_returns) if complete_returns else None,
            "mean_max_drawdown_pct": statistics.mean(
                float(r["max_drawdown_pct"]) for r in complete
            )
            if complete
            else None,
            "total_fees_sum_inr": sum(float(r["fees_inr"]) for r in rows),
            "complete_year_fees_sum_inr": sum(float(r["fees_inr"]) for r in complete),
            "mean_exposure_pct": statistics.mean(
                float(r["mean_exposure_pct"]) for r in complete
            )
            if complete
            else None,
        }
    return out


def decision_answers(evidence: dict[str, Any]) -> dict[str, Any]:  # noqa: C901 - fixed report answers
    per_panel: dict[str, Any] = {}
    for panel_id in PANEL_ORDER:
        panel = _get(evidence, "panels", panel_id)
        if not panel:
            continue
        per_cost: dict[str, Any] = {}
        for cost in COSTS:
            results = _get(panel, "results", cost, default={})
            if not results:
                continue
            r4 = results.get("Rotation-4")
            r5 = results.get("Rotation-5")

            def best(
                metric: tuple[str, ...],
                *,
                lower: bool = False,
                results: dict[str, Any] = results,
            ) -> dict[str, Any] | None:
                valid = {
                    k: _get(v, *metric)
                    for k, v in results.items()
                    if _get(v, *metric) is not None
                }
                if not valid:
                    return None
                key = (
                    min(valid, key=lambda k: valid[k])
                    if lower
                    else max(valid, key=lambda k: valid[k])
                )
                return {"variant": key, "value": valid[key]}

            def r5_vs_r4(
                r4: dict[str, Any] | None = r4, r5: dict[str, Any] | None = r5
            ) -> dict[str, Any] | None:
                if not r4 or not r5:
                    return None
                delta = {
                    "cagr_pp": r5["net_cagr_pct"] - r4["net_cagr_pct"],
                    "win_pp": (r5.get("win_rate_pct") - r4.get("win_rate_pct"))
                    if r5.get("win_rate_pct") is not None
                    and r4.get("win_rate_pct") is not None
                    else None,
                    "drawdown_improvement_pp": r4["max_drawdown_pct"]
                    - r5["max_drawdown_pct"],
                }
                delta["cagr_material"] = (
                    "improves"
                    if delta["cagr_pp"] >= 1.0
                    else "regresses"
                    if delta["cagr_pp"] <= -1.0
                    else "tie"
                )
                delta["win_material"] = (
                    None
                    if delta["win_pp"] is None
                    else "improves"
                    if delta["win_pp"] >= 1.0
                    else "regresses"
                    if delta["win_pp"] <= -1.0
                    else "tie"
                )
                delta["drawdown_material"] = (
                    "improves"
                    if delta["drawdown_improvement_pp"] >= 1.0
                    else "regresses"
                    if delta["drawdown_improvement_pp"] <= -1.0
                    else "tie"
                )
                delta["both_cagr_and_win_material_improvement"] = (
                    delta["cagr_material"] == "improves"
                    and delta["win_material"] == "improves"
                )
                return delta

            # consistency: positive complete years, worst annual return, annual return stdev
            consistency = {}
            for variant, acc in results.items():
                annual = [
                    float(r["net_return_pct"])
                    for r in acc.get("annual_returns", [])
                    if not r.get("partial")
                ]
                consistency[variant] = {
                    "positive_complete_years": sum(x > 0 for x in annual),
                    "complete_years": len(annual),
                    "worst_annual_return_pct": min(annual) if annual else None,
                    "annual_return_stdev_pct": statistics.pstdev(annual)
                    if len(annual) > 1
                    else None,
                }
            best_consistency_variant = (
                max(
                    consistency,
                    key=lambda k: (
                        consistency[k]["positive_complete_years"],
                        consistency[k]["worst_annual_return_pct"]
                        if consistency[k]["worst_annual_return_pct"] is not None
                        else -999,
                        -(consistency[k]["annual_return_stdev_pct"] or 999),
                    ),
                )
                if consistency
                else None
            )
            best_sharpe = best(("performance", "sharpe_ratio_rf0"))
            best_util = best(("mean_exposure_pct",))
            best_band = max(
                results,
                key=lambda k: _get(
                    results[k],
                    "utilization_extended",
                    "sessions_95_100_pct",
                    default=0.0,
                ),
            )
            qualifying = [
                k
                for k, v in results.items()
                if v.get("net_cagr_pct") is not None
                and v.get("max_drawdown_pct") is not None
                and v["net_cagr_pct"] >= 15.0
                and v["max_drawdown_pct"] <= 25.0
            ]
            per_cost[cost] = {
                "r5_vs_r4": r5_vs_r4(),
                "highest_net_cagr": best(("net_cagr_pct",)),
                "highest_win_rate": best(("win_rate_pct",)),
                "lowest_max_drawdown": best(("max_drawdown_pct",), lower=True),
                "lowest_transaction_cost_pct_average_equity": best(
                    ("costs", "transaction_costs_pct_average_equity"), lower=True
                ),
                "best_utilization_by_mean_invested": best_util,
                "best_utilization_by_time_in_95_100_band": {
                    "variant": best_band,
                    "sessions_95_100_pct": _get(
                        results[best_band],
                        "utilization_extended",
                        "sessions_95_100_pct",
                    ),
                },
                "most_consistent_annual_returns": {
                    "variant": best_consistency_variant,
                    **consistency.get(best_consistency_variant, {}),
                },
                "best_risk_adjusted_by_sharpe": best_sharpe,
                "qualifying_primary_or_fallback_and_dd_ceiling": qualifying,
            }
        # survives higher costs: compare standard vs stress rankings
        if "25" in per_cost and "50" in per_cost:
            std = _get(panel, "results", "25", default={})
            stress = _get(panel, "results", "50", default={})
            per_cost["higher_cost_survival"] = {
                "standard_best_net_cagr": _get(
                    per_cost["25"], "highest_net_cagr", "variant"
                ),
                "stress_best_net_cagr": _get(
                    per_cost["50"], "highest_net_cagr", "variant"
                ),
                "same_best_variant": _get(per_cost["25"], "highest_net_cagr", "variant")
                == _get(per_cost["50"], "highest_net_cagr", "variant"),
                "variant_net_cagr_deltas_standard_to_stress_pp": {
                    k: (std[k]["net_cagr_pct"] - stress[k]["net_cagr_pct"])
                    for k in VARIANTS
                    if k in std and k in stress
                },
            }
        per_panel[panel_id] = per_cost
    return per_panel


def control_rows(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    controls = evidence.get("controls", {})
    for panel_id in PANEL_ORDER:
        block = controls.get(panel_id)
        if not block:
            continue
        for key, row in sorted(block.get("accounts", {}).items()):
            rows.append(
                {
                    "panel": panel_id,
                    "account_key": key,
                    "source": block.get("source"),
                    "profile": row.get("profile"),
                    "universe": row.get("universe"),
                    "extra_round_trip_bps": row.get("extra_round_trip_bps"),
                    "ending_equity_inr": row.get("ending_equity_inr"),
                    "net_cagr_pct": row.get("net_cagr_pct"),
                    "win_rate_pct": row.get("win_rate_pct"),
                    "max_drawdown_pct": row.get("max_drawdown_pct"),
                    "mean_exposure_pct": row.get("mean_exposure_pct"),
                    "fees_inr": row.get("fees_inr"),
                    "turnover_inr": row.get("turnover_inr"),
                    "nav_sha256": row.get("nav_sha256"),
                    "fills_sha256": row.get("fills_sha256"),
                }
            )
    return rows


def render_markdown(evidence: dict[str, Any]) -> str:  # noqa: C901 - fixed report template
    lines = [
        "# Selective Sizing rotating allocation-count experiment",
        "",
        f"Status: **{evidence.get('status', 'EXPLORATORY_RECONSTRUCTED_HISTORY')}** · research only · issue #561 · PR reference separate",
        "",
        "This experiment compares 1, 2, 3, 4, 5, 6 and 10 equal rotating capital allocations for the original Selective Sizing strategy. Rotation-4 is the frozen baseline and the existing pooled Selective Sizing and Rank-First Daily arms remain separate controls. No default profile, scheduled paper task, broker path or live behavior changed.",
        "",
        "## Scope, data and cost assumptions",
        "",
        f"- Window: **{evidence.get('window', ['2015-01-01', '2026-12-14'])[0]} through {evidence.get('window', ['2015-01-01', '2026-12-14'])[1]}** (2,961 exchange sessions; 2026 is partial through 14 December 2026).",
        f"- Starting capital: ₹{float(evidence.get('capital_inr', 1_000_000)):,.0f}; no holdings; long-only cash equity; no leverage",
        "- Costs: standard modeled Angel One NSE delivery tariff (`25 bps` scenario, extra=0) and standard + 25 bps round-trip stress (`50 bps` scenario, extra=25). Cost components are recomputed from actual fills using the frozen tariff and reconciled to fill charges.",
        "- Primary panel: corrected Nifty 500 (recovered quotes, split/abbreviated actions, custody/calendar restoration, 3-notice amendment). Secondary panels: matched reconstructed symmetric Nifty 500 and Nifty 200. Corrected and symmetric results are kept separate.",
        "- **Data limitations:** historical membership is incomplete and reconstructed (Nifty 200 lacks dated lists on 1,546 of 2,961 sessions, 1,415 derived; longest common any-overlay interval 17 August 2023–14 December 2026, 825 rows; one full official anchor on 19 October 2026 and 2,959 fallback rows). The only retained classification is the static October 2026 Industry field, used for the two-per-industry-per-sleeve label and reported sector-proxy concentration diagnostics for all sessions; the rotating experiment does not apply the pooled planner's 25% portfolio sector cap, and there is no independent dated sector map. Corporate-action/identity evidence is partial. All results are exploratory reconstructed history, not point-in-time validated, walk-forward or out-of-sample performance. No universe/profile winner is declared and no promotion occurs.",
        "- **Disclosure records:** the global software-engineering handbook index was unavailable in this environment; the repository canonical adapter and local policies were applied. Gross-before-cost arms remove the full modeled tariff and recompute trigger flags from the zero-cost Daily reference rather than merely subtracting fees from net results. Actual loaded simulation module hashes are recorded in metadata.source_fingerprints and match the current worktree; each panel records both a context metadata hash and a content data hash covering raw/adjusted bars and dated orders, rankings, regimes, actions, locks, blocked sets, transfers, bonus restrictions, marks and identities.",
        "",
        "## Baseline parity (Rotation-4 mandatory proof)",
        "",
    ]
    for panel_id in PANEL_ORDER:
        panel = _get(evidence, "panels", panel_id)
        if not panel:
            continue
        parity = panel.get("baseline_parity", {})
        lines.append(f"### {PANEL_TITLES.get(panel_id, panel_id)}")
        lines.append("")
        lines.append(
            "| Cost | Curve exact | Fills exact | Audit row exact | Saved metrics match | Rounded reference match | Status |"
        )
        lines.append("|---:|---|---|---|---|---|---|")
        for cost, check in parity.items():
            lines.append(
                f"| {cost} | {check.get('curve_exact_equal')} | {check.get('fills_exact_equal')} | "
                f"{'n/a' if panel.get('panel_kind') != 'corrected' else not bool(check.get('audit_row_diffs'))} | "
                f"{not bool(check.get('saved_reference_diffs'))} | "
                f"{check.get('retained_reference_rounded_match', 'n/a')} | {'PASS' if check.get('passed') else 'FAIL'} |"
            )
        if panel.get("panel_kind") == "corrected":
            parity_note = "Rotation-4 uses the unchanged original phases `(0,5,10,15)` and reproduces full curve/fill arrays, retained hashes/metrics, corrected audit row, annual balances, allocation sleeve cash/NAV and transaction charges exactly. See `rotation_allocations_parity.csv` / evidence JSON for the detailed checks."
        else:
            parity_note = "Rotation-4 uses the unchanged original phases `(0,5,10,15)` and reproduces full curve/fill arrays and retained hashes/metrics exactly; symmetric panels have no corrected audit row and retained balances reconcile. See `rotation_allocations_parity.csv` / evidence JSON for the detailed checks."
        lines += ["", parity_note, ""]
    control_data = control_rows(evidence)
    if control_data:
        lines += [
            "## Existing pooled Selective Sizing and Rank-First Daily controls (retained evidence)",
            "",
            "These controls come from the retained corrected/symmetric evidence JSON because this experiment changes only the rotating allocation count. They are not silently re-run or merged into the rotation results; Rotation-4 is the frozen rotating baseline and is verified against this retained evidence above.",
            "",
            "Panel | Source | Account | Net CAGR % | Win rate % | Max DD % | Mean invested % | Ending equity ₹ | Fees ₹ | Turnover ₹",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for row in control_data:
            lines.append(
                f"| {row['panel']} | {row['source']} | {row['account_key']} | "
                f"{_fmt(row.get('net_cagr_pct'), 4)} | {_fmt(row.get('win_rate_pct'), 4)} | "
                f"{_fmt(row.get('max_drawdown_pct'), 4)} | {_fmt(row.get('mean_exposure_pct'), 2)} | "
                f"{_fmt(row.get('ending_equity_inr'), 2)} | {_fmt(row.get('fees_inr'), 2)} | "
                f"{_fmt(row.get('turnover_inr'), 2)} |"
            )
        lines.append("")
    lines += ["## Side-by-side comparison", ""]
    for panel_id in PANEL_ORDER:
        if not _get(evidence, "panels", panel_id):
            continue
        for cost in COSTS:
            lines += _variant_matrix_table(evidence, panel_id, cost)
    lines += [
        "## Canonical `backtest-performance@v1` metrics and benchmark analytics",
        "",
        "Each account JSON entry includes an additive `performance_contract` computed by the engine from the same verified daily NAV/exposure rows and closed round-trip ledger. Legacy fields and positive-magnitude `max_drawdown_pct` columns above are unchanged; canonical fields use signed non-positive drawdowns and explicit null reasons (`n/a`).",
        "",
        "- **Definitions:** account CAGR `100*((NAV_N/NAV_0)**(365.25/inclusive_calendar_days)-1)`; daily risk annualization `252` sessions/year; Sharpe `sqrt(252)*mean(excess)/sample_stdev(excess)`; Sortino `sqrt(252)*mean(excess)/sqrt(mean(min(0,excess)^2))`; Calmar `cagr_pct/abs(max_drawdown_pct)`; risk-free `0%` with `ZERO_RATE` basis. Maximum drawdown is the most negative close-marked peak-to-trough return including starting capital; recovery and episode durations are in evaluated sessions.",
        "- **Trades:** wins/losses/breakevens classify rounded-paisa net P&L; win rate denominator includes breakevens; profit factor is positive P&L divided by absolute negative P&L (`n/a` with `NO_WINS_OR_LOSSES`, `NO_LOSSES`, etc. when undefined; all-loss is `0.0`); expectancy is mean closed-trade P&L; largest losing trade and streak ordering use exit, entry, symbol, then stable identifier. Rotation trade ledgers have no R-multiple column, so R-based fields are `n/a` with `R_UNAVAILABLE`.",
        "- **Exposure:** time in market is the share of evaluated sessions with marked invested value strictly above zero; exposure percentages are invested value divided by NAV at each close; idle cash is cash/NAV averaged over sessions. Reserved/unfilled cash is excluded from invested value.",
        "- **Benchmarks:** Nifty 500 total-return analysis is used only when the locally retained official TRI file covers the exact evaluated sessions (standard 2,961-session grid or frozen grid via the loader's allowed extra date); it includes cash dividends while the portfolio simulation is price-only, so comparison is conservative for omitted dividends and never dividend-equivalent. Nifty 200 benchmark analytics remain unavailable with `NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE`; no Nifty 500 proxy is substituted. Static-exposure-matched passive return is a labelled diagnostic, not a timing-neutral replication. Seeded random-entry twins, exposure-matched passive/equal-weight controls and multiple-testing context remain required for timing claims.",
        "",
    ]
    lines += [
        "## Independent annual reset simulations",
        "",
        "Each January starts a fresh account with ₹10,00,000 cash and zero holdings; reset results are independent simulations, not slices of the continuous curve. Partial 2026 is reported separately and excluded from complete-year counts. Detailed yearly rows are in `rotation_allocations_annual_reset.csv`.",
        "",
    ]
    for panel_id in PANEL_ORDER:
        if not _get(evidence, "panels", panel_id):
            continue
        lines += [
            f"### {PANEL_TITLES.get(panel_id, panel_id)} · standard cost 25 bps annual reset summary",
            "",
        ]
        summary = annual_reset_summary(evidence, panel_id, "25")
        lines.append("| Metric | " + " | ".join(VARIANTS) + " |")
        lines.append("|---|" + "---:|" * len(VARIANTS))

        def acell(
            v: str, key: str, digits: int = 2, summary: dict[str, Any] = summary
        ) -> str:
            return _fmt(_get(summary, v, key), digits)

        for label, key, digits in (
            ("Positive complete years", "positive_complete_years", 0),
            ("Complete years", "complete_years", 0),
            ("Mean complete-year return %", "complete_year_mean_return_pct", 2),
            ("Median complete-year return %", "complete_year_median_return_pct", 2),
            ("Worst complete-year return %", "worst_year_return_pct", 2),
            ("Best complete-year return %", "best_year_return_pct", 2),
            ("Partial 2026 return %", "partial_2026_return_pct", 2),
            ("Mean complete-year max drawdown %", "mean_max_drawdown_pct", 2),
            ("Mean complete-year exposure %", "mean_exposure_pct", 2),
            ("Complete-year fees sum ₹", "complete_year_fees_sum_inr", 2),
            ("All-year fees sum incl. partial 2026 ₹", "total_fees_sum_inr", 2),
        ):
            lines.append(
                f"| {label} | "
                + " | ".join(acell(v, key, digits) for v in VARIANTS)
                + " |"
            )
        lines.append("")
    lines += [
        "## Transaction costs, turnover and utilization",
        "",
        "Cost components are computed per executed fill from the frozen tariff: brokerage, STT, GST, exchange, IPFT, SEBI, stamp duty, DP charges and additional 25 bps stress. Orders, fills and completed instrument round trips are counted separately; planned reservations are compared with next-open fills. Gross-before-cost variants are simulated with zero charges but identical whole-share, liquidity and limit mechanics, so affordability-driven quantity changes are retained. Detailed columns are in `rotation_allocations_summary.csv`.",
        "",
        "### Corrected Nifty 500 standard cost key operating metrics",
        "",
        "| Metric | " + " | ".join(VARIANTS) + " |",
        "|---|" + "---:|" * len(VARIANTS),
    ]
    std_rows = {
        row["variant"]: row
        for row in summary_rows(evidence)
        if row["panel"] == "corrected_nifty500" and row["cost_bps"] == 25
    }
    for label, key, digits in (
        ("Gross CAGR before costs %", "gross_cagr_pct", 4),
        ("Net CAGR after costs %", "net_cagr_pct", 4),
        ("Estimated cost drag pp", "estimated_cost_drag_cagr_pp", 4),
        ("Executed purchase orders", "executed_purchase_orders", 0),
        ("Executed sale orders", "executed_sale_orders", 0),
        ("Fills", "fills", 0),
        ("Completed round trips", "closed_round_trips", 0),
        ("Partial purchase orders", "partial_purchase_orders", 0),
        ("Cancelled/unfilled purchases", "cancelled_unfilled_purchase_orders", 0),
        ("Gross turnover ₹", "gross_turnover_inr", 0),
        ("Annualized turnover × avg NAV", "annualized_turnover_x_average_portfolio", 2),
        ("Brokerage ₹", "brokerage_inr", 2),
        ("STT ₹", "stt_inr", 2),
        ("GST ₹", "gst_inr", 2),
        ("Exchange charges ₹", "exchange_inr", 2),
        ("IPFT ₹", "ipft_inr", 2),
        ("SEBI charges ₹", "sebi_inr", 2),
        ("Stamp duty ₹", "stamp_duty_inr", 2),
        ("DP charges ₹", "dp_charges_inr", 2),
        ("Additional stress ₹", "additional_stress_inr", 2),
        ("Total transaction costs ₹", "total_transaction_costs_inr", 2),
        ("Costs % average equity", "transaction_costs_pct_average_equity", 4),
        ("Average cost per executed order ₹", "average_cost_per_executed_order_inr", 2),
        ("Mean invested %", "mean_exposure_pct", 2),
        ("Median invested %", "median_exposure_pct", 2),
        ("Sessions 75–90%", "sessions_75_90_pct", 2),
        ("Sessions 90–95%", "sessions_90_95_pct", 2),
        ("Sessions 95–100%", "sessions_95_100_pct", 2),
        ("Time to first 95% (sessions)", "time_to_first_95_sessions", 0),
        ("Longest below 95% (sessions)", "longest_below_95_sessions", 0),
        ("Avg unique symbols held", "average_unique_companies_held", 2),
        ("Max symbol concentration %", "maximum_company_concentration_pct", 2),
        ("Avg holding days (sessions)", "average_holding_sessions_closed_trips", 2),
    ):
        cells = []
        for v in VARIANTS:
            value = std_rows.get(v, {}).get(key)
            cells.append(_fmt(value, digits))
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "Unique-holding and concentration columns in this main experiment are symbol-level. Validated issuer-code company counts, issuer concentration, position-overhang causes, multi-allocation profitability and repeated-qualification/accumulation diagnostics are kept separate in `rotation_allocations_diagnostics_v1.md` / `.json` and `rotation_allocations_issuer_identity.csv`.",
        "",
        "## Qualification repetition diagnostic (separate from primary selection)",
        "",
        "Qualification is membership in the unchanged decision-close breadth shortlist. Streak length uses only sessions up to T; subsequent 5/10/20-session returns start at the next executable open and end at the close of session T+H, with intervening verified share-action multipliers and identity transfers applied (unsupported multipliers/transfers fail closed). This diagnostic never feeds selection; repeated/overlapping observations are controlled by trimmed means (top/bottom 1% removed), symbol-equal-weight means and regime breakdown. Full rows: `rotation_allocations_qualification_streaks.csv`.",
        "",
        "## Robustness, regimes and sensitivity",
        "",
        "Period summaries are continuous-account slices (holdings/cash carried through) and are not fresh resets; fresh-start sensitivity and rotation-phase-offset sensitivity are reported separately in `rotation_allocations_sensitivity.csv`. Regime and volatility-state returns are conditional compounded returns grouped by prior-close breadth regime and matched Daily reference state. See `rotation_allocations_robustness.csv`.",
        "",
        "## Explicit answers to the experiment questions",
        "",
    ]
    answers = decision_answers(evidence)
    for panel_id, per_cost in answers.items():
        lines += [f"### {PANEL_TITLES.get(panel_id, panel_id)}", ""]
        for cost in COSTS:
            item = per_cost.get(cost)
            if not item:
                continue
            r5r4 = item.get("r5_vs_r4") or {}
            q9 = per_cost.get("higher_cost_survival", {})

            def best_text(
                key: str,
                digits: int = 4,
                suffix: str = "%",
                item: dict[str, Any] = item,
            ) -> str:
                row = item.get(key)
                if not row:
                    return "n/a"
                return f"{row['variant']} ({_fmt(row.get('value'), digits)}{suffix})"

            cagr_delta = r5r4.get("cagr_pp")
            win_delta = r5r4.get("win_pp")
            dd_delta = r5r4.get("drawdown_improvement_pp")
            cons = item.get("most_consistent_annual_returns") or {}
            util_band = item.get("best_utilization_by_time_in_95_100_band") or {}
            lines += [
                f"**{COST_TITLES[cost]}**",
                "",
                f"1. **Is Rotation-5 better than Rotation-4?** CAGR delta {_fmt(cagr_delta, 4)} pp ({r5r4.get('cagr_material')}); win delta {_fmt(win_delta, 4)} pp ({r5r4.get('win_material')}); drawdown improvement {_fmt(dd_delta, 4)} pp ({r5r4.get('drawdown_material')}). Material improvement requires both CAGR and win rate to improve by at least 1 point; here that is {r5r4.get('both_cagr_and_win_material_improvement')}.",
                f"2. **Highest net CAGR:** {best_text('highest_net_cagr')}.",
                f"3. **Highest win rate:** {best_text('highest_win_rate')}.",
                f"4. **Lowest maximum drawdown:** {best_text('lowest_max_drawdown')}.",
                f"5. **Lowest transaction cost relative to average equity:** {best_text('lowest_transaction_cost_pct_average_equity')} of average equity.",
                f"6. **Best utilization:** by mean invested, {best_text('best_utilization_by_mean_invested', 2)}; by time in 95–100% band, {util_band.get('variant', 'n/a')} ({_fmt(util_band.get('sessions_95_100_pct'), 2)}%).",
                f"7. **Most consistent annual returns:** {cons.get('variant', 'n/a')} ({cons.get('positive_complete_years')}/{cons.get('complete_years')} positive complete years; worst year {_fmt(cons.get('worst_annual_return_pct'), 2)}%).",
                f"8. **Best risk-adjusted performance by Sharpe (rf=0):** {best_text('best_risk_adjusted_by_sharpe', 3, '')}.",
                f"9. **Higher-cost survival:** standard best net CAGR is {q9.get('standard_best_net_cagr')}; stress best is {q9.get('stress_best_net_cagr')}; same best variant = {q9.get('same_best_variant')}. All variants are re-run at stress costs; gross-to-net affordability effects are modeled independently.",
                f"10. **Sufficient evidence to change the default profile?** No. Qualifying variants under the absolute 15% fallback floor and 25% drawdown ceiling at this cost: {item['qualifying_primary_or_fallback_and_dd_ceiling'] or 'none'}. No profile is promoted; results are exploratory reconstructed history with incomplete point-in-time membership, static industry/sector proxy, incomplete corporate-action evidence and no verified 10–15 year walk-forward window.",
                "",
            ]
    lines += [
        "## Reproduction",
        "",
        "Corrected Nifty 500 (run from the repository worktree; the runner script directory is first on Python's import path, so recorded result-affecting modules load from this worktree):",
        "",
        "```sh",
        "PYTHONPATH=research/rotation_challenger:src:. \\",
        "  .venv/bin/python research/rotation_challenger/run_rotation_allocation_experiment.py \\",
        '  corrected --output "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-allocations-corrected.json"',
        "```",
        "",
        "Symmetric reconstructed Nifty 500 / Nifty 200:",
        "",
        "```sh",
        "PYTHONPATH=research/rotation_challenger:src:. \\",
        "  .venv/bin/python research/rotation_challenger/run_rotation_allocation_experiment.py \\",
        '  symmetric --output "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-allocations-symmetric.json"',
        "```",
        "",
        "Merge, render Markdown/CSV/dashboard evidence:",
        "",
        "```sh",
        "PYTHONPATH=research/rotation_challenger:src:. \\",
        "  .venv/bin/python research/rotation_challenger/run_rotation_allocation_experiment.py \\",
        "  render \\",
        '  --corrected "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-allocations-corrected.json" \\',
        '  --symmetric "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-allocations-symmetric.json" \\',
        "  --output research/rotation_challenger/selective_rotation_allocations_v1.json",
        "```",
        "",
        "Separate replay-only diagnostics (same uniform worktree PYTHONPATH):",
        "",
        "```sh",
        'PYTHONPATH=research/rotation_challenger:src:. \\\n  .venv/bin/python research/rotation_challenger/run_rotation_allocation_diagnostics.py corrected --output "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-diagnostics-corrected.json"',
        'PYTHONPATH=research/rotation_challenger:src:. \\\n  .venv/bin/python research/rotation_challenger/run_rotation_allocation_diagnostics.py symmetric --output "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-diagnostics-symmetric.json"',
        'PYTHONPATH=research/rotation_challenger:src:. \\\n  .venv/bin/python research/rotation_challenger/run_rotation_allocation_diagnostics.py render --corrected "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-diagnostics-corrected.json" --symmetric "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-diagnostics-symmetric.json" --output research/rotation_challenger/rotation_allocations_diagnostics_v1.json',
        "```",
        "",
        "## Artifacts",
        "",
        "- `selective_rotation_allocations_v1.json` — complete machine-readable evidence and fingerprints",
        "- `selective_rotation_allocations_v1.md` — this report",
        "- `selective_rotation_allocations_v1.html` — self-contained interactive dashboard with profile, universe, cost, period and annual-reset selectors",
        "- `rotation_allocations_*.csv` — summary, annual reset, monthly/annual returns, costs, utilization, holdings, streaks, robustness, sensitivity and parity tables",
        "",
    ]
    return "\n".join(lines)


def _dashboard_contract(account: dict[str, Any]) -> dict[str, Any] | None:
    contract = account.get("performance_contract")
    if not isinstance(contract, dict):
        return None
    return {
        key: value
        for key, value in contract.items()
        if key not in {"series", "period_returns"}
    }


def dashboard_data(evidence: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "variants": list(VARIANTS),
        "costs": list(COSTS),
        "panel_order": list(PANEL_ORDER),
        "panel_titles": PANEL_TITLES,
        "panels": {},
        "decision_answers": decision_answers(evidence),
        "metadata": evidence.get("metadata", {}),
    }
    for panel_id in PANEL_ORDER:
        panel = _get(evidence, "panels", panel_id)
        if not panel:
            continue
        series_dates = None
        results_out: dict[str, Any] = {}
        for cost in COSTS:
            results_out[cost] = {}
            for variant in VARIANTS:
                account = _get(panel, "results", cost, variant)
                if not account:
                    continue
                series = account.get("series", {})
                if series_dates is None:
                    series_dates = series.get("dates")
                results_out[cost][variant] = {
                    "net_cagr_pct": account.get("net_cagr_pct"),
                    "gross_cagr_pct": account.get("gross_cagr_pct"),
                    "win_rate_pct": account.get("win_rate_pct"),
                    "max_drawdown_pct": account.get("max_drawdown_pct"),
                    "ending_equity_inr": account.get("ending_equity_inr"),
                    "mean_exposure_pct": account.get("mean_exposure_pct"),
                    "fees_inr": account.get("fees_inr"),
                    "turnover_inr": account.get("turnover_inr"),
                    "performance": {
                        k: v
                        for k, v in account.get("performance", {}).items()
                        if k not in {"monthly_returns", "annual_returns"}
                    },
                    "costs": account.get("costs", {}),
                    "utilization_extended": account.get("utilization_extended", {}),
                    "holdings": account.get("holdings", {}),
                    "robustness": account.get("robustness", {}),
                    "monthly_returns": [
                        {
                            "month": r.get("month"),
                            "net_return_pct": r.get("net_return_pct"),
                        }
                        for r in account.get("monthly_returns", [])
                    ],
                    "annual_returns": [
                        {
                            "year": r.get("year"),
                            "net_return_pct": r.get("net_return_pct"),
                            "partial": r.get("partial"),
                        }
                        for r in account.get("annual_returns", [])
                    ],
                    "performance_contract": _dashboard_contract(account),
                    "nav": series.get("nav", []),
                    "exposure_pct": series.get("exposure_pct", []),
                    "drawdown_pct": series.get("drawdown_pct", []),
                }
        annual_out: dict[str, Any] = {}
        for cost in COSTS:
            annual_out[cost] = {}
            for variant in VARIANTS:
                years = _get(panel, "annual_resets", cost, variant, default={})
                annual_out[cost][variant] = {
                    year: {
                        "cumulative_return_pct": row.get("cumulative_return_pct"),
                        "net_cagr_pct": row.get("net_cagr_pct"),
                        "max_drawdown_pct": row.get("max_drawdown_pct"),
                        "win_rate_pct": row.get("win_rate_pct"),
                        "fees_inr": row.get("fees_inr"),
                        "mean_exposure_pct": row.get("mean_exposure_pct"),
                        "ending_equity_inr": row.get("ending_equity_inr"),
                        "partial_year": row.get("partial_year"),
                        "canonical_max_drawdown_pct": _get(
                            row,
                            "performance_contract",
                            "metrics",
                            "max_drawdown_pct",
                        ),
                        "canonical_largest_losing_trade_inr": _get(
                            row,
                            "performance_contract",
                            "metrics",
                            "largest_losing_trade_inr",
                        ),
                        "canonical_time_in_market_pct": _get(
                            row,
                            "performance_contract",
                            "metrics",
                            "time_in_market_pct",
                        ),
                    }
                    for year, row in years.items()
                }
        out["panels"][panel_id] = {
            "universe": panel.get("universe"),
            "panel_kind": panel.get("panel_kind"),
            "dates": series_dates,
            "results": results_out,
            "annual_resets": annual_out,
            "qualification_streaks": panel.get("qualification_streaks", {}),
            "sensitivity": panel.get("sensitivity", {}),
            "baseline_parity": panel.get("baseline_parity", {}),
        }
    return out


def render_dashboard(evidence: dict[str, Any]) -> str:
    data_json = json.dumps(
        dashboard_data(evidence), allow_nan=False, separators=(",", ":")
    ).replace("</", "<\\/")
    template = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Selective Sizing · rotating allocation-count experiment</title>
<style>
:root{color-scheme:dark;--bg:#0d1117;--panel:#161b22;--line:#30363d;--text:#e6edf3;--muted:#8b949e;--accent:#58a6ff;--good:#3fb950;--bad:#f85149}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
header{padding:18px 22px;border-bottom:1px solid var(--line);background:#010409}
h1{margin:0 0 6px;font-size:21px}h2{font-size:16px;margin:0 0 8px}h3{font-size:13px;color:var(--muted);margin:12px 0 6px;text-transform:uppercase;letter-spacing:.06em}
main{padding:18px 22px;display:grid;gap:16px;grid-template-columns:repeat(12,1fr)}
.controls{grid-column:1/-1;display:flex;flex-wrap:wrap;gap:10px;align-items:end;background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:12px}
label{display:flex;flex-direction:column;font-size:12px;color:var(--muted);gap:4px}select,button{background:#0d1117;color:var(--text);border:1px solid var(--line);border-radius:6px;padding:7px 9px;font-size:13px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:14px;min-width:0}.wide{grid-column:1/-1}.half{grid-column:span 6}.third{grid-column:span 4}@media(max-width:1000px){.half,.third{grid-column:1/-1}}
canvas{width:100%;height:280px;display:block}.small-canvas{height:210px}.legend{display:flex;flex-wrap:wrap;gap:10px;font-size:12px;color:var(--muted);margin-top:6px}
.legend span{display:flex;align-items:center;gap:4px}.dot{width:9px;height:9px;border-radius:2px;display:inline-block}
table{border-collapse:collapse;width:100%;font-size:12px}th,td{border-bottom:1px solid var(--line);padding:5px 7px;text-align:right;white-space:nowrap}th:first-child,td:first-child{text-align:left}th{color:var(--muted);font-weight:600}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}.kpi{background:#0d1117;border:1px solid var(--line);border-radius:6px;padding:10px}.kpi b{display:block;font-size:19px;margin-top:3px}.kpi span{font-size:11px;color:var(--muted)}
.note{font-size:12px;color:var(--muted)}.scroll{overflow:auto;max-height:360px}.heat td{min-width:42px;font-size:10px;text-align:center;padding:3px}.heat th{text-align:center;font-size:10px}.good{color:var(--good)}.bad{color:var(--bad)}
</style></head><body>
<header><h1>Selective Sizing · rotating allocation-count experiment</h1>
<div class="note">Research only · Rotation-4 frozen baseline · corrected Nifty 500 separate from symmetric Nifty 500/200 · exploratory reconstructed history, not point-in-time validation · no default or scheduled/live change.</div></header>
<main>
<div class="controls">
<label>Panel / universe<select id="panelSelector"></select></label>
<label>Cost scenario<select id="costSelector"></select></label>
<label>Profile / variant<select id="variantSelector"></select></label>
<label>Period<select id="periodSelector"><option value="full">Full 2015–2026</option><option value="2015-2020">2015–2020</option><option value="2021-2025">2021–2025</option><option value="2016-2020">2016–2020</option><option value="2022-2025">2022–2025</option><option value="excluding_2021">Excluding 2021</option></select></label>
<label>Account series<select id="modeSelector"><option value="continuous">Continuous account</option><option value="annual_reset">Independent annual resets</option></select></label>
</div>
<div class="card wide"><h2>Canonical backtest-performance@v1 definitions</h2><div class="note">Each account embeds the engine-owned contract; legacy positive max drawdown and fields remain unchanged. Canonical drawdowns are signed non-positive. Account CAGR uses 365.25/inclusive calendar days; daily risk uses 252 sessions/year sample stdev; Sharpe/Sortino use the printed scalar risk-free basis (ZERO_RATE here); Calmar = CAGR/abs(max drawdown). Trades classify rounded-paisa P&amp;L with breakevens in the win-rate denominator; profit factor is positive/|negative| P&amp;L (n/a with reason when undefined; all-loss is 0.0). Time in market is the share of evaluated sessions with invested value &gt; 0; exposure is invested/NAV at close. Nifty 500 benchmark analytics use only the locally retained official TRI (total return includes dividends; the portfolio is price-only and conservative for omitted dividends); Nifty 200 stays unavailable with reason. Static-exposure passive return is a diagnostic, not a timing-neutral replication. n/a items carry machine-readable reasons in the JSON contract.</div></div>
<div class="card wide"><h2>Selected account summary</h2><div id="kpis" class="kpis"></div><div id="parityNote" class="note"></div></div>
<div class="card wide"><h2>Equity curve comparison</h2><canvas id="equityCanvas"></canvas><div id="equityLegend" class="legend"></div></div>
<div class="card half"><h2>Underwater drawdown (%)</h2><canvas id="ddCanvas" class="small-canvas"></canvas></div>
<div class="card half"><h2>Capital utilization (%)</h2><canvas id="utilCanvas" class="small-canvas"></canvas></div>
<div class="card half"><h2>Annual net returns (%)</h2><canvas id="annualCanvas" class="small-canvas"></canvas></div>
<div class="card half"><h2>Monthly return heatmap</h2><div id="heatmap" class="scroll heat"></div></div>
<div class="card half"><h2>Transaction costs / turnover comparison</h2><canvas id="costCanvas" class="small-canvas"></canvas><canvas id="turnoverCanvas" class="small-canvas" style="margin-top:8px"></canvas><div id="costLegend" class="legend"></div></div>
<div class="card half"><h2>Holdings, repetition and utilization detail</h2><div id="holdingsTable" class="scroll"></div></div>
<div class="card wide"><h2>Side-by-side metrics (selected panel / cost)</h2><div id="summaryTable" class="scroll"></div></div>
<div class="card half"><h2>Qualification streak diagnostic</h2><div id="streakTable" class="scroll"></div><div class="note">Streak known at decision close T only; forward returns from next executable open, adjusted for intervening share actions/transfers; separate from primary selection and never fed back.</div></div>
<div class="card half"><h2>Sensitivity and baseline parity</h2><div id="sensitivityTable" class="scroll"></div><div id="parityPanel" class="note"></div></div>
</main>
<script id="evidence-data" type="application/json">__DATA__</script>
<script>
'use strict';
const DATA = JSON.parse(document.getElementById('evidence-data').textContent);
const COLORS = ['#58a6ff','#3fb950','#d29922','#f85149','#bc8cff','#39c5cf','#ff7b72'];
const fmt = (v,d=2,s='') => v===null||v===undefined ? 'n/a' : (typeof v==='number' ? (Number.isInteger(v)&&d===0?v.toLocaleString():v.toLocaleString(undefined,{minimumFractionDigits:d,maximumFractionDigits:d}))+s : String(v)+s);
const sel = id => document.getElementById(id);
function fillSelect(select, entries) { select.innerHTML=''; for (const [value,label] of entries){ const o=document.createElement('option'); o.value=value;o.textContent=label;select.appendChild(o);} }
fillSelect(sel('panelSelector'), DATA.panel_order.filter(p=>DATA.panels[p]).map(p=>[p,DATA.panel_titles[p]||p]));
fillSelect(sel('costSelector'), DATA.costs.map(c=>[c, c==='25'?'Standard 25 bps':'Stress 50 bps']));
fillSelect(sel('variantSelector'), DATA.variants.map(v=>[v,v]));
function current(){ const panel=DATA.panels[sel('panelSelector').value]; const cost=sel('costSelector').value; const variant=sel('variantSelector').value; const mode=sel('modeSelector').value; const period=sel('periodSelector').value; return {panel,cost,variant,mode,period,acct:panel.results[cost][variant]}; }
function periodIndices(dates, period){
  if(!dates) return [];
  const ranges={'full':[null,null],'2015-2020':['2015-01-01','2020-12-31'],'2021-2025':['2021-01-01','2025-12-31'],'2016-2020':['2016-01-01','2020-12-31'],'2022-2025':['2022-01-01','2025-12-31']};
  let idx = dates.map((_,i)=>i);
  if(ranges[period]){ const [a,b]=ranges[period]; idx=idx.filter(i=> (!a||dates[i]>=a)&&(!b||dates[i]<=b)); }
  if(period==='excluding_2021') idx=idx.filter(i=>!dates[i].startsWith('2021'));
  return idx;
}
function periodNavSeries(acct, idx, period){
  if(!idx.length) return [];
  if(period==='excluding_2021'){
    let level=acct.nav[0]/1e6; const out=[level];
    for(const i of idx){ level*=acct.nav[i+1]/acct.nav[i]; out.push(level); }
    return out;
  }
  return [acct.nav[idx[0]]/1e6,...idx.map(i=>acct.nav[i+1]/1e6)];
}
function periodDrawdownSeries(acct, idx, period){
  if(period==='excluding_2021'){
    const curve=periodNavSeries(acct,idx,period); let peak=curve[0]??0; const out=[];
    for(let j=1;j<curve.length;j++){ peak=Math.max(peak,curve[j]); out.push(100*(curve[j]/peak-1)); }
    return out;
  }
  return idx.map(i=>-acct.drawdown_pct[i+1]);
}
function drawLine(canvas, series, opts={}){
  const dpr=window.devicePixelRatio||1; const rect=canvas.getBoundingClientRect(); const W=Math.max(300,rect.width), H=Math.max(160,rect.height);
  canvas.width=W*dpr; canvas.height=H*dpr; const ctx=canvas.getContext('2d'); ctx.scale(dpr,dpr); ctx.clearRect(0,0,W,H);
  const pad={l:58,r:14,t:16,b:28}; const values=series.flatMap(s=>s.values).filter(v=>Number.isFinite(v));
  if(!values.length){ctx.fillStyle='#8b949e';ctx.fillText('No data',pad.l,30);return;}
  let lo=opts.min!==undefined?opts.min:Math.min(...values), hi=opts.max!==undefined?opts.max:Math.max(...values); if(lo===hi){lo-=1;hi+=1;}
  const xmax=Math.max(...series.map(s=>s.values.length-1),1);
  const X=i=>pad.l+(i/xmax)*(W-pad.l-pad.r); const Y=v=>pad.t+(1-(v-lo)/(hi-lo))*(H-pad.t-pad.b);
  ctx.strokeStyle='#30363d'; ctx.fillStyle='#8b949e'; ctx.font='10px system-ui'; ctx.lineWidth=1;
  for(let k=0;k<=4;k++){const v=lo+(hi-lo)*k/4; const y=Y(v); ctx.beginPath();ctx.moveTo(pad.l,y);ctx.lineTo(W-pad.r,y);ctx.stroke(); ctx.fillText(fmt(v,opts.digits??1),4,y+3);}
  for(const s of series){
    ctx.strokeStyle=s.color||'#58a6ff'; ctx.lineWidth=s.width||1.7; ctx.globalAlpha=s.alpha??1; ctx.beginPath();
    s.values.forEach((v,i)=>{ if(!Number.isFinite(v))return; const x=X(i),y=Y(v); if(i===0)ctx.moveTo(x,y); else ctx.lineTo(x,y); }); ctx.stroke(); ctx.globalAlpha=1;
  }
  if(opts.xLabels && opts.xLabels.length){ ctx.fillStyle='#8b949e'; const idxs=[0,Math.floor((opts.xLabels.length-1)/2),opts.xLabels.length-1]; for(const i of [...new Set(idxs)]) ctx.fillText(String(opts.xLabels[i]),Math.min(W-pad.r-58,X(i)),H-8); }
  if(opts.zeroLine!==undefined && opts.zeroLine>=lo && opts.zeroLine<=hi){ const y=Y(opts.zeroLine); ctx.strokeStyle='#8b949e'; ctx.setLineDash([4,4]); ctx.beginPath();ctx.moveTo(pad.l,y);ctx.lineTo(W-pad.r,y);ctx.stroke(); ctx.setLineDash([]); }
}
function drawBars(canvas, labels, values, opts={}){
  const dpr=window.devicePixelRatio||1; const rect=canvas.getBoundingClientRect(); const W=Math.max(300,rect.width), H=Math.max(160,rect.height);
  canvas.width=W*dpr; canvas.height=H*dpr; const ctx=canvas.getContext('2d'); ctx.scale(dpr,dpr); ctx.clearRect(0,0,W,H);
  const pad={l:58,r:12,t:14,b:38}; if(!values.length||!values.some(v=>Number.isFinite(v))){ctx.fillStyle='#8b949e';ctx.fillText('No data',pad.l,30);return;}
  let lo=Math.min(0,...values.filter(Number.isFinite)), hi=Math.max(0,...values.filter(Number.isFinite)); if(lo===hi){lo-=1;hi+=1;}
  const Y=v=>pad.t+(1-(v-lo)/(hi-lo))*(H-pad.t-pad.b); ctx.strokeStyle='#30363d'; ctx.fillStyle='#8b949e'; ctx.font='10px system-ui';
  for(let k=0;k<=4;k++){const v=lo+(hi-lo)*k/4; const y=Y(v); ctx.beginPath();ctx.moveTo(pad.l,y);ctx.lineTo(W-pad.r,y);ctx.stroke(); ctx.fillText(fmt(v,opts.digits??1),4,y+3);}
  const bw=(W-pad.l-pad.r)/Math.max(labels.length,1); labels.forEach((lab,i)=>{const v=values[i]; if(!Number.isFinite(v))return; const x=pad.l+i*bw+bw*.15; const y0=Y(0), y=Y(v); ctx.fillStyle=v>=0?(opts.color||'#3fb950'):'#f85149'; ctx.fillRect(x,Math.min(y,y0),bw*.7,Math.max(1,Math.abs(y-y0))); ctx.fillStyle='#8b949e'; ctx.save(); ctx.translate(pad.l+i*bw+bw*.45,H-8); ctx.rotate(labels.length>10?-Math.PI/4:0); ctx.textAlign=labels.length>10?'right':'center'; ctx.fillText(String(lab),0,0); ctx.restore();});
}
function renderKpis(c){
  const a=c.acct, p=a.performance, k=[]; const add=(label,value)=>k.push(`<div class="kpi"><span>${label}</span><b>${value}</b></div>`);
  add('Selected', `${sel('panelSelector').selectedOptions[0].textContent} · ${sel('costSelector').selectedOptions[0].textContent} · ${c.variant}`);
  add('Net CAGR', fmt(a.net_cagr_pct,4,'%')); add('Gross CAGR before costs', fmt(a.gross_cagr_pct,4,'%'));
  add('Annual reset mode', c.mode==='annual_reset'?'Independent January resets':'Continuous 2015–2026 account');
  if(c.mode==='annual_reset'){ const years=c.panel.annual_resets[c.cost][c.variant]||{}; const vals=Object.values(years).map(r=>r.cumulative_return_pct); add('Mean annual reset return', fmt(vals.length?vals.reduce((x,y)=>x+y,0)/vals.length:null,2,'%')); add('Positive reset years', fmt(vals.filter(v=>v>0).length,0)); add('Worst reset year', fmt(vals.length?Math.min(...vals):null,2,'%')); add('Partial 2026 return', fmt((years['2026']||{}).cumulative_return_pct,2,'%')); }
  else { add('Ending capital', '₹'+fmt(a.ending_equity_inr,2)); add('Win rate', fmt(a.win_rate_pct,4,'%')); add('Max drawdown', fmt(a.max_drawdown_pct,4,'%')); add('Mean utilization', fmt(a.mean_exposure_pct,2,'%')); add('Fees', '₹'+fmt(a.fees_inr,2)); add('Turnover', '₹'+fmt(a.turnover_inr,2)); add('Sharpe (rf=0)', fmt(p.sharpe_ratio_rf0,3)); add('Sortino (rf=0)', fmt(p.sortino_ratio_rf0,3)); add('Profit factor', fmt(p.profit_factor,3));
    const pc=a.performance_contract||{}; const cm=pc.metrics||{}; const cb=pc.benchmark_relative||{}; const rf=((pc.provenance||{}).risk_free)||{}; add('Canonical max DD signed', fmt(cm.max_drawdown_pct,4,'%')); add('Canonical largest loss', '₹'+fmt(cm.largest_losing_trade_inr,2)); add('Canonical time in market', fmt(cm.time_in_market_pct,2,'%')); add('Canonical RF', fmt(rf.rf_annual_pct,2,'%')+' '+(rf.rf_basis||'n/a')); add('Benchmark alpha / beta', cb.status==='AVAILABLE' ? fmt(cb.alpha_annualized_pct,2,'%')+' / '+fmt(cb.beta,3) : 'n/a ('+(cb.reason||'UNAVAILABLE')+')'); }
  sel('kpis').innerHTML=k.join('');
  const par=c.panel.baseline_parity||{}; const pc=par[c.cost]; sel('parityNote').textContent = pc ? `Rotation-4 baseline parity at this cost: ${pc.passed?'PASS':'FAIL'} — curve exact=${pc.curve_exact_equal}, fills exact=${pc.fills_exact_equal}, saved metrics match=${!(pc.saved_reference_diffs||[]).length}.` : '';
}
function renderCharts(c){
  const panel=c.panel, cost=c.cost, variant=c.variant;
  if(c.mode==='annual_reset'){
    const years=panel.annual_resets[cost][variant]||{}; const labels=Object.keys(years).sort(); const vals=labels.map(y=>years[y].cumulative_return_pct);
    drawBars(sel('equityCanvas'), labels, vals, {digits:1});
    sel('equityLegend').textContent='Independent annual reset calendar-year returns (%) for '+variant;
    drawBars(sel('ddCanvas'), labels, labels.map(y=>years[y].max_drawdown_pct), {digits:1,color:'#f85149'});
    drawLine(sel('utilCanvas'), [{values:labels.map(y=>years[y].mean_exposure_pct),color:'#58a6ff'}], {min:0,max:100,digits:0});
    drawBars(sel('annualCanvas'), labels, vals, {digits:1});
  } else {
    const dates=panel.dates||[];
    const selected=panel.results[cost][variant];
    const idx=periodIndices(dates,c.period);
    const navOf=acct=>periodNavSeries(acct,idx,c.period);
    const navDates=idx.length===0?[]:[dates[idx[0]],...idx.map(i=>dates[i])];
    const series=[{values:navOf(selected),color:'#58a6ff',width:2.4,label:variant,selected:true}];
    for(const [i,v] of DATA.variants.entries()){ if(v===variant) continue; const acct=panel.results[cost][v]; if(!acct) continue; series.push({values:navOf(acct),color:COLORS[i%COLORS.length],width:1.1,alpha:.32,label:v,selected:false}); }
    drawLine(sel('equityCanvas'), series, {xLabels:navDates.map(d=>d.slice(0,7)),digits:2,zeroLine:undefined});
    sel('equityLegend').innerHTML=series.map(s=>`<span><i class="dot" style="background:${s.color}"></i>${s.selected?s.label:'comparison '+s.label}</span>`).join('')+'<span>₹ million NAV; selected variant '+variant+' bold; period '+c.period+'</span>';
    drawLine(sel('ddCanvas'), [{values:periodDrawdownSeries(selected,idx,c.period),color:'#f85149'}], {max:0,digits:0,xLabels:idx.map(i=>dates[i].slice(0,7))});
    drawLine(sel('utilCanvas'), [{values:idx.map(i=>selected.exposure_pct[i]),color:'#58a6ff'}], {min:0,max:100,digits:0,xLabels:idx.map(i=>dates[i].slice(0,7))});
    const ann=selected.annual_returns||[]; drawBars(sel('annualCanvas'), ann.map(r=>String(r.year)), ann.map(r=>r.net_return_pct), {digits:1});
  }
  // Monthly heatmap
  const monthly=(c.mode==='annual_reset'? [] : (c.acct.monthly_returns||[]));
  if(monthly.length){ const byYear={}; for(const r of monthly){ const [y,m]=String(r.month).split('-'); (byYear[y]??={})[m]=r.net_return_pct; }
    let h='<table><thead><tr><th>Year</th>'; for(let m=1;m<=12;m++)h+=`<th>${m}</th>`; h+='</tr></thead><tbody>';
    for(const y of Object.keys(byYear).sort()){ h+=`<tr><td>${y}</td>`; for(let m=1;m<=12;m++){ const key=String(m).padStart(2,'0'); const v=byYear[y][key]; const alpha=v===undefined?0:Math.min(1,Math.abs(v)/8); const bg=v===undefined?'transparent':v>=0?`rgba(63,185,80,${.15+.65*alpha})`:`rgba(248,81,73,${.15+.65*alpha})`; h+=`<td style="background:${bg}">${v===undefined?'':fmt(v,1)}</td>`; } h+='</tr>'; }
    sel('heatmap').innerHTML=h+'</tbody></table>';
  } else sel('heatmap').innerHTML='<div class="note">Select continuous account mode to view monthly returns.</div>';
  // Cost and turnover bars
  const labels=DATA.variants, costs=labels.map(v=>parseFloat(panel.results[cost][v].costs.transaction_costs_pct_average_equity||0)), turns=labels.map(v=>parseFloat(panel.results[cost][v].costs.gross_turnover_inr||0)/1e7);
  drawBars(sel('costCanvas'), labels, costs, {digits:3,color:'#d29922'});
  drawBars(sel('turnoverCanvas'), labels, turns, {digits:1,color:'#58a6ff'});
  sel('costLegend').innerHTML='<span>Upper: transaction costs as % of average equity. Lower: gross turnover in ₹ crore. See side-by-side table for orders, fills and component split.</span>';
  // Holdings table
  const a=c.acct, u=a.utilization_extended||{}, h=a.holdings||{};
  sel('holdingsTable').innerHTML=`<table><tbody>
   <tr><td>Average unique symbols held</td><td>${fmt(h.average_unique_companies_held,2)}</td></tr>
   <tr><td>Maximum unique symbols held</td><td>${fmt(h.maximum_unique_companies_held,2)}</td></tr>
   <tr><td>Average allocation positions</td><td>${fmt(h.average_allocation_positions_held,2)}</td></tr>
   <tr><td>Maximum companies across multiple allocations</td><td>${fmt(h.maximum_companies_in_multiple_allocations,0)}</td></tr>
   <tr><td>Average holding sessions (closed)</td><td>${fmt(h.average_holding_sessions_closed_trips,2)}</td></tr>
   <tr><td>Median holding sessions (closed)</td><td>${fmt(h.median_holding_sessions_closed_trips,2)}</td></tr>
   <tr><td>Maximum symbol concentration %</td><td>${fmt(h.maximum_company_concentration_pct,2)}</td></tr>
   <tr><td>Maximum sector/industry proxy concentration %</td><td>${fmt(h.maximum_sector_and_industry_proxy_concentration_pct,2)}</td></tr>
   <tr><td>First purchase session utilization %</td><td>${fmt(u.first_purchase_close_utilization_pct,2)}</td></tr>
   <tr><td>Mean / median invested %</td><td>${fmt(u.mean_invested_pct,2)} / ${fmt(u.median_invested_pct,2)}</td></tr>
   <tr><td>Sessions 75–90 / 90–95 / 95–100 %</td><td>${fmt(u.sessions_75_90_pct,2)} / ${fmt(u.sessions_90_95_pct,2)} / ${fmt(u.sessions_95_100_pct,2)}</td></tr>
   <tr><td>Time to first 95% / longest below 95% (sessions)</td><td>${fmt(u.time_to_first_95_sessions,0)} / ${fmt(u.longest_below_95_sessions,0)}</td></tr>
   <tr><td>Mean cash unavailable to rotation %</td><td>${fmt(u.mean_cash_unavailable_to_rotation_pct,2)}</td></tr>
   <tr><td>Unfilled / partial purchase orders</td><td>${fmt(u.unfilled_purchase_orders,0)} / ${fmt(u.partial_purchase_orders,0)}</td></tr>
   </tbody></table>`;
  // Summary table
  let table='<table><thead><tr><th>Metric</th>'+DATA.variants.map(v=>`<th>${v}</th>`).join('')+'</tr></thead><tbody>';
  const row=(label,fn)=>{ table+=`<tr><td>${label}</td>`+DATA.variants.map(v=>`<td>${fn(panel.results[cost][v],v)}</td>`).join('')+'</tr>'; };
  const canonicalOf=a=>a.performance_contract||{metrics:{},benchmark_relative:{},provenance:{},unavailable:{}};
  const canonicalValue=(pc,key,d=3,s='')=>{const v=(pc.metrics||{})[key]; if(v!==null&&v!==undefined&&Number.isFinite(Number(v))) return fmt(v,d,s); const reasons=((pc.unavailable||{})[key]||[]); return reasons.length?'n/a ('+reasons.join(', ')+')':'n/a';};
  const benchmarkValue=(pc,key,d=3,s='')=>{const b=pc.benchmark_relative||{}; if(b.status==='AVAILABLE'&&b[key]!==null&&b[key]!==undefined) return fmt(b[key],d,s); if(b.status!=='AVAILABLE') return 'n/a ('+(b.reason||'BENCHMARK_UNAVAILABLE')+')'; const reasons=((pc.unavailable||{})['benchmark_relative.'+key]||[]); return reasons.length?'n/a ('+reasons.join(', ')+')':'n/a';};
  row('Net CAGR %',a=>fmt(a.net_cagr_pct,4)); row('Gross CAGR before costs %',a=>fmt(a.gross_cagr_pct,4)); row('Win rate %',a=>fmt(a.win_rate_pct,4)); row('Maximum drawdown %',a=>fmt(a.max_drawdown_pct,4)); row('Ending capital ₹',a=>'₹'+fmt(a.ending_equity_inr,2)); row('Average utilization %',a=>fmt(a.mean_exposure_pct,2)); row('Total fees ₹',a=>'₹'+fmt(a.fees_inr,2)); row('Gross turnover ₹',a=>'₹'+fmt(a.turnover_inr,2)); row('Average holding sessions',a=>fmt(a.holdings.average_holding_sessions_closed_trips,2)); row('Average unique symbols',a=>fmt(a.holdings.average_unique_companies_held,2)); row('Positive complete years',a=>fmt(a.performance.positive_years,0)); row('Peak→recovery sessions',a=>fmt(a.performance.drawdown_peak_to_recovery_sessions,0)); row('Sharpe (rf=0)',a=>fmt(a.performance.sharpe_ratio_rf0,3)); row('Sortino (rf=0)',a=>fmt(a.performance.sortino_ratio_rf0,3)); row('Profit factor',a=>fmt(a.performance.profit_factor,3)); row('Costs % average equity',a=>fmt(a.costs.transaction_costs_pct_average_equity,4));
  row('Canonical max drawdown % (signed)',a=>canonicalValue(canonicalOf(a),'max_drawdown_pct',4,'%'));
  row('Canonical max drawdown ₹ (signed)',a=>canonicalValue(canonicalOf(a),'max_drawdown_inr',2));
  row('Canonical largest winning trade ₹',a=>canonicalValue(canonicalOf(a),'largest_winning_trade_inr',2));
  row('Canonical largest losing trade ₹',a=>canonicalValue(canonicalOf(a),'largest_losing_trade_inr',2));
  row('Canonical median winning / losing trade ₹',a=>{const pc=canonicalOf(a); return canonicalValue(pc,'median_winning_trade_inr',2)+' / '+canonicalValue(pc,'median_losing_trade_inr',2);});
  row('Canonical Sharpe / Sortino / Calmar',a=>{const pc=canonicalOf(a); return canonicalValue(pc,'sharpe_ratio',3)+' / '+canonicalValue(pc,'sortino_ratio',3)+' / '+canonicalValue(pc,'calmar_ratio',3);});
  row('Canonical time in market % (sessions)',a=>{const pc=canonicalOf(a); return canonicalValue(pc,'time_in_market_pct',2,'%')+' ('+canonicalValue(pc,'sessions_with_exposure',0)+')';});
  row('Canonical mean / median exposure %',a=>{const pc=canonicalOf(a); return canonicalValue(pc,'mean_exposure_pct',2)+' / '+canonicalValue(pc,'median_exposure_pct',2);});
  row('Canonical longest losing streak trades/days/months',a=>{const pc=canonicalOf(a); return canonicalValue(pc,'longest_losing_streak_trades',0)+' / '+canonicalValue(pc,'longest_losing_streak_days',0)+' / '+canonicalValue(pc,'longest_losing_streak_months',0);});
  row('Canonical risk-free % / basis',a=>{const pc=canonicalOf(a); const rf=((pc.provenance||{}).risk_free)||{}; return fmt(rf.rf_annual_pct,2)+' / '+(rf.rf_basis||'n/a');});
  row('Canonical benchmark status / reason',a=>{const pc=canonicalOf(a); const b=pc.benchmark_relative||{}; return (b.status||'n/a')+' / '+(b.reason||'n/a');});
  row('Canonical benchmark alpha % / beta / R²',a=>{const pc=canonicalOf(a); return benchmarkValue(pc,'alpha_annualized_pct',2)+' / '+benchmarkValue(pc,'beta',3)+' / '+benchmarkValue(pc,'r_squared',3);});
  row('Canonical benchmark tracking error % / info ratio',a=>{const pc=canonicalOf(a); return benchmarkValue(pc,'tracking_error_annualized_pct',2)+' / '+benchmarkValue(pc,'information_ratio',3);});
  row('Canonical up / down capture %',a=>{const pc=canonicalOf(a); return benchmarkValue(pc,'up_capture_pct',2)+' / '+benchmarkValue(pc,'down_capture_pct',2);});
  sel('summaryTable').innerHTML=table+'</tbody></table>';
  // Streak table
  const st=panel.qualification_streaks||{}; let sh='<table><thead><tr><th>Streak bucket</th><th>Obs</th><th>Symbols</th><th>5s mean %</th><th>10s mean %</th><th>20s mean %</th><th>20s trimmed %</th></tr></thead><tbody>';
  for(const [b,bd] of Object.entries(st.buckets||{})){ sh+=`<tr><td>${b}</td><td>${fmt(bd.qualification_observations,0)}</td><td>${fmt(bd.distinct_symbols,0)}</td>`+['5_sessions','10_sessions','20_sessions'].map(hz=>`<td>${fmt((bd.horizons[hz]||{}).mean_return_pct,2)}</td>`).join('')+`<td>${fmt(((bd.horizons['20_sessions']||{}).trimmed_mean_pct_excluding_top_bottom_1pct),2)}</td></tr>`; }
  sel('streakTable').innerHTML=sh+'</tbody></table>';
  // Sensitivity
  const sens=panel.sensitivity||{}; let ss='<table><thead><tr><th>Sensitivity</th><th>Variant</th><th>Net CAGR %</th><th>Win %</th><th>Max DD %</th></tr></thead><tbody>';
  for(const [d,row] of Object.entries(sens.fresh_start_dates||{})) for(const [v,r] of Object.entries(row)) ss+=`<tr><td>Fresh start ${d}</td><td>${v}</td><td>${fmt(r.net_cagr_pct,3)}</td><td>${fmt(r.win_rate_pct,2)}</td><td>${fmt(r.max_drawdown_pct,2)}</td></tr>`;
  for(const [v,row] of Object.entries(sens.rotation_phase_offsets||{})) for(const [o,r] of Object.entries(row)) ss+=`<tr><td>Phase offset ${o} · ${v}</td><td>${v}</td><td>${fmt(r.net_cagr_pct,3)}</td><td>${fmt(r.win_rate_pct,2)}</td><td>${fmt(r.max_drawdown_pct,2)}</td></tr>`;
  sel('sensitivityTable').innerHTML=ss+'</tbody></table>';
  const par=panel.baseline_parity||{}; sel('parityPanel').innerHTML='<b>Baseline parity:</b> '+Object.entries(par).map(([c,p])=>`${c} bps: ${p.passed?'PASS':'FAIL'} (curve exact ${p.curve_exact_equal}, fills exact ${p.fills_exact_equal}, saved metrics ${!(p.saved_reference_diffs||[]).length?'exact':'differ'})`).join(' · ');
}
function render(){ const c=current(); if(!c.acct) return; renderKpis(c); renderCharts(c); }
for(const id of ['panelSelector','costSelector','variantSelector','periodSelector','modeSelector']) sel(id).addEventListener('change',render);
window.addEventListener('resize',()=>render()); render();
</script></body></html>"""
    return template.replace("__DATA__", data_json)


def write_artifacts(evidence: dict[str, Any], output_json: Path) -> dict[str, Path]:
    output_json = Path(output_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    prefix = output_json.with_suffix("")
    paths = {
        "json": output_json,
        "markdown": output_json.with_suffix(".md"),
        "html": output_json.with_suffix(".html"),
    }
    output_json.write_text(
        json.dumps(evidence, sort_keys=False, allow_nan=False, separators=(",", ":"))
        + "\n"
    )
    paths["markdown"].write_text(render_markdown(evidence))
    paths["html"].write_text(render_dashboard(evidence))
    csv_sets = {
        "summary": summary_rows(evidence),
        "annual_reset": annual_reset_rows(evidence),
        "monthly_returns": monthly_rows(evidence),
        "annual_returns": annual_rows(evidence),
        "qualification_streaks": streak_rows(evidence),
        "robustness": robustness_rows(evidence),
        "sensitivity": sensitivity_rows(evidence),
        "controls": control_rows(evidence),
    }
    for name, rows in csv_sets.items():
        path = prefix.parent / f"rotation_allocations_{name}.csv"
        _write_csv(path, rows)
        paths[name] = path
    # Dedicated cost, utilization and holdings/repetition views from summary rows.
    rows = csv_sets["summary"]
    cost_fields = [
        "panel",
        "universe",
        "cost_bps",
        "variant",
        "allocations",
        "executed_purchase_orders",
        "executed_sale_orders",
        "executed_orders",
        "fills",
        "partial_purchase_orders",
        "cancelled_unfilled_purchase_orders",
        "closed_round_trips",
        "total_purchase_value_inr",
        "total_sale_value_inr",
        "gross_turnover_inr",
        "annualized_turnover_x_average_portfolio",
        "brokerage_inr",
        "stt_inr",
        "gst_inr",
        "exchange_inr",
        "ipft_inr",
        "sebi_inr",
        "stamp_duty_inr",
        "dp_charges_inr",
        "additional_stress_inr",
        "total_transaction_costs_inr",
        "average_cost_per_executed_order_inr",
        "transaction_costs_pct_average_equity",
        "annualized_costs_pct_average_equity",
        "gross_cagr_pct",
        "net_cagr_pct",
        "estimated_cost_drag_cagr_pp",
    ]
    _write_csv(
        prefix.parent / "rotation_allocations_cost_turnover.csv",
        [{k: r.get(k) for k in cost_fields} for r in rows],
    )
    util_fields = [
        "panel",
        "universe",
        "cost_bps",
        "variant",
        "allocations",
        "first_purchase_session",
        "first_purchase_close_utilization_pct",
        "mean_exposure_pct",
        "median_exposure_pct",
        "minimum_invested_pct",
        "maximum_invested_pct",
        "average_idle_cash_pct",
        "sessions_75_90_pct",
        "sessions_90_95_pct",
        "sessions_95_100_pct",
        "time_to_first_95_sessions",
        "longest_below_95_sessions",
        "mean_cash_unavailable_to_rotation_pct",
        "mean_same_open_sale_proceeds_settlement_proxy_pct",
    ]
    _write_csv(
        prefix.parent / "rotation_allocations_utilization.csv",
        [{k: r.get(k) for k in util_fields} for r in rows],
    )
    hold_fields = [
        "panel",
        "universe",
        "cost_bps",
        "variant",
        "allocations",
        "average_unique_companies_held",
        "maximum_unique_companies_held",
        "average_allocation_positions_held",
        "maximum_allocation_positions_held",
        "average_holding_sessions_closed_trips",
        "median_holding_sessions_closed_trips",
        "maximum_companies_in_multiple_allocations",
        "maximum_company_concentration_pct",
        "maximum_sector_and_industry_proxy_concentration_pct",
    ]
    _write_csv(
        prefix.parent / "rotation_allocations_holdings_repetition.csv",
        [{k: r.get(k) for k in hold_fields} for r in rows],
    )
    parity_rows = []
    for panel_id in PANEL_ORDER:
        panel = _get(evidence, "panels", panel_id)
        if not panel:
            continue
        for cost, check in panel.get("baseline_parity", {}).items():
            parity_rows.append(
                {
                    "panel": panel_id,
                    "cost_bps": int(cost),
                    **{
                        k: v
                        for k, v in check.items()
                        if not isinstance(v, (dict, list))
                    },
                    "saved_reference_diffs_json": json.dumps(
                        check.get("saved_reference_diffs")
                    ),
                    "audit_row_diffs_json": json.dumps(check.get("audit_row_diffs")),
                }
            )
    paths["parity"] = prefix.parent / "rotation_allocations_parity.csv"
    _write_csv(paths["parity"], parity_rows)
    return paths
