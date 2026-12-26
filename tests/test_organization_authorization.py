from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import uuid4

from fastapi import HTTPException
from starlette.requests import Request
import pytest
from sqlalchemy import inspect, text

from app.db.database import SessionLocal, engine
from app.db.migrations.runner import upgrade_all
from app.models.identity import AuthenticationSession, EmailIdentity, MfaFactor
from app.models.organization import (
    Organization,
    OrganizationAuditEvent,
    OrganizationMembership,
    OrganizationRole,
)
from app.models.user import Role, User
from app.services.organization_authorization_service import (
    OrganizationPermission,
    authorize_organization,
    require_recent_totp_organization_user,
    require_totp_tenant_user,
)
from app.services.organization_service import (
    accept_invitation,
    create_organization,
    issue_invitation,
    list_authorized_organizations,
    transfer_ownership,
    update_membership,
)
from app.main import app
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH


PREFIX = "r92-authorization-"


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
        from tests.session_helpers import remove_default_r13_subject_states_by_email

        remove_default_r13_subject_states_by_email(connection, f"{PREFIX}%")
        connection.execute(
            text("DELETE FROM users WHERE email LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )


@pytest.fixture(autouse=True)
def clean_r92_rows():
    upgrade_all(engine)
    _cleanup()
    yield
    _cleanup()


def _user(db, suffix: str, *, platform_role: Role = Role.USER) -> User:
    now = datetime.now(UTC)
    email = f"{PREFIX}{suffix}-{uuid4().hex}@example.test"
    user = User(
        full_name="R9.2 Synthetic",
        email=email,
        password_hash=SYNTHETIC_PASSWORD_HASH,
        role=platform_role,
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


def _create(db, owner: User, suffix: str) -> Organization:
    organization, created = create_organization(
        db,
        actor=owner,
        legal_name=f"{PREFIX}{suffix}",
        display_name=f"R9.2 {suffix}",
        jurisdiction="IN",
        entity_type="PRIVATE_LIMITED",
        identifier_type="CIN",
        identifier_value=f"R92/{suffix.upper()}/{uuid4().hex.upper()}",
        masked_identifier=f"***{suffix}",
        now=datetime.now(UTC),
    )
    assert created
    return organization


def _membership(db, organization: Organization, user: User, role: str) -> OrganizationMembership:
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
            "path": "/organizations",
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


def test_creation_is_atomic_audited_and_exact_retry_is_idempotent():
    with SessionLocal() as db:
        owner = _user(db, "creator")
        identifier = f"R92/CREATE/{uuid4().hex.upper()}"
        arguments = dict(
            actor=owner,
            legal_name=f"{PREFIX}create",
            display_name="R9.2 Create",
            jurisdiction="in",
            entity_type="private_limited",
            identifier_type="cin",
            identifier_value=identifier.lower(),
            masked_identifier="***create",
            now=datetime.now(UTC),
        )
        organization, created = create_organization(db, **arguments)
        db.commit()
        repeated, created_again = create_organization(db, **arguments)
        db.commit()

        assert created is True and created_again is False
        assert repeated.id == organization.id
        owner_rows = db.query(OrganizationMembership).filter_by(
            organization_id=organization.id, role="OWNER", status="ACTIVE"
        ).all()
        assert len(owner_rows) == 1
        assert db.query(OrganizationAuditEvent).filter_by(
            organization_id=organization.id, event_type="ORGANIZATION_CREATED"
        ).count() == 1


def test_employer_authority_requires_totp_session_and_recent_totp_for_writes():
    from datetime import timedelta

    from app.services.authentication_session_service import issue_session

    with SessionLocal() as db:
        actor = _user(db, "assurance")
        now = datetime.now(UTC)
        password = issue_session(db, actor, now=now)
        recovery = issue_session(
            db,
            actor,
            now=now,
            assurance_level="MFA",
            mfa_verified_at=now,
            mfa_proof_type="RECOVERY_CODE",
        )
        stale_at = now - timedelta(minutes=11)
        stale_totp = issue_session(
            db,
            actor,
            now=stale_at,
            assurance_level="MFA",
            mfa_verified_at=stale_at,
            mfa_proof_type="TOTP",
        )
        fresh_totp = issue_session(
            db,
            actor,
            now=now,
            assurance_level="MFA",
            mfa_verified_at=now,
            mfa_proof_type="TOTP",
        )
        db.commit()

        for issued in (password, recovery):
            with pytest.raises(HTTPException) as denied:
                require_totp_tenant_user(_request(issued), actor, db)
            assert denied.value.status_code == 403
            db.rollback()
        with pytest.raises(HTTPException) as stale:
            require_recent_totp_organization_user(_request(stale_totp), actor, db)
        assert stale.value.status_code == 403
        db.rollback()
        assert (
            require_recent_totp_organization_user(_request(fresh_totp), actor, db).id
            == actor.id
        )


def test_creation_rejects_unverified_email_and_missing_totp_without_partial_rows():
    with SessionLocal() as db:
        actor = _user(db, "preconditions")
        identity = db.query(EmailIdentity).filter_by(user_id=actor.id).one()
        identity.verified_at = None
        db.flush()
        arguments = dict(
            actor=actor,
            legal_name=f"{PREFIX}preconditions",
            display_name="R9.2 Preconditions",
            jurisdiction="IN",
            entity_type="PRIVATE_LIMITED",
            identifier_type="CIN",
            identifier_value=f"R92/PRE/{uuid4().hex.upper()}",
            masked_identifier="***pre",
        )
        with pytest.raises(HTTPException) as unverified:
            create_organization(db, **arguments)
        assert unverified.value.status_code == 403
        assert db.query(Organization).filter_by(legal_name=arguments["legal_name"]).count() == 0

        identity.verified_at = datetime.now(UTC)
        db.query(MfaFactor).filter_by(user_id=actor.id).delete()
        db.flush()
        with pytest.raises(HTTPException) as no_totp:
            create_organization(db, **arguments)
        assert no_totp.value.status_code == 403
        assert db.query(Organization).filter_by(legal_name=arguments["legal_name"]).count() == 0


def test_cross_tenant_inactive_and_platform_admin_authority_fail_closed():
    with SessionLocal() as db:
        owner = _user(db, "owner")
        foreign = _user(db, "foreign")
        platform_admin = _user(db, "platform-admin", platform_role=Role.ADMIN)
        organization = _create(db, owner, "tenant-a")
        foreign_organization = _create(db, foreign, "tenant-b")
        db.commit()

        assert authorize_organization(
            db, user_id=owner.id, organization_public_id=organization.public_id
        ).membership.role == "OWNER"
        for user_id, public_id in (
            (owner.id, foreign_organization.public_id),
            (platform_admin.id, organization.public_id),
            (owner.id, uuid4()),
        ):
            with pytest.raises(HTTPException) as denied:
                authorize_organization(
                    db, user_id=user_id, organization_public_id=public_id
                )
            assert denied.value.status_code == 404

        owner_membership = db.query(OrganizationMembership).filter_by(
            organization_id=organization.id, user_id=owner.id
        ).one()
        owner_membership.status = "SUSPENDED"
        owner_membership.suspended_at = datetime.now(UTC)
        db.flush()
        with pytest.raises(HTTPException, match="unavailable"):
            authorize_organization(
                db, user_id=owner.id, organization_public_id=organization.public_id
            )
        db.rollback()

        organization = db.get(Organization, organization.id)
        organization.lifecycle_status = "SUSPENDED"
        organization.lifecycle_changed_at = datetime.now(UTC)
        db.flush()
        with pytest.raises(HTTPException, match="unavailable"):
            authorize_organization(
                db, user_id=owner.id, organization_public_id=organization.public_id
            )


@pytest.mark.parametrize("role", ["RECRUITER", "VIEWER"])
def test_low_privilege_roles_cannot_invite_or_manage_members(role: str):
    with SessionLocal() as db:
        owner = _user(db, "owner")
        member = _user(db, role.lower())
        organization = _create(db, owner, f"permissions-{role.lower()}")
        _membership(db, organization, member, role)
        db.commit()

        for permission in (
            OrganizationPermission.LIST_MEMBERS,
            OrganizationPermission.INVITE_MEMBER,
            OrganizationPermission.MANAGE_MEMBER,
            OrganizationPermission.TRANSFER_OWNERSHIP,
        ):
            with pytest.raises(HTTPException) as denied:
                authorize_organization(
                    db,
                    user_id=member.id,
                    organization_public_id=organization.public_id,
                    permission=permission,
                )
            assert denied.value.status_code == 404


def test_admin_cannot_grant_admin_or_owner_authority():
    with SessionLocal() as db:
        owner = _user(db, "owner")
        admin = _user(db, "admin")
        viewer = _user(db, "viewer")
        organization = _create(db, owner, "admin-boundary")
        _membership(db, organization, admin, "ADMIN")
        target = _membership(db, organization, viewer, "VIEWER")
        db.commit()

        for requested_role in ("ADMIN", "OWNER"):
            with pytest.raises(HTTPException):
                update_membership(
                    db,
                    actor=admin,
                    organization_public_id=organization.public_id,
                    membership_id=target.id,
                    role=requested_role,
                    membership_status="ACTIVE",
                )
            db.rollback()
        assert db.get(OrganizationMembership, target.id).role == "VIEWER"


def test_invitation_is_digest_only_email_bound_single_use_and_audited():
    with SessionLocal() as db:
        owner = _user(db, "owner")
        invited = _user(db, "invited")
        wrong = _user(db, "wrong")
        organization = _create(db, owner, "invitation")
        db.commit()
        issued = issue_invitation(
            db,
            actor=owner,
            organization_public_id=organization.public_id,
            email=invited.email.upper(),
            role="RECRUITER",
        )
        db.commit()

        assert issued.raw_token not in repr(issued)
        assert issued.invitation.token_digest != issued.raw_token
        assert len(issued.invitation.token_digest) == 64
        with pytest.raises(HTTPException) as wrong_account:
            accept_invitation(db, actor=wrong, raw_token=issued.raw_token)
        assert wrong_account.value.status_code == 404
        db.rollback()

        membership = accept_invitation(db, actor=invited, raw_token=issued.raw_token)
        db.commit()
        assert membership.role == "RECRUITER"
        with pytest.raises(HTTPException) as replay:
            accept_invitation(db, actor=invited, raw_token=issued.raw_token)
        assert replay.value.status_code == 404
        assert db.query(OrganizationAuditEvent).filter_by(
            organization_id=organization.id, event_type="MEMBERSHIP_ACCEPTED"
        ).count() == 1


def test_invitation_tokens_and_legal_identifiers_are_not_response_schema_fields():
    schema = app.openapi()
    invitation_schema = schema["components"]["schemas"]["OrganizationInvitationIssued"]
    organization_schema = schema["components"]["schemas"]["OrganizationSummary"]
    assert "invitation_token" not in invitation_schema.get("properties", {})
    assert "identifier_value" not in organization_schema.get("properties", {})


def test_concurrent_invitation_acceptance_has_one_winner():
    with SessionLocal() as db:
        owner = _user(db, "owner")
        invited = _user(db, "concurrent-invited")
        organization = _create(db, owner, "concurrent-acceptance")
        db.commit()
        issued = issue_invitation(
            db,
            actor=owner,
            organization_public_id=organization.public_id,
            email=invited.email,
            role="VIEWER",
        )
        invited_id = invited.id
        organization_id = organization.id
        raw_token = issued.raw_token
        db.commit()

    barrier = Barrier(2)

    def attempt() -> str:
        with SessionLocal() as worker:
            actor = worker.get(User, invited_id)
            barrier.wait()
            try:
                accept_invitation(worker, actor=actor, raw_token=raw_token)
                worker.commit()
                return "accepted"
            except HTTPException:
                worker.rollback()
                return "denied"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: attempt(), range(2)))
    assert sorted(results) == ["accepted", "denied"]
    with SessionLocal() as db:
        assert db.query(OrganizationMembership).filter_by(
            organization_id=organization_id,
            user_id=invited_id,
            status="ACTIVE",
        ).count() == 1


def test_membership_change_revokes_stale_authority_and_appends_atomic_audit():
    from app.services.authentication_session_service import issue_session

    with SessionLocal() as db:
        owner = _user(db, "owner")
        member = _user(db, "member")
        organization = _create(db, owner, "membership-change")
        target = _membership(db, organization, member, "RECRUITER")
        issued = issue_session(db, member)
        prior_version = member.security_version
        db.commit()

        changed = update_membership(
            db,
            actor=owner,
            organization_public_id=organization.public_id,
            membership_id=target.id,
            role="VIEWER",
            membership_status="SUSPENDED",
        )
        db.commit()
        db.refresh(member)
        assert changed.status == "SUSPENDED"
        assert member.security_version == prior_version + 1
        session = db.get(AuthenticationSession, issued.session_id)
        assert session.revoked_at is not None
        assert db.query(OrganizationAuditEvent).filter_by(
            organization_id=organization.id, event_type="MEMBERSHIP_CHANGED"
        ).count() == 1


def test_authorized_lists_never_include_foreign_or_inactive_tenants():
    with SessionLocal() as db:
        owner = _user(db, "owner")
        foreign = _user(db, "foreign")
        visible = _create(db, owner, "visible")
        hidden = _create(db, foreign, "hidden")
        _membership(db, hidden, owner, "VIEWER")
        hidden.lifecycle_status = "CLOSED"
        hidden.lifecycle_changed_at = datetime.now(UTC)
        db.commit()

        rows = list_authorized_organizations(db, user_id=owner.id)
        assert [row.organization.id for row in rows] == [visible.id]


def test_concurrent_ownership_transfers_have_one_winner_and_keep_one_owner():
    with SessionLocal() as db:
        owner = _user(db, "owner")
        first = _user(db, "first")
        second = _user(db, "second")
        organization = _create(db, owner, "concurrent-transfer")
        first_membership = _membership(db, organization, first, "ADMIN")
        second_membership = _membership(db, organization, second, "ADMIN")
        db.commit()
        owner_id = owner.id
        public_id = organization.public_id
        target_ids = (first_membership.id, second_membership.id)

    barrier = Barrier(2)

    def attempt(target_id: int) -> str:
        with SessionLocal() as worker:
            actor = worker.get(User, owner_id)
            barrier.wait()
            try:
                transfer_ownership(
                    worker,
                    actor=actor,
                    organization_public_id=public_id,
                    target_membership_id=target_id,
                )
                worker.commit()
                return "transferred"
            except HTTPException:
                worker.rollback()
                return "denied"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, target_ids))
    assert sorted(results) == ["denied", "transferred"]
    with SessionLocal() as db:
        active_owners = db.query(OrganizationMembership).filter_by(
            organization_id=db.query(Organization.id).filter_by(public_id=public_id).scalar(),
            role=OrganizationRole.OWNER.value,
            status="ACTIVE",
        ).all()
        assert len(active_owners) == 1
