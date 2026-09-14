"""OHLCV validation helpers."""

from __future__ import annotations

import logging
import os

import pandas as pd

logger = logging.getLogger(__name__)

_MIN_BARS_FULL: int = 100
_LIMITED_HISTORY_THRESHOLD: int = 200
_MAX_CONSECUTIVE_NULLS: int = 5
_EXTREME_RETURN_PCT: float = 50.0
_REQUIRED_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close", "adj_close", "volume")
_PRICE_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close", "adj_close")
_PROVIDER_METADATA_COLUMNS: tuple[str, ...] = (
    "provider",
    "fetched_at",
    "quality_status",
    "quality_notes",
)
_SECRET_METADATA_MARKERS: tuple[str, ...] = (
    "access-token",
    "authorization",
    "bearer ",
    "dhan_access_token",
)


def data_quality_for(df: pd.DataFrame | None) -> str:
    """Return a quality tag based on bar count.

    Returns:
        ``"empty"`` if the frame is None/empty,
        ``"limited_history"`` if fewer than 200 bars (but at least the minimum
        needed to compute trailing indicators),
        ``"ok"`` otherwise.
    """
    if df is None or df.empty:
        return "empty"
    if len(df) < _LIMITED_HISTORY_THRESHOLD:
        return "limited_history"
    return "ok"


def validate_ohlcv(
    df: pd.DataFrame,
    *,
    incremental: bool = False,
) -> tuple[bool, list[str]]:
    """Validate an OHLCV frame.

    Args:
        df: Frame indexed by date with columns including ``close`` and ``volume``.
        incremental: When True, skip the minimum-bar requirement (the frame is
            expected to be a small window).

    Returns:
        ``(ok, warnings)``. Warnings are non-fatal; ``ok`` is False if any check
        failed hard (insufficient bars, too many consecutive nulls).
    """
    warnings: list[str] = []
    if df is None or df.empty:
        return False, ["empty frame"]

    missing = [column for column in _REQUIRED_COLUMNS if column not in df.columns]
    if missing:
        return False, [f"missing required columns: {missing}"]

    provider_metadata_error = _provider_metadata_error(df)
    if provider_metadata_error is not None:
        return False, [provider_metadata_error]

    if not isinstance(df.index, pd.DatetimeIndex):
        coerced_index = pd.to_datetime(df.index, errors="coerce")
        if coerced_index.isna().any():
            return False, ["index contains non-date values"]
    elif df.index.isna().any():
        return False, ["index contains null dates"]
    if df.index.has_duplicates:
        return False, ["duplicate dates in OHLCV frame"]
    if not df.index.is_monotonic_increasing:
        warnings.append("dates are not sorted ascending")

    # Bar count.
    if not incremental and len(df) < _MIN_BARS_FULL:
        return False, [f"only {len(df)} bars, need >= {_MIN_BARS_FULL}"]
    if not incremental and len(df) < _LIMITED_HISTORY_THRESHOLD:
        warnings.append(
            f"limited_history: only {len(df)} bars (< {_LIMITED_HISTORY_THRESHOLD}); "
            f"long-window indicators (sma_200, ema_200, 52w_*, atr_percentile) "
            f"will be NaN until more history accrues"
        )

    numeric: dict[str, pd.Series] = {}
    for column in _PRICE_COLUMNS:
        numeric[column] = pd.to_numeric(df[column], errors="coerce")
        if numeric[column].isna().any():
            bad = int(numeric[column].isna().sum())
            return False, [f"{bad} non-numeric/null values in {column}"]
        if (numeric[column] <= 0).any():
            bad = int((numeric[column] <= 0).sum())
            return False, [f"{bad} non-positive values in {column}"]

    volume = pd.to_numeric(df["volume"], errors="coerce")
    if volume.isna().any():
        bad = int(volume.isna().sum())
        return False, [f"{bad} non-numeric/null values in volume"]
    if (volume < 0).any():
        bad = int((volume < 0).sum())
        return False, [f"{bad} negative values in volume"]
    if (volume == 0).any():
        warnings.append(f"{int((volume == 0).sum())} zero-volume rows")

    high_floor = pd.concat(
        [numeric["open"], numeric["low"], numeric["close"]], axis=1
    ).max(axis=1)
    low_ceiling = pd.concat(
        [numeric["open"], numeric["high"], numeric["close"]], axis=1
    ).min(axis=1)
    bad_high = numeric["high"] < high_floor
    if bad_high.any():
        return False, [f"{int(bad_high.sum())} rows where high is below open/low/close"]
    bad_low = numeric["low"] > low_ceiling
    if bad_low.any():
        return False, [f"{int(bad_low.sum())} rows where low is above open/high/close"]

    # Consecutive nulls in close.
    close_isna = numeric["close"].isna().to_numpy()
    max_run = 0
    run = 0
    for is_null in close_isna:
        if is_null:
            run += 1
            max_run = max(max_run, run)
        else:
            run = 0
    if max_run > _MAX_CONSECUTIVE_NULLS:
        return False, [f"{max_run} consecutive nulls in close exceeds {_MAX_CONSECUTIVE_NULLS}"]

    # Flag extreme single-day returns (do NOT drop).
    if "close" in df.columns and len(df) > 1:
        rets = numeric["close"].pct_change().abs() * 100.0
        extreme_dates = rets.index[rets > _EXTREME_RETURN_PCT].tolist()
        if extreme_dates:
            warnings.append(
                f"{len(extreme_dates)} bars with |return| > {_EXTREME_RETURN_PCT}%: "
                f"{[str(d.date()) if hasattr(d, 'date') else str(d) for d in extreme_dates[:5]]}"
            )

    return True, warnings


def _provider_metadata_error(df: pd.DataFrame) -> str | None:
    present = [column for column in _PROVIDER_METADATA_COLUMNS if column in df.columns]
    if not present:
        return None

    missing = [column for column in _PROVIDER_METADATA_COLUMNS if column not in df.columns]
    if missing:
        return f"incomplete provider metadata columns: {missing}"

    provider = df["provider"].astype("string").str.strip()
    if provider.isna().any() or (provider == "").any():
        return "provider metadata contains empty provider values"

    quality_status = df["quality_status"].astype("string").str.strip()
    if quality_status.isna().any() or (quality_status == "").any():
        return "provider metadata contains empty quality_status values"

    fetched_at = pd.to_datetime(df["fetched_at"], errors="coerce")
    if fetched_at.isna().any():
        return "provider metadata contains invalid fetched_at values"

    for column in ("provider", "quality_status", "quality_notes"):
        values = df[column].dropna().astype(str)
        if _contains_secret_material(values):
            return f"provider metadata in {column} appears to contain secret material"
    return None


def _contains_secret_material(values: pd.Series) -> bool:
    token = os.environ.get("DHAN_ACCESS_TOKEN")
    for value in values:
        lowered = value.lower()
        if any(marker in lowered for marker in _SECRET_METADATA_MARKERS):
            return True
        if token and token in value:
            return True
    return False


def clean_ohlcv(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Drop zero-volume days and return the cleaned frame plus a warning list."""
    warnings: list[str] = []
    if df is None or df.empty:
        return df, warnings

    cleaned = df.copy()
    if "volume" in cleaned.columns:
        zero_mask = cleaned["volume"].fillna(0) == 0
        n_zero = int(zero_mask.sum())
        if n_zero > 0:
            warnings.append(f"dropped {n_zero} zero-volume rows")
            cleaned = cleaned[~zero_mask]
    return cleaned, warnings
