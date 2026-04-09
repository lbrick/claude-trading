import numpy as np
import pandas as pd
from bot.data.feed import MarketSnapshot
from .base import BaseStrategy


def _rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


class RSIReversionStrategy(BaseStrategy):
    """
    RSI-based mean reversion strategy.

    Scalpers can exploit RSI extremes — when price is deeply oversold on 1m
    but context (5m) isn't in a strong downtrend, a bounce is likely.

    Also looks for RSI divergence: price makes lower low but RSI makes
    higher low = hidden bullish divergence → strong buy signal.

    Score is continuous, strongest at RSI extremes.
    """

    name = "rsi_reversion"

    def score(self, snap: MarketSnapshot) -> float:
        df1 = snap.candles_primary
        if df1.empty or len(df1) < 20:
            return 0.0

        rsi = _rsi(df1["close"], 14)
        rsi_val = rsi.iloc[-1]

        if np.isnan(rsi_val):
            return 0.0

        # Base score: map RSI to [-1, 1]
        # RSI 30 → +0.5 (oversold, buy signal)
        # RSI 70 → -0.5 (overbought, sell signal)
        # RSI 50 → 0.0 (neutral)
        if rsi_val <= 30:
            base = 0.5 + (30 - rsi_val) / 30 * 0.5  # scales to +1.0 at RSI=0
        elif rsi_val >= 70:
            base = -0.5 - (rsi_val - 70) / 30 * 0.5  # scales to -1.0 at RSI=100
        else:
            base = (50 - rsi_val) / 50 * 0.5  # gentle slope in middle

        # Divergence detection (last 5 bars)
        if len(rsi) >= 6:
            price_change = df1["close"].iloc[-1] - df1["close"].iloc[-5]
            rsi_change = rsi.iloc[-1] - rsi.iloc[-5]
            if price_change < 0 and rsi_change > 1:
                base += 0.3   # bullish divergence
            elif price_change > 0 and rsi_change < -1:
                base -= 0.3   # bearish divergence

        return float(np.clip(base, -1.0, 1.0))
