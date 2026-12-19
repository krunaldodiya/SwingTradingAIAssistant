"""Equal-horizon comparison of observed allocation sales and incoming holdings."""

import json
from collections import Counter, defaultdict
from math import ceil, isclose
from pathlib import Path
from statistics import fmean

import delivery_peer_outcomes as peer
import delivery_sale_paths as paths
from delivery_peer_repeat import SOURCE
from delivery_peer_switch import charge
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_sale_outcomes_v1.json")


def settle(book, row):
    qty = Counter()
    costs = Counter()
    for (a, s), (q, c, _) in book.items():
        qty[a, s] = q * row["actions"].get(s, 1)
        costs[a, s] = c
    for a, s, _, q, p, f in row["orders"]:
        if q < 0:
            if -q > qty[a, s]:
                raise ValueError("oversold shares")
            costs[a, s] *= 1 + q / qty[a, s]
        else:
            costs[a, s] += q * p + f
        qty[a, s] += q
    for old, new in row["transfers"].items():
        for a, s in list(qty):
            if s == old:
                qty[a, new] += qty.pop((a, s))
                costs[a, new] += costs.pop((a, s))
    return reconcile(row, qty, costs)


def reconcile(row, qty, costs):
    result = {}
    for a, s, _, q, p in row["book"]:
        if (
            q <= 0
            or not isclose(qty.pop((a, s), 0), q, abs_tol=1e-7, rel_tol=0)
            or costs[a, s] <= 0
        ):
            raise ValueError("unreconciled shares")
        result[a, s] = (q, costs[a, s], p)
    if any(qty.values()):
        raise ValueError("missing shares")
    return result


def verify_nav(rows):
    book = {}
    realized = 0
    for row in rows:
        for a, s, _, q, p, f in row["orders"]:
            if q < 0:
                n, c, _ = book[a, s]
                realized += (-q) * (p - c / (n * row["actions"].get(s, 1))) - f
        book = settle(book, row)
        unrealized = sum(n * p - c for n, c, p in book.values())
        if not isclose(
            1_000_000 + realized + unrealized, row["nav"], rel_tol=0, abs_tol=0.005
        ):
            raise ValueError("changed account balance")
    return len(rows)


def history(rows):
    book = {}
    previous = set()
    output = []
    for row in rows:
        updated = settle(book, row)
        after = {(a, k) for a, _, k, *_ in row["book"]}
        held = {k for _, k in after}
        labels = []
        for a, s, k, q, *_ in row["orders"]:
            if q > 0:
                labels.append(("buy", "addition" if (a, k) in previous else "incoming"))
                continue
            n, cost, p = book[a, s]
            state = "full" if k not in held else "held_elsewhere"
            if (a, k) in after:
                state = (
                    "trim"
                    if (a, row["transfers"].get(s, s)) in updated
                    else "same_issuer"
                )
            labels.append(("winner" if n * p > cost else "nonwinner", state))
        output.append(labels)
        previous, book = after, updated
    return output


def leg(fill, extra):
    qty, p, fee, end = fill
    if not qty > 0 or qty != int(qty) or min(p, end) <= 0 or fee < 0:
        raise ValueError("invalid leg")
    return (
        end / p - 1,
        fee / (p * qty),
        end / p * charge(end, int(qty), "SELL", extra / 20000),
    )


def compare(sales, buys, extra):
    old = [leg(o, extra) for o in sales]
    new = [leg(o, extra) for o in buys]
    keep = [r - exit_cost for r, _, exit_cost in old]
    incoming = [r - entry - exit_cost for r, entry, exit_cost in new]
    sale = fmean(f for _, f, _ in old)
    switch = fmean(incoming) - sale
    sold_values = [q * p for q, p, *_ in sales]
    bought_values = [q * p for q, p, *_ in buys]
    weighted_gross = fmean([v[0] for v in old], weights=sold_values) - fmean(
        [v[0] for v in new], weights=bought_values
    )
    weighted_net = fmean(
        [k + o[1] for k, o in zip(keep, old, strict=True)], weights=sold_values
    ) - fmean(incoming, weights=bought_values)
    return {
        "gross_wins": 100
        * (fmean(x[0] > 0 for x in old) - fmean(x[0] > 0 for x in new)),
        "weighted_gross": 100 * weighted_gross,
        "weighted_net": 100 * weighted_net,
        "gross": 100 * (fmean(r for r, *_ in old) - fmean(r for r, *_ in new)),
        "keep": 100 * fmean(keep),
        "incoming": 100 * fmean(incoming),
        "switch": 100 * switch,
        "net": 100 * (fmean(keep) - switch),
        "keep_win": 100 * fmean(x > 0 for x in keep),
        "switch_win": 100 * fmean(x > sale for x in incoming),
        "wins": 100 * (fmean(x > 0 for x in keep) - fmean(x > sale for x in incoming)),
        "ahead": 100 * (fmean(keep) > switch),
    }


def average(rows):
    return {key: fmean(r[key] for r in rows) for key in rows[0]}


def bucket(row, tags, quotes, pool, counts):
    sales = defaultdict(list)
    buys = defaultdict(list)
    for order, (kind, state), (reason, end) in zip(
        row["orders"], tags, quotes, strict=True
    ):
        a, s, _, q, p, f = order
        if (reason == "measured") != (end is not None):
            raise ValueError("inconsistent outcome")
        fill = (abs(q), p, f, end) if end is not None else None
        counts["quotes"][reason] += 1
        counts["labels"][f"{kind}_{state}"] += 1
        if kind == "buy":
            if state == "incoming":
                buys[a].append(fill)
            continue
        position = "top20" if s in pool else "outside"
        for label in (kind, kind + "_" + state, kind + "_" + position):
            sales[a, label].append(fill)
    return sales, buys


def single(sales, a, label, incoming):
    types = ("winner", "nonwinner")
    return (
        label in (*types, "winner_outside", "winner_top20")
        and len(incoming) == 1
        and sum(len(sales.get((a, t), ())) for t in types) == 1
    )


def matched(sales, buys, extra, counts):
    dates = defaultdict(list)
    for (a, label), sold in sales.items():
        stats = counts[label]
        stats["sales"] += len(sold)
        if not buys.get(a):
            stats["without_incoming"] += len(sold)
        elif None in sold or None in buys[a]:
            stats["incomplete"] += len(sold)
        else:
            stats["matched"] += len(sold)
            comparison = compare(sold, buys[a], extra)
            dates[label].append(comparison)
            if single(sales, a, label, buys[a]):
                dates[label + "_single"].append(comparison)
    return {k: average(v) for k, v in dates.items()}


def analyze(account, panel, quotes):
    rows = account["rows"]
    extra = account["extra"]
    counts = defaultdict(Counter)
    groups = defaultdict(lambda: defaultdict(list))
    for i, (row, tags, prices, decision) in enumerate(
        zip(rows, history(rows), quotes, panel, strict=True)
    ):
        if row["date"] != decision["day"] or (i == 0 and row["orders"]):
            raise ValueError("wrong session")
        if not i:
            continue
        sale, buy = bucket(row, tags, prices, panel[i - 1]["pool"], counts)
        dated = matched(sale, buy, extra, counts)
        if i + 20 >= len(rows):
            if dated:
                raise ValueError("unfinished outcome")
            continue
        for key in peer.periods(panel[i - 1]["day"], rows[i + 20]["date"], i - 1):
            for group, result in dated.items():
                groups[group][key].append(result)
    return {
        "extra": extra,
        "balances_verified": verify_nav(rows),
        "counts": dict(counts),
        "groups": {group: summarize(values) for group, values in groups.items()},
    }


def eligible(windows):
    return all(
        windows.get("decade", {}).get(metric, 0) >= 1
        and all(
            windows.get(half, {}).get(metric, 0) > 0
            for half in ("2016-2020", "2021-2025")
        )
        for metric in ("net", "wins")
    )


def tail(values):
    n = ceil(len(values) / 20)
    return {
        k + "_tail": fmean(sorted(v[k] for v in values)[:n]) for k in ("keep", "switch")
    }


def summarize(values):
    windows = {
        k: {"dates": len(v), **average(v), **tail(v)}
        for k, v in values.items()
        if not k.startswith("offset_")
    }
    offsets = [average(v) for k, v in values.items() if k.startswith("offset_")]
    windows["offsets"] = {
        "count": len(offsets),
        "net_positive": sum(v["net"] > 0 for v in offsets),
        "wins_positive": sum(v["wins"] > 0 for v in offsets),
    }
    windows["eligible"] = eligible(windows)
    return windows


def main():
    path = paths.PRIVATE / "accounts.json"
    doc = json.loads(path.read_bytes())
    panel_path, panel = peer.load()
    if (
        doc["source"] != paths.SOURCE
        or doc["runner"] != checksum(Path(paths.__file__))
        or checksum(peer.OUTPUT) != SOURCE
        or checksum(panel_path) != json.loads(peer.OUTPUT.read_bytes())["private"]
    ):
        raise ValueError("source mismatch")
    results = [
        analyze(account, panel, doc["records"][str(account["extra"])])
        for account in paths.books()
    ]
    result = {
        "runner": checksum(Path(__file__)),
        "private": checksum(path),
        "books": paths.SOURCE,
        "panel": SOURCE,
        "results": results,
    }
    with OUTPUT.open("x") as fp:
        json.dump(result, fp, indent=2, allow_nan=False)
        fp.write("\n")


if __name__ == "__main__":
    main()
