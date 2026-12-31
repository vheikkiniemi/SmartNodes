#!/usr/bin/env python3
"""Publish simulated temperature readings to an MQTT broker."""

import argparse
import getpass
import json
import random
import ssl
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Event


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device_name", help="MQTT client ID and, with auth on, username")
    parser.add_argument("--tls", required=True, choices=("on", "off"))
    parser.add_argument("--auth", required=True, choices=("on", "off"))
    parser.add_argument("--password", help="MQTT password. Omit for a hidden prompt.")
    parser.add_argument("--topic", required=True, choices=("devices", "secured"))
    parser.add_argument("--broker", default="localhost")
    parser.add_argument("--port", type=int, help="Override the default port (1883 or 8883)")
    parser.add_argument(
        "--cafile",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "certs" / "ca.crt",
        help="CA certificate for TLS (default: ../certs/ca.crt relative to this script)",
    )
    args = parser.parse_args()
    if not args.device_name.strip() or any(char in args.device_name for char in "/+#\0"):
        parser.error("device_name must be a non-empty MQTT topic level")
    if args.auth == "off" and args.password is not None:
        parser.error("--password requires --auth on")
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    return args


def run(args, mqtt):
    use_tls = args.tls == "on"
    port = args.port if args.port is not None else (8883 if use_tls else 1883)
    topic = f"{args.topic}/{args.device_name}/temperature"
    connection_result = Event()
    connection_error = None

    def on_connect(client, userdata, flags, reason_code, properties):
        nonlocal connection_error
        connection_error = str(reason_code) if reason_code.is_failure else None
        connection_result.set()

    def on_publish(client, userdata, mid, reason_code, properties):
        if reason_code.is_failure:
            print(f"Broker rejected publish to {topic}: {reason_code}", file=sys.stderr)
        else:
            print(f"{topic}: broker acknowledged message {mid} ({reason_code})")

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=args.device_name,
        protocol=mqtt.MQTTv5,
        reconnect_on_failure=False,
    )
    client.on_connect = on_connect
    client.on_publish = on_publish

    if use_tls:
        client.tls_set_context(ssl.create_default_context(cafile=str(args.cafile)))
    if args.auth == "on":
        password = args.password if args.password is not None else getpass.getpass("MQTT password: ")
        client.username_pw_set(args.device_name, password)

    print(f"Connecting to {args.broker}:{port} (TLS {args.tls}, auth {args.auth})")
    client.connect(args.broker, port, keepalive=60)
    client.loop_start()
    try:
        if not connection_result.wait(timeout=10):
            raise RuntimeError("Timed out waiting for the broker to acknowledge the connection")
        if connection_error:
            raise RuntimeError(f"Broker rejected connection: {connection_error}")

        print(f"Connected. Publishing to {topic}")
        while True:
            payload = {
                "value": round(random.uniform(20.0, 25.0), 2),
                "unit": "C",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            result = client.publish(topic, json.dumps(payload), qos=1)
            if result.rc != mqtt.MQTT_ERR_SUCCESS:
                raise RuntimeError(f"Publish failed: {mqtt.error_string(result.rc)}")
            result.wait_for_publish(timeout=10)
            if not result.is_published():
                raise RuntimeError("Timed out waiting for the broker to acknowledge the publish")
            print(f"Payload for message {result.mid}: {payload}")
            time.sleep(5)
    finally:
        client.disconnect()
        client.loop_stop()


def main():
    args = parse_args()
    try:
        import paho.mqtt.client as mqtt
    except ImportError:
        print("Install Paho MQTT 2.x with: python3 -m pip install 'paho-mqtt>=2,<3'", file=sys.stderr)
        return 1

    try:
        run(args, mqtt)
    except KeyboardInterrupt:
        print("\nPublisher stopped.")
    except (OSError, EOFError, RuntimeError, ValueError) as error:
        print(f"MQTT publisher: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
