#!/usr/bin/env bash
# Start the AGI Nexus API. Loads .env if present.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -f .env ]; then set -a; . ./.env; set +a; fi
exec .venv/bin/python -m uvicorn main:app --host "${AGI_NEXUS_HOST:-127.0.0.1}" --port "${AGI_NEXUS_PORT:-8000}"
