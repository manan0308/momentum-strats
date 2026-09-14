"""NSE archive URL helpers and downloader scaffold.

The NSE report UI is intentionally not queried here. Callers can build a small
set of official/public archive URL candidates for a trade date and then attempt
downloads directly. Report names are based on NSE circulars for CM common
bhavcopy / PR zip files and the public ``nsearchives.nseindia.com`` archive.
"""

from __future__ import annotations

import io
import logging
import zipfile
from dataclasses import dataclass
from datetime import date
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)

NSE_ALL_REPORTS_URL = "https://www.nseindia.com/all-reports"
_NSE_ARCHIVES_BASE = "https://nsearchives.nseindia.com"
_DEFAULT_TIMEOUT_SECONDS = 30


@dataclass(frozen=True)
class NseArchiveCandidate:
    trade_date: date
    kind: str
    url: str
    filename: str
    zipped: bool
    description: str


@dataclass(frozen=True)
class NseArchiveDownload:
    candidate: NseArchiveCandidate
    content: bytes


@dataclass(frozen=True)
class NseArchiveCsv:
    filename: str
    content: bytes


class NseArchiveDownloadError(RuntimeError):
    """Raised when no archive candidate can be downloaded."""


def _coerce_date(value: date | str) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def archive_url_candidates(trade_date: date | str) -> tuple[NseArchiveCandidate, ...]:
    """Return candidate NSE archive URLs for an equity cash-market trade date.

    The order prefers richer common bhavcopy files, then the lighter security
    price-volume CSV. Weekends/holidays naturally return 404 from NSE.
    """
    d = _coerce_date(trade_date)
    ddmmyyyy = d.strftime("%d%m%Y")
    ddmmyy = d.strftime("%d%m%y")
    yyyymmdd = d.strftime("%Y%m%d")
    mon = d.strftime("%b").upper()

    return (
        NseArchiveCandidate(
            trade_date=d,
            kind="cm_udiff_common_bhavcopy_zip",
            url=f"{_NSE_ARCHIVES_BASE}/content/cm/"
            f"BhavCopy_NSE_CM_0_0_0_{yyyymmdd}_F_0000.csv.zip",
            filename=f"BhavCopy_NSE_CM_0_0_0_{yyyymmdd}_F_0000.csv.zip",
            zipped=True,
            description="CM UDiFF common bhavcopy zip",
        ),
        NseArchiveCandidate(
            trade_date=d,
            kind="security_price_volume_csv",
            url=f"{_NSE_ARCHIVES_BASE}/products/content/sec_bhavdata_full_{ddmmyyyy}.csv",
            filename=f"sec_bhavdata_full_{ddmmyyyy}.csv",
            zipped=False,
            description="Security-wise price-volume CSV",
        ),
        NseArchiveCandidate(
            trade_date=d,
            kind="pr_bhavcopy_zip",
            url=f"{_NSE_ARCHIVES_BASE}/archives/equities/bhavcopy/pr/PR{ddmmyy}.zip",
            filename=f"PR{ddmmyy}.zip",
            zipped=True,
            description="Bhavcopy PR zip",
        ),
        NseArchiveCandidate(
            trade_date=d,
            kind="legacy_cm_bhavcopy_zip",
            url=f"{_NSE_ARCHIVES_BASE}/content/historical/EQUITIES/{d.year}/{mon}/"
            f"cm{d:%d}{mon}{d.year}bhav.csv.zip",
            filename=f"cm{d:%d}{mon}{d.year}bhav.csv.zip",
            zipped=True,
            description="Legacy CM bhavcopy zip",
        ),
    )


def default_headers() -> dict[str, str]:
    """Headers that make direct archive downloads behave like browser downloads."""
    return {
        "User-Agent": "Mozilla/5.0 (compatible; nifty500-screener/0.1)",
        "Accept": "text/csv,application/zip,application/octet-stream,*/*",
        "Referer": NSE_ALL_REPORTS_URL,
    }


def _download_bytes(
    url: str,
    *,
    timeout: int = _DEFAULT_TIMEOUT_SECONDS,
    headers: dict[str, str] | None = None,
) -> bytes:
    request = Request(url, headers=headers or default_headers())
    with urlopen(request, timeout=timeout) as response:
        return response.read()


def download_bhavcopy(
    trade_date: date | str,
    *,
    timeout: int = _DEFAULT_TIMEOUT_SECONDS,
    candidates: tuple[NseArchiveCandidate, ...] | None = None,
) -> NseArchiveDownload:
    """Download the first available NSE bhavcopy candidate for ``trade_date``."""
    errors: list[str] = []
    for candidate in candidates or archive_url_candidates(trade_date):
        try:
            return NseArchiveDownload(
                candidate=candidate,
                content=_download_bytes(candidate.url, timeout=timeout),
            )
        except (HTTPError, URLError, TimeoutError) as exc:
            errors.append(f"{candidate.kind}: {exc}")
            logger.debug("NSE archive candidate failed: %s", errors[-1])

    d = _coerce_date(trade_date)
    detail = "; ".join(errors) if errors else "no candidates configured"
    raise NseArchiveDownloadError(f"No NSE archive download available for {d}: {detail}")


def extract_csv(download: NseArchiveDownload, *, member_name: str | None = None) -> NseArchiveCsv:
    """Return a CSV payload from a downloaded NSE archive.

    For zip files, ``member_name`` can select a specific member. Without it, the
    largest CSV member is returned, which matches the common bhavcopy/PR zips.
    """
    candidate = download.candidate
    if not candidate.zipped:
        return NseArchiveCsv(filename=candidate.filename, content=download.content)

    with zipfile.ZipFile(io.BytesIO(download.content)) as zf:
        csv_members = [name for name in zf.namelist() if name.lower().endswith(".csv")]
        if member_name is not None:
            if member_name not in zf.namelist():
                raise KeyError(f"{member_name!r} not found in {candidate.filename}")
            selected = member_name
        elif csv_members:
            selected = max(csv_members, key=lambda name: zf.getinfo(name).file_size)
        else:
            raise ValueError(f"{candidate.filename} does not contain a CSV member")
        return NseArchiveCsv(filename=selected, content=zf.read(selected))
