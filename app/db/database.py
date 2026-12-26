from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import settings

_engine_kwargs = {
    "echo": False,
    "pool_pre_ping": True,
}

# Keep ordinary application queries on the existing pooled engine, but bound
# connection establishment and pool acquisition so synchronous readiness
# probes cannot occupy a worker indefinitely after PostgreSQL disappears.
# These are connection/pool safeguards only; readiness applies its narrower
# statement and lock timeouts locally in ``readiness_snapshot``.
try:
    _database_backend = make_url(settings.DATABASE_URL).get_backend_name()
except Exception:
    _database_backend = ""
if _database_backend == "postgresql":
    _engine_kwargs.update(
        {
            "connect_args": {"connect_timeout": 3},
            "pool_timeout": 5,
        }
    )

engine = create_engine(settings.DATABASE_URL, **_engine_kwargs)

# Readiness must not borrow or pre-ping an application connection.  A stopped
# PostgreSQL instance can leave a pooled socket in a state where the driver's
# pre-ping is not bounded by ``connect_timeout``.  This dedicated NullPool
# engine creates one short-lived connection per probe; PostgreSQL connection
# establishment is bounded, while the normal application pool above remains
# unchanged for workload performance.
_readiness_engine_kwargs = {
    "echo": False,
    "poolclass": NullPool,
    "pool_pre_ping": False,
}
if _database_backend == "postgresql":
    _readiness_engine_kwargs["connect_args"] = {"connect_timeout": 3}

readiness_engine = create_engine(settings.DATABASE_URL, **_readiness_engine_kwargs)

SessionLocal = sessionmaker(
    autoflush=False,
    autocommit=False,
    bind=engine,
)


class Base(DeclarativeBase):
    pass


def get_db():

    db = SessionLocal()

    try:
        yield db

    finally:
        db.close()
