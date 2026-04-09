# BTC Scalping Bot

An autonomous BTC scalping bot that runs on BitMEX, OKX, or both simultaneously. Uses a multi-strategy signal system modelled on card counting — the more signals that align, the higher the leverage applied.

---

## How It Works

### The Heat Index (The Count)

Inspired by card counting in blackjack. Six strategies each produce a signal score from `-1.0` (strong short) to `+1.0` (strong long). These are weighted and combined into a **running heat index** with exponential decay — so the "count" has memory and doesn't whipsaw on a single neutral bar.

```
heat = (0.70 * previous_heat) + (0.30 * current_weighted_signal)
```

When the heat index edge is strong enough (`>= 0.25`), a trade opens. The hotter the count, the higher the leverage — from **2x** (cold) up to **20x** (very hot).

```
leverage = 2 + (edge^1.5 * 18)
```

### Strategies (run every 15 seconds)

| Strategy | Signal | Weight |
|---|---|---|
| EMA Momentum | EMA 8/21/55 crossover + 5m context | 1.5 |
| RSI Reversion | Overbought/oversold + divergence | 1.0 |
| Order Book Imbalance | Bid vs ask liquidity near mid price | 2.0 |
| Volume Delta | Aggressive buyer/seller detection | 1.5 |
| Volatility Regime | Is this a scalp-friendly environment | 0.5 |
| Funding Rate | Perpetual crowd positioning bias | 1.0 |

### Risk Management

- **Daily drawdown kill switch**: If balance drops 10% from the day's opening balance, trading stops for the rest of the day.
- **Per-trade stop loss**: 1.5% of account (regardless of leverage — size is adjusted so max loss stays fixed).
- **Take profit**: 1.5x the stop distance.
- **Signal flip exit**: If the heat index reverses direction, the position is closed immediately (market order), then SL/TP orders are cancelled.

---

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure

Copy and edit `config.yaml`:

```yaml
mode: "okx"        # "bitmex", "okx", or "both"
testnet: true      # ALWAYS start on testnet

exchanges:
  okx:
    api_key: "YOUR_KEY"
    api_secret: "YOUR_SECRET"
    passphrase: "YOUR_PASSPHRASE"
  bitmex:
    api_key: "YOUR_KEY"
    api_secret: "YOUR_SECRET"
```

### 3. Get testnet API keys

- **OKX Testnet**: [www.okx.com/demo-trading](https://www.okx.com/demo-trading) — create demo account, generate API keys in demo mode
- **BitMEX Testnet**: [testnet.bitmex.com](https://testnet.bitmex.com) — register, generate API keys

### 4. Run

```bash
python main.py
# or specify a config file:
python main.py --config config.yaml
```

---

## Project Structure

```
main.py                         # Entry point and orchestrator
config.yaml                     # All configuration
requirements.txt

bot/
  config.py                     # Config loader
  data/
    feed.py                     # MarketFeed → MarketSnapshot (OHLCV, orderbook, etc.)
  exchanges/
    base.py                     # BaseExchange abstract interface
    bitmex.py                   # BitMEX adapter (ccxt)
    okx.py                      # OKX adapter (ccxt)
  strategies/
    base.py                     # BaseStrategy ABC (returns float in [-1, +1])
    ema_momentum.py
    rsi_reversion.py
    orderbook_imbalance.py
    volume_delta.py
    volatility_regime.py
    funding_rate.py
  engine/
    heat_index.py               # Signal aggregator with decay — "the count"
    sizer.py                    # Leverage + position size calculator
    risk.py                     # Daily drawdown kill switch
    executor.py                 # Trade entry/exit lifecycle

logs/                           # Daily rotating log files
```

---

## Tuning

All key parameters are in `config.yaml`:

| Parameter | Default | Effect |
|---|---|---|
| `heat_index.decay_alpha` | 0.70 | How long the count persists. Higher = more memory. |
| `heat_index.min_edge_to_trade` | 0.25 | Minimum edge before entering a trade. |
| `leverage.min` / `leverage.max` | 2 / 20 | Leverage bounds. |
| `risk.daily_drawdown_limit` | 0.10 | 10% daily loss = bot stops. |
| `risk.max_loss_per_trade` | 0.015 | Max 1.5% account risk per trade. |
| `risk.take_profit_multiplier` | 1.5 | TP = 1.5x the SL distance. |
| `loop.interval_seconds` | 15 | How often the main loop runs. |
| `heat_index.signal_weights` | see config | Per-strategy weighting. |

---

## Logs

Logs are written to `logs/bot_YYYY-MM-DD.log` at DEBUG level. Console shows INFO level.

Key log lines to watch:
- `Heat=+0.612 | Edge=0.612 | Dir=LONG` — current heat state each cycle
- `OPENED LONG | size=0.012 | lev=14x | price=82450.0` — trade opened
- `KILL SWITCH: Daily drawdown 10.2% exceeded` — bot halted for the day
