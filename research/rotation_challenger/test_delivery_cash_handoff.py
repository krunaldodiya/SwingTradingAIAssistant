"""Exercise retained daily receipts with synthetic prices, calendars and actions."""

from datetime import datetime, timedelta
from types import SimpleNamespace

import delivery_paper_preview as shadow
import portfolio_research as r
import pytest
import test_practical_gates as gates

forward_handoff = gates.forward_handoff
native_daily_paper = gates.native_daily_paper


@pytest.fixture
def retained_ranked(native_daily_paper, monkeypatch):
    fx = native_daily_paper
    ranked = r.paper_daily_ranked_directory(fx.root, create=True)
    pool = [
        {"symbol": s, "isin": isin, "industry": "Industry", "rank": i, "score": 3 - i}
        for i, (s, isin) in enumerate(fx.identities.items(), 1)
    ]
    watch = fx.seal(
        ranked / f"paper-rank-first-{fx.day}.json",
        {**fx.watch["decision"], "ranked_pool": pool},
        datetime.fromisoformat(fx.watch["recorded_at"]),
    )
    fx.seal(
        ranked / fx.forward_path.name,
        {
            **fx.proof,
            "watchlist_digest": watch["decision"]["digest"],
            "watchlist_receipt_digest": watch["receipt_digest"],
        },
        fx.assessment_at - timedelta(seconds=1),
    )
    members = {isin: (s, "Industry") for s, isin in fx.identities.items()}
    bars = {
        s: SimpleNamespace(bars=[SimpleNamespace(close=100.0)]) for s in fx.identities
    }

    def rebuild(root, day, saved):
        assert saved == watch["decision"] and saved["next_session"] is None
        return {"pool_sealed": True, "regime": ("bear", 2, 2, -3)}, members, bars

    monkeypatch.setattr(shadow, "_rebuild", rebuild)
    return fx


@pytest.mark.parametrize("extra", [0, 25])
def test_cash_repricing_retains_evening_and_only_vetoes(
    retained_ranked, monkeypatch, extra
):
    fx = retained_ranked
    monkeypatch.setattr(r, "paper_forward_actions", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        r,
        "paper_followup_action_notices",
        lambda *args: (
            (("late", ((fx.following, "A", fx.identities["A"]),)),)
            if args[-1] > fx.assessment_at
            else ()
        ),
    )
    r.paper_daily_evening(fx.root, fx.day, initialize=True, ranked_source=True)
    fx.clock.current = fx.now

    def files():
        return {p: p.read_bytes() for p in fx.root.rglob("*.json")}

    before = files()
    result = shadow.audit_cash_handoff(fx.root, fx.following, fx.now, extra_bps=extra)
    plan = result["evening_reconstruction"]["plan"]
    assert [(x["symbol"], x["shares"]) for x in plan["additions"]] == [
        ("A", 200),
        ("B", 200),
    ]
    assert result["projection"]["additions"] == plan["additions"][1:]
    assert plan["extra_round_trip_bps"] == extra
    assert result["observed_purchases"] == 0 and files() == before


def test_cash_receipt_missing_or_late(retained_ranked):
    fx = retained_ranked
    with pytest.raises(ValueError, match="missing sealed account"):
        shadow.audit_cash_handoff(fx.root, fx.following, fx.now)
    with pytest.raises(ValueError, match="pre-open"):
        shadow.audit_cash_handoff(fx.root, fx.following, fx.opening)


def test_unverified_actions_cannot_produce_orders(retained_ranked):
    fx = retained_ranked
    r.paper_daily_evening(fx.root, fx.day, initialize=True, ranked_source=True)
    fx.clock.current = fx.now
    result = shadow.audit_cash_handoff(fx.root, fx.following, fx.now)
    assert not result["projection"]["additions"]
    assert not result["evening_reconstruction"]["plan"]["additions"]


@pytest.mark.parametrize(
    "field",
    [
        "planned_next_open",
        "forward_calendar_receipt_digest",
        "watchlist_digest",
        "digest",
    ],
)
def test_late_forward_substitution_rejected(retained_ranked, field):
    fx = retained_ranked
    sealed = r.paper_daily_evening(fx.root, fx.day, initialize=True, ranked_source=True)
    fx.clock.current = fx.now
    brief = r.paper_daily_morning(fx.root, fx.following, now=fx.now, ranked_source=True)
    watch = r.read_paper_replay(
        r.paper_daily_ranked_directory(fx.root) / f"paper-rank-first-{fx.day}.json"
    )
    with pytest.raises(ValueError, match="unverified forward"):
        shadow._verified_forward(
            brief, {**sealed, field: "f" * 64}, watch, fx.following, fx.now
        )


def test_unconfirmed_calendar_stays_blocked(retained_ranked):
    fx = retained_ranked
    (r.paper_daily_ranked_directory(fx.root) / fx.forward_path.name).unlink()
    r.paper_daily_evening(fx.root, fx.day, initialize=True, ranked_source=True)
    fx.clock.current = fx.now
    with pytest.raises(ValueError, match="unverified forward"):
        shadow.audit_cash_handoff(fx.root, fx.following, fx.now)
