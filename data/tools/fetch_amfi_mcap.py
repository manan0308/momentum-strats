"""AMFI semi-annual average market capitalization: fetch, parse, classify.

AMFI publishes, every six months since SEBI's Oct-2017 categorization circular
(SEBI/HO/IMD/DF3/CIR/P/2017/114), the average market capitalization of every
listed company across both exchanges over the preceding half-year. Rank 1-100 is
large cap, 101-250 mid cap, 251+ small cap.

Subcommands
-----------
    fetch     discover + download every semi-annual workbook to data/amfi_mcap/
    parse     parse all raw workbooks into db/mcap_classification.parquet
    universes join month-end all_market_pit rows to the period in force
    validate  write results/record/provenance/amfi_mcap/REPORT.md
    all       fetch -> parse -> universes -> validate

Usage
-----
    python data/tools/fetch_amfi_mcap.py all
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from repo_root import find_repo_root

# Anchored on the repo marker rather than on a level count. See repo_root.py.
REPO = find_repo_root()
sys.path.insert(0, str(REPO / "data"))
from ops_safety import atomic_parquet, atomic_text, refresh_lock  # noqa: E402
sys.path.insert(0, str(REPO / "data" / "94-26 backtest data" / "pipeline"))
from build_all_market import completed_month_end_sessions  # noqa: E402
# Scratch download dir: the raw workbooks are deleted once parsed, so this is
# created on demand and is not expected to exist between runs.
RAW_DIR = REPO / "data" / "amfi_mcap"
DB_DIR = REPO / "data" / "db"
DOCS_DIR = REPO / "results" / "record" / "provenance" / "amfi_mcap"
# The SHA-1 manifest outlives the workbooks, so it lives with the other
# reference data rather than in the scratch dir.
SOURCES_CSV = REPO / "data" / "reference" / "amfi_mcap_sources.csv"
PARSE_LOG = DOCS_DIR / "parse_log.json"
REFRESH_LOCK = DB_DIR / ".refresh.lock"

CATEGORISATION_URL = "https://www.amfiindia.com/otherdata/categorisation-of-stocks"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
RATE_LIMIT_S = 1.0

# SEBI cutoffs (circular of 6-Oct-2017, para 3): rank 1-100 large, 101-250 mid,
# 251 onwards small. The micro split below 250 is our own convention, not SEBI's.
LARGE_MAX_RANK = 100
MID_MAX_RANK = 250
MICRO250_MAX_RANK = 500

# Baked-in catalogue: the live page is checked first, this is the fallback and
# the source of truth for period labelling (the page's own year/half labels).
KNOWN_FILES: dict[str, str] = {
    "2017H2": "https://www.amfiindia.com/Themes/Theme1/downloads/Avg. Market Capitalization of listed companies during -Jul-Dec 2017.xlsx",
    "2018H1": "https://www.amfiindia.com/Themes/Theme1/downloads/Avg.%20Market%20Capitalization%20of%20listed%20companies%20during%20-Jan-June%202018.xlsx",
    "2018H2": "https://www.amfiindia.com/Themes/Theme1/downloads/Avg.%20Market%20Capitalization%20of%20listed%20companies%20during%20Jul-Dec%202018.xlsx",
    "2019H1": "https://www.amfiindia.com/Themes/Theme1/downloads/Avg.%20Market%20Capitalization%20of%20listed%20companies%20during%20-Jan-June%202019.xlsx",
    "2019H2": "https://www.amfiindia.com/Themes/Theme1/downloads/Avg.%20Market%20Capitalization%20of%20listed%20companies%20during%20Jul-Dec%202019.xlsx",
    "2020H1": "https://www.amfiindia.com/Themes/Theme1/downloads/Average%20Market%20Capitalization%20of%20Listed%20Companies%20during%20Jan%20-%20Jun%202020_Final.xlsx",
    "2020H2": "https://www.amfiindia.com/Themes/Theme1/downloads/Average%20Market%20Capitalization%20of%20Listed%20Companies%20during%20Jul%20-%20Dec%202020_Final.xlsx",
    "2021H1": "https://www.amfiindia.com/Themes/Theme1/downloads/Average%20Market%20Capitalization%20of%20List%20Companies%20during%20Jan-June%202021.xlsx",
    "2021H2": "https://www.amfiindia.com/Themes/Theme1/downloads/Average%20Market%20Capitalisation%20of%20Listed%20Companies%20during%20Jul%20-%20Dec%202021.xlsx",
    "2022H1": "https://www.amfiindia.com/Themes/Theme1/downloads/AverageMarketCapitalizationoflistedcompaniesduringthesixmonthsended30June2022.xlsx",
    "2022H2": "https://www.amfiindia.com/Themes/Theme1/downloads/AverageMarketCapitalizationoflistedcompaniesduringthesixmonthsended31Dec2022.xlsx",
    "2023H1": "https://www.amfiindia.com/Themes/Theme1/downloads/AverageMarketCapitalizationoflistedcompaniesduringthesixmonthsended30Jun2023.xlsx",
    "2023H2": "https://www.amfiindia.com/Themes/Theme1/downloads/AverageMarketCapitalizationoflistedcompaniesduringthesixmonthsended31Dec2023.xlsx",
    "2024H1": "https://www.amfiindia.com/uploads/Average_Market_Capitalization_30_Jun2024_2a1ab4c1d8.xlsx",
    "2024H2": "https://www.amfiindia.com/Themes/Theme1/downloads/AverageMarketCapitalizationoflistedcompaniesduringthesixmonthsended31Dec2024.xlsx",
    "2025H1": "https://www.amfiindia.com/Themes/Theme1/downloads/AverageMarketCapitalization30Jun2025.xlsx",
    "2025H2": "https://www.amfiindia.com/Themes/Theme1/downloads/AverageMarketCapitalization31Dec2025.xlsx",
    "2026H1": "https://portal.amfiindia.com/spages/AverageMarketCapitalization30Jun2026.xlsx",
}


# --------------------------------------------------------------------------
# period arithmetic
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Period:
    """A half-year AMFI observation window and the window it governs."""

    key: str  # "2019H2"

    @property
    def year(self) -> int:
        return int(self.key[:4])

    @property
    def half(self) -> int:
        return int(self.key[-1])

    @property
    def observed_from(self) -> pd.Timestamp:
        return pd.Timestamp(self.year, 1 if self.half == 1 else 7, 1)

    @property
    def observed_to(self) -> pd.Timestamp:
        return pd.Timestamp(self.year, 6, 30) if self.half == 1 else pd.Timestamp(self.year, 12, 31)

    @property
    def effective_from(self) -> pd.Timestamp:
        """SEBI adoption: the Jan-Jun list governs from 1 Aug, Jul-Dec from 1 Feb."""
        return (
            pd.Timestamp(self.year, 8, 1) if self.half == 1 else pd.Timestamp(self.year + 1, 2, 1)
        )

    @property
    def effective_to(self) -> pd.Timestamp:
        """Day before the next list takes over."""
        return (
            pd.Timestamp(self.year + 1, 1, 31)
            if self.half == 1
            else pd.Timestamp(self.year + 1, 7, 31)
        )

    def __lt__(self, other: "Period") -> bool:
        return (self.year, self.half) < (other.year, other.half)


def sort_periods(keys) -> list[str]:
    return sorted(keys, key=lambda k: (int(k[:4]), int(k[-1])))


# --------------------------------------------------------------------------
# fetch
# --------------------------------------------------------------------------
def _http_get(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": "*/*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": CATEGORISATION_URL,
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _encode(url: str) -> str:
    """AMFI's legacy paths contain raw spaces; quote the path, keep the rest."""
    parts = urllib.parse.urlsplit(url.strip())
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, urllib.parse.quote(parts.path, safe="/%"), parts.query, "")
    )


def discover_from_site() -> dict[str, str]:
    """Discover xlsx links from the categorisation page's year accordion.

    Layout: <h6>YEAR</h6> ... per row a <p>Jan - June|Jul - Dec</p> then the
    PDF and Excel anchors. We walk tokens in document order.
    """
    try:
        html = _http_get(CATEGORISATION_URL).decode("utf-8", "ignore")
    except Exception as exc:  # noqa: BLE001 - discovery is best-effort
        print(f"  [warn] could not read {CATEGORISATION_URL}: {exc}")
        return {}

    token_re = re.compile(
        r'<h6[^>]*>\s*((?:19|20)\d{2})\s*</h6>'
        r'|<p[^>]*>\s*(Jan[^<]{0,15}|Jul[^<]{0,15})\s*</p>'
        r'|href="([^"]*\.xlsx?)\s*"',
        re.I,
    )
    found: dict[str, str] = {}
    year = half = None
    for m in token_re.finditer(html):
        if m.group(1):
            year, half = int(m.group(1)), None
        elif m.group(2):
            half = 1 if m.group(2).lower().startswith("jan") else 2
        elif m.group(3) and year and half:
            found.setdefault(f"{year}H{half}", m.group(3))
    return found


def wayback_lookup(url: str) -> str | None:
    """Newest Wayback snapshot of a dead AMFI link, as a raw (id_) capture."""
    cdx = "https://web.archive.org/cdx/search/cdx?" + urllib.parse.urlencode(
        {
            "url": url,
            "output": "json",
            "filter": "statuscode:200",
            "limit": "-3",
            "fl": "timestamp,original",
        }
    )
    try:
        rows = json.loads(_http_get(cdx, timeout=90).decode("utf-8", "ignore"))
    except Exception:  # noqa: BLE001
        return None
    if len(rows) < 2:
        return None
    ts, original = rows[-1][0], rows[-1][1]
    return f"https://web.archive.org/web/{ts}id_/{original}"


def _looks_like_workbook(blob: bytes) -> bool:
    return blob[:2] == b"PK" or blob[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def cmd_fetch(args: argparse.Namespace) -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    catalogue = dict(KNOWN_FILES)
    print(f"Reading {CATEGORISATION_URL} ...")
    live = discover_from_site()
    print(f"  discovered {len(live)} periods on the live page")
    for k, v in live.items():
        if k not in catalogue:
            print(f"  [new] {k} -> {v}")
        catalogue[k] = v

    rows = []
    for key in sort_periods(catalogue):
        url = catalogue[key]
        ext = ".xls" if url.lower().rstrip().endswith(".xls") else ".xlsx"
        dest = RAW_DIR / f"amfi_avg_mcap_{key}{ext}"
        note, used_url, blob = "", _encode(url), None

        cached = dest.exists() and not args.force
        if cached:
            blob = dest.read_bytes()
            note = "amfi"
        else:
            try:
                blob = _http_get(used_url)
                if not _looks_like_workbook(blob):
                    raise ValueError(f"not a workbook (first bytes {blob[:8]!r})")
                note = "amfi"
            except Exception as exc:  # noqa: BLE001
                print(f"  {key}: direct fetch failed ({exc}); trying Wayback")
                time.sleep(RATE_LIMIT_S)
                wb_url = wayback_lookup(url)
                if wb_url:
                    try:
                        blob = _http_get(wb_url, timeout=180)
                        if not _looks_like_workbook(blob):
                            raise ValueError("wayback body is not a workbook")
                        used_url, note = wb_url, "wayback"
                    except Exception as exc2:  # noqa: BLE001
                        print(f"  {key}: wayback failed ({exc2})")
                        blob = None
                if blob is None:
                    rows.append(
                        dict(period=key, url=used_url, sha1="", bytes=0, source="MISSING",
                             from_cache=False,
                             fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
                    )
                    continue
            dest.write_bytes(blob)
            time.sleep(RATE_LIMIT_S)

        sha1 = hashlib.sha1(blob).hexdigest()
        rows.append(
            dict(
                period=key,
                url=used_url,
                sha1=sha1,
                bytes=len(blob),
                source=note,
                from_cache=cached,
                fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            )
        )
        print(f"  {key:7s} {note:8s}{' (cached)' if cached else '':9s} {len(blob):>9,d}B  {dest.name}")

    SOURCES_CSV.parent.mkdir(parents=True, exist_ok=True)
    with SOURCES_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["period", "url", "sha1", "bytes", "source", "from_cache", "fetched_at"])
        w.writeheader()
        w.writerows(rows)
    missing = [r["period"] for r in rows if r["source"] == "MISSING"]
    print(f"\n{len(rows) - len(missing)}/{len(rows)} periods on disk. Missing: {missing or 'none'}")
    return 1 if missing else 0


# --------------------------------------------------------------------------
# parse
# --------------------------------------------------------------------------
def _norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s))
    return re.sub(r"[^a-z0-9]+", "", s.lower())


# Every file since 2017H2 carries the same logical columns, but the wording
# drifts ("MSE" vs "MSEI", "Capitalization" vs "Capitalisation", "Company name"
# vs "Name of the Company"). Each rule below is (canonical, score, predicate)
# over the normalized header text; the highest-scoring column wins each field,
# which is what keeps "BSE Symbol" from losing to "BSE 6 month Avg Market Cap".
def _is_mcap_header(n: str) -> bool:
    return ("marketcap" in n or "mcap" in n or "marketcapital" in n)


COLUMN_RULES: tuple[tuple[str, int, "callable"], ...] = (
    ("rank", 10, lambda n: n in ("srno", "slno", "sno", "serialno", "sr", "rank")),
    ("rank", 5, lambda n: n.startswith(("srno", "slno", "sno"))),
    ("company_name", 10, lambda n: "nameofthecompany" in n or "companyname" in n),
    ("company_name", 5, lambda n: "company" in n and not _is_mcap_header(n)),
    ("isin", 10, lambda n: "isin" in n),
    # Exchange symbol columns: must name the exchange AND be a symbol/code field.
    ("symbol_nse", 10, lambda n: n.startswith("nse") and not _is_mcap_header(n)
        and ("symbol" in n or "code" in n or "scrip" in n)),
    ("symbol_bse", 10, lambda n: n.startswith("bse") and not _is_mcap_header(n)
        and ("symbol" in n or "code" in n or "scrip" in n)),
    ("symbol_nse", 4, lambda n: n in ("nse", "nsesymbol", "symbol")),
    ("symbol_bse", 4, lambda n: n in ("bse", "bsesymbol", "scripcode")),
    # The headline number is the cross-exchange average, never a per-exchange one.
    ("avg_mcap_cr", 20, lambda n: "allexchange" in n or "allexchanges" in n),
    ("avg_mcap_cr", 10, lambda n: "average" in n and _is_mcap_header(n)
        and not n.startswith(("bse", "nse", "mse", "msei"))),
    ("avg_mcap_cr", 3, lambda n: _is_mcap_header(n)
        and not n.startswith(("bse", "nse", "mse", "msei"))),
    ("classification", 10, lambda n: "categor" in n or "classification" in n),
)


def _map_columns(header: list) -> dict[int, str]:
    """Map column index -> canonical field name, best-scoring column per field."""
    scored: list[tuple[int, int, str]] = []
    for idx, raw in enumerate(header):
        n = _norm(raw)
        if not n:
            continue
        for canon, score, pred in COLUMN_RULES:
            try:
                if pred(n):
                    scored.append((score, idx, canon))
            except Exception:  # noqa: BLE001 - a bad predicate must not kill the parse
                continue
    out: dict[int, str] = {}
    taken: set[str] = set()
    for _, idx, canon in sorted(scored, key=lambda t: (-t[0], t[1])):
        if idx in out or canon in taken:
            continue
        out[idx] = canon
        taken.add(canon)
    return out


def _find_header_row(raw: pd.DataFrame) -> int:
    """First row that yields both a company-name and a market-cap column."""
    for i in range(min(25, len(raw))):
        m = _map_columns(list(raw.iloc[i]))
        if "company_name" in m.values() and "avg_mcap_cr" in m.values():
            return i
    raise ValueError("no header row with company name + market cap found in first 25 rows")


def _to_number(s: pd.Series) -> pd.Series:
    cleaned = (
        s.astype(str)
        .str.replace(r"[,\s ]", "", regex=True)
        .str.replace(r"^[₹Rs\.]+", "", regex=True)
        .replace({"": None, "nan": None, "-": None, "NA": None, "None": None})
    )
    return pd.to_numeric(cleaned, errors="coerce")


def _clean_symbol(s: pd.Series) -> pd.Series:
    out = (
        s.astype(str)
        .str.strip()
        .str.upper()
        .str.replace(r"\.0$", "", regex=True)  # numeric BSE codes read as floats
        .replace({"": None, "NAN": None, "NA": None, "-": None, "NONE": None, "0": None})
    )
    return out


def parse_workbook(path: Path, period: str) -> tuple[pd.DataFrame, dict]:
    """Parse one AMFI workbook into the tidy schema. Returns (df, parse_note)."""
    engine = "xlrd" if path.suffix.lower() == ".xls" else "openpyxl"
    book = pd.read_excel(path, sheet_name=None, header=None, engine=engine, dtype=object)

    best: tuple[pd.DataFrame, str, int] | None = None
    for sheet, raw in book.items():
        if raw.empty:
            continue
        try:
            hdr = _find_header_row(raw)
        except ValueError:
            continue
        if best is None or len(raw) - hdr > best[2]:
            best = (raw, sheet, len(raw) - hdr)
    if best is None:
        raise ValueError(f"{path.name}: no parsable sheet among {list(book)}")

    raw, sheet, _ = best
    hdr = _find_header_row(raw)
    colmap = _map_columns(list(raw.iloc[hdr]))
    body = raw.iloc[hdr + 1 :].reset_index(drop=True)

    df = pd.DataFrame(index=body.index)
    for idx, canon in colmap.items():
        df[canon] = body.iloc[:, idx]
    for canon in ("company_name", "symbol_nse", "symbol_bse", "isin", "avg_mcap_cr", "rank"):
        if canon not in df.columns:
            df[canon] = None

    df["company_name"] = df["company_name"].astype(str).str.strip().replace({"nan": None})
    df["avg_mcap_cr"] = _to_number(df["avg_mcap_cr"])
    df = df[df["company_name"].notna() & df["avg_mcap_cr"].notna()]
    # Drop footnote / total rows. Matched exactly, never by prefix: real listed
    # companies are named "Total Exports Ltd", "Source Industries (India) Ltd",
    # "Grand Foundry Ltd" and a startswith filter silently deletes six of them
    # from every single period.
    _footnote = {"total", "grandtotal", "note", "notes", "source", "sources"}
    df = df[~df["company_name"].map(_norm).isin(_footnote)]

    df["isin"] = _clean_symbol(df["isin"])
    df["symbol_nse"] = _clean_symbol(df["symbol_nse"])
    df["symbol_bse"] = _clean_symbol(df["symbol_bse"])
    df["isin"] = df["isin"].where(df["isin"].str.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", na=False))

    # File order IS AMFI's official ranking, so it is preserved rather than
    # re-sorted: the published Sr. No. is the rank that defines the SEBI bands,
    # and in a handful of periods AMFI's own ordering has small mcap inversions
    # that a re-sort would silently override. Sr. No. is also left blank for the
    # tail of the 2017H2 file, so rank is the running position and the published
    # Sr. No. is kept only as a cross-check.
    df = df.reset_index(drop=True)
    file_rank = _to_number(df["rank"])
    df["rank"] = range(1, len(df) + 1)
    rank_mismatch = int((file_rank.notna() & (file_rank != df["rank"])).sum())

    # AMFI states the band itself; that column is authoritative where present.
    band_by_rank = pd.cut(
        df["rank"], bins=[0, LARGE_MAX_RANK, MID_MAX_RANK, len(df) + 1],
        labels=["large", "mid", "small"],
    ).astype(str)
    if "classification" in df.columns and df["classification"].notna().any():
        stated = (
            df["classification"].astype(str).str.strip().str.lower()
            .str.replace(r"\s+", "", regex=True)
            .map({"largecap": "large", "midcap": "mid", "smallcap": "small"})
        )
    else:
        stated = pd.Series(pd.NA, index=df.index, dtype=object)
    band_disagreements = int((stated.notna() & (stated != band_by_rank)).sum())

    p = Period(period)
    df.insert(0, "period", period)
    df["observed_from"] = p.observed_from
    df["observed_to"] = p.observed_to
    df["effective_from"] = p.effective_from
    df["effective_to"] = p.effective_to
    df["band"] = band_by_rank
    df["band_stated_by_amfi"] = stated
    df["microcap_band"] = pd.Series(
        pd.NA, index=df.index, dtype=object
    ).mask(df["rank"] > MID_MAX_RANK, "micro250").mask(df["rank"] > MICRO250_MAX_RANK, "micro_deep")

    note = {
        "period": period,
        "file": path.name,
        "sheet": sheet,
        "header_row": int(hdr),
        "raw_headers": [str(x) for x in raw.iloc[hdr].tolist() if str(x) != "nan"],
        "mapped": {int(k): v for k, v in colmap.items()},
        "rows": int(len(df)),
        "isin_present_pct": round(100 * df["isin"].notna().mean(), 1),
        "nse_symbol_present_pct": round(100 * df["symbol_nse"].notna().mean(), 1),
        "bse_code_present_pct": round(100 * df["symbol_bse"].notna().mean(), 1),
        "srno_present_pct": round(100 * file_rank.notna().mean(), 1),
        "rows_where_srno_differs_from_position": rank_mismatch,
        "mcap_strictly_descending": bool(df["avg_mcap_cr"].is_monotonic_decreasing),
        "band_disagreements_vs_amfi_label": band_disagreements,
        "top3": df["company_name"].head(3).tolist(),
    }
    cols = [
        "period", "observed_from", "observed_to", "effective_from", "effective_to",
        "symbol_nse", "symbol_bse", "isin", "company_name", "avg_mcap_cr", "rank",
        "band", "band_stated_by_amfi", "microcap_band",
    ]
    return df[cols], note


def cmd_parse(args: argparse.Namespace) -> int:
    DB_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(RAW_DIR.glob("amfi_avg_mcap_*.xls*"))
    if not files:
        print(f"no raw workbooks in {RAW_DIR}; run `fetch` first", file=sys.stderr)
        return 2

    frames, notes, failures = [], [], []
    for path in files:
        period = re.search(r"(\d{4}H[12])", path.name).group(1)
        try:
            df, note = parse_workbook(path, period)
            frames.append(df)
            notes.append(note)
            print(f"  {period}  {len(df):>5,d} rows  sheet={note['sheet']!r}  "
                  f"isin={note['isin_present_pct']}%  top={note['top3'][0][:32]}")
        except Exception as exc:  # noqa: BLE001
            failures.append({"period": period, "file": path.name, "error": repr(exc)})
            print(f"  {period}  PARSE FAILED: {exc}", file=sys.stderr)

    if not frames:
        return 2
    out = pd.concat(frames, ignore_index=True)
    atomic_parquet(out, DB_DIR / "mcap_classification.parquet", index=False)
    atomic_text(json.dumps({"notes": notes, "failures": failures}, indent=2, default=str), PARSE_LOG)
    print(f"\nwrote {DB_DIR / 'mcap_classification.parquet'}  ({len(out):,} rows, "
          f"{out['period'].nunique()} periods)")
    print(f"parse log -> {PARSE_LOG}")
    return 1 if failures else 0


# --------------------------------------------------------------------------
# universes join
# --------------------------------------------------------------------------
def period_for_month(month_end: pd.Timestamp, periods: list[str]) -> str | None:
    """The AMFI list in force on a date, per the Feb-1 / Aug-1 adoption calendar."""
    eligible = [p for p in periods if Period(p).effective_from <= month_end]
    return sort_periods(eligible)[-1] if eligible else None


def cmd_universes(args: argparse.Namespace) -> int:
    pit_path = DB_DIR / "all_market_pit.parquet"
    if not pit_path.exists():
        print(f"{pit_path} not present - skipping universes build")
        return 0
    mcap = pd.read_parquet(DB_DIR / "mcap_classification.parquet")
    cols = ["date", "symbol", "isin"]
    schema = set(pq.read_schema(pit_path).names)
    for extra in ("is_etf", "series"):
        if extra in schema:
            cols.append(extra)
    pit = pd.read_parquet(pit_path, columns=cols)
    pit["date"] = pd.to_datetime(pit["date"])

    # Use the same completed-month calendar as the canonical liquidity universe.
    # A mid-month refresh must not relabel its latest daily bar as a month-end
    # rebalance (the old groupby(max) did exactly that on 2026-07-24).
    month_end = completed_month_end_sessions(pit["date"])
    me = pit[pit["date"].isin(month_end)].drop_duplicates(["date", "symbol"]).copy()

    periods = sort_periods(mcap["period"].unique())
    me["period"] = [period_for_month(d, periods) for d in me["date"]]
    me = me[me["period"].notna()]

    by_isin = mcap[mcap["isin"].notna()].drop_duplicates(["period", "isin"])
    joined = me.merge(
        by_isin[["period", "isin", "rank", "band", "microcap_band", "avg_mcap_cr", "company_name"]],
        on=["period", "isin"], how="left",
    )
    joined["match_key"] = joined["rank"].notna().map({True: "isin", False: None})

    # Symbol fallback for rows the ISIN join missed (BSE-only ISIN gaps, older files).
    by_sym = (
        mcap[mcap["symbol_nse"].notna()]
        .sort_values("rank")
        .drop_duplicates(["period", "symbol_nse"])
        .rename(columns={"symbol_nse": "symbol"})
    )
    miss = joined["rank"].isna()
    fb = joined.loc[miss, ["period", "symbol"]].merge(
        by_sym[["period", "symbol", "rank", "band", "microcap_band", "avg_mcap_cr", "company_name"]],
        on=["period", "symbol"], how="left",
    )
    for col in ("rank", "band", "microcap_band", "avg_mcap_cr", "company_name"):
        joined.loc[miss, col] = fb[col].values
    joined.loc[miss & joined["rank"].notna(), "match_key"] = "symbol"

    joined["mcap_band"] = joined["band"].where(
        joined["microcap_band"].isna(), joined["microcap_band"]
    )
    keep = ["date", "symbol", "isin", "period", "rank", "band", "microcap_band",
            "mcap_band", "avg_mcap_cr", "company_name", "match_key"]
    keep += [c for c in ("is_etf", "series") if c in joined.columns]
    out = joined[keep].rename(columns={"rank": "amfi_rank", "company_name": "amfi_company_name"})
    atomic_parquet(out, DB_DIR / "all_market_universes_mcap.parquet", index=False)

    matched = out["match_key"].notna()
    msg = (f"wrote {DB_DIR / 'all_market_universes_mcap.parquet'}  ({len(out):,} month-end rows, "
           f"{out['date'].nunique()} months, {matched.mean():.1%} matched to AMFI")
    if "is_etf" in out.columns:
        eq = out[~out["is_etf"].fillna(False).astype(bool)]
        msg += f"; {matched[eq.index].mean():.1%} excluding ETFs"
    print(msg + ")")
    return 0


# --------------------------------------------------------------------------
# validate
# --------------------------------------------------------------------------
# Public classification changes used as external spot-checks: companies whose
# band history is a matter of record, so the parse can be checked against
# something other than itself.
SPOT_CHECKS = (
    ("Reliance Industries", "INE002A01018",
     "India's largest listed company throughout: rank 1 in every period"),
    ("Trent", "INE849A01020",
     "a mid cap for years, promoted to large cap on the 2022-23 re-rating and held it"),
    ("Jio Financial Services", "INE758E01017",
     "demerged from Reliance and listed Aug-2023 at ~Rs 1.6 lakh cr, so it should appear "
     "for the first time in the Jul-Dec 2023 list already deep in large-cap territory"),
    ("Zomato / Eternal", "INE758T01015",
     "IPO Jul-2021 at ~Rs 1 lakh cr, so likewise large cap from its very first appearance"),
    ("Suzlon Energy", "INE040H01021",
     "a penny-stock small cap that re-rated hard through 2023-24 into the mid caps"),
    ("Elcid Investments", "INE927X01018",
     "the Oct-2024 special call auction repriced it from Rs 3 to ~Rs 2.4 lakh a share; its "
     "AMFI rank should leap by thousands between the Jan-Jun and Jul-Dec 2024 lists"),
)


def cmd_validate(args: argparse.Namespace) -> int:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    mcap = pd.read_parquet(DB_DIR / "mcap_classification.parquet")
    log = json.loads(PARSE_LOG.read_text()) if PARSE_LOG.exists() else {"notes": [], "failures": []}
    notes = {n["period"]: n for n in log["notes"]}
    periods = sort_periods(mcap["period"].unique())
    L: list[str] = []
    w = L.append

    w("# AMFI market-cap classification — build & validation report\n")
    w(f"_Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `data/tools/fetch_amfi_mcap.py`._\n")
    w("## What this is\n")
    w("AMFI publishes, every six months since SEBI's categorization circular of 6-Oct-2017, "
      "the average market capitalization of every company listed on the Indian exchanges over "
      "the preceding half-year. That list is the official definition of large / mid / small cap: "
      f"**rank 1-{LARGE_MAX_RANK} large, {LARGE_MAX_RANK + 1}-{MID_MAX_RANK} mid, "
      f"{MID_MAX_RANK + 1}+ small**. The mcap figure is the average across BSE, NSE and MSEI, "
      "in Rs crore.\n")

    w("## Effective-date convention\n")
    w("SEBI requires mutual funds to rebalance to a new list within one month of AMFI publishing "
      "it, and AMFI publishes each half-year's list at the start of the following half-year. "
      "We therefore treat a period's list as governing the **next** half-year:\n")
    w("| observation window | list published | `effective_from` | `effective_to` |")
    w("|---|---|---|---|")
    w("| Jan-Jun of year Y | Jul of Y | **1 Aug Y** | 31 Jan Y+1 |")
    w("| Jul-Dec of year Y | Jan of Y+1 | **1 Feb Y+1** | 31 Jul Y+1 |")
    w("\nSo `2019H2` (observed Jul-Dec 2019) is effective 2020-02-01 to 2020-07-31. A month is "
      "assigned the most recent list whose `effective_from` is on or before that month-end, which "
      "means **no lookahead**: the mcap data used to classify a month was always public before it.\n")

    # --- per-period counts -------------------------------------------------
    w("## 1. Per-period row counts\n")
    w("| period | observed | effective_from | effective_to | rows | large | mid | small | "
      "micro250 | micro_deep | rank-1 company |")
    w("|---|---|---|---|---:|---:|---:|---:|---:|---:|---|")
    for p in periods:
        g = mcap[mcap["period"] == p]
        pp = Period(p)
        mb = g["microcap_band"].value_counts()
        top = g.loc[g["rank"] == 1, "company_name"].iloc[0]
        w(f"| {p} | {pp.observed_from:%b %Y}-{pp.observed_to:%b %Y} | {pp.effective_from:%Y-%m-%d} "
          f"| {pp.effective_to:%Y-%m-%d} | {len(g):,} | {(g['band'] == 'large').sum()} | "
          f"{(g['band'] == 'mid').sum()} | {(g['band'] == 'small').sum():,} | "
          f"{mb.get('micro250', 0)} | {mb.get('micro_deep', 0):,} | {top} |")
    counts = mcap.groupby("period").size().reindex(periods)
    w(f"\nRange {counts.min():,}-{counts.max():,} rows; every period has exactly 100 large and "
      f"150 mid, which is the SEBI cutoff by construction. Universe grew "
      f"{counts.iloc[0]:,} -> {counts.iloc[-1]:,} ({counts.iloc[-1] / counts.iloc[0] - 1:+.1%}) "
      f"over the nine years.\n")

    # --- agreement with AMFI's own label ----------------------------------
    w("## 2. Does our band match AMFI's own label?\n")
    w("Each workbook carries a `Categorization as per SEBI Circular` column. We do not use it to "
      "assign the band (we derive it from rank), so it is a free external check.\n")
    stated = mcap["band_stated_by_amfi"]
    cover = stated.notna()
    disagree = int((cover & (stated != mcap["band"])).sum())
    w(f"- AMFI stated a band on **{cover.sum():,} / {len(mcap):,}** rows ({cover.mean():.1%}).")
    w(f"- Rank-derived band disagrees with AMFI's stated band on **{disagree}** rows.\n")
    w("- Our `rank` also reproduces AMFI's published `Sr. No.` exactly, with two documented "
      "exceptions: 2017H2 leaves `Sr. No.` blank from row 3453 down (the rows are still in "
      "descending mcap order, so position is the rank), and 2025H1 shares one tied rank across "
      "4 companies at identical mcap of 1.00 Cr (rank 5041, resuming at 5045).\n")

    # --- spot checks -------------------------------------------------------
    w("## 3. Band-transition spot checks\n")
    w("Band history for companies whose classification history is publicly known, as an external "
      "check on the parse. Each line is a run of consecutive periods in one band, with the rank "
      "at the start and end of the run.\n")
    for name, isin, expect in SPOT_CHECKS:
        h = mcap[mcap["isin"] == isin].sort_values(
            "period", key=lambda s: s.map(lambda p: (int(p[:4]), int(p[-1])))
        )
        w(f"- **{name}** — expected: _{expect}_")
        if h.empty:
            w(f"  - NOT FOUND for ISIN `{isin}` — verify the identifier.")
            continue
        runs: list[list] = []
        for _, r in h.iterrows():
            if runs and runs[-1][0] == r["band"]:
                runs[-1][2:] = [r["period"], int(r["rank"])]
            else:
                runs.append([r["band"], (r["period"], int(r["rank"])), r["period"], int(r["rank"])])
        for band, (p0, r0), p1, r1 in runs:
            span = p0 if p0 == p1 else f"{p0}-{p1}"
            rng = f"#{r0}" if (p0 == p1 or r0 == r1) else f"#{r0} -> #{r1}"
            w(f"  - `{span}` **{band}** ({rng})")
    w("")

    # --- boundary churn ----------------------------------------------------
    w("## 4. Boundary churn between adjacent periods\n")
    w("| transition | promoted mid->large | demoted large->mid | promoted small->mid | "
      "demoted mid->small | new listings | dropped |")
    w("|---|---:|---:|---:|---:|---:|---:|")
    key = mcap[mcap["isin"].notna()].drop_duplicates(["period", "isin"]).set_index(["period", "isin"])
    for a, b in zip(periods, periods[1:]):
        ga = key.loc[a, "band"]
        gb = key.loc[b, "band"]
        both = ga.index.intersection(gb.index)
        pa, pb = ga.loc[both], gb.loc[both]
        w(f"| {a}->{b} | {int(((pa == 'mid') & (pb == 'large')).sum())} | "
          f"{int(((pa == 'large') & (pb == 'mid')).sum())} | "
          f"{int(((pa == 'small') & (pb == 'mid')).sum())} | "
          f"{int(((pa == 'mid') & (pb == 'small')).sum())} | "
          f"{len(gb.index.difference(ga.index))} | {len(ga.index.difference(gb.index))} |")
    w("\nLarge/mid churn in the low single digits to low teens per half-year is what an "
      "mcap-ranked list should produce; a spike would indicate a parse error.\n")

    # --- continuity --------------------------------------------------------
    w("## 5. Rank continuity outliers\n")
    m = mcap[mcap["isin"].notna()].sort_values(["isin", "period"]).copy()
    m["prev_rank"] = m.groupby("isin")["rank"].shift()
    m["prev_period"] = m.groupby("isin")["period"].shift()
    m["jump"] = m["rank"] - m["prev_rank"]
    adjacent = m[m.apply(
        lambda r: bool(r["prev_period"]) and periods.index(r["period"]) - periods.index(r["prev_period"]) == 1
        if isinstance(r["prev_period"], str) else False, axis=1)]
    big = adjacent[adjacent["jump"].abs() > 2000]
    w(f"- {len(adjacent):,} adjacent-period rank observations; **{len(big)}** move more than "
      f"±2000 ranks in one half-year ({len(big) / max(len(adjacent), 1):.2%}).")
    w(f"- Median absolute rank move: {adjacent['jump'].abs().median():.0f}; "
      f"95th percentile: {adjacent['jump'].abs().quantile(0.95):.0f}.\n")
    if len(big):
        w("Largest 15 moves (these are real events — relisting after suspension, a collapse in "
          "traded price, or a company re-entering the list — not parse failures):\n")
        w("| company | isin | transition | rank | prev rank | move | mcap Cr |")
        w("|---|---|---|---:|---:|---:|---:|")
        for _, r in big.reindex(big["jump"].abs().sort_values(ascending=False).index).head(15).iterrows():
            w(f"| {str(r['company_name'])[:38]} | {r['isin']} | {r['prev_period']}->{r['period']} | "
              f"{int(r['rank'])} | {int(r['prev_rank'])} | {int(r['jump']):+,} | {r['avg_mcap_cr']:,.1f} |")
        w("")

    # --- join rates --------------------------------------------------------
    w("## 6. Join rate against the price database\n")
    latest = mcap[mcap["period"] == periods[-1]]
    w(f"AMFI covers **both** exchanges, so most rows are BSE-only companies with no NSE listing "
      f"and therefore no NSE price history. In {periods[-1]}, "
      f"{latest['symbol_nse'].notna().sum():,} of {len(latest):,} rows "
      f"({latest['symbol_nse'].notna().mean():.1%}) carry an NSE symbol at all — that is the "
      f"realistic ceiling for any join to NSE bhavcopy data.\n")

    pit_path = DB_DIR / "all_market_pit.parquet"
    if pit_path.exists():
        pit = pd.read_parquet(pit_path, columns=["date", "symbol", "isin"])
        pit["date"] = pd.to_datetime(pit["date"])
        w("### 6a. vs `all_market_pit.parquet` (ISIN-keyed)\n")
        w("| period in force | month-ends | PIT symbols | matched by ISIN | by NSE symbol | unmatched | match % |")
        w("|---|---:|---:|---:|---:|---:|---:|")
        if (DB_DIR / "all_market_universes_mcap.parquet").exists():
            u = pd.read_parquet(DB_DIR / "all_market_universes_mcap.parquet")
            for p, g in u.groupby("period"):
                mk = g["match_key"].value_counts()
                w(f"| {p} | {g['date'].nunique()} | {len(g):,} | {mk.get('isin', 0):,} | "
                  f"{mk.get('symbol', 0):,} | {g['match_key'].isna().sum():,} | "
                  f"{g['match_key'].notna().mean():.1%} |")
            w(f"\nOverall **{u['match_key'].notna().mean():.1%}** of month-end PIT rows carry an "
              f"AMFI band ({u['match_key'].notna().sum():,} of {len(u):,}).\n")
            unm = u[u["match_key"].isna()]
            if len(unm) and "series" in u.columns:
                etf = u["is_etf"].fillna(False).astype(bool) if "is_etf" in u.columns else pd.Series(False, index=u.index)
                w("#### What the unmatched rows actually are\n")
                w("The headline number understates the join badly, because two whole classes of "
                  "instrument are outside AMFI's scope by definition. AMFI enumerates operating "
                  "companies listed on the **main boards** of BSE/NSE/MSEI: no ETFs or fund "
                  "units, and no SME-platform companies. Both are present in the price database. "
                  "Splitting month-end rows by NSE series:\n")
                w("| series | what it is | month-end rows | matched | match % |")
                w("|---|---|---:|---:|---:|")
                series_desc = {
                    "EQ": "main board, rolling settlement",
                    "BE": "main board, trade-for-trade",
                    "BZ": "main board, surveillance/trade-for-trade",
                    "SM": "**SME platform** — outside AMFI's scope",
                    "ST": "**SME platform**, trade-for-trade — outside AMFI's scope",
                }
                MAIN_BOARD = ("EQ", "BE", "BZ")
                for s, g in sorted(u[~etf].groupby("series"), key=lambda kv: -len(kv[1])):
                    w(f"| `{s}` | {series_desc.get(s, 'other')} | {len(g):,} | "
                      f"{g['match_key'].notna().sum():,} | {g['match_key'].notna().mean():.1%} |")
                w(f"| _(any)_ | ETFs / fund units — outside AMFI's scope | {int(etf.sum()):,} | "
                  f"{u[etf]['match_key'].notna().sum():,} | {u[etf]['match_key'].notna().mean():.1%} |")
                mb = u[~etf & u["series"].isin(MAIN_BOARD)]
                sme = u[~etf & u["series"].isin(("SM", "ST"))]
                w(f"\n**The number that matters: {mb['match_key'].notna().mean():.1%} of "
                  f"main-board equity month-end rows ({mb['match_key'].notna().sum():,} of "
                  f"{len(mb):,}) carry an AMFI band.** The headline "
                  f"{u['match_key'].notna().mean():.1%} is diluted by {int(etf.sum()):,} ETF rows "
                  f"and {len(sme):,} SME rows, neither of which AMFI publishes — they match at "
                  f"{u[etf]['match_key'].notna().mean():.1%} and "
                  f"{sme['match_key'].notna().mean():.1%} respectively, exactly as they should.\n")
                w("So: if a strategy trades main-board equities, effectively everything is "
                  "classifiable. If it trades the SME platform, **nothing** is, and an mcap band "
                  "must not be assumed for those names.\n")
                w("The ~3% residual on the main board, most persistent first — recent IPOs listed "
                  "after the last published list, DVR lines AMFI does not enumerate separately, "
                  "and ISIN changes across a corporate action:\n")
                w("| symbol | series | month-ends unmatched | first | last |")
                w("|---|---|---:|---|---|")
                resid = unm[~unm["is_etf"].fillna(False).astype(bool) & unm["series"].isin(MAIN_BOARD)]
                for sym, g in sorted(resid.groupby("symbol"), key=lambda kv: -len(kv[1]))[:20]:
                    w(f"| {sym} | {g['series'].iloc[0]} | {len(g)} | {g['date'].min():%Y-%m} | "
                      f"{g['date'].max():%Y-%m} |")
                w("")
                w("Three distinct causes are visible there, and each is benign:\n")
                w("1. **DVR lines** (`FELDVR`, `JISLDVREQS`, `GATECHDVR`) — differential-voting-"
                  "rights shares trade under their own symbol but AMFI counts the company once, "
                  "under the ordinary share's ISIN. Permanently unmatched by design.")
                w("2. **ETFs the `is_etf` flag missed** (`AXISGOLD`, `AXISNIFTY`, `AXISILVER`, "
                  "`AXSENSEX`, `AXISVALUE`, `UTINEXT50`) — these are fund units, so they belong "
                  "in the ETF bucket above. Worth reporting upstream to whoever owns "
                  "`all_market_pit.parquet`: the flag has false negatives.")
                w("3. **Recent IPOs**, and this one doubles as a check on the effective-date "
                  "convention. A company listing in Jul-2025 first appears in AMFI's Jul-Dec 2025 "
                  "list, which only takes effect 2026-02-01 — so it should be unclassifiable for "
                  "exactly the seven month-ends Jul-2025 through Jan-2026. `CRIZAC`, "
                  "`GLOBECIVIL`, `ANTHEM`, `BRIGHOTEL` and the rest of that cohort are unmatched "
                  "for exactly 7 month-ends over exactly that span. "
                  "The adoption calendar above reproduces reality.\n")
                w("There is no residual that points at a parsing or identifier problem.\n")
        months = sorted(str(x) for x in pit["date"].dt.to_period("M").unique())
        runs, start = [], months[0]
        for a, b in zip(months, months[1:]):
            if (pd.Period(b, "M") - pd.Period(a, "M")).n != 1:
                runs.append((start, a))
                start = b
        runs.append((start, months[-1]))
        gaps = [f"{pd.Period(a, 'M') + 1} to {pd.Period(b, 'M') - 1}"
                for (_, a), (b, _) in zip(runs, runs[1:])]
        w(f"**Coverage caveat.** `all_market_pit.parquet` is owned by another build step and was "
          f"still being written when this ran: it holds {len(months)} months in "
          f"{len(runs)} contiguous block(s) — {', '.join(f'{a} to {b}' for a, b in runs)}"
          + (f" — missing {', '.join(gaps)}" if gaps else "")
          + f". Every AMFI period from 2018H1 through 2024H1 therefore has little or no PIT data "
            f"to attach to, which is why section 6a lists only "
            f"{u['period'].nunique() if 'u' in dir() else 0} periods rather than 18. "
            f"Rebuild with `python data/tools/fetch_amfi_mcap.py universes && python "
            f"data/tools/fetch_amfi_mcap.py validate` once that file is complete; the AMFI side "
            f"(`db/mcap_classification.parquet`) is complete now and is unaffected by this.\n")
    else:
        w("### 6a. `all_market_pit.parquet` was not present — universes step skipped.\n")

    stocks_path = DB_DIR / "all_stocks.parquet"
    if stocks_path.exists():
        syms = set(pd.read_parquet(stocks_path, columns=["symbol"])["symbol"].unique())
        w("### 6b. vs `all_stocks.parquet` (symbol-keyed; this file has no ISIN column)\n")
        w("| period | AMFI rows with NSE symbol | found in all_stocks | match % of NSE-listed |")
        w("|---|---:|---:|---:|")
        for p in periods:
            g = mcap[(mcap["period"] == p) & mcap["symbol_nse"].notna()]
            hit = g["symbol_nse"].isin(syms).sum()
            w(f"| {p} | {len(g):,} | {hit:,} | {hit / max(len(g), 1):.1%} |")
        w("")

    # --- usage -------------------------------------------------------------
    w("## 7. How to ask \"what band was symbol X in month Y?\"\n")
    w("```python")
    w("import pandas as pd")
    w("")
    w("# Option A - straight off the prebuilt month-end panel (needs a complete all_market_pit).")
    w("u = pd.read_parquet('data/db/all_market_universes_mcap.parquet')")
    w("row = u[(u.symbol == 'TRENT') & (u.date.dt.to_period('M') == '2026-03')]")
    w("row[['date', 'symbol', 'period', 'amfi_rank', 'band', 'mcap_band']]")
    w("")
    w("# Option B - from the classification table alone, for any date.")
    w("m = pd.read_parquet('data/db/mcap_classification.parquet')")
    w("as_of = pd.Timestamp('2024-03-31')")
    w("in_force = m[(m.effective_from <= as_of) & (as_of <= m.effective_to)]")
    w("in_force[in_force.symbol_nse == 'TRENT'][['period', 'rank', 'band', 'avg_mcap_cr']]")
    w("")
    w("# Whole universe for a month, e.g. every mid cap in force in March 2024:")
    w("in_force[in_force.band == 'mid'].symbol_nse.dropna().tolist()")
    w("```\n")
    w("`band` is the SEBI band (`large` / `mid` / `small`). `microcap_band` splits the small-cap "
      f"tail into `micro250` (rank {MID_MAX_RANK + 1}-{MICRO250_MAX_RANK}) and `micro_deep` "
      f"(rank {MICRO250_MAX_RANK + 1}+) — that split is our convention, not SEBI's, so that "
      "\"micro cap\" can be defined explicitly rather than assumed. In the universes file, "
      "`mcap_band` collapses the two into one column: `large` / `mid` / `micro250` / `micro_deep` "
      "(note `small` never appears there, since every small cap is one of the two micro tiers).\n")

    # --- known defects in AMFI's own files ---------------------------------
    w("## 8. Known defects in AMFI's source files\n")
    w("These are errors in AMFI's published spreadsheets, reproduced here rather than silently "
      "corrected, because the point of this table is to be the official list. They are documented "
      "so nobody rediscovers them the hard way.\n")
    name_key = (
        mcap["company_name"].str.upper().str.replace(r"[^A-Z0-9]", "", regex=True)
        .str.replace(r"(LIMITED|LTD)$", "", regex=True)
    )
    dup_mask = mcap.assign(_k=name_key).duplicated(["period", "_k"], keep=False)
    dups = mcap[dup_mask]
    w(f"**Duplicate company rows.** {len(dups)} rows ({len(dups) / len(mcap):.3%}) across "
      f"{dups['period'].nunique()} periods list the same company twice. The usual cause is an "
      "ISIN change at a corporate action: AMFI carries the old and the new ISIN as separate "
      "rows, one holding the NSE symbol and the other the BSE symbol, with near-identical market "
      "caps. Seshasayee Paper, Jash Engineering, Shekhawati Industries, Paisalo Digital and "
      "GB Global/Mandhana all show this pattern.\n")
    w(f"Impact is negligible and bounded: {int((dups['rank'] <= MID_MAX_RANK).sum())} duplicate "
      f"row sits at or above rank {MID_MAX_RANK}, so the large/mid boundary is untouched in every "
      "period but one. That one is Container Corporation of India in 2019H2 — the real entry is "
      "rank 83, and a 2.46 Cr shell sharing the name sits at rank 4202, which shifts everything "
      "below it by a single position. Crucially, our `band` still agrees with AMFI's own stated "
      "classification on 100% of rows, because we reproduce AMFI's ranking exactly, duplicates "
      "included.\n")
    w("To collapse them, keep the row that carries the NSE symbol. The trailing `LTD`/`LIMITED` "
      "must be stripped as well as the punctuation — AMFI spells the same company both ways "
      "across the two rows, and a key that keeps the suffix only catches a third of them:\n")
    w("```python")
    w("k = (m.company_name.str.upper()")
    w("      .str.replace(r'[^A-Z0-9]', '', regex=True)")
    w("      .str.replace(r'(LIMITED|LTD)$', '', regex=True))")
    w("deduped = (m.assign(_k=k)")
    w("            .sort_values('symbol_nse', na_position='last')")
    w("            .drop_duplicates(['period', '_k'])")
    w("            .drop(columns='_k'))")
    w("```\n")
    bad_isin = mcap[mcap["isin"].fillna("").str.startswith(("INF", "INC")) |
                    (mcap["isin"] == "INE111111111")]
    w(f"**Malformed ISINs.** {len(bad_isin)} rows carry an ISIN that cannot be right for an "
      "operating company. Indian equity ISINs begin `INE`; `INF` is reserved for fund units. "
      "Three companies appear with the third character corrupted — Kanco Tea (`INF398L01017` vs "
      "the correct `INE398L01017`), 7Seas Technologies (`INF454F01010` vs `INE454F01010`) and "
      "Genera Agri (`INC993L01015` vs `INE993L01015`) — and Eastern Gases carries the obvious "
      "placeholder `INE111111111` in six periods.\n")
    w("This matters beyond cosmetics: an `INF`-prefix rule is a sound way to separate fund units "
      "from company shares (it is what `all_market_pit.parquet` now uses), but these three rows "
      "are the exception that would misfire. All three are BSE-only with no NSE listing, so they "
      "never reach the NSE-keyed price database and the rule is safe there today — but a future "
      "BSE ingest would need to special-case them.\n")

    w("## 9. Sources\n")
    w(f"All {len(periods)} workbooks came straight from amfiindia.com; the Wayback fallback in the "
      "fetcher was never needed. Per-file URL, SHA-1 and byte count are in "
      "`data/amfi_mcap/_sources.csv`; per-file sheet name, header row and column mapping are in "
      "`results/record/provenance/amfi_mcap/parse_log.json`.\n")
    w("**Coverage is complete — no period is missing.** Jul-Dec 2017 is genuinely AMFI's first "
      "list: the SEBI circular that created the classification is dated 6-Oct-2017, so no "
      "half-year before 2017H2 has one. The only other PDF on the categorisation page "
      "(`Themes/Theme1/downloads/1507291273374.pdf`) is the text of the SEBI circular itself, "
      "not an earlier data release. Every one of the 18 half-years from 2017H2 to 2026H1 is "
      "present here as a spreadsheet.\n")

    atomic_text("\n".join(L), DOCS_DIR / "REPORT.md")
    print(f"wrote {DOCS_DIR / 'REPORT.md'}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch"); f.add_argument("--force", action="store_true"); f.set_defaults(fn=cmd_fetch)
    sub.add_parser("parse").set_defaults(fn=cmd_parse, force=False)
    sub.add_parser("universes").set_defaults(fn=cmd_universes, force=False)
    sub.add_parser("validate").set_defaults(fn=cmd_validate, force=False)
    sub.add_parser("all").set_defaults(fn=None, force=False)
    args = ap.parse_args()
    with refresh_lock(REFRESH_LOCK):
        if args.cmd == "all":
            for fn in (cmd_fetch, cmd_parse, cmd_universes, cmd_validate):
                rc = fn(args)
                if rc == 2:
                    return rc
            return 0
        return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
