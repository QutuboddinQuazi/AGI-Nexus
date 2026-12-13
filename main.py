from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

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
    return JSONResponse({
        "providers": gateway.list_providers(),
        "models": gateway.list_models(),
        "health": gateway.get_all_provider_health(),
        "real_provider_connected": bool(gateway.list_providers()),
    })


async def ai_generate(request):
    try:
        body = await request.json()
        prompt = body.get("prompt")
        provider = body.get("provider")
        model = body.get("model")
        task = body.get("task")

        if not isinstance(prompt, str) or not prompt.strip():
            return JSONResponse(
                {"success": False, "error": "A non-empty prompt is required"},
                status_code=400,
            )

        if provider and model:
            result = await gateway.generate(provider, model, prompt)
            return JSONResponse({"success": True, "result": result})

        if task:
            result = await gateway.generate_for_task(task, prompt, model_router)
        else:
            result = await gateway.generate_with_fallback(prompt)

        return JSONResponse(result, status_code=200 if result.get("success") else 503)

    except ValueError as exc:
        return JSONResponse({"success": False, "error": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"success": False, "error": str(exc)}, status_code=502)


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

app = Starlette(debug=True, routes=routes)
