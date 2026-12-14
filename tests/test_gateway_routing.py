import unittest
from app.core.model_gateway import ModelGateway
from app.core.model_router import ModelRouter
from app.core.model_registry import ModelRegistry


class FakeProvider:
    def __init__(self, name, models, capabilities=None, fail=False):
        self.name = name
        self._models = models
        self._capabilities = capabilities or ["general", "coding"]
        self.fail = fail

    def free_policy_allowed(self):
        return True

    def models(self):
        return list(self._models)

    def capabilities(self):
        return list(self._capabilities)

    async def generate(self, model, prompt):
        if self.fail:
            raise RuntimeError("simulated provider failure")
        return {"model": model, "text": prompt}


class GatewayRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_router_selects_capable_provider(self):
        gateway = ModelGateway()
        gateway.register_provider(FakeProvider("alpha", ["a1"]))
        decision = ModelRouter().route("coding", gateway)
        self.assertEqual(decision["provider"], "alpha")

    async def test_router_selects_preferred_model(self):
        gateway = ModelGateway()
        gateway.register_provider(FakeProvider("alpha", ["a1", "a2"]))
        decision = ModelRouter().route(
            "coding", gateway, preferred_model="a2"
        )
        self.assertEqual(decision["model"], "a2")

    async def test_router_skips_unavailable_provider(self):
        gateway = ModelGateway()
        gateway.register_provider(FakeProvider("alpha", ["a1"]))
        gateway.health_monitor.record_failure("alpha", "1")
        gateway.health_monitor.record_failure("alpha", "2")
        gateway.health_monitor.record_failure("alpha", "3")
        gateway.register_provider(FakeProvider("beta", ["b1"]))
        decision = ModelRouter().route("coding", gateway)
        self.assertEqual(decision["provider"], "beta")

    async def test_fallback_uses_alternative_provider(self):
        gateway = ModelGateway()
        gateway.register_provider(
            FakeProvider("alpha", ["a1"], fail=True)
        )
        gateway.register_provider(FakeProvider("beta", ["b1"]))
        result = await gateway.generate_with_fallback(
            "hello", preferred_provider="alpha"
        )
        self.assertTrue(result["success"])
        self.assertEqual(result["provider"], "beta")
        self.assertTrue(result["fallback_used"])

    async def test_task_routing_honors_preferred_model(self):
        gateway = ModelGateway()
        gateway.register_provider(FakeProvider("alpha", ["a1", "a2"]))
        result = await gateway.generate_for_task(
            "coding", "hello", ModelRouter(), preferred_model="a2"
        )
        self.assertEqual(result["routing"]["model"], "a2")
        self.assertEqual(result["result"]["model"], "a2")

    async def test_registry_sync_and_stale_cleanup(self):
        gateway = ModelGateway()
        provider = FakeProvider("alpha", ["a1", "a2"])
        gateway.register_provider(provider)
        registry = ModelRegistry()
        registry.register("alpha", "old-model")
        registry.sync_gateway(gateway)
        models = {x["model"] for x in registry.list_models()}
        self.assertEqual(models, {"a1", "a2"})

    async def test_provider_recovery_probe(self):
        gateway = ModelGateway()
        gateway.register_provider(FakeProvider("alpha", ["a1"]))
        for _ in range(3):
            gateway.health_monitor.record_failure("alpha", "test")
        self.assertEqual(
            gateway.get_provider_health("alpha")["status"],
            "unavailable",
        )
        result = await gateway.probe_provider("alpha")
        self.assertTrue(result["success"])
        self.assertEqual(
            gateway.get_provider_health("alpha")["status"],
            "healthy",
        )


if __name__ == "__main__":
    unittest.main()
