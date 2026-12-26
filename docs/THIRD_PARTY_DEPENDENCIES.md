# Third-Party Dependency Inventory

This inventory records dependencies added or materially reviewed during the
durable-storage work. It is not the complete pre-commercial-launch licensing
audit required by project policy.

## R7 browser automation

| Package | Installed version | Relationship | License | Review status |
| --- | --- | --- | --- | --- |
| `@playwright/test` / `playwright` / `playwright-core` | 1.66.0 | Direct test runner plus its exact transitive runtime | Apache-2.0 | Development-only; installed with lifecycle scripts disabled and browser downloads skipped. The configuration uses an existing system Edge/Chrome executable. Preserve license/notice material. |
| `@axe-core/playwright` | 4.14.1 | Direct accessibility test adapter | MPL-2.0 | Development-only. Its exact `axe-core` dependency is 4.14.1; both license files are present. No package source was modified or bundled into the production application. |
| `axe-core` | 4.14.1 | Exact transitive accessibility engine | MPL-2.0 | Used only inside Playwright tests. MPL file-level obligations and third-party notices must remain under review if it is redistributed or modified. |

Node 22.23.1 satisfies the highest declared engine requirement (Node
22.12+). The install used `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1` and
`--ignore-scripts`; pre-existing Playwright cache files are not selected by
the configuration. This license review is not the mandatory complete
pre-commercial copyright, vulnerability and distribution audit.

## R5.1 — verified TOTP dependency

| Package | Candidate version | Relationship | License | Review status |
| --- | --- | --- | --- | --- |
| `PyOTP` | 2.12.2 | Direct pinned TOTP dependency | MIT | Owner verified the official wheel SHA-256, installed the exact pin into `.venv`, and confirmed `pip check` PASS. |

Official PyPI metadata reviewed on 2026-12-03 records Python 3.10+ support, no
runtime dependency, a 17.2 kB universal wheel, a 28.0 kB source archive,
Trusted Publishing provenance and wheel SHA-256
`1ab818c7b7c2d736af87e617fde7b83851b8e895d242c869db80ee96e98d5b81`.
The official project security page lists no published advisory. This manual
primary-project review is not a machine-readable vulnerability scan. Exact
metadata, advisories, artifact hashes, dependency resolution and `pip check`
were rechecked immediately before installation. PyPI now lists 2.12.3 as
newer, while the owner-approved 2.12.2 remains the exact authorized pin; the
project generally supports only its newest release, so this pin requires review
before a future release update. The owner reported successful download, exact
SHA-256 verification, installation and `pip check`. Codex independently
confirmed installed metadata reports PyOTP 2.12.2 and MIT.
The existing `cryptography==50.0.2` primitive can support MFA AES-256-GCM, but
MFA must use its own envelope, authenticated context and independently managed
versioned keys rather than email-delivery key material.

## Phase 03-B3.3 — AEAD dependency verification and installation

| Package | Installed version | Relationship | License | Review status |
| --- | --- | --- | --- | --- |
| `cryptography` | 50.0.2 | Direct AEAD dependency | Apache-2.0 OR BSD-3-Clause | Exact PyPI binary wheel installed on Python 3.12/Windows; official Python 3.12 and Windows/Linux wheel metadata, provenance, changelog and project advisories rechecked. |
| `cffi` | 2.1.1 | Pinned CPython transitive | MIT-0 | Exact CPython 3.12 Windows wheel installed; Windows/Linux wheel metadata and repository advisories rechecked. |
| `pycparser` | 3.12 | Pinned CFFI transitive | BSD-3-Clause | Exact universal wheel installed; Python 3.12 metadata and repository advisories rechecked. |

Pip resolved exactly these three approved versions using binary wheels and
`pip check` reported no broken requirements. The downloaded Windows artifacts
were approximately 4.05 MB in total (index metadata/cache excluded). Measured
installed files total 12,582,160 bytes: cryptography 11,039,414; CFFI including
its extension 991,630; pycparser 551,116. The selected wheel SHA-256 values are
`7afa5a6602a9f29af1f3a2965f831bae7c9d5d597b7cbb716d41ab3b7d89879c`,
`f53e442b08449d42821fa4a4fba000095af9f62742a500f978a9f557ec44339a`,
and `a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e`
respectively.

The current primary-project advisory review found no published advisory that
marks cryptography 50.0.2 as affected; that release includes OpenSSL 4.0.3.
The CFFI and pycparser repositories publish no security advisories at review
time. This was a manual project-advisory review, not a machine-readable
vulnerability scan. No approved scanner is installed, so direct/transitive and
deployment-image scanning remains a release blocker. Full evidence and
platform limitations are in `IDENTITY_EMAIL_DELIVERY.md`.

## Phase 02-A5 — S3-Compatible Resume Storage

| Package | Version | Relationship | License | Review status |
| --- | --- | --- | --- | --- |
| `boto3` | 1.44.13 | Direct, pinned SDK dependency | Apache-2.0 | Installed version and dependency consistency verified; current vulnerability-database scan remains pending. |
| `botocore` | 1.44.13 | Required by boto3, pinned | Apache-2.0 | Compatible with the boto3 pin and installed dependency set; current vulnerability-database scan remains pending. |
| `s3transfer` | 0.19.0 | Required by boto3, pinned | Apache-2.0 | Within boto3's required range and not called directly by the adapter; current vulnerability-database scan remains pending. |
| `jmespath` | 1.1.0 | Required by boto3/botocore, pinned | MIT | Installed version and dependency consistency verified; current vulnerability-database scan remains pending. |

The adapter uses only the low-level boto3 S3 client and does not enable the
optional AWS CRT dependency. Package license and NOTICE files must be retained
in deployment artifacts as applicable. Package installation and `pip check`
passed during A7 review. This is not a vulnerability scan or the complete
pre-commercial licensing audit.
