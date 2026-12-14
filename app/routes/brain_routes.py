from starlette.responses import JSONResponse
from starlette.routing import Route


def build_brain_routes(brain):

    async def health(request):
        return JSONResponse(brain.health())

    async def plan(request):
        try:
            body = await request.json()
            return JSONResponse(brain.plan(body))
        except ValueError as exc:
            return JSONResponse(
                {"success": False, "error": str(exc)}, status_code=400
            )
        except Exception as exc:
            return JSONResponse(
                {"success": False, "error": str(exc)}, status_code=500
            )

    async def execute(request):
        try:
            body = await request.json()
            result = await brain.execute(body)
            return JSONResponse(
                result, status_code=200 if result.get("success") else 503
            )
        except PermissionError as exc:
            return JSONResponse(
                {"success": False, "error": str(exc)}, status_code=403
            )
        except ValueError as exc:
            return JSONResponse(
                {"success": False, "error": str(exc)}, status_code=400
            )
        except Exception as exc:
            return JSONResponse(
                {"success": False, "error": str(exc)}, status_code=502
            )

    return [
        Route("/brain/health", health, methods=["GET"]),
        Route("/brain/plan", plan, methods=["POST"]),
        Route("/brain/execute", execute, methods=["POST"]),
    ]
