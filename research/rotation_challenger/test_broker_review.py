from datetime import date, datetime
from types import SimpleNamespace as Row

import broker_context
import pytest
from broker_review import CLEAR, explain, review
from test_broker_participation import retained_bars
from test_practical_gates import forward_handoff  # noqa: F401


def example():
    roster = {s: (f"INE00{i}A01010", "industry") for i, s in enumerate("ABC", 1)}
    pool = [
        {
            "symbol": s,
            "isin": roster[s][0],
            "industry": "industry",
            "rank": i,
            "score": 4 - i,
        }
        for i, s in enumerate("AB", 1)
    ]
    day = "2026-12-18"
    saved = {
        "session": day,
        "next_session": "2026-12-21",
        "ranked_pool": pool,
        "shortlist": ["A", "B"],
        "digest": "a" * 64,
        "sources": {"breadth_pct": 60},
        "policy_exposure": {"target_pct": 100},
    }
    raw = {s: Row(bars=[Row(session=day, close=100.0)]) for s in roster}
    ledger = {
        "session": day,
        "phase": 0,
        "allocations": {
            str(i): {"cash": 25000, "pending": [], "book": {}} for i in (0, 5, 10, 15)
        },
    }
    ledger["allocations"]["0"]["book"] = {"C": 5}
    ledger["allocations"]["5"]["book"] = {"A": 2, "C": 1}
    owned = {
        s: Row(quantity=q, isin=roster[s][0], t1_quantity=0)
        for s, q in {"A": 2, "C": 6}.items()
    }
    return {
        "saved": saved,
        "diagnostic": {"pool_sealed": True, "regime": ("rally", 2, 2, 4)},
        "roster": roster,
        "raw": raw,
        "cash": 100000,
        "owned": owned,
        "flags": {},
        "blockers": [],
        "ledger": ledger,
        "states": dict.fromkeys(roster, CLEAR),
    }


def test_account_actions():
    data = example()
    receipt = review(**data)
    assert receipt["decisions"] is None
    brief = review(**data, prior=receipt)
    rows = brief["decisions"]
    assert {s: r["action"] for s, r in rows.items()} == {
        "A": "ADD",
        "B": "BUY",
        "C": "TRIM",
    }
    assert rows["C"]["delta"] == -5 and not brief["orders"]
    data["states"]["A"] = "NOTICE"
    data["states"]["C"] = "NOTICE"
    updated = review(**data, prior=receipt)["decisions"]
    assert updated["B"] == rows["B"]
    assert updated["A"]["delta"] is updated["C"]["delta"] is None


def test_account_integrity():
    data = example()
    receipt = review(**data)
    data["cash"] += 1
    with pytest.raises(ValueError, match="cash"):
        review(**data, prior=receipt)
    data["ledger"]["allocations"]["15"]["cash"] += 1
    with pytest.raises(ValueError, match="mismatch"):
        review(**data, prior=receipt)
    data["owned"]["C"].quantity = 5
    with pytest.raises(ValueError, match="holdings"):
        review(**data)


def test_no_guess():
    data = example()
    data["ledger"] = None
    data["saved"]["next_session"] = None
    data["blockers"] = ["PAYOUT_USAGE_UNVERIFIED"]
    result = review(**data)
    assert result["decisions"] is None
    assert set(result["reasons"]) == {
        "PAYOUT_USAGE_UNVERIFIED",
        "NEXT_SESSION_UNVERIFIED",
        "ALLOCATION_LEDGER_MISSING",
    }


def test_incomplete_evening_cannot_be_upgraded():
    data = example()
    data["states"]["A"] = "UNKNOWN"
    assert review(**data)["status"] == "NOT_ASSESSED"
    data["states"]["A"] = CLEAR
    assert review(**data, prior={"status": "NOT_ASSESSED"})["decisions"] is None
    data["ledger"]["allocations"]["5"]["pending"] = ["sell"]
    with pytest.raises(ValueError, match="pending"):
        review(**data)


def test_later_calendar_verifies_session_only(monkeypatch):
    data = example()
    saved = data["saved"]
    saved["next_session"] = None
    header = {"receipt_digest": "b" * 64}
    morning = datetime.fromisoformat("2026-12-21T08:30:00+05:30")
    opening = datetime.fromisoformat("2026-12-21T09:15:00+05:30")
    brief = {
        "status": "WATCHLIST_ONLY",
        "for_session": "2026-12-21",
        "confirmed_next_open": opening.isoformat(),
        "ranking": broker_context.research.paper_ranked_report(saved, header),
    }

    def check(root, today, *, now, ranked_source):
        assert ranked_source and today == morning.date() and now in (morning, opening)
        return brief

    monkeypatch.setattr(broker_context.research, "paper_daily_morning", check)
    prior = review(**data)
    args = (None, date.fromisoformat(saved["session"]), saved, header, prior)
    assert broker_context.session_check(*args, morning) == (morning.date(), opening)
    assert saved["next_session"] is None
    assert review(**data, prior=prior)["decisions"] is None
    with pytest.raises(ValueError, match="unavailable"):
        broker_context.session_check(*args, opening)
    header["receipt_digest"] = "d" * 64
    with pytest.raises(ValueError, match="differs"):
        broker_context.session_check(*args, morning)


def test_closing_review_and_morning_reasons():
    data = example()
    context = {
        "holding_review": [
            {"symbol": s, "shares": str(h.quantity), "close_matches": True}
            for s, h in data["owned"].items()
        ],
        "shortlist": [{"symbol": s, "overlap": s == "A"} for s in ("A", "B")],
    }
    evening = review(**data)
    rows = explain(evening, context)
    assert [r["assessment"] for r in rows] == ["ADD", "BUY", "TRIM"]
    assert rows[0]["overlap"] and rows[0]["maximum_modeled_open_inr"] > 0
    assert rows[2]["modeled_delta"] == -5
    assert explain(review(**data, prior=evening), context) == rows
    data["states"]["A"] = "UNKNOWN"
    morning = explain(review(**data, prior=evening), context)
    assert morning[0]["reasons"] == ["MORNING_CLEARANCE_LOST"]
    assert morning[0]["modeled_delta"] is morning[0]["maximum_modeled_open_inr"] is None
    assert morning[1:] == rows[1:]
    data["ledger"] = None
    blocked = explain(review(**data), context)
    assert len(blocked) == 3
    for r in blocked:
        assert r["reasons"] == ["ALLOCATION_LEDGER_MISSING"]
        assert r["assessment"] == "NOT_ASSESSED" and r["modeled_delta"] is None


def test_calendar_binding_cannot_create_or_change_previous_plan(
    forward_handoff,  # noqa: F811
    monkeypatch,
):
    c = forward_handoff
    engine = broker_context.research
    monkeypatch.setattr(engine, "verified_paper_schedules", lambda _: ())
    sim = broker_context.simulation
    folder = c.root / sim.DIRECTORY
    folder.mkdir(mode=0o700)
    watch = c.watch["decision"]
    args = (c.root, c.day, watch, c.watch)

    def evening():
        return broker_context._published_session(
            *args, c.assessment_at, None, None, None
        )

    assert evening() is None
    (folder / c.forward_path.name).write_bytes(c.forward_path.read_bytes())
    proof = sim.ledger.planner.forward_binding(
        folder, c.day, watch, c.watch, c.assessment_at
    )
    row = engine.seal_paper_daily_row(
        "close-plan",
        c.day,
        c.assessment_at,
        forward=proof,
        ranking_receipt=c.watch["receipt_digest"],
        case={"following": str(c.following), "source_digest": watch["digest"]},
    )
    c.seal(folder / f"close-plan-{c.day}.json", row, c.assessment_at)
    evidence = evening()
    binding = evidence[0]
    assert binding["schedule"] == proof
    prior = {"calendar_binding": binding}

    def morning(opening):
        return broker_context._published_session(
            *args, c.now, prior, c.following, opening
        )

    assert morning(c.opening) == evidence
    with pytest.raises(ValueError, match="opening"):
        morning(c.opening.replace(minute=32))
    prior["calendar_binding"] = {**binding, "close_receipt": "d" * 64}
    with pytest.raises(ValueError, match="different"):
        morning(c.opening)
    assert watch["next_session"] is None


def test_private_calendar_never_overrides_missing_ledger(forward_handoff):  # noqa: F811
    c = forward_handoff
    data = example()
    saved = data["saved"]
    saved.update(
        next_session=None,
        session=str(c.day),
        profile=c.watch["decision"]["profile"],
        universe="NIFTY_500",
        status="WATCHLIST_ONLY",
    )
    data["ledger"]["session"] = str(c.day)
    for row in data["raw"].values():
        row.bars[-1].session = c.day
    header = c.seal(
        c.root / "watch.json", saved, datetime.fromisoformat(c.watch["recorded_at"])
    )
    data["saved"] = header["decision"]
    proof = c.seal(
        c.forward_path,
        {
            **c.proof,
            "watchlist_receipt_digest": header["receipt_digest"],
            "watchlist_digest": header["decision"]["digest"],
        },
        c.assessment_at,
    )["decision"]
    binding = {
        "close_receipt": "a" * 64,
        "schedule": {
            "target": str(c.following),
            "opening": c.opening.isoformat(),
            "digest": proof["digest"],
        },
    }
    evidence = binding, proof, header, c.assessment_at
    assert (
        review(**{**data, "ledger": None}, calendar_evidence=evidence)["decisions"]
        is None
    )
    evening = review(**data, calendar_evidence=evidence)
    assert evening["status"] == "SHADOW_EVENING"
    with pytest.raises(ValueError, match="changed calendar"):
        review(**data, prior=evening)
    brief = review(**data, prior=evening, calendar_evidence=evidence)
    assert brief["decisions"]["B"]["action"] == "BUY"
    assert data["saved"]["next_session"] is None
    with pytest.raises(ValueError, match="calendar evidence"):
        review(
            **data,
            calendar_evidence=(
                {"schedule": {**binding["schedule"], "target": "2026-12-21"}},
                proof,
                header,
                c.assessment_at,
            ),
        )


def test_blocked_account_keeps_independent_ledger_differences():
    data = example()
    data["blockers"] = ["PAYOUT_USAGE_UNVERIFIED", "standing_instruction"]
    data["cash"] += 0.01
    data["owned"]["A"].quantity += 1
    data["owned"]["A"].t1_quantity = 1
    data["owned"]["A"].isin = "OTHER"
    del data["owned"]["C"]
    data["owned"]["B"] = Row(quantity=1, t1_quantity=0, isin=data["roster"]["B"][0])
    result = review(**data)
    assert result["decisions"] is None
    assert set(result["reasons"]) == {
        "PAYOUT_USAGE_UNVERIFIED",
        "standing_instruction",
        "CASH_CEILING_UNRECONCILED",
        "HOLDINGS_UNRECONCILED",
        "ISSUER_IDENTITY_UNVERIFIED",
    }
    assert result["reconciliation"] == {
        "cash_ceiling_matches": False,
        "holdings_match": False,
        "differences": {
            "A": ["SHARES_DIFFER", "IDENTITY_UNVERIFIED", "UNSETTLED"],
            "B": ["ABSENT_FROM_LEDGER"],
            "C": ["ABSENT_FROM_BROKER"],
        },
    }


def test_matched_ceiling_never_clears_payout():
    data = example()
    data["blockers"] = ["PAYOUT_USAGE_UNVERIFIED"]
    result = review(**data)
    assert result["reconciliation"] == {
        "cash_ceiling_matches": True,
        "holdings_match": True,
        "differences": {},
    }
    assert result["decisions"] is None and result["reasons"] == data["blockers"]
    data["ledger"] = None
    assert all(x is None for x in review(**data)["reconciliation"].values())


def test_independent_preopen_separate_from_saved_evening():
    data = example()
    data["saved"]["next_session"] = None
    now = datetime.fromisoformat("2026-12-21T08:30:00+05:30")
    opening = now.replace(hour=9, minute=15)

    def run(stamp):
        return broker_context.broker_review.independent(
            data["saved"],
            *(
                data[k]
                for k in (
                    "diagnostic",
                    "roster",
                    "raw",
                    "cash",
                    "owned",
                    "flags",
                    "blockers",
                    "ledger",
                    "states",
                )
            ),
            observed=stamp,
            opening=opening,
            target=now.date(),
        )

    result = run(now)
    assert result["status"] == "INDEPENDENT_PREOPEN_RESEARCH" and result["orders"] == []
    assert result["decisions"]["B"]["action"] == "BUY"
    assert "receipt" not in result and data["saved"]["next_session"] is None
    assert review(**data)["decisions"] is None
    with pytest.raises(ValueError, match="independent session"):
        run(opening)
    data["ledger"] = None
    assert run(now)["decisions"] is None


def _manual_reader(monkeypatch, change):
    data = example()
    saved = data["saved"]
    saved["next_session"] = None
    stamp = datetime.fromisoformat("2026-12-21T03:00:00+00:00")
    opening = stamp.replace(minute=45)
    day = date.fromisoformat(saved["session"])
    target = stamp.date()
    b = broker_context
    r = b.research
    account = Row(account_id="fixture", identity_fingerprint="fixture")
    header = {"receipt_digest": "d" * 64}
    members = {i: (s, sector) for s, (i, sector) in data["roster"].items()}

    def retained(root, requested, historical, replay_calendar=None):
        assert replay_calendar is None
        assert requested == day and historical is True
        return retained_bars(day, members, data["raw"])

    monkeypatch.setattr(r, "_load_watch_inputs", retained)
    schedule = [(stamp, "verified", day, target, {day, target})]
    monkeypatch.setattr(r, "verified_paper_schedules", lambda _: schedule)
    monkeypatch.setattr(
        r,
        "paper_followup_calendar",
        lambda *_: {"state": "TRADING", "open": opening, "digests": ["verified"]},
    )
    monkeypatch.setattr(
        r, "paper_daily_source", lambda *a, **k: (None, saved, header, stamp, None)
    )
    monkeypatch.setattr(
        r,
        "paper_daily_morning",
        lambda *a, **k: {
            "status": "WATCHLIST_ONLY",
            "for_session": str(target),
            "confirmed_next_open": opening.isoformat(),
            "ranking": r.paper_ranked_report(saved, header),
        },
    )
    monkeypatch.setattr(r, "paper_daily_action_states", lambda *_: data["states"])
    monkeypatch.setattr(
        b.shadow, "_rebuild", lambda *_: (data["diagnostic"], members, data["raw"])
    )
    monkeypatch.setattr(b.broker_identity, "retained", lambda *_: ({}, None))
    monkeypatch.setattr(b, "list_accounts", lambda *_: [account])
    for name, h in data["owned"].items():
        h.symbol = name + "-EQ"
        h.last_price = 100
        h.current = h.quantity * 100
        h.pnl_pct = 0

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return opening if change == "cross_open" and client.calls >= 2 else stamp

    monkeypatch.setattr(b, "datetime", Clock)

    class Client:
        calls = 0

        def holdings(self):
            self.calls += 1
            return Row(
                rows=list(data["owned"].values()),
                limitations=(),
                retrieved_at=str(self.calls),
            )

        def positions(self):
            return Row(rows=[], limitations=())

        trades = positions

        def orders(self):
            return Row(
                rows=["new"] if change == "order" and self.calls > 1 else [],
                limitations=(),
            )

        def checked_gtt_rules(self):
            return Row(
                rows=["new"] if change == "gtt" and self.calls > 1 else [],
                limitations=(),
            )

        def funds_evidence(self):
            return Row(
                ceiling=data["cash"] + int(change == "cash" and self.calls > 1),
                limitations=(),
            )

    client = Client()
    monkeypatch.setattr(b, "AngelOneClient", Client)
    monkeypatch.setattr(b, "_open_client", lambda *_: (account, client))

    def run():
        return b.read(
            None,
            day,
            ledger=None if change == "no_ledger" else data["ledger"],
            fresh=True,
        )

    return run, client, opening


@pytest.mark.parametrize(
    "change", ["stable", "gtt", "order", "cash", "cross_open", "no_ledger"]
)
def test_manual_preopen_account_snapshot(monkeypatch, change):
    run, client, opening = _manual_reader(monkeypatch, change)
    if change in {"stable", "no_ledger"}:
        report = run()
        assert report["orders"] == [] and report["expires_at"] == opening.isoformat()
        assert report["review_mode"] == "INDEPENDENT_PREOPEN_RESEARCH"
        if change == "no_ledger":
            assert all(row["modeled_delta"] is None for row in report["company_review"])
        else:
            assert client.calls == 2
            assert report["portfolio_assessment"]["decisions"]["B"]["action"] == "BUY"
    else:
        with pytest.raises(ValueError, match="changed|crossed"):
            run()


@pytest.mark.parametrize("other", ["A", "C", None])
def test_issuer_overlap_never_becomes_new_company_buy(other):
    data = example()
    # B shares an issuer with a selected or off-list holding, or another
    # prospective purchase when neither A nor B is currently held.
    if other is None:
        del data["owned"]["A"]
        del data["ledger"]["allocations"]["5"]["book"]["A"]
    identity = "IN9" + data["roster"][other or "A"][0][3:7] + "01020"
    data["roster"]["B"] = (identity, "industry")
    data["saved"]["ranked_pool"][1]["isin"] = identity
    result = review(**data)
    assert result["status"] == "NOT_ASSESSED"
    assert result["reasons"] == ["ISSUER_RECONCILIATION_REQUIRED"]
    assert result["decisions"] is None and "receipt" not in result


def test_issuer_review_does_not_mask_other_blockers():
    data = example()
    data["ledger"] = None
    data["blockers"] = ["PAYOUT_USAGE_UNVERIFIED"]
    data["roster"]["B"] = ("IN9003A01020", "industry")
    data["saved"]["ranked_pool"][1]["isin"] = "IN9003A01020"
    result = review(**data)
    assert set(result["reasons"]) == {
        "ALLOCATION_LEDGER_MISSING",
        "PAYOUT_USAGE_UNVERIFIED",
        "ISSUER_RECONCILIATION_REQUIRED",
    }
