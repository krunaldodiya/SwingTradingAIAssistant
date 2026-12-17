from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import delivery_costs
import precommitted
import pytest
from delivery_small_add_study import MinAddExecution, audit_skipped, filter_small_adds


def test_threshold_uses_funded_limit_notional_and_never_filters_a_new_sleeve_entry():
    orders = {
        "SMALL": (99, 100.0),
        "EXACT": (100, 100.0),
        "ABOVE": (101, 100.0),
        "NEW": (1, 100.0),
    }
    book = {"SMALL": 1, "EXACT": 1, "ABOVE": 1, "NEW": 0}
    kept, skipped = filter_small_adds(book, orders)
    assert list(kept) == ["EXACT", "ABOVE", "NEW"]
    assert skipped == {"SMALL": (99, 100.0)}
    assert list(orders) == ["SMALL", "EXACT", "ABOVE", "NEW"]


@pytest.mark.parametrize("stress", [0, 25])
def test_filter_does_not_refund_skipped_cash_to_later_buys_or_change_sells(stress):
    def native(_book, _cash, _weights, _closes, _equity, _fee, _limit, **kwargs):
        kwargs["requested"].update({"ADD": (80, 100.0), "LATER": (100, 100.0)})
        return {"TRIM": 2}, {}

    kwargs = {"whole_shares": True, "reserve_by_rank": True}
    inputs = (
        {"TRIM": 5, "ADD": 1},
        10_000,
        {"ADD": 0.1, "LATER": 0.1},
        {"ADD": 99, "LATER": 99, "TRIM": 100},
        25_000,
        0,
    )
    control = delivery_costs.DeliveryExecution([], {}, extra_bps=stress)
    challenger = MinAddExecution([], {}, extra_bps=stress)
    base_sells, base_buys = control.planner(native)(*inputs, **kwargs)
    challenger.review = ("2020-01-03", "0")
    sells, buys = challenger.planner(native)(*inputs, **kwargs)
    assert sells == base_sells == {"TRIM": 2}
    assert buys == {"LATER": base_buys["LATER"]}
    assert buys["LATER"][0] < 100
    reviewed = challenger.review_audit[("2020-01-03", "0")]
    assert reviewed["skipped"] == {"ADD": (80, 100.0)}
    assert (
        reviewed["before_reserved"] - reviewed["after_reserved"]
        == reviewed["skipped_reserved"]
    )
    assert reviewed["skipped_reserved"] > Decimal(8000)


def test_skipped_adds_distinguish_admitted_open_from_replay_cutoff():
    days = [date(2025, 12, 31), date(2026, 1, 1)]
    schedule = dict(zip(days, (0, 5), strict=True))
    example = {
        "cash": Decimal("20000"),
        "before_reserved": Decimal("999"),
        "after_reserved": Decimal(0),
        "skipped_reserved": Decimal("999"),
        "skipped": {"A": (9, 100.0)},
    }
    account = SimpleNamespace(
        review=None,
        review_audit={(str(day), str(schedule[day])): example for day in days},
    )
    engine = SimpleNamespace(precommitted=precommitted)
    series = SimpleNamespace(date_to_idx={days[1]: 0}, bars=[SimpleNamespace(open=98)])
    panel = ({"A": series}, days)
    plans = [
        {"review": day, "sleeve": str(schedule[day]), "reserved": {}} for day in days
    ]
    report = audit_skipped(account, engine, panel, schedule, [], plans, {}, {}, {}, {})
    assert report["full"]["skipped_reservations"] == 2
    assert report["full"]["limit_and_known_checks_passed"] == 1
    assert report["full"]["after_cutoff"] == 1
    assert report["complete_years"]["unspent_reservation_inr"] == 999
    with pytest.raises(ValueError, match="filtered add executed"):
        audit_skipped(
            account,
            engine,
            panel,
            schedule,
            [(days[1], "OPEN", "A", "BUY", 9, 98, 1, "0")],
            plans,
            {},
            {},
            {},
            {},
        )
