import asyncio

import pytest
from fastapi import HTTPException

import runner.app as runner_app


STRONG_TOKEN = "9v!Q2m@L7x#R4p$T8k%W3c^N6z&H1s*B5"


def _configuration(**overrides):
    values = {
        "environment": "development",
        "enabled": True,
        "acknowledged_unsafe_local_runner": True,
        "token": STRONG_TOKEN,
        "timeout_seconds": 5.0,
    }
    values.update(overrides)
    return runner_app.validate_runner_configuration(**values)


@pytest.mark.parametrize(
    "overrides",
    [
        {"token": ""},
        {"token": "weak-token"},
        {"token": "local-runner-token"},
        {"environment": "production"},
        {"enabled": False},
        {"acknowledged_unsafe_local_runner": False},
    ],
)
def test_invalid_runner_configuration_is_rejected(overrides):
    with pytest.raises(RuntimeError):
        _configuration(**overrides)


def test_runner_authorization_uses_constant_time_comparison(monkeypatch):
    calls = []

    def compare(left, right):
        calls.append((left, right))
        return left == right

    monkeypatch.setattr(runner_app, "compare_digest", compare)
    runner_app._authorize(_configuration(), f"Bearer {STRONG_TOKEN}", "127.0.0.1")
    assert calls


def test_invalid_authentication_is_rejected():
    with pytest.raises(HTTPException) as exc_info:
        runner_app._authorize(_configuration(), "Bearer incorrect", "127.0.0.1")
    assert exc_info.value.status_code == 401


def test_non_loopback_client_is_rejected_even_with_valid_token():
    with pytest.raises(HTTPException) as exc_info:
        runner_app._authorize(_configuration(), f"Bearer {STRONG_TOKEN}", "192.0.2.10")
    assert exc_info.value.status_code == 403


def test_runner_lifespan_refuses_missing_explicit_opt_in(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.delenv("CODE_EXECUTION_ENABLED", raising=False)
    monkeypatch.setenv("UNSAFE_LOCAL_EXECUTION_ACKNOWLEDGED", "true")
    monkeypatch.setenv("EXECUTION_SERVICE_TOKEN", STRONG_TOKEN)

    async def enter_lifespan():
        async with runner_app._lifespan(runner_app.app):
            pass

    with pytest.raises(RuntimeError):
        asyncio.run(enter_lifespan())
