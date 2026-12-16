"""Describe observed panel coverage, without asserting an exchange calendar."""

import json
import sys
from collections import defaultdict
from pathlib import Path

import study


def main():
    data, _, sectors, membership, days = study.load(Path(sys.argv[1]))
    years = defaultdict(
        lambda: {
            "sessions": 0,
            "no_membership_snapshot": 0,
            "available_symbol_sessions": 0,
            "missing_member_bars": 0,
            "unknown_sector_member_sessions": 0,
        }
    )
    for day in days:
        result = years[day.year]
        result["sessions"] += 1
        snapshot = membership.snapshot_for(day)
        if snapshot is None:
            result["no_membership_snapshot"] += 1
        members = study.cohort(data, membership, day)
        for symbol in members:
            if day in data[symbol].date_to_idx:
                result["available_symbol_sessions"] += 1
            else:
                result["missing_member_bars"] += 1
            if not sectors.get(symbol):
                result["unknown_sector_member_sessions"] += 1
    payload = {
        "status": "exploratory_current_cohort_not_point_in_time_complete",
        "calendar": "observed union, not independently validated exchange sessions",
        "years": dict(years),
    }
    (study.HERE / "data_coverage.json").write_text(json.dumps(payload, indent=2) + "\n")


if __name__ == "__main__":
    main()
