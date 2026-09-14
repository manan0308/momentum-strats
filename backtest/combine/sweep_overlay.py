"""Sweep an overlay sleeve's weight against a base strategy and tabulate the result.

    python3 sweep_overlay.py \
        --base "FABLE15:../../strategies/fable15/results/nav_full.csv" \
        --overlay "GOLD:index:ETF_GOLDBEES" \
        --allow-legacy-components \
        --weights 0:50:5 --rebalance monthly --cost-bps 10 --out outputs/sweep_fable15_gold

Every row is measured over the *same* window — the one shared by the base and
the overlay — so the 0% row is the honest like-for-like baseline rather than the
base strategy's full history. Writes ``overlay_sweep.csv`` and
``overlay_sweep.md``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from combine import (  # noqa: E402
        DEFAULT_CALENDAR,
        REBALANCE_CHOICES,
        CombineConfig,
        blend,
        load_components,
        resolve_window,
        write_outputs,
    )
    from loaders import ComponentSpec, parse_component_spec  # noqa: E402
else:
    from .combine import (  # noqa: E402
        DEFAULT_CALENDAR,
        REBALANCE_CHOICES,
        CombineConfig,
        blend,
        load_components,
        resolve_window,
        write_outputs,
    )
    from .loaders import ComponentSpec, parse_component_spec  # noqa: E402

METRIC_COLUMNS: tuple[str, ...] = (
    "cagr_pct", "sharpe", "sortino", "max_drawdown_pct", "calmar", "ann_vol_pct",
    "total_return_pct", "n_rebalances", "total_cost_pct", "turnover_pct_per_yr",
)


def parse_weight_grid(text: str) -> list[float]:
    """``start:stop:step`` in percent (``0:50:5``) or a comma list (``0,10,25``)."""
    if ":" in text:
        parts = text.split(":")
        if len(parts) != 3:
            raise ValueError(f"--weights {text!r} must be start:stop:step or a comma list")
        start, stop, step = (float(p) for p in parts)
        if step <= 0.0:
            raise ValueError(f"--weights step must be positive, got {step}")
        values: list[float] = []
        current = start
        while current <= stop + 1e-9:
            values.append(round(current, 6))
            current += step
        return values
    return [float(p) for p in text.split(",") if p.strip()]


def sweep(
    base: ComponentSpec,
    overlay: ComponentSpec,
    weights_pct: list[float],
    config: CombineConfig,
    out_dir: Path | None = None,
    write_runs: bool = False,
) -> pd.DataFrame:
    """Blend base+overlay at each overlay weight, over one common window."""
    invalid = [w for w in weights_pct if w < 0.0 or w >= 100.0]
    if invalid:
        raise ValueError(f"overlay weights must be in [0, 100): {invalid}")

    pair = [ComponentSpec(base.name, base.path, 0.5, base.nav_col),
            ComponentSpec(overlay.name, overlay.path, 0.5, overlay.nav_col)]
    start, end, late = resolve_window(
        load_components(pair, allow_legacy=config.allow_legacy_sources), config
    )
    window = CombineConfig(
        rebalance=config.rebalance, cost_bps=config.cost_bps, capital=config.capital,
        allow_late_start=config.allow_late_start, start=start, end=end,
        calendar_path=config.calendar_path,
        allow_sparse_calendar=config.allow_sparse_calendar,
        max_ffill_sessions=config.max_ffill_sessions,
        allow_legacy_sources=config.allow_legacy_sources,
    )

    rows: list[dict[str, object]] = []
    for weight_pct in weights_pct:
        overlay_weight = weight_pct / 100.0
        if overlay_weight == 0.0:
            specs = [ComponentSpec(base.name, base.path, 1.0, base.nav_col)]
        else:
            specs = [
                ComponentSpec(base.name, base.path, 1.0 - overlay_weight, base.nav_col),
                ComponentSpec(overlay.name, overlay.path, overlay_weight, overlay.nav_col),
            ]
        result = blend(specs, window)
        summary = result.summary
        rows.append({"overlay_weight_pct": weight_pct,
                     **{col: summary[col] for col in METRIC_COLUMNS}})
        if write_runs and out_dir is not None:
            write_outputs(result, out_dir / f"w{int(round(weight_pct)):03d}",
                          argv=["sweep_overlay.py", f"--overlay-weight={weight_pct}"])

    table = pd.DataFrame(rows)
    table.attrs["window"] = (start, end)
    table.attrs["late"] = late
    table.attrs["base"] = base.name
    table.attrs["overlay"] = overlay.name
    table.attrs["config"] = window
    return table


def format_markdown(table: pd.DataFrame) -> str:
    """Small markdown report: the sweep table plus which weight won on what."""
    start, end = table.attrs["window"]
    config: CombineConfig = table.attrs["config"]
    base, overlay = table.attrs["base"], table.attrs["overlay"]
    header = [
        f"# {base} + {overlay} overlay sweep",
        "",
        f"- Window: **{start.date()} .. {end.date()}** (identical for every row)",
        f"- Rebalance: **{config.rebalance}**, cost **{config.cost_bps} bps** per side on "
        "traded notional",
        f"- Late start allowed: **{config.allow_late_start}**"
        + (f" — late components: {', '.join(f'{k}@{v.date()}' for k, v in table.attrs['late'].items())}"
           if table.attrs["late"] else ""),
        "",
        "| Overlay % | CAGR % | Sharpe | Sortino | MaxDD % | Calmar | AnnVol % | TotalRet % |"
        " Cost % |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for _, row in table.iterrows():
        header.append(
            f"| {row['overlay_weight_pct']:.0f} | {row['cagr_pct']:.2f} | {row['sharpe']:.2f} | "
            f"{row['sortino']:.2f} | {row['max_drawdown_pct']:.2f} | {row['calmar']:.2f} | "
            f"{row['ann_vol_pct']:.2f} | {row['total_return_pct']:.2f} | "
            f"{row['total_cost_pct']:.2f} |"
        )
    baseline = table.loc[table["overlay_weight_pct"].idxmin()]
    best = {metric: table.loc[table[metric].idxmax()] for metric in ("cagr_pct", "sharpe", "calmar")}
    shallowest = table.loc[table["max_drawdown_pct"].idxmax()]
    header += [
        "",
        "## Read-out",
        "",
        f"- Baseline ({baseline['overlay_weight_pct']:.0f}% overlay): CAGR "
        f"{baseline['cagr_pct']:.2f}%, Sharpe {baseline['sharpe']:.2f}, MaxDD "
        f"{baseline['max_drawdown_pct']:.2f}%",
        f"- Best CAGR: {best['cagr_pct']['overlay_weight_pct']:.0f}% overlay "
        f"({best['cagr_pct']['cagr_pct']:.2f}%)",
        f"- Best Sharpe: {best['sharpe']['overlay_weight_pct']:.0f}% overlay "
        f"({best['sharpe']['sharpe']:.2f})",
        f"- Best Calmar: {best['calmar']['overlay_weight_pct']:.0f}% overlay "
        f"({best['calmar']['calmar']:.2f})",
        f"- Shallowest drawdown: {shallowest['overlay_weight_pct']:.0f}% overlay "
        f"({shallowest['max_drawdown_pct']:.2f}%)",
        "",
        "In-sample on one overlay asset over one window — treat a Sharpe/Calmar improvement as "
        "a hypothesis, not a result.",
    ]
    return "\n".join(header) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sweep an overlay asset's weight against a base strategy."
    )
    parser.add_argument("--base", required=True, metavar="NAME:path",
                        help="base strategy series (weight is supplied by the sweep)")
    parser.add_argument("--overlay", required=True, metavar="NAME:path",
                        help="overlay asset series (index:NAME, run dir, date,nav CSV or OHLCV CSV)")
    parser.add_argument("--weights", default="0:50:5",
                        help="overlay weight grid in percent, start:stop:step or a comma list")
    parser.add_argument("--rebalance", choices=REBALANCE_CHOICES, default="monthly")
    parser.add_argument("--cost-bps", type=float, default=10.0)
    parser.add_argument("--capital", type=float, default=1_000_000.0)
    parser.add_argument("--nav-col", default=None)
    parser.add_argument("--allow-late-start", action="store_true")
    parser.add_argument("--calendar", type=Path, default=DEFAULT_CALENDAR)
    parser.add_argument("--max-ffill-sessions", type=int, default=5)
    parser.add_argument(
        "--allow-legacy-components",
        action="store_true",
        help=("explicitly accept bare CSV or implicit-v1 run components; all "
              "per-weight runs are labelled explicit-legacy-override"),
    )
    parser.add_argument("--write-runs", action="store_true",
                        help="also write a full run directory per weight")
    parser.add_argument("--out", type=Path, required=True)
    return parser


def _spec_without_weight(text: str, nav_col: str | None) -> ComponentSpec:
    """Accept ``NAME:path`` (weight supplied by the sweep) or ``NAME:path:weight``."""
    try:
        float(text.rsplit(":", 1)[-1])
    except ValueError:
        text = f"{text}:1.0"
    return parse_component_spec(text, nav_col)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    base = _spec_without_weight(args.base, args.nav_col)
    overlay = _spec_without_weight(args.overlay, args.nav_col)
    config = CombineConfig(
        rebalance=args.rebalance, cost_bps=args.cost_bps, capital=args.capital,
        allow_late_start=args.allow_late_start, calendar_path=args.calendar,
        max_ffill_sessions=args.max_ffill_sessions,
        allow_legacy_sources=args.allow_legacy_components,
    )
    table = sweep(base, overlay, parse_weight_grid(args.weights), config,
                  out_dir=args.out, write_runs=args.write_runs)
    args.out.mkdir(parents=True, exist_ok=True)
    table.to_csv(args.out / "overlay_sweep.csv", index=False)
    markdown = format_markdown(table)
    (args.out / "overlay_sweep.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"Wrote {args.out}/overlay_sweep.csv and overlay_sweep.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
