import numpy as np
import pandas as pd
from bot.data.feed import MarketSnapshot
from .base import BaseStrategy


def _atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high = df["high"]
    low = df["low"]
    close = df["close"].shift(1)
    tr = pd.concat([
        high - low,
        (high - close).abs(),
        (low - close).abs()
    ], axis=1).max(axis=1)
    return tr.ewm(span=period, adjust=False).mean()


class VolatilityRegimeStrategy(BaseStrategy):
    """
    Detects whether we're in a scalp-friendly volatility regime.

    This is a CONTEXT signal, not a directional one — it modulates the other
    strategies rather than picking a direction itself.

    Logic:
    - If current ATR is LOW vs its recent average → market is compressing
      → breakout imminent → we are cautious but watch for expansion signal
    - If current ATR is MODERATE (ideal for scalping) → positive signal
    - If current ATR is VERY HIGH → spread widens, slippage risk → negative signal

    Returns a score that reflects how "tradable" conditions are:
      +1.0 = ideal scalping conditions
       0.0 = neutral / compressed
      -1.0 = too volatile or conditions are not suitable
    """

    name = "volatility_regime"

    def score(self, snap: MarketSnapshot) -> float:
        df = snap.candles_primary
        if df.empty or len(df) < 20:
            return 0.0

        atr = _atr(df, 14)
        current_atr = atr.iloc[-1]
        avg_atr = atr.tail(20).mean()

        if avg_atr == 0:
            return 0.0

        ratio = current_atr / avg_atr  # 1.0 = normal

        # Ideal conditions: ATR 80%-130% of recent average → 0.0 (neutral — no directional opinion)
        # This is a CONDITIONS signal, not a directional one. Healthy = don't interfere.
        # Only non-zero when volatility is notably above or below normal.
        if 0.8 <= ratio <= 1.3:
            score = 0.0   # v7: was +0.5 — healthy is neutral, not LONG-biased
        elif ratio < 0.5:
            score = -0.2  # very compressed — low opportunity
        elif ratio > 2.5:
            score = -0.8  # dangerously volatile
        elif ratio > 1.8:
            score = -0.3  # elevated but manageable
        else:
            score = 0.1   # mild expansion — slight positive (conditions improving)

        # Also check spread as % of price (wide spread = bad for scalping)
        if snap.ask > 0 and snap.bid > 0:
            spread_pct = (snap.ask - snap.bid) / snap.ask
            if spread_pct > 0.001:  # >0.1% spread kills scalp profits
                score -= 0.3

        return float(np.clip(score, -1.0, 1.0))
