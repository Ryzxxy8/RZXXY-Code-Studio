# Phase 6.5 production validation

## Dedicated-host gate
The production API remains closed. Do not run untrusted public PRs on a self-hosted runner.
Install and register Kata on a disposable Linux KVM host, use an approved digest-pinned image,
install the systemd worker wrapper but stop/drain it, confirm no other containers, and run locally with the default Unix Docker socket. The script acquires the worker's exclusive lock and validates the stopped service and exact synthetic orphan ID:
```sh
RZXXY_DISPOSABLE_KATA_HOST=YES RZXXY_IMAGE_STANDARD=your-image@sha256:your-digest bash tests/real_kata_validation.sh
```
Record host and guest kernel versions and hypervisor/shim evidence during a live guest.
Boot IDs alone are not proof of verified isolation. Retain evidence for review. On the same
disposable host, configure the existing systemd worker wrapper, start a bounded test job,
simulate unexpected worker death, verify automatic restart and orphan cleanup in
journalctl, confirm a second successful job. No actual crash/restart or KVM evidence
is claimed by hosted CI.

## Direct TLS edge
Use nginx.production.conf only for direct TLS termination: replace studio.example in every
occurrence, map ports 80/443 to 8080/8443, mount real certificate chain and restricted
key read-only from a secret manager. Test renewal/reload and domain validation. Backend
must have no public listener; backend HTTP is only on an isolated private network.
This profile deliberately overwrites incoming forwarded headers and does not trust a
load balancer or caller-supplied client IP. For a terminating load balancer design,
require an explicitly verified trust CIDR and independently test spoofing; do not reuse
this profile unchanged. Worker endpoints must be private; when crossing hosts use
verified TLS as required by production backend. Both public execution routes are denied by nginx and unconditionally disabled in the application regardless of production flag, legacy runner flag, or worker credentials. The profiles endpoint advertises disabled. Run with RZXXY_PRODUCTION=true for the other production controls. Dedicated worker testing must remain loopback/private, token authenticated and never proxied publicly. No public execution toggle is introduced. Check TLS renewal,
header behavior, and direct-port bypass prevention before deployment.

## Monitoring setup
Generate an independent >=32-character RZXXY_METRICS_TOKEN in the worker service's
secret environment file and place the same token in /etc/rzxxy/metrics.token with
restricted ownership/read permissions. Run Prometheus and Alertmanager on the dedicated
worker machine (or private protected telemetry path); bind both to loopback. Example:
prometheus --config.file=deploy/monitoring/prometheus.yml --web.listen-address=127.0.0.1:9090.
Configure an authorized Alertmanager receiver before rollout; no external receiver or
secret is committed. Scrape worker metrics via loopback and watch the supplied alerts.
Counters reset on restart. Worker /ready reports 503 after uncertain cleanup; an in-memory flag plus /run/rzxxy-worker.quarantine marker blocks new jobs. The production wrapper holds the exclusive lock, reconciles and verifies absence before removing the marker and starting a new process. If the marker cannot be written, the running process remains closed; all service starts must still go through the wrapper. Operators should inspect the daemon and service logs before restart. Forward nginx safe JSON access logs and worker security
logs to a restricted log collector. Alert on gateway 5xx/latency, 401/429 spikes,
certificate expiration, Redis health, and test actual delivery with operators;
these deployment integrations and retention policies remain site-specific.
All direct-edge servers use the same privacy-minimized JSON access log; query strings, paths, bodies and authorization are excluded. Nginx critical error logs cannot guarantee URI redaction; route to restricted private storage and use downstream allowlisting/redaction before broader access. Avoid credentials or secrets in URLs. Never intentionally record request bodies, query strings, code, authorization headers or tokens.

## Done gates
- [ ] Hosted Python, Docker, Redis, staging gateway, TLS and monitoring checks pass
- [ ] Real Kata hardware, VM separation, runtime constraints and cleanup verified
- [ ] Actual crash/restart recovery and fail-closed behavior verified
- [ ] Valid production certificate, verified network boundaries and proxy tests
- [ ] Monitoring/alert delivery and operational runbooks verified
- [ ] Review, release approval and separate explicit authorization before any public execution
