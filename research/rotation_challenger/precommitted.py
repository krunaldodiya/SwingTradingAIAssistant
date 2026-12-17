"""Research-only rotation with quantities fixed at the preceding close."""

import csv
import json
import sys
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import date
from functools import cache
from math import isfinite
from pathlib import Path
from statistics import median

import regime_metrics
import rotation
import study

START = date(2015, 1, 1)
END = study.END


def prior_traded_value(data, sessions):
    """Median close times volume for the 20 preceding exchange sessions."""

    @cache
    def history(symbol):
        result = {}
        past = deque(maxlen=20)
        series = data[symbol]
        for day in sessions:
            result[day] = median(past) if len(past) == 20 else 0.0
            idx = series.date_to_idx.get(day)
            past.append(
                0.0 if idx is None else series.bars[idx].close * series.bars[idx].volume
            )
        return result

    def lookup(symbol, day):
        return history(symbol)[day]

    return lookup


class LiquidityBudget:
    """One gross instrument/session budget shared by all account sleeves."""

    def __init__(self, reference, participation):
        self.reference = reference
        self.participation = participation
        self.used = defaultdict(float)
        self.stats = Counter()
        self.terminal = []

    def take(self, day, symbol, side, quantity, price):
        key = day, symbol
        budget = self.participation * self.reference(symbol, day)
        available = max(0.0, budget - self.used[key])
        filled = min(quantity, int(available / price))
        self.used[key] += filled * price
        if filled < quantity:
            self.stats[f"{side.lower()}_clipped_attempts"] += 1
            self.stats[f"{side.lower()}_partial_attempts"] += filled > 0
            self.stats[f"{side.lower()}_clipped_attempt_notional_inr"] += (
                quantity - filled
            ) * price
        return filled

    def pending_at_cutoff(self, day, sleeve, pending):
        self.terminal.extend(
            {
                "session": str(day),
                "sleeve": str(sleeve),
                "symbol": symbol,
                "quantity": quantity,
            }
            for symbol, quantity in sorted(pending.items())
            if quantity > 0
        )


def plan(  # noqa: C901 - explicit sale, target, and cash reservation rules
    book,
    cash,
    weights,
    close,
    equity,
    fee,
    limit_buffer=0.03,
    *,
    reserve_by_rank=False,
    requested=None,
    whole_shares=False,
):
    """Reserve cash using a maximum buy price before the next open."""
    if any(x not in close for x in book):
        raise ValueError("missing held close")
    sells, targets, buys = {}, {}, {}
    for symbol in sorted(book.keys() | weights.keys()):
        if symbol not in close:
            continue
        target = int(weights.get(symbol, 0) * equity / close[symbol])
        delta = target - book.get(symbol, 0)
        if whole_shares:
            delta = int(delta)
        if delta < 0:
            sells[symbol] = -delta
        elif delta > 0:
            targets[symbol] = (delta, close[symbol] * (1 + limit_buffer))
    if requested is not None:
        requested.update(targets)
    priority = weights.keys() if reserve_by_rank else targets.keys()
    for symbol in priority:
        if symbol not in targets:
            continue
        delta, limit = targets[symbol]
        qty = min(delta, int(cash / (limit * (1 + fee))))
        if qty:
            buys[symbol] = (qty, limit)
            cash -= qty * limit * (1 + fee)
    return sells, buys


def allocation_open(review, day, pending, opens, cash_after, fee, veto):
    """Reconcile the first opening attempt to the two frozen cash-reservation plans."""
    missed = Counter()
    price_improvement = 0.0
    for symbol, (qty, limit) in review.pop("placed").items():
        opening = opens.get(symbol)
        if symbol not in pending[1] or opening is None or opening > limit:
            status = veto(symbol) or (
                "missing_open" if opening is None else "over_limit"
            )
            missed[status] += qty * limit * (1 + fee)
        else:
            price_improvement += qty * (limit - opening) * (1 + fee)
    review.update(
        opening=str(day),
        post_open_cash_inr=cash_after,
        missed_buy_reserve_inr=dict(missed),
        opening_price_improvement_inr=price_improvement,
        net_open_sales_inr=sum(
            qty * opens[s] * (1 - fee) for s, qty in pending[0].items() if s in opens
        ),
    )
    return review


def allocation_review_order(book, cash, weights, closes, equity, fee, reserve_by_rank):
    requested = {}
    orders = plan(
        book,
        cash,
        weights,
        closes,
        equity,
        fee,
        reserve_by_rank=reserve_by_rank,
        requested=requested,
    )
    buys = orders[1]
    _, alternative = plan(
        book, cash, weights, closes, equity, fee, reserve_by_rank=not reserve_by_rank
    )
    if reserve_by_rank and list(buys) != [s for s in weights if s in buys]:
        raise ValueError("buy cash was not reserved in decision order")
    rounded, unrounded = 0.0, 0.0
    for symbol, weight in weights.items():
        if symbol not in closes:
            continue
        close = closes[symbol]
        unit_cost = close * 1.03 * (1 + fee)
        shares = weight * equity / close
        rounded += max(0, int(shares) - book.get(symbol, 0)) * unit_cost
        unrounded += max(0, shares - book.get(symbol, 0)) * unit_cost
    requested_cost = sum(qty * limit * (1 + fee) for qty, limit in requested.values())
    missing = {s: weight * equity for s, weight in weights.items() if s not in closes}
    return orders, {
        "nav_inr": equity,
        "target_weight_sum": sum(weights.values()),
        "review_cash_inr": cash,
        "differing_order_quantities": sum(
            buys.get(s) != alternative.get(s) for s in requested
        ),
        "differing_review": buys != alternative,
        "reservation_changes": {
            s: [buys.get(s, (0, 0))[0], alternative.get(s, (0, 0))[0]]
            for s in sorted(requested)
            if buys.get(s) != alternative.get(s)
        },
        "rank_priority_order": list(weights),
        "cash_clipped_at_limit_inr": requested_cost
        - sum(qty * limit * (1 + fee) for qty, limit in buys.values()),
        "buy_demand_after_buffer_inr": requested_cost,
        "demand_removed_by_rounding_inr": unrounded - rounded,
        "demand_removed_by_buffer_inr": rounded - requested_cost,
        "missing_target_close_inr": sum(missing.values()),
        "placed": buys.copy(),
    }


def execute(book, cash, sells, buys, opens, fee):
    turnover = 0.0
    for symbol, qty in sells.items():
        if symbol not in opens:
            continue
        price = opens[symbol]
        cash += qty * price * (1 - fee)
        turnover += qty * price
        book[symbol] -= qty
        if not book[symbol]:
            del book[symbol]
    for symbol, (qty, limit) in buys.items():
        if symbol not in opens or opens[symbol] > limit:
            continue
        price = opens[symbol]
        cash -= qty * price * (1 + fee)
        turnover += qty * price
        book[symbol] = book.get(symbol, 0) + qty
    if cash < -1e-6:
        raise ValueError("negative cash")
    return cash, turnover


PULLBACK_SESSIONS = 5


def pullback_veto(day, symbol, actions, locks, blocked, announced):
    for status, events in (
        ("share_action", actions),
        ("locked", locks),
        ("entry_blocked", blocked),
        ("announced_exit", announced),
    ):
        if symbol in (events or {}).get(day, ()):
            return status
    return None


def pullback_step(anchor, age, dipped, close, veto):
    if veto:
        return veto, dipped
    if close is None:
        return "missing_close", dipped
    if dipped and close >= anchor * 0.99:
        return "confirmed", True
    dipped = dipped or close <= anchor * 0.97
    return ("expired" if age == PULLBACK_SESSIONS else "waiting"), dipped


def pullback_open(series, day, limit, veto):
    if veto:
        return veto, None
    index = series.date_to_idx.get(day)
    if index is None:
        return "missing_open", None
    price = series.bars[index].open
    return ("over_limit", None) if price > limit else ("filled", price)


@dataclass
class PullbackOrder:
    review: int
    anchor: float
    quantity: int
    limit: float
    dipped: bool = False
    decision: int | None = None

    def record(self, status, symbol, phase, days, *, execution=None, filled=0):
        return {
            "review": str(days[self.review]),
            "sleeve": phase,
            "symbol": symbol,
            "quantity": self.quantity,
            "limit": self.limit,
            "status": status,
            "decision": None if self.decision is None else str(days[self.decision]),
            "execution": None if execution is None else str(days[execution]),
            "filled_shares": filled,
        }


def downside_floor(series, days, i, breached):
    """Return a frozen prior-20-close floor and whether today's close confirms it."""
    idx = series.date_to_idx.get(days[i])
    if (
        idx is None
        or i < 20
        or idx < 20
        or series.bars[idx - 20].session != days[i - 20]
    ):
        return None, False
    close = series.bars[idx].close
    if breached is not None:
        return (breached, True) if close < breached else (None, False)
    floor = min(bar.close for bar in series.bars[idx - 20 : idx])
    return (floor, False) if close < floor else (None, False)


def fresh_breakout(series, day):
    """The current session is the only new observation in the breakout test."""
    i = series.date_to_idx[day]
    prior = series.bars[i - 20 : i]
    last = series.bars[i]
    if last.close <= max(bar.high for bar in prior):
        return "no_fresh_high"
    if last.volume < 1.20 * median(bar.volume for bar in prior):
        return "weak_breakout_volume"
    return "confirmed"


def reserve_sale_followups(  # noqa: C901 - ordered risk vetoes and one-session cash reservation
    states,
    raw,
    featured,
    i,
    fee,
    mode,
    evidence,
    actions,
    locks,
    blocked,
    announced,
):
    day = featured[-1][i]
    occupied = set().union(*(set(s["book"]) | set(s["pending"][1]) for s in states))
    sectors = featured[2]
    breadth = 0.5 if featured[1][4][day] < 50 else 1.0
    for state in states:
        review = state["review"]
        if review is None:
            continue
        evidence["reviews"].append(
            {
                "review": review["review"],
                "sleeve": state["sleeve"],
                "close": str(day),
                "sale_proceeds_inr": review["sale_proceeds"],
                "shortlist_rows": review["shortlist_rows"],
                "denied_names": len(review["denied"]),
            }
        )
        target = sum(min(w, breadth / 10) for w in review["weights"].values())
        room = max(0, target * state["equity"] - state["gross_mark"])
        free_cash = max(0, state["cash"] - (1 - target) * state["equity"])
        budget = min(review["sale_proceeds"], free_cash, room)
        industry_counts = Counter(sectors.get(s) for s in state["book"])
        slots = len(state["book"])
        for symbol, unreserved in review["denied"].items():
            event = {
                "review": review["review"],
                "sleeve": state["sleeve"],
                "symbol": symbol,
                "decision": str(day),
                "unreserved_shares": unreserved,
                "sale_proceeds_inr": review["sale_proceeds"],
                "breakout": None,
                "filled_shares": 0,
            }
            evidence["opportunities"].append(event)
            veto = pullback_veto(day, symbol, actions, locks, blocked, announced)
            if not review["sale_proceeds"]:
                event["status"] = "no_completed_sales"
            elif veto:
                event["status"] = veto
            elif state["missing"] or not rotation.still_breadth_eligible(
                featured, raw, day, symbol
            ):
                event["status"] = (
                    "eligibility_unavailable"
                    if state["missing"]
                    else "no_longer_eligible"
                )
            elif symbol in occupied:
                event["status"] = "already_held_or_queued"
            elif slots >= 10 or industry_counts[sectors[symbol]] >= 2:
                event["status"] = "slot_or_industry_cap"
            else:
                breakout = fresh_breakout(featured[0][symbol], day)
                event["breakout"] = breakout
                series = raw[symbol]
                limit = 1.03 * series.bars[series.date_to_idx[day]].close
                qty = min(
                    unreserved,
                    int(budget / (limit * (1 + fee))),
                    int(
                        min(review["weights"][symbol], breadth / 10)
                        * state["equity"]
                        / limit
                    ),
                )
                if not qty:
                    event["status"] = "cash_exposure_or_whole_share_limit"
                elif mode == "reference":
                    event["status"] = "eligible_without_retry"
                elif mode == "breakout" and breakout != "confirmed":
                    event["status"] = breakout
                elif i + 1 == len(featured[-1]):
                    event["status"] = "pending_at_cutoff"
                else:
                    event.update(
                        status="reserved",
                        limit=limit,
                        shares=qty,
                        reserved_inr=qty * limit * (1 + fee),
                    )
                    budget -= event["reserved_inr"]
                    occupied.add(symbol)
                    slots += 1
                    industry_counts[sectors[symbol]] += 1
                    state["pending"][1][symbol] = (qty, limit)
                    state["events"][symbol] = event


def issuer_retry_snapshot(states, day, lookup):
    """At the decision close, pending sales continue to occupy their issuer."""
    occupied = defaultdict(set)
    unresolved = set()
    for state in states:
        sales, buys = state["pending"]
        for flag, names in (
            ("held", state["book"]),
            ("pending_sale", sales),
            ("pending_buy", buys),
        ):
            for name in names:
                issuer = lookup(day, name)
                if issuer is None:
                    unresolved.add(name)
                else:
                    occupied[issuer].add(flag)
    return occupied, unresolved


def reserve_cash_shortfall_retries(  # noqa: C901 - fixed reservation funnel
    states,
    raw,
    featured,
    i,
    fee,
    evidence,
    actions,
    locks,
    blocked,
    announced,
):
    """At T+1 close, reserve up to the original unfunded shares at the original limit."""
    day = featured[-1][i]
    sectors = featured[2]
    issuer_lookup = evidence.get("issuer_at_close")
    if issuer_lookup is not None and any(
        state["review"] is not None for state in states
    ):
        occupied, unresolved = issuer_retry_snapshot(states, day, issuer_lookup)
    for state in states:
        review = state["review"]
        if review is None:
            continue
        proceeds = review["sale_proceeds"]
        target = sum(review["weights"].values())
        room = max(0.0, target * state["equity"] - state["gross_mark"])
        free_cash = max(0.0, state["cash"] - (1 - target) * state["equity"])
        budget = min(proceeds, room, free_cash)
        original_budget = budget
        counts = Counter(sectors.get(name) for name in state["book"])
        slots = len(state["book"])
        starting_issuers = (
            {key: sorted(flags) for key, flags in occupied.items()}
            if issuer_lookup is not None
            else None
        )
        for name, (requested, reserved, limit) in review["shortfalls"].items():
            held = name in state["book"]
            event = {
                "review": review["review"],
                "decision": str(day),
                "sleeve": state["sleeve"],
                "symbol": name,
                "requested": requested,
                "original_reservation": reserved,
                "limit": limit,
                "sale_proceeds_inr": proceeds,
                "close_cash_inr": state["cash"],
                "fundable_room_inr": original_budget,
                "unreserved_shares": requested - reserved,
                "filled_shares": 0,
                "partial": reserved > 0,
                "held_at_original_review": name in review["held"],
                "breakout": None,
                "kind": "cash_shortfall",
            }
            evidence["opportunities"].append(event)
            issuer = issuer_lookup(day, name) if issuer_lookup is not None else None
            if issuer_lookup is not None:
                event["issuer"] = issuer
            veto = pullback_veto(day, name, actions, locks, blocked, announced)
            if not proceeds:
                event["status"] = "no_completed_sales"
            elif (
                veto
                or name in state["pending"][0]
                or name in state["pending"][1]
                or name in evidence["retry_blocks"].get(day, ())
                or name
                in evidence["retry_blocks"].get(
                    date.fromisoformat(review["review"]), ()
                )
            ):
                event["status"] = veto or "identity_action_or_pending_veto"
            elif (
                state["missing"]
                or day not in raw[name].date_to_idx
                or raw[name].bars[raw[name].date_to_idx[day]].volume <= 0
            ):
                event["status"] = "eq_close_or_valuation_unavailable"
            elif not held and (slots >= 10 or counts[sectors[name]] >= 2):
                event["status"] = "slot_or_industry_cap"
            else:
                qty = min(requested - reserved, int(budget / (limit * (1 + fee))))
                if qty <= 0:
                    event["status"] = "cash_or_exposure_limit"
                elif i + 1 == len(featured[-1]):
                    event["status"] = "pending_at_cutoff"
                elif issuer_lookup is not None and (issuer is None or unresolved):
                    event["status"] = "issuer_identity_unavailable"
                elif issuer_lookup is not None and issuer in occupied:
                    event["status"] = "issuer_already_occupied"
                    event["issuer_occupancy"] = sorted(occupied[issuer])
                else:
                    reserve = qty * limit * (1 + fee)
                    budget -= reserve
                    event.update(status="reserved", shares=qty, reserved_inr=reserve)
                    if not held:
                        slots += 1
                        counts[sectors[name]] += 1
                    state["pending"][1][name] = (qty, limit)
                    state["events"][name] = event
                    if issuer_lookup is not None:
                        occupied[issuer].add("supplemental_pending_buy")
        evidence["reviews"].append(
            {
                "review": review["review"],
                "sleeve": state["sleeve"],
                "close": str(day),
                "sale_proceeds_inr": proceeds,
                "planned_sells": review["sells"],
                "denied_names": len(review["shortfalls"]),
                "shortlist_rows": review["shortlist_rows"],
                **(
                    {
                        "issuer_snapshot": starting_issuers,
                        "unresolved_issuers": sorted(unresolved),
                    }
                    if issuer_lookup is not None
                    else {}
                ),
            }
        )


def select_by_year(path):
    """Prior calendar year, 25 bps, choose highest CAGR among DD <= 25%."""
    groups = defaultdict(list)
    with path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            if row["model"] in ("fast", "breadth") and row["bps"] == "25":
                groups[(int(row["session"][:4]), row["model"])].append(row)
    selected = {}
    for year in range(2021, 2027):
        options = []
        for model in ("fast", "breadth"):
            rows = groups[(year - 1, model)]
            if len(rows) < 200:
                continue
            curve = [float(rows[0]["opening_equity"])] + [
                float(r["closing_equity"]) for r in rows
            ]
            metrics = rotation.summary(curve, 365)
            if metrics["dd"] >= -25:
                options.append((metrics["cagr"], model))
        selected[year] = max(options)[1] if options else "cash"
    return selected


def select_from_curves(days, curves):
    selected = {}
    for year in range(2021, 2027):
        indices = [i for i, day in enumerate(days) if day.year == year - 1]
        options = []
        if len(indices) >= 200:
            for model, curve in curves.items():
                segment = curve[indices[0] : indices[-1] + 2]
                result = rotation.summary(segment, 365)
                if result["dd"] >= -25:
                    options.append((result["cagr"], model))
        selected[year] = max(options)[1] if options else "cash"
    return selected


def below_sma50(series, day):
    index = series.date_to_idx.get(day)
    if index is None:
        return True
    average = series.sma50[index]
    return average is None or series.bars[index].close < average


def finish_simulation(steps):
    try:
        next(steps)
    except StopIteration as end:
        return end.value
    raise ValueError("unconsumed synchronized sleeve session")


def simulate(*args, **kwargs):
    return finish_simulation(simulation_steps(*args, **kwargs))


def transfer_position(holdings, predecessor, successor):
    """Move units without booking a trade or creating a new position."""
    if predecessor not in holdings:
        return
    if successor in holdings and holdings[successor]:
        raise ValueError("successor overlaps an existing holding")
    holdings[successor] = holdings.pop(predecessor)


def delayed_review_open(  # noqa: C901 - distinguish the opening rejection reasons
    orders, day, pending, opens, book, restricted, blocked, veto
):
    """Screen the unchanged review orders at both opens and release them once."""
    waiting = []
    for row in orders:
        symbol, side = row["symbol"], row["side"]
        quantity, limit = row["quantity"], row["limit"]
        first = row["original_open"] is None
        price = opens.get(symbol)
        if symbol in veto:
            reason = "action_custody_or_announced_exit"
        elif symbol in pending[0]:
            reason = "forced_exit_takes_priority"
        elif side == "BUY" and symbol in blocked:
            reason = "entry_blocked"
        elif (
            side == "SELL"
            and quantity > book.get(symbol, 0) - restricted.get(symbol, (None, 0))[1]
        ):
            reason = "quantity_unavailable"
        elif price is None or not isfinite(price) or price <= 0:
            reason = "eq_open_missing"
        elif limit is not None and price > limit:
            reason = "above_buy_limit"
        else:
            reason = None
        if reason is not None:
            row.update(
                status=reason,
                stopped_at="original" if first else "delayed",
                stopped_session=str(day),
            )
        elif first:
            row["original_open"] = price
            waiting.append(row)
        else:
            row.update(status="filled", fill_open=price, fill_session=str(day))
            if side == "BUY":
                pending[1][symbol] = quantity, limit
            else:
                pending[0][symbol] = quantity
    return waiting


def simulation_steps(  # noqa: C901 - chronological portfolio simulation
    panel,
    orders,
    policy,
    phase,
    bps,
    selected,
    fills=None,
    rebalance_interval=20,
    diagnostics=None,
    exit_below_sma50=False,
    capital=250_000.0,
    share_actions=None,
    peak_exit_features=None,
    locked_symbols=None,
    entry_blocked=None,
    gap_marks=None,
    announced_exits=None,
    liquidity=None,
    terminal_state=None,
    fill_reasons=None,
    rebalance_weights=None,
    pullback_events=None,
    downside_features=None,
    downside_events=None,
    reserve_by_rank=False,
    allocation_events=None,
    whole_shares=False,
    retry_followup=False,
    retry_blocks=None,
    position_transfers=None,
    bonus_trade_restrictions=None,
    selection_events=None,
    review_schedule=None,
    observe_close=False,
    review_delay_audit=None,
    delivery_capacity_v2=False,
    delivery_capacity_v3=False,
):
    if delivery_capacity_v3 and (not delivery_capacity_v2 or not observe_close):
        raise ValueError("delivery capacity v3 requires synchronized capped closes")
    if delivery_capacity_v2 and (
        not isinstance(liquidity, LiquidityBudget)
        or liquidity.participation != 0.005
        or bps
        or policy != "breadth"
        or review_schedule is None
        or not reserve_by_rank
        or not whole_shares
        or retry_followup
        or (observe_close and not delivery_capacity_v3)
        or allocation_events is not None
    ):
        raise ValueError("delivery capacity v2 requires a daily whole-share sleeve")
    if review_delay_audit is not None and (
        not whole_shares
        or not reserve_by_rank
        or rebalance_interval < 3
        or pullback_events is not None
        or retry_followup
        or observe_close
        or downside_features is not None
        or peak_exit_features is not None
        or exit_below_sma50
        or liquidity is not None
        or allocation_events is not None
    ):
        raise ValueError(
            "one-session review delay is scoped to the native buffered research account"
        )
    if retry_followup == "cash_shortfall" and retry_blocks is None:
        raise ValueError(
            "cash-shortfall retries require explicit identity and action blocks"
        )
    if position_transfers and (
        pullback_events is not None
        or (retry_followup and retry_followup != "cash_shortfall")
        or downside_features is not None
        or peak_exit_features is not None
        or exit_below_sma50
        or (liquidity is not None and not delivery_capacity_v2)
    ):
        raise ValueError(
            "position transfers are scoped to the buffered research replay"
        )
    data, cross, _, _, days = panel
    cash = capital
    book = {}
    fee = bps / 20000
    curve = [cash]
    turnover = []
    basis = {}
    realized = []
    episodes = []
    episode_pnl = {}
    pending = ({}, {})
    peaks = {}
    gap_exits = set()
    deferred = {}
    restricted = {}
    review_targets = frozenset()
    waiting, released = {}, {}
    breaches, downside_exits = {}, {}
    allocation_review = None
    retry_review, retry_orders = None, {}
    delayed = []
    for i, day in enumerate(days):
        restricted = {
            symbol: value for symbol, value in restricted.items() if day < value[0]
        }
        # An ex-date changes the held unit count. Research treats orders
        # affected by the event as canceled, with no synthetic execution.
        if share_actions:
            for symbol, multiplier in share_actions.get(day, {}).items():
                if symbol in book:
                    restriction = (
                        (bonus_trade_restrictions or {}).get(day, {}).get(symbol)
                    )
                    if restriction is not None:
                        listed, tradable_per_old = restriction
                        if (
                            listed <= day
                            or not 0 < tradable_per_old < multiplier
                            or symbol in restricted
                        ):
                            raise ValueError(
                                "invalid pending bonus quantity or listing date"
                            )
                        restricted[symbol] = (
                            listed,
                            book[symbol] * (multiplier - tradable_per_old),
                        )
                    book[symbol] *= multiplier
                    if symbol in deferred:
                        deferred[symbol] *= multiplier
                        if whole_shares:
                            deferred[symbol] = int(deferred[symbol])
                pending[0].pop(symbol, None)
                pending[1].pop(symbol, None)
        eligible_exits = book.keys() - (share_actions or {}).get(day, {}).keys()
        for symbol in (announced_exits or {}).get(day, frozenset()) & eligible_exits:
            pending[0][symbol] = book[symbol]
            pending[1].pop(symbol, None)
        for symbol, quantity in deferred.items():
            if symbol in eligible_exits:
                pending[0][symbol] = max(pending[0].get(symbol, 0), quantity)
                pending[1].pop(symbol, None)
        for symbol in (locked_symbols or {}).get(day, ()):
            pending[0].pop(symbol, None)
            pending[1].pop(symbol, None)
        for symbol in (entry_blocked or {}).get(day, ()):
            pending[1].pop(symbol, None)
        for symbol in released:
            if symbol in (announced_exits or {}).get(day, ()):
                pending[1].pop(symbol, None)
        for symbol in retry_orders:
            if symbol in (announced_exits or {}).get(day, ()):
                pending[1].pop(symbol, None)
        if whole_shares:
            pending = (
                {
                    symbol: int(quantity)
                    for symbol, quantity in pending[0].items()
                    if quantity >= 1
                },
                pending[1],
            )
        # Economic entitlement is part of NAV but cannot fill a sell until listing.
        for symbol, (_, quantity) in restricted.items():
            if symbol in pending[0]:
                available = book[symbol] - quantity
                if available <= 0:
                    pending[0].pop(symbol)
                else:
                    pending[0][symbol] = min(pending[0][symbol], available)
        if delayed:
            names = {row["symbol"] for row in delayed}
            delay_opens = {
                x: data[x].bars[data[x].date_to_idx[day]].open
                for x in names
                if day in data[x].date_to_idx
            }
            transfers = (position_transfers or {}).get(day, {})
            veto = (
                set((share_actions or {}).get(day, {}))
                | set((locked_symbols or {}).get(day, ()))
                | set((announced_exits or {}).get(day, ()))
                | set(transfers)
                | set(transfers.values())
            )
            delayed = delayed_review_open(
                delayed,
                day,
                pending,
                delay_opens,
                book,
                restricted,
                (entry_blocked or {}).get(day, ()),
                veto,
            )
            if (
                sum(qty * limit * (1 + fee) for qty, limit in pending[1].values())
                > cash + 1e-6
            ):
                raise ValueError(
                    "delayed review used cash unavailable before opening sales"
                )
        symbols = set(book) | set(pending[0]) | set(pending[1])
        opens = {
            x: data[x].bars[data[x].date_to_idx[day]].open
            for x in symbols
            if day in data[x].date_to_idx
        }
        if diagnostics is not None and pending[1]:
            diagnostics.append(
                (
                    day,
                    str(phase),
                    "EXECUTION",
                    len(pending[1]),
                    sum(x not in opens for x in pending[1]),
                    sum(
                        x in opens and opens[x] > limit
                        for x, (_, limit) in pending[1].items()
                    ),
                    0.0,
                )
            )
        if liquidity is not None:
            executed_sells, executed_buys = {}, {}
            for symbol, quantity in pending[0].items():
                filled = (
                    liquidity.take(day, symbol, "SELL", quantity, opens[symbol])
                    if symbol in opens
                    else 0
                )
                if filled:
                    executed_sells[symbol] = filled
                if filled < quantity:
                    deferred[symbol] = quantity - filled
                else:
                    deferred.pop(symbol, None)
            for symbol, (quantity, limit) in pending[1].items():
                if symbol in opens and opens[symbol] <= limit:
                    filled = liquidity.take(day, symbol, "BUY", quantity, opens[symbol])
                    if filled:
                        executed_buys[symbol] = (filled, limit)
            pending = executed_sells, executed_buys
        for symbol, order in released.items():
            veto = pullback_veto(
                day,
                symbol,
                share_actions,
                locked_symbols,
                entry_blocked,
                announced_exits,
            )
            status, _ = pullback_open(data[symbol], day, order.limit, veto)
            qty = (
                pending[1].get(symbol, (0, order.limit))[0] if status == "filled" else 0
            )
            if status == "filled" and not qty:
                status = "execution_unavailable"
            pullback_events.append(
                order.record(status, symbol, phase, days, execution=i, filled=qty)
            )
        released.clear()
        for symbol, event in retry_orders.items():
            veto = pullback_veto(
                day,
                symbol,
                share_actions,
                locked_symbols,
                entry_blocked,
                announced_exits,
            )
            shortfall = event.get("kind") == "cash_shortfall"
            if shortfall and (
                symbol in (retry_blocks or {}).get(day, ()) or symbol in pending[0]
            ):
                veto = veto or "identity_action_or_pending_veto"
                pending[1].pop(symbol, None)
            status, price = pullback_open(data[symbol], day, event["limit"], veto)
            if shortfall and veto:
                pending[1].pop(symbol, None)
            shares = pending[1].get(symbol, (0, 0))[0] if status == "filled" else 0
            if status == "filled" and (
                not shares or (symbol in book and not shortfall)
            ):
                raise ValueError(
                    "released follow-up order conflicts with actual sleeve state"
                )
            event.update(
                status=status, execution=str(day), filled_shares=shares, raw_open=price
            )
        retry_orders.clear()
        for symbol, qty in pending[0].items():
            if symbol in opens:
                if symbol in downside_exits and downside_events is not None:
                    decision, floor = downside_exits[symbol]
                    downside_events.append(
                        {
                            "decision": str(decision),
                            "floor": floor,
                            "exit": str(day),
                            "sleeve": phase,
                            "symbol": symbol,
                            "shares": qty,
                            "raw_open": opens[symbol],
                        }
                    )
                if fill_reasons is not None:
                    reason = (
                        "announced_exit"
                        if symbol in (announced_exits or {}).get(day, ())
                        else "mark_gap_exit"
                        if symbol in gap_exits
                        else "confirmed_floor_exit"
                        if symbol in downside_exits
                        else "basket_removal"
                        if symbol not in review_targets
                        else "retained_trim"
                    )
                    fill_reasons.append(
                        (day, symbol, "SELL", qty, opens[symbol], reason)
                    )
                if fills is not None:
                    fills.append(
                        (
                            day,
                            "OPEN",
                            symbol,
                            "SELL",
                            qty,
                            opens[symbol],
                            qty * opens[symbol] * fee,
                            str(phase),
                        )
                    )
                allocated = basis[symbol] * qty / book[symbol]
                gain = qty * opens[symbol] * (1 - fee) - allocated
                realized.append(gain)
                episode_pnl[symbol] = episode_pnl.get(symbol, 0.0) + gain
                basis[symbol] -= allocated
                if qty == book[symbol]:
                    del basis[symbol]
                    episodes.append(episode_pnl.pop(symbol))
        for symbol, (qty, limit) in pending[1].items():
            if symbol in opens and opens[symbol] <= limit:
                if fill_reasons is not None:
                    reason = "retained_add" if symbol in book else "sleeve_entry"
                    fill_reasons.append(
                        (day, symbol, "BUY", qty, opens[symbol], reason)
                    )
                if fills is not None:
                    fills.append(
                        (
                            day,
                            "OPEN",
                            symbol,
                            "BUY",
                            qty,
                            opens[symbol],
                            qty * opens[symbol] * fee,
                            str(phase),
                        )
                    )
                basis[symbol] = basis.get(symbol, 0) + qty * opens[symbol] * (1 + fee)
        cash, traded = execute(book, cash, *pending, opens, fee)
        completed_review = retry_review
        if completed_review is not None:
            completed_review["sale_proceeds"] = sum(
                min(qty, completed_review["sells"].get(s, 0)) * opens[s] * (1 - fee)
                for s, qty in pending[0].items()
                if s in opens
            )
        retry_review = None
        if allocation_review is not None:
            allocation_events.append(
                allocation_open(
                    allocation_review,
                    day,
                    pending,
                    opens,
                    cash,
                    fee,
                    lambda symbol, day=day: pullback_veto(
                        day, symbol, share_actions, locked_symbols, entry_blocked, None
                    ),
                )
            )
            allocation_review = None
        # The successor print is used at its close only. Any pending open
        # instructions on either code were canceled by the transition lock.
        for predecessor, successor in (position_transfers or {}).get(day, {}).items():
            for ledger in (book, basis, episode_pnl, deferred, restricted):
                transfer_position(ledger, predecessor, successor)
            if predecessor in gap_exits:
                gap_exits.remove(predecessor)
                gap_exits.add(successor)
        marks = {
            x: data[x].bars[data[x].date_to_idx[day]].close
            for x in book
            if day in data[x].date_to_idx
        }
        missing = book.keys() - marks.keys()
        if missing and gap_marks is None:
            raise ValueError(f"missing held mark on {day}")
        for symbol in missing:
            marks[symbol] = gap_marks[day][symbol]
        gap_exits.intersection_update(book)
        gap_exits.update(missing)
        equity = cash + sum(book[x] * marks[x] * (1 - fee) for x in book)
        curve.append(equity)
        turnover.append(traded)
        pending = ({}, {})
        exit_names = set()
        if downside_features is not None:
            breaches = {x: floor for x, floor in breaches.items() if x in book}
            downside_exits = {
                x: order for x, order in downside_exits.items() if x in book
            }
            for symbol in book.keys() - downside_exits.keys():
                if symbol in (locked_symbols or {}).get(day, ()):
                    breaches.pop(symbol, None)
                    continue
                floor, confirmed = downside_floor(
                    downside_features[symbol], days, i, breaches.get(symbol)
                )
                if confirmed:
                    downside_exits[symbol] = (day, floor)
                elif floor is None:
                    breaches.pop(symbol, None)
                else:
                    breaches[symbol] = floor
        if peak_exit_features is not None:
            peaks = {x: peak for x, peak in peaks.items() if x in book}
            for x in book:
                history = peak_exit_features[x]
                feature_close = history.bars[history.date_to_idx[day]].close
                peaks[x] = max(peaks.get(x, feature_close), feature_close)
                if feature_close <= 0.85 * peaks[x]:
                    exit_names.add(x)
        if exit_below_sma50:
            exit_names = {x for x in book if below_sma50(data[x], day)}
        exit_names.update(downside_exits)
        review_phase = (
            i % rebalance_interval
            if review_schedule is None
            else review_schedule.get(day)
        )
        if review_phase == phase:
            model = (
                selected.get(day.year, "cash")
                if policy == "annual_selector"
                else policy
            )
            if model == "cash":
                weights = {}
            else:
                key = "breadth" if model in ("breadth", "defensive") else "fast"
                weights = orders[i][key].copy()
                if model == "defensive":
                    weights = {x: w * 0.5 for x, w in weights.items()}
            if rebalance_weights is not None:
                weights = rebalance_weights(day, book, weights)
            if exit_below_sma50:
                weights = {
                    x: weight
                    for x, weight in weights.items()
                    if not below_sma50(data[x], day)
                }
            if exit_names:
                weights = {
                    x: weight for x, weight in weights.items() if x not in exit_names
                }
            names = set(book) | set(weights)
            closes = {
                x: data[x].bars[data[x].date_to_idx[day]].close
                for x in names
                if day in data[x].date_to_idx
            }
            quoted_book = {x: q for x, q in book.items() if x in closes}
            if retry_followup:
                requested = {}
                pending = plan(
                    quoted_book,
                    cash,
                    weights,
                    closes,
                    equity,
                    fee,
                    reserve_by_rank=True,
                    whole_shares=True,
                    requested=requested,
                )
                retry_review = {
                    "review": str(day),
                    "sells": pending[0].copy(),
                    "weights": weights,
                    "denied": {
                        s: requested[s][0]
                        for s in weights
                        if s in requested and s not in pending[1] and s not in book
                    },
                    "shortlist_rows": len(weights),
                }
                if retry_followup == "cash_shortfall":
                    retry_review["held"] = frozenset(book)
                    retry_review["shortfalls"] = {
                        name: (qty, pending[1].get(name, (0, limit))[0], limit)
                        for name in weights
                        if name in requested
                        for qty, limit in (requested[name],)
                        if qty > pending[1].get(name, (0, limit))[0]
                    }
            elif selection_events is not None:
                requested = {}
                pending = plan(
                    quoted_book,
                    cash,
                    weights,
                    closes,
                    equity,
                    fee,
                    reserve_by_rank=reserve_by_rank,
                    whole_shares=whole_shares,
                    requested=requested,
                )
                selection_events.append(
                    {
                        "review": day,
                        "sleeve": str(phase),
                        "held": frozenset(book),
                        "shortlist": tuple(weights),
                        "requested": {
                            name: qty for name, (qty, _) in requested.items()
                        },
                        "reserved": {
                            name: qty for name, (qty, _) in pending[1].items()
                        },
                    }
                )
            elif allocation_events is None and (reserve_by_rank or whole_shares):
                pending = plan(
                    quoted_book,
                    cash,
                    weights,
                    closes,
                    equity,
                    fee,
                    reserve_by_rank=reserve_by_rank,
                    whole_shares=whole_shares,
                )
            elif allocation_events is None:
                pending = plan(quoted_book, cash, weights, closes, equity, fee)
            else:
                pending, allocation_review = allocation_review_order(
                    quoted_book,
                    cash,
                    weights,
                    closes,
                    equity,
                    fee,
                    reserve_by_rank,
                )
                allocation_review.update(review=str(day), sleeve=phase)
            if pullback_events is not None:
                for symbol in sorted(pending[1].keys() - book.keys()):
                    qty, limit = pending[1].pop(symbol)
                    waiting[symbol] = PullbackOrder(i, closes[symbol], qty, limit)
            review_targets = frozenset(weights)
            if diagnostics is not None:
                desired = sum(
                    int(weight * equity / closes[x]) > book.get(x, 0)
                    for x, weight in weights.items()
                    if x in closes
                )
                diagnostics.append(
                    (
                        day,
                        str(phase),
                        "REVIEW",
                        len(weights),
                        desired,
                        len(pending[1]),
                        sum(weights.values()),
                    )
                )
        elif exit_names:
            pending = ({x: book[x] for x in sorted(exit_names)}, {})
        if review_delay_audit is not None and review_phase == phase:
            if delayed:
                raise ValueError("overlapping delayed reviews in one sleeve")
            delayed = [
                {
                    "review": str(day),
                    "sleeve": str(phase),
                    "symbol": symbol,
                    "side": side,
                    "quantity": quantity,
                    "limit": limit,
                    "original_open": None,
                    "status": "outside_replay_window",
                }
                for side, reservations in (
                    ("SELL", ((x, q, None) for x, q in pending[0].items())),
                    ("BUY", ((x, q, limit) for x, (q, limit) in pending[1].items())),
                )
                for symbol, quantity, limit in reservations
            ]
            review_delay_audit.extend(delayed)
            pending = ({}, {})
        for symbol in sorted(gap_exits):
            pending[0][symbol] = book[symbol]
            pending[1].pop(symbol, None)
        for symbol in sorted(downside_exits):
            pending[0][symbol] = book[symbol]
            pending[1].pop(symbol, None)
        for symbol, order in tuple(waiting.items()):
            if i == order.review:
                continue
            series = data[symbol]
            idx = series.date_to_idx.get(day)
            veto = pullback_veto(
                day,
                symbol,
                share_actions,
                locked_symbols,
                entry_blocked,
                announced_exits,
            )
            status, order.dipped = pullback_step(
                order.anchor,
                i - order.review,
                order.dipped,
                None if idx is None else series.bars[idx].close,
                veto,
            )
            if status == "waiting":
                continue
            del waiting[symbol]
            if status == "confirmed":
                order.decision = i
                pending[1][symbol] = (order.quantity, order.limit)
                released[symbol] = order
            else:
                pullback_events.append(order.record(status, symbol, phase, days))
        if retry_followup or observe_close:
            yield {
                "sleeve": phase,
                "book": book,
                "pending": pending,
                "events": retry_orders,
                "review": completed_review,
                "cash": cash,
                "equity": equity,
                "gross_mark": sum(book[s] * price for s, price in marks.items()),
                "missing": bool(missing),
            }
    if pullback_events is not None:
        for symbol, order in (*waiting.items(), *released.items()):
            pullback_events.append(
                order.record("pending_at_cutoff", symbol, phase, days)
            )
    if allocation_review is not None:
        allocation_events.append({**allocation_review, "opening": None})
    if liquidity is not None:
        liquidity.pending_at_cutoff(days[-1], phase, deferred)
    if terminal_state is not None:
        terminal_state[str(phase)] = {
            "cash_inr": cash,
            "close_nav_inr": curve[-1],
            "holdings": dict(sorted(book.items())),
            "unpriced": sorted(missing),
            "sell_plan": dict(sorted(pending[0].items())),
            "buy_plan": dict(sorted(pending[1].items())),
            "rebalance_at_close": review_phase == phase,
        }
    return curve, turnover, realized, episodes


def main():
    panel = study.load(Path(sys.argv[1]))
    days = panel[-1]
    panels = {
        year: (*panel[:-1], [d for d in days if d.year >= year])
        for year in (2015, 2021)
    }
    cached = {
        year: {i: rotation.targets(p, i) for i in range(0, len(p[-1]), 5)}
        for year, p in panels.items()
    }
    selections = {}
    rows = []
    for bps in (25, 50, 100):
        curves = {}
        selected = {}
        for policy in ("fast", "breadth", "defensive"):
            if policy == "annual_selector":
                selected = select_from_curves(days, curves)
                selections[str(bps)] = selected
            start = 2021 if policy == "annual_selector" else 2015
            subpanel, suborders = panels[start], cached[start]
            parts = [
                simulate(subpanel, suborders, policy, phase, bps, selected)
                for phase in rotation.PHASES
            ]
            curve = [sum(x) for x in zip(*(p[0] for p in parts), strict=True)]
            if policy in ("fast", "breadth"):
                curves[policy] = curve
            first = date(start, 1, 1)
            realized = [value for part in parts for value in part[2]]
            episodes = [value for part in parts for value in part[3]]
            round_gains = sum(value for value in episodes if value > 0)
            round_losses = -sum(value for value in episodes if value < 0)
            gains = sum(value for value in realized if value > 0)
            losses = -sum(value for value in realized if value < 0)
            rows.append(
                {
                    "model": policy,
                    "bps": bps,
                    "start": str(first),
                    "regimes": regime_metrics.summarize(
                        subpanel[-1], curve, subpanel[1]
                    ),
                    "closed_episodes": len(episodes),
                    "closed_win_rate_pct": 100
                    * sum(v > 0 for v in episodes)
                    / len(episodes)
                    if episodes
                    else None,
                    "closed_profit_factor": round_gains / round_losses
                    if round_losses
                    else None,
                    "realized_sale_events": len(realized),
                    "sale_win_rate_pct": 100
                    * sum(value > 0 for value in realized)
                    / len(realized)
                    if realized
                    else None,
                    "realized_profit_factor": gains / losses if losses else None,
                    **rotation.summary(curve, (END - first).days + 1),
                }
            )
    result = {
        "status": "exploratory_retrospective_no_independent_holdout",
        "selection_by_bps": selections,
        "results": rows,
        "limitations": [
            "adjusted prices used for execution",
            "survivorship and membership coverage gaps",
            "no partial fills or market impact",
            "selection uses precommitted shadow accounts and a retrospective fixed rule",
            "all years have been inspected",
            "sale-event wins include partial exits, are not independent trades and are not directly comparable to closed V3 trades",
        ],
    }
    (study.HERE / "precommitted_standard_2015.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
