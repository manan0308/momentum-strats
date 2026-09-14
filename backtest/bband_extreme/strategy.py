"""Literal simulator for the weekly Bollinger-extreme spec.

WHY THIS IS NOT A DROP-IN
-------------------------
``strategies/bollinger_extreme_weekly/strategy.py`` holds the rule and a legal
event-mode drop-in, but two clauses of the spec fall outside the drop-in
contract altogether and no amount of care inside ``build()``/``signal()`` can
recover them:

* **Fixed-rupee sizing off the ORIGINAL capital, never rebalanced.** Portfolio
  mode speaks in fractions of *current* NAV and reasserts them every cadence;
  event mode sizes at ``1/slots`` of current NAV. Neither can say "always
  ₹40,000, and never look at it again". The distinction is the whole point of
  the spec -- it is what makes the book drift out of balance as winners run and
  what makes late entries progressively smaller bets.
* **Exits decided on a weekly CLOSE, executed at the next open.** Event mode
  resolves stops intrabar (``low <= stop``), which fires on wicks the weekly
  close never confirmed, and it has no way to express "below the 34-week average
  of weekly closes" at all.

So this module simulates the spec directly, and borrows everything else from the
house: :func:`data_api`/``pipeline.data`` for the PIT panel and its eligibility
gate, :class:`costs.GrowwDeliveryCosts` plus 5 bps slippage for friction, and
``engine.performance_metrics`` / ``engine.BacktestResult`` for the metrics and
the output contract. No metric is computed here.

NO LOOKAHEAD
------------
Decisions read weekly bars whose week-end session is at or before the decision
date. Execution happens on the first session STRICTLY after it. Both are
asserted in :func:`simulate` rather than trusted.

THE 20% STOP CAN GAP THROUGH, AND IS ALLOWED TO
-----------------------------------------------
The stop is a test on a weekly close, and the fill is the next session's open.
A week that closes 19% down and gaps to -31% on Monday is booked as a -31%
trade, not a -20% one. Selling at the stop level would be inventing liquidity
that was never offered.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Final

import numpy as np
import pandas as pd

_BACKTEST = Path(__file__).resolve().parent.parent
_REPO = _BACKTEST.parent
for _path in (str(_BACKTEST), str(_REPO)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from costs import CostModel, OrderCost, build_cost_model  # noqa: E402
from engine import BPS, BacktestResult, empty_trades  # noqa: E402

from strategies.bollinger_extreme_weekly.strategy import (  # noqa: E402
    ATR_MULT,
    ATR_WEEKS,
    MA_WEEKS,
    POSITION_PCT,
    RS_WEEKS,
    SD_MULT,
    SLOTS,
    STOP_PCT,
    TREND_MA_WEEKS,
    entry_mask,
    exit_reason,
    relative_strength,
    week_end_sessions,
    weekly_atr,
    weekly_closes,
    weekly_extreme,
)

_EPS: Final[float] = 1e-9
DEFAULT_CAPITAL: Final[float] = 1_000_000.0

TRADE_EXTRA_COLUMNS: Final[tuple[str, ...]] = (
    "signal_week",
    "entry_notional_inr",
    "exit_value_inr",
    "cost_inr",
    "hold_weeks",
    "rs_at_entry",
    "gross_return_pct",
)


# --------------------------------------------------------------------------- #
# configuration
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class BbandConfig:
    """One cell of the study. Defaults ARE the user's base spec."""

    label: str = "base"
    ma_weeks: int = MA_WEEKS
    sd_mult: float = SD_MULT
    rs_weeks: int = RS_WEEKS
    trend_ma_weeks: int = TREND_MA_WEEKS
    # Switching the trend leg off entirely is the far end of the exit sweep, and
    # a ladder that stops at 45 weeks cannot say whether looser is better all the
    # way or merely better than 34. It is not a "no exit" run: the 20% initial
    # stop still holds, so a position can still be cut, just never for drifting.
    use_trend_stop: bool = True
    stop_pct: float = STOP_PCT
    slots: int = SLOTS
    position_pct: float = POSITION_PCT
    # The ambiguous third leg. Off in the base run by explicit instruction.
    chandelier: bool = False
    atr_weeks: int = ATR_WEEKS
    atr_mult: float = ATR_MULT
    # "original" = 4% of the starting capital forever (the spec, literally).
    # "nav" = 4% of NAV at the moment of entry (the noted variant).
    sizing: str = "original"
    # Trim winners back to ``position_pct`` of current NAV at each quarter end.
    # False is the spec: a position runs untouched until it exits.
    rebalance_quarterly: bool = False
    capital: float = DEFAULT_CAPITAL
    cost_model: str = "groww"
    cost_bps: float = 10.0
    slippage_bps: float = 5.0

    def __post_init__(self) -> None:
        if self.ma_weeks < 2 or self.trend_ma_weeks < 2 or self.rs_weeks < 1:
            raise ValueError("week windows must be >= 2 (>= 1 for rs_weeks)")
        if not 0.0 < self.stop_pct < 1.0:
            raise ValueError("stop_pct must be in (0, 1)")
        if self.slots < 1:
            raise ValueError("slots must be >= 1")
        if not 0.0 < self.position_pct <= 1.0:
            raise ValueError("position_pct must be in (0, 1]")
        if self.sizing not in ("original", "nav"):
            raise ValueError("sizing must be 'original' or 'nav'")
        if self.capital <= 0.0:
            raise ValueError("capital must be > 0")
        build_cost_model(self.cost_model, self.cost_bps)

    @property
    def warmup_weeks(self) -> int:
        """Weekly bars needed before the first decision can be made."""
        needed = [self.ma_weeks, self.trend_ma_weeks, self.rs_weeks + 1]
        if self.chandelier:
            needed.append(self.atr_weeks + 1)
        return max(needed)

    def describe(self) -> str:
        parts = [
            f"ma{self.ma_weeks}w", f"sd{self.sd_mult:g}", f"stop{self.stop_pct:.0%}",
            f"trend{self.trend_ma_weeks}w" if self.use_trend_stop else "trend=off",
            f"{self.slots}x{self.position_pct:.0%}", f"size={self.sizing}",
        ]
        if self.chandelier:
            parts.append(f"chandelier{self.atr_mult:g}xATR{self.atr_weeks}w")
        if self.rebalance_quarterly:
            parts.append("trim=quarterly")
        return " ".join(parts)


# --------------------------------------------------------------------------- #
# the panel, prepared once and reused by every cell
# --------------------------------------------------------------------------- #
@dataclass
class WeeklyPanels:
    """Everything derived from the price panel that does not depend on a cell.

    Built once per universe and shared across the whole grid: the weekly
    resample and the eligibility alignment are the expensive parts, and neither
    varies with a parameter.
    """

    calendar: pd.DatetimeIndex
    week_ends: pd.DatetimeIndex
    exec_session: dict[pd.Timestamp, pd.Timestamp]
    close: pd.DataFrame          # daily, forward-filled inside each symbol's life
    exec_price: pd.DataFrame     # daily open, falling back to the same day's close
    weekly_close: pd.DataFrame
    weekly_high: pd.DataFrame
    weekly_low: pd.DataFrame
    weekly_eligible: pd.DataFrame
    last_valid: pd.Series        # per symbol, the final session it printed a bar
    benchmark_weekly: pd.Series

    _atr_cache: dict[int, pd.DataFrame] = field(default_factory=dict)

    def atr(self, atr_weeks: int) -> pd.DataFrame:
        cached = self._atr_cache.get(atr_weeks)
        if cached is None:
            cached = weekly_atr(self.weekly_high, self.weekly_low, self.weekly_close, atr_weeks)
            self._atr_cache[atr_weeks] = cached
        return cached


def build_panels(bundle: Any, benchmark_close: pd.Series) -> WeeklyPanels:
    """Resample a loaded :class:`pipeline.data.UniverseBundle` onto weekly bars."""
    store = bundle.store
    calendar = store.calendar()
    raw_close = store.panel("close").reindex(calendar)
    raw_open = store.panel("open").reindex(calendar)
    raw_high = store.panel("high").reindex(calendar)
    raw_low = store.panel("low").reindex(calendar)

    live = raw_close.notna()
    inside = live.cummax() & live[::-1].cummax()[::-1]
    close = raw_close.ffill().where(inside)
    # A symbol that did not print an open on the execution session is filled at
    # that session's close instead of being skipped: the alternative silently
    # drops entries and exits on thin days, which biases both directions.
    exec_price = raw_open.where(raw_open.notna(), close).where(inside)

    week_ends = week_end_sessions(calendar)
    weekly_close = weekly_closes(raw_close, week_ends)
    weekly_high = weekly_extreme(raw_high, week_ends, "max")
    weekly_low = weekly_extreme(raw_low, week_ends, "min")

    eligible = bundle.universe.eligible_panel.reindex(calendar).fillna(False)
    weekly_eligible = eligible.reindex(week_ends).fillna(False)

    positions = {ts: i for i, ts in enumerate(calendar)}
    exec_session: dict[pd.Timestamp, pd.Timestamp] = {}
    for week_end in week_ends:
        nxt = positions[week_end] + 1
        if nxt < len(calendar):
            exec_session[week_end] = calendar[nxt]

    last_valid = raw_close.apply(lambda col: col.last_valid_index())

    bench = benchmark_close.sort_index()
    bench_weekly = bench.groupby(bench.index.to_period("W")).last()
    bench_weekly.index = pd.DatetimeIndex(
        pd.Series(bench.index, index=bench.index).groupby(bench.index.to_period("W")).last()
    )
    bench_weekly = bench_weekly.reindex(week_ends).ffill()

    return WeeklyPanels(
        calendar=calendar,
        week_ends=week_ends,
        exec_session=exec_session,
        close=close,
        exec_price=exec_price,
        weekly_close=weekly_close,
        weekly_high=weekly_high,
        weekly_low=weekly_low,
        weekly_eligible=weekly_eligible,
        last_valid=last_valid,
        benchmark_weekly=bench_weekly,
    )


# --------------------------------------------------------------------------- #
# per-cell signal panels
# --------------------------------------------------------------------------- #
@dataclass
class CellSignals:
    """The three weekly panels one parameter cell needs, computed once."""

    entries: pd.DataFrame        # bool: weekly close above the upper band AND eligible
    rank: pd.DataFrame           # 55-week relative return vs the benchmark
    trend: pd.DataFrame          # the trend-stop moving average
    atr: pd.DataFrame | None


def build_signals(panels: WeeklyPanels, cfg: BbandConfig) -> CellSignals:
    weekly_close = panels.weekly_close
    fires = entry_mask(weekly_close, cfg.ma_weeks, cfg.sd_mult)
    # Membership and the turnover floor gate ENTRIES only, matching every other
    # event-replay family in this repo: a name that drops out of the index while
    # held is exited by the rule, not by the index committee.
    entries = fires & panels.weekly_eligible.reindex(columns=weekly_close.columns).fillna(False)
    rank = relative_strength(weekly_close, panels.benchmark_weekly, cfg.rs_weeks)
    trend = weekly_close.rolling(cfg.trend_ma_weeks, min_periods=cfg.trend_ma_weeks).mean()
    atr = panels.atr(cfg.atr_weeks) if cfg.chandelier else None
    return CellSignals(entries=entries, rank=rank, trend=trend, atr=atr)


# --------------------------------------------------------------------------- #
# the simulation
# --------------------------------------------------------------------------- #
@dataclass
class _Position:
    symbol: str
    signal_week: pd.Timestamp
    entry_date: pd.Timestamp
    entry_price: float           # slipped: what the net book actually paid
    raw_entry_price: float
    qty: float
    qty_gross: float
    notional_inr: float
    rs_at_entry: float
    peak_weekly_close: float
    entry_cost_inr: float


def simulate(
    panels: WeeklyPanels,
    cfg: BbandConfig,
    start: str | pd.Timestamp,
    end: str | pd.Timestamp,
    signals: CellSignals | None = None,
) -> tuple[BacktestResult, dict[str, Any]]:
    """Run one cell over ``[start, end]`` and return the house result object.

    The book starts empty on ``start``; nothing is inherited from before the
    window. Warm-up for the 55-week average comes from bars BEFORE ``start``,
    which is why ``panels`` is always built over the full history even when the
    window is six months long.
    """
    sig = signals if signals is not None else build_signals(panels, cfg)
    model = build_cost_model(cfg.cost_model, cfg.cost_bps)
    slip = cfg.slippage_bps / BPS

    sessions = panels.calendar[
        (panels.calendar >= pd.Timestamp(start)) & (panels.calendar <= pd.Timestamp(end))
    ]
    if len(sessions) < 2:
        raise ValueError(f"only {len(sessions)} session(s) in [{start}, {end}]")

    # week end -> the session it is executed on, restricted to this window
    plan: dict[pd.Timestamp, pd.Timestamp] = {}
    for week_end in panels.week_ends:
        if week_end < sessions[0] or week_end > sessions[-1]:
            continue
        target = panels.exec_session.get(week_end)
        if target is None or target > sessions[-1]:
            continue
        assert target > week_end, "execution must land strictly after the decision"
        plan[target] = week_end

    quarter_ends = _quarter_end_weeks(panels.week_ends)

    cash = cfg.capital
    cash_gross = cfg.capital
    open_positions: list[_Position] = []
    closed: list[dict[str, Any]] = []
    costs = OrderCost.zero()
    slippage_inr = 0.0
    navs: list[float] = []
    navs_gross: list[float] = []
    exposures: list[float] = []
    occupancy: list[float] = []
    n_skipped_no_slot = 0
    n_skipped_no_cash = 0
    trimmed_inr = 0.0

    close = panels.close
    exec_price = panels.exec_price

    def _sell(
        pos: _Position, on: pd.Timestamp, price: float, raw_price: float, reason: str
    ) -> None:
        nonlocal cash, cash_gross, costs, slippage_inr
        proceeds = pos.qty * price
        cost = model.order_cost(proceeds, "sell")
        cash += proceeds - cost.total
        cash_gross += pos.qty_gross * raw_price
        costs = costs + cost
        slippage_inr += pos.qty * (raw_price - price)
        total_cost = pos.entry_cost_inr + cost.total
        gross_ret = raw_price / pos.raw_entry_price - 1.0
        net_ret = (proceeds - cost.total) / pos.notional_inr - 1.0
        closed.append(
            {
                "symbol": pos.symbol,
                "signal_date": pos.signal_week,
                "signal_week": pos.signal_week,
                "entry_date": pos.entry_date,
                "entry_price": pos.entry_price,
                "exit_date": on,
                "exit_price": price,
                "exit_reason": reason,
                "net_return_pct": net_ret * 100.0,
                "gross_return_pct": gross_ret * 100.0,
                "net_r": net_ret / cfg.stop_pct,
                "entry_notional_inr": pos.notional_inr,
                "exit_value_inr": proceeds,
                "cost_inr": total_cost,
                "hold_weeks": _weeks_between(pos.signal_week, on),
                "rs_at_entry": pos.rs_at_entry,
            }
        )

    for date in sessions:
        # --- 1. forced exits: the symbol has stopped printing bars ----------- #
        survivors: list[_Position] = []
        for pos in open_positions:
            final = panels.last_valid.get(pos.symbol)
            if final is not None and pd.notna(final) and date > final:
                mark = float(close.at[final, pos.symbol])
                _sell(pos, date, mark * (1.0 - slip), mark, "delisted")
            else:
                survivors.append(pos)
        open_positions = survivors

        week_end = plan.get(date)
        if week_end is not None:
            # --- 2. exits decided on last week's close, filled at this open -- #
            survivors = []
            for pos in open_positions:
                if pos.signal_week >= week_end:
                    survivors.append(pos)
                    continue
                wc = _at(panels.weekly_close, week_end, pos.symbol)
                if np.isfinite(wc):
                    pos.peak_weekly_close = max(pos.peak_weekly_close, wc)
                level = None
                if cfg.chandelier and sig.atr is not None:
                    atr = _at(sig.atr, week_end, pos.symbol)
                    if np.isfinite(atr):
                        level = pos.peak_weekly_close - cfg.atr_mult * atr
                trend = _at(sig.trend, week_end, pos.symbol) if cfg.use_trend_stop else float("nan")
                reason = exit_reason(wc, pos.entry_price, trend, cfg.stop_pct, level)
                if reason is None:
                    survivors.append(pos)
                    continue
                raw = _at(exec_price, date, pos.symbol)
                if not np.isfinite(raw):
                    survivors.append(pos)
                    continue
                _sell(pos, date, raw * (1.0 - slip), raw, reason)
            open_positions = survivors

            # --- 3. optional quarterly trim of winners ----------------------- #
            if cfg.rebalance_quarterly and week_end in quarter_ends and open_positions:
                nav_now = cash + sum(
                    p.qty * _at(close, date, p.symbol) for p in open_positions
                )
                cap = cfg.position_pct * nav_now
                for pos in open_positions:
                    price = _at(exec_price, date, pos.symbol)
                    if not np.isfinite(price):
                        continue
                    value = pos.qty * price
                    if value <= cap * (1.0 + 1e-9):
                        continue
                    sell_qty = (value - cap) / price
                    fill = price * (1.0 - slip)
                    proceeds = sell_qty * fill
                    cost = model.order_cost(proceeds, "sell")
                    cash += proceeds - cost.total
                    costs = costs + cost
                    slippage_inr += sell_qty * (price - fill)
                    trimmed_inr += proceeds
                    shrink = 1.0 - sell_qty / pos.qty
                    pos.qty -= sell_qty
                    pos.qty_gross *= shrink
                    pos.notional_inr *= shrink
                    cash_gross += sell_qty * price

            # --- 4. entries decided on last week's close, filled at this open- #
            held = {p.symbol for p in open_positions}
            free = cfg.slots - len(open_positions)
            if free > 0:
                row = sig.entries.loc[week_end]
                candidates = [str(s) for s in row.index[row.to_numpy(dtype=bool)]]
                candidates = [s for s in candidates if s not in held]
                if candidates:
                    scores = sig.rank.loc[week_end, candidates]
                    # A missing RS (the first weeks of the panel, before the
                    # benchmark has 55 weeks behind it) ranks last rather than
                    # disqualifying the name: it is a ranking input, not a filter.
                    ordered = sorted(
                        candidates,
                        key=lambda s: (
                            -(float(scores[s]) if np.isfinite(scores[s]) else -np.inf),
                            s,
                        ),
                    )
                    nav_now = cash + sum(
                        p.qty * _at(close, date, p.symbol) for p in open_positions
                    )
                    for symbol in ordered:
                        if free <= 0:
                            n_skipped_no_slot += len(ordered) - ordered.index(symbol)
                            break
                        raw = _at(exec_price, date, symbol)
                        mark = _at(close, date, symbol)
                        if not (np.isfinite(raw) and raw > 0.0 and np.isfinite(mark)):
                            continue
                        base = cfg.capital if cfg.sizing == "original" else nav_now
                        notional = cfg.position_pct * base
                        cost = model.order_cost(notional, "buy")
                        if notional + cost.total > cash + 1e-6:
                            n_skipped_no_cash += 1
                            continue
                        price = raw * (1.0 + slip)
                        qty = notional / price
                        cash -= notional + cost.total
                        costs = costs + cost
                        slippage_inr += qty * (price - raw)
                        qty_gross = 0.0
                        if cash_gross >= notional:
                            qty_gross = notional / raw
                            cash_gross -= notional
                        rs = float(scores[symbol]) if np.isfinite(scores[symbol]) else float("nan")
                        open_positions.append(
                            _Position(
                                symbol=symbol,
                                signal_week=week_end,
                                entry_date=date,
                                entry_price=price,
                                raw_entry_price=raw,
                                qty=qty,
                                qty_gross=qty_gross,
                                notional_inr=notional,
                                rs_at_entry=rs,
                                peak_weekly_close=_at(panels.weekly_close, week_end, symbol),
                                entry_cost_inr=cost.total,
                            )
                        )
                        free -= 1

        # --- 5. mark to market ---------------------------------------------- #
        held_value = 0.0
        held_value_gross = 0.0
        for pos in open_positions:
            price = _at(close, date, pos.symbol)
            if not np.isfinite(price):
                final = panels.last_valid.get(pos.symbol)
                price = float(close.at[final, pos.symbol]) if final is not None else 0.0
            held_value += pos.qty * price
            held_value_gross += pos.qty_gross * price
        nav = cash + held_value
        nav_gross = cash_gross + held_value_gross
        navs.append(nav)
        navs_gross.append(nav_gross)
        exposures.append(held_value / nav if nav > _EPS else 0.0)
        occupancy.append(len(open_positions) / cfg.slots)

    nav_series = pd.Series(navs, index=sessions, name="nav") / cfg.capital
    nav_gross_series = pd.Series(navs_gross, index=sessions, name="nav_gross") / cfg.capital
    exposure = pd.Series(exposures, index=sessions, name="exposure")
    occupancy_series = pd.Series(occupancy, index=sessions, name="occupancy")

    trades_detail = _trade_frame(closed, cfg.label)
    open_frame = _open_frame(open_positions, sessions[-1], close)

    result = BacktestResult(
        mode="event",
        strategy=f"bband_extreme:{cfg.label}",
        nav=nav_series,
        nav_gross=nav_gross_series,
        trades=trades_detail.loc[:, list(_TRADE_COLUMNS)] if not trades_detail.empty else empty_trades(),
        trades_detail=trades_detail,
        exposure=exposure,
        universe="pit_nifty500;turnover>=1cr/63d",
        cost_model=cfg.cost_model,
        cost_bps=cfg.cost_bps,
        capital=cfg.capital,
        slippage_bps=cfg.slippage_bps,
        costs=costs,
        slippage_inr=slippage_inr,
        rebalance_mode="weekly-close decision, next-open fill",
        holding_rules={
            "ma_weeks": cfg.ma_weeks,
            "sd_mult": cfg.sd_mult,
            "rs_weeks": cfg.rs_weeks,
            "trend_ma_weeks": cfg.trend_ma_weeks if cfg.use_trend_stop else None,
            "stop_pct": cfg.stop_pct,
            "slots": cfg.slots,
            "position_pct": cfg.position_pct,
            "sizing": cfg.sizing,
            "chandelier": cfg.chandelier,
            "atr_weeks": cfg.atr_weeks if cfg.chandelier else None,
            "atr_mult": cfg.atr_mult if cfg.chandelier else None,
            "rebalance_quarterly": cfg.rebalance_quarterly,
        },
        start=str(sessions[0].date()),
        end=str(sessions[-1].date()),
        open_positions=open_frame,
        config_extra={
            "cell": cfg.label,
            "spec": cfg.describe(),
            "time_in_market_pct": float(exposure.mean() * 100.0),
            "slot_occupancy_pct": float(occupancy_series.mean() * 100.0),
            "sessions_with_a_position_pct": float((occupancy_series > 0).mean() * 100.0),
            "n_entries": int(len(closed) + len(open_positions)),
            "n_closed": int(len(closed)),
            "n_open_at_end": int(len(open_positions)),
            "n_skipped_no_slot": int(n_skipped_no_slot),
            "n_skipped_no_cash": int(n_skipped_no_cash),
            "trimmed_inr": float(trimmed_inr),
        },
    )
    extra = {
        "occupancy": occupancy_series,
        "exit_mix": _exit_mix(trades_detail),
        "config": cfg,
    }
    return result, extra


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
_TRADE_COLUMNS: Final[tuple[str, ...]] = (
    "symbol", "strategy", "signal_date", "entry_date", "entry_price",
    "exit_date", "exit_price", "exit_reason", "net_return_pct", "net_r",
)


def _at(frame: pd.DataFrame, row: pd.Timestamp, col: str) -> float:
    """One cell as a float, NaN when the row or column is absent."""
    try:
        return float(frame.at[row, col])
    except (KeyError, ValueError, TypeError):
        return float("nan")


def _weeks_between(a: pd.Timestamp, b: pd.Timestamp) -> float:
    return float((pd.Timestamp(b) - pd.Timestamp(a)).days) / 7.0


def _quarter_end_weeks(week_ends: pd.DatetimeIndex) -> set[pd.Timestamp]:
    """The last week-end session of each calendar quarter."""
    series = pd.Series(week_ends, index=week_ends)
    return {pd.Timestamp(ts) for ts in series.groupby(week_ends.to_period("Q")).last()}


def _trade_frame(closed: list[dict[str, Any]], label: str) -> pd.DataFrame:
    if not closed:
        return empty_trades()
    df = pd.DataFrame(closed)
    df["strategy"] = f"bband_extreme:{label}"
    for col in ("signal_date", "signal_week", "entry_date", "exit_date"):
        df[col] = pd.to_datetime(df[col]).dt.strftime("%Y-%m-%d")
    ordered = [*_TRADE_COLUMNS, *[c for c in df.columns if c not in _TRADE_COLUMNS]]
    return df.loc[:, ordered].sort_values(["entry_date", "symbol"]).reset_index(drop=True)


def _open_frame(
    positions: list[_Position], last_date: pd.Timestamp, close: pd.DataFrame
) -> pd.DataFrame:
    if not positions:
        return pd.DataFrame()
    rows = []
    for pos in positions:
        price = _at(close, last_date, pos.symbol)
        rows.append(
            {
                "symbol": pos.symbol,
                "signal_date": str(pd.Timestamp(pos.signal_week).date()),
                "entry_date": str(pd.Timestamp(pos.entry_date).date()),
                "entry_price": pos.entry_price,
                "last_date": str(pd.Timestamp(last_date).date()),
                "last_price": price,
                "mark_return_pct": (price / pos.entry_price - 1.0) * 100.0,
                "weight_at_entry": pos.notional_inr,
            }
        )
    return pd.DataFrame(rows)


def _exit_mix(trades: pd.DataFrame) -> dict[str, int]:
    if trades.empty or "exit_reason" not in trades.columns:
        return {}
    return {str(k): int(v) for k, v in trades["exit_reason"].value_counts().items()}


def variant(base: BbandConfig, label: str, **changes: Any) -> BbandConfig:
    """A named copy of ``base`` with some knobs moved. Keeps the grid readable."""
    return replace(base, label=label, **changes)


__all__ = [
    "BbandConfig",
    "CellSignals",
    "WeeklyPanels",
    "build_panels",
    "build_signals",
    "simulate",
    "variant",
]
