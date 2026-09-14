"""One loader call for every universe this repo can backtest on.

WHY THIS EXISTS
---------------
Every supported universe now gets prices from one canonical source:
``data/db/all_market_adjusted.parquet``.  What differs is only the causal
eligibility gate:

    nifty500   official point-in-time Nifty 500 membership
    top500+    causal month-end liquidity bands from ``universes.parquet``

The frozen PIT/equities CSV splice is available only through the explicit
``legacy_pit_prices`` switch for historical reproduction.  The unscreened
watchlist parquet is not a pipeline universe.

:func:`get_universe_loader` returns whichever pair the named universe needs,
already built, plus the metadata a run needs to describe itself honestly. It
does not change the underlying tape. A drop-in run on ``nifty500`` uses the
same adjusted prices as ``top500`` while preserving official membership.

COVERAGE — WHICH DB, WHICH DATES
--------------------------------
    universe   database                              usable from  gate
    nifty500   data/db/all_market_adjusted.parquet   2014-01-01   PIT membership
                                                                  + >=1cr/63d
    top500     data/db/all_market_adjusted.parquet   1995-05-31   band top500
    top750     "                                     2004-07-30   + 501_750
    top1000    "                                     2007-01-31   + 751_1000

The all-market boundaries are an explicit research contract. The membership
loader verifies ``_band_valid_from.json`` against the same constants, so a data
refresh cannot silently move a historical start date.

These dates are data and protocol boundaries rather than price-source
boundaries. The adjusted panel begins 1994-11-03; each run loads enough earlier
history to preserve indicator and turnover warm-up. Each band starts only when
all of its membership components are valid (see :data:`DEFAULTS`).
"""
from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import pandas as pd

_BACKTEST = Path(__file__).resolve().parent.parent
if str(_BACKTEST) not in sys.path:
    sys.path.insert(0, str(_BACKTEST))

from all_market_data import (  # noqa: E402
    ADJUSTED_PARQUET,
    APPROVED_UNIVERSE_VALID_FROM,
    UNIVERSES_PARQUET,
    AllMarketUniverse,
    bands_for,
    build_all_market_panel,
    universe_start_error,
)
from canonical_data import DATA_GENERATION  # noqa: E402
from data_api import (  # noqa: E402
    CA_RISK_POLICY_KNOWN_ONLY,
    CausalGlitchUniverse,
    CorporateActionRiskUniverse,
    EQUITIES_CSV_DIR,
    GLITCH_JUMP_THRESHOLD,
    OhlcvStore,
    Universe,
    UniverseSpec,
    find_scale_glitches,
    load_ca_risk_events,
    load_pit_membership,
    PIT_MEMBERSHIP_PARQUET,
)
from wf_ram15 import PIT_PRICE_DIR, load_pit_price_store  # noqa: E402

PIT_UNIVERSE: Final[str] = "nifty500"
ALL_MARKET_UNIVERSES: Final[tuple[str, ...]] = ("top500", "top750", "top1000")
UNIVERSES: Final[tuple[str, ...]] = (*ALL_MARKET_UNIVERSES, PIT_UNIVERSE)
# ``all`` means the canonical survivorship-free all-market bands. The legacy
# official-index package remains explicitly selectable as ``nifty500``.
ALL_EXPANSION: Final[tuple[str, ...]] = ALL_MARKET_UNIVERSES

DEFAULT_END: Final[str] = "2026-07-24"
CA_RISK_EVENTS_NAME: Final[str] = "all_market_ca_risk_events.csv"


def _ca_risk_events_path() -> Path:
    """Resolve the ledger only from this process's immutable data generation."""
    return DATA_GENERATION.file(CA_RISK_EVENTS_NAME)


@dataclass(frozen=True)
class UniverseDefaults:
    """The dates a universe can honestly be run over, and its fold layout.

    ``warmup_start`` is where prices are *loaded* from; ``train_start`` is where
    the first session of a run sits. The gap is lookback warm-up.
    """

    warmup_start: str
    train_start: str
    first_test_start: str
    end: str = DEFAULT_END


def _parquet_date_min(path: Path) -> pd.Timestamp:
    """Earliest parquet date from row-group statistics, without loading the panel."""
    import pyarrow.parquet as pq

    parquet = pq.ParquetFile(path)
    column = parquet.schema_arrow.names.index("date")
    values = []
    for group in range(parquet.metadata.num_row_groups):
        stats = parquet.metadata.row_group(group).column(column).statistics
        if stats is not None and stats.has_min_max:
            values.append(pd.Timestamp(stats.min))
    if not values:
        raise ValueError(f"{path}: parquet has no date minimum statistics")
    return min(values).normalize()


def _all_market_valid_from() -> dict[str, pd.Timestamp]:
    """Stable full-width boundaries from the approved research contract."""
    return dict(APPROVED_UNIVERSE_VALID_FROM)


def _build_defaults() -> dict[str, UniverseDefaults]:
    panel_start = _parquet_date_min(ADJUSTED_PARQUET)
    valid = _all_market_valid_from()
    defaults = {
        name: UniverseDefaults(
            warmup_start=str(panel_start.date()),
            train_start=str(first.date()),
            first_test_start=str((first + pd.DateOffset(years=2)).date()),
        )
        for name, first in valid.items()
    }
    # Legacy official-index compatibility window, preserved for exact historical reruns.
    defaults[PIT_UNIVERSE] = UniverseDefaults(
        warmup_start="2012-01-01", train_start="2014-01-01", first_test_start="2017-01-01"
    )
    return defaults


DEFAULTS: Final[dict[str, UniverseDefaults]] = _build_defaults()


@dataclass(frozen=True)
class UniverseBundle:
    """Everything the engine needs for one universe, plus how to describe it.

    ``universe`` is a :class:`data_api.Universe` for the PIT branch and an
    :class:`all_market_data.AllMarketUniverse` for the band branch. The engine
    only ever calls ``eligible_on`` / ``eligible_panel`` / ``label`` /
    ``filter_signals``, which both provide, so nothing downstream needs to know
    which one it got.
    """

    name: str
    store: OhlcvStore
    universe: Any
    sessions: pd.DatetimeIndex
    label: str
    price_source: str
    defaults: UniverseDefaults
    start: str
    end: str
    coverage: dict[str, Any]
    load_seconds: float
    input_paths: tuple[Path, ...] = ()

    @property
    def n_symbols(self) -> int:
        return len(self.store)

    def breadth(self) -> pd.Series:
        """Eligible names per session over this bundle's sessions."""
        return self.universe.eligible_panel.reindex(self.sessions).fillna(False).sum(axis=1)

    def describe(self) -> str:
        first, last = self.sessions[0].date(), self.sessions[-1].date()
        wide = self.breadth()
        live = wide[wide > 0]
        median = int(live.median()) if len(live) else 0
        return (
            f"{self.name}: {self.n_symbols} symbols, sessions {first} -> {last} "
            f"({len(self.sessions)}), median {median} eligible/day, "
            f"loaded in {self.load_seconds:.0f}s"
        )


def known_universes() -> tuple[str, ...]:
    return UNIVERSES


def expand_universe_arg(value: str) -> list[str]:
    """``'all'`` -> canonical all-market bands; explicit legacy name -> itself."""
    if value == "all":
        return list(ALL_EXPANSION)
    if value not in UNIVERSES:
        raise ValueError(f"unknown universe {value!r}; expected one of {UNIVERSES} or 'all'")
    return [value]


def get_universe_loader(
    universe: str,
    start: str | None = None,
    end: str | None = None,
    *,
    min_turnover_cr: float = 1.0,
    turnover_window: int = 63,
    min_history_days: int = 1,
    glitch_filter: bool = False,
    causal_glitch_filter: bool = False,
    glitch_threshold: float = GLITCH_JUMP_THRESHOLD,
    ca_risk_policy: str = CA_RISK_POLICY_KNOWN_ONLY,
    legacy_pit_prices: bool = False,
    verbose: bool = True,
) -> UniverseBundle:
    """Build the (store, universe) pair for ``universe`` over ``[start, end]``.

    ``start`` is the first scored session, not the first bar loaded. Both data
    branches load from the earlier of that date and ``warmup_start`` so a custom
    late window retains its indicator and turnover history. A scored ``start``
    earlier than a synthetic universe's approved ``train_start`` is rejected
    with the widest accurate alternative.
    """
    if universe not in UNIVERSES:
        raise ValueError(f"unknown universe {universe!r}; expected one of {UNIVERSES}")
    if glitch_filter and causal_glitch_filter:
        raise ValueError("choose either whole-window or causal glitch filtering, not both")
    if glitch_threshold <= 0.0:
        raise ValueError("glitch_threshold must be > 0")
    if min_history_days < 1:
        raise ValueError("min_history_days must be >= 1")
    defaults = DEFAULTS[universe]
    run_start = start or defaults.train_start
    run_end = end or defaults.end
    if pd.Timestamp(run_start) >= pd.Timestamp(run_end):
        raise ValueError(f"start {run_start} must fall before end {run_end}")
    if universe in ALL_MARKET_UNIVERSES and pd.Timestamp(run_start) < pd.Timestamp(
        defaults.train_start
    ):
        raise ValueError(universe_start_error(universe, run_start))

    started = time.time()
    if universe == PIT_UNIVERSE:
        bundle_parts = _load_pit(
            run_start, run_end, defaults, min_turnover_cr, turnover_window,
            False, verbose, legacy_pit_prices, min_history_days,
        )
    else:
        bundle_parts = _load_all_market(
            universe, run_start, run_end, defaults, min_turnover_cr, turnover_window,
            verbose, min_history_days
        )
    store, gate, price_source, coverage, input_paths = bundle_parts

    if not legacy_pit_prices:
        ca_risk_events_path = _ca_risk_events_path()
        ca_events = load_ca_risk_events(ca_risk_events_path)
        gate = CorporateActionRiskUniverse(gate, store, ca_events, ca_risk_policy)
        applied_ca_events = gate.ca_risk_events
        coverage = {
            **coverage,
            "ca_risk_policy": ca_risk_policy,
            "ca_risk_events_in_window": int(len(applied_ca_events)),
            "ca_risk_entities_quarantined": sorted(
                applied_ca_events.get("entity_id", pd.Series(dtype=str)).astype(str).unique()
            ),
        }
        input_paths = (*input_paths, ca_risk_events_path)
    else:
        coverage = {**coverage, "ca_risk_policy": "legacy_source_not_applicable"}

    if glitch_filter:
        # Whole-window removal stays fail-closed. It must never be implemented
        # by subsetting ``store`` because that erases future-defective symbols
        # from earlier folds.
        find_scale_glitches(store, run_start, run_end, glitch_threshold)
    if causal_glitch_filter:
        gate = CausalGlitchUniverse(gate, store, glitch_threshold)
        events = gate.glitch_events
        quarantined = sorted(events["symbol"].astype(str).tolist())
        coverage = {
            **coverage,
            "glitch_filter_mode": "causal",
            "glitch_threshold_pct": glitch_threshold * 100.0,
            "causal_glitch_events": int(len(events)),
            "glitch_quarantined": quarantined,
            "glitch_dropped": [],
        }
    else:
        coverage = {**coverage, "glitch_filter_mode": "off"}

    sessions = store.sessions(run_start, run_end)
    if len(sessions) < 2:
        raise ValueError(
            f"{universe}: only {len(sessions)} session(s) in [{run_start}, {run_end}]; "
            f"this universe has data from {defaults.train_start}"
        )
    bundle = UniverseBundle(
        name=universe,
        store=store,
        universe=gate,
        sessions=sessions,
        label=gate.label,
        price_source=price_source,
        defaults=defaults,
        start=run_start,
        end=run_end,
        coverage={**coverage, "min_history_days": int(min_history_days)},
        load_seconds=time.time() - started,
        input_paths=input_paths,
    )
    if verbose:
        print(f"  {bundle.describe()}")
    return bundle


def _load_pit(
    start: str,
    end: str,
    defaults: UniverseDefaults,
    min_turnover_cr: float,
    turnover_window: int,
    glitch_filter: bool,
    verbose: bool,
    legacy_pit_prices: bool = False,
    min_history_days: int = 1,
) -> tuple[OhlcvStore, Universe, str, dict[str, Any], tuple[Path, ...]]:
    """``wf_family.build_context``'s data half, without the argparse dependency."""
    membership = load_pit_membership()
    symbols = membership.symbols
    # Prices come from the warm-up date even when the run starts later, so the
    # first rebalance already has a full 252-day lookback behind it.
    warmup = min(pd.Timestamp(defaults.warmup_start), pd.Timestamp(start))
    if verbose:
        source_label = "legacy PIT CSVs" if legacy_pit_prices else "canonical adjusted tape"
        print(f"loading {len(symbols)} official-membership aliases from {source_label} "
              f"({warmup.date()} -> {end})")
    store, coverage = load_pit_price_store(
        symbols, warmup, end, legacy_pit_prices=legacy_pit_prices
    )

    dropped: list[str] = []
    if glitch_filter:
        glitches = find_scale_glitches(store, start, end)
        dropped = [str(s) for s in glitches["symbol"]]
        store = store.subset([s for s in store.symbols if s not in set(dropped)])
        if verbose:
            print(f"  glitch filter dropped {len(dropped)} symbols -> {len(store)} remain")

    gate = Universe(
        store,
        UniverseSpec(
            pit_nifty500=True,
            min_turnover_cr=min_turnover_cr,
            turnover_window=turnover_window,
            min_history_days=min_history_days,
        ),
        membership=membership,
    )
    price_source = (
        f"{PIT_PRICE_DIR} spliced with {EQUITIES_CSV_DIR} after 2026-04-24"
        if legacy_pit_prices else str(ADJUSTED_PARQUET)
    )
    price_inputs = (
        (PIT_PRICE_DIR, EQUITIES_CSV_DIR)
        if legacy_pit_prices else (ADJUSTED_PARQUET,)
    )
    return (
        store,
        gate,
        price_source,
        {
            **coverage,
            "glitch_dropped": dropped,
            "data_posture": "legacy-diagnostic" if legacy_pit_prices else "canonical",
            "data_generation_id": (
                None if legacy_pit_prices else DATA_GENERATION.generation_id
            ),
            "data_manifest_sha256": (
                None if legacy_pit_prices else DATA_GENERATION.manifest_sha256
            ),
            "data_generation_legacy": (
                None if legacy_pit_prices else DATA_GENERATION.legacy
            ),
        },
        (PIT_MEMBERSHIP_PARQUET, *price_inputs),
    )


def _load_all_market(
    universe: str,
    start: str,
    end: str,
    defaults: UniverseDefaults,
    min_turnover_cr: float,
    turnover_window: int,
    verbose: bool,
    min_history_days: int = 1,
) -> tuple[OhlcvStore, AllMarketUniverse, str, dict[str, Any], tuple[Path, ...]]:
    """``wf_all_market.main``'s data half, retaining available pre-start warm-up."""
    # A narrowed --start names the first scored session, not the first bar the
    # indicators or 63-day turnover gate may inspect. Loading from the panel's
    # stable boundary makes a 2020 run equal to slicing a full-history run at
    # 2020.
    load_start = min(pd.Timestamp(defaults.warmup_start), pd.Timestamp(start))
    store, gate = build_all_market_panel(
        universe, load_start, end,
        run_start=start,
        min_turnover_cr=min_turnover_cr,
        turnover_window=turnover_window,
        min_history_days=min_history_days,
        verbose=verbose,
    )
    coverage = {
        "symbols": len(store), "bands": list(bands_for(universe)),
        "loaded_from": str(load_start.date()), "run_start": str(pd.Timestamp(start).date()),
        "data_generation_id": DATA_GENERATION.generation_id,
        "data_manifest_sha256": DATA_GENERATION.manifest_sha256,
        "data_generation_legacy": DATA_GENERATION.legacy,
    }
    return (
        store, gate, str(ADJUSTED_PARQUET), coverage,
        (ADJUSTED_PARQUET, UNIVERSES_PARQUET),
    )


# --------------------------------------------------------------------------- #
# what is deliberately NOT here
# --------------------------------------------------------------------------- #
# ``data_api.load_ohlcv`` (the 1,239-symbol watchlist parquet) is the third
# loader in the repo and it is not exposed as a pipeline universe. It carries no
# survivorship metadata and no point-in-time membership, so a backtest on it
# silently trades only the names that still exist today. It stays available for
# ad-hoc work by importing ``data_api`` directly; it is not something the one
# command should offer, because every number it produces would need the same
# footnote and the console table has no room for one.

__all__ = [
    "ALL_EXPANSION",
    "ALL_MARKET_UNIVERSES",
    "DEFAULTS",
    "DEFAULT_END",
    "PIT_UNIVERSE",
    "UNIVERSES",
    "UniverseBundle",
    "UniverseDefaults",
    "expand_universe_arg",
    "get_universe_loader",
    "known_universes",
]
