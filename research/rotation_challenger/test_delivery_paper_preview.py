import pytest
from delivery_paper_preview import preview


@pytest.mark.parametrize("stress", [0, 25])
def test_no_sale_proceeds_and_fees(stress):
    args = (
        ["B", "C"],
        {"B": "one", "C": "one"},
        {"A": 100.0, "B": 20.0, "C": 100.0},
        {"A": 5},
    )
    row = preview(*args, 21, 100, extra_bps=stress)
    assert row["shadow_only"] and not row["additions"]
    assert row["sale_proceeds_reserved_inr"] == row["cash_reserved_inr"] == 0
    row = preview(*args, 30, 100, extra_bps=stress)
    assert [x["symbol"] for x in row["additions"]] == ["B"]
    assert 21 < row["cash_reserved_inr"] < 21.3
    assert row["cash_reserved_inr"] + row[
        "cash_after_reservation_inr"
    ] == pytest.approx(30)


def test_unresolved_fraction():
    with pytest.raises(ValueError, match="holding"):
        preview([], {}, {"A": 100}, {"A": 0.5}, 30, 100)
