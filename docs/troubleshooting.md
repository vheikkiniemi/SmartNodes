# Troubleshooting

## Check running containers

``` bash
docker compose ps
```

## View logs

``` bash
docker logs -f node-hub
docker logs -f node-ingest
docker logs -f node-vault
docker logs -f node-gateway
```

## Check MQTT traffic

``` bash
sudo tcpdump -i any -nn port 1883
sudo tcpdump -i any -nn port 8883
```

# node-vault

## Useful commands

``` bash
docker exec -it node-vault psql -U vault_dbuser -d vault_db
```

```bash
SELECT device_name, is_connected, disconnected_at
FROM devices
WHERE device_name = '<CLIENT_ID>';
```

```bash
SELECT m.topic, m.payload
FROM messages AS m
JOIN devices AS d ON d.device_uid = m.device_uid
WHERE d.device_name = '<CLIENT_ID>'
  AND m.topic = 'devices/<CLIENT_ID>/values'
ORDER BY m.id DESC
LIMIT 1;
```

```bash
```

```bash
```

# node-hub

## Useful commands

```bash
openssl x509 -in certs/ca.crt -noout -subject -issuer \
  -ext basicConstraints,keyUsage
```

```bash
```


Powershell

```powershell
certutil.exe -dump .\certs\ca.crt
```

```powershell
```

# node-ingest

## Useful commands

```bash
docker exec node-ingest python /app/provision_device.py <CLIENT_ID>
```

```bash
dynsec() {
    mosquitto_ctrl -h node-hub -p 8883 \
        --cafile /app/certs/ca.crt \
        -u admin -P "$DYNSEC_ADMIN_PASS" dynsec "$@"
}
dynsec listClients
dynsec listRoles
dynsec listGroups
dynsec getClient <CLIENT_ID>
dynsec getRole authenticated_devices
dynsec getGroup anonymous
dynsec getDefaultACLAccess
```

```bash
check_ingestor() {
    mosquitto_sub -h node-hub -p 8883 --cafile /app/certs/ca.crt \
    -i "$INGESTORUSER" -u "$INGESTORUSER" -P "$INGESTORPASS" \
    -t '$SYS/broker/uptime' "$@"
}
check_ingestor -v -C 1 -W 20 
```

```bash
sub_devices() {
    mosquitto_sub -h node-hub -p 8883 --cafile /app/certs/ca.crt \
    -i "$INGESTORUSER" -u "$INGESTORUSER" -P "$INGESTORPASS" \
    -t 'devices/#' "$@"
}
sub_devices
```

```bash
docker exec node-ingest python -c "import os; print(os.getenv('HUB_PORT', '8883'))"
```

Powershell

```powershell
function sub_devices {
    docker exec -it node-ingest sh -c '
        exec mosquitto_sub -h node-hub -p 8883 --cafile /app/certs/ca.crt \
            -i "$INGESTORUSER" -u "$INGESTORUSER" -P "$INGESTORPASS" \
            -t "secured/#" "$@"
    ' sh @args
}
sub_devices -v 
```