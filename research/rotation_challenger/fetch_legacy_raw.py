"""Cache NSE legacy archives as raw evidence without inferring instrument identity."""

import argparse
import hashlib
import io
import json
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date, timedelta
from pathlib import Path

from swing_trading_ai_assistant.market_data.nse_bhavcopy import _session_url


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    args.root.mkdir(parents=True, exist_ok=True)
    day = args.start
    counts = {"cached": 0, "not_found": 0, "failed": 0}
    while day <= args.end:
        target = args.root / f"{day}.zip"
        if target.exists():
            counts["cached"] += 1
            day += timedelta(days=1)
            continue
        try:
            request = urllib.request.Request(  # noqa: S310 - fixed NSE archive URL
                _session_url(day),
                headers={"User-Agent": "Mozilla/5.0", "Accept": "application/zip"},
            )
            with urllib.request.urlopen(request, timeout=12) as response:  # noqa: S310 - fixed NSE archive URL
                body = response.read(20_000_001)
            if len(body) > 20_000_000:
                raise ValueError("oversize")
            with zipfile.ZipFile(io.BytesIO(body)) as archive:
                names = [n for n in archive.namelist() if n.lower().endswith(".csv")]
                if len(names) != 1 or archive.testzip() is not None:
                    raise ValueError("invalid archive")
            with target.open("xb") as output:
                output.write(body)
            counts["cached"] += 1
            print(
                json.dumps(
                    {
                        "date": str(day),
                        "sha256": hashlib.sha256(body).hexdigest(),
                        "bytes": len(body),
                        "status": "cached",
                    }
                ),
                flush=True,
            )
        except urllib.error.HTTPError as error:
            if error.code == 404:
                counts["not_found"] += 1
            else:
                counts["failed"] += 1
                print(
                    json.dumps(
                        {"date": str(day), "http": error.code, "status": "failed"}
                    ),
                    flush=True,
                )
        except (OSError, ValueError, zipfile.BadZipFile) as error:
            counts["failed"] += 1
            print(
                json.dumps(
                    {
                        "date": str(day),
                        "error": type(error).__name__,
                        "status": "failed",
                    }
                ),
                flush=True,
            )
        day += timedelta(days=1)
        time.sleep(0.1)
    print(
        json.dumps({"summary": counts, "start": str(args.start), "end": str(args.end)}),
        flush=True,
    )


if __name__ == "__main__":
    main()
