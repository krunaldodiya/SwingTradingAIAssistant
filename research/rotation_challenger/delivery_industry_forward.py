"""Descriptive month-ahead attribution, fixed initial weights. Never feeds a decision."""

import argparse
import json
from collections import Counter
from itertools import pairwise
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_capacity_exposure as exposure
import delivery_industry_exposure as composition
import portfolio_research as research
from delivery_reference_diagnostic import checksum

HERE = Path(__file__).parent
REFERENCE = "e96e8a1846ae6a7315f5247d51db5f6556d5ef4b75e73bf0925617f22d16cd8d"
OUTPUT = HERE / "delivery_industry_forward_v1.json"


def movement(name, span, raw, actions, transfers, uncertain):
    start = raw[name].date_to_idx.get(span[0])
    if start is None:
        return None
    base = raw[name].bars[start].close
    factor = 1
    for day in span[1:]:
        if name in uncertain.get(day, ()):
            return None
        factor *= actions.get(day, {}).get(name, 1)
        name = transfers.get(day, {}).get(name, name)
    end = raw[name].date_to_idx.get(span[-1])
    if end is None:
        return None
    return factor * raw[name].bars[end].close / base - 1


def difference(top, weights, held, changes, market):
    if any(changes.get(s) is None for s in top):
        return None
    return 100 * fsum(
        (held.get(s, 0) - weights[s]) * (changes[s] - market) for s in top
    )


def main(original_repo):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    prior = composition.observe_account
    original = exposure.close_values
    source = composition.OUTPUT
    if checksum(source) != REFERENCE:
        raise ValueError("changed composition receipt")
    expected = json.loads(source.read_bytes())
    pending = {(r["nav_sha256"], r["fills_sha256"]): r for r in expected["accounts"]}
    accounts = []

    def observe(panel, curve, fills, inputs, ids, identity, row, reports):
        days = panel[-1]
        nav = dict(zip(days, curve[1:], strict=True))
        initial = {}

        def mark(day, book, raw, gaps, verified, issuer):
            values, prices = original(day, book, raw, gaps, verified, issuer)
            if day in reports:
                holdings = Counter()
                for (_, name), lots in book.items():
                    holdings[ids[name]] += (
                        prices[name] * fsum(q for _, q in lots) / nav[day]
                    )
                initial[day] = holdings
            return values, prices

        with patch.object(exposure, "close_values", mark):
            result = prior(panel, curve, fills, inputs, ids, identity, row, reports)
        ref = pending.pop((row["nav_sha256"], row["fills_sha256"]))
        if result != ref["monthly"]:
            raise ValueError("changed exposure")
        actions, _, transfers, uncertain, _, _ = inputs
        name_by_id = {isin: name for name, isin in ids.items()}
        price = research.official_nifty500_price(
            days, HERE / "official_nifty500_price.json", allowed_extra=set()
        )
        tri = dict(
            zip(
                days,
                research.official_nifty500_total_return(
                    days, HERE / "official_nifty500_tri.json", allowed_extra=set()
                ),
                strict=True,
            )
        )
        monthly = []
        for start, end in pairwise(sorted(reports)):
            span = days[days.index(start) : days.index(end) + 1]
            _, bound, cap = reports[start]
            weights = {s: value / cap for s, (_, value) in bound.items()}
            top = sorted(weights, key=lambda s: (-weights[s], s))[:10]
            changes = {
                s: movement(
                    name_by_id[s], span, panel[0], actions, transfers, uncertain
                )
                for s in top
                if s in name_by_id
            }
            price_change = price[end] / price[start] - 1
            effect = difference(top, weights, initial[start], changes, price_change)
            monthly.append(
                {
                    "from": str(start),
                    "to": str(end),
                    "portfolio_net_pct": 100 * (nav[end] / nav[start] - 1),
                    "benchmark_tri_pct": 100 * (tri[end] / tri[start] - 1),
                    "price_index_pct": 100 * price_change,
                    "top10_fixed_weight_relative_pp": effect,
                    "matched_names": sum(v is not None for v in changes.values()),
                }
            )
        accounts.append(
            {
                "cohort": ref["cohort"],
                "extra_bps": ref["extra_round_trip_bps"],
                "months": monthly,
            }
        )
        return result

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(composition, "OUTPUT", Path(tmp) / "comparison.json"),
        patch.object(composition, "observe_account", observe),
    ):
        composition.main(original_repo)
    if pending:
        raise ValueError("missing matched accounts")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": REFERENCE,
                "accounts": accounts,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
