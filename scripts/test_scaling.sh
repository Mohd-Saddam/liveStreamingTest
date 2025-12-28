#!/bin/bash

# Test script to demonstrate horizontal scaling and pod failure handling

echo "======================================"
echo "Rwaj WebSocket Scaling Demo"
echo "======================================"
echo ""

# colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${YELLOW}Step 1: Checking all servers are healthy${NC}"
echo ""

for port in 8001 8002 8003; do
    response=$(curl -s http://localhost:$port/health)
    status=$(echo $response | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])" 2>/dev/null)
    server_id=$(echo $response | python3 -c "import sys,json; print(json.load(sys.stdin)['server_id'])" 2>/dev/null)
    
    if [ "$status" == "healthy" ]; then
        echo -e "  Port $port: ${GREEN}$server_id - HEALTHY${NC}"
    else
        echo -e "  Port $port: ${RED}UNHEALTHY${NC}"
    fi
done

echo ""
echo -e "${YELLOW}Step 2: Getting stats from each server${NC}"
echo ""

for port in 8001 8002 8003; do
    response=$(curl -s http://localhost:$port/stats)
    echo "  Port $port: $response"
done

echo ""
echo -e "${YELLOW}Step 3: Testing load balancer distribution${NC}"
echo ""

echo "Making 10 requests through load balancer (port 8000)..."
for i in {1..10}; do
    response=$(curl -s http://localhost:8000/health)
    server_id=$(echo $response | python3 -c "import sys,json; print(json.load(sys.stdin)['server_id'])" 2>/dev/null)
    echo "  Request $i -> $server_id"
done

echo ""
echo -e "${YELLOW}Step 4: Simulating pod failure${NC}"
echo ""

echo "Stopping api-2 container..."
docker stop rwaj_be-api-2-1 2>/dev/null || docker stop rwaj_be_api-2_1 2>/dev/null

sleep 2

echo ""
echo "Checking health after killing pod:"
for port in 8001 8002 8003; do
    response=$(curl -s --max-time 2 http://localhost:$port/health)
    if [ -z "$response" ]; then
        echo -e "  Port $port: ${RED}DOWN${NC}"
    else
        status=$(echo $response | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])" 2>/dev/null)
        server_id=$(echo $response | python3 -c "import sys,json; print(json.load(sys.stdin)['server_id'])" 2>/dev/null)
        echo -e "  Port $port: ${GREEN}$server_id - HEALTHY${NC}"
    fi
done

echo ""
echo "Making requests through load balancer (should skip dead pod):"
for i in {1..5}; do
    response=$(curl -s --max-time 2 http://localhost:8000/health)
    server_id=$(echo $response | python3 -c "import sys,json; print(json.load(sys.stdin)['server_id'])" 2>/dev/null)
    echo "  Request $i -> $server_id"
done

echo ""
echo -e "${YELLOW}Step 5: Bringing pod back up${NC}"
echo ""

docker start rwaj_be-api-2-1 2>/dev/null || docker start rwaj_be_api-2_1 2>/dev/null
sleep 3

echo "Checking health after pod recovery:"
for port in 8001 8002 8003; do
    response=$(curl -s --max-time 2 http://localhost:$port/health)
    status=$(echo $response | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])" 2>/dev/null)
    server_id=$(echo $response | python3 -c "import sys,json; print(json.load(sys.stdin)['server_id'])" 2>/dev/null)
    
    if [ "$status" == "healthy" ]; then
        echo -e "  Port $port: ${GREEN}$server_id - HEALTHY${NC}"
    else
        echo -e "  Port $port: ${RED}UNHEALTHY or DOWN${NC}"
    fi
done

echo ""
echo "======================================"
echo "Demo complete!"
echo "======================================"
