"""Split the allocator's result into a cash call and a strategy-selection call.

The headline table says the models roughly match equal weight. That could mean
two very different things: they picked strategies well and held too much cash,
or they picked nothing and the only live decision was how much to de-risk.

The split here is exact by construction. Write the model's weight vector as
``w = e * v`` where ``e = 1 - w_cash`` is equity exposure and ``v`` is the risky
book renormalised to sum to 1. Then

* **cash call**    = a book holding ``e`` of the *equal-weight* six and the rest
  in cash -- the model's exposure timing with none of its sleeve picking;
* **selection call** = a book holding ``v`` fully invested -- the model's sleeve
  picking with none of its exposure timing.

Both go through the same simulator as everything else, so the numbers are
comparable to the report's headline table line for line.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from metrics import summarise
from portfolio import EXEC_LAG, execution_days, simulate, weekly_decision_days
from sleeves import SLEEVE_ORDER, load_sleeve_panel

OUT = Path(__file__).resolve().parent / "outputs"
COST_BPS = 10.0
RISKY = [s for s in SLEEVE_ORDER if s != "cash"]
I_CASH = list(SLEEVE_ORDER).index("cash")
I_RISKY = [list(SLEEVE_ORDER).index(s) for s in RISKY]


def main() -> None:
    panel = load_sleeve_panel()
    dates = panel.dates
    returns = panel.returns.to_numpy()

    dec = weekly_decision_days(dates)
    dec = dec[dec >= 62]
    blind = dec[dates[dec] >= pd.Timestamp("2020-01-01")]
    start = dates[int(blind[0]) + EXEC_LAG]
    end = dates[-1]
    bench = panel.benchmarks.loc[start:end]

    def score(w_full: np.ndarray, label: str) -> dict:
        res = simulate(w_full, returns, dates, blind, COST_BPS)
        return summarise(res.returns.loc[start:end], bench, label)

    rows = []
    for arch in ("linear", "lstm", "transformer"):
        path = OUT / f"weights_{arch}.csv"
        if not path.exists():
            continue
        w = pd.read_csv(path, parse_dates=["decision_date"]).set_index("decision_date")
        w = w[list(SLEEVE_ORDER)]

        full = np.zeros((len(dates), len(SLEEVE_ORDER)))
        full[blind] = w.to_numpy()

        equity = 1.0 - full[:, I_CASH]
        risky_sum = full[:, I_RISKY].sum(axis=1)

        # cash call: the model's exposure, spread equally over the six sleeves
        cash_call = np.zeros_like(full)
        cash_call[:, I_RISKY] = (equity / len(RISKY))[:, None]
        cash_call[:, I_CASH] = 1.0 - equity

        # selection call: the model's relative tilts, fully invested
        sel = np.zeros_like(full)
        denom = np.where(risky_sum > 1e-12, risky_sum, 1.0)
        sel[:, I_RISKY] = full[:, I_RISKY] / denom[:, None]
        # Rows the model never wrote (non-decision days, never read by the
        # simulator) would otherwise be all-zero; make them a valid book.
        sel[np.ix_(np.flatnonzero(risky_sum <= 1e-12), I_RISKY)] = 1.0 / len(RISKY)

        rows.append(score(full, f"{arch}_actual"))
        rows.append(score(cash_call, f"{arch}_cash_call_only"))
        rows.append(score(sel, f"{arch}_selection_only"))

    # Equal weight held at a *fixed* exposure. If one of these matches a model's
    # whole risk/return profile, the model's exposure timing is not timing --
    # it is a constant the model happened to learn.
    for ex in (1.00, 0.90, 0.85, 0.84, 0.80):
        fixed = np.zeros((len(dates), len(SLEEVE_ORDER)))
        fixed[:, I_RISKY] = ex / len(RISKY)
        fixed[:, I_CASH] = 1.0 - ex
        label = "equal_weight_6" if ex == 1.0 else f"equal_weight_6_at_{int(ex * 100)}pct"
        rows.append(score(fixed, label))

    tab = pd.DataFrame(rows)[["label", "cagr_pct", "sharpe", "max_drawdown_pct",
                              "alpha_NIFTY500_pct", "beta_NIFTY500"]]
    tab.to_csv(OUT / "decomposition.csv", index=False)
    print("=== cash call vs selection call (10bps, same simulator) ===")
    print(tab.round(3).to_string(index=False))

    # ------------------------------------------------- do the tilts point right?
    rets = panel.returns.loc[start:end]
    realised = pd.Series(
        {s: float(np.sqrt(252) * rets[s].mean() / rets[s].std()) for s in RISKY}
    )
    print("\n=== realised blind-window Sharpe per sleeve ===")
    print(realised.round(3).sort_values(ascending=False).to_string())

    print("\n=== does the model overweight the sleeves that did well? ===")
    print("Tilts are measured on the risky book renormalised to sum to 1, so the")
    print("cash call cannot contaminate them; neutral is 1/6 = 16.67%.")
    print("Spearman rho vs realised Sharpe: positive = the tilts pointed the right")
    print("way. n=6, so |rho| >= 0.829 is p < 0.05.")
    for arch in ("linear", "lstm", "transformer"):
        path = OUT / f"weights_{arch}.csv"
        if not path.exists():
            continue
        w = pd.read_csv(path, parse_dates=["decision_date"]).set_index("decision_date")
        share = w[RISKY].div(w[RISKY].sum(axis=1), axis=0).mean()
        rho, p = stats.spearmanr(share.to_numpy(), realised[RISKY].to_numpy())
        print(f"  {arch:<12} rho={rho:+.3f} (p={p:.2f})   "
              f"spread top-to-bottom sleeve = {100 * (share.max() - share.min()):.2f}pp   "
              f"mtf_trend (worst sleeve) = {100 * share['mtf_trend']:.2f}%   "
              f"calm_fresh (best sleeve) = {100 * share['calm_fresh']:.2f}%")

    print("\n=== how different from equal weight is the resulting curve at all? ===")
    curves = pd.read_csv(OUT / "all_curves.csv", parse_dates=["date"]).set_index("date")
    ew_r = curves["equal_weight_strategies"].pct_change().dropna()
    for arch in ("linear", "lstm", "transformer"):
        col = f"{arch}_ensemble"
        if col not in curves:
            continue
        r = curves[col].pct_change().dropna()
        common = r.index.intersection(ew_r.index)
        print(f"  {arch:<12} corr to equal-weight daily returns = "
              f"{r[common].corr(ew_r[common]):.4f}   "
              f"tracking error = {100 * (r[common] - ew_r[common]).std() * np.sqrt(252):.2f}%/yr")

    # ---------------------------------------------------------- 2025 in detail
    print("\n=== 2025: the flat year. Returns of each book ===")
    y = {}
    curves = pd.read_csv(OUT / "all_curves.csv", parse_dates=["date"]).set_index("date")
    for c in curves.columns:
        nav = curves[c]
        n25 = nav[nav.index.year == 2025]
        y[c] = 100 * (n25.iloc[-1] / n25.iloc[0] - 1)
    for k, v in sorted(y.items(), key=lambda kv: -kv[1]):
        print(f"  {k:<34} {v:+6.2f}%")


if __name__ == "__main__":
    main()
