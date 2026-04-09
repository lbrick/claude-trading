import numpy as np
from bot.data.feed import MarketSnapshot
from .base import BaseStrategy


class OrderBookImbalanceStrategy(BaseStrategy):
    """
    Real-time order book pressure.

    Measures the ratio of bid liquidity vs ask liquidity within a tight band
    around the mid price. A strong bid wall vs thin asks = bullish pressure.

    This is one of the most informative signals for scalping — it shows
    where large players are defending price levels RIGHT NOW.

    Score is weighted by proximity to mid: closer orders matter more.
    """

    name = "orderbook_imbalance"

    def __init__(self, band_pct: float = 0.001):
        # Only look at orders within 0.1% of mid price
        self.band_pct = band_pct

    def score(self, snap: MarketSnapshot) -> float:
        if not snap.bids or not snap.asks:
            return 0.0

        mid = (snap.bid + snap.ask) / 2
        band = mid * self.band_pct

        bid_vol = 0.0
        ask_vol = 0.0

        for level in snap.bids:
            price, size = level[0], level[1]
            if price >= mid - band:
                # Weight by proximity: orders at mid count more
                weight = 1 - (mid - price) / band if band > 0 else 1
                bid_vol += size * max(weight, 0.1)

        for level in snap.asks:
            price, size = level[0], level[1]
            if price <= mid + band:
                weight = 1 - (price - mid) / band if band > 0 else 1
                ask_vol += size * max(weight, 0.1)

        total = bid_vol + ask_vol
        if total == 0:
            return 0.0

        # Imbalance ratio: 0.5 = balanced, >0.5 = bid-heavy (bullish)
        imbalance = bid_vol / total

        # Map [0, 1] imbalance to [-1, +1] score
        # 0.5 → 0.0, 0.8 → +0.6, 0.2 → -0.6
        raw = (imbalance - 0.5) * 2
        return float(np.clip(raw, -1.0, 1.0))
