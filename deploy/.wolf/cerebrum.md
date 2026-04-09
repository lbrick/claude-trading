# Bot Cerebrum

> Runtime learning memory for the trading bot.
> Updated as patterns emerge from live trading.
> Separate from the dev repo cerebrum which tracks code decisions.

## Trading Observations

- **[2026-04-08] Fee drag kills low-edge trades.** At 6x lev, round-trip fees = ~0.24% of account. Any trade at edge <0.25 needs >0.04% price move just to break even after fees. Most edge_fade exits at 0.15 edge result in -0.06% to +0.03% — fees consume the entire move.
- **[2026-04-08] edge_fade is the dominant exit (21/24 trades).** TP rarely reached. Either TP too wide for typical scalp duration, or edge decays before price reaches target.
- **[2026-04-08] 1 stop_loss = -0.79% which wiped 3-4 wins.** SL exits are taker fills. Reduce position size slightly when entering at moderate edge to limit SL damage.
- **[2026-04-08] Bot correctly trades both directions after funding rate fix.** v2 was 100% LONG due to funding bug.
- **[2026-04-08] Stop cascade pattern observed.** Consecutive SLs indicate choppy declining market. 2-min cooldown after 2 losses implemented in v4.
- **[2026-04-09] 1m scalping is mathematically unviable.** Typical 1m BTC move ($5-20) < round-trip fee break-even (~$50 at 5-7x). Moved to 5m primary / 15m context in v5.
- **[2026-04-09] SL asymmetry is the persistent core problem.** 1 SL hit (-$10.80) wiped 5 edge_fade losses combined. At current leverage/TP, SL damage >> TP gain. Need 2:1 R:R minimum and BE trail.
- **[2026-04-09] Edge_fade exits winners prematurely.** v5 SHORT exited at +0.16% unrealised (price $70,946) while TP was $70,691 — only $255 away. Single noisy orderbook candle caused exit. Fix in v6: require 2 consecutive cycles below threshold.
- **[2026-04-09] Break-even trail is essential.** When a position reaches 50%+ of TP distance, worst case should be scratch not loss. Implemented in v6 executor.

## Signal Architecture Learnings

- **[2026-04-09] VolatilityRegime must return 0.0 for normal ATR.** Was returning +0.5 for "healthy" conditions — created permanent LONG bias across all 535 v6 cycles. Fixed in v7.
- **[2026-04-09] Orderbook weight must be ≤ 1.0 vs EMA weight ≥ 2.0.** At OB w=2.0, a single +0.94 snapshot can cancel EMA=-0.52 and flip heat positive. Orderbook is 5-second noise; EMA is 5-minute trend. v7: EMA=2.0, OB=0.8.
- **[2026-04-09] CRITICAL: HeatIndex denominator must exclude silent strategies.** claude_analyst (w=2.0, disabled) + funding_rate (w=1.0, =0.0 on testnet) = 34% dead weight. Suppressed all heat values by 43%. Signals reaching raw=0.22 only registered as 0.15. Fix in v8: normalise over active weight only (strategies returning non-zero). This bug caused 3 hours of zero trades in v7 during a bullish trending session.

## Regime Notes

<!-- Notes on current market conditions and how strategies are performing. -->

## Risk Events

<!-- Any kill-switch triggers, large losses, or anomalous behavior. -->

## Exchange Notes

- **[2026-04-08] OKX funding rate format:** Returned as decimal e.g. `-0.00375` = -0.375%. NOT basis points. Code must divide by 0.004 (not 0.001) for correct normalization.
- **[2026-04-08] OKX orderbook level format:** `[price, size, num_orders]` — 3 values, not 2. Use index access `level[0], level[1]`.
