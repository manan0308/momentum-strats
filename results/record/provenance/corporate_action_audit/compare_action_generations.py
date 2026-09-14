#!/usr/bin/env python3
"""Compare the pre-audit and post-audit action sets on the protected WF window."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[4]
PIPELINE = REPO / "data" / "94-26 backtest data" / "pipeline"
sys.path.insert(0, str(PIPELINE))

import apply_official_ca_fixes as AOF  # noqa: E402

START = pd.Timestamp("2014-01-01")
END = pd.Timestamp("2026-07-24")
REVIEW_REMOVALS = {
    "COREPROTEC", "UNITECH", "PIRGLASS", "WEIZMANIND", "GTL",
    "COREEDUTEC", "FINANTECH", "FOURSOFT",
}


def action_sets() -> tuple[pd.DataFrame, pd.DataFrame]:
    qc = AOF.load_qc_module()
    round1 = AOF.load_round1_actions(qc)
    official = pd.read_csv(AOF.FIXES, parse_dates=["date"])
    sub40_path = AOF.DB / "all_market_ca_fixes_sub40.csv"
    sub40 = pd.read_csv(sub40_path, parse_dates=["date"])
    current_fixes = pd.concat([official, sub40], ignore_index=True).drop_duplicates(
        ["symbol", "date"], keep="last"
    )
    current = AOF.compose_actions(round1, current_fixes)

    new_removals = {
        (s, pd.Timestamp(d))
        for s, d, _ in AOF.FORCED_REMOVALS
        if s in REVIEW_REMOVALS
    }
    new_verifications = {
        (s, pd.Timestamp(d)) for s, d, *_ in AOF.MANUALLY_VERIFIED_ACTIONS
    }
    new_official_keys = new_removals | new_verifications
    old_official = official[
        [(s, d) not in new_official_keys for s, d in zip(official["symbol"], official["date"])]
    ]
    old_sub40 = sub40[
        ~(
            sub40["symbol"].eq("HARDWYN")
            & sub40["date"].eq(pd.Timestamp("2026-07-28"))
        )
    ]
    old_fixes = pd.concat([old_official, old_sub40], ignore_index=True).drop_duplicates(
        ["symbol", "date"], keep="last"
    )
    old = AOF.compose_actions(round1, old_fixes)
    return old, current


def factors_for(frame: pd.DataFrame, actions: pd.DataFrame) -> np.ndarray:
    """Cumulative factor strictly after each row, including post-window actions."""
    factors = np.ones(len(frame), dtype="float64")
    for symbol, positions in frame.groupby("symbol", sort=False).groups.items():
        action = actions[actions["symbol"].eq(symbol)].sort_values("date")
        if action.empty:
            continue
        action_dates = action["date"].to_numpy(dtype="datetime64[ns]")
        action_factors = action["implied_factor"].to_numpy(dtype="float64")
        suffix = np.cumprod(action_factors[::-1])[::-1]
        dates = frame.loc[positions, "date"].to_numpy(dtype="datetime64[ns]")
        offsets = np.searchsorted(action_dates, dates, side="right")
        values = np.ones(len(offsets), dtype="float64")
        has_future = offsets < len(action_factors)
        values[has_future] = suffix[offsets[has_future]]
        factors[np.asarray(positions)] = values
    return factors


def feature_frame(raw: pd.DataFrame, factors: np.ndarray) -> pd.DataFrame:
    """Scale-free fields that drive returns/ranks; rounded past FP-order noise."""
    adjusted = {}
    for column in ("open", "high", "low", "close", "last", "prev_close", "vwap"):
        adjusted[column] = raw[column].to_numpy(dtype="float64") / factors
    volume = raw["volume"].to_numpy(dtype="float64") * factors
    delivery = raw["deliv_qty"].to_numpy(dtype="float64") * factors
    previous = adjusted["prev_close"]

    out = raw[["date", "symbol", "series", "isin"]].copy()
    for column in ("open", "high", "low", "close", "last", "vwap"):
        out[f"{column}_over_prev_close"] = np.round(adjusted[column] / previous, 12)
    out["delivery_over_volume"] = np.round(delivery / volume, 12)
    for column in (
        "turnover", "trades", "deliv_per", "is_etf", "is_rights", "ca_flag",
        "turnover_rank",
    ):
        out[column] = raw[column]
    return out.sort_values(["date", "symbol", "series", "isin"], kind="stable").reset_index(drop=True)


def digest(frame: pd.DataFrame) -> str:
    out = hashlib.sha256()
    out.update(json.dumps(list(frame.columns), separators=(",", ":")).encode())
    for offset in range(0, len(frame), 250_000):
        hashes = pd.util.hash_pandas_object(
            frame.iloc[offset : offset + 250_000], index=False, categorize=False
        ).to_numpy(dtype="<u8", copy=False)
        out.update(hashes.tobytes(order="C"))
    return out.hexdigest()


def main() -> int:
    old, current = action_sets()
    columns = [
        "date", "symbol", "series", "isin", "open", "high", "low", "close",
        "last", "prev_close", "vwap", "volume", "turnover", "trades",
        "deliv_qty", "deliv_per", "is_etf", "is_rights", "ca_flag", "turnover_rank",
    ]
    raw = pd.read_parquet(
        AOF.PIT,
        columns=columns,
        filters=[("date", ">=", START), ("date", "<=", END)],
    ).sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)
    old_factor = factors_for(raw, old)
    new_factor = factors_for(raw, current)
    changed = ~np.isclose(old_factor, new_factor, rtol=0.0, atol=1e-12)
    old_features = feature_frame(raw, old_factor)
    new_features = feature_frame(raw, new_factor)
    old_digest = digest(old_features)
    new_digest = digest(new_features)
    changed_symbols = sorted(raw.loc[changed, "symbol"].unique().tolist())
    print(json.dumps({
        "window": f"{START:%Y-%m-%d}..{END:%Y-%m-%d}",
        "rows": len(raw),
        "old_actions": len(old),
        "new_actions": len(current),
        "absolute_factor_changed_rows": int(changed.sum()),
        "absolute_factor_changed_symbols": changed_symbols,
        "old_scale_free_digest": old_digest,
        "new_scale_free_digest": new_digest,
        "scale_free_digest_equal": old_digest == new_digest,
        "caveat": "Absolute OHLC/quantity levels changed for HARDWYN; whole-share rounding and fixed fees may differ.",
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
