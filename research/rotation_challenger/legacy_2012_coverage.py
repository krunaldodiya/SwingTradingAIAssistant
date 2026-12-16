"""Retrospective 2012 raw-archive and per-security quarantine audit."""

import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from legacy_asof_provider import LegacyAsOfProvider

from scripts.backfill_daily_ohlcv import resolve_instruments
from swing_trading_ai_assistant.market_data.daily_candle_provider import (
    DailyProviderError,
)


def main():
    root = Path(sys.argv[1]).resolve()
    universe = Path(sys.argv[2])
    archives = sorted((root / "raw-2010-2013").glob("2012-*.zip"))
    dates = tuple(date.fromisoformat(path.stem) for path in archives)
    provider = LegacyAsOfProvider(
        storage_root=root, as_of=date(2012, 12, 31), sessions=dates
    )
    for path, day in zip(archives, dates, strict=True):
        provider._sessions_cache[day] = provider._parse_session(day, path.read_bytes())
    instruments = resolve_instruments(universe)
    counts = Counter()
    bars = 0
    examples = {}
    for instrument in instruments:
        try:
            result = provider.fetch_daily_bars(
                instrument, date(2012, 1, 1), date(2012, 12, 31)
            )
            counts["PROVISIONAL_ROWS"] += 1
            bars += len(result)
            if len(result) != len(dates):
                counts["PROVISIONAL_INCOMPLETE"] += 1
        except DailyProviderError as error:
            counts[error.code] += 1
            examples.setdefault(error.code, [])
            if len(examples[error.code]) < 5:
                examples[error.code].append(instrument.symbol)
    result = {
        "status": "retrospective_audit_not_point_in_time_admission",
        "year": 2012,
        "archive_sessions": len(dates),
        "current_universe_instruments": len(instruments),
        "counts": dict(counts),
        "provisional_bar_count": bars,
        "examples": examples,
        "unresolved_notices": len(provider._unknown_notices),
        "limitations": [
            "archive session coverage is not an authoritative exchange calendar",
            "universe is current, not historical membership",
            "action source retrieved retrospectively with no publication history",
            "identity changes outside the observed range are not fully resolved",
            "unbooked dividends and reorganizations quarantine the affected instrument",
        ],
    }
    (Path(__file__).resolve().parent / "legacy_2012_coverage.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
