"""Plan 98 reader/store behaviour tests (synthetic XBRL, zero network)."""

from __future__ import annotations

import json
from collections.abc import Iterable
from decimal import Decimal
from pathlib import Path

import pytest

from swing_trading_ai_assistant.fundamentals import cli
from swing_trading_ai_assistant.fundamentals.fetch import FundamentalsFetchError
from swing_trading_ai_assistant.fundamentals.parse import ParsedValue, parse_xbrl
from swing_trading_ai_assistant.fundamentals.store import load_symbol


def _xbrl(
    contexts: dict[str, tuple[str, ...]],
    values: list[tuple[str, str, str]],
) -> bytes:
    """contexts: id -> ('duration', start, end) | ('instant', date).

    values: (concept, context_id, numeric_text)
    """
    ctx_xml: list[str] = []
    for cid, spec in contexts.items():
        if spec[0] == "duration":
            period = (
                f"<period><startDate>{spec[1]}</startDate>"
                f"<endDate>{spec[2]}</endDate></period>"
            )
        else:
            period = f"<period><instant>{spec[1]}</instant></period>"
        ctx_xml.append(
            f'<context id="{cid}"><entity><identifier>TATASTEEL</identifier>'
            f"</entity>{period}</context>"
        )
    val_xml = "".join(
        f'<in-bse-fin:{concept} contextRef="{cid}" unitRef="INR">{val}</in-bse-fin:{concept}>'
        for concept, cid, val in values
    )
    xml = (
        '<xbrl xmlns="http://www.xbrl.org/2003/instance" '
        'xmlns:in-bse-fin="http://www.bseindia.com/xbrl/fin/2020-03-31/in-bse-fin">'
        '<unit id="INR"><measure>INR</measure></unit>'
        + "".join(ctx_xml)
        + val_xml
        + "</xbrl>"
    )
    return xml.encode()


def _by_concept(values: Iterable[ParsedValue], concept: str) -> list[ParsedValue]:
    return [v for v in values if v.concept == concept]


def test_quarter_file_labels_quarter_and_instant() -> None:
    data = _xbrl(
        {
            "OneD": ("duration", "2024-07-01", "2024-09-30"),
            "OneI": ("instant", "2024-09-30"),
        },
        [
            ("RevenueFromOperations", "OneD", "800"),
            ("Assets", "OneI", "5000"),
        ],
    )
    parsed = parse_xbrl(data, relating_to="Second Quarter")
    revenue = _by_concept(parsed, "RevenueFromOperations")
    assert [(v.period_kind, v.value) for v in revenue] == [("quarter", Decimal("800"))]
    assets = _by_concept(parsed, "Assets")
    assert assets[0].period_kind == "instant"
    assert assets[0].instant is not None and str(assets[0].instant) == "2024-09-30"


def test_h1_arithmetic_resolves_quarter_and_cumulative() -> None:
    # Q2 file: same-dated contexts carry quarter (80) and cumulative (180).
    data = _xbrl(
        {
            "OneD": ("duration", "2024-07-01", "2024-09-30"),
            "FourD": ("duration", "2024-07-01", "2024-09-30"),
        },
        [
            ("RevenueFromOperations", "OneD", "80"),
            ("RevenueFromOperations", "FourD", "180"),
            ("CashFlowsFromUsedInOperatingActivities", "FourD", "30"),
        ],
    )
    parsed = parse_xbrl(
        data,
        relating_to="Second Quarter",
        prior_quarter={"RevenueFromOperations": Decimal("100")},
    )
    kinds = {(v.concept, str(v.value)): v.period_kind for v in parsed}
    assert kinds[("RevenueFromOperations", "80")] == "quarter"
    assert kinds[("RevenueFromOperations", "180")] == "cumulative"
    assert kinds[("CashFlowsFromUsedInOperatingActivities", "30")] == "cumulative"


def test_h1_without_prior_is_ambiguous_not_guessed() -> None:
    data = _xbrl(
        {
            "OneD": ("duration", "2024-07-01", "2024-09-30"),
            "FourD": ("duration", "2024-07-01", "2024-09-30"),
        },
        [
            ("RevenueFromOperations", "OneD", "80"),
            ("RevenueFromOperations", "FourD", "180"),
        ],
    )
    parsed = parse_xbrl(data, relating_to="Second Quarter")
    assert {v.period_kind for v in parsed} == {"ambiguous_duration"}


def _fetch_layout(
    root: Path,
    *,
    symbol: str = "TATASTEEL",
    extra_records: list[dict[str, str]] | None = None,
) -> Path:
    sym = root / symbol
    (sym / "xbrl").mkdir(parents=True)
    (sym / "lists").mkdir(parents=True)

    def record(
        seq: str,
        frm: str,
        to: str,
        basis: str,
        relating: str,
        audited: str = "Un-Audited",
    ) -> dict[str, str]:
        return {
            "symbol": symbol,
            "isin": "INE000A01000",
            "companyName": "Test Company Limited",
            "fromDate": frm,
            "toDate": to,
            "financialYear": "01-Apr-2024 To 31-Mar-2025",
            "relatingTo": relating,
            "consolidated": basis,
            "audited": audited,
            "bank": "N",
            "broadCastDate": "27-Jan-2025 19:15:59",
            "seqNumber": seq,
            "xbrl": f"https://nsearchives.nseindia.in/corporate/xbrl/X_{seq}.xml",
        }

    records = [
        record("11", "01-Jul-2024", "30-Sep-2024", "Consolidated", "Second Quarter"),
        record(
            "12", "01-Jul-2024", "30-Sep-2024", "Non-Consolidated", "Second Quarter"
        ),
    ]
    if extra_records:
        records.extend(extra_records)
    (sym / "lists" / "Quarterly-abc123.json").write_text(json.dumps(records))

    q2 = _xbrl(
        {
            "OneD": ("duration", "2024-07-01", "2024-09-30"),
            "FourD": ("duration", "2024-07-01", "2024-09-30"),
            "OneI": ("instant", "2024-09-30"),
        },
        [
            ("RevenueFromOperations", "OneD", "80"),
            ("RevenueFromOperations", "FourD", "180"),
            ("Assets", "OneI", "5000"),
        ],
    )
    (sym / "xbrl" / "11.xml").write_bytes(q2)
    (sym / "xbrl" / "12.xml").write_bytes(q2)
    return root


def test_loader_stores_parquet_idempotent_and_separates_basis(tmp_path: Path) -> None:
    fetch_dir = _fetch_layout(tmp_path / "fetch")
    store_root = tmp_path / "store"

    first = load_symbol(fetch_dir, store_root, "TATASTEEL")
    assert first.filings_processed == 2
    assert first.filings_failed == ()
    assert first.rows_by_basis == {"consolidated": 3, "standalone": 3}

    cons = (
        store_root
        / "fundamentals/provider=nse-xbrl/symbol=TATASTEEL/basis=consolidated/data.parquet"
    )
    solo = (
        store_root
        / "fundamentals/provider=nse-xbrl/symbol=TATASTEEL/basis=standalone/data.parquet"
    )
    assert cons.is_file() and solo.is_file()

    second = load_symbol(fetch_dir, store_root, "TATASTEEL")
    assert second.rows_by_basis == first.rows_by_basis  # idempotent, no dup rows


def test_loader_keeps_revision_pair_both_versions(tmp_path: Path) -> None:
    def rev(seq: str, revenue: str) -> dict[str, str]:
        return {
            "symbol": "TATASTEEL",
            "isin": "INE000A01000",
            "companyName": "Test Company Limited",
            "fromDate": "01-Apr-2024",
            "toDate": "30-Jun-2024",
            "financialYear": "01-Apr-2024 To 31-Mar-2025",
            "relatingTo": "First Quarter",
            "consolidated": "Consolidated",
            "audited": "Un-Audited",
            "bank": "N",
            "broadCastDate": "02-Aug-2024 17:31:22",
            "seqNumber": seq,
            "xbrl": f"https://nsearchives.nseindia.in/corporate/xbrl/X_{seq}.xml",
        }

    fetch_dir = _fetch_layout(
        tmp_path / "fetch", extra_records=[rev("21", "100"), rev("22", "101")]
    )
    sym = fetch_dir / "TATASTEEL"
    for seq, val in (("21", "100"), ("22", "101")):
        body = _xbrl(
            {"OneD": ("duration", "2024-04-01", "2024-06-30")},
            [("RevenueFromOperations", "OneD", val)],
        )
        (sym / "xbrl" / f"{seq}.xml").write_bytes(body)

    report = load_symbol(fetch_dir, tmp_path / "store", "TATASTEEL")
    # 2 original consolidated rows (3) + 2 revision filings (1 row each)
    assert report.rows_by_basis["consolidated"] == 5


def test_loader_missing_xbrl_recorded_not_fatal(tmp_path: Path) -> None:
    fetch_dir = _fetch_layout(tmp_path / "fetch")
    (fetch_dir / "TATASTEEL" / "xbrl" / "12.xml").unlink()

    report = load_symbol(fetch_dir, tmp_path / "store", "TATASTEEL")

    assert report.filings_processed == 1
    assert report.filings_failed == (("12", "FILE_MISSING"),)


def test_loader_missing_symbol_dir_typed_error(tmp_path: Path) -> None:
    with pytest.raises(FundamentalsFetchError) as excinfo:
        load_symbol(tmp_path / "fetch", tmp_path / "store", "NOSUCHCO")
    assert excinfo.value.code == "FETCH_NOT_FOUND"


def test_cli_load_success(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    fetch_dir = _fetch_layout(tmp_path / "fetch")
    code = cli.main(
        [
            "load",
            "--symbol",
            "TATASTEEL",
            "--in-dir",
            str(fetch_dir),
            "--out-root",
            str(tmp_path / "store"),
        ]
    )

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["symbol"] == "TATASTEEL"
    assert payload["filings_processed"] == 2
    assert payload["failed"] == 0
