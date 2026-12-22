#!/bin/sh
set -eu
cd "$(dirname "$0")"
.venv/bin/python -m gateway.setup
docker compose --project-name nexusai-cafe-day up -d --wait
exec .venv/bin/python -m gateway.server
