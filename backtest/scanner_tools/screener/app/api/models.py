"""Pydantic v2 response models for the API layer."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class StockMeta(BaseModel):
    """Universe metadata for a single ticker."""

    model_config = ConfigDict(from_attributes=True)

    ticker: str
    name: str | None = None
    sector: str | None = None
    industry: str | None = None


class SetupMatchResponse(BaseModel):
    """A row from the screener — one (ticker, setup_name) match."""

    model_config = ConfigDict(from_attributes=True)

    as_of_date: date | None = None
    ticker: str
    name: str | None = None
    sector: str | None = None
    industry: str | None = None
    setup_name: str
    score: float
    historical_edge_pct: float | None = None
    historical_win_rate_pct: float | None = None
    historical_n_episodes: int | None = None
    historical_provider: str | None = None
    provider_metadata: str | None = None
    notes: str | None = None
    last_close: float | None = None
    pct_change_1d: float | None = None


class IndicatorRow(BaseModel):
    """One row from the ``indicators`` table — all numeric fields optional."""

    model_config = ConfigDict(from_attributes=True)

    date: date
    ema_9: float | None = None
    ema_21: float | None = None
    ema_50: float | None = None
    ema_100: float | None = None
    ema_200: float | None = None
    sma_50: float | None = None
    sma_200: float | None = None
    rsi_14: float | None = None
    rsi_14_w: float | None = None
    macd: float | None = None
    macd_signal: float | None = None
    macd_hist: float | None = None
    atr_14: float | None = None
    atr_pct: float | None = None
    adx_14: float | None = None
    di_plus: float | None = None
    di_minus: float | None = None
    bb_upper: float | None = None
    bb_lower: float | None = None
    bb_mid: float | None = None
    bb_width_pct: float | None = None
    donchian_high_20: float | None = None
    donchian_low_20: float | None = None
    donchian_high_55: float | None = None
    donchian_low_55: float | None = None
    high_52w: float | None = None
    low_52w: float | None = None
    pct_from_52w_high: float | None = None
    pct_from_52w_low: float | None = None
    atr_percentile: float | None = None
    bb_width_percentile: float | None = None
    days_above_ema50: int | None = None
    weekly_trend: str | None = None
    monthly_trend: str | None = None
    mtf_alignment_score: int | None = None
    rs_vs_nifty_21d: float | None = None
    rs_vs_nifty_63d: float | None = None
    rs_vs_sector_21d: float | None = None
    weinstein_stage: int | None = None
    momentum_acceleration: str | None = None
    hurst_exponent: float | None = None
    obv: float | None = None
    cmf_20: float | None = None
    volume_trend: str | None = None


class OhlcvBar(BaseModel):
    """A single OHLCV bar."""

    model_config = ConfigDict(from_attributes=True)

    date: date
    open: float
    high: float
    low: float
    close: float
    adj_close: float
    volume: int


class AvwapInfo(BaseModel):
    """Anchored-VWAP payload — value + above/below + recent reclaim flag."""

    value: float | None = None
    price_above: bool | None = None
    recent_reclaim: bool | None = None


class VolumeProfileInfo(BaseModel):
    """High/low volume nodes + nearest above/below the last close."""

    hvn_above: float | None = None
    hvn_below: float | None = None
    lvn_nearest: float | None = None


class VolumeHealthInfo(BaseModel):
    """Volume confirmation diagnostics for tier 3."""

    obv: float | None = None
    obv_trend: str | None = None
    cmf_20: float | None = None
    volume_trend: str | None = None
    volume_confirms_price: bool | None = None


class Tier1(BaseModel):
    """Tier 1 — multi-timeframe trend & relative strength."""

    mtf_alignment_score: int | None = None
    weekly_trend: str | None = None
    monthly_trend: str | None = None
    weinstein_stage: int | None = None
    rs_vs_nifty_21d: float | None = None
    rs_vs_nifty_63d: float | None = None
    rs_vs_sector_21d: float | None = None
    rs_quartile: int | None = None
    volume_profile: VolumeProfileInfo | None = None
    avwap_52w_high: AvwapInfo | None = None
    avwap_52w_low: AvwapInfo | None = None
    avwap_90d: AvwapInfo | None = None


class Tier2(BaseModel):
    """Tier 2 — structural levels (channels, pivots, fibs)."""

    donchian_high_20: float | None = None
    donchian_low_20: float | None = None
    high_52w: float | None = None
    low_52w: float | None = None
    pct_from_52w_high: float | None = None
    pivots_next: dict[str, float] | None = None
    fib_levels: dict[str, float] | None = None
    tight_consolidation: bool | None = None
    tight_consolidation_pct: float | None = None
    bull_flag: bool | None = None
    bear_flag: bool | None = None
    new_high_cluster: int | None = None


class Tier3(BaseModel):
    """Tier 3 — volatility, momentum quality, volume context."""

    atr_pct: float | None = None
    atr_percentile: float | None = None
    bb_width_pct: float | None = None
    bb_width_percentile: float | None = None
    volatility_regime: str | None = None
    momentum_acceleration: str | None = None
    hurst_exponent: float | None = None
    hurst_label: str | None = None
    obv: float | None = None
    cmf_20: float | None = None
    volume_trend: str | None = None
    volume_health: VolumeHealthInfo | None = None


class BaseRateRow(BaseModel):
    """Per-ticker historical base rate for a (setup, horizon)."""

    model_config = ConfigDict(from_attributes=True)

    setup_name: str
    horizon_days: int
    n_episodes: int
    mean_return_pct: float
    median_return_pct: float
    win_rate_pct: float
    std_pct: float


class PullbackProfile(BaseModel):
    """Per-ticker pullback profile distribution."""

    model_config = ConfigDict(from_attributes=True)

    n_pullbacks: int | None = None
    median_pullback_pct: float | None = None
    p25_pullback_pct: float | None = None
    p75_pullback_pct: float | None = None
    max_pullback_pct: float | None = None


class StockFull(BaseModel):
    """Complete stock dossier returned by /api/stock/{ticker}/full."""

    metadata: StockMeta
    current_indicators: IndicatorRow
    setup_as_of_date: date | None = None
    tier1: Tier1
    tier2: Tier2
    tier3: Tier3
    tier4_base_rates: list[BaseRateRow]
    tier4_pullback_profile: PullbackProfile
    recent_ohlcv: list[OhlcvBar]
    matched_setups: list[SetupMatchResponse]
    decision_summary: str


class RunMetadataResponse(BaseModel):
    """One row from the ``run_metadata`` table."""

    model_config = ConfigDict(from_attributes=True)

    run_id: str
    started_at: datetime
    completed_at: datetime | None = None
    n_tickers_processed: int
    n_tickers_failed: int
    failed_tickers: list[str]


class ScreenerTodayResponse(BaseModel):
    """Top-level wrapper for /api/screener/today."""

    as_of_date: date | None = None
    matches: list[SetupMatchResponse]


class UniverseRow(BaseModel):
    """A universe row enriched with a ``has_data`` freshness flag."""

    ticker: str
    name: str | None = None
    sector: str | None = None
    industry: str | None = None
    has_data: bool


class SetupCatalogEntry(BaseModel):
    """Catalog entry for /api/setups: description + today's top 5 matches."""

    setup_name: str
    description: str
    bullish_or_bearish: str | None = None
    relies_on: list[str] = []
    todays_top5: list[SetupMatchResponse]


class IndicatorHistoryRow(BaseModel):
    """Slim per-bar indicator row for chart overlays.

    Returned by /api/stock/{ticker}/indicators-history.
    """

    model_config = ConfigDict(from_attributes=True)

    date: date
    ema_9: float | None = None
    ema_21: float | None = None
    ema_50: float | None = None
    ema_200: float | None = None
    rsi_14: float | None = None
    macd: float | None = None
    macd_signal: float | None = None
    macd_hist: float | None = None
    atr_14: float | None = None
    bb_upper: float | None = None
    bb_mid: float | None = None
    bb_lower: float | None = None
    donchian_high_20: float | None = None
    donchian_low_20: float | None = None


class OhlcvResponse(BaseModel):
    """Wrapper for /api/stock/{ticker}/ohlcv."""

    ticker: str
    bars: list[OhlcvBar]


class RunNowResponse(BaseModel):
    """Response from POST /api/run/now."""

    run_id: str
    message: str
