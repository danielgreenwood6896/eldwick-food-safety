# Synthetic integration tests

From the repository root, install `server/requirements-test.txt` in a private virtual environment and run `python -m pytest -q server/tests`. The tests create temporary databases and random synthetic credentials. The central integration test exercises the served entry point and the Flask API with separate manager, staff and EHO clients; it is not a substitute for a browser or security assessment.

`central_ui_fixture.py` and `central_ui_smoke.mjs` support an additional real-browser smoke test without launching a browser themselves. Start the fixture from the repository root with a new **empty private directory outside the repository**:

```
python server/tests/central_ui_fixture.py /path/to/new-empty-private-directory
```

It binds only to `127.0.0.1:18765`, creates a disposable synthetic SQLite database, and writes random passwords to `credentials.json` in that private directory. Stop the process and remove the private directory after testing. Do not commit it. The test requires a provisioned Browser Use `page` object with access to that loopback server. Import `runCentralUiSmoke` from `central_ui_smoke.mjs` and call it with `{page, passwords, url}`, where `passwords` is the parsed private credentials file and `url` is the same-origin `/central` endpoint. Remote browsers need a private test-only connection to the loopback server; they cannot ordinarily see the worker's localhost. Do not expose the fixture to the internet.

The browser smoke signs in as three separate synthetic roles, checks undated task creation and title-only editing, verifies invalid-field visibility at desktop, tablet and phone viewport widths, submits failed and successful checks, publishes a manager version, checks EHO access to published checklist history and read-only restrictions, and creates a print PDF in browser memory. The browser-independent smoke assertion tests run with `node --test server/tests/central_ui_smoke.test.mjs`. Server-side authorisation is tested separately by pytest. It does not test physical phones, backups, long-lived sessions or production security.
