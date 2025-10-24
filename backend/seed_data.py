import time
import mysql.connector
from mysql.connector import Error
from datetime import datetime, timedelta
import random
import os
from dotenv import load_dotenv

load_dotenv()

DB_CONFIG = {
    'host': os.getenv('DB_HOST', 'localhost'),
    'user': os.getenv('DB_USER', 'pollution_user'),
    'password': os.getenv('DB_PASSWORD'),
    'database': os.getenv('DB_NAME', 'nairobi_pollution_db'),
    'port': int(os.getenv('DB_PORT', 3306))
}

# replace direct connection usage with this helper
def get_connection(retries=5, wait=2):
    cfg = DB_CONFIG.copy()
    # short client-side connect timeout (seconds)
    cfg['connection_timeout'] = 10
    for attempt in range(1, retries + 1):
        try:
            conn = mysql.connector.connect(**cfg)
            if conn.is_connected():
                return conn
        except Error as e:
            print(f"DB connect attempt {attempt}/{retries} failed: {e}")
            if attempt < retries:
                time.sleep(wait)
            else:
                raise
    raise RuntimeError("Unable to connect to DB after retries")

def seed_sample_data():
    print("=" * 60)
    print("Seeding Sample Data for Nairobi Pollution Monitoring")
    print("=" * 60)
    
    try:
        connection = get_connection()
        cursor = connection.cursor()
        
        # Sample sensor stations in Nairobi
        stations = [
            ("CBD Central", "Nairobi CBD", -1.2864, 36.8172),
            ("Westlands", "Westlands Area", -1.2676, 36.8070),
            ("Eastleigh", "Eastleigh District", -1.2833, 36.8500),
            ("Karen", "Karen Suburb", -1.3197, 36.7075),
            ("Kilimani", "Kilimani Area", -1.2921, 36.7833),
            ("Industrial Area", "Industrial Area", -1.3167, 36.8500),
            ("Parklands", "Parklands", -1.2643, 36.8233),
            ("Kasarani", "Kasarani District", -1.2167, 36.9000)
        ]
        
        print(f"\n📍 Inserting {len(stations)} sensor stations...")
        insert_station_sql = """
            INSERT INTO sensor_stations (name, location, latitude, longitude, installation_date)
            VALUES (%s, %s, %s, %s, CURDATE())
        """
        # insert stations using executemany to reduce round-trips
        cursor.executemany(insert_station_sql, [(s[0], s[1], s[2], s[3]) for s in stations])
        connection.commit()
        print(f"✅ Inserted {len(stations)} sensor stations")
        
        # Generate sample readings for last 7 days (batch commits + reconnect on failure)
        print(f"\n📊 Generating sample pollution readings (7 days of data)...")
        # fetch actual station ids to avoid FK issues
        cursor.execute("SELECT id FROM sensor_stations ORDER BY id ASC LIMIT %s", (len(stations),))
        ids = [row[0] for row in cursor.fetchall()]
        if len(ids) != len(stations):
            print("❌ Unexpected station count in DB. Aborting.")
            cursor.close()
            connection.close()
            return

        insert_reading_sql = """
            INSERT INTO sensor_readings 
            (station_id, aqi, pm25, pm10, co2, no2, so2, o3, temperature, humidity, timestamp)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """

        batch = []
        total_readings = 0
        BATCH_SIZE = 250

        for station_id in ids:
            for i in range(168):  # 7 days * 24 hours
                timestamp = datetime.now() - timedelta(hours=168-i)
                hour = timestamp.hour
                base_aqi = 70 + (hour * 2) + random.randint(-20, 20)
                if 7 <= hour <= 9 or 17 <= hour <= 19:
                    base_aqi += 30
                if station_id == ids[5]:  # Industrial Area (use actual id mapping)
                    base_aqi += 40
                if station_id == ids[3]:
                    base_aqi -= 30

                aqi = max(10, min(200, base_aqi))
                pm25 = aqi * 0.35 + random.uniform(-5, 5)
                pm10 = pm25 * 1.5 + random.uniform(-10, 10)
                co2 = 400 + random.uniform(-20, 40)
                no2 = random.uniform(10, 50)
                so2 = random.uniform(5, 30)
                o3 = random.uniform(20, 80)
                temp = 22 + random.uniform(-5, 5)
                humidity = 60 + random.uniform(-20, 20)

                batch.append((station_id, int(aqi), pm25, pm10, co2, no2, so2, o3, temp, humidity, timestamp))
                total_readings += 1

                if len(batch) >= BATCH_SIZE:
                    # attempt to insert batch with reconnect logic on specific errors
                    inserted = False
                    for attempt in range(1, 4):
                        try:
                            cursor.executemany(insert_reading_sql, batch)
                            connection.commit()
                            batch = []
                            inserted = True
                            break
                        except Error as e:
                            print(f"Insert batch failed (attempt {attempt}): {e}")
                            # If connection lost, re-establish
                            if getattr(e, 'errno', None) in (2055, 2013, 2006):
                                try:
                                    connection.close()
                                except:
                                    pass
                                time.sleep(2)
                                connection = get_connection()
                                cursor = connection.cursor()
                                continue
                            else:
                                raise
                    if not inserted:
                        raise RuntimeError("Failed to insert batch after retries")
                    
                    if total_readings % 1000 == 0:
                        print(f"   Progress: {total_readings} readings inserted...")

        # final flush of remaining batch
        if batch:
            cursor.executemany(insert_reading_sql, batch)
            connection.commit()

        print(f"✅ Inserted {total_readings} sample readings")
        
        # Create sample admin user (unchanged)
        print(f"\n👤 Creating sample admin user...")
        import bcrypt
        password_hash = bcrypt.hashpw('admin123'.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        
        cursor.execute("""
            INSERT INTO users (username, email, password_hash, role)
            VALUES (%s, %s, %s, %s)
        """, ('admin', 'admin@nairobi-pollution.ke', password_hash, 'admin'))
        
        connection.commit()
        print(f"✅ Created admin user")
        print(f"   Username: admin")
        print(f"   Password: admin123")
        
        # close
        cursor.close()
        connection.close()
        
    except mysql.connector.Error as e:
        print(f"\n❌ DATABASE ERROR: {e}")
        print("\nPlease check:")
        print("1. MySQL server is running")
        print("2. Database credentials in .env are correct")
        print("3. Firewall/antivirus is not terminating connections")
        print("4. Server wait_timeout / max_allowed_packet settings if large inserts are used")
    except Exception as e:
        print(f"\n❌ ERROR: {e}")

if __name__ == '__main__':
    seed_sample_data()