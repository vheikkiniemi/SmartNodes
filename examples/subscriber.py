#!/usr/bin/env python3
"""Subscribe to MQTT device messages and print their payloads."""

import argparse
import getpass
import json
import ssl
import sys
from pathlib import Path


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device_name", help="MQTT client ID and, with auth on, username")
    parser.add_argument("--tls", required=True, choices=("on", "off"))
    parser.add_argument("--auth", required=True, choices=("on", "off"))
    parser.add_argument("--password", help="MQTT password. Omit for a hidden prompt.")
    parser.add_argument("--topic", required=True, choices=("devices", "secured"))
    parser.add_argument("--source-device", help="Subscribe only to this publishing device")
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
    if args.source_device is not None and (
        not args.source_device.strip() or any(char in args.source_device for char in "/+#\0")
    ):
        parser.error("--source-device must be a non-empty MQTT topic level")
    if args.auth == "off" and args.password is not None:
        parser.error("--password requires --auth on")
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    return args


def run(args, mqtt):
    use_tls = args.tls == "on"
    port = args.port if args.port is not None else (8883 if use_tls else 1883)
    topic_filter = f"{args.topic}/#"
    if args.source_device is not None:
        topic_filter = f"{args.topic}/{args.source_device}/#"

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            raise RuntimeError(f"Broker rejected connection: {reason_code}")

        result, _ = client.subscribe(topic_filter)
        if result != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(f"Subscribe failed: {mqtt.error_string(result)}")

    def on_subscribe(client, userdata, mid, reason_codes, properties):
        reason_code = reason_codes[0]
        if reason_code.is_failure:
            raise RuntimeError(f"Broker rejected subscription to {topic_filter}: {reason_code}")

        print(f"Subscribed to {topic_filter} ({reason_code})")
        status_topic = f"{args.topic}/{args.device_name}/status"
        status = json.dumps({"status": "online", "role": "subscriber"})
        result = client.publish(status_topic, status, qos=1)
        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            print(f"Status publish failed: {mqtt.error_string(result.rc)}", file=sys.stderr)

    def on_publish(client, userdata, mid, reason_code, properties):
        if reason_code.is_failure:
            print(f"Broker rejected the online status publish: {reason_code}", file=sys.stderr)

    def on_message(client, userdata, message):
        print(f"Message received on {message.topic}")
        try:
            print("Payload:", json.loads(message.payload.decode("utf-8")))
        except (UnicodeDecodeError, json.JSONDecodeError):
            print("Raw payload:", message.payload)

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=args.device_name,
        protocol=mqtt.MQTTv5,
    )
    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_publish = on_publish
    client.on_message = on_message

    if use_tls:
        client.tls_set_context(ssl.create_default_context(cafile=str(args.cafile)))
    if args.auth == "on":
        password = args.password if args.password is not None else getpass.getpass("MQTT password: ")
        client.username_pw_set(args.device_name, password)

    print(f"Connecting to {args.broker}:{port} (TLS {args.tls}, auth {args.auth})")
    client.connect(args.broker, port, keepalive=60)
    try:
        client.loop_forever()
    finally:
        client.disconnect()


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
        print("\nSubscriber stopped.")
    except (OSError, EOFError, RuntimeError, ValueError) as error:
        print(f"MQTT subscriber: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
