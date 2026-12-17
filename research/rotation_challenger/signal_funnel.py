"""Retrospective signal frequency and five-session forward price diagnostics."""

import csv
import json
import sys
from collections import Counter, defaultdict, deque
from math import isfinite
from pathlib import Path
from random import Random
from statistics import correlation, mean, pstdev, quantiles

import rotation
import study
from precommitted import PULLBACK_SESSIONS, pullback_open, pullback_step, pullback_veto

from swing_trading_ai_assistant.historical_evaluation import shared_strategy as shared

SIGNAL_COSTS = (25, 35, 50, 100)
CONSISTENCY_ARM = "industry_momentum_consistency"
PULLBACK_ARM = "industry_pullback_reclaim"


def aligned_eq_returns(series, window):
    """Read exactly 61 action-normalized closes from the review-date prefix."""
    if series is None or len(window) != 61:
        return "missing", ()
    end = series.date_to_idx.get(window[-1], -1)
    if end < 60:
        return "missing", ()
    bars = series.bars[end - 60 : end + 1]
    if tuple(bar.session for bar in bars) != tuple(window) or any(
        not isfinite(bar.close) or bar.close <= 0 for bar in bars
    ):
        return "missing", ()
    returns = tuple(
        current.close / previous.close - 1
        for previous, current in zip(bars[:-1], bars[1:], strict=True)
    )
    if not all(map(isfinite, returns)):
        return "missing", ()
    if max(returns) - min(returns) <= 1e-12:
        return "constant", ()
    return "measurable", returns


def correlation_shortlist(order, industries, series, window, uncertain):
    """Apply the native industry cap and a fixed within-shortlist correlation veto."""
    selected = {}
    counts = Counter()
    pairs = Counter()
    rejected = []
    for name in order:
        industry = industries.get(name)
        if not industry or counts[industry] == 2:
            continue
        candidate = (
            ("uncertain", ())
            if name in uncertain
            else aligned_eq_returns(series.get(name), window)
        )
        status, returns = candidate
        vetoes = []
        for incumbent, (other_status, other_returns) in selected.items():
            if status == other_status == "measurable":
                pairs["measurable"] += 1
                value = correlation(returns, other_returns)
                if value >= 0.70:
                    vetoes.append(
                        {
                            "selected": incumbent,
                            "pearson": value,
                            "cross_industry": industry != industries[incumbent],
                        }
                    )
            else:
                for limitation in {status, other_status} - {"measurable"}:
                    pairs[limitation] += 1
                pairs["unmeasurable"] += 1
        if vetoes:
            rejected.append({"candidate": name, "pairs": vetoes})
            continue
        selected[name] = candidate
        counts[industry] += 1
        if len(selected) == 10:
            break
    return list(selected), {
        "pair_counts": dict(sorted(pairs.items())),
        "correlation_rejections": rejected,
    }


def advancing_sessions(bars, end):
    """Count rising closes in the 60 comparisons ending 20 bars before review."""
    return sum(bars[i].close > bars[i - 1].close for i in range(end - 79, end - 19))


def consistency_rank(industry_rank, data, day):
    advances = {
        name: advancing_sessions(data[name].bars, data[name].date_to_idx[day])
        for name in industry_rank
    }
    ranks = rotation.percentiles(advances)
    return {
        name: 0.75 * score + 0.25 * ranks[name] for name, score in industry_rank.items()
    }


def five_session_mark(panel, i, name, blocked, locks, announced, actions):
    """Mark a hypothetical next-open to fifth-close signal, without account state."""
    data, _, _, _, days = panel
    window = days[i + 1 : i + 6]
    if len(window) < 5:
        return "pending", None
    if name in blocked.get(window[0], ()):
        return "entry_blocked", None
    if name in actions.get(window[0], ()):
        return "entry_action_cancels_order", None
    if any(
        name in locks.get(day, ()) or name in announced.get(day, ()) for day in window
    ):
        return "known_event_or_lock", None
    series = data[name]
    if any(day not in series.date_to_idx for day in window):
        return "missing_bar", None
    entry = series.bars[series.date_to_idx[window[0]]].open
    exit_price = series.bars[series.date_to_idx[window[-1]]].close
    return "marked", exit_price / entry


def cost_outcomes(gross_marks):
    if not gross_marks:
        return {}
    scores = {}
    for bps in SIGNAL_COSTS:
        fee = bps / 20_000
        net = [100 * (gross * (1 - fee) / (1 + fee) - 1) for gross in gross_marks]
        scores[bps] = {
            "win_pct": 100 * sum(value > 0 for value in net) / len(net),
            "mean_net_pct": sum(net) / len(net),
        }
    return scores


def shortlist_reason(name, ranks, selected, sectors):
    if not sectors.get(name):
        return "missing_industry"
    selected_ahead = [s for s in selected if ranks[s] < ranks[name]]
    if len(selected_ahead) == 10:
        return "basket_full"
    if sum(sectors[s] == sectors[name] for s in selected_ahead) >= 2:
        return "industry_cap"
    raise ValueError(f"unexplained omission for {name}")


def audit_rank_reviews(  # noqa: C901 - matched research census and signal outcomes
    panel,
    reference,
    challenger,
    ranks,
    blocked,
    locks,
    announced,
    actions,
    *,
    filled,
    regimes,
):
    days, sectors = panel[-1], panel[2]
    counters = defaultdict(Counter)
    outcomes = defaultdict(Counter)
    returns = defaultdict(list)
    last = defaultdict(dict)
    current_gap = Counter()
    last_review = {}
    changes = []
    for i in reference:
        day = days[i]
        scopes = (("all", "all"), ("year", str(day.year)), ("regime", regimes[day]))
        old, new = reference[i]["breadth"], challenger[i]["breadth"]
        before, after = ranks[day]
        if before.keys() != after.keys():
            raise ValueError("a ranking-only study must not change eligibility")
        for name, selected, ranking in (
            ("reference", old, before),
            ("consistency", new, after),
        ):
            members = set(selected)
            next_open = days[i + 1] if i + 1 < len(days) else None
            rejected = Counter(
                shortlist_reason(s, ranking, selected, sectors)
                for s in ranking.keys() - members
            )
            fresh = {s for s in members if i - last[name].get(s, -1000) > 20}
            last[name].update(dict.fromkeys(members, i))
            for scope in scopes:
                group = counters[(*scope, name)]
                group.update(rejected)
                group.update(
                    reviews=1,
                    empty_shortlist_reviews=not members,
                    no_fresh_reviews=not fresh,
                    eligible_rows=len(ranking),
                    shortlist_rows=len(members),
                    fresh_rows=len(fresh),
                    without_next_open=len(members) if next_open is None else 0,
                    with_next_open_buy=sum(
                        (next_open, s) in filled[name] for s in members
                    ),
                )
                gap_key = (*scope, name)
                if last_review.get(gap_key) != i - 5:
                    current_gap[gap_key] = 0
                last_review[gap_key] = i
                current_gap[gap_key] = 0 if fresh else current_gap[gap_key] + 1
                group["longest_no_fresh_review_run"] = max(
                    group["longest_no_fresh_review_run"],
                    current_gap[gap_key],
                )
            for s in sorted(fresh):
                status, gross = five_session_mark(
                    panel, i, s, blocked, locks, announced, actions
                )
                for scope in scopes:
                    key = (*scope, name)
                    outcomes[key][status] += 1
                    if gross is not None:
                        returns[key].append(gross)
        changed_buckets = (
            ("promoted", new.keys() - old.keys()),
            ("displaced", old.keys() - new.keys()),
            ("omitted_by_both", before.keys() - (old.keys() | new.keys())),
        )
        for label, names in changed_buckets:
            for s in sorted(names):
                consecutive = i - last[label].get(s, -1000) <= 20
                last[label][s] = i
                if consecutive:
                    continue
                status, gross = five_session_mark(
                    panel, i, s, blocked, locks, announced, actions
                )
                for scope in scopes:
                    key = (*scope, label)
                    outcomes[key][status] += 1
                    if gross is not None:
                        returns[key].append(gross)
                if label != "omitted_by_both":
                    rejected_rank, rejected_selection = (
                        (before, old) if label == "promoted" else (after, new)
                    )
                    changes.append(
                        {
                            "date": str(day),
                            "symbol": s,
                            "regime": regimes[day],
                            "cohort": label,
                            "reference_rank": before[s],
                            "consistency_rank": after[s],
                            "status": status,
                            "omission_reason": shortlist_reason(
                                s, rejected_rank, rejected_selection, sectors
                            ),
                            "gross_mark_ratio": gross,
                        }
                    )
    return {
        "census": [
            {
                "dimension": dim,
                "value": val,
                "cohort": cohort,
                **counters[dim, val, cohort],
            }
            for dim, val, cohort in sorted(counters)
        ],
        "outcomes": [
            {
                "dimension": dim,
                "value": val,
                "cohort": cohort,
                "status": dict(status),
                "net_by_round_trip_bps": cost_outcomes(returns[dim, val, cohort]),
            }
            for (dim, val, cohort), status in sorted(outcomes.items())
        ],
        "changed_setup_events": changes,
        "changed_basket_reviews": sum(
            reference[i]["breadth"].keys() != challenger[i]["breadth"].keys()
            for i in reference
        ),
    }


def pullback_entry_marks(days, review, series, veto):
    """Compare opening attempts for the same review anchor without portfolio state."""
    anchor = series.bars[series.date_to_idx[days[review]]].close
    limit = anchor * 1.03

    def opening(at):
        if at >= len(days):
            return "pending_at_cutoff", None
        day = days[at]
        status, _ = pullback_open(series, day, limit, veto(day))
        return status, at if status == "filled" else None

    immediate = opening(review + 1)
    dipped = False
    for age in range(1, PULLBACK_SESSIONS + 1):
        at = review + age
        if at >= len(days):
            break
        day = days[at]
        idx = series.date_to_idx.get(day)
        status, dipped = pullback_step(
            anchor,
            age,
            dipped,
            None if idx is None else series.bars[idx].close,
            veto(day),
        )
        if status == "confirmed":
            return immediate, opening(at + 1), at
        if status != "waiting":
            return immediate, (status, None), None
    return immediate, ("pending_at_cutoff", None), None


def conditional_mark(days, series, entry, exit_at, veto):
    """Require the entire mark window. Verified share actions are normalized."""
    if exit_at >= len(days):
        return "pending_at_cutoff", None
    window = days[entry : exit_at + 1]
    if any(veto(day) in {"locked", "announced_exit"} for day in window):
        return "known_event_or_lock", None
    if any(day not in series.date_to_idx for day in window):
        return "missing_bar", None
    start = series.bars[series.date_to_idx[window[0]]]
    end = series.bars[series.date_to_idx[window[-1]]]
    return "marked", end.close / start.open


def paired_timing_returns(group):
    output = {}
    for bps in SIGNAL_COSTS:
        fee = bps / 20000
        result = {}
        for sample, marks in group.items():
            # A non-fill earns zero, with no transaction costs.
            net = [
                [
                    0.0 if price is None else 100 * (price * (1 - fee) / (1 + fee) - 1)
                    for price in pair
                ]
                for pair in marks
            ]
            result[sample] = {
                "count": len(net),
                "immediate_mean_net_pct": sum(x for x, _ in net) / len(net),
                "pullback_mean_net_pct": sum(y for _, y in net) / len(net),
                "pullback_minus_immediate_mean_pp": sum(y - x for x, y in net)
                / len(net),
                "immediate_positive_pct": 100 * sum(x > 0 for x, _ in net) / len(net),
                "pullback_positive_pct": 100 * sum(y > 0 for _, y in net) / len(net),
            }
        output[bps] = result
    return output


def audit_pullback(  # noqa: C901 - matched timing and complete opportunity census
    raw,
    featured,
    orders,
    actions,
    locks,
    blocked,
    announced,
    regimes,
):
    days = raw[-1]
    events = []
    totals = defaultdict(Counter)
    returns = defaultdict(lambda: defaultdict(list))
    last_review = {}
    for i, order in orders.items():
        day = days[i]
        scopes = (("all", "all"), ("year", str(day.year)), ("regime", regimes[day]))
        for symbol in order["breadth"]:
            repeated = i - last_review.get(symbol, -100) <= PULLBACK_SESSIONS
            last_review[symbol] = i
            for scope in scopes:
                totals[scope]["shortlist_rows"] += 1
                totals[scope]["continuing_rows"] += repeated
            if repeated:
                continue

            def veto(d, symbol=symbol):
                return pullback_veto(d, symbol, actions, locks, blocked, announced)

            early, late, confirmed = pullback_entry_marks(days, i, raw[0][symbol], veto)
            row = {
                "review": str(day),
                "symbol": symbol,
                "regime": regimes[day],
                "confirmed": None if confirmed is None else str(days[confirmed]),
            }
            comparable = {}
            for label, (status, at) in zip(
                ("immediate", "pullback"), (early, late), strict=True
            ):
                row[label] = {
                    "entry_status": status,
                    "entry": None if at is None else str(days[at]),
                }
                comparable[label] = {}
                for horizon in ("common_exit", "five_session_hold"):
                    if at is None:
                        mark, gross = status, None
                    else:
                        exit_at = i + 10 if horizon == "common_exit" else at + 4
                        mark, gross = conditional_mark(
                            days, featured[0][symbol], at, exit_at, veto
                        )
                    row[label][horizon] = {"status": mark, "gross_mark_ratio": gross}
                    comparable[label][horizon] = (
                        gross,
                        (
                            status != "pending_at_cutoff"
                            and (at is None or gross is not None)
                        ),
                    )
            for scope in scopes:
                counts = totals[scope]
                counts["deduplicated_setups"] += 1
                counts[f"immediate_{early[0]}"] += 1
                counts[f"pullback_{late[0]}"] += 1
                counts["both_open_fills"] += early[0] == late[0] == "filled"
                for horizon in ("common_exit", "five_session_hold"):
                    left, left_ready = comparable["immediate"][horizon]
                    right, right_ready = comparable["pullback"][horizon]
                    if left_ready and right_ready:
                        returns[scope][f"all_resolved_{horizon}"].append((left, right))
                    if left is not None and right is not None:
                        returns[scope][f"both_filled_{horizon}"].append((left, right))
            events.append(row)
    return {
        "opportunities": events,
        "summary": [
            {
                "dimension": name,
                "value": value,
                "counts": dict(counts),
                "by_round_trip_bps": paired_timing_returns(returns[name, value]),
            }
            for (name, value), counts in sorted(totals.items())
        ],
    }


def market_residual_returns(stock, market, window=252):
    """Fit prior-session simple returns and emit residuals at each observed close."""
    if len(stock) != len(market) or window < 2:
        raise ValueError("market and stock returns must align on a common grid")
    history = deque()
    market_sum = stock_sum = market_squares = cross_products = 0.0
    for current_stock, current_market in zip(stock, market, strict=True):
        residual = None
        if current_stock is None or current_market is None:
            history.clear()
            market_sum = stock_sum = market_squares = cross_products = 0.0
        else:
            if len(history) == window:
                variance = market_squares - market_sum * market_sum / window
                if variance > 1e-12:
                    beta = (cross_products - market_sum * stock_sum / window) / variance
                    residual = current_stock - (
                        stock_sum / window
                        + beta * (current_market - market_sum / window)
                    )
                prior_stock, prior_market = history.popleft()
                market_sum -= prior_market
                stock_sum -= prior_stock
                market_squares -= prior_market * prior_market
                cross_products -= prior_stock * prior_market
            history.append((current_stock, current_market))
            market_sum += current_market
            stock_sum += current_stock
            market_squares += current_market * current_market
            cross_products += current_stock * current_market
        yield residual


def selection_factor_at(raw, stock_returns, residual_returns, close_index):
    """Use the original 100- and 220-return intervals with a 20-session lag."""
    cutoff = close_index - 20
    if cutoff < 219:
        return None
    residual = residual_returns[cutoff - 219 : cutoff + 1]
    short_volatility = stock_returns[cutoff - 59 : cutoff + 1]
    if None in residual or None in short_volatility:
        return None
    long_growth = short_growth = 1.0
    for i, residual_return in enumerate(residual):
        if residual_return <= -1:
            return None
        long_growth *= 1 + residual_return
        if i >= 120:
            short_growth *= 1 + residual_return
    volatility = pstdev(short_volatility)
    if volatility <= 0:
        return None
    return raw / volatility, (long_growth + short_growth) / 2 - 1


def signed_traded_value_balance(adjusted, raw, calendar, review):
    """Return signed raw EQ traded value over 60 sessions ending 20 before review."""
    cutoff = review - 20
    if cutoff < 60:
        raise ValueError("signed turnover lacks a complete lagged decision window")
    days = calendar[cutoff - 60 : cutoff + 1]
    adjusted_closes = [adjusted.bars[adjusted.date_to_idx[day]].close for day in days]
    total = signed = 0.0
    for i, day in enumerate(days[1:], 1):
        bar = raw.bars[raw.date_to_idx[day]]
        traded = bar.close * bar.volume
        before, after = adjusted_closes[i - 1 : i + 1]
        signed += traded * ((after > before) - (after < before))
        total += traded
    return signed / total if total > 0 else None


def cutoff_stock_volatility(series, day):
    """Population volatility of the 60 returns ending 20 sessions before review."""
    i = series.date_to_idx[day]
    if i < 80:
        return None
    pct = [
        series.bars[j].close / series.bars[j - 1].close - 1
        for j in range(i - 79, i - 19)
    ]
    value = pstdev(pct)
    return value if value > 0 else None


def volatility_screen_statistics(rows, bps):  # noqa: C901 - predeclared paired outcome and missingness checks
    fee = bps / 20_000

    def payoff(gross):
        return 100 * (gross * (1 - fee) / (1 + fee) - 1)

    changed, wins, complete = [], [0, 0, 0], []
    paired_hits = [0, 0, 0]
    review_points, clamped_reviews = [], []
    missing = 0
    for row in rows:
        observations = row["outcomes"]
        before, after = row["raw"], row["volatility"]
        before_set, after_set = set(before), set(after)
        pairs = list(
            zip(
                [name for name in after if name not in before_set],
                [name for name in before if name not in after_set],
                strict=False,
            )
        )
        lifts = []
        for new, old in pairs:
            new_mark, old_mark = observations[new][1], observations[old][1]
            if new_mark is None or old_mark is None:
                missing += 1
                continue
            new_net, old_net = payoff(new_mark), payoff(old_mark)
            lifts.append(new_net - old_net)
            wins[0] += 1
            wins[1] += new_net > 0
            wins[2] += old_net > 0
        changed.extend(lifts)
        if lifts:
            clamped_reviews.append(mean(max(-20.0, min(20.0, x)) for x in lifts))
            review_points.append(
                {
                    "review": row["review"],
                    "year": int(row["review"][:4]),
                    "matched_inr": 1,
                    "horizons": {
                        "20": {
                            "net_pp": mean(lifts),
                            "gross_pp": mean(lifts),
                            "incoming_missing": {},
                            "incumbent_missing": {},
                        }
                    },
                }
            )
        for new, old in pairs + [(name, name) for name in before if name in after_set]:
            new_mark, old_mark = observations[new][1], observations[old][1]
            if new_mark is not None and old_mark is not None:
                paired_hits[0] += 1
                paired_hits[1] += payoff(new_mark) > 0
                paired_hits[2] += payoff(old_mark) > 0
        if len(before) == len(after) == 10 and all(
            observations[name][1] is not None for name in before_set | after_set
        ):
            new, old = (
                [payoff(observations[name][1]) for name in side]
                for side in (after, before)
            )
            complete.append(
                (
                    mean(new) - mean(old),
                    sum(x > 0 for x in new),
                    sum(x > 0 for x in old),
                )
            )
    observed = summarize_switches(review_points, 20)
    return {
        "reviews": len(rows),
        "changed_reviews_observed": len(review_points),
        "changed_pairs_observed": len(changed),
        "changed_pairs_missing": missing,
        "changed_mean_lift_pp": observed["mean_net_pp"],
        "changed_interval_95_pp": observed["quarter_block_interval_95_pp"],
        "changed_clamped_mean_lift_pp": mean(clamped_reviews)
        if clamped_reviews
        else None,
        "missing_pair_break_even_mean_lift_pp": -sum(changed) / missing
        if missing
        else None,
        "changed_pair_hit_rate_pct": [100 * value / wins[0] for value in wins[1:]]
        if wins[0]
        else None,
        "all_pair_hit_rate_pct": [
            100 * value / paired_hits[0] for value in paired_hits[1:]
        ]
        if paired_hits[0]
        else None,
        "observed_pairs_including_shared": paired_hits[0],
        "complete_baskets": len(complete),
        "complete_basket_mean_lift_pp": mean(row[0] for row in complete)
        if complete
        else None,
        "complete_basket_hit_rate_pct": [
            mean(row[i] for row in complete) * 10 for i in (1, 2)
        ]
        if complete
        else None,
    }


def switch_baskets(reviews, days, ranks, fills, reasons, eligible_at_open):  # noqa: C901 - exact ledger and unmatched counts
    """Match actual fill sequences to the close that authorized each sleeve review."""
    open_by_review = dict(zip(days[:-1], days[1:], strict=True))
    ledger = defaultdict(list)
    for fill, reason in zip(fills, reasons, strict=True):
        day, phase, name, side, quantity, price, fee, sleeve = fill
        if phase != "OPEN" or reason[:5] != (day, name, side, quantity, price):
            raise ValueError(
                "switch diagnostic fill reason differs from the raw ledger"
            )
        ledger[day, sleeve].append((name, quantity * price, fee, reason[-1]))
    census = Counter()
    baskets = []
    for review in sorted(reviews, key=lambda row: row["review"]):
        day, sleeve = review["review"], review["sleeve"]
        opening = open_by_review.get(day)
        census["reviews"] += 1
        if opening is None:
            census["reviews_without_next_open"] += 1
            continue
        ranked = ranks[day]
        members = eligible_at_open(opening)
        incoming, outgoing = [], []
        for name, value, fee, reason in ledger.pop((opening, sleeve), []):
            census[reason] += 1
            if reason == "sleeve_entry":
                if name not in ranked or name not in members:
                    raise ValueError("fresh buy is not eligible at its observed open")
                incoming.append((name, value, fee))
            elif reason == "basket_removal":
                if name in ranked and name in members:
                    outgoing.append((name, value, fee))
                else:
                    census["removed_incumbent_ineligible"] += 1
        fresh = review["requested"].keys() - review["held"]
        entered = {name for name, *_ in incoming}
        census["fresh_buy_requests"] += len(fresh)
        census["fresh_buy_without_reservation"] += len(
            fresh - review["reserved"].keys()
        )
        census["fresh_buy_reserved_unfilled"] += len(
            (fresh & review["reserved"].keys()) - entered
        )
        bought, sold = (sum(x[1] for x in side) for side in (incoming, outgoing))
        matched = min(bought, sold)
        census["unmatched_fresh_buy_inr"] += bought - matched
        census["unmatched_eligible_exit_inr"] += sold - matched
        census["fresh_buys_without_eligible_exits"] += (
            len(incoming) if not outgoing else 0
        )
        census["eligible_exits_without_fresh_buys"] += (
            len(outgoing) if not incoming else 0
        )
        if matched:
            baskets.append((day, opening, sleeve, matched, incoming, outgoing))
    for fills_without_review in ledger.values():
        for _, _, _, reason in fills_without_review:
            if reason in {"sleeve_entry", "retained_add"}:
                raise ValueError("buy outside the scheduled next open")
            census[f"{reason}_outside_review"] += 1
    return census, baskets


def switch_mark(series, name, window, horizon, actions, unsafe, dividends):
    """Value one open share through the common horizon without stitching gaps."""
    if len(window) != horizon:
        return "censored", None
    quantity, income = 1, 0
    for i, day in enumerate(window):
        if name in unsafe.get(day, ()):
            return "action_or_forced_exit", None
        if day not in series.date_to_idx:
            return "missing_price", None
        if i:  # Opening prices already reflect ex-date terms.
            quantity *= actions.get(day, {}).get(name, 1)
            income += quantity * dividends.get((day, name), 0)
    entry = series.bars[series.date_to_idx[window[0]]].open
    close = series.bars[series.date_to_idx[window[-1]]].close
    return "observed", (quantity * close / entry, income / entry)


def switch_horizon(window, horizon, sides, series, actions, unsafe, dividends, fee):
    basket_marks = []
    statuses = []
    for side in sides:
        amount = sum(value for _, value, _ in side)
        gross, income, opening_fee = 0.0, 0.0, 0.0
        missing = Counter()
        for name, value, paid in side:
            if abs(paid / value - fee) > 1e-10:
                raise ValueError(
                    "switch opening fees do not match the frozen cost model"
                )
            status, mark = switch_mark(
                series[name], name, window, horizon, actions, unsafe, dividends
            )
            if mark is None:
                missing[status] += 1
                continue
            gross += value / amount * mark[0]
            income += value / amount * mark[1]
            opening_fee += paid / amount
        basket_marks.append((gross, income, opening_fee))
        statuses.append(dict(missing))
    row = {"incoming_missing": statuses[0], "incumbent_missing": statuses[1]}
    if any(statuses):
        return row
    (new_close, new_income, buy_fee), (old_close, old_income, sell_fee) = basket_marks
    switched = (1 - sell_fee) * (new_close * (1 - fee) + new_income) / (1 + buy_fee)
    held = old_close * (1 - fee) + old_income
    return {
        **row,
        "gross_pp": 100 * (new_close + new_income - old_close - old_income),
        "net_pp": 100 * (switched - held),
        "switch_return_pct": 100 * (switched - 1),
        "hold_return_pct": 100 * (held - 1),
    }


def summarize_switches(rows, horizon):
    scored = [(row, row["horizons"][str(horizon)]) for row in rows]
    observed = [(row, result) for row, result in scored if "net_pp" in result]
    blocks = defaultdict(lambda: [0.0, 0.0])
    for row, result in observed:
        key = (row["year"], (int(row["review"][5:7]) - 1) // 3)
        blocks[key][0] += row["matched_inr"] * result["net_pp"]
        blocks[key][1] += row["matched_inr"]
    quarterly = list(blocks.values())
    capital = sum(cap for _, cap in quarterly)
    interval = None
    if len(quarterly) >= 8:
        generator = Random(500)  # noqa: S311 - reproducible statistical resampling
        draws = []
        for _ in range(1000):
            resample = generator.choices(quarterly, k=len(quarterly))
            draws.append(
                sum(pnl for pnl, _ in resample) / sum(cap for _, cap in resample)
            )
        percentiles = quantiles(draws, n=40)
        interval = [percentiles[0], percentiles[-1]]
    missing = {}
    for side in ("incoming_missing", "incumbent_missing"):
        reasons = Counter()
        for _, result in scored:
            reasons.update(result[side])
        missing[side] = dict(reasons)
    return {
        "baskets": len(rows),
        "observed": len(observed),
        "observed_capital_inr": capital,
        "matched_capital_inr": sum(row["matched_inr"] for row in rows),
        **missing,
        "capital_weighted_net_pp": sum(pnl for pnl, _ in quarterly) / capital
        if capital
        else None,
        "capital_weighted_gross_pp": (
            sum(row["matched_inr"] * result["gross_pp"] for row, result in observed)
            / capital
            if capital
            else None
        ),
        "mean_net_pp": mean(result["net_pp"] for _, result in observed)
        if observed
        else None,
        "positive_baskets": sum(result["net_pp"] > 0 for _, result in observed),
        "observed_quarters": len(quarterly),
        "quarter_block_interval_95_pp": interval,
    }


def main():  # noqa: C901 - causal signal and outcome accounting
    data, cross, sectors, membership, days = study.load(Path(sys.argv[1]))
    positions = {day: i for i, day in enumerate(cross[0])}
    counters = {
        p: {
            "sessions": 0,
            "signal_sessions": 0,
            "no_signal_sessions": 0,
            "max_no_signal_streak": 0,
            "ranked_rows": 0,
            "sector_missing": 0,
            "empty_book_shortlist_rows": 0,
        }
        for p in ("swing-growth-v3", "swing-growth-v4")
    }
    streak = dict.fromkeys(counters, 0)
    last = {p: {} for p in counters}
    groups = defaultdict(
        lambda: {
            "sessions": 0,
            "signal_sessions": 0,
            "ranked_rows": 0,
            "unique_events": 0,
            "mature": 0,
            "wins": 0,
            "return_sum_pct": 0.0,
        }
    )
    events = []
    rank_quality = defaultdict(list)
    for i, day in enumerate(days):
        n = positions[day]
        ranks = shared.rankings(
            data,
            cross,
            n,
            study.cohort(data, membership, day),
            profiles=tuple(counters),
        )
        prior = cross[0][n - 1]
        value = cross[1].get(prior)
        regime = (
            "unknown"
            if value is None
            else "rally"
            if value > 2
            else "bear"
            if value < -2
            else "sideways"
        )
        for profile, ranked in ranks.items():
            c = counters[profile]
            c["sessions"] += 1
            c["ranked_rows"] += len(ranked)
            c["sector_missing"] += sum(not sectors.get(x) for x in ranked)
            c["empty_book_shortlist_rows"] += len(
                shared.select(ranked, sectors, set(), set(ranked))
            )
            if ranked:
                c["signal_sessions"] += 1
                streak[profile] = 0
            else:
                c["no_signal_sessions"] += 1
                streak[profile] += 1
                c["max_no_signal_streak"] = max(
                    c["max_no_signal_streak"], streak[profile]
                )
            keys = ((profile, "year", str(day.year)), (profile, "regime", regime))
            for key in keys:
                groups[key]["sessions"] += 1
                groups[key]["signal_sessions"] += bool(ranked)
                groups[key]["ranked_rows"] += len(ranked)
            for rank, symbol in enumerate(ranked, 1):
                if i - last[profile].get(symbol, -100000) < 20:
                    continue
                last[profile][symbol] = i
                for key in keys:
                    groups[key]["unique_events"] += 1
                row = {
                    "profile": profile,
                    "date": day.isoformat(),
                    "symbol": symbol,
                    "rank": rank,
                    "regime": regime,
                    "sector_known": bool(sectors.get(symbol)),
                    "outcome": "PENDING",
                    "net_pct": None,
                }
                if i + 5 < len(days):
                    window = days[i + 1 : i + 6]
                    series = data[symbol]
                    if all(d in series.date_to_idx for d in window):
                        entry = series.bars[series.date_to_idx[window[0]]].open
                        exit_price = series.bars[series.date_to_idx[window[-1]]].close
                        net = 100 * (
                            (exit_price * (1 - 0.00125)) / (entry * (1 + 0.00125)) - 1
                        )
                        row.update(outcome="MATURE", net_pct=net)
                        rank_quality[
                            (profile, "top_5" if rank <= 5 else "rank_6_plus")
                        ].append(net)
                        for key in keys:
                            groups[key]["mature"] += 1
                            groups[key]["wins"] += net > 0
                            groups[key]["return_sum_pct"] += net
                    else:
                        row["outcome"] = "MISSING_BARS"
                events.append(row)
    for c in groups.values():
        c["win_rate_pct"] = 100 * c["wins"] / c["mature"] if c["mature"] else None
        c["mean_net_pct"] = c["return_sum_pct"] / c["mature"] if c["mature"] else None
    payload = {
        "status": "retrospective_exploratory_not_live_safety_complete",
        "range": [str(days[0]), str(days[-1])],
        "profile_counts": counters,
        "groups": [
            {"profile": p, "dimension": d, "value": v, **metrics}
            for (p, d, v), metrics in sorted(groups.items())
        ],
        "assumptions": [
            "repeated symbol suppressed for 20 sessions per profile",
            "next session open to fifth session close, 25 bps round trip, no fills or portfolio limits",
            "no live safety archive; sector mapping current; empty-book shortlist is hypothetical",
            "calendar is observed union not independently complete",
            "survivor bias and unresolved corporate actions",
            "overlapping outcomes are not independent",
        ],
        "rank_quality": [
            {
                "profile": profile,
                "rank_band": band,
                "events": len(values),
                "win_rate_pct": 100 * sum(v > 0 for v in values) / len(values),
                "mean_net_pct": sum(values) / len(values),
            }
            for (profile, band), values in sorted(rank_quality.items())
        ],
        "event_count": len(events),
    }
    (study.HERE / "signal_funnel.json").write_text(json.dumps(payload, indent=2) + "\n")
    with (study.HERE / "signal_events.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(events[0]))
        writer.writeheader()
        writer.writerows(events)


if __name__ == "__main__":
    main()
