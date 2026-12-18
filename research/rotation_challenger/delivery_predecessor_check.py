"""Verify predecessor EQ evidence independently of the holdings simulation."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import portfolio_research as engine
from delivery_reference_diagnostic import checksum

from swing_trading_ai_assistant.market_data.nse_bhavcopy import NseBhavcopyProvider

HERE = Path(__file__).parent
OUTPUT = HERE / "delivery_predecessor_check_v1.json"
CASES = (
    (
        "DIXON",
        "INE935N01012",
        "INE935N01020",
        "2021-03-19",
        ("20074.95", "4240.30", "4267.25"),
    ),
    (
        "LAURUSLABS",
        "INE947Q01010",
        "INE947Q01028",
        "2020-09-30",
        ("1460.85", "289.20", "287.15"),
    ),
)


def read_close(source, day, digest, name, isin):
    if (
        source is None
        or source.session != day
        or source.sha256 != digest
        or {name, isin} & set(source.invalid_keys)
    ):
        raise ValueError("archive mismatch")
    rows = [r for r in source.rows if r.isin == isin or r.symbol == name]
    if len(rows) != 1:
        raise ValueError("ambiguous identity")
    row = rows[0]
    if (
        (row.symbol, row.isin, row.series) != (name, isin, "EQ")
        or row.volume <= 0
        or row.close <= 0
    ):
        raise ValueError("invalid quote")
    return Decimal(str(row.close))


def verify(provider, days, digests, case):
    name, old, new, effective, expected = case
    i = days.index(date.fromisoformat(effective))
    window = days[i - 60 : i + 1]
    prices = [
        read_close(
            provider._read_cached_session(d),
            d,
            digests[str(d)],
            name,
            new if d == window[-1] else old,
        )
        for d in window
    ]
    if len(window) != 61 or prices[-3:] != list(map(Decimal, expected)):
        raise ValueError("transition mismatch")
    return {
        "name": name,
        "first": str(window[0]),
        "split": str(window[-2]),
        "transition": effective,
        "verified_old": 60,
        "verified_new": 1,
        "split_return_pct": float(100 * (5 * prices[-2] / prices[-3] - 1)),
        "transition_return_pct": float(100 * (prices[-1] / prices[-2] - 1)),
    }


def main():
    source = HERE / "universe_sources.json"
    digests = json.loads(source.read_bytes())["archive_digests"]
    receipt = engine.calendar_restoration_receipt(
        Path.home() / "SwingTradingAIAssistantData"
    )
    if receipt["candidate_session"] in digests:
        raise ValueError("duplicate restoration")
    digests[receipt["candidate_session"]] = receipt["candidate_bhavcopy_sha256"]
    days = sorted(map(date.fromisoformat, digests))
    provider = NseBhavcopyProvider(
        storage_root=Path.home() / "SwingTradingAIAssistantData"
    )
    results = [verify(provider, days, digests, c) for c in CASES]
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(source),
                "restored": receipt["candidate_bhavcopy_sha256"],
                "results": results,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    main()
