"""Native delivery and cap checks for allowed scenarios and the transfer boundary."""

# ruff: noqa: S101

from datetime import date, timedelta
from types import SimpleNamespace

import delivery_costs
import delivery_reference_capacity as study
import portfolio_research as research
import pytest


def fixture():
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(11)]
    bars = research.study.w.prepare_symbol_series(
        [research.study.w.DailyBar(d, 100, 100, 100, 100, 3000) for d in days]
    )
    return days, ({"X": bars}, (days,), {}, SimpleNamespace(), days)


def test_native_installments_share_budget_and_await_due_exit():
    days, panel = fixture()
    fills, terminal, reasons = [], {}, []
    fees = delivery_costs.DeliveryExecution(fills, {"X": "exact-isin"}, extra_bps=25)
    budget = study.AuditedBudget(lambda _, day: 0 if day == days[5] else 300_000)
    orders = {i: {"breadth": {"X": 0.1} if i < 4 else {}} for i in range(len(days))}
    curve = research.run_rotation(
        panel,
        orders,
        "breadth_buffer",
        0,
        fills,
        None,
        capital=400_000,
        announced_exits={days[5]: {"X"}},
        liquidity=budget,
        terminal_state=terminal,
        fill_reasons=reasons,
        reserve_by_rank=True,
        whole_shares=True,
        review_schedule=research.daily_rank_first_schedule(days),
        delivery_execution=fees,
    )
    assert [(f[0], f[4]) for f in fills if f[3] == "BUY"] == [
        (day, 15) for day in days[1:5]
    ]
    assert [(f[0], f[4]) for f in fills if f[3] == "SELL"] == [
        (day, 15) for day in days[6:10]
    ]
    assert budget.missing["SELL"] == {(days[5], "X")}
    assert not budget.terminal
    assert all(qty == 15 for _, _, _, qty, _, _ in reasons)
    assert all(not sleeve["holdings"] for sleeve in terminal.values())
    assert curve[-1] == pytest.approx(400_000 - sum(f[6] for f in fills))
    assert study.cash_reconciliation(fills, days, 400_000, terminal) > 0
    audit = research.capacity_fill_audit(fills, budget.reference, budget, 12_000)
    assert audit["max_gross_participation_pct"] == 0.5


def test_actual_engine_rejects_transfer_combination_before_first_fill():
    days, panel = fixture()
    fills = []
    fees = delivery_costs.DeliveryExecution(fills, {"X": "exact-isin"})
    budget = study.AuditedBudget(lambda *_: 300_000)
    transfers = {days[3]: {"X": "Y"}}
    orders = {i: {"breadth": {}} for i in range(len(days))}
    with pytest.raises(ValueError, match=study.TRANSFER_SCOPE_ERROR) as error:
        research.run_rotation(
            panel,
            orders,
            "breadth_buffer",
            0,
            fills,
            None,
            liquidity=budget,
            reserve_by_rank=True,
            whole_shares=True,
            review_schedule=research.daily_rank_first_schedule(days),
            delivery_execution=fees,
            position_transfers=transfers,
        )
    assert not fills
    assert not budget.used
    assert study.transfer_blocker(error.value, budget, transfers) == {
        "status": "BLOCKED_NATIVE_TRANSFER_SCOPE",
        "native_error": study.TRANSFER_SCOPE_ERROR,
        "verified_transfer_sessions": 1,
        "verified_transfer_events": 1,
        "first_verified_transfer": str(days[3]),
    }
    assert (
        study.transfer_blocker(ValueError("another failure"), budget, transfers) is None
    )


def test_verified_gap_marks_reject_an_unconfirmed_or_missing_close():
    days, _ = fixture()
    guarded = study.VerifiedMarks(
        {days[2]: {"X": 10, "Y": 20}}, {days[2]: {"X": 10, "Z": 25}}
    )
    assert guarded[days[2]]["X"] == 10
    with pytest.raises(study.UnverifiedMark):
        _ = guarded[days[2]]["Y"]
    with pytest.raises(study.UnverifiedMark):
        _ = guarded[days[2]]["Z"]
    with pytest.raises(study.UnverifiedMark):
        _ = guarded[days[3]]["X"]


def test_independent_cash_check_rejects_buy_funded_using_completed_open_sale():
    days, _ = fixture()
    with pytest.raises(ValueError, match="opening sale proceeds"):
        study.cash_reconciliation(
            [
                (days[0], "OPEN", "X", "SELL", 1, 100, 1, "sleeve"),
                (days[0], "OPEN", "Y", "BUY", 2, 60, 1, "sleeve"),
            ],
            days[:1],
            100,
            {"sleeve": {"cash_inr": 78}},
        )
