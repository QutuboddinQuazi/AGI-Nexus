from app.providers.base import BaseProvider


class FailingProvider(BaseProvider):

    @property
    def name(self):
        return "failing"

    def models(self):
        return ["failing-test-model"]

    def capabilities(self):
        return [
            "coding",
            "software_testing"
        ]

    async def generate(self, model, prompt):
        raise RuntimeError("Simulated provider failure")
