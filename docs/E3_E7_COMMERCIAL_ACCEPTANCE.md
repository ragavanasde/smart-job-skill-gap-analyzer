# E3–E7 Commercial Completion Evidence Ledger

Status: **OPEN**. This ledger records the locally implemented, provider-neutral
foundations and separates them from owner-only and external release gates.

Latest owner evidence is preserved: `e3_provider_free_contracts=PASS` (24
passed), `e3_payment_runtime=PASS` (33 passed),
`pytest_database_guard=PASS`, migration integrity `22/22 PASS`, dependency
inventory PASS and `npm audit --offline=PASS`. The owner reported
`e5_scanner_gate=BLOCKED` remains an availability gate. The reviewed scanner
manifest installs in an isolated temporary venv and `pip-licenses=PASS`; the
pip-audit advisory transport is unavailable and Gitleaks is not installed. The
gate is `scripts/security_scanner_gate.ps1`, staged by
`scripts/prepare_security_scanners.ps1`; neither changes application
dependencies. No vulnerability or license-clean result is inferred from a
deferred scanner.

## E3 — Razorpay Test Mode

Provider-free/disposable local acceptance is **PASS** on owner evidence (24
provider-free contracts and 33 payment-runtime tests, database guard PASS and
migration integrity 22/22). Razorpay sandbox transactions, public webhook
delivery and hosted staging remain external and are not claimed.

The existing R12 command ledger, subscription snapshots, immutable payment
events, reconciliation state and derived entitlements remain the only billing
authority. E3 adds a disabled-by-default `RazorpaySandboxPaymentAdapter`,
bounded payment retrieval, server-bound Standard Checkout signature
verification and a raw-body `X-Razorpay-Signature` verifier/translator. It uses the official
Razorpay HTTPS API endpoint, server-owned plan mapping, bounded HTTPX timeouts,
constant-time HMAC comparison and no payment-instrument storage. Test mode is
available only in `test`/`development` when `PAYMENT_PROVIDER=razorpay_test`,
`RAZORPAY_TEST_MODE_ENABLED=true` and all process-scoped configuration is
present. Production rejects every Razorpay activation value.

Razorpay webhook events without a provider causal revision enter the existing
reconciliation/causal-order gate; provider timestamps are never used as
authoritative ordering. Checkout success records a provider subscription
identity but does not grant premium. The authenticated
`/subscriptions/{subscription_id}/razorpay/verify` and organization-scoped
equivalent verify `payment_id|server_subscription_id` with the API key secret
and return only an `awaiting_capture` result. A signed captured-payment
webhook remains the only entitlement mutation. Payment retrieval returns an
allowlisted snapshot for reconciliation and never changes local state. Actual
sandbox transactions and dashboard webhook delivery remain owner-only and were
not run here.

The provider subscription horizon is bounded to ten years (`120` monthly or
`10` annual cycles); local subscription periods and entitlement state remain
authoritative.

### Owner-controlled E3/E4 inputs (no values in the repository)

1. Create/retain four Razorpay Test Mode plan IDs for the server-owned INR
   snapshots and provide only the process-scoped `RAZORPAY_PLAN_MAP` mapping
   for the repository keys `INR:MONTH:19900`, `INR:YEAR:199900`,
   `INR:MONTH:99900` and `INR:YEAR:999900`. These are configurable pricing
   hypotheses, not validated commercial prices. The value is one JSON object,
   for example `{"INR:MONTH:19900":"plan_<owner-id>", ...}`; IDs must be
   unique Razorpay `plan_...` values and must never be accepted from the
   browser.
2. Provide a rotated Test Mode API key ID/secret and separate webhook secret;
   never reuse production credentials or paste values into chat.
3. Expose the isolated HTTPS staging endpoint `POST /webhooks/razorpay`, bind
   the registered endpoint to the staging secret, and subscribe only to the
   approved subscription/payment/refund/dispute events.
4. Supply disposable PostgreSQL authority for the guarded runtime command;
   verify exact database identity before any test connection.
5. Choose a hosting account and domain, configure DNS and provider-managed TLS,
   set the explicit trusted-proxy boundary, private PostgreSQL/storage,
   runtime secret custody, backup destination, restore authority and rollback
   window. Keep live payments, external delivery and production activation
   disabled until E7 authorization.

The translator accepts only the final `refund.processed` event when the
envelope includes a positive INR payment total and cumulative refund amount;
it derives `REFUND_PARTIAL` or `REFUND_FULL` and rejects incomplete refund
evidence. Dispute states that do not have a safe internal equivalent remain
manual reconciliation inputs rather than changing entitlement from a guessed
provider status.

The implementation was checked against the official [Subscriptions](https://razorpay.com/docs/payments/subscriptions),
[subscription states](https://razorpay.com/docs/payments/subscriptions/states),
[subscription webhooks](https://razorpay.com/docs/webhooks/subscriptions) and
[webhook verification](https://razorpay.com/docs/webhooks) guidance. Provider
API behavior and account eligibility still require owner verification in Test
Mode; no legal, tax or production-compliance conclusion is implied.

## E4 — Deployment

R14 container, readiness, backup, worker and hardening evidence is reusable.
`docker-compose.r14.yml` and `render.yaml` carry explicit offline payment
defaults plus test-mode configuration names without embedding values. An
isolated HTTPS staging process may supply `PAYMENT_PROVIDER=razorpay_test`,
`RAZORPAY_TEST_MODE_ENABLED=true`, `RAZORPAY_KEY_ID`,
`RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` and the four-key
`RAZORPAY_PLAN_MAP`. The registered webhook is `POST /webhooks/razorpay`;
the UI remains protected and the endpoint is signature-gated. Hosted staging,
DNS/TLS, provider webhook registration, storage custody and rollback rehearsal
remain external gates. No billable resources or live keys are enabled by this
change.

## E5 — Security QA

The existing security contracts cover authentication/MFA/CSRF, tenant isolation,
privacy, financial reconciliation, durable workers, secret redaction and
deployment guards. Independent review and vulnerability/license scans remain
release gates; automated tests are not a claim of absence of vulnerabilities.
The current database-independent security/release run passed 111 tests with
only the known Starlette/HTTPX deprecation warnings. Offline npm auditing and
isolated Python license inventory pass; pip-audit advisory access and Gitleaks
remain deferred. A
read-only Antigravity review prompt is maintained at
`docs/ANTIGRAVITY_SECURITY_AUDIT_PROMPT.md`.

The Razorpay translation and signature path is intentionally provider-free in
local validation. Its persistence/entitlement effects are exercised through
the existing R12 offline lifecycle tests; a Razorpay-specific
translation-to-PostgreSQL transaction remains owner/staging-required and is
not represented as sandbox evidence.

## E6 — Performance

Only bounded offline tests are permitted until an isolated staging target is
approved. The provider-free harness is `scripts/performance_acceptance.py` and
its scenario contract is `docs/PERFORMANCE_ACCEPTANCE.md`. No E6 load/latency
result is claimed because an approved staging target and authenticated
scenario set are absent. No traffic is sent to Razorpay. Catalog, matching,
resume, employer, worker and subscription thresholds must be measured on
selected staging resources before capacity claims are made.

## E7 — Final acceptance

Required evidence is source-revision-bound: backend aggregate, all E1/E2/R13
browser profiles, E3 sandbox evidence (or documented limitation), HTTPS
staging, worker reliability, backup restoration, independent security review,
performance results and explicit production authorization. The unresolved
historical unguarded `SessionLocal` incident remains **UNCONFIRMED**.

The final gate is ordered to fail fast: (1) database-independent security,
payment and release contracts; (2) guarded disposable PostgreSQL identity and
22/22 migration hashes; (3) focused payment lifecycle regressions; (4) the
complete backend aggregate; (5) retained R13 plus current E1/E2 browser
profiles with launcher shutdown; (6) owner-controlled Razorpay Test Mode
sandbox/webhook evidence; (7) hosted staging HTTPS, private storage,
backup/restore and rollback; (8) independent security/license/vulnerability
review; (9) isolated staging performance measurements; and (10) explicit
production authorization. A later stage cannot substitute for an earlier
failed or unexecuted gate.

## Local validation in this change

- Python compilation: PASS for the adapter, webhook translator, subscription
  command/API changes and new contracts.
- Database-free Razorpay contracts: 12 passed using an injected HTTPX transport;
  no network request or database connection was made.
- Existing database-free R12 webhook contracts: 8 passed (known Starlette
  deprecation warnings only).
- Migration files were not modified; the recorded 22/22 ledger remains the
  applicable integrity gate and requires owner verification after any runtime
  acceptance.

Official references used for this boundary are the [subscription integration
guide](https://razorpay.com/docs/payments/subscriptions/integration-guide),
[subscription webhooks](https://razorpay.com/docs/payments/subscriptions/subscribe-to-webhooks),
and [webhook verification](https://razorpay.com/docs/webhooks). They do not
constitute account, tax, legal, or production approval.

## Next owner action

Run `scripts/e3_local_acceptance.ps1` with the approved DPAPI scope and
disposable PostgreSQL authority. It runs provider-free adapter/translation
contracts, verifies the disposable identity and 22/22 ledger, then executes the
R12 persistence/entitlement lifecycle without contacting Razorpay. Scanner
availability is reported independently and a deferred scanner keeps the overall
gate blocked without suppressing payment execution. Retain only sanitized
runtime, reconciliation, cleanup and exit-code evidence. Do not enable live
payments or production services.
