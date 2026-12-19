"""Derive simulated opening instructions from a sealed close and prior portfolio."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import delivery_decisions
import delivery_gap_calendar as gap
import delivery_membership_guard as membership
import delivery_paper_preview as shadow
import portfolio_research as engine

IST = ZoneInfo("Asia/Kolkata")
CLEAR = "ACTION_COVERAGE_VERIFIED"


def proposal(case, prior, link, source, values):
    phase = case["phase"]
    book = prior["allocations"][str(phase)]
    if (
        case["account_digest"] != link
        or case["session"] != prior["session"]
        or case["extra_bps"] != prior["cash_profile"]
        or case["cash"] != book["cash"]
        or case["holdings"] != book["book"]
        or case["pending_cash"] != 0
        or phase != prior["next_phase"]
    ):
        raise ValueError("unbound closing account")
    ids = {s: v[0] for s, v in case["symbols"].items()}
    held = {s for part in prior["allocations"].values() for s in part["book"]}
    if not held <= ids.keys() or any(
        ids.get(s) != prior["held_ids"].get(s) for s in held
    ):
        raise ValueError("unresolved holding identity")
    if any(case["action_states"].get(s) != CLEAR for s in held):
        raise ValueError("held action evidence incomplete")
    if set(values) != set(ids):
        raise ValueError("incomplete liquidity map")
    receipt = shadow.evening(case, profile=shadow.RETENTION)
    return {
        "account_receipt": link,
        "ranking_receipt": source,
        "case": case,
        "receipt": receipt,
        "prior_value": values,
    }


def allocation_orders(case, brief):
    result = {str(k): {"sells": {}, "buys": {}} for k in engine.rotation.PHASES}
    active = result[str(case["phase"])]
    active["sells"] = {r["symbol"]: r["shares"] for r in brief["reductions"]}
    active["buys"] = {
        r["symbol"]: [r["shares"], r["maximum_modeled_open_inr"]]
        for r in brief["additions"]
    }
    return result


def orders(evening, prior, link, updated, opening, evening_link):
    case = evening["case"]
    expected = proposal(
        case, prior, link, evening["ranking_receipt"], evening["prior_value"]
    )
    if any(
        engine.paper_digest(evening[k]) != engine.paper_digest(v)
        for k, v in expected.items()
    ):
        raise ValueError("invalid closing authority")
    if case["following"] != str(opening.astimezone(IST).date()):
        raise ValueError("wrong planned session")
    brief = delivery_decisions.project(
        shadow, evening["receipt"], case, updated, profile=shadow.RETENTION
    )
    result = allocation_orders(case, brief)
    ids = {s: v[0] for s, v in case["symbols"].items()}
    held = {s for part in prior["allocations"].values() for s in part["book"]}
    if any(updated.get(s) != CLEAR for s in held):
        raise ValueError("held security requires event reconciliation")
    return {
        "previous_receipt": link,
        "previous_session": prior["session"],
        "opening": opening.isoformat(),
        "cash_profile": prior["cash_profile"],
        "orders": result,
        "evening_receipt": evening_link,
        "action_states": updated,
        "ids": ids,
        "prior_value": evening["prior_value"],
        "events": {
            k: {}
            for k in ("actions", "locks", "blocked", "announced", "transfers", "bonus")
        },
    }


def verify(root, directory, previous_day, day, prior, link, morning, opening, reader):
    stamp = datetime.fromisoformat(morning["recorded_at"])
    evening, digest = reader(directory, previous_day, "close-plan", stamp)
    expected_close = bind_close(
        root,
        previous_day,
        prior,
        link,
        datetime.fromisoformat(evening["recorded_at"]),
        directory,
    )
    check_open(expected_close.get("forward"), evening, opening)
    if any(
        engine.paper_digest(evening[k]) != engine.paper_digest(v)
        for k, v in expected_close.items()
    ):
        raise ValueError("closing evidence differs")
    updated = engine.paper_daily_action_states(root, morning["ids"], day, stamp)
    body = orders(evening, prior, link, updated, opening, digest)
    expected = engine.seal_paper_daily_row("open-plan", day, stamp, **body)
    if engine.paper_digest(expected) != engine.paper_digest(morning):
        raise ValueError("morning decision differs from planner")


def forward_path(directory, day):
    return directory / f"paper-rank-first-forward-calendar-{day}.json"


def forward_binding(directory, day, watch, header, cutoff):
    proof = engine.read_paper_forward_receipt(
        forward_path(directory, day), available_by=cutoff
    )
    target, opening, _ = gap.validate(proof, watch, header, available_by=cutoff)
    if proof["session"] != str(day):
        raise ValueError("nonadjacent forward date")
    return {
        "digest": proof["digest"],
        "opening": opening.isoformat(),
        "target": str(target),
    }


def check_open(binding, evening, opening):
    if binding != evening.get("forward") or (
        binding is not None
        and (
            datetime.fromisoformat(binding["opening"]) != opening
            or binding["target"] != evening["case"]["following"]
        )
    ):
        raise ValueError("forward schedule differs from confirmed opening")


def closing_session(root, directory, day, schedule, saved, header, cutoff):
    """Resolve the next session only from evidence available at this close."""
    forward = None
    try:
        _, following = engine.paper_calendar_pair(root, day, calendar=schedule)
    except engine.AdjacentSessionUnavailable:
        if directory is None or not forward_path(directory, day).exists():
            raise
        forward = forward_binding(directory, day, saved, header, cutoff)
        following = date.fromisoformat(forward["target"])
        gap.check_calendar(root, schedule, day, cutoff)
        if (
            engine.paper_followup_calendar(root, schedule, following, cutoff)["state"]
            != "CALENDAR_UNKNOWN"
        ):
            raise
    return following, forward


def bind_close(root, day, prior, link, cutoff, directory=None):
    """Recompute the evening case from immutable public inputs and prior simulation."""
    schedule = tuple(r for r in engine.verified_paper_schedules(root) if r[0] <= cutoff)
    _, saved, header, _, _ = engine.paper_daily_source(
        root, day, schedule, cutoff, ranked_source=True
    )
    evidence = membership.require(root, day, saved)
    following, forward = closing_session(
        root, directory, day, schedule, saved, header, cutoff
    )
    with engine.replay_closing_inputs(root, day, schedule) as inputs:
        diagnostic, members, raw = shadow._rebuild(root, day, saved)
    roster, ids = closing_symbols(day, prior, saved, members, raw)
    ranking = [r["symbol"] for r in saved["ranked_pool"]]
    active = prior["allocations"][str(prior["next_phase"])]
    case = {
        "session": str(day),
        "following": str(following),
        "phase": prior["next_phase"],
        "account_digest": link,
        "source_digest": saved["digest"],
        "ranking": ranking,
        "shortlist": saved["shortlist"],
        "breadth_pct": saved["sources"]["breadth_pct"],
        "median_pct": diagnostic["regime"][-1],
        "target_pct": saved["policy_exposure"]["target_pct"],
        "cash": active["cash"],
        "holdings": active["book"],
        "pending_cash": 0,
        "extra_bps": prior["cash_profile"],
        "symbols": {s: list(roster[s]) for s in ids},
        "closes": {s: float(raw[s].bars[-1].close) for s in ids},
        "action_states": engine.paper_daily_action_states(root, ids, following, cutoff),
    }
    checked = shadow._bound_preview(
        saved,
        diagnostic,
        roster,
        raw,
        case,
        confirmed_session=str(following),
        profile=shadow.RETENTION,
    )
    values = _liquidity(inputs, day, following, ids)
    bound = proposal(case, prior, link, header["receipt_digest"], values)
    if engine.paper_digest(bound["receipt"]) != engine.paper_digest(checked):
        raise ValueError("planner drift")
    if evidence:
        bound["membership_check"] = evidence
    if forward:
        bound["forward"] = forward
    return bound


def liquidity(root, day, following, ids):
    return _liquidity(engine.paper_watch_inputs(root, day), day, following, ids)


def _liquidity(inputs, day, following, ids):
    if day >= following:
        raise ValueError("missing prior sessions")
    return closing_values(inputs, day, ids)


def closing_values(inputs, day, ids):
    """Last 20 completed sessions, including day. No future price or date."""
    members, _, bars, warmup, _ = inputs
    grid = [date.fromisoformat(d) for d in warmup["warmup_sessions"]][-20:]
    if len(grid) != 20 or grid[-1] != day or grid != sorted(set(grid)):
        raise ValueError("missing prior sessions")
    if any(members[i][0] != s for s, i in ids.items()):
        raise ValueError("liquidity identity mismatch")
    series = {
        s: engine.study.w.prepare_symbol_series(
            [b for b in bars[s] if grid[0] <= b.session <= day]
        )
        for s in ids
    }
    # A terminal key reads the rolling window after consuming the close.
    terminal = object()
    reference = engine.precommitted.prior_traded_value(series, (*grid, terminal))
    return {s: reference(s, terminal) for s in ids}


def closing_symbols(day, prior, saved, members, raw):
    roster = {name: (isin, industry) for isin, (name, industry) in members.items()}
    ranking = [r["symbol"] for r in saved["ranked_pool"]]
    needed = set(ranking) | {
        s for a in prior["allocations"].values() for s in a["book"]
    }
    if any(
        s not in raw or s not in roster or raw[s].bars[-1].session != day
        for s in needed
    ):
        raise ValueError("unverified allocation closing price")
    ids = {s: roster[s][0] for s in sorted(needed)}
    if len(roster) != len(members) or set(raw) != set(roster):
        raise ValueError("ambiguous closing inputs")
    return roster, ids


def close_context(inputs, day):
    """Recompute market context without selecting or ranking stocks again."""
    _, raw, bars, warmup, _ = inputs
    grid = tuple(date.fromisoformat(x) for x in warmup["warmup_sessions"])
    if (
        len(grid) != 241
        or tuple(sorted(set(grid))) != grid
        or grid[-1] != day
        or bars.keys() != raw.keys()
    ):
        raise ValueError("invalid closing inputs")
    digest = engine.paper_digest(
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
    series = {
        s: engine.study.w.prepare_symbol_series([b for b in v if b.session >= grid[0]])
        for s, v in bars.items()
    }
    liquid = {
        s
        for s, v in series.items()
        if engine.rotation.rotation_entry_index(v, grid, day, raw[s]) is not None
    }
    panel = series, (grid,), None, None, (day,)
    median = engine.daily_retention_decision_regimes(panel, [{"liquid": liquid}])[day][
        -1
    ]
    return digest, median


def verify_inputs(root, previous, day, prior, watch, evening, schedule):
    """Check sealed sizing evidence before the morning paper projection."""
    case = evening["case"]
    sources = watch["sources"]
    if any(row[0] > datetime.fromisoformat(evening["recorded_at"]) for row in schedule):
        raise ValueError("calendar later than closing evidence")
    with engine.replay_closing_inputs(root, previous, schedule) as inputs:
        members, raw, _, warmup, archive = inputs
        roster, ids = closing_symbols(previous, prior, watch, members, raw)
        digest, median = close_context(inputs, previous)
        values = _liquidity(inputs, previous, day, ids)
    if (
        watch["session"] != str(previous)
        or watch["next_session"] not in (None, str(day))
        or case["session"] != str(previous)
        or case["following"] != str(day)
        or warmup["roster_sha256"] != sources["member_source_sha256"]
        or archive.sha256 != sources["bhavcopy_sha256"]
        or digest != sources["adjusted_bar_series_sha256"]
        or median is None
        or median != case["median_pct"]
        or case["breadth_pct"] != sources["breadth_pct"]
        or case["target_pct"] != watch["policy_exposure"]["target_pct"]
        or case["symbols"] != {s: list(roster[s]) for s in ids}
        or case["closes"] != {s: float(raw[s].bars[-1].close) for s in ids}
        or evening["prior_value"] != values
        or case["action_states"]
        != engine.paper_daily_action_states(
            root, ids, day, datetime.fromisoformat(evening["recorded_at"])
        )
    ):
        raise ValueError("different closing inputs")
    return ids
