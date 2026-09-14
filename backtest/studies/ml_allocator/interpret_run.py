"""Interpretability pass on the trained Momentum Transformer (deck §4).

Retrains the transformer on two folds -- 2025, the year the allocator got
wrong, and 2026, the most recent -- then reports where attention falls and
which inputs the allocation actually depends on.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import torch

from features import build_feature_cube, first_warm_row
from interpret import attention_by_lag, permutation_importance
from portfolio import weekly_decision_days
from sleeves import load_sleeve_panel
from train import TrainConfig, make_folds, standardise, train_one

OUT = Path(__file__).resolve().parent / "outputs"


def main() -> None:
    torch.set_num_threads(4)
    panel = load_sleeve_panel()
    cube, _, _ = build_feature_cube(panel.returns, panel.navs)
    available = panel.available.to_numpy()
    returns = panel.returns.to_numpy()
    warm = first_warm_row(cube, available)
    folds = {f.test_year: f for f in make_folds(panel.dates, warm)}

    cfg = TrainConfig(arch="transformer", max_epochs=400)
    all_dec = weekly_decision_days(panel.dates)
    all_dec = all_dec[all_dec >= cfg.seq_len - 1]

    attn_frames, imp_frames = [], []
    for year in (2025, 2026):
        fold = folds[year]
        rows = np.flatnonzero(
            (panel.dates >= fold.train_start) & (panel.dates <= fold.train_end)
        )
        cube_std = standardise(cube, rows)
        model, info = train_one(panel, cube_std, fold, cfg, seed=0)
        print(f"fold {year}: val Sharpe {info['best_val_sharpe']:+.3f}")

        test_dec = all_dec[
            (panel.dates[all_dec] >= fold.test_start)
            & (panel.dates[all_dec] <= fold.test_end)
        ]

        a = attention_by_lag(model, cube_std, available, test_dec, cfg.seq_len)
        a["fold"] = year
        attn_frames.append(a)

        imp = permutation_importance(
            model, cube_std, available, returns, test_dec, cfg.seq_len, cfg.cost_bps
        )
        imp["fold"] = year
        imp_frames.append(imp)

    attn = pd.concat(attn_frames, ignore_index=True)
    attn.to_csv(OUT / "attention_by_lag.csv", index=False)
    imp = pd.concat(imp_frames, ignore_index=True)
    imp.to_csv(OUT / "feature_importance.csv", index=False)

    print("\n=== attention mass by lag bucket (share of total) ===")
    for year, grp in attn.groupby("fold"):
        g = grp.set_index("lag_sessions")["mean_attention"]
        total = g.sum()
        buckets = {
            "0-4d": g.loc[0:4].sum(),
            "5-20d": g.loc[5:20].sum(),
            "21-41d": g.loc[21:41].sum(),
            "42-62d": g.loc[42:62].sum(),
        }
        uniform = {k: v for k, v in zip(buckets, [5, 16, 21, 21])}
        print(f"  fold {year}: " + "  ".join(
            f"{k}={v / total:5.1%} (uniform {uniform[k] / 63:.1%})"
            for k, v in buckets.items()))

    print("\n=== permutation importance: Sharpe drop when a feature is shuffled ===")
    piv = imp.pivot_table(index="feature", columns="fold", values="sharpe_drop")
    piv["mean"] = piv.mean(axis=1)
    print(piv.sort_values("mean", ascending=False).round(3).to_string())
    print(f"\nbaseline Sharpes: {imp.groupby('fold')['baseline_sharpe'].first().to_dict()}")


if __name__ == "__main__":
    main()
