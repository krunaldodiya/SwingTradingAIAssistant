"""CLI for candidate-level swing analysis over a retained scan page."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import cast

from .research_levels import (
    build_research_levels_report,
    render_research_levels_table,
)
from .research_tier import (
    build_research_tier_report,
    render_research_tier_table,
    verify_analysis_identity,
)
from .scan_decision_evidence import admit_retained_scan_document_v1
from .swing_analysis import SCHEMA, analyze_lifecycle, analyze_scan

_MAX_ANALYSIS_BYTES = 8 * 1024 * 1024
_MAX_SCAN_BYTES = 16 * 1024 * 1024


def _read_analysis(path: Path) -> tuple[dict[str, object], str]:
    if not path.is_absolute():
        raise ValueError("absolute analysis path required")
    raw = path.read_bytes()
    if len(raw) > _MAX_ANALYSIS_BYTES:
        raise ValueError("analysis document is too large")
    payload: object = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("unsupported swing-analysis document")
    document = cast("dict[str, object]", payload)
    if document.get("schema") != SCHEMA or not verify_analysis_identity(document):
        raise ValueError("unsupported or unverified swing-analysis document")
    return document, hashlib.sha256(raw).hexdigest()


def _run_research_tier(args: argparse.Namespace) -> int:
    if args.scan_json is not None or args.storage_root is not None:
        raise ValueError("research tier reads only --analysis-json")
    if args.lifecycle:
        raise ValueError("research tier cannot run with --lifecycle")
    if args.analysis_json is None:
        raise ValueError("absolute analysis path required")
    document, document_sha256 = _read_analysis(args.analysis_json)
    report = build_research_tier_report(
        document,
        source_document_sha256=document_sha256,
        tier_version=args.tier_version,
    )
    if args.output == "table":
        sys.stdout.write(render_research_tier_table(report) + "\n")
    else:
        sys.stdout.write(
            json.dumps(report, ensure_ascii=True, sort_keys=True, allow_nan=False)
            + "\n"
        )
    return 0


def _read_scan(path: Path) -> tuple[dict[str, object], str]:
    if not path.is_absolute():
        raise ValueError("absolute scan path required")
    raw = path.read_bytes()
    if len(raw) > _MAX_SCAN_BYTES:
        raise ValueError("scan document is too large")
    scan = admit_retained_scan_document_v1(raw)
    return scan, hashlib.sha256(raw).hexdigest()


def _run_levels(args: argparse.Namespace) -> int:
    if args.lifecycle or args.research_tier:
        raise ValueError("levels cannot run with lifecycle or research tier")
    if args.storage_root is not None:
        raise ValueError("levels reads only --scan-json and --analysis-json")
    if args.scan_json is None or args.analysis_json is None:
        raise ValueError("--scan-json and --analysis-json are required")
    analysis, analysis_sha256 = _read_analysis(args.analysis_json)
    scan, scan_sha256 = _read_scan(args.scan_json)
    report = build_research_levels_report(
        analysis,
        scan,
        analysis_document_sha256=analysis_sha256,
        scan_document_sha256=scan_sha256,
        symbol=args.symbol,
    )
    if args.output == "table":
        sys.stdout.write(render_research_levels_table(report) + "\n")
    else:
        sys.stdout.write(
            json.dumps(report, ensure_ascii=True, sort_keys=True, allow_nan=False)
            + "\n"
        )
    return 0


def _run_analysis(args: argparse.Namespace) -> int:
    if args.scan_json is None:
        raise ValueError("--scan-json is required")
    if not args.scan_json.is_absolute():
        raise ValueError("absolute path required")
    if args.output != "json":
        raise ValueError("analysis output is json only")
    if args.lifecycle:
        if args.storage_root is None or not args.storage_root.is_absolute():
            raise ValueError("absolute storage root required")
        if args.analysis_json is not None and not args.analysis_json.is_absolute():
            raise ValueError("absolute analysis path required")
        report = analyze_lifecycle(
            args.scan_json, args.storage_root, args.analysis_json
        )
    else:
        if args.analysis_json is not None:
            raise ValueError("lifecycle options require --lifecycle")
        report = analyze_scan(
            args.scan_json,
            provider=args.provider,
            storage_root=args.storage_root,
        )
    sys.stdout.write(
        json.dumps(report, ensure_ascii=True, sort_keys=True, allow_nan=False) + "\n"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="swing-analysis")
    parser.add_argument("--scan-json", type=Path)
    parser.add_argument("--storage-root", type=Path)
    parser.add_argument("--analysis-json", type=Path)
    parser.add_argument("--lifecycle", action="store_true")
    parser.add_argument("--research-tier", action="store_true")
    parser.add_argument("--levels", action="store_true")
    parser.add_argument("--symbol")
    parser.add_argument(
        "--provider",
        choices=("bharatstock", "nse-bhavcopy"),
        required=False,
        help="provider history profile for candidate analysis",
    )
    parser.add_argument(
        "--tier-version",
        choices=("v1", "v2"),
        default="v1",
        help="Research tier policy version (default v1)",
    )
    parser.add_argument("--output", choices=("json", "table"), required=True)
    args = parser.parse_args(argv)
    if (
        not (args.levels or args.research_tier or args.lifecycle)
        and args.provider is None
    ):
        parser.error("--provider is required for candidate analysis")
    try:
        if args.levels:
            return _run_levels(args)
        if args.research_tier:
            return _run_research_tier(args)
        return _run_analysis(args)
    except Exception as error:  # noqa: BLE001 - closed CLI error boundary
        sys.stderr.write(f"swing analysis unavailable: {type(error).__name__}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
