from __future__ import annotations

from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from hashlib import md5, sha256
import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException, Request
from sqlalchemy import inspect, text

from app.db.database import SessionLocal, engine
from app.db.migrations import MIGRATION_OWNED_TABLES
from app.db.migrations.runner import MIGRATIONS, downgrade_latest, upgrade_all
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions import (
    v20261217_03_employer_candidate_submissions as submission_migration,
    v20261218_01_employer_recruitment_workspace as migration,
    v20261219_01_learning_catalog_credentials as catalog_credentials_migration,
)
from app.models.employer_job import (
    EmployerJobSubmission,
    EmployerRecruitmentAccessEvent,
    EmployerRecruitmentCase,
    EmployerRecruitmentEvent,
)
from app.models.identity import MfaFactor
from app.models.organization import OrganizationMembership
from app.services.authentication_session_service import issue_session
from app.services.employer_job_submission_service import withdraw_candidate_submission
from app.services.employer_recruitment_service import (
    MAX_APPLICANT_PAGE_SIZE,
    applicant_detail,
    authorize_resume_access,
    candidate_recruitment_status,
    list_applicants,
    transition_case,
)
from app.services.organization_authorization_service import (
    OrganizationPermission,
    authorize_organization,
)
from tests.migration_test_helpers import restore_history_through, upgrade_through
from tests.test_employer_candidate_submissions import (
    NOW,
    PREDECESSOR_HASHES,
    _cleanup,
    _setup,
    _submit,
    _user,
)


R104_PREDECESSOR_HASHES = {
    **PREDECESSOR_HASHES,
    "v20261217_03_employer_candidate_submissions.py": (
        "b37725f80c0223397edc415350bd9bba7f67905cca25e9f513e7cd8be587d100"
    ),
}


@pytest.fixture(autouse=True)
def latest_schema():
    upgrade_all(engine)
    _cleanup()
    try:
        yield
    finally:
        _cleanup()
        upgrade_all(engine)


def _request(issued, *, method: str = "POST") -> Request:
    cookie = f"sjsg_refresh={issued.refresh_token}; sjsg_csrf={issued.csrf_token}"
    return Request(
        {
            "type": "http",
            "method": method,
            "path": "/organizations/synthetic/recruitment",
            "headers": [
                (b"authorization", f"Bearer {issued.access_token}".encode()),
                (b"cookie", cookie.encode()),
                (b"x-csrf-token", issued.csrf_token.encode()),
            ],
            "client": ("testclient", 50000),
            "server": ("testserver", 80),
            "scheme": "http",
            "query_string": b"",
        }
    )


def _totp_session(db, actor, *, now=NOW + timedelta(minutes=2)):
    db.add(
        MfaFactor(
            user_id=actor.id,
            factor_type="TOTP",
            protected_secret=b"synthetic-encrypted-secret",
            secret_key_version=1,
            confirmed_at=now,
            created_at=now,
        )
    )
    issued = issue_session(
        db,
        actor,
        now=now,
        assurance_level="MFA",
        mfa_verified_at=now,
        mfa_proof_type="TOTP",
    )
    db.commit()
    return issued


def _submitted(db):
    owner, candidate, outsider, organization, publication, resume = _setup(db)
    result = _submit(db, candidate, publication, resume)
    db.commit()
    return owner, candidate, outsider, organization, publication, resume, result.submission


def test_sixteenth_manifest_schema_ownership_and_predecessor_hashes_are_exact():
    assert len(MIGRATIONS) >= 18
    assert MIGRATIONS[14] is submission_migration
    assert MIGRATIONS[15] is migration
    assert MIGRATIONS[16] is catalog_credentials_migration
    assert set(migration._TABLES) <= MIGRATION_OWNED_TABLES
    assert set(migration._TABLES) <= set(inspect(engine).get_table_names())
    versions = Path(__file__).resolve().parents[1] / "app/db/migrations/versions"
    assert {
        name: sha256((versions / name).read_bytes()).hexdigest()
        for name in R104_PREDECESSOR_HASHES
    } == R104_PREDECESSOR_HASHES


def test_empty_downgrade_roundtrip_and_populated_schema_is_protected():
    from tests.migration_test_helpers import restore_history_through

    restore_history_through(engine, migration.VERSION)
    assert downgrade_latest(engine) == migration.VERSION
    # This assertion is the R10.4 boundary.  ``upgrade_all`` would also apply
    # R11 migration 17 and would make the historical schema assertion depend
    # on credential tables that did not exist at this checkpoint.
    assert upgrade_through(engine, migration.VERSION) == [migration.VERSION]
    with SessionLocal() as db:
        _submitted(db)
    with pytest.raises(MigrationSafetyError, match="recruitment evidence exists"):
        downgrade_latest(engine)


def test_sixteenth_migration_is_transactional_and_concurrent_start_safe(monkeypatch):
    from tests.migration_test_helpers import restore_history_through

    restore_history_through(engine, migration.VERSION)
    assert downgrade_latest(engine) == migration.VERSION
    original_upgrade = migration.upgrade

    def fail_after_ddl(connection):
        original_upgrade(connection)
        raise RuntimeError("synthetic R10.4 migration interruption")

    with monkeypatch.context() as scoped:
        scoped.setattr(migration, "upgrade", fail_after_ddl)
        with pytest.raises(RuntimeError, match="synthetic R10.4 migration interruption"):
            upgrade_through(engine, migration.VERSION)
    assert set(migration._TABLES).isdisjoint(inspect(engine).get_table_names())

    with ThreadPoolExecutor(max_workers=2) as executor:
        # Keep this migration-16 test at its declared historical boundary;
        # the fixture teardown restores the current migration-17 schema.
        outcomes = list(
            executor.map(
                lambda _: upgrade_through(engine, migration.VERSION), range(2)
            )
        )
    assert sum(migration.VERSION in outcome for outcome in outcomes) == 1
    assert upgrade_through(engine, migration.VERSION) == []


def test_existing_submission_backfill_is_deterministic_and_preserves_consent(monkeypatch):
    restore_history_through(engine, submission_migration.VERSION)
    import app.services.employer_recruitment_service as recruitment_service

    monkeypatch.setattr(
        recruitment_service,
        "create_case_for_submission",
        lambda *_args, **_kwargs: None,
    )
    with SessionLocal() as db:
        _, candidate, _, _, publication, resume = _setup(db)
        submission = _submit(db, candidate, publication, resume).submission
        db.commit()
        public_id = submission.public_id
        submission_id = submission.id
        candidate_id = candidate.id
        consented_at = submission.consented_at

    # Backfill is tested by applying only R10.4; the autouse fixture restores
    # migration 17 after the test completes.
    assert upgrade_through(engine, migration.VERSION) == [migration.VERSION]
    with SessionLocal() as db:
        case = db.query(EmployerRecruitmentCase).filter_by(submission_id=submission_id).one()
        event = db.query(EmployerRecruitmentEvent).filter_by(case_id=case.id).one()
        assert case.public_id == UUID(hex=md5(f"r104-case:{public_id}".encode()).hexdigest())
        assert (case.current_stage, case.state_version) == ("SUBMITTED", 1)
        assert event.actor_user_id == candidate_id
        assert event.event_type == "SUBMITTED"
        assert event.occurred_at == consented_at


def test_role_matrix_denies_viewer_and_cross_tenant_authority():
    with SessionLocal() as db:
        owner, _, outsider, organization, _, _, _ = _submitted(db)
        viewer = _user(db, "viewer")
        db.add(
            OrganizationMembership(
                organization_id=organization.id,
                user_id=viewer.id,
                role="VIEWER",
                status="ACTIVE",
                created_by_user_id=owner.id,
                joined_at=NOW,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        db.commit()
        for permission in (
            OrganizationPermission.READ_RECRUITMENT,
            OrganizationPermission.READ_RECRUITMENT_RESUME,
            OrganizationPermission.MANAGE_RECRUITMENT,
        ):
            with pytest.raises(HTTPException) as denied:
                authorize_organization(
                    db,
                    user_id=viewer.id,
                    organization_public_id=organization.public_id,
                    permission=permission,
                )
            assert denied.value.status_code == 404
        with pytest.raises(HTTPException) as cross_tenant:
            authorize_organization(
                db,
                user_id=outsider.id,
                organization_public_id=organization.public_id,
                permission=OrganizationPermission.READ_RECRUITMENT,
            )
        assert cross_tenant.value.status_code == 404


def test_human_stage_graph_idempotency_and_url_evidence_are_safe():
    interview_url = "https://meet.example.test/interview?token=synthetic-sensitive"
    with SessionLocal() as db:
        owner, candidate, _, organization, _, _, submission = _submitted(db)
        issued = _totp_session(db, owner)
        first = transition_case(
            db,
            request=_request(issued),
            actor=owner,
            organization_public_id=organization.public_id,
            submission_public_id=submission.public_id,
            expected_stage="SUBMITTED",
            expected_state_version=1,
            target_stage="UNDER_REVIEW",
            interview_at=None,
            interview_url=None,
            idempotency_key="r104-stage-001",
            now=NOW + timedelta(minutes=3),
        )
        db.commit()
        assert (first.result_stage, first.result_version, first.created) == (
            "UNDER_REVIEW",
            2,
            True,
        )
        interview = transition_case(
            db,
            request=_request(issued),
            actor=owner,
            organization_public_id=organization.public_id,
            submission_public_id=submission.public_id,
            expected_stage="UNDER_REVIEW",
            expected_state_version=2,
            target_stage="INTERVIEW",
            interview_at=NOW + timedelta(days=2),
            interview_url=interview_url,
            idempotency_key="r104-stage-002",
            now=NOW + timedelta(minutes=4),
        )
        db.commit()
        replay = transition_case(
            db,
            request=_request(issued),
            actor=owner,
            organization_public_id=organization.public_id,
            submission_public_id=submission.public_id,
            expected_stage="UNDER_REVIEW",
            expected_state_version=2,
            target_stage="INTERVIEW",
            interview_at=NOW + timedelta(days=2),
            interview_url=interview_url,
            idempotency_key="r104-stage-002",
            now=NOW + timedelta(minutes=5),
        )
        assert replay.created is False
        case = db.query(EmployerRecruitmentCase).one()
        assert case.interview_url == interview_url
        assert case.interview_url_digest == sha256(interview_url.encode()).hexdigest()
        serialized_events = json.dumps(
            [event.__dict__ for event in db.query(EmployerRecruitmentEvent).all()],
            default=str,
        )
        assert interview_url not in serialized_events
        status = candidate_recruitment_status(
            db,
            actor=candidate,
            submission_public_id=submission.public_id,
            now=NOW + timedelta(minutes=5),
        )
        assert status.interview_url == interview_url
        assert status.job_title
        with pytest.raises(HTTPException) as changed:
            transition_case(
                db,
                request=_request(issued),
                actor=owner,
                organization_public_id=organization.public_id,
                submission_public_id=submission.public_id,
                expected_stage="UNDER_REVIEW",
                expected_state_version=2,
                target_stage="INTERVIEW",
                interview_at=NOW + timedelta(days=3),
                interview_url=interview_url,
                idempotency_key="r104-stage-002",
                now=NOW + timedelta(minutes=6),
            )
        assert changed.value.status_code == 409


def test_withdrawal_atomically_revokes_disclosure_and_interview_link():
    with SessionLocal() as db:
        owner, candidate, _, organization, _, _, submission = _submitted(db)
        issued = _totp_session(db, owner)
        transition_case(
            db,
            request=_request(issued),
            actor=owner,
            organization_public_id=organization.public_id,
            submission_public_id=submission.public_id,
            expected_stage="SUBMITTED",
            expected_state_version=1,
            target_stage="SHORTLISTED",
            interview_at=None,
            interview_url=None,
            idempotency_key="r104-withdraw-stage",
            now=NOW + timedelta(minutes=3),
        )
        db.commit()
        withdraw_candidate_submission(
            db,
            actor=candidate,
            submission_public_id=submission.public_id,
            expected_state_version=1,
            idempotency_key="r104-withdraw-001",
            now=NOW + timedelta(minutes=4),
        )
        db.commit()
        case = db.query(EmployerRecruitmentCase).one()
        assert case.frozen_at == NOW + timedelta(minutes=4)
        assert case.interview_url is None
        assert db.query(EmployerRecruitmentEvent).filter_by(
            event_type="DISCLOSURE_REVOKED"
        ).count() == 1
        status = candidate_recruitment_status(
            db, actor=candidate, submission_public_id=submission.public_id
        )
        assert status.submission_state == "WITHDRAWN"
        assert status.interview_url is None
        with pytest.raises(HTTPException) as denied:
            applicant_detail(
                db,
                request=_request(issued, method="GET"),
                actor=owner,
                organization_public_id=organization.public_id,
                submission_public_id=submission.public_id,
                now=NOW + timedelta(minutes=5),
            )
        assert denied.value.status_code == 404


def test_concurrent_exact_transition_has_one_result_and_one_safe_replay():
    with SessionLocal() as db:
        owner, _, _, organization, _, _, submission = _submitted(db)
        issued = _totp_session(db, owner)
        owner_id = owner.id
        organization_public_id = organization.public_id
        submission_public_id = submission.public_id

    def transition():
        with SessionLocal() as db:
            actor = db.get(type(owner), owner_id)
            result = transition_case(
                db,
                request=_request(issued),
                actor=actor,
                organization_public_id=organization_public_id,
                submission_public_id=submission_public_id,
                expected_stage="SUBMITTED",
                expected_state_version=1,
                target_stage="UNDER_REVIEW",
                interview_at=None,
                interview_url=None,
                idempotency_key="r104-concurrent-exact",
                now=NOW + timedelta(minutes=3),
            )
            db.commit()
            return result.created, result.result_stage, result.result_version

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: transition(), range(2)))
    assert sorted(results) == [
        (False, "UNDER_REVIEW", 2),
        (True, "UNDER_REVIEW", 2),
    ]
    with SessionLocal() as db:
        assert db.query(EmployerRecruitmentEvent).filter_by(to_version=2).count() == 1


def test_disclosure_access_is_bounded_allowlisted_and_audited_before_release():
    with SessionLocal() as db:
        owner, _, _, organization, _, _, submission = _submitted(db)
        issued = _totp_session(db, owner)
        # The synthetic operation clock is deliberately independent of wall
        # time.  This keeps the authorization regression deterministic even
        # when a long aggregate runs past the issued session's calendar expiry.
        with pytest.raises(HTTPException) as invalid_page:
            list_applicants(
                db,
                request=_request(issued, method="GET"),
                actor=owner,
                organization_public_id=organization.public_id,
                after_case_id=None,
                page_size=MAX_APPLICANT_PAGE_SIZE + 1,
            )
        assert invalid_page.value.status_code == 422
        page = list_applicants(
            db,
            request=_request(issued, method="GET"),
            actor=owner,
            organization_public_id=organization.public_id,
            after_case_id=None,
            page_size=1,
            now=NOW + timedelta(minutes=3),
        )
        assert len(page.items) == 1
        assert page.items[0].contact_email is None
        assert db.query(EmployerRecruitmentAccessEvent).count() == 1
        detail = applicant_detail(
            db,
            request=_request(issued, method="GET"),
            actor=owner,
            organization_public_id=organization.public_id,
            submission_public_id=submission.public_id,
            now=NOW + timedelta(minutes=4),
        )
        resume = authorize_resume_access(
            db,
            request=_request(issued, method="GET"),
            actor=owner,
            organization_public_id=organization.public_id,
            submission_public_id=submission.public_id,
            now=NOW + timedelta(minutes=5),
        )
        db.commit()
        assert detail.contact_email
        assert resume.content_hash
        events = db.query(EmployerRecruitmentAccessEvent).all()
        assert len(events) == 3
        assert {event.access_kind for event in events} == {
            "LIST_SUMMARY",
            "DETAIL",
            "RESUME",
        }
        serialized = json.dumps([event.__dict__ for event in events], default=str)
        assert detail.contact_email not in serialized
        assert "viewed" not in serialized.casefold()


def test_unsafe_interview_destination_and_automated_stage_jump_fail_closed():
    with SessionLocal() as db:
        owner, _, _, organization, _, _, submission = _submitted(db)
        issued = _totp_session(db, owner)
        for destination in (
            "http://meet.example.test/room",
            "https://127.0.0.1/room",
            "https://meet.internal/room",
            "https://user:secret@meet.example.test/room",
        ):
            with pytest.raises(HTTPException) as unsafe:
                transition_case(
                    db,
                    request=_request(issued),
                    actor=owner,
                    organization_public_id=organization.public_id,
                    submission_public_id=submission.public_id,
                    expected_stage="SUBMITTED",
                    expected_state_version=1,
                    target_stage="INTERVIEW",
                    interview_at=NOW + timedelta(days=2),
                    interview_url=destination,
                    idempotency_key=f"r104-unsafe-{uuid4().hex}",
                    now=NOW + timedelta(minutes=3),
                )
            assert unsafe.value.status_code == 422
        with pytest.raises(Exception, match="invalid employer recruitment stage transition"):
            transition_case(
                db,
                request=_request(issued),
                actor=owner,
                organization_public_id=organization.public_id,
                submission_public_id=submission.public_id,
                expected_stage="SUBMITTED",
                expected_state_version=1,
                target_stage="HIRED",
                interview_at=None,
                interview_url=None,
                idempotency_key="r104-invalid-jump",
                now=NOW + timedelta(minutes=4),
            )


def test_no_automated_ranking_surface_is_introduced():
    root = Path(__file__).resolve().parents[1]
    service = (root / "app/services/employer_recruitment_service.py").read_text(
        encoding="utf-8"
    )
    migration_source = (
        root
        / "app/db/migrations/versions/v20261218_01_employer_recruitment_workspace.py"
    ).read_text(encoding="utf-8")
    assert "premium" not in service.casefold()
    assert "ranking" not in service.casefold()
    assert "score" not in migration_source.casefold()
