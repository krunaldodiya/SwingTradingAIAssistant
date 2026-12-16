"""Offline scoring of timestamped, binary probability forecasts.

Input forecasts must have been recorded before their outcome was known. This
module measures supplied forecasts and does not infer probabilities from ranks.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any


def _time(value: str) -> datetime:
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError("timestamps must include a timezone")
    return result


def evaluate(rows: list[dict[str, Any]], as_of: datetime) -> dict[str, Any]:
    if as_of.utcoffset() is None:
        raise ValueError("as_of must include a timezone")
    bins: list[dict[str, Any]] = [
        {"count": 0, "probability_sum": 0.0, "successes": 0} for _ in range(5)
    ]
    ids: set[str] = set()
    brier = 0.0
    scored = immature = 0
    for row in rows:
        identifier = row["id"]
        if not isinstance(identifier, str) or not identifier or identifier in ids:
            raise ValueError("forecast IDs must be unique nonempty strings")
        ids.add(identifier)
        forecast_at, outcome_at = _time(row["forecast_at"]), _time(row["outcome_at"])
        if forecast_at >= outcome_at or forecast_at > as_of:
            raise ValueError("invalid forecast or outcome timestamp")
        p = row["probability"]
        if (
            isinstance(p, bool)
            or not isinstance(p, (int, float))
            or not math.isfinite(p)
            or not 0 <= p <= 1
        ):
            raise ValueError("probability must be finite and between zero and one")
        if outcome_at > as_of:
            immature += 1
            continue
        outcome = row.get("outcome")
        if type(outcome) is not int or outcome not in (0, 1):
            raise ValueError("mature outcomes must be 0 or 1")
        bucket = bins[min(int(p * 5), 4)]
        bucket["count"] += 1
        bucket["probability_sum"] += p
        bucket["successes"] += outcome
        brier += (p - outcome) ** 2
        scored += 1
    for bucket in bins:
        n = bucket["count"]
        bucket["mean_probability"] = bucket.pop("probability_sum") / n if n else None
        bucket["observed_rate"] = bucket["successes"] / n if n else None
    return {
        "scored": scored,
        "immature": immature,
        "brier": brier / scored if scored else None,
        "bins": bins,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON array of recorded forecasts")
    parser.add_argument("--as-of", required=True, help="timezone-aware cutoff")
    args = parser.parse_args()
    raw = args.input.read_bytes()
    result = evaluate(json.loads(raw), _time(args.as_of))
    result.update(
        input_sha256=hashlib.sha256(raw).hexdigest(),
        as_of=args.as_of,
        schema="probability-measurement-v1",
    )
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
