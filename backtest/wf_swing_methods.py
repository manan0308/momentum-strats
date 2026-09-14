#!/usr/bin/env python3
"""The six podcast swing methods this repo never walked forward.

    python3 wf_swing_methods.py --method kaufman --out outputs/wf_swingm_kaufman

`strategies/swing_methods/` replicated seven methods from a podcast transcript
and scored them full-period on several universes
(`strategies/swing_methods/out/REPORT.md`). Only method 6 was ever walked
forward, as `wf_mtf_trend`. The coverage ledger in
`results/reports/CLASSICAL_OVERLAYS_REPORT.md` therefore lists methods **1-5 and 7** as
the last genuinely open rows in the strategy catalog, with the reason stated:
they need an event-replay driver with entry *and* exit signal panels, which is a
different machine from the monthly-rebalance portfolio driver the rest of the
leaderboard uses. This module is that driver.

    1  kaufman   percentage swing chart          strat_kaufman.py
    2  gann      3-day swing chart               strat_gann.py
    3  taylor    3-day-cycle pullback proxy      strat_taylor.py
    4  flag      flag / pennant breakout proxy   strat_flag.py
    5  breakout  20-day Donchian channel         strat_breakout.py
    6  mtf       multi-timeframe trend alignment strat_mtf.py  (cross-check only)
    7  mtfrs     MTF + relative strength + sector strat_mtfrs.py

WHAT THE ORIGINAL STUDY FOUND, AND WHY THIS ONE EXISTS
------------------------------------------------------
At default parameters on truthful point-in-time data, all seven lost to
equal-weight buy-and-hold (19.0%): kaufman -0.0%, gann +4.9%, taylor -0.5%,
flag +1.0%, breakout +15.0%, mtf +16.5%, mtfrs +8.9%. That is one pass over one
window with one parameter set per method and no selection protocol at all. This
study re-chooses each method's parameters ten times from data that ends before
the window it trades, which is the only way to tell "the rule is dead" from
"that particular parameter set was dead".

THE SIGNAL LOGIC IS IMPORTED, NOT TRANSCRIBED
---------------------------------------------
Unlike `wf_fable_swings`, which had to re-type `sw.py`'s expressions because
FABLE's module could not be imported without FABLE's data layer, every ``build``
here is *the original function object*, imported from
``strategies/swing_methods/``. There is no transcription and therefore no
transcription risk: :func:`load_strategy_modules` imports the real modules and
:func:`_assert_imported_not_reimplemented` checks each one still exposes the
``build`` this module expects.

The single exception is ``strat_mtfrs``'s sector map. The generation-bound
default uses official dated classifications where available and a labelled
static-unsynchronised Desktop fallback elsewhere. It is runnable across the
wider history with a mandatory ``noncausal-research`` posture, not as a pure
causal estimate. ``--allow-static-sector-map`` bypasses official intervals only
for pure-static legacy diagnostics.

THE SIMULATOR IS THE ORIGINAL ONE, WITH THE COST MODEL MADE PLUGGABLE
---------------------------------------------------------------------
:func:`portfolio_sim` is a port of ``strategies/swing_methods/sim.py``'s
function of the same name, with its conventions intact: signal on day-t close,
fill at day-t+1 open, long-only, ten equal-weight 10% slots, candidates ranked
by ``score`` (126-day return unless the method supplies its own), ``member``
gating new entries only so holdings ride through a membership exit, suspended
names retrying the exit next day, and delisted holdings force-exited at the last
traded price. :func:`test_sim_matches_reference` re-runs the original module's
own simulator on identical inputs and asserts the two agree, so the port is
checked rather than asserted.

The one deliberate change is the cost model. ``sim.py`` hard-codes
``COST = 0.002`` — 0.2% per side, flat — which is that study's convention. The
leaderboard's convention is Groww itemised delivery charges on real rupee order
values plus 5 bps slippage. Both are run and both are reported, because a
0.2%/side flat charge is roughly 14 bps *more* per side than Groww delivery at
₹1 lakh order sizes, and on methods that trade as fast as Taylor's the choice of
cost model is worth more than the choice of signal:

    --costs leaderboard   Groww itemised + 5 bps slippage   (the leaderboard column)
    --costs native        flat 0.2% per side, no slippage   (swing_methods' own column)

Neither is "the" answer. The native column is what makes this study comparable
with `strategies/swing_methods/out/REPORT.md`; the leaderboard column is what
makes it comparable with every other row in
`results/record/WALKFORWARD_LEADERBOARD.md`.

WHAT THIS SHARES WITH THE REST OF THE LEADERBOARD
-------------------------------------------------
Everything else: the point-in-time Nifty-500 panel with delisted names kept, the
≥ ₹1 cr / 63-day median turnover filter, the expanding train window from
2014-01-01, ten 12-month blind folds 2017-01-02 → 2026-07-24, parameters locked
by train Sharpe before each window opens, and ₹10 lakh of capital. The fold
layout and continuous scheduling are `wf_family`'s, unmodified.
"""
from __future__ import annotations

import argparse
import importlib
import itertools
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, Final, Sequence

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wf_family  # noqa: E402
from costs import CostModel, build_cost_model  # noqa: E402
from data_api import OhlcvStore, Universe  # noqa: E402
from sector_data import (  # noqa: E402
    OFFICIAL_COVERAGE_END,
    OFFICIAL_COVERAGE_START,
    SECTOR_CLASSIFICATION_MANIFEST,
    SECTOR_CLASSIFICATION_PARQUET,
    load_sector_classification_history,
    official_pit_sector_history,
    official_sector_posture,
    sector_classification_panel,
    sector_data_posture,
)
from wf_family import Context, build_context, walk_forward  # noqa: E402
from wf_hitpicks import (  # noqa: E402
    FALLBACK_SECTOR_PARQUET,
    PIT_SECTOR_CSV,
    UNKNOWN,
    load_sector_map,
)

REPO: Final[Path] = Path(__file__).resolve().parent.parent
SWING_DIR: Final[Path] = REPO / "backtest" / "strategy_sources" / "swing_methods"

SLOTS: Final[int] = 10
SLOT_WEIGHT: Final[float] = 0.10
BPS: Final[float] = 1e4

# swing_methods/sim.py's own convention, kept so the native column reproduces it.
NATIVE_COST_PER_SIDE: Final[float] = 0.002

METHODS: Final[dict[str, str]] = {
    "kaufman": "strat_kaufman",
    "gann": "strat_gann",
    "taylor": "strat_taylor",
    "flag": "strat_flag",
    "breakout": "strat_breakout",
    "mtf": "strat_mtf",
    "mtfrs": "strat_mtfrs",
}

METHOD_NUMBER: Final[dict[str, int]] = {
    "kaufman": 1, "gann": 2, "taylor": 3, "flag": 4, "breakout": 5, "mtf": 6, "mtfrs": 7,
}

# The axes each method is tuned on. Every grid below brackets that method's own
# DEFAULTS literal rather than searching away from it, so the walk-forward can
# reproduce the published default if the default is what train Sharpe wants.
METHOD_AXES: Final[dict[str, tuple[str, ...]]] = {
    "kaufman": ("pct",),
    "gann": ("days",),
    "taylor": ("down_days", "max_hold"),
    "flag": ("pole_ret", "flag_range"),
    "breakout": ("n", "n_exit"),
    "mtf": ("entry_mode", "exit_mode"),
    "mtfrs": ("entry_mode", "exit_mode", "top_k"),
}

DEFAULT_GRIDS: Final[dict[str, str]] = {
    "kaufman": "pct=0.03,0.05,0.08",
    "gann": "days=2,3,4",
    "taylor": "down_days=2,3;max_hold=4,8",
    "flag": "pole_ret=0.15,0.20;flag_range=0.08,0.10",
    "breakout": "n=20,40;n_exit=10,20",
    "mtf": "entry_mode=breakout20,fresh_align;exit_mode=sma50,sma100",
    "mtfrs": "entry_mode=breakout20,fresh_align;exit_mode=sma50,sma100;top_k=3,5",
}

# Axes whose values are names rather than numbers.
STRING_AXES: Final[frozenset[str]] = frozenset({"entry_mode", "exit_mode"})
# Axes the strategy modules require as ints.
INT_AXES: Final[frozenset[str]] = frozenset(
    {"days", "down_days", "max_hold", "n", "n_exit", "top_k", "sma"}
)


class StaticSectorMapError(ValueError):
    """A present-day sector snapshot was offered to an historical strategy."""


SECTOR_INTERVAL_COLUMNS: Final[tuple[str, str]] = ("effective_from", "effective_to")


# --------------------------------------------------------------------------- #
# importing the original strategy modules
# --------------------------------------------------------------------------- #
def _load_pit_sector_intervals(path: Path = SECTOR_CLASSIFICATION_PARQUET) -> pd.DataFrame:
    """Load and normalize dated sector intervals; static snapshots fail closed."""
    if path.resolve() == SECTOR_CLASSIFICATION_PARQUET.resolve():
        return load_sector_classification_history(path=path)
    frame = pd.read_parquet(path).copy()
    missing_dates = [name for name in SECTOR_INTERVAL_COLUMNS if name not in frame.columns]
    if missing_dates:
        raise StaticSectorMapError(
            f"{path.name} is a static, non-PIT sector snapshot; missing {missing_dates}. "
            "Accurate MTF-RS needs symbol, sector, effective_from and effective_to. "
            "Use --allow-static-sector-map only for a non-causal diagnostic."
        )
    symbol_column = "symbol" if "symbol" in frame.columns else "ticker" if "ticker" in frame.columns else None
    sector_column = (
        "sector_final" if "sector_final" in frame.columns
        else "sector" if "sector" in frame.columns else None
    )
    if symbol_column is None or sector_column is None:
        raise StaticSectorMapError(
            f"{path.name} lacks a symbol/ticker or sector/sector_final column"
        )
    out = pd.DataFrame({
        "symbol": frame[symbol_column].astype(str).str.replace(".NS", "", regex=False).str.strip().str.upper(),
        "sector": frame[sector_column].astype(str).str.strip(),
        "effective_from": pd.to_datetime(frame["effective_from"], errors="coerce"),
        "effective_to": pd.to_datetime(frame["effective_to"], errors="coerce"),
    })
    if out["effective_from"].isna().any():
        raise StaticSectorMapError("PIT sector history has missing/unparseable effective_from")
    bad = out["effective_to"].notna() & (out["effective_to"] < out["effective_from"])
    if bool(bad.any()):
        raise StaticSectorMapError("PIT sector history has effective_to before effective_from")
    invalid_sector = out["sector"].str.lower().isin({"", "nan", "none", "unknown"})
    return out.loc[~invalid_sector].sort_values(["symbol", "effective_from"]).reset_index(drop=True)


def repo_sector_map(
    *, allow_static_sector_map: bool = False, sector_mode: str = "hybrid"
) -> pd.Series | pd.DataFrame:
    """Dated intervals by default; present-day mapping only by explicit opt-in."""
    if not allow_static_sector_map:
        history = _load_pit_sector_intervals()
        if sector_mode == "hybrid":
            return history
        if sector_mode == "official-pit":
            return official_pit_sector_history(history)
        raise ValueError(f"unknown sector mode {sector_mode!r}")
    if sector_mode != "hybrid":
        raise ValueError("--allow-static-sector-map cannot be combined with official-pit mode")
    mapping = load_sector_map()
    if not mapping:
        raise RuntimeError(f"sector map is empty; checked {PIT_SECTOR_CSV}")
    return pd.Series(mapping, name="sector")


def load_strategy_modules(
    *, allow_static_sector_map: bool = False, sector_mode: str = "hybrid"
) -> dict[str, ModuleType]:
    """Import the real ``strat_*`` modules and repoint the one broken dependency.

    ``strat_mtfrs`` imports ``data`` for ``sector_map`` only; that one attribute
    is replaced with :func:`repo_sector_map`. Nothing else in any module is
    touched, so every ``build`` below is the function the original study ran.
    """
    if not SWING_DIR.is_dir():
        raise FileNotFoundError(f"swing methods not found at {SWING_DIR}")
    sys.path.insert(0, str(SWING_DIR))
    swing_data = importlib.import_module("data")
    swing_data.sector_map = (  # type: ignore[attr-defined]
        lambda: repo_sector_map(
            allow_static_sector_map=allow_static_sector_map,
            sector_mode=sector_mode,
        )
    )
    modules = {name: importlib.import_module(mod) for name, mod in METHODS.items()}
    for name, module in modules.items():
        _assert_imported_not_reimplemented(name, module)
    return modules


def _assert_imported_not_reimplemented(name: str, module: ModuleType) -> None:
    """The imported module must be the file on disk and must expose ``build``."""
    expected = SWING_DIR / f"{METHODS[name]}.py"
    actual = Path(getattr(module, "__file__", ""))
    if actual.resolve() != expected.resolve():
        raise RuntimeError(f"{name}: imported {actual}, expected {expected}")
    if not callable(getattr(module, "build", None)):
        raise RuntimeError(f"{name}: {expected} has no callable build()")


# --------------------------------------------------------------------------- #
# panels
# --------------------------------------------------------------------------- #
def build_panels(store: OhlcvStore, universe: Universe) -> dict[str, pd.DataFrame]:
    """``sim.py``'s panel dict, on this repo's PIT store and eligibility mask.

    ``member`` is the leaderboard's own eligible panel — point-in-time Nifty-500
    membership intersected with the ≥ ₹1 cr / 63-day turnover floor — which plays
    exactly the role ``data.load_pit``'s ``member`` panel plays in the original
    study, with the liquidity filter added because every other row on the
    leaderboard carries it.
    """
    calendar = store.calendar()
    panels = {f: store.panel(f).reindex(calendar) for f in ("open", "high", "low", "close", "volume")}
    columns = panels["close"].columns
    panels["member"] = (
        universe.eligible_panel.reindex(index=calendar, columns=columns)
        .fillna(False)
        .astype(bool)
    )
    return panels


# --------------------------------------------------------------------------- #
# parameters
# --------------------------------------------------------------------------- #
def _cast(axis: str, text: str) -> Any:
    if axis in STRING_AXES:
        return text
    if axis in INT_AXES:
        return int(text)
    return float(text)


@dataclass(frozen=True)
class SwingMethodParams:
    """One method's tuned axes, as the keys its own ``build`` expects."""

    method: str
    values: tuple[tuple[str, Any], ...]

    def __post_init__(self) -> None:
        if self.method not in METHODS:
            raise ValueError(f"unknown method {self.method!r}")
        names = {k for k, _ in self.values}
        if names != set(METHOD_AXES[self.method]):
            raise ValueError(
                f"{self.method}: got axes {sorted(names)}, "
                f"expected {sorted(METHOD_AXES[self.method])}"
            )

    @property
    def label(self) -> str:
        return "_".join(f"{k}{v}" for k, v in self.values)

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.values}

    @property
    def build_kwargs(self) -> dict[str, Any]:
        """What is handed to the strategy module's ``build``.

        ``max_hold`` is a simulator argument for every method except Taylor,
        whose own ``DEFAULTS`` carries it, so it is passed through only there.
        """
        out = self.as_dict()
        if self.method != "taylor":
            out.pop("max_hold", None)
        return out


def parse_grid(method: str, text: str) -> list[SwingMethodParams]:
    axes = METHOD_AXES[method]
    parsed = wf_family.parse_axes(text, axes)
    values = [[(a, _cast(a, v)) for v in parsed[a]] for a in axes]
    return [SwingMethodParams(method=method, values=tuple(c)) for c in itertools.product(*values)]


# --------------------------------------------------------------------------- #
# the simulator — a port of strategies/swing_methods/sim.py::portfolio_sim
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class SimCosts:
    """How one order's rupee cost is charged.

    ``model`` is the repo's itemised cost model; ``slippage_bps`` is charged on
    top of it, adverse on both sides, exactly as ``engine.py`` charges it. The
    native profile is this same object with a flat 20 bps model and zero
    slippage, which reproduces ``sim.py``'s ``COST = 0.002``.
    """

    model: CostModel
    slippage_bps: float
    capital: float

    def buy_multiplier(self, value_inr: float) -> float:
        """Rupees paid per rupee of stock bought, including cost and slippage."""
        slip = self.slippage_bps / BPS
        return (1.0 + slip) * (1.0 + self.model.effective_bps(value_inr, "buy") / BPS)

    def sell_multiplier(self, value_inr: float) -> float:
        """Rupees received per rupee of stock sold, net of cost and slippage."""
        slip = self.slippage_bps / BPS
        return (1.0 - slip) * (1.0 - self.model.effective_bps(value_inr, "sell") / BPS)


@dataclass
class SimResult:
    nav: pd.Series
    exposure: pd.Series
    trades: pd.DataFrame


def portfolio_sim(
    panels: dict[str, pd.DataFrame],
    entry: pd.DataFrame,
    exit_: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    costs: SimCosts,
    score: pd.DataFrame | None = None,
    max_pos: int = SLOTS,
    weight: float = SLOT_WEIGHT,
    max_hold: int | pd.Series | None = None,
) -> SimResult:
    """``sim.py::portfolio_sim`` with rupee-denominated costs.

    Every convention is the original's: signals form on day-t close and fill at
    day-t+1 open; ``member`` gates new entries only; suspended names retry the
    exit next session; a holding whose price series ends is force-exited at its
    last traded price. The only change is that cost is charged in rupees from
    :class:`SimCosts` rather than as a hard-coded 0.2% price haircut, which is
    what lets the same simulator produce both cost columns.
    """
    close_df = panels["close"].loc[start:end]
    if len(close_df) < 2:
        raise ValueError(f"window {start.date()}..{end.date()} has {len(close_df)} sessions")
    idx, cols = close_df.index, close_df.columns
    close = close_df.to_numpy(dtype=float)
    open_ = panels["open"].loc[start:end].to_numpy(dtype=float)
    entry_np = entry.reindex(index=panels["close"].index, columns=cols).loc[start:end] \
        .fillna(False).to_numpy(dtype=bool)
    exit_np = exit_.reindex(index=panels["close"].index, columns=cols).loc[start:end] \
        .fillna(False).to_numpy(dtype=bool)
    member_np = panels["member"].loc[start:end].to_numpy(dtype=bool)
    if score is None:
        score = panels["close"].pct_change(126, fill_method=None)
    score_np = score.reindex(index=panels["close"].index, columns=cols).loc[start:end] \
        .to_numpy(dtype=float)

    valid = ~np.isnan(close)
    last_valid = np.where(valid.any(axis=0), len(idx) - 1 - np.argmax(valid[::-1], axis=0), -1)

    capital = costs.capital
    cash = capital
    positions: dict[int, dict[str, Any]] = {}
    pending_exits: set[int] = set()
    pending_entries: list[int] = []
    equity_hist: list[float] = []
    exposure_hist: list[float] = []
    trades: list[dict[str, Any]] = []

    def mark(px_row: np.ndarray) -> float:
        total = cash
        for j, pos in positions.items():
            px = px_row[j]
            if not np.isnan(px):
                pos["last_px"] = px
            total += pos["shares"] * pos["last_px"]
        return total

    def close_position(j: int, i: int, px: float, reason: str) -> None:
        nonlocal cash
        pos = positions.pop(j)
        gross = pos["shares"] * px
        proceeds = gross * costs.sell_multiplier(gross)
        cash += proceeds
        trades.append({
            "symbol": cols[j],
            "entry_date": idx[pos["entry_i"]],
            "exit_date": idx[i],
            "days_held": i - pos["entry_i"],
            "net_return_pct": (proceeds / pos["cost_basis"] - 1.0) * 100.0,
            "exit_reason": reason,
        })

    for i in range(len(idx)):
        # 1) exits queued yesterday, filled at today's open
        for j in list(pending_exits):
            if j not in positions:
                pending_exits.discard(j)
                continue
            px = open_[i, j]
            if np.isnan(px):
                if i > last_valid[j]:
                    close_position(j, i, positions[j]["last_px"], "delist")
                    pending_exits.discard(j)
                continue
            close_position(j, i, px, "signal")
            pending_exits.discard(j)

        # 2) entries queued yesterday, filled at today's open
        equity_at_open = mark(open_[i])
        for j in pending_entries:
            if len(positions) >= max_pos:
                break
            px = open_[i, j]
            if np.isnan(px) or j in positions:
                continue
            alloc = min(weight * equity_at_open, cash)
            if alloc <= 0.0:
                continue
            gross = alloc / costs.buy_multiplier(alloc)
            shares = gross / px
            if shares <= 0.0:
                continue
            cash -= alloc
            positions[j] = {"shares": shares, "entry_px": px, "entry_i": i,
                            "last_px": px, "cost_basis": alloc}
        pending_entries = []

        # 3) mark at the close, then queue tomorrow's exits and entries
        equity = mark(close[i])
        equity_hist.append(equity)
        exposure_hist.append((equity - cash) / equity if equity > 0.0 else 0.0)

        hold_limit = (
            max_hold.reindex(idx).iloc[i] if isinstance(max_hold, pd.Series) else max_hold
        )
        for j, pos in positions.items():
            if (i > last_valid[j] or exit_np[i, j]
                    or (hold_limit is not None and not pd.isna(hold_limit)
                        and i - pos["entry_i"] >= int(hold_limit))):
                pending_exits.add(j)

        slots = max_pos - (len(positions) - len(pending_exits & set(positions)))
        if slots > 0:
            cand = np.flatnonzero(entry_np[i] & member_np[i] & valid[i])
            cand = [j for j in cand if j not in positions]
            cand.sort(key=lambda j: -(score_np[i, j] if not np.isnan(score_np[i, j]) else -9e9))
            pending_entries = cand[:slots]

    return SimResult(
        nav=pd.Series(equity_hist, index=idx),
        exposure=pd.Series(exposure_hist, index=idx),
        trades=pd.DataFrame(
            trades,
            columns=["symbol", "entry_date", "exit_date", "days_held",
                     "net_return_pct", "exit_reason"],
        ),
    )


# --------------------------------------------------------------------------- #
# signal cache
# --------------------------------------------------------------------------- #
class SignalCache:
    """One ``build`` call per parameter combo, over the whole panel.

    Kaufman's and Gann's ``build`` walk every symbol in a Python loop, so a
    rebuild per fold per window would dominate the run. The signals do not depend
    on the window, so they are built once and sliced.
    """

    def __init__(self, module: ModuleType, panels: dict[str, pd.DataFrame], method: str) -> None:
        self._module = module
        self._panels = panels
        self._method = method
        self._by_label: dict[str, dict[str, Any]] = {}
        self.hits = 0
        self.misses = 0

    def signals(self, params: SwingMethodParams) -> dict[str, Any]:
        cached = self._by_label.get(params.label)
        if cached is not None:
            self.hits += 1
            return cached
        self.misses += 1
        built = self._module.build(self._panels, params.build_kwargs)
        for key in ("entry", "exit"):
            frame = built[key]
            if not isinstance(frame, pd.DataFrame):
                raise TypeError(f"{self._method}: build returned {key!r} as {type(frame)}")
            built[key] = frame.fillna(False).astype(bool)
        self._by_label[params.label] = built
        return built

    def entry_counts(self) -> dict[str, int]:
        return {label: int(sig["entry"].to_numpy().sum()) for label, sig in self._by_label.items()}


# --------------------------------------------------------------------------- #
# runner
# --------------------------------------------------------------------------- #
class MethodRunner:
    """``run(params, start, end) -> nav``, keeping the blind folds' trades."""

    def __init__(
        self,
        cache: SignalCache,
        panels: dict[str, pd.DataFrame],
        costs: SimCosts,
        method: str,
        test_windows: set[tuple[pd.Timestamp, pd.Timestamp]],
    ) -> None:
        self._cache = cache
        self._panels = panels
        self._costs = costs
        self._method = method
        self._test_windows = test_windows
        self.oos_trades: dict[tuple[str, pd.Timestamp, pd.Timestamp], pd.DataFrame] = {}
        self.oos_exposure: dict[tuple[str, pd.Timestamp, pd.Timestamp], pd.Series] = {}
        self.continuous_result: SimResult | None = None

    def __call__(
        self, params: SwingMethodParams, start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.Series:
        sig = self._cache.signals(params)
        result = portfolio_sim(
            self._panels, sig["entry"], sig["exit"], start, end,
            costs=self._costs,
            score=sig.get("score"),
            max_hold=sig.get("max_hold"),
        )
        if (pd.Timestamp(start), pd.Timestamp(end)) in self._test_windows:
            key = (params.label, pd.Timestamp(start), pd.Timestamp(end))
            self.oos_trades[key] = result.trades
            self.oos_exposure[key] = result.exposure
        return result.nav

    def run_schedule(
        self,
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        """Compose date-effective signal panels, then simulate positions once."""
        if not schedule:
            raise ValueError("empty OOS parameter schedule")
        index = self._panels["close"].index
        columns = self._panels["close"].columns
        entry = pd.DataFrame(False, index=index, columns=columns)
        exit_ = pd.DataFrame(False, index=index, columns=columns)
        score = self._panels["close"].pct_change(126, fill_method=None)
        max_hold = pd.Series(index=index, dtype=float)

        for item in schedule:
            params = item.params
            if not isinstance(params, SwingMethodParams):
                raise TypeError(f"expected SwingMethodParams, got {type(params).__name__}")
            signals = self._cache.signals(params)
            rows = index[(index >= item.active_start) & (index <= item.active_end)]
            entry.loc[rows] = signals["entry"].reindex(index=rows, columns=columns).fillna(False)
            exit_.loc[rows] = signals["exit"].reindex(index=rows, columns=columns).fillna(False)
            if signals.get("score") is not None:
                score.loc[rows] = signals["score"].reindex(index=rows, columns=columns)
            limit = signals.get("max_hold")
            if limit is not None:
                max_hold.loc[rows] = int(limit)

        self.continuous_result = portfolio_sim(
            self._panels, entry, exit_, start, end,
            costs=self._costs, score=score,
            max_hold=max_hold if max_hold.notna().any() else None,
        )
        return self.continuous_result.nav


# --------------------------------------------------------------------------- #
# self-checks
# --------------------------------------------------------------------------- #
def test_sim_matches_reference(
    panels: dict[str, pd.DataFrame], module: ModuleType, params: SwingMethodParams,
    start: pd.Timestamp, end: pd.Timestamp,
) -> dict[str, Any]:
    """Assert this port reproduces ``sim.py``'s own simulator.

    Run at the native cost profile — flat 0.2% per side, no slippage — which is
    the only setting where the two are supposed to agree, because that is the
    charge ``sim.py`` hard-codes. Agreement here is what licenses the claim that
    the leaderboard column differs from the published numbers *because of the
    cost model and the protocol*, and not because the simulator was rewritten.
    """
    reference = importlib.import_module("sim")
    built = module.build(panels, params.build_kwargs)
    ref = reference.portfolio_sim(
        panels, built["entry"], built["exit"], str(start.date()), str(end.date()),
        score=built.get("score"), max_hold=built.get("max_hold"),
    )
    ours = portfolio_sim(
        panels, built["entry"].fillna(False).astype(bool),
        built["exit"].fillna(False).astype(bool), start, end,
        costs=SimCosts(model=build_cost_model("flat", NATIVE_COST_PER_SIDE * BPS),
                       slippage_bps=0.0, capital=1.0),
        score=built.get("score"), max_hold=built.get("max_hold"),
    )
    ref_nav = ref.equity / float(ref.equity.iloc[0])
    our_nav = ours.nav / float(ours.nav.iloc[0])
    aligned = pd.concat([ref_nav, our_nav], axis=1).dropna()
    gap = float((aligned.iloc[:, 0] - aligned.iloc[:, 1]).abs().max())
    ref_total = float(ref_nav.iloc[-1] - 1.0) * 100.0
    our_total = float(our_nav.iloc[-1] - 1.0) * 100.0
    check = {
        "window": f"{start.date()}..{end.date()}",
        "params": params.as_dict(),
        "reference_total_return_pct": round(ref_total, 4),
        "port_total_return_pct": round(our_total, 4),
        "max_abs_nav_gap": round(gap, 10),
        "reference_trades": int(len(ref.trades)),
        "port_trades": int(len(ours.trades)),
        "passed": bool(gap < 1e-9 and len(ref.trades) == len(ours.trades)),
    }
    if not check["passed"]:
        raise AssertionError(
            f"simulator port does not reproduce sim.py: max NAV gap {gap:.3e}, "
            f"trades {len(ref.trades)} vs {len(ours.trades)}"
        )
    return check


def sector_map_coverage(
    panels: dict[str, pd.DataFrame], *, allow_static_sector_map: bool = False,
    sector_mode: str = "hybrid",
) -> dict[str, Any]:
    """How much of the panel the sector map actually classifies.

    ``strat_mtfrs``'s ``group_gate`` drops anything it cannot classify into an
    ``UNKNOWN`` bucket that is never ranked and therefore never passes the gate.
    A thin map would silently shrink the method's tradable universe rather than
    erroring, so the share is measured and reported.
    """
    mapping = repo_sector_map(
        allow_static_sector_map=allow_static_sector_map, sector_mode=sector_mode
    )
    columns = pd.Index(panels["close"].columns)
    if isinstance(mapping, pd.DataFrame):
        symbols = pd.Index(mapping["symbol"].unique())
        named = pd.Series(
            np.where(columns.isin(symbols), "PIT_INTERVAL", UNKNOWN), index=columns
        )
        source = str(SECTOR_CLASSIFICATION_PARQUET)
        interval_rows = int(len(mapping))
        effective_from = str(mapping["effective_from"].min().date())
        finite_end = mapping["effective_to"].dropna()
        effective_to = str(finite_end.max().date()) if len(finite_end) else None
        distinct_sectors = int(mapping["sector"].nunique())
        quality_counts = {
            str(key): int(value)
            for key, value in mapping["quality_status"].value_counts().items()
        }
    else:
        named = mapping.reindex(columns).fillna(UNKNOWN)
        source = f"{PIT_SECTOR_CSV.name} + {FALLBACK_SECTOR_PARQUET.name}"
        interval_rows = 0
        effective_from = None
        effective_to = None
        distinct_sectors = int(named[named.ne(UNKNOWN)].nunique())
    classified = named.ne(UNKNOWN)
    if not isinstance(mapping, pd.DataFrame):
        quality_counts = {"static_legacy_diagnostic": int(classified.sum())}
    return {
        "map_symbols": (
            int(mapping["symbol"].nunique())
            if isinstance(mapping, pd.DataFrame) else int(len(mapping))
        ),
        "panel_symbols": int(len(columns)),
        "classified": int(classified.sum()),
        "classified_pct": round(float(classified.mean() * 100.0), 1),
        "distinct_sectors": distinct_sectors,
        "source": source,
        "pit_intervals": isinstance(mapping, pd.DataFrame),
        "interval_rows": interval_rows,
        "effective_from": effective_from,
        "effective_to": effective_to,
        "causal": (
            bool(mapping["is_causal"].all())
            if isinstance(mapping, pd.DataFrame) else False
        ),
        "quality_counts": quality_counts,
        "note": "unclassified names fall into UNKNOWN, which group_gate never ranks "
                "and which therefore never passes the sector gate",
    }


def enforce_official_sector_coverage(
    panels: dict[str, pd.DataFrame], dates: pd.DatetimeIndex
) -> dict[str, object]:
    """Intersect eligibility with exact archive rows and audit every exclusion."""
    history = repo_sector_map(sector_mode="official-pit")
    if not isinstance(history, pd.DataFrame):
        raise RuntimeError("official PIT sector mode did not return dated intervals")
    index = pd.DatetimeIndex(dates)
    member = panels["member"].reindex(index=index).fillna(False).astype(bool)
    quality = sector_classification_panel(
        history, index, member.columns, field="quality_status"
    )
    missing = member & quality.ne("official_pit")
    missing_cells = int(missing.to_numpy().sum())
    eligible_cells = int(member.to_numpy().sum())
    exact_member = member & quality.eq("official_pit")
    exact_cells = int(exact_member.to_numpy().sum())
    if not exact_cells:
        raise StaticSectorMapError(
            "official-pit sector mode has no exactly classified eligible symbol-sessions"
        )
    panels["member"].loc[index, member.columns] = exact_member
    first_missing = None
    if missing_cells:
        first_date, first_symbol = missing.stack().loc[lambda s: s].index[0]
        first_missing = {
            "date": pd.Timestamp(first_date).date().isoformat(),
            "symbol": str(first_symbol),
        }
    return {
        "raw_nifty500_eligible_symbol_sessions": eligible_cells,
        "exact_official_eligible_symbol_sessions": exact_cells,
        "excluded_unclassified_symbol_sessions": missing_cells,
        "coverage_pct": round(100.0 * exact_cells / eligible_cells, 4),
        "first_excluded": first_missing,
        "policy": "entry universe intersected with exact official sector snapshot",
        "validated_from": index.min().date().isoformat(),
        "validated_to": index.max().date().isoformat(),
    }


def sector_output_posture(
    allow_static_sector_map: bool, *, sector_mode: str = "hybrid"
) -> dict[str, object]:
    """Claims permitted for the selected sector-data mode."""
    if not allow_static_sector_map:
        return official_sector_posture() if sector_mode == "official-pit" else {}
    return {
        "data_posture": "noncausal-diagnostic",
        "research_label": "NONCAUSAL DIAGNOSTIC: static present-day sector map",
        "accuracy_claim": "not eligible for accurate engine-v2 research",
        "noncausal_reason": "sector classifications lack effective_from/effective_to",
    }


# --------------------------------------------------------------------------- #
def build_costs(profile: str, args: argparse.Namespace) -> tuple[SimCosts, dict[str, Any]]:
    if profile == "leaderboard":
        model = build_cost_model(args.cost_model, args.cost_bps)
        slippage = args.slippage_bps
        note = ("Groww itemised delivery costs on real rupee order values plus "
                f"{slippage:g} bps slippage — the leaderboard's convention")
    elif profile == "native":
        model = build_cost_model("flat", NATIVE_COST_PER_SIDE * BPS)
        slippage = 0.0
        note = ("flat 0.2% per side, no slippage — strategies/swing_methods/sim.py's "
                "own COST literal, so this column is comparable with out/REPORT.md")
    else:
        raise ValueError(f"unknown cost profile {profile!r}")
    costs = SimCosts(model=model, slippage_bps=slippage, capital=args.capital)
    described = {
        "profile": profile,
        "cost_model": model.name,
        "slippage_bps": slippage,
        "note": note,
        "round_trip_bps_at_1lakh": round(model.round_trip_bps(100_000.0), 2),
    }
    return costs, described


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--method", required=True, choices=list(METHODS))
    p.add_argument("--costs", choices=("leaderboard", "native"), default="leaderboard",
                   help="which cost convention to charge; both are reported in the study")
    p.add_argument(
        "--allow-static-sector-map",
        action="store_true",
        help="MTF-RS only: allow present-day sector labels as a NONCAUSAL diagnostic",
    )
    p.add_argument(
        "--sector-mode",
        choices=("hybrid", "official-pit"),
        default="hybrid",
        help=("MTF-RS only: full-history labelled hybrid, or exact official PIT "
              "within the verified 2013-04-30..2022-04-29 Nifty500 window"),
    )
    p.add_argument("--skip-sim-check", action="store_true",
                   help="skip the sim.py equivalence check (it costs one extra full-span run)")
    wf_family.add_common_args(p, default_grid="", default_rebalance="event-swing")
    args = p.parse_args()
    if not args.grid:
        args.grid = DEFAULT_GRIDS[args.method]
    # Every method is ranked by a 126-session return. MTF additionally needs
    # SMA200 plus a ten-session slope; MTF-RS reuses that alignment.
    args.min_history_days = 210 if args.method in {"mtf", "mtfrs"} else 127
    if args.allow_static_sector_map and args.method != "mtfrs":
        raise ValueError("--allow-static-sector-map applies only to --method mtfrs")
    if args.sector_mode != "hybrid" and args.method != "mtfrs":
        raise ValueError("--sector-mode applies only to --method mtfrs")
    if args.allow_static_sector_map and args.sector_mode != "hybrid":
        raise ValueError("static diagnostic and official-pit sector modes are exclusive")
    if args.method == "mtfrs" and args.sector_mode == "official-pit":
        if args.universe != "nifty500":
            raise ValueError("official-pit sector mode requires --universe nifty500")
        requested_start = min(
            pd.Timestamp(args.warmup_start), pd.Timestamp(args.train_start),
            pd.Timestamp(args.first_test_start),
        )
        if requested_start < OFFICIAL_COVERAGE_START or pd.Timestamp(args.end) > OFFICIAL_COVERAGE_END:
            raise ValueError(
                "official-pit sector mode is bounded to "
                f"{OFFICIAL_COVERAGE_START.date()}..{OFFICIAL_COVERAGE_END.date()}"
            )

    started = time.time()
    combos = parse_grid(args.method, args.grid)
    if len(combos) > 8:
        raise ValueError(f"grid has {len(combos)} combos; this study caps methods at 8")

    if args.method == "mtfrs":
        # Validate before loading the price panel or starting any expensive work.
        repo_sector_map(
            allow_static_sector_map=args.allow_static_sector_map,
            sector_mode=args.sector_mode,
        )
        if args.allow_static_sector_map:
            print(
                "WARNING: static sector classifications are future-leaky; this run "
                "is a NONCAUSAL DIAGNOSTIC and cannot be published as accurate v2"
            )
    modules = load_strategy_modules(
        allow_static_sector_map=args.allow_static_sector_map,
        sector_mode=args.sector_mode,
    )
    module = modules[args.method]
    ctx: Context = build_context(args)
    if args.method == "mtfrs":
        sector_inputs = (
            (PIT_SECTOR_CSV, FALLBACK_SECTOR_PARQUET)
            if args.allow_static_sector_map
            else (SECTOR_CLASSIFICATION_PARQUET, SECTOR_CLASSIFICATION_MANIFEST)
        )
        ctx = wf_family.with_data_inputs(ctx, *sector_inputs)
    panels = build_panels(ctx.store, ctx.universe)
    official_sector_validation = None
    if args.method == "mtfrs" and args.sector_mode == "official-pit":
        official_sector_validation = enforce_official_sector_coverage(panels, ctx.sessions)
    member = panels["member"].loc[ctx.sessions].sum(axis=1)
    print(f"method {args.method} (swing method {METHOD_NUMBER[args.method]}) "
          f"from {Path(module.__file__).name}")
    print(f"  eligible names/day: min {int(member.min())} median {int(member.median())} "
          f"max {int(member.max())}")

    sector_info: dict[str, Any] | None = None
    if args.method == "mtfrs":
        sector_info = sector_map_coverage(
            panels,
            allow_static_sector_map=args.allow_static_sector_map,
            sector_mode=args.sector_mode,
        )
        if official_sector_validation is not None:
            sector_info["eligible_coverage"] = official_sector_validation
        print(f"  sector map: {sector_info['classified']}/{sector_info['panel_symbols']} "
              f"symbols classified ({sector_info['classified_pct']}%), "
              f"{sector_info['distinct_sectors']} sectors")

    costs, cost_info = build_costs(args.costs, args)
    print(f"  costs: {cost_info['note']}")
    print(f"         round trip at Rs 1 lakh = {cost_info['round_trip_bps_at_1lakh']} bps")

    sim_check: dict[str, Any] | None = None
    if not args.skip_sim_check:
        print("  checking the simulator port against strategies/swing_methods/sim.py ...")
        sim_check = test_sim_matches_reference(
            panels, module, combos[0], ctx.sessions[0], ctx.sessions[-1]
        )
        print(f"    OK: {sim_check['port_trades']} trades, "
              f"total return {sim_check['port_total_return_pct']}% both ways, "
              f"max NAV gap {sim_check['max_abs_nav_gap']:.1e}")

    cache = SignalCache(module, panels, args.method)
    test_windows = {(ts, te) for _, ts, te in ctx.folds}
    runner = MethodRunner(cache, panels, costs, args.method, test_windows)
    axes = METHOD_AXES[args.method]
    fields = {a: (lambda q, _a=a: q.as_dict()[_a]) for a in axes}

    def extra_summary() -> dict[str, Any]:
        posture = (
            sector_output_posture(True, sector_mode=args.sector_mode)
            if args.method == "mtfrs" and args.allow_static_sector_map
            else sector_output_posture(False, sector_mode=args.sector_mode)
            if args.method == "mtfrs" and args.sector_mode == "official-pit"
            else sector_data_posture() if args.method == "mtfrs" else {}
        )
        return {
            "family": "swing_methods",
            "method": args.method,
            "method_number": METHOD_NUMBER[args.method],
            "source": f"backtest/strategy_sources/swing_methods/{METHODS[args.method]}.py",
            "signal_source": "imported, not transcribed — build() is the original function",
            "mode_note": (
                "event replay on entry/exit signal panels: signal at t close, fill at "
                f"t+1 open, {SLOTS} equal-weight {SLOT_WEIGHT:.0%} slots, candidates "
                "ranked by score, member gates new entries only"
            ),
            "slots": SLOTS,
            "slot_weight": SLOT_WEIGHT,
            "simulator": "port of strategies/swing_methods/sim.py::portfolio_sim",
            "simulator_equivalence_check": sim_check,
            "costs": cost_info,
            "sector_map": sector_info,
            **posture,
            "entry_signals_built": cache.entry_counts(),
            "cache": {"signal_panels_built": cache.misses, "reused": cache.hits},
            "published_full_period_pit_cagr_pct": PUBLISHED_PIT[args.method],
            "published_note": (
                "results/prior_research/swing_methods/REPORT.md, full-period PIT 2014-2026 at "
                "default parameters and 0.2%/side — in-sample, no selection protocol"
            ),
        }

    summary = walk_forward(
        ctx, args,
        strategy=f"swing_method_{args.method}_walkforward",
        combos=combos,
        run=runner,
        run_schedule=runner.run_schedule,
        param_fields=fields,
        extra_summary=extra_summary,
    )

    if args.method == "mtfrs":
        config_path = args.out / "config.json"
        config = json.loads(config_path.read_text())
        config.update({"sector_map": sector_info})
        if args.allow_static_sector_map:
            config.update(sector_output_posture(True, sector_mode=args.sector_mode))
        elif args.sector_mode == "official-pit":
            config.update(sector_output_posture(False, sector_mode=args.sector_mode))
        else:
            config.update(sector_data_posture())
        if args.allow_static_sector_map:
            config["noncausal_reason"] = summary["noncausal_reason"]
        config_path.write_text(json.dumps(config, indent=2, default=str))

    # Pool the blind folds' trades: turnover and hold length are the whole story
    # on the fast methods, and the stitched NAV hides both.
    continuous = runner.continuous_result
    if continuous is None:
        raise RuntimeError("continuous OOS simulation did not run")
    pooled = continuous.trades.copy()
    if not pooled.empty:
        pooled["entry_date"] = pd.to_datetime(pooled["entry_date"])
        pooled["fold"] = pd.NA
        pooled["chosen_params"] = ""
        by_values = {tuple(str(q.as_dict()[axis]) for axis in axes): q.label for q in combos}
        for row, (_, test_start, test_end) in zip(summary["chosen_params_by_fold"], ctx.folds):
            mask = pooled["entry_date"].between(test_start, test_end)
            pooled.loc[mask, "fold"] = row["fold"]
            key = tuple(str(row[axis]) for axis in axes)
            pooled.loc[mask, "chosen_params"] = by_values[key]
    else:
        pooled = pd.DataFrame(
        columns=["symbol", "entry_date", "exit_date", "days_held",
                 "net_return_pct", "exit_reason", "fold", "chosen_params"]
        )
    pooled.to_csv(args.out / "trades.csv", index=False)

    blind_years = max(
        (ctx.folds[-1][2] - ctx.folds[0][1]).days / 365.25, 1e-9
    )
    net = pd.to_numeric(pooled["net_return_pct"], errors="coerce").dropna() if len(pooled) else pd.Series(dtype=float)
    gains, losses = float(net[net > 0].sum()), float(-net[net < 0].sum())
    trade_stats = {
        "n_trades": int(len(pooled)),
        "trades_per_year": round(len(pooled) / blind_years, 1),
        "win_rate_pct": round(float((net > 0).mean() * 100.0), 2) if len(net) else None,
        "avg_net_return_pct": round(float(net.mean()), 3) if len(net) else None,
        "median_net_return_pct": round(float(net.median()), 3) if len(net) else None,
        "profit_factor": round(gains / losses, 3) if losses > 0 else None,
        "avg_hold_sessions": round(
            float(pd.to_numeric(pooled["days_held"], errors="coerce").mean()), 1
        ) if len(pooled) else None,
        "exit_reason_pct": {
            str(k): round(float(v), 1)
            for k, v in (pooled["exit_reason"].value_counts(normalize=True) * 100.0).items()
        } if len(pooled) else {},
        "exposure_avg": round(float(continuous.exposure.mean()), 4),
    }
    (args.out / "trade_stats.json").write_text(json.dumps(trade_stats, indent=2))

    # Fold these into summary.json too, so the standard contract carries them.
    summary_path = args.out / "summary.json"
    on_disk = json.loads(summary_path.read_text())
    on_disk.update({
        "n_trades": trade_stats["n_trades"],
        "win_rate_pct": trade_stats["win_rate_pct"],
        "profit_factor": trade_stats["profit_factor"],
        "exposure_avg": trade_stats["exposure_avg"],
        "blind_trade_stats": trade_stats,
    })
    summary_path.write_text(json.dumps(on_disk, indent=2, default=wf_family._jsonable))

    print(f"\nblind trades: {trade_stats['n_trades']} "
          f"({trade_stats['trades_per_year']}/yr)  "
          f"win {trade_stats['win_rate_pct']}%  "
          f"avg net {trade_stats['avg_net_return_pct']}%  "
          f"avg hold {trade_stats['avg_hold_sessions']} sessions  "
          f"exposure {trade_stats['exposure_avg']}")
    print(f"total {time.time() - started:.0f}s")
    return 0


# Published full-period PIT CAGR at default parameters, from
# strategies/swing_methods/out/REPORT.md via results/record/provenance/TAXONOMY.md entries 30-36.
PUBLISHED_PIT: Final[dict[str, float]] = {
    "kaufman": -0.0, "gann": 4.9, "taylor": -0.5,
    "flag": 1.0, "breakout": 15.0, "mtf": 16.5, "mtfrs": 8.9,
}


if __name__ == "__main__":
    raise SystemExit(main())
