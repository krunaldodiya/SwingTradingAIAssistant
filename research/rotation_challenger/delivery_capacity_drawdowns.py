"""Aggregate FIFO drawdown attribution for the frozen capped delivery accounts."""

import argparse
import json
from collections import Counter, defaultdict, deque
from functools import partial
from math import fsum, isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_bear_hold_capacity as bear
import delivery_costs
import delivery_reference_capacity as capacity
import portfolio_research as research
from delivery_accounting import price_book
from delivery_reference_diagnostic import checksum
from return_quality import drawdown_episodes

HERE = Path(__file__).resolve().parent
RECEIPT = HERE / "delivery_bear_hold_capacity_v2.json"
RECEIPT_SHA256 = "1bbdefc60957327b32844e390eb68008dcae6b1ec1bf31e169a7c39226f8d3c8"
OUTPUT = HERE / "delivery_capacity_drawdowns_v1.json"
COHORTS = (
    "carried_at_peak",
    "new_company",
    "existing_company_add",
    "identity_unresolved",
)
EPSILON = 1e-7


def top_episodes(curve):
    """Each selected drawdown belongs to a distinct high-water-mark excursion."""
    episodes = drawdown_episodes(curve)
    return sorted(episodes, key=lambda row: (curve[row[1]] / curve[row[0]], row[0]))[:3]


def issuer_status(day, positions, issuer):
    sleeves = defaultdict(set)
    missing = False
    for sleeve, symbol in positions:
        company = issuer(day, symbol)
        if company is None:
            missing = True
        else:
            sleeves[company].add(sleeve)
    return sleeves, missing


def consume_fifo(lots, amount):
    """Realized cash follows the lots from the same sleeve and security."""
    while amount > EPSILON:
        if not lots:
            raise ValueError("sell exceeds carried FIFO shares")
        cohort, quantity = lots.popleft()
        released = min(quantity, amount)
        if quantity - released > EPSILON:
            lots.appendleft((cohort, quantity - released))
        amount -= released
        yield cohort, released


class Episode:
    def __init__(self, start, low, recovery):
        self.start = start
        self.low = low
        self.recovery = recovery
        self.seen = set()
        self.event_counts = Counter()
        self.flows = defaultdict(Counter)
        self.by_overlap = defaultdict(Counter)
        self.stats = Counter()
        self.peak_multi_weight = 0.0

    def output(self, days, curve):
        labels = [None, *map(str, days)]
        pnl = curve[self.low] - curve[self.start]
        cohorts = {name: dict(self.flows[name]) for name in COHORTS}
        if not isclose(
            fsum(r.get("net_pnl_inr", 0) for r in cohorts.values()),
            pnl,
            abs_tol=0.01,
            rel_tol=0,
        ):
            raise ValueError("drawdown attribution does not reconcile")
        if not isclose(
            fsum(row["net_pnl_inr"] for row in self.by_overlap.values()),
            pnl,
            abs_tol=0.01,
            rel_tol=0,
        ):
            raise ValueError("sleeve overlap attribution does not reconcile")
        return {
            "peak": labels[self.start],
            "trough": labels[self.low],
            "first_recovery": labels[self.recovery]
            if self.recovery is not None
            else None,
            "peak_to_trough_sessions": self.low - self.start,
            "trough_to_recovery_sessions": self.recovery - self.low
            if self.recovery
            else None,
            "max_drawdown_pct": 100 * (1 - curve[self.low] / curve[self.start]),
            "peak_nav_inr": curve[self.start],
            "trough_nav_inr": curve[self.low],
            "nav_change_inr": pnl,
            "by_purchase_cohort": cohorts,
            "by_prior_close_sleeve_overlap": dict(self.by_overlap),
            "purchase_counts": dict(self.event_counts),
            "episode_counters": {
                k: v for k, v in self.stats.items() if k != "multi_weight_sum"
            },
            "peak_multi_sleeve_weight_pct": 100 * self.peak_multi_weight,
            "mean_multi_sleeve_weight_pct": (
                100 * self.stats["multi_weight_sum"] / (self.low - self.start)
            ),
        }


def company_key(day, symbol, issuer):
    company = issuer(day, symbol)
    # Unbound securities remain distinct for marking but cannot be called a new issuer.
    return (True, company) if company is not None else (False, symbol)


def classify_buy(episode, company, sleeve, prior_sleeves, unknown_held, today_bought):
    if episode is None:
        return COHORTS[0]
    bound, name = company
    if bound and name in prior_sleeves:
        episode.event_counts["adds_while_other_sleeve_held"] += bool(
            prior_sleeves[name] - {sleeve}
        )
        cohort = COHORTS[2]
    elif not bound or unknown_held:
        cohort = COHORTS[3]
    else:
        cohort = COHORTS[1]
        if name not in today_bought:
            event = (
                "reopened_company_openings"
                if name in episode.seen
                else "new_company_first_openings"
            )
            episode.event_counts[event] += 1
    episode.event_counts[cohort] += 1
    if bound:
        today_bought.add(name)
    return cohort


def process_open(day, fills, book, info, episode):
    issuer, prior_sleeves, unknown_held = info
    flows = defaultdict(Counter)
    today_bought = set()
    # Classify every simultaneous buy from the same standing portfolio snapshot.
    for _, phase, symbol, side, qty, price, fee, sleeve in fills:
        if phase != "OPEN" or side not in {"BUY", "SELL"} or qty <= 0:
            raise ValueError("unexpected fill in the delivery ledger")
        key = sleeve, symbol
        company = company_key(day, symbol, issuer)
        lots = book.setdefault(key, deque())
        if side == "BUY":
            cohort = classify_buy(
                episode, company, sleeve, prior_sleeves, unknown_held, today_bought
            )
            lots.append((cohort, qty))
            flows[company, cohort].update(
                trade_cash_inr=-qty * price, paid_fees_inr=fee
            )
        else:
            for cohort, shares in consume_fifo(lots, qty):
                flows[company, cohort].update(
                    trade_cash_inr=shares * price, paid_fees_inr=fee * shares / qty
                )
            if not lots:
                del book[key]
    if episode is not None:
        episode.seen.update(today_bought)
    return flows


def custody_close(day, book, transitions, issuer, episode):
    for old, new in transitions.items():
        matching = [sleeve for sleeve, symbol in book if symbol == old]
        if matching and (
            issuer(day, old) is None or issuer(day, old) != issuer(day, new)
        ):
            raise ValueError(
                "verified custody handoff lacks matching dated issuer binding"
            )
        for sleeve in matching:
            if (sleeve, new) in book:
                raise ValueError("successor overlaps sleeve inventory")
            book[sleeve, new] = book.pop((sleeve, old))
            if episode is not None:
                episode.stats["held_custody_legs"] += 1


def value_book(day, book, raw, gaps, verified, issuer, episode):
    quantities = {symbol: 1 for _, symbol in book}
    prices = price_book(quantities, raw, day, gaps, verified)
    values = Counter()
    for (_, symbol), lots in book.items():
        key = company_key(day, symbol, issuer)
        if episode is not None and day not in raw[symbol].date_to_idx:
            episode.stats["verified_valuation_only_sleeve_marks"] += 1
        for cohort, quantity in lots:
            values[key, cohort] += quantity * prices[symbol]
    return values


def mark_day(previous, current, flows, prior_sleeves, episode):
    for key in previous.keys() | current.keys() | flows.keys():
        company, cohort = key
        row = flows[key]
        row["gross_price_and_trade_pnl_inr"] = (
            current[key] - previous[key] + row["trade_cash_inr"]
        )
        row["net_pnl_inr"] = row["gross_price_and_trade_pnl_inr"] - row["paid_fees_inr"]
        del row["trade_cash_inr"]
        if episode is not None:
            multi = len(prior_sleeves.get(company[1], ())) > 1
            overlap = (
                "unbound_issuer"
                if not company[0]
                else "multiple_sleeves_at_prior_close"
                if multi
                else "other_bound_issuer"
            )
            episode.flows[cohort].update(row)
            episode.by_overlap[overlap].update(row)
    return fsum(row["net_pnl_inr"] for row in flows.values())


def rebase_peak(book, values):
    for key, lots in book.items():
        book[key] = deque([(COHORTS[0], fsum(qty for _, qty in lots))])
    rebased = Counter()
    for (company, _), value in values.items():
        rebased[company, COHORTS[0]] += value
    return rebased


def multi_weight(values, sleeves, nav):
    return (
        fsum(
            value
            for ((bound, company), _), value in values.items()
            if bound and len(sleeves.get(company, ())) > 1
        )
        / nav
    )


def reconcile_episodes(  # noqa: C901 - chronological dual cash and NAV reconciliation
    panel, curve, fills, actions, transfers, gaps, verified, issuer
):
    raw, _, _, _, days = panel
    if len(curve) != len(days) + 1 or not all(value > 0 for value in curve):
        raise ValueError("invalid daily NAV grid")
    episodes = [Episode(*row) for row in top_episodes(curve)]
    opening_days = defaultdict(list)
    for row in fills:
        opening_days[row[0]].append(row)
    starts = {e.start: e for e in episodes}
    active = {i: e for e in episodes for i in range(e.start + 1, e.low + 1)}
    book = {}
    previous = Counter()
    prior_sleeves, unknown_held = {}, False
    cash = curve[0]
    for i, day in enumerate(days, 1):
        episode = active.get(i)
        opened = opening_days.pop(day, ())
        for key, lots in book.items():
            factor = actions.get(day, {}).get(key[1])
            if factor is not None:
                book[key] = deque((cohort, qty * factor) for cohort, qty in lots)
                if episode is not None:
                    episode.stats["held_share_action_legs"] += 1
        flows = process_open(
            day, opened, book, (issuer, prior_sleeves, unknown_held), episode
        )
        cash += fsum(
            row["trade_cash_inr"] - row["paid_fees_inr"] for row in flows.values()
        )
        custody_close(day, book, transfers.get(day, {}), issuer, episode)
        current = value_book(day, book, raw, gaps, verified, issuer, episode)
        change = mark_day(previous, current, flows, prior_sleeves, episode)
        if not (
            isclose(change, curve[i] - curve[i - 1], abs_tol=0.01, rel_tol=0)
            and isclose(
                cash + fsum(current.values()), curve[i], abs_tol=0.01, rel_tol=0
            )
        ):
            raise ValueError(f"drawdown books do not reconcile on {day}")
        prior_sleeves, unknown_held = issuer_status(day, book, issuer)
        this_weight = multi_weight(current, prior_sleeves, curve[i])
        if episode is not None:
            episode.stats.update(
                multi_weight_sum=this_weight,
                days_with_multiple_sleeve_exposure=int(this_weight > 0),
                days_with_unbound_held_identity=int(unknown_held),
            )
        if i in starts:
            starting = starts[i]
            starting.seen.update(prior_sleeves)
            starting.peak_multi_weight = this_weight
            current = rebase_peak(book, current)
        previous = current
    if opening_days:
        raise ValueError("fill outside daily NAV grid")
    return [episode.output(days, curve) for episode in episodes]


def checked_accounts():
    if checksum(RECEIPT) != RECEIPT_SHA256:
        raise ValueError("drawdown reference receipt differs")
    published = json.loads(RECEIPT.read_bytes())
    if checksum(Path(bear.__file__)) != published["study_sha256"]:
        raise ValueError("historical candidate runner differs")
    return {
        (r["nav_sha256"], r["fills_sha256"]): r
        for r in published["results"]
        if r["cap_fraction"] == capacity.PARTICIPATION
    }


def study_compare(
    engine, panel, features, *args, fee_context, receipts, temp, **options
):
    expected = checked_accounts()
    original = capacity.audit_run
    identity = research.dated_retry_issuer_lookup(
        panel[0], {isin: name for name, isin in fee_context["security_ids"].items()}
    )
    results = []

    def observe(engine, panel, curve, fills, account, terminal, budget, inputs):
        row = original(engine, panel, curve, fills, account, terminal, budget, inputs)
        if budget is None:
            return row
        ref = expected.pop((row["nav_sha256"], row["fills_sha256"]), None)
        if (
            ref is None
            or row["status"] != "VERIFIED"
            or row["metrics"] != ref["metrics"]
        ):
            raise ValueError(
                "capped drawdown account does not match published evidence"
            )
        actions, _, transfers, _, verified, marks = inputs
        episodes = reconcile_episodes(
            panel, curve, fills, actions, transfers, marks, verified, identity
        )
        results.append(
            {
                "cohort": ref["cohort"],
                "delivery_extra_round_trip_bps": ref["extra_round_trip_bps"],
                "nav_sha256": row["nav_sha256"],
                "fills_sha256": row["fills_sha256"],
                "sessions_reconciled": len(panel[-1]),
                "episodes": episodes,
            }
        )
        print(
            f"Reconciled {len(episodes)} capped {ref['cohort']} drawdowns.", flush=True
        )
        return row

    with (
        patch.object(capacity, "audit_run", observe),
        patch.object(bear, "OUTPUT", temp / "comparison.json"),
    ):
        bear.compare(
            engine,
            panel,
            features,
            *args,
            fee_context=fee_context,
            receipts=receipts,
            **options,
        )
    if expected or len(results) != 4:
        raise ValueError("missing matched capped drawdown account")
    with OUTPUT.open("x") as handle:
        json.dump(
            {
                "reference_sha256": RECEIPT_SHA256,
                "study_sha256": checksum(Path(__file__)),
                "accounts": results,
            },
            handle,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        handle.write("\n")


def main(original_repo):
    original = original_repo.resolve(strict=True) / "research/rotation_challenger"
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    checked_accounts()
    receipts = bear.frozen_receipts(original)
    with (
        TemporaryDirectory(
            prefix="delivery-capacity-drawdowns.",
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp",
        ) as temp,
        capacity.retained_index_evidence(original),
        patch.object(
            delivery_costs,
            "run_study",
            partial(study_compare, receipts=receipts, temp=Path(temp)),
        ),
    ):
        research.run_historical_quote_recovery(
            Path.home() / "SwingTradingAIAssistantData",
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            calendar_restore=True,
            residual_trial="daily_delivery_replay",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-repo", required=True, type=Path)
    main(parser.parse_args().original_repo)
