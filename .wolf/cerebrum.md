# Cerebrum

> OpenWolf's learning memory. Updated automatically as the AI learns from interactions.
> Do not edit manually unless correcting an error.
> Last updated: 2026-04-08

## User Preferences

<!-- How the user likes things done. Code style, tools, patterns, communication. -->

## Key Learnings

- **Project:** claude-trading — BTC scalping bot for BitMEX and/or OKX
- **Language:** Python (ccxt for exchange connectivity)
- **Architecture:** Multi-strategy signal layer → heat index aggregator → position sizer → executor
- **Heat Index:** Card-counting analogy — running weighted score with exponential decay (alpha=0.70). Represents edge strength, not just current signal snapshot.
- **Leverage:** 2x min, 20x max. Non-linear mapping: `lev = 2 + (edge^1.5 * 18)`. Only spikes at high edge.
- **Risk:** 10% daily drawdown kill switch. 1.5% max loss per trade. TP = 1.5x SL distance.
- **Strategies (6):** EMA momentum, RSI reversion, Order book imbalance, Volume delta, Volatility regime, Funding rate bias.
- **Mode:** config.yaml `mode` field: "bitmex" | "okx" | "both". Both runs in separate threads.
- **Entry gate:** min_edge_to_trade = 0.25 — no position unless heat edge >= 25%.
- **Testnet:** Both exchanges support testnet via ccxt sandbox mode. Default is testnet=true.

- **Wolf Trade Memory:** Every trade is logged to `.wolf/tradelog.json` with full context: entry/exit price, PnL, leverage, heat value, per-strategy signals, exit reason, duration. Read this at session start for pattern analysis.
- **Session Start:** `WolfTradeLogger.session_start_summary()` is printed at bot startup — shows last 20 trades, win rate, streak signals, edge-split win rates.
- **Trade Exit Reasons:** `signal_flip` (bot closed), `stop_loss`, `take_profit`, `sl_or_tp` (exit inferred from price proximity to SL/TP levels).
- **Per-strategy signals at entry** are stored in `strategy_signals` field of each trade record — useful for identifying which strategies were most predictive of good/bad outcomes.

## Do-Not-Repeat

- **[2026-04-08] OKX orderbook level format:** ccxt returns `[price, size, num_orders]` (3 values) for OKX, not `[price, size]`. Never unpack orderbook levels with `for price, size in levels` — always use index access: `price, size = level[0], level[1]`. BitMEX may differ — check before assuming 2-value levels.
- **[2026-04-08] Never use paper/mock exchange:** User rejected PaperExchange approach. Test mode is implemented directly in executor.py as `_execute_test()` — records PnL against live prices without placing orders. `paper.py` was deleted.
- **[2026-04-08] executor.execute() takes snap, not last_price:** Signature is `execute(heat, balance, snap: MarketSnapshot)`. The trend gate and other decisions need full snapshot. Don't revert to passing just last_price.
- **[2026-04-09] VolatilityRegimeStrategy must return 0.0 for normal conditions:** Returning +0.5 when ATR is healthy caused a permanent LONG bias (+0.033 every single cycle). Context/conditions signals must return 0.0 when neutral — only non-zero at extremes.
- **[2026-04-09] Orderbook weight must be lower than EMA weight:** At w=2.0, a single orderbook snapshot at +0.94 fully cancels EMA=-0.52 and flips heat positive. Orderbook is 5-second microstructure noise — it should confirm trend, not override it. Keep orderbook w ≤ 1.0 when using 5m primary timeframe.
- **[2026-04-09] EMA alone can never reach min_edge threshold with wrong weights:** With EMA w=1.5 and total active w=7.5, even EMA=-1.0 only contributes -0.20 to raw signal (threshold was 0.28). Always verify that a single dominant signal can reach threshold when combined with 1-2 confirming signals.

## Decision Log

- **[2026-04-08] Wolf integration:** Chose `.wolf/tradelog.json` over a DB for trade storage — flat JSON is readable by Claude directly with Read tool, no query language needed. Session summaries are computed on-the-fly from the raw array.
- **[2026-04-08] Dual-wolf architecture:** Dev repo has `.wolf/` for code/dev memory. Running bot uses `deploy/.wolf/` for trade memory. Separation enforced via `WOLF_DIR` env var. Docker mounts `deploy/.wolf/` at `/app/.wolf/` inside container.
- **[2026-04-08] Bot launch:** Claude starts the bot via `scripts/start_bot.sh`. Direct mode sets `WOLF_DIR=deploy/.wolf` and uses repo venv. Docker mode uses `deploy/docker-compose.yml` which builds from repo root. Both always operate out of the `deploy/` directory.
- **[2026-04-08] Secrets isolation:** `deploy/config.yaml` (real API keys) is gitignored. Only `config.yaml.example` is committed. Docker mounts config read-only at `/app/config.yaml`.
- **[2026-04-08] Claude API as 7th signal (v4):** `ClaudeAnalystStrategy` runs Haiku every 90s in a background thread. Returns cached bias ±1.0, weighted 2.0 in heat index. Gracefully disables if no ANTHROPIC_API_KEY. Enabled via env var in docker-compose. This gives the bot AI regime awareness without blocking the 5s loop.
- **[2026-04-08] v4 entry filters:** min_edge raised 0.15→0.25 (fee drag fix), TP multiplier 1.5→1.0 (TP was rarely hit), 5m EMA21 trend gate (blocks counter-trend entries), 2-min cooldown after 2 consecutive losses (chop detection).
- **[2026-04-09] v5 timeframe upgrade:** Scalping 1m candles is mathematically broken. Typical 1m move ($5-20) < fee break-even ($50). Moved to 5m primary / 15m context. Break-even WR dropped from ~78% to ~44%. Architecture made timeframe-agnostic: `candles_primary` / `candles_context` in MarketSnapshot.
- **[2026-04-09] BitMEX symbol:** Use `BTC/USDT:USDT` (USDT-margined linear perp) NOT `XBTUSD` (inverse BTC-margined). PnL on inverse is denominated in BTC, inconsistent with OKX USDT approach. fetch_balance() on BitMEX updated to fetch USDT not XBt satoshis.
- **[2026-04-09] v6 executor improvements:** (1) Edge-fade requires 2 consecutive cycles below min_edge_to_hold before exiting. (2) Break-even trail: once price reaches 50% of TP distance, SL moves to entry+buffer. (3) EMA confirmation: require EMA signal directionally consistent for 2 cycles before entry. All thresholds config-driven.
- **[2026-04-09] v7 signal rebalancing:** ema_momentum w=2.0, orderbook w=0.8, volatility healthy=0.0, decay_alpha=0.72, min_edge=0.25. Root cause of near-zero trades in v6: orderbook noise at w=2.0 cancelled EMA trend, and volatility +0.5 permanent LONG bias corrupted direction calculation.
- **[2026-04-09] v8 CRITICAL FIX — HeatIndex dead-weight denominator:** claude_analyst (w=2.0, always disabled) and funding_rate (w=1.0, always 0.0 on testnet) inflated the denominator by 34%, suppressing heat by 43%. Signals that would fire at 0.25 were only reaching 0.17. Fix: HeatIndex.update() only accumulates weight for strategies returning non-zero scores. Architecturally correct — silent signals should not penalise active ones.
