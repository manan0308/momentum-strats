#!/usr/bin/env python3
"""Assemble every Leap-3 run into one ranked table.

    python3 leap_cagrfirst/report.py --out ../results/LEAP_CAGRFIRST_TABLE.md

Reads the ``summary.json`` / ``equity_curve.csv`` contract that every run in this
study writes — including the pre-existing Sharpe-selected baselines, which are
the control the whole leap is measured against — and reports, per config:

* blind CAGR / Sharpe / MaxDD / Calmar over 2017-01-02 -> 2026-07-24;
* what ₹10,00,000 became over the full window and over 2020-07 onward;
* **concentration risk in the result itself**: the share of total log growth
  contributed by the two best folds. A curve whose ten annual folds contribute
  evenly is a different object from one that is two lucky years and eight flat
  ones, and CAGR alone cannot tell them apart. Anything above ``FRAGILE_SHARE``
  is flagged, because at that level the headline is a statement about 2017 and
  2023 rather than about the strategy.
* parameter stability — how many distinct combos the ten folds chose, which is
  the cheapest available read on whether the objective is finding signal or
  chasing whatever last year rewarded.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Sequence

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine import performance_metrics, yearly_returns  # noqa: E402

OUTPUTS: Final[Path] = Path(__file__).resolve().parents[2] / "outputs"
CAPITAL: Final[float] = 1_000_000.0
SUBSLICE_START: Final[str] = "2020-07-01"
# Two of ten folds carrying more than this share of the total log growth means
# the headline number is an event, not a rate.
FRAGILE_SHARE: Final[float] = 0.60


@dataclass(frozen=True)
class Row:
    name: str
    family: str
    objective: str
    grid_note: str
    cadence: str
    cash_yield: float
    cagr: float
    sharpe: float
    max_dd: float
    calmar: float
    lakhs_full: float
    lakhs_sub: float
    sub_cagr: float
    exposure: float | None
    n_combos_chosen: int
    chosen_summary: str
    top2_share: float
    cagr_less_best: float
    hit_rate: float
    guard_fallback_folds: int

    @property
    def fragile(self) -> bool:
        return self.top2_share > FRAGILE_SHARE


def _terminal(curve: pd.Series, start: str | None = None) -> float:
    slice_ = curve if start is None else curve.loc[pd.Timestamp(start):]
    if len(slice_) < 2:
        return float("nan")
    return CAPITAL * float(slice_.iloc[-1] / slice_.iloc[0])


def cagr_less_best_fold(fold_returns: Sequence[float]) -> float:
    """Annualised return if the single best fold had merely broken even.

    The bluntest robustness question there is: strip the one year that carried
    the result and see what rate is left. It is not a forecast — no one gets to
    delete a year — it is a way of separating a strategy that compounded from a
    strategy that had a 2021. Reported next to the headline CAGR, a big gap is
    the warning.
    """
    usable = [r for r in fold_returns if r > -100.0]
    if len(usable) < 3:
        return float("nan")
    best = max(usable)
    kept = [r for r in usable if r != best] + [0.0]
    growth = 1.0
    for r in kept:
        growth *= 1.0 + r / 100.0
    if growth <= 0.0:
        return float("nan")
    return (growth ** (1.0 / len(kept)) - 1.0) * 100.0


def top2_fold_share(fold_returns: Sequence[float]) -> float:
    """Share of total log growth contributed by the two best folds.

    Log rather than simple returns because the folds chain multiplicatively;
    summing percentages would let a +96% fold and a -27% fold cancel in a way
    the compounded curve never did. Returns NaN when total growth is negative,
    where the ratio has no meaning.
    """
    growth = [math.log1p(r / 100.0) for r in fold_returns if r > -100.0]
    total = sum(growth)
    if total <= 0.0 or len(growth) < 3:
        return float("nan")
    return sum(sorted(growth, reverse=True)[:2]) / total


def _chosen_summary(summary: dict[str, Any]) -> tuple[int, str]:
    stability = summary.get("param_stability", {})
    n = int(stability.get("distinct_combos_chosen", 0))
    parts = [
        f"{key.removesuffix('_values')}={','.join(str(v) for v in values)}"
        for key, values in stability.items()
        if key.endswith("_values")
    ]
    return n, "; ".join(parts)


def load_row(path: Path, *, name: str, family: str, objective: str, grid_note: str) -> Row:
    summary = json.loads((path / "summary.json").read_text())
    curve = pd.read_csv(path / "equity_curve.csv", parse_dates=["date"]).set_index("date")["nav"]
    n_chosen, chosen = _chosen_summary(summary)
    folds = pd.read_csv(path / "folds.csv")
    fallbacks = (
        int(folds["guard_fallback"].sum()) if "guard_fallback" in folds.columns else 0
    )
    return Row(
        name=name,
        family=family,
        objective=objective,
        grid_note=grid_note,
        cadence=str(summary.get("rebalance", "monthly")),
        cash_yield=float(summary.get("cash_yield_annual", 0.0) or 0.0),
        cagr=float(summary["cagr_pct"]),
        sharpe=float(summary["sharpe"]),
        max_dd=float(summary["max_drawdown_pct"]),
        calmar=float(summary["calmar"]),
        lakhs_full=_terminal(curve),
        lakhs_sub=_terminal(curve, SUBSLICE_START),
        sub_cagr=float(summary.get("subslice", {}).get("cagr_pct", float("nan"))),
        exposure=summary.get("exposure_avg"),
        n_combos_chosen=n_chosen,
        chosen_summary=chosen,
        top2_share=top2_fold_share(summary.get("oos_fold_returns_pct", [])),
        cagr_less_best=cagr_less_best_fold(summary.get("oos_fold_returns_pct", [])),
        hit_rate=float(summary.get("oos_fold_hit_rate_pct", float("nan"))),
        guard_fallback_folds=fallbacks,
    )


# (directory, display name, family, objective, grid note)
RUNS: Final[tuple[tuple[str, str, str, str, str], ...]] = (
    # The incumbent Sharpe-selected controls, from the existing leaderboard.
    ("wf_rotate3", "Rotation — Sharpe (control)", "rotation", "sharpe", "base"),
    ("wf_momentum_pit", "Momentum — Sharpe (control)", "momentum", "sharpe", "base"),
    ("wf_hitpicks", "Bull-Score — Sharpe (control)", "bullscore", "sharpe", "base"),
    # Group A: objective sweep, base grids.
    ("wf_leap_cagrfirst_rot_calmar", "Rotation — Calmar", "rotation", "calmar", "base"),
    ("wf_leap_cagrfirst_rot_cagrguard", "Rotation — CAGR+guard", "rotation", "cagr_guard", "base"),
    ("wf_leap_cagrfirst_mom_calmar", "Momentum — Calmar", "momentum", "calmar", "base"),
    ("wf_leap_cagrfirst_mom_cagrguard", "Momentum — CAGR+guard", "momentum", "cagr_guard", "base"),
    # Group B: concentration added to the grid.
    ("wf_leap_cagrfirst_rotconc_sharpe", "Rotation+conc — Sharpe", "rotation", "sharpe", "+conc"),
    ("wf_leap_cagrfirst_rotconc_calmar", "Rotation+conc — Calmar", "rotation", "calmar", "+conc"),
    ("wf_leap_cagrfirst_rotconc_cagrguard", "Rotation+conc — CAGR+guard",
     "rotation", "cagr_guard", "+conc"),
    ("wf_leap_cagrfirst_momconc_sharpe", "Momentum+conc — Sharpe", "momentum", "sharpe", "+conc"),
    ("wf_leap_cagrfirst_momconc_calmar", "Momentum+conc — Calmar", "momentum", "calmar", "+conc"),
    ("wf_leap_cagrfirst_momconc_cagrguard", "Momentum+conc — CAGR+guard",
     "momentum", "cagr_guard", "+conc"),
    # Group C: idle cash paid a liquid-fund rate.
    ("wf_leap_cagrfirst_bull_sharpe_nocash", "Bull-Score — Sharpe, cash 0%",
     "bullscore", "sharpe", "base"),
    ("wf_leap_cagrfirst_bull_sharpe_cash", "Bull-Score — Sharpe, cash 6.5%",
     "bullscore", "sharpe", "base"),
    ("wf_leap_cagrfirst_rotconc_cagrguard_cash", "Rotation+conc — CAGR+guard, cash 6.5%",
     "rotation", "cagr_guard", "+conc"),
    ("wf_leap_cagrfirst_momconc_cagrguard_cash", "Momentum+conc — CAGR+guard, cash 6.5%",
     "momentum", "cagr_guard", "+conc"),
    # Group D: weekly cadence.
    ("wf_leap_cagrfirst_momconc_cagrguard_weekly", "Momentum+conc — CAGR+guard, WEEKLY",
     "momentum", "cagr_guard", "+conc"),
    ("wf_leap_cagrfirst_momconc_sharpe_weekly", "Momentum+conc — Sharpe, WEEKLY",
     "momentum", "sharpe", "+conc"),
    ("wf_regime_stack/control", "Rotation — Sharpe, WEEKLY (regime-stack control)",
     "rotation", "sharpe", "base"),
    # Group F: the 12-1 skip axis crossed with concentration.
    ("wf_leap_cagrfirst_momskip_sharpe", "Momentum+skip+conc — Sharpe",
     "momentum", "sharpe", "+skip+conc"),
    ("wf_leap_cagrfirst_momskip_calmar", "Momentum+skip+conc — Calmar",
     "momentum", "calmar", "+skip+conc"),
    ("wf_leap_cagrfirst_momskip_cagrguard", "Momentum+skip+conc — CAGR+guard(-60%)",
     "momentum", "cagr_guard60", "+skip+conc"),
    ("wf_leap_cagrfirst_mom121_fixed", "12-1 momentum top-20, PINNED (this harness)",
     "momentum", "none (single combo)", "fixed"),
    # Group E: the guard loosened to a cap that is reachable after Covid.
    ("wf_leap_cagrfirst_momconc_cagrguard60", "Momentum+conc — CAGR+guard(-60%)",
     "momentum", "cagr_guard60", "+conc"),
    ("wf_leap_cagrfirst_rotconc_cagrguard60", "Rotation+conc — CAGR+guard(-60%)",
     "rotation", "cagr_guard60", "+conc"),
)


INDICES: Final[Path] = Path(__file__).resolve().parents[3] / "data" / "indices"
BENCHMARKS: Final[tuple[tuple[str, str], ...]] = (
    ("NIFTY500", "NIFTY500 buy & hold"),
    ("NIFTY_MIDCAP150", "NIFTY_MIDCAP150 buy & hold"),
    ("NIFTY_SMALLCAP250", "NIFTY_SMALLCAP250 buy & hold"),
)
WINDOW_START: Final[str] = "2017-01-02"
WINDOW_END: Final[str] = "2026-07-24"


def benchmark_rows() -> list[Row]:
    """Buy-and-hold index rows over the same blind window, for scale.

    A CAGR table with no beta in it invites the reading that 20% is impressive,
    when mid-cap beta did 17.7% over the same decade for no work at all.
    """
    rows: list[Row] = []
    for filename, label in BENCHMARKS:
        path = INDICES / f"{filename}.csv"
        if not path.exists():
            continue
        close = pd.read_csv(path, parse_dates=["date"]).set_index("date")["close"]
        window = close.loc[WINDOW_START:WINDOW_END].dropna()
        if len(window) < 2:
            continue
        metrics = performance_metrics(window)
        rows.append(
            Row(
                name=f"*{label}*", family="index", objective="—", grid_note="—",
                cadence="—", cash_yield=0.0,
                cagr=float(metrics["cagr_pct"]), sharpe=float(metrics["sharpe"]),
                max_dd=float(metrics["max_drawdown_pct"]), calmar=float(metrics["calmar"]),
                lakhs_full=_terminal(window), lakhs_sub=_terminal(window, SUBSLICE_START),
                sub_cagr=float("nan"), exposure=None, n_combos_chosen=0, chosen_summary="",
                top2_share=float("nan"), cagr_less_best=float("nan"),
                hit_rate=float("nan"), guard_fallback_folds=0,
            )
        )
    return rows


# (directory, display name) for the combine.py blends, which have a summary and a
# curve but no folds — the equity leg's parameters were chosen blind upstream and
# the gold weight was not searched here at all.
BLENDS: Final[tuple[tuple[str, str], ...]] = (
    ("wf_leap_cagrfirst_blend_mom121_gold40",
     "**BLEND** 12-1 top-20 (pinned) 60% + gold 40%"),
    ("wf_leap_cagrfirst_blend_momconc_calmar_gold40",
     "**BLEND** Momentum+conc (Calmar) 60% + gold 40%"),
    ("wf_leap_cagrfirst_blend_rotconc_book8_gold40",
     "**BLEND** Rotation book-8 60% + gold 40%"),
    ("wf_gold_overlay", "*previous repo best: wf_gold_overlay*"),
)


def blend_rows(outputs: Path) -> list[Row]:
    rows: list[Row] = []
    for directory, label in BLENDS:
        path = outputs / directory
        if not (path / "summary.json").exists():
            continue
        summary = json.loads((path / "summary.json").read_text())
        curve = pd.read_csv(
            path / "equity_curve.csv", parse_dates=["date"]
        ).set_index("date").iloc[:, 0]
        rows.append(
            Row(
                name=label, family="blend", objective="—", grid_note="+gold40",
                cadence="monthly", cash_yield=0.0,
                cagr=float(summary["cagr_pct"]), sharpe=float(summary["sharpe"]),
                max_dd=float(summary["max_drawdown_pct"]), calmar=float(summary["calmar"]),
                lakhs_full=_terminal(curve), lakhs_sub=_terminal(curve, SUBSLICE_START),
                sub_cagr=float("nan"), exposure=None, n_combos_chosen=0, chosen_summary="",
                top2_share=float("nan"), cagr_less_best=float("nan"),
                hit_rate=float("nan"), guard_fallback_folds=0,
            )
        )
    return rows


# Named configs from other studies on this exact protocol and window, carried in
# so the CAGR frontier is measured against the best thing anyone here has found
# rather than only against this study's own grids.
EXTERNAL: Final[tuple[tuple[str, str, str], ...]] = (
    ("ml_ranker/outputs/all_curves.csv", "control_mom_12_1",
     "**12-1 momentum, top-20 (ml_ranker study)**"),
    ("ml_ranker/outputs/all_curves.csv", "ml_hgb",
     "*ML ranker (HGB), top-20 (ml_ranker study)*"),
)


def external_rows(outputs: Path) -> list[Row]:
    """Rows from a sibling study's curve file.

    Fold statistics are recomputed from calendar-year returns rather than read
    from a folds file: this study's folds *are* calendar years, so the two
    coincide, and it means the fragility columns are populated on the same
    definition for imported rows as for native ones.
    """
    rows: list[Row] = []
    for relative, column, label in EXTERNAL:
        path = outputs.parent / relative
        if not path.exists():
            continue
        frame = pd.read_csv(path, parse_dates=["date"]).set_index("date")
        if column not in frame.columns:
            continue
        curve = frame[column].dropna()
        if len(curve) < 2:
            continue
        metrics = performance_metrics(curve)
        annual = list(yearly_returns(curve)["net_return_pct"])
        rows.append(
            Row(
                name=label, family="external", objective="—", grid_note="—",
                cadence="monthly", cash_yield=0.0,
                cagr=float(metrics["cagr_pct"]), sharpe=float(metrics["sharpe"]),
                max_dd=float(metrics["max_drawdown_pct"]), calmar=float(metrics["calmar"]),
                lakhs_full=_terminal(curve), lakhs_sub=_terminal(curve, SUBSLICE_START),
                sub_cagr=float("nan"), exposure=None, n_combos_chosen=0, chosen_summary="",
                top2_share=top2_fold_share(annual), cagr_less_best=cagr_less_best_fold(annual),
                hit_rate=float("nan"), guard_fallback_folds=0,
            )
        )
    return rows


def collect(outputs: Path = OUTPUTS) -> list[Row]:
    rows: list[Row] = []
    for directory, name, family, objective, grid_note in RUNS:
        path = outputs / directory
        if not (path / "summary.json").exists():
            print(f"  (skipping {directory}: not run yet)")
            continue
        rows.append(
            load_row(path, name=name, family=family, objective=objective, grid_note=grid_note)
        )
    return rows + blend_rows(outputs) + external_rows(outputs) + benchmark_rows()


def to_frame(rows: Sequence[Row]) -> pd.DataFrame:
    frame = pd.DataFrame([r.__dict__ for r in rows])
    frame["fragile"] = [r.fragile for r in rows]
    return frame.sort_values("cagr", ascending=False).reset_index(drop=True)


def markdown_table(rows: Sequence[Row]) -> str:
    ordered = sorted(rows, key=lambda r: r.cagr, reverse=True)
    lines = [
        "| # | Config | Cadence | Cash | CAGR | Sharpe | MaxDD | Calmar "
        "| ₹10L → 2017-2026 | ₹10L → 2020-2026 | CAGR less best fold | Top-2 fold share |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for i, r in enumerate(ordered, 1):
        flag = " ⚠" if r.fragile else ""
        less_best = "—" if math.isnan(r.cagr_less_best) else f"{r.cagr_less_best:.1f}%"
        share = "—" if math.isnan(r.top2_share) else f"{r.top2_share * 100:.0f}%{flag}"
        lines.append(
            f"| {i} | {r.name} | {r.cadence} | {r.cash_yield * 100:g}% "
            f"| **{r.cagr:.2f}%** | {r.sharpe:.2f} | {r.max_dd:.1f}% | {r.calmar:.2f} "
            f"| ₹{r.lakhs_full / 100000:.1f}L | ₹{r.lakhs_sub / 100000:.1f}L "
            f"| {less_best} | {share} |"
        )
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--outputs", type=Path, default=OUTPUTS)
    p.add_argument("--csv", type=Path, default=None)
    p.add_argument("--out", type=Path, default=None, help="write the markdown table here")
    args = p.parse_args()

    rows = collect(args.outputs)
    if not rows:
        raise SystemExit("no runs found")
    table = markdown_table(rows)
    print(table)
    if args.csv:
        to_frame(rows).to_csv(args.csv, index=False)
        print(f"\nwrote {args.csv}")
    if args.out:
        args.out.write_text(table + "\n")
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
