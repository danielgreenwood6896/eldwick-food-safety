# Job 3 backend — experimental, not production-ready

This directory contains the separate Flask / SQLite development API and serves the companion central development interface at `/central`. **Do not deploy it for real people or food-safety data.** The existing `index.html` and GitHub Pages site remain the Job 2 local-storage prototype. Central mode never reads, migrates, uploads or clears that prototype's IndexedDB. It must be served on the same origin as this API; it is not a GitHub Pages frontend connected to a public backend.

## What is implemented

* Four server-defined areas; users have roles and explicit area memberships. Every API request except login and token-based reset uses an opaque session token; server-side membership and role checks guard area routes.
* Argon2id password hashes; eight-hour bearer sessions with hashed tokens; active status, inspector expiry, logout and revocation on deactivation/password reset. Administrators create and list all roles; managers create, list, deactivate and reactivate staff whose areas are entirely within their own. Reactivation invalidates the old password, and inspector reactivation requires a new future expiry. An administrator/manager can issue a 30-minute, single-use reset token for permitted users. Token delivery is **not** automated: a safe out-of-band channel would be required.
* Area-scoped equipment, suppliers and basic recurring task creation/listing; immutable checklist versions, question validation, optimistic version conflict detection; authenticated checklist and temperature submissions with server-side limit/failure checks. Other supported activity types use a generic description and user-entered pass/fail, not full food-specific validation.
* Records use server UTC submission timestamps, a user ID and name snapshot, area ID, result, corrective action and optional equipment/version reference. Audit, checklist versions, records and corrections have database update/delete guards. Corrections append without changing the original.
* Area/date-filtered JSON record retrieval with UK calendar-day boundaries (including daylight-saving changes), pagination and linked corrections. The separate central interface consumes this API and offers searchable, printable area reports using browser print / save as PDF, including server timestamps, staff attribution and checklist versions.
* Explicit single-record imports require a destination area, a stable globally unique source ID and an original UTC timestamp. Imports are labelled `unverified_import`, retain a separate server submission/import timestamp and are rejected on duplicate source ID. Inspectors receive redacted placeholders for unreviewed imported blobs. No automatic import occurs.

## Important gaps

The central development interface supports memory-only login, authorised area selection, checklist completion and version editing, central records and printable reports. The original Job 2 interface remains separate, local-only and unchanged. Central mode does not yet reproduce all its detailed food-specific forms, dashboard, allergen functionality, setup tools or offline PWA. Other central activity entries are generic and are not equivalent to the original validated forms. Account editing, user administration UI, password-reset UI, and full equipment/supplier/task management are incomplete. There is no mail transport or self-service email reset; issuing a token manually is not a complete operational recovery process. Generic activity rules do not replicate all existing form validation; task completion and recurrence are basic. Access/download logging for inspectors, robust redaction of unrelated personal information, production-grade rate limiting, full security review, automated backup/restore, monitoring, vulnerability review, retention and disaster recovery are missing. Photo parsing is limited to file validation; no malware scanning pipeline exists. An operator with database-file access can bypass SQLite triggers. SQLite does not provide tamper-proof audit logs. No data migration interface has been provided. Do not use real records.

## Local synthetic testing only

From the repository root, in an isolated virtual environment:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r server/requirements-test.txt
python -m pytest -q server/tests
```

For a manual private development instance, set `FOOD_HUB_DB` to an **absolute path outside the repository** on a local private filesystem. There is no default administrator or password. Initialise a fresh private database with `python -m server.cli` and enter a synthetic administrator's details interactively. Start a local-only server with `gunicorn -b 127.0.0.1:8000 server.wsgi:application` and open `http://127.0.0.1:8000/central` on that same machine. The central UI uses same-origin `/api` calls and keeps the session token in tab memory only; reloading requires login. Synthetic manager, staff and EHO accounts must currently be created via the API by an administrator. `FOOD_HUB_ORIGINS` is only necessary for explicitly allowed cross-origin API clients; leave it empty for same-origin use. Never publish a development server to the internet. Passwords, session tokens, databases and backup files must not be committed.

SQLite WAL requires a suitable local filesystem and a single host. Verify backup, locking, durability and recovery on any chosen platform. WAL is not supported over a network filesystem. A public deployment would need an independently reviewed architecture, reliable private persistence, HTTPS, exact CORS configuration, access control, secret management, secure reset delivery, backups and monitoring. SQLite on ephemeral hosting loses data and is unacceptable. The code currently forces WAL; a hosting provider with a networked filesystem is therefore not a verified match. No paid service has been selected or purchased.

## Migration outline — not yet a complete tool

1. Preserve the original browser and create a verified offline export; do not clear IndexedDB.
2. Review and explicitly choose the destination area. Use a stable source namespace per original export/device combined with the original record ID; never generate a new source ID on retry.
3. Preview synthetic imports and reconcile counts first. The import endpoint stores the untouched supplied JSON as unverified historical data, the original timestamp separately from the server import time, and rejects repeated source IDs. An import operator is not asserted to be the original author.
4. Verify records and backups before considering real data. Imports of attachments, conflicting IDs, identity reconciliation, complete schema validation and an audited approval UI remain to be designed and tested.
