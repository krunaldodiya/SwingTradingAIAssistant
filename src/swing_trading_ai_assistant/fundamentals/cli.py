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

from .directory import CompanyRecord, list_companies
from .fetch import LIST_PERIODS, FundamentalsFetchError, fetch_symbol
from .store import load_symbol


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
    companies = subparsers.add_parser(
        "companies", help="List official company symbols you can pass to fetch"
    )
    companies.add_argument(
        "--filter",
        default=None,
        help="Case-insensitive text matched against symbol and company name",
    )
    companies.add_argument(
        "--all-series",
        action="store_true",
        help="Include non-EQ series (default: main EQ segment only)",
    )
    load = subparsers.add_parser(
        "load", help="Parse retained fetch payloads into the PIT store"
    )
    load.add_argument("--symbol", default=None, help="Single symbol to load")
    load.add_argument(
        "--all",
        action="store_true",
        help="Load every symbol directory found in --in-dir",
    )
    load.add_argument("--in-dir", required=True, help="Fetch output directory")
    load.add_argument("--out-root", required=True, help="Parsed store root directory")
    return parser


def _print_companies_table(records: tuple[CompanyRecord, ...]) -> None:
    headers = ("SYMBOL", "NAME", "SERIES", "ISIN")
    rows = [(r.symbol, r.name, r.series, r.isin) for r in records]
    widths = [
        max([len(header), *(len(row[col]) for row in rows)]) if rows else len(header)
        for col, header in enumerate(headers)
    ]

    def render(cells: tuple[str, ...]) -> str:
        return "  ".join(
            cell.ljust(width) for cell, width in zip(cells, widths, strict=True)
        )

    print(render(headers))
    print(render(tuple("─" * w for w in widths)))
    for row in rows:
        print(render(row))
    print(f"{len(rows)} companies")


def main(
    argv: Sequence[str] | None = None, *, transport: HttpTransport | None = None
) -> int:
    """Run the fundamentals CLI. Exit 0 clean, 3 typed/item failures."""
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    if args.command == "companies":
        try:
            records = list_companies(
                transport if transport is not None else UrllibHttpTransport(),
                filter_text=str(args.filter) if args.filter else None,
                series=None if args.all_series else "EQ",
            )
        except FundamentalsFetchError as exc:
            sys.stderr.write(f"{exc.code}\n")
            return 3
        _print_companies_table(records)
        return 0
    if args.command == "load":
        in_dir = Path(str(args.in_dir))
        out_root = Path(str(args.out_root))
        if args.all:
            symbols = (
                sorted(p.name for p in in_dir.iterdir() if p.is_dir())
                if in_dir.is_dir()
                else []
            )
        elif args.symbol:
            symbols = [str(args.symbol)]
        else:
            sys.stderr.write("INVALID_ARGUMENT\n")
            return 3
        summaries: list[dict[str, object]] = []
        failed_total = 0
        for sym in symbols:
            try:
                loaded = load_symbol(in_dir, out_root, sym)
            except FundamentalsFetchError as exc:
                summaries.append({"symbol": sym.upper(), "error": exc.code})
                failed_total += 1
                continue
            failed_total += len(loaded.filings_failed)
            summaries.append(
                {
                    "symbol": loaded.symbol,
                    "filings_processed": loaded.filings_processed,
                    "failed": len(loaded.filings_failed),
                    "failures": [
                        {"seq": seq, "error_code": code}
                        for seq, code in loaded.filings_failed
                    ],
                    "rows_by_basis": loaded.rows_by_basis,
                }
            )
        payload: dict[str, object] = (
            {"symbols": summaries} if args.all else (summaries[0] if summaries else {})
        )
        print(json.dumps(payload, sort_keys=True))
        return 3 if failed_total else 0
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
