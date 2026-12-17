from datetime import date

import delivery_costs
import portfolio_research as engine
import pytest
import verify_delivery_chronology as audit


def grid():
    source, _ = engine.daily_switching_frozen_source()
    days = tuple(
        date.fromisoformat(row[0]) for row in source["decision_regime_evidence"]
    )
    scored = tuple(d for d in days if d.year >= 2021)
    return days, scored, engine.daily_chronology_schedule(days, scored)


def check(days, scored, schedule):
    account = delivery_costs.DeliveryExecution([], {}, chronology_days=days)
    return engine.rotation_execution(
        None, account, 0, "breadth_buffer", account.fills, schedule, scored
    )


def test_absolute_review_preserved_only_with_explicit_chronology():
    days, scored, schedule = grid()
    assert schedule[scored[0]] == 10
    check(days, scored, schedule)
    check(None, scored, engine.daily_rank_first_schedule(scored))
    with pytest.raises(ValueError):
        check(None, scored, schedule)
    with pytest.raises(ValueError):
        check(days, scored, engine.daily_rank_first_schedule(scored))


def test_session_or_reference_drift_rejected_even_if_phase_matches():
    days, scored, schedule = grid()
    with pytest.raises(ValueError):
        check(days[4:], scored, schedule)
    with pytest.raises(ValueError):
        check(days, scored[4:], engine.daily_chronology_schedule(days, scored[4:]))
    with pytest.raises(ValueError):
        check(days, scored[:5] + scored[6:], schedule)


def test_frozen_chronology_totals_and_reject_fee_change():

    audit.main()
    row = audit.json.loads((audit.HERE / "delivery_chronology_v1.json").read_bytes())[
        "results"
    ][0]
    row["by_calendar_year"][0]["fees_inr"] += 1
    with pytest.raises(ValueError, match="ledger mismatch"):
        audit.verify_period(row["by_calendar_year"], row)
