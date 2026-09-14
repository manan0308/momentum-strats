"""Run the whole study: train the ladder, benchmark it, write the artefacts.

    python3 run.py                 # full run, 3 archs x 3 seeds x 7 folds
    python3 run.py --seeds 0       # quick single-seed pass
    python3 run.py --archs linear  # one architecture

Everything is evaluated on one identical blind window that opens on the first
execution day of 2020 and runs to the end of the panel. Models never see it:
each test year's weights come from a model trained only on data ending the
previous December.
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from benchmarks import gold_overlay_curve, run_benchmarks
from features import FEATURE_NAMES, build_feature_cube, first_warm_row
from metrics import summarise, yearly_returns
from portfolio import EXEC_LAG, execution_days, simulate, weekly_decision_days
from sleeves import SLEEVE_ORDER, load_sleeve_panel, sleeve_windows
from train import TrainConfig, make_folds, walk_forward

HERE = Path(__file__).resolve().parent
# Default --out is the canonical run store. This was HERE/"outputs" until 2026-08-01;
# that directory held a byte-identical copy of backtest/outputs/wf_ml_allocator/ and
# was deleted. backtest/outputs/ is the single run store.
OUT = HERE.parents[2] / "backtest" / "outputs" / "wf_ml_allocator"
COST_BPS = 10.0
COST_BPS_STRESS = 50.0
PRIMARY_ARCH = "transformer"  # the deck's headline model, fixed in advance


def avg_turnover(res, n_exec: int) -> float:
    """Mean one-way turnover per rebalance, averaged over *every* execution day.

    Averaging only over the days that traded would flatter a rule that rarely
    switches: the single-sleeve benchmark reallocates fully but only 33 times in
    343 weeks, and conditioning on trading reports that as 2.0 per week.
    """
    return round(float(res.turnover.sum() / max(n_exec, 1)), 4)


def _json_safe(obj):
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        v = float(obj)
        return None if not np.isfinite(v) else v
    if isinstance(obj, float) and not np.isfinite(obj):
        return None
    if isinstance(obj, (pd.Timestamp,)):
        return str(obj.date())
    return obj


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--archs", nargs="+", default=["linear", "lstm", "transformer"])
    ap.add_argument("--seeds", nargs="+", type=int, default=[0, 1, 2])
    ap.add_argument("--max-epochs", type=int, default=400)
    ap.add_argument("--seq-len", type=int, default=63)
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()

    torch.set_num_threads(4)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    t_start = time.time()

    # ---------------------------------------------------------------- data
    panel = load_sleeve_panel()
    cube, index, feat_names = build_feature_cube(panel.returns, panel.navs)
    available = panel.available.to_numpy()
    returns = panel.returns.to_numpy()
    warm = first_warm_row(cube, available)
    folds = make_folds(panel.dates, warm)

    sleeve_windows(panel).to_csv(out_dir / "sleeve_windows.csv", index=False)

    all_dec = weekly_decision_days(panel.dates)
    all_dec = all_dec[all_dec >= args.seq_len - 1]
    blind_dec = all_dec[panel.dates[all_dec] >= pd.Timestamp("2020-01-01")]
    first_exec = int(blind_dec[0]) + EXEC_LAG
    window_start = panel.dates[first_exec]
    window_end = panel.dates[-1]
    bench_rets = panel.benchmarks.loc[window_start:window_end]
    n_exec = int(execution_days(blind_dec, len(panel.dates)).size)

    print(f"sleeves      : {list(SLEEVE_ORDER)}")
    print(f"features     : {len(feat_names)} -> {list(feat_names)}")
    print(f"warm from    : {panel.dates[warm].date()}")
    print(f"folds        : {[f.test_year for f in folds]}")
    print(f"blind window : {window_start.date()} -> {window_end.date()} "
          f"({len(panel.dates) - first_exec} sessions, {len(blind_dec)} weekly decisions)\n")

    def curve(weights: np.ndarray, cost_bps: float):
        res = simulate(weights, returns, panel.dates, blind_dec, cost_bps)
        return res, res.returns.loc[window_start:window_end]

    # ------------------------------------------------------------ benchmarks
    rows: list[dict] = []
    bench_curves: dict[str, pd.Series] = {}

    for name, res in run_benchmarks(panel, blind_dec, COST_BPS).items():
        r = res.returns.loc[window_start:window_end]
        bench_curves[name] = r
        rows.append(
            summarise(r, bench_rets, name)
            | {"kind": "benchmark", "cost_bps": COST_BPS,
               "avg_weekly_turnover": avg_turnover(res, n_exec)}
        )

    gold_nav = gold_overlay_curve(panel).loc[window_start:window_end]
    gold_r = gold_nav.pct_change().fillna(0.0)
    bench_curves["gold_overlay_champion"] = gold_r
    rows.append(
        summarise(gold_r, bench_rets, "gold_overlay_champion")
        | {"kind": "benchmark", "cost_bps": None, "avg_weekly_turnover": None}
    )

    for name in panel.benchmarks.columns:
        r = panel.benchmarks[name].loc[window_start:window_end]
        rows.append(summarise(r, bench_rets, name) | {"kind": "index", "cost_bps": None,
                                                      "avg_weekly_turnover": None})

    print("benchmarks on the blind window:")
    for row in rows:
        print(f"  {row['label']:<28} CAGR {row['cagr_pct']:>6.2f}%  Sharpe {row['sharpe']:>6.3f}"
              f"  MaxDD {row['max_drawdown_pct']:>7.2f}%")
    print()

    # ----------------------------------------------------------------- models
    all_infos: list[dict] = []
    model_curves: dict[str, pd.Series] = {}
    ensemble_weights: dict[str, np.ndarray] = {}
    seed_sharpes: dict[str, dict[int, float]] = {}

    for arch in args.archs:
        cfg = TrainConfig(arch=arch, seq_len=args.seq_len, max_epochs=args.max_epochs,
                          cost_bps=COST_BPS)
        print(f"training {arch} ...")
        per_seed, infos = walk_forward(panel, cube, folds, cfg, seeds=tuple(args.seeds))
        all_infos.extend(infos)

        seed_sharpes[arch] = {}
        stacked = []
        for seed, w in per_seed.items():
            res, r = curve(w, COST_BPS)
            model_curves[f"{arch}_seed{seed}"] = r
            s = summarise(r, bench_rets, f"{arch}_seed{seed}")
            seed_sharpes[arch][seed] = s["sharpe"]
            rows.append(s | {"kind": "model_seed", "arch": arch, "seed": seed,
                             "cost_bps": COST_BPS,
                             "avg_weekly_turnover": avg_turnover(res, n_exec)})
            stacked.append(w)

        ens = np.mean(np.stack(stacked), axis=0)
        ensemble_weights[arch] = ens
        res, r = curve(ens, COST_BPS)
        model_curves[f"{arch}_ensemble"] = r
        rows.append(
            summarise(r, bench_rets, f"{arch}_ensemble")
            | {"kind": "model_ensemble", "arch": arch, "cost_bps": COST_BPS,
               "avg_weekly_turnover": avg_turnover(res, n_exec)}
        )
        _, r50 = curve(ens, COST_BPS_STRESS)
        rows.append(
            summarise(r50, bench_rets, f"{arch}_ensemble@50bps")
            | {"kind": "model_ensemble_stress", "arch": arch, "cost_bps": COST_BPS_STRESS,
               "avg_weekly_turnover": None}
        )
        vals = list(seed_sharpes[arch].values())
        print(f"  {arch}: seed Sharpes {['%.3f' % v for v in vals]} "
              f"(mean {np.mean(vals):.3f}, range {min(vals):.3f}-{max(vals):.3f}), "
              f"ensemble {rows[-2]['sharpe']:.3f}\n")

    # 50bps stress for the benchmarks too, so the comparison stays like-for-like
    for name, res in run_benchmarks(panel, blind_dec, COST_BPS_STRESS).items():
        r = res.returns.loc[window_start:window_end]
        rows.append(summarise(r, bench_rets, f"{name}@50bps")
                    | {"kind": "benchmark_stress", "cost_bps": COST_BPS_STRESS,
                       "avg_weekly_turnover": None})

    # ---------------------------------------------------------------- outputs
    table = pd.DataFrame(rows)
    table.to_csv(out_dir / "comparison.csv", index=False)
    pd.DataFrame(all_infos).to_csv(out_dir / "training_log.csv", index=False)

    curves = pd.DataFrame({k: (1 + v).cumprod() for k, v in
                           {**bench_curves, **model_curves}.items()})
    curves.index.name = "date"
    curves.to_csv(out_dir / "all_curves.csv")

    # Run contract for the primary model (the deck's headline architecture,
    # chosen before seeing any test result -- not the best-on-test arch).
    primary = PRIMARY_ARCH if PRIMARY_ARCH in ensemble_weights else args.archs[0]
    ens_w = ensemble_weights[primary]
    res, r = curve(ens_w, COST_BPS)
    res_gross, r_gross = curve(ens_w, 0.0)

    nav = (1 + r).cumprod()
    nav_gross = (1 + r_gross).cumprod()
    pd.DataFrame({"date": nav.index, "nav": nav.to_numpy(),
                  "nav_gross": nav_gross.to_numpy()}).to_csv(
        out_dir / "equity_curve.csv", index=False)

    w_df = pd.DataFrame(ens_w[blind_dec], index=panel.dates[blind_dec],
                        columns=list(SLEEVE_ORDER))
    w_df.index.name = "decision_date"
    w_df.round(6).to_csv(out_dir / "weights.csv")

    daily_w = res.weights.loc[window_start:window_end]
    daily_w.columns = list(SLEEVE_ORDER)
    heat = daily_w.groupby(daily_w.index.year).mean().round(4)
    heat.index.name = "year"
    heat.to_csv(out_dir / "weights_by_year.csv")

    primary_row = table[table.label == f"{primary}_ensemble"].iloc[0].to_dict()
    yr = yearly_returns(r)
    summary = _json_safe({
        "strategy": f"ml_allocator_{primary}",
        "mode": "meta-allocation-walkforward",
        "start": str(window_start.date()),
        "end": str(window_end.date()),
        "universe": "9 sleeves: 6 walk-forward OOS strategy curves + GOLDBEES + LTGILTBEES + cash",
        "price_source": "backtest/outputs/wf_*/equity_curve.csv; data/db/indices.parquet",
        "cost_model": "flat",
        "cost_bps": COST_BPS,
        "cost_note": "charged on one-way turnover between sleeves at each weekly reallocation",
        "slippage_bps": 0.0,
        "rebalance_mode": "weekly",
        "n_folds": len(folds),
        "seeds": args.seeds,
        "architecture": primary,
        "seed_sharpes": seed_sharpes.get(primary, {}),
        "cagr_pct": primary_row["cagr_pct"],
        "sharpe": primary_row["sharpe"],
        "sortino": primary_row["sortino"],
        "max_drawdown_pct": primary_row["max_drawdown_pct"],
        "calmar": primary_row["calmar"],
        "ann_vol_pct": primary_row["ann_vol_pct"],
        "alpha_NIFTY500_pct": primary_row.get("alpha_NIFTY500_pct"),
        "beta_NIFTY500": primary_row.get("beta_NIFTY500"),
        "alpha_NIFTY_MIDCAP150_pct": primary_row.get("alpha_NIFTY_MIDCAP150_pct"),
        "beta_NIFTY_MIDCAP150": primary_row.get("beta_NIFTY_MIDCAP150"),
        "n_sessions": primary_row["n_sessions"],
        "yearly_returns_pct": {int(k): round(100 * v, 2) for k, v in yr.items()},
        "avg_weekly_turnover": primary_row["avg_weekly_turnover"],
        "n_trades": None,
        "win_rate_pct": None,
        "profit_factor": None,
        "exposure_avg": float(1.0 - daily_w["cash"].mean()),
    })
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2))

    config = _json_safe({
        "sleeves": list(SLEEVE_ORDER),
        "features": list(feat_names),
        "seq_len": args.seq_len,
        "archs": args.archs,
        "seeds": args.seeds,
        "train_config": asdict(TrainConfig(arch=primary, seq_len=args.seq_len,
                                           max_epochs=args.max_epochs)),
        "folds": [{"test_year": f.test_year, "train_start": str(f.train_start.date()),
                   "train_end": str(f.train_end.date()),
                   "test_start": str(f.test_start.date()),
                   "test_end": str(f.test_end.date())} for f in folds],
        "exec_lag_sessions": EXEC_LAG,
        "cost_bps": COST_BPS,
        "cost_bps_stress": COST_BPS_STRESS,
        "warm_start": str(panel.dates[warm].date()),
        "runtime_secs": round(time.time() - t_start, 1),
    })
    (out_dir / "config.json").write_text(json.dumps(config, indent=2))

    pd.DataFrame([{"fold": f.test_year, "train_start": f.train_start.date(),
                   "train_end": f.train_end.date(), "test_start": f.test_start.date(),
                   "test_end": f.test_end.date(),
                   "oos_return_pct": round(100 * yr.get(f.test_year, float("nan")), 2)}
                  for f in folds]).to_csv(out_dir / "folds.csv", index=False)

    print(f"\nwrote artefacts to {out_dir}")
    print(f"total runtime {time.time() - t_start:.0f}s")

    show = table[table.kind.isin(["benchmark", "model_ensemble", "index"])]
    cols = ["label", "cagr_pct", "sharpe", "sortino", "max_drawdown_pct", "calmar",
            "alpha_NIFTY500_pct", "beta_NIFTY500"]
    print("\n" + show[cols].to_string(index=False))


if __name__ == "__main__":
    main()
