# anatomy.md

> Bot runtime file map. Claude reads this before touching any file.
> Root: deploy/ (this is Claude's working directory when operating the bot)
> Last updated: 2026-04-08

## deploy/  (project root when Claude opens this dir)

- `CLAUDE.md` — Bot operator instructions: session start protocol, role definition, memory file index
- `start.sh` — **Primary launch command.** Usage: `bash start.sh` | `bash start.sh --docker` | `bash start.sh --docker -d`
- `config.yaml` — GITIGNORED. Live API keys + all tunable parameters. Edit here to tune the bot.
- `config.yaml.example` — Committed template. No secrets.
- `docker-compose.yml` — Docker deployment. Mounts .wolf/ and config.yaml into container at /app/.

## deploy/.claude/

- `settings.json` — OpenWolf hooks: SessionStart, PreToolUse/Read, PostToolUse/Write, Stop
- `rules/openwolf.md` — OpenWolf + bot-specific rules (trading pattern learning, session protocol)

## deploy/.wolf/

- `tradelog.json` — GITIGNORED. All completed trades. JSON array. Primary learning source.
- `memory.md` — GITIGNORED. One-line log per trade + session summaries from hooks.
- `cerebrum.md` — Trading patterns, regime notes, exchange quirks, risk events. Read every session.
- `buglog.json` — GITIGNORED. Bot errors, failed orders, exchange issues.
- `identity.md` — Claude's role and constraints as bot operator.
- `config.json` — OpenWolf daemon config (anatomy scan, token audit, memory consolidation).
- `token-ledger.json` — GITIGNORED. Session token usage tracking.
- `OPENWOLF.md` — Full OpenWolf operating protocol.
- `anatomy.md` — This file.

## deploy/.wolf/hooks/

- `session-start.js` — Fires on SessionStart: initialises _session.json, appends memory.md header, checks cerebrum freshness
- `pre-read.js` — Fires before Read: checks anatomy.md, warns on repeated reads
- `post-read.js` — Fires after Read: records token count in session tracker
- `pre-write.js` — Fires before Write/Edit: records intent
- `post-write.js` — Fires after Write/Edit: auto-updates anatomy.md, appends memory.md, tracks edit counts, auto-detects bug patterns
- `stop.js` — Fires on Stop: writes session summary to token-ledger.json
- `shared.js` — Shared utilities (getWolfDir, readJSON, writeJSON, parseAnatomy, extractDescription, etc.)
- `package.json` — type: module (ESM hooks)
- `_session.json` — GITIGNORED. Per-session runtime state (read/write counts, edit counts).

## Bot source (read-only from here)

- `../main.py` — Bot entry point
- `../config.yaml` — Dev/testnet config (reference only — use deploy/config.yaml for live)
- `../bot/` — All source: exchanges, strategies, engine, wolf/trade_logger.py
