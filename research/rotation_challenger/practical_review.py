"""Reclassify current and archived backtests with the owner's practical ties."""

import hashlib
import json
from pathlib import Path

import practical_gates as gates
from portfolio_gates import FAMILY as PORTFOLIO_FAMILY
from selective_study import FAMILY as SELECTIVE_FAMILY
from signal_exit_study import FAMILY as SIGNAL_EXIT_FAMILY

HERE = Path(__file__).resolve().parent
CONTROLS = ("swing-growth-v3", "swing-growth-v4")


def review():  # noqa: C901 - historical artifact normalization
    inputs = {}

    def read(filename):
        raw = (HERE / filename).read_bytes()
        inputs[filename] = hashlib.sha256(raw).hexdigest()
        return json.loads(raw)["results"]

    portfolio = read("portfolio_research.json")
    baseline = {(row["model"], row["bps"]): row for row in portfolio}
    rows = []

    def add(row, model, family, source, comparable=True):
        if (model, row["bps"]) in baseline and model not in CONTROLS:
            family = family or model
        reference = dict.fromkeys((*CONTROLS, family))
        metrics = {k: row.get(k) for k in gates.METRICS}
        if not comparable:
            metrics["win_rate_pct"] = None
        rows.append(
            {
                "model": model,
                "bps": row["bps"],
                "source": source,
                "metrics": {k: row.get(k) for k in gates.METRICS},
                "instrument_win_rate_comparable": comparable,
                "return_band": gates.return_band(metrics["cagr"]),
                "absolute_drawdown_pass": -metrics["dd"] <= gates.DRAWDOWN_CEILING,
                "comparisons": {
                    name: gates.compare(metrics, baseline[name, row["bps"]])
                    for name in reference
                    if name != model
                },
            }
        )

    for source, data, families in (
        ("portfolio_research.json", portfolio, PORTFOLIO_FAMILY),
        ("selective_results.json", read("selective_results.json"), SELECTIVE_FAMILY),
        (
            "signal_exit_results.json",
            read("signal_exit_results.json"),
            SIGNAL_EXIT_FAMILY,
        ),
    ):
        for row in data:
            model = row["model"]
            if model not in CONTROLS:
                add(row, model, families.get(model), source)

    for source in ("entry_ablation.json", "setup_ablation.json"):
        for row in read(source):
            if row["variant"] != "original":
                add(
                    {
                        **row["metrics"],
                        "bps": row["bps"],
                        "win_rate_pct": row["metrics"]["win_rate"],
                    },
                    f"{row['profile']}:{row['variant']}",
                    row["profile"],
                    source,
                )
    for row in read("breadth_buffer_study.json"):
        if row["model"] in {"vol_rank", "vol_rank_buffer2"}:
            add(
                {
                    **row["metrics"],
                    "bps": row["bps"],
                    "win_rate_pct": row["win_rate_pct"],
                },
                row["model"],
                "breadth",
                "breadth_buffer_study.json",
                comparable=False,
            )
    for row in read("breadth_rank_ablation.json"):
        if row["ordering"] != "original":
            add(
                row,
                "breadth_reverse_rank",
                "breadth",
                "breadth_rank_ablation.json",
                comparable=False,
            )

    path = HERE / "practical_review.json"
    path.write_text(
        json.dumps(
            {
                "absolute_tie_threshold_pp": gates.TIE_PP,
                "drawdown_ceiling_pct": gates.DRAWDOWN_CEILING,
                "source_sha256": inputs,
                "results": rows,
            },
            indent=2,
        )
        + "\n"
    )


def review_universes():
    source = HERE / "universe_results.json"
    if not source.exists():
        return
    raw = source.read_bytes()
    results = json.loads(raw)["results"]
    accounts = {(r["universe"], r["model"], r["bps"]): r for r in results}
    comparisons = []
    for row in results:
        universe, model, bps = row["universe"], row["model"], row["bps"]
        if model in CONTROLS:
            continue
        family = PORTFOLIO_FAMILY.get(model) or SIGNAL_EXIT_FAMILY.get(model)
        refs = CONTROLS if family is None else (*CONTROLS, family)
        comparisons.append(
            {
                "universe": universe,
                "model": model,
                "bps": bps,
                "return_band": gates.return_band(row["cagr"]),
                "comparisons": {
                    ref: gates.compare(row, accounts[universe, ref, bps])
                    for ref in refs
                },
            }
        )
    (HERE / "universe_practical_review.json").write_text(
        json.dumps(
            {
                "source_sha256": hashlib.sha256(raw).hexdigest(),
                "absolute_tie_threshold_pp": gates.TIE_PP,
                "drawdown_ceiling_pct": gates.DRAWDOWN_CEILING,
                "results": comparisons,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    review()
    review_universes()
