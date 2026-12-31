#!/bin/sh
set -eu

# Persistent Dynamic Security configuration (matches mosquitto.conf).
DYNSEC_FILE="/mosquitto/data/dynamic-security.json"
: "${DYNSEC_ADMIN_USER:?ERROR: DYNSEC_ADMIN_USER is missing}"
: "${DYNSEC_ADMIN_PASS:?ERROR: DYNSEC_ADMIN_PASS is missing}"

if [ ! -s "$DYNSEC_FILE" ]; then
    echo "Initializing Mosquitto Dynamic Security..."
    rm -f "$DYNSEC_FILE"
    mosquitto_ctrl dynsec init "$DYNSEC_FILE" "$DYNSEC_ADMIN_USER" "$DYNSEC_ADMIN_PASS"
else
    echo "Dynamic Security file already exists, skipping init."
fi
chown mosquitto:mosquitto "$DYNSEC_FILE"
chmod 600 "$DYNSEC_FILE"

CERT_DIR="/mosquitto/config/certs"
SHARED_CERT_DIR="/shared-certs"
MQTT_PUBLIC_IP="${MQTT_PUBLIC_IP:-80.186.144.43}"
mkdir -p "$CERT_DIR" "$SHARED_CERT_DIR"

# Never silently replace an existing CA: clients trust its public certificate.
if [ ! -f "$CERT_DIR/ca.crt" ] || [ ! -f "$CERT_DIR/ca.key" ]; then
    if [ -e "$CERT_DIR/ca.crt" ] || [ -e "$CERT_DIR/ca.key" ]; then
        echo "ERROR: Incomplete CA certificate/key pair; refusing to replace CA."
        exit 1
    fi
    echo "Generating MQTT CA certificate..."
    openssl req -x509 -newkey rsa:4096 -nodes \
        -keyout "$CERT_DIR/ca.key" \
        -out "$CERT_DIR/ca.crt" \
        -days 365 \
        -subj "/CN=MQTT Test CA" \
        -addext "keyUsage=critical,keyCertSign,cRLSign"
fi

# Server certificate can be replaced without regenerating the CA.
if [ ! -f "$CERT_DIR/server.crt" ] || [ ! -f "$CERT_DIR/server.key" ]; then
    echo "Generating MQTT server certificate..."
    openssl genrsa -out "$CERT_DIR/server.key" 2048
    openssl req -new \
        -key "$CERT_DIR/server.key" \
        -out "$CERT_DIR/server.csr" \
        -subj "/CN=node-hub"
    cat > "$CERT_DIR/server.ext" <<EOF
subjectAltName=IP:${MQTT_PUBLIC_IP},DNS:node-hub,DNS:localhost
extendedKeyUsage=serverAuth
EOF
    openssl x509 -req \
        -in "$CERT_DIR/server.csr" \
        -CA "$CERT_DIR/ca.crt" \
        -CAkey "$CERT_DIR/ca.key" \
        -CAcreateserial \
        -out "$CERT_DIR/server.crt" \
        -days 365 \
        -sha256 \
        -extfile "$CERT_DIR/server.ext"
    echo "MQTT server certificate generated."
fi

# Broker must be able to read its private key after dropping privileges.
chown mosquitto:mosquitto "$CERT_DIR/server.key"
chmod 600 "$CERT_DIR/server.key"
chmod 600 "$CERT_DIR/ca.key"
chmod 644 "$CERT_DIR/server.crt" "$CERT_DIR/ca.crt"
chmod 755 "$CERT_DIR"

# Export the public CA on EVERY startup, including after host folder deletion.
if [ -d "$SHARED_CERT_DIR/ca.crt" ]; then
    echo "ERROR: $SHARED_CERT_DIR/ca.crt is a directory, expected a file."
    exit 1
fi
if [ ! -f "$SHARED_CERT_DIR/ca.crt" ] || \
   ! cmp -s "$CERT_DIR/ca.crt" "$SHARED_CERT_DIR/ca.crt"; then
    cp "$CERT_DIR/ca.crt" "$SHARED_CERT_DIR/ca.crt"
    chmod 644 "$SHARED_CERT_DIR/ca.crt"
    echo "Public CA certificate exported."
else
    echo "Public CA certificate already up to date."
fi

exec mosquitto -c /mosquitto/config/mosquitto.conf