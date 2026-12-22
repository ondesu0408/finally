"""Health check endpoint."""

from fastapi import APIRouter


def create_health_router() -> APIRouter:
    """Create a router with GET /api/health."""
    router = APIRouter(prefix="/api/health", tags=["system"])

    @router.get("")
    async def health() -> dict:
        """Report that the app is up."""
        return {"status": "ok"}

    return router
