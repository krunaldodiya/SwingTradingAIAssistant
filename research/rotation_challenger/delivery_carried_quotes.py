"""Private month-end opening-lot history. Reuse the verified capacity replay."""

import argparse
import json
from collections import Counter
from math import isfinite
from pathlib import Path
from unittest.mock import patch

import delivery_loss_patterns as patterns
import delivery_sale_paths as paths
from delivery_reference_diagnostic import checksum

SOURCE = "beab14188f7a7a2119f20bdf5925e4bb9423d010651d05cf941e0565445aeaec"
PRIVATE = paths.storage.PRIVATE.parent / "carried-month-quotes-v1"


def quantities(book):
    seen = set()
    result = Counter()
    for phase, s, _, q, _ in book:
        if (phase, s) in seen or not isfinite(q) or q <= 0:
            raise ValueError("invalid inventory")
        seen.add((phase, s))
        result[s] += q
    return dict(result)


def history(s, series, span, inputs):
    if len(span) != 21 or paths.excluded(s, span, inputs):
        return None
    prices = [paths.quote(series, d, "close") for d in span]
    if None in prices:
        return None
    return prices[-1] / prices[0] - 1


def future(s, series, q, span, inputs, volume):
    if len(span) != 21:
        return "short", None, None
    if paths.excluded(s, span, inputs):
        return "event", None, None
    prices = []
    for d in (span[0], span[-1]):
        p = paths.quote(series, d, "open")
        if p is None:
            return "missing", None, None
        cap = volume(s, d)
        if not cap or not isfinite(cap) or q * p > paths.PARTICIPATION * cap:
            return "capacity", None, None
        prices.append(p)
    return "ok", *prices


def accounts():
    gap = patterns.gap
    private = gap.recovery.history.PRIVATE / "accounts.json"
    if (
        checksum(patterns.OUTPUT) != SOURCE
        or checksum(private) != json.loads(gap.recovery.OUTPUT.read_bytes())["private"]
    ):
        raise ValueError("changed reference")
    return {
        f"{label}_{r['extra']}": r["rows"]
        for label, records in (
            ("daily", paths.books()),
            ("selective", json.loads(private.read_bytes())["records"]),
        )
        for r in records
    }


def capture(engine, panel, features, *inputs, fee_context, **options):
    split = paths.split
    cases = json.loads(split.AUDIT.read_bytes())["cases"]
    adjusted, _, _ = split.adjust(panel, inputs, fee_context["security_ids"], cases)
    volume = split.study.precommitted.prior_traded_value(panel[0], features[1][0])
    days = panel[-1]
    records = {}
    for label, rows in accounts().items():
        dates = {}
        for i, (d, r) in enumerate(zip(days, rows, strict=True)):
            if r["date"] != str(d):
                raise ValueError("misaligned dates")
            if i + 1 == len(days) or days[i + 1].month == d.month:
                continue
            group = {}
            for s, q in quantities(r["book"]).items():
                series = panel[0][s]
                past = history(s, series, days[max(i - 20, 0) : i + 1], adjusted)
                result = future(s, series, q, days[i + 1 : i + 22], adjusted, volume)
                group[s] = [q, past, *result]
            dates[str(d)] = {
                "end": str(days[i + 21]) if i + 21 < len(days) else None,
                "positions": group,
            }
        records[label] = dates
    with (
        patch.object(paths.storage, "PRIVATE", PRIVATE),
        patch.object(paths.storage, "SOURCE", SOURCE),
        patch.object(paths.storage, "__file__", __file__),
    ):
        paths.storage.save(records)
    print("Verified monthly holdings and opening prices", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    with patch.object(paths, "capture", capture):
        paths.main(parser.parse_args().original_repo)
