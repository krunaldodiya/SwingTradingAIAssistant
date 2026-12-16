"""Predeclared retrospective selective allocation and sector participation tests."""

import hashlib
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

import portfolio_research as base
import portfolio_utilization as utilization
import regime_metrics
import return_quality
import rotation
import round_trips
import study

MODELS = (
    "fast_selective",
    "breadth_selective",
    "defensive_selective",
    "breadth_sector",
)
FAMILY = {
    "fast_selective": "fast",
    "breadth_selective": "breadth",
    "defensive_selective": "defensive",
    "breadth_sector": "breadth",
}


def confirmation(cross, day):
    days, median = cross[0], cross[1]
    i = days.index(day)
    history = [median.get(d) for d in days[max(0, i - 19) : i + 1]]
    return (
        len(history) == 20
        and all(v is not None for v in history)
        and cross[4].get(day, 0) >= 50
        and history[-1] > 0
        and sum(v < -2 for v in history) <= 5
    )


def sector_participation(panel, day):
    data, _, sectors, membership, _ = panel
    groups = defaultdict(list)
    for symbol in study.cohort(data, membership, day):
        series = data[symbol]
        i = series.date_to_idx.get(day)
        sector = sectors.get(symbol)
        if sector and i is not None and series.sma50[i] is not None:
            groups[sector].append(series.bars[i].close > series.sma50[i])
    return {sector: sum(values) / len(values) for sector, values in groups.items()}


def build(panel):
    days = panel[-1]
    result = {}
    original = rotation.choose
    for i in range(0, len(days), 5):
        day = days[i]
        row = rotation.targets(panel, i)
        strong = confirmation(panel[1], day)
        row["fast_selective"] = {
            s: w * (1 if strong else 0.5) for s, w in row["fast"].items()
        }
        row["breadth_selective"] = {
            s: w * (1 if strong else 0.5) for s, w in row["breadth"].items()
        }
        row["defensive_selective"] = {
            s: w * (0.75 if strong else 0.25) for s, w in row["breadth"].items()
        }
        participation = sector_participation(panel, day)

        def sector_choose(order, sectors, participation=participation):
            ranks = {symbol: j for j, symbol in enumerate(order)}
            ordered = sorted(
                order,
                key=lambda symbol: (
                    -participation.get(sectors.get(symbol), -1),
                    ranks[symbol],
                ),
            )
            return original(ordered, sectors)

        with patch.object(rotation, "choose", sector_choose):
            row["breadth_sector"] = rotation.targets(panel, i)["breadth"]
        result[i] = row
    return result


def run(panel, orders, model, bps):
    remapped = {i: {**row, "breadth": row[model]} for i, row in orders.items()}
    fills = []
    parts = [
        base.precommitted.simulate(
            panel,
            remapped,
            "breadth",
            phase,
            bps,
            {},
            fills=fills,
            exit_below_sma50=model.endswith("_sma_exit"),
        )
        for phase in rotation.PHASES
    ]
    curve = [sum(v) for v in zip(*(p[0] for p in parts), strict=True)]
    return curve, fills


def evaluate(panel, orders, models, families, filename, extra_sources=()):
    from practical_gates import compare, return_band  # noqa: PLC0415

    data, cross, _, _, days = panel
    old = json.loads((study.HERE / "portfolio_research.json").read_text())
    if old["data_sha256"] != study.META["sha256"]:
        raise ValueError("control bars differ from replay input")
    controls = {(x["model"], x["bps"]): x for x in old["results"]}
    results, monthly, allfills = [], [], []
    for bps in (25, 50, 100):
        for model in models:
            curve, fills = run(panel, orders, model, bps)
            marks = {
                s: data[s].bars[data[s].date_to_idx[days[-1]]].close
                for s in {f[2] for f in fills}
                if days[-1] in data[s].date_to_idx
            }
            book = round_trips.aggregate(fills, marks, bps / 20000)
            if abs(book["nav"] - curve[-1]) > 0.01:
                raise ValueError("NAV mismatch")
            raw = [
                {
                    "day": str(f[0]),
                    "phase": f[1],
                    "symbol": f[2],
                    "side": f[3],
                    "quantity": f[4],
                    "price": f[5],
                    "fee": f[6],
                    "sleeve": f[7],
                }
                for f in fills
            ]
            daily = utilization.reconstruct(days, data, cross, raw, bps)
            if any(
                abs(row["nav"] - nav) > 0.01
                for row, nav in zip(daily, curve[1:], strict=True)
            ):
                raise ValueError("daily fill ledger does not reconcile to simulator")
            months = defaultdict(list)
            for d in daily:
                months[d["day"][:7]].append(d)
            previous = 1_000_000
            for month, values in months.items():
                nav = values[-1]["nav"]
                monthly.append(
                    {
                        "model": model,
                        "bps": bps,
                        "month": month,
                        "partial": month == str(days[-1])[:7],
                        "net_return_pct": 100 * (nav / previous - 1),
                        "new_entries": sum(v["new_entries"] for v in values),
                        "mean_holdings": statistics.mean(v["holdings"] for v in values),
                        "no_holding_sessions": sum(v["holdings"] == 0 for v in values),
                        "mean_exposure_pct": statistics.mean(
                            v["exposure_pct"] for v in values
                        ),
                    }
                )
                previous = nav
            trips = book["round_trips"]
            stats = {
                **rotation.summary(curve, (study.END - study.START).days + 1),
                "win_rate_pct": 100 * sum(t["net_pnl"] > 0 for t in trips) / len(trips),
                "closed_round_trips": len(trips),
                "open_instruments": len(book["open_positions"]),
                "nav": book["nav"],
                "mean_exposure_pct": statistics.mean(d["exposure_pct"] for d in daily),
                "quality": return_quality.summarize(curve),
                "daily_regimes": regime_metrics.summarize(days, curve, cross),
            }
            gates = {
                name: compare(stats, controls[name, bps])
                for name in ("swing-growth-v3", "swing-growth-v4", families[model])
            }
            results.append(
                dict(
                    model=model,
                    bps=bps,
                    **stats,
                    gates=gates,
                    return_band=return_band(stats["cagr"]),
                )
            )
            allfills.extend(dict(model=model, bps=bps, **f) for f in raw)
    study.write_csv(study.HERE / f"{filename}_monthly.csv", monthly)
    study.write_csv(study.HERE / f"{filename}_fills.csv", allfills)
    sources = [
        __file__,
        base.__file__,
        base.precommitted.__file__,
        rotation.__file__,
        round_trips.__file__,
        utilization.__file__,
        study.__file__,
        *extra_sources,
    ]
    (study.HERE / f"{filename}_results.json").write_text(
        json.dumps(
            {
                "status": "retrospective_not_promotable",
                "data_sha256": study.META["sha256"],
                "source_sha256": {
                    Path(x).name: hashlib.sha256(Path(x).read_bytes()).hexdigest()
                    for x in sources
                },
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    panel = study.load(Path(sys.argv[1]))
    evaluate(panel, build(panel), MODELS, FAMILY, "selective_practical")
