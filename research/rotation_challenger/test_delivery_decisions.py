import delivery_paper_preview as shadow
import pytest
from delivery_decisions import classify, project
from test_delivery_paper_preview import sealed_case


def test_allocation_directions():
    book = {"A": 3, "B": 2, "C": 4, "D": 9, "F": 5, "G": 2}
    states = dict.fromkeys("ABCDEF", "ACTION_COVERAGE_VERIFIED")
    rows = classify(
        book, {"E": 2, "C": 3}, {"B": 1, "A": 3, "G": 1}, {"F": 10}, states, set("BCDE")
    )
    assert [(r["action"], r["share_delta"]) for r in rows] == [
        ("EXIT", -3),
        ("TRIM", -1),
        ("ADD", 3),
        ("HOLD", 0),
        ("BUY", 2),
        ("VALUATION_ONLY", None),
        ("BLOCKED", None),
    ]


@pytest.mark.parametrize(
    ("buys", "sells", "marks"),
    [
        ({"A": 1}, {"A": 1}, {}),
        ({}, {"A": 3}, {}),
        ({}, {"B": 1}, {}),
        ({}, {"A": 1}, {"A": 4}),
    ],
)
def test_invalid(buys, sells, marks):
    with pytest.raises(ValueError):
        classify({"A": 2}, buys, sells, marks, {}, set())


def test_replay_rejects_changed_portfolio():
    case = sealed_case()
    receipt = shadow.evening(case, profile=shadow.RETENTION)
    result = project(shadow, receipt, case, {}, profile=shadow.RETENTION)
    assert not result["additions"]
    assert all(r["action"] == "BLOCKED" for r in result["decisions"])
    with pytest.raises(ValueError):
        project(
            shadow,
            receipt,
            {**case, "cash": case["cash"] - 1},
            {},
            profile=shadow.RETENTION,
        )
