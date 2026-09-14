#!/usr/bin/env python3
"""Stock-level cross-sectional learning-to-rank on the PIT Nifty 500.

    python3 tests.py     # the leakage pins, ~2 min
    python3 run.py       # the study

WHAT THIS ASKS
--------------
Not "can a model allocate between our strategies" -- that question was asked in
``backtest/studies/ml_allocator`` and answered no, because eight sleeves correlated at
0.84 offer almost nothing to learn from. This asks the question one level down,
where the samples are: **can a model rank ~460 stocks against each other better
than the single best momentum feature it was given?**

The sample count is the whole point of moving here. The allocator had 343
weekly decisions across 9 sleeves. This has ~335,000 stock-dates.

WHAT IT COMPARES AGAINST -- all on the identical blind window
-------------------------------------------------------------
1. **The ablation control.** The same pipeline with the model deleted and
   replaced by a plain 126-day return ranking. Same universe, same top-20, same
   costs, same execution. The difference between the model and this row is what
   the learning added over its own best input, and nothing else.
2. **The leaderboard champions**, quoted from their own walk-forward runs on
   the same panel, same universe, same costs, same 2017-01-02 -> 2026-07-24
   window: Keep-Winners Rotation (18.5% / 0.97) and naive momentum (21.1% /
   0.92).
3. **Buy and hold**, because a strategy that cannot beat an index is not a
   strategy.

A model that beats the index but loses to its own best feature has learned
nothing except that momentum works, and the report says so in those words.
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
import time
import warnings
from pathlib import Path
from typing import Any, Final

import numpy as np
import pandas as pd

# Accelerate/BLAS on this machine reports overflow inside `X @ coef_` for a
# design matrix whose values are all inside [-3, 3] and whose normal equations
# have condition number ~1.6e4. The warning is spurious and the fitted
# coefficients are finite; silencing it keeps the run log readable.
warnings.filterwarnings("ignore", message=".*encountered in matmul.*",
                        category=RuntimeWarning)

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import diagnostics as D  # noqa: E402
import features as F  # noqa: E402
import model as M  # noqa: E402
import portfolio as P  # noqa: E402
from data import load_panel  # noqa: E402
from data_api import load_index  # noqa: E402
from engine import performance_metrics, yearly_returns  # noqa: E402

OUT_DIR: Final[Path] = Path(__file__).resolve().parent / "outputs"
CONTRACT_DIR: Final[Path] = (
    Path(__file__).resolve().parents[2] / "outputs" / "wf_ml_ranker"
)
TEST_START: Final[str] = "2017-01-02"
TEST_END: Final[str] = "2026-07-24"
TRAIN_START: Final[str] = "2014-01-01"
FIRST_TEST_YEAR: Final[int] = 2017
CONTROL_FEATURE: Final[str] = "ret_126"
#: Highest standalone IC of all nineteen inputs over the blind window -- the
#: hardest single-feature bar the model can be asked to clear (see report §4).
BEST_FEATURE: Final[str] = "mom_12_1"

#: Published walk-forward results, same panel/universe/costs/window as this run.
LEADERBOARD: Final[tuple[tuple[str, str], ...]] = (
    ("Keep-Winners Rotation (wf_rotate3)", "wf_rotate3"),
    ("Naive momentum, same protocol (wf_momentum_pit)", "wf_momentum_pit"),
    ("RAM-15 risk-adjusted momentum (wf_ram15)", "wf_ram15"),
)


def _metrics(nav: pd.Series) -> dict[str, float]:
    m = performance_metrics(pd.Series(nav).dropna())
    return {k: float(m[k]) for k in
            ("cagr_pct", "sharpe", "sortino", "max_drawdown_pct", "calmar", "ann_vol_pct")}


def alpha_beta(nav: pd.Series, bench: pd.Series) -> tuple[float, float]:
    """Annualised alpha and beta of a curve against a benchmark curve."""
    joined = pd.concat([pd.Series(nav).rename("s"), pd.Series(bench).rename("b")],
                       axis=1).dropna()
    if len(joined) < 60:
        return float("nan"), float("nan")
    rs = joined["s"].pct_change().dropna()
    rb = joined["b"].pct_change().reindex(rs.index).fillna(0.0)
    var = float(rb.var())
    if var <= 0.0:
        return float("nan"), float("nan")
    beta = float(rs.cov(rb) / var)
    alpha = float((rs.mean() - beta * rb.mean()) * 252.0 * 100.0)
    return alpha, beta


def load_curve(path: Path) -> pd.Series:
    frame = pd.read_csv(path, parse_dates=["date"])
    return pd.Series(frame["nav"].to_numpy(float),
                     index=pd.DatetimeIndex(frame["date"])).sort_index()


def turnover_per_year(picks: dict[pd.Timestamp, list[str]]) -> float:
    """One-way name turnover per year, from the book's own decisions."""
    dates = sorted(picks)
    if len(dates) < 2:
        return float("nan")
    changes = []
    for prev, curr in zip(dates, dates[1:]):
        before, after = set(picks[prev]), set(picks[curr])
        denom = max(len(before), 1)
        changes.append(len(after - before) / denom)
    years = (dates[-1] - dates[0]).days / 365.25
    return float(np.sum(changes) / years) if years > 0 else float("nan")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--top-n", type=int, default=P.TOP_N)
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--train-cadence", default="weekly", choices=("weekly", "monthly"))
    parser.add_argument("--stress-bps", type=float, default=25.0)
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    parser.add_argument("--quick", action="store_true",
                        help="two folds and one seed; for wiring checks only")
    args = parser.parse_args()

    started = time.time()
    args.out.mkdir(parents=True, exist_ok=True)
    seeds = tuple(range(args.seeds if not args.quick else 1))

    # ---------------------------------------------------------------- data --
    print("loading PIT panel ...")
    panel = load_panel()
    print(f"  {len(panel.store)} symbols, {len(panel.sessions)} sessions "
          f"{panel.sessions[0].date()} -> {panel.sessions[-1].date()}  {panel.coverage}")

    close, volume, eligible = panel.close, panel.volume, panel.eligible
    breadth = eligible.loc[panel.sessions].sum(axis=1)
    print(f"  eligible names/day: min {int(breadth.min())} "
          f"median {int(breadth.median())} max {int(breadth.max())}")

    print("building causal features ...")
    panels = F.build_raw_panels(close, volume)

    train_dates = panel.decision_dates(args.train_cadence, TRAIN_START, TEST_END)
    trade_dates = panel.decision_dates("monthly", TEST_START, TEST_END)
    all_dates = sorted(set(train_dates) | set(trade_dates))
    table = F.build_sample_table(panels, all_dates, eligible)
    print(f"  {len(table):,} stock-dates x {table.shape[1]} features "
          f"({len(all_dates)} decision dates)")

    forwards = {h: F.forward_returns(close, panel.sessions, h) for h in D.IC_HORIZONS}
    labels = F.label_ranks(forwards[F.LABEL_HORIZON], table.index)
    label_end = F.label_end_dates(all_dates, panel.sessions)

    # ------------------------------------------------------------ training --
    walks: dict[str, M.WalkForward] = {}
    for kind in M.MODEL_KINDS:
        folds = M.build_folds(train_dates, trade_dates, label_end,
                              FIRST_TEST_YEAR, pd.Timestamp(TRAIN_START))
        if args.quick:
            folds = folds[:2]
        print(f"walk-forward: {kind}, {len(folds)} folds, seeds {seeds}")
        walks[kind] = M.run_walk_forward(table, labels, folds, kind, seeds)

    # --------------------------------------------------------------- books --
    books: dict[str, P.ScoreBook] = {
        "ml_hgb": P.score_book_from_predictions(walks["hgb"].predictions,
                                                walks["hgb"].trained_through),
        "ml_ridge": P.score_book_from_predictions(walks["ridge"].predictions,
                                                  walks["ridge"].trained_through),
        "control_ret126": P.score_book_from_panel(
            panels[CONTROL_FEATURE], trade_dates, eligible, panel.sessions),
        # The strongest single feature over the *test* window, i.e. chosen with
        # hindsight the model never had. Handicapping the comparison against
        # ourselves: if the learned ranker still wins, the win is not an
        # artefact of picking a weak straw man to ablate against.
        f"control_{BEST_FEATURE}": P.score_book_from_panel(
            panels[BEST_FEATURE], trade_dates, eligible, panel.sessions),
    }
    end = min(pd.Timestamp(TEST_END), panel.sessions[-1])
    start = pd.Timestamp(TEST_START)
    if args.quick:
        end = pd.Timestamp(f"{FIRST_TEST_YEAR + 1}-12-31")

    cost_settings = {
        "groww": {"cost_model": "groww", "cost_bps": 10.0, "slippage_bps": 5.0},
        "stress": {"cost_model": "flat", "cost_bps": args.stress_bps, "slippage_bps": 0.0},
    }

    results: dict[tuple[str, str], Any] = {}
    curves: dict[str, pd.Series] = {}
    for name, book in list(books.items()):
        for regime, kwargs in cost_settings.items():
            run_book = copy.deepcopy(book)
            res = P.run_book(panel.store, panel.universe, run_book,
                             label=f"{name}_{regime}", start=start, end=end,
                             top_n=args.top_n, **kwargs)
            results[(name, regime)] = (res, run_book)
            if regime == "groww":
                curves[name] = pd.Series(res.nav)
                books[name] = run_book  # keep the one that recorded picks
            m = _metrics(pd.Series(res.nav))
            print(f"  {name:16s} [{regime:6s}] CAGR {m['cagr_pct']:6.2f}%  "
                  f"Sharpe {m['sharpe']:.3f}  MaxDD {m['max_drawdown_pct']:6.1f}%")

    # ----------------------------------------------- rebalance sensitivity --
    # The IC decay table shows the signal is flat-to-rising out to 63 sessions.
    # If that is real, most of the monthly book's turnover is being spent to
    # re-express a view that had not changed. Quarterly rebalancing tests it:
    # the score book already carries every quarter-end, because a quarter-end
    # is a month-end.
    for cadence in ("quarterly",):
        run_book = copy.deepcopy(books["ml_hgb"])
        # books["ml_hgb"] has already recorded the monthly run's picks; keeping
        # them would blend two cadences into one turnover figure.
        run_book.picks, run_book.calls = {}, []
        res = P.run_book(panel.store, panel.universe, run_book,
                         label=f"ml_hgb_{cadence}", start=start, end=end,
                         top_n=args.top_n, rebalance=cadence, **cost_settings["groww"])
        results[(f"ml_hgb_{cadence}", "groww")] = (res, run_book)
        curves[f"ml_hgb_{cadence}"] = pd.Series(res.nav)
        m = _metrics(pd.Series(res.nav))
        print(f"  ml_hgb ({cadence}) CAGR {m['cagr_pct']:6.2f}%  "
              f"Sharpe {m['sharpe']:.3f}  turnover "
              f"{turnover_per_year(run_book.picks):.1f}x")

    # ------------------------------------------------------ seed stability --
    seed_rows: list[dict[str, object]] = []
    if len(seeds) > 1:
        print("per-seed books (the ensemble is only honest if its members agree) ...")
        for seed, preds in M.per_seed_predictions(table, walks["hgb"]).items():
            single = P.score_book_from_predictions(preds, walks["hgb"].trained_through)
            res = P.run_book(panel.store, panel.universe, single,
                             label=f"ml_hgb_seed{seed}", start=start, end=end,
                             top_n=args.top_n, **cost_settings["groww"])
            m = _metrics(pd.Series(res.nav))
            seed_rows.append({"seed": seed, **{k: round(v, 4) for k, v in m.items()},
                              "mean_ic": round(float(D.ic_series(
                                  single.scores, forwards[F.LABEL_HORIZON]).mean()), 4)})
            curves[f"ml_hgb_seed{seed}"] = pd.Series(res.nav)
            print(f"  seed {seed}: CAGR {m['cagr_pct']:6.2f}%  Sharpe {m['sharpe']:.3f}")
        pd.DataFrame(seed_rows).to_csv(args.out / "seed_stability.csv", index=False)

    # ---------------------------------------------------------- benchmarks --
    sessions = pd.DatetimeIndex(pd.Series(results[("ml_hgb", "groww")][0].nav).index)
    bench_curves: dict[str, pd.Series] = {}
    for label in ("NIFTY500", "NIFTY_MIDCAP150"):
        try:
            idx = load_index(label)
        except Exception as exc:  # noqa: BLE001 - a missing index must not kill the run
            print(f"  benchmark {label} unavailable: {exc}")
            continue
        series = pd.Series(idx["close"].to_numpy(float), index=pd.DatetimeIndex(idx.index))
        series = series.sort_index().ffill().reindex(sessions).dropna()
        if len(series) > 60:
            bench_curves[label] = series / float(series.iloc[0])
    nifty500 = bench_curves.get("NIFTY500")

    for title, folder in LEADERBOARD:
        path = Path(__file__).resolve().parents[2] / "outputs" / folder / "equity_curve.csv"
        if path.exists():
            curve = load_curve(path).reindex(sessions).ffill().dropna()
            if len(curve) > 60:
                bench_curves[title] = curve / float(curve.iloc[0])

    # ---------------------------------------------------------- comparison --
    rows: list[dict[str, object]] = []

    def add_row(label: str, nav: pd.Series, regime: str, turn: float | None = None,
                kind: str = "strategy", result: Any = None) -> None:
        m = _metrics(nav)
        a, b = alpha_beta(nav, nifty500) if nifty500 is not None else (np.nan, np.nan)
        summary = result.summary() if result is not None else {}
        rows.append({
            "label": label, "kind": kind, "cost_regime": regime,
            **{k: round(v, 4) for k, v in m.items()},
            # Gross vs net separates "picked worse names" from "paid more to
            # pick them" -- the only two ways one book can trail another.
            "cagr_gross_pct": summary.get("cagr_gross_pct"),
            "cost_drag_pct": summary.get("total_cost_pct"),
            "alpha_vs_n500_pct": round(a, 2) if np.isfinite(a) else None,
            "beta_vs_n500": round(b, 3) if np.isfinite(b) else None,
            "name_turnover_per_yr": round(turn, 2) if turn and np.isfinite(turn) else None,
        })

    for name, regime in results:
        res, run_book = results[(name, regime)]
        add_row(name, pd.Series(res.nav), regime, turnover_per_year(run_book.picks),
                result=res)
    for row in seed_rows:
        rows.append({"label": f"ml_hgb_seed{row['seed']}", "kind": "seed",
                     "cost_regime": "groww",
                     **{k: v for k, v in row.items() if k not in ("seed", "mean_ic")}})
    for label, curve in bench_curves.items():
        add_row(label, curve, "as-published" if "wf_" in label else "buy-and-hold",
                kind="benchmark")

    comparison = pd.DataFrame(rows)
    comparison.to_csv(args.out / "comparison.csv", index=False)

    # --------------------------------------------------------- diagnostics --
    print("diagnostics ...")
    fwd21 = forwards[F.LABEL_HORIZON]
    diag_models = list(books)
    ic_frames: dict[str, pd.DataFrame] = {}
    ic_raw: dict[str, pd.Series] = {}
    for name in diag_models:
        ic = D.ic_series(books[name].scores, fwd21)
        ic_raw[name] = ic
        frame = D.ic_table(ic)
        frame.insert(0, "model", name)
        ic_frames[name] = frame
    ic_by_year = pd.concat(ic_frames.values(), ignore_index=True)
    ic_by_year.to_csv(args.out / "ic_by_year.csv", index=False)
    pd.DataFrame({k: v for k, v in ic_raw.items()}).to_csv(args.out / "ic_by_date.csv")

    decay = D.ic_decay(books["ml_hgb"].scores, forwards)
    decay.to_csv(args.out / "ic_decay.csv", index=False)

    feat_ic = D.feature_ic(table, fwd21, F.COLUMNS, trade_dates)
    feat_ic.to_csv(args.out / "feature_ic.csv", index=False)

    deciles = []
    for name in diag_models:
        frame = D.decile_table(books[name].scores, fwd21, top_n=args.top_n)
        frame.insert(0, "model", name)
        deciles.append(frame)
    pd.concat(deciles, ignore_index=True).to_csv(args.out / "decile_spread.csv", index=False)

    rank_cols = [f"{n}_r" for n in F.RAW_FEATURES]
    profiles = []
    for name in diag_models:
        frame = D.pick_profile(books[name].picks, table, rank_cols)
        frame.insert(0, "model", name)
        profiles.append(frame)
    pd.concat(profiles, ignore_index=True).to_csv(args.out / "pick_profile.csv", index=False)

    importance = D.permutation_importance(
        table, walks["hgb"].folds, fwd21, F.COLUMNS, "hgb",
        n_repeats=1 if args.quick else 3)
    importance.to_csv(args.out / "feature_importance.csv", index=False)

    # -------------------------------------------------------------- output --
    primary, primary_book = results[("ml_hgb", "groww")]
    fold_rows = [f.as_row() for f in walks["hgb"].folds]
    pd.DataFrame(fold_rows).to_csv(args.out / "folds.csv", index=False)

    holdings = pd.DataFrame([
        {"date": str(d.date()), "rank": i + 1, "symbol": s}
        for d, names in sorted(primary_book.picks.items())
        for i, s in enumerate(names)
    ])
    holdings.to_csv(args.out / "holdings.csv", index=False)

    all_curves = pd.DataFrame({**curves, **bench_curves})
    all_curves.index.name = "date"
    all_curves.to_csv(args.out / "all_curves.csv")

    yearly = yearly_returns(pd.Series(primary.nav)).rename(
        columns={"net_return_pct": "ml_hgb"})
    for name in (*[c for c in curves if c != "ml_hgb"], *bench_curves):
        other = yearly_returns(
            curves.get(name, bench_curves.get(name))).set_index("year")["net_return_pct"]
        yearly[name] = yearly["year"].map(other)
    yearly.round(2).to_csv(args.out / "yearly_returns_compare.csv", index=False)

    config: dict[str, Any] = {
        "argv": sys.argv[1:],
        "panel": {"symbols": len(panel.store), "coverage": panel.coverage,
                  "sessions": len(panel.sessions)},
        "universe": "pit_nifty500;turnover>=1cr/63d",
        "features": {"raw": list(F.RAW_FEATURES), "columns": list(F.COLUMNS),
                     "within_date_only": True},
        "label": {"horizon_sessions": F.LABEL_HORIZON, "target": "cross-sectional rank"},
        "training": {"cadence": args.train_cadence, "n_train_dates": len(train_dates),
                     "n_rows": int(len(table)), "seeds": list(seeds),
                     "purged_on": "label end date"},
        "portfolio": {"top_n": args.top_n, "rebalance": "monthly", "weighting": "equal"},
        "costs": cost_settings,
        "folds": fold_rows,
    }
    (args.out / "config.json").write_text(json.dumps(config, indent=2, default=str) + "\n")

    extra = {
        "n_folds": len(walks["hgb"].folds),
        "n_train_rows_final_fold": walks["hgb"].folds[-1].n_train_rows,
        "n_features": len(F.COLUMNS),
        "seeds": list(seeds),
        "mean_ic": round(float(ic_raw["ml_hgb"].mean()), 4),
        "mean_ic_ridge": round(float(ic_raw["ml_ridge"].mean()), 4),
        "mean_ic_control": round(float(ic_raw["control_ret126"].mean()), 4),
        "name_turnover_per_yr": round(turnover_per_year(primary_book.picks), 2),
        "baseline_ic_for_importance": round(float(importance.attrs["baseline_ic"]), 4),
    }
    if seed_rows:
        sharpes = [float(r["sharpe"]) for r in seed_rows]
        extra["seed_sharpes"] = sharpes
        extra["seed_sharpe_range"] = round(max(sharpes) - min(sharpes), 3)
    primary.config_extra.update(extra)
    # The internal book name carries its cost regime; the published run should
    # not, since the contract files are the groww-cost run by definition.
    primary.strategy = "ml_ranker_hgb"
    primary.write(args.out, config)

    CONTRACT_DIR.mkdir(parents=True, exist_ok=True)
    for filename in ("equity_curve.csv", "summary.json", "config.json", "trades.csv",
                     "yearly_returns.csv", "monthly_returns.csv", "exposure.csv"):
        source = args.out / filename
        if source.exists():
            shutil.copy2(source, CONTRACT_DIR / filename)

    # -------------------------------------------------------------- report --
    print("\n" + "=" * 78)
    hgb = comparison[(comparison.label == "ml_hgb") & (comparison.cost_regime == "groww")]
    ctl = comparison[(comparison.label == "control_ret126")
                     & (comparison.cost_regime == "groww")]
    print(f"HGB ranker      CAGR {float(hgb.cagr_pct.iloc[0]):6.2f}%  "
          f"Sharpe {float(hgb.sharpe.iloc[0]):.3f}")
    print(f"126d control    CAGR {float(ctl.cagr_pct.iloc[0]):6.2f}%  "
          f"Sharpe {float(ctl.sharpe.iloc[0]):.3f}")
    print(f"mean IC (hgb) {extra['mean_ic']}   (control) {extra['mean_ic_control']}")
    print(f"wrote {args.out} and {CONTRACT_DIR}  ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
