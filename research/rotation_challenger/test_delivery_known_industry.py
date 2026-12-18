from collections import Counter

import pytest
from delivery_known_industry import admit, has_unknown, known


@pytest.mark.parametrize(
    "label", [None, "", " ", "Unclassified", " UNCLASSIFIED ", "Unknown"]
)
def test_placeholder_cannot_authorize_entry(label):
    assert not known(label)
    assert has_unknown([{"book": {"A": 10}}], {"A": label})


def test_ignore_unclassified_without_redistributing():
    counts = Counter()
    orders = {"A": (5, 110), "B": (3, 50), "C": (2, 99)}
    assert admit(orders, {"A": "Unclassified", "B": "Power"}, counts) == {"B": (3, 50)}
    assert counts == {"unknown_removed": 2, "unknown_dates": 1}
    assert len(orders) == 3
