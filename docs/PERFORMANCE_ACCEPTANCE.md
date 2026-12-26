# Bounded performance acceptance

`scripts/performance_acceptance.py` is a standard-library, provider-free
harness for approved disposable or staging targets. It is not a capacity claim
and never calls Razorpay or production hosts.

## Safety contract

- Local mode accepts loopback only (`127.0.0.1`, `localhost` or `::1`).
- Staging mode requires HTTPS and a non-secret process-scoped
  `SJSG_PERF_STAGING_APPROVAL` marker.
- Provider hosts, credentials in URLs, query strings and fragments are rejected.
- Requests, concurrency, body size and per-request timeout are bounded.
- Authorization is read only from `SJSG_PERF_AUTHORIZATION`; it is never logged.
- Response bodies are discarded. Only aggregate status, error class and latency
  percentiles are emitted.
- CPU/memory, database and worker metrics are reported as deferred unless an
  approved metrics sampler/endpoint is supplied; no unsupported capacity is
  inferred.

## Scenario contract

The scenario JSON is an allowlisted list of GET/POST requests with a relative
path, expected status set, optional bounded JSON body and an explicit
`requires_auth` flag. An approved owner fixture should provide scenarios for:

- catalog search and role/skill reads;
- resume analysis and skill-gap calculation;
- candidate job discovery and applications;
- employer draft creation, publication and recruitment reads;
- subscription status/reconciliation reads; and
- worker health/queue metrics.

Protected scenarios fail closed when the process-scoped authorization header is
absent. Use synthetic disposable identities only. Never use this harness
against Razorpay or a production service.

Example local invocation after an authorized launcher is ready (the short-lived
`SJSG_PERF_AUTHORIZATION` value is inherited process-locally and is never
printed or written to the scenario file):

```text
python scripts/performance_acceptance.py --scenarios <approved-synthetic-scenarios.json> --target local --requests 100 --concurrency 4 --timeout 5
```

The guarded Windows owner sequence is: require a non-empty
`SJSG_PERF_AUTHORIZATION`, generate a candidate-only scenario file under `%TEMP%`,
run the bounded local profile against loopback, and remove the file in a
`finally` block. It must be run only after the approved disposable launcher is
healthy; it reports no production capacity claim and leaves provider calls
disabled.

## Authenticated disposable scenario preparation

The repository does not contain a bearer token or a committed scenario file.
For an owner-approved local run, provision the current disposable synthetic
candidate and employer identities with the existing guarded fixture tooling,
start the launcher in its isolated profile, and generate a temporary scenario
file with `scripts/performance_synthetic_scenarios.py`. The full profile
requires an owner-supplied synthetic employer organization UUID; use
`--candidate-only` only for an explicitly candidate-only run. The generator
writes only approved relative paths and expected statuses. Mark only routes
whose authorization has been explicitly reviewed with `"requires_auth": true`;
do not place credentials, cookies, TOTP values or tokens in the file. Supply
the short-lived header through the process-scoped `SJSG_PERF_AUTHORIZATION`
variable. The harness refuses protected requests without it and never logs it.

The generated full profile covers liveness/readiness, catalog search, resume
history/ATS and skill-gap target reads, candidate job discovery/applications,
learning recommendations, Career GPS, analytics, subscription plans and
entitlement, notifications, employer drafts/publications/recruitment and
organization subscription. It contains no mutating requests. A non-200 response for a
protected scenario is a failed scenario, not a tolerated authorization result.

The minimum review set is one scenario per surface: catalog search, resume
analysis, skill-gap calculation, candidate discovery/application, employer
draft/publication/recruitment, subscription/reconciliation and worker health.
Use bounded counts (for example 100 requests at concurrency 4) for a local
smoke measurement. CPU, memory, database and worker metrics remain
`DEFERRED` unless an approved sampler is supplied. These measurements are not
production capacity claims and must never target Razorpay or a production
host. Staging requires a separately approved HTTPS target and
`SJSG_PERF_STAGING_APPROVAL`.

For staging, require a separate owner approval and HTTPS target. Record p50,
p95, p99, throughput, error rate and available CPU/memory/database/worker
metrics with the tested source revision. Do not convert local measurements to
supported concurrent-user capacity.
