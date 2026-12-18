from delivery_downside_consistency import consistent


def test_majority_and_average_both_required():
    market = [-0.01] * 10 + [0.01] * 50

    def check(rs):
        return consistent(rs + [0.03] * 50, market)

    assert check([0.1] * 5 + [-0.02] * 5) is False
    assert check([0] * 6 + [-0.02] * 4) is True
    assert check([0] * 6 + [-0.04] * 4) is False
    assert check([0.1] * 5 + [-0.01] * 5) is False
    market[0] = None
    assert check([0] * 10) is None


def test_invalid_or_short_history():
    assert consistent([0.01] * 59, [-0.01] * 59) is None
    assert consistent([float("nan")] * 60, [-0.01] * 60) is None
