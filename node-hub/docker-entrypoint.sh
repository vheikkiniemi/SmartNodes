#!/bin/sh
set -e

# Mosquitto Dynamic Security configuration
DYNSEC_FILE="/mosquitto/config/dynamic-security.json"

if [ -z "$DYNSEC_ADMIN_USER" ]; then
  echo "ERROR: DYNSEC_ADMIN_USER is missing"
  exit 1
fi

if [ -z "$DYNSEC_ADMIN_PASS" ]; then
  echo "ERROR: DYNSEC_ADMIN_PASS is missing"
  exit 1
fi

if [ ! -s "$DYNSEC_FILE" ]; then
  echo "Initializing Mosquitto Dynamic Security..."
  rm -f "$DYNSEC_FILE"
  mosquitto_ctrl dynsec init "$DYNSEC_FILE" "$DYNSEC_ADMIN_USER" "$DYNSEC_ADMIN_PASS"
  chown mosquitto:mosquitto "$DYNSEC_FILE"
  chmod 600 "$DYNSEC_FILE"
else
  echo "Dynamic Security file already exists, skipping init."
fi

# Generate TLS certificates if they don't exist
CERT_DIR="/mosquitto/config/certs"
mkdir -p "$CERT_DIR"

if [ ! -f "$CERT_DIR/server.crt" ] || [ ! -f "$CERT_DIR/server.key" ]; then

    echo "Generating MQTT TLS certificates..."

    # Generate CA certificate
    openssl req -x509 -newkey rsa:4096 -nodes \
        -keyout "$CERT_DIR/ca.key" \
        -out "$CERT_DIR/ca.crt" \
        -days 365 \
        -subj "/CN=MQTT Test CA"

    # Generate server private key
    openssl genrsa -out "$CERT_DIR/server.key" 2048

    # Generate server certificate signing request
    openssl req -new \
        -key "$CERT_DIR/server.key" \
        -out "$CERT_DIR/server.csr" \
        -subj "/CN=mqtt.example.com"

    # Sign server certificate
    openssl x509 -req \
        -in "$CERT_DIR/server.csr" \
        -CA "$CERT_DIR/ca.crt" \
        -CAkey "$CERT_DIR/ca.key" \
        -CAcreateserial \
        -out "$CERT_DIR/server.crt" \
        -days 365 \
        -sha256

    chmod 600 "$CERT_DIR/server.key"
    chmod 644 "$CERT_DIR/server.crt" "$CERT_DIR/ca.crt"

    echo "TLS certificates generated."

    # Export public CA certificate for MQTT clients
    SHARED_CERT_DIR="/shared-certs"

    mkdir -p "$SHARED_CERT_DIR"

    if [ -f "$CERT_DIR/ca.crt" ]; then
        if [ -d "$SHARED_CERT_DIR/ca.crt" ]; then
            echo "ERROR: $SHARED_CERT_DIR/ca.crt is a directory, expected a file."
            exit 1
        fi

        cp "$CERT_DIR/ca.crt" "$SHARED_CERT_DIR/ca.crt"
        chmod 644 "$SHARED_CERT_DIR/ca.crt"

        echo "Public CA certificate exported to $SHARED_CERT_DIR/ca.crt"
    else
        echo "ERROR: CA certificate not found: $CERT_DIR/ca.crt"
        exit 1
    fi
fi

# Always ensure correct permissions
chown mosquitto:mosquitto "$CERT_DIR/server.key"
chmod 600 "$CERT_DIR/server.key"

chmod 644 "$CERT_DIR/server.crt" "$CERT_DIR/ca.crt"

# Start Mosquitto
exec mosquitto -c /mosquitto/config/mosquitto.conf