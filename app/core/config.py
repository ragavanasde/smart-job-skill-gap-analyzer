from ipaddress import ip_network
from urllib.parse import urlsplit
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.execution_security import (
    ExecutionConfigurationStatus,
    assess_execution_configuration,
)
from app.core.secret_security import is_strong_jwt_secret


class Settings(BaseSettings):
    # ===========================
    # Database
    # ===========================
    DATABASE_URL: str

    # ===========================
    # Environment
    # ===========================
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"

    # ===========================
    # JWT
    # ===========================
    JWT_SECRET_KEY: str

    JWT_ACCESS_TOKEN_MINUTES: int = Field(default=15, ge=1, le=15)
    JWT_REFRESH_TOKEN_DAYS: int = Field(default=7, ge=1)

    # R4.2 remains an explicitly gated offline capability. When disabled the
    # session-issuing endpoints fail closed; legacy refresh JWTs are never used
    # as a fallback. Production activation requires a later topology review.
    AUTH_SESSION_SECURITY_ENABLED: bool = False

    # R4.1 only defines the offline abuse-control key boundary. Runtime use is
    # deferred to R4.2; an empty value keeps existing authentication unchanged.
    AUTH_ABUSE_HMAC_KEY: SecretStr = SecretStr("")

    # R5 key material is independent from JWT, abuse, and email-delivery
    # secrets. Offline MFA remains opt-in and is rejected in production.
    MFA_TOTP_ACTIVE_KEY_VERSION: str = ""
    MFA_TOTP_KEYS: SecretStr = SecretStr("")
    MFA_TOTP_REVOKED_KEY_VERSIONS: str = ""
    MFA_AUTHENTICATION_ENABLED: bool = False
    # R5.4e operator commands remain default-off and are prohibited in the
    # production application environment. Credential redemption is governed
    # separately by the offline MFA authentication gate.
    MFA_ADMIN_BOOTSTRAP_CLI_ENABLED: bool = False

    # Manual employer verification is capability-eligible for a bounded period.
    # Expiry is evaluated at read/write time and never depends on a scheduler.
    EMPLOYER_VERIFICATION_VALIDITY_DAYS: int = Field(default=365, ge=1, le=730)

    # ===========================
    PASSWORD_RESET_TOKEN_MINUTES: int = Field(default=15, ge=5, le=60)

    MAX_RESUME_SIZE_BYTES: int = 5 * 1024 * 1024
    RESUME_STORAGE_BACKEND: Literal["local", "s3"] = "local"
    RESUME_LOCAL_STORAGE_ROOT: str = "uploads"
    RESUME_S3_ENDPOINT_URL: str = ""
    RESUME_S3_REGION: str = ""
    RESUME_S3_BUCKET: str = ""
    RESUME_S3_PREFIX: str = "resumes"
    RESUME_S3_ADDRESSING_STYLE: Literal["path", "virtual"] = "path"
    RESUME_S3_ENCRYPTION: Literal["AES256"] = "AES256"
    RESUME_S3_VERSIONING: Literal["", "enabled", "disabled"] = ""
    RESUME_S3_CONNECT_TIMEOUT_SECONDS: float = Field(default=3.0, ge=0.5, le=10.0)
    RESUME_S3_READ_TIMEOUT_SECONDS: float = Field(default=10.0, ge=1.0, le=30.0)
    RESUME_S3_MAX_ATTEMPTS: int = Field(default=2, ge=1, le=3)

    # ===========================
    # Frontend / Backend
    # ===========================
    FRONTEND_URL: str
    BACKEND_URL: str
    # Comma-separated literal proxy addresses/CIDRs.  An empty value is
    # acceptable for local development but production refuses to start until
    # the deployment supplies its provider-managed proxy boundary.
    TRUSTED_PROXY_IPS: str = ""

    # The API never executes learner code. Phase 01-C permits only an
    # explicitly acknowledged, trusted-code-only localhost runner in
    # development. It is not a sandbox and must never be enabled in production.
    CODE_EXECUTION_ENABLED: bool = False
    UNSAFE_LOCAL_EXECUTION_ACKNOWLEDGED: bool = False
    EXECUTION_SERVICE_URL: str = ""
    EXECUTION_SERVICE_TOKEN: str = ""
    EXECUTION_SERVICE_TIMEOUT_SECONDS: float = Field(default=8.0, ge=0.5, le=15.0)

    # Gmail SMTP (use a Gmail App Password, never the account password)
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = ""

    # Durable verification delivery remains internally disabled. These values
    # are read only by the atomic issuer and stay optional so unrelated
    # registration/authentication remains available when delivery keys are not
    # configured.
    EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION: str = ""
    EMAIL_VERIFICATION_PAYLOAD_KEYS: SecretStr = SecretStr("")
    # B4 public issuance/enforcement remains an offline integration capability.
    # Both flags default off and are rejected in production until a separately
    # approved live provider and rollout exist.
    EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED: bool = False
    EMAIL_VERIFICATION_ENFORCEMENT_ENABLED: bool = False

    # R12.3 remains an offline/disposable capability.  These settings only
    # permit the deterministic signed webhook contract in non-production
    # environments; production activation is rejected below.
    PAYMENT_WEBHOOK_OFFLINE_ENABLED: bool = False
    PAYMENT_WEBHOOK_SIGNING_KEY: SecretStr = SecretStr("")
    PAYMENT_WEBHOOK_SIGNING_KEY_ID: str = "offline-v1"
    PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY: SecretStr = SecretStr("")
    PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY_ID: str = ""
    PAYMENT_WEBHOOK_PREVIOUS_KEY_EXPIRES_AT: str = ""
    PAYMENT_WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS: int = Field(default=300, ge=30, le=900)

    # E3 Razorpay integration is explicitly test-mode only.  The adapter is
    # disabled unless every value is supplied by the process environment; no
    # provider credential is stored in the repository or returned to clients.
    PAYMENT_PROVIDER: Literal["offline", "razorpay_test"] = "offline"
    RAZORPAY_TEST_MODE_ENABLED: bool = False
    RAZORPAY_KEY_ID: SecretStr = SecretStr("")
    RAZORPAY_KEY_SECRET: SecretStr = SecretStr("")
    RAZORPAY_WEBHOOK_SECRET: SecretStr = SecretStr("")
    RAZORPAY_API_BASE_URL: str = "https://api.razorpay.com"
    # JSON object keyed by ``INR:<interval>:<amount_minor>`` and containing
    # provider plan IDs.  It is configuration, not client input, and is
    # required because migration-18 intentionally stores immutable local plan
    # snapshots rather than provider-specific plan identifiers.
    RAZORPAY_PLAN_MAP: str = ""
    RAZORPAY_CONNECT_TIMEOUT_SECONDS: float = Field(default=3.0, ge=0.5, le=10.0)
    RAZORPAY_READ_TIMEOUT_SECONDS: float = Field(default=10.0, ge=1.0, le=30.0)

    # ===========================
    # AI inference
    # ===========================
    # Phase 01 prohibits local model execution/downloads and disables external
    # AI calls until privacy, provider and operational controls are approved.
    # Literal false values make attempted activation fail during configuration.
    LOCAL_AI_INFERENCE_ENABLED: Literal[False] = False
    EXTERNAL_AI_INFERENCE_ENABLED: Literal[False] = False

    # ===========================
    # CORS
    # ===========================
    CORS_ORIGINS: str

    @field_validator("CORS_ORIGINS")
    @classmethod
    def validate_cors_origins(cls, value: str) -> str:
        origins = [origin.strip() for origin in value.split(",") if origin.strip()]
        if not origins or "*" in origins:
            raise ValueError("CORS_ORIGINS must contain explicit origins and cannot use '*'.")
        if len(origins) != len(set(origins)):
            raise ValueError("CORS_ORIGINS cannot contain duplicates.")
        for origin in origins:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.path not in {"", "/"}
                or parsed.query
                or parsed.fragment
                or origin.rstrip("/") != f"{parsed.scheme}://{parsed.netloc}"
            ):
                raise ValueError("CORS_ORIGINS must contain exact HTTP(S) origins.")
        return ",".join(origin.rstrip("/") for origin in origins)

    @field_validator("FRONTEND_URL")
    @classmethod
    def validate_frontend_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("FRONTEND_URL must be a trusted HTTP(S) origin or base path")
        return value.rstrip("/")

    @field_validator("BACKEND_URL")
    @classmethod
    def validate_backend_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("BACKEND_URL must be a trusted HTTP(S) origin or base path")
        return value.rstrip("/")

    @field_validator("RAZORPAY_API_BASE_URL")
    @classmethod
    def validate_razorpay_api_base_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "api.razorpay.com"
            or parsed.username
            or parsed.password
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("RAZORPAY_API_BASE_URL must be the credential-free official HTTPS endpoint")
        return value.rstrip("/")

    @field_validator("TRUSTED_PROXY_IPS")
    @classmethod
    def validate_trusted_proxy_ips(cls, value: str) -> str:
        entries = [item.strip() for item in value.split(",") if item.strip()]
        if "*" in entries:
            raise ValueError("TRUSTED_PROXY_IPS cannot trust every address")
        for entry in entries:
            try:
                ip_network(entry, strict=False)
            except ValueError as exc:
                raise ValueError("TRUSTED_PROXY_IPS must contain IP addresses or CIDRs") from exc
        return ",".join(entries)

    @field_validator("RESUME_LOCAL_STORAGE_ROOT")
    @classmethod
    def validate_resume_local_storage_root(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("RESUME_LOCAL_STORAGE_ROOT cannot be blank")
        return value.strip()

    def execution_configuration_status(self) -> ExecutionConfigurationStatus:
        return assess_execution_configuration(
            enabled=self.CODE_EXECUTION_ENABLED,
            environment=self.ENVIRONMENT,
            acknowledged_unsafe_local_runner=self.UNSAFE_LOCAL_EXECUTION_ACKNOWLEDGED,
            service_url=self.EXECUTION_SERVICE_URL,
            service_token=self.EXECUTION_SERVICE_TOKEN,
        )

    @model_validator(mode="after")
    def validate_production_configuration(self) -> "Settings":
        abuse_key = self.AUTH_ABUSE_HMAC_KEY.get_secret_value()
        if self.AUTH_SESSION_SECURITY_ENABLED and not abuse_key:
            raise ValueError(
                "Session security requires AUTH_ABUSE_HMAC_KEY."
            )
        if abuse_key:
            if len(abuse_key.encode("utf-8")) < 32:
                raise ValueError("AUTH_ABUSE_HMAC_KEY must contain at least 32 bytes.")
            if len(set(abuse_key.encode("utf-8"))) < 12:
                raise ValueError("AUTH_ABUSE_HMAC_KEY must have sufficient diversity.")
            if abuse_key == self.JWT_SECRET_KEY:
                raise ValueError("AUTH_ABUSE_HMAC_KEY must not reuse the JWT secret.")
            delivery_keys = self.EMAIL_VERIFICATION_PAYLOAD_KEYS.get_secret_value()
            if abuse_key and abuse_key in delivery_keys:
                raise ValueError(
                    "AUTH_ABUSE_HMAC_KEY must not reuse an email-payload key."
                )
        mfa_keys = self.MFA_TOTP_KEYS.get_secret_value()
        mfa_active_version = self.MFA_TOTP_ACTIVE_KEY_VERSION.strip()
        mfa_revoked = self.MFA_TOTP_REVOKED_KEY_VERSIONS.strip()
        if any((mfa_keys, mfa_active_version, mfa_revoked)):
            if not mfa_keys or not mfa_active_version:
                raise ValueError(
                    "MFA key configuration requires both an active version and keyring."
                )
            try:
                revoked_versions = (
                    frozenset(int(item) for item in mfa_revoked.split(","))
                    if mfa_revoked
                    else frozenset()
                )
                from app.core.mfa_security import MfaKeyring

                keyring = MfaKeyring.from_serialized(
                    active_version=mfa_active_version,
                    serialized_keys=mfa_keys,
                    revoked_versions=revoked_versions,
                )
                forbidden_material = [self.JWT_SECRET_KEY.encode("utf-8")]
                if abuse_key:
                    forbidden_material.append(abuse_key.encode("utf-8"))
                delivery_keys = self.EMAIL_VERIFICATION_PAYLOAD_KEYS.get_secret_value()
                if delivery_keys:
                    from app.core.email_verification_payload import (
                        VerificationPayloadKeyring,
                    )

                    delivery_keyring = VerificationPayloadKeyring.from_serialized(
                        active_version=self.EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION,
                        serialized_keys=delivery_keys,
                    )
                    forbidden_material.extend(delivery_keyring.keys.values())
                keyring.assert_independent(
                    forbidden_key_material=forbidden_material
                )
            except (TypeError, ValueError):
                raise ValueError("MFA key configuration is invalid.") from None
        if self.MFA_AUTHENTICATION_ENABLED and not (
            mfa_keys and mfa_active_version and self.AUTH_SESSION_SECURITY_ENABLED
        ):
            raise ValueError(
                "MFA requires session security and a complete MFA keyring."
            )
        if self.MFA_ADMIN_BOOTSTRAP_CLI_ENABLED and not (
            self.MFA_AUTHENTICATION_ENABLED and self.AUTH_SESSION_SECURITY_ENABLED
        ):
            raise ValueError(
                "Administrator MFA bootstrap CLI requires offline MFA and session security."
            )
        if self.RESUME_STORAGE_BACKEND == "s3":
            endpoint = urlsplit(self.RESUME_S3_ENDPOINT_URL)
            if (
                endpoint.scheme != "https"
                or not endpoint.hostname
                or endpoint.username
                or endpoint.password
                or endpoint.query
                or endpoint.fragment
            ):
                raise ValueError(
                    "S3 resume storage requires a credential-free HTTPS endpoint."
                )
            if (
                not self.RESUME_S3_REGION.strip()
                or len(self.RESUME_S3_REGION) > 100
                or any(ord(character) < 33 for character in self.RESUME_S3_REGION)
            ):
                raise ValueError("S3 resume storage requires a valid region.")
            bucket = self.RESUME_S3_BUCKET.strip()
            if (
                len(bucket) < 3
                or len(bucket) > 255
                or "/" in bucket
                or "\\" in bucket
                or any(ord(character) < 33 for character in bucket)
            ):
                raise ValueError("S3 resume storage requires a valid bucket name.")
            prefix = self.RESUME_S3_PREFIX.strip().strip("/")
            if (
                not prefix
                or "\\" in prefix
                or any(part in {"", ".", ".."} for part in prefix.split("/"))
            ):
                raise ValueError("S3 resume storage requires a safe fixed prefix.")
            if not self.RESUME_S3_VERSIONING:
                raise ValueError(
                    "S3 resume storage requires an explicit versioning expectation."
                )

        if self.ENVIRONMENT.strip().casefold() == "production":
            if (
                self.PAYMENT_PROVIDER != "offline"
                or self.RAZORPAY_TEST_MODE_ENABLED
                or self.RAZORPAY_KEY_ID.get_secret_value()
                or self.RAZORPAY_KEY_SECRET.get_secret_value()
                or self.RAZORPAY_WEBHOOK_SECRET.get_secret_value()
                or self.RAZORPAY_PLAN_MAP.strip()
            ):
                raise ValueError("Production Razorpay activation is not approved.")
            if self.MFA_ADMIN_BOOTSTRAP_CLI_ENABLED:
                raise ValueError(
                    "Production administrator MFA bootstrap CLI activation is not approved."
                )
            if self.MFA_AUTHENTICATION_ENABLED:
                raise ValueError("Production MFA activation is not approved.")
            if self.AUTH_SESSION_SECURITY_ENABLED:
                raise ValueError(
                    "Production session-security activation is not approved."
                )
            if (
                self.EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED
                or self.EMAIL_VERIFICATION_ENFORCEMENT_ENABLED
            ):
                raise ValueError(
                    "Production email-verification activation is not approved."
                )
            if (
                self.PAYMENT_WEBHOOK_OFFLINE_ENABLED
                or self.PAYMENT_WEBHOOK_SIGNING_KEY.get_secret_value()
                or self.PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY.get_secret_value()
                or self.PAYMENT_WEBHOOK_SIGNING_KEY_ID.strip() != "offline-v1"
                or self.PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY_ID.strip()
                or self.PAYMENT_WEBHOOK_PREVIOUS_KEY_EXPIRES_AT.strip()
            ):
                raise ValueError("Production payment webhook activation is not approved.")
            if not is_strong_jwt_secret(self.JWT_SECRET_KEY):
                raise ValueError(
                    "Production requires a strong, unique JWT secret of at least 32 characters."
                )
            if not self.FRONTEND_URL.lower().startswith("https://"):
                raise ValueError("Production requires an HTTPS FRONTEND_URL.")
            if not self.BACKEND_URL.lower().startswith("https://"):
                raise ValueError("Production requires an HTTPS BACKEND_URL.")
            if not self.TRUSTED_PROXY_IPS:
                raise ValueError(
                    "Production requires explicit TRUSTED_PROXY_IPS configuration."
                )
            if self.RESUME_STORAGE_BACKEND != "s3":
                raise ValueError(
                    "Production requires durable S3-compatible resume storage."
                )
        else:
            razorpay_values = (
                self.RAZORPAY_TEST_MODE_ENABLED,
                self.RAZORPAY_KEY_ID.get_secret_value(),
                self.RAZORPAY_KEY_SECRET.get_secret_value(),
                self.RAZORPAY_WEBHOOK_SECRET.get_secret_value(),
                self.RAZORPAY_PLAN_MAP.strip(),
            )
            if self.PAYMENT_PROVIDER == "razorpay_test" or any(razorpay_values):
                if self.PAYMENT_PROVIDER != "razorpay_test" or not self.RAZORPAY_TEST_MODE_ENABLED:
                    raise ValueError("Razorpay requires explicit test-mode activation.")
                if not all(
                    (
                        self.RAZORPAY_KEY_ID.get_secret_value().strip(),
                        self.RAZORPAY_KEY_SECRET.get_secret_value(),
                        self.RAZORPAY_WEBHOOK_SECRET.get_secret_value(),
                        self.RAZORPAY_PLAN_MAP.strip(),
                    )
                ):
                    raise ValueError("Razorpay test mode requires complete process-scoped configuration.")
        if self.ENVIRONMENT.strip().casefold() != "production" and self.AUTH_SESSION_SECURITY_ENABLED and self.ENVIRONMENT.strip().casefold() != "test":
            loopback_hosts = {"127.0.0.1", "localhost", "::1"}
            frontend = urlsplit(self.FRONTEND_URL)
            backend = urlsplit(self.BACKEND_URL)
            if (
                frontend.scheme != "http"
                or backend.scheme != "http"
                or frontend.hostname not in loopback_hosts
                or backend.hostname not in loopback_hosts
            ):
                raise ValueError(
                    "Non-production session security over HTTP requires literal loopback origins."
                )
        return self

    # ===========================
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore"
    )


settings = Settings()
