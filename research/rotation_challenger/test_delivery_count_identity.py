from collections import Counter

import pytest
from delivery_count_identity import classify


def test_distinguishes_security_from_issuer():
    state = [{"book": {"A": 1, "B": 0}}]
    ids = {"A": 1, "B": 1, "C": 2}
    counts = Counter()
    assert list(
        classify(state, ids.get, {"A": "x", "B": "y"}, {"B": 1, "C": 1}, {}, counts)
    ) == [("B", ["A"])]
    assert counts == {"new": 1, "other_security_industry_differs": 1}


@pytest.mark.parametrize("name", ["A", "B"])
def test_same_industry_veto_is_inconsistent(name):
    with pytest.raises(ValueError, match="same industry"):
        list(
            classify(
                [{"book": {"A": 2}}],
                lambda _: 1,
                {"A": "x", "B": "x"},
                {name: 1},
                {},
                Counter(),
            )
        )
