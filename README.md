# RESTORA Foundation Release 1

A Django foundation for hospitality operations, with working restaurant, stock, rooms, events, customer, and staff scheduling workflows.

## Quick start with Docker (Windows 10/11 or cloud)

1. Install Docker Desktop and start its Linux container engine.
2. Copy `.env.example` to `.env`; set a long random `SECRET_KEY` and a unique `POSTGRES_PASSWORD`.
3. Run `docker compose up --build`.
4. In another terminal run `docker compose exec web python manage.py createsuperuser`.
5. Register the company owner at `http://localhost:8000/accounts/register/`, or create an admin user with the command above. API docs are at `/api/docs/`.

PostgreSQL 16 data persists in the `postgres_data` named volume. For cloud, use managed PostgreSQL and Redis services through `DATABASE_URL` and `REDIS_URL`, set `DEBUG=0`, and configure `ALLOWED_HOSTS`, HTTPS proxy, TLS termination, backups and secret storage. Do not expose databases publicly. Configure `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, and `DEFAULT_FROM_EMAIL` for password-reset delivery; local development defaults to printing reset links to the console.

For detailed LAN and cloud instructions, see [DEPLOYMENT.md](DEPLOYMENT.md). The provider-neutral managed-database cloud Compose path is `compose.cloud.yaml`; run it on a provisioned Linux VM with `scripts/deploy-cloud.sh` after configuring `.env.cloud` and HTTPS ingress. GitHub Actions checks migrations/tests and builds the container on pushes and pull requests. The project does not provision cloud resources, publish an image, or deploy automatically.

For the builder's automated checks and end-to-end smoke-test sequence, see [RELEASE_TESTING.md](RELEASE_TESTING.md). On Windows, run `scripts\test-docker-windows.bat` from PowerShell after starting Compose.

## Windows local development

Install Python 3.12 and PostgreSQL 16. In PowerShell, set a `DATABASE_URL` for the local service or temporarily remove it to use SQLite for development. Run `scripts/setup-windows.bat` from the extracted project to install at `D:\RESTORA`; configure `D:\RESTORA\.env` when prompted. The LAN server runs Uvicorn/ASGI for the authenticated kitchen WebSocket. Allow port 8000 only on trusted private networks and configure `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` with the host's LAN name/address. Production should run behind a TLS reverse proxy.

Alternatively use `scripts/start-docker-windows.bat` after configuring `.env`.

To add sample records to an existing account, run `python manage.py seed_demo --email owner@example.com` after migrations and user creation. The command safely creates a demo workspace, menu, recipe, opening stock, customer, table and room.

## API

Session login is available at `/accounts/login/`; obtain/refresh JWT at `/api/token/` and `/api/token/refresh/`. API schema and Swagger UI: `/api/schema/`, `/api/docs/`. Django admin: `/admin/`. Health: `/api/health/`.

## Working modules

- **POS and billing:** create orders with menu lines at `/api/operations/orders/`. Send orders to `/send-to-kitchen/`; close them to issue an immutable invoice with tax. Record immutable, idempotent payments at `/api/operations/invoices/{id}/payments/`.
- **Tables, reservations, and KOT:** `/api/operations/tables/`, `/api/operations/reservations/`, and `/api/operations/kitchen-tickets/`. Reservation periods cannot overlap at a table. Kitchen tickets advance queued → preparing → ready → served.
- **Realtime kitchen display:** Connect with the authenticated session to `ws://<host>/ws/outlets/{outlet-uuid}/kitchen/`. The server sends an initial active-ticket snapshot and pushes ticket creation/status changes to that outlet group. Docker Compose uses Redis for cross-worker fan-out; local single-process development uses the in-memory channel layer.
- **Menu, recipes, inventory, and purchasing:** `/api/operations/menu-categories/`, `/api/operations/menu-items/`, `/api/operations/recipes/`, `/api/operations/inventory-items/`, `/api/operations/stock-movements/`, and `/api/operations/purchase-orders/`. Purchase receipts append stock once; configured recipes consume stock on invoicing; insufficient stock blocks invoice issuance. Stock movements are append-only and idempotent.
- **Customers, hotel rooms and housekeeping, banquets, staff scheduling, and payroll records:** `/api/operations/customers/`, `/api/operations/rooms/`, `/api/operations/room-bookings/`, `/api/operations/housekeeping/`, `/api/operations/banquet-events/`, `/api/operations/staff/`, `/api/operations/shifts/`, `/api/operations/payroll-runs/`, and `/api/operations/payroll-entries/`. Booking and staff shift overlaps are validated. Room booking transitions update room status. Payroll runs calculate net pay from entered gross and deduction amounts, require owner/administrator approval, and freeze entries after approval. Marking paid records a payout reference; it does not initiate a bank transfer or calculate statutory withholding.
- **Company team access:** `/api/memberships/` lets owners and administrators list members and add already-registered users with a role. Only an owner can grant the owner role, and the last owner cannot be removed. Create user accounts through Django admin or the configured account-registration process before assigning company membership.
- **GST and accounting foundation:** Set the company's GST state code and each outlet's state code in `/api/companies/` and `/api/outlets/`. Invoices split tax into CGST/SGST for matching configured states and IGST for differing configured states. `/api/finance/accounts/` exposes the chart of accounts, `/api/finance/journals/` accepts balanced manual journals and lists immutable automatic entries, and `/api/finance/trial-balance/?company={uuid}` reports totals. Invoice, payment, and purchase receipt events post double-entry journals.
- **Dashboard:** `/` shows live counts and links to the authenticated module endpoints.
- **Customer ordering:** Each active outlet has a public menu and pay-at-venue ordering page at `/order/<outlet-uuid>/`. It creates an audited `online` channel order with quantity validation, immutable item price/tax snapshots, and a form idempotency key. Staff still review the order and send it to the kitchen; the page does not collect online payment.
- **Account access:** owners can register at `/accounts/register/`; `/accounts/password_change/` and `/accounts/password_reset/` provide password management and reset.

## Data and extension points

Business records use UUID primary keys and API querysets are scoped to company membership. Important operational changes are audited. Manager permissions protect company/outlet configuration, menu and recipe setup, room/staff setup, payroll, and accounting setup; operational staff can run daily orders, kitchen, customer, booking, housekeeping, and stock workflows. Invoices, payments, stock movements, and posted journals are append-only. GST splitting uses configured company/outlet state codes and menu tax rate; it does not file returns or cover every tax rule, exemption, credit note, or invoice format. The accounting ledger posts sales, payments, and received purchase value; it is not a complete statutory accounting package. Payroll records are supported, but statutory payroll calculations and bank disbursements are not.

The project is stateless at the web tier and PostgreSQL is configured through `DATABASE_URL`, so local and cloud database endpoints can be deployed separately. No local/cloud synchronization is implemented. Before any local/cloud synchronization, implement and test durable outbox/inbox processing, idempotency keys, retry/dead-letter behavior, and conflict policies that reject silent overwrites of financial, stock, and invoice records. Financial and stock records must not be merged by copying or overwriting databases.

## Development

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
python manage.py test
```
