"""R12.1 schema and contract checks.

The database cases are intentionally guarded by the normal disposable
PostgreSQL session fixture.  Static cases remain useful when that gate is
unavailable and never substitute for the owner runtime command.
"""

from __future__ import annotations

import json
from pathlib import Path
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db.database import engine
from app.services.subscription_service import candidate_entitlement

from app.db.migrations import MIGRATION_OWNED_TABLES
from app.db.migrations.runner import MIGRATIONS
from app.db.migrations.versions import v20261220_01_subscription_payment_foundation as migration


def test_r121_is_the_single_ordered_additive_migration_and_owns_six_tables():
    assert MIGRATIONS[17] is migration
    assert MIGRATIONS.index(migration) == 17
    assert MIGRATIONS[18].VERSION == "20261221_01_r13_durable_tasks_notifications"
    assert set(migration._TABLES) == {
        "subscription_plans",
        "subscriptions",
        "payment_events",
        "payment_event_processing",
        "payment_reconciliation",
        "subscription_commands",
    }
    assert set(migration._TABLES) <= MIGRATION_OWNED_TABLES
    assert "20261219_01_learning_catalog_credentials" in {
        item.VERSION for item in MIGRATIONS[:17]
    }


def test_r121_plan_seed_is_server_owned_and_inr_only():
    plan_rows = {(item[1], item[2], item[3]): (item[4], json.loads(item[5])) for item in migration._PLAN_SEED}
    assert set(plan_rows) == {
        ("CANDIDATE", "FREE", "MONTH"),
        ("CANDIDATE", "PREMIUM", "MONTH"),
        ("EMPLOYER", "FREE", "MONTH"),
        ("EMPLOYER", "PREMIUM", "MONTH"),
    }
    assert {key: value[0] for key, value in plan_rows.items()} == {
        ("CANDIDATE", "FREE", "MONTH"): 0,
        ("CANDIDATE", "PREMIUM", "MONTH"): 19900,
        ("EMPLOYER", "FREE", "MONTH"): 0,
        ("EMPLOYER", "PREMIUM", "MONTH"): 99900,
    }
    assert "PREMIUM_HISTORY_VIEW" not in plan_rows[("CANDIDATE", "FREE", "MONTH")][1]
    assert "PREMIUM_HISTORY_VIEW" in plan_rows[("CANDIDATE", "PREMIUM", "MONTH")][1]
    assert "PREMIUM_OPERATIONAL_SUMMARIES" not in plan_rows[("EMPLOYER", "FREE", "MONTH")][1]
    assert "PREMIUM_OPERATIONAL_SUMMARIES" in plan_rows[("EMPLOYER", "PREMIUM", "MONTH")][1]


def test_r121_schema_source_contains_owner_price_and_evidence_guards():
    source = Path(migration.__file__).read_text(encoding="utf-8")
    for marker in (
        "ck_r121_subscription_owner",
        "fk_r121_subscription_plan_audience",
        "uq_r121_subscription_current_user",
        "uq_r121_subscription_current_org",
        "enforce_r121_subscription_plan_immutable",
        "enforce_r121_subscription_state",
        "enforce_r121_payment_event_immutable",
        "subscription evidence cannot be deleted",
        "R12.1 downgrade blocked because subscription evidence or catalog changes exist",
    ):
        assert marker in source


def test_r121_read_routes_and_r123_signed_webhook_route_are_explicit():
    from app.api.subscription_api import router

    routes = {(route.path, method) for route in router.routes for method in route.methods}
    assert ("/subscriptions/plans", "GET") in routes
    assert ("/subscriptions/me", "GET") in routes
    assert ("/organizations/{organization_id}/subscription", "GET") in routes
    assert ("/subscriptions/checkout", "POST") in routes
    assert ("/organizations/{organization_id}/subscription/checkout", "POST") in routes
    assert ("/subscriptions/{subscription_id}/cancel", "POST") in routes
    assert ("/organizations/{organization_id}/subscription/{subscription_id}/cancel", "POST") in routes
    assert ("/subscriptions/{subscription_id}/reconcile", "POST") in routes
    assert ("/webhooks/payment/{provider_key}", "POST") in routes


def test_r124_plan_catalog_read_requires_authenticated_candidate_or_employer_session():
    from app.api import subscription_api

    route = next(item for item in subscription_api.router.routes if item.path == "/subscriptions/plans")
    assert any(dependency.call is subscription_api._require_subscription_user for dependency in route.dependant.dependencies)


def test_r121_entitlement_service_has_free_baseline_and_fail_closed_reconciliation():
    """Exercise expiry and reconciliation denial against the real catalog."""
    from sqlalchemy.orm import Session

    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            now = datetime.now(UTC)
            free_plan = connection.execute(
                text(
                    "SELECT id, feature_keys FROM subscription_plans "
                    "WHERE audience='CANDIDATE' AND tier='FREE' LIMIT 1"
                )
            ).one()

            def insert_user(label: str) -> int:
                return int(
                    connection.execute(
                        text(
                            "INSERT INTO users "
                            "(full_name,email,password_hash,role,is_active,created_at,updated_at) "
                            "VALUES (:name,:email,'unused','USER',TRUE,:now,:now) RETURNING id"
                        ),
                        {"name": label, "email": f"{uuid4().hex}@example.test", "now": now},
                    ).scalar_one()
                )

            expired_user = insert_user("R12 Expired")
            expired_plan = connection.execute(
                text(
                    "SELECT id, version, amount_minor FROM subscription_plans "
                    "WHERE audience='CANDIDATE' AND tier='PREMIUM' LIMIT 1"
                )
            ).one()
            connection.execute(
                text(
                    "INSERT INTO subscriptions "
                    "(public_id,audience,user_id,plan_id,plan_version,currency,amount_minor,\"interval\",status,period_start,period_end,created_at,updated_at) "
                    "VALUES (:public_id,'CANDIDATE',:user_id,:plan_id,:plan_version,'INR',:amount,'MONTH','ACTIVE',:start,:end,:now,:now)"
                ),
                {
                    "public_id": str(uuid4()),
                    "user_id": expired_user,
                    "plan_id": expired_plan.id,
                    "plan_version": expired_plan.version,
                    "amount": expired_plan.amount_minor,
                    "start": now - timedelta(days=60),
                    "end": now - timedelta(days=30),
                    "now": now,
                },
            )

            reconciliation_user = insert_user("R12 Reconciliation")
            connection.execute(
                text(
                    "INSERT INTO subscriptions "
                    "(public_id,audience,user_id,plan_id,plan_version,currency,amount_minor,\"interval\",status,period_start,period_end,created_at,updated_at) "
                    "VALUES (:public_id,'CANDIDATE',:user_id,:plan_id,:plan_version,'INR',:amount,'MONTH','ACTIVE',:start,:end,:now,:now)"
                ),
                {
                    "public_id": str(uuid4()),
                    "user_id": reconciliation_user,
                    "plan_id": expired_plan.id,
                    "plan_version": expired_plan.version + 100,
                    "amount": expired_plan.amount_minor,
                    "start": now,
                    "end": now + timedelta(days=30),
                    "now": now,
                },
            )

            with Session(bind=connection) as db:
                expired = candidate_entitlement(db, SimpleNamespace(id=expired_user, is_active=True))
                reconciled = candidate_entitlement(db, SimpleNamespace(id=reconciliation_user, is_active=True))

            assert expired.state == "EXPIRED"
            assert expired.tier == "FREE"
            assert expired.features == list(free_plan.feature_keys)
            assert reconciled.state == "RECONCILIATION_REQUIRED"
            assert reconciled.tier == "FREE"
            assert reconciled.features == list(free_plan.feature_keys)
        finally:
            transaction.rollback()


def test_r121_postgres_plan_catalog_and_owner_uniqueness_constraints():
    """Exercise real PostgreSQL constraints without leaving billing evidence."""
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            plans = connection.execute(
                text("SELECT audience, tier, \"interval\", currency, amount_minor FROM subscription_plans ORDER BY audience, tier")
            ).all()
            assert len(plans) == 4
            assert {row.currency for row in plans} == {"INR"}
            candidate_plan = connection.execute(
                text("SELECT id, version, amount_minor FROM subscription_plans WHERE audience='CANDIDATE' AND tier='PREMIUM' LIMIT 1")
            ).one()
            now = datetime.now(UTC)
            user_id = connection.execute(
                text(
                    "INSERT INTO users (full_name,email,password_hash,role,is_active,created_at,updated_at) "
                    "VALUES (:name,:email,:hash,'USER',TRUE,:now,:now) RETURNING id"
                ),
                {"name": "R12 Synthetic", "email": f"r12-{uuid4().hex}@example.test", "hash": "unused", "now": now},
            ).scalar_one()
            values = {
                "public_id": str(uuid4()),
                "user_id": user_id,
                "plan_id": candidate_plan.id,
                "plan_version": candidate_plan.version,
                "amount": candidate_plan.amount_minor,
                "now": now,
                "start": now,
                "end": now + timedelta(days=30),
            }
            connection.execute(
                text(
                    "INSERT INTO subscriptions (public_id,audience,user_id,plan_id,plan_version,currency,amount_minor,\"interval\",status,period_start,period_end,created_at,updated_at) "
                    "VALUES (:public_id,'CANDIDATE',:user_id,:plan_id,:plan_version,'INR',:amount,'MONTH','ACTIVE',:start,:end,:now,:now)"
                ),
                values,
            )
            with pytest.raises(IntegrityError):
                with connection.begin_nested():
                    connection.execute(
                        text(
                            "INSERT INTO subscriptions (public_id,audience,user_id,plan_id,plan_version,currency,amount_minor,\"interval\",status,period_start,period_end,created_at,updated_at) "
                            "VALUES (:public_id,'CANDIDATE',:user_id,:plan_id,:plan_version,'INR',:amount,'MONTH','ACTIVE',:start,:end,:now,:now)"
                        ),
                        {**values, "public_id": str(uuid4())},
                    )
        finally:
            transaction.rollback()


def test_r121_free_entitlement_is_server_derived_and_no_subscription_is_free():
    with engine.connect() as connection:
        from sqlalchemy.orm import Session

        with Session(bind=connection) as db:
            entitlement = candidate_entitlement(db, SimpleNamespace(id=-999999, is_active=True))
            assert entitlement.tier == "FREE"
            assert entitlement.state == "FREE_BASELINE"
            assert "JOB_APPLICATIONS" in entitlement.features
