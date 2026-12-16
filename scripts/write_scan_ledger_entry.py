#!/usr/bin/env python3
"""Write the deterministic private-ledger entry for one scan pass.

The project research protocol requires every real research pass to be recorded in
the owner's private ledger. Until now that write was manual, so unattended nightly
runs produced scan pages with no entry. This script closes that gap: it derives the
entry from the artifacts a pass already produced and writes it append-only.

Only real passes are recorded. A degenerate page - one where every member failed
the same upstream reason, such as a credential rejection - is refused, because
writing it would create a false "no candidates" market record.

The entry carries derived facts and evidence identities only. It never copies
credentials, storage paths, raw provider payloads or raw bars.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import cast

from swing_trading_ai_assistant.historical_evaluation import strategy_report
from swing_trading_ai_assistant.market_data.research_tier import (
    evaluate_research_tier,
    summarize_research_tiers,
)
from swing_trading_ai_assistant.market_data.scan_decision_evidence import (
    ScanDecisionEvidenceUnavailable,
    read_scan_decision_evidence_completed_session_v1,
)

Json = dict[str, object]

IST = timezone(timedelta(hours=5, minutes=30))
STAGING_PREFIX = ".staged-"
DOSSIER_FEATURES = ("CANDLE_GEOMETRY", "MARKET_STRUCTURE", "PREVIOUS_CLOSE_COMPARISON")


def _mapping(value: object) -> Json:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in cast(dict[object, object], value).items()}


def _sequence(value: object) -> list[object]:
    return cast(list[object], value) if isinstance(value, list) else []


def _rows(value: object) -> list[Json]:
    return [_mapping(item) for item in _sequence(value)]


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _count(value: object) -> int:
    return value if isinstance(value, int) else 0


def _load(path: str | None) -> Json | None:
    if not path:
        return None
    target = Path(path)
    if not target.is_file():
        return None
    try:
        return _mapping(json.loads(target.read_text()))
    except (OSError, ValueError):
        return None


def _resolved_handle(envelope: Json, scan_json: str | None) -> str:
    """Return a stable key for this exact page.

    Preference: the retained handle, then the file name of a retained page, then
    the scan result identity. The key is used both for de-duplication and for the
    file name, so two runs over the same page can never write two entries.
    """
    handle = _text(envelope.get("decision_evidence_handle"))
    if handle and len(handle) == 64:
        return handle
    stem = Path(scan_json).stem if scan_json else ""
    if len(stem) == 64:
        return stem
    identity = _text(_scan_section(envelope).get("result_identity_sha256"))
    return f"result-{identity}" if identity else ""


def _record_belongs_to_page(record: Json, scan: Json) -> bool:
    """True only when the retained record is the page being written.

    A handle in the envelope could name a different retained page; admitting its
    session would permanently attribute this page's facts to a foreign record.
    """
    page_identity = _text(scan.get("result_identity_sha256"))
    record_identity = _text(_mapping(record.get("scan")).get("result_identity_sha256"))
    return bool(page_identity) and page_identity == record_identity


def completed_session(
    scan: Json, *, storage_root: Path | None = None, handle: str | None = None
) -> tuple[str | None, str]:
    """Return the admitted completed session and how it was established.

    ``swing-trade-scan@v3`` projects no top-level session field, so the run
    timestamp is only a research-run label. The safety ledger of an admitted
    candidate does carry the session the evidence was bound to. Without one,
    the session stays unestablished rather than being inferred from the label.
    """
    direct = _text(scan.get("latest_completed_session"))
    if direct:
        return direct[:10], "scan_field"
    observed: set[str] = set()
    for candidate in _rows(scan.get("candidates")):
        safety = _mapping(candidate.get("safety_eligibility"))
        for entry in _rows(safety.get("explanation_ledger")):
            measurements = _mapping(entry.get("derived_measurements"))
            for key in ("latest_completed_session", "retained_completed_session"):
                value = _text(measurements.get(key))
                if value:
                    observed.add(value[:10])
    if len(observed) == 1:
        return observed.pop(), "candidate_safety_ledger"
    # A zero-candidate page has no candidate ledger to date it. The retained
    # record still binds a completed session through its admitted observation.
    if storage_root is not None and handle:
        try:
            record = read_scan_decision_evidence_completed_session_v1(
                storage_root, handle
            )
        except ScanDecisionEvidenceUnavailable:
            return None, "unestablished"
        value = _text(record.get("completed_session"))
        if value and _record_belongs_to_page(record, scan):
            return value[:10], "retained_evidence"
    return None, "unestablished"


def _scan_section(envelope: Json) -> Json:
    scan = _mapping(envelope.get("scan"))
    return scan or envelope


def degenerate_reason(scan: Json) -> str | None:
    """Return a reason when the page cannot support a market record.

    The test is the page's shape, not a list of failure codes. A genuine market
    result always admits at least one member to the safety screen, so a page
    where *no* member reached a safety outcome means the pass stopped upstream -
    whatever layer stopped it. Matching specific reason codes is unsafe here:
    the scan's ``failed_rule`` is the first *eligibility rule id*, and the
    observation and safety layers use different providers, so an allowlist of
    observation codes silently misses a rejected Upstox credential and would
    record the failed pass as a real no-candidate day.
    """
    total = _count(scan.get("total_stocks_scanned"))
    if total <= 0:
        return "the pass evaluated no members"
    candidates = _count(scan.get("candidate_count"))
    eligible = _count(scan.get("eligible_count"))
    ineligible = _count(scan.get("ineligible_count"))
    if candidates or eligible or ineligible:
        return None
    rules = sorted(
        {
            rule
            for row in [
                *_rows(scan.get("candidates")),
                *_rows(scan.get("other_stocks")),
            ]
            if (rule := _text(row.get("failed_rule")))
        }
    )
    detail = f": {', '.join(rules[:3])}" if rules else ""
    return f"no member reached a safety outcome{detail}"


def _policy_by_symbol(analysis: Json | None) -> dict[str, Json]:
    if analysis is None:
        return {}
    result: dict[str, Json] = {}
    for member in _rows(analysis.get("members")):
        symbol = _text(member.get("symbol"))
        policy = _mapping(member.get("policy"))
        if symbol and policy:
            result[symbol] = policy
    return result


def _research_tier_by_symbol(analysis: Json | None) -> dict[str, Json]:
    if analysis is None:
        return {}
    result: dict[str, Json] = {}
    for member in _rows(analysis.get("members")):
        symbol = _text(member.get("symbol"))
        tier = evaluate_research_tier(member)
        if symbol:
            result[symbol] = tier
    return result


def _dossier_by_symbol(research: Json | None) -> dict[str, Json]:
    if research is None:
        return {}
    result: dict[str, Json] = {}
    for member in _rows(research.get("members")):
        symbol = _text(_mapping(member.get("canonical_stock")).get("effective_symbol"))
        if symbol:
            result[symbol] = member
    return result


def _header_lines(candidate: Json) -> list[str]:
    summary = _mapping(candidate.get("candidate_summary"))
    safety = _text(_mapping(candidate.get("safety_eligibility")).get("status"))
    decision = _mapping(candidate.get("policy_decision"))
    disposition = _text(decision.get("disposition")) or _text(candidate.get("decision"))
    return [
        f"### {_text(candidate.get('symbol'))} - {disposition}",
        "",
        f"- Universe tier `{_text(candidate.get('universe_tier'))}`; industry "
        f"{_text(summary.get('industry'))}; safety `{safety}`.",
        f"- Setup {_text(summary.get('setup_direction'))} "
        f"`{_text(summary.get('setup_event'))}` on {_text(summary.get('event_session'))}; "
        f"age {summary.get('age_completed_sessions')} completed session(s).",
        f"- Price INR {summary.get('current_price_inr')}; broken high INR "
        f"{summary.get('broken_high_level_inr')}; display stop reference INR "
        f"{summary.get('supporting_stop_reference_inr')}; display-implied risk per "
        f"share INR {summary.get('risk_per_share_inr')}.",
    ]


def _freshness_unavailable(freshness: Json | None) -> str:
    """Describe a benchmark whose coverage this pass did not establish."""
    if freshness is None:
        return (
            "benchmark coverage was not established for this pass; "
            "the recorded value is not restated"
        )
    return (
        f"benchmark store ends {_text(freshness.get('store_last_session')) or 'unavailable'}, "
        f"scored session {_text(freshness.get('expected_session')) or 'unestablished'}; "
        "the recorded value is stale and is not restated"
    )


def _distance_lines(summary: Json, freshness: Json | None = None) -> list[str]:
    lines: list[str] = []
    distance = _mapping(summary.get("breakout_distance"))
    if distance:
        lines.append(
            f"- Distance from broken high {_text(distance.get('percent'))} "
            f"(`{_text(distance.get('state'))}`); structural span INR "
            f"{_text(distance.get('stop_span_inr'))}."
        )
    volume = _mapping(summary.get("volume_analysis"))
    if volume:
        lines.append(
            f"- Breakout volume expansion {volume.get('volume_expansion')}; "
            f"relative volume {_text(volume.get('rvol'))}."
        )
    body = _mapping(summary.get("price_action_quality"))
    if body:
        lines.append(
            f"- Event candle {_text(body.get('quality'))} "
            f"({_text(body.get('candle_direction'))} body "
            f"{str(_text(body.get('body_percent')) or '').rstrip('%')}% of range)."
        )
    strength = _mapping(summary.get("relative_strength"))
    if strength and (freshness is None or freshness.get("state") != "FRESH"):
        lines.append(
            "- 20-session relative strength UNAVAILABLE: "
            f"{_freshness_unavailable(freshness)}"
        )
    elif strength:
        lines.append(
            f"- 20-session relative strength "
            f"`{_text(strength.get('relative_strength'))}`: return "
            f"{_text(strength.get('return_20d'))}, excess "
            f"{_text(strength.get('excess_return'))}."
        )
    return lines


def _gate_lines(policy: Json) -> list[str]:
    gates = [_mapping(gate) for gate in _sequence(policy.get("gates"))]
    lines = [f"- Policy outcome `{_text(policy.get('outcome'))}`."]
    statuses = {"FAIL": "FAIL", "PENDING": "PENDING", "UNAVAILABLE": "UNAVAILABLE"}
    for status, label in statuses.items():
        for gate in gates:
            if gate.get("status") != status:
                continue
            detail = (
                f"observed {gate.get('observed')} vs {gate.get('requirement')}"
                if status == "FAIL"
                else f"observed {gate.get('observed')}"
            )
            lines.append(f"  - {label} `{_text(gate.get('id'))}`: {detail}.")
    passed = [str(gate.get("id")) for gate in gates if gate.get("status") == "PASS"]
    if passed:
        lines.append(f"  - PASS: {', '.join(passed)}.")
    return lines


def _research_tier_lines(tier: Json | None) -> list[str]:
    if tier is None:
        return []
    soft = {
        _text(gate.get("id")): _text(gate.get("strength"))
        for gate in _rows(tier.get("soft_gates"))
    }
    risk = next(
        (
            _text(gate.get("observed"))
            for gate in _rows(tier.get("hard_gates"))
            if gate.get("id") in {"RISK_WITHIN_3_5_RANGE", "RISK_WITHIN_3_5_ATR"}
        ),
        None,
    )
    flags = ", ".join(str(flag) for flag in _sequence(tier.get("flags"))) or "none"
    return [
        f"- Research tier `{_text(tier.get('tier'))}`; volume "
        f"`{soft.get('VOLUME_EXPANSION') or '—'}`, weekly "
        f"`{soft.get('WEEKLY_TREND_UP') or '—'}`, candle "
        f"`{soft.get('CANDLE_BODY_QUALITY') or '—'}`; risk `{risk or '—'}` range20; "
        f"flags: {flags}."
    ]


def _dossier_lines(dossier: Json) -> list[str]:
    features = _mapping(dossier.get("features"))
    facts = [
        f"{name}={json.dumps(_mapping(features.get(name)).get('fact'), sort_keys=True)}"
        for name in DOSSIER_FEATURES
        if _mapping(features.get(name)).get("availability") == "OBSERVED"
        and isinstance(_mapping(features.get(name)).get("fact"), dict)
    ]
    return [f"- Dossier V2 facts: {'; '.join(facts)}."] if facts else []


def _candidate_lines(
    candidate: Json,
    policy: Json | None,
    dossier: Json | None,
    freshness: Json | None = None,
    research_tier: Json | None = None,
) -> list[str]:
    lines = _header_lines(candidate)
    lines.extend(
        _distance_lines(_mapping(candidate.get("candidate_summary")), freshness)
    )
    if policy is not None:
        lines.extend(_gate_lines(policy))
    lines.extend(_research_tier_lines(research_tier))
    if dossier is not None:
        lines.extend(_dossier_lines(dossier))
    lines.append("")
    return lines


def _sample_lines(
    scan: Json,
    session: str | None,
    session_basis: str,
    freshness: Json | None = None,
) -> list[str]:
    regime = _mapping(scan.get("market_regime"))
    if freshness is None or freshness.get("state") != "FRESH":
        benchmark = (
            "benchmark median 20-session return UNAVAILABLE "
            f"({_freshness_unavailable(freshness)})"
        )
    else:
        benchmark = (
            "benchmark median 20-session return "
            f"{_text(scan.get('benchmark_median_return_20d'))}"
        )
    return [
        f"- Completed session {session or 'unestablished'}; basis `{session_basis}`. "
        f"Research-run label {_text(scan.get('scan_timestamp'))}.",
        f"- Members evaluated once: {_count(scan.get('total_stocks_scanned'))}.",
        f"- Safety: {_count(scan.get('eligible_count'))} eligible, "
        f"{_count(scan.get('ineligible_count'))} ineligible, "
        f"{_count(scan.get('unknown_count'))} unknown.",
        f"- Market regime `{_text(regime.get('regime'))}` (uptrend "
        f"{_text(regime.get('uptrend_percent'))}, downtrend "
        f"{_text(regime.get('downtrend_percent'))}); {benchmark}.",
        "",
    ]


def _outcome_lines(
    scan: Json, analysis: Json | None, lifecycle: Json | None
) -> list[str]:
    lines = [
        f"- Candidates: {_count(scan.get('candidate_count'))} "
        f"({_count(scan.get('priority_validated_candidate_count'))} Nifty 100 tier; "
        f"tier-2 fill triggered: {scan.get('tier2_fallback_triggered')})."
    ]
    if analysis is not None:
        counts = _mapping(_mapping(analysis.get("policy")).get("outcome_counts"))
        rendered = ", ".join(f"{key} {value}" for key, value in sorted(counts.items()))
        lines.append(f"- Candidate analysis outcomes: {rendered or 'none reported'}.")
        tier_counts = _mapping(
            summarize_research_tiers(_rows(analysis.get("members"))).get("tier_counts")
        )
        tier_rendered = ", ".join(
            f"{key} {value}" for key, value in sorted(tier_counts.items())
        )
        if tier_rendered:
            lines.append(f"- Research tier counts: {tier_rendered}.")
    if lifecycle is not None:
        basket: dict[str, int] = {}
        for member in _rows(lifecycle.get("members")):
            for stage in _rows(member.get("stages")):
                if stage.get("id") == "BASKET":
                    status = _text(stage.get("status")) or "UNKNOWN"
                    basket[status] = basket.get(status, 0) + 1
        if basket:
            rendered = ", ".join(
                f"{key} {value}" for key, value in sorted(basket.items())
            )
            lines.append(f"- Lifecycle basket stage: {rendered}.")
    lines.append("")
    return lines


def _reason_table(scan: Json) -> list[str]:
    reasons: dict[str, int] = {}
    for row in _rows(scan.get("other_stocks")):
        key = f"{_text(row.get('decision'))} / {_text(row.get('failed_rule'))}"
        reasons[key] = reasons.get(key, 0) + 1
    if not reasons:
        return []
    lines = [
        "### Non-candidate rows",
        "",
        "| Rows | Decision / rule |",
        "| --- | --- |",
    ]
    lines.extend(
        f"| {count} | {key} |"
        for key, count in sorted(reasons.items(), key=lambda item: (-item[1], item[0]))
    )
    lines.append("")
    return lines


def _daily_provider_label(provider: str) -> str:
    if provider == "nse-bhavcopy":
        return "official NSE bhavcopy daily history"
    return "BharatStock daily history"


def _strategy_lines(snapshot: Json, batches: list[list[str]], stamp: str) -> list[str]:
    watch = [str(x) for x in _sequence(snapshot.get("research_watch"))]
    lines = [
        "## Shared strategy research",
        "",
        f"- Profile `{snapshot['profile']}`",
        f"- Decision `{snapshot['digest']}`",
        "- Ordered watch · " + (", ".join(watch) or "none"),
    ]
    for number, offset in enumerate(range(0, len(watch), 10)):
        suffix = f"-batch-{offset}" if offset else ""
        name = f"research-{stamp}{suffix}.json"
        expected = watch[offset : offset + 10]
        if number >= len(batches) or Path(batches[number][1]).name != name:
            lines.append(f"- `{name}` missing")
            continue
        code, path = batches[number]
        rows = _dossier_by_symbol(_load(path)) if code == "0" else {}
        lines.append(f"- `{name}` exit {int(code)}")
        for symbol in expected:
            item = rows.get(symbol)
            if not item or item.get("selected_evidence_end_session") != stamp:
                lines.append(f"  - {symbol} · dossier unavailable for this session")
                continue
            lines.append(f"  - {symbol} · {item.get('research_status')}")
            lines.extend(_dossier_lines(item))
    return [*lines, "", "## Legacy scan diagnostics", ""]


def _scheduled_lines(args: argparse.Namespace, envelope: Json, stamp: str) -> list[str]:
    if not args.strategy_digest:
        return []
    path = Path(args.scan_json).with_name(f"strategy-{stamp}.json")
    row = _load(str(path)) or {}
    scan = _scan_section(envelope)
    analysis = _load(args.analysis_json) or {}
    if row.get("digest") != args.strategy_digest:
        raise ValueError("strategy digest mismatch")
    snapshot = strategy_report.projection(
        row,
        stamp,
        str(scan.get("result_identity_sha256")),
        _text(analysis.get("report_identity_sha256")),
    )
    return _strategy_lines(snapshot, args.dossier_batch, stamp)


def build_entry(
    *,
    scan_envelope: Json,
    analysis: Json | None,
    research: Json | None,
    lifecycle: Json | None,
    now: datetime,
    status: str,
    commands: list[str],
    strategy_lines: list[str] | None = None,
    backfill_note: str | None = None,
    handle: str | None = None,
    freshness: Json | None = None,
    storage_root: Path | None = None,
    provider: str = "bharatstock",
) -> str:
    """Render the complete Markdown entry for one pass."""
    scan = _scan_section(scan_envelope)
    evidence_handle = handle or "not retained"
    session, session_basis = completed_session(
        scan, storage_root=storage_root, handle=handle
    )
    run_label = (_text(scan.get("scan_timestamp")) or "unknown")[:10]
    scope_session = session or f"unestablished (research-run label {run_label})"
    policies = _policy_by_symbol(analysis)
    research_tiers = _research_tier_by_symbol(analysis)
    dossiers = _dossier_by_symbol(research)
    candidates = _rows(scan.get("candidates"))
    scope = "Nifty 500" if scan.get("universe_type") == "NIFTY_500" else "Nifty 200"
    member_count = scan.get("total_stocks_scanned", 200)

    lines = [
        "---",
        f"date: {now.strftime('%Y-%m-%d %H:%M')} IST",
        "type: scan-review",
        f"scope: {scope} exact universe ({member_count} members) - completed session {scope_session}",
        f"sources: Official {scope} membership; Upstox quote/circuit/corporate-action "
        f"safety evidence; {_daily_provider_label(provider)}",
        f"evidence: decision-evidence handle {evidence_handle}; scan schema "
        f"{_text(scan.get('schema'))}; scan result identity "
        f"{_text(scan.get('result_identity_sha256')) or 'not projected'}",
        f"status: {status}",
        "generator: scripts/write_scan_ledger_entry.py",
        "---",
        "",
        "## Question / context",
        "",
        f"Scheduled after-close {scope} research pass: integrated scan, provisional "
        "candidate analysis, and per-stock dossiers for validated candidates only.",
        *((["", backfill_note]) if backfill_note else []),
        "",
        "## Data used",
        "",
        *_sample_lines(scan, session, session_basis, freshness),
        "## Method",
        "",
        *(
            [f"{index}. `{command}`" for index, command in enumerate(commands, 1)]
            or [
                "Backfill from the retained page; the original command sequence was "
                "not recorded, so it is not restated here."
            ]
        ),
        "",
        "## Outcome",
        "",
        *(strategy_lines or []),
        *_outcome_lines(scan, analysis, lifecycle),
    ]
    if candidates:
        for candidate in candidates:
            symbol = _text(candidate.get("symbol"))
            lines.extend(
                _candidate_lines(
                    candidate,
                    policies.get(symbol) if symbol else None,
                    dossiers.get(symbol) if symbol and not strategy_lines else None,
                    freshness,
                    research_tiers.get(symbol) if symbol else None,
                )
            )
    else:
        lines.extend(
            [
                "No legacy scan candidates."
                if strategy_lines
                else "No candidate passed the causal and safety screen this session.",
                "",
            ]
        )
    lines.extend(_reason_table(scan))
    lines.extend(
        [
            "## Improvement notes",
            "",
            "Generated by the deterministic pipeline; no manual interpretation was "
            "applied. Raw provider data stays in the private evidence store.",
            "",
            "## Follow-ups",
            "",
            "- Review candidate policy outcomes against the next completed session.",
            "- No claim of eligibility, target, return or advice is made by this record.",
            "",
        ]
    )
    return "\n".join(lines)


@contextmanager
def _write_lock(ledger_root: Path) -> Generator[Path]:
    """Serialise writers for this ledger across processes.

    The lock lives outside the vault so it never appears in the ledger or its
    off-device mirror. It makes the existence check and the exclusive create one
    critical section, so two concurrent writers cannot both miss an entry that
    already records their handle.
    """
    key = hashlib.sha256(str(ledger_root.resolve()).encode()).hexdigest()[:16]
    path = Path(tempfile.gettempdir()) / f"swing-ledger-write-{key}.lock"
    with open(path, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield path
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def resolve_target(
    ledger_root: Path, stamp: str, handle: str, universe: str = "nifty200"
) -> Path:
    """Return a path whose name is unique for this exact handle.

    An eight-character prefix is readable but not collision-free. On a clash the
    suffix grows until it is unique, so a second same-session page can never be
    suppressed as an existing entry.
    """
    directory = ledger_root / "entries" / stamp[:4]
    slug = handle or "nohandle"
    for width in (8, 16, 32, len(slug)):
        candidate = directory / f"{stamp}-{slug[:width]}-{universe}-scan.md"
        if not candidate.exists():
            return candidate
        if handle and handle in candidate.read_text(errors="replace"):
            return candidate
    index = 2
    while True:
        candidate = directory / f"{stamp}-{slug}-{index}-{universe}-scan.md"
        if not candidate.exists():
            return candidate
        index += 1


def existing_entry(
    ledger_root: Path, stamp: str, handle: str, universe: str = "nifty200"
) -> Path | None:
    """Return an entry that already records this handle.

    The stamp is derived, so it can change when retained evidence becomes
    readable later. Append-once is therefore keyed on the handle across the whole
    ledger, not on the stamp directory.
    """
    if handle:
        entries = ledger_root / "entries"
        if not entries.is_dir():
            return None
        for path in sorted(entries.glob("*/*-nifty[25]00-scan.md")):
            if handle in path.read_text(errors="replace"):
                return path
        return None
    directory = ledger_root / "entries" / stamp[:4]
    if not directory.is_dir():
        return None
    for path in sorted(directory.glob(f"{stamp}-*-{universe}-scan.md")):
        text = path.read_text(errors="replace")
        if handle and handle in text:
            return path
        if not handle and path.name == f"{stamp}-nohandle-{universe}-scan.md":
            return path
    return None


def _discard(path: Path) -> None:
    """Remove a partially written entry so it cannot be mistaken for a record."""
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        # Report rather than hide: a surviving partial file needs operator action.
        print(
            f"ledger_cleanup_failed: {path} ({error.strerror or 'unlink error'})",
            file=sys.stderr,
        )


def _stage(directory: Path, text: str) -> Path:
    """Write the complete entry to a durable temporary file with final permissions.

    The bytes are flushed to the device before publication, so a power loss
    cannot leave a published name with missing content. Staging names are
    excluded from the off-device mirror, so a stranded one never becomes a
    permanent remote object.
    """
    handle, path = tempfile.mkstemp(dir=directory, prefix=STAGING_PREFIX, suffix=".md")
    staged = Path(path)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as destination:
            destination.write(text)
            destination.flush()
            os.fsync(destination.fileno())
        os.chmod(staged, 0o600)
    except OSError:
        _discard(staged)
        raise
    return staged


def _sync_directory(directory: Path) -> None:
    """Persist the directory entry created by publication."""
    try:
        descriptor = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def _write_entry(
    *, args: argparse.Namespace, envelope: Json, handle: str, stamp: str
) -> int:
    ledger_root = Path(args.ledger_root)
    if not ledger_root.is_dir():
        print("ledger_entry_failed: ledger root unavailable", file=sys.stderr)
        return 2
    universe = (
        "nifty500"
        if _scan_section(envelope).get("universe_type") == "NIFTY_500"
        else "nifty200"
    )
    prior = existing_entry(ledger_root, stamp, handle, universe) if stamp else None
    if prior is not None:
        print(f"ledger_entry_exists: {prior}")
        return 0
    try:
        strategy_lines = _scheduled_lines(args, envelope, stamp)
    except (OSError, KeyError, TypeError, ValueError):
        print(
            "ledger_entry_failed: shared decision unavailable or mismatched",
            file=sys.stderr,
        )
        return 2
    text = build_entry(
        strategy_lines=strategy_lines,
        scan_envelope=envelope,
        analysis=_load(args.analysis_json),
        research=_load(args.research_json),
        lifecycle=_load(args.lifecycle_json),
        freshness=_load(args.freshness_json),
        storage_root=_storage_root(args),
        now=datetime.now(IST),
        status=str(args.status),
        commands=list(args.command),
        handle=handle,
        provider=str(args.provider),
        backfill_note=(
            f"Backfilled {datetime.now(IST).strftime('%Y-%m-%d %H:%M')} IST from the "
            "retained immutable scan page named in the evidence field; the facts are "
            "the tool's own recorded output, not a later re-analysis."
            if args.backfill
            else None
        ),
    )
    target = resolve_target(ledger_root, stamp, handle, universe)
    target.parent.mkdir(parents=True, exist_ok=True)
    with _write_lock(ledger_root):
        # Re-check under the lock: a concurrent writer may have recorded this
        # handle between our earlier check and now.
        prior = existing_entry(ledger_root, stamp, handle, universe) if stamp else None
        if prior is not None:
            print(f"ledger_entry_exists: {prior}")
            return 0
        target = resolve_target(ledger_root, stamp, handle, universe)
        # Publish atomically: the final name never exists until the complete,
        # correctly permissioned content is in place. An interruption can then
        # only leave a temporary file, never a partial record that a retry would
        # accept as an existing entry.
        try:
            staged = _stage(target.parent, text)
        except OSError as error:
            print(
                f"ledger_entry_failed: {error.strerror or 'write error'}",
                file=sys.stderr,
            )
            return 2
        try:
            os.link(staged, target)
        except FileExistsError:
            # Another writer won this exact path. Only accept it when it really
            # records our handle.
            accepted = bool(handle) and handle in target.read_text(errors="replace")
            _discard(staged)
            if accepted:
                print(f"ledger_entry_exists: {target}")
                return 0
            print(
                "ledger_entry_failed: path already held by another entry",
                file=sys.stderr,
            )
            return 2
        except OSError as error:
            _discard(staged)
            print(
                f"ledger_entry_failed: {error.strerror or 'publish error'}",
                file=sys.stderr,
            )
            return 2
        _discard(staged)
        # Persist the directory entry so a crash cannot lose the publication.
        _sync_directory(target.parent)
    print(f"ledger_entry_written: {target}")
    return 0


def _storage_root(args: argparse.Namespace) -> Path | None:
    """Resolve the private evidence root for a retained-session lookup."""
    explicit = getattr(args, "storage_root", None)
    if explicit:
        return Path(str(explicit))
    path = Path(str(args.scan_json))
    if path.parent.name == "scan-decision-evidence-v1":
        return path.parent.parent
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scan-json", required=True)
    parser.add_argument("--analysis-json")
    parser.add_argument("--research-json")
    parser.add_argument("--strategy-digest")
    parser.add_argument("--dossier-batch", action="append", nargs=2, default=[])
    parser.add_argument("--lifecycle-json")
    parser.add_argument("--freshness-json")
    parser.add_argument("--storage-root")
    parser.add_argument("--ledger-root", required=True)
    parser.add_argument(
        "--provider",
        choices=("bharatstock", "nse-bhavcopy"),
        default=None,
        help=(
            "daily provider label for the sources line; defaults to the "
            "provider named in a supplied --command"
        ),
    )
    parser.add_argument(
        "--status",
        default="unconfirmed",
        choices=("recorded", "unconfirmed"),
        help="Owner-asked entries are recorded; unattended writes stay unconfirmed.",
    )
    parser.add_argument("--command", action="append", default=[])
    parser.add_argument("--allow-degenerate", action="store_true")
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="Mark the entry as reconstructed from an existing retained page.",
    )
    args = parser.parse_args(argv)
    if args.provider is None:
        named: set[str] = set()
        for command in args.command:
            match = re.search(r"--provider(?:=|\s+)([A-Za-z0-9-]+)", command)
            if match is not None:
                named.add(match.group(1))
        if len(named) != 1:
            parser.error(
                "--provider is required when the commands do not name exactly "
                "one daily provider"
            )
        args.provider = named.pop()
        if args.provider not in {"bharatstock", "nse-bhavcopy"}:
            parser.error(f"unsupported provider: {args.provider}")

    envelope = _load(str(args.scan_json))
    if envelope is None:
        print("ledger_entry_failed: unreadable scan artifact", file=sys.stderr)
        return 2
    scan = _scan_section(envelope)
    reason = degenerate_reason(scan)
    if reason and not args.allow_degenerate:
        print(f"ledger_entry_skipped: {reason}", file=sys.stderr)
        return 0
    # A retained page file is named by its own handle; the envelope carries it too.
    handle = _resolved_handle(envelope, str(args.scan_json))
    session, _ = completed_session(
        scan, storage_root=_storage_root(args), handle=handle
    )
    stamp = session or (_text(scan.get("scan_timestamp")) or "")[:10]
    return _write_entry(args=args, envelope=envelope, handle=handle, stamp=stamp)


if __name__ == "__main__":
    raise SystemExit(main())
