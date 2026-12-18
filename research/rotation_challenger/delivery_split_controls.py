"""Offline paired controls for notice-backed split and identity corrections."""

import argparse
import json
from collections import Counter
from datetime import date
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_bear_hold_capacity as study
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_split_controls_v1.json")
AUDIT = OUTPUT.with_name("delivery_abbreviated_actions_v1.json")


def verify_panel(raw, case, old, new, ex, transition):
    prior, split, after = case["quotes"]
    for quote, s in ((prior, old), (split, old), (after, new)):
        if s is None:
            continue
        d = date.fromisoformat(quote["session"])
        if d not in raw[s].date_to_idx or not isclose(
            float(raw[s].bars[raw[s].date_to_idx[d]].close),
            float(quote["close"]),
            abs_tol=1e-6,
        ):
            raise ValueError("panel price differs for " + case["eq_ticker"])
    if max(raw[old].date_to_idx) != ex or (
        new and min(raw[new].date_to_idx) != transition
    ):
        raise ValueError("overlapping identities")


def adjust(panel, inputs, ids, cases):
    raw = panel[0]
    keys = {isin: key for key, isin in ids.items()}
    if len(keys) != len(ids):
        raise ValueError("ambiguous identities")
    actions = {d: dict(v) for d, v in inputs[0].items()}
    locks = {d: set(v) for d, v in inputs[1].items()}
    transfers = {d: dict(v) for d, v in inputs[6].items()}
    records = {}
    changed = {}
    for case in cases:
        prior, split, after = case["quotes"]
        old, new = keys.get(split["isin"]), keys.get(after["isin"])
        ex, transition = (date.fromisoformat(r["session"]) for r in (split, after))
        summary = records[case["eq_ticker"]] = {
            "old": old is not None,
            "new": new is not None,
            "status": case["status"],
        }
        if case["status"] != "candidate" or old is None:
            continue
        if (
            split["isin"] != case["notice_isin"]
            or prior["isin"] != split["isin"]
            or split["isin"] == after["isin"]
        ):
            raise ValueError("unbound event")
        verify_panel(raw, case, old, new, ex, transition)
        pair = {old, new} - {None}
        if any(
            pair.intersection(actions.get(d, {}))
            or pair.intersection(transfers.get(d, {}))
            or pair.intersection(transfers.get(d, {}).values())
            for d in (ex, transition)
        ):
            raise ValueError("duplicate or conflicting terms")
        actions.setdefault(ex, {})[old] = case["factor"]
        changed[old] = ex
        for d in (ex, transition):
            locks.setdefault(d, set()).update(pair)
        summary["status"] = "feature_only_no_successor"
        if new:
            transfers.setdefault(transition, {})[old] = new
            summary["status"] = "bridged"
    return (actions, locks, *inputs[2:6], transfers, *inputs[7:]), changed, records


def prepare(args, cases):
    engine, panel, features, original = args[:4]
    inputs, changed, records = adjust(panel, args[9], args[10], cases)
    if not changed:
        raise ValueError("no corrections")
    print(records, flush=True)
    # All newly adjusted bars are terminal predecessor quotes. Preserve every prior scale.
    data = dict(features[0])
    for name, ex in changed.items():
        series = data[name]
        if series.bars[-1].session != ex:
            raise ValueError("feature boundary differs")
        rebuilt = engine.causal_feature_panel(
            ({name: series}, *features[1:]),
            {ex: {name: inputs[0][ex][name]}},
            compute_cross=False,
        )[0][name]
        if list(rebuilt.bars[:-1]) != list(series.bars[:-1]):
            raise ValueError("earlier prices changed")
        data[name] = rebuilt
    updated = engine.membership_cross_section((data, *features[1:]))
    orders = dict(original)
    indices = {d: i for i, d in enumerate(panel[-1])}
    rankings = {}
    for day in set(changed.values()):
        i = indices[day]
        replacement, ranking = engine.rank_first_order_provenance(
            updated, panel[0], review_indices=[i]
        )
        orders.update(replacement)
        rankings.update(ranking)
    oldreg = engine.daily_retention_decision_regimes(features, original)
    regimes = engine.daily_retention_decision_regimes(updated, orders)
    delta = {d for d in oldreg if regimes[d] != oldreg[d]}
    cross_days = {d for d in panel[-1] if features[1][4].get(d) != updated[1][4].get(d)}
    if (delta | cross_days) - set(changed.values()):
        raise ValueError("change outside terminal session")
    audit = {
        "cases": records,
        "regime_values_changed": len(delta),
        "regime_labels_changed": sum(oldreg[d][0] != regimes[d][0] for d in delta),
        "breadth_changed": len(cross_days),
        "shortlist_changed": sum(
            list(orders[i]["breadth"].items()) != list(original[i]["breadth"].items())
            for i in rankings
        ),
    }
    return updated, orders, rankings, regimes, indices, inputs, audit


def activity(fills, ids, cases, actions, transfers):
    out = {}
    for case in cases:
        _, ex, change = case["quotes"]
        start, end = (
            date.fromisoformat(ex["session"]),
            date.fromisoformat(change["session"]),
        )
        key = next((key for key, code in ids.items() if code == ex["isin"]), None)
        if key is None:
            continue
        ledger = Counter()
        for d, _, s, side, q, _, _, phase in fills:
            if s == key and d < start:
                ledger[d, phase] += q if side == "BUY" else -q
        units = Counter()
        for day in sorted(
            {d for d, _ in ledger}
            | {d for d in actions if d < start and key in actions[d]}
        ):
            for phase in study.research.rotation.PHASES:
                units[phase] *= actions.get(day, {}).get(key, 1)
                units[phase] += ledger[day, str(phase)] + ledger[day, phase]
        if any(
            key in pair.values() for d, pair in transfers.items() if d < start
        ) or any(q < 0 for q in units.values()):
            raise ValueError("prior custody requires reconciliation")
        out[case["eq_ticker"]] = {
            "prior_units": sum(units.values()),
            "orders_before": sum(s == key and d < start for d, _, s, *_ in fills),
            "boundary_fills": sum(
                start <= d <= end and ids[s] in {ex["isin"], change["isin"]}
                for d, _, s, *_ in fills
            ),
        }
    return out


def paired_reviews(native, separate):
    def factory(enabled, changed, *args):
        if separate:
            raise ValueError("review sequence")
        separate.append(native(enabled, [], *args))
        return native(enabled, changed, *args)

    return factory


def main(original):
    ref = json.loads(study.OUTPUT.read_bytes())
    cases = json.loads(AUDIT.read_bytes())["cases"]
    if OUTPUT.exists() or checksum(Path(study.__file__)) != ref["study_sha256"]:
        raise ValueError("source drift or output exists")
    prior = study.replay
    native = study.retention_review
    inspect = study.capacity.audit_run
    cache = []
    results = []

    separate = []

    factory = paired_reviews(native, separate)

    def replay(*args):
        unchanged = separate.pop()
        if not args[8]:
            return prior(*args)
        activity_rows = []

        def observe(*items):
            activity_rows.append(
                activity(items[3], args[10], cases, items[7][0], items[7][2])
            )
            return inspect(*items)

        with patch.object(study.capacity, "audit_run", observe):
            control = prior(*args)
            if not cache:
                cache.append(prepare(args, cases))
            features, orders, ranks, regimes, indices, inputs, _ = cache[0]
            override = native(
                args[6] == "bear_hold",
                [],
                args[0],
                ranks,
                indices,
                regimes,
                features[2],
                inputs[4],
            )

            def decide(day, book, weights):
                return (override if indices[day] in ranks else unchanged)(
                    day, book, weights
                )

            trial = prior(
                *args[:2],
                features,
                orders,
                *args[4:9],
                inputs,
                args[10],
                decide,
                args[-1],
            )
        if trial["status"] != "VERIFIED" or len(activity_rows) != 2:
            raise ValueError("account invalid " + trial["status"])
        results.append(
            {
                "account": trial,
                "activity": activity_rows,
                "same_nav": trial["nav_sha256"] == control["nav_sha256"],
                "same_trades": trial["fills_sha256"] == control["fills_sha256"],
            }
        )
        return control

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(study, "OUTPUT", Path(tmp) / "control.json"),
        patch.object(study, "replay", replay),
        patch.object(study, "retention_review", factory),
    ):
        study.main(original)
        if (
            json.loads(study.OUTPUT.read_bytes()) != ref
            or len(results) != 4
            or separate
        ):
            raise ValueError("reference differs")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "source": checksum(study.OUTPUT),
                "audit": checksum(AUDIT),
                "coverage": cache[0][-1],
                "results": results,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
