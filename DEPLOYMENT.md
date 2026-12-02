# RESTORA deployment guide

## Windows office LAN

Use Docker Desktop with Linux containers. From PowerShell in `D:\RESTORA\RESTORA`:

```powershell
Copy-Item .env.example .env
# Edit .env and set a unique SECRET_KEY and POSTGRES_PASSWORD.
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
```

Open `http://localhost:8000/` (or the host port configured in `compose.yaml`). To let other office computers use RESTORA, set `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` to the server's LAN name/IP, publish the web port on the private LAN only, and configure Windows Firewall for that private network. Do not publish PostgreSQL or Redis ports. Back up the Docker volume `postgres_data` before upgrades.

## Cloud VM with external managed services

The cloud Compose configuration is provider-neutral and expects a Linux VM with Docker Compose, managed PostgreSQL 16 and managed Redis reachable over private networking. The application image does not include either database service. Put TLS at a managed load balancer or reverse proxy; terminate HTTPS there and forward `X-Forwarded-Proto: https` to the application. Do not expose the app port publicly without this HTTPS ingress.

1. Copy `.env.cloud.example` to `.env.cloud` and replace every placeholder with real deployment values. Set the exact public hostname in `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`, a unique random Django secret, private managed-service URLs, and SMTP credentials. Never commit `.env.cloud`.
2. Configure managed PostgreSQL 16 and Redis to accept connections only from the VM/private network. Enable provider backups, encryption, monitoring, and restore procedures.
3. From a Linux VM with Docker Compose and `curl` installed, run `chmod +x scripts/deploy-cloud.sh` once, then `RESTORA_HEALTHCHECK_URL=https://<your-host>/api/health/ ./scripts/deploy-cloud.sh`. The script checks required deployment settings, builds the app, runs migrations before updating the web service, and waits for the public HTTPS health endpoint. It does not create cloud resources or alter DNS, firewall, TLS ingress, PostgreSQL, or Redis.
4. Register the company owner at `/accounts/register/` or create an administrator with `docker compose -f compose.cloud.yaml exec web python manage.py createsuperuser`.

Keep the previous image available for rollback. Review migration reversibility and take a database backup before production migrations. The GitHub Actions workflow runs checks and builds the container image; it does not publish an image or deploy it. The cloud script operates on an already-provisioned VM and services; it does not provision cloud resources, configure a domain/certificate, or configure provider-specific backups and alerts.

## Data and synchronization boundaries

Local and cloud instances can each use independent PostgreSQL endpoints. There is no local/cloud synchronization in this release. Do not copy or merge databases as a substitute: invoice, payment, posted-journal, and stock-movement records are append-only within an instance, and any future synchronization needs durable outbox/inbox delivery, idempotency, retries, and explicit conflict handling before financial or stock data is synchronized.

Public outlet order pages use `/order/<outlet-uuid>/`. They create normal `online` channel orders and collect payment at the venue; no online payment gateway is configured. GST/tax amounts and payroll entries remain configurable operational records and do not implement statutory return filing, statutory payroll calculations, or bank transfers.
