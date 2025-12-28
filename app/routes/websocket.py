"""
WebSocket routes for real-time communication.
"""
import logging
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query
from app.websocket_manager import get_ws_manager
from app.config import get_settings

logger = logging.getLogger(__name__)
router = APIRouter()
settings = get_settings()


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    client_id: str = Query(default=None)
):
    """
    Main websocket endpoint.
    
    Clients can optionally provide their own client_id for reconnection purposes.
    
    Message format (JSON):
    - {"type": "join_room", "room": "room_name"}
    - {"type": "leave_room", "room": "room_name"}
    - {"type": "room_message", "room": "room_name", "content": "..."}
    - {"type": "broadcast", "content": "..."}
    - {"type": "ping"}
    """
    ws_manager = await get_ws_manager()
    client_id = await ws_manager.connect(websocket, client_id)
    
    try:
        while True:
            # wait for messages from client
            data = await websocket.receive_json()
            
            # process the message
            await ws_manager.handle_message(client_id, data)
            
    except WebSocketDisconnect:
        logger.info(f"Client {client_id} disconnected normally")
    except Exception as e:
        logger.error(f"WebSocket error for {client_id}: {e}")
    finally:
        await ws_manager.disconnect(client_id)


@router.websocket("/ws/{room}")
async def room_websocket_endpoint(
    websocket: WebSocket,
    room: str,
    client_id: str = Query(default=None)
):
    """
    Convenience endpoint that auto-joins a room on connect.
    """
    ws_manager = await get_ws_manager()
    client_id = await ws_manager.connect(websocket, client_id)
    
    # auto join the room
    await ws_manager.join_room(client_id, room)
    
    try:
        while True:
            data = await websocket.receive_json()
            
            # if it's a plain message, treat it as a room message
            if "type" not in data and "content" in data:
                data["type"] = "room_message"
                data["room"] = room
            
            await ws_manager.handle_message(client_id, data)
            
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"Room WS error for {client_id}: {e}")
    finally:
        await ws_manager.disconnect(client_id)
