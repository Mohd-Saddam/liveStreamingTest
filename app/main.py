"""
Main FastAPI application.

This is a distributed websocket server that uses Redis for cross-pod communication.
Supports horizontal scaling via Kubernetes with multiple replicas.
"""
import logging
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app.config import get_settings
from app.redis_manager import get_redis_manager, close_redis_manager
from app.routes import websocket, streaming, health

# configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Handle startup and shutdown.
    Need to make sure redis is connected before we start accepting websocket connections,
    otherwise we'll have clients connected but no way to broadcast to other pods.
    """
    settings = get_settings()
    logger.info(f"Starting server {settings.server_id}...")
    
    # connect to redis - this is critical for cross-pod messaging
    try:
        await get_redis_manager()
        logger.info("Redis connected successfully")
    except Exception as e:
        logger.error(f"Failed to connect to Redis: {e}")
        # TODO: maybe we should crash here? but for now just log it
        # k8s will restart us anyway if redis is actually down
    
    yield  # app runs here
    
    # cleanup when shutting down
    logger.info(f"Shutting down server {settings.server_id}...")
    await close_redis_manager()


# create the app
app = FastAPI(
    title="Rwaj WebSocket/WebRTC Server",
    description="Distributed real-time communication server",
    version="1.0.0",
    lifespan=lifespan
)

# CORS - allow all for demo purposes
# in production you'd lock this down
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# include routes
app.include_router(health.router)
app.include_router(websocket.router)
app.include_router(streaming.router)

# serve static files if they exist
static_dir = os.path.join(os.path.dirname(__file__), "..", "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/")
async def root():
    """serve the demo frontend"""
    index_path = os.path.join(static_dir, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    
    settings = get_settings()
    return {
        "message": "Rwaj WebSocket Server",
        "server_id": settings.server_id,
        "docs": "/docs"
    }


if __name__ == "__main__":
    import uvicorn
    
    # get port from env or default to 8000
    port = int(os.getenv("PORT", 8000))
    
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=port,
        reload=True
    )
