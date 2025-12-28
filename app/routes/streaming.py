"""
REST API routes for LiveKit/WebRTC streaming.
"""
import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional, List

from app.livekit_service import get_livekit_service
from app.config import get_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/streaming", tags=["streaming"])
settings = get_settings()


class CreateRoomRequest(BaseModel):
    room_name: str
    broadcaster_id: str


class JoinRoomRequest(BaseModel):
    room_name: str
    participant_id: str
    is_broadcaster: bool = False


class RoomResponse(BaseModel):
    room_name: str
    origin_node: str
    broadcaster_id: str
    created_at: str
    viewer_count: int
    edge_nodes: List[str]


class TokenResponse(BaseModel):
    token: str
    url: str
    node: str
    room: str


@router.post("/rooms", response_model=RoomResponse)
async def create_room(request: CreateRoomRequest):
    """
    Create a new streaming room.
    
    This sets up a room on the origin LiveKit node.
    The broadcaster will connect to this room.
    """
    service = await get_livekit_service()
    
    # check if room already exists
    existing = await service.get_room_info(request.room_name)
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Room '{request.room_name}' already exists"
        )
    
    room_info = await service.create_room(
        room_name=request.room_name,
        broadcaster_id=request.broadcaster_id
    )
    
    # set up relaying to edge nodes
    await service.setup_stream_relay(request.room_name)
    
    return RoomResponse(
        room_name=room_info.room_name,
        origin_node=room_info.origin_node,
        broadcaster_id=room_info.broadcaster_id,
        created_at=room_info.created_at,
        viewer_count=room_info.viewer_count,
        edge_nodes=room_info.edge_nodes or []
    )


@router.get("/rooms", response_model=List[RoomResponse])
async def list_rooms():
    """
    Get all active streaming rooms.
    """
    service = await get_livekit_service()
    rooms = await service.list_rooms()
    
    return [
        RoomResponse(
            room_name=r.room_name,
            origin_node=r.origin_node,
            broadcaster_id=r.broadcaster_id,
            created_at=r.created_at,
            viewer_count=r.viewer_count,
            edge_nodes=r.edge_nodes or []
        )
        for r in rooms
    ]


@router.get("/rooms/{room_name}", response_model=RoomResponse)
async def get_room(room_name: str):
    """
    Get info about a specific room.
    """
    service = await get_livekit_service()
    room_info = await service.get_room_info(room_name)
    
    if not room_info:
        raise HTTPException(
            status_code=404,
            detail=f"Room '{room_name}' not found"
        )
    
    return RoomResponse(
        room_name=room_info.room_name,
        origin_node=room_info.origin_node,
        broadcaster_id=room_info.broadcaster_id,
        created_at=room_info.created_at,
        viewer_count=room_info.viewer_count,
        edge_nodes=room_info.edge_nodes or []
    )


@router.post("/join", response_model=TokenResponse)
async def join_room(request: JoinRoomRequest):
    """
    Get connection token for joining a room.
    
    For broadcasters:
    - Returns token and URL for the origin node
    
    For viewers:
    - Selects the least-loaded node (origin or edge)
    - Returns token and URL for that node
    - This distributes viewers across nodes for horizontal scaling
    """
    service = await get_livekit_service()
    
    # verify room exists (unless broadcaster is creating it)
    if not request.is_broadcaster:
        room_info = await service.get_room_info(request.room_name)
        if not room_info:
            raise HTTPException(
                status_code=404,
                detail=f"Room '{request.room_name}' not found"
            )
    
    token_data = await service.generate_token(
        room_name=request.room_name,
        participant_id=request.participant_id,
        is_broadcaster=request.is_broadcaster
    )
    
    return TokenResponse(**token_data)


@router.post("/rooms/{room_name}/leave")
async def leave_room(room_name: str, participant_id: str):
    """
    Notify that a viewer has left the room.
    This updates the viewer counts for load balancing.
    """
    service = await get_livekit_service()
    await service.on_viewer_disconnect(room_name, participant_id)
    return {"status": "ok"}


@router.get("/rooms/{room_name}/participants")
async def get_room_participants(room_name: str):
    """
    Get list of participants in a room from LiveKit.
    This queries LiveKit directly for the current state.
    """
    service = await get_livekit_service()
    
    try:
        from livekit import api
        lk = service._get_api_client()
        
        participants = await lk.room.list_participants(
            api.ListParticipantsRequest(room=room_name)
        )
        
        await lk.aclose()
        
        return {
            "room": room_name,
            "participants": [
                {
                    "identity": p.identity,
                    "name": p.name,
                    "is_publisher": len(p.tracks) > 0,
                    "joined_at": p.joined_at
                }
                for p in participants
            ],
            "count": len(participants)
        }
    except Exception as e:
        logger.error(f"Failed to get participants: {e}")
        return {"room": room_name, "participants": [], "count": 0}


@router.get("/nodes")
async def get_node_stats():
    """
    Get stats for all LiveKit nodes.
    Useful for monitoring the cluster.
    """
    service = await get_livekit_service()
    stats = await service.get_node_stats()
    return {"nodes": stats}
