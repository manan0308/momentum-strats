"""Equity breadth from the PIT Nifty 500: share of members trading above their 200DMA.

This is the one feature that cannot be built from the four asset curves alone,
and it is the reason this module touches the price lake at all. Breadth is
computed on the *point-in-time* membership panel -- a name counts on date ``t``
only if it was actually in the index on ``t`` -- so a stock that was added in
2023 contributes nothing to 2019's reading and a delisted name contributes
right up to its exit. Using today's index would leak the survivors.

Both the 200-day average and the membership test end at ``t``, so the series at
``t`` is knowable at the close of ``t``.

Two data-plumbing details that are easy to get wrong and both bite hard:

* The raw per-symbol panel is a *union* of calendars, so a symbol is NaN on any
  date it did not print while some other symbol did. A 200-row rolling mean
  demanding 200 non-NaN values then returns NaN for almost every name. Prices
  are therefore reindexed onto one trading calendar and forward-filled with a
  short limit. The fill starts at each symbol's first print -- knowable at the
  time -- and expires after ``FFILL_LIMIT`` sessions, which is what retires a
  delisted name. Masking by each symbol's *last* valid session would be the
  obvious alternative and is not causal: on date ``t`` you cannot know a name
  will never print again.
* **Canonical adjusted prices.** The default price source is
  ``data/db/all_market_adjusted.parquet``, loaded through the entity-aware
  canonical loader.  Official point-in-time Nifty 500 membership remains a
  separate causal gate: canonical prices do not turn the liquid top-500 band or
  today's constituents into "Nifty 500".  Frozen PIT CSV prices are retained
  only behind the explicit ``legacy_pit_prices=True`` diagnostic switch.

The canonical result is cached separately at
``outputs/breadth_canonical.parquet``.  The old ``breadth.parquet`` is never
read by the default path, so a legacy PIT-CSV result cannot silently survive a
source migration.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "backtest"))

from all_market_data import ADJUSTED_PARQUET, load_all_market_store  # noqa: E402
from data_api import OhlcvStore, load_ohlcv_csv, load_pit_membership  # noqa: E402
from wf_ram15 import PIT_PRICE_DIR  # noqa: E402

CACHE = Path(__file__).resolve().parent / "outputs" / "breadth_canonical.parquet"
LEGACY_CACHE = Path(__file__).resolve().parent / "outputs" / "breadth.parquet"
CACHE_SCHEMA = 2
SMA_WINDOW = 200
MIN_MEMBERS = 50  # below this the fraction is too noisy to trust
FFILL_LIMIT = 10  # sessions a stale close stays usable before the name drops out


def _calendar(close: pd.DataFrame, min_names: int = 100) -> pd.DatetimeIndex:
    """Dates on which enough symbols printed a bar -- the real trading calendar."""
    counts = close.notna().sum(axis=1)
    return pd.DatetimeIndex(counts.index[counts >= min_names])


def _load_price_store(
    symbols: list[str],
    start: str,
    end: str,
    *,
    legacy_pit_prices: bool = False,
) -> OhlcvStore:
    """Load the breadth tape; legacy frozen CSVs require an explicit opt-in."""
    if legacy_pit_prices:
        return load_ohlcv_csv(symbols, start=start, end=end, directory=PIT_PRICE_DIR)
    return load_all_market_store(symbols, start=start, end=end)


def build_breadth(
    start: str = "2012-01-01",
    end: str = "2026-07-24",
    *,
    legacy_pit_prices: bool = False,
) -> pd.DataFrame:
    """Daily ``breadth_200dma`` and ``n_members`` over the PIT Nifty 500."""
    membership = load_pit_membership()
    store = _load_price_store(
        membership.symbols,
        start,
        end,
        legacy_pit_prices=legacy_pit_prices,
    )
    raw = store.panel("close")

    calendar = _calendar(raw)
    aligned = raw.reindex(calendar)
    # Short forward-fill bridges the holes a union calendar creates; it expires
    # by itself, so nothing here looks ahead to a symbol's final session.
    close = aligned.ffill(limit=FFILL_LIMIT)

    sma = close.rolling(SMA_WINDOW, min_periods=SMA_WINDOW).mean()
    above = close > sma

    member = membership.mask(close.index, list(close.columns))
    # A member with a live price and a warm 200-day average is countable.
    countable = member & close.notna() & sma.notna()

    n = countable.sum(axis=1)
    hits = (above & countable).sum(axis=1)
    frac = np.where(n >= MIN_MEMBERS, hits / n.replace(0, np.nan), np.nan)

    out = pd.DataFrame(
        {"breadth_200dma": frac, "n_members": n.astype(int)}, index=close.index
    )
    out.index.name = "date"
    return out


def _canonical_cache_metadata() -> dict[str, object]:
    stat = ADJUSTED_PARQUET.stat()
    return {
        "schema": CACHE_SCHEMA,
        "price_source": str(ADJUSTED_PARQUET.resolve()),
        "price_size": stat.st_size,
        "price_mtime_ns": stat.st_mtime_ns,
        "membership_gate": "official_pit_nifty500",
        "sma_window": SMA_WINDOW,
        "ffill_limit": FFILL_LIMIT,
    }


def _metadata_path(cache: Path) -> Path:
    return cache.with_suffix(cache.suffix + ".meta.json")


def _canonical_cache_is_current(cache: Path) -> bool:
    metadata = _metadata_path(cache)
    if not cache.exists() or not metadata.exists():
        return False
    try:
        saved = json.loads(metadata.read_text())
    except (OSError, ValueError):
        return False
    return saved == _canonical_cache_metadata()


def load_breadth(
    rebuild: bool = False, *, legacy_pit_prices: bool = False
) -> pd.DataFrame:
    cache = LEGACY_CACHE if legacy_pit_prices else CACHE
    cache_ok = cache.exists() if legacy_pit_prices else _canonical_cache_is_current(cache)
    if cache_ok and not rebuild:
        return pd.read_parquet(cache)
    out = build_breadth(legacy_pit_prices=legacy_pit_prices)
    cache.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(cache)
    if not legacy_pit_prices:
        _metadata_path(cache).write_text(
            json.dumps(_canonical_cache_metadata(), indent=2, sort_keys=True) + "\n"
        )
    return out


if __name__ == "__main__":
    df = load_breadth(
        rebuild="--rebuild" in sys.argv,
        legacy_pit_prices="--legacy-pit-prices" in sys.argv,
    )
    valid = df["breadth_200dma"].dropna()
    print(f"breadth: {valid.index.min().date()} -> {valid.index.max().date()}  n={len(valid)}")
    print(f"members/day: min={df['n_members'].min()} median={int(df['n_members'].median())} max={df['n_members'].max()}")
    print(df["breadth_200dma"].resample("YE").mean().round(3).to_string())
