import argparse
import json
import os
import re
from contextlib import closing
from pathlib import Path
from queue import Empty, Queue
from uuid import uuid4

import paho.mqtt.client as mqtt
import psycopg2


ROLE = "authenticated_devices"
CA_CERT = Path(__file__).resolve().parent / "certs" / "ca.crt"
CONTROL_TOPIC = "$CONTROL/dynamic-security/v1"
RESPONSE_TOPIC = f"{CONTROL_TOPIC}/response"
TIMEOUT = 10


def get_api_key(device_name):
    # libpq uses the existing PGHOST, PGPORT, PGDATABASE, PGUSER,
    # and PGPASSWORD environment variables.
    with closing(psycopg2.connect(connect_timeout=TIMEOUT)) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT api_key::text FROM devices WHERE device_name = %s",
                (device_name,),
            )
            row = cursor.fetchone()

    if row is None:
        raise RuntimeError(f"❌ No PostgreSQL device named {device_name!r}")

    return row[0]


def provision(device_name, api_key):
    ready = Queue()
    responses = Queue()
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        protocol=mqtt.MQTTv5,
        reconnect_on_failure=False,
    )
    client.username_pw_set(
        os.environ["DYNSEC_ADMIN_USER"],
        os.environ["DYNSEC_ADMIN_PASS"],
    )
    client.tls_set(ca_certs=str(CA_CERT))

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            ready.put(f"Broker login failed: {reason_code}")
            return

        result, _ = client.subscribe(RESPONSE_TOPIC, qos=1)
        if result != mqtt.MQTT_ERR_SUCCESS:
            ready.put(f"❌ Could not subscribe: {mqtt.error_string(result)}")

    def on_subscribe(client, userdata, mid, reason_codes, properties):
        if reason_codes and not any(code.is_failure for code in reason_codes):
            ready.put(None)
        else:
            ready.put("Broker rejected the Dynamic Security response subscription")

    def on_message(client, userdata, message):
        try:
            reply = json.loads(message.payload)
        except (ValueError, UnicodeDecodeError):
            return

        if isinstance(reply, dict):
            for response in reply.get("responses", []):
                if isinstance(response, dict):
                    responses.put(response)

    def send_command(command, **fields):
        request_id = str(uuid4())
        request = {
            "commands": [
                {"command": command, "correlationData": request_id, **fields}
            ]
        }
        published = client.publish(
            CONTROL_TOPIC, json.dumps(request), qos=1, retain=False
        )
        if published.rc != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(f"❌ Could not send {command}")

        from time import monotonic

        deadline = monotonic() + TIMEOUT
        while True:
            try:
                reply = responses.get(timeout=max(0, deadline - monotonic()))
            except Empty:
                raise RuntimeError(f"❌ Timed out waiting for {command}") from None

            if (
                reply.get("correlationData") == request_id
                and reply.get("command") == command
            ):
                return reply
            if monotonic() >= deadline:
                raise RuntimeError(f"❌ Timed out waiting for {command}")

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = on_message
    client.connect("node-hub", int(os.environ.get("HUB__TLS_PORT", "8883")), 60)
    client.loop_start()

    try:
        try:
            error = ready.get(timeout=TIMEOUT)
        except Empty:
            raise RuntimeError("❌ Timed out connecting to Dynamic Security") from None
        if error:
            raise RuntimeError(error)

        existing = send_command("getClient", username=device_name)
        created = False
        if existing.get("error") == "Client not found":
            result = send_command(
                "createClient",
                username=device_name,
                clientid=device_name,
                password=api_key,
                roles=[{"rolename": ROLE, "priority": 10}],
            )
            error = result.get("error")
            if error and error != "Client already exists":
                raise RuntimeError(f"❌ createClient failed: {error}")
            created = not error
            existing = send_command("getClient", username=device_name)

        if "error" in existing:
            raise RuntimeError(f"❌ getClient failed: {existing['error']}")

        account = existing["data"]["client"]
        if account.get("clientid") != device_name:
            raise RuntimeError(f"❌ Account {device_name!r} has a different client ID")
        if account.get("disabled"):
            raise RuntimeError(f"❌ Account {device_name!r} is disabled")
        if not any(role.get("rolename") == ROLE for role in account.get("roles", [])):
            raise RuntimeError(f"❌ Account {device_name!r} is missing the {ROLE} role")

        if created:
            print(f"✅ Created {device_name} with role {ROLE}.")
        else:
            print(f"ℹ️ {device_name} already exists with role {ROLE}. Password preserved.")
    finally:
        client.disconnect()
        client.loop_stop()


def main():
    parser = argparse.ArgumentParser(description="Provision one MQTT device")
    parser.add_argument("device_name")
    args = parser.parse_args()

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,49}", args.device_name):
        parser.error("ℹ️ Use 1–50 letters, digits, hyphens, or underscores, starting with a letter or digit.")

    try:
        provision(args.device_name, get_api_key(args.device_name))
    except (RuntimeError, OSError, ValueError, KeyError, psycopg2.Error) as exc:
        parser.exit(1, f"❌ Provisioning failed: {exc}\n")


if __name__ == "__main__":
    main()