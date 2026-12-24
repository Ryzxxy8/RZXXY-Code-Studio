# Phase 7 — Interactive Terminal and Secure Package Installation Foundation

## Release status

Development foundation only. **Public execution, interactive terminal/WebSocket
and package installation are disabled.** Passing CI is not authorization to
enable these features or deploy to production. The worker does not provide a
terminal launch or package installation service in this phase.

## Architecture and security boundaries

- API: `app/main.py` mounts the locked `app/terminal.py` router and initializes
  internal ticket storage. Authenticated capability checks report both features
  disabled; the terminal WebSocket is rejected before acceptance with close
  code 1008; a valid authenticated package request returns 503.
- Existing execution: `/api/run` and `/api/execution/run` reject valid
  authenticated requests with 503. Authentication, validation or rate limiting
  may reject requests earlier.
- Tickets: `app/terminal_sessions.py` stores SHA-256 hashes of random 32-byte
  tickets, with a 60-second TTL and one outstanding ticket per account.
  Ownership, expiry, replacement and atomic one-time consumption are enforced
  in SQLite; account deletion cascades. Explicit revocation is available to
  trusted internal callers. No public ticket issuance or consumption route is
  registered. Tickets are not yet bound to login sessions or projects.
- Terminal worker: `worker/terminal.py` builds an internal, immutable launch
  plan only. It requires configured Kata isolation, a digest-pinned image and
  a non-quarantined worker; ordinary Docker runtime fallback is forbidden.
  The plan specifies disabled networking and IPC, read-only root, no Linux
  capabilities, no-new-privileges, non-root UID/GID, 128 MiB memory/swap,
  0.5 CPU, 32 processes, 64 open files, zero core dumps and a bounded tmpfs.
  No PTY supervisor, container start or attach is implemented.
- Package worker: `worker/packages.py` uses a trusted package/version-to-SHA-256
  allowlist. The production manifest is empty (deny-all). Canonical distribution
  names and exact numeric version pins are required. Verification accepts only
  immutable, nonempty artifact bytes up to 32 MiB; no network fetch, unpack,
  installation or pip invocation is implemented. The installation entry point
  always rejects, even if a test policy verifies an artifact.
- Gateways: `deploy/nginx.conf` (private HTTP staging behind a TLS edge) and
  `deploy/nginx.production.conf` (direct TLS) reject the terminal namespace,
  public execution paths and upgrade requests before proxying. Public metrics
  are blocked. Production uses TLS 1.2/1.3, HSTS, restricted ciphers, hostname
  checks and rejects unknown TLS server names. Its HTTP listener redirects to
  HTTPS, not the backend. Never expose the backend or worker directly.
- Access logs intentionally omit request paths, queries, bodies, cookies and
  authorization headers; critical error logs and backend/worker logs still need
  restricted access, redaction and retention review. TLS certificate and key
  material are supplied at deployment, never committed.

## Foundation Done Criteria

- [x] Locked API routes and disabled capability flags.
- [x] Hashed single-use internal tickets and concurrent replay regression tests.
- [x] Kata-only sandbox plan, pinned images, quarantine and resource policy tests.
- [x] Deny-all package policy with explicit hash and version verification tests.
- [x] Staging and direct-TLS gateway locks, normalized path and method coverage.
- [x] TLS, log privacy and no-upstream-forwarding regression checks.
- [x] Dedicated Phase 7 security CI job configured without deployment credentials.
- [x] Documentation distinguishes locked foundation from production readiness.
- [ ] Review the exact PR head, ensure every CI job succeeds, review the full
  diff and security findings, and obtain explicit approval before merge.

## CI and reproduction

The Python CI workflow retains its original jobs: `test`,
`docker-integration`, `redis-integration`, `gateway-integration` and
`phase65-validation`. The new `phase7-security` job is an additional
required review signal, not a replacement. Configure branch protection to
require all six jobs before any authorized merge.

From a clean checkout, install the repository's test dependencies and run:

```sh
python -m pip install -r requirements.txt
PYTHONPATH=. pytest -q -ra --strict-markers tests/test_terminal_lock.py tests/test_terminal_sessions.py tests/test_packages.py tests/test_phase7_security.py
bash -n tests/gateway_tls_integration.sh
bash tests/gateway_tls_integration.sh
```

The gateway tests use disposable Docker containers bound to loopback and
temporary self-signed test certificates, never production secrets. The
dedicated job requires a working Docker daemon; the pytest staging fixture
fails rather than skips if Docker is absent in GitHub Actions. Local pytest may
skip live gateway cases without Docker. The separate historical live Docker job
tests the existing execution worker; it does not prove live terminal isolation.
The Phase 6.5 job checks the real-Kata validation shell script syntax only;
real Kata host validation must be carried out separately.

## Production readiness checklist (release blockers)

All items below require independent evidence and explicit approval. Keep every
public execution, terminal and package lock in place until a future reviewed
release.

- [ ] Run live Kata/MicroVM tests on dedicated production-equivalent hosts,
  including negative isolation, network denial and resource exhaustion tests.
- [ ] Implement and test the terminal supervisor: shared admission quotas,
  PTY lifecycle, strict input/output bounds, wall/idle deadlines, process
  reaping, disconnect cleanup, crash reconciliation and quarantine.
- [ ] Bind admission tickets to the current authenticated login session and
  authorized project; revoke on logout, password reset, account change and
  expiry; validate WebSocket origin, reauthentication and concurrent limits.
- [ ] Validate multi-instance ticket storage, atomic consumption and expiry
  semantics; no independent SQLite files per replica.
- [ ] Build a reviewed offline dependency supply chain: vetted artifact
  provenance, pinned transitive dependencies, wheel metadata/filename and
  platform validation, signatures or trusted manifest, size limits and
  immutable staging to prevent verify/install races. Test actual installation
  in a disposable isolated environment; no arbitrary index, URL or source builds.
- [ ] Confirm private backend/worker network boundaries, firewall rules,
  trusted proxy configuration, service authentication and secret rotation.
- [ ] Provision actual DNS, trusted TLS certificates and renewal, secure
  cookies, distributed rate limits and production settings.
- [ ] Verify monitoring, alerting, incident response, controlled logs and
  downstream redaction including error logs; test failure/restart behavior.
- [ ] Perform full repository/history secret scanning, dependency/image
  vulnerability scanning, security review and authenticated penetration tests.
- [ ] Record CI results for the exact release candidate, independent security
  approval, rollback and backup recovery evidence; no automatic production
  deployment or public-unlock action is provided by this workflow.

## Branch and approval policy

Phase 7 development takes place on `feat/phase7-terminal-packages`.
Keep changes isolated, use reviewable commits and dummy test data only.
Do not push to main or source branches. Use a draft pull request against the
Phase 6.5 integration branch after approval. Do not merge, deploy or remove
locks without explicit authorization and documented production readiness.
