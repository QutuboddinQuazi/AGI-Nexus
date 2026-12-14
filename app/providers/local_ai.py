import asyncio
import json
import urllib.request
import urllib.error
from urllib.parse import urlparse
from app.providers.base import BaseProvider


class LocalAIProvider(BaseProvider):
    """OpenAI-compatible provider restricted to loopback addresses."""

    def __init__(self, base_url, models=None, timeout=60):
        parsed = urlparse(base_url)
        if parsed.scheme not in ("http", "https"):
            raise ValueError("Local AI URL must use HTTP or HTTPS")

        if parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("Only localhost addresses are permitted")

        if parsed.username or parsed.password:
            raise ValueError("Credentials in local URL are not permitted")

        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._models = list(models or [])

    @property
    def name(self):
        return "local-ai"

    def models(self):
        return list(self._models)

    def capabilities(self):
        return ["general", "coding", "reasoning", "analysis",
                "software_testing", "research"]

    def free_policy_allowed(self):
        return True

    def _request(self, path, payload=None):
        url = self.base_url + path
        data = None if payload is None else json.dumps(payload).encode()
        headers = {"Content-Type": "application/json"}
        request = urllib.request.Request(
            url, data=data, headers=headers,
            method="GET" if payload is None else "POST"
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read().decode())

    async def discover_models(self):
        result = await asyncio.to_thread(self._request, "/models")
        models = [
            item["id"] for item in result.get("data", [])
            if isinstance(item, dict) and item.get("id")
        ]
        self._models = models
        return models

    async def generate(self, model, prompt):
        if model not in self._models:
            raise ValueError("Model is not registered with Local AI Provider")

        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt cannot be empty")

        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False
        }

        result = await asyncio.to_thread(
            self._request, "/chat/completions", payload
        )

        choices = result.get("choices", [])
        if not choices:
            raise RuntimeError("Local AI returned no completion choices")

        return {
            "provider": self.name,
            "model": model,
            "response": choices[0].get("message", {}).get("content", ""),
            "test_mode": False,
            "local": True
        }
