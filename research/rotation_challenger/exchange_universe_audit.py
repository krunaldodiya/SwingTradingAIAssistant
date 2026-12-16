"""Audit an exchange-wide raw-price liquidity universe; not Nifty membership."""

import csv
import hashlib
import io
import json
import math
import re
import statistics
import sys
import zipfile
from collections import Counter, defaultdict, deque
from datetime import date, datetime
from pathlib import Path


def main():  # noqa: C901 - raw archive validation and coverage accounting
    root = Path(sys.argv[1]) / "bhavcopy-raw"
    by_date = defaultdict(list)
    for meta in root.rglob("*.json"):
        try:
            obj = json.loads(meta.read_bytes())
            day = date.fromisoformat(obj["session"])
            if date(2014, 1, 1) <= day <= date(2026, 12, 14):
                by_date[day].append((meta, obj))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    histories = {}
    yearly = defaultdict(
        lambda: {
            "observed_sessions": 0,
            "conflicting_dates": 0,
            "invalid_files": 0,
            "eligible_member_sessions": 0,
            "eligible_min": None,
            "eligible_max": 0,
            "excluded_non_ine_or_invalid_identity_rows": 0,
        }
    )
    for idx, day in enumerate(sorted(by_date)):
        out = yearly[day.year]
        options = by_date[day]
        digests = {obj.get("sha256") for _, obj in options}
        if len(digests) != 1:
            out["conflicting_dates"] += 1
            continue
        meta, obj = options[0]
        path = meta.with_suffix(".zip")
        try:
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != obj["sha256"]:
                raise ValueError("digest")
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                names = [x for x in z.namelist() if x.lower().endswith(".csv")]
                if len(names) != 1:
                    raise ValueError("csv")
                rows = list(
                    csv.DictReader(io.StringIO(z.read(names[0]).decode("utf-8-sig")))
                )
        except (OSError, ValueError, KeyError, zipfile.BadZipFile, UnicodeError):
            out["invalid_files"] += 1
            continue
        out["observed_sessions"] += 1
        eligible = 0
        valid_rows = [
            row
            for row in rows
            if row.get("SERIES" if "SYMBOL" in row else "SctySrs", "").strip()
            in ("EQ", "BE")
            and ("SYMBOL" in row or row.get("FinInstrmTp") == "STK")
        ]
        counts = Counter(row.get("ISIN", "").strip() for row in valid_rows)
        for row in valid_rows:
            legacy = "SYMBOL" in row
            series = row.get("SERIES" if legacy else "SctySrs", "").strip()
            if series not in ("EQ", "BE") or (
                not legacy and row.get("FinInstrmTp") != "STK"
            ):
                continue
            isin = row.get("ISIN", "").strip()
            if re.fullmatch(r"INE[A-Z0-9]{9}", isin) is None:
                out["excluded_non_ine_or_invalid_identity_rows"] += 1
                continue
            if counts[isin] != 1:
                histories.pop(isin, None)
                continue
            try:
                price = float(row["CLOSE" if legacy else "ClsPric"])
                turnover = float(row["TOTTRDVAL" if legacy else "TtlTrfVal"])
                timestamp = row["TIMESTAMP" if legacy else "TradDt"].strip()
                if legacy:
                    try:
                        row_day = datetime.strptime(timestamp, "%d-%b-%Y").date()
                    except ValueError:
                        row_day = datetime.strptime(timestamp, "%d-%m-%Y").date()
                else:
                    row_day = date.fromisoformat(timestamp)
                if (
                    row_day != day
                    or not math.isfinite(price)
                    or not math.isfinite(turnover)
                    or price <= 0
                    or turnover < 0
                ):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                histories.pop(isin, None)
                continue
            prev, streak, values = histories.get(isin, (-2, 0, deque(maxlen=20)))
            if prev != idx - 1:
                streak = 0
                values = deque(maxlen=20)
            streak += 1
            values.append(turnover)
            histories[isin] = (idx, streak, values)
            if (
                streak >= 120
                and len(values) == 20
                and price >= 50
                and statistics.median(values) >= 250_000_000
            ):
                eligible += 1
        out["eligible_member_sessions"] += eligible
        out["eligible_min"] = (
            eligible
            if out["eligible_min"] is None
            else min(out["eligible_min"], eligible)
        )
        out["eligible_max"] = max(out["eligible_max"], eligible)
    result = {
        "status": "exchange_wide_research_only_not_nifty_membership",
        "basis": "unadjusted close >= INR 50, 20 observed-session median turnover >= INR 25 crore, 120 consecutive observed sessions, EQ/BE, valid-looking ISIN",
        "limitations": [
            "observed session union is not an authoritative calendar",
            "no point-in-time action or symbol-change continuity validation",
            "no full delisting or entitlement accounting",
            "no live quote or order-book eligibility",
            "digest conflicts and invalid archives excluded",
        ],
        "years": dict(yearly),
    }
    (Path(__file__).resolve().parent / "exchange_universe_audit.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
