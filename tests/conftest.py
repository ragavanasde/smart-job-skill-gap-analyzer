"""Fail-closed pytest bootstrap for the disposable PostgreSQL database.

The application creates its SQLAlchemy engine at import time.  This module is
loaded before test modules, so it replaces ``DATABASE_URL`` before any
application import can read the developer's ``.env`` file.  Destructive schema
reset is permitted only after both the URL and the connected database identity
match the dedicated Phase 01-C test database.
"""

from __future__ import annotations

import os
from base64 import urlsafe_b64encode
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

import httpx
import pytest
from sqlalchemy import create_engine, text


EXPECTED_HOST = "127.0.0.1"
EXPECTED_PORT = 55432
DEFAULT_EXPECTED_DATABASE = "sjsg_pytest_db"
EXPECTED_DATABASE = os.environ.get(
    "SJSG_PYTEST_DATABASE_NAME", DEFAULT_EXPECTED_DATABASE
).strip()
if not re.fullmatch(r"sjsg_pytest_[a-z0-9_]+", EXPECTED_DATABASE):
    raise RuntimeError(
        "SJSG_PYTEST_DATABASE_NAME must identify an isolated sjsg_pytest_* database"
    )
EXPECTED_USER = "sjsg_test"
EXPECTED_POSTGRES_MAJOR = 15
RESET_CONFIRMATION = f"{EXPECTED_DATABASE}@127.0.0.1:55432"
GUARD_DATABASE_URL = (
    "postgresql+psycopg2://pytest_guard:pytest_guard@127.0.0.1:1/"
    "unconfigured_disposable_test_database"
)


def _validate_test_database_url(database_url: str) -> None:
    """Validate the endpoint without ever including credentials in errors."""
    try:
        parsed = urlsplit(database_url)
        port = parsed.port
    except ValueError as exc:
        raise RuntimeError("TEST_DATABASE_URL is malformed; database tests are blocked") from exc

    database = unquote(parsed.path.lstrip("/"))
    username = unquote(parsed.username or "")
    if parsed.scheme not in {"postgresql", "postgresql+psycopg2"}:
        raise RuntimeError("TEST_DATABASE_URL must use PostgreSQL")
    if parsed.hostname != EXPECTED_HOST or port != EXPECTED_PORT:
        raise RuntimeError("TEST_DATABASE_URL must target 127.0.0.1:55432; database tests are blocked")
    if port == 5432:
        raise RuntimeError("Port 5432 is forbidden for automated tests")
    if database != EXPECTED_DATABASE or username != EXPECTED_USER:
        raise RuntimeError("TEST_DATABASE_URL has an unexpected database or user; database tests are blocked")
    if parsed.password is not None:
        raise RuntimeError("TEST_DATABASE_URL must remain passwordless; use PGPASSWORD")
    if database == "sjsg_test_db":
        raise RuntimeError("The protected browser-fixture database is forbidden for pytest")
    if parsed.query or parsed.fragment:
        raise RuntimeError("TEST_DATABASE_URL must not override connection routing parameters")
    if "flagsmith" in database.casefold() or "flagsmith" in username.casefold():
        raise RuntimeError("Flagsmith databases and users are forbidden for these tests")


_test_database_url = os.environ.get("TEST_DATABASE_URL", "").strip()
# The retained-fixture and R14 contract modules deliberately exercise guards
# with synthetic engines and monkeypatched environments.  They must not be
# wrapped in the normal database-backed schema reset fixture.  The flag is
# enabled only by one of the explicit independent-contract options below;
# collection is rejected if the selected mode contains an unmarked test.
_database_independent_contracts = False
if _test_database_url:
    _validate_test_database_url(_test_database_url)
    browser_fixture_url = os.environ.get(
        "SJSG_BROWSER_FIXTURE_DATABASE_URL", ""
    ).strip()
    if browser_fixture_url:
        try:
            fixture_database = unquote(
                urlsplit(browser_fixture_url).path.lstrip("/")
            )
        except ValueError as exc:
            raise RuntimeError(
                "SJSG_BROWSER_FIXTURE_DATABASE_URL is malformed"
            ) from exc
        if fixture_database == EXPECTED_DATABASE:
            raise RuntimeError(
                "pytest database matches the protected browser-fixture database"
            )
    os.environ["DATABASE_URL"] = _test_database_url
else:
    # Never allow Settings to fall back to the application DATABASE_URL in .env.
    os.environ["DATABASE_URL"] = GUARD_DATABASE_URL

# Tests must never start or enable the code-execution runner.
os.environ["ENVIRONMENT"] = "test"
os.environ["CODE_EXECUTION_ENABLED"] = "false"
os.environ["UNSAFE_IN_PROCESS_EXECUTION_ENABLED"] = "false"
os.environ["EXECUTION_SERVICE_URL"] = ""
os.environ["EXECUTION_SERVICE_TOKEN"] = ""
os.environ["AUTH_SESSION_SECURITY_ENABLED"] = "true"
os.environ["AUTH_ABUSE_HMAC_KEY"] = "test-only-abuse-HMAC-key-42!alpha-BETA"
os.environ["JWT_SECRET_KEY"] = "test-only-JWT-signing-key-93!gamma-DELTA"
os.environ["FRONTEND_URL"] = "http://testserver"
os.environ["BACKEND_URL"] = "http://testserver"
os.environ["CORS_ORIGINS"] = "http://testserver"
os.environ["MFA_TOTP_ACTIVE_KEY_VERSION"] = "1"
os.environ["MFA_TOTP_KEYS"] = json.dumps(
    {
        "1": urlsafe_b64encode(
            b"R5.2 synthetic MFA key material!"
        ).rstrip(b"=").decode("ascii")
    },
    separators=(",", ":"),
)
os.environ["MFA_TOTP_REVOKED_KEY_VERSIONS"] = ""


def pytest_addoption(parser) -> None:
    group = parser.getgroup("sjsg")
    group.addoption(
        "--r13-safety-contracts",
        action="store_true",
        default=False,
        help="run only database-independent retained-fixture guard contracts",
    )
    group.addoption(
        "--r14a-contracts",
        action="store_true",
        default=False,
        help="run only database-independent R14-A deployment contracts",
    )
    group.addoption(
        "--r14b-contracts",
        action="store_true",
        default=False,
        help="run only database-independent R14-B worker and release contracts",
    )
    group.addoption(
        "--r14c-contracts",
        action="store_true",
        default=False,
        help="run only database-independent R14-C staging and release contracts",
    )
    group.addoption(
        "--r14-catalog-contracts",
        action="store_true",
        default=False,
        help="run only database-independent role and skill catalog contracts",
    )


def pytest_configure(config) -> None:
    global _database_independent_contracts
    r13_mode = bool(config.getoption("--r13-safety-contracts"))
    r14_mode = bool(config.getoption("--r14a-contracts"))
    r14b_mode = bool(config.getoption("--r14b-contracts"))
    r14c_mode = bool(config.getoption("--r14c-contracts"))
    catalog_mode = bool(config.getoption("--r14-catalog-contracts"))
    if sum((r13_mode, r14_mode, r14b_mode, r14c_mode, catalog_mode)) > 1:
        raise RuntimeError("independent R13/R14 contract modes are mutually exclusive")
    _database_independent_contracts = r13_mode or r14_mode or r14b_mode or r14c_mode or catalog_mode
    config.addinivalue_line(
        "markers",
        "database_guard_contract: synthetic retained-fixture guard test with no database boundary",
    )
    config.addinivalue_line(
        "markers",
        "r14a_contract: database-independent R14-A deployment and security contract",
    )
    config.addinivalue_line(
        "markers",
        "r14b_contract: database-independent R14-B worker and release contract",
    )
    config.addinivalue_line(
        "markers",
        "r14c_contract: database-independent R14-C staging and release contract",
    )
    config.addinivalue_line(
        "markers",
        "r14_catalog_contract: database-independent role and skill catalog contract",
    )


def pytest_collection_modifyitems(config, items) -> None:
    if not _database_independent_contracts:
        return
    r13_mode = bool(config.getoption("--r13-safety-contracts"))
    r14_mode = bool(config.getoption("--r14a-contracts"))
    r14b_mode = bool(config.getoption("--r14b-contracts"))
    r14c_mode = bool(config.getoption("--r14c-contracts"))
    marker = (
        "database_guard_contract"
        if r13_mode
        else "r14a_contract"
        if r14_mode
        else "r14b_contract"
        if r14b_mode
        else "r14c_contract"
        if r14c_mode
        else "r14_catalog_contract"
    )
    if config.getoption("-m").strip() != marker:
        raise RuntimeError(f"independent contract mode requires -m {marker}")
    module_name = (
        "test_retained_fixture_safety_contract.py"
        if r13_mode
        else "test_r14a_production_readiness.py"
        if r14_mode
        else "test_r14b_production_readiness.py"
        if r14b_mode
        else "test_r14c_release_readiness.py"
        if r14c_mode
        else "test_r14_role_skill_catalog.py"
    )
    allowed_module = Path(__file__).with_name(module_name).resolve()
    if any(Path(item.path).resolve() != allowed_module for item in items):
        raise RuntimeError(
            "--r13-safety-contracts is restricted to retained-fixture safety contracts"
        )
    marked = [
        item
        for item in items
        if item.get_closest_marker(marker) is not None
    ]
    unmarked = [item for item in items if item not in marked]
    if not marked:
        raise RuntimeError(
            "independent contract mode accepts only marked tests"
        )
    if unmarked:
        config.hook.pytest_deselected(items=unmarked)
        items[:] = marked


@pytest.fixture(autouse=True)
def _default_browser_origin(monkeypatch, request):
    """Model the configured browser origin unless a test supplies another."""
    original = httpx.Client.request

    def http_request(client, method, url, *args, **kwargs):
        headers = httpx.Headers(kwargs.pop("headers", None))
        omit_origin = headers.pop("X-Test-Omit-Origin", None) is not None
        if not omit_origin and "origin" not in headers:
            headers["Origin"] = "http://testserver"
        kwargs["headers"] = headers
        return original(client, method, url, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "request", http_request)
    yield
    # R14B's negative worker-process contracts deliberately install invalid
    # database configuration.  They are database-independent even when they
    # run inside the normal aggregate; do not let this unrelated teardown
    # inspect or mutate a database after the guard assertion.
    if (
        _database_independent_contracts
        or request.node.get_closest_marker("database_guard_contract") is not None
    ):
        return
    from sqlalchemy import inspect

    from app.db.database import SessionLocal, engine
    from app.models.identity import AuthenticationAbuseBucket

    if "authentication_abuse_buckets" in inspect(engine).get_table_names():
        with SessionLocal() as db:
            db.query(AuthenticationAbuseBucket).delete(synchronize_session=False)
            db.commit()


@pytest.fixture(autouse=True)
def _restore_latest_disposable_boundary(request):
    """Keep a failed historical test from poisoning the next module.

    Migration tests intentionally move the disposable schema to an older
    boundary.  Their own ``finally`` blocks normally restore the current
    schema, but a protected downgrade or setup failure can leave that boundary
    behind and make unrelated current-service tests fail with missing R13
    tables.  Repair only when the authoritative latest migration is absent;
    the helper performs the exact disposable identity and reset-authority
    checks before rebuilding.  No production or retained database is touched.
    """
    if (
        _database_independent_contracts
        or request.node.get_closest_marker("database_guard_contract") is not None
    ):
        yield
        return
    if not _test_database_url:
        yield
        return
    from tests.migration_test_helpers import ensure_latest_disposable_schema
    from app.db.database import engine

    ensure_latest_disposable_schema(engine)
    try:
        yield
    finally:
        ensure_latest_disposable_schema(engine)


def pytest_sessionstart(session) -> None:
    """Verify identity, then reset and initialize only the disposable schema."""
    if _database_independent_contracts:
        return
    if session.config.option.collectonly:
        return
    if not _test_database_url:
        raise RuntimeError(
            "TEST_DATABASE_URL is required for test execution; the application database was not used"
        )
    if os.environ.get("ALLOW_DISPOSABLE_DATABASE_RESET") != RESET_CONFIRMATION:
        raise RuntimeError(
            "ALLOW_DISPOSABLE_DATABASE_RESET does not name the approved disposable database"
        )

    verification_engine = create_engine(_test_database_url, pool_pre_ping=True)
    try:
        with verification_engine.connect() as connection:
            identity = connection.execute(
                text(
                    "SELECT current_database(), current_user, "
                    "current_setting('server_version'), "
                    "current_setting('server_version_num')"
                )
            ).one()
        database, username, server_version, server_version_num = identity
        if database != EXPECTED_DATABASE or username != EXPECTED_USER:
            raise RuntimeError("Connected database identity is not the approved disposable database")
        if int(server_version_num) // 10000 != EXPECTED_POSTGRES_MAJOR:
            raise RuntimeError(
                f"PostgreSQL {EXPECTED_POSTGRES_MAJOR} is required; connected major version differs"
            )

        # Identity validation above must succeed before these destructive statements.
        with verification_engine.begin() as connection:
            connection.execute(text("DROP SCHEMA public CASCADE"))
            connection.execute(text(f"CREATE SCHEMA public AUTHORIZATION {EXPECTED_USER}"))
    finally:
        verification_engine.dispose()

    from app.db.database import engine

    if (
        engine.url.host != EXPECTED_HOST
        or engine.url.port != EXPECTED_PORT
        or engine.url.database != EXPECTED_DATABASE
        or engine.url.username != EXPECTED_USER
    ):
        raise RuntimeError("The application SQLAlchemy engine is not isolated to the test database")

    from app.db.init_db import create_schema

    create_schema()
    from app.db.migrations.runner import upgrade_all

    upgrade_all()
    session.config._sjsg_database_identity = {  # type: ignore[attr-defined]
        "database": database,
        "username": username,
        "server_version": server_version,
        "host": EXPECTED_HOST,
        "port": EXPECTED_PORT,
    }

# These files execute database/network/manual-demo code at import time and
# reference fixtures or modules removed during the architecture migration.
# Production regression coverage lives in regular assertion-based tests.
collect_ignore = [
    "test_company_service.py",
    "test_greenhouse.py",
    "test_greenhouse_client.py",
    "test_job_fetch_service.py",
    "test_job_recommendation_service.py",
    "test_job_sync_service.py",
    "test_learning_recommendation_service.py",
    "test_pymupdf.py",
    "test_resume_analysis_service.py",
    "test_resume_parser.py",
    "test_job_match_service.py",
    "test_skill_gap_service.py",
    "test_skill_extractor.py",
    "test_job_skill_extractor.py",
]
