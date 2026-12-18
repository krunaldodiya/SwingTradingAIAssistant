"""Offline parity check for an already filtered sleeve. Never writes a paper receipt."""

from datetime import date, datetime
from decimal import Decimal
from math import isfinite
from re import fullmatch
from types import SimpleNamespace

import delivery_bear_hold
import delivery_costs as delivery
import portfolio_research as research


def preview(
    shortlist,
    industries,
    closes,
    holdings,
    cash,
    target_pct,
    *,
    extra_bps=0,
    pending_cash=0,
    valuation_only=None,
):
    if not 0 <= pending_cash <= cash:
        raise ValueError("invalid pending cash")
    if any(type(q) is not int or q <= 0 for q in holdings.values()):
        raise ValueError("unresolved paper holding")
    marks = {} if valuation_only is None else valuation_only
    if (
        not isinstance(marks, dict)
        or set(marks) != holdings.keys() - closes.keys()
        or set(marks).intersection(shortlist)
        or any(
            type(v) not in (float, int) or not isfinite(v) or v <= 0
            for v in marks.values()
        )
    ):
        raise ValueError("invalid valuation-only holdings")
    quoted = {s: q for s, q in holdings.items() if s in closes}
    # Inherit the same caps, close validation and turnover buffer as the sealed preview.
    report = research.paper_sleeve_preview(
        shortlist, industries, closes, quoted, cash, target_pct, bps=0
    )
    execution = delivery.DeliveryExecution([], {}, extra_bps=extra_bps)
    planner = execution.planner(research.buffer.buffered_plan)
    requested = {}
    values = closes | marks
    equity = cash + sum(q * values[s] for s, q in holdings.items())
    if marks:
        # Validated quotes above. Rebuild reductions using total marked equity.
        reductions, _ = research.buffer.buffered_plan(
            quoted,
            cash,
            dict.fromkeys(shortlist, target_pct / 1000),
            closes,
            equity,
            0,
            whole_shares=True,
            reserve_by_rank=True,
        )
        report["reductions"] = [
            {"symbol": s, "shares": q} for s, q in reductions.items()
        ]
        report["valuation_only"] = dict(marks)
    cash -= pending_cash
    report["sleeve_cash_before_inr"] = cash
    report["pending_cash_inr"] = pending_cash
    sells, buys = planner(
        quoted,
        cash,
        dict.fromkeys(shortlist, target_pct / 1000),
        closes,
        equity,
        0,
        whole_shares=True,
        reserve_by_rank=True,
        requested=requested,
    )
    if report["reductions"] != [{"symbol": s, "shares": q} for s, q in sells.items()]:
        raise ValueError("delivery reductions diverged")
    remaining = Decimal(str(cash))
    additions = []
    for symbol, (qty, limit) in buys.items():
        cost = delivery.buy_total(Decimal(str(limit)), qty, execution.stress)
        remaining -= cost
        if remaining < 0:
            raise ValueError("reservation exceeded paper cash")
        additions.append(
            {
                "symbol": symbol,
                "shares": qty,
                "maximum_modeled_open_inr": limit,
                "maximum_reserved_inr": float(cost),
            }
        )
    report.pop("modeled_round_trip_bps")
    report.update(
        tariff=delivery.TARIFF,
        extra_round_trip_bps=extra_bps,
        shadow_only=True,
        additions=additions,
        cash_after_reservation_inr=float(remaining),
        cash_reserved_inr=float(Decimal(str(cash)) - remaining),
        unreserved_demand={
            s: q - buys.get(s, (0, None))[0]
            for s, (q, _) in requested.items()
            if q > buys.get(s, (0, None))[0]
        },
    )
    return report


ORIGINAL = "rank-first-daily"
RETENTION = "rank-first-daily-weak-retention"


def targets(case, *, profile=None):
    if profile is not None and profile not in (ORIGINAL, RETENTION):
        raise ValueError("unknown delivery research profile")
    ranking = case["ranking"]
    industries = {name: values[1] for name, values in case["symbols"].items()}
    median = case["median_pct"]
    breadth = case["breadth_pct"]
    if (
        len(ranking) != len(set(ranking))
        or not all(industries.get(name) for name in ranking)
        or research.rotation.choose(ranking, industries) != case["shortlist"]
        or not 0 <= breadth <= 100
        or case["target_pct"] != (50 if breadth < 50 else 100)
        or median is None
        or not isfinite(median)
    ):
        raise ValueError("sealed daily selection mismatch")
    label = "bear" if median < -2 else "rally" if median > 2 else "sideways"
    veto = {
        name
        for name in case["holdings"]
        if case["action_states"].get(name) != "ACTION_COVERAGE_VERIFIED"
    }
    if veto:
        raise ValueError("held security requires action review")
    weights = research.daily_chronology_weights(
        (label, None, None, median),
        case["holdings"],
        dict.fromkeys(case["shortlist"], case["target_pct"] / 1000),
        ranking,
        industries,
        veto,
    )
    if profile == RETENTION:
        weights = delivery_bear_hold.adjust(
            median, case["holdings"], ranking, weights, industries, veto
        )
    return list(weights), next(iter(weights.values()), 0) * 1000


def evening(case, *, profile=None):
    """Rebuild a shadow reservation from upstream verified inputs, without storing orders."""

    names, exposure = targets(case, profile=profile)
    symbols = case["symbols"]
    book = case["holdings"]
    universe = set(names) | set(book)
    if (
        date.fromisoformat(case["following"]) <= date.fromisoformat(case["session"])
        or type(case["phase"]) is not int
        or case["phase"] not in research.rotation.PHASES
        or not all(
            fullmatch("[a-f0-9]{64}", case[key])
            for key in ("source_digest", "account_digest")
        )
        or not universe <= symbols.keys()
        or len({symbols[s][0] for s in universe}) != len(universe)
        or any(not fullmatch("IN[A-Z0-9]{10}", symbols[s][0]) for s in universe)
        or len(names) > 10
        or len(names) != len(set(names))
        or not 0 <= case["pending_cash"] <= case["cash"]
    ):
        raise ValueError("invalid sealed delivery inputs")
    eligible = [
        s for s in names if case["action_states"].get(s) == "ACTION_COVERAGE_VERIFIED"
    ]
    if set(book).intersection(set(names) - set(eligible)):
        raise ValueError("held security requires action review")
    plan = preview(
        eligible,
        {s: symbols[s][1] for s in universe},
        case["closes"],
        book,
        case["cash"],
        exposure,
        extra_bps=case["extra_bps"],
        pending_cash=case["pending_cash"],
        valuation_only=case.get("valuation_only"),
    )
    return {
        "schema": "delivery-shadow-v1" if profile is None else "delivery-shadow-v2",
        **({"profile": profile} if profile is not None else {}),
        "targets": names,
        "inputs": research.paper_digest(case),
        "plan": plan,
    }


def morning(receipt, case, updated_states, *, profile=None):
    """Reproduce the prior decision first. Missing or adverse evidence can only remove buys."""
    replay = evening(case, profile=profile)
    if research.paper_digest(receipt) != research.paper_digest(replay):
        raise ValueError("evening delivery mismatch")
    plan = replay["plan"]
    retained = [
        entry
        for entry in plan["additions"]
        if updated_states.get(entry["symbol"]) == "ACTION_COVERAGE_VERIFIED"
    ]
    return {
        "shadow_only": True,
        "evening_digest": research.paper_digest(receipt),
        **({"profile": profile} if profile is not None else {}),
        "additions": retained,
        "cash_reserved_inr": sum(entry["maximum_reserved_inr"] for entry in retained),
    }


def verify_source(saved, coverage, shortlist, pool, roster, archive):
    sources = saved["sources"]
    if (
        saved["shortlist"] != shortlist
        or saved.get("ranked_pool", pool) != pool
        or sources["member_source_sha256"] != roster
        or sources["bhavcopy_sha256"] != archive
        or any(
            sources[k] != coverage[k]
            for k in ("adjusted_bar_series_sha256", "breadth_pct")
        )
    ):
        raise ValueError("reconstructed inputs differ from retained decision")


def reconstruct(root, day):
    """Historical diagnostic only. Never substitute a reconstruction for a forward receipt."""
    saved = research.read_paper_replay(
        root / "paper-observations-v1" / "rank-first" / f"paper-rank-first-{day}.json"
    )
    if saved["session"] != str(day) or saved["status"] != "WATCHLIST_ONLY":
        raise ValueError("wrong paper session")
    return _rebuild(root, day, saved)[0]


def _rebuild(root, day, saved):
    members, raw, bars, warmup, archive = research.paper_watch_inputs(root, day)
    grid = tuple(date.fromisoformat(x) for x in warmup["warmup_sessions"])
    shortlist, coverage = research.paper_watch_selection(
        day, members, raw, bars, grid, include_ranked_pool=True
    )
    pool = coverage["ranked_pool"]
    verify_source(
        saved, coverage, shortlist, pool, warmup["roster_sha256"], archive.sha256
    )
    series = {
        name: research.study.w.prepare_symbol_series(
            [b for b in values if b.session >= grid[0]]
        )
        for name, values in bars.items()
    }
    sectors = dict(members.values())
    snapshot = SimpleNamespace(members=frozenset(sectors))
    panel = research.membership_cross_section(
        (
            series,
            (grid,),
            sectors,
            SimpleNamespace(snapshot_for=lambda _day: snapshot),
            (day,),
        )
    )
    orders = research.rotation.targets(panel, 0, raw_series=raw, peer_relative=True)
    ranking = [entry["symbol"] for entry in pool]
    if (
        list(orders["breadth"]) != shortlist
        or research.rotation.choose(ranking, sectors) != shortlist
    ):
        raise ValueError("replay selection mismatch")
    regime = research.daily_retention_decision_regimes(panel, [orders])[day]
    weights = research.daily_chronology_weights(
        regime, {}, orders["breadth"], ranking, sectors, set()
    )
    return (
        {
            "session": str(day),
            "historical_only": True,
            "source_digest": saved["digest"],
            "pool_sealed": "ranked_pool" in saved,
            "pool_digest": research.paper_digest(pool),
            "ranked": len(pool),
            "shortlisted": len(shortlist),
            "regime": regime,
            "empty_book_target_sum": sum(weights.values()),
            "observed_orders": None,
        },
        members,
        raw,
    )


def ranked_preview(root, day, calendar, cutoff, case, *, profile=None):
    """Offline only. Bind a supplied shadow account to a verified daily source."""
    _, saved, _, _, _ = research.paper_daily_source(
        root, day, calendar, cutoff, ranked_source=True
    )
    diagnostic, members, raw = _rebuild(root, day, saved)
    roster = {name: (isin, sector) for isin, (name, sector) in members.items()}
    return _bound_preview(saved, diagnostic, roster, raw, case, profile=profile)


def _bound_preview(
    saved, diagnostic, roster, raw, case, *, confirmed_session=None, profile=None
):
    if not diagnostic["pool_sealed"] or "ranked_pool" not in saved:
        raise ValueError("full ranked receipt required")
    research.verify_paper_ranked_pool(saved, roster)
    _, cohort, available, median = diagnostic["regime"]
    ranking = [r["symbol"] for r in saved["ranked_pool"]]
    required = set(ranking) | set(case["holdings"])
    if (
        not cohort
        or available != cohort
        or median is None
        or case["median_pct"] != median
        or case["breadth_pct"] != saved["sources"]["breadth_pct"]
        or case["target_pct"] != saved["policy_exposure"]["target_pct"]
        or case["session"] != saved["session"]
        or saved["next_session"] not in {None, case["following"]}
        or not case["following"]
        or case["following"] != (confirmed_session or saved["next_session"])
        or case["source_digest"] != saved["digest"]
        or case["ranking"] != ranking
        or case["shortlist"] != saved["shortlist"]
        or any(
            name not in roster
            or name not in case["symbols"]
            or tuple(case["symbols"][name]) != roster[name]
            for name in required
        )
        or any(
            name not in raw or case["closes"].get(name) != raw[name].bars[-1].close
            for name in set(case["shortlist"]) | set(case["holdings"])
        )
    ):
        raise ValueError("shadow inputs differ from verified daily evidence")
    return evening(case, profile=profile)


def _verified_forward(brief, retained, saved, following, cutoff):
    """Bind an independently confirmed next open to the unchanged evening decision."""
    evidence = brief.get("calendar_confirmation")
    if (
        not evidence
        or evidence["status"] != "CONFIRMED_PREOPEN"
        or evidence["confirmed_session"] != str(following)
        or retained.get("planned_next_session") != str(following)
        or not retained.get("forward_calendar_receipt_digest")
        or evidence["planned_receipt_digest"]
        != retained["forward_calendar_receipt_digest"]
        or evidence["confirmed_open"] != retained.get("planned_next_open")
        or evidence["confirmed_open"] != brief["confirmed_next_open"]
        or not datetime.fromisoformat(retained["recorded_at"])
        <= cutoff
        < datetime.fromisoformat(evidence["confirmed_open"])
        or retained["digest"] != brief["evening_digest"]
        or retained["watchlist_digest"] != saved["digest"]
        or brief["watchlist_digest"] != saved["digest"]
        or brief["ranking"]["ranked_pool"] != saved["ranked_pool"]
    ):
        raise ValueError("unverified forward link")
    return evidence["confirmed_session"]


def audit_cash_handoff(root, following, cutoff, *, extra_bps=0, profile=None):
    """Reprice a verified all-cash daily handoff offline. Never create or advance custody."""
    if cutoff.utcoffset() is None:
        raise ValueError("explicit timezone required")
    brief = research.paper_daily_morning(
        root, following, now=cutoff, retain=False, ranked_source=True
    )
    if brief["status"] not in {
        "CONFIRMED_NO_PAPER_ORDERS",
        "CONFIRMED_CONDITIONAL_PAPER_LIMITS",
    }:
        raise ValueError("missing sealed account")
    day = date.fromisoformat(brief["session"])
    directory = research.paper_daily_directory(root)
    retained = research.read_paper_daily_row(
        directory / f"evening-{day}.json", "evening", cutoff
    )
    at = datetime.fromisoformat(retained["recorded_at"])
    calendar = tuple(r for r in research.verified_paper_schedules(root) if r[0] <= at)
    _, saved, header, _, _ = research.paper_daily_source(
        root, day, calendar, at, ranked_source=True
    )
    confirmed = _verified_forward(brief, retained, saved, following, cutoff)
    seed_path = directory / "inception.json"
    seed = research.read_paper_daily_row(seed_path, "inception", cutoff)
    research.verify_paper_daily_link(
        retained, seed, research.paper_record_envelope(seed_path), saved, header
    )
    research.verify_retained_daily_cash(root, directory, seed, day, calendar, retained)
    diagnostic, members, raw = _rebuild(root, day, saved)
    roster = {name: (isin, sector) for isin, (name, sector) in members.items()}
    shortlist = saved["shortlist"]
    ids = {s: roster[s][0] for s in shortlist}
    states = research.paper_daily_action_states(root, ids, following, at)
    case = {
        "session": str(day),
        "following": confirmed,
        "phase": retained["review_phase"],
        "ranking": [r["symbol"] for r in saved["ranked_pool"]],
        "shortlist": shortlist,
        "symbols": roster,
        "closes": {s: raw[s].bars[-1].close for s in shortlist},
        "holdings": {},
        "cash": retained["sleeve_cash_inr"],
        "pending_cash": 0,
        "target_pct": saved["policy_exposure"]["target_pct"],
        "median_pct": diagnostic["regime"][-1],
        "breadth_pct": saved["sources"]["breadth_pct"],
        "action_states": states,
        "source_digest": saved["digest"],
        "account_digest": retained["digest"],
        "extra_bps": extra_bps,
    }
    shadow = _bound_preview(
        saved,
        diagnostic,
        roster,
        raw,
        case,
        confirmed_session=confirmed,
        profile=profile,
    )
    projection = morning(shadow, case, brief["action_states"], profile=profile)
    return {
        "shadow_only": True,
        "observed_purchases": 0,
        "evening_reconstruction": shadow,
        "projection": projection,
        "evening_states": states,
        "morning_states": brief["action_states"],
        "source_digest": saved["digest"],
        "account_digest": retained["digest"],
        "calendar_digest": retained["forward_calendar_receipt_digest"],
    }
