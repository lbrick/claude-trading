"""
Testnet connectivity check.
Tests public market data endpoints (no API keys needed for these).
Run: python test_connection.py
"""
import ccxt
from loguru import logger
import sys

logger.remove()
logger.add(sys.stdout, level="INFO", format="<green>{time:HH:mm:ss}</green> | <level>{level}</level> | {message}")


def test_okx_public():
    logger.info("Testing OKX testnet (public endpoints)...")
    ex = ccxt.okx({"enableRateLimit": True})
    ex.set_sandbox_mode(True)

    # Fetch ticker (public, no auth needed)
    ticker = ex.fetch_ticker("BTC/USDT:USDT")
    logger.info(f"OKX | BTC/USDT:USDT | Last: ${ticker['last']:,.2f} | Bid: ${ticker['bid']:,.2f} | Ask: ${ticker['ask']:,.2f}")

    # Fetch OHLCV (public)
    ohlcv = ex.fetch_ohlcv("BTC/USDT:USDT", "1m", limit=5)
    logger.info(f"OKX | 1m candles fetched: {len(ohlcv)} bars | Latest close: ${ohlcv[-1][4]:,.2f}")

    # Fetch orderbook (public)
    ob = ex.fetch_order_book("BTC/USDT:USDT", limit=5)
    logger.info(f"OKX | Orderbook | Best bid: ${ob['bids'][0][0]:,.2f} | Best ask: ${ob['asks'][0][0]:,.2f}")

    # Funding rate (public)
    fr = ex.fetch_funding_rate("BTC/USDT:USDT")
    logger.info(f"OKX | Funding rate: {fr.get('fundingRate', 'N/A')}")

    logger.info("OKX public endpoint test: PASSED")


def test_bitmex_public():
    logger.info("Testing BitMEX testnet (public endpoints)...")
    ex = ccxt.bitmex({"enableRateLimit": True})
    ex.set_sandbox_mode(True)

    ticker = ex.fetch_ticker("BTC/USD:BTC")
    logger.info(f"BitMEX | BTC/USD | Last: ${ticker['last']:,.2f} | Bid: ${ticker['bid']:,.2f} | Ask: ${ticker['ask']:,.2f}")

    ohlcv = ex.fetch_ohlcv("BTC/USD:BTC", "1m", limit=5)
    logger.info(f"BitMEX | 1m candles fetched: {len(ohlcv)} bars | Latest close: ${ohlcv[-1][4]:,.2f}")

    ob = ex.fetch_order_book("BTC/USD:BTC", limit=5)
    logger.info(f"BitMEX | Orderbook | Best bid: ${ob['bids'][0][0]:,.2f} | Best ask: ${ob['asks'][0][0]:,.2f}")

    logger.info("BitMEX public endpoint test: PASSED")


def test_strategy_imports():
    logger.info("Testing strategy imports...")
    from bot.strategies.ema_momentum import EMAMomentumStrategy
    from bot.strategies.rsi_reversion import RSIReversionStrategy
    from bot.strategies.orderbook_imbalance import OrderBookImbalanceStrategy
    from bot.strategies.volume_delta import VolumeDeltaStrategy
    from bot.strategies.volatility_regime import VolatilityRegimeStrategy
    from bot.strategies.funding_rate import FundingRateStrategy
    from bot.engine.heat_index import HeatIndex
    from bot.engine.sizer import PositionSizer
    from bot.engine.risk import RiskManager
    from bot.config import load_config
    logger.info("All imports: PASSED")


if __name__ == "__main__":
    errors = []

    test_strategy_imports()

    try:
        test_okx_public()
    except Exception as e:
        logger.error(f"OKX test FAILED: {e}")
        errors.append(f"OKX: {e}")

    try:
        test_bitmex_public()
    except Exception as e:
        logger.error(f"BitMEX test FAILED: {e}")
        errors.append(f"BitMEX: {e}")

    if errors:
        logger.warning(f"\n{len(errors)} test(s) failed:")
        for err in errors:
            logger.warning(f"  - {err}")
        sys.exit(1)
    else:
        logger.info("\nAll connectivity tests PASSED. Bot is ready to run.")
