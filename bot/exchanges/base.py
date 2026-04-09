from abc import ABC, abstractmethod
from typing import Optional


class BaseExchange(ABC):
    """Abstract interface all exchange adapters must implement."""

    @abstractmethod
    def fetch_ohlcv(self, symbol: str, timeframe: str, limit: int) -> list:
        """Return list of [timestamp, open, high, low, close, volume]."""

    @abstractmethod
    def fetch_orderbook(self, symbol: str, depth: int) -> dict:
        """Return {'bids': [[price, size], ...], 'asks': [[price, size], ...]}."""

    @abstractmethod
    def fetch_ticker(self, symbol: str) -> dict:
        """Return ticker with at minimum 'last', 'bid', 'ask'."""

    @abstractmethod
    def fetch_funding_rate(self, symbol: str) -> float:
        """Return current funding rate as a float (e.g. 0.0001)."""

    @abstractmethod
    def fetch_balance(self) -> float:
        """Return available balance in USDT (or USD equivalent)."""

    @abstractmethod
    def fetch_position(self, symbol: str) -> Optional[dict]:
        """Return current open position or None."""

    @abstractmethod
    def set_leverage(self, symbol: str, leverage: int) -> None:
        """Set leverage for the symbol."""

    @abstractmethod
    def place_order(self, symbol: str, side: str, amount: float,
                    order_type: str = "market", price: Optional[float] = None,
                    params: Optional[dict] = None) -> dict:
        """Place an order. side='buy'|'sell'. Returns order dict."""

    @abstractmethod
    def cancel_order(self, order_id: str, symbol: str) -> None:
        """Cancel an open order."""

    @abstractmethod
    def fetch_open_orders(self, symbol: str) -> list:
        """Return list of open orders."""
