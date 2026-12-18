from types import SimpleNamespace

import delivery_peer_overnight as audit
import pytest


def test_distinguish_cross_sleeve_from_exclusive_stock():
    left = {("2024-04-02", "A", 0): (1, 10), ("2024-04-02", "B", 0): (2, 10)}
    right = {("2024-04-02", "A", 5): (3, 30), ("2024-04-02", "C", 0): (-1, 5)}
    sleeves = audit.split(left, right, -1)
    assert sleeves["components"]["trial_only_pp"] == 2
    combined = audit.split(audit.combine(left), audit.combine(right), -1)
    assert combined["components"]["shared_pp"] == 2
    assert combined["components"]["trial_only_pp"] == -1
    assert combined["components"]["control_only_pp"] == -2
    assert combined["year_pp"] == {"2024": -1}


def test_unavailable_open_and_transfer_excluded():
    rows = {}
    raw = {
        "A": SimpleNamespace(
            date_to_idx={1: 0}, bars=[SimpleNamespace(open=11, volume=5)]
        ),
        "B": SimpleNamespace(date_to_idx={}),
    }
    audit.record(
        rows, {"A": ("A", 2, 20), "B": ("B", 1, 10), "D": ("C", 1, 2)}, raw, 1, 5, 0.5
    )
    assert rows == {(1, "A", 5): (1, 10)}


def test_return_and_total_mismatch_rejected():
    left = {(1, "A"): (1, 10)}
    with pytest.raises(ValueError, match="mismatched"):
        audit.split(left, {(1, "A"): (2, 10)}, 1)
    with pytest.raises(ValueError, match="gap mismatch"):
        audit.split(left, {}, 1)
