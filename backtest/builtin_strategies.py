"""Reference strategies shipped with the engine, one per execution mode.

``donchian20_above200`` (event mode)
    Fresh 20-session Donchian breakout while the close is above its 200-session
    average. Exposed twice on purpose: a per-bar callable for the honest
    ``generate_signals`` path, and a vectorised builder for full-history runs.
    The two are asserted equal in the test suite.

``mom126_top15`` (portfolio mode)
    Top 15 names by 126-session total return, equal weight, monthly rebalance.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from data_api import OhlcvStore, Universe  # noqa: E402
from engine import MarketView, Signal, empty_signals, normalize_signals  # noqa: E402


@dataclass(frozen=True)
class DonchianParams:
    """Breakout geometry. ``min_history`` covers the freshness lookback."""

    lookback: int = 20
    trend_ma: int = 200
    stop_lookback: int = 10
    score_lookback: int = 126

    def __post_init__(self) -> None:
        if min(self.lookback, self.trend_ma, self.stop_lookback, self.score_lookback) < 2:
            raise ValueError("all Donchian lookbacks must be >= 2")

    @property
    def min_history(self) -> int:
        """Bars needed to evaluate the raw condition on both t and t-1."""
        return max(self.trend_ma + 1, self.score_lookback + 1, self.lookback + 2)


DONCHIAN: Final[DonchianParams] = DonchianParams()


def _raw_breakout(
    close: np.ndarray, high: np.ndarray, pos: int, params: DonchianParams
) -> tuple[bool, float, float]:
    """Raw (non-fresh) breakout state at ``pos``: (fired, trigger, sma)."""
    if pos < max(params.trend_ma - 1, params.lookback):
        return False, np.nan, np.nan
    trigger = float(high[pos - params.lookback : pos].max())
    sma = float(close[pos - params.trend_ma + 1 : pos + 1].mean())
    last = float(close[pos])
    return bool(last > trigger and last > sma), trigger, sma


def donchian_signal_fn(params: DonchianParams = DONCHIAN):
    """Build the per-bar callable used by :func:`engine.generate_signals`."""

    def signal_fn(symbol: str, hist: pd.DataFrame) -> Signal | None:
        if len(hist) < params.min_history:
            return None
        close = hist["close"].to_numpy(dtype=float)
        high = hist["high"].to_numpy(dtype=float)
        low = hist["low"].to_numpy(dtype=float)
        pos = len(hist) - 1
        fired, trigger, _ = _raw_breakout(close, high, pos, params)
        if not fired:
            return None
        prior_fired, _, _ = _raw_breakout(close, high, pos - 1, params)
        if prior_fired:
            return None
        stop = float(low[pos - params.stop_lookback + 1 : pos + 1].min())
        if not np.isfinite(stop) or stop >= trigger:
            return None
        past = float(close[pos - params.score_lookback])
        score = close[pos] / past - 1.0 if past > 0.0 else 0.0
        return Signal(
            symbol=symbol,
            signal_date=pd.Timestamp(hist.index[-1]),
            trigger=trigger,
            stop=stop,
            score=float(score),
            reason=f"donchian{params.lookback}_above{params.trend_ma}dma",
        )

    return signal_fn


def build_donchian_signals(
    store: OhlcvStore,
    sessions: pd.DatetimeIndex,
    universe: Universe | None = None,
    params: DonchianParams = DONCHIAN,
) -> pd.DataFrame:
    """Vectorised equivalent of :func:`donchian_signal_fn` over the whole store."""
    session_set = pd.DatetimeIndex(sessions)
    reason = f"donchian{params.lookback}_above{params.trend_ma}dma"
    chunks: list[pd.DataFrame] = []
    for symbol in store.symbols:
        frame = store.frame(symbol)
        if len(frame) < params.min_history:
            continue
        close, high, low = frame["close"], frame["high"], frame["low"]
        trigger = high.rolling(params.lookback).max().shift(1)
        sma = close.rolling(params.trend_ma).mean()
        raw = (close > trigger) & (close > sma)
        fresh = raw & ~raw.shift(1, fill_value=False)
        stop = low.rolling(params.stop_lookback).min()
        score = close / close.shift(params.score_lookback) - 1.0
        ordinal = np.arange(len(frame))
        keep = (
            fresh.to_numpy()
            & (ordinal >= params.min_history - 1)
            & (stop.to_numpy() < trigger.to_numpy())
            & np.isfinite(stop.to_numpy())
        )
        if not keep.any():
            continue
        chunks.append(
            pd.DataFrame(
                {
                    "signal_date": frame.index[keep],
                    "symbol": symbol,
                    "trigger": trigger.to_numpy()[keep],
                    "stop": stop.to_numpy()[keep],
                    "score": np.nan_to_num(score.to_numpy()[keep], nan=0.0),
                    "reason": reason,
                }
            )
        )
    if not chunks:
        return empty_signals()
    signals = pd.concat(chunks, ignore_index=True)
    signals = signals[signals["signal_date"].isin(session_set)]
    signals = normalize_signals(signals)
    if universe is not None:
        signals = universe.filter_signals(signals)
    return signals.reset_index(drop=True)


def momentum_rank_fn(lookback: int = 126):
    """Cross-sectional total-return ranker for portfolio mode."""
    if lookback < 2:
        raise ValueError("lookback must be >= 2")

    def rank_fn(view: MarketView) -> pd.Series:
        panel = view.panel("close")
        if len(panel) <= lookback:
            return pd.Series(dtype=float)
        names = [s for s in view.eligible if s in panel.columns]
        if not names:
            return pd.Series(dtype=float)
        window = panel.loc[:, names]
        last = window.iloc[-1]
        past = window.iloc[-(lookback + 1)]
        scores = (last / past - 1.0).replace([np.inf, -np.inf], np.nan).dropna()
        return scores[scores > 0.0]

    return rank_fn
