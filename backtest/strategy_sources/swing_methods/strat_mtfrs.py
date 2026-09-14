"""Strategy 7 — S6 multi-timeframe alignment + relative strength + top sectors.

Reuses strat_mtf's alignment/entry/exit machinery; adds two entry-only gates:
cross-sectional RS percentile and membership in the top_k momentum sectors
(equal-weight sector momentum from data.sector_map(); unmapped symbols fall
into "UNKNOWN", which is never ranked and therefore never passes the gate).
Exits are unchanged from S6.
"""

from __future__ import annotations

import pandas as pd

from sector_data import sector_classification_panel

try:
    from . import data, strat_mtf
except ImportError:
    import data
    import strat_mtf

DEFAULTS: dict = {**strat_mtf.DEFAULTS, "rs_lb": 126, "rs_min": 0.75,
                  "sector_lb": 63, "top_k": 3}


def rs_gate(
    close: pd.DataFrame,
    member: pd.DataFrame,
    rs_lb: int,
    rs_min: float,
) -> pd.DataFrame:
    """Rank only securities that were eligible on that decision date.

    Applying membership after the percentile is calculated lets delisted,
    pre-entry and otherwise out-of-universe names move the threshold faced by
    the investable book.  Masking first keeps the cross-section point-in-time.
    """
    eligible = member.reindex(index=close.index, columns=close.columns).fillna(False)
    ret = close.pct_change(rs_lb, fill_method=None).where(eligible)
    return ret.rank(axis=1, pct=True) >= rs_min


def _dated_sector_panel(
    history: pd.DataFrame, dates: pd.DatetimeIndex, symbols: pd.Index
) -> pd.DataFrame:
    """Classification active on each date; overlapping intervals fail closed."""
    required = {"symbol", "sector", "effective_from", "effective_to"}
    missing = sorted(required - set(history.columns))
    if missing:
        raise ValueError(f"PIT sector history missing columns: {missing}")
    if {"precedence", "quality_status", "is_causal"}.issubset(history.columns):
        return sector_classification_panel(history, dates, symbols).replace(
            "Unknown", "UNKNOWN"
        )

    # Compatibility for a strictly non-overlapping legacy interval file.  The
    # canonical hybrid asset takes the precedence-aware path above because its
    # official rows intentionally overlap the static fallback.
    out = pd.DataFrame("UNKNOWN", index=dates, columns=symbols, dtype=object)
    assigned = pd.DataFrame(False, index=dates, columns=symbols)
    for row in history.itertuples(index=False):
        symbol = str(row.symbol).strip().upper()
        if symbol not in out.columns:
            continue
        start = pd.Timestamp(row.effective_from).normalize()
        end = (
            pd.Timestamp(row.effective_to).normalize()
            if pd.notna(row.effective_to)
            else dates[-1]
        )
        mask = (dates >= start) & (dates <= end)
        if bool(assigned.loc[mask, symbol].any()):
            raise ValueError(f"overlapping PIT sector intervals for {symbol}")
        out.loc[mask, symbol] = str(row.sector)
        assigned.loc[mask, symbol] = True
    return out


def group_gate(
    close: pd.DataFrame,
    member: pd.DataFrame,
    sector_lb: int,
    top_k: int,
) -> pd.DataFrame:
    secmap = data.sector_map()
    eligible = member.reindex(index=close.index, columns=close.columns).fillna(False)
    ret = close.pct_change(sector_lb, fill_method=None).where(eligible)
    if isinstance(secmap, pd.DataFrame):
        sectors_by_date = _dated_sector_panel(secmap, close.index, close.columns)
        gate = pd.DataFrame(False, index=close.index, columns=close.columns)
        for date in close.index:
            sectors = sectors_by_date.loc[date]
            valid = sectors.ne("UNKNOWN")
            sec_mom = ret.loc[date, valid].groupby(sectors[valid]).mean().dropna()
            leaders = sec_mom.nlargest(top_k).index
            gate.loc[date] = sectors.isin(leaders).to_numpy()
        return gate

    secmap = secmap[~secmap.index.duplicated()]
    sectors = secmap.reindex(close.columns).fillna("UNKNOWN")
    sec_mom = ret.T.groupby(sectors.values).mean().T
    sec_mom = sec_mom.drop(columns=["UNKNOWN"], errors="ignore")
    top = sec_mom.rank(axis=1, ascending=False, method="min") <= top_k
    gate = top.astype("float32").reindex(columns=sectors.values).fillna(0.0).astype(bool)
    gate.columns = close.columns
    return gate


def build(panels: dict, p: dict | None = None) -> dict:
    params = {**DEFAULTS, **(p or {})}
    close = panels["close"]
    member = panels["member"]
    aligned = strat_mtf.alignment(panels)
    entry = (strat_mtf.build_entry(panels, aligned, params["entry_mode"])
             & rs_gate(close, member, params["rs_lb"], params["rs_min"])
             & group_gate(close, member, params["sector_lb"], params["top_k"]))
    exit_ = strat_mtf.build_exit(panels, aligned, params["exit_mode"])
    score = close.pct_change(params["rs_lb"], fill_method=None)
    return {"entry": entry, "exit": exit_, "score": score,
            "max_hold": None, "params": params}
