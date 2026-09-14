"""Canonical identity and adjustment helpers for backtest price sources.

This module is deliberately strategy-free.  It centralises the two pieces of
lineage that used to be present in the data package but absent from the runtime:

* PIT Nifty-500 membership ticker -> downloadable price ticker; and
* all-market ticker -> stable ``entity_id`` from the canonical entity ledger.

The PIT corporate-action repair is applied by price lineage, not merely by the
ticker printed in the patch table.  That matters across renames: an adjustment
found under the old ticker must also be present when the same history is loaded
under the successor ticker.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Final

import numpy as np
import pandas as pd

from canonical_data import canonical_db_file


REPO: Final[Path] = Path(__file__).resolve().parent.parent
DATA_DIR: Final[Path] = REPO / "data"
PIT_PRICE_DIR: Final[Path] = DATA_DIR / "pit" / "pit_nifty500_package" / "prices" / "dhan"
PIT_SYMBOL_REFERENCE: Final[Path] = (
    DATA_DIR
    / "pit"
    / "pit_nifty500_package"
    / "universe"
    / "reference"
    / "pit_symbol_reference.csv"
)
PIT_PATCH_CSV: Final[Path] = DATA_DIR / "pit_patches" / "ca_fixes.csv"
PIT_MEMBERSHIP_PATCH_CSV: Final[Path] = (
    DATA_DIR / "pit_patches" / "nifty500_membership_fixes.csv"
)
ALL_MARKET_ENTITIES: Final[Path] = canonical_db_file("all_market_entities.csv")

# Same deliberately sparse grid used by the all-market corporate-action
# builder.  A rename boundary is rescaled only when its close ratio lands near
# one of these unmistakable denomination changes; ordinary overnight returns
# are preserved exactly.
_CLEAN_SCALE_FACTORS: Final[np.ndarray] = np.asarray(
    sorted(
        [
            1 / 100, 1 / 50, 1 / 25, 1 / 20, 1 / 15, 1 / 12, 1 / 10,
            1 / 8, 1 / 6, 1 / 5, 1 / 4, 1 / 3, 2 / 5, 1 / 2,
            2, 5 / 2, 3, 4, 5, 6, 8, 10, 12, 20, 25, 50, 100,
        ]
    ),
    dtype=float,
)

# Kept in one place so the legacy wf_capatch compatibility wrapper can refuse
# to apply the same factors a second time.
CANONICAL_PIT_CA_PATCHING: Final[bool] = True

# Primary-source adjudication recorded by data/tools/apply_pit_patches.py.
_REFUTED_PIT_PATCHES: Final[frozenset[tuple[str, str]]] = frozenset(
    {("TATASTEEL", "2018-01-31")}
)


def _same_path(left: Path, right: Path) -> bool:
    return left.expanduser().resolve() == right.expanduser().resolve()


def is_pit_price_directory(directory: Path) -> bool:
    return _same_path(Path(directory), PIT_PRICE_DIR)


@lru_cache(maxsize=1)
def pit_download_symbols() -> dict[str, str]:
    """Membership symbol -> canonical downloadable price symbol."""
    if not PIT_SYMBOL_REFERENCE.exists():
        return {}
    frame = pd.read_csv(PIT_SYMBOL_REFERENCE, usecols=["symbol", "download_symbol"])
    frame = frame.dropna(subset=["symbol", "download_symbol"]).drop_duplicates(
        "symbol", keep="last"
    )
    return dict(zip(frame["symbol"].astype(str), frame["download_symbol"].astype(str)))


def resolve_pit_price_symbol(symbol: str, directory: Path = PIT_PRICE_DIR) -> str:
    """Resolve a PIT membership ticker, falling back when a stale map target is absent."""
    mapped = pit_download_symbols().get(str(symbol), str(symbol))
    if (Path(directory) / f"{mapped}.csv").exists():
        return mapped
    return str(symbol)


@lru_cache(maxsize=1)
def _pit_patch_events_by_lineage() -> dict[str, tuple[tuple[pd.Timestamp, float], ...]]:
    if not PIT_PATCH_CSV.exists():
        return {}
    frame = pd.read_csv(PIT_PATCH_CSV, parse_dates=["date"])
    aliases = pit_download_symbols()
    grouped: dict[str, list[tuple[pd.Timestamp, float]]] = {}
    for row in frame.itertuples():
        symbol = str(row.symbol)
        date = pd.Timestamp(row.date).normalize()
        if (symbol, date.strftime("%Y-%m-%d")) in _REFUTED_PIT_PATCHES:
            continue
        factor = float(row.factor)
        if not np.isfinite(factor) or factor <= 1.0:
            raise ValueError(f"invalid PIT CA factor for {symbol} {date.date()}: {factor}")
        lineage = aliases.get(symbol, symbol)
        grouped.setdefault(lineage, []).append((date, factor))
    return {key: tuple(sorted(events)) for key, events in grouped.items()}


def apply_canonical_pit_patches(
    frame: pd.DataFrame, *, requested_symbol: str, price_symbol: str
) -> pd.DataFrame:
    """Back-adjust one PIT frame with every verified event in its ticker lineage."""
    if not CANONICAL_PIT_CA_PATCHING or frame.empty:
        return frame
    events = _pit_patch_events_by_lineage().get(price_symbol, ())
    out = frame.copy()
    if events:
        dates = pd.DatetimeIndex(out.index).to_numpy()
        factor = np.ones(len(out), dtype=float)
        for ex_date, value in events:
            factor[dates < np.datetime64(ex_date)] *= value
        touched = factor != 1.0
        if touched.any():
            scale = pd.Series(factor, index=out.index)
            for column in ("open", "high", "low", "close"):
                if column in out.columns:
                    out.loc[touched, column] = out.loc[touched, column] / scale[touched]
            if "volume" in out.columns:
                out["volume"] = pd.to_numeric(out["volume"], errors="coerce").astype(float)
                out.loc[touched, "volume"] = out.loc[touched, "volume"] * scale[touched]
    out.attrs.update(
        {
            "canonical_price_source": "pit_alias_resolved_ca_patched",
            "requested_symbol": requested_symbol,
            "price_symbol": price_symbol,
            "ca_patched": True,
            "ca_patch_events": len(events),
        }
    )
    return out


def apply_official_pit_membership_patches(
    intervals: pd.DataFrame,
    *,
    patch_path: Path = PIT_MEMBERSHIP_PATCH_CSV,
) -> pd.DataFrame:
    """Apply provenance-recorded ad-hoc Nifty-500 changes to frozen intervals.

    The distributed PIT package is retained byte-for-byte as source evidence.
    Announced changes that post-date that package live in a small, reviewable
    patch ledger and are applied by every runtime/build path.  Intervals are
    half-open, so an exclusion effective May 12 has ``exit_date=2026-05-12``.
    """
    required = {"symbol", "isin", "entry_date", "exit_date", "exit_reason"}
    missing = required.difference(intervals.columns)
    if missing:
        raise ValueError(f"PIT membership intervals missing columns: {sorted(missing)}")
    if not patch_path.exists():
        return intervals.copy()

    patches = pd.read_csv(patch_path, dtype=str).fillna("")
    patch_required = {
        "operation", "symbol", "isin", "target_entry_date", "expected_original_date",
        "effective_date",
        "source_document", "source_url",
    }
    patch_missing = patch_required.difference(patches.columns)
    if patch_missing:
        raise ValueError(f"PIT membership patches missing columns: {sorted(patch_missing)}")

    out = intervals.copy()
    out["symbol"] = out["symbol"].astype(str)
    out["isin"] = out["isin"].astype(str)
    for row in patches.itertuples(index=False):
        operation = str(row.operation).strip()
        symbol = str(row.symbol).strip()
        isin = str(row.isin).strip()
        effective = pd.Timestamp(row.effective_date).normalize()
        if not str(row.source_url).startswith("https://www.niftyindices.com/"):
            raise ValueError(f"non-authoritative Nifty membership patch source for {symbol}")

        if operation == "close_interval":
            target_entry = pd.Timestamp(row.target_entry_date).normalize()
            target = (
                out["symbol"].eq(symbol)
                & out["isin"].eq(isin)
                & pd.to_datetime(out["entry_date"], errors="coerce").dt.normalize().eq(target_entry)
            )
            if int(target.sum()) != 1:
                raise ValueError(
                    f"expected one interval to close for {symbol} {target_entry.date()}, "
                    f"found {int(target.sum())}"
                )
            idx = target[target].index[0]
            current_exit = pd.to_datetime(out.loc[idx, "exit_date"], errors="coerce")
            expected_original = pd.to_datetime(
                str(row.expected_original_date).strip(), errors="coerce"
            )
            allowed = {effective}
            if pd.notna(expected_original):
                allowed.add(pd.Timestamp(expected_original).normalize())
            if pd.notna(current_exit) and current_exit not in allowed:
                choices = ", ".join(str(value.date()) for value in sorted(allowed))
                raise ValueError(f"conflicting exit for {symbol}: expected {choices}")
            if effective <= target_entry:
                raise ValueError(f"exit must be after entry for {symbol}")
            out.loc[idx, "exit_date"] = effective.strftime("%Y-%m-%d")
            out.loc[idx, "exit_reason"] = str(row.exit_reason).strip() or "official_ad_hoc_change"
        elif operation == "move_entry":
            target_entry = pd.Timestamp(row.target_entry_date).normalize()
            target = (
                out["symbol"].eq(symbol)
                & out["isin"].eq(isin)
                & pd.to_datetime(out["entry_date"], errors="coerce").dt.normalize().eq(target_entry)
            )
            # Idempotence: the corrected row may already have the effective date.
            corrected = (
                out["symbol"].eq(symbol)
                & out["isin"].eq(isin)
                & pd.to_datetime(out["entry_date"], errors="coerce").dt.normalize().eq(effective)
            )
            if int(target.sum()) == 0 and int(corrected.sum()) == 1:
                continue
            if int(target.sum()) != 1:
                raise ValueError(
                    f"expected one interval to move for {symbol} {target_entry.date()}, "
                    f"found {int(target.sum())}"
                )
            idx = target[target].index[0]
            current_exit = pd.to_datetime(out.loc[idx, "exit_date"], errors="coerce")
            if pd.notna(current_exit) and effective >= current_exit:
                raise ValueError(f"moved entry is not before exit for {symbol}")
            out.loc[idx, "entry_date"] = effective.strftime("%Y-%m-%d")
        elif operation == "add_interval":
            existing = out["symbol"].eq(symbol) & pd.to_datetime(
                out["entry_date"], errors="coerce"
            ).dt.normalize().eq(effective)
            if existing.any():
                if not out.loc[existing, "isin"].eq(isin).all():
                    raise ValueError(f"conflicting ISIN on existing interval for {symbol}")
                continue
            new = {column: None for column in out.columns}
            new.update(
                {
                    "symbol": symbol,
                    "isin": isin,
                    "entry_date": effective.strftime("%Y-%m-%d"),
                    "exit_date": None,
                    "exit_reason": None,
                }
            )
            out = pd.concat([out, pd.DataFrame([new])], ignore_index=True)
        else:
            raise ValueError(f"unknown PIT membership patch operation: {operation!r}")

    # Fail closed on overlapping intervals: a patch must never make one ticker
    # count twice or silently cover a contradictory membership state.
    for symbol, group in out.assign(
        _entry=pd.to_datetime(out["entry_date"], errors="coerce"),
        _exit=pd.to_datetime(out["exit_date"], errors="coerce"),
    ).groupby("symbol", sort=False):
        group = group.sort_values("_entry")
        has_previous = False
        previous_exit: pd.Timestamp | None = None
        for current_entry, current_exit in group[["_entry", "_exit"]].itertuples(
            index=False, name=None
        ):
            if pd.isna(current_entry):
                raise ValueError(f"invalid entry date in membership intervals for {symbol}")
            if has_previous and (previous_exit is None or current_entry < previous_exit):
                raise ValueError(f"overlapping PIT membership intervals for {symbol}")
            has_previous = True
            previous_exit = None if pd.isna(current_exit) else pd.Timestamp(current_exit)

    return out.sort_values(["symbol", "entry_date"], kind="stable").reset_index(drop=True)


@lru_cache(maxsize=4)
def all_market_identity_intervals(
    path: Path = ALL_MARKET_ENTITIES,
) -> pd.DataFrame:
    """Validated inclusive date intervals for each printed ticker/entity pair.

    A ticker is not a permanent identifier: NSE may reissue it years after a
    rename. The entity ledger's dates are therefore part of the identity key,
    not merely descriptive metadata.
    """
    source = Path(path)
    if not source.exists():
        return pd.DataFrame(
            columns=["symbol", "effective_from", "effective_to", "entity_id"]
        )
    frame = pd.read_csv(source)
    start_column = "effective_from" if "effective_from" in frame.columns else "first_date"
    end_column = "effective_to" if "effective_to" in frame.columns else "last_date"
    entity_column = "entity_id" if "entity_id" in frame.columns else "isin"
    required = {"symbol", start_column, end_column, entity_column}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"{source.name} missing identity interval columns: {missing}")
    out = frame.loc[:, ["symbol", start_column, end_column, entity_column]].copy()
    out.columns = ["symbol", "effective_from", "effective_to", "entity_id"]
    out["symbol"] = out["symbol"].astype(str).str.strip()
    out["entity_id"] = out["entity_id"].astype(str).str.strip()
    for column in ("effective_from", "effective_to"):
        out[column] = pd.to_datetime(out[column], errors="coerce").dt.normalize()
    invalid = (
        out["symbol"].isin({"", "nan", "None"})
        | out["entity_id"].isin({"", "nan", "None"})
        | out[["effective_from", "effective_to"]].isna().any(axis=1)
        | (out["effective_to"] < out["effective_from"])
    )
    if bool(invalid.any()):
        raise ValueError(f"{source.name} contains {int(invalid.sum())} invalid identity intervals")
    out = out.drop_duplicates().sort_values(
        ["symbol", "effective_from", "effective_to", "entity_id"], kind="stable"
    )
    for symbol, group in out.groupby("symbol", sort=False):
        previous: list[tuple[pd.Timestamp, str]] = []
        for row in group.itertuples(index=False):
            conflicts = [
                entity
                for finish, entity in previous
                if row.effective_from <= finish and entity != row.entity_id
            ]
            if conflicts:
                entities = sorted(set(conflicts + [str(row.entity_id)]))
                raise ValueError(
                    f"{source.name} has overlapping entities for {symbol} on "
                    f"{row.effective_from.date()}: {entities}"
                )
            previous.append((pd.Timestamp(row.effective_to), str(row.entity_id)))
    return out.reset_index(drop=True)


def assign_all_market_entity_ids(
    rows: pd.DataFrame,
    *,
    intervals: pd.DataFrame | None = None,
    path: Path = ALL_MARKET_ENTITIES,
) -> pd.Series:
    """Resolve each row by ``(symbol, date)`` without crossing recycled tickers."""
    missing = {"symbol", "date"} - set(rows.columns)
    if missing:
        raise ValueError(f"price rows missing identity keys: {sorted(missing)}")
    ledger = all_market_identity_intervals(path) if intervals is None else intervals.copy()
    dates = pd.to_datetime(rows["date"], errors="coerce").dt.normalize()
    if dates.isna().any():
        raise ValueError("price rows contain unparseable dates")
    symbols = rows["symbol"].astype(str)
    symbol_values = symbols.to_numpy(dtype=object)
    date_values = dates.to_numpy(dtype="datetime64[ns]")
    resolved_values = np.full(len(rows), None, dtype=object)
    interval_counts = ledger.groupby("symbol", sort=False).size()
    single_symbols = interval_counts[interval_counts.eq(1)].index
    single = ledger[ledger["symbol"].isin(single_symbols)].set_index("symbol")
    symbol_codes, unique_symbols = pd.factorize(symbol_values, sort=False)
    lookup = single.reindex(pd.Index(unique_symbols))
    entity_lookup = lookup["entity_id"].to_numpy(dtype=object)
    start_lookup = lookup["effective_from"].to_numpy(dtype="datetime64[ns]")
    end_lookup = lookup["effective_to"].to_numpy(dtype="datetime64[ns]")
    mapped_entity = entity_lookup[symbol_codes]
    mapped_start = start_lookup[symbol_codes]
    mapped_end = end_lookup[symbol_codes]
    single_active = (
        pd.notna(mapped_entity)
        & (date_values >= mapped_start)
        & (date_values <= mapped_end)
    )
    resolved_values[single_active] = mapped_entity[single_active]

    # Only recycled/multi-interval symbols need interval-by-interval work. That
    # set is tiny (DTIL is the regression), so avoid factorising all 11M rows.
    multiple = ledger[~ledger["symbol"].isin(single_symbols)]
    code_by_symbol = {str(symbol): code for code, symbol in enumerate(unique_symbols)}
    for symbol, group in multiple.groupby("symbol", sort=False):
        code = code_by_symbol.get(str(symbol))
        positions = np.asarray([], dtype=np.int64) if code is None else np.flatnonzero(
            symbol_codes == code
        )
        if not len(positions):
            continue
        symbol_dates = date_values[positions]
        for interval in group.itertuples(index=False):
            active_local = (
                (symbol_dates >= np.datetime64(interval.effective_from))
                & (symbol_dates <= np.datetime64(interval.effective_to))
            )
            if not bool(active_local.any()):
                continue
            active_positions = positions[active_local]
            existing = {
                str(value)
                for value in resolved_values[active_positions]
                if value is not None
            }
            if existing and existing != {str(interval.entity_id)}:
                raise ValueError(
                    f"ambiguous date-effective identity for {symbol} in price rows"
                )
            resolved_values[active_positions] = str(interval.entity_id)

    # Never carry a later identity outside its observed interval. The printed
    # ISIN is the row-local fallback; ISIN-less rows stay isolated by ticker.
    missing_mask = pd.isna(resolved_values)
    if bool(missing_mask.any()) and "isin" in rows.columns:
        fallback = rows["isin"].astype("string").str.strip()
        fallback_values = fallback.to_numpy(dtype=object)
        usable = fallback.notna().to_numpy() & ~fallback.isin({"", "nan", "None"}).to_numpy()
        take = missing_mask & usable
        resolved_values[take] = fallback_values[take]
    missing_mask = pd.isna(resolved_values)
    if bool(missing_mask.any()):
        resolved_values[missing_mask] = np.char.add(
            "SYMBOL:", symbol_values[missing_mask].astype(str)
        )
    return pd.Series(resolved_values.astype(str), index=rows.index, dtype="string")


def entities_for_symbol_window(
    symbol: str,
    start: pd.Timestamp | str | None,
    end: pd.Timestamp | str | None,
    *,
    path: Path = ALL_MARKET_ENTITIES,
) -> tuple[str, ...]:
    """Entities attached to ``symbol`` during a requested inclusive window."""
    rows = all_market_identity_intervals(path)
    rows = rows[rows["symbol"].eq(str(symbol))]
    if start is not None:
        rows = rows[rows["effective_to"] >= pd.Timestamp(start).normalize()]
    if end is not None:
        rows = rows[rows["effective_from"] <= pd.Timestamp(end).normalize()]
    return tuple(dict.fromkeys(rows["entity_id"].astype(str)))


@lru_cache(maxsize=4)
def all_market_entity_maps(
    path: Path = ALL_MARKET_ENTITIES,
) -> tuple[dict[str, str], dict[str, tuple[str, ...]]]:
    """Return latest symbol mapping plus every entity's ticker lineage.

    The first map is a compatibility convenience only. Date-sensitive loaders
    must resolve against :func:`all_market_identity_intervals`.
    """
    frame = all_market_identity_intervals(path)
    if frame.empty:
        return {}, {}
    symbol_to_entity: dict[str, str] = {}
    entity_to_symbols: dict[str, list[str]] = {}
    for row in frame.itertuples(index=False):
        symbol, entity = str(row.symbol), str(row.entity_id)
        symbol_to_entity[symbol] = entity
        entity_to_symbols.setdefault(entity, []).append(symbol)
    return symbol_to_entity, {
        entity: tuple(dict.fromkeys(symbols)) for entity, symbols in entity_to_symbols.items()
    }


def entity_id_for_symbol(
    symbol: str,
    date: pd.Timestamp | str | None = None,
    *,
    path: Path = ALL_MARKET_ENTITIES,
) -> str:
    if date is not None:
        entities = entities_for_symbol_window(symbol, date, date, path=path)
        if len(entities) > 1:
            raise ValueError(f"multiple entities for {symbol} on {pd.Timestamp(date).date()}")
        if entities:
            return entities[0]
    symbol_to_entity, _ = all_market_entity_maps(path)
    return symbol_to_entity.get(str(symbol), f"SYMBOL:{symbol}")


def _clean_boundary_factor(ratio: float, tolerance: float = 0.08) -> float:
    """Nearest unambiguous scale factor, or one when the seam is ordinary."""
    if not np.isfinite(ratio) or ratio <= 0.0:
        return 1.0
    nearest = float(_CLEAN_SCALE_FACTORS[np.abs(_CLEAN_SCALE_FACTORS - ratio).argmin()])
    return nearest if abs(ratio / nearest - 1.0) <= tolerance else 1.0


def stitch_entity_history(
    rows: pd.DataFrame,
    *,
    price_columns: tuple[str, ...] = ("open", "high", "low", "close"),
    quantity_columns: tuple[str, ...] = ("volume",),
    max_session_gap: int = 5,
) -> pd.DataFrame:
    """Join ticker segments and repair only clean rename-boundary scale seams.

    The canonical adjusted parquet is adjusted within each printed ticker.  A
    rename that coincides with a face-value/quotation change can therefore
    leave a 10:1 or 100:1 discontinuity between two otherwise adjusted
    segments.  This function identifies only ratios near the builder's sparse
    clean-factor grid, multiplies all earlier prices by that factor, and scales
    quantities inversely so turnover is invariant.  Non-factor seams, including
    real overnight market moves, are left untouched.
    """
    required = {"symbol", "date", "close"}
    missing = required.difference(rows.columns)
    if missing:
        raise ValueError(f"entity rows missing columns: {sorted(missing)}")
    if rows.empty:
        return rows.copy()

    work = rows.copy()
    work["date"] = pd.to_datetime(work["date"]).dt.normalize()
    segments = [
        (str(symbol), group.sort_values("date", kind="stable").copy())
        for symbol, group in work.groupby("symbol", sort=False)
    ]
    segments.sort(key=lambda item: (item[1]["date"].min(), item[0]))
    if len(segments) == 1:
        return segments[0][1].drop_duplicates("date", keep="last").set_index("date")

    boundary_factors = [1.0] * (len(segments) - 1)
    events: list[dict[str, object]] = []
    for i, ((old_symbol, old), (new_symbol, new)) in enumerate(zip(segments, segments[1:])):
        old_close = old.set_index("date")["close"].dropna()
        new_close = new.set_index("date")["close"].dropna()
        overlap = old_close.index.intersection(new_close.index)
        if len(overlap):
            ratio = float((new_close.loc[overlap] / old_close.loc[overlap]).median())
            seam_date = pd.Timestamp(overlap.min())
            gap = 0
        elif old_close.empty or new_close.empty:
            continue
        else:
            old_date, new_date = pd.Timestamp(old_close.index.max()), pd.Timestamp(new_close.index.min())
            # Business-day distance is a conservative proxy for exchange
            # sessions.  Using only this entity's sparse dates would make a
            # multi-year listing gap look like one session.
            gap = max(0, len(pd.bdate_range(old_date, new_date)) - 1)
            if gap < 1 or gap > max_session_gap:
                continue
            ratio = float(new_close.iloc[0] / old_close.iloc[-1])
            seam_date = new_date
        factor = _clean_boundary_factor(ratio)
        if factor == 1.0:
            continue
        boundary_factors[i] = factor
        events.append(
            {
                "old_symbol": old_symbol,
                "new_symbol": new_symbol,
                "date": seam_date,
                "observed_ratio": ratio,
                "factor": factor,
                "session_gap": gap,
            }
        )

    cumulative = 1.0
    scaled: list[pd.DataFrame] = []
    for i in range(len(segments) - 1, -1, -1):
        symbol, segment = segments[i]
        if i < len(boundary_factors):
            cumulative *= boundary_factors[i]
        if cumulative != 1.0:
            for column in price_columns:
                if column in segment.columns:
                    segment[column] = pd.to_numeric(segment[column], errors="coerce") * cumulative
            for column in quantity_columns:
                if column in segment.columns:
                    segment[column] = pd.to_numeric(segment[column], errors="coerce") / cumulative
        segment["_segment_order"] = i
        scaled.append(segment)

    out = (
        pd.concat(scaled, ignore_index=True)
        .sort_values(["date", "_segment_order"], kind="stable")
        .drop_duplicates("date", keep="last")
        .drop(columns="_segment_order")
        .set_index("date")
        .sort_index()
    )
    out.attrs["entity_scale_events"] = events
    return out


__all__ = [
    "ALL_MARKET_ENTITIES",
    "CANONICAL_PIT_CA_PATCHING",
    "PIT_PRICE_DIR",
    "all_market_identity_intervals",
    "all_market_entity_maps",
    "apply_canonical_pit_patches",
    "assign_all_market_entity_ids",
    "entities_for_symbol_window",
    "entity_id_for_symbol",
    "is_pit_price_directory",
    "pit_download_symbols",
    "resolve_pit_price_symbol",
    "stitch_entity_history",
]
