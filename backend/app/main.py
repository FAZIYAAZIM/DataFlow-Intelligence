from fastapi import FastAPI
from app.api.routes.health import router as health_router


app = FastAPI(
    title="DataFlow Intelligence",
    description=(
        "Real-Time Data Intelligence Platform "
        "with an AI Workflow Automation Engine."
    ),
    version="0.1.0"
)


# Register API routes
app.include_router(health_router)


@app.get("/", tags=["Root"])
async def root():
    return {
        "message": "Welcome to DataFlow Intelligence",
        "status": "running"
    }