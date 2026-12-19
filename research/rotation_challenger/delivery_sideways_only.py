"""Remove only the volatility condition after the original warm-up."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import delivery_sideways_exposure as study
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_sideways_only_v1.json")
REFERENCE = "0da42a00accb8c2525cabb30afd2c76ddef3c5c74b5284940fff626c62b4f377"


def sideways(account):
    daily = account["daily"]
    return {r[0]: i >= 251 and r[4] == "sideways" for i, r in enumerate(daily)}


def compare(before, after):
    if (
        before["extra"] != after["extra"]
        or before["baseline_use"] != after["baseline_use"]
        or before["counts"]["reviews"] != after["counts"]["reviews"]
    ):
        raise ValueError("mismatched control")
    a, b = before["trial"], after["trial"]
    if any(a[k] != b[k] for k in ("cap_fraction", "extra_round_trip_bps", "cohort")):
        raise ValueError("changed trial assumptions")
    return {
        k: b["metrics"][k] - a["metrics"][k]
        for k in ("cagr", "win_rate_pct", "dd", "mean_exposure_pct")
    }


def main(repo):
    if OUTPUT.exists() or checksum(study.OUTPUT) != REFERENCE:
        raise ValueError("changed reference or report exists")
    ref = json.loads(study.OUTPUT.read_bytes())
    if (
        checksum(Path(study.__file__)) != ref["sizing"]
        or checksum(Path(study.windows.__file__)) != ref["periods"]
    ):
        raise ValueError("changed comparison logic")
    prior = study.load_flags()
    with (
        TemporaryDirectory(
            dir=Path.home() / ".cache/swing-trading-ai-assistant/tmp"
        ) as folder,
        patch.object(study, "OUTPUT", Path(folder) / "trial.json"),
        patch.object(study, "eligibility", sideways),
    ):
        flags = study.load_flags()
        if flags[0] != flags[25] or any(
            any(v and not flags[k][day] for day, v in rows.items())
            for k, rows in prior.items()
        ):
            raise ValueError("non-nested decisions")
        study.main(repo)
        doc = json.loads(study.OUTPUT.read_bytes())
    for old, new in zip(ref["results"], doc["results"], strict=True):
        if sum(prior[old["extra"]].values()) != old["counts"]["eligible"]:
            raise ValueError("changed selective dates")
        new["versus_selective_pp"] = compare(old, new)
    doc.update(selective_source=REFERENCE, ablation=checksum(Path(__file__)))
    with OUTPUT.open("x") as fp:
        json.dump(doc, fp, indent=2, allow_nan=False)
        fp.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-repo", type=Path, required=True)
    main(parser.parse_args().original_repo)
