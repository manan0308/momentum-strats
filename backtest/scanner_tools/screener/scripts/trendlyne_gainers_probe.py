"""Trendlyne gainer endpoint probe and ingestion scaffold.

This script is intentionally conservative:

* it has no hardcoded Trendlyne token, cookie, or bearer credential;
* optional auth material is read only from environment variables;
* saved outputs redact known-sensitive header values;
* rows without a numeric 6M return, listing age, or enough local bars are
  tagged as ``insufficient_6m_history`` instead of being ranked as gainers.

Typical reverse-engineering workflow:

    python -m scripts.trendlyne_gainers_probe --input-har trendlyne.har
    python -m scripts.trendlyne_gainers_probe --input-json payload.json --as-of 2026-04-27
    python -m scripts.trendlyne_gainers_probe \\
        --input-table 1m_paste.txt --window 1M --as-of 2026-04-28

Authenticated fetches can be tried with environment-provided headers only:

    export TRENDLYNE_COOKIE='...'
    python -m scripts.trendlyne_gainers_probe --url 'https://...'
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import logging
import os
import re
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from difflib import get_close_matches
from html import unescape
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import duckdb

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import CONSTITUENTS_JSON, DATA_DIR, DB_PATH  # noqa: E402

LOGGER = logging.getLogger(__name__)

ENDPOINT_KEYWORDS = (
    "gainer",
    "gainers",
    "stock-screener",
    "screener",
    "price",
    "momentum",
    "six",
    "6m",
    "6month",
)
SYMBOL_KEYS = (
    "symbol",
    "nse_symbol",
    "nseSymbol",
    "nsecode",
    "nse_code",
    "stock_code",
    "stockCode",
    "ticker",
    "NSE Code",
)
NAME_KEYS = ("name", "stock_name", "stockName", "company", "company_name", "Company")
RETURN_6M_KEYS = (
    "return_6m",
    "returns_6m",
    "six_month_return",
    "six_month_return_pct",
    "sixMonthReturn",
    "sixMonthReturnPct",
    "chg_6m",
    "per_chg_6m",
    "price_change_6m",
    "6m",
    "6M",
    "6M %",
    "6M Return",
)
LISTING_DATE_KEYS = ("listing_date", "listingDate", "list_date", "ipo_date", "IPO Date")
SENSITIVE_HEADER_RE = re.compile(r"(authorization|cookie|csrf|token|session|jwt)", re.I)
MIN_6M_TRADING_BARS = 126
WINDOWS = ("1W", "1M", "3M", "6M")
HEADER_ALIASES = {
    "rank": ("rank", "srno", "sno", "no"),
    "symbol": (
        "symbol",
        "nse",
        "nsecode",
        "nse_symbol",
        "nsesymbol",
        "stockcode",
        "ticker",
    ),
    "company": (
        "stock",
        "stockname",
        "company",
        "companyname",
        "name",
        "security",
        "securityname",
    ),
    "return": (
        "return",
        "returns",
        "returnpct",
        "returnpercent",
        "gain",
        "gainpct",
        "gainpercent",
        "change",
        "changepct",
        "changepercent",
    ),
}


@dataclass
class CandidateEndpoint:
    url: str
    method: str | None = None
    status: int | None = None
    content_type: str | None = None
    matched_keywords: list[str] | None = None
    source: str | None = None


@dataclass
class NormalizedGainerRow:
    symbol: str | None
    ticker: str | None
    name: str | None
    return_6m_pct: float | None
    six_month_status: str
    six_month_reason: str | None
    raw: dict[str, Any]


@dataclass
class TrendlyneLabelRow:
    label_as_of: str
    window: str
    rank: int | None
    symbol: str | None
    ticker: str | None
    company: str | None
    trendlyne_return_pct: float | None
    source: str
    source_file: str
    parser_status: str
    parser_reason: str | None
    raw_text: str


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value[:10])
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid date {value!r}; expected YYYY-MM-DD") from exc


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _loads_json_maybe(text: str) -> Any | None:
    text = text.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _redact_header(name: str, value: str) -> str:
    if SENSITIVE_HEADER_RE.search(name):
        return "<redacted>"
    return value


def _redact_url(url: str) -> str:
    return re.sub(
        r"([?&](?:token|auth|session|csrf|jwt|apikey|api_key)=)[^&]+",
        r"\1<redacted>",
        url,
        flags=re.I,
    )


def _find_urls_in_text(text: str) -> list[str]:
    patterns = [
        r"https?://[^\s\"'<>]+",
        r"(?:/api/|/ajax/|/equity/|/stock/|/screen/|/screener/)[^\s\"'<>]+",
    ]
    urls: list[str] = []
    for pattern in patterns:
        for match in re.findall(pattern, text):
            cleaned = unescape(match).rstrip(").,;")
            if cleaned not in urls:
                urls.append(cleaned)
    return urls


def _endpoint_keywords(url: str) -> list[str]:
    lower = url.lower()
    return [kw for kw in ENDPOINT_KEYWORDS if kw in lower]


def candidates_from_html(path: Path) -> list[CandidateEndpoint]:
    text = _read_text(path)
    candidates: list[CandidateEndpoint] = []
    for url in _find_urls_in_text(text):
        keywords = _endpoint_keywords(url)
        if keywords:
            candidates.append(
                CandidateEndpoint(
                    url=_redact_url(url),
                    method="GET",
                    matched_keywords=keywords,
                    source=str(path),
                )
            )
    return candidates


def candidates_and_payloads_from_har(path: Path) -> tuple[list[CandidateEndpoint], list[Any]]:
    payload = json.loads(_read_text(path))
    entries = payload.get("log", {}).get("entries", []) if isinstance(payload, dict) else []
    candidates: list[CandidateEndpoint] = []
    json_payloads: list[Any] = []
    for entry in entries:
        request = entry.get("request", {}) if isinstance(entry, dict) else {}
        response = entry.get("response", {}) if isinstance(entry, dict) else {}
        url = str(request.get("url") or "")
        keywords = _endpoint_keywords(url)
        content = response.get("content", {}) if isinstance(response, dict) else {}
        mime = str(content.get("mimeType") or "")
        text = content.get("text")
        status = response.get("status")
        if keywords:
            candidates.append(
                CandidateEndpoint(
                    url=_redact_url(url),
                    method=request.get("method"),
                    status=int(status) if isinstance(status, int) else None,
                    content_type=mime,
                    matched_keywords=keywords,
                    source=str(path),
                )
            )
        if isinstance(text, str) and (
            "json" in mime.lower() or text.strip().startswith(("{", "["))
        ):
            parsed = _loads_json_maybe(text)
            if parsed is not None:
                json_payloads.append(parsed)
    return candidates, json_payloads


def _walk_json(obj: Any) -> list[Any]:
    found: list[Any] = []
    if isinstance(obj, dict):
        found.append(obj)
        for value in obj.values():
            found.extend(_walk_json(value))
    elif isinstance(obj, list):
        found.append(obj)
        for value in obj:
            found.extend(_walk_json(value))
    return found


def _row_signal_score(row: dict[str, Any]) -> int:
    keys = set(row)
    score = 0
    if any(key in keys for key in SYMBOL_KEYS):
        score += 3
    if any(key in keys for key in NAME_KEYS):
        score += 1
    if any(key in keys for key in RETURN_6M_KEYS):
        score += 3
    joined = " ".join(str(key).lower() for key in keys)
    if "6m" in joined or "six" in joined:
        score += 1
    if "gain" in joined or "return" in joined:
        score += 1
    return score


def extract_candidate_rows(payloads: list[Any]) -> list[dict[str, Any]]:
    """Find likely gainer row dicts in arbitrary Trendlyne-ish JSON payloads."""
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for payload in payloads:
        for node in _walk_json(payload):
            if not isinstance(node, list) or not node:
                continue
            dict_rows = [item for item in node if isinstance(item, dict)]
            if len(dict_rows) < 2:
                continue
            scored = [(row, _row_signal_score(row)) for row in dict_rows]
            if max(score for _, score in scored) < 4:
                continue
            for row, score in scored:
                if score < 3:
                    continue
                stable = json.dumps(row, sort_keys=True, default=str)
                if stable in seen:
                    continue
                seen.add(stable)
                rows.append(row)
    return rows


def _first_value(row: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    lower_map = {str(k).lower(): k for k in row}
    for key in keys:
        actual = lower_map.get(key.lower())
        if actual is not None and row[actual] not in (None, ""):
            return row[actual]
    return None


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, int | float):
        return float(value)
    text = str(value).strip().replace(",", "").replace("%", "")
    if not text or text.lower() in {"na", "n/a", "-", "--", "none", "null"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _normalize_symbol(value: Any) -> tuple[str | None, str | None]:
    if value is None:
        return None, None
    symbol = str(value).strip().upper()
    symbol = re.sub(r"\.(NS|BO)$", "", symbol)
    symbol = re.sub(r"[^A-Z0-9&-]", "", symbol)
    if not symbol:
        return None, None
    return symbol, f"{symbol}.NS"


def _normalize_window(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip().upper().replace(" ", "")
    aliases = {
        "1": "1M",
        "1W": "1W",
        "1WK": "1W",
        "1WEEK": "1W",
        "ONE_WEEK": "1W",
        "WEEK": "1W",
        "1M": "1M",
        "1MO": "1M",
        "1MON": "1M",
        "1MONTH": "1M",
        "ONE_MONTH": "1M",
        "3": "3M",
        "3M": "3M",
        "3MO": "3M",
        "3MON": "3M",
        "3MONTH": "3M",
        "THREE_MONTH": "3M",
        "6": "6M",
        "6M": "6M",
        "6MO": "6M",
        "6MON": "6M",
        "6MONTH": "6M",
        "SIX_MONTH": "6M",
    }
    return aliases.get(cleaned)


def _clean_header(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def _canonical_name(value: str | None) -> str:
    if not value:
        return ""
    text = value.lower()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    stopwords = {
        "ltd",
        "limited",
        "india",
        "ind",
        "co",
        "company",
        "corp",
        "corporation",
        "the",
        "pvt",
        "private",
        "plc",
    }
    parts = [part for part in text.split() if part not in stopwords]
    return " ".join(parts)


def _load_symbol_aliases() -> tuple[set[str], dict[str, str], dict[str, str]]:
    """Load a small symbol/name matcher from the local universe JSON."""
    symbols: set[str] = set()
    alias_to_symbol: dict[str, str] = {}
    company_by_symbol: dict[str, str] = {}
    if not CONSTITUENTS_JSON.exists():
        return symbols, alias_to_symbol, company_by_symbol

    try:
        entries = json.loads(CONSTITUENTS_JSON.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return symbols, alias_to_symbol, company_by_symbol

    if not isinstance(entries, list):
        return symbols, alias_to_symbol, company_by_symbol

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        raw_ticker = entry.get("ticker")
        symbol, _ = _normalize_symbol(raw_ticker)
        if symbol is None:
            continue
        symbols.add(symbol)
        company = str(entry.get("name") or "").strip()
        if company:
            company_by_symbol.setdefault(symbol, company)
            canonical = _canonical_name(company)
            if canonical:
                alias_to_symbol.setdefault(canonical, symbol)
        alias_to_symbol.setdefault(_canonical_name(symbol), symbol)
    return symbols, alias_to_symbol, company_by_symbol


def _split_pasted_line(line: str) -> list[str]:
    stripped = line.strip()
    if not stripped:
        return []
    if "|" in stripped:
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
    elif "\t" in stripped:
        cells = [cell.strip() for cell in stripped.split("\t")]
    elif "," in stripped:
        try:
            cells = next(csv.reader([stripped]))
        except csv.Error:
            cells = [cell.strip() for cell in stripped.split(",")]
    else:
        cells = [cell.strip() for cell in re.split(r"\s{2,}", stripped) if cell.strip()]
    return [cell for cell in cells if cell != ""]


def _csv_rows_or_pasted_lines(text: str) -> list[list[str]]:
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t|;")
        rows = [
            [cell.strip() for cell in row]
            for row in csv.reader(io.StringIO(text), dialect)
            if any(cell.strip() for cell in row)
        ]
    except csv.Error:
        rows = []

    if rows and max(len(row) for row in rows) > 1:
        return rows
    return [_split_pasted_line(line) for line in text.splitlines() if _split_pasted_line(line)]


def _looks_like_header(cells: list[str]) -> bool:
    cleaned = {_clean_header(cell) for cell in cells}
    known = {alias for aliases in HEADER_ALIASES.values() for alias in aliases}
    known |= {"1m", "3m", "6m", "onemonth", "threemonth", "sixmonth"}
    return bool(cleaned & known) and not _to_float(cells[0])


def _header_value(
    row: dict[str, str],
    aliases: tuple[str, ...],
    *,
    window: str | None = None,
) -> str | None:
    if window:
        preferred = {
            _clean_header(window),
            _clean_header(f"{window} return"),
            _clean_header(f"{window} returns"),
            _clean_header(f"{window} return %"),
            _clean_header(f"{window} gain %"),
        }
        for key in preferred:
            value = row.get(key)
            if value not in (None, ""):
                return value

    for alias in aliases:
        value = row.get(alias)
        if value not in (None, ""):
            return value
    for key, value in row.items():
        if value in (None, ""):
            continue
        if any(alias in key for alias in aliases):
            return value
    return None


def _infer_symbol(
    *,
    company: str | None,
    cells: list[str],
    symbols: set[str],
    alias_to_symbol: dict[str, str],
) -> tuple[str | None, str | None]:
    for cell in cells:
        symbol, ticker = _normalize_symbol(cell)
        if symbol in symbols:
            return symbol, ticker

    canonical = _canonical_name(company)
    if canonical in alias_to_symbol:
        symbol = alias_to_symbol[canonical]
        return symbol, f"{symbol}.NS"

    if canonical:
        matches = get_close_matches(canonical, alias_to_symbol.keys(), n=1, cutoff=0.9)
        if matches:
            symbol = alias_to_symbol[matches[0]]
            return symbol, f"{symbol}.NS"
    return None, None


def _row_dict_from_cells(headers: list[str], cells: list[str]) -> dict[str, str]:
    cleaned_headers = [_clean_header(header) for header in headers]
    return {
        header: cells[index].strip()
        for index, header in enumerate(cleaned_headers)
        if header and index < len(cells)
    }


def _rank_from_value(value: Any) -> int | None:
    number = _to_float(value)
    if number is None:
        return None
    return int(number)


def _return_from_cells(cells: list[str]) -> float | None:
    percent_cells = [cell for cell in cells if "%" in cell]
    candidates = percent_cells if percent_cells else cells
    for cell in reversed(candidates):
        value = _to_float(cell)
        if value is not None and -100.0 <= value <= 1000.0:
            return value
    return None


def _first_text_cell(cells: list[str]) -> str | None:
    for cell in cells:
        if _to_float(cell) is not None:
            continue
        symbol, _ = _normalize_symbol(cell)
        if symbol and symbol == cell.strip().upper().replace(".NS", ""):
            continue
        if re.search(r"[A-Za-z]", cell):
            return cell.strip()
    return None


def labels_from_pasted_table(
    path: Path,
    *,
    window: str,
    label_as_of: date,
) -> list[TrendlyneLabelRow]:
    """Parse a Trendlyne copied table or CSV export into stable label rows."""
    normalized_window = _normalize_window(window)
    if normalized_window not in WINDOWS:
        raise ValueError(f"--window must be one of {', '.join(WINDOWS)}")

    rows = _csv_rows_or_pasted_lines(_read_text(path))
    if not rows:
        return []

    symbols, alias_to_symbol, company_by_symbol = _load_symbol_aliases()
    header: list[str] | None = rows[0] if _looks_like_header(rows[0]) else None
    data_rows = rows[1:] if header else rows
    parsed: list[TrendlyneLabelRow] = []
    seen: set[tuple[str, str]] = set()

    for index, cells in enumerate(data_rows, start=1):
        raw_text = " | ".join(cells)
        row_map = _row_dict_from_cells(header, cells) if header else {}
        rank = _rank_from_value(
            _header_value(row_map, HEADER_ALIASES["rank"]) if row_map else None
        )
        company = _header_value(row_map, HEADER_ALIASES["company"]) if row_map else None
        symbol_value = _header_value(row_map, HEADER_ALIASES["symbol"]) if row_map else None
        return_value = (
            _header_value(row_map, HEADER_ALIASES["return"], window=normalized_window)
            if row_map
            else None
        )

        if rank is None and cells:
            rank = _rank_from_value(cells[0])
        if company is None:
            company = _first_text_cell(cells[1:] if rank is not None else cells)
        return_pct = _return_from_cells(cells) if return_value is None else _to_float(return_value)

        symbol, ticker = _normalize_symbol(symbol_value)
        if symbol is None:
            symbol, ticker = _infer_symbol(
                company=company,
                cells=cells,
                symbols=symbols,
                alias_to_symbol=alias_to_symbol,
            )
        if company is None and symbol in company_by_symbol:
            company = company_by_symbol[symbol]

        status = "ok"
        reason: str | None = None
        if symbol is None:
            status = "unmapped_symbol"
            reason = "Could not map pasted row to a local Nifty500 symbol."
        elif return_pct is None:
            status = "missing_return_pct"
            reason = "Could not parse the gainer return percentage from the row."

        dedupe_key = (normalized_window, symbol or raw_text)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)

        parsed.append(
            TrendlyneLabelRow(
                label_as_of=label_as_of.isoformat(),
                window=normalized_window,
                rank=rank if rank is not None else index,
                symbol=symbol,
                ticker=ticker,
                company=company,
                trendlyne_return_pct=return_pct,
                source="trendlyne_paste",
                source_file=str(path),
                parser_status=status,
                parser_reason=reason,
                raw_text=raw_text,
            )
        )
    parsed.sort(key=lambda row: (row.rank if row.rank is not None else 999999, row.symbol or ""))
    return parsed


def write_label_csv(
    rows: list[TrendlyneLabelRow],
    out_dir: Path,
    label_as_of: date,
    window: str,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"trendlyne_gainers_{label_as_of.isoformat()}_{window}.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "label_as_of",
                "window",
                "rank",
                "symbol",
                "ticker",
                "company",
                "trendlyne_return_pct",
                "source",
                "source_file",
                "parser_status",
                "parser_reason",
                "raw_text",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(asdict(row))
    return path


def _parse_listing_date(row: dict[str, Any]) -> date | None:
    value = _first_value(row, LISTING_DATE_KEYS)
    if value is None:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _local_bar_count(
    con: duckdb.DuckDBPyConnection | None, ticker: str | None, as_of: date
) -> int | None:
    if con is None or ticker is None:
        return None
    row = con.execute(
        """
        SELECT count(*)
        FROM (
            SELECT date
            FROM ohlcv
            WHERE ticker = ? AND date <= ?
            ORDER BY date DESC
            LIMIT ?
        )
        """,
        [ticker, as_of, MIN_6M_TRADING_BARS],
    ).fetchone()
    return int(row[0]) if row else 0


def normalize_rows(
    rows: list[dict[str, Any]],
    *,
    as_of: date,
    db_path: Path | None,
) -> list[NormalizedGainerRow]:
    con: duckdb.DuckDBPyConnection | None = None
    if db_path and db_path.exists():
        con = duckdb.connect(str(db_path), read_only=True)
    try:
        normalized: list[NormalizedGainerRow] = []
        for row in rows:
            symbol, ticker = _normalize_symbol(_first_value(row, SYMBOL_KEYS))
            name_value = _first_value(row, NAME_KEYS)
            ret_6m = _to_float(_first_value(row, RETURN_6M_KEYS))
            status = "ok"
            reason: str | None = None

            if ret_6m is None:
                status = "insufficient_6m_history"
                reason = "Trendlyne payload has no numeric 6M return for this row."

            listing_date = _parse_listing_date(row)
            if listing_date is not None and listing_date > as_of - timedelta(days=183):
                status = "insufficient_6m_history"
                reason = (
                    f"Listing date {listing_date.isoformat()} is less than "
                    "six calendar months before as_of."
                )

            bar_count = _local_bar_count(con, ticker, as_of)
            if bar_count is not None and bar_count < MIN_6M_TRADING_BARS:
                status = "insufficient_6m_history"
                reason = (
                    f"Local DB has {bar_count}/{MIN_6M_TRADING_BARS} bars through "
                    f"{as_of.isoformat()}."
                )

            normalized.append(
                NormalizedGainerRow(
                    symbol=symbol,
                    ticker=ticker,
                    name=str(name_value) if name_value is not None else None,
                    return_6m_pct=ret_6m,
                    six_month_status=status,
                    six_month_reason=reason,
                    raw=row,
                )
            )
        normalized.sort(
            key=lambda r: (
                r.six_month_status != "ok",
                -(r.return_6m_pct if r.return_6m_pct is not None else float("-inf")),
                r.symbol or "",
            )
        )
        return normalized
    finally:
        if con is not None:
            con.close()


def _headers_from_env(args: argparse.Namespace) -> dict[str, str]:
    headers: dict[str, str] = {
        "User-Agent": os.environ.get(args.user_agent_env)
        or "Mozilla/5.0 (compatible; Nifty500ResearchBot/0.1)",
        "Accept": "application/json,text/html;q=0.9,*/*;q=0.8",
    }
    cookie = os.environ.get(args.cookie_env)
    if cookie:
        headers["Cookie"] = cookie
    csrf = os.environ.get(args.csrf_env)
    if csrf:
        headers["X-CSRFToken"] = csrf
    header_blob = os.environ.get(args.header_env)
    if header_blob:
        parsed = _loads_json_maybe(header_blob)
        if isinstance(parsed, dict):
            headers.update({str(k): str(v) for k, v in parsed.items()})
        elif ":" in header_blob:
            name, value = header_blob.split(":", 1)
            headers[name.strip()] = value.strip()
        else:
            raise ValueError(
                f"{args.header_env} must be JSON headers or a single 'Name: value' header"
            )
    return headers


def fetch_url(args: argparse.Namespace) -> tuple[str, str]:
    headers = _headers_from_env(args)
    safe_headers = {name: _redact_header(name, value) for name, value in headers.items()}
    LOGGER.info("fetching %s with headers %s", _redact_url(args.url), safe_headers)
    body = None
    if args.body_file:
        body = args.body_file.read_bytes()
    req = Request(args.url, data=body, method=args.method.upper(), headers=headers)
    try:
        with urlopen(req, timeout=args.timeout) as resp:
            content_type = resp.headers.get("Content-Type", "")
            raw = resp.read().decode("utf-8", errors="replace")
            return content_type, raw
    except HTTPError as exc:
        raise RuntimeError(
            f"Trendlyne fetch returned HTTP {exc.code}. If auth is required, provide "
            f"cookies/headers via {args.cookie_env}, {args.csrf_env}, or {args.header_env}; "
            "do not hardcode them in this script."
        ) from exc
    except URLError as exc:
        raise RuntimeError(f"Trendlyne fetch failed: {exc}") from exc


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Probe Trendlyne gainer endpoints and normalize candidate gainer rows.",
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--input-har", type=Path, help="Browser HAR export to inspect.")
    source.add_argument("--input-html", type=Path, help="Saved Trendlyne page HTML to inspect.")
    source.add_argument("--input-json", type=Path, help="Saved JSON payload to normalize.")
    source.add_argument("--input-table", type=Path, help="Copied Trendlyne table or CSV export.")
    source.add_argument("--url", type=str, help="Endpoint/page URL to fetch.")
    parser.add_argument("--method", default="GET", choices=["GET", "POST"], help="Fetch method.")
    parser.add_argument("--body-file", type=Path, help="Optional POST body file.")
    parser.add_argument("--timeout", type=int, default=30, help="Fetch timeout seconds.")
    parser.add_argument("--as-of", type=_iso_date, default=date.today(), help="As-of date.")
    parser.add_argument("--window", choices=WINDOWS, help="Gainer window for --input-table.")
    parser.add_argument(
        "--db", type=Path, default=DB_PATH, help="Local DB for 6M bar-count checks."
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DATA_DIR / "reports" / "trendlyne",
        help="Output directory.",
    )
    parser.add_argument(
        "--labels-out-dir",
        type=Path,
        default=DATA_DIR / "trendlyne",
        help="Output directory for pasted Trendlyne label CSVs.",
    )
    parser.add_argument("--cookie-env", default="TRENDLYNE_COOKIE")
    parser.add_argument("--csrf-env", default="TRENDLYNE_CSRF_TOKEN")
    parser.add_argument("--header-env", default="TRENDLYNE_AUTH_HEADER")
    parser.add_argument("--user-agent-env", default="TRENDLYNE_USER_AGENT")
    parser.add_argument("--verbose", "-v", action="store_true")
    return parser.parse_args(argv)


def _write_outputs(
    out_dir: Path,
    *,
    candidates: list[CandidateEndpoint],
    rows: list[NormalizedGainerRow],
    as_of: date,
) -> tuple[Path, Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    endpoints_path = out_dir / f"trendlyne_candidate_endpoints_{stamp}.json"
    rows_path = out_dir / f"trendlyne_gainers_normalized_{stamp}.json"
    csv_path = out_dir / f"trendlyne_gainers_normalized_{stamp}.csv"

    endpoints_path.write_text(
        json.dumps([asdict(c) for c in candidates], indent=2, sort_keys=True),
        encoding="utf-8",
    )
    rows_path.write_text(
        json.dumps(
            {
                "as_of": as_of.isoformat(),
                "min_6m_trading_bars": MIN_6M_TRADING_BARS,
                "rows": [asdict(row) for row in rows],
            },
            indent=2,
            sort_keys=True,
            default=str,
        ),
        encoding="utf-8",
    )
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "symbol",
                "ticker",
                "name",
                "return_6m_pct",
                "six_month_status",
                "six_month_reason",
            ]
        )
        for row in rows:
            writer.writerow(
                [
                    row.symbol,
                    row.ticker,
                    row.name,
                    row.return_6m_pct,
                    row.six_month_status,
                    row.six_month_reason,
                ]
            )
    return endpoints_path, rows_path, csv_path


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    candidates: list[CandidateEndpoint] = []
    payloads: list[Any] = []

    if args.input_table:
        if args.window is None:
            raise ValueError("--window is required with --input-table")
        label_rows = labels_from_pasted_table(
            args.input_table,
            window=args.window,
            label_as_of=args.as_of,
        )
        csv_path = write_label_csv(label_rows, args.labels_out_dir, args.as_of, args.window)
        ok = sum(1 for row in label_rows if row.parser_status == "ok")
        print(f"label rows: {len(label_rows)} ({ok} mapped) -> {csv_path}")
        if args.window == "6M":
            print(
                "6M rows were imported, but downstream mining still requires a complete "
                "Trendlyne 6M list before treating that window as sufficient."
            )
        return 0

    if args.input_har:
        candidates, payloads = candidates_and_payloads_from_har(args.input_har)
    elif args.input_html:
        candidates = candidates_from_html(args.input_html)
        parsed = _loads_json_maybe(_read_text(args.input_html))
        if parsed is not None:
            payloads.append(parsed)
    elif args.input_json:
        payloads.append(json.loads(_read_text(args.input_json)))
    elif args.url:
        content_type, text = fetch_url(args)
        candidates.append(
            CandidateEndpoint(
                url=_redact_url(args.url),
                method=args.method.upper(),
                content_type=content_type,
                matched_keywords=_endpoint_keywords(args.url),
                source="fetch",
            )
        )
        parsed = _loads_json_maybe(text)
        if parsed is not None:
            payloads.append(parsed)
        else:
            for url in _find_urls_in_text(text):
                keywords = _endpoint_keywords(url)
                if keywords:
                    candidates.append(
                        CandidateEndpoint(
                            url=_redact_url(url),
                            method="GET",
                            matched_keywords=keywords,
                            source=args.url,
                        )
                    )
    else:
        LOGGER.warning("no input supplied; writing empty scaffold outputs")

    candidate_rows = extract_candidate_rows(payloads)
    normalized = normalize_rows(candidate_rows, as_of=args.as_of, db_path=args.db.resolve())
    endpoints_path, rows_path, csv_path = _write_outputs(
        args.out_dir,
        candidates=candidates,
        rows=normalized,
        as_of=args.as_of,
    )

    print(f"candidate endpoints: {len(candidates)} -> {endpoints_path}")
    print(f"candidate rows: {len(candidate_rows)}")
    print(f"normalized rows: {len(normalized)} -> {rows_path}")
    print(f"csv rows: {csv_path}")
    insufficient = sum(1 for row in normalized if row.six_month_status != "ok")
    if insufficient:
        print(
            f"6M-insufficient rows: {insufficient}; these are tagged and excluded "
            "from any gainer ranking decision."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
