#!/usr/bin/env bash
# Bot launcher — run this from the deploy/ directory.
# Claude uses this as the canonical start command.
#
# Usage (from deploy/):
#   bash start.sh              # direct run using repo venv
#   bash start.sh --docker     # docker-compose up (foreground)
#   bash start.sh --docker -d  # docker-compose up (detached)
#   bash start.sh --logs       # tail docker logs

set -e

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$DEPLOY_DIR/.." && pwd)"

if [[ ! -f "$DEPLOY_DIR/config.yaml" ]]; then
    echo "ERROR: config.yaml not found in deploy/"
    echo "  cp deploy/config.yaml.example deploy/config.yaml"
    echo "  Then fill in your API keys."
    exit 1
fi

case "$1" in
  --docker)
    shift
    if [[ "$1" == "-d" || "$1" == "--detach" ]]; then
        docker-compose up -d --build
        echo "Bot running in Docker (detached)."
        echo "  Logs:  bash start.sh --logs"
        echo "  Stop:  docker-compose down"
    else
        docker-compose up --build
    fi
    ;;
  --logs)
    docker-compose logs -f
    ;;
  --stop)
    docker-compose down
    ;;
  --status)
    docker-compose ps
    ;;
  *)
    # Direct run — bot process runs in this terminal
    if [[ -f "$REPO_ROOT/.venv/bin/python" ]]; then
        PYTHON="$REPO_ROOT/.venv/bin/python"
    else
        PYTHON="python3"
    fi

    echo "Starting kahu-trading-bot (direct)"
    echo "  Wolf memory : $DEPLOY_DIR/.wolf/"
    echo "  Config      : $DEPLOY_DIR/config.yaml"
    echo "  Python      : $PYTHON"
    echo ""

    WOLF_DIR="$DEPLOY_DIR/.wolf" \
        "$PYTHON" "$REPO_ROOT/main.py" --config "$DEPLOY_DIR/config.yaml"
    ;;
esac
