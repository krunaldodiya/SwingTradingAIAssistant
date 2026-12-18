"""Missing labels are not an industry. Isolate admission from the count limit."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_count_only as study
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_known_industry_v1.json")


def known(label):
    return bool(
        label and label.strip().casefold() not in {"", "unknown", "unclassified"}
    )


def admit(orders, industry, stats):
    result = {s: v for s, v in orders.items() if known(industry.get(s))}
    stats["unknown_removed"] += len(orders) - len(result)
    stats["unknown_dates"] += len(orders) != len(result)
    return result


def has_unknown(states, industries):
    return any(not known(industries.get(s)) for state in states for s in state["book"])


def arm(mode, context, extra, identity, expected, rows, size, evaluate):
    industries = context[2][2]
    stats = Counter()
    closing = Counter()

    def resize(states, sleeve, lookup, prices, nav, counts):
        orders = next(s["pending"][1] for s in states if s["sleeve"] == sleeve)
        if mode == "combined":
            orders = size(states, sleeve, lookup, prices, nav, counts)
        clean = admit(orders, industries, stats)
        if has_unknown(states, industries):
            stats["unclassified_custody"] += 1
            return {}
        limited = study.group.grouped(
            states,
            sleeve,
            lookup,
            prices,
            nav,
            industries,
            clean,
            "weight" if mode == "combined" else "issuer",
            closing,
        )
        if mode == "known":
            return limited
        return study.screen(states, sleeve, lookup, industries, limited, stats)

    with patch.object(study.group.base, "size", resize):
        row = evaluate(context, extra, identity, expected)
    if closing["sessions"] + stats["unclassified_custody"] != len(context[1][-1]):
        raise ValueError("incomplete coverage")
    rows.append({"mode": mode, "flow": stats, "closing": closing, **row})


def main(original, sync):
    ref = json.loads(study.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(study.__file__)) != ref["runner"]:
        raise ValueError("changed source or output exists")
    evaluate = study.group.base.evaluate
    size = study.group.base.size
    rows = []
    seen = set()

    def tracked(context, extra, identity, expected):

        check = evaluate(context, extra, identity, expected)
        if extra in seen:
            return check
        seen.add(extra)
        for mode in ("known", "count", "combined"):
            arm(mode, context, extra, identity, expected, rows, size, evaluate)
        return check

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(study, "OUTPUT", Path(tmp) / "prior.json"),
        patch.object(study.group.base, "evaluate", tracked),
    ):
        study.main(original, sync)
        if json.loads(study.OUTPUT.read_bytes()) != ref or len(rows) != 6:
            raise ValueError("reproduction failed")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(study.OUTPUT),
                "runner": checksum(Path(__file__)),
                "rows": rows,
            },
            f,
            indent=2,
            allow_nan=False,
        )
        f.write("\n")


if __name__ == "__main__":
    import delivery_weak_new_issuer_v3 as sync

    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo, sync)
