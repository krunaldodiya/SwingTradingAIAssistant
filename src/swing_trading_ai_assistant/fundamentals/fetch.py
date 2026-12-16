"""Permanent NSE financial-results fetch service (Plan 97, slice 1).

Fetches per-symbol list payloads plus bounded recent XBRL payloads from
official NSE endpoints and retains raw bytes immutably with a sha256
manifest. Research may admit dated annual facts from these retained bytes.
Fail-closed rules from the Plan 96 probe:

- per-company lists require the ``symbol=`` parameter (``sym=`` is silently
  ignored by NSE and returns a market-wide list) — returned records are
  re-validated against the requested symbol before anything is fetched;
- XBRL payloads are fetched only from allowlisted NSE archives hosts.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from collections import Counter, defaultdict
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from math import isfinite
from pathlib import Path
from statistics import mean, pstdev
from typing import Any, cast
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree

from swing_trading_ai_assistant.market_data.http import (
    DEFAULT_USER_AGENT,
    HttpResponseBodyTooLarge,
    HttpTransport,
    HttpTransportError,
)
from swing_trading_ai_assistant.market_data.nse_bhavcopy import NseBhavcopyProvider

LIST_API_URL = "https://www.nseindia.com/api/corporates-financial-results"
ALLOWED_XBRL_HOSTS = frozenset({"nsearchives.nseindia.in", "nsearchives.nseindia.com"})
LIST_PERIODS = ("Quarterly", "Annual")

_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.&_-]{0,31}$")
_HEADERS = {"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"}


class FundamentalsFetchError(RuntimeError):
    """Typed fetch failure; ``code`` is the stable machine token."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class FetchItem:
    kind: str  # "list" | "xbrl"
    url: str
    relative_path: str
    sha256: str | None
    status: str  # "stored" | "already_present" | "failed"
    error_code: str | None = None


@dataclass(frozen=True)
class FetchReport:
    symbol: str
    items: tuple[FetchItem, ...]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _store_bytes(dest: Path, data: bytes) -> tuple[str, str]:
    """Store immutable bytes; return (status, sha256). Never overwrites."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    digest = _sha256(data)
    if dest.exists():
        if _sha256(dest.read_bytes()) == digest:
            return "already_present", digest
        raise FundamentalsFetchError("STORE_CONFLICT")
    dest.write_bytes(data)
    return "stored", digest


def _str_field(record: dict[str, object], name: str) -> str:
    value = record.get(name)
    return value if isinstance(value, str) else ""


def _list_url(symbol: str, period: str) -> str:
    query = urlencode({"index": "equities", "symbol": symbol, "period": period})
    return f"{LIST_API_URL}?{query}"


def _fetch_list_records(
    symbol: str, period: str, transport: HttpTransport
) -> tuple[bytes, list[dict[str, object]]]:
    url = _list_url(symbol, period)
    try:
        response = transport.get(url, dict(_HEADERS))
    except HttpTransportError as exc:
        raise FundamentalsFetchError("LIST_FETCH_FAILED") from exc
    if response.status_code != 200:
        raise FundamentalsFetchError("LIST_FETCH_FAILED")
    try:
        parsed: object = json.loads(response.body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise FundamentalsFetchError("LIST_INVALID_JSON") from exc
    if not isinstance(parsed, list):
        raise FundamentalsFetchError("LIST_INVALID_JSON")
    records: list[dict[str, object]] = []
    for item in cast(list[object], parsed):
        if not isinstance(item, dict):
            raise FundamentalsFetchError("LIST_INVALID_JSON")
        item_dict = cast(dict[object, object], item)
        record: dict[str, object] = {}
        for key, value in item_dict.items():
            if not isinstance(key, str):
                raise FundamentalsFetchError("LIST_INVALID_JSON")
            record[key] = value
        records.append(record)
    if any(record.get("symbol") != symbol for record in records):
        raise FundamentalsFetchError("SYMBOL_MISMATCH")
    return response.body, records


def _select_records(
    records: list[dict[str, object]], max_periods: int
) -> list[dict[str, object]]:
    """Latest ``max_periods`` distinct periods, all bases/revisions kept."""
    selected_periods: list[tuple[object, object]] = []
    for record in records:
        key = (record.get("fromDate"), record.get("toDate"))
        if key not in selected_periods:
            selected_periods.append(key)
    wanted = set(selected_periods[:max_periods])
    return [r for r in records if (r.get("fromDate"), r.get("toDate")) in wanted]


def _fetch_xbrl_item(
    record: dict[str, object], symbol: str, sym_dir: Path, transport: HttpTransport
) -> FetchItem:
    url = _str_field(record, "xbrl")
    seq = _str_field(record, "seqNumber")
    relative_path = f"{symbol}/xbrl/{seq}.xml"
    if not seq.isascii() or not seq.isdigit():
        return FetchItem("xbrl", url, relative_path, None, "failed", "XBRL_SEQ_MISSING")
    parts = urlsplit(url)
    if parts.path.rstrip("/").endswith("/-"):
        return FetchItem("xbrl", url, relative_path, None, "failed", "XBRL_NOT_LISTED")
    if parts.scheme != "https" or parts.hostname not in ALLOWED_XBRL_HOSTS:
        return FetchItem(
            "xbrl", url, relative_path, None, "failed", "XBRL_URL_NOT_ALLOWED"
        )
    dest = sym_dir / "xbrl" / f"{seq}.xml"
    if dest.exists():
        return FetchItem(
            "xbrl", url, relative_path, _sha256(dest.read_bytes()), "already_present"
        )
    try:
        response = transport.get(url, dict(_HEADERS))
    except HttpTransportError:
        return FetchItem("xbrl", url, relative_path, None, "failed", "TRANSPORT_FAILED")
    if response.status_code != 200:
        return FetchItem(
            "xbrl", url, relative_path, None, "failed", f"HTTP_{response.status_code}"
        )
    status, digest = _store_bytes(dest, response.body)
    return FetchItem("xbrl", url, relative_path, digest, status)


def fetch_symbol(
    symbol: str,
    out_dir: Path,
    *,
    transport: HttpTransport,
    periods: tuple[str, ...] = LIST_PERIODS,
    max_periods: int = 8,
) -> FetchReport:
    """Fetch and retain raw list + XBRL payloads for one symbol.

    Raises :class:`FundamentalsFetchError` for list-level failures
    (fail-closed). Per-XBRL failures are recorded on the report items.
    """
    normalized = symbol.strip().upper()
    if not _SYMBOL_RE.match(normalized):
        raise FundamentalsFetchError("INVALID_SYMBOL")
    if max_periods < 1:
        raise FundamentalsFetchError("INVALID_ARGUMENT")
    if any(period not in LIST_PERIODS for period in periods):
        raise FundamentalsFetchError("INVALID_PERIOD")

    sym_dir = out_dir / normalized
    items: list[FetchItem] = []
    total_records = 0
    for period in periods:
        body, records = _fetch_list_records(normalized, period, transport)
        total_records += len(records)
        digest = _sha256(body)
        list_relative = f"{normalized}/lists/{period}-{digest[:12]}.json"
        status, _ = _store_bytes(
            sym_dir / "lists" / f"{period}-{digest[:12]}.json", body
        )
        list_url = _list_url(normalized, period)
        items.append(FetchItem("list", list_url, list_relative, digest, status))
        items.extend(
            _fetch_xbrl_item(record, normalized, sym_dir, transport)
            for record in _select_records(records, max_periods)
        )

    if total_records == 0:
        # Wrong/short symbol (e.g. a group name): never report silent success.
        raise FundamentalsFetchError("NO_RECORDS_FOUND")

    manifest = {
        "symbol": normalized,
        "items": [asdict(item) for item in items],
    }
    sym_dir.mkdir(parents=True, exist_ok=True)
    (sym_dir / "fetch-manifest.json").write_text(
        json.dumps(manifest, indent=1, sort_keys=True) + "\n"
    )
    return FetchReport(symbol=normalized, items=tuple(items))


@dataclass(frozen=True)
class AnnualQualityFacts:
    isin: str
    period_end: date
    published: datetime
    profit_inr: float
    equity_inr: float
    debt_equity: float | None


def _local_tag(element: ElementTree.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _annual_contexts(
    root: ElementTree.Element, start: date, end: date
) -> tuple[set[str], set[str]]:
    flow: set[str] = set()
    stock: set[str] = set()
    for node in root:
        if _local_tag(node) != "context" or any(
            _local_tag(part) in {"segment", "scenario"} for part in node.iter()
        ):
            continue
        periods = {_local_tag(part): part.text for part in node.iter()}
        context_id = node.get("id", "")
        if (
            periods.get("startDate") == start.isoformat()
            and periods.get("endDate") == end.isoformat()
        ):
            flow.add(context_id)
        if periods.get("instant") == end.isoformat():
            stock.add(context_id)
    return flow, stock


def _fact(
    root: ElementTree.Element, name: str, contexts: set[str], unit: str
) -> float | None:
    values = {
        float(node.text)
        for node in root
        if _local_tag(node) == name
        and node.get("contextRef") in contexts
        and node.get("unitRef") == unit
        and node.text
    }
    if len(values) != 1:
        return None
    value = values.pop()
    return value if isfinite(value) else None


_NSE_FINANCIAL_TAXONOMY = re.compile(
    r"\{https?://(?:www\.)?bseindia\.com/xbrl/fin/\d{4}-\d{2}-\d{2}/in-bse-fin\}"
)
_IST = timezone(timedelta(hours=5, minutes=30))


@dataclass(frozen=True)
class QualityExtraction:
    fact: AnnualQualityFacts | None
    status: str
    missing_fields: tuple[str, ...] = ()
    layout: str | None = None


def _official_annual_binding(
    root: ElementTree.Element, start: date, end: date, symbol: str
) -> tuple[set[str], set[str], ElementTree.Element] | None:
    """Resolve the NSE/BSE template's annual context by its reporting facts."""
    filing_contexts: dict[str, dict[str, str]] = {}
    for node in root:
        if _local_tag(node) != "context":
            continue
        if any(_local_tag(child) in {"segment", "scenario"} for child in node.iter()):
            continue
        facts = {
            _local_tag(child): child.text.strip()
            for child in node.iter()
            if child.text and not list(child)
        }
        if facts.get("identifier") == symbol:
            filing_contexts[node.get("id", "")] = facts

    official = ElementTree.Element("facts")
    metadata: dict[tuple[str, str], set[str]] = {}
    for node in root:
        if not _NSE_FINANCIAL_TAXONOMY.match(node.tag):
            continue
        official.append(node)
        context = node.get("contextRef", "")
        if node.text and context in filing_contexts:
            metadata.setdefault((context, _local_tag(node)), set()).add(
                node.text.strip()
            )

    required = {
        "DateOfStartOfReportingPeriod": start.isoformat(),
        "DateOfEndOfReportingPeriod": end.isoformat(),
        "WhetherResultsAreAuditedOrUnaudited": "Audited",
        "NatureOfReportStandaloneConsolidated": "Consolidated",
    }
    flow = {
        context
        for context, elements in filing_contexts.items()
        if elements.get("endDate") == end.isoformat()
        and all(
            metadata.get((context, field)) == {value}
            for field, value in required.items()
        )
    }
    stock = {
        context
        for context, elements in filing_contexts.items()
        if elements.get("instant") == end.isoformat()
    }
    if len(flow) != 1 or not stock:
        return None
    return flow, stock, official


def _annual_values(
    record: dict[str, str], root: ElementTree.Element, start: date, end: date
) -> tuple[float | None, float | None, float | None, str] | None:
    legacy = any(_NSE_FINANCIAL_TAXONOMY.match(node.tag) for node in root)
    if not legacy:
        flow, stock = _annual_contexts(root, start, end)
        if not flow or not stock:
            return None
        return (
            _fact(root, "ProfitLossAttributableToOwnersOfParent", flow, "INR"),
            _fact(root, "EquityAttributableToOwnersOfParent", stock, "INR"),
            _fact(root, "DebtEquityRatio", flow | stock, "pure"),
            "exact_xbrl_context",
        )
    binding = _official_annual_binding(root, start, end, record.get("symbol", ""))
    if binding is None:
        return None
    flow, stock, official = binding
    if record.get("bank") in {"B", "Y"}:
        profit = _fact(
            official,
            "ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates",
            flow,
            "INR",
        )
        capital = _fact(official, "Capital", stock, "INR")
        reserves = _fact(official, "ReservesAndSurplus", stock, "INR")
        equity = (
            capital + reserves if capital is not None and reserves is not None else None
        )
        return profit, equity, None, "exchange_bank_annual"
    profit = _fact(official, "ProfitOrLossAttributableToOwnersOfParent", flow, "INR")
    if profit == 0:
        minority = _fact(
            official, "ProfitOrLossAttributableToNonControllingInterests", flow, "INR"
        )
        total = _fact(official, "ProfitLossForPeriod", flow, "INR")
        if minority == 0 and total not in {0, None}:
            profit = None  # Both allocation tags are zero despite nonzero consolidated profit.
    equity = _fact(official, "EquityAttributableToOwnersOfParent", stock, "INR")
    current = _fact(official, "BorrowingsCurrent", stock, "INR")
    noncurrent = _fact(official, "BorrowingsNoncurrent", stock, "INR")
    debt = (
        (current + noncurrent) / equity
        if current is not None
        and current >= 0
        and noncurrent is not None
        and noncurrent >= 0
        and equity is not None
        and equity > 0
        else None
    )
    return profit, equity, debt, "exchange_ind_as_annual"


def inspect_annual_quality(record: dict[str, str], xml: bytes) -> QualityExtraction:  # noqa: C901 - evidence checks
    """Distinguish missing metadata, fiscal binding and individual facts."""
    if (
        record.get("audited") != "Audited"
        or record.get("consolidated") != "Consolidated"
    ):
        return QualityExtraction(None, "NOT_AUDITED_CONSOLIDATED")
    try:
        start, end = (
            datetime.strptime(record[field], "%d-%b-%Y").date()
            for field in ("fromDate", "toDate")
        )
        published = public_filing_time(
            record.get("exchdisstime"), record.get("broadCastDate")
        )
        isin = record["isin"]
        if published is None:
            return QualityExtraction(None, "PUBLICATION_UNVERIFIED")
        if not 360 <= (end - start).days <= 370 or published.date() < end:
            return QualityExtraction(None, "INVALID_FISCAL_RANGE_OR_PUBLICATION")
        if not re.fullmatch(r"IN[A-Z0-9]{10}", isin):
            return QualityExtraction(None, "INVALID_ISIN")
    except (KeyError, TypeError, ValueError):
        return QualityExtraction(None, "MISSING_OR_INVALID_FILING_METADATA")
    if (
        len(xml) > 4_000_000
        or b"<!DOCTYPE" in xml.upper()
        or b"<!ENTITY" in xml.upper()
    ):
        return QualityExtraction(None, "UNSAFE_OR_OVERSIZED_XML")
    try:
        text = xml.decode("utf-8-sig")
        if "\x00" in text:
            return QualityExtraction(None, "INVALID_XML")
        root = ElementTree.fromstring(text)  # noqa: S314 - bounded UTF-8 with DTD and entities rejected
        values = _annual_values(record, root, start, end)
    except (ElementTree.ParseError, TypeError, UnicodeError, ValueError):
        return QualityExtraction(None, "INVALID_XML_OR_FACT_VALUE")
    if values is None:
        return QualityExtraction(None, "ANNUAL_CONTEXT_UNVERIFIED")
    profit, equity, debt, layout = values
    missing = tuple(
        name
        for name, value in (
            ("parent_profit", profit),
            (
                "positive_parent_equity",
                equity if equity is not None and equity > 0 else None,
            ),
            ("debt_equity", debt if debt is not None and debt >= 0 else None),
        )
        if value is None and (name != "debt_equity" or layout != "exchange_bank_annual")
    )
    if profit is None or equity is None or equity <= 0:
        return QualityExtraction(None, "MISSING_REQUIRED_FACTS", missing, layout)
    debt = debt if debt is not None and debt >= 0 else None
    return QualityExtraction(
        AnnualQualityFacts(isin, end, published, profit, equity, debt),
        "PARTIAL_FACTS" if missing else "FACTS_VERIFIED",
        missing,
        layout,
    )


def annual_quality_facts(
    record: dict[str, str], xml: bytes
) -> AnnualQualityFacts | None:
    return inspect_annual_quality(record, xml).fact


def public_filing_time(
    disseminated: str | None, broadcast: str | None = None
) -> datetime | None:
    """Require public dissemination, accepting day precision from the next day."""
    if not disseminated:
        return None
    try:
        public = datetime.strptime(disseminated, "%d-%b-%Y %H:%M:%S")
    except ValueError:
        try:
            public = datetime.strptime(disseminated, "%d-%b-%Y") + timedelta(days=1)
        except ValueError:
            return None
    if broadcast:
        with suppress(ValueError):
            public = max(public, datetime.strptime(broadcast, "%d-%b-%Y %H:%M:%S"))
    return public.replace(tzinfo=_IST)


def _available_annual_versions(
    facts: tuple[AnnualQualityFacts, ...], isin: str, cutoff: datetime
) -> dict[date, set[AnnualQualityFacts]]:
    if cutoff.utcoffset() is None:
        raise ValueError("quality cutoff requires a timezone")
    available: dict[date, set[AnnualQualityFacts]] = {}
    for row in sorted(facts, key=lambda fact: fact.published):
        if row.isin != isin or row.published > cutoff:
            continue
        latest = available.get(row.period_end)
        if latest is None or row.published > next(iter(latest)).published:
            available[row.period_end] = {row}
        else:
            latest.add(row)
    return available


def _dated_annual_rows(
    facts: tuple[AnnualQualityFacts, ...], isin: str, cutoff: datetime, periods: int
) -> tuple[str, tuple[AnnualQualityFacts, ...]]:
    available = _available_annual_versions(facts, isin, cutoff)
    ends = sorted(available)[-periods:]
    if len(ends) != periods:
        return "INSUFFICIENT_PUBLISHED_PERIODS", ()
    if (cutoff.astimezone(_IST).date() - ends[-1]).days > 550:
        return "STALE_LATEST_PERIOD", ()
    if any(len(available[end]) != 1 for end in ends):
        return "CONFLICTING_LATEST_VERSION", ()
    if any(
        not 360 <= (end - start).days <= 370
        for start, end in zip(ends, ends[1:], strict=False)
    ):
        return "NONCONSECUTIVE_PERIODS", ()
    return "AVAILABLE", tuple(next(iter(available[end])) for end in ends)


def point_in_time_roe(
    facts: tuple[AnnualQualityFacts, ...],
    isin: str,
    cutoff: datetime,
) -> float | None:
    """Single verified latest annual parent profit over ending parent equity."""
    _, rows = _dated_annual_rows(facts, isin, cutoff, 1)
    return rows[0].profit_inr / rows[0].equity_inr if rows else None


def explain_point_in_time_quality(
    facts: tuple[AnnualQualityFacts, ...],
    isin: str,
    cutoff: datetime,
    *,
    financial: bool,
) -> tuple[str, tuple[float, float, float | None] | None]:
    status, annual = _dated_annual_rows(facts, isin, cutoff, 3)
    if not annual:
        return status, None
    returns = [row.profit_inr / row.equity_inr for row in annual]
    debt = annual[-1].debt_equity
    stability = mean(returns) - pstdev(returns)
    if financial:
        return "AVAILABLE", (returns[-1], stability, None)
    if debt is None:
        return "MISSING_LATEST_DEBT", None
    return "AVAILABLE", (returns[-1], stability, -debt)


def point_in_time_quality(
    facts: tuple[AnnualQualityFacts, ...],
    isin: str,
    cutoff: datetime,
    *,
    financial: bool,
) -> tuple[float, float, float | None] | None:
    """Return ROE, earnings stability and financial strength for a prior-close rank."""
    return explain_point_in_time_quality(facts, isin, cutoff, financial=financial)[1]


def retained_annual_extractions(  # noqa: C901 - provenance and schema checks
    root: Path, symbol: str
) -> tuple[tuple[date, QualityExtraction], ...]:
    """Inspect digest-checked, same-symbol annual list rows and archived XBRL."""
    if not _SYMBOL_RE.fullmatch(symbol):
        return ()
    directory = root / symbol
    manifest = directory / "fetch-manifest.json"
    if not manifest.is_file():
        return ()
    payload = cast(dict[str, Any], json.loads(manifest.read_bytes()))
    if payload["symbol"] != symbol:
        raise ValueError("filing manifest symbol differs from the request")
    items = cast(list[dict[str, Any]], payload["items"])
    annual_url = _list_url(symbol, "Annual")
    payloads: dict[str, tuple[str, bytes]] = {}
    for item in items:
        relative = Path(item["relative_path"])
        prefix, name = (
            ("lists", r"Annual-[a-f0-9]{12}\.json")
            if item["kind"] == "list"
            else ("xbrl", r"[0-9]+\.xml")
        )
        if item["kind"] == "list" and item["url"] != annual_url:
            continue
        if item["status"] not in ("stored", "already_present"):
            continue
        if (
            len(relative.parts) != 3
            or relative.parts[:2] != (symbol, prefix)
            or not re.fullmatch(name, relative.name)
        ):
            raise ValueError("unexpected filing evidence path")
        path = root / relative
        if path.is_symlink() or path.stat().st_size > 4_000_000:
            raise ValueError("invalid retained filing evidence")
        raw = path.read_bytes()
        if _sha256(raw) != item["sha256"]:
            raise ValueError("filing evidence digest mismatch")
        payloads[relative.name] = (item["url"], raw)
    results: list[tuple[date, QualityExtraction]] = []
    seen: set[tuple[str, str]] = set()
    for name, (_, raw) in payloads.items():
        if not name.startswith("Annual-"):
            continue
        for row in cast(list[dict[str, str]], json.loads(raw)):
            if (
                row.get("symbol") != symbol
                or not str(row.get("seqNumber", "")).isdigit()
                or row.get("audited") != "Audited"
                or row.get("consolidated") != "Consolidated"
            ):
                continue
            try:
                end = datetime.strptime(row["toDate"], "%d-%b-%Y").date()
            except (KeyError, TypeError, ValueError):
                continue
            key = (row["seqNumber"], row["toDate"])
            if key in seen:
                continue
            seen.add(key)
            xml = payloads.get(f"{row['seqNumber']}.xml")
            if xml is None or xml[0] != row.get("xbrl"):
                results.append((end, QualityExtraction(None, "NO_VERIFIED_ATTACHMENT")))
                continue
            source = urlsplit(xml[0])
            if source.scheme != "https" or source.hostname not in ALLOWED_XBRL_HOSTS:
                raise ValueError("unexpected filing evidence source")
            results.append((end, inspect_annual_quality(row, xml[1])))
    return tuple(results)


def retained_annual_quality(root: Path, symbol: str) -> tuple[AnnualQualityFacts, ...]:
    """Return verified annual facts for chronological quality ranking."""
    facts = {
        result.fact
        for _, result in retained_annual_extractions(root, symbol)
        if result.fact is not None
    }
    return tuple(
        sorted(facts, key=lambda row: (row.isin, row.period_end, row.published))
    )


def retained_pdf_quality(  # noqa: C901 - bind reviewed claims to independent source evidence
    ledger: Path,
    inventory: Path,
    market_root: Path,
) -> dict[str, tuple[AnnualQualityFacts, ...]]:
    """Read page-reviewed annual claims tied to public NSE filings and historical EQ ISINs."""
    provider = NseBhavcopyProvider(storage_root=market_root)
    result: dict[str, list[AnnualQualityFacts]] = defaultdict(list)
    for item in json.loads(ledger.read_bytes())["documents"]:
        symbol, year, isin = item["symbol"], item["report_year"], item["isin"]
        if not _SYMBOL_RE.fullmatch(symbol) or not 1900 < year < 2100:
            raise ValueError("invalid annual-report identity")
        pdf = inventory / "historical_pdf_bridge" / f"{symbol}-{year}.pdf"
        if pdf.is_symlink() or pdf.stat().st_size > 24_000_000:
            raise ValueError("unsafe retained PDF")
        data = pdf.read_bytes()
        if not data.startswith(b"%PDF") or _sha256(data) != item["pdf_sha256"]:
            raise ValueError("annual-report PDF digest mismatch")
        packet = json.loads((inventory / "annual_pdf" / f"{symbol}.json").read_bytes())
        raw = packet["raw_response"]
        if (
            _sha256(raw.encode()) != item["list_response_sha256"]
            or packet["status"] != 200
        ):
            raise ValueError("annual-report filing list digest mismatch")
        source = urlsplit(str(item["url"]))
        if source.scheme != "https" or source.hostname not in ALLOWED_XBRL_HOSTS:
            raise ValueError("annual-report source is unsupported")
        rows = [
            row
            for row in json.loads(raw)["data"]
            if row["fileName"] == item["url"] and int(row["toYr"]) == year
        ]
        if len(rows) != 1:
            raise ValueError("annual-report filing is ambiguous")
        published = public_filing_time(
            rows[0].get("disseminationDateTime"), rows[0].get("broadcast_dttm")
        )
        if published is None or any(
            item["pages"][page] < 1 for page in ("audit", "equity", "profit")
        ):
            raise ValueError("annual-report source time or statement pages missing")
        if (
            item.get("verified_dissemination_ist", published.isoformat())
            != published.isoformat()
        ):
            raise ValueError(
                "reviewed annual-report publication time differs from its source"
            )
        identity_day = date.fromisoformat(item["identity_session"])
        cached = provider._read_cached_session(identity_day)  # pyright: ignore[reportPrivateUsage] - verify raw digest and EQ series together
        if (
            cached is None
            or cached.sha256 != item["identity_sha256"]
            or {symbol, isin} & cached.invalid_keys
            or not any(
                (q.symbol, q.isin, q.series) == (symbol, isin, "EQ")
                for q in cached.rows
            )
        ):
            raise ValueError("annual-report identity is not verified in Bhavcopy")
        available = max(
            published,
            datetime.combine(
                identity_day + timedelta(days=1), datetime.min.time(), tzinfo=_IST
            ),
        )
        for row in item["facts"]:
            end = date.fromisoformat(row["period_end"])
            profit, equity, debt = (
                row["parent_profit_inr"],
                row["parent_equity_inr"],
                row["borrowings_inr"],
            )
            if (
                end.year not in {year, year - 1}
                or end > published.date()
                or not isfinite(profit)
                or not isfinite(equity)
                or equity <= 0
                or (debt is not None and (not isfinite(debt) or debt < 0))
            ):
                raise ValueError("invalid reviewed annual-report values")
            result[symbol].append(
                AnnualQualityFacts(
                    isin,
                    end,
                    available,
                    profit,
                    equity,
                    None if debt is None else debt / equity,
                )
            )
    return {symbol: tuple(facts) for symbol, facts in result.items()}


def _report_pdf(body: bytes) -> tuple[bytes, str | None]:
    cap = 24_000_000
    if body.startswith(b"%PDF") and len(body) <= cap:
        return body, None
    if not body.startswith(b"PK") or len(body) > cap:
        raise FundamentalsFetchError("REPORT_FORMAT_UNSUPPORTED")
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as package:
            members = package.infolist()
            if len(members) > 20:
                raise FundamentalsFetchError("REPORT_BUNDLE_AMBIGUOUS")
            pdfs = sorted(
                (
                    member
                    for member in members
                    if member.filename.casefold().endswith(".pdf")
                ),
                key=lambda member: member.file_size,
                reverse=True,
            )
            # A dominant PDF plus small filing letters is repeatable; comparable
            # documents need review rather than choosing between statement bases.
            if (
                not pdfs
                or len({member.filename for member in pdfs}) != len(pdfs)
                or (len(pdfs) > 1 and pdfs[0].file_size < 2 * pdfs[1].file_size)
            ):
                raise FundamentalsFetchError("REPORT_BUNDLE_AMBIGUOUS")
            if not 0 < pdfs[0].file_size <= cap or pdfs[0].flag_bits & 1:
                raise FundamentalsFetchError("REPORT_BUNDLE_UNSUPPORTED")
            with package.open(pdfs[0]) as stream:
                data = stream.read(cap + 1)
            if len(data) > cap or not data.startswith(b"%PDF"):
                raise FundamentalsFetchError("REPORT_FORMAT_UNSUPPORTED")
            return data, pdfs[0].filename
    except (RuntimeError, zipfile.BadZipFile, NotImplementedError) as exc:
        if isinstance(exc, FundamentalsFetchError):
            raise
        raise FundamentalsFetchError("REPORT_BUNDLE_UNSUPPORTED") from exc


def fetch_retained_annual_report(  # noqa: C901 - enforce historical source and archive limits
    inventory: Path,
    symbol: str,
    year: int,
    *,
    transport: HttpTransport,
) -> dict[str, Any]:
    """Fetch one dated report from the immutable NSE listing already in the cache."""
    if not _SYMBOL_RE.fullmatch(symbol) or not 1900 < year < 2100:
        raise FundamentalsFetchError("INVALID_REPORT_KEY")
    path = inventory / "annual_pdf" / f"{symbol}.json"
    if not path.is_file():
        raise FundamentalsFetchError("REPORT_LIST_UNAVAILABLE")
    packet = json.loads(path.read_bytes())
    if packet.get("status") != 200:
        raise FundamentalsFetchError("REPORT_LIST_UNAVAILABLE")
    raw = str(packet["raw_response"])
    if _sha256(raw.encode()) != packet["sha256"]:
        raise FundamentalsFetchError("REPORT_LIST_DIGEST_MISMATCH")
    rows = [row for row in json.loads(raw)["data"] if str(row.get("toYr")) == str(year)]
    if not rows:
        raise FundamentalsFetchError("REPORT_NOT_LISTED")
    if len(rows) != 1:
        raise FundamentalsFetchError("REPORT_VERSIONS_AMBIGUOUS")
    row = rows[0]
    published = public_filing_time(
        row.get("disseminationDateTime"), row.get("broadcast_dttm")
    )
    if published is None or published.year < year:
        raise FundamentalsFetchError("REPORT_PUBLICATION_UNVERIFIED")
    url = str(row.get("fileName") or "")
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.hostname not in ALLOWED_XBRL_HOSTS
        or parts.username is not None
        or parts.password is not None
        or not re.fullmatch(
            r"/annual_reports/[A-Za-z0-9_.&-]+\.(?:pdf|zip)", parts.path, flags=re.I
        )
    ):
        raise FundamentalsFetchError("REPORT_URL_NOT_ALLOWED")
    try:
        response = transport.get(url, dict(_HEADERS))
    except HttpResponseBodyTooLarge as exc:
        raise FundamentalsFetchError("REPORT_BODY_TOO_LARGE") from exc
    except HttpTransportError as exc:
        raise FundamentalsFetchError("REPORT_TRANSPORT_FAILED") from exc
    if response.status_code != 200:
        raise FundamentalsFetchError(f"REPORT_HTTP_{response.status_code}")
    pdf, member = _report_pdf(response.body)
    target = inventory / "historical_pdf_bridge" / f"{symbol}-{year}.pdf"
    status, sha256 = _store_bytes(target, pdf)
    return {
        "status": status,
        "url": url,
        "list_response_sha256": packet["sha256"],
        "published_at_ist": published.isoformat(),
        "bundle_sha256": _sha256(response.body),
        "pdf_sha256": sha256,
        "member": member,
        "bytes": len(pdf),
    }


def _inventory_fiscal_year(
    surface: str, row: dict[str, Any]
) -> tuple[int, bool] | None:
    try:
        if surface == "legacy":
            if (row.get("audited"), row.get("consolidated")) != (
                "Audited",
                "Consolidated",
            ):
                return None
            year = datetime.strptime(row["toDate"], "%d-%b-%Y").year
            attachment = str(row.get("xbrl") or "").lower().endswith(".xml")
        elif surface == "integrated":
            if (row.get("audited"), row.get("consolidated")) != (
                "Audited",
                "Consolidated",
            ):
                return None
            end = datetime.strptime(row["qe_Date"], "%d-%b-%Y")
            if (end.month, end.day) != (3, 31):
                return None
            year = end.year
            attachment = str(row.get("xbrl") or "").lower().endswith(".xml")
        else:
            if (
                surface == "annual_xbrl"
                and row.get("submission_type") != "Consolidated"
            ):
                return None
            year = int(row["toYr"])
            attachment = (
                str(row.get("fileName") or "")
                .lower()
                .endswith((".pdf", ".xml", ".zip"))
            )
    except (KeyError, TypeError, ValueError):
        return None
    return year, attachment


def _annual_report_dated(row: dict[str, Any], fiscal_year: int) -> bool:
    try:
        times = tuple(
            datetime.strptime(row[field], "%d-%b-%Y %H:%M:%S")
            for field in ("broadcast_dttm", "disseminationDateTime")
        )
    except (KeyError, TypeError, ValueError):
        return False
    return all(stamp.year >= fiscal_year for stamp in times)


def filing_inventory_audit(root: Path) -> dict[str, Any]:  # noqa: C901 - aggregate independent evidence sources
    """Summarize retained exchange list and attachment evidence without network I/O."""
    cohort_path = root / "cohort.json"
    cohort = json.loads(cohort_path.read_bytes())
    surfaces = {}
    annual: dict[int, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for surface in ("legacy", "annual_pdf", "annual_xbrl", "integrated"):
        counts: Counter[str] = Counter()
        receipt_hashes: list[str] = []
        for path in sorted((root / surface).glob("*.json")):
            raw = path.read_bytes()
            receipt_hashes.append(_sha256(raw))
            item = json.loads(raw)
            if item.get("status") != 200:
                counts[f"unavailable_{item.get('status', 'transport')}"] += 1
                continue
            body = item["raw_response"]
            if _sha256(body.encode()) != item["sha256"]:
                raise ValueError("inventory response digest mismatch")
            response = json.loads(body)
            rows = response if surface == "legacy" else response["data"]
            if len(rows) != item["row_count"]:
                raise ValueError("inventory response row count mismatch")
            if surface in {"legacy", "integrated"} and any(
                row.get("symbol") != path.stem for row in rows
            ):
                raise ValueError("inventory response symbol mismatch")
            counts["nonempty" if rows else "empty"] += 1
            if item.get("total_count") is not None and item["total_count"] > len(rows):
                counts["truncated"] += 1
            for row in rows:
                listed = _inventory_fiscal_year(surface, row)
                if listed is None:
                    continue
                year, attachment = listed
                annual[year][f"{surface}_listed"].add(path.stem)
                if attachment:
                    annual[year][f"{surface}_attachment"].add(path.stem)
                    if surface in {
                        "annual_pdf",
                        "annual_xbrl",
                    } and _annual_report_dated(row, year):
                        annual[year][f"{surface}_dated_attachment"].add(path.stem)
        surfaces[surface] = {
            **dict(counts),
            "requests_retained": len(receipt_hashes),
            "receipt_set_sha256": _sha256("".join(receipt_hashes).encode()),
        }
    source_root = root / "verified-filings"
    extraction_rows: dict[int, Counter[str]] = defaultdict(Counter)
    fetch_status: Counter[str] = Counter()
    for path in sorted(source_root.glob("*/fetch-manifest.json")):
        symbol = path.parent.name
        for item in json.loads(path.read_bytes())["items"]:
            if item["kind"] == "xbrl":
                status = item["error_code"] or item["status"]
                if item["url"].endswith("/-"):
                    status = "MISSING_ATTACHMENT_PLACEHOLDER"
                fetch_status[status] += 1
        for end, result in retained_annual_extractions(source_root, symbol):
            row = annual[end.year]
            extraction_rows[end.year][result.status] += 1
            for field in result.missing_fields:
                extraction_rows[end.year][f"missing_{field}"] += 1
                row[f"missing_{field}"].add(symbol)
            if result.fact is not None:
                row["legacy_verified_profit_equity"].add(symbol)
            if result.status == "FACTS_VERIFIED":
                row["legacy_fields_complete"].add(symbol)
    alternatives = root / "alternate_probes" / "receipt.json"
    pdf_checks = root / "alternate_probes" / "pdf_verification.json"
    legacy_mirror = root / "alternate_probes" / "legacy_mirror_receipt.json"
    documents = root / "legacy_document_receipt.json"
    return {
        "cohort": {key: val for key, val in cohort.items() if key != "roster"},
        "snapshot_eq_names": len(cohort["roster"]),
        "cohort_sha256": _sha256(cohort_path.read_bytes()),
        "surfaces": surfaces,
        "annual": {
            year: {
                "unique_tickers": {
                    key: len(values) for key, values in sorted(annual[year].items())
                },
                "legacy_document_rows": dict(sorted(extraction_rows[year].items())),
            }
            for year in range(2012, 2027)
        },
        "legacy_document_capture": json.loads(documents.read_bytes())
        if documents.is_file()
        else {},
        "legacy_document_capture_classified": dict(fetch_status),
        "alternate_probes": json.loads(alternatives.read_bytes())
        if alternatives.is_file()
        else {},
        "pdf_checks": json.loads(pdf_checks.read_bytes())
        if pdf_checks.is_file()
        else {},
        "legacy_mirror": {
            "receipt_sha256": _sha256(legacy_mirror.read_bytes()),
            "statuses": dict(
                Counter(
                    str(row.get("status", row.get("error")))
                    for row in json.loads(legacy_mirror.read_bytes())
                )
            ),
        }
        if legacy_mirror.is_file()
        else {},
    }
