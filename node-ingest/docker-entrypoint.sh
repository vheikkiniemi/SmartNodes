#!/bin/sh
set -eu

ADMIN_USER="${DYNSEC_ADMIN_USER:-admin}"
ADMIN_PASS="${DYNSEC_ADMIN_PASS:?DYNSEC_ADMIN_PASS is missing}"

: "${INGESTORUSER:?INGESTORUSER is missing}"
: "${INGESTORPASS:?INGESTORPASS is missing}"

dynsec() {
    mosquitto_ctrl -h node-hub -p 8883 \
        --cafile /app/certs/ca.crt \
        -u admin -P "$DYNSEC_ADMIN_PASS" dynsec "$@"
}

check_ingestor() {
    mosquitto_sub -h node-hub -p 8883 --cafile /app/certs/ca.crt \
    -i "$INGESTORUSER" -u "$INGESTORUSER" -P "$INGESTORPASS" \
    -t '$SYS/broker/uptime' "$@"
}

# ----------------------------------------------------------- #

printf '⚒️  %s➡️  Waiting for Mosquitto Dynamic Security... ' \
    "$(date '+%Y-%m-%d %H:%M:%S.%3N')"
printf '✅ \n\n'

# ----------------------------------------------------------- #

printf '⚒️  %s➡️  Configuring role and client for the ingestor...\n' \
    "$(date '+%Y-%m-%d %H:%M:%S.%3N')"
printf '1️⃣  Creating ingestor role... '

roles=$(dynsec listRoles)
if printf '%s\n' "$roles" | grep -Fxq 'ingestor-role'; then
    printf '⚠️  The ingestor already exists and deleted... '
    dynsec deleteRole ingestor-role
fi

dynsec createRole ingestor-role
dynsec addRoleACL ingestor-role subscribePattern '$SYS/#' allow 10
dynsec addRoleACL ingestor-role publishClientReceive '$SYS/#' allow 10
dynsec addRoleACL ingestor-role subscribePattern "devices/#" allow 20
dynsec addRoleACL ingestor-role publishClientReceive "devices/#" allow 20
dynsec addRoleACL ingestor-role subscribePattern "secured/#" allow 30
dynsec addRoleACL ingestor-role publishClientReceive "secured/#" allow 30
printf '✅ \n'

printf '2️⃣  Creating the client %s... ' "$INGESTORUSER"
clients=$(dynsec listClients)

if printf '%s\n' "$clients" | grep -Fxq "$INGESTORUSER"; then
    printf '⚠️  Client %s already exists. Deleting... ' "$INGESTORUSER"
    dynsec deleteClient "$INGESTORUSER"
fi

: "${INGESTORPASS:?Set INGESTORPASS first}"
dynsec createClient "$INGESTORUSER" -p "$INGESTORPASS" -c "$INGESTORUSER" || exit 1
dynsec addClientRole "$INGESTORUSER" ingestor-role 10 || exit 1

if check_ingestor -C 1 -W 20 >/dev/null; then
    printf '✅ \n\n'
else
    printf '❌ MQTT check failed for %s.\n' "$INGESTORUSER" >&2
    exit 1
fi

# ----------------------------------------------------------- #
printf '⚒️  %s➡️  Configuring access for the Anonymous users...\n' \
    "$(date '+%Y-%m-%d %H:%M:%S.%3N')"
roles=$(dynsec listRoles)

printf '1️⃣  Creating anonymous devices role... '

if printf '%s\n' "$roles" | grep -Fxq 'anonymous_devices'; then
    printf '⚠️  The anonymous devices already exists and deleted...'
    dynsec deleteRole anonymous_devices
fi

dynsec createRole anonymous_devices
printf '✅ \n'

printf '2️⃣  Adding access controls for the anonymous devices... '
dynsec addRoleACL anonymous_devices publishClientReceive 'secured/#' deny 20
dynsec addRoleACL anonymous_devices publishClientReceive 'devices/#' allow 10
dynsec addRoleACL anonymous_devices publishClientSend 'secured/#' deny 20
dynsec addRoleACL anonymous_devices publishClientSend 'devices/#' allow 10
dynsec addRoleACL anonymous_devices subscribePattern 'secured/#' deny 20
dynsec addRoleACL anonymous_devices subscribePattern 'devices/#' allow 10
printf '✅ \n'

printf '3️⃣  Creating anonymous group... '
groups=$(dynsec listGroups)
if ! printf '%s\n' "$groups" | grep -Fxq 'anonymous'; then

    dynsec createGroup anonymous
fi
printf '✅ \n'

printf '4️⃣  Adding the anonymous devices role to the anonymous group... '
dynsec removeGroupRole anonymous anonymous_devices 2>/dev/null || true
dynsec addGroupRole anonymous anonymous_devices 10
dynsec setAnonymousGroup anonymous
printf '✅ \n\n'

# ----------------------------------------------------------- #
printf '⚒️  %s➡️  Configuring access for the Authenticated users......\n' \
    "$(date '+%Y-%m-%d %H:%M:%S.%3N')"
printf '1️⃣  Creating authenticated devices role... '
roles=$(dynsec listRoles)
if printf '%s\n' "$roles" | grep -Fxq 'authenticated_devices'; then
    printf '⚠️  The authenticated devices already exists and deleted... '
    dynsec deleteRole authenticated_devices
fi

dynsec createRole authenticated_devices
printf '✅ \n'

printf '2️⃣  Adding access controls for the authenticated devices... '
dynsec addRoleACL authenticated_devices publishClientSend 'secured/%u/#' allow 10
dynsec addRoleACL authenticated_devices publishClientSend 'devices/%u/#' allow 10
dynsec addRoleACL authenticated_devices subscribePattern 'secured/#' allow 10
dynsec addRoleACL authenticated_devices subscribePattern 'devices/#' allow 10
dynsec addRoleACL authenticated_devices publishClientReceive 'secured/#' allow 10
dynsec addRoleACL authenticated_devices publishClientReceive 'devices/#' allow 10
printf '✅ \n\n'

printf '⚒️  %s➡️  Starting python based ingestor...\n' \
    "$(date '+%Y-%m-%d %H:%M:%S.%3N')"
exec python -u ingest.py