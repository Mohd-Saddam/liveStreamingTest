"""
General API routes for health checks and server info.
"""
import logging
from fastapi import APIRouter
from app.config import get_settings
from app.websocket_manager import get_ws_manager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["general"])
settings = get_settings()


@router.get("/health")
async def health_check():
    """
    Health check endpoint for k8s probes.
    Returns basic server status.
    """
    return {
        "status": "healthy",
        "server_id": settings.server_id
    }


@router.get("/ready")
async def readiness_check():
    """
    Readiness check - verifies dependencies are connected.
    """
    try:
        ws_manager = await get_ws_manager()
        # if we got here, redis is connected
        return {
            "status": "ready",
            "server_id": settings.server_id,
            "local_connections": ws_manager.get_local_client_count()
        }
    except Exception as e:
        return {
            "status": "not_ready",
            "error": str(e)
        }


@router.get("/stats")
async def server_stats():
    """
    Get stats for this server instance.
    """
    ws_manager = await get_ws_manager()
    
    return {
        "server_id": settings.server_id,
        "local_connections": ws_manager.get_local_client_count(),
        "total_connections": await ws_manager.get_total_client_count()
    }
