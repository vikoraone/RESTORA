# RESTORA builder test guide

## Automated checks

From PowerShell in `D:\RESTORA\RESTORA`, start the normal Docker services and run:

```powershell
docker compose up -d --build
scripts\test-docker-windows.bat
```

The script runs Django system checks, verifies that model changes have migrations, and runs the full test suite against Django's isolated test database. It does not run sample business transactions against the live development database. The suite covers account registration, company/outlet/team permissions, demo setup repeatability, POS/KOT/invoices/payments, stock/purchasing, reservations, room bookings/housekeeping, banquets, shift scheduling, payroll, accounting and WebSocket access.

## Manual API smoke test

Use a disposable development database or a separate demo company. Sign in and use `/api/docs/`:

1. Create the company and an outlet. Add an already-registered user at `/api/memberships/` as `staff`, then confirm staff can place orders but cannot change the menu or post manual journals.
2. Add a menu category/item, inventory item, and recipe. Record opening stock with a unique idempotency key.
3. Create a dine-in order; confirm its table becomes occupied. Send it to kitchen, advance the KOT through `preparing`, `ready`, and `served`, then verify the order state follows. Close it to issue the invoice; record a payment and verify the balance reaches zero.
4. Create a reservation and seat/complete it. The table should move to occupied then available. Create a room and booking; check in/out, complete and inspect a housekeeping task, and confirm the room becomes available. Test maintenance and release-maintenance actions.
5. Create a banquet lead and transition it to confirmed/completed. Create overlapping staff shifts and confirm the overlap is rejected. Create a payroll run and entry, approve it, and mark it paid with a reference.
6. Create a draft purchase order, edit its lines, place it, receive it, and confirm stock and a balanced purchase journal are recorded once.
7. Check `/api/operations/summary/`, `/api/finance/trial-balance/?company=<uuid>`, `/api/health/`, the dashboard, and the outlet public order URL shown on the dashboard. Public orders are pay-at-venue.

The tests validate the current workflow boundaries. Local/cloud synchronization, online payment processing, statutory tax filing, statutory payroll calculations, and bank transfers are not included in this release. Cloud configuration is prepared but not deployed; the `compose.cloud.yaml` path needs a real host, domain/HTTPS ingress, managed PostgreSQL/Redis, and production secrets before release.
