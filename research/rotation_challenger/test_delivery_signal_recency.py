import delivery_signal_recency as study


def test_recency_depends_only_on_prior_appearances():
    days = list(range(43))
    orders = {i: {"breadth": []} for i in days}
    for i in (0, 20, 41, 42):
        orders[i]["breadth"] = ["A"]
    rows = list(study.classify(orders, days))
    assert [r[-1] for r in rows] == [False, True, False]
    assert list(study.classify(orders, days[:42])) == rows[:-1]


def test_common_dates_only_and_equal_date_weight():
    result = study.paired(
        {
            1: {True: [1, 3], False: [-1]},
            2: {True: [-4], False: [0, 2]},
            3: {True: [100], False: []},
        }
    )
    assert result["dates"] == 2
    assert result["fresh"] == {"mean_pct": -1, "wins_pct": 50}
    assert result["repeat"] == {"mean_pct": 0, "wins_pct": 25}
    assert study.paired({}) == {"dates": 0}
