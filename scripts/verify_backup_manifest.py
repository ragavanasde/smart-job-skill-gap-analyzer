"""Database-independent verification for an approved backup manifest.

The utility verifies artifact paths, hashes and the explicit encryption
attestation without opening a database or contacting a provider.  It never
prints paths, credentials or manifest contents; only a sanitized PASS marker
is emitted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


class BackupManifestError(ValueError):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_manifest(path: str | Path, *, require_encryption: bool = False) -> dict:
    manifest_path = Path(path).resolve()
    repository_root = Path(__file__).resolve().parents[1]
    if not manifest_path.is_file():
        raise BackupManifestError("Backup manifest is missing")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BackupManifestError("Backup manifest is unreadable") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != 1:
        raise BackupManifestError("Backup manifest schema is unsupported")
    if require_encryption:
        encryption = manifest.get("encryption")
        if not isinstance(encryption, dict) or encryption.get("verified") is not True:
            raise BackupManifestError("Backup encryption attestation is required")
        if encryption.get("algorithm") not in {"AES-256-GCM", "AES256"}:
            raise BackupManifestError("Backup encryption algorithm is not approved")
        if encryption.get("key_source") != "external":
            raise BackupManifestError("Backup encryption key must remain external")
    for artifact_key, digest_key in (("database_dump", "database_sha256"), ("resume_archive", "resume_sha256")):
        raw_path = manifest.get(artifact_key)
        expected = manifest.get(digest_key)
        if not isinstance(raw_path, str) or not isinstance(expected, str):
            raise BackupManifestError("Backup artifact metadata is incomplete")
        artifact = Path(raw_path).resolve()
        if artifact.is_relative_to(repository_root) or artifact == manifest_path or not artifact.is_file():
            raise BackupManifestError("Backup artifact is missing")
        if _sha256(artifact) != expected.casefold():
            raise BackupManifestError("Backup artifact integrity verification failed")
    return {"schema": 1, "encrypted": bool(require_encryption), "artifacts": 2}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest")
    parser.add_argument("--require-encryption", action="store_true")
    args = parser.parse_args()
    verify_manifest(args.manifest, require_encryption=args.require_encryption)
    print("backup_manifest=PASS artifacts=2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
