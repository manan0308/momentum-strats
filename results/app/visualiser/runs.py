"""Loading of backtest run directories and benchmark index series.

Input contract for a run directory
----------------------------------
equity_curve.csv  (required)  date,nav                       daily, nav starts at 1.0
trades.csv        (optional)  symbol,strategy,signal_date,entry_date,entry_price,
                              exit_date,exit_price,exit_reason,net_return_pct,net_r
summary.json      (optional)  {strategy, mode, start, end, universe, cost_bps,
                              n_trades, cagr_pct, sharpe, sortino,
                              max_drawdown_pct, calmar, win_rate_pct,
                              profit_factor, exposure_avg}

Benchmarks load from canonical ``data/db/indices.parquet``. A caller-supplied
``indices_dir`` remains a compatibility/test hook for date,OHLCV CSV fixtures.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Mapping, Sequence

import pandas as pd

from metrics import clean_nav_series
from repo_root import find_repo_root

EQUITY_FILENAME: Final[str] = "equity_curve.csv"
TRADES_FILENAME: Final[str] = "trades.csv"
SUMMARY_FILENAME: Final[str] = "summary.json"
CONFIG_FILENAME: Final[str] = "config.json"
GROSS_COLUMN: Final[str] = "nav_gross"

#: Found by searching upward for the repo marker, never by counting levels -
#: a miscounted root here silently points the benchmark loader at a directory
#: that does not exist. See ``repo_root.py``.
REPO_ROOT: Final[Path] = find_repo_root()
BACKTEST_ROOT: Final[Path] = REPO_ROOT / "backtest"
if str(BACKTEST_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKTEST_ROOT))
from data_api import available_indices as canonical_index_names  # noqa: E402
from data_api import load_index_asset  # noqa: E402

DEFAULT_INDICES_DIR: Final[Path] = REPO_ROOT / "data" / "indices"
DEFAULT_BENCHMARKS: Final[tuple[str, ...]] = ("NIFTY500", "NIFTY50")
BENCHMARK_PRICE_COLUMN: Final[str] = "close"


def warn(message: str) -> None:
    """Emit a visible non-fatal warning (never swallow a problem silently)."""
    print(f"[visualiser] WARNING: {message}", file=sys.stderr)


# --------------------------------------------------------------------------- #
# run directories
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class BacktestRun:
    """One backtest run loaded from disk."""

    run_dir: Path
    nav: pd.Series
    trades: pd.DataFrame | None
    summary: dict[str, Any]
    label: str
    nav_gross: pd.Series | None = None
    config: dict[str, Any] = field(default_factory=dict)

    @property
    def has_trades(self) -> bool:
        return self.trades is not None and not self.trades.empty

    @property
    def has_gross(self) -> bool:
        """True when the run carries a gross-of-costs curve to toggle to."""
        return self.nav_gross is not None and len(self.nav_gross) > 1


def load_equity_curve(path: Path) -> pd.Series:
    """Read an `date,nav` equity curve CSV into a cleaned NAV series."""
    return load_equity_curves(path)[0]


def load_equity_curves(path: Path) -> tuple[pd.Series, pd.Series | None]:
    """Read the equity curve, plus the optional `nav_gross` column when present.

    `nav_gross` is the same curve before costs. Older runs have only `nav`, in which
    case the second element is None and the report hides the gross/net toggle.
    """
    if not path.is_file():
        raise FileNotFoundError(f"equity curve not found: {path}")
    frame = pd.read_csv(path)
    missing = {"date", "nav"} - set(frame.columns)
    if missing:
        raise ValueError(
            f"{path}: missing required column(s) {sorted(missing)}; found {sorted(frame.columns)}"
        )
    dates = pd.to_datetime(frame["date"], errors="coerce")
    net = pd.Series(
        pd.to_numeric(frame["nav"], errors="coerce").to_numpy(dtype=float),
        index=dates, name="nav",
    )
    dropped = int(net.isna().sum() + net.index.isna().sum())
    if dropped:
        warn(f"{path.name}: dropping {dropped} row(s) with unparseable date or nav")
    clean_net = clean_nav_series(net, name="nav")

    if GROSS_COLUMN not in frame.columns:
        return clean_net, None
    gross_raw = pd.Series(
        pd.to_numeric(frame[GROSS_COLUMN], errors="coerce").to_numpy(dtype=float),
        index=dates, name="nav_gross",
    )
    try:
        clean_gross = clean_nav_series(gross_raw, name=GROSS_COLUMN)
    except ValueError as exc:
        warn(f"{path.name}: ignoring unusable {GROSS_COLUMN} column ({exc})")
        return clean_net, None
    aligned = clean_gross.reindex(clean_net.index).ffill().dropna()
    if len(aligned) < 2:
        warn(f"{path.name}: {GROSS_COLUMN} does not overlap nav; ignoring it")
        return clean_net, None
    return clean_net, aligned


def load_trades(path: Path) -> pd.DataFrame | None:
    """Read an optional trade log; returns None when the file is absent."""
    if not path.is_file():
        return None
    trades = pd.read_csv(path)
    if trades.empty:
        warn(f"{path.name}: file present but contains no trades")
        return trades
    if "net_return_pct" not in trades.columns:
        raise ValueError(
            f"{path}: trade log lacks 'net_return_pct'; found {sorted(trades.columns)}"
        )
    return trades


def load_summary(path: Path) -> dict[str, Any]:
    """Read an optional summary.json; returns {} (with a warning) when absent."""
    if not path.is_file():
        warn(f"{path.name} not found in {path.parent}; report config block will be empty")
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: not valid JSON ({exc.msg} at line {exc.lineno})") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{path}: expected a JSON object, got {type(payload).__name__}")
    return payload


def run_label(summary: dict[str, Any], run_dir: Path) -> str:
    """Human label for a run: 'STRATEGY (mode)' when available, else the dir name."""
    strategy = str(summary.get("strategy") or "").strip()
    mode = str(summary.get("mode") or "").strip()
    if strategy and mode:
        return f"{strategy} ({mode})"
    if strategy:
        return strategy
    return run_dir.name


def load_config(path: Path) -> dict[str, Any]:
    """Read the run's optional config.json (absent is normal, not an error).

    Only used to fill in run settings the engine records there rather than in
    summary.json, such as the rebalance cadence and the event-mode hold limit.
    """
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        warn(f"{path.name}: not valid JSON ({exc.msg} at line {exc.lineno}); ignoring it")
        return {}
    return payload if isinstance(payload, dict) else {}


def load_run(run_dir: Path | str) -> BacktestRun:
    """Load equity curve, optional trades, summary and config from a run directory."""
    directory = Path(run_dir).expanduser().resolve()
    if not directory.is_dir():
        raise NotADirectoryError(f"run directory not found: {directory}")

    nav, nav_gross = load_equity_curves(directory / EQUITY_FILENAME)
    trades = load_trades(directory / TRADES_FILENAME)
    summary = load_summary(directory / SUMMARY_FILENAME)
    config = load_config(directory / CONFIG_FILENAME)
    return BacktestRun(
        run_dir=directory,
        nav=nav,
        trades=trades,
        summary=summary,
        label=run_label(summary, directory),
        nav_gross=nav_gross,
        config=config,
    )


# --------------------------------------------------------------------------- #
# run settings read out of summary.json / config.json
# --------------------------------------------------------------------------- #

COST_BREAKDOWN_KEYS: Final[tuple[str, ...]] = (
    "brokerage", "stt", "stamp", "exchange_txn", "sebi", "ipft", "dp", "gst", "slippage",
)
_HOLD_KEYS: Final[tuple[str, ...]] = (
    "max_hold_sessions", "max_hold_days", "hold_sessions",
)
_CADENCE_KEYS: Final[tuple[str, ...]] = ("rebalance_mode", "rebalance", "cadence")
_AMOUNT_KEYS: Final[tuple[str, ...]] = ("amount_rs", "amount", "rs", "rupees", "value")


def _lookup(sources: Sequence[Mapping[str, Any]], keys: Sequence[str]) -> Any:
    """First present, non-empty value for any of `keys` across `sources`."""
    for source in sources:
        for key in keys:
            if key in source and source[key] not in (None, ""):
                return source[key]
    return None


def _setting_sources(run: BacktestRun) -> list[Mapping[str, Any]]:
    """summary.json, config.json and config.json's nested per-mode blocks."""
    sources: list[Mapping[str, Any]] = [run.summary, run.config]
    for nested_key in ("event_config", "periodic_config", "run_config"):
        nested = run.config.get(nested_key)
        if isinstance(nested, dict):
            sources.append(nested)
    return sources


def capital(run: BacktestRun, default: float = 1_000_000.0) -> float:
    """Starting capital in rupees; defaults to ten lakh when the run omits it."""
    value = _lookup(_setting_sources(run), ("capital", "starting_capital", "initial_capital"))
    try:
        amount = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return amount if amount > 0 else default


def rebalance_description(run: BacktestRun) -> str | None:
    """Plain-English rebalance rule, e.g. 'Event-driven · max 20-session hold'.

    Prefers an explicit `rebalance_mode`; otherwise derives it from `mode` plus the
    cadence or hold limit the engine records. None when the run says nothing useful.
    """
    sources = _setting_sources(run)
    cadence = _lookup(sources, _CADENCE_KEYS)
    mode = _lookup(sources, ("mode",))
    hold = _lookup(sources, _HOLD_KEYS)

    cadence_text = str(cadence).strip().lower() if cadence else ""
    mode_text = str(mode).strip().lower() if mode else ""
    is_event = "event" in cadence_text or "event" in mode_text

    hold_clause = ""
    if hold is not None:
        try:
            hold_clause = f" · max {int(float(hold))}-session hold"
        except (TypeError, ValueError):
            hold_clause = ""

    if is_event:
        return f"Event-driven{hold_clause}"
    if cadence_text in {"monthly", "weekly", "daily", "quarterly", "fortnightly"}:
        return f"Rebalanced {cadence_text}{hold_clause}"
    if cadence_text:
        return f"{str(cadence).strip()}{hold_clause}"
    if mode_text:
        return f"{str(mode).strip().capitalize()} mode{hold_clause}"
    return None


def _amount(value: Any) -> float | None:
    """Rupee amount from a plain number or a {'amount_rs': ...} style mapping."""
    if isinstance(value, Mapping):
        for key in _AMOUNT_KEYS:
            if key in value:
                return _amount(value[key])
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def cost_breakdown(run: BacktestRun) -> dict[str, float]:
    """Per-head cost amounts in rupees, in the engine's documented order.

    Values are read as **rupee amounts**. Heads the run does not report are omitted;
    an absent or unusable `cost_breakdown` yields {} and the report hides the popup.
    """
    raw = _lookup(_setting_sources(run), ("cost_breakdown",))
    if not isinstance(raw, Mapping):
        return {}
    ordered: dict[str, float] = {}
    for key in COST_BREAKDOWN_KEYS:
        amount = _amount(raw.get(key))
        if amount is not None:
            ordered[key] = amount
    for key, value in raw.items():  # keep heads the contract did not anticipate
        name = str(key)
        if name not in ordered:
            amount = _amount(value)
            if amount is not None:
                ordered[name] = amount
    return ordered


def total_cost_pct(run: BacktestRun) -> float | None:
    """Total costs as a percent of capital, when the run reports it."""
    value = _lookup(_setting_sources(run), ("total_cost_pct",))
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def cost_model(run: BacktestRun) -> str | None:
    """Name of the cost model the engine applied, when recorded."""
    value = _lookup(_setting_sources(run), ("cost_model",))
    return None if value is None else str(value)


# --------------------------------------------------------------------------- #
# benchmarks
# --------------------------------------------------------------------------- #

def available_benchmarks(indices_dir: Path = DEFAULT_INDICES_DIR) -> list[str]:
    """Canonical index names, or CSV fixture names for a custom directory."""
    if Path(indices_dir).resolve() == DEFAULT_INDICES_DIR.resolve():
        return canonical_index_names()
    if not indices_dir.is_dir():
        return []
    return sorted(path.stem for path in indices_dir.glob("*.csv"))


def load_benchmark_close(name: str, indices_dir: Path = DEFAULT_INDICES_DIR) -> pd.Series:
    """Load one index close series by name (e.g. 'NIFTY500')."""
    if Path(indices_dir).resolve() == DEFAULT_INDICES_DIR.resolve():
        try:
            frame = load_index_asset(name, required_price_columns=("close",))
        except KeyError as exc:
            raise FileNotFoundError(str(exc)) from exc
        series = pd.to_numeric(frame["close"], errors="coerce").dropna()
        series.name = name
        return clean_nav_series(series, name=name)
    path = indices_dir / f"{name}.csv"
    if not path.is_file():
        raise FileNotFoundError(
            f"benchmark '{name}' not found at {path}. "
            f"Available: {', '.join(available_benchmarks(indices_dir)) or '(none)'}"
        )
    frame = pd.read_csv(path)
    missing = {"date", BENCHMARK_PRICE_COLUMN} - set(frame.columns)
    if missing:
        raise ValueError(f"{path}: missing column(s) {sorted(missing)}")
    series = pd.Series(
        pd.to_numeric(frame[BENCHMARK_PRICE_COLUMN], errors="coerce").to_numpy(dtype=float),
        index=pd.to_datetime(frame["date"], errors="coerce"),
        name=name,
    )
    return clean_nav_series(series, name=name)


def rebase_to_curve(benchmark: pd.Series, reference: pd.Series) -> pd.Series:
    """Align a benchmark to the reference curve's dates and rebase it to 1.0.

    The benchmark is forward-filled onto the reference index (indices and
    strategies can differ on holidays), clipped to the reference window and
    divided by its first available value. When the benchmark's history starts
    after the reference does, the overlap is used and a warning is emitted.
    """
    start, end = reference.index[0], reference.index[-1]
    combined_index = benchmark.index.union(reference.index)
    aligned = benchmark.reindex(combined_index).ffill().reindex(reference.index)
    aligned = aligned.loc[start:end].dropna()

    if aligned.empty:
        raise ValueError(
            f"benchmark '{benchmark.name}' has no data overlapping "
            f"{start.date()}..{end.date()} (its history is "
            f"{benchmark.index[0].date()}..{benchmark.index[-1].date()})"
        )
    if aligned.index[0] > start:
        warn(
            f"benchmark '{benchmark.name}' starts {aligned.index[0].date()}, after the "
            f"strategy start {start.date()}; it is rebased to 1.0 at its own first date, "
            "so its curve is not directly comparable over the missing window"
        )
    last_real = benchmark.index[-1]
    if last_real < end:
        warn(
            f"benchmark '{benchmark.name}' ends {last_real.date()}, before the strategy "
            f"end {end.date()}; its curve stops there instead of being flat-filled"
        )
        aligned = aligned.loc[:last_real]
    rebased = aligned / float(aligned.iloc[0])
    rebased.name = str(benchmark.name)
    return rebased


def load_benchmarks(
    names: Sequence[str],
    reference: pd.Series,
    indices_dir: Path = DEFAULT_INDICES_DIR,
) -> dict[str, pd.Series]:
    """Load and rebase several benchmarks; unavailable ones warn and are skipped."""
    loaded: dict[str, pd.Series] = {}
    for raw_name in names:
        name = raw_name.strip()
        if not name:
            continue
        try:
            close = load_benchmark_close(name, indices_dir)
            loaded[name] = rebase_to_curve(close, reference)
        except (FileNotFoundError, KeyError, ValueError) as exc:
            warn(f"skipping benchmark '{name}': {exc}")
    return loaded


def parse_benchmark_arg(value: str | None) -> list[str]:
    """Split a comma-separated --benchmarks argument; None means the default set."""
    if value is None:
        return list(DEFAULT_BENCHMARKS)
    if value.strip().lower() in {"", "none"}:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]
