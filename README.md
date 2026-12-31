# Eldwick Creamery Food Safety Hub — development prototype

A public, unauthenticated prototype adapted from [HACCP Kitchen Log](https://github.com/Dawsfer/haccp-kitchen-log). It is **not a production food safety management system**. Use fictional data only. Do not rely on the example checks or limits without professional review.

The four operational areas maintain separate configurations and records on each browser. Area selection is not an access-control boundary. All records and checklist versions are stored in local IndexedDB on the current device; they do not sync to other devices. Losing or clearing browser storage can lose data. Back up regularly using Report. Existing pre-area records remain unassigned and are not silently moved. The additive restore skips existing record IDs and existing configurations.

Opening and closing checklists can be edited on this device without code. Each change creates a version with a demonstration identity; submitted checklist records contain their version, questions and answers. There is no authenticated identity or role-based manager restriction. Reports are filtered to the selected area and support browser printing. Training outside the selected date range is shown separately as supporting history.

This is a static HTML, CSS and JavaScript PWA, with a service worker scoped to its application path. It is intended for GitHub Pages. Setup has example content that must not be treated as approved procedures. There is no central database, authentication or scheduled notification service. The original upstream licence and copyright are preserved in `LICENSE`.

## Job 3 development work

The Job 3 branch includes an experimental Flask/SQLite backend and a separate central development interface served by that backend at `/central`. The existing GitHub Pages frontend remains browser-local and is not connected to central mode; its records are not automatically read, moved or cleared. Central mode is not deployed or production-ready. See `server/README.md` for local synthetic testing, implemented functionality and critical limitations; do not use real records.
