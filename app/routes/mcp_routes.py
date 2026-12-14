from starlette.responses import JSONResponse
from starlette.routing import Route


def build_mcp_routes(manager):
    async def status(request):
        return JSONResponse(manager.status())

    async def register(request):
        try:
            body = await request.json()
            result = manager.register(
                body.get("name"),
                body.get("command"),
                body.get("enabled", True),
            )
            return JSONResponse({"success": True, "connector": result}, 201)
        except PermissionError as error:
            return JSONResponse({"success": False, "error": str(error)}, 403)
        except (ValueError, TypeError) as error:
            return JSONResponse({"success": False, "error": str(error)}, 400)
        except Exception as error:
            return JSONResponse({"success": False, "error": str(error)}, 500)

    async def connect(request):
        try:
            body = await request.json()
            name = body.get("name")
            result = await manager.connect(name)
            return JSONResponse({"success": True, "result": result})
        except PermissionError as error:
            return JSONResponse({"success": False, "error": str(error)}, 403)
        except ValueError as error:
            return JSONResponse({"success": False, "error": str(error)}, 404)
        except Exception as error:
            return JSONResponse({"success": False, "error": str(error)}, 502)

    async def tools_list(request):
        try:
            body = await request.json()
            result = await manager.list_tools(body.get("name"))
            return JSONResponse({"success": True, "tools": result})
        except Exception as error:
            return JSONResponse({"success": False, "error": str(error)}, 502)

    async def tools_call(request):
        try:
            body = await request.json()
            result = await manager.call_tool(
                body.get("name"),
                body.get("tool"),
                body.get("arguments", {}),
            )
            return JSONResponse({"success": True, "result": result})
        except PermissionError as error:
            return JSONResponse({"success": False, "error": str(error)}, 403)
        except ValueError as error:
            return JSONResponse({"success": False, "error": str(error)}, 400)
        except Exception as error:
            return JSONResponse({"success": False, "error": str(error)}, 502)

    async def disconnect(request):
        try:
            body = await request.json()
            result = await manager.disconnect(body.get("name"))
            return JSONResponse({"success": True, "result": result})
        except Exception as error:
            return JSONResponse({"success": False, "error": str(error)}, 500)

    async def remove(request):
        name = request.path_params["name"]
        try:
            removed = await manager.remove(name)
            return JSONResponse({"success": True, "removed": removed})
        except Exception as error:
            return JSONResponse({"success": False, "error": str(error)}, 500)

    return [
        Route("/mcp/status", status, methods=["GET"]),
        Route("/mcp/connectors/register", register, methods=["POST"]),
        Route("/mcp/connectors/connect", connect, methods=["POST"]),
        Route("/mcp/tools/list", tools_list, methods=["POST"]),
        Route("/mcp/tools/call", tools_call, methods=["POST"]),
        Route("/mcp/connectors/disconnect", disconnect, methods=["POST"]),
        Route("/mcp/connectors/{name:str}", remove, methods=["DELETE"]),
    ]
