from datetime import date
from typing import Optional
from loguru import logger
from bot.exchanges.base import BaseExchange


class RiskManager:
    """
    Daily drawdown kill switch.

    Records the account balance at the start of each trading day.
    If balance drops more than 10% below the day-start balance,
    the bot is halted for the rest of the day.

    Also tracks per-session stats for logging.
    """

    def __init__(self, config: dict, exchange: BaseExchange, symbol: str):
        self.drawdown_limit = config["risk"]["daily_drawdown_limit"]
        self.exchange = exchange
        self.symbol = symbol

        # In test mode, seed day-start balance from config so drawdown gate works
        self._test_mode = config.get("test_mode", False)
        self._test_starting_balance = config.get("test_starting_balance", 0.0) if self._test_mode else None

        self._day_start_balance: float = 0.0
        self._session_date: date = date.min
        self._halted: bool = False
        self._trades_today: int = 0
        self._pnl_today: float = 0.0

    def _refresh_day(self) -> None:
        today = date.today()
        if today != self._session_date:
            self._session_date = today
            self._halted = False
            self._trades_today = 0
            self._pnl_today = 0.0
            if self._test_starting_balance is not None:
                self._day_start_balance = self._test_starting_balance
                logger.info(
                    f"New trading day {today} | Start balance (test): {self._day_start_balance:.4f}"
                )
            else:
                try:
                    self._day_start_balance = self.exchange.fetch_balance()
                    logger.info(
                        f"New trading day {today} | Start balance: {self._day_start_balance:.4f}"
                    )
                except Exception as e:
                    logger.error(f"Failed to fetch start-of-day balance: {e}")

    def check(self, current_balance: Optional[float] = None) -> bool:
        """
        Returns True if trading is allowed, False if halted.
        Call this before every trade attempt.
        In test mode, pass current_balance directly to avoid hitting the exchange.
        """
        self._refresh_day()

        if self._halted:
            return False

        if self._day_start_balance <= 0:
            logger.warning("Day-start balance is zero, cannot evaluate drawdown")
            return True

        if current_balance is not None:
            current = current_balance
        else:
            try:
                current = self.exchange.fetch_balance()
            except Exception as e:
                logger.error(f"Risk balance check failed: {e}")
                return False

        drawdown = (self._day_start_balance - current) / self._day_start_balance

        if drawdown >= self.drawdown_limit:
            logger.warning(
                f"KILL SWITCH: Daily drawdown {drawdown:.1%} exceeded limit "
                f"{self.drawdown_limit:.1%}. Halting for the day."
            )
            self._halted = True
            return False

        remaining = self.drawdown_limit - drawdown
        logger.debug(
            f"Risk OK | Balance: {current:.4f} | Drawdown: {drawdown:.2%} | "
            f"Remaining buffer: {remaining:.2%}"
        )
        return True

    def record_trade(self, pnl: float) -> None:
        """Call after each completed trade to track session stats."""
        self._trades_today += 1
        self._pnl_today += pnl
        logger.info(
            f"Trade #{self._trades_today} PnL: {pnl:+.4f} | "
            f"Session PnL: {self._pnl_today:+.4f}"
        )

    @property
    def is_halted(self) -> bool:
        return self._halted

    @property
    def session_stats(self) -> dict:
        return {
            "date": str(self._session_date),
            "start_balance": self._day_start_balance,
            "trades": self._trades_today,
            "pnl": self._pnl_today,
            "halted": self._halted,
        }
