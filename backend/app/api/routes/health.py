from fastapi import APIRouter

router = APIRouter()


@router.get("/health", tags=["Health"])
async def health_check():
    """
    Check whether the DataFlow Intelligence API is running.
    """
    return {
        "status": "healthy",
        "application": "DataFlow Intelligence",
        "version": "0.1.0"
    }