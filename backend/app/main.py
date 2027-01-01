
import time

from fastapi import FastAPI, Request

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.logging import logger
from app.core.exception_handlers import (
    get_safe_route,
    register_exception_handlers,
)

app = FastAPI(
    title=settings.APP_NAME,
    description=settings.APP_DESCRIPTION,
    version=settings.APP_VERSION,
    debug=settings.DEBUG
)


# Register global exception handlers
register_exception_handlers(app)


# Register versioned API routes
app.include_router(api_router, prefix="/api/v1")


# Request logging middleware
@app.middleware("http")
async def log_requests(request: Request, call_next):

    start_time = time.perf_counter()

    response = await call_next(request)

    duration = time.perf_counter() - start_time

    logger.info(
        "%s %s | Status: %s | Duration: %.4f seconds",
        request.method,
        get_safe_route(request),
        response.status_code,
        duration,
    )

    return response

@app.get("/", tags=["Root"])
async def root():
    return {
        "message": f"Welcome to {settings.APP_NAME}",
        "status": "running",
        "version": settings.APP_VERSION
    }
