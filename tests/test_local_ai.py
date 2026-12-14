import unittest
from app.providers.local_ai import LocalAIProvider
from app.providers.base import BaseProvider
from app.core.model_registry import ModelRegistry


class LocalAIProviderTests(unittest.TestCase):

    def test_localhost_allowed(self):
        p = LocalAIProvider("http://localhost:11434/v1", ["test"])
        self.assertTrue(p.free_policy_allowed())
        self.assertEqual(p.name, "local-ai")

    def test_loopback_allowed(self):
        p = LocalAIProvider("http://127.0.0.1:8080/v1")
        self.assertTrue(p.free_policy_allowed())

    def test_remote_host_rejected(self):
        with self.assertRaises(ValueError):
            LocalAIProvider("https://example.com/v1")

    def test_credentials_rejected(self):
        with self.assertRaises(ValueError):
            LocalAIProvider("http://user:pass@localhost:8080/v1")

    def test_non_http_rejected(self):
        with self.assertRaises(ValueError):
            LocalAIProvider("ftp://localhost/model")

    def test_model_allowlist(self):
        p = LocalAIProvider("http://localhost:8080/v1", ["model-a"])
        self.assertEqual(p.models(), ["model-a"])

    def test_registry(self):
        r = ModelRegistry()
        r.register("local-ai", "model-a", ["coding", "reasoning"])
        self.assertEqual(r.get("local-ai", "model-a")["model"], "model-a")
        self.assertEqual(len(r.find_by_capability("coding")), 1)

    def test_registry_remove(self):
        r = ModelRegistry()
        r.register("local-ai", "model-a")
        self.assertTrue(r.remove("local-ai", "model-a"))
        self.assertIsNone(r.get("local-ai", "model-a"))

    def test_registry_rejects_empty(self):
        r = ModelRegistry()
        with self.assertRaises(ValueError):
            r.register("", "model-a")

    def test_unapproved_provider_default_denied(self):
        class UnknownProvider(BaseProvider):
            @property
            def name(self):
                return "unknown"
            def models(self):
                return []
            async def generate(self, model, prompt):
                return {}
        self.assertFalse(UnknownProvider().free_policy_allowed())


if __name__ == "__main__":
    unittest.main()
