import delivery_paper_preview as shadow
import pytest
from delivery_paper_preview import preview


@pytest.mark.parametrize("stress", [0, 25])
def test_no_sale_proceeds_and_fees(stress):
    args = (
        ["B", "C"],
        {"B": "one", "C": "one"},
        {"A": 100.0, "B": 20.0, "C": 100.0},
        {"A": 5},
    )
    row = preview(*args, 21, 100, extra_bps=stress)
    assert row["shadow_only"] and not row["additions"]
    assert row["sale_proceeds_reserved_inr"] == row["cash_reserved_inr"] == 0
    row = preview(*args, 30, 100, extra_bps=stress)
    assert [x["symbol"] for x in row["additions"]] == ["B"]
    assert 21 < row["cash_reserved_inr"] < 21.3
    assert row["cash_reserved_inr"] + row[
        "cash_after_reservation_inr"
    ] == pytest.approx(30)


def test_unresolved_fraction():
    with pytest.raises(ValueError, match="holding"):
        preview([], {}, {"A": 100}, {"A": 0.5}, 30, 100)


def sealed_case():
    return {
        "session": "2026-12-16",
        "following": "2026-12-17",
        "phase": 5,
        "shortlist": ["A", "B"],
        "symbols": {
            "A": ("INE001A01010", "industry"),
            "B": ("INE002A01010", "industry"),
        },
        "closes": {"A": 100.0, "B": 101.0},
        "holdings": {},
        "cash": 250000,
        "pending_cash": 10000,
        "target_pct": 100,
        "median_pct": -3,
        "breadth_pct": 60,
        "ranking": ["A", "B"],
        "action_states": {
            "A": "ACTION_COVERAGE_VERIFIED",
            "B": "ACTION_COVERAGE_VERIFIED",
        },
        "source_digest": "a" * 64,
        "account_digest": "b" * 64,
        "extra_bps": 0,
    }


@pytest.mark.parametrize("stress", [0, 25])
def test_shadow_morning_drops_veto_without_resizing(stress):

    case = sealed_case()
    case["extra_bps"] = stress
    receipt = shadow.evening(case)
    entries = receipt["plan"]["additions"]
    assert len(entries) == 2
    states = case["action_states"].copy()
    assert shadow.morning(receipt, case, states)["additions"] == entries
    states["A"] = "KNOWN_ACTION_ON_NEXT_SESSION"
    projected = shadow.morning(receipt, case, states)
    assert projected["additions"] == entries[1:]
    assert projected["cash_reserved_inr"] == entries[1]["maximum_reserved_inr"]
    assert receipt["plan"]["additions"] == entries
    assert shadow.morning(receipt, case, {})["additions"] == []


@pytest.mark.parametrize(
    "key,value",
    [
        ("cash", 249999),
        ("pending_cash", 9999),
        ("extra_bps", 25),
        ("shortlist", ["B", "A"]),
        ("account_digest", "c" * 64),
        ("phase", 10),
    ],
)
def test_shadow_morning_rejects_drift(key, value):

    case = sealed_case()
    receipt = shadow.evening(case)
    case[key] = value
    with pytest.raises(ValueError, match="mismatch"):
        shadow.morning(receipt, case, case["action_states"])


def test_tariff_mismatch_rejected():

    case = sealed_case()
    receipt = shadow.evening(case)
    receipt["plan"]["tariff"] = "legacy"
    with pytest.raises(ValueError, match="mismatch"):
        shadow.morning(receipt, case, case["action_states"])


def test_pending_cash_still_counts_in_equity():
    case = sealed_case()
    plan = shadow.evening(case)["plan"]
    assert plan["additions"][0]["shares"] == 200
    assert plan["sleeve_cash_before_inr"] == 240000
    case["pending_cash"] = case["cash"]
    assert shadow.evening(case)["plan"]["additions"] == []


@pytest.mark.parametrize(
    "median,shares", [(-2.01, 200), (-2, 250), (2, 250), (2.01, 250)]
)
def test_apply_native_daily_weights(median, shares):
    case = sealed_case()
    case.update(breadth_pct=50, median_pct=median, ranking=["A", "B"], target_pct=100)
    assert shadow.evening(case)["plan"]["additions"][0]["shares"] == shares


def test_sideways_holding_priority_and_no_refill():
    case = sealed_case()
    case.update(
        breadth_pct=50,
        median_pct=0,
        ranking=["A", "B", "C"],
        target_pct=100,
        holdings={"C": 220},
    )
    case["symbols"]["C"] = ("INE003A01010", "industry")
    case["closes"]["C"] = 100
    case["action_states"]["C"] = "ACTION_COVERAGE_VERIFIED"
    row = shadow.evening(case)
    assert row["targets"] == ["C", "A"]
    assert row["plan"]["reductions"] == []
    assert shadow.morning(row, case, {})["additions"] == []


def test_shadow_requires_identical_ranking_even_below_cutoff():
    case = sealed_case()
    case["symbols"]["C"] = ("INE003A01010", "industry")
    case["ranking"].append("C")
    row = shadow.evening(case)
    case["ranking"].pop()
    with pytest.raises(ValueError, match="mismatch"):
        shadow.morning(row, case, case["action_states"])


def test_replay_verifies_sources_and_full_pool():
    rebuilt = {"adjusted_bar_series_sha256": "a", "breadth_pct": 50}
    saved = {
        "sources": dict(rebuilt, member_source_sha256="m", bhavcopy_sha256="b"),
        "shortlist": ["A"],
    }
    shadow.verify_source(saved, rebuilt, ["A"], [{"symbol": "A"}], "m", "b")
    with pytest.raises(ValueError):
        shadow.verify_source(saved, rebuilt, ["A"], [], "m", "changed")
    saved["ranked_pool"] = [{"symbol": "B"}]
    with pytest.raises(ValueError):
        shadow.verify_source(saved, rebuilt, ["A"], [{"symbol": "A"}], "m", "b")


def test_phase_ids_match_daily_schedule():
    for phase in shadow.research.daily_rank_first_schedule(range(4)).values():
        case = sealed_case()
        case["phase"] = phase
        receipt = shadow.evening(case)
        assert shadow.morning(receipt, case, case["action_states"])["additions"]
    case = sealed_case()
    case["phase"] = 1
    with pytest.raises(ValueError, match="invalid sealed"):
        shadow.evening(case)


def bound_inputs():
    case = sealed_case()
    roster = case["symbols"].copy()
    saved = {
        "session": case["session"],
        "next_session": case["following"],
        "policy_exposure": {"target_pct": 100},
        "sources": {"breadth_pct": 60},
        "shortlist": ["A", "B"],
        "digest": case["source_digest"],
        "ranked_pool": [
            {
                "symbol": name,
                "score": 10 - i,
                "rank": i,
                "isin": isin,
                "industry": sector,
            }
            for i, (name, (isin, sector)) in enumerate(roster.items(), 1)
        ],
    }
    raw = {
        name: shadow.SimpleNamespace(bars=[shadow.SimpleNamespace(close=price)])
        for name, price in case["closes"].items()
    }
    diagnostic = {"regime": ("bear", 2, 2, -3), "pool_sealed": True}
    return saved, diagnostic, roster, raw, case


def test_daily_source_binding(monkeypatch):
    saved, diagnostic, roster, raw, case = bound_inputs()
    members = {isin: (name, sector) for name, (isin, sector) in roster.items()}

    def source(root, day, calendar, cutoff, *, ranked_source):
        assert ranked_source and cutoff == "as-of"
        return None, saved, None, None, None

    monkeypatch.setattr(shadow.research, "paper_daily_source", source)
    monkeypatch.setattr(shadow, "_rebuild", lambda *args: (diagnostic, members, raw))
    receipt = shadow.ranked_preview(None, None, None, "as-of", case)
    assert receipt == shadow.evening(case)
    assert (
        shadow.morning(receipt, case, case["action_states"])["additions"]
        == receipt["plan"]["additions"]
    )


@pytest.mark.parametrize(
    "change",
    [
        "coverage",
        "legacy",
        "session",
        "next",
        "identity",
        "close",
        "median",
        "source",
        "breadth",
        "ranking",
    ],
)
def test_daily_source_binding_fails_closed(change):
    saved, diagnostic, roster, raw, case = bound_inputs()
    if change == "coverage":
        diagnostic["regime"] = ("bear", 3, 2, -3)
    if change == "legacy":
        del saved["ranked_pool"]
    saved.update(
        {
            "session": {"session": "2026-12-15"},
            "next": {"next_session": None},
            "source": {"digest": "f" * 64},
        }.get(change, {})
    )
    if change == "identity":
        case["symbols"]["A"] = ("INE003A01010", "industry")
    if change == "close":
        case["closes"]["A"] += 1
    if change == "median":
        case["median_pct"] = -1
    if change == "breadth":
        case["breadth_pct"] = 61
    if change == "ranking":
        case["ranking"].reverse()
    with pytest.raises(ValueError):
        shadow._bound_preview(saved, diagnostic, roster, raw, case)


@pytest.mark.parametrize("stress", [0, 25])
@pytest.mark.parametrize("cash", [21, 30, 350])
def test_end_to_end_offline_planner_parity(stress, cash):
    """A11. Use independently assembled native engine inputs and a pending sale."""
    engine = shadow.research
    case = sealed_case()
    case.update(
        cash=cash,
        pending_cash=0,
        holdings={"C": 5},
        extra_bps=stress,
        closes={"A": 20.0, "B": 21.0, "C": 100.0},
        median_pct=3,
    )
    case["symbols"]["C"] = ("INE003A01010", "other")
    case["action_states"]["C"] = "ACTION_COVERAGE_VERIFIED"
    ledger = shadow.delivery.DeliveryExecution([], {}, extra_bps=stress)
    days = ["earlier", case["session"]]
    schedule = engine.daily_rank_first_schedule(days)
    assert schedule[case["session"]] == case["phase"]
    planner, _ = engine.rotation_execution(
        engine.buffer.buffered_plan,
        ledger,
        0,
        "breadth_buffer",
        ledger.fills,
        schedule,
        days,
    )
    sales, buys = planner(
        {"C": 5},
        cash,
        {"A": 0.1, "B": 0.1},
        case["closes"],
        500 + cash,
        0,
        whole_shares=True,
        reserve_by_rank=True,
    )
    assert sales == {"C": 5}
    assert list(buys) == {21: [], 30: ["A"], 350: ["A", "B"]}[cash]
    if cash == 21:
        _, free_buys = engine.buffer.buffered_plan(
            {"C": 5},
            cash,
            {"A": 0.1, "B": 0.1},
            case["closes"],
            500 + cash,
            0,
            whole_shares=True,
            reserve_by_rank=True,
        )
        assert free_buys["A"][0] == 1
    evening = shadow.evening(case)
    digest = engine.paper_digest(evening)
    assert evening["plan"]["reductions"] == [{"symbol": "C", "shares": 5}]
    assert evening["plan"]["sale_proceeds_reserved_inr"] == 0
    morning = shadow.morning(evening, case, case["action_states"])
    for report in (evening["plan"], morning):
        assert [
            (a["symbol"], a["shares"], a["maximum_modeled_open_inr"])
            for a in report["additions"]
        ] == [(s, q, p) for s, (q, p) in buys.items()]
        assert report["cash_reserved_inr"] <= cash
    blocked = shadow.morning(
        evening, case, {**case["action_states"], "A": "KNOWN_ACTION_ON_NEXT_SESSION"}
    )
    assert blocked["additions"] == [
        a for a in morning["additions"] if a["symbol"] != "A"
    ]
    with pytest.raises(ValueError, match="mismatch"):
        shadow.morning(
            evening, {**case, "extra_bps": 25 - stress}, case["action_states"]
        )
    assert engine.paper_digest(evening) == digest


@pytest.mark.parametrize("stress", [0, 25])
def test_retention_leaves_incumbent_vs_control(stress):
    case = sealed_case()
    case.update(ranking=["A", "B", "C"], holdings={"C": 200}, extra_bps=stress)
    case["symbols"]["C"] = ("INE003A01010", "industry")
    case["closes"]["C"] = 100
    case["action_states"]["C"] = "ACTION_COVERAGE_VERIFIED"
    old = shadow.evening(case, profile=shadow.ORIGINAL)
    new = shadow.evening(case, profile=shadow.RETENTION)
    assert old["targets"] == ["A", "B"]
    assert old["plan"]["reductions"] == [{"symbol": "C", "shares": 200}]
    assert new["targets"] == ["C", "A"]
    assert new["plan"]["reductions"] == []
    assert new["plan"]["additions"][0]["shares"] == 216
    with pytest.raises(ValueError, match="mismatch"):
        shadow.morning(new, case, case["action_states"], profile=shadow.ORIGINAL)


@pytest.mark.parametrize("stress", [0, 25])
@pytest.mark.parametrize("profile", [shadow.ORIGINAL, shadow.RETENTION])
def test_partial_funding_no_morning_refill(profile, stress):
    case = sealed_case()
    case.update(
        cash=250000,
        pending_cash=220000,
        extra_bps=stress,
        ranking=["B", "A"],
        shortlist=["B", "A"],
    )
    receipt = shadow.evening(case, profile=profile)
    digest = shadow.research.paper_digest(receipt)
    first, partial = receipt["plan"]["additions"]
    assert first["symbol"] == "B" and first["shares"] == 198
    assert partial["symbol"] == "A" and 0 < partial["shares"] < 200
    assert receipt["plan"]["unreserved_demand"] == {"A": 200 - partial["shares"]}
    assert receipt["plan"]["cash_reserved_inr"] <= 30000
    projected = shadow.morning(
        receipt, case, {"A": "ACTION_COVERAGE_VERIFIED"}, profile=profile
    )
    assert projected["additions"] == [partial]
    assert projected["cash_reserved_inr"] == partial["maximum_reserved_inr"]
    assert shadow.research.paper_digest(receipt) == digest
    with pytest.raises(ValueError, match="mismatch"):
        shadow.morning(receipt, case, case["action_states"])


@pytest.mark.parametrize("profile", [shadow.ORIGINAL, shadow.RETENTION])
@pytest.mark.parametrize("stress", [0, 25])
def test_marked_equity_never_creates_cash_or_tradable_holding(profile, stress):
    case = sealed_case()
    case["symbols"]["C"] = ("INE003A01010", "other")
    case["action_states"]["C"] = "ACTION_COVERAGE_VERIFIED"
    case.update(holdings={"C": 1000}, valuation_only={"C": 100.0}, extra_bps=stress)
    receipt = shadow.evening(case, profile=profile)
    plan = receipt["plan"]
    assert plan["reductions"] == []
    assert [(e["symbol"], e["shares"]) for e in plan["additions"]] == [
        ("A", 280),
        ("B", 277),
    ]
    assert plan["sleeve_cash_before_inr"] == 240000
    assert plan["cash_reserved_inr"] + plan[
        "cash_after_reservation_inr"
    ] == pytest.approx(240000)
    result = shadow.morning(
        receipt, case, {"B": "ACTION_COVERAGE_VERIFIED"}, profile=profile
    )
    assert result["additions"] == plan["additions"][1:]
    with pytest.raises(ValueError, match="mismatch"):
        shadow.morning(
            receipt, dict(case, valuation_only={"C": 101.0}), {}, profile=profile
        )
    case["pending_cash"] = case["cash"]
    assert not shadow.evening(case, profile=profile)["plan"]["additions"]


@pytest.mark.parametrize(
    "marks",
    [
        {},
        {"C": 0},
        {"C": True},
        {"C": float("inf")},
        {"C": -1},
        {"D": 50},
        {"C": 50, "A": 100},
    ],
)
def test_incomplete_or_conflicting_marks_rejected(marks):
    with pytest.raises(ValueError, match="valuation-only"):
        preview(
            ["A"], {"A": "one"}, {"A": 100}, {"C": 100}, 500, 100, valuation_only=marks
        )


def test_unquoted_target_cannot_trade_on_mark():
    with pytest.raises(ValueError, match="valuation-only"):
        preview(["C"], {"C": "one"}, {}, {"C": 100}, 500, 100, valuation_only={"C": 50})
