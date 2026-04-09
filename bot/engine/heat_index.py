from dataclasses import dataclass, field
from typing import Optional
import numpy as np
from loguru import logger
from bot.data.feed import MarketSnapshot
from bot.strategies.base import BaseStrategy


@dataclass
class HeatReading:
    """The current state of the heat index — the 'count'."""
    value: float          # Raw heat: -1.0 (cold short) to +1.0 (hot long)
    edge: float           # Absolute edge strength: 0.0 to 1.0
    direction: int        # +1 long, -1 short, 0 no trade
    individual: dict = field(default_factory=dict)  # per-strategy scores


class HeatIndex:
    """
    The card counter.

    Aggregates scores from all strategies into a single heat reading.
    Uses exponential decay so recent signals matter more but the
    'count' has memory — a hot streak doesn't vanish on one neutral bar.

    Card counting analogy:
    - Each strategy is like watching the cards dealt
    - The running count accumulates evidence
    - decay_alpha controls how long the count lingers
    - min_edge is the bet threshold — don't bet unless count is strong enough
    """

    def __init__(self, config: dict, strategies: list[BaseStrategy]):
        hi_cfg = config["heat_index"]
        self.decay_alpha = hi_cfg["decay_alpha"]
        self.min_edge = hi_cfg["min_edge_to_trade"]
        self.weights: dict[str, float] = hi_cfg["signal_weights"]
        self.strategies = strategies
        self._heat: float = 0.0  # Running heat value

    def update(self, snap: MarketSnapshot) -> HeatReading:
        scores = {}
        weighted_sum = 0.0
        total_weight = 0.0

        for strategy in self.strategies:
            try:
                s = strategy.score(snap)
                s = float(np.clip(s, -1.0, 1.0))
                w = self.weights.get(strategy.name, 1.0)
                scores[strategy.name] = s
                # v8: only count weight for strategies that are actually contributing.
                # Disabled/silent strategies (score=0.0) should not inflate the
                # denominator — that was suppressing heat by up to 43%.
                if s != 0.0 and w > 0:
                    weighted_sum += s * w
                    total_weight += w
            except Exception as e:
                logger.warning(f"Strategy {strategy.name} failed: {e}")
                scores[strategy.name] = 0.0

        if total_weight == 0:
            current_signal = 0.0
        else:
            current_signal = weighted_sum / total_weight

        # Apply exponential decay — the "running count"
        # New heat = (alpha * old heat) + ((1-alpha) * new signal)
        self._heat = (self.decay_alpha * self._heat) + \
                     ((1 - self.decay_alpha) * current_signal)
        self._heat = float(np.clip(self._heat, -1.0, 1.0))

        edge = abs(self._heat)
        if edge < self.min_edge:
            direction = 0
        else:
            direction = 1 if self._heat > 0 else -1

        logger.debug(
            f"Heat={self._heat:.3f} | Edge={edge:.3f} | Dir={'LONG' if direction==1 else 'SHORT' if direction==-1 else 'FLAT'} | "
            + " ".join(f"{k}={v:.2f}" for k, v in scores.items())
        )

        return HeatReading(
            value=self._heat,
            edge=edge,
            direction=direction,
            individual=scores,
        )

    def reset(self) -> None:
        """Reset the count — call after a significant adverse move."""
        logger.info("Heat index reset to zero")
        self._heat = 0.0
