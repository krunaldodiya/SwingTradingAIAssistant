from delivery_reentry import gaps


def test_complete_and_censored():
    days = list(range(8))
    held = {d: (set("AB") if d in (0, 2, 3, 4, 5, 7) else set(), False) for d in days}
    fills = [
        (d, None, s, side)
        for d, side in [(1, "SELL"), (2, "BUY"), (6, "SELL"), (7, "BUY")]
        for s in "AB"
    ]
    r = gaps(days, held, fills, lambda d, s: s)
    assert r["exits"] == r["within_1"] == 4
    assert r["eligible_5"] == r["fast_complete_5"] == 2
    held[2] = (set("AB"), True)
    assert gaps(days, held, fills, lambda d, s: s)["interrupted"] == 2
