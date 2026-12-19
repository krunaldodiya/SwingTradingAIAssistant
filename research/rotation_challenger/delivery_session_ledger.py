"""Isolated paper transitions. Never reads a broker or writes the scheduled account."""

import json
import os
from datetime import UTC, date, datetime
from math import isfinite
from zoneinfo import ZoneInfo

import delivery_session_plan as planner
import portfolio_research as engine
from delivery_open_projection import project

IST = ZoneInfo("Asia/Kolkata")
PHASES = (0, 5, 10, 15)


def _require_unique_plan(directory, day, kind):
    alternative = {
        "open-plan": "unassessed-open",
        "unassessed-open": "open-plan",
        "close-plan": "unassessed",
        "unassessed": "close-plan",
    }.get(kind)
    if alternative is None:
        return
    path = directory / f"{alternative}-{day}.json"
    if path.exists() or path.is_symlink():
        stage = "opening" if kind in ("open-plan", "unassessed-open") else "closing"
        raise ValueError(f"conflicting {stage} evidence")


def receipt(directory, day, kind, cutoff):
    _require_unique_plan(directory, day, kind)
    path = directory / f"{kind}-{day}.json"
    row = engine.read_paper_daily_row(path, kind, cutoff)
    envelope = engine.paper_record_envelope(path)
    assembled = datetime.fromisoformat(row["recorded_at"])
    if (
        envelope["decision"] != row
        or row["session"] != str(day)
        or assembled.astimezone(IST).date() != day
    ):
        raise ValueError("inconsistent settlement row")
    return row, envelope["receipt_digest"]


def unroll(previous, orders):
    states = []
    carry = {}
    if set(previous) != set(map(str, PHASES)) or set(orders) != set(previous):
        raise ValueError("incomplete paper account")
    for phase in PHASES:
        account = previous[str(phase)]
        plan = orders[str(phase)]
        states.append(
            {
                "sleeve": phase,
                "book": account["book"],
                "cash": account["cash"],
                "pending": (plan["sells"], plan["buys"]),
            }
        )
        restricted = {
            k: (date.fromisoformat(v[0]), v[1])
            for k, v in account["restricted"].items()
        }
        carry[phase] = {"deferred": account["deferred"], "restricted": restricted}
    return states, carry


def pack(result, carry):
    output = {}
    for phase, (cash, book) in result.items():
        held = carry[phase]
        output[str(phase)] = {
            "cash": cash,
            "book": book,
            "deferred": held["deferred"],
            "restricted": {
                s: [str(day), q] for s, (day, q) in held["restricted"].items()
            },
        }
    return output


def validate_inputs(root, directory, previous_day, day, schedule, opening):
    if (
        directory.is_symlink()
        or not directory.is_dir()
        or directory.stat().st_uid != os.geteuid()
        or directory.stat().st_mode & 0o077
    ):
        raise ValueError("private ledger directory required")
    if (
        opening.utcoffset() is None
        or opening.astimezone(IST).date() != day
        or not previous_day < day
    ):
        raise ValueError("wrong opening")
    if engine.paper_calendar_pair(None, day, morning=True, calendar=schedule) != (
        previous_day,
        day,
    ):
        raise ValueError("nonadjacent sessions")
    prior, link = account(root, directory, previous_day, opening)
    morning, digest = receipt(directory, day, "open-plan", opening)
    retained = datetime.fromisoformat(
        engine.paper_record_envelope(directory / f"open-plan-{day}.json")["recorded_at"]
    )
    if (
        retained >= opening
        or morning["previous_receipt"] != link
        or morning["opening"] != opening.isoformat()
        or morning["previous_session"] != str(previous_day)
        or morning["cash_profile"] != prior["cash_profile"]
    ):
        raise ValueError("late or inconsistent plan")
    planner.verify(
        root, directory, previous_day, day, prior, link, morning, opening, receipt
    )
    return prior, link, morning, digest


def _advance(root, directory, previous_day, day, schedule, opening, market):
    prior, link, morning, digest = validate_inputs(
        root, directory, previous_day, day, schedule, opening
    )
    now = engine.datetime.now(UTC)
    if (
        now.astimezone(IST).date() != day
        or now <= opening
        or market["session"] != str(day)
    ):
        raise ValueError("wrong observation session")
    body = _settlement(prior, link, morning, digest, day, market)
    return publish(directory, day, body, now)


def _settlement(prior, link, morning, digest, day, market):
    states, carry = unroll(prior["allocations"], morning["orders"])
    ids = morning["ids"]
    required = {
        s
        for state in states
        for side in (state["book"], *state["pending"])
        for s in side
    }
    if not required <= ids.keys() or market["plan"] != digest:
        raise ValueError("unbound instructions")
    if (
        ids != market["ids"]
        or len(set(ids.values())) != len(ids)
        or not all(ids.values())
    ):
        raise ValueError("security identity mismatch")
    values = morning["prior_value"]
    if set(values) != set(ids) or any(
        not isfinite(v) or v < 0 for v in values.values()
    ):
        raise ValueError("missing participation evidence")
    if set(market["opens"]) | set(market["missing"]) != set(ids) or set(
        market["opens"]
    ) & set(market["missing"]):
        raise ValueError("incomplete opening evidence")
    events = morning["events"]
    terms = tuple(
        events[k] for k in ("actions", "locks", "blocked", "announced", "transfers")
    )
    bonus = {s: (date.fromisoformat(d), q) for s, (d, q) in events["bonus"].items()}
    result, after, fills = project(
        states,
        day,
        carry,
        market["opens"],
        ids,
        lambda s, _: values[s],
        prior["cash_profile"],
        (*terms, bonus),
    )
    body = {
        "next_phase": PHASES[(PHASES.index(prior["next_phase"]) + 1) % len(PHASES)],
        "held_ids": {s: ids[s] for _, book in result.values() for s in book},
        "previous_receipt": link,
        "plan_receipt": digest,
        "market_digest": engine.paper_digest(market),
        "cash_profile": prior["cash_profile"],
        "allocations": pack(result, after),
        "fills": [[str(row[0]), *row[1:]] for row in fills],
    }
    return body


def publish(directory, day, body, now):
    path = directory / f"simulation-{day}.json"
    candidate = engine.seal_paper_daily_row("simulation", day, now, **body)
    if len(json.dumps(candidate, allow_nan=False)) > 126000:
        raise ValueError("oversized simulation")
    if not path.exists() and not path.is_symlink():
        try:
            engine.retain_immutable_paper_record(
                path,
                candidate,
                lambda p: engine.read_paper_daily_row(
                    p, "simulation", engine.datetime.now(UTC)
                ),
            )
        except ValueError:
            if not path.exists():
                raise
    saved, link = receipt(directory, day, "simulation", engine.datetime.now(UTC))
    expected = engine.seal_paper_daily_row(
        "simulation", day, datetime.fromisoformat(saved["recorded_at"]), **body
    )
    if engine.paper_digest(saved) != engine.paper_digest(expected):
        raise ValueError("conflicting settlement")
    return saved, link


def advance(root, directory, previous_day, day):
    if directory.resolve().is_relative_to((root / "paper-observations-v1").resolve()):
        raise ValueError("scheduled custody is not an isolated simulation")
    now = engine.datetime.now(UTC)
    blocked = directory / f"unassessed-open-{day}.json"
    unassessed = directory / f"unassessed-{previous_day}.json"
    if (
        blocked.exists()
        or blocked.is_symlink()
        or unassessed.exists()
        or unassessed.is_symlink()
    ):
        prior, link = account(root, directory, previous_day, now)
        body = idle_session(root, directory, prior, link, day, now)
        return publish(directory, day, body, now)
    row, digest = receipt(directory, day, "open-plan", now)
    schedule, opening, market = _opening_market(root, day, row, digest, now)
    return _advance(root, directory, previous_day, day, schedule, opening, market)


def _calendar_at(root, cutoff, history=None):
    """Restrict a verified account history to each decision's own timestamp."""
    records = engine.verified_paper_schedules(root) if history is None else history
    return tuple(r for r in records if r[0] <= cutoff)


def _opening_market(root, day, row, digest, now, history=None):
    cutoff = datetime.fromisoformat(row["recorded_at"])
    schedule = _calendar_at(root, cutoff, history)
    fact = engine.paper_followup_calendar(root, schedule, day, cutoff)
    if fact["state"] != "TRADING" or not any(
        r[0].astimezone(IST).date() == day and r[1] in fact["digests"] for r in schedule
    ):
        raise ValueError("unverified morning calendar")
    actual = engine.paper_followup_calendar(
        root, _calendar_at(root, now, history), day, now
    )
    if (
        actual.get("open") != fact["open"]
        or actual["close"] != fact["close"]
        or now < actual["close"]
    ):
        raise ValueError("session changed or incomplete")
    archive = engine.paper_followup_archive(
        engine.NseBhavcopyProvider(storage_root=root), day, actual["close"], now
    )
    if archive["state"] != "PRICE_VERIFIED":
        raise ValueError("unverified archive")
    market = {
        "session": str(day),
        "ids": row["ids"],
        "plan": digest,
        "archive": archive["archive"].sha256,
        "schedules": fact["digests"],
        "opens": {},
        "missing": {},
    }
    for s, isin in row["ids"].items():
        status, quote = engine.paper_followup_quote(archive, s, isin)
        if quote is not None:
            market["opens"][s] = float(quote.open)
        elif status in {"INSTRUMENT_NOT_TRADED", "INSTRUMENT_PRICE_MISSING"}:
            market["missing"][s] = status
        else:
            raise ValueError("ambiguous opening price")
    return schedule, fact["open"], market


def _retain_plan(directory, kind, day, body, now, before):
    _require_unique_plan(directory, day, kind)
    path = directory / f"{kind}-{day}.json"
    row = engine.seal_paper_daily_row(kind, day, now, **body)
    if len(json.dumps(row, allow_nan=False)) > 126000:
        raise ValueError("oversized plan")
    if not path.exists() and not path.is_symlink():
        engine.retain_immutable_paper_record(
            path,
            row,
            lambda p: engine.read_paper_daily_row(p, kind, engine.datetime.now(UTC)),
            before=before,
        )
    saved, digest = receipt(directory, day, kind, engine.datetime.now(UTC))
    expected = engine.seal_paper_daily_row(
        kind, day, datetime.fromisoformat(saved["recorded_at"]), **body
    )
    if engine.paper_digest(expected) != engine.paper_digest(saved):
        raise ValueError("conflicting simulation plan")
    return saved, digest


def _unassessed(root, day, watch, header, link):
    check = planner.membership.check(root, day, watch)
    conflict = check and check["conflict"]
    return {
        "status": "NOT_ASSESSED",
        "reason": "MEMBERSHIP_NOTICE_CONFLICT"
        if conflict
        else "NEXT_SESSION_UNVERIFIED_AT_CLOSE",
        **({"membership_check": check} if check else {}),
        "account_receipt": link,
        "ranking_receipt": header["receipt_digest"],
        "source_digest": watch["digest"],
        "shortlist": watch["shortlist"],
        "purchase_count": None,
        "orders": None,
    }


def _capture_schedule(root, directory, day, now):
    grid = planner.gap.dates(day)
    if not grid:
        return now
    target = grid[-1]
    paths = [
        planner.forward_path(directory, day),
        directory / f"unassessed-{day}.json",
        directory / f"close-plan-{day}.json",
    ]
    if target not in engine._DECEMBER_CM_TRADE_NUMBERS or any(
        p.exists() or p.is_symlink() for p in paths
    ):
        return now
    schedule = tuple(r for r in engine.verified_paper_schedules(root) if r[0] <= now)
    if (
        engine.paper_followup_calendar(root, schedule, target, now)["state"]
        != "CALENDAR_UNKNOWN"
    ):
        return now
    _, watch, header, _, _ = engine.paper_daily_source(
        root, day, schedule, now, ranked_source=True
    )
    try:
        if len(grid) > 1:
            planner.gap.check_calendar(root, schedule, day, now)
            planner.gap.capture(root, directory, day, watch, header)
        else:
            engine.retain_paper_forward_receipt(root, directory, day, watch, header)
    except (OSError, ValueError):
        if paths[0].exists() or paths[0].is_symlink():
            raise
    stamp = engine.datetime.now(UTC)
    if stamp < now or stamp.astimezone(IST).date() != day:
        raise ValueError("forward acquisition crossed decision date")
    return stamp


def verified_close(
    root, directory, previous, day, prior, evening, opening, history=None
):
    """Verify evening authority independently of the morning and settlement records."""
    cutoff = datetime.fromisoformat(evening["recorded_at"])
    saved, digest = receipt(directory, previous, "simulation", cutoff)
    conflict = directory / f"unassessed-{previous}.json"
    if (
        saved != prior
        or digest != evening["account_receipt"]
        or conflict.exists()
        or conflict.is_symlink()
    ):
        raise ValueError("inconsistent closing account")
    schedule = _calendar_at(root, cutoff, history)
    _, watch, header, _, _ = engine.paper_daily_source(
        root, previous, schedule, cutoff, ranked_source=True
    )
    following, binding = planner.closing_session(
        root, directory, previous, schedule, watch, header, cutoff
    )
    path = planner.forward_path(directory, previous)
    if following != day or path.is_symlink() or (binding is None and path.exists()):
        raise ValueError("inconsistent closing calendar")
    planner.check_open(binding, evening, opening)
    case = evening["case"]
    if (
        planner.membership.require(root, previous, watch)
        != evening.get("membership_check")
        or evening["ranking_receipt"] != header["receipt_digest"]
        or case["source_digest"] != watch["digest"]
        or case["ranking"] != [r["symbol"] for r in watch["ranked_pool"]]
        or case["shortlist"] != watch["shortlist"]
    ):
        raise ValueError("different closing ranking")
    return planner.verify_inputs(root, previous, day, prior, watch, evening, schedule)


def confirm_morning_actions(root, day, plan, started):
    """Check the decision again without changing its original observation time."""
    cutoff = engine.datetime.now(UTC)
    opening = datetime.fromisoformat(plan["opening"])
    if cutoff < started or cutoff.astimezone(IST).date() != day or cutoff >= opening:
        raise ValueError("late projection or invalid morning clock")
    observed = engine.paper_daily_action_states(root, plan["ids"], day, cutoff)
    if observed != plan["action_states"]:
        raise ValueError("changed morning action evidence")
    finished = engine.datetime.now(UTC)
    if not cutoff <= finished < opening:
        raise ValueError("late projection or invalid morning clock")


def plan_session(root, directory, day, *, morning):
    now = engine.datetime.now(UTC)
    if (
        directory.resolve().is_relative_to((root / "paper-observations-v1").resolve())
        or directory.is_symlink()
        or not directory.is_dir()
        or directory.stat().st_uid != os.geteuid()
        or directory.stat().st_mode & 0o077
        or now.astimezone(IST).date() != day
    ):
        raise ValueError("unsafe simulation plan destination or day")
    if not morning:
        prior, link = account(root, directory, day, now)
        try:
            now = _capture_schedule(root, directory, day, now)
            body = planner.bind_close(root, day, prior, link, now, directory)
        except (engine.AdjacentSessionUnavailable, planner.membership.RosterConflict):
            schedule = tuple(
                r for r in engine.verified_paper_schedules(root) if r[0] <= now
            )
            _, watch, header, _, _ = engine.paper_daily_source(
                root, day, schedule, now, ranked_source=True
            )
            body = _unassessed(root, day, watch, header, link)
            if (directory / f"close-plan-{day}.json").exists():
                raise ValueError("existing closing decision") from None
            return _retain_plan(directory, "unassessed", day, body, now, None)
        if (directory / f"unassessed-{day}.json").exists():
            raise ValueError("existing unassessed close")
        return _retain_plan(directory, "close-plan", day, body, now, None)
    schedule = tuple(r for r in engine.verified_paper_schedules(root) if r[0] <= now)
    previous, _ = engine.paper_calendar_pair(root, day, morning=True, calendar=schedule)
    fact = engine.paper_followup_calendar(root, schedule, day, now)
    if (
        fact["state"] != "TRADING"
        or now >= fact["open"]
        or not any(
            stamp.astimezone(IST).date() == day and digest in fact["digests"]
            for stamp, digest, *_ in schedule
        )
    ):
        raise ValueError("missing current pre-open confirmation")
    prior, link = account(root, directory, previous, now)
    if (directory / f"unassessed-{previous}.json").exists():
        close_path = directory / f"close-plan-{previous}.json"
        if close_path.exists() or close_path.is_symlink():
            raise ValueError("conflicting closing evidence")
        _, watch, header, _, _ = engine.paper_daily_source(
            root, previous, schedule, now, ranked_source=True
        )
        blocked, digest = receipt(directory, previous, "unassessed", now)
        stamp = datetime.fromisoformat(blocked["recorded_at"])
        body = _unassessed(root, previous, watch, header, link)
        if (
            directory / f"close-plan-{previous}.json"
        ).exists() or blocked != engine.seal_paper_daily_row(
            "unassessed", previous, stamp, **body
        ):
            raise ValueError("conflicting closing evidence")
        return _retain_plan(
            directory,
            "unassessed-open",
            day,
            {**body, "evening_receipt": digest, "confirmed_session": str(day)},
            now,
            fact["open"],
        )
    evening, digest = receipt(directory, previous, "close-plan", now)
    ids = verified_close(root, directory, previous, day, prior, evening, fact["open"])
    updated = engine.paper_daily_action_states(root, ids, day, now)
    body = planner.orders(evening, prior, link, updated, fact["open"], digest)
    confirm_morning_actions(root, day, body, now)
    return _retain_plan(directory, "open-plan", day, body, now, fact["open"])


def _initial_body(watch, header, extra):
    if type(extra) is not int or extra not in (0, 25):
        raise ValueError("invalid simulation cost setting")
    return {
        "allocations": {
            str(k): {"cash": 250000, "book": {}, "deferred": {}, "restricted": {}}
            for k in PHASES
        },
        "held_ids": {},
        "next_phase": PHASES[0],
        "cash_profile": extra,
        "ranking_receipt": header["receipt_digest"],
        "watchlist_digest": watch["digest"],
    }


def _origin(root, directory, cutoff, history=None):
    path = directory / "origin.json"
    seed = engine.read_paper_daily_row(path, "origin", cutoff)
    stamp = datetime.fromisoformat(seed["recorded_at"])
    day = date.fromisoformat(seed["session"])
    if stamp.astimezone(IST).date() != day:
        raise ValueError("wrong simulation origin date")
    calendar = _calendar_at(root, stamp, history)
    _, watch, header, _, _ = engine.paper_daily_source(
        root, day, calendar, stamp, ranked_source=True
    )
    body = _initial_body(watch, header, seed["cash_profile"])
    if (
        engine.seal_paper_daily_row("origin", day, stamp, **body)["digest"]
        != seed["digest"]
    ):
        raise ValueError("unverified simulation origin")
    return day, body, engine.paper_record_envelope(path)["receipt_digest"]


def initialize_simulation(root, directory, day, *, extra):
    """Explicit isolated research inception only. Never called by a scheduled job."""
    now = engine.datetime.now(UTC)
    if (
        directory.resolve().is_relative_to((root / "paper-observations-v1").resolve())
        or directory.is_symlink()
        or not directory.is_dir()
        or directory.stat().st_uid != os.geteuid()
        or directory.stat().st_mode & 0o077
        or day != now.astimezone(IST).date()
    ):
        raise ValueError("private current simulation required")
    path = directory / "origin.json"
    if not path.exists() and not path.is_symlink():
        if any(directory.iterdir()):
            raise ValueError("orphaned simulation files")
        calendar = tuple(
            r for r in engine.verified_paper_schedules(root) if r[0] <= now
        )
        _, watch, header, _, _ = engine.paper_daily_source(
            root, day, calendar, now, ranked_source=True
        )
        row = engine.seal_paper_daily_row(
            "origin", day, now, **_initial_body(watch, header, extra)
        )
        engine.retain_immutable_paper_record(
            path,
            row,
            lambda p: engine.read_paper_daily_row(
                p, "origin", engine.datetime.now(UTC)
            ),
        )
    anchor, body, digest = _origin(root, directory, engine.datetime.now(UTC))
    if anchor != day or type(extra) is not int or body["cash_profile"] != extra:
        raise ValueError("different simulation origin")
    return publish(
        directory, day, {**body, "origin_receipt": digest}, engine.datetime.now(UTC)
    )


def _verify_settlement(root, directory, prior_day, prior, link, day, row, history=None):
    """Recompute from the archived decision and market as of settlement, without reranking."""
    stamp = datetime.fromisoformat(row["recorded_at"])
    plan, digest = receipt(directory, day, "open-plan", stamp)
    cutoff = datetime.fromisoformat(plan["recorded_at"])
    evening, evening_link = receipt(directory, prior_day, "close-plan", cutoff)
    schedule, opening, market = _opening_market(root, day, plan, digest, stamp, history)
    retained = datetime.fromisoformat(
        engine.paper_record_envelope(directory / f"open-plan-{day}.json")["recorded_at"]
    )
    if retained >= opening or engine.paper_calendar_pair(
        root, day, morning=True, calendar=schedule
    ) != (prior_day, day):
        raise ValueError("late or nonadjacent simulation plan")
    ids = verified_close(
        root, directory, prior_day, day, prior, evening, opening, history
    )
    if ids != plan["ids"]:
        raise ValueError("simulation identifiers changed")
    updated = engine.paper_daily_action_states(root, ids, day, cutoff)
    body = planner.orders(evening, prior, link, updated, opening, evening_link)
    expected = engine.seal_paper_daily_row("open-plan", day, cutoff, **body)
    if plan["digest"] != expected["digest"]:
        raise ValueError("simulation opening decision changed")
    settlement = _settlement(prior, link, plan, digest, day, market)
    expected = engine.seal_paper_daily_row("simulation", day, stamp, **settlement)
    if row["digest"] != expected["digest"]:
        raise ValueError("simulation settlement differs from replay")


def account(root, directory, day, cutoff):
    calendar = _calendar_at(root, cutoff)
    anchor, body, digest = _origin(root, directory, cutoff, calendar)
    _, _, days = engine.paper_daily_phase(calendar, day, {"session": str(anchor)})
    if days[-1] != day:
        raise ValueError("not a simulated trading session")
    schedule = engine.daily_rank_first_schedule(days)
    previous = None
    prior_day = prior_row = None
    for current in days:
        row, link = receipt(directory, current, "simulation", cutoff)
        if current == anchor:
            expected = engine.seal_paper_daily_row(
                "simulation",
                anchor,
                datetime.fromisoformat(row["recorded_at"]),
                **body,
                origin_receipt=digest,
            )
            if row["digest"] != expected["digest"]:
                raise ValueError("starting portfolio changed")
        elif row.get("status") in (
            "UNASSESSED_CASH_CARRY",
            "NO_MORNING_RECEIPT_CASH_CARRY",
        ):
            stamp = datetime.fromisoformat(row["recorded_at"])
            idle = idle_session(
                root, directory, prior_row, previous, current, stamp, calendar
            )
            if row != engine.seal_paper_daily_row("simulation", current, stamp, **idle):
                raise ValueError("changed cash carry")
        else:
            _verify_settlement(
                root, directory, prior_day, prior_row, previous, current, row, calendar
            )
            if (
                row["next_phase"] != schedule[current]
                or row["cash_profile"] != body["cash_profile"]
            ):
                raise ValueError("simulation chain mismatch")
        previous = link
        prior_day, prior_row = current, row
    if _calendar_at(root, cutoff) != calendar:
        raise ValueError("calendar changed during account replay")
    return row, link


def idle_session(root, directory, prior, link, day, now, history=None):
    """A sealed non-decision can carry cash only, with no valuation or fill inference."""
    previous = date.fromisoformat(prior["session"])
    paths = (
        directory / f"close-plan-{previous}.json",
        directory / f"open-plan-{day}.json",
    )
    if (
        now.astimezone(IST).date() != day
        or prior["held_ids"]
        or any(p.exists() or p.is_symlink() for p in paths)
        or any(
            b["book"] or b["restricted"] or b["deferred"]
            for b in prior["allocations"].values()
        )
    ):
        raise ValueError("cash-only continuity unavailable")
    schedule = _calendar_at(root, now, history)
    path = directory / f"unassessed-open-{day}.json"
    missing = not path.exists() and not path.is_symlink()
    if missing:
        stamp = now
        early = schedule
        brief_link = None
        fact = engine.paper_followup_calendar(root, schedule, day, now)
        if (
            fact["state"] != "TRADING"
            or now <= fact["close"]
            or not any(
                t.astimezone(IST).date() == day and digest in fact["digests"]
                for t, digest, *_ in schedule
            )
            or engine.paper_calendar_pair(root, day, morning=True, calendar=schedule)
            != (previous, day)
        ):
            raise ValueError("missing morning requires verified close")
    else:
        brief, brief_link, stamp, early = _idle_morning(
            root, directory, previous, day, schedule, now
        )
    row, digest = receipt(directory, previous, "unassessed", stamp)
    closed = datetime.fromisoformat(row["recorded_at"])
    _, watch, header, _, _ = engine.paper_daily_source(
        root,
        previous,
        tuple(r for r in early if r[0] <= closed),
        closed,
        ranked_source=True,
    )
    body = _unassessed(root, previous, watch, header, link)
    if row != engine.seal_paper_daily_row("unassessed", previous, closed, **body) or (
        not missing
        and brief
        != engine.seal_paper_daily_row(
            "unassessed-open",
            day,
            stamp,
            **body,
            evening_receipt=digest,
            confirmed_session=str(day),
        )
    ):
        raise ValueError("unbound non-decision")
    return {
        "status": "NO_MORNING_RECEIPT_CASH_CARRY"
        if missing
        else "UNASSESSED_CASH_CARRY",
        **(
            {"evening_receipt": digest, "calendar_receipts": sorted(fact["digests"])}
            if missing
            else {}
        ),
        "previous_receipt": link,
        "morning_receipt": brief_link,
        "cash_profile": prior["cash_profile"],
        "allocations": prior["allocations"],
        "held_ids": {},
        "next_phase": PHASES[(PHASES.index(prior["next_phase"]) + 1) % len(PHASES)],
        "fills": [],
        "purchase_count": None,
    }


def _idle_morning(root, directory, previous, day, schedule, now):
    try:
        brief, brief_link = receipt(directory, day, "unassessed-open", now)
    except (KeyError, TypeError) as exc:
        raise ValueError("invalid morning receipt") from exc
    stamp = datetime.fromisoformat(brief["recorded_at"])
    early = tuple(r for r in schedule if r[0] <= stamp)
    fact = engine.paper_followup_calendar(root, early, day, stamp)
    current = engine.paper_followup_calendar(root, schedule, day, now)
    written = datetime.fromisoformat(
        engine.paper_record_envelope(directory / f"unassessed-open-{day}.json")[
            "recorded_at"
        ]
    )
    if (
        fact["state"] != "TRADING"
        or current["state"] != "TRADING"
        or not stamp <= written < fact["open"]
        or now <= current["close"]
        or (fact["open"], fact["close"]) != (current["open"], current["close"])
        or not any(
            t.astimezone(IST).date() == day and digest in fact["digests"]
            for t, digest, *_ in early
        )
        or any(
            engine.paper_calendar_pair(root, day, morning=True, calendar=c)
            != (previous, day)
            for c in (early, schedule)
        )
    ):
        raise ValueError("cash carry requires verified open and close")
    return brief, brief_link, stamp, early
