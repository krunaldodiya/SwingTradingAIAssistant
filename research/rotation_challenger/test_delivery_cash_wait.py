import json
from pathlib import Path

import delivery_cash_wait as wait
import pytest
from delivery_cash_wait import PHASES, measure


def test_release_only_after_next_own_open():
    terminal = {k: {"cash_inr": 100} for k in PHASES}
    fills = [
        (1, "OPEN", "X", "BUY", 1, 50, 0, "0"),
        (2, "OPEN", "X", "SELL", 1, 50, 0, "0"),
    ]
    result = measure(range(6), [400] * 7, fills, terminal)
    assert result["sale_wait_over_five"] == 3
    row = result["mean_pct"]
    assert row["sales_today"] == pytest.approx(12.5 / 6)
    assert row["earlier_sales_waiting"] == pytest.approx(25 / 6)
    assert row["initial"] == pytest.approx(250 / 6)
    assert sum(row.values()) == pytest.approx(2 * row["cash"])


def test_sale_cannot_fund_same_open():
    terminal = {k: {"cash_inr": 100} for k in PHASES}
    fills = [
        (1, "OPEN", "X", "SELL", 1, 125, 0, "0"),
        (1, "OPEN", "Y", "BUY", 1, 125, 0, "0"),
    ]
    with pytest.raises(ValueError, match="funding"):
        measure(range(2), [400] * 3, fills, terminal)


def test_cash_wait_receipts_reconcile():
    doc = json.loads(wait.OUTPUT.read_bytes())
    assert doc["runner"] == wait.base.audit.checksum(Path(wait.__file__))
    assert doc["source"] == wait.base.audit.checksum(wait.base.OUTPUT) == wait.SOURCE
    expected = {
        (arm["extra"], key): 100 - arm[use]["mean"]
        for arm in json.loads(wait.base.OUTPUT.read_bytes())["results"]
        for key, use in [("baseline", "baseline_use"), ("full", "trial_use")]
    }
    for row in doc["rows"]:
        parts = row["mean_pct"].copy()
        cash = parts.pop("cash")
        assert row["sessions"] == 2961
        assert 0 < row["sale_wait_over_five"] < row["sessions"]
        assert min(parts.values()) >= 0
        assert sum(parts.values()) == pytest.approx(cash, abs=1e-8)
        assert cash == pytest.approx(expected.pop((row["extra"], row["arm"])), abs=1e-8)
    assert not expected
