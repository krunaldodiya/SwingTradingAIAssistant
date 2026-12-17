"""Exercise scoped four-sleeve observation, execution and control parity."""

from decimal import Decimal

import delivery_costs
import delivery_weak_new_issuer as scope
import delivery_weak_new_issuer_v3 as trial
import portfolio_research as research
import pytest


def execute(extra, observer=None):
    panel, orders = scope.synthetic_fixture()
    days = panel[-1]
    fills, terminal, reasons = [], {}, []
    account = delivery_costs.DeliveryExecution(
        fills, {"OLD": "old", "NEXT": "new", "OTHER": "other"}, extra_bps=extra
    )
    budget = trial.ExitBudget(lambda *_: 20_000_000)
    curve = research.run_rotation(
        panel,
        orders,
        "breadth_buffer",
        0,
        fills,
        None,
        capital=400_000,
        liquidity=budget,
        terminal_state=terminal,
        fill_reasons=reasons,
        reserve_by_rank=True,
        whole_shares=True,
        review_schedule=research.daily_rank_first_schedule(days),
        locked_symbols={days[4]: {"OLD", "NEXT"}},
        position_transfers={days[4]: {"OLD": "NEXT"}},
        delivery_execution=account,
        delivery_capacity_v2=True,
        delivery_capacity_v3_observer=observer,
    )
    return curve, fills, reasons, terminal, budget


@pytest.mark.parametrize("extra", [0, 25])
def test_new_opt_in_matches_capped_default_with_exact_dated_charges(extra):
    first = execute(extra)

    def unchanged(states, day, sleeve):
        assert len(states) == 4
        return next(
            state["pending"][1] for state in states if state["sleeve"] == sleeve
        )

    second = execute(extra, unchanged)
    assert first[1] != second[1]
    scope.verify_synchronized_control(first[:3], second[:3])
    assert first[3] == second[3]
    assert first[4].terminal == second[4].terminal
    assert (
        scope.run_probe(extra, capped=True, synchronized=True)["status"]
        == "BLOCKED_BEFORE_FIRST_CLOSE"
    )


def test_halved_reservation_fills_at_next_open_and_retains_cash():
    panel, _ = scope.synthetic_fixture()
    days = panel[-1]
    # Only day zero is weak. It is also the only close without exposure to OTHER.
    regimes = {day: (None, -3 if i == 0 else -2) for i, day in enumerate(days)}
    observer = trial.ClosingObserver(lambda _, name: name, regimes, Decimal(0), True)
    base = execute(0)
    candidate = execute(0, observer)
    native = next(f for f in base[1] if f[3] == "BUY" and f[-1] == "0")
    opened = next(f for f in candidate[1] if f[3] == "BUY" and f[-1] == "0")
    assert opened[0] == native[0] == days[1]
    assert opened[4] == native[4] // 2
    assert opened[5] == native[5]
    assert observer.counts["halved"] == 1
    assert observer.released > 0
    assert (
        observer.actual_company_openings(days, candidate[1], days[-1])[
            "new_issuer_openings"
        ]
        == 1
    )


@pytest.mark.parametrize(
    "bad", [{"UNKNOWN": (1, 3)}, {"OTHER": (1, 3)}, {"OTHER": (100_000, 51.5)}]
)
def test_scoped_callback_cannot_add_raise_limits_or_increase_a_buy(bad):
    with pytest.raises(ValueError, match="observer changed a funded buy"):
        execute(0, lambda *_: bad)


def test_scoped_observer_cannot_change_books_sales_or_other_allocations():
    states = [
        {"sleeve": 0, "book": {"HELD": 4}, "pending": ({"HELD": 2}, {"BUY": (3, 100)})},
        {"sleeve": 5, "book": {"OTHER": 2}, "pending": ({}, {"MORE": (4, 50)})},
        {"sleeve": 10, "book": {}, "pending": ({}, {})},
        {"sleeve": 15, "book": {}, "pending": ({}, {})},
    ]

    def observer(snapshots, _day, _sleeve):
        snapshots[0]["book"].clear()
        snapshots[0]["pending"][0].clear()
        snapshots[1]["pending"][1].clear()
        return {"BUY": (1, 100)}

    research.observe_delivery_capacity_close(
        states, scope.synthetic_fixture()[0][-1][0], 0, observer
    )
    assert states[0]["book"] == {"HELD": 4}
    assert states[0]["pending"] == ({"HELD": 2}, {"BUY": (1, 100)})
    assert states[1]["pending"][1] == {"MORE": (4, 50)}
