from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.db.database import get_db
from app.models.user import Role, User
from app.models.organization import Organization
from app.schemas.notification import NotificationListRead, NotificationRead
from app.services.notification_service import list_notifications
from app.services.notification_service import transition_notification
from app.services.mfa_step_up_service import lock_authentication_context


router = APIRouter(tags=["notifications"])


def _notification_mutation_user(
    request: Request,
    actor: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
) -> User:
    return lock_authentication_context(
        db,
        request,
        expected_user_id=actor.id,
        require_browser_csrf=True,
        lock_factor=False,
    ).user


@router.get("/notifications", response_model=NotificationListRead)
def read_notifications(
    limit: int = Query(default=25, ge=1, le=50),
    cursor: str | None = Query(default=None, max_length=128),
    organization_id: UUID | None = Query(default=None),
    actor: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
) -> NotificationListRead:
    try:
        internal_org_id = None
        if organization_id is not None:
            organization = db.query(Organization.id).filter(Organization.public_id == organization_id).first()
            internal_org_id = organization[0] if organization is not None else -1
        rows, next_cursor = list_notifications(db, user_id=actor.id, limit=limit, cursor=cursor, organization_id=internal_org_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return NotificationListRead(
        items=[
            NotificationRead(
                public_id=row.public_id,
                notification_kind=row.notification_kind,
                template_code=row.template_code,
                parameters=row.parameters,
                state=row.state,
                created_at=row.created_at,
                expires_at=row.expires_at,
            )
            for row in rows
        ],
        next_cursor=next_cursor,
    )


def _notification_read(row) -> NotificationRead:
    return NotificationRead(
        public_id=row.public_id,
        notification_kind=row.notification_kind,
        template_code=row.template_code,
        parameters=row.parameters,
        state=row.state,
        created_at=row.created_at,
        expires_at=row.expires_at,
    )


@router.post("/notifications/{public_id}/read", response_model=NotificationRead)
def mark_notification_read(
    public_id: UUID,
    actor: User = Depends(_notification_mutation_user),
    db: Session = Depends(get_db),
) -> NotificationRead:
    try:
        row = transition_notification(db, user_id=actor.id, public_id=public_id, target_state="READ")
        db.commit()
        return _notification_read(row)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Notification is unavailable") from exc


@router.post("/notifications/{public_id}/dismiss", response_model=NotificationRead)
def dismiss_notification(
    public_id: UUID,
    actor: User = Depends(_notification_mutation_user),
    db: Session = Depends(get_db),
) -> NotificationRead:
    try:
        row = transition_notification(db, user_id=actor.id, public_id=public_id, target_state="DISMISSED")
        db.commit()
        return _notification_read(row)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Notification is unavailable") from exc
