# Role and Skill Catalog (R14 next checkpoint)

The R14 catalog boundary is migration `20261225_01_role_skill_catalog` and is
additive after migration 21. It owns stable occupation and skill identities,
aliases, source-backed occupation-skill relationships and import-run evidence.
Rows are never deleted by an update; an approved source package may mark a
concept `DEPRECATED` and provide a replacement identity.

## Approved source policy

The importer is offline-only. It accepts an operator-supplied package only
after the source version, download URI, SHA-256, licence and attribution are
recorded. It does not fetch, scrape, infer or silently merge records. Ambiguous
aliases and unknown relationship endpoints reject the entire transaction.

The importable source profiles are deliberately limited to packages whose
commercial reuse terms and machine-readable release can be recorded:

- **[ESCO v1.2.1](https://esco.ec.europa.eu/en/use-esco/download)**, English
  classification, published by the European Commission. ESCO is available for
  reuse under the Commission reuse policy;
  attribution and the exact downloaded package checksum are required.
- **[O*NET Database 31.1](https://www.onetcenter.org/db_releases.html)**, U.S.
  Department of Labor/Employment and Training Administration, available under
  the archive's stated Creative Commons Attribution 4.0 International License
  ([license notice](https://www.onetcenter.org/license_db.html)). The
  exact release package, licence notice and checksum must be retained with the
  import evidence.

India-first sources are evaluated separately and remain reference-only until
the owner obtains written, machine-readable redistribution permission for a
specific release. They must not be copied into the canonical catalog merely
because a public page or PDF is reachable:

- **NCO-2015** — the official Directorate General of Employment/National
  Career Service publication, version 2015. It describes occupations, codes,
  tasks and QP-NOS links, but the available official artifact is a
  publication/reference resource rather than an approved redistributable
  package. Use the [NCS NCO publication](https://www.ncs.gov.in/Documents/National%20Classification%20of%20Occupations%20_Vol%20I-%202015.pdf)
  as an external reference until permission and a machine-readable package are
  verified.
- **National Occupational Standards (NOS)** — official qualification content
  associated with NSDC/Sector Skill Councils and surfaced through the [NQR
  portal](https://www.nqr.gov.in/). Source-specific permissions and a stable
  release are not established, so only reviewed links/references are allowed.
- **NCVET National Qualifications Register / KaushalVerse** — the official
  notice moved the repository to [KaushalVerse NQR](https://kaushalverse.ncvet.gov.in/homepage/repository).
  It is a live, changing qualification repository; no static redistribution
  package or licence was verified. Qualification identifiers may be recorded as
  reviewed references only, never as copied qualification text.
- **National Career Service (NCS)** — the official [NCS portal](https://www.ncs.gov.in/)
  provides career/job content and NCO-linked role pages, but its terms and page
  notices do not grant an assumption of commercial redistribution. Use official
  links and reviewed mappings only.

The importer exposes these Indian profiles as `REFERENCE_ONLY` and rejects
them for package import. This keeps global, US and Indian identities distinct
and prevents an accidental commercial copy until a future approved package
records the exact version, checksum, licence and attribution. ESCO and O*NET
remain the only `IMPORTABLE` profiles in this batch.

No external package is bundled in this repository and no record count is
claimed until an owner-approved package is supplied and imported. The current
local taxonomy remains available for legacy matching. Imported catalog skills
are added to deterministic matching only when active and source-backed.

### Archive preparation and provenance

`scripts/prepare_role_skill_catalog.py` accepts an operator-supplied ESCO or
O*NET ZIP and performs bounded, offline inspection only. It rejects unsafe ZIP
member paths, excessive entry/uncompressed sizes, missing source files and
unknown relationship identifiers. The command emits a deterministic canonical
JSON package plus the archive and package SHA-256 values; it never contacts a
provider or opens a database. `import_role_skill_catalog.py --archive-sha256`
retains both the package checksum and the originating archive checksum in the
existing `catalog_import_runs.counts` evidence. An Indian source cannot be
passed to the archive converter: NCO-2015, NOS, NCVET/KaushalVerse and NCS
remain reviewed-link/reference profiles until machine-readable redistribution
rights are explicitly recorded.

The ESCO v1.2.1 adapter deduplicates repeated source identifiers only when all
content agrees (selecting the latest ISO `modifiedDate`); conflicting content
fails closed. Ambiguous aliases are omitted and their bounded count is emitted,
never resolved by name similarity. The O*NET 31.1 adapter consumes the current
CSV release's software, essential, transferable, knowledge and abilities files;
education indicators, occupational tasks, emerging tasks and related
occupations are retained as bounded occupation-description sections. O*NET
relationships are conservatively `OPTIONAL` because these files do not provide
a universal required/preferred classification. The supplied ESCO ZIP contains
no license member, so the owner must provide the official external licence and
attribution metadata to the guarded importer; archive presence is not treated
as a licence grant.

The owner-authorized local archive conversion produced these deterministic
dry-run counts (no database rows were written): ESCO 3,039 occupations, 13,939
skills and 126,051 relationships, archive SHA-256
`f9761b0b52be1828b38a3e5e0ae59a93a7b0ce358bc800f52f57a8b002adeb3e`, package
SHA-256 `bd7ae2939ae7c94d2bb3f24bf2a5243d8787c77336e50b41f364b946df4b6f79`;
O*NET 1,016 occupations, 254 skills and 121,884 relationships, archive
SHA-256 `34cc83255d3b112094f404470b2b122dee955261c56fed4a5fc7271ec3edb9cf`,
package SHA-256
`f93e215cf0a3301341d91cefecd46d6e20149ea4797b30b8941841382ce63b4d`.

## Package shape

`import_role_skill_catalog.py` consumes one JSON object:

```json
{
  "occupations": [{
    "external_id": "...",
    "preferred_label": "...",
    "category_key": "...",
    "description": "...",
    "aliases": ["..."]
  }],
  "skills": [{
    "external_id": "...",
    "preferred_label": "...",
    "skill_type": "TECHNICAL|SOFT|TRANSFERABLE|TOOL|KNOWLEDGE|DOMAIN|OTHER",
    "description": "...",
    "aliases": ["..."]
  }],
  "relationships": [{
    "occupation_external_id": "...",
    "skill_external_id": "...",
    "relation_type": "REQUIRED|PREFERRED|OPTIONAL",
    "evidence_level": "DIRECT|DERIVED"
  }]
}
```

`--dry-run` validates and reports counts without database access. A real import
requires the existing disposable database guard and is transactional at the
caller boundary. Repeating the same source/version/package digest is an
idempotent replay; omitted records are not removed.

## API and employer foundation

Authenticated users can search bounded occupation and skill pages under
`/catalog/occupations` and `/catalog/skills`, and retrieve a detail record by
stable key. Candidates can select an active occupation through
`POST /targets/catalog-occupation`; the service derives target requirements
from active imported relationships and the authenticated resume. Deprecated
concepts are hidden from ordinary reads. The existing
organization-owned job-draft and publication services remain the mutation
boundary for the next employer batch; this batch does not allow employers to
write the global catalog.
