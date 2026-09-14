"""Unified, no-lookahead backtest engine for the consolidated momentum repo.

Two execution models share one output contract:

EVENT mode
    Signals are produced from data through session ``t`` only. Entry happens no
    earlier than ``t+1``, at the trigger price (or the open if the bar gapped
    through it). Exits are stop / target / time-stop, resolved bar by bar, with
    stop-first precedence when a single daily bar spans both levels. A slot
    portfolio turns the trade list into a daily NAV.

PORTFOLIO mode
    A ranking or weighting function is evaluated at the close of each rebalance
    date ``t`` and executed at the ``t+1`` close. NAV is tracked daily and costs
    are charged on traded notional.

No-lookahead guarantees are structural: every callback receives data that has
already been sliced at the decision date (see :func:`generate_signals` and
:class:`MarketView`), and both are additionally asserted at runtime.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Final, Iterable, Sequence

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:  # keep the repo's flat-module import style working
    sys.path.insert(0, str(_HERE))

from costs import CostModel, OrderCost, build_cost_model  # noqa: E402
from data_api import OhlcvStore, Universe  # noqa: E402
from metrics_contract import (  # noqa: E402
    SUMMARY_KEYS as SHARED_SUMMARY_KEYS,
    build_summary_contract,
    performance_metrics as shared_performance_metrics,
    yearly_returns as shared_yearly_returns,
)

TRADING_DAYS: Final[int] = 252
BPS: Final[float] = 1e4
_EPS: Final[float] = 1e-12

SIGNAL_COLUMNS: Final[tuple[str, ...]] = (
    "signal_date",
    "symbol",
    "trigger",
    "stop",
    "score",
    "reason",
)
TRADE_COLUMNS: Final[tuple[str, ...]] = (
    "symbol",
    "strategy",
    "signal_date",
    "entry_date",
    "entry_price",
    "exit_date",
    "exit_price",
    "exit_reason",
    "net_return_pct",
    "net_r",
)
EQUITY_COLUMNS: Final[tuple[str, ...]] = ("date", "nav", "nav_gross")
SUMMARY_KEYS: Final[tuple[str, ...]] = SHARED_SUMMARY_KEYS
DEFAULT_CAPITAL: Final[float] = 1_000_000.0
REBALANCE_CADENCES: Final[tuple[str, ...]] = ("weekly", "monthly", "quarterly")


# --------------------------------------------------------------------------- #
# signals
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Signal:
    """One entry candidate, produced from data through ``signal_date``."""

    symbol: str
    signal_date: pd.Timestamp
    trigger: float
    stop: float
    score: float = 0.0
    reason: str = ""

    def __post_init__(self) -> None:
        if not np.isfinite(self.trigger) or self.trigger <= 0.0:
            raise ValueError(f"{self.symbol}: trigger must be finite and positive")
        if not np.isfinite(self.stop) or self.stop <= 0.0:
            raise ValueError(f"{self.symbol}: stop must be finite and positive")
        if self.stop >= self.trigger:
            raise ValueError(f"{self.symbol}: stop must sit below trigger")

    def as_row(self) -> dict[str, object]:
        return {
            "signal_date": pd.Timestamp(self.signal_date),
            "symbol": self.symbol,
            "trigger": float(self.trigger),
            "stop": float(self.stop),
            "score": float(self.score),
            "reason": self.reason,
        }


SignalFn = Callable[[str, pd.DataFrame], Signal | None]


def empty_signals() -> pd.DataFrame:
    """Zero-row signals frame with the canonical columns."""
    return pd.DataFrame({c: pd.Series(dtype="object") for c in SIGNAL_COLUMNS})


def normalize_signals(signals: pd.DataFrame) -> pd.DataFrame:
    """Validate and coerce an externally supplied signals frame."""
    required = {"signal_date", "symbol", "trigger", "stop"}
    missing = required - set(signals.columns)
    if missing:
        raise ValueError(f"signals frame missing columns: {sorted(missing)}")
    out = signals.copy()
    out["signal_date"] = pd.to_datetime(out["signal_date"], errors="coerce").dt.normalize()
    out["symbol"] = out["symbol"].fillna("").astype(str).str.strip()
    for col in ("trigger", "stop"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    if "score" not in out.columns:
        out["score"] = 0.0
    out["score"] = pd.to_numeric(out["score"], errors="coerce").fillna(0.0)
    if "reason" not in out.columns:
        out["reason"] = ""
    out["reason"] = out["reason"].fillna("").astype(str)
    trigger = out["trigger"].to_numpy(dtype=float)
    stop = out["stop"].to_numpy(dtype=float)
    bad = (
        out["signal_date"].isna()
        | out["symbol"].eq("")
        | ~np.isfinite(trigger)
        | ~np.isfinite(stop)
        | (out["trigger"] <= 0.0)
        | (out["stop"] <= 0.0)
        | (out["stop"] >= out["trigger"])
    )
    out = out.loc[~bad]
    ordered = [*SIGNAL_COLUMNS, *[c for c in out.columns if c not in SIGNAL_COLUMNS]]
    return out.loc[:, ordered].sort_values(["signal_date", "score"], ascending=[True, False]).reset_index(drop=True)


def generate_signals(
    store: OhlcvStore,
    signal_fn: SignalFn,
    sessions: pd.DatetimeIndex,
    symbols: Sequence[str] | None = None,
    min_history: int = 1,
    universe: Universe | None = None,
    dedupe_consecutive: bool = False,
) -> pd.DataFrame:
    """Run ``signal_fn`` over every (symbol, session) pair without lookahead.

    ``signal_fn`` receives the symbol and its history sliced to rows up to and
    including the decision date. The slice is asserted, so a callback cannot
    reach into the future even by accident.

    ``dedupe_consecutive`` keeps only the first date of each run of consecutive
    sessions on which a symbol signalled.
    """
    if min_history < 1:
        raise ValueError("min_history must be >= 1")
    sessions = pd.DatetimeIndex(sessions)
    names = list(symbols) if symbols is not None else store.symbols
    eligible = universe.eligible_panel.reindex(sessions) if universe is not None else None
    rows: list[dict[str, object]] = []

    for symbol in names:
        if symbol not in store:
            continue
        frame = store.frame(symbol)
        positions = {ts: i for i, ts in enumerate(frame.index)}
        if eligible is not None and symbol in eligible.columns:
            flags = eligible[symbol].fillna(False).to_numpy(dtype=bool)
        elif eligible is not None:
            continue
        else:
            flags = np.ones(len(sessions), dtype=bool)
        prev_fired = False
        for i, date in enumerate(sessions):
            if not flags[i]:
                prev_fired = False
                continue
            pos = positions.get(date)
            if pos is None or pos + 1 < min_history:
                prev_fired = False
                continue
            hist = frame.iloc[: pos + 1]
            assert hist.index[-1] == date, "history slice leaked a future bar"
            signal = signal_fn(symbol, hist)
            fired = signal is not None
            if fired and not (dedupe_consecutive and prev_fired):
                assert signal is not None  # narrowed by `fired`
                if signal.signal_date != date:
                    raise ValueError(
                        f"{symbol}: signal_fn returned signal_date {signal.signal_date} "
                        f"for decision date {date}"
                    )
                rows.append(signal.as_row())
            prev_fired = fired

    if not rows:
        return empty_signals()
    return normalize_signals(pd.DataFrame(rows))


# --------------------------------------------------------------------------- #
# event mode
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class EventConfig:
    """Execution and sizing rules for event-driven replay."""

    strategy: str = "event"
    entry_valid_days: int = 2
    # ``None`` disables the synthetic deadline/target.  Event strategies whose
    # source rule is an open-ended moving exit (for example Weinstein Stage 2)
    # should not be forced through an invented fixed horizon or profit target.
    max_hold_days: int | None = 20
    target_r: float | None = 2.0
    max_stop_pct: float = 0.08
    no_chase_pct: float = 0.04
    cost_model: str = "groww"
    cost_bps: float = 10.0
    capital: float = DEFAULT_CAPITAL
    slippage_bps: float = 5.0
    max_participation_pct: float = 0.0
    impact_coefficient_bps: float = 0.0
    impact_cap_bps: float = 0.0
    adv_window: int = 20
    slots: int = 10
    sizing: str = "equal"
    risk_per_trade_pct: float = 1.0
    max_weight: float = 0.0
    max_positions_per_symbol: int = 1
    # Fully back-adjusted prices are the canonical research input.  Historical
    # whole-share quantities on that scale depend on corporate actions that had
    # not happened yet, so analytical fractional execution is the safe default.
    fractional_shares: bool = True
    max_stale_sessions: int = 5
    stale_recovery_pct: float = 0.0
    # Optional close-confirmed moving exit.  A breach at session t's close is
    # executable no earlier than session t+1, so the engine fills the next
    # available open.  Zero disables the rule.
    close_below_sma_window: int = 0
    close_below_sma_min_periods: int = 0

    def __post_init__(self) -> None:
        if self.entry_valid_days < 1:
            raise ValueError("entry_valid_days must be >= 1")
        if self.max_hold_days is not None and self.max_hold_days < 1:
            raise ValueError("max_hold_days must be >= 1")
        if self.target_r is not None and self.target_r <= 0.0:
            raise ValueError("target_r must be > 0")
        if not 0.0 < self.max_stop_pct < 1.0:
            raise ValueError("max_stop_pct must be in (0, 1)")
        if self.no_chase_pct < 0.0:
            raise ValueError("no_chase_pct must be >= 0")
        if self.cost_bps < 0.0 or self.slippage_bps < 0.0:
            raise ValueError("cost_bps and slippage_bps must be >= 0")
        if not 0.0 <= self.max_participation_pct <= 100.0:
            raise ValueError("max_participation_pct must be in [0, 100]")
        if self.impact_coefficient_bps < 0.0 or self.impact_cap_bps < 0.0:
            raise ValueError("impact_coefficient_bps and impact_cap_bps must be >= 0")
        if self.adv_window < 1:
            raise ValueError("adv_window must be >= 1")
        if self.capital <= 0.0:
            raise ValueError("capital must be > 0")
        build_cost_model(self.cost_model, self.cost_bps)  # validates the name early
        if self.slots < 1:
            raise ValueError("slots must be >= 1")
        if self.sizing not in ("equal", "risk"):
            raise ValueError("sizing must be 'equal' or 'risk'")
        if self.risk_per_trade_pct <= 0.0:
            raise ValueError("risk_per_trade_pct must be > 0")
        if self.max_weight < 0.0 or self.max_weight > 1.0:
            raise ValueError("max_weight must be in [0, 1]")
        if self.max_positions_per_symbol < 1:
            raise ValueError("max_positions_per_symbol must be >= 1")
        if not self.fractional_shares:
            raise ValueError(
                "whole-share execution is invalid on fully back-adjusted prices: "
                "future splits/bonuses change historical share quantities. Use "
                "fractional_shares=True for analytical backtests. Raw point-in-time "
                "execution prices and a corporate-action quantity ledger are not "
                "yet plumbed into this engine, so there is no whole-share override."
            )
        if self.max_stale_sessions < 0:
            raise ValueError("max_stale_sessions must be >= 0")
        if not 0.0 <= self.stale_recovery_pct <= 1.0:
            raise ValueError("stale_recovery_pct must be in [0, 1]")
        if self.close_below_sma_window < 0:
            raise ValueError("close_below_sma_window must be >= 0")
        if self.close_below_sma_window == 0:
            if self.close_below_sma_min_periods != 0:
                raise ValueError(
                    "close_below_sma_min_periods must be 0 when the SMA exit is disabled"
                )
        elif not 1 <= self.close_below_sma_min_periods <= self.close_below_sma_window:
            raise ValueError(
                "close_below_sma_min_periods must be in [1, close_below_sma_window]"
            )
        if self.sizing == "risk":
            # The effective stop is floored at max_stop_pct, so the risk fraction
            # can never exceed it and the implied weight can never fall below
            # risk_per_trade / max_stop_pct. If that floor already exceeds the
            # cap, every trade is capped and risk sizing silently degenerates to
            # equal sizing - refuse rather than pretend the knob does something.
            floor_weight = (self.risk_per_trade_pct / 100.0) / self.max_stop_pct
            if floor_weight >= self.weight_cap:
                raise ValueError(
                    f"sizing='risk' is inert for this configuration: the smallest "
                    f"weight it can produce is {floor_weight:.4f} "
                    f"(risk_per_trade_pct/max_stop_pct) but the cap is "
                    f"{self.weight_cap:.4f}, so every trade would be capped and "
                    f"the result would equal sizing='equal'. Lower "
                    f"risk_per_trade_pct below "
                    f"{100.0 * self.weight_cap * self.max_stop_pct:.3g}, raise "
                    f"max_weight/slots, or use sizing='equal'."
                )

    @property
    def weight_cap(self) -> float:
        return self.max_weight if self.max_weight > 0.0 else 1.0 / self.slots


@dataclass(frozen=True)
class EventConfigPeriod:
    """One date-effective EVENT configuration in a continuous replay.

    The configuration is selected on ``signal_date``.  Once a signal becomes a
    position, its entry, exit and sizing rules remain attached to that position;
    crossing into a later period never resets or retroactively changes it.
    """

    start: pd.Timestamp | str
    end: pd.Timestamp | str
    config: EventConfig

    def __post_init__(self) -> None:
        start = pd.Timestamp(self.start).normalize()
        end = pd.Timestamp(self.end).normalize()
        if start > end:
            raise ValueError(f"event config period starts after it ends: {start} > {end}")
        object.__setattr__(self, "start", start)
        object.__setattr__(self, "end", end)


def _normalise_event_config_schedule(
    cfg: EventConfig,
    schedule: Sequence[EventConfigPeriod] | None,
    sessions: pd.DatetimeIndex,
) -> list[EventConfigPeriod]:
    """Validate exact, non-overlapping coverage for a continuous EVENT run."""
    if schedule is None:
        return [EventConfigPeriod(sessions[0], sessions[-1], cfg)]
    periods = sorted(list(schedule), key=lambda item: pd.Timestamp(item.start))
    if not periods:
        raise ValueError("event config schedule must not be empty")

    # A continuous book has one capital and friction ledger.  Strategy rules may
    # change by fold, but changing these ledger units mid-run is undefined.
    invariant = (
        "cost_model", "cost_bps", "capital", "slippage_bps",
        "max_participation_pct", "impact_coefficient_bps", "impact_cap_bps",
        "adv_window",
    )
    for period in periods:
        for name in invariant:
            if getattr(period.config, name) != getattr(cfg, name):
                raise ValueError(
                    f"event config schedule changes invariant {name!r}: "
                    f"{getattr(period.config, name)!r} != {getattr(cfg, name)!r}"
                )

    for left, right in zip(periods, periods[1:]):
        if pd.Timestamp(right.start) <= pd.Timestamp(left.end):
            raise ValueError("event config schedule periods overlap")
    for session in sessions:
        matches = [p for p in periods if p.start <= session <= p.end]
        if len(matches) != 1:
            raise ValueError(
                "event config schedule must cover every run session exactly once; "
                f"{session.date()} has {len(matches)} matches"
            )
    return periods


def _event_config_on(
    periods: Sequence[EventConfigPeriod], date: pd.Timestamp
) -> EventConfig:
    matches = [period.config for period in periods if period.start <= date <= period.end]
    if len(matches) != 1:
        raise RuntimeError(f"no unique event configuration covers {date.date()}")
    return matches[0]


def _plan_entry(
    frame: pd.DataFrame,
    signal: pd.Series,
    cfg: EventConfig,
    sessions: pd.DatetimeIndex | None = None,
) -> dict[str, object] | None:
    """Resolve the fill for one signal, or None if it never triggered."""
    signal_date = pd.Timestamp(signal["signal_date"])
    if signal_date not in frame.index:
        return None
    signal_close = float(frame.at[signal_date, "close"])
    trigger = float(signal["trigger"])
    if sessions is None:
        future_dates = pd.DatetimeIndex(frame.index[frame.index > signal_date]).sort_values()
    else:
        future_dates = pd.DatetimeIndex(sessions[sessions > signal_date])
    future_dates = future_dates[: cfg.entry_valid_days]
    if len(future_dates) == 0:
        return None
    # Reindex rather than taking the next symbol rows: a suspension/missing bar
    # consumes an order-validity session just like it does in live trading.
    future = frame.reindex(future_dates)
    entry_date: pd.Timestamp | None = None
    raw_entry = np.nan
    if signal_close >= trigger:
        # The breakout was already confirmed by the signal close, so the plan is
        # simply "buy the next open". Scanning further bars would be a second
        # bite at a setup that has already been priced in.
        first = future.iloc[0]
        if not np.isfinite(float(first.get("open", np.nan))):
            return None
        entry_date = pd.Timestamp(future.index[0])
        raw_entry = float(first["open"])
        entry_mode = "next_open_after_close_breakout"
    else:
        # A resting order at the trigger: scan up to entry_valid_days sessions
        # for one whose high actually reaches it.
        entry_mode = "next_session_trigger"
        for ts, bar in future.iterrows():
            if not np.isfinite(float(bar.get("high", np.nan))):
                continue
            if float(bar["high"]) >= trigger:
                entry_date = pd.Timestamp(ts)
                raw_entry = max(float(bar["open"]), trigger)
                break
    if entry_date is None or not np.isfinite(raw_entry):
        return None
    # "No chase" is measured against the price we expected to pay: the signal
    # close for an already-confirmed breakout, the trigger for a resting order.
    # Measuring both against the trigger would reject on breakout SIZE rather
    # than on how far the fill gapped away from us.
    reference = max(signal_close, trigger)
    if cfg.no_chase_pct > 0.0 and raw_entry > reference * (1.0 + cfg.no_chase_pct):
        return None
    entry_price = raw_entry * (1.0 + cfg.slippage_bps / BPS)
    raw_stop = float(signal["stop"])
    stop = max(raw_stop, entry_price * (1.0 - cfg.max_stop_pct))
    if stop >= entry_price:
        return None
    risk = entry_price - stop
    return {
        "symbol": str(signal["symbol"]),
        "signal_date": signal_date,
        "score": float(signal.get("score", 0.0)),
        "entry_date": entry_date,
        "entry_mode": entry_mode,
        "entry_price": entry_price,
        "raw_entry_price": raw_entry,
        "stop": stop,
        "raw_stop": raw_stop,
        "target": (
            entry_price + cfg.target_r * risk
            if cfg.target_r is not None
            else np.nan
        ),
        "risk_per_share": risk,
    }


def _resolve_exit(
    frame: pd.DataFrame,
    plan: dict[str, object],
    cfg: EventConfig,
    sessions: pd.DatetimeIndex | None = None,
    forced_exit_date: pd.Timestamp | None = None,
) -> dict[str, object]:
    """Walk bars forward from the entry date and close the trade.

    Precedence on a single daily bar is stop-first: when the bar's range spans
    both the stop and the target, the pessimistic outcome is booked.

    Intrabar order is unknowable from daily bars, so two conventions apply. A gap
    through a level fills at that bar's open — but only from the second bar on,
    because the entry bar's open printed before our own fill and booking it would
    mean exiting at a price the trade never had access to. On the entry bar the
    level itself is booked instead. ``mfe_pct``/``mae_pct`` still measure the
    entry bar's full range, so on that bar they can flatter or overstate what was
    reachable after the fill.
    """
    entry_date = pd.Timestamp(plan["entry_date"])
    if sessions is None:
        holding_dates = pd.DatetimeIndex(frame.index[frame.index >= entry_date]).sort_values()
    else:
        holding_dates = pd.DatetimeIndex(sessions[sessions >= entry_date])
    if len(holding_dates) == 0:
        raise ValueError(f"{plan['symbol']}: no bars at or after entry date {entry_date}")
    bars = frame.reindex(holding_dates)
    if bars.iloc[0].isna().all():
        raise ValueError(f"{plan['symbol']}: no entry bar on {entry_date}")
    stop = float(plan["stop"])
    target = float(plan["target"])
    moving_sma = None
    if cfg.close_below_sma_window:
        # Compute on the symbol's history, not merely on the requested replay
        # window.  The rolling value at every decision close therefore uses
        # only observations available through that close while retaining the
        # strategy's warm-up history.
        moving_sma = (
            pd.to_numeric(frame["close"], errors="coerce")
            .rolling(
                cfg.close_below_sma_window,
                min_periods=cfg.close_below_sma_min_periods,
            )
            .mean()
            .reindex(holding_dates)
        )
    exit_date = pd.Timestamp(holding_dates[-1])
    valid_close = pd.to_numeric(bars["close"], errors="coerce").dropna()
    raw_exit = float(valid_close.iloc[-1])
    reason = "period_end"
    exit_phase = "close"
    exit_executed = bool(np.isfinite(float(bars.iloc[-1].get("close", np.nan))))
    highest = -np.inf
    lowest = np.inf
    stale_sessions = 0
    max_stale_seen = 0
    moving_exit_pending = False
    forced_exit_pending = False
    for position, (ts, bar) in enumerate(bars.iterrows()):
        if not np.isfinite(float(bar.get("close", np.nan))):
            stale_sessions += 1
            max_stale_seen = max(max_stale_seen, stale_sessions)
            if stale_sessions > cfg.max_stale_sessions:
                exit_date = pd.Timestamp(ts)
                raw_exit = raw_exit * cfg.stale_recovery_pct
                reason = "stale_writeoff"
                exit_phase = "close"
                exit_executed = False
                break
            continue
        stale_sessions = 0
        high, low, open_ = float(bar["high"]), float(bar["low"]), float(bar["open"])
        # A CA-risk event is known after its event-session close.  The earliest
        # causal liquidation is the next executable open.  If that session has
        # no bar the order remains pending; it never fills at a stale quote.
        if forced_exit_pending or (
            forced_exit_date is not None and pd.Timestamp(ts) >= forced_exit_date
        ):
            forced_exit_pending = True
            if np.isfinite(open_) and open_ > 0.0:
                exit_date, raw_exit, reason = pd.Timestamp(ts), open_, "ca_risk_exit"
                exit_phase, exit_executed = "open", True
                break
            continue
        # A close-derived rule can only become an order after that close.  Fill
        # it at the next executable open; never sell at the close that revealed
        # the breach.  Missing sessions keep the order pending rather than
        # manufacturing a fill from a stale quote.
        if moving_exit_pending:
            if not np.isfinite(open_) or open_ <= 0.0:
                raise ValueError(
                    f"{plan['symbol']}: moving-exit session {pd.Timestamp(ts).date()} "
                    "has no valid open"
                )
            exit_date, raw_exit, reason = pd.Timestamp(ts), open_, "close_below_sma"
            exit_phase, exit_executed = "open", True
            break
        raw_exit = float(bar["close"])
        highest = max(highest, high)
        lowest = min(lowest, low)
        # On the entry bar the open printed before our fill (entry is at the open
        # only in the close-breakout branch, and at max(open, trigger) in the
        # trigger branch), so the open is not a price we could have exited at.
        # Book the level itself. From the second bar on, the open happens while
        # we are already holding, so a gap through a level fills at that open.
        on_entry_bar = position == 0
        # Once already holding, the open is chronologically prior to the day's
        # range. A target gap therefore cannot be overwritten by a later low.
        if not on_entry_bar and open_ <= stop:
            fill = open_
            exit_date, raw_exit, reason = pd.Timestamp(ts), fill, "stop"
            exit_phase, exit_executed = "open", True
            break
        if np.isfinite(target) and not on_entry_bar and open_ >= target:
            fill = open_
            exit_date, raw_exit, reason = pd.Timestamp(ts), fill, "target"
            exit_phase, exit_executed = "open", True
            break
        if low <= stop:
            exit_date, raw_exit, reason = pd.Timestamp(ts), stop, "stop"
            exit_phase, exit_executed = "intraday", True
            break
        if np.isfinite(target) and high >= target:
            exit_date, raw_exit, reason = pd.Timestamp(ts), target, "target"
            exit_phase, exit_executed = "intraday", True
            break
        # max_hold_days is a market-session deadline, not permission to sell at
        # a prior stale quote.  If the deadline's bar is absent, the position
        # remains frozen until the next real bar (or the explicit stale recovery
        # policy above).  On that first executable bar, levels at the open/range
        # retain chronological precedence over the time-stop close.
        if cfg.max_hold_days is not None and position + 1 >= cfg.max_hold_days:
            exit_date, raw_exit, reason = pd.Timestamp(ts), float(bar["close"]), "time_stop"
            exit_phase, exit_executed = "close", True
            break
        if moving_sma is not None:
            sma = float(moving_sma.loc[ts])
            moving_exit_pending = bool(np.isfinite(sma) and raw_exit < sma)
    exit_price = (
        raw_exit * (1.0 - cfg.slippage_bps / BPS)
        if exit_executed and raw_exit > 0.0
        else raw_exit
    )
    entry_price = float(plan["entry_price"])
    gross = exit_price / entry_price - 1.0
    held = bars.loc[:exit_date]
    return {
        **plan,
        "exit_date": exit_date,
        "exit_price": exit_price,
        "raw_exit_price": raw_exit,
        "exit_reason": reason,
        "exit_phase": exit_phase,
        "exit_executed": exit_executed,
        "max_stale_sessions_seen": max_stale_seen,
        "hold_sessions": int(len(held)),
        "gross_return_pct": gross * 100.0,
        "mfe_pct": (highest / entry_price - 1.0) * 100.0,
        "mae_pct": (lowest / entry_price - 1.0) * 100.0,
    }


def _cost_adjusted_returns(
    row: dict[str, object], order_value_inr: float, model: CostModel
) -> dict[str, object]:
    """Attach net-of-cost figures to a resolved trade at a known order size.

    Rupee-denominated charges (capped brokerage, flat DP fee) mean the cost of a
    trade is only knowable once its order value is, so this is applied after
    sizing rather than inside the exit resolver.
    """
    entry_price = float(row["entry_price"])
    exit_price = float(row["exit_price"])
    risk = float(row["risk_per_share"])
    if order_value_inr <= 0.0:
        raise ValueError("order_value_inr must be > 0 to charge costs")
    sell_value_inr = order_value_inr * exit_price / entry_price
    buy_cost = model.order_cost(order_value_inr, "buy").total
    sell_cost = (
        model.order_cost(max(sell_value_inr, 0.0), "sell").total
        if bool(row.get("exit_executed", True))
        else 0.0
    )
    cost_inr = buy_cost + sell_cost
    cost_frac = cost_inr / order_value_inr
    gross = exit_price / entry_price - 1.0
    return {
        **row,
        "order_value_inr": order_value_inr,
        "cost_inr": cost_inr,
        "net_pnl_inr": sell_value_inr - order_value_inr - cost_inr,
        "cost_pct_of_order": cost_frac * 100.0,
        "net_return_pct": (gross - cost_frac) * 100.0,
        "net_r": (exit_price - entry_price) / risk - cost_frac * entry_price / risk,
    }


@dataclass
class _SlotBooks:
    """Parallel net-of-friction and gross books from one set of decisions."""

    nav: pd.Series
    nav_gross: pd.Series
    exposure: pd.Series
    taken: list[dict[str, object]]
    costs: OrderCost
    slippage_inr: float
    skipped_no_slot: int = 0
    skipped_symbol_cap: int = 0
    skipped_no_cash: int = 0
    market_impact_inr: float = 0.0
    max_realized_participation_pct: float = 0.0
    capacity_rejected_entries: int = 0
    capacity_rejected_exits: int = 0


def _affordable_buy_notional(
    desired_inr: float,
    cash_inr: float,
    price: float,
    model: CostModel,
    fractional_shares: bool,
) -> tuple[float, float, OrderCost]:
    """Largest affordable buy notional, quantity and fee.

    Whole-share execution is available only with a raw point-in-time price
    ledger. Canonical adjusted-history research uses fractional quantities.
    """
    desired = max(min(float(desired_inr), float(cash_inr)), 0.0)
    if desired <= 0.0 or cash_inr <= 0.0 or not np.isfinite(price) or price <= 0.0:
        return 0.0, 0.0, OrderCost.zero()
    if fractional_shares:
        lo, hi = 0.0, desired
        for _ in range(60):
            mid = (lo + hi) / 2.0
            fee = model.order_cost(mid, "buy")
            if mid + fee.total <= cash_inr:
                lo = mid
            else:
                hi = mid
        fee = model.order_cost(lo, "buy")
        return lo, lo / price, fee

    desired_shares = int(np.floor(desired / price + 1e-12))
    lo, hi = 0, desired_shares
    while lo < hi:
        mid = (lo + hi + 1) // 2
        value = mid * price
        if value + model.order_cost(value, "buy").total <= cash_inr + 1e-9:
            lo = mid
        else:
            hi = mid - 1
    value = float(lo) * price
    return value, float(lo), model.order_cost(value, "buy")


def _affordable_portfolio_buy(
    desired_shares: float,
    cash_inr: float,
    price: float,
    model: CostModel,
    slip_rate: float,
    fractional_shares: bool,
    adv_inr: float = float("inf"),
    impact_coefficient_bps: float = 0.0,
    impact_cap_bps: float = 0.0,
) -> tuple[float, float, OrderCost]:
    """Affordable shares/value/fee including buy-side slippage and impact."""
    if desired_shares <= 0.0 or cash_inr <= 0.0:
        return 0.0, 0.0, OrderCost.zero()
    if fractional_shares:
        lo, hi = 0.0, float(desired_shares)
        for _ in range(60):
            mid = (lo + hi) / 2.0
            value = mid * price
            fee = model.order_cost(value, "buy")
            impact_bps = _market_impact_bps(
                value, adv_inr, impact_coefficient_bps, impact_cap_bps
            )
            all_slip_rate = slip_rate + impact_bps / BPS
            if np.isfinite(all_slip_rate) and value * (1.0 + all_slip_rate) + fee.total <= cash_inr:
                lo = mid
            else:
                hi = mid
        value = lo * price
        return lo, value, model.order_cost(value, "buy")
    desired = int(np.floor(desired_shares + 1e-12))
    lo, hi = 0, desired
    while lo < hi:
        mid = (lo + hi + 1) // 2
        value = mid * price
        impact_bps = _market_impact_bps(
            value, adv_inr, impact_coefficient_bps, impact_cap_bps
        )
        all_slip_rate = slip_rate + impact_bps / BPS
        if (
            np.isfinite(all_slip_rate)
            and value * (1.0 + all_slip_rate) + model.order_cost(value, "buy").total
            <= cash_inr + 1e-9
        ):
            lo = mid
        else:
            hi = mid - 1
    value = float(lo) * price
    return float(lo), value, model.order_cost(value, "buy")


def _simulate_slot_portfolio(
    plans: list[dict[str, object]],
    sessions: pd.DatetimeIndex,
    close: pd.DataFrame,
    cfg: EventConfig,
    model: CostModel,
    adv_inr: pd.DataFrame | None = None,
) -> _SlotBooks:
    """Turn candidate trades into a daily NAV using a fixed number of slots.

    Only exits known at the open settle before entries. Intraday and close exits
    settle afterwards, so future close proceeds cannot fund an earlier fill.
    Cash earns nothing.

    Two books run off the same decisions: the net book pays itemised costs and
    trades at slipped fills, the gross book pays nothing and trades at the raw
    fills. Their difference is the friction drag. Order values are
    ``fraction x capital`` because NAV is normalised to 1.0 at the start, so a
    rupee-denominated charge needs the capital base to be meaningful.
    """
    by_entry: dict[pd.Timestamp, list[dict[str, object]]] = {}
    for plan in plans:
        by_entry.setdefault(pd.Timestamp(plan["entry_date"]), []).append(plan)
    for bucket in by_entry.values():
        bucket.sort(key=lambda p: (-float(p["score"]), str(p["symbol"])))

    capital = cfg.capital
    cash = nav = 1.0
    cash_gross = nav_gross = 1.0
    open_positions: list[dict[str, object]] = []
    taken: list[dict[str, object]] = []
    navs: list[float] = []
    navs_gross: list[float] = []
    exposures: list[float] = []
    costs = OrderCost.zero()
    slippage_inr = 0.0
    skipped_no_slot = 0
    skipped_symbol_cap = 0
    skipped_no_cash = 0
    market_impact_inr = 0.0
    max_realized_participation_pct = 0.0
    capacity_rejected_entries = 0
    capacity_rejected_exits = 0
    capacity_enabled = (
        cfg.max_participation_pct > 0.0 or cfg.impact_coefficient_bps > 0.0
    )

    def settle_exits(
        positions: list[dict[str, object]], on: pd.Timestamp, phases: set[str] | None = None
    ) -> tuple[list[dict[str, object]], float, float, OrderCost, float]:
        """Close every position due on or before ``on``; return freed cash."""
        still_open: list[dict[str, object]] = []
        freed = 0.0
        freed_gross = 0.0
        charged = OrderCost.zero()
        slipped = 0.0
        for pos in positions:
            exit_date = pd.Timestamp(pos["exit_date"])
            phase = str(pos.get("exit_phase", "close"))
            due = exit_date < on or (exit_date == on and (phases is None or phase in phases))
            if not due:
                still_open.append(pos)
                continue
            qty = float(pos["qty"])
            exit_price = float(pos["exit_price"])
            raw_exit = float(pos["raw_exit_price"])
            proceeds = qty * exit_price
            executed = bool(pos.get("exit_executed", True))
            is_recovery = str(pos.get("exit_reason", "")) == "stale_writeoff"
            if not executed and not is_recovery:
                # An end-of-window mark is not a sale. Keep the asset in the
                # book; its last available price may mark NAV, but it cannot
                # free a slot or cash without an executable quote.
                still_open.append(pos)
                continue
            cost = model.order_cost(max(proceeds * capital, 0.0), "sell") if executed else OrderCost.zero()
            charged = charged + cost
            exit_impact = float(pos.pop("_exit_impact_inr", 0.0))
            freed += proceeds - (cost.total + exit_impact) / capital
            freed_gross += float(pos["qty_gross"]) * raw_exit
            if executed:
                slipped += qty * (raw_exit - exit_price) * capital
        return still_open, freed, freed_gross, charged, slipped

    def settle(on: pd.Timestamp, phases: set[str] | None = None) -> None:
        nonlocal open_positions, cash, cash_gross, costs, slippage_inr
        nonlocal market_impact_inr, max_realized_participation_pct
        nonlocal capacity_rejected_exits
        if capacity_enabled:
            for pos in open_positions:
                exit_date = pd.Timestamp(pos["exit_date"])
                phase = str(pos.get("exit_phase", "close"))
                due = exit_date < on or (
                    exit_date == on and (phases is None or phase in phases)
                )
                if not due or not bool(pos.get("exit_executed", True)):
                    continue
                entity = str(pos.get("entity_id", pos["symbol"]))
                value = float(pos["qty"]) * float(pos["raw_exit_price"]) * capital
                current_adv = (
                    float(adv_inr.at[on, entity])
                    if adv_inr is not None and entity in adv_inr.columns and on in adv_inr.index
                    else np.nan
                )
                limit = _capacity_order_limit_inr(current_adv, cfg.max_participation_pct)
                if cfg.max_participation_pct > 0.0 and value > limit + 1e-7:
                    capacity_rejected_exits += 1
                    raise ValueError(
                        f"{pos['symbol']}: event exit value INR {value:.2f} exceeds "
                        f"{cfg.max_participation_pct:g}% of prior {cfg.adv_window}-session "
                        "ADV; multi-session stop fills are not invented"
                    )
                impact_bps = _market_impact_bps(
                    value, current_adv, cfg.impact_coefficient_bps, cfg.impact_cap_bps
                )
                if not np.isfinite(impact_bps):
                    capacity_rejected_exits += 1
                    raise ValueError(f"{pos['symbol']}: event exit has unavailable trailing ADV")
                impact = value * impact_bps / BPS
                pos["_exit_impact_inr"] = impact
                market_impact_inr += impact
                slippage_inr += impact
                if np.isfinite(current_adv) and current_adv > 0.0:
                    max_realized_participation_pct = max(
                        max_realized_participation_pct, value / current_adv * 100.0
                    )
        open_positions, freed, freed_gross, charged, slipped = settle_exits(
            open_positions, on, phases
        )
        cash += freed
        cash_gross += freed_gross
        costs = costs + charged
        slippage_inr += slipped

    for date in sessions:
        prices = close.loc[date] if date in close.index else pd.Series(dtype=float)
        nav_prev, nav_gross_prev = nav, nav_gross

        settle(date, {"open"})

        for plan in by_entry.get(date, []):
            plan_cfg = plan.get("_event_cfg", cfg)
            if not isinstance(plan_cfg, EventConfig):
                raise TypeError("candidate plan carries an invalid event configuration")
            if len(open_positions) >= plan_cfg.slots:
                skipped_no_slot += 1
                continue
            symbol = str(plan["symbol"])
            entity = str(plan.get("entity_id", symbol))
            held_in_entity = sum(
                1
                for position in open_positions
                if str(position.get("entity_id", position["symbol"])) == entity
            )
            if held_in_entity >= plan_cfg.max_positions_per_symbol:
                skipped_symbol_cap += 1
                continue
            entry_price = float(plan["entry_price"])
            if plan_cfg.sizing == "risk":
                # Sized on the risk actually taken, i.e. against the effective
                # (floored) stop rather than the signal's raw stop - that is the
                # money at risk if the stop fills.
                risk_frac = float(plan["risk_per_share"]) / entry_price
                weight = (plan_cfg.risk_per_trade_pct / 100.0) / max(risk_frac, 1e-9)
            else:
                weight = 1.0 / plan_cfg.slots
            weight = min(weight, plan_cfg.weight_cap)
            desired_inr = min(weight * nav_prev, cash) * capital
            entity = str(plan.get("entity_id", plan["symbol"]))
            current_adv = (
                float(adv_inr.at[date, entity])
                if adv_inr is not None and entity in adv_inr.columns and date in adv_inr.index
                else np.nan
            )
            if capacity_enabled:
                limit = _capacity_order_limit_inr(
                    current_adv, plan_cfg.max_participation_pct
                )
                if plan_cfg.max_participation_pct > 0.0 and desired_inr > limit:
                    capacity_rejected_entries += 1
                    continue
                if desired_inr <= _EPS or not np.isfinite(current_adv) or current_adv <= 0.0:
                    capacity_rejected_entries += 1
                    continue
            notional_inr, shares, cost = _affordable_buy_notional(
                desired_inr,
                cash * capital,
                entry_price,
                model,
                plan_cfg.fractional_shares,
            )
            notional = notional_inr / capital
            if notional <= _EPS or shares <= 0.0:
                skipped_no_cash += 1
                continue
            qty = shares / capital
            impact_bps = _market_impact_bps(
                notional_inr,
                current_adv,
                plan_cfg.impact_coefficient_bps,
                plan_cfg.impact_cap_bps,
            )
            impact = notional_inr * impact_bps / BPS
            # Re-solve affordability when impact is non-zero; the fixed-point
            # converges monotonically because impact cost grows with notional.
            if impact > 0.0 and notional_inr + cost.total + impact > cash * capital:
                scale = cash * capital / (notional_inr + cost.total + impact)
                notional_inr, shares, cost = _affordable_buy_notional(
                    desired_inr * scale,
                    cash * capital,
                    entry_price,
                    model,
                    plan_cfg.fractional_shares,
                )
                notional = notional_inr / capital
                impact_bps = _market_impact_bps(
                    notional_inr, current_adv, plan_cfg.impact_coefficient_bps,
                    plan_cfg.impact_cap_bps,
                )
                impact = notional_inr * impact_bps / BPS
            cash -= notional + (cost.total + impact) / capital
            if cash < -1e-10:
                raise RuntimeError(f"buy affordability failed: cash={cash * capital:.6f} INR")
            cash = max(cash, 0.0)
            costs = costs + cost
            market_impact_inr += impact
            slippage_inr += impact
            if np.isfinite(current_adv) and current_adv > 0.0:
                max_realized_participation_pct = max(
                    max_realized_participation_pct, notional_inr / current_adv * 100.0
                )
            raw_entry = float(plan["raw_entry_price"])
            slippage_inr += qty * (entry_price - raw_entry) * capital

            notional_gross_inr = min(weight * nav_gross_prev, cash_gross) * capital
            if capacity_enabled and plan_cfg.max_participation_pct > 0.0:
                notional_gross_inr = min(
                    notional_gross_inr,
                    _capacity_order_limit_inr(
                        current_adv, plan_cfg.max_participation_pct
                    ),
                )
            if plan_cfg.fractional_shares:
                gross_shares = notional_gross_inr / raw_entry
            else:
                gross_shares = float(np.floor(notional_gross_inr / raw_entry + 1e-12))
            notional_gross = gross_shares * raw_entry / capital
            qty_gross = gross_shares / capital
            cash_gross -= notional_gross

            open_positions.append({**plan, "qty": qty, "qty_gross": qty_gross})
            public_plan = {key: value for key, value in plan.items() if not key.startswith("_")}
            trade_row = _cost_adjusted_returns(
                    {**public_plan, "qty": qty, "weight_at_entry": notional / nav_prev},
                    notional * capital,
                    model,
            )
            exit_value = notional_inr * float(plan["exit_price"]) / entry_price
            exit_adv = (
                float(adv_inr.at[pd.Timestamp(plan["exit_date"]), entity])
                if adv_inr is not None
                and entity in adv_inr.columns
                and pd.Timestamp(plan["exit_date"]) in adv_inr.index
                else np.nan
            )
            expected_exit_impact_bps = _market_impact_bps(
                exit_value, exit_adv, plan_cfg.impact_coefficient_bps,
                plan_cfg.impact_cap_bps,
            )
            expected_exit_impact = (
                exit_value * expected_exit_impact_bps / BPS
                if np.isfinite(expected_exit_impact_bps) else 0.0
            )
            total_impact = impact + expected_exit_impact
            trade_row["market_impact_inr"] = total_impact
            trade_row["cost_inr"] = float(trade_row["cost_inr"]) + total_impact
            trade_row["net_pnl_inr"] = float(trade_row["net_pnl_inr"]) - total_impact
            trade_row["net_return_pct"] = (
                float(trade_row["net_pnl_inr"]) / notional_inr * 100.0
            )
            taken.append(trade_row)

        # A trade can stop out on its own entry bar; settle again so the slot and
        # the cash are released in the same session rather than leaking.
        settle(date)

        held_value = 0.0
        held_value_gross = 0.0
        for pos in open_positions:
            held = str(pos["symbol"])
            price = float(prices.get(held, np.nan)) if len(prices) else np.nan
            if not np.isfinite(price):
                raise ValueError(
                    f"{held}: no price on {date.date()} to mark an open position; "
                    "the close panel must be forward-filled over the session grid"
                )
            held_value += float(pos["qty"]) * price
            held_value_gross += float(pos["qty_gross"]) * price
        nav = cash + held_value
        nav_gross = cash_gross + held_value_gross
        if nav < -_EPS or nav_gross < -_EPS:
            raise ValueError(f"portfolio NAV became negative on {date.date()}")
        nav = max(nav, 0.0)
        nav_gross = max(nav_gross, 0.0)
        navs.append(nav)
        navs_gross.append(nav_gross)
        exposures.append(held_value / nav if nav > _EPS else 0.0)

    return _SlotBooks(
        nav=pd.Series(navs, index=sessions, name="nav"),
        nav_gross=pd.Series(navs_gross, index=sessions, name="nav_gross"),
        exposure=pd.Series(exposures, index=sessions, name="exposure"),
        taken=taken,
        costs=costs,
        slippage_inr=slippage_inr,
        skipped_no_slot=skipped_no_slot,
        skipped_symbol_cap=skipped_symbol_cap,
        skipped_no_cash=skipped_no_cash,
        market_impact_inr=market_impact_inr,
        max_realized_participation_pct=max_realized_participation_pct,
        capacity_rejected_entries=capacity_rejected_entries,
        capacity_rejected_exits=capacity_rejected_exits,
    )


def run_event_backtest(
    store: OhlcvStore,
    signals: pd.DataFrame,
    cfg: EventConfig = EventConfig(),
    start: pd.Timestamp | str | None = None,
    end: pd.Timestamp | str | None = None,
    universe: Universe | None = None,
    universe_label: str = "",
    *,
    config_schedule: Sequence[EventConfigPeriod] | None = None,
) -> "BacktestResult":
    """Replay signals once, optionally changing locked rules by ``signal_date``.

    ``config_schedule`` is the continuous walk-forward adapter.  Each signal is
    planned with the configuration effective on its decision date, and that
    configuration remains attached to the resulting position until it exits.
    Open positions and cash therefore survive fold boundaries unchanged.
    """
    sessions = store.sessions(start, end)
    if len(sessions) < 2:
        raise ValueError("event backtest needs at least two sessions in the window")
    window_start, window_end = sessions[0], sessions[-1]
    periods = _normalise_event_config_schedule(cfg, config_schedule, sessions)
    sig = normalize_signals(signals)
    sig = sig[(sig["signal_date"] >= window_start) & (sig["signal_date"] <= window_end)]
    if universe is not None:
        sig = universe.filter_signals(sig)
    sig = sig.reset_index(drop=True)

    truncated = store.truncate(window_end)
    forced_exit_dates = (
        universe.forced_exit_dates(sessions, truncated.identity_by_symbol)
        if universe is not None and hasattr(universe, "forced_exit_dates")
        else {}
    )
    plans: list[dict[str, object]] = []
    for _, row in sig.iterrows():
        symbol = str(row["symbol"])
        if symbol not in truncated:
            continue
        frame = truncated.frame(symbol)
        signal_cfg = _event_config_on(periods, pd.Timestamp(row["signal_date"]))
        plan = _plan_entry(frame, row, signal_cfg, sessions)
        if plan is None:
            continue
        entity_id = truncated.identity_by_symbol.get(symbol, symbol)
        forced_for_position = next(
            (
                date for date in forced_exit_dates.get(entity_id, ())
                if pd.Timestamp(plan["entry_date"]) < date
            ),
            None,
        )
        resolved = _resolve_exit(
            frame, plan, signal_cfg, sessions, forced_for_position
        )
        resolved["entity_id"] = entity_id
        resolved["_event_cfg"] = signal_cfg
        plans.append(resolved)

    close = truncated.panel("close").reindex(sessions).ffill()
    capacity_enabled = (
        cfg.max_participation_pct > 0.0 or cfg.impact_coefficient_bps > 0.0
    )
    event_adv: pd.DataFrame | None = None
    if capacity_enabled:
        calendar = truncated.calendar()
        capacity_calendar = calendar[calendar <= sessions[-1]]
        entity_close, entity_aliases = _entity_close_panel(truncated, capacity_calendar)
        entity_volume = _entity_field_panel(
            truncated, capacity_calendar, "volume", entity_aliases
        )
        event_adv = (entity_close * entity_volume).shift(1).rolling(
            cfg.adv_window, min_periods=cfg.adv_window
        ).mean().reindex(sessions)
    model = build_cost_model(cfg.cost_model, cfg.cost_bps)
    books = _simulate_slot_portfolio(
        plans, sessions, close, cfg, model, adv_inr=event_adv
    )
    detail = _event_trade_frame(books.taken, cfg.strategy)
    # Untaken candidates are costed at the nominal order size a slot would have
    # given them, so their statistics are comparable with the taken trades.
    candidates = _event_trade_frame(
        [
            _cost_adjusted_returns(
                {key: value for key, value in plan.items() if not key.startswith("_")},
                (
                    plan["_event_cfg"].weight_cap  # type: ignore[union-attr]
                    * plan["_event_cfg"].capital  # type: ignore[union-attr]
                ),
                model,
            )
            for plan in plans
        ],
        cfg.strategy,
    )
    candidate_stats: dict[str, object] = {}
    if not candidates.empty:
        pnl = pd.to_numeric(candidates["net_return_pct"], errors="coerce").dropna()
        candidate_money = pd.to_numeric(candidates.get("net_pnl_inr"), errors="coerce").dropna()
        gains = float(candidate_money[candidate_money > 0].sum())
        losses = float(-candidate_money[candidate_money < 0].sum())
        candidate_stats = {
            "candidate_win_rate_pct": float((pnl > 0).mean() * 100.0),
            "candidate_avg_net_return_pct": float(pnl.mean()),
            "candidate_avg_net_r": float(
                pd.to_numeric(candidates["net_r"], errors="coerce").dropna().mean()
            ),
            "candidate_profit_factor": gains / losses if losses > 0 else float("inf"),
        }
    return BacktestResult(
        mode="event",
        strategy=cfg.strategy,
        nav=books.nav,
        nav_gross=books.nav_gross,
        trades=detail.loc[:, list(TRADE_COLUMNS)] if not detail.empty else empty_trades(),
        trades_detail=detail,
        exposure=books.exposure,
        universe=universe_label or (universe.label if universe is not None else "full_watchlist"),
        cost_model=cfg.cost_model,
        cost_bps=cfg.cost_bps,
        capital=cfg.capital,
        slippage_bps=cfg.slippage_bps,
        costs=books.costs,
        slippage_inr=books.slippage_inr,
        rebalance_mode="event-driven",
        holding_rules={
            "max_hold_days": cfg.max_hold_days,
            "entry_valid_days": cfg.entry_valid_days,
            "target_r": cfg.target_r,
            "max_stop_pct": cfg.max_stop_pct,
            "slots": cfg.slots,
            "max_positions_per_symbol": cfg.max_positions_per_symbol,
            "sizing": cfg.sizing,
            "risk_per_trade_pct": cfg.risk_per_trade_pct,
            "max_weight": cfg.max_weight,
            "no_chase_pct": cfg.no_chase_pct,
            "fractional_shares": cfg.fractional_shares,
            "execution_price_basis": "fully_back_adjusted_analytical",
            "max_stale_sessions": cfg.max_stale_sessions,
            "stale_recovery_pct": cfg.stale_recovery_pct,
            "capacity_model_enabled": capacity_enabled,
            "max_participation_pct": cfg.max_participation_pct,
            "impact_model": (
                "square_root_adv" if cfg.impact_coefficient_bps > 0.0 else "off"
            ),
            "impact_coefficient_bps": cfg.impact_coefficient_bps,
            "impact_cap_bps": cfg.impact_cap_bps,
            "adv_window": cfg.adv_window,
            "market_impact_inr": books.market_impact_inr,
            "base_slippage_inr": books.slippage_inr - books.market_impact_inr,
            "max_realized_participation_pct": books.max_realized_participation_pct,
            "capacity_rejected_entries": books.capacity_rejected_entries,
            "capacity_rejected_exits": books.capacity_rejected_exits,
            "close_below_sma_window": cfg.close_below_sma_window,
            "close_below_sma_min_periods": cfg.close_below_sma_min_periods,
            "date_effective_schedule": [
                {
                    "start": str(pd.Timestamp(period.start).date()),
                    "end": str(pd.Timestamp(period.end).date()),
                    "strategy": period.config.strategy,
                    "entry_valid_days": period.config.entry_valid_days,
                    "max_hold_days": period.config.max_hold_days,
                    "target_r": period.config.target_r,
                    "max_stop_pct": period.config.max_stop_pct,
                    "no_chase_pct": period.config.no_chase_pct,
                    "slots": period.config.slots,
                    "sizing": period.config.sizing,
                    "risk_per_trade_pct": period.config.risk_per_trade_pct,
                    "max_weight": period.config.max_weight,
                    "max_positions_per_symbol": period.config.max_positions_per_symbol,
                    "fractional_shares": period.config.fractional_shares,
                    "execution_price_basis": "fully_back_adjusted_analytical",
                    "max_stale_sessions": period.config.max_stale_sessions,
                    "stale_recovery_pct": period.config.stale_recovery_pct,
                    "max_participation_pct": period.config.max_participation_pct,
                    "impact_coefficient_bps": period.config.impact_coefficient_bps,
                    "impact_cap_bps": period.config.impact_cap_bps,
                    "adv_window": period.config.adv_window,
                    "close_below_sma_window": period.config.close_below_sma_window,
                    "close_below_sma_min_periods": period.config.close_below_sma_min_periods,
                }
                for period in periods
            ],
        },
        start=str(window_start.date()),
        end=str(window_end.date()),
        signals=sig,
        candidates=candidates,
        config_extra={
            "n_signals": int(len(sig)),
            "n_candidate_plans": len(plans),
            "n_plans_skipped_no_slot": books.skipped_no_slot,
            "n_plans_skipped_symbol_cap": books.skipped_symbol_cap,
            "n_plans_skipped_no_cash": books.skipped_no_cash,
            "event_config_schedule_periods": len(periods),
            "capacity_model_enabled": capacity_enabled,
            "max_participation_pct": cfg.max_participation_pct,
            "impact_model": (
                "square_root_adv" if cfg.impact_coefficient_bps > 0.0 else "off"
            ),
            "impact_coefficient_bps": cfg.impact_coefficient_bps,
            "impact_cap_bps": cfg.impact_cap_bps,
            "adv_window": cfg.adv_window,
            "market_impact_inr": books.market_impact_inr,
            "base_slippage_inr": books.slippage_inr - books.market_impact_inr,
            "max_realized_participation_pct": books.max_realized_participation_pct,
            "capacity_rejected_entries": books.capacity_rejected_entries,
            "capacity_rejected_exits": books.capacity_rejected_exits,
            **candidate_stats,
        },
    )


def empty_trades() -> pd.DataFrame:
    """Zero-row trades frame with exactly the contract columns."""
    return pd.DataFrame({c: pd.Series(dtype="object") for c in TRADE_COLUMNS})


def _event_trade_frame(taken: list[dict[str, object]], strategy: str) -> pd.DataFrame:
    if not taken:
        return empty_trades()
    df = pd.DataFrame(taken)
    df["strategy"] = strategy
    for col in ("signal_date", "entry_date", "exit_date"):
        df[col] = pd.to_datetime(df[col]).dt.strftime("%Y-%m-%d")
    ordered = [*TRADE_COLUMNS, *[c for c in df.columns if c not in TRADE_COLUMNS]]
    return df.loc[:, ordered].sort_values(["entry_date", "symbol"]).reset_index(drop=True)


# --------------------------------------------------------------------------- #
# portfolio mode
# --------------------------------------------------------------------------- #
class MarketView:
    """Read-only market data truncated at ``as_of`` (inclusive).

    Handed to ranking and weighting callbacks so they cannot see the future.
    """

    def __init__(
        self,
        store: OhlcvStore,
        as_of: pd.Timestamp,
        eligible: Sequence[str],
        calendar: pd.DatetimeIndex | None = None,
        panel_cache: dict[str, pd.DataFrame] | None = None,
        current_weights: pd.Series | None = None,
    ) -> None:
        self._store = store
        self._as_of = pd.Timestamp(as_of)
        self._eligible = list(eligible)
        self._calendar = None if calendar is None else pd.DatetimeIndex(calendar)
        self._panel_cache = panel_cache if panel_cache is not None else {}
        self._current_weights = (
            pd.Series(dtype=float)
            if current_weights is None
            else pd.Series(current_weights, dtype=float).copy()
        )

    @property
    def as_of(self) -> pd.Timestamp:
        return self._as_of

    @property
    def eligible(self) -> list[str]:
        """Symbols passing the universe filter on ``as_of``."""
        return list(self._eligible)

    @property
    def current_weights(self) -> pd.Series:
        """Read-only copy of live weights at the decision close.

        This makes buffered/path-dependent and continuous walk-forward callbacks
        possible without changing the longstanding ``weight_fn(view)`` API.
        """
        return self._current_weights.copy()

    def panel(self, field: str = "close") -> pd.DataFrame:
        """Date x symbol panel on the trading calendar, truncated at ``as_of``.

        Restricting to the calendar matters: the raw panel index is the union of
        every symbol's dates, so stub sessions contributed by one or two symbols
        would otherwise shift positional lookbacks.
        """
        base = self._panel_cache.get(field)
        if base is None:
            base = self._store.panel(field)
            if self._calendar is not None:
                base = base.reindex(self._calendar)
            self._panel_cache[field] = base
        out = base.loc[: self._as_of]
        assert out.empty or out.index[-1] <= self._as_of, "panel view leaked a future bar"
        return out

    def history(self, symbol: str) -> pd.DataFrame:
        out = self._store.frame(symbol).loc[: self._as_of]
        assert out.empty or out.index[-1] <= self._as_of, "history view leaked a future bar"
        return out


RankFn = Callable[[MarketView], pd.Series]
WeightFn = Callable[[MarketView], pd.Series]


@dataclass(frozen=True)
class PortfolioConfig:
    """Rebalance cadence, breadth and costs for periodic-portfolio mode."""

    strategy: str = "portfolio"
    rebalance: str = "monthly"
    top_n: int = 15
    cost_model: str = "groww"
    cost_bps: float = 10.0
    capital: float = DEFAULT_CAPITAL
    slippage_bps: float = 5.0
    # Optional capacity stress.  Zeroes preserve the historical unlimited-fill
    # convention exactly.  When enabled, each order is capped to a percentage
    # of causal trailing average daily traded value (ADV), and square-root
    # impact is charged on top of ``slippage_bps``.
    max_participation_pct: float = 0.0
    impact_coefficient_bps: float = 0.0
    impact_cap_bps: float = 0.0
    adv_window: int = 20
    max_weight: float = 0.0
    min_names: int = 1
    # See EventConfig: canonical adjusted history must use scale-invariant
    # fractional execution until the engine is supplied a raw-price CA ledger.
    fractional_shares: bool = True
    max_stale_sessions: int = 5
    stale_recovery_pct: float = 0.0

    def __post_init__(self) -> None:
        if self.rebalance not in REBALANCE_CADENCES:
            raise ValueError(f"rebalance must be one of {REBALANCE_CADENCES}")
        if self.top_n < 1:
            raise ValueError("top_n must be >= 1")
        if self.cost_bps < 0.0 or self.slippage_bps < 0.0:
            raise ValueError("cost_bps and slippage_bps must be >= 0")
        if not 0.0 <= self.max_participation_pct <= 100.0:
            raise ValueError("max_participation_pct must be in [0, 100]")
        if self.impact_coefficient_bps < 0.0 or self.impact_cap_bps < 0.0:
            raise ValueError("impact_coefficient_bps and impact_cap_bps must be >= 0")
        if self.adv_window < 1:
            raise ValueError("adv_window must be >= 1")
        if self.capital <= 0.0:
            raise ValueError("capital must be > 0")
        build_cost_model(self.cost_model, self.cost_bps)
        if self.max_weight < 0.0 or self.max_weight > 1.0:
            raise ValueError("max_weight must be in [0, 1]")
        if self.min_names < 1:
            raise ValueError("min_names must be >= 1")
        if not self.fractional_shares:
            raise ValueError(
                "whole-share execution is invalid on fully back-adjusted prices: "
                "future splits/bonuses change historical share quantities. Use "
                "fractional_shares=True for analytical backtests. Raw point-in-time "
                "execution prices and a corporate-action quantity ledger are not "
                "yet plumbed into this engine, so there is no whole-share override."
            )
        if self.max_stale_sessions < 0:
            raise ValueError("max_stale_sessions must be >= 0")
        if not 0.0 <= self.stale_recovery_pct <= 1.0:
            raise ValueError("stale_recovery_pct must be in [0, 1]")

    @property
    def weight_cap(self) -> float:
        return self.max_weight if self.max_weight > 0.0 else 1.0 / self.top_n


def rebalance_dates(sessions: pd.DatetimeIndex, cadence: str) -> list[pd.Timestamp]:
    """Last session of each week, month or quarter within ``sessions``."""
    if cadence not in REBALANCE_CADENCES:
        raise ValueError(f"cadence must be one of {REBALANCE_CADENCES}")
    idx = pd.DatetimeIndex(sessions)
    freq = {"weekly": "W", "monthly": "M", "quarterly": "Q"}[cadence]
    grouped = pd.Series(idx, index=idx).groupby(idx.to_period(freq)).last()
    return [pd.Timestamp(ts) for ts in grouped]


def _target_from_ranks(scores: pd.Series, cfg: PortfolioConfig) -> pd.Series:
    ranked = pd.to_numeric(scores, errors="coerce").dropna().sort_values(ascending=False)
    if len(ranked) < cfg.min_names:
        return pd.Series(dtype=float)
    picked = list(ranked.index[: cfg.top_n])
    weight = min(1.0 / len(picked), cfg.weight_cap)
    return pd.Series(weight, index=picked, dtype=float)


def _validate_weights(weights: pd.Series) -> pd.Series:
    """Validate BEFORE dropping small weights.

    Filtering first would delete the negatives the long-only check exists to
    catch, and would compute gross exposure over the survivors only.
    """
    w = pd.to_numeric(weights, errors="coerce").dropna()
    if w.empty:
        return pd.Series(dtype=float)
    negatives = w[w < 0.0]
    if not negatives.empty:
        raise ValueError(
            f"weight_fn returned {len(negatives)} negative weight(s) "
            f"(e.g. {negatives.index[0]}={float(negatives.iloc[0]):.4f}); "
            "this engine is long-only"
        )
    total = float(w.abs().sum())
    if total > 1.0 + 1e-6:
        raise ValueError(f"weight_fn returned gross exposure {total:.4f} > 1")
    return w[w > _EPS]


@dataclass(frozen=True)
class _PortfolioTarget:
    """One target book keyed by stable identity, with ticker labels for reporting."""

    weights: pd.Series
    symbols: dict[str, str]
    decision_date: pd.Timestamp | None = None


def _entity_close_panel(
    store: OhlcvStore, sessions: pd.DatetimeIndex
) -> tuple[pd.DataFrame, dict[str, tuple[str, ...]]]:
    """Coalesce ticker aliases into one executable close series per entity.

    Canonical all-market aliases normally expose the same already-stitched
    history.  The coalesce also supports disjoint OLD/NEW frames, which makes
    the portfolio layer robust when a store has not duplicated the stitched
    frame under both external labels.
    """
    visible = store.panel("close").reindex(sessions)
    identities = store.identity_by_symbol
    by_identity: dict[str, list[str]] = {}
    for symbol in visible.columns:
        entity = identities.get(str(symbol), str(symbol))
        by_identity.setdefault(entity, []).append(str(symbol))

    columns: dict[str, pd.Series] = {}
    aliases: dict[str, tuple[str, ...]] = {}
    for entity, symbols in sorted(by_identity.items()):
        # Prefer the most complete alias, then fill any genuine pre/post-rename
        # gap from its siblings.  In the canonical loader overlapping values are
        # identical because every alias points at the same stitched lineage.
        ordered = sorted(
            symbols,
            key=lambda symbol: (-int(visible[symbol].notna().sum()), symbol),
        )
        columns[entity] = (
            visible[ordered[0]]
            if len(ordered) == 1
            else visible.loc[:, ordered].bfill(axis=1).iloc[:, 0]
        )
        aliases[entity] = tuple(ordered)
    panel = pd.DataFrame(columns, index=sessions, dtype=float)
    panel.columns.name = "entity_id"
    panel.index.name = "date"
    return panel, aliases


def _entity_field_panel(
    store: OhlcvStore,
    sessions: pd.DatetimeIndex,
    field: str,
    aliases_by_identity: dict[str, tuple[str, ...]],
) -> pd.DataFrame:
    """Coalesce a non-price field with the same entity aliases as close.

    The canonical adjusted tape scales volume inversely to price across share
    count actions, so ``close * volume`` remains a comparable historical traded
    value.  Alias coalescing also prevents a ticker rename from resetting ADV.
    """
    visible = store.panel(field).reindex(sessions)
    columns: dict[str, pd.Series] = {}
    for entity, aliases in aliases_by_identity.items():
        available = [symbol for symbol in aliases if symbol in visible.columns]
        if not available:
            columns[entity] = pd.Series(np.nan, index=sessions, dtype=float)
        elif len(available) == 1:
            columns[entity] = visible[available[0]]
        else:
            columns[entity] = visible.loc[:, available].bfill(axis=1).iloc[:, 0]
    panel = pd.DataFrame(columns, index=sessions, dtype=float)
    panel.columns.name = "entity_id"
    panel.index.name = "date"
    return panel


def _market_impact_bps(
    order_value_inr: float,
    adv_inr: float,
    coefficient_bps: float,
    cap_bps: float,
) -> float:
    """Square-root impact for one side of an order.

    ``coefficient_bps`` is the impact at 100% of trailing ADV.  A zero
    coefficient disables impact.  Missing/non-positive ADV returns infinity so
    an enabled stress fails closed rather than inventing liquidity.
    """
    if coefficient_bps <= 0.0 or order_value_inr <= 0.0:
        return 0.0
    if not np.isfinite(adv_inr) or adv_inr <= 0.0:
        return float("inf")
    impact = coefficient_bps * np.sqrt(order_value_inr / adv_inr)
    if cap_bps > 0.0:
        impact = min(impact, cap_bps)
    return float(impact)


def _capacity_order_limit_inr(adv_inr: float, max_participation_pct: float) -> float:
    """Maximum one-side order value under the configured ADV participation."""
    if max_participation_pct <= 0.0:
        return float("inf")
    if not np.isfinite(adv_inr) or adv_inr <= 0.0:
        return 0.0
    return float(adv_inr) * max_participation_pct / 100.0


def _canonical_portfolio_target(
    target: pd.Series,
    identity_by_symbol: dict[str, str],
) -> _PortfolioTarget:
    """Collapse an externally ticker-keyed target to one row per entity."""
    if target.empty:
        return _PortfolioTarget(pd.Series(dtype=float), {})
    rows: list[tuple[str, str, float]] = []
    for raw_symbol, raw_weight in target.items():
        symbol = str(raw_symbol)
        rows.append(
            (identity_by_symbol.get(symbol, symbol), symbol, float(raw_weight))
        )
    frame = pd.DataFrame(rows, columns=["entity_id", "symbol", "weight"])
    weights = frame.groupby("entity_id", sort=False)["weight"].sum()
    # The largest requested alias is the human-facing label. Exact ties retain
    # callback order, which is normally rank order.
    symbols = {
        str(entity): str(group.sort_values("weight", ascending=False, kind="stable").iloc[0]["symbol"])
        for entity, group in frame.groupby("entity_id", sort=False)
    }
    return _PortfolioTarget(weights.astype(float), symbols)


def _enforce_date_local_eligibility(
    target: pd.Series,
    eligible: Sequence[str],
    identity_by_symbol: dict[str, str],
    date: pd.Timestamp,
    declared_external_assets: frozenset[str] = frozenset(),
) -> None:
    """Reject a callback target outside the universe visible on ``date``.

    Ticker aliases that resolve to an eligible stable entity are accepted, so a
    rename does not manufacture an exclusion. A weight-based overlay may name
    an exact, explicitly declared external asset (for example ``GOLDBEES``).
    The declaration is label-local rather than entity-wide so it cannot turn
    into a general universe bypass. Unknown labels and genuinely ineligible
    entities fail loudly instead of being silently dropped as an unpriced
    target after the strategy has already influenced the book.
    """
    eligible_entities = {
        identity_by_symbol.get(str(symbol), str(symbol)) for symbol in eligible
    }
    outside = [
        str(symbol)
        for symbol in target.index
        if (
            str(symbol) not in declared_external_assets
            and identity_by_symbol.get(str(symbol), str(symbol)) not in eligible_entities
        )
    ]
    if outside:
        preview = ", ".join(sorted(set(outside))[:5])
        suffix = "..." if len(set(outside)) > 5 else ""
        raise ValueError(
            f"strategy target contains {len(outside)} security label(s) outside "
            f"the date-local eligible universe on {date.date()}: {preview}{suffix}"
        )


def _external_live_weights(
    weights: pd.Series,
    eligible: Sequence[str],
    identity_by_symbol: dict[str, str],
    held_symbols: dict[str, str],
) -> pd.Series:
    """Present entity-owned live holdings under today's eligible ticker alias."""
    eligible_alias: dict[str, str] = {}
    for raw_symbol in eligible:
        symbol = str(raw_symbol)
        entity = identity_by_symbol.get(symbol, symbol)
        eligible_alias.setdefault(entity, symbol)
    external: dict[str, float] = {}
    for raw_entity, raw_weight in weights.items():
        entity = str(raw_entity)
        symbol = eligible_alias.get(entity, held_symbols.get(entity, entity))
        external[symbol] = external.get(symbol, 0.0) + float(raw_weight)
    return pd.Series(external, dtype=float)


def run_portfolio_backtest(
    store: OhlcvStore,
    cfg: PortfolioConfig = PortfolioConfig(),
    start: pd.Timestamp | str | None = None,
    end: pd.Timestamp | str | None = None,
    rank_fn: RankFn | None = None,
    weight_fn: WeightFn | None = None,
    universe: Universe | None = None,
    universe_label: str = "",
    declared_external_assets: Sequence[str] = (),
) -> "BacktestResult":
    """Rank at the close of ``t``, execute at the close of ``t+1``, track NAV.

    ``declared_external_assets`` is an exact-label allow-list for intentional
    weight-based overlays that are priced in ``store`` but excluded from the
    equity universe. It is rejected for rank callbacks and never weakens the
    ordinary date-local universe check.
    """
    if (rank_fn is None) == (weight_fn is None):
        raise ValueError("pass exactly one of rank_fn or weight_fn")
    external_assets = tuple(dict.fromkeys(str(symbol) for symbol in declared_external_assets))
    if any(not symbol.strip() for symbol in external_assets):
        raise ValueError("declared external asset labels must be non-empty")
    missing_external = sorted(set(external_assets).difference(store.symbols))
    if missing_external:
        raise ValueError(
            "declared external assets are absent from the price store: "
            + ", ".join(missing_external)
        )
    if external_assets and rank_fn is not None:
        raise ValueError("declared external assets are supported only with weight_fn overlays")
    external_asset_set = frozenset(external_assets)
    sessions = store.sessions(start, end)
    if len(sessions) < 2:
        raise ValueError("portfolio backtest needs at least two sessions in the window")

    calendar = store.calendar()
    identity_by_symbol = store.identity_by_symbol
    forced_exit_dates = (
        universe.forced_exit_dates(sessions, identity_by_symbol)
        if universe is not None and hasattr(universe, "forced_exit_dates")
        else {}
    )
    raw_close, aliases_by_identity = _entity_close_panel(store, sessions)
    capacity_enabled = (
        cfg.max_participation_pct > 0.0 or cfg.impact_coefficient_bps > 0.0
    )
    adv_inr: pd.DataFrame | None = None
    if capacity_enabled:
        # Use the store's pre-run history as causal warm-up. Restricting this to
        # ``sessions`` would manufacture an untradeable ADV warm-up at every
        # custom backtest start even when older observations are loaded.
        capacity_calendar = calendar[calendar <= sessions[-1]]
        capacity_close, capacity_aliases = _entity_close_panel(
            store, capacity_calendar
        )
        raw_volume = _entity_field_panel(
            store, capacity_calendar, "volume", capacity_aliases
        )
        traded_value_inr = capacity_close * raw_volume
        # Shift first: an order queued at the prior close must not size itself
        # with the volume that will print during its execution session.
        adv_inr = traded_value_inr.shift(1).rolling(
            cfg.adv_window, min_periods=cfg.adv_window
        ).mean().reindex(sessions)
    # A short missing-data gap may be marked at the last close, but it is bounded.
    # Once the bound is crossed the holding is written to the configured recovery
    # value instead of remaining an immortal stale-price asset.
    close = raw_close.ffill()
    stale_age = pd.DataFrame(0, index=sessions, columns=raw_close.columns, dtype=int)
    for symbol in raw_close.columns:
        age = 0
        for date in sessions:
            if np.isfinite(float(raw_close.at[date, symbol])):
                age = 0
            else:
                age += 1
            stale_age.at[date, symbol] = age
            if age > cfg.max_stale_sessions:
                close.at[date, symbol] = float(close.at[date, symbol]) * cfg.stale_recovery_pct
    returns = close.pct_change(fill_method=None).fillna(0.0)
    rebalances = set(rebalance_dates(sessions, cfg.rebalance))
    model = build_cost_model(cfg.cost_model, cfg.cost_bps)
    capital = cfg.capital
    slip_rate = cfg.slippage_bps / BPS
    panel_cache: dict[str, pd.DataFrame] = {}

    weights = pd.Series(dtype=float)
    # The gross book is a genuinely separate zero-friction ledger. It receives
    # the same dated target decisions, but its own NAV determines quantities and
    # its weights are never inherited from the fee/slippage-depleted net book.
    gross_weights = pd.Series(dtype=float)
    pending: _PortfolioTarget | None = None
    nav = 1.0
    nav_gross = 1.0
    navs: list[float] = []
    navs_gross: list[float] = []
    exposures: list[float] = []
    open_lots: dict[str, dict[str, object]] = {}
    # Internal ownership is by entity_id. This map is only the external ticker
    # label currently used for orders and human-readable artifacts.
    held_symbols: dict[str, str] = {}
    closed: list[dict[str, object]] = []
    turnover_total = 0.0
    n_decisions = 0
    n_executed = 0
    costs = OrderCost.zero()
    slippage_inr = 0.0
    market_impact_inr = 0.0
    capacity_constrained_orders = 0
    capacity_missing_adv_orders = 0
    capacity_unfilled_notional_inr = 0.0
    max_realized_participation_pct = 0.0
    capacity_retry_sessions = 0
    capacity_superseded_residual_targets = 0
    pending_capacity_residual = False

    for date in sessions:
        if len(weights):
            day = returns.loc[date].reindex(weights.index).fillna(0.0)
            port_ret = float((weights * day).sum())
            nav *= 1.0 + port_ret
            grown = weights * (1.0 + day)
            weights = grown / (1.0 + port_ret) if abs(1.0 + port_ret) > _EPS else grown
        if len(gross_weights):
            gross_day = returns.loc[date].reindex(gross_weights.index).fillna(0.0)
            gross_ret = float((gross_weights * gross_day).sum())
            nav_gross *= 1.0 + gross_ret
            gross_grown = gross_weights * (1.0 + gross_day)
            gross_weights = (
                gross_grown / (1.0 + gross_ret)
                if abs(1.0 + gross_ret) > _EPS
                else gross_grown
            )

        # A holding that has exceeded the bounded stale window is an explicit
        # recovery/write-off event, not a sale at its last quoted close.
        for entity in list(open_lots):
            if entity not in stale_age.columns or int(stale_age.at[date, entity]) <= cfg.max_stale_sessions:
                continue
            recovery_value = float(weights.get(entity, 0.0)) * nav * capital
            lot = open_lots.pop(entity)
            lot["sell_value_inr"] = float(lot.get("sell_value_inr", 0.0)) + recovery_value
            lot["exit_executed"] = False
            lot["exit_symbol"] = held_symbols.get(entity, str(lot.get("symbol", entity)))
            closed.append(
                _close_lot(
                    lot,
                    date,
                    float(close.at[date, entity]),
                    model,
                    0.0,
                    "stale_writeoff",
                    int(sessions.get_loc(date)),
                )
            )
            weights = weights.drop(entity, errors="ignore")
            gross_weights = gross_weights.drop(entity, errors="ignore")
            held_symbols.pop(entity, None)

        # Risk is detected only after the event-session close. Liquidate a held
        # entity on the next executable session and do not wait for the periodic
        # rebalance.  This is a real sale with ordinary costs/slippage; an
        # absent bar keeps the holding frozen until execution is possible.
        forced_today = {
            entity for entity, exit_dates in forced_exit_dates.items()
            if (
                entity in open_lots
                and any(
                    pd.Timestamp(open_lots[entity]["entry_date"]) < exit_date <= date
                    for exit_date in exit_dates
                )
            )
        }
        # Any pending target formed before a risk event must not initiate or
        # re-buy that entity on the forced-exit session, even when it was not
        # already held. A later post-quarantine decision remains valid.
        if pending is not None and pending.decision_date is not None:
            blocked_pending = {
                entity for entity, exit_dates in forced_exit_dates.items()
                if any(pending.decision_date < exit_date <= date for exit_date in exit_dates)
            }
            if blocked_pending:
                keep = pending.weights.index.difference(pd.Index(blocked_pending))
                pending = _PortfolioTarget(
                    pending.weights.reindex(keep).dropna(),
                    {entity: pending.symbols[entity] for entity in keep if entity in pending.symbols},
                    pending.decision_date,
                )
        if forced_today:
            for entity in sorted(forced_today):
                price = float(raw_close.at[date, entity]) if entity in raw_close.columns else np.nan
                if not np.isfinite(price) or price <= 0.0:
                    continue
                value = float(weights.get(entity, 0.0)) * nav * capital
                fee = model.order_cost(value, "sell")
                slip = value * slip_rate
                nav -= (fee.total + slip) / capital
                costs = costs + fee
                slippage_inr += slip
                turnover_total += value / max(nav * capital, _EPS)
                lot = open_lots.pop(entity)
                lot["sell_value_inr"] = float(lot.get("sell_value_inr", 0.0)) + value
                lot["sell_cost_inr"] = float(lot.get("sell_cost_inr", 0.0)) + fee.total
                lot["slippage_inr"] = float(lot.get("slippage_inr", 0.0)) + slip
                lot["shares_sold"] = float(lot.get("shares_sold", 0.0)) + float(
                    lot.get("shares_bought", 0.0)
                )
                lot["exit_symbol"] = held_symbols.get(entity, str(lot.get("symbol", entity)))
                closed.append(
                    _close_lot(
                        lot, date, price, model, 0.0, "ca_risk_exit",
                        int(sessions.get_loc(date)),
                    )
                )
                weights = weights.drop(entity, errors="ignore")
                gross_weights = gross_weights.drop(entity, errors="ignore")
                held_symbols.pop(entity, None)

        if pending is not None:
            if pending_capacity_residual:
                capacity_retry_sessions += 1
            n_executed += 1
            capacity_residual_this_execution = False
            index = weights.index.union(pending.weights.index)
            old = weights.reindex(index).fillna(0.0)
            requested = pending.weights.reindex(index).fillna(0.0)
            marks = close.loc[date]
            prices = raw_close.loc[date]
            adv = (
                adv_inr.loc[date]
                if adv_inr is not None
                else pd.Series(dtype=float)
            )
            nav_before = nav
            cash_inr = max((1.0 - float(old.sum())) * nav_before * capital, 0.0)
            shares: dict[str, float] = {}
            target_shares: dict[str, float] = {}
            for entity in index:
                mark = float(marks.get(entity, np.nan))
                current_value = float(old[entity]) * nav_before * capital
                shares[entity] = current_value / mark if np.isfinite(mark) and mark > 0.0 else 0.0
                real = float(prices.get(entity, np.nan))
                if not np.isfinite(real) or real <= 0.0:
                    target_shares[entity] = shares[entity]
                    continue
                desired = float(requested[entity]) * nav_before * capital / real
                desired = desired if cfg.fractional_shares else float(np.floor(desired + 1e-12))
                requested_delta = desired - shares[entity]
                current_adv = float(adv.get(entity, np.nan if capacity_enabled else np.inf))
                if abs(requested_delta) > _EPS and capacity_enabled and (
                    not np.isfinite(current_adv) or current_adv <= 0.0
                ):
                    capacity_missing_adv_orders += 1
                    capacity_unfilled_notional_inr += abs(requested_delta) * real
                    desired = shares[entity]
                    capacity_residual_this_execution = True
                elif abs(requested_delta) > _EPS and cfg.max_participation_pct > 0.0:
                    max_delta = _capacity_order_limit_inr(
                        current_adv, cfg.max_participation_pct
                    ) / real
                    if abs(requested_delta) > max_delta + _EPS:
                        capacity_constrained_orders += 1
                        capacity_unfilled_notional_inr += (
                            abs(requested_delta) - max_delta
                        ) * real
                        desired = shares[entity] + np.sign(requested_delta) * max_delta
                        capacity_residual_this_execution = True
                target_shares[entity] = desired

            charged = OrderCost.zero()
            traded_inr = 0.0
            slipped_inr = 0.0
            order_rows: list[tuple[str, str, str, float, float, OrderCost, float]] = []
            # Sells settle first at the same close, then their cash can fund buys.
            for entity in index:
                delta_shares = target_shares[entity] - shares[entity]
                if delta_shares >= -_EPS:
                    continue
                price = float(prices[entity])
                sold = -delta_shares
                value = sold * price
                fee = model.order_cost(value, "sell")
                current_adv = float(adv.get(entity, np.nan if capacity_enabled else np.inf))
                impact_bps = _market_impact_bps(
                    value,
                    current_adv,
                    cfg.impact_coefficient_bps,
                    cfg.impact_cap_bps,
                )
                if not np.isfinite(impact_bps):
                    raise RuntimeError("capacity execution reached a sell with unavailable ADV")
                impact = value * impact_bps / BPS
                slip = value * slip_rate + impact
                cash_inr += value - fee.total - slip
                shares[entity] -= sold
                charged = charged + fee
                traded_inr += value
                slipped_inr += slip
                market_impact_inr += impact
                if np.isfinite(current_adv) and current_adv > 0.0:
                    max_realized_participation_pct = max(
                        max_realized_participation_pct, value / current_adv * 100.0
                    )
                display = held_symbols.get(entity, pending.symbols.get(entity, entity))
                order_rows.append((entity, display, "sell", sold, value, fee, slip))

            for entity in index:
                wanted = target_shares[entity] - shares[entity]
                if wanted <= _EPS:
                    continue
                price = float(prices.get(entity, np.nan))
                if not np.isfinite(price) or price <= 0.0:
                    continue
                bought, value, fee = _affordable_portfolio_buy(
                    wanted,
                    cash_inr,
                    price,
                    model,
                    slip_rate,
                    cfg.fractional_shares,
                    float(adv.get(entity, np.nan if capacity_enabled else np.inf)),
                    cfg.impact_coefficient_bps,
                    cfg.impact_cap_bps,
                )
                if bought <= _EPS:
                    continue
                current_adv = float(adv.get(entity, np.nan if capacity_enabled else np.inf))
                impact_bps = _market_impact_bps(
                    value,
                    current_adv,
                    cfg.impact_coefficient_bps,
                    cfg.impact_cap_bps,
                )
                if not np.isfinite(impact_bps):
                    raise RuntimeError("capacity execution reached a buy with unavailable ADV")
                impact = value * impact_bps / BPS
                slip = value * slip_rate + impact
                cash_inr -= value + fee.total + slip
                if cash_inr < -1e-7:
                    raise RuntimeError(f"portfolio buy made cash negative: {cash_inr:.6f} INR")
                cash_inr = max(cash_inr, 0.0)
                shares[entity] += bought
                charged = charged + fee
                traded_inr += value
                slipped_inr += slip
                market_impact_inr += impact
                if np.isfinite(current_adv) and current_adv > 0.0:
                    max_realized_participation_pct = max(
                        max_realized_participation_pct, value / current_adv * 100.0
                    )
                display = pending.symbols.get(entity, held_symbols.get(entity, entity))
                order_rows.append((entity, display, "buy", bought, value, fee, slip))

            costs = costs + charged
            slippage_inr += slipped_inr
            holding_value_inr = sum(
                qty * float(marks.get(entity, np.nan))
                for entity, qty in shares.items()
                if qty > _EPS and np.isfinite(float(marks.get(entity, np.nan)))
            )
            nav = (cash_inr + holding_value_inr) / capital
            if nav < -_EPS or not np.isfinite(nav):
                raise ValueError(f"portfolio NAV became negative on {date.date()}")
            nav = max(nav, 0.0)
            new = pd.Series(
                {
                    entity: qty * float(marks[entity]) / (nav * capital)
                    for entity, qty in shares.items()
                    if nav > _EPS and qty > _EPS and np.isfinite(float(marks.get(entity, np.nan)))
                },
                dtype=float,
            )
            traded = traded_inr / (nav_before * capital) if nav_before > _EPS else 0.0
            turnover_total += traded

            for entity, display, side, quantity, value, fee, slip in order_rows:
                price = float(prices[entity])
                if side == "buy" and entity not in open_lots:
                    open_lots[entity] = {
                        "symbol": display,
                        "entry_symbol": display,
                        "entity_id": entity,
                        "signal_date": _prior_session(sessions, date),
                        "entry_date": date,
                        "entry_price": price,
                        "weight_at_entry": float(new.get(entity, 0.0)),
                        "entry_session": int(sessions.get_loc(date)),
                        "buy_value_inr": 0.0,
                        "sell_value_inr": 0.0,
                        "buy_cost_inr": 0.0,
                        "sell_cost_inr": 0.0,
                        "slippage_inr": 0.0,
                        "shares_bought": 0.0,
                        "shares_sold": 0.0,
                    }
                lot = open_lots.get(entity)
                if lot is None:
                    continue
                if side == "buy":
                    previous_value = float(lot["buy_value_inr"])
                    lot["buy_value_inr"] = previous_value + value
                    lot["buy_cost_inr"] = float(lot["buy_cost_inr"]) + fee.total
                    lot["slippage_inr"] = float(lot["slippage_inr"]) + slip
                    lot["shares_bought"] = float(lot["shares_bought"]) + quantity
                    lot["entry_price"] = (
                        previous_value + value
                    ) / max(float(lot["shares_bought"]), _EPS)
                else:
                    lot["sell_value_inr"] = float(lot["sell_value_inr"]) + value
                    lot["sell_cost_inr"] = float(lot["sell_cost_inr"]) + fee.total
                    lot["slippage_inr"] = float(lot["slippage_inr"]) + slip
                    lot["shares_sold"] = float(lot["shares_sold"]) + quantity
                if side == "sell" and float(new.get(entity, 0.0)) <= _EPS:
                    lot["exit_symbol"] = display
                    closed.append(
                        _close_lot(
                            open_lots.pop(entity),
                            date,
                            price,
                            model,
                            0.0,
                            "rebalance_exit",
                            int(sessions.get_loc(date)),
                        )
                    )
                    held_symbols.pop(entity, None)

            # A ticker rename inside one stable entity changes only the display
            # alias. It must never manufacture a sell/buy pair or a second lot.
            for entity in new.index:
                display = pending.symbols.get(entity, held_symbols.get(entity, entity))
                held_symbols[entity] = display
                if entity in open_lots:
                    open_lots[entity]["symbol"] = display
            weights = new[new > _EPS]

            # Independently execute the same target in the zero-friction book.
            # Values are normalised by that book's own NAV. Missing quotes keep
            # the existing asset frozen and therefore can constrain purchases;
            # no stale quote is treated as sale proceeds.
            gross_index = gross_weights.index.union(pending.weights.index)
            gross_old = gross_weights.reindex(gross_index).fillna(0.0)
            gross_requested = pending.weights.reindex(gross_index).fillna(0.0)
            gross_desired = gross_old.copy()
            for entity in gross_index:
                real = float(prices.get(entity, np.nan))
                if not np.isfinite(real) or real <= 0.0:
                    continue
                desired_weight = float(gross_requested[entity])
                if nav_gross > _EPS:
                    desired_shares = desired_weight * nav_gross * capital / real
                    current_shares = float(gross_old[entity]) * nav_gross * capital / real
                    if not cfg.fractional_shares:
                        desired_shares = np.floor(desired_shares + 1e-12)
                    current_adv = float(adv.get(entity, np.nan if capacity_enabled else np.inf))
                    if capacity_enabled and (
                        not np.isfinite(current_adv) or current_adv <= 0.0
                    ):
                        desired_shares = current_shares
                    elif cfg.max_participation_pct > 0.0:
                        max_delta = _capacity_order_limit_inr(
                            current_adv, cfg.max_participation_pct
                        ) / real
                        delta = desired_shares - current_shares
                        if abs(delta) > max_delta:
                            desired_shares = current_shares + np.sign(delta) * max_delta
                    desired_weight = float(
                        desired_shares * real / (nav_gross * capital)
                    )
                gross_desired[entity] = desired_weight

            gross_cash_weight = max(1.0 - float(gross_old.sum()), 0.0)
            gross_new = gross_old.copy()
            # Sales at today's real close fund only later close purchases.
            for entity in gross_index:
                wanted = float(gross_desired[entity])
                current = float(gross_new[entity])
                if wanted < current - _EPS:
                    gross_cash_weight += current - wanted
                    gross_new[entity] = wanted
            for entity in gross_index:
                wanted = float(gross_desired[entity])
                current = float(gross_new[entity])
                if wanted <= current + _EPS:
                    continue
                bought_weight = min(wanted - current, gross_cash_weight)
                gross_new[entity] = current + bought_weight
                gross_cash_weight -= bought_weight
            gross_weights = gross_new[gross_new > _EPS]
            if capacity_enabled and capacity_residual_this_execution:
                pending_capacity_residual = True
            else:
                pending = None
                pending_capacity_residual = False

        if date in rebalances:
            n_decisions += 1
            if pending is not None and pending_capacity_residual:
                capacity_superseded_residual_targets += 1
            eligible = universe.eligible_on(date) if universe is not None else store.symbols
            live_external = _external_live_weights(
                weights, eligible, identity_by_symbol, held_symbols
            )
            view = MarketView(
                store,
                date,
                eligible,
                calendar=calendar,
                panel_cache=panel_cache,
                current_weights=live_external,
            )
            if weight_fn is not None:
                target = _validate_weights(weight_fn(view))
            else:
                assert rank_fn is not None  # guaranteed by the xor check above
                target = _target_from_ranks(rank_fn(view), cfg)
            _enforce_date_local_eligibility(
                target, eligible, identity_by_symbol, date, external_asset_set
            )
            # A decision may only queue a new target for securities with a real
            # close today. Existing stale holdings are retained by the execution
            # layer until a real exit is possible or the stale bound writes them off.
            canonical = _canonical_portfolio_target(target, identity_by_symbol)
            tradable = raw_close.loc[date].reindex(canonical.weights.index).notna()
            kept = canonical.weights[tradable.to_numpy()]
            pending = _PortfolioTarget(
                kept,
                {entity: canonical.symbols[entity] for entity in kept.index},
                date,
            )
            pending_capacity_residual = False

        navs.append(nav)
        navs_gross.append(nav_gross)
        exposures.append(float(weights.sum()))

    nav_series = pd.Series(navs, index=sessions, name="nav")
    nav_gross_series = pd.Series(navs_gross, index=sessions, name="nav_gross")
    exposure = pd.Series(exposures, index=sessions, name="exposure")
    last_date = sessions[-1]
    last_prices = close.loc[last_date]
    open_rows = [
        {
            **lot,
            "last_date": str(last_date.date()),
            "last_price": float(last_prices.get(str(entity), np.nan)),
            "mark_return_pct": (
                float(last_prices.get(str(entity), np.nan)) / float(lot["entry_price"]) - 1.0
            )
            * 100.0,
        }
        for entity, lot in open_lots.items()
    ]
    open_positions = pd.DataFrame(open_rows)
    if not open_positions.empty:
        for col in ("signal_date", "entry_date"):
            open_positions[col] = pd.to_datetime(open_positions[col]).dt.strftime("%Y-%m-%d")

    detail = _portfolio_trade_frame(closed, cfg.strategy)
    years = max((sessions[-1] - sessions[0]).days / 365.25, 1e-9)
    return BacktestResult(
        mode="portfolio",
        strategy=cfg.strategy,
        nav=nav_series,
        nav_gross=nav_gross_series,
        trades=detail.loc[:, list(TRADE_COLUMNS)] if not detail.empty else empty_trades(),
        trades_detail=detail,
        exposure=exposure,
        universe=universe_label or (universe.label if universe is not None else "full_watchlist"),
        cost_model=cfg.cost_model,
        cost_bps=cfg.cost_bps,
        capital=cfg.capital,
        slippage_bps=cfg.slippage_bps,
        costs=costs,
        slippage_inr=slippage_inr,
        rebalance_mode=cfg.rebalance,
        start=str(sessions[0].date()),
        end=str(sessions[-1].date()),
        open_positions=open_positions,
        config_extra={
            # A target computed on the final session has no next session to
            # execute in, so decisions and executions differ by one there.
            "n_rebalances": n_executed,
            "n_rebalance_decisions": n_decisions,
            "turnover_annual": turnover_total / years,
            "n_open_at_end": int(len(open_positions)),
            "fractional_shares": cfg.fractional_shares,
            "execution_price_basis": "fully_back_adjusted_analytical",
            "gross_book_accounting": "independent_zero_friction",
            "max_stale_sessions": cfg.max_stale_sessions,
            "stale_recovery_pct": cfg.stale_recovery_pct,
            "portfolio_identity": "entity_id",
            "n_price_entities": len(aliases_by_identity),
            "declared_external_assets": list(external_assets),
            "capacity_model_enabled": capacity_enabled,
            "adv_window": cfg.adv_window,
            "max_participation_pct": cfg.max_participation_pct,
            "impact_model": "square_root_adv" if cfg.impact_coefficient_bps > 0.0 else "off",
            "impact_coefficient_bps": cfg.impact_coefficient_bps,
            "impact_cap_bps": cfg.impact_cap_bps,
            "capacity_constrained_orders": capacity_constrained_orders,
            "capacity_missing_adv_orders": capacity_missing_adv_orders,
            "capacity_unfilled_notional_inr": capacity_unfilled_notional_inr,
            "capacity_retry_sessions": capacity_retry_sessions,
            "capacity_superseded_residual_targets": capacity_superseded_residual_targets,
            "capacity_residual_pending_at_end": bool(pending_capacity_residual),
            "max_realized_participation_pct": max_realized_participation_pct,
            "market_impact_inr": market_impact_inr,
            "base_slippage_inr": slippage_inr - market_impact_inr,
        },
    )


def _prior_session(sessions: pd.DatetimeIndex, date: pd.Timestamp) -> pd.Timestamp:
    pos = sessions.get_loc(date)
    return sessions[max(int(pos) - 1, 0)]


def _close_lot(
    lot: dict[str, object],
    exit_date: pd.Timestamp,
    exit_price: float,
    model: CostModel,
    sell_value_inr: float,
    reason: str,
    exit_session: int,
) -> dict[str, object]:
    entry_price = float(lot["entry_price"])
    if not np.isfinite(exit_price):
        raise ValueError(
            f"{lot['symbol']}: no price on {pd.Timestamp(exit_date).date()} to close the "
            "holding; substituting the entry price would silently book a 0% trade"
        )
    buy_value_inr = float(lot["buy_value_inr"])
    total_sell_value = float(lot.get("sell_value_inr", 0.0)) + max(float(sell_value_inr), 0.0)
    buy_cost = float(lot.get("buy_cost_inr", model.order_cost(buy_value_inr, "buy").total))
    sell_cost = float(lot.get("sell_cost_inr", 0.0))
    if sell_value_inr > 0.0 and bool(lot.get("exit_executed", True)):
        sell_cost += model.order_cost(sell_value_inr, "sell").total
    cost_inr = buy_cost + sell_cost
    slip_inr = float(lot.get("slippage_inr", 0.0))
    gross = total_sell_value / buy_value_inr - 1.0 if buy_value_inr > 0.0 else 0.0
    net_pnl = total_sell_value - buy_value_inr - cost_inr - slip_inr
    return {
        **lot,
        "exit_date": exit_date,
        "exit_price": exit_price,
        "exit_reason": reason,
        "hold_sessions": exit_session - int(lot["entry_session"]),
        "gross_return_pct": gross * 100.0,
        "cost_inr": cost_inr,
        "total_friction_inr": cost_inr + slip_inr,
        "net_pnl_inr": net_pnl,
        "net_return_pct": net_pnl / buy_value_inr * 100.0 if buy_value_inr > 0.0 else 0.0,
        "net_r": np.nan,
    }


def _portfolio_trade_frame(closed: list[dict[str, object]], strategy: str) -> pd.DataFrame:
    if not closed:
        return empty_trades()
    df = pd.DataFrame(closed)
    df["strategy"] = strategy
    for col in ("signal_date", "entry_date", "exit_date"):
        df[col] = pd.to_datetime(df[col]).dt.strftime("%Y-%m-%d")
    ordered = [*TRADE_COLUMNS, *[c for c in df.columns if c not in TRADE_COLUMNS]]
    return df.loc[:, ordered].sort_values(["entry_date", "symbol"]).reset_index(drop=True)


# --------------------------------------------------------------------------- #
# metrics and splits
# --------------------------------------------------------------------------- #
def performance_metrics(
    nav: pd.Series,
    trades: pd.DataFrame | None = None,
    exposure: pd.Series | None = None,
) -> dict[str, float]:
    """Compatibility wrapper around the shared metrics contract."""
    return shared_performance_metrics(nav, trades, exposure)


def yearly_returns(nav: pd.Series) -> pd.DataFrame:
    """Calendar-year net returns from an equity curve (columns: year, net_return_pct)."""
    return shared_yearly_returns(nav)


def monthly_returns(nav: pd.Series) -> pd.DataFrame:
    """Month-by-month net returns (columns: month ``YYYY-MM``, net_return_pct)."""
    series = pd.Series(nav).dropna().sort_index()
    if series.empty:
        return pd.DataFrame(columns=["month", "net_return_pct"])
    rets = series.pct_change().dropna()
    keys = rets.index.to_period("M")
    grouped = rets.groupby(keys).apply(lambda r: float((1.0 + r).prod() - 1.0))
    return pd.DataFrame(
        {"month": [str(k) for k in grouped.index], "net_return_pct": grouped.to_numpy() * 100.0}
    )


def monthly_table(nav: pd.Series) -> pd.DataFrame:
    """Year x month pivot of net returns in percent, with a YTD column."""
    monthly = monthly_returns(nav)
    if monthly.empty:
        return pd.DataFrame()
    period = pd.PeriodIndex(monthly["month"], freq="M")
    frame = pd.DataFrame(
        {"year": period.year, "month": period.month, "ret": monthly["net_return_pct"].to_numpy()}
    )
    table = frame.pivot(index="year", columns="month", values="ret").reindex(columns=range(1, 13))
    table.columns = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    yearly = yearly_returns(nav).set_index("year")["net_return_pct"]
    table["YTD"] = yearly.reindex(table.index)
    return table.round(2)


# --------------------------------------------------------------------------- #
# results and the output contract
# --------------------------------------------------------------------------- #
@dataclass
class BacktestResult:
    """Everything one run produced, plus the writer for the output contract."""

    mode: str
    strategy: str
    nav: pd.Series
    trades: pd.DataFrame
    trades_detail: pd.DataFrame
    exposure: pd.Series
    universe: str
    cost_bps: float
    start: str
    end: str
    nav_gross: pd.Series | None = None
    cost_model: str = "flat"
    capital: float = DEFAULT_CAPITAL
    slippage_bps: float = 0.0
    costs: OrderCost = field(default_factory=OrderCost.zero)
    slippage_inr: float = 0.0
    rebalance_mode: str = "none"
    holding_rules: dict[str, object] | None = None
    signals: pd.DataFrame | None = None
    open_positions: pd.DataFrame | None = None
    candidates: pd.DataFrame | None = None
    config_extra: dict[str, object] = field(default_factory=dict)

    def metrics(self) -> dict[str, float]:
        detail = self.trades_detail if self.trades_detail is not None and not self.trades_detail.empty else self.trades
        return performance_metrics(self.nav, detail, self.exposure)

    def gross_nav(self) -> pd.Series:
        """Friction-free NAV, falling back to the net curve when absent."""
        if self.nav_gross is None:
            return pd.Series(self.nav)
        return pd.Series(self.nav_gross)

    def cost_breakdown(self) -> dict[str, float]:
        """Every rupee of friction, itemised, including slippage."""
        out = {k: round(v, 2) for k, v in self.costs.as_dict().items()}
        out["slippage"] = round(float(self.slippage_inr), 2)
        return out

    def total_cost_inr(self) -> float:
        return float(self.costs.total + self.slippage_inr)

    def summary(self) -> dict[str, object]:
        out = build_summary_contract(
            strategy=self.strategy,
            mode=self.mode,
            nav=self.nav,
            nav_gross=self.gross_nav(),
            trades=(
                self.trades_detail
                if self.trades_detail is not None and not self.trades_detail.empty
                else self.trades
            ),
            exposure=self.exposure,
            universe=self.universe,
            cost_model=self.cost_model,
            cost_bps=self.cost_bps,
            slippage_bps=self.slippage_bps,
            capital=self.capital,
            rebalance_mode=self.rebalance_mode,
            cost_breakdown=self.cost_breakdown(),
        )
        out = {key: _round(value) for key, value in out.items()}
        out["total_cost_inr"] = _round(self.total_cost_inr(), 2)
        if self.holding_rules is not None:
            out["holding_rules"] = dict(self.holding_rules)
        for key, value in self.config_extra.items():
            out.setdefault(key, _round(value) if isinstance(value, float) else value)
        return out

    def equity_curve(self) -> pd.DataFrame:
        """``date,nav,nav_gross`` - net first so ``date,nav`` readers still work."""
        series = pd.Series(self.nav).dropna().sort_index()
        gross = self.gross_nav().reindex(series.index)
        return pd.DataFrame(
            {
                "date": [str(pd.Timestamp(ts).date()) for ts in series.index],
                "nav": series.to_numpy(),
                "nav_gross": gross.to_numpy(),
            }
        )

    def write(self, out_dir: Path, config: dict[str, object] | None = None) -> Path:
        """Emit the output contract (plus optional extras) into ``out_dir``."""
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        self.equity_curve().to_csv(out / "equity_curve.csv", index=False)
        trades = self.trades if self.trades is not None else empty_trades()
        trades.loc[:, list(TRADE_COLUMNS)].to_csv(out / "trades.csv", index=False)
        summary = self.summary()
        missing = [k for k in SUMMARY_KEYS if k not in summary]
        if missing:
            raise ValueError(f"summary.json is missing contract keys: {missing}")
        (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str) + "\n")
        (out / "config.json").write_text(json.dumps(config or {}, indent=2, default=str) + "\n")

        yearly_returns(self.nav).round(4).to_csv(out / "yearly_returns.csv", index=False)
        monthly_returns(self.nav).round(4).to_csv(out / "monthly_returns.csv", index=False)
        exposure = pd.Series(self.exposure).dropna()
        pd.DataFrame(
            {
                "date": [str(pd.Timestamp(ts).date()) for ts in exposure.index],
                "exposure": exposure.to_numpy().round(6),
            }
        ).to_csv(out / "exposure.csv", index=False)
        if self.trades_detail is not None and not self.trades_detail.empty:
            self.trades_detail.to_csv(out / "trades_detail.csv", index=False)
        if self.signals is not None and not self.signals.empty:
            signals = self.signals.copy()
            signals["signal_date"] = pd.to_datetime(signals["signal_date"]).dt.strftime("%Y-%m-%d")
            signals.to_csv(out / "signals.csv", index=False)
        if self.open_positions is not None and not self.open_positions.empty:
            self.open_positions.to_csv(out / "open_positions.csv", index=False)
        if self.candidates is not None and not self.candidates.empty:
            self.candidates.to_csv(out / "candidates.csv", index=False)
        return out


def _round(value: object, digits: int = 4) -> object:
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        number = float(value)
        if not np.isfinite(number):
            return None
        return round(number, digits)
    return value


def benchmark_curve(
    index_close: pd.Series, sessions: Iterable[pd.Timestamp]
) -> tuple[pd.DataFrame, dict[str, object]]:
    """Normalised (NAV-style) index curve aligned to a backtest's sessions.

    Sessions before the index's own first observation are left blank rather than
    back-filled. Back-filling would stamp a future price across missing history:
    an index that starts mid-window would appear flat at 1.0 beforehand and its
    since-inception return would be misreported as the full-window return.

    Returns the curve plus coverage metadata, so a partial benchmark is visible
    in ``summary.json`` instead of silently mis-scaling a CAGR comparison.
    """
    idx = pd.DatetimeIndex(list(sessions))
    if len(idx) == 0:
        raise ValueError("benchmark needs at least one session")
    series = pd.Series(index_close).sort_index().ffill().reindex(idx)
    covered = series.notna().to_numpy()
    if not covered.any():
        raise ValueError("benchmark has no observations inside the requested sessions")
    first = int(np.argmax(covered))
    base = float(series.iloc[first])
    if not np.isfinite(base) or base <= 0.0:
        raise ValueError("benchmark base price is unusable")
    nav = series / base
    missing = int((~covered).sum())
    meta: dict[str, object] = {
        "benchmark_partial": bool(missing > 0),
        "benchmark_first_date": str(idx[first].date()),
        "benchmark_sessions_missing": missing,
    }
    frame = pd.DataFrame({"date": [str(ts.date()) for ts in idx], "nav": nav.to_numpy()})
    return frame, meta
