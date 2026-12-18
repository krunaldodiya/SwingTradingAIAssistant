from decimal import Decimal
from types import SimpleNamespace

import delivery_historical_handoff as audit
import pytest


@pytest.mark.parametrize(
    "change",
    [
        "matched",
        "target_difference",
        "sale_difference",
        "purchase_difference",
        "veto_difference",
        "cash_difference",
    ],
)
def test_detect_projection_changes(change):
    stress = Decimal("0.00125")
    entries = [
        {
            "symbol": s,
            "shares": q,
            "maximum_modeled_open_inr": 20,
            "maximum_reserved_inr": float(audit.buy_total(Decimal(20), q, stress)),
        }
        for s, q in [("A", 5), ("B", 2)]
    ]
    plan = {
        "reductions": [{"symbol": "C", "shares": 4}],
        "additions": entries,
        "cash_reserved_inr": sum(e["maximum_reserved_inr"] for e in entries),
    }
    case = {"action_states": {"A": True, "B": True}}

    def evening(data, *, profile):
        assert data is case and profile == "retention"
        return {"targets": ["A", "B"], "plan": plan}

    def morning(receipt, data, states, *, profile):
        assert receipt["plan"] is plan and profile == "retention"
        keep = [
            e for e in entries if e["symbol"] in states or change == "veto_difference"
        ]
        return {
            "additions": keep,
            "cash_reserved_inr": sum(e["maximum_reserved_inr"] for e in keep)
            + (change == "cash_difference"),
        }

    weights = ["B", "A"] if change == "target_difference" else ["A", "B"]
    result = (
        {"C": 3 if change == "sale_difference" else 4},
        {"A": (5, 20), "B": (2, 21 if change == "purchase_difference" else 20)},
    )
    assert (
        audit.compare(
            SimpleNamespace(evening=evening, morning=morning),
            case,
            "retention",
            weights,
            result,
            stress,
        )
        == change
    )
    assert len(case["action_states"]) == 2
