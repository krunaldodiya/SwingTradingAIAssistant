"""After-close public reference only. No portfolio or broker access."""

import json
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import broker_identity
import portfolio_research as research


def main(root, day):
    if day != datetime.now(ZoneInfo("Asia/Kolkata")).date():
        raise ValueError("only current session capture supported")
    members, _, _ = research.paper_member_evidence(root, day)
    _, receipt = broker_identity.capture(root, day, members)
    directory = root / "agent-research" / "bse-identity"
    if not (directory / f"{day}.json").exists():
        broker_identity._publish(
            directory, f"{day}.json", json.dumps(receipt, sort_keys=True).encode()
        )
    path = directory / f"{day}.json"
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
        raise ValueError("invalid receipt")
    saved = json.loads(path.read_bytes())
    first = datetime.fromisoformat(saved["received_at"])
    if (
        first.utcoffset() is None
        or first.astimezone(ZoneInfo("Asia/Kolkata")).date() != day
        or first > datetime.fromisoformat(receipt["received_at"])
        or saved != {**receipt, "received_at": saved["received_at"]}
    ):
        raise ValueError("capture receipt mismatch")


if __name__ == "__main__":
    try:
        main(Path(sys.argv[1]), date.fromisoformat(sys.argv[2]))
    except Exception as error:
        raise SystemExit("BSE reference unavailable: " + type(error).__name__) from None
