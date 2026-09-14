"""Read-only loaders for the consolidated-momentum data lake.

Everything in this module treats ``REPO/data`` as immutable input. Frames are
returned indexed by date (tz-naive, normalised to midnight) with the canonical
columns ``open, high, low, close, volume``.

Coverage notes (as of 2026-07-24):
- ``data/ohlcv/daily_ohlcv.parquet`` holds 1,239 symbols. Only a single symbol
  has 2019 bars, so the usable panel starts 2020-01-01.
- ``data/equities_csv`` holds ~2,735 symbols with history back to 2002 but no
  survivorship metadata.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final, Iterable, Sequence

import numpy as np
import pandas as pd

from data_sources import (
    apply_canonical_pit_patches,
    apply_official_pit_membership_patches,
    is_pit_price_directory,
    resolve_pit_price_symbol,
)
from canonical_data import canonical_db_file

REPO: Final[Path] = Path(__file__).resolve().parent.parent
DATA_DIR: Final[Path] = REPO / "data"
OHLCV_PARQUET: Final[Path] = DATA_DIR / "ohlcv" / "daily_ohlcv.parquet"
SYMBOLS_PARQUET: Final[Path] = DATA_DIR / "ohlcv" / "symbols.parquet"
# Sole canonical source for published indices and tradable non-equity assets.
INDEX_ASSET_PARQUET: Final[Path] = canonical_db_file("indices.parquet")
# Compatibility exports only. New runtime code must use INDEX_ASSET_PARQUET.
INDEX_DIR: Final[Path] = DATA_DIR / "indices"
EQUITIES_CSV_DIR: Final[Path] = DATA_DIR / "equities_csv"
PIT_MEMBERSHIP_CSV: Final[Path] = (
    DATA_DIR
    / "pit"
    / "pit_nifty500_package"
    / "universe"
    / "reference"
    / "nifty500_membership_intervals.csv"
)
PIT_MEMBERSHIP_PARQUET: Final[Path] = canonical_db_file("nifty500_membership.parquet")
NIFTY500_SECTOR_PARQUET: Final[Path] = canonical_db_file(
    "nifty500_sector_intervals.parquet"
)

OHLCV_COLUMNS: Final[tuple[str, ...]] = ("open", "high", "low", "close", "volume")
PRICE_COLUMNS: Final[tuple[str, ...]] = ("open", "high", "low", "close")
INTRADAY_COLUMNS: Final[tuple[str, ...]] = ("open", "high", "low")
DEFAULT_SESSION_FRACTION: Final[float] = 0.20
_CRORE: Final[float] = 1e7

INDEX_ASSET_ALIASES: Final[dict[str, str]] = {
    "GOLDBEES": "ETF_GOLDBEES",
    "LTGILTBEES": "ETF_LTGILTBEES",
    "GILT5YBEES": "ETF_GILT5YBEES",
    "SILVERBEES": "ETF_SILVERBEES",
}


class SectorHistoryCoverageError(ValueError):
    """Official Nifty 500 industry history does not cover the requested window."""


def load_nifty500_sector_history(
    start: str | pd.Timestamp | None = None,
    end: str | pd.Timestamp | None = None,
    *,
    require_complete: bool = True,
    path: Path = NIFTY500_SECTOR_PARQUET,
) -> pd.DataFrame:
    """Load verified dated Nifty 500 industry classifications.

    The public archive ends with the March 2022 observation, whose normal
    monthly validity ends on 2022-04-29.  Requests outside the stored coverage
    fail closed; classifications are never carried into the post-2022 gap.
    """
    if not path.is_file():
        raise SectorHistoryCoverageError(f"official sector history not found: {path}")
    frame = pd.read_parquet(path).copy()
    required = {
        "symbol", "sector", "effective_from", "effective_to", "observation_date",
        "publication_date", "source_url", "archive_sha256", "member_sha256",
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise SectorHistoryCoverageError(f"{path.name} missing required columns: {missing}")
    frame["symbol"] = (
        frame["symbol"].astype(str).str.replace(".NS", "", regex=False).str.strip().str.upper()
    )
    frame["sector"] = frame["sector"].astype(str).str.strip()
    for column in ("effective_from", "effective_to", "observation_date", "publication_date"):
        frame[column] = pd.to_datetime(frame[column], errors="coerce").dt.normalize()
    if frame[["effective_from", "effective_to", "observation_date", "publication_date"]].isna().any().any():
        raise SectorHistoryCoverageError(f"{path.name} has missing/unparseable dates")
    if (frame["effective_to"] < frame["effective_from"]).any():
        raise SectorHistoryCoverageError(f"{path.name} has an inverted validity interval")
    if frame["sector"].str.lower().isin({"", "nan", "none", "unknown"}).any():
        raise SectorHistoryCoverageError(f"{path.name} has a blank/unknown sector")
    if not frame["source_url"].astype(str).str.startswith("https://niftyindices.com/").all():
        raise SectorHistoryCoverageError(f"{path.name} contains a non-official source URL")
    for column in ("archive_sha256", "member_sha256"):
        if not frame[column].astype(str).str.fullmatch(r"[0-9a-f]{64}").all():
            raise SectorHistoryCoverageError(f"{path.name} has malformed {column}")
    ordered = frame.sort_values(["symbol", "effective_from", "effective_to"])
    previous_end = ordered.groupby("symbol")["effective_to"].shift()
    if (ordered["effective_from"] <= previous_end).any():
        raise SectorHistoryCoverageError(f"{path.name} has overlapping symbol intervals")
    coverage_start = frame["effective_from"].min()
    coverage_end = frame["effective_to"].max()
    requested_start = pd.Timestamp(start).normalize() if start is not None else coverage_start
    requested_end = pd.Timestamp(end).normalize() if end is not None else coverage_end
    if require_complete and (requested_start < coverage_start or requested_end > coverage_end):
        raise SectorHistoryCoverageError(
            "official Nifty 500 sector history covers "
            f"{coverage_start.date()}..{coverage_end.date()}, requested "
            f"{requested_start.date()}..{requested_end.date()}; no post-2022 carry is allowed"
        )
    return frame.sort_values(["effective_from", "symbol"]).reset_index(drop=True)


def normalize_frame(
    df: pd.DataFrame,
    *,
    required_price_columns: Sequence[str] = PRICE_COLUMNS,
) -> pd.DataFrame:
    """Coerce an OHLCV frame without discarding usable close-only legacy bars.

    ``required_price_columns`` is explicit because a close-only momentum study
    can use old bhavcopy rows whose open/high/low fields were not published,
    while an intraday-range strategy must still reject those rows.
    """
    missing = [c for c in OHLCV_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"frame is missing required columns: {missing}")
    out = df.loc[:, list(OHLCV_COLUMNS)].copy()
    out.index = pd.DatetimeIndex(pd.to_datetime(out.index)).tz_localize(None).normalize()
    out.index.name = "date"
    out = out[~out.index.duplicated(keep="last")].sort_index()
    for col in OHLCV_COLUMNS:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    required = tuple(dict.fromkeys(str(c) for c in required_price_columns))
    unknown = [c for c in required if c not in PRICE_COLUMNS]
    if unknown or not required:
        raise ValueError(f"required_price_columns must be a non-empty subset of {PRICE_COLUMNS}")
    # Zero is the legacy sentinel for an unpublished OHLC field, not a zero-price
    # print. Preserve the row for close-only consumers while exposing the absent
    # field honestly as NaN to strategies that ask for it.
    for col in PRICE_COLUMNS:
        out[col] = out[col].where(out[col] > 0.0)

    # A valid daily envelope must contain both the open and close.  Some legacy
    # NSE vintages put the previous close in the field later labelled OPEN_PRICE;
    # when that value lies outside [low, high] it is demonstrably not an open.
    # Quarantine the whole intraday envelope instead of "repairing" open with a
    # previous close.  Close-to-close studies may retain the row, while callers
    # requiring open/high/low drop it below.
    impossible = pd.Series(False, index=out.index, dtype=bool)
    comparable = out["high"].notna() & out["low"].notna()
    impossible |= comparable & (out["high"] < out["low"])
    for field in ("open", "close"):
        comparable_high = out["high"].notna() & out[field].notna()
        comparable_low = out["low"].notna() & out[field].notna()
        impossible |= comparable_high & (out["high"] < out[field])
        impossible |= comparable_low & (out["low"] > out[field])
    bad_dates = pd.DatetimeIndex(out.index[impossible])
    if bool(impossible.any()):
        out.loc[impossible, list(INTRADAY_COLUMNS)] = np.nan
    out = out.dropna(subset=list(required))
    out["volume"] = out["volume"].fillna(0.0)
    out.attrs["data_quality"] = {
        "impossible_ohlc_envelopes": int(impossible.sum()),
        "quarantine_policy": "close_only_no_prior_close_open_fabrication",
        "first_quarantined_date": (
            str(bad_dates.min().date()) if len(bad_dates) else None
        ),
        "last_quarantined_date": (
            str(bad_dates.max().date()) if len(bad_dates) else None
        ),
        "required_price_columns": required,
    }
    return out


class OhlcvStore:
    """A collection of per-symbol daily OHLCV frames plus cached panel views."""

    def __init__(
        self,
        frames: dict[str, pd.DataFrame],
        *,
        normalize: bool = True,
        required_price_columns: Sequence[str] = PRICE_COLUMNS,
        identity_by_symbol: dict[str, str] | None = None,
        session_index: pd.DatetimeIndex | Sequence[pd.Timestamp] | None = None,
    ) -> None:
        if not frames:
            raise ValueError("OhlcvStore requires at least one symbol")
        self._required_price_columns = tuple(required_price_columns)
        self._identity_by_symbol = {
            str(sym): str((identity_by_symbol or {}).get(sym, sym)) for sym in frames
        }
        explicit_sessions = None
        if session_index is not None:
            explicit_sessions = pd.DatetimeIndex(
                pd.to_datetime(session_index)
            ).tz_localize(None).normalize().drop_duplicates().sort_values()
            if explicit_sessions.empty:
                raise ValueError("session_index must contain at least one session")
            explicit_sessions = pd.DatetimeIndex(explicit_sessions, name="date")
        self._session_index = explicit_sessions
        self._frames: dict[str, pd.DataFrame] = {
            sym: (
                normalize_frame(df, required_price_columns=self._required_price_columns)
                if normalize
                else df
            )
            for sym, df in frames.items()
        }
        self._frames = {sym: df for sym, df in self._frames.items() if not df.empty}
        if self._session_index is not None:
            # A canonical exchange calendar is part of the data generation.
            # Off-calendar prints must not become positional indicator bars.
            allowed = self._session_index
            self._frames = {
                sym: frame.loc[frame.index.intersection(allowed)]
                for sym, frame in self._frames.items()
            }
            self._frames = {sym: df for sym, df in self._frames.items() if not df.empty}
        if not self._frames:
            raise ValueError("OhlcvStore has no non-empty frames after normalisation")
        self._identity_by_symbol = {
            sym: self._identity_by_symbol[sym] for sym in self._frames
        }
        self._panels: dict[str, pd.DataFrame] = {}

    @property
    def symbols(self) -> list[str]:
        return sorted(self._frames)

    def __len__(self) -> int:
        return len(self._frames)

    def __contains__(self, symbol: object) -> bool:
        return symbol in self._frames

    @property
    def identity_by_symbol(self) -> dict[str, str]:
        """Stable price-lineage identity for each externally visible ticker."""
        return dict(self._identity_by_symbol)

    @property
    def data_quality(self) -> dict[str, dict[str, object]]:
        """Per-symbol normalisation/quarantine metadata."""
        return {
            symbol: dict(frame.attrs.get("data_quality", {}))
            for symbol, frame in self._frames.items()
        }

    def frame(self, symbol: str) -> pd.DataFrame:
        """Full history for ``symbol``. Raises KeyError if absent."""
        return self._frames[symbol]

    def panel(self, field: str = "close") -> pd.DataFrame:
        """Date x symbol panel for one OHLCV field (cached)."""
        if field not in OHLCV_COLUMNS:
            raise ValueError(f"unknown field {field!r}; expected one of {OHLCV_COLUMNS}")
        cached = self._panels.get(field)
        if cached is None:
            cached = pd.concat(
                {sym: df[field] for sym, df in self._frames.items()}, axis=1
            ).sort_index()
            cached.columns.name = "symbol"
            cached.index.name = "date"
            self._panels[field] = cached
        return cached

    def calendar(self, min_fraction: float = DEFAULT_SESSION_FRACTION) -> pd.DatetimeIndex:
        """Trading calendar: dates where enough symbols printed a bar.

        The fraction guard removes stub dates contributed by one or two symbols
        (the parquet's 2019 block, for example).
        """
        if not 0.0 < min_fraction <= 1.0:
            raise ValueError("min_fraction must be in (0, 1]")
        if self._session_index is not None:
            return self._session_index.copy()
        counts = self.panel("close").notna().sum(axis=1)
        threshold = max(1, int(np.ceil(min_fraction * len(self._frames))))
        return pd.DatetimeIndex(counts.index[counts >= threshold], name="date")

    def sessions(
        self,
        start: pd.Timestamp | str | None = None,
        end: pd.Timestamp | str | None = None,
        min_fraction: float = DEFAULT_SESSION_FRACTION,
    ) -> pd.DatetimeIndex:
        """Trading calendar restricted to ``[start, end]`` (inclusive)."""
        cal = self.calendar(min_fraction)
        if start is not None:
            cal = cal[cal >= pd.Timestamp(start)]
        if end is not None:
            cal = cal[cal <= pd.Timestamp(end)]
        return pd.DatetimeIndex(cal, name="date")

    def subset(self, symbols: Iterable[str]) -> "OhlcvStore":
        """New store containing only ``symbols`` that exist here."""
        wanted = [s for s in dict.fromkeys(symbols) if s in self._frames]
        if not wanted:
            raise KeyError("none of the requested symbols exist in this store")
        return OhlcvStore(
            {s: self._frames[s] for s in wanted},
            normalize=False,
            required_price_columns=self._required_price_columns,
            identity_by_symbol={s: self._identity_by_symbol[s] for s in wanted},
            session_index=self._session_index,
        )

    def truncate(self, end: pd.Timestamp | str) -> "OhlcvStore":
        """New store with every frame cut at ``end`` (inclusive)."""
        cut = pd.Timestamp(end)
        frames = {s: df.loc[:cut] for s, df in self._frames.items()}
        kept = {s: df for s, df in frames.items() if not df.empty}
        return OhlcvStore(
            kept,
            normalize=False,
            required_price_columns=self._required_price_columns,
            identity_by_symbol={s: self._identity_by_symbol[s] for s in kept},
            session_index=(
                self._session_index[self._session_index <= cut]
                if self._session_index is not None else None
            ),
        )


def load_ohlcv(
    symbols: Sequence[str] | None = None,
    start: pd.Timestamp | str | None = None,
    end: pd.Timestamp | str | None = None,
    path: Path = OHLCV_PARQUET,
    *,
    required_price_columns: Sequence[str] = PRICE_COLUMNS,
) -> OhlcvStore:
    """Load the consolidated daily parquet into an :class:`OhlcvStore`."""
    if not path.exists():
        raise FileNotFoundError(f"OHLCV parquet not found: {path}")
    cols = ["symbol", "date", *OHLCV_COLUMNS]
    raw = pd.read_parquet(path, columns=cols)
    raw["date"] = pd.to_datetime(raw["date"]).dt.normalize()
    if symbols is not None:
        wanted = set(symbols)
        raw = raw[raw["symbol"].isin(wanted)]
    if start is not None:
        raw = raw[raw["date"] >= pd.Timestamp(start)]
    if end is not None:
        raw = raw[raw["date"] <= pd.Timestamp(end)]
    if raw.empty:
        raise ValueError("no OHLCV rows matched the requested symbols/date range")
    raw = raw.sort_values(["symbol", "date"])
    frames: dict[str, pd.DataFrame] = {}
    for sym, group in raw.groupby("symbol", sort=True):
        frames[str(sym)] = group.set_index("date")[list(OHLCV_COLUMNS)]
    return OhlcvStore(frames, required_price_columns=required_price_columns)


def load_ohlcv_csv(
    symbols: Sequence[str],
    start: pd.Timestamp | str | None = None,
    end: pd.Timestamp | str | None = None,
    directory: Path = EQUITIES_CSV_DIR,
    *,
    required_price_columns: Sequence[str] = PRICE_COLUMNS,
) -> OhlcvStore:
    """Load specific symbols from ``data/equities_csv`` (long history, no PIT)."""
    frames: dict[str, pd.DataFrame] = {}
    pit_source = is_pit_price_directory(directory)
    cache: dict[str, pd.DataFrame] = {}
    identities: dict[str, str] = {}
    for sym in dict.fromkeys(symbols):
        price_symbol = resolve_pit_price_symbol(sym, directory) if pit_source else str(sym)
        csv = directory / f"{price_symbol}.csv"
        if not csv.exists():
            continue
        if price_symbol not in cache:
            cache[price_symbol] = pd.read_csv(csv, parse_dates=["date"]).set_index("date")
        df = cache[price_symbol].copy()
        if start is not None:
            df = df.loc[pd.Timestamp(start) :]
        if end is not None:
            df = df.loc[: pd.Timestamp(end)]
        if not df.empty:
            if pit_source:
                df = apply_canonical_pit_patches(
                    df, requested_symbol=str(sym), price_symbol=price_symbol
                )
            frames[str(sym)] = df
            identities[str(sym)] = price_symbol
    if not frames:
        raise ValueError(f"no CSVs found for the requested symbols under {directory}")
    return OhlcvStore(
        frames,
        required_price_columns=required_price_columns,
        identity_by_symbol=identities,
    )


def available_csv_symbols(directory: Path = EQUITIES_CSV_DIR) -> list[str]:
    """Symbols with a per-symbol CSV on disk."""
    return sorted(p.stem for p in directory.glob("*.csv"))


def load_symbol_meta(path: Path = SYMBOLS_PARQUET) -> pd.DataFrame:
    """Watchlist metadata indexed by symbol (name, market cap, security id...)."""
    if not path.exists():
        raise FileNotFoundError(f"symbols parquet not found: {path}")
    meta = pd.read_parquet(path)
    return meta.drop_duplicates("symbol").set_index("symbol").sort_index()


def canonical_index_asset_name(name: str) -> str:
    """Resolve a public index/ETF label to its canonical parquet key."""
    normalized = str(name).strip().upper()
    if not normalized:
        raise ValueError("index/asset name must not be empty")
    return INDEX_ASSET_ALIASES.get(normalized, normalized)


def load_index_asset(
    name: str,
    start: pd.Timestamp | str | None = None,
    end: pd.Timestamp | str | None = None,
    *,
    path: Path = INDEX_ASSET_PARQUET,
    required_price_columns: Sequence[str] = ("close",),
) -> pd.DataFrame:
    """Load one canonical index or tradable ETF from ``indices.parquet``.

    No date is synthesized: in particular, an ETF remains absent before its
    actual inception. Close-only official backcasts are retained for consumers
    that require only ``close``; an intraday consumer can pass
    ``required_price_columns=("open", "high", "low", "close")`` and unusable
    close-only rows will be rejected by normalisation.
    """
    source = Path(path).expanduser()
    if not source.exists():
        raise FileNotFoundError(f"canonical index/asset parquet not found: {source}")
    canonical = canonical_index_asset_name(name)
    columns = ["index_name", "date", *OHLCV_COLUMNS]
    try:
        raw = pd.read_parquet(
            source,
            columns=columns,
            filters=[("index_name", "==", canonical)],
        )
    except (TypeError, ValueError):
        # Some non-pyarrow engines do not implement predicate filters. Retain
        # correctness, at the cost of reading the compact index table once.
        raw = pd.read_parquet(source, columns=columns)
        raw = raw[raw["index_name"].astype(str).eq(canonical)]
    if raw.empty:
        available = ", ".join(available_indices(path=source))
        raise KeyError(
            f"index/asset {name!r} (canonical {canonical!r}) not found in {source}; "
            f"available: {available}"
        )
    raw["date"] = pd.to_datetime(raw["date"], errors="coerce").dt.tz_localize(None).dt.normalize()
    if raw["date"].isna().any():
        raise ValueError(f"{source}: {canonical} contains unparseable dates")
    if raw["date"].duplicated().any():
        count = int(raw["date"].duplicated(keep=False).sum())
        raise ValueError(f"{source}: {canonical} contains {count} rows on duplicate dates")
    if start is not None:
        raw = raw[raw["date"] >= pd.Timestamp(start).tz_localize(None).normalize()]
    if end is not None:
        raw = raw[raw["date"] <= pd.Timestamp(end).tz_localize(None).normalize()]
    if raw.empty:
        raise ValueError(f"no {canonical} rows in requested date range")
    out = normalize_frame(
        raw.set_index("date")[list(OHLCV_COLUMNS)],
        required_price_columns=required_price_columns,
    )
    if out.empty:
        raise ValueError(
            f"{canonical} has no rows satisfying required price fields "
            f"{tuple(required_price_columns)}"
        )
    out.attrs.update(
        {
            "canonical_price_source": str(source),
            "requested_index_asset": str(name),
            "index_asset_name": canonical,
        }
    )
    return out


def _load_legacy_index_csv(name: str, directory: Path) -> pd.DataFrame:
    """Explicit compatibility loader for generated/per-test index CSVs."""
    csv = Path(directory) / f"{name.upper()}.csv"
    if not csv.exists():
        available = ", ".join(sorted(p.stem for p in directory.glob("*.csv")))
        raise FileNotFoundError(f"index {name!r} not found. available: {available}")
    df = pd.read_csv(csv, parse_dates=["date"]).set_index("date").sort_index()
    df = df[~df.index.duplicated(keep="last")]
    for col in df.columns:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    out = df.dropna(subset=["close"])
    out.attrs["legacy_price_source"] = str(csv)
    return out


def load_index(name: str, directory: Path | None = None) -> pd.DataFrame:
    """Load an index from the canonical parquet by default.

    Passing ``directory`` is an explicitly labelled legacy compatibility mode
    for isolated tests or generated CSV consumers. Runtime callers should not
    pass it.
    """
    if directory is not None:
        return _load_legacy_index_csv(name, Path(directory))
    return load_index_asset(name)


def available_indices(
    directory: Path | None = None,
    *,
    path: Path = INDEX_ASSET_PARQUET,
) -> list[str]:
    """Canonical parquet keys, or legacy CSV stems when ``directory`` is explicit."""
    if directory is not None:
        return sorted(p.stem for p in Path(directory).glob("*.csv"))
    source = Path(path)
    if not source.exists():
        return []
    names = pd.read_parquet(source, columns=["index_name"])["index_name"]
    return sorted(names.dropna().astype(str).unique().tolist())


class PitMembership:
    """Point-in-time Nifty 500 membership from dated entry/exit intervals.

    Membership is treated as half-open ``[entry_date, exit_date)``: a name is
    not a member on its exit date. A missing exit date means still a member.
    """

    def __init__(self, intervals: pd.DataFrame) -> None:
        required = {"symbol", "entry_date", "exit_date"}
        missing = required - set(intervals.columns)
        if missing:
            raise ValueError(f"membership intervals missing columns: {sorted(missing)}")
        df = intervals.loc[:, ["symbol", "entry_date", "exit_date"]].copy()
        df["symbol"] = df["symbol"].astype(str)
        df["entry_date"] = pd.to_datetime(df["entry_date"]).dt.normalize()
        df["exit_date"] = pd.to_datetime(df["exit_date"]).dt.normalize()
        df = df.dropna(subset=["entry_date"]).sort_values(["symbol", "entry_date"])
        self._intervals = df.reset_index(drop=True)
        self._far_future = pd.Timestamp("2262-04-10")  # datetime64[ns] max-ish sentinel
        self._by_symbol: dict[str, list[tuple[pd.Timestamp, pd.Timestamp]]] = {}
        for sym, group in self._intervals.groupby("symbol", sort=False):
            self._by_symbol[str(sym)] = [
                (row.entry_date, self._far_future if pd.isna(row.exit_date) else row.exit_date)
                for row in group.itertuples()
            ]

    @property
    def intervals(self) -> pd.DataFrame:
        return self._intervals

    @property
    def symbols(self) -> list[str]:
        return sorted(self._by_symbol)

    def in_universe(
        self, symbol: str, date: pd.Timestamp | str | Sequence[pd.Timestamp]
    ) -> bool | np.ndarray:
        """Membership test for one symbol. Scalar in, bool out; array in, array out."""
        spans = self._by_symbol.get(symbol)
        if np.isscalar(date) or isinstance(date, pd.Timestamp):
            ts = pd.Timestamp(date)  # type: ignore[arg-type]
            if not spans:
                return False
            return any(lo <= ts < hi for lo, hi in spans)
        dates = pd.DatetimeIndex(pd.to_datetime(pd.Series(list(date))))
        out = np.zeros(len(dates), dtype=bool)
        if not spans:
            return out
        values = dates.values
        for lo, hi in spans:
            out |= (values >= lo.to_datetime64()) & (values < hi.to_datetime64())
        return out

    def members_on(self, date: pd.Timestamp | str) -> set[str]:
        """Set of symbols that were members on ``date``."""
        ts = pd.Timestamp(date)
        return {
            sym
            for sym, spans in self._by_symbol.items()
            if any(lo <= ts < hi for lo, hi in spans)
        }

    def mask(self, dates: pd.DatetimeIndex, symbols: Sequence[str]) -> pd.DataFrame:
        """Vectorised date x symbol boolean membership mask."""
        idx = pd.DatetimeIndex(dates)
        cols = list(dict.fromkeys(symbols))
        out = pd.DataFrame(False, index=idx, columns=cols)
        values = idx.values
        for sym in cols:
            spans = self._by_symbol.get(sym)
            if not spans:
                continue
            flag = np.zeros(len(idx), dtype=bool)
            for lo, hi in spans:
                flag |= (values >= lo.to_datetime64()) & (values < hi.to_datetime64())
            out[sym] = flag
        out.index.name = "date"
        out.columns.name = "symbol"
        return out


def load_pit_membership(path: Path = PIT_MEMBERSHIP_PARQUET) -> PitMembership:
    """Load generation-bound official Nifty-500 membership intervals.

    The canonical parquet already contains the provenance-kept official patches.
    Passing the frozen source CSV explicitly remains available for diagnostics;
    only that legacy path applies the patch ledger at load time.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"PIT membership file not found: {path}")
    intervals = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)
    if path.expanduser().resolve() == PIT_MEMBERSHIP_CSV.resolve():
        intervals = apply_official_pit_membership_patches(intervals)
    return PitMembership(intervals)


GLITCH_JUMP_THRESHOLD: Final[float] = 0.50
GLITCH_COLUMNS: Final[tuple[str, ...]] = (
    "symbol",
    "max_abs_1d_move_pct",
    "glitch_date",
    "n_jumps",
)


def _scale_glitch_events(
    store: OhlcvStore,
    start: pd.Timestamp | str | None,
    end: pd.Timestamp | str | None,
    threshold: float,
) -> pd.DataFrame:
    """Detected jump events, separated from the policy that consumes them."""
    if threshold <= 0.0:
        raise ValueError("threshold must be > 0")
    rows: list[dict[str, object]] = []
    for symbol in store.symbols:
        close = store.frame(symbol)["close"]
        if start is not None:
            close = close.loc[pd.Timestamp(start) :]
        if end is not None:
            close = close.loc[: pd.Timestamp(end)]
        if len(close) < 2:
            continue
        moves = close.pct_change(fill_method=None).abs().dropna()
        if moves.empty:
            continue
        peak = float(moves.max())
        if peak <= threshold:
            continue
        rows.append(
            {
                "symbol": symbol,
                "max_abs_1d_move_pct": peak * 100.0,
                "glitch_date": str(pd.Timestamp(moves.idxmax()).date()),
                "n_jumps": int((moves > threshold).sum()),
            }
        )
    out = pd.DataFrame(rows, columns=list(GLITCH_COLUMNS))
    if out.empty:
        return out
    return out.sort_values("max_abs_1d_move_pct", ascending=False).reset_index(drop=True)


def find_scale_glitches(
    store: OhlcvStore,
    start: pd.Timestamp | str | None = None,
    end: pd.Timestamp | str | None = None,
    threshold: float = GLITCH_JUMP_THRESHOLD,
    *,
    allow_noncausal: bool = False,
) -> pd.DataFrame:
    """Symbols whose largest absolute one-day close move exceeds ``threshold``.

    This is the price-scale sanity check from
    ``scanners/engine/backtest_momentum_entry_scanners.py::has_scale_glitch``,
    reimplemented here so this package keeps no cross-package imports. A >50%
    single-session move in an Indian large/mid-cap is almost always an
    unadjusted split or bonus rather than a real return, and it both fabricates
    breakout signals and corrupts every trailing average that spans it.

    The scan covers the whole requested window, so excluding its output from a
    backtest is forward-looking: a symbol would be removed before a later jump
    occurred.  It therefore fails closed by default.  ``allow_noncausal=True``
    is reserved for an explicitly labelled diagnostic; repair the canonical
    price source instead of using this output as a trading-universe filter.

    Returns one row per offending symbol (empty frame with the same columns when
    nothing trips), sorted by move size descending.
    """
    if not allow_noncausal:
        raise ValueError(
            "whole-window glitch exclusion is noncausal because it removes a symbol "
            "before a future jump occurs; repair the price source instead, or pass "
            "allow_noncausal=True for an explicitly labelled diagnostic only"
        )
    return _scale_glitch_events(store, start, end, threshold)


def causal_scale_glitch_mask(
    store: OhlcvStore,
    threshold: float = GLITCH_JUMP_THRESHOLD,
) -> pd.DataFrame:
    """Date-local eligibility: quarantine a symbol only once its jump is known.

    A jump printed at the close of session ``t`` is available to a strategy
    deciding at that close, so the symbol is false on ``t`` and every later
    session. Earlier rows remain true. Building the mask on a longer store must
    therefore leave every already-observed prefix byte-for-byte unchanged.
    """
    if threshold <= 0.0:
        raise ValueError("threshold must be > 0")
    calendar = store.calendar()
    mask = pd.DataFrame(True, index=calendar, columns=store.symbols, dtype=bool)
    for symbol in store.symbols:
        close = store.frame(symbol)["close"]
        moves = close.pct_change(fill_method=None).abs().dropna()
        bad = moves[moves > threshold]
        if bad.empty:
            continue
        first_known = pd.Timestamp(bad.index[0])
        mask.loc[mask.index >= first_known, symbol] = False
    mask.index.name = "date"
    mask.columns.name = "symbol"
    return mask


@dataclass(frozen=True)
class UniverseSpec:
    """Declarative eligibility rules evaluated with data through date ``t`` only."""

    pit_nifty500: bool = False
    min_turnover_cr: float = 0.0
    turnover_window: int = 20
    min_history_days: int = 0
    symbols: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        if self.min_turnover_cr < 0.0:
            raise ValueError("min_turnover_cr must be >= 0")
        if self.turnover_window < 1:
            raise ValueError("turnover_window must be >= 1")
        if self.min_history_days < 0:
            raise ValueError("min_history_days must be >= 0")

    @property
    def label(self) -> str:
        parts: list[str] = ["pit_nifty500" if self.pit_nifty500 else "full_watchlist"]
        if self.min_turnover_cr > 0.0:
            parts.append(f"turnover>={self.min_turnover_cr:g}cr/{self.turnover_window}d")
        if self.min_history_days:
            parts.append(f"history>={self.min_history_days}d")
        if self.symbols is not None:
            parts.append(f"symbols={len(self.symbols)}")
        return ";".join(parts)


class Universe:
    """Per-date eligibility, precomputed from causal (trailing) statistics."""

    def __init__(
        self,
        store: OhlcvStore,
        spec: UniverseSpec = UniverseSpec(),
        membership: PitMembership | None = None,
    ) -> None:
        if spec.pit_nifty500 and membership is None:
            membership = load_pit_membership()
        self._spec = spec
        close = store.panel("close")
        if spec.symbols is not None:
            keep = [s for s in close.columns if s in set(spec.symbols)]
            if not keep:
                raise ValueError("UniverseSpec.symbols excluded every symbol in the store")
            close = close[keep]
        eligible = close.notna()
        if spec.min_history_days:
            eligible &= close.notna().cumsum() >= spec.min_history_days
        if spec.min_turnover_cr > 0.0:
            volume = store.panel("volume")[close.columns]
            turnover = (close * volume) / _CRORE
            # Gap-tolerant: requiring a full window would NaN-poison the average
            # for a whole window after every interior hole in the panel (there
            # are ~11k of them), silently making liquid names ineligible.
            min_periods = max(2, spec.turnover_window // 2)
            median = turnover.rolling(spec.turnover_window, min_periods=min_periods).median()
            eligible &= median >= spec.min_turnover_cr
        if spec.pit_nifty500:
            assert membership is not None  # narrowed by the guard above
            eligible &= membership.mask(close.index, list(close.columns))
        # Entity-stitched stores deliberately expose each historical label over
        # the complete lineage so indicators are continuous across a rename.
        # At this generic layer those unmasked aliases can overlap. A concrete
        # membership universe must select the date-active label and assert
        # entity uniqueness after applying its own mask.
        self._eligible = eligible

    @property
    def spec(self) -> UniverseSpec:
        return self._spec

    @property
    def label(self) -> str:
        return self._spec.label

    @property
    def eligible_panel(self) -> pd.DataFrame:
        """Date x symbol boolean eligibility panel."""
        return self._eligible

    def eligible_on(self, date: pd.Timestamp | str) -> list[str]:
        """Symbols eligible on ``date`` (empty if the date is not in the panel)."""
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
        """Drop signal rows whose symbol was not eligible on its signal date."""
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


class CausalGlitchUniverse:
    """Apply a date-local scale-glitch quarantine to any universe gate.

    The wrapped universe remains unchanged before a symbol's first observed
    jump. This is intentionally a gate, not ``store.subset(...)``: removing the
    frame would erase the symbol from training periods and folds that precede a
    future data defect.
    """

    def __init__(
        self,
        base: object,
        store: OhlcvStore,
        threshold: float = GLITCH_JUMP_THRESHOLD,
    ) -> None:
        panel = getattr(base, "eligible_panel", None)
        if not isinstance(panel, pd.DataFrame):
            raise TypeError("causal glitch filter needs a universe with eligible_panel")
        causal = causal_scale_glitch_mask(store, threshold).reindex(
            index=panel.index, columns=panel.columns, fill_value=False
        )
        self._base = base
        self._threshold = float(threshold)
        self._eligible = panel.astype(bool) & causal
        events = _scale_glitch_events(store, None, None, threshold)
        first_dates: dict[str, str] = {}
        for symbol in events["symbol"].astype(str):
            moves = store.frame(symbol)["close"].pct_change(fill_method=None).abs().dropna()
            first_dates[symbol] = str(pd.Timestamp(moves[moves > threshold].index[0]).date())
        events = events[events["symbol"].isin(panel.columns)].reset_index(drop=True)
        events["quarantine_date"] = events["symbol"].astype(str).map(first_dates)
        self._events = events

    @property
    def spec(self):
        return getattr(self._base, "spec")

    @property
    def label(self) -> str:
        return f"{getattr(self._base, 'label')};causal_glitch>{self._threshold * 100:g}%"

    @property
    def eligible_panel(self) -> pd.DataFrame:
        return self._eligible

    @property
    def glitch_events(self) -> pd.DataFrame:
        """Reporting only; event dates never become a whole-window exclusion."""
        return self._events.copy()

    @property
    def glitch_threshold(self) -> float:
        return self._threshold

    def eligible_on(self, date: pd.Timestamp | str) -> list[str]:
        ts = pd.Timestamp(date)
        if ts not in self._eligible.index:
            return []
        row = self._eligible.loc[ts]
        return [str(symbol) for symbol in row.index[row.to_numpy()]]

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


CA_RISK_POLICY_KNOWN_ONLY: Final[str] = "known_only"
CA_RISK_POLICY_ALL_FLAGGED: Final[str] = "all_flagged"
CA_RISK_POLICIES: Final[frozenset[str]] = frozenset(
    {CA_RISK_POLICY_KNOWN_ONLY, CA_RISK_POLICY_ALL_FLAGGED}
)
CA_RISK_REQUIRED_COLUMNS: Final[frozenset[str]] = frozenset(
    {
        "symbol",
        "entity_id",
        "date",
        "quarantine_through",
        "quarantine_sessions",
        "risk_class",
        "enforced_by_default",
        "evidence",
        "source_ledger",
    }
)


def load_ca_risk_events(path: Path) -> pd.DataFrame:
    """Load and validate the no-fabrication corporate-action risk ledger."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"corporate-action risk ledger not found: {path}")
    events = pd.read_csv(path)
    missing = CA_RISK_REQUIRED_COLUMNS.difference(events.columns)
    if missing:
        raise ValueError(f"{path.name} missing required columns: {sorted(missing)}")
    events = events.copy()
    for column in ("date", "quarantine_through"):
        events[column] = pd.to_datetime(events[column], errors="coerce").dt.normalize()
    if events[["date", "quarantine_through"]].isna().any().any():
        raise ValueError(f"{path.name} contains missing or malformed dates")
    if (events["quarantine_through"] < events["date"]).any():
        raise ValueError(f"{path.name} contains an inverted quarantine interval")
    sessions = pd.to_numeric(events["quarantine_sessions"], errors="coerce")
    if sessions.isna().any() or (sessions < 1).any():
        raise ValueError(f"{path.name} contains invalid quarantine_sessions")
    events["quarantine_sessions"] = sessions.astype(int)
    truth = events["enforced_by_default"].astype(str).str.strip().str.lower()
    if not truth.isin({"true", "false", "1", "0"}).all():
        raise ValueError(f"{path.name} contains invalid enforced_by_default values")
    events["enforced_by_default"] = truth.isin({"true", "1"})
    for column in ("symbol", "entity_id", "risk_class", "evidence", "source_ledger"):
        values = events[column].astype(str).str.strip()
        if values.isin({"", "nan", "None"}).any():
            raise ValueError(f"{path.name} contains blank {column}")
        events[column] = values
    if events.duplicated(["entity_id", "date"]).any():
        raise ValueError(f"{path.name} contains duplicate entity/date rows")
    return events.sort_values(["date", "entity_id"], kind="stable").reset_index(drop=True)


class CorporateActionRiskUniverse:
    """Date-local quarantine for unresolved corporate-action scale events.

    ``known_only`` applies only the manually reviewed unresolved/refused rows.
    ``all_flagged`` additionally applies the deliberately broad pre-2010
    residual-move sensitivity set.  Both policies begin at the observed event;
    neither removes a symbol from an earlier fold because of future knowledge.
    """

    def __init__(
        self,
        base: object,
        store: OhlcvStore,
        events: pd.DataFrame,
        policy: str = CA_RISK_POLICY_KNOWN_ONLY,
    ) -> None:
        if policy not in CA_RISK_POLICIES:
            raise ValueError(
                f"unknown corporate-action risk policy {policy!r}; "
                f"expected one of {sorted(CA_RISK_POLICIES)}"
            )
        panel = getattr(base, "eligible_panel", None)
        if not isinstance(panel, pd.DataFrame):
            raise TypeError("corporate-action risk gate needs a universe with eligible_panel")
        missing = CA_RISK_REQUIRED_COLUMNS.difference(events.columns)
        if missing:
            raise ValueError(f"corporate-action risk events missing columns: {sorted(missing)}")
        selected = events.copy()
        if policy == CA_RISK_POLICY_KNOWN_ONLY:
            selected = selected[selected["enforced_by_default"].astype(bool)]

        eligible = panel.astype(bool).copy()
        identities = store.identity_by_symbol
        symbols_by_entity: dict[str, list[str]] = {}
        for symbol in eligible.columns:
            entity = str(identities.get(str(symbol), str(symbol)))
            symbols_by_entity.setdefault(entity, []).append(str(symbol))

        applied: list[dict[str, object]] = []
        for row in selected.itertuples(index=False):
            start = pd.Timestamp(row.date).normalize()
            end = pd.Timestamp(row.quarantine_through).normalize()
            runtime_symbols = symbols_by_entity.get(str(row.entity_id), [])
            if not runtime_symbols and str(row.symbol) in eligible.columns:
                runtime_symbols = [str(row.symbol)]
            if not runtime_symbols or end < eligible.index[0] or start > eligible.index[-1]:
                continue
            for symbol in runtime_symbols:
                eligible.loc[(eligible.index >= start) & (eligible.index <= end), symbol] = False
            record = {column: getattr(row, column) for column in events.columns}
            record["runtime_symbols"] = ",".join(runtime_symbols)
            applied.append(record)

        self._base = base
        self._policy = policy
        self._eligible = eligible
        self._events = pd.DataFrame(applied)

    @property
    def spec(self):
        return getattr(self._base, "spec")

    @property
    def label(self) -> str:
        return f"{getattr(self._base, 'label')};ca_risk={self._policy}"

    @property
    def eligible_panel(self) -> pd.DataFrame:
        return self._eligible

    @property
    def ca_risk_policy(self) -> str:
        return self._policy

    @property
    def ca_risk_events(self) -> pd.DataFrame:
        return self._events.copy()

    def forced_exit_dates(
        self,
        sessions: pd.DatetimeIndex,
        identity_by_symbol: dict[str, str],
    ) -> dict[str, tuple[pd.Timestamp, ...]]:
        """First executable session strictly after each known risk event.

        The event is learned only after its session's close, so a held position
        cannot be sold on that close.  Mapping by entity keeps rename lineages
        on one ownership key.  Sensitivity-only events are included only when
        this gate was constructed with ``all_flagged``.
        """
        calendar = pd.DatetimeIndex(sessions).normalize().unique().sort_values()
        out: dict[str, list[pd.Timestamp]] = {}
        if self._events.empty:
            return out
        available_entities = set(identity_by_symbol.values()) | set(identity_by_symbol)
        for row in self._events.itertuples(index=False):
            entity = str(row.entity_id)
            if entity not in available_entities:
                continue
            event = pd.Timestamp(row.date).normalize()
            later = calendar[calendar > event]
            if len(later):
                out.setdefault(entity, []).append(pd.Timestamp(later[0]))
        return {
            entity: tuple(sorted(set(dates))) for entity, dates in out.items()
        }

    def eligible_on(self, date: pd.Timestamp | str) -> list[str]:
        ts = pd.Timestamp(date)
        if ts not in self._eligible.index:
            return []
        row = self._eligible.loc[ts]
        return [str(symbol) for symbol in row.index[row.to_numpy()]]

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

    def __getattr__(self, name: str):
        """Preserve optional all-market metadata such as bands and identity."""
        return getattr(self._base, name)
