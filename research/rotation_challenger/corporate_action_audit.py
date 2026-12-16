"""Match observed held-price discontinuities to retained action notices."""

import csv
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    events = {}
    with (HERE / "observed_jumps.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            events.setdefault((row["symbol"], row["day"]), set()).add(row["model"])
    matches = {key: set() for key in events}
    for path in (Path(sys.argv[1]) / "corporate-actions").rglob("*.json"):
        data = json.loads(path.read_text())
        if not isinstance(data, list):
            continue
        for action in data:
            if not isinstance(action, dict):
                continue
            try:
                day = (
                    datetime.strptime(action.get("exDate", ""), "%d-%b-%Y")
                    .date()
                    .isoformat()
                )
            except (TypeError, ValueError):
                continue
            key = action.get("symbol"), day
            if key in matches:
                matches[key].add((str(action.get("subject", "")), path.name))
    out = [
        {
            "symbol": symbol,
            "date": day,
            "models": sorted(events[symbol, day]),
            "notices": [
                {"subject": subject, "file": filename}
                for subject, filename in sorted(matches[symbol, day])
            ],
        }
        for symbol, day in sorted(events)
    ]
    (HERE / "corporate_action_matches.json").write_text(
        json.dumps(
            {
                "status": "notice_matches_only_not_entitlement_reconciliation",
                "events": out,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
