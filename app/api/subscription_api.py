from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_roles
from app.db.database import get_db
from app.models.user import Role, User
from app.schemas.subscription import (
    OrganizationSubscriptionRead,
    SubscriptionCancellationCreate,
    SubscriptionCheckoutCreate,
    SubscriptionCommandRead,
    SubscriptionEntitlementRead,
    SubscriptionPlanRead,
    SubscriptionReconciliationCreate,
    PaymentWebhookReceipt,
    RazorpayCheckoutVerificationCreate,
    RazorpayCheckoutVerificationRead,
)
from app.services.organization_authorization_service import require_recent_totp_organization_user
from app.services.mfa_step_up_service import lock_authentication_context
from app.services.subscription_command_service import (
    cancel_candidate,
    cancel_employer,
    checkout_candidate,
    checkout_employer,
    reconcile,
)
from app.services.subscription_service import candidate_entitlement, list_active_plans, organization_entitlement
from app.services.payment_webhook_service import (
    MAX_WEBHOOK_BODY_BYTES,
    _RAZORPAY_SIGNATURE_VERIFIED,
    process_webhook,
)
from app.services.razorpay_webhook_service import (
    translate_razorpay_event,
    verify_razorpay_signature,
    verify_razorpay_checkout_signature,
)


router = APIRouter(tags=["subscriptions"])


@router.post(
    "/webhooks/payment/{provider_key}",
    response_model=PaymentWebhookReceipt,
    status_code=status.HTTP_202_ACCEPTED,
)
async def payment_webhook(
    provider_key: str,
    request: Request,
    db: Session = Depends(get_db),
) -> PaymentWebhookReceipt:
    """Process only bounded, signed offline webhook evidence.

    Signature verification consumes the original body before JSON parsing.  A
    provider never supplies owner IDs or entitlement decisions; those are
    resolved from immutable local subscription identities.
    """
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) < 0 or int(content_length) > MAX_WEBHOOK_BODY_BYTES:
                raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "WEBHOOK_BODY_TOO_LARGE")
        except ValueError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "INVALID_CONTENT_LENGTH") from exc
    signature = request.headers.get("X-Payment-Signature", "")
    raw_body = await request.body()
    if len(raw_body) > MAX_WEBHOOK_BODY_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "WEBHOOK_BODY_TOO_LARGE")
    result = process_webhook(
        db,
        provider_key=provider_key,
        raw_body=raw_body,
        signature_header=signature,
        canonical_path=f"/webhooks/payment/{provider_key.strip().casefold()}",
    )
    return PaymentWebhookReceipt(
        processing_state=result.processing_state,
        replayed=result.replayed,
        event_recorded=result.event_recorded,
        subscription_state=result.subscription_state,
        reason_code=result.reason_code,
    )


@router.post(
    "/webhooks/razorpay",
    response_model=PaymentWebhookReceipt,
    status_code=status.HTTP_202_ACCEPTED,
)
async def razorpay_webhook(
    request: Request,
    db: Session = Depends(get_db),
) -> PaymentWebhookReceipt:
    """Accept only verified Razorpay Test Mode events.

    The provider body is verified before parsing and translated into the
    existing immutable payment-event vocabulary.  No provider timestamp is
    treated as a causal revision; later events therefore remain subject to the
    lifecycle service's reconciliation gate.
    """
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) < 0 or int(content_length) > MAX_WEBHOOK_BODY_BYTES:
                raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "WEBHOOK_BODY_TOO_LARGE")
        except ValueError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "INVALID_CONTENT_LENGTH") from exc
    raw_body = await request.body()
    signature = request.headers.get("X-Razorpay-Signature", "")
    verify_razorpay_signature(raw_body, signature)
    translated = translate_razorpay_event(raw_body)
    result = process_webhook(
        db,
        provider_key="razorpay",
        raw_body=translated,
        signature_header="",
        canonical_path="/webhooks/payment/razorpay",
        signature_verified=_RAZORPAY_SIGNATURE_VERIFIED,
    )
    return PaymentWebhookReceipt(
        processing_state=result.processing_state,
        replayed=result.replayed,
        event_recorded=result.event_recorded,
        subscription_state=result.subscription_state,
        reason_code=result.reason_code,
    )


def _require_subscription_user(
    actor: User = Depends(require_roles(Role.USER)),
) -> User:
    """Authenticated candidate identity for read-only entitlement access."""
    return actor


def _require_browser_subscription_user(
    request: Request,
    actor: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
) -> User:
    """Require the live authenticated session and its CSRF proof for mutations."""
    return lock_authentication_context(
        db,
        request,
        expected_user_id=actor.id,
        require_browser_csrf=True,
        lock_factor=False,
    ).user


def _command_view(result) -> SubscriptionCommandRead:
    return SubscriptionCommandRead(
        command_public_id=result.command.public_id,
        operation=result.command.operation,
        command_state=result.command.command_state,
        subscription_public_id=result.subscription.public_id,
        subscription_state=result.subscription.status,
        subscription_state_version=result.subscription.state_version,
        provider_reference=result.command.provider_reference,
        replayed=result.replayed,
    )


@router.get("/subscriptions/plans", response_model=list[SubscriptionPlanRead])
def active_subscription_plans(
    audience: str | None = Query(default=None, max_length=12),
    actor: User = Depends(_require_subscription_user),
    db: Session = Depends(get_db),
) -> list[SubscriptionPlanRead]:
    del actor
    return list_active_plans(db, audience)


@router.get("/subscriptions/me", response_model=SubscriptionEntitlementRead)
def my_subscription(
    actor: User = Depends(_require_subscription_user),
    db: Session = Depends(get_db),
) -> SubscriptionEntitlementRead:
    return candidate_entitlement(db, actor)


@router.get("/organizations/{organization_id}/subscription", response_model=OrganizationSubscriptionRead)
def organization_subscription(
    organization_id: UUID,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationSubscriptionRead:
    return organization_entitlement(db, actor, organization_id)


@router.post("/subscriptions/checkout", response_model=SubscriptionCommandRead)
def candidate_checkout(
    payload: SubscriptionCheckoutCreate,
    response: Response,
    actor: User = Depends(_require_browser_subscription_user),
    db: Session = Depends(get_db),
) -> SubscriptionCommandRead:
    result = checkout_candidate(
        db,
        actor_id=actor.id,
        plan_public_id=payload.plan_public_id,
        idempotency_key=payload.idempotency_key,
        expected_subscription_version=payload.expected_version,
    )
    response.status_code = status.HTTP_200_OK if result.replayed else status.HTTP_201_CREATED
    return _command_view(result)


@router.post(
    "/subscriptions/{subscription_id}/razorpay/verify",
    response_model=RazorpayCheckoutVerificationRead,
)
def verify_candidate_razorpay_checkout(
    subscription_id: UUID,
    payload: RazorpayCheckoutVerificationCreate,
    actor: User = Depends(_require_browser_subscription_user),
    db: Session = Depends(get_db),
) -> RazorpayCheckoutVerificationRead:
    """Verify checkout authorization; capture webhooks remain authoritative."""
    from app.models.subscription import Subscription

    row = (
        db.query(Subscription)
        .filter(
            Subscription.public_id == subscription_id,
            Subscription.user_id == actor.id,
            Subscription.audience == "CANDIDATE",
            Subscription.provider_key == "razorpay",
            Subscription.provider_subscription_id == payload.razorpay_subscription_id,
        )
        .one_or_none()
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Subscription is unavailable")
    verify_razorpay_checkout_signature(
        payment_id=payload.razorpay_payment_id,
        returned_subscription_id=payload.razorpay_subscription_id,
        expected_subscription_id=row.provider_subscription_id,
        supplied_signature=payload.razorpay_signature,
    )
    return RazorpayCheckoutVerificationRead(
        message="Authorization verified; premium remains unavailable until capture webhook"
    )


@router.post(
    "/organizations/{organization_id}/subscription/checkout",
    response_model=SubscriptionCommandRead,
)
def employer_checkout(
    organization_id: UUID,
    payload: SubscriptionCheckoutCreate,
    response: Response,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
) -> SubscriptionCommandRead:
    result = checkout_employer(
        db,
        actor_id=actor.id,
        organization_public_id=organization_id,
        plan_public_id=payload.plan_public_id,
        idempotency_key=payload.idempotency_key,
        expected_subscription_version=payload.expected_version,
    )
    response.status_code = status.HTTP_200_OK if result.replayed else status.HTTP_201_CREATED
    return _command_view(result)


@router.post(
    "/organizations/{organization_id}/subscription/{subscription_id}/razorpay/verify",
    response_model=RazorpayCheckoutVerificationRead,
)
def verify_employer_razorpay_checkout(
    organization_id: UUID,
    subscription_id: UUID,
    payload: RazorpayCheckoutVerificationCreate,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
) -> RazorpayCheckoutVerificationRead:
    """Verify an employer checkout callback within the owner tenant only."""
    from app.models.organization import Organization
    from app.models.subscription import Subscription

    organization = db.query(Organization).filter(Organization.public_id == organization_id).one_or_none()
    if organization is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization is unavailable")
    row = (
        db.query(Subscription)
        .filter(
            Subscription.public_id == subscription_id,
            Subscription.organization_id == organization.id,
            Subscription.audience == "EMPLOYER",
            Subscription.provider_key == "razorpay",
            Subscription.provider_subscription_id == payload.razorpay_subscription_id,
        )
        .one_or_none()
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Subscription is unavailable")
    verify_razorpay_checkout_signature(
        payment_id=payload.razorpay_payment_id,
        returned_subscription_id=payload.razorpay_subscription_id,
        expected_subscription_id=row.provider_subscription_id,
        supplied_signature=payload.razorpay_signature,
    )
    return RazorpayCheckoutVerificationRead(
        message="Authorization verified; premium remains unavailable until capture webhook"
    )


@router.post(
    "/subscriptions/{subscription_id}/cancel",
    response_model=SubscriptionCommandRead,
)
def candidate_cancel(
    subscription_id: UUID,
    payload: SubscriptionCancellationCreate,
    actor: User = Depends(_require_browser_subscription_user),
    db: Session = Depends(get_db),
) -> SubscriptionCommandRead:
    result = cancel_candidate(
        db,
        actor_id=actor.id,
        subscription_public_id=subscription_id,
        expected_subscription_version=payload.expected_state_version,
        idempotency_key=payload.idempotency_key,
    )
    return _command_view(result)


@router.post(
    "/organizations/{organization_id}/subscription/{subscription_id}/cancel",
    response_model=SubscriptionCommandRead,
)
def employer_cancel(
    organization_id: UUID,
    subscription_id: UUID,
    payload: SubscriptionCancellationCreate,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
) -> SubscriptionCommandRead:
    result = cancel_employer(
        db,
        actor_id=actor.id,
        organization_public_id=organization_id,
        subscription_public_id=subscription_id,
        expected_subscription_version=payload.expected_state_version,
        idempotency_key=payload.idempotency_key,
    )
    return _command_view(result)


@router.post(
    "/subscriptions/{subscription_id}/reconcile",
    response_model=SubscriptionCommandRead,
)
def candidate_reconcile(
    subscription_id: UUID,
    payload: SubscriptionReconciliationCreate,
    actor: User = Depends(_require_browser_subscription_user),
    db: Session = Depends(get_db),
) -> SubscriptionCommandRead:
    del payload
    return _command_view(
        reconcile(
            db,
            actor_id=actor.id,
            user_id=actor.id,
            organization_id=None,
            subscription_public_id=subscription_id,
        )
    )


@router.post(
    "/organizations/{organization_id}/subscription/{subscription_id}/reconcile",
    response_model=SubscriptionCommandRead,
)
def employer_reconcile(
    organization_id: UUID,
    subscription_id: UUID,
    payload: SubscriptionReconciliationCreate,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
) -> SubscriptionCommandRead:
    del payload
    from app.models.organization import Organization

    row = db.query(Organization).filter(Organization.public_id == organization_id).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization is unavailable")
    return _command_view(
        reconcile(
            db,
            actor_id=actor.id,
            user_id=None,
            organization_id=row.id,
            subscription_public_id=subscription_id,
        )
    )
