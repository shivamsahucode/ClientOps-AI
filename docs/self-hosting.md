# Self-host ClientOps

Use a single trusted Linux host with persistent Docker volumes. This is a single-replica pilot with planned downtime for maintenance. Budget for local disk, memory, electricity and backup media. No cloud account or paid API is required. Initial builds need access to package and image registries unless mirrored locally.

## Install

Use a reviewed checkout and run commands from its root as a trusted Docker operator. Install Docker Engine with Compose v2.24 or later, Bash, OpenSSL, Python 3.10+ and Python cryptography. On Ubuntu with Docker already installed, run `sudo apt install python3 python3-cryptography openssl`. Check `docker info` and `docker compose version`.

For a local trial run `bash deploy/install.sh`. Enter the owner email and accept the loopback origin https://127.0.0.1:18443. The wizard generates a 30-day self-signed certificate. Verify the certificate against `deploy/state/tls/fullchain.pem` before trusting it locally.

For a fresh company installation, use an existing DNS name and matching certificate with an unencrypted private key. Replace the example address with a local interface. Ensure the host itself can resolve and reach the origin.

```bash
bash deploy/install.sh --origin https://ops.example.org --bind 192.168.1.20 \
  --email owner@example.org --certificate /secure/fullchain.pem --key /secure/key.pem
python3 deploy/manage.py health
```

Restrict inbound access to the intended network and HTTPS port. Only Nginx publishes a port. Keep the databases, Keycloak administration, OPA and Temporal private. Replace the certificate and key in `deploy/state/tls` before expiry, preserving permissions. Run the following with the base stack.

```bash
dc() { docker compose --env-file deploy/state/env -f deploy/compose.yaml "$@"; }
dc exec proxy nginx -t && dc exec proxy nginx -s reload
dc ps
dc logs --tail 100 api worker
```

Treat logs as sensitive. Avoid printing expanded Compose configuration. Rerun the installer without arguments to retry an existing configuration. Preserve the private state directory and restrict it to the operator.

## First login and local services

Sign in as `pilot-owner` using `CLIENTOPS_FIRST_PASSWORD` from `deploy/state/env` privately. Change the password, enroll an authenticator and create the organization. Keep the Keycloak administrator credential separate. Changing bootstrap variables alone does not rotate existing database or identity credentials. Provision users through private identity administration and verify emails and MFA. Configure company STARTTLS mail in `deploy/state/api.env` if needed using CLIENTOPS_SMTP_HOST, CLIENTOPS_SMTP_PORT, CLIENTOPS_SMTP_FROM, CLIENTOPS_SMTP_USER and CLIENTOPS_SMTP_PASSWORD.

For existing Ollama set CLIENTOPS_OLLAMA_URL in `deploy/state/env` to a trusted, container-reachable private endpoint. Docker Desktop can use `http://host.docker.internal:11434`. Alternatively set `COMPOSE_PROFILES=ai` there and use the bundled service. Apply changes with `python3 deploy/manage.py install`. For the bundled service use `dc exec ollama ollama list` and pull approved models locally, for example `dc exec ollama ollama pull llama3.2:latest`. Review model licenses, storage and memory before downloading. Keep inference private.

For sandbox execution, provision a separate isolated rootless Docker engine with mutual TLS on port 2376. Build `docker build -t clientops-sandbox:23 sandbox` on that engine from the same source. Set SANDBOX_HOST in the deployment env to the certificate hostname. Place ca.pem, cert.pem and key.pem in `deploy/state/engine/` readable by worker UID 10001 only. This directory enables the sandbox overlay in the controller. Reapply install and test with a disposable repository. Never mount the production Docker socket. Restrict engine access and egress.

## Acceptance and monitoring

Schedule `python3 deploy/manage.py health` from the checkout with a local scheduler and alert on failure. Monitor disk capacity, backup age and certificate expiry independently. Verify login, start a synthetic investigation, check the reviewed diagnosis and analytics, then verify an answer from a known knowledge document.

On a disposable pilot, run `CLIENTOPS_TEST_LOCAL_LLM=1 python3 deploy/live_test.py` with frontend dependencies, Node and Chrome installed. Set CHROME_PATH to the browser executable. This creates a temporary identity and leaves synthetic organization and incident data after deleting the identity.

## Backup and upgrade

Reserve a maintenance window. The controller stops writers, saves encrypted dumps of clientops, keycloak, temporal and temporal_visibility, and restarts services. Allow memory for a full database dump. Schedule regular backups and check health after each run.

```bash
python3 deploy/manage.py backup
python3 deploy/backup.py drill --archive deploy/backups/REPLACE_WITH_TIMESTAMP
```

Replace `REPLACE_WITH_TIMESTAMP` with the generated directory name and preserve that name during copying. Keep offline copies of archives and a separately protected copy of the complete matching deploy/state directory including backup.key. Loss of the key prevents recovery. Retain the source revision and images. Back up external repositories, model storage and other integrations separately. Define retention and rehearse recovery before expiring older copies.

For an upgrade, record the old revision, save matching state and verify a backup. Check out reviewed changes in place, preserving private files. Run `bash deploy/upgrade.sh pilot-31-2` with a fresh release tag. The controller builds, backs up, switches release and checks readiness. Confirm login and prior incident history. If migrations fail, keep traffic stopped and recover the prior revision and matching data on a clean host.

## Disaster recovery

Isolate the original writers. On a fresh host restore the matching source, private state and archive with original permissions. Use empty volumes only. Keep DNS and external integrations isolated until validation. Substitute the archive name before running.

```bash
docker compose --env-file deploy/state/env -f deploy/compose.yaml up -d --wait db identity-db temporal-db
python3 deploy/backup.py recover --archive deploy/backups/REPLACE_WITH_TIMESTAMP
python3 deploy/manage.py install
python3 deploy/manage.py health
```

Verify MFA login, organization boundaries, incident counts and workflow history. Confirm certificates and model access before switching traffic. Keep the old host isolated to prevent duplicate work.
