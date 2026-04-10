# anatomy.md

> Auto-maintained by OpenWolf. Last scanned: 2026-04-10T03:03:11.795Z
> Files: 36 tracked | Anatomy hits: 0 | Misses: 0

## ../../../.claude/projects/-home-kanderson-scm-kahu-claude-trading/memory/

- `feedback_style.md` (~376 tok)
- `MEMORY.md` — Memory Index (~127 tok)
- `project_architecture.md` — Data flow (~703 tok)
- `project_bot_state.md` — Current state (2026-04-09) (~566 tok)
- `project_signal_bugs.md` — Bug log — signal/heat architecture (~618 tok)
- `user_profile.md` (~174 tok)

## ./

- `.gitignore` — Git ignore rules (~140 tok)
- `main.py` — setup_logging, build_exchange, build_strategies, run_exchange_loop (~1793 tok)
- `requirements.txt` — Python dependencies (~30 tok)

## .claude/rules/

- `openwolf.md` — OpenWolf rules for Claude (~313 tok)

## bot/


## bot/data/

- `feed.py` — class: snapshot (~989 tok)

## bot/engine/

- `executor.py` — TradeExecutor: execute (~8649 tok)
- `heat_index.py` — class: update, reset (~1000 tok)
- `risk.py` — RiskManager: check, record_trade, is_halted, session_stats (~1166 tok)
- `sizer.py` — PositionSizer: leverage, position_size (~791 tok)

## bot/exchanges/

- `bitmex.py` — BitMEXExchange: fetch_ohlcv, fetch_orderbook, fetch_ticker, fetch_funding_rate + 6 more (~814 tok)
- `okx.py` — OKXExchange: fetch_ohlcv, fetch_orderbook, fetch_ticker, fetch_funding_rate + 6 more (~893 tok)

## bot/strategies/

- `claude_analyst.py` — ClaudeAnalystStrategy: score, stop, get_status (~2387 tok)
- `ema_momentum.py` — EMAMomentumStrategy: score (~530 tok)
- `funding_rate.py` — FundingRateStrategy: score (~434 tok)
- `orderbook_imbalance.py` — OrderBookImbalanceStrategy: score (~532 tok)
- `rsi_reversion.py` — RSIReversionStrategy: score (~609 tok)
- `volatility_regime.py` — VolatilityRegimeStrategy: score (~750 tok)
- `volume_delta.py` — VolumeDeltaStrategy: score (~376 tok)

## bot/wolf/


## deploy/

- `CLAUDE.md` — kahu-trading Bot Runtime (~392 tok)
- `config.yaml` — kahu-trading — MEDIUM-FREQUENCY TEST CONFIG v14 (~1784 tok)
- `docker-compose.yml` — Docker Compose services (~212 tok)
- `start.sh` — Bot launcher — run this from the deploy/ directory. (~446 tok)

## deploy/.claude/rules/

- `openwolf.md` (~248 tok)

## deploy/.wolf/

- `anatomy.md` — anatomy.md (~664 tok)
- `buglog.json` (~10 tok)
- `cerebrum.md` — Bot Cerebrum (~811 tok)
- `config.json` (~210 tok)
- `identity.md` — Identity (~128 tok)
- `token-ledger.json` (~128 tok)

## deploy/.wolf/test-runs/

- `findings.md` — Test Run Findings (~2609 tok)

## logs/


## scripts/

