"""CLI adapter for the permanent fundamentals fetch command (Plan 97)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from swing_trading_ai_assistant.market_data.http import (
    HttpTransport,
    UrllibHttpTransport,
)

from .fetch import LIST_PERIODS, FundamentalsFetchError, fetch_symbol


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fundamentals")
    subparsers = parser.add_subparsers(dest="command", required=True)
    fetch = subparsers.add_parser("fetch", help="Fetch official NSE results payloads")
    fetch.add_argument(
        "--symbol", required=True, help="NSE trading symbol, e.g. TATASTEEL"
    )
    fetch.add_argument("--out-dir", required=True, help="Raw evidence output directory")
    fetch.add_argument(
        "--periods",
        default=",".join(LIST_PERIODS),
        help="Comma-separated list kinds: Quarterly,Annual (default both)",
    )
    fetch.add_argument(
        "--max-periods",
        type=int,
        default=8,
        help="Latest distinct periods per kind to fetch XBRL for (default 8)",
    )
    return parser


def main(
    argv: Sequence[str] | None = None, *, transport: HttpTransport | None = None
) -> int:
    """Run the fundamentals CLI. Exit 0 clean, 3 typed/item failures."""
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    periods = tuple(p.strip() for p in str(args.periods).split(",") if p.strip())
    try:
        report = fetch_symbol(
            str(args.symbol),
            Path(str(args.out_dir)),
            transport=transport if transport is not None else UrllibHttpTransport(),
            periods=periods,
            max_periods=int(args.max_periods),
        )
    except FundamentalsFetchError as exc:
        sys.stderr.write(f"{exc.code}\n")
        return 3
    summary = {
        "symbol": report.symbol,
        "stored": sum(1 for i in report.items if i.status == "stored"),
        "already_present": sum(
            1 for i in report.items if i.status == "already_present"
        ),
        "failed": sum(1 for i in report.items if i.status == "failed"),
        "items": [
            {
                "kind": item.kind,
                "status": item.status,
                "error_code": item.error_code,
                "relative_path": item.relative_path,
                "sha256": item.sha256,
            }
            for item in report.items
        ],
    }
    print(json.dumps(summary, sort_keys=True))
    return 3 if summary["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
