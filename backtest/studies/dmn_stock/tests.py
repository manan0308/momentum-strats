#!/usr/bin/env python3
"""Pins for the ways this study could be wrong and still look beautiful.

    python3 tests.py

A network trained on a Sharpe-ratio loss will happily exploit any leak it is
given, and every leak produces a *better* curve rather than an error. The five
that matter here:

1. **A channel that peeks.** A centred rolling window, an unshifted ``max``, a
   backwards ffill. Pinned by rebuilding every channel on a panel truncated
   eighteen months early and demanding bit-identical values in the overlap.
2. **A forward return that starts too early.** The engine executes at the close
   *after* the decision; training on ``t -> t+21`` instead of ``t+1 -> t+22``
   hands the model a free day. Pinned against an explicit loop.
3. **A fold that trains on its own test window.** A sample dated ``t`` observes
   returns through ``t+22``, so purging on ``t`` leaks three weeks of January
   into the model that trades January. Pinned on the label end date.
4. **A book that is not a book.** Weights that do not sum to one, breach the cap,
   or put money on a padded slot.
5. **A turnover term that misses departures.** A name leaving the candidate set
   is a full sale; differencing over the *current* candidates alone would score
   it as free. Pinned against a slow reference implementation.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import features as F  # noqa: E402
import model as M  # noqa: E402
import portfolio as P  # noqa: E402
import universe as U  # noqa: E402

PASSED: list[str] = []
FAILED: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASSED.append(name)
        print(f"  PASS  {name}" + (f"  ({detail})" if detail else ""))
    else:
        FAILED.append(name)
        print(f"  FAIL  {name}  {detail}")


def synthetic_panel(n_dates: int = 1100, n_symbols: int = 60, seed: int = 11):
    """A deterministic price panel with holes and a delisting."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2013-01-01", periods=n_dates, name="date")
    symbols = [f"SYM{i:02d}" for i in range(n_symbols)]
    drift = rng.normal(0.0004, 0.0004, size=n_symbols)
    vol = rng.uniform(0.008, 0.030, size=n_symbols)
    steps = rng.normal(drift, vol, size=(n_dates, n_symbols))
    close = pd.DataFrame(100.0 * np.exp(np.cumsum(steps, axis=0)),
                         index=dates, columns=symbols)
    close.iloc[400:404, 5] = np.nan
    close.iloc[900:, 9] = np.nan
    eligible = close.notna() & (close.notna().cumsum() >= 300)
    return close, eligible, pd.DatetimeIndex(dates)


# --------------------------------------------------------------------------- #
def test_channel_causality(close: pd.DataFrame, dates: pd.DatetimeIndex) -> None:
    cut = dates[len(dates) - 380]
    full = F.build_channels(close)
    truncated = F.build_channels(close.loc[:cut])
    worst, worst_name = 0.0, ""
    for name in F.CHANNELS:
        a, b = full[name].loc[:cut], truncated[name]
        both = a.notna() & b.notna()
        diff = float((a[both] - b[both]).abs().max().max()) if both.to_numpy().any() else 0.0
        appeared = int((b.notna() & ~a.notna()).to_numpy().sum())
        if diff > worst:
            worst, worst_name = diff, name
        check(f"causal: {name} unchanged by 18 extra months",
              diff == 0.0 and appeared == 0, f"max diff {diff:.3g}, {appeared} appeared")
    print(f"    worst channel difference: {worst:.3g} ({worst_name or 'none'})")


def test_pool_causality(close: pd.DataFrame, dates: pd.DatetimeIndex) -> None:
    cut = dates[len(dates) - 300]
    full = F.build_pool_panels(close)
    trunc = F.build_pool_panels(close.loc[:cut])
    for label in ("mom", "vol", "ret_126", "ema_gate"):
        a = getattr(full, label).loc[:cut].astype(float)
        b = getattr(trunc, label).astype(float)
        both = a.notna() & b.notna()
        diff = float((a[both] - b[both]).abs().max().max()) if both.to_numpy().any() else 0.0
        check(f"causal: pool.{label} unchanged by 15 extra months", diff == 0.0,
              f"max diff {diff:.3g}")


def test_cpd_bounds(close: pd.DataFrame) -> None:
    channels = F.build_channels(close)
    for lb in F.CPD_LOOKBACKS:
        sev = channels[f"cpd{lb}_severity"].to_numpy()
        loc = channels[f"cpd{lb}_location"].to_numpy()
        sev, loc = sev[np.isfinite(sev)], loc[np.isfinite(loc)]
        check(f"cpd{lb} severity in [0, 1)",
              bool(sev.min() >= 0.0 and sev.max() < 1.0),
              f"[{sev.min():.3f}, {sev.max():.3f}]")
        check(f"cpd{lb} location in (0, 1)",
              bool(loc.min() > 0.0 and loc.max() < 1.0),
              f"[{loc.min():.2f}, {loc.max():.2f}]")


def test_forward_returns(close: pd.DataFrame, dates: pd.DatetimeIndex) -> None:
    """Must be ``close[t+1+h]/close[t+1] - 1`` -- execution is one day late."""
    fwd = F.forward_execution_returns(close, dates, horizon=21)
    px = close.reindex(dates).ffill().to_numpy(float)
    rng = np.random.default_rng(5)
    worst = 0.0
    for _ in range(400):
        i = int(rng.integers(0, len(dates) - 25))
        j = int(rng.integers(0, close.shape[1]))
        expected = px[i + 22, j] / px[i + 1, j] - 1.0
        got = fwd[i, j]
        if np.isfinite(expected) and np.isfinite(got):
            worst = max(worst, abs(expected - got))
    check("forward return is t+1 -> t+22 (execution-aligned)", worst < 1e-6,
          f"max diff {worst:.3g}")
    # And the same-day version must differ *at the same index*, or the pin is
    # vacuous: shifting one against the other would make them equal by algebra.
    executed = fwd[: len(dates) - 25, 0]
    same_day = (px[21:, 0] / px[:-21, 0] - 1.0)[: len(executed)]
    check("execution lag is not a no-op",
          float(np.nanmax(np.abs(executed - same_day))) > 1e-4,
          f"max |executed - same-day| {float(np.nanmax(np.abs(executed - same_day))):.4f}")


def _training_data(close: pd.DataFrame, eligible: pd.DataFrame,
                   dates: pd.DatetimeIndex, top_k: int = 12) -> tuple:
    symbols = [str(c) for c in close.columns]
    channels = F.build_channels(close)
    pool = F.build_pool_panels(close)
    cands = U.build_candidates(pool, eligible, dates, symbols, top_k=top_k)
    data = M.TrainingData(
        features=F.feature_tensor(channels, dates, symbols),
        cand_index=cands.index, cand_mask=cands.mask,
        forward=F.forward_execution_returns(close, dates, M.HORIZON),
        sessions=dates,
    )
    return data, cands, symbols


def test_fold_purge(data: M.TrainingData, dates: pd.DatetimeIndex) -> None:
    usable = data.usable_positions()
    trade = [int(p) for p in usable if dates[p] >= pd.Timestamp("2016-01-01")][::21]
    folds = M.build_folds(data, trade, pd.Timestamp("2014-01-01"), 2016, 2017, stride=1)
    check("folds were built", len(folds) >= 1, f"{len(folds)} folds")
    for fold in folds:
        ends = data.label_end(fold.train_positions)
        check(f"fold {fold.year}: no training label reaches the test window",
              bool((ends < fold.test_start).all()),
              f"latest label end {ends.max().date()} < {fold.test_start.date()}")
        val_ends = data.label_end(fold.val_positions)
        check(f"fold {fold.year}: validation is inside the training window too",
              bool((val_ends < fold.test_start).all()))
        check(f"fold {fold.year}: train precedes validation with a purge",
              bool(ends.max() < dates[fold.val_positions[0]]))
        check(f"fold {fold.year}: test dates are all after the boundary",
              bool((dates[fold.test_positions] >= fold.test_start).all()))


def test_candidate_gates(cands: U.Candidates, close: pd.DataFrame,
                         eligible: pd.DataFrame, dates: pd.DatetimeIndex) -> None:
    pool = F.build_pool_panels(close)
    symbols = list(cands.symbols)
    ret126 = pool.ret_126.reindex(index=dates, columns=symbols).to_numpy(float)
    ema = pool.ema_gate.reindex(index=dates, columns=symbols).fillna(False).to_numpy(bool)
    vol = pool.vol.reindex(index=dates, columns=symbols).to_numpy(float)
    live = eligible.reindex(index=dates, columns=symbols).fillna(False).to_numpy(bool)

    rows = cands.valid_dates(5)[-200:]
    bad_trend = bad_live = bad_vol = bad_order = 0
    mom = pool.mom.reindex(index=dates, columns=symbols).to_numpy(float)
    for d in rows:
        names = cands.index[d][cands.mask[d]]
        bad_trend += int((~(ema[d, names] & (ret126[d, names] > 0))).sum())
        bad_live += int((~live[d, names]).sum())
        median = np.nanmedian(np.where(live[d], vol[d], np.nan))
        bad_vol += int((vol[d, names] > median + 1e-12).sum())
        scores = mom[d, names]
        bad_order += int((np.diff(scores) > 1e-12).sum())
    check("every candidate passes the trend gates", bad_trend == 0, f"{bad_trend} breaches")
    check("every candidate is engine-eligible", bad_live == 0, f"{bad_live} breaches")
    check("every candidate is in the calm half", bad_vol == 0, f"{bad_vol} breaches")
    check("candidates are ordered by momentum", bad_order == 0, f"{bad_order} inversions")


def test_softmax_book() -> None:
    torch.manual_seed(0)
    scores = torch.randn(7, 30) * 4.0
    mask = torch.ones(7, 30, dtype=torch.bool)
    mask[3, 20:] = False
    w = M.softmax_weights(scores, mask, cap=0.15)
    check("book sums to one", bool(torch.allclose(w.sum(dim=1), torch.ones(7), atol=1e-5)),
          f"max |sum-1| {float((w.sum(1) - 1).abs().max()):.2g}")
    check("no weight on a masked slot", float(w[~mask].abs().max()) == 0.0)
    check("cap holds even for a wildly peaked score vector",
          float(w.max()) <= 0.15 + 1e-6, f"max weight {float(w.max()):.4f}")
    check("weights are non-negative", bool((w >= 0).all()))
    # A book too narrow for the cap to bind on everything must degrade to equal
    # weight rather than divide by an empty free pool.
    narrow_mask = torch.zeros(1, 30, dtype=torch.bool)
    narrow_mask[0, :5] = True
    narrow = M.softmax_weights(torch.randn(1, 30) * 5.0, narrow_mask, cap=0.15)
    check("a 5-name book degrades to equal weight",
          float((narrow[0, :5] - 0.2).abs().max()) < 1e-5
          and float(narrow.sum()) > 0.999,
          f"max weight {float(narrow.max()):.4f}")
    # A constant score must give exactly equal weight -- the null the report tests
    # the trained network against.
    flat = M.softmax_weights(torch.zeros(1, 30), torch.ones(1, 30, dtype=torch.bool))
    check("constant scores => equal weight",
          float((flat - 1.0 / 30).abs().max()) < 1e-6)


def test_sharpe_loss() -> None:
    rng = np.random.default_rng(2)
    r = rng.normal(0.01, 0.05, size=200)
    got = float(-M.sharpe_loss(torch.as_tensor(r, dtype=torch.float64)).item())
    expected = float(r.mean() / r.std(ddof=1) * np.sqrt(252.0 / 21.0))
    check("sharpe loss matches its definition", abs(got - expected) < 1e-6,
          f"{got:.6f} vs {expected:.6f}")


def test_turnover_counts_departures(data: M.TrainingData) -> None:
    """The scatter-based L1 must equal a slow union difference, name by name."""
    class Fixed(torch.nn.Module):
        def forward(self, seq: torch.Tensor) -> torch.Tensor:  # noqa: D102
            # A deterministic, sequence-dependent score, so the two dates differ.
            return seq[:, -1, 0] * 3.0

    positions = data.usable_positions()[-40:]
    net = Fixed()
    with torch.no_grad():
        rich = M.batch_returns(net, data, positions, cost_bps=0.0)
        charged = M.batch_returns(net, data, positions, cost_bps=10_000.0)
    implied = (rich - charged).numpy()   # = 1.0 * turnover

    slow = []
    for pos in positions:
        books = []
        for p in (pos, pos - data.horizon):
            seq, mask, cols = data.gather(np.array([p]))
            b, k, length, f = seq.shape
            with torch.no_grad():
                scores = net(torch.as_tensor(seq).reshape(b * k, length, f)).reshape(b, k)
            w = M.softmax_weights(scores, torch.as_tensor(mask, dtype=torch.bool))[0].numpy()
            books.append(pd.Series(w[mask[0]], index=cols[0][mask[0]]))
        index = books[0].index.union(books[1].index)
        slow.append(float((books[0].reindex(index).fillna(0.0)
                           - books[1].reindex(index).fillna(0.0)).abs().sum()))
    worst = float(np.max(np.abs(implied - np.asarray(slow))))
    check("turnover equals the union L1 of consecutive books", worst < 1e-4,
          f"max diff {worst:.3g}")
    check("turnover is non-trivial", float(np.mean(slow)) > 0.05,
          f"mean {np.mean(slow):.3f} per rebalance")


def test_gradient_flows(data: M.TrainingData) -> None:
    """A zero gradient would mean the Sharpe loss is not training anything."""
    torch.manual_seed(3)
    net = M.DeepMomentumNetwork(data.n_channels)
    positions = data.usable_positions()[-64:]
    loss = M.sharpe_loss(M.batch_returns(net, data, positions, cost_bps=20.0))
    loss.backward()
    grads = [p.grad.abs().max().item() for p in net.parameters() if p.grad is not None]
    check("loss is finite", bool(np.isfinite(loss.item())), f"loss {loss.item():.4f}")
    check("gradients reach every parameter tensor",
          len(grads) == len([p for p in net.parameters()]) and min(grads) > 0.0,
          f"smallest max-grad {min(grads):.3g}")


def test_book_provenance(data: M.TrainingData, cands: U.Candidates,
                         dates: pd.DatetimeIndex) -> None:
    positions = [int(p) for p in cands.valid_dates(5)[-30:]]
    weights = {p: np.where(cands.mask[p], 1.0, 0.0) for p in positions}
    weights = {p: w / w.sum() for p, w in weights.items()}
    book = P.book_from_weights(cands, weights, dates,
                               {p: dates[max(p - 300, 0)] for p in positions})
    ok = True
    for date in book.weights:
        try:
            book.check(date)
        except AssertionError:
            ok = False
    check("book provenance is strictly backward-looking", ok)
    sums = np.array([float(w.sum()) for w in book.weights.values()])
    check("every book is fully invested and within budget",
          bool((sums <= 1.0 + 1e-9).all() and (sums > 0.99).all()),
          f"[{sums.min():.6f}, {sums.max():.6f}]")

    # The cash convention: a softmax book on a thin day must be scaled to the
    # invested fraction, or it would be 100% long five names in the crash months
    # where every equal-weight control sat mostly in cash.
    thin = int(cands.valid_dates(1)[0])
    n_thin = int(cands.mask[thin].sum())
    if n_thin < cands.top_k:
        full = P.book_from_weights(cands, {thin: weights[positions[0]] * 0 + 1.0}, dates,
                                   width=cands.top_k)
        invested = float(list(full.weights.values())[0].sum())
        check("a book that cannot fill its width holds the balance in cash",
              abs(invested - n_thin / cands.top_k) < 1e-6,
              f"{n_thin}/{cands.top_k} names -> {invested:.3f} invested")
    else:
        check("a book that cannot fill its width holds the balance in cash", True,
              "no thin date in the synthetic panel")

    future = P.book_from_weights(cands, weights, dates, {p: dates[p] for p in positions})
    leaked = False
    try:
        future.check(sorted(future.weights)[0])
    except AssertionError:
        leaked = True
    check("a model trained through the decision date is rejected", leaked)


def main() -> int:
    close, eligible, dates = synthetic_panel()
    print("channel causality")
    test_channel_causality(close, dates)
    print("pool causality")
    test_pool_causality(close, dates)
    print("changepoint module")
    test_cpd_bounds(close)
    print("labels")
    test_forward_returns(close, dates)

    data, cands, _ = _training_data(close, eligible, dates)
    print("universe")
    test_candidate_gates(cands, close, eligible, dates)
    print("folds")
    test_fold_purge(data, dates)
    print("book construction")
    test_softmax_book()
    test_book_provenance(data, cands, dates)
    print("loss")
    test_sharpe_loss()
    test_turnover_counts_departures(data)
    test_gradient_flows(data)

    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
    for name in FAILED:
        print(f"  FAILED: {name}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
