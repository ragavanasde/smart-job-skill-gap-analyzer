"""Server-derived, read-only R12.1 plan and entitlement service."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.organization import Organization, OrganizationMembership
from app.models.subscription import PaymentEvent, PaymentReconciliation, Subscription, SubscriptionPlan
from app.models.user import User
from app.schemas.subscription import (
    OrganizationSubscriptionRead,
    SubscriptionEntitlementRead,
    SubscriptionPlanRead,
)


_CURRENT_STATES = ("ACTIVE", "PAST_DUE", "CANCEL_AT_PERIOD_END", "RECONCILIATION_REQUIRED")


def _financially_denied(db: Session, subscription: Subscription) -> bool:
    """Fail closed when immutable payment evidence says access is unsafe.

    R12.1 rows without payment reconciliation remain compatible; once R12.3
    has a payment aggregate, its terminal/ambiguous state is authoritative.
    """
    if not subscription.provider_key:
        return False
    rows = (
        db.query(PaymentReconciliation)
        .join(PaymentEvent, PaymentEvent.id == PaymentReconciliation.payment_event_id)
        .filter(PaymentEvent.subscription_id == subscription.id)
        .all()
    )
    if not rows:
        return False
    denied_states = {
        "REFUNDED",
        "REVERSED",
        "CHARGEBACK_PENDING",
        "CHARGEBACK_CONFIRMED",
        "RECONCILIATION_REQUIRED",
    }
    return any(row.payment_state in denied_states for row in rows)


def _plan_payload(plan: SubscriptionPlan) -> SubscriptionPlanRead:
    return SubscriptionPlanRead(
        public_id=plan.public_id,
        audience=plan.audience,
        tier=plan.tier,
        interval=plan.interval,
        currency=plan.currency,
        amount_minor=plan.amount_minor,
        version=plan.version,
        feature_keys=list(plan.feature_keys or []),
        active=plan.active,
    )


def list_active_plans(db: Session, audience: str | None = None) -> list[SubscriptionPlanRead]:
    now = datetime.now(UTC)
    query = db.query(SubscriptionPlan).filter(
        SubscriptionPlan.active.is_(True),
        SubscriptionPlan.effective_from <= now,
        (SubscriptionPlan.effective_until.is_(None) | (SubscriptionPlan.effective_until > now)),
    )
    if audience is not None:
        normalized = audience.strip().upper()
        if normalized not in {"CANDIDATE", "EMPLOYER"}:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unsupported plan audience")
        query = query.filter(SubscriptionPlan.audience == normalized)
    return [_plan_payload(item) for item in query.order_by(SubscriptionPlan.audience, SubscriptionPlan.tier, SubscriptionPlan.interval, SubscriptionPlan.version).all()]


def _free_plan(db: Session, audience: str, *, now: datetime | None = None) -> SubscriptionPlan:
    now = now or datetime.now(UTC)
    plan = (
        db.query(SubscriptionPlan)
        .filter(
            SubscriptionPlan.audience == audience,
            SubscriptionPlan.tier == "FREE",
            SubscriptionPlan.active.is_(True),
            SubscriptionPlan.effective_from <= now,
            (SubscriptionPlan.effective_until.is_(None) | (SubscriptionPlan.effective_until > now)),
        )
        .order_by(SubscriptionPlan.version.desc(), SubscriptionPlan.id.desc())
        .first()
    )
    if plan is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Subscription catalog is unavailable")
    return plan


def _entitlement(
    *,
    plan: SubscriptionPlan,
    audience: str,
    state: str = "FREE_BASELINE",
    period_start: datetime | None = None,
    period_end: datetime | None = None,
    cancel_at_period_end: bool = False,
    subscription: Subscription | None = None,
) -> SubscriptionEntitlementRead:
    return SubscriptionEntitlementRead(
        audience=audience,
        tier=plan.tier if state != "FREE_BASELINE" else "FREE",
        state=state,
        features=list(plan.feature_keys or []),
        period_start=period_start,
        period_end=period_end,
        cancel_at_period_end=cancel_at_period_end,
        subscription_public_id=subscription.public_id if subscription is not None else None,
        state_version=subscription.state_version if subscription is not None else None,
    )


def _candidate_subscription(db: Session, user_id: int) -> Subscription | None:
    return (
        db.query(Subscription)
        .filter(Subscription.user_id == user_id, Subscription.audience == "CANDIDATE", Subscription.status.in_(_CURRENT_STATES))
        .order_by(Subscription.updated_at.desc(), Subscription.id.desc())
        .first()
    )


def candidate_entitlement(
    db: Session,
    user: User,
    *,
    now: datetime | None = None,
) -> SubscriptionEntitlementRead:
    """Resolve the server-derived candidate entitlement at a controlled instant.

    ``now`` is an internal evaluation-clock hook for deterministic expiry
    checks; callers still derive the user and subscription entirely server-side.
    """
    subscription = _candidate_subscription(db, user.id)
    now = now or datetime.now(UTC)
    free = _free_plan(db, "CANDIDATE", now=now)
    # Account deletion/revocation is an authorization boundary, not merely a
    # session concern.  Direct service callers must also fail closed even if a
    # stale User object still carries an otherwise active subscription row.
    if not user.is_active:
        return _entitlement(plan=free, audience="CANDIDATE", state="DELETED_RESTRICTED", subscription=subscription)
    if subscription is None:
        return _entitlement(plan=free, audience="CANDIDATE")
    if subscription.period_end is None or subscription.period_end <= now:
        return _entitlement(plan=free, audience="CANDIDATE", state="EXPIRED", subscription=subscription)
    if _financially_denied(db, subscription):
        return _entitlement(
            plan=free,
            audience="CANDIDATE",
            state="RECONCILIATION_REQUIRED",
            period_start=subscription.period_start,
            period_end=subscription.period_end,
            cancel_at_period_end=subscription.cancel_at_period_end,
            subscription=subscription,
        )
    if subscription.status == "RECONCILIATION_REQUIRED":
        return _entitlement(
            plan=free,
            audience="CANDIDATE",
            state="RECONCILIATION_REQUIRED",
            period_start=subscription.period_start,
            period_end=subscription.period_end,
            cancel_at_period_end=subscription.cancel_at_period_end,
            subscription=subscription,
        )
    plan = db.get(SubscriptionPlan, subscription.plan_id)
    if plan is None or not plan.active or plan.audience != "CANDIDATE" or plan.version != subscription.plan_version or plan.effective_from > now or (plan.effective_until is not None and plan.effective_until <= now):
        return _entitlement(plan=free, audience="CANDIDATE", state="RECONCILIATION_REQUIRED", subscription=subscription)
    if subscription.status == "PAST_DUE":
        return _entitlement(plan=free, audience="CANDIDATE", state="PAST_DUE", period_start=subscription.period_start, period_end=subscription.period_end, cancel_at_period_end=subscription.cancel_at_period_end, subscription=subscription)
    return _entitlement(plan=plan, audience="CANDIDATE", state=subscription.status, period_start=subscription.period_start, period_end=subscription.period_end, cancel_at_period_end=subscription.cancel_at_period_end, subscription=subscription)


def organization_entitlement(
    db: Session,
    user: User,
    organization_public_id: UUID,
    *,
    now: datetime | None = None,
) -> OrganizationSubscriptionRead:
    """Resolve employer entitlement at a server-controlled evaluation instant."""
    now = now or datetime.now(UTC)
    organization = db.query(Organization).filter(Organization.public_id == organization_public_id).first()
    membership = None if organization is None else (
        db.query(OrganizationMembership)
        .filter(OrganizationMembership.organization_id == organization.id, OrganizationMembership.user_id == user.id, OrganizationMembership.status == "ACTIVE")
        .first()
    )
    if organization is None or membership is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization is unavailable")
    free = _free_plan(db, "EMPLOYER", now=now)
    if organization.lifecycle_status != "ACTIVE" or organization.verification_status != "VERIFIED":
        result = _entitlement(plan=free, audience="EMPLOYER")
        return OrganizationSubscriptionRead(organization_public_id=organization_public_id, **result.model_dump())
    subscription = (
        db.query(Subscription)
        .filter(Subscription.organization_id == organization.id, Subscription.audience == "EMPLOYER", Subscription.status.in_(_CURRENT_STATES))
        .order_by(Subscription.updated_at.desc(), Subscription.id.desc())
        .first()
    )
    if subscription is None:
        result = _entitlement(plan=free, audience="EMPLOYER")
    else:
        if subscription.period_end is None or subscription.period_end <= now:
            result = _entitlement(plan=free, audience="EMPLOYER", state="EXPIRED", subscription=subscription)
        elif _financially_denied(db, subscription):
            result = _entitlement(
                plan=free,
                audience="EMPLOYER",
                state="RECONCILIATION_REQUIRED",
                period_start=subscription.period_start,
                period_end=subscription.period_end,
                cancel_at_period_end=subscription.cancel_at_period_end,
                subscription=subscription,
            )
        elif subscription.status == "RECONCILIATION_REQUIRED":
            result = _entitlement(
                plan=free,
                audience="EMPLOYER",
                state="RECONCILIATION_REQUIRED",
                period_start=subscription.period_start,
                period_end=subscription.period_end,
                cancel_at_period_end=subscription.cancel_at_period_end,
                subscription=subscription,
            )
        else:
            plan = db.get(SubscriptionPlan, subscription.plan_id)
            if plan is None or not plan.active or plan.audience != "EMPLOYER" or plan.version != subscription.plan_version or plan.effective_from > now or (plan.effective_until is not None and plan.effective_until <= now):
                result = _entitlement(plan=free, audience="EMPLOYER", state="RECONCILIATION_REQUIRED", subscription=subscription)
            else:
                if subscription.status == "PAST_DUE":
                    result = _entitlement(plan=free, audience="EMPLOYER", state="PAST_DUE", period_start=subscription.period_start, period_end=subscription.period_end, cancel_at_period_end=subscription.cancel_at_period_end, subscription=subscription)
                else:
                    result = _entitlement(plan=plan, audience="EMPLOYER", state=subscription.status, period_start=subscription.period_start, period_end=subscription.period_end, cancel_at_period_end=subscription.cancel_at_period_end, subscription=subscription)
    return OrganizationSubscriptionRead(organization_public_id=organization_public_id, **result.model_dump())


def entitlement_allows_feature(
    db: Session,
    user: User,
    feature_key: str,
    *,
    organization_public_id: UUID | None = None,
) -> bool:
    """Central server-side feature gate for future premium consumers.

    React state, plan IDs and client-supplied roles are never authority.  The
    caller must provide a session-derived user, and employer context is
    resolved by ``organization_entitlement``.  A missing, expired, denied or
    ambiguous entitlement fails closed.
    """
    normalized = feature_key.strip().upper()
    if not normalized or len(normalized) > 80:
        return False
    if organization_public_id is None:
        entitlement = candidate_entitlement(db, user)
    else:
        entitlement = organization_entitlement(db, user, organization_public_id)
    return entitlement.state in {"ACTIVE", "CANCEL_AT_PERIOD_END"} and normalized in entitlement.features


def require_entitled_feature(
    db: Session,
    user: User,
    feature_key: str,
    *,
    organization_public_id: UUID | None = None,
) -> None:
    """Fail closed for a server endpoint that is explicitly premium-gated."""
    if not entitlement_allows_feature(db, user, feature_key, organization_public_id=organization_public_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This premium feature is unavailable for the current entitlement")
