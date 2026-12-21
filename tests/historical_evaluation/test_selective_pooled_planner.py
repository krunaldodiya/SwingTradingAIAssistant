from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest

from swing_trading_ai_assistant.historical_evaluation import (
    research_profiles as profiles,
)

profiles._ensure_repo_imports()

import selective_pooled as pooled  # noqa: E402


def _execution():
    return type("Execution", (), {"stress": D("0"), "fills": []})()


def _securities():
    return {
        "A": ("INE0001A0103", "A", "EQ"),
        "B": ("INE0002A0102", "B", "EQ"),
        "C": ("INE0003A0101", "C", "EQ"),
    }


def _planner(securities, sectors, industries):
    planner = pooled.SelectivePooledPlanner(
        _execution(), securities, sectors, industries
    )
    planner.mark_review(date(2025, 1, 1))
    return planner


def test_same_issuer_code_aggregates_ceiling_and_keeps_separate_quantities() -> None:
    securities = {
        "A": ("INE1234A0100", "A", "EQ"),
        "B": ("INE1234B0109", "B", "EQ"),
    }
    planner = _planner(
        securities,
        {"A": "Sector A", "B": "Sector B"},
        {"A": "Industry A", "B": "Industry B"},
    )
    _, buys = planner.plan(
        {},
        1_000_000.0,
        {"A": 0.10, "B": 0.10},
        {"A": 100.0, "B": 100.0},
        1_000_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    assert buys == {"A": (970, 103.0)}
    assert planner.logs["2025-01-01"]["targets"]["B"]["reason"] == "ISSUER_CAP"
    assert sum(qty * limit for qty, limit in buys.values()) <= 100_000
    planner.mark_review(date(2025, 1, 2))
    sells, buys = planner.plan(
        {"A": 400, "B": 600},
        500_000.0,
        {},
        {"A": 100.0, "B": 100.0},
        1_000_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    assert sells == {"A": 400, "B": 600}
    assert buys == {}


def test_independent_sector_and_industry_maps_apply_both_caps() -> None:
    shared = _securities()
    industries = {"A": "I1", "B": "I2", "C": "I3"}
    planner = _planner(
        shared,
        {"A": "S", "B": "S", "C": "S"},
        industries,
    )
    _, buys = planner.plan(
        {},
        1_000_000.0,
        {"A": 0.10, "B": 0.10, "C": 0.10},
        {"A": 100.0, "B": 100.0, "C": 100.0},
        1_000_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    assert set(buys) == {"A", "B", "C"}
    assert sum(qty * limit for qty, limit in buys.values()) <= 250_000
    assert planner.logs["2025-01-01"]["targets"]["C"]["reason"] == "SECTOR_CAP"

    planner2 = _planner(
        _securities(),
        {"A": "S1", "B": "S2", "C": "S3"},
        {"A": "Shared", "B": "Shared", "C": "Shared"},
    )
    _, buys2 = planner2.plan(
        {},
        1_000_000.0,
        {"A": 0.10, "B": 0.10, "C": 0.10},
        {"A": 100.0, "B": 100.0, "C": 100.0},
        1_000_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    assert "A" in buys2 and "B" in buys2 and "C" not in buys2
    assert planner2.logs["2025-01-01"]["targets"]["C"]["reason"] == "INDUSTRY_CAP"


def test_missing_identity_or_classification_fails_closed() -> None:
    assert pooled.issuer_code("INE1234A0100") == "1234"
    for bad in ("INE1234A010", "XX1234A0101", "INE1234A0101", None, " ISA "):
        with pytest.raises(ValueError):
            pooled.issuer_code(bad)
    securities = {"A": ("INE1234A0100", "A", "EQ"), "B": ("BAD", "B", "EQ")}
    planner = _planner(
        securities,
        {"A": "S", "B": "S"},
        {"A": "I", "B": "I"},
    )
    with pytest.raises(ValueError, match="missing or unverified security identity"):
        planner.plan(
            {},
            1_000_000.0,
            {"B": 0.10},
            {"B": 100.0},
            1_000_000.0,
            0.0,
            reserve_by_rank=True,
            whole_shares=True,
        )
    missing_industry = _planner(
        _securities(),
        {"A": "S1", "B": "S2", "C": "S3"},
        {"A": "I1", "B": "I2"},
    )
    with pytest.raises(ValueError, match="missing industry classification"):
        missing_industry.plan(
            {},
            1_000_000.0,
            {"C": 0.10},
            {"C": 100.0},
            1_000_000.0,
            0.0,
            reserve_by_rank=True,
            whole_shares=True,
        )


def test_gap_marked_holding_enters_pooled_caps() -> None:
    day = date(2025, 1, 1)
    securities = {
        "A": ("INE1234A0100", "A", "EQ"),
        "B": ("INE1234B0109", "B", "EQ"),
    }
    planner = pooled.SelectivePooledPlanner(
        _execution(),
        securities,
        {"A": "Sector A", "B": "Sector B"},
        {"A": "Industry A", "B": "Industry B"},
        held_mark=lambda _day, symbol: 100.0 if symbol == "A" else 0.0,
    )
    planner.mark_review(day, {"A": 1000})
    sells, buys = planner.plan(
        {},
        900_000.0,
        {"B": 0.10},
        {"B": 100.0},
        1_000_000.0,
        0.0,
        reserve_by_rank=True,
        whole_shares=True,
    )
    assert sells == {} and buys == {}
    assert planner.logs["2025-01-01"]["targets"]["B"]["reason"] == "ISSUER_CAP"
