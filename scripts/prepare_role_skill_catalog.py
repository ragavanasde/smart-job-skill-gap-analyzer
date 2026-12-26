"""Convert an operator-supplied ESCO or O*NET ZIP into the canonical package.

The command is deliberately offline-only.  It validates the archive shape and
bounded ZIP members, records the archive SHA-256, and writes deterministic JSON
without opening a database or contacting a provider.  Indian sources are not
accepted by this converter; they remain reference-only until redistribution
rights and a machine-readable release are separately approved.
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from app.services.catalog_archive_service import (
    CatalogArchiveError,
    bundle_json,
    convert_catalog_archive,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Prepare a deterministic offline role/skill catalog package")
    parser.add_argument("archive", type=Path)
    parser.add_argument("--source-key", choices=("esco", "onet"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-archive-sha256", default="")
    return parser


def main() -> int:
    args = _parser().parse_args()
    try:
        converted = convert_catalog_archive(args.archive, args.source_key)
        if args.expected_archive_sha256:
            expected = args.expected_archive_sha256.strip().lower()
            if len(expected) != 64 or any(char not in "0123456789abcdef" for char in expected):
                raise CatalogArchiveError("expected archive SHA-256 must be a lowercase 64-character digest")
            if converted.archive_sha256 != expected:
                raise CatalogArchiveError("archive SHA-256 does not match the approved checksum")
        payload = bundle_json(converted.bundle)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(payload)
        package_sha256 = hashlib.sha256(payload).hexdigest()
        print(
            "catalog_archive_prepare=PASS "
            f"source={converted.source_key} archive_sha256={converted.archive_sha256} "
            f"package_sha256={package_sha256} occupations={len(converted.bundle.occupations)} "
            f"skills={len(converted.bundle.skills)} relationships={len(converted.bundle.relationships)} "
            f"license_entries={len(converted.inspection.license_entries)} "
            f"dropped_ambiguous_aliases={converted.dropped_ambiguous_aliases}"
        )
        return 0
    except CatalogArchiveError as exc:
        print(f"catalog_archive_prepare=FAIL reason={exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
