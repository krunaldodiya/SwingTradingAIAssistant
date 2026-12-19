"""Check the paper rolling calculation against the 2-notice Daily control."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

import delivery_selective_order_audit as audit
import delivery_selective_reference as reference
from delivery_reference_diagnostic import checksum

MANIFEST = "78de898ef8ca8c7fdde08589b8764001d9e651bf908c3eaa06f152324867e2d0"
OUTPUT = Path(__file__).with_name("delivery_selective_reference_check_v1.json")


def calculate():
    inventory = audit.capture.OUTPUT.read_bytes()
    if sha256(inventory).hexdigest() != MANIFEST:
        raise ValueError("changed capture")
    results = {}
    for info in json.loads(inventory)["results"]:
        extra = info["extra"]
        path = audit.capture.PRIVATE / str(extra) / "accounts.json"
        if path.is_symlink():
            raise ValueError("unsafe historical input")
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != info["private"]:
            raise ValueError("changed daily history")
        account = json.loads(raw)["records"]
        values = [float(account["capital"]), *[r[1] for r in account["daily"]]]
        batch = audit.preview.model.vol.classifications(account["daily"], values[0])
        counts = Counter()
        for i, original in enumerate(batch, 1):
            start = max(0, i - 252)
            rolling = reference.volatility(values[start], values[start + 1 : i + 1])
            if rolling != original:
                raise ValueError(f"different classification on session {i}")
            counts[rolling or "warmup"] += 1
        results[str(extra)] = dict(counts)
    return {
        "manifest": MANIFEST,
        "runner": checksum(Path(__file__)),
        "reference": checksum(Path(reference.__file__)),
        "batch": checksum(Path(audit.preview.model.vol.__file__)),
        "costs": results,
    }


if __name__ == "__main__":
    result = calculate()
    print(result["costs"])
    with OUTPUT.open("x") as fp:
        json.dump(result, fp, indent=2, allow_nan=False)
        fp.write("\n")
