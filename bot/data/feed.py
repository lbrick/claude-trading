from dataclasses import dataclass, field
from typing import Optional
import pandas as pd
import numpy as np
from loguru import logger
from bot.exchanges.base import BaseExchange


@dataclass
class MarketSnapshot:
    """All market data needed for one evaluation cycle."""
    # OHLCV candles — primary signal timeframe (configured via timeframes.primary)
    candles_primary: pd.DataFrame = field(default_factory=pd.DataFrame)
    # OHLCV candles — higher-timeframe context (configured via timeframes.context)
    candles_context: pd.DataFrame = field(default_factory=pd.DataFrame)
    # Order book
    bids: list = field(default_factory=list)   # [[price, size], ...]
    asks: list = field(default_factory=list)
    # Current price
    last_price: float = 0.0
    bid: float = 0.0
    ask: float = 0.0
    # Funding rate (perpetuals)
    funding_rate: float = 0.0
    # Recent trades volume delta (approximate via candle delta)
    volume_delta: float = 0.0


def _ohlcv_to_df(raw: list) -> pd.DataFrame:
    df = pd.DataFrame(raw, columns=["timestamp", "open", "high", "low", "close", "volume"])
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
    df = df.set_index("timestamp").astype(float)
    return df


def _compute_volume_delta(df: pd.DataFrame) -> float:
    """
    Approximate buy vs sell volume using candle direction.
    Bullish candles → positive delta, bearish → negative.
    Returns normalized delta over last N candles.
    """
    if df.empty or len(df) < 2:
        return 0.0
    recent = df.tail(10).copy()
    recent["delta"] = np.where(
        recent["close"] >= recent["open"],
        recent["volume"],
        -recent["volume"]
    )
    total_vol = recent["volume"].sum()
    if total_vol == 0:
        return 0.0
    return float(recent["delta"].sum() / total_vol)  # normalized -1 to 1


class MarketFeed:

    def __init__(self, exchange: BaseExchange, config: dict):
        self.exchange = exchange
        self.symbol = config["market"]["symbol"]
        self.limit = config["market"]["candle_limit"]
        self.depth = config["loop"]["orderbook_depth"]
        tf_cfg = config["market"].get("timeframes", {})
        self.tf_primary = tf_cfg.get("primary", "5m")
        self.tf_context = tf_cfg.get("context", "15m")

    def snapshot(self) -> Optional[MarketSnapshot]:
        try:
            raw_primary = self.exchange.fetch_ohlcv(self.symbol, self.tf_primary, self.limit)
            raw_context = self.exchange.fetch_ohlcv(self.symbol, self.tf_context, self.limit)
            orderbook = self.exchange.fetch_orderbook(self.symbol, self.depth)
            ticker = self.exchange.fetch_ticker(self.symbol)
            funding = self.exchange.fetch_funding_rate(self.symbol)

            candles_primary = _ohlcv_to_df(raw_primary)
            candles_context = _ohlcv_to_df(raw_context)

            snap = MarketSnapshot(
                candles_primary=candles_primary,
                candles_context=candles_context,
                bids=orderbook["bids"],
                asks=orderbook["asks"],
                last_price=float(ticker["last"]),
                bid=float(ticker["bid"]),
                ask=float(ticker["ask"]),
                funding_rate=funding,
                volume_delta=_compute_volume_delta(candles_primary),
            )
            return snap

        except Exception as e:
            logger.error(f"MarketFeed snapshot failed: {e}")
            return None
