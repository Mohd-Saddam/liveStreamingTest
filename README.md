# Rwaj Backend - Distributed WebSocket & WebRTC Server

This is a real-time communication platform built with FastAPI. It handles WebSocket messaging across multiple servers and WebRTC live streaming. The main challenge was making everything work horizontally - meaning you can add more servers and the load gets distributed automatically.

## Quick Start from GitHub

**Clone and run locally:**

```bash
# 1. Clone the repository
git clone https://github.com/Mohd-Saddam/liveStreamingTest.git
cd liveStreamingTest

# 2. Install dependencies
poetry install
# Or with pip: python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt

# 3. Start LiveKit
nohup livekit-server --dev --port 7880 > livekit.log 2>&1 &

# 4. Start all services
docker-compose up -d

# 5. Verify everything is running
curl http://localhost:8000/health
curl http://localhost:7880

# Done! Open http://localhost:8000/static/streaming.html
```

---

## What's Inside

The system has three main parts:

**1. WebSocket Communication**
- Multiple API servers (pods) that can talk to each other
- Redis in the middle coordinating messages between servers
- If you send a message to server 1, clients on server 2 and 3 get it too
- When a server dies, the others keep working

**2. WebRTC Streaming**  
- LiveKit handles the video/audio streaming
- One "origin" server where the broadcaster connects
- Multiple "edge" servers that distribute to viewers
- Viewers get load-balanced across all available servers

**3. Infrastructure**
- Nginx load balancer routing traffic
- Docker containers for easy deployment
- Kubernetes configs if you want to run in production
- Health checks so bad servers get removed automatically

## How the System Works

So basically, Nginx sits in front and routes traffic to 3 API servers running on ports 8001-8003. All three run the exact same FastAPI code. When a WebSocket message comes in to, say, pod 1, it publishes the message to Redis. Pods 2 and 3 are listening on Redis, so they get the message and forward it to their connected clients. That's how cross-pod messaging works.

For the video streaming part, there's a LiveKit origin server where the broadcaster connects, and then edge servers that handle the viewers. The origin relays the video tracks to the edges, and viewers get distributed across them. Keeps any one server from getting overloaded.

Here's a rough diagram:

```
                    +------------------+
                    |   Nginx LB       |
                    |   (port 8000)    |
                    +--------+---------+
                             |
           +-----------------+-----------------+
           |                 |                 |
    +------v------+   +------v------+   +------v------+
    |  API Pod 1  |   |  API Pod 2  |   |  API Pod 3  |
    |  (8001)     |   |  (8002)     |   |  (8003)     |
    +------+------+   +------+------+   +------+------+
           |                 |                 |
           +-----------------+-----------------+
                             |
                    +--------v--------+
                    |     Redis       |
                    |   (Pub/Sub)     |
                    +-----------------+
                             
                    +-----------------+
                    |   LiveKit 1     | <--- Broadcaster
                    |   (origin)      |
                    +--------+--------+
                             | track relay
                    +--------v--------+
                    |   LiveKit 2     | <--- Viewers
                    |   (edge)        |
                    +-----------------+
```

## What You Need

Before starting, install these:

**1. Docker**
```bash
docker --version        # should show 20.10 or higher
docker-compose --version
```

**2. LiveKit** 
```bash
# On Mac:
brew install livekit

# On Linux: 
# Download from https://github.com/livekit/livekit/releases
# We're running it outside Docker because of some networking quirks on macOS
```

**3. Python** (only for tests)
```bash
python --version  # need 3.11+
```

**4. Poetry** (package manager - optional but recommended)
```bash
# Install Poetry
pip install poetry

# Or on Mac with Homebrew
brew install poetry
```

---

## Getting Started

Here's how to get everything running locally. Follow these steps in order.

### Step 0: Install Dependencies (Choose One)

**Option A: Using Poetry (recommended)**
```bash
# Create virtual environment and install dependencies
poetry install

# Activate the environment
poetry shell
```

**Option B: Using pip**
```bash
# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

**Why Poetry?** It locks exact versions of all dependencies (including sub-dependencies) in `poetry.lock`, ensuring everyone gets identical environments. No more "works on my machine" issues.

### Step 1: Start LiveKit

LiveKit handles the WebRTC video streaming. Start it first:

```bash
# Go to project directory
cd /Users/saddam/Documents/fast_api/rwaj_be

# Start LiveKit in background
nohup livekit-server --dev --port 7880 > livekit.log 2>&1 &

# Give it a couple seconds
sleep 2

# Check it's alive
curl http://localhost:7880
```

You should see `OK`. If not, check `livekit.log` to see what went wrong.

**Keep this running** - don't kill the process or close the terminal.

---

### Step 2: Start the Backend

Now start the API servers, Redis, and Nginx:

```bash
# Make sure you're in the project directory
cd /Users/saddam/Documents/fast_api/rwaj_be

# Start everything
docker-compose up -d

# Give containers time to start
sleep 5

# Check what's running
docker-compose ps
```

You should see 5 containers:
- `rwaj_be-api-1-1` - API server pod 1
- `rwaj_be-api-2-1` - API server pod 2  
- `rwaj_be-api-3-1` - API server pod 3
- `rwaj_be-nginx-1` - Load balancer
- `rwaj_be-redis-1` - Message broker

All should show `Up` status. If any are crashed, check logs with `docker logs <container-name>`.

---

### Step 3: Verify Everything Is Working

Run these checks to make sure all services are responding:

```bash
# Pod 1
curl http://localhost:8001/health
# Should return: {"status":"healthy","server_id":"api-pod-1"}

# Pod 2
curl http://localhost:8002/health

# Pod 3
curl http://localhost:8003/health

# Load balancer (picks one pod randomly)
curl http://localhost:8000/health

# LiveKit
curl http://localhost:7880
# Should return: OK

# Check WebSocket connection stats
curl http://localhost:8000/stats
```

If all of these work, you're good to go. If something fails, see the Troubleshooting section at the bottom.

---

## Testing It Out

Now that everything's running, let's actually test it.

### Test 1: WebSocket Cross-Pod Messaging

This is the cool part - messages sent to one server show up on clients connected to different servers.

**Browser test (easiest to see):**

1. Open Chrome and go to: `http://localhost:8001`
2. Open another tab and go to: `http://localhost:8002`  
3. Notice the connection status shows different pod numbers
4. In the first tab, type a message and click **"Broadcast (All Clients)"**
5. Watch it appear in BOTH tabs instantly

That's the cross-pod messaging working. The message went:
```
Tab 1 → Pod 1 → Redis → Pod 2 → Tab 2
```

**Automated test:**

If you want to run the automated test instead:

```bash
# Set up Python environment (first time only)
# Option 1: Using Poetry
poetry install
poetry run python scripts/test_websocket.py

# Option 2: Using pip
python3 -m venv .venv
source .venv/bin/activate
pip install websockets
python scripts/test_websocket.py
```

You'll see three clients connect to different pods and send messages to each other.

---

### Test 2: WebRTC Video Streaming

Now let's test the video streaming part.

**Note:** Your browser will ask for camera permission - make sure to click Allow.

1. Open: `http://localhost:8000/static/streaming.html`

2. Enter a room name (anything, like "test")

3. Click **"Start Broadcasting"**
   - Browser asks for camera/mic permission → Click **Allow**
   - You should see your video preview

4. Open the same URL in another tab (or incognito window)

5. Enter the same room name ("test")

6. Click **"Join as Viewer"**
   - You should see the video from step 3

7. To verify load balancing, check which servers viewers are on:
```bash
curl http://localhost:8000/api/streaming/rooms/test/participants
```

This shows how viewers get distributed across different LiveKit nodes.

---

### Test 3: Server Failure Handling

This tests what happens when a server crashes (simulating Kubernetes killing a pod).

1. Open: `http://localhost:8000`
2. Join a room and send some messages
3. In terminal, kill one of the pods:
   ```bash
   docker stop rwaj_be-api-2-1
   ```
4. Try sending more messages - they still work!  
   (Nginx automatically routes to the remaining healthy pods)
5. Restart the pod:
   ```bash
   docker start rwaj_be-api-2-1
   ```
6. Check the logs to see it reconnect:
   ```bash
   docker logs rwaj_be-api-2-1 | grep "Connected to Redis"
   ```

The system keeps working even when pods die. That's the whole point of the horizontal scaling.

---

## Stopping Everything

When you're done:

```bash
# Stop Docker containers
docker-compose down

# Stop LiveKit
pkill livekit-server
```

---

## Common Issues

### LiveKit won't start
```bash
# Check if port 7880 is already in use
lsof -i :7880

# If something is using it, kill it first
kill -9 <PID>

# Then start LiveKit again
nohup livekit-server --dev --port 7880 > livekit.log 2>&1 &
```

### Docker containers won't start
```bash
# Check for errors
docker-compose logs

# Rebuild if needed
docker-compose down
docker-compose build --no-cache
docker-compose up -d
```

### Camera not working in Chrome
```bash
# Go to: chrome://settings/content/camera
# Make sure localhost is allowed

# Or try Chrome incognito mode
```

### Cross-pod messaging not working
```bash
# Check Redis is running
docker logs rwaj_be-redis-1

# Check pod logs
docker logs rwaj_be-api-1-1 | grep -i redis
```

---

### Using Minikube

```bash
# make sure minikube is running
minikube start

# deploy
./scripts/deploy_minikube.sh

# get the service URL
minikube service api-server-external -n rwaj --url
```

## Testing the Solution

### Test 1: Cross-Pod WebSocket Messaging

This verifies that messages sent to one pod are received by clients on other pods (via Redis pub/sub).

**Automated test:**
```bash
# Using Poetry
poetry install
poetry run python scripts/test_websocket.py

# Or using pip
python -m venv .venv
source .venv/bin/activate  # on Windows: .venv\Scripts\activate
pip install websockets
python scripts/test_websocket.py

# you should see:
# - Client-A connects to pod-1
# - Client-B connects to pod-2  
# - Client-C connects to pod-3
# - Messages from Client-C appear on Client-A and Client-B
# This proves cross-pod communication works!
```

**Manual test (more visual):**
```bash
# 1. Open http://localhost:8001 in Chrome
# 2. Open http://localhost:8002 in Firefox (or another Chrome tab)
# 3. In both browsers, type the same room name "test" and click Join Room
# 4. Send a message from one browser
# 5. You should see it appear in both browsers immediately
# 
# What's happening:
# - Browser 1 is connected to pod-1
# - Browser 2 is connected to pod-2
# - Message goes: Browser 1 -> pod-1 -> Redis -> pod-2 -> Browser 2
```

### Test 2: Pod Failure Handling

This tests that the system handles pods dying (simulating k8s pod rescheduling).

**Automated test:**
```bash
./scripts/test_scaling.sh

# this script:
# - connects a client
# - kills one pod
# - verifies other pods still work
# - restarts the killed pod
# - verifies it rejoins the cluster
```

**Manual test:**
```bash
# 1. Open http://localhost:8000 (load balancer)
# 2. Open browser console (F12) - you'll see connection logs
# 3. Join a room and send some messages
# 4. In terminal, kill a pod:
docker stop rwaj_be-api-2-1

# 5. Try sending more messages - they should still work
#    (Nginx routes to the 2 remaining pods)
# 
# 6. Restart the pod:
docker start rwaj_be-api-2-1

# 7. It should rejoin and start receiving messages again
# 8. Check the logs:
docker logs rwaj_be-api-2-1
# You'll see it reconnecting to Redis
```

### Test 3: WebRTC Broadcasting & Viewer Distribution

This tests that:
- Broadcaster can stream to LiveKit
- Viewers get distributed across nodes
- Multiple viewers can watch simultaneously

**Steps:**
```bash
# 1. Open http://localhost:8000/static/streaming.html
# 2. Create a room called "test-stream"  
# 3. Click "Start Broadcasting"
#    - Browser will ask for camera permission - click Allow
#    - You should see your video preview
# 
# 4. Open the same URL in 2 more browser tabs (or different browsers)
# 5. Enter room name "test-stream" and click "Join as Viewer"
# 6. Both viewers should see the broadcast
# 
# 7. Check viewer distribution:
curl http://localhost:8000/api/streaming/rooms/test-stream/participants

# You'll see which node each viewer connected to
# The system distributes them evenly across nodes
```

### Test 4: Horizontal Scaling Verification

**Check that viewers are distributed:**
```bash
# while streaming with multiple viewers:
curl http://localhost:8000/api/streaming/nodes

# this shows how many viewers are on each LiveKit node
# they should be roughly equal (load balanced)
```

**Check cross-pod WebSocket stats:**
```bash
# connect clients to different pods
curl http://localhost:8001/stats  # pod 1
curl http://localhost:8002/stats  # pod 2  
curl http://localhost:8003/stats  # pod 3

# total_connections should be the sum across all pods
```

## API Reference

### WebSocket Endpoints

**Connect to WebSocket:**
```
ws://localhost:8000/ws
ws://localhost:8000/ws/{room}  # auto-join room
```

**Message Types (JSON):**
```json
// Join a room
{"type": "join_room", "room": "my-room"}

// Leave a room
{"type": "leave_room", "room": "my-room"}

// Send message to room
{"type": "room_message", "room": "my-room", "content": "Hello!"}

// Broadcast to all clients
{"type": "broadcast", "content": "Hello everyone!"}

// Ping (keep-alive)
{"type": "ping"}
```

### REST API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Health check |
| GET | `/ready` | Readiness check |
| GET | `/stats` | Server statistics |
| POST | `/api/streaming/rooms` | Create streaming room |
| GET | `/api/streaming/rooms` | List all rooms |
| GET | `/api/streaming/rooms/{name}` | Get room details |
| POST | `/api/streaming/join` | Get connection token |
| GET | `/api/streaming/nodes` | Get node statistics |

## Design Decisions

### Why Redis for Cross-Pod Communication?

When you have multiple server pods behind a load balancer, they can't directly talk to each other. If a client sends a message to pod-1, how do clients connected to pod-2 and pod-3 get that message?

**Solution: Redis Pub/Sub**

1. Pod-1 receives message from client
2. Pod-1 publishes message to Redis channel "ws:broadcast"
3. Pod-2 and Pod-3 are subscribed to that channel
4. They receive the message and forward to their connected clients

**Why Redis specifically?**
- Low latency (< 1ms typically)
- Super simple API - just pub/sub
- Battle-tested and reliable
- Easy to cluster for high availability

**Alternative considered:** 
- Kafka - way too complex for this use case, adds unnecessary overhead
- RabbitMQ - good option too, but Redis is simpler for pub/sub

### Why ip_hash in Nginx?

WebSocket connections need sticky sessions - once connected, the client must stay on the same backend server. If the load balancer routes them to a different pod mid-connection, the WebSocket breaks.

**The ip_hash directive:**
```nginx
upstream api_servers {
    ip_hash;  # same IP always goes to same pod
    server api-1:8000;
    server api-2:8000;
    server api-3:8000;
}
```

This ensures a client's IP always maps to the same backend pod. HTTP requests can still be distributed, but WebSocket connections stay put.

### Horizontal Scaling for LiveKit (The Tricky Part)

**The Problem:**
By default, a LiveKit room runs on a single server. If you have 1000 viewers, that's 1000 WebRTC connections to one server - not scalable.

**The Solution: Origin/Edge Architecture**

Similar to how CDNs work - one origin server, multiple edge servers:

```
                    ┌──────────────┐
                    │ Broadcaster  │
                    └──────┬───────┘
                           │
                    ┌──────▼───────┐
                    │ Origin Node  │ 
                    │ (livekit-1)  │ <-- main room lives here
                    └──────┬───────┘
                           │
        ┌──────────────────┼──────────────────┐
        │                  │                  │
   ┌────▼────┐       ┌─────▼────┐      ┌─────▼────┐
   │ Edge 1  │       │  Edge 2  │      │  Edge 3  │
   └────┬────┘       └─────┬────┘      └─────┬────┘
        │                  │                  │
   Viewer 1-100       Viewer 101-200     Viewer 201-300
```

**How it works:**

The broadcaster creates a room on the origin server (livekit-1). That's where the actual WebRTC session lives. The origin then replicates the video/audio tracks to edge servers (livekit-2, livekit-3, etc). 

When viewers join, we don't send them all to the origin - that would overload it. Instead, we check which server has the fewest viewers and send them there. So if livekit-1 has 100 viewers and livekit-2 has 50, the next viewer goes to livekit-2.

This way we can scale horizontally - need more capacity? Just add another edge server. The origin handles one broadcaster, edges handle hundreds of viewers each.

**Implementation:**
See `app/livekit_service.py` - specifically:
- `_select_origin_node()` - picks where broadcaster goes
- `_select_viewer_node()` - distributes viewers evenly
- `setup_stream_relay()` - configures track replication

### Viewer Distribution Algorithm

**Requirement:** "Distribute FE viewer connections equally amongst available pods"

**Implementation:**
```python
async def _select_viewer_node(self, room_name: str) -> str:
    # 1. Get all nodes serving this room (origin + edges)
    # 2. Check current viewer count on each node
    # 3. Return the node with fewest viewers
```

This gives us **equal distribution** - if livekit-1 has 50 viewers and livekit-2 has 30, the next viewer goes to livekit-2.

Tracked in Redis:
```
livekit:node:livekit-1:viewers:test-room = 50
livekit:node:livekit-2:viewers:test-room = 30
```

### Handling Pod Failures

**Scenario:** Kubernetes kills a pod (pod rescheduling, resource pressure, etc.)

**What happens:**

1. **Detection (< 1 second)**
   - Nginx health checks detect the pod is down
   - Removes it from load balancer rotation

2. **Active connections**
   - WebSocket clients detect disconnection
   - Frontend auto-reconnects (included in demo UI)
   - Next connection goes to a healthy pod

3. **State recovery**
   - Redis stores all room memberships
   - When client reconnects, they rejoin their rooms
   - No messages are lost (stored in Redis channels)

4. **Pod restart**
   - New pod starts up
   - Connects to Redis
   - Subscribes to broadcast channels
   - Nginx health checks pass, pod added back to rotation

**Key design choice:** All shared state lives in Redis, not in pod memory. This makes pods stateless and restartable.

## Project Structure

```
rwaj_be/
├── app/
│   ├── __init__.py
│   ├── config.py           # configuration (env vars)
│   ├── main.py             # fastapi app entry point
│   ├── redis_manager.py    # redis pub/sub handling
│   ├── websocket_manager.py # ws connection management
│   ├── livekit_service.py  # webrtc/livekit handling
│   └── routes/
│       ├── health.py       # health check endpoints
│       ├── websocket.py    # websocket routes
│       └── streaming.py    # webrtc api routes
├── static/
│   ├── index.html          # websocket demo ui
│   └── streaming.html      # webrtc demo ui
├── scripts/
│   ├── start.sh            # start with docker
│   ├── test_scaling.sh     # test horizontal scaling
│   ├── test_websocket.py   # websocket tests
│   └── deploy_minikube.sh  # k8s deployment
├── k8s/
│   ├── namespace.yaml
│   ├── redis.yaml
│   ├── api-deployment.yaml
│   ├── livekit.yaml
│   └── ingress.yaml
├── docker-compose.yml
├── Dockerfile
├── nginx.conf
└── requirements.txt
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| SERVER_ID | auto-generated | Unique server identifier |
| REDIS_HOST | redis | Redis hostname |
| REDIS_PORT | 6379 | Redis port |
| LIVEKIT_API_KEY | devkey | LiveKit API key |
| LIVEKIT_API_SECRET | secret | LiveKit API secret |
| LIVEKIT_URL | ws://livekit:7880 | LiveKit WebSocket URL |

## Production Considerations

Things to add for production:

1. **Redis Cluster**: For HA, use Redis Sentinel or Redis Cluster
2. **TLS**: Add HTTPS/WSS with proper certificates
3. **Authentication**: JWT tokens for WebSocket auth
4. **Rate Limiting**: Prevent abuse
5. **Monitoring**: Prometheus metrics + Grafana dashboards
6. **Logging**: Structured logging with ELK stack
7. **TURN servers**: For WebRTC behind restrictive NATs

## Troubleshooting

### WebSocket not connecting

**Symptom:** Browser shows "connecting..." but never connects

**Check:**
```bash
# 1. Make sure services are running
docker-compose ps

# 2. Check if nginx is routing correctly
curl http://localhost:8000/health

# 3. Check individual pods
curl http://localhost:8001/health
curl http://localhost:8002/health  
curl http://localhost:8003/health

# 4. Check nginx logs
docker logs rwaj_be-nginx-1
```

**Common issues:**
- Redis not running: `docker start rwaj_be-redis-1`
- Nginx misconfigured: Check `nginx.conf` has websocket upgrade headers
- Port conflict: Something else using port 8000

### WebRTC video not working

**Symptom:** Can't start broadcast or viewer sees black screen

**Check:**
```bash
# 1. Is LiveKit running?
curl http://localhost:7880
# should return: OK

# 2. Check browser console (F12)
# Look for errors like:
# - "Permission denied" = need to allow camera/mic
# - "Failed to fetch" = LiveKit not reachable
# - "Invalid token" = API key mismatch

# 3. Verify config
docker exec rwaj_be-api-1-1 cat /app/app/config.py
# Make sure livekit_external_urls points to localhost:7880
```

**Common issues:**
- Camera permission denied: Click allow in browser
- Wrong URL: Check `config.py` has correct `livekit_external_urls`
- HTTPS required: Some browsers need HTTPS for camera access (works on localhost though)
- LiveKit not started: `livekit-server --dev --bind 0.0.0.0:7880`

### Cross-pod messaging not working

**Symptom:** Messages sent from one pod don't appear on clients connected to other pods

**Check:**
```bash
# 1. Verify Redis is accessible from pods
docker exec rwaj_be-api-1-1 ping -c 1 redis
# should get a response

# 2. Check Redis logs
docker logs rwaj_be-redis-1

# 3. Test Redis directly
docker exec -it rwaj_be-redis-1 redis-cli
> PING
# should return PONG
> SUBSCRIBE ws:broadcast
# then send a test message from another terminal

# 4. Check app logs for Redis errors
docker logs rwaj_be-api-1-1 | grep -i redis
```

**Common issues:**
- Redis not in same Docker network: Check `docker-compose.yml`
- Wrong Redis URL in config: Should be `redis://redis:6379`
- Firewall blocking: Usually not an issue with Docker networks

### Pods not starting

**Symptom:** `docker-compose ps` shows pods as "exited"

**Check:**
```bash
# 1. See what went wrong
docker logs rwaj_be-api-1-1

# 2. Check for port conflicts
lsof -i :8000
lsof -i :8001

# 3. Try starting manually
docker start rwaj_be-api-1-1

# 4. Rebuild if needed
docker-compose down
docker-compose build --no-cache
docker-compose up -d
```

### LiveKit connection issues on macOS

**Symptom:** "Could not establish PC connection" error

**Why:** Docker on macOS has networking limitations - WebRTC needs to advertise a reachable IP address, but Docker containers get internal IPs (172.x.x.x) that browsers can't reach.

**Solution:** Run LiveKit natively instead of in Docker
```bash
# Install via homebrew
brew install livekit

# Start it
livekit-server --dev --bind 0.0.0.0:7880

# Update config to use localhost:7880
# (already done in config.py)
```

**Verify it works:**
```bash
# Check LiveKit is advertising the right IP
curl http://localhost:7880

# Check browser can reach it
# Open http://localhost:8000/static/streaming.html
# Start broadcast - should work now
```

### Viewer count not updating

**Symptom:** Broadcasting works but viewer count stays at 0

**Check:**
```bash
# 1. Query LiveKit directly for participants
curl http://localhost:8000/api/streaming/rooms/YOUR_ROOM_NAME/participants

# 2. Check if frontend is polling
# Open browser console (F12)
# Look for requests to /participants every 5 seconds

# 3. Check viewer is actually connected
# In viewer browser, you should see video
# Check console for "connected as viewer" message
```

**Solution:** Frontend polls the participant endpoint every 5 seconds. Give it a few seconds to update.

## Demo Walkthrough (For Interview)

Here's a suggested flow for presenting this solution in your interview:

### Part 1: Show the Architecture (2-3 minutes)

"Let me walk you through the architecture..."

1. **Open `docker-compose.yml`**
   - Point out: 3 API pods, Redis, Nginx load balancer
   - Explain: "Each pod is identical - horizontally scalable"

2. **Show Redis pub/sub approach**
   - Open `app/redis_manager.py`
   - Explain: "When pod-1 gets a message, it publishes to Redis. Pods 2 and 3 subscribe and forward to their clients"

3. **Show WebSocket manager**
   - Open `app/websocket_manager.py`
   - Point to `handle_message()`: "This is where we publish to Redis"
   - Point to `_handle_redis_message()`: "And here's where we receive from other pods"

### Part 2: Demo WebSocket Scaling (3-4 minutes)

"Now let me show it actually working..."

1. **Verify services are running:**
   ```bash
   docker-compose ps
   # show all 5 services up
   ```

2. **Open two browser tabs side by side:**
   - Tab 1: http://localhost:8001 (pod 1)
   - Tab 2: http://localhost:8002 (pod 2)

3. **Join same room in both:**
   - Type room name "demo"
   - Click "Join Room"
   - Point out: "See, they're connected to different pods"

4. **Send a message from Tab 1:**
   - Type "Hello from pod 1"
   - Point out: "It appears in Tab 2 instantly"
   - Explain: "This proves cross-pod messaging works via Redis"

5. **Show the stats:**
   ```bash
   curl http://localhost:8001/stats
   curl http://localhost:8002/stats
   # show connections on each pod
   ```

### Part 3: Demo Pod Failure Handling (2-3 minutes)

"Now let's kill a pod and see what happens..."

1. **Connect to load balancer:**
   - Open http://localhost:8000 (Nginx)
   - Join a room, send some messages

2. **Kill pod 2:**
   ```bash
   docker stop rwaj_be-api-2-1
   ```

3. **Send more messages:**
   - Point out: "Still working! Nginx routes to healthy pods"

4. **Restart the pod:**
   ```bash
   docker start rwaj_be-api-2-1
   ```

5. **Check it reconnected:**
   ```bash
   docker logs rwaj_be-api-2-1
   # show "Connected to Redis" in logs
   ```

### Part 4: Demo WebRTC Horizontal Scaling (4-5 minutes)

"Now for the trickier part - WebRTC..."

1. **Explain the challenge:**
   - "By default, a LiveKit room runs on one server"
   - "Our solution: origin/edge architecture"

2. **Show the code:**
   - Open `app/livekit_service.py`
   - Point to `_select_origin_node()`: "Broadcaster goes here"
   - Point to `_select_viewer_node()`: "Viewers distributed evenly"

3. **Start a broadcast:**
   - Open http://localhost:8000/static/streaming.html
   - Room name: "interview-demo"
   - Click "Start Broadcasting" (allow camera)
   - Show your video preview

4. **Add viewers:**
   - Open 2-3 more browser tabs
   - Join as viewers
   - Point out: "All viewers see the stream"

5. **Show distribution:**
   ```bash
   curl http://localhost:8000/api/streaming/rooms/interview-demo/participants
   # show which node each viewer is on
   
   curl http://localhost:8000/api/streaming/nodes
   # show viewer count per node
   ```

6. **Explain:** "Notice viewers are distributed across nodes. As we add more LiveKit servers, we can handle more viewers."

### Part 5: Show Kubernetes Support (1-2 minutes)

"This also runs on Kubernetes..."

1. **Show the manifests:**
   ```bash
   ls k8s/
   # point out: deployment, service, ingress files
   ```

2. **Explain the deployment:**
   - Open `k8s/api-deployment.yaml`
   - Point out: `replicas: 3` - same horizontal scaling
   - Show: readiness/liveness probes for health checks

3. **Optional - if they want to see it:**
   ```bash
   minikube start
   ./scripts/deploy_minikube.sh
   kubectl get pods -n rwaj
   # show 3 API pods running
   ```

### Part 6: Q&A Preparation

**Expected questions:**

**Q: Why Redis instead of Kafka?**
A: "Kafka is overkill for this use case. Redis pub/sub is simpler, lower latency, and perfect for real-time messaging. Kafka makes sense if you need message persistence or complex stream processing, but here we just need fast message distribution."

**Q: How would you handle Redis going down?**
A: "In production, I'd use Redis Sentinel for automatic failover, or Redis Cluster for HA. You could also add a secondary message queue as backup. The pods would detect Redis disconnection and either buffer messages or show a 'degraded' status to clients."

**Q: What about WebRTC on mobile/poor networks?**
A: "LiveKit handles this pretty well - it has adaptive bitrate, packet loss recovery, and simulcast. For very poor networks, we could add TURN servers to relay traffic. We might also want to implement a quality selector in the UI so viewers can choose lower quality for less bandwidth."

**Q: How do you prevent malicious actors from spamming?**
A: "Right now there's no rate limiting - that would be first priority for production. I'd add:
1. Rate limiting in Nginx (X requests per minute per IP)
2. Authentication - JWT tokens for WebSocket connections
3. Message size limits
4. Connection limits per IP"

**Q: What's your testing strategy?**
A: "I've included automated tests - `test_websocket.py` validates cross-pod messaging, `test_scaling.sh` simulates pod failures. For production, I'd add:
1. Unit tests for each service
2. Integration tests that spin up the full stack
3. Load tests to find breaking points
4. Chaos engineering - randomly kill pods"

### Key Points to Emphasize

**Requirements met:**
- Multiple LiveKit pods
- Room horizontally scalable (origin/edge architecture)
- Track duplication across pods
- REST APIs for FE
- Equal viewer distribution
- Redis for distributed state
- WebSocket for real-time updates
- Multiple server pods
- Handles pod failures

**Realistic code:**
- Comments explain the "why"
- Error handling for real-world cases
- Logging for debugging
- Structured but not over-engineered

**Production-ready:**
- Docker Compose for local dev
- Kubernetes manifests for deployment
- Health checks
- Graceful shutdown
- Horizontal scaling proven

