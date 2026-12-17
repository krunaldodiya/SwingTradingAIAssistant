"""Retrospective conditional-on-fill calibration, never an entry signal."""

import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date

from daily_delivery_fee_evidence import DIRECTORY_NAME
from delivery_costs import audit_delivery_orders


def matured_groups(cohorts):
    seen = set()
    groups = []
    unavailable = Counter()
    for row in cohorts:
        day = date.fromisoformat(row["review_date"])
        kind = row["original_kind"]
        status = row["status"]
        key = day, kind, status
        count, wins = row["count"], row["observed_wins"]
        if (
            key in seen
            or type(count) is not int
            or type(wins) is not int
            or count <= 0
            or not 0 <= wins <= count
        ):
            raise ValueError("invalid or duplicate daily cohort")
        seen.add(key)
        if status != "observed":
            if wins:
                raise ValueError("unavailable outcomes cannot have wins")
            unavailable[status] += count
            continue
        maturity = date.fromisoformat(row["maturity_date"])
        if maturity <= day or kind not in {
            "new_portfolio_company",
            "existing_company_new_allocation",
            "existing_allocation_add",
        }:
            raise ValueError("invalid observed cohort maturity or classification")
        groups.append((day, maturity, kind, count, wins))
    return sorted(groups), dict(unavailable)


def estimate_scores(cohorts):
    """Match pooled and category frequencies with a 50% forecast on the same rows."""
    rows, _ = matured_groups(cohorts)
    pending = iter(sorted(rows, key=lambda row: row[1]))
    next_row = next(pending, None)
    histories = defaultdict(Counter)
    dates = defaultdict(set)
    for day, _, kind, n, wins in rows:
        while next_row and next_row[1] < day:
            review, _, category, total, correct = next_row
            for group in ("pooled", category):
                histories[group].update(total=total, wins=correct)
                dates[group].add(review)
            next_row = next(pending, None)
        if histories[kind]["total"] < 100 or len(dates[kind]) < 10:
            continue
        yield (
            day,
            kind,
            n,
            wins,
            tuple(
                histories[g]["wins"] / histories[g]["total"] for g in ("pooled", kind)
            ),
        )


def score_fills(cohorts):
    cohorts = list(cohorts)
    rows, unavailable = matured_groups(cohorts)
    scores = defaultdict(Counter)
    for day, kind, n, wins, (pooled, conditional) in estimate_scores(cohorts):
        for key in ("all", kind, str(day.year)):
            stats = scores[key]
            stats.update(scored=n, wins=wins)
            for model, p in (
                ("pooled", pooled),
                ("conditional", conditional),
                ("fixed", 0.5),
            ):
                stats[model + "_loss"] += wins * (1 - p) ** 2 + (n - wins) * p**2
                stats[model + "_expected"] += n * p
    return {
        "unavailable": unavailable,
        "observed": sum(row[3] for row in rows),
        "scores": {
            key: {
                "scored": c["scored"],
                "wins": c["wins"],
                "actual": c["wins"] / c["scored"],
                **{
                    name: c[name] / c["scored"]
                    for name in c
                    if name.endswith(("_expected", "_loss"))
                },
            }
            for key, c in scores.items()
        },
    }


def audit_saved_accounts(source, storage_root):
    """Return only aggregate fee and calibration results for the two frozen ledgers."""
    raw = source.read_bytes()
    rows = json.loads(raw)["results"]
    if sorted(row["bps"] for row in rows) != [25, 50]:
        raise ValueError("expected both distinct flat-cost controls")
    results = []
    for row in rows:
        bps = row["bps"]
        ledger = storage_root / "reports" / DIRECTORY_NAME / f"fills-{bps}bps.csv"
        if (
            ledger.is_symlink()
            or ledger.stat().st_mode & 0o077
            or not ledger.resolve().is_relative_to(storage_root.resolve())
        ):
            raise ValueError("unsafe delivery audit evidence")
        evidence = ledger.read_bytes()
        fees = audit_delivery_orders(
            csv.DictReader(evidence.decode().splitlines()), bps
        )
        cohorts = row["filled_20_session_company_outcomes"]["cohorts"]
        if (
            abs(float(fees["reference"]) - row["metrics"]["fees_inr"]) > 0.01
            or sum(r["count"] for r in cohorts) != fees["orders"] - fees["sales"]
        ):
            raise ValueError("delivery evidence and outcome populations differ")
        results.append(
            {
                "bps": bps,
                "ledger_sha256": hashlib.sha256(evidence).hexdigest(),
                "fees": fees,
                "calibration": score_fills(cohorts),
            }
        )
    return {"source_sha256": hashlib.sha256(raw).hexdigest(), "results": results}
