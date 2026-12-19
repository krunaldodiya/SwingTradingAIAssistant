import delivery_monthly_identity as study
import pytest

A, B = "INE002A01018", "INE009A01021"


def test_separate_candidate_and_carry_mismatches():
    signal = {"day": "2020-01-31", "pool": ["X", B], "native": ["X"]}
    row = {
        "date": signal["day"],
        "nav": 100,
        "book": [
            ["0", "X", "issuer", 2, 10],
            ["5", B, "other", 1, 10],
            ["10", B, "other", 2, 10],
        ],
    }
    data = study.inspect(signal, {"base": row}, {"X": (A,)}, {A})
    assert data["pool_missing"] == 1 and data["picks_missing"] == 0
    assert data["accounts"]["base"] == {
        "held": 2,
        "unmatched": 1,
        "unmatched_in_picks": 0,
        "unmatched_nav_pct": 30,
    }
    assert study.review(row, {"X": (A,)}, {A}, {B})["unmatched_in_picks"] == 1
    with pytest.raises(ValueError, match="misaligned"):
        study.inspect(dict(signal, day="2020-02-01"), {"base": row}, {"X": (A,)}, {A})


def test_empty_book_and_impossible_values():
    assert study.review({"nav": 100, "book": []}, {}, set(), set())["held"] == 0
    for price in (float("nan"), -1, 101):
        with pytest.raises(ValueError):
            study.review(
                {"nav": 100, "book": [["0", A, "issuer", 1, price]]}, {}, {A}, set()
            )


def test_reject_unresolved_or_aliased_securities():
    for pool in ([A, "X"], ["unknown"]):
        with pytest.raises(ValueError, match="unbound"):
            study.inspect({"pool": pool, "native": [A]}, {}, {"X": (A,)}, {A})
