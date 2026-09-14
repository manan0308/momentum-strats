"""Head-to-head replay of individual setup templates.

This script evaluates every setup template separately on point-in-time replay
databases. It ranks the top N picks *within each template* by raw template
score, then measures forward returns from the source DB.

Run from ``backend``:

    python -m scripts.template_head_to_head
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import warnings
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import DATA_DIR, DB_PATH  # noqa: E402
from app.signals.setups import SETUP_REGISTRY  # noqa: E402
from scripts.replay_baseline_validation import (  # noqa: E402
    DEFAULT_HORIZONS,
    DEFAULT_REPLAY_DATES,
    Pick,
    _benchmark_above_200dma,
    _close_as_of_map,
    _fetch_all_tickers_with_data,
    _finite_float,
    _fmt_num,
    _fmt_pct,
    _iso_date,
    _json_safe,
    _median_turnover_20d_map,
    _summary_by_horizon,
    _trailing_63d_map,
    active_universe_tickers,
    build_replay_db,
    forward_returns_for_picks,
    resolve_trading_day,
    run_current_pipeline,
    summarize_forward_returns,
    support_tickers,
)

LOGGER = logging.getLogger(__name__)


@dataclass
class TemplateBasket:
    template_name: str
    picks: list[Pick]
    forward_returns: dict[str, list[Any]]
    summaries: list[Any]


@dataclass
class TemplateReplay:
    requested_date: str
    as_of_date: str
    active_universe_count: int
    setup_matches_count: int
    benchmark_above_200dma: bool | None
    match_counts: dict[str, int]
    baskets: list[TemplateBasket]
    warnings: list[str]


@dataclass
class TemplateSummary:
    template_name: str
    observable_dates: int
    positive_alpha_dates: int
    mean_21d_return_pct: float | None
    mean_21d_alpha_pct: float | None
    median_21d_return_pct: float | None
    total_picks: int
    zero_match_dates: int
    verdict: str


def _top_template_picks(
    con: duckdb.DuckDBPyConnection,
    as_of: date,
    template_name: str,
    top_n: int,
) -> list[Pick]:
    trailing = _trailing_63d_map(con, as_of)
    turnover = _median_turnover_20d_map(con, as_of)
    closes = _close_as_of_map(con, as_of)
    rows = con.execute(
        """
        SELECT ticker, setup_name, score, notes
        FROM setup_matches
        WHERE as_of_date = ?
          AND setup_name = ?
        ORDER BY score DESC NULLS LAST, ticker ASC
        LIMIT ?
        """,
        [as_of, template_name, top_n],
    ).fetchall()
    return [
        Pick(
            rank=index,
            ticker=str(ticker),
            setup_name=str(setup_name) if setup_name is not None else template_name,
            score=_finite_float(score),
            close_as_of=closes.get(str(ticker)),
            trailing_63d_return_pct=trailing.get(str(ticker)),
            median_turnover_20d_cr=turnover.get(str(ticker)),
            notes=str(notes) if notes else None,
        )
        for index, (ticker, setup_name, score, notes) in enumerate(rows, start=1)
    ]


def _setup_match_counts(con: duckdb.DuckDBPyConnection, as_of: date) -> dict[str, int]:
    rows = con.execute(
        """
        SELECT setup_name, count(*) AS n
        FROM setup_matches
        WHERE as_of_date = ?
        GROUP BY setup_name
        ORDER BY setup_name
        """,
        [as_of],
    ).fetchall()
    counts = {name: 0 for name in SETUP_REGISTRY}
    counts.update({str(name): int(n) for name, n in rows})
    return counts


def run_template_replay(
    source: duckdb.DuckDBPyConnection,
    source_db: Path,
    requested_date: date,
    *,
    top_n: int,
    horizons: tuple[int, ...],
) -> TemplateReplay:
    as_of = resolve_trading_day(source, requested_date)
    active = active_universe_tickers(source, as_of)
    support = [
        ticker
        for ticker in support_tickers(active)
        if ticker in _fetch_all_tickers_with_data(source, as_of)
    ]
    warnings_out: list[str] = []
    if as_of != requested_date:
        warnings_out.append(
            f"requested date {requested_date.isoformat()} is not a trading day; "
            f"using {as_of.isoformat()}"
        )
    if not active:
        raise RuntimeError(f"no active PIT tickers with source data for {as_of.isoformat()}")

    replay = build_replay_db(source_db, as_of, active, support)
    try:
        # Populate scalar overlays and base rates in the truncated replay DB.
        run_current_pipeline(replay, active, support, as_of, run_classifier=False)

        # Re-run classifier with every template, because production run_today
        # intentionally persists only the selected watchlist union.
        from app.signals import classifier

        all_match_count = int(
            classifier.run_today(replay, as_of, template_names=tuple(SETUP_REGISTRY.keys()))
            or 0
        )
        match_counts = _setup_match_counts(replay, as_of)
        baskets: list[TemplateBasket] = []
        for template_name in SETUP_REGISTRY:
            picks = _top_template_picks(replay, as_of, template_name, top_n)
            forward = forward_returns_for_picks(source, picks, as_of, horizons)
            baskets.append(
                TemplateBasket(
                    template_name=template_name,
                    picks=picks,
                    forward_returns=forward,
                    summaries=summarize_forward_returns(forward),
                )
            )
        return TemplateReplay(
            requested_date=requested_date.isoformat(),
            as_of_date=as_of.isoformat(),
            active_universe_count=len(active),
            setup_matches_count=all_match_count,
            benchmark_above_200dma=_benchmark_above_200dma(replay, as_of),
            match_counts=match_counts,
            baskets=baskets,
            warnings=warnings_out,
        )
    finally:
        replay.close()


def build_template_summaries(
    replays: list[TemplateReplay],
    *,
    horizon: int = 21,
) -> list[TemplateSummary]:
    returns_by_template: defaultdict[str, list[float]] = defaultdict(list)
    alpha_by_template: defaultdict[str, list[float]] = defaultdict(list)
    observed_dates_by_template: defaultdict[str, int] = defaultdict(int)
    positive_alpha_dates_by_template: defaultdict[str, int] = defaultdict(int)
    pick_count_by_template: defaultdict[str, int] = defaultdict(int)
    zero_match_dates_by_template: defaultdict[str, int] = defaultdict(int)

    for replay in replays:
        for basket in replay.baskets:
            pick_count_by_template[basket.template_name] += len(basket.picks)
            if not basket.picks:
                zero_match_dates_by_template[basket.template_name] += 1
            summary = _summary_by_horizon(basket).get(horizon)
            if summary is None or summary.mean_return_pct is None:
                continue
            observed_dates_by_template[basket.template_name] += 1
            returns_by_template[basket.template_name].append(summary.mean_return_pct)
            if summary.mean_excess_vs_benchmark_pct is not None:
                alpha = summary.mean_excess_vs_benchmark_pct
                alpha_by_template[basket.template_name].append(alpha)
                if alpha > 0:
                    positive_alpha_dates_by_template[basket.template_name] += 1

    out: list[TemplateSummary] = []
    for template_name in SETUP_REGISTRY:
        returns = returns_by_template[template_name]
        alphas = alpha_by_template[template_name]
        observed = observed_dates_by_template[template_name]
        positive = positive_alpha_dates_by_template[template_name]
        mean_alpha = float(np.mean(alphas)) if alphas else None
        if observed == 0:
            verdict = "insufficient"
        elif positive >= max(2, int(np.ceil(observed * 0.67))) and mean_alpha is not None and mean_alpha > 0:
            verdict = "keep_candidate"
        elif positive == 0 or (mean_alpha is not None and mean_alpha < 0):
            verdict = "kill_candidate"
        else:
            verdict = "watch"
        out.append(
            TemplateSummary(
                template_name=template_name,
                observable_dates=observed,
                positive_alpha_dates=positive,
                mean_21d_return_pct=float(np.mean(returns)) if returns else None,
                mean_21d_alpha_pct=mean_alpha,
                median_21d_return_pct=float(np.median(returns)) if returns else None,
                total_picks=pick_count_by_template[template_name],
                zero_match_dates=zero_match_dates_by_template[template_name],
                verdict=verdict,
            )
        )
    out.sort(
        key=lambda item: (
            item.mean_21d_alpha_pct is None,
            -(item.mean_21d_alpha_pct or -999.0),
            item.template_name,
        )
    )
    return out


def _forward_row(basket: TemplateBasket, ticker: str, horizon: int) -> Any | None:
    for row in basket.forward_returns.get(str(horizon), []):
        if row.ticker == ticker:
            return row
    return None


def write_markdown(
    path: Path,
    *,
    replays: list[TemplateReplay],
    summaries: list[TemplateSummary],
    generated_at: datetime,
    top_n: int,
    horizons: tuple[int, ...],
) -> None:
    lines: list[str] = [
        "# Template Head-to-Head Replay",
        "",
        f"Generated at: `{generated_at.isoformat()}`",
        f"Top N per template: `{top_n}`",
        f"Horizons: `{', '.join(str(h) for h in horizons)} trading days`",
        "",
        "Bias guardrails: each replay ranks templates inside a DB truncated to the as-of date; "
        "future rows are used only after selection to measure forward returns. Scores are raw "
        "template scores, not composite scores.",
        "",
        "## 21d Template Summary",
        "",
        "| Rank | Template | Obs Dates | Pos Alpha Dates | Mean 21d | Mean Alpha vs Nifty | Median 21d | Picks | Zero-Match Dates | Verdict |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for index, summary in enumerate(summaries, start=1):
        lines.append(
            "| "
            f"{index} | `{summary.template_name}` | {summary.observable_dates} | "
            f"{summary.positive_alpha_dates} | {_fmt_pct(summary.mean_21d_return_pct)} | "
            f"{_fmt_pct(summary.mean_21d_alpha_pct)} | {_fmt_pct(summary.median_21d_return_pct)} | "
            f"{summary.total_picks} | {summary.zero_match_dates} | {summary.verdict} |"
        )

    by_name = {summary.template_name: summary for summary in summaries}
    momentum = by_name.get("momentum_leader")
    rs = by_name.get("relative_strength_leader")
    lines.extend(["", "## Momentum vs RS Leader", ""])
    if momentum and rs:
        lines.append(
            f"`momentum_leader` mean 21d alpha: {_fmt_pct(momentum.mean_21d_alpha_pct)} "
            f"({momentum.positive_alpha_dates}/{momentum.observable_dates} positive dates)."
        )
        lines.append(
            f"`relative_strength_leader` mean 21d alpha: {_fmt_pct(rs.mean_21d_alpha_pct)} "
            f"({rs.positive_alpha_dates}/{rs.observable_dates} positive dates)."
        )
    else:
        lines.append("Momentum/RS comparison unavailable.")

    for replay in replays:
        lines.extend(
            [
                "",
                f"## Replay {replay.as_of_date}",
                "",
                f"Requested date: `{replay.requested_date}`",
                f"Active PIT universe: `{replay.active_universe_count}`",
                f"All-template setup matches: `{replay.setup_matches_count}`",
                f"Nifty above 200DMA: `{replay.benchmark_above_200dma}`",
                "",
                "Match counts: "
                + ", ".join(
                    f"`{name}`={count}" for name, count in replay.match_counts.items()
                ),
                "",
            ]
        )
        for warning in replay.warnings:
            lines.append(f"- Warning: {warning}")
        for basket in replay.baskets:
            lines.extend(
                [
                    "",
                    f"### `{basket.template_name}`",
                    "",
                ]
            )
            if not basket.picks:
                lines.append("No matches.")
                continue
            lines.append(
                "| Rank | Ticker | Score | 63d Trail | 5d | 10d | 21d | Notes |"
            )
            lines.append("|---:|---|---:|---:|---:|---:|---:|---|")
            for pick in basket.picks:
                row5 = _forward_row(basket, pick.ticker, 5)
                row10 = _forward_row(basket, pick.ticker, 10)
                row21 = _forward_row(basket, pick.ticker, 21)
                lines.append(
                    "| "
                    f"{pick.rank} | `{pick.ticker}` | {_fmt_num(pick.score)} | "
                    f"{_fmt_pct(pick.trailing_63d_return_pct)} | "
                    f"{_fmt_pct(row5.return_pct if row5 else None)} | "
                    f"{_fmt_pct(row10.return_pct if row10 else None)} | "
                    f"{_fmt_pct(row21.return_pct if row21 else None)} | "
                    f"{(pick.notes or '').replace('|', '/')[:140]} |"
                )
            summary = _summary_by_horizon(basket).get(21)
            if summary:
                lines.append(
                    f"\n21d mean: {_fmt_pct(summary.mean_return_pct)}; "
                    f"Nifty: {_fmt_pct(summary.benchmark_return_pct)}; "
                    f"alpha: {_fmt_pct(summary.mean_excess_vs_benchmark_pct)}."
                )

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Replay every setup template head-to-head on PIT dates.",
    )
    parser.add_argument("--db", type=Path, default=DB_PATH, help="Source DuckDB path.")
    parser.add_argument(
        "--dates",
        nargs="+",
        type=_iso_date,
        default=None,
        help="Replay dates in YYYY-MM-DD form. Defaults to the curated four-date set.",
    )
    parser.add_argument(
        "--horizons",
        nargs="+",
        type=int,
        default=list(DEFAULT_HORIZONS),
        help="Forward-return horizons in trading days.",
    )
    parser.add_argument("--top-n", type=int, default=5, help="Picks per template.")
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=DATA_DIR / "reports",
        help="Directory for Markdown/JSON outputs.",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose logging.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    warnings.filterwarnings("ignore", category=FutureWarning, module=r"app\.signals\.base_rates")
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    source_db = args.db.resolve()
    if not source_db.exists():
        raise FileNotFoundError(f"source DB not found: {source_db}")
    args.report_dir.mkdir(parents=True, exist_ok=True)

    replay_dates = list(args.dates) if args.dates else list(DEFAULT_REPLAY_DATES)
    horizons = tuple(int(horizon) for horizon in args.horizons)
    generated_at = datetime.now(UTC)
    stamp = generated_at.strftime("%Y%m%d-%H%M%S")

    replays: list[TemplateReplay] = []
    source = duckdb.connect(str(source_db), read_only=True)
    try:
        for replay_date in replay_dates:
            LOGGER.warning("running template head-to-head replay for %s", replay_date)
            replays.append(
                run_template_replay(
                    source,
                    source_db,
                    replay_date,
                    top_n=int(args.top_n),
                    horizons=horizons,
                )
            )
    finally:
        source.close()

    summaries = build_template_summaries(replays, horizon=21)
    md_path = args.report_dir / f"template_head_to_head_{stamp}.md"
    json_path = args.report_dir / f"template_head_to_head_{stamp}.json"
    write_markdown(
        md_path,
        replays=replays,
        summaries=summaries,
        generated_at=generated_at,
        top_n=int(args.top_n),
        horizons=horizons,
    )
    json_path.write_text(
        json.dumps(
            _json_safe(
                {
                    "generated_at": generated_at.isoformat(),
                    "replay_dates": [value.isoformat() for value in replay_dates],
                    "top_n": int(args.top_n),
                    "horizons": list(horizons),
                    "summaries": [asdict(summary) for summary in summaries],
                    "replays": [asdict(replay) for replay in replays],
                }
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(md_path)
    print(json_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
