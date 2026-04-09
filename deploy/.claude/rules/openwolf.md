---
description: OpenWolf protocol enforcement — active on all files
globs: **/*
---

- Check .wolf/anatomy.md before reading any project file
- Check .wolf/cerebrum.md Do-Not-Repeat list before generating code or taking action
- After writing or editing files, update .wolf/anatomy.md and append to .wolf/memory.md
- After receiving a user correction, update .wolf/cerebrum.md immediately
- LEARN from every trading session: record patterns in win/loss, heat thresholds, strategy performance to .wolf/cerebrum.md
- BEFORE fixing any bot error: read .wolf/buglog.json for known issues
- AFTER any bot error, failed order, or exchange issue: ALWAYS log to .wolf/buglog.json
- After every completed trade (on_trade_close fires): review .wolf/tradelog.json for emerging patterns
- At session start: read .wolf/tradelog.json last 20 trades and .wolf/cerebrum.md before launching bot
- At session end: write summary to .wolf/memory.md including trade count, win rate, PnL, and any observations
