"""Retained evening decisions for the morning projection, research only."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, cast

from ..market_data.research_tier import verify_analysis_identity
from ..market_data.scan_decision_evidence import (
    read_scan_decision_evidence_completed_session_v1,
)
from . import decision_identity, fresh_universe
from . import shared_strategy as s
from . import walkforward_eval as w

SCHEMA = "swing-close-research@v1"


def version() -> str:
    return hashlib.sha256(
        b"".join(
            Path(f).read_bytes()
            for f in (
                __file__,
                s.__file__,
                w.__file__,
                decision_identity.__file__,
                fresh_universe.__file__,
            )
        )
    ).hexdigest()


def seal(row: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(row, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def account(heat: dict[str, Any] | None, session: date) -> set[str] | None:
    if not heat or heat.get("schema") != "portfolio-heat@v1":
        return None
    try:
        stamp = datetime.fromisoformat(heat["retrieved_at"])
        if (
            stamp.tzinfo is None
            or stamp.astimezone(timezone(timedelta(hours=5, minutes=30))).date()
            != session
        ):
            return None
        held = {r["symbol"] for r in heat["holdings"]}
        if len(held) != heat["summary"]["holdings"] or not all(
            isinstance(x, str) and x for x in held
        ):
            return None
        return held
    except (KeyError, TypeError, ValueError):
        return None


def evening(
    root: Path,
    day: date,
    scan: dict[str, Any],
    analysis: dict[str, Any] | None,
    heat: dict[str, Any] | None,
    provider: str | None,
    handle: str,
) -> dict[str, Any]:
    record = read_scan_decision_evidence_completed_session_v1(root, handle)
    if (
        provider != "nse-bhavcopy"
        or record.get("completed_session") != day.isoformat()
        or record.get("scan") != scan
        or scan["universe_type"] not in {"NIFTY_200", "NIFTY_500"}
    ):
        raise ValueError("unbound scan")
    if analysis is not None and (
        not verify_analysis_identity(analysis)
        or analysis["latest_session"] != day.isoformat()
        or analysis["scan_result_identity_sha256"] != scan["result_identity_sha256"]
    ):
        raise ValueError("unbound analysis")
    symbols = set(scan["evaluated_symbols"])
    safety = {
        r["symbol"]: r["safety_eligibility"]["status"] for r in scan["candidates"]
    }
    safety.update({r["symbol"]: r["safety_status"] for r in scan["other_stocks"]})
    is_nifty500 = scan["universe_type"] == "NIFTY_500"
    identity = decision_identity.bind(root, scan, day)
    valid_sizes = {500, 501} if is_nifty500 else {200}
    if (
        len(symbols) not in valid_sizes
        or len(scan["evaluated_symbols"]) != len(symbols)
        or set(safety) != symbols
        or len(scan["candidates"]) + len(scan["other_stocks"]) != len(symbols)
        or (is_nifty500 and identity["status"] != "VERIFIED_SAME_SESSION_SOURCE")
        or (
            not is_nifty500
            and symbols
            != w.resolve_evaluation_symbols(root, None, universe="NIFTY_200")[0]
        )
    ):
        raise ValueError("incomplete scan")
    if is_nifty500:
        from .fresh_universe import is_supported_eq, read_nifty500  # noqa: PLC0415

        members, source, _ = read_nifty500(root, day=day)
        if (
            source["same_session_record_sha256"]
            != identity["same_session_record_sha256"]
        ):
            raise ValueError("Nifty 500 source changed during evening decision")
        priced_symbols = {
            symbol for symbol, member in members.items() if is_supported_eq(member)
        }
        sectors = {symbol: row[2] for symbol, row in members.items()}
    else:
        priced_symbols = symbols
        sectors = w.load_sector_map(root, universe="NIFTY_200")
    bars = w.load_provider_daily_bars(
        root,
        priced_symbols,
        provider=provider,
        expected_isins=cast(dict[str, str], identity["symbols"])
        if is_nifty500
        else None,
    )
    eligible = {x for x in symbols if safety[x] == "ELIGIBLE"}
    fresh = {
        symbol: rows
        for symbol, rows in bars.items()
        if rows and rows[-1].session == day
    }
    if (
        not fresh
        or not eligible <= fresh.keys()
        or (not is_nifty500 and set(fresh) != symbols)
    ):
        raise ValueError("stale or mixed sessions")
    for rows in fresh.values():
        s.validate(rows)
    series = {x: w.prepare_symbol_series(rows) for x, rows in fresh.items()}
    cross = w.compute_daily_cross_section(series)
    dates = cross[0]
    warm = sum(
        len(rows) >= 120 and len(dates) >= 120 and rows[-120].session == dates[-120]
        for rows in fresh.values()
    )
    ranked = s.rankings(
        series, cross, len(cross[0]) - 1, set(fresh), profiles=(s.PROFILE,)
    )[s.PROFILE]
    held = account(heat, day)
    if held is not None and not held <= sectors.keys():
        held = None
    result = {
        "schema": SCHEMA,
        "profile": s.PROFILE,
        "version": version(),
        "session": day.isoformat(),
        "scan": scan["result_identity_sha256"],
        "analysis": analysis["report_identity_sha256"] if analysis else None,
        "portfolio": "HOLDINGS_ONLY" if held is not None else "UNAVAILABLE",
        "identity_evidence": identity,
        **(
            {
                "universe": "NIFTY_500",
                "ranking_coverage": {
                    "supported_eq": len(priced_symbols),
                    "terminal_session_bars": len(fresh),
                    "aligned_120_session_bars": warm,
                },
            }
            if is_nifty500
            else {}
        ),
        **s.decision(ranked, sectors, eligible, held),
    }
    return {**result, "digest": seal(result)}


def retain_research_decision(directory: Path, result: dict[str, Any]) -> None:
    """Append a digest-bound record of an observed research decision."""
    raw = dict(result)
    digest = raw.pop("digest", None)
    if not isinstance(digest, str) or digest != seal(raw):
        raise ValueError("invalid research decision digest")
    journal = directory / "strategy-research-decisions"
    journal.mkdir(mode=0o700, exist_ok=True)
    if journal.is_symlink() or journal.stat().st_uid != os.geteuid():
        raise ValueError("unsafe research journal")
    target = journal / f"{digest}.json"
    record = {
        "schema": "strategy-research-decision@v1",
        "observed_at": datetime.now(UTC).isoformat(),
        "decision": result,
        "probability": None,
    }
    try:
        fd = os.open(
            target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
        )
    except FileExistsError:
        if target.is_symlink():
            raise ValueError("unsafe research decision") from None
        existing = json.loads(target.read_text())
        if (
            existing.get("decision") != result
            or existing.get("probability") is not None
        ):
            raise ValueError("conflicting research decision") from None
        return
    with os.fdopen(fd, "w") as output:
        json.dump(record, output, allow_nan=False, sort_keys=True)
        output.flush()
        os.fsync(output.fileno())


def retain(directory: Path, session: date, result: dict[str, Any]) -> None:
    if result.get("session") != session.isoformat():
        raise ValueError("stale research decision")
    if directory.is_symlink() or directory.stat().st_uid != os.geteuid():
        raise ValueError("unsafe directory")
    retain_research_decision(directory, result)
    with NamedTemporaryFile(mode="w", dir=directory, delete=False) as file:
        try:
            json.dump(result, file, allow_nan=False)
            file.flush()
            os.replace(file.name, directory / f"strategy-{session}.json")
        finally:
            Path(file.name).unlink(missing_ok=True)


def projection(
    row: dict[str, Any],
    session: str,
    scan: str,
    analysis: str | None,
    *,
    universe: str | None = None,
) -> dict[str, Any]:
    raw = dict(row)
    digest = raw.pop("digest", None)
    if (
        digest != seal(raw)
        or raw["schema"] != SCHEMA
        or raw["profile"] != s.PROFILE
        or raw["version"] != version()
        or raw["session"] != session
        or raw["scan"] != scan
        or raw["analysis"] != analysis
        or raw["portfolio"] not in ("UNAVAILABLE", "HOLDINGS_ONLY")
        or (universe is not None and raw.get("universe", "NIFTY_200") != universe)
    ):
        raise ValueError("strategy binding mismatch")
    for key in ("signals", "research_watch", "shortlist"):
        if not isinstance(raw[key], list):
            raise ValueError("invalid symbol list")
        values = cast(list[object], raw[key])
        if (
            len(values) > (501 if raw.get("universe") == "NIFTY_500" else 200)
            or len(set(values)) != len(values)
            or not all(
                isinstance(x, str) and x and len(x) <= 20 and x.isprintable()
                for x in values
            )
        ):
            raise ValueError("invalid strategy symbols")
    if not set(raw["shortlist"]) <= set(raw["research_watch"]) <= set(raw["signals"]):
        raise ValueError("inconsistent selection")
    view = {
        k: row[k]
        for k in (
            "profile",
            "session",
            "signals",
            "research_watch",
            "portfolio",
            "shortlist",
            "digest",
        )
    }
    for key in ("universe", "ranking_coverage"):
        if key in row:
            view[key] = row[key]
    return view
