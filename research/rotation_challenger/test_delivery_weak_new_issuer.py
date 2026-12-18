"""Verify weak-close new-issuer sizing and the frozen synchronized-cap blocker."""

from datetime import date
from decimal import Decimal

import delivery_costs
import delivery_weak_new_issuer as study
import pytest

DAY = date(2026, 12, 14)


def company(day, name):
    assert day == DAY
    return {
        "held": "held-issuer",
        "held_alias": "held-issuer",
        "future": "pending-issuer",
        "future_alias": "pending-issuer",
        "fresh": "fresh-issuer",
        "small": "small-issuer",
        "dual_a": "dual-issuer",
        "dual_b": "dual-issuer",
    }.get(name)


def books():
    return [
        {
            "sleeve": 0,
            "book": {},
            "pending": (
                {},
                {
                    "fresh": (5, 100),
                    "held_alias": (1, 110),
                    "future_alias": (3, 120),
                    "small": (1, 90),
                    "dual_a": (5, 60),
                    "dual_b": (7, 65),
                },
            ),
        },
        {"sleeve": 5, "book": {"held": 1}, "pending": ({"held": 1}, {})},
        {"sleeve": 10, "book": {}, "pending": ({}, {"future": (5, 120)})},
        {"sleeve": 15, "book": {}, "pending": ({}, {})},
    ]


@pytest.mark.parametrize("stress", [Decimal(0), Decimal("0.00125")])
def test_halves_only_absent_issuers_without_reassigning_cash_or_limits(stress):
    states = books()
    original = states[0]["pending"][1].copy()
    after, audit = study.halve_new_reservations(states, DAY, 0, -2.01, company, stress)
    assert after == {
        "fresh": (2, 100),
        "held_alias": (1, 110),
        "future_alias": (3, 120),
        "dual_a": (5, 60),
        "dual_b": (7, 65),
    }
    assert states[0]["pending"][1] == original
    assert states[1]["pending"][0] == {"held": 1}
    assert states[2]["pending"][1] == {"future": (5, 120)}
    expected = (
        delivery_costs.buy_total(Decimal(100), 5, stress)
        - delivery_costs.buy_total(Decimal(100), 2, stress)
        + delivery_costs.buy_total(Decimal(90), 1, stress)
    )
    assert Decimal(audit["released_cash_inr"]) == expected
    assert audit["halved"] == 2
    assert audit["rounded_to_zero"] == 1
    assert audit["released_shares"] == 4


def test_threshold_and_inconclusive_identity_fail_without_mutation():
    states = books()
    states[3]["book"]["unresolved"] = 2
    unchanged = states[0]["pending"][1].copy()
    for median, status in [(-2, "OTHER"), (None, "UNAVAILABLE")]:
        after, reasons = study.halve_new_reservations(
            states, DAY, 0, median, company, Decimal(0)
        )
        assert after == unchanged
        assert reasons["regime"] == status
    with pytest.raises(ValueError, match="issuer attribution is inconclusive"):
        study.halve_new_reservations(states, DAY, 0, -3, company, Decimal(0))
    with pytest.raises(ValueError, match="all four closing allocations"):
        study.halve_new_reservations(states[:3], DAY, 0, -3, company, Decimal(0))
    assert states[0]["pending"][1] == unchanged


@pytest.mark.parametrize("extra", [0, 25])
def test_native_guard_blocks_capped_sync_and_uncapped_control_matches(extra):
    first = study.run_probe(extra, capped=False, synchronized=False)
    synchronized = study.run_probe(extra, capped=False, synchronized=True)
    assert first[1] != synchronized[1]
    study.verify_synchronized_control(first, synchronized)
    assert len(study.run_probe(extra, capped=True, synchronized=False)[1]) > 0
    assert study.run_probe(extra, capped=True, synchronized=True) == {
        "native_error": study.CAP_SCOPE_ERROR,
        "status": "BLOCKED_BEFORE_FIRST_CLOSE",
    }


@pytest.mark.parametrize(
    "case,diagnostic",
    [
        ("fee", "paid fees differ"),
        ("sleeve", "sleeve or paid fees differ"),
        ("exit", "exit obligations differ"),
        ("nav", "NAV differs"),
    ],
)
def test_canonical_matches_do_not_hide_economic_differences(case, diagnostic):
    ref_curve = [100, 98]
    ref_fills = [(DAY, "OPEN", "ABC", "SELL", 1, 50, 2, "0")]
    ref_exits = [(DAY, "ABC", "SELL", 1, 50, "mark_gap_exit")]
    curve, fills, exits = ref_curve[:], ref_fills[:], ref_exits[:]
    if case == "fee":
        fills[0] = (*fills[0][:6], 3, "0")
    elif case == "sleeve":
        fills[0] = (*fills[0][:-1], "5")
    elif case == "exit":
        exits[0] = (*exits[0][:-1], "basket_removal")
    else:
        curve[-1] += 1
    with pytest.raises(ValueError, match=diagnostic):
        study.verify_synchronized_control(
            (ref_curve, ref_fills, ref_exits), (curve, fills, exits)
        )
