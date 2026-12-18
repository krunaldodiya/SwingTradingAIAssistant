"""Prefer distinct industry leaders inside the top twenty before second names."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_steady as framework
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_industry_diversity_v1.json")


def select(rank, native, sectors, choose):
    if list(native) != choose(rank, sectors):
        raise ValueError("selection drift")
    first = choose(rank[:20], sectors, sector_cap=1)
    proposed = choose(first + [s for s in rank if s not in first], sectors)
    if len(proposed) != len(native):
        raise ValueError("shortlist size changed")
    keep = set(proposed)
    return dict(zip([s for s in rank if s in keep], native.values(), strict=True))


def trial(args, prepared, ranks):
    features, orders, _, regimes, indices, inputs, _ = prepared
    engine = args[0]
    sectors = features[2]
    targets = {}
    counts = Counter()
    for i, rank in ranks.items():
        native = orders[i]["breadth"]
        selected = select(rank, native, sectors, engine.rotation.choose)
        counts.update(
            reviews=1,
            changed=selected != native,
            added=len(selected.keys() - native.keys()),
            native_industries=len({sectors[s] for s in native}),
            selected_industries=len({sectors[s] for s in selected}),
        )
        targets[i] = {**orders[i], "breadth": selected}
    result = []
    for cost in (0, 25):
        review = framework.NATIVE_REVIEW(
            True, [], engine, ranks, indices, regimes, sectors, inputs[4]
        )
        account = framework.NATIVE_REPLAY(
            engine,
            args[1],
            features,
            targets,
            args[4],
            args[5],
            "bear_hold",
            cost,
            True,
            inputs,
            args[10],
            review,
            args[-1],
        )
        if account["status"] != "VERIFIED":
            raise ValueError("invalid portfolio")
        result.append({"account": account, "counts": counts})
    return result


def main(original):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(framework, "OUTPUT", Path(tmp) / "study.json"),
        patch.object(framework, "experiment", trial),
    ):
        framework.main(original)
        data = json.loads(framework.OUTPUT.read_bytes())
    data["framework"] = data.pop("runner")
    data["runner"] = checksum(Path(__file__))
    with OUTPUT.open("x") as out:
        json.dump(data, out, allow_nan=False, indent=2)
        out.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
