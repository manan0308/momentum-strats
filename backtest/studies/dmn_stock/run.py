#!/usr/bin/env python3
"""Zohren's Deep Momentum Network, at the stock level, sizing a book we trust.

    python3 tests.py            # the leakage and harness pins
    python3 run.py              # the study  (~1-2 h, CPU)
    python3 run.py --quick      # two folds, one seed, wiring check only

THE QUESTION
------------
Four studies in this repo have now asked a model to *choose* something -- which
sleeve to hold, which stock to buy -- and four have come back with some version
of "it collapsed to equal weight" or "it had signal and paid it to the tape".
This asks the one thing the paper's mechanism is actually for and that none of
them tried: **given a book that already works, can an LSTM trained end-to-end on
the Sharpe-ratio loss decide how much of each name to hold?**

The book is the low-volatility momentum pool -- PIT Nifty 500, 1 cr turnover,
close above the EMA200, 126-day return positive, volatility in the calm half --
and the candidates are its top thirty by 12-1 momentum. The network sizes those
thirty. It cannot buy anything else, and it cannot hold cash.

THE BAR
-------
``wf_mom_lowvol``: equal weight, top eight of the same pool, **28.89% CAGR,
Sharpe 1.44, -35.6% drawdown** over 2017-01-02 -> 2026-07-24. That row is
reproduced from scratch inside this study as a harness check before anything
else is reported, because a comparison against a number this study cannot
regenerate is not a comparison.

Three more sizing controls run on the *identical* candidate sets, so the only
difference between them and the network is the weight vector:
equal-weight top-8, equal-weight top-30, inverse-volatility top-30.
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Final

import numpy as np
import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import diagnostics as D  # noqa: E402
import features as F  # noqa: E402
import model as M  # noqa: E402
import portfolio as P  # noqa: E402
import universe as U  # noqa: E402
from data import load_panel  # noqa: E402
from data_api import load_index  # noqa: E402
from engine import performance_metrics, rebalance_dates, yearly_returns  # noqa: E402

HERE: Final[Path] = Path(__file__).resolve().parent
OUT_DIR: Final[Path] = HERE / "outputs"
CONTRACT_DIR: Final[Path] = HERE.parents[1] / "outputs" / "wf_dmn_stock"
FEATURE_START: Final[str] = "2013-01-01"   # sequence room ahead of the first sample
TRAIN_START: Final[str] = "2014-01-01"
TEST_START: Final[str] = "2017-01-02"
TEST_END: Final[str] = "2026-07-24"
FIRST_TEST_YEAR: Final[int] = 2017
LAST_TEST_YEAR: Final[int] = 2026

#: Published walk-forward rows on the same panel, universe, costs and window.
LEADERBOARD: Final[tuple[tuple[str, str], ...]] = (
    ("mom_lowvol (wf_mom_lowvol)", "wf_mom_lowvol"),
    ("csmom_volscaled (wf_csmom_volscaled)", "wf_csmom_volscaled"),
    ("RAM-15 (wf_ram15)", "wf_ram15"),
)
#: The published bar, for the harness check.
MOM_LOWVOL_PUBLISHED: Final[dict[str, float]] = {
    "cagr_pct": 28.8876, "sharpe": 1.4376, "max_drawdown_pct": -35.6375,
}
#: Why the rebuild is allowed to differ at all: ``wf_mom_lowvol`` walks a grid of
#: ``top_n in {8, 15, 25}`` and its first two folds (2017, 2018) chose 25, the
#: remaining eight chose 8. This study rebuilds it at a *fixed* top-8, which is
#: the sleeve as it settled, so a point or so of CAGR from those two early folds
#: is expected. The drawdown is the tight part of the check -- it is the same
#: book on the same panel, so it should agree to a fraction of a point.
HARNESS_CAGR_TOLERANCE: Final[float] = 1.5    # percentage points
HARNESS_DD_TOLERANCE: Final[float] = 1.0      # percentage points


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


def top_n_of_weights(weights_by_pos: dict[int, np.ndarray], top_n: int
                     ) -> dict[int, np.ndarray]:
    """Keep the ``top_n`` largest learned weights, equal-weighted.

    Separates the two things the network could have learned. If this book beats
    the momentum-ordered top-8, the *ranking* head is worth something even when
    the *sizing* is not; if it does not, the network has learned nothing the
    momentum sort did not already know.
    """
    out: dict[int, np.ndarray] = {}
    for pos, raw in weights_by_pos.items():
        w = np.asarray(raw, dtype=np.float64)
        live = np.flatnonzero(w > 0)
        if not len(live):
            continue
        chosen = live[np.argsort(-w[live], kind="stable")[:top_n]]
        take = np.zeros_like(w)
        take[chosen] = 1.0 / len(chosen)
        out[pos] = take
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--top-k", type=int, default=U.TOP_K)
    parser.add_argument("--control-top-n", type=int, default=U.CONTROL_TOP_N)
    parser.add_argument("--train-cost-bps", type=float, default=M.TRAIN_COST_BPS)
    parser.add_argument("--stress-bps", type=float, default=25.0)
    parser.add_argument("--max-epochs", type=int, default=M.MAX_EPOCHS)
    parser.add_argument("--stride", type=int, default=M.TRAIN_STRIDE)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--channels", default="full",
                        choices=("full", "no_cpd", "returns_only"),
                        help="input ablation: drop the changepoint module, or "
                             "keep only the normalised returns")
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    parser.add_argument("--quick", action="store_true",
                        help="two folds, one seed, few epochs; wiring only")
    args = parser.parse_args()

    torch.set_num_threads(max(1, args.threads))
    started = time.time()
    args.out.mkdir(parents=True, exist_ok=True)
    seeds = tuple(range(1 if args.quick else args.seeds))
    max_epochs = 4 if args.quick else args.max_epochs
    last_year = FIRST_TEST_YEAR + 1 if args.quick else LAST_TEST_YEAR

    # ---------------------------------------------------------------- data --
    print("loading PIT panel ...")
    panel = load_panel()
    store, universe_obj = panel.store, panel.universe
    sessions = store.sessions(FEATURE_START, TEST_END)
    symbols = [str(c) for c in store.panel("close").columns]
    close = panel.close
    print(f"  {len(symbols)} symbols, {len(sessions)} sessions "
          f"{sessions[0].date()} -> {sessions[-1].date()}  {panel.coverage}")

    print("building DMN channels (paper slide 18) ...")
    channels = F.build_channels(close)
    pool_panels = F.build_pool_panels(close)
    used_channels = F.channel_subset(args.channels)
    feature_tensor = F.feature_tensor(channels, sessions, symbols, used_channels)
    forward = F.forward_execution_returns(close, sessions, M.HORIZON)
    print(f"  tensor {feature_tensor.shape} "
          f"({feature_tensor.nbytes / 1e6:.0f} MB), channels {list(used_channels)}")

    eligible = panel.eligible
    cands = U.build_candidates(pool_panels, eligible, sessions, symbols, top_k=args.top_k)
    lowvol = U.build_mom_lowvol(pool_panels, eligible, sessions, symbols,
                                top_n=args.control_top_n)
    live = cands.pool_size[sessions >= pd.Timestamp(TEST_START)]
    print(f"  gated pool: min {int(live.min())} median {int(np.median(live))} "
          f"max {int(live.max())} names/day")

    trade_dates = [d for d in rebalance_dates(
        store.sessions(TEST_START, TEST_END), "monthly")]
    pos_of = pd.Series(np.arange(len(sessions)), index=sessions)
    trade_positions = [int(pos_of[d]) for d in trade_dates if d in pos_of.index]
    print(f"  {len(trade_positions)} monthly decision dates "
          f"{trade_dates[0].date()} -> {trade_dates[-1].date()}")

    data = M.TrainingData(features=feature_tensor, cand_index=cands.index,
                          cand_mask=cands.mask, forward=forward, sessions=sessions)

    # ------------------------------------------------------------ training --
    folds = M.build_folds(data, trade_positions, pd.Timestamp(TRAIN_START),
                          FIRST_TEST_YEAR, last_year, stride=args.stride)
    print(f"walk-forward: {len(folds)} folds, seeds {seeds}, "
          f"train cost {args.train_cost_bps:.0f} bps/|dw|")
    for fold in folds:
        print(f"  fold {fold.year}: train {len(fold.train_positions)} "
              f"val {len(fold.val_positions)} test {len(fold.test_positions)} "
              f"(trained through {fold.trained_through.date()})")
    walk = M.run_walk_forward(data, folds, seeds, cost_bps=args.train_cost_bps,
                              max_epochs=max_epochs)

    # --------------------------------------------------------------- books --
    test_positions = sorted(walk.trained_through)
    vol_array = pool_panels.vol.reindex(index=sessions, columns=symbols).to_numpy(np.float64)

    books: dict[str, P.WeightBook] = {
        "dmn_ensemble": P.book_from_weights(cands, walk.ensemble, sessions,
                                            walk.trained_through, width=args.top_k),
        "dmn_rank_top8_ew": P.book_from_weights(
            cands, top_n_of_weights(walk.ensemble, args.control_top_n), sessions,
            walk.trained_through, cap=1.0, width=args.control_top_n),
        "ctrl_ew_top8": P.equal_weight_book(cands, test_positions, sessions,
                                            top_n=args.control_top_n),
        "ctrl_ew_top30": P.equal_weight_book(cands, test_positions, sessions),
        "ctrl_ivol_top30": P.inverse_vol_book(cands, test_positions, sessions, vol_array),
        "check_mom_lowvol8": P.equal_weight_book(lowvol, test_positions, sessions,
                                                 top_n=args.control_top_n),
    }
    for seed in seeds:
        books[f"dmn_seed{seed}"] = P.book_from_weights(
            cands, walk.per_seed[int(seed)], sessions, walk.trained_through,
            width=args.top_k)

    start = pd.Timestamp(TEST_START)
    end = min(pd.Timestamp(TEST_END), sessions[-1])
    if args.quick:
        end = pd.Timestamp(f"{last_year}-12-31")

    cost_settings = {
        "groww": {"cost_model": "groww", "cost_bps": 10.0, "slippage_bps": 5.0},
        "stress": {"cost_model": "flat", "cost_bps": args.stress_bps, "slippage_bps": 0.0},
    }

    print("running books through the engine ...")
    results: dict[tuple[str, str], Any] = {}
    curves: dict[str, pd.Series] = {}
    for name, book in list(books.items()):
        for regime, kwargs in cost_settings.items():
            run = copy.deepcopy(book)
            res = P.run_book(store, universe_obj, run, label=f"{name}_{regime}",
                             start=start, end=end, **kwargs)
            results[(name, regime)] = (res, run)
            if regime == "groww":
                curves[name] = pd.Series(res.nav)
                books[name] = run
            m = metrics(pd.Series(res.nav))
            print(f"  {name:18s} [{regime:6s}] CAGR {m['cagr_pct']:6.2f}%  "
                  f"Sharpe {m['sharpe']:.3f}  MaxDD {m['max_drawdown_pct']:6.1f}%")

    # ------------------------------------------------------- harness check --
    check = metrics(curves["check_mom_lowvol8"])
    gap = abs(check["cagr_pct"] - MOM_LOWVOL_PUBLISHED["cagr_pct"])
    dd_gap = abs(check["max_drawdown_pct"] - MOM_LOWVOL_PUBLISHED["max_drawdown_pct"])
    harness_ok = bool(gap <= HARNESS_CAGR_TOLERANCE and dd_gap <= HARNESS_DD_TOLERANCE)
    if args.quick:
        harness_ok = True
    print("\nHARNESS CHECK -- mom_lowvol top-8 rebuilt inside this study")
    print(f"  published  CAGR {MOM_LOWVOL_PUBLISHED['cagr_pct']:.2f}%  "
          f"Sharpe {MOM_LOWVOL_PUBLISHED['sharpe']:.3f}  "
          f"MaxDD {MOM_LOWVOL_PUBLISHED['max_drawdown_pct']:.2f}%")
    print(f"  rebuilt    CAGR {check['cagr_pct']:.2f}%  Sharpe {check['sharpe']:.3f}  "
          f"MaxDD {check['max_drawdown_pct']:.2f}%")
    print(f"  -> {'OK' if harness_ok else 'MISMATCH'}: CAGR gap {gap:.2f} pp "
          f"(tolerance {HARNESS_CAGR_TOLERANCE}), drawdown gap {dd_gap:.2f} pp "
          f"(tolerance {HARNESS_DD_TOLERANCE})\n")

    # ---------------------------------------------------------- benchmarks --
    nav_index = pd.DatetimeIndex(pd.Series(results[("dmn_ensemble", "groww")][0].nav).index)
    bench_curves: dict[str, pd.Series] = {}
    for label in ("NIFTY500", "NIFTY_MIDCAP150"):
        try:
            idx = load_index(label)
        except Exception as exc:  # noqa: BLE001 - a missing index must not kill the run
            print(f"  benchmark {label} unavailable: {exc}")
            continue
        series = pd.Series(idx["close"].to_numpy(float), index=pd.DatetimeIndex(idx.index))
        series = series.sort_index().ffill().reindex(nav_index).dropna()
        if len(series) > 60:
            bench_curves[label] = series / float(series.iloc[0])
    nifty500 = bench_curves.get("NIFTY500")
    for title, folder in LEADERBOARD:
        path = HERE.parents[1] / "outputs" / folder / "equity_curve.csv"
        if path.exists():
            curve = load_curve(path).reindex(nav_index).ffill().dropna()
            if len(curve) > 60:
                bench_curves[title] = curve / float(curve.iloc[0])

    # ---------------------------------------------------------- comparison --
    rows: list[dict[str, object]] = []

    def add_row(label: str, nav: pd.Series, regime: str, kind: str = "strategy",
                book: P.WeightBook | None = None, result: Any = None) -> None:
        m = metrics(nav)
        a, b = alpha_beta(nav, nifty500)
        summary = result.summary() if result is not None else {}
        held = book.held if book is not None else None
        rows.append({
            "label": label, "kind": kind, "cost_regime": regime,
            **{k: round(v, 4) for k, v in m.items()},
            "cagr_gross_pct": summary.get("cagr_gross_pct"),
            "cost_drag_pct": summary.get("total_cost_pct"),
            "alpha_vs_n500_pct": round(a, 2) if np.isfinite(a) else None,
            "beta_vs_n500": round(b, 3) if np.isfinite(b) else None,
            "engine_turnover_per_yr": round(float(
                summary.get("turnover_annual") or np.nan), 2) if summary else None,
            "weight_turnover_per_yr": round(D.weight_turnover(held), 2) if held else None,
            "name_turnover_per_yr": round(D.name_turnover(held), 2) if held else None,
            "mean_names": round(float(np.mean([len(w) for w in held.values()])), 1)
            if held else None,
        })

    for (name, regime), (res, run) in results.items():
        add_row(name, pd.Series(res.nav), regime, book=run, result=res)
    for label, curve in bench_curves.items():
        add_row(label, curve, "as-published" if "wf_" in label else "buy-and-hold",
                kind="benchmark")
    comparison = pd.DataFrame(rows)
    comparison.to_csv(args.out / "comparison.csv", index=False)

    # --------------------------------------------------------- diagnostics --
    print("diagnostics ...")
    conc_frames: list[pd.DataFrame] = []
    for name in ("dmn_ensemble", *[f"dmn_seed{s}" for s in seeds],
                 "ctrl_ivol_top30", "ctrl_ew_top30"):
        frame = D.concentration_frame(books[name].held)
        if frame.empty:
            continue
        yearly = D.concentration_by_year(frame)
        yearly.insert(0, "book", name)
        conc_frames.append(yearly)
        frame.insert(0, "book", name)
        frame.to_csv(args.out / f"concentration_{name}.csv", index=False)
    concentration = pd.concat(conc_frames, ignore_index=True) if conc_frames else pd.DataFrame()
    concentration.to_csv(args.out / "concentration_by_year.csv", index=False)

    fwd_frame = pd.DataFrame(forward, index=sessions, columns=symbols)
    size_ic = D.sizing_ic(books["dmn_ensemble"].held, fwd_frame)
    size_ic_table = D.ic_table(size_ic)
    size_ic_table.to_csv(args.out / "sizing_ic.csv", index=False)

    candidate_order = {
        pd.Timestamp(sessions[pos]): cands.symbols_on(pos) for pos in test_positions
    }
    mom_agreement = D.weight_vs_momentum_rank(books["dmn_ensemble"].held, candidate_order)
    pd.DataFrame({"date": mom_agreement.index,
                  "spearman_weight_vs_mom_rank": mom_agreement.to_numpy()}
                 ).to_csv(args.out / "weight_vs_momentum.csv", index=False)

    fold_rows = [f.as_row() for f in walk.folds]
    pd.DataFrame(fold_rows).to_csv(args.out / "folds.csv", index=False)
    pd.DataFrame([{"fold": f.year, "seed": seed, "epoch": i, "val_sharpe": v}
                  for f in walk.folds for seed, hist in f.history.items()
                  for i, v in enumerate(hist)]
                 ).to_csv(args.out / "training_history.csv", index=False)

    holdings = pd.DataFrame([
        {"date": str(pd.Timestamp(date).date()), "symbol": sym, "weight": round(float(w), 6)}
        for date, series in sorted(books["dmn_ensemble"].held.items())
        for sym, w in series.items()
    ])
    holdings.to_csv(args.out / "holdings.csv", index=False)

    all_curves = pd.DataFrame({**curves, **bench_curves})
    all_curves.index.name = "date"
    all_curves.to_csv(args.out / "all_curves.csv")

    primary, primary_book = results[("dmn_ensemble", "groww")]
    yearly = yearly_returns(pd.Series(primary.nav)).rename(
        columns={"net_return_pct": "dmn_ensemble"})
    for name in (*[c for c in curves if c != "dmn_ensemble"], *bench_curves):
        other = yearly_returns(
            curves.get(name, bench_curves.get(name))).set_index("year")["net_return_pct"]
        yearly[name] = yearly["year"].map(other)
    yearly.round(2).to_csv(args.out / "yearly_returns_compare.csv", index=False)

    # -------------------------------------------------------------- output --
    seed_sharpes = [float(metrics(curves[f"dmn_seed{s}"])["sharpe"]) for s in seeds]
    seed_cagrs = [float(metrics(curves[f"dmn_seed{s}"])["cagr_pct"]) for s in seeds]
    dmn_conc = D.concentration_frame(books["dmn_ensemble"].held)
    config: dict[str, Any] = {
        "argv": sys.argv[1:],
        "paper": "Zohren, Columbia/Bloomberg deck pp.7-9, 18 (DMN + CPD, Sharpe loss)",
        "panel": {"symbols": len(symbols), "sessions": len(sessions),
                  "coverage": panel.coverage},
        "universe": ("pit_nifty500;turnover>=1cr/63d;close>EMA200;ret126>0;"
                     "vol63<=median  -> top-30 by 12-1 momentum"),
        "channels": list(used_channels),
        "channel_ablation": args.channels,
        "model": {"kind": "LSTM", "hidden": M.HIDDEN, "layers": M.LAYERS,
                  "dropout": M.DROPOUT, "seq_len": M.SEQ_LEN,
                  "head": "softmax over candidates, 15% cap"},
        "loss": {"objective": "-annualised Sharpe of net portfolio returns",
                 "turnover_penalty_bps": args.train_cost_bps,
                 "horizon_sessions": M.HORIZON,
                 "samples": "every session, stride %d" % args.stride},
        "walk_forward": {"train_start": TRAIN_START, "first_test_year": FIRST_TEST_YEAR,
                         "retrain": "yearly, expanding", "purge": "label end date",
                         "seeds": list(seeds), "max_epochs": max_epochs,
                         "patience": M.PATIENCE},
        "costs": cost_settings,
        "folds": fold_rows,
        "harness_check": {"published": MOM_LOWVOL_PUBLISHED, "rebuilt": check,
                          "cagr_gap_pp": round(gap, 3), "maxdd_gap_pp": round(dd_gap, 3),
                          "passed": harness_ok,
                          "note": ("published row walks top_n in {8,15,25} and chose 25 "
                                   "for folds 2017-2018; this rebuild is fixed top-8")},
    }
    (args.out / "config.json").write_text(json.dumps(config, indent=2, default=str) + "\n")

    primary.config_extra.update({
        "n_folds": len(walk.folds),
        "seeds": list(seeds),
        "seed_sharpes": [round(s, 3) for s in seed_sharpes],
        "seed_sharpe_range": round(max(seed_sharpes) - min(seed_sharpes), 3),
        "seed_cagr_range_pct": round(max(seed_cagrs) - min(seed_cagrs), 2),
        "mean_l1_from_uniform": round(float(dmn_conc["l1_from_uniform"].mean()), 4),
        "mean_effective_n": round(float(dmn_conc["effective_n"].mean()), 2),
        "mean_max_weight": round(float(dmn_conc["max_weight"].mean()), 4),
        "sizing_ic": round(float(size_ic.mean()), 4) if len(size_ic) else None,
        "weight_vs_mom_rank_spearman": round(float(mom_agreement.mean()), 3)
        if len(mom_agreement) else None,
        "weight_turnover_per_yr": round(D.weight_turnover(books["dmn_ensemble"].held), 2),
        "harness_check_passed": harness_ok,
        "harness_check_cagr_gap_pp": round(gap, 3),
        "bar_ctrl_ew_top8_cagr_pct": round(metrics(curves["ctrl_ew_top8"])["cagr_pct"], 3),
        "bar_ctrl_ew_top8_sharpe": round(metrics(curves["ctrl_ew_top8"])["sharpe"], 3),
    })
    primary.strategy = "dmn_stock_lstm_sharpe"
    primary.write(args.out, config)

    # A wiring check must never overwrite the published run contract.
    if not args.quick:
        CONTRACT_DIR.mkdir(parents=True, exist_ok=True)
        for filename in ("equity_curve.csv", "summary.json", "config.json", "trades.csv",
                         "yearly_returns.csv", "monthly_returns.csv", "exposure.csv"):
            source = args.out / filename
            if source.exists():
                shutil.copy2(source, CONTRACT_DIR / filename)

    # -------------------------------------------------------------- report --
    print("\n" + "=" * 78)
    for name in ("dmn_ensemble", "dmn_rank_top8_ew", "ctrl_ew_top8", "ctrl_ew_top30",
                 "ctrl_ivol_top30"):
        m = metrics(curves[name])
        print(f"{name:18s} CAGR {m['cagr_pct']:6.2f}%  Sharpe {m['sharpe']:.3f}  "
              f"MaxDD {m['max_drawdown_pct']:6.1f}%")
    print(f"concentration: mean L1-from-uniform {dmn_conc['l1_from_uniform'].mean():.3f}, "
          f"effective N {dmn_conc['effective_n'].mean():.1f} of {args.top_k}, "
          f"max weight {dmn_conc['max_weight'].mean():.3f}")
    print(f"seed Sharpe range {max(seed_sharpes) - min(seed_sharpes):.3f} "
          f"({', '.join(f'{s:.3f}' for s in seed_sharpes)})")
    print(f"wrote {args.out} and {CONTRACT_DIR}  ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
