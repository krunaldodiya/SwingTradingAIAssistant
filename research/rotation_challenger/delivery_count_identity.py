"""Reconcile issuer additions rejected by industry count against exact securities."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_count_only as study
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_count_identity_v1.json")


def classify(states, identity, industries, orders, approved, counts):
    held = {s for state in states for s, q in state["book"].items() if q > 0}
    for name in orders.keys() - approved.keys():
        related = {s for s in held if identity(s) == identity(name)}
        if not related:
            counts["new"] += 1
            continue
        if name in held or any(industries[s] == industries[name] for s in related):
            raise ValueError("same industry issuer veto")
        counts["other_security_industry_differs"] += 1
        yield name, sorted(related)


def main(original, sync):
    ref = json.loads(study.OUTPUT.read_bytes())
    if OUTPUT.exists() or checksum(Path(study.__file__)) != ref["runner"]:
        raise ValueError("changed source or output exists")
    prior = study.screen
    evaluate = study.group.base.evaluate
    reports = []

    def tracked(context, extra, identity, expected):
        ids = context[8]
        counts = Counter()
        unique = set()

        def screen(states, sleeve, lookup, industries, orders, stats):
            approved = prior(states, sleeve, lookup, industries, orders, stats)
            for name, others in classify(
                states, lookup, industries, orders, approved, counts
            ):
                for old in others:
                    if (name, old) not in unique:
                        print(
                            name,
                            ids[name],
                            industries[name],
                            old,
                            ids[old],
                            industries[old],
                            flush=True,
                        )
                        unique.add((name, old))
            return approved

        with patch.object(study, "screen", screen):
            result = evaluate(context, extra, identity, expected)
        reports.append({"extra": extra, "unique_pairs": len(unique), "counts": counts})
        return result

    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(study, "OUTPUT", Path(tmp) / "control.json"),
        patch.object(study.group.base, "evaluate", tracked),
    ):
        study.main(original, sync)
        if json.loads(study.OUTPUT.read_bytes()) != ref:
            raise ValueError("changed accounts")
    for r, c in zip(reports, ref["rows"], strict=True):
        if (
            r["extra"] != c["extra"]
            or r["counts"]["new"] != c["flow"]["new_blocked"]
            or r["counts"]["other_security_industry_differs"]
            != c["flow"]["addition_blocked"]
        ):
            raise ValueError("identity coverage mismatch")
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "source": checksum(study.OUTPUT),
                "runner": checksum(Path(__file__)),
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
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo, sync)
