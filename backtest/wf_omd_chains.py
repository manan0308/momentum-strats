#!/usr/bin/env python3
"""Halperin's OMD-Portfolio ranking chains, long-only, on the house protocol.

    python3 wf_omd_chains.py --diagnostics --out outputs/wf_omd_chains/diagnostics
    python3 wf_omd_chains.py --family omd_static --out outputs/wf_omd_chains/static
    python3 wf_omd_chains.py --family omd_regime --out outputs/wf_omd_chains/regime

WHAT THIS IS A MODEL OF
-----------------------
arXiv 2607.27461 ("OMD-Portfolio"), sections 2.1 and 3.1. The paper represents a
market by two Markov chains on cross-sectional decile ranks: a *return* chain
ordering names by trailing mean return, and a *volatility* chain ordering them by
trailing realized vol. Each chain's one-step transition matrix is a 10x10
plug-in count table. Reading the row a name currently sits in gives its
forward-rank forecast -- the probability it lands in the top two deciles next
month -- and the two forecasts are blended into one selection score

    S_i = (1 - lambda) * pi^R_i + lambda * pi^V_i,          Eq. (21)

which is ranked to build the book. The paper's headline is the *asymmetry*: the
volatility chain is claimed to be forecastable out of sample while the return
chain is claimed to be close to unforecastable, so the value in the score is
supposed to sit in the vol leg.

WHAT IS AND IS NOT PORTED
-------------------------
Ported: the two market-neutral rank chains, the plug-in transition estimator
with a Laplace pseudocount, the walk-forward refit, the pi^R / pi^V forecasts,
the convex lambda blend, and the paper's theta/lambda regime switch (lambda = 0
in a rising market, 0.75 in a falling one) as its own family cell.

NOT ported, and these are the reason the paper's S&P 500 numbers cannot be
compared with the rows here:

  * the market-neutral long-short sleeve, and the state-dependent theta that
    blends it with the long-only sleeve. Every row on this leaderboard is a
    fully-invested long-only book;
  * the covariate conditioning of Eq. (10) -- P_ab(x) rather than P_ab. The
    brief for this study is the unconditioned chain, which is the paper's own
    Section 2.1 object;
  * the distance matrix and everything read from it (residual-distance
    diversification, transfer-entropy hub overlay);
  * the paper's 5 bps round-trip cost. This file pays the house cost model,
    Groww itemised brokerage plus 5 bps slippage, roughly 39 bps a round trip.

THE ONE DEVIATION THAT NEEDED A DECISION: TIES
----------------------------------------------
pi^R is a function of the return decile alone and pi^V of the vol decile alone,
so the score S takes at most 100 distinct values while the universe carries ~450
names. Every name in the same (c_R, c_V) cell scores *identically*, and a cell
holds tens of names, so "hold the top 8 by S" is not by itself a rule -- roughly
45 names tie for the top slot. The paper never meets this because its Eq. (10)
score is conditioned on a continuous-valued covariate state that separates them.

Ties are therefore broken by the brief's rule first (higher pi^R), and then, when
that is also equal, by the *raw* trailing mean return, calmest raw vol, and
symbol. This is the charitable reading: it keeps the finest information the
chain's own inputs carry rather than discarding it. It has a consequence worth
stating loudly, because it is most of the interpretation of the results below:

    when pi^R is monotone decreasing in c_R -- which it is on our panel -- the
    lambda = 0 cell reduces exactly to ranking by raw trailing mean return, i.e.
    plain momentum over tau_R. The lambda = 0 column is therefore a *control*,
    not a treatment, and the chain's only claim on the book is what the vol leg
    and the coarsening add on top of it.

``--tie-break symbol`` runs the uncharitable alternative (ties broken by symbol
alone, so nothing survives the coarsening) as a sensitivity.

REFIT SCHEDULE AND LOOKAHEAD
----------------------------
One matrix per run window, fixed across it -- which on a 12-month fold layout is
the paper's 12-month refit. The cutoff is read off the window itself:

  * a blind test window ``[test_start, test_end]`` uses ``cutoff = test_start``,
    so the matrix pools only transitions whose *destination* date falls strictly
    before the window opens;
  * a train window, recognised because it is the only kind that begins at
    ``--train-start``, uses ``cutoff = train_end + 1 day``.

Both are "an expanding window ending at the fold's train boundary", and on this
fold layout they coincide: the last monthly transition before 2017-01-02 is the
same one that lands before 2016-12-31, so fold k's blind window is scored by the
*identical* matrix that scored the train window its parameters were chosen on.
The chain and the parameters are both locked before the window opens.

The hindsight-reference run spans the whole period and therefore carries the
whole-sample matrix, which is the point of that row: it is the in-sample number
the honesty gap is measured against.

DATA
----
Identical to ``wf_csmom_variants``: canonical adjusted prices with point-in-time
official Nifty 500 membership, and the house ``--warmup-start`` of 2012-01-01.
Pulling the warm-up back further
does not help the chain: PIT Nifty-500 membership itself begins 2014-01-31, so
the first fold's matrix pools the ~35 monthly transitions of 2014-2016 (about
12k name-transitions for a 100-cell table) no matter how much price history is
loaded. The regime cell reads ``data/indices/NIFTY500.csv``.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Mapping, Sequence

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wf_family  # noqa: E402
from engine import MarketView, PortfolioConfig, rebalance_dates, run_portfolio_backtest  # noqa: E402
from wf_ram15 import DATA_DIR  # noqa: E402

K: Final[int] = 10                 # deciles, the paper's K
TOP_CLASSES: Final[int] = 2        # pi is P(next class in {1, 2})
LAPLACE: Final[float] = 1.0        # pseudocount, so no reverse cell vanishes
FFILL_LIMIT: Final[int] = 5

TAU_R_CHOICES: Final[tuple[int, ...]] = (126, 252)
TAU_V_CHOICES: Final[tuple[int, ...]] = (63, 126)
TIE_BREAKS: Final[tuple[str, ...]] = ("stat", "symbol")

REGIME_WINDOW: Final[int] = 63     # sessions of trailing NIFTY 500 return
REGIME_LAMBDA_UP: Final[float] = 0.0
REGIME_LAMBDA_DOWN: Final[float] = 0.75

MIN_TRANSITIONS: Final[int] = 2_000  # a 100-cell table needs a real sample
NIFTY500_CSV: Final[Path] = DATA_DIR / "indices" / "NIFTY500.csv"


# --------------------------------------------------------------------------- #
# the chain estimator
# --------------------------------------------------------------------------- #
def deciles(values: pd.Series, *, best: str) -> pd.Series:
    """Coarse-grain a cross-section into ``K`` classes, class 1 most desirable.

    The paper's Eq. (3), ``c_i = ceil(K * rk_i / N)``, with the rank oriented so
    that rank 1 is the highest mean return (``best='high'``) or the lowest
    realized volatility (``best='low'``). ``method='first'`` keeps the class
    marginal exactly uniform, which is what makes the entropy production of
    Eq. (6) reduce to the flux term.
    """
    if best not in {"high", "low"}:
        raise ValueError("best must be 'high' or 'low'")
    clean = pd.to_numeric(values, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if clean.empty:
        return pd.Series(dtype="int64")
    n = len(clean)
    rank = clean.rank(method="first", ascending=(best == "low")).to_numpy()
    classes = np.ceil(K * rank / n).astype(np.int64)
    return pd.Series(np.clip(classes, 1, K), index=clean.index)


def pooled_counts(
    by_date: Mapping[pd.Timestamp, pd.Series], dates: Sequence[pd.Timestamp], *, step: int = 1
) -> np.ndarray:
    """Raw ``K x K`` counts of class ``a`` at ``dates[i]`` -> class ``b`` at ``dates[i+step]``.

    ``dates`` must already be the ordered grid the transitions are read on;
    pairs are consecutive on that grid, and a name has to be classified on both
    ends to contribute (names entering or leaving the universe simply do not).
    """
    counts = np.zeros((K, K), dtype=np.float64)
    for start, end in zip(dates[:-step], dates[step:]):
        first, second = by_date.get(start), by_date.get(end)
        if first is None or second is None or first.empty or second.empty:
            continue
        joined = pd.concat([first.rename("a"), second.rename("b")], axis=1, join="inner")
        if joined.empty:
            continue
        np.add.at(
            counts,
            (joined["a"].to_numpy() - 1, joined["b"].to_numpy() - 1),
            1.0,
        )
    return counts


def transition_matrix(counts: np.ndarray, laplace: float = LAPLACE) -> np.ndarray:
    """Row-normalised plug-in estimate with a Laplace pseudocount (Eq. 5)."""
    smoothed = counts + laplace
    return smoothed / smoothed.sum(axis=1, keepdims=True)


def top_class_probability(matrix: np.ndarray) -> np.ndarray:
    """``pi[a - 1] = P(next class in {1..TOP_CLASSES} | current class a)`` (Eq. 20)."""
    return matrix[:, :TOP_CLASSES].sum(axis=1)


def entropy_production(counts: np.ndarray, laplace: float = LAPLACE) -> float:
    """Eq. (6): the KL divergence between the forward joint and its time reverse."""
    smoothed = counts + laplace
    mu = smoothed / smoothed.sum()
    return float((mu * np.log(mu / mu.T)).sum())


# --------------------------------------------------------------------------- #
# the panel the chains are read on
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ChainPanel:
    """Decile paths and refit-scheduled transition matrices for one price panel.

    Everything here is a trailing-window function of prices, so a value at date
    ``t`` uses no bar after ``t``; the only date-ordering the class enforces is
    the refit schedule, which is checked in :meth:`matrix`.
    """

    mean_ret: Mapping[int, pd.DataFrame]   # tau_R -> date x symbol trailing mean daily return
    vol: Mapping[int, pd.DataFrame]        # tau_V -> date x symbol trailing realized vol
    eligible: pd.DataFrame                 # date x symbol boolean
    grid: tuple[pd.Timestamp, ...]         # the monthly grid the chains are estimated on

    def __post_init__(self) -> None:
        object.__setattr__(self, "_deciles", {})
        object.__setattr__(self, "_matrices", {})
        object.__setattr__(self, "_grid_paths", {})

    # ---- classification ---------------------------------------------------
    def _frame(self, kind: str, tau: int) -> pd.DataFrame:
        return self.mean_ret[tau] if kind == "R" else self.vol[tau]

    def classes(self, date: pd.Timestamp, names: Sequence[str], kind: str, tau: int) -> pd.Series:
        """Deciles of the ``kind`` statistic at ``date``, restricted to ``names``."""
        key = (date, kind, tau, len(names))
        cached = self._deciles.get(key)  # type: ignore[attr-defined]
        if cached is not None:
            return cached
        frame = self._frame(kind, tau)
        if date not in frame.index:
            raise KeyError(f"{date.date()} is not a session on the chain panel")
        present = [s for s in names if s in frame.columns]
        row = frame.loc[date, present]
        out = deciles(row, best="high" if kind == "R" else "low")
        self._deciles[key] = out  # type: ignore[attr-defined]
        return out

    def grid_path(self, kind: str, tau: int) -> dict[pd.Timestamp, pd.Series]:
        """Decile assignment on every monthly grid date, over that date's eligible set."""
        key = (kind, tau)
        cached = self._grid_paths.get(key)  # type: ignore[attr-defined]
        if cached is not None:
            return cached
        path: dict[pd.Timestamp, pd.Series] = {}
        for date in self.grid:
            if date not in self.eligible.index:
                continue
            names = self.eligible.columns[self.eligible.loc[date].to_numpy()]
            if len(names) == 0:
                continue
            path[date] = self.classes(date, list(names), kind, tau)
        self._grid_paths[key] = path  # type: ignore[attr-defined]
        return path

    # ---- the refit ---------------------------------------------------------
    def matrix(self, cutoff: pd.Timestamp, kind: str, tau: int) -> np.ndarray:
        """The chain fit on every grid transition *completing* strictly before ``cutoff``."""
        key = (cutoff, kind, tau)
        cached = self._matrices.get(key)  # type: ignore[attr-defined]
        if cached is not None:
            return cached
        path = self.grid_path(kind, tau)
        usable = [d for d in self.grid if d < cutoff]
        counts = pooled_counts(path, usable)
        total = float(counts.sum())
        if total < MIN_TRANSITIONS:
            raise ValueError(
                f"chain {kind}/tau{tau} with cutoff {cutoff.date()} pools only "
                f"{total:.0f} transitions (< {MIN_TRANSITIONS}); the estimate would be noise"
            )
        out = transition_matrix(counts)
        self._matrices[key] = out  # type: ignore[attr-defined]
        return out

    def pi(self, cutoff: pd.Timestamp, kind: str, tau: int) -> np.ndarray:
        return top_class_probability(self.matrix(cutoff, kind, tau))


def build_chain_panel(ctx: wf_family.Context, args: argparse.Namespace) -> ChainPanel:
    """Roll every trailing statistic once over the whole panel, then lay out the refits."""
    close = ctx.store.panel("close").reindex(ctx.store.calendar()).ffill(limit=FFILL_LIMIT)
    returns = close.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)

    mean_ret = {
        tau: returns.rolling(tau, min_periods=tau).mean() for tau in TAU_R_CHOICES
    }
    vol = {tau: returns.rolling(tau, min_periods=tau).std() for tau in TAU_V_CHOICES}

    sessions = ctx.store.sessions(args.warmup_start, args.end)
    eligible = ctx.universe.eligible_panel.reindex(index=sessions).fillna(False).astype(bool)
    grid = tuple(rebalance_dates(sessions, "monthly"))
    return ChainPanel(mean_ret=mean_ret, vol=vol, eligible=eligible, grid=grid)


def refit_cutoff(args: argparse.Namespace, start: pd.Timestamp, end: pd.Timestamp) -> pd.Timestamp:
    """The transition cutoff for the run window ``[start, end]``.

    A train window is the only kind that opens at ``--train-start``; it may see
    its own transitions, exactly as it sees its own returns, because a train
    metric is in-sample by construction and its only job is to rank the grid. A
    blind window sees nothing that has not completed before it opens.
    """
    if start <= pd.Timestamp(args.train_start):
        return end + pd.Timedelta(days=1)
    # A blind window's chain stops where the window opens. Nothing else is
    # acceptable here, so it is an assertion rather than a convention.
    assert start > pd.Timestamp(args.train_start)
    return start


# --------------------------------------------------------------------------- #
# the book
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ChainParams:
    """One family cell. ``lam is None`` means the paper's regime switch."""

    top_n: int
    tau_r: int
    tau_v: int
    lam: float | None

    @property
    def label(self) -> str:
        weight = "regime" if self.lam is None else f"l{self.lam:g}"
        return f"{weight}_n{self.top_n}_r{self.tau_r}_v{self.tau_v}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "lambda": "regime" if self.lam is None else float(self.lam),
            "top_n": int(self.top_n),
            "tau_r": int(self.tau_r),
            "tau_v": int(self.tau_v),
        }


def load_market_close(path: Path = NIFTY500_CSV) -> pd.Series:
    """NIFTY 500 close, the state variable of the paper's regime switch."""
    frame = pd.read_csv(path)
    series = pd.Series(
        pd.to_numeric(frame["close"], errors="coerce").to_numpy(),
        index=pd.to_datetime(frame["date"]),
    ).dropna()
    return series[~series.index.duplicated(keep="last")].sort_index()


def regime_lambda_series(calendar: pd.DatetimeIndex, market: pd.Series) -> pd.Series:
    """``REGIME_LAMBDA_UP`` where the trailing 63-session index return is positive.

    The index is put on the equity calendar with a forward fill, so a date reads
    the last index close at or before it and never one after it.
    """
    aligned = market.reindex(market.index.union(calendar)).ffill().reindex(calendar)
    trailing = aligned / aligned.shift(REGIME_WINDOW) - 1.0
    return pd.Series(
        np.where(trailing.to_numpy() > 0.0, REGIME_LAMBDA_UP, REGIME_LAMBDA_DOWN),
        index=calendar,
        dtype=float,
    ).where(trailing.notna(), REGIME_LAMBDA_DOWN)


def chain_weights(
    panel: ChainPanel,
    view: MarketView,
    params: ChainParams,
    *,
    lam: float,
    cutoff: pd.Timestamp,
    tie_break: str,
) -> pd.Series:
    """Score the eligible names by Eq. (21) and equal-weight the best ``top_n``."""
    names = view.eligible
    c_r = panel.classes(view.as_of, names, "R", params.tau_r)
    c_v = panel.classes(view.as_of, names, "V", params.tau_v)
    common = c_r.index.intersection(c_v.index)
    if len(common) < params.top_n:
        return pd.Series(dtype=float)

    pi_r_row = panel.pi(cutoff, "R", params.tau_r)
    pi_v_row = panel.pi(cutoff, "V", params.tau_v)
    pi_r = pd.Series(pi_r_row[c_r.loc[common].to_numpy() - 1], index=common)
    pi_v = pd.Series(pi_v_row[c_v.loc[common].to_numpy() - 1], index=common)

    frame = pd.DataFrame({"score": (1.0 - lam) * pi_r + lam * pi_v, "pi_r": pi_r})
    if tie_break == "stat":
        # The finest information the chain's own inputs carry, and the only thing
        # that separates the tens of names sharing a (c_R, c_V) cell.
        frame["raw_r"] = panel.mean_ret[params.tau_r].loc[view.as_of, common]
        frame["raw_v"] = panel.vol[params.tau_v].loc[view.as_of, common]
        order = frame.sort_values(
            ["score", "pi_r", "raw_r", "raw_v"], ascending=[False, False, False, True]
        )
    else:
        frame = frame.sort_index()
        order = frame.sort_values(["score", "pi_r"], ascending=[False, False], kind="stable")

    picks = list(order.index[: params.top_n])
    return pd.Series(1.0 / params.top_n, index=picks, dtype=float)


# --------------------------------------------------------------------------- #
# diagnostics: is Halperin's asymmetry true in India?
# --------------------------------------------------------------------------- #
def chain_diagnostics(
    panel: ChainPanel, kind: str, tau: int, until: pd.Timestamp | None
) -> dict[str, Any]:
    """Persistence and one-step forecastability of one chain over one window."""
    path = panel.grid_path(kind, tau)
    dates = [d for d in panel.grid if until is None or d < until]
    counts = pooled_counts(path, dates)
    matrix = transition_matrix(counts)
    mu = counts / counts.sum()

    top = slice(0, TOP_CLASSES)
    top_mass = counts[top, :].sum()
    stay_top = counts[top, top].sum() / top_mass if top_mass else float("nan")

    # One-step accuracy of the chain's own point forecast: for each realised
    # transition, did the name land in the row's argmax class? Compared against
    # 1/K, which is what a uniform guess scores by construction of the marginal.
    predicted = matrix.argmax(axis=1)
    hits = counts[np.arange(K), predicted].sum()

    multistep = {}
    for step in (1, 2, 3):
        step_counts = pooled_counts(path, dates, step=step)
        step_top_mass = step_counts[top, :].sum()
        empirical = step_counts[top, top].sum() / step_top_mass if step_top_mass else float("nan")
        power = np.linalg.matrix_power(matrix, step)
        markov = float(power[top, top].sum() / TOP_CLASSES)
        multistep[f"step{step}"] = {
            "empirical_stay_top2": round(float(empirical), 4),
            "markov_prediction": round(markov, 4),
        }

    return {
        "chain": kind,
        "tau": tau,
        "window_end": None if until is None else str(until.date()),
        "n_transitions": int(counts.sum()),
        "diagonal_mass": round(float(np.trace(mu)), 4),
        "diagonal_mass_uniform": round(1.0 / K, 4),
        "stay_top2": round(float(stay_top), 4),
        "stay_top2_uniform": round(TOP_CLASSES / K, 4),
        "argmax_accuracy": round(float(hits / counts.sum()), 4),
        "argmax_accuracy_uniform": round(1.0 / K, 4),
        "entropy_production": round(entropy_production(counts), 5),
        "pi_top2_by_class": [round(float(v), 4) for v in top_class_probability(matrix)],
        "pi_monotone_decreasing": bool(
            np.all(np.diff(top_class_probability(matrix)) <= 1e-12)
        ),
        "multistep": multistep,
    }


def run_diagnostics(panel: ChainPanel, args: argparse.Namespace) -> dict[str, Any]:
    train_only = pd.Timestamp(args.first_test_start)
    report: dict[str, Any] = {
        "note": (
            "train_only pools transitions completing before the first blind fold; "
            "full_sample uses every transition on the panel and is a description of "
            "the data, not something a book could have known"
        ),
        "grid_start": str(panel.grid[0].date()),
        "grid_end": str(panel.grid[-1].date()),
        "n_grid_dates": len(panel.grid),
        "train_only": [],
        "full_sample": [],
    }
    for kind, taus in (("R", TAU_R_CHOICES), ("V", TAU_V_CHOICES)):
        for tau in taus:
            report["train_only"].append(chain_diagnostics(panel, kind, tau, train_only))
            report["full_sample"].append(chain_diagnostics(panel, kind, tau, None))

    print(f"\nchain diagnostics, monthly grid {report['grid_start']} -> {report['grid_end']}")
    header = f"{'window':<11}{'chain':<8}{'tau':>5}{'N':>9}{'diag':>8}{'top2':>8}{'argmax':>9}{'sigma':>9}"
    for window in ("train_only", "full_sample"):
        print(header if window == "train_only" else "")
        for row in report[window]:
            name = "return" if row["chain"] == "R" else "vol"
            print(
                f"{window:<11}{name:<8}{row['tau']:>5}{row['n_transitions']:>9}"
                f"{row['diagonal_mass']:>8.3f}{row['stay_top2']:>8.3f}"
                f"{row['argmax_accuracy']:>9.3f}{row['entropy_production']:>9.4f}"
            )
    print(f"{'uniform':<11}{'-':<8}{'-':>5}{'-':>9}{1/K:>8.3f}{TOP_CLASSES/K:>8.3f}{1/K:>9.3f}{0.0:>9.4f}")
    return report


# --------------------------------------------------------------------------- #
# families
# --------------------------------------------------------------------------- #
FAMILY_AXES: Final[dict[str, tuple[str, ...]]] = {
    "omd_static": ("lam", "top_n", "tau_r", "tau_v"),
    "omd_regime": ("top_n", "tau_r", "tau_v"),
}
DEFAULT_GRIDS: Final[dict[str, str]] = {
    "omd_static": "lam=0,0.25,0.5,0.75,1.0;top_n=8,15,30;tau_r=126,252;tau_v=63,126",
    "omd_regime": "top_n=8,15,30;tau_r=126,252;tau_v=63,126",
}


def build_combos(family: str, axes: Mapping[str, list[str]]) -> list[ChainParams]:
    names = FAMILY_AXES[family]
    combos = []
    for values in itertools.product(*(axes[n] for n in names)):
        kw = dict(zip(names, values))
        combos.append(
            ChainParams(
                top_n=int(kw["top_n"]),
                tau_r=int(kw["tau_r"]),
                tau_v=int(kw["tau_v"]),
                lam=None if family == "omd_regime" else float(kw["lam"]),
            )
        )
    return combos


def validate(params: ChainParams) -> None:
    if params.top_n < 1:
        raise ValueError("top_n must be >= 1")
    if params.tau_r not in TAU_R_CHOICES:
        raise ValueError(f"tau_r must be one of {TAU_R_CHOICES}")
    if params.tau_v not in TAU_V_CHOICES:
        raise ValueError(f"tau_v must be one of {TAU_V_CHOICES}")
    if params.lam is not None and not 0.0 <= params.lam <= 1.0:
        raise ValueError("lambda must be in [0, 1]")


PARAM_FIELDS: Final[dict[str, Any]] = {
    "lambda": lambda p: "regime" if p.lam is None else p.lam,
    "top_n": lambda p: p.top_n,
    "tau_r": lambda p: p.tau_r,
    "tau_v": lambda p: p.tau_v,
}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--family", choices=sorted(FAMILY_AXES), default=None)
    p.add_argument("--diagnostics", action="store_true",
                   help="write the chain persistence/forecastability table and stop")
    p.add_argument("--tie-break", choices=TIE_BREAKS, default="stat")
    wf_family.add_common_args(p, default_grid="")
    args = p.parse_args()

    if not args.diagnostics and args.family is None:
        p.error("--family is required unless --diagnostics is given")

    ctx = wf_family.build_context(args)
    if args.family == "omd_regime":
        ctx = wf_family.with_data_inputs(ctx, NIFTY500_CSV)
    panel = build_chain_panel(ctx, args)
    print(f"  chain grid: {len(panel.grid)} monthly dates "
          f"{panel.grid[0].date()} -> {panel.grid[-1].date()}")

    args.out.mkdir(parents=True, exist_ok=True)
    if args.diagnostics:
        report = run_diagnostics(panel, args)
        (args.out / "chain_diagnostics.json").write_text(json.dumps(report, indent=2))
        print(f"wrote {args.out / 'chain_diagnostics.json'}")
        return 0

    if not args.grid:
        args.grid = DEFAULT_GRIDS[args.family]
    combos = build_combos(args.family, wf_family.parse_axes(args.grid, FAMILY_AXES[args.family]))
    if not combos:
        raise ValueError("empty --grid")
    for params in combos:
        validate(params)

    lambdas = (
        regime_lambda_series(ctx.store.calendar(), load_market_close())
        if args.family == "omd_regime"
        else None
    )

    cutoffs: dict[tuple[pd.Timestamp, pd.Timestamp], pd.Timestamp] = {}

    def weight_fn(params: ChainParams, cutoff: pd.Timestamp):
        def inner(view: MarketView) -> pd.Series:
            lam = params.lam if lambdas is None else float(lambdas.loc[view.as_of])
            return chain_weights(
                panel, view, params, lam=lam, cutoff=cutoff, tie_break=args.tie_break
            )

        return inner

    def run(params: ChainParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        cutoff = refit_cutoff(args, start, end)
        cutoffs[(start, end)] = cutoff
        cfg = PortfolioConfig(
            strategy=f"{args.family}_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=params.top_n,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=weight_fn(params, cutoff),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        """Run one portfolio while parameters and chain refits change by fold."""
        if not schedule:
            raise ValueError("empty OOS parameter schedule")
        for item in schedule:
            cutoffs[(item.test_start, item.test_end)] = refit_cutoff(
                args, item.test_start, item.test_end
            )

        def scheduled_weight_fn(view: MarketView) -> pd.Series:
            item = next(
                (item for item in schedule if item.active_start <= view.as_of <= item.active_end),
                None,
            )
            if item is None:
                raise RuntimeError(
                    f"no locked parameters cover decision date {view.as_of.date()}"
                )
            params = item.params
            if not isinstance(params, ChainParams):
                raise TypeError(f"expected ChainParams, got {type(params).__name__}")
            cutoff = cutoffs[(item.test_start, item.test_end)]
            lam = params.lam if lambdas is None else float(lambdas.loc[view.as_of])
            return chain_weights(
                panel,
                view,
                params,
                lam=lam,
                cutoff=cutoff,
                tie_break=args.tie_break,
            )

        cfg = PortfolioConfig(
            strategy=f"{args.family}_continuous_walkforward",
            rebalance=ctx.settings.rebalance,
            top_n=max(item.params.top_n for item in schedule),
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store,
            cfg,
            start,
            end,
            weight_fn=scheduled_weight_fn,
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    wf_family.walk_forward(
        ctx, args,
        strategy=f"{args.family}_walkforward",
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields=PARAM_FIELDS,
        # Ties break toward the wider book, as every family on this leaderboard does.
        tie_break=lambda c: float(c.top_n),
        extra_summary=lambda: {
            "paper": "arXiv 2607.27461 OMD-Portfolio, Eq. (3), (5), (20), (21)",
            "sleeve": "long-only only; no long-short leg, no covariate conditioning",
            "tie_break": args.tie_break,
            "n_classes": K,
            "laplace": LAPLACE,
            "refit_cutoffs": {
                f"{s.date()}..{e.date()}": str(c.date()) for (s, e), c in sorted(cutoffs.items())
            },
            "regime_index": str(NIFTY500_CSV) if args.family == "omd_regime" else None,
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
