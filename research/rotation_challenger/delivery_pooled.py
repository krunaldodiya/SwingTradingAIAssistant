"""Isolated first-review experiment for an empty simulated delivery account.

Inputs are ordered eligible candidates at a completed close. No broker, strategy
promotion, inferred owner balances, or future quote input to reservation.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING
from decimal import Decimal as D
from types import MappingProxyType

import delivery_costs as costs
import delivery_open_projection as opening
import precommitted


@dataclass(frozen=True)
class Candidate:
    symbol: str
    isin: str
    issuer: str
    industry: str
    sector: str
    close: D
    tick: D
    turnover: D


@dataclass(frozen=True)
class Batch:
    day: date
    candidates: tuple[Candidate, ...]
    capital: D
    stress: int
    reserved: D
    buys: MappingProxyType
    reasons: MappingProxyType


@dataclass(frozen=True)
class Result:
    cash: D
    fees: D
    book: MappingProxyType
    invested_pct: D
    outcomes: MappingProxyType


def _valid(row):
    keys = (row.symbol, row.isin, row.issuer, row.industry, row.sector)
    return (
        all(isinstance(v, str) and v and v.strip() == v for v in keys)
        and all(
            isinstance(v, D) and v.is_finite()
            for v in (row.close, row.tick, row.turnover)
        )
        and row.close > 0
        and row.tick > 0
        and row.turnover >= 0
    )


def _validate(rows, capital, width, exposure, stress, rotate):
    if not (
        isinstance(capital, D)
        and capital.is_finite()
        and capital > 0
        and capital == capital.quantize(D(".01"))
        and type(width) is int
        and width in (10, 15, 20)
        and isinstance(exposure, D)
        and exposure.is_finite()
        and 0 <= exposure <= 1
        and type(stress) is int
        and stress in (0, 25)
        and type(rotate) is bool
    ):
        raise ValueError("invalid first batch settings")
    if (
        not all(_valid(r) for r in rows)
        or len({r.symbol for r in rows}) != len(rows)
        or len({r.isin for r in rows}) != len(rows)
    ):
        raise ValueError("missing or duplicate candidate evidence")


def _select(rows, width, reasons):
    chosen = []
    issuers = set()
    industries = Counter()
    for row in rows:
        if len(chosen) >= width:
            reasons[row.symbol] = "OUTSIDE_LIMIT"
        elif row.issuer in issuers:
            reasons[row.symbol] = "ISSUER_OVERLAP"
        elif industries[row.industry] >= 2:
            reasons[row.symbol] = "INDUSTRY_CAP"
        else:
            chosen.append(row)
            industries[row.industry] += 1
            issuers.add(row.issuer)
    return chosen


def reserve(day, rows, *, capital, width=10, exposure=D(1), stress=0, rotate=False):
    """Change only funding in the paired experiment. Rotate is a quarter-budget proxy.

    Candidates arrive in the upstream rank order (score descending, symbol
    ascending on ties). That order is preserved exactly: it is the reservation
    priority and is never re-sorted here.
    """
    if type(day) is not date:
        raise ValueError("invalid review session")
    rows = tuple(rows)
    _validate(rows, capital, width, exposure, stress, rotate)
    budget = capital / (4 if rotate else 1)
    remaining = budget
    sectors = Counter()
    buys = {}
    reasons = {}
    for row in _select(rows, width, reasons):
        ceiling = (row.close * D("1.03") / row.tick).to_integral_value(
            rounding=ROUND_CEILING
        ) * row.tick
        target = budget * exposure / width
        sector_room = capital * D(".25") - sectors[row.sector]
        requested = int(target / row.close)
        capped = min(requested, int(min(sector_room, capital * D(".10")) / ceiling))
        qty, amount = costs.reserve_delivery(
            remaining, ceiling, capped, stress=D(stress) / 20000
        )
        if qty:
            buys[row.symbol] = (qty, ceiling)
            sectors[row.sector] += qty * ceiling
            remaining -= amount
        if requested == 0:
            reason = "NO_WHOLE_SHARE_TARGET"
        elif qty < capped:
            reason = "CASH_LIMIT"
        elif capped < requested:
            reason = "SECTOR_CAP" if sector_room < capital * D(".10") else "ISSUER_CAP"
        else:
            reason = "RESERVED"
        reasons[row.symbol] = reason
    return Batch(
        day,
        rows,
        capital,
        stress,
        budget - remaining,
        MappingProxyType(buys),
        MappingProxyType(reasons),
    )


def open_batch(batch, day, prices, *, veto=frozenset()):
    """Simulate one subsequent opening from fixed reservations. No cash reallocation."""
    rows = {r.symbol: r for r in batch.candidates}
    try:
        vetoed = set(veto)
    except TypeError:
        vetoed = None
    if (
        not isinstance(batch, Batch)
        or type(day) is not date
        or vetoed is None
        or not hasattr(prices, "keys")
        or day <= batch.day
        or not vetoed <= rows.keys()
        or not prices.keys() <= rows.keys()
    ):
        raise ValueError("unknown opening or symbol")
    veto = vetoed
    if any(
        not isinstance(p, D) or not p.is_finite() or p <= 0 for p in prices.values()
    ):
        raise ValueError("invalid opening price")
    active = {
        s: order
        for s, order in batch.buys.items()
        if s not in veto and rows[s].turnover > 0
    }
    # Use exact decimal turnover and prices. The shared budget defaults to float zero.
    budget = precommitted.LiquidityBudget(lambda s, _: rows[s].turnover, D(".005"))
    for symbol in active:
        budget.used[day, symbol] = D(0)
    execution = costs.DeliveryExecution(
        [], {s: r.isin for s, r in rows.items()}, extra_bps=batch.stress
    )
    opening.execute(
        day,
        0,
        {},
        active,
        prices,
        budget,
        {},
        execution,
    )
    book = {}
    invested = fees = D(0)
    for _, _, s, _, q, _, _, _ in execution.fills:
        price = prices[s]
        if price > active[s][1] or q > active[s][0] or s in book:
            raise ValueError("fill outside reservation")
        if q * price > rows[s].turnover * D(".005"):
            raise ValueError("turnover exceeded")
        book[s] = q
        invested += q * price
        fees += costs.buy_total(price, q, execution.stress) - q * price
    if invested + fees > batch.reserved or batch.reserved > batch.capital:
        raise ValueError("overspent reservation")
    cash = batch.capital - invested - fees
    outcomes = {
        s: _outcome(s, order, prices, book, veto) for s, order in batch.buys.items()
    }
    return Result(
        cash,
        fees,
        MappingProxyType(book),
        100 * invested / (cash + invested),
        MappingProxyType(outcomes),
    )


def _outcome(s, order, prices, book, veto):
    if s in veto:
        return "VETO"
    if s not in prices:
        return "MISSING_OPEN"
    if prices[s] > order[1]:
        return "PRICE_LIMIT"
    if book.get(s, 0) < order[0]:
        return "TURNOVER_LIMIT"
    return "FILLED"
