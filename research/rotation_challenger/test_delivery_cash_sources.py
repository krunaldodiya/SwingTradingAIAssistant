import json
from math import fsum

import delivery_cash_sources as study
import pytest
from delivery_cash_sources import audit, split


def test_no_targets_are_distinct_from_defensive_cash():
    assert split(100, 100, 0, 0, 0, True)["no_target"] == 100
    row = split(90, 100, 0.6, 30, 25, False)
    assert row["target_cash"] == 40
    assert row["other_free"] == 20
    assert row["limit_release"] == 5
    assert row["cash"] == sum(v for k, v in row.items() if k != "cash")


def test_reservations_take_precedence_over_target():
    assert split(60, 100, 0.5, 40, 38, False)["target_cash"] == 20


@pytest.mark.parametrize(
    "cash,equity,w,reserved,spent",
    [(10, 10, 1, 11, 9), (10, 10, 1, 9, 10), (10, 0, 1, 8, 8), (10, 10, 1.2, 9, 9)],
)
def test_invalid(cash, equity, w, reserved, spent):
    with pytest.raises(ValueError, match="budget"):
        split(cash, equity, w, reserved, spent, False)


def test_next_session_and_unfilled_cash():
    days = [1, 4, 5]
    schedule = {1: 0, 4: 5, 5: 10}
    records = dict.fromkeys(days, ("bear", 100, 100, 1, 50, False, True))
    fills = [
        (4, "OPEN", "A", "BUY", 2, 20, 1, "0"),
        (4, "OPEN", "B", "SELL", 2, 20, 1, "0"),
    ]
    row = audit(days, schedule, records, fills)["all"]
    assert row["reviews"] == 2
    assert row["spent_pct"] == 20.5
    assert row["no_fill_days"] == 1
    assert row["limit_release_pct"] == 29.5
    with pytest.raises(ValueError, match="unmatched"):
        audit(days, {**schedule, 1: 10}, records, fills)
    with pytest.raises(ValueError, match="coverage"):
        audit(days, schedule, {}, fills)


def test_saved_cash_reconciles_every_regime():

    report = json.loads(study.OUTPUT.read_bytes())
    assert report["source"] == study.checksum(study.study.OUTPUT) == study.REFERENCE
    assert report["runner"] == study.checksum(study.HERE / "delivery_cash_sources.py")
    baseline = json.loads(study.study.OUTPUT.read_bytes())
    accounts = report["accounts"]
    assert len(accounts) == 4
    assert {(a["cohort"], a["extra"]) for a in accounts} == {
        (c, e) for c in ("original", "bear_hold") for e in (0, 25)
    }
    for account in accounts:
        groups = account["groups"]
        total = groups["all"]
        assert total["reviews"] == baseline["sessions"] - 1
        assert set(groups) == {"all", "rally", "sideways", "bear"}
        for row in groups.values():
            assert row["reserved_days"] == row["buy_days"] + row["no_fill_days"]
            assert row["cash_pct"] == pytest.approx(
                fsum(
                    row[k + "_pct"]
                    for k in (
                        "spent",
                        "target_cash",
                        "limit_release",
                        "no_target",
                        "other_free",
                    )
                ),
                abs=1e-8,
            )
        for k, v in total.items():
            assert v == pytest.approx(
                fsum(
                    r[k]
                    * (r["reviews"] / total["reviews"] if k.endswith("_pct") else 1)
                    for name, r in groups.items()
                    if name != "all"
                ),
                abs=1e-8,
            )
