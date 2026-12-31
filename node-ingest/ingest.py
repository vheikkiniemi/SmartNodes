import paho.mqtt.client as mqtt
import json
import psycopg2
import os
import re
from datetime import datetime
import ssl
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from provision_device import get_api_key, provision
AUTO_PROVISION_DEVICES = {"pi8"}
provisioning_worker = ThreadPoolExecutor(max_workers=1)

DB_CONFIG = {
    "host": os.environ.get("PGHOST"),
    "database": os.environ.get("PGDATABASE"),
    "user": os.environ.get("PGUSER"),
    "password": os.environ.get("PGPASSWORD"),
}

BROKER = "node-hub"
PORT = int(os.environ.get("HUB_TLS_PORT"))
INGESTORUSER = os.environ.get("INGESTORUSER")
INGESTORPASS = os.environ.get("INGESTORPASS")
CA_CERT = Path(__file__).resolve().parent / "certs" / "ca.crt"

if not CA_CERT.is_file():
    raise FileNotFoundError(f"MQTT CA certificate not found: {CA_CERT}")

""" Debugging environment variables - make sure they are loaded correctly
print("ENV DEBUG:")
print("PGHOST =", os.getenv("PGHOST"))
print("BROKER =", "node-hub")
print("PGDATABASE =", os.getenv("PGDATABASE"))
print("PGUSER =", os.getenv("PGUSER"))
print("PGPASSWORD =", os.getenv("PGPASSWORD"))
print("PGPORT =", os.getenv("PGPORT"))
print("HUB_PORT =", os.getenv("HUB_PORT"))
 """

IGNORED_CLIENT_IDS = {
    INGESTORUSER,
    "mqtt-debug",
}

def provision_registered_device(device_name):
    try:
        provision(device_name, get_api_key(device_name))
    except Exception as exc:
        print(f"❌ Provisioning failed for {device_name}: {exc}")

def is_device_client(client_id):
    if client_id.startswith("auto-"):
        return False

    if client_id in IGNORED_CLIENT_IDS:
        return False

    return True


def get_db_connection():
    return psycopg2.connect(**DB_CONFIG)


def create_device(conn, device_name, ip_address=None, connected=True):
    """
    Creates a device on first contact.

    :param conn: DB connection
    :param device_name: unique device name
    :param ip_address: optional IP address
    :param connected: True (default) = device is connecting
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO devices (
                device_name,
                ip_address,
                last_seen,
                is_connected,
                disconnected_at
            )
            VALUES (
                %s,
                %s,
                NOW(),
                %s,
                CASE WHEN %s THEN NULL ELSE NOW() END
            )
            RETURNING device_uid
            """,
            (device_name, ip_address, connected, connected)
        )

        device_uid = cur.fetchone()[0]
        conn.commit()

        return device_uid

def get_device_uid(conn, device_name):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT device_uid
            FROM devices
            WHERE device_name = %s
            """,
            (device_name,)
        )

        row = cur.fetchone()
        return row[0] if row else None
    
def update_device(conn, device_uid, ip_address=None, connected=None):
    """
    Updates device state.

    :param conn: DB connection
    :param device_uid: device UUID
    :param ip_address: optional IP address
    :param connected: 
        True  -> device connected
        False -> device disconnected
        None  -> just update last_seen (heartbeat)
    """
    with conn.cursor() as cur:
        if connected is True:
            # CONNECT
            cur.execute(
                """
                UPDATE devices
                SET 
                    last_seen = NOW(),
                    ip_address = COALESCE(%s, ip_address),
                    is_connected = TRUE,
                    disconnected_at = NULL
                WHERE device_uid = %s
                """,
                (ip_address, device_uid)
            )

        elif connected is False:
            # DISCONNECT
            cur.execute(
                """
                UPDATE devices
                SET 
                    is_connected = FALSE,
                    disconnected_at = NOW()
                WHERE device_uid = %s
                """,
                (device_uid,)
            )

        else:
            # HEARTBEAT (no state change)
            cur.execute(
                """
                UPDATE devices
                SET 
                    last_seen = NOW(),
                    ip_address = COALESCE(%s, ip_address)
                WHERE device_uid = %s
                """,
                (ip_address, device_uid)
            )

        conn.commit()

def on_connect(client, userdata, flags, rc, properties=None):
    if rc == 0:
        print(f"✅ {client._client_id.decode('utf-8')} connected to broker {BROKER}:{PORT} with result code {rc}")
    else:
        print(f"❌ Connection failed: {rc}")
        
    client.subscribe("devices/#")
    client.subscribe("secured/#")
    client.subscribe("$SYS/#")


def on_message(client, userdata, msg):
    # Decode payload as UTF-8, but ignore errors to prevent crashes on binary data.
    raw_payload = msg.payload.decode(errors="ignore")

    try:
        payload = json.loads(raw_payload)
    except Exception:
        payload = raw_payload

    topic = msg.topic
    parts = topic.split("/")
    ip = None
    client_id = None

    if topic.startswith("$SYS/broker/log/"):
        open_connection = re.search(
            r"New client connected from ([0-9.]+):([0-9]+) as ([^ ]+)",
            raw_payload
        )

        close_connection = re.search(
            r"Client ([^ ]+) \[[0-9.]+:[0-9]+\] disconnected",
            raw_payload
        )

        if not open_connection and not close_connection:
            return
        
        

        if open_connection:
            ip = open_connection.group(1)
            client_id = open_connection.group(3)

            if not is_device_client(client_id):
                print(f"⚠️  Non-device MQTT client ignored: {client_id} with Topic: {topic} and Payload: {payload}")
                return

            conn = get_db_connection()
            
            if get_device_uid(conn, client_id):
                update_device(conn, get_device_uid(conn, client_id), ip_address=ip, connected=True)
                conn.close()
                return
            else:
                try:
                    create_device(conn, client_id, ip)
                finally:
                    conn.close()

                print(f"✅ New device registered: {client_id} with IP {ip}")

                try:
                    provisioning_worker.submit(provision_registered_device, client_id)
                except Exception as e:
                    print(f"❌ Error occurred while submitting provisioning task for {client_id}: {e}")

                return
        else:
            client_id = close_connection.group(1)

            if not is_device_client(client_id):
                return

            conn = get_db_connection()

            try:
                device_uid = get_device_uid(conn, client_id)

                if device_uid:
                    update_device(conn, device_uid, connected=False)
            finally:    
                conn.close()

            return


    if topic.startswith(("devices/", "secured/")):
        if len(parts) < 3 or not parts[1] or not any(parts[2:]):
            print("❌ Invalid device topic")
            return
        
        device_name = parts[1]
        
        try:
            conn = get_db_connection()

            device_uid = get_device_uid(conn, device_name)
            if not device_uid:
                print("❌ Unknown device, message ignored:", device_name)
                conn.close()
                return
            
            update_device(conn, device_uid)

            if isinstance(payload, dict):
                device_timestamp = payload.get("timestamp")
            else:
                payload = {"value": payload}
                device_timestamp = None

            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO messages (device_uid, topic, payload, device_timestamp)
                    VALUES (%s, %s, %s, %s)
                """,
                    (device_uid, msg.topic, json.dumps(payload), device_timestamp),
                )

            conn.commit()
            print("✅ Inserted message:",datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "with payload:", payload, "from device:", device_name)

        except Exception as e:
            print("❌ DB ERROR:", e)

        finally:
            if "conn" in locals():
                conn.close()


client = mqtt.Client(
    client_id=INGESTORUSER,
    protocol=mqtt.MQTTv5,
    callback_api_version=mqtt.CallbackAPIVersion.VERSION2
)

client.username_pw_set(
    username=INGESTORUSER,
    password=INGESTORPASS
)

client.on_connect = on_connect

# Enable TLS and verify broker certificate
client.tls_set(
    ca_certs=CA_CERT,
    cert_reqs=ssl.CERT_REQUIRED,
    tls_version=ssl.PROTOCOL_TLS_CLIENT
)

client.on_message = on_message

print("1️⃣  Connecting to", BROKER, end ="... ")
client.connect(BROKER, PORT, 60)

client.loop_forever()
