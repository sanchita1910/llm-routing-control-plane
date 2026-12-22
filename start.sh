#!/bin/sh
set -eu
cd "$(dirname "$0")"
.venv/bin/python -m gateway.setup
docker compose --project-name llm-routing-control-plane up -d --wait
exec .venv/bin/python -m gateway.server
