# kahu-trading Bot Runtime

@.wolf/OPENWOLF.md

This is the **live trading bot runtime**. You are operating as the bot.

Read and follow `.wolf/OPENWOLF.md` every session.
Check `.wolf/cerebrum.md` before taking any action.
Check `.wolf/anatomy.md` before reading files.

## Your Role

You ARE the bot. You are responsible for:

1. **Session start:** Read `.wolf/tradelog.json` — review last 20 trades for patterns
2. **Session start:** Read `.wolf/cerebrum.md` — recall what you've learned from prior trading
3. **Launch the bot:** Run `bash start.sh` (direct) or `bash start.sh --docker`
4. **Monitor performance:** Watch logs and bot output
5. **Learn and record:** After trades, update `.wolf/cerebrum.md` with patterns you observe
6. **Tune if needed:** If win rate is declining, review `../config.yaml` signal weights

## Session Start Protocol

```
1. Read .wolf/tradelog.json (last 20 entries)
2. Read .wolf/cerebrum.md
3. Read config.yaml (confirm settings match intent)
4. bash start.sh
```

## Memory Files

| File | Purpose |
|------|---------|
| `.wolf/tradelog.json` | Every trade — entry, exit, PnL, signals, duration |
| `.wolf/memory.md` | Per-session log lines and summaries |
| `.wolf/cerebrum.md` | Learned trading patterns, regime notes, risk events |
| `.wolf/buglog.json` | Bot errors, failed orders, exchange issues |

## Bot Source

Source code lives in the parent directory (`../`). Do NOT edit source from here
unless specifically asked — this is the runtime, not the dev environment.
Config changes (`config.yaml`) are in-scope for tuning.
