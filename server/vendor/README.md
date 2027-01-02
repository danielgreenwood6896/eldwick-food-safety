# Upstream Makesheet Components

## CheeseForge DB

Source: https://github.com/EmmanuelsOnIT/cheese-forge-db
Reviewed revision: `0381a89d7a69e4751e512e5758bbc62b7d93f40f`
License: MIT; see [`cheese-forge-db.LICENSE`](cheese-forge-db.LICENSE).

The SQLite schema's relational structures for `cheese_types`, `ingredients`,
`recipes`, `recipe_ingredients`, `process_templates`, `process_steps`, and
`substeps` were selectively adapted into the `cf_*` tables created by
`migration3j.py`. The production/batch concepts are mapped onto the Hub's
existing append-only `creamery_batches` and `creamery_batch_versions` tables.
The Hub's authenticated `users`, role/area permissions, audit trail, archive
folder, and migration system remain authoritative.

The upstream schema also defines its own users/roles, equipment, comments,
reminders, sensors, alerts, reports, audit logs, batch sharing, and a sample
SQLite database. None of those components or sample records were imported.
The imported table design was adapted with text UUID keys, Hub user foreign
keys, versioned recipes, stronger checks, and append-only triggers. No recipe,
production measurement, or batch record is pre-populated.

## cheese-log

Source: https://github.com/AdametherzLab/cheese-log
Reviewed revision: `725b51f4431973175d73507b74a4d71e0226be37`
License: MIT.

This TypeScript library was evaluated but not imported. Its batch types and
immutable helper functions cover cultures, temperature/pH logs, rennet,
pressing, and aging, but its storage implementation writes JSON files by ID,
overwrites saved batches, and supports deletion. Its package also has no
runtime dependency declaration for its imported Temporal type and its validator
only checks array presence rather than entry contents. Those choices do not fit
the Hub's Flask/SQLite append-only data and audit boundaries.
