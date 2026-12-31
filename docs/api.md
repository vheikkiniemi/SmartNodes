# TLS certificates

The build generates `ca.crt` in this directory. MQTT clients use it to verify the broker’s TLS certificate.

`ca.crt` is excluded from Git. This README keeps the `certs/` directory in the repository so it is available after cloning.