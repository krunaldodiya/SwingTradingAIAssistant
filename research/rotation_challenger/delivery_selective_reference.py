"""Read-only volatility from the independent Rank-First Daily paper account."""

from math import isfinite
from statistics import stdev

import delivery_session_runner as runner

ledger = runner.ledger
engine = ledger.engine


def value(row, archive):
    allocations = row["allocations"]
    ids = row["held_ids"]
    if set(allocations) != set(map(str, ledger.PHASES)) or len(
        set(ids.values())
    ) != len(ids):
        raise ValueError("ambiguous reference account")
    total = 0.0
    seen = set()
    for phase in ledger.PHASES:
        allocation = allocations[str(phase)]
        cash = allocation["cash"]
        if type(cash) not in (float, int) or not isfinite(cash) or cash < 0:
            raise ValueError("invalid reference cash")
        marked = 0.0
        for symbol, shares in allocation["book"].items():
            if type(shares) is not int or shares <= 0 or not ids.get(symbol):
                raise ValueError("invalid reference holding")
            state, quote = engine.paper_followup_quote(archive, symbol, ids[symbol])
            if (
                state != "PRICE_VERIFIED"
                or not isfinite(quote.close)
                or quote.close <= 0
            ):
                raise ValueError("unverified reference close")
            marked += shares * float(quote.close)
            seen.add(symbol)
        total += cash + marked
    if seen != set(ids) or not isfinite(total) or total <= 0:
        raise ValueError("reference identity or value mismatch")
    return total


def volatility(opening, values):
    if not 1 <= len(values) <= 252 or any(
        type(v) not in (int, float) or not isfinite(v) or v <= 0
        for v in (opening, *values)
    ):
        raise ValueError("invalid volatility history")
    if len(values) < 252:
        return None
    returns = [v / p - 1 for p, v in zip([opening, *values[:-1]], values, strict=True)]
    return "elevated" if stdev(returns[-20:]) > stdev(returns) else "calm"


def history(root, day, cutoff, extra):
    """Recheck settlements, session adjacency, receipt links and dated closing prices."""
    directory = root / runner.DIRECTORY
    if (
        directory.is_symlink()
        or not directory.is_dir()
        or directory.stat().st_mode & 0o077
    ):
        raise ValueError("unsafe reference directory")
    if type(extra) is not int or extra not in (0, 25) or cutoff.utcoffset() is None:
        raise ValueError("invalid reference request")
    end, link = ledger.account(root, directory, day, cutoff)
    anchor, seed, origin = ledger._origin(root, directory, cutoff)
    schedule = tuple(r for r in engine.verified_paper_schedules(root) if r[0] <= cutoff)
    _, _, days = engine.paper_daily_phase(schedule, day, {"session": str(anchor)})
    if days[0] != anchor or days[-1] != day or days != sorted(set(days)):
        raise ValueError("inconsistent reference calendar")
    provider = engine.NseBhavcopyProvider(storage_root=root)
    marks = []
    for current in reversed(days[-253:]):
        row, receipt = ledger.receipt(directory, current, "simulation", cutoff)
        if (
            receipt != link
            or row["cash_profile"] != extra
            or (current == day and row != end)
        ):
            raise ValueError("unbound Daily reference")
        _, watch, header, stamp, closed = engine.paper_daily_source(
            root, current, schedule, cutoff, ranked_source=True
        )
        ledger.planner.membership.require(root, current, watch)
        if current == anchor and (
            row["origin_receipt"] != origin
            or seed["ranking_receipt"] != header["receipt_digest"]
            or seed["watchlist_digest"] != watch["digest"]
        ):
            raise ValueError("reference origin mismatch")
        archive = engine.paper_followup_archive(
            provider,
            current,
            closed["close"],
            stamp,
            watch["sources"]["bhavcopy_sha256"],
        )
        if archive["state"] != "PRICE_VERIFIED":
            raise ValueError("missing reference archive")
        marks.append(
            (str(current), value(row, archive), receipt, header["receipt_digest"])
        )
        link = row.get("previous_receipt")
    marks.reverse()
    start = marks[0][1] if len(marks) == 253 else value(seed, {})
    values = [r[1] for r in marks[-252:]]
    return {
        "session": str(day),
        "cash_profile": extra,
        "sessions": len(days),
        "returns": len(values),
        "volatility": volatility(start, values),
        "history_digest": engine.paper_digest([extra, start, marks]),
        "account_receipt": marks[-1][2],
        "ranking_receipt": marks[-1][3],
        "research_only": True,
    }
