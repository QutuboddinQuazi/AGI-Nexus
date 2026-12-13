from app.providers.base import BaseProvider


class MockProvider(BaseProvider):

    @property
    def name(self):
        return "mock"

    def free_policy_allowed(self):
        return True

    def models(self):
        return ["mock-test-model"]

    def capabilities(self):
        return [
            "general",
            "coding",
            "software_testing",
            "reasoning",
            "research",
            "analysis"
        ]

    async def generate(self, model, prompt):
        return {
            "provider": self.name,
            "model": model,
            "response": f"Mock response received for: {prompt}",
            "test_mode": True
        }
