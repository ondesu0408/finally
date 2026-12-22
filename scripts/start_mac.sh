#!/usr/bin/env bash
# Start FinAlly in Docker (macOS/Linux). Restarts it if it is already running.
# Usage: start_mac.sh [--build] [--no-open]
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
URL="http://localhost:8000"
BUILD=false
OPEN=true

for arg in "$@"; do
    case "$arg" in
        --build) BUILD=true ;;
        --no-open) OPEN=false ;;
        *) echo "Usage: $0 [--build] [--no-open]" >&2; exit 2 ;;
    esac
done

if ! docker info >/dev/null 2>&1; then
    echo "Docker is not running. Start Docker Desktop and try again." >&2
    exit 1
fi

if [ ! -f .env ]; then
    echo "Missing .env. Create it with: cp .env.example .env" >&2
    echo "Then add your OPENROUTER_API_KEY and try again." >&2
    exit 1
fi

if [ "$BUILD" = true ] || ! docker image inspect finally >/dev/null 2>&1; then
    docker build -t finally .
fi

scripts/stop_mac.sh >/dev/null
docker run -d --name finally -v finally-data:/app/db -p 8000:8000 --env-file .env finally >/dev/null

echo "Waiting for FinAlly to start..."
for _ in $(seq 30); do
    if curl -fs --max-time 2 "$URL/api/health" >/dev/null 2>&1; then
        echo "FinAlly is running at $URL"
        if [ "$OPEN" = true ]; then
            if command -v open >/dev/null; then
                open "$URL"
            elif command -v xdg-open >/dev/null; then
                xdg-open "$URL"
            fi
        fi
        exit 0
    fi
    sleep 1
done

echo "FinAlly did not become healthy. Container logs:" >&2
docker logs --tail 50 finally >&2
exit 1
