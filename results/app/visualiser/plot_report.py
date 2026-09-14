#!/usr/bin/env python3
"""Build a self-contained visual report for one backtest run.

Usage
-----
    python3 plot_report.py <run_dir> [--benchmarks NIFTY500,NIFTY50]
                                     [--out <dir, default: run_dir/report>]
                                     [--rolling-window 63] [--capital 1000000]
                                     [--indices-dir <path>]

Outputs (in --out): the equity chart in each view the toggles offer, drawdown.png,
monthly_heatmap.png, rolling.png, report.html and metrics.json. The HTML embeds the
line charts as base64 PNGs and renders the metrics comparison and the monthly P&L
heatmap as native HTML tables so they inherit the page's typography.

The report has two view toggles, both handled by swapping pre-rendered PNGs with a
few lines of inline JavaScript:

* rupees vs multiples — "₹10,00,000 invested" (default) or "Growth of ₹1"
* net vs gross of costs — net (default), shown only when the run carries `nav_gross`
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final, Mapping, Sequence

import numpy as np
import pandas as pd

import metrics as mx
import page
import runs as run_io
from design import (
    ACCENT,
    DEFAULT_CAPITAL,
    HEATMAP_CMAP,
    INK,
    MUTED,
    NEGATIVE,
    POSITIVE,
    SURFACE,
    apply_growth_axis,
    benchmark_style,
    chart_title,
    fmt_num,
    fmt_pct,
    fmt_rupees,
    fmt_rupees_full,
    fmt_text,
    new_figure,
    percent_axis,
    place_end_labels,
    plt,
    rupee_axis,
    save_figure,
    signed_cell,
    strategy_style,
)
from runs import (
    BacktestRun,
    DEFAULT_INDICES_DIR,
    load_benchmarks,
    load_run,
    parse_benchmark_arg,
    warn,
)

EQUITY_PNG: Final[str] = "equity_vs_benchmarks.png"
EQUITY_UNIT_PNG: Final[str] = "equity_vs_benchmarks_unit.png"
EQUITY_GROSS_PNG: Final[str] = "equity_vs_benchmarks_gross.png"
EQUITY_GROSS_UNIT_PNG: Final[str] = "equity_vs_benchmarks_gross_unit.png"
DRAWDOWN_PNG: Final[str] = "drawdown.png"
HEATMAP_PNG: Final[str] = "monthly_heatmap.png"
ROLLING_PNG: Final[str] = "rolling.png"
REPORT_HTML: Final[str] = "report.html"
METRICS_JSON: Final[str] = "metrics.json"


def _signed_dd(payload: dict) -> dict:
    """JSON contract: max_drawdown_pct is NEGATIVE, matching engine/combine summaries."""
    out = dict(payload)
    value = out.get("max_drawdown_pct")
    if isinstance(value, (int, float)) and value == value:
        out["max_drawdown_pct"] = -abs(float(value))
    return out

GRID_RULE: Final[str] = "#DFE3E8"

SECTIONS: Final[tuple[tuple[str, str], ...]] = (
    ("overview", "Overview"),
    ("equity", "Equity"),
    ("drawdown", "Drawdown"),
    ("monthly", "Monthly P&L"),
    ("trades", "Trades"),
)

SCALE_AXIS: Final[str] = "scale"
BASIS_AXIS: Final[str] = "basis"
RUPEE_VIEW: Final[str] = "rupee"
UNIT_VIEW: Final[str] = "unit"
NET_BASIS: Final[str] = "net"
GROSS_BASIS: Final[str] = "gross"

# Each head the engine reports, with the plain-English reason it exists.
COST_HEADS: Final[tuple[tuple[str, str, str], ...]] = (
    ("stt", "STT", "Securities Transaction Tax — 0.1% of turnover on both buy and sell"),
    ("brokerage", "Brokerage", "min(₹20, 0.1%) per order, ₹5 floor"),
    ("stamp", "Stamp duty", "0.015% on the buy side only"),
    ("exchange_txn", "Exchange txn", "NSE charge on turnover"),
    ("sebi", "SEBI fees", "₹10 per crore of turnover"),
    ("ipft", "IPFT", "Investor Protection Fund levy, ~₹10 per crore"),
    ("dp", "DP charges", "₹20 per sell, charged by the depository"),
    ("gst", "GST", "18% on brokerage, exchange and SEBI charges"),
    ("slippage", "Slippage", "modelled gap between signal price and actual fill"),
)


@dataclass(frozen=True)
class EquityView:
    """One pre-rendered rendering of the equity chart, keyed by toggle state."""

    state: dict[str, str]
    filename: str
    path: Path


# --------------------------------------------------------------------------- #
# charts
# --------------------------------------------------------------------------- #

def plot_equity(
    nav: pd.Series,
    benchmarks: Mapping[str, pd.Series],
    out_path: Path,
    label: str,
    *,
    scale: str,
    capital: float,
    basis: str,
) -> Path:
    """The equity chart in one view.

    Rupee view: linear axis, every curve started with the same capital — it answers
    "what would my money have done". Unit view: log axis and growth multiples, the
    right scale for comparing rates of return.
    """
    in_rupees = scale == RUPEE_VIEW
    factor = capital if in_rupees else 1.0
    basis_text = "after costs" if basis == NET_BASIS else "before costs"

    fig, ax = new_figure(12.0, 5.8)
    ax.plot(nav.index, nav.to_numpy(dtype=float) * factor,
            label=f"{label} (strategy)", zorder=5, **strategy_style())
    for position, (name, series) in enumerate(benchmarks.items()):
        ax.plot(series.index, series.to_numpy(dtype=float) * factor, label=name,
                zorder=3, **benchmark_style(position))

    if in_rupees:
        rupee_axis(ax)
        ax.axhline(capital, color=GRID_RULE, linewidth=0.9, zorder=1)
        chart_title(
            ax,
            f"What {fmt_rupees_full(capital)} would have become",
            f"Same starting amount for every line · {basis_text}",
        )
        ax.set_ylabel("Value")
    else:
        apply_growth_axis(ax)
        ax.axhline(1.0, color=GRID_RULE, linewidth=0.9, zorder=1)
        chart_title(
            ax,
            "Growth of ₹1",
            f"Log scale — equal heights are equal percentage moves · {basis_text}",
        )
        ax.set_ylabel("Value of ₹1")

    def end_label(value: float) -> str:
        return fmt_rupees(value, decimals=1) if in_rupees else f"{value:.2f}x"

    final = float(nav.iloc[-1]) * factor
    end_labels = [(end_label(final), ACCENT, final)]
    for position, series in enumerate(benchmarks.values()):
        value = float(series.iloc[-1]) * factor
        end_labels.append((end_label(value), benchmark_style(position)["color"], value))
    place_end_labels(ax, end_labels)

    if benchmarks:
        ax.legend(loc="upper left")
    return save_figure(fig, out_path)


def build_equity_views(
    run: BacktestRun,
    benchmarks: Mapping[str, pd.Series],
    output: Path,
    capital: float,
) -> list[EquityView]:
    """Render the equity chart once per toggle combination the run supports.

    The default view (rupees, net of costs) keeps the contract filename and is the
    only variant emitted visible, so the page still works without JavaScript.
    """
    plans: list[tuple[dict[str, str], str, pd.Series]] = [
        ({SCALE_AXIS: RUPEE_VIEW, BASIS_AXIS: NET_BASIS}, EQUITY_PNG, run.nav),
        ({SCALE_AXIS: UNIT_VIEW, BASIS_AXIS: NET_BASIS}, EQUITY_UNIT_PNG, run.nav),
    ]
    if run.has_gross and run.nav_gross is not None:
        plans.append(
            ({SCALE_AXIS: RUPEE_VIEW, BASIS_AXIS: GROSS_BASIS}, EQUITY_GROSS_PNG,
             run.nav_gross)
        )
        plans.append(
            ({SCALE_AXIS: UNIT_VIEW, BASIS_AXIS: GROSS_BASIS}, EQUITY_GROSS_UNIT_PNG,
             run.nav_gross)
        )

    views: list[EquityView] = []
    for state, filename, series in plans:
        path = plot_equity(
            series, benchmarks, output / filename, run.label,
            scale=state[SCALE_AXIS], capital=capital, basis=state[BASIS_AXIS],
        )
        views.append(EquityView(state=state, filename=filename, path=path))
    return views


def plot_drawdown(
    nav: pd.Series,
    benchmarks: Mapping[str, pd.Series],
    out_path: Path,
    label: str,
) -> Path:
    """Strategy drawdown as a filled area with benchmark drawdowns overlaid."""
    fig, ax = new_figure(12.0, 4.9)
    strategy_dd = mx.drawdown_series(nav)
    values = strategy_dd.to_numpy(dtype=float)
    ax.fill_between(strategy_dd.index, values, 0.0, color=ACCENT, alpha=0.13, zorder=2)
    ax.plot(strategy_dd.index, values, label=f"{label} (strategy)", zorder=5,
            **strategy_style())
    for position, (name, series) in enumerate(benchmarks.items()):
        bench_dd = mx.drawdown_series(series)
        ax.plot(bench_dd.index, bench_dd.to_numpy(dtype=float), label=name, zorder=3,
                **benchmark_style(position))

    worst = mx.max_drawdown(nav)
    if worst.trough_date is not None and worst.max_drawdown > 0:
        ax.annotate(
            f"worst fall {worst.max_drawdown * 100:.1f}%  ·  {worst.trough_date.date()}",
            xy=(worst.trough_date, -worst.max_drawdown),
            xytext=(16, 26), textcoords="offset points", fontsize=9.5, color=ACCENT,
            fontweight="semibold", va="center",
            bbox={"facecolor": SURFACE, "edgecolor": "none", "pad": 2.0, "alpha": 0.9},
            arrowprops={"arrowstyle": "-", "color": ACCENT, "linewidth": 0.9,
                        "shrinkA": 3, "shrinkB": 2},
        )
    percent_axis(ax)
    ax.set_ylim(top=0.0)
    chart_title(ax, "How far below its own high the strategy sat")
    if benchmarks:
        ax.legend(loc="lower center", bbox_to_anchor=(0.5, -0.28),
                  ncol=min(4, 1 + len(benchmarks)))
    return save_figure(fig, out_path)


def plot_rolling(
    nav: pd.Series,
    benchmark: pd.Series | None,
    out_path: Path,
    label: str,
    window: int = mx.DEFAULT_ROLLING_WINDOW,
) -> Path:
    """Rolling `window`-day return of the strategy vs the primary benchmark."""
    fig, ax = new_figure(12.0, 4.9)
    rolling = mx.rolling_return(nav, window).dropna()
    values = rolling.to_numpy(dtype=float)
    ax.fill_between(rolling.index, values, 0.0, where=values >= 0,
                    color=POSITIVE, alpha=0.13, zorder=2)
    ax.fill_between(rolling.index, values, 0.0, where=values < 0,
                    color=NEGATIVE, alpha=0.13, zorder=2)
    ax.plot(rolling.index, values, label=f"{label} (strategy)", zorder=5, **strategy_style())
    if benchmark is not None:
        bench_roll = mx.rolling_return(benchmark, window).dropna()
        ax.plot(bench_roll.index, bench_roll.to_numpy(dtype=float),
                label=str(benchmark.name), zorder=3, **benchmark_style(0))
    ax.axhline(0.0, color=GRID_RULE, linewidth=1.0, zorder=1)
    percent_axis(ax)
    chart_title(ax, f"Profit or loss over any {window} trading days",
                "Each point is the return of the previous three months")
    if benchmark is not None:
        ax.legend(loc="upper left")
    return save_figure(fig, out_path)


def _symmetric_scale(values: np.ndarray) -> float:
    """Largest absolute finite magnitude, so zero sits on the ramp's midpoint."""
    finite = np.abs(values[np.isfinite(values)])
    return float(max(finite.max(), 1e-9)) if finite.size else 1e-9


def _annotate_cells(ax: Any, values: np.ndarray, scale: float) -> None:
    rows, columns = values.shape
    for row in range(rows):
        for column in range(columns):
            value = values[row, column]
            if not np.isfinite(value):
                continue
            intensity = abs(value) / scale if scale > 0 else 0.0
            ax.text(
                column, row, f"{value * 100.0:.1f}", ha="center", va="center",
                fontsize=8.5, color=SURFACE if intensity > 0.55 else INK,
                fontweight="semibold" if intensity > 0.55 else "normal",
            )


def plot_monthly_heatmap(table: pd.DataFrame, out_path: Path, label: str) -> Path:
    """Standalone PNG of the monthly grid (the HTML uses a native table instead)."""
    if table.empty:
        fig, ax = new_figure(9.0, 1.9)
        ax.axis("off")
        ax.text(0.5, 0.5, "Not enough history for a monthly table",
                ha="center", va="center", fontsize=11.5, color=MUTED)
        return save_figure(fig, out_path)

    month_values = table[list(mx.MONTH_LABELS)].to_numpy(dtype=float)
    year_values = table[[mx.YEAR_TOTAL_LABEL]].to_numpy(dtype=float)
    years = [str(year) for year in table.index]
    month_scale = _symmetric_scale(month_values)
    year_scale = _symmetric_scale(year_values)

    height = max(2.4, 0.44 * len(years) + 1.5)
    fig = plt.figure(figsize=(12.6, height))
    fig.patch.set_facecolor(SURFACE)
    grid = fig.add_gridspec(1, 2, width_ratios=[12.0, 1.5], wspace=0.04)
    ax_months = fig.add_subplot(grid[0, 0])
    ax_year = fig.add_subplot(grid[0, 1], sharey=ax_months)

    cmap = HEATMAP_CMAP.copy()
    cmap.set_bad("#F3F4F6")
    ax_months.imshow(np.ma.masked_invalid(month_values), cmap=cmap,
                     vmin=-month_scale, vmax=month_scale, aspect="auto",
                     interpolation="nearest")
    ax_year.imshow(np.ma.masked_invalid(year_values), cmap=cmap,
                   vmin=-year_scale, vmax=year_scale, aspect="auto",
                   interpolation="nearest")

    ax_months.set_xticks(range(len(mx.MONTH_LABELS)), labels=list(mx.MONTH_LABELS))
    ax_months.set_yticks(range(len(years)), labels=years)
    ax_months.xaxis.set_ticks_position("top")
    ax_year.set_xticks([0], labels=[mx.YEAR_TOTAL_LABEL], fontweight="semibold")
    ax_year.xaxis.set_ticks_position("top")

    for axis in (ax_months, ax_year):
        axis.set_xticks(np.arange(-0.5, axis.get_xlim()[1] + 0.5, 1), minor=True)
        axis.set_yticks(np.arange(-0.5, len(years), 1), minor=True)
        axis.grid(which="minor", color=SURFACE, linewidth=2.0)
        axis.grid(which="major", visible=False)
        axis.tick_params(which="both", length=0)
        for spine in axis.spines.values():
            spine.set_visible(False)
    ax_year.tick_params(left=False, labelleft=False)

    _annotate_cells(ax_months, month_values, month_scale)
    _annotate_cells(ax_year, year_values, year_scale)
    ax_months.set_title(f"Profit or loss each month, % — {label}", loc="left", pad=26)
    return save_figure(fig, out_path)


# --------------------------------------------------------------------------- #
# metrics table
# --------------------------------------------------------------------------- #

METRIC_ROWS: Final[tuple[tuple[str, str, str], ...]] = (
    ("Period", "start", "range"),
    ("Years", "years", "num"),
    ("Total return", "total_return_pct", "pct"),
    ("Return a year (CAGR)", "cagr_pct", "pct"),
    ("Ann. volatility", "ann_volatility_pct", "pct_neutral"),
    ("Sharpe", "sharpe", "num"),
    ("Sortino", "sortino", "num"),
    ("Worst fall (max drawdown)", "max_drawdown_pct", "drawdown"),
    ("Date of the low", "max_dd_trough", "text"),
    ("Back to the old high", "max_dd_recovery", "text"),
    ("Calmar", "calmar", "num"),
    ("Best month", "best_month_pct", "pct"),
    ("Worst month", "worst_month_pct", "pct"),
    ("Winning months", "positive_months_pct", "pct_neutral_1"),
    ("Months observed", "n_months", "int"),
)


def _metric_cell(kind: str, payload: Mapping[str, Any], key: str) -> page.Cell:
    value = payload.get(key)
    if kind == "range":
        return f"{fmt_text(payload.get('start'))} → {fmt_text(payload.get('end'))}"
    if kind == "pct":
        return signed_cell(value, fmt_pct(value))
    if kind == "pct_neutral":  # volatility has no good or bad direction
        return fmt_pct(value)
    if kind == "pct_neutral_1":
        return fmt_pct(value, 1)
    if kind == "drawdown":
        if value is None or value != value:
            return "—"
        if abs(float(value)) < 0.005:
            return "0.00%"
        return f"−{fmt_pct(abs(float(value)))}", "neg"
    if kind == "num":
        return fmt_num(value)
    if kind == "int":
        return fmt_num(value, 0)
    return fmt_text(value)


def build_metrics_table(
    strategy: mx.CurveMetrics,
    benchmarks: Mapping[str, mx.CurveMetrics],
    capital: float,
) -> str:
    """Metric-per-row comparison of the strategy against every benchmark.

    A final-value row leads, in rupees or multiples depending on the scale toggle.
    """
    header = ["Metric", "Strategy", *benchmarks]
    strategy_payload = strategy.to_dict()
    benchmark_payloads = [value.to_dict() for value in benchmarks.values()]

    def final_cell(curve: mx.CurveMetrics) -> page.Cell:
        multiple = 1.0 + (curve.total_return_pct or 0.0) / 100.0
        return page.swap_value(
            SCALE_AXIS,
            {RUPEE_VIEW: fmt_rupees(multiple * capital), UNIT_VIEW: f"{multiple:.2f}x"},
            fmt_rupees(multiple * capital),
        )

    rows: list[list[page.Cell]] = [
        ["Ended up with", final_cell(strategy),
         *(final_cell(value) for value in benchmarks.values())]
    ]
    for title, key, kind in METRIC_ROWS:
        row: list[page.Cell] = [title, _metric_cell(kind, strategy_payload, key)]
        row.extend(_metric_cell(kind, payload, key) for payload in benchmark_payloads)
        rows.append(row)
    return page.table(header, rows, lead_column=1)


def build_monthly_section(table: pd.DataFrame) -> str:
    """Monthly P&L as a native HTML heatmap table."""
    if table.empty:
        return '<p class="note">Not enough history for a monthly table.</p>'
    month_labels = list(mx.MONTH_LABELS)

    def as_percent(value: Any) -> float | None:
        return None if pd.isna(value) else float(value) * 100.0

    values = [
        [as_percent(row[label]) for label in month_labels]
        for _year, row in table.iterrows()
    ]
    totals = [as_percent(row[mx.YEAR_TOTAL_LABEL]) for _year, row in table.iterrows()]
    return page.heatmap_table(
        row_labels=[str(year) for year in table.index],
        column_labels=month_labels,
        values=values,
        total_labels=[mx.YEAR_TOTAL_LABEL],
        totals=totals,
    )


# --------------------------------------------------------------------------- #
# costs
# --------------------------------------------------------------------------- #

def build_cost_popup(
    breakdown: Mapping[str, float],
    total_pct: float | None,
    model: str | None,
    capital: float,
    net: mx.CurveMetrics,
    gross: mx.CurveMetrics | None,
) -> str:
    """The ⓘ popup itemising what the costs were and why each one exists."""
    described = {key: (title, why) for key, title, why in COST_HEADS}
    rows: list[tuple[str, str, str]] = []
    for key, amount in breakdown.items():
        title, why = described.get(key, (key.replace("_", " ").title(), ""))
        rows.append((title, fmt_rupees(amount), why))

    total_amount = float(sum(breakdown.values()))
    total_text = fmt_rupees(total_amount)
    if total_pct is not None:
        total_text = f"{total_text} · {fmt_pct(total_pct, 2)} of capital"

    notes: list[str] = []
    if model:
        notes.append(f"Cost model: {model}.")
    notes.append(f"Amounts are rupees on a {fmt_rupees_full(capital)} starting pot.")
    if gross is not None:
        drag = (gross.cagr_pct or 0.0) - (net.cagr_pct or 0.0)
        notes.append(
            f"Costs cut the yearly return from {fmt_pct(gross.cagr_pct, 2)} to "
            f"{fmt_pct(net.cagr_pct, 2)} — a drag of {fmt_pct(drag, 2)} a year."
        )
    return page.info_popup(
        "What the costs were", rows, ("Total costs", total_text), " ".join(notes)
    )


# --------------------------------------------------------------------------- #
# sections
# --------------------------------------------------------------------------- #

def build_stat_tiles(
    strategy: mx.CurveMetrics,
    benchmarks: Mapping[str, mx.CurveMetrics],
    stats: mx.TradeStats | None,
) -> str:
    """The six key stats, each with a line of context beneath it."""
    primary = next(iter(benchmarks.values()), None)
    cagr_sub = (
        f"{fmt_pct(strategy.cagr_pct - primary.cagr_pct, 1, signed=True)} vs {primary.label}"
        if primary is not None
        else "no benchmark"
    )
    items: list[tuple[str, str, str, str]] = [
        ("Return a year", fmt_pct(strategy.cagr_pct, 1), cagr_sub, "accent"),
        ("Sharpe", fmt_num(strategy.sharpe),
         f"vol {fmt_pct(strategy.ann_volatility_pct, 1)}", ""),
        ("Worst fall", f"−{fmt_pct(strategy.max_drawdown_pct, 1)}",
         fmt_text(strategy.max_dd_trough), ""),
        ("Calmar", fmt_num(strategy.calmar), "return per unit of fall", ""),
    ]
    if stats is not None:
        items.append(("Win rate", fmt_pct(stats.win_rate_pct, 1),
                      f"{stats.n_trades} trades", ""))
        items.append(("Profit factor", fmt_num(stats.profit_factor),
                      "gross win / loss", ""))
    else:
        items.append(("Win rate", "—", "no trades.csv", ""))
        items.append(("Profit factor", "—", "no trades.csv", ""))
    return page.stat_tiles(items)


def build_trades_body(stats: mx.TradeStats, n_rows: int) -> str:
    """Trade statistics: a compact table plus the exit-reason breakdown."""
    rows: list[list[page.Cell]] = [
        ["Trades (with a usable return)", fmt_num(stats.n_trades, 0)],
        ["Wins / losses", f"{stats.n_wins} / {stats.n_losses}"],
        ["Win rate", fmt_pct(stats.win_rate_pct, 1)],
        ["Profit factor", fmt_num(stats.profit_factor)],
        ["Average trade", signed_cell(stats.avg_return_pct, fmt_pct(stats.avg_return_pct))],
        ["Average win", signed_cell(stats.avg_win_pct, fmt_pct(stats.avg_win_pct))],
        ["Average loss", signed_cell(stats.avg_loss_pct, fmt_pct(stats.avg_loss_pct))],
        ["Expectancy per trade",
         signed_cell(stats.expectancy_pct, fmt_pct(stats.expectancy_pct))],
        ["Best trade", signed_cell(stats.best_trade_pct, fmt_pct(stats.best_trade_pct))],
        ["Worst trade", signed_cell(stats.worst_trade_pct, fmt_pct(stats.worst_trade_pct))],
        ["Average R", signed_cell(stats.avg_r, fmt_num(stats.avg_r))],
        ["Total R", signed_cell(stats.total_r, fmt_num(stats.total_r, 1))],
        ["Average holding period", f"{fmt_num(stats.avg_holding_days, 1)} days"],
    ]
    body = page.table(["Statistic", "Value"], rows)
    if stats.exit_reasons:
        exit_rows: list[list[page.Cell]] = [
            [fmt_text(reason), fmt_num(count, 0), fmt_pct(100.0 * count / max(stats.n_trades, 1), 1)]
            for reason, count in sorted(stats.exit_reasons.items(), key=lambda item: -item[1])
        ]
        body += "<h3>Why positions were closed</h3>" + page.table(
            ["Exit reason", "Trades", "Share"], exit_rows
        )
    return body


def build_hero_meta(
    run: BacktestRun,
    strategy: mx.CurveMetrics,
    benchmark_names: Sequence[str],
    capital: float,
    cost_popup: str,
) -> list[tuple[str, str]]:
    """Key/value pairs for the page header."""
    meta: list[tuple[str, str]] = [
        ("Period", f"{strategy.start} → {strategy.end}"),
        ("Started with", fmt_rupees_full(capital)),
        ("Universe", fmt_text(run.summary.get("universe"))),
    ]
    rebalance = run_io.rebalance_description(run)
    if rebalance:
        meta.append(("Rebalance", fmt_text(rebalance)))
    meta.append(("Benchmarks", fmt_text(", ".join(benchmark_names) or "none")))

    total_pct = run_io.total_cost_pct(run)
    cost_bps = run.summary.get("cost_bps")
    if total_pct is not None:
        cost_text = fmt_pct(total_pct, 2)
    elif cost_bps is not None:
        cost_text = f"{fmt_num(cost_bps, 1)} bps"
    else:
        cost_text = "—"
    meta.append(("Costs", f"{cost_text} {cost_popup}" if cost_popup else cost_text))
    return meta


def build_equity_body(
    run: BacktestRun,
    views: Sequence[EquityView],
    capital: float,
    strategy: mx.CurveMetrics,
) -> str:
    """The Equity card: toggles, the swappable chart, and a plain lead sentence."""
    multiple = float(run.nav.iloc[-1]) / float(run.nav.iloc[0])
    final_value = page.swap_value(
        SCALE_AXIS,
        {
            RUPEE_VIEW: fmt_rupees(multiple * capital),
            UNIT_VIEW: f"{multiple:.2f}x your money",
        },
        fmt_rupees(multiple * capital),
    )
    lead = page.lead_line(
        f"{fmt_rupees_full(capital)} invested at the start would be {final_value} "
        f"by {fmt_text(strategy.end)}, after costs."
    )
    scale_toggle = page.segmented(
        SCALE_AXIS,
        ((RUPEE_VIEW, f"{fmt_rupees_full(capital)} invested"), (UNIT_VIEW, "Growth of ₹1")),
        RUPEE_VIEW,
    )
    basis_toggle = ""
    if run.has_gross:
        basis_toggle = page.segmented(
            BASIS_AXIS, ((NET_BASIS, "Net of costs"), (GROSS_BASIS, "Gross of costs")),
            NET_BASIS,
        )
    figures = page.variant_figures([(view.state, view.path) for view in views])
    note = (
        "Net of costs is what you would actually have kept. Gross ignores every charge "
        "and is only useful for seeing what the costs took."
        if run.has_gross
        else "This run does not carry a before-costs curve, so there is nothing to "
             "compare the net figures against."
    )
    return (
        lead
        + page.controls(scale_toggle, basis_toggle)
        + figures
        + f'<p class="note">{note}</p>'
    )


def build_drawdown_body(
    strategy: mx.CurveMetrics,
    nav: pd.Series,
    capital: float,
    images: Mapping[str, Path],
    rolling_window: int,
) -> str:
    """The Drawdown card, with the worst fall stated in rupees."""
    worst = mx.max_drawdown(nav)
    peak_value = (
        float(nav.loc[worst.peak_date]) * capital if worst.peak_date is not None
        else float("nan")
    )
    trough_value = (
        float(nav.loc[worst.trough_date]) * capital if worst.trough_date is not None
        else float("nan")
    )
    recovery = (
        f"It took {fmt_num(worst.recovery_days, 0)} days to get back to that high."
        if worst.recovery_date is not None
        else "It had not got back to that high by the end of the test."
    )
    lead = page.lead_line(
        f"Worst peak-to-trough fall: <b>−{fmt_pct(strategy.max_drawdown_pct, 1)}</b> — a "
        f"{fmt_rupees_full(capital)} pot that had grown to {fmt_rupees(peak_value)} was "
        f"down to {fmt_rupees(trough_value)} at the low. {recovery}"
    )
    detail = page.table(
        ["Peak", "The low", "Fall", "Back to the old high", "Days to recover"],
        [[
            fmt_text(strategy.max_dd_peak),
            fmt_text(strategy.max_dd_trough),
            (f"−{fmt_pct(strategy.max_drawdown_pct)}", "neg"),
            fmt_text(strategy.max_dd_recovery),
            fmt_num(strategy.max_dd_recovery_days, 0),
        ]],
    )
    return (
        lead
        + page.figure(images[DRAWDOWN_PNG])
        + "<h3>The worst stretch</h3>" + detail
        + f"<h3>Rolling {rolling_window}-day return</h3>"
        + page.figure(images[ROLLING_PNG])
    )


def build_report_html(
    run: BacktestRun,
    strategy_metrics: mx.CurveMetrics,
    benchmark_metrics: Mapping[str, mx.CurveMetrics],
    gross_metrics: mx.CurveMetrics | None,
    monthly_table: pd.DataFrame,
    equity_views: Sequence[EquityView],
    images: Mapping[str, Path],
    rolling_window: int,
    capital: float,
) -> str:
    """Assemble the one-page HTML report."""
    stats = (
        mx.trade_stats(run.trades) if run.has_trades and run.trades is not None else None
    )
    breakdown = run_io.cost_breakdown(run)
    cost_popup = (
        build_cost_popup(
            breakdown, run_io.total_cost_pct(run), run_io.cost_model(run),
            capital, strategy_metrics, gross_metrics,
        )
        if breakdown
        else ""
    )
    primary = next(iter(benchmark_metrics.values()), None)
    verdict = (
        f"It made {fmt_pct(strategy_metrics.cagr_pct, 1)} a year against "
        f"{fmt_pct(primary.cagr_pct, 1)} for {primary.label}."
        if primary is not None
        else f"It made {fmt_pct(strategy_metrics.cagr_pct, 1)} a year."
    )

    sections = [
        page.card(
            "overview", "Overview",
            page.lead_line(verdict)
            + build_stat_tiles(strategy_metrics, benchmark_metrics, stats)
            + "<h3>Strategy vs buying an index instead</h3>"
            + build_metrics_table(strategy_metrics, benchmark_metrics, capital),
            subtitle="How the strategy did, next to simply buying and holding an index.",
            note="Every number here is recomputed from the run's own equity curve. No "
                 "risk-free rate; yearly figures use calendar days, and the ratios "
                 "annualise daily moves with &radic;252.",
        ),
        page.card(
            "equity", "Equity",
            build_equity_body(run, equity_views, capital, strategy_metrics),
            subtitle="What the money did over time, against the same amount put into "
                     "an index instead.",
        ),
        page.card(
            "drawdown", "Drawdown",
            build_drawdown_body(strategy_metrics, run.nav, capital, images, rolling_window),
            subtitle="The losing stretches — how deep they went and how long they lasted.",
        ),
        page.card(
            "monthly", "Monthly P&L",
            build_monthly_section(monthly_table),
            subtitle="Each cell is that month's profit or loss in percent. Green is a "
                     "gain, red a loss; the Year column chains that year's months.",
        ),
    ]
    if stats is not None and run.trades is not None:
        sections.append(
            page.card("trades", "Trades", build_trades_body(stats, len(run.trades)),
                      subtitle=f"Every one of the {stats.n_trades} positions the strategy "
                               "opened and closed.")
        )
    else:
        sections.append(
            page.card("trades", "Trades",
                      '<p class="note">No <code>trades.csv</code> in this run directory, so '
                      "trade-level statistics are unavailable.</p>",
                      subtitle="Per-position results, when the run records them.")
        )

    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return page.shell(
        eyebrow="Backtest report",
        title=strategy_metrics.label,
        meta=build_hero_meta(
            run, strategy_metrics, list(benchmark_metrics), capital, cost_popup
        ),
        nav_items=SECTIONS,
        sections=sections,
        footer=f"Generated {generated} by visualiser/plot_report.py",
    )


# --------------------------------------------------------------------------- #
# orchestration
# --------------------------------------------------------------------------- #

def generate_report(
    run_dir: Path | str,
    benchmark_names: Sequence[str],
    out_dir: Path | None = None,
    *,
    rolling_window: int = mx.DEFAULT_ROLLING_WINDOW,
    indices_dir: Path = DEFAULT_INDICES_DIR,
    capital: float | None = None,
) -> dict[str, Path]:
    """Produce every artefact for one run and return the written paths by name."""
    run = load_run(run_dir)
    output = (out_dir or run.run_dir / "report").expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    start_capital = (
        capital if capital and capital > 0 else run_io.capital(run, DEFAULT_CAPITAL)
    )

    benchmarks = load_benchmarks(benchmark_names, run.nav, indices_dir)
    strategy_metrics = mx.curve_metrics(run.nav, run.label)
    benchmark_metrics = {
        name: mx.curve_metrics(series, name) for name, series in benchmarks.items()
    }
    gross_metrics = (
        mx.curve_metrics(run.nav_gross, f"{run.label} gross")
        if run.has_gross and run.nav_gross is not None
        else None
    )
    monthly_table = mx.monthly_return_table(run.nav)
    primary_benchmark = next(iter(benchmarks.values()), None)

    equity_views = build_equity_views(run, benchmarks, output, start_capital)
    images = {
        DRAWDOWN_PNG: plot_drawdown(run.nav, benchmarks, output / DRAWDOWN_PNG, run.label),
        HEATMAP_PNG: plot_monthly_heatmap(monthly_table, output / HEATMAP_PNG, run.label),
        ROLLING_PNG: plot_rolling(
            run.nav, primary_benchmark, output / ROLLING_PNG, run.label, rolling_window
        ),
    }

    html_path = output / REPORT_HTML
    html_path.write_text(
        build_report_html(
            run, strategy_metrics, benchmark_metrics, gross_metrics, monthly_table,
            equity_views, images, rolling_window, start_capital,
        ),
        encoding="utf-8",
    )

    breakdown = run_io.cost_breakdown(run)
    metrics_path = output / METRICS_JSON
    metrics_path.write_text(
        json.dumps(
            mx.json_safe(
                {
                    "run_dir": str(run.run_dir),
                    "label": run.label,
                    "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "rolling_window": rolling_window,
                    "capital": start_capital,
                    "rebalance": run_io.rebalance_description(run),
                    "strategy": _signed_dd(strategy_metrics.to_dict()),
                    "strategy_gross": _signed_dd(gross_metrics.to_dict()) if gross_metrics else None,
                    "benchmarks": {
                        name: _signed_dd(value.to_dict())
                        for name, value in benchmark_metrics.items()
                    },
                    "costs": {
                        "breakdown_rs": dict(breakdown) or None,
                        "total_rs": float(sum(breakdown.values())) if breakdown else None,
                        "total_cost_pct": run_io.total_cost_pct(run),
                        "cost_model": run_io.cost_model(run),
                    },
                    "monthly_returns_pct": {
                        str(year): {
                            column: (None if pd.isna(value) else float(value) * 100.0)
                            for column, value in row.items()
                        }
                        for year, row in monthly_table.iterrows()
                    },
                    "trade_stats": (
                        mx.trade_stats(run.trades).to_dict()
                        if run.has_trades and run.trades is not None
                        else None
                    ),
                    "summary_json": dict(run.summary),
                }
            ),
            indent=2,
        ),
        encoding="utf-8",
    )

    written = {view.filename: view.path for view in equity_views}
    written.update(images)
    written[REPORT_HTML] = html_path
    written[METRICS_JSON] = metrics_path
    return written


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plot_report.py",
        description="Render charts, an HTML report and metrics.json for a backtest run.",
    )
    parser.add_argument("run_dir", type=Path, help="run directory containing equity_curve.csv")
    parser.add_argument(
        "--benchmarks",
        default=None,
        help="comma-separated index names from data/indices (default: NIFTY500,NIFTY50; "
             "'none' disables benchmarks)",
    )
    parser.add_argument("--out", type=Path, default=None,
                        help="output directory (default: <run_dir>/report)")
    parser.add_argument("--rolling-window", type=int, default=mx.DEFAULT_ROLLING_WINDOW,
                        help="rolling return window in trading days (default: 63)")
    parser.add_argument("--capital", type=float, default=None,
                        help="starting capital in rupees for the money view (default: the "
                             f"run's own, else {DEFAULT_CAPITAL:.0f})")
    parser.add_argument("--indices-dir", type=Path, default=DEFAULT_INDICES_DIR,
                        help=f"benchmark CSV directory (default: {DEFAULT_INDICES_DIR})")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if args.rolling_window < 1:
        warn(f"--rolling-window must be >= 1, got {args.rolling_window}")
        return 2
    if args.capital is not None and args.capital <= 0:
        warn(f"--capital must be positive, got {args.capital}")
        return 2
    written = generate_report(
        run_dir=args.run_dir,
        benchmark_names=parse_benchmark_arg(args.benchmarks),
        out_dir=args.out,
        rolling_window=args.rolling_window,
        indices_dir=args.indices_dir,
        capital=args.capital,
    )
    print(f"[visualiser] report for {args.run_dir}:")
    for name, path in written.items():
        print(f"  {name:34s} {path}  ({path.stat().st_size / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
