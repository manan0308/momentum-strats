#!/usr/bin/env python3
"""The Deep Momentum Network itself: an LSTM trained on the Sharpe-ratio loss.

The deck's slide 7 is the whole design brief in one sentence -- *"rather than
estimating the trend and then using a rule based approach to size positions,
DMNs learn the trend in a data-driven manner and directly output position
sizes"* -- and slide 8 gives the objective:

    L_sharpe(theta) = - sqrt(252) * E[R_t] / sqrt(Var[R_t])

Everything below is that, with three departures, each of which is a deliberate
answer to something that killed a previous study in this repo.

1. **Softmax instead of tanh.** The paper trades 50 futures long/short and
   squashes each position into (-1, 1) independently. This book is long-only,
   fully invested and cross-sectional: the thirty candidates compete for one
   rupee. A softmax over the thirty scores is the long-only, budget-constrained
   analogue of the paper's squashing function, and it is the only way the
   network can express "more of this one" without also expressing leverage.
   Weights are then capped at 15% and renormalised, differentiably.

2. **Costs inside the loss.** ``results/reports/ML_ALLOCATOR_REPORT.md`` and
   ``results/reports/ML_RANKER_REPORT.md`` both end the same way: a model with real
   signal that hands its edge to the tape. The ranker turned over 9.9x a year
   against its control's 3.9x and lost 3.4 points of CAGR doing it. So the
   objective here is the Sharpe of returns **net of a differentiable turnover
   charge** against the weights the same network produced one rebalance earlier.
   The network is therefore penalised for churn at training time rather than
   audited for it afterwards.

3. **Monthly-horizon returns sampled daily.** The paper trains on daily returns
   and trades daily. This book rebalances monthly, so a sample is "the weights
   at ``t``, the return they earn from ``t+1`` to ``t+22``, and the turnover
   against the weights at ``t-21``" -- the exact object the backtest realises.
   Sampling that at every session rather than only at month ends multiplies the
   training set twenty-one-fold at the cost of overlapping labels, which inflates
   the effective autocorrelation of the sample but cannot leak anything forward.

WHAT KEEPS IT HONEST
--------------------
``Fold`` carries ``label_end``: a training sample dated ``t`` observes returns
through ``t + 22``, so folds are cut on *that* date, never on ``t``. The last
month of every training window is silently discarded. Validation is the tail of
the training window under the same purge, and is used only for early stopping.
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Final, Sequence

import numpy as np
import pandas as pd
import torch
from torch import nn

TRADING_DAYS: Final[float] = 252.0
HORIZON: Final[int] = 21          # sessions held between rebalances
SEQ_LEN: Final[int] = 63          # LSTM sequence length, in sessions
HIDDEN: Final[int] = 16           # paper-size: "the LSTM is not complex"
LAYERS: Final[int] = 1
DROPOUT: Final[float] = 0.1
WEIGHT_CAP: Final[float] = 0.15
#: Per unit of |dw|. The engine charges Groww itemised delivery (~14.7 bps per
#: side on these order sizes) plus 5 bps slippage, so ~20 bps is what a rupee of
#: turnover actually costs this book -- the number the loss should know about.
TRAIN_COST_BPS: Final[float] = 20.0
MIN_NAMES: Final[int] = 10        # a "portfolio" of five names is not one

LEARNING_RATE: Final[float] = 3e-3
BATCH_DATES: Final[int] = 64      # the Sharpe in the loss is over this many samples
MAX_EPOCHS: Final[int] = 40
PATIENCE: Final[int] = 8
GRAD_CLIP: Final[float] = 1.0
VAL_FRACTION: Final[float] = 0.15
TRAIN_STRIDE: Final[int] = 2      # adjacent daily samples overlap ~95%; take every 2nd


# --------------------------------------------------------------------------- #
# network
# --------------------------------------------------------------------------- #
class DeepMomentumNetwork(nn.Module):
    """Shared-weight LSTM over one stock's sequence -> one score.

    Shared weights are the point: the same function is applied to every name, so
    the network learns "what a sizeable trend looks like", not "what Reliance
    looks like". Nothing in the architecture can see the cross-section; the only
    coupling between names is the softmax that turns scores into a budget.
    """

    def __init__(self, n_features: int, hidden: int = HIDDEN, layers: int = LAYERS,
                 dropout: float = DROPOUT) -> None:
        super().__init__()
        self.lstm = nn.LSTM(n_features, hidden, num_layers=layers, batch_first=True,
                            dropout=dropout if layers > 1 else 0.0)
        self.dropout = nn.Dropout(dropout)
        self.head = nn.Linear(hidden, 1)
        # Small head init => the book starts within a whisker of equal weight and
        # has to *earn* every departure from it. It also makes the concentration
        # diagnostic in the report meaningful: any dispersion at the end of
        # training was learned, not initialised.
        nn.init.normal_(self.head.weight, std=0.05)
        nn.init.zeros_(self.head.bias)

    def forward(self, sequences: torch.Tensor) -> torch.Tensor:
        """``(n, seq_len, n_features)`` -> ``(n,)`` raw scores."""
        out, _ = self.lstm(sequences)
        return self.head(self.dropout(out[:, -1, :])).squeeze(-1)


def softmax_weights(scores: torch.Tensor, mask: torch.Tensor,
                    cap: float = WEIGHT_CAP, iterations: int = 12) -> torch.Tensor:
    """Scores -> a long-only, fully-invested, capped book. Differentiable.

    The cap is applied by water-filling: names that breach are pinned *at* the
    cap and the rest share what is left, in proportion to their softmax weights.

    Two ways of writing that are wrong, and ``tests.py`` caught both. Clamping
    the whole vector and renormalising lifts the pinned names straight back over
    the cap. Redistributing the excess *incrementally* -- pin, spread, repeat --
    oscillates, because a name sitting exactly at the cap is no longer "over" on
    the next pass and gets inflated again. Rescaling the original softmax
    against a shrinking budget makes the pinned set grow monotonically, so the
    loop terminates in at most ``1 / cap`` passes with the cap actually holding.

    A book too narrow for the cap to be satisfiable (``n_names * cap <= 1``) has
    exactly one legal answer, equal weight, and takes it directly.
    """
    filled = scores.masked_fill(~mask, float("-inf"))
    base = torch.nan_to_num(torch.softmax(filled, dim=-1), nan=0.0) * mask
    counts = mask.sum(dim=-1, keepdim=True).clamp(min=1).to(base.dtype)
    uniform = mask.to(base.dtype) / counts
    binding = counts * cap <= 1.0 + 1e-9

    pinned = torch.zeros_like(mask)
    free = mask.clone()
    spread = base
    for _ in range(iterations):
        budget = (1.0 - cap * pinned.sum(dim=-1, keepdim=True).to(base.dtype)).clamp(min=0.0)
        free = mask & ~pinned
        free_base = (base * free).sum(dim=-1, keepdim=True).clamp(min=1e-12)
        spread = base * budget / free_base
        newly_over = free & (spread > cap)
        if not bool(newly_over.any()):
            break
        pinned = pinned | newly_over

    capped = torch.where(pinned, torch.full_like(base, cap),
                         torch.where(free, spread, torch.zeros_like(base)))
    return torch.where(binding, uniform, capped) * mask


def sharpe_loss(net_returns: torch.Tensor, horizon: int = HORIZON) -> torch.Tensor:
    """Negative annualised Sharpe of the sampled portfolio returns."""
    mean = net_returns.mean()
    std = net_returns.std(unbiased=True).clamp(min=1e-8)
    return -(mean / std) * math.sqrt(TRADING_DAYS / horizon)


# --------------------------------------------------------------------------- #
# batching
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class TrainingData:
    """Everything a fold needs, as dense arrays indexed by session position."""

    features: np.ndarray      # (dates, symbols, channels) float32
    cand_index: np.ndarray    # (dates, top_k) int32, -1 padded
    cand_mask: np.ndarray     # (dates, top_k) bool
    forward: np.ndarray       # (dates, symbols) float32, t+1 -> t+1+horizon
    sessions: pd.DatetimeIndex
    seq_len: int = SEQ_LEN
    horizon: int = HORIZON

    @property
    def n_symbols(self) -> int:
        return self.features.shape[1]

    @property
    def top_k(self) -> int:
        return self.cand_index.shape[1]

    @property
    def n_channels(self) -> int:
        return self.features.shape[2]

    def usable_positions(self, min_names: int = MIN_NAMES) -> np.ndarray:
        """Sessions that can be a *training* sample.

        Needs a full sequence behind it, a previous rebalance to measure
        turnover against, a wide enough candidate set, and a forward return that
        finishes inside the panel.
        """
        n = len(self.sessions)
        counts = self.cand_mask.sum(axis=1)
        pos = np.arange(n)
        ok = (
            (pos >= max(self.seq_len - 1, self.horizon))
            & (pos + 1 + self.horizon < n)
            & (counts >= min_names)
        )
        return pos[ok]

    def label_end(self, positions: np.ndarray) -> pd.DatetimeIndex:
        """The session each sample's return finishes observing."""
        return self.sessions[np.minimum(positions + 1 + self.horizon,
                                        len(self.sessions) - 1)]

    def gather(self, positions: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """``(sequences, mask, columns)`` for a batch of decision dates.

        ``sequences`` is ``(batch, top_k, seq_len, channels)``: for each date, one
        trailing window per candidate. Padded slots point at column 0 and are
        masked, so they contribute a real-looking sequence that the softmax then
        gives exactly zero weight.
        """
        rows = positions[:, None] - (self.seq_len - 1) + np.arange(self.seq_len)[None, :]
        cols = self.cand_index[positions]
        mask = self.cand_mask[positions]
        safe = np.where(mask, cols, 0).astype(np.intp)
        seq = self.features[rows[:, :, None], safe[:, None, :], :]
        return np.ascontiguousarray(seq.transpose(0, 2, 1, 3)), mask, safe

    def payoff(self, positions: np.ndarray, columns: np.ndarray) -> np.ndarray:
        """Forward return of each candidate, zero where the panel has nothing."""
        raw = self.forward[positions[:, None], columns]
        return np.nan_to_num(raw, nan=0.0, posinf=0.0, neginf=0.0)


def _to_tensor(array: np.ndarray, dtype=torch.float32) -> torch.Tensor:
    return torch.as_tensor(np.ascontiguousarray(array), dtype=dtype)


def batch_returns(model: nn.Module, data: TrainingData, positions: np.ndarray,
                  cost_bps: float) -> torch.Tensor:
    """Net portfolio return for each decision date in ``positions``.

    Two forward passes: the book at ``t`` and the book the same network would
    have held at ``t - horizon``. Turnover is the L1 distance between them over
    the *union* of the two candidate sets, computed by scattering both into
    symbol space -- a name that leaves the candidate set is a full sale, which a
    naive difference over the current candidates would miss entirely.
    """
    prev = positions - data.horizon
    weights, columns, masks = [], [], []
    for pos in (positions, prev):
        seq, mask, cols = data.gather(pos)
        b, k, length, f = seq.shape
        scores = model(_to_tensor(seq).reshape(b * k, length, f)).reshape(b, k)
        mask_t = torch.as_tensor(mask, dtype=torch.bool)
        weights.append(softmax_weights(scores, mask_t))
        columns.append(torch.as_tensor(cols, dtype=torch.long))
        masks.append(mask_t)

    # House convention (wf_ram15, wf_csmom_variants): a book that cannot find
    # ``top_k`` names leaves the balance in cash rather than concentrating. The
    # softmax always sums to one, so the invested fraction has to be re-applied
    # here -- otherwise the network would be 100% long five names in the crash
    # months where the trend gates empty the pool, while every equal-weight
    # control sat mostly in cash, and the comparison would be meaningless.
    weights = [w * (m.sum(dim=-1, keepdim=True).to(w.dtype) / data.top_k).clamp(max=1.0)
               for w, m in zip(weights, masks)]
    w_now, w_prev = weights
    book = torch.zeros(len(positions), data.n_symbols, dtype=torch.float32)
    book.scatter_add_(1, columns[0], w_now)
    book.scatter_add_(1, columns[1], -w_prev)
    turnover = book.abs().sum(dim=1)

    payoff = _to_tensor(data.payoff(positions, columns[0].numpy()))
    gross = (w_now * payoff).sum(dim=1)
    return gross - turnover * cost_bps / 1e4


# --------------------------------------------------------------------------- #
# walk-forward
# --------------------------------------------------------------------------- #
@dataclass
class Fold:
    """One retrain: what it may learn from, and what it is then scored on."""

    year: int
    test_start: pd.Timestamp
    test_end: pd.Timestamp
    train_positions: np.ndarray
    val_positions: np.ndarray
    test_positions: np.ndarray
    trained_through: pd.Timestamp
    #: seed -> per-epoch validation Sharpe. Keyed by seed because a fold is
    #: trained once per seed, and concatenating those runs into one list would
    #: report three short trainings as one long one.
    history: dict[int, list[float]] = field(default_factory=dict)
    best_epoch: dict[int, int] = field(default_factory=dict)
    best_val: dict[int, float] = field(default_factory=dict)

    def as_row(self) -> dict[str, object]:
        vals = list(self.best_val.values())
        return {
            "fold": self.year,
            "test_start": str(self.test_start.date()),
            "test_end": str(self.test_end.date()),
            "n_train": int(len(self.train_positions)),
            "n_val": int(len(self.val_positions)),
            "n_test_dates": int(len(self.test_positions)),
            "trained_through": str(self.trained_through.date()),
            "best_epoch_by_seed": dict(self.best_epoch),
            "best_val_sharpe_by_seed": {k: round(v, 4) for k, v in self.best_val.items()},
            "mean_best_val_sharpe": round(float(np.mean(vals)), 4) if vals else None,
            "epochs_run_by_seed": {k: len(v) for k, v in self.history.items()},
        }


def build_folds(data: TrainingData, trade_positions: Sequence[int], train_start: pd.Timestamp,
                first_test_year: int, last_test_year: int,
                val_fraction: float = VAL_FRACTION, stride: int = TRAIN_STRIDE,
                ) -> list[Fold]:
    """Expanding-window folds, one retrain per January, purged on the label end.

    A sample may enter fold ``Y``'s training set only if the return it is labelled
    with has *finished* before ``Y`` begins. That silently drops the last month of
    every training window, which is the point: without it the model would learn
    January from the previous December's overlapping label.
    """
    usable = data.usable_positions()
    usable = usable[data.sessions[usable] >= train_start]
    label_end = data.label_end(usable)
    trade = np.asarray(sorted(trade_positions), dtype=int)

    folds: list[Fold] = []
    for year in range(first_test_year, last_test_year + 1):
        test_start = pd.Timestamp(f"{year}-01-01")
        test_end = min(pd.Timestamp(f"{year}-12-31"), data.sessions[-1])
        in_fold = trade[(data.sessions[trade] >= test_start)
                        & (data.sessions[trade] <= test_end)]
        if len(in_fold) == 0:
            continue

        pool = usable[label_end < test_start]
        pool = pool[:: max(stride, 1)]
        if len(pool) < 60:
            continue
        cut = max(int(round(len(pool) * (1.0 - val_fraction))), 1)
        val = pool[cut:]
        # Purge again at the internal boundary, so early stopping is not decided
        # on returns the training window already saw.
        first_val_date = data.sessions[val[0]] if len(val) else test_start
        train = pool[:cut]
        train = train[data.label_end(train) < first_val_date]
        folds.append(Fold(
            year=year, test_start=test_start, test_end=test_end,
            train_positions=train, val_positions=val, test_positions=in_fold,
            trained_through=pd.Timestamp(data.sessions[pool[-1] + 1 + data.horizon]),
        ))
    return folds


@torch.no_grad()
def evaluate(model: nn.Module, data: TrainingData, positions: np.ndarray,
             cost_bps: float, chunk: int = 128) -> float:
    """Annualised net Sharpe over ``positions`` -- the validation criterion."""
    model.eval()
    parts = [batch_returns(model, data, positions[i:i + chunk], cost_bps)
             for i in range(0, len(positions), chunk)]
    if not parts:
        return float("nan")
    returns = torch.cat(parts)
    return float(-sharpe_loss(returns).item())


def train_fold(data: TrainingData, fold: Fold, seed: int, cost_bps: float = TRAIN_COST_BPS,
               max_epochs: int = MAX_EPOCHS, patience: int = PATIENCE,
               batch_dates: int = BATCH_DATES, learning_rate: float = LEARNING_RATE,
               hidden: int = HIDDEN, layers: int = LAYERS, dropout: float = DROPOUT,
               verbose: bool = True) -> DeepMomentumNetwork:
    """Train one fold's network; return the parameters with the best val Sharpe."""
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    model = DeepMomentumNetwork(data.n_channels, hidden=hidden, layers=layers,
                                dropout=dropout)
    optimiser = torch.optim.Adam(model.parameters(), lr=learning_rate)

    best_state = copy.deepcopy(model.state_dict())
    best_val, best_epoch, stale = -np.inf, -1, 0
    history: list[float] = []
    for epoch in range(max_epochs):
        model.train()
        order = rng.permutation(fold.train_positions)
        for start in range(0, len(order), batch_dates):
            batch = order[start:start + batch_dates]
            if len(batch) < 8:      # a Sharpe over five numbers is noise
                continue
            optimiser.zero_grad(set_to_none=True)
            loss = sharpe_loss(batch_returns(model, data, batch, cost_bps))
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), GRAD_CLIP)
            optimiser.step()

        val = evaluate(model, data, fold.val_positions, cost_bps)
        history.append(round(val, 4))
        if val > best_val + 1e-4:
            best_val, best_epoch, stale = val, epoch, 0
            best_state = copy.deepcopy(model.state_dict())
        else:
            stale += 1
            if stale >= patience:
                break
    if verbose:
        print(f"    fold {fold.year} seed {seed}: {len(history)} epochs, "
              f"best val Sharpe {best_val:.3f} @ epoch {best_epoch}", flush=True)
    fold.history[int(seed)] = history
    fold.best_epoch[int(seed)] = int(best_epoch)
    fold.best_val[int(seed)] = float(best_val)
    model.load_state_dict(best_state)
    model.eval()
    return model


@torch.no_grad()
def predict_weights(model: nn.Module, data: TrainingData, positions: np.ndarray,
                    ) -> dict[int, np.ndarray]:
    """Book weights for each decision date, aligned to that date's candidates."""
    model.eval()
    out: dict[int, np.ndarray] = {}
    for start in range(0, len(positions), 64):
        batch = np.asarray(positions[start:start + 64])
        seq, mask, _ = data.gather(batch)
        b, k, length, f = seq.shape
        scores = model(_to_tensor(seq).reshape(b * k, length, f)).reshape(b, k)
        weights = softmax_weights(scores, torch.as_tensor(mask, dtype=torch.bool))
        for row, pos in enumerate(batch):
            out[int(pos)] = weights[row].numpy().astype(np.float64)
    return out


@dataclass
class WalkForward:
    """Per-seed and ensemble weights for every blind decision date."""

    folds: list[Fold]
    per_seed: dict[int, dict[int, np.ndarray]]
    ensemble: dict[int, np.ndarray]
    trained_through: dict[int, pd.Timestamp]


def run_walk_forward(data: TrainingData, folds: list[Fold], seeds: Sequence[int],
                     cost_bps: float = TRAIN_COST_BPS, **train_kwargs) -> WalkForward:
    """Train every fold for every seed; average the seeds' *weights*.

    Averaging weights rather than scores is the right ensemble here: the scores
    of two independently initialised networks live on different scales, so their
    mean is not a portfolio of anything. The mean of two books is a book.
    """
    per_seed: dict[int, dict[int, np.ndarray]] = {int(s): {} for s in seeds}
    trained_through: dict[int, pd.Timestamp] = {}
    for fold in folds:
        for seed in seeds:
            model = train_fold(data, fold, int(seed), cost_bps=cost_bps, **train_kwargs)
            per_seed[int(seed)].update(predict_weights(model, data, fold.test_positions))
        for pos in fold.test_positions:
            trained_through[int(pos)] = fold.trained_through

    ensemble: dict[int, np.ndarray] = {}
    for pos in trained_through:
        stack = np.stack([per_seed[int(s)][pos] for s in seeds], axis=0)
        mean = stack.mean(axis=0)
        total = mean.sum()
        ensemble[pos] = mean / total if total > 0 else mean
    return WalkForward(folds=folds, per_seed=per_seed, ensemble=ensemble,
                       trained_through=trained_through)
