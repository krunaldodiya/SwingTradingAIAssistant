"""Classify historical notice wording for review, without changing the provider."""

import json
import re
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

from swing_trading_ai_assistant.market_data.daily_candle_provider import (
    DailyProviderError,
)
from swing_trading_ai_assistant.market_data.nse_bhavcopy import _event_factor

_SPLIT = re.compile(
    r"^face\s+value\s+split\s+rs\.?\s*([0-9]+(?:\.[0-9]+)?)\s*/?-?\s+to\s+rs\.?\s*([0-9]+(?:\.[0-9]+)?)\s*/?-?\s*$",
    re.I,
)


def classify(subject):
    try:
        factor = _event_factor(subject)
        return ("provider_known", str(factor) if factor is not None else None)
    except DailyProviderError:
        text = subject.strip()
        split = _SPLIT.fullmatch(text)
        if split:
            old, new = map(Decimal, split.groups())
            if old > 0 and new > 0:
                return ("proposed_split", str(new / old))
        if text.casefold() in {"annual book closure", "annual closure"} or re.match(
            r"^div\s+of\s+rs\.?\s*[0-9]", text.casefold()
        ):
            return ("proposed_non_split_bonus", None)
        return ("unresolved", None)


def main():
    source = Path(sys.argv[1])
    rows = json.loads(source.read_text())
    results = []
    for row in rows:
        if row.get("series") == "EQ" and row.get("symbol") and row.get("subject"):
            category, factor = classify(row["subject"])
            if category != "provider_known":
                results.append(
                    {
                        "symbol": row["symbol"],
                        "ex_date": row.get("exDate"),
                        "subject": row["subject"],
                        "category": category,
                        "factor": factor,
                    }
                )
    summary = {
        "status": "offline_proposals_not_admitted",
        "source": source.name,
        "categories": dict(Counter(r["category"] for r in results)),
        "rows": results,
    }
    (Path(__file__).resolve().parent / "action_wording_2012.json").write_text(
        json.dumps(summary, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
