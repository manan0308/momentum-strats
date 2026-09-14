#!/usr/bin/env python3
"""Build causal Nifty 500 membership and industry history from official archives.

The public Nifty Indices ``Indices Market Capitalisation & Weightage`` archives
contain a complete Nifty 500 constituent table for every month from April 2013
through March 2022.  This builder deliberately does not interpolate beyond the
last normally-valid monthly observation.

Publication policy
------------------
An archive can affect a backtest only on the first Nifty 500 market session
strictly after the ZIP member timestamp.  This is deliberately stricter than
using the observation date printed in the document.

The early membership history is prepended only before the existing frozen
2014-01-31 seam.  The January 2014 official snapshot must exactly equal the
existing seam state or publication aborts.  Existing post-seam intervals are
never rewritten by inference from the monthly files.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import urllib.request
import zipfile
from calendar import month_abbr
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final, Iterable

import pandas as pd
from pypdf import PdfReader

REPO: Final[Path] = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from data.ops_safety import atomic_csv, atomic_parquet, atomic_text, refresh_lock  # noqa: E402
from backtest.data_sources import apply_official_pit_membership_patches  # noqa: E402

DATA: Final[Path] = REPO / "data"
DB: Final[Path] = DATA / "db"
PACKAGE: Final[Path] = DATA / "pit" / "pit_nifty500_package"
MEMBERSHIP_CSV: Final[Path] = (
    PACKAGE / "universe/reference/nifty500_membership_intervals.csv"
)
SECTOR_PARQUET: Final[Path] = DB / "nifty500_sector_intervals.parquet"
MEMBERSHIP_PARQUET: Final[Path] = DB / "nifty500_membership.parquet"
SOURCE_MANIFEST: Final[Path] = PACKAGE / "metadata/nifty500_monthly_sources.csv"
BUILD_METADATA: Final[Path] = PACKAGE / "metadata/nifty500_official_history.json"
CALENDAR_PARQUET: Final[Path] = DB / "indices.parquet"
ENTITY_CSV: Final[Path] = DB / "all_market_entities.csv"
LOCK: Final[Path] = DB / ".refresh.lock"

BASE_URL: Final[str] = (
    "https://niftyindices.com/Indices_-_Market_Capitalisation_and_Weightage/"
    "indices_data{month}{year}.zip"
)
FIRST_MONTH: Final[pd.Period] = pd.Period("2013-04", freq="M")
LAST_MONTH: Final[pd.Period] = pd.Period("2022-03", freq="M")
MEMBERSHIP_SEAM: Final[pd.Timestamp] = pd.Timestamp("2014-01-31")
FINAL_VALID_MONTH_END: Final[pd.Timestamp] = pd.Timestamp("2022-04-30")
OFFICIAL_HOST: Final[str] = "https://niftyindices.com/"


@dataclass(frozen=True)
class Snapshot:
    month: pd.Period
    observation_date: pd.Timestamp
    publication_date: pd.Timestamp
    activation_date: pd.Timestamp
    source_url: str
    archive_sha256: str
    member_name: str
    member_sha256: str
    rows: pd.DataFrame


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def months() -> list[pd.Period]:
    return list(pd.period_range(FIRST_MONTH, LAST_MONTH, freq="M"))


def source_url(month: pd.Period) -> str:
    return BASE_URL.format(month=month_abbr[month.month], year=month.year)


def archive_path(cache: Path, month: pd.Period) -> Path:
    return cache / f"indices_data{month_abbr[month.month]}{month.year}.zip"


def download_archives(cache: Path) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    for month in months():
        destination = archive_path(cache, month)
        if destination.is_file() and destination.stat().st_size > 0:
            continue
        url = source_url(month)
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=90) as response:
            payload = response.read()
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            if archive.testzip() is not None:
                raise ValueError(f"corrupt official archive: {url}")
        destination.write_bytes(payload)


def _official_member(archive: zipfile.ZipFile) -> zipfile.ZipInfo:
    candidates = []
    for info in archive.infolist():
        name = info.filename.lower()
        if info.is_dir() or not name.endswith((".pdf", ".csv")):
            continue
        stem = Path(name).stem
        if re.search(r"(?:cnx|nifty[_ -]?)500_", stem):
            candidates.append(info)
    if len(candidates) != 1:
        raise ValueError(
            f"expected one full Nifty 500 member, found {[x.filename for x in candidates]}"
        )
    return candidates[0]


def _observation_date(text: str, expected: pd.Period) -> pd.Timestamp:
    pattern = re.compile(
        r"\b(January|February|March|April|May|June|July|August|September|October|"
        r"November|December)\s+(\d{1,2}),\s+(\d{4})\b"
    )
    match = pattern.search(text)
    if not match:
        raise ValueError(f"no observation date in {expected}")
    value = pd.Timestamp(datetime.strptime(match.group(0), "%B %d, %Y")).normalize()
    if value.to_period("M") != expected:
        raise ValueError(f"document date {value.date()} does not match archive {expected}")
    return value


def _parse_pdf(payload: bytes, expected: pd.Period) -> tuple[pd.Timestamp, pd.DataFrame]:
    text = "\n".join(
        page.extract_text(extraction_mode="layout") or ""
        for page in PdfReader(io.BytesIO(payload)).pages
    )
    observation = _observation_date(text, expected)
    records: list[dict[str, str]] = []
    for line in text.splitlines():
        match = re.match(r"^\s{0,2}([A-Z0-9&-]+)\s+", line)
        if not match:
            continue
        fields = re.split(r"\s{2,}", line.strip())
        numeric = next(
            (
                i
                for i, value in enumerate(fields[1:], 1)
                if re.fullmatch(r"-?[\d,]+(?:\.\d+)?", value)
            ),
            None,
        )
        if numeric is None or numeric < 2:
            continue
        records.append(
            {
                "symbol": match.group(1).strip().upper(),
                "security_name": " | ".join(fields[1 : numeric - 1]).strip(),
                "sector": fields[numeric - 1].strip(),
            }
        )
    return observation, pd.DataFrame(records)


def _parse_csv(payload: bytes, expected: pd.Period) -> tuple[pd.Timestamp, pd.DataFrame]:
    source = pd.read_csv(io.BytesIO(payload))
    normalized = {str(column).strip().lower(): column for column in source.columns}
    required = {"date", "symbol", "security name", "industry"}
    if not required.issubset(normalized):
        raise ValueError(f"official CSV missing columns {sorted(required - normalized.keys())}")
    dates = pd.to_datetime(
        source[normalized["date"]], errors="raise", dayfirst=True
    ).dt.normalize().unique()
    if len(dates) != 1:
        raise ValueError(f"official CSV has {len(dates)} observation dates")
    observation = pd.Timestamp(dates[0])
    if observation.to_period("M") != expected:
        raise ValueError(f"document date {observation.date()} does not match archive {expected}")
    rows = pd.DataFrame(
        {
            "symbol": source[normalized["symbol"]],
            "security_name": source[normalized["security name"]],
            "sector": source[normalized["industry"]],
        }
    )
    return observation, rows


def _next_session(sessions: pd.DatetimeIndex, date: pd.Timestamp) -> pd.Timestamp:
    later = sessions[sessions > pd.Timestamp(date).normalize()]
    if later.empty:
        raise ValueError(f"no market session after {date.date()}")
    return pd.Timestamp(later[0]).normalize()


def _previous_session(sessions: pd.DatetimeIndex, date: pd.Timestamp) -> pd.Timestamp:
    earlier = sessions[sessions < pd.Timestamp(date).normalize()]
    if earlier.empty:
        raise ValueError(f"no market session before {date.date()}")
    return pd.Timestamp(earlier[-1]).normalize()


def load_sessions() -> pd.DatetimeIndex:
    import pyarrow.parquet as pq

    names = pq.ParquetFile(CALENDAR_PARQUET).schema_arrow.names
    key = "key" if "key" in names else "index_name" if "index_name" in names else None
    if key is None:
        raise ValueError(f"{CALENDAR_PARQUET} has no index key column")
    frame = pd.read_parquet(CALENDAR_PARQUET, columns=["date", key])
    dates = frame.loc[frame[key].eq("NIFTY500_PRICE"), "date"]
    sessions = pd.DatetimeIndex(pd.to_datetime(dates).dt.normalize().unique()).sort_values()
    if sessions.empty:
        raise ValueError("canonical NIFTY500_PRICE calendar is empty")
    return sessions


def parse_snapshots(cache: Path, sessions: pd.DatetimeIndex) -> list[Snapshot]:
    snapshots = []
    for month in months():
        path = archive_path(cache, month)
        payload = path.read_bytes()
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            if archive.testzip() is not None:
                raise ValueError(f"corrupt ZIP: {path}")
            member = _official_member(archive)
            document = archive.read(member)
            if member.filename.lower().endswith(".csv"):
                observation, rows = _parse_csv(document, month)
            else:
                observation, rows = _parse_pdf(document, month)
        rows = rows.copy()
        rows["symbol"] = rows["symbol"].astype(str).str.strip().str.upper()
        rows["security_name"] = rows["security_name"].astype(str).str.strip()
        rows["sector"] = rows["sector"].astype(str).str.strip()
        if len(rows) not in (500, 501) or rows["symbol"].nunique() != len(rows):
            raise ValueError(
                f"{month}: expected 500/501 unique symbols, got {len(rows)} rows / "
                f"{rows['symbol'].nunique()} unique"
            )
        if rows["sector"].str.lower().isin({"", "nan", "none", "unknown"}).any():
            raise ValueError(f"{month}: blank/unknown industry classification")
        publication = pd.Timestamp(datetime(*member.date_time)).normalize()
        snapshots.append(
            Snapshot(
                month=month,
                observation_date=observation,
                publication_date=publication,
                activation_date=_next_session(sessions, publication),
                source_url=source_url(month),
                archive_sha256=sha256_bytes(payload),
                member_name=member.filename,
                member_sha256=sha256_bytes(document),
                rows=rows.sort_values("symbol").reset_index(drop=True),
            )
        )
    if len(snapshots) != 108:
        raise ValueError(f"expected 108 monthly snapshots, got {len(snapshots)}")
    activations = [item.activation_date for item in snapshots]
    if activations != sorted(activations) or len(set(activations)) != len(activations):
        raise ValueError("monthly activation dates are not strictly increasing")
    return snapshots


def _entity_lookup() -> pd.DataFrame:
    frame = pd.read_csv(ENTITY_CSV, low_memory=False)
    frame["symbol"] = frame["symbol"].astype(str).str.strip().str.upper()
    frame["first_date"] = pd.to_datetime(frame["first_date"], errors="coerce")
    frame["last_date"] = pd.to_datetime(frame["last_date"], errors="coerce")
    return frame


def _resolve_entities(rows: pd.DataFrame, entities: pd.DataFrame) -> pd.DataFrame:
    out = rows.copy()
    out["isin"] = pd.NA
    out["entity_id"] = pd.NA
    for index, row in out.iterrows():
        candidates = entities.loc[entities["symbol"].eq(row["symbol"])]
        dated = candidates.loc[
            (candidates["first_date"].isna() | (candidates["first_date"] <= row["observation_date"]))
            & (candidates["last_date"].isna() | (candidates["last_date"] >= row["observation_date"]))
        ]
        selected = dated if not dated.empty else candidates
        if not selected.empty:
            selected = selected.sort_values(["first_date", "last_date"], na_position="last")
            out.at[index, "isin"] = selected.iloc[-1].get("isin")
            out.at[index, "entity_id"] = selected.iloc[-1].get("entity_id")
    return out


def build_sector_intervals(
    snapshots: list[Snapshot], sessions: pd.DatetimeIndex, entities: pd.DataFrame
) -> pd.DataFrame:
    records = []
    final_end = _previous_session(sessions, FINAL_VALID_MONTH_END + pd.Timedelta(days=1))
    for index, snapshot in enumerate(snapshots):
        if index + 1 < len(snapshots):
            end = _previous_session(sessions, snapshots[index + 1].activation_date)
        else:
            end = final_end
        if end < snapshot.activation_date:
            raise ValueError(f"empty validity interval for {snapshot.month}")
        for row in snapshot.rows.itertuples(index=False):
            records.append(
                {
                    "symbol": row.symbol,
                    "security_name": row.security_name,
                    "sector": row.sector,
                    "effective_from": snapshot.activation_date,
                    "effective_to": end,
                    "observation_date": snapshot.observation_date,
                    "publication_date": snapshot.publication_date,
                    "source_url": snapshot.source_url,
                    "archive_sha256": snapshot.archive_sha256,
                    "member_name": snapshot.member_name,
                    "member_sha256": snapshot.member_sha256,
                    "source_kind": "nifty_indices_monthly_weightage_archive",
                }
            )
    frame = _resolve_entities(pd.DataFrame(records), entities)
    order = [
        "symbol", "isin", "entity_id", "security_name", "sector",
        "effective_from", "effective_to", "observation_date", "publication_date",
        "source_url", "archive_sha256", "member_name", "member_sha256", "source_kind",
    ]
    frame = frame[order].sort_values(["effective_from", "symbol"]).reset_index(drop=True)
    if frame["effective_from"].min() != pd.Timestamp("2013-04-30"):
        raise ValueError(f"unexpected first sector date {frame['effective_from'].min()}")
    if frame["effective_to"].max() != pd.Timestamp("2022-04-29"):
        raise ValueError(f"unexpected last sector date {frame['effective_to'].max()}")
    duplicated = frame.duplicated(["symbol", "effective_from"], keep=False)
    if duplicated.any():
        raise ValueError("duplicate symbol/effective_from sector intervals")
    return frame


def _members_on(frame: pd.DataFrame, date: pd.Timestamp) -> set[str]:
    entries = pd.to_datetime(frame["entry_date"], errors="raise")
    exits = pd.to_datetime(frame["exit_date"], errors="coerce")
    return set(frame.loc[(entries <= date) & (exits.isna() | (date < exits)), "symbol"])


def build_early_membership(
    snapshots: list[Snapshot], baseline: pd.DataFrame, entities: pd.DataFrame
) -> pd.DataFrame:
    january = next(item for item in snapshots if item.month == pd.Period("2014-01", freq="M"))
    expected_seam = set(january.rows["symbol"])
    actual_seam = _members_on(baseline, MEMBERSHIP_SEAM)
    if actual_seam != expected_seam:
        raise ValueError(
            "January 2014 official snapshot disagrees with frozen seam: "
            f"missing={sorted(expected_seam - actual_seam)[:20]} "
            f"extra={sorted(actual_seam - expected_seam)[:20]}"
        )

    early = [item for item in snapshots if item.month < pd.Period("2014-01", freq="M")]
    all_symbols = sorted(set().union(*(set(item.rows["symbol"]) for item in early)))
    entity_lookup = entities.sort_values(["symbol", "first_date"], na_position="last")
    existing_isin = (
        baseline.dropna(subset=["isin"]).drop_duplicates("symbol", keep="last")
        .set_index("symbol")["isin"].to_dict()
    )
    records = []
    for symbol in all_symbols:
        present = [symbol in set(item.rows["symbol"]) for item in early]
        active = False
        start: pd.Timestamp | None = None
        for index, flag in enumerate(present + [False]):
            if flag and not active:
                start = early[index].activation_date
                active = True
            elif active and not flag:
                end = early[index].activation_date if index < len(early) else MEMBERSHIP_SEAM
                isin = existing_isin.get(symbol)
                if not isin:
                    candidates = entity_lookup.loc[entity_lookup["symbol"].eq(symbol), "isin"].dropna()
                    isin = candidates.iloc[-1] if not candidates.empty else pd.NA
                if pd.isna(isin):
                    raise ValueError(f"cannot resolve ISIN for early member {symbol}")
                records.append(
                    {
                        "symbol": symbol,
                        "isin": isin,
                        "entry_date": start.strftime("%Y-%m-%d"),
                        "exit_date": end.strftime("%Y-%m-%d"),
                        "exit_reason": "official_monthly_snapshot",
                    }
                )
                active = False
                start = None
    early_frame = pd.DataFrame(records, columns=baseline.columns)
    combined = pd.concat([early_frame, baseline], ignore_index=True)
    combined = combined.sort_values(["symbol", "entry_date", "exit_date"], na_position="last").reset_index(drop=True)
    for snapshot in early:
        actual = _members_on(combined, snapshot.activation_date)
        expected = set(snapshot.rows["symbol"])
        if actual != expected:
            raise ValueError(
                f"early membership mismatch on {snapshot.activation_date.date()}: "
                f"missing={sorted(expected - actual)[:10]} extra={sorted(actual - expected)[:10]}"
            )
    if _members_on(combined, pd.Timestamp("2013-04-29")):
        raise ValueError("membership exists before first causal activation")
    if len(_members_on(combined, pd.Timestamp("2013-04-30"))) != 500:
        raise ValueError("first causal membership state is not exactly 500 symbols")
    return combined


def build_source_manifest(snapshots: Iterable[Snapshot]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "month": str(item.month),
                "observation_date": item.observation_date.strftime("%Y-%m-%d"),
                "publication_date": item.publication_date.strftime("%Y-%m-%d"),
                "activation_date": item.activation_date.strftime("%Y-%m-%d"),
                "source_url": item.source_url,
                "archive_sha256": item.archive_sha256,
                "member_name": item.member_name,
                "member_sha256": item.member_sha256,
                "row_count": len(item.rows),
            }
            for item in snapshots
        ]
    )


def build(cache: Path, *, publish: bool) -> dict[str, object]:
    sessions = load_sessions()
    snapshots = parse_snapshots(cache, sessions)
    entities = _entity_lookup()
    sectors = build_sector_intervals(snapshots, sessions, entities)
    baseline = pd.read_csv(MEMBERSHIP_CSV, dtype={"symbol": str, "isin": str})
    # Idempotence: strip only the prior generation produced by this builder.
    baseline = baseline.loc[baseline["exit_reason"].ne("official_monthly_snapshot")].copy()
    membership = build_early_membership(snapshots, baseline, entities)
    manifest = build_source_manifest(snapshots)
    metadata = {
        "source": "Nifty Indices monthly Indices Market Capitalisation & Weightage archives",
        "source_months": len(snapshots),
        "source_first": str(snapshots[0].month),
        "source_last": str(snapshots[-1].month),
        "membership_coverage": ["2013-04-30", "2014-01-30"],
        "membership_seam": "2014-01-31",
        "membership_rows": len(membership),
        "sector_coverage": ["2013-04-30", "2022-04-29"],
        "sector_rows": len(sectors),
        "sector_symbols": int(sectors["symbol"].nunique()),
        "unresolved_sector_isin_rows": int(sectors["isin"].isna().sum()),
        "publication_policy": "first NIFTY500_PRICE session strictly after ZIP member date",
        "post_2022_policy": "fail closed; no carry or interpolation after 2022-04-29",
    }
    if publish:
        with refresh_lock(LOCK, timeout_s=0.0):
            atomic_parquet(sectors, SECTOR_PARQUET, index=False)
            atomic_csv(membership, MEMBERSHIP_CSV, index=False)
            runtime_membership = apply_official_pit_membership_patches(membership.copy())
            atomic_parquet(runtime_membership, MEMBERSHIP_PARQUET, index=False)
            atomic_csv(manifest, SOURCE_MANIFEST, index=False)
            atomic_text(json.dumps(metadata, indent=2) + "\n", BUILD_METADATA)
    return metadata


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--cache",
        type=Path,
        default=Path("/tmp/nifty500_official_monthly_201304_202203"),
    )
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    if args.download:
        download_archives(args.cache)
    missing = [archive_path(args.cache, month) for month in months() if not archive_path(args.cache, month).is_file()]
    if missing:
        raise FileNotFoundError(f"missing {len(missing)} archives; pass --download: {missing[:3]}")
    metadata = build(args.cache, publish=not args.validate_only)
    print(json.dumps(metadata, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
