"""Independent price path diagnostic on unchanged, decision-close shortlists."""

import argparse
import json
from collections import Counter, defaultdict
from decimal import Decimal
from math import fsum, isfinite, log
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_bear_hold_capacity as study
from delivery_cash_sources import REFERENCE
from delivery_funding_outcomes import outcome
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_daytime_v1.json")


def strength(series, days):
    if len(days) != 60:
        return None
    changes = []
    for day in days:
        idx = series.date_to_idx.get(day)
        if idx is None:
            return None
        bar = series.bars[idx]
        if not all(isfinite(x) and x > 0 for x in (bar.open, bar.close, bar.volume)):
            return None
        changes.append(log(bar.close / bar.open))
    return fsum(changes)


def split(raw, days, names):
    scored = []
    for s in names:
        score = strength(raw[s], days)
        if score is not None:
            scored.append((score, s))
    scored.sort(key=lambda r: -r[0])
    half = len(scored) // 2
    if half < 2 or scored[half - 1][0] == scored[-half][0]:
        return {}
    return {
        "high": [s for _, s in scored[:half]],
        "low": [s for _, s in scored[-half:]],
    }


def label(raw, span, name, inputs, volume, stress):
    series = raw[name]
    close = series.bars[series.date_to_idx[span[0]]].close
    limit = close * 1.03
    q = int(25000 / limit)
    if not q:
        return "size", None, None
    reason, value = outcome(
        (name, q, limit, close, 0), span[1:], inputs, raw, volume, {}, stress
    )
    if value is None:
        return reason, None, None
    gap = series.bars[series.date_to_idx[span[1]]].open / close - 1
    return reason, value, gap


def paired(rows):
    if not rows:
        return {"dates": 0}
    out = {"dates": len(rows)}
    for k in ("high", "low"):
        samples = [r[k] for r in rows]
        out[k] = {
            "observations": sum(map(len, samples)),
            "net_pct": mean(mean(x) for x in samples),
            "win_pct": 100 * mean(mean(v > 0 for v in x) for x in samples),
            "loss_pct": mean(mean(min(0, v) for v in x) for x in samples),
            "down_10_pct": 100 * mean(mean(v <= -10 for v in x) for x in samples),
        }
    spreads = [mean(r["high"]) - mean(r["low"]) for r in rows]
    out.update(
        mean_pp=mean(spreads),
        median_pp=median(spreads),
        positive_dates=sum(v > 0 for v in spreads),
    )
    return out


def collect(groups, day, exit_day, i, regime, buckets, complete):
    if not all(buckets.values()):
        return
    labels = ["all", regime, f"phase_{i % 21}"]
    if complete:
        labels.append("complete")
    if day.year >= 2016 and exit_day.year <= 2020:
        labels.append("early")
    if day.year >= 2021 and exit_day.year <= 2025:
        labels.append("late")
    for k in labels:
        groups[k].append(buckets)


def screen(panel, features, orders, inputs, volume, extra):
    days = panel[-1]
    raw = panel[0]
    regimes = study.research.daily_retention_decision_regimes(features, orders)
    groups = defaultdict(list)
    counts = Counter()
    stress = Decimal(extra) / 20000
    for i in range(59, len(days) - 21):
        names = orders[i]["breadth"]
        parts = split(raw, days[i - 59 : i + 1], names)
        if not parts:
            counts["unscored_dates"] += 1
            continue
        buckets = {"high": [], "low": []}
        narrow = {"high": [], "low": []}
        for group, items in parts.items():
            for name in items:
                reason, value, gap = label(
                    raw, days[i : i + 22], name, inputs, volume, stress
                )
                counts[group + "_" + reason] += 1
                if value is not None:
                    buckets[group].append(value)
                    if abs(gap) <= 0.01:
                        narrow[group].append(value)
        complete = sum(map(len, buckets.values())) == len(names)
        collect(
            groups, days[i], days[i + 21], i, regimes[days[i]][0], buckets, complete
        )
        if all(narrow.values()):
            groups["within_1pct_gap"].append(narrow)
    return {
        "extra": extra,
        "counts": counts,
        "samples": {k: paired(v) for k, v in groups.items()},
    }


def main(original):
    if OUTPUT.exists() or checksum(study.OUTPUT) != REFERENCE:
        raise ValueError("output exists or account reference changed")
    ref = json.loads(study.OUTPUT.read_bytes())
    results = []
    prior = study.replay

    def replay(*args):
        row = prior(*args)
        if args[6] == "bear_hold" and args[8]:
            results.append(
                screen(args[1], args[2], args[3], args[9], args[-1], args[7])
            )
        return row

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(study, "OUTPUT", Path(tmp) / "control.json"),
        patch.object(study, "replay", replay),
    ):
        study.main(original)
        if len(results) != 2 or json.loads(study.OUTPUT.read_bytes()) != ref:
            raise ValueError("control mismatch")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": REFERENCE,
                "runner": checksum(Path(__file__)),
                "results": results,
            },
            f,
            allow_nan=False,
            indent=2,
        )
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", required=True, type=Path)
    main(parser.parse_args().original_repo)
