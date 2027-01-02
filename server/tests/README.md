# Synthetic integration tests

From the repository root, install `server/requirements-test.txt` in a private virtual environment and run `python -m pytest -q server/tests`. The tests create temporary databases and random synthetic credentials. The central integration test exercises the served entry point and the Flask API with separate manager, staff and EHO clients; it is not a substitute for a browser or security assessment.

Accountability review tests also run independently with
`python -m pytest -q server/tests/test_accountability.py`. They use temporary
synthetic databases, assert area/role enforcement and append-only history, and
verify that failed-record alerts are captured independently of routine
notification schedules. No email is sent.

`central_ui_fixture.py` and `central_ui_smoke.mjs` support an additional real-browser smoke test without launching a browser themselves. Start the fixture from the repository root with a new **empty private directory outside the repository**:

```
python server/tests/central_ui_fixture.py /path/to/new-empty-private-directory
```

It binds only to `127.0.0.1:18765`, creates a disposable synthetic SQLite database, and writes random passwords to `credentials.json` in that private directory. Stop the process and remove the private directory after testing. Do not commit it. The test requires a provisioned Browser Use `page` object with access to that loopback server. Import `runCentralUiSmoke` from `central_ui_smoke.mjs` and call it with `{page, passwords, url}`, where `passwords` is the parsed private credentials file and `url` is the same-origin `/central` endpoint. Remote browsers need a private test-only connection to the loopback server; they cannot ordinarily see the worker's localhost. Do not expose the fixture to the internet.

The browser smoke signs in as separate synthetic roles, checks undated and explicitly dated task creation/editing, verifies that the deliberately invalid deadline receives focus and stays visible at desktop, tablet and phone viewport widths, submits failed and successful checks, removes a mandatory checklist question through rejection and independent approval, exercises a stale approval control after another authorised reviewer has resolved it, checks EHO history and read-only restrictions, and creates a print PDF in browser memory. The stale UI path uses the second synthetic owner credential to resolve the proposal while the reviewer page remains open; it does not open a second browser tab. Server-side concurrent-decision tests separately check duplicate prevention and superseded proposals. The browser-independent smoke assertion tests run with `node --test server/tests/central_ui_smoke.test.mjs`. Server-side authorisation is tested separately by pytest. It does not test physical phones, backups, long-lived sessions or production security.

For the Deli daily diary, use the same fixture and call
`runDeliDiarySmoke({page, passwords, url})` from
`central_deli_diary_smoke.mjs`. It exercises inline opening/closing checklists,
one completion action per list, hidden-until-selected problem details, a
real-value in-range reading, an out-of-range reading with corrective action
and follow-up, staff sign-off denial, manager sign-off and PDF generation from
original records. It returns automation-observed click,
field and elapsed-time counts; these are not a substitute for timing a person
using a physical phone, and do not by themselves establish the 1–2 minute
usability target. The pilot smoke also does not replace independent review of
the business-approved limits and procedures.

To restart an existing fixture without reseeding its data, pass
`--reuse-existing`. Practice-only username aliases are disabled by default;
enabling them additionally requires `--enable-practice-logins` and a
mode-0600 `practice-login-aliases.json` inside the fixture directory. Keep
that file outside the repository. Aliases work only in the explicitly enabled
fixture app and must map to active synthetic Deli staff/manager accounts.
