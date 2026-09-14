"""Dhan instrument/security-id resolution helpers."""

from __future__ import annotations

import csv
import logging
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

logger = logging.getLogger(__name__)

DHAN_SCRIP_MASTER_URL = "https://images.dhan.co/api-data/api-scrip-master-detailed.csv"


@dataclass(frozen=True)
class DhanInstrument:
    """Dhan historical-data instrument identity."""

    security_id: str
    exchange_segment: str = "NSE_EQ"
    instrument: str = "EQUITY"
    expiry_code: int = 0


class DhanInstrumentResolver(Protocol):
    """Resolve an app ticker to a Dhan security id."""

    def resolve(self, ticker: str) -> DhanInstrument | None:
        """Return Dhan instrument metadata, or None when unknown."""


def normalize_nse_ticker(ticker: str) -> str:
    """Normalize ``RELIANCE.NS`` and ``RELIANCE`` to the Dhan/NSE symbol key."""

    normalized = str(ticker).strip().upper()
    if normalized.endswith(".NS"):
        normalized = normalized[:-3]
    return normalized


@dataclass(frozen=True)
class StaticDhanInstrumentResolver:
    """Explicit in-memory Dhan security-id mapping for tests or known symbols."""

    mapping: Mapping[str, str | int | DhanInstrument | Mapping[str, object]]

    def resolve(self, ticker: str) -> DhanInstrument | None:
        raw = self.mapping.get(ticker)
        if raw is None:
            raw = self.mapping.get(normalize_nse_ticker(ticker))
        if raw is None:
            return None
        return _instrument_from_mapping_value(raw)


class DhanCsvInstrumentResolver:
    """Resolve Dhan security ids from a local/public scrip-master CSV cache.

    The cache contains public instrument metadata only. It never contains or
    needs a Dhan access token.
    """

    def __init__(
        self,
        csv_path: str | Path,
        *,
        allow_download: bool = False,
        source_url: str = DHAN_SCRIP_MASTER_URL,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.csv_path = Path(csv_path)
        self.allow_download = allow_download
        self.source_url = source_url
        self.timeout_seconds = timeout_seconds
        self._cache: dict[str, DhanInstrument] | None = None

    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}(csv_path={self.csv_path!s}, "
            f"allow_download={self.allow_download})"
        )

    def resolve(self, ticker: str) -> DhanInstrument | None:
        if self._cache is None:
            self._cache = self._load_cache()
        return self._cache.get(normalize_nse_ticker(ticker))

    def refresh_cache(self) -> None:
        """Download the public Dhan scrip master into ``csv_path``."""

        text = self._download_csv()
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        self.csv_path.write_text(text, encoding="utf-8")
        self._cache = None

    def _load_cache(self) -> dict[str, DhanInstrument]:
        if self.csv_path.exists():
            text = self.csv_path.read_text(encoding="utf-8")
        elif self.allow_download:
            self.refresh_cache()
            text = self.csv_path.read_text(encoding="utf-8")
        else:
            logger.debug("Dhan instrument cache not found at %s", self.csv_path)
            return {}
        return _parse_dhan_csv(text)

    def _download_csv(self) -> str:
        try:
            with urllib.request.urlopen(self.source_url, timeout=self.timeout_seconds) as response:
                return response.read().decode("utf-8")
        except (OSError, urllib.error.URLError) as exc:
            raise RuntimeError("failed to download Dhan instrument cache") from exc


def _instrument_from_mapping_value(
    raw: str | int | DhanInstrument | Mapping[str, object],
) -> DhanInstrument | None:
    if isinstance(raw, DhanInstrument):
        return raw
    if isinstance(raw, str | int):
        security_id = str(raw).strip()
        return DhanInstrument(security_id) if security_id else None
    security_id = str(raw.get("security_id") or raw.get("securityId") or "").strip()
    if not security_id:
        return None
    return DhanInstrument(
        security_id=security_id,
        exchange_segment=str(raw.get("exchange_segment") or raw.get("exchangeSegment") or "NSE_EQ"),
        instrument=str(raw.get("instrument") or "EQUITY"),
        expiry_code=int(raw.get("expiry_code") or raw.get("expiryCode") or 0),
    )


def _parse_dhan_csv(text: str) -> dict[str, DhanInstrument]:
    rows = csv.DictReader(text.splitlines())
    instruments: dict[str, DhanInstrument] = {}
    for row in rows:
        if not _is_nse_equity_row(row):
            continue
        security_id = _first_present(row, ("SECURITY_ID", "SEM_SMST_SECURITY_ID"))
        symbol = _first_present(
            row,
            (
                "UNDERLYING_SYMBOL",
                "SEM_TRADING_SYMBOL",
                "SM_SYMBOL_NAME",
                "SYMBOL_NAME",
            ),
        )
        if not security_id or not symbol:
            continue
        instruments.setdefault(
            normalize_nse_ticker(symbol),
            DhanInstrument(security_id=security_id),
        )
    return instruments


def _is_nse_equity_row(row: Mapping[str, str]) -> bool:
    exchange = _first_present(row, ("EXCH_ID", "SEM_EXM_EXCH_ID")).upper()
    segment = _first_present(row, ("SEGMENT", "SEM_SEGMENT")).upper()
    instrument = _first_present(row, ("INSTRUMENT", "SEM_INSTRUMENT_NAME")).upper()
    series = _first_present(row, ("SERIES", "SEM_SERIES")).upper()
    return exchange == "NSE" and segment == "E" and instrument == "EQUITY" and series == "EQ"


def _first_present(row: Mapping[str, str], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = row.get(key)
        if value is not None and value.strip():
            return value.strip()
    return ""
