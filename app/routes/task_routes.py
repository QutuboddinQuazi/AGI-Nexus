from starlette.responses import JSONResponse
from starlette.routing import Route


def build_task_routes(engine):
    async def run(request):
        try:
            body = await request.json()
            return JSONResponse(await engine.run(body))
        except ValueError as exc:
            return JSONResponse({"success": False, "error": str(exc)}, status_code=400)
        except Exception as exc:
            return JSONResponse({"success": False, "error": str(exc)}, status_code=500)

    async def show(request):
        try:
            return JSONResponse(engine.load(request.path_params["task_id"]))
        except ValueError as exc:
            return JSONResponse({"success": False, "error": str(exc)}, status_code=400)
        except FileNotFoundError:
            return JSONResponse({"success": False, "error": "unknown task"}, status_code=404)

    return [
        Route("/tasks/run", run, methods=["POST"]),
        Route("/tasks/{task_id}", show, methods=["GET"]),
    ]
