import asyncio
import pytest
from app.core.ai_brain import AIBrain


class FakeGateway:
    def list_providers(self):
        return ["mock"]

    def get_all_provider_health(self):
        return {"mock": {"status": "healthy"}}

    async def generate_with_fallback(self, prompt):
        return {"success": True, "response": "ok"}

    async def generate_for_task(self, task, prompt, router):
        return {"success": True, "task": task, "response": "ok"}


class FakeRouter:
    def route(self, task, gateway):
        return {"task": task, "provider": "mock"}


class FakeMCP:
    def status(self):
        return {}

    async def call_tool(self, server, tool, arguments):
        return {"ok": True}


def make_brain():
    return AIBrain(FakeGateway(), FakeRouter(), FakeMCP())


def test_health_policy():
    result = make_brain().health()
    assert result["status"] == "healthy"
    assert result["execution_policy"]["explicit_approval_required"]


def test_plan_does_not_execute_tools():
    result = make_brain().plan({
        "task": "general",
        "prompt": "hello",
        "tool_calls": [{"server": "s", "tool": "t"}],
    })
    assert result["success"]
    assert result["tools_approved"] is False


def test_plan_rejects_more_than_five_tools():
    with pytest.raises(ValueError):
        make_brain().plan({
            "task": "general",
            "prompt": "hello",
            "tool_calls": [{}] * 6,
        })


def test_execute_general_prompt():
    result = asyncio.run(make_brain().execute({"prompt": "hello"}))
    assert result["success"]
    assert result["ai_result"]["response"] == "ok"


def test_execute_requires_approval(monkeypatch):
    monkeypatch.setenv("AGI_NEXUS_BRAIN_ALLOWED_TOOLS", "s:t")
    with pytest.raises(PermissionError):
        asyncio.run(make_brain().execute({
            "prompt": "hello",
            "tool_calls": [{
                "server": "s",
                "tool": "t",
                "arguments": {},
            }],
        }))


def test_execute_with_real_gateway_response_shape():
    from app.core.model_gateway import ModelGateway
    from app.core.model_router import ModelRouter

    class Provider:
        name = "integration-mock"

        def free_policy_allowed(self):
            return True

        def models(self):
            return ["mock-model"]

        def capabilities(self):
            return ["general"]

        async def generate(self, model, prompt):
            return {"success": True, "response": "gateway-ok"}

    gateway = ModelGateway()
    gateway.register_provider(Provider())
    brain = AIBrain(gateway, ModelRouter(), FakeMCP())

    result = asyncio.run(brain.execute({
        "task": "general",
        "prompt": "integration test"
    }))

    assert result["success"] is True
    assert result["ai_result"]["success"] is True
    assert result["ai_result"]["result"]["response"]["response"] == "gateway-ok"
