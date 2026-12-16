"""Calculate daily portfolio returns by regime known at the previous close."""

import csv
import sys
from collections import defaultdict
from pathlib import Path

import study

HERE = Path(__file__).resolve().parent
MODELS = {"swing-growth-v3", "swing-growth-v4", "fast", "breadth"}


def main():
    _, cross, _, _, _ = study.load(Path(sys.argv[1]))
    previous = dict(zip(cross[0][1:], cross[0][:-1], strict=True))
    regimes = {
        str(day): study.regime(cross, previous[day])
        for day in cross[0][1:]
        if previous[day] in cross[1] and previous[day] in cross[4]
    }
    groups = defaultdict(list)
    with (HERE / "daily.csv").open(newline="") as source:
        for row in csv.DictReader(source):
            if row["model"] not in MODELS:
                continue
            key = (row["model"], row["bps"], regimes[row["session"]])
            groups[key].append(
                float(row["closing_equity"]) / float(row["opening_equity"]) - 1
            )
    with (HERE / "regimes.csv").open("w", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(
            (
                "model",
                "bps",
                "prior_close_regime",
                "sessions",
                "mean_daily_bps",
                "annualized_arithmetic_pct",
            )
        )
        for (model, bps, regime), values in sorted(groups.items()):
            mean = sum(values) / len(values)
            writer.writerow(
                (model, bps, regime, len(values), mean * 10000, mean * 252 * 100)
            )


if __name__ == "__main__":
    main()
