"""Sleeve panel: the daily return streams the allocator trades between.

**No-gold variant.** Identical to ``backtest/studies/ml_allocator/sleeves.py`` except
that the two diversifying ETF sleeves (GOLDBEES, LTGILTBEES) are deleted. What
is left is the six stitched walk-forward OOS strategy curves from
``backtest/outputs/wf_*`` plus cash at 0%.

The point of removing them: the parent run concluded that the only allocation
decision that mattered was equity-vs-gold. Strip gold and gilt out and the model
has nowhere to hide -- it must find exploitable differences *between the equity
strategy sleeves themselves*, or admit there are none.

Every sleeve still carries an availability mask, but with the ETFs gone all
seven sleeves are tradable from the same first session, so the mask is
uniformly true after warm-up. It is kept rather than removed so that the
simulator, the training loss and ``tests.py`` stay bit-identical to the parent.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "backtest"))
from canonical_data import DATA_GENERATION  # noqa: E402
OUTPUTS = REPO / "backtest" / "outputs"
INDICES = DATA_GENERATION.file("indices.parquet")

# Walk-forward OOS strategy curves. Name -> outputs/ directory.
STRATEGY_SLEEVES: dict[str, str] = {
    "ram15": "wf_ram15",
    "rotate3": "wf_rotate3",
    "momentum_pit": "wf_momentum_pit",
    "relative_strength": "wf_relative_strength",
    "calm_fresh": "wf_calm_fresh",
    "mtf_trend": "wf_mtf_trend",
}

# No ETF sleeves in this variant. The dict is kept (empty) so every loop below
# reads the same as the parent module and re-adding a sleeve is a one-line diff.
ETF_SLEEVES: dict[str, str] = {}

CASH_SLEEVE = "cash"

SLEEVE_ORDER: tuple[str, ...] = (
    tuple(STRATEGY_SLEEVES) + tuple(ETF_SLEEVES) + (CASH_SLEEVE,)
)

BENCHMARK_INDICES: tuple[str, ...] = ("NIFTY500", "NIFTY_MIDCAP150")


@dataclass
class SleevePanel:
    """Aligned daily returns for every sleeve, plus what was tradable when."""

    returns: pd.DataFrame  # (T, N) simple daily returns, 0.0 where unavailable
    available: pd.DataFrame  # (T, N) bool -- the sleeve had a real price that day
    navs: pd.DataFrame  # (T, N) each sleeve rebased to 1.0 at its own first day
    benchmarks: pd.DataFrame  # (T, K) daily returns of NIFTY500 / NIFTY_MIDCAP150

    @property
    def names(self) -> list[str]:
        return list(self.returns.columns)

    @property
    def dates(self) -> pd.DatetimeIndex:
        return self.returns.index


def _load_strategy_nav(directory: str) -> pd.Series:
    path = OUTPUTS / directory / "equity_curve.csv"
    if not path.exists():
        raise FileNotFoundError(f"missing walk-forward curve: {path}")
    df = pd.read_csv(path, parse_dates=["date"])
    nav = df.set_index("date")["nav"].astype(float).sort_index()
    if not np.isfinite(nav.to_numpy()).all():
        raise ValueError(f"non-finite NAV in {path}")
    if (nav <= 0).any():
        raise ValueError(f"non-positive NAV in {path}")
    return nav


def _load_index_close(name: str) -> pd.Series:
    df = pd.read_parquet(INDICES, columns=["index_name", "date", "close"])
    sub = df[df["index_name"] == name]
    if sub.empty:
        raise KeyError(f"index {name!r} not found in {INDICES}")
    close = sub.set_index("date")["close"].astype(float).sort_index()
    close = close[~close.index.duplicated(keep="last")]
    if (close <= 0).any():
        raise ValueError(f"non-positive close in index {name!r}")
    return close


def load_sleeve_panel(start: str = "2017-01-02", end: str = "2026-07-24") -> SleevePanel:
    """Align every sleeve onto the strategy trading calendar.

    The calendar is the union of the strategy curves' dates (they agree exactly
    with each other). The ETF loop below is a no-op in this variant because
    ``ETF_SLEEVES`` is empty; the index store is still read for the NIFTY500 and
    NIFTY_MIDCAP150 benchmark series.
    """
    strategy_navs = {
        name: _load_strategy_nav(directory)
        for name, directory in STRATEGY_SLEEVES.items()
    }

    calendars = [s.index for s in strategy_navs.values()]
    calendar = calendars[0]
    for other in calendars[1:]:
        if not calendar.equals(other):
            calendar = calendar.union(other)
    calendar = calendar[(calendar >= pd.Timestamp(start)) & (calendar <= pd.Timestamp(end))]

    ret_cols: dict[str, pd.Series] = {}
    avail_cols: dict[str, pd.Series] = {}
    nav_cols: dict[str, pd.Series] = {}

    for name, nav in strategy_navs.items():
        nav = nav.reindex(calendar).ffill()
        rets = nav.pct_change()
        avail = nav.notna()
        # First session of the window has no prior close -> no return, but the
        # sleeve is tradable from the following session.
        rets = rets.fillna(0.0)
        ret_cols[name] = rets
        avail_cols[name] = avail & (calendar > nav.first_valid_index())
        nav_cols[name] = nav / nav.dropna().iloc[0]

    for name, index_name in ETF_SLEEVES.items():
        close = _load_index_close(index_name)
        first = close.index.min()
        aligned = close.reindex(calendar.union(close.index)).ffill().reindex(calendar)
        aligned[calendar < first] = np.nan
        rets = aligned.pct_change().fillna(0.0)
        avail = aligned.notna() & (calendar > first)
        ret_cols[name] = rets
        nav_cols[name] = aligned / aligned.dropna().iloc[0]
        avail_cols[name] = avail

    ret_cols[CASH_SLEEVE] = pd.Series(0.0, index=calendar)
    avail_cols[CASH_SLEEVE] = pd.Series(True, index=calendar)
    nav_cols[CASH_SLEEVE] = pd.Series(1.0, index=calendar)

    returns = pd.DataFrame(ret_cols)[list(SLEEVE_ORDER)]
    available = pd.DataFrame(avail_cols)[list(SLEEVE_ORDER)].astype(bool)
    navs = pd.DataFrame(nav_cols)[list(SLEEVE_ORDER)]

    # An unavailable sleeve must contribute no return; the mask is what stops
    # the allocator holding it, but zeroing here makes every downstream
    # arithmetic safe.
    returns = returns.where(available, 0.0)

    bench_cols = {}
    for name in BENCHMARK_INDICES:
        close = _load_index_close(name)
        aligned = close.reindex(calendar.union(close.index)).ffill().reindex(calendar)
        bench_cols[name] = aligned.pct_change().fillna(0.0)
    benchmarks = pd.DataFrame(bench_cols)

    if returns.isna().any().any():
        raise ValueError("NaN survived into sleeve returns")

    return SleevePanel(
        returns=returns, available=available, navs=navs, benchmarks=benchmarks
    )


def sleeve_windows(panel: SleevePanel) -> pd.DataFrame:
    """First/last tradable session and full-window stats for each sleeve."""
    rows = []
    for name in panel.names:
        avail = panel.available[name]
        live = avail[avail]
        rets = panel.returns.loc[live.index, name]
        n = len(rets)
        ann = float(rets.mean() * 252)
        vol = float(rets.std() * np.sqrt(252))
        rows.append(
            {
                "sleeve": name,
                "first_session": live.index.min().date() if n else None,
                "last_session": live.index.max().date() if n else None,
                "n_sessions": n,
                "ann_return_pct": round(100 * ann, 2),
                "ann_vol_pct": round(100 * vol, 2),
                "sharpe": round(ann / vol, 3) if vol > 0 else None,
            }
        )
    return pd.DataFrame(rows)


if __name__ == "__main__":
    p = load_sleeve_panel()
    print(f"calendar: {p.dates.min().date()} -> {p.dates.max().date()}  ({len(p.dates)} sessions)")
    print(sleeve_windows(p).to_string(index=False))
