from abc import ABC, abstractmethod
from bot.data.feed import MarketSnapshot


class BaseStrategy(ABC):
    """
    Each strategy returns a score in [-1.0, +1.0].
      +1.0 = strong long signal
      -1.0 = strong short signal
       0.0 = no edge / neutral
    """

    @property
    @abstractmethod
    def name(self) -> str:
        pass

    @abstractmethod
    def score(self, snap: MarketSnapshot) -> float:
        pass
