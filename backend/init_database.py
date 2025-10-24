import os
import sys
from dotenv import load_dotenv
import mysql.connector
from mysql.connector import Error

load_dotenv()

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_NAME = os.getenv("DB_NAME", "nairobi_pollution_db")
DB_USER = os.getenv("DB_USER", "pollution_user")
DB_PASSWORD = os.getenv("DB_PASSWORD", "Secure_Password123!")

DB_ADMIN_USER = os.getenv("DB_ADMIN_USER")
DB_ADMIN_PASSWORD = os.getenv("DB_ADMIN_PASSWORD")

SCHEMA = """
-- Users table for authentication
CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(100) UNIQUE NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('admin', 'official', 'user') DEFAULT 'user',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_login TIMESTAMP NULL,
    is_active BOOLEAN DEFAULT TRUE
);

-- Sensor stations table
CREATE TABLE IF NOT EXISTS sensor_stations (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    location VARCHAR(255) NOT NULL,
    latitude DECIMAL(10,8) NOT NULL,
    longitude DECIMAL(11,8) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    installation_date DATE,
    last_maintenance DATE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Sensor readings table
CREATE TABLE IF NOT EXISTS sensor_readings (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    station_id INT NOT NULL,
    aqi INT NOT NULL,
    pm25 DECIMAL(10,2),
    pm10 DECIMAL(10,2),
    co2 DECIMAL(10,2),
    no2 DECIMAL(10,2),
    so2 DECIMAL(10,2),
    o3 DECIMAL(10,2),
    temperature DECIMAL(5,2),
    humidity DECIMAL(5,2),
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (station_id) REFERENCES sensor_stations(id) ON DELETE CASCADE
);

-- AI Predictions table
CREATE TABLE IF NOT EXISTS predictions (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    station_id INT NOT NULL,
    prediction_time TIMESTAMP NOT NULL,
    predicted_aqi INT NOT NULL,
    predicted_pm25 DECIMAL(10,2),
    confidence_score DECIMAL(5,4),
    model_version VARCHAR(50),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (station_id) REFERENCES sensor_stations(id) ON DELETE CASCADE
);

-- User reports/feedback table
CREATE TABLE IF NOT EXISTS user_reports (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    location VARCHAR(255) NOT NULL,
    concern_type ENUM('smoke','dust','odor','burning','other') NOT NULL,
    description TEXT,
    email VARCHAR(255),
    status ENUM('pending','investigating','resolved','closed') DEFAULT 'pending',
    latitude DECIMAL(10,8),
    longitude DECIMAL(11,8),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP NULL
);

-- Pollution alerts table
CREATE TABLE IF NOT EXISTS pollution_alerts (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    station_id INT NOT NULL,
    alert_level ENUM('moderate','unhealthy','very_unhealthy','hazardous') NOT NULL,
    aqi_value INT NOT NULL,
    message TEXT,
    sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    acknowledged BOOLEAN DEFAULT FALSE,
    FOREIGN KEY (station_id) REFERENCES sensor_stations(id) ON DELETE CASCADE
);

-- System logs table
CREATE TABLE IF NOT EXISTS system_logs (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    log_level ENUM('info','warning','error','critical') NOT NULL,
    module VARCHAR(100),
    message TEXT,
    user_id INT NULL,
    ip_address VARCHAR(45),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

def connect(host, user, password, database=None, port=3306):
    args = {"host": host, "user": user, "password": password, "port": port}
    if database:
        args["database"] = database
    return mysql.connector.connect(**args)

def run_schema(cursor, schema_sql):
    # split by semicolon and execute non-empty statements (ignore comments)
    for raw in schema_sql.split(';'):
        stmt = raw.strip()
        if not stmt:
            continue
        # skip SQL comment lines
        lines = [l for l in stmt.splitlines() if not l.strip().startswith('--')]
        stmt_clean = "\n".join(lines).strip()
        if not stmt_clean:
            continue
        try:
            cursor.execute(stmt_clean)
        except Error as e:
            print(f"Statement failed (truncated): {stmt_clean[:120]}... -> {e}")

def main():
    try:
        if DB_ADMIN_USER and DB_ADMIN_PASSWORD:
            print("Using admin credentials to ensure database and user exist...")
            admin_conn = connect(DB_HOST, DB_ADMIN_USER, DB_ADMIN_PASSWORD, port=DB_PORT)
            admin_cursor = admin_conn.cursor()
            admin_cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{DB_NAME}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
            # create app user and grant minimal privileges
            if DB_USER and DB_PASSWORD:
                try:
                    admin_cursor.execute(f"CREATE USER IF NOT EXISTS '{DB_USER}'@'localhost' IDENTIFIED BY %s;", (DB_PASSWORD,))
                except Error:
                    # some MySQL versions don't support CREATE USER IF NOT EXISTS with IDENTIFIED BY variant
                    pass
                admin_cursor.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, INDEX, ALTER ON `{DB_NAME}`.* TO '{DB_USER}'@'localhost';")
            admin_conn.commit()
            # switch to the database and create tables
            admin_cursor.execute(f"USE `{DB_NAME}`;")
            run_schema(admin_cursor, SCHEMA)
            admin_conn.commit()
            admin_cursor.close()
            admin_conn.close()
            print("Database and tables created successfully (admin path).")
            return

        # no admin creds: try connecting directly to the target DB as app user
        print("No admin credentials provided. Attempting to connect to target database using DB_USER...")
        conn = None
        try:
            conn = connect(DB_HOST, DB_USER, DB_PASSWORD, database=DB_NAME, port=DB_PORT)
        except Error as e:
            print(f"Cannot connect to {DB_NAME} as {DB_USER}: {e}")
            print("Provide DB_ADMIN_USER/DB_ADMIN_PASSWORD in .env or create database manually.")
            sys.exit(1)

        cur = conn.cursor()
        run_schema(cur, SCHEMA)
        conn.commit()
        cur.close()
        conn.close()
        print("Tables created successfully (app-user path).")

    except Error as e:
        print("MySQL Error:", e)
        sys.exit(1)
    except Exception as e:
        print("Unexpected error:", e)
        sys.exit(1)

if __name__ == "__main__":
    main()