"""
WebSocket connection manager.
Handles local connections for this server instance, and coordinates
with other servers via Redis pub/sub for the distributed aspect.
"""
import asyncio
import json
import logging
from typing import Dict, List, Set
from fastapi import WebSocket
from dataclasses import dataclass, field
from datetime import datetime
import uuid

from app.config import get_settings
from app.redis_manager import get_redis_manager

logger = logging.getLogger(__name__)

BROADCAST_CHANNEL = "ws:broadcast"
ROOM_PREFIX = "ws:room:"


@dataclass
class ConnectionInfo:
    websocket: WebSocket
    client_id: str
    rooms: Set[str] = field(default_factory=set)
    connected_at: datetime = field(default_factory=datetime.utcnow)


class WebSocketManager:
    """
    Handles websocket connections for this server instance.
    The tricky part is coordinating with other servers - that's where redis comes in.
    When someone sends a message here, we need to make sure it gets to clients
    connected to other server pods too.
    """
    
    def __init__(self):
        self.settings = get_settings()
        self.connections: Dict[str, ConnectionInfo] = {}  # client_id -> connection info
        self._redis = None
        self._setup_done = False
        
    async def setup(self):
        """initialize redis subscriptions"""
        if self._setup_done:
            return  # already done, don't set up twice
            
        self._redis = await get_redis_manager()
        
        # subscribe to broadcast channel
        await self._redis.subscribe(BROADCAST_CHANNEL, self._handle_broadcast)
        
        self._setup_done = True
        logger.info(f"WebSocket manager initialized on {self.settings.server_id}")
    
    async def connect(self, websocket: WebSocket, client_id: str = None) -> str:
        """accept new websocket connection"""
        await websocket.accept()
        
        if not client_id:
            client_id = str(uuid.uuid4())
        
        conn_info = ConnectionInfo(
            websocket=websocket,
            client_id=client_id
        )
        self.connections[client_id] = conn_info
        
        # track this connection in redis for monitoring
        await self._redis.add_to_set(
            f"server:{self.settings.server_id}:clients",
            client_id
        )
        
        logger.info(f"Client {client_id} connected to {self.settings.server_id}")
        
        # send welcome message with server info
        await self._send_to_client(client_id, {
            "type": "connected",
            "client_id": client_id,
            "server_id": self.settings.server_id
        })
        
        return client_id
    
    async def disconnect(self, client_id: str):
        """handle client disconnect"""
        if client_id not in self.connections:
            return
            
        conn_info = self.connections[client_id]
        
        # leave all rooms
        for room in list(conn_info.rooms):
            await self.leave_room(client_id, room)
        
        # cleanup redis tracking
        await self._redis.remove_from_set(
            f"server:{self.settings.server_id}:clients",
            client_id
        )
        
        del self.connections[client_id]
        logger.info(f"Client {client_id} disconnected from {self.settings.server_id}")
    
    async def join_room(self, client_id: str, room: str):
        """add client to a room"""
        if client_id not in self.connections:
            return
        
        conn_info = self.connections[client_id]
        conn_info.rooms.add(room)
        
        # subscribe to room channel if this is first client in room on this server
        room_channel = f"{ROOM_PREFIX}{room}"
        await self._redis.subscribe(room_channel, self._handle_room_message)
        
        # track room membership in redis
        await self._redis.add_to_set(f"room:{room}:members", client_id)
        
        logger.info(f"Client {client_id} joined room {room}")
        
        # notify room
        await self.broadcast_to_room(room, {
            "type": "user_joined",
            "client_id": client_id,
            "room": room
        })
    
    async def leave_room(self, client_id: str, room: str):
        """remove client from a room"""
        if client_id not in self.connections:
            return
            
        conn_info = self.connections[client_id]
        conn_info.rooms.discard(room)
        
        # update redis
        await self._redis.remove_from_set(f"room:{room}:members", client_id)
        
        logger.info(f"Client {client_id} left room {room}")
        
        # notify room
        await self.broadcast_to_room(room, {
            "type": "user_left",
            "client_id": client_id,
            "room": room
        })
    
    async def broadcast_to_room(self, room: str, message: dict):
        """
        broadcast message to all clients in a room, across all servers.
        publishes to redis so other pods can forward to their clients.
        """
        await self._redis.publish(f"{ROOM_PREFIX}{room}", {
            "room": room,
            "message": message
        })
    
    async def broadcast_all(self, message: dict):
        """broadcast to all connected clients across all servers"""
        await self._redis.publish(BROADCAST_CHANNEL, message)
    
    async def send_to_client(self, client_id: str, message: dict):
        """send message to specific client (only works if client on this server)"""
        await self._send_to_client(client_id, message)
    
    async def _send_to_client(self, client_id: str, message: dict):
        """internal method to send to local client"""
        if client_id not in self.connections:
            return False
            
        try:
            await self.connections[client_id].websocket.send_json(message)
            return True
        except Exception as e:
            logger.error(f"Error sending to client {client_id}: {e}")
            # connection probably dead, clean it up
            await self.disconnect(client_id)
            return False
    
    async def _handle_broadcast(self, data: dict):
        """callback for broadcast channel messages from redis"""
        # forward to all local clients
        message = data.get("data", {})
        tasks = []
        for client_id in list(self.connections.keys()):
            tasks.append(self._send_to_client(client_id, message))
        
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    
    async def _handle_room_message(self, data: dict):
        """callback for room channel messages from redis"""
        payload = data.get("data", {})
        room = payload.get("room")
        message = payload.get("message", {})
        
        if not room:
            return
        
        # find local clients in this room and send to them
        tasks = []
        for client_id, conn_info in list(self.connections.items()):
            if room in conn_info.rooms:
                tasks.append(self._send_to_client(client_id, message))
        
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    
    async def handle_message(self, client_id: str, data: dict):
        """
        process incoming message from a client.
        this is where we handle different message types.
        """
        msg_type = data.get("type")
        
        if msg_type == "join_room":
            room = data.get("room")
            if room:
                await self.join_room(client_id, room)
                
        elif msg_type == "leave_room":
            room = data.get("room")
            if room:
                await self.leave_room(client_id, room)
                
        elif msg_type == "room_message":
            room = data.get("room")
            content = data.get("content")
            if room and content:
                await self.broadcast_to_room(room, {
                    "type": "message",
                    "from": client_id,
                    "room": room,
                    "content": content,
                    "timestamp": datetime.utcnow().isoformat()
                })
                
        elif msg_type == "broadcast":
            content = data.get("content")
            if content:
                await self.broadcast_all({
                    "type": "broadcast",
                    "from": client_id,
                    "content": content,
                    "timestamp": datetime.utcnow().isoformat()
                })
        
        elif msg_type == "ping":
            await self._send_to_client(client_id, {"type": "pong"})
        
        else:
            logger.warning(f"Unknown message type: {msg_type}")
    
    def get_local_client_count(self) -> int:
        """how many clients connected to this server"""
        return len(self.connections)
    
    async def get_total_client_count(self) -> int:
        """total clients across all servers (from redis)"""
        # this is a bit rough but works for demo
        # in production you'd want a cleaner approach
        count = 0
        keys = await self._redis._redis.keys("server:*:clients")
        for key in keys:
            count += await self._redis._redis.scard(key)
        return count


# singleton
_ws_manager: WebSocketManager = None


async def get_ws_manager() -> WebSocketManager:
    global _ws_manager
    if _ws_manager is None:
        _ws_manager = WebSocketManager()
        await _ws_manager.setup()
    return _ws_manager
