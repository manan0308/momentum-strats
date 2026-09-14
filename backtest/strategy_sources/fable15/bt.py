"""Backtest engine: weekly-rebalanced long-only momentum portfolio.

Execution model (deliberately honest):
- signals computed at the close of each rebalance day (last trading day of week)
- trades executed at the NEXT day's close (full-day lag)
- costs charged on traded notional, per side
- cash earns 0%
"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

ENG = Path(__file__).resolve().parent


def zscore(df: pd.DataFrame, mask: pd.DataFrame) -> pd.DataFrame:
    x = df.where(mask)
    mu = x.mean(axis=1)
    sd = x.std(axis=1)
    return x.sub(mu, axis=0).div(sd, axis=0).clip(-3, 3)


def blend(zs: list[pd.DataFrame], ws: list[float]) -> pd.DataFrame:
    """Weighted mean that renormalises over available (non-NaN) components."""
    num = sum(w * z.fillna(0.0) for z, w in zip(zs, ws))
    den = sum(w * z.notna() for z, w in zip(zs, ws))
    return num / den.replace(0, np.nan)


@dataclass
class Params:
    n_hold: int = 20
    buffer_mult: float = 2.5   # keep holdings while ranked inside n_hold * this
    w_ramom: float = 1.0
    w_dist: float = 0.0
    w_fip: float = 0.0
    w_volu: float = 0.0
    w_trend: float = 0.0
    rrg_bonus: float = 0.0     # sector RRG quadrant bonus/penalty (score units)
    sizing: str = "atr"        # "atr" | "ew"
    max_wt: float = 0.10
    cost_bps: float = 30.0     # per side
    regime_mode: str = "crash"  # "graded" | "crash" | "off"
    crash_expo: float = 0.3
    entry_above200: bool = True
    horizon_wts: tuple = (0.4, 0.4, 0.2)  # 63, 126, 252
    trade_band: float = 0.005  # skip re-sizing trades smaller than this (NAV frac)
    gross_band: float = 0.10   # skip gross re-scaling if within this
    rrg_fast: bool = False
    target_vol: float = 0.0    # annualised; 0 disables vol targeting
    vt_window: int = 20        # trailing days of strategy returns for vol estimate


class Data:
    def __init__(self) -> None:
        feats = pd.read_parquet(ENG / "features.parquet")
        self.f = {k: feats[k] for k in feats.columns.levels[0]}
        self.close = self.f["close"]
        self.ret = self.f["ret"]
        self.eligible = self.f["eligible"] > 0
        self.regime = pd.read_parquet(ENG / "regime.parquet")
        self.dates = self.close.index
        sec = pd.read_parquet(ENG / "sectors_final.parquet")
        self.sector = sec.set_index("ticker")["sector_final"].to_dict()
        self.sec_series = pd.Series(
            {t: self.sector.get(t, "Unknown") for t in self.close.columns}
        )


def rowwise_rank_ic(sig: pd.DataFrame, fwd: pd.DataFrame) -> pd.Series:
    """Daily cross-sectional Spearman IC between signal and forward return."""
    rs = sig.rank(axis=1)
    rf = fwd.rank(axis=1)
    both = rs.notna() & rf.notna()
    rs, rf = rs.where(both), rf.where(both)
    rs_z = rs.sub(rs.mean(axis=1), axis=0)
    rf_z = rf.sub(rf.mean(axis=1), axis=0)
    num = (rs_z * rf_z).sum(axis=1)
    den = np.sqrt((rs_z**2).sum(axis=1) * (rf_z**2).sum(axis=1))
    return num / den.replace(0, np.nan)


def adaptive_horizon_weights(d: Data, lookback: int = 126, hold: int = 21) -> pd.DataFrame:
    """Causal horizon weights: trailing mean rank-IC of each horizon's signal
    (lagged by the holding period so only realised outcomes are used)."""
    fwd = d.close.pct_change(hold, fill_method=None).shift(-hold)
    ws = {}
    for h in (63, 126, 252):
        ic = rowwise_rank_ic(d.f[f"ramom_{h}"].where(d.eligible), fwd.where(d.eligible))
        # value at t uses windows ending at t-hold -> fully causal
        ws[h] = ic.shift(hold).rolling(lookback, min_periods=63).mean()
    w = pd.DataFrame(ws).clip(lower=0.0)
    w = w.ewm(span=10, min_periods=1).mean()
    s = w.sum(axis=1)
    w = w.div(s, axis=0)
    w[s < 1e-9] = 1 / 3  # all horizons cold -> equal weights
    return w.fillna(1 / 3)


def build_scores(d: Data, p: Params, hw: pd.DataFrame | None = None) -> pd.DataFrame:
    m = d.eligible
    zs = [zscore(d.f["ramom_63"], m), zscore(d.f["ramom_126"], m), zscore(d.f["ramom_252"], m)]
    if hw is not None:
        num = sum(z.fillna(0.0).mul(hw[h], axis=0) for z, h in zip(zs, (63, 126, 252)))
        den = sum(z.notna().mul(hw[h], axis=0) for z, h in zip(zs, (63, 126, 252)))
        ramom = num / den.replace(0, np.nan)
    else:
        ramom = blend(zs, list(p.horizon_wts))
    parts, ws = [ramom], [p.w_ramom]
    if p.w_dist:
        parts.append(zscore(d.f["dist_52wh"], m)); ws.append(p.w_dist)
    if p.w_fip:
        parts.append(zscore(d.f["fip"], m)); ws.append(p.w_fip)
    if p.w_volu:
        volu = 0.5 * zscore(d.f["accum"], m) + 0.5 * zscore(d.f["tsurge"].clip(upper=5), m)
        parts.append(volu); ws.append(p.w_volu)
    if p.w_trend:
        parts.append(d.f["trend"]); ws.append(p.w_trend)
    score = blend(parts, ws)
    if p.entry_above200:
        score = score.where((d.f["above200"] > 0) & (d.f["mom_126"] > 0))
    return score.where(m)


def rrg_table(d: Data, win: int = 63, mwin: int = 21) -> tuple[pd.DataFrame, pd.DataFrame]:
    """JdK-style RS-Ratio / RS-Momentum per sector vs EW universe benchmark."""
    bench = (1 + d.ret.where(d.eligible).mean(axis=1)).cumprod()
    ratios, moms = {}, {}
    for s in sorted(set(d.sec_series.values)):
        if s in ("Unknown", "None", None):
            continue
        cols = [c for c in d.close.columns if d.sector.get(c) == s]
        if len(cols) < 5:
            continue
        idx = (1 + d.ret[cols].where(d.eligible[cols]).mean(axis=1)).cumprod()
        rs = idx / bench
        rs_ratio = 100 * rs / rs.rolling(win, min_periods=win // 2).mean()
        rs_mom = 100 * rs_ratio / rs_ratio.rolling(mwin, min_periods=mwin // 2).mean()
        ratios[s], moms[s] = rs_ratio, rs_mom
    return pd.DataFrame(ratios), pd.DataFrame(moms)


def rrg_stock_bonus(d: Data, bonus: float, fast: bool = False) -> pd.DataFrame:
    win, mwin = (40, 10) if fast else (63, 21)
    rs_ratio, rs_mom = rrg_table(d, win, mwin)
    b = pd.DataFrame(0.0, index=d.dates, columns=rs_ratio.columns)
    b[(rs_ratio > 100) & (rs_mom > 100)] = 1.0
    b[(rs_ratio <= 100) & (rs_mom > 100)] = 0.6
    b[(rs_ratio <= 100) & (rs_mom <= 100)] = -1.0
    out = pd.DataFrame(0.0, index=d.dates, columns=d.close.columns)
    for s in b.columns:
        for c in (c for c in d.close.columns if d.sector.get(c) == s):
            out[c] = b[s].values
    return out * bonus


def exposure_series(d: Data, p: Params) -> pd.Series:
    r = d.regime
    if p.regime_mode == "off":
        return pd.Series(1.0, index=d.dates)
    if p.regime_mode == "crash":
        severe = (r["ew_above_ema"] < 0.5) & (r["breadth"] < 0.30)
        severe = severe.rolling(3, min_periods=1).min().astype(bool)  # 3-day confirm
        return pd.Series(np.where(severe, p.crash_expo, 1.0), index=d.dates)
    if p.regime_mode == "fast":
        # graded on fast breadth (% above 50DMA): full above 45%, floor below 20%
        b50 = r["breadth50"].rolling(3, min_periods=1).mean()
        return ((b50 - 0.20) / 0.25).clip(p.crash_expo, 1.0)
    score = 0.5 * r["ew_above_ema"] + 0.5 * (r["breadth"] > 0.40).astype(float)
    return score.rolling(5, min_periods=1).mean().clip(0, 1)


def week_ends(dates: pd.DatetimeIndex) -> list:
    s = pd.Series(dates, index=dates)
    return list(s.groupby(dates.to_period("W")).last())


def run(d: Data, p: Params, start: str, end: str, score: pd.DataFrame | None = None,
        rrg_bonus: pd.DataFrame | None = None, hw: pd.DataFrame | None = None) -> dict:
    if score is None:
        score = build_scores(d, p, hw=hw)
    if p.rrg_bonus:
        if rrg_bonus is None:
            rrg_bonus = rrg_stock_bonus(d, p.rrg_bonus, p.rrg_fast)
        score = score + rrg_bonus.reindex_like(score).fillna(0.0)
    expo = exposure_series(d, p)
    atrp = d.f["atrp"]

    dates = d.dates[(d.dates >= start) & (d.dates <= end)]
    rebs = set(week_ends(dates))

    w = pd.Series(dtype=float)
    pending = None
    nav = 1.0
    navs, gross_log, holdings_log = [], [], []
    turnover_sum = 0.0
    n_weeks = 0
    under_rets: list[float] = []  # fully-invested-equivalent daily returns

    for dt in dates:
        r_day = d.ret.loc[dt]
        if len(w):
            port_ret = float((w * r_day.reindex(w.index).fillna(0.0)).sum())
            gross = float(w.sum())
            under_rets.append(port_ret / gross if gross > 0.05 else 0.0)
            nav *= 1 + port_ret
            wr = w * (1 + r_day.reindex(w.index).fillna(0.0))
            w = wr / (1 + port_ret) if (1 + port_ret) != 0 else wr

        if pending is not None:
            old = w.reindex(pending.index.union(w.index)).fillna(0.0)
            new = pending.reindex(old.index).fillna(0.0)
            traded = float((new - old).abs().sum())
            nav *= 1 - traded * p.cost_bps / 1e4
            turnover_sum += traded
            w = new[new > 0]
            pending = None

        if dt in rebs:
            n_weeks += 1
            sc = score.loc[dt].dropna()
            ex = float(expo.loc[dt])
            if p.target_vol and len(under_rets) >= p.vt_window:
                rv = float(np.std(under_rets[-p.vt_window:], ddof=1)) * np.sqrt(252)
                if rv > 1e-6:
                    ex = min(ex, max(0.15, min(1.0, p.target_vol / rv)))
            if len(sc) >= p.n_hold:
                ranked = sc.sort_values(ascending=False)
                buffer_set = set(ranked.index[: int(p.n_hold * p.buffer_mult)])
                keep = [t for t in w.index if t in buffer_set]
                top = [t for t in ranked.index if t not in keep]
                sel = (keep + top)[: p.n_hold]
                if p.sizing == "atr":
                    a = atrp.loc[dt, sel].fillna(atrp.loc[dt].median())
                    raw = (1.0 / a.clip(lower=0.015))
                    tgt = raw / raw.sum()
                else:
                    tgt = pd.Series(1.0 / len(sel), index=sel)
                tgt = tgt.clip(upper=p.max_wt)
                tgt = tgt / tgt.sum() * ex

                # trade-band: keep existing weight when close to target
                cur_gross = float(w.sum())
                merged = {}
                for t in sel:
                    cw = float(w.get(t, 0.0))
                    nw = float(tgt[t])
                    merged[t] = cw if (cw > 0 and abs(nw - cw) < p.trade_band) else nw
                tgt2 = pd.Series(merged)
                # rescale gross only if it drifted beyond band
                if abs(float(tgt2.sum()) - ex) > p.gross_band:
                    tgt2 = tgt2 / tgt2.sum() * ex
                # skip the whole rebalance if nothing meaningful changed
                old_all = w.reindex(tgt2.index.union(w.index)).fillna(0.0)
                new_all = tgt2.reindex(old_all.index).fillna(0.0)
                if float((new_all - old_all).abs().sum()) > 2 * p.trade_band:
                    pending = tgt2
            else:
                pending = pd.Series(dtype=float)
        navs.append((dt, nav))
        gross_log.append((dt, float(w.sum())))
        holdings_log.append((dt, dict(w)))

    nav_s = pd.Series(dict(navs)).sort_index()
    return {
        "nav": nav_s,
        "exposure": pd.Series(dict(gross_log)).sort_index(),
        "holdings": holdings_log,
        "turnover_annual": turnover_sum / max(n_weeks / 52, 1e-9),
    }


def metrics(nav: pd.Series, bench: pd.Series | None = None) -> dict:
    r = nav.pct_change().dropna()
    yrs = (nav.index[-1] - nav.index[0]).days / 365.25
    cagr = nav.iloc[-1] ** (1 / yrs) - 1
    sharpe = r.mean() / r.std() * np.sqrt(252) if r.std() > 0 else 0.0
    dn = r[r < 0]
    sortino = r.mean() / dn.std() * np.sqrt(252) if len(dn) and dn.std() > 0 else 0.0
    dd = (nav / nav.cummax() - 1).min()
    out = {
        "CAGR": round(100 * cagr, 1),
        "Sharpe": round(float(sharpe), 2),
        "Sortino": round(float(sortino), 2),
        "MaxDD": round(100 * float(dd), 1),
        "Calmar": round(float(cagr / abs(dd)), 2) if dd < 0 else np.nan,
    }
    if bench is not None:
        b = bench.reindex(nav.index).pct_change().dropna()
        ra, ba = r.align(b, join="inner")
        beta = np.cov(ra, ba)[0, 1] / np.var(ba) if np.var(ba) > 0 else np.nan
        alpha = (ra.mean() - beta * ba.mean()) * 252
        out["Beta"] = round(float(beta), 2)
        out["AlphaAnn%"] = round(100 * float(alpha), 1)
    return out


def yearly(nav: pd.Series) -> dict:
    y = nav.groupby(nav.index.year).apply(lambda s: s.iloc[-1] / s.iloc[0] - 1)
    return {int(k): round(100 * v, 1) for k, v in y.items()}


def ew_benchmark(d: Data, start: str, end: str) -> pd.Series:
    r = d.ret.where(d.eligible).mean(axis=1)
    r = r.loc[start:end]
    return (1 + r.fillna(0)).cumprod()
