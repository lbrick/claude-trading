import numpy as np
from bot.data.feed import MarketSnapshot
from .base import BaseStrategy


class VolumeDeltaStrategy(BaseStrategy):
    """
    Aggressive buyer/seller detection via candle volume delta.

    Bullish candles = buying pressure (positive delta).
    Bearish candles = selling pressure (negative delta).

    Also checks for volume spikes — a sudden volume surge in a direction
    often precedes continuation, especially in scalping.

    Score is the precomputed normalized delta from MarketFeed,
    amplified when volume is spiking vs. its recent average.
    """

    name = "volume_delta"

    def score(self, snap: MarketSnapshot) -> float:
        df = snap.candles_primary
        if df.empty or len(df) < 10:
            return snap.volume_delta  # fallback to raw delta

        recent_vol = df["volume"].tail(10)
        avg_vol = recent_vol.mean()
        last_vol = df["volume"].iloc[-1]

        # Volume spike multiplier (1x to 2x)
        if avg_vol > 0:
            spike = min(last_vol / avg_vol, 2.0)
        else:
            spike = 1.0

        # Base delta from feed (normalized -1 to 1)
        base = snap.volume_delta

        # Amplify when spiking (but keep within bounds)
        amplified = base * (0.5 + spike * 0.5)
        return float(np.clip(amplified, -1.0, 1.0))
