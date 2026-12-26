"""Fail-closed validation helpers for trusted local code execution.

These helpers do not make the development runner safe for untrusted code.
They only ensure that the known-unsafe runner cannot be enabled accidentally
or addressed outside the local machine.
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import ip_address
from urllib.parse import urlsplit


MIN_EXECUTION_TOKEN_LENGTH = 32
_PLACEHOLDER_TOKENS = {
    "changeme",
    "development-token",
    "example-token",
    "local-runner-token",
    "password",
    "replace-me",
    "secret",
    "test-runner-token",
    "token",
}


@dataclass(frozen=True)
class ExecutionConfigurationStatus:
    available: bool
    reason: str


def is_strong_execution_token(token: str) -> bool:
    """Accept high-entropy-style secrets and reject common example values."""
    value = token.strip()
    lowered = value.casefold()
    if len(value) < MIN_EXECUTION_TOKEN_LENGTH:
        return False
    if lowered in _PLACEHOLDER_TOKENS:
        return False
    if lowered.startswith(("replace-", "replace_", "your-", "your_")):
        return False
    return len(set(value)) >= 12


def is_approved_loopback_url(value: str) -> bool:
    """Allow only an explicit HTTP URL using a literal loopback IP address."""
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        port = parsed.port
        address = ip_address(host) if host else None
    except ValueError:
        return False
    return bool(
        parsed.scheme == "http"
        and address
        and address.is_loopback
        and port is not None
        and parsed.username is None
        and parsed.password is None
        and parsed.path in {"", "/"}
        and not parsed.query
        and not parsed.fragment
    )


def assess_execution_configuration(
    *,
    enabled: bool,
    environment: str,
    acknowledged_unsafe_local_runner: bool,
    service_url: str,
    service_token: str,
) -> ExecutionConfigurationStatus:
    """Return availability without including URL or credential values."""
    if not enabled:
        return ExecutionConfigurationStatus(False, "disabled")
    if environment.strip().casefold() != "development":
        return ExecutionConfigurationStatus(False, "non_development_environment")
    if not acknowledged_unsafe_local_runner:
        return ExecutionConfigurationStatus(False, "unsafe_runner_not_acknowledged")
    if not is_approved_loopback_url(service_url):
        return ExecutionConfigurationStatus(False, "invalid_loopback_url")
    if not is_strong_execution_token(service_token):
        return ExecutionConfigurationStatus(False, "invalid_authentication_token")
    return ExecutionConfigurationStatus(True, "available")
