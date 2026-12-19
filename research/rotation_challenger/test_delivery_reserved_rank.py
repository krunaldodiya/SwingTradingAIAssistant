from collections import defaultdict
from datetime import date, timedelta

import delivery_reserved_rank as audit
import pytest


def fixture():
    row = {
        "case": {
            "symbols": dict.fromkeys("ABCDE"),
            "shortlist": list("ABCD"),
            "extra_bps": 0,
            "holdings": {"A": 1},
            "pending_cash": 0,
            "cash": 10000,
        },
        "buys": [(s, (1, 100)) for s in "ABCDE"],
        "sales": [],
        "stress": "0",
    }
    obs = {
        s: {"0": [owned, "measured", i - 1, -5], "issuer": s}
        for i, (s, owned) in enumerate(
            zip("ABCD", [True, True, None, False], strict=True)
        )
    }
    return row, obs


def test_reservation_ownership():
    row, obs = fixture()
    assert [k for k, _ in audit.classify(row, obs, 0).values()] == [
        "same",
        "elsewhere",
        "unknown",
        "new",
        "outside",
    ]
    row["case"]["pending_cash"] = 9999
    with pytest.raises(ValueError, match="overcommitted"):
        audit.classify(row, obs, 0)
    row["case"]["pending_cash"] = 0
    obs["A"]["0"][0] = False
    with pytest.raises(ValueError, match="ownership"):
        audit.classify(row, obs, 0)


@pytest.mark.parametrize("qty", [0, True, 1.1, -1])
def test_bad_quantity(qty):
    row, obs = fixture()
    row["buys"][0] = ("A", (qty, 100))
    with pytest.raises(ValueError, match="reservation"):
        audit.classify(row, obs, 0)


def test_weighting_and_incomplete():
    _, obs = fixture()
    obs.pop("D")
    obs["C"]["0"][0] = True
    pos = {"A": (-1, 1), "B": (1, 2), "C": (1, 6)}
    weights = {"A": ("", 2), "B": ("", 1), "C": ("", 3)}
    val = audit.weighted(obs, pos, 0, weights)
    assert val == ((-1, 0), (0.75, 75), 1)
    assert audit.summary([val, ((0, 0), (0, 0), None)])["gap_pp"] == 0.875
    data = [(str(date(2021, 1, 1) + timedelta(days=i)), obs) for i in range(22)]
    groups = defaultdict(list)
    audit.accumulate(groups, data, 0, obs, pos, 0, weights, True)
    assert groups["below"] == [val] and not groups["excluding_2021"]
    obs["A"]["0"] = [True, "missing_quote", None, None]
    audit.accumulate(groups, data, 0, obs, pos, 0, weights, True)
    assert groups["decade"] == [val]
