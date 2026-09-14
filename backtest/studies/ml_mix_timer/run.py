#!/usr/bin/env python3
"""Anchored asset-mix timer: walk-forward, blind 2020-2026, verdict against the anchor.

    python3 run.py            # ~1 min CPU

THE QUESTION
------------
``results/reports/ML_ALLOCATOR_REPORT.md`` established two things. Allocating between
our own strategy sleeves is close to a no-op (they are 0.84 correlated), and an
unanchored learner collapses to equal weight and misses regime moves -- it held
11.6% gold through a +71.8% gold year. This run tests the redesign those two
findings imply: learn **only** the equity/gold/gilt/cash mix, and learn it as a
bounded deviation from the champion static blend rather than from scratch.

If there is monthly timing information in these features, the tilt collects it
and the book beats the anchor. If there is none, the tilts are noise inside a
15pp clip and the book lands on the anchor. Either outcome is a result; the
second one is the more informative, because it is the question nobody has
answered for this asset set: does *any* usable timing signal exist here.

PROTOCOL
--------
Monthly decisions, executed at the next close. Yearly retrain, expanding
window: the model that trades year Y is fit only on rows whose entire label
window closed on or before 31 Dec Y-1. Blind window 2020-01 -> 2026-07, the
same window every benchmark is measured on. Costs 10bps one-way on turnover,
re-scored at 50bps. Three seeds for the one stochastic model.
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from assets import (  # noqa: E402
    ASSETS,
    BLIND_START,
    OOS_START,
    RISKY,
    asset_windows,
    extension_inflation,
    load_asset_panel,
)
from features import (  # noqa: E402
    FEATURE_NAMES,
    build_feature_cube,
    first_warm_row,
    monthly_decision_days,
)
from metrics import summarise, yearly_returns  # noqa: E402
from models import (  # noqa: E402
    MODEL_NAMES,
    PRIMARY_MODEL,
    STOCHASTIC_MODELS,
    build_dataset,
    fit_fold,
    make_model,
    predict_scores,
    scores_to_raw_tilt,
    standardise,
)
from portfolio import EXEC_LAG, PortfolioResult, simulate  # noqa: E402
from tilts import ANCHORS, MAX_TILT, anchor_vector, apply_tilt  # noqa: E402

OUT = HERE / "outputs"
REPO = HERE.parents[2]
MIRROR = REPO / "backtest" / "outputs" / "wf_ml_mix_timer"

TEST_YEARS = tuple(range(2020, 2027))
SEEDS = (0, 1, 2)
COST_BPS = 10.0
STRESS_BPS = 50.0
PRIMARY_ANCHOR = "primary"

_LOG: list[str] = []


def log(msg: str = "") -> None:
    print(msg)
    _LOG.append(msg)


# --------------------------------------------------------------------------- #
# walk-forward
# --------------------------------------------------------------------------- #
def fold_assignment(dates: pd.DatetimeIndex, exec_dates: pd.DatetimeIndex) -> np.ndarray:
    """Which test year each monthly decision belongs to, by its *execution* date."""
    return exec_dates.year.to_numpy()


def run_walkforward(
    panel,
    cube: np.ndarray,
    dataset,
    anchor_name: str,
    model_name: str,
    seed: int,
) -> tuple[np.ndarray, pd.DataFrame]:
    """Weights for every blind decision, plus the per-decision tilt record."""
    anchor = anchor_vector(anchor_name)
    avail = panel.available.to_numpy()
    dates = panel.dates
    dec_idx = dataset.decision_idx
    dec_dates = dataset.dates
    exec_dates = dates[np.minimum(dec_idx + EXEC_LAG, len(dates) - 1)]

    weights = np.zeros((len(dates), len(ASSETS)))
    records = []

    for year in TEST_YEARS:
        cutoff = pd.Timestamp(year - 1, 12, 31)
        # A training row is admissible only if its *label window* closed on or
        # before the cutoff -- otherwise December's row peeks into January of
        # the test year.
        label_end = dec_dates[np.minimum(dataset.month + 1, len(dec_dates) - 1)]
        train_mask = label_end <= cutoff
        test_months = np.flatnonzero(
            (exec_dates.year == year) & (dec_dates <= dates[-1])
        )
        if train_mask.sum() < 20 or test_months.size == 0:
            continue

        train_x_raw = dataset.x[train_mask]
        train_x = standardise(train_x_raw, train_x_raw)
        train_y_cls = dataset.y_cls[train_mask]
        train_y_diff = dataset.y_diff[train_mask]
        # One fit per fold; every month of the year is scored by that same model.
        model = fit_fold(model_name, seed, train_x, train_y_cls, train_y_diff)

        for m in test_months:
            d = int(dec_idx[m])
            live = np.flatnonzero(avail[d] & np.isfinite(cube[d]).all(axis=-1))
            if live.size < 2:
                weights[d] = np.where(avail[d], anchor, 0.0)
                continue
            test_x = standardise(train_x_raw, cube[d, live])
            scores = predict_scores(model_name, model, test_x)
            raw = scores_to_raw_tilt(model_name, scores, live)
            w, tilt, clipped = apply_tilt(raw, anchor, avail[d], MAX_TILT)
            weights[d] = w
            records.append(
                {
                    "decision_date": dec_dates[m].date(),
                    "exec_date": exec_dates[m].date(),
                    "test_year": year,
                    "model": model_name,
                    "seed": seed,
                    "anchor": anchor_name,
                    "n_train_rows": int(train_mask.sum()),
                    **{f"w_{a}": round(float(w[i]), 6) for i, a in enumerate(ASSETS)},
                    **{f"tilt_{a}": round(float(tilt[i]), 6) for i, a in enumerate(ASSETS)},
                    "clipped": bool(clipped),
                    "tilt_l1": round(float(np.abs(tilt).sum()), 6),
                }
            )

    return weights, pd.DataFrame(records)


def blind_decisions(dataset, panel) -> np.ndarray:
    """Decision positions whose execution lands inside the blind window."""
    dates = panel.dates
    dec_idx = dataset.decision_idx
    exec_dates = dates[np.minimum(dec_idx + EXEC_LAG, len(dates) - 1)]
    keep = (exec_dates >= BLIND_START) & (exec_dates.year <= max(TEST_YEARS))
    return dec_idx[keep]


def run_book(
    weights: np.ndarray, panel, dec: np.ndarray, cost_bps: float
) -> PortfolioResult:
    return simulate(weights, panel.returns.to_numpy(), panel.dates, dec, cost_bps)


# --------------------------------------------------------------------------- #
# benchmarks -- same simulator, same cadence, same lag, same cost
# --------------------------------------------------------------------------- #
def static_weights(panel, anchor_name: str) -> np.ndarray:
    anchor = anchor_vector(anchor_name)
    avail = panel.available.to_numpy()
    w = np.where(avail, anchor, 0.0)
    return w / w.sum(axis=1, keepdims=True)


def equal_weight_risky(panel) -> np.ndarray:
    avail = panel.available.to_numpy().copy()
    risky = [ASSETS.index(a) for a in RISKY]
    w = np.zeros(avail.shape)
    live = avail[:, risky]
    w[:, risky] = live / np.clip(live.sum(axis=1, keepdims=True), 1, None)
    return w


def equal_weight_all(panel) -> np.ndarray:
    avail = panel.available.to_numpy()
    return avail / avail.sum(axis=1, keepdims=True)


def buy_and_hold(panel, series: pd.Series, start: pd.Timestamp) -> pd.Series:
    r = series.loc[start:]
    return r


def external_curve(name: str, panel, start: pd.Timestamp) -> pd.Series:
    path = REPO / "backtest" / "outputs" / name / "equity_curve.csv"
    nav = pd.read_csv(path, parse_dates=["date"]).set_index("date")["nav"].astype(float)
    nav = nav.reindex(panel.dates).ffill()
    window = nav.loc[start:]
    return window.pct_change().fillna(0.0)


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def study(extend_equity: bool, label: str) -> dict:
    log(f"\n{'=' * 78}\nSTUDY: {label}  (equity pre-2017 extension = {extend_equity})\n{'=' * 78}")

    panel = load_asset_panel(extend_equity=extend_equity)
    cube, _ = build_feature_cube(panel)
    warm = first_warm_row(cube, panel.available.to_numpy())
    dec_all = monthly_decision_days(panel.dates)
    dec_all = dec_all[dec_all >= warm]
    dataset = build_dataset(panel, cube, dec_all)

    log(f"calendar {panel.dates[0].date()} -> {panel.dates[-1].date()}  ({len(panel.dates)} sessions)")
    log(f"features warm from {panel.dates[warm].date()}; {len(dec_all)} monthly decisions; "
        f"{len(dataset.x)} pooled (month, asset) rows")

    dec = blind_decisions(dataset, panel)
    first_exec = panel.dates[dec[0] + EXEC_LAG]
    log(f"blind window: {first_exec.date()} -> {panel.dates[-1].date()}  ({len(dec)} decisions)")

    bench_rets = panel.benchmarks.loc[first_exec:]
    rows: list[dict] = []
    curves: dict[str, pd.Series] = {}
    all_records: list[pd.DataFrame] = []

    def add(name: str, rets: pd.Series, turnover: float | None = None) -> dict:
        s = summarise(rets, bench_rets, label=name)
        s["turnover_per_yr"] = round(turnover, 2) if turnover is not None else None
        rows.append(s)
        curves[name] = (1 + rets).cumprod()
        return s

    # ---- benchmarks
    for anchor_name in ANCHORS:
        res = run_book(static_weights(panel, anchor_name), panel, dec, COST_BPS)
        add(f"anchor_static_{anchor_name}", res.returns.loc[first_exec:],
            float(res.turnover.sum() / (len(res.nav.loc[first_exec:]) / 252)))
    for name, builder in (("equal_weight_risky", equal_weight_risky),
                          ("equal_weight_all4", equal_weight_all)):
        res = run_book(builder(panel), panel, dec, COST_BPS)
        add(name, res.returns.loc[first_exec:],
            float(res.turnover.sum() / (len(res.nav.loc[first_exec:]) / 252)))

    add("gold_overlay_champion", external_curve("wf_gold_overlay_ext", panel, first_exec))
    add("equity_only_rotate3", external_curve("wf_rotate3", panel, first_exec))
    for bench in panel.benchmarks.columns:
        add(f"buyhold_{bench}", panel.benchmarks[bench].loc[first_exec:])

    # ---- models
    model_results: dict[tuple[str, str], PortfolioResult] = {}
    ens_weights: dict[tuple[str, str], np.ndarray] = {}
    stress_rows: list[dict] = []
    seed_rows: list[dict] = []

    for anchor_name in ANCHORS:
        for model_name in MODEL_NAMES:
            seeds = SEEDS if model_name in STOCHASTIC_MODELS else (0,)
            seed_weights = []
            for seed in seeds:
                w, rec = run_walkforward(panel, cube, dataset, anchor_name, model_name, seed)
                seed_weights.append(w)
                all_records.append(rec)
                res = run_book(w, panel, dec, COST_BPS)
                r = res.returns.loc[first_exec:]
                seed_rows.append({
                    "anchor": anchor_name, "model": model_name, "seed": seed,
                    "sharpe": round(float(r.mean() / r.std() * np.sqrt(252)), 3),
                    "cagr_pct": round(100 * (float((1 + r).prod()) ** (252 / len(r)) - 1), 2),
                })
            # Weight-space ensemble across seeds (a single book, not an average
            # of books -- averaging NAVs would understate turnover cost).
            w_ens = np.mean(seed_weights, axis=0)
            res = run_book(w_ens, panel, dec, COST_BPS)
            key = (anchor_name, model_name)
            model_results[key] = res
            ens_weights[key] = w_ens
            name = f"mix_timer_{model_name}_{anchor_name}"
            add(name, res.returns.loc[first_exec:],
                float(res.turnover.sum() / (len(res.nav.loc[first_exec:]) / 252)))

            stress = run_book(w_ens, panel, dec, STRESS_BPS)
            sr = stress.returns.loc[first_exec:]
            stress_rows.append({
                "label": name, "sharpe_10bps": rows[-1]["sharpe"],
                "sharpe_50bps": round(float(sr.mean() / sr.std() * np.sqrt(252)), 3),
            })

    # stress for the static anchors too, so the comparison is symmetric
    for anchor_name in ANCHORS:
        res = run_book(static_weights(panel, anchor_name), panel, dec, STRESS_BPS)
        sr = res.returns.loc[first_exec:]
        base = next(r for r in rows if r["label"] == f"anchor_static_{anchor_name}")
        stress_rows.append({
            "label": f"anchor_static_{anchor_name}", "sharpe_10bps": base["sharpe"],
            "sharpe_50bps": round(float(sr.mean() / sr.std() * np.sqrt(252)), 3),
        })

    comparison = pd.DataFrame(rows).sort_values("sharpe", ascending=False)
    records = pd.concat(all_records, ignore_index=True) if all_records else pd.DataFrame()

    return {
        "panel": panel, "cube": cube, "dataset": dataset, "dec": dec,
        "first_exec": first_exec, "comparison": comparison,
        "records": records, "curves": curves, "model_results": model_results,
        "ens_weights": ens_weights,
        "stress": pd.DataFrame(stress_rows), "seeds": pd.DataFrame(seed_rows),
        "bench_rets": bench_rets, "warm": warm,
    }


# --------------------------------------------------------------------------- #
# the decisive controls: is the tilt timing, or a constant re-anchoring?
# --------------------------------------------------------------------------- #
def timing_controls(res: dict, n_shuffles: int = 200) -> pd.DataFrame:
    """Separate what the tilt earns from *being different* vs from *when it moves*.

    Two controls, both re-simulated through the identical book:

    ``frozen_mean_tilt`` -- the model's average tilt over the blind window, held
    constant at every rebalance. It is the model's static opinion with all the
    timing removed. If it scores what the model scores, the model timed nothing;
    the same book could have been written down in January 2020.

    ``shuffled`` -- the model's own monthly tilt vectors dealt out to the wrong
    months, 200 times. Same tilts, same magnitudes, same distribution, no
    correspondence to the state of the market. The model's percentile in that
    distribution is how much its *ordering* was worth.
    """
    panel, dec, first_exec = res["panel"], res["dec"], res["first_exec"]
    rets = panel.returns.to_numpy()
    avail = panel.available.to_numpy()
    rows = []

    for (anchor_name, model_name), w in res["ens_weights"].items():
        anchor = anchor_vector(anchor_name)
        tilts = w[dec] - anchor
        real = res["model_results"][(anchor_name, model_name)].returns.loc[first_exec:]
        real_sharpe = float(real.mean() / real.std() * np.sqrt(252))

        frozen = np.zeros_like(w)
        mean_tilt = tilts.mean(axis=0)
        for d in dec:
            frozen[d] = apply_tilt(mean_tilt, anchor, avail[d], MAX_TILT)[0]
        fr = run_book(frozen, panel, dec, COST_BPS).returns.loc[first_exec:]
        frozen_sharpe = float(fr.mean() / fr.std() * np.sqrt(252))

        def _cagr(r: pd.Series) -> float:
            return 100 * (float((1 + r).prod()) ** (252 / len(r)) - 1)

        rng = np.random.default_rng(20260728)
        shuffled = []
        for _ in range(n_shuffles):
            order = rng.permutation(len(dec))
            w_sh = np.zeros_like(w)
            for k, d in enumerate(dec):
                w_sh[d] = apply_tilt(tilts[order[k]], anchor, avail[d], MAX_TILT)[0]
            sh = run_book(w_sh, panel, dec, COST_BPS).returns.loc[first_exec:]
            shuffled.append(float(sh.mean() / sh.std() * np.sqrt(252)))
        shuffled = np.asarray(shuffled)

        rows.append({
            "anchor": anchor_name,
            "model": model_name,
            "sharpe_real": round(real_sharpe, 3),
            "cagr_real_pct": round(_cagr(real), 2),
            "sharpe_frozen_mean_tilt": round(frozen_sharpe, 3),
            "cagr_frozen_mean_tilt_pct": round(_cagr(fr), 2),
            "sharpe_shuffled_mean": round(float(shuffled.mean()), 3),
            "sharpe_shuffled_p5": round(float(np.percentile(shuffled, 5)), 3),
            "sharpe_shuffled_p95": round(float(np.percentile(shuffled, 95)), 3),
            "real_percentile_vs_shuffled": round(100 * float((shuffled < real_sharpe).mean()), 1),
            "mean_tilt": {a: round(float(mean_tilt[i]), 4) for i, a in enumerate(ASSETS)},
            "tilt_sd_across_months": {
                a: round(float(tilts[:, i].std()), 4) for i, a in enumerate(ASSETS)
            },
        })
    return pd.DataFrame(rows)


def diagnostics(res: dict) -> dict:
    """The tilt record: did it lean to gold in 2025 and equity in 2023, and how hard."""
    rec = res["records"]
    primary = rec[(rec["model"] == PRIMARY_MODEL) & (rec["anchor"] == PRIMARY_ANCHOR)].copy()
    primary["year"] = pd.to_datetime(primary["exec_date"]).dt.year

    by_year = primary.groupby("year")[
        [f"w_{a}" for a in ASSETS] + [f"tilt_{a}" for a in ASSETS] + ["tilt_l1"]
    ].mean().round(4)

    clip = rec.groupby(["anchor", "model"]).agg(
        months=("clipped", "size"),
        clipped_months=("clipped", "sum"),
        mean_tilt_l1=("tilt_l1", "mean"),
        max_abs_tilt=("tilt_equity", lambda s: float(np.abs(s).max())),
    )
    clip["clip_rate_pct"] = (100 * clip["clipped_months"] / clip["months"]).round(1)
    clip["mean_tilt_l1"] = clip["mean_tilt_l1"].round(4)
    return {"by_year": by_year, "clip": clip.reset_index(), "primary_months": primary}


def logistic_coefficients(res: dict) -> pd.DataFrame:
    """Fit the primary model on every admissible row and read its coefficients.

    Diagnostic only -- this fit is never traded. It answers "what did the model
    think mattered", which the previous study could only answer by permutation.
    """
    ds = res["dataset"]
    x = standardise(ds.x, ds.x)
    model = make_model("logistic", 0)
    model.fit(x, ds.y_cls)
    return (
        pd.DataFrame({"feature": FEATURE_NAMES, "coef": model.coef_[0].round(4)})
        .assign(abs_coef=lambda d: d["coef"].abs())
        .sort_values("abs_coef", ascending=False)
        .drop(columns="abs_coef")
        .reset_index(drop=True)
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    log("ANCHORED ASSET-MIX TIMER")
    log(f"assets: {', '.join(ASSETS)}   max tilt: {MAX_TILT:.0%}/asset/month")
    log(f"anchors: {ANCHORS}")
    log(f"cost {COST_BPS:.0f}bps (stress {STRESS_BPS:.0f}bps), seeds {SEEDS} for {sorted(STOCHASTIC_MODELS)}")
    log("\nequity pre-2017 extension bias (both curves, shared 2017+ window):")
    for k, v in extension_inflation().items():
        log(f"  {k:<24} {v}")

    main_res = study(extend_equity=True, label="primary (pre-2017 training extension)")
    panel = main_res["panel"]

    log("\nassets:")
    log(asset_windows(panel).to_string(index=False))
    log("\nblind-window correlations:")
    log(panel.returns.loc[BLIND_START:, list(RISKY)].corr().round(3).to_string())

    log("\n--- BLIND 2020-2026 COMPARISON (10bps) ---")
    cols = ["label", "cagr_pct", "sharpe", "sortino", "max_drawdown_pct", "calmar",
            "alpha_NIFTY500_pct", "beta_NIFTY500", "alpha_NIFTY_MIDCAP150_pct",
            "beta_NIFTY_MIDCAP150", "turnover_per_yr"]
    log(main_res["comparison"][cols].to_string(index=False))

    log("\n--- COST SENSITIVITY ---")
    log(main_res["stress"].to_string(index=False))

    log("\n--- SEED SPREAD ---")
    log(main_res["seeds"].to_string(index=False))

    diag = diagnostics(main_res)
    log(f"\n--- PRIMARY MODEL ({PRIMARY_MODEL}, anchor={PRIMARY_ANCHOR}) WEIGHTS BY YEAR ---")
    log(diag["by_year"].to_string())
    log("\n--- CLIP USAGE ---")
    log(diag["clip"].to_string(index=False))

    controls = timing_controls(main_res)
    log("\n--- TIMING CONTROLS: is the tilt timing, or a constant re-anchoring? ---")
    log(controls.to_string(index=False))

    coefs = logistic_coefficients(main_res)
    log("\n--- LOGISTIC COEFFICIENTS (full-sample diagnostic fit, never traded) ---")
    log(coefs.to_string(index=False))

    log("\n--- YEARLY RETURNS, key books ---")
    keep = [f"mix_timer_{m}_{PRIMARY_ANCHOR}" for m in MODEL_NAMES] + [
        f"anchor_static_{a}" for a in ANCHORS
    ] + ["gold_overlay_champion", "equity_only_rotate3", "equal_weight_risky",
         "buyhold_NIFTY500"]
    yearly = pd.DataFrame(
        {k: yearly_returns(main_res["curves"][k].pct_change().fillna(0.0)) * 100
         for k in keep if k in main_res["curves"]}
    ).round(2)
    log(yearly.to_string())

    # ---- robustness: no pre-2017 extension
    alt_res = study(extend_equity=False, label="robustness (OOS-only training, from 2017)")
    log("\n--- ROBUSTNESS COMPARISON (10bps, OOS-only training) ---")
    log(alt_res["comparison"][["label", "cagr_pct", "sharpe", "max_drawdown_pct",
                               "alpha_NIFTY500_pct"]].to_string(index=False))

    # ---- verdict
    primary_label = f"mix_timer_{PRIMARY_MODEL}_{PRIMARY_ANCHOR}"
    comp = main_res["comparison"].set_index("label")
    anchor_label = f"anchor_static_{PRIMARY_ANCHOR}"
    beat = {}
    for m in MODEL_NAMES:
        lab = f"mix_timer_{m}_{PRIMARY_ANCHOR}"
        beat[m] = bool(comp.loc[lab, "sharpe"] > comp.loc[anchor_label, "sharpe"])
    log("\n--- VERDICT ---")
    log(f"anchor  {anchor_label}: Sharpe {comp.loc[anchor_label, 'sharpe']}, "
        f"CAGR {comp.loc[anchor_label, 'cagr_pct']}%")
    for m in MODEL_NAMES:
        lab = f"mix_timer_{m}_{PRIMARY_ANCHOR}"
        log(f"model   {lab}: Sharpe {comp.loc[lab, 'sharpe']}, "
            f"CAGR {comp.loc[lab, 'cagr_pct']}%  -> beats anchor: {beat[m]}")

    # ---- artefacts
    primary_res = main_res["model_results"][(PRIMARY_ANCHOR, PRIMARY_MODEL)]
    first_exec = main_res["first_exec"]
    nav = primary_res.nav.loc[first_exec:]
    nav = nav / nav.iloc[0]
    gross = (1 + primary_res.returns.loc[first_exec:] + primary_res.cost_paid.loc[first_exec:]).cumprod()
    pd.DataFrame({"date": nav.index.date, "nav": nav.to_numpy(),
                  "nav_gross": gross.to_numpy()}).to_csv(OUT / "equity_curve.csv", index=False)

    summary = summarise(primary_res.returns.loc[first_exec:], main_res["bench_rets"],
                        label=primary_label)
    summary.update({
        "strategy": "ml_mix_timer_anchored",
        "mode": "portfolio-walkforward",
        "universe": "equity=wf_rotate3 OOS; gold=ETF_GOLDBEES; gilt=ETF_LTGILTBEES; cash=0%",
        "rebalance": "monthly",
        "cost_bps": COST_BPS,
        "stress_bps": STRESS_BPS,
        "anchor": ANCHORS[PRIMARY_ANCHOR],
        "max_tilt": MAX_TILT,
        "primary_model": PRIMARY_MODEL,
        "seeds": list(SEEDS),
        "beats_anchor_sharpe": beat[PRIMARY_MODEL],
        "anchor_sharpe": float(comp.loc[anchor_label, "sharpe"]),
        "anchor_cagr_pct": float(comp.loc[anchor_label, "cagr_pct"]),
        "clip_rate_pct": float(
            diag["clip"].query("anchor == @PRIMARY_ANCHOR and model == @PRIMARY_MODEL")
            ["clip_rate_pct"].iloc[0]
        ),
        "mean_tilt_l1": float(
            diag["clip"].query("anchor == @PRIMARY_ANCHOR and model == @PRIMARY_MODEL")
            ["mean_tilt_l1"].iloc[0]
        ),
        "yearly_returns_pct": {int(k): round(100 * v, 2) for k, v in
                               yearly_returns(primary_res.returns.loc[first_exec:]).items()},
    })
    ctl = controls.query("anchor == @PRIMARY_ANCHOR and model == @PRIMARY_MODEL").iloc[0]
    summary.update({
        "sharpe_frozen_mean_tilt": float(ctl["sharpe_frozen_mean_tilt"]),
        "sharpe_shuffled_mean": float(ctl["sharpe_shuffled_mean"]),
        "real_percentile_vs_shuffled": float(ctl["real_percentile_vs_shuffled"]),
    })
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, default=str))

    config = {
        "assets": list(ASSETS),
        "features": list(FEATURE_NAMES),
        "anchors": ANCHORS,
        "max_tilt": MAX_TILT,
        "models": list(MODEL_NAMES),
        "primary_model": PRIMARY_MODEL,
        "primary_anchor": PRIMARY_ANCHOR,
        "seeds": list(SEEDS),
        "cost_bps": COST_BPS,
        "stress_bps": STRESS_BPS,
        "exec_lag_sessions": EXEC_LAG,
        "rebalance": "monthly",
        "test_years": list(TEST_YEARS),
        "blind_start": str(BLIND_START.date()),
        "equity_oos_start": str(OOS_START.date()),
        "pre_2017_training_extension": "wf_rotate3/full_period_reference_curve.csv (in-sample, training rows only)",
        "extension_inflation": extension_inflation(),
    }
    (OUT / "config.json").write_text(json.dumps(config, indent=2))

    folds = []
    for year in TEST_YEARS:
        sub = diag["primary_months"].query("test_year == @year")
        if sub.empty:
            continue
        r = primary_res.returns.loc[f"{year}-01-01":f"{year}-12-31"]
        folds.append({
            "fold": year - TEST_YEARS[0] + 1,
            "test_year": year,
            "train_end": f"{year - 1}-12-31",
            "n_train_rows": int(sub["n_train_rows"].iloc[0]),
            "n_decisions": int(len(sub)),
            "oos_return_pct": round(100 * (float((1 + r).prod()) - 1), 2),
            "mean_w_equity": round(float(sub["w_equity"].mean()), 4),
            "mean_w_gold": round(float(sub["w_gold"].mean()), 4),
            "clip_rate_pct": round(100 * float(sub["clipped"].mean()), 1),
        })
    pd.DataFrame(folds).to_csv(OUT / "folds.csv", index=False)

    main_res["comparison"].to_csv(OUT / "comparison.csv", index=False)
    main_res["records"].to_csv(OUT / "weights.csv", index=False)
    diag["by_year"].to_csv(OUT / "weights_by_year.csv")
    diag["clip"].to_csv(OUT / "clip_stats.csv", index=False)
    main_res["stress"].to_csv(OUT / "cost_sensitivity.csv", index=False)
    main_res["seeds"].to_csv(OUT / "seed_spread.csv", index=False)
    coefs.to_csv(OUT / "logistic_coefficients.csv", index=False)
    controls.to_csv(OUT / "timing_controls.csv", index=False)
    alt_res["comparison"].to_csv(OUT / "comparison_oos_only_training.csv", index=False)
    yearly.to_csv(OUT / "yearly_returns.csv")
    pd.DataFrame(main_res["curves"]).to_csv(OUT / "all_curves.csv")
    asset_windows(panel).to_csv(OUT / "asset_windows.csv", index=False)

    MIRROR.mkdir(parents=True, exist_ok=True)
    for name in ("equity_curve.csv", "summary.json", "config.json", "folds.csv"):
        (MIRROR / name).write_text((OUT / name).read_text())

    (OUT / "run.log").write_text("\n".join(_LOG))
    log(f"\nartefacts -> {OUT}")
    log(f"run contract mirrored -> {MIRROR}")
    (OUT / "run.log").write_text("\n".join(_LOG))


if __name__ == "__main__":
    main()
