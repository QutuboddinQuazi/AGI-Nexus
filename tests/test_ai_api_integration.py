import asyncio
import json
import unittest

from starlette.requests import Request
import main
from app.core.model_gateway import ModelGateway
from app.core.model_router import ModelRouter
from app.core.model_registry import ModelRegistry
from app.providers.mock_provider import MockProvider


def make_request(payload):
    raw = json.dumps(payload).encode()
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.request", "body": b"", "more_body": False}
        sent = True
        return {"type": "http.request", "body": raw, "more_body": False}

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/ai/generate",
        "headers": [],
        "query_string": b"",
        "server": ("test", 80),
        "client": ("test", 1234),
        "scheme": "http",
    }
    return Request(scope, receive)


class AIGenerationAPITests(unittest.TestCase):
    def setUp(self):
        self.old = (main.gateway, main.model_router, main.model_registry)
        main.gateway = ModelGateway()
        main.model_router = ModelRouter()
        main.model_registry = ModelRegistry()
        provider = MockProvider()
        main.gateway.register_provider(provider)
        main.model_registry.register(
            provider.name, provider.models()[0], provider.capabilities()
        )

    def tearDown(self):
        main.gateway, main.model_router, main.model_registry = self.old

    def call(self, payload):
        response = asyncio.run(main.ai_generate(make_request(payload)))
        return response.status_code, json.loads(response.body.decode())

    def test_explicit_provider_and_model(self):
        status, data = self.call({
            "prompt": "hello", "provider": "mock", "model": "mock-test-model"
        })
        self.assertEqual(status, 200)
        self.assertTrue(data["success"])
        self.assertEqual(data["selection"], "explicit")

    def test_task_routing(self):
        status, data = self.call({"prompt": "write code", "task": "coding"})
        self.assertEqual(status, 200)
        self.assertTrue(data["success"])
        self.assertEqual(data["provider"], "mock")

    def test_empty_prompt_rejected(self):
        status, data = self.call({"prompt": " "})
        self.assertEqual(status, 400)
        self.assertFalse(data["success"])

    def test_provider_without_model_rejected(self):
        status, data = self.call({"prompt": "hello", "provider": "mock"})
        self.assertEqual(status, 400)

    def test_unknown_provider_rejected(self):
        status, data = self.call({
            "prompt": "hello", "provider": "unknown", "model": "x"
        })
        self.assertEqual(status, 400)

    def test_unknown_model_rejected(self):
        status, data = self.call({
            "prompt": "hello", "provider": "mock", "model": "unknown"
        })
        self.assertEqual(status, 400)

    def test_unsupported_task_returns_503(self):
        status, data = self.call({"prompt": "hello", "task": "unknown-task"})
        self.assertEqual(status, 503)
        self.assertFalse(data["success"])


if __name__ == "__main__":
    unittest.main()
