# Sites API contract

The authoritative additive contract is [sites.openapi.json](../postman/specs/sites.openapi.json). Existing Chat, Work, history and preference endpoints retain their behavior. Known clients are the local desktop and paired Android app. The Postman CLI was unavailable, so organizational consumer discovery was not run; no external workspace or account was created.

Sites requests use the existing paired HTTPS connection, exact certificate pin, bearer authentication, strict Host and no-browser-Origin rules. Query strings and arbitrary paths remain forbidden. IDs are canonical UUIDs. Creation/revision requests require a stable request UUID; retry the identical body with that UUID after an ambiguous network failure. Changed bodies return 409. Accepted request receipts survive restart; expired full reports return 410 rather than silently creating another site.

Only one Chat, Work or Sites generation task is admitted at a time. Jobs are working, finished, failed or stopped. Stop is cooperative; poll until terminal. A restart marks unfinished jobs stopped, preserving draft files and previous checked versions. Cancellation or failure never replaces the current checked version. Restore is an explicit reversible pointer change to an existing checked version.

Bundles contain exactly three public UTF-8 files with 100,000 bytes per file and 300,000 total. Export is a ZIP of those three files, limited to 350,000 bytes, returned as JSON with base64 data and SHA-256; verify the digest before saving. Prompts, private attempt journals, credentials and metadata are excluded. This API does not publish to the Internet.

Run the saved HTTP acceptance checks with `.venv/Scripts/python.exe -m pytest tests/test_mobile_sites.py -q`. They create an isolated paired TLS service and controlled generation, verify actual request/response behavior and the public Job schema, and exercise retry, revisions, restoration, bounded exports, authentication and damaged files. The independent Sites tests exercise real Node/browser checks; local-model quality is evaluated separately.

Generated code has no privileged bridge into the assistant. Desktop preview uses a separate loopback website origin with restricted resources. Phone visual preview disables JavaScript and all external loads; the exported source retains JavaScript. Diagram rendering remains inert and separate.
