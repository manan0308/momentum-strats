"""The four assets the timer allocates between, and nothing else.

The prior meta-allocator study (``results/reports/ML_ALLOCATOR_REPORT.md`` §3.4) ended
with a measurement: the six equity strategy sleeves are 0.84 correlated with
each other, so choosing among them is close to a no-op, while gold is 0.07
correlated to them and gilt 0.00. The only decision with consequences is
**equity vs gold vs gilt vs cash**. This module builds exactly that panel --
four columns, no strategy-selection dimension at all.

| asset | source | note |
|---|---|---|
| ``equity`` | ``backtest/outputs/wf_rotate3`` | Keep-Winners Rotation, blind walk-forward OOS |
| ``gold``   | ``ETF_GOLDBEES`` from ``data/db/indices.parquet`` | |
| ``gilt``   | ``ETF_LTGILTBEES`` | genuinely starts 2019-10-31 |
| ``cash``   | -- | 0% |

THE PRE-2017 TRAINING EXTENSION
-------------------------------
``wf_rotate3``'s out-of-sample curve begins 2017-01-02, because that is when
its walk-forward starts. Training the first blind fold on 2017-2019 alone would
leave ~36 monthly observations. So for **training rows only** the equity series
is extended back to 2014-01-01 using ``full_period_reference_curve.csv`` -- the
same strategy run over the full period with its parameters fixed, i.e. an
*in-sample* curve.

This is a real compromise and it is one-directional: the in-sample curve
outperforms the honest walk-forward curve, so 2014-2016 training rows make
equity look better than it was, biasing the learned tilt *towards* equity. Two
guards. First, ``split_date`` is asserted everywhere: not one session of the
blind window (2020-01-01 onward) uses the reference curve. Second, ``run.py``
re-runs the whole study with ``extend_equity=False`` and reports both, so the
verdict never rests on the extension. The size of the inflation is measured by
:func:`extension_inflation` and printed in the run log.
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

EQUITY_DIR = "wf_rotate3"
GOLD_INDEX = "ETF_GOLDBEES"
GILT_INDEX = "ETF_LTGILTBEES"

ASSETS: tuple[str, ...] = ("equity", "gold", "gilt", "cash")
RISKY: tuple[str, ...] = ("equity", "gold", "gilt")
BENCHMARK_INDICES: tuple[str, ...] = ("NIFTY500", "NIFTY_MIDCAP150")

# The blind window. Nothing derived from the in-sample reference curve, and no
# model trained on data after its fold's December, may touch it.
BLIND_START = pd.Timestamp("2020-01-01")
# First session of the honest walk-forward equity curve.
OOS_START = pd.Timestamp("2017-01-02")


@dataclass
class AssetPanel:
    returns: pd.DataFrame  # (T, 4) simple daily returns, 0.0 where unavailable
    available: pd.DataFrame  # (T, 4) bool
    navs: pd.DataFrame  # (T, 4) rebased to 1.0 at the first session
    benchmarks: pd.DataFrame  # (T, 2) NIFTY500 / NIFTY_MIDCAP150 daily returns
    equity_is_in_sample: pd.Series  # (T,) True where the equity return came from
    #                                 the full-period reference curve

    @property
    def names(self) -> list[str]:
        return list(self.returns.columns)

    @property
    def dates(self) -> pd.DatetimeIndex:
        return self.returns.index


def _load_curve(directory: str, filename: str) -> pd.Series:
    path = OUTPUTS / directory / filename
    if not path.exists():
        raise FileNotFoundError(f"missing curve: {path}")
    df = pd.read_csv(path, parse_dates=["date"])
    nav = df.set_index("date")["nav"].astype(float).sort_index()
    if not np.isfinite(nav.to_numpy()).all() or (nav <= 0).any():
        raise ValueError(f"bad NAV in {path}")
    return nav


def _load_index_close(name: str) -> pd.Series:
    df = pd.read_parquet(INDICES, columns=["index_name", "date", "close"])
    sub = df[df["index_name"] == name]
    if sub.empty:
        raise KeyError(f"index {name!r} not in {INDICES}")
    close = sub.set_index("date")["close"].astype(float).sort_index()
    close = close[~close.index.duplicated(keep="last")]
    if (close <= 0).any():
        raise ValueError(f"non-positive close in {name!r}")
    return close


def equity_returns(extend: bool = True) -> tuple[pd.Series, pd.Series]:
    """Daily equity-book returns, and a flag marking the in-sample extension.

    From ``OOS_START`` the returns are the honest walk-forward curve. Before it,
    if ``extend``, the full-period reference curve's returns are used and
    flagged.
    """
    oos = _load_curve(EQUITY_DIR, "equity_curve.csv")
    rets = oos.pct_change().dropna()
    flag = pd.Series(False, index=rets.index)

    if extend:
        ref = _load_curve(EQUITY_DIR, "full_period_reference_curve.csv")
        pre = ref.pct_change().dropna()
        pre = pre[pre.index < OOS_START]
        rets = pd.concat([pre, rets]).sort_index()
        flag = pd.concat([pd.Series(True, index=pre.index), flag]).sort_index()

    if flag.loc[flag.index >= BLIND_START].any():
        raise AssertionError("in-sample equity returns leaked into the blind window")
    return rets, flag


def extension_inflation() -> dict[str, float]:
    """How much better the in-sample reference curve is, over the shared window.

    Measured on 2017-01-02 onward, where both curves exist. This is the size of
    the bias the pre-2017 training extension introduces.
    """
    oos = _load_curve(EQUITY_DIR, "equity_curve.csv").pct_change().dropna()
    ref = _load_curve(EQUITY_DIR, "full_period_reference_curve.csv").pct_change().dropna()
    both = pd.concat([oos.rename("oos"), ref.rename("ref")], axis=1).dropna()
    out = {}
    for col in ("oos", "ref"):
        r = both[col]
        out[f"{col}_ann_return_pct"] = round(100 * float(r.mean() * 252), 2)
        out[f"{col}_ann_vol_pct"] = round(100 * float(r.std() * np.sqrt(252)), 2)
        out[f"{col}_sharpe"] = round(float(r.mean() / r.std() * np.sqrt(252)), 3)
    out["overlap_sessions"] = int(len(both))
    out["correlation"] = round(float(both["oos"].corr(both["ref"])), 3)
    return out


def load_asset_panel(
    start: str = "2014-01-02",
    end: str = "2026-07-24",
    extend_equity: bool = True,
) -> AssetPanel:
    """Align the four assets on the equity book's trading calendar."""
    eq_rets, eq_flag = equity_returns(extend=extend_equity)
    eq_rets = eq_rets.loc[pd.Timestamp(start) : pd.Timestamp(end)]
    calendar = pd.DatetimeIndex(eq_rets.index)

    ret_cols: dict[str, pd.Series] = {"equity": eq_rets}
    avail_cols: dict[str, pd.Series] = {"equity": pd.Series(True, index=calendar)}
    nav_cols: dict[str, pd.Series] = {"equity": (1 + eq_rets).cumprod()}

    for name, index_name in (("gold", GOLD_INDEX), ("gilt", GILT_INDEX)):
        close = _load_index_close(index_name)
        first = close.index.min()
        aligned = close.reindex(calendar.union(close.index)).ffill().reindex(calendar)
        aligned[calendar < first] = np.nan
        ret_cols[name] = aligned.pct_change().fillna(0.0)
        avail_cols[name] = aligned.notna() & (calendar > first)
        nav_cols[name] = aligned / aligned.dropna().iloc[0]

    ret_cols["cash"] = pd.Series(0.0, index=calendar)
    avail_cols["cash"] = pd.Series(True, index=calendar)
    nav_cols["cash"] = pd.Series(1.0, index=calendar)

    returns = pd.DataFrame(ret_cols)[list(ASSETS)]
    available = pd.DataFrame(avail_cols)[list(ASSETS)].astype(bool)
    navs = pd.DataFrame(nav_cols)[list(ASSETS)]
    returns = returns.where(available, 0.0)

    bench = {}
    for name in BENCHMARK_INDICES:
        close = _load_index_close(name)
        aligned = close.reindex(calendar.union(close.index)).ffill().reindex(calendar)
        bench[name] = aligned.pct_change().fillna(0.0)
    benchmarks = pd.DataFrame(bench)

    if returns.isna().any().any():
        raise ValueError("NaN survived into asset returns")

    return AssetPanel(
        returns=returns,
        available=available,
        navs=navs,
        benchmarks=benchmarks,
        equity_is_in_sample=eq_flag.reindex(calendar).fillna(False),
    )


def asset_windows(panel: AssetPanel) -> pd.DataFrame:
    rows = []
    for name in panel.names:
        live = panel.available[name]
        live = live[live]
        r = panel.returns.loc[live.index, name]
        vol = float(r.std() * np.sqrt(252))
        rows.append(
            {
                "asset": name,
                "first_session": live.index.min().date() if len(r) else None,
                "last_session": live.index.max().date() if len(r) else None,
                "n_sessions": len(r),
                "ann_return_pct": round(100 * float(r.mean() * 252), 2),
                "ann_vol_pct": round(100 * vol, 2),
                "sharpe": round(float(r.mean() * 252) / vol, 3) if vol > 0 else None,
            }
        )
    return pd.DataFrame(rows)


if __name__ == "__main__":
    p = load_asset_panel()
    print(f"calendar: {p.dates.min().date()} -> {p.dates.max().date()} ({len(p.dates)} sessions)")
    print(f"in-sample equity rows: {int(p.equity_is_in_sample.sum())} "
          f"(last {p.equity_is_in_sample[p.equity_is_in_sample].index.max().date()})")
    print(asset_windows(p).to_string(index=False))
    print("\nextension inflation (shared 2017+ window):")
    for k, v in extension_inflation().items():
        print(f"  {k:<24} {v}")
    corr = p.returns.loc[BLIND_START:, list(RISKY)].corr()
    print("\nblind-window correlations:")
    print(corr.round(3).to_string())
