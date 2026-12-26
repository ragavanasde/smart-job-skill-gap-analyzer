"""Read-only immutable migration ledger verification for aggregate launchers."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path


EXPECTED = {
    "v20261128_01_active_schema_baseline.py": "043f4632e2eaf39480f1c344edfc35ebf297a5063b72f66c7238583f8fc1014d",
    "v20261129_01_resume_storage_metadata.py": "052cfda9a621a01f5b3d8a8ba98fccbbaacafbfeca0ba173d982283c54a3a4f7",
    "v20261130_01_identity_foundation.py": "179356a63e1d93c5080b059707252fe6a37314cddbc35ae3e57ff3bb6d86912c",
    "v20261201_01_verification_delivery_fencing.py": "2d9b9b7d66b103be3f8d66edcf9057a478bdb192c0ca867aaa517e1f22d266f1",
    "v20261201_02_authentication_session_security.py": "9881ae6c19449a3b00dbbe9a65b77eb0bf19264afc2f6129fbb6dcf3b24b960c",
    "v20261203_01_mfa_foundation.py": "3d7b7df21b0c3127ab7c6881a96ea5bb5d1c1e28d91acf6598ae3538be3cc4b2",
    "v20261203_02_mfa_privileged_recovery.py": "2d846d83891d9b0338c5042e1f6c2cb63da9c915776226bb8b32d51771c318dd",
    "v20261204_01_ownership_integrity.py": "a26ab5b593f816b018d8744ade5be47cb5be3a9836a41790c0828c5763a5d252",
    "v20261205_01_application_target_role_integrity.py": "adfe5aa0d2d489beb93be845ba3a51c9ef0dde6cd5a5ab2f51b6402dec5509f2",
    "v20261211_01_catalog_lifecycle_evidence_integrity.py": "23f73739da21fc57d66bc2f2b2ee1bf095b4106e13319d349dc95c7751424aea",
    "v20261213_01_job_source_provenance.py": "4411cb1a8d74969ba2628f7a8a41eea8a69f09838550f524d47b3ce4668786c1",
    "v20261214_01_employer_organization_foundation.py": "356622db70c5e790d3156aac9ca8afa5a0337e31fbd600b8e23a410cbd402509",
    "v20261217_01_employer_job_drafts.py": "44320905e17790c5c4e35092a13a86a69ebf2d7cf4fd9399c44b3e56ef724571",
    "v20261217_02_employer_job_publication_lifecycle.py": "a1dc5373d8cec79cb9e99f43b341d8d63914bdd3c56c013f844699e7e8673472",
    "v20261217_03_employer_candidate_submissions.py": "b37725f80c0223397edc415350bd9bba7f67905cca25e9f513e7cd8be587d100",
    "v20261218_01_employer_recruitment_workspace.py": "9cadd3b527c467c2daebe1d535e0f6d50cb0dd094680458b116f0a1c170e1805",
    "v20261219_01_learning_catalog_credentials.py": "c4b2db4e0133ee11e040383d58aba8e329ab6b0be21cd7d286b9e17f1c5afba2",
    "v20261220_01_subscription_payment_foundation.py": "263acfdc3e34e6f4a5936506584bf678504c0ffa2e925aedddea6b17a2920d5f",
    "v20261221_01_r13_durable_tasks_notifications.py": "d238e229380657930063c40439fcb847eadeaa357c1d44e233700b2eb9de442b",
    "v20261222_01_r13_privacy_export_deletion.py": "40627db715a695d32bb265b09860596462bee6bffc78e365252ab985b0027ca3",
    "v20261224_01_r13_reconciliation.py": "78cfcd31f1f7c0b460d4477aede61472464afcd6ec7b7acf560a6cd0063ab6c8",
    "v20261225_01_role_skill_catalog.py": "7ad9ea255249f5b6ab1bc6d2c9934a7db45c28d0e96989713be490ae2e509224",
}


def main() -> int:
    versions = Path(__file__).resolve().parents[1] / "app" / "db" / "migrations" / "versions"
    actual = {name: sha256((versions / name).read_bytes()).hexdigest() for name in EXPECTED}
    if actual != EXPECTED:
        mismatches = sorted(name for name in EXPECTED if actual.get(name) != EXPECTED[name])
        raise SystemExit(f"immutable_migration_hashes=FAIL files={','.join(mismatches)}")
    print("immutable_migration_hashes=PASS 22/22 (21 predecessors unchanged)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
