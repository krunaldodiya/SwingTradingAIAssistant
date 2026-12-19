"""Retrospective press-file comparison only. No clearance or paper custody."""

import csv
import hashlib
import io
import json
import os
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from zipfile import ZipFile

import broker_identity
import delivery_watchlist_audit as audit

from swing_trading_ai_assistant.market_data.http import UrllibHttpTransport

DAYS = tuple(date(2026, 12, n) for n in (7, 8, 9, 10, 11, 14, 15, 16, 17, 18))
ROOT = Path.home() / "SwingTradingAIAssistantData" / "research-press-comparison-v1"
HEADER = "SERIES,SYMBOL,SECURITY,RECORD_DT,BC_STRT_DT,BC_END_DT,EX_DT,ND_STRT_DT,ND_END_DT,PURPOSE"
LIMIT = 8000000


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def url(day):
    return f"https://nsearchives.nseindia.com/archives/equities/bhavcopy/pr/PR{day:%d%m%y}.zip"


def parse(raw, day):
    if not 0 < len(raw) <= LIMIT:
        raise ValueError("archive size")
    with ZipFile(io.BytesIO(raw)) as z:
        name = f"bc{day:%d%m%Y}.csv"
        members = [f for f in z.infolist() if f.filename.casefold() == name]
        if (
            len(members) != 1
            or members[0].filename != name
            or members[0].file_size > 1000000
        ):
            raise ValueError("missing or ambiguous table")
        body = z.read(members[0])
    reader = csv.reader(io.StringIO(body.decode("utf-8-sig"), newline=""), strict=True)
    if next(reader, None) != HEADER.split(","):
        raise ValueError("unexpected header")
    rows = []
    for cells in reader:
        if len(cells) != 10 or any(not cells[i].strip() for i in (0, 1, 9)):
            raise ValueError("invalid row")
        series, symbol, *_, purpose = (s.strip() for s in cells)
        when = date.fromisoformat(cells[6]) if cells[6] else None
        rows.append((series, symbol, when, purpose))
    if not rows:
        raise ValueError("no rows")
    return rows, digest(body)


def fetch(directory, day, client):
    path = directory / f"PR{day:%d%m%y}.zip"
    if path.is_symlink():
        raise ValueError("unsafe cache")
    if not path.exists():
        response = client.get(url(day), {"User-Agent": "Mozilla/5.0"})
        if (
            response.status_code != 200
            or response.response_url != url(day)
            or response.request_url != url(day)
        ):
            raise ValueError("wrong response")
        parse(response.body, day)
        broker_identity._publish(directory, path.name, response.body)
    if not path.is_file() or path.stat().st_size > LIMIT:
        raise ValueError("bad cached archive")
    raw = broker_identity._read(path, LIMIT, datetime.now(UTC))
    rows, table = parse(raw, day)
    return rows, {
        "archive_sha256": digest(raw),
        "table_sha256": table,
        "rows": len(rows),
        "missing_ex_date": sum(not r[2] for r in rows),
        "undated_eq": sum(r[0] == "EQ" and not r[2] for r in rows),
    }


def inputs():
    ROOT.mkdir(mode=0o700, exist_ok=True)
    if (
        ROOT.is_symlink()
        or ROOT.stat().st_uid != os.geteuid()
        or ROOT.stat().st_mode & 0o077
    ):
        raise ValueError("unsafe research directory")
    client = UrllibHttpTransport(max_body_bytes=LIMIT, timeout_seconds=18)
    return {day: fetch(ROOT, day, client) for day in DAYS}


def events(rows, target):
    return Counter(
        (s, purpose)
        for series, s, ex, purpose in rows
        if series == "EQ" and ex == target
    )


def comparison(before, after, target):
    left, right = events(before, target), events(after, target)
    a, b = {s for s, _ in left}, {s for s, _ in right}
    return {
        "prior_symbols": len(a),
        "same_day_symbols": len(b),
        "shared_symbols": len(a & b),
        "prior_only_symbols": len(a - b),
        "same_day_only_symbols": len(b - a),
        "shared_terms": (left & right).total(),
        "prior_only_terms": (left - right).total(),
        "same_day_only_terms": (right - left).total(),
    }


def shortlist(root, issue, rows):

    proof = audit.audit(root, issue)
    names = {r["symbol"] for r in proof["reconstructed_evening_checks"]["rows"]}
    if len(names) != proof["shortlisted"] or len(names) != proof["verified_closes"]:
        raise ValueError("unverified shortlist")
    target = date(2026, 12, 21)
    return {
        "ranking_receipt": proof["watchlist_receipt_digest"],
        "target": str(target),
        "candidates": len(names),
        "all_series_rows": sum(ex == target for _, _, ex, _ in rows),
        "eq_rows": events(rows, target).total(),
        "candidate_rows_any_series": sum(
            ex == target and s in names for _, s, ex, _ in rows
        ),
        "candidate_undated_rows": sum(
            ex is None and s in names for _, s, ex, _ in rows
        ),
        "coverage_proven": False,
    }


def calculate():
    files = inputs()
    pairs = {
        str(b): comparison(files[a][0], files[b][0], b)
        for a, b in zip(DAYS[:-1], DAYS[1:], strict=True)
    }
    return {
        "script": digest(Path(__file__).read_bytes()),
        "archives": {str(day): v[1] for day, v in files.items()},
        "paired_issues": pairs,
        "totals": {
            k: sum(row[k] for row in pairs.values()) for k in next(iter(pairs.values()))
        },
        "friday": shortlist(ROOT.parent, DAYS[-1], files[DAYS[-1]][0]),
        "retrospective_only": True,
    }


if __name__ == "__main__":
    result = calculate()
    path = Path(__file__).with_name("delivery_press_comparison_v1.json")
    if path.exists():
        if path.is_symlink() or result != json.loads(path.read_bytes()):
            raise ValueError("different press comparison")
    else:
        with path.open("x") as f:
            json.dump(result, f, indent=2, allow_nan=False)
            f.write("\n")
    print(result["totals"], result["friday"])
