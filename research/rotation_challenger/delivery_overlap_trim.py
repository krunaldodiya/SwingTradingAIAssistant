"""Reduce funded quantities by one fifth when two other sleeves already own the issuer."""

import argparse
import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import delivery_sector_hold as peer
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_overlap_trim_v1.json")


def adjust(states, day, sleeve, lookup, counts):
    counts["reviews"] += 1
    buys = next(s["pending"][1] for s in states if s["sleeve"] == sleeve)
    held = Counter()
    for state in states:
        if state["sleeve"] != sleeve:
            held.update({lookup(day, s) for s, q in state["book"].items() if q > 0})
    if None in held:
        raise ValueError("unresolved held issuer")
    result = {}
    for s, (quantity, limit) in buys.items():
        q = quantity
        issuer = lookup(day, s)
        if issuer is None:
            raise ValueError("unresolved proposed issuer")
        if held[issuer] >= 2:
            counts["reduced"] += 1
            q = int(q) * 4 // 5
            counts["rounded_out"] += not q
        if q:
            result[s] = (q, limit)
    return result


def evaluate(context, extra, identity, expected):
    counts = Counter()

    def observer(states, day, sleeve):
        return adjust(states, day, sleeve, identity, counts)

    def unchanged(states, day, sleeve):
        return next(s["pending"][1] for s in states if s["sleeve"] == sleeve)

    baseline = sync.replay(context, extra, unchanged)["account"]
    sync.bear.match_account(baseline, expected)
    if baseline["closing_queue"] != expected["closing_queue"]:
        raise ValueError("queue mismatch")
    trial = sync.replay(context, extra, observer)["account"]
    if counts["reviews"] != len(context[1][-1]) or not counts["reduced"]:
        raise ValueError("no coverage")
    return {"extra": extra, "counts": counts, "trial": trial}


def compare(engine, panel, features, *inputs, fee_context, frozen, **options):
    source = json.loads(peer.OUTPUT.read_bytes())
    if checksum(Path(peer.__file__)) != source["runner"]:
        raise ValueError("changed peer rule")
    days = panel[-1]
    fixed, digest = engine.daily_switching_frozen_source()
    if digest != "9dcc29e42ebcf0294e73c5ac7db5065ee86ed540f195ac045657ba79e6fe2cc1":
        raise ValueError("policy changed")
    schedule = engine.daily_rank_first_schedule(days)
    orders, rankings = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )
    regimes = engine.daily_retention_decision_regimes(features, orders)
    if [[str(d), *v] for d, v in regimes.items()] != fixed["decision_regime_evidence"]:
        raise ValueError("regime mismatch")
    args = (
        rankings,
        {d: i for i, d in enumerate(days)},
        regimes,
        features[2],
        inputs[4],
    )
    review = sync.bear.retention_review(True, [], engine, *args)
    prior = sync.precommitted.prior_traded_value(panel[0], features[1][0])
    ids = fee_context["security_ids"]
    identity = engine.dated_retry_issuer_lookup(
        panel[0], {v: k for k, v in ids.items()}
    )
    context = (
        engine,
        panel,
        features,
        orders,
        schedule,
        inputs,
        fixed["capital_inr"],
        prior,
        ids,
        review,
    )
    rows = []
    for entry in source["trials"]:
        expected = entry["account"]
        extra = expected["extra_round_trip_bps"]
        control = next(
            r
            for r in frozen["results"]
            if r["cap_fraction"]
            and r["cohort"] == "bear_hold"
            and r["extra_round_trip_bps"] == extra
        )
        sync.bear.match_account(sync.replay(context, extra, None)["account"], control)
        policy = peer.conditional(review, *args, Counter())
        rows.append(evaluate((*context[:-1], policy), extra, identity, expected))
        print("Matched retention and peer controls", extra, flush=True)
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(peer.OUTPUT),
                "runner": checksum(Path(__file__)),
                "engine": {
                    n: checksum(sync.HERE / n)
                    for n in (*sync.ENGINE_V3, "delivery_weak_new_issuer_v3.py")
                },
                "rows": rows,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    import delivery_weak_new_issuer_v3 as sync

    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    with patch.object(sync, "OUTPUT", OUTPUT), patch.object(sync, "compare", compare):
        sync.main(parser.parse_args().original_repo)
