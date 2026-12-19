import json
from pathlib import Path

import delivery_switch_funding as study
import pytest
from delivery_switch_funding import audit, classify, funding


def plan():
    return {
        "sells": {"A"},
        "eligible": {"A"},
        "veto": set(),
        "change": 0,
        "event": {
            "sleeve": "0",
            "held": {"A", "B"},
            "requested": {"B": 2, "C": 1},
            "reserved": {"B": 2},
        },
    }


def test_funding_excludes_additions():
    event = plan()["event"]
    assert funding(event) == ("none_funded", set())
    event["reserved"]["C"] = 1
    assert funding(event) == ("fully_funded", {"C"})
    event["requested"]["C"] = 2
    assert funding(event) == ("part_funded", {"C"})
    event["requested"].pop("C")
    assert funding(event) == ("none_requested", set())


def test_never_include_mandatory_sells_or_lower_target():
    p = plan()
    assert classify("announced_exit", "A", p) == "announced_exit"
    assert classify("retained_trim", "A", p) == "retained_trim"
    assert classify("basket_removal", "A", p) == "eligible_removal"
    p["change"] = -0.1
    assert classify("basket_removal", "A", p) == "first_or_lower_target"
    p["veto"].add("A")
    assert classify("basket_removal", "A", p) == "event"


def test_same_allocation_only_and_matching_reason():
    rows = [
        (2, "OPEN", "A", "SELL", 1, 100, 1, "0"),
        (2, "OPEN", "B", "BUY", 2, 50, 1, "0"),
        (2, "OPEN", "A", "SELL", 1, 100, 1, "5"),
    ]
    reasons = [
        (2, "A", "SELL", 1, 100, "basket_removal"),
        (2, "B", "BUY", 2, 50, "retained_add"),
        (2, "A", "SELL", 1, 100, "basket_removal"),
    ]
    args = [1, 2], {1: plan(), 2: plan()}, rows
    result = audit(*args, reasons)
    assert result["sales"] == {"eligible_removal": 1, "outside_review": 1}
    group = result["eligible_by_funding"]["none_funded"]
    assert group["dates_without_new_fill"] == 1
    assert group["dates_without_any_buy"] == 0
    assert group["proceeds_inr"] == 99
    with pytest.raises(ValueError):
        audit(*args, reasons[::-1][1:] + reasons[:1])


def test_reservation_without_fill_differs_from_a_cash_shortfall():
    p = plan()
    p["event"]["reserved"]["C"] = 1
    rows = [(2, "OPEN", "A", "SELL", 1, 100, 1, "0")]
    reasons = [(2, "A", "SELL", 1, 100, "basket_removal")]
    data = audit([1, 2], {1: p, 2: plan()}, rows, reasons)
    assert data["eligible_by_funding"]["fully_funded"]["dates_without_new_fill"] == 1
    assert "none_funded" not in data["eligible_by_funding"]
    p["event"]["reserved"].pop("C")
    rows.append((2, "OPEN", "C", "BUY", 1, 50, 1, "0"))
    reasons.append((2, "C", "BUY", 1, 50, "sleeve_entry"))
    with pytest.raises(ValueError, match="unexpected entry"):
        audit([1, 2], {1: p, 2: plan()}, rows, reasons)


def test_rank_and_review_filters_are_both_required():
    p = plan()
    p["eligible"].clear()
    assert classify("basket_removal", "A", p) == "outside_top_twenty"
    p["sells"].clear()
    assert classify("basket_removal", "A", p) == "outside_review"


def test_receipt_and_classification_totals():
    doc = json.loads(study.OUTPUT.read_bytes())
    assert study.checksum(Path(study.__file__)) == doc["runner"]
    assert doc["reference"] == study.REF
    for row in doc["results"]:
        groups = row["eligible_by_funding"]
        assert (
            sum(g["sales"] for g in groups.values()) == row["sales"]["eligible_removal"]
        )
        for g in groups.values():
            assert (
                0
                <= g["dates_without_any_buy"]
                <= g["dates_without_new_fill"]
                <= g["dates"]
                <= g["sales"]
            )
        assert (
            groups["none_funded"]["dates"]
            == groups["none_funded"]["dates_without_new_fill"]
        )
