"""Check per-close window parity with the frozen Daily research shadow."""

import json
from collections import Counter
from pathlib import Path

import delivery_selective_preview as preview
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_selective_signal_audit_v1.json")


def window(account, end):
    rows = account["daily"]
    if not 0 < end <= len(rows):
        raise ValueError("unknown session")
    start = max(0, end - 252)
    return {
        "capital": account["capital"] if not start else rows[start - 1][1],
        "extra": account["extra"],
        "daily": rows[start:end],
        "profile": preview.daily.RETENTION,
    }


def verify(account, flags):
    days = list(flags)
    if [r[0] for r in account["daily"]] != days:
        raise ValueError("different reference calendar")
    counts = Counter()
    for i, day in enumerate(days, 1):
        ref = window(account, i)
        state = preview.signal(ref, days[:i], day, account["extra"])
        eligible = state == "elevated" and ref["daily"][-1][4] == "sideways"
        if eligible != flags[day] or (state is None) != (i < 252):
            raise ValueError("different decision")
        counts[state or "warmup"] += 1
        counts["eligible"] += eligible
        counts["sessions"] += 1
    return dict(counts)


def calculate():
    model = preview.model
    path = model.vol.runs.source.PRIVATE / "accounts.json"
    flags = model.load_flags()
    private = json.loads(path.read_bytes())
    if (
        checksum(path)
        != json.loads(model.vol.runs.OUTPUT.read_bytes())["private_sha256"]
    ):
        raise ValueError("changed reference")
    accounts = [r for r in private["records"] if r["label"] == "daily"]
    if sorted(r["extra"] for r in accounts) != [0, 25]:
        raise ValueError("incomplete accounts")
    return {
        "runner": checksum(Path(__file__)),
        "adapter": checksum(Path(preview.__file__)),
        "source": model.INVENTORY,
        "costs": {str(a["extra"]): verify(a, flags[a["extra"]]) for a in accounts},
    }


if __name__ == "__main__":
    result = calculate()
    print(result["costs"])
    with OUTPUT.open("x") as fp:
        json.dump(result, fp, allow_nan=False, indent=2)
        fp.write("\n")
