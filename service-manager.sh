#!/bin/bash

# 🛑 AI Quality IoT - Service Management Script
# Управління сервісами: запуск, зупинка, перезапуск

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

print_header() {
    echo -e "${BLUE}"
    echo "================================================"
    echo "🔧 AI Quality IoT Service Manager - $1"
    echo "================================================"
    echo -e "${NC}"
}

stop_all_services() {
    print_header "STOP SERVICES"
    
    echo -e "${YELLOW}🛑 Stopping all services...${NC}"
    
    # Stop port-forwards
    echo -e "${BLUE}🔌 Stopping port-forwards...${NC}"
    pkill -f "kubectl.*port-forward" 2>/dev/null || true
    echo -e "${GREEN}✅ Port-forwards stopped${NC}"
    
    # Scale down deployments 
    echo -e "${BLUE}📦 Scaling down deployments...${NC}"
    kubectl scale deployment $PROJECT_NAME --replicas=0 -n $NAMESPACE 2>/dev/null || true
    echo -e "${GREEN}✅ IoT API scaled down${NC}"
    
    # Optional: Stop monitoring
    if kubectl get namespace monitoring 2>/dev/null; then
        echo -e "${BLUE}📊 Scaling down monitoring...${NC}"
        kubectl scale deployment -l app.kubernetes.io/name=prometheus --replicas=0 -n monitoring 2>/dev/null || true
        kubectl scale deployment -l app.kubernetes.io/name=grafana --replicas=0 -n monitoring 2>/dev/null || true
        echo -e "${GREEN}✅ Monitoring scaled down${NC}"
    fi
    
    echo -e "${GREEN}🎉 All services stopped!${NC}"
}

start_all_services() {
    print_header "START SERVICES"
    
    echo -e "${YELLOW}🚀 Starting all services...${NC}"
    
    # Scale up main deployment
    echo -e "${BLUE}📦 Scaling up IoT API...${NC}"
    kubectl scale deployment $PROJECT_NAME --replicas=2 -n $NAMESPACE
    
    # Wait for pods to be ready
    echo -e "${BLUE}⏳ Waiting for pods to be ready...${NC}"
    kubectl wait --for=condition=ready pod -l app=$PROJECT_NAME -n $NAMESPACE --timeout=300s
    
    # Optional: Start monitoring
    if kubectl get namespace monitoring 2>/dev/null; then
        echo -e "${BLUE}📊 Scaling up monitoring...${NC}"
        kubectl scale deployment -l app.kubernetes.io/name=prometheus --replicas=1 -n monitoring 2>/dev/null || true
        kubectl scale deployment -l app.kubernetes.io/name=grafana --replicas=1 -n monitoring 2>/dev/null || true
    fi
    
    echo -e "${GREEN}✅ IoT API started (2 replicas)${NC}"
    echo -e "${GREEN}🎉 Services are ready!${NC}"
    
    # Show status
    echo ""
    echo -e "${BLUE}📊 Current Status:${NC}"
    kubectl get pods -n $NAMESPACE
}

restart_services() {
    print_header "RESTART SERVICES"
    
    echo -e "${YELLOW}🔄 Restarting services...${NC}"
    
    # Restart deployment
    kubectl rollout restart deployment/$PROJECT_NAME -n $NAMESPACE
    
    # Wait for rollout
    echo -e "${BLUE}⏳ Waiting for restart to complete...${NC}"
    kubectl rollout status deployment/$PROJECT_NAME -n $NAMESPACE --timeout=300s
    
    echo -e "${GREEN}✅ Services restarted successfully!${NC}"
    
    # Show status
    kubectl get pods -n $NAMESPACE
}

show_service_status() {
    print_header "SERVICE STATUS"
    
    echo -e "${BLUE}📊 IoT API Pods:${NC}"
    kubectl get pods -n $NAMESPACE -o wide
    echo ""
    
    echo -e "${BLUE}🌐 Services:${NC}"
    kubectl get services -n $NAMESPACE
    echo ""
    
    echo -e "${BLUE}🔌 Active Port-forwards:${NC}"
    if pgrep -f "kubectl.*port-forward" > /dev/null; then
        ps aux | grep "kubectl.*port-forward" | grep -v grep
    else
        echo "No active port-forwards"
    fi
    echo ""
    
    echo -e "${BLUE}💾 Resource Usage:${NC}"
    kubectl top pods -n $NAMESPACE 2>/dev/null || echo "Metrics not available"
}

cleanup_all() {
    print_header "CLEANUP"
    
    echo -e "${RED}🧹 Complete cleanup - this will DELETE everything!${NC}"
    read -p "Are you sure? (y/N): " -n 1 -r
    echo
    
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        echo -e "${YELLOW}🛑 Stopping all services...${NC}"
        stop_all_services
        
        echo -e "${YELLOW}🗑️ Deleting resources...${NC}"
        helm uninstall ai-quality-inference -n $NAMESPACE 2>/dev/null || true
        kubectl delete namespace $NAMESPACE 2>/dev/null || true
        kubectl delete namespace monitoring 2>/dev/null || true
        kubectl delete namespace argocd 2>/dev/null || true
        kubectl delete namespace mlflow 2>/dev/null || true
        
        echo -e "${GREEN}✅ Complete cleanup finished!${NC}"
    else
        echo -e "${YELLOW}Cleanup cancelled${NC}"
    fi
}

start_port_forwards() {
    print_header "PORT-FORWARDS"
    
    echo -e "${BLUE}🔌 Starting port-forwards...${NC}"
    
    # Kill existing
    pkill -f "kubectl.*port-forward" 2>/dev/null || true
    sleep 2
    
    # IoT API
    echo -e "${BLUE}🔧 IoT API: localhost:8000${NC}"
    kubectl port-forward service/$PROJECT_NAME 8000:8000 -n $NAMESPACE >/dev/null 2>&1 &
    
    # Prometheus (if exists)
    if kubectl get service -n monitoring prometheus-server 2>/dev/null; then
        echo -e "${BLUE}📈 Prometheus: localhost:9090${NC}"
        kubectl port-forward service/prometheus-server 9090:80 -n monitoring >/dev/null 2>&1 &
    fi
    
    # Grafana (if exists)
    if kubectl get service -n monitoring grafana 2>/dev/null; then
        echo -e "${BLUE}📊 Grafana: localhost:3000${NC}"
        kubectl port-forward service/grafana 3000:80 -n monitoring >/dev/null 2>&1 &
    fi
    
    # ArgoCD (if exists)
    if kubectl get service -n argocd argocd-server 2>/dev/null; then
        echo -e "${BLUE}🚀 ArgoCD: localhost:8080${NC}"
        kubectl port-forward service/argocd-server 8080:443 -n argocd >/dev/null 2>&1 &
    fi
    
    # MLflow (if exists)
    if kubectl get service -n mlflow mlflow-standalone 2>/dev/null; then
        echo -e "${BLUE}🔬 MLflow: localhost:5000${NC}"
        kubectl port-forward service/mlflow-standalone 5000:5000 -n mlflow >/dev/null 2>&1 &
    fi
    
    # Loki (if exists)
    if kubectl get service -n monitoring loki 2>/dev/null; then
        echo -e "${BLUE}📋 Loki: localhost:3100${NC}"
        kubectl port-forward service/loki 3100:3100 -n monitoring >/dev/null 2>&1 &
    fi
    
    sleep 3
    echo -e "${GREEN}✅ Port-forwards started!${NC}"
    echo -e "${YELLOW}💡 Access services at localhost ports${NC}"
}

# Main logic
case "${1:-help}" in
    "stop")
        stop_all_services
        ;;
    
    "start")
        start_all_services
        ;;
        
    "restart") 
        restart_services
        ;;
        
    "status")
        show_service_status
        ;;
        
    "ports")
        start_port_forwards
        ;;
        
    "cleanup")
        cleanup_all
        ;;
        
    "help"|*)
        print_header "HELP"
        echo "Usage: ./service-manager.sh [command]"
        echo ""
        echo "Commands:"
        echo "  start    - 🚀 Start all services (scale up)"
        echo "  stop     - 🛑 Stop all services (scale down)" 
        echo "  restart  - 🔄 Restart services"
        echo "  status   - 📊 Show service status"
        echo "  ports    - 🔌 Start port-forwards" 
        echo "  cleanup  - 🧹 Complete cleanup (DELETE everything)"
        echo "  help     - ❓ Show this help"
        echo ""
        echo "Examples:"
        echo "  ./service-manager.sh stop      # Stop all services"
        echo "  ./service-manager.sh start     # Start all services"
        echo "  ./service-manager.sh restart   # Restart services"
        echo "  ./service-manager.sh ports     # Start port-forwards"
        ;;
esac
