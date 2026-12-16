"""Inventory downloaded legacy ZIPs without admitting symbol identities."""

import csv
import hashlib
import json
import zipfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "backfill-data"


def main():
    years = defaultdict(
        lambda: {
            "files": 0,
            "with_isin": 0,
            "without_isin": 0,
            "invalid": 0,
            "header_examples": [],
        }
    )
    manifests = {}
    for path in sorted(ROOT.glob("raw-*/*.zip")):
        year = path.stem[:4]
        item = years[year]
        item["files"] += 1
        try:
            raw = path.read_bytes()
            with zipfile.ZipFile(path) as archive:
                names = [n for n in archive.namelist() if n.lower().endswith(".csv")]
                if len(names) != 1 or archive.testzip() is not None:
                    raise ValueError("bad zip")
                with archive.open(names[0]) as source:
                    header = next(csv.reader([source.readline().decode("utf-8-sig")]))
            if "ISIN" in header:
                item["with_isin"] += 1
            else:
                item["without_isin"] += 1
            header_text = ",".join(header)
            if header_text not in item["header_examples"]:
                item["header_examples"].append(header_text)
            manifests[str(path.relative_to(ROOT))] = hashlib.sha256(raw).hexdigest()
        except (OSError, ValueError, zipfile.BadZipFile, StopIteration, UnicodeError):
            item["invalid"] += 1
    (ROOT / "inventory.json").write_text(
        json.dumps(
            {
                "status": "raw_only_not_identity_admitted",
                "years": dict(years),
                "sha256": manifests,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
