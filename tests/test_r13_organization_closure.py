"""R13.3 organization-closure contracts and disposable PostgreSQL regressions."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest
from uuid import uuid4

from app.db.database import engine
from app.schemas.organization import OrganizationClosureRequest
from app.services.organization_closure_service import (
    membership_version,
    organization_version,
)
from tests.migration_test_helpers import reset_latest_disposable_schema


_DATABASE_TESTS = frozenset({
    "test_r133_postgres_owner_closure_revokes_publication_and_disclosure",
    "test_r133_postgres_stale_owner_token_and_replay_are_fail_closed",
    "test_r133_postgres_non_owner_and_closed_tenant_are_denied",
    "test_r133_postgres_concurrent_owner_closure_is_idempotent",
})


@pytest.fixture(autouse=True)
def _restore_latest_schema_after_database_test(request):
    yield
    if request.node.name in _DATABASE_TESTS:
        reset_latest_disposable_schema(engine)


def test_r133_routes_and_payload_require_owner_bound_opaque_versions():
    from app.api.organization_api import router

    paths = {(route.path, method) for route in router.routes for method in route.methods}
    assert ("/organizations/{organization_id}/closure", "GET") in paths
    assert ("/organizations/{organization_id}/closure-requests", "POST") in paths
    with pytest.raises(ValueError):
        OrganizationClosureRequest(
            idempotency_key="r133-closure-001",
            expected_organization_version="short",
            expected_membership_version="short",
            reason_code="OWNER_REQUESTED_CLOSURE",
        )


def test_r133_version_tokens_change_for_server_state_changes():
    now = datetime(2026, 12, 23, tzinfo=UTC)

    class Organization:
        id = 4
        lifecycle_status = "ACTIVE"
        verification_status = "VERIFIED"
        updated_at = now

    class Membership:
        organization_id = 4
        id = 8
        user_id = 10
        role = "OWNER"
        status = "ACTIVE"
        updated_at = now

    organization = Organization()
    membership = Membership()
    original_org = organization_version(organization)
    original_membership = membership_version(membership)
    organization.lifecycle_status = "CLOSED"
    organization.updated_at = now + timedelta(microseconds=1)
    membership.status = "SUSPENDED"
    membership.updated_at = now + timedelta(microseconds=1)
    assert organization_version(organization) != original_org
    assert membership_version(membership) != original_membership


def test_r133_closure_does_not_store_sensitive_fields_in_command_payload():
    payload = OrganizationClosureRequest(
        idempotency_key="r133-closure-002",
        expected_organization_version="a" * 64,
        expected_membership_version="b" * 64,
        reason_code="OWNER_REQUESTED_CLOSURE",
    )
    assert not hasattr(payload, "email")
    assert not hasattr(payload, "payment_instrument")


def test_r133_postgres_owner_closure_revokes_publication_and_disclosure():
    """Owner runtime command executes this against the guarded disposable schema."""
    from sqlalchemy import text
    from fastapi import HTTPException
    from app.models.organization import Organization, OrganizationMembership
    from app.models.r13 import R13PrivacyRequest, R13PrivacyRequestEvent, R13TaskIntent
    from app.models.employer_job import EmployerJobSubmissionDisclosure
    from app.models.subscription import Subscription
    from app.services.durable_task_service import claim_task
    from app.services.organization_closure_service import process_closure_task, request_closure
    from app.services.employer_job_submission_service import authorize_internal_disclosure
    from app.services.payment_webhook_service import _organization_access_restriction
    from tests.disposable_db_guard import open_disposable_session
    from tests.test_employer_candidate_submissions import _setup, _submit

    now = datetime.now(UTC).replace(microsecond=0)
    with open_disposable_session() as db:
        owner, candidate, _outsider, organization, publication, resume = _setup(db)
        submission = _submit(db, candidate, publication, resume, key="r133-submit-001").submission
        db.commit()
        plan = db.execute(text(
            "SELECT id, version, amount_minor FROM subscription_plans WHERE audience = 'EMPLOYER' AND tier = 'PREMIUM' "
            "ORDER BY version DESC, id LIMIT 1"
        )).one()
        db.execute(text(
            "INSERT INTO subscriptions (public_id,audience,organization_id,plan_id,plan_version,currency,"
            "amount_minor,interval,status,period_start,period_end,cancel_at_period_end,state_version,created_at,updated_at) "
            "VALUES (:public_id,'EMPLOYER',:organization_id,:plan_id,:plan_version,'INR',:amount,'MONTH','ACTIVE',"
            ":start,:end,false,1,:start,:start)"
        ), {
            "public_id": uuid4(),
            "organization_id": organization.id,
            "plan_id": plan.id,
            "plan_version": plan.version,
            "amount": plan.amount_minor,
            "start": now - timedelta(days=1),
            "end": now + timedelta(days=29),
        })
        db.commit()
        organization_id = organization.id
        organization = db.query(Organization).filter(Organization.id == organization_id).one()
        membership = db.query(OrganizationMembership).filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == owner.id,
            OrganizationMembership.role == "OWNER",
            OrganizationMembership.status == "ACTIVE",
        ).one()
        payload = OrganizationClosureRequest(
            idempotency_key="r133-closure-db-001",
            expected_organization_version=organization_version(organization),
            expected_membership_version=membership_version(membership),
            reason_code="OWNER_REQUESTED_CLOSURE",
        )
        result, created = request_closure(
            db,
            user_id=owner.id,
            organization_public_id=organization.public_id,
            payload=payload,
            now=now + timedelta(seconds=1),
        )
        assert created is True
        assert result["financial_reconciliation_required"] is True
        db.commit()
        assert organization.lifecycle_status == "CLOSED"
        db.refresh(publication)
        assert publication.lifecycle_status == "ELIGIBILITY_WITHHELD"
        subscription = db.query(Subscription).filter(Subscription.organization_id == organization_id).one()
        assert _organization_access_restriction(db, subscription) == "ORGANIZATION_CLOSED"
        assert db.query(EmployerJobSubmissionDisclosure).filter(
            EmployerJobSubmissionDisclosure.submission_id == submission.id
        ).count() == 0
        with pytest.raises(HTTPException, match="Organization is unavailable"):
            authorize_internal_disclosure(
                db,
                actor=owner,
                organization_public_id=organization.public_id,
                submission_public_id=submission.public_id,
                now=now + timedelta(seconds=2),
            )
        request = db.query(R13PrivacyRequest).filter(R13PrivacyRequest.public_id == result["public_id"]).one()
        assert request.result_task_id is not None
        assert request.requested_by_user_id == owner.id
        initial_event = db.query(R13PrivacyRequestEvent).filter(
            R13PrivacyRequestEvent.request_id == request.id,
            R13PrivacyRequestEvent.to_version == 1,
        ).one()
        assert initial_event.actor_user_id == owner.id
        task = db.get(R13TaskIntent, request.result_task_id)
        assert task is not None and task.organization_id == organization_id
        claimed = claim_task(db, owner="r133-closure-worker", now=now + timedelta(seconds=2))
        assert claimed is not None and claimed.id == task.id
        db.commit()
        from app.services.durable_task_service import recover_expired_leases
        assert recover_expired_leases(db, now=now + timedelta(seconds=70)) == 1
        db.commit()
        recovered = claim_task(db, owner="r133-closure-recovery", now=now + timedelta(seconds=71))
        assert recovered is not None and recovered.id == task.id
        db.commit()
        completed = process_closure_task(
            db,
            task_id=task.id,
            owner="r133-closure-recovery",
            generation=recovered.lease_generation,
            now=now + timedelta(seconds=72),
        )
        assert completed["state"] == "COMPLETED"
        db.commit()
        db.refresh(request)
        assert request.state == "COMPLETED" and request.receipt_digest
        replay, replay_created = request_closure(
            db,
            user_id=owner.id,
            organization_public_id=organization.public_id,
            payload=payload,
            now=now + timedelta(seconds=2),
        )
        assert replay_created is False and replay["public_id"] == result["public_id"]
        db.rollback()


def test_r133_postgres_non_owner_and_closed_tenant_are_denied():
    """Closure is tenant-scoped and non-owners cannot initiate it."""
    from sqlalchemy import text
    from fastapi import HTTPException
    from app.models.organization import Organization, OrganizationMembership
    from app.models.subscription import Subscription
    from app.services.organization_closure_service import request_closure
    from app.services.payment_webhook_service import _organization_access_restriction
    from tests.disposable_db_guard import open_disposable_session
    from tests.test_r13_privacy_export import _insert_user

    now = datetime.now(UTC).replace(microsecond=0)
    with open_disposable_session() as db:
        owner_id = _insert_user(db, "closure-owner", now)
        outsider_id = _insert_user(db, "closure-outsider", now)
        admin_id = _insert_user(db, "closure-admin", now)
        organization_id = int(db.execute(text(
            "INSERT INTO organizations (public_id,legal_name,display_name,jurisdiction,entity_type,"
            "lifecycle_status,verification_status,created_by_user_id,lifecycle_changed_at,"
            "verification_changed_at,created_at,updated_at) VALUES "
            "(:public_id,'R13 Isolation Org','R13 Isolation Org','IN','PRIVATE_LIMITED','ACTIVE',"
            "'VERIFIED',:owner,:now,:now,:now,:now) RETURNING id"
        ), {"public_id": uuid4(), "owner": owner_id, "now": now}).scalar_one())
        db.execute(text(
            "INSERT INTO organization_memberships (organization_id,user_id,role,status,created_by_user_id,"
            "joined_at,created_at,updated_at) VALUES (:organization_id,:user_id,'OWNER','ACTIVE',:user_id,:now,:now,:now)"
        ), {"organization_id": organization_id, "user_id": owner_id, "now": now})
        db.execute(text(
            "INSERT INTO organization_memberships (organization_id,user_id,role,status,created_by_user_id,"
            "joined_at,created_at,updated_at) VALUES (:organization_id,:user_id,'ADMIN','ACTIVE',:owner,:now,:now,:now)"
        ), {"organization_id": organization_id, "user_id": admin_id, "owner": owner_id, "now": now})
        db.commit()
        organization = db.query(Organization).filter(Organization.id == organization_id).one()
        memberships = db.query(OrganizationMembership).filter(
            OrganizationMembership.organization_id == organization_id,
        ).all()
        assert {(row.user_id, row.role, row.status) for row in memberships} == {
            (owner_id, "OWNER", "ACTIVE"),
            (admin_id, "ADMIN", "ACTIVE"),
        }
        membership = db.query(OrganizationMembership).filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == owner_id,
            OrganizationMembership.role == "OWNER",
            OrganizationMembership.status == "ACTIVE",
        ).one()
        payload = OrganizationClosureRequest(
            idempotency_key="r133-isolation-001",
            expected_organization_version=organization_version(organization),
            expected_membership_version=membership_version(membership),
            reason_code="OWNER_REQUESTED_CLOSURE",
        )
        with pytest.raises(HTTPException, match="Organization is unavailable"):
            request_closure(
                db,
                user_id=outsider_id,
                organization_public_id=organization.public_id,
                payload=payload,
                now=now + timedelta(seconds=1),
            )
        with pytest.raises(HTTPException, match="Organization is unavailable"):
            request_closure(
                db,
                user_id=admin_id,
                organization_public_id=organization.public_id,
                payload=payload,
                now=now + timedelta(seconds=1),
            )
        second_public_id = uuid4()
        second_organization_id = int(db.execute(text(
            "INSERT INTO organizations (public_id,legal_name,display_name,jurisdiction,entity_type,"
            "lifecycle_status,verification_status,created_by_user_id,lifecycle_changed_at,"
            "verification_changed_at,created_at,updated_at) VALUES "
            "(:public_id,'R13 Second Org','R13 Second Org','IN','PRIVATE_LIMITED','ACTIVE',"
            "'VERIFIED',:owner,:now,:now,:now,:now) RETURNING id"
        ), {"public_id": second_public_id, "owner": owner_id, "now": now}).scalar_one())
        db.execute(text(
            "INSERT INTO organization_memberships (organization_id,user_id,role,status,created_by_user_id,"
            "joined_at,created_at,updated_at) VALUES (:organization_id,:user_id,'OWNER','ACTIVE',:user_id,:now,:now,:now)"
        ), {"organization_id": second_organization_id, "user_id": owner_id, "now": now})
        db.commit()
        with pytest.raises(HTTPException, match="Organization version is stale"):
            request_closure(
                db,
                user_id=owner_id,
                organization_public_id=second_public_id,
                payload=payload,
                now=now + timedelta(seconds=1),
            )
        result, _ = request_closure(
            db,
            user_id=owner_id,
            organization_public_id=organization.public_id,
            payload=payload,
            now=now + timedelta(seconds=2),
        )
        db.commit()
        subscription = db.query(Subscription).filter(Subscription.organization_id == organization_id).one_or_none()
        if subscription is not None:
            assert subscription.status == "ACTIVE"
            assert _organization_access_restriction(db, subscription) == "ORGANIZATION_CLOSED"
        assert result["financial_reconciliation_required"] is False
        db.rollback()


def test_r133_postgres_concurrent_owner_closure_is_idempotent():
    """Concurrent same-owner commands produce one immutable request/task pair."""
    from sqlalchemy import text
    from app.models.organization import Organization, OrganizationMembership
    from app.services.organization_closure_service import request_closure
    from tests.disposable_db_guard import open_disposable_session
    from tests.test_r13_privacy_export import _insert_user

    now = datetime.now(UTC).replace(microsecond=0)
    with open_disposable_session() as db:
        owner_id = _insert_user(db, "closure-concurrent", now)
        organization_id = int(db.execute(text(
            "INSERT INTO organizations (public_id,legal_name,display_name,jurisdiction,entity_type,"
            "lifecycle_status,verification_status,created_by_user_id,lifecycle_changed_at,"
            "verification_changed_at,created_at,updated_at) VALUES "
            "(:public_id,'R13 Concurrent Org','R13 Concurrent Org','IN','PRIVATE_LIMITED','ACTIVE',"
            "'VERIFIED',:owner,:now,:now,:now,:now) RETURNING id"
        ), {"public_id": uuid4(), "owner": owner_id, "now": now}).scalar_one())
        db.execute(text(
            "INSERT INTO organization_memberships (organization_id,user_id,role,status,created_by_user_id,"
            "joined_at,created_at,updated_at) VALUES (:organization_id,:user_id,'OWNER','ACTIVE',:user_id,:now,:now,:now)"
        ), {"organization_id": organization_id, "user_id": owner_id, "now": now})
        db.commit()
        organization = db.query(Organization).filter(Organization.id == organization_id).one()
        membership = db.query(OrganizationMembership).filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == owner_id,
            OrganizationMembership.role == "OWNER",
            OrganizationMembership.status == "ACTIVE",
        ).one()
        organization_public_id = organization.public_id
        payload = OrganizationClosureRequest(
            idempotency_key="r133-concurrent-001",
            expected_organization_version=organization_version(organization),
            expected_membership_version=membership_version(membership),
            reason_code="OWNER_REQUESTED_CLOSURE",
        )

    barrier = Barrier(2)

    def invoke() -> tuple[bool, object]:
        with open_disposable_session() as worker_db:
            barrier.wait(timeout=30)
            result, created = request_closure(
                worker_db,
                user_id=owner_id,
                organization_public_id=organization_public_id,
                payload=payload,
                now=now + timedelta(seconds=1),
            )
            worker_db.commit()
            return created, result["public_id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _index: invoke(), range(2)))
    assert sorted(created for created, _public_id in results) == [False, True]
    assert results[0][1] == results[1][1]
    with open_disposable_session() as db:
        from app.models.r13 import R13PrivacyRequest
        assert db.query(R13PrivacyRequest).filter(
            R13PrivacyRequest.organization_id == organization_id,
            R13PrivacyRequest.request_kind == "CLOSE_ORGANIZATION",
        ).count() == 1
        db.rollback()


def test_r133_postgres_stale_owner_token_and_replay_are_fail_closed():
    """The guarded owner suite supplies real organizations and memberships."""
    from sqlalchemy import text
    from fastapi import HTTPException
    from app.models.organization import Organization, OrganizationMembership
    from app.services.organization_closure_service import request_closure
    from tests.disposable_db_guard import open_disposable_session
    from tests.test_r13_privacy_export import _insert_user

    now = datetime.now(UTC).replace(microsecond=0)
    with open_disposable_session() as db:
        user_id = _insert_user(db, "closure-stale", now)
        organization_id = int(db.execute(text(
            "INSERT INTO organizations (public_id,legal_name,display_name,jurisdiction,entity_type,"
            "lifecycle_status,verification_status,created_by_user_id,lifecycle_changed_at,"
            "verification_changed_at,created_at,updated_at) VALUES "
            "(:public_id,'R13 Stale Org','R13 Stale Org','IN','PRIVATE_LIMITED','ACTIVE',"
            "'VERIFIED',:user_id,:now,:now,:now,:now) RETURNING id"
        ), {"public_id": uuid4(), "user_id": user_id, "now": now}).scalar_one())
        db.execute(text(
            "INSERT INTO organization_memberships (organization_id,user_id,role,status,created_by_user_id,"
            "joined_at,created_at,updated_at) VALUES (:organization_id,:user_id,'OWNER','ACTIVE',:user_id,:now,:now,:now)"
        ), {"organization_id": organization_id, "user_id": user_id, "now": now})
        db.commit()
        organization = db.query(Organization).filter(Organization.id == organization_id).one()
        membership = db.query(OrganizationMembership).filter(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.role == "OWNER",
            OrganizationMembership.status == "ACTIVE",
        ).one()
        payload = OrganizationClosureRequest(
            idempotency_key="r133-closure-stale-001",
            expected_organization_version=organization_version(organization),
            expected_membership_version=membership_version(membership),
            reason_code="OWNER_REQUESTED_CLOSURE",
        )
        organization.display_name = "Changed before closure"
        organization.updated_at = now + timedelta(seconds=1)
        db.commit()
        with pytest.raises(HTTPException, match="Organization version is stale"):
            request_closure(
                db,
                user_id=user_id,
                organization_public_id=organization.public_id,
                payload=payload,
                now=now + timedelta(seconds=2),
            )
        db.rollback()
