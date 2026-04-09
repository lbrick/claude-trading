import numpy as np
from bot.data.feed import MarketSnapshot
from .base import BaseStrategy


class FundingRateStrategy(BaseStrategy):
    """
    Funding rate bias for perpetual swaps.

    Funding rate tells you the crowded position:
    - Positive funding: longs pay shorts → market is over-long → bearish lean
    - Negative funding: shorts pay longs → market is over-short → bullish lean
    - Near zero: balanced, no signal

    This is a mean-reversion + crowd sentiment signal. Extreme funding
    often precedes squeezes — scalpers can front-run the squeeze.

    Thresholds (OKX/BitMEX BTC perp — rate expressed as decimal, e.g. -0.00375 = -0.375%):
    - |funding| < 0.0005  → neutral (< 0.05%)
    - |funding| > 0.002   → strong signal (> 0.2%)
    - |funding| > 0.004   → extreme, max signal (> 0.4%)

    NOTE: OKX typically returns funding as ~0.00375 (0.375%) range.
    Extreme positive means longs are piling in → expect short squeeze → lean short.
    """

    name = "funding_rate"

    def score(self, snap: MarketSnapshot) -> float:
        fr = snap.funding_rate

        if fr is None:
            return 0.0

        abs_fr = abs(fr)

        if abs_fr < 0.0005:  # < 0.05% — effectively neutral
            return 0.0

        # Map to ±1.0: 0.002 → 0.5, 0.004 → 1.0
        magnitude = float(np.clip(abs_fr / 0.004, 0.0, 1.0))

        # Positive funding = crowd is over-long = bearish lean (mean reversion)
        direction = -1.0 if fr > 0 else 1.0

        return direction * magnitude
