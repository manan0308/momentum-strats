#!/usr/bin/env python3
"""Back-adjusted companion to ``db/all_market_pit.parquet``.

``all_market_pit.parquet`` is the exchange's own unadjusted tape: the prices that
actually printed. That is the right thing to store, and the wrong thing to
backtest a momentum score on — a 1:1 bonus prints as a -50% day and every
trailing return that spans it is a lie.

This script produces ``db/all_market_adjusted.parquet``: the same rows, with OHLC
back-adjusted for the curated corporate actions in
``db/all_market_ca_candidates.csv`` and quantities scaled inversely.

    python3 "data/94-26 backtest data/pipeline/build_all_market_adjusted.py"

THE ADJUSTMENT
--------------
Each candidate row carries ``implied_factor`` = ``prev_close / close`` snapped to
the nearest clean split/bonus ratio (a 1:1 bonus is 2.0, a 5:1 split 5.0, a 2:1
reverse split 0.5). For a symbol, the cumulative factor still ahead of date ``t``
is the product of the factors of every action dated strictly after ``t``:

    adj_price(t)  = price(t)  / cum_after(t)
    adj_volume(t) = volume(t) * cum_after(t)

so the series is continuous across each ex-date and equals the raw tape from the
last action onwards — the same convention ``data/equities_csv`` uses, which is
what makes section 2 of the report a valid check rather than a tautology.

``turnover`` is price x quantity and is therefore invariant; it is carried
through untouched, which keeps the liquidity bands in
``db/all_market_universes.parquet`` consistent with this file.

WHAT IT CANNOT FIX
------------------
The candidate list is derived from a >40% one-day move detector, so actions
smaller than that (a 1:2 bonus is -33%, any dividend far less) are invisible and
survive into this file unadjusted. Section 3 of the report quantifies what is
left. Read it before trusting a price level here.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np
import pandas as pd

# data/94-26 backtest data/pipeline/ -> data/ ; outputs stay in data/db/.
DATA: Final[Path] = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DATA))
from ops_safety import atomic_parquet, atomic_text, refresh_lock  # noqa: E402

DB: Final[Path] = DATA / "db"
PIT: Final[Path] = DB / "all_market_pit.parquet"
CA_CSV: Final[Path] = DB / "all_market_ca_candidates.csv"
MOVES_CSV: Final[Path] = DB / "all_market_large_moves.csv"
EQUITIES_CSV: Final[Path] = DATA / "equities_csv"
OUT: Final[Path] = DB / "all_market_adjusted.parquet"
REFRESH_LOCK: Final[Path] = DB / ".refresh.lock"
REPORT: Final[Path] = (DATA.parent / "results" / "record" / "provenance"
                       / "all_market_adjusted" / "REPORT.md")

PRICE_COLS: Final[tuple[str, ...]] = ("open", "high", "low", "close", "last", "prev_close", "vwap")
QTY_COLS: Final[tuple[str, ...]] = ("volume", "deliv_qty")

BIG_MOVE: Final[float] = 0.40
RETURN_TOL: Final[float] = 1e-3  # both sources round to paise; 0.1% is generous


def log(msg: str) -> None:
    print(msg, flush=True)


# --------------------------------------------------------------------------- #
# the adjustment
# --------------------------------------------------------------------------- #
def cumulative_factors(df: pd.DataFrame, actions: pd.DataFrame) -> pd.Series:
    """Per-row product of the corporate-action factors dated strictly after it.

    ``df`` must be sorted by (symbol, date). The reverse cumulative product over
    a symbol gives the product for ``d >= t``; dividing out the row's own factor
    leaves ``d > t``, which is what back-adjustment needs — the ex-date bar is
    already quoted in post-action terms.
    """
    key = pd.MultiIndex.from_arrays([df["symbol"], df["date"]])
    factor = pd.Series(1.0, index=np.arange(len(df)))
    ca = actions.set_index(pd.MultiIndex.from_arrays([actions["symbol"], actions["date"]]))
    hit = key.isin(ca.index)
    if hit.any():
        factor.loc[hit] = ca.loc[key[hit], "implied_factor"].to_numpy(dtype="float64")
    if not np.isfinite(factor.to_numpy()).all() or (factor <= 0.0).any():
        raise ValueError("corporate-action factors must be finite and positive")

    reversed_ = factor.iloc[::-1]
    prod_from_here = reversed_.groupby(df["symbol"].iloc[::-1].to_numpy(), sort=False).cumprod()
    prod_from_here = prod_from_here.iloc[::-1]
    cum_after = prod_from_here / factor
    cum_after.index = df.index
    return cum_after


def apply_adjustment(df: pd.DataFrame, actions: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Back-adjust prices and inverse-scale quantities. Returns (frame, factors)."""
    df = df.sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)
    cum_after = cumulative_factors(df, actions)
    out = df.copy()
    for col in PRICE_COLS:
        if col in out.columns:
            out[col] = out[col] / cum_after
    for col in QTY_COLS:
        if col in out.columns:
            out[col] = out[col].astype("float64") * cum_after
    return out, cum_after


# --------------------------------------------------------------------------- #
# validation
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class SymbolCheck:
    symbol: str
    common_days: int
    agree_raw: float
    agree_adjusted: float
    ca_days: int
    big_moves_raw: int
    big_moves_adjusted: int
    big_moves_confirmed: int  # adjusted-series >40% days the adjusted source also shows


def _returns_on(index: pd.DatetimeIndex, close: pd.Series) -> pd.Series:
    """Daily returns computed on a shared session grid, so both sides match."""
    return close.reindex(index).pct_change(fill_method=None)


def compare_symbol(
    symbol: str,
    raw: pd.DataFrame,
    adjusted: pd.DataFrame,
    reference: pd.DataFrame,
    n_actions: int,
) -> SymbolCheck | None:
    """Day-by-day return agreement of one symbol against ``data/equities_csv``."""
    common = raw.index.intersection(reference.index)
    if len(common) < 60:
        return None
    ref_ret = _returns_on(common, reference["close"])
    raw_ret = _returns_on(common, raw["close"])
    adj_ret = _returns_on(common, adjusted["close"])
    live = ref_ret.notna() & raw_ret.notna() & adj_ret.notna()
    n = int(live.sum())
    if n < 60:
        return None

    big_adj = live & (adj_ret.abs() > BIG_MOVE)
    confirmed = big_adj & (ref_ret.abs() > BIG_MOVE)
    return SymbolCheck(
        symbol=symbol,
        common_days=n,
        agree_raw=float(((raw_ret - ref_ret).abs() <= RETURN_TOL)[live].mean() * 100.0),
        agree_adjusted=float(((adj_ret - ref_ret).abs() <= RETURN_TOL)[live].mean() * 100.0),
        ca_days=n_actions,
        big_moves_raw=int((live & (raw_ret.abs() > BIG_MOVE)).sum()),
        big_moves_adjusted=int(big_adj.sum()),
        big_moves_confirmed=int(confirmed.sum()),
    )


def validate(
    raw: pd.DataFrame,
    adjusted: pd.DataFrame,
    actions: pd.DataFrame,
    n_symbols: int,
    seed: int,
) -> pd.DataFrame:
    """Return-level cross-check of ``n_symbols`` random names against equities_csv.

    The sample is drawn from symbols that (a) have a CSV in the known-adjusted
    store and (b) carry at least one repaired corporate action, plus a filler of
    action-free names. Sampling uniformly would mostly draw names with nothing to
    repair and prove nothing.
    """
    have_csv = {p.stem for p in EQUITIES_CSV.glob("*.csv")}
    per_symbol = actions.groupby("symbol").size()
    with_ca = sorted(have_csv & set(per_symbol.index))
    without_ca = sorted(have_csv & set(raw["symbol"].unique()) - set(per_symbol.index))

    rng = np.random.default_rng(seed)
    take_ca = min(len(with_ca), max(1, n_symbols // 2))
    picked = list(rng.choice(with_ca, size=take_ca, replace=False))
    filler = n_symbols - len(picked)
    if filler > 0 and without_ca:
        picked += list(rng.choice(without_ca, size=min(filler, len(without_ca)), replace=False))
    log(f"validate: {len(picked)} symbols ({take_ca} carrying a repaired action)")

    raw_by = {s: g for s, g in raw[raw["symbol"].isin(picked)].groupby("symbol", sort=False)}
    adj_by = {s: g for s, g in adjusted[adjusted["symbol"].isin(picked)].groupby("symbol", sort=False)}

    rows: list[SymbolCheck] = []
    for symbol in picked:
        csv = EQUITIES_CSV / f"{symbol}.csv"
        if symbol not in raw_by or not csv.exists():
            continue
        reference = pd.read_csv(csv, parse_dates=["date"]).set_index("date").sort_index()
        reference = reference[~reference.index.duplicated(keep="last")]
        check = compare_symbol(
            symbol,
            raw_by[symbol].set_index("date").sort_index(),
            adj_by[symbol].set_index("date").sort_index(),
            reference,
            int(per_symbol.get(symbol, 0)),
        )
        if check is not None:
            rows.append(check)
    if not rows:
        raise RuntimeError("validation drew no comparable symbols")
    return pd.DataFrame([r.__dict__ for r in rows])


# --------------------------------------------------------------------------- #
# residual risk
# --------------------------------------------------------------------------- #
MIN_PREV_CLOSE: Final[float] = 1.0  # below this the Rs 0.05 tick fakes a split
MAX_SESSION_GAP: Final[int] = 5  # a consecutive-close ratio over a longer gap means nothing


def residual_moves(adjusted: pd.DataFrame) -> pd.DataFrame:
    """Every >40% one-session close move that survives in the adjusted panel.

    ``credible`` reproduces the two guards ``build_all_market.add_ca_flags`` uses
    before it will call a move a corporate-action candidate: a previous close of
    at least Rs 1 (below that the 5-paise tick alone can print a 40% move) and a
    gap of at most 5 sessions (a stock resuming after a suspension has no
    meaningful consecutive-close ratio). Only the credible subset is comparable
    with the 878 raw moves in `all_market_large_moves.csv`.
    """
    df = adjusted.loc[:, ["symbol", "date", "series", "close", "is_etf"]].copy()
    sessions = pd.Index(sorted(df["date"].unique()))
    ordinal = df["date"].map(pd.Series(np.arange(len(sessions)), index=sessions))
    g = df.groupby("symbol", sort=False)
    df["prev_close"] = g["close"].shift(1)
    df["session_gap"] = ordinal - ordinal.groupby(df["symbol"]).shift(1)
    df["ret"] = df["close"] / df["prev_close"] - 1.0
    out = df[df["ret"].abs() > BIG_MOVE].dropna(subset=["ret"]).copy()
    out["credible"] = (out["prev_close"] >= MIN_PREV_CLOSE) & (out["session_gap"] <= MAX_SESSION_GAP)
    return out.sort_values(["symbol", "date"]).reset_index(drop=True)


# --------------------------------------------------------------------------- #
# report
# --------------------------------------------------------------------------- #
def _table(df: pd.DataFrame) -> str:
    return df.to_markdown(index=False)


def write_report(
    path: Path,
    raw: pd.DataFrame,
    adjusted: pd.DataFrame,
    actions: pd.DataFrame,
    moves: pd.DataFrame,
    checks: pd.DataFrame,
    residual: pd.DataFrame,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    A = lines.append

    repaired_keys = set(zip(actions["symbol"], actions["date"]))
    unrepaired = moves[~moves.apply(lambda r: (r["symbol"], r["date"]) in repaired_keys, axis=1)]

    A("# `all_market_adjusted.parquet` — build & validation report\n")
    A(f"_Generated {pd.Timestamp.now():%Y-%m-%d %H:%M} by "
      f"`data/94-26 backtest data/pipeline/build_all_market_adjusted.py`._\n")
    A("Back-adjusted companion to `db/all_market_pit.parquet`. Same rows, same ")
    A("survivorship-free panel; OHLC divided by the cumulative corporate-action ")
    A("factor still ahead of each bar, quantities multiplied by it, turnover left ")
    A("alone (it is price x quantity and so invariant).\n")

    A("## 1. What was applied\n")
    A(_table(pd.DataFrame([
        {"item": "rows", "value": f"{len(adjusted):,}"},
        {"item": "distinct symbols", "value": f"{adjusted['symbol'].nunique():,}"},
        {"item": "date coverage",
         "value": f"{adjusted['date'].min():%Y-%m-%d} .. {adjusted['date'].max():%Y-%m-%d}"},
        {"item": "corporate actions applied", "value": f"{len(actions):,}"},
        {"item": "symbols touched", "value": f"{actions['symbol'].nunique():,}"},
        {"item": "rows whose price changed",
         "value": f"{int((raw['close'].to_numpy() != adjusted['close'].to_numpy()).sum()):,}"},
    ])) + "\n")

    A("Factors applied, most common first:\n")
    A(_table(actions["implied_factor"].round(4).value_counts().head(12)
             .rename_axis("implied_factor").reset_index(name="n")) + "\n")

    A("## 2. Validation against `data/equities_csv` (the known-adjusted store)\n")
    A("Both series are back-adjusted to the same convention — raw tape from the ")
    A("last corporate action onward — so after a correct repair their **daily ")
    A("returns should agree day by day**, not merely their price levels. Returns ")
    A("are computed on the shared session grid so both sides use the same ")
    A(f"denominator, and a day agrees when the two returns differ by <= {RETURN_TOL:g}.\n")

    with_ca = checks[checks["ca_days"] > 0]
    without_ca = checks[checks["ca_days"] == 0]
    A(f"- symbols compared: **{len(checks)}** ({len(with_ca)} carrying a repaired action), "
      f"**{int(checks['common_days'].sum()):,}** compared symbol-days")
    A(f"- symbols at 100% agreement after adjustment: "
      f"**{int((checks['agree_adjusted'] >= 100.0).sum())}/{len(checks)}**")
    A(f"- symbols that got worse: "
      f"**{int((checks['agree_adjusted'] < checks['agree_raw']).sum())}**\n")
    A(_table(pd.DataFrame([
        {"group": "symbols with a repaired action", "n": len(with_ca),
         "median agreement, unadjusted": round(float(with_ca["agree_raw"].median()), 2),
         "median agreement, adjusted": round(float(with_ca["agree_adjusted"].median()), 2)},
        {"group": "symbols with no repaired action", "n": len(without_ca),
         "median agreement, unadjusted": round(float(without_ca["agree_raw"].median()), 2),
         "median agreement, adjusted": round(float(without_ca["agree_adjusted"].median()), 2)},
        {"group": "all", "n": len(checks),
         "median agreement, unadjusted": round(float(checks["agree_raw"].median()), 2),
         "median agreement, adjusted": round(float(checks["agree_adjusted"].median()), 2)},
    ])) + "\n")
    A("Note the control group: names with no repaired action already agree, which is ")
    A("what says the adjustment moved the prices it should and left the rest alone.\n")

    A("Large-move profile — the headline test. A >40% single-day move surviving in ")
    A("the adjusted panel is either a genuine crash (the adjusted source shows it too) ")
    A("or an unrepaired corporate action (it does not).\n")
    A(_table(pd.DataFrame([
        {"panel": "unadjusted", ">40% days in sample": int(checks["big_moves_raw"].sum())},
        {"panel": "adjusted", ">40% days in sample": int(checks["big_moves_adjusted"].sum())},
        {"panel": "adjusted, also present in equities_csv (genuine)",
         ">40% days in sample": int(checks["big_moves_confirmed"].sum())},
    ])) + "\n")

    worst = checks.sort_values("agree_adjusted").head(12)
    A("Weakest symbols in the sample (lowest post-adjustment agreement):\n")
    A(_table(worst.round(2)) + "\n")

    A("## 3. Residual risk — what is still unadjusted\n")
    A("The candidate list comes from a >40% one-day move detector, so it is blind ")
    A("to anything smaller. This is the honest accounting of the hole.\n")
    credible = residual[residual["credible"]]
    eqbe = credible[(~credible["is_etf"].fillna(False)) & credible["series"].isin(["EQ", "BE"])]
    A("`all_market_large_moves.csv` counts only *credible* moves — previous close ")
    A(f">= Rs {MIN_PREV_CLOSE:g} and a gap of <= {MAX_SESSION_GAP} sessions — because below a rupee the ")
    A("5-paise tick alone prints 40% moves and a stock resuming after a suspension ")
    A("has no meaningful consecutive-close ratio. The same two guards are applied ")
    A("here so the before/after numbers are the same measurement.\n")
    A(_table(pd.DataFrame([
        {"category": "credible one-session moves >40% in the raw panel", "n": len(moves)},
        {"category": "of those, repaired here (clean factor matched)", "n": len(actions)},
        {"category": "of those, left alone (no clean factor — crash or odd ratio)",
         "n": len(unrepaired)},
        {"category": "credible >40% moves surviving in the adjusted panel", "n": len(credible)},
        {"category": "  of which non-ETF EQ/BE (the tradable universe)", "n": len(eqbe)},
        {"category": "sub-rupee / post-gap >40% moves (excluded from the counts above)",
         "n": int((~residual["credible"]).sum())},
    ])) + "\n")
    A(f"So the repair removes **{len(moves) - len(credible)}** of the {len(moves)} credible ")
    A(f"suspect days, leaving **{len(credible)}** — close to the {len(unrepaired)} the ")
    A("detector deliberately declined to touch because no clean split ratio fit them ")
    A("(genuine crashes, delisting collapses, odd bonus ratios).\n")
    A("**Sub-40% corporate actions remain invisible and unadjusted.** A 1:2 bonus is ")
    A("a -33% move, a 1:4 bonus -20%, a dividend far less; none of them trip the ")
    A("detector, so none of them are repaired here. The all-market build report ")
    A("(`results/record/provenance/all_market_pit/REPORT.md` §3) measures this directly on a 60-symbol ")
    A("sample: of 29 corporate actions implied by the adjusted source, 17 printed ")
    A(">40% (all caught) and 12 printed <=40% (none caught) — so on that evidence ")
    A("roughly **40% of corporate actions by count survive into this file**, though ")
    A("they are the small ones and each distorts a return by <= 33% rather than 50-90%.\n")
    A("Practical reading: this panel is safe for cross-sectional momentum ranking, ")
    A("where a stray 25% bonus step is one name's noise in a 500-1000 name ")
    A("cross-section. It is not safe for a price-level study of a single name.\n")

    if len(credible):
        show = credible.copy()
        show["date"] = show["date"].dt.strftime("%Y-%m-%d")
        show["ret_pct"] = (show["ret"] * 100.0).round(1)
        A("Largest surviving credible moves (inspect before trusting any single name):\n")
        A(_table(show.reindex(show["ret"].abs().sort_values(ascending=False).index)
                 .head(15)[["symbol", "date", "series", "prev_close", "close", "ret_pct"]]
                 .round(2)) + "\n")

    atomic_text("\n".join(lines), path)
    log(f"report: wrote {path}")


# --------------------------------------------------------------------------- #
def _main_locked() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--pit", type=Path, default=PIT)
    p.add_argument("--candidates", type=Path, default=CA_CSV)
    p.add_argument("--moves", type=Path, default=MOVES_CSV)
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--report", type=Path, default=REPORT)
    p.add_argument("--sample", type=int, default=60, help="symbols in the validation draw")
    p.add_argument("--seed", type=int, default=20260728)
    args = p.parse_args()

    log(f"load: {args.pit}")
    raw = pd.read_parquet(args.pit)
    raw = raw.sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)
    log(f"  {len(raw):,} rows, {raw['symbol'].nunique():,} symbols")

    actions = pd.read_csv(args.candidates, parse_dates=["date"])
    actions = actions.drop_duplicates(subset=["symbol", "date"], keep="first")
    log(f"load: {len(actions):,} curated corporate actions")

    adjusted, cum_after = apply_adjustment(raw, actions)
    touched = int((cum_after != 1.0).sum())
    log(f"adjust: {touched:,} rows rescaled across {actions['symbol'].nunique():,} symbols")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    atomic_parquet(adjusted, args.out, index=False, compression="zstd")
    log(f"write: {args.out} ({args.out.stat().st_size / 1e6:.1f} MB)")

    checks = validate(raw, adjusted, actions, args.sample, args.seed)
    residual = residual_moves(adjusted)
    log(f"residual: {int(residual.credible.sum()):,} credible >40% moves survive "
        f"({len(residual):,} including sub-rupee / post-gap)")

    moves = pd.read_csv(args.moves, parse_dates=["date"])
    write_report(args.report, raw, adjusted, actions, moves, checks, residual)

    med_adj = checks["agree_adjusted"].median()
    log(f"\nday-by-day return agreement vs equities_csv: median {med_adj:.2f}% "
        f"(unadjusted panel: {checks['agree_raw'].median():.2f}%)")
    return 0


def main() -> int:
    with refresh_lock(REFRESH_LOCK):
        return _main_locked()


if __name__ == "__main__":
    raise SystemExit(main())
