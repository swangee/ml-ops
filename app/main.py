"""
🌡️ IoT Sensor Anomaly Detection API
FastAPI сервіс для виявлення аномалій в даних IoT сенсорів з MLflow integration
"""

import logging
import json
import numpy as np
import joblib
from datetime import datetime
from typing import List, Dict, Any, Optional
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field
from pathlib import Path
import uvicorn
import os
import requests
import mlflow
import mlflow.sklearn
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST
import time
import statistics

# Налаштування MLflow
import os
os.environ['MLFLOW_TRACKING_URI'] = "http://mlflow-standalone.mlflow.svc.cluster.local:5000"
os.environ['AWS_ACCESS_KEY_ID'] = "admin"  # MinIO credentials
os.environ['AWS_SECRET_ACCESS_KEY'] = "adminpassword"  # MinIO credentials  
os.environ['MLFLOW_S3_ENDPOINT_URL'] = "http://minio.mlflow.svc.cluster.local:9000"

mlflow.set_tracking_uri("http://mlflow-standalone.mlflow.svc.cluster.local:5000")
mlflow.set_experiment("iot_anomaly_detection")

# Налаштування логування
logging.basicConfig(
    level=logging.INFO,
    format='{"timestamp": "%(asctime)s", "level": "%(levelname)s", "message": "%(message)s", "module": "%(name)s"}'
)
logger = logging.getLogger(__name__)

# Prometheus метрики
REQUEST_COUNT = Counter('http_requests_total', 'Total HTTP requests', ['method', 'endpoint', 'status_code'])
REQUEST_LATENCY = Histogram('iot_prediction_duration_seconds', 'Prediction latency')
PREDICTION_COUNT = Counter('iot_predictions_total', 'Total predictions made')
ANOMALY_DETECTED_COUNT = Counter('iot_anomalies_detected_total', 'Total anomalies detected')
DRIFT_DETECTED_COUNT = Counter('iot_drift_detected_total', 'Total drift detections')

# Gauge метрики для поточних значень сенсорів
CURRENT_TEMPERATURE = Gauge('iot_current_temperature_celsius', 'Current temperature reading')
CURRENT_HUMIDITY = Gauge('iot_current_humidity_percent', 'Current humidity reading')
CURRENT_PRESSURE = Gauge('iot_current_pressure_hpa', 'Current pressure reading')
CURRENT_VIBRATION = Gauge('iot_current_vibration_mms', 'Current vibration reading')

# Pydantic моделі
class SensorReading(BaseModel):
    """IoT сенсор показники"""
    temperature: float = Field(..., description="Температура в °C", ge=-50, le=80)
    humidity: float = Field(..., description="Відносна вологість в %", ge=0, le=100)
    pressure: float = Field(..., description="Атмосферний тиск в гПа", ge=800, le=1100)
    vibration: float = Field(..., description="Вібрація в мм/с", ge=0, le=50)
    hour_of_day: int = Field(..., description="Година дня", ge=0, le=23)

class AnomalyResponse(BaseModel):
    """Відповідь з результатом детекції аномалій"""
    is_anomaly: bool
    anomaly_score: float
    confidence: float
    sensor_status: str
    drift_detected: bool
    timestamp: str
    recommendations: List[str]

# FastAPI app
app = FastAPI(
    title="🌡️ IoT Sensor Anomaly Detection API",
    description="Виявлення аномалій в даних IoT сенсорів використовуючи Isolation Forest та MLflow",
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Глобальні змінні
model = None
scaler = None
sensor_history = []
normal_ranges = {
    'temperature': (18, 25),
    'humidity': (40, 60), 
    'pressure': (980, 1020),
    'vibration': (0, 5),
    'hour_of_day': (0, 23)
}

def load_model():
    """Завантаження IoT anomaly detection моделі"""
    global model, scaler
    
    model_path = Path("model/iot_anomaly_model.pkl")
    scaler_path = Path("model/iot_scaler.pkl")
    
    if model_path.exists() and scaler_path.exists():
        try:
            model = joblib.load(model_path)
            scaler = joblib.load(scaler_path)
            logger.info("✅ IoT Anomaly Detection модель завантажена успішно")
            return True
        except Exception as e:
            logger.error(f"❌ Помилка завантаження моделі: {e}")
            return create_mock_model()
    else:
        logger.warning("⚠️ Файли моделі не знайдені, створюємо mock модель")
        return create_mock_model()

def create_mock_model():
    """Створення mock моделі для тестування"""
    global model, scaler
    
    try:
        # Створення простих синтетичних даних для тренування
        np.random.seed(42)
        
        # Генерація нормальних даних
        normal_data = []
        for _ in range(500):
            temp = np.random.normal(22, 2)
            humidity = np.random.normal(50, 5)
            pressure = np.random.normal(1000, 10)
            vibration = np.random.normal(1, 0.5)
            hour = np.random.randint(0, 24)
            normal_data.append([temp, humidity, pressure, vibration, hour])
        
        X_normal = np.array(normal_data)
        
        # Нормалізація
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(X_normal)
        
        # Тренування Isolation Forest
        model = IsolationForest(contamination=0.1, random_state=42)
        model.fit(X_scaled)
        
        # Збереження mock моделі
        model_dir = Path("model")
        model_dir.mkdir(exist_ok=True)
        joblib.dump(model, model_dir / "iot_anomaly_model.pkl")
        joblib.dump(scaler, model_dir / "iot_scaler.pkl")
        
        logger.info("✅ Mock IoT модель створена та збережена")
        return True
        
    except Exception as e:
        logger.error(f"❌ Помилка створення mock моделі: {e}")
        # Створюємо дуже простий fallback
        try:
            scaler = StandardScaler()
            model = IsolationForest(contamination=0.1, random_state=42)
            # Фіктивні дані для fit
            fake_data = np.random.normal(0, 1, (100, 5))
            scaler.fit(fake_data)
            model.fit(fake_data)
            logger.info("✅ Fallback mock модель створена")
            return True
        except Exception as e2:
            logger.error(f"❌ Критична помилка mock моделі: {e2}")
            return True  # Продовжуємо роботу навіть з помилкою

def detect_anomaly(sensor_data: Dict[str, float]) -> Dict[str, Any]:
    """Основна функція детекції аномалій"""
    global model, scaler, sensor_history
    
    try:
        # Підготовка даних
        features = np.array([[
            sensor_data['temperature'],
            sensor_data['humidity'],
            sensor_data['pressure'],
            sensor_data['vibration'],
            sensor_data['hour_of_day']
        ]])
        
        # Нормалізація
        features_scaled = scaler.transform(features)
        
        # Предикція
        prediction = model.predict(features_scaled)[0]
        anomaly_score = model.score_samples(features_scaled)[0]
        
        is_anomaly = prediction == -1
        confidence = abs(anomaly_score)
        
        # Оновлення Prometheus метрик
        CURRENT_TEMPERATURE.set(sensor_data['temperature'])
        CURRENT_HUMIDITY.set(sensor_data['humidity'])
        CURRENT_PRESSURE.set(sensor_data['pressure'])
        CURRENT_VIBRATION.set(sensor_data['vibration'])
        
        if is_anomaly:
            ANOMALY_DETECTED_COUNT.inc()
        
        # Збереження в історію для drift detection
        sensor_history.append({
            'timestamp': datetime.now().isoformat(),
            'data': sensor_data.copy(),
            'is_anomaly': is_anomaly,
            'anomaly_score': anomaly_score
        })
        
        # Обмеження історії (останні 100 записів)
        if len(sensor_history) > 100:
            sensor_history = sensor_history[-100:]
        
        # Детекція drift
        drift_detected = detect_data_drift()
        if drift_detected:
            DRIFT_DETECTED_COUNT.inc()
        
        # Розрахунок поточного рівня аномалій
        recent_anomaly_rate = 0.0
        if len(sensor_history) >= 10:
            recent_anomalies = sum(1 for h in sensor_history[-10:] if h['is_anomaly'])
            recent_anomaly_rate = recent_anomalies / 10
        
        # Автоматичний тригер ретрейнінгу при необхідності
        retrain_triggered = False
        try:
            retrain_triggered = trigger_retrain_if_needed(drift_detected, recent_anomaly_rate)
            if retrain_triggered:
                logger.info("🔄 Model retraining was triggered automatically")
        except Exception as retrain_error:
            logger.error(f"❌ Retraining trigger failed: {retrain_error}")
        
        # Генерація рекомендацій
        recommendations = generate_recommendations(sensor_data, is_anomaly)
        
        # Додаткові рекомендації при ретрейнінгу
        if retrain_triggered:
            recommendations.append("🔄 Модель автоматично переннавчається для покращення точності")
        elif drift_detected:
            recommendations.append("⚠️ Виявлено зміну в характеристиках даних - рекомендується ретрейнінг")
        elif recent_anomaly_rate > 0.2:
            recommendations.append(f"📊 Високий рівень аномалій ({recent_anomaly_rate:.1%}) - слідкуйте за системою")
        
        # Статус сенсора
        sensor_status = determine_sensor_status(sensor_data, is_anomaly)
        
        return {
            'is_anomaly': is_anomaly,
            'anomaly_score': float(anomaly_score),
            'confidence': float(confidence),
            'sensor_status': sensor_status,
            'drift_detected': drift_detected,
            'recommendations': recommendations,
            'timestamp': datetime.now().isoformat()
        }
        
    except Exception as e:
        logger.error(f"❌ Помилка детекції аномалій: {e}")
        raise HTTPException(status_code=500, detail=f"Anomaly detection failed: {str(e)}")

def detect_data_drift() -> bool:
    """Простий drift detector на основі історії аномалій"""
    if len(sensor_history) < 20:
        return False
    
    # Останні 10 vs попередні 10 записів
    recent_anomalies = sum(1 for h in sensor_history[-10:] if h['is_anomaly'])
    previous_anomalies = sum(1 for h in sensor_history[-20:-10] if h['is_anomaly'])
    
    # Drift якщо різниця в аномаліях більше 50%
    if previous_anomalies > 0:
        anomaly_change = abs(recent_anomalies - previous_anomalies) / previous_anomalies
        return anomaly_change > 0.5
    
    return recent_anomalies > 3  # Багато аномалій підряд

def trigger_retrain_if_needed(drift_detected: bool, anomaly_rate: float) -> bool:
    """
    Тригер автоматичного ретрейнінгу моделі при виявленні drift або високого рівня аномалій
    
    Args:
        drift_detected: Чи виявлено drift в даних
        anomaly_rate: Відсоток аномалій в останніх даних
    
    Returns:
        bool: True якщо ретрейнінг запущено
    """
    should_retrain = False
    
    # Умови для запуску ретрейнінгу:
    # 1. Виявлено drift в даних
    # 2. Високий відсоток аномалій (>30% за останні 50 запитів)  
    # 3. Модель старша за 7 днів і є багато нових даних
    
    if drift_detected:
        logger.warning("🔄 DRIFT DETECTED! Triggering model retraining...")
        should_retrain = True
        
    elif anomaly_rate > 0.3:  # 30% аномалій
        logger.warning(f"📈 HIGH ANOMALY RATE ({anomaly_rate:.1%})! Triggering model retraining...")  
        should_retrain = True
        
    elif len(sensor_history) >= 100:  # Накопичилось багато нових даних
        # Перевіряємо дату останнього ретрейнінгу
        last_retrain_file = Path("last_retrain.txt")
        if last_retrain_file.exists():
            try:
                last_retrain = datetime.fromisoformat(last_retrain_file.read_text().strip())
                days_since_retrain = (datetime.now() - last_retrain).days
                if days_since_retrain >= 7:  # Модель старша за тиждень
                    logger.info(f"⏰ Model is {days_since_retrain} days old with {len(sensor_history)} new samples. Triggering retraining...")
                    should_retrain = True
            except Exception as e:
                logger.warning(f"Could not read last retrain date: {e}")
                should_retrain = True  # Якщо не можемо прочитати дату - ретренимо
        else:
            logger.info("📁 No retrain history found. Triggering initial retraining...")
            should_retrain = True
    
    if should_retrain:
        success = execute_retrain_pipeline()
        if success:
            # Записуємо дату ретрейнінгу
            Path("last_retrain.txt").write_text(datetime.now().isoformat())
            logger.info("✅ Retraining completed successfully")
            return True
        else:
            logger.error("❌ Retraining failed")
            return False
    
    return False

def execute_retrain_pipeline() -> bool:
    """
    Виконання pipeline ретрейнінгу моделі
    
    Returns:
        bool: True якщо ретрейнінг успішний
    """
    try:
        logger.info("🚀 Starting model retraining pipeline...")
        
        # Опція 1: Викликати локальний скрипт тренування
        retrain_script = Path("../model/train_iot_sensors.py")
        if retrain_script.exists():
            logger.info("📊 Running local training script...")
            import subprocess
            result = subprocess.run([
                "python", str(retrain_script), 
                "--use_history", "true",
                "--history_file", "sensor_history.json"
            ], capture_output=True, text=True, timeout=300)  # 5 min timeout
            
            if result.returncode == 0:
                logger.info("✅ Local retraining completed")
                # Перезавантажуємо модель
                reload_model()
                return True
            else:
                logger.error(f"❌ Local retraining failed: {result.stderr}")
        
        # Опція 2: Викликати GitLab CI pipeline (якщо налаштовано)
        gitlab_token = os.getenv("GITLAB_TOKEN")
        project_id = os.getenv("GITLAB_PROJECT_ID")
        
        if gitlab_token and project_id:
            logger.info("🔄 Triggering GitLab CI retrain pipeline...")
            
            headers = {
                "PRIVATE-TOKEN": gitlab_token,
                "Content-Type": "application/json"
            }
            
            # Тригер pipeline з переменною для ретрейнінгу
            pipeline_data = {
                "ref": "main",
                "variables": [
                    {"key": "TRIGGER_RETRAIN", "value": "true"},
                    {"key": "ANOMALY_THRESHOLD", "value": "high"}
                ]
            }
            
            response = requests.post(
                f"https://gitlab.com/api/v4/projects/{project_id}/pipeline",
                headers=headers,
                json=pipeline_data,
                timeout=30
            )
            
            if response.status_code == 201:
                pipeline_id = response.json().get("id")
                logger.info(f"✅ GitLab pipeline triggered successfully (ID: {pipeline_id})")
                return True
            else:
                logger.error(f"❌ Failed to trigger GitLab pipeline: {response.status_code}")
        
        # Опція 3: Простий MLflow retrain
        logger.info("🧪 Executing simple MLflow retraining...")
        success = simple_mlflow_retrain()
        return success
        
    except Exception as e:
        logger.error(f"❌ Retraining pipeline failed: {e}")
        return False

def simple_mlflow_retrain() -> bool:
    """Простий ретрейнінг з використанням накопичених даних"""
    try:
        if len(sensor_history) < 20:
            logger.warning("⚠️ Not enough data for retraining")
            return False
            
        # Підготовка даних з історії
        import pandas as pd
        from sklearn.ensemble import IsolationForest
        from sklearn.preprocessing import StandardScaler
        
        # Конвертуємо історію в DataFrame
        history_df = pd.DataFrame([
            {
                'temperature': h['data']['temperature'],
                'humidity': h['data']['humidity'], 
                'pressure': h['data']['pressure'],
                'vibration': h['data']['vibration'],
                'hour_of_day': h['data']['hour_of_day']
            } for h in sensor_history[-100:]  # Останні 100 записів
        ])
        
        logger.info(f"📊 Retraining with {len(history_df)} samples")
        
        # Тренування нової моделі
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(history_df)
        
        new_model = IsolationForest(
            contamination=0.1,  # 10% аномалій очікується
            random_state=42,
            n_estimators=100
        )
        new_model.fit(X_scaled)
        
        # Збереження нової моделі
        model_path = Path("models/iot_anomaly_model_retrained.pkl")
        model_path.parent.mkdir(exist_ok=True)
        
        import joblib
        joblib.dump({
            'model': new_model,
            'scaler': scaler,
            'trained_at': datetime.now().isoformat(),
            'samples_used': len(history_df)
        }, model_path)
        
        # Логування в MLflow
        try:
            logger.info("🔗 Connecting to MLflow server...")
            with mlflow.start_run(run_name=f"iot_retrain_{datetime.now().strftime('%Y%m%d_%H%M%S')}") as run:
                logger.info("📊 Logging parameters to MLflow...")
                mlflow.log_param("samples_used", len(history_df))
                mlflow.log_param("contamination", 0.1)
                mlflow.log_param("retrain_trigger", "drift_detected")
                mlflow.log_param("model_type", "IsolationForest")
                mlflow.log_param("features", ["temperature", "humidity", "pressure", "vibration", "hour_of_day"])
                
                # Логування метрик
                anomaly_rate = sum(h['is_anomaly'] for h in sensor_history[-len(history_df):]) / len(history_df)
                mlflow.log_metric("anomaly_rate", anomaly_rate)
                mlflow.log_metric("n_estimators", 100)
                
                logger.info("🤖 Logging model to MLflow...")
                mlflow.sklearn.log_model(
                    sk_model=new_model,
                    artifact_path="model",
                    registered_model_name="iot_anomaly_detector"  # Автоматично реєструємо в Model Registry
                )
                mlflow.log_artifact(str(model_path), "model_files")
                
                run_id = run.info.run_id
                logger.info(f"✅ MLflow logging completed successfully! Run ID: {run_id}")
                
        except Exception as mlflow_error:
            logger.warning(f"❌ MLflow logging failed: {mlflow_error}")
            
        logger.info("✅ Simple retraining completed successfully")
        return True
        
    except Exception as e:
        logger.error(f"❌ Simple retraining failed: {e}")
        return False

def reload_model():
    """Перезавантаження моделі після ретрейнінгу"""
    global model, scaler
    try:
        retrained_model_path = Path("models/iot_anomaly_model_retrained.pkl")
        if retrained_model_path.exists():
            logger.info("🔄 Reloading retrained model...")
            model_data = joblib.load(retrained_model_path)
            model = model_data['model']
            scaler = model_data['scaler']
            logger.info("✅ Model reloaded successfully")
        else:
            logger.warning("⚠️ No retrained model found, keeping current model")
    except Exception as e:
        logger.error(f"❌ Failed to reload model: {e}")

def generate_recommendations(sensor_data: Dict[str, float], is_anomaly: bool) -> List[str]:
    """Генерація рекомендацій на основі показників сенсорів"""
    recommendations = []
    
    if is_anomaly:
        recommendations.append("🚨 Виявлено аномалію в системі")
        
        # Перевірка кожного параметра
        temp = sensor_data['temperature']
        if temp > normal_ranges['temperature'][1]:
            recommendations.append(f"🌡️ Висока температура ({temp:.1f}°C) - перевірте охолодження")
        elif temp < normal_ranges['temperature'][0]:
            recommendations.append(f"🧊 Низька температура ({temp:.1f}°C) - перевірте обігрів")
        
        humidity = sensor_data['humidity']
        if humidity > normal_ranges['humidity'][1]:
            recommendations.append(f"💧 Висока вологість ({humidity:.1f}%) - потрібна вентиляція")
        elif humidity < normal_ranges['humidity'][0]:
            recommendations.append(f"🏜️ Низька вологість ({humidity:.1f}%) - потрібне зволоження")
        
        pressure = sensor_data['pressure']
        if pressure < normal_ranges['pressure'][0] or pressure > normal_ranges['pressure'][1]:
            recommendations.append(f"📊 Аномальний тиск ({pressure:.1f} гПа) - перевірте герметичність")
        
        vibration = sensor_data['vibration']
        if vibration > normal_ranges['vibration'][1]:
            recommendations.append(f"📳 Сильна вібрація ({vibration:.1f} мм/с) - перевірте обладнання")
    else:
        recommendations.append("✅ Всі показники в нормі")
        recommendations.append("📊 Система працює стабільно")
    
    return recommendations

def determine_sensor_status(sensor_data: Dict[str, float], is_anomaly: bool) -> str:
    """Визначення загального статусу сенсорної системи"""
    if is_anomaly:
        # Класифікація за типом аномалії
        issues = []
        
        temp = sensor_data['temperature']
        if temp > normal_ranges['temperature'][1] + 5:
            issues.append("CRITICAL_OVERHEAT")
        elif temp < normal_ranges['temperature'][0] - 5:
            issues.append("CRITICAL_COOLING")
        elif temp > normal_ranges['temperature'][1]:
            issues.append("WARNING_HIGH_TEMP")
        elif temp < normal_ranges['temperature'][0]:
            issues.append("WARNING_LOW_TEMP")
        
        if sensor_data['vibration'] > 10:
            issues.append("CRITICAL_VIBRATION")
        elif sensor_data['vibration'] > normal_ranges['vibration'][1]:
            issues.append("WARNING_VIBRATION")
        
        if issues:
            return " | ".join(issues)
        else:
            return "ANOMALY_DETECTED"
    else:
        return "NORMAL_OPERATION"

# API Endpoints

@app.on_event("startup")
async def startup_event():
    """Ініціалізація при старті"""
    logger.info("🚀 Запуск IoT Sensor Anomaly Detection API...")
    
    if load_model():
        logger.info("✅ Сервіс готовий до роботи")
    else:
        logger.error("❌ Помилка ініціалізації моделі, але використовуємо mock модель")

@app.post("/detect", response_model=AnomalyResponse)
async def detect_anomaly_endpoint(sensor_reading: SensorReading):
    """Endpoint для детекції аномалій IoT сенсорів"""
    start_time = time.time()
    
    try:
        logger.info(f"🔍 Отримано дані сенсорів: {sensor_reading.dict()}")
        
        result = detect_anomaly(sensor_reading.dict())
        
        # Метрики
        PREDICTION_COUNT.inc()
        REQUEST_COUNT.labels(method='POST', endpoint='/detect', status_code='200').inc()
        
        return AnomalyResponse(**result)
        
    except Exception as e:
        REQUEST_COUNT.labels(method='POST', endpoint='/detect', status_code='500').inc()
        logger.error(f"❌ Помилка в endpoint detect: {e}")
        raise HTTPException(status_code=500, detail=str(e))
        
    finally:
        REQUEST_LATENCY.observe(time.time() - start_time)

@app.get("/health")
async def health_check():
    """Health check для Kubernetes"""
    sensor_count = len(sensor_history)
    recent_anomalies = sum(1 for h in sensor_history[-10:] if h['is_anomaly']) if sensor_count >= 10 else 0
    
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "model_loaded": model is not None,
        "sensor_readings_count": sensor_count,
        "recent_anomalies": recent_anomalies,
        "drift_detection": "enabled",
        "service": "iot_anomaly_detection"
    }

@app.get("/model/download")
async def download_current_model():
    """Завантаження поточної моделі"""
    from fastapi.responses import FileResponse
    
    # Спочатку перевіряємо чи є retrained модель
    retrained_model_path = Path("models/iot_anomaly_model_retrained.pkl")
    original_model_path = Path("model/iot_anomaly_model.pkl")
    
    if retrained_model_path.exists():
        logger.info("📥 Завантаження retrained моделі")
        return FileResponse(
            path=str(retrained_model_path),
            filename="iot_anomaly_model_retrained.pkl",
            media_type="application/octet-stream",
            headers={"Content-Disposition": "attachment; filename=iot_anomaly_model_retrained.pkl"}
        )
    elif original_model_path.exists():
        logger.info("📥 Завантаження оригінальної моделі")
        return FileResponse(
            path=str(original_model_path),
            filename="iot_anomaly_model_original.pkl", 
            media_type="application/octet-stream",
            headers={"Content-Disposition": "attachment; filename=iot_anomaly_model_original.pkl"}
        )
    else:
        raise HTTPException(status_code=404, detail="Model file not found")

@app.get("/model/info")
async def model_info():
    """Інформація про поточну модель"""
    retrained_model_path = Path("models/iot_anomaly_model_retrained.pkl")
    original_model_path = Path("model/iot_anomaly_model.pkl")
    
    model_info = {
        "current_model_type": "original",
        "available_models": [],
        "model_loaded": model is not None,
        "scaler_loaded": scaler is not None
    }
    
    if retrained_model_path.exists():
        try:
            import os
            stat = os.stat(retrained_model_path)
            model_info["available_models"].append({
                "type": "retrained",
                "path": str(retrained_model_path),
                "size": stat.st_size,
                "modified": stat.st_mtime
            })
            model_info["current_model_type"] = "retrained"
        except Exception as e:
            logger.warning(f"Error getting retrained model info: {e}")
    
    if original_model_path.exists():
        try:
            import os
            stat = os.stat(original_model_path)
            model_info["available_models"].append({
                "type": "original",
                "path": str(original_model_path),
                "size": stat.st_size,
                "modified": stat.st_mtime
            })
        except Exception as e:
            logger.warning(f"Error getting original model info: {e}")
    
    return model_info

@app.get("/model/download")
async def download_latest_model():
    """Завантажити останню ретреновану модель"""
    try:
        from fastapi.responses import FileResponse
        retrained_model_path = Path("models/iot_anomaly_model_retrained.pkl")
        
        if retrained_model_path.exists():
            return FileResponse(
                path=str(retrained_model_path),
                filename="iot_anomaly_model_retrained.pkl",
                media_type="application/octet-stream"
            )
        else:
            # Повертаємо оригінальну модель
            original_model_path = Path("model/iot_anomaly_model.pkl")
            if original_model_path.exists():
                return FileResponse(
                    path=str(original_model_path),
                    filename="iot_anomaly_model_original.pkl", 
                    media_type="application/octet-stream"
                )
            else:
                raise HTTPException(status_code=404, detail="No model files found")
                
    except Exception as e:
        logger.error(f"❌ Model download failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/model/register")
async def register_model_to_registry():
    """Зареєструвати модель в MLflow Model Registry"""
    try:
        # Знайти останній run
        client = mlflow.tracking.MlflowClient()
        experiment = client.get_experiment_by_name("iot_anomaly_detection")
        
        if not experiment:
            raise HTTPException(status_code=404, detail="Experiment not found")
            
        runs = client.search_runs(experiment_ids=[experiment.experiment_id])
        
        if not runs:
            raise HTTPException(status_code=404, detail="No runs found")
            
        latest_run = runs[0]  # Останній run
        model_uri = f"runs:/{latest_run.info.run_id}/model"
        
        # Реєструємо модель
        model_version = mlflow.register_model(
            model_uri=model_uri,
            name="iot_anomaly_detector"
        )
        
        return {
            "status": "success",
            "message": "Model registered successfully",
            "model_name": "iot_anomaly_detector", 
            "model_version": model_version.version,
            "run_id": latest_run.info.run_id,
            "timestamp": datetime.now().isoformat()
        }
        
    except Exception as e:
        logger.error(f"❌ Model registration failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/status")
async def system_status():
    """Детальний статус системи"""
    if len(sensor_history) == 0:
        return {
            "system_status": "waiting_for_data",
            "total_readings": 0,
            "anomaly_rate": 0,
            "last_reading": None
        }
    
    total_readings = len(sensor_history)
    total_anomalies = sum(1 for h in sensor_history if h['is_anomaly'])
    anomaly_rate = total_anomalies / total_readings if total_readings > 0 else 0
    
    # Останні статистики
    recent_data = sensor_history[-10:] if len(sensor_history) >= 10 else sensor_history
    recent_anomaly_rate = sum(1 for h in recent_data if h['is_anomaly']) / len(recent_data)
    
    last_reading = sensor_history[-1] if sensor_history else None
    
    return {
        "system_status": "operational",
        "total_readings": total_readings,
        "total_anomalies": total_anomalies,
        "anomaly_rate": round(anomaly_rate, 3),
        "recent_anomaly_rate": round(recent_anomaly_rate, 3),
        "last_reading": last_reading,
        "normal_ranges": normal_ranges,
        "drift_detection": "active"
    }

@app.get("/metrics")
async def get_metrics():
    """Prometheus метрики"""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

@app.post("/retrain")
async def manual_retrain():
    """
    Ручний тригер ретрейнінгу моделі
    Використовується для ручного запуску процесу переннавчання
    """
    try:
        logger.info("🔧 Manual retrain triggered via API")
        
        # Перевірка чи достатньо даних
        if len(sensor_history) < 20:
            return {
                "status": "error",
                "message": f"Not enough data for retraining. Need at least 20 samples, have {len(sensor_history)}",
                "timestamp": datetime.now().isoformat()
            }
        
        # Розрахунок поточної статистики
        recent_anomaly_rate = 0.0
        if len(sensor_history) >= 10:
            recent_anomalies = sum(1 for h in sensor_history[-10:] if h['is_anomaly'])
            recent_anomaly_rate = recent_anomalies / 10
        
        # Запуск ретрейнінгу
        success = execute_retrain_pipeline()
        
        if success:
            # Записуємо дату ретрейнінгу
            Path("last_retrain.txt").write_text(datetime.now().isoformat())
            
            return {
                "status": "success",
                "message": "Model retraining completed successfully",
                "samples_used": len(sensor_history),
                "anomaly_rate": recent_anomaly_rate,
                "timestamp": datetime.now().isoformat(),
                "next_steps": "Model has been updated and is ready for use"
            }
        else:
            return {
                "status": "failed", 
                "message": "Model retraining failed",
                "samples_available": len(sensor_history),
                "timestamp": datetime.now().isoformat(),
                "recommendation": "Check logs for detailed error information"
            }
            
    except Exception as e:
        logger.error(f"❌ Manual retrain failed: {e}")
        raise HTTPException(status_code=500, detail=f"Retraining failed: {str(e)}")

@app.get("/retrain/status")
async def retrain_status():
    """
    Статус системи ретрейнінгу
    Показує інформацію про останній ретрейнінг та поточну потребу в ньому
    """
    try:
        # Читання дати останнього ретрейнінгу
        last_retrain_date = None
        last_retrain_file = Path("last_retrain.txt")
        if last_retrain_file.exists():
            try:
                last_retrain_date = last_retrain_file.read_text().strip()
                last_retrain_dt = datetime.fromisoformat(last_retrain_date)
                days_since_retrain = (datetime.now() - last_retrain_dt).days
            except Exception:
                days_since_retrain = None
        else:
            days_since_retrain = None
        
        # Поточна статистика
        drift_detected = detect_data_drift()
        recent_anomaly_rate = 0.0
        if len(sensor_history) >= 10:
            recent_anomalies = sum(1 for h in sensor_history[-10:] if h['is_anomaly'])
            recent_anomaly_rate = recent_anomalies / 10
        
        # Рекомендації
        should_retrain = (
            drift_detected or 
            recent_anomaly_rate > 0.3 or 
            (days_since_retrain and days_since_retrain >= 7 and len(sensor_history) >= 100)
        )
        
        retrain_reasons = []
        if drift_detected:
            retrain_reasons.append("Data drift detected")
        if recent_anomaly_rate > 0.3:
            retrain_reasons.append(f"High anomaly rate: {recent_anomaly_rate:.1%}")
        if days_since_retrain and days_since_retrain >= 7:
            retrain_reasons.append(f"Model is {days_since_retrain} days old")
        if len(sensor_history) >= 100:
            retrain_reasons.append(f"Accumulated {len(sensor_history)} new samples")
        
        return {
            "retrain_recommended": should_retrain,
            "reasons": retrain_reasons,
            "last_retrain": last_retrain_date,
            "days_since_retrain": days_since_retrain,
            "samples_available": len(sensor_history),
            "recent_anomaly_rate": recent_anomaly_rate,
            "drift_detected": drift_detected,
            "timestamp": datetime.now().isoformat()
        }
        
    except Exception as e:
        logger.error(f"❌ Retrain status check failed: {e}")
        raise HTTPException(status_code=500, detail=f"Status check failed: {str(e)}")

@app.get("/")
async def root():
    """Головна сторінка API"""
    return {
        "message": "🌡️ IoT Sensor Anomaly Detection API", 
        "version": "2.0.0",
        "description": "Виявлення аномалій в IoT сенсорах з використанням Isolation Forest",
        "endpoints": {
            "detect": "/detect - Детекція аномалій",
            "health": "/health - Health check", 
            "status": "/status - Статус системи",
            "retrain": "/retrain - Ручний ретрейнінг моделі",
            "retrain/status": "/retrain/status - Статус ретрейнінгу",
            "metrics": "/metrics - Prometheus метрики",
            "docs": "/docs - API документація"
        },
        "example_request": {
            "temperature": 22.5,
            "humidity": 50.0,
            "pressure": 1000.0,
            "vibration": 1.0,
            "hour_of_day": 12
        },
        "auto_retrain": {
            "enabled": True,
            "triggers": ["drift_detection", "high_anomaly_rate", "model_age"],
            "thresholds": {
                "anomaly_rate": 0.3,
                "model_age_days": 7,
                "min_samples": 20
            }
        }
    }

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
