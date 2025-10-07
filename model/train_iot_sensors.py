"""
🌡️ IoT Sensor Anomaly Detection Model Training
Детектує аномалії в даних IoT сенсорів (температура, вологість, тиск, вібрація)
"""

import pandas as pd
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report, confusion_matrix
import joblib
import json
import mlflow
import mlflow.sklearn
from pathlib import Path
from datetime import datetime, timedelta
import logging

# Налаштування логування
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class IoTAnomalyDetector:
    def __init__(self):
        self.model = None
        self.scaler = StandardScaler()
        self.feature_names = ['temperature', 'humidity', 'pressure', 'vibration', 'hour_of_day']
        self.normal_ranges = {
            'temperature': (18, 25),    # °C для серверної кімнати
            'humidity': (40, 60),       # % відносна вологість
            'pressure': (980, 1020),    # гПа атмосферний тиск
            'vibration': (0, 5),        # мм/с вібрація обладнання
            'hour_of_day': (0, 23)      # година дня
        }
    
    def generate_synthetic_data(self, n_samples=1000, anomaly_rate=0.1):
        """Генерує синтетичні дані IoT сенсорів"""
        logger.info(f"🔄 Генерація {n_samples} зразків даних IoT сенсорів...")
        
        np.random.seed(42)
        n_anomalies = int(n_samples * anomaly_rate)
        n_normal = n_samples - n_anomalies
        
        # Нормальні дані
        normal_data = []
        for _ in range(n_normal):
            # Нормальні показники з невеликими коливаннями
            temp = np.random.normal(22, 2)      # 22°C ± 2
            humidity = np.random.normal(50, 5)   # 50% ± 5%
            pressure = np.random.normal(1000, 10) # 1000 гПа ± 10
            vibration = np.random.normal(1, 0.5)  # 1 мм/с ± 0.5
            hour = np.random.randint(0, 24)       # Будь-яка година
            
            normal_data.append([temp, humidity, pressure, vibration, hour, 0])  # 0 = normal
        
        # Аномальні дані
        anomaly_data = []
        for _ in range(n_anomalies):
            # Різні типи аномалій
            anomaly_type = np.random.choice(['temperature', 'humidity', 'pressure', 'vibration', 'combined'])
            
            if anomaly_type == 'temperature':
                temp = np.random.choice([np.random.normal(35, 3), np.random.normal(5, 2)])  # Перегрів або заморожування
                humidity = np.random.normal(50, 5)
                pressure = np.random.normal(1000, 10)
                vibration = np.random.normal(1, 0.5)
            elif anomaly_type == 'humidity':
                temp = np.random.normal(22, 2)
                humidity = np.random.choice([np.random.normal(85, 5), np.random.normal(15, 3)])  # Висока/низька вологість
                pressure = np.random.normal(1000, 10)
                vibration = np.random.normal(1, 0.5)
            elif anomaly_type == 'pressure':
                temp = np.random.normal(22, 2)
                humidity = np.random.normal(50, 5)
                pressure = np.random.choice([np.random.normal(950, 10), np.random.normal(1050, 10)])  # Аномальний тиск
                vibration = np.random.normal(1, 0.5)
            elif anomaly_type == 'vibration':
                temp = np.random.normal(22, 2)
                humidity = np.random.normal(50, 5)
                pressure = np.random.normal(1000, 10)
                vibration = np.random.normal(15, 5)  # Сильна вібрація
            else:  # combined anomaly
                temp = np.random.normal(35, 3)       # Перегрів
                humidity = np.random.normal(85, 5)   # Висока вологість
                pressure = np.random.normal(950, 10) # Низький тиск
                vibration = np.random.normal(10, 3)  # Висока вібрація
            
            hour = np.random.randint(0, 24)
            anomaly_data.append([temp, humidity, pressure, vibration, hour, 1])  # 1 = anomaly
        
        # Об'єднання даних
        all_data = normal_data + anomaly_data
        np.random.shuffle(all_data)
        
        # Створення DataFrame
        df = pd.DataFrame(all_data, columns=self.feature_names + ['label'])
        
        logger.info(f"✅ Створено датасет:")
        logger.info(f"   📊 Загальна кількість: {len(df)}")
        logger.info(f"   ✅ Нормальні: {len(df[df.label == 0])}")
        logger.info(f"   🚨 Аномалії: {len(df[df.label == 1])}")
        logger.info(f"   📈 Відсоток аномалій: {len(df[df.label == 1])/len(df)*100:.1f}%")
        
        return df
    
    def train_model(self, df):
        """Тренування Isolation Forest моделі"""
        logger.info("🤖 Тренування Isolation Forest моделі...")
        
        # Підготовка даних
        X = df[self.feature_names].values
        y = df['label'].values
        
        # Розділення на train/test
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, random_state=42, stratify=y
        )
        
        # Нормалізація даних
        X_train_scaled = self.scaler.fit_transform(X_train)
        X_test_scaled = self.scaler.transform(X_test)
        
        # Isolation Forest тренується тільки на нормальних даних
        X_normal = X_train_scaled[y_train == 0]
        
        # Тренування моделі
        self.model = IsolationForest(
            contamination=0.1,      # Очікуваний відсоток аномалій
            random_state=42,
            n_estimators=100
        )
        
        self.model.fit(X_normal)
        
        # Оцінка на тестовій вибірці
        y_pred_train = self.model.predict(X_train_scaled)
        y_pred_test = self.model.predict(X_test_scaled)
        
        # Перетворення -1/1 в 0/1 для аномалій
        y_pred_train_binary = np.where(y_pred_train == -1, 1, 0)
        y_pred_test_binary = np.where(y_pred_test == -1, 1, 0)
        
        # Метрики
        train_accuracy = np.mean(y_pred_train_binary == y_train)
        test_accuracy = np.mean(y_pred_test_binary == y_test)
        
        logger.info(f"📈 Результати тренування:")
        logger.info(f"   🎯 Точність на тренувальній вибірці: {train_accuracy:.3f}")
        logger.info(f"   🎯 Точність на тестовій вибірці: {test_accuracy:.3f}")
        
        # Детальний звіт
        logger.info("\n📊 Детальний звіт по тестовій вибірці:")
        print(classification_report(y_test, y_pred_test_binary, target_names=['Normal', 'Anomaly']))
        
        return {
            'train_accuracy': train_accuracy,
            'test_accuracy': test_accuracy,
            'confusion_matrix': confusion_matrix(y_test, y_pred_test_binary).tolist(),
            'n_train_samples': len(X_train),
            'n_test_samples': len(X_test)
        }
    
    def save_model(self, metrics):
        """Збереження моделі та метаданих"""
        model_dir = Path("model")
        model_dir.mkdir(exist_ok=True)
        
        # Збереження моделі та скейлера
        joblib.dump(self.model, model_dir / "iot_anomaly_model.pkl")
        joblib.dump(self.scaler, model_dir / "iot_scaler.pkl")
        
        # Метадані
        metadata = {
            "model_type": "iot_anomaly_detection",
            "algorithm": "isolation_forest", 
            "features": self.feature_names,
            "normal_ranges": self.normal_ranges,
            "train_accuracy": metrics['train_accuracy'],
            "test_accuracy": metrics['test_accuracy'],
            "confusion_matrix": metrics['confusion_matrix'],
            "created_at": datetime.now().isoformat(),
            "description": "IoT sensor anomaly detection using Isolation Forest"
        }
        
        with open(model_dir / "iot_metadata.json", "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)
        
        logger.info("💾 Модель збережена:")
        logger.info(f"   🤖 Модель: {model_dir}/iot_anomaly_model.pkl")
        logger.info(f"   📏 Скейлер: {model_dir}/iot_scaler.pkl")
        logger.info(f"   📄 Метадані: {model_dir}/iot_metadata.json")
    
    def mlflow_tracking(self, df, metrics):
        """MLflow tracking експеримента"""
        with mlflow.start_run():
            # Логування параметрів
            mlflow.log_param("model_type", "isolation_forest")
            mlflow.log_param("contamination", 0.1)
            mlflow.log_param("n_estimators", 100)
            mlflow.log_param("n_samples", len(df))
            mlflow.log_param("anomaly_rate", len(df[df.label == 1]) / len(df))
            
            # Логування метрик
            mlflow.log_metric("train_accuracy", metrics['train_accuracy'])
            mlflow.log_metric("test_accuracy", metrics['test_accuracy'])
            
            # Логування моделі
            mlflow.sklearn.log_model(self.model, "iot_anomaly_model")
            
            # Логування артефактів
            mlflow.log_artifact("model/iot_anomaly_model.pkl")
            mlflow.log_artifact("model/iot_scaler.pkl") 
            mlflow.log_artifact("model/iot_metadata.json")
            
            logger.info("📊 MLflow tracking завершено")
    
    def test_predictions(self):
        """Тестування моделі з різними сценаріями"""
        logger.info("\n🧪 Тестування моделі:")
        
        test_cases = [
            # [temp, humidity, pressure, vibration, hour] -> expected
            ([22, 50, 1000, 1, 12], "Normal"),           # Нормальні умови
            ([45, 50, 1000, 1, 12], "Anomaly"),          # Перегрів
            ([22, 90, 1000, 1, 12], "Anomaly"),          # Висока вологість  
            ([22, 50, 950, 1, 12], "Anomaly"),           # Низький тиск
            ([22, 50, 1000, 20, 12], "Anomaly"),         # Сильна вібрація
            ([35, 85, 950, 15, 12], "Anomaly"),          # Множинні аномалії
            ([20, 45, 1005, 0.5, 15], "Normal"),         # Нормальні умови 2
        ]
        
        for i, (features, expected) in enumerate(test_cases, 1):
            features_scaled = self.scaler.transform([features])
            prediction = self.model.predict(features_scaled)[0]
            anomaly_score = self.model.score_samples(features_scaled)[0]
            
            is_anomaly = prediction == -1
            result = "Anomaly" if is_anomaly else "Normal"
            confidence = abs(anomaly_score)
            
            status = "✅" if result == expected else "❌"
            logger.info(f"   {status} Test {i}: {features}")
            logger.info(f"      Prediction: {result} (expected: {expected})")
            logger.info(f"      Anomaly Score: {anomaly_score:.3f}, Confidence: {confidence:.3f}")

def main():
    """Основна функція тренування"""
    logger.info("🌡️ Запуск тренування IoT Anomaly Detection моделі...")
    
    # Ініціалізація детектора
    detector = IoTAnomalyDetector()
    
    # Генерація даних
    df = detector.generate_synthetic_data(n_samples=2000, anomaly_rate=0.15)
    
    # Тренування моделі
    metrics = detector.train_model(df)
    
    # Збереження моделі
    detector.save_model(metrics)
    
    # MLflow tracking
    try:
        detector.mlflow_tracking(df, metrics)
    except Exception as e:
        logger.warning(f"MLflow tracking failed: {e}")
    
    # Тестування
    detector.test_predictions()
    
    logger.info("🎉 Тренування IoT Anomaly Detection моделі завершено!")

if __name__ == "__main__":
    main()
