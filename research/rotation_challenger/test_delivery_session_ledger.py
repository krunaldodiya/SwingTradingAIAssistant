import base64
import hashlib
import json
from datetime import date, timedelta
from types import SimpleNamespace as Row

import delivery_session_ledger as ledger
import delivery_session_plan as planner
import delivery_session_runner as runner
import pytest
from test_delivery_paper_preview import sealed_case
from test_practical_gates import (  # noqa: F401
    default_ranked_weekend,
    forward_handoff,
    native_daily_paper,
)

from swing_trading_ai_assistant.market_data.schedule_evidence import (
    ExpectedSessionSchedule,
    ScheduleSession,
    canonical_schedule_bytes,
)


@pytest.mark.parametrize("late", [False, True, "altered"])
def test_retry_and_conflicting_archive(default_ranked_weekend, monkeypatch, late):  # noqa: F811
    fx = default_ranked_weekend
    root = fx.case.root
    directory = root / "simulation-test"
    directory.mkdir(mode=0o700)
    clock = fx.case.clock
    r = ledger.engine
    r.paper_daily_ranked_evening(root, fx.friday)
    prior, link = ledger.initialize_simulation(root, directory, fx.friday, extra=0)
    case = sealed_case()
    case.update(
        phase=0,
        cash=250000,
        pending_cash=0,
        session=str(fx.friday),
        following=str(fx.monday),
        account_digest=link,
    )
    evening = r.seal_paper_daily_row(
        "close-plan",
        fx.friday,
        clock.current,
        **planner.proposal(case, prior, link, "b" * 64, {"A": 1000000, "B": 1000000}),
    )
    r.retain_immutable_paper_record(
        directory / f"close-plan-{fx.friday}.json", evening, lambda p: None
    )
    evening, digest = ledger.receipt(directory, fx.friday, "close-plan", clock.current)
    clock.current = fx.monday_open - timedelta(minutes=5)
    updated = {**case["action_states"], "B": "KNOWN_ACTION_ON_NEXT_SESSION"}
    monkeypatch.setattr(
        planner,
        "bind_close",
        lambda *_: planner.proposal(
            case, prior, link, "b" * 64, {"A": 1000000, "B": 1000000}
        ),
    )
    monkeypatch.setattr(r, "paper_daily_action_states", lambda *_: updated)
    body = planner.orders(evening, prior, link, updated, fx.monday_open, digest)
    assert "B" not in body["orders"]["0"]["buys"]
    qty = body["orders"]["0"]["buys"]["A"][0]
    if late == "altered":
        body["orders"]["0"]["buys"]["A"][0] -= 1
    plan = r.seal_paper_daily_row("open-plan", fx.monday, clock.current, **body)
    if late is True:
        clock.current = fx.monday_open
    r.retain_immutable_paper_record(
        directory / f"open-plan-{fx.monday}.json", plan, lambda p: None
    )
    clock.current = fx.monday_open + timedelta(hours=8)
    archive = Row(
        sha256="d" * 64,
        invalid_keys=set(),
        rows=[Row(symbol="A", isin="INE001A01010", open=95.0, volume=100, series="EQ")],
    )
    previous_archive = r.paper_followup_archive
    monkeypatch.setattr(
        r,
        "paper_followup_archive",
        lambda *a: (
            {"state": "PRICE_VERIFIED", "archive": archive}
            if a[1] == fx.monday
            else previous_archive(*a)
        ),
    )

    def run(prior=fx.friday):
        return ledger.advance(root, directory, prior, fx.monday)

    path = directory / f"simulation-{fx.monday}.json"
    if late:
        with pytest.raises(
            ValueError, match="late" if late is True else "differs from planner"
        ):
            run()
        assert not path.exists()
        return
    with pytest.raises(ValueError, match="nonadjacent"):
        run(fx.friday - timedelta(days=1))
    result = run()
    # This settlement-only fixture supplies synthetic prices and a synthetic ranking.
    monkeypatch.setattr(ledger, "verified_close", lambda *_: body["ids"])
    assert qty == 200
    assert result[0]["allocations"]["0"]["book"] == {"A": int(1_000_000 * 0.005 / 95)}
    check_calendar_reads(root, directory, fx.monday, clock.current, result, monkeypatch)
    assert result[0]["next_phase"] == 5
    first = path.read_bytes()
    clock.current += timedelta(minutes=1)
    assert run() == result
    archive.sha256 = "e" * 64
    with pytest.raises(ValueError, match="conflicting"):
        run()
    assert path.read_bytes() == first
    with pytest.raises(ValueError, match="settlement differs"):
        ledger.account(root, directory, fx.monday, clock.current)
    archive.sha256 = "d" * 64
    for field in ("cash", "shares", "fills", "identity", "deferred"):
        envelope = json.loads(first)
        saved = envelope["decision"]
        allocation = saved["allocations"]["0"]
        if field == "cash":
            allocation["cash"] += 0.01
        elif field == "shares":
            allocation["book"]["A"] = qty
        elif field == "identity":
            saved["held_ids"]["A"] = "INE002A01010"
        elif field == "deferred":
            allocation["deferred"]["A"] = 1
        else:
            saved["fills"][0][4] = qty
        saved["digest"] = r.paper_digest(
            {k: v for k, v in saved.items() if k != "digest"}
        )
        envelope.pop("receipt_digest")
        envelope["receipt_digest"] = r.paper_digest(envelope)
        path.write_text(json.dumps(envelope))
        with pytest.raises(ValueError, match="settlement differs"):
            ledger.account(root, directory, fx.monday, clock.current)
    path.write_bytes(first)
    assert ledger.account(root, directory, fx.monday, clock.current) == result


@pytest.mark.parametrize("blocked", [True, False])
def test_plan_producer_reuses_close_without_new_selection(
    blocked,
    default_ranked_weekend,  # noqa: F811
    monkeypatch,
):
    fx = default_ranked_weekend
    root = fx.case.root
    r = ledger.engine
    monkeypatch.setattr(planner.gap, "capture", lambda *_: None)
    directory = root / runner.DIRECTORY
    directory.mkdir(mode=0o700)
    r.paper_daily_ranked_evening(root, fx.friday)
    prior, link = ledger.initialize_simulation(root, directory, fx.friday, extra=0)
    case = sealed_case()
    case.update(
        phase=0,
        cash=250000,
        pending_cash=0,
        session=str(fx.friday),
        following=str(fx.monday),
    )
    grid = [fx.friday - timedelta(days=i) for i in reversed(range(241))]
    members = {
        isin: (name, industry) for name, (isin, industry) in case["symbols"].items()
    }
    bars = {
        s: [r.study.w.DailyBar(d, p, p, p, p, 10000000) for d in grid]
        for s, p in case["closes"].items()
    }
    raw = {s: r.study.w.prepare_symbol_series(series) for s, series in bars.items()}
    warmup = {"warmup_sessions": list(map(str, grid)), "roster_sha256": "c" * 64}
    archive = Row(sha256="d" * 64)
    inputs = members, raw, bars, warmup, archive
    values = planner._liquidity(
        inputs, fx.friday, fx.monday, {s: v[0] for s, v in case["symbols"].items()}
    )
    case["median_pct"] = 0.0
    identity = r.paper_digest(
        [
            (
                s,
                [
                    (str(b.session), b.open, b.high, b.low, b.close, b.volume)
                    for b in bars[s]
                ],
            )
            for s in sorted(bars)
        ]
    )
    if blocked:
        case["action_states"] = dict.fromkeys(
            case["shortlist"], "ACTION_COVERAGE_UNVERIFIED"
        )
    expected = set() if blocked else {"A", "B"}
    calls = []

    def source(root, day, prior, link, cutoff, directory):
        calls.append(day)
        return planner.proposal(
            {**case, "account_digest": link},
            prior,
            link,
            "b" * 64,
            values,
        )

    monkeypatch.setattr(planner, "bind_close", source)
    original_source = r.paper_daily_source
    fx.case.clock.current += timedelta(seconds=1)
    decision_time = fx.case.clock.current
    watch = {
        "session": str(fx.friday),
        "next_session": str(fx.monday),
        "sources": {
            "member_source_sha256": warmup["roster_sha256"],
            "bhavcopy_sha256": archive.sha256,
            "breadth_pct": case["breadth_pct"],
            "adjusted_bar_series_sha256": identity,
        },
        "policy_exposure": {"target_pct": case["target_pct"]},
        "ranked_pool": [{"symbol": s} for s in case["ranking"]],
        "shortlist": case["shortlist"],
        "digest": case["source_digest"],
    }
    monkeypatch.setattr(
        r,
        "paper_daily_source",
        lambda *a, **kw: (
            (None, watch, {"receipt_digest": "b" * 64}, None, None)
            if a[3] == decision_time or a[3].date() == fx.monday
            else original_source(*a, **kw)
        ),
    )
    monkeypatch.setattr(
        r, "paper_daily_action_states", lambda *_: case["action_states"]
    )
    close = runner.report(root, fx.friday, morning=False)
    assert close["purchase_count"] == len(expected) and close["orders"] == []
    fx.case.clock.current = fx.monday_open - timedelta(minutes=5)
    monkeypatch.setattr(r, "_load_watch_inputs", lambda *_: inputs)
    monkeypatch.setattr(
        r, "paper_watch_selection", lambda *_a, **_kw: pytest.fail("new selection")
    )
    bars["A"].append(r.study.w.DailyBar(fx.monday, 1.0, 1.0, 1.0, 1.0, 1))
    path = directory / f"close-plan-{fx.friday}.json"
    original = path.read_bytes()
    check_missing_schedule(fx, directory, watch, decision_time, monkeypatch)
    for change in (
        "liquidity",
        "close",
        "action",
        "median_pct",
        "breadth_pct",
        "target_pct",
    ):
        envelope = json.loads(original)
        saved = envelope["decision"]
        if change == "liquidity":
            saved["prior_value"]["A"] += 1
        elif change == "close":
            saved["case"]["closes"]["A"] += 1
        elif change == "action":
            saved["case"]["action_states"]["A"] = "KNOWN_ACTION_ON_NEXT_SESSION"
        else:
            saved["case"][change] += 1
        saved["digest"] = r.paper_digest(
            {k: v for k, v in saved.items() if k != "digest"}
        )
        envelope.pop("receipt_digest")
        envelope["receipt_digest"] = r.paper_digest(envelope)
        path.write_text(json.dumps(envelope))
        with pytest.raises(ValueError, match="closing inputs"):
            ledger.plan_session(root, directory, fx.monday, morning=True)
        assert not (directory / f"open-plan-{fx.monday}.json").exists()
    path.write_bytes(original)
    archive.sha256 = "f" * 64
    with pytest.raises(ValueError, match="closing inputs"):
        ledger.plan_session(root, directory, fx.monday, morning=True)
    archive.sha256 = "d" * 64
    members["INE001A01010"] = ("A", "other")
    with pytest.raises(ValueError, match="closing inputs"):
        ledger.plan_session(root, directory, fx.monday, morning=True)
    members["INE001A01010"] = ("A", "industry")
    bars["B"][12] = r.study.w.DailyBar(grid[12], 1.0, 1.0, 1.0, 1.0, 1)
    with pytest.raises(ValueError, match="closing inputs"):
        ledger.plan_session(root, directory, fx.monday, morning=True)
    bars["B"][12] = r.study.w.DailyBar(grid[12], 101.0, 101.0, 101.0, 101.0, 10000000)
    conflict = directory / f"unassessed-open-{fx.monday}.json"
    conflict.touch()
    with pytest.raises(ValueError, match="conflicting opening evidence"):
        runner.report(root, fx.monday, morning=True)
    assert not (directory / f"open-plan-{fx.monday}.json").exists()
    conflict.unlink()
    _late_morning_notice(fx, directory, monkeypatch, before_save=True)
    first = ledger.plan_session(root, directory, fx.monday, morning=True)
    _late_morning_notice(fx, directory, monkeypatch, before_save=False)
    _rollback_before_saved_plan(fx, monkeypatch)
    brief = runner.report(root, fx.monday, morning=True)
    assert brief["purchase_count"] == len(expected) and brief["orders"] == []
    for report in (close, brief):
        assert report["blocked_target_count"] == (2 if blocked else 0)
        assert {r["symbol"] for r in report["selection"] if r["selected"]} == {"A", "B"}
    if not blocked:
        assert brief["companies"]["A"]["action"] == "BUY"
        assert close["companies"] == brief["companies"]
        assert close["exposure_at_close"] == brief["exposure_at_close"]
        assert close["issuer_conflicts"] == brief["issuer_conflicts"] == []
    assert first[0]["orders"]["0"]["buys"].keys() == expected
    assert first == ledger.plan_session(root, directory, fx.monday, morning=True)
    check_resealed_history(fx, directory, case, prior, link, monkeypatch)
    watch["ranked_pool"].reverse()
    with pytest.raises(ValueError, match="ranking"):
        ledger.plan_session(root, directory, fx.monday, morning=True)
    assert calls == [fx.friday]


def check_missing_schedule(fx, directory, watch, decision_time, monkeypatch):
    root = fx.case.root
    r = ledger.engine
    watch["next_session"] = None
    with pytest.raises(r.AdjacentSessionUnavailable):
        ledger.plan_session(root, directory, fx.monday, morning=True)
    assert not (directory / f"open-plan-{fx.monday}.json").exists()
    pair = r.paper_calendar_pair

    def calendar(root, day, *, morning=False, calendar=None):
        if day == fx.friday and not morning:
            assert all(item[0] <= decision_time for item in calendar)
            return fx.friday, fx.monday
        return pair(root, day, morning=morning, calendar=calendar)

    monkeypatch.setattr(r, "paper_calendar_pair", calendar)
    watch["next_session"] = str(fx.monday)
    conflict = directory / f"unassessed-{fx.friday}.json"
    conflict.touch()
    with pytest.raises(ValueError, match="conflicting closing evidence"):
        ledger.plan_session(root, directory, fx.monday, morning=True)
    conflict.unlink()


def check_resealed_history(fx, directory, case, prior, link, monkeypatch):
    r = ledger.engine
    root = fx.case.root
    path = directory / f"close-plan-{fx.friday}.json"
    original = path.read_bytes()
    # Rebuild every dependent receipt, including the opening and settlement digests.
    # A changed prior volume must still fail against the independent closing history.
    settled_at = fx.monday_open + timedelta(hours=8)
    opening_path = directory / f"open-plan-{fx.monday}.json"
    original_open = opening_path.read_bytes()
    for delta in (0, 1):
        close_env = json.loads(original)
        close_env["decision"]["prior_value"]["A"] += delta
        close_env["decision"].pop("digest")
        close_env["decision"]["digest"] = r.paper_digest(close_env["decision"])
        close_env.pop("receipt_digest")
        close_env["receipt_digest"] = r.paper_digest(close_env)
        path.write_text(json.dumps(close_env))
        open_env = json.loads(original_open)
        plan = open_env["decision"]
        plan["evening_receipt"] = close_env["receipt_digest"]
        plan["prior_value"]["A"] += delta
        plan.pop("digest")
        plan["digest"] = r.paper_digest(plan)
        open_env.pop("receipt_digest")
        digest = r.paper_digest(open_env)
        open_env["receipt_digest"] = digest
        opening_path.write_text(json.dumps(open_env))
        market = {
            "plan": digest,
            "ids": plan["ids"],
            "opens": case["closes"],
            "missing": {},
        }
        settlement = ledger._settlement(prior, link, plan, digest, fx.monday, market)
        row = r.seal_paper_daily_row("simulation", fx.monday, settled_at, **settlement)
        with monkeypatch.context() as context:
            context.setattr(
                ledger,
                "_opening_market",
                lambda *_, market=market: (
                    r.verified_paper_schedules(root),
                    fx.monday_open,
                    market,
                ),
            )
            args = root, directory, fx.friday, prior, link, fx.monday, row
            if delta:
                with pytest.raises(ValueError, match="closing inputs"):
                    ledger._verify_settlement(*args)
            else:
                ledger._verify_settlement(*args)
                conflict = directory / f"unassessed-open-{fx.monday}.json"
                conflict.symlink_to(directory / "missing")
                with pytest.raises(ValueError, match="conflicting opening evidence"):
                    ledger._verify_settlement(*args)
                conflict.unlink()
    path.write_bytes(original)
    opening_path.write_bytes(original_open)


def test_private_origin(default_ranked_weekend):  # noqa: F811
    fx = default_ranked_weekend
    root = fx.case.root
    directory = root / "private-test"
    directory.mkdir(mode=0o700)
    ledger.engine.paper_daily_ranked_evening(root, fx.friday)
    init = ledger.initialize_simulation
    with pytest.raises(ValueError, match="private current"):
        init(root, directory, fx.monday, extra=0)
    orphan = directory / "orphan"
    orphan.touch()
    with pytest.raises(ValueError, match="orphaned"):
        init(root, directory, fx.friday, extra=0)
    orphan.unlink()
    original = init(root, directory, fx.friday, extra=25)
    assert init(root, directory, fx.friday, extra=25) == original
    with pytest.raises(ValueError, match="different simulation origin"):
        init(root, directory, fx.friday, extra=0)


@pytest.mark.parametrize("missing_brief", [False, True])
def test_calendar_confirmation_cannot_invent_a_plan(
    missing_brief,
    default_ranked_weekend,  # noqa: F811
    monkeypatch,
):
    fx = default_ranked_weekend
    root = fx.case.root
    monkeypatch.setattr(planner.gap, "capture", lambda *_: None)
    directory = root / runner.DIRECTORY
    directory.mkdir(mode=0o700)
    r = ledger.engine
    r.paper_daily_ranked_evening(root, fx.friday)
    ledger.initialize_simulation(root, directory, fx.friday, extra=0)
    original = r.paper_calendar_pair

    def missing(*a, **kw):
        if not kw.get("morning"):
            raise r.AdjacentSessionUnavailable()
        return original(*a, **kw)

    monkeypatch.setattr(r, "paper_calendar_pair", missing)
    close, link = ledger.plan_session(root, directory, fx.friday, morning=False)
    assert close["status"] == "NOT_ASSESSED"
    fx.case.clock.current = fx.monday_open - timedelta(minutes=5)
    if missing_brief:
        with pytest.raises(ValueError, match="verified close"):
            ledger.advance(root, directory, fx.friday, fx.monday)
    else:
        conflict = directory / f"open-plan-{fx.monday}.json"
        conflict.symlink_to(directory / "missing")
        with pytest.raises(ValueError, match="conflicting opening evidence"):
            runner.report(root, fx.monday, morning=True)
        assert not (directory / f"unassessed-open-{fx.monday}.json").exists()
        conflict.unlink()
        brief, _ = ledger.plan_session(root, directory, fx.monday, morning=True)
        output = runner.report(root, fx.monday, morning=True)
        assert set(output["action_states"]) == set(close["shortlist"])
        assert output["purchase_count"] is None
        assert brief["evening_receipt"] == link
        assert brief["shortlist"] == close["shortlist"]
        assert brief["purchase_count"] is brief["orders"] is None
        assert not list(directory.glob("*-plan-*.json"))
        with pytest.raises(ValueError, match="verified open"):
            ledger.advance(root, directory, fx.friday, fx.monday)
    fx.case.clock.current = fx.monday_open + timedelta(hours=8)
    carried = ledger.advance(root, directory, fx.friday, fx.monday)
    check_calendar_reads(
        root, directory, fx.monday, fx.case.clock.current, carried, monkeypatch
    )
    assert carried[0]["purchase_count"] is None and carried[0]["fills"] == []
    if missing_brief:
        assert carried[0]["status"] == "NO_MORNING_RECEIPT_CASH_CARRY"
        assert carried[0]["morning_receipt"] is None
        assert carried[0]["evening_receipt"] == link
        assert carried[0]["calendar_receipts"]
        assert not list(directory.glob("unassessed-open-*"))
        broken = directory / f"unassessed-open-{fx.monday}.json"
        broken.write_text("{}")
        with pytest.raises(ValueError):
            ledger.account(root, directory, fx.monday, fx.case.clock.current)
        broken.unlink()
        with monkeypatch.context() as context:
            context.setattr(ledger, "plan_session", lambda *_a, **_kw: (close, link))
            report = runner.report(root, fx.monday, morning=False)
            assert report["prior_session_settlement"] == carried[0]["status"]
            assert report["purchase_count"] is None
    assert carried[0]["next_phase"] == 5
    assert sum(v["cash"] for v in carried[0]["allocations"].values()) == 1000000
    assert ledger.advance(root, directory, fx.friday, fx.monday) == carried
    (directory / f"open-plan-{fx.monday}.json").touch()
    with pytest.raises(ValueError, match="cash-only"):
        ledger.account(root, directory, fx.monday, fx.case.clock.current)


def test_replay_keeps_decision_close_after_later_downloads(monkeypatch):

    day = date(2026, 12, 18)
    following = day + timedelta(days=3)
    dates = [day - timedelta(days=i) for i in reversed(range(20))]
    bar = ledger.engine.study.w.DailyBar
    values = [bar(d, 90, 100, 80, 95, 1000) for d in dates]
    values.append(bar(following, 500, 600, 400, 550, 999999))
    source = (
        {"id": ("A", "sector")},
        {},
        {"A": values},
        {"warmup_sessions": list(map(str, dates))},
        None,
    )
    monkeypatch.setattr(ledger.engine, "_load_watch_inputs", lambda *_: source)
    with ledger.engine.replay_closing_inputs(None, day) as inputs:
        assert ledger.engine.paper_watch_inputs(None, day) is inputs
        assert ledger.engine.paper_watch_inputs(None, following) is source
    assert ledger.engine.paper_watch_inputs(None, day) is source
    assert inputs[2]["A"] == values[:-1]
    assert len(values) == 21
    assert planner._liquidity(inputs, day, following, {"A": "id"}) == {"A": 95000}


@pytest.mark.parametrize(
    "key,value", [("book", {"A": 1}), ("restricted", {"A": 1}), ("deferred", {"A": 1})]
)
def test_cash_only_carry_refuses_unsettled_or_held_state(tmp_path, key, value):
    day = date(2026, 12, 21)
    now = ledger.datetime(2026, 12, 21, 17, tzinfo=ledger.IST)
    prior = {
        "session": "2026-12-18",
        "held_ids": {},
        "allocations": {"0": {"book": {}, "restricted": {}, "deferred": {}}},
    }
    prior["allocations"]["0"][key] = value
    with pytest.raises(ValueError, match="cash-only"):
        ledger.idle_session(tmp_path, tmp_path, prior, "x", day, now)


def test_notice_conflict_survives_morning(default_ranked_weekend, monkeypatch):  # noqa: F811
    fx = default_ranked_weekend
    root = fx.case.root
    directory = root / runner.DIRECTORY
    directory.mkdir(mode=0o700)
    ledger.engine.paper_daily_ranked_evening(root, fx.friday)
    ledger.initialize_simulation(root, directory, fx.friday, extra=0)
    monkeypatch.setattr(planner.gap, "capture", lambda *_: None)
    monkeypatch.setattr(
        planner.membership, "changes", lambda day: ({"MISSING-STOCK"}, set())
    )
    monkeypatch.setattr(
        planner.membership,
        "_roster_check",
        lambda root, day, watch, a, r: planner.membership.compare(set(), a, r),
    )
    close, link = ledger.plan_session(root, directory, fx.friday, morning=False)
    assert close["reason"] == "MEMBERSHIP_NOTICE_CONFLICT"
    assert close["membership_check"]["missing_additions"] == ["MISSING-STOCK"]
    fx.case.clock.current = fx.monday_open - timedelta(minutes=5)
    out = runner.report(root, fx.monday, morning=True)
    assert out["reason"] == close["reason"]
    assert out["membership_check"] == close["membership_check"]
    assert out["purchase_count"] is None and out["orders"] == []
    assert not list(directory.glob("*-plan-*.json"))
    monkeypatch.setattr(planner.membership, "changes", lambda day: (set(), set()))
    with pytest.raises(ValueError, match="conflicting closing evidence"):
        ledger.plan_session(root, directory, fx.monday, morning=True)


def test_membership_notice_dates():
    guard = planner.membership
    adds, drops = guard.changes(date(2024, 3, 28))
    assert "IREDA" not in adds and "VGUARD" not in drops
    adds, drops = guard.changes(date(2026, 9, 30))
    assert "AETHER" in adds and drops
    assert guard.compare(adds | drops, adds, drops)["conflict"]
    matched = guard.compare(adds, adds, drops)
    assert not matched["coverage_proven"] and not matched["conflict"]
    assert guard.check(None, date(2026, 12, 18), {}) is None


def test_notice_check_uses_entire_bound_roster(tmp_path, monkeypatch):
    guard = planner.membership
    day = date(2026, 9, 30)
    blob = (
        "Symbol,ISIN Code,Series,Industry\n"
        + "".join(f"DUMMY{i},DUM{i:09d},BE,Example\n" for i in range(500))
    ).encode()
    raw = json.dumps(
        {
            "session": str(day),
            "retrieved_at": "2026-09-30T10:00:00+05:30",
            "nifty500_source_sha256": hashlib.sha256(blob).hexdigest(),
            "nifty500_source_csv_base64": base64.b64encode(blob).decode(),
        }
    ).encode()
    digest = hashlib.sha256(raw).hexdigest()
    directory = tmp_path / "universe_snapshots" / "same-session-nifty500"
    directory.mkdir(parents=True)
    path = directory / f"{digest}.json"
    path.write_bytes(raw)
    watch = {"session": str(day), "sources": {"member_source_sha256": digest}}
    monkeypatch.setattr(guard, "changes", lambda _: ({"DUMMY499"}, {"DUMMY12"}))
    check = guard.check(tmp_path, day, watch)
    assert check["missing_additions"] == []
    assert check["retained_removals"] == ["DUMMY12"]
    with pytest.raises(guard.RosterConflict):
        guard.require(tmp_path, day, watch)
    path.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="changed roster"):
        guard.check(tmp_path, day, watch)


def test_inactive_allocation_requires_close():
    day = date(2026, 12, 18)
    prior = {"allocations": {"0": {"book": {}}, "15": {"book": {"Z": 1}}}}
    watch = {"ranked_pool": [{"symbol": "A"}]}
    members = {"one": ("A", "industry"), "two": ("Z", "industry")}
    series = Row(bars=[Row(session=day)])
    with pytest.raises(ValueError, match="allocation closing price"):
        planner.closing_symbols(day, prior, watch, members, {"A": series})
    _, ids = planner.closing_symbols(
        day, prior, watch, members, {"A": series, "Z": series}
    )
    assert ids == {"A": "one", "Z": "two"}


def test_replay_uses_original_completed_scan_not_current_roster(tmp_path, monkeypatch):
    engine = ledger.engine
    day = date(2026, 12, 17)
    prior = {"id": ("A", "industry")}
    calls = []

    def retained(root, session):
        assert root == tmp_path and session == day
        calls.append(session)
        return prior, "d" * 64, "e" * 64

    def audit(root, session, members, digest, replay_calendar=None):
        assert replay_calendar is None
        assert members == {"id": "A"} and digest == "d" * 64 and session == day
        return {"status_counts": {}, "roster_sha256": digest}, {"A": []}, "a" * 64

    archive = Row(rows=[], invalid_keys=set(), sha256="a" * 64)
    monkeypatch.setattr(engine, "paper_member_evidence", retained)
    monkeypatch.setattr(engine, "_member_warmup", audit, raising=False)
    monkeypatch.setattr(
        engine,
        "NseBhavcopyProvider",
        lambda **kw: Row(_read_cached_session=lambda _: archive),
    )
    monkeypatch.setattr(
        engine.study.w,
        "load_provider_daily_bars",
        lambda *_a, **kw: pytest.fail("duplicate price read"),
    )
    with engine.replay_closing_inputs(tmp_path, day) as inputs:
        assert inputs[0] == prior and inputs[3]["roster_sha256"] == "d" * 64
        assert engine.paper_watch_inputs(tmp_path, day) is inputs
    assert calls == [day]
    with pytest.raises(FileNotFoundError):
        engine.paper_watch_inputs(tmp_path, day)


def test_replay_never_substitutes_missing_completed_scan(tmp_path, monkeypatch):
    engine = ledger.engine

    def missing(*_):
        raise ValueError("no completed scan")

    monkeypatch.setattr(engine, "paper_member_evidence", missing)
    with (
        pytest.raises(ValueError, match="no completed scan"),
        engine.replay_closing_inputs(tmp_path, date(2026, 12, 17)),
    ):
        pytest.fail("used a different roster")


@pytest.mark.parametrize(
    "kind,alternative",
    [
        ("close-plan", "unassessed"),
        ("unassessed", "close-plan"),
        ("open-plan", "unassessed-open"),
        ("unassessed-open", "open-plan"),
    ],
)
def test_receipt_conflict_on_retry_is_scoped_to_one_stage_and_day(
    tmp_path, kind, alternative
):
    now = ledger.engine.datetime.now(ledger.UTC)
    day = now.astimezone(ledger.IST).date()
    stage = "opening" if "open" in kind else "closing"
    (tmp_path / f"{alternative}-{day - timedelta(days=1)}.json").touch()
    other = "close-plan" if stage == "opening" else "open-plan"
    (tmp_path / f"{other}-{day}.json").touch()
    args = tmp_path, kind, day, {}, now, None
    original = ledger._retain_plan(*args)
    path = tmp_path / f"{kind}-{day}.json"
    before = path.read_bytes()
    conflict = tmp_path / f"{alternative}-{day}.json"
    conflict.symlink_to(tmp_path / "missing")
    with pytest.raises(ValueError, match=f"conflicting {stage} evidence"):
        ledger._retain_plan(*args)
    with pytest.raises(ValueError, match=f"conflicting {stage} evidence"):
        ledger.receipt(tmp_path, day, kind, ledger.engine.datetime.now(ledger.UTC))
    assert path.read_bytes() == before
    conflict.unlink()
    assert ledger._retain_plan(*args) == original


def check_calendar_reads(root, directory, day, cutoff, expected, monkeypatch):
    engine = ledger.engine
    records = tuple(engine.verified_paper_schedules(root))
    snapshots = []
    available = [records]

    def read(store):
        assert store == root
        snapshots.append(available[0])
        return available[0]

    with monkeypatch.context() as context:
        context.setattr(engine, "verified_paper_schedules", read)
        assert ledger.account(root, directory, day, cutoff) == expected
        assert snapshots == [records, records]
        available[0] = ()
        with pytest.raises(ValueError):
            ledger.account(root, directory, day, cutoff)
        assert snapshots[-1] == ()


def test_calendar_replaced_during_replay(default_ranked_weekend, monkeypatch):  # noqa: F811
    fx = default_ranked_weekend
    root = fx.case.root
    directory = root / runner.DIRECTORY
    directory.mkdir(mode=0o700)
    engine = ledger.engine
    engine.paper_daily_ranked_evening(root, fx.friday)
    expected = ledger.initialize_simulation(root, directory, fx.friday, extra=0)
    cutoff = fx.case.clock.current
    records = tuple(engine.verified_paper_schedules(root))
    extra = (cutoff, "a" * 64, fx.friday, fx.friday, frozenset())
    reads = iter([records, (*records, extra)])
    monkeypatch.setattr(engine, "verified_paper_schedules", lambda _: next(reads))
    with pytest.raises(ValueError, match="calendar changed during account replay"):
        ledger.account(root, directory, fx.friday, cutoff)
    later = (cutoff + timedelta(seconds=1), *extra[1:])
    reads = iter([records, (*records, later)])
    assert ledger.account(root, directory, fx.friday, cutoff) == expected


def test_replay_schedule_visibility_is_per_decision():
    stamp = ledger.datetime(2026, 12, 18, 17, tzinfo=ledger.IST)
    early = (stamp, "early")
    late = (stamp + timedelta(seconds=1), "late")
    assert ledger._calendar_at(None, stamp, (early, late)) == (early,)
    assert ledger._calendar_at(None, stamp, ()) == ()


def test_twenty_cash_transitions_read_calendar_twice(tmp_path, monkeypatch):
    """Synthetic sessions only. Exercise historical receipts without market prices."""
    root = tmp_path
    directory = root / "simulation"
    directory.mkdir(mode=0o700)
    cal = root / "calendar-schedules" / "sha256"
    cal.mkdir(parents=True)
    engine = ledger.engine

    class Clock(ledger.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.current.astimezone(tz)

    def source(root, day, *args, **kwargs):
        watch = {"shortlist": ["SYNTHETIC"], "digest": engine.paper_digest(str(day))}
        header = {"receipt_digest": engine.paper_digest(["fixture", str(day)])}
        return None, watch, header, None, None

    monkeypatch.setattr(engine, "datetime", Clock)
    monkeypatch.setattr(engine, "paper_daily_source", source)
    monkeypatch.setattr(planner.membership, "check", lambda *_: None)
    days = [date(2027, 2, 1) + timedelta(days=i) for i in range(21)]
    for i, d in enumerate(days):
        opening = ledger.datetime(d.year, d.month, d.day, 3, 45, tzinfo=ledger.UTC)
        Clock.current = opening + timedelta(hours=8)
        session = ScheduleSession(
            d, opening, opening + timedelta(hours=6, minutes=15), "REGULAR"
        )
        body = canonical_schedule_bytes(
            ExpectedSessionSchedule(
                3,
                "nse-upstox-composed-calendar",
                "composed-calendar@v1=" + "b" * 64,
                opening - timedelta(hours=1),
                "Asia/Kolkata",
                d,
                d,
                (session,),
                (),
            )
        )
        (cal / (hashlib.sha256(body).hexdigest() + ".json")).write_bytes(body)
        if not i:
            prior, link = ledger.initialize_simulation(root, directory, d, extra=0)
        else:
            body = ledger.idle_session(root, directory, prior, link, d, Clock.current)
            prior, link = ledger.publish(directory, d, body, Clock.current)
        _, watch, header, _, _ = source(root, d)
        ledger._retain_plan(
            directory,
            "unassessed",
            d,
            ledger._unassessed(root, d, watch, header, link),
            Clock.current,
            None,
        )

    assert not prior["fills"] and prior["purchase_count"] is None
    assert sum(a["cash"] for a in prior["allocations"].values()) == 1000000
    check_calendar_reads(
        root, directory, days[-1], Clock.current, (prior, link), monkeypatch
    )


def test_price_replay_rejects_calendar_after_original_close(tmp_path):
    stamp = ledger.datetime(2026, 12, 18, 17, tzinfo=ledger.IST)
    evening = {"case": {}, "recorded_at": stamp.isoformat()}
    schedule = [(stamp + timedelta(seconds=1), "later")]
    with pytest.raises(ValueError, match="calendar later"):
        planner.verify_inputs(
            tmp_path,
            stamp.date(),
            stamp.date() + timedelta(days=3),
            {},
            {"sources": {}},
            evening,
            schedule,
        )


def _late_morning_notice(fx, directory, monkeypatch, *, before_save):
    root = fx.case.root
    clock = fx.case.clock
    start = clock.current
    path = directory / f"open-plan-{fx.monday}.json"
    original = None if before_save else path.read_bytes()
    target, name = (
        (planner, "orders") if before_save else (runner, "company_projection")
    )
    wrapped = getattr(target, name)
    states = ledger.engine.paper_daily_action_states

    def delay(*a, **kw):
        value = wrapped(*a, **kw)
        clock.current = start + timedelta(seconds=2)
        return value

    def changed(store, ids, day, cutoff):
        result = states(store, ids, day, cutoff)
        if day == fx.monday and cutoff > start:
            return {**result, "A": "KNOWN_ACTION_ON_NEXT_SESSION"}
        return result

    with monkeypatch.context() as mp:
        mp.setattr(target, name, delay)
        mp.setattr(ledger.engine, "paper_daily_action_states", changed)
        with pytest.raises(ValueError, match="changed morning action"):
            runner.report(root, fx.monday, morning=True)
    clock.current = start
    if before_save:
        assert not path.exists()
    else:
        assert path.read_bytes() == original


@pytest.mark.parametrize("case", ["held", "at_open", "rollback", "stable"])
def test_morning_readback_includes_holdings_and_time_boundaries(
    tmp_path, monkeypatch, case
):
    day = date(2026, 12, 21)
    opening = ledger.datetime(2026, 12, 21, 9, 15, tzinfo=ledger.IST)
    start = opening - timedelta(minutes=3)
    states = {"A": planner.CLEAR, "OFF_LIST": planner.CLEAR}
    ids = {"A": "INE001A01010", "OFF_LIST": "INE002A01010"}
    plan = {"opening": opening.isoformat(), "ids": ids, "action_states": dict(states)}

    class Clock:
        current = start

        @classmethod
        def now(cls, tz):
            return cls.current.astimezone(tz)

    def observe(root, requested, target, cutoff):
        assert requested == ids and day == target and cutoff == start
        if case == "held":
            states["OFF_LIST"] = "KNOWN_ACTION_ON_NEXT_SESSION"
        elif case == "at_open":
            Clock.current = opening
        elif case == "rollback":
            Clock.current = start - timedelta(seconds=1)
        return states

    monkeypatch.setattr(ledger.engine, "datetime", Clock)
    monkeypatch.setattr(ledger.engine, "paper_daily_action_states", observe)
    args = tmp_path, day, plan, start
    if case == "stable":
        ledger.confirm_morning_actions(*args)
    else:
        with pytest.raises(ValueError, match="changed morning action|late projection"):
            ledger.confirm_morning_actions(*args)


def _rollback_before_saved_plan(fx, monkeypatch):
    clock = fx.case.clock
    stamp = clock.current
    original = ledger.plan_session
    projection = runner.company_projection

    def plan(*args, **kwargs):
        clock.current = stamp
        return original(*args, **kwargs)

    def rollback(*args, **kwargs):
        result = projection(*args, **kwargs)
        clock.current = stamp - timedelta(seconds=1)
        return result

    with monkeypatch.context() as mp:
        mp.setattr(ledger, "plan_session", plan)
        mp.setattr(runner, "company_projection", rollback)
        clock.current = stamp - timedelta(seconds=2)
        with pytest.raises(ValueError, match="invalid or late daily paper open-plan"):
            runner.report(fx.case.root, fx.monday, morning=True)
    clock.current = stamp
