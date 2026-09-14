"""Event-driven swing-trade backtester.

Signals are computed from day-t data; entries fill at day t+1 CLOSE.
Stops are gap-aware: if a day's low breaches the stop, fill at min(open, stop).
Sizing: risk_frac of equity per trade / (entry - stop); capped at pos_cap of
equity. Max n_pos concurrent positions; surplus signals ranked by 126d momentum.
Costs charged per side. Cash earns 0%.
"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

ENG = Path(__file__).resolve().parent


@dataclass
class SwParams:
    risk_frac: float = 0.01
    pos_cap: float = 0.10
    n_pos: int = 20
    cost_bps: float = 30.0
    chandelier_mult: float = 3.0
    stop_atr: float = 2.5


class SwData:
    def __init__(self) -> None:
        df = pd.read_parquet(ENG / "ohlcv_clean.parquet")
        self.open = df.pivot(index="date", columns="ticker", values="open")
        self.high = df.pivot(index="date", columns="ticker", values="high")
        self.low = df.pivot(index="date", columns="ticker", values="low")
        self.close = df.pivot(index="date", columns="ticker", values="close")
        self.volume = df.pivot(index="date", columns="ticker", values="volume")
        self.ret = self.close.pct_change(fill_method=None)
        c, h, l = self.close, self.high, self.low
        prev = c.shift(1)
        tr = pd.concat([h - l, (h - prev).abs(), (l - prev).abs()], axis=0).groupby(level=0).max()
        self.atr = tr.rolling(20, min_periods=14).mean()
        self.turn = c * self.volume
        self.med_turn = self.turn.rolling(63, min_periods=40).median()
        self.ma200 = c.rolling(200, min_periods=120).mean()
        self.ema50 = c.ewm(span=50, min_periods=30).mean()
        self.ema20 = c.ewm(span=20, min_periods=12).mean()
        self.sma150 = c.rolling(150, min_periods=100).mean()
        self.vol20 = self.volume.rolling(20, min_periods=14).mean()
        self.vol60 = self.volume.rolling(60, min_periods=40).mean()
        self.mom126 = c.pct_change(126, fill_method=None)
        self.hist = c.notna().cumsum()
        self.liquid = (self.med_turn > 1.0e7) & (c > 20) & (self.hist >= 126)


# ---------- setup signal generators (each returns a boolean date x ticker) ----------

def sig_breakout(d: SwData) -> pd.DataFrame:
    hh60 = d.close.rolling(60, min_periods=40).max().shift(1)
    return (
        (d.close > hh60)
        & (d.volume > 2.0 * d.vol20)
        & (d.close > d.ma200)
        & d.liquid
    )


def sig_vcp(d: SwData) -> pd.DataFrame:
    atrp = d.atr / d.close
    contracting = atrp < 0.65 * atrp.shift(40)
    near_high = d.close > 0.95 * d.close.rolling(60, min_periods=40).max()
    dryup = d.volume.rolling(10, min_periods=7).mean() < 0.75 * d.vol60
    pivot = d.close > d.close.rolling(20, min_periods=14).max().shift(1)
    vol_expand = d.volume > 1.5 * d.vol20
    return (
        contracting.shift(1) & near_high.shift(1) & dryup.shift(1)
        & pivot & vol_expand & (d.close > d.ma200) & d.liquid
    )


def sig_episodic(d: SwData) -> pd.DataFrame:
    gap = d.open / d.close.shift(1) - 1
    fresh = d.mom126.shift(1) < 0.30
    return (
        (gap > 0.05)
        & (d.close > d.open)
        & (d.volume > 3.0 * d.vol20.shift(1))
        & fresh
        & d.liquid
    )


def sig_pullback(d: SwData) -> pd.DataFrame:
    up = (d.close > d.ema50) & (d.ema50 > d.ema50.shift(10)) & (d.mom126 > 0)
    touched = (d.low <= d.ema20).rolling(3, min_periods=1).max() > 0
    resume = d.close > d.high.shift(1)
    return up & touched.shift(1).fillna(False) & resume & d.liquid


def sig_stage2(d: SwData, ew_ret: pd.Series) -> pd.DataFrame:
    cross = (d.close > d.sma150) & (d.close.shift(1) <= d.sma150.shift(1))
    slope_up = d.sma150 > d.sma150.shift(20)
    rs = d.close.pct_change(63, fill_method=None).sub(
        (1 + ew_ret).rolling(63, min_periods=40).apply(np.prod, raw=True) - 1, axis=0
    )
    vol_x = d.volume.rolling(10, min_periods=7).mean() > 1.3 * d.vol60
    return cross & slope_up & (rs > 0) & vol_x & d.liquid


# ---------- exit policies ----------
EXITS = {
    "breakout": dict(stop_atr=2.5, chan=3.0, ma_exit="ema50", time_stop=None),
    "vcp": dict(stop_atr=2.0, chan=3.0, ma_exit="ema50", time_stop=None),
    "episodic": dict(stop_atr=2.5, chan=3.0, ma_exit=None, time_stop=None, gap_low_stop=True),
    "pullback": dict(stop_atr=1.5, chan=2.5, ma_exit="ema50", time_stop=40),
    "stage2": dict(stop_atr=3.0, chan=None, ma_exit="sma150", time_stop=None),
}


def run_swing(d: SwData, signals: pd.DataFrame, exit_cfg: dict, p: SwParams,
              start: str, end: str, entry_gate: pd.Series | None = None,
              panic: pd.Series | None = None, panic_chan: float = 1.5) -> dict:
    """entry_gate: bool per date — new entries only when True at the signal date.
    panic: bool per date — when True, all trails tighten to panic_chan x ATR."""
    dates = d.close.index[(d.close.index >= start) & (d.close.index <= end)]
    eq = 1.0
    cash = 1.0
    pos: dict[str, dict] = {}  # ticker -> {shares(value-units), stop, hi, entry, entry_dt}
    trades = []
    eq_curve = []
    pend_entries: list[str] = []

    ma_exit = exit_cfg.get("ma_exit")
    ma = getattr(d, ma_exit) if ma_exit else None

    for dt in dates:
        # 1) mark to market + manage exits
        eq = cash
        to_close = []
        for t, ps in pos.items():
            o, h, l, c = (d.open.at[dt, t], d.high.at[dt, t], d.low.at[dt, t], d.close.at[dt, t])
            if not np.isfinite(c):
                c = ps["last_c"]
                o = h = l = c
            exit_px = None
            if np.isfinite(l) and l <= ps["stop"]:
                exit_px = min(o, ps["stop"]) if np.isfinite(o) else ps["stop"]
            elif ma is not None and np.isfinite(c) and c < ma.at[dt, t]:
                exit_px = c
            elif exit_cfg.get("time_stop") and ps["days"] >= exit_cfg["time_stop"]:
                exit_px = c
            if exit_px is not None and exit_px > 0:
                val = ps["units"] * exit_px
                cash += val * (1 - p.cost_bps / 1e4)
                eq += val * (1 - p.cost_bps / 1e4)
                trades.append(dict(ticker=t, entry_dt=ps["entry_dt"], exit_dt=dt,
                                   entry=ps["entry"], exit=exit_px,
                                   r=(exit_px / ps["entry"] - 1),
                                   days=ps["days"]))
                to_close.append(t)
            else:
                # update trail
                if np.isfinite(c):
                    ps["hi"] = max(ps["hi"], c)
                    chan = exit_cfg.get("chan")
                    if panic is not None and bool(panic.get(dt, False)):
                        chan = panic_chan if chan is None else min(chan, panic_chan)
                    if chan:
                        a = d.atr.at[dt, t]
                        if np.isfinite(a):
                            ps["stop"] = max(ps["stop"], ps["hi"] - chan * a)
                    ps["last_c"] = c
                ps["days"] += 1
                eq += ps["units"] * ps["last_c"]
        for t in to_close:
            del pos[t]

        # 2) execute pending entries at today's close
        for t in pend_entries:
            if t in pos or len(pos) >= p.n_pos:
                continue
            c = d.close.at[dt, t]
            a = d.atr.at[dt, t]
            if not (np.isfinite(c) and np.isfinite(a) and c > 0):
                continue
            stop = c - exit_cfg["stop_atr"] * a
            if exit_cfg.get("gap_low_stop"):
                lo = d.low.at[dt, t]
                if np.isfinite(lo):
                    stop = max(stop, lo * 0.995)
            if stop <= 0 or stop >= c:
                continue
            risk_ps = (c - stop) / c
            value = min(p.risk_frac * eq / risk_ps, p.pos_cap * eq, cash)
            if value < 0.005 * eq:
                continue
            units = value / c
            cash -= value * (1 + p.cost_bps / 1e4)
            pos[t] = dict(units=units, stop=stop, hi=c, entry=c, entry_dt=dt,
                          days=0, last_c=c)
        pend_entries = []

        # 3) generate today's signals -> execute tomorrow
        if dt in signals.index and (entry_gate is None or bool(entry_gate.get(dt, False))):
            sig = signals.loc[dt]
            cands = sig.index[sig.fillna(False)]
            cands = [t for t in cands if t not in pos]
            if cands:
                strength = d.mom126.loc[dt, cands].fillna(0.0)
                pend_entries = list(strength.sort_values(ascending=False).index[:10])

        eq = cash + sum(ps["units"] * ps["last_c"] for ps in pos.values())
        eq_curve.append((dt, eq))

    ec = pd.Series(dict(eq_curve))
    tr = pd.DataFrame(trades)
    return {"equity": ec, "trades": tr}


def trade_stats(tr: pd.DataFrame) -> dict:
    if not len(tr):
        return {"n": 0}
    win = (tr["r"] > 0).mean()
    return {
        "n": len(tr),
        "win%": round(100 * win, 1),
        "avg_win%": round(100 * tr.loc[tr["r"] > 0, "r"].mean(), 1),
        "avg_loss%": round(100 * tr.loc[tr["r"] <= 0, "r"].mean(), 1),
        "expectancy%": round(100 * tr["r"].mean(), 2),
        "avg_days": round(tr["days"].mean(), 0),
        "payoff": round(-tr.loc[tr["r"] > 0, "r"].mean() / tr.loc[tr["r"] <= 0, "r"].mean(), 2)
        if (tr["r"] <= 0).any() else np.nan,
    }
