"""RESEARCH LEAP 1 -- vol-targeted leverage on the champion mix.

Runs the whole study and writes it to ``backtest/outputs/wf_leap_voltarget``:

* ``equity_curve.csv``      -- the headline walk-forward levered book, futures financing
* ``all_curves.csv``        -- every variant, daily, side by side
* ``leverage_path.csv``     -- sigma_hat, sigma_target, exposure, financing, per session
* ``summary.json``          -- metrics for every variant, both windows
* ``folds.csv``             -- the blind sigma_target choice, year by year
* ``yearly_returns.csv``    -- per-calendar-year returns for the headline set
* ``drawdowns.csv``         -- the five worst drawdowns, baseline vs levered
* ``config.json``           -- every constant this run used

    python3 backtest/studies/leap_voltarget/run.py
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "backtest" / "combine"))

import blend_metrics  # noqa: E402
from blend import (  # noqa: E402
    BLEND_COST_BPS,
    CASH_RATE,
    CHAMPION_WEIGHTS,
    build_blend,
    rebalance_decision_dates,
)
from voltarget import (  # noqa: E402
    FINANCING,
    LEVERAGE_CAP,
    LEVERAGE_FLOOR,
    SIGMA_TARGET_GRID,
    VOL_SPAN,
    ex_ante_vol,
    lever,
    leverage_path,
)
from walkforward import (  # noqa: E402
    BLIND_START,
    TRAIN_START,
    blind_leverage,
    run_walkforward,
)

# Writes straight into the canonical run store. This used to write a module-local
# HERE/"outputs" and then copy 9 of its files to backtest/outputs/wf_leap_voltarget/;
# both sides were byte-identical, so the local copy was deleted on 2026-08-01 and the
# mirror step with it. backtest/outputs/ is the single run store.
OUT = REPO / "backtest" / "outputs" / "wf_leap_voltarget"
CAPITAL = 1_000_000.0   # the "what does Rs 10L become" number


def log(msg: str = "") -> None:
    print(msg, flush=True)


def nav_of(returns: pd.Series) -> pd.Series:
    return (1.0 + returns).cumprod()


def metrics_of(returns: pd.Series, start: pd.Timestamp | None = None) -> dict[str, float]:
    sub = returns if start is None else returns.loc[start:]
    return blend_metrics.performance_metrics(nav_of(sub))


def worst_drawdowns(nav: pd.Series, n: int = 5) -> pd.DataFrame:
    """The ``n`` deepest peak-to-trough episodes, non-overlapping by construction."""
    peak = nav.cummax()
    dd = nav / peak - 1.0
    episodes = []
    in_dd = False
    start = trough_date = None
    trough = 0.0
    for date, value in dd.items():
        if not in_dd and value < 0:
            in_dd, start, trough, trough_date = True, date, value, date
        elif in_dd:
            if value < trough:
                trough, trough_date = value, date
            if value >= 0:
                episodes.append((start, trough_date, date, trough))
                in_dd = False
    if in_dd:
        episodes.append((start, trough_date, dd.index[-1], trough))
    frame = pd.DataFrame(episodes, columns=["peak_date", "trough_date", "recovery_date", "depth"])
    frame["depth_pct"] = frame["depth"] * 100.0
    frame["days_to_trough"] = (frame["trough_date"] - frame["peak_date"]).dt.days
    frame["days_to_recover"] = (frame["recovery_date"] - frame["trough_date"]).dt.days
    return frame.nsmallest(n, "depth").drop(columns=["depth"]).reset_index(drop=True)


def yearly(returns: pd.Series) -> pd.Series:
    return returns.groupby(returns.index.year).apply(lambda r: (1.0 + r).prod() - 1.0) * 100.0


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    log("=" * 78)
    log("RESEARCH LEAP 1 -- vol-targeted leverage (Zohren deck p5, eq 1)")
    log("=" * 78)

    # ---------------------------------------------------------------- the book
    blend = build_blend()
    calendar = blend.dates
    decisions = rebalance_decision_dates(calendar)
    blind = calendar[calendar >= BLIND_START]

    log(f"\nblend: 55/40/5 equity/gold/cash, monthly rebalance, {BLEND_COST_BPS:.0f}bps")
    log(f"  sessions   {len(calendar)}  {calendar[0].date()} -> {calendar[-1].date()}")
    log(f"  blind      {len(blind)}  {blind[0].date()} -> {blind[-1].date()}")
    log(f"  rebalances {len(decisions)}")

    base_full = metrics_of(blend.returns)
    base_blind = metrics_of(blend.returns, BLIND_START)
    log(f"  L=1 full   CAGR {base_full['cagr_pct']:6.2f}%  Sharpe {base_full['sharpe']:.3f}  "
        f"MaxDD {base_full['max_drawdown_pct']:7.2f}%  Calmar {base_full['calmar']:.3f}  "
        f"vol {base_full['ann_vol_pct']:.2f}%")
    log(f"  L=1 blind  CAGR {base_blind['cagr_pct']:6.2f}%  Sharpe {base_blind['sharpe']:.3f}  "
        f"MaxDD {base_blind['max_drawdown_pct']:7.2f}%  Calmar {base_blind['calmar']:.3f}  "
        f"vol {base_blind['ann_vol_pct']:.2f}%")

    sigma_hat = ex_ante_vol(blend.returns, span=VOL_SPAN)
    live = sigma_hat.dropna()
    log(f"\nsigma_hat: ewm(span={VOL_SPAN}) ann., lagged 1 session; "
        f"live from {live.index[0].date()}")
    log(f"  min {live.min()*100:.2f}%  median {live.median()*100:.2f}%  max {live.max()*100:.2f}%")
    log(f"  implied raw L at 15% target: min {0.15/live.max():.2f}  max {0.15/live.min():.2f}")

    # ------------------------------------------------------------- the variants
    curves: dict[str, pd.Series] = {"baseline_L1": blend.returns.loc[blind]}
    summary: dict[str, dict] = {}
    fold_rows: list[dict] = []
    leverage_frames: dict[str, pd.Series] = {}

    cadences = {
        "monthly": dict(decision_dates=decisions, label="exposure reset at the monthly rebalance"),
        "daily": dict(decision_dates=None, label="exposure reset every session (the paper's cadence)"),
    }

    for model, cadence, selector in product(("futures", "mtf"), cadences, ("calmar", "cagr_capped")):
        rolls = decisions if FINANCING[model]["roll_bps"] > 0 else None
        spec = cadences[cadence]
        suffix = "" if selector == "calmar" else "_cagrcap"
        key = f"wf_{model}_{cadence}{suffix}"
        log(f"\n--- walk-forward: {model} / {cadence} / select_by={selector} ---")
        target_path, folds = run_walkforward(
            blend.returns, sigma_hat, model,
            decision_dates=spec["decision_dates"], roll_dates=rolls,
            select_by=selector,
        )
        lev = blind_leverage(sigma_hat, target_path, spec["decision_dates"])
        res = lever(blend.returns.loc[blind], lev, model, roll_dates=rolls)

        curves[key] = res.returns
        leverage_frames[key] = res.leverage
        summary[key] = {
            "financing_model": model,
            "financing_label": FINANCING[model]["label"],
            "cadence": cadence,
            "select_by": selector,
            "blind": metrics_of(res.returns),
            "mean_leverage": float(res.leverage.mean()),
            "median_leverage": float(res.leverage.median()),
            "pct_sessions_levered": float((res.leverage > 1.0).mean() * 100.0),
            "pct_sessions_at_cap": float((res.leverage >= LEVERAGE_CAP - 1e-9).mean() * 100.0),
            "pct_sessions_at_floor": float((res.leverage <= LEVERAGE_FLOOR + 1e-9).mean() * 100.0),
            "financing_paid_total_pct": float(res.financing_paid.sum() * 100.0),
            "cash_earned_total_pct": float(res.cash_earned.sum() * 100.0),
            "overlay_cost_total_pct": float(res.overlay_cost.sum() * 100.0),
            "sigma_targets_chosen": sorted({f.chosen_sigma_target for f in folds}),
        }
        for f in folds:
            row = asdict(f)
            row["financing_model"] = model
            row["cadence"] = cadence
            row["select_by"] = selector
            row["grid_train_calmar"] = json.dumps(
                {f"{k:.2f}": round(v, 4) for k, v in f.grid_train_calmar.items()})
            fold_rows.append(row)

        m = summary[key]["blind"]
        log("  chosen sigma_target by year: "
            + ", ".join(f"{f.test_start.year}:{f.chosen_sigma_target:.0%}" for f in folds))
        log(f"  blind CAGR {m['cagr_pct']:6.2f}%  Sharpe {m['sharpe']:.3f}  "
            f"MaxDD {m['max_drawdown_pct']:7.2f}%  Calmar {m['calmar']:.3f}  "
            f"vol {m['ann_vol_pct']:.2f}%")
        log(f"  mean L {summary[key]['mean_leverage']:.3f}  "
            f"levered {summary[key]['pct_sessions_levered']:.1f}% of sessions  "
            f"at cap {summary[key]['pct_sessions_at_cap']:.1f}%  "
            f"at floor {summary[key]['pct_sessions_at_floor']:.1f}%")
        log(f"  financing paid {summary[key]['financing_paid_total_pct']:.2f}% of NAV, "
            f"overlay trading {summary[key]['overlay_cost_total_pct']:.2f}%, "
            f"cash earned {summary[key]['cash_earned_total_pct']:.2f}%")

    # ------------------------------------------- fixed targets, no selection
    for cadence, dd in (("monthly", decisions), ("daily", None)):
        log(f"\n--- fixed sigma_target, futures financing, {cadence} cadence "
            f"(no walk-forward) ---")
        for target in SIGMA_TARGET_GRID:
            lev = leverage_path(sigma_hat, target, decision_dates=dd).loc[blind]
            res = lever(blend.returns.loc[blind], lev, "futures", roll_dates=decisions)
            key = f"fixed_{int(target*100)}_futures_{cadence}"
            curves[key] = res.returns
            m = metrics_of(res.returns)
            summary[key] = {"financing_model": "futures", "cadence": cadence,
                            "sigma_target": target, "blind": m,
                            "mean_leverage": float(res.leverage.mean())}
            log(f"  {target:.0%}: CAGR {m['cagr_pct']:6.2f}%  Sharpe {m['sharpe']:.3f}  "
                f"MaxDD {m['max_drawdown_pct']:7.2f}%  Calmar {m['calmar']:.3f}  "
                f"meanL {res.leverage.mean():.2f}")

    # ------------- is the value in the leverage, or only in the de-levering?
    log("\n--- de-lever only: same rule, cap pinned at 1.0 (never borrows) ---")
    for cadence, dd in (("monthly", decisions), ("daily", None)):
        for target in SIGMA_TARGET_GRID:
            lev = leverage_path(sigma_hat, target, cap=1.0, decision_dates=dd).loc[blind]
            res = lever(blend.returns.loc[blind], lev, "futures", roll_dates=decisions)
            key = f"delever_only_{int(target*100)}_{cadence}"
            curves[key] = res.returns
            m = metrics_of(res.returns)
            summary[key] = {"financing_model": "futures", "cadence": cadence,
                            "sigma_target": target, "leverage_cap": 1.0, "blind": m,
                            "mean_leverage": float(res.leverage.mean())}
            log(f"  {cadence:7s} {target:.0%}: CAGR {m['cagr_pct']:6.2f}%  "
                f"Sharpe {m['sharpe']:.3f}  MaxDD {m['max_drawdown_pct']:7.2f}%  "
                f"Calmar {m['calmar']:.3f}  meanL {res.leverage.mean():.2f}")

    # -------------------- is the pre-specified grid pinned at its lower edge?
    log("\n--- boundary diagnostic: what would a wider grid have chosen? ---")
    wide = (0.08, 0.10, 0.12, 0.15, 0.18, 0.22, 0.28, 0.35)
    for selector in ("calmar", "cagr_capped"):
        wide_path, wide_folds = run_walkforward(blend.returns, sigma_hat, "futures",
                                                decision_dates=decisions, roll_dates=decisions,
                                                grid=wide, select_by=selector)
        lev_wide = blind_leverage(sigma_hat, wide_path, decisions)
        res_wide = lever(blend.returns.loc[blind], lev_wide, "futures", roll_dates=decisions)
        key = f"wf_futures_monthly_wide_{selector}"
        curves[key] = res_wide.returns
        m = metrics_of(res_wide.returns)
        summary[key] = {
            "grid": list(wide), "select_by": selector, "blind": m,
            "mean_leverage": float(res_wide.leverage.mean()),
            "sigma_targets_chosen": sorted({f.chosen_sigma_target for f in wide_folds}),
            "note": "diagnostic only -- the brief pre-specified the 12/15/18/22 grid",
        }
        log(f"  select_by={selector}: "
            + ", ".join(f"{f.test_start.year}:{f.chosen_sigma_target:.0%}" for f in wide_folds))
        log(f"    CAGR {m['cagr_pct']:6.2f}%  Sharpe {m['sharpe']:.3f}  "
            f"MaxDD {m['max_drawdown_pct']:7.2f}%  Calmar {m['calmar']:.3f}  "
            f"meanL {res_wide.leverage.mean():.2f}")

    # ------------------------------- the honest futures-overlay tracking test
    log("\n--- realism check: the levered slice earns NIFTY500, not the book ---")
    target_path, _ = run_walkforward(blend.returns, sigma_hat, "futures",
                                     decision_dates=decisions, roll_dates=decisions)
    lev = blind_leverage(sigma_hat, target_path, decisions)
    res_overlay = lever(blend.returns.loc[blind], lev, "futures", roll_dates=decisions,
                        overlay_returns=blend.benchmark.loc[blind])
    curves["wf_futures_monthly_nifty_overlay"] = res_overlay.returns
    m = metrics_of(res_overlay.returns)
    summary["wf_futures_monthly_nifty_overlay"] = {
        "financing_model": "futures", "cadence": "monthly",
        "note": "levered increment earns NIFTY500, not the blend -- real overlay tracking error",
        "blind": m, "mean_leverage": float(res_overlay.leverage.mean())}
    log(f"  CAGR {m['cagr_pct']:6.2f}%  Sharpe {m['sharpe']:.3f}  "
        f"MaxDD {m['max_drawdown_pct']:7.2f}%  Calmar {m['calmar']:.3f}")

    # ------------------------------------------------------------ persistence
    summary["baseline_L1"] = {
        "financing_model": None, "cadence": None,
        "blind": base_blind, "full_period": base_full, "mean_leverage": 1.0,
    }

    all_curves = pd.DataFrame({k: nav_of(v) for k, v in curves.items()})
    all_curves.index.name = "date"
    all_curves.to_csv(OUT / "all_curves.csv")

    headline = "wf_futures_monthly"
    nav_frame = pd.DataFrame({"date": blind, "nav": nav_of(curves[headline]).to_numpy()})
    nav_frame.to_csv(OUT / "equity_curve.csv", index=False)

    lev_frame = pd.DataFrame({
        "sigma_hat": sigma_hat.loc[blind],
        "sigma_target": target_path,
    })
    for key, series in leverage_frames.items():
        lev_frame[f"L_{key}"] = series
    head = lever(blend.returns.loc[blind], leverage_frames[headline], "futures", roll_dates=decisions)
    lev_frame["financing_drag"] = head.financing_paid
    lev_frame["cash_earned"] = head.cash_earned
    lev_frame["overlay_cost"] = head.overlay_cost
    lev_frame["blend_ret"] = blend.returns.loc[blind]
    lev_frame["levered_ret"] = head.returns
    lev_frame.index.name = "date"
    lev_frame.to_csv(OUT / "leverage_path.csv")

    pd.DataFrame(fold_rows).to_csv(OUT / "folds.csv", index=False)

    year_keys = ["baseline_L1",
                 "wf_futures_monthly", "wf_futures_daily",
                 "wf_mtf_monthly", "wf_mtf_daily",
                 "wf_futures_daily_cagrcap", "wf_mtf_daily_cagrcap",
                 "fixed_22_futures_daily", "delever_only_12_daily"]
    yearly_frame = pd.DataFrame({k: yearly(curves[k]) for k in year_keys})
    yearly_frame.index.name = "year"
    yearly_frame.to_csv(OUT / "yearly_returns.csv")
    log("\n--- per-calendar-year net return, % ---")
    log(yearly_frame.round(2).to_string())

    dd_rows = []
    for key in year_keys:
        frame = worst_drawdowns(nav_of(curves[key]))
        frame.insert(0, "variant", key)
        dd_rows.append(frame)
    dd_frame = pd.concat(dd_rows, ignore_index=True)
    dd_frame.to_csv(OUT / "drawdowns.csv", index=False)
    log("\n--- five worst drawdowns per variant ---")
    log(dd_frame.round(2).to_string(index=False))

    # Crash anatomy: what exposure was carried INTO the two stress windows.
    anatomy = {}
    for label, (lo, hi) in {"covid_2020": ("2020-01-01", "2020-06-30"),
                            "stress_2025": ("2025-01-01", "2025-12-31")}.items():
        window = slice(pd.Timestamp(lo), pd.Timestamp(hi))
        if len(blend.returns.loc[window]) < 20:
            continue
        lev_w = leverage_frames[headline].loc[window]
        base_w = nav_of(blend.returns.loc[blind]).loc[window]
        lev_nav = nav_of(curves[headline]).loc[window]
        anatomy[label] = {
            "leverage_on_first_session": float(lev_w.iloc[0]),
            "max_leverage": float(lev_w.max()),
            "min_leverage": float(lev_w.min()),
            "sessions_to_reach_min_leverage": int(lev_w.to_numpy().argmin()),
            "baseline_drawdown_pct": float((base_w / base_w.cummax() - 1.0).min() * 100.0),
            "levered_drawdown_pct": float((lev_nav / lev_nav.cummax() - 1.0).min() * 100.0),
            "baseline_window_return_pct": float(base_w.iloc[-1] / base_w.iloc[0] - 1.0) * 100.0,
            "levered_window_return_pct": float(lev_nav.iloc[-1] / lev_nav.iloc[0] - 1.0) * 100.0,
        }
    summary["crash_anatomy"] = anatomy
    log("\n--- crash anatomy ---")
    log(json.dumps(anatomy, indent=2, default=float))

    # Week by week through the covid crash: the exposure carried in, against the
    # damage being done. This is the table that answers "does it de-lever in time".
    crash = slice(pd.Timestamp("2020-02-14"), pd.Timestamp("2020-04-30"))
    walk = pd.DataFrame({
        "sigma_hat_pct": (sigma_hat.loc[crash] * 100.0).round(2),
        "L_monthly": leverage_frames["wf_futures_monthly"].loc[crash].round(3),
        "L_daily": leverage_frames["wf_futures_daily"].loc[crash].round(3),
        "blend_ret_pct": (blend.returns.loc[crash] * 100.0).round(2),
    }).resample("W-FRI").agg({"sigma_hat_pct": "last", "L_monthly": "last",
                              "L_daily": "last", "blend_ret_pct": "sum"})
    walk.to_csv(OUT / "covid_leverage_walk.csv")
    log("\n--- covid 2020, weekly: exposure carried in vs damage done ---")
    log(walk.round(2).to_string())

    rupees = {k: round(CAPITAL * float(nav_of(v).iloc[-1]), 0)
              for k, v in curves.items()}
    summary["rupees_from_10L_blind"] = rupees
    log(f"\n--- Rs {CAPITAL:,.0f} invested {blind[0].date()} -> {blind[-1].date()} ---")
    for k, v in sorted(rupees.items(), key=lambda kv: -kv[1]):
        log(f"  {k:38s} Rs {v:>14,.0f}")

    config = {
        "study": "leap_voltarget",
        "mechanism": "position = sigma_target / sigma_hat (Zohren deck p5, eq 1)",
        "blend_weights": CHAMPION_WEIGHTS,
        "blend_cost_bps": BLEND_COST_BPS,
        "blend_rebalance": "monthly, decision at month-end close, executed next close",
        "cash_rate": CASH_RATE,
        "vol_span": VOL_SPAN,
        "vol_lag_sessions": 1,
        "leverage_floor": LEVERAGE_FLOOR,
        "leverage_cap": LEVERAGE_CAP,
        "sigma_target_grid": list(SIGMA_TARGET_GRID),
        "selection_metric": "calmar (ties to the lower target)",
        "train_start": str(TRAIN_START.date()),
        "blind_start": str(BLIND_START.date()),
        "window": [str(calendar[0].date()), str(calendar[-1].date())],
        "financing": FINANCING,
        "equity_source": "backtest/outputs/wf_rotate3/equity_curve.csv (blind walk-forward OOS)",
        "gold_source": "data/db/indices.parquet ETF_GOLDBEES",
        "capital": CAPITAL,
    }
    (OUT / "config.json").write_text(json.dumps(config, indent=2))
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, default=float))

    log(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
