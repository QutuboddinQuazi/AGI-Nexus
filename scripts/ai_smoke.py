"""Real AI smoke test: sends one tiny prompt to the configured free-tier provider.
Never prints the API key."""
import asyncio
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def load_env(path):
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


async def main():
    load_env(ROOT / ".env")
    from app.core.model_gateway import ModelGateway
    from app.providers.openai_compatible import free_tier_policy_status, provider_from_environment

    secret = os.environ.get("AGI_NEXUS_AI_API_KEY", "")
    provider = provider_from_environment()
    if provider is None:
        print("NO PROVIDER:", free_tier_policy_status()["reason"])
        missing = [k for k in ("AGI_NEXUS_AI_BASE_URL", "AGI_NEXUS_AI_API_KEY", "AGI_NEXUS_AI_MODELS") if not os.environ.get(k)]
        print("missing settings:", missing or "none (check PLAN=free and FREE_TIER_CONFIRMED=YES)")
        return 1
    gateway = ModelGateway()
    gateway.register_provider(provider)
    model = provider.models()[0]
    started = time.time()
    try:
        result = await gateway.generate(provider.name, model, "Reply with exactly this sentence: OK from AGI Nexus.")
    except Exception as exc:  # report without leaking the key
        text = str(exc).replace(secret, "***") if secret else str(exc)
        print("AI CALL FAILED:", text[:400])
        return 2
    print("provider:", provider.name, "| model:", model, "| seconds:", round(time.time() - started, 2))
    print("response:", str(result.get("response", result))[:200])
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
