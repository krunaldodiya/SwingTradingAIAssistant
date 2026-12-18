"""Aggregate the four actual closing books before measuring common shocks and risk."""

import argparse
import json
from collections import Counter, defaultdict
from math import fsum, isfinite, sqrt
from pathlib import Path
from statistics import covariance, mean, variance
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_sector_hold as peer
from delivery_capacity_drawdowns import top_episodes
from delivery_funding import advance, price_book
from delivery_reference_diagnostic import checksum
from signal_funnel import aligned_eq_returns

OUTPUT = Path(__file__).with_name("delivery_portfolio_risk_v1.json")


def risk(weights, issuer, industry, returns):
    companies = Counter()
    sectors = Counter()
    members = defaultdict(set)
    for s, w in weights.items():
        key = issuer(s)
        if not key or not isfinite(w) or w <= 0:
            raise ValueError("unresolved issuer or weight")
        group = industry.get(s) or "unknown"
        companies[key] += w
        sectors[group] += w
        members[group].add(key)
    exposure = fsum(companies.values())
    if exposure > 1 + 1e-8:
        raise ValueError("unfunded exposure")
    known = set(sectors) - {"unknown"}
    largest = max(companies.values(), default=0)
    sector = max((sectors[g] for g in known), default=0)
    count = max((len(members[g]) for g in known), default=0)
    return {
        "shock_pct": 10 * exposure,
        "largest_pct": 100 * largest,
        "largest_sector_pct": 100 * sector,
        "issuer_over": largest > 0.10 + 1e-10,
        "sector_over": sector > 0.25 + 1e-10,
        "industry_count_over": count > 2,
        "unknown_industry_pct": 100 * sectors["unknown"],
        "issuer_count": len(companies),
        "over_ten": len(companies) > 10,
        "vol": volatility(weights, issuer, returns),
    }


def volatility(weights, issuer, returns):
    if not weights or any(len(returns[s]) != 60 for s in weights):
        return None
    legs = {s: [v * w for v in returns[s]] for s, w in weights.items()}
    portfolio = [fsum(x) for x in zip(*legs.values(), strict=True)]
    var = variance(portfolio)
    if var <= 0:
        return None
    shares = Counter()
    for s, leg in legs.items():
        shares[issuer(s)] += covariance(leg, portfolio) / var
    if abs(fsum(shares.values()) - 1) > 1e-7:
        raise ValueError("risk contributions do not reconcile")
    return (100 * sqrt(var * 252), 100 * max(shares.values()))


def summary(rows):
    observed = [r["vol"] for r in rows if r["vol"] is not None]
    return {
        "sessions": len(rows),
        "vol_sessions": len(observed),
        "annual_vol_pct": mean(x for x, _ in observed) if observed else None,
        "largest_risk_share_pct": mean(x for _, x in observed) if observed else None,
        "counts": {
            k: sum(r[k] for r in rows)
            for k in ("issuer_over", "sector_over", "industry_count_over", "over_ten")
        },
        "levels": {
            k: {"mean": mean(r[k] for r in rows), "max": max(r[k] for r in rows)}
            for k in (
                "shock_pct",
                "largest_pct",
                "largest_sector_pct",
                "unknown_industry_pct",
                "issuer_count",
            )
        },
    }


def measure(args, fills, curve):
    engine, panel, features = args[:3]
    inputs, ids = args[9:11]
    raw, days = panel[0], panel[-1]
    issuer = engine.dated_retry_issuer_lookup(raw, {v: k for k, v in ids.items()})
    calendar = features[1][0]
    indexes = {day: i for i, day in enumerate(calendar)}
    flows = defaultdict(list)
    for row in fills:
        flows[row[0]].append(row)
    holdings = {}
    cash = Counter()
    rows = []
    for day, nav in zip(days, curve[1:], strict=True):
        advance(day, holdings, inputs[0], inputs[6], flows.pop(day, []), issuer, cash)
        prices = price_book({s for _, s in holdings}, raw, day, inputs[3], inputs[9])
        values = Counter()
        for (_, s), lots in holdings.items():
            values[s] += prices[s] * sum(q for _, q in lots)
        if abs(curve[0] + fsum(cash.values()) + fsum(values.values()) - nav) > 0.01:
            raise ValueError("unbalanced closing account")
        end = indexes[day]
        window = calendar[max(0, end - 60) : end + 1]
        uncertain = set().union(*(inputs[8].get(d, ()) for d in window))
        returns = {
            s: ()
            if s in uncertain
            else aligned_eq_returns(features[0].get(s), window)[1]
            for s in values
        }
        rows.append(
            risk(
                {s: v / nav for s, v in values.items()},
                lambda s, d=day: issuer(d, s),
                features[2],
                returns,
            )
        )
    if flows:
        raise ValueError("unmatched fill")
    declines = []
    for a, b, *_ in top_episodes(curve):
        if a > 0:
            declines.append(
                {
                    "peak": str(days[a - 1]),
                    "trough": str(days[b - 1]),
                    "prior_closes": summary(rows[a - 1 : b - 1]),
                }
            )
    return {"all": summary(rows), "declines": declines}


def main(original):
    source = json.loads(peer.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(peer.__file__)) != source["runner"]:
        raise ValueError("changed experiment or existing output")
    ref = json.loads(peer.study.OUTPUT.read_bytes())["results"]
    keys = {
        r["nav_sha256"]: (r["extra_round_trip_bps"], "control")
        for r in ref
        if r["cap_fraction"] and r["cohort"] == "bear_hold"
    }
    keys.update(
        {
            r["account"]["nav_sha256"]: (r["account"]["extra_round_trip_bps"], "peer")
            for r in source["trials"]
        }
    )
    reports = []
    replay = peer.study.replay
    audit = peer.study.capacity.audit_run

    def tracked(*args):
        def capture(engine, panel, curve, fills, account, terminal, budget, inputs):
            row = audit(engine, panel, curve, fills, account, terminal, budget, inputs)
            if row["nav_sha256"] in keys:
                extra, arm = keys.pop(row["nav_sha256"])
                reports.append(
                    {
                        "extra": extra,
                        "arm": arm,
                        **measure(args, fills, curve),
                    }
                )
            return row

        with patch.object(peer.study.capacity, "audit_run", capture):
            return replay(*args)

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(peer, "OUTPUT", Path(tmp) / "trial.json"),
        patch.object(peer.study, "replay", tracked),
    ):
        peer.main(original)
        if keys or json.loads(peer.OUTPUT.read_bytes()) != source:
            raise ValueError("control mismatch")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(peer.OUTPUT),
                "runner": checksum(Path(__file__)),
                "reports": reports,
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
