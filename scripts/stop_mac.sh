#!/usr/bin/env bash
# Stop FinAlly and remove its container (macOS/Linux). The finally-data volume is kept.
set -euo pipefail

if ! docker info >/dev/null 2>&1; then
    echo "Docker is not running, so FinAlly is not running either."
    exit 0
fi

if docker container inspect finally >/dev/null 2>&1; then
    docker stop finally >/dev/null
    docker rm finally >/dev/null
    echo "FinAlly stopped. Your data is kept in the finally-data volume."
else
    echo "FinAlly is not running."
fi
