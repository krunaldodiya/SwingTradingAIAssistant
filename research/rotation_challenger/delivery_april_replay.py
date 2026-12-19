"""Isolated April amendment with matched 2-notice control accounts."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_april_notice as april
import delivery_notice_scorecard as scorecard
import delivery_selective_cases as controls
from delivery_reference_diagnostic import checksum

trial = controls.trial
framework = trial.framework
OUTPUT = Path(__file__).with_name("delivery_april_replay_v1.json")
EVIDENCE = "7c209664ed9d5f3b9dac98f07f8198d7eede7e7c539d1e5d644c943c8d287395"
REMOVED = {r[3]: r[2] for r in april.ADDITIONAL}


def purchases(calendar, fills, ids, first, last):
    """Attribute next-open purchases to their decision dates, including the last date."""
    prior = {d: str(p) for p, d in zip(calendar[:-1], calendar[1:], strict=True)}
    counts = Counter()
    for day, _, symbol, side, *_ in fills:
        if side == "BUY" and ids[symbol] in REMOVED and first <= prior[day] <= last:
            counts[REMOVED[ids[symbol]]] += 1
    return dict(counts)


def run(args, prepared, features, ref, evidence, revised):
    original = trial.study.annual_balances
    observed = []

    def record(calendar, curve, fills, terminal):
        observed.append(
            purchases(calendar, fills, args[10], evidence["first"], evidence["last"])
        )
        return original(calendar, curve, fills, terminal)

    flags = None
    rows = {}
    for name in ("daily", "selective"):
        with patch.object(trial.study, "annual_balances", record):
            result, counts, shadow = trial.simulate(
                args, prepared, features, ref["extra"], flags
            )
        if flags is None:
            flags = shadow
        if len(observed) != 1:
            raise ValueError("missing purchase trace")
        buys = observed.pop()
        if not revised:
            controls.matched(result, ref[name])
        elif buys or counts["cairn_buys_after_removal"]:
            raise ValueError("stale buy after removal")
        scorecard.score(result)
        rows[name] = {"account": result, "counts": counts, "removed_buys": buys}
    return rows


def differences(days, prior, lists, evidence):
    if prior is None:
        return []
    changed = [
        str(day) for day, old, new in zip(days, prior, lists, strict=True) if old != new
    ]
    if any(not evidence["first"] <= d <= evidence["last"] for d in changed):
        raise ValueError("changed shortlist outside amendment")
    return changed


def verified_json(path, expected):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("changed replay evidence")
    return json.loads(raw)


def experiment(args, prepared, _ranks):
    engine, panel = args[:2]
    refs = verified_json(trial.OUTPUT, controls.SOURCE)["results"]
    evidence = verified_json(april.OUTPUT, EVIDENCE)
    if (
        evidence["runner"] != checksum(Path(april.__file__))
        or evidence["announcement"] != april.PIN
        or [r["extra"] for r in refs] != [0, 25]
    ):
        raise ValueError("unsupported controls")
    results = []
    prior = None
    for revised in (False, True):
        inputs = (engine, prepared[0], args[10], panel[0])
        if revised:
            with april.supplement():
                features, stats = trial.notices.rebuild(*inputs)
            if any(
                stats[s + "_removed"] != evidence["affected_sessions"]
                for s in REMOVED.values()
            ):
                raise ValueError(f"incomplete removal {stats}")
        else:
            features, stats = trial.notices.rebuild(*inputs)
            if any(dict(stats) != r["overlay"] for r in refs):
                raise ValueError("changed control overlay")
        ranks = engine.rank_first_order_provenance(
            features, panel[0], review_indices=range(len(panel[-1]))
        )
        lists = [list(ranks[0][i]["breadth"]) for i in range(len(panel[-1]))]
        changed = differences(panel[-1], prior, lists, evidence)
        prior = lists
        print(revised, stats, len(changed), flush=True)
        with patch.object(engine, "rank_first_order_provenance", return_value=ranks):
            for ref in refs:
                rows = run(args, prepared, features, ref, evidence, revised)
                results.append(
                    dict(
                        extra=ref["extra"],
                        revised=revised,
                        overlay=stats,
                        changed_shortlists=changed,
                        **rows,
                    )
                )
    return results


def main(repo):
    if OUTPUT.exists() or checksum(trial.OUTPUT) != controls.SOURCE:
        raise ValueError("changed source or existing output")
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as tmp,
        patch.object(framework, "OUTPUT", Path(tmp) / "amendment.json"),
        patch.object(framework, "experiment", experiment),
    ):
        framework.main(repo)
        doc = json.loads(framework.OUTPUT.read_bytes())
    doc.update(
        amendment=checksum(Path(__file__)),
        controls=controls.SOURCE,
        evidence=EVIDENCE,
    )
    with OUTPUT.open("x") as fp:
        json.dump(doc, fp, indent=2, allow_nan=False)
        fp.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
