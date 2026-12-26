from pathlib import Path
from types import SimpleNamespace
import base64
import os
import subprocess
import sys
import tempfile

import pytest

from tests.disposable_db_guard import open_disposable_session


ROOT = Path(__file__).resolve().parents[1]


def _text(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_retained_entrypoints_require_stopped_writer_guard() -> None:
    launcher = _text("scripts/dev-launcher.ps1")
    assert '"AssertStopped"' in launcher
    for path in (
        "scripts/backup-retained-e2e.ps1",
        "scripts/provision-retained-e2e-r10.ps1",
        "scripts/restore-retained-e2e-r10.ps1",
    ):
        text = _text(path)
        assert "stopped-writer precondition" in text
        assert "-Action AssertStopped" in text


def test_python_upgrade_entrypoint_reuses_launcher_guard() -> None:
    text = _text("scripts/provision_isolated_e2e.py")
    assert "assert_launcher_stopped" in text
    assert '"upgrade-retained", "provision", "postupgrade"' in text


def test_provisioning_initialize_cannot_regenerate_missing_vault() -> None:
    text = _text("scripts/isolated-e2e-vault.ps1")
    marker = 'if ($Scope -eq "Provisioning")'
    assert marker in text
    assert "refusing credential generation" in text


def test_backup_relative_paths_are_powershell_51_safe_and_contained() -> None:
    text = _text("scripts/backup-retained-e2e.ps1")
    assert "GetRelativePath" not in text
    assert "Relative-Path" in text
    assert "escaped the canonical storage root" in text
    assert "unsafe relative path" in text


def test_synthetic_verification_uses_supported_review_transition() -> None:
    text = _text("scripts/provision_isolated_e2e.py")
    assert 'action="APPROVED"' in text
    assert 'action="APPROVE"' not in text


def test_synthetic_retry_uses_idempotent_existing_records() -> None:
    text = _text("scripts/provision_isolated_e2e.py")
    assert 'identifier_value="E2ER10EMPLOYER001"' in text
    assert 'idempotency_key="e2e-r10-draft-v1"' in text
    assert 'idempotency_key="e2e-r10-resume-draft-v1"' in text
    assert "if resume is None:" in text


def test_mfa_checkpoint_precedes_later_fixture_boundaries() -> None:
    text = _text("scripts/provision_isolated_e2e.py")
    checkpoint = text.index("_write_mfa_checkpoint(handoff")
    organization = text.index("create_organization(")
    assert checkpoint < organization
    assert "Private MFA checkpoint is invalid" in text


def test_interrupted_mfa_checkpoint_updates_existing_vault_only() -> None:
    text = _text("scripts/provision-retained-e2e-r10.ps1")
    assert "r10-retained-handoff.json" in text
    assert "Private handoff/checkpoint retained" in text
    assert "$success" in text
    vault = _text("scripts/isolated-e2e-vault.ps1")
    assert 'if ($Scope -eq "Provisioning")' in vault
    assert "refusing credential generation" in vault


def test_existing_factor_without_vault_material_fails_closed() -> None:
    text = _text("scripts/provision_isolated_e2e.py")
    branch = text[text.index("else:\n                employer_totp_secret"):text.index("if employer.role", text.index("else:\n                employer_totp_secret"))]
    assert "Existing isolated employer MFA factor requires DPAPI-protected TOTP material" in branch
    assert "start_totp_enrollment" not in branch


def test_mfa_checkpoint_is_written_before_factor_commit() -> None:
    text = _text("scripts/provision_isolated_e2e.py")
    checkpoint = text.index("_write_mfa_checkpoint(handoff", text.index("completed = confirm_totp_enrollment"))
    commit = text.index("db.commit()", checkpoint)
    assert checkpoint < commit
    assert "_checkpoint_secret" in text


def test_r11_wrapper_is_separate_and_requires_exact_operations() -> None:
    text = _text("scripts/provision-retained-e2e-r11.ps1")
    assert 'ValidateSet("Backup", "Verify", "Upgrade", "Provision", "VerifyFixture", "Restore")' in text
    assert 'UPGRADE-sjsg_e2e_r7_isolated-16-to-17' in text
    assert 'PROVISION-sjsg_e2e_r7_isolated-r11-credential' in text
    assert 'RESTORE-sjsg_e2e_r7_isolated-to-verified-migration16-backup' in text
    assert "isolated container and DPAPI vault precondition" in text
    assert "No secret value was printed" in text


def test_r11_python_rejects_wrong_identity_migration_and_unverified_backup() -> None:
    text = _text("scripts/provision_retained_e2e_r11.py")
    assert 'manifest.get("profile") != "R11"' in text
    assert 'manifest.get("database") != E2E_DATABASE' in text
    assert 'tuple(manifest.get("source_ledger", ())) != SOURCE_MIGRATIONS' in text
    assert 'Independent R11 backup verification is missing' in text
    assert 'R11 backup artifact hash mismatch' in text
    assert 'Exact R11 retained-fixture upgrade approval token is missing' in text


def test_r11_provisioning_is_idempotent_and_refuses_partial_duplicate_recovery() -> None:
    text = _text("scripts/provision_retained_e2e_r11.py")
    assert 'IDEMPOTENCY_KEY = "e2e-r11-credential-v1"' in text
    assert "CredentialService(db).create(candidate_id, payload)" in text
    assert "_curate_synthetic_learning_resources(db)" in text
    assert 'failures.append("approved_learning_catalog")' in text
    assert "Existing R11 credential lacks its idempotency evidence; refusing duplicate recovery" in text
    assert "CURRENT_MIGRATIONS" in text


@pytest.mark.database_guard_contract
def test_database_backed_helpers_refuse_unauthorized_direct_invocation(monkeypatch) -> None:
    """A direct helper call cannot reach SessionLocal without disposable authority."""

    class SpySessionFactory:
        def __init__(self, database: str):
            self.calls = 0
            self.kw = {
                "bind": SimpleNamespace(
                    url=SimpleNamespace(
                        drivername="postgresql+psycopg2",
                        username="sjsg_test",
                        host="127.0.0.1",
                        port=55432,
                        database=database,
                    )
                )
            }

        def __call__(self):
            self.calls += 1
            raise AssertionError("unauthorized helper attempted a database connection")

    def set_authority(
        monkeypatch,
        database: str = "sjsg_pytest_db",
        expected_name: str = "sjsg_pytest_db",
    ) -> None:
        monkeypatch.setenv("SJSG_PYTEST_DATABASE_NAME", expected_name)
        monkeypatch.setenv(
            "TEST_DATABASE_URL",
            f"postgresql+psycopg2://sjsg_test@127.0.0.1:55432/{database}",
        )

    # The missing-URL boundary is independent of reset authority or engine
    # metadata and must fail before any factory can be called.
    missing_url = SpySessionFactory("sjsg_pytest_db")

    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    monkeypatch.delenv("ALLOW_DISPOSABLE_DATABASE_RESET", raising=False)
    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL"):
        open_disposable_session(missing_url)
    assert missing_url.calls == 0

    # Set a complete synthetic identity so this case reaches the intended
    # reset-authority guard even when the owner shell inherited another name.
    set_authority(monkeypatch)
    monkeypatch.delenv("ALLOW_DISPOSABLE_DATABASE_RESET", raising=False)
    missing_reset = SpySessionFactory("sjsg_pytest_db")
    with pytest.raises(RuntimeError, match="approved disposable reset authority"):
        open_disposable_session(missing_reset)
    assert missing_reset.calls == 0

    # A wrong URL database fails the identity contract before a factory call.
    set_authority(monkeypatch, database="application", expected_name="sjsg_pytest_db")
    monkeypatch.setenv(
        "ALLOW_DISPOSABLE_DATABASE_RESET", "sjsg_pytest_db@127.0.0.1:55432"
    )
    wrong_database = SpySessionFactory("application")
    with pytest.raises(RuntimeError, match="approved disposable database"):
        open_disposable_session(wrong_database)
    assert wrong_database.calls == 0

    # A valid environment cannot authorize a factory bound to another engine.
    set_authority(monkeypatch)
    monkeypatch.setenv(
        "ALLOW_DISPOSABLE_DATABASE_RESET", "sjsg_pytest_db@127.0.0.1:55432"
    )
    mismatched_engine = SpySessionFactory("wrong_binding")
    with pytest.raises(RuntimeError, match="not bound to the approved disposable database"):
        open_disposable_session(mismatched_engine)
    assert mismatched_engine.calls == 0


@pytest.mark.database_guard_contract
def test_historical_boundary_recovery_only_resets_guarded_disposable_schema(monkeypatch) -> None:
    """A failed migration test may recover its boundary, never an unguarded DB."""
    from app.db.migrations import runner
    from tests import migration_test_helpers as helpers

    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_pytest_db",
    )
    monkeypatch.setenv("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db")
    monkeypatch.setenv(
        "ALLOW_DISPOSABLE_DATABASE_RESET", "sjsg_pytest_db@127.0.0.1:55432"
    )
    monkeypatch.setattr(
        runner,
        "migration_status",
        lambda _engine: [SimpleNamespace(version="20261219_01", applied=True)],
    )
    reset_calls: list[object] = []
    monkeypatch.setattr(
        helpers,
        "reset_latest_disposable_schema",
        lambda database_engine: reset_calls.append(database_engine),
    )
    monkeypatch.setattr(
        runner,
        "MIGRATIONS",
        (SimpleNamespace(VERSION="20261221_01"),),
    )

    guarded_engine = SimpleNamespace(
        url=SimpleNamespace(
            drivername="postgresql+psycopg2",
            username="sjsg_test",
            host="127.0.0.1",
            port=55432,
            database="sjsg_pytest_db",
        )
    )
    helpers.ensure_latest_disposable_schema(guarded_engine)
    assert len(reset_calls) == 1

    reset_calls.clear()
    monkeypatch.setattr(
        runner,
        "migration_status",
        lambda _engine: [SimpleNamespace(version="20261221_01", applied=True)],
    )
    helpers.ensure_latest_disposable_schema(guarded_engine)
    assert reset_calls == []


@pytest.mark.database_guard_contract
def test_historical_boundary_recovery_checks_authority_before_status_query(monkeypatch) -> None:
    from app.db.migrations import runner
    from tests import migration_test_helpers as helpers

    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_pytest_db",
    )
    monkeypatch.setenv("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db")
    monkeypatch.delenv("ALLOW_DISPOSABLE_DATABASE_RESET", raising=False)
    monkeypatch.setattr(
        runner,
        "migration_status",
        lambda _engine: (_ for _ in ()).throw(
            AssertionError("status query occurred before authority validation")
        ),
    )
    guarded_engine = SimpleNamespace(
        url=SimpleNamespace(
            drivername="postgresql+psycopg2",
            username="sjsg_test",
            host="127.0.0.1",
            port=55432,
            database="sjsg_pytest_db",
        )
    )
    with pytest.raises(RuntimeError, match="approved disposable reset authority"):
        helpers.ensure_latest_disposable_schema(guarded_engine)
    with pytest.raises(RuntimeError, match="approved disposable reset authority"):
        helpers.upgrade_through(guarded_engine, "20261221_01")


@pytest.mark.database_guard_contract
def test_synthetic_cleanup_removes_only_default_subject_state(monkeypatch) -> None:
    from tests.session_helpers import remove_default_r13_subject_states
    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_pytest_db",
    )
    monkeypatch.setenv("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db")
    monkeypatch.setenv("ALLOW_DISPOSABLE_DATABASE_RESET", "sjsg_pytest_db@127.0.0.1:55432")

    class Result:
        def __init__(self, value=None, rows=None):
            self.value = value
            self.rows = rows or []

        def scalar_one(self):
            return self.value

        def one(self):
            return self.value

        def mappings(self):
            return self

        def all(self):
            return self.rows

    class Dialect:
        name = "postgresql"

    class Engine:
        url = SimpleNamespace(
            drivername="postgresql+psycopg2",
            username="sjsg_test",
            host="127.0.0.1",
            port=55432,
            database="sjsg_pytest_db",
        )

    class Connection:
        dialect = Dialect()
        engine = Engine()

        def __init__(self, rows):
            self.rows = rows
            self.statements = []

        def execute(self, statement, *_args, **_kwargs):
            sql = str(statement)
            self.statements.append(sql)
            if "to_regclass" in sql:
                return Result("r13_privacy_subject_states")
            if "current_database" in sql:
                return Result(("sjsg_pytest_db", "sjsg_test"))
            if sql.lstrip().startswith("SELECT subject_user_id"):
                return Result(rows=self.rows)
            return Result()

    connection = Connection(
        [
            {
                "subject_user_id": 7,
                "state": "ACTIVE",
                "state_version": 1,
                "access_generation": 0,
                "current_request_id": None,
                "requested_at": None,
                "completed_at": None,
            }
        ]
    )
    remove_default_r13_subject_states(connection, [7])
    assert any("DELETE FROM r13_privacy_subject_states" in sql for sql in connection.statements)


@pytest.mark.database_guard_contract
def test_synthetic_cleanup_refuses_meaningful_privacy_state(monkeypatch) -> None:
    from tests.session_helpers import remove_default_r13_subject_states
    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_pytest_db",
    )
    monkeypatch.setenv("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db")
    monkeypatch.setenv("ALLOW_DISPOSABLE_DATABASE_RESET", "sjsg_pytest_db@127.0.0.1:55432")

    class Result:
        def scalar_one(self):
            return "r13_privacy_subject_states"

        def one(self):
            return ("sjsg_pytest_db", "sjsg_test")

        def mappings(self):
            return self

        def all(self):
            return [{
                "subject_user_id": 7,
                "state": "DELETED_RESTRICTED",
                "state_version": 2,
                "access_generation": 1,
                "current_request_id": None,
                "requested_at": None,
                "completed_at": None,
            }]

    class Dialect:
        name = "postgresql"

    class Engine:
        url = SimpleNamespace(
            drivername="postgresql+psycopg2",
            username="sjsg_test",
            host="127.0.0.1",
            port=55432,
            database="sjsg_pytest_db",
        )

    class Connection:
        dialect = Dialect()
        engine = Engine()

        def execute(self, statement, *_args, **_kwargs):
            if "to_regclass" in str(statement):
                return Result()
            return Result()

    with pytest.raises(RuntimeError, match="cannot erase non-default R13 privacy evidence"):
        remove_default_r13_subject_states(Connection(), [7])


@pytest.mark.database_guard_contract
def test_synthetic_cleanup_rejects_wrong_bound_connection_before_sql(monkeypatch) -> None:
    """A disposable authority cannot bless a connection bound elsewhere."""
    from tests.session_helpers import remove_default_r13_subject_states

    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_pytest_db",
    )
    monkeypatch.setenv("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db")
    monkeypatch.setenv(
        "ALLOW_DISPOSABLE_DATABASE_RESET", "sjsg_pytest_db@127.0.0.1:55432"
    )

    class Dialect:
        name = "postgresql"

    class Engine:
        url = SimpleNamespace(
            drivername="postgresql+psycopg2",
            username="sjsg_test",
            host="127.0.0.1",
            port=55432,
            database="sjsg_other_db",
        )

    class Connection:
        dialect = Dialect()
        engine = Engine()

        def execute(self, *_args, **_kwargs):
            raise AssertionError("wrong-bound connection reached SQL")

    with pytest.raises(RuntimeError, match="not bound to the approved disposable database"):
        remove_default_r13_subject_states(Connection(), [7])


@pytest.mark.database_guard_contract
def test_email_cleanup_checks_authority_before_lookup(monkeypatch) -> None:
    """Pattern-based cleanup must not query users before reset authorization."""
    from tests.session_helpers import remove_default_r13_subject_states_by_email

    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_pytest_db",
    )
    monkeypatch.setenv("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db")
    monkeypatch.delenv("ALLOW_DISPOSABLE_DATABASE_RESET", raising=False)

    class Dialect:
        name = "postgresql"

    class Engine:
        url = SimpleNamespace(
            drivername="postgresql+psycopg2",
            username="sjsg_test",
            host="127.0.0.1",
            port=55432,
            database="sjsg_pytest_db",
        )

    class Connection:
        dialect = Dialect()
        engine = Engine()

        def execute(self, *_args, **_kwargs):
            raise AssertionError("unauthorized cleanup issued a lookup")

    with pytest.raises(RuntimeError, match="approved disposable reset authority"):
        remove_default_r13_subject_states_by_email(Connection(), "synthetic-%")


@pytest.mark.database_guard_contract
def test_bound_session_uses_its_guarded_connection_without_rebinding(monkeypatch) -> None:
    """Session-style bindings retain the caller transaction and endpoint."""
    from tests.disposable_db_guard import require_bound_disposable_connection

    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_pytest_db",
    )
    monkeypatch.setenv("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db")
    monkeypatch.setenv(
        "ALLOW_DISPOSABLE_DATABASE_RESET", "sjsg_pytest_db@127.0.0.1:55432"
    )

    class Result:
        def one(self):
            return ("sjsg_pytest_db", "sjsg_test")

    class Engine:
        url = SimpleNamespace(
            drivername="postgresql+psycopg2",
            username="sjsg_test",
            host="127.0.0.1",
            port=55432,
            database="sjsg_pytest_db",
        )

    class Connection:
        engine = Engine()

        def execute(self, *_args, **_kwargs):
            return Result()

    class BoundSession:
        def get_bind(self):
            return self._engine

        def connection(self):
            return Connection()

        _engine = Engine()

    assert require_bound_disposable_connection(BoundSession()) == "sjsg_pytest_db"


def test_r11_synthetic_catalog_curation_is_idempotent_and_recommendable() -> None:
    with open_disposable_session() as db:
        from app.models.content import LearningResource
        from app.services.learning_recommendation_service import rank_learning_resources
        from app.services.skill_gap_service import skill_gap_service
        from scripts import provision_retained_e2e_r11 as r11

        titles = [definition["title"] for definition in r11.SYNTHETIC_LEARNING_RESOURCES]
        assert db.query(LearningResource).filter(LearningResource.title.in_(titles)).count() == 0
        r11._curate_synthetic_learning_resources(db)
        db.flush()
        first_ids = {
            row.title: row.id
            for row in db.query(LearningResource)
            .filter(LearningResource.title.in_(titles))
            .all()
        }
        assert len(first_ids) == 2
        assert r11._synthetic_catalog_is_recommendable(db)

        r11._curate_synthetic_learning_resources(db)
        db.flush()
        rows = (
            db.query(LearningResource)
            .filter(LearningResource.title.in_(titles))
            .order_by(LearningResource.id)
            .all()
        )
        assert {row.title: row.id for row in rows} == first_ids
        assert all(row.review_status == "APPROVED" for row in rows)
        assert all(row.learning_cost == "FREE" for row in rows)
        assert all(row.certificate_cost == "UNKNOWN" for row in rows)
        assert all(
            len(
                rank_learning_resources(
                    [row],
                    skill_key=skill_gap_service._key(row.skill),
                    target_text="backend engineer docker rest api",
                )
            )
            == 1
            for row in rows
        )
        db.rollback()


def test_r11_recovery_reuses_profile_bound_restore_and_quarantines_resume() -> None:
    restore = _text("scripts/restore-retained-e2e-r10.ps1")
    backup = _text("scripts/backup-retained-e2e.ps1")
    assert '[ValidateSet("R10", "R11", "R12", "R13")]' in restore
    assert 'migration16-backup' in restore
    assert 'migration17-backup' in restore
    assert '-Profile $Profile' in restore
    assert 'resumeQuarantine' in restore
    assert 'verification.json' in backup
    assert 'manifest_sha256' in backup
    assert 'NullOrWhiteSpace([string]$manifest.profile)' in backup


def test_r11_launcher_conflict_and_missing_approval_fail_closed() -> None:
    wrapper = _text("scripts/provision-retained-e2e-r11.ps1")
    python = _text("scripts/provision_retained_e2e_r11.py")
    assert 'AssertStopped' in wrapper
    assert 'if ($LASTEXITCODE -ne 0)' in wrapper
    assert 'if ($ApprovalToken -ne "UPGRADE-sjsg_e2e_r7_isolated-16-to-17")' in wrapper
    assert 'if ($ApprovalToken -ne "PROVISION-sjsg_e2e_r7_isolated-r11-credential")' in wrapper
    assert 'if os.environ.get("TEST_DATABASE_URL") or os.environ.get("ALLOW_DISPOSABLE_DATABASE_RESET")' in python


def test_current_database_guard_accepts_exact_ordered_current_migration_22_ledger() -> None:
    from scripts.dev_database_guard import EXPECTED_MIGRATIONS, _validate_ledger

    _validate_ledger(EXPECTED_MIGRATIONS)
    assert len(EXPECTED_MIGRATIONS) == 22
    assert EXPECTED_MIGRATIONS[-1] == "20261225_01_role_skill_catalog"


@pytest.mark.database_guard_contract
def test_database_guard_profiles_preserve_r11_and_r12_historical_boundaries() -> None:
    from scripts.dev_database_guard import (
        EXPECTED_MIGRATIONS,
        HISTORICAL_PROFILE_ENDINGS,
        R11_MIGRATIONS,
        R12_MIGRATIONS,
        R13_1_MIGRATIONS,
        R13_2_MIGRATIONS,
        R13_MIGRATIONS,
        _profile_through,
        _validate_ledger,
    )

    _validate_ledger(R11_MIGRATIONS, R11_MIGRATIONS)
    _validate_ledger(R12_MIGRATIONS, R12_MIGRATIONS)
    _validate_ledger(R13_1_MIGRATIONS, R13_1_MIGRATIONS)
    _validate_ledger(R13_2_MIGRATIONS, R13_2_MIGRATIONS)
    _validate_ledger(R13_MIGRATIONS, R13_MIGRATIONS)
    _validate_ledger(EXPECTED_MIGRATIONS, EXPECTED_MIGRATIONS)
    assert len(R11_MIGRATIONS) == 17
    assert R11_MIGRATIONS[-1] == HISTORICAL_PROFILE_ENDINGS["r11"]
    assert len(R12_MIGRATIONS) == 18
    assert R12_MIGRATIONS[-1] == "20261220_01_subscription_payment_foundation"
    assert len(R13_1_MIGRATIONS) == 19
    assert len(R13_2_MIGRATIONS) == 20
    assert R13_2_MIGRATIONS[-1] == "20261222_01_r13_privacy_export_deletion"
    assert len(R13_MIGRATIONS) == 21
    assert R13_MIGRATIONS[-1] == "20261224_01_r13_reconciliation"

    future_registry = EXPECTED_MIGRATIONS + ("future_additive_migration",)
    assert _profile_through(future_registry, HISTORICAL_PROFILE_ENDINGS["r11"]) == R11_MIGRATIONS
    assert _profile_through(future_registry, HISTORICAL_PROFILE_ENDINGS["r12"]) == R12_MIGRATIONS
    assert _profile_through(future_registry, HISTORICAL_PROFILE_ENDINGS["r13"]) == R13_MIGRATIONS


def test_r11_synthetic_target_fixture_matches_server_skill_gap_contract() -> None:
    from app.services.skill_gap_service import skill_gap_service
    from scripts.provision_isolated_e2e import (
        SYNTHETIC_TARGET_DESCRIPTION,
        SYNTHETIC_TARGET_MATCHED_SKILLS,
        SYNTHETIC_TARGET_MISSING_SKILLS,
        SYNTHETIC_TARGET_MATCH_PERCENTAGE,
        SYNTHETIC_TARGET_ROLE,
    )

    target_skills = skill_gap_service.extract_target_skills(SYNTHETIC_TARGET_ROLE, SYNTHETIC_TARGET_DESCRIPTION)
    analysis = skill_gap_service.analyze(
        ["Python", "FastAPI", "PostgreSQL", "React", "TypeScript"],
        target_skills,
        role=SYNTHETIC_TARGET_ROLE,
        job_description=SYNTHETIC_TARGET_DESCRIPTION,
    )
    assert analysis["matched_skills"] == SYNTHETIC_TARGET_MATCHED_SKILLS
    assert analysis["missing_skills"] == SYNTHETIC_TARGET_MISSING_SKILLS
    assert analysis["match_percentage"] == SYNTHETIC_TARGET_MATCH_PERCENTAGE


@pytest.mark.parametrize(
    "mutator",
    [
        lambda ledger: ledger[:-1],
        lambda ledger: ledger[:-1] + ("unexpected_migration",),
        lambda ledger: (ledger[1], ledger[0], *ledger[2:]),
        lambda ledger: ledger[:-1] + ("20261219_01_learning_catalog_credentialz",),
    ],
)
def test_current_database_guard_rejects_incomplete_unexpected_reordered_or_altered_ledger(mutator) -> None:
    from scripts.dev_database_guard import EXPECTED_MIGRATIONS, DatabaseGuardError, _validate_ledger

    with pytest.raises(DatabaseGuardError, match="Migration ledger mismatch"):
        _validate_ledger(mutator(EXPECTED_MIGRATIONS))


def test_current_runner_uses_r11_current_fixture_verifier_and_sanitized_diagnostics() -> None:
    runner = _text("scripts/run-e2e.ps1")
    provisioner = _text("scripts/provision_isolated_e2e.py")
    r11 = _text("scripts/provision_retained_e2e_r11.py")
    assert "provision-retained-e2e-r11.ps1" in runner
    assert "-Action VerifyFixture" in runner
    assert "ledger != expected_migrations" in provisioner
    assert "candidate_fixture_counts" in provisioner
    assert "publication_fixture_counts" in provisioner
    assert "verify as verify_legacy_fixture" in r11
    assert "verify_legacy_fixture(expected_migrations=R11_CURRENT_MIGRATIONS)" in r11


def test_r12_retained_wrapper_binds_migration_17_backup_and_offline_fixture() -> None:
    wrapper = _text("scripts/provision-retained-e2e-r12.ps1")
    provisioner = _text("scripts/provision_retained_e2e_r12.py")
    assert 'ValidateSet("Backup", "Verify", "Upgrade", "Provision", "VerifyFixture", "Restore")' in wrapper
    assert 'UPGRADE-sjsg_e2e_r7_isolated-17-to-18' in wrapper
    assert 'PROVISION-sjsg_e2e_r7_isolated-r12-offline-subscription' in wrapper
    assert 'RESTORE-sjsg_e2e_r7_isolated-to-verified-migration17-backup' in wrapper
    assert 'Profile R12' in wrapper
    assert 'R12 backup manifest identity or migration-17 ledger is invalid' in provisioner
    assert 'Independent R12 backup verification is missing' in provisioner
    assert 'isolated_e2e_r12_offline_fixture_provision=PASS (read-only)' in provisioner
    assert 'R12 retained fixture operations are disabled in production' in provisioner
    assert 'subscription_plans' in provisioner and 'currency = \'INR\'' in provisioner
    assert '$savedEnvironment = @{}' in wrapper and 'SetEnvironmentVariable($name, $savedEnvironment[$name]' in wrapper
    assert '_assert_isolated_process()' in provisioner


def test_r12_backup_restore_profiles_and_runner_switch_are_strict() -> None:
    backup = _text("scripts/backup-retained-e2e.ps1")
    restore = _text("scripts/restore-retained-e2e-r10.ps1")
    runner = _text("scripts/run-e2e.ps1")
    assert '[ValidateSet("R10", "R11", "R12", "R13")]' in backup
    assert '[ValidateSet("R10", "R11", "R12", "R13")]' in restore
    assert '20261219_01_learning_catalog_credentials' in backup
    assert '$Profile -eq "R12"' in backup and '$Profile -eq "R12"' in restore
    assert '[ValidateSet("R11", "R12", "R13", "E1")]' in runner
    assert '[string]$Fixture = "R13"' in runner
    launcher = _text("scripts/dev-launcher.ps1")
    assert '"r13"' in launcher and 'Unsupported migration profile' in launcher
    assert '$r12RetainedWrapper' in runner
    assert 'if ($Fixture -eq "R12")' in runner
    assert 'R12 browser spec requires -Fixture R12.' in runner
    assert 'Set-TemporaryEnvironment "SJSG_ISOLATED_E2E" "1"' in runner
    assert 'Set-TemporaryEnvironment "SJSG_MIGRATION_PROFILE" $selectedMigrationProfile' in runner
    assert 'PAYMENT_WEBHOOK_SIGNING_KEY' in runner
    aggregate = _text("test-all.cmd")
    browser = _text("test-e2e.cmd")
    smoke = _text("test-e2e-smoke.cmd")
    for entrypoint in (aggregate, browser, smoke):
        assert 'SJSG_E2E_FIXTURE_PROFILE=R13' in entrypoint
        assert '-Fixture "%SJSG_E2E_FIXTURE_PROFILE%"' in entrypoint


@pytest.mark.database_guard_contract
def test_current_aggregate_binds_retained_r13_ledger_without_changing_historical_profiles() -> None:
    runner = _text("scripts/run-e2e.ps1")
    aggregate = _text("test-all.cmd")
    assert '[ValidateSet("R11", "R12", "R13", "E1")]' in runner
    assert '$Fixture -eq "R13") { "r13" }' in runner
    assert 'migrationProfile = if ($Fixture -eq "E1") { "current" }' in runner
    assert 'SJSG_E2E_FIXTURE_PROFILE=R13' in aggregate
    assert 'R12 browser spec requires -Fixture R12.' in runner
    assert 'R13 retained synthetic fixture evidence' in runner
    assert 'migration 21' in runner
    assert 'Current-schema E1 catalog fixture verification' in runner
    assert 'e1-role-skill-catalog.spec.ts' in runner
    assert 'if ($Fixture -eq "E1")' in runner and '"--grep", "@e1"' in runner
    assert '$diagnosticAll = $Fixture -eq "E1"' in runner
    assert '"--grep-invert", "@e1|@e2"' in runner
    # The vault intentionally owns secrets and identities, not non-secret
    # authentication policy flags.  The aggregate runner must establish those
    # flags in its own process before the browser preflight; a launcher child
    # cannot retroactively populate its parent environment.
    assert "function Set-IsolatedAuthenticationFlags" in runner
    assert 'Set-IsolatedAuthenticationFlags' in runner
    assert 'AUTH_SESSION_SECURITY_ENABLED", "MFA_AUTHENTICATION_ENABLED' in runner
    assert 'must be true for isolated browser acceptance' in runner
    assert 'Required isolated E2E settings missing:' in runner
    assert 'function Enter-BackendRegressionProfile' in runner
    assert 'Backend regression profile isolated from browser authentication flags.' in runner
    assert 'Save-Environment $name' in runner
    assert 'Restore-Environment' in runner
    restore_index = runner.index('& $secretStore -Action Restore -Scope $secretScope')
    flags_index = runner.index('    Set-IsolatedAuthenticationFlags', restore_index)
    assert flags_index > restore_index
    assert flags_index < runner.index('Assert-Environment', flags_index)
    pytest_runner = runner[runner.index('function Invoke-PytestSuite'):runner.index('function Set-EphemeralR12WebhookConfiguration')]
    assert pytest_runner.index('Enter-BackendRegressionProfile') < pytest_runner.index('Invoke-Checked "Full pytest regression"')

    # Exercise the actual runner in a fresh PowerShell process with browser
    # flags deliberately inherited. The backend profile must clear them before
    # any database or application work; this is stronger than source inspection
    # while remaining database-independent.
    probe_env = dict(os.environ)
    probe_env['AUTH_SESSION_SECURITY_ENABLED'] = 'true'
    probe_env['MFA_AUTHENTICATION_ENABLED'] = 'true'
    probe = subprocess.run(
        [
            'powershell.exe', '-NoLogo', '-NoProfile', '-NonInteractive',
            '-ExecutionPolicy', 'Bypass', '-File', str(ROOT / 'scripts' / 'run-e2e.ps1'),
            '-ValidateBackendProfile',
        ],
        cwd=ROOT,
        env=probe_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert probe.returncode == 0, probe.stderr or probe.stdout
    assert 'Backend profile contract PASS.' in probe.stdout


@pytest.mark.database_guard_contract
def test_e1_browser_profile_is_current_schema_and_unique_disposable() -> None:
    runner = _text("scripts/run-e2e.ps1")
    launcher = _text("scripts/dev-launcher.ps1")
    provisioner = _text("scripts/provision_catalog_browser_fixture.py")
    wrapper = _text("scripts/e1_final_acceptance.ps1")
    assert 'ValidateSet("R11", "R12", "R13", "E1")' in runner
    assert 'migrationProfile = if ($Fixture -eq "E1") { "current" }' in runner
    assert "Current-schema E1 catalog fixture verification" in runner
    assert "SJSG_E2E_DATABASE_NAME" in launcher
    assert "sjsg_e2e_catalog_[a-z0-9]+" in provisioner
    assert "E1 catalog fixture approval token is missing" in provisioner
    spec = _text("frontend/e2e/specs/e1-role-skill-catalog.spec.ts")
    assert 'test.describe("@e1 E1 role and skill catalog acceptance"' in spec
    e2_spec = _text("frontend/e2e/specs/e2-employer-job.spec.ts")
    assert 'test.describe("@e2 E2 catalog-backed employer job drafting"' in e2_spec
    assert 'x-csrf-token' in e2_spec
    assert 'candidate cannot read employer drafts across the tenant boundary' in e2_spec
    assert 'e2-employer-job.spec.ts' in runner
    assert 'E2 employer catalog browser acceptance' in wrapper
    assert '[switch]$SkipE1Browser' in wrapper
    assert 'Reusing owner-confirmed E1 browser acceptance' in wrapper
    assert 'SJSG_E2E_PRIVATE_HANDOFF' in wrapper
    assert 'Import-E1PrivateHandoff' in runner
    # The E2 probe now uses the role-bound worker-memory session helper rather
    # than a removed standalone token variable.  This preserves authenticated
    # 403 tenant isolation without persisting or logging bearer material.
    assert 'candidateSession' in e2_spec
    assert 'authenticatedRequestHeaders(candidateSession)' in e2_spec
    main_start = runner.index("try {", runner.index("function Remove-RunRoot"))
    main = runner[main_start:]
    restore = main.index("& $secretStore -Action Restore -Scope $secretScope")
    assert main.index('Save-Environment "SJSG_E2E_DATABASE_NAME"') < restore
    assert main.index('Set-TemporaryEnvironment "SJSG_E2E_DATABASE_NAME" $e1DatabaseOverride') > restore
    assert main.index('Set-TemporaryEnvironment "SJSG_E2E_DATABASE_URL" $e1DatabaseUrlOverride') > restore
    assert main.index('Set-TemporaryEnvironment "DATABASE_URL" $e1ApplicationUrlOverride') > restore
    assert 'Invoke-Checked "DPAPI E2E restore"' in main
    assert 'Set-TemporaryEnvironment "SJSG_E2E_FIXTURE_PROFILE" $Fixture' in main
    assert 'SJSG_DEV_NO_BROWSER' in wrapper
    assert 'if ($vaultExitCode -ne 0)' in launcher
    assert 'E1 launcher database binding is incomplete or inconsistent.' in launcher
    assert 'Assert-BrowserAuthenticationConfiguration' in runner
    assert 'non-consuming preflight' in runner
    assert 'postgresql+psycopg2://sjsg_test@127.0.0.1:55432/$dbName' in wrapper
    assert 'SJSG_E2E_CATALOG_APPROVAL = "CLEANUP-sjsg_e2e_catalog"' in wrapper
    assert 'Launcher shutdown before E1 cleanup' in wrapper
    assert 'if (-not $cleanupSucceeded)' in wrapper
    assert 'Invoke-Checked "Retained R13 compatibility aggregate"' in wrapper
    assert '& $python -m scripts.provision_isolated_e2e databases' in wrapper
    assert '& $python -m scripts.provision_isolated_e2e provision --handoff $handoff' in wrapper
    assert '"PGPASSWORD", "JWT_SECRET_KEY", "AUTH_ABUSE_HMAC_KEY"' in wrapper
    assert 'SetEnvironmentVariable($name, $value, "Process")' in wrapper
    preflight = _text("scripts/e1_provisioning_preflight.py")
    assert "e1_provisioning_preflight=PASS" in preflight
    assert 'MFA_AUTHENTICATION_ENABLED"' in preflight
    assert 'from app.core.config import settings' in preflight
    assert wrapper.index('"E1 provisioning preflight"') < wrapper.index('"Current-schema disposable setup"')

    # A fresh interpreter must reject an incomplete synthetic environment
    # before importing application settings or touching a database.  This
    # catches the exact class of configuration drift that previously reached
    # start_totp_enrollment only after database creation.
    clean_env = dict(os.environ)
    for name in (
        "DATABASE_URL", "PGPASSWORD", "JWT_SECRET_KEY", "AUTH_ABUSE_HMAC_KEY",
        "MFA_TOTP_ACTIVE_KEY_VERSION", "MFA_TOTP_KEYS", "RESUME_LOCAL_STORAGE_ROOT",
        "FRONTEND_URL", "BACKEND_URL", "CORS_ORIGINS", "SJSG_E2E_DATABASE_NAME",
        "SJSG_E2E_DATABASE_URL", "SJSG_E2E_CANDIDATE_EMAIL", "SJSG_E2E_CANDIDATE_PASSWORD",
        "SJSG_E2E_ADMIN_EMAIL", "SJSG_E2E_ADMIN_PASSWORD", "SJSG_E2E_EMPLOYER_EMAIL",
        "SJSG_E2E_EMPLOYER_PASSWORD", "AUTH_SESSION_SECURITY_ENABLED",
        "MFA_AUTHENTICATION_ENABLED", "ENVIRONMENT", "RESUME_STORAGE_BACKEND",
        "RESUME_S3_ENDPOINT_URL", "RESUME_S3_REGION", "RESUME_S3_BUCKET",
        "RESUME_S3_PREFIX", "RESUME_S3_VERSIONING", "CODE_EXECUTION_ENABLED",
        "UNSAFE_LOCAL_EXECUTION_ACKNOWLEDGED", "LOCAL_AI_INFERENCE_ENABLED",
        "EXTERNAL_AI_INFERENCE_ENABLED", "EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED",
        "EMAIL_VERIFICATION_ENFORCEMENT_ENABLED", "PAYMENT_WEBHOOK_OFFLINE_ENABLED",
        "PAYMENT_WEBHOOK_SIGNING_KEY", "PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY",
    ):
        clean_env.pop(name, None)
    result = subprocess.run(
        [sys.executable, "-m", "scripts.e1_provisioning_preflight"],
        cwd=ROOT,
        env=clean_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "MFA_AUTHENTICATION_ENABLED" in result.stderr
    assert "e1_provisioning_preflight=PASS" not in result.stdout

    # The corrected positive path is also exercised in a fresh interpreter;
    # this proves settings initialization consumes the process-scoped MFA
    # boundary without opening PostgreSQL or relying on the parent process's
    # cached application settings.
    with tempfile.TemporaryDirectory(prefix="sjsg-e1-preflight-") as resume_root:
        positive_env = dict(clean_env)
        positive_env.update(
            {
                "DATABASE_URL": "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_e2e_catalog_preflight",
                "PGPASSWORD": "disposable-only-not-printed",
                "JWT_SECRET_KEY": "preflight-jwt-key-abcdefghijklmnopqrstuvwxyz-0123456789",
                "AUTH_ABUSE_HMAC_KEY": "preflight-abuse-key-ABCDEFGHIJKLMNOPQRSTUVWXYZ-0123456789",
                "MFA_TOTP_ACTIVE_KEY_VERSION": "1",
                "MFA_TOTP_KEYS": '{"1":"' + base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=") + '"}',
                "RESUME_LOCAL_STORAGE_ROOT": resume_root,
                "FRONTEND_URL": "http://127.0.0.1:5174",
                "BACKEND_URL": "http://127.0.0.1:8000",
                "CORS_ORIGINS": "http://127.0.0.1:5174",
                    "AUTH_SESSION_SECURITY_ENABLED": "true",
                    "MFA_AUTHENTICATION_ENABLED": "true",
                    "MFA_ADMIN_BOOTSTRAP_CLI_ENABLED": "false",
                    "ENVIRONMENT": "development",
                    "RESUME_STORAGE_BACKEND": "local",
                    "CODE_EXECUTION_ENABLED": "false",
                    "UNSAFE_LOCAL_EXECUTION_ACKNOWLEDGED": "false",
                    "EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED": "false",
                    "EMAIL_VERIFICATION_ENFORCEMENT_ENABLED": "false",
                    "PAYMENT_WEBHOOK_OFFLINE_ENABLED": "false",
                    "SMTP_HOST": "127.0.0.1",
                    "SMTP_PORT": "1",
                    "SMTP_USERNAME": "",
                    "SMTP_PASSWORD": "",
                    "SMTP_FROM_EMAIL": "",
                "SJSG_E2E_DATABASE_NAME": "sjsg_e2e_catalog_preflight",
                "SJSG_E2E_DATABASE_URL": "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_e2e_catalog_preflight",
                "SJSG_E2E_CANDIDATE_EMAIL": "candidate.preflight@example.test",
                "SJSG_E2E_CANDIDATE_PASSWORD": "Candidate-preflight-42!",
                "SJSG_E2E_ADMIN_EMAIL": "admin.preflight@example.test",
                "SJSG_E2E_ADMIN_PASSWORD": "Admin-preflight-42!",
                "SJSG_E2E_EMPLOYER_EMAIL": "employer.preflight@example.test",
                "SJSG_E2E_EMPLOYER_PASSWORD": "Employer-preflight-42!",
            }
        )
        positive = subprocess.run(
            [sys.executable, "-m", "scripts.e1_provisioning_preflight"],
            cwd=ROOT,
            env=positive_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert positive.returncode == 0, positive.stderr
        assert "e1_provisioning_preflight=PASS" in positive.stdout


def test_r13_retained_wrapper_binds_migration_18_to_21_and_is_read_only_provisioning() -> None:
    wrapper = _text("scripts/provision-retained-e2e-r13.ps1")
    provisioner = _text("scripts/provision_retained_e2e_r13.py")
    runner = _text("scripts/run-e2e.ps1")
    assert 'ValidateSet("Backup", "Verify", "Upgrade", "Provision", "VerifyFixture", "Restore")' in wrapper
    assert 'UPGRADE-sjsg_e2e_r7_isolated-18-to-21' in wrapper
    assert 'PROVISION-sjsg_e2e_r7_isolated-r13-privacy-reconciliation' in wrapper
    assert 'RESTORE-sjsg_e2e_r7_isolated-to-verified-migration18-backup' in wrapper
    assert 'R12_CURRENT_MIGRATIONS' in provisioner
    assert 'migration-18 ledger is invalid' in provisioner
    assert 'R13 fixture schema prerequisites are missing' in provisioner
    assert 'PASS (read-only)' in provisioner
    assert '$r13RetainedWrapper' in runner and 'migration 21' in runner


@pytest.mark.database_guard_contract
def test_r13_fixture_verification_is_bound_to_migration_21_after_current_schema_additions() -> None:
    """The retained verifier must not inherit the migration-22 default."""
    provisioner = _text("scripts/provision_retained_e2e_r13.py")
    assert "verify(expected_migrations=R13_CURRENT_MIGRATIONS)" in provisioner
    assert "verify()" not in provisioner


def test_r13_browser_spec_is_registered_without_running_under_historical_profiles() -> None:
    runner = _text("scripts/run-e2e.ps1")
    spec = _text("frontend/e2e/specs/r13-privacy-reconciliation.spec.ts")
    assert 'r13-privacy-reconciliation.spec.ts' in runner
    assert 'Fixture -ne "R13"' in runner and '--grep-invert' in runner
    assert '"--grep-invert", "@e1|@e2"' in runner
    assert '@r13' in spec


def test_r123_pytest_runner_uses_ephemeral_webhook_key_and_restores_environment() -> None:
    runner = _text("scripts/run-e2e.ps1")
    assert "Set-EphemeralR12WebhookConfiguration" in runner
    assert "RandomNumberGenerator]::Create()" in runner
    assert 'Set-TemporaryEnvironment "PAYMENT_WEBHOOK_OFFLINE_ENABLED" "1"' in runner
    assert 'Set-TemporaryEnvironment "PAYMENT_WEBHOOK_SIGNING_KEY_ID" "r12-offline-v1"' in runner
    assert "Remove-Item Env:PAYMENT_WEBHOOK_SIGNING_KEY" in runner or "Restore-Environment" in runner
    assert "SJSG_R12_WEBHOOK_SIGNING_KEY" not in runner


def test_legacy_fixture_verifier_accepts_only_current_evidence_and_names_failed_invariants() -> None:
    from scripts.provision_isolated_e2e import (
        CURRENT_MIGRATIONS,
        E2E_DATABASE,
        _verification_failures,
    )

    counts = (3, 1, 1, 1, 2, 1, 1, 1, 1, 1, 1, 2)
    assert _verification_failures((E2E_DATABASE, "sjsg_test", "on"), CURRENT_MIGRATIONS, counts) == ()
    failures = _verification_failures(
        ("wrong", "sjsg_test", "on"),
        CURRENT_MIGRATIONS[:-1],
        (0,) * len(counts),
    )
    assert failures == (
        "identity",
        "migration_ledger",
        "candidate_fixture_counts",
        "verified_organization_owner",
        "publication_fixture_counts",
    )
    assert _verification_failures(
        (E2E_DATABASE, "sjsg_test", "on"),
        CURRENT_MIGRATIONS,
        counts[:-1],
    ) == ("fixture_count_shape",)


def test_r11_manifest_behavior_rejects_wrong_database_and_migration(tmp_path, monkeypatch) -> None:
    from scripts import provision_retained_e2e_r11 as r11

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        '{"profile":"R11","database":"sjsg_test_db","source_ledger":[]}',
        encoding="utf-8",
    )
    monkeypatch.setenv("SJSG_E2E_BACKUP_MANIFEST", str(manifest_path))
    with pytest.raises(r11.ProvisioningError):
        r11._verify_manifest(require_independent_verification=False)

    manifest_path.write_text(
        '{"profile":"R11","database":"sjsg_e2e_r7_isolated","source_ledger":["wrong"]}',
        encoding="utf-8",
    )
    with pytest.raises(r11.ProvisioningError):
        r11._verify_manifest(require_independent_verification=False)


def test_r11_upgrade_requires_exact_approval_without_touching_database(monkeypatch) -> None:
    from scripts import provision_retained_e2e_r11 as r11

    monkeypatch.setattr(r11, "_assert_safe_process", lambda: None)
    monkeypatch.delenv("SJSG_E2E_RETAINED_UPGRADE_APPROVAL", raising=False)
    with pytest.raises(r11.ProvisioningError):
        r11.upgrade_retained()
