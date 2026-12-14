"""Safe application-level exception handling."""
import logging
from starlette.responses import JSONResponse

logger = logging.getLogger("agi_nexus.errors")

async def unhandled_exception(request, exc):
    # Full exception details stay in local logs, not in public API responses.
    logger.error(
        "Unhandled request exception: %s %s",
        getattr(request, "method", "UNKNOWN"),
        getattr(request, "url", "UNKNOWN"),
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return JSONResponse(
        {"success": False, "error": "Internal server error"},
        status_code=500,
    )
