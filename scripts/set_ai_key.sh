#!/usr/bin/env bash
# Save a free-tier AI provider key into .env WITHOUT showing it on screen.
# Usage: bash scripts/set_ai_key.sh groq
set -euo pipefail
cd "$(dirname "$0")/.."
preset="${1:-groq}"
case "$preset" in
  groq) NAME="groq"; URL="https://api.groq.com/openai/v1"; MODELS="llama-3.1-8b-instant" ;;
  *) echo "unknown preset: $preset (available: groq)"; exit 1 ;;
esac
printf 'Paste your %s API key (it stays hidden), then press Enter: ' "$preset"
read -rs KEY; echo
[ -n "$KEY" ] || { echo "Empty key - nothing saved."; exit 1; }
touch .env
grep -v '^AGI_NEXUS_AI_' .env > .env.tmp || true
{
  cat .env.tmp
  echo "AGI_NEXUS_AI_PROVIDER='$NAME'"
  echo "AGI_NEXUS_AI_BASE_URL='$URL'"
  echo "AGI_NEXUS_AI_MODELS='$MODELS'"
  echo "AGI_NEXUS_AI_PLAN='free'"
  echo "AGI_NEXUS_AI_FREE_TIER_CONFIRMED='YES'"
  echo "AGI_NEXUS_AI_API_KEY='$KEY'"
} > .env
rm -f .env.tmp
chmod 600 .env
echo "Saved to .env (key not shown). Next: .venv/bin/python scripts/ai_smoke.py"
