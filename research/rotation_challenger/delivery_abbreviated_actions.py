"""Receipt-bound anomaly audit. No trading eligibility or entitlement is inferred."""

import json
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import portfolio_research as engine
from delivery_reference_diagnostic import checksum
from legacy_asof_provider import LegacyAsOfProvider, nse

OUTPUT = Path(__file__).with_name("delivery_abbreviated_actions_v1.json")
PATTERN = re.compile(
    r"fv\s+splt\s+frm\s+rs\s+([1-9][0-9]*)\s+to\s+(?:rs|re)\s+([1-9][0-9]*)", re.I
)
SCREEN = re.compile(r"spl|sub[ .-]*d|face|\bf\W*v\b|bon|bns|consol|s/d", re.I)


def factor(text):
    match = PATTERN.fullmatch(text.strip())
    if not match:
        return None
    before, after = map(int, match.groups())
    return before // after if before > after and before % after == 0 else None


def agreed(revisions):
    events = defaultdict(set)
    other = set()
    total = 0
    for sha, rows in revisions.items():
        for r in rows:
            total += 1
            text = str(r.get("subject") or "").strip()
            if not SCREEN.search(text) or engine.notice_terms(r, nse)[0] is not None:
                continue
            key = tuple(r.get(k) for k in ("symbol", "isin", "exDate", "recDate"))
            value = factor(text)
            if not value:
                other.add((*key, text))
                continue
            events[(*key, value)].add(sha)
    complete = []
    for key, digests in events.items():
        if (
            digests != set(revisions)
            or any(k[:3] == key[:3] and k != key for k in events)
            or any(k[:3] == key[:3] for k in other)
        ):
            raise ValueError("revision conflict")
        complete.append(key)
    return complete, other, total


def quote(provider, day, symbol):
    archive = provider._read_cached_session(day)
    if not archive or symbol in archive.invalid_keys:
        raise ValueError("invalid archive")
    rows = [r for r in archive.rows if r.series == "EQ" and r.symbol == symbol]
    if (
        len(rows) != 1
        or not rows[0].isin
        or rows[0].isin in archive.invalid_keys
        or rows[0].close <= 0
    ):
        raise ValueError("ambiguous quote")
    r = rows[0]
    return {
        "session": str(day),
        "isin": r.isin,
        "close": str(r.close),
        "sha256": archive.sha256,
    }


def diagnose(event, provider, sessions):
    symbol, isin, ex, record, multiplier = event
    day, transition = (nse._parse_session_date(x, ("%d-%b-%Y",)) for x in (ex, record))
    i = sessions.index(day)
    if i == 0 or sessions[i + 1] != transition:
        raise ValueError("session gap")
    # Manual alias for discrepancy reporting only. Never eligible for automatic transfer.
    ticker = "DAAWAT" if symbol == "LTFOODS" else symbol
    before, current, after = [
        quote(provider, d, ticker) for d in sessions[i - 1 : i + 2]
    ]
    if (
        before["isin"] != current["isin"]
        or current["isin"] == after["isin"]
        or current["isin"][:6] != after["isin"][:6]
    ):
        raise ValueError("ambiguous price continuity")
    status = (
        "identity_review"
        if symbol != ticker or isin != current["isin"]
        else "candidate"
    )
    return {
        "notice_symbol": symbol,
        "notice_isin": isin,
        "eq_ticker": ticker,
        "factor": multiplier,
        "status": status,
        "quotes": [before, current, after],
    }


def audit(root):
    retained = LegacyAsOfProvider(storage_root=root, as_of=engine.study.END)
    provider = engine.NseBhavcopyProvider(storage_root=root)
    ledger = Path(__file__).with_name("nifty500_daily_delivery_closeout_v1.json")
    sessions = [
        date.fromisoformat(row[0])
        for row in json.loads(ledger.read_bytes())["accounts"][0]["daily"]
    ]
    if len(sessions) != 2961 or sorted(set(sessions)) != sessions:
        raise ValueError("unexpected calendar")
    reports = {r["month"]: r for r in engine.load_monthly_membership_reports(root)}
    cases = []
    years = {}
    residual = Counter()
    for year in range(2013, 2027):
        revisions = retained.retained_action_notices(year)
        if not revisions:
            raise ValueError("missing notices")
        events, other, total = agreed(revisions)
        years[year] = {
            "receipts": sorted(revisions),
            "rows": total,
            "abbreviated": len(events),
        }
        residual.update(r[-1] for r in other)
        cases.extend(diagnose(event, provider, sessions) for event in events)
    for case in cases:
        ex = date.fromisoformat(case["quotes"][1]["session"])
        month = str(ex.replace(day=1) - timedelta(days=1))[:7]
        report = reports.get(month)
        ticker = case["eq_ticker"]
        case["prior_month"] = month
        case["roster"] = "no_report"
        if report:
            case["roster_sha256"] = engine.paper_digest(report)
            prior = max(day for day in sessions if str(day)[:7] == month)
            ids = engine.monthly_report_identity(provider, prior, {ticker})
            case["roster"] = (
                "absent"
                if ticker not in report["symbols"]
                else "matched"
                if ids.get(ticker) == (case["quotes"][0]["isin"], "EQ")
                else "ticker_only"
            )
    return {
        "runner": checksum(Path(__file__)),
        "ledger": checksum(ledger),
        "parser": checksum(Path(engine.__file__)),
        "years": years,
        "other_screen_hits": residual,
        "cases": sorted(cases, key=lambda item: item["quotes"][1]["session"]),
    }


if __name__ == "__main__":
    result = audit(Path.home() / "SwingTradingAIAssistantData")
    with OUTPUT.open("x") as out:
        json.dump(result, out, indent=2, sort_keys=True, allow_nan=False)
        out.write("\n")
