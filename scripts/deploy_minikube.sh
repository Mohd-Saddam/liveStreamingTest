#!/bin/bash

# Deploy to minikube

set -e

echo "======================================"
echo "Deploying to Minikube"
echo "======================================"
echo ""

# make sure minikube is running
if ! minikube status | grep -q "Running"; then
    echo "Starting minikube..."
    minikube start
fi

# use minikube's docker daemon
echo "Setting up Docker environment..."
eval $(minikube docker-env)

# build the image
echo "Building Docker image..."
docker build -t rwaj-api:latest .

# apply k8s manifests
echo ""
echo "Applying Kubernetes manifests..."
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/redis.yaml
kubectl apply -f k8s/livekit.yaml
kubectl apply -f k8s/api-deployment.yaml
kubectl apply -f k8s/ingress.yaml

# wait for deployments
echo ""
echo "Waiting for pods to be ready..."
kubectl -n rwaj wait --for=condition=ready pod -l app=redis --timeout=60s
kubectl -n rwaj wait --for=condition=ready pod -l app=api-server --timeout=120s

echo ""
echo "======================================"
echo "Deployment complete!"
echo ""
echo "To access the API:"
echo "  minikube service api-server-external -n rwaj"
echo ""
echo "Or get the URL directly:"
echo "  minikube service api-server-external -n rwaj --url"
echo ""
echo "Check pod status:"
echo "  kubectl get pods -n rwaj"
echo ""
echo "View logs:"
echo "  kubectl logs -n rwaj -l app=api-server -f"
echo "======================================"
