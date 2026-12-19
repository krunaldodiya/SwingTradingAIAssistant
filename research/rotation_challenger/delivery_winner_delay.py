"""One-review hold of profitable near-cutoff names. Offline only."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_exposure_windows as windows
import delivery_steady as framework
import rotation
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_winner_delay_v1.json")


class Book:
    def __init__(self):
        self.qty = Counter()
        self.cost = Counter()
        self.last = -1
        self.previous = set()
        self.delayed = set()

    def advance(self, actions, fills, transfers):
        for s in self.qty:
            self.qty[s] *= actions.get(s, 1)
        for s, side, q, p, f in fills:
            if side == "BUY":
                self.qty[s] += q
                self.cost[s] += q * p + f
            elif side == "SELL" and 0 < q <= self.qty[s]:
                self.cost[s] *= 1 - q / self.qty[s]
                self.qty[s] -= q
                if not self.qty[s]:
                    del self.cost[s], self.qty[s]
            else:
                raise ValueError("invalid order")
        for old, new in transfers.items():
            if old in self.qty:
                self.qty[new] += self.qty.pop(old)
                self.cost[new] += self.cost.pop(old)


def revise(*, rank, labels, book, cost, prices, blocked, sales, buys, stats):
    sell, buy, kept = dict(sales), dict(buys), set()
    for s in rank[20:30]:
        if s not in sell or sell[s] != book[s] or s in blocked or not prices.get(s):
            continue
        stats["full_ranked_sales"] += 1
        if book[s] * prices[s] <= cost[s]:
            continue
        stats["profitable"] += 1
        if not rotation.has_industry_label(labels.get(s)):
            continue
        for new in reversed(buy):
            if new in book or new in blocked or labels.get(new) != labels[s]:
                continue
            q = min(sell[s], int(buy[new][0] * prices[new] / prices[s]))
            if not q:
                continue
            sell[s] -= q
            if not sell[s]:
                del sell[s]
            del buy[new]
            kept.add(s)
            stats["retentions"] += 1
            break
    return sell, buy, kept


class Review:
    def __init__(self, args, prepared, ranks, stats):
        self.features, _, _, regimes, self.indices, self.inputs, _ = prepared
        self.days = args[1][-1]
        self.schedule = args[4]
        self.ranks = ranks
        self.baseline = framework.NATIVE_REVIEW(
            True,
            [],
            args[0],
            ranks,
            self.indices,
            regimes,
            self.features[2],
            self.inputs[4],
        )
        self.stats = stats
        self.pending = None
        self.cursor = 0
        self.queue = defaultdict(list)
        self.books = defaultdict(Book)
        self.issuer = args[0].dated_retry_issuer_lookup(
            args[1][0], {isin: name for name, isin in args[10].items()}
        )

    def review(self, day, book, weights):
        if self.pending is not None:
            raise ValueError("unconsumed review")
        self.pending = day, dict(book)
        return self.baseline(day, book, weights)

    def reconcile(self, day, book, fills):
        for d, phase, s, side, q, p, f, a in fills[self.cursor :]:
            if phase != "OPEN" or self.indices[d] <= self.books[a].last:
                raise ValueError("late fill")
            self.queue[a, d].append((s, side, q, p, f))
        self.cursor = len(fills)
        a = str(self.schedule[day])
        state = self.books[a]
        i = self.indices[day]
        if state.last >= i:
            raise ValueError("repeated review")
        for d in self.days[state.last + 1 : i + 1]:
            state.advance(
                self.inputs[0].get(d, {}),
                self.queue.pop((a, d), []),
                (self.inputs[6] or {}).get(d, {}),
            )
        if dict(state.qty) != book:
            raise ValueError("different shares at review")
        state.last = i
        return state

    def adjust(self, fills, prices, sales, buys):
        day, book = self.pending
        self.pending = None
        state = self.reconcile(day, book, fills)
        blocked = state.previous | state.delayed
        for k in (0, 1, 2, 4, 6, 7, 8):
            blocked.update((self.inputs[k] or {}).get(day, ()))
        blocked.update((self.inputs[6] or {}).get(day, {}).values())
        ids = {s: self.issuer(day, s) for s in book.keys() | buys.keys()}
        counts = Counter(ids.values())
        blocked.update(s for s, k in ids.items() if not k or counts[k] > 1)
        sell, buy, state.delayed = revise(
            rank=self.ranks[self.indices[day]],
            labels=self.features[2],
            book=book,
            cost=state.cost,
            prices=prices,
            blocked=blocked,
            sales=sales,
            buys=buys,
            stats=self.stats,
        )
        state.previous = set(sell)
        self.stats.update(reviews=1, changed=bool(state.delayed))
        return sell, buy


def trial(args, prepared, ranks):
    features, orders, _, _, _, inputs, _ = prepared
    model = framework.split.study
    cls = model.delivery_costs.DeliveryExecution
    native = cls.planner
    results = []
    for cost in (0, 25):
        stats = Counter()
        policy = Review(args, prepared, ranks, stats)

        def planner(self, base, policy=policy):
            plan = native(self, base)

            def run(*params, **kwargs):
                sales, buys = plan(*params, **kwargs)
                return policy.adjust(self.fills, params[3], sales, buys)

            return run

        with patch.object(cls, "planner", planner):
            row = framework.NATIVE_REPLAY(
                args[0],
                args[1],
                features,
                orders,
                args[4],
                args[5],
                "bear_hold",
                cost,
                True,
                inputs,
                args[10],
                policy.review,
                args[-1],
            )
        if (
            row["status"] != "VERIFIED"
            or policy.pending
            or stats["reviews"] != len(policy.days)
        ):
            raise ValueError("incomplete trial")
        results.append(
            {"counts": stats, "account": row, "windows": windows.windows(row)}
        )
    return results


def main(repo):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(framework, "OUTPUT", Path(tmp) / "account.json"),
        patch.object(framework, "experiment", trial),
    ):
        framework.main(repo)
        doc = json.loads(framework.OUTPUT.read_bytes())
    doc["framework"] = doc.pop("runner")
    doc["runner"] = checksum(Path(__file__))
    with OUTPUT.open("x") as fp:
        json.dump(doc, fp, indent=2, allow_nan=False)
        fp.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
