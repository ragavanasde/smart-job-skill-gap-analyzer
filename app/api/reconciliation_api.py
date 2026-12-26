from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.db.database import get_db
from app.models.user import Role, User
from app.schemas.reconciliation import ReconciliationActionCreate, ReconciliationActionRead, ReconciliationListRead, ReconciliationItem
from app.services.mfa_step_up_service import require_recent_totp_context
from app.services.reconciliation_service import apply_reconciliation_action, list_reconciliation


router = APIRouter(prefix="/admin/reconciliation", tags=["Administrative Reconciliation"])


@router.get("", response_model=ReconciliationListRead)
def read_reconciliation(
    request: Request,
    limit: int = Query(25, ge=1, le=50),
    cursor: str | None = Query(None, max_length=128),
    admin: User = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ReconciliationListRead:
    # Reconciliation evidence is financially sensitive even though this read
    # path is not mutating.  Require the same recent-TOTP step-up as actions;
    # CSRF remains a mutation-only requirement.
    require_recent_totp_context(db, request, expected_user_id=admin.id, require_browser_csrf=False)
    try:
        rows, next_cursor = list_reconciliation(db, limit=limit, cursor=cursor)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return ReconciliationListRead(items=[ReconciliationItem(**row) for row in rows], next_cursor=next_cursor)


@router.post("/{payment_event_id}/actions", response_model=ReconciliationActionRead)
def act_on_reconciliation(
    payment_event_id: int,
    payload: ReconciliationActionCreate,
    request: Request,
    admin: User = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ReconciliationActionRead:
    context = require_recent_totp_context(db, request, expected_user_id=admin.id)
    if context.user.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
    result, replayed = apply_reconciliation_action(db, actor_id=context.user.id, payment_event_id=payment_event_id, payload=payload)
    db.commit()
    return ReconciliationActionRead(**result)
