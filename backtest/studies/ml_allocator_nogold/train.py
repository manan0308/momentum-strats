"""Walk-forward training of the allocator, in the spirit of the deck's p.19.

Expanding training window, retrained every year, blind-tested on the following
year, folds stitched into one continuous out-of-sample curve. A 90/10
chronological train/validation split drives early stopping on validation
Sharpe, and each fold is run for several seeds because the deck (p.28)
is explicit that a single run is not a result.

The objective is the deck's equation (2) -- negative annualised Sharpe -- of the
*allocated portfolio net of switching costs*, computed by exactly the same
arithmetic as ``portfolio.simulate``. Training therefore optimises the policy
that is actually deployed: weekly decisions, two-session execution lag, drift
between rebalances, turnover charged on every reallocation.
"""

from __future__ import annotations

import copy
import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import torch

from features import build_feature_cube, first_warm_row
from models import Allocator, AllocatorConfig
from portfolio import (
    EXEC_LAG,
    execution_days,
    segment_layout,
    segment_growth,
    weekly_decision_days,
)
from sleeves import SleevePanel

WINSOR = 5.0
SEQ_LEN = 63
TRAIN_COST_BPS = 10.0


@dataclass
class TrainConfig:
    arch: str = "transformer"
    seq_len: int = SEQ_LEN
    d_model: int = 16
    n_heads: int = 2
    n_blocks: int = 1
    dropout: float = 0.3
    cap: float = 0.5
    lr: float = 3e-3
    weight_decay: float = 1e-4
    max_epochs: int = 400
    patience: int = 60
    val_frac: float = 0.10
    cost_bps: float = TRAIN_COST_BPS
    max_grad_norm: float = 1.0


@dataclass
class FoldSpec:
    test_year: int
    train_start: pd.Timestamp
    train_end: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp


@dataclass
class Chain:
    """One contiguous stretch of weekly decisions and the arithmetic to price it."""

    decision_idx: np.ndarray
    exec_idx: np.ndarray
    seg_id_t: torch.Tensor
    gross_t: torch.Tensor
    traded: np.ndarray
    prev_same_seg: np.ndarray
    n_days: int


def make_folds(
    dates: pd.DatetimeIndex,
    warm_row: int,
    first_test_year: int = 2020,
    last_test_year: int = 2026,
) -> list[FoldSpec]:
    train_start = dates[warm_row]
    folds = []
    for year in range(first_test_year, last_test_year + 1):
        test_start = pd.Timestamp(f"{year}-01-01")
        test_end = min(pd.Timestamp(f"{year}-12-31"), dates.max())
        if test_start > dates.max():
            break
        folds.append(
            FoldSpec(
                test_year=year,
                train_start=train_start,
                train_end=pd.Timestamp(f"{year - 1}-12-31"),
                test_start=test_start,
                test_end=test_end,
            )
        )
    return folds


def standardise(cube: np.ndarray, train_rows: np.ndarray) -> np.ndarray:
    """Z-score every feature using training rows only, then winsorise.

    Statistics are pooled over (time, sleeve) exactly as in the DMN reference
    implementation, so one sleeve's scale cannot dominate the encoder.
    """
    train_slice = cube[train_rows]
    mean = np.nanmean(train_slice, axis=(0, 1))
    std = np.nanstd(train_slice, axis=(0, 1))
    std = np.where(std < 1e-8, 1.0, std)
    out = np.clip((cube - mean) / std, -WINSOR, WINSOR)
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)


def build_windows(
    cube_std: np.ndarray,
    available: np.ndarray,
    decision_idx: np.ndarray,
    seq_len: int,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Trailing ``seq_len`` feature windows ending on each decision day.

    Returns ``x`` of shape ``(K, seq_len, N, F)`` and the availability of every
    sleeve on each decision day, ``(K, N)``.
    """
    offsets = np.arange(-seq_len + 1, 1)
    rows = decision_idx[:, None] + offsets[None, :]  # (K, seq_len)
    if rows.min() < 0:
        raise ValueError("a decision day has less than seq_len history")
    x = cube_std[rows]  # (K, seq_len, N, F)
    avail = available[decision_idx]  # (K, N)
    return (
        torch.from_numpy(np.ascontiguousarray(x)).float(),
        torch.from_numpy(np.ascontiguousarray(avail)).bool(),
    )


def make_chain(returns: np.ndarray, decision_idx: np.ndarray, lag: int = EXEC_LAG) -> Chain:
    """Precompute the weight-independent half of the portfolio arithmetic."""
    n_days = returns.shape[0]
    exec_idx = execution_days(decision_idx, n_days, lag)
    if exec_idx.size < 2:
        raise ValueError("chain needs at least two execution days")
    seg_id, seg_start = segment_layout(n_days, exec_idx)
    gross = segment_growth(returns, seg_start)
    traded = seg_id >= 0
    prev_same_seg = np.zeros(n_days, dtype=bool)
    prev_same_seg[1:] = traded[1:] & (seg_id[1:] == seg_id[:-1])
    return Chain(
        decision_idx=decision_idx[: exec_idx.size],
        exec_idx=exec_idx,
        seg_id_t=torch.from_numpy(np.clip(seg_id, 0, None)).long(),
        gross_t=torch.from_numpy(gross).float(),
        traded=traded,
        prev_same_seg=prev_same_seg,
        n_days=n_days,
    )


def chain_returns(weights: torch.Tensor, chain: Chain, cost_bps: float) -> torch.Tensor:
    """Daily net portfolio returns from ``(K, N)`` target weights.

    Mirrors ``portfolio.simulate`` term for term; ``tests.py`` asserts the two
    agree to floating-point noise on real data.
    """
    # A decision whose execution day falls past the end of the window never
    # trades, so it carries no weight and no gradient.
    weights = weights[: chain.exec_idx.size]
    traded = torch.from_numpy(chain.traded)
    w_seg = weights[chain.seg_id_t]  # (T, N)
    g = (w_seg * chain.gross_t).sum(dim=-1)
    g = torch.where(traded, g, torch.ones_like(g))

    g_prev = torch.ones_like(g)
    prev_idx = np.flatnonzero(chain.prev_same_seg)
    if prev_idx.size:
        g_prev = g_prev.clone()
        g_prev[torch.from_numpy(prev_idx)] = g[torch.from_numpy(prev_idx - 1)]
    daily = torch.where(traded, g / g_prev - 1.0, torch.zeros_like(g))

    drifted = w_seg * chain.gross_t / g.unsqueeze(-1).clamp(min=1e-9)
    e = chain.exec_idx
    turnover = torch.zeros(chain.n_days)
    later = torch.abs(weights[1:] - drifted[e[1:]]).sum(dim=-1)
    turnover = turnover.clone()
    turnover[torch.from_numpy(e[1:])] = later
    turnover[int(e[0])] = weights[0].abs().sum()

    cost = turnover * (cost_bps / 1e4)
    step = (1.0 + daily) * (1.0 - cost)
    start = int(e[0])
    return step[start:] - 1.0


def train_one(
    panel: SleevePanel,
    cube_std: np.ndarray,
    fold: FoldSpec,
    cfg: TrainConfig,
    seed: int,
    verbose: bool = False,
) -> tuple[Allocator, dict]:
    """Fit one architecture on one fold with one seed; early stop on val Sharpe."""
    torch.manual_seed(seed)
    np.random.seed(seed)

    dates = panel.dates
    returns = panel.returns.to_numpy()
    available = panel.available.to_numpy()

    all_dec = weekly_decision_days(dates)
    all_dec = all_dec[all_dec >= cfg.seq_len - 1]
    in_train = (dates[all_dec] >= fold.train_start) & (dates[all_dec] <= fold.train_end)
    train_dec = all_dec[in_train]
    if train_dec.size < 60:
        raise ValueError(f"fold {fold.test_year}: only {train_dec.size} training decisions")

    n_val = max(12, int(round(cfg.val_frac * train_dec.size)))
    fit_dec, val_dec = train_dec[:-n_val], train_dec[-n_val:]

    x_fit, avail_fit = build_windows(cube_std, available, fit_dec, cfg.seq_len)
    x_val, avail_val = build_windows(cube_std, available, val_dec, cfg.seq_len)
    chain_fit = make_chain(returns, fit_dec)
    chain_val = make_chain(returns, val_dec)

    model = Allocator(
        AllocatorConfig(
            arch=cfg.arch,
            n_features=cube_std.shape[-1],
            d_model=cfg.d_model,
            n_heads=cfg.n_heads,
            n_blocks=cfg.n_blocks,
            dropout=cfg.dropout,
            cap=cfg.cap,
        )
    )
    opt = torch.optim.Adam(model.parameters(), lr=cfg.lr, weight_decay=cfg.weight_decay)

    def sharpe_of(chain_ret: torch.Tensor) -> torch.Tensor:
        return np.sqrt(252.0) * chain_ret.mean() / (chain_ret.std(unbiased=False) + 1e-8)

    best_val = -np.inf
    best_state = copy.deepcopy(model.state_dict())
    best_epoch = -1
    history = []

    for epoch in range(cfg.max_epochs):
        model.train()
        opt.zero_grad()
        # The model emits a weight at every step of the window; the decision is
        # the last one, which is the only position with a full history.
        w = model(x_fit, avail_fit.unsqueeze(1).expand(-1, cfg.seq_len, -1))[:, -1, :]
        rets = chain_returns(w, chain_fit, cfg.cost_bps)
        loss = -sharpe_of(rets)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), cfg.max_grad_norm)
        opt.step()

        model.eval()
        with torch.no_grad():
            wv = model(x_val, avail_val.unsqueeze(1).expand(-1, cfg.seq_len, -1))[:, -1, :]
            val_sharpe = float(sharpe_of(chain_returns(wv, chain_val, cfg.cost_bps)))
        history.append({"epoch": epoch, "train_sharpe": -float(loss), "val_sharpe": val_sharpe})

        if val_sharpe > best_val:
            best_val, best_epoch = val_sharpe, epoch
            best_state = copy.deepcopy(model.state_dict())
        elif epoch - best_epoch >= cfg.patience:
            break
        if verbose and epoch % 50 == 0:
            print(f"    ep{epoch:>4} train={-float(loss):+.3f} val={val_sharpe:+.3f}")

    model.load_state_dict(best_state)
    model.eval()
    info = {
        "fold": fold.test_year,
        "seed": seed,
        "arch": cfg.arch,
        "n_train_decisions": int(fit_dec.size),
        "n_val_decisions": int(val_dec.size),
        "epochs_run": len(history),
        "best_epoch": best_epoch,
        "best_val_sharpe": round(best_val, 4),
        "train_sharpe_at_best": round(history[best_epoch]["train_sharpe"], 4),
        "n_params": model.n_params(),
    }
    return model, info


@torch.no_grad()
def predict_weights(
    model: Allocator,
    cube_std: np.ndarray,
    available: np.ndarray,
    decision_idx: np.ndarray,
    seq_len: int,
) -> np.ndarray:
    """Weights the model would have set on each decision day, ``(K, N)``."""
    x, avail = build_windows(cube_std, available, decision_idx, seq_len)
    model.eval()
    w = model(x, avail.unsqueeze(1).expand(-1, seq_len, -1))[:, -1, :]
    return w.numpy()


def walk_forward(
    panel: SleevePanel,
    cube: np.ndarray,
    folds: list[FoldSpec],
    cfg: TrainConfig,
    seeds: tuple[int, ...] = (0, 1, 2),
    verbose: bool = True,
) -> tuple[dict[int, np.ndarray], list[dict]]:
    """Train every fold and seed; return per-seed weights over the blind window.

    The returned array for each seed spans the whole date index, filled only on
    the decision days that fall inside some fold's test window. Weights for a
    test year come only from the model trained on data ending before that year.
    """
    dates = panel.dates
    available = panel.available.to_numpy()
    all_dec = weekly_decision_days(dates)
    all_dec = all_dec[all_dec >= cfg.seq_len - 1]

    per_seed = {s: np.zeros((len(dates), panel.returns.shape[1])) for s in seeds}
    infos: list[dict] = []

    for fold in folds:
        train_rows = np.flatnonzero(
            (dates >= fold.train_start) & (dates <= fold.train_end)
        )
        cube_std = standardise(cube, train_rows)

        mask = (dates[all_dec] >= fold.test_start) & (dates[all_dec] <= fold.test_end)
        test_dec = all_dec[mask]
        if test_dec.size == 0:
            continue

        for seed in seeds:
            t0 = time.time()
            model, info = train_one(panel, cube_std, fold, cfg, seed)
            w = predict_weights(model, cube_std, available, test_dec, cfg.seq_len)
            per_seed[seed][test_dec] = w
            info["secs"] = round(time.time() - t0, 1)
            info["n_test_decisions"] = int(test_dec.size)
            infos.append(info)
            if verbose:
                print(
                    f"  {cfg.arch:<11} fold {fold.test_year} seed {seed}: "
                    f"val={info['best_val_sharpe']:+.3f} "
                    f"ep={info['best_epoch']}/{info['epochs_run']} "
                    f"({info['secs']}s)"
                )
    return per_seed, infos
