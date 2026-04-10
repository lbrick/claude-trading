"""
TradeExecutor — manages the full trade lifecycle.

In live mode: places real orders via the exchange.
In test_mode: records every decision as a TEST TRADE using live market prices,
              tracks simulated PnL against actual subsequent prices.
              No orders are sent to the exchange in test mode.
"""
import time
from typing import Optional
import numpy as np
from loguru import logger
from bot.exchanges.base import BaseExchange
from bot.data.feed import MarketSnapshot
from bot.engine.heat_index import HeatReading
from bot.engine.sizer import PositionSizer
from bot.engine.risk import RiskManager
from bot.wolf.trade_logger import WolfTradeLogger

MAKER_FEE = 0.0002      # 0.02% OKX maker fee (limit order fills)
TAKER_FEE = 0.0005      # 0.05% OKX taker fee (SL market fills)
# Limit entry: place order slightly inside the spread so it fills as maker
LIMIT_OFFSET_PCT = 0.00015   # 0.015% below ask for buys, above bid for sells


class TradeExecutor:
    """
    Manages the full lifecycle of a trade.

    Live mode:
      1. Checks risk gate
      2. Sets leverage
      3. Opens position with market order
      4. Places SL/TP orders
      5. Closes on signal flip or SL/TP hit

    Test mode (config["test_mode"] = true):
      - All steps identical except no exchange.place_order() is called
      - Entry/exit prices taken from live market data
      - PnL tracked against actual price movement
      - Every trade logged to .wolf/tradelog.json as a test trade
    """

    def __init__(self, config: dict, exchange: BaseExchange,
                 sizer: PositionSizer, risk: RiskManager,
                 wolf: WolfTradeLogger):
        self.config = config
        self.exchange = exchange
        self.sizer = sizer
        self.risk = risk
        self.wolf = wolf
        self.symbol = config["market"]["symbol"]
        self.tp_mult = config["risk"]["take_profit_multiplier"]
        self.max_loss_pct = config["risk"]["max_loss_per_trade"]
        self.test_mode = config.get("test_mode", False)
        self.margin_currency = config.get("margin_currency", "USDT")
        self._bal_sym = "BTC" if self.margin_currency == "BTC" else "$"
        # Min edge to stay in a position — exit early if conviction drops below this
        hi_cfg = config.get("heat_index", {})
        self.min_edge_to_hold = hi_cfg.get("min_edge_to_hold", 0.05)
        # v10: EMA must show meaningful trend conviction before entry.
        # Prevents entries when heat is driven by OB/volume noise, not EMA trend.
        self._min_ema_strength = float(hi_cfg.get("min_ema_strength_to_trade", 0.0))
        # v11: RSI must not strongly oppose entry direction.
        # e.g. entering LONG when RSI is deeply overbought (score < -0.15) = exhaustion trap.
        # max_opposing_rsi=0.15 means block if |rsi opposes direction| > 0.15
        self._max_opposing_rsi = float(hi_cfg.get("max_opposing_rsi", 0.0))
        # v14: Volume delta must not strongly oppose entry direction.
        # LONG + volume_delta < -threshold = sustained selling pressure, buyers absent.
        # SHORT + volume_delta > +threshold = sustained buying pressure, sellers absent.
        self._max_opposing_volume = float(hi_cfg.get("max_opposing_volume", 0.0))

        # Live-mode state
        self._active_sl_order: Optional[str] = None
        self._active_tp_order: Optional[str] = None

        # Shared state (live + test)
        self._entry_price: Optional[float] = None
        self._position_side: Optional[int] = None   # +1 long, -1 short
        self._sl_price: Optional[float] = None
        self._tp_price: Optional[float] = None
        self._last_price: float = 0.0
        self._last_balance: float = 0.0

        # Test-mode only
        self._test_balance: float = config.get("test_starting_balance", 1000.0)
        self._test_starting_balance: float = self._test_balance
        self._test_leverage: int = 1
        self._test_size: float = 0.0
        self._test_trades: int = 0
        self._test_wins: int = 0

        # v4: Consecutive-loss cooldown
        self._consecutive_losses: int = 0
        self._cooldown_until: float = 0.0   # epoch seconds

        # v5: Minimum gap between any close and next entry
        loop_cfg = config.get("loop", {})
        self._min_trade_gap: float = float(loop_cfg.get("min_trade_gap_seconds", 120))
        self._last_close_time: float = 0.0
        self._chop_loss_threshold: int = int(loop_cfg.get("chop_loss_threshold", 3))
        self._chop_cooldown_secs: float = float(loop_cfg.get("chop_cooldown_seconds", 300))

        # v6: Edge-fade requires N consecutive cycles below threshold before exiting
        self._edge_fade_cycles_required: int = int(loop_cfg.get("edge_fade_cycles", 2))
        self._cycles_below_hold: int = 0

        # v6: Break-even trail — once position reaches be_trigger_pct of TP distance,
        # trail SL to entry + small buffer so worst case is scratch not loss
        hi_cfg2 = config.get("heat_index", {})
        self._be_trigger_pct: float = float(hi_cfg2.get("breakeven_trigger_pct", 0.5))
        self._be_buffer_pct: float = float(hi_cfg2.get("breakeven_buffer_pct", 0.0005))
        self._be_locked: bool = False   # True once we've moved SL to break-even

        # v6: EMA flip confirmation — require EMA signal to be directionally
        # consistent for N cycles before entry (avoids one-candle crossover traps)
        self._ema_confirm_cycles: int = int(loop_cfg.get("ema_confirm_cycles", 2))
        self._ema_direction_streak: int = 0   # +N = N bullish cycles, -N = N bearish

        # v12/v13: Post-TP cooldown gate — after a TP exit, block re-entry in the same
        # direction for POST_TP_COOLDOWN_SECS. Prevents chasing a local high/low right
        # after a TP hit before the EMA has had time to reflect a potential reversal.
        # Time-based (not heat-reset) so it releases after a fixed window regardless of
        # trend strength — avoids locking out genuine continuation entries indefinitely.
        self._post_tp_direction: Optional[int] = None   # direction of last TP exit
        self._post_tp_lockout_until: float = 0.0         # epoch time cooldown expires

        if self.test_mode:
            logger.info(
                f"[TEST MODE] TradeExecutor running in TEST MODE — "
                f"no real orders will be placed | "
                f"Starting balance: {self._test_balance:.4f} {self.margin_currency}"
            )

    # ── Main loop entry point ────────────────────────────────────

    def execute(self, heat: HeatReading, balance: float, snap: MarketSnapshot) -> None:
        last_price = snap.last_price
        self._last_price = last_price
        self._last_balance = balance if not self.test_mode else self._test_balance

        if self.test_mode:
            self._execute_test(heat, snap)
        else:
            self._execute_live(heat, balance, last_price)

    # ── Test mode execution ──────────────────────────────────────

    def _execute_test(self, heat: HeatReading, snap: MarketSnapshot) -> None:
        last_price = snap.last_price
        in_position = self._position_side is not None

        # Check if SL or TP was hit since last cycle
        if in_position:
            hit = self._check_sl_tp_hit(last_price)
            if hit:
                return

        # EXIT: signal flipped against us — market order out (taker fee)
        if in_position and heat.direction != 0 and heat.direction != self._position_side:
            exit_price = last_price
            logger.info(
                f"[TEST] ◀ SIGNAL FLIP — closing {'LONG' if self._position_side==1 else 'SHORT'} | "
                f"exit=${exit_price:,.2f}"
            )
            self._test_close(exit_price, "signal_flip", fee=TAKER_FEE)
            return

        # EXIT: conviction dropped too low — but require N consecutive cycles to avoid
        # single-candle noise causing premature exit (v6)
        if in_position:
            if heat.edge < self.min_edge_to_hold:
                self._cycles_below_hold += 1
            else:
                self._cycles_below_hold = 0

            if self._cycles_below_hold >= self._edge_fade_cycles_required:
                unrealised = self._calc_unrealised_pnl(last_price)
                if self._position_side == 1:
                    exit_price = round(last_price + last_price * LIMIT_OFFSET_PCT, 1)
                else:
                    exit_price = round(last_price - last_price * LIMIT_OFFSET_PCT, 1)
                logger.info(
                    f"[TEST] ◀ EDGE FADE ({self._cycles_below_hold} cycles edge<{self.min_edge_to_hold}) | "
                    f"limit exit=${exit_price:,.2f} | unrealised={unrealised:+.2f}%"
                )
                self._test_close(exit_price, "edge_fade", fee=MAKER_FEE)
                return

        # HOLD: still in position with enough conviction
        if in_position:
            unrealised = self._calc_unrealised_pnl(last_price)

            # v6: Break-even trail — if price has moved be_trigger_pct of the TP distance
            # in our favour, move SL to entry + small buffer (lock in scratch worst case)
            if not self._be_locked and self._entry_price and self._tp_price and self._sl_price:
                tp_dist = abs(self._tp_price - self._entry_price)
                price_favour = (last_price - self._entry_price) * self._position_side
                if price_favour >= tp_dist * self._be_trigger_pct:
                    # Move SL to entry + buffer (direction-aware)
                    buf = self._entry_price * self._be_buffer_pct
                    if self._position_side == 1:
                        new_sl = round(self._entry_price + buf, 1)
                        if new_sl > self._sl_price:
                            self._sl_price = new_sl
                            self._be_locked = True
                            logger.info(
                                f"[TEST] ⇡ BREAK-EVEN TRAIL — SL moved to ${new_sl:,.2f} "
                                f"(price ${last_price:,.2f} hit {self._be_trigger_pct:.0%} of TP dist)"
                            )
                    else:
                        new_sl = round(self._entry_price - buf, 1)
                        if new_sl < self._sl_price:
                            self._sl_price = new_sl
                            self._be_locked = True
                            logger.info(
                                f"[TEST] ⇣ BREAK-EVEN TRAIL — SL moved to ${new_sl:,.2f} "
                                f"(price ${last_price:,.2f} hit {self._be_trigger_pct:.0%} of TP dist)"
                            )

            logger.debug(
                f"[TEST] HOLDING {'LONG' if self._position_side==1 else 'SHORT'} | "
                f"entry=${self._entry_price:,.2f} current=${last_price:,.2f} | "
                f"unrealised PnL: {unrealised:+.2f}% | "
                f"SL=${self._sl_price:,.2f} TP=${self._tp_price:,.2f} | "
                f"edge={heat.edge:.3f}"
                + (" [BE]" if self._be_locked else "")
            )
            return

        # ── Entry gates ───────────────────────────────────────────

        # v8-fix: Track EMA streak BEFORE direction check — streak must build while heat
        # is below threshold, otherwise we can never satisfy the confirmation gate
        ema_score = heat.individual.get("ema_momentum", 0.0)
        if ema_score > 0.05:
            self._ema_direction_streak = max(1, self._ema_direction_streak + 1)
        elif ema_score < -0.05:
            self._ema_direction_streak = min(-1, self._ema_direction_streak - 1)
        else:
            self._ema_direction_streak = 0

        # No signal (heat below threshold) — don't reset streak, it's still building
        if heat.direction == 0:
            return

        now = time.time()

        # v5 gate 1: Minimum inter-trade gap — prevents re-entry immediately after any close
        gap_elapsed = now - self._last_close_time
        if self._last_close_time > 0 and gap_elapsed < self._min_trade_gap:
            remaining = self._min_trade_gap - gap_elapsed
            logger.debug(f"[TEST] TRADE GAP — {remaining:.0f}s until next entry allowed")
            return

        # v4 gate 2: Cooldown after consecutive losses
        if now < self._cooldown_until:
            remaining = self._cooldown_until - now
            logger.debug(f"[TEST] CHOP COOLDOWN — {remaining:.0f}s remaining, skipping entry")
            return

        # v6 gate 3: EMA confirmation — require EMA to have been directionally
        # consistent for N cycles (avoids one-candle crossover traps)
        streak_needed = self._ema_confirm_cycles * heat.direction  # +N for long, -N for short
        streak_ok = (heat.direction == 1 and self._ema_direction_streak >= self._ema_confirm_cycles) or \
                    (heat.direction == -1 and self._ema_direction_streak <= -self._ema_confirm_cycles)
        if not streak_ok:
            logger.debug(
                f"[TEST] EMA CONFIRM — streak={self._ema_direction_streak} "
                f"need={'≥' if heat.direction==1 else '≤'}{streak_needed}, skipping entry"
            )
            return

        # v13 gate 4: Post-TP cooldown gate — block same-direction re-entry for 240s
        # after a TP exit. Gives the 5m EMA time to reflect a potential reversal.
        # Time-based so it always releases; avoids indefinite lockout in strong trends.
        if self._post_tp_direction == heat.direction and now < self._post_tp_lockout_until:
            remaining = self._post_tp_lockout_until - now
            logger.debug(
                f"[TEST] POST-TP COOLDOWN — {remaining:.0f}s until same-direction re-entry allowed "
                f"after TP {'LONG' if heat.direction==1 else 'SHORT'}"
            )
            return

        # v10 gate 5: EMA strength gate — primary trend must show meaningful conviction.
        # Prevents entries when heat crosses threshold via OB/volume noise while EMA is weak.
        if self._min_ema_strength > 0:
            ema_score = heat.individual.get("ema_momentum", 0.0)
            ema_aligned = (heat.direction == 1 and ema_score >= self._min_ema_strength) or \
                          (heat.direction == -1 and ema_score <= -self._min_ema_strength)
            if not ema_aligned:
                logger.debug(
                    f"[TEST] EMA STRENGTH — ema={ema_score:+.3f} "
                    f"need {'≥' if heat.direction==1 else '≤'}"
                    f"{'+' if heat.direction==1 else '-'}{self._min_ema_strength:.2f}, skipping entry"
                )
                return

        # v11 gate 5: RSI opposition gate — block entries where RSI strongly predicts reversal.
        # LONG entry + overbought RSI (rsi_score < -threshold) = exhaustion trap.
        # SHORT entry + oversold RSI (rsi_score > +threshold) = bounce trap.
        if self._max_opposing_rsi > 0:
            rsi_score = heat.individual.get("rsi_reversion", 0.0)
            rsi_opposing = (heat.direction == 1 and rsi_score < -self._max_opposing_rsi) or \
                           (heat.direction == -1 and rsi_score > self._max_opposing_rsi)
            if rsi_opposing:
                logger.debug(
                    f"[TEST] RSI OPPOSE — rsi={rsi_score:+.3f} opposes "
                    f"{'LONG' if heat.direction==1 else 'SHORT'} by >{self._max_opposing_rsi:.2f}, skipping entry"
                )
                return

        # v14 gate 6: Volume alignment gate — block entries where actual buying/selling
        # pressure strongly opposes the EMA direction. volume_delta < -threshold on a
        # LONG = buyers absent, trend is unsupported. Same pattern as the RSI gate.
        if self._max_opposing_volume > 0:
            vol_score = heat.individual.get("volume_delta", 0.0)
            vol_opposing = (heat.direction == 1 and vol_score < -self._max_opposing_volume) or \
                           (heat.direction == -1 and vol_score > self._max_opposing_volume)
            if vol_opposing:
                logger.debug(
                    f"[TEST] VOLUME OPPOSE — vol={vol_score:+.3f} opposes "
                    f"{'LONG' if heat.direction==1 else 'SHORT'} by >{self._max_opposing_volume:.2f}, skipping entry"
                )
                return

        # v4 gate 7: Context trend gate — only trade in direction of higher timeframe trend
        if not self._trend_gate_ok(snap, heat.direction):
            return

        if not self.risk.check(self._test_balance):
            logger.warning("[TEST] Risk gate CLOSED — skipping test trade")
            return

        leverage = self.sizer.leverage(heat)
        size = self.sizer.position_size(self._test_balance, last_price, heat, leverage)

        if size <= 0:
            return

        side = "buy" if heat.direction == 1 else "sell"
        # Limit order: place slightly inside the spread — fills as maker
        if side == "buy":
            entry_price = round(last_price - last_price * LIMIT_OFFSET_PCT, 1)
        else:
            entry_price = round(last_price + last_price * LIMIT_OFFSET_PCT, 1)

        self._test_leverage = leverage
        self._test_size = size
        self._entry_price = entry_price
        self._position_side = heat.direction
        self._post_tp_direction = None   # clear on entry — gate served its purpose
        self._calc_sl_tp(side, entry_price, leverage)
        self._test_trades += 1

        logger.info(
            f"[TEST] ▶ LIMIT {side.upper()} | "
            f"limit=${entry_price:,.2f} (market=${last_price:,.2f}) | "
            f"size={size:.4f} BTC | lev={leverage}x | "
            f"SL=${self._sl_price:,.2f} TP=${self._tp_price:,.2f} | "
            f"heat={heat.value:+.4f} edge={heat.edge:.4f} | "
            f"balance={self._test_balance:.4f} {self.margin_currency}"
        )
        logger.debug(
            f"[TEST] Signals at entry: "
            + " | ".join(f"{k}={v:+.3f}" for k, v in heat.individual.items())
        )

        self.wolf.on_trade_open(
            symbol=self.symbol,
            side=side,
            entry_price=entry_price,
            leverage=leverage,
            size=size,
            heat_value=heat.value,
            edge=heat.edge,
            balance_before=self._test_balance,
            strategy_signals=heat.individual,
        )

    def _check_sl_tp_hit(self, last_price: float) -> bool:
        """Returns True if SL or TP was triggered at current price."""
        if self._sl_price is None or self._tp_price is None:
            return False

        sl_hit = tp_hit = False

        if self._position_side == 1:   # Long
            sl_hit = last_price <= self._sl_price
            tp_hit = last_price >= self._tp_price
        else:                           # Short
            sl_hit = last_price >= self._sl_price
            tp_hit = last_price <= self._tp_price

        if sl_hit:
            logger.info(
                f"[TEST] ✗ STOP LOSS HIT | "
                f"price=${last_price:,.2f} crossed SL=${self._sl_price:,.2f}"
            )
            self._test_close(self._sl_price, "stop_loss", fee=TAKER_FEE)
            return True

        if tp_hit:
            logger.info(
                f"[TEST] ✓ TAKE PROFIT HIT | "
                f"price=${last_price:,.2f} crossed TP=${self._tp_price:,.2f}"
            )
            self._test_close(self._tp_price, "take_profit", fee=MAKER_FEE)
            return True

        return False

    def _test_close(self, exit_price: float, reason: str, fee: float = TAKER_FEE) -> None:
        """Close the test position and record PnL including fees."""
        if self._position_side is None or self._entry_price is None:
            return

        if self._position_side == 1:
            raw_pnl_pct = ((exit_price - self._entry_price) / self._entry_price) * self._test_leverage
        else:
            raw_pnl_pct = ((self._entry_price - exit_price) / self._entry_price) * self._test_leverage

        # Entry fee (maker — limit order) + exit fee
        total_fee_pct = MAKER_FEE * self._test_leverage + fee * self._test_leverage
        net_pnl_pct = (raw_pnl_pct - total_fee_pct) * 100

        pnl = self._test_balance * (net_pnl_pct / 100)
        self._test_balance = max(0.0, self._test_balance + pnl)

        if pnl > 0:
            self._test_wins += 1
            self._consecutive_losses = 0
        else:
            self._consecutive_losses += 1
            if self._consecutive_losses >= self._chop_loss_threshold:
                self._cooldown_until = time.time() + self._chop_cooldown_secs
                logger.warning(
                    f"[TEST] ⚠ CHOP COOLDOWN — {self._consecutive_losses} consecutive losses, "
                    f"pausing entries for {self._chop_cooldown_secs:.0f}s"
                )

        win_rate = (self._test_wins / self._test_trades * 100) if self._test_trades > 0 else 0
        total_return = (self._test_balance - self._test_starting_balance) / self._test_starting_balance * 100
        mc = self.margin_currency
        logger.info(
            f"[TEST] ■ CLOSE {'LONG' if self._position_side==1 else 'SHORT'} ({reason}) | "
            f"entry=${self._entry_price:,.2f} → exit=${exit_price:,.2f} | "
            f"PnL={net_pnl_pct:+.2f}% ({pnl:+.6f} {mc}) | "
            f"balance={self._test_balance:.4f} {mc} | "
            f"session: {self._test_wins}W/{self._test_trades - self._test_wins}L "
            f"({win_rate:.0f}% WR) total={total_return:+.1f}%"
        )

        # v13: Start post-TP cooldown timer on TP exits (save side before reset_state clears it)
        if reason == "take_profit":
            self._post_tp_direction = self._position_side
            self._post_tp_lockout_until = time.time() + 240   # 4 cycles = 4 min
        else:
            self._post_tp_direction = None
            self._post_tp_lockout_until = 0.0

        self.wolf.on_trade_close(
            exit_price=exit_price,
            exit_reason=reason,
            balance_after=self._test_balance,
        )
        self.risk.record_trade(pnl)
        self._last_close_time = time.time()
        self._reset_state()

    def _calc_unrealised_pnl(self, last_price: float) -> float:
        if not self._entry_price:
            return 0.0
        if self._position_side == 1:
            return ((last_price - self._entry_price) / self._entry_price) * self._test_leverage * 100
        else:
            return ((self._entry_price - last_price) / self._entry_price) * self._test_leverage * 100

    def _trend_gate_ok(self, snap: MarketSnapshot, direction: int) -> bool:
        """
        v4/v5: Only enter in the direction of the context timeframe trend.
        LONG only if price > context EMA21. SHORT only if price < context EMA21.
        Returns True (allow entry) if aligned, False (block) if counter-trend.
        Falls through (allow) if not enough context candle data.
        """
        df5 = snap.candles_context
        if df5.empty or len(df5) < 21:
            return True  # not enough data — don't gate

        ema21_5m = float(df5["close"].ewm(span=21, adjust=False).mean().iloc[-1])
        price = snap.last_price
        price_above = price > ema21_5m

        if direction == 1 and not price_above:
            logger.debug(
                f"[TEST] TREND GATE blocked LONG — price ${price:,.2f} < 5m EMA21 ${ema21_5m:,.2f}"
            )
            return False
        if direction == -1 and price_above:
            logger.debug(
                f"[TEST] TREND GATE blocked SHORT — price ${price:,.2f} > 5m EMA21 ${ema21_5m:,.2f}"
            )
            return False
        return True

    # ── Live mode execution ───────────────────────────────────────

    def _execute_live(self, heat: HeatReading, balance: float, last_price: float) -> None:
        current_pos = self.exchange.fetch_position(self.symbol)
        in_position = current_pos is not None

        if in_position and self._position_side is not None:
            if heat.direction != 0 and heat.direction != self._position_side:
                logger.info(
                    f"Signal flip: closing {'LONG' if self._position_side > 0 else 'SHORT'} position"
                )
                self._close_position(current_pos)
                return
            logger.debug("Holding position, SL/TP managing exit")
            return

        if not in_position and self._position_side is not None:
            self._on_position_closed(balance)
            return

        if heat.direction == 0:
            return

        if not self.risk.check():
            logger.warning("Risk gate CLOSED — no new trades today")
            return

        leverage = self.sizer.leverage(heat)
        size = self.sizer.position_size(balance, last_price, heat, leverage)
        if size <= 0:
            return

        side = "buy" if heat.direction == 1 else "sell"

        try:
            self.exchange.set_leverage(self.symbol, leverage)
            order = self.exchange.place_order(self.symbol, side, size)
            fill_price = order.get("average") or order.get("price") or last_price
            self._entry_price = float(fill_price)
            self._position_side = heat.direction

            logger.info(
                f"OPENED {side.upper()} | size={size} | lev={leverage}x | "
                f"price={self._entry_price} | heat={heat.value:.3f}"
            )

            self.wolf.on_trade_open(
                symbol=self.symbol, side=side, entry_price=self._entry_price,
                leverage=leverage, size=size, heat_value=heat.value, edge=heat.edge,
                balance_before=balance, strategy_signals=heat.individual,
            )
            self._place_sl_tp_live(side, self._entry_price, leverage)

        except Exception as e:
            logger.error(f"Order placement failed: {e}")

    def _place_sl_tp_live(self, side: str, entry_price: float, leverage: int) -> None:
        stop_dist = entry_price * (self.max_loss_pct / leverage)
        tp_dist = stop_dist * self.tp_mult

        if side == "buy":
            sl_price = round(entry_price - stop_dist, 1)
            tp_price = round(entry_price + tp_dist, 1)
            sl_side, tp_side = "sell", "sell"
        else:
            sl_price = round(entry_price + stop_dist, 1)
            tp_price = round(entry_price - tp_dist, 1)
            sl_side, tp_side = "buy", "buy"

        self._sl_price = sl_price
        self._tp_price = tp_price

        try:
            sl_order = self.exchange.place_order(
                self.symbol, sl_side, 0, order_type="limit", price=sl_price,
                params={"stopLoss": True, "reduceOnly": True}
            )
            self._active_sl_order = sl_order.get("id")
            logger.info(f"SL placed at ${sl_price:,.2f}")
        except Exception as e:
            logger.error(f"SL placement failed: {e}")

        try:
            tp_order = self.exchange.place_order(
                self.symbol, tp_side, 0, order_type="limit", price=tp_price,
                params={"takeProfit": True, "reduceOnly": True}
            )
            self._active_tp_order = tp_order.get("id")
            logger.info(f"TP placed at ${tp_price:,.2f}")
        except Exception as e:
            logger.error(f"TP placement failed: {e}")

    def _close_position(self, position: dict) -> None:
        self._cancel_open_orders()
        side = "buy" if self._position_side == -1 else "sell"
        try:
            contracts = abs(position.get("contracts", 0) or 0)
            if contracts > 0:
                self.exchange.place_order(self.symbol, side, contracts, params={"reduceOnly": True})
                logger.info("Position CLOSED via signal flip")
        except Exception as e:
            logger.error(f"Close position failed: {e}")
        finally:
            self.wolf.on_trade_close(
                exit_price=self._last_price, exit_reason="signal_flip",
                balance_after=self._last_balance,
            )
            self.risk.record_trade(self._estimate_pnl())
            self._reset_state()

    def _on_position_closed(self, balance: float) -> None:
        exit_reason = self._guess_sl_tp_exit()
        self.wolf.on_trade_close(
            exit_price=self._last_price, exit_reason=exit_reason, balance_after=balance,
        )
        self.risk.record_trade(0.0)
        logger.info(f"Position closed externally ({exit_reason})")
        self._reset_state()

    def _cancel_open_orders(self) -> None:
        try:
            orders = self.exchange.fetch_open_orders(self.symbol)
            for o in orders:
                self.exchange.cancel_order(o["id"], self.symbol)
        except Exception as e:
            logger.warning(f"Cancel orders failed: {e}")

    def _guess_sl_tp_exit(self) -> str:
        if self._sl_price and self._tp_price and self._last_price:
            sl_dist = abs(self._last_price - self._sl_price)
            tp_dist = abs(self._last_price - self._tp_price)
            return "stop_loss" if sl_dist < tp_dist else "take_profit"
        return "sl_or_tp"

    def _estimate_pnl(self) -> float:
        if not self._entry_price or not self._last_price:
            return 0.0
        diff = self._last_price - self._entry_price
        return diff if self._position_side == 1 else -diff

    def _calc_sl_tp(self, side: str, entry_price: float, leverage: int) -> None:
        stop_dist = entry_price * (self.max_loss_pct / leverage)
        tp_dist = stop_dist * self.tp_mult
        if side == "buy":
            self._sl_price = round(entry_price - stop_dist, 1)
            self._tp_price = round(entry_price + tp_dist, 1)
        else:
            self._sl_price = round(entry_price + stop_dist, 1)
            self._tp_price = round(entry_price - tp_dist, 1)

    def _reset_state(self) -> None:
        self._entry_price = None
        self._position_side = None
        self._active_sl_order = None
        self._active_tp_order = None
        self._sl_price = None
        self._tp_price = None
        self._test_leverage = 1
        self._test_size = 0.0
        self._be_locked = False
        self._cycles_below_hold = 0
