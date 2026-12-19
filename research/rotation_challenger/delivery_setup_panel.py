"""Matched hypothetical forward labels for 3-notice signals, independent of selection."""

import argparse
import json
from collections import Counter, defaultdict
from decimal import Decimal
from math import fsum, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_amended_cases as source
import delivery_close_setups as setups
import delivery_daytime as horizon
import delivery_loss_timing as accounting
from delivery_reference_diagnostic import checksum

trial = source.amendment.trial
framework = source.framework
OUTPUT = Path(__file__).with_name("delivery_setup_panel_v1.json")
PRIVATE = source.PRIVATE.with_name("stock-setup-panel-v1")


def inventory(panel, curve, fills, inputs, issuer):
    raw, days = panel[0], panel[-1]
    actions, _, moves, _, verified, gaps = inputs
    history = defaultdict(list)
    for fill in fills:
        history[fill[0]].append(fill)
    book, prices = {}, {}
    holdings = []
    for i, d in enumerate(days):
        carried = accounting.transition(
            book, prices, actions.get(d, {}), moves.get(d, {})
        )
        book, prices, row = accounting.session(
            d, raw, carried, history.pop(d, []), gaps, verified
        )
        if (
            abs(fsum(row[k] for k in accounting.FIELDS) - (curve[i + 1] - curve[i]))
            > 0.01
        ):
            raise ValueError("marked account mismatch")
        holdings.append({issuer(d, s) for s in book})
    if history:
        raise ValueError("unmatched trades")
    return holdings


def controls(args, prepared, features, ranks, ref, issuer):
    extra = ref["extra"]
    engine = args[0]
    capacity = trial.study.capacity
    original = capacity.audit_run
    saved = []

    def capture(*params):
        result = original(*params)
        if result["status"] != "VERIFIED":
            raise ValueError("invalid selective account")
        saved.append(inventory(*params[1:4], params[-1], issuer))
        return result

    with patch.object(engine, "rank_first_order_provenance", return_value=ranks):
        base, _, flags = trial.simulate(args, prepared, features, extra)
        source.capture.matched(base, ref["daily"])
        with patch.object(capacity, "audit_run", capture):
            result, stats, _ = trial.simulate(args, prepared, features, extra, flags)
        source.capture.matched(result, ref["selective"])
        if dict(stats) != ref["selective_counts"]:
            raise ValueError("changed selective decisions")
    (books,) = saved
    return books


def signals(features, ranks, issuer, uncertain):
    data, cross, industries, _, days = features
    calendar = cross[0]
    indices = {d: i for i, d in enumerate(calendar)}
    rows = []
    for i, d in enumerate(days):
        end = indices[d] + 1
        window = calendar[max(0, end - 141) : end]
        unknown = set().union(*(uncertain.get(x, ()) for x in window))
        excluded = set().union(*(uncertain.get(x, ()) for x in window[-61:]))
        names = list(ranks[0][i]["breadth"])
        pool = ranks[1][i]
        ids = {s: issuer(d, s) for s in pool}
        changes = {
            s: setups.returns(data.get(s), window[-61:])
            for s in pool
            if s not in excluded
        }
        leaders = setups.leadership(names, industries, ids, changes)
        freq = Counter(ids.values())
        row = {}
        for s in names:
            valid = bool(ids[s]) and freq[ids[s]] == 1
            setup = (
                setups.breakout(data.get(s), window)
                if valid and s not in unknown
                else None
            )
            row[s] = {
                "issuer": ids[s] if valid else None,
                "retrospective_industry_proxy": leaders.get(s),
                "break": setup,
            }
        rows.append(row)
    return rows


def outcome(panel, i, s, inputs, volume, cost):
    days = panel[-1]
    span = days[i : i + 22]
    if len(span) < 22:
        return ["incomplete", None, None]
    reason, v, _ = horizon.label(
        panel[0], span, s, inputs, volume, Decimal(cost) / 20000
    )
    if v is None:
        return [reason, None, None]
    series = panel[0][s]
    bars = [
        series.bars[series.date_to_idx[d]]
        for d in span[1:-1]
        if d in series.date_to_idx
    ]
    adverse = None
    if len(bars) == 20 and all(
        b.low and isfinite(b.low) and 0 < b.low <= min(b.open, b.close) and b.volume > 0
        for b in bars
    ):
        exit_open = series.bars[series.date_to_idx[span[-1]]].open
        lowest = min(exit_open, *(b.low for b in bars))
        adverse = min(0, 100 * (lowest / bars[0].open - 1))
    return [reason, v, adverse]


def experiment(args, prepared, _ranks):
    engine, panel = args[:2]
    refs = source.references()
    with source.amendment.april.supplement():
        features, overlay = trial.notices.rebuild(
            engine, prepared[0], args[10], panel[0]
        )
    if any(dict(overlay) != ref["overlay"] for ref in refs):
        raise ValueError("membership drift")
    ranks = engine.rank_first_order_provenance(
        features, panel[0], review_indices=range(len(panel[-1]))
    )
    issuer = engine.dated_retry_issuer_lookup(
        panel[0], {v: k for k, v in args[10].items()}
    )
    records = signals(features, ranks, issuer, prepared[5][8])
    days = panel[-1]
    if len(records) != 2961 or list(days) != list(features[-1]):
        raise ValueError("review calendar mismatch")
    for ref in refs:
        books = controls(args, prepared, features, ranks, ref, issuer)
        cost = ref["extra"]
        for i, (row, held) in enumerate(zip(records, books, strict=True)):
            for s, obs in row.items():
                key = obs["issuer"]
                status = None if not key or None in held else key in held
                obs[str(cost)] = [
                    status,
                    *outcome(panel, i, s, prepared[5], args[-1], cost),
                ]
    data = [[str(d), row] for d, row in zip(days, records, strict=True)]
    storage = source.capture.storage
    with (
        patch.object(storage, "PRIVATE", PRIVATE),
        patch.object(storage, "SOURCE", source.SOURCE),
        patch.object(storage, "__file__", __file__),
    ):
        storage.save(data)
    return [
        {
            "sessions": len(records),
            "names": sum(map(len, records)),
            "private": checksum(PRIVATE / "accounts.json"),
        }
    ]


def main(repo):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(framework, "OUTPUT", Path(tmp) / "panel.json"),
        patch.object(framework, "experiment", experiment),
    ):
        framework.main(repo)
        doc = json.loads(framework.OUTPUT.read_bytes())
    doc.update(
        driver=checksum(Path(__file__)),
        setups=checksum(Path(setups.__file__)),
        amended=source.SOURCE,
    )
    with OUTPUT.open("x") as fp:
        json.dump(doc, fp, indent=2, allow_nan=False)
        fp.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
