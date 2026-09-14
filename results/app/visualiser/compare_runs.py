#!/usr/bin/env python3
"""Compare several backtest runs side by side.

Usage
-----
    python3 compare_runs.py <run_dir1> <run_dir2> ... --out <dir>
                            [--benchmarks NIFTY500] [--labels a,b,...]
                            [--indices-dir <path>]

Outputs (in --out): comparison_equity.png, comparison_drawdown.png,
comparison.html (charts inlined as base64, tables native) and
comparison_metrics.json.

Every curve is rebased to 1.0 on the first date of the *common* window shared by
all runs, so the overlay is an apples-to-apples comparison. Runs whose own
history is longer than the common window are truncated; that is stated in the
report rather than silently applied.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final, Mapping, Sequence

import pandas as pd

import metrics as mx
import page
from design import (
    apply_growth_axis,
    benchmark_style,
    chart_title,
    fmt_num,
    fmt_pct,
    fmt_text,
    new_figure,
    percent_axis,
    place_end_labels,
    run_style,
    save_figure,
    signed_cell,
)
from runs import (
    BacktestRun,
    DEFAULT_INDICES_DIR,
    load_benchmarks,
    load_run,
    parse_benchmark_arg,
    warn,
)

EQUITY_PNG: Final[str] = "comparison_equity.png"
DRAWDOWN_PNG: Final[str] = "comparison_drawdown.png"
COMPARISON_HTML: Final[str] = "comparison.html"
COMPARISON_JSON: Final[str] = "comparison_metrics.json"


def _signed_dd(payload: dict[str, Any]) -> dict[str, Any]:
    """JSON contract: max_drawdown_pct is NEGATIVE, matching engine/combine summaries."""
    out = dict(payload)
    value = out.get("max_drawdown_pct")
    if isinstance(value, (int, float)) and value == value:
        out["max_drawdown_pct"] = -abs(float(value))
    return out
BENCHMARK_PREFIX: Final[str] = "[bm] "
GRID_RULE: Final[str] = "#DFE3E8"

SECTIONS: Final[tuple[tuple[str, str], ...]] = (
    ("overview", "Overview"),
    ("equity", "Equity"),
    ("drawdown", "Drawdown"),
    ("sources", "Sources"),
)


def common_window(curves: Mapping[str, pd.Series]) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Latest start and earliest end across curves; raises if they never overlap."""
    if not curves:
        raise ValueError("common_window: no curves supplied")
    start = max(series.index[0] for series in curves.values())
    end = min(series.index[-1] for series in curves.values())
    if start >= end:
        details = ", ".join(
            f"{name}: {series.index[0].date()}..{series.index[-1].date()}"
            for name, series in curves.items()
        )
        raise ValueError(f"runs do not share a common window ({details})")
    return start, end


def rebase_window(series: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    """Clip a curve to [start, end] and rebase it to 1.0."""
    clipped = series.loc[start:end]
    if clipped.empty:
        raise ValueError(f"curve '{series.name}' has no data in {start.date()}..{end.date()}")
    rebased = clipped / float(clipped.iloc[0])
    rebased.name = series.name
    return rebased


def unique_labels(runs: Sequence[BacktestRun], overrides: Sequence[str] | None) -> list[str]:
    """Labels for the legend: explicit overrides, else run labels de-duplicated."""
    if overrides:
        if len(overrides) != len(runs):
            raise ValueError(
                f"--labels has {len(overrides)} entries but {len(runs)} runs were given"
            )
        duplicates = {x for x in overrides if list(overrides).count(x) > 1}
        if duplicates:
            raise ValueError(
                f"--labels contains duplicates {sorted(duplicates)}; every run would not "
                "be shown — give each run a distinct label"
            )
        return list(overrides)
    labels: list[str] = []
    seen: dict[str, int] = {}
    for run in runs:
        base = run.label
        if base in seen:
            seen[base] += 1
            labels.append(f"{base} #{seen[base]}")
        else:
            seen[base] = 1
            labels.append(base)
    return labels


def _curve_style(label: str, position: int) -> dict[str, Any]:
    """Runs get the categorical palette; benchmarks stay grey context lines."""
    if label.startswith(BENCHMARK_PREFIX):
        return benchmark_style(position)
    return run_style(position)


def _split_styles(curves: Mapping[str, pd.Series]) -> list[tuple[str, pd.Series, dict[str, Any]]]:
    """Pair every curve with its style, numbering runs and benchmarks separately."""
    styled: list[tuple[str, pd.Series, dict[str, Any]]] = []
    run_index = benchmark_index = 0
    for label, series in curves.items():
        if label.startswith(BENCHMARK_PREFIX):
            styled.append((label, series, _curve_style(label, benchmark_index)))
            benchmark_index += 1
        else:
            styled.append((label, series, _curve_style(label, run_index)))
            run_index += 1
    return styled


def plot_comparison_equity(curves: Mapping[str, pd.Series], out_path: Path) -> Path:
    """Log-scale overlay of every run (and benchmark) over the common window."""
    fig, ax = new_figure(12.0, 5.8)
    end_labels: list[tuple[str, str, float]] = []
    for label, series, style in _split_styles(curves):
        ax.plot(series.index, series.to_numpy(dtype=float),
                label=label.replace(BENCHMARK_PREFIX, ""),
                zorder=3 if label.startswith(BENCHMARK_PREFIX) else 5, **style)
        final = float(series.iloc[-1])
        end_labels.append((f"{final:.2f}x", style["color"], final))
    apply_growth_axis(ax)
    ax.axhline(1.0, color=GRID_RULE, linewidth=0.9, zorder=1)
    place_end_labels(ax, end_labels)
    chart_title(ax, "Equity curves", "Common window, rebased to 1.0 — log scale")
    ax.set_ylabel("NAV")
    ax.legend(loc="upper left")
    return save_figure(fig, out_path)


def plot_comparison_drawdown(curves: Mapping[str, pd.Series], out_path: Path) -> Path:
    """Drawdown lines for every run over the common window."""
    fig, ax = new_figure(12.0, 4.9)
    for label, series, style in _split_styles(curves):
        drawdown = mx.drawdown_series(series)
        ax.plot(drawdown.index, drawdown.to_numpy(dtype=float),
                label=label.replace(BENCHMARK_PREFIX, ""),
                zorder=3 if label.startswith(BENCHMARK_PREFIX) else 5, **style)
    percent_axis(ax)
    ax.set_ylim(top=0.0)
    chart_title(ax, "Drawdown from peak")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, -0.28), ncol=min(4, len(curves)))
    return save_figure(fig, out_path)


COMPARISON_COLUMNS: Final[tuple[tuple[str, str, str], ...]] = (
    ("CAGR", "cagr_pct", "pct"),
    ("Total return", "total_return_pct", "pct"),
    ("Ann. vol", "ann_volatility_pct", "pct_neutral"),
    ("Sharpe", "sharpe", "num"),
    ("Sortino", "sortino", "num"),
    ("Max DD", "max_drawdown_pct", "drawdown"),
    ("Calmar", "calmar", "num"),
    ("Positive months", "positive_months_pct", "pct_neutral"),
)
# Best/worst month are deliberately absent: with 12 columns the table already
# overflows on a laptop, and each run's own report carries that detail.


def _cell(kind: str, value: Any) -> page.Cell:
    if kind == "pct":
        return signed_cell(value, fmt_pct(value))
    if kind == "pct_neutral":
        return fmt_pct(value, 1)
    if kind == "drawdown":
        if value is None or value != value:
            return "—"
        if abs(float(value)) < 0.005:
            return "0.00%"
        return f"−{fmt_pct(abs(float(value)))}", "neg"
    return fmt_num(value)


def build_comparison_table(
    per_curve: Mapping[str, mx.CurveMetrics],
    trade_stats: Mapping[str, mx.TradeStats],
) -> str:
    """One row per run/benchmark, one column per metric."""
    header = ["Run", *(title for title, _key, _kind in COMPARISON_COLUMNS),
              "Trades", "Win rate", "Profit factor"]
    rows: list[list[page.Cell]] = []
    for label, curve in per_curve.items():
        payload = curve.to_dict()
        row: list[page.Cell] = [page.truncating_name(label.replace(BENCHMARK_PREFIX, ""))]
        row.extend(_cell(kind, payload.get(key)) for _title, key, kind in COMPARISON_COLUMNS)
        stats = trade_stats.get(label)
        if stats is None:
            row.extend(["—", "—", "—"])
        else:
            row.extend([
                fmt_num(stats.n_trades, 0),
                fmt_pct(stats.win_rate_pct, 1),
                fmt_num(stats.profit_factor),
            ])
        rows.append(row)
    return page.table(header, rows, css_class="cmp")


def build_leader_tiles(per_curve: Mapping[str, mx.CurveMetrics]) -> str:
    """Who wins on each headline metric over the common window."""
    runs = {
        label: curve for label, curve in per_curve.items()
        if not label.startswith(BENCHMARK_PREFIX)
    }
    if not runs:
        return ""

    def leader(key: str, *, smallest: bool = False) -> tuple[str, float]:
        pairs = [
            (label, float(v) if (v := curve.to_dict().get(key)) is not None else float("nan"))
            for label, curve in runs.items()
        ]
        usable = [(label, value) for label, value in pairs if value == value]
        if not usable:
            return "—", float("nan")
        return min(usable, key=lambda item: item[1]) if smallest else max(
            usable, key=lambda item: item[1]
        )

    best_cagr, cagr_value = leader("cagr_pct")
    best_sharpe, sharpe_value = leader("sharpe")
    shallowest, dd_value = leader("max_drawdown_pct", smallest=True)
    best_calmar, calmar_value = leader("calmar")
    return page.stat_tiles([
        ("Best CAGR", fmt_pct(cagr_value, 1), fmt_text(best_cagr), "accent"),
        ("Best Sharpe", fmt_num(sharpe_value), fmt_text(best_sharpe), ""),
        ("Shallowest max DD", f"−{fmt_pct(dd_value, 1)}", fmt_text(shallowest), ""),
        ("Best Calmar", fmt_num(calmar_value), fmt_text(best_calmar), ""),
    ])


def build_comparison_html(
    per_curve: Mapping[str, mx.CurveMetrics],
    trade_stats: Mapping[str, mx.TradeStats],
    run_sources: Mapping[str, str],
    images: Mapping[str, Path],
    window: tuple[pd.Timestamp, pd.Timestamp],
    truncated: Mapping[str, str],
) -> str:
    """Assemble the one-page comparison report."""
    start, end = window
    truncation_note = ""
    if truncated:
        items = "".join(
            f"<li>{fmt_text(label)}: own history {fmt_text(span)}</li>"
            for label, span in truncated.items()
        )
        truncation_note = (
            "Truncated to the common window (these runs' own history is longer): "
            f'<ul class="note">{items}</ul>'
        )

    sections = [
        page.card(
            "overview", "Overview",
            build_leader_tiles(per_curve)
            + "<h3>Metrics over the common window</h3>"
            + build_comparison_table(per_curve, trade_stats),
            subtitle=f"All curves rebased to 1.0 on {start.date()}.",
            note="Risk-free rate 0; &radic;252 annualisation. " + truncation_note,
        ),
        page.card("equity", "Equity curves", page.figure(images[EQUITY_PNG]),
                  subtitle="Runs in colour, benchmarks in grey."),
        page.card("drawdown", "Drawdowns", page.figure(images[DRAWDOWN_PNG])),
        page.card(
            "sources", "Sources",
            page.table(["Run", "Directory"],
                       [[fmt_text(label), fmt_text(path)]
                        for label, path in run_sources.items()]),
        ),
    ]
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return page.shell(
        eyebrow="Backtest comparison",
        title=f"{len(run_sources)} runs compared",
        meta=[
            ("Common window", f"{start.date()} → {end.date()}"),
            ("Runs", str(len(run_sources))),
            ("Benchmarks", str(sum(1 for label in per_curve
                                   if label.startswith(BENCHMARK_PREFIX)))),
        ],
        nav_items=SECTIONS,
        sections=sections,
        footer=f"Generated {generated} by visualiser/compare_runs.py",
    )


def compare(
    run_dirs: Sequence[Path],
    out_dir: Path,
    *,
    benchmark_names: Sequence[str] = (),
    labels: Sequence[str] | None = None,
    indices_dir: Path = DEFAULT_INDICES_DIR,
) -> dict[str, Path]:
    """Build the comparison artefacts for two or more runs."""
    if len(run_dirs) < 2:
        raise ValueError("compare: at least two run directories are required")

    runs = [load_run(directory) for directory in run_dirs]
    resolved_labels = unique_labels(runs, labels)
    raw_curves = {label: run.nav for label, run in zip(resolved_labels, runs)}
    start, end = common_window(raw_curves)

    truncated: dict[str, str] = {}
    for label, series in raw_curves.items():
        if series.index[0] < start or series.index[-1] > end:
            truncated[label] = f"{series.index[0].date()}..{series.index[-1].date()}"

    curves: dict[str, pd.Series] = {
        label: rebase_window(series, start, end) for label, series in raw_curves.items()
    }
    reference = next(iter(curves.values()))
    for name, series in load_benchmarks(benchmark_names, reference, indices_dir).items():
        curves[f"{BENCHMARK_PREFIX}{name}"] = series

    output = out_dir.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    images = {
        EQUITY_PNG: plot_comparison_equity(curves, output / EQUITY_PNG),
        DRAWDOWN_PNG: plot_comparison_drawdown(curves, output / DRAWDOWN_PNG),
    }

    per_curve = {label: mx.curve_metrics(series, label) for label, series in curves.items()}
    trade_stats = {
        label: mx.trade_stats(run.trades)
        for label, run in zip(resolved_labels, runs)
        if run.has_trades and run.trades is not None
    }
    run_sources = {label: str(run.run_dir) for label, run in zip(resolved_labels, runs)}

    html_path = output / COMPARISON_HTML
    html_path.write_text(
        build_comparison_html(
            per_curve, trade_stats, run_sources, images, (start, end), truncated
        ),
        encoding="utf-8",
    )

    json_path = output / COMPARISON_JSON
    json_path.write_text(
        json.dumps(
            mx.json_safe(
                {
                    "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "common_window": {"start": start, "end": end},
                    "truncated_runs": dict(truncated),
                    "runs": dict(run_sources),
                    "metrics": {label: _signed_dd(curve.to_dict())
                                for label, curve in per_curve.items()},
                    "trade_stats": {label: stats.to_dict() for label, stats in trade_stats.items()},
                }
            ),
            indent=2,
        ),
        encoding="utf-8",
    )

    written = dict(images)
    written[COMPARISON_HTML] = html_path
    written[COMPARISON_JSON] = json_path
    return written


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="compare_runs.py",
        description="Overlay equity curves and metrics for two or more backtest runs.",
    )
    parser.add_argument("run_dirs", type=Path, nargs="+", help="two or more run directories")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--benchmarks", default="none",
                        help="comma-separated index names to overlay (default: none)")
    parser.add_argument("--labels", default=None,
                        help="comma-separated legend labels, one per run")
    parser.add_argument("--indices-dir", type=Path, default=DEFAULT_INDICES_DIR,
                        help=f"benchmark CSV directory (default: {DEFAULT_INDICES_DIR})")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if len(args.run_dirs) < 2:
        warn("compare_runs.py needs at least two run directories")
        return 2
    labels = [part.strip() for part in args.labels.split(",")] if args.labels else None
    written = compare(
        run_dirs=args.run_dirs,
        out_dir=args.out,
        benchmark_names=parse_benchmark_arg(args.benchmarks),
        labels=labels,
        indices_dir=args.indices_dir,
    )
    print(f"[visualiser] comparison of {len(args.run_dirs)} runs:")
    for name, path in written.items():
        print(f"  {name:26s} {path}  ({path.stat().st_size / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
