#!/usr/bin/env python3
"""ML stock ranker v2: a top-of-book objective, a holding buffer, and the low-vol screen.

    python3 tests.py     # the leakage pins plus the buffer logic, ~2 min
    python3 run.py       # the study

WHAT v1 FOUND, AND WHY THIS RUN EXISTS
--------------------------------------
``results/reports/ML_RANKER_REPORT.md`` established that a cross-sectional gradient
booster on this panel has **real signal**: IC 0.057 at t = 5.76, positive in all
ten blind years and 74% of months, decile spread 1.663 points/month against
plain 12-1 momentum's 1.403. It then lost the money: 21.37% / 1.033 against the
feature's 24.75% / 1.053, because it turned its book over 9.85x a year against
the feature's 3.92x and paid 31% of terminal value in friction against 15.6%.

Gross of costs the two books were a tie (26.20% vs 26.99%). So the defeat was
not a ranking failure, it was a *spending* failure, and v1's §9 named the two
repairs. This run implements both, plus the synthesis the leaderboard suggested:

1. **A top-of-book objective.** v1's squared-error loss on the whole
   cross-section optimises the middle. Two replacements, both in
   ``objective.py``: a binary "finishes in the top decile" classifier ranked by
   ``P(top)``, and LightGBM's LambdaRank with NDCG truncated at 20.
2. **A holding buffer.** Enter on the top 20, sell only when a name falls out of
   the top ``exit_rank``. Grid {30, 40, 60}, plus a walk-forward-selected
   schedule that picks each year's rank from the record available before it.
3. **The low-volatility synthesis.** v1's permutation importance found
   ``vol_63`` carrying 24.5% of the model's signal -- it had learned the
   low-volatility anomaly on its own. ``wf_mom_lowvol`` applies the same idea
   mechanically and is the best blind row this repo has (28.89% / 1.44 /
   -35.6%). So: does *learned* ranking still add anything inside that screen?

THE BARS, all on the identical blind window 2017-01-02 -> 2026-07-24
--------------------------------------------------------------------
    mom_lowvol (wf_csmom_variants)   28.89% / 1.44 / -35.6%   <- the one to beat
    pinned 12-1 top-20               24.12% / 1.08 / -47.1%
    v1 HGB ranker                    21.37% / 1.03 / -45.6%

Everything v1 held fixed is still fixed: the same PIT panel, the same
turnover-filtered PIT Nifty 500, the same nineteen features in the same
thirty-eight within-date views, the same weekly-train / monthly-trade cadence,
the same expanding annual retrain, the same purge on the label's end date, the
same Groww costs plus 5 bps, the same next-close execution. Those modules are
*imported* from ``backtest/studies/ml_ranker``, not copied, so they cannot drift.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np
import pandas as pd

HERE: Final[Path] = Path(__file__).resolve().parent
BACKTEST: Final[Path] = HERE.parents[1]
V1_DIR: Final[Path] = HERE.parent / "ml_ranker"  # the v1 study, a sibling under studies/
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(V1_DIR))
sys.path.insert(0, str(BACKTEST))

warnings.filterwarnings("ignore", message=".*encountered in matmul.*",
                        category=RuntimeWarning)

import book as B  # noqa: E402
import diagnostics as D  # noqa: E402  (v1 module)
import features as F  # noqa: E402  (v1 module)
import model as M  # noqa: E402  (v1 module)
import objective as O  # noqa: E402
import portfolio as P  # noqa: E402  (v1 module)
from data import load_panel  # noqa: E402  (v1 module)
from data_api import load_index  # noqa: E402
from engine import performance_metrics, yearly_returns  # noqa: E402

OUT_DIR: Final[Path] = HERE / "outputs"
CONTRACT_DIR: Final[Path] = BACKTEST / "outputs" / "wf_ml_ranker_v2"
LOWVOL_CONTRACT_DIR: Final[Path] = BACKTEST / "outputs" / "wf_ml_ranker_v2_lowvol"

TEST_START: Final[str] = "2017-01-02"
TEST_END: Final[str] = "2026-07-24"
TRAIN_START: Final[str] = "2014-01-01"
FIRST_TEST_YEAR: Final[int] = 2017
BEST_FEATURE: Final[str] = "mom_12_1"
EXIT_GRID: Final[tuple[int, ...]] = (30, 40, 60)

#: Published blind numbers on the identical window, quoted from their own runs.
PUBLISHED_BARS: Final[tuple[tuple[str, str], ...]] = (
    ("mom_lowvol (wf_mom_lowvol)", "wf_mom_lowvol"),
    ("pinned 12-1 top20 (wf_leap_cagrfirst_mom121_fixed)", "wf_leap_cagrfirst_mom121_fixed"),
    ("v1 ML ranker (wf_ml_ranker)", "wf_ml_ranker"),
    ("Keep-Winners Rotation (wf_rotate3)", "wf_rotate3"),
)


def metrics(nav: pd.Series) -> dict[str, float]:
    m = performance_metrics(pd.Series(nav).dropna())
    return {k: float(m[k]) for k in
            ("cagr_pct", "sharpe", "sortino", "max_drawdown_pct", "calmar", "ann_vol_pct")}


def alpha_beta(nav: pd.Series, bench: pd.Series | None) -> tuple[float, float]:
    if bench is None:
        return float("nan"), float("nan")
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
    return float((rs.mean() - beta * rb.mean()) * 252.0 * 100.0), beta


def load_curve(path: Path) -> pd.Series:
    frame = pd.read_csv(path, parse_dates=["date"])
    return pd.Series(frame["nav"].to_numpy(float),
                     index=pd.DatetimeIndex(frame["date"])).sort_index()


def fresh(source: P.ScoreBook) -> P.ScoreBook:
    """A book that shares the (read-only) scores but records its own picks."""
    return P.ScoreBook(scores=source.scores, knowledge_through=source.knowledge_through)


def geometric_mean(returns: list[float]) -> float:
    """Geometric mean of calendar-year percentage returns."""
    live = [r for r in returns if np.isfinite(r)]
    if not live:
        return float("nan")
    growth = np.prod([1.0 + r / 100.0 for r in live])
    return float((growth ** (1.0 / len(live)) - 1.0) * 100.0)


@dataclass(frozen=True)
class Variant:
    """One book: a score source, a width, a sell rule, and an optional screen."""

    key: str
    source: str                 # which score book to sort on
    top_n: int = 20
    exit_rank: Any = None       # int, {year: int} schedule, or None for no buffer
    pool: str | None = None     # None = full universe, "lowvol" = the calm half
    group: str = "main"

    @property
    def exit_label(self) -> str:
        if self.exit_rank is None:
            return "none"
        if isinstance(self.exit_rank, dict):
            return "walk-forward"
        return str(self.exit_rank)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--train-cadence", default="weekly", choices=("weekly", "monthly"))
    parser.add_argument("--stress-bps", type=float, default=25.0)
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    parser.add_argument("--no-importance", action="store_true",
                        help="skip permutation importance (the slowest diagnostic)")
    parser.add_argument("--quick", action="store_true",
                        help="two folds, one seed; wiring checks only")
    args = parser.parse_args()

    started = time.time()
    args.out.mkdir(parents=True, exist_ok=True)
    seeds = tuple(range(1 if args.quick else args.seeds))

    # ---------------------------------------------------------------- data --
    print("loading PIT panel ...", flush=True)
    panel = load_panel()
    close, volume, eligible = panel.close, panel.volume, panel.eligible
    breadth = eligible.loc[panel.sessions].sum(axis=1)
    print(f"  {len(panel.store)} symbols, {len(panel.sessions)} sessions "
          f"{panel.sessions[0].date()} -> {panel.sessions[-1].date()}")
    print(f"  eligible names/day: min {int(breadth.min())} "
          f"median {int(breadth.median())} max {int(breadth.max())}")

    print("building causal features ...", flush=True)
    panels = F.build_raw_panels(close, volume)
    train_dates = panel.decision_dates(args.train_cadence, TRAIN_START, TEST_END)
    trade_dates = panel.decision_dates("monthly", TEST_START, TEST_END)
    all_dates = sorted(set(train_dates) | set(trade_dates))
    table = F.build_sample_table(panels, all_dates, eligible)
    print(f"  {len(table):,} stock-dates x {table.shape[1]} features "
          f"({len(all_dates)} decision dates)")

    forwards = {h: F.forward_returns(close, panel.sessions, h) for h in D.IC_HORIZONS}
    fwd21 = forwards[F.LABEL_HORIZON]
    rank_labels = F.label_ranks(fwd21, table.index)
    label_end = F.label_end_dates(all_dates, panel.sessions)

    lowvol = B.low_vol_pool(panels["vol_63"], trade_dates, eligible)
    pool_sizes = [len(v) for v in lowvol.values()]
    print(f"  low-vol pool: median {int(np.median(pool_sizes))} names/date "
          f"over {len(lowvol)} decision dates")

    # ------------------------------------------------------------ training --
    kinds = ["reg", "clf", "clf_tb", "reg_w"] + (["rank"] if O.HAVE_LIGHTGBM else [])
    if not O.HAVE_LIGHTGBM:
        print("  NOTE: lightgbm is not importable -- the LambdaRank objective is skipped")
    walks: dict[str, M.WalkForward] = {}
    for kind in kinds:
        folds = M.build_folds(train_dates, trade_dates, label_end,
                              FIRST_TEST_YEAR, pd.Timestamp(TRAIN_START))
        if args.quick:
            folds = folds[:2]
        target = O.labels_for(kind, fwd21, table.index, rank_labels)
        print(f"walk-forward: {kind}, {len(folds)} folds, seeds {seeds}", flush=True)
        walks[kind] = O.run_walk_forward(table, target, folds, kind, seeds)

    # --------------------------------------------------------------- books --
    source_of = {("v1_reg" if k == "reg" else f"v2_{k}"): k for k in kinds}
    books: dict[str, P.ScoreBook] = {
        name: P.score_book_from_predictions(walks[k].predictions, walks[k].trained_through)
        for name, k in source_of.items()
    }
    books["ctl_mom121"] = P.score_book_from_panel(
        panels[BEST_FEATURE], trade_dates, eligible, panel.sessions)

    start = pd.Timestamp(TEST_START)
    end = min(pd.Timestamp(TEST_END), panel.sessions[-1])
    if args.quick:
        end = pd.Timestamp(f"{FIRST_TEST_YEAR + 1}-12-31")

    groww = {"cost_model": "groww", "cost_bps": 10.0, "slippage_bps": 5.0}
    stress = {"cost_model": "flat", "cost_bps": args.stress_bps, "slippage_bps": 0.0}

    # -------------------------------------------------------------- variants --
    model_sources = [k for k in books if k != "ctl_mom121"]
    variants: list[Variant] = []
    # The full-universe grid. Every score source gets the identical treatment --
    # no buffer, then each fixed exit rank -- so the buffer's effect can be read
    # off the model rows and the control row alike. If the buffer lifts plain
    # 12-1 momentum as much as it lifts the model, the model has still not won.
    for source in [*model_sources, "ctl_mom121"]:
        variants.append(Variant(f"{source}", source))
        for exit_rank in EXIT_GRID:
            variants.append(Variant(f"{source}_buf{exit_rank}", source, exit_rank=exit_rank))
    # The screened pool, at both widths the low-vol study used.
    for source in [*model_sources, "ctl_mom121"]:
        for top_n in (8, 20):
            variants.append(Variant(f"lowvol_{source}_n{top_n}", source, top_n=top_n,
                                    pool="lowvol", group="lowvol"))
            for multiple in (2, 3):
                variants.append(Variant(
                    f"lowvol_{source}_n{top_n}_buf{top_n * multiple}", source, top_n=top_n,
                    exit_rank=top_n * multiple, pool="lowvol", group="lowvol"))

    pools = {"lowvol": lowvol}
    results: dict[str, Any] = {}
    curves: dict[str, pd.Series] = {}
    turnovers: dict[str, float] = {}
    picks: dict[str, dict[pd.Timestamp, list[str]]] = {}

    def execute(variant: Variant, costs: dict[str, Any], suffix: str = "") -> pd.Series:
        run_book = fresh(books[variant.source])
        res = B.run_book(
            panel.store, panel.universe, run_book, label=variant.key + suffix,
            start=start, end=end, top_n=variant.top_n, exit_rank=variant.exit_rank,
            pool=pools.get(variant.pool) if variant.pool else None, **costs)
        nav = pd.Series(res.nav)
        results[variant.key + suffix] = (res, variant)
        if not suffix:
            curves[variant.key] = nav
            turnovers[variant.key] = B.turnover_per_year(run_book.picks)
            picks[variant.key] = dict(run_book.picks)
        return nav

    print(f"running {len(variants)} books ...", flush=True)
    for variant in variants:
        nav = execute(variant, groww)
        m = metrics(nav)
        print(f"  {variant.key:34s} n{variant.top_n:<3d} exit {variant.exit_label:>12s}  "
              f"CAGR {m['cagr_pct']:6.2f}%  Sharpe {m['sharpe']:.3f}  "
              f"DD {m['max_drawdown_pct']:6.1f}%  turn {turnovers[variant.key]:4.1f}x",
              flush=True)

    # ------------------------------------------- walk-forward-selected buffer --
    # The exit rank is a free parameter, and a free parameter chosen over the
    # whole span is not a blind result. Each year's rank is chosen from the
    # fixed-rule record that existed before that year began; the first year takes
    # the pre-specified default. The chosen rule then runs as ONE sequential
    # book, so a year inherits the holdings the previous year's rule left.
    years = sorted({int(d.year) for d in trade_dates
                    if start <= d <= end and d.year >= FIRST_TEST_YEAR})
    schedule_rows: list[dict[str, object]] = []
    for source in model_sources + ["ctl_mom121"]:
        grid_curves = {e: curves[f"{source}_buf{e}"] for e in EXIT_GRID}
        schedule, trail = B.select_exit_rank_schedule(
            grid_curves, years, lambda nav: metrics(nav)["sharpe"])
        variant = Variant(f"{source}_bufwf", source, exit_rank=schedule)
        variants.append(variant)
        nav = execute(variant, groww)
        m = metrics(nav)
        for row in trail:
            schedule_rows.append({"source": source, **row})
        print(f"  {variant.key:34s} n20  exit {'walk-forward':>12s}  "
              f"CAGR {m['cagr_pct']:6.2f}%  Sharpe {m['sharpe']:.3f}  "
              f"DD {m['max_drawdown_pct']:6.1f}%  turn {turnovers[variant.key]:4.1f}x",
              flush=True)
    pd.DataFrame(schedule_rows).to_csv(args.out / "buffer_schedule.csv", index=False)

    # ----------------------------------------------------- cost sensitivity --
    # Not every row -- the stress regime only needs to cover the rows the report
    # actually leans on, and re-running forty books at 25 bps would double the
    # runtime to restate the same conclusion.
    headline = sorted(
        [v for v in variants if v.group == "main"],
        key=lambda v: metrics(curves[v.key])["cagr_pct"], reverse=True)[:6]
    best_lowvol = sorted(
        [v for v in variants if v.group == "lowvol"],
        key=lambda v: metrics(curves[v.key])["cagr_pct"], reverse=True)[:4]
    print(f"cost stress at {args.stress_bps:.0f} bps ...", flush=True)
    for variant in headline + best_lowvol:
        execute(variant, stress, suffix="__stress")

    # ------------------------------------------------------ seed stability --
    # v1's lesson: the IC barely moved across seeds while the Sharpe moved 0.147.
    # A single-seed v2 win would be a coin flip dressed as a finding. The seed
    # and importance diagnostics go on whichever *learned* objective actually
    # produced the best full-universe book, chosen from the results rather than
    # pre-declared, because five objectives is too many to diagnose all of.
    best_source = max(
        model_sources,
        key=lambda s: max(metrics(curves[v.key])["cagr_pct"]
                          for v in variants if v.source == s and v.group == "main"))
    best_kind = source_of[best_source]
    print(f"best learned objective by full-universe CAGR: {best_source} ({best_kind})")
    seed_rows: list[dict[str, object]] = []
    if len(seeds) > 1:
        print("per-seed books ...", flush=True)
        for seed, preds in O.per_seed_predictions(table, walks[best_kind]).items():
            single = P.score_book_from_predictions(preds, walks[best_kind].trained_through)
            for exit_rank in (None, 40):
                res = B.run_book(panel.store, panel.universe, fresh(single),
                                 label=f"{best_source}_seed{seed}_e{exit_rank}",
                                 start=start, end=end, top_n=20, exit_rank=exit_rank, **groww)
                m = metrics(pd.Series(res.nav))
                seed_rows.append({
                    "objective": best_kind, "seed": seed,
                    "exit_rank": exit_rank or "none",
                    **{k: round(v, 4) for k, v in m.items()},
                })
            ic = D.ic_series(single.scores, fwd21)
            seed_rows[-1]["mean_ic"] = round(float(ic.mean()), 4)
            seed_rows[-2]["mean_ic"] = round(float(ic.mean()), 4)
            print(f"  seed {seed}: "
                  f"no-buffer Sharpe {seed_rows[-2]['sharpe']:.3f}  "
                  f"buf40 Sharpe {seed_rows[-1]['sharpe']:.3f}")
        pd.DataFrame(seed_rows).to_csv(args.out / "seed_stability.csv", index=False)

    # ---------------------------------------------------------- benchmarks --
    sessions = pd.DatetimeIndex(curves[variants[0].key].index)
    bench: dict[str, pd.Series] = {}
    for label in ("NIFTY500", "NIFTY_MIDCAP150"):
        try:
            idx = load_index(label)
        except Exception as exc:  # noqa: BLE001 - a missing index must not kill the run
            print(f"  benchmark {label} unavailable: {exc}")
            continue
        series = pd.Series(idx["close"].to_numpy(float), index=pd.DatetimeIndex(idx.index))
        series = series.sort_index().ffill().reindex(sessions).dropna()
        if len(series) > 60:
            bench[label] = series / float(series.iloc[0])
    nifty500 = bench.get("NIFTY500")
    for title, folder in PUBLISHED_BARS:
        path = BACKTEST / "outputs" / folder / "equity_curve.csv"
        if not path.exists():
            print(f"  published bar missing: {path}")
            continue
        curve = load_curve(path).reindex(sessions).ffill().dropna()
        if len(curve) > 60:
            bench[title] = curve / float(curve.iloc[0])

    # ---------------------------------------------------------- comparison --
    rows: list[dict[str, object]] = []
    for key, (res, variant) in results.items():
        nav = pd.Series(res.nav)
        a, b = alpha_beta(nav, nifty500)
        summary = res.summary()
        base = key.replace("__stress", "")
        rows.append({
            "label": base,
            "group": variant.group,
            "objective": variant.source,
            "top_n": variant.top_n,
            "exit_rank": variant.exit_label,
            "pool": variant.pool or "full",
            "cost_regime": "stress25bps" if key.endswith("__stress") else "groww",
            **{k: round(v, 4) for k, v in metrics(nav).items()},
            "cagr_gross_pct": summary.get("cagr_gross_pct"),
            "cost_drag_pct": summary.get("total_cost_pct"),
            "alpha_vs_n500_pct": round(a, 2) if np.isfinite(a) else None,
            "beta_vs_n500": round(b, 3) if np.isfinite(b) else None,
            "name_turnover_per_yr": round(turnovers.get(base, float("nan")), 2)
            if np.isfinite(turnovers.get(base, float("nan"))) else None,
        })
    for label, curve in bench.items():
        a, b = alpha_beta(curve, nifty500)
        rows.append({
            "label": label, "group": "benchmark", "objective": None, "top_n": None,
            "exit_rank": None, "pool": None, "cost_regime": "as-published",
            **{k: round(v, 4) for k, v in metrics(curve).items()},
            "alpha_vs_n500_pct": round(a, 2) if np.isfinite(a) else None,
            "beta_vs_n500": round(b, 3) if np.isfinite(b) else None,
        })
    comparison = pd.DataFrame(rows)
    comparison.to_csv(args.out / "comparison.csv", index=False)

    # --------------------------------------------------------- diagnostics --
    print("diagnostics ...", flush=True)
    ic_frames, ic_raw = [], {}
    for name, source in books.items():
        ic = D.ic_series(source.scores, fwd21)
        ic_raw[name] = ic
        frame = D.ic_table(ic)
        frame.insert(0, "model", name)
        ic_frames.append(frame)
    pd.concat(ic_frames, ignore_index=True).to_csv(args.out / "ic_by_year.csv", index=False)
    pd.DataFrame(ic_raw).to_csv(args.out / "ic_by_date.csv")

    decay = pd.concat([
        D.ic_decay(books[name].scores, forwards).assign(model=name) for name in books
    ], ignore_index=True)
    decay.to_csv(args.out / "ic_decay.csv", index=False)

    deciles = []
    for name in books:
        for width in (8, 20):
            frame = D.decile_table(books[name].scores, fwd21, top_n=width)
            frame.insert(0, "model", name)
            frame.insert(1, "book_width", width)
            deciles.append(frame)
    pd.concat(deciles, ignore_index=True).to_csv(args.out / "decile_spread.csv", index=False)

    # What each objective actually bought. This is the table that explains the
    # study: an objective that maximises a right-tail hit rate shows up here as
    # a volatility tilt, and a volatility tilt is what a P(top decile) target
    # buys when nothing in the loss punishes the left tail.
    rank_cols = [f"{n}_r" for n in F.RAW_FEATURES]
    profiles = []
    profiled = [k for k in books] + [f"{s}_buf40" for s in model_sources] + \
               [f"lowvol_{best_source}_n8", "lowvol_ctl_mom121_n8"]
    for key in profiled:
        if key not in picks:
            continue
        frame = D.pick_profile(picks[key], table, rank_cols)
        frame.insert(0, "book", key)
        profiles.append(frame)
    pd.concat(profiles, ignore_index=True).to_csv(args.out / "pick_profile.csv", index=False)

    if not args.no_importance:
        print("  permutation importance ...", flush=True)
        importance = O.permutation_importance(
            table, walks[best_kind].folds, fwd21, F.COLUMNS, best_kind,
            n_repeats=1)
        importance.to_csv(args.out / "feature_importance.csv", index=False)

    # ---------------------------------------------------- per-year and folds --
    yearly = pd.DataFrame()
    all_series = {**curves, **bench}
    for name, curve in all_series.items():
        table_y = yearly_returns(pd.Series(curve)).set_index("year")["net_return_pct"]
        yearly = yearly.join(table_y.rename(name), how="outer") if len(yearly) else \
            table_y.rename(name).to_frame()
    yearly.index.name = "year"
    yearly.round(2).to_csv(args.out / "yearly_returns_compare.csv")

    concentration = []
    for name in all_series:
        series = [float(v) for v in yearly[name].dropna()]
        if len(series) < 3:
            continue
        ordered = sorted(series, reverse=True)
        concentration.append({
            "book": name,
            "n_years": len(series),
            "geo_mean_pct": round(geometric_mean(series), 2),
            "geo_mean_ex_best_pct": round(geometric_mean(ordered[1:]), 2),
            "geo_mean_ex_two_best_pct": round(geometric_mean(ordered[2:]), 2),
            "best_year_pct": round(ordered[0], 2),
            "worst_year_pct": round(ordered[-1], 2),
            "years_positive": int(sum(1 for r in series if r > 0)),
        })
    pd.DataFrame(concentration).to_csv(args.out / "fold_concentration.csv", index=False)

    fold_rows = [f.as_row() for f in walks[best_kind].folds]
    pd.DataFrame(fold_rows).to_csv(args.out / "folds.csv", index=False)

    all_curves = pd.DataFrame(all_series)
    all_curves.index.name = "date"
    all_curves.to_csv(args.out / "all_curves.csv")

    # ---------------------------------------------------------- the winners --
    def best_of(group: str) -> Variant:
        pool = [v for v in variants if v.group == group]
        return max(pool, key=lambda v: metrics(curves[v.key])["cagr_pct"])

    champion = best_of("main")
    champion_lowvol = best_of("lowvol")
    for variant, contract in ((champion, CONTRACT_DIR),
                              (champion_lowvol, LOWVOL_CONTRACT_DIR)):
        res, _ = results[variant.key]
        res.strategy = f"ml_ranker_v2_{variant.key}"
        res.config_extra.update({
            "objective": variant.source, "top_n": variant.top_n,
            "exit_rank": variant.exit_label, "pool": variant.pool or "full",
            "n_folds": len(walks[best_kind].folds), "seeds": list(seeds),
            "n_features": len(F.COLUMNS),
            "name_turnover_per_yr": round(turnovers[variant.key], 2),
            "mean_ic": round(float(ic_raw.get(variant.source, pd.Series(dtype=float)).mean()), 4)
            if variant.source in ic_raw else None,
            "lightgbm": O.LIGHTGBM_VERSION or None,
        })
        sub = args.out / variant.key
        sub.mkdir(parents=True, exist_ok=True)
        res.write(sub, {"variant": variant.key})
        contract.mkdir(parents=True, exist_ok=True)
        for filename in ("equity_curve.csv", "summary.json", "config.json", "trades.csv",
                         "yearly_returns.csv", "monthly_returns.csv", "exposure.csv"):
            if (sub / filename).exists():
                shutil.copy2(sub / filename, contract / filename)

    holdings = pd.DataFrame([
        {"date": str(d.date()), "rank": i + 1, "symbol": s}
        for d, names in sorted(picks[champion.key].items())
        for i, s in enumerate(names)
    ])
    holdings.to_csv(args.out / "holdings.csv", index=False)

    config: dict[str, Any] = {
        "argv": sys.argv[1:],
        "inherits_from": "backtest/studies/ml_ranker (data, features, folds, purge, score book)",
        "panel": {"symbols": len(panel.store), "coverage": panel.coverage,
                  "sessions": len(panel.sessions)},
        "universe": "pit_nifty500;turnover>=1cr/63d",
        "objectives": {"fitted": kinds, "lightgbm": O.LIGHTGBM_VERSION or None,
                       "top_decile_q": O.TOP_DECILE_Q, "ndcg_at": O.NDCG_AT,
                       "rank_grades": [list(g) for g in O.RANK_GRADES]},
        "buffer": {"grid": list(EXIT_GRID), "default": B.DEFAULT_EXIT_RANK,
                   "selection": "per-year, on the fixed-rule record before that year"},
        "screen": {"rule": "vol_63 <= within-date median of the eligible cross-section",
                   "median_pool_size": int(np.median(pool_sizes))},
        "training": {"cadence": args.train_cadence, "n_train_dates": len(train_dates),
                     "n_rows": int(len(table)), "seeds": list(seeds),
                     "purged_on": "label end date"},
        "costs": {"groww": groww, "stress": stress},
        "window": {"start": str(start.date()), "end": str(end.date())},
        "champion": {"main": champion.key, "lowvol": champion_lowvol.key},
        "folds": fold_rows,
    }
    (args.out / "config.json").write_text(json.dumps(config, indent=2, default=str) + "\n")

    # -------------------------------------------------------------- report --
    print("\n" + "=" * 78)
    for name in list(books):
        best_row = max((v for v in variants if v.source == name and v.group == "main"),
                       key=lambda v: metrics(curves[v.key])["cagr_pct"])
        m = metrics(curves[best_row.key])
        print(f"{name:12s} best main variant {best_row.key:26s} "
              f"CAGR {m['cagr_pct']:6.2f}%  Sharpe {m['sharpe']:.3f}  "
              f"IC {float(ic_raw[name].mean()):+.4f}  "
              f"turn {turnovers[best_row.key]:4.1f}x")
    m = metrics(curves[champion.key])
    print(f"\nCHAMPION (full universe) {champion.key}: "
          f"{m['cagr_pct']:.2f}% / {m['sharpe']:.3f} / {m['max_drawdown_pct']:.1f}%  "
          f"turnover {turnovers[champion.key]:.1f}x")
    m = metrics(curves[champion_lowvol.key])
    print(f"CHAMPION (low-vol pool)  {champion_lowvol.key}: "
          f"{m['cagr_pct']:.2f}% / {m['sharpe']:.3f} / {m['max_drawdown_pct']:.1f}%  "
          f"turnover {turnovers[champion_lowvol.key]:.1f}x")
    print(f"BAR mom_lowvol 28.89% / 1.44 / -35.6%")
    print(f"wrote {args.out}  ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
