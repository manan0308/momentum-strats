"""Interpretability for the Momentum Transformer, following the deck's §4.

Two readings, matching pp.29-31 of the deck:

* **Attention over lags** (pp.29-30): where in the past does the model look when
  it sets this week's weights? The deck finds attention concentrating on
  momentum turning points, segmenting the series into regimes.
* **Variable importance** (p.31): which of the twelve inputs actually move the
  allocation? The original TFT reads this off its variable-selection network;
  our encoder has none, so we use permutation importance on the Sharpe of the
  resulting portfolio -- shuffle one feature across time, see how much the
  objective degrades.

Both are diagnostics computed on the blind window with an already-trained
model; nothing here feeds back into training.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import torch

from features import FEATURE_NAMES
from models import Allocator, MomentumTransformerEncoder
from train import build_windows, chain_returns, make_chain


@torch.no_grad()
def attention_by_lag(
    model: Allocator,
    cube_std: np.ndarray,
    available: np.ndarray,
    decision_idx: np.ndarray,
    seq_len: int,
    max_samples: int = 200,
) -> pd.DataFrame:
    """Average attention paid to each lag when emitting the decision-day weight.

    Returns one row per lag (0 = the decision day itself, ``seq_len-1`` = the
    oldest step in the window) with the mean attention weight across sampled
    decisions and sleeves.
    """
    if not isinstance(model.encoder, MomentumTransformerEncoder):
        raise TypeError("attention is only defined for the transformer encoder")

    idx = decision_idx
    if len(idx) > max_samples:
        idx = idx[np.linspace(0, len(idx) - 1, max_samples).astype(int)]
    x, avail = build_windows(cube_std, available, idx, seq_len)

    model.eval()
    model.encoder.last_attention = None
    model.scores(x, need_weights=True)
    attn = model.encoder.last_attention  # (B*N, seq, seq)
    if attn is None:
        raise RuntimeError("no attention captured")

    # Row seq_len-1 is the query at the decision day; columns are keys.
    last_row = attn[:, -1, :].numpy()  # (B*N, seq)
    lag = np.arange(seq_len - 1, -1, -1)  # column 0 is the oldest step
    return pd.DataFrame(
        {
            "lag_sessions": lag,
            "mean_attention": last_row.mean(axis=0),
            "std_attention": last_row.std(axis=0),
        }
    ).sort_values("lag_sessions").reset_index(drop=True)


@torch.no_grad()
def permutation_importance(
    model: Allocator,
    cube_std: np.ndarray,
    available: np.ndarray,
    returns: np.ndarray,
    decision_idx: np.ndarray,
    seq_len: int,
    cost_bps: float,
    n_repeats: int = 5,
    seed: int = 0,
) -> pd.DataFrame:
    """Drop in Sharpe when each feature is shuffled across decision dates.

    A large drop means the allocation genuinely depends on that input. Shuffling
    is done across the time axis (whole windows keep their internal structure),
    which breaks the feature's alignment with the future without destroying its
    marginal distribution.
    """
    rng = np.random.default_rng(seed)
    chain = make_chain(returns, decision_idx)
    x, avail = build_windows(cube_std, available, decision_idx, seq_len)
    avail_seq = avail.unsqueeze(1).expand(-1, seq_len, -1)

    def sharpe_of(inp: torch.Tensor) -> float:
        w = model(inp, avail_seq)[:, -1, :]
        r = chain_returns(w, chain, cost_bps)
        return float(np.sqrt(252.0) * r.mean() / (r.std(unbiased=False) + 1e-8))

    model.eval()
    base = sharpe_of(x)

    rows = []
    for f, name in enumerate(FEATURE_NAMES):
        drops = []
        for _ in range(n_repeats):
            perm = rng.permutation(x.shape[0])
            shuffled = x.clone()
            shuffled[:, :, :, f] = x[perm, :, :, f]
            drops.append(base - sharpe_of(shuffled))
        rows.append(
            {
                "feature": name,
                "sharpe_drop": round(float(np.mean(drops)), 4),
                "sharpe_drop_std": round(float(np.std(drops)), 4),
            }
        )
    out = pd.DataFrame(rows).sort_values("sharpe_drop", ascending=False)
    out["baseline_sharpe"] = round(base, 4)
    return out.reset_index(drop=True)
