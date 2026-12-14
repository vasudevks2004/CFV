# Phone bridge hardening contract and migration

Phase 3 preserves the existing fixed `/v1/` routes, bearer authentication,
private IPv4 binding, pinned TLS identity, request size limits and browser-origin
rejection. Rotation and renewal are desktop actions; there is no remote endpoint
that can issue credentials or change a trusted certificate.

## Admission and privacy

- The listener admits at most 8 connections, including at most 4 connections
  that have not authenticated. Pending TLS handshakes count as unauthenticated.
- Each source IP has a 60 requests/second token bucket with a burst of 120.
  A separate matching TCP-attempt bucket is checked before TLS, so malformed
  requests and failed handshakes cannot bypass the source rate budget. Exhausting
  that earlier bucket closes the connection before a TLS/HTTP response exists.
  Five consecutive invalid credentials start a one-second lockout. A subsequent
  failure after cooldown doubles the delay, up to 300 seconds. Blocked attempts
  do not extend the cooldown; successful authentication resets failures.
- Rate state is local memory only, bounded to 1,024 source IPs and expires after
  600 seconds of inactivity. New sources fail closed if the table is full.
  Source addresses and credentials are never written to the diagnostic log.
- Authentication and rate checks precede every body read, including error-body
  draining. HTTP rate denials return 429 and a bounded `Retry-After` header;
  connection-cap denials close the connection without creating another worker.
- Structured JSON diagnostics contain only a fixed event type, numeric status
  and bounded counts. Logs rotate locally at 256 KiB with three backups.
  Headers, URLs, addresses, tokens, request/response bodies and exception values
  are excluded. Logs are neither uploaded nor sent to telemetry.

## Concurrency and protocol

Task admission, shared job updates, deletion and settings mutations retain short
serialized critical sections. Slow read-only Sites validation/export happens
outside the bridge state lock, so it cannot hold up status or job polling.
Storage and Sites retain their own consistency locks.

The bridge deliberately keeps one request per connection and `HTTP/1.0` with
explicit connection close. HTTP/1.1 keep-alive would let idle clients occupy the
small worker budget and requires additional lifetime/request-count budgets.
Connection reuse is deferred rather than weakening those bounds. TLS remains
1.2 or newer; there is no plaintext listener or unverified certificate fallback.

## Credential rotation and certificate renewal

Choose **Rotate phone credential** on the laptop to revoke the old bearer token
and copy a fresh connection code. This retains the exact certificate and private
key, so Android can refresh the same pinned laptop identity while preserving
its drafts and saved chat state. Already admitted work continues; a new request
must authenticate with the current credential.

The desktop warns when the certificate has 30 days or fewer remaining. Renewal
is explicit: pause phone access, finish/stop active work, choose certificate
renewal, then scan/copy the new trusted desktop code on each phone. Renewal
issues a new certificate, key and token. The phone must never auto-accept the new
pin. With the existing NAADAN1 format, a changed pin is indistinguishable from a
different laptop; Android retains its explicit identity-change confirmation and
protects unsent work before replacement. Old codes and old pins cannot connect.

Existing DPAPI identity records remain readable. Installing this update does not
silently rotate a token, renew a certificate or erase pairing. Expired identities
remain recoverable through the explicit renewal flow; they do not bypass TLS
validity checks. No release signing identity is changed.

If rotation/renewal commits but the listener or connection check then fails, the
new protected identity can already be saved. Fix the port/network issue and
enable/check phone access again to obtain its current code. Do not restore old
PEM files or bypass certificate checks; the protected record remains authoritative.
A failure before the protected record commits retains the previous identity;
the next setup repairs certificate/key projections from that record.
