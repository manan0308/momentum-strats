#!/usr/bin/env python3
"""Test suite for the backtest visualiser. Run with plain python3:

    python3 visualiser/tests/test_visualiser.py

No pytest required. Exit code 0 means every check passed.

Covers: hand-computed CAGR / max drawdown on a crafted deterministic curve,
monthly-table chaining, trade statistics, input validation, the plot_report CLI
end to end on a synthetic run, compare_runs end to end, and a real-data smoke
run built from data/indices/NIFTY_ALPHA50.csv.
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any, Callable, Final

import numpy as np
import pandas as pd

VISUALISER_DIR: Final[Path] = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(VISUALISER_DIR))

from repo_root import find_repo_root  # noqa: E402

#: Found by searching upward for the repo marker, never by counting levels.
REPO_ROOT: Final[Path] = find_repo_root()
INDICES_DIR: Final[Path] = REPO_ROOT / "data" / "indices"

import metrics as mx  # noqa: E402
import runs as run_io  # noqa: E402
from compare_runs import compare  # noqa: E402
from make_demo import DEMO_BENCHMARKS, build_demo  # noqa: E402
from plot_report import generate_report  # noqa: E402

TOLERANCE: Final[float] = 1e-9
WORKSPACE: Path = Path(tempfile.mkdtemp(prefix="visualiser_tests_"))

# Crafted curve anchors: 1.00 -> 1.25 -> 0.75 -> 2.00 over exactly 730 calendar days.
# CAGR   = 2.0 ** (365.25 / 730) - 1 = 0.4145493070645705
# Max DD = 1 - 0.75 / 1.25           = 0.40 exactly, peak 2020-07-01, trough 2021-01-01
EXPECTED_CAGR: Final[float] = 0.4145493070645705
EXPECTED_MAX_DD: Final[float] = 0.40


# --------------------------------------------------------------------------- #
# assertion helpers
# --------------------------------------------------------------------------- #

def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def check_close(actual: float, expected: float, message: str, tol: float = TOLERANCE) -> None:
    if not (math.isfinite(actual) and abs(actual - expected) <= tol):
        raise AssertionError(f"{message}: expected {expected!r}, got {actual!r} (tol {tol})")


def check_raises(exc_types: tuple[type[BaseException], ...], func: Callable[[], Any],
                 message: str) -> None:
    try:
        func()
    except exc_types:
        return
    except BaseException as exc:  # noqa: BLE001 - surfaced as a test failure, not swallowed
        raise AssertionError(
            f"{message}: raised {type(exc).__name__} instead of {exc_types}"
        ) from exc
    raise AssertionError(f"{message}: no exception raised")


# --------------------------------------------------------------------------- #
# fixtures
# --------------------------------------------------------------------------- #

def crafted_nav() -> pd.Series:
    """Deterministic daily curve with exactly known CAGR and max drawdown."""
    anchors: list[tuple[str, float]] = [
        ("2020-01-01", 1.00),
        ("2020-07-01", 1.25),
        ("2021-01-01", 0.75),
        ("2021-12-31", 2.00),
    ]
    pieces: list[pd.Series] = []
    for (start_date, start_value), (end_date, end_value) in zip(anchors, anchors[1:]):
        dates = pd.date_range(start_date, end_date, freq="D")
        log_path = np.linspace(math.log(start_value), math.log(end_value), len(dates))
        segment = pd.Series(np.exp(log_path), index=dates)
        segment.iloc[0] = start_value
        segment.iloc[-1] = end_value
        pieces.append(segment)
    nav = pd.concat(pieces)
    nav = nav[~nav.index.duplicated(keep="first")].sort_index()
    for date_text, value in anchors:  # exact anchors defeat interpolation round-off
        nav.loc[pd.Timestamp(date_text)] = value
    nav.name = "nav"
    return nav


def random_walk_nav(seed: int = 42, n_days: int = 1600,
                    start: str = "2018-01-01") -> pd.Series:
    """Reproducible business-day random walk starting at 1.0."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, periods=n_days)
    daily = rng.normal(loc=0.00055, scale=0.0115, size=n_days)
    daily[0] = 0.0
    nav = pd.Series(np.cumprod(1.0 + daily), index=dates, name="nav")
    return nav


def synthetic_trades(nav: pd.Series, seed: int = 7, n_trades: int = 45) -> pd.DataFrame:
    """Small trade log consistent in spirit (not arithmetically) with the curve."""
    rng = np.random.default_rng(seed)
    entry_positions = np.sort(rng.choice(len(nav) - 25, size=n_trades, replace=False))
    rows: list[dict[str, Any]] = []
    for position in entry_positions:
        hold = int(rng.integers(5, 24))
        entry_date = nav.index[position]
        exit_date = nav.index[min(position + hold, len(nav) - 1)]
        entry_price = 100.0 + float(rng.normal(0, 12))
        gross = float(rng.normal(1.6, 7.5))
        exit_price = entry_price * (1.0 + gross / 100.0)
        rows.append(
            {
                "symbol": f"SYM{position % 17:02d}",
                "strategy": "SYNTH",
                "signal_date": (entry_date - pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
                "entry_date": entry_date.strftime("%Y-%m-%d"),
                "entry_price": round(entry_price, 2),
                "exit_date": exit_date.strftime("%Y-%m-%d"),
                "exit_price": round(exit_price, 2),
                "exit_reason": "stop" if gross < 0 else "target",
                "net_return_pct": round(gross, 4),
                "net_r": round(gross / 4.0, 4),
            }
        )
    return pd.DataFrame(rows)


def write_run_dir(run_dir: Path, nav: pd.Series, trades: pd.DataFrame | None,
                  summary: dict[str, Any] | None) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    frame = nav.rename("nav").to_frame()
    frame.index.name = "date"
    frame.to_csv(run_dir / "equity_curve.csv", date_format="%Y-%m-%d", float_format="%.10f")
    if trades is not None:
        trades.to_csv(run_dir / "trades.csv", index=False)
    if summary is not None:
        (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return run_dir


def default_summary(nav: pd.Series, name: str, n_trades: int) -> dict[str, Any]:
    curve = mx.curve_metrics(nav, name)
    return {
        "strategy": name,
        "mode": "test",
        "start": curve.start,
        "end": curve.end,
        "universe": "SYNTHETIC",
        "cost_bps": 25.0,
        "n_trades": n_trades,
        "cagr_pct": curve.cagr_pct,
        "sharpe": curve.sharpe,
        "sortino": curve.sortino,
        "max_drawdown_pct": curve.max_drawdown_pct,
        "calmar": curve.calmar,
        "win_rate_pct": 55.0,
        "profit_factor": 1.4,
        "exposure_avg": 0.82,
    }


# --------------------------------------------------------------------------- #
# metric tests
# --------------------------------------------------------------------------- #

def test_cagr_matches_hand_computation() -> None:
    nav = crafted_nav()
    check(str(nav.index[0].date()) == "2020-01-01", "crafted curve must start 2020-01-01")
    check(str(nav.index[-1].date()) == "2021-12-31", "crafted curve must end 2021-12-31")
    check_close(float(nav.iloc[-1]), 2.0, "crafted curve must end at exactly 2.0")
    check_close(mx.cagr(nav), EXPECTED_CAGR, "cagr")
    check_close(mx.total_return(nav), 1.0, "total_return")
    check_close(mx.span_years(nav), 730.0 / 365.25, "span_years")
    # 1e-6 is the contractual tolerance; the assertions above hold to 1e-9.
    check(abs(mx.cagr(nav) - EXPECTED_CAGR) < 1e-6, "cagr must match to 1e-6")


def test_max_drawdown_matches_hand_computation() -> None:
    nav = crafted_nav()
    info = mx.max_drawdown(nav)
    check_close(info.max_drawdown, EXPECTED_MAX_DD, "max_drawdown")
    check(abs(info.max_drawdown - EXPECTED_MAX_DD) < 1e-6, "max drawdown must match to 1e-6")
    check(str(info.peak_date.date()) == "2020-07-01", f"peak date was {info.peak_date}")
    check(str(info.trough_date.date()) == "2021-01-01", f"trough date was {info.trough_date}")
    check(info.recovery_date is not None, "crafted curve does recover above its old peak")
    check(info.recovery_date > info.trough_date, "recovery must follow the trough")
    check_close(info.drawdown_days, 184.0, "peak-to-trough calendar days")
    series = mx.drawdown_series(nav)
    check_close(float(series.min()), -EXPECTED_MAX_DD, "drawdown series minimum")
    check(float(series.max()) <= TOLERANCE, "drawdown series must never be positive")
    check_close(mx.calmar_ratio(nav), EXPECTED_CAGR / EXPECTED_MAX_DD, "calmar")


def test_monotonic_curve_has_zero_drawdown() -> None:
    dates = pd.date_range("2021-01-01", periods=300, freq="D")
    nav = pd.Series(np.linspace(1.0, 1.6, len(dates)), index=dates, name="nav")
    info = mx.max_drawdown(nav)
    check_close(info.max_drawdown, 0.0, "monotonic curve max drawdown")
    check(math.isnan(mx.calmar_ratio(nav)), "calmar is undefined with a zero drawdown")
    check(math.isnan(mx.sortino_ratio(mx.daily_returns(nav))),
          "sortino is undefined when nothing falls below target")


def test_monthly_table_chains_to_total_return() -> None:
    nav = random_walk_nav()
    monthly = mx.monthly_returns(nav)
    chained = float(np.prod(1.0 + monthly.to_numpy(dtype=float)) - 1.0)
    check_close(chained, mx.total_return(nav), "monthly returns must chain to total return",
                tol=1e-10)

    table = mx.monthly_return_table(nav)
    check(list(table.columns) == list(mx.MONTH_LABELS) + [mx.YEAR_TOTAL_LABEL],
          f"unexpected monthly table columns: {list(table.columns)}")
    check(table.index.is_monotonic_increasing, "monthly table years must be sorted")
    for year, row in table.iterrows():
        months = row[list(mx.MONTH_LABELS)].dropna().to_numpy(dtype=float)
        check_close(float(np.prod(1.0 + months) - 1.0), float(row[mx.YEAR_TOTAL_LABEL]),
                    f"{year} yearly total must chain its months", tol=1e-10)
    stats = mx.monthly_hit_stats(nav)
    check(stats["n_months"] == len(monthly), "month count mismatch")
    check(0.0 <= stats["positive_months_pct"] <= 100.0, "positive month share out of range")


def test_volatility_sharpe_and_rolling_return() -> None:
    dates = pd.bdate_range("2020-01-01", periods=504)
    nav = pd.Series(np.cumprod(np.full(len(dates), 1.001)), index=dates, name="nav")
    returns = mx.daily_returns(nav)
    check(abs(float(returns.mean()) - 0.001) < 1e-12, "constant-return series mean")
    check(math.isnan(mx.sharpe_ratio(returns)),
          "sharpe must be NaN for a zero-volatility series")
    check(mx.annualized_volatility(returns) < 1e-12, "constant returns have ~zero vol")

    rolling = mx.rolling_return(nav, 63)
    check(rolling.iloc[:63].isna().all(), "the first window of a rolling return is NaN")
    check_close(float(rolling.iloc[63]), 1.001 ** 63 - 1.0, "rolling 63d return", tol=1e-12)
    check_raises((ValueError,), lambda: mx.rolling_return(nav, 0), "window 0 must raise")

    noisy = random_walk_nav(seed=11)
    noisy_returns = mx.daily_returns(noisy)
    vol = mx.annualized_volatility(noisy_returns)
    check(0.05 < vol < 0.60, f"random-walk annualised vol looks wrong: {vol}")
    check_close(vol, float(noisy_returns.std(ddof=1)) * math.sqrt(252),
                "vol must equal std * sqrt(252)")
    check_close(mx.sharpe_ratio(noisy_returns),
                float(noisy_returns.mean()) / float(noisy_returns.std(ddof=1)) * math.sqrt(252),
                "sharpe must equal mean/std * sqrt(252)")


def test_trade_stats_hand_computed() -> None:
    returns = [10.0, -5.0, 20.0, -10.0, 5.0]
    trades = pd.DataFrame(
        {
            "symbol": list("ABCDE"),
            "entry_date": pd.date_range("2021-01-04", periods=5, freq="10D").strftime("%Y-%m-%d"),
            "exit_date": pd.date_range("2021-01-14", periods=5, freq="10D").strftime("%Y-%m-%d"),
            "exit_reason": ["target", "stop", "target", "stop", "target"],
            "net_return_pct": returns,
            "net_r": [2.0, -1.0, 4.0, -2.0, 1.0],
        }
    )
    stats = mx.trade_stats(trades)
    check(stats.n_trades == 5, "trade count")
    check(stats.n_wins == 3 and stats.n_losses == 2, "win/loss split")
    check_close(stats.win_rate_pct, 60.0, "win rate")
    check_close(stats.profit_factor, 35.0 / 15.0, "profit factor = 35/15")
    check_close(stats.avg_return_pct, 4.0, "average trade")
    check_close(stats.avg_win_pct, 35.0 / 3.0, "average win")
    check_close(stats.avg_loss_pct, -7.5, "average loss")
    check_close(stats.best_trade_pct, 20.0, "best trade")
    check_close(stats.worst_trade_pct, -10.0, "worst trade")
    check_close(stats.avg_r, 0.8, "average R")
    check_close(stats.total_r, 4.0, "total R")
    check_close(stats.avg_holding_days, 10.0, "average holding days")
    check(stats.exit_reasons == {"target": 3, "stop": 2}, f"exit reasons: {stats.exit_reasons}")

    no_losses = pd.DataFrame({"net_return_pct": [1.0, 2.0]})
    check(math.isinf(mx.trade_stats(no_losses).profit_factor),
          "profit factor is infinite without losses")
    check_raises((ValueError,), lambda: mx.trade_stats(pd.DataFrame({"pnl": [1.0]})),
                 "missing net_return_pct must raise")


def test_input_validation() -> None:
    dates = pd.date_range("2022-01-01", periods=4, freq="D")
    check_raises(
        (ValueError,),
        lambda: mx.clean_nav_series(pd.Series([1.0, 1.1, 0.0, -0.5], index=dates)),
        "non-positive NAV must raise",
    )
    check_raises(
        (ValueError,),
        lambda: mx.clean_nav_series(pd.Series([np.nan, np.nan], index=dates[:2])),
        "all-NaN NAV must raise",
    )
    check_raises((TypeError,), lambda: mx.clean_nav_series([1.0, 2.0]),  # type: ignore[arg-type]
                 "a list is not a NAV series")

    messy = pd.Series(
        [1.0, np.nan, 1.2, 1.1],
        index=pd.to_datetime(["2022-01-03", "2022-01-04", "2022-01-02", "2022-01-02"]),
    )
    cleaned = mx.clean_nav_series(messy)
    check(len(cleaned) == 2, f"NaN drop + de-dup should leave 2 rows, got {len(cleaned)}")
    check(cleaned.index.is_monotonic_increasing, "cleaned index must be sorted")
    check_close(float(cleaned.iloc[0]), 1.1, "last duplicate wins")

    single = mx.clean_nav_series(pd.Series([1.0], index=dates[:1]))
    check(math.isnan(mx.cagr(single)), "a one-point curve has no CAGR")
    check_close(mx.max_drawdown(single).max_drawdown, 0.0, "a one-point curve has no drawdown")
    check(mx.monthly_return_table(single).empty, "a one-point curve has no monthly table")

    bad_dir = WORKSPACE / "not_a_run"
    bad_dir.mkdir(parents=True, exist_ok=True)
    check_raises((FileNotFoundError,), lambda: run_io.load_run(bad_dir),
                 "a run dir without equity_curve.csv must raise")
    (bad_dir / "equity_curve.csv").write_text("date,value\n2020-01-01,1.0\n", encoding="utf-8")
    check_raises((ValueError,), lambda: run_io.load_run(bad_dir),
                 "equity_curve.csv without a nav column must raise")
    check_raises((NotADirectoryError,), lambda: run_io.load_run(WORKSPACE / "missing"),
                 "a missing run dir must raise")


def test_json_safe_is_strict() -> None:
    payload = mx.json_safe(
        {
            "nan": float("nan"),
            "inf": float("inf"),
            "np_int": np.int64(3),
            "np_float": np.float64(1.5),
            "ts": pd.Timestamp("2024-03-01"),
            "nested": [float("nan"), {"a": np.float32(2.0)}],
        }
    )
    text = json.dumps(payload)
    check("NaN" not in text and "Infinity" not in text, f"non-strict JSON emitted: {text}")
    json.loads(text, parse_constant=lambda name: (_ for _ in ()).throw(
        AssertionError(f"non-strict JSON constant {name}")))
    check(payload["nan"] is None and payload["inf"] is None, "NaN/inf must become null")
    check(payload["ts"] == "2024-03-01", "timestamps must serialise as ISO dates")


# --------------------------------------------------------------------------- #
# benchmark tests (real index data)
# --------------------------------------------------------------------------- #

def test_benchmark_loading_and_rebasing() -> None:
    if not INDICES_DIR.is_dir():
        raise AssertionError(f"benchmark directory missing: {INDICES_DIR}")
    names = run_io.available_benchmarks(INDICES_DIR)
    check("NIFTY500" in names and "NIFTY50" in names, f"expected indices in {names}")

    close = run_io.load_benchmark_close("NIFTY500", INDICES_DIR)
    check(len(close) > 3000, f"NIFTY500 should have >3000 rows, got {len(close)}")
    check(close.index.is_monotonic_increasing, "index dates must be sorted")

    reference = random_walk_nav(n_days=1000, start="2019-01-01")
    rebased = run_io.load_benchmarks(["NIFTY500", "NIFTY50"], reference, INDICES_DIR)
    check(set(rebased) == {"NIFTY500", "NIFTY50"}, f"loaded {set(rebased)}")
    for name, series in rebased.items():
        check_close(float(series.iloc[0]), 1.0, f"{name} must be rebased to 1.0")
        check(series.index[0] >= reference.index[0], f"{name} starts before the strategy")
        check(series.index[-1] <= reference.index[-1], f"{name} ends after the strategy")
        check(series.index.isin(reference.index).all(),
              f"{name} must be aligned onto the strategy's dates")

    missing = run_io.load_benchmarks(["NOT_AN_INDEX"], reference, INDICES_DIR)
    check(missing == {}, "an unknown benchmark is skipped with a warning, not a crash")
    check_raises((FileNotFoundError,),
                 lambda: run_io.load_benchmark_close("NOT_AN_INDEX", INDICES_DIR),
                 "loading an unknown index directly must raise")

    # A benchmark whose real history starts after the strategy still rebases on
    # the overlap. NIFTY_ALPHA50 now has an official 2003 backcast, so use the
    # canonical panel's genuine Nov-1994 -> Jan-1995 NIFTY500 boundary.
    early = random_walk_nav(n_days=2600, start="1994-01-03")
    late = run_io.load_benchmarks(["NIFTY500"], early, INDICES_DIR)
    check("NIFTY500" in late, "partial-coverage benchmark should still load")
    check_close(float(late["NIFTY500"].iloc[0]), 1.0, "partial benchmark rebase")
    check(late["NIFTY500"].index[0] > early.index[0],
          "partial benchmark must start after the strategy")


# --------------------------------------------------------------------------- #
# end-to-end tests
# --------------------------------------------------------------------------- #

REQUIRED_REPORT_FILES: Final[dict[str, int]] = {
    "equity_vs_benchmarks.png": 20_000,
    "equity_vs_benchmarks_unit.png": 20_000,
    "drawdown.png": 20_000,
    "monthly_heatmap.png": 20_000,
    "rolling.png": 20_000,
    "report.html": 100_000,
    "metrics.json": 1_000,
}

# Both equity views (rupee + unit) plus drawdown and rolling are embedded; the
# monthly grid is a native HTML table, so monthly_heatmap.png stays standalone.
EMBEDDED_CHART_COUNT: Final[int] = 4


def assert_report_outputs(out_dir: Path) -> dict[str, Any]:
    for filename, min_size in REQUIRED_REPORT_FILES.items():
        path = out_dir / filename
        check(path.is_file(), f"missing output: {path}")
        size = path.stat().st_size
        check(size >= min_size, f"{filename} is only {size} bytes (expected >= {min_size})")

    html_text = (out_dir / "report.html").read_text(encoding="utf-8")
    for needle in ("Metric", "CAGR", "Sharpe", "Sortino", "max drawdown", "Calmar",
                   "Monthly P&amp;L", "Overview"):
        check(needle in html_text, f"report.html is missing '{needle}'")

    # one integrated page: hero, sticky nav to every section, stat tiles
    for anchor in ("overview", "equity", "drawdown", "monthly", "trades"):
        check(f'id="{anchor}"' in html_text, f"report.html has no #{anchor} section")
        check(f'href="#{anchor}"' in html_text, f"nav is missing a link to #{anchor}")
    check('class="navbar"' in html_text, "report.html has no sticky nav bar")
    check('class="tiles"' in html_text, "report.html has no key-stat tiles")
    check('class="hero"' in html_text, "report.html has no page header")

    # the metrics comparison and the monthly heatmap must be native tables
    check('<table class="heat">' in html_text, "the monthly heatmap must be a native table")
    check("tabular-nums" in html_text, "metric tables must use tabular numerals")
    check("-apple-system" in html_text, "the page must use the system UI font stack")
    check("ui-monospace" in html_text, "the page must use the system mono font stack")

    check(html_text.count("data:image/png;base64,") == EMBEDDED_CHART_COUNT,
          f"expected {EMBEDDED_CHART_COUNT} inlined charts, "
          f"found {html_text.count('data:image/png;base64,')}")
    check("http://" not in html_text and "https://" not in html_text,
          "report.html must not reference external resources")
    check('id="config"' not in html_text, "the config section must not be rendered")
    check("data-scale-view" in html_text or "scale-toggle" in html_text or
          "Growth of ₹1" in html_text, "the rupee/unit view toggle is missing")
    check("@import" not in html_text and "<link" not in html_text,
          "report.html must not pull in external stylesheets or fonts")
    check(html_text.rstrip().endswith("</html>"), "report.html must be a complete document")

    metrics_text = (out_dir / "metrics.json").read_text(encoding="utf-8")
    check("NaN" not in metrics_text and "Infinity" not in metrics_text,
          "metrics.json must be strict JSON")
    return json.loads(metrics_text)


def test_plot_report_cli_end_to_end() -> None:
    nav = random_walk_nav()
    trades = synthetic_trades(nav)
    run_dir = write_run_dir(WORKSPACE / "synthetic_run", nav, trades,
                            default_summary(nav, "SYNTH_MOMENTUM", len(trades)))
    out_dir = run_dir / "report"

    command = [
        sys.executable, str(VISUALISER_DIR / "plot_report.py"), str(run_dir),
        "--benchmarks", "NIFTY500,NIFTY50", "--out", str(out_dir),
    ]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=300)
    check(completed.returncode == 0,
          f"plot_report.py exited {completed.returncode}\nSTDOUT:\n{completed.stdout}\n"
          f"STDERR:\n{completed.stderr}")

    payload = assert_report_outputs(out_dir)
    check(payload["label"] == "SYNTH_MOMENTUM (test)", f"label was {payload['label']}")
    check(set(payload["benchmarks"]) == {"NIFTY500", "NIFTY50"},
          f"benchmarks in metrics.json: {set(payload['benchmarks'])}")
    check(payload["trade_stats"] is not None, "trade stats must be present when trades.csv exists")
    check(payload["trade_stats"]["n_trades"] == len(trades), "trade count mismatch")
    check(payload["summary_json"]["universe"] == "SYNTHETIC", "summary.json must be echoed")

    # The CLI reads the CSV, so agreement is limited by the file's decimal precision.
    direct = mx.curve_metrics(nav, "SYNTH_MOMENTUM (test)")
    check_close(payload["strategy"]["cagr_pct"], direct.cagr_pct, "CLI CAGR vs library CAGR",
                tol=1e-6)
    check_close(payload["strategy"]["max_drawdown_pct"], -abs(direct.max_drawdown_pct),
                "CLI max DD vs library max DD", tol=1e-6)

    html_text = (out_dir / "report.html").read_text(encoding="utf-8")
    for needle in ("Profit factor", "Exit reason", "Expectancy per trade",
                   "Why positions were closed"):
        check(needle in html_text, f"the trade section is missing '{needle}'")


def test_report_without_trades_or_summary() -> None:
    nav = random_walk_nav(seed=99, n_days=400, start="2022-01-03")
    run_dir = write_run_dir(WORKSPACE / "bare_run", nav, None, None)
    written = generate_report(run_dir, ["NIFTY500"], run_dir / "report",
                             indices_dir=INDICES_DIR)
    check(len(written) == 7, f"expected 7 artefacts, got {sorted(written)}")
    payload = assert_report_outputs(run_dir / "report")
    check(payload["trade_stats"] is None, "trade stats must be null without trades.csv")
    check(payload["summary_json"] == {}, "summary block must be empty without summary.json")
    check(payload["label"] == "bare_run",
          f"label should fall back to the dir name, got {payload['label']}")
    html_text = (run_dir / "report" / "report.html").read_text(encoding="utf-8")
    check("trade-level statistics are unavailable" in html_text,
          "the report must say why trade stats are missing")
    check("no trades.csv" in html_text, "the win-rate tile must explain the missing value")


def test_report_with_no_benchmarks() -> None:
    nav = crafted_nav()
    run_dir = write_run_dir(WORKSPACE / "no_bench_run", nav, None,
                            default_summary(nav, "CRAFTED", 0))
    out_dir = WORKSPACE / "no_bench_report"
    generate_report(run_dir, [], out_dir, indices_dir=INDICES_DIR)
    payload = assert_report_outputs(out_dir)
    check(payload["benchmarks"] == {}, "no benchmarks were requested")
    check_close(payload["strategy"]["cagr_pct"], EXPECTED_CAGR * 100.0,
                "crafted CAGR must survive the CSV round trip", tol=1e-6)
    check_close(payload["strategy"]["max_drawdown_pct"], -abs(EXPECTED_MAX_DD) * 100.0,
                "crafted max DD must survive the CSV round trip", tol=1e-6)


def test_compare_runs_end_to_end() -> None:
    first_nav = random_walk_nav(seed=1, n_days=1200, start="2019-01-01")
    second_nav = random_walk_nav(seed=2, n_days=1000, start="2019-06-03")
    first = write_run_dir(WORKSPACE / "cmp_a", first_nav, synthetic_trades(first_nav, seed=3),
                          default_summary(first_nav, "RUN_A", 45))
    second = write_run_dir(WORKSPACE / "cmp_b", second_nav, None,
                           default_summary(second_nav, "RUN_B", 0))
    out_dir = WORKSPACE / "comparison"

    command = [
        sys.executable, str(VISUALISER_DIR / "compare_runs.py"), str(first), str(second),
        "--out", str(out_dir), "--benchmarks", "NIFTY500",
    ]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=300)
    check(completed.returncode == 0,
          f"compare_runs.py exited {completed.returncode}\nSTDOUT:\n{completed.stdout}\n"
          f"STDERR:\n{completed.stderr}")

    for filename, min_size in (("comparison_equity.png", 20_000),
                               ("comparison_drawdown.png", 20_000),
                               ("comparison.html", 50_000),
                               ("comparison_metrics.json", 500)):
        path = out_dir / filename
        check(path.is_file(), f"missing comparison output: {path}")
        check(path.stat().st_size >= min_size,
              f"{filename} is only {path.stat().st_size} bytes")

    html_text = (out_dir / "comparison.html").read_text(encoding="utf-8")
    for needle in ("RUN_A (test)", "RUN_B (test)", "NIFTY500", "Common window",
                   "Profit factor", "Best CAGR"):
        check(needle in html_text, f"comparison.html is missing '{needle}'")
    for anchor in ("overview", "equity", "drawdown", "sources"):
        check(f'id="{anchor}"' in html_text and f'href="#{anchor}"' in html_text,
              f"comparison.html is missing the #{anchor} section or its nav link")
    check('class="navbar"' in html_text and 'class="tiles"' in html_text,
          "comparison.html must use the same nav + tile shell as the report")
    check("http://" not in html_text and "https://" not in html_text,
          "comparison.html must not reference external resources")
    check(html_text.count("data:image/png;base64,") == 2,
          "the comparison should inline exactly two charts")

    payload = json.loads((out_dir / "comparison_metrics.json").read_text(encoding="utf-8"))
    check(payload["common_window"]["start"] == "2019-06-03",
          f"common window start was {payload['common_window']['start']}")
    check("RUN_A (test)" in payload["truncated_runs"],
          "the longer run must be flagged as truncated")
    check(set(payload["metrics"]) == {"RUN_A (test)", "RUN_B (test)", "[bm] NIFTY500"},
          f"metrics keys: {set(payload['metrics'])}")
    for label in ("RUN_A (test)", "RUN_B (test)"):
        check(payload["metrics"][label]["start"] == "2019-06-03",
              f"{label} must be clipped to the common window, "
              f"got {payload['metrics'][label]['start']}")

    check_raises((ValueError,), lambda: compare([first], out_dir), "one run cannot be compared")
    disjoint = write_run_dir(
        WORKSPACE / "cmp_c", random_walk_nav(seed=4, n_days=100, start="2030-01-01"), None, None
    )
    check_raises((ValueError,), lambda: compare([first, disjoint], WORKSPACE / "cmp_fail"),
                 "runs with no overlap must raise")


def test_demo_run_on_real_index_data() -> None:
    """Real-data smoke run isolated under the suite's temporary workspace."""
    demo_index = "NIFTY_ALPHA50"
    run_dir = build_demo(demo_index, out_dir=WORKSPACE / "real_demo",
                         indices_dir=INDICES_DIR)
    for filename in ("equity_curve.csv", "trades.csv", "summary.json"):
        check((run_dir / filename).is_file(), f"demo is missing {filename}")

    run = run_io.load_run(run_dir)
    close = run_io.load_benchmark_close(demo_index, INDICES_DIR)
    check(len(run.nav) == len(close), "demo curve must cover every index observation")
    check_close(float(run.nav.iloc[0]), 1.0, "demo NAV starts at 1.0", tol=1e-8)
    check_close(float(run.nav.iloc[-1]), float(close.iloc[-1] / close.iloc[0]),
                "demo NAV must track the index", tol=1e-6)

    stats = mx.trade_stats(run.trades)
    chained = float(np.prod(1.0 + run.trades["net_return_pct"].to_numpy(dtype=float) / 100.0))
    check_close(chained, float(run.nav.loc[pd.Timestamp(run.trades["exit_date"].iloc[-1])]),
                "chained monthly holds must reproduce the demo NAV", tol=1e-6)
    check(stats.n_trades > 30, f"demo should have >30 monthly trades, got {stats.n_trades}")

    benchmarks = [name for name in DEMO_BENCHMARKS if name != demo_index]
    written = generate_report(run_dir, benchmarks, run_dir / "report",
                              indices_dir=INDICES_DIR)
    check(len(written) == 7, f"demo report produced {sorted(written)}")
    payload = assert_report_outputs(run_dir / "report")
    check(set(payload["benchmarks"]) == set(benchmarks),
          f"demo report should carry {benchmarks}, has {sorted(payload['benchmarks'])}")
    check(payload["strategy"]["n_observations"] == len(close), "demo observation count")
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    check_close(payload["strategy"]["cagr_pct"], float(summary["cagr_pct"]),
                "summary.json CAGR must agree with the report", tol=1e-3)
    print(
        f"    demo: {payload['strategy']['start']} -> {payload['strategy']['end']}, "
        f"CAGR {payload['strategy']['cagr_pct']:.2f}%, "
        f"Sharpe {payload['strategy']['sharpe']:.2f}, "
        f"maxDD {payload['strategy']['max_drawdown_pct']:.2f}%, "
        f"{payload['trade_stats']['n_trades']} trades"
    )


# --------------------------------------------------------------------------- #
# runner
# --------------------------------------------------------------------------- #

TESTS: Final[tuple[Callable[[], None], ...]] = (
    test_cagr_matches_hand_computation,
    test_max_drawdown_matches_hand_computation,
    test_monotonic_curve_has_zero_drawdown,
    test_monthly_table_chains_to_total_return,
    test_volatility_sharpe_and_rolling_return,
    test_trade_stats_hand_computed,
    test_input_validation,
    test_json_safe_is_strict,
    test_benchmark_loading_and_rebasing,
    test_plot_report_cli_end_to_end,
    test_report_without_trades_or_summary,
    test_report_with_no_benchmarks,
    test_compare_runs_end_to_end,
    test_demo_run_on_real_index_data,
)


def main() -> int:
    print(f"visualiser tests — workspace {WORKSPACE}")
    failures: list[tuple[str, str]] = []
    for index, test in enumerate(TESTS, start=1):
        name = test.__name__
        try:
            test()
        except Exception:  # noqa: BLE001 - the runner reports, it does not hide
            failures.append((name, traceback.format_exc()))
            print(f"[{index:2d}/{len(TESTS)}] FAIL  {name}")
        else:
            print(f"[{index:2d}/{len(TESTS)}] pass  {name}")

    print("-" * 72)
    if failures:
        for name, trace in failures:
            print(f"\n=== {name} ===\n{trace}")
        print(f"{len(failures)} of {len(TESTS)} tests FAILED. Artefacts kept at {WORKSPACE}")
        return 1
    shutil.rmtree(WORKSPACE, ignore_errors=True)
    print(f"all {len(TESTS)} tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
