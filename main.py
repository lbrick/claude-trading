"""
BTC Scalping Bot — main entry point.

Supports BitMEX, OKX, or both simultaneously.
Run: python main.py [--config config.yaml]
"""
import argparse
import time
import sys
from loguru import logger

from bot.config import load_config
from bot.exchanges.bitmex import BitMEXExchange
from bot.exchanges.okx import OKXExchange
from bot.data.feed import MarketFeed
from bot.strategies.ema_momentum import EMAMomentumStrategy
from bot.strategies.rsi_reversion import RSIReversionStrategy
from bot.strategies.orderbook_imbalance import OrderBookImbalanceStrategy
from bot.strategies.volume_delta import VolumeDeltaStrategy
from bot.strategies.volatility_regime import VolatilityRegimeStrategy
from bot.strategies.funding_rate import FundingRateStrategy
from bot.strategies.claude_analyst import ClaudeAnalystStrategy
from bot.engine.heat_index import HeatIndex
from bot.engine.sizer import PositionSizer
from bot.engine.risk import RiskManager
from bot.engine.executor import TradeExecutor
from bot.wolf.trade_logger import WolfTradeLogger


def setup_logging(verbose: bool = False) -> None:
    logger.remove()
    console_level = "DEBUG" if verbose else "INFO"
    logger.add(sys.stderr, level=console_level,
               format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}")
    logger.add("logs/bot_{time:YYYY-MM-DD}.log", level="DEBUG", rotation="1 day",
               retention="30 days", compression="gz")


def build_exchange(config: dict, exchange_name: str):
    testnet = config["testnet"]
    cfg = config["exchanges"][exchange_name]

    if exchange_name == "bitmex":
        return BitMEXExchange(
            api_key=cfg["api_key"],
            api_secret=cfg["api_secret"],
            testnet=testnet,
        )
    elif exchange_name == "okx":
        return OKXExchange(
            api_key=cfg["api_key"],
            api_secret=cfg["api_secret"],
            passphrase=cfg["passphrase"],
            testnet=testnet,
        )
    else:
        raise ValueError(f"Unknown exchange: {exchange_name}")


def build_strategies() -> list:
    return [
        EMAMomentumStrategy(),
        RSIReversionStrategy(),
        OrderBookImbalanceStrategy(),
        VolumeDeltaStrategy(),
        VolatilityRegimeStrategy(),
        FundingRateStrategy(),
        ClaudeAnalystStrategy(),   # async AI regime signal — refreshes every 90s
    ]


def run_exchange_loop(exchange_name: str, config: dict) -> None:
    """Main trading loop for a single exchange."""
    logger.info(f"[{exchange_name.upper()}] Starting trading loop")

    exchange = build_exchange(config, exchange_name)
    strategies = build_strategies()

    # Override symbol for BitMEX (uses different format)
    if exchange_name == "bitmex":
        config["market"]["symbol"] = config["market"]["bitmex_symbol"]

    feed = MarketFeed(exchange, config)
    heat_engine = HeatIndex(config, strategies)
    sizer = PositionSizer(config)
    risk = RiskManager(config, exchange, config["market"]["symbol"])
    wolf = WolfTradeLogger(exchange_name)
    executor = TradeExecutor(config, exchange, sizer, risk, wolf)

    test_mode = config.get("test_mode", False)
    print(wolf.session_start_summary())

    interval = config["loop"]["interval_seconds"]
    logger.info(
        f"[{exchange_name.upper()}] Loop interval: {interval}s | "
        f"Testnet: {config['testnet']} | "
        f"Mode: {'TEST (no real orders)' if test_mode else 'LIVE'}"
    )

    while True:
        try:
            snap = feed.snapshot()
            if snap is None:
                logger.warning(f"[{exchange_name.upper()}] Snapshot failed, skipping cycle")
                time.sleep(interval)
                continue

            heat = heat_engine.update(snap)
            balance = executor._test_balance if test_mode else exchange.fetch_balance()

            dir_str = 'LONG' if heat.direction == 1 else 'SHORT' if heat.direction == -1 else 'FLAT'
            prefix = '[TEST]' if test_mode else f'[{exchange_name.upper()}]'
            logger.info(
                f"{prefix} Price=${snap.last_price:,.2f} | "
                f"Heat={heat.value:+.4f} | Edge={heat.edge:.4f} | {dir_str} | "
                f"Balance={balance:.4f} {config.get('margin_currency', 'USDT')} | "
                f"Signals: " + " ".join(
                    f"{k.split('_')[0]}={v:+.2f}" for k, v in heat.individual.items()
                )
            )

            executor.execute(heat, balance, snap)

        except KeyboardInterrupt:
            logger.info(f"[{exchange_name.upper()}] Shutdown requested")
            wolf.session_end_summary()
            break
        except Exception as e:
            logger.error(f"[{exchange_name.upper()}] Loop error: {e}")

        time.sleep(interval)


def main() -> None:
    parser = argparse.ArgumentParser(description="BTC Scalping Bot")
    parser.add_argument("--config", default="config.yaml", help="Path to config file")
    args = parser.parse_args()

    setup_logging(verbose=True)   # always verbose — logs go to file, console gets everything
    config = load_config(args.config)

    mode = config.get("mode", "okx").lower()
    logger.info(f"Starting in mode: {mode.upper()}")

    if mode == "both":
        # Run both exchanges in separate threads
        import threading
        import copy

        config_bitmex = copy.deepcopy(config)
        config_okx = copy.deepcopy(config)

        t_bitmex = threading.Thread(
            target=run_exchange_loop,
            args=("bitmex", config_bitmex),
            daemon=True,
            name="bitmex-loop"
        )
        t_okx = threading.Thread(
            target=run_exchange_loop,
            args=("okx", config_okx),
            daemon=True,
            name="okx-loop"
        )
        t_bitmex.start()
        t_okx.start()

        try:
            while t_bitmex.is_alive() or t_okx.is_alive():
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("Shutdown requested — waiting for threads to finish")

    elif mode in ("bitmex", "okx"):
        run_exchange_loop(mode, config)
    else:
        logger.error(f"Unknown mode: {mode}. Use 'bitmex', 'okx', or 'both'")
        sys.exit(1)


if __name__ == "__main__":
    main()
