#!/usr/bin/env bash
# Reproducible setup for AGI Nexus (Termux or Linux). Safe to re-run.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --quiet -r requirements-dev.txt
[ -f .env ] || echo "Note: no .env yet. Copy .env.example to .env if you need AI keys (never commit .env)."
.venv/bin/python -m pytest -q
