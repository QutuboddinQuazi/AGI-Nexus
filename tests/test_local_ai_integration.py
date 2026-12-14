import unittest
import asyncio
from app.core.model_gateway import ModelGateway
from app.core.model_registry import ModelRegistry
from app.core.local_ai_manager import LocalAIManager
from app.providers.local_ai import LocalAIProvider


class FakeLocalProvider(LocalAIProvider):
    async def discover_models(self):
        self._models = ["fake-model", "fake-coder"]
        return self._models


class LocalAIIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.gateway = ModelGateway()
        self.registry = ModelRegistry()
        self.manager = LocalAIManager(self.gateway, self.registry)

    def test_attach_registers_gateway(self):
        p = LocalAIProvider("http://localhost:8080/v1", ["test-model"])
        result = self.manager.attach(p)
        self.assertTrue(result["registered"])
        self.assertIn("local-ai", self.gateway.list_providers())

    def test_attach_registers_models(self):
        p = LocalAIProvider("http://localhost:8080/v1", ["test-model"])
        self.manager.attach(p)
        self.assertIsNotNone(
            self.registry.get("local-ai", "test-model")
        )

    def test_status_before_attach(self):
        self.assertFalse(self.manager.status()["connected"])

    def test_status_after_attach(self):
        p = LocalAIProvider("http://localhost:8080/v1", ["test-model"])
        self.manager.attach(p)
        self.assertTrue(self.manager.status()["connected"])

    def test_discover_models(self):
        p = FakeLocalProvider("http://localhost:8080/v1")
        self.manager.attach(p)
        models = asyncio.run(self.manager.discover())
        self.assertEqual(models, ["fake-model", "fake-coder"])
        self.assertEqual(len(self.registry.list_models()), 2)

    def test_discover_without_provider_rejected(self):
        with self.assertRaises(RuntimeError):
            asyncio.run(self.manager.discover())


if __name__ == "__main__":
    unittest.main()
