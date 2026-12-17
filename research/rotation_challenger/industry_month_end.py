"""Bind retrospective month-end benchmark weights to same-date exchange identities."""

import json
from collections import Counter
from datetime import date
from pathlib import Path

import delivery_small_add_study as study
import industry_archive_audit as archive
import portfolio_research as research

HERE = Path(__file__).parent
RECEIPT = HERE / "industry_archive_audit_v1.json"


def bind(rows, bindings):
    counts = Counter(code for code, _ in bindings.values())
    bound = {}
    missing = 0
    for s, label, value, _ in rows:
        if s not in bindings or counts[bindings[s][0]] != 1:
            missing += value
        else:
            bound[bindings[s][0]] = (label, value)
    return bound, missing


def monthly():
    original = json.loads(RECEIPT.read_bytes())
    if original["extractor_sha256"] != study.file_sha(Path(archive.__file__)):
        raise ValueError("changed extraction rules")
    root = archive.ROOT.parents[1]
    provider = research.NseBhavcopyProvider(storage_root=root)
    dates = json.loads(
        (HERE / "nifty500_daily_delivery_closeout_v1.json").read_bytes()
    )["accounts"][0]["daily"]
    sessions = [date.fromisoformat(d[0]) for d in dates]
    source = {x["month"]: x for x in research.load_monthly_membership_reports(root)}
    result = {}
    for month, record in original["months"].items():
        if month < "2015-01" or "gap" in record:
            continue
        check, rows = archive.extract(archive.ROOT / (month + ".json"))
        ref = source[month]
        if record != check or ref["report_as_of"] != record["as_of"]:
            raise ValueError("different report")
        cap = archive.verify(rows, ref["symbols"])
        day = max(d for d in sessions if str(d)[:7] == month)
        if str(day) > record["as_of"]:
            raise ValueError("report predates month end")
        bindings = research.monthly_report_identity(provider, day, set(ref["symbols"]))
        bound, missing = bind(rows, bindings)
        market = provider._read_cached_session(day)
        if not bound or not market or day in result:
            raise ValueError("unverified date or identities")
        result[day] = (
            {
                "month": month,
                "report_date": record["as_of"],
                "bhavcopy_sha256": market.sha256,
                "matched": len(bound),
                "total": len(rows),
                "missing_pct": 100 * missing / cap,
                "binding_digest": research.paper_digest(bound),
            },
            bound,
            cap,
        )
    return result


if __name__ == "__main__":
    result = monthly()
    study.stable_json(
        HERE / "industry_month_end_v1.json",
        {
            "source": study.file_sha(RECEIPT),
            "runner": study.file_sha(Path(__file__)),
            "months": {str(k): v[0] for k, v in result.items()},
        },
    )
