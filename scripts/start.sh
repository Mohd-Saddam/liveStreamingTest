#!/bin/bash

# Start all services for the Rwaj backend

echo "=================================================="
echo "Starting Rwaj Backend Services"
echo "=================================================="
echo ""

# Step 1: Check if LiveKit is already running
echo "Step 1: Checking LiveKit..."
if curl -s http://localhost:7880 > /dev/null 2>&1; then
    echo "✓ LiveKit is already running on port 7880"
else
    echo "⚠ LiveKit is not running"
    echo "Please start it in a separate terminal:"
    echo "  livekit-server --dev --bind 0.0.0.0:7880"
    echo ""
    read -p "Press Enter once LiveKit is running, or Ctrl+C to exit..."
fi

echo ""
echo "Step 2: Building Docker images..."
docker-compose build

echo ""
echo "Step 3: Starting services (Redis, API pods, Nginx)..."
docker-compose up -d

echo ""
echo "Step 4: Waiting for services to be ready..."
sleep 5

echo ""
echo "Step 5: Health checks..."
echo "-----------------------------------"
curl -s http://localhost:8001/health | jq . 2>/dev/null || echo "Pod 1: starting..."
curl -s http://localhost:8002/health | jq . 2>/dev/null || echo "Pod 2: starting..."
curl -s http://localhost:8003/health | jq . 2>/dev/null || echo "Pod 3: starting..."
echo "-----------------------------------"

echo ""
echo "=================================================="
echo "✅ All services started!"
echo "=================================================="
echo ""
echo "Access points:"
echo "  - Load Balancer:    http://localhost:8000"
echo "  - WebSocket Demo:   http://localhost:8000"
echo "  - Streaming Demo:   http://localhost:8000/static/streaming.html"
echo "  - API Docs:         http://localhost:8000/docs"
echo "  - Pod 1:            http://localhost:8001"
echo "  - Pod 2:            http://localhost:8002"
echo "  - Pod 3:            http://localhost:8003"
echo "  - LiveKit:          http://localhost:7880"
echo ""
echo "To view logs:"
echo "  docker-compose logs -f"
echo ""
echo "To stop services:"
echo "  docker-compose down"
echo "=================================================="
echo "=========================================="
echo "Services are starting up!"
echo ""
echo "WebSocket Demo:"
echo "  - Load Balanced: http://localhost:8000"
echo "  - Server 1:      http://localhost:8001"
echo "  - Server 2:      http://localhost:8002"
echo "  - Server 3:      http://localhost:8003"
echo ""
echo "WebRTC Streaming:"
echo "  - Demo Page:     http://localhost:8000/static/streaming.html"
echo "  - LiveKit 1:     ws://localhost:7881"
echo "  - LiveKit 2:     ws://localhost:7891"
echo ""
echo "API Docs:          http://localhost:8000/docs"
echo "=========================================="
echo ""
echo "To view logs: docker-compose logs -f"
echo "To stop:      docker-compose down"
