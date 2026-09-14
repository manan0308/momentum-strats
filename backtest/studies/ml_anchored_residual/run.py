#!/usr/bin/env python3
"""Run the constrained, causal, monthly anchored-residual ML challenger."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression, Ridge

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "backtest"))

from artifact_contract import finalize_staged_run_v2, validate_run_dir  # noqa: E402
from metrics_contract import performance_metrics  # noqa: E402
from pipeline.provenance import (  # noqa: E402
    code_fingerprint,
    content_fingerprint,
    research_data_snapshot_sha256,
)
from pipeline.publication import atomic_run_directory  # noqa: E402
from research_protocol import DEFAULT_PROTOCOL  # noqa: E402
from canonical_data import DATA_GENERATION  # noqa: E402

EQUITY_RUN = REPO / "backtest/outputs/dropin_mom_lowvol_top1000_wf_g15_clean_2012_2026"
EQUITY = EQUITY_RUN / "equity_curve.csv"
# Bound once at process import.  A refresh may replace the compatibility view,
# but this study must never mix an equity sleeve with mutable index bytes.
INDICES = DATA_GENERATION.file("indices.parquet")
OUT = REPO / "backtest/outputs/wf_ml_anchored_residual_top1000_g15_clean"
CUT = pd.Timestamp("2026-07-24")
ANCHOR_EQUITY = 0.60
MAX_TILT = 0.10
COST_BPS = 10.0
STRESS_BPS = 50.0
PURGE_MONTHS = 12
PRIMARY = "ridge"
MODELS = ("ridge", "logistic", "histgb")
FEATURE_WINDOWS = (1, 3, 6, 12)


def _load() -> pd.DataFrame:
    eq = pd.read_csv(EQUITY, parse_dates=["date"]).set_index("date")["nav"].astype(float)
    idx = pd.read_parquet(INDICES, columns=["index_name", "date", "close"])
    gold = idx.loc[idx["index_name"].eq("ETF_GOLDBEES")].set_index("date")["close"].astype(float)
    gold = gold[~gold.index.duplicated(keep="last")]
    calendar = pd.DatetimeIndex(eq.index[eq.index <= CUT])
    gold = gold.reindex(calendar.union(gold.index)).ffill().reindex(calendar)
    if gold.isna().any():
        raise ValueError("gold is missing inside the G14 common window")
    panel = pd.DataFrame({"equity": eq.reindex(calendar), "gold": gold}, index=calendar)
    if panel.isna().any().any() or (panel <= 0).any().any():
        raise ValueError("bad input NAV/price values")
    return panel


def _monthly(panel: pd.DataFrame) -> pd.DataFrame:
    month_end = panel.groupby(panel.index.to_period("M")).tail(1)
    ret = month_end.pct_change()
    rows = []
    for i in range(12, len(month_end) - 1):
        rec: dict[str, object] = {"decision_date": month_end.index[i]}
        for asset in panel.columns:
            for window in FEATURE_WINDOWS:
                rec[f"{asset}_mom_{window}"] = month_end[asset].iloc[i] / month_end[asset].iloc[i-window] - 1
            daily = panel[asset].pct_change().loc[month_end.index[i-1]:month_end.index[i]].dropna()
            rec[f"{asset}_vol_1"] = float(daily.std(ddof=1) * np.sqrt(252))
            rec[f"{asset}_dd_12"] = month_end[asset].iloc[i] / month_end[asset].iloc[i-11:i+1].max() - 1
        rec["relative_mom_3"] = rec["equity_mom_3"] - rec["gold_mom_3"]
        rec["relative_mom_12"] = rec["equity_mom_12"] - rec["gold_mom_12"]
        rec["label"] = float(ret["equity"].iloc[i + 1] - ret["gold"].iloc[i + 1])
        rec["label_end"] = month_end.index[i + 1]
        rows.append(rec)
    return pd.DataFrame(rows).set_index("decision_date")


def _fit_predict(name: str, train: pd.DataFrame, x_test: np.ndarray, cols: list[str]) -> float:
    x = train[cols].to_numpy(float)
    mu, sd = x.mean(axis=0), x.std(axis=0)
    sd[sd < 1e-12] = 1.0
    xt, xs = (x - mu) / sd, (x_test - mu) / sd
    y = train["label"].to_numpy(float)
    if name == "ridge":
        with np.errstate(all="ignore"):
            model = Ridge(alpha=20.0).fit(xt, y)
            return float(model.predict(xs)[0])
    yc = (y > 0).astype(int)
    if np.unique(yc).size < 2:
        return 0.0
    if name == "logistic":
        with np.errstate(all="ignore"):
            model = LogisticRegression(C=0.05, max_iter=5000).fit(xt, yc)
            return float(model.predict_proba(xs)[0, 1] - 0.5)
    with np.errstate(all="ignore"):
        model = HistGradientBoostingRegressor(
            max_depth=2, max_iter=100, learning_rate=0.04,
            min_samples_leaf=12, l2_regularization=5.0, random_state=20260812,
        ).fit(xt, y)
        return float(model.predict(xs)[0])


def _targets(panel: pd.DataFrame, monthly: pd.DataFrame, model: str) -> pd.Series:
    cols = [c for c in monthly.columns if c not in {"label", "label_end"}]
    target = pd.Series(np.nan, index=panel.index, dtype=float)
    years = sorted(set(monthly.index.year))
    for year in years:
        cutoff = pd.Timestamp(year - 2, 12, 31)  # one complete-year embargo
        train = monthly.loc[monthly["label_end"] <= cutoff]
        test = monthly.loc[monthly.index.year == year]
        if len(train) < 36:
            continue
        for date, row in test.iterrows():
            score = _fit_predict(model, train, row[cols].to_numpy(float)[None, :], cols)
            # Conservative fixed gains; the hard clip is the final risk bound.
            raw = score * (1.0 if model == "logistic" else 2.0)
            target.loc[date] = float(np.clip(ANCHOR_EQUITY + raw, ANCHOR_EQUITY - MAX_TILT, ANCHOR_EQUITY + MAX_TILT))
    return target


def _momentum_control(panel: pd.DataFrame, monthly: pd.DataFrame) -> pd.Series:
    target = pd.Series(np.nan, index=panel.index, dtype=float)
    score = monthly["relative_mom_12"]
    target.loc[score.index] = np.where(score >= 0, ANCHOR_EQUITY + MAX_TILT, ANCHOR_EQUITY - MAX_TILT)
    return target


def _static(panel: pd.DataFrame) -> pd.Series:
    target = pd.Series(np.nan, index=panel.index, dtype=float)
    target.loc[panel.groupby(panel.index.to_period("M")).tail(1).index] = ANCHOR_EQUITY
    return target


def _simulate(panel: pd.DataFrame, target: pd.Series, cost_bps: float) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    rets = panel.pct_change().fillna(0.0)
    nav_net = nav_gross = 1.0
    w = np.zeros(2, dtype=float)
    pending: float | None = ANCHOR_EQUITY
    started = False
    net, gross, rows = [], [], []
    for position, date in enumerate(panel.index):
        if started:
            grown = w * (1.0 + rets.loc[date].to_numpy(float))
            g = float(grown.sum())
            w = grown / g
            nav_gross *= g
            nav_net *= g
        turnover = cost = 0.0
        if pending is not None and position > 0:
            desired = np.array([pending, 1.0 - pending])
            turnover = float(np.abs(desired - w).sum())
            cost = turnover * cost_bps / 1e4
            nav_net *= 1.0 - cost
            w = desired
            pending = None
            started = True
        value = target.loc[date]
        if np.isfinite(value):
            pending = float(value)
        net.append(nav_net)
        gross.append(nav_gross)
        rows.append({"date": date.date(), "weight_equity": w[0], "weight_gold": w[1], "turnover": turnover, "cost_fraction": cost})
    return pd.Series(net, index=panel.index), pd.Series(gross, index=panel.index), pd.DataFrame(rows)


def _summary(nav: pd.Series) -> dict[str, float]:
    return performance_metrics(nav)


def run() -> dict[str, object]:
    panel = _load()
    monthly = _monthly(panel)
    targets = {name: _targets(panel, monthly, name) for name in MODELS}
    targets.update({"static_60_40": _static(panel), "momentum_12m_rule": _momentum_control(panel, monthly)})
    first = max(pd.Timestamp("2017-01-02"), min(s.dropna().index.min() for s in targets.values() if not s.dropna().empty))
    rows, curves, details, stresses = [], {}, {}, []
    for name, target in targets.items():
        nav, gross, detail = _simulate(panel, target, COST_BPS)
        nav, gross = nav.loc[first:] / nav.loc[first], gross.loc[first:] / gross.loc[first]
        metric = _summary(nav); metric.update({"label": name, "turnover_per_year": float(detail.loc[pd.to_datetime(detail["date"]) >= first, "turnover"].sum() / ((nav.index[-1] - nav.index[0]).days / 365.25))})
        rows.append(metric); curves[name] = nav; details[name] = detail
        stress_nav, _, _ = _simulate(panel, target, STRESS_BPS)
        stress_nav = stress_nav.loc[first:] / stress_nav.loc[first]
        stresses.append({"label": name, "sharpe_10bps": metric["sharpe"], "sharpe_50bps": _summary(stress_nav)["sharpe"]})
    return {"panel": panel, "monthly": monthly, "targets": targets, "rows": pd.DataFrame(rows), "curves": pd.DataFrame(curves), "details": details, "stress": pd.DataFrame(stresses), "first": first}


def main() -> None:
    DEFAULT_PROTOCOL.validate_window("2012-01-02", CUT, purpose="research")
    equity_summary = json.loads((EQUITY_RUN / "summary.json").read_text())
    if equity_summary.get("artifact_contract_version") != 2:
        raise RuntimeError("equity sleeve must be a strict-v2 run")
    if equity_summary.get("data_generation_id") != DATA_GENERATION.generation_id:
        raise RuntimeError("equity sleeve and bound index generation do not match")
    if equity_summary.get("data_manifest_sha256") != DATA_GENERATION.manifest_sha256:
        raise RuntimeError("equity sleeve and bound data manifest do not match")
    if pd.Timestamp(equity_summary.get("end")) != CUT:
        raise RuntimeError("equity sleeve must end exactly at the research cutoff")
    result = run()
    rows = result["rows"].sort_values("sharpe", ascending=False)
    primary = rows.set_index("label").loc[PRIMARY]
    static = rows.set_index("label").loc["static_60_40"]
    code = code_fingerprint([HERE])
    data = content_fingerprint({"equity_curve": EQUITY, "indices": INDICES})
    research_data_sha = research_data_snapshot_sha256([EQUITY, INDICES], CUT)
    config = {
        "artifact_contract_version": 2, "run_type": "study_aggregate",
        "strategy": "ml_anchored_residual_top1000_g15_clean", "mode": "portfolio-walkforward",
        "research_label": "fold-causal, research-selected challenger; never untouched",
        "research_protocol": DEFAULT_PROTOCOL.metadata(), "universe": "top1000",
        "data_generation_id": DATA_GENERATION.generation_id,
        "data_manifest_sha256": DATA_GENERATION.manifest_sha256,
        "data_generation_legacy": DATA_GENERATION.legacy,
        "equity_sleeve": str(EQUITY.relative_to(REPO)), "gold_source": "ETF_GOLDBEES",
        "anchor": {"equity": ANCHOR_EQUITY, "gold": 1 - ANCHOR_EQUITY},
        "max_tilt": MAX_TILT, "cost_bps": COST_BPS, "stress_bps": STRESS_BPS,
        "rebalance": "monthly", "execution": "next session", "retrain": "yearly expanding",
        "purge_months": PURGE_MONTHS, "primary_model": PRIMARY, "models": list(MODELS),
        "feature_windows_months": list(FEATURE_WINDOWS), "code_provenance": code,
        "source_file_provenance": data, "research_data_cutoff": str(CUT.date()),
        "research_data_sha256": research_data_sha,
    }
    summary = {
        "artifact_contract_version": 2, "run_type": "study_aggregate",
        "strategy": config["strategy"], "mode": config["mode"], "start": str(result["curves"].index.min().date()),
        "end": str(result["curves"].index.max().date()), "universe": "top1000",
        "data_generation_id": DATA_GENERATION.generation_id,
        "data_manifest_sha256": DATA_GENERATION.manifest_sha256,
        "data_generation_legacy": DATA_GENERATION.legacy,
        "research_label": config["research_label"], "primary_model": PRIMARY,
        "cagr_pct": float(primary.cagr_pct), "sharpe": float(primary.sharpe),
        "max_drawdown_pct": float(primary.max_drawdown_pct),
        "beats_static_after_costs": bool(primary.sharpe > static.sharpe),
        "static_control": {"cagr_pct": float(static.cagr_pct), "sharpe": float(static.sharpe), "max_drawdown_pct": float(static.max_drawdown_pct)},
        "code_sha256": code["aggregate_sha256"], "data_sha256": research_data_sha,
    }
    log = rows.to_string(index=False) + "\n\n" + result["stress"].to_string(index=False) + "\n"
    with atomic_run_directory(OUT) as stage:
        result["curves"].rename_axis("date").reset_index().to_csv(stage / "all_curves.csv", index=False)
        result["curves"][[PRIMARY]].rename(columns={PRIMARY: "nav"}).rename_axis("date").reset_index().to_csv(stage / "equity_curve.csv", index=False)
        rows.to_csv(stage / "comparison.csv", index=False)
        result["stress"].to_csv(stage / "cost_sensitivity.csv", index=False)
        result["details"][PRIMARY].to_csv(stage / "weights.csv", index=False)
        (stage / "config.json").write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")
        (stage / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
        (stage / "run.log").write_text(log)
        finalize_staged_run_v2(stage, "study_aggregate", producer="backtest/studies/ml_anchored_residual/run.py", metadata={"research_label": config["research_label"]})
        report = validate_run_dir(stage, "study_aggregate", compatibility="strict")
        if not report.ok:
            raise RuntimeError(report.errors)
    print(log)
    print(f"published strict-v2 artifacts -> {OUT}")


if __name__ == "__main__":
    main()
