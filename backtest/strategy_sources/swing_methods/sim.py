"""Daily portfolio + single-instrument simulators for the swing benchmark.

Conventions (uniform across every strategy so cells are comparable):
- signals form on day-t CLOSE, fill at day-t+1 OPEN
- long-only, equal-weight slots (default 10 x 10%), 0.2% cost per side
- score panel ranks competing entry candidates (default: 126d return)
- membership panel gates NEW entries only (holdings ride through exits)
- regime series (True = risk-on): "soft" blocks new entries when risk-off,
  "hard" also force-exits everything at the next open
- max_hold: time exit after N trading days (Taylor-style)
- suspended names (nan open) retry the exit next day; delisted holdings are
  force-exited at their last traded price
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

COST = 0.002


@dataclass
class SimResult:
    equity: pd.Series
    exposure: pd.Series
    trades: pd.DataFrame
    stats: dict = field(default_factory=dict)


def stats(equity: pd.Series, exposure: pd.Series | None = None,
          trades: pd.DataFrame | None = None) -> dict:
    rets = equity.pct_change().dropna()
    years = (equity.index[-1] - equity.index[0]).days / 365.25
    out = {
        "CAGR": (equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1 if years > 0 else np.nan,
        "final_x": equity.iloc[-1] / equity.iloc[0],
        "max_drawdown": (equity / equity.cummax() - 1).min(),
        "sharpe": rets.mean() / rets.std() * np.sqrt(252) if rets.std() > 0 else np.nan,
    }
    if exposure is not None:
        out["avg_exposure"] = exposure.mean()
    if trades is not None:
        out["n_trades"] = len(trades)
        if len(trades):
            out["win_rate"] = (trades["ret_net"] > 0).mean()
            out["avg_hold_days"] = trades["days_held"].mean()
    return out


def portfolio_sim(panels: dict, entry: pd.DataFrame, exit_: pd.DataFrame,
                  start: str, end: str, score: pd.DataFrame | None = None,
                  regime: pd.Series | None = None, regime_mode: str = "none",
                  max_pos: int = 10, weight: float = 0.10,
                  max_hold: int | None = None) -> SimResult:
    close_df = panels["close"].loc[start:end]
    idx, cols = close_df.index, close_df.columns
    close = close_df.to_numpy()
    open_ = panels["open"].loc[start:end].to_numpy()
    entry_np = entry.reindex(index=panels["close"].index).loc[start:end].fillna(False).to_numpy()
    exit_np = exit_.reindex(index=panels["close"].index).loc[start:end].fillna(False).to_numpy()
    member_np = panels["member"].loc[start:end].fillna(False).to_numpy()
    if score is None:
        score = panels["close"].pct_change(126, fill_method=None)
    score_np = score.loc[start:end].to_numpy()
    if regime is not None:
        risk_on = regime.reindex(idx).ffill().fillna(True).to_numpy()
    else:
        risk_on = np.ones(len(idx), dtype=bool)

    valid = ~np.isnan(close)
    last_valid = np.where(valid.any(axis=0), len(idx) - 1 - np.argmax(valid[::-1], axis=0), -1)

    cash = 1.0
    positions: dict[int, dict] = {}
    pending_exits: set[int] = set()
    pending_entries: list[int] = []
    equity_hist, exposure_hist, trades = [], [], []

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
        cash += pos["shares"] * px * (1 - COST)
        trades.append({
            "symbol": cols[j], "entry_date": idx[pos["entry_i"]], "exit_date": idx[i],
            "days_held": i - pos["entry_i"],
            "ret_net": px * (1 - COST) / (pos["entry_px"] * (1 + COST)) - 1,
            "exit_reason": reason,
        })

    for i in range(len(idx)):
        # 1) pending exits at today's open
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

        # 2) pending entries at today's open
        equity_at_open = mark(open_[i])
        for j in pending_entries:
            if len(positions) >= max_pos:
                break
            px = open_[i, j]
            if np.isnan(px) or j in positions:
                continue
            alloc = min(weight * equity_at_open, cash)
            if alloc <= 0:
                continue
            cash -= alloc
            positions[j] = {"shares": alloc / (px * (1 + COST)), "entry_px": px,
                            "entry_i": i, "last_px": px}
        pending_entries = []

        # 3) close: mark, queue exits/entries for tomorrow's open
        equity = mark(close[i])
        equity_hist.append(equity)
        exposure_hist.append((equity - cash) / equity if equity > 0 else 0.0)

        hard_off = regime_mode == "hard" and not risk_on[i]
        for j, pos in positions.items():
            if (i > last_valid[j] or hard_off or exit_np[i, j]
                    or (max_hold is not None and i - pos["entry_i"] >= max_hold)):
                pending_exits.add(j)

        blocked = (regime_mode in ("soft", "hard")) and not risk_on[i]
        slots = max_pos - (len(positions) - len(pending_exits & set(positions)))
        if slots > 0 and not blocked:
            cand = np.where(entry_np[i] & member_np[i] & valid[i])[0]
            cand = [j for j in cand if j not in positions]
            cand.sort(key=lambda j: -(score_np[i, j] if not np.isnan(score_np[i, j]) else -9e9))
            pending_entries = cand[:slots]

    equity_s = pd.Series(equity_hist, index=idx)
    exposure_s = pd.Series(exposure_hist, index=idx)
    trades_df = pd.DataFrame(trades, columns=["symbol", "entry_date", "exit_date",
                                              "days_held", "ret_net", "exit_reason"])
    res = SimResult(equity_s, exposure_s, trades_df)
    res.stats = stats(equity_s, exposure_s, trades_df)
    return res


def single_sim(df: pd.DataFrame, entry: pd.Series, exit_: pd.Series,
               start: str, end: str) -> SimResult:
    """Long/flat full-equity sim on one instrument (index/sector series)."""
    d = df.loc[start:end]
    e = entry.reindex(d.index).fillna(False).to_numpy()
    x = exit_.reindex(d.index).fillna(False).to_numpy()
    open_, close = d["open"].to_numpy(), d["close"].to_numpy()
    cash, shares, entry_px, entry_i = 1.0, 0.0, np.nan, -1
    pending: str | None = None
    equity_hist, trades = [], []
    for i in range(len(d)):
        if pending == "buy" and shares == 0 and not np.isnan(open_[i]):
            shares = cash / (open_[i] * (1 + COST))
            entry_px, entry_i, cash = open_[i], i, 0.0
            pending = None
        elif pending == "sell" and shares > 0 and not np.isnan(open_[i]):
            cash = shares * open_[i] * (1 - COST)
            trades.append({"entry_date": d.index[entry_i], "exit_date": d.index[i],
                           "days_held": i - entry_i,
                           "ret_net": open_[i] * (1 - COST) / (entry_px * (1 + COST)) - 1,
                           "exit_reason": "signal"})
            shares = 0.0
            pending = None
        equity_hist.append(cash + shares * close[i])
        if shares == 0 and e[i]:
            pending = "buy"
        elif shares > 0 and x[i]:
            pending = "sell"
    equity_s = pd.Series(equity_hist, index=d.index)
    exposure = pd.Series((np.array(equity_hist) > 0) & False, index=d.index)  # unused
    trades_df = pd.DataFrame(trades, columns=["entry_date", "exit_date", "days_held",
                                              "ret_net", "exit_reason"])
    res = SimResult(equity_s, pd.Series(np.nan, index=d.index), trades_df)
    res.stats = stats(equity_s, trades=trades_df)
    return res
