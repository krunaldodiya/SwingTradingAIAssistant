"""Offline adapter for isolated, previously verified Daily reference histories."""

from collections import Counter
from datetime import date
from math import isfinite

import delivery_decisions as decisions
import delivery_paper_preview as daily
import delivery_sideways_exposure as model

PROFILE = "rank-first-selective-research"
CLEAR = "ACTION_COVERAGE_VERIFIED"
digest = daily.research.paper_digest


def signal(reference, calendar, session, extra):
    """Use at most 252 consecutive returns ending on this decision date."""
    rows = reference["daily"]
    if (
        reference["profile"] != daily.RETENTION
        or type(extra) is not int
        or extra not in (0, 25)
        or type(reference["extra"]) is not int
        or extra != reference["extra"]
        or not rows
        or not calendar
        or calendar[-1] != session
        or len(rows) != min(len(calendar), 252)
        or [r[0] for r in rows] != list(calendar[-len(rows) :])
        or any(date.fromisoformat(r[0]).isoformat() != r[0] for r in rows)
        or any(
            type(v) not in (float, int) or not isfinite(v) or v <= 0
            for v in [reference["capital"], *(r[1] for r in rows)]
        )
    ):
        raise ValueError("invalid Daily reference window")
    return model.vol.classifications(rows, reference["capital"])[-1]


class Preview:
    """No persistence or order execution. Caller supplies a trusted calendar prefix."""

    def __init__(self, reference, calendar):
        self.reference = reference
        self.calendar = tuple(calendar)

    def evening(self, case, *, profile=PROFILE):
        if profile != PROFILE:
            raise ValueError("wrong profile")
        state = signal(
            self.reference, self.calendar, case["session"], case["extra_bps"]
        )
        base = daily.evening(case, profile=daily.RETENTION)
        median = case["median_pct"]
        label = "bear" if median < -2 else "rally" if median > 2 else "sideways"
        if self.reference["daily"][-1][4] != label:
            raise ValueError("reference regime mismatch")
        names = base["targets"]
        eligible = state == "elevated" and label == "sideways"
        plan = base["plan"]
        changed = False
        if eligible:
            weights = dict.fromkeys(names, case["target_pct"] / 1000)
            revised = model.selective(weights, True, Counter(), model.base.full_target)
            changed = revised != weights
            if changed:
                plan = daily.preview(
                    [s for s in revised if case["action_states"].get(s) == CLEAR],
                    {
                        s: case["symbols"][s][1]
                        for s in set(names) | case["holdings"].keys()
                    },
                    case["closes"],
                    case["holdings"],
                    case["cash"],
                    next(iter(revised.values())) * 1000,
                    extra_bps=case["extra_bps"],
                    pending_cash=case["pending_cash"],
                    valuation_only=case.get("valuation_only"),
                )
        return {
            **base,
            "schema": "isolated-selective-v1",
            "profile": PROFILE,
            "reference": digest(self.reference),
            "volatility": state,
            "eligible": eligible,
            "resized": changed,
            "plan": plan,
        }

    def morning(self, receipt, case, updated_states, *, profile=PROFILE):
        replay = self.evening(case, profile=profile)
        if digest(replay) != digest(receipt):
            raise ValueError("selective evening mismatch")
        kept = [
            r
            for r in replay["plan"]["additions"]
            if updated_states.get(r["symbol"]) == CLEAR
        ]
        return {
            "shadow_only": True,
            "profile": PROFILE,
            "evening_digest": digest(receipt),
            "additions": kept,
            "cash_reserved_inr": sum(r["maximum_reserved_inr"] for r in kept),
        }

    def project(self, receipt, case, updated_states):
        return decisions.project(self, receipt, case, updated_states, profile=PROFILE)
