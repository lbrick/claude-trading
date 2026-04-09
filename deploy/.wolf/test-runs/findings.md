# Test Run Findings
**Date:** 2026-04-08  
**Duration:** ~30 min per run | **Exchange:** OKX testnet | **Symbol:** BTC/USDT:USDT

---

## Run v1 — Baseline (config: 0.015 max_loss, 2-20x lev, 10s loop)

| Metric | Result |
|--------|--------|
| Trades | 1 in 110 min |
| Final balance | $1000.00 (no close) |
| Direction | 100% LONG |

**Problem:** SL/TP distances were $358/$537 — far too wide for scalping.  
`stop_dist = price * (0.015 / 3x) = $358`. BTC range was only ~$400 for the session.  
The single LONG position held the entire run without triggering anything.  
**Root cause:** `max_loss_per_trade = 0.015` is designed for swing trades, not scalps.

---

## Run v2 — Tighter stops (0.003 max_loss, 5-20x lev, 10s loop)

| Metric | Result |
|--------|--------|
| Trades | 18 in 30 min |
| Final balance | ~$984 (-1.6%) |
| Win rate | 4W / 14L (22%) |
| Direction | 100% LONG |
| Avg trade duration | ~60-180s |

**Improvements:** Stops now $20-70 range ✓. Multiple trades per session ✓.  
**Problems:**
1. **100% LONG** — Funding rate strategy was broken. OKX returns funding as `-0.00375`
   but code divided by `0.001` making it always output `±1.0`. Negative funding = +1.0 LONG bias, always.
2. **Fees not accounted for** — each trade costs ~0.07% round-trip but was untracked.
3. **Market orders** — entry at ask, not limit. Taker fee applies.
4. **Edge fade exit** helped — exits when heat drops below 0.08, avoiding overstay.
5. **Stop loss cascade** observed: several consecutive SLs in a row (-0.3% each) in a declining market.
   Bot should recognize choppy/declining regime and reduce frequency.

---

## Run v3 — Fixed (corrected funding, limit entries, fees, 5s loop)

| Metric | Result |
|--------|--------|
| Trades | 24 in 30 min |
| Final balance | $987.69 (-1.2%) |
| Win rate | 9W / 15L (38%) |
| Long/Short | 9 LONG / 15 SHORT |
| Avg trade duration | ~45-120s |
| Exit reasons | 21 edge_fade, 2 take_profit, 1 stop_loss |

**Improvements over v2:**
- ✓ Both LONG and SHORT trades now (funding bias fixed)
- ✓ Limit orders — enter at slight discount/premium to market
- ✓ Fees included in PnL (maker 0.02% entry, 0.02-0.05% exit)
- ✓ 5s cycles — ~12 checks/min, faster reaction
- ✓ Better direction split (more shorts in declining market)

**Remaining issues:**
1. **Fee drag is the dominant problem.** Most edge_fade exits land PnL between -0.06% and +0.06%,
   but fees are ~0.24-0.30% per round-trip at 6x lev. You need >0.04% price move just to break even.
   The bot is trading too frequently at low edge signals (0.15-0.20) where fee drag overwhelms moves.
2. **21/24 exits via edge_fade** — most positions never reach TP. Either TP is too wide or edge decays too fast.
3. **The 1 stop_loss hit cost -0.79%** — disproportionate loss vs typical +0.21% wins.

---

## Key Tuning Recommendations

### Priority 1 — Raise minimum edge to reduce fee drag
Current: `min_edge_to_trade: 0.15`. At this level fee drag exceeds typical price move.
Recommend: `0.25-0.30`. Only trade when conviction is real.

### Priority 2 — Tighten TP, widen edge_fade threshold
Most trades exit via edge_fade at tiny PnL. The TP is too wide relative to how long edge holds.
- Tighten TP: `take_profit_multiplier: 1.0` (TP = SL distance, not 1.5x)
- Or raise edge_fade hold threshold to 0.12 to exit earlier when in profit

### Priority 3 — Trend filter before entry
The bot enters LONG in a declining market because orderbook shows bid wall.
Add a 5m trend gate: only LONG if 5m close > 5m EMA21, only SHORT if below.

### Priority 4 — Regime detection for stop-cascade
When 3 consecutive losses occur, pause 1-2 minutes before next entry.
Indicates choppy/unfavorable conditions.

---

## Bugs Found & Fixed

| Bug | Fix |
|-----|-----|
| `orderbook_imbalance.py` — `ValueError: too many values to unpack` | OKX returns [price, size, count] — fixed to index access |
| `funding_rate.py` — always output ±1.0 (max bias) | Wrong divisor (0.001 vs 0.004). Fixed thresholds for OKX values |

---

## What Works Well
- Heat index decay (alpha=0.55) creates good signal momentum
- SL/TP levels now appropriate for scalping ($20-50 range on BTC)
- WolfTradeLogger correctly recording all test trades to tradelog.json
- Docker build/run stable — no crashes in any run
- Both directions (LONG/SHORT) trading correctly after funding fix

---

## Run v4 — Claude integration + v4 fixes (min_edge 0.25, tp_mult 1.0, trend gate, cooldown)

**Date:** 2026-04-08 | **Duration:** 25 min | **Model:** kahu-trading:v4

| Metric | Result |
|--------|--------|
| Trades | 3 |
| Final balance | $991.20 (-0.9%) |
| Win rate | 1W / 2L (33%) |
| Direction | 3 LONG / 0 SHORT |
| Exit reasons | 1 edge_fade, 1 take_profit, 1 stop_loss |

**v4 improvements confirmed:**
- ✓ First 18 minutes: 0 trades — correctly sat out choppy $90-range session. v3 would have churned ~12 trades.
- ✓ Take profit was actually hit (trade 2) — tighter 1.0x TP is more achievable
- ✓ No trend gate blocks fired (BTC was trending up, LONGs correctly allowed)
- ✓ ClaudeAnalystStrategy initialized correctly, disabled gracefully (no API key), shows as `claude=+0.00`

**Remaining issues:**
1. **SL asymmetry unchanged.** 1 SL (-$7.89) wiped 39× the TP gain (+$0.20). This is the core P&L problem.
   The TP is ~$31 away but fees are ~$4-5 at 7x lev. Need price to move $31 just to get ~$0.20 net.
2. **Trade clustering.** 3 trades fired in 5 minutes (11:15-11:20) as EMA flipped. No re-entry gap.
   Bot re-enters immediately after close. Needs minimum 60-90s between trades.
3. **No SHORT path tested.** BTC trended up during trade window — trend gate correctly blocked shorts,
   but we still haven't seen SHORT performance in a downtrend.

---

## Run v5 — Medium-frequency (5m/15m timeframes, 60s loop, 2:1 R:R)

**Date:** 2026-04-09 | **Started:** 19:50 | **Duration:** TBD | **Model:** kahu-trading:v5

### Architecture changes vs v4
- **Primary timeframe:** 5m (was 1m) — fee math: typical 5m move $50-150 >> break-even $50
- **Context timeframe:** 15m (was 5m) — better trend gate for 5m entries
- **Loop:** 60s (was 5s) — appropriate for 5m candle signals
- **max_loss_per_trade:** 0.008 (was 0.003) — wider stops for 5m moves
- **TP multiplier:** 2.0 (was 1.0) — 2:1 R:R, break-even WR ≈ 44% at 5x leverage
- **leverage max:** 10 (was 20) — lower leverage = fees are smaller fraction of trade
- **min_trade_gap:** 120s — hard 2-min gap after any close (v4 clustering fix)
- **Chop cooldown:** 3 losses → 5 min (was 2 → 2 min)
- **MarketSnapshot refactored:** `candles_primary` / `candles_context` (timeframe-agnostic)
- **BitMEX symbol:** corrected to `BTC/USDT:USDT` linear perp (was XBTUSD inverse)

### v5 fee math (why this works)
| Scenario | v4 (1m, 7x, $31 TP) | v5 (5m, 5x, $113 SL / $226 TP) |
|---|---|---|
| TP gross move | 0.044% × 7 = 0.31% | 0.32% × 5 = 1.6% |
| Fees (round trip) | 0.07% × 7 = 0.49% | 0.07% × 5 = 0.35% |
| TP net | **-0.18% (LOSING)** | **+1.25% (profitable)** |
| Break-even WR | 78% | **44%** |

### First 7 minutes (19:50-19:57)
- 7 cycles, 0 trades — correctly FLAT
- `ema_momentum=-0.56` (5m EMA stack bearish) holding heat low despite orderbook noise
- Signals much cleaner than v4 — 1m orderbook noise no longer generating false entries
- Bot waiting for EMA + orderbook + volume to all align before entering

**Expected behavior:** With 5m trend bearish, bot should only enter SHORT when all signals confirm downtrend. No counter-trend LONGs.

**Result:** 0 trades in 51 mins of ranging market. Correctly disciplined. Ended test to implement v6.

---

## Run v6 — Edge fade confirmation + break-even trail + EMA confirmation

**Date:** 2026-04-09 | **Started:** 02:39 | **Duration:** 4h 19min | **Model:** kahu-trading:v6

| Metric | Result |
|--------|--------|
| Trades | 1 |
| Final balance | $998.54 (-0.15%) |
| Win rate | 0W/1L |
| Exit reasons | 1 edge_fade |
| Direction | 1 LONG / 0 SHORT |

**v6 improvements confirmed:**
- ✓ EMA confirmation gate fired correctly — blocked 1 cycle then allowed entry
- ✓ 2-cycle edge-fade prevented premature exit on noise (held position extra cycle)
- ✓ Only 1 trade in 4h 19min — highly selective, sat out most ranging action

**Root causes of near-zero trades identified:**
1. **Orderbook weight too high (2.0):** Single +0.94 OB snapshot cancelled EMA=-0.52 and turned heat positive. OB is 5s microstructure — it overrode 5m trend repeatedly.
2. **VolatilityRegime permanent LONG bias:** Returned +0.5 every single cycle when healthy (all 535 cycles). Added constant +0.033 LONG bias to heat — corrupts direction.
3. **EMA can never reach threshold alone:** EMA w=1.5 / total w=7.5 = max EMA contribution -0.20. Threshold was 0.28. EMA + OB noise = never fires in bearish trend.

---

## Run v7 — Signal rebalancing (EMA dominant, OB reduced, volatility bias fixed)

**Date:** 2026-04-09 | **Started:** 07:04 | **Status:** RUNNING

### v7 changes
- `ema_momentum` weight: 1.5 → **2.0**
- `orderbook_imbalance` weight: 2.0 → **0.8**
- `VolatilityRegimeStrategy`: healthy returns **0.0** (was +0.5)
- `decay_alpha`: 0.65 → **0.72**
- `min_edge_to_trade`: 0.28 → **0.25**

### Signal math verification
With new weights (active total = 6.3):
- EMA=-0.55 alone → contributes -0.175 (vs 0.25 threshold — still needs confirmer)
- EMA=-0.55 + OB=-0.80 → contributes -0.175 + -0.102 = -0.277 → fires SHORT ✓
- OB=+0.94 noise alone can only add +0.120 → can't override strong EMA trend ✓

**Result:** 0 trades in 3h — discovered a deeper bug.

---

## Run v8 — HeatIndex active-weight normalisation fix

**Date:** 2026-04-09 | **Started:** 09:43 | **Status:** RUNNING

### Root cause found in v7
`claude_analyst` (w=2.0, disabled, always returns 0.0) and `funding_rate` (w=1.0, returns 0.0 on testnet) inflated the HeatIndex denominator by 34%. This suppressed all heat values by 43% — signals reaching raw=0.22 were registering as 0.15. With threshold at 0.25, trades could never fire.

### v8 fix
`HeatIndex.update()` now only accumulates weight for strategies returning non-zero scores. Silent strategies don't penalise the active ones. `min_edge_to_trade` reduced from 0.25 → 0.22 to reflect calibrated active-weight signals.

### Signal math after fix (EMA=0.65, RSI=-0.10, neutral OB/vol)
- Active weight: ~3.0 (just EMA + RSI)
- Raw signal: +0.40 → heat accumulates rapidly → fires LONG within a few cycles ✓
- Best case (OB+vol confirming): raw=+0.40 → fires comfortably ✓
