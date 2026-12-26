"""Stable identity normalization shared by authentication and migrations."""

from __future__ import annotations

import re


MAX_EMAIL_LENGTH = 254
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def normalize_identity_email(value: str) -> str:
    """Apply the existing login identifier semantics without provider aliases."""
    return value.strip().lower()


def is_valid_identity_email(value: str) -> bool:
    normalized = normalize_identity_email(value)
    return (
        bool(normalized)
        and len(normalized) <= MAX_EMAIL_LENGTH
        and EMAIL_PATTERN.fullmatch(normalized) is not None
    )
