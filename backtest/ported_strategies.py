"""Strategies ported onto this engine from other stacks in the repo.

``rotate3_conviction`` — Conviction Rotation 7/3 (momentum-live's promoted
    production baseline, ``rotate3_score``). The score/gate definitions come
    from the same research lineage the public repo omits:
    ``strategies/columbia/code/controlled_momentum.py``. Trend gate
    (close > EMA200, 126d return >= 0, close >= 70% of 52w high) plus a
    points score rewarding NON-overextension (low vol/ATR/BB-width, flat EMA20
    slope, small wicks, near EMA20, weekly RSI 50-70) and cross-sectional
    126d/63d rank. Each rebalance keeps at most 7 current holdings still ranked
    in the top 25 and refills to 10 names, equal weight, next-close execution.

``hitpicks_v6`` — the Hitpicks V6 nine-point bull score
    (``strategies/hitpicks/STRATEGY.md`` is canonical): 9 trend/momentum/
    structure/RSI conditions, score >= 7 eligible, top-10 sector gate by 60d
    return, tiered pick counts, NIFTY-vs-SMA200 cash overlay, monthly re-pick
    with weekly stop-loss checks (close < SMA20 AND RSI < 45).
    Run with ``--rebalance weekly`` so the Friday stop checks can fire; picks
    refresh on the first call in each new month.

    Documented deviations from the original stack, all conservative:
    * sector 60d return uses the median of constituents for EVERY sector
      (the original prefers sector-ETF returns where one exists);
    * execution is this engine's t+1 close after a last-session-of-period
      signal, vs first-trading-day signal in the original — one session apart;
    * the universe is the intersection of the curated 264-name list with the
      watchlist store (names missing from the store are skipped).
"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pandas as pd

from engine import MarketView

REPO = Path(__file__).resolve().parent.parent
HITPICKS_UNIVERSE_CSV = REPO / "backtest" / "strategy_sources" / "hitpicks_universe.csv"
NIFTY50_CSV = REPO / "data" / "indices" / "NIFTY50.csv"

_YEAR = 252


# --------------------------------------------------------------------------- #
# shared feature helpers (panel = date x symbol frame)
# --------------------------------------------------------------------------- #
def _ema(panel: pd.DataFrame, span: int) -> pd.DataFrame:
    return panel.ewm(span=span, adjust=False).mean()


def _wilder(panel: pd.DataFrame, period: int) -> pd.DataFrame:
    return panel.ewm(alpha=1.0 / period, adjust=False).mean()


def _rsi(close: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    delta = close.diff()
    gain = _wilder(delta.clip(lower=0.0), period)
    loss = _wilder((-delta).clip(lower=0.0), period)
    rs = gain / loss.replace(0.0, np.nan)
    return 100.0 - 100.0 / (1.0 + rs)


def _weekly_rsi(close: pd.DataFrame, period: int = 14) -> pd.Series:
    weekly = close.resample("W-FRI").last().dropna(how="all")
    rsi = _rsi(weekly, period)
    return rsi.iloc[-1] if len(rsi) else pd.Series(dtype=float)


def _below_pctile(row: pd.Series, members: pd.Series, pctile: float) -> pd.Series:
    """1.0 where the value sits below the member cross-sectional percentile."""
    values = row.where(members)
    cutoff = values.quantile(pctile)
    if not np.isfinite(cutoff):
        return pd.Series(0.0, index=row.index)
    return (values <= cutoff).astype(float).fillna(0.0)


# --------------------------------------------------------------------------- #
# Conviction Rotation 7/3
# --------------------------------------------------------------------------- #
def _rotate3_score(view: MarketView) -> pd.Series:
    """Controlled-momentum score for the eligible names on ``view.as_of``."""
    close = view.panel("close")
    high = view.panel("high")
    low = view.panel("low")
    open_ = view.panel("open")
    volume = view.panel("volume")
    members = pd.Series(False, index=close.columns)
    members.loc[[s for s in view.eligible if s in members.index]] = True

    ema200 = _ema(close, 200).iloc[-1]
    last = close.iloc[-1]
    ret126 = (close.iloc[-1] / close.iloc[-127] - 1.0) if len(close) > 127 else pd.Series(np.nan, index=close.columns)
    ret63 = (close.iloc[-1] / close.iloc[-64] - 1.0) if len(close) > 64 else pd.Series(np.nan, index=close.columns)
    high252 = close.tail(_YEAR).max()

    gate = (last > ema200) & (ret126 >= 0.0) & (last >= 0.70 * high252)
    gate &= ema200.notna() & ret126.notna() & high252.notna()
    gate &= members

    returns = close.pct_change()
    vol21 = returns.tail(21).std()

    prev_close = close.shift(1)
    true_range = np.maximum(high - low, np.maximum((high - prev_close).abs(), (prev_close - low).abs()))
    atr14 = _wilder(true_range, 14).iloc[-1]
    atr_ratio = atr14 / last

    std20 = close.tail(20).std()
    bb_width = (4.0 * std20) / last

    ema20_frame = _ema(close, 20)
    ema20 = ema20_frame.iloc[-1]
    dema_slope = ema20 - (ema20_frame.iloc[-21] if len(ema20_frame) > 21 else ema20)

    turnover20 = (close * volume).tail(20).mean()

    upper_wick = ((high - np.maximum(open_, close)) / close).tail(5).mean()

    wrsi = _weekly_rsi(close).reindex(close.columns)
    rsi_band = (wrsi >= 50.0) & (wrsi <= 70.0)

    rank126 = ret126.where(members).rank(pct=True)
    rank63 = ret63.where(members).rank(pct=True)

    score = (
        3.0 * gate.astype(float)
        + _below_pctile(vol21, members, 0.80)
        + _below_pctile(atr_ratio, members, 0.80)
        + _below_pctile(bb_width, members, 0.80)
        + _below_pctile(dema_slope, members, 0.90)
        + _below_pctile(turnover20, members, 0.80)
        + (upper_wick < 0.02).astype(float)
        + (last <= 1.05 * ema20).astype(float)
        + rsi_band.astype(float)
        + rank126.fillna(0.0)
        + 0.5 * rank63.fillna(0.0)
    )
    return score.where(gate).dropna().sort_values(ascending=False)


def rotate3_weight_fn(book: int = 10, keep_rank: int = 25, max_keep: int = 7):
    """Stateful weight function: keep <=7 top-25 incumbents, refill to 10."""
    held: list[str] = []

    def weight_fn(view: MarketView) -> pd.Series:
        nonlocal held
        ranked = _rotate3_score(view)
        if ranked.empty:
            held = []
            return pd.Series(dtype=float)
        rank_pos = {sym: i + 1 for i, sym in enumerate(ranked.index)}
        keepers = [h for h in held if rank_pos.get(h, 10**9) <= keep_rank]
        keepers = sorted(keepers, key=lambda h: rank_pos[h])[:max_keep]
        need = book - len(keepers)
        fillers = [sym for sym in ranked.index if sym not in keepers][:need]
        held = keepers + fillers
        if not held:
            return pd.Series(dtype=float)
        return pd.Series(1.0 / len(held), index=held)

    return weight_fn


# --------------------------------------------------------------------------- #
# Hitpicks V6
# --------------------------------------------------------------------------- #
def _load_hitpicks_sectors() -> dict[str, str]:
    sectors: dict[str, str] = {}
    with HITPICKS_UNIVERSE_CSV.open() as fh:
        for row in csv.DictReader(fh):
            symbol = (row.get("symbol") or row.get("ticker") or "").strip().upper()
            sector = (row.get("sector") or "").strip()
            if symbol and sector:
                sectors[symbol] = sector
    if not sectors:
        raise ValueError(f"no symbol/sector rows parsed from {HITPICKS_UNIVERSE_CSV}")
    return sectors


def _load_nifty_close() -> pd.Series:
    frame = pd.read_csv(NIFTY50_CSV)
    series = pd.Series(
        pd.to_numeric(frame["close"], errors="coerce").to_numpy(),
        index=pd.to_datetime(frame["date"]),
    ).dropna()
    return series.sort_index()


def _bull_score(close: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series]:
    """(score 0-9, sma20, rsi14) for the latest bar of every column."""
    last = close.iloc[-1]
    sma20 = close.tail(20).mean()
    sma50 = close.tail(50).mean()
    sma200 = close.tail(200).mean()
    r20 = (last / close.iloc[-22] - 1.0) * 100.0 if len(close) > 22 else pd.Series(np.nan, index=close.columns)
    r60 = (last / close.iloc[-62] - 1.0) * 100.0 if len(close) > 62 else pd.Series(np.nan, index=close.columns)
    high252 = close.tail(_YEAR).max()
    low252 = close.tail(_YEAR).min()
    dist_high = (last / high252 - 1.0) * 100.0
    dist_low = (last / low252 - 1.0) * 100.0
    rsi = _rsi(close).iloc[-1]

    score = (
        (last > sma20).astype(int)
        + (last > sma50).astype(int)
        + (last > sma200).astype(int)
        + (r20 > 0.0).astype(int)
        + (r60 > 5.0).astype(int)
        + (r60 > 15.0).astype(int)
        + ((dist_high >= -25.0) & (dist_high <= 0.0)).astype(int)
        + (dist_low > 20.0).astype(int)
        + ((rsi >= 45.0) & (rsi <= 75.0)).astype(int)
    )
    enough_history = close.notna().sum() >= 250
    return score.where(enough_history), sma20, rsi


def _cash_fraction(nifty: pd.Series, as_of: pd.Timestamp) -> float:
    upto = nifty.loc[:as_of]
    if len(upto) < 200:
        return 0.30
    pct = (float(upto.iloc[-1]) / float(upto.tail(200).mean()) - 1.0) * 100.0
    if pct > 5.0:
        return 0.20
    if pct >= 0.0:
        return 0.30
    if pct >= -3.0:
        return 0.45
    return 0.55


def hitpicks_v6_weight_fn():
    """Monthly 9-point picks + weekly stop-loss checks. Use --rebalance weekly."""
    sectors = _load_hitpicks_sectors()
    nifty = _load_nifty_close()
    held: list[str] = []
    held_month: str = ""

    def weight_fn(view: MarketView) -> pd.Series:
        nonlocal held, held_month
        close_all = view.panel("close")
        in_universe = [s for s in close_all.columns if s in sectors and s in view.eligible]
        close = close_all[in_universe]
        if close.empty:
            held, held_month = [], ""
            return pd.Series(dtype=float)

        score, sma20, rsi = _bull_score(close)
        cash = _cash_fraction(nifty, view.as_of)
        month = view.as_of.strftime("%Y-%m")

        if month != held_month:  # monthly re-pick
            sector_r60: dict[str, list[float]] = {}
            r60 = (close.iloc[-1] / close.iloc[-62] - 1.0) if len(close) > 62 else pd.Series(np.nan, index=close.columns)
            for symbol in close.columns:
                if np.isfinite(r60.get(symbol, np.nan)):
                    sector_r60.setdefault(sectors[symbol], []).append(float(r60[symbol]))
            ranked_sectors = sorted(
                ((np.median(vals), name) for name, vals in sector_r60.items() if len(vals) >= 2),
                reverse=True,
            )
            allowed = {name for _, name in ranked_sectors[:10]}

            eligible = score[(score >= 7) & score.index.map(lambda s: sectors[s] in allowed)]
            tier = lambda n: sorted(eligible[eligible == n].index)  # noqa: E731 - spec: alphabetical within tier
            pool_8plus = tier(9) + tier(8)
            if len(pool_8plus) >= 10:
                picks = pool_8plus[:10]
            elif len(pool_8plus) >= 4:
                picks = pool_8plus
            else:
                need = max(0, 3 - len(pool_8plus))
                picks = pool_8plus + tier(7)[:need]
            held, held_month = picks, month
        else:  # weekly stop check: close < sma20 AND rsi < 45
            last = close.iloc[-1]
            held = [
                s for s in held
                if s in close.columns
                and not (last[s] < sma20[s] and rsi[s] < 45.0)
            ]

        if not held:
            return pd.Series(dtype=float)
        return pd.Series((1.0 - cash) / len(held), index=held)

    return weight_fn
