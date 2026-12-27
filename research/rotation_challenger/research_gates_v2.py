"""Additive research-gate evaluator (v2) with a beats-baseline tier.

Leaves ``phase3_backtest.py`` byte-for-byte unchanged so SHA-256 source
fingerprints recorded inside previously published Phase 3 artifacts remain
valid.

Under v2 (owner rule clarification, 27 December 2026), arms that miss an
absolute target (such as ``<= 25%`` max drawdown or ``>= 15%`` net CAGR) or
the ``>= 1.00 pp`` materiality bar are classified as
``beats_baseline_candidate`` instead of ``rejected_for_this_milestone`` when
they strictly improve net CAGR and do not worsen max drawdown at both 25 and
50 bps without a ``>= 1.00 pp`` regression in CAGR or win rate.

No tier authorizes promotion; hard ``<= 25%`` drawdown and out-of-sample /
forward-paper validation remain required before any default change.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import phase3_backtest as _v1

SCHEMA = "phase3-gate-summary@v2"


def gate_summary_v2(
    baseline_by_cost: Mapping[str, Mapping[str, Any]],
    arm_by_cost: Mapping[str, Mapping[str, Any]],
    *,
    blocked_reasons: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Evaluate full-account arm gates with an additive beats-baseline tier."""
    v1 = _v1.gate_summary(
        baseline_by_cost,
        arm_by_cost,
        blocked_reasons=blocked_reasons,
    )
    if v1["disposition"] == "blocked_unverified_marks":
        return {
            **v1,
            "schema": SCHEMA,
            "beats_baseline_candidate": False,
        }
    c25 = v1["per_cost"]["25"]
    c50 = v1["per_cost"]["50"]
    beats_baseline = (
        c25["net_cagr_delta_pp"] > 0.0
        and c50["net_cagr_delta_pp"] > 0.0
        and c25["drawdown_improvement_pp"] >= 0.0
        and c50["drawdown_improvement_pp"] >= 0.0
        and not c25["material_cagr_regression"]
        and not c25["material_win_regression"]
        and not c50["material_cagr_regression"]
        and not c50["material_win_regression"]
    )
    if v1["continuation_candidate"]:
        disposition = "continuation_candidate"
        promotion = "none; continuation requires separate pre-registered validation"
    elif beats_baseline:
        disposition = "beats_baseline_candidate"
        promotion = (
            "none; beats-baseline research candidate retained for follow-up "
            "validation; hard <=25% DD and out-of-sample evidence still required "
            "before promotion"
        )
    else:
        disposition = "rejected_for_this_milestone"
        promotion = v1["promotion"]
    return {
        **v1,
        "schema": SCHEMA,
        "beats_baseline_candidate": bool(beats_baseline),
        "disposition": disposition,
        "promotion": promotion,
    }


__all__ = ["SCHEMA", "gate_summary_v2"]
