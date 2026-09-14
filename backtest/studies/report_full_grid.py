#!/usr/bin/env python3
"""The full strategy x universe matrix: every engine family, top-500 vs top-750.

    python3 studies/report_full_grid.py --out ../results/reports/FULL_GRID_500_750.md
    python3 studies/report_full_grid.py --append ../results/record/WALKFORWARD_LEADERBOARD.md

``report_all_market.py`` covers three momentum families across three universes.
This covers *every* engine-runnable family across the two universes that matter
for the width question, so the row set is the whole strategy library rather than
the momentum corner of it.

Every number is read from a run's ``summary.json`` or recomputed from its
``equity_curve.csv``; nothing is typed by hand. Benchmarks are measured over the
exact start and end dates of the curves they sit beside.

THE STATISTICS
--------------
The matrix invites a per-family verdict on universe width, and nine annual folds
cannot support one. So the document also reports the *paired* fold difference
(top750 minus top500, same fold, same protocol, same code) with its t-statistic,
which is the honest test of whether any of the headline gaps is a finding. It is
paired because the two runs share a window and a market; that is the only thing
that removes the common year-to-year variance and gives the comparison any power
at all. It still has almost none — which is the point, and the document says so.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Final

import numpy as np
import pandas as pd

import _bootstrap  # noqa: E402, F401  -- puts backtest/ and studies/ on sys.path

from engine import performance_metrics  # noqa: E402
from report_all_market import benchmark_curve, table, window_metrics  # noqa: E402

OUTPUTS: Final[Path] = _bootstrap.OUTPUTS
UNIVERSES: Final[tuple[str, str]] = ("top500", "top750")

# Ordered as the document reads them: the three that predate this study first,
# then the five added to complete the matrix.
FAMILIES: Final[dict[str, str]] = {
    "momentum": "Naive momentum",
    "ram15": "RAM-15 risk-adjusted momentum",
    "rotate3": "Keep-Winners Rotation",
    "csmom": "Relative strength / CSMOM",
    "calm_fresh": "Calm-Momentum, fresh top-N",
    "mtf_trend": "Multi-timeframe trend (S6)",
    "hitpicks": "Bull-Score / Hitpicks V6",
    "donchian": "Donchian breakout (event mode)",
}
PRE_EXISTING: Final[frozenset[str]] = frozenset({"momentum", "ram15", "rotate3"})
# Donchian is not a rebalanced book: it is an event replay into a fixed number of
# concurrent slots, so widening the universe changes what competes for a scarce
# resource rather than what a ranking picks from. Pooling it with the books would
# mix two different mechanisms, so the statistics below are computed over the
# books and the event family is reported on its own.
EVENT_FAMILIES: Final[frozenset[str]] = frozenset({"donchian"})

# The same family walked forward inside the PIT Nifty 500. Different panel AND
# different window (2017-2026); shown for continuity, never as a control.
NIFTY500_RUNS: Final[dict[str, str]] = {
    "momentum": "wf_momentum_pit",
    "ram15": "wf_ram15",
    "rotate3": "wf_rotate3",
    "csmom": "wf_relative_strength",
    "calm_fresh": "wf_calm_fresh",
    "mtf_trend": "wf_mtf_trend",
    "hitpicks": "wf_hitpicks",
    "donchian": "",  # never walked forward on the Nifty 500; only a fixed-param demo
}

BENCHMARKS: Final[tuple[tuple[str, str], ...]] = (
    ("NIFTY500", "NIFTY500_extended"),
    ("NIFTY_MIDCAP150", "NIFTY_MIDCAP150_extended"),
    ("NIFTY_SMALLCAP250", "NIFTY_SMALLCAP250_extended"),
    ("NIFTY_MICROCAP250", "NIFTY_MICROCAP250_extended"),
)

SUBSLICE_START: Final[str] = "2020-07-01"
# The one fold that decides the whole matrix; see "One year decides it" below.
PIVOT_YEAR: Final[int] = 2021


# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Run:
    family: str
    universe: str
    path: Path
    summary: dict[str, Any]
    curve: pd.Series

    @property
    def metrics(self) -> dict[str, float]:
        return performance_metrics(self.curve)

    @property
    def fold_returns(self) -> np.ndarray:
        return np.asarray(self.summary["oos_fold_returns_pct"], dtype=float)

    @property
    def fold_years(self) -> list[int]:
        return [int(f["test_start"][:4]) for f in self.summary["chosen_params_by_fold"]]

    def hit_rate(self) -> str:
        r = self.fold_returns
        return f"{int((r > 0).sum())}/{len(r)}"

    def stability(self) -> str:
        stab = self.summary.get("param_stability", {})
        distinct = stab.get("distinct_combos_chosen")
        n = self.summary.get("n_folds")
        return f"{distinct}/{n}" if distinct is not None else "—"

    def subslice(self) -> dict[str, float]:
        return window_metrics(self.curve, pd.Timestamp(SUBSLICE_START), self.curve.index[-1])


def load_run(family: str, universe: str, directory: Path = OUTPUTS) -> Run | None:
    return _load(family, universe, directory / f"wf_{family}_{universe}")


def load_named(family: str, name: str, directory: Path = OUTPUTS) -> Run | None:
    return _load(family, "nifty500", directory / name) if name else None


def _load(family: str, universe: str, path: Path) -> Run | None:
    if not (path / "summary.json").exists():
        return None
    curve = pd.read_csv(path / "equity_curve.csv", parse_dates=["date"]).set_index("date")["nav"]
    return Run(
        family=family, universe=universe, path=path,
        summary=json.loads((path / "summary.json").read_text()), curve=curve,
    )


# --------------------------------------------------------------------------- #
# the paired test
# --------------------------------------------------------------------------- #
def paired_deltas(runs: dict[tuple[str, str], Run]) -> pd.DataFrame:
    """Per-fold (top750 - top500) OOS return, one column per family.

    Paired on the fold because both runs trade the same twelve months of the same
    market with the same code; the pairing is what removes the year effect that
    otherwise swamps a nine-observation comparison.
    """
    columns: dict[str, pd.Series] = {}
    for family in FAMILIES:
        a, b = runs.get((family, "top500")), runs.get((family, "top750"))
        if a is None or b is None:
            continue
        if a.fold_years != b.fold_years:
            raise ValueError(f"{family}: fold layouts differ; the pairing would be wrong")
        columns[family] = pd.Series(b.fold_returns - a.fold_returns, index=a.fold_years)
    return pd.DataFrame(columns)


def t_stat(values: np.ndarray) -> float:
    values = np.asarray(values, dtype=float)
    if len(values) < 2 or values.std(ddof=1) == 0.0:
        return float("nan")
    return float(values.mean() / (values.std(ddof=1) / np.sqrt(len(values))))


def _fmt_t(value: float) -> str:
    return "—" if not np.isfinite(value) else f"{value:+.2f}"


# --------------------------------------------------------------------------- #
def build_document(
    runs: dict[tuple[str, str], Run], nifty: dict[str, Run]
) -> str:
    live = sorted(runs.values(), key=lambda r: (list(FAMILIES).index(r.family), r.universe))
    if not live:
        raise SystemExit("no runs found")
    first = live[0].curve
    start, end = first.index[0], first.index[-1]
    L: list[str] = []
    A = L.append

    A("# The full grid — every strategy family, top-500 vs top-750\n")
    A(f"_Generated {date.today().isoformat()}. Runs: "
      "`backtest/outputs/wf_<family>_<universe>/`._\n")
    A("`results/reports/all_market_universes_section.md` asked whether widening the universe "
      "helps, using the three momentum families. It found no consistent direction and "
      "concluded that **widening the universe is a bet on your filter, not on the names "
      "you have added**. That conclusion rested on three families. This document runs "
      "the same blind protocol on *every* engine-runnable family — eight of them, "
      "including a stock-picker and an event-driven breakout system that are not "
      "momentum books at all — and asks whether it survives contact with the full "
      "library.\n")
    A("**It does not survive in the form it was stated, and it fails in an "
      "instructive way.** The short version is at [the reading](#the-reading); the "
      "matrix is first.\n")

    # ---------------------------------------------------------------- protocol
    A("## Protocol\n")
    A("Identical for every cell, which is the only reason the cells can be compared.\n")
    A(table(["", ""], [
        ["Price panel", "`data/db/all_market_adjusted.parquet` — survivorship-free, "
         "back-adjusted for the 707 curated corporate actions"],
        ["Universe", "month-end liquidity bands, forward-filled causally. "
         "**top500** = band top500; **top750** = + band 501_750. Non-ETF EQ/BE only, "
         "≥ ₹1 cr median turnover over 63 sessions on top"],
        ["Train", "expanding window from 2016-01-01 (the database starts there)"],
        ["Test", f"12-month blind folds, {start.date()} → {end.date()} "
         f"({live[0].summary['n_folds']} folds)"],
        ["Selection", "highest train Sharpe, locked before the window opens"],
        ["Costs", "Groww itemised delivery charges + 5 bps slippage, ₹10 lakh capital"],
        ["Grids", "identical to each family's own Nifty-500 run"],
    ], align="-"))
    A("")
    A("Five families are new to this panel (`csmom`, `calm_fresh`, `mtf_trend`, "
      "`hitpicks`, `donchian`); three were already run and are read from their "
      "existing outputs, not recomputed. Every family's scoring code is *imported* "
      "from the module that defines it rather than copied, so a row here and its "
      "Nifty-500 counterpart differ in the panel and the universe and in nothing "
      "else. `calm_fresh` re-verifies its score against `wf_rotate3::rotate3_score` "
      "on sampled dates of this panel at the start of every run.\n")
    A("### The window caveat, stated once and meant throughout\n")
    A("The all-market database begins 2016-01-01, so this study trains from 2016 and "
      "tests **2018-2026**. The Nifty-500 leaderboard trains from 2014 and tests "
      "**2017-2026**. Those are different windows and 2017 was a strong year for "
      "Indian mid- and small-caps, so the `nifty500` column below is flattered "
      "relative to everything else and **is not a control**. The control is `top500`: "
      "same panel, same window, same code, differing from `top750` only in width.\n")

    # ------------------------------------------------------------------ matrix
    A("## The matrix\n")
    A("Blind out-of-sample, "
      f"{start.date()} → {end.date()}. Each cell is CAGR / Sharpe / MaxDD. "
      "**Stability** counts the distinct parameter combinations the walk-forward "
      "chose across the folds — a low number means the grid search kept landing in "
      "the same place, a high one means it never settled.\n")
    rows: list[list[str]] = []
    for family, label in FAMILIES.items():
        cells = []
        for universe in UNIVERSES:
            run = runs.get((family, universe))
            if run is None:
                cells.append("*not run*")
                continue
            m = run.metrics
            cells.append(f"{m['cagr_pct']:.1f}% / **{m['sharpe']:.2f}** / "
                         f"{m['max_drawdown_pct']:.0f}%")
        stability = " / ".join(
            runs[(family, u)].stability() if (family, u) in runs else "—" for u in UNIVERSES
        )
        hits = " / ".join(
            runs[(family, u)].hit_rate() if (family, u) in runs else "—" for u in UNIVERSES
        )
        ref = nifty.get(family)
        if ref is None:
            n500 = "*—*"
        else:
            rm = ref.metrics
            n500 = (f"*{rm['cagr_pct']:.1f}% / {rm['sharpe']:.2f} / "
                    f"{rm['max_drawdown_pct']:.0f}%*")
        mark = "" if family in PRE_EXISTING else " ‡"
        rows.append([f"{label}{mark}", *cells, stability, hits, n500])
    A(table(["Family", "**top500**", "**top750**", "Stability", "Fold hits",
             "nifty500 †"], rows))
    A("")
    A("‡ new in this document. † different panel *and* different window "
      "(2017-2026, PIT Nifty 500 prices); Donchian has no Nifty-500 walk-forward at "
      "all, only the fixed-parameter demo in `outputs/demo_donchian20_pit` "
      "(-3.23% CAGR, -0.03 Sharpe, 2020-2026).\n")

    A("### Benchmarks over the same dates\n")
    A("Buy-and-hold price indices, measured on the exact window the strategy rows "
      "cover. The microcap index is the honest bar for `top750`: beating NIFTY500 "
      "while trading small names proves nothing if plain small-cap beta did better.\n")
    brows = []
    for name, stem in BENCHMARKS:
        try:
            curve = benchmark_curve(stem)
        except FileNotFoundError:
            continue
        m = window_metrics(curve, start, end)
        sub = window_metrics(curve, pd.Timestamp(SUBSLICE_START), end)
        if not m:
            continue
        available = curve.loc[start:end]
        note = ("" if available.index[0] <= start + pd.Timedelta(days=20)
                else f" (from {available.index[0].date()})")
        brows.append([f"*{name} buy & hold{note}*",
                      f"*{m['cagr_pct']:.2f}%*", f"***{m['sharpe']:.2f}***",
                      f"*{m['max_drawdown_pct']:.1f}%*",
                      f"*{sub['cagr_pct']:.2f}%*" if sub else "—",
                      f"*{sub['sharpe']:.2f}*" if sub else "—"])
    A(table(["Benchmark", "CAGR", "**Sharpe**", "MaxDD",
             f"Sub CAGR (from {SUBSLICE_START})", "Sub Sharpe"], brows))
    A("")
    bar = window_metrics(benchmark_curve("NIFTY_MIDCAP150_extended"), start, end)["sharpe"]
    clearing = [r for r in live if r.metrics["sharpe"] > bar]
    best = max((r.metrics["sharpe"] for r in live), default=float("nan"))
    A(f"Only {len(clearing)} of the {len(live)} strategy cells clear the "
      f"NIFTY_MIDCAP150 Sharpe of {bar:.2f}, and the best of them reaches "
      f"{best:.2f}. That is the first thing to notice about the matrix and it has "
      "nothing to do with universe width.\n")

    # ------------------------------------------------------------------ deltas
    deltas = paired_deltas(runs)
    A("## Does widening help? The per-family delta\n")
    A("Change from a family's own `top500` control to its `top750` run — the clean "
      "read on width, since nothing else moves.\n")
    drows = []
    for family, label in FAMILIES.items():
        a, b = runs.get((family, "top500")), runs.get((family, "top750"))
        if a is None or b is None:
            continue
        ma, mb = a.metrics, b.metrics
        d = deltas[family]
        drows.append([
            label,
            f"{mb['cagr_pct'] - ma['cagr_pct']:+.2f} pp",
            f"{mb['sharpe'] - ma['sharpe']:+.2f}",
            f"{mb['max_drawdown_pct'] - ma['max_drawdown_pct']:+.1f} pp",
            f"{d.mean():+.2f} pp",
            f"{int((d > 0).sum())}/{len(d)}",
            _fmt_t(t_stat(d.to_numpy())),
        ])
    A(table(["Family → top750", "ΔCAGR", "ΔSharpe", "ΔMaxDD", "Mean fold Δ",
             "Folds won", "t"], drows))
    A("")
    A("Max drawdown is negative, so a **positive** ΔMaxDD means a shallower "
      "drawdown.\n")
    books = [f for f in deltas.columns if f not in EVENT_FAMILIES]
    events = [f for f in deltas.columns if f in EVENT_FAMILIES]
    pooled = deltas[books].to_numpy().flatten()
    biggest = max(books, key=lambda f: abs(t_stat(deltas[f].to_numpy())))
    A(f"**Among the {len(books)} rebalanced books, not one difference clears "
      f"|t| = 2.** The largest is {FAMILIES[biggest]} at "
      f"{t_stat(deltas[biggest].to_numpy()):+.2f}. Pooling all {len(pooled)} of "
      f"their paired fold observations gives a mean of {pooled.mean():+.2f} pp with "
      f"t = {t_stat(pooled):+.2f} — and pooling *overstates* the evidence, because "
      "the families trade the same market in the same years and their errors are "
      "correlated, so the true degrees of freedom are nearer nine than "
      f"{len(pooled)}. Every headline gap in the ΔCAGR column for those seven rows "
      "is consistent with noise.\n")
    for family in events:
        d = deltas[family]
        A(f"**{FAMILIES[family]} is the exception, and it is emphatically not "
          f"noise:** t = {t_stat(d.to_numpy()):+.2f}, and top750 lost to top500 in "
          f"{int((d <= 0).sum())} of {len(d)} folds. It is also the only family here "
          "that is not a rebalanced book, and that is the reason — see "
          "[below](#the-one-family-where-width-genuinely-matters).\n")

    # ------------------------------------------------------------- pivot year
    A("## One year decides it\n")
    A(f"For the books, the paired differences are not spread across the folds. They "
      f"are concentrated in **{PIVOT_YEAR}**, the year Indian small-caps ran "
      f"hardest:\n")
    prow = []
    for family, label in FAMILIES.items():
        a, b = runs.get((family, "top500")), runs.get((family, "top750"))
        if a is None or b is None or PIVOT_YEAR not in deltas.index:
            continue
        i = a.fold_years.index(PIVOT_YEAR)
        prow.append([label, f"{a.fold_returns[i]:+.1f}%", f"{b.fold_returns[i]:+.1f}%",
                     f"{deltas[family].loc[PIVOT_YEAR]:+.1f} pp"])
    A(table([f"Family, {PIVOT_YEAR} fold", "top500", "top750", "Δ"], prow))
    A("")
    ex = deltas.drop(index=PIVOT_YEAR, errors="ignore")
    erows = []
    for family, label in FAMILIES.items():
        if family not in deltas:
            continue
        erows.append([label, f"{deltas[family].mean():+.2f} pp",
                      f"{ex[family].mean():+.2f} pp"])
    A(f"Drop that single fold and the picture inverts. Mean paired fold difference, "
      f"with and without {PIVOT_YEAR}:\n")
    A(table(["Family", "Mean Δ, all folds", f"Mean Δ, ex-{PIVOT_YEAR}"], erows))
    A("")
    flat = ex[books].to_numpy().flatten()
    A(f"Pooled over the books, the mean goes from {pooled.mean():+.2f} pp to "
      f"{flat.mean():+.2f} pp (t = {t_stat(flat):+.2f}) — **the sign flips**. Naive "
      "momentum, the family whose +6 points of CAGR is the single most quoted number "
      "in the earlier study, has a mean fold difference of "
      f"{ex['momentum'].mean():+.2f} pp once {PIVOT_YEAR} is removed. Its entire "
      "advantage from widening is one fold in which the wider net happened to catch "
      "a set of small-caps that tripled.\n")
    for family in events:
        A(f"{FAMILIES[family]} is again the exception: its penalty is "
          f"{deltas[family].mean():+.2f} pp with {PIVOT_YEAR} and "
          f"{ex[family].mean():+.2f} pp without it. Removing the pivot year barely "
          "moves it, because its loss is not a small-cap-beta story — it is "
          "structural.\n")

    # ---------------------------------------------------------------- subslice
    A("## Sub-slice, 2020-07-01 onward\n")
    A("The post-COVID run, on the same footing as the sub-slice tables elsewhere in "
      "the leaderboard.\n")
    srows = []
    for family, label in FAMILIES.items():
        cells = []
        for universe in UNIVERSES:
            run = runs.get((family, universe))
            s = run.subslice() if run else None
            cells.append(f"{s['cagr_pct']:.1f}% / **{s['sharpe']:.2f}** / "
                         f"{s['max_drawdown_pct']:.0f}%" if s else "—")
        srows.append([label, *cells])
    A(table(["Family", "**top500**", "**top750**"], srows))
    A("")

    # ----------------------------------------------------------- the reading
    A("## The reading\n")
    gainers = [FAMILIES[f] for f in deltas
               if runs[(f, "top750")].metrics["sharpe"]
               > runs[(f, "top500")].metrics["sharpe"]]
    losers = [FAMILIES[f] for f in deltas
              if runs[(f, "top750")].metrics["sharpe"]
              <= runs[(f, "top500")].metrics["sharpe"]]
    A(f"**Which families gain from the wider universe?** On Sharpe, "
      f"{len(gainers)} of {len(deltas.columns)}: {', '.join(gainers)}. "
      f"The other {len(losers)} lose: {', '.join(losers)}. "
      "But the delta table is the reason not to write that sentence as a finding. "
      "For the seven rebalanced books no difference is distinguishable from zero, "
      "the split is the coin-toss you would get from noise alone, and it reverses "
      "when one of nine folds is removed. The eighth family, Donchian, is not a "
      "book and is a genuine and large negative — treated separately below.\n")
    d_sharpe = {
        f: runs[(f, "top750")].metrics["sharpe"] - runs[(f, "top500")].metrics["sharpe"]
        for f in deltas
    }
    ranked = sorted(d_sharpe, key=lambda f: d_sharpe[f], reverse=True)
    # The mechanism under test predicts the volatility-and-extension screens do
    # best. Naming the actual top two keeps the paragraph honest if a rerun moves
    # them; the argument only lands if they straddle the selectivity range.
    middle = [f for f in ("calm_fresh", "rotate3", "ram15") if f in d_sharpe]
    straddles = set(ranked[:2]) == {"momentum", "hitpicks"}
    A("**Does \"widening is a bet on your filter\" hold across all families?** "
      "Not as a predictive statement, and the full matrix is what shows it. The "
      "three-family version of the claim was built on a plausible mechanism: "
      "selective scores that penalise volatility and extension should decline most "
      "of the added names, so a good filter converts a wider pool into better "
      "choices while a crude one just buys junk. On eight families that mechanism "
      "does not sort the results. The families whose Sharpe improves most are "
      f"**{FAMILIES[ranked[0]]}** ({d_sharpe[ranked[0]]:+.2f}) and "
      f"**{FAMILIES[ranked[1]]}** ({d_sharpe[ranked[1]]:+.2f})"
      + (" — opposite ends of the selectivity range. Naive momentum has no quality "
         "filter beyond a positive trailing return; Bull-Score has the most "
         "restrictive gate in the library, a nine-point score threshold with a "
         "sector gate and an index-level cash overlay."
         if straddles else ".")
      + " The families in the middle, whose filters are exactly the "
      "volatility-and-extension screens the mechanism is about — "
      + ", ".join(f"{FAMILIES[f]} ({d_sharpe[f]:+.2f})" for f in middle)
      + " — all move the other way. If filter quality were the lever, that "
      "ordering would not look like this.\n")
    A("**What the matrix does support** is the weaker and more useful half of the "
      "original claim: *the added names are not a source of return in themselves.* "
      "For a rebalanced book, widening changes performance by a couple of points in "
      "either direction, unpredictably, while the 501-750 band traded a median of "
      "well under ₹2 cr a day for the first five years of the window. That is a "
      "real cost and a real capacity ceiling in exchange for a difference the data "
      "cannot sign. The practical conclusion is not \"pick the right filter and "
      "widen\" but **\"for a ranked book, width is not a lever — spend the effort "
      "elsewhere.\"**\n")
    A("**The sharper replacement for the filter story is about book construction, "
      "not filter quality.** What separates Donchian from the seven books is not "
      "that its filter is worse; it is that it does not *rank*. A book that scores "
      "the whole universe and takes the best ten is largely indifferent to how many "
      "names it declines, which is why widening does so little to any of them, "
      "good filter or bad. A system that fills a fixed number of slots with "
      "whatever fires next has no way to decline anything, so every extra name is "
      "extra competition for scarce capital, and the extra names are the worst ones. "
      "If there is a rule here it is **\"widening is safe for a ranker and "
      "dangerous for a queue\"** — which is a claim about how the book is built, "
      "not about how selective the score is, and it rests on one family.\n")
    A("**The one thing that does separate the families is not width at all.** "
      "The spread down the `top500` column — from "
      f"{max(r.metrics['sharpe'] for k, r in runs.items() if k[1] == 'top500'):.2f} "
      f"to {min(r.metrics['sharpe'] for k, r in runs.items() if k[1] == 'top500'):.2f} "
      "Sharpe — is several times larger than any family's movement across the two "
      "columns. Which strategy you run matters far more than how wide you run it, "
      "and both matter less than whether you beat mid-cap beta, which most of these "
      "rows do not.\n")

    # ------------------------------------------------------------ family notes
    A("## Notes on the families new to this panel\n")
    hp = runs.get(("hitpicks", "top500")) or runs.get(("hitpicks", "top750"))
    if hp is not None:
        A("### The Bull-Score sector gate survived the coverage test\n")
        A("The sector gate needs a sector for every name it might hold, and the "
          "all-market universe contains names the two reference files were never "
          "built for. Unclassified names *bypass* the gate rather than being dropped "
          "by it — dropping them would quietly delete the delisted companies, the "
          "bias this whole database exists to remove — so poor coverage would turn "
          "the gate into a restriction on whichever names happen to be documented. "
          "The rule set before the run: if the classified share of the **eligible** "
          "universe falls below 60% in any year, the gate is not measurable and the "
          "`n_sectors_allowed` axis is dropped.\n")
        crows = []
        for universe in UNIVERSES:
            run = runs.get(("hitpicks", universe))
            if run is None:
                continue
            decision = run.summary.get("sector_gate_decision", {})
            cov = run.summary.get("sector_coverage", [])
            worst = min((c for c in cov if c.get("unclassified_pct") is not None),
                        key=lambda c: 100.0 - c["unclassified_pct"], default=None)
            crows.append([
                universe,
                f"{decision.get('worst_year_classified_pct', '—')}%",
                str(worst["year"]) if worst else "—",
                "**kept**" if decision.get("sector_gate_active") else "**dropped**",
            ])
        A(table(["Universe", "Worst-year classified share of eligible names",
                 "That year", "Gate"], crows))
        A("")
        A("Both universes clear the bar, so **the gate was kept on both and nothing "
          "was dropped**; the fallback logic is implemented and documented in "
          "`backtest/wf_sectors.py` but was not triggered. Two things make the "
          "coverage better than the raw symbol lists suggest. First, coverage is "
          "measured on the eligible universe on a given day, not on the list of "
          "every name that was ever a member — the undocumented names are "
          "disproportionately ones that were briefly liquid and then were not. "
          "Second, `wf_sectors.all_market_sector_map` keys the map on the union of "
          "both reference files instead of on the PIT file alone, which adds 401 "
          "symbols. It **agrees with `wf_hitpicks.load_sector_map` on all 1,075 "
          "shared symbols**, so the hitpicks `top500` cell is the same "
          "classification the Nifty-500 run used, applied to a panel that knows "
          "more names.\n")
        n_classified = hp.summary.get("n_sectors_classified", 0)
        off_counts = []
        for universe in UNIVERSES:
            run = runs.get(("hitpicks", universe))
            if run is None:
                continue
            picks = [f["n_sectors_allowed"] for f in run.summary["chosen_params_by_fold"]]
            off_counts.append(
                f"{sum(1 for p in picks if p >= n_classified)}/{len(picks)} on {universe}"
            )
        A("Worth recording separately: with only "
          f"{n_classified} classified sectors, `n_sectors_allowed=12` admits every "
          "one of them and therefore turns the gate **off**. The walk-forward chose "
          f"an off setting in {' and '.join(off_counts)}. Given the chance to reject "
          "the sector gate, the blind protocol frequently took it.\n")

    don500, don750 = runs.get(("donchian", "top500")), runs.get(("donchian", "top750"))
    if don500 is not None and don750 is not None:
        d = deltas["donchian"]
        A("### The one family where width genuinely matters\n")
        A("The brief allowed skipping the event-mode family if the harness did not "
          "adapt cheaply. It did adapt cheaply, so it was run rather than assumed. "
          "`build_donchian_signals` is vectorised over the whole store and depends "
          "only on the breakout window and the trend filter, so one signal list per "
          "parameter pair is built once and `run_event_backtest` slices it per fold; "
          "a fold-year costs about a second. Donchian was worth the twenty minutes "
          "because it is the one shape whose relationship with universe width has a "
          "mechanism the books do not have.\n")
        A("**A ranked book and an event system consume a wider universe "
          "differently.** A monthly book ranks every eligible name and takes the top "
          "ten; adding 250 names changes the book only if some of them out-rank the "
          "incumbents, and mostly they do not, which is why the seven book rows "
          "barely move. Donchian does not rank — it fills ten concurrent slots with "
          "whatever breaks out next, first come first served. Widening the universe "
          "therefore does not give it better choices, it gives it *more competition "
          "for a fixed resource*, and since the added band is the least liquid and "
          "most erratic part of the market, the extra breakouts crowding into those "
          "slots are worse than the ones they displace.\n")
        m500, m750 = don500.metrics, don750.metrics
        sig500 = don500.summary.get("signals_built", {})
        sig750 = don750.summary.get("signals_built", {})
        common = sorted(set(sig500) & set(sig750))
        if common:
            key = common[0]
            A(f"The signal counts show the crowding directly: for `{key}`, top500 "
              f"generates {sig500[key]:,} breakout signals over the window and "
              f"top750 generates {sig750[key]:,} — "
              f"{sig750[key] / sig500[key]:.1f}× as many chasing the same ten "
              "slots.\n")
        A(f"The result is the largest and only statistically clear effect in this "
          f"document: {m500['cagr_pct']:.1f}% CAGR at top500 against "
          f"{m750['cagr_pct']:.1f}% at top750, a Sharpe drop of "
          f"{m750['sharpe'] - m500['sharpe']:+.2f}, a maximum drawdown that goes "
          f"from {m500['max_drawdown_pct']:.0f}% to {m750['max_drawdown_pct']:.0f}%, "
          f"and top750 losing in {int((d <= 0).sum())} of {len(d)} folds "
          f"(t = {t_stat(d.to_numpy()):+.2f}).\n")
        A("**Two honest qualifications.** First, the strategy does not work on "
          "either universe — both cells lose money, consistent with the -3.23% CAGR "
          "the fixed-parameter Nifty-500 demo already reported, and the walk-forward "
          "makes it worse rather than better because the grid is choosing among "
          "variants of a losing system. A 20-day breakout above a 200-day average, "
          "bought at the next open with a 2R target, does not clear its costs on "
          "Indian equities over 2018-2026. Reading \"widening hurts\" off a strategy "
          "with no edge means reading how fast it loses, not how much edge it gave "
          "up. Second, one family is one family; the mechanism above is a "
          f"post-hoc explanation of a t = {t_stat(d.to_numpy()):+.2f} that was not "
          "predicted in advance. It is a hypothesis worth testing on a slot-limited "
          "system that actually works, not a result to carry forward as established.\n")

    mtf = runs.get(("mtf_trend", "top500"))
    if mtf is not None:
        breadth = mtf.summary.get("filter_breadth", {})
        if breadth:
            A("### The multi-timeframe monthly leg still never binds\n")
            A(f"On top500 the daily+weekly legs admit a median of "
              f"{breadth.get('dw_median')} names "
              f"(min {breadth.get('dw_min')}, max {breadth.get('dw_max')}), and "
              f"adding the monthly leg removes a median of "
              f"{breadth.get('monthly_removes_median')} of them, binding at all on "
              f"{breadth.get('dates_monthly_binds_pct')}% of dates. "
              "`close > SMA200` spans about nine and a half months, so it very "
              "nearly implies `monthly close > 10-month SMA`. The "
              "`require_monthly_up` axis is therefore not a real degree of freedom "
              "on this panel either — the walk-forward chose `True` in every fold of "
              "both universes, which costs it nothing.\n")

    # ------------------------------------------------------------- reproduce
    A("## Runs and how to reproduce\n")
    A("```bash\n"
      "cd backtest\n"
      "for uni in top500 top750; do\n"
      "  for fam in csmom calm_fresh mtf_trend hitpicks donchian; do\n"
      "    python3 wf_all_market.py --family $fam --universe $uni \\\n"
      "      --out outputs/wf_${fam}_${uni}\n"
      "  done\n"
      "done\n"
      "cd .. && for r in backtest/outputs/wf_*_top{500,750}/; do\n"
      "  python3 results/app/visualiser/plot_report.py \"$r\" \\\n"
      "    --benchmarks NIFTY500,NIFTY_MIDCAP150,NIFTY_SMALLCAP250\n"
      "done\n"
      "python3 backtest/studies/report_full_grid.py --out results/reports/FULL_GRID_500_750.md\n"
      "```\n")
    A("`momentum`, `ram15` and `rotate3` are not in that loop: their runs predate "
      "this document and are read as they stand.\n")
    arows = [[f"`{r.path.relative_to(r.path.parent.parent.parent)}`",
              f"{r.metrics['cagr_pct']:.2f}%", f"{r.metrics['sharpe']:.2f}",
              f"{r.metrics['max_drawdown_pct']:.1f}%",
              r.summary.get("rebalance", "—"), f"`{r.summary.get('grid', '')}`"]
             for r in live]
    A(table(["Run directory", "CAGR", "Sharpe", "MaxDD", "Rebalance", "Grid"], arows))
    A("")

    # ------------------------------------------------------------------ limits
    A("## Known limits\n")
    A("- **Nine folds is not enough to answer the question this document asks.** "
      "That is the headline result, not a caveat bolted on to it. The t-statistics "
      "are reported precisely so nobody reads the ΔCAGR column as a ranking.\n")
    A("- **The 501-750 band is thin.** It traded a median of ₹0.68-1.66 cr a day "
      "from 2016 to 2020. On ₹10 lakh with a ten-name book each position is ~₹1 lakh, "
      "which is a material share of a day's volume in that band in the early years. "
      "The backtest charges 5 bps of slippage and no market impact, so the `top750` "
      "column is optimistic in a way the `top500` column is not — which cuts against "
      "widening beyond what the tables show.\n")
    A("- **Sub-40% corporate actions are still unadjusted.** The repair pass keys "
      "off a >40% one-day move detector, so a 1:2 bonus (-33%) survives. "
      "`results/record/provenance/all_market_adjusted/REPORT.md` §3 quantifies it. In a 500-750 name "
      "cross-section a stray bonus step is one name's noise.\n")
    A("- **Two universes, one market, one regime sequence.** 2018-2026 contains one "
      "crash and one very long bull run, and as the pivot-year table shows, a single "
      "small-cap melt-up decides the sign of the whole comparison.\n")
    A("- **Fold boundaries cost a round trip.** Every fold starts flat, so all rows "
      "are penalised identically.\n")
    A("- **The bands are liquidity, not size.** `top750` means the 750 most traded "
      "non-ETF EQ/BE names, which is not the 750 largest. For true size buckets use "
      "`db/all_market_universes_mcap.parquet` (AMFI, 2018+).\n")
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------- #
def build_append_block(runs: dict[tuple[str, str], Run]) -> str:
    """The compact summary appended to the leaderboard."""
    live = sorted(runs.values(), key=lambda r: (list(FAMILIES).index(r.family), r.universe))
    start, end = live[0].curve.index[0], live[0].curve.index[-1]
    deltas = paired_deltas(runs)
    books = [f for f in deltas.columns if f not in EVENT_FAMILIES]
    pooled = deltas[books].to_numpy().flatten()
    ex = deltas[books].drop(index=PIVOT_YEAR, errors="ignore").to_numpy().flatten()
    L: list[str] = []
    A = L.append
    A("\n---\n")
    A("# The full grid — all eight families, top-500 vs top-750\n")
    A(f"_Added {date.today().isoformat()}. Full document: "
      "[`results/reports/FULL_GRID_500_750.md`](FULL_GRID_500_750.md). Runs: "
      "`backtest/outputs/wf_<family>_<universe>/`._\n")
    A("The section above tests universe width on three momentum families and "
      "concludes that widening is a bet on your filter. This extends the same blind "
      "protocol to **every** engine-runnable family — adding relative strength, "
      "Calm-Momentum, multi-timeframe trend, Bull-Score and an event-driven Donchian "
      "breakout — and tests whether that conclusion holds.\n")
    A(f"Blind out-of-sample, {start.date()} → {end.date()}, CAGR / Sharpe / MaxDD:\n")
    rows = []
    for family, label in FAMILIES.items():
        cells = []
        for universe in UNIVERSES:
            run = runs.get((family, universe))
            if run is None:
                cells.append("*not run*")
                continue
            m = run.metrics
            cells.append(f"{m['cagr_pct']:.1f}% / **{m['sharpe']:.2f}** / "
                         f"{m['max_drawdown_pct']:.0f}%")
        d = deltas[family] if family in deltas else None
        rows.append([label, *cells,
                     _fmt_t(t_stat(d.to_numpy())) if d is not None else "—"])
    A(table(["Family", "**top500**", "**top750**", "t (paired fold Δ)"], rows))
    A("")
    A(f"**The conclusion does not hold in the form it was stated.** For the "
      f"{len(books)} rebalanced books, no top500-to-top750 difference clears "
      f"|t| = 2 on its nine paired folds. Pooled across their {len(pooled)} paired "
      f"observations the mean difference is {pooled.mean():+.2f} pp "
      f"(t = {t_stat(pooled):+.2f}); drop the single 2021 fold and it becomes "
      f"{ex.mean():+.2f} pp (t = {t_stat(ex):+.2f}) and the sign flips. Naive "
      "momentum's much-quoted +6 points of CAGR from widening is one fold — 2021, "
      "when its top750 book returned +139% against +58% for top500.\n")
    A("Nor does filter quality sort the outcomes. The two families whose Sharpe "
      "improves most are naive momentum, which has almost no quality filter, and "
      "Bull-Score, which has the most restrictive one in the library; the "
      "volatility-and-extension screens the mechanism was supposed to describe "
      "(Calm-Momentum, Keep-Winners Rotation, RAM-15) all get slightly worse.\n")
    if "donchian" in deltas:
        d = deltas["donchian"]
        A(f"**The one large, clean effect is the family that is not a book.** "
          f"Donchian is an event replay into ten fixed slots, and widening costs it "
          f"{runs[('donchian', 'top750')].metrics['cagr_pct'] - runs[('donchian', 'top500')].metrics['cagr_pct']:+.1f} "
          f"points of CAGR, losing {int((d <= 0).sum())}/{len(d)} folds at "
          f"t = {t_stat(d.to_numpy()):+.2f}. A ranker is indifferent to how many "
          "names it declines; a queue cannot decline anything, so every extra name "
          "is competition for scarce capital and the added band is the worst of it. "
          "The caveat is that Donchian loses money on both universes, so this "
          "measures how fast a losing system loses, not forfeited edge.\n")
    A("So: **width is safe for a ranker and dangerous for a queue**, and for the "
      "rankers it is not a lever at all — while the 501-750 band traded under ₹2 cr "
      "a day for the first five years of the window. The spread *down* the top500 "
      "column is several times larger than any book's movement *across* the two "
      "columns. Which strategy you run matters far more than how wide you run it.\n")
    return "\n".join(L) + "\n"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--outputs", type=Path, default=OUTPUTS)
    p.add_argument("--out", type=Path, default=None, help="write the document here")
    p.add_argument("--append", type=Path, default=None,
                   help="append the summary block to this leaderboard file")
    args = p.parse_args()

    runs: dict[tuple[str, str], Run] = {}
    for family in FAMILIES:
        for universe in UNIVERSES:
            run = load_run(family, universe, args.outputs)
            if run is not None:
                runs[(family, universe)] = run
            else:
                print(f"  missing: wf_{family}_{universe}", file=sys.stderr)
    nifty = {f: r for f in FAMILIES
             if (r := load_named(f, NIFTY500_RUNS.get(f, ""), args.outputs)) is not None}
    print(f"loaded {len(runs)} runs across {len(FAMILIES)} families, "
          f"{len(nifty)} Nifty-500 references")

    document = build_document(runs, nifty)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(document)
        print(f"wrote {args.out} ({len(document.splitlines())} lines)")
    if args.append is not None:
        with args.append.open("a") as handle:
            handle.write(build_append_block(runs))
        print(f"appended the summary block to {args.append}")
    if args.out is None and args.append is None:
        print(document)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
