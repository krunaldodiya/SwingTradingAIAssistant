import pytest
from delivery_exit_streaks import analyze, pair, signals


def sample():
    return {
        "daily": [[f"2025-01-{i + 1:02}", 100, 0, 0, "bear"] for i in range(20)],
        "trips": [
            {"exit": f"2025-01-{i:02}", "net_pnl": x}
            for i, x in [(1, -2), (1, 1), (4, -1), (12, -1), (13, 0), (14, -2)]
        ],
    }


def test_net_and_gap():
    a = sample()
    assert [e[2] for e in signals(a)] == [1, 2, 3, 0, 1]
    a["trips"].reverse()
    assert [e[2] for e in signals(a)] == [1, 2, 3, 0, 1]
    a["trips"].append({"exit": "2026-01-01", "net_pnl": 0})
    with pytest.raises(ValueError):
        signals(a)


def test_causal_matching():
    assert pair(
        [
            (0, "a", 1),
            (2, "a", 2),
            (3, "b", 1),
            (5, "a", 1),
            (11, "a", 3),
            (12, "a", 3),
            (13, "a", 3),
        ]
    ) == [(11, 2), (12, 5), (13, 0)]
    assert pair([(0, "a", 1), (253, "a", 3)]) == []
    assert pair([(0, "a", 1), (9, "a", 3), (12, "a", 1), (20, "a", 3)], True) == [
        (9, 0)
    ]


def test_horizon():
    a = sample()
    a["daily"][11][1] = 50
    a["daily"][17][1] = 110
    assert analyze(a, 2025, 2025)["matched"]["gap_pp"] == pytest.approx(10)
    a["daily"][17][0] = "2026-01-01"
    a["daily"] = a["daily"][:18]
    assert analyze(a, 2025, 2025)["eligible_third"] == 0
