"""Paired signal and exit ablations for Fast, Breadth and Defensive."""

import sys
from pathlib import Path

import practical_gates
import rotation
import selective_study
import study

FAMILY = {
    f"{family}_{rule}": family
    for family in ("fast", "breadth", "defensive")
    for rule in ("downside_rank", "sma_exit")
}


def build(panel):
    orders = {}
    for i in range(0, len(panel[-1]), 5):
        normal = rotation.targets(panel, i)
        ranked = rotation.targets(panel, i, downside_rank=True)
        row = {}
        for model, family in FAMILY.items():
            source = normal if model.endswith("_sma_exit") else ranked
            key = "breadth" if family == "defensive" else family
            scale = 0.5 if family == "defensive" else 1.0
            row[model] = {symbol: w * scale for symbol, w in source[key].items()}
        orders[i] = row
    return orders


if __name__ == "__main__":
    panel = study.load(Path(sys.argv[1]))
    selective_study.evaluate(
        panel,
        build(panel),
        FAMILY,
        FAMILY,
        "signal_exit",
        (__file__, practical_gates.__file__),
    )
