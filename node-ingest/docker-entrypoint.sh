#!/bin/sh
set -eu

ADMIN_USER="${DYNSEC_ADMIN_USER:-admin}"
ADMIN_PASS="${DYNSEC_ADMIN_PASS:?DYNSEC_ADMIN_PASS is missing}"

: "${INGESTORUSER:?INGESTORUSER is missing}"
: "${INGESTORPASS:?INGESTORPASS is missing}"

echo "$(date '+%Y-%m-%d %H:%M:%S.%3N') --> Waiting for Mosquitto Dynamic Security..."
echo ""

dynsec() {
    mosquitto_ctrl -h node-hub -p 8883 \
        --cafile /app/certs/ca.crt \
        -u admin -P "$DYNSEC_ADMIN_PASS" dynsec "$@"
}

echo "$(date '+%Y-%m-%d %H:%M:%S.%3N') --> Starting Ingestor service..."
echo ""
echo "$(date '+%Y-%m-%d %H:%M:%S.%3N') --> Creating ingestor role..."

roles=$(dynsec listRoles)
if printf '%s\n' "$roles" | grep -Fxq 'ingestor-role'; then
    echo "Role ingestor-role already exists. Deleting..."
    dynsec deleteRole ingestor-role
fi

dynsec createRole ingestor-role
dynsec addRoleACL ingestor-role subscribePattern "devices/#" allow 10
dynsec addRoleACL ingestor-role publishClientReceive "devices/#" allow 10
dynsec addRoleACL ingestor-role subscribePattern "secured/#" allow 10
dynsec addRoleACL ingestor-role publishClientReceive "secured/#" allow 10
dynsec addRoleACL ingestor-role subscribePattern '$SYS/#' allow 10
dynsec addRoleACL ingestor-role publishClientReceive '$SYS/#' allow 10
printf 'Done.\n\n'

echo "$(date '+%Y-%m-%d %H:%M:%S.%3N') --> Creating ingestor client..."
clients=$(dynsec listClients)

if printf '%s\n' "$clients" | grep -Fxq "$INGESTORUSER"; then
    echo "Client $INGESTORUSER already exists. Deleting..."
    dynsec deleteClient "$INGESTORUSER"
fi

echo "Creating client $INGESTORUSER..."
dynsec createClient "$INGESTORUSER"
dynsec setClientPassword "$INGESTORUSER" "$INGESTORPASS"
#dynsec createClient "$INGESTORUSER" -p "$INGESTORPASS"
dynsec setClientId "$INGESTORUSER" "$INGESTORUSER"
dynsec addClientRole "$INGESTORUSER" ingestor-role 10
printf 'Done.\n\n'

echo "$(date '+%Y-%m-%d %H:%M:%S.%3N') --> Configure the Anonymous and authenticated access..."
roles=$(dynsec listRoles)

if printf '%s\n' "$roles" | grep -Fxq 'anonymous_devices'; then
    echo "Role anonymous_devices already exists. Deleting..."
    dynsec deleteRole anonymous_devices
fi

echo "$(date '+%Y-%m-%d %H:%M:%S.%3N') --> Creating anonymous devices role..."
dynsec createRole anonymous_devices
dynsec addRoleACL anonymous_devices publishClientReceive 'secured/#' deny 20
dynsec addRoleACL anonymous_devices publishClientReceive 'devices/#' allow 10
dynsec addRoleACL anonymous_devices publishClientSend 'secured/#' deny 20
dynsec addRoleACL anonymous_devices publishClientSend 'devices/#' allow 10
dynsec addRoleACL anonymous_devices subscribePattern 'secured/#' deny 20
dynsec addRoleACL anonymous_devices subscribePattern 'devices/#' allow 10
printf 'Done.\n\n'

echo "$(date '+%Y-%m-%d %H:%M:%S.%3N') --> Configuring anonymous group..."
groups=$(dynsec listGroups)

if ! printf '%s\n' "$groups" | grep -Fxq 'anonymous'; then
    echo "Creating anonymous group..."
    dynsec createGroup anonymous
fi

echo "Updating anonymous group role..."
dynsec removeGroupRole anonymous anonymous_devices 2>/dev/null || true
dynsec addGroupRole anonymous anonymous_devices 10
dynsec setAnonymousGroup anonymous
printf 'Done.\n\n'



echo "$(date '+%Y-%m-%d %H:%M:%S.%3N') --> Creating authenticated devices role..."
roles=$(dynsec listRoles)
if printf '%s\n' "$roles" | grep -Fxq 'authenticated_devices'; then
    printf 'Role authenticated_devices already exists. Deleting...\n'
    dynsec deleteRole authenticated_devices
fi

printf 'Creating authenticated devices role and configuring ACLs...\n'
dynsec createRole authenticated_devices
dynsec addRoleACL authenticated_devices publishClientSend 'secured/%u/#' allow 10
dynsec addRoleACL authenticated_devices subscribePattern 'secured/#' allow 10
dynsec addRoleACL authenticated_devices publishClientReceive 'secured/#' allow 10
printf 'Done.\n\n'

echo "$(date '+%Y-%m-%d %H:%M:%S.%3N') --> Starting Python ingestor..."
#echo "Initialization completed. Keeping container running..."
#exec sleep infinity

#dynsec createGroup anonymous
#dynsec addGroupRole anonymous anonymous_devices
#dynsec setAnonymousGroup anonymous
#printf 'Done.\n\n'
#dynsec createGroup anonymous
#dynsec addGroupRole anonymous anonymous_devices
#dynsec setAnonymousGroup anonymous

# Move authenticated devices to secured/#.
#dynsec createRole authenticated_devices
#dynsec addRoleACL authenticated_devices publishClientSend 'secured/%u/#' allow 10
#dynsec addRoleACL authenticated_devices subscribePattern 'secured/#' allow 10
#dynsec addRoleACL authenticated_devices publishClientReceive 'secured/#' allow 10

# Remove the previous authenticated grants if they are present.
#dynsec removeRoleACL authenticated_devices publishClientSend 'devices/%u/#'
#dynsec removeRoleACL authenticated_devices subscribePattern 'devices/#'
#dynsec removeRoleACL authenticated_devices publishClientReceive 'devices/#'

# Block delivery from the anonymous tree to authenticated devices in this role.
#dynsec addRoleACL authenticated_devices publishClientReceive 'devices/#' deny 20

#dynsec createRole anonymous_devices
#dynsec addRoleACL anonymous_devices publishClientSend "devices/#" allow 10
#dynsec addRoleACL anonymous_devices subscribePattern "devices/#" allow 10
#dynsec createGroup anonymous
#dynsec addGroupRole anonymous anonymous_devices
#dynsec setAnonymousGroup anonymous
#printf 'Done.\n\n'

#echo "Configure the authenticated access..."
#dynsec createRole authenticated_devices
#dynsec addRoleACL authenticated_devices publishClientSend 'devices/%u/#' allow 10
#dynsec addRoleACL authenticated_devices subscribePattern 'devices/#' allow 10
#dynsec addRoleACL authenticated_devices publishClientReceive 'devices/#' allow 10

#dynsec createClient pi1
#dynsec setClientId pi1 pi1
#dynsec addClientRole pi1 authenticated_devices 10
#dynsec getClient pi1

#echo "Creating ingestor role... New version123"
#dynsec createRole ingestor-role || true
#mosquitto_ctrl -h node-hub -u "$ADMIN_USER" -P "$ADMIN_PASS" dynsec createRole ingestor-role || true
#mosquitto_ctrl -h node-hub -p 8883 --cafile /app/certs/ca.crt -u admin -P "$DYNSEC_ADMIN_PASS" dynsec createRole ingestor-role || true

#echo "Adding ingestor ACLs..."
#dynsec addRoleACL ingestor-role subscribePattern "devices/#" allow 10 || true
#dynsec addRoleACL ingestor-role publishClientReceive "devices/#" allow 10 || true 
#dynsec addRoleACL ingestor-role subscribePattern "secured/#" allow 10 || true
#dynsec addRoleACL ingestor-role publishClientReceive "secured/#" allow 10 || true
#dynsec addRoleACL ingestor-role subscribePattern '$SYS/#' allow 10 || true
#dynsec addRoleACL ingestor-role publishClientReceive '$SYS/#' allow 10 || true
#printf 'Done.\n\n'

#printf 'Done.\n\n'

exec python -u ingest.py