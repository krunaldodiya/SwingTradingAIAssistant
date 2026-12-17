"""Twenty-session observations of actual entries in the daily research account."""

from collections import Counter, defaultdict
from math import isclose
from statistics import mean, median

import signal_funnel

HORIZON = 20
EXISTING_COMPANY = {"existing_allocation_add", "existing_company_new_allocation"}


def filled_company_outcome(fill, window, series, actions, unsafe, dividends, fee):
    """Measure an actual fill through a fixed observed mark with both modeled fees."""
    opening, phase, name, side, shares, price, paid, _ = fill
    if phase != "OPEN" or side != "BUY" or window[0] != opening:
        raise ValueError("company outcome requires the original next-open purchase")
    notional = shares * price
    if not isclose(paid / notional, fee, rel_tol=0, abs_tol=1e-10):
        raise ValueError("company outcome opening fee differs from the replay")
    actual_open = series.bars[series.date_to_idx[opening]].open
    if not isclose(actual_open, price, rel_tol=0, abs_tol=1e-8):
        raise ValueError("company outcome opening price differs from the replay")
    if len(window) != HORIZON:
        return "right_censored", None
    if name in actions.get(opening, {}) or (opening, name) in dividends:
        return "opening_action_entitlement", None
    status, observed = signal_funnel.switch_mark(
        series, name, window, HORIZON, actions, unsafe, dividends
    )
    if observed is None:
        return status, None
    capital = notional + paid
    terminal_value, cash_income = observed
    net_pnl = notional * (terminal_value * (1 - fee) + cash_income) - capital
    return "observed", (100 * net_pnl / capital, capital, net_pnl)


def summarize_company_outcomes(rows):
    statuses = Counter(row["status"] for row in rows)
    eligible = [row for row in rows if row["mark"] is not None]
    grouped = defaultdict(list)
    for row in eligible:
        grouped[row["issuer"]].append(row["mark"])
    counts = sorted((len(marked) for marked in grouped.values()), reverse=True)
    all_marks = [row["mark"] for row in eligible]
    returns = [row[0] for row in all_marks]
    cost = sum(row[1] for row in all_marks)
    pnl = sum(row[2] for row in all_marks)
    contribution = sorted(
        (abs(sum(row[2] for row in issuer)) for issuer in grouped.values()),
        reverse=True,
    )
    return {
        "fills": len(rows),
        "statuses": dict(statuses),
        "observed": len(returns),
        "issuers_observed": len(grouped),
        "trade_mean_net_return_pct": mean(returns) if returns else None,
        "trade_median_net_return_pct": median(returns) if returns else None,
        "trade_positive_pct": 100 * sum(value > 0 for value in returns) / len(returns)
        if returns
        else None,
        "issuer_equal_mean_net_return_pct": mean(
            mean(row[0] for row in marked) for marked in grouped.values()
        )
        if grouped
        else None,
        "cost_weighted_net_return_pct": 100 * pnl / cost if cost else None,
        "top_five_issuer_observation_share_pct": 100 * sum(counts[:5]) / len(returns)
        if returns
        else None,
        "top_five_issuer_abs_pnl_share_pct": 100
        * sum(contribution[:5])
        / sum(contribution)
        if sum(contribution)
        else None,
    }


def company_outcome_diagnostic(
    days, observations, data, actions, unsafe, dividends, bps, regimes
):
    indexes = {day: i for i, day in enumerate(days)}
    groups = defaultdict(list)
    cohorts = defaultdict(Counter)
    for review, fill, classification, issuer in observations:
        opening, _, name, *_ = fill
        if indexes[opening] != indexes[review] + 1:
            raise ValueError("company outcome used a nonadjacent decision and opening")
        window = days[indexes[opening] : indexes[opening] + HORIZON]
        maturity = str(window[-1]) if len(window) == HORIZON else None
        kind = classification
        if kind == "unresolved_company" or issuer is None:
            status, mark = "unresolved_company", None
            kind = "unresolved_company"
        else:
            status, mark = filled_company_outcome(
                fill,
                window,
                data[name],
                actions,
                unsafe,
                dividends,
                bps / 20000,
            )
        row = {
            "issuer": issuer,
            "status": status,
            "mark": mark,
            "regime": regimes[review][0],
        }
        groups[kind].append(row)
        cohort = cohorts[str(review), maturity, classification, status]
        cohort["count"] += 1
        cohort["observed_wins"] += mark is not None and mark[0] > 0
        if kind in EXISTING_COMPANY:
            groups["existing_company_combined"].append(row)
    by_kind = {
        kind: {
            **summarize_company_outcomes(rows),
            "by_decision_regime": {
                regime: summarize_company_outcomes(
                    [row for row in rows if row["regime"] == regime]
                )
                for regime in sorted({row["regime"] for row in rows})
            },
        }
        for kind, rows in groups.items()
    }
    return {
        "by_kind": by_kind,
        "cohorts": [
            {
                "review_date": review,
                "maturity_date": maturity,
                "original_kind": kind,
                "status": status,
                "count": counts["count"],
                "observed_wins": counts["observed_wins"],
            }
            for (review, maturity, kind, status), counts in sorted(cohorts.items())
        ],
    }
