import os

from sqlalchemy import text

from app.db.database import engine


EXPECTED_DATABASE = os.environ.get("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db")


def test_application_engine_uses_verified_disposable_postgresql_15_database():
    assert engine.url.host == "127.0.0.1"
    assert engine.url.port == 55432
    assert engine.url.database == EXPECTED_DATABASE
    assert engine.url.username == "sjsg_test"

    with engine.connect() as connection:
        database, username, server_version_num = connection.execute(
            text(
                "SELECT current_database(), current_user, "
                "current_setting('server_version_num')"
            )
        ).one()

    assert database == EXPECTED_DATABASE
    assert username == "sjsg_test"
    assert int(server_version_num) // 10000 == 15
