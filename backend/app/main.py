
from fastapi import FastAPI, Request
import time

from app.api.routes.health import router as health_router
from app.core.config import settings
from app.core.logging import logger


app = FastAPI(
    title=settings.APP_NAME,
    description=settings.APP_DESCRIPTION,
    version=settings.APP_VERSION,
    debug=settings.DEBUG
)


# Register API routes
app.include_router(health_router)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """
    Log incoming HTTP requests and their processing time.
    """

    start_time = time.perf_counter()

    response = await call_next(request)

    duration = time.perf_counter() - start_time

    logger.info(
        "%s %s | Status: %s | Duration: %.4f seconds",
        request.method,
        request.url.path,
        response.status_code,
        duration
    )

    return response


@app.get("/", tags=["Root"])
async def root():
    return {
        "message": f"Welcome to {settings.APP_NAME}",
        "status": "running",
        "version": settings.APP_VERSION
    }
