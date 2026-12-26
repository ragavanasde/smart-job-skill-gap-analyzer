"""Read-only identity and migration guard for the Windows development launcher."""

from __future__ import annotations

import argparse
import os
import re
import sys
import traceback


DEFAULT_EXPECTED_DATABASE = "sjsg_e2e_r7_isolated"
EXPECTED_MIGRATIONS = (
    "20261128_01_active_schema_baseline",
    "20261129_01_resume_storage_metadata",
    "20261130_01_identity_foundation",
    "20261201_01_verification_delivery_fencing",
    "20261201_02_authentication_session_security",
    "20261203_01_mfa_foundation",
    "20261203_02_mfa_privileged_recovery",
    "20261204_01_ownership_integrity",
    "20261205_01_application_target_role_integrity",
    "20261211_01_catalog_lifecycle_evidence_integrity",
    "20261213_01_job_source_provenance",
    "20261214_01_employer_organization_foundation",
    "20261217_01_employer_job_drafts",
    "20261217_02_employer_job_publication_lifecycle",
    "20261217_03_employer_candidate_submissions",
    "20261218_01_employer_recruitment_workspace",
    "20261219_01_learning_catalog_credentials",
    "20261220_01_subscription_payment_foundation",
    "20261221_01_r13_durable_tasks_notifications",
    "20261222_01_r13_privacy_export_deletion",
    "20261224_01_r13_reconciliation",
    "20261225_01_role_skill_catalog",
)
# Historical fixtures are anchored to immutable migration identities.  Do not
# derive them with ``[:-N]``: every additive migration shifts that arithmetic
# and can silently make an R11/R12 fixture accept a newer schema.
HISTORICAL_PROFILE_ENDINGS = {
    "r11": "20261219_01_learning_catalog_credentials",  # migration 17
    "r12": "20261220_01_subscription_payment_foundation",  # migration 18
    "r13_1": "20261221_01_r13_durable_tasks_notifications",  # migration 19
    "r13_2": "20261222_01_r13_privacy_export_deletion",  # migration 20
    "r13": "20261224_01_r13_reconciliation",  # migration 21
}


def _profile_through(registry: tuple[str, ...], ending: str) -> tuple[str, ...]:
    """Return a historical profile ending at an immutable migration identity."""
    try:
        boundary = registry.index(ending)
    except ValueError as exc:
        raise RuntimeError(f"Migration profile boundary is not registered: {ending}") from exc
    return registry[: boundary + 1]


R11_MIGRATIONS = _profile_through(EXPECTED_MIGRATIONS, HISTORICAL_PROFILE_ENDINGS["r11"])
R12_MIGRATIONS = _profile_through(EXPECTED_MIGRATIONS, HISTORICAL_PROFILE_ENDINGS["r12"])
R13_1_MIGRATIONS = _profile_through(EXPECTED_MIGRATIONS, HISTORICAL_PROFILE_ENDINGS["r13_1"])
R13_2_MIGRATIONS = _profile_through(EXPECTED_MIGRATIONS, HISTORICAL_PROFILE_ENDINGS["r13_2"])
R13_MIGRATIONS = _profile_through(EXPECTED_MIGRATIONS, HISTORICAL_PROFILE_ENDINGS["r13"])
TRANSPORT_MARKER = "cmd-powershell-python transport"
SECRET_ENVIRONMENT_NAMES = (
    "PGPASSWORD",
    "JWT_SECRET_KEY",
    "AUTH_ABUSE_HMAC_KEY",
    "MFA_TOTP_KEYS",
    "EXECUTION_SERVICE_TOKEN",
    "SMTP_PASSWORD",
)


class DatabaseGuardError(RuntimeError):
    """Raised when the disposable database contract is not exact."""


def _validate_ledger(applied: tuple[str, ...], expected: tuple[str, ...] = EXPECTED_MIGRATIONS) -> None:
    """Require the exact current schema ledger, including order and count."""
    if applied == expected:
        return
    missing = sorted(set(expected) - set(applied))
    unexpected = sorted(set(applied) - set(expected))
    raise DatabaseGuardError(
        "Migration ledger mismatch: "
        f"applied_count={len(applied)}, missing={missing}, unexpected={unexpected}."
    )


def _sanitized_traceback() -> str:
    rendered = traceback.format_exc()
    for name in SECRET_ENVIRONMENT_NAMES:
        value = os.environ.get(name, "")
        if value:
            rendered = rendered.replace(value, "[REDACTED]")
    return re.sub(
        r"(postgresql(?:\+psycopg2)?://[^:/\s]+:)[^@\s]+(@)",
        r"\1[REDACTED]\2",
        rendered,
        flags=re.IGNORECASE,
    )


def _validate_url(database_url: str, expected_database: str) -> None:
    from sqlalchemy.engine import make_url

    url = make_url(database_url)
    actual = (url.drivername, url.username, url.host, url.port, url.database)
    expected = (
        "postgresql+psycopg2",
        "sjsg_test",
        "127.0.0.1",
        55432,
        expected_database,
    )
    if actual != expected:
        raise DatabaseGuardError(
            "Database URL does not identify the approved disposable database."
        )
    if url.password is not None or url.query:
        raise DatabaseGuardError(
            "Database URL must remain passwordless and parameter-free; "
            "libpq receives the existing password from the process environment."
        )


def _verify_database(database_url: str, expected_database: str, expected: tuple[str, ...] = EXPECTED_MIGRATIONS) -> None:
    from sqlalchemy import create_engine, text

    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                connection.exec_driver_sql("SET TRANSACTION READ ONLY")
                identity = tuple(
                    connection.execute(
                        text(
                            "SELECT current_database(), current_user, "
                            "inet_server_port(), "
                            "current_setting('transaction_read_only')"
                        )
                    ).one()
                )
                expected_identity = (expected_database, "sjsg_test", 5432, "on")
                if identity != expected_identity:
                    raise DatabaseGuardError(
                        "Connected PostgreSQL identity is not the approved "
                        "read-only disposable identity."
                    )
                ledger = connection.execute(
                    text("SELECT to_regclass('public.schema_migrations')")
                ).scalar_one()
                if ledger != "schema_migrations":
                    raise DatabaseGuardError("The schema_migrations ledger is missing.")
                applied = tuple(
                    connection.execute(
                        text("SELECT version FROM schema_migrations ORDER BY version")
                    ).scalars()
                )
                _validate_ledger(applied, expected)
            finally:
                transaction.rollback()
    finally:
        engine.dispose()


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--database-url")
    parser.add_argument("--expected-database", default=DEFAULT_EXPECTED_DATABASE)
    parser.add_argument("--transport-marker")
    parser.add_argument("--migration-profile", choices=("current", "r13", "r13_2", "r13_1", "r12", "r11"), default="current")
    return parser.parse_args()


def main() -> int:
    arguments = _parse_arguments()
    database_url = arguments.database_url or os.environ.get("DATABASE_URL", "")
    if not database_url:
        raise DatabaseGuardError("DATABASE_URL is missing.")
    if not re.fullmatch(r"sjsg_e2e_[a-z0-9_]+", arguments.expected_database):
        raise DatabaseGuardError("Expected database is not an approved isolated E2E name.")
    if arguments.expected_database == "sjsg_test_db":
        raise DatabaseGuardError("The preserved legacy browser database is forbidden.")
    if os.environ.get("ALLOW_DISPOSABLE_DATABASE_RESET"):
        raise DatabaseGuardError(
            "ALLOW_DISPOSABLE_DATABASE_RESET must remain unset."
        )
    _validate_url(database_url, arguments.expected_database)
    expected = {
        "current": EXPECTED_MIGRATIONS,
        "r13": R13_MIGRATIONS,
        "r13_2": R13_2_MIGRATIONS,
        "r13_1": R13_1_MIGRATIONS,
        "r12": R12_MIGRATIONS,
        "r11": R11_MIGRATIONS,
    }[arguments.migration_profile]
    if arguments.validate_only:
        if arguments.transport_marker != TRANSPORT_MARKER:
            raise DatabaseGuardError(
                "CMD-to-PowerShell-to-Python argument transport was altered."
            )
        if len(expected) not in {17, 18, 19, 20, 21, 22}:
            raise DatabaseGuardError("Expected migration manifest has an unsupported entry count.")
        print("database_guard_transport=PASS")
        return 0
    _verify_database(database_url, arguments.expected_database, expected)
    print("database_guard=PASS")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except BaseException:
        print(_sanitized_traceback(), file=sys.stdout, flush=True)
        raise SystemExit(1) from None
