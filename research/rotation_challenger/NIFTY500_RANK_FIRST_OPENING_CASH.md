# Rank-First opening cash and monthly market participation

Retrospective diagnostic only. February 2015 through November 2026, 142 matched full months, 25 bps round trip. V3 remains scheduled. This calculation cannot qualify a strategy for promotion or establish out-of-sample performance.

Compare Rank-First with a hypothetical mix reset at the previous close to the same cash fraction, earning zero on cash and gross Nifty 500 TRI on the rest. The mix ignores implementation costs. The difference between this mix and fully invested TRI is the **opening cash effect**. The remaining difference includes changing exposure during the month, stock selection, fees and dividend treatment. It cannot isolate manager skill or establish what investing spare cash would have earned.

| Realized market direction | Months | Mean starting cash | Strategy minus TRI | Opening cash effect | Remaining difference | Beat mix |
|---|---:|---:|---:|---:|---:|---:|
| All | 142 | 38.025% | +0.086 pp | −0.509 pp | +0.595 pp | 78 |
| Up | 88 | 38.097% | −0.962 pp | −1.581 pp | +0.619 pp | 47 |
| Down | 54 | 37.908% | +1.794 pp | +1.239 pp | +0.555 pp | 31 |

Monthly arithmetic means, computed on individual pairs before averaging. When omitting each calendar year in turn, mean cash effect ranged from −1.700 to −1.400 pp in rising months and +1.121 to +1.306 pp in falling months. The sign persisted, but this split uses information unavailable at the start of the month. No assumption that spare cash was available to spend. Distinguish reserved cash, intentional risk reduction and execution shortfalls before testing changes. Do not annualize the monthly differences or treat them as tradable profits.

## Reproduce from this directory using Python 3

```python
import csv
from statistics import mean


def read(label):
    with open(f"nifty500_rank_first_{label}_2026-12-17.csv") as f:
        return list(csv.DictReader(f))


nav = read("monthly_nav")
cash = read("monthly_cash")
pairs = [p for p in read("rolling_tri") if p["months"] == "1"]
assert len(nav) == len(cash) == len(pairs) + 2 == 144
observations = []
for i, pair in enumerate(pairs, 1):
    prior, current = cash[i - 1], cash[i]
    assert prior["last_close"] == pair["starting_close"] == nav[i - 1]["Last session"]
    assert current["last_close"] == pair["ending_close"] == nav[i]["Last session"]
    start = float(nav[i]["Start INR"])
    assert abs(start - float(prior["end_nav"])) < 0.01
    assert abs(float(current["start_cash"]) - float(prior["end_cash"])) < 0.01
    weight = float(prior["end_cash"]) / start
    assert 0 <= weight <= 1
    index = float(pair["gross_index_pct"])
    strategy = float(pair["net_strategy_pct"])
    assert abs(strategy - 100 * (float(current["end_nav"]) / start - 1)) < 1e-7
    gap = strategy - index
    cash_effect = -weight * index
    residual = gap - cash_effect
    observations.append((index, weight * 100, gap, cash_effect, residual))
for group in (
    observations,
    [r for r in observations if r[0] > 0],
    [r for r in observations if r[0] < 0],
):
    print(len(group), [round(mean(col), 3) for col in zip(*group)])
    print("positive residuals", sum(r[-1] > 0 for r in group))
    print(
        "range of means omitting one calendar year",
        [
            (round(min(means), 3), round(max(means), 3))
            for j in (3, 4)
            for means in [
                [
                    mean(
                        r[j]
                        for r, p in zip(observations, pairs)
                        if r in group and int(p["ending_close"][:4]) != year
                    )
                    for year in range(2015, 2027)
                ]
            ]
        ],
    )
```
