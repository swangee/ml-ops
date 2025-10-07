#!/bin/bash

# 🚀 AI Quality IoT Sensor Anomaly Detection - Universal Script  
# Usage: ./ai-quality.sh [deploy|test|cleanup|logs|status|services|ports]

set -e

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

# Configuration
NAMESPACE="ai-quality"
PROJECT_NAME="ai-quality-inference"
DOCKER_IMAGE="ai-quality:latest"

print_header() {
    echo -e "${BLUE}"
    echo "=================================================="
    echo "🚀 AI Quality IoT - $1"
    echo "=================================================="
    echo -e "${NC}"
}

check_requirements() {
    echo -e "${BLUE}🔍 Checking requirements...${NC}"
    
    # Check kubectl
    if ! command -v kubectl &> /dev/null; then
        echo -e "${RED}❌ kubectl is not installed${NC}"
        exit 1
    fi
    
    # Check docker
    if ! command -v docker &> /dev/null; then
        echo -e "${RED}❌ docker is not installed${NC}"
        exit 1
    fi
    
    # Check Kubernetes connection
    if ! kubectl cluster-info &> /dev/null; then
        echo -e "${RED}❌ Cannot connect to Kubernetes cluster${NC}"
        exit 1
    fi
    
    echo -e "${GREEN}✅ All requirements met${NC}"
}

create_namespace() {
    echo -e "${BLUE}📁 Creating namespace...${NC}"
    kubectl create namespace $NAMESPACE --dry-run=client -o yaml | kubectl apply -f -
    echo -e "${GREEN}✅ Namespace ready${NC}"
}

build_image() {
    echo -e "${BLUE}🏗️  Building Docker image...${NC}"
    docker build -t $DOCKER_IMAGE .
    echo -e "${GREEN}✅ Image built: $DOCKER_IMAGE${NC}"
}

deploy_app() {
    echo -e "${BLUE}🚀 Deploying application...${NC}"
    
    # Apply Kubernetes manifests
    if [ -d "k8s" ]; then
        kubectl apply -f k8s/ -n $NAMESPACE
    else
        # Create deployment if no k8s directory
        cat <<EOF | kubectl apply -f -
apiVersion: apps/v1
kind: Deployment
metadata:
  name: $PROJECT_NAME
  namespace: $NAMESPACE
spec:
  replicas: 1
  selector:
    matchLabels:
      app: $PROJECT_NAME
  template:
    metadata:
      labels:
        app: $PROJECT_NAME
    spec:
      containers:
      - name: api
        image: $DOCKER_IMAGE
        ports:
        - containerPort: 8000
        imagePullPolicy: Never
---
apiVersion: v1
kind: Service
metadata:
  name: $PROJECT_NAME
  namespace: $NAMESPACE
spec:
  selector:
    app: $PROJECT_NAME
  ports:
  - port: 8000
    targetPort: 8000
  type: ClusterIP
EOF
    fi
    
    # Wait for deployment
    echo -e "${BLUE}⏳ Waiting for deployment...${NC}"
    kubectl wait --for=condition=available deployment/$PROJECT_NAME -n $NAMESPACE --timeout=300s
    echo -e "${GREEN}✅ Application deployed${NC}"
}

get_iot_service_url() {
    # Always use localhost for simplicity and reliability
    echo "http://localhost:8000"
    return 1  # Always require port-forward for consistency
}

start_port_forward() {
    echo -e "${BLUE}ℹ️  Starting port-forward...${NC}"
    
    # Kill existing port-forwards
    pkill -f "kubectl.*port-forward.*$PROJECT_NAME" >/dev/null 2>&1 || true
    
    # Start new port-forward in background
    kubectl port-forward service/$PROJECT_NAME 8000:8000 -n $NAMESPACE >/dev/null 2>&1 &
    local pf_pid=$!
    
    # Wait a bit for port-forward to establish
    sleep 2
    
    if kill -0 $pf_pid 2>/dev/null; then
        echo -e "${GREEN}✅ Port-forward active on http://localhost:8000${NC}"
        echo -e "${BLUE}💡 Keep this terminal open for access${NC}"
    else
        echo -e "${RED}❌ Port-forward failed${NC}"
    fi
}

test_api() {
    echo -e "${BLUE}🧪 Testing API endpoints...${NC}"
    
    # Start port forward if needed  
    local api_url=$(get_iot_service_url)
    start_port_forward
    sleep 3
    
    # Test health endpoint
    echo -e "${BLUE}📋 Testing health endpoint...${NC}"
    if curl -s "$api_url/health" | grep -q "healthy"; then
        echo -e "${GREEN}✅ Health check passed${NC}"
    else
        echo -e "${RED}❌ Health check failed${NC}"
        return 1
    fi
    
    # Test detect endpoint with normal IoT sensor data
    echo -e "${BLUE}📊 Testing detection with normal sensor data...${NC}"
    local normal_response=$(curl -s -X POST "$api_url/detect" \
        -H "Content-Type: application/json" \
        -d '{"temperature": 25.0, "humidity": 60.0, "pressure": 1013.2, "vibration": 0.1, "hour_of_day": 14}')
    
    if echo "$normal_response" | grep -q "anomaly"; then
        echo -e "${GREEN}✅ Normal sensor data detection: $normal_response${NC}"
    else
        echo -e "${RED}❌ Detection failed: $normal_response${NC}"
        return 1
    fi
    
    # Test with anomalous data
    echo -e "${BLUE}⚠️  Testing detection with anomalous sensor data...${NC}"
    local anomaly_response=$(curl -s -X POST "$api_url/detect" \
        -H "Content-Type: application/json" \
        -d '{"temperature": 75.0, "humidity": 95.0, "pressure": 950.0, "vibration": 15.0, "hour_of_day": 3}')
    
    if echo "$anomaly_response" | grep -q "anomaly"; then
        echo -e "${GREEN}✅ Anomalous sensor data detection: $anomaly_response${NC}"
    else
        echo -e "${RED}❌ Anomaly detection failed: $anomaly_response${NC}"
        return 1
    fi
    
    # Test retrain endpoint
    echo -e "${BLUE}🔄 Testing retrain endpoint...${NC}"
    local retrain_response=$(curl -s -X POST "$api_url/retrain")
    
    if echo "$retrain_response" | grep -q "retrained\|success"; then
        echo -e "${GREEN}✅ Retrain test: $retrain_response${NC}"
    else
        echo -e "${GREEN}ℹ️  Retrain response: $retrain_response${NC}"
    fi
    
    echo -e "${GREEN}🎉 API testing completed!${NC}"
}

show_services() {
    echo -e "${BLUE}🌐 Service URLs & Access:${NC}"
    echo ""
    
    # IoT API Service
    echo -e "${GREEN}🔧 IoT Sensor Anomaly Detection API${NC}"
    local api_url=$(get_iot_service_url)
    local need_port_forward=$?
    
    if [ $need_port_forward -eq 0 ]; then
        echo "  URL: $api_url"
    else
        echo "  URL: $api_url"
        echo "  Starting port-forward automatically..."
        start_port_forward
        api_url="http://localhost:8000"  # Update URL after port-forward
    fi
    echo ""
    
    # API Examples for IoT sensors
    echo -e "${YELLOW}📋 IoT Sensor API Examples:${NC}"
    echo ""
    echo -e "${BLUE}# Health Check${NC}"
    echo "curl $api_url/health"
    echo ""
    echo -e "${BLUE}# Anomaly Detection Examples${NC}"
    echo ""
    echo -e "${GREEN}# Normal sensor data${NC}"
    echo "curl -X POST \"$api_url/detect\" -H \"Content-Type: application/json\" -d '{\"temperature\": 25.0, \"humidity\": 60.0, \"pressure\": 1013.2, \"vibration\": 0.1, \"hour_of_day\": 14}'"
    echo ""
    echo -e "${YELLOW}# Anomalous data (overheat)${NC}"
    echo "curl -X POST \"$api_url/detect\" -H \"Content-Type: application/json\" -d '{\"temperature\": 75.0, \"humidity\": 95.0, \"pressure\": 950.0, \"vibration\": 15.0, \"hour_of_day\": 3}'"
    echo ""
    echo -e "${RED}# Critical anomaly (cooling + vibration)${NC}"
    echo "curl -X POST \"$api_url/detect\" -H \"Content-Type: application/json\" -d '{\"temperature\": 10.0, \"humidity\": 95.0, \"pressure\": 800.0, \"vibration\": 50.0, \"hour_of_day\": 5}'"
    echo ""
    echo -e "${BLUE}# Model Management${NC}"
    echo "curl -X POST \"$api_url/retrain\"    # Retrain model"
    echo "curl \"$api_url/model/download\"      # Download model"
    echo "curl -X POST \"$api_url/model/register\"  # Register in MLflow"
    echo ""
    echo -e "${BLUE}# Valid IoT sensor ranges:${NC}"
    echo "  Temperature: -50 to 80°C"
    echo "  Humidity: 0 to 100%"
    echo "  Pressure: 800 to 1100 hPa"
    echo "  Vibration: 0 to 50 mm/s"
    echo ""
    
    # Keep terminal open message
    echo -e "${YELLOW}💡 Keep this terminal open to maintain access to services${NC}"
    echo -e "${BLUE}   Press Ctrl+C to stop port-forwards${NC}"
    
    # Wait to keep port-forwards active
    echo ""
    read -p "Press Enter to stop port-forwards..."
}

show_status() {
    echo -e "${BLUE}📊 System Status:${NC}"
    echo ""
    
    # Namespace status
    if kubectl get namespace $NAMESPACE &>/dev/null; then
        echo -e "${GREEN}✅ Namespace: $NAMESPACE${NC}"
    else
        echo -e "${RED}❌ Namespace: $NAMESPACE not found${NC}"
    fi
    
    # Deployment status
    if kubectl get deployment $PROJECT_NAME -n $NAMESPACE &>/dev/null; then
        local replicas=$(kubectl get deployment $PROJECT_NAME -n $NAMESPACE -o jsonpath='{.status.replicas}' 2>/dev/null || echo "0")
        local ready=$(kubectl get deployment $PROJECT_NAME -n $NAMESPACE -o jsonpath='{.status.readyReplicas}' 2>/dev/null || echo "0")
        echo -e "${GREEN}✅ Deployment: $PROJECT_NAME ($ready/$replicas ready)${NC}"
        
        # Pod status
        echo -e "${BLUE}📦 Pods:${NC}"
        kubectl get pods -l app=$PROJECT_NAME -n $NAMESPACE --no-headers 2>/dev/null | while read pod rest; do
            echo "   $pod: $rest"
        done
    else
        echo -e "${RED}❌ Deployment: $PROJECT_NAME not found${NC}"
    fi
    
    # Service status
    if kubectl get service $PROJECT_NAME -n $NAMESPACE &>/dev/null; then
        echo -e "${GREEN}✅ Service: $PROJECT_NAME${NC}"
        local cluster_ip=$(kubectl get service $PROJECT_NAME -n $NAMESPACE -o jsonpath='{.spec.clusterIP}')
        echo "   ClusterIP: $cluster_ip"
    else
        echo -e "${RED}❌ Service: $PROJECT_NAME not found${NC}"
    fi
    
    # Port-forward status
    if pgrep -f "kubectl.*port-forward.*$PROJECT_NAME" >/dev/null; then
        echo -e "${GREEN}✅ Port-forward: Active${NC}"
        echo "   Access: http://localhost:8000"
    else
        echo -e "${YELLOW}⏸️  Port-forward: Inactive${NC}"
    fi
}

show_logs() {
    echo -e "${BLUE}📋 Service Logs:${NC}"
    echo ""
    
    if kubectl get deployment $PROJECT_NAME -n $NAMESPACE &>/dev/null; then
        echo -e "${BLUE}🔍 Recent logs from $PROJECT_NAME:${NC}"
        kubectl logs deployment/$PROJECT_NAME -n $NAMESPACE --tail=50 --follow=false
    else
        echo -e "${RED}❌ Deployment $PROJECT_NAME not found${NC}"
    fi
}

cleanup() {
    echo -e "${BLUE}🧹 Cleaning up resources...${NC}"
    
    # Stop port-forwards
    echo -e "${BLUE}🔌 Stopping port-forwards...${NC}"
    pkill -f "kubectl.*port-forward" 2>/dev/null || true
    echo -e "${GREEN}✅ Port-forwards stopped${NC}"
    
    # Delete deployment and service
    kubectl delete deployment $PROJECT_NAME -n $NAMESPACE --ignore-not-found=true
    kubectl delete service $PROJECT_NAME -n $NAMESPACE --ignore-not-found=true
    echo -e "${GREEN}✅ Resources cleaned${NC}"
    
    # Optionally delete namespace (commented out to be safe)
    # kubectl delete namespace $NAMESPACE --ignore-not-found=true
    # echo -e "${GREEN}✅ Namespace deleted${NC}"
    
    echo -e "${GREEN}🎉 Cleanup completed!${NC}"
}

deploy() {
    print_header "DEPLOYMENT"
    check_requirements
    create_namespace
    build_image
    deploy_app
    echo -e "${GREEN}🎉 Deployment completed successfully!${NC}"
    echo -e "${BLUE}💡 Use './ai-quality.sh test' to test the API${NC}"
    echo -e "${BLUE}💡 Use './ai-quality.sh services' to access services${NC}"
}

# Main script logic
case "${1:-help}" in
    "deploy")
        deploy
        ;;
        
    "test")
        print_header "API TESTING"
        test_api
        ;;
        
    "status")
        print_header "STATUS"
        show_status
        ;;
        
    "services")
        print_header "SERVICES"
        show_services
        ;;
        
    "logs")
        print_header "LOGS"
        show_logs
        ;;
        
    "cleanup")
        print_header "CLEANUP"
        cleanup
        ;;
        
    "ports")
        print_header "PORT FORWARDS"
        start_port_forward
        ;;
        
    "help"|*)
        print_header "HELP"
        echo "Usage: ./ai-quality.sh [command]"
        echo ""
        echo "Commands:"
        echo "  deploy   - 🚀 Full deployment (build + deploy + test)"
        echo "  test     - 🧪 Test API endpoints"
        echo "  status   - 📊 Show system status"
        echo "  services - 🌐 Show service URLs and start access"
        echo "  ports    - 🔌 Start port-forwards for all services"
        echo "  logs     - 📋 Show service logs"
        echo "  cleanup  - 🧹 Remove all resources"
        echo "  help     - ❓ Show this help"
        echo ""
        echo "Examples:"
        echo "  ./ai-quality.sh deploy    # Deploy everything"
        echo "  ./ai-quality.sh test      # Test API"
        echo "  ./ai-quality.sh services  # Show all service URLs"
        echo "  ./ai-quality.sh ports     # Start all port-forwards"
        echo "  ./ai-quality.sh cleanup   # Clean up"
        ;;
esac
