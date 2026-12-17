"""Private fill-ledger evidence for delivery-fee research on a frozen replay."""

import csv
import io
import os
from math import isclose
from pathlib import Path
from tempfile import NamedTemporaryFile

DIRECTORY_NAME = "daily-smaller-position-delivery-fees-v1"


def delivery_fill_csv(fills, security_ids, bps):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        (
            "date",
            "side",
            "security_id",
            "allocation",
            "shares",
            "traded_value_inr",
            "original_fee_inr",
        )
    )
    for day, _, name, side, shares, price, fee, sleeve in fills:
        amount = shares * price
        if (
            side not in {"BUY", "SELL"}
            or shares <= 0
            or int(shares) != shares
            or price <= 0
            or amount <= 0
            or not isclose(fee, amount * bps / 20_000, rel_tol=0, abs_tol=1e-7)
        ):
            raise ValueError(
                "delivery evidence contains an invalid side, quantity, value or original fee"
            )
        security = security_ids.get(name)
        if not security:
            raise ValueError("missing stable security identity in delivery evidence")
        writer.writerow(
            (day.isoformat(), side, security, sleeve, int(shares), amount, fee)
        )
    return buffer.getvalue()


def retain_delivery_fill_csv(data_root, content, bps):
    reports = Path(data_root) / "reports"
    if reports.is_symlink() or not reports.is_dir():
        raise ValueError(
            "private fee evidence requires the trusted data-root reports directory"
        )
    directory = reports / DIRECTORY_NAME
    if directory.is_symlink():
        raise ValueError("unsafe private fee evidence directory")
    directory.mkdir(mode=0o700, exist_ok=True)
    if (
        not directory.is_dir()
        or directory.stat().st_uid != os.geteuid()
        or directory.stat().st_mode & 0o077
    ):
        raise ValueError(
            "private fee evidence directory must be accessible only to its owner"
        )
    if bps not in {25, 50}:
        raise ValueError("unexpected frozen cost level")
    path = directory / f"fills-{bps}bps.csv"
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=directory
    ) as output:
        output.write(content)
        output.flush()
        os.fsync(output.fileno())
        try:
            os.link(output.name, path)
        except FileExistsError:
            if (
                path.is_symlink()
                or not path.is_file()
                or path.stat().st_uid != os.geteuid()
                or path.stat().st_mode & 0o077
                or path.read_text(encoding="utf-8") != content
            ):
                raise ValueError(
                    "existing private fee evidence differs or is unsafe"
                ) from None
    return path
