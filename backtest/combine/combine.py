"""Blend several strategy equity curves (and gold/silver/gilt sleeves) into one portfolio.

    python3 combine.py \
        --component "FABLE15:../../strategies/fable15/results/nav_full.csv:0.6" \
        --component "GOLD:index:ETF_GOLDBEES:0.2" \
        --component "SILVER:index:ETF_SILVERBEES:0.2" \
        --allow-legacy-components \
        --rebalance monthly --cost-bps 10 --allow-late-start --out outputs/demo

Mechanics, all of which are echoed into ``config.json``:

* **Calendar.** Component series are aligned onto the sessions of a reference
  index (default ``index:NIFTY500`` from the canonical index parquet) with a forward fill, so an
  ETF that did not trade on an index session simply earns 0% that day rather
  than shifting the whole series. Component dates absent from the reference
  calendar are dropped.
* **Window.** The blend ends on the *earliest* last date across components — past
  that point a component would have to be invented. It starts on the *latest*
  first date (all components live), unless ``--allow-late-start``, in which case
  it starts at the earliest first date and a not-yet-existing component's weight
  sits in cash earning 0% until its series begins.
* **Rebalancing.** ``monthly``/``weekly`` restore target weights at the close of
  the last session of each month/ISO week; ``none`` lets the weights drift.
  The first and last sessions are never rebalance dates.
* **Costs.** ``cost_bps`` is charged per side on the traded notional, so a
  rebalance costs ``sum_i |target_value_i - held_value_i| * cost_bps / 10000``
  (buys and sells each pay). Moving *cash* for a not-yet-live sleeve is free;
  the one-off conversion of that cash into the asset on its first live session
  is charged.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from loaders import (  # noqa: E402
        ComponentSpec,
        LoadedSeries,
        load_calendar,
        load_nav,
        parse_component_spec,
        validate_weights,
    )
    from metrics_contract import (  # noqa: E402
        SUMMARY_KEYS,
        build_summary_contract,
        json_safe,
        missing_summary_keys,
        performance_metrics,
        yearly_returns,
    )
    from artifact_contract import write_artifact_manifest  # noqa: E402
    from pipeline.publication import atomic_run_directory  # noqa: E402
else:
    from .loaders import (  # noqa: E402
        ComponentSpec,
        LoadedSeries,
        load_calendar,
        load_nav,
        parse_component_spec,
        validate_weights,
    )
    from ..metrics_contract import (  # noqa: E402
        SUMMARY_KEYS,
        build_summary_contract,
        json_safe,
        missing_summary_keys,
        performance_metrics,
        yearly_returns,
    )
    from ..artifact_contract import write_artifact_manifest  # noqa: E402
    from ..pipeline.publication import atomic_run_directory  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CALENDAR = Path("index:NIFTY500")
RebalanceFreq = Literal["monthly", "weekly", "none"]
REBALANCE_CHOICES: tuple[str, ...] = ("monthly", "weekly", "none")
DEFAULT_CAPITAL = 1_000_000.0
DEFAULT_RESEARCH_POSTURE = "unclassified-diagnostic"
FIXED_RESEARCH_SELECTED_COMPARATOR = "fixed-research-selected-comparator"
RESEARCH_POSTURE_LABELS: dict[str, str] = {
    DEFAULT_RESEARCH_POSTURE: (
        "unclassified blend diagnostic; not blind, nested, or walk-forward"
    ),
    FIXED_RESEARCH_SELECTED_COMPARATOR: (
        "fixed research-selected comparator; not blind, nested, or walk-forward"
    ),
}


@dataclass(frozen=True)
class CombineConfig:
    """Everything about a blend other than the components themselves."""

    rebalance: RebalanceFreq = "monthly"
    cost_bps: float = 10.0
    capital: float = DEFAULT_CAPITAL
    allow_late_start: bool = False
    allow_sparse_calendar: bool = False
    allow_legacy_sources: bool = False
    max_ffill_sessions: int = 5
    research_posture: str = DEFAULT_RESEARCH_POSTURE
    start: pd.Timestamp | None = None
    end: pd.Timestamp | None = None
    calendar_path: Path = DEFAULT_CALENDAR

    def __post_init__(self) -> None:
        if self.rebalance not in REBALANCE_CHOICES:
            raise ValueError(f"rebalance must be one of {REBALANCE_CHOICES}")
        if self.cost_bps < 0.0:
            raise ValueError("cost_bps must be >= 0")
        if self.capital <= 0.0:
            raise ValueError("capital must be > 0")
        if self.max_ffill_sessions < 0:
            raise ValueError("max_ffill_sessions must be >= 0")
        if self.research_posture not in RESEARCH_POSTURE_LABELS:
            raise ValueError(
                "research_posture must be one of "
                f"{tuple(RESEARCH_POSTURE_LABELS)}; got {self.research_posture!r}"
            )

    @property
    def research_posture_label(self) -> str:
        """Human-readable selection posture carried by every published artifact."""
        return RESEARCH_POSTURE_LABELS[self.research_posture]


@dataclass
class BlendResult:
    """Daily blend NAV plus the per-component detail behind it."""

    nav: pd.Series
    nav_gross: pd.Series
    component_nav: pd.DataFrame
    weight_drift: pd.DataFrame
    costs: pd.Series
    traded: pd.Series
    attribution: pd.DataFrame
    live: pd.DataFrame
    exposure: pd.Series
    rebalance_dates: list[pd.Timestamp]
    specs: list[ComponentSpec]
    loaded: dict[str, LoadedSeries]
    config: CombineConfig
    late_components: dict[str, pd.Timestamp] = field(default_factory=dict)
    alignment_stats: dict[str, dict[str, object]] = field(default_factory=dict)

    @property
    def invested_weight_at_start(self) -> float:
        """Fraction of target weight actually invested on the first session (rest is cash)."""
        return float(sum(spec.weight for spec in self.specs
                         if bool(self.live[spec.name].iloc[0])))

    @property
    def pct_sessions_in_cash(self) -> dict[str, float]:
        """Share of blend sessions each component spent as cash, waiting to exist."""
        return {name: float((~self.live[name]).mean() * 100.0) for name in self.live.columns}

    @property
    def summary(self) -> dict[str, object]:
        """Engine-contract summary fields plus blend-specific extras."""
        weights = {s.name: s.weight for s in self.specs}
        years = max((self.nav.index[-1] - self.nav.index[0]).days / 365.25, 1e-9)
        traded_pct = float((self.traded / self.nav).sum() * 100.0)
        component_stats = {
            name: json_safe(performance_metrics(series.dropna()))
            for name, series in self.component_nav.items()
            if series.dropna().size >= 2
        }
        contract = build_summary_contract(
            strategy="combine:" + "+".join(f"{s.name}@{s.weight:g}" for s in self.specs),
            mode="combine",
            nav=self.nav,
            nav_gross=self.nav_gross,
            trades=None,
            exposure=self.exposure,
            universe="blend",
            cost_model="flat",
            cost_bps=self.config.cost_bps,
            slippage_bps=0.0,
            capital=self.config.capital,
            rebalance_mode=self.config.rebalance,
            cost_breakdown={"flat_bps": float(self.costs.sum() * self.config.capital)},
        )
        out = {
            **contract,
            "artifact_contract_version": 2,
            "run_type": "combine",
            "research_posture_id": self.config.research_posture,
            "research_posture": self.config.research_posture_label,
            "blend_is_blind": False,
            "blend_is_nested": False,
            "blend_is_walkforward": False,
            "rebalance": self.config.rebalance,
            # blend-specific
            "n_components": len(self.specs),
            "weights": weights,
            "n_rebalances": len(self.rebalance_dates),
            "total_cost_inr": float(self.costs.sum() * self.config.capital),
            "explicit_cost_rate_pct": float((self.costs / self.nav).sum() * 100.0),
            "cost_drag_pct_per_yr": float(contract["total_cost_pct"]) / years,
            "turnover_pct_per_yr": traded_pct / years,
            "allow_late_start": self.config.allow_late_start,
            "late_components": {k: v.strftime("%Y-%m-%d") for k, v in self.late_components.items()},
            "invested_weight_at_start": self.invested_weight_at_start,
            "pct_sessions_in_cash": self.pct_sessions_in_cash,
            "exposure_scope": "allocated live component weight; not look-through sleeve exposure",
            "alignment": self.alignment_stats,
            "weight_drift_max_abs_pct": {
                name: float((self.weight_drift[name] - dict((s.name, s.weight)
                                                            for s in self.specs)[name]).abs().max()
                            * 100.0)
                for name in self.weight_drift.columns
            },
            "component_metrics": component_stats,
            "source_posture": (
                "explicit-legacy-override"
                if any(item.source_posture == "explicit-legacy-override" for item in self.loaded.values())
                else "strict-v2-and-canonical"
            ),
            "legacy_source_override": any(
                item.source_posture == "explicit-legacy-override" for item in self.loaded.values()
            ),
            "legacy_components": sorted(
                name for name, item in self.loaded.items()
                if item.source_posture == "explicit-legacy-override"
            ),
            "attribution_pct": {
                str(row["period"]): {k: row[k] for k in row.index if k != "period"}
                for _, row in self.attribution.iterrows()
            },
        }
        missing = missing_summary_keys(out)
        if missing:
            raise ValueError(f"combine summary missing contract keys: {missing}")
        return out


def load_components(
    specs: list[ComponentSpec], *, allow_legacy: bool = False
) -> dict[str, LoadedSeries]:
    """Load every component series, keyed by component name."""
    validate_weights(specs)
    return {
        spec.name: load_nav(spec.path, spec.nav_col, allow_legacy=allow_legacy)
        for spec in specs
    }


def resolve_window(
    loaded: dict[str, LoadedSeries], config: CombineConfig
) -> tuple[pd.Timestamp, pd.Timestamp, dict[str, pd.Timestamp]]:
    """Blend start/end plus the components that begin after the start."""
    firsts = {name: series.nav.index[0] for name, series in loaded.items()}
    lasts = {name: series.nav.index[-1] for name, series in loaded.items()}
    start = min(firsts.values()) if config.allow_late_start else max(firsts.values())
    end = min(lasts.values())
    if config.start is not None:
        start = max(start, config.start)
    if config.end is not None:
        truncated = {name: last for name, last in lasts.items() if last < config.end}
        if truncated:
            detail = ", ".join(
                f"{name} ends {last.date()}" for name, last in sorted(truncated.items())
            )
            raise ValueError(
                f"requested --end {config.end.date()} exceeds component coverage: {detail}. "
                "Choose a covered end date; the combiner will not forward-fill a truncated tail."
            )
        end = min(end, config.end)
    if start >= end:
        detail = ", ".join(f"{n}: {firsts[n].date()}..{lasts[n].date()}" for n in loaded)
        raise ValueError(
            f"empty blend window ({start.date()} .. {end.date()}). Component coverage: {detail}. "
            "Pass --allow-late-start to hold a late component's weight in cash instead."
        )
    late = {name: first for name, first in firsts.items() if first > start}
    return start, end, late


def rebalance_sessions(sessions: pd.DatetimeIndex, freq: RebalanceFreq) -> list[pd.Timestamp]:
    """Last session of each month/ISO week, excluding the first and last session."""
    if freq == "none":
        return []
    if freq == "monthly":
        keys: list[tuple[int, int]] = [(d.year, d.month) for d in sessions]
    elif freq == "weekly":
        keys = [(d.isocalendar().year, d.isocalendar().week) for d in sessions]
    else:
        raise ValueError(f"unknown rebalance frequency {freq!r}; expected one of "
                         f"{', '.join(REBALANCE_CHOICES)}")
    last_of_period: dict[tuple[int, int], pd.Timestamp] = {}
    for session, key in zip(sessions, keys):
        last_of_period[key] = session
    edges = {sessions[0], sessions[-1]}
    return [d for d in sorted(last_of_period.values()) if d not in edges]


def blend(specs: list[ComponentSpec], config: CombineConfig) -> BlendResult:
    """Run the blend and return the daily NAV plus attribution detail."""
    loaded = load_components(specs, allow_legacy=config.allow_legacy_sources)
    start, end, late = resolve_window(loaded, config)
    calendar = load_calendar(
        config.calendar_path,
        allow_legacy=config.allow_legacy_sources,
    )
    sessions = calendar[(calendar >= start) & (calendar <= end)]
    if len(sessions) < 2:
        raise ValueError(
            f"reference calendar {config.calendar_path} has {len(sessions)} session(s) in "
            f"{start.date()}..{end.date()}; is it the right calendar for these series?"
        )

    # a reference calendar coarser than the components silently rescales every
    # risk metric (fewer, larger returns) — refuse unless explicitly allowed
    if not config.allow_sparse_calendar:
        session_set = set(sessions)
        for spec in specs:
            own = loaded[spec.name].nav.index
            own = own[(own >= start) & (own <= end)]
            if len(own) == 0:
                continue
            missing = sum(1 for d in own if d not in session_set)
            if missing / len(own) > 0.05:
                raise ValueError(
                    f"component {spec.name!r}: {missing}/{len(own)} of its sessions are "
                    f"missing from the reference calendar {config.calendar_path.name} — "
                    "risk metrics would be silently rescaled. Use a denser --calendar "
                    "or pass --allow-sparse-calendar to override."
                )

    names = [spec.name for spec in specs]
    expected_live = pd.DataFrame(
        {
            name: (sessions >= max(loaded[name].nav.index[0], start))
            & (sessions <= loaded[name].nav.index[-1])
            for name in names
        },
        index=sessions,
    )
    aligned = pd.DataFrame(
        {
            name: loaded[name].nav.reindex(
                sessions,
                method="ffill",
                limit=config.max_ffill_sessions if config.max_ffill_sessions > 0 else None,
            )
            for name in names
        },
        index=sessions,
    )
    if config.max_ffill_sessions == 0:
        aligned = pd.DataFrame(
            {name: loaded[name].nav.reindex(sessions) for name in names}, index=sessions
        )

    unresolved = expected_live & aligned.isna()
    if unresolved.any().any():
        offenders: list[str] = []
        for name in names:
            dates = sessions[unresolved[name].to_numpy()]
            if len(dates):
                offenders.append(
                    f"{name}: first unresolved {dates[0].date()} after more than "
                    f"{config.max_ffill_sessions} missing session(s)"
                )
        raise ValueError(
            "component curve has an internal/truncated gap that exceeds bounded forward-fill: "
            + "; ".join(offenders)
            + ". Repair the component curve or deliberately raise --max-ffill-sessions."
        )

    live = expected_live & aligned.notna()
    alignment_stats = _alignment_diagnostics(loaded, sessions, expected_live)
    returns = aligned.pct_change().where(live, 0.0).fillna(0.0)

    nav, values, drift, costs, traded = _simulate(
        returns.to_numpy(dtype=float),
        live.to_numpy(dtype=bool),
        np.array([spec.weight for spec in specs], dtype=float),
        sessions,
        set(rebalance_sessions(sessions, config.rebalance)),
        config.cost_bps,
    )
    nav_gross, _, _, _, _ = _simulate(
        returns.to_numpy(dtype=float),
        live.to_numpy(dtype=bool),
        np.array([spec.weight for spec in specs], dtype=float),
        sessions,
        set(rebalance_sessions(sessions, config.rebalance)),
        0.0,
    )

    nav_series = pd.Series(nav, index=sessions, name="nav")
    value_frame = pd.DataFrame(values, index=sessions, columns=names)
    gains = value_frame.shift(1).fillna(0.0).to_numpy() * returns.to_numpy()
    component_nav = aligned.where(live).apply(_rebase)
    weight_drift = pd.DataFrame(drift, index=sessions, columns=names)
    exposure = weight_drift.where(live, 0.0).sum(axis=1).rename("exposure")
    cost_series = pd.Series(costs, index=sessions, name="cost")
    attribution = _attribution(nav_series, pd.DataFrame(gains, index=sessions, columns=names),
                               cost_series)
    _warn_on_cash_drag(live, specs)
    return BlendResult(
        nav=nav_series,
        nav_gross=pd.Series(nav_gross, index=sessions, name="nav_gross"),
        component_nav=component_nav,
        weight_drift=weight_drift,
        costs=cost_series,
        traded=pd.Series(traded, index=sessions, name="traded"),
        attribution=attribution,
        live=live,
        exposure=exposure,
        rebalance_dates=sorted(set(rebalance_sessions(sessions, config.rebalance))),
        specs=specs,
        loaded=loaded,
        config=config,
        late_components=late,
        alignment_stats=alignment_stats,
    )


def _alignment_diagnostics(
    loaded: dict[str, LoadedSeries],
    sessions: pd.DatetimeIndex,
    expected_live: pd.DataFrame,
) -> dict[str, dict[str, object]]:
    """Per-component missing-session evidence included in every summary/config."""
    out: dict[str, dict[str, object]] = {}
    for name, series in loaded.items():
        expected = expected_live[name]
        observed = pd.Series(sessions.isin(series.nav.index), index=sessions) & expected
        missing = expected & ~observed
        out[name] = {
            "expected_sessions": int(expected.sum()),
            "observed_sessions": int(observed.sum()),
            "forward_filled_sessions": int(missing.sum()),
            "max_consecutive_forward_fill": _max_true_run(missing.to_numpy(dtype=bool)),
            "source_start": series.nav.index[0].strftime("%Y-%m-%d"),
            "source_end": series.nav.index[-1].strftime("%Y-%m-%d"),
        }
    return out


def _max_true_run(flags: np.ndarray) -> int:
    best = run = 0
    for flag in flags:
        run = run + 1 if bool(flag) else 0
        best = max(best, run)
    return best


def _simulate(
    returns: np.ndarray,
    live: np.ndarray,
    weights: np.ndarray,
    sessions: pd.DatetimeIndex,
    rebalance_dates: set[pd.Timestamp],
    cost_bps: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Day-by-day value accounting.

    Returns ``(nav, per-component values after any rebalance, drifted weights before
    any rebalance, costs, traded notional)``.
    """
    n_sessions, n_components = returns.shape
    nav = np.empty(n_sessions, dtype=float)
    values = np.empty((n_sessions, n_components), dtype=float)
    drift = np.empty((n_sessions, n_components), dtype=float)
    costs = np.zeros(n_sessions, dtype=float)
    traded = np.zeros(n_sessions, dtype=float)
    cost_rate = cost_bps / 10_000.0

    held = weights.astype(float).copy()
    nav[0] = float(held.sum())
    values[0] = held
    drift[0] = weights
    for t in range(1, n_sessions):
        held = held * (1.0 + returns[t])
        gross_nav = float(held.sum())
        drift[t] = held / gross_nav
        rebalancing = sessions[t] in rebalance_dates
        newly_live = live[t] & ~live[t - 1]
        # On a rebalance every sleeve snaps back to weight * NAV — a not-yet-live sleeve holds
        # that value as cash, which is free to move; live sleeves pay for the distance travelled.
        final = weights * gross_nav if rebalancing else held.copy()

        # Traded notional: a newly live sleeve buys its whole (possibly rebalanced) value out
        # of cash; an already-live sleeve only trades the distance to its target.
        traded_notional = np.zeros(n_components, dtype=float)
        if t == 1:
            # ``nav[0]`` is the pre-trade baseline required by the shared run
            # contract.  Components already live at the start are acquired at
            # that close and their one-sided opening cost is booked in the first
            # measurable NAV interval.  Previously they appeared fully owned for
            # free while an otherwise identical late sleeve paid to enter.
            traded_notional[live[0]] += np.abs(weights[live[0]])
        traded_notional[newly_live] = np.abs(final[newly_live])
        established = live[t] & ~newly_live
        if rebalancing:
            traded_notional[established] += np.abs(final[established] - held[established])
        cost = float(traded_notional.sum()) * cost_rate
        net_nav = gross_nav - cost
        if net_nav <= 0.0:
            raise ValueError(f"blend NAV hit zero on {sessions[t].date()}; check inputs")
        held = final * (net_nav / gross_nav)
        nav[t] = net_nav
        values[t] = held
        costs[t] = cost
        traded[t] = float(traded_notional.sum())
    return nav, values, drift, costs, traded


CASH_DRAG_WARN_PCT = 25.0


def _warn_on_cash_drag(live: pd.DataFrame, specs: list[ComponentSpec]) -> None:
    """Shout when a component spends a large share of the window as cash.

    ``--allow-late-start`` extends the window back to the earliest component, which
    is a footgun: blending a 2013-start gold ETF with a 2020-start strategy silently
    prepends seven years of mostly-cash history. Pair it with ``--start``.
    """
    weights = {spec.name: spec.weight for spec in specs}
    noisy = {name: float((~live[name]).mean() * 100.0) for name in live.columns}
    offenders = {n: pct for n, pct in noisy.items() if pct > CASH_DRAG_WARN_PCT}
    if not offenders:
        return
    detail = ", ".join(f"{n} in cash for {pct:.1f}% of sessions (weight {weights[n]:.0%})"
                       for n, pct in sorted(offenders.items()))
    print(
        f"WARNING: {detail}. The blend window starts before these components exist, so early "
        "returns reflect a largely uninvested portfolio. Pin the window with "
        "--start YYYY-MM-DD if that is not what you want.",
        file=sys.stderr,
    )


def _rebase(series: pd.Series) -> pd.Series:
    """Rebase a component series to 1.0 at its first live session (NaN before)."""
    valid = series.dropna()
    if valid.empty:
        return series
    return series / float(valid.iloc[0])


def _attribution(nav: pd.Series, gains: pd.DataFrame, costs: pd.Series) -> pd.DataFrame:
    """Per-component contribution to return, per calendar year and for the full period.

    Contributions are exact: for any window, ``sum(component gains) - sum(costs)``
    equals the NAV change, so the columns add up to ``total_return_pct``.
    """
    rows: list[dict[str, object]] = []
    for year, index in nav.groupby(nav.index.year).groups.items():
        window = pd.DatetimeIndex(index)
        position = nav.index.get_loc(window[0])
        base = float(nav.iloc[position - 1]) if position > 0 else float(nav.iloc[0])
        rows.append(_attribution_row(str(year), gains.loc[window], costs.loc[window], base,
                                     float(nav.loc[window[-1]])))
    rows.append(_attribution_row("ALL", gains, costs, float(nav.iloc[0]), float(nav.iloc[-1])))
    return pd.DataFrame(rows)


def _attribution_row(period: str, gains: pd.DataFrame, costs: pd.Series, base: float,
                     final: float) -> dict[str, object]:
    row: dict[str, object] = {"period": period}
    for name in gains.columns:
        row[f"{name}_contrib_pct"] = float(gains[name].sum() / base * 100.0)
    row["cost_pct"] = float(-costs.sum() / base * 100.0)
    row["total_return_pct"] = (final / base - 1.0) * 100.0
    return row


def _write_outputs_unpublished(
    result: BlendResult, out_dir: Path, argv: list[str] | None = None
) -> None:
    """Write a complete combine artifact set into a private staging directory."""
    out_dir.mkdir(parents=True, exist_ok=True)
    equity = pd.concat([result.nav.rename("nav"), result.nav_gross.rename("nav_gross")], axis=1)
    equity.rename_axis("date").to_csv(out_dir / "equity_curve.csv")

    components = pd.DataFrame(index=result.nav.index)
    components["nav_blend"] = result.nav
    for spec in result.specs:
        components[f"nav_{spec.name}"] = result.component_nav[spec.name]
        components[f"weight_{spec.name}"] = result.weight_drift[spec.name]
    components["traded_notional"] = result.traded
    components["cost"] = result.costs
    components.rename_axis("date").to_csv(out_dir / "components.csv")

    result.attribution.to_csv(out_dir / "attribution.csv", index=False)
    yearly_returns(result.nav).to_csv(out_dir / "yearly_returns.csv", index=False)

    summary = result.summary
    missing = [key for key in SUMMARY_KEYS if key not in summary]
    if missing:
        raise ValueError(f"summary.json is missing contract keys: {missing}")
    (out_dir / "summary.json").write_text(
        json.dumps(json_safe(summary), indent=2) + "\n", encoding="utf-8"
    )
    config_echo = {
        "artifact_contract_version": 2,
        "run_type": "combine",
        "research_posture_id": result.config.research_posture,
        "research_posture": result.config.research_posture_label,
        "blend_is_blind": False,
        "blend_is_nested": False,
        "blend_is_walkforward": False,
        "argv": argv if argv is not None else sys.argv,
        "rebalance": result.config.rebalance,
        "cost_bps": result.config.cost_bps,
        "capital": result.config.capital,
        "cost_convention": "cost_bps per side on traded notional (buys and sells each pay)",
        "allow_late_start": result.config.allow_late_start,
        "allow_legacy_sources": result.config.allow_legacy_sources,
        "source_posture": result.summary["source_posture"],
        "legacy_components": result.summary["legacy_components"],
        "max_ffill_sessions": result.config.max_ffill_sessions,
        "late_start_treatment": ("weight held in cash at 0% until the series begins; the "
                                 "cash->asset conversion pays cost_bps once"),
        "calendar": str(result.config.calendar_path),
        "calendar_rule": ("component navs forward-filled onto reference index sessions for at "
                          "most max_ffill_sessions; longer gaps are rejected"),
        "window_rule": ("start = latest component start (or earliest with --allow-late-start); "
                        "end = earliest component end"),
        "start": result.nav.index[0].strftime("%Y-%m-%d"),
        "end": result.nav.index[-1].strftime("%Y-%m-%d"),
        "n_rebalances": len(result.rebalance_dates),
        "alignment": result.alignment_stats,
        "components": [
            {
                "name": spec.name,
                "weight": spec.weight,
                "path": str(spec.path),
                "resolved_source": str(result.loaded[spec.name].source),
                "value_col": result.loaded[spec.name].value_col,
                "value_col_kind": result.loaded[spec.name].kind,
                "source_posture": result.loaded[spec.name].source_posture,
                "artifact_contract_version": result.loaded[spec.name].artifact_contract_version,
                "run_type": result.loaded[spec.name].run_type,
                "producer": result.loaded[spec.name].producer,
                "source_artifact_id": result.loaded[spec.name].source_artifact_id,
                "source_artifact_sha256": result.loaded[spec.name].source_artifact_sha256,
                "source_manifest_sha256": result.loaded[spec.name].source_manifest_sha256,
                "series_start": result.loaded[spec.name].nav.index[0].strftime("%Y-%m-%d"),
                "series_end": result.loaded[spec.name].nav.index[-1].strftime("%Y-%m-%d"),
            }
            for spec in result.specs
        ],
    }
    (out_dir / "config.json").write_text(
        json.dumps(json_safe(config_echo), indent=2) + "\n", encoding="utf-8"
    )
    write_artifact_manifest(
        out_dir,
        "combine",
        producer="backtest.combine.combine.write_outputs",
        metadata={
            "strategy": result.summary["strategy"],
            "n_sessions": len(result.nav),
            "n_components": len(result.specs),
            "research_posture_id": result.config.research_posture,
            "research_posture": result.config.research_posture_label,
            "blend_is_blind": False,
            "blend_is_nested": False,
            "blend_is_walkforward": False,
        },
        overwrite=True,
        already_locked=True,
    )


def write_outputs(result: BlendResult, out_dir: Path, argv: list[str] | None = None) -> None:
    """Atomically publish the standard combine contract and diagnostics."""
    with atomic_run_directory(out_dir) as stage:
        _write_outputs_unpublished(result, stage, argv)


def _fmt(value: float | None, width: int) -> str:
    """Right-aligned 2dp number; ``None``/NaN metrics render as ``n/a``."""
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return f"{'n/a':>{width}}"
    return f"{value:>{width}.2f}"


def format_report(result: BlendResult) -> str:
    """Human-readable blend report for stdout."""
    summary = result.summary
    lines = [
        f"Blend: {summary['strategy']}",
        f"Window: {summary['start']} .. {summary['end']}  "
        f"({summary['n_sessions']} sessions, rebalance={summary['rebalance']}, "
        f"cost={summary['cost_bps']}bps)",
    ]
    if result.late_components:
        lines.append("Late components (weight in cash until listed date): "
                     + ", ".join(f"{k}@{v.date()}" for k, v in result.late_components.items()))
    lines += [
        "",
        f"  CAGR            {summary['cagr_pct']:>9.2f}%",
        f"  Total return    {summary['total_return_pct']:>9.2f}%",
        f"  Sharpe          {summary['sharpe']:>9.2f}",
        f"  Sortino         {summary['sortino']:>9.2f}",
        f"  Max drawdown    {summary['max_drawdown_pct']:>9.2f}%",
        f"  Calmar          {summary['calmar']:>9.2f}",
        f"  Ann vol         {summary['ann_vol_pct']:>9.2f}%",
        f"  Rebalances      {summary['n_rebalances']:>9d}",
        f"  Friction drag   {summary['total_cost_pct']:>9.2f}% of gross terminal NAV",
        f"  Explicit fees   {summary['explicit_cost_rate_pct']:>9.2f}% (daily-normalised sum)",
        "",
        "Standalone components over the same window:",
    ]
    for spec in result.specs:
        stats = summary["component_metrics"].get(spec.name)
        if stats is None:
            lines.append(f"  {spec.name:<12} weight {spec.weight:>5.1%}  (too short to score)")
            continue
        lines.append(
            f"  {spec.name:<12} weight {spec.weight:>5.1%}  "
            f"CAGR {_fmt(stats['cagr_pct'], 7)}%  Sharpe {_fmt(stats['sharpe'], 5)}  "
            f"MaxDD {_fmt(stats['max_drawdown_pct'], 7)}%"
        )
    lines += ["", "Attribution (contribution to return, %):",
              result.attribution.to_string(index=False, float_format=lambda v: f"{v:.2f}")]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Blend strategy equity curves and overlay assets into one portfolio.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--component", action="append", default=[], metavar="NAME:path:weight",
                        help="repeatable; path may be index:NAME, a run dir, a date,value "
                             "CSV or an OHLCV CSV. Optional 4th field names the value column.")
    parser.add_argument("--rebalance", choices=REBALANCE_CHOICES, default="monthly")
    parser.add_argument("--cost-bps", type=float, default=10.0,
                        help="per side on traded notional (default 10)")
    parser.add_argument("--capital", type=float, default=DEFAULT_CAPITAL,
                        help="rupee reporting base for cost_breakdown (default 1000000)")
    parser.add_argument("--nav-col", default=None,
                        help="default value column for components that need one")
    parser.add_argument("--allow-late-start", action="store_true",
                        help="start at the earliest component; late weights sit in cash")
    parser.add_argument("--start", default=None, help="optional YYYY-MM-DD floor")
    parser.add_argument("--end", default=None, help="optional YYYY-MM-DD cap")
    parser.add_argument("--allow-sparse-calendar", action="store_true",
                        help="skip the calendar-density guard (risk metrics may rescale)")
    parser.add_argument("--max-ffill-sessions", type=int, default=5,
                        help="maximum internal component gap to forward-fill (default 5)")
    parser.add_argument(
        "--allow-legacy-components",
        action="store_true",
        help=("explicitly accept bare CSV or implicit-v1 run components; the output is "
              "labelled explicit-legacy-override"),
    )
    parser.add_argument(
        "--research-posture",
        choices=tuple(RESEARCH_POSTURE_LABELS),
        default=DEFAULT_RESEARCH_POSTURE,
        help=(
            "selection/post-publication posture written to summary.json, config.json, and "
            "artifact_manifest.json (default: unclassified-diagnostic)"
        ),
    )
    parser.add_argument("--calendar", type=Path, default=DEFAULT_CALENDAR,
                        help=f"reference session calendar (default {DEFAULT_CALENDAR})")
    parser.add_argument("--out", type=Path, required=True, help="output run directory")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.component:
        build_parser().error("at least one --component is required")
    specs = [parse_component_spec(text, args.nav_col) for text in args.component]
    config = CombineConfig(
        rebalance=args.rebalance,
        cost_bps=args.cost_bps,
        capital=args.capital,
        allow_late_start=args.allow_late_start,
        start=pd.Timestamp(args.start) if args.start else None,
        end=pd.Timestamp(args.end) if args.end else None,
        calendar_path=args.calendar,
        allow_sparse_calendar=args.allow_sparse_calendar,
        max_ffill_sessions=args.max_ffill_sessions,
        allow_legacy_sources=args.allow_legacy_components,
        research_posture=args.research_posture,
    )
    result = blend(specs, config)
    write_outputs(result, args.out, argv=sys.argv if argv is None else ["combine.py", *argv])
    print(format_report(result))
    print(f"\nWrote {args.out}/: equity_curve.csv summary.json config.json "
          "components.csv attribution.csv yearly_returns.csv artifact_manifest.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
