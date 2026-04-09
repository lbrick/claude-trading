import numpy as np
from loguru import logger
from bot.engine.heat_index import HeatReading


class PositionSizer:
    """
    Maps heat index edge to leverage and position size.

    Card counting analogy:
    - Minimum bet = 2x leverage (always in the game)
    - Maximum bet = 20x leverage (when the count is very hot)
    - Bet sizing is non-linear: edge must be strong before leverage spikes

    Leverage formula: lev = min + (edge^1.5) * (max - min)
    The ^1.5 exponent means:
    - edge=0.25 → lev ≈ 2x + 0.125 * 18 ≈ 4x  (cautious entry)
    - edge=0.50 → lev ≈ 2x + 0.354 * 18 ≈ 8x  (moderate)
    - edge=0.75 → lev ≈ 2x + 0.650 * 18 ≈ 14x (hot table)
    - edge=1.00 → lev = 2x + 1.000 * 18 = 20x (max count)
    """

    def __init__(self, config: dict):
        lev_cfg = config["leverage"]
        self.lev_min = lev_cfg["min"]
        self.lev_max = lev_cfg["max"]
        self.max_loss_pct = config["risk"]["max_loss_per_trade"]

    def leverage(self, heat: HeatReading) -> int:
        """Return integer leverage based on edge strength."""
        edge = heat.edge
        raw = self.lev_min + (edge ** 1.5) * (self.lev_max - self.lev_min)
        lev = int(np.clip(round(raw), self.lev_min, self.lev_max))
        logger.debug(f"Leverage: {lev}x (edge={edge:.3f})")
        return lev

    def position_size(self, balance: float, last_price: float,
                      heat: HeatReading, leverage: int) -> float:
        """
        Calculate position size in contracts/base currency.

        Uses a fixed fractional approach:
        - Risk per trade = balance * max_loss_pct
        - Stop distance = last_price * (max_loss_pct / leverage)
        - Contracts = risk / stop_distance

        This means we only lose max_loss_pct of account if the stop hits,
        regardless of leverage.
        """
        if balance <= 0 or last_price <= 0:
            return 0.0

        risk_amount = balance * self.max_loss_pct
        # Stop distance as fraction of price, adjusted for leverage
        stop_distance = last_price * (self.max_loss_pct / leverage)

        if stop_distance <= 0:
            return 0.0

        # Size in base currency (BTC equivalent)
        size = risk_amount / stop_distance
        logger.debug(f"Size: {size:.4f} BTC | risk=${risk_amount:.2f} | stop_dist=${stop_distance:.2f}")
        return round(size, 4)
