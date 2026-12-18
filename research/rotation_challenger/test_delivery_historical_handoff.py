from collections import Counter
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


@pytest.mark.parametrize(
    "status", ["matched", "purchase_difference", "sale_difference"]
)
def test_valuation_only_holdings_never_count_as_parity(status):

    counts = Counter()
    assert (
        audit.reconcile(
            status, {"A": 2, "B": 4}, {"A": 2}, {"A": 30}, 150, 10, ({}, {}), counts, {}
        )
        == "blocked_incomplete_book"
    )
    assert counts == {"incomplete_" + status: 1}


def test_account_reconciliation_requires_complete_equity():
    with pytest.raises(ValueError, match="equity"):
        audit.reconcile(
            "matched", {"A": 2}, {"A": 2}, {"A": 30}, 150, 10, ({}, {}), {}, {}
        )
    with pytest.raises(ValueError, match="changed quoted"):
        audit.reconcile("matched", {"A": 2}, {}, {"A": 30}, 70, 10, ({}, {}), {}, {})


def test_verified_full_book_replay_receipt():
    report = audit.json.loads(
        (audit.HERE / "delivery_historical_handoff_v3.json").read_bytes()
    )
    assert report["hypothetical_clear_actions"] is True
    assert report["source"] == audit.checksum(
        audit.HERE / "delivery_bear_hold_capacity_v2.json"
    )
    assert report["runner"] == audit.checksum(
        audit.HERE / "delivery_historical_handoff.py"
    )
    assert report["main_preview"] == audit.checksum(
        audit.HERE / "delivery_paper_preview.py"
    )
    assert sorted((row["cohort"], row["extra"]) for row in report["accounts"]) == [
        (arm, extra) for arm in ("bear_hold", "original") for extra in (0, 25)
    ]
    for account in report["accounts"]:
        assert account["reviews"] == 2961
        assert account["results"] == {"matched": 2960, "terminal": 1}
        cases = account["matched_cases"]
        assert cases["marked_matches"] == cases["marked_reviews"] == 521
        assert cases["with_holdings"] == 2956
        assert 0 < cases["cash_constrained"] <= cases["with_veto_test"] <= 2960
