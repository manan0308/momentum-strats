"""Sector RRG quadrant bonus, on top of risk-adjusted momentum.

READ THIS FIRST -- THERE IS NO COMPARABLE FULL-WINDOW WALK-FORWARD ESTIMATE
---------------------------------------------------------------------------
The sector leg of FABLE-15 has never been isolated and walk-forwarded in this
repo. ``backtest/wf_ram15.py`` is the FABLE-15 port and its own docstring says
"No sector RRG bonus" -- the port drops this leg deliberately, so the 19.05%
fold-causal estimate on the leaderboard is the rule WITHOUT it. The taxonomy entry for
sector rotation records it as "embedded in FABLE-15; never isolated", and the
master table has no row for it. This file exists so the rule is runnable and can
finally be measured, not because a number for it already exists.

THE RULE
--------
Two halves, both imported from code that already existed.

*The base book* is RAM-15's: 3-month and 6-month returns each divided by 63-day
annualised volatility, cross-sectionally z-scored, blended ``w6m`` / ``1-w6m``,
behind a 200-EMA-and-positive-126-day-return trend gate.

*The sector leg* is the JdK-style Relative Rotation Graph from
``backtest/strategy_sources/fable15/bt.py``. Per sector, an equal-weight sector
index is divided by an equal-weight universe benchmark::

    RS-Ratio    = 100 x (sector/bench) / rolling_mean(sector/bench, win)
    RS-Momentum = 100 x RS-Ratio / rolling_mean(RS-Ratio, mwin)

and each sector lands in one of four quadrants, which pays every stock in it a
bonus in score units: Leading (both > 100) +1.0, Improving (ratio <= 100,
momentum > 100) +0.6, Weakening (ratio > 100, momentum <= 100) 0.0, Lagging
(both <= 100) -1.0. The bonus is scaled by ``rrg_bonus`` and added to the
momentum z-score before the top ``n_hold`` are taken.

``rrg_bonus = 0.0`` is in the grid on purpose: it is exactly RAM-15, so the
walk-forward is being asked whether the sector leg earns its place at all rather
than being told to use it.

The windows are the locked FABLE-15 spec's fast pair (win=40, mwin=10), not the
standard 63/21 of the exported parquets.

WHERE THE RULE COMES FROM
-------------------------
    backtest/wf_ram15.py::compute_cross_section              -> the base score
    backtest/strategy_sources/fable15/bt.py::rrg_stock_bonus -> the sector leg
    current immutable data generation / sector_classification_intervals.parquet
                                                             -> sector data

``02_sectors.py`` next to ``bt.py`` is NOT the rule -- it is a threaded Yahoo
Finance fetcher that builds a present-day sector map at import time. It is not
imported. The runtime asset instead uses exact official Nifty 500 dated
classifications wherever they exist, then a visibly labelled 2026 TheWrap
snapshot outside those intervals. That fallback gets the strategy running over
the wider history the user requested, but it is static and unsynchronised: it
must not be described as a pure point-in-time sector backtest.

THE REMAINING HONEST DEVIATION
------------------------------
``bt.rrg_table`` builds its sector indices out of a point-in-time eligibility
PANEL. A drop-in's ``view`` exposes only the eligible set as of the decision
date, so this file applies today's eligible set across the trailing window it
scores. That biases the sector indices toward names that are eligible today,
over a window of at most 400 sessions. It is why this file is a way to measure
the rule, not a reproduction of a published number -- there is no published
number to reproduce.

    python3 backtest/pipeline/run.py \\
        strategies/sector_rrg_bonus/strategy.py --universe nifty500
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any, Final

import numpy as np
import pandas as pd

from wf_ram15 import compute_cross_section  # the base score, imported
from sector_data import (  # noqa: E402
    SECTOR_CLASSIFICATION_MANIFEST,
    SECTOR_CLASSIFICATION_PARQUET,
    SectorClassificationError,
    load_sector_classification_history,
    resolve_sector_classifications,
    sector_classification_panel,
    sector_data_posture,
)

_SOURCES: Final[Path] = Path(__file__).resolve().parents[2] / "backtest" / "strategy_sources"
_BT_PY: Final[Path] = _SOURCES / "fable15" / "bt.py"
_SECTOR_PARQUET: Final[Path] = SECTOR_CLASSIFICATION_PARQUET

# The RRG windows the locked FABLE-15 spec uses (bt.rrg_stock_bonus(fast=True)).
RRG_FAST: Final[bool] = True
# Long enough for the 63/21 pair as well as the fast 40/10 one, short enough
# that recomputing it per rebalance date stays cheap.
TAIL_SESSIONS: Final[int] = 400
MIN_SESSIONS: Final[int] = 150

META = {
    "name": "sector_rrg",
    "mode": "portfolio",
    "kind": "weight",
    # rrg_bonus=0.0 is the control: it is RAM-15 with the sector leg switched
    # off, so a fold that picks it is saying the leg does not pay.
    "grid": {"rrg_bonus": [0.0, 0.1, 0.2], "n_hold": [10, 15, 20]},
    "default_params": {"rrg_bonus": 0.1, "n_hold": 15},
    "rebalance": "monthly",
    "min_history": 150,  # RAM/RRG feature implementation's explicit floor
    "tie_break": "n_hold",
    "description": "Risk-adjusted momentum plus a JdK RRG sector-quadrant bonus.",
    "supported_universes": ["nifty500", "top500", "top750", "top1000"],
    # Absolute generation-bound paths are intentional. Runtime reads these
    # exact immutable files, so provenance/cache fingerprints must hash them,
    # not the mutable compatibility copies under data/reference.
    "data_inputs": [
        str(SECTOR_CLASSIFICATION_PARQUET),
        str(SECTOR_CLASSIFICATION_MANIFEST),
    ],
    "data_valid_from": "1994-11-03",
}


def result_metadata() -> dict[str, object]:
    """Truth labels copied into every pipeline summary and config."""
    return {
        **sector_data_posture(),
        "quote_eligible": False,
        "strategy_research_only": True,
        "sector_index_membership_posture": (
            "decision-date-current-membership-applied-over-trailing-400-session-window"
        ),
        "sector_index_noncausal_reason": (
            "each trailing sector index is rebuilt from the names eligible on the "
            "decision date, rather than each historical session's eligible members"
        ),
        "strategy_accuracy_claim": (
            "runnable research diagnostic; not an exact historical sector-index "
            "reconstruction and not quote-eligible"
        ),
    }

# w6m is fixed at the middle of wf_ram15's grid so this file's grid measures the
# sector leg rather than re-searching the base book at the same time.
W6M: Final[float] = 0.7


def _load_bt():
    """Import ``bt.py`` by path; it is not inside an importable package."""
    name = "fable15_bt_rrg"
    cached = sys.modules.get(name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(name, _BT_PY)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {_BT_PY}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class StaticSectorDataError(ValueError):
    """A present-day sector snapshot was offered to a historical strategy."""


_SECTOR_HISTORY: pd.DataFrame | None = None
_SECTOR_DATE_COLUMNS: Final[tuple[str, str]] = ("effective_from", "effective_to")


def _load_sector_history() -> pd.DataFrame:
    """Validated hybrid intervals; official rows override static fallback rows."""
    global _SECTOR_HISTORY
    if _SECTOR_HISTORY is not None:
        return _SECTOR_HISTORY
    raw = pd.read_parquet(_SECTOR_PARQUET).copy()
    # Retain the small dated-frame seam used by unit tests and explicit custom
    # diagnostics; the committed canonical source always takes the provenance-
    # validating branch below.
    if {"ticker", "sector_final", *_SECTOR_DATE_COLUMNS}.issubset(raw.columns):
        # Small explicit custom-history seam retained for unit tests and local
        # diagnostics. It is not used by the committed runtime asset.
        frame = pd.DataFrame(
            {
                "symbol": raw["ticker"],
                "entity_id": raw["ticker"],
                "sector": raw["sector_final"],
                "effective_from": raw["effective_from"],
                "effective_to": raw["effective_to"],
                "observation_date": raw["effective_from"],
                "publication_date": raw["effective_from"],
                "source_kind": "explicit_custom_history",
                "quality_status": "explicit_custom_history",
                "precedence": 100,
                "is_causal": True,
                "source_ref": "custom-test-fixture",
                "provenance_sha256": "0" * 64,
            }
        )
        for column in _SECTOR_DATE_COLUMNS:
            frame[column] = pd.to_datetime(frame[column], errors="coerce")
        if frame["effective_from"].isna().any():
            raise StaticSectorDataError("sector history has missing/unparseable dates")
        _SECTOR_HISTORY = frame
        return frame
    try:
        frame = load_sector_classification_history(path=_SECTOR_PARQUET)
    except SectorClassificationError as exc:
        raise StaticSectorDataError(
            f"{_SECTOR_PARQUET.name} is a static, non-PIT or invalid sector source: {exc}"
        ) from exc
    _SECTOR_HISTORY = frame
    return frame


def _sector_map(as_of: pd.Timestamp) -> dict[str, str]:
    """symbol -> highest-quality hybrid classification active on ``as_of``."""
    frame = _load_sector_history()
    date = pd.Timestamp(as_of).normalize()
    coverage_start = frame["effective_from"].min()
    coverage_end = (
        pd.Timestamp.max.normalize()
        if frame["effective_to"].isna().any()
        else frame["effective_to"].max()
    )
    if date < coverage_start or date > coverage_end:
        raise StaticSectorDataError(
            f"hybrid sector history covers {coverage_start.date()}.."
            f"{coverage_end.date()}, requested {date.date()}; no carry is allowed"
        )
    try:
        active = resolve_sector_classifications(frame, date)
    except SectorClassificationError as exc:
        raise StaticSectorDataError(str(exc)) from exc
    return active.set_index("symbol")["sector"].to_dict()


class _RrgData:
    """The handful of attributes ``bt.rrg_table`` and ``bt.rrg_stock_bonus`` read.

    Not a subclass of ``bt.Data``: that constructor loads FABLE-15's own
    ``features.parquet`` and ``regime.parquet``, neither of which is in this
    repo. The rule's arithmetic is unchanged -- only where its inputs come from.
    """

    def __init__(self, close: pd.DataFrame, sectors: dict[str, str]) -> None:
        self.close = close
        self.ret = close.pct_change(fill_method=None)
        # view exposes today's eligible set only; see the module docstring.
        self.eligible = pd.DataFrame(True, index=close.index, columns=close.columns)
        self.dates = close.index
        self.sector = {c: sectors.get(c, "Unknown") for c in close.columns}
        self.sec_series = pd.Series(self.sector)


def _sector_panel(dates: pd.DatetimeIndex, names: list[str]) -> pd.DataFrame:
    """Official-over-static hybrid classification on each historical date."""
    history = _load_sector_history()
    coverage_start = history["effective_from"].min()
    coverage_end = (
        pd.Timestamp.max.normalize()
        if history["effective_to"].isna().any()
        else history["effective_to"].max()
    )
    if dates[0] < coverage_start or dates[-1] > coverage_end:
        raise StaticSectorDataError(
            f"RRG trailing window {dates[0].date()}..{dates[-1].date()} exceeds hybrid "
            f"sector coverage {coverage_start.date()}..{coverage_end.date()}"
        )
    try:
        return sector_classification_panel(history, dates, names)
    except SectorClassificationError as exc:
        raise StaticSectorDataError(str(exc)) from exc


def _sector_bonus(view) -> pd.Series:
    """RRG bonus using the labelled hybrid classification on each trailing date."""
    panel = view.panel("close")
    names = [s for s in view.eligible if s in panel.columns]
    if len(panel) < MIN_SESSIONS or not names:
        return pd.Series(dtype=float)
    window = panel.iloc[-TAIL_SESSIONS:].loc[:, names]
    history = _load_sector_history()
    coverage_start = history["effective_from"].min()
    coverage_end = (
        pd.Timestamp.max.normalize()
        if history["effective_to"].isna().any()
        else history["effective_to"].max()
    )
    if view.as_of > coverage_end:
        raise StaticSectorDataError(
            f"sector classification history ends {coverage_end.date()}, requested "
            f"{view.as_of.date()}"
        )
    # Price warm-up may begin before classifications do. Those bars cannot be
    # grouped causally, so omit them rather than assigning today's sector back
    # through history.
    window = window.loc[window.index >= coverage_start]
    if len(window) < MIN_SESSIONS:
        return pd.Series(dtype=float)

    sectors = _sector_panel(window.index, names)
    returns = window.pct_change(fill_method=None)
    bench = (1.0 + returns.mean(axis=1)).cumprod()
    ratios: dict[str, pd.Series] = {}
    momenta: dict[str, pd.Series] = {}
    win, mwin = (40, 10) if RRG_FAST else (63, 21)
    for sector in sorted(set(sectors.stack().unique()) - {"Unknown", "None"}):
        active = sectors.eq(sector)
        count = active.sum(axis=1)
        sector_return = returns.where(active).mean(axis=1).where(count >= 5)
        sector_index = (1.0 + sector_return).cumprod()
        rs = sector_index / bench
        ratio = 100.0 * rs / rs.rolling(win, min_periods=win // 2).mean()
        momentum = 100.0 * ratio / ratio.rolling(mwin, min_periods=mwin // 2).mean()
        ratios[sector], momenta[sector] = ratio, momentum
    if not ratios:
        return pd.Series(dtype=float)
    ratio_now = pd.DataFrame(ratios).iloc[-1]
    momentum_now = pd.DataFrame(momenta).iloc[-1]
    sector_bonus = pd.Series(0.0, index=ratio_now.index)
    sector_bonus[(ratio_now > 100) & (momentum_now > 100)] = 1.0
    sector_bonus[(ratio_now <= 100) & (momentum_now > 100)] = 0.6
    sector_bonus[(ratio_now <= 100) & (momentum_now <= 100)] = -1.0
    current = sectors.iloc[-1]
    return current.map(sector_bonus).fillna(0.0).astype(float)


_CACHE: dict[tuple[pd.Timestamp, int], tuple[Any, pd.Series]] = {}


def _inputs(view) -> tuple[Any, pd.Series]:
    """The base cross-section and the sector bonus; neither depends on params."""
    eligible = tuple(view.eligible)
    key = (view.as_of, hash(eligible))
    cached = _CACHE.get(key)
    if cached is None:
        cached = (compute_cross_section(view, eligible), _sector_bonus(view))
        _CACHE[key] = cached
    return cached


def build(view, params: dict) -> pd.Series:
    """Weights for the next session."""
    n_hold = int(params["n_hold"])
    rrg_bonus = float(params["rrg_bonus"])
    section, bonus = _inputs(view)
    if section.empty:
        return pd.Series(dtype=float)

    # wf_ram15's blend: a weighted mean renormalised over the horizons that
    # actually resolved, so a name with only one live horizon is not penalised.
    w3m = 1.0 - W6M
    numerator = w3m * section.z3.fillna(0.0) + W6M * section.z6.fillna(0.0)
    denominator = w3m * section.z3.notna() + W6M * section.z6.notna()
    score = (numerator / denominator.replace(0.0, np.nan)).where(section.gate).dropna()
    if score.empty:
        return pd.Series(dtype=float)

    if rrg_bonus != 0.0 and not bonus.empty:
        score = score + rrg_bonus * bonus.reindex(score.index).fillna(0.0)

    picks = list(score.sort_values(ascending=False).index[:n_hold])
    if not picks:
        return pd.Series(dtype=float)
    # A short book leaves the balance in cash rather than concentrating.
    return pd.Series(1.0 / n_hold, index=picks, dtype=float)
