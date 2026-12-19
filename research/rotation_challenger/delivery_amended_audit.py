"""Independent 3-notice preview audit, reusing the frozen order comparison."""

import json
from datetime import date
from pathlib import Path

import delivery_amended_cases as source
import delivery_selective_order_audit as audit
import delivery_selective_reference as paper
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_amended_audit_v1.json")
PIN = "078f0aef8bbf40e68a101893635a29637be17376a21772c20ced10119342e7af"


def load():
    manifest = audit.verified_json(source.OUTPUT, PIN)
    if (
        manifest["source"] != source.SOURCE
        or manifest["driver"] != checksum(Path(source.__file__))
        or manifest["runner"] != checksum(Path(source.capture.__file__))
        or manifest["handoff"] != checksum(source.capture.HANDOFF)
    ):
        raise ValueError("changed handoff")
    for info, ref in zip(manifest["results"], source.references(), strict=True):
        if info["extra"] != ref["extra"]:
            raise ValueError("changed costs")
        doc = audit.verified_json(
            source.PRIVATE / str(info["extra"]) / "accounts.json", info["private"]
        )
        if doc["source"] != source.SOURCE or doc["runner"] != manifest["runner"]:
            raise ValueError("wrong capture")
        yield doc["records"], info, ref


def verify_history(account):
    days = [date.fromisoformat(r[0]) for r in account["daily"]]
    schedule = paper.engine.daily_rank_first_schedule(days)
    values = [float(account["capital"]), *[r[1] for r in account["daily"]]]
    for i, day in enumerate(days, 1):
        start = max(0, i - 252)
        state = paper.volatility(values[start], values[start + 1 : i + 1])
        expected = state == "elevated" and account["daily"][i - 1][4] == "sideways"
        if expected != account["flags"][str(day)]:
            raise ValueError("reference signal drift")
        if i < len(days) and account["cases"][i - 1]["case"]["phase"] != schedule[day]:
            raise ValueError("changed allocation")


def calculate():
    rows = []
    for records, info, ref in load():
        verify_history(records)
        row = audit.evaluate(records, ref)
        orders = row["orders"]
        if (
            orders["marked"] != info["marked"]
            or orders["reviews"] != info["cases"]
            or orders["resized"] != ref["selective_counts"]["changed"]
            or orders["eligible"] + list(records["flags"].values())[-1]
            != row["signals"]["eligible"]
        ):
            raise ValueError("history totals differ")
        rows.append(row)
        print(row, flush=True)
    return {
        "accounts": rows,
        "hypothetical_clearance": True,
        "manifest": PIN,
        "runner": checksum(Path(__file__)),
        "audit": checksum(Path(audit.__file__)),
        "adapter": checksum(Path(audit.preview.__file__)),
        "reference": checksum(Path(paper.__file__)),
    }


if __name__ == "__main__":
    result = calculate()
    with OUTPUT.open("x") as fp:
        json.dump(result, fp, indent=2, allow_nan=False)
        fp.write("\n")
