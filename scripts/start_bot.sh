#!/usr/bin/env bash
# Start the trading bot from the deploy/ directory.
#
# Usage:
#   scripts/start_bot.sh              # Run directly (requires venv)
#   scripts/start_bot.sh --docker     # Run in Docker container
#   scripts/start_bot.sh --docker --detach   # Docker, detached
#
# The bot's OpenWolf memory lives in deploy/.wolf/ — separate from the
# dev repo's .wolf/ — and persists across runs.

set -e

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEPLOY_DIR="$REPO_ROOT/deploy"

# Ensure deploy config exists
if [[ ! -f "$DEPLOY_DIR/config.yaml" ]]; then
    echo "ERROR: deploy/config.yaml not found."
    echo "  Copy deploy/config.yaml.example to deploy/config.yaml and fill in your API keys."
    exit 1
fi

cd "$DEPLOY_DIR"

if [[ "$1" == "--docker" ]]; then
    shift
    if [[ "$1" == "--detach" || "$1" == "-d" ]]; then
        docker-compose up -d --build
        echo ""
        echo "Bot running in Docker (detached)."
        echo "  Logs:    docker-compose -f deploy/docker-compose.yml logs -f"
        echo "  Stop:    docker-compose -f deploy/docker-compose.yml down"
        echo "  Memory:  deploy/.wolf/tradelog.json"
    else
        docker-compose up --build
    fi
else
    # Direct run — use the repo's venv if available
    if [[ -f "$REPO_ROOT/.venv/bin/python" ]]; then
        PYTHON="$REPO_ROOT/.venv/bin/python"
    else
        PYTHON="python3"
    fi

    echo "Starting bot (direct) from deploy/"
    echo "  Wolf dir: $DEPLOY_DIR/.wolf"
    echo "  Config:   $DEPLOY_DIR/config.yaml"
    echo ""

    WOLF_DIR="$DEPLOY_DIR/.wolf" \
        "$PYTHON" "$REPO_ROOT/main.py" --config "$DEPLOY_DIR/config.yaml"
fi
