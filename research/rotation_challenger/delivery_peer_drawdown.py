"""Replace only contested industry slots by trailing peak-to-trough resilience."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_steady as framework
import rotation
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_peer_drawdown_v1.json")


def loss(series, window):
    _, returns = framework.signal_funnel.aligned_eq_returns(series, window)
    if not returns:
        return None
    end = series.date_to_idx[window[-1]]
    peak = 0
    worst = 0
    for bar in series.bars[end - 60 : end + 1]:
        peak = max(peak, bar.close)
        worst = max(worst, 1 - bar.close / peak)
    return worst


def select(ranks, native, industries, scores):
    groups = defaultdict(list)
    for name in ranks[:20]:
        label = industries.get(name)
        if rotation.has_industry_label(label):
            groups[label].append(name)
    replace = {}
    for peers in groups.values():
        chosen = [s for s in peers if s in native]
        if (
            not chosen
            or len(chosen) == len(peers)
            or any(scores.get(s) is None for s in peers)
        ):
            continue
        winners = set(sorted(peers, key=scores.get)[: len(chosen)])
        removed = [s for s in chosen if s not in winners]
        added = [s for s in peers if s in winners and s not in native]
        replace.update(zip(removed, added, strict=True))
    result = {replace.get(s, s): weight for s, weight in native.items()}
    if list(result.values()) != list(native.values()) or [
        industries.get(s) for s in result
    ] != [industries.get(s) for s in native]:
        raise ValueError("industry allocation changed")
    return result


def trial(args, prepared, ranks):
    features, orders, _, regimes, indices, inputs, _ = prepared
    data, cross, labels = features[:3]
    calendar = cross[0]
    pos = {d: j for j, d in enumerate(calendar)}
    targets = {}
    counts = Counter()
    for day, i in indices.items():
        end = pos[day]
        window = calendar[max(0, end - 60) : end + 1]
        unknown = set().union(*(inputs[8].get(d, ()) for d in window))
        scores = {
            s: loss(data.get(s), window) for s in ranks[i][:20] if s not in unknown
        }
        native = orders[i]["breadth"]
        selected = select(ranks[i], native, labels, scores)
        counts.update(
            reviews=1,
            changed=native != selected,
            promoted=len(selected.keys() - native.keys()),
            unscored=sum(scores.get(s) is None for s in ranks[i][:20]),
        )
        targets[i] = {**orders[i], "breadth": selected}
    result = []
    for cost in (0, 25):
        review = framework.NATIVE_REVIEW(
            True, [], args[0], ranks, indices, regimes, labels, inputs[4]
        )
        account = framework.NATIVE_REPLAY(
            args[0],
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
        if account["status"] != "VERIFIED" or not counts["changed"]:
            raise ValueError("unverified experiment")
        result.append({"account": account, "counts": counts})
    return result


def main(repo):
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT.name)
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(framework, "OUTPUT", Path(tmp) / "accounts.json"),
        patch.object(framework, "experiment", trial),
    ):
        framework.main(repo)
        doc = json.loads(framework.OUTPUT.read_bytes())
    doc["framework"] = doc.pop("runner")
    doc["runner"] = checksum(Path(__file__))
    doc["rotation"] = checksum(Path(rotation.__file__))
    with OUTPUT.open("x") as fp:
        json.dump(doc, fp, allow_nan=False, indent=2)
        fp.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
