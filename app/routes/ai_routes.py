from starlette.responses import JSONResponse
from app.providers.local_ai import LocalAIProvider


def build_ai_routes(manager, registry):
    from starlette.routing import Route

    async def local_status(request):
        return JSONResponse(manager.status())

    async def model_list(request):
        return JSONResponse({"models": registry.list_models()})

    async def local_connect(request):
        try:
            data = await request.json()
            base_url = data.get("base_url", "http://127.0.0.1:11434/v1")
            models = data.get("models", [])
            if not isinstance(models, list) or not all(
                isinstance(x, str) and x.strip() for x in models
            ):
                return JSONResponse(
                    {"error": "models must be a list of non-empty strings"},
                    status_code=400
                )

            provider = LocalAIProvider(base_url, models)
            result = manager.attach(provider)
            return JSONResponse(result)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        except PermissionError as exc:
            return JSONResponse({"error": str(exc)}, status_code=403)
        except Exception as exc:
            return JSONResponse(
                {"error": str(exc)}, status_code=500
            )

    async def local_discover(request):
        try:
            models = await manager.discover()
            return JSONResponse({
                "provider": "local-ai",
                "models": models,
                "count": len(models)
            })
        except RuntimeError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=502)

    return [
        Route("/ai/local/status", local_status, methods=["GET"]),
        Route("/ai/models", model_list, methods=["GET"]),
        Route("/ai/local/connect", local_connect, methods=["POST"]),
        Route("/ai/local/discover", local_discover, methods=["POST"]),
    ]
