from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from app.core.config import settings
from app.core.logging_config import configure_logging
from app.core.errors import unhandled_exception

from app.core.model_gateway import ModelGateway
from app.core.model_router import ModelRouter
from app.providers.openai_compatible import provider_from_environment
from app.routes.market_routes import (
    market_health,
    market_universe,
    market_sectors,
    market_sector_analysis,
    market_collect,
)

gateway = ModelGateway()
model_router = ModelRouter()

# Register a real provider only when valid environment configuration exists.
real_provider = provider_from_environment()
if real_provider is not None:
    gateway.register_provider(real_provider)


async def home(request):
    return JSONResponse({
        "project": "AGI Nexus",
        "status": "online",
        "message": "AGI Nexus Backend is running!",
    })


async def health(request):
    return JSONResponse({
        "status": "healthy",
        "backend": "Starlette",
        "version": "Phase 1",
    })


async def ai_providers(request):
    _sync_model_registry()
    names = gateway.list_providers()
    real_names = [name for name in names if name != "mock"]
    return JSONResponse({
        "providers": names,
        "models": gateway.list_models(),
        "health": gateway.get_all_provider_health(),
        "registry_models": model_registry.list_models(),
        "real_provider_configured": bool(real_names),
        "mock_mode": "mock" in names,
        "provider_count": len(names),
    })


async def ai_generate(request):
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return JSONResponse(
                {"success": False, "error": "JSON object required"},
                status_code=400,
            )

        prompt = body.get("prompt")
        provider = body.get("provider")
        model = body.get("model")
        task = body.get("task")

        if not isinstance(prompt, str) or not prompt.strip():
            return JSONResponse(
                {"success": False, "error": "A non-empty prompt is required"},
                status_code=400,
            )

        _sync_model_registry()

        # Explicit provider/model selection.
        if provider is not None or model is not None:
            if not isinstance(provider, str) or not provider.strip():
                raise ValueError("A valid provider is required with model selection")
            if not isinstance(model, str) or not model.strip():
                raise ValueError("A valid model is required with provider selection")

            selected = gateway.providers.get(provider)
            if selected is None:
                raise ValueError(f"Provider not found: {provider}")
            if model not in selected.models():
                raise ValueError(f"Model is not available from provider: {provider}")

            if model_registry.get(provider, model) is None:
                model_registry.register(provider, model, selected.capabilities())

            result = await gateway.generate(provider, model, prompt)
            return JSONResponse({
                "success": True,
                "provider": provider,
                "model": model,
                "result": result,
                "selection": "explicit",
            })

        # Capability/task-based routing.
        if task is not None:
            if not isinstance(task, str) or not task.strip():
                raise ValueError("Task must be a non-empty string")

            decision = model_router.route(task, gateway)
            if decision.get("provider") is None:
                return JSONResponse({
                    "success": False,
                    "task": task,
                    "message": "No suitable provider available",
                    "routing": decision,
                }, status_code=503)

            routed = await gateway.generate_for_task(task, prompt, model_router)
            nested = routed.get("result", {})
            success = bool(nested.get("success"))
            return JSONResponse({
                "success": success,
                "task": task,
                "provider": nested.get("provider"),
                "model": nested.get("model"),
                "routing": routed.get("routing", decision),
                "result": nested,
            }, status_code=200 if success else 503)

        # General-purpose fallback routing.
        result = await gateway.generate_with_fallback(prompt)
        return JSONResponse(
            result,
            status_code=200 if result.get("success") else 503,
        )

    except ValueError as exc:
        return JSONResponse(
            {"success": False, "error": str(exc)}, status_code=400
        )
    except Exception as exc:
        return JSONResponse(
            {"success": False, "error": str(exc)}, status_code=502
        )


routes = [
    Route("/", home),
    Route("/health", health),
    Route("/ai/providers", ai_providers),
    Route("/ai/generate", ai_generate, methods=["POST"]),
    Route("/market/health", market_health),
    Route("/market/universe", market_universe),
    Route("/market/sectors", market_sectors),
    Route("/market/sectors/analysis", market_sector_analysis, methods=["POST"]),
    Route("/market/collect", market_collect, methods=["POST"]),
]

configure_logging(settings.log_level)
app = Starlette(
    debug=settings.debug,
    routes=routes,
    exception_handlers={Exception: unhandled_exception},
)


# AGI_NEXUS_LOCAL_AI_API_INTEGRATION
from app.core.model_registry import ModelRegistry
from app.core.local_ai_manager import LocalAIManager
from app.routes.ai_routes import build_ai_routes

model_registry = ModelRegistry()
local_ai_manager = LocalAIManager(gateway, model_registry)

# Optional explicit local provider configuration; no server contacted here.
import os as _agi_os
_local_url = _agi_os.environ.get("AGI_NEXUS_LOCAL_AI_BASE_URL")
_local_models = [
    x.strip() for x in
    _agi_os.environ.get("AGI_NEXUS_LOCAL_AI_MODELS", "").split(",")
    if x.strip()
]
if _local_url:
    from app.providers.local_ai import LocalAIProvider
    local_ai_manager.attach(LocalAIProvider(_local_url, _local_models))

app.routes.extend(build_ai_routes(local_ai_manager, model_registry))
from app.core.mcp_manager import MCPManager
from app.routes.mcp_routes import build_mcp_routes

mcp_manager = MCPManager()
app.routes.extend(build_mcp_routes(mcp_manager))


# AGI_NEXUS_PHASE2_AI_BRAIN
from app.core.ai_brain import AIBrain
from app.routes.brain_routes import build_brain_routes

ai_brain = AIBrain(gateway, model_router, mcp_manager)
app.routes.extend(build_brain_routes(ai_brain))

# AGI_NEXUS_PHASE3_TASK_ENGINE
from app.core.task_engine import TaskEngine
from app.routes.task_routes import build_task_routes

task_engine = TaskEngine(gateway, mcp_manager)
app.routes.extend(build_task_routes(task_engine))
# Keep the central model registry synchronized with every approved provider.
def _sync_model_registry():
    for provider_name, provider_obj in gateway.providers.items():
        for model_name in provider_obj.models():
            if model_registry.get(provider_name, model_name) is None:
                model_registry.register(
                    provider_name, model_name, provider_obj.capabilities()
                )

_sync_model_registry()


# AGI_NEXUS_VERSIONED_API_ALIASES
# Register backward-compatible v1 aliases after all core integrations.
_existing_paths = {route.path for route in app.routes}
_versioned_routes = []

for _route in tuple(app.routes):
    if (
        isinstance(_route, Route)
        and (_route.path == "/health" or _route.path.startswith("/ai/") or _route.path.startswith("/brain/"))
    ):
        _alias_path = "/api/v1" + _route.path
        if _alias_path not in _existing_paths:
            _versioned_routes.append(
                Route(
                    _alias_path,
                    _route.endpoint,
                    methods=sorted(_route.methods or {"GET"}),
                    name="api_v1_" + (_route.name or "route"),
                )
            )
            _existing_paths.add(_alias_path)

app.routes.extend(_versioned_routes)
