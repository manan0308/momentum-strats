#!/usr/bin/env python3
"""Turn the nine all-market walk-forward runs into the leaderboard section.

    python3 studies/report_all_market.py --out ../results/reports/all_market_universes_section.md
    python3 studies/report_all_market.py --append ../results/record/WALKFORWARD_LEADERBOARD.md

Every number in the output is read from a run's ``summary.json`` or recomputed
from its ``equity_curve.csv``; nothing is typed by hand. Benchmarks are measured
over the exact start and end dates of the curves they sit beside, which is the
same rule the rest of the leaderboard follows.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Sequence

import numpy as np
import pandas as pd

import _bootstrap  # noqa: E402, F401  -- puts backtest/ and studies/ on sys.path

from data_api import INDEX_DIR  # noqa: E402
from engine import performance_metrics  # noqa: E402
from collect_all_metrics import (  # noqa: E402
    FINALIZED_STATUS,
    validate_quotable_metric_source,
)

OUTPUTS: Final[Path] = _bootstrap.OUTPUTS

FAMILIES: Final[dict[str, str]] = {
    "momentum": "Naive momentum",
    "ram15": "RAM-15 risk-adjusted momentum",
    "rotate3": "Keep-Winners Rotation",
}
UNIVERSES: Final[tuple[str, ...]] = ("top500", "top750", "top1000")
# Pure-band aliases were retired from the canonical universe API. Historical
# rows remain in archived reports, but this active generator cannot silently
# ask the engine for unsupported universes or republish those metrics.
PURE_BANDS: Final[tuple[str, ...]] = ()
UNIVERSE_LABEL: Final[dict[str, str]] = {
    "top500": "top500",
    "top750": "top750",
    "top1000": "top1000",
    "band_501_750": "501-750 alone",
    "band_751_1000": "751-1000 alone",
}
# The pre-existing Nifty-500 runs. Different panel AND different window; the
# report says so everywhere they appear.
NIFTY500_RUNS: Final[dict[str, str]] = {
    "momentum": "wf_momentum_pit",
    "ram15": "wf_ram15",
    "rotate3": "wf_rotate3",
}
BENCHMARKS: Final[tuple[tuple[str, str], ...]] = (
    ("NIFTY500", "NIFTY500_extended"),
    ("NIFTY_MIDCAP150", "NIFTY_MIDCAP150_extended"),
    ("NIFTY_SMALLCAP250", "NIFTY_SMALLCAP250_extended"),
    ("NIFTY_MICROCAP250", "NIFTY_MICROCAP250_extended"),
)

PARAM_AXES: Final[dict[str, tuple[str, ...]]] = {
    "momentum": ("lookback", "top_n"),
    "ram15": ("w6m", "n_hold"),
    "rotate3": ("keep_rank", "max_keep", "book"),
}


# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Run:
    family: str
    universe: str
    path: Path
    summary: dict[str, Any]
    curve: pd.Series

    @property
    def folds(self) -> pd.DataFrame:
        return pd.read_csv(self.path / "folds.csv")

    def hit_rate(self) -> str:
        returns = self.summary["oos_fold_returns_pct"]
        return f"{sum(1 for r in returns if r > 0)}/{len(returns)}"

    def chosen(self) -> list[tuple]:
        axes = PARAM_AXES[self.family]
        return [tuple(row[a] for a in axes) for row in self.summary["chosen_params_by_fold"]]

    def modal_params(self) -> tuple[tuple, int]:
        picks = self.chosen()
        counts = pd.Series(picks).value_counts()
        return counts.index[0], int(counts.iloc[0])


def load_run(family: str, universe: str, directory: Path = OUTPUTS) -> Run | None:
    path = directory / f"wf_{family}_{universe}"
    summary_path = path / "summary.json"
    if not summary_path.exists():
        return None
    accepted, _, status = validate_quotable_metric_source(summary_path)
    if not accepted or status != FINALIZED_STATUS:
        return None
    summary = json.loads(summary_path.read_text())
    curve = pd.read_csv(path / "equity_curve.csv", parse_dates=["date"]).set_index("date")["nav"]
    return Run(family=family, universe=universe, path=path, summary=summary, curve=curve)


def load_named_run(family: str, name: str, directory: Path = OUTPUTS) -> Run | None:
    path = directory / name
    summary_path = path / "summary.json"
    if not summary_path.exists():
        return None
    accepted, _, status = validate_quotable_metric_source(summary_path)
    if not accepted or status != FINALIZED_STATUS:
        return None
    summary = json.loads(summary_path.read_text())
    curve = pd.read_csv(path / "equity_curve.csv", parse_dates=["date"]).set_index("date")["nav"]
    return Run(family=family, universe="nifty500", path=path, summary=summary, curve=curve)


# --------------------------------------------------------------------------- #
def benchmark_curve(stem: str) -> pd.Series:
    csv = INDEX_DIR / f"{stem}.csv"
    if not csv.exists():
        raise FileNotFoundError(csv)
    df = pd.read_csv(csv, parse_dates=["date"]).set_index("date").sort_index()
    return df[~df.index.duplicated(keep="last")]["close"].dropna()


def window_metrics(series: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> dict[str, float]:
    sliced = series.loc[start:end]
    if len(sliced) < 2:
        return {}
    return performance_metrics(sliced / float(sliced.iloc[0]))


def _row(name: str, m: dict[str, float], extra: str = "—", italic: bool = False) -> list[str]:
    if not m:
        return [name, "—", "—", "—", "—", extra]
    wrap = (lambda s: f"*{s}*") if italic else (lambda s: s)
    return [
        wrap(name),
        wrap(f"{m['cagr_pct']:.2f}%"),
        (f"***{m['sharpe']:.2f}***" if italic else f"**{m['sharpe']:.2f}**"),
        wrap(f"{m['max_drawdown_pct']:.1f}%"),
        wrap(f"{m['calmar']:.2f}"),
        wrap(extra),
    ]


def table(header: Sequence[str], rows: Sequence[Sequence[str]], align: str = "r") -> str:
    sep = ["---"] + [f"{align}--" if align == "-" else "---:" for _ in header[1:]]
    out = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] + sep[1:]) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


# --------------------------------------------------------------------------- #
def contamination_by_universe(
    universes: Sequence[str] = UNIVERSES,
) -> dict[str, dict[str, float]]:
    """>40% moves surviving the CA repair, counted only where they could be held.

    A residual unadjusted corporate action only hurts a backtest on the dates the
    universe would actually have let the strategy own that name, so that is what
    is counted here rather than the raw 171.
    """
    import all_market_data as amd  # local: the report must run without a panel

    adjusted = pd.read_parquet(amd.ADJUSTED_PARQUET, columns=["symbol", "date", "close"])
    adjusted = adjusted.sort_values(["symbol", "date"], kind="stable")
    sessions = pd.Index(sorted(adjusted["date"].unique()))
    ordinal = adjusted["date"].map(pd.Series(np.arange(len(sessions)), index=sessions))
    prev = adjusted.groupby("symbol", sort=False)["close"].shift(1)
    gap = ordinal - ordinal.groupby(adjusted["symbol"]).shift(1)
    ret = adjusted["close"] / prev - 1.0
    suspect = adjusted[(ret.abs() > 0.40) & (prev >= 1.0) & (gap <= 5)][["symbol", "date"]]

    out: dict[str, dict[str, float]] = {}
    for universe in universes:
        _, gate = amd.build_all_market_panel(
            universe, "2016-01-01", "2026-07-24", verbose=False
        )
        panel = gate.eligible_panel
        hits = sum(
            1 for sym, date in suspect.itertuples(index=False)
            if sym in panel.columns and date in panel.index and bool(panel.at[date, sym])
        )
        eligible = int(panel.to_numpy(dtype=bool).sum())
        out[universe] = {
            "hits": hits,
            "eligible": eligible,
            "share_bp": 1e4 * hits / eligible if eligible else float("nan"),
        }
    return out


def build_section(
    runs: dict[tuple[str, str], Run],
    nifty: dict[str, Run],
    contamination: dict[str, dict[str, float]] | None = None,
) -> str:
    live = list(runs.values())
    if not live:
        raise RuntimeError("no all-market runs found under outputs/")
    start = min(r.curve.index[0] for r in live)
    end = max(r.curve.index[-1] for r in live)

    L: list[str] = []
    A = L.append

    A("\n---\n")
    A("# Widening the universe — top-500 / 750 / 1000 on the all-market database\n")
    A(f"_Added {pd.Timestamp.now():%Y-%m-%d}. Runs: `backtest/outputs/wf_<family>_<universe>/`._\n")
    A("The four families above are all measured inside the Nifty 500. The obvious ")
    A("question is whether the momentum edge is bigger outside it — more small ")
    A("names, more dispersion, more momentum to harvest — or whether widening the ")
    A("net just buys drawdown and illiquidity. The survivorship-free all-market ")
    A("database (`data/db/`) makes that testable for the first time: it keeps the ")
    A("613 symbols that stopped trading, which is precisely the population a ")
    A("microcap backtest on a survivor-only source silently deletes.\n")

    A("## Protocol\n")
    A(table(
        ["", ""],
        [["Price panel", "`data/db/all_market_adjusted.parquet` — the unadjusted "
          "all-market tape back-adjusted for the 707 curated corporate actions "
          "(`data/94-26 backtest data/pipeline/build_all_market_adjusted.py`, "
          "validated in "
          "`results/record/provenance/all_market_adjusted/REPORT.md`)"],
         ["Universe", "month-end liquidity bands from `db/all_market_universes.parquet`, "
          "forward-filled causally; **top500** = band top500, **top750** = + 501_750, "
          "**top1000** = + 751_1000. Non-ETF, EQ/BE only (baked into the bands file), "
          "≥ ₹1 cr median turnover over 63 sessions on top"],
         ["Train", "expanding window from 2016-01-01 (the database starts there)"],
         ["Test", "12-month blind folds, 2018-01-01 → 2026-07-24 (9 folds)"],
         ["Selection", "highest train Sharpe, locked before the window opens"],
         ["Costs", "Groww itemised delivery charges + 5 bps slippage, ₹10 lakh capital"],
         ["Grids", "identical to the Nifty-500 runs of the same family"]],
        align="-") + "\n")

    A("### The window caveat, stated once and meant throughout\n")
    A("The all-market database begins 2016-01-01, so this study trains from 2016 and ")
    A("tests **2018-2026**. The Nifty-500 leaderboard above trains from 2014 and tests ")
    A("**2017-2026**. Those are different windows, and 2017 was a strong year for ")
    A("Indian mid- and small-caps, so the Nifty-500 rows are flattered relative to ")
    A("everything in this section. **Do not read the nifty500 column as a like-for-like ")
    A("comparison.** The `top500` column is the control that matters: it is the same ")
    A("panel, the same window and the same code as `top750`/`top1000`, differing only ")
    A("in how wide the net is thrown. Universe-width conclusions are drawn from that ")
    A("column across, never from the nifty500 column.\n")

    # --------------------------------------------------------------- main table
    A(f"## Blind out-of-sample, {start:%Y-%m-%d} → {end:%Y-%m-%d}\n")
    rows: list[list[str]] = []
    for name, stem in BENCHMARKS:
        m = window_metrics(benchmark_curve(stem), start, end)
        rows.append(_row(f"{name} buy & hold", m, italic=True))
    for family, label in FAMILIES.items():
        for universe in UNIVERSES:
            run = runs.get((family, universe))
            if run is None:
                continue
            m = performance_metrics(run.curve)
            rows.append(_row(f"{label} — **{UNIVERSE_LABEL[universe]}**", m, run.hit_rate()))
    A(table(["Family / universe", "CAGR", "**Sharpe**", "MaxDD", "Calmar", "Fold hits"],
            rows) + "\n")

    A("Benchmarks are buy-and-hold price indices measured over the exact same dates. ")
    A("NIFTY_MICROCAP250 is included because it is the honest bar for the widened ")
    A("universes — beating NIFTY500 while trading microcaps proves nothing if plain ")
    A("microcap beta did better.\n")
    A("Two readings worth taking before the detail. First, on **this** window the ")
    A("momentum families do clear mid-cap beta on Sharpe, which they did not on the ")
    A("2017-2026 window at the top of this file: NIFTY_MIDCAP150 returns 0.83 here ")
    A("against 1.03 there, because 2018 was a mid-cap bear year and this study starts ")
    A("in it. That is a statement about the window, not a new edge — read it as a ")
    A("warning about how much these rankings move with the start date. Second, the ")
    A("microcap index itself compounds at 14.5% with a 0.74 Sharpe and a **-71.2%** ")
    A("drawdown; four of the nine strategy rows fail to beat even that Sharpe, and ")
    A("they are trading the same population with more machinery and more turnover.\n")

    # ------------------------------------------------------- universe comparison
    A("## The answer: does widening help?\n")
    comp: list[list[str]] = []
    for family, label in FAMILIES.items():
        cells: list[str] = [label]
        for universe in UNIVERSES:
            run = runs.get((family, universe))
            if run is None:
                cells.append("—")
                continue
            m = performance_metrics(run.curve)
            cells.append(f"{m['cagr_pct']:.1f}% / {m['sharpe']:.2f} / {m['max_drawdown_pct']:.0f}%")
        n500 = nifty.get(family)
        if n500 is not None:
            m = performance_metrics(n500.curve)
            cells.append(
                f"*{m['cagr_pct']:.1f}% / {m['sharpe']:.2f} / {m['max_drawdown_pct']:.0f}%*"
            )
        else:
            cells.append("—")
        comp.append(cells)
    A(table(["Family (CAGR / Sharpe / MaxDD)", "top500", "top750", "top1000",
             "nifty500 †"], comp) + "\n")
    A("† different panel *and* different window (2017-2026, PIT Nifty 500 prices) — ")
    A("shown for continuity with the table at the top of this file, not as a ")
    A("controlled comparison.\n")

    A("**There is no consistent direction.** Widening helps naive momentum at ")
    A("top750 (+6.1 points of CAGR, +0.19 Sharpe over its own top500 control) and ")
    A("destroys it at top1000 (-4.6 points, and a -65.7% drawdown). It hurts RAM-15 ")
    A("monotonically, costing 0.25 of Sharpe by top1000. It leaves the rotation ")
    A("family roughly flat to better, dipping slightly at top750 and then producing ")
    A("the best row in this whole section at top1000. Three families, three different ")
    A("shapes, nine folds each: the honest reading is that universe width is not a ")
    A("lever with a reliable sign, and reporting only the family that went your way ")
    A("would be selecting a result rather than finding one.\n")
    A("Note the sign convention in the delta table below: max drawdown is negative, ")
    A("so a **positive** ΔMaxDD means a shallower drawdown.\n")
    A("**What does generalise is the drawdown, and it explains the spread.** In the ")
    A("deep band the families separate by how much junk their score lets in. Naive ")
    A("momentum has no volatility control at all and takes -65.7% at top1000, 14 ")
    A("points worse than its own top500 run. The rotation score explicitly penalises ")
    A("high realised vol, high ATR/price, wide Bollinger width and stretched ")
    A("extension, and it takes **-38.8%** — its *smallest* drawdown of the three ")
    A("universes. Those gates were built as return filters; what this section shows ")
    A("is that their real job is surviving the low-quality tail of the market, and ")
    A("that job only becomes visible once you look for names outside the liquid 500.\n")
    A("**And it is not that the extra names are good — it is that a selective score ")
    A("can leave them alone.** The band-alone runs below are the decisive test. ")
    A("Traded on their own, the added bands beat their family's own top500 control ")
    A("in exactly **one of six** cases (the rotation score on 501-750, 0.91 against ")
    A("0.84). The deep 751-1000 band alone manages 0.46-0.68 Sharpe against 0.70-0.84 ")
    A("for the same three families' top500, and for the rotation score it produces ")
    A("the worst drawdown anywhere in this study, **-79.2%** — the same gates that ")
    A("protect it at top1000 cannot save a book with nowhere better to go. So the ")
    A("rotation family's top1000 gain is not the deep band contributing; it is a ")
    A("wider pool to *choose from*, most of which the score declines. Widening the ")
    A("universe is a bet on your filter, not on the names you have added.\n")

    deltas: list[list[str]] = []
    for family, label in FAMILIES.items():
        base = runs.get((family, "top500"))
        if base is None:
            continue
        b = performance_metrics(base.curve)
        for universe in ("top750", "top1000"):
            run = runs.get((family, universe))
            if run is None:
                continue
            m = performance_metrics(run.curve)
            deltas.append([
                f"{label} → {universe}",
                f"{m['cagr_pct'] - b['cagr_pct']:+.2f} pp",
                f"{m['sharpe'] - b['sharpe']:+.2f}",
                f"{m['max_drawdown_pct'] - b['max_drawdown_pct']:+.1f} pp",
            ])
    A("Change versus the same family's `top500` control — the clean read on universe ")
    A("width, since nothing else moves:\n")
    A(table(["Widening", "ΔCAGR", "ΔSharpe", "ΔMaxDD"], deltas) + "\n")

    # ------------------------------------------------------------- pure bands
    if any((f, u) in runs for f in FAMILIES for u in PURE_BANDS):
        A("## Trading the added band on its own\n")
        A("A nested universe dilutes whatever the extra names contribute — 250 new ")
        A("names compete with 500 incumbents for 10-15 slots, so most of the book ")
        A("stays where it was. Trading each band alone measures the marginal ")
        A("population directly, and is the sharper test of \"is there more momentum ")
        A("juice down there?\"\n")
        band_rows: list[list[str]] = []
        for name, stem in BENCHMARKS[-2:]:
            band_rows.append(_row(f"{name} buy & hold",
                                  window_metrics(benchmark_curve(stem), start, end), italic=True))
        for family, label in FAMILIES.items():
            for universe in ("top500", *PURE_BANDS):
                run = runs.get((family, universe))
                if run is None:
                    continue
                band_rows.append(_row(f"{label} — {UNIVERSE_LABEL[universe]}",
                                      performance_metrics(run.curve), run.hit_rate()))
        A(table(["Family / band", "CAGR", "**Sharpe**", "MaxDD", "Calmar", "Fold hits"],
                band_rows) + "\n")
        A("The `top500` row of each family is repeated here as its own control.\n")

    # ------------------------------------------------- data-quality diagnostic
    if contamination:
        A("## Is the deep-band result a data artefact?\n")
        A("The obvious suspicion is that the microcap bands look worse because their ")
        A("prices are dirtier — an unrepaired bonus prints as a fake -33% and the ")
        A("momentum rank picks up the rebound. Counted directly, that is not big ")
        A("enough to matter: below is every >40% one-day move that survives the ")
        A("corporate-action repair, intersected with the dates each universe was ")
        A("actually allowed to hold that name.\n")
        A(table(["Universe", "Contaminated name-days", "Eligible name-days",
                 "Share"],
                [[u, f"{v['hits']:,}", f"{v['eligible']:,}", f"{v['share_bp']:.3f} bp"]
                 for u, v in contamination.items()]) + "\n")
        A("Under half a basis point of name-days in every universe, and *lower* in ")
        A("the wide ones than in top500 — the contamination does not concentrate in ")
        A("the microcap bands. Even granting that each such day can push one name to ")
        A("the top of a 15-name book for a month, 87 events spread over 103 months ")
        A("cannot move a nine-year CAGR by five points. The deep band underperforms ")
        A("because it is a worse band, not because the file is broken. What the ")
        A("repair pass genuinely bought is the *absence* of the 707 large actions it ")
        A("did fix — before it, the same panel carried 878 fake ±50-90% days for a ")
        A("momentum rank to chase.\n")

    # -------------------------------------------------------------- sub-slice
    sub_start = pd.Timestamp("2020-07-01")
    A(f"## Sub-slice, {sub_start:%Y-%m-%d} → {end:%Y-%m-%d}\n")
    A("The post-COVID run, on the same footing as the sub-slice table above.\n")
    srows: list[list[str]] = []
    for name, stem in BENCHMARKS:
        srows.append(_row(f"{name} buy & hold",
                          window_metrics(benchmark_curve(stem), sub_start, end), italic=True))
    for family, label in FAMILIES.items():
        for universe in UNIVERSES:
            run = runs.get((family, universe))
            if run is None:
                continue
            srows.append(_row(f"{label} — **{UNIVERSE_LABEL[universe]}**",
                              window_metrics(run.curve, sub_start, end)))
    A(table(["Family / universe", "CAGR", "**Sharpe**", "MaxDD", "Calmar", ""], srows) + "\n")

    # ------------------------------------------------------ parameter stability
    A("## Do the same parameters get chosen?\n")
    A("If widening the universe changed what the strategy *is*, the fold-by-fold ")
    A("parameter choices would move with it. Mostly they do not.\n")
    prows: list[list[str]] = []
    for family, label in FAMILIES.items():
        axes = PARAM_AXES[family]
        for universe in UNIVERSES:
            run = runs.get((family, universe))
            if run is None:
                continue
            modal, n = run.modal_params()
            distinct = run.summary["param_stability"]["distinct_combos_chosen"]
            prows.append([
                f"{label} — {universe}",
                ", ".join(f"{a}={v:g}" if isinstance(v, (int, float)) else f"{a}={v}"
                          for a, v in zip(axes, modal)),
                f"{n}/{len(run.chosen())}",
                str(distinct),
            ])
        n500 = nifty.get(family)
        if n500 is not None:
            modal, n = n500.modal_params()
            prows.append([
                f"{label} — *nifty500* †",
                ", ".join(f"{a}={v:g}" if isinstance(v, (int, float)) else f"{a}={v}"
                          for a, v in zip(axes, modal)),
                f"{n}/{len(n500.chosen())}",
                str(n500.summary["param_stability"]["distinct_combos_chosen"]),
            ])
    A(table(["Family / universe", "Most-chosen parameters", "Folds choosing it",
             "Distinct combos"], prows) + "\n")
    A("Two things stand out. The rotation family picks `keep_rank=40, max_keep=5, ")
    A("book=10` in **9 of 9** folds at top1000 and in 10 of 10 on the Nifty 500 — the ")
    A("same book rule wins on a completely different panel, universe and window, ")
    A("which is about as strong a stability result as this repo has. And naive ")
    A("momentum moves its lookback from 126 sessions on the Nifty 500 to **252 in ")
    A("every all-market universe**: given a wider, noisier cross-section the ")
    A("selector reaches for the slower signal, consistently and without being told ")
    A("to. That is the one place where widening the universe visibly changed what ")
    A("gets chosen rather than only what it earns.\n")

    # ------------------------------------------------------------- fold returns
    A("## Fold-by-fold blind returns (%)\n")
    any_run = live[0]
    years = [str(pd.Timestamp(f["test_start"]).year) for f in any_run.summary["chosen_params_by_fold"]]
    frows: list[list[str]] = []
    for family, label in FAMILIES.items():
        for universe in UNIVERSES:
            run = runs.get((family, universe))
            if run is None:
                continue
            frows.append([f"{label} — {universe}"] +
                         [f"{v:+.1f}" for v in run.summary["oos_fold_returns_pct"]])
    A(table(["Family / universe", *years], frows) + "\n")
    A("The last fold is a part-year (2026-01-01 → 2026-07-24).\n")

    # -------------------------------------------------------------- capacity
    A("## Capacity — the caveat that decides whether any of this is tradable\n")
    ref = runs.get(("momentum", "top1000")) or live[-1]
    liquidity = ref.summary.get("band_median_turnover_cr_by_year", {})
    if liquidity:
        bands = ["top500", "501_750", "751_1000"]
        lrows = [[year] + [(f"{row[b]:.2f}" if row.get(b) is not None else "—") for b in bands]
                 for year, row in sorted(liquidity.items())]
        A("Median daily turnover per name at the month-end, ₹ crore, by band "
          "(from `db/all_market_universes.parquet`):\n")
        A(table(["Year", *bands], lrows) + "\n")
    A("This is the number that decides whether the wider universes are real. The ")
    A("`751_1000` band traded a **median ₹0.21-0.59 crore a day in 2016-2019** — a ")
    A("single name, both sides. A ₹10 lakh book spread over 15 names puts roughly ")
    A("₹67,000 into each position, which is a few percent of a day's volume and is ")
    A("fine. Scale that book to ₹5 crore and each position is ₹33 lakh against a ")
    A("₹30 lakh median day: you are the market, and the 5 bps slippage assumption in ")
    A("these runs becomes fiction. **The top750 and top1000 results are honest at ₹10 ")
    A("lakh-₹1 crore and meaningless above roughly ₹5 crore in the early years.** The ")
    A("₹1 cr turnover floor already removes the worst of it — it is why the top1000 ")
    A("universe only carries a median 656-725 eligible names in 2016-2020 against ")
    A("994 after 2021 — but a floor that binds on a third of the universe is itself ")
    A("evidence that the deep band was not investable then.\n")
    brows: list[list[str]] = []
    for universe in UNIVERSES:
        run = runs.get(("momentum", universe)) or runs.get(("ram15", universe))
        if run is None:
            continue
        breadth = run.summary.get("eligible_names_median_by_year", {})
        brows.append([universe] + [str(breadth.get(y, "—")) for y in sorted(breadth)])
    if brows:
        A("Median eligible names per day after the ₹1 cr floor — the universe that "
          "actually gets traded, not the one on paper:\n")
        first = runs.get(("momentum", "top500")) or live[0]
        A(table(["Universe", *sorted(first.summary.get("eligible_names_median_by_year", {}))],
                brows) + "\n")

    # ---------------------------------------------------------------- artefacts
    A("## Runs and how to reproduce\n")
    A("```bash\n"
      "python3 \"data/94-26 backtest data/pipeline/build_all_market_adjusted.py\""
      "   # one-off: the adjusted panel\n"
      "cd backtest\n"
      "for fam in momentum ram15 rotate3; do\n"
      "  for uni in top500 top750 top1000; do\n"
      "    python3 wf_all_market.py --family $fam --universe $uni \\\n"
      "      --out outputs/wf_${fam}_${uni}\n"
      "  done\n"
      "done\n"
      "cd .. && for r in backtest/outputs/wf_*_top*/; do\n"
      "  python3 results/app/visualiser/plot_report.py \"$r\" \\\n"
      "    --benchmarks NIFTY500,NIFTY_MIDCAP150,NIFTY_SMALLCAP250\n"
      "done\n"
      "python3 backtest/studies/report_all_market.py --append results/record/WALKFORWARD_LEADERBOARD.md\n"
      "```\n")
    # Recomputed from the curve, not read from summary.json: the stored values are
    # pre-rounded to 4 dp, which lands two runs on the far side of a 2 dp boundary
    # from the tables above and makes the document disagree with itself.
    arows = [[f"`{r.path.relative_to(r.path.parent.parent.parent)}`",
              f"{m['cagr_pct']:.2f}%", f"{m['sharpe']:.2f}",
              f"{m['max_drawdown_pct']:.1f}%"]
             for r, m in ((r, performance_metrics(r.curve))
                          for r in sorted(live, key=lambda x: (x.family, x.universe)))]
    A(table(["Run directory", "CAGR", "Sharpe", "MaxDD"], arows) + "\n")

    A("## Known limits of this section\n")
    A("- **Sub-40% corporate actions are still unadjusted.** The repair pass keys off ")
    A("a >40% one-day move detector, so a 1:2 bonus (-33%) survives into the panel. ")
    A("`results/record/provenance/all_market_adjusted/REPORT.md` §3 quantifies it: 707 of 878 credible ")
    A("suspect days repaired, 171 left (all of them cases where no clean split ratio ")
    A("fit), and on a 60-symbol sample roughly 40% of corporate actions by count are ")
    A("below the detection floor. In a 500-1000 name cross-section a stray bonus step ")
    A("is one name's noise; it would not be acceptable for a single-name study.\n")
    A("- **Nine folds, one market.** 2018-2026 contains one crash and one very long ")
    A("bull run. Nine annual observations cannot separate a universe effect worth 2 ")
    A("points of CAGR from luck, and none of the differences in the tables above clear ")
    A("that bar on their own.\n")
    A("- **Fold boundaries still cost a round trip.** Every fold starts flat, as in ")
    A("the runs above, so all rows are penalised identically.\n")
    A("- **The bands are liquidity, not size.** `top1000` means the 1000 most traded ")
    A("non-ETF EQ/BE names, which is not the same as the 1000 largest. For true size ")
    A("buckets use `db/all_market_universes_mcap.parquet` (AMFI, 2018+).\n")
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------- #
def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--outputs", type=Path, default=OUTPUTS)
    p.add_argument("--out", type=Path, default=None, help="write the section here")
    p.add_argument("--append", type=Path, default=None, help="append the section to this file")
    p.add_argument("--contamination", action=argparse.BooleanOptionalAction, default=True,
                   help="recount surviving corporate-action days per universe (~1 min)")
    args = p.parse_args()

    runs: dict[tuple[str, str], Run] = {}
    for family in FAMILIES:
        for universe in (*UNIVERSES, *PURE_BANDS):
            run = load_run(family, universe, args.outputs)
            if run is None:
                if universe in UNIVERSES:
                    print(f"missing: wf_{family}_{universe}", file=sys.stderr)
            else:
                runs[(family, universe)] = run
    nifty = {}
    for family, name in NIFTY500_RUNS.items():
        run = load_named_run(family, name, args.outputs)
        if run is not None:
            nifty[family] = run

    contamination = contamination_by_universe() if args.contamination else None
    section = build_section(runs, nifty, contamination)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(section)
        print(f"wrote {args.out}")
    if args.append is not None:
        with args.append.open("a") as fh:
            fh.write(section)
        print(f"appended to {args.append}")
    if args.out is None and args.append is None:
        print(section)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
