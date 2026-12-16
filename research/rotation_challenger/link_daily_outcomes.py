"""Link retained daily decision snapshots to five-session price outcomes.

The retained snapshots are research decisions, not probability forecasts.
The caller must supply a verified session calendar and price evidence.
"""

import hashlib
from datetime import date

from swing_trading_ai_assistant.historical_evaluation.strategy_report import seal


def link(snapshot, sessions, bars, as_of):
    """Return one record per watch symbol. Incomplete data remains pending."""
    payload = dict(snapshot)
    digest = payload.pop("digest")
    if digest != seal(payload):
        raise ValueError("decision digest mismatch")
    day = date.fromisoformat(payload["session"])
    if sessions != sorted(set(sessions)) or day not in sessions:
        raise ValueError("invalid calendar or decision session")
    names = payload["research_watch"]
    if not isinstance(names, list) or len(set(names)) != len(names):
        raise ValueError("invalid watch")
    idx = sessions.index(day)
    result = []
    for symbol in names:
        event_id = hashlib.sha256(f"{digest}:{symbol}".encode()).hexdigest()
        row = {
            "event_id": event_id,
            "decision_digest": digest,
            "session": day.isoformat(),
            "symbol": symbol,
            "probability": None,
            "status": "PENDING",
            "return_pct": None,
        }
        if idx + 5 < len(sessions) and sessions[idx + 5] <= as_of:
            required = sessions[idx + 1 : idx + 6]
            series = bars.get(symbol, {})
            if all(d in series for d in required):
                entry = series[required[0]][0]
                exit_price = series[required[-1]][1]
                if entry <= 0 or exit_price <= 0:
                    raise ValueError("invalid price")
                row.update(
                    status="OBSERVED_PRICE_ONLY",
                    return_pct=100 * (exit_price / entry - 1),
                    outcome_session=required[-1].isoformat(),
                )
        result.append(row)
    return result
