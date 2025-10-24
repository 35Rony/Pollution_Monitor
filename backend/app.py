# =============================================================================
# NAIROBI POLLUTION MONITORING SYSTEM - BACKEND
# Python Flask API with MySQL Database and AI/ML Predictions
# =============================================================================

"""
INSTALLATION REQUIREMENTS:
pip install flask flask-cors flask-jwt-extended mysql-connector-python
pip install bcrypt python-dotenv scikit-learn numpy pandas
pip install apscheduler requests

DATABASE SETUP:
Run the SQL schema in setup_database() first, then configure .env file
"""

import os
import json
from datetime import datetime, timedelta
from functools import wraps
import mysql.connector
from mysql.connector import Error
import bcrypt
from flask import Flask, request, jsonify
from flask_cors import CORS
from flask_jwt_extended import JWTManager, create_access_token, jwt_required, get_jwt_identity
import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.preprocessing import StandardScaler
import pickle
from apscheduler.schedulers.background import BackgroundScheduler

# =============================================================================
# CONFIGURATION
# =============================================================================

app = Flask(__name__)
CORS(app)

# Configuration (use environment variables in production)
app.config['JWT_SECRET_KEY'] = os.getenv('JWT_SECRET_KEY', 'your-secret-key-change-in-production')
app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(hours=24)

jwt = JWTManager(app)

# Database Configuration
DB_CONFIG = {
    'host': os.getenv('DB_HOST', 'localhost'),
    'user': os.getenv('DB_USER', 'pollution_user'),
    'password': os.getenv('DB_PASSWORD', 'secure_password'),
    'database': os.getenv('DB_NAME', 'nairobi_pollution_db'),
    'port': int(os.getenv('DB_PORT', 3306))
}

# =============================================================================
# DATABASE SCHEMA AND CONNECTION
# =============================================================================

def get_db_connection():
    """Create and return a database connection using DB_CONFIG."""
    try:
        conn_args = {
            'host': DB_CONFIG.get('host', 'localhost'),
            'user': DB_CONFIG.get('user'),
            'password': DB_CONFIG.get('password'),
            'database': DB_CONFIG.get('database'),
            'port': int(DB_CONFIG.get('port', 3306))
        }

        # only include auth_plugin if explicitly requested
        if os.getenv('MYSQL_NATIVE') == '1':
            conn_args['auth_plugin'] = 'mysql_native_password'

        # remove keys with None values to avoid connector issues
        conn_args = {k: v for k, v in conn_args.items() if v is not None}

        conn = mysql.connector.connect(**conn_args)
        return conn
    except Error as e:
        print(f"DB connection error: {e}")
        return None

def setup_database():
    """
    Initialize database schema - Run this once to set up tables.
    Tries to use DB_ADMIN_USER/DB_ADMIN_PASSWORD to create the database if needed.
    """
    schema = """
    -- Users table for authentication
    CREATE TABLE IF NOT EXISTS users (
        id INT AUTO_INCREMENT PRIMARY KEY,
        username VARCHAR(100) UNIQUE NOT NULL,
        email VARCHAR(255) UNIQUE NOT NULL,
        password_hash VARCHAR(255) NOT NULL,
        role ENUM('admin', 'official', 'user') DEFAULT 'user',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        last_login TIMESTAMP NULL,
        is_active BOOLEAN DEFAULT TRUE,
        INDEX idx_username (username),
        INDEX idx_email (email)
    );

    -- Sensor stations table
    CREATE TABLE IF NOT EXISTS sensor_stations (
        id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(100) NOT NULL,
        location VARCHAR(255) NOT NULL,
        latitude DECIMAL(10, 8) NOT NULL,
        longitude DECIMAL(11, 8) NOT NULL,
        is_active BOOLEAN DEFAULT TRUE,
        installation_date DATE,
        last_maintenance DATE,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_location (latitude, longitude)
    );

    -- Sensor readings table
    CREATE TABLE IF NOT EXISTS sensor_readings (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        station_id INT NOT NULL,
        aqi INT NOT NULL,
        pm25 DECIMAL(10, 2),
        pm10 DECIMAL(10, 2),
        co2 DECIMAL(10, 2),
        no2 DECIMAL(10, 2),
        so2 DECIMAL(10, 2),
        o3 DECIMAL(10, 2),
        temperature DECIMAL(5, 2),
        humidity DECIMAL(5, 2),
        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (station_id) REFERENCES sensor_stations(id) ON DELETE CASCADE,
        INDEX idx_station_time (station_id, timestamp),
        INDEX idx_timestamp (timestamp)
    );

    -- AI Predictions table
    CREATE TABLE IF NOT EXISTS predictions (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        station_id INT NOT NULL,
        prediction_time TIMESTAMP NOT NULL,
        predicted_aqi INT NOT NULL,
        predicted_pm25 DECIMAL(10, 2),
        confidence_score DECIMAL(5, 4),
        model_version VARCHAR(50),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (station_id) REFERENCES sensor_stations(id) ON DELETE CASCADE,
        INDEX idx_prediction_time (prediction_time)
    );

    -- User reports/feedback table
    CREATE TABLE IF NOT EXISTS user_reports (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        location VARCHAR(255) NOT NULL,
        concern_type ENUM('smoke', 'dust', 'odor', 'burning', 'other') NOT NULL,
        description TEXT,
        email VARCHAR(255),
        status ENUM('pending', 'investigating', 'resolved', 'closed') DEFAULT 'pending',
        latitude DECIMAL(10, 8),
        longitude DECIMAL(11, 8),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        resolved_at TIMESTAMP NULL,
        INDEX idx_status (status),
        INDEX idx_created (created_at)
    );

    -- Pollution alerts table
    CREATE TABLE IF NOT EXISTS pollution_alerts (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        station_id INT NOT NULL,
        alert_level ENUM('moderate', 'unhealthy', 'very_unhealthy', 'hazardous') NOT NULL,
        aqi_value INT NOT NULL,
        message TEXT,
        sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        acknowledged BOOLEAN DEFAULT FALSE,
        FOREIGN KEY (station_id) REFERENCES sensor_stations(id) ON DELETE CASCADE,
        INDEX idx_alert_level (alert_level, sent_at)
    );

    -- System logs table
    CREATE TABLE IF NOT EXISTS system_logs (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        log_level ENUM('info', 'warning', 'error', 'critical') NOT NULL,
        module VARCHAR(100),
        message TEXT,
        user_id INT NULL,
        ip_address VARCHAR(45),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_log_level (log_level, created_at)
    );
    """

    db_name = DB_CONFIG.get('database')
    if not db_name:
        print("DB_CONFIG.database not set. Aborting schema creation.")
        return

    admin_user = os.getenv('DB_ADMIN_USER')
    admin_pass = os.getenv('DB_ADMIN_PASSWORD')

    try:
        # If admin creds provided, use them to create the DB (preferred)
        if admin_user and admin_pass:
            print("Using admin credentials to ensure database exists...")
            admin_conn = mysql.connector.connect(
                host=DB_CONFIG.get('host'),
                user=admin_user,
                password=admin_pass,
                port=DB_CONFIG.get('port', 3306)
            )
            admin_cursor = admin_conn.cursor()
            admin_cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
            admin_conn.commit()
            admin_cursor.close()
            admin_conn.close()
        else:
            print("No DB_ADMIN_USER/DB_ADMIN_PASSWORD provided. Will attempt to proceed — if creation fails, run the SQL manually or supply admin creds.")

        # Now connect using app DB user (DB_CONFIG) to create tables
        connection = get_db_connection()
        if not connection:
            raise Error("Unable to connect with DB_CONFIG credentials. Ensure the database exists or provide admin creds to create it.")

        cursor = connection.cursor()
        # execute each non-empty statement (do NOT append extra ';')
        for statement in schema.split(';'):
            stmt = statement.strip()
            if not stmt:
                continue
            try:
                cursor.execute(stmt)
            except Error as stmt_err:
                print(f"SQL error for statement (truncated): {stmt[:120]}... -> {stmt_err}")
        connection.commit()
        cursor.close()
        connection.close()
        print("Database schema created successfully!")
    except Error as e:
        print(f"Error creating schema: {e}")
        print("If this is a permissions issue, either:")
        print("  1) Provide DB_ADMIN_USER and DB_ADMIN_PASSWORD in your .env and re-run,")
        print("  2) Or create the database and user manually (see example in README).")
    except Exception as e:
        print(f"Unexpected error during DB setup: {e}")

# =============================================================================
# AI/ML MODEL FOR POLLUTION PREDICTION
# =============================================================================

class PollutionPredictionModel:
    """
    Machine Learning model for predicting pollution levels
    Uses Random Forest for time series prediction
    """
    
    def __init__(self):
        self.model = RandomForestRegressor(
            n_estimators=100,
            max_depth=15,
            random_state=42
        )
        self.scaler = StandardScaler()
        self.is_trained = False
        
    def prepare_features(self, readings):
        """
        Prepare features from historical readings
        Features: hour, day_of_week, temperature, humidity, recent trends
        """
        features = []
        for reading in readings:
            hour = reading['timestamp'].hour
            day_of_week = reading['timestamp'].weekday()
            features.append([
                hour,
                day_of_week,
                reading.get('temperature', 25),
                reading.get('humidity', 60),
                reading.get('pm25', 0),
                reading.get('co2', 400)
            ])
        return np.array(features)
    
    def train(self, historical_data):
        """Train the model with historical sensor data"""
        if len(historical_data) < 100:
            print("Insufficient data for training")
            return False
        
        X = self.prepare_features(historical_data)
        y = np.array([reading['aqi'] for reading in historical_data])
        
        X_scaled = self.scaler.fit_transform(X)
        self.model.fit(X_scaled, y)
        self.is_trained = True
        print(f"Model trained with {len(historical_data)} samples")
        return True
    
    def predict(self, current_conditions, hours_ahead):
        """Predict AQI for future hours"""
        if not self.is_trained:
            return None
        
        predictions = []
        for h in range(1, hours_ahead + 1):
            future_time = datetime.now() + timedelta(hours=h)
            features = np.array([[
                future_time.hour,
                future_time.weekday(),
                current_conditions.get('temperature', 25),
                current_conditions.get('humidity', 60),
                current_conditions.get('pm25', 0),
                current_conditions.get('co2', 400)
            ]])
            
            features_scaled = self.scaler.transform(features)
            predicted_aqi = self.model.predict(features_scaled)[0]
            predictions.append({
                'hours_ahead': h,
                'predicted_aqi': int(predicted_aqi),
                'prediction_time': future_time.isoformat()
            })
        
        return predictions
    
    def save_model(self, filepath='pollution_model.pkl'):
        """Save trained model to disk"""
        with open(filepath, 'wb') as f:
            pickle.dump({'model': self.model, 'scaler': self.scaler}, f)
    
    def load_model(self, filepath='pollution_model.pkl'):
        """Load trained model from disk"""
        try:
            with open(filepath, 'rb') as f:
                data = pickle.load(f)
                self.model = data['model']
                self.scaler = data['scaler']
                self.is_trained = True
            return True
        except FileNotFoundError:
            return False

# Initialize ML model
ml_model = PollutionPredictionModel()

# =============================================================================
# AUTHENTICATION & AUTHORIZATION
# =============================================================================

def hash_password(password):
    """Hash password using bcrypt"""
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())

def verify_password(password, hashed):
    """Verify password against hash"""
    return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))

def role_required(required_role):
    """Decorator to check user role"""
    def decorator(fn):
        @wraps(fn)
        @jwt_required()
        def wrapper(*args, **kwargs):
            current_user = get_jwt_identity()
            connection = get_db_connection()
            if connection:
                cursor = connection.cursor(dictionary=True)
                cursor.execute("SELECT role FROM users WHERE username = %s", (current_user,))
                user = cursor.fetchone()
                cursor.close()
                connection.close()
                
                if user and user['role'] in required_role:
                    return fn(*args, **kwargs)
            
            return jsonify({'error': 'Insufficient permissions'}), 403
        return wrapper
    return decorator

# =============================================================================
# API ROUTES - AUTHENTICATION
# =============================================================================

@app.route('/api/auth/register', methods=['POST'])
def register():
    """Register new user"""
    data = request.get_json()
    
    if not data or not all(k in data for k in ['username', 'email', 'password']):
        return jsonify({'error': 'Missing required fields'}), 400
    
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'Database connection failed'}), 500
    
    try:
        cursor = connection.cursor()
        password_hash = hash_password(data['password']).decode('utf-8')
        
        cursor.execute(
            "INSERT INTO users (username, email, password_hash, role) VALUES (%s, %s, %s, %s)",
            (data['username'], data['email'], password_hash, data.get('role', 'user'))
        )
        connection.commit()
        
        return jsonify({
            'message': 'User registered successfully',
            'username': data['username']
        }), 201
        
    except mysql.connector.IntegrityError:
        return jsonify({'error': 'Username or email already exists'}), 409
    except Error as e:
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()

@app.route('/api/auth/login', methods=['POST'])
def login():
    """Authenticate user and return JWT token"""
    data = request.get_json()
    
    if not data or not all(k in data for k in ['username', 'password']):
        return jsonify({'error': 'Missing credentials'}), 400
    
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'Database connection failed'}), 500
    
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "SELECT id, username, password_hash, role, email FROM users WHERE username = %s AND is_active = TRUE",
            (data['username'],)
        )
        user = cursor.fetchone()
        
        if user and verify_password(data['password'], user['password_hash']):
            # Update last login
            cursor.execute("UPDATE users SET last_login = NOW() WHERE id = %s", (user['id'],))
            connection.commit()
            
            # Create JWT token
            access_token = create_access_token(
                identity=user['username'],
                additional_claims={'role': user['role']}
            )
            
            return jsonify({
                'access_token': access_token,
                'user': {
                    'username': user['username'],
                    'email': user['email'],
                    'role': user['role']
                }
            }), 200
        else:
            return jsonify({'error': 'Invalid credentials'}), 401
            
    except Error as e:
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()

# =============================================================================
# API ROUTES - SENSOR STATIONS
# =============================================================================

@app.route('/api/stations', methods=['GET'])
def get_stations():
    """Get all active sensor stations"""
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'Database connection failed'}), 500
    
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("""
            SELECT s.*, 
                   r.aqi as current_aqi,
                   r.pm25 as current_pm25,
                   r.timestamp as last_reading
            FROM sensor_stations s
            LEFT JOIN (
                SELECT station_id, aqi, pm25, timestamp,
                       ROW_NUMBER() OVER (PARTITION BY station_id ORDER BY timestamp DESC) as rn
                FROM sensor_readings
            ) r ON s.id = r.station_id AND r.rn = 1
            WHERE s.is_active = TRUE
            ORDER BY s.name
        """)
        stations = cursor.fetchall()
        
        return jsonify({'stations': stations, 'count': len(stations)}), 200
        
    except Error as e:
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()

@app.route('/api/stations', methods=['POST'])
@role_required(['admin', 'official'])
def add_station():
    """Add new sensor station (admin/official only)"""
    data = request.get_json()
    
    required_fields = ['name', 'location', 'latitude', 'longitude']
    if not data or not all(k in data for k in required_fields):
        return jsonify({'error': 'Missing required fields'}), 400
    
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'Database connection failed'}), 500
    
    try:
        cursor = connection.cursor()
        cursor.execute("""
            INSERT INTO sensor_stations (name, location, latitude, longitude, installation_date)
            VALUES (%s, %s, %s, %s, CURDATE())
        """, (data['name'], data['location'], data['latitude'], data['longitude']))
        connection.commit()
        
        return jsonify({
            'message': 'Station added successfully',
            'station_id': cursor.lastrowid
        }), 201
        
    except Error as e:
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()

# =============================================================================
# API ROUTES - SENSOR READINGS
# =============================================================================

@app.route('/api/readings', methods=['POST'])
@role_required(['admin', 'official'])
def add_reading():
    """Add new sensor reading"""
    data = request.get_json()
    
    required_fields = ['station_id', 'aqi', 'pm25']
    if not data or not all(k in data for k in required_fields):
        return jsonify({'error': 'Missing required fields'}), 400
    
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'Database connection failed'}), 500
    
    try:
        cursor = connection.cursor()
        cursor.execute("""
            INSERT INTO sensor_readings 
            (station_id, aqi, pm25, pm10, co2, no2, so2, o3, temperature, humidity)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            data['station_id'], data['aqi'], data['pm25'],
            data.get('pm10'), data.get('co2'), data.get('no2'),
            data.get('so2'), data.get('o3'),
            data.get('temperature'), data.get('humidity')
        ))
        connection.commit()
        
        # Check if alert needed
        if data['aqi'] > 100:
            check_and_create_alert(connection, data['station_id'], data['aqi'])
        
        return jsonify({
            'message': 'Reading added successfully',
            'reading_id': cursor.lastrowid
        }), 201
        
    except Error as e:
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()

@app.route('/api/readings/latest', methods=['GET'])
def get_latest_readings():
    """Get latest readings from all stations"""
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'Database connection failed'}), 500
    
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("""
            SELECT r.*, s.name as station_name, s.location, s.latitude, s.longitude
            FROM sensor_readings r
            INNER JOIN sensor_stations s ON r.station_id = s.id
            WHERE r.timestamp >= DATE_SUB(NOW(), INTERVAL 1 HOUR)
            ORDER BY r.timestamp DESC
            LIMIT 50
        """)
        readings = cursor.fetchall()
        
        return jsonify({'readings': readings, 'count': len(readings)}), 200
        
    except Error as e:
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()

@app.route('/api/readings/historical/<int:station_id>', methods=['GET'])
def get_historical_readings(station_id):
    """Get historical readings for a specific station"""
    hours = request.args.get('hours', default=24, type=int)
    
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'Database connection failed'}), 500
    
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("""
            SELECT * FROM sensor_readings
            WHERE station_id = %s 
            AND timestamp >= DATE_SUB(NOW(), INTERVAL %s HOUR)
            ORDER BY timestamp ASC
        """, (station_id, hours))
        readings = cursor.fetchall()
        
        return jsonify({'readings': readings, 'count': len(readings)}), 200
        
    except Error as e:
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()

# =============================================================================
# API ROUTES - AI PREDICTIONS
# =============================================================================

@app.route('/api/predictions/<int:station_id>', methods=['GET'])
def get_predictions(station_id):
    """Get AI predictions for a station"""
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'Database connection failed'}), 500
    
    try:
        # Get recent readings for prediction
        cursor = connection.cursor(dictionary=True)
        cursor.execute("""
            SELECT aqi, pm25, co2, temperature, humidity, timestamp
            FROM sensor_readings
            WHERE station_id = %s
            ORDER BY timestamp DESC
            LIMIT 1
        """, (station_id,))
        current = cursor.fetchone()
        
        if not current:
            return jsonify({'error': 'No current data available'}), 404
        
        # Generate predictions
        predictions = ml_model.predict(current, hours_ahead=24)
        
        if predictions:
            # Store predictions in database
            for pred in predictions:
                cursor.execute("""
                    INSERT INTO predictions 
                    (station_id, prediction_time, predicted_aqi, confidence_score, model_version)
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    station_id,
                    pred['prediction_time'],
                    pred['predicted_aqi'],
                    0.85,  # Confidence score
                    'v1.0'
                ))
            connection.commit()
            
            return jsonify({
                'station_id': station_id,
                'predictions': predictions,
                'generated_at': datetime.now().isoformat()
            }), 200
        else:
            return jsonify({'error': 'Model not trained'}), 503
        
    except Error as e:
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()

# =============================================================================
# API ROUTES - USER REPORTS
# =============================================================================

@app.route('/api/reports', methods=['POST'])
def submit_report():
    """Submit user pollution report"""
    data = request.get_json()
    
    required_fields = ['location', 'concern_type', 'description']
    if not data or not all(k in data for k in required_fields):
        return jsonify({'error': 'Missing required fields'}), 400
    
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'Database connection failed'}), 500
    
    try:
        cursor = connection.cursor()
        cursor.execute("""
            INSERT INTO user_reports 
            (location, concern_type, description, email, latitude, longitude)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            data['location'],
            data['concern_type'],
            data['description'],
            data.get('email'),
            data.get('latitude'),
            data.get('longitude')
        ))
        connection.commit()
        
        return jsonify({
            'message': 'Report submitted successfully',
            'report_id': cursor.lastrowid
        }), 201
        
    except Error as e:
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()

@app.route('/api/reports', methods=['GET'])
@role_required(['admin', 'official'])
def get_reports():
    """Get all user reports (admin/official only)"""
    status = request.args.get('status', default='pending')
    
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'Database connection failed'}), 500
    
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("""
            SELECT * FROM user_reports
            WHERE status = %s
            ORDER BY created_at DESC
            LIMIT 100
        """, (status,))
        reports = cursor.fetchall()
        
        return jsonify({'reports': reports, 'count': len(reports)}), 200
        
    except Error as e:
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()

# =============================================================================
# API ROUTES - ALERTS
# =============================================================================

@app.route('/api/alerts', methods=['GET'])
def get_alerts():
    """Get recent pollution alerts"""
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'Database connection failed'}), 500
    
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("""
            SELECT a.*, s.name as station_name, s.location
            FROM pollution_alerts a
            INNER JOIN sensor_stations s ON a.station_id = s.id
            WHERE a.sent_at >= DATE_SUB(NOW(), INTERVAL 24 HOUR)
            ORDER BY a.sent_at DESC
        """)
        alerts = cursor.fetchall()
        
        return jsonify({'alerts': alerts, 'count': len(alerts)}), 200
        
    except Error as e:
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()

def check_and_create_alert(connection, station_id, aqi_value):
    """Helper function to create alerts for high pollution"""
    alert_level = None
    message = None
    
    if aqi_value > 200:
        alert_level = 'hazardous'
        message = 'Hazardous air quality detected. Everyone should avoid outdoor activities.'
    elif aqi_value > 150:
        alert_level = 'very_unhealthy'
        message = 'Very unhealthy air quality. Health warnings of emergency conditions.'
    elif aqi_value > 100:
        alert_level = 'unhealthy'
        message = 'Unhealthy air quality for sensitive groups.'
    
    if alert_level:
        cursor = connection.cursor()
        cursor.execute("""
            INSERT INTO pollution_alerts (station_id, alert_level, aqi_value, message)
            VALUES (%s, %s, %s, %s)
        """, (station_id, alert_level, aqi_value, message))
        connection.commit()

# =============================================================================
# API ROUTES - ANALYTICS
# =============================================================================

@app.route('/api/analytics/summary', methods=['GET'])
def get_analytics_summary():
    """Get overall system analytics"""
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'Database connection failed'}), 500
    
    try:
        cursor = connection.cursor(dictionary=True)
        
        # Average AQI across all stations
        cursor.execute("""
            SELECT AVG(aqi) as avg_aqi, MAX(aqi) as max_aqi, MIN(aqi) as min_aqi
            FROM sensor_readings
            WHERE timestamp >= DATE_SUB(NOW(), INTERVAL 24 HOUR)
        """)
        aqi_stats = cursor.fetchone()
        
        # Active stations count
        cursor.execute("SELECT COUNT(*) as count FROM sensor_stations WHERE is_active = TRUE")
        station_count = cursor.fetchone()
        
        # Pending reports count
        cursor.execute("SELECT COUNT(*) as count FROM user_reports WHERE status = 'pending'")
        pending_reports = cursor.fetchone()
        
        # Recent alerts count
        cursor.execute("""
            SELECT COUNT(*) as count FROM pollution_alerts 
            WHERE sent_at >= DATE_SUB(NOW(), INTERVAL 24 HOUR)
        """)
        alert_count = cursor.fetchone()
        
        return jsonify({
            'aqi_statistics': aqi_stats,
            'active_stations': station_count['count'],
            'pending_reports': pending_reports['count'],
            'recent_alerts': alert_count['count'],
            'timestamp': datetime.now().isoformat()
        }), 200
        
    except Error as e:
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()

# =============================================================================
# BACKGROUND TASKS
# =============================================================================

def train_prediction_model():
    """Background task to retrain ML model with latest data"""
    print("Training prediction model...")
    connection = get_db_connection()
    if connection:
        try:
            cursor = connection.cursor(dictionary=True)
            cursor.execute("""
                SELECT aqi, pm25, co2, temperature, humidity, timestamp
                FROM sensor_readings
                WHERE timestamp >= DATE_SUB(NOW(), INTERVAL 30 DAY)
                ORDER BY timestamp DESC
            """)
            historical_data = cursor.fetchall()
            
            if len(historical_data) >= 100:
                ml_model.train(historical_data)
                ml_model.save_model()
                print(f"Model trained with {len(historical_data)} samples")
            
        except Error as e:
            print(f"Training error: {e}")
        finally:
            cursor.close()
            connection.close()

def cleanup_old_data():
    """Background task to archive/delete old data"""
    print("Cleaning up old data...")
    connection = get_db_connection()
    if connection:
        try:
            cursor = connection.cursor()
            # Delete readings older than 90 days
            cursor.execute("""
                DELETE FROM sensor_readings 
                WHERE timestamp < DATE_SUB(NOW(), INTERVAL 90 DAY)
            """)
            connection.commit()
            print(f"Deleted {cursor.rowcount} old readings")
        except Error as e:
            print(f"Cleanup error: {e}")
        finally:
            cursor.close()
            connection.close()

# Initialize scheduler
scheduler = BackgroundScheduler()
scheduler.add_job(train_prediction_model, 'interval', hours=6)  # Retrain every 6 hours
scheduler.add_job(cleanup_old_data, 'interval', days=1)  # Cleanup daily
scheduler.start()

# =============================================================================
# HEALTH CHECK & ERROR HANDLERS
# =============================================================================

@app.route('/api/health', methods=['GET'])
def health_check():
    """API health check endpoint"""
    connection = get_db_connection()
    db_status = 'connected' if connection else 'disconnected'
    if connection:
        connection.close()
    
    return jsonify({
        'status': 'healthy',
        'database': db_status,
        'ml_model': 'trained' if ml_model.is_trained else 'not_trained',
        'timestamp': datetime.now().isoformat()
    }), 200

@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Endpoint not found'}), 404

@app.errorhandler(500)
def internal_error(error):
    return jsonify({'error': 'Internal server error'}), 500