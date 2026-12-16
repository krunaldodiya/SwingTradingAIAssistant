"""Practical, independent comparison gates for the current research scope."""

import math
from decimal import Decimal

TIE_PP = 1.0
DRAWDOWN_CEILING = 25.0
METRICS = ("cagr", "win_rate_pct", "dd")


def compare(candidate, baseline):
    """Drawdown is signed, so positive deltas are favorable for all metrics."""
    deltas = {
        key: float(Decimal(str(candidate[key])) - Decimal(str(baseline[key])))
        if candidate.get(key) is not None and baseline.get(key) is not None
        else None
        for key in METRICS
    }
    if any(delta is None or not math.isfinite(delta) for delta in deltas.values()):
        return {"deltas_pp": deltas, "status": "inconclusive"}
    magnitude = -candidate["dd"]
    comfortable = magnitude <= DRAWDOWN_CEILING - TIE_PP
    labels = {
        key: (
            "tie"
            if abs(delta) < TIE_PP
            else "improves"
            if delta > 0
            else "regresses"
            if delta < 0
            else "tie"
        )
        for key, delta in deltas.items()
    }
    passes = magnitude <= DRAWDOWN_CEILING and "regresses" not in labels.values()
    return {
        "deltas_pp": deltas,
        "comparisons": labels,
        "drawdown_ceiling_pass": magnitude <= DRAWDOWN_CEILING,
        "comfortable_margin": comfortable,
        "material_improvement": any(delta >= TIE_PP for delta in deltas.values()),
        "status": "pass" if passes else "fail",
    }


def return_band(cagr):
    if cagr is None or not math.isfinite(cagr):
        return "inconclusive"
    if cagr > 30:
        return "above_target"
    if cagr >= 25:
        return "primary"
    if cagr >= 15:
        return "fallback"
    return "below_target"
