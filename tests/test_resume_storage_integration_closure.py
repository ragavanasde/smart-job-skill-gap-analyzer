from __future__ import annotations

from datetime import timedelta
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.security import create_token
from tests.session_helpers import create_access_token
from app.db.database import SessionLocal
from app.main import app
from app.models.resume_history import ResumeHistory
from app.models.user import Role, User
from app.storage import LocalResumeStorage
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH


def _headers(user_id: int) -> dict[str, str]:
    token = create_access_token(user_id)
    return {"Authorization": f"Bearer {token}"}


def test_admin_user_deletion_cannot_orphan_managed_resume_object(tmp_path):
    suffix = uuid4().hex
    storage = LocalResumeStorage(
        tmp_path / "managed",
        max_object_size_bytes=4096,
    )
    payload = b"%PDF-1.7\nsynthetic-closure-review"
    metadata = storage.put(
        BytesIO(payload),
        expected_sha256=sha256(payload).hexdigest(),
    )
    with SessionLocal() as db:
        admin = User(
            full_name="Storage Closure Administrator",
            email=f"storage-closure-admin-{suffix}@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.ADMIN,
        )
        candidate = User(
            full_name="Storage Closure Candidate",
            email=f"storage-closure-candidate-{suffix}@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        db.add_all((admin, candidate))
        db.flush()
        row = ResumeHistory(
            user_id=candidate.id,
            filename="synthetic-closure.pdf",
            extracted_skills="python",
            recommended_jobs=0,
            content_hash=metadata.sha256,
            storage_backend="local",
            storage_key=metadata.key,
            storage_state="AVAILABLE",
            storage_size_bytes=metadata.size_bytes,
            storage_updated_at=metadata.modified_at,
        )
        db.add(row)
        db.commit()
        admin_id = admin.id
        candidate_id = candidate.id
        history_id = row.id

    try:
        with TestClient(app) as client:
            response = client.delete(
                f"/admin/users/{candidate_id}",
                headers=_headers(admin_id),
            )

        assert response.status_code == 409
        assert "resume history exists" in response.json()["detail"]
        serialized = response.text
        assert metadata.key not in serialized
        assert str(storage.root) not in serialized
        with SessionLocal() as db:
            assert db.get(User, candidate_id) is not None
            assert db.get(ResumeHistory, history_id) is not None
        with storage.open(metadata.key) as stored:
            assert stored.read() == payload
    finally:
        with SessionLocal() as db:
            db.query(ResumeHistory).filter(
                ResumeHistory.id == history_id
            ).delete(synchronize_session=False)
            from tests.session_helpers import remove_default_r13_subject_states

            remove_default_r13_subject_states(db.connection(), [admin_id, candidate_id])
            db.query(User).filter(
                User.id.in_((admin_id, candidate_id))
            ).delete(synchronize_session=False)
            db.commit()
        storage.delete(
            metadata.key,
            expected_sha256=metadata.sha256,
            expected_size_bytes=metadata.size_bytes,
        )


def test_resume_api_import_does_not_create_local_storage_in_s3_mode(tmp_path):
    local_root = tmp_path / "must-not-be-created"
    environment = os.environ.copy()
    environment.update(
        {
            "DATABASE_URL": (
                "postgresql+psycopg2://pytest_guard:pytest_guard@127.0.0.1:1/"
                "unconfigured_disposable_test_database"
            ),
            "JWT_SECRET_KEY": "synthetic-test-secret-with-32-characters",
            "FRONTEND_URL": "https://frontend.example.test",
            "BACKEND_URL": "https://backend.example.test",
            "CORS_ORIGINS": "https://frontend.example.test",
            "ENVIRONMENT": "test",
            "RESUME_STORAGE_BACKEND": "s3",
            "RESUME_LOCAL_STORAGE_ROOT": str(local_root),
            "RESUME_S3_ENDPOINT_URL": "https://objects.example.test",
            "RESUME_S3_REGION": "region-1",
            "RESUME_S3_BUCKET": "synthetic-private-bucket",
            "RESUME_S3_VERSIONING": "enabled",
            "CODE_EXECUTION_ENABLED": "false",
            "UNSAFE_LOCAL_EXECUTION_ACKNOWLEDGED": "false",
        }
    )
    command = (
        "from pathlib import Path; "
        "from app.api import resume_api; "
        "target=Path(resume_api.settings.RESUME_LOCAL_STORAGE_ROOT); "
        "assert resume_api.UPLOAD_DIR == target; "
        "assert not target.exists()"
    )
    completed = subprocess.run(
        [sys.executable, "-c", command],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert completed.returncode == 0, "Resume API import created local storage"
    assert not local_root.exists()


def test_production_blueprint_runs_versioned_storage_migration():
    blueprint = (
        Path(__file__).resolve().parents[1] / "render.yaml"
    ).read_text(encoding="utf-8")
    bootstrap = "python create_tables.py"

    assert bootstrap in blueprint
    assert "python -m app.db.migrations.runner upgrade" not in blueprint
    assert "deployment_bootstrap=PASS" in (
        Path(__file__).resolve().parents[1] / "scripts" / "deploy_bootstrap.py"
    ).read_text(encoding="utf-8")
    for required_setting in (
        "RESUME_STORAGE_BACKEND",
        "RESUME_S3_ENDPOINT_URL",
        "RESUME_S3_REGION",
        "RESUME_S3_BUCKET",
        "RESUME_S3_VERSIONING",
    ):
        assert f"key: {required_setting}" in blueprint
