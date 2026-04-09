import numpy as np
import pandas as pd
from bot.data.feed import MarketSnapshot
from .base import BaseStrategy


class EMAMomentumStrategy(BaseStrategy):
    """
    Multi-EMA momentum strategy.

    Uses a fast/slow EMA crossover on the 1m chart, confirmed by the 5m trend.
    Score is proportional to how far the fast EMA is from the slow EMA,
    giving a continuous signal rather than a binary one.

    Also checks EMA stack: EMA8 > EMA21 > EMA55 = fully bullish stack (+1.0 cap).
    """

    name = "ema_momentum"

    def score(self, snap: MarketSnapshot) -> float:
        df1 = snap.candles_primary
        df5 = snap.candles_context
        if df1.empty or len(df1) < 55:
            return 0.0

        close1 = df1["close"]
        ema8 = close1.ewm(span=8, adjust=False).mean()
        ema21 = close1.ewm(span=21, adjust=False).mean()
        ema55 = close1.ewm(span=55, adjust=False).mean()

        last_price = close1.iloc[-1]
        e8 = ema8.iloc[-1]
        e21 = ema21.iloc[-1]
        e55 = ema55.iloc[-1]

        # Normalized separation: how far fast EMA is from slow as % of price
        separation = (e8 - e21) / last_price  # positive = bullish

        # EMA stack alignment bonus
        if e8 > e21 > e55:
            stack_bias = 0.3   # bullish stack
        elif e8 < e21 < e55:
            stack_bias = -0.3  # bearish stack
        else:
            stack_bias = 0.0

        # 5m context: is the higher timeframe aligned?
        if not df5.empty and len(df5) >= 21:
            close5 = df5["close"]
            ema21_5m = close5.ewm(span=21, adjust=False).mean().iloc[-1]
            context_bias = 0.2 if close5.iloc[-1] > ema21_5m else -0.2
        else:
            context_bias = 0.0

        raw = np.clip(separation * 100, -0.5, 0.5) + stack_bias + context_bias
        return float(np.clip(raw, -1.0, 1.0))
