from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from swing_trading_ai_assistant.historical_evaluation import (
    research_profiles as profiles,
)

CORE_DISPLAY = (
    "Swing Growth V3",
    "Swing Growth V4",
    "Fast",
    "Breadth",
    "Defensive",
    "Rank-First Daily",
    "Selective Sizing",
)


def test_core_catalog_has_seven_profiles_and_dynamic_alias() -> None:
    rows = profiles.list_profiles()
    assert len(rows) == 7
    assert tuple(row.id for row in rows) == profiles.CORE_PROFILE_IDS
    assert profiles.CORE_PROFILE_IDS[-1] == "selective-sizing-pooled"
    assert tuple(row.display_name for row in rows) == CORE_DISPLAY
    assert profiles.resolve_profile("dynamic-sizing").id == "selective-sizing-pooled"
    assert profiles.resolve_profile("Dynamic Sizing").id == "selective-sizing-pooled"
    assert all(not row.legacy for row in rows)
    assert "swing-growth-v5" not in {row.id for row in rows}
    legacy = {row.id: row for row in profiles.list_profiles(include_legacy=True)}
    assert legacy["selective-sizing"].legacy
    assert legacy["selective-sizing"].engine_profile == "selective-sizing-rotating"
    assert legacy["buffered-breadth"].display_name == "Buffered Breadth"
    assert legacy["buffered-breadth"].legacy
    assert legacy["swing-growth-v5"].legacy


def test_capabilities_report_unavailable_workflow_or_universe() -> None:
    support = profiles.profile_support("selective-sizing-pooled", "historical_backtest")
    assert support["supported"]
    assert support["universes"] == ["NIFTY_500", "NIFTY_200"]
    missing = profiles.profile_support("selective-sizing-pooled", "live_trading")
    assert not missing["supported"]
    assert "not registered" in missing["reason"]
    scheduled = profiles.profile_support("rank-first-daily", "scheduled_paper_control")
    assert scheduled["universes"] == ["NIFTY_500"]
    assert "only" in scheduled["unavailable"]["NIFTY_200"]
    with pytest.raises(profiles.ProfileError, match="only"):
        profiles.validate_selection(
            "rank-first-daily",
            universe="NIFTY_200",
            workflow="scheduled_paper_control",
        )
    with pytest.raises(profiles.ProfileError, match="unknown research profile"):
        profiles.resolve_profile("does-not-exist")
    with pytest.raises(profiles.ProfileError, match="excluded"):
        profiles.validate_selection(
            "swing-growth-v5", universe="NIFTY_500", workflow="historical_backtest"
        )


@pytest.mark.parametrize("profile_id", profiles.CORE_PROFILE_IDS)
def test_each_core_profile_dispatches_to_real_engine_on_fixture(
    profile_id: str,
) -> None:
    report = profiles.run_profile(profile_id, universe="NIFTY_500", fixture=True)
    assert report["schema"] == "research-profile-run@v1"
    assert report["identity"]["profile"] == profile_id
    expected = (
        "walkforward_eval"
        if profile_id.startswith("swing-growth")
        else "rotation_challenger"
    )
    assert report["engine"] == expected
    assert report["research_only"] is True
    assert report["scheduled_paper_changed"] is False
    assert report["broker_actions"] == []
    result = report["result"]
    assert result["status"] == "FIXTURE_COMPLETE"
    assert result["engine"] == expected


def test_selective_sizing_fixture_is_pooled_single_ledger_not_control() -> None:
    control_result = profiles.run_profile("rank-first-daily", fixture=True)["result"]
    pooled_result = profiles.run_profile("selective-sizing-pooled", fixture=True)[
        "result"
    ]
    control = control_result["metrics"]
    pooled = pooled_result["metrics"]
    assert pooled["ending_equity_inr"] != control["ending_equity_inr"]
    assert pooled_result["nav_digest"] != control_result["nav_digest"]


def test_legacy_rotating_selective_and_buffered_breadth_remain_available() -> None:
    report = profiles.run_profile("buffered-breadth", fixture=True)
    assert report["identity"]["profile"] == "buffered-breadth"
    assert report["result"]["engine"] == "rotation_challenger"
    assert report["result"]["engine_profile"] == "breadth_buffer"
    assert report["result"]["status"] == "FIXTURE_COMPLETE"
    rotating = profiles.run_profile("selective-sizing", fixture=True)
    assert rotating["identity"]["profile"] == "selective-sizing"
    assert rotating["result"]["engine_profile"] == "selective-sizing-rotating"
    assert rotating["result"]["status"] == "FIXTURE_COMPLETE"


def test_config_and_report_identity_survive_save_reopen(tmp_path: Path) -> None:
    config_path = tmp_path / "selector.json"
    saved = profiles.save_config(
        config_path,
        "selective-sizing-pooled",
        universe="NIFTY_200",
        options={"cost_bps": 25},
    )
    assert saved["profile"] == "selective-sizing-pooled"
    reopened = profiles.load_config(config_path)
    assert reopened["profile"] == "selective-sizing-pooled"
    assert reopened["universe"] == "NIFTY_200"
    assert reopened["resolved_profile"] == "selective-sizing-pooled"
    alias_path = tmp_path / "alias.json"
    alias = profiles.save_config(alias_path, "dynamic-sizing")
    assert alias["profile"] == "selective-sizing-pooled"
    assert profiles.load_config(alias_path)["profile"] == "selective-sizing-pooled"
    report = profiles.run_profile("fast", universe="NIFTY_500", fixture=True)
    report_path = tmp_path / "report.json"
    profiles.save_report(report_path, report)
    loaded = profiles.load_report(report_path)
    assert loaded["profile"] == "fast"
    assert loaded["identity"]["profile"] == "fast"
    assert loaded["identity"]["display_name"] == "Fast"
    assert loaded["result"]["status"] == "FIXTURE_COMPLETE"
    tampered = json.loads(report_path.read_text())
    tampered["identity"]["profile"] = "breadth"
    report_path.write_text(json.dumps(tampered))
    with pytest.raises(profiles.ProfileError, match="identity mismatch"):
        profiles.load_report(report_path)


def test_fresh_restart_cli_lists_all_seven_together() -> None:
    repo = Path(__file__).resolve().parents[2]
    env = {"PYTHONPATH": str(repo / "src")}
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "swing_trading_ai_assistant.historical_evaluation.research_profiles_cli",
            "list",
            "--output",
            "json",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["core_profile_ids"] == list(profiles.CORE_PROFILE_IDS)
    assert [row["display_name"] for row in payload["profiles"]] == list(CORE_DISPLAY)
    assert all("workflows" in row for row in payload["profiles"])


def test_fixture_only_rotation_profiles_do_not_advertise_historical_route() -> None:
    for profile_id in (
        "fast",
        "breadth",
        "defensive",
        "buffered-breadth",
        "fast_guard",
        "fast_40",
        "breadth_narrow75",
        "breadth_40",
        "defensive_recovery",
        "defensive_40",
    ):
        support = profiles.profile_support(profile_id, "historical_backtest")
        assert support["supported"] is False
        assert support["universes"] == []
        assert "not routed" in support["reason"]
        with pytest.raises(profiles.ProfileError, match="not routed"):
            profiles.validate_selection(profile_id, universe="NIFTY_500")
    report = profiles.run_profile("fast", fixture=True)
    assert report["result"]["status"] == "FIXTURE_COMPLETE"
    assert report["result"]["effective_settings"]["fixture"] is True
    with pytest.raises(profiles.ProfileError, match="not supported"):
        profiles.run_profile("fast", universe="NIFTY_999", fixture=True)
    with pytest.raises(profiles.ProfileError, match="non-empty string"):
        profiles.resolve_profile(None)  # type: ignore[arg-type]


def test_replay_settings_reject_nondefaults_and_report_effective() -> None:
    with pytest.raises(profiles.ProfileError, match="unsupported cost_bps"):
        profiles.run_profile("selective-sizing-pooled", fixture=True, cost_bps=0)
    with pytest.raises(profiles.ProfileError, match="unsupported capital_inr"):
        profiles.run_profile(
            "selective-sizing-pooled", fixture=True, capital_inr=100_000
        )
    with pytest.raises(profiles.ProfileError, match="do not support options"):
        profiles.run_profile(
            "selective-sizing-pooled", fixture=True, options={"unused": 1}
        )
    standard = profiles.run_profile("selective-sizing-pooled", fixture=True)["result"][
        "effective_settings"
    ]
    assert standard["capital_inr"] == 1_000_000.0
    assert standard["cost_bps"] == 25.0
    assert standard["extra_round_trip_bps"] == 0
    assert standard["mode"] == "synthetic_fixture"
    stress = profiles.run_profile("selective-sizing-pooled", fixture=True, cost_bps=50)[
        "result"
    ]["effective_settings"]
    assert stress["cost_bps"] == 50.0
    assert stress["extra_round_trip_bps"] == 25


def test_historical_replay_reports_effective_settings_and_cost_selection(
    monkeypatch, tmp_path: Path
) -> None:
    profiles._ensure_repo_imports()
    import profile_backtest  # noqa: PLC0415

    seen = {}

    def fake_run(root, *, universes):
        seen["root"] = root
        seen["universes"] = universes
        keys = (
            "rank-first-daily",
            "selective-sizing-pooled",
            "selective-sizing-rotating",
        )
        return {
            "results": {
                universe: {
                    f"{key}@{extra}": {"net_cagr_pct": float(extra + len(key))}
                    for key in keys
                    for extra in (0, 25)
                }
                for universe in universes
            }
        }

    monkeypatch.setattr(profile_backtest.comparison, "run", fake_run)
    standard = profiles.run_profile(
        "selective-sizing-pooled",
        universe="NIFTY_500",
        storage_root=tmp_path,
        cost_bps=25,
        capital_inr=1_000_000,
    )
    assert seen["root"] == tmp_path.resolve()
    assert seen["universes"] == ("NIFTY_500",)
    settings = standard["result"]["effective_settings"]
    assert settings["mode"] == "historical_replay"
    assert settings["capital_inr"] == 1_000_000.0
    assert settings["cost_bps"] == 25.0
    assert settings["extra_round_trip_bps"] == 0
    assert settings["delivery_tariff"] == "angel-one-nse-delivery-2026-12-17"
    assert settings["classification_proxy_exploratory"] is True
    assert "October 2026" in settings["classification_proxy"]
    assert standard["result"]["exploratory_reconstructed_history"] is True
    assert standard["result"]["classification_proxy_exploratory"] is True
    assert standard["result"]["metrics"]["net_cagr_pct"] == float(
        len("selective-sizing-pooled")
    )
    stress = profiles.run_profile(
        "selective-sizing-pooled",
        universe="NIFTY_200",
        storage_root=tmp_path,
        cost_bps=50,
        capital_inr=1_000_000,
    )
    assert stress["result"]["effective_settings"]["extra_round_trip_bps"] == 25
    assert stress["result"]["metrics"]["net_cagr_pct"] == float(
        25 + len("selective-sizing-pooled")
    )
    assert seen["universes"] == ("NIFTY_200",)


def test_walkforward_provider_option_is_forwarded_and_validated(
    monkeypatch, tmp_path: Path
) -> None:
    from swing_trading_ai_assistant.historical_evaluation import (  # noqa: PLC0415
        walkforward_eval as wf,
    )

    captured: dict[str, object] = {}

    def fake_main(argv):
        captured["argv"] = list(argv)
        print(json.dumps({"status": "FAKE_ENGINE_OUTPUT"}))
        return 0

    monkeypatch.setattr(wf, "main", fake_main)
    report = profiles.run_profile(
        "swing-growth-v3",
        universe="NIFTY_500",
        storage_root=tmp_path,
        cost_bps=25,
        capital_inr=1_000_000,
        options={"provider": "upstox"},
    )
    argv = captured["argv"]
    assert isinstance(argv, list)
    assert argv[argv.index("--provider") + 1] == "upstox"
    assert report["result"]["report"] == {"status": "FAKE_ENGINE_OUTPUT"}
    with pytest.raises(profiles.ProfileError, match="unsupported walk-forward"):
        profiles.run_profile(
            "swing-growth-v3",
            universe="NIFTY_500",
            storage_root=tmp_path,
            options={"provider": "not-a-provider"},
        )
    with pytest.raises(profiles.ProfileError, match="do not support options"):
        profiles.run_profile(
            "swing-growth-v3",
            universe="NIFTY_500",
            storage_root=tmp_path,
            options={"ignored": 1},
        )
    with pytest.raises(profiles.ProfileError, match="fixture requires provider"):
        profiles.run_profile(
            "swing-growth-v3", fixture=True, options={"provider": "upstox"}
        )


def test_packaged_rotation_engine_path_is_resolved(monkeypatch, tmp_path: Path) -> None:
    fake_package = tmp_path / "swing_trading_ai_assistant"
    engine = fake_package / "_rotation_engine"
    engine.mkdir(parents=True)
    (engine / "profile_backtest.py").write_text("")
    fake_module = fake_package / "historical_evaluation" / "research_profiles.py"
    fake_module.parent.mkdir()
    fake_module.write_text("")
    monkeypatch.setattr(profiles, "__file__", str(fake_module))
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert profiles._ensure_repo_imports() == engine


def test_packaged_engine_wins_over_decoy_in_wheel_parent(
    monkeypatch, tmp_path: Path
) -> None:
    site = tmp_path / "site"
    package = site / "swing_trading_ai_assistant"
    engine = package / "_rotation_engine"
    engine.mkdir(parents=True)
    (engine / "profile_backtest.py").write_text("MARKER = 'engine'\n")
    decoy = tmp_path / "profile_backtest.py"
    decoy.write_text("MARKER = 'decoy'\n")
    fake_module = package / "historical_evaluation" / "research_profiles.py"
    fake_module.parent.mkdir()
    fake_module.write_text("")
    monkeypatch.setattr(profiles, "__file__", str(fake_module))
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.delitem(sys.modules, "profile_backtest", raising=False)
    try:
        assert profiles._ensure_repo_imports() == engine
        assert sys.path[0] == str(engine)
        assert str(tmp_path) not in sys.path
        imported = profiles.importlib.import_module("profile_backtest")
        assert getattr(imported, "MARKER", None) == "engine"
        assert (
            Path(imported.__file__).resolve()
            == (engine / "profile_backtest.py").resolve()
        )
    finally:
        sys.modules.pop("profile_backtest", None)


def test_rotation_engine_rejects_resolved_module_outside_package(
    monkeypatch, tmp_path: Path
) -> None:
    engine = tmp_path / "_rotation_engine"
    engine.mkdir()
    (engine / "profile_backtest.py").write_text("")
    decoy = tmp_path / "decoy_profile_backtest.py"
    decoy.write_text("")
    monkeypatch.setattr(profiles, "_ensure_repo_imports", lambda: engine)
    monkeypatch.setattr(
        profiles.importlib,
        "import_module",
        lambda _name: SimpleNamespace(__file__=str(decoy)),
    )
    profile = profiles.resolve_profile("selective-sizing-pooled")
    with pytest.raises(profiles.ProfileError, match="resolved outside"):
        profiles._run_rotation(
            profile,
            storage_root=tmp_path,
            universe="NIFTY_500",
            fixture=True,
            cost_bps=25,
            capital_inr=1_000_000,
        )


def test_atomic_write_ignores_predictable_temp_symlink(tmp_path: Path) -> None:
    target = tmp_path / "report.json"
    victim = tmp_path / "victim.txt"
    victim.write_text("keep me")
    predictable = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    predictable.symlink_to(victim)
    profiles._atomic_write(target, {"ok": True})
    assert json.loads(target.read_text()) == {"ok": True}
    assert victim.read_text() == "keep me"
    assert predictable.is_symlink()
    assert target.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "profile_id",
    ("fast", "breadth", "defensive", "rank-first-daily", "selective-sizing-pooled"),
)
def test_fixture_rotation_profiles_expose_canonical_contract(profile_id: str) -> None:
    report = profiles.run_profile(profile_id, universe="NIFTY_500", fixture=True)
    assert report["synthetic"] is True
    assert report["evidence_classification"] == (
        "SYNTHETIC_FIXTURE_NOT_HISTORICAL_EVIDENCE"
    )
    result = report["result"]
    contract = report["performance_contract"]
    assert contract["schema"] == "backtest-performance@v1"
    assert result["performance_contract"] == contract
    assert contract["scope"] == "ACCOUNT"
    assert contract["status"] == "COMPLETE"
    metrics = contract["metrics"]
    legacy = result["metrics"]
    assert metrics["starting_capital_inr"] == pytest.approx(
        legacy["starting_equity_inr"]
    )
    assert metrics["ending_capital_inr"] == pytest.approx(legacy["ending_equity_inr"])
    assert metrics["fees_inr"] == pytest.approx(legacy["fees_inr"])
    assert metrics["fills"] == legacy["fills"]
    assert metrics["closed_trades"] == 0
    assert contract["unavailable"]["win_rate_pct"] == ["NO_TRADES"]
    benchmark = contract["benchmark_relative"]
    assert benchmark["status"] == "UNAVAILABLE"
    assert benchmark["reason"] == "BENCHMARK_UNAVAILABLE"
    provenance = contract["provenance"]
    assert provenance["synthetic"] is True
    assert provenance["fixture"] is True
    assert provenance["evidence_classification"] == (
        "SYNTHETIC_FIXTURE_NOT_HISTORICAL_EVIDENCE"
    )
    assert len(provenance["data_fingerprint"]["sha256"]) == 64
    series = contract["series"]
    assert isinstance(series, dict)
    assert all(
        abs(float(cash) - (float(nav) - float(invested))) <= 0.02
        for nav, invested, cash in zip(
            series["nav_inr"],
            series["invested_inr"],
            series["cash_inr"],
            strict=True,
        )
    )
    # Compatibility keys remain unchanged in the legacy adapter shape.
    assert set(legacy) >= {
        "start",
        "end",
        "sessions",
        "starting_equity_inr",
        "ending_equity_inr",
        "cumulative_return_pct",
        "cagr_pct",
        "max_drawdown_pct",
        "fills",
        "fees_inr",
    }


@pytest.mark.parametrize("profile_id", ("swing-growth-v3", "swing-growth-v4"))
def test_walkforward_fixture_profiles_expose_synthetic_contract(
    profile_id: str,
) -> None:
    report = profiles.run_profile(profile_id, universe="NIFTY_500", fixture=True)
    assert report["synthetic"] is True
    assert report["evidence_classification"] == (
        "SYNTHETIC_FIXTURE_NOT_HISTORICAL_EVIDENCE"
    )
    result = report["result"]
    contract = report["performance_contract"]
    assert result["synthetic"] is True
    assert contract["schema"] == "backtest-performance@v1"
    assert result["performance_contract"] == contract
    provenance = contract["provenance"]
    assert provenance["synthetic"] is True
    assert provenance["fixture"] is True
    assert provenance["evidence_classification"] == (
        "SYNTHETIC_FIXTURE_NOT_HISTORICAL_EVIDENCE"
    )
    assert contract["benchmark_relative"]["status"] == "UNAVAILABLE"
    walk_report = result["report"]
    assert walk_report["schema"] == "swing-walkforward-evaluation@v1"
    strategies = walk_report["strategies"]
    assert strategies
    found_strategy_contract = False
    found_portfolio_contract = False
    for strategy in strategies.values():
        overall = strategy["overall"]
        strategy_contract = overall["performance_contract"]
        assert strategy_contract["scope"] == "STRATEGY_TRADES_ONLY"
        assert strategy_contract["provenance"]["synthetic"] is True
        assert strategy_contract["provenance"]["risk_free"] == {
            "rf_annual_pct": 6.5,
            "rf_basis": "CONFIGURED_ASSUMPTION",
            "basis": "scalar_annual_rate_converted_to_daily",
        }
        assert "legacy" in strategy_contract["provenance"]["risk_free_note"]
        assert len(strategy_contract["provenance"]["data_fingerprint"]["sha256"]) == 64
        found_strategy_contract = True
        portfolio = strategy.get("portfolio")
        if portfolio is not None:
            portfolio_contract = portfolio["performance_contract"]
            assert portfolio_contract["scope"] == "ACCOUNT"
            assert portfolio_contract["provenance"]["synthetic"] is True
            assert (
                portfolio_contract["provenance"]["risk_free"]
                == (strategy_contract["provenance"]["risk_free"])
            )
            assert (
                len(portfolio_contract["provenance"]["data_fingerprint"]["sha256"])
                == 64
            )
            found_portfolio_contract = True
    assert found_strategy_contract
    assert found_portfolio_contract
    if found_portfolio_contract:
        assert contract["scope"] == "ACCOUNT"
    else:
        assert contract["scope"] == "STRATEGY_TRADES_ONLY"


def test_historical_profile_fallback_contract_is_explicit_unavailable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    profiles._ensure_repo_imports()
    import profile_backtest  # noqa: PLC0415

    keys = (
        "rank-first-daily",
        "selective-sizing-pooled",
        "selective-sizing-rotating",
    )

    def fake_run(root, *, universes=("NIFTY_500", "NIFTY_200")):
        assert root == tmp_path.resolve()
        return {
            "results": {
                universe: {
                    f"{key}@{extra}": {"net_cagr_pct": float(extra + len(key))}
                    for key in keys
                    for extra in (0, 25)
                }
                for universe in universes
            }
        }

    monkeypatch.setattr(profile_backtest.comparison, "run", fake_run)
    report = profiles.run_profile(
        "selective-sizing-pooled",
        universe="NIFTY_500",
        storage_root=tmp_path,
        cost_bps=25,
        capital_inr=1_000_000,
    )
    contract = report["performance_contract"]
    assert contract["schema"] == "backtest-performance@v1"
    assert contract["scope"] == "ACCOUNT"
    assert contract["status"] == "UNAVAILABLE"
    assert contract["series"] is None
    assert contract["unavailable"]["series"] == ["MISSING_DAILY_SERIES"]
    assert len(contract["provenance"]["data_fingerprint"]["sha256"]) == 64
    assert report["result"]["performance_contract"] == contract
    assert report["result"]["metrics"]["net_cagr_pct"] == float(
        len("selective-sizing-pooled")
    )
    n200 = profiles.run_profile(
        "selective-sizing-pooled",
        universe="NIFTY_200",
        storage_root=tmp_path,
        cost_bps=25,
        capital_inr=1_000_000,
    )
    n200_benchmark = n200["performance_contract"]["benchmark_relative"]
    assert n200_benchmark["reason"] == "MISSING_DAILY_SERIES"
    assert n200_benchmark["metadata"]["reason"] == (
        "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
    )
    assert n200_benchmark["metadata"]["benchmark_id"] == "NIFTY_200_TOTAL_RETURN"
    assert n200_benchmark["metadata"]["availability"] == "UNAVAILABLE"
    assert (
        len(n200["performance_contract"]["provenance"]["data_fingerprint"]["sha256"])
        == 64
    )


@pytest.mark.parametrize("profile_id", ("fast", "selective-sizing-pooled"))
def test_nifty200_fixture_contract_keeps_explicit_unavailable_benchmark(
    profile_id: str,
) -> None:
    report = profiles.run_profile(profile_id, universe="NIFTY_200", fixture=True)
    contract = report["performance_contract"]
    benchmark = contract["benchmark_relative"]
    assert benchmark["status"] == "UNAVAILABLE"
    assert benchmark["reason"] == "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
    metadata = benchmark["metadata"]
    assert metadata["benchmark_id"] == "NIFTY_200_TOTAL_RETURN"
    assert metadata["availability"] == "UNAVAILABLE"
    assert metadata["reason"] == "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
    assert metadata["synthetic_fixture"] is True
    for field in (
        "benchmark_total_return_pct",
        "alpha_annualized_pct",
        "beta",
        "r_squared",
        "tracking_error_annualized_pct",
    ):
        assert benchmark[field] is None
        assert contract["unavailable"][f"benchmark_relative.{field}"] == [
            "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
        ]


@pytest.mark.parametrize("profile_id", ("swing-growth-v3", "swing-growth-v4"))
def test_nifty200_walkforward_fixture_contract_keeps_explicit_unavailable_benchmark(
    profile_id: str,
) -> None:
    report = profiles.run_profile(profile_id, universe="NIFTY_200", fixture=True)
    contract = report["performance_contract"]
    assert contract["scope"] == "ACCOUNT"
    benchmark = contract["benchmark_relative"]
    assert benchmark["status"] == "UNAVAILABLE"
    assert benchmark["reason"] == "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
    metadata = benchmark["metadata"]
    assert metadata["benchmark_id"] == "NIFTY_200_TOTAL_RETURN"
    assert metadata["availability"] == "UNAVAILABLE"
    assert metadata["reason"] == "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
    assert metadata["synthetic_fixture"] is True
    for field in ("benchmark_total_return_pct", "alpha_annualized_pct", "beta"):
        assert benchmark[field] is None
        assert contract["unavailable"][f"benchmark_relative.{field}"] == [
            "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
        ]
