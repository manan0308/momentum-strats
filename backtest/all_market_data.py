"""Loaders that put the all-market DB behind ``wf_ram15``'s interface.

The walk-forward families (``wf_ram15``, ``wf_rotate3``, ``wf_momentum_pit``,
``wf_family``) all take the same two objects: an :class:`OhlcvStore` of daily
bars and something with ``eligible_on(date)`` / ``eligible_panel`` /``label``.
This module builds those two things from

    data/db/all_market_adjusted.parquet   (survivorship-free, back-adjusted)
    data/db/all_market_universes.parquet  (month-end liquidity bands)

so the same strategy code can be pointed at the canonical 1994-2026 research
source without touching the strategies.  Tickers are external membership keys;
price histories are stitched by stable ``entity_id`` so a rename does not look
like one security dying and a new one appearing.

THE UNIVERSES
-------------
The bands file ranks non-ETF EQ/BE names by trailing 63-session median turnover
at each month-end. Three nested universes are exposed:

    top500   = band top500                       (the liquid 500)
    top750   = top500 + 501_750                  (adds the microcap band)
    top1000  = top750 + 751_1000                 (adds the deep-microcap band)

Every universe is gated by its validity manifest and by the per-month
``band_full`` flag. The approved first valid month-ends are top500 1995-05-31,
top750 2004-07-30, and top1000 2007-01-31. Before those dates a named top-N
universe would really mean "everything listed", so the loader rejects the
request rather than exposing partial rows or silently substituting a narrower
universe.

CAUSALITY
---------
A month-end's ranking uses turnover through that session's close, so a decision
taken at that close may use it — the same rule ``build_all_market.py`` applies to
``turnover_rank``. Membership is therefore forward-filled from each month-end
**inclusive** and holds until the next month-end replaces it. Nothing here reads
a future band.

The ETF / rights / series filtering is already baked into the bands file (see
``build_all_market.stage_universes``), so a symbol reaching this module is a real
EQ or BE company by construction. The ₹1 cr turnover floor is applied on top, by
the same :class:`Universe` code the Nifty-500 runs use, so the liquidity gate is
identical across studies.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Final, Iterable, Mapping, Sequence

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from data_api import DATA_DIR, OhlcvStore, Universe, UniverseSpec  # noqa: E402
from canonical_data import DATA_GENERATION, canonical_db_file  # noqa: E402
from data_sources import (  # noqa: E402
    ALL_MARKET_ENTITIES,
    all_market_entity_maps,
    assign_all_market_entity_ids,
    entities_for_symbol_window,
    stitch_entity_history,
)

DB_DIR: Final[Path] = DATA_DIR / "db"
ADJUSTED_PARQUET: Final[Path] = canonical_db_file("all_market_adjusted.parquet")
UNIVERSES_PARQUET: Final[Path] = canonical_db_file("all_market_universes.parquet")
EQUITY_SESSIONS_PARQUET: Final[Path] = canonical_db_file("equity_sessions.parquet")
VALID_FROM_JSON: Final[Path] = canonical_db_file("_band_valid_from.json")

# Research-policy boundaries approved after checking every completed month-end
# in the canonical panel. They are constants by design: adding a later month to
# the database must not rewrite the historical start of a universe. The
# per-band manifest is still checked against them when membership is loaded.
APPROVED_BAND_VALID_FROM: Final[dict[str, pd.Timestamp]] = {
    "top500": pd.Timestamp("1995-05-31"),
    "501_750": pd.Timestamp("2004-07-30"),
    "751_1000": pd.Timestamp("2007-01-31"),
}
APPROVED_UNIVERSE_VALID_FROM: Final[dict[str, pd.Timestamp]] = {
    "top500": pd.Timestamp("1995-05-31"),
    "top750": pd.Timestamp("2004-07-30"),
    "top1000": pd.Timestamp("2007-01-31"),
}

BAND_SETS: Final[dict[str, tuple[str, ...]]] = {
    "top500": ("top500",),
    "top750": ("top500", "501_750"),
    "top1000": ("top500", "501_750", "751_1000"),
}
UNIVERSE_NAMES: Final[tuple[str, ...]] = tuple(BAND_SETS)

OHLCV_COLUMNS: Final[tuple[str, ...]] = ("open", "high", "low", "close", "volume")
RECYCLED_ENTITY_SEPARATOR: Final[str] = "::ENTITY::"


def canonical_equity_sessions(
    start: pd.Timestamp | str | None, end: pd.Timestamp | str | None,
) -> pd.DatetimeIndex:
    """Generation-inventoried sessions, independent of the requested entities."""
    frame = pd.read_parquet(EQUITY_SESSIONS_PARQUET)
    required = {"date", "n_symbols", "source_adjusted_sha256"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"{EQUITY_SESSIONS_PARQUET.name} missing {missing}")
    expected_hash = DATA_GENERATION.files.get("all_market_adjusted.parquet", {}).get("sha256")
    source_hashes = frame["source_adjusted_sha256"].dropna().astype(str).unique()
    if not DATA_GENERATION.legacy and (
        len(source_hashes) != 1 or source_hashes[0] != expected_hash
    ):
        raise ValueError(
            "equity session inventory is not bound to this adjusted-price generation"
        )
    if (pd.to_numeric(frame["n_symbols"], errors="coerce") < 20).any():
        raise ValueError("equity session inventory contains a below-quality date")
    sessions = pd.DatetimeIndex(pd.to_datetime(frame["date"])).normalize()
    if sessions.has_duplicates or not sessions.is_monotonic_increasing:
        raise ValueError("equity session inventory must be unique and chronological")
    if start is not None:
        sessions = sessions[sessions >= pd.Timestamp(start)]
    if end is not None:
        sessions = sessions[sessions <= pd.Timestamp(end)]
    if sessions.empty:
        raise ValueError(f"canonical equity calendar is empty for {start}..{end}")
    return pd.DatetimeIndex(sessions, name="date")


def bands_for(universe: str) -> tuple[str, ...]:
    if universe not in BAND_SETS:
        raise ValueError(f"unknown universe {universe!r}; expected one of {UNIVERSE_NAMES}")
    return BAND_SETS[universe]


def universe_valid_from(universe: str) -> pd.Timestamp:
    """Approved first month-end on which ``universe`` is accurately full."""
    bands_for(universe)  # validate the public name
    return APPROVED_UNIVERSE_VALID_FROM[universe]


def universe_start_error(universe: str, start: pd.Timestamp | str) -> str:
    """Human-readable refusal for a run before a full-width boundary."""
    requested = pd.Timestamp(start).normalize()
    valid_from = universe_valid_from(universe)
    narrower = [
        (name, boundary)
        for name, boundary in APPROVED_UNIVERSE_VALID_FROM.items()
        if boundary <= requested
        and APPROVED_UNIVERSE_VALID_FROM[name] < valid_from
    ]
    prefix = (
        f"{universe} is accurate only from {valid_from.date()}; requested start "
        f"{requested.date()}."
    )
    if narrower:
        name, boundary = max(narrower, key=lambda item: item[1])
        return f"{prefix} Use {name}, which is accurate from {boundary.date()}."
    return f"{prefix} No supported synthetic liquidity universe is accurate that early."


def runtime_entity_label(
    symbol: str, entity_id: str, entities_in_window: Sequence[str],
) -> str:
    """Runtime key for one date-effective ticker/entity pair.

    Ordinary tickers retain their familiar label. Only a ticker reused by two
    unrelated entities inside the requested window is qualified, preventing a
    single :class:`OhlcvStore` key from claiming two stable identities.
    """
    entities = tuple(dict.fromkeys(str(entity) for entity in entities_in_window))
    if len(entities) <= 1:
        return str(symbol)
    if str(entity_id) not in entities:
        raise ValueError(f"{symbol}: entity {entity_id} is outside the requested window")
    return f"{symbol}{RECYCLED_ENTITY_SEPARATOR}{entity_id}"


def qualify_recycled_membership_symbols(
    membership: pd.DataFrame,
    start: pd.Timestamp | str | None,
    end: pd.Timestamp | str | None,
    *,
    identity_path: Path = ALL_MARKET_ENTITIES,
) -> pd.DataFrame:
    """Map recycled printed tickers to date-local stable runtime labels.

    Qualification is based on the complete identity ledger, not just the
    requested slice.  Thus one entity has the same runtime key in a short run
    and a full-history run, which keeps caches and stored state unambiguous.
    ``start`` and ``end`` remain accepted for API compatibility and diagnostics.
    """
    required = {"symbol", "entity_id"}
    missing = required.difference(membership.columns)
    if missing:
        raise ValueError(f"membership missing identity columns: {sorted(missing)}")
    out = membership.copy()
    out["printed_symbol"] = out["symbol"].astype(str)
    entities_by_symbol = {
        symbol: entities_for_symbol_window(symbol, None, None, path=identity_path)
        for symbol in out["printed_symbol"].unique()
    }
    out["symbol"] = [
        runtime_entity_label(symbol, str(entity), entities_by_symbol[symbol])
        for symbol, entity in zip(out["printed_symbol"], out["entity_id"])
    ]
    return out


# --------------------------------------------------------------------------- #
# membership
# --------------------------------------------------------------------------- #
def load_band_membership(
    universe: str, path: Path = UNIVERSES_PARQUET
) -> pd.DataFrame:
    """Month-end (date, symbol) rows for the bands making up ``universe``."""
    if not path.exists():
        raise FileNotFoundError(f"universe bands not found: {path}")
    bands = bands_for(universe)
    df = pd.read_parquet(
        path,
        columns=["date", "band", "symbol", "isin", "universe_rank", "band_full",
                 "band_usable"],
    )
    out = df[df["band"].isin(bands)].copy()
    if out.empty:
        raise ValueError(f"no rows for bands {bands}")
    out["date"] = pd.to_datetime(out["date"]).dt.normalize()
    valid_from = universe_valid_from(universe)
    import json

    declared = json.loads(VALID_FROM_JSON.read_text())
    expected_manifest = {
        band: str(date.date()) for band, date in APPROVED_BAND_VALID_FROM.items()
    }
    actual_manifest = {band: declared.get(band) for band in expected_manifest}
    if actual_manifest != expected_manifest:
        raise ValueError(
            f"{VALID_FROM_JSON}: universe boundaries changed; expected "
            f"{expected_manifest}, got {actual_manifest}"
        )
    expected_usable = out["band_full"].fillna(False).astype(bool)
    stable = out["band"].map(declared)
    expected_usable &= stable.notna() & (out["date"] >= pd.to_datetime(stable))
    actual_usable = out["band_usable"].fillna(False).astype(bool)
    if not actual_usable.equals(expected_usable.astype(bool)):
        raise ValueError(f"band_usable disagrees with band_full/valid_from in {path}")
    if valid_from is not None:
        out = out[out["date"] >= valid_from]
    out = out[out["band_usable"].fillna(False)]
    out["entity_id"] = assign_all_market_entity_ids(out)
    result = out.sort_values(["date", "universe_rank"]).reset_index(drop=True)
    result.attrs.update({"universe": universe, "valid_from": valid_from,
                         "identity": "entity_id"})
    return result


def membership_symbols(universe: str, path: Path = UNIVERSES_PARQUET) -> list[str]:
    """Every symbol that was ever a member — the panel a backtest must load."""
    return sorted(load_band_membership(universe, path)["symbol"].astype(str).unique())


def membership_mask(
    membership: pd.DataFrame, sessions: pd.DatetimeIndex, symbols: Sequence[str]
) -> pd.DataFrame:
    """Date x symbol membership, each month-end held until the next replaces it.

    Forward-filling from the month-end **inclusive** is the causal choice: the
    band ranking is computed from turnover through that session's close, so a
    decision taken at that close already knows it.
    """
    idx = pd.DatetimeIndex(sessions)
    cols = list(dict.fromkeys(str(s) for s in symbols))
    # Non-members must be an explicit 0 on every month-end row, not a gap: a NaN
    # would be forward-filled from the previous month-end and a name that fell
    # out of the band would stay a member for ever.
    wide = (
        membership.assign(member=1.0)
        .pivot_table(index="date", columns="symbol", values="member", aggfunc="max")
        .reindex(columns=cols)
        .fillna(0.0)
    )
    inside = wide.index[(wide.index >= idx[0]) & (wide.index <= idx[-1])]
    stray = inside.difference(idx)
    if len(stray):
        # A month-end inside the window but off the session grid would silently
        # never apply, quietly freezing membership for that month.
        raise ValueError(
            f"{len(stray)} band month-ends fall inside the window but are not "
            f"sessions in this panel (first {stray[0].date()})"
        )
    aligned = wide.reindex(wide.index.union(idx)).ffill().reindex(idx).fillna(0.0)
    out = aligned.astype(bool)
    out.index.name = "date"
    out.columns.name = "symbol"
    return out


def collapse_membership_entities(membership: pd.DataFrame) -> pd.DataFrame:
    """Keep one date-active ticker per stable entity at each membership date.

    Dirty historical ledgers can briefly carry both sides of a rename. Rank is
    the deterministic tie-break: the better-ranked printed label is retained.
    This collapse happens before month-end membership is forward-filled.
    """
    rows = membership.copy()
    if "entity_id" not in rows.columns:
        rows["entity_id"] = assign_all_market_entity_ids(rows)
    rows["entity_id"] = rows["entity_id"].fillna(
        "SYMBOL:" + rows["symbol"].astype(str)
    )
    sort_columns = ["date"]
    if "universe_rank" in rows.columns:
        sort_columns.append("universe_rank")
    sort_columns.append("symbol")
    rows = rows.sort_values(sort_columns, kind="stable")
    return rows.drop_duplicates(["date", "entity_id"], keep="first").reset_index(drop=True)


def assert_unique_eligible_entities(mask: pd.DataFrame, store: OhlcvStore) -> None:
    """Fail if a final membership mask admits two aliases of one company."""
    groups: dict[str, list[str]] = {}
    identities = store.identity_by_symbol
    for symbol in mask.columns:
        groups.setdefault(identities.get(str(symbol), str(symbol)), []).append(str(symbol))
    for entity, aliases in groups.items():
        if len(aliases) < 2:
            continue
        overlap = mask.loc[:, aliases].sum(axis=1) > 1
        if bool(overlap.any()):
            first = pd.Timestamp(overlap[overlap].index[0])
            conflict = [symbol for symbol in aliases if bool(mask.at[first, symbol])]
            raise ValueError(
                f"entity {entity} is eligible under multiple aliases on "
                f"{first.date()}: {conflict}"
            )


# --------------------------------------------------------------------------- #
# prices
# --------------------------------------------------------------------------- #
def load_all_market_store(
    symbols: Iterable[str] | None = None,
    start: pd.Timestamp | str | None = None,
    end: pd.Timestamp | str | None = None,
    path: Path = ADJUSTED_PARQUET,
    *,
    identity_path: Path = ALL_MARKET_ENTITIES,
    entity_requests: Mapping[str, str] | None = None,
) -> OhlcvStore:
    """Per-symbol OHLCV frames from the back-adjusted all-market panel.

    ``all_market_pit.parquet`` would load the same rows unadjusted; that panel
    prints a 1:1 bonus as a -50% day and is the wrong input for any momentum
    score. Use ``data/94-26 backtest data/pipeline/build_all_market_adjusted.py``
    to rebuild the adjusted file if it is missing.
    """
    if not path.exists():
        raise FileNotFoundError(
            f"adjusted panel not found: {path}\n"
            'build it with: python3 "data/94-26 backtest data/pipeline/'
            'build_all_market_adjusted.py"'
        )
    columns = ["symbol", "isin", "date", *OHLCV_COLUMNS]
    filters = None
    symbol_to_entity, entity_to_symbols = all_market_entity_maps(identity_path)
    wanted_labels: list[str] | None = None
    requested_entities: list[tuple[str, str]] = []
    if entity_requests is not None:
        if symbols is not None:
            raise ValueError("pass symbols or entity_requests, not both")
        requested_entities = [
            (str(label), str(entity)) for label, entity in entity_requests.items()
        ]
        if not requested_entities:
            raise ValueError("no entity requests supplied")
        if len({label for label, _ in requested_entities}) != len(requested_entities):
            raise ValueError("entity request labels must be unique")
        source_symbols: set[str] = set()
        for _, entity in requested_entities:
            source_symbols.update(entity_to_symbols.get(entity, ()))
        missing_entities = sorted(
            entity for _, entity in requested_entities if entity not in entity_to_symbols
        )
        if missing_entities:
            raise ValueError(
                "requested entities are absent from the identity ledger: "
                + ", ".join(missing_entities)
            )
        filters = [("symbol", "in", sorted(source_symbols))]
    elif symbols is not None:
        wanted_labels = sorted({str(s) for s in symbols})
        if not wanted_labels:
            raise ValueError("no symbols requested")
        for symbol in wanted_labels:
            entities = entities_for_symbol_window(
                symbol, start, end, path=identity_path
            )
            if len(entities) > 1:
                raise ValueError(
                    f"recycled ticker {symbol} resolves to multiple entities in the "
                    f"requested window: {list(entities)}; use date-local entity requests"
                )
            entity = (
                entities[0]
                if entities
                else symbol_to_entity.get(symbol, f"SYMBOL:{symbol}")
            )
            requested_entities.append((symbol, entity))
        source_symbols: set[str] = set()
        for _, entity in requested_entities:
            source_symbols.update(entity_to_symbols.get(entity, ()))
        source_symbols.update(symbol for symbol in wanted_labels if symbol not in symbol_to_entity)
        filters = [("symbol", "in", sorted(source_symbols))]
    raw = pd.read_parquet(path, columns=columns, filters=filters)
    raw["date"] = pd.to_datetime(raw["date"]).dt.normalize()
    raw = raw.dropna(subset=["close"])
    raw = raw[raw["close"] > 0.0]
    if raw.empty:
        raise ValueError("no rows matched the requested symbols / date range")

    raw["entity_id"] = assign_all_market_entity_ids(raw, path=identity_path)
    raw = raw.sort_values(["entity_id", "date", "symbol"], kind="stable")
    entity_frames: dict[str, pd.DataFrame] = {
        str(entity): stitch_entity_history(group).loc[:, list(OHLCV_COLUMNS)]
        for entity, group in raw.groupby("entity_id", sort=True)
    }
    if entity_requests is None and wanted_labels is None:
        window = raw
        if start is not None:
            window = window[window["date"] >= pd.Timestamp(start)]
        if end is not None:
            window = window[window["date"] <= pd.Timestamp(end)]
        pairs = window.loc[:, ["symbol", "entity_id"]].drop_duplicates()
        entities_by_symbol = {
            str(symbol): tuple(group["entity_id"].astype(str))
            for symbol, group in pairs.groupby("symbol", sort=True)
        }
        requested_entities = [
            (
                runtime_entity_label(
                    str(row.symbol), str(row.entity_id),
                    entities_by_symbol[str(row.symbol)],
                ),
                str(row.entity_id),
            )
            for row in pairs.itertuples(index=False)
        ]
    frames: dict[str, pd.DataFrame] = {}
    identities: dict[str, str] = {}
    for symbol, entity in requested_entities:
        frame = entity_frames.get(entity)
        # Stitch the complete lineage first.  Otherwise an old adjusted close
        # would depend on whether the caller's end date includes a later rename.
        if frame is not None and start is not None:
            frame = frame.loc[pd.Timestamp(start) :]
        if frame is not None and end is not None:
            frame = frame.loc[: pd.Timestamp(end)]
        if frame is not None and not frame.empty:
            frames[symbol] = frame
            identities[symbol] = entity
    if not frames:
        raise ValueError("no entity-aware rows matched the requested symbols / date range")
    return OhlcvStore(
        frames,
        required_price_columns=("close",),
        identity_by_symbol=identities,
        session_index=canonical_equity_sessions(start, end),
    )


# --------------------------------------------------------------------------- #
# the universe object the engine consumes
# --------------------------------------------------------------------------- #
class AllMarketUniverse:
    """Liquidity-band membership AND a turnover floor, per date.

    Duck-types :class:`data_api.Universe` — the engine only ever asks for
    ``eligible_on``, ``eligible_panel``, ``label`` and (in signal mode)
    ``filter_signals``. The turnover floor is delegated to the real ``Universe``
    so the gate is bit-for-bit the one the Nifty-500 studies used.
    """

    def __init__(
        self,
        store: OhlcvStore,
        universe: str,
        *,
        min_turnover_cr: float = 1.0,
        turnover_window: int = 63,
        min_history_days: int = 0,
        membership: pd.DataFrame | None = None,
        sessions: pd.DatetimeIndex | None = None,
    ) -> None:
        self._name = universe
        self._bands = bands_for(universe)
        self._valid_from = universe_valid_from(universe)
        self._identity = "entity_id"
        rows = load_band_membership(universe) if membership is None else membership
        rows = collapse_membership_entities(rows)
        base = Universe(
            store,
            UniverseSpec(
                pit_nifty500=False,
                min_turnover_cr=min_turnover_cr,
                turnover_window=turnover_window,
                min_history_days=min_history_days,
            ),
        )
        liquid = base.eligible_panel
        grid = liquid.index if sessions is None else pd.DatetimeIndex(sessions)
        mask = membership_mask(rows, grid, liquid.columns)
        self._eligible = liquid.reindex(index=grid).fillna(False) & mask
        assert_unique_eligible_entities(self._eligible, store)
        self._min_turnover_cr = min_turnover_cr
        self._turnover_window = turnover_window
        self._min_history_days = min_history_days
        self._spec = base.spec

    @property
    def name(self) -> str:
        return self._name

    @property
    def bands(self) -> tuple[str, ...]:
        return self._bands

    @property
    def valid_from(self) -> pd.Timestamp | None:
        return self._valid_from

    @property
    def identity(self) -> str:
        return self._identity

    @property
    def spec(self) -> UniverseSpec:
        return self._spec

    @property
    def label(self) -> str:
        history = (
            f"history>={self._min_history_days}bars;"
            if self._min_history_days else ""
        )
        return (
            f"all_market_{self._name}({'+'.join(self._bands)});"
            f"turnover_median>={self._min_turnover_cr:g}cr/{self._turnover_window}d;"
            f"{history}"
            "identity=entity_id"
        )

    @property
    def eligible_panel(self) -> pd.DataFrame:
        return self._eligible

    def eligible_on(self, date: pd.Timestamp | str) -> list[str]:
        ts = pd.Timestamp(date)
        if ts not in self._eligible.index:
            return []
        row = self._eligible.loc[ts]
        return [str(s) for s in row.index[row.to_numpy()]]

    def is_eligible(self, symbol: str, date: pd.Timestamp | str) -> bool:
        ts = pd.Timestamp(date)
        if symbol not in self._eligible.columns or ts not in self._eligible.index:
            return False
        return bool(self._eligible.at[ts, symbol])

    def filter_signals(self, signals: pd.DataFrame) -> pd.DataFrame:
        if signals.empty:
            return signals
        needed = {"signal_date", "symbol"}
        missing = needed - set(signals.columns)
        if missing:
            raise ValueError(f"signals missing columns: {sorted(missing)}")
        dates = pd.to_datetime(signals["signal_date"]).dt.normalize()
        row_pos = self._eligible.index.get_indexer(pd.DatetimeIndex(dates))
        col_pos = pd.Index(self._eligible.columns).get_indexer(signals["symbol"].astype(str))
        values = self._eligible.to_numpy(dtype=bool)
        keep = (row_pos >= 0) & (col_pos >= 0)
        keep[keep] = values[row_pos[keep], col_pos[keep]]
        return signals.loc[keep].reset_index(drop=True)


# --------------------------------------------------------------------------- #
# one call the wf_* scripts use
# --------------------------------------------------------------------------- #
def build_all_market_panel(
    universe: str,
    start: pd.Timestamp | str,
    end: pd.Timestamp | str,
    *,
    run_start: pd.Timestamp | str | None = None,
    min_turnover_cr: float = 1.0,
    turnover_window: int = 63,
    min_history_days: int = 0,
    verbose: bool = True,
) -> tuple[OhlcvStore, AllMarketUniverse]:
    """Load prices and build one supported synthetic liquidity universe.

    ``start`` is the first bar to load and may precede the universe boundary to
    supply indicator warm-up. ``run_start`` is the first scored session; direct
    callers that omit it score from ``start``. A scored start before the
    approved boundary is rejected rather than clamped.
    """
    membership = load_band_membership(universe)
    valid_from = universe_valid_from(universe)
    effective_start = pd.Timestamp(start)
    effective_end = pd.Timestamp(end)
    scored_start = effective_start if run_start is None else pd.Timestamp(run_start)
    if scored_start < valid_from:
        raise ValueError(universe_start_error(universe, scored_start))
    membership = membership[membership["date"] <= effective_end].copy()
    # Membership is a month-end snapshot carried forward until the next
    # snapshot. Retain only the last snapshot before the requested window plus
    # snapshots inside it; older rows cannot affect eligibility but may contain
    # obsolete entities that needlessly expand the price load.
    prior_dates = membership.loc[
        membership["date"] < effective_start, "date"
    ]
    membership_floor = (
        pd.Timestamp(prior_dates.max()) if not prior_dates.empty else effective_start
    )
    membership = membership[membership["date"] >= membership_floor].copy()
    printed_symbols = sorted(membership["symbol"].astype(str).unique())
    membership = qualify_recycled_membership_symbols(
        membership, effective_start, effective_end
    )
    if verbose:
        print(f"loading {len(printed_symbols)} ever-members of {universe} "
              f"({'+'.join(bands_for(universe))}) from {ADJUSTED_PARQUET.name}")
    entity_pairs = membership.loc[:, ["symbol", "entity_id"]].drop_duplicates()
    conflicts = entity_pairs.groupby("symbol")["entity_id"].nunique()
    if bool((conflicts > 1).any()):
        labels = sorted(conflicts[conflicts > 1].index.astype(str))
        raise ValueError(f"runtime asset keys map to multiple entities: {labels}")
    entity_requests = dict(entity_pairs.itertuples(index=False, name=None))
    store = load_all_market_store(
        None,
        effective_start,
        effective_end,
        entity_requests=entity_requests,
    )
    if verbose:
        print(f"  store: {len(store)} symbols with bars in window")
    gate = AllMarketUniverse(
        store,
        universe,
        min_turnover_cr=min_turnover_cr,
        turnover_window=turnover_window,
        min_history_days=min_history_days,
        membership=membership,
    )
    if verbose:
        breadth = gate.eligible_panel.sum(axis=1)
        live = breadth[breadth > 0]
        print(f"  eligible names/day: min {int(live.min())} median {int(live.median())} "
              f"max {int(live.max())}")
    return store, gate


def universe_breadth(gate: AllMarketUniverse) -> pd.Series:
    """Eligible name count per session — the honest measure of how wide this is."""
    return gate.eligible_panel.sum(axis=1).rename("eligible")


def band_turnover_floor(
    universe: str, sessions: pd.DatetimeIndex | None = None
) -> pd.DataFrame:
    """Median month-end turnover (Rs cr) of the least liquid band, per year.

    The capacity reality check: the deep band traded ~Rs 0.3 cr/day in 2016-19.

    All active universes are backed by the canonical bands file, so every band
    in the requested universe has a measured turnover series.
    """
    rows = load_band_membership(universe)
    turnover = pd.read_parquet(
        UNIVERSES_PARQUET, columns=["date", "band", "symbol", "turnover"]
    )
    merged = rows.merge(turnover, on=["date", "band", "symbol"], how="left")
    if sessions is not None:
        merged = merged[merged["date"].isin(pd.DatetimeIndex(sessions))]
    merged["year"] = merged["date"].dt.year
    out = (
        merged.groupby(["year", "band"])["turnover"].median().unstack("band") / 1e7
    ).round(2).dropna(axis=1, how="all")
    return out.reindex(columns=[b for b in bands_for(universe) if b in out.columns])


__all__ = [
    "ADJUSTED_PARQUET",
    "APPROVED_BAND_VALID_FROM",
    "APPROVED_UNIVERSE_VALID_FROM",
    "AllMarketUniverse",
    "BAND_SETS",
    "UNIVERSE_NAMES",
    "UNIVERSES_PARQUET",
    "VALID_FROM_JSON",
    "band_turnover_floor",
    "bands_for",
    "build_all_market_panel",
    "load_all_market_store",
    "load_band_membership",
    "membership_mask",
    "membership_symbols",
    "universe_valid_from",
    "universe_breadth",
    "universe_start_error",
]
