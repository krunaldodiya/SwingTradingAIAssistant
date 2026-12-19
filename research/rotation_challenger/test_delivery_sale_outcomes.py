import delivery_sale_outcomes as study
import pytest


def row(book, orders, changes=None, moves=None):
    return {
        "book": book,
        "orders": orders,
        "actions": changes or {},
        "transfers": moves or {},
    }


def test_split_partial_transfer_then_exit():
    one = row([["0", "S", "I", 10, 101]], [["0", "S", "I", 10, 100, 10]])
    two = row(
        [["0", "N", "I", 15, 52]], [["0", "S", "I", -5, 80, 1]], {"S": 2}, {"S": "N"}
    )
    three = row([], [["0", "N", "I", -15, 40, 2]])
    ledger = study.history([one, two, three])
    assert ledger[1][0] == ("nonwinner", "trim")
    assert ledger[2][0] == ("winner", "full")
    two["book"][0][3] = 14
    with pytest.raises(ValueError, match="shares"):
        study.history([one, two])


def test_exit_when_other_security_remains():
    one = row(
        [["0", "X", "I", 1, 12], ["5", "Y", "I", 1, 14]],
        [["0", "X", "I", 1, 10, 1], ["5", "Y", "I", 1, 10, 1]],
    )
    two = row(
        [["5", "Y", "I", 1, 14], ["5", "Z", "I", 2, 3]],
        [["0", "X", "I", -1, 4, 1], ["5", "Z", "I", 2, 3, 1]],
    )
    assert study.history([one, two])[1] == [
        ("winner", "held_elsewhere"),
        ("buy", "addition"),
    ]


def test_fee_sides_and_equal_weight():
    result = study.compare([(2, 100, 1, 110)], [(4, 100, 2, 110)], 0)
    assert result["gross"] == pytest.approx(0)
    assert result["switch"] == pytest.approx(result["incoming"] - 0.5)
    assert result["net"] == pytest.approx(result["keep"] - result["switch"])


def test_same_allocation_complete_basket_only():
    counts = study.defaultdict(study.Counter)
    sale = (2, 100, 1, 110)
    sales = {("0", "winner"): [sale], ("5", "winner"): [sale]}
    assert study.matched(sales, {"5": [sale, None], "10": [sale]}, 0, counts) == {}
    assert counts["winner"] == {"sales": 2, "without_incoming": 1, "incomplete": 1}


def test_past_membership_and_incoming_filter():
    counts = study.defaultdict(study.Counter)
    orders = [["0", "X", "I", -1, 100, 1], ["0", "Y", "J", 1, 50, 1]]
    sales, buys = study.bucket(
        row([], orders),
        [("winner", "full"), ("buy", "addition")],
        [("measured", 110), ("measured", 51)],
        ["X"],
        counts,
    )
    assert ("0", "winner_top20") in sales
    assert not buys


def test_single_sale_sensitivity_requires_one_sale_and_one_incoming():
    counts = study.defaultdict(study.Counter)
    leg = (1, 100, 1, 110)
    sales = {("0", "winner"): [leg], ("0", "winner_trim"): [leg]}
    assert "winner_single" in study.matched(sales, {"0": [leg]}, 0, counts)
    assert "winner_single" not in study.matched(sales, {"0": [leg, leg]}, 0, counts)
    sales["0", "nonwinner"] = [leg]
    assert "winner_single" not in study.matched(sales, {"0": [leg]}, 0, counts)


def test_rule_requires_combined_progress():
    windows = {k: {"net": 1, "wins": 1} for k in ["decade", "2016-2020", "2021-2025"]}
    assert study.eligible(windows)
    windows["2021-2025"]["wins"] = -0.1
    assert not study.eligible(windows)
    assert not study.eligible({})


def test_value_weighting_tracks_actual_leg_sizes():
    sales = [(1, 100, 0, 110), (9, 100, 0, 90)]
    incoming = [(10, 100, 0, 100)]
    result = study.compare(sales, incoming, 0)
    assert result["gross"] == pytest.approx(0)
    assert result["weighted_gross"] == pytest.approx(-8)
    paid = 110 * study.charge(110, 1, "SELL", 0) + 810 * study.charge(90, 9, "SELL", 0)
    saved = 1000 * study.charge(100, 10, "SELL", 0)
    assert result["weighted_net"] == pytest.approx((-80 - paid + saved) / 10)


def test_reconcile_realized_and_unrealized_independently():
    one = row([["0", "S", "I", 10, 101]], [["0", "S", "I", 10, 100, 10]])
    two = row([["0", "S", "I", 15, 52]], [["0", "S", "I", -5, 80, 1]], {"S": 2})
    one["nav"] = 1000000
    two["nav"] = 1000000 + 400 - 1 + 780 - 1010
    assert study.verify_nav([one, two]) == 2
    two["nav"] += 0.02
    with pytest.raises(ValueError, match="balance"):
        study.verify_nav([one, two])


def test_outside_single_and_gross_win():
    sales = {
        ("0", "winner"): [(2, 100, 1, 101)],
        ("0", "winner_outside"): [(2, 100, 1, 101)],
    }
    rows = study.matched(
        sales, {"0": [(2, 100, 1, 100)]}, 0, study.defaultdict(study.Counter)
    )
    assert rows["winner_outside_single"]["gross_wins"] == 100
