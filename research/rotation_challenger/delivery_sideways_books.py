"""Keep verified daily lot inputs private for matched exposure diagnostics."""

import argparse
import json
from collections import Counter, defaultdict
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_sideways_only as trial
import delivery_streak_replay as storage
from delivery_accounting import price_book
from delivery_reference_diagnostic import checksum

SOURCE = "975bbebf1083c66e2772e747aed9dffe068d9ac464a81904b22e25ba4571db48"
PRIVATE = storage.PRIVATE.parent / "sideways-books-v1"
base = trial.study.base


def history(panel, curve, fills, inputs, issuer):  # noqa: C901 - ordered daily ledger
    actions, _, moves, _, verified, gaps = inputs
    byday = defaultdict(list)
    for d, phase, symbol, side, q, p, fee, sleeve in fills:
        if phase != "OPEN" or side not in {"BUY", "SELL"} or not q > 0 or not p > 0:
            raise ValueError("invalid fill")
        byday[d].append(
            [sleeve, symbol, issuer(d, symbol), q if side == "BUY" else -q, p, fee]
        )
    cash = curve[0]
    book = Counter()
    rows = []
    for d, nav in zip(panel[-1], curve[1:], strict=True):
        changes = actions.get(d, {})
        transfers = moves.get(d, {})
        for k in book:
            book[k] *= changes.get(k[1], 1)
        orders = byday.pop(d, [])
        for sleeve, s, _, qty, price, fee in orders:
            key = sleeve, s
            book[key] += qty
            cash -= qty * price + fee
            if book[key] < -1e-7:
                raise ValueError("oversell")
            if abs(book[key]) < 1e-7:
                del book[key]
        for old, new in transfers.items():
            for key in list(book):
                if key[1] == old:
                    book[key[0], new] += book.pop(key)
        prices = price_book({s: 1 for _, s in book}, panel[0], d, gaps, verified)
        if not isclose(
            nav,
            cash + sum(v * prices[s] for (_, s), v in book.items()),
            abs_tol=0.01,
            rel_tol=0,
        ):
            raise ValueError(f"unbalanced at {d}")
        rows.append(
            {
                "date": str(d),
                "nav": nav,
                "orders": orders,
                "book": [
                    [a, s, issuer(d, s), v, prices[s]]
                    for (a, s), v in sorted(book.items())
                ],
                "actions": changes,
                "transfers": transfers,
            }
        )
    if byday:
        raise ValueError("outside calendar")
    return rows


def main(repo):
    if checksum(trial.OUTPUT) != SOURCE:
        raise ValueError("trial changed")
    ref = json.loads(trial.OUTPUT.read_bytes())
    if ref["ablation"] != checksum(Path(trial.__file__)):
        raise ValueError("changed ablation")
    targets = {
        r["trial"]["nav_sha256"]: ("broad", r["extra"], r["trial"]["fills_sha256"])
        for r in ref["results"]
    }
    targets.update(
        {
            r["nav_sha256"]: ("daily", r["extra_round_trip_bps"], r["fills_sha256"])
            for r in json.loads(trial.study.windows.CONTROL.read_bytes())["results"]
            if r["cohort"] == "bear_hold" and r["cap_fraction"]
        }
    )
    original = base.study.replay
    audit = base.study.capacity.audit_run
    records = []

    def replay(*args):
        if args[6] != "bear_hold" or not args[8]:
            return original(*args)
        issuer = args[0].dated_retry_issuer_lookup(
            args[1][0], {isin: name for name, isin in args[10].items()}
        )

        def capture(engine, panel, curve, fills, account, terminal, budget, inputs):
            row = audit(engine, panel, curve, fills, account, terminal, budget, inputs)
            label, extra, expected = targets.pop(row["nav_sha256"])
            if row["fills_sha256"] != expected or extra != args[7]:
                raise ValueError("different fills")
            records.append(
                {
                    "label": label,
                    "extra": extra,
                    "rows": history(panel, curve, fills, inputs, issuer),
                }
            )
            return row

        with patch.object(base.study.capacity, "audit_run", capture):
            return original(*args)

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as folder,
        patch.object(trial, "OUTPUT", Path(folder) / "trial.json"),
        patch.object(base.study, "replay", replay),
    ):
        trial.main(repo)
        if targets or len(records) != 4 or json.loads(trial.OUTPUT.read_bytes()) != ref:
            raise ValueError("trial mismatch")
    with (
        patch.object(storage, "SOURCE", SOURCE),
        patch.object(storage, "PRIVATE", PRIVATE),
        patch.object(storage, "__file__", __file__),
    ):
        storage.save(records)
    print("Verified 4 private books", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
