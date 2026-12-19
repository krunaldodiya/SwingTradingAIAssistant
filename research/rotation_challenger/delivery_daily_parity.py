"""Read-only replay of the scheduled daily pool through the historical selector."""

import argparse
import json
from datetime import date, datetime, timedelta
from math import isclose
from pathlib import Path
from types import SimpleNamespace

import delivery_paper_preview as preview
import delivery_watchlist_audit as handoff
import portfolio_research as engine
from delivery_reference_diagnostic import checksum


def compare(day, watch, members, raw, bars, warmup, archive):
    sources = watch["sources"]
    grid = tuple(map(date.fromisoformat, warmup["warmup_sessions"]))
    if (
        watch["session"] != str(day)
        or grid[-1] != day
        or warmup["roster_sha256"] != sources["member_source_sha256"]
        or archive.sha256 != sources["bhavcopy_sha256"]
        or warmup["status_counts"] != sources["warmup_status_counts"]
    ):
        raise ValueError("input identity mismatch")
    shortlist, coverage = engine.paper_watch_selection(
        day, members, raw, bars, grid, include_ranked_pool=True
    )
    pool = coverage.pop("ranked_pool")
    if (
        engine.paper_digest(pool) != engine.paper_digest(watch["ranked_pool"])
        or shortlist != watch["shortlist"]
        or any(sources.get(k) != v for k, v in coverage.items())
    ):
        raise ValueError("saved evening selection differs")
    labels = dict(members.values())
    series = {
        s: engine.study.w.prepare_symbol_series(
            [bar for bar in rows if bar.session >= grid[0]]
        )
        for s, rows in bars.items()
    }
    snapshot = SimpleNamespace(members=frozenset(labels))
    panel = engine.membership_cross_section(
        (
            series,
            (grid,),
            labels,
            SimpleNamespace(snapshot_for=lambda _: snapshot),
            (day,),
        )
    )
    orders, ranks = engine.rank_first_order_provenance(panel, raw, review_indices=[0])
    target = orders[0]["breadth"]
    expected = [entry["symbol"] for entry in pool]
    if (
        ranks[0] != expected
        or list(target) != shortlist
        or not isclose(panel[1][4][day], coverage["breadth_pct"], abs_tol=1e-9)
    ):
        raise ValueError("historical rank or breadth mismatch")
    aligned = {
        s for s, data in series.items() if tuple(b.session for b in data.bars) == grid
    }
    if not set(expected) <= aligned:
        raise ValueError("unaligned history in ranked pool")
    scores = engine.rotation.peer_relative_rank(
        {s: engine.rotation.slow_momentum(series[s].bars, 240) for s in expected},
        labels,
    )
    if any(entry["score"] != scores[entry["symbol"]] for entry in pool):
        raise ValueError("historical score mismatch")
    scale = 50 if coverage["breadth_pct"] < 50 else 100
    if watch["policy_exposure"]["target_pct"] != scale or any(
        not isclose(w, scale / 1000) for w in target.values()
    ):
        raise ValueError("target mismatch")
    regime, count, used, median = engine.daily_retention_decision_regimes(
        panel, orders
    )[day]
    return {
        "supported": len(labels),
        "aligned": len(aligned),
        "pool_size": len(expected),
        "pool_sha256": engine.paper_digest(pool),
        "shortlist_size": len(shortlist),
        "breadth_pct": coverage["breadth_pct"],
        "base_exposure_pct": scale,
        "market_state": regime,
        "liquid_count": count,
        "median_sample": used,
        "median_20_session_pct": median,
    }


def calendar_coverage(grid, calendar, bars, ranked):
    sessions = set(grid)
    counts = {"UNKNOWN": 0, "TRADING": 0, "CLOSED": 0}
    conflicts = []
    extra = []
    for i in range((grid[-1] - grid[0]).days + 1):
        day = grid[0] + timedelta(days=i)
        state = engine.paper_calendar_status(calendar, day)
        if day in sessions:
            counts[state] += 1
            if state == "CLOSED":
                present = {
                    s for s, rows in bars.items() if any(b.session == day for b in rows)
                }
                conflicts.append(
                    {
                        "date": str(day),
                        "observed": len(present),
                        "ranked": len(present & ranked),
                    }
                )
        elif state == "TRADING":
            extra.append(str(day))
    return {
        "price_sessions": counts,
        "closed_with_prices": conflicts,
        "trading_without_prices": extra,
    }


def audit(root, day):
    proof = handoff.audit(root, day)
    path = engine.paper_daily_ranked_directory(root) / f"paper-rank-first-{day}.json"
    watch = engine.read_paper_replay(path)
    header = engine.paper_record_envelope(path)
    if (
        header["decision"] != watch
        or proof["watchlist_receipt_digest"] != header["receipt_digest"]
    ):
        raise ValueError("changed receipt")
    with engine.replay_closing_inputs(root, day) as inputs:
        result = compare(day, watch, *inputs)
    grid = [date.fromisoformat(d) for d in inputs[3]["warmup_sessions"]]
    stamp = datetime.fromisoformat(header["recorded_at"])
    calendar = tuple(
        row for row in engine.verified_paper_schedules(root) if row[0] <= stamp
    )
    result["calendar_coverage"] = calendar_coverage(
        grid, calendar, inputs[2], {r["symbol"] for r in watch["ranked_pool"]}
    )
    result["warmup_status_counts"] = inputs[3]["status_counts"]
    result["retained_schedule_admission"] = inputs[3]["retained_schedule_admission"]
    if handoff.audit(root, day) != proof:
        raise ValueError("changed evening report")
    return {
        "status": "EVENING_RANK_PARITY_ONLY",
        "session": str(day),
        "research_only": True,
        "confirmed_paper_limits": [],
        "receipt": header["receipt_digest"],
        "runner": checksum(Path(__file__)),
        "engine": checksum(Path(engine.__file__)),
        "rotation": checksum(Path(engine.rotation.__file__)),
        **result,
    }


def legacy(root, day):
    """Compare the older watchlist and frozen diagnostic on one retained snapshot."""
    path = (
        root / "paper-observations-v1" / "rank-first" / f"paper-rank-first-{day}.json"
    )
    saved = engine.read_paper_replay(path)
    if (
        saved["session"] != str(day)
        or saved["profile"] != engine.PAPER_PROFILE
        or saved["status"] != "WATCHLIST_ONLY"
    ):
        raise ValueError("different legacy watchlist")
    with engine.replay_closing_inputs(root, day) as inputs:
        result = engine.compare_retained_decision(day, saved, inputs)
        diagnostic = preview.reconstruct(root, day)
    if (
        diagnostic["source_digest"] != saved["digest"]
        or diagnostic["pool_digest"] != result["ranked_pool_sha256"]
        or diagnostic["shortlisted"] != len(result["paper_shortlist"])
        or engine.read_paper_replay(path) != saved
    ):
        raise ValueError("legacy reconstruction drift")
    return {
        "session": str(day),
        "research_only": True,
        "reconstructed": diagnostic["ranked"],
        "original_pool_saved": diagnostic["pool_sealed"],
        "matched_shortlist": diagnostic["shortlisted"],
        "observed_orders": None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("session", type=date.fromisoformat)
    parser.add_argument("--legacy", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            (legacy if args.legacy else audit)(
                Path.home() / "SwingTradingAIAssistantData", args.session
            ),
            indent=2,
            allow_nan=False,
        )
    )
