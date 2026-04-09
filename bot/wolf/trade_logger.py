"""
Wolf Trade Logger — cross-session trade memory for Claude.

Writes every trade to .wolf/tradelog.json so that Claude can recall
prior trades, learn patterns, and improve decision-making across sessions.

Also appends one-line entries to .wolf/memory.md per the OpenWolf protocol.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from loguru import logger

# WOLF_DIR env var lets the deploy/ or Docker runtime point to its own .wolf/
# without that, fall back to the project root's .wolf/ (dev mode)
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_env_wolf = os.environ.get("WOLF_DIR")
WOLF_DIR = Path(_env_wolf).resolve() if _env_wolf else (_PROJECT_ROOT / ".wolf")
TRADELOG_PATH = WOLF_DIR / "tradelog.json"
MEMORY_PATH = WOLF_DIR / "memory.md"


class WolfTradeLogger:
    """
    Logs every trade lifecycle to .wolf/tradelog.json.

    Call on_trade_open() when an order fills.
    Call on_trade_close() when the position exits (any reason).

    Provides session_start_summary() to orient Claude at the top of each run.
    """

    def __init__(self, exchange_name: str):
        self.exchange_name = exchange_name
        self._open_trade: Optional[dict] = None
        self._session_trades: list[dict] = []

    def on_trade_open(
        self,
        symbol: str,
        side: str,
        entry_price: float,
        leverage: int,
        size: float,
        heat_value: float,
        edge: float,
        balance_before: float,
        strategy_signals: Optional[dict] = None,
    ) -> str:
        """Record a trade open. Returns trade_id."""
        ts = datetime.now(timezone.utc)
        trade_id = f"trade-{ts.strftime('%Y%m%d%H%M%S')}-{self.exchange_name[:3]}"

        self._open_trade = {
            "id": trade_id,
            "timestamp_open": ts.isoformat(),
            "timestamp_close": None,
            "exchange": self.exchange_name,
            "symbol": symbol,
            "side": side,
            "entry_price": entry_price,
            "exit_price": None,
            "leverage": leverage,
            "size": size,
            "pnl_usd": None,
            "pnl_pct": None,
            "heat_value": round(heat_value, 4),
            "edge": round(edge, 4),
            "exit_reason": None,
            "strategy_signals": strategy_signals or {},
            "duration_seconds": None,
            "balance_before": balance_before,
            "balance_after": None,
        }
        logger.debug(f"[Wolf] Trade opened: {trade_id}")
        return trade_id

    def on_trade_close(
        self,
        exit_price: float,
        exit_reason: str,
        balance_after: float,
    ) -> Optional[dict]:
        """Complete and persist the open trade. Returns the completed trade dict."""
        if self._open_trade is None:
            logger.debug("[Wolf] on_trade_close called with no open trade — skipping")
            return None

        trade = self._open_trade
        now = datetime.now(timezone.utc)
        open_dt = datetime.fromisoformat(trade["timestamp_open"])

        trade["timestamp_close"] = now.isoformat()
        trade["exit_price"] = exit_price
        trade["exit_reason"] = exit_reason
        trade["balance_after"] = balance_after
        trade["duration_seconds"] = int((now - open_dt).total_seconds())

        # Levered PnL calculation
        entry = trade["entry_price"]
        if entry and exit_price and entry > 0:
            price_diff = (exit_price - entry) if trade["side"] == "buy" else (entry - exit_price)
            pnl_pct = (price_diff / entry) * trade["leverage"] * 100
            pnl_usd = trade["balance_before"] * (pnl_pct / 100)
            trade["pnl_pct"] = round(pnl_pct, 4)
            trade["pnl_usd"] = round(pnl_usd, 4)

        self._open_trade = None
        self._persist(trade)
        self._append_memory(trade)
        return trade

    def session_start_summary(self) -> str:
        """
        Returns a text summary of recent trade history.
        Print this at bot startup so Claude has context on prior performance.
        """
        trades = self._load_all()
        completed = [t for t in trades if t.get("timestamp_close") and t.get("pnl_usd") is not None]

        if not completed:
            return "[Wolf] No prior completed trades on record — starting fresh."

        recent = completed[-20:]
        wins = [t for t in recent if t["pnl_usd"] > 0]
        losses = [t for t in recent if t["pnl_usd"] <= 0]
        total_pnl = sum(t["pnl_usd"] for t in recent)
        win_rate = len(wins) / len(recent) * 100

        exit_counts: dict[str, int] = {}
        for t in recent:
            r = t.get("exit_reason", "unknown")
            exit_counts[r] = exit_counts.get(r, 0) + 1

        avg_duration = sum(t.get("duration_seconds", 0) for t in recent) / len(recent)

        lines = [
            "",
            "╔═══════════════════════════════════════════╗",
            "║       Wolf Trade Memory — Session Start    ║",
            "╚═══════════════════════════════════════════╝",
            f"  Last {len(recent)} trades | Win rate: {win_rate:.1f}% ({len(wins)}W / {len(losses)}L)",
            f"  Total PnL: {total_pnl:+.2f} USD | Avg duration: {avg_duration:.0f}s",
            f"  Exit breakdown: {exit_counts}",
        ]

        # Best and worst trade
        best = max(recent, key=lambda t: t["pnl_usd"])
        worst = min(recent, key=lambda t: t["pnl_usd"])
        lines.append(
            f"  Best:  {best['pnl_usd']:+.2f} USD ({best['side'].upper()} lev={best['leverage']}x heat={best['heat_value']:.3f})"
        )
        lines.append(
            f"  Worst: {worst['pnl_usd']:+.2f} USD ({worst['side'].upper()} lev={worst['leverage']}x heat={worst['heat_value']:.3f})"
        )

        # Streak signals
        last_5_pnl = [t["pnl_usd"] for t in recent[-5:]]
        if len(last_5_pnl) == 5 and all(p < 0 for p in last_5_pnl):
            lines.append("  !! CAUTION: 5 consecutive losses — conditions may be unfavorable")
        elif len(last_5_pnl) >= 3 and all(p > 0 for p in last_5_pnl[-3:]):
            lines.append("  ** 3+ consecutive wins — current regime appears favorable")

        # High-edge vs low-edge win rate split
        high_edge = [t for t in recent if t.get("edge", 0) >= 0.5]
        low_edge = [t for t in recent if 0 < t.get("edge", 0) < 0.5]
        if high_edge and low_edge:
            he_wr = sum(1 for t in high_edge if t["pnl_usd"] > 0) / len(high_edge) * 100
            le_wr = sum(1 for t in low_edge if t["pnl_usd"] > 0) / len(low_edge) * 100
            lines.append(f"  Edge>=0.5 win rate: {he_wr:.0f}% ({len(high_edge)} trades) | "
                         f"Edge<0.5 win rate: {le_wr:.0f}% ({len(low_edge)} trades)")

        lines.append("")
        return "\n".join(lines)

    def session_end_summary(self) -> None:
        """Write session end entry to memory.md."""
        if not self._session_trades:
            return
        wins = [t for t in self._session_trades if (t.get("pnl_usd") or 0) > 0]
        total_pnl = sum(t.get("pnl_usd") or 0 for t in self._session_trades)
        now = datetime.now(timezone.utc).strftime("%H:%M")
        line = (
            f"| {now} | SESSION END [{self.exchange_name.upper()}]: "
            f"{len(self._session_trades)} trades, "
            f"{len(wins)}W/{len(self._session_trades) - len(wins)}L, "
            f"PnL={total_pnl:+.2f} USD "
            f"| .wolf/tradelog.json | session | ~100 |\n"
        )
        with open(MEMORY_PATH, "a") as f:
            f.write(line)
        logger.info(f"[Wolf] Session summary written to memory.md")

    # ------------------------------------------------------------------ #
    #  Internal helpers
    # ------------------------------------------------------------------ #

    def _persist(self, trade: dict) -> None:
        trades = self._load_all()
        trades.append(trade)
        TRADELOG_PATH.write_text(json.dumps(trades, indent=2))
        self._session_trades.append(trade)
        pnl_str = (
            f"{trade['pnl_usd']:+.2f} USD" if trade.get("pnl_usd") is not None else "PnL unknown"
        )
        logger.info(
            f"[Wolf] Trade logged: {trade['id']} | "
            f"{trade['side'].upper()} {trade['symbol']} | "
            f"exit={trade['exit_reason']} | {pnl_str} | "
            f"dur={trade['duration_seconds']}s"
        )

    def _load_all(self) -> list:
        if TRADELOG_PATH.exists():
            try:
                return json.loads(TRADELOG_PATH.read_text())
            except Exception:
                return []
        return []

    def _append_memory(self, trade: dict) -> None:
        now = datetime.now(timezone.utc).strftime("%H:%M")
        pnl_str = (
            f"{trade['pnl_usd']:+.2f} USD ({trade['pnl_pct']:+.2f}%)"
            if trade.get("pnl_usd") is not None else "PnL unknown"
        )
        line = (
            f"| {now} | {trade['id']}: {trade['side'].upper()} {trade['symbol']} "
            f"@ {trade['entry_price']}→{trade['exit_price']} "
            f"exit={trade['exit_reason']} {pnl_str} "
            f"lev={trade['leverage']}x heat={trade['heat_value']:.3f} "
            f"dur={trade['duration_seconds']}s"
            f" | .wolf/tradelog.json | trade | ~50 |\n"
        )
        with open(MEMORY_PATH, "a") as f:
            f.write(line)
