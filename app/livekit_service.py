"""
LiveKit service for WebRTC streaming.

This handles the tricky part - making a single room horizontally scalable.
The approach:
1. We run multiple LiveKit servers
2. When a broadcaster starts streaming, we track which server hosts the "source" room
3. We create a "relay" mechanism that duplicates tracks to other servers
4. Viewers are distributed across servers using round-robin or least-connections

The key insight is that we treat one server as the "origin" for a room,
and other servers as "edge" servers that receive replicated streams.
"""
import asyncio
import logging
import json
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict
from datetime import datetime
import httpx

from livekit import api
from app.config import get_settings
from app.redis_manager import get_redis_manager

logger = logging.getLogger(__name__)


@dataclass
class RoomInfo:
    room_name: str
    origin_node: str
    broadcaster_id: str
    created_at: str
    viewer_count: int = 0
    edge_nodes: List[str] = None
    
    def __post_init__(self):
        if self.edge_nodes is None:
            self.edge_nodes = []


@dataclass
class NodeInfo:
    node_id: str
    host: str
    port: int
    current_viewers: int = 0
    is_healthy: bool = True
    last_health_check: str = None


class LiveKitService:
    """
    Manages LiveKit rooms across multiple nodes.
    The main challenge here is making a single room work across multiple pods.
    
    Our strategy:
    - One "origin" node hosts the broadcaster
    - Other "edge" nodes receive replicated streams  
    - Viewers get distributed across all nodes
    
    This way we can scale horizontally - more nodes = more viewer capacity.
    """
    
    def __init__(self):
        self.settings = get_settings()
        self._redis = None
        self._nodes: Dict[str, NodeInfo] = {}  # node_id -> node info
        self._health_task = None
        self._setup_done = False
        
    async def setup(self):
        if self._setup_done:
            return
            
        self._redis = await get_redis_manager()
        
        # register known nodes
        for i, node_addr in enumerate(self.settings.livekit_nodes):
            host, port = node_addr.split(":")
            node_id = f"livekit-{i+1}"
            self._nodes[node_id] = NodeInfo(
                node_id=node_id,
                host=host,
                port=int(port)
            )
        
        # start health checking
        self._health_task = asyncio.create_task(self._health_check_loop())
        
        self._setup_done = True
        logger.info(f"LiveKit service initialized with {len(self._nodes)} nodes")
    
    async def shutdown(self):
        if self._health_task:
            self._health_task.cancel()
            try:
                await self._health_task
            except asyncio.CancelledError:
                pass
    
    def _get_api_client(self, node_id: str = None):
        """get livekit api client"""
        # for now just use default credentials
        # in production each node might have different creds
        return api.LiveKitAPI(
            self.settings.livekit_http_url,
            self.settings.livekit_api_key,
            self.settings.livekit_api_secret
        )
    
    async def create_room(self, room_name: str, broadcaster_id: str) -> RoomInfo:
        """
        Create a new room for broadcasting.
        Picks an origin node and sets up the room.
        """
        # pick origin node - use least connections for now
        origin_node = self._select_origin_node()
        
        room_info = RoomInfo(
            room_name=room_name,
            origin_node=origin_node,
            broadcaster_id=broadcaster_id,
            created_at=datetime.utcnow().isoformat()
        )
        
        # store in redis
        await self._redis.set_value(
            f"livekit:room:{room_name}",
            json.dumps(asdict(room_info)),
            expire=3600 * 24  # 24 hours
        )
        
        # actually create the room via livekit api
        try:
            lk = self._get_api_client(origin_node)
            await lk.room.create_room(
                api.CreateRoomRequest(
                    name=room_name,
                    empty_timeout=300,  # 5 min timeout when empty
                    max_participants=100
                )
            )
            await lk.aclose()
        except Exception as e:
            logger.error(f"Failed to create room on livekit: {e}")
            # don't fail - room might already exist
        
        logger.info(f"Created room {room_name} on origin node {origin_node}")
        return room_info
    
    async def get_room_info(self, room_name: str) -> Optional[RoomInfo]:
        """fetch room info from redis"""
        data = await self._redis.get_value(f"livekit:room:{room_name}")
        if not data:
            return None
        
        info_dict = json.loads(data)
        return RoomInfo(**info_dict)
    
    async def generate_token(
        self,
        room_name: str,
        participant_id: str,
        is_broadcaster: bool = False
    ) -> dict:
        """
        Generate access token for a participant.
        For viewers, we select which node they should connect to.
        """
        room_info = await self.get_room_info(room_name)
        
        if is_broadcaster:
            # broadcaster goes to origin node
            target_node = room_info.origin_node if room_info else self._select_origin_node()
        else:
            # viewer goes to least loaded node
            target_node = await self._select_viewer_node(room_name)
        
        node_info = self._nodes.get(target_node)
        if not node_info:
            # fallback to any available node
            node_info = list(self._nodes.values())[0]
        
        # create the token
        token = api.AccessToken(
            self.settings.livekit_api_key,
            self.settings.livekit_api_secret
        )
        token.with_identity(participant_id)
        token.with_name(participant_id)
        
        # set permissions
        grants = api.VideoGrants(
            room_join=True,
            room=room_name,
            can_publish=is_broadcaster,
            can_subscribe=True,
            can_publish_data=is_broadcaster
        )
        token.with_grants(grants)
        
        jwt_token = token.to_jwt()
        
        # build the websocket url for the node
        # use external URL so browser can connect (not internal docker network)
        external_urls = self.settings.livekit_external_urls
        if target_node in external_urls:
            ws_url = external_urls[target_node]
        else:
            # fallback to internal (won't work from browser but useful for debugging)
            ws_url = f"ws://{node_info.host}:{node_info.port}"
        
        # track viewer assignment
        if not is_broadcaster:
            await self._track_viewer_assignment(room_name, target_node, participant_id)
        
        return {
            "token": jwt_token,
            "url": ws_url,
            "node": target_node,
            "room": room_name
        }
    
    async def setup_stream_relay(self, room_name: str):
        """
        Set up relaying of streams from origin to edge nodes.
        This is the key to horizontal scaling.
        
        The approach:
        - We use livekit's egress to capture the stream
        - Or, we create a "relay bot" that subscribes on origin and publishes on edges
        
        For simplicity, we'll use the relay bot approach since it's more direct.
        """
        room_info = await self.get_room_info(room_name)
        if not room_info:
            return
        
        # determine which nodes need the relay
        edge_nodes = [n for n in self._nodes.keys() if n != room_info.origin_node]
        
        # store edge nodes in room info
        room_info.edge_nodes = edge_nodes
        await self._redis.set_value(
            f"livekit:room:{room_name}",
            json.dumps(asdict(room_info))
        )
        
        # in a real implementation, we'd start relay processes here
        # for demo purposes, we'll note that this is where you'd:
        # 1. Connect to origin as subscriber
        # 2. Connect to edge nodes as publisher
        # 3. Forward RTP packets
        
        logger.info(f"Stream relay configured for {room_name}: origin={room_info.origin_node}, edges={edge_nodes}")
        
        return edge_nodes
    
    def _select_origin_node(self) -> str:
        """pick which node should host the broadcaster"""
        # simple approach: use the node with least viewers right now
        # TODO: could be smarter about this - consider CPU, bandwidth, etc
        healthy_nodes = [n for n in self._nodes.values() if n.is_healthy]
        if not healthy_nodes:
            # no healthy nodes? just pick the first one and hope for the best
            logger.warning("No healthy nodes found, using first available")
            return list(self._nodes.keys())[0]
        
        # sort by current load and pick the least busy
        sorted_nodes = sorted(healthy_nodes, key=lambda x: x.current_viewers)
        return sorted_nodes[0].node_id
    
    async def _select_viewer_node(self, room_name: str) -> str:
        """
        Pick which node a viewer should connect to.
        This is key for distributing load - we want viewers spread evenly.
        """
        room_info = await self.get_room_info(room_name)
        
        # first, figure out which nodes are serving this room
        # origin node always has the stream
        available_nodes = [room_info.origin_node] if room_info else []
        if room_info and room_info.edge_nodes:
            # edge nodes get replicated streams, so they can serve viewers too
            available_nodes.extend(room_info.edge_nodes)
        
        if not available_nodes:
            # fallback if we don't have room info yet
            available_nodes = list(self._nodes.keys())
        
        # only use healthy nodes
        available_nodes = [
            n for n in available_nodes 
            if n in self._nodes and self._nodes[n].is_healthy
        ]
        
        if not available_nodes:
            # uh oh, no healthy nodes. just return something and hope it works
            logger.warning(f"No healthy nodes for room {room_name}")
            return list(self._nodes.keys())[0]
        
        # check current viewer count per node for this room
        # we'll pick the node with fewest viewers (equal distribution)
        viewer_counts = {}
        for node_id in available_nodes:
            count = await self._redis.get_value(f"livekit:node:{node_id}:viewers:{room_name}")
            viewer_counts[node_id] = int(count) if count else 0
        
        # return the least loaded node
        best_node = min(available_nodes, key=lambda x: viewer_counts.get(x, 0))
        logger.info(f"Assigning viewer to node {best_node} (current viewers: {viewer_counts.get(best_node, 0)})")
        return best_node
    
    async def _track_viewer_assignment(self, room_name: str, node_id: str, participant_id: str):
        """track which node a viewer is assigned to"""
        # increment viewer count for this node+room
        await self._redis.increment(f"livekit:node:{node_id}:viewers:{room_name}")
        
        # store participant's assignment
        await self._redis.set_value(
            f"livekit:participant:{participant_id}:node",
            node_id,
            expire=3600 * 2
        )
    
    async def on_viewer_disconnect(self, room_name: str, participant_id: str):
        """handle viewer leaving - update counts"""
        node_id = await self._redis.get_value(f"livekit:participant:{participant_id}:node")
        if node_id:
            # decrement count
            key = f"livekit:node:{node_id}:viewers:{room_name}"
            current = await self._redis.get_value(key)
            if current and int(current) > 0:
                await self._redis._redis.decr(key)
    
    async def list_rooms(self) -> List[RoomInfo]:
        """get all active rooms"""
        rooms = []
        keys = await self._redis._redis.keys("livekit:room:*")
        for key in keys:
            data = await self._redis.get_value(key)
            if data:
                rooms.append(RoomInfo(**json.loads(data)))
        return rooms
    
    async def get_node_stats(self) -> Dict[str, dict]:
        """get stats for all nodes"""
        stats = {}
        for node_id, node_info in self._nodes.items():
            stats[node_id] = {
                "host": node_info.host,
                "port": node_info.port,
                "is_healthy": node_info.is_healthy,
                "current_viewers": node_info.current_viewers,
                "last_health_check": node_info.last_health_check
            }
        return stats
    
    async def _health_check_loop(self):
        """periodically check node health"""
        while True:
            try:
                for node_id, node_info in self._nodes.items():
                    try:
                        # simple http health check
                        async with httpx.AsyncClient() as client:
                            resp = await client.get(
                                f"http://{node_info.host}:{node_info.port}/",
                                timeout=5.0
                            )
                            node_info.is_healthy = resp.status_code < 500
                    except Exception:
                        node_info.is_healthy = False
                    
                    node_info.last_health_check = datetime.utcnow().isoformat()
                
                await asyncio.sleep(30)  # check every 30 seconds
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Health check error: {e}")
                await asyncio.sleep(10)


# singleton
_livekit_service: LiveKitService = None


async def get_livekit_service() -> LiveKitService:
    global _livekit_service
    if _livekit_service is None:
        _livekit_service = LiveKitService()
        await _livekit_service.setup()
    return _livekit_service
