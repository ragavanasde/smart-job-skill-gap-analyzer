"""Provider-neutral verification boundary; R9 enables offline fakes only."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import re
from typing import Protocol, runtime_checkable


class ProviderDecision(str, Enum):
    CONFIRMED = "CONFIRMED"
    NOT_CONFIRMED = "NOT_CONFIRMED"
    INCONCLUSIVE = "INCONCLUSIVE"


@dataclass(frozen=True)
class ProviderVerificationRequest:
    jurisdiction: str
    identifier_type: str
    normalized_identifier: str = field(repr=False)


@dataclass(frozen=True)
class ProviderVerificationResult:
    decision: ProviderDecision
    reason_code: str
    provider_reference: str | None = field(default=None, repr=False)


@runtime_checkable
class OrganizationVerificationProvider(Protocol):
    provider_name: str
    is_offline_fake: bool

    def verify(
        self, request: ProviderVerificationRequest
    ) -> ProviderVerificationResult: ...


class ProviderAssessmentUnavailable(Exception):
    pass


_REASON_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{1,79}$")


def assess_with_offline_provider(
    provider: OrganizationVerificationProvider,
    request: ProviderVerificationRequest,
) -> ProviderVerificationResult:
    """Evaluate a test fake without granting or mutating verification state."""
    if not getattr(provider, "is_offline_fake", False):
        raise ProviderAssessmentUnavailable("Live verification providers are disabled")
    try:
        result = provider.verify(request)
    except Exception:
        raise ProviderAssessmentUnavailable(
            "Verification provider was unavailable"
        ) from None
    if (
        not isinstance(result, ProviderVerificationResult)
        or not isinstance(result.decision, ProviderDecision)
        or not isinstance(result.reason_code, str)
        or _REASON_PATTERN.fullmatch(result.reason_code) is None
    ):
        raise ProviderAssessmentUnavailable("Verification provider response was invalid")
    return result
