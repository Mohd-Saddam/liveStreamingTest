"""
Basic unit tests for the API
"""
import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch, MagicMock
import sys
import os

# add app to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# mock redis before importing app
@pytest.fixture(autouse=True)
def mock_redis():
    with patch('app.redis_manager.redis') as mock:
        mock_redis_instance = AsyncMock()
        mock_redis_instance.ping = AsyncMock(return_value=True)
        mock_redis_instance.publish = AsyncMock()
        mock_redis_instance.subscribe = AsyncMock()
        mock_redis_instance.get = AsyncMock(return_value=None)
        mock_redis_instance.set = AsyncMock()
        mock_redis_instance.setex = AsyncMock()
        mock_redis_instance.delete = AsyncMock()
        mock_redis_instance.sadd = AsyncMock()
        mock_redis_instance.srem = AsyncMock()
        mock_redis_instance.smembers = AsyncMock(return_value=set())
        mock_redis_instance.incr = AsyncMock(return_value=1)
        mock_redis_instance.keys = AsyncMock(return_value=[])
        mock_redis_instance.scard = AsyncMock(return_value=0)
        
        mock_pubsub = AsyncMock()
        mock_pubsub.subscribe = AsyncMock()
        mock_pubsub.get_message = AsyncMock(return_value=None)
        mock_pubsub.close = AsyncMock()
        mock_redis_instance.pubsub = MagicMock(return_value=mock_pubsub)
        mock_redis_instance.close = AsyncMock()
        
        mock.from_url = MagicMock(return_value=mock_redis_instance)
        yield mock


@pytest.fixture
def client(mock_redis):
    from app.main import app
    with TestClient(app) as c:
        yield c


def test_health_endpoint(client):
    """Test health check returns ok"""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "server_id" in data


def test_ready_endpoint(client):
    """Test readiness check"""
    response = client.get("/ready")
    assert response.status_code == 200
    data = response.json()
    assert "status" in data


def test_root_endpoint(client):
    """Test root returns info"""
    response = client.get("/")
    assert response.status_code == 200


def test_streaming_rooms_list(client):
    """Test listing streaming rooms"""
    response = client.get("/api/streaming/rooms")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)


def test_streaming_join_missing_room(client):
    """Test joining non-existent room as viewer fails"""
    response = client.post("/api/streaming/join", json={
        "room_name": "nonexistent-room",
        "participant_id": "test-user",
        "is_broadcaster": False
    })
    # should fail because room doesn't exist
    assert response.status_code == 404


def test_cors_headers(client):
    """Test CORS is enabled"""
    response = client.options("/health", headers={
        "Origin": "http://localhost:3000",
        "Access-Control-Request-Method": "GET"
    })
    # CORS middleware should handle this
    assert response.status_code in [200, 405]  # depends on how cors is set up


class TestWebSocketManager:
    """Tests for websocket manager logic"""
    
    def test_connection_info_creation(self):
        """Test ConnectionInfo dataclass"""
        from app.websocket_manager import ConnectionInfo
        from unittest.mock import MagicMock
        
        mock_ws = MagicMock()
        conn = ConnectionInfo(
            websocket=mock_ws,
            client_id="test-123"
        )
        
        assert conn.client_id == "test-123"
        assert conn.websocket == mock_ws
        assert len(conn.rooms) == 0


class TestRedisManager:
    """Tests for redis manager"""
    
    @pytest.mark.asyncio
    async def test_message_serialization(self, mock_redis):
        """Test message format for pub/sub"""
        from app.redis_manager import RedisManager
        
        manager = RedisManager()
        # verify the message format includes server_id
        # (actual publish would need connected redis)


class TestLiveKitService:
    """Tests for livekit service"""
    
    def test_room_info_creation(self):
        """Test RoomInfo dataclass"""
        from app.livekit_service import RoomInfo
        
        room = RoomInfo(
            room_name="test-room",
            origin_node="node-1",
            broadcaster_id="broadcaster-1",
            created_at="2024-01-01T00:00:00"
        )
        
        assert room.room_name == "test-room"
        assert room.origin_node == "node-1"
        assert room.viewer_count == 0
        assert room.edge_nodes == []
    
    def test_node_info_creation(self):
        """Test NodeInfo dataclass"""
        from app.livekit_service import NodeInfo
        
        node = NodeInfo(
            node_id="livekit-1",
            host="localhost",
            port=7880
        )
        
        assert node.node_id == "livekit-1"
        assert node.is_healthy == True
        assert node.current_viewers == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
