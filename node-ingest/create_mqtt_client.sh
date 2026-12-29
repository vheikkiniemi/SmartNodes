#!/bin/sh
set -eu

if [ "$#" -ne 1 ]; then
    printf 'Usage: %s <client-id>\n' "$0" >&2
    exit 2
fi

client_id=$1
case "$client_id" in
    ''|-*|*[!A-Za-z0-9_-]*)
        printf 'Use letters, digits, underscores or hyphens, with no leading hyphen.\n' >&2
        exit 2
        ;;
esac
: "${DYNSEC_ADMIN_PASS:?DYNSEC_ADMIN_PASS is required}"

role=${MQTT_DEVICE_ROLE:-authenticated_devices}
ca_file=${MQTT_CA_FILE:-/app/certs/ca.crt}

if [ ! -r "$ca_file" ]; then
    printf 'Cannot read CA certificate: %s\n' "$ca_file" >&2
    exit 1
fi

dynsec() {
    mosquitto_ctrl -h "${MQTT_TLS_HOST:-node-hub}" \
        -p "${MQTT_TLS_PORT:-8883}" --cafile "$ca_file" \
        -u "${DYNSEC_ADMIN_USER:-admin}" -P "$DYNSEC_ADMIN_PASS" dynsec "$@"
}

# Check the role before creating anything. Keep stdout for the password.
dynsec getRole "$role" >&2
password=$(python -c 'import secrets; print(secrets.token_urlsafe(9))')

# Supply the password and its confirmation through stdin.
printf '%s\n%s\n' "$password" "$password" | dynsec createClient "$client_id" >&2

if ! dynsec setClientId "$client_id" "$client_id" >&2 ||
   ! dynsec addClientRole "$client_id" "$role" 10 >&2 ||
   ! dynsec getClient "$client_id" >&2; then
    printf 'Setup did not finish. Check account %s on the broker before retrying.\n' "$client_id" >&2
    exit 1
fi

printf '%s\n' "$password"
