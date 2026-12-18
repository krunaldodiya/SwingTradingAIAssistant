"""Exact-security evidence audit. Historical PDFs are retrospective only."""

import argparse
import json
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_known_industry as study
import industry_month_end as monthly
import portfolio_research as engine
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_classification_audit_v1.json")
IST = timezone(timedelta(hours=5, minutes=30))


def sources():
    root = Path.home() / "SwingTradingAIAssistantData"
    snapshots = {
        k: engine.snapshot(root, k, f, n)
        for k, f, n in [
            ("nifty200", "nifty-universe-v3.json", 200),
            ("nifty500", "nifty100-nifty500.json", 501),
        ]
    }
    receipts, dated, manifest, _ = engine.retained_industry_history(root, snapshots)
    saved = json.loads((monthly.HERE / "industry_month_end_v1.json").read_bytes())
    reports = monthly.monthly()
    if {str(d): v[0] for d, v in reports.items()} != saved["months"]:
        raise ValueError("monthly evidence changed")
    prior = {
        date.fromisoformat(meta["report_date"][:7] + "-01"): rows
        for meta, rows, _ in reports.values()
    }
    return (
        receipts,
        dated,
        prior,
        engine.paper_digest(sorted(engine.paper_digest(row) for row in manifest)),
    )


def labels(code, day, source):
    receipts, dated, monthly_rows, _ = source
    cutoff = datetime.combine(day, time(15, 30), IST)
    effective = {
        v
        for seen, start, end, v in dated.get(code, ())
        if seen < cutoff and start <= day <= end and study.known(v)
    }
    seen = [
        (at, v) for at, v in receipts.get(code, ()) if at < cutoff and study.known(v)
    ]
    latest = max((at for at, _ in seen), default=None)
    captured = {v for at, v in seen if at == latest}
    previous = (day.replace(day=1) - timedelta(days=1)).replace(day=1)
    rows = monthly_rows.get(previous)
    prior = rows.get(code, (None,))[0] if rows else None
    if len(effective | captured) > 1:
        return None, None, prior, "conflict"
    return (
        next(iter(effective), None),
        next(iter(captured), None),
        prior,
        "has_month" if rows else "no_month",
    )


def record(rows, stage, day, code, current, source):
    effective, receipt, prior, status = labels(code, day, source)
    for period in ("all", str(day.year)):
        key = "known" if study.known(current) else "unknown"
        row = rows[f"{stage}/{period}/{key}"]
        row["observations"] += 1
        row[status] += 1
        row["effective"] += bool(effective)
        row["receipt"] += bool(receipt)
        row["effective_matches"] += bool(effective and effective == current)
        row["prior_exact_id"] += study.known(prior)
        row["prior_same_text"] += bool(study.known(prior) and current == prior)


def main(original, sync):
    ref = json.loads(study.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(study.__file__)) != ref["runner"]:
        raise ValueError("changed driver or output exists")
    source = sources()
    reports = []
    runner = study.arm
    admit = study.admit

    def tracked(mode, context, extra, identity, expected, rows, size, evaluate):
        if mode != "known":
            return runner(
                mode, context, extra, identity, expected, rows, size, evaluate
            )
        days = context[1][-1]
        ids = context[8]
        ranked, order = engine.rank_first_order_provenance(
            context[2], context[1][0], review_indices=range(len(days))
        )
        counts = defaultdict(Counter)
        calls = []

        def capture(orders, industries, stats):
            i = len(calls)
            d = days[i]
            calls.append(d)
            if list(ranked[i]["breadth"]) != list(context[3][i]["breadth"]):
                raise ValueError("changed original shortlist")
            for stage, names in (
                ("top20", order[i][:20]),
                ("shortlist", ranked[i]["breadth"]),
                ("proposed", orders),
            ):
                for name in names:
                    record(counts, stage, d, ids[name], industries.get(name), source)
            return admit(orders, industries, stats)

        with patch.object(study, "admit", capture):
            runner(mode, context, extra, identity, expected, rows, size, evaluate)
        if (
            calls != list(days)
            or counts["proposed/all/unknown"]["observations"]
            != rows[-1]["flow"]["unknown_removed"]
        ):
            raise ValueError("decision count mismatch")
        reports.append({"extra": extra, "counts": counts})

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(study, "OUTPUT", Path(tmp) / "known.json"),
        patch.object(study, "arm", tracked),
    ):
        study.main(original, sync)
        if json.loads(study.OUTPUT.read_bytes()) != ref or len(reports) != 2:
            raise ValueError("account mismatch")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(study.OUTPUT),
                "runner": checksum(Path(__file__)),
                "manifest": source[3],
                "monthly": checksum(monthly.HERE / "industry_month_end_v1.json"),
                "reports": reports,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    import delivery_weak_new_issuer_v3 as sync

    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", required=True, type=Path)
    main(parser.parse_args().original_repo, sync)
