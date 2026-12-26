from sqlalchemy.orm import Session

from app.core.identity_normalization import (
    is_valid_identity_email,
    normalize_identity_email,
)
from app.models.identity import EmailIdentity
from app.models.user import Role, User


def create_candidate_account(
    db: Session,
    *,
    full_name: str,
    email: str,
    password_hash: str,
) -> User:
    """Stage one least-privileged account and its unverified identity atomically."""
    normalized_email = normalize_identity_email(email)
    if not is_valid_identity_email(normalized_email):
        raise ValueError("Invalid registration email")

    user = User(
        full_name=full_name.strip(),
        email=normalized_email,
        password_hash=password_hash,
        role=Role.USER,
    )
    db.add(user)
    db.flush()
    db.add(
        EmailIdentity(
            user_id=user.id,
            email=normalized_email,
            normalized_email=normalized_email,
            is_primary=True,
            verified_at=None,
        )
    )
    db.flush()
    return user
