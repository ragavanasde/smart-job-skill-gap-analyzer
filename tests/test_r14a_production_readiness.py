from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from scripts.deploy_bootstrap import EXPECTED_VERSIONS, validate_applied_versions
from scripts.verify_backup_manifest import BackupManifestError, verify_manifest


pytestmark = pytest.mark.r14a_contract


def _production_values(**overrides):
    values = {
        "DATABASE_URL": "postgresql://unused/test",
        "ENVIRONMENT": "production",
        "JWT_SECRET_KEY": "R14-production-only-synthetic-secret-9!xYz",
        "FRONTEND_URL": "https://frontend.example.test",
        "BACKEND_URL": "https://api.example.test",
        "TRUSTED_PROXY_IPS": "127.0.0.1/32",
        "CORS_ORIGINS": "https://frontend.example.test",
        "AUTH_SESSION_SECURITY_ENABLED": False,
        "AUTH_ABUSE_HMAC_KEY": "",
        "MFA_TOTP_ACTIVE_KEY_VERSION": "",
        "MFA_TOTP_KEYS": "",
        "MFA_TOTP_REVOKED_KEY_VERSIONS": "",
        "MFA_AUTHENTICATION_ENABLED": False,
        "MFA_ADMIN_BOOTSTRAP_CLI_ENABLED": False,
        "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION": "",
        "EMAIL_VERIFICATION_PAYLOAD_KEYS": "",
        # The aggregate runner may carry the process-local offline webhook
        # configuration used by R12/R13 tests.  Production Settings must be
        # exercised with explicit, disabled payment values so a prior test
        # cannot change which validation branch this contract observes.
        "PAYMENT_WEBHOOK_OFFLINE_ENABLED": False,
        "PAYMENT_WEBHOOK_SIGNING_KEY": "",
        "PAYMENT_WEBHOOK_SIGNING_KEY_ID": "offline-v1",
        "PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY": "",
        "PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY_ID": "",
        "PAYMENT_WEBHOOK_PREVIOUS_KEY_EXPIRES_AT": "",
        "EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED": False,
        "EMAIL_VERIFICATION_ENFORCEMENT_ENABLED": False,
        "RESUME_STORAGE_BACKEND": "s3",
        "RESUME_S3_ENDPOINT_URL": "https://objects.example.test",
        "RESUME_S3_REGION": "region-1",
        "RESUME_S3_BUCKET": "private-resumes",
        "RESUME_S3_PREFIX": "tenant/resumes",
        "RESUME_S3_VERSIONING": "enabled",
    }
    values.update(overrides)
    return values


def test_production_requires_https_backend_and_explicit_proxy_boundary():
    with pytest.raises(ValidationError, match="TRUSTED_PROXY_IPS"):
        Settings(**_production_values(TRUSTED_PROXY_IPS=""), _env_file=None)
    with pytest.raises(ValidationError, match="HTTPS BACKEND_URL"):
        Settings(**_production_values(BACKEND_URL="http://api.example.test"), _env_file=None)
    configured = Settings(**_production_values(), _env_file=None)
    assert configured.TRUSTED_PROXY_IPS == "127.0.0.1/32"


def test_proxy_allowlist_rejects_wildcard_and_malformed_values():
    for value in ("*", "not-an-ip", "127.0.0.1/99"):
        with pytest.raises(ValidationError):
            Settings(**_production_values(TRUSTED_PROXY_IPS=value), _env_file=None)
    with pytest.raises(ValidationError, match="BACKEND_URL"):
        Settings(**_production_values(BACKEND_URL="https://user:secret@api.example.test"), _env_file=None)


def test_migration_ledger_validation_accepts_only_ordered_prefixes():
    assert validate_applied_versions(EXPECTED_VERSIONS) == EXPECTED_VERSIONS
    assert validate_applied_versions(EXPECTED_VERSIONS[:3]) == EXPECTED_VERSIONS[:3]
    with pytest.raises(Exception, match="missing predecessor"):
        validate_applied_versions((EXPECTED_VERSIONS[0], EXPECTED_VERSIONS[2]))
    with pytest.raises(Exception, match="unexpected revisions"):
        validate_applied_versions((*EXPECTED_VERSIONS, "unexpected_revision"))
    with pytest.raises(Exception, match="out of order"):
        validate_applied_versions((EXPECTED_VERSIONS[1], EXPECTED_VERSIONS[0]))


def test_bootstrap_refuses_populated_schemas_without_a_migration_ledger(monkeypatch):
    import scripts.deploy_bootstrap as bootstrap_module

    class Connection:
        def execute(self, _statement):
            raise AssertionError("ledger query must not run when the ledger is absent")

    monkeypatch.setattr(
        bootstrap_module,
        "inspect",
        lambda _connection: SimpleNamespace(get_table_names=lambda: ["users"]),
    )
    with pytest.raises(Exception, match="ledger is missing"):
        bootstrap_module.inspect_ledger(Connection())


def test_backup_manifest_verification_requires_integrity_and_external_encryption(tmp_path):
    database_dump = tmp_path / "database.pgcustom"
    resume_archive = tmp_path / "resume-storage.zip"
    database_dump.write_bytes(b"synthetic database artifact")
    resume_archive.write_bytes(b"synthetic resume archive")

    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    manifest = {
        "schema": 1,
        "database_dump": str(database_dump),
        "database_sha256": digest(database_dump),
        "resume_archive": str(resume_archive),
        "resume_sha256": digest(resume_archive),
        "encryption": {
            "verified": True,
            "algorithm": "AES-256-GCM",
            "key_source": "external",
        },
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert verify_manifest(manifest_path, require_encryption=True)["artifacts"] == 2

    manifest["database_sha256"] = "0" * 64
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(BackupManifestError, match="integrity"):
        verify_manifest(manifest_path, require_encryption=True)


def test_readiness_snapshot_is_sanitized_and_requires_exact_ledger(monkeypatch):
    import app.main as main_module

    class Result:
        def __init__(self, values=()):
            self.values = tuple(values)

        def scalars(self):
            return iter(self.values)

    class Connection:
        class Transaction:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def begin(self):
            return self.Transaction()

        def execute(self, statement):
            if "SELECT version" in str(statement):
                return Result(EXPECTED_VERSIONS)
            return Result()

    class Engine:
        def connect(self):
            return Connection()

    monkeypatch.setattr(
        main_module,
        "inspect",
        lambda _connection: SimpleNamespace(get_table_names=lambda: ["schema_migrations"]),
    )
    assert main_module.readiness_snapshot(Engine()) == {
        "ready": True,
        "database": True,
        "migrations": True,
    }

    class StaleConnection(Connection):
        def execute(self, statement):
            if "SELECT version" in str(statement):
                return Result(EXPECTED_VERSIONS[:-1])
            return Result()

    class StaleEngine:
        def connect(self):
            return StaleConnection()

    assert main_module.readiness_snapshot(StaleEngine())["ready"] is False


def test_readiness_uses_dedicated_unpooled_engine():
    from sqlalchemy.pool import NullPool

    import app.db.database as database_module

    assert database_module.readiness_engine is not database_module.engine
    assert isinstance(database_module.readiness_engine.pool, NullPool)


def test_readiness_snapshot_fails_closed_on_connection_timeout_without_leaking_details():
    import app.main as main_module

    class UnavailableEngine:
        def connect(self):
            raise TimeoutError("database endpoint unavailable: synthetic")

    result = main_module.readiness_snapshot(UnavailableEngine())
    assert result == {"ready": False, "database": False, "migrations": False}
    assert "synthetic" not in str(result)


def test_readiness_snapshot_bounds_probe_query_failures_without_details():
    import app.main as main_module

    class Transaction:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def begin(self):
            return Transaction()

        def execute(self, _statement):
            raise TimeoutError("synthetic statement timeout detail")

    class Engine:
        def connect(self):
            return Connection()

    result = main_module.readiness_snapshot(Engine())
    assert result == {"ready": False, "database": False, "migrations": False}
    assert "synthetic" not in str(result)


def test_ready_endpoint_returns_bounded_sanitized_503_for_unavailable_database(monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as main_module

    class UnavailableEngine:
        def connect(self):
            raise TimeoutError("synthetic database detail must not escape")

    monkeypatch.setattr(main_module, "readiness_engine", UnavailableEngine())
    response = TestClient(main_module.app).get("/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}
    assert "synthetic" not in response.text


def test_ready_endpoint_returns_200_only_for_current_migration_ledger(monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as main_module

    class Result:
        def scalars(self):
            return iter(EXPECTED_VERSIONS)

    class Transaction:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def begin(self):
            return Transaction()

        def execute(self, statement):
            if "SELECT version" in str(statement):
                return Result()
            return Result()

    class Engine:
        def connect(self):
            return Connection()

    monkeypatch.setattr(
        main_module,
        "inspect",
        lambda _connection: SimpleNamespace(get_table_names=lambda: ["schema_migrations"]),
    )
    monkeypatch.setattr(main_module, "readiness_engine", Engine())
    response = TestClient(main_module.app).get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_ready_endpoint_recovers_without_api_restart_after_database_returns(monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as main_module

    class Result:
        def scalars(self):
            return iter(EXPECTED_VERSIONS)

    class Transaction:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def begin(self):
            return Transaction()

        def execute(self, statement):
            if "SELECT version" in str(statement):
                return Result()
            return Result()

    class SwitchingEngine:
        available = False

        def connect(self):
            if not self.available:
                raise TimeoutError("synthetic outage")
            return Connection()

    switching_engine = SwitchingEngine()
    monkeypatch.setattr(
        main_module,
        "inspect",
        lambda _connection: SimpleNamespace(get_table_names=lambda: ["schema_migrations"]),
    )
    monkeypatch.setattr(main_module, "readiness_engine", switching_engine)
    with TestClient(main_module.app) as client:
        assert client.get("/ready").status_code == 503
        switching_engine.available = True
        assert client.get("/ready").status_code == 200


def test_container_contracts_are_non_root_read_only_and_health_checked():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    backend = (root / "Dockerfile").read_text(encoding="utf-8")
    frontend = (root / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    compose = (root / "docker-compose.r14.yml").read_text(encoding="utf-8")
    assert "USER app" in backend and "HEALTHCHECK" in backend
    assert "urllib.request.urlopen('http://127.0.0.1:8000/ready'" in backend
    assert "nginx-unprivileged" in frontend and "HEALTHCHECK" in frontend
    assert "wget -q -O /dev/null http://127.0.0.1:8080/healthz" in frontend
    assert "read_only: true" in compose and "resources:" in compose
    assert compose.count("cap_drop:") >= 2 and compose.count("no-new-privileges:true") >= 2
    assert "api:\n        condition: service_healthy" in compose
    assert "working_dir: /srv/app" in compose
    assert "/tmp:size=32m,mode=1777,noexec,nosuid,nodev" in compose
    assert "/var/cache/nginx:size=16m,uid=101,gid=101,mode=0750" in compose
    assert "/var/run:size=1m,uid=101,gid=101,mode=0750" in compose


def test_frontend_reuses_inherited_nginx_temp_paths_without_level_conflicts():
    """The conf.d server include must not duplicate base-image http directives."""

    root = Path(__file__).resolve().parents[1]
    nginx = (root / "frontend" / "nginx.conf").read_text(encoding="utf-8")
    directives = re.findall(
        r"(?im)^\s*(client_body_temp_path|proxy_temp_path|fastcgi_temp_path|uwsgi_temp_path|scgi_temp_path)\b",
        nginx,
    )
    assert directives == []
    assert "base image owns the http-level" in nginx

    compose = (root / "docker-compose.r14.yml").read_text(encoding="utf-8")
    for mount in (
        "/tmp:size=32m,mode=1777,noexec,nosuid,nodev",
        "/var/cache/nginx:size=16m,uid=101,gid=101,mode=0750,noexec,nosuid,nodev",
        "/var/run:size=1m,uid=101,gid=101,mode=0750,noexec,nosuid,nodev",
    ):
        assert mount in compose


def test_image_preflight_rejects_missing_runtime_layout(tmp_path):
    from scripts.r14a_image_preflight import validate_image_layout

    (tmp_path / "app" / "db" / "migrations").mkdir(parents=True)
    (tmp_path / "scripts").mkdir()
    for relative in (
        "app/main.py",
        "app/db/migrations/runner.py",
        "scripts/__init__.py",
        "scripts/deploy_bootstrap.py",
        "create_tables.py",
    ):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# synthetic\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="backend image is missing required files"):
        validate_image_layout(tmp_path)


def test_image_preflight_rejects_missing_migration_runner(tmp_path):
    from scripts.r14a_image_preflight import validate_image_layout

    (tmp_path / "app" / "db" / "migrations").mkdir(parents=True)
    (tmp_path / "scripts").mkdir()
    for relative in (
        "app/main.py",
        "scripts/__init__.py",
        "scripts/deploy_bootstrap.py",
        "create_tables.py",
    ):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# synthetic\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="runner.py"):
        validate_image_layout(tmp_path)


def test_image_preflight_rejects_module_origin_outside_application_root():
    from scripts.r14a_image_preflight import validate_import_contract

    with pytest.raises(RuntimeError, match="module origin is outside"):
        validate_import_contract(Path(__file__).resolve().parent)


def test_image_preflight_accepts_the_application_namespace_package():
    from scripts.r14a_image_preflight import validate_import_contract

    root = Path(__file__).resolve().parents[1]
    import app

    assert app.__spec__ is not None
    assert app.__spec__.submodule_search_locations
    assert getattr(app, "__file__", None) is None
    assert validate_import_contract(root) == (
        "app.main",
        "app.db.migrations.runner",
        "scripts.deploy_bootstrap",
    )


def test_deployment_entrypoints_use_module_invocation_and_image_preflight():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    entrypoint = (root / "docker" / "backend-entrypoint.sh").read_text(encoding="utf-8")
    compose_script = (root / "scripts" / "r14a_compose_acceptance.ps1").read_text(encoding="utf-8")
    assert "python -m scripts.deploy_bootstrap" in entrypoint
    assert "python scripts/deploy_bootstrap.py" not in entrypoint
    assert "scripts.r14a_image_preflight" in compose_script
    assert '"--entrypoint", "python", "api"' in compose_script
    assert '"build", "api", "frontend"' in compose_script


def test_compose_rehearsal_requires_real_bounded_outage_and_recovery():
    root = Path(__file__).resolve().parents[1]
    script = (root / "scripts" / "r14a_compose_acceptance.ps1").read_text(encoding="utf-8")
    assert "function Invoke-ReadinessOutageRehearsal" in script
    assert "signal.setitimer(signal.ITIMER_REAL, 8.0)" in script
    assert "Expected genuine HTTP 503" in script
    assert "Database-independent liveness did not remain HTTP 200" in script
    assert "Readiness did not recover to HTTP 200 without API restart" in script
    assert "r14a_readiness_outage_diagnostics=PASS" in script


def test_compose_rehearsal_clears_inherited_test_environment_and_restores_it():
    root = Path(__file__).resolve().parents[1]
    script = (root / "scripts" / "r14a_compose_acceptance.ps1").read_text(encoding="utf-8")
    assert "function Clear-ScopedEnvironment" in script
    assert '"TEST_DATABASE_URL", "ALLOW_DISPOSABLE_DATABASE_RESET"' in script
    assert '"SJSG_BROWSER_FIXTURE_DATABASE_URL"' in script
    assert "Clear-ScopedEnvironment" in script and "Restore-Environment" in script


def test_deployment_modules_are_importable_from_application_root_without_database_io():
    """Exercise the same package-root contract used by the container entrypoint."""

    root = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    environment.update(
        {
            "ENVIRONMENT": "development",
            "DATABASE_URL": "postgresql://unused/test",
            "JWT_SECRET_KEY": "R14-development-synthetic-secret-9!xYz",
            "FRONTEND_URL": "http://127.0.0.1:8080",
            "BACKEND_URL": "http://127.0.0.1:8000",
            "CORS_ORIGINS": "http://127.0.0.1:8080",
        }
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            "import scripts.deploy_bootstrap; import app.main",
        ],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    assert "ModuleNotFoundError" not in completed.stderr
