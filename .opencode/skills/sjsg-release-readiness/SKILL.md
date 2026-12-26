---
name: SJSG Release Readiness
description: Use when assessing or advancing the Smart Job Skill Gap Analyzer commercial milestones E1-E7, preparing release evidence, or deciding what a claimed PASS does and does not cover.
---

# SJSG Release Readiness

## Milestone definitions (source of truth)

`docs/E3_E7_COMMERCIAL_ACCEPTANCE.md` defines the ordered, fail-fast gate
sequence; `docs/SESSION_HANDOFF.md` names the single current owner action;
`docs/PROJECT_STATE.md` records the completion checkpoint. Read all three
before proposing any milestone claim. A later stage can never substitute for
an earlier failed or unexecuted gate.

## Status vocabulary

- **PASS** — owner-confirmed evidence with emitted markers and exit code.
- **FAIL** — a scanner or required test reported failure.
- **BLOCKED** — a mandatory prerequisite (credential, staging target,
  authorization, runtime) is absent. Never report BLOCKED as PASS.
- **UNCONFIRMED** — an unresolved historical question (e.g. the unguarded
  `SessionLocal` incident) without independent evidence.

## Current gate map (verify live status before quoting)

| Gate | Local state | External remainder |
| --- | --- | --- |
| E1 catalog | PASS (owner evidence) | — |
| E2 employer | PASS (focused) | aggregate closure |
| E3 Razorpay | local foundation PASS (provider-free) | sandbox credentials, plan map, HTTPS webhook endpoint |
| E4 deployment | foundation ready (Compose/Render validated) | hosted staging, TLS/DNS, backup/restore rehearsal |
| E5 security | scanner gate PASS after 2026-12-26 remediation | hosted CI, Antigravity review, aggregate regression |
| E6 performance | harness + generator ready | approved isolated target + `SJSG_PERF_AUTHORIZATION` |
| E7 acceptance | NOT STARTED | everything above |

## Final production checklist (from the acceptance ledger)

Hosted CI; HTTPS/DNS and trusted-proxy review; private database and storage;
backup restore/rollback rehearsal; worker/readiness monitoring; dependency
vulnerability and license reports; Antigravity sign-off; Razorpay Test Mode
sandbox and webhook evidence; privacy/export/deletion review; performance
report; secret rotation and incident contacts; explicit owner authorization
for production payments, external delivery, irreversible deletion and
deployment activation.

## Rules

- Never claim E7 PASS while any prerequisite is unresolved.
- Never run E6 against Razorpay or production; staging requires HTTPS and
  `SJSG_PERF_STAGING_APPROVAL`.
- Live payments and affiliate integration stay disabled until E7
  authorization.
- Migration files are immutable; the ledger must stay 22/22 with all
  predecessors byte-for-byte unchanged.
- Record every blocker exactly; do not invent missing credentials or
  authorization.
