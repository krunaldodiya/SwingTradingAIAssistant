from collections import Counter
from types import SimpleNamespace

from delivery_missing_control import audit, cause


def test_unknown_held_blocks_other_issuers_but_not_same_identity():
    counts = Counter()
    ids = {"A": 1, "B": 1, "C": 2, "D": 3}
    reasons = {
        "A": "absent_today",
        "B": "measurable",
        "C": "measurable",
        "D": "constant",
    }
    assert audit({"B": 1, "C": 2, "D": 3}, {"A"}, ids.get, reasons, counts) == {"B": 1}
    assert (
        counts["held_only"] == counts["both"] == counts["held_days_absent_today"] == 1
    )
    assert counts["unknown"] == 2
    assert counts["affected_days"] == 1 and not counts["fully_blocked_days"]


def test_unknown_candidate_does_not_block_others():
    counts = Counter()
    assert audit(
        {"B": 1, "C": 2}, set(), str, {"B": "missing", "C": "measurable"}, counts
    ) == {"C": 2}
    assert counts["candidate_only"] == counts["candidate_missing"] == 1


def test_point_in_time_absent_today_differs_from_gap():
    series = {"A": SimpleNamespace(date_to_idx={60: 59})}
    assert cause("A", str, series, range(61), set()) == "missing"
    assert cause("A", str, series, range(1, 62), set()) == "absent_today"
    assert cause("A", str, series, range(61), {"A"}) == "uncertain"
    assert cause("A", lambda _: None, series, range(61), set()) == "issuer"
