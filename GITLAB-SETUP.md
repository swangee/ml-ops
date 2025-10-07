## 🔧 GitLab Variables Setup Guide

### **ВАЖЛИВО: Для демонстрації використовуємо mock підхід**

Оскільки minikube працює локально і недоступний з GitLab Runner, для демонстрації CI/CD використовуємо mock variables:

### **1. Settings → CI/CD → Variables**

Додати наступні змінні:

#### **KUBECONFIG_FILE** (File type)
```yaml
apiVersion: v1
clusters: []
contexts: []
current-context: ""
kind: Config
users: []
```
(Mock kubeconfig для демонстрації)

#### **ARGOCD_SERVER** (Variable)
```
localhost:8080
```

#### **ARGOCD_USERNAME** (Variable) 
```
admin
```

#### **ARGOCD_PASSWORD** (Masked)
```
mock-password
```

#### **CI_REGISTRY_PASSWORD** (Masked)
```
[Your GitLab Personal Access Token]
```

### **2. Personal Access Token Creation**
1. **Settings → Access Tokens**
2. **Create personal access token**
3. Scopes: `write_registry`, `read_registry`, `api`
4. Copy token → use as `CI_REGISTRY_PASSWORD`

### **3. Pipeline Trigger Token**
1. **Settings → CI/CD → Pipeline triggers** 
2. **Add trigger** 
3. Copy token for webhook usage

### **4. Demo Pipeline Test**
1. **CI/CD → Pipelines → Run pipeline**
2. Variables:
   - `MANUAL_RETRAIN = true`
3. **Run pipeline**

### **5. Expected Demo Flow**
- ✅ `retrain-model` stage - generates mock model
- ⚠️ `build-image` stage - might fail on Docker registry push (expected)  
- ⚠️ `deploy-update` stage - will fail on ArgoCD connection (expected)

### **6. Success Criteria for Demo**
- Pipeline starts successfully ✅
- Training stage completes ✅  
- Docker build process initiates ✅
- Logs show proper workflow ✅

---

**Для production** потрібен був би справжній Kubernetes cluster з публічним доступом (GKE, EKS, AKS).
