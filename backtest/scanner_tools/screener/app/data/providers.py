"""Market-data provider interfaces and safe provider configuration."""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

import pandas as pd
import yfinance as yf
from dateutil.relativedelta import relativedelta

from app.data.instruments import (
    DhanCsvInstrumentResolver,
    DhanInstrument,
    DhanInstrumentResolver,
    StaticDhanInstrumentResolver,
)

logger = logging.getLogger(__name__)

DHAN_ACCESS_TOKEN_ENV = "DHAN_ACCESS_TOKEN"
DHAN_INSTRUMENT_CACHE_ENV = "DHAN_INSTRUMENT_CACHE"
DHAN_HISTORICAL_URL = "https://api.dhan.co/v2/charts/historical"
_REDACTED = "<redacted>"
_DHAN_PROVIDER_NAME = "dhan"
_PERIOD_RE = re.compile(r"^(?P<count>\d+)(?P<unit>d|wk|mo|y)$")

DhanHttpPost = Callable[
    [str, Mapping[str, str], Mapping[str, object], float],
    Mapping[str, object],
]


class ProviderUnavailableError(RuntimeError):
    """Raised when a provider cannot satisfy a fetch request."""


class DailyDataProvider(Protocol):
    """Provider contract for daily OHLCV downloads."""

    def fetch_daily(self, ticker: str, *, period: str) -> pd.DataFrame:
        """Return a raw provider frame for ``ticker`` and ``period``."""


class DhanProvider:
    """Dhan daily OHLCV provider with safe env token handling.

    The token is read only from ``DHAN_ACCESS_TOKEN``. Representation and
    fallback logs redact token state, and provider metadata never includes the
    token.
    """

    def __init__(
        self,
        *,
        instrument_resolver: DhanInstrumentResolver | None = None,
        http_post: DhanHttpPost | None = None,
        today: Callable[[], date] | None = None,
        timeout_seconds: float = 20.0,
        endpoint_url: str = DHAN_HISTORICAL_URL,
    ) -> None:
        self._access_token = os.environ.get(DHAN_ACCESS_TOKEN_ENV)
        self._instrument_resolver = instrument_resolver or _default_dhan_resolver()
        self._http_post = http_post or _urllib_post_json
        self._today = today or date.today
        self._timeout_seconds = timeout_seconds
        self._endpoint_url = endpoint_url

    @classmethod
    def from_env(
        cls,
        *,
        instrument_resolver: DhanInstrumentResolver | None = None,
        http_post: DhanHttpPost | None = None,
        today: Callable[[], date] | None = None,
        timeout_seconds: float = 20.0,
        endpoint_url: str = DHAN_HISTORICAL_URL,
    ) -> DhanProvider:
        return cls(
            instrument_resolver=instrument_resolver,
            http_post=http_post,
            today=today,
            timeout_seconds=timeout_seconds,
            endpoint_url=endpoint_url,
        )

    @property
    def is_configured(self) -> bool:
        return bool(self._access_token)

    def __repr__(self) -> str:
        token = _REDACTED if self.is_configured else None
        return (
            f"{self.__class__.__name__}(access_token={token}, "
            f"endpoint_url={self._endpoint_url!r})"
        )

    def auth_headers(self) -> dict[str, str]:
        if not self._access_token:
            raise ProviderUnavailableError(f"{DHAN_ACCESS_TOKEN_ENV} is not set")
        return {"access-token": self._access_token}

    def fetch_daily(self, ticker: str, *, period: str) -> pd.DataFrame:
        if not self.is_configured:
            raise ProviderUnavailableError(f"{DHAN_ACCESS_TOKEN_ENV} is not set")
        instrument = self._instrument_resolver.resolve(ticker)
        if instrument is None:
            raise ProviderUnavailableError(f"Dhan securityId mapping unavailable for {ticker}")
        from_date, to_date = _period_to_dhan_dates(period, today=self._today())
        payload: dict[str, object] = {
            "securityId": instrument.security_id,
            "exchangeSegment": instrument.exchange_segment,
            "instrument": instrument.instrument,
            "expiryCode": instrument.expiry_code,
            "oi": False,
            "fromDate": from_date.isoformat(),
            "toDate": to_date.isoformat(),
        }
        response = self._http_post(
            self._endpoint_url,
            self.auth_headers(),
            payload,
            self._timeout_seconds,
        )
        return _dhan_response_to_frame(response, instrument)


@dataclass(frozen=True)
class NseArchiveProvider:
    """Placeholder for NSE archive data.

    NSE archive endpoints and symbol coverage can vary, so this implementation
    advertises the interface without guessing request details.
    """

    def fetch_daily(self, ticker: str, *, period: str) -> pd.DataFrame:
        raise ProviderUnavailableError("NSE archive daily OHLCV endpoint is not configured")


@dataclass(frozen=True)
class YFinanceProvider:
    """Daily OHLCV provider backed by yfinance."""

    auto_adjust: bool = False
    threads: bool = False

    def fetch_daily(self, ticker: str, *, period: str) -> pd.DataFrame:
        return yf.download(
            ticker,
            period=period,
            interval="1d",
            auto_adjust=self.auto_adjust,
            progress=False,
            threads=self.threads,
        )


@dataclass(frozen=True)
class FallbackDailyProvider:
    """Try providers in order, returning the first non-empty frame."""

    providers: tuple[DailyDataProvider, ...]

    def fetch_daily(self, ticker: str, *, period: str) -> pd.DataFrame:
        last_error: Exception | None = None
        for provider in self.providers:
            try:
                frame = provider.fetch_daily(ticker, period=period)
            except ProviderUnavailableError as exc:
                last_error = exc
                logger.debug("%s unavailable for %s: %s", provider, ticker, exc)
                continue
            except Exception as exc:
                last_error = exc
                logger.warning("%s failed for %s: %s", provider.__class__.__name__, ticker, exc)
                continue
            if frame is not None and not frame.empty:
                return frame
        if last_error is not None:
            raise ProviderUnavailableError(str(last_error))
        raise ProviderUnavailableError("no providers configured")


def default_provider() -> DailyDataProvider:
    """Return the default safe provider chain.

    Dhan is attempted only when token and security-id mapping are available.
    yfinance remains the concrete fallback.
    """

    return FallbackDailyProvider((DhanProvider.from_env(), YFinanceProvider()))


def _default_dhan_resolver() -> DhanInstrumentResolver:
    cache_path = os.environ.get(DHAN_INSTRUMENT_CACHE_ENV)
    if cache_path:
        return DhanCsvInstrumentResolver(cache_path)
    return StaticDhanInstrumentResolver({})


def _period_to_dhan_dates(period: str, *, today: date) -> tuple[date, date]:
    normalized = str(period).strip().lower()
    to_date = today + timedelta(days=1)
    if normalized == "ytd":
        return date(today.year, 1, 1), to_date
    if normalized == "max":
        return date(1990, 1, 1), to_date

    match = _PERIOD_RE.match(normalized)
    if match is None:
        raise ProviderUnavailableError(f"Unsupported Dhan historical period: {period}")
    count = int(match.group("count"))
    unit = match.group("unit")
    if count <= 0:
        raise ProviderUnavailableError(f"Unsupported Dhan historical period: {period}")
    if unit == "d":
        from_date = today - timedelta(days=count)
    elif unit == "wk":
        from_date = today - timedelta(weeks=count)
    elif unit == "mo":
        from_date = today - relativedelta(months=count)
    elif unit == "y":
        from_date = today - relativedelta(years=count)
    else:
        raise ProviderUnavailableError(f"Unsupported Dhan historical period: {period}")
    return from_date, to_date


def _urllib_post_json(
    url: str,
    headers: Mapping[str, str],
    payload: Mapping[str, object],
    timeout_seconds: float,
) -> Mapping[str, object]:
    request_headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        **headers,
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=request_headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise ProviderUnavailableError(
            f"Dhan historical request failed with HTTP {exc.code}"
        ) from exc
    except (OSError, urllib.error.URLError) as exc:
        raise ProviderUnavailableError("Dhan historical request failed") from exc

    try:
        decoded = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ProviderUnavailableError("Dhan historical response was not JSON") from exc
    if not isinstance(decoded, Mapping):
        raise ProviderUnavailableError("Dhan historical response was not an object")
    return decoded


def _dhan_response_to_frame(
    response: Mapping[str, object],
    instrument: DhanInstrument,
) -> pd.DataFrame:
    fields = {
        "open": _response_array(response, "open"),
        "high": _response_array(response, "high"),
        "low": _response_array(response, "low"),
        "close": _response_array(response, "close"),
        "volume": _response_array(response, "volume"),
        "timestamp": _response_array(response, "timestamp"),
    }
    lengths = {len(values) for values in fields.values()}
    if len(lengths) != 1:
        raise ProviderUnavailableError("Dhan historical response arrays have mismatched lengths")
    row_count = lengths.pop()
    columns = [
        "open",
        "high",
        "low",
        "close",
        "adj_close",
        "volume",
        "provider",
        "fetched_at",
        "quality_status",
        "quality_notes",
    ]
    if row_count == 0:
        return pd.DataFrame(columns=columns)

    index = pd.to_datetime(fields["timestamp"], unit="s", utc=True, errors="coerce")
    index = index.tz_convert("Asia/Kolkata").tz_localize(None).normalize()
    fetched_at = datetime.now(UTC).replace(tzinfo=None)
    df = pd.DataFrame(
        {
            "open": fields["open"],
            "high": fields["high"],
            "low": fields["low"],
            "close": fields["close"],
            "volume": fields["volume"],
        },
        index=index,
    )
    df.index.name = "date"
    df["adj_close"] = df["close"]
    df["provider"] = _DHAN_PROVIDER_NAME
    df["fetched_at"] = fetched_at
    df["quality_status"] = "ok"
    df["quality_notes"] = (
        f"security_id={instrument.security_id};"
        f"exchange_segment={instrument.exchange_segment};"
        f"instrument={instrument.instrument}"
    )
    df = df[columns]
    df = df[~df.index.isna()]
    df = df[~df.index.duplicated(keep="last")]
    return df.sort_index()


def _response_array(response: Mapping[str, object], key: str) -> list[Any]:
    value = response.get(key)
    if isinstance(value, str | bytes) or not isinstance(value, Sequence):
        if _looks_like_provider_error(response):
            raise ProviderUnavailableError("Dhan historical request was rejected")
        raise ProviderUnavailableError(f"Dhan historical response missing {key}")
    return list(value)


def _looks_like_provider_error(response: Mapping[str, object]) -> bool:
    status = str(response.get("status") or "").lower()
    return status in {"failure", "error"} or any(
        key in response for key in ("error", "errorType", "remarks", "message")
    )
