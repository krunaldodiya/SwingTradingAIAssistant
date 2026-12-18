from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from delivery_classification_audit import IST, labels, record


def test_prior_month_never_confers_publication_or_rolls_across_gap():
    source = ({}, {}, {date(2020, 12, 1): {"id": ("Energy", 1)}}, None)
    assert labels("id", date(2021, 1, 1), source) == (None, None, "Energy", "has_month")
    assert labels("other", date(2021, 1, 1), source)[2] is None
    assert labels("id", date(2021, 2, 1), source) == (None, None, None, "no_month")


def test_exact_cutoff_and_future_effective_label_are_excluded():
    d = date(2021, 3, 5)
    close = datetime(2021, 3, 5, 15, 30, tzinfo=IST)
    earlier = close - timedelta(seconds=1)
    source = (
        {"a": [(close, "New"), (earlier, "Old")]},
        {"a": [(earlier, d + timedelta(days=1), d + timedelta(days=3), "New")]},
        {},
        None,
    )
    assert labels("a", d, source)[:2] == (None, "Old")
    assert labels("a", d + timedelta(days=1), source)[:2] == ("New", "New")


def test_conflicts_keep_diagnostics_out_of_verified_count():
    d = date(2025, 1, 1)
    seen = datetime(2024, 1, 1, tzinfo=IST)
    source = ({"a": [(seen, "A")]}, {"a": [(seen, d, d, "B")]}, {}, None)
    rows = defaultdict(Counter)
    record(rows, "top20", d, "a", "Unclassified", source)
    assert rows["top20/all/unknown"]["conflict"] == 1
    assert not rows["top20/2025/unknown"]["effective"]
