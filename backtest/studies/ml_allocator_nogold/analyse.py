"""Read the run artefacts and print every number the report quotes.

Purely descriptive -- it re-fits nothing and re-simulates nothing. Run after
``run.py``. Everything printed here is sourced from ``outputs/``, so a claim in
``results/reports/ML_ALLOCATOR_NOGOLD_REPORT.md`` can be traced back to one line of this
file.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from sleeves import SLEEVE_ORDER, load_sleeve_panel

OUT = Path(__file__).resolve().parent / "outputs"
RISKY = [s for s in SLEEVE_ORDER if s != "cash"]


def yearly_from_curve(nav: pd.Series) -> pd.Series:
    return nav.groupby(nav.index.year).last() / nav.groupby(nav.index.year).first() - 1.0


def main() -> None:
    panel = load_sleeve_panel()
    curves = pd.read_csv(OUT / "all_curves.csv", parse_dates=["date"]).set_index("date")
    start, end = curves.index.min(), curves.index.max()

    print(f"blind window: {start.date()} -> {end.date()}  ({len(curves)} sessions)\n")

    # ---------------------------------------------------------------- sleeves
    rets = panel.returns.loc[start:end]
    print("=== sleeve returns by year (%) on the blind window ===")
    yr = rets.groupby(rets.index.year).apply(lambda g: (1 + g).prod() - 1) * 100
    print(yr.round(1).to_string())

    print("\n=== sleeve stats on the blind window ===")
    stats = pd.DataFrame({
        "cagr_pct": 100 * ((1 + rets).prod() ** (252 / len(rets)) - 1),
        "vol_pct": 100 * rets.std() * np.sqrt(252),
        "sharpe": np.sqrt(252) * rets.mean() / rets.std().replace(0, np.nan),
        "maxdd_pct": 100 * ((1 + rets).cumprod() / (1 + rets).cumprod().cummax() - 1).min(),
    })
    print(stats.round(3).to_string())

    print("\n=== pairwise correlation, six strategy sleeves ===")
    corr = rets[RISKY].corr()
    print(corr.round(3).to_string())
    off = corr.to_numpy()[np.triu_indices(len(RISKY), k=1)]
    print(f"\nmean off-diagonal correlation: {off.mean():.3f}  "
          f"(min {off.min():.3f}, max {off.max():.3f})")

    # ------------------------------------------------------------ conviction
    conv = pd.read_csv(OUT / "conviction.csv")
    print("\n=== conviction (L1 from the 1/7 neutral book) ===")
    print(conv.to_string(index=False))

    # -------------------------------------------------------------- weights
    for arch in ("linear", "lstm", "transformer"):
        path = OUT / f"weights_by_year_{arch}.csv"
        if not path.exists():
            continue
        w = pd.read_csv(path).set_index("year")
        print(f"\n=== {arch}: mean weight by year (%) ===")
        print((100 * w).round(1).to_string())
        print(f"  equal weight = {100/len(SLEEVE_ORDER):.1f}%   "
              f"mtf_trend avg over window = {100 * w['mtf_trend'].mean():.1f}%")

    print("\n=== transformer: monthly weights during 2025 (%) ===")
    m = pd.read_csv(OUT / "weights_monthly_transformer.csv").set_index("month")
    print((100 * m[m.index.str.startswith("2025")]).round(1).to_string())

    # ------------------------------------------------- portfolio yearly rets
    print("\n=== yearly returns (%) of every reported curve ===")
    yrs = pd.DataFrame({c: yearly_from_curve(curves[c]) for c in curves.columns}).T
    print((100 * yrs).round(1).to_string())

    # ------------------------------------------------- headline comparison
    cmp = pd.read_csv(OUT / "comparison.csv")
    show = cmp[cmp.kind.isin(["benchmark", "model_ensemble", "index", "sleeve"])]
    print("\n=== headline table ===")
    print(show[["label", "kind", "cagr_pct", "sharpe", "sortino", "max_drawdown_pct",
                "calmar", "alpha_NIFTY500_pct", "beta_NIFTY500",
                "alpha_NIFTY_MIDCAP150_pct", "avg_weekly_turnover"]]
          .sort_values("sharpe", ascending=False).to_string(index=False))

    print("\n=== 10bps vs 50bps ===")
    base = cmp[cmp.kind.isin(["benchmark", "model_ensemble"])].set_index("label")["sharpe"]
    stress = cmp[cmp.kind.isin(["benchmark_stress", "model_ensemble_stress"])]
    stress = stress.assign(label=stress.label.str.replace("@50bps", "", regex=False))
    stress = stress.set_index("label")["sharpe"]
    both = pd.DataFrame({"sharpe_10bps": base, "sharpe_50bps": stress}).dropna()
    both["delta"] = both.sharpe_50bps - both.sharpe_10bps
    print(both.round(3).sort_values("sharpe_10bps", ascending=False).to_string())

    print("\n=== seed dispersion ===")
    seeds = cmp[cmp.kind == "model_seed"]
    print(seeds.pivot_table(index="arch", columns="seed", values="sharpe").round(3).to_string())

    # ---------------------------------------------- 2025 detail (cash usage)
    print("\n=== 2025: did anything move to cash? ===")
    for arch in ("linear", "lstm", "transformer"):
        p = OUT / f"weights_{arch}.csv"
        if not p.exists():
            continue
        w = pd.read_csv(p, parse_dates=["decision_date"]).set_index("decision_date")
        w25 = w[w.index.year == 2025]
        print(f"  {arch:<12} mean cash {100*w25['cash'].mean():5.1f}%  "
              f"max cash {100*w25['cash'].max():5.1f}%  "
              f"max any sleeve {100*w25[RISKY].max().max():5.1f}%")


if __name__ == "__main__":
    main()
