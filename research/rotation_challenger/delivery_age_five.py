"""Fifth-close strength versus a prospective fixed-size, twenty-session label."""

import argparse
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_sector_hold as peer
from delivery_daytime import collect, label, paired
from delivery_funding import advance
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_age_five_v1.json")


def classify(series, span, name, inputs):
    if len(span) != 5:
        raise ValueError("expected five trading sessions")
    for day in span:
        if name in inputs[0].get(day, {}) or name in inputs[6].get(day, {}).values():
            return "conversion"
        idx = series.date_to_idx.get(day)
        if idx is None or series.bars[idx].volume <= 0:
            return "missing_bar"
    entry = series.bars[series.date_to_idx[span[0]]].open
    close = series.bars[series.date_to_idx[span[-1]]].close
    if not (entry > 0 and close > 0):
        return "missing_bar"
    return "high" if close > entry else "low"


def inventory(days, fills, inputs, issuer):
    flows = defaultdict(list)
    for row in fills:
        flows[row[0]].append(row)
    positions = {}
    starts = {}
    cash = Counter()
    for i, d in enumerate(days):
        advance(d, positions, inputs[0], inputs[6], flows.pop(d, []), issuer, cash)
        current = {s for _, s in positions}
        starts = {s: starts.get(s, i) for s in current}
        yield i, sorted(s for s, j in starts.items() if i - j == 4)
    if flows:
        raise ValueError("off-calendar fill")


def measure(args, fills):
    engine, panel, features, orders = args[:4]
    raw, days = panel[0], panel[-1]
    extra, inputs, ids, volume = args[7], args[9], args[10], args[-1]
    issuer = engine.dated_retry_issuer_lookup(raw, {v: k for k, v in ids.items()})
    regimes = engine.daily_retention_decision_regimes(features, orders)
    groups = defaultdict(list)
    counts = Counter()
    for i, names in inventory(days, fills, inputs, issuer):
        buckets = {"high": [], "low": []}
        for name in names:
            group = classify(raw[name], days[i - 4 : i + 1], name, inputs)
            if group not in buckets:
                counts[group] += 1
                continue
            reason, value, _ = label(
                raw, days[i : i + 22], name, inputs, volume, Decimal(extra) / 20000
            )
            counts[group + "_" + reason] += 1
            if value is not None:
                buckets[group].append(value)
                groups["single_" + group].append(value)
        if i + 21 < len(days):
            collect(
                groups,
                days[i],
                days[i + 21],
                i,
                regimes[days[i]][0],
                buckets,
                sum(map(len, buckets.values())) == len(names),
            )

    unpaired = {k: mean(groups.pop("single_" + k)) for k in ("high", "low")}
    return {
        "counts": counts,
        "unpaired_pct": unpaired,
        "pairs": {k: paired(v) for k, v in groups.items()},
    }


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
                        **measure(args, fills),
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
