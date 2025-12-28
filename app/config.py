import os
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # app config
    app_name: str = "Rwaj WebSocket Server"
    debug: bool = True
    
    # server identity - each pod gets unique ID
    server_id: str = os.getenv("SERVER_ID", f"server-{os.getpid()}")
    
    # redis config for pub/sub across pods
    redis_host: str = "redis"
    redis_port: int = 6379
    redis_url: str = ""
    
    # livekit config
    livekit_api_key: str = "devkey"
    livekit_api_secret: str = "secret"
    livekit_url: str = "ws://localhost:7880"
    livekit_http_url: str = "http://localhost:7880"
    
    # how many livekit nodes we have (internal docker names)
    livekit_nodes: list = ["localhost:7880", "localhost:7880"]
    
    # external URLs for browser access (maps node_id to external ws url)
    # these are the ports exposed in docker-compose
    livekit_external_urls: dict = {
        "livekit-1": "ws://localhost:7880",
        "livekit-2": "ws://localhost:7880"
    }
    
    class Config:
        env_file = ".env"
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if not self.redis_url:
            self.redis_url = f"redis://{self.redis_host}:{self.redis_port}"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
