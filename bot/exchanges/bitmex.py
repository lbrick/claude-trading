from typing import Optional
import ccxt
from loguru import logger
from .base import BaseExchange


class BitMEXExchange(BaseExchange):

    def __init__(self, api_key: str, api_secret: str, testnet: bool = True):
        self.exchange = ccxt.bitmex({
            "apiKey": api_key,
            "secret": api_secret,
            "enableRateLimit": True,
        })
        if testnet:
            self.exchange.set_sandbox_mode(True)
            logger.info("BitMEX: running in TESTNET mode")
        else:
            logger.warning("BitMEX: running in LIVE mode")

    def fetch_ohlcv(self, symbol: str, timeframe: str, limit: int) -> list:
        return self.exchange.fetch_ohlcv(symbol, timeframe, limit=limit)

    def fetch_orderbook(self, symbol: str, depth: int) -> dict:
        return self.exchange.fetch_order_book(symbol, limit=depth)

    def fetch_ticker(self, symbol: str) -> dict:
        return self.exchange.fetch_ticker(symbol)

    def fetch_funding_rate(self, symbol: str) -> float:
        try:
            data = self.exchange.fetch_funding_rate(symbol)
            return float(data.get("fundingRate", 0.0))
        except Exception as e:
            logger.warning(f"BitMEX funding rate fetch failed: {e}")
            return 0.0

    def fetch_balance(self) -> float:
        # Using BTC/USDT:USDT (USDT-margined linear perp) — balance is in USDT
        balance = self.exchange.fetch_balance({"type": "swap"})
        usdt = balance.get("USDT", {}).get("total", 0)
        return float(usdt or 0)

    def fetch_position(self, symbol: str) -> Optional[dict]:
        try:
            positions = self.exchange.fetch_positions([symbol])
            for pos in positions:
                if pos.get("contracts", 0) and pos["contracts"] != 0:
                    return pos
            return None
        except Exception as e:
            logger.warning(f"BitMEX position fetch failed: {e}")
            return None

    def set_leverage(self, symbol: str, leverage: int) -> None:
        try:
            self.exchange.set_leverage(leverage, symbol)
        except Exception as e:
            logger.warning(f"BitMEX set_leverage failed: {e}")

    def place_order(self, symbol: str, side: str, amount: float,
                    order_type: str = "market", price: Optional[float] = None,
                    params: Optional[dict] = None) -> dict:
        params = params or {}
        if order_type == "market":
            return self.exchange.create_order(symbol, "market", side, amount, None, params)
        return self.exchange.create_order(symbol, "limit", side, amount, price, params)

    def cancel_order(self, order_id: str, symbol: str) -> None:
        self.exchange.cancel_order(order_id, symbol)

    def fetch_open_orders(self, symbol: str) -> list:
        return self.exchange.fetch_open_orders(symbol)
