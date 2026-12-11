#!/usr/bin/env python3
"""Print the exact retained NSE trading sessions for a requested range.

The daily capture pass uses this authoritative schedule-derived list instead of
inferring sessions from whatever raw bhavcopy happens to be cached. A missing
middle session therefore fails the adjusted capture instead of disappearing.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from swing_trading_ai_assistant.market_data.stock_eligibility_v3 import (
    nse_expected_sessions,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="print-nse-sessions")
    parser.add_argument("--storage-root", type=Path, required=True)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    args = parser.parse_args(argv)
    if not args.storage_root.is_absolute() or args.start > args.end:
        sys.stderr.write("invalid arguments\n")
        return 2
    try:
        sessions = nse_expected_sessions(args.storage_root, args.start, args.end)
    except ValueError as error:
        sys.stderr.write(f"expected_sessions_unavailable: {error}\n")
        return 2
    for session in sessions:
        print(session.isoformat())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
