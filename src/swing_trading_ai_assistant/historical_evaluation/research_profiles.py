"""Permanent research profile catalog, selector and persistence adapters.

The seven core profiles route to the existing engines without changing their
logic.  ``dynamic-sizing`` aliases ``selective-sizing-pooled`` (the pooled
whole-account Selective Sizing profile); the original rotating Selective Sizing
is retained only as an explicit legacy comparison control.  Buffered Breadth
and other older profiles remain available as legacy entries.  V5 is retired and
never appears in the seven core choices or the universe study.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import io
import json
import os
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal, cast

import pyarrow as pa  # pyright: ignore[reportMissingImports]
import pyarrow.parquet as pq  # pyright: ignore[reportMissingImports]

from .backtest_performance import compute_performance

CORE_PROFILE_IDS = (
    "swing-growth-v3",
    "swing-growth-v4",
    "fast",
    "breadth",
    "defensive",
    "rank-first-daily",
    "selective-sizing-pooled",
)
CORE_ALIASES = {
    "dynamic-sizing": "selective-sizing-pooled",
    "dynamic_sizing": "selective-sizing-pooled",
    "dynamic sizing": "selective-sizing-pooled",
    "dynamicsizing": "selective-sizing-pooled",
}
LEGACY_ALIASES = {
    "buffered-breadth": "buffered-breadth",
    "buffered_breadth": "buffered-breadth",
    "buffered breadth": "buffered-breadth",
    "breadth_buffer": "buffered-breadth",
    "breadth-buffer": "buffered-breadth",
}
CONFIG_SCHEMA = "research-profile-config@v1"
REPORT_SCHEMA = "research-profile-run@v1"
CACHE_TMP = Path.home() / ".cache" / "swing-trading-ai-assistant" / "tmp"


def _empty_unavailable() -> dict[str, str]:
    return {}


@dataclass(frozen=True)
class WorkflowSupport:
    workflow: str
    universes: tuple[str, ...]
    unavailable: Mapping[str, str] = field(default_factory=_empty_unavailable)


@dataclass(frozen=True)
class ResearchProfile:
    id: str
    display_name: str
    engine: Literal["walkforward_eval", "rotation_challenger"]
    engine_profile: str
    aliases: tuple[str, ...] = ()
    legacy: bool = False
    description: str = ""
    workflows: tuple[WorkflowSupport, ...] = ()

    def support(self, workflow: str) -> WorkflowSupport | None:
        for row in self.workflows:
            if row.workflow == workflow:
                return row
        return None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "display_name": self.display_name,
            "engine": self.engine,
            "engine_profile": self.engine_profile,
            "aliases": list(self.aliases),
            "legacy": self.legacy,
            "description": self.description,
            "workflows": [
                {
                    "workflow": row.workflow,
                    "universes": list(row.universes),
                    "unavailable": dict(row.unavailable),
                }
                for row in self.workflows
            ],
        }


def _both(
    workflow: str = "historical_backtest",
    *,
    unavailable: Mapping[str, str] | None = None,
) -> tuple[WorkflowSupport, ...]:
    return (
        WorkflowSupport(
            workflow,
            ("NIFTY_500", "NIFTY_200"),
            dict(unavailable or {}),
        ),
    )


def _fixture_only() -> tuple[WorkflowSupport, ...]:
    reason = (
        "historical replay is not routed for this rotation profile; the "
        "synthetic fixture remains available through run_profile(fixture=True)"
    )
    return (
        WorkflowSupport(
            "historical_backtest",
            (),
            {"NIFTY_500": reason, "NIFTY_200": reason},
        ),
    )


def _walkforward_legacy_profiles() -> tuple[ResearchProfile, ...]:
    names = (
        "default",
        "swing-growth",
        "swing-growth-dynamic",
        "swing-growth-v2",
        "swing-growth-v2-3r",
        "swing-growth-v3-active",
        "swing-growth-v5",
    )
    return tuple(
        ResearchProfile(
            id=name,
            display_name=name.replace("-", " ").title(),
            engine="walkforward_eval",
            engine_profile=name,
            legacy=True,
            description=(
                "Historical evaluator profile retained for reproduction."
                + (
                    " V5 is excluded from the seven core choices and study."
                    if name == "swing-growth-v5"
                    else ""
                )
            ),
            workflows=_both(),
        )
        for name in names
    )


_ROTATION_LEGACY = (
    ("fast_guard", "Fast guard"),
    ("fast_40", "Fast 40-session"),
    ("breadth_narrow75", "Breadth narrow 75"),
    ("breadth_40", "Breadth 40-session"),
    ("defensive_recovery", "Defensive recovery"),
    ("defensive_40", "Defensive 40-session"),
)


CORE_PROFILES: tuple[ResearchProfile, ...] = (
    ResearchProfile(
        id="swing-growth-v3",
        display_name="Swing Growth V3",
        engine="walkforward_eval",
        engine_profile="swing-growth-v3",
        description="Swing Growth V3 walk-forward evaluator (scheduled reference/control).",
        workflows=_both(),
    ),
    ResearchProfile(
        id="swing-growth-v4",
        display_name="Swing Growth V4",
        engine="walkforward_eval",
        engine_profile="swing-growth-v4",
        description="Swing Growth V4 bear-sit-out control.",
        workflows=_both(),
    ),
    ResearchProfile(
        id="fast",
        display_name="Fast",
        engine="rotation_challenger",
        engine_profile="fast",
        description="Fast rotation family (fixture routing only; historical route unavailable).",
        workflows=_fixture_only(),
    ),
    ResearchProfile(
        id="breadth",
        display_name="Breadth",
        engine="rotation_challenger",
        engine_profile="breadth",
        description="Breadth rotation family (fixture routing only; historical route unavailable).",
        workflows=_fixture_only(),
    ),
    ResearchProfile(
        id="defensive",
        display_name="Defensive",
        engine="rotation_challenger",
        engine_profile="defensive",
        description="Defensive rotation family (fixture routing only; historical route unavailable).",
        workflows=_fixture_only(),
    ),
    ResearchProfile(
        id="rank-first-daily",
        display_name="Rank-First Daily",
        engine="rotation_challenger",
        engine_profile="rank-first-daily",
        description="Rank-First Daily with weak-market retention; scheduled paper control.",
        workflows=(
            *_both(),
            WorkflowSupport(
                "scheduled_paper_control",
                ("NIFTY_500",),
                {
                    "NIFTY_200": "scheduled paper control is configured on NIFTY_500 only; NIFTY_200 remains research-only"
                },
            ),
        ),
    ),
    ResearchProfile(
        id="selective-sizing-pooled",
        display_name="Selective Sizing",
        engine="rotation_challenger",
        engine_profile="selective-sizing-pooled",
        aliases=("dynamic-sizing",),
        description=(
            "Whole-account pooled first-batch Selective Sizing: original ranking, "
            "weak-market protection, exits and sideways + elevated-volatility "
            "trigger with one shared cash/holdings ledger and 95-100% target. "
            "Dynamic Sizing is an alias."
        ),
        workflows=_both(),
    ),
)

LEGACY_PROFILES: tuple[ResearchProfile, ...] = (
    ResearchProfile(
        id="selective-sizing",
        display_name="Selective Sizing (rotating control)",
        engine="rotation_challenger",
        engine_profile="selective-sizing-rotating",
        legacy=True,
        description="Original four-book rotating Selective Sizing comparison control only.",
        workflows=_both(),
    ),
    ResearchProfile(
        id="buffered-breadth",
        display_name="Buffered Breadth",
        engine="rotation_challenger",
        engine_profile="breadth_buffer",
        legacy=True,
        description="Legacy buffered breadth profile preserved separately.",
        workflows=_fixture_only(),
    ),
    *(
        ResearchProfile(
            id=name,
            display_name=display,
            engine="rotation_challenger",
            engine_profile=name,
            legacy=True,
            description="Legacy rotation profile retained for reproduction.",
            workflows=_fixture_only(),
        )
        for name, display in _ROTATION_LEGACY
    ),
    *_walkforward_legacy_profiles(),
)

ALL_PROFILES = {p.id: p for p in (*CORE_PROFILES, *LEGACY_PROFILES)}
_ALIASES = {
    **{p.id: p.id for p in ALL_PROFILES.values()},
    **CORE_ALIASES,
    **LEGACY_ALIASES,
    **{alias: p.id for p in ALL_PROFILES.values() for alias in p.aliases},
}
# Preserve legacy names that are explicit members of WALKFORWARD_PROFILES.
for _legacy in LEGACY_PROFILES:
    _ALIASES.setdefault(_legacy.id, _legacy.id)


class ProfileError(ValueError):
    """Invalid profile selection or unsupported requested combination."""


def _normalize_name(name: object) -> str:
    if not isinstance(name, str) or not name.strip():
        raise ProfileError("profile name must be a non-empty string")
    return name.strip().casefold()


def resolve_profile(name: str) -> ResearchProfile:
    key = _normalize_name(name)
    if key not in _ALIASES:
        raise ProfileError(f"unknown research profile: {name}")
    return ALL_PROFILES[_ALIASES[key]]


def is_core(name: str) -> bool:
    try:
        return resolve_profile(name).id in CORE_PROFILE_IDS
    except ProfileError:
        return False


def list_profiles(*, include_legacy: bool = False) -> tuple[ResearchProfile, ...]:
    if include_legacy:
        return (*CORE_PROFILES, *LEGACY_PROFILES)
    return CORE_PROFILES


def catalog_dict(*, include_legacy: bool = False) -> dict[str, Any]:
    return {
        "schema": "research-profile-catalog@v1",
        "core_profile_ids": list(CORE_PROFILE_IDS),
        "aliases": dict(CORE_ALIASES),
        "profiles": [p.as_dict() for p in list_profiles(include_legacy=include_legacy)],
    }


def profile_support(
    profile: str, workflow: str = "historical_backtest"
) -> dict[str, Any]:
    p = resolve_profile(profile)
    row = p.support(workflow)
    if row is None:
        return {
            "profile": p.id,
            "workflow": workflow,
            "supported": False,
            "reason": f"workflow {workflow} is not registered for profile {p.id}",
            "universes": [],
        }
    if not row.universes:
        reason = next(iter(row.unavailable.values()), "no historical universe routed")
        return {
            "profile": p.id,
            "workflow": workflow,
            "supported": False,
            "reason": reason,
            "universes": [],
            "unavailable": dict(row.unavailable),
        }
    return {
        "profile": p.id,
        "workflow": workflow,
        "supported": True,
        "universes": list(row.universes),
        "unavailable": dict(row.unavailable),
    }


def validate_selection(
    profile: str,
    *,
    universe: str,
    workflow: str = "historical_backtest",
    fixture: bool = False,
) -> ResearchProfile:
    p = resolve_profile(profile)
    row = p.support(workflow)
    if row is None:
        raise ProfileError(f"workflow {workflow!r} is unavailable for profile {p.id!r}")
    if fixture and p.engine == "rotation_challenger" and not row.universes:
        if universe not in row.unavailable:
            raise ProfileError(
                f"universe {universe!r} is not supported for {p.id!r}/{workflow!r}"
            )
    elif universe not in row.universes:
        reason = row.unavailable.get(
            universe,
            f"universe {universe!r} is not supported for {p.id!r}/{workflow!r}",
        )
        raise ProfileError(reason)
    if (
        profile.strip().casefold() in {"swing-growth-v5", "v5"}
        or p.id == "swing-growth-v5"
    ):
        raise ProfileError("swing-growth-v5 is excluded from the core study")
    return p


def _atomic_write(path: Path, payload: Mapping[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"
    ).encode()
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
    )
    tmp = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            fd = -1
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if fd >= 0:
            os.close(fd)
        with contextlib.suppress(FileNotFoundError):
            tmp.unlink()


def save_config(
    path: Path,
    profile: str,
    *,
    universe: str = "NIFTY_500",
    options: Mapping[str, Any] | None = None,
    workflow: str = "historical_backtest",
) -> dict[str, Any]:
    p = validate_selection(profile, universe=universe, workflow=workflow)
    payload = {
        "schema": CONFIG_SCHEMA,
        "profile": p.id,
        "display_name": p.display_name,
        "engine": p.engine,
        "engine_profile": p.engine_profile,
        "universe": universe,
        "workflow": workflow,
        "options": dict(options or {}),
    }
    _atomic_write(Path(path), payload)
    return payload


def _json_object(path: Path, message: str) -> dict[str, Any]:
    raw: object = json.loads(Path(path).read_text())
    if not isinstance(raw, dict):
        raise ProfileError(message)
    return cast("dict[str, Any]", raw)


def load_config(path: Path) -> dict[str, Any]:
    payload = _json_object(path, "invalid research profile configuration")
    if payload.get("schema") != CONFIG_SCHEMA:
        raise ProfileError("invalid research profile configuration")
    p = validate_selection(
        str(payload.get("profile", "")),
        universe=str(payload.get("universe", "")),
        workflow=str(payload.get("workflow", "historical_backtest")),
    )
    if (
        payload.get("display_name") != p.display_name
        or payload.get("engine") != p.engine
    ):
        raise ProfileError("configuration profile identity mismatch")
    if payload.get("engine_profile") != p.engine_profile:
        raise ProfileError("configuration engine profile mismatch")
    return {**payload, "resolved_profile": p.id}


def report_identity(
    profile: str,
    *,
    universe: str,
    workflow: str,
    config: Mapping[str, Any],
    fixture: bool = False,
) -> dict[str, Any]:
    p = validate_selection(
        profile, universe=universe, workflow=workflow, fixture=fixture
    )
    canonical = json.dumps(
        {
            "profile": p.id,
            "universe": universe,
            "workflow": workflow,
            "config": dict(config),
        },
        sort_keys=True,
        allow_nan=False,
    ).encode()
    return {
        "profile": p.id,
        "display_name": p.display_name,
        "engine": p.engine,
        "universe": universe,
        "workflow": workflow,
        "profile_digest": hashlib.sha256(canonical).hexdigest(),
    }


def save_report(path: Path, report: Mapping[str, Any]) -> None:
    identity_raw: object = report.get("identity")
    if not isinstance(identity_raw, Mapping):
        raise ProfileError("report lacks profile identity")
    identity = cast("Mapping[str, Any]", identity_raw)
    p = resolve_profile(str(identity.get("profile", "")))
    if (
        identity.get("display_name") != p.display_name
        or identity.get("engine") != p.engine
    ):
        raise ProfileError("report profile identity mismatch")
    payload = dict(report)
    payload["schema"] = REPORT_SCHEMA
    _atomic_write(Path(path), payload)


def load_report(path: Path) -> dict[str, Any]:
    payload = _json_object(path, "invalid research profile report")
    if payload.get("schema") != REPORT_SCHEMA:
        raise ProfileError("invalid research profile report")
    identity_raw: object = payload.get("identity")
    if not isinstance(identity_raw, Mapping):
        raise ProfileError("report lacks profile identity")
    identity = cast("Mapping[str, Any]", identity_raw)
    p = resolve_profile(str(identity.get("profile", "")))
    if (
        identity.get("display_name") != p.display_name
        or identity.get("engine") != p.engine
    ):
        raise ProfileError("report profile identity mismatch")
    return payload


def _ensure_repo_imports() -> Path:
    repo = Path(__file__).resolve().parents[3]
    source = repo / "research" / "rotation_challenger"
    packaged = Path(__file__).resolve().parents[1] / "_rotation_engine"
    if (source / "profile_backtest.py").is_file():
        research = source
        extras = (repo / "src", repo)
    else:
        research = packaged
        extras = ()
    # The engine directory must precede every other import path so generic
    # top-level module names cannot be shadowed by sibling directories such as
    # an extraction root. Never add inferred parents[3] paths for a wheel.
    for item in reversed((str(research), *(str(extra) for extra in extras))):
        with contextlib.suppress(ValueError):
            sys.path.remove(item)
        sys.path.insert(0, item)
    return research


def _synthetic_walkforward_root() -> tempfile.TemporaryDirectory[str]:
    CACHE_TMP.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.TemporaryDirectory(dir=str(CACHE_TMP), prefix="profile-fixture-")
    root = Path(tmp.name)
    rows: list[dict[str, Any]] = []
    start = date(2026, 1, 1)
    for i in range(165):
        day = start + timedelta(days=i)
        lead = 120.0 + i * 0.4
        lead_vol = 4_000_000
        if i == 130:
            lead, lead_vol = 185.0, 8_000_000
        elif 131 <= i <= 145:
            lead = 190.0 + (i - 130) * 1.5
        rows.append(
            {
                "symbol": "LEAD",
                "session": day,
                "open": lead - 1.5,
                "high": lead + 0.5,
                "low": lead - 4.5,
                "close": lead,
                "volume": lead_vol,
            }
        )
        mid = 100.0 + i * 0.1
        rows.append(
            {
                "symbol": "MID",
                "session": day,
                "open": mid - 0.5,
                "high": mid + 1.0,
                "low": mid - 1.0,
                "close": mid,
                "volume": 3_000_000,
            }
        )
        rows.append(
            {
                "symbol": "FLAT",
                "session": day,
                "open": 200.0,
                "high": 202.0,
                "low": 198.0,
                "close": 200.0,
                "volume": 3_000_000,
            }
        )
    path = (
        root / "adjusted_daily" / "provider=bharatstock" / "year=2026" / "data.parquet"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), path)  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
    return tmp


def _annotate_synthetic_contracts(node: object) -> None:
    if isinstance(node, dict):
        mapping = cast("dict[str, Any]", node)
        if mapping.get("schema") == "backtest-performance@v1":
            provenance = mapping.get("provenance")
            if isinstance(provenance, dict):
                prov = cast("dict[str, Any]", provenance)
                prov["synthetic"] = True
                prov["fixture"] = True
                prov["evidence_classification"] = (
                    "SYNTHETIC_FIXTURE_NOT_HISTORICAL_EVIDENCE"
                )
            benchmark = mapping.get("benchmark_relative")
            if isinstance(benchmark, dict):
                metadata = cast("dict[str, Any]", benchmark).get("metadata")
                if isinstance(metadata, dict):
                    cast("dict[str, Any]", metadata)["synthetic_fixture"] = True
            return
        for value in mapping.values():
            _annotate_synthetic_contracts(value)
    elif isinstance(node, list):
        for value in cast("list[object]", node):
            _annotate_synthetic_contracts(value)


def _run_walkforward(
    p: ResearchProfile,
    *,
    storage_root: Path,
    universe: str,
    fixture: bool,
    cost_bps: float,
    capital_inr: float,
    options: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    from . import walkforward_eval as wf  # noqa: PLC0415

    opts = dict(options or {})
    unsupported = sorted(set(opts) - {"provider"})
    if unsupported:
        raise ProfileError(
            f"walk-forward profiles do not support options: {unsupported}"
        )
    requested = opts.get("provider")
    if requested is not None and (
        not isinstance(requested, str) or requested not in wf.PROVIDER_IDS
    ):
        raise ProfileError(f"unsupported walk-forward provider: {requested!r}")
    if fixture:
        if requested not in (None, "bharatstock"):
            raise ProfileError(
                "synthetic walk-forward fixture requires provider=bharatstock"
            )
        tmp = _synthetic_walkforward_root()
        root = Path(tmp.name)
        provider = "bharatstock"
    else:
        tmp = None
        root = Path(storage_root).resolve()
        provider = requested or (
            "nse-bhavcopy" if universe == "NIFTY_500" else "bharatstock"
        )
    try:
        if p.id not in wf.WALKFORWARD_PROFILES:
            raise ProfileError(f"walk-forward engine does not expose {p.id}")
        buf = io.StringIO()
        argv = [
            "--storage-root",
            str(root),
            "--profile",
            p.id,
            "--provider",
            provider,
            "--universe",
            universe,
            "--cost-bps",
            str(cost_bps),
            "--capital-inr",
            str(capital_inr),
            "--output",
            "json",
        ]
        with contextlib.redirect_stdout(buf):
            wf.main(argv)
        payload = json.loads(buf.getvalue())
        if fixture:
            _annotate_synthetic_contracts(payload)
        return {
            "engine": "walkforward_eval",
            "engine_profile": p.id,
            "status": "FIXTURE_COMPLETE" if fixture else "HISTORICAL_COMPLETE",
            "synthetic": fixture,
            "report": payload,
        }
    finally:
        if tmp is not None:
            tmp.cleanup()


def _run_rotation(
    p: ResearchProfile,
    *,
    storage_root: Path,
    universe: str,
    fixture: bool,
    cost_bps: float,
    capital_inr: float,
    options: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    research = _ensure_repo_imports()
    if not (research / "profile_backtest.py").is_file():
        raise ProfileError(
            "rotation research engine is unavailable in this installation "
            "(research/rotation_challenger/profile_backtest.py missing)"
        )
    try:
        module = importlib.import_module("profile_backtest")
    except Exception as exc:  # noqa: BLE001
        raise ProfileError(f"rotation research engine unavailable: {exc}") from exc
    module_file = getattr(module, "__file__", None)
    expected_file = (research / "profile_backtest.py").resolve()
    if module_file is None or Path(module_file).resolve() != expected_file:
        raise ProfileError(
            "rotation research engine resolved outside expected package path"
        )
    try:
        with contextlib.redirect_stdout(sys.stderr):
            return module.run_profile(
                p.id,
                engine_profile=p.engine_profile,
                universe=universe,
                storage_root=Path(storage_root) if storage_root else None,
                fixture=fixture,
                cost_bps=cost_bps,
                capital_inr=capital_inr,
                options=dict(options or {}),
            )
    except ValueError as exc:
        raise ProfileError(str(exc)) from exc


def _fallback_benchmark(universe: str) -> tuple[dict[str, Any], str]:
    if universe == "NIFTY_200":
        reason = "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
        benchmark_id = "NIFTY_200_TOTAL_RETURN"
    else:
        reason = "BENCHMARK_UNAVAILABLE"
        benchmark_id = f"{universe}_TOTAL_RETURN"
    return (
        {
            "benchmark_id": benchmark_id,
            "basis": "TOTAL_RETURN",
            "portfolio_basis": "PRICE_RETURN_EXCLUDING_CASH_DIVIDENDS",
            "availability": "UNAVAILABLE",
            "reason": reason,
        },
        reason,
    )


def _fallback_performance_contract(
    p: ResearchProfile,
    *,
    universe: str,
    cost_bps: float,
    capital_inr: float,
    workflow: str,
    fixture: bool,
) -> dict[str, Any]:
    if p.engine == "walkforward_eval":
        return compute_performance(
            scope="STRATEGY_TRADES_ONLY",
            trades=None,
            rf_annual_pct=6.5,
            rf_basis="CONFIGURED_ASSUMPTION",
            provenance={
                "engine": "walkforward_eval",
                "engine_profile": p.engine_profile,
                "profile": p.id,
                "universe": universe,
                "requested_window": None,
                "cost_arm": f"configured_cost_bps_{cost_bps:g}",
                "configuration": {
                    "workflow": workflow,
                    "fixture": fixture,
                    "cost_bps": cost_bps,
                    "capital_inr": capital_inr,
                },
                "research_only": True,
            },
        )
    benchmark_metadata, benchmark_reason = _fallback_benchmark(universe)
    return compute_performance(
        scope="ACCOUNT",
        daily_rows=None,
        trades=None,
        benchmark_metadata=benchmark_metadata,
        benchmark_reason=benchmark_reason,
        provenance={
            "engine": "rotation_challenger",
            "engine_profile": p.engine_profile,
            "profile": p.id,
            "universe": universe,
            "requested_window": None,
            "cost_arm": f"configured_cost_bps_{cost_bps:g}",
            "configuration": {
                "workflow": workflow,
                "fixture": fixture,
                "cost_bps": cost_bps,
                "capital_inr": capital_inr,
            },
            "research_only": True,
        },
    )


def _extract_walkforward_contract(
    result: dict[str, Any], p: ResearchProfile
) -> dict[str, Any] | None:
    del p
    raw_report = result.get("report")
    if not isinstance(raw_report, dict):
        return None
    report = cast("dict[str, Any]", raw_report)
    raw_strategies = report.get("strategies")
    if not isinstance(raw_strategies, dict):
        return None
    strategies = cast("dict[str, Any]", raw_strategies)
    ordered = [
        cast("dict[str, Any]", value)
        for value in strategies.values()
        if isinstance(value, dict)
    ]
    for strategy in ordered:
        raw_portfolio = strategy.get("portfolio")
        if isinstance(raw_portfolio, dict):
            portfolio = cast("dict[str, Any]", raw_portfolio)
            raw_contract = portfolio.get("performance_contract")
            if isinstance(raw_contract, dict):
                contract = cast("dict[str, Any]", raw_contract)
                result["performance_contract"] = contract
                return contract
    for strategy in ordered:
        raw_overall = strategy.get("overall")
        if isinstance(raw_overall, dict):
            overall = cast("dict[str, Any]", raw_overall)
            raw_contract = overall.get("performance_contract")
            if isinstance(raw_contract, dict):
                contract = cast("dict[str, Any]", raw_contract)
                result["performance_contract"] = contract
                return contract
    return None


def run_profile(
    profile: str,
    *,
    universe: str = "NIFTY_500",
    storage_root: Path | None = None,
    fixture: bool = False,
    cost_bps: float = 25.0,
    capital_inr: float = 1_000_000.0,
    workflow: str = "historical_backtest",
    options: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    p = validate_selection(
        profile, universe=universe, workflow=workflow, fixture=fixture
    )
    if not fixture and storage_root is None:
        raise ProfileError("a storage root is required for a historical backtest")
    if p.engine == "walkforward_eval":
        result = _run_walkforward(
            p,
            storage_root=storage_root or Path("."),
            universe=universe,
            fixture=fixture,
            cost_bps=cost_bps,
            capital_inr=capital_inr,
            options=options,
        )
    else:
        result = _run_rotation(
            p,
            storage_root=storage_root or Path("."),
            universe=universe,
            fixture=fixture,
            cost_bps=cost_bps,
            capital_inr=capital_inr,
            options=options,
        )
    contract: dict[str, Any] | None = None
    if isinstance(result.get("performance_contract"), dict):
        contract = result["performance_contract"]
    elif p.engine == "walkforward_eval":
        contract = _extract_walkforward_contract(result, p)
    if contract is None:
        contract = _fallback_performance_contract(
            p,
            universe=universe,
            cost_bps=cost_bps,
            capital_inr=capital_inr,
            workflow=workflow,
            fixture=fixture,
        )
        result["performance_contract"] = contract
    config = {
        "cost_bps": cost_bps,
        "capital_inr": capital_inr,
        "fixture": fixture,
        "options": dict(options or {}),
    }
    identity = report_identity(
        p.id, universe=universe, workflow=workflow, config=config, fixture=fixture
    )
    return {
        "schema": REPORT_SCHEMA,
        "identity": identity,
        "profile": p.id,
        "display_name": p.display_name,
        "engine": result["engine"],
        "performance_contract": contract,
        "result": result,
        "synthetic": fixture,
        "evidence_classification": (
            "SYNTHETIC_FIXTURE_NOT_HISTORICAL_EVIDENCE"
            if fixture
            else "RESEARCH_REPLAY_ONLY"
        ),
        "research_only": True,
        "scheduled_paper_changed": False,
        "broker_actions": [],
    }
