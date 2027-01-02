# Job 3 backend — experimental, not production-ready

This directory contains the separate Flask / SQLite development API and serves the companion central development interface at `/central`. **Do not deploy it for real people or food-safety data.** The existing `index.html` and GitHub Pages site remain the Job 2 local-storage prototype. Central mode never reads, migrates, uploads or clears that prototype's IndexedDB. It must be served on the same origin as this API; it is not a GitHub Pages frontend connected to a public backend.

## What is implemented

* Four server-defined areas; users have roles and explicit area memberships. Every API request except login and token-based reset uses an opaque session token; server-side membership and role checks guard area routes.
* Argon2id password hashes; eight-hour bearer sessions with hashed tokens; active status, inspector expiry, logout and revocation on deactivation/password reset. Administrators create and list all roles; managers create, list, deactivate and reactivate staff whose areas are entirely within their own. Reactivation invalidates the old password, and inspector reactivation requires a new future expiry. An administrator/manager can issue a 30-minute, single-use reset token for permitted users. Token delivery is **not** automated: a safe out-of-band channel would be required.
* Area-scoped equipment, suppliers and basic recurring task creation/listing; immutable checklist versions, question validation, optimistic version conflict detection; authenticated checklist and temperature submissions with server-side limit/failure checks. Other supported activity types use a generic description and user-entered pass/fail, not full food-specific validation.
* Records use server UTC submission timestamps, a user ID and name snapshot, area ID, result, corrective action and optional equipment/version reference. Audit, checklist versions, records and corrections have database update/delete guards. Corrections append without changing the original.
* Area/date-filtered JSON record retrieval with UK calendar-day boundaries (including daylight-saving changes), pagination and linked corrections. The separate central interface consumes this API and offers searchable, printable area reports using browser print / save as PDF, including server timestamps, staff attribution and checklist versions.
* Explicit single-record imports require a destination area, a stable globally unique source ID and an original UTC timestamp. Imports are labelled `unverified_import`, retain a separate server submission/import timestamp and are rejected on duplicate source ID. Inspectors receive redacted placeholders for unreviewed imported blobs. No automatic import occurs.

## Job 3C development-only administration and scheduler

An additive restart-safe upgrade in `migration3c.py` preserves existing rows. Back up a copy and test the upgrade/restore before touching any real database. User/area edits revoke sessions. New development accounts receive a random unusable initial secret and must be activated with a single-use reset token. The token is shown to an authorised operator for **manual secure delivery only**.

Equipment has editable categories and limits, with snapshots in new readings. Existing readings pre-dating Job 3C do not gain retroactive limit snapshots. Tasks support UK wall-time deadlines, recurrence, assignments, closures and append-only completion records. Missing/ambiguous 01:xx deadlines on UK clock-change days are flagged `TIME_UNAVAILABLE`; they are never guessed. Monthly and yearly dates that do not occur in a month are skipped. A task marked complete records completion, not automatic approval of a failed result. Generic task completion is distinct from legacy opening/closing checklist submission. Job 3E adds independent approval for configured controlled changes; see below.

The scheduler is **not installed or deployed**. `FOOD_HUB_DB=/private/path.sqlite3 python -m server.job3c_runner` runs one current-time tick, captures overdue messages into the development outbox, and generates an immutable four-area snapshot after the configured report time. An external private supervisor must run it periodically. It does not catch up an earlier missed day after downtime. Only due mandatory opening/afternoon tasks and due opening checklists are alerted; closed days are suppressed. Changing definitions before report generation is not reconstructed retrospectively, and unresolved incident state is not tracked.

A separate optional SMTP transport exists. It does nothing by default and is NOT configured or used by tests. Only after explicit authorisation, supply private `FOOD_HUB_SMTP_HOST`, `FOOD_HUB_SMTP_PORT`, `FOOD_HUB_SMTP_USERNAME`, `FOOD_HUB_SMTP_PASSWORD`, `FOOD_HUB_SMTP_FROM`, `FOOD_HUB_PUBLIC_BASE_URL` (HTTPS) and `FOOD_HUB_ALLOW_EMAIL_DELIVERY=yes`, then invoke the runner with `--deliver`. TLS is required. Failed attempts are recorded and retried by a later explicit delivery run. A crash after provider acceptance can leave `sending` state; reconcile manually before retry, because SMTP cannot guarantee exactly-once delivery. No SMTP integration test or real email was performed. Push and PDF attachments are not implemented.

The entire central system remains a development prototype: independent security review, backup/restore, private hosting, monitoring, risk/permission review, email verification and full end-to-end functional testing are mandatory before any real staff or food-safety data.

## Important gaps

The central development interface supports memory-only login, authorised area selection, checklist completion and version editing, central records and printable reports. The original Job 2 interface remains separate, local-only and unchanged. Central mode does not yet reproduce all its detailed food-specific forms, dashboard, allergen functionality, setup tools or offline PWA. Other central activity entries are generic and are not equivalent to the original validated forms. Job 3C adds central user, equipment, task, schedule and captured-notification interfaces. Supplier administration is incomplete. Password-reset tokens still require secure out-of-band delivery; this is not a complete operational recovery process. SMTP transport is opt-in and is tested only with an in-memory fake. Generic activity rules do not replicate all existing form validation; task completion and recurrence are basic. Access/download logging for inspectors, robust redaction of unrelated personal information, production-grade rate limiting, full security review, automated backup/restore, monitoring, vulnerability review, retention and disaster recovery are missing. Photo parsing is limited to file validation; no malware scanning pipeline exists. An operator with database-file access can bypass SQLite triggers. SQLite does not provide tamper-proof audit logs. No data migration interface has been provided. Do not use real records.

## Local synthetic testing only

From the repository root, in an isolated virtual environment:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r server/requirements-test.txt
python -m pytest -q server/tests
```

For a manual private development instance, set `FOOD_HUB_DB` to an **absolute path outside the repository** on a local private filesystem. There is no default administrator or password. Initialise a fresh private database with `python -m server.cli` and enter a synthetic administrator's details interactively. Start a local-only server with `gunicorn -b 127.0.0.1:8000 server.wsgi:application` and open `http://127.0.0.1:8000/central` on that same machine. The central UI uses same-origin `/api` calls and keeps the session token in tab memory only; reloading requires login. Synthetic manager, staff and EHO accounts may be created via the central development interface or API by an authorised administrator. `FOOD_HUB_ORIGINS` is only necessary for explicitly allowed cross-origin API clients; leave it empty for same-origin use. Never publish a development server to the internet. Passwords, session tokens, databases and backup files must not be committed.

SQLite WAL requires a suitable local filesystem and a single host. Verify backup, locking, durability and recovery on any chosen platform. WAL is not supported over a network filesystem. A public deployment would need an independently reviewed architecture, reliable private persistence, HTTPS, exact CORS configuration, access control, secret management, secure reset delivery, backups and monitoring. SQLite on ephemeral hosting loses data and is unacceptable. The code currently forces WAL; a hosting provider with a networked filesystem is therefore not a verified match. No paid service has been selected or purchased.

### Isolated read-only demonstration

`python -m server.demo create /private/new-demo-directory` creates a **new**
owner-only directory and a separate fictional database; it refuses an existing
directory or a location inside this repository. It creates distinct temporary
Marlon and Louisa accounts expiring after 24 hours, with random credentials in
`credentials.json`. `operator.json` is a separate owner-only revocation secret.
Keep both files and the database private. No real data is imported.

Run `python -m server.demo serve /private/new-demo-directory` to bind only
`127.0.0.1:18766`. The demo rejects non-demo databases and practice aliases,
restricts authenticated reads to an explicit endpoint allowlist, makes GET
connections SQLite query-only, blocks archive downloads and all operational
writes, and does not expose administration APIs. Login/logout and login
throttling still update authentication bookkeeping. Existing production and
practice roles are unchanged.

Revoke either account locally with
`python -m server.demo revoke /private/new-demo-directory --name Marlon`
(or `--name Louisa`); active sessions are revoked too. This local HTTP server
is **not** an external HTTPS demonstration. Do not expose it or share the
Codespace: an authorised, isolated HTTPS host and secure credential delivery
remain necessary before external access.

## Migration outline — not yet a complete tool

1. Preserve the original browser and create a verified offline export; do not clear IndexedDB.
2. Review and explicitly choose the destination area. Use a stable source namespace per original export/device combined with the original record ID; never generate a new source ID on retry.
3. Preview synthetic imports and reconcile counts first. The import endpoint stores the untouched supplied JSON as unverified historical data, the original timestamp separately from the server import time, and rejects repeated source IDs. An import operator is not asserted to be the original author.
4. Verify records and backups before considering real data. Imports of attachments, conflicting IDs, identity reconciliation, complete schema validation and an audited approval UI remain to be designed and tested.

## Job 3D additions — still a development system

The incident register uses append-only `incidents` and `incident_events` rows.
Staff can report incidents in authorised areas. An authorised manager can add
follow-up states; closing requires an immediately preceding resolved state.
EHO users can only read. Daily report snapshots created after this change
include incidents not yet closed as of generation; existing snapshots are not
rewritten. Incidents cannot currently be edited, reassigned, reopened after
closure, or linked to multiple food/equipment items through the UI. Responsible
manager can be supplied by the API but is not yet selectable in the UI.

## Job 3E independent approval for controlled changes

Checklist changes produce a proposal when a changed question has a temperature,
limit, or explicit `safety_critical` marker; when an existing mandatory question
is changed or removed; or when a question is added or changed from optional to
mandatory. Ordinary optional-question additions and edits remain direct
versioned publications. This applies to the first checklist version too when it
contains a mandatory or otherwise marked control.

Equipment creation with temperature limits is held inactive until approval.
Changing an equipment minimum or maximum always creates a proposal; changing
the active state or monitoring frequency also requires a proposal when limits
are configured. Task creation with `safety_critical`, temperature-required, or
temperature-limit settings is held inactive until approval. Changes to a task
with such a setting (before or after the edit) require a proposal for changes
to its temperature settings, critical marker, instructions, note/photo
requirements, active/mandatory state, recurrence, or deadline. Ordinary
optional checklist edits and unrelated task/equipment metadata changes are not
automatically treated as safety-critical.

Proposed changes do not become effective until submitted and approved by an
independent authorised reviewer: an owner or an active manager granted
authority for that area. The proposer cannot decide their own proposal.
Rejections do not publish; stale proposals cannot be applied and must be
recreated. Records continue to reference the configuration/version used when
they were made. Synthetic backend tests cover these flows, threshold boundaries,
permissions, stale proposals, concurrent decisions and historical snapshots.
These controls depend on the configured markers and fields; unmarked controls
and unrelated metadata are not automatically reviewed. This remains a
development system and is not approved for real safety management.

For proposed practice defaults, the FSA recommends setting fridges at 5°C or
below to help keep chilled food at or below 8°C (the applicable legal requirement
in England, Wales and Northern Ireland). The FSA describes -18°C or colder as
good practice for frozen food. Product-specific requirements and the approved
procedure still apply. An equipment display reading alone does not establish
food safety. These are references, not automatically approved equipment limits;
an independent authorised reviewer must approve each applicable configuration.
See the FSA's [chilled storage guidance](https://assets.publishing.service.gov.uk/media/69cabdf494c191d28596ed76/sfbb-retailers-chilled-storage.pdf)
and [temperature guidance](https://assets.publishing.service.gov.uk/media/69cabf1976f83be521bb3ddc/sfbb-retailers-management-04-prove-it.pdf).

### Private background worker

`python -m server.job3d_runner --once` evaluates one tick; omit `--once` for a
process that polls every 60 seconds (use `--interval` to change, minimum 10).
It records success/failure in `scheduler_runs` and only captures outbox items;
it does not send messages. A future private host needs a process supervisor,
a private persistent SQLite file, one configured time source and monitoring
for failed/stalled jobs. Idempotent keys prevent repeat notifications for the
same date/recipient/category; a fully missed day is not caught up. Test-only
simulated times are exercised through the Python function, not a public API.
No worker was installed or deployed.

### Development backup and restore

Both operations require an existing private parent directory **outside** the
repository, an existing source, and a previously nonexistent target. The SQLite
online backup API is used, with source and destination integrity and foreign-key
checks; the target is created with owner-only permissions. A UTC completion time
is printed. Files contain account and safety information: protect, encrypt and
retain them appropriately on approved storage. They are not encrypted by this
utility. Test with fictional data before any later production use.

```
python -m server.backup backup /private/db/live.sqlite3 /private/backups/backup-YYYYMMDD.sqlite3
python -m server.backup restore /private/backups/backup-YYYYMMDD.sqlite3 /private/restore/restored.sqlite3
```

This is a copy-to-new-path restore, never an in-place overwrite. For a later
real restore, isolate/stop all application and scheduler processes, restore to
an empty private path, verify integrity and intended contents, then arrange an
operator-controlled replacement only after validating the host's recovery
procedure. Neither a host-level cutover nor a disaster-recovery drill was
performed. Automated testing restored a synthetic record into a new database.

## Job V2-B — Deli digital diary pilot

The central UI now presents a Deli-only **Today's Diary**, **Records & Reports**
and manager/owner-restricted **Administration** navigation. The daily view uses
the existing area-scoped records, approved checklist versions, configured
equipment limits, scheduled-task completions, incident register and audit
events. Diary entries and manager reviews are append-only central records;
the employee's original entry is never replaced by sign-off.

The pilot reference set is the FSA's current GOV.UK **Safer food, better
business for caterers** publication page (publication page dated 29 January
2020; current linked 100-page PDF download `sfbb-caterers-pack-fixed_0_3.pdf`)
and the linked **Diary and 4-weekly review** refill PDF
`sfbb-diary-07-diary-and-4-weekly-review-fixed_0.pdf`. The associated FSA
overview **Safer food, better business (SFBB)** is dated 5 June 2025 and
confirms diary pages may be retained electronically or in print.

Sources:

* [FSA: Safer food, better business for caterers](https://www.gov.uk/government/publications/safer-food-better-business-for-caterers)
* [FSA: Safer food, better business (SFBB), overview and diary guidance](https://www.gov.uk/government/publications/safer-food-better-business-sfbb/safer-food-better-business-sfbb)
* [FSA: current Diary and 4-weekly review refill PDF](https://assets.publishing.service.gov.uk/media/69b1a57bcdd628b29e349708/sfbb-diary-07-diary-and-4-weekly-review-fixed_0.pdf)

This is an **SFBB-aligned digital diary**, not an official FSA-issued form and
not a claim that the existing management system is legally sufficient. The
FSA pack remains the source for the business's safe methods and management
procedures. The pilot does not add food-specific limits: an authorised business
manager must approve and maintain Deli equipment limits, monitoring frequency,
checklist questions, mandatory tasks and corrective-action procedures. The
diary recognizes only an explicit daily reading count; a missing or ambiguous
frequency blocks satisfactory sign-off rather than being guessed. Exceptions
require an explanation, affected food/equipment, immediate corrective action
and follow-up status. A manager can record an outstanding review, but cannot
mark unresolved exceptions satisfactory.

The pilot covers The Deli only. It does not implement the Creamery's dairy
production HACCP controls, manufacturing records, pasteurisation/processing
controls, or other area diaries. The current pilot has not been validated by a
local authority or approved for real operational records. Use synthetic data
only until separate deployment, security, business-approval and operational
readiness reviews are completed.

## V2-E daily staff checklist workflow

Opening and closing checks appear inline in Today's Diary as checklist items;
each list has one **Complete Checks** action. Approved temperature questions
still require an actual measurement in that same form. Satisfactory checks do
not ask for a general comment. Selecting **Report a Problem** reveals the
problem, affected item, corrective-action and follow-up fields. Failed checks
cannot be submitted without the required exception information and corrective
action. Microphone dictation is optional; recognized text is inserted into the
editable field for review, and typing remains available when speech recognition
is unavailable. Browser speech recognition may use the browser provider, so
the UI discloses that before starting it.

Submissions use the existing immutable area record, retaining the authenticated
staff identity, server timestamp, area and checklist-version reference. Daily
diary and reports read that record rather than creating a second checklist
record. Equipment monitoring readings remain their own configured records.
Staff-side screens do not expose administration; backend role and area guards
remain authoritative.

## V2-G Bistro FOH licensing records

The Bistro Front of House **Licensing & Incidents** screen is separate from
routine opening and closing forms. It records Challenge 25 outcomes and sale
refusals, alcohol-related incidents, management follow-up, and date-filtered
PDF registers in the existing private inspection archive. Failed or unverified
age checks cannot be saved as completed sales. Records, configuration versions,
corrections and follow-up notes are append-only and attributed to authenticated
users. No customer names, photographs or unnecessary personal details are
requested.

Actual premises conditions, accepted identification, escalation rules, training
and retention values must be entered by an authorised manager from approved
business documents. Empty configuration is not treated as an approved policy;
zero review/retention days means not configured. Configured retention is
informational only and does not cause automated record deletion. Digital ID
methods require an explicit policy entry; a phone screen alone is not accepted
as verification. The reference is the Home Office [Revised guidance issued
under section 182 of the Licensing Act 2003](https://www.gov.uk/government/publications/revised-guidance-issued-under-section-182-of-the-licensing-act-2003).
It does not replace the premises licence or legal advice.

Newly created isolated fictional demos contain separate temporary Marlon and
Louisa read-only identities and synthetic licensing samples. This repository
does not provide an externally hosted HTTPS demo; loopback/Codespace access is
not a substitute for an approved private hosting provider and external
verification. Do not put real records or credentials in the demo.

Bistro Front of House opening and closing checklists are area-scoped, versioned
controls. Publishing their revised questions preserves earlier checklist
versions and completed records. The Deli temperature selector may start with
the latest valid reading for that same equipment, but always requires a fresh
thermometer confirmation; prefilled values are never submitted automatically.

## V2-H Creamery makesheets

The Creamery has a separate **Makesheets & Batches** screen. Authorised
managers enter one immutable recipe/process template version per cheese type;
staff select that template when starting a batch. Template ingredients require
actual quantities, supplier lots and observation times. Completed process steps
with configured temperature or pH targets require matching actual readings;
out-of-tolerance values require a deviation and corrective action. Milk lots,
treatment, production measurements, stage times, salting, losses, yield,
cheese count, ageing location, rind treatment, maturation notes and manager
reviews are preserved in append-only batch versions/events. Corrections require
a reason and never overwrite earlier values. A completed makesheet PDF is
generated from a selected source version and stored in the existing private
Inspection Folder. Templates start empty; no recipe or production measurement
is seeded.

The relational recipe/ingredient/process model was adapted from the MIT
licensed [CheeseForge DB](https://github.com/EmmanuelsOnIT/cheese-forge-db),
revision `0381a89d7a69e4751e512e5758bbc62b7d93f40f`. Only cheese types,
ingredients, recipes, recipe ingredients, process templates, steps and substeps
were adapted with prefixed tables, Hub user keys, stricter checks, immutable
versions and triggers. Its users, roles, equipment, sample database, sensor,
sharing and notification structures were not imported. Attribution and the
license are in `server/vendor/`.

The MIT licensed TypeScript [cheese-log](https://github.com/AdametherzLab/cheese-log)
revision `725b51f4431973175d73507b74a4d71e0226be37` was reviewed but not
imported: its file-based store overwrites/deletes JSON batches and does not fit
this app's Flask/SQLite append-only audit model. Review notes are in
`server/vendor/README.md`.

The application-side Marlon/Louisa demo identities remain distinct, fictional,
temporary and read-only, with direct backend restrictions and individual
revocation. There is no approved independent HTTPS host, persistent private
database volume, or hosting-account permission in this development
environment, so no externally usable link or credentials can be issued.
Create a separate isolated demo on an authorised private HTTPS host first;
Daniel can then retrieve the owner-only `credentials.json` and deliver each
person's credential through a separate approved secure channel. Never use the
operational practice database or expose a Codespace port.

## V2 accountability reviews

The central development server separates accountability into three levels:

* **Daily:** the person performing checks submits the original area diary
  records. The existing Deli manager note remains optional and is not required
  for daily completion or a substitute for the weekly review.
* **Weekly:** an active manager assigned to the operational area (or an owner)
  reviews one completed UK Monday–Sunday week at
  `/api/areas/<area>/weekly-reviews`. The summary includes daily completion,
  incomplete checks, failed records, corrective actions, unresolved incidents
  and procedure changes.
* **Four-weekly:** an overall reviewer inspects a period of four consecutive
  completed UK calendar weeks across all four areas at
  `/api/four-weekly-reviews`. It includes area completion summaries, open
  exceptions/incidents/actions, procedure changes and the status of each
  area's four weekly reviews.

Review submissions capture the reviewer account/name, server timestamp,
comments and immutable summary snapshot. A review with incomplete checks,
unresolved exceptions/incidents or overdue weekly reviews is recorded as
`reviewed_with_outstanding`; it is never marked satisfactory automatically.
The reviewer must acknowledge findings and have at least one explicit open
management action. Actions and their completion events are append-only.

An owner must explicitly assign an existing active individual account to
Daniel or Laura using `/api/overall-review/officers`; there are no default
overall-review grants, and this grant does not expand the account's daily area
permissions. Revocations are recorded in immutable authorization history.
Do not use shared accounts. No real officer account is enabled in the
fictional practice database.

Failed food-safety records independently capture `urgent_exception` outbox
items for active area managers and owners in the same database transaction.
They do not wait for weekly/four-weekly reviews or routine notification rules.
The outbox is not a real-time delivery guarantee: SMTP remains disabled unless
an operator explicitly configures and invokes the separately documented
private delivery process. No real notification was sent during development.
