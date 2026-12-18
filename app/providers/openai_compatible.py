import asyncio
import json
import os
import urllib.error
import urllib.request

from app.providers.base import BaseProvider


SYSTEM_TEXT_ONLY = (
    "You are the text-only reasoning step of a software pipeline. No tools, functions, browsing, search or code "
    "execution exist in this call, so never call or request a tool. Reply in plain text only, using the "
    "evidence in the prompt."
)
TOOL_CALL_400 = ("tool choice is none", "tool_use_failed")


class OpenAICompatibleProvider(BaseProvider):
    def __init__(self, name, base_url, api_key, models, timeout=60):
        self._name = name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._models = [m.strip() for m in models if m.strip()]
        self.timeout = timeout

        if not self.base_url or not self.api_key or not self._models:
            raise ValueError("Provider URL, API key and models are required")

    @property
    def name(self):
        return self._name

    def free_policy_allowed(self):
        return free_tier_policy_status()["enabled"]

    def models(self):
        return list(self._models)

    def capabilities(self):
        return ["general", "coding", "software_testing", "reasoning", "research", "analysis"]

    def _generate_sync(self, model, prompt):
        try:
            return self._generate_once(model, prompt)
        except RuntimeError as exc:
            # Some models (e.g. gpt-oss on Groq) try to call a tool that does not exist; the API answers HTTP 400.
            if not any(t in str(exc).lower() for t in TOOL_CALL_400):
                raise
            return self._generate_once(model, prompt + "\n\n(Reply with plain text only. Do not call any tool.)")

    def _generate_once(self, model, prompt):
        if model not in self._models:
            raise ValueError(f"Model not configured: {model}")

        endpoint = (
            self.base_url
            if self.base_url.endswith("/chat/completions")
            else self.base_url + "/chat/completions"
        )

        payload = json.dumps({
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM_TEXT_ONLY},
                {"role": "user", "content": prompt},
            ],
        }).encode("utf-8")

        request = urllib.request.Request(
            endpoint,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": "AGI-Nexus/1.0",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1000]
            raise RuntimeError(f"AI provider HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"AI provider connection failed: {exc}") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("AI provider returned invalid JSON") from exc

        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("AI provider response has no assistant content") from exc

        if isinstance(content, list):
            content = "\n".join(
                str(part.get("text", ""))
                for part in content if isinstance(part, dict)
            )

        return {
            "provider": self.name,
            "model": model,
            "response": content,
            "test_mode": False,
        }

    async def generate(self, model, prompt):
        return await asyncio.to_thread(self._generate_sync, model, prompt)


def free_tier_policy_status():
    plan = os.getenv("AGI_NEXUS_AI_PLAN", "").strip().lower()
    confirmed = os.getenv("AGI_NEXUS_AI_FREE_TIER_CONFIRMED", "").strip().upper()
    paid_allowed = os.getenv("AGI_NEXUS_AI_ALLOW_PAID", "").strip().lower()

    if paid_allowed in ("1", "true", "yes", "on"):
        return {"enabled": False, "reason": "Paid providers are blocked by AGI Nexus policy"}

    if plan != "free" or confirmed != "YES":
        return {
            "enabled": False,
            "reason": "Explicit Free Tier confirmation is required",
        }

    return {
        "enabled": True,
        "reason": "Free Tier declared by configuration; billing status is not independently verified",
    }


def provider_from_environment():
    policy = free_tier_policy_status()
    if not policy["enabled"]:
        return None

    name = os.getenv("AGI_NEXUS_AI_PROVIDER", "openai-compatible")
    base_url = os.getenv("AGI_NEXUS_AI_BASE_URL", "")
    api_key = os.getenv("AGI_NEXUS_AI_API_KEY", "")
    models = os.getenv("AGI_NEXUS_AI_MODELS", "")

    if not all((base_url, api_key, models)):
        return None

    return OpenAICompatibleProvider(
        name=name,
        base_url=base_url,
        api_key=api_key,
        models=models.split(","),
    )
