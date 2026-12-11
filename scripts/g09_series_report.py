#!/usr/bin/env python3
"""G09 series report over retained, non-duplicate scanner evidence pages.

Read-only. This is an aggregation layer over the single-page grader; it never
downloads data or invents an outcome. Pages without a completed ten-session
window remain PENDING.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from contextlib import suppress
from pathlib import Path
from typing import cast

from swing_trading_ai_assistant.market_data.scan_decision_evidence import (
    ScanDecisionEvidenceUnavailable,
    list_scan_decision_evidence_handles_v1,
    read_scan_decision_evidence_metadata_v1,
)
from swing_trading_ai_assistant.market_data.scan_decision_opportunity_grading import (
    DecisionOpportunityUnavailable,
    grade_scan_decision_evidence_v1,
)

SCHEMA = "g09-series-report@v1"


def _digest(value: object) -> str:
    raw = (
        json.dumps(
            value, ensure_ascii=True, sort_keys=True, separators=(",", ":")
        ).encode()
        + b"\n"
    )
    return hashlib.sha256(raw).hexdigest()


def _select(root: Path, since: str | None, dedupe: bool) -> list[str]:
    handles = list(list_scan_decision_evidence_handles_v1(root))
    metadata: dict[str, dict[str, object]] = {}
    for handle in handles:
        try:
            metadata[handle] = read_scan_decision_evidence_metadata_v1(root, handle)
        except ScanDecisionEvidenceUnavailable:
            metadata[handle] = {}
    if since is not None:
        handles = [
            handle
            for handle in handles
            if isinstance(metadata[handle].get("scan_timestamp"), str)
            and str(metadata[handle]["scan_timestamp"]) >= since
        ]
    undated = [
        handle
        for handle in handles
        if not isinstance(metadata[handle].get("scan_timestamp"), str)
    ]
    dated = [
        handle
        for handle in handles
        if isinstance(metadata[handle].get("scan_timestamp"), str)
    ]
    if dedupe:
        latest: dict[str, tuple[str, str]] = {}
        for handle in dated:
            timestamp = str(metadata[handle]["scan_timestamp"])
            day = timestamp[:10]
            if day not in latest or (timestamp, handle) > latest[day]:
                latest[day] = (timestamp, handle)
        dated = sorted(
            (value[1] for value in latest.values()),
            key=lambda h: (str(metadata[h]["scan_timestamp"]), h),
        )
    return dated + sorted(undated)


def _mapping(value: object) -> dict[str, object]:
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


def _integer(value: object) -> int:
    return value if isinstance(value, int) else 0


def _page(
    root: Path, handle: str, *, provider: str = "bharatstock"
) -> dict[str, object]:
    metadata: dict[str, object] = {}
    with suppress(ScanDecisionEvidenceUnavailable):
        metadata = read_scan_decision_evidence_metadata_v1(root, handle)
    identity = metadata.get("scanner_runtime_code_identity_sha256")
    try:
        report = grade_scan_decision_evidence_v1(
            root, decision_evidence=handle, provider=provider
        )
    except (DecisionOpportunityUnavailable, ScanDecisionEvidenceUnavailable) as error:
        return {
            "handle": handle,
            "state": "UNAVAILABLE",
            "reason": type(error).__name__,
            "scan_timestamp": metadata.get("scan_timestamp"),
            "scanner_runtime_code_identity_sha256": identity,
        }
    summary = _mapping(report.get("summary"))
    window = _mapping(report.get("window"))
    page = _mapping(report.get("page"))
    return {
        "handle": handle,
        "state": str(report.get("report_state")),
        "scan_timestamp": page.get("scan_timestamp"),
        "scanner_runtime_code_identity_sha256": identity
        if isinstance(identity, str)
        else page.get("scanner_runtime_code_identity_sha256"),
        "decision_session": window.get("decision_session"),
        "window_state": window.get("state"),
        "candidate_rows": _integer(summary.get("candidate_rows")),
        "candidate_hits": _integer(summary.get("candidate_hits")),
        "missed_opportunities": _integer(summary.get("missed_opportunities")),
        "opportunities": _integer(summary.get("opportunities")),
        "base_rate": summary.get("base_rate"),
        "report_identity_sha256": report.get("report_identity_sha256"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="g09-series-report")
    parser.add_argument("--storage-root", type=Path, required=True)
    parser.add_argument("--since")
    parser.add_argument("--dedupe-by-day", action="store_true")
    parser.add_argument(
        "--provider",
        choices=("bharatstock", "nse-bhavcopy"),
        default="bharatstock",
    )
    parser.add_argument("--output", choices=("json",), required=True)
    args = parser.parse_args(argv)
    if not args.storage_root.is_absolute():
        sys.stderr.write("invalid arguments\n")
        return 2
    try:
        handles = _select(args.storage_root, args.since, args.dedupe_by_day)
        pages = [
            _page(args.storage_root, handle, provider=args.provider)
            for handle in handles
        ]
    except Exception as error:  # noqa: BLE001 - redacted public boundary
        sys.stderr.write(f"unavailable: {type(error).__name__}\n")
        return 1
    states = [page["state"] for page in pages]
    summary = {
        "pages": len(pages),
        "complete": states.count("COMPLETE"),
        "partial": states.count("PARTIAL"),
        "unavailable": states.count("UNAVAILABLE"),
        "candidate_rows": sum(_integer(page.get("candidate_rows")) for page in pages),
        "candidate_hits": sum(_integer(page.get("candidate_hits")) for page in pages),
        "missed_opportunities": sum(
            _integer(page.get("missed_opportunities")) for page in pages
        ),
        "opportunities": sum(_integer(page.get("opportunities")) for page in pages),
    }
    segments: dict[tuple[str, str], list[dict[str, object]]] = {}
    for page in pages:
        identity = page.get("scanner_runtime_code_identity_sha256")
        key = (
            args.provider,
            identity if isinstance(identity, str) and identity else "UNAVAILABLE",
        )
        segments.setdefault(key, []).append(page)
    segment_reports: list[dict[str, object]] = []
    for (segment_provider, identity), segment_pages in sorted(segments.items()):
        segment_states = [page["state"] for page in segment_pages]
        segment_reports.append(
            {
                "provider": segment_provider,
                "scanner_runtime_code_identity_sha256": identity,
                "pages": len(segment_pages),
                "complete": segment_states.count("COMPLETE"),
                "partial": segment_states.count("PARTIAL"),
                "unavailable": segment_states.count("UNAVAILABLE"),
                "series_state": (
                    "COMPLETE"
                    if segment_states
                    and all(state == "COMPLETE" for state in segment_states)
                    else "PENDING"
                ),
            }
        )
    report = {
        "schema": SCHEMA,
        "selection": {
            "since": args.since,
            "dedupe_by_day": args.dedupe_by_day,
            "provider": args.provider,
            "handles": handles,
        },
        "summary": summary,
        "segments": segment_reports,
        "series_state": "COMPLETE"
        if states and all(s == "COMPLETE" for s in states)
        else "PENDING",
        "pages": pages,
    }
    report["report_identity_sha256"] = _digest(report)
    sys.stdout.write(json.dumps(report, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
