from pathlib import Path
from secrets import token_urlsafe

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.secret_security import is_strong_jwt_secret


ROOT = Path(__file__).resolve().parents[1]


def _settings_values(**overrides):
    values = {
        "DATABASE_URL": "postgresql://unused/test",
        "ENVIRONMENT": "production",
        "JWT_SECRET_KEY": token_urlsafe(32),
        "FRONTEND_URL": "https://frontend.example.test",
        "BACKEND_URL": "https://api.example.test",
        "TRUSTED_PROXY_IPS": "127.0.0.1/32",
        "CORS_ORIGINS": "https://frontend.example.test",
        "AUTH_SESSION_SECURITY_ENABLED": False,
        # R12's offline webhook key is intentionally process-scoped for its
        # lifecycle tests. These explicit safe defaults keep production
        # Settings contracts deterministic when the aggregate runner inherits
        # that child-process environment.
        "PAYMENT_WEBHOOK_OFFLINE_ENABLED": False,
        "PAYMENT_WEBHOOK_SIGNING_KEY": "",
        "PAYMENT_WEBHOOK_SIGNING_KEY_ID": "offline-v1",
        "PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY": "",
        "PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY_ID": "",
        "PAYMENT_WEBHOOK_PREVIOUS_KEY_EXPIRES_AT": "",
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize(
    "secret",
    [
        "replace-with-a-random-32-plus-character-secret",
        "a" * 64,
        "too-short",
        "",
    ],
)
def test_production_rejects_unsafe_jwt_secrets(secret):
    assert is_strong_jwt_secret(secret) is False
    with pytest.raises(ValidationError):
        Settings(**_settings_values(JWT_SECRET_KEY=secret), _env_file=None)


def test_production_with_strong_jwt_still_requires_durable_resume_storage():
    secret = token_urlsafe(32)

    assert is_strong_jwt_secret(secret) is True
    with pytest.raises(ValidationError, match="durable S3-compatible resume storage"):
        Settings(**_settings_values(JWT_SECRET_KEY=secret), _env_file=None)


def test_production_accepts_only_complete_https_s3_resume_configuration():
    configured = Settings(
        **_settings_values(
            RESUME_STORAGE_BACKEND="s3",
            RESUME_S3_ENDPOINT_URL="https://objects.example.test",
            RESUME_S3_REGION="region-1",
            RESUME_S3_BUCKET="private-resumes",
            RESUME_S3_PREFIX="tenant/resumes",
            RESUME_S3_VERSIONING="enabled",
        ),
        _env_file=None,
    )

    assert configured.RESUME_STORAGE_BACKEND == "s3"
    assert configured.RESUME_S3_ENCRYPTION == "AES256"


def test_production_rejects_inherited_offline_webhook_configuration():
    # Exercise Pydantic's real environment precedence, not the isolated helper
    # defaults above. Production must fail closed if the runner leaks an
    # offline signing configuration into a Settings construction that does not
    # explicitly override it.
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("PAYMENT_WEBHOOK_OFFLINE_ENABLED", "1")
        monkeypatch.setenv("PAYMENT_WEBHOOK_SIGNING_KEY", "ambient-test-only-key")
        monkeypatch.setenv("PAYMENT_WEBHOOK_SIGNING_KEY_ID", "r12-offline-v1")
        values = _settings_values(
            RESUME_STORAGE_BACKEND="s3",
            RESUME_S3_ENDPOINT_URL="https://objects.example.test",
            RESUME_S3_REGION="region-1",
            RESUME_S3_BUCKET="private-resumes",
            RESUME_S3_PREFIX="tenant/resumes",
            RESUME_S3_VERSIONING="enabled",
        )
        for key in (
            "PAYMENT_WEBHOOK_OFFLINE_ENABLED",
            "PAYMENT_WEBHOOK_SIGNING_KEY",
            "PAYMENT_WEBHOOK_SIGNING_KEY_ID",
            "PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY",
            "PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY_ID",
            "PAYMENT_WEBHOOK_PREVIOUS_KEY_EXPIRES_AT",
        ):
            values.pop(key, None)
        with pytest.raises(ValidationError, match="Production payment webhook activation is not approved"):
            Settings(**values, _env_file=None)


def test_production_rejects_session_security_activation():
    with pytest.raises(
        ValidationError,
        match="Production session-security activation is not approved",
    ):
        Settings(
            **_settings_values(
                AUTH_SESSION_SECURITY_ENABLED=True,
                AUTH_ABUSE_HMAC_KEY="production-abuse-key-42!alpha-BETA-gamma",
                RESUME_STORAGE_BACKEND="s3",
                RESUME_S3_ENDPOINT_URL="https://objects.example.test",
                RESUME_S3_REGION="region-1",
                RESUME_S3_BUCKET="private-resumes",
                RESUME_S3_PREFIX="tenant/resumes",
                RESUME_S3_VERSIONING="enabled",
            ),
            _env_file=None,
        )


@pytest.mark.parametrize(
    "flag",
    [
        "EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED",
        "EMAIL_VERIFICATION_ENFORCEMENT_ENABLED",
    ],
)
def test_production_rejects_email_verification_activation(flag):
    with pytest.raises(
        ValidationError,
        match="Production email-verification activation is not approved",
    ):
        Settings(
            **_settings_values(
                RESUME_STORAGE_BACKEND="s3",
                RESUME_S3_ENDPOINT_URL="https://objects.example.test",
                RESUME_S3_REGION="region-1",
                RESUME_S3_BUCKET="private-resumes",
                RESUME_S3_PREFIX="tenant/resumes",
                RESUME_S3_VERSIONING="enabled",
                **{flag: True},
            ),
            _env_file=None,
        )


@pytest.mark.parametrize(
    "overrides",
    [
        {"RESUME_S3_ENDPOINT_URL": "http://objects.example.test"},
        {"RESUME_S3_ENDPOINT_URL": "https://user:secret@objects.example.test"},
        {"RESUME_S3_VERSIONING": ""},
        {"RESUME_S3_PREFIX": "../resumes"},
    ],
)
def test_s3_resume_configuration_fails_closed(overrides):
    values = {
        "RESUME_STORAGE_BACKEND": "s3",
        "RESUME_S3_ENDPOINT_URL": "https://objects.example.test",
        "RESUME_S3_REGION": "region-1",
        "RESUME_S3_BUCKET": "private-resumes",
        "RESUME_S3_PREFIX": "tenant/resumes",
        "RESUME_S3_VERSIONING": "enabled",
    }
    values.update(overrides)

    with pytest.raises(ValidationError):
        Settings(**_settings_values(**values), _env_file=None)


def test_environment_examples_do_not_supply_secret_values():
    backend = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    frontend = (ROOT / "frontend" / ".env.example").read_text(encoding="utf-8").splitlines()

    assert "JWT_SECRET_KEY=" in backend
    assert "SMTP_PASSWORD=" in backend
    assert "EXECUTION_SERVICE_TOKEN=" in backend
    assert "EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED=false" in backend
    assert "EMAIL_VERIFICATION_ENFORCEMENT_ENABLED=false" in backend
    assert "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION=" in backend
    assert "EMAIL_VERIFICATION_PAYLOAD_KEYS=" in backend
    assert frontend == ["VITE_API_URL=http://127.0.0.1:8000"]


def test_gitignore_covers_nested_environment_and_common_private_key_files():
    rules = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()

    assert "**/.env" in rules
    assert "**/.env.*" in rules
    assert "!**/.env.example" in rules
    assert {"*.key", "*.pem", "*.p12", "*.pfx"}.issubset(rules)
