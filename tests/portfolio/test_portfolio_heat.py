"""Plan 91 / PRD Slice 1: portfolio heat, GTT audit, sizing bridge (tests-first)."""

from __future__ import annotations

import ast
import json
from decimal import Decimal
from pathlib import Path

import pytest

from swing_trading_ai_assistant.market_data import cli as market_cli
from swing_trading_ai_assistant.portfolio import cli as cli_module
from swing_trading_ai_assistant.portfolio.heat import (
    build_heat_payload,
    compute_candidate_sizing,
    latest_freshness,
    load_heat_artifact,
)
from swing_trading_ai_assistant.portfolio.records import (
    GttRecord,
    GttSnapshot,
    HoldingRow,
    HoldingsSnapshot,
    Section,
)


def _holding(
    symbol: str = "AAA-EQ",
    *,
    quantity: str = "100",
    t1: str = "0",
    avg: str = "90.00",
    last: str = "100.00",
    token: str | None = "111",  # noqa: S107 - synthetic symbol token
    isin: str | None = "INE000A01001",
    exchange: str | None = "NSE",
) -> HoldingRow:
    qty = Decimal(quantity)
    t1d = Decimal(t1)
    avgd = Decimal(avg)
    lastd = Decimal(last)
    return HoldingRow(
        symbol=symbol,
        quantity=qty,
        t1_quantity=t1d,
        average_price=avgd,
        last_price=lastd,
        previous_close=lastd,
        invested=(qty + t1d) * avgd,
        current=(qty + t1d) * lastd,
        pnl=(qty + t1d) * (lastd - avgd),
        pnl_pct=Decimal("0"),
        day_change=None,
        day_pct=None,
        exchange=exchange,
        symbol_token=token,
        isin=isin,
    )


def _holdings(*rows: HoldingRow) -> HoldingsSnapshot:
    # Adapter semantics (angel_one.py): snapshot totals use SETTLED qty only.
    current = sum((r.quantity * r.last_price for r in rows), Decimal("0"))
    invested = sum((r.quantity * r.average_price for r in rows), Decimal("0"))
    return HoldingsSnapshot(
        rows=tuple(rows),
        invested=invested,
        current=current,
        overall_pnl=current - invested,
        overall_pnl_pct=None,
        day_change=None,
        day_change_pct=None,
        limitations=(),
        retrieved_at="2026-12-11T10:00:00+00:00",
    )


def _gtt(
    rule_id: str = "1",
    *,
    symbol: str = "AAA",
    token: str | None = "111",  # noqa: S107 - synthetic symbol token
    gtt_type: str | None = "SINGLE",
    trigger: str = "95.00",
    stoploss_trigger: str | None = None,
    qty: str = "100",
    status: str | None = "NEW",
    side: str = "SELL",
    exchange: str = "NSE",
) -> GttRecord:
    return GttRecord(
        rule_id=rule_id,
        symbol=symbol,
        exchange=exchange,
        symbol_token=token,
        side=side,
        product_type="DELIVERY",
        gtt_type=gtt_type,
        quantity=Decimal(qty),
        disclosed_quantity=None,
        price=Decimal(trigger),
        trigger_price=Decimal(trigger),
        stoploss_price=None,
        stoploss_trigger_price=Decimal(stoploss_trigger) if stoploss_trigger else None,
        status=status,
        created_at=None,
        updated_at=None,
        expires_at=None,
    )


def _gtt_snapshot(*rows: GttRecord) -> GttSnapshot:
    return GttSnapshot(
        rows=tuple(rows), limitations=(), retrieved_at="2026-12-11T10:00:00+00:00"
    )


def _payload(holdings, gtt, **overrides):
    kwargs = {
        "sector_map": {"AAA": "Financial Services"},
        "event_isins": frozenset(),
        "event_symbols": frozenset(),
        "freshness": {"state": "FRESH"},
        "retrieved_at": "2026-12-11T10:00:00+00:00",
    }
    kwargs.update(overrides)
    return build_heat_payload(holdings, gtt, **kwargs)


def _row(payload, symbol="AAA-EQ"):
    rows = {r["symbol"]: r for r in payload["holdings"]}
    return rows[symbol]


# --- GTT matching & classification -----------------------------------------


def test_protected_single_by_token():
    payload = _payload(_holdings(_holding()), _gtt_snapshot(_gtt()))
    row = _row(payload)
    assert row["coverage_status"] == "PROTECTED"
    assert row["gtt_classification"] == "PROTECTIVE"
    assert row["protective_stop_inr"] == 95.0
    assert row["covered_qty"] == 100.0
    assert row["uncovered_qty"] == 0.0
    assert row["open_risk_inr"] == 500.0  # (100-95)*100
    assert row["entry_risk_inr"] == 0.0  # avg 90 < stop 95 -> max(0,...) guard below
    # entry_risk: (avg-stop) negative -> 0 by construction


def test_entry_risk_positive_when_avg_above_stop():
    payload = _payload(_holdings(_holding(avg="98.00")), _gtt_snapshot(_gtt()))
    row = _row(payload)
    assert row["entry_risk_inr"] == 300.0  # (98-95)*100


def test_symbol_fallback_strips_eq_when_token_missing():
    payload = _payload(
        _holdings(_holding(token=None)),
        _gtt_snapshot(_gtt(token=None, symbol="AAA")),
    )
    assert _row(payload)["coverage_status"] == "PROTECTED"


def test_target_limit_only_when_trigger_at_or_above_last():
    payload = _payload(_holdings(_holding()), _gtt_snapshot(_gtt(trigger="100.00")))
    row = _row(payload)
    assert row["coverage_status"] == "UNPROTECTED_NO_GTT"
    assert row["gtt_classification"] == "TARGET_LIMIT_ONLY"
    assert row["protective_stop_inr"] is None


def test_oco_uses_stoploss_trigger():
    payload = _payload(
        _holdings(_holding()),
        _gtt_snapshot(_gtt(gtt_type="OCO", trigger="150.00", stoploss_trigger="92.00")),
    )
    row = _row(payload)
    assert row["coverage_status"] == "PROTECTED"
    assert row["protective_stop_inr"] == 92.0


def test_oco_stoploss_above_last_is_not_protective():
    payload = _payload(
        _holdings(_holding()),
        _gtt_snapshot(
            _gtt(gtt_type="OCO", trigger="150.00", stoploss_trigger="120.00")
        ),
    )
    row = _row(payload)
    assert row["coverage_status"] == "UNPROTECTED_NO_GTT"
    assert row["gtt_classification"] == "TARGET_LIMIT_ONLY"


def test_unknown_status_fails_closed():
    payload = _payload(_holdings(_holding()), _gtt_snapshot(_gtt(status="NEW2")))
    row = _row(payload)
    assert row["coverage_status"] == "UNPROTECTED_UNKNOWN_GTT"
    assert row["gtt_classification"] == "UNKNOWN"


def test_unknown_type_fails_closed():
    payload = _payload(_holdings(_holding()), _gtt_snapshot(_gtt(gtt_type="XYZ")))
    row = _row(payload)
    assert row["coverage_status"] == "UNPROTECTED_UNKNOWN_GTT"


def test_cancelled_rule_ignored_not_unknown():
    payload = _payload(_holdings(_holding()), _gtt_snapshot(_gtt(status="CANCELLED")))
    row = _row(payload)
    assert row["coverage_status"] == "UNPROTECTED_NO_GTT"
    assert row["gtt_classification"] == "NONE"


def test_partial_coverage():
    payload = _payload(_holdings(_holding()), _gtt_snapshot(_gtt(qty="40")))
    row = _row(payload)
    assert row["coverage_status"] == "PARTIALLY_PROTECTED_GTT"
    assert row["covered_qty"] == 40.0
    assert row["uncovered_qty"] == 60.0
    assert row["unprotected_notional_inr"] == 6000.0
    assert row["open_risk_inr"] == 200.0


def test_duplicate_gtts_capped_at_held():
    payload = _payload(
        _holdings(_holding()),
        _gtt_snapshot(_gtt("1", qty="80"), _gtt("2", qty="80")),
    )
    row = _row(payload)
    assert row["covered_qty"] == 100.0
    assert row["coverage_status"] == "PROTECTED"


def test_t1_quantity_included_once():
    payload = _payload(
        _holdings(_holding(quantity="90", t1="10")), _gtt_snapshot(_gtt(qty="90"))
    )
    row = _row(payload)
    assert row["quantity"] == 90.0
    assert row["t1_quantity"] == 10.0
    assert row["covered_qty"] == 90.0
    assert row["coverage_status"] == "PARTIALLY_PROTECTED_GTT"


def test_buy_side_rule_never_protects():
    payload = _payload(_holdings(_holding()), _gtt_snapshot(_gtt(side="BUY")))
    assert _row(payload)["coverage_status"] == "UNPROTECTED_NO_GTT"


# --- Summary, cash basis, sectors, events, shocks ---------------------------


def test_cash_unavailable_labels_holdings_basis():
    payload = _payload(_holdings(_holding()), _gtt_snapshot(_gtt()))
    summary = payload["summary"]
    assert summary["cash_state"] == "CASH_UNAVAILABLE"
    assert summary["account_equity_inr"] is None
    assert summary["equity_basis"] == "HOLDINGS_VALUE_BASIS"
    assert summary["holdings_value_inr"] == 10000.0
    assert summary["protected_heat_inr"] == 500.0
    assert summary["protected_heat_pct"] == 5.0  # of holdings basis, labelled
    assert summary["remaining_heat_budget_inr"] is None  # no basis w/o cash/equity


def test_cash_available_uses_total_equity():
    payload = _payload(
        _holdings(_holding()), _gtt_snapshot(_gtt()), cash_inr=Decimal("10000")
    )
    summary = payload["summary"]
    assert summary["cash_state"] == "AVAILABLE"
    assert summary["account_equity_inr"] == 20000.0
    assert summary["equity_basis"] == "TOTAL_EQUITY"
    assert summary["protected_heat_pct"] == 2.5
    assert summary["remaining_deployable_cash_inr"] == 10000.0


def test_sector_unmapped_labelled_never_guessed():
    payload = _payload(_holdings(_holding()), _gtt_snapshot(_gtt()), sector_map={})
    row = _row(payload)
    assert row["industry"] is None
    assert row["industry_status"] == "INDUSTRY_UNAVAILABLE"
    assert payload["sector_counts"] == {"INDUSTRY_UNAVAILABLE": 1}


def test_sector_lookup_strips_eq_suffix():
    payload = _payload(_holdings(_holding(symbol="AAA-EQ")), _gtt_snapshot(_gtt()))
    assert _row(payload)["industry"] == "Financial Services"


def test_event_alert_by_isin_and_symbol():
    by_isin = _payload(
        _holdings(_holding()),
        _gtt_snapshot(_gtt()),
        event_isins=frozenset({"INE000A01001"}),
    )
    assert _row(by_isin)["event_notice_alert"] is True
    by_symbol = _payload(
        _holdings(_holding()),
        _gtt_snapshot(_gtt()),
        event_symbols=frozenset({"AAA"}),
    )
    assert _row(by_symbol)["event_notice_alert"] is True
    quiet = _payload(_holdings(_holding()), _gtt_snapshot(_gtt()))
    assert _row(quiet)["event_notice_alert"] is False


def test_shock_scenarios():
    payload = _payload(_holdings(_holding()), _gtt_snapshot())
    shocks = {s["scenario"]: s for s in payload["shocks"]}
    assert shocks["WORST_HOLDING_MINUS_10PCT"]["impact_inr"] == 1000.0
    assert shocks["UNPROTECTED_GAP_MINUS_15PCT"]["impact_inr"] == 1500.0


def test_freshness_passthrough_and_stale_label():
    stale = _payload(
        _holdings(_holding()),
        _gtt_snapshot(_gtt()),
        freshness={"state": "STALE", "store_last_session": "2026-12-08"},
    )
    assert stale["freshness"]["state"] == "STALE_MARKET_EVIDENCE"


def test_empty_holdings_is_valid_zero_state():
    payload = _payload(_holdings(), _gtt_snapshot())
    assert payload["summary"]["holdings"] == 0
    assert payload["summary"]["protected_heat_inr"] == 0.0


# --- Sizing helper ----------------------------------------------------------


def test_sizing_risk_cap_binds():
    out = compute_candidate_sizing(
        entry_inr=Decimal("100"),
        stop_inr=Decimal("95"),
        risk_budget_inr=Decimal("1000"),
        remaining_cash_inr=Decimal("100000"),
        adv20_turnover_inr=Decimal("100000000"),
    )
    assert out["shares"] == 200  # 1000 / 5
    assert out["deployed_inr"] == 20000.0
    assert out["risk_inr"] == 1000.0
    assert out["cap_binding"] == "RISK"


def test_sizing_cash_cap_binds():
    out = compute_candidate_sizing(
        entry_inr=Decimal("100"),
        stop_inr=Decimal("95"),
        risk_budget_inr=Decimal("100000"),
        remaining_cash_inr=Decimal("5000"),
        adv20_turnover_inr=None,
    )
    assert out["shares"] == 50
    assert out["cap_binding"] == "CASH"
    assert "LIQUIDITY_UNAVAILABLE" in out["labels"]


def test_sizing_adv20_cap_binds():
    out = compute_candidate_sizing(
        entry_inr=Decimal("100"),
        stop_inr=Decimal("95"),
        risk_budget_inr=Decimal("100000"),
        remaining_cash_inr=None,
        adv20_turnover_inr=Decimal("1000000"),  # 1% = 10000 -> 100 shares
    )
    assert out["shares"] == 100
    assert out["cap_binding"] == "ADV20"
    assert "CASH_UNAVAILABLE" in out["labels"]


def test_sizing_stop_not_below_entry():
    out = compute_candidate_sizing(
        entry_inr=Decimal("100"),
        stop_inr=Decimal("100"),
        risk_budget_inr=Decimal("1000"),
        remaining_cash_inr=Decimal("100000"),
        adv20_turnover_inr=None,
    )
    assert out["shares"] == 0
    assert "STOP_NOT_BELOW_ENTRY" in out["labels"]


# --- Artifact loader --------------------------------------------------------


def test_load_heat_artifact_roundtrip(tmp_path: Path):
    payload = _payload(_holdings(_holding()), _gtt_snapshot(_gtt()))
    path = tmp_path / "heat.json"
    path.write_text(json.dumps(payload))
    loaded, warning = load_heat_artifact(path)
    assert warning is None
    assert loaded is not None
    assert loaded["schema"] == "portfolio-heat@v1"
    assert loaded["summary"]["holdings"] == 1


@pytest.mark.parametrize(
    "content",
    ["not json", json.dumps({"schema": "other@v1"}), json.dumps([1, 2])],
)
def test_load_heat_artifact_never_raises(tmp_path: Path, content: str):
    path = tmp_path / "heat.json"
    path.write_text(content)
    loaded, warning = load_heat_artifact(path)
    assert loaded is None
    assert warning is not None


def test_load_heat_artifact_missing_file(tmp_path: Path):
    loaded, warning = load_heat_artifact(tmp_path / "nope.json")
    assert loaded is None
    assert warning is not None


# --- CLI wiring (one login, holdings+gtt) -----------------------------------


class _FakeHeatClient:
    broker = "ANGEL_ONE"
    capabilities = frozenset({Section.HOLDINGS, Section.GTT})
    authenticated_client_code = None
    logins = 0

    def __init__(self) -> None:
        self.holdings_calls = 0
        self.gtt_calls = 0

    def login(self) -> None:
        type(self).logins += 1

    def holdings(self):
        self.holdings_calls += 1
        return _holdings(_holding())

    def gtt_rules(self):
        self.gtt_calls += 1
        return _gtt_snapshot(_gtt())


def test_cli_heat_one_login_json(monkeypatch, tmp_path, capsys):
    account = type("Account", (), {"account_id": "angel-main", "broker": "ANGEL_ONE"})()
    client = _FakeHeatClient()
    _FakeHeatClient.logins = 0

    def _open(root, account_id):
        client.login()  # real _open_client logs in exactly once
        return account, client

    monkeypatch.setattr(cli_module, "_open_client", _open)
    monkeypatch.setattr(
        cli_module, "load_sector_map", lambda root: {"AAA": "Financial Services"}
    )
    code = cli_module.main(
        [
            "heat",
            "--storage-root",
            str(tmp_path),
            "--account",
            "angel-main",
            "--output",
            "json",
        ]
    )
    assert code == 0
    assert _FakeHeatClient.logins == 1
    assert client.holdings_calls == 1
    assert client.gtt_calls == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == "portfolio-heat@v1"
    assert payload["holdings"][0]["coverage_status"] == "PROTECTED"
    assert payload["summary"]["cash_state"] == "CASH_UNAVAILABLE"


def test_premarket_cli_attaches_heat_artifact(monkeypatch, tmp_path, capsys):
    captured: dict[str, object] = {}

    def fake_write(root, session, *, watchlist_file, generated_at, portfolio_heat=None):
        captured["heat"] = portfolio_heat
        return {"status": "GENERATED"}, tmp_path / "premarket.json"

    monkeypatch.setattr(market_cli, "write_premarket_brief", fake_write)
    heat_path = tmp_path / "heat.json"
    heat_path.write_text(
        json.dumps(_payload(_holdings(_holding()), _gtt_snapshot(_gtt())))
    )
    args = market_cli.build_parser().parse_args(
        [
            "premarket-brief",
            "--storage-root",
            str(tmp_path),
            "--for-session",
            "2026-12-11",
            "--portfolio-heat-json",
            str(heat_path),
            "--output",
            "json",
        ]
    )
    code = market_cli._run_premarket_brief_command(args)
    assert code == 0
    heat = captured["heat"]
    assert isinstance(heat, dict)
    assert heat["status"] == "OK"
    assert "holdings" not in heat  # summary-only embed, never full holdings
    assert heat["summary"]["holdings"] == 1
    assert heat["unprotected_symbols"] == []
    assert json.loads(capsys.readouterr().out)["status"] == "GENERATED"


def test_premarket_cli_malformed_heat_degrades(monkeypatch, tmp_path):
    captured: dict[str, object] = {}

    def fake_write(root, session, *, watchlist_file, generated_at, portfolio_heat=None):
        captured["heat"] = portfolio_heat
        return {"status": "GENERATED"}, tmp_path / "premarket.json"

    monkeypatch.setattr(market_cli, "write_premarket_brief", fake_write)
    bad = tmp_path / "heat.json"
    bad.write_text(
        '{"schema": "portfolio-heat@v1", "summary": {"x": NaN}, "holdings": []}'
    )
    args = market_cli.build_parser().parse_args(
        [
            "premarket-brief",
            "--storage-root",
            str(tmp_path),
            "--for-session",
            "2026-12-11",
            "--portfolio-heat-json",
            str(bad),
            "--output",
            "json",
        ]
    )
    assert market_cli._run_premarket_brief_command(args) == 0
    assert captured["heat"] == {
        "status": "UNAVAILABLE",
        "warning": "HEAT_ARTIFACT_INVALID",
    }


def test_t1_summary_basis_includes_t1_value():
    payload = _payload(
        _holdings(_holding(quantity="90", t1="10")),
        _gtt_snapshot(_gtt(qty="100")),
        cash_inr=Decimal("10000"),
    )
    summary = payload["summary"]
    assert summary["holdings_value_inr"] == 10000.0  # (90+10)*100, T1 included
    assert summary["account_equity_inr"] == 20000.0
    assert summary["remaining_deployable_cash_inr"] == 10000.0


def test_account_equity_override_precedence():
    payload = _payload(
        _holdings(_holding()),
        _gtt_snapshot(_gtt()),
        cash_inr=Decimal("5000"),
        account_equity_inr=Decimal("30000"),
    )
    summary = payload["summary"]
    assert summary["account_equity_inr"] == 30000.0
    assert summary["remaining_deployable_cash_inr"] == 20000.0


def test_partial_plus_unknown_limitation_and_classification():
    payload = _payload(
        _holdings(_holding()),
        _gtt_snapshot(_gtt("1", qty="40"), _gtt("2", status="NEW2")),
    )
    row = _row(payload)
    assert row["coverage_status"] == "PARTIALLY_PROTECTED_GTT"
    assert row["gtt_classification"] == "UNKNOWN"
    assert "GTT_STATUS_UNKNOWN" in payload["limitations"]


def test_freshness_unknown_and_latest_key():
    payload = _payload(
        _holdings(_holding()),
        _gtt_snapshot(_gtt()),
        freshness={
            "state": "UNKNOWN",
            "store_last_session": "2026-12-08",
            "expected_session": "2026-12-09",
        },
    )
    assert payload["freshness"]["state"] == "UNAVAILABLE"
    assert payload["freshness"]["latest_retained_session"] == "2026-12-08"


def test_event_context_unavailable_limitation():
    payload = _payload(
        _holdings(_holding()),
        _gtt_snapshot(_gtt()),
        event_context_available=False,
    )
    assert "EVENT_CONTEXT_UNAVAILABLE" in payload["limitations"]


def test_load_artifact_rejects_nested_nan_overflow_shallow(tmp_path: Path):
    cases = [
        "[" * 5000 + "]" * 5000,
        '{"schema": "portfolio-heat@v1", "summary": {"holdings_value_inr": NaN}, "holdings": []}',
        '{"schema": "portfolio-heat@v1", "summary": {"holdings_value_inr": 1e999}, "holdings": []}',
        '{"schema": "portfolio-heat@v1", "summary": {}, "holdings": []}',
        '{"schema": "portfolio-heat@v1", "summary": {"holdings_value_inr": 1}, "holdings": [1]}',
    ]
    for index, content in enumerate(cases):
        path = tmp_path / f"bad{index}.json"
        path.write_text(content)
        loaded, warning = load_heat_artifact(path)
        assert loaded is None, content[:40]
        assert warning is not None


def test_sizing_adv_sensitivity_monotonic():
    shares = []
    for pct in ("0.5", "1.0", "2.0"):
        out = compute_candidate_sizing(
            entry_inr=Decimal("100"),
            stop_inr=Decimal("95"),
            risk_budget_inr=Decimal("1000000"),
            remaining_cash_inr=None,
            adv20_turnover_inr=Decimal("1000000"),
            adv20_participation_pct=Decimal(pct),
        )
        assert out["cap_binding"] == "ADV20"
        shares.append(out["shares"])
    assert shares == [50, 100, 200]


def test_latest_freshness_picks_latest_file(tmp_path: Path):
    daily = tmp_path / "daily-scan"
    daily.mkdir(parents=True)
    (daily / "benchmark-freshness-2026-12-14.json").write_text(
        json.dumps({"state": "FRESH", "store_last_session": "2026-12-08"})
    )
    (daily / "benchmark-freshness-2026-12-15.json").write_text(
        json.dumps({"state": "STALE", "store_last_session": "2026-12-09"})
    )
    result = latest_freshness(tmp_path)
    assert result["state"] == "STALE"
    assert result["store_last_session"] == "2026-12-09"


def test_cli_heat_negative_cash_rejected(monkeypatch, tmp_path, capsys):
    code = cli_module.main(
        [
            "heat",
            "--storage-root",
            str(tmp_path),
            "--account",
            "angel-main",
            "--cash-inr",
            "-5",
            "--output",
            "json",
        ]
    )
    assert code == 2


def test_cli_heat_gtt_unsupported(monkeypatch, tmp_path):
    account = type("Account", (), {"account_id": "x", "broker": "ANGEL_ONE"})()
    client = _FakeHeatClient()
    client.capabilities = frozenset({Section.HOLDINGS})
    monkeypatch.setattr(
        cli_module, "_open_client", lambda root, account_id: (account, client)
    )
    code = cli_module.main(
        [
            "heat",
            "--storage-root",
            str(tmp_path),
            "--account",
            "x",
            "--output",
            "json",
        ]
    )
    assert code == 1


def test_cli_heat_second_broker_stub(monkeypatch, tmp_path, capsys):
    account = type("Account", (), {"account_id": "z-main", "broker": "ZERODHA"})()
    client = _FakeHeatClient()
    monkeypatch.setattr(
        cli_module,
        "_open_client",
        lambda root, account_id: (account, client),
    )
    monkeypatch.setattr(cli_module, "load_sector_map", lambda root: {"AAA": "FS"})
    code = cli_module.main(
        [
            "heat",
            "--storage-root",
            str(tmp_path),
            "--account",
            "z-main",
            "--output",
            "json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["broker"] == "ZERODHA"
    assert payload["holdings"][0]["coverage_status"] == "PROTECTED"


def test_heat_event_sets_integration(monkeypatch, tmp_path):
    monkeypatch.setattr(
        cli_module,
        "_corporate_actions",
        lambda root, today: {"events": [{"isin": "INE000A01001"}]},
    )
    monkeypatch.setattr(
        cli_module,
        "_event_notices",
        lambda root, today: {"notices": [{"symbol": "ZZZ", "isin": "INE9"}]},
    )
    isins, symbols, ok = cli_module._heat_event_sets(tmp_path)
    assert ok is True
    assert isins == frozenset({"INE000A01001", "INE9"})
    assert symbols == frozenset({"ZZZ"})

    def _boom(root, today):
        raise RuntimeError("boom")

    monkeypatch.setattr(cli_module, "_corporate_actions", _boom)
    isins2, symbols2, ok2 = cli_module._heat_event_sets(tmp_path)
    assert ok2 is False
    assert isins2 == frozenset() and symbols2 == frozenset()


def test_broker_decoupling_ast():
    repo = Path(__file__).parents[2]
    files = [
        repo / "src/swing_trading_ai_assistant/portfolio/heat.py",
        repo / "scripts/pass_report.py",
    ]
    files += sorted((repo / "src/swing_trading_ai_assistant/market_data").rglob("*.py"))
    files += sorted(
        (repo / "src/swing_trading_ai_assistant/historical_evaluation").rglob("*.py")
    )
    offenders: list[str] = []
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
        for node in ast.walk(tree):
            values: list[str] = []
            if isinstance(node, ast.Import):
                values = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                values = [node.module or ""]
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                values = [node.value]
            offenders.extend(
                f"{path.relative_to(repo)}:{node.lineno}:{value[:60]}"
                for value in values
                if "angel_one" in value.lower() or "angelone" in value.lower()
            )
    assert offenders == []


def test_generic_trigger_below_last_is_protective():
    payload = _payload(
        _holdings(_holding()),
        _gtt_snapshot(_gtt(gtt_type="GENERIC", trigger="95.00")),
    )
    row = _row(payload)
    assert row["coverage_status"] == "PROTECTED"
    assert row["gtt_classification"] == "PROTECTIVE"
    assert row["protective_stop_inr"] == 95.0
    assert row["open_risk_inr"] == 500.0


def test_generic_trigger_above_last_is_target_only():
    payload = _payload(
        _holdings(_holding()),
        _gtt_snapshot(_gtt(gtt_type="GENERIC", trigger="105.00")),
    )
    row = _row(payload)
    assert row["coverage_status"] == "UNPROTECTED_NO_GTT"
    assert row["gtt_classification"] == "TARGET_LIMIT_ONLY"
    assert row["protective_stop_inr"] is None


def test_exchange_mismatch_rule_does_not_match():
    payload = _payload(
        _holdings(_holding()),
        _gtt_snapshot(_gtt(gtt_type="GENERIC", trigger="95.00", exchange="BSE")),
    )
    row = _row(payload)
    assert row["coverage_status"] == "UNPROTECTED_NO_GTT"
    assert row["gtt_classification"] == "NONE"


def test_multiple_protective_gtt_tranches_compute_weighted_risk():
    payload = _payload(
        _holdings(_holding(quantity="100", avg="96.00", last="100.00")),
        _gtt_snapshot(
            _gtt("1", qty="40", trigger="95.00"),
            _gtt("2", qty="60", trigger="90.00"),
        ),
    )
    row = _row(payload)
    assert row["coverage_status"] == "PROTECTED"
    assert row["covered_qty"] == 100.0
    assert row["uncovered_qty"] == 0.0
    assert row["protective_stop_inr"] == 92.0  # (40*95 + 60*90)/100
    assert row["open_risk_inr"] == 800.0  # 40*(100-95) + 60*(100-90)
    assert row["entry_risk_inr"] == 400.0  # 40*(96-95) + 60*(96-90)


def test_multiple_protective_gtt_tranches_cap_overcoverage_by_closest_stops():
    payload = _payload(
        _holdings(_holding(quantity="100", avg="94.00", last="100.00")),
        _gtt_snapshot(
            _gtt("1", qty="60", trigger="95.00"),
            _gtt("2", qty="60", trigger="90.00"),
        ),
    )
    row = _row(payload)
    assert row["coverage_status"] == "PROTECTED"
    assert row["covered_qty"] == 100.0
    assert row["uncovered_qty"] == 0.0
    assert row["open_risk_inr"] == 700.0  # 60*(100-95) + 40*(100-90)
    assert row["entry_risk_inr"] == 160.0  # 60*max(0,94-95) + 40*(94-90)
