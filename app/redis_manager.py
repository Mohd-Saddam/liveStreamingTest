"""
Redis manager for handling pub/sub across multiple server pods.
This is the key piece that makes our websocket solution horizontally scalable.
When one server gets a message, it publishes to Redis, and all other servers
pick it up and forward to their connected clients.
"""
import asyncio
import json
import logging
from typing import Callable, Dict, Set
import redis.asyncio as redis
from app.config import get_settings

logger = logging.getLogger(__name__)


class RedisManager:
    def __init__(self):
        self.settings = get_settings()
        self._redis: redis.Redis = None
        self._pubsub: redis.client.PubSub = None
        self._subscribers: Dict[str, Set[Callable]] = {}  # channel -> callbacks
        self._listener_task = None
        self._running = False
        
    async def connect(self):
        """establish redis connection"""
        try:
            self._redis = redis.from_url(
                self.settings.redis_url,
                encoding="utf-8",
                decode_responses=True
            )
            # quick ping to make sure it's actually alive
            await self._redis.ping()
            logger.info(f"Connected to Redis at {self.settings.redis_url}")
            
            # set up pubsub - this is what lets us broadcast messages across pods
            self._pubsub = self._redis.pubsub()
            self._running = True
            
        except Exception as e:
            logger.error(f"Failed to connect to Redis: {e}")
            raise
    
    async def disconnect(self):
        """cleanup redis connections"""
        self._running = False
        if self._listener_task:
            self._listener_task.cancel()
            try:
                await self._listener_task
            except asyncio.CancelledError:
                pass
        
        if self._pubsub:
            await self._pubsub.close()
        if self._redis:
            await self._redis.close()
        logger.info("Redis disconnected")
    
    async def publish(self, channel: str, message: dict):
        """
        publish message to a channel. all servers subscribed will receive it.
        we add server_id so servers can ignore their own messages if needed.
        """
        msg_data = {
            "server_id": self.settings.server_id,
            "data": message
        }
        await self._redis.publish(channel, json.dumps(msg_data))
        logger.debug(f"Published to {channel}: {message}")
    
    async def subscribe(self, channel: str, callback: Callable):
        """subscribe to a channel with a callback function"""
        if channel not in self._subscribers:
            self._subscribers[channel] = set()
            await self._pubsub.subscribe(channel)
            logger.info(f"Subscribed to channel: {channel}")
        
        self._subscribers[channel].add(callback)
        
        # start listener if not already running
        if self._listener_task is None or self._listener_task.done():
            self._listener_task = asyncio.create_task(self._listen())
    
    async def unsubscribe(self, channel: str, callback: Callable):
        """remove a callback from a channel"""
        if channel in self._subscribers:
            self._subscribers[channel].discard(callback)
            if not self._subscribers[channel]:
                await self._pubsub.unsubscribe(channel)
                del self._subscribers[channel]
    
    async def _listen(self):
        """background task that listens for messages from redis"""
        try:
            while self._running:
                try:
                    message = await self._pubsub.get_message(
                        ignore_subscribe_messages=True,
                        timeout=1.0
                    )
                    if message and message["type"] == "message":
                        channel = message["channel"]
                        data = json.loads(message["data"])
                        
                        # notify all callbacks for this channel
                        if channel in self._subscribers:
                            for callback in self._subscribers[channel]:
                                try:
                                    await callback(data)
                                except Exception as e:
                                    logger.error(f"Callback error: {e}")
                                    
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    logger.error(f"Error in redis listener: {e}")
                    await asyncio.sleep(1)  # brief pause before retrying
                    
        except asyncio.CancelledError:
            logger.info("Redis listener stopped")
    
    # some helper methods for storing state in redis
    
    async def set_value(self, key: str, value: str, expire: int = None):
        """store a value in redis"""
        if expire:
            await self._redis.setex(key, expire, value)
        else:
            await self._redis.set(key, value)
    
    async def get_value(self, key: str) -> str:
        """retrieve a value from redis"""
        return await self._redis.get(key)
    
    async def delete_key(self, key: str):
        """remove a key"""
        await self._redis.delete(key)
    
    async def add_to_set(self, key: str, value: str):
        """add to a redis set (useful for tracking connected clients)"""
        await self._redis.sadd(key, value)
    
    async def remove_from_set(self, key: str, value: str):
        """remove from a redis set"""
        await self._redis.srem(key, value)
    
    async def get_set_members(self, key: str) -> set:
        """get all members of a set"""
        return await self._redis.smembers(key)
    
    async def increment(self, key: str) -> int:
        """atomic increment"""
        return await self._redis.incr(key)


# singleton instance
_redis_manager: RedisManager = None


async def get_redis_manager() -> RedisManager:
    global _redis_manager
    if _redis_manager is None:
        _redis_manager = RedisManager()
        await _redis_manager.connect()
    return _redis_manager


async def close_redis_manager():
    global _redis_manager
    if _redis_manager:
        await _redis_manager.disconnect()
        _redis_manager = None
