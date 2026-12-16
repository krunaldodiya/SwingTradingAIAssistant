import hashlib
import json
import sys
import zipfile
from datetime import date, timedelta

import exchange_universe_audit as audit


def test_liquidity_audit_requires_120_consecutive_observed_sessions(
    tmp_path, monkeypatch
):
    root = tmp_path / "bhavcopy-raw"
    root.mkdir()
    for i in range(120):
        day = date(2015, 1, 1) + timedelta(days=i)
        content = f"SYMBOL,SERIES,CLOSE,TOTTRDVAL,ISIN,TIMESTAMP\nABC,EQ,100,300000000,INE000A01000,{day:%d-%b-%Y}\n"
        intermediate = root / f"{day}.tmp"
        with zipfile.ZipFile(intermediate, "w") as archive:
            archive.writestr("data.csv", content)
        raw = intermediate.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        d = root / str(day)
        d.mkdir()
        (d / f"{digest}.zip").write_bytes(raw)
        (d / f"{digest}.json").write_text(
            json.dumps({"session": str(day), "sha256": digest})
        )
        intermediate.unlink()
    monkeypatch.setattr(audit, "__file__", str(tmp_path / "dummy.py"))
    monkeypatch.setattr(sys, "argv", ["audit", str(tmp_path)])
    audit.main()
    output = json.loads((tmp_path / "exchange_universe_audit.json").read_text())
    assert output["years"]["2015"]["observed_sessions"] == 120
    assert output["years"]["2015"]["eligible_member_sessions"] == 1
    assert output["status"] == "exchange_wide_research_only_not_nifty_membership"
