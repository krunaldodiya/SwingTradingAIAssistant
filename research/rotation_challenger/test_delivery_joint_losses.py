import delivery_joint_losses as study
import pytest


def test_merge_allocations_before_counting_losses():
    lots = [("a", 10, 12), ("a", 20, 16), ("b", 30, 32), ("c", 30, 33)]
    assert study.warning(lots) == (True, 90)
    assert study.warning([*lots, ("c", 10, 10)]) == (True, 100)
    assert study.warning([("a", 90, 70), ("b", 5, 6), ("c", 5, 7)]) == (False, 100)
    assert study.warning([("a", 1, 2)]) == (None, 1)
    with pytest.raises(ValueError):
        study.warning([("", 1, 2)])


def test_warning_is_close_known():
    rows = [
        {
            "date": "2022-01-03",
            "orders": [["0", s, s, 10, 100, 1] for s in "ABC"],
            "actions": {},
            "transfers": {},
            "book": [["0", s, s, 10, 100] for s in "ABC"],
            "nav": 999997,
        },
        {
            "date": "2022-01-04",
            "orders": [],
            "actions": {"A": 2},
            "transfers": {},
            "book": [
                ["0", "A", "A", 20, 60],
                ["0", "B", "B", 10, 100],
                ["0", "C", "C", 10, 100],
            ],
            "nav": 1000197,
        },
    ]
    labels = dict.fromkeys([r["date"] for r in rows], "bear")
    a = study.events(rows, labels)
    assert a[0]["trigger"] and not a[1]["flag"]
    assert study.events(rows[:1], labels)[0] == a[0]


def test_matching_only_earlier_known_outcomes():
    events = [
        {
            "flag": False,
            "regime": "bear",
            "exposure": 0.69,
            "dd": 0.05,
            "trigger": False,
        }
        for _ in range(12)
    ]
    events[-1].update(flag=True, trigger=True)
    events[4]["regime"] = "rally"
    events[3]["exposure"] = 0.95
    events[2]["dd"] = 0.18
    assert study.match(events, range(12), 5) == [(11, 1)]
    assert study.match(events, range(2, 12), 5) == []


def test_skip_first_session_and_measure_path():
    r = study.follow([100, 80, 72, 84], 0, 2)
    assert r["net"] == pytest.approx(5)
    assert r["worst"] == pytest.approx(-10)
    with pytest.raises(ValueError):
        study.follow([100, 80, 72], 0, 2)


def test_first_crossing_only_and_no_same_day_credit():
    nav = [100, 100, 94, 90, 96, 100, 100, 100, 94, 95]
    records = [{"trigger": i in (0, 7)} for i in range(len(nav))]
    result = study.coverage(records, nav, 0, len(nav), 3)
    assert result["episodes"] == 2
    assert result["warned"] == 1
    assert result["signals"] == 1
    assert result["hits"] == 1


def test_overlapping_warnings_share_one_credited_episode():
    nav = [100] * 6 + [94, 90, 100, 100, 100, 100]
    records = [{"trigger": i in (0, 2, 4)} for i in range(len(nav))]
    result = study.coverage(records, nav, 0, len(nav), 5)
    assert result["episodes"] == 1
    assert result["hits"] == 3
    assert result["warned"] == 1
