from types import SimpleNamespace

import delivery_peer_concentration as audit
import pytest


def test_overnight_and_post_fill_counts_are_distinct():
    raw = {
        "A": SimpleNamespace(
            date_to_idx={1: 0}, bars=[SimpleNamespace(open=10, volume=10)]
        )
    }
    rows = [
        ({"A": ("A", 2, 18)}, [], {"A": 11}, raw, 1),
        (
            {"A": ("A", 1, 9)},
            [(1, "OPEN", "A", "SELL", 1, 10, 1, 5)],
            {"A": 11},
            raw,
            1,
        ),
    ]
    row = audit.exposure(rows)
    assert row["night_two"] == 3
    assert row["day_single"] == 2
    assert row["day_two"] == 0
    assert row["fees"] == -1
    audit.verify([row], [100, 104])
    result = audit.summarize([1], [100, 104], [row], 0, 1)
    assert result["day"]["single"]["bps_per_rupee_session"] == 1000
    assert result["night"]["single"]["bps_per_rupee_session"] is None


def test_unresolved_transfer_not_allocated_and_missing_cash_rejected():
    r = audit.exposure([({"B": ("A", 1, 10)}, [], {"B": 12}, {}, 1)])
    assert r["unresolved"] == 2
    assert r["night_single"] == 0
    audit.verify([r], [100, 102])
    with pytest.raises(ValueError, match="daily mismatch"):
        audit.verify([r], [100, 101])
