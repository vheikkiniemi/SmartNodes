import ssl
import paho.mqtt.client as mqtt
import json
import time
import random
from datetime import datetime, UTC
from pathlib import Path

# Make sure to install dependencies before running:
# Linux: sudo apt install python3-paho-mqtt
# Python packages: pip install paho-mqtt

BROKER = "localhost"
PORT = 8883
DEVICE_NAME = "pi1"
PASSWORD = "03657025-3c9a-4e9e-b098-4a61a0e8d15d"

CA_CERT = Path(__file__).resolve().parent.parent / "certs" / "ca.crt"

if not CA_CERT.is_file():
    raise FileNotFoundError(f"MQTT CA certificate not found: {CA_CERT}")

def on_connect(client, userdata, flags, rc, properties=None):
    print("✅ Connected with result code:", rc)

client = mqtt.Client(
    client_id=DEVICE_NAME,
    protocol=mqtt.MQTTv5,
    callback_api_version=mqtt.CallbackAPIVersion.VERSION2
)

client.on_connect = on_connect

# Set username and password for authentication
client.username_pw_set(DEVICE_NAME, PASSWORD) 

# Enable TLS and verify broker certificate
client.tls_set(
    ca_certs=CA_CERT,
    cert_reqs=ssl.CERT_REQUIRED,
    tls_version=ssl.PROTOCOL_TLS_CLIENT
)

print("✅ Connecting to", BROKER)
client.connect(BROKER, PORT, 60)

# ✅ REQUIRED: start networking loop
client.loop_start()

# ✅ Wait for connection to establish
time.sleep(2)

try:
    while True:
        temperature = round(random.uniform(20.0, 25.0), 2)

        payload = {
            "value": temperature,
            "unit": "C",
            "timestamp": datetime.now(UTC).isoformat()
        }

        topic = f"secured/{DEVICE_NAME}/temperature"

        result = client.publish(topic, json.dumps(payload), qos=1)

        print("📥 Publish rc:", result.rc, "payload:", payload)

        time.sleep(5)

except KeyboardInterrupt:
    print("\n🛑 Interrupted by user, shutting down...")

finally:
    client.loop_stop()
    client.disconnect()
    print("✅ Disconnected cleanly")
