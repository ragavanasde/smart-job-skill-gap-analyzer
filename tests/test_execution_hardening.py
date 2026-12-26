import pytest

from app.core.config import Settings
from app.core.execution_security import (
    assess_execution_configuration,
    is_approved_loopback_url,
    is_strong_execution_token,
)
from app.services import execution_service as execution_module
from app.services.execution_service import (
    EXECUTION_UNAVAILABLE_STATUS,
    ExecutionService,
    _RejectRedirects,
)


STRONG_TOKEN = "9v!Q2m@L7x#R4p$T8k%W3c^N6z&H1s*B5"


def _status(**overrides):
    values = {
        "enabled": True,
        "environment": "development",
        "acknowledged_unsafe_local_runner": True,
        "service_url": "http://127.0.0.1:8090",
        "service_token": STRONG_TOKEN,
    }
    values.update(overrides)
    return assess_execution_configuration(**values)


def test_execution_is_disabled_by_default_and_requires_explicit_activation():
    assert Settings.model_fields["CODE_EXECUTION_ENABLED"].default is False
    assert not _status(enabled=False).available
    assert _status(enabled=False).reason == "disabled"


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"service_url": ""}, "invalid_loopback_url"),
        ({"service_token": ""}, "invalid_authentication_token"),
        ({"service_token": "short-token"}, "invalid_authentication_token"),
        ({"service_token": "local-runner-token"}, "invalid_authentication_token"),
        ({"environment": "production"}, "non_development_environment"),
        ({"acknowledged_unsafe_local_runner": False}, "unsafe_runner_not_acknowledged"),
        ({"service_url": "https://runner.example.com:8090"}, "invalid_loopback_url"),
    ],
)
def test_execution_configuration_fails_closed(overrides, reason):
    status = _status(**overrides)
    assert not status.available
    assert status.reason == reason


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8090",
        "http://127.0.0.1:8090/path",
        "http://127.0.0.1:8090?next=https://example.com",
        "http://user:password@127.0.0.1:8090",
        "https://127.0.0.1:8090",
    ],
)
def test_only_literal_loopback_base_urls_are_approved(url):
    assert not is_approved_loopback_url(url)


def test_strong_non_placeholder_token_is_accepted():
    assert is_strong_execution_token(STRONG_TOKEN)


def test_runner_http_client_rejects_redirects():
    handler = _RejectRedirects()
    assert handler.redirect_request(None, None, 302, "Found", {}, "http://example.com") is None


def _configure(monkeypatch, **overrides):
    values = {
        "CODE_EXECUTION_ENABLED": True,
        "ENVIRONMENT": "development",
        "UNSAFE_LOCAL_EXECUTION_ACKNOWLEDGED": True,
        "EXECUTION_SERVICE_URL": "http://127.0.0.1:8090",
        "EXECUTION_SERVICE_TOKEN": STRONG_TOKEN,
    }
    values.update(overrides)
    for name, value in values.items():
        monkeypatch.setattr(execution_module.settings, name, value)


@pytest.mark.parametrize(
    "overrides",
    [
        {"CODE_EXECUTION_ENABLED": False},
        {"EXECUTION_SERVICE_URL": ""},
        {"EXECUTION_SERVICE_TOKEN": "weak"},
        {"ENVIRONMENT": "production"},
    ],
)
def test_disabled_or_misconfigured_execution_performs_no_outbound_request(monkeypatch, overrides):
    _configure(monkeypatch, **overrides)
    monkeypatch.setattr(ExecutionService, "_open", staticmethod(lambda _: pytest.fail("outbound request attempted")))
    result = ExecutionService().execute(
        code="print('trusted test fixture')",
        language="python",
        public_tests=[],
        hidden_tests=[],
        custom_input=None,
        include_hidden=False,
    )
    assert result["status"] == EXECUTION_UNAVAILABLE_STATUS
    assert ExecutionService().health()["status"] == EXECUTION_UNAVAILABLE_STATUS


def test_unavailable_errors_do_not_expose_runner_credentials(monkeypatch):
    _configure(monkeypatch, EXECUTION_SERVICE_URL="")
    result = ExecutionService().health()
    assert result["status"] == EXECUTION_UNAVAILABLE_STATUS
    assert STRONG_TOKEN not in repr(result)


def test_empty_code_is_rejected_only_after_configuration_is_available(monkeypatch):
    _configure(monkeypatch)
    result = ExecutionService().execute(
        code="",
        language="python",
        public_tests=[],
        hidden_tests=[],
        custom_input=None,
        include_hidden=False,
    )
    assert result["status"] == "INVALID_REQUEST"
    assert "solution" in result["message"]


def test_configuration_reason_never_contains_sensitive_values():
    status = _status(service_token="not-valid")
    assert STRONG_TOKEN not in status.reason
    assert "127.0.0.1" not in status.reason
