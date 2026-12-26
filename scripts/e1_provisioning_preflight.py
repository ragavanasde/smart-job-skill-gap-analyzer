"""Fail-fast, database-free configuration gate for the E1 disposable fixture.

This process intentionally validates the complete synthetic provisioning
configuration before the provisioner creates a database or imports the
application.  It reports setting names and invariant identifiers only; secret
values, URLs containing credentials and Pydantic validation payloads are never
printed.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit


REPO_ROOT = Path(__file__).resolve().parents[1]
_REQUIRED = (
    "DATABASE_URL",
    "PGPASSWORD",
    "JWT_SECRET_KEY",
    "AUTH_ABUSE_HMAC_KEY",
    "MFA_TOTP_ACTIVE_KEY_VERSION",
    "MFA_TOTP_KEYS",
    "RESUME_LOCAL_STORAGE_ROOT",
    "FRONTEND_URL",
    "BACKEND_URL",
    "CORS_ORIGINS",
    "AUTH_SESSION_SECURITY_ENABLED",
    "MFA_AUTHENTICATION_ENABLED",
    "SJSG_E2E_DATABASE_NAME",
    "SJSG_E2E_DATABASE_URL",
    "SJSG_E2E_CANDIDATE_EMAIL",
    "SJSG_E2E_CANDIDATE_PASSWORD",
    "SJSG_E2E_ADMIN_EMAIL",
    "SJSG_E2E_ADMIN_PASSWORD",
    "SJSG_E2E_EMPLOYER_EMAIL",
    "SJSG_E2E_EMPLOYER_PASSWORD",
)


def _missing(names: list[str]) -> None:
    if names:
        raise RuntimeError("missing required settings: " + ",".join(names))


def _validate_isolated_identity() -> None:
    database = os.environ["SJSG_E2E_DATABASE_NAME"].strip()
    if re.fullmatch(r"sjsg_e2e_catalog_[a-z0-9]+", database) is None:
        raise RuntimeError("E1 database name is outside the unique disposable contract")
    try:
        parsed = urlsplit(os.environ["SJSG_E2E_DATABASE_URL"])
        parsed_port = parsed.port
    except ValueError as exc:
        raise RuntimeError("E1 database URL is malformed") from exc
    if (
        parsed.scheme != "postgresql+psycopg2"
        or parsed.username != "sjsg_test"
        or parsed.password is not None
        or parsed.hostname != "127.0.0.1"
        or parsed_port != 55432
        or parsed.path.lstrip("/") != database
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError("E1 database URL is outside the passwordless isolated contract")
    if os.environ["DATABASE_URL"] != os.environ["SJSG_E2E_DATABASE_URL"]:
        raise RuntimeError("Application and E1 disposable database URLs differ")


def main() -> int:
    missing = [name for name in _REQUIRED if not os.environ.get(name, "").strip()]
    _missing(missing)
    if os.environ.get("ENVIRONMENT", "development").strip().casefold() == "production":
        raise RuntimeError("E1 provisioning cannot run in production")
    if os.environ.get("AUTH_SESSION_SECURITY_ENABLED", "").strip().casefold() != "true":
        raise RuntimeError("AUTH_SESSION_SECURITY_ENABLED must be true for E1 provisioning")
    if os.environ.get("MFA_AUTHENTICATION_ENABLED", "").strip().casefold() != "true":
        raise RuntimeError("MFA_AUTHENTICATION_ENABLED must be true for E1 provisioning")
    if os.environ.get("MFA_ADMIN_BOOTSTRAP_CLI_ENABLED", "false").strip().casefold() != "false":
        raise RuntimeError("MFA administrator bootstrap CLI must remain disabled")
    if os.environ.get("PAYMENT_WEBHOOK_OFFLINE_ENABLED", "false").strip().casefold() != "false":
        raise RuntimeError("E1 provisioning cannot enable offline payment webhooks")
    if os.environ.get("PAYMENT_WEBHOOK_SIGNING_KEY", "").strip():
        raise RuntimeError("E1 provisioning cannot inherit a payment signing key")
    resume_root = Path(os.environ["RESUME_LOCAL_STORAGE_ROOT"]).expanduser().resolve()
    if resume_root == REPO_ROOT or REPO_ROOT in resume_root.parents or not resume_root.is_dir():
        raise RuntimeError("E1 resume storage must be an existing path outside the repository")
    _validate_isolated_identity()

    # Importing Settings in this fresh process proves the same initialization
    # path used by provisioning can consume the restored process environment.
    # Do not expose Pydantic's input-bearing exception text.
    try:
        from app.core.config import settings
    except Exception as exc:  # pragma: no cover - exact class varies by pydantic version
        raise RuntimeError("application settings rejected E1 provisioning configuration") from exc
    if not settings.AUTH_SESSION_SECURITY_ENABLED or not settings.MFA_AUTHENTICATION_ENABLED:
        raise RuntimeError("application settings did not enable the required E1 MFA boundary")
    print("e1_provisioning_preflight=PASS config=complete mfa=enabled database=isolated")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(f"e1_provisioning_preflight=FAIL reason={exc}", file=sys.stderr)
        raise SystemExit(1)
