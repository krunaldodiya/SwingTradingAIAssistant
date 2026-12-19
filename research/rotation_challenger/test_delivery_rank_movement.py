from collections import Counter
from datetime import date, timedelta

import delivery_rank_movement as ranks
import pytest


def case(names, day="2016-01-01"):
    return {
        "session": day,
        "ranking": list(names),
        "shortlist": list(names),
        "symbols": {s: ["IN" + s * 10, "industry"] for s in names},
    }


def test_common_peers_only():
    before = ranks.snapshot(case("ABC"))
    after = ranks.snapshot(case("XACB"))
    assert ranks.direction(before, after) == {"A": 0, "B": -1, "C": 1}
    changed = case("XACB")
    changed["symbols"]["B"][0] = "IN" + "D" * 10
    assert ranks.direction(before, ranks.snapshot(changed)) == {"A": 0, "C": 0}
    changed["symbols"]["B"] = changed["symbols"]["X"]
    assert set(ranks.snapshot(changed)) == {"A", "C"}
    with pytest.raises(ValueError):
        ranks.snapshot(case("AAB"))


def test_calendar_anchor_and_no_future_ranking():
    days = [str(date(2015, 12, 12) + timedelta(days=i)) for i in range(22)]
    cases = [{"case": case("AB" if i < 20 else "BA", d)} for i, d in enumerate(days)]
    daily = [[d, 90 if i == 20 else 100] for i, d in enumerate(days)]
    flags = list(ranks.signals(cases, daily))
    assert flags[19][1]["A"][0] is None
    assert flags[20] == (True, {"B": (1, 1), "A": (-1, 2)})
    daily[21][1] = 1
    cases[21]["case"] = case("XYZ", days[21])
    assert list(ranks.signals(cases, daily))[:21] == flags[:21]
    daily[1][0] = days[0]
    with pytest.raises(ValueError):
        list(ranks.signals(cases, daily))


def obs(value, owned=True):
    return {
        "issuer": "i",
        "0": [owned, "measured" if value is not None else "above_limit", value, -3],
    }


def test_bands_and_incomplete():
    pos = {"A": (-1, 1), "B": (2, 5), "C": (1, 6), "D": (-2, 10), "E": (1, 11)}
    row = {s: obs(v) for s, v in zip(pos, [1, 4, 5, 4, 90], strict=True)}
    assert ranks.matched(row, pos, 0, True, Counter())[1] == 2
    row["E"] = obs(None)
    assert ranks.matched(row, pos, 0, True, Counter()) is None
    row["E"] = obs(None, False)
    assert ranks.matched(row, pos, 0, True, Counter())[1] == 2
    row["B"]["issuer"] = None
    assert ranks.matched(row, pos, 0, True, Counter())[1] == 1


def test_period_bounds():
    row = {"A": obs(1), "B": obs(3)}
    pair = {"A": (-1, 1), "B": (1, 2)}
    days = [(str(date(2020, 12, 31) + timedelta(days=i)), row) for i in range(23)]
    result = ranks.report(days, [(False, pair)] + [(True, pair)] * 21, 0, True)
    assert result["periods"]["decade"]["gap_pp"] == 2
    assert result["bands"]["below"] == [1, 2]
    assert result["bands"]["late"] == [1, 2]
    assert result["bands"]["early"] == result["bands"]["excluding_2021"] == [0, None]
    assert sum(n for n, _ in result["offsets"]) == 2
