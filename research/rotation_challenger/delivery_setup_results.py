"""Report matched shortlist outcomes using a pinned corrected replay."""

import json
from collections import Counter
from pathlib import Path

import delivery_amended_audit as amended
import delivery_setup_comparison as study
import delivery_setup_panel as panel
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_setup_results_v1.json")
PIN = "db325441613235f51e0e0f7bb98a15f0775e5667b981816e7a45d96e6507349f"


def verify_shortlists(data, records):
    if [d for d, _ in data] != [r[0] for r in records["daily"]]:
        raise ValueError("different review calendar")
    for (day, row), review in zip(data[:-1], records["cases"], strict=True):
        case = review["case"]
        if (
            day != case["session"]
            or len(row) != len(case["shortlist"])
            or set(row) != set(case["shortlist"])
        ):
            raise ValueError("different historical shortlist")


def load():
    doc = amended.audit.verified_json(panel.OUTPUT, PIN)
    if (
        doc["driver"] != checksum(Path(panel.__file__))
        or doc["setups"] != checksum(Path(panel.setups.__file__))
        or doc["amended"] != panel.source.SOURCE
    ):
        raise ValueError("changed setup source")
    (info,) = doc["results"]
    raw = amended.audit.verified_json(panel.PRIVATE / "accounts.json", info["private"])
    data = raw["records"]
    if (
        raw["runner"] != doc["driver"]
        or raw["source"] != doc["amended"]
        or len(data) != 2961
        or len(data) != info["sessions"]
        or sum(len(row) for _, row in data) != info["names"]
    ):
        raise ValueError("different panel")
    costs = []
    for records, item, _ in amended.load():
        verify_shortlists(data, records)
        costs.append(item["extra"])
    if costs != [0, 25]:
        raise ValueError("missing cost control")
    return data


def coverage(data):
    counts = Counter()
    for i, (day, row) in enumerate(data):
        if i + 21 >= len(data) or day < "2016-01-01" or data[i + 21][0] > "2025-12-31":
            continue
        counts["evenings"] += 1
        for rec in row.values():
            counts["appearances"] += 1
            signal = rec["break"]
            counts[signal[0] if signal is not None else "unclassified"] += 1
            if rec["retrospective_industry_proxy"] is None:
                counts["missing_proxy"] += 1
            for cost in ("0", "25"):
                if rec[cost][0] is None:
                    counts["unknown_ownership_" + cost] += 1
    return dict(counts)


def calculate():
    data = load()
    results = []
    for kind in ("compression", "turnover", "proxy"):
        for cost in (0, 25):
            for label, held in (("all", None), ("new", False), ("held", True)):
                result = study.compare(data, kind, cost, held)
                results.append(dict(kind=kind, extra=cost, ownership=label, **result))
    return {
        "coverage_2016_2025": coverage(data),
        "panel": PIN,
        "plans": amended.PIN,
        "runner": checksum(Path(__file__)),
        "comparison": checksum(Path(study.__file__)),
        "results": results,
    }


if __name__ == "__main__":
    report = calculate()
    with OUTPUT.open("x") as fp:
        json.dump(report, fp, allow_nan=False, indent=2)
        fp.write("\n")
