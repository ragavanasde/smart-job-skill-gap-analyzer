from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

from fastapi import HTTPException
import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError
from starlette.requests import Request

from app.db.database import SessionLocal, engine
from app.db.migrations.runner import upgrade_all
from app.models.company import Company
from app.models.identity import EmailIdentity, MfaFactor
from app.models.organization import (
    Organization,
    OrganizationAuditEvent,
    OrganizationLegalIdentifier,
    OrganizationMembership,
    OrganizationVerificationEvent,
)
from app.models.user import Role, User
from app.services.authentication_session_service import issue_session
from app.services.organization_authorization_service import (
    authorize_organization,
    require_recent_totp_platform_admin,
)
from app.services.organization_lifecycle_service import (
    recruitment_capability_eligible,
    request_lifecycle_change,
    review_verification,
    submit_verification,
    transition_lifecycle,
)
from app.services.organization_service import create_organization
from app.services.organization_verification_provider import (
    ProviderAssessmentUnavailable,
    ProviderDecision,
    ProviderVerificationRequest,
    ProviderVerificationResult,
    assess_with_offline_provider,
)
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH


PREFIX = "r93-lifecycle-"


def _cleanup() -> None:
    if "organizations" not in set(inspect(engine).get_table_names()):
        return
    with engine.begin() as connection:
        organization_ids = list(
            connection.execute(
                text("SELECT id FROM organizations WHERE legal_name LIKE :prefix"),
                {"prefix": f"{PREFIX}%"},
            ).scalars()
        )
        protected = (
            "organization_verification_events",
            "organization_audit_events",
            "organization_invitations",
            "organization_legal_identifiers",
            "organization_memberships",
            "organizations",
        )
        if organization_ids:
            for table_name in protected:
                connection.execute(text(f"ALTER TABLE {table_name} DISABLE TRIGGER USER"))
            for table_name in protected[:-1]:
                connection.execute(
                    text(f"DELETE FROM {table_name} WHERE organization_id = ANY(:ids)"),
                    {"ids": organization_ids},
                )
            connection.execute(
                text("DELETE FROM organizations WHERE id = ANY(:ids)"),
                {"ids": organization_ids},
            )
            for table_name in reversed(protected):
                connection.execute(text(f"ALTER TABLE {table_name} ENABLE TRIGGER USER"))
        connection.execute(
            text("DELETE FROM companies WHERE greenhouse_token LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )
        from tests.session_helpers import remove_default_r13_subject_states_by_email

        remove_default_r13_subject_states_by_email(connection, f"{PREFIX}%")
        connection.execute(
            text("DELETE FROM users WHERE email LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )


@pytest.fixture(autouse=True)
def clean_r93_rows():
    upgrade_all(engine)
    _cleanup()
    yield
    _cleanup()


def _user(db, suffix: str, *, role: Role = Role.USER) -> User:
    now = datetime.now(UTC)
    email = f"{PREFIX}{suffix}-{uuid4().hex}@example.test"
    user = User(
        full_name="R9.3 Synthetic",
        email=email,
        password_hash=SYNTHETIC_PASSWORD_HASH,
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    db.add(
        EmailIdentity(
            user_id=user.id,
            email=email,
            normalized_email=email,
            is_primary=True,
            verified_at=now,
            created_at=now,
            updated_at=now,
        )
    )
    db.add(
        MfaFactor(
            user_id=user.id,
            factor_type="TOTP",
            protected_secret=b"synthetic-encrypted-secret",
            secret_key_version=1,
            confirmed_at=now,
            created_at=now,
        )
    )
    db.flush()
    return user


def _organization(db, owner: User, suffix: str) -> Organization:
    organization, created = create_organization(
        db,
        actor=owner,
        legal_name=f"{PREFIX}{suffix}",
        display_name=f"R9.3 {suffix}",
        jurisdiction="IN",
        entity_type="PRIVATE_LIMITED",
        identifier_type="CIN",
        identifier_value=f"R93/{suffix.upper()}/{uuid4().hex.upper()}",
        masked_identifier=f"***{suffix}",
        now=datetime.now(UTC),
    )
    assert created
    return organization


def _member(db, organization: Organization, user: User, role: str) -> OrganizationMembership:
    now = datetime.now(UTC)
    row = OrganizationMembership(
        organization_id=organization.id,
        user_id=user.id,
        role=role,
        status="ACTIVE",
        created_by_user_id=organization.created_by_user_id,
        joined_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    return row


def _request(issued) -> Request:
    cookie = f"sjsg_refresh={issued.refresh_token}; sjsg_csrf={issued.csrf_token}"
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/platform/organizations/review",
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


def _submit(db, owner: User, organization: Organization, now: datetime) -> None:
    submit_verification(
        db,
        actor=owner,
        organization_public_id=organization.public_id,
        expected_status=organization.verification_status,
        reason_code="MANUAL_REVIEW_REQUESTED",
        now=now,
    )


def test_onboarding_submission_is_bounded_audited_and_keeps_authority_separate():
    now = datetime(2030, 1, 1, 8, 0, tzinfo=UTC)
    with SessionLocal() as db:
        owner = _user(db, "owner")
        organization = _organization(db, owner, "onboarding")
        membership = db.query(OrganizationMembership).filter_by(
            organization_id=organization.id, user_id=owner.id
        ).one()
        identifier = db.query(OrganizationLegalIdentifier).filter_by(
            organization_id=organization.id, is_primary=True
        ).one()
        identifier_value = identifier.normalized_value

        _submit(db, owner, organization, now)
        db.commit()
        assert organization.lifecycle_status == "DRAFT"
        assert organization.verification_status == "PENDING"
        assert membership.role == "OWNER" and membership.status == "ACTIVE"
        assert identifier.normalized_value == identifier_value
        event = db.query(OrganizationVerificationEvent).filter_by(
            organization_id=organization.id
        ).one()
        assert (event.event_type, event.source_type, event.from_status, event.to_status) == (
            "SUBMITTED",
            "MANUAL",
            "UNVERIFIED",
            "PENDING",
        )


@pytest.mark.parametrize("role", ["RECRUITER", "VIEWER"])
def test_low_privilege_members_cannot_submit_verification_or_request_lifecycle(role: str):
    with SessionLocal() as db:
        owner = _user(db, "owner")
        member = _user(db, role.lower())
        organization = _organization(db, owner, f"denied-{role.lower()}")
        _member(db, organization, member, role)
        db.commit()
        with pytest.raises(HTTPException) as verification_denied:
            submit_verification(
                db,
                actor=member,
                organization_public_id=organization.public_id,
                expected_status="UNVERIFIED",
            )
        assert verification_denied.value.status_code == 404
        db.rollback()
        with pytest.raises(HTTPException) as lifecycle_denied:
            request_lifecycle_change(
                db,
                actor=member,
                organization_public_id=organization.public_id,
                requested_status="SUSPENDED",
                reason_code="OWNER_REQUEST",
            )
        assert lifecycle_denied.value.status_code == 404


def test_platform_admin_review_is_separate_from_tenant_membership():
    now = datetime(2030, 1, 1, 9, 0, tzinfo=UTC)
    with SessionLocal() as db:
        owner = _user(db, "owner")
        reviewer = _user(db, "reviewer", role=Role.ADMIN)
        organization = _organization(db, owner, "manual-review")
        _submit(db, owner, organization, now)
        db.commit()

        review_verification(
            db,
            actor=reviewer,
            organization_public_id=organization.public_id,
            action="APPROVED",
            expected_status="PENDING",
            reason_code="LEGAL_ID_CONFIRMED",
            now=now + timedelta(minutes=1),
        )
        db.commit()
        assert organization.verification_status == "VERIFIED"
        assert db.query(OrganizationMembership).filter_by(
            organization_id=organization.id, user_id=reviewer.id
        ).count() == 0
        with pytest.raises(HTTPException) as no_tenant_authority:
            authorize_organization(
                db,
                user_id=reviewer.id,
                organization_public_id=organization.public_id,
            )
        assert no_tenant_authority.value.status_code == 404


def test_non_admin_and_stale_review_attempts_fail_without_new_evidence():
    with SessionLocal() as db:
        owner = _user(db, "owner")
        outsider = _user(db, "outsider")
        reviewer = _user(db, "reviewer", role=Role.ADMIN)
        organization = _organization(db, owner, "stale-review")
        _submit(db, owner, organization, datetime.now(UTC))
        db.commit()
        baseline = db.query(OrganizationVerificationEvent).filter_by(
            organization_id=organization.id
        ).count()
        with pytest.raises(HTTPException) as non_admin:
            review_verification(
                db,
                actor=outsider,
                organization_public_id=organization.public_id,
                action="APPROVED",
                expected_status="PENDING",
                reason_code="LEGAL_ID_CONFIRMED",
            )
        assert non_admin.value.status_code == 403
        db.rollback()
        with pytest.raises(HTTPException) as stale:
            review_verification(
                db,
                actor=reviewer,
                organization_public_id=organization.public_id,
                action="APPROVED",
                expected_status="UNVERIFIED",
                reason_code="LEGAL_ID_CONFIRMED",
            )
        assert stale.value.status_code == 409
        db.rollback()
        assert db.query(OrganizationVerificationEvent).filter_by(
            organization_id=organization.id
        ).count() == baseline
        with pytest.raises(HTTPException) as lifecycle_non_admin:
            transition_lifecycle(
                db,
                actor=owner,
                organization_public_id=organization.public_id,
                expected_status="DRAFT",
                target_status="ACTIVE",
                reason_code="OWNER_REQUEST",
            )
        assert lifecycle_non_admin.value.status_code == 403


def test_verification_rejection_expiry_revocation_and_resubmission_preserve_history():
    start = datetime(2030, 1, 1, 10, 0, tzinfo=UTC)
    with SessionLocal() as db:
        owner = _user(db, "owner")
        reviewer = _user(db, "reviewer", role=Role.ADMIN)
        organization = _organization(db, owner, "verification-history")
        sequence = [
            ("SUBMITTED", owner, "UNVERIFIED", "PENDING"),
            ("REJECTED", reviewer, "PENDING", "REJECTED"),
            ("SUBMITTED", owner, "REJECTED", "PENDING"),
            ("APPROVED", reviewer, "PENDING", "VERIFIED"),
            ("EXPIRED", reviewer, "VERIFIED", "EXPIRED"),
            ("SUBMITTED", owner, "EXPIRED", "PENDING"),
            ("APPROVED", reviewer, "PENDING", "VERIFIED"),
            ("REVOKED", reviewer, "VERIFIED", "REVOKED"),
        ]
        for index, (action, actor, expected, destination) in enumerate(sequence):
            instant = start + timedelta(minutes=index)
            if action == "SUBMITTED":
                submit_verification(
                    db,
                    actor=actor,
                    organization_public_id=organization.public_id,
                    expected_status=expected,
                    reason_code="MANUAL_REVIEW_REQUESTED",
                    now=instant,
                )
            else:
                review_verification(
                    db,
                    actor=actor,
                    organization_public_id=organization.public_id,
                    action=action,
                    expected_status=expected,
                    reason_code=f"MANUAL_{action}",
                    now=instant,
                )
            assert organization.verification_status == destination
        db.commit()
        history = db.query(OrganizationVerificationEvent).filter_by(
            organization_id=organization.id
        ).order_by(OrganizationVerificationEvent.occurred_at).all()
        assert [item.event_type for item in history] == [item[0] for item in sequence]
        assert [item.occurred_at.replace(tzinfo=UTC) for item in history] == [
            start + timedelta(minutes=index) for index in range(len(sequence))
        ]


def test_lifecycle_suspension_closure_and_reactivation_preserve_all_evidence():
    start = datetime(2030, 1, 1, 11, 0, tzinfo=UTC)
    with SessionLocal() as db:
        owner = _user(db, "owner")
        reviewer = _user(db, "reviewer", role=Role.ADMIN)
        organization = _organization(db, owner, "lifecycle")
        organization.verification_status = "EXPIRED"
        membership_ids = [item.id for item in organization.memberships]
        identifier_ids = [item.id for item in organization.legal_identifiers]
        db.flush()
        transitions = [
            ("DRAFT", "ACTIVE"),
            ("ACTIVE", "SUSPENDED"),
            ("SUSPENDED", "ACTIVE"),
            ("ACTIVE", "CLOSED"),
            ("CLOSED", "ACTIVE"),
        ]
        for index, (expected, target) in enumerate(transitions):
            transition_lifecycle(
                db,
                actor=reviewer,
                organization_public_id=organization.public_id,
                expected_status=expected,
                target_status=target,
                reason_code="MANUAL_LIFECYCLE_REVIEW",
                now=start + timedelta(minutes=index),
            )
        db.commit()
        assert organization.lifecycle_status == "ACTIVE"
        assert organization.verification_status == "EXPIRED"
        assert [item.id for item in organization.memberships] == membership_ids
        assert [item.id for item in organization.legal_identifiers] == identifier_ids
        assert recruitment_capability_eligible(organization) is False
        assert db.query(OrganizationAuditEvent).filter_by(
            organization_id=organization.id,
            event_type="ORGANIZATION_LIFECYCLE_CHANGED",
        ).count() == len(transitions)
        with pytest.raises(HTTPException) as stale:
            transition_lifecycle(
                db,
                actor=reviewer,
                organization_public_id=organization.public_id,
                expected_status="CLOSED",
                target_status="ACTIVE",
                reason_code="STALE_REACTIVATION",
                now=start + timedelta(minutes=10),
            )
        assert stale.value.status_code == 409


def test_owner_lifecycle_request_is_immutable_request_not_self_approval():
    with SessionLocal() as db:
        owner = _user(db, "owner")
        organization = _organization(db, owner, "lifecycle-request")
        db.commit()
        request_lifecycle_change(
            db,
            actor=owner,
            organization_public_id=organization.public_id,
            requested_status="CLOSED",
            reason_code="OWNER_REQUEST",
        )
        db.commit()
        assert organization.lifecycle_status == "DRAFT"
        event = db.query(OrganizationAuditEvent).filter_by(
            organization_id=organization.id,
            event_type="LIFECYCLE_CHANGE_REQUESTED",
        ).one()
        assert event.redacted_metadata["requested"] == "CLOSED"


@pytest.mark.parametrize(
    ("lifecycle", "verification", "eligible"),
    [
        ("ACTIVE", "VERIFIED", True),
        ("DRAFT", "VERIFIED", False),
        ("SUSPENDED", "VERIFIED", False),
        ("CLOSED", "VERIFIED", False),
        ("ACTIVE", "UNVERIFIED", False),
        ("ACTIVE", "REJECTED", False),
        ("ACTIVE", "EXPIRED", False),
        ("ACTIVE", "REVOKED", False),
    ],
)
def test_future_recruitment_capability_is_strict_conjunction(
    lifecycle: str, verification: str, eligible: bool
):
    now = datetime(2026, 12, 17, tzinfo=UTC)
    organization = Organization(
        lifecycle_status=lifecycle,
        verification_status=verification,
        verification_changed_at=now - timedelta(days=30),
    )
    assert recruitment_capability_eligible(organization, now=now) is eligible


def test_provider_success_failure_malformed_and_live_adapters_never_mutate_state():
    class Fake:
        provider_name = "synthetic"
        is_offline_fake = True

        def verify(self, _request):
            return ProviderVerificationResult(
                decision=ProviderDecision.CONFIRMED,
                reason_code="SYNTHETIC_CONFIRMED",
            )

    class Failure(Fake):
        def verify(self, _request):
            raise RuntimeError("secret provider detail")

    class Malformed(Fake):
        def verify(self, _request):
            return {"decision": "CONFIRMED"}

    class Live(Fake):
        is_offline_fake = False

    with SessionLocal() as db:
        owner = _user(db, "owner")
        organization = _organization(db, owner, "provider")
        db.commit()
        identifier = db.query(OrganizationLegalIdentifier).filter_by(
            organization_id=organization.id, is_primary=True
        ).one()
        request = ProviderVerificationRequest(
            jurisdiction=identifier.jurisdiction,
            identifier_type=identifier.identifier_type,
            normalized_identifier=identifier.normalized_value,
        )
        assert identifier.normalized_value not in repr(request)
        result = assess_with_offline_provider(Fake(), request)
        assert result.decision == ProviderDecision.CONFIRMED
        for provider in (Failure(), Malformed(), Live()):
            with pytest.raises(ProviderAssessmentUnavailable) as blocked:
                assess_with_offline_provider(provider, request)
            assert "secret provider detail" not in str(blocked.value)
        db.refresh(organization)
        assert organization.verification_status == "UNVERIFIED"
        assert organization.lifecycle_status == "DRAFT"
        assert db.query(OrganizationVerificationEvent).filter_by(
            organization_id=organization.id
        ).count() == 0
        assert db.query(OrganizationLegalIdentifier).filter_by(
            organization_id=organization.id
        ).count() == 1
        assert db.query(OrganizationMembership).filter_by(
            organization_id=organization.id
        ).count() == 1


def test_catalog_company_state_never_confers_legal_verification_or_authority():
    with SessionLocal() as db:
        owner = _user(db, "owner")
        reviewer = _user(db, "reviewer", role=Role.ADMIN)
        organization = _organization(db, owner, "catalog-separation")
        company = Company(
            name=organization.legal_name,
            greenhouse_token=f"{PREFIX}{uuid4().hex}",
            career_url="https://example.test/careers",
            verification_status="verified",
        )
        db.add(company)
        _submit(db, owner, organization, datetime.now(UTC))
        db.flush()
        review_verification(
            db,
            actor=reviewer,
            organization_public_id=organization.public_id,
            action="REJECTED",
            expected_status="PENDING",
            reason_code="LEGAL_ID_NOT_CONFIRMED",
        )
        db.commit()
        assert organization.verification_status == "REJECTED"
        assert db.query(OrganizationMembership).filter_by(
            organization_id=organization.id, user_id=reviewer.id
        ).count() == 0
        assert company.verification_status == "verified"


def test_platform_review_requires_admin_recent_totp_not_recovery_or_stale_proof():
    with SessionLocal() as db:
        reviewer = _user(db, "reviewer", role=Role.ADMIN)
        now = datetime.now(UTC)
        recovery = issue_session(
            db,
            reviewer,
            now=now,
            assurance_level="MFA",
            mfa_verified_at=now,
            mfa_proof_type="RECOVERY_CODE",
        )
        stale_at = now - timedelta(minutes=11)
        stale = issue_session(
            db,
            reviewer,
            now=stale_at,
            assurance_level="MFA",
            mfa_verified_at=stale_at,
            mfa_proof_type="TOTP",
        )
        fresh = issue_session(
            db,
            reviewer,
            now=now,
            assurance_level="MFA",
            mfa_verified_at=now,
            mfa_proof_type="TOTP",
        )
        db.commit()
        for issued in (recovery, stale):
            with pytest.raises(HTTPException) as denied:
                require_recent_totp_platform_admin(_request(issued), reviewer, db)
            assert denied.value.status_code == 403
            db.rollback()
        assert require_recent_totp_platform_admin(_request(fresh), reviewer, db).id == reviewer.id


def test_concurrent_manual_reviews_have_one_winner_and_one_immutable_decision():
    with SessionLocal() as db:
        owner = _user(db, "owner")
        reviewer = _user(db, "reviewer", role=Role.ADMIN)
        organization = _organization(db, owner, "concurrent-review")
        _submit(db, owner, organization, datetime.now(UTC))
        db.commit()
        reviewer_id = reviewer.id
        organization_id = organization.id
        public_id = organization.public_id

    barrier = Barrier(2)

    def attempt(action: str) -> str:
        with SessionLocal() as worker:
            actor = worker.get(User, reviewer_id)
            barrier.wait()
            try:
                review_verification(
                    worker,
                    actor=actor,
                    organization_public_id=public_id,
                    action=action,
                    expected_status="PENDING",
                    reason_code=f"MANUAL_{action}",
                )
                worker.commit()
                return action
            except HTTPException:
                worker.rollback()
                return "DENIED"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ("APPROVED", "REJECTED")))
    assert results.count("DENIED") == 1
    with SessionLocal() as db:
        decisions = db.query(OrganizationVerificationEvent).filter(
            OrganizationVerificationEvent.organization_id == organization_id,
            OrganizationVerificationEvent.event_type.in_(("APPROVED", "REJECTED")),
        ).all()
        assert len(decisions) == 1
        assert db.get(Organization, organization_id).verification_status in {
            "VERIFIED",
            "REJECTED",
        }


def test_verification_and_audit_evidence_remain_database_immutable():
    with SessionLocal() as db:
        owner = _user(db, "owner")
        organization = _organization(db, owner, "immutable")
        _submit(db, owner, organization, datetime.now(UTC))
        db.commit()
        event = db.query(OrganizationVerificationEvent).filter_by(
            organization_id=organization.id
        ).one()
        event.reason_code = "TAMPERED"
        with pytest.raises(DBAPIError, match="immutable"):
            db.commit()
        db.rollback()
        audit = db.query(OrganizationAuditEvent).filter_by(
            organization_id=organization.id,
            event_type="VERIFICATION_SUBMITTED",
        ).one()
        audit.outcome = "FAILURE"
        with pytest.raises(DBAPIError, match="immutable"):
            db.commit()
