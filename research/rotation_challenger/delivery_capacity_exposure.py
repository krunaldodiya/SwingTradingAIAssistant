"""Exposure-normalized attribution for frozen daily capacity drawdowns and full accounts."""

import argparse
import json
from collections import Counter, defaultdict, deque
from functools import partial
from math import fsum, isclose, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_bear_hold_capacity as bear
import delivery_capacity_drawdowns as loss
import delivery_costs
import delivery_reference_capacity as capacity
import portfolio_research as research
from delivery_accounting import price_book
from delivery_reference_diagnostic import checksum

HERE = Path(__file__).resolve().parent
REFERENCE = HERE / "delivery_capacity_drawdowns_v1.json"
REFERENCE_SHA = "9626e46750087e0baaa8e9c454d7c799c2912fde7b9aff85d7a93963851d2704"
OUTPUT = HERE / "delivery_capacity_exposure_v1.json"
PNL_FIELDS = (
    "gross_price_and_trade_pnl_inr",
    "net_pnl_inr",
    "paid_fees_inr",
)


def same_amount(actual, expected):
    return isclose(actual, expected, rel_tol=0, abs_tol=0.01)


def opening_exposure(day, book, raw, prior_closes, factors):
    """Value pre-order shares at observed open or a separately counted prior-close proxy."""
    totals = defaultdict(Counter)
    for (_, symbol), lots in book.items():
        idx = raw[symbol].date_to_idx.get(day)
        if idx is None:
            price = prior_closes[symbol] / factors.get(symbol, 1)
            basis = "proxy_open_rupee_sessions"
        else:
            price = raw[symbol].bars[idx].open
            basis = "exact_open_rupee_sessions"
        if not (isfinite(price) and price > 0):
            raise ValueError("nonpositive opening exposure mark")
        for cohort, quantity in lots:
            totals[cohort][basis] += quantity * price
    return totals


def trades_with_values(day, fills, book, context, episode):
    """Use the frozen cohort classifier and sleeve FIFO with observable gross turnover."""
    issuer, prior_sleeves, unknown_held = context
    flows = defaultdict(Counter)
    buys_today = set()
    for _, phase, symbol, side, qty, price, fee, sleeve in fills:
        if phase != "OPEN" or side not in ("BUY", "SELL") or qty <= 0:
            raise ValueError("unexpected fill in the frozen delivery ledger")
        name = loss.company_key(day, symbol, issuer)
        lots = book.setdefault((sleeve, symbol), deque())
        if side == "BUY":
            cohort = loss.classify_buy(
                episode, name, sleeve, prior_sleeves, unknown_held, buys_today
            )
            lots.append((cohort, qty))
            flows[name, cohort].update(
                trade_cash_inr=-qty * price,
                paid_fees_inr=fee,
                buy_notional_inr=qty * price,
                purchases=1,
            )
        else:
            for cohort, shares in loss.consume_fifo(lots, qty):
                flows[name, cohort].update(
                    trade_cash_inr=shares * price,
                    paid_fees_inr=fee * shares / qty,
                    sell_notional_inr=shares * price,
                )
            if not lots:
                del book[sleeve, symbol]
    if episode is not None:
        episode.seen.update(buys_today)
    return flows


def accumulate_exposure(exposure, opens, flows):
    for (_, cohort), row in flows.items():
        opens[cohort]["buy_day_capital_inr"] += row["buy_notional_inr"]
    for cohort, row in opens.items():
        open_capital = (
            row["exact_open_rupee_sessions"] + row["proxy_open_rupee_sessions"]
        )
        exposure[cohort].update(row)
        exposure[cohort]["days_with_open_inventory"] += int(open_capital > 0)
        exposure[cohort]["days_with_capital_at_risk"] += int(
            open_capital + row["buy_day_capital_inr"] > 0
        )


def close_values(day, book, raw, gaps, verified, issuer):
    prices = price_book({s: 1 for _, s in book}, raw, day, gaps, verified)
    marks = Counter()
    for (_, symbol), lots in book.items():
        company = loss.company_key(day, symbol, issuer)
        for cohort, shares in lots:
            marks[company, cohort] += shares * prices[symbol]
    return marks, prices


def exposure_row(values, exposure):
    exact = exposure["exact_open_rupee_sessions"]
    proxy = exposure["proxy_open_rupee_sessions"]
    paid_buy = exposure["buy_day_capital_inr"]
    if not same_amount(paid_buy, values["buy_notional_inr"]):
        raise ValueError("buy-day exposure does not match gross buys")
    total = exact + proxy + paid_buy
    return {
        "exact_open_rupee_sessions": exact,
        "proxy_open_rupee_sessions": proxy,
        "buy_day_capital_inr": paid_buy,
        "days_with_open_inventory": exposure["days_with_open_inventory"],
        "days_with_capital_at_risk": exposure["days_with_capital_at_risk"],
        "opening_rupee_sessions": exact + proxy,
        "capital_rupee_sessions_with_buys": total,
        "gross_price_and_trade_pnl_inr": values["gross_price_and_trade_pnl_inr"],
        "net_pnl_inr": values["net_pnl_inr"],
        "paid_fees_inr": values["paid_fees_inr"],
        "purchases": values["purchases"],
        "buy_notional_inr": values["buy_notional_inr"],
        "sell_notional_inr": values["sell_notional_inr"],
        "gross_turnover_inr": values["buy_notional_inr"] + values["sell_notional_inr"],
        **{
            f"{field.removesuffix('_inr')}_bps_per_rupee_session": 10000
            * values[field]
            / total
            if total
            else None
            for field in PNL_FIELDS
        },
    }


def measure(panel, curve, fills, actions, transfers, gaps, verified, issuer, *, full):
    """Run attribution without altering schedules, fills, marks or the established lot cohorts."""
    raw, _, _, _, days = panel
    segments = [(0, len(days), None)] if full else loss.top_episodes(curve)
    episodes = [loss.Episode(*row) for row in segments]
    exposures = [defaultdict(Counter) for _ in episodes]
    active = {
        i: n for n, e in enumerate(episodes) for i in range(e.start + 1, e.low + 1)
    }
    peaks = {e.start: e for e in episodes if e.start}
    by_day = defaultdict(list)
    for row in fills:
        by_day[row[0]].append(row)
    book, previous, opens_at_prior_close = {}, Counter(), {}
    prior_sleeves, unknown_held = {}, False
    cash = curve[0]
    for i, day in enumerate(days, 1):
        n = active.get(i)
        episode = episodes[n] if n is not None else None
        factors = actions.get(day, {})
        for key, lots in book.items():
            if key[1] in factors:
                book[key] = deque(
                    (cohort, qty * factors[key[1]]) for cohort, qty in lots
                )
        opens = (
            opening_exposure(day, book, raw, opens_at_prior_close, factors)
            if episode
            else None
        )
        flows = trades_with_values(
            day,
            by_day.pop(day, ()),
            book,
            (issuer, prior_sleeves, unknown_held),
            episode,
        )
        cash += fsum(
            row["trade_cash_inr"] - row["paid_fees_inr"] for row in flows.values()
        )
        loss.custody_close(day, book, transfers.get(day, {}), issuer, None)
        closing, opens_at_prior_close = close_values(
            day, book, raw, gaps, verified, issuer
        )
        movement = loss.mark_day(previous, closing, flows, prior_sleeves, episode)
        if not (
            same_amount(movement, curve[i] - curve[i - 1])
            and same_amount(cash + fsum(closing.values()), curve[i])
        ):
            raise ValueError(f"exposure ledger does not reconcile on {day}")
        if episode is not None:
            accumulate_exposure(exposures[n], opens, flows)
        prior_sleeves, unknown_held = loss.issuer_status(day, book, issuer)
        if i in peaks:
            peaks[i].seen.update(prior_sleeves)
            closing = loss.rebase_peak(book, closing)
        previous = closing
    if by_day:
        raise ValueError("fill outside observed sessions")
    return [
        {
            "opening_nav_inr": curve[e.start],
            "ending_nav_inr": curve[e.low],
            "sessions": e.low - e.start,
            "opening_close": str(days[e.start - 1]) if e.start else None,
            "ending_close": str(days[e.low - 1]),
            "net_pnl_inr": curve[e.low] - curve[e.start],
            "by_purchase_cohort": {
                cohort: exposure_row(e.flows[cohort], zone[cohort])
                for cohort in loss.COHORTS
            },
        }
        for e, zone in zip(episodes, exposures, strict=True)
    ]


def verify_drawdowns(actual, before):
    if len(actual) != len(before):
        raise ValueError("old and new drawdown counts differ")
    for current, frozen in zip(actual, before, strict=True):
        if (
            current["opening_close"] != frozen["peak"]
            or current["ending_close"] != frozen["trough"]
            or not same_amount(current["net_pnl_inr"], frozen["nav_change_inr"])
        ):
            raise ValueError("drawdown evidence window or NAV delta changed")
        for cohort, row in current["by_purchase_cohort"].items():
            if any(
                not same_amount(
                    row[field], frozen["by_purchase_cohort"][cohort].get(field, 0)
                )
                for field in PNL_FIELDS
            ):
                raise ValueError("frozen drawdown cohort totals changed")
            if cohort != "carried_at_peak" and row["purchases"] != frozen[
                "purchase_counts"
            ].get(cohort, 0):
                raise ValueError("frozen drawdown purchase attribution changed")


def verify_full(actual, account):
    values = actual["by_purchase_cohort"].values()
    if not (
        same_amount(
            fsum(v["net_pnl_inr"] for v in values),
            account["ending_nav_inr"] - actual["opening_nav_inr"],
        )
        and same_amount(
            fsum(v["paid_fees_inr"] for v in values), account["metrics"]["fees_inr"]
        )
        and same_amount(
            fsum(v["gross_turnover_inr"] for v in values),
            account["metrics"]["turnover_inr"],
        )
        and sum(v["purchases"] for v in values) == account["capacity"]["buy_fills"]
    ):
        raise ValueError("full exposure ledger totals differ from the matched account")


def read_reference():
    if checksum(REFERENCE) != REFERENCE_SHA:
        raise ValueError("prior drawdown receipt differs")
    before = json.loads(REFERENCE.read_bytes())
    if (
        checksum(Path(loss.__file__)) != before["study_sha256"]
        or before["reference_sha256"] != loss.RECEIPT_SHA256
    ):
        raise ValueError("prior drawdown attribution source differs")
    return {(row["nav_sha256"], row["fills_sha256"]): row for row in before["accounts"]}


def compare(engine, panel, features, *args, fee_context, receipts, temp, **options):
    expected = read_reference()
    baseline = loss.checked_accounts()
    original = capacity.audit_run
    identity = research.dated_retry_issuer_lookup(
        panel[0], {isin: name for name, isin in fee_context["security_ids"].items()}
    )
    results = []

    def observe(engine, panel, curve, fills, account, terminal, budget, inputs):
        row = original(engine, panel, curve, fills, account, terminal, budget, inputs)
        if budget is None:
            return row
        key = row["nav_sha256"], row["fills_sha256"]
        ref, control = expected.pop(key), baseline[key]
        if row["status"] != "VERIFIED" or row["metrics"] != control["metrics"]:
            raise ValueError("capacity account differs from the frozen study")
        actions, _, transfers, _, verified, marks = inputs
        shared = panel, curve, fills, actions, transfers, marks, verified, identity
        episodes = measure(*shared, full=False)
        (full,) = measure(*shared, full=True)
        verify_drawdowns(episodes, ref["episodes"])
        verify_full(full, row)
        results.append(
            {
                "cohort": ref["cohort"],
                "delivery_extra_round_trip_bps": ref["delivery_extra_round_trip_bps"],
                "nav_sha256": key[0],
                "fills_sha256": key[1],
                "episodes": episodes,
                "full": full,
            }
        )
        print(
            f"Reconciled full exposure and {len(episodes)} {ref['cohort']} drawdowns.",
            flush=True,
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
        raise ValueError("missing matched exposure accounts")
    with OUTPUT.open("x") as handle:
        json.dump(
            {
                "reference_drawdowns_sha256": REFERENCE_SHA,
                "reference_execution_sha256": loss.RECEIPT_SHA256,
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
    read_reference()
    receipts = bear.frozen_receipts(original)
    with (
        TemporaryDirectory(
            prefix="delivery-capacity-exposure.",
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp",
        ) as temp,
        capacity.retained_index_evidence(original),
        patch.object(
            delivery_costs,
            "run_study",
            partial(compare, receipts=receipts, temp=Path(temp)),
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
