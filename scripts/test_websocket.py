
"""
WebSocket client test script.
Tests that messages are properly distributed across multiple server pods.
"""
import asyncio
import websockets
import json
import sys
from datetime import datetime


async def run_client(url: str, client_name: str, room: str, send_messages: bool = False):
    """Connect to websocket server and join a room"""
    print(f"[{client_name}] Connecting to {url}...")
    
    try:
        async with websockets.connect(url) as ws:
            # wait for connected message
            msg = await ws.recv()
            data = json.loads(msg)
            print(f"[{client_name}] Connected: server={data.get('server_id')}, client_id={data.get('client_id')[:8]}")
            
            # join room
            await ws.send(json.dumps({
                "type": "join_room",
                "room": room
            }))
            
            # if we're the sender, send some messages
            if send_messages:
                await asyncio.sleep(1)
                for i in range(3):
                    message = f"Hello from {client_name} - message {i+1}"
                    await ws.send(json.dumps({
                        "type": "room_message",
                        "room": room,
                        "content": message
                    }))
                    print(f"[{client_name}] Sent: {message}")
                    await asyncio.sleep(1)
            
            # listen for messages
            timeout = 10 if send_messages else 15
            try:
                while True:
                    msg = await asyncio.wait_for(ws.recv(), timeout=timeout)
                    data = json.loads(msg)
                    
                    if data.get("type") == "message":
                        print(f"[{client_name}] Received: {data.get('content')} from {data.get('from', 'unknown')[:8]}")
                    elif data.get("type") in ("user_joined", "user_left"):
                        print(f"[{client_name}] {data.get('type')}: {data.get('client_id', 'unknown')[:8]}")
                    else:
                        print(f"[{client_name}] {data}")
                        
            except asyncio.TimeoutError:
                print(f"[{client_name}] No more messages, closing...")
                
    except Exception as e:
        print(f"[{client_name}] Error: {e}")


async def test_cross_pod_messaging():
    """
    Test that messages sent to one pod are received by clients on other pods.
    This validates the Redis pub/sub is working correctly.
    """
    print("="*60)
    print("Testing Cross-Pod WebSocket Messaging")
    print("="*60)
    print()
    
    room = "test-room"
    
    # connect clients to different pods
    clients = [
        ("ws://localhost:8001/ws", "Client-A", False),  # pod 1, receiver
        ("ws://localhost:8002/ws", "Client-B", False),  # pod 2, receiver
        ("ws://localhost:8003/ws", "Client-C", True),   # pod 3, sender
    ]
    
    # run all clients concurrently
    tasks = [
        run_client(url, name, room, send)
        for url, name, send in clients
    ]
    
    await asyncio.gather(*tasks)
    
    print()
    print("="*60)
    print("Test complete!")
    print("If you saw messages from Client-C received by Client-A and Client-B,")
    print("the cross-pod messaging is working correctly.")
    print("="*60)


async def test_broadcast():
    """Test broadcast to all connected clients"""
    print("="*60)
    print("Testing Broadcast Functionality")
    print("="*60)
    print()
    
    async def broadcast_client(url: str, name: str, should_broadcast: bool):
        async with websockets.connect(url) as ws:
            msg = await ws.recv()
            data = json.loads(msg)
            print(f"[{name}] Connected to {data.get('server_id')}")
            
            if should_broadcast:
                await asyncio.sleep(1)
                await ws.send(json.dumps({
                    "type": "broadcast",
                    "content": f"BROADCAST from {name}!"
                }))
                print(f"[{name}] Sent broadcast")
            
            try:
                while True:
                    msg = await asyncio.wait_for(ws.recv(), timeout=5)
                    data = json.loads(msg)
                    if data.get("type") == "broadcast":
                        print(f"[{name}] Got broadcast: {data.get('content')}")
            except asyncio.TimeoutError:
                pass
    
    tasks = [
        broadcast_client("ws://localhost:8001/ws", "Listener-1", False),
        broadcast_client("ws://localhost:8002/ws", "Listener-2", False),
        broadcast_client("ws://localhost:8003/ws", "Broadcaster", True),
    ]
    
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    test = sys.argv[1] if len(sys.argv) > 1 else "messages"
    
    if test == "broadcast":
        asyncio.run(test_broadcast())
    else:
        asyncio.run(test_cross_pod_messaging())
