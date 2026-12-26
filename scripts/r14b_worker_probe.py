"""Run one real durable-worker process against a guarded disposable database.

The probe creates only a synthetic no-I/O task and retires it through the legal
terminal transition after the worker has committed ``SUCCEEDED``. Durable task
rows are immutable evidence and are never deleted. It refuses all endpoints
except the approved disposable PostgreSQL identity before importing the
application session factory.
"""

from __future__ import annotations

from datetime import UTC, datetime
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit
from uuid import uuid4


def _sanitize_child_output(value: object) -> str:
    rendered = str(value or "")
    for name in ("TEST_DATABASE_URL", "SJSG_PYTEST_DATABASE_URL", "DATABASE_URL", "PGPASSWORD"):
        secret = os.environ.get(name, "")
        if secret:
            rendered = rendered.replace(secret, "[REDACTED]")
    rendered = re.sub(
        r"(postgres(?:ql)?(?:\+psycopg2)?://[^:/\s]+:)[^@\s]+(@)",
        r"\1[REDACTED]\2",
        rendered,
        flags=re.IGNORECASE,
    )
    return rendered[-2400:]


def _retire_probe_task(
    session_factory,
    cancel_operation,
    *,
    task_id: int,
    now: datetime,
    primary_error: BaseException | None,
) -> None:
    """Retire probe evidence without masking a prior worker failure."""

    try:
        with session_factory() as db:
            cancel_operation(db, task_id=task_id, now=now)
            db.commit()
    except Exception as cleanup_error:
        diagnostic = _sanitize_child_output(cleanup_error)
        if primary_error is None:
            raise RuntimeError(
                f"worker probe evidence retirement failed; child_diagnostics={diagnostic}"
            ) from cleanup_error
        print(f"worker probe cleanup diagnostic={diagnostic}", file=sys.stderr)


def _require_guarded_environment() -> str:
    value = os.environ.get("TEST_DATABASE_URL", "").strip()
    expected = os.environ.get("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db").strip()
    authority = os.environ.get("ALLOW_DISPOSABLE_DATABASE_RESET", "")
    if authority != f"{expected}@127.0.0.1:55432":
        raise RuntimeError("worker probe requires approved disposable reset authority")
    try:
        parsed = urlsplit(value)
        parsed_port = parsed.port
    except ValueError:
        raise RuntimeError("worker probe requires the approved disposable database") from None
    if (
        parsed.scheme not in {"postgresql", "postgresql+psycopg2"}
        or parsed.hostname != "127.0.0.1"
        or parsed_port != 55432
        or unquote(parsed.path.lstrip("/")) != expected
        or unquote(parsed.username or "") != "sjsg_test"
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError("worker probe requires the approved disposable database")

    # The guard process validates SJSG_PYTEST_DATABASE_URL independently.  A
    # worker is allowed to open a connection only when its application URL is
    # the same approved endpoint; silently accepting an inherited DATABASE_URL
    # would make the first identity query an unbound database access.
    stored = os.environ.get("SJSG_PYTEST_DATABASE_URL", "").strip()
    if stored and stored != value:
        raise RuntimeError(
            "worker probe database configuration conflicts with the approved disposable database"
        )
    configured = os.environ.get("DATABASE_URL", "").strip()
    if configured and configured != value:
        raise RuntimeError(
            "worker probe database configuration conflicts with the approved disposable database"
        )
    return expected


def main() -> int:
    _require_guarded_environment()
    # Bind the application before importing app.db.database.  This overrides a
    # developer .env value only after the disposable URL and reset authority
    # have been validated above; the child worker inherits this exact binding.
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"].strip()
    expected_database = os.environ.get("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db").strip()
    from app.db.database import SessionLocal
    from sqlalchemy import text
    from app.services.durable_task_service import ACTIVE_TASK_STATES, cancel_task, enqueue_task
    from app.models.r13 import R13TaskIntent

    suffix = uuid4().hex
    now = datetime.now(UTC)
    task_id: int | None = None
    with SessionLocal() as db:
        identity = db.execute(
            text(
                "SELECT current_database(), current_user, inet_server_port()"
            )
        ).one()
        if (
            identity[0] != expected_database
            or identity[1] != "sjsg_test"
            or identity[2] != 5432
        ):
            raise RuntimeError("worker probe connected to an unexpected disposable identity")
        stale_probe_tasks = (
            db.query(R13TaskIntent)
            .filter(
                R13TaskIntent.aggregate_type == "r14_probe",
                R13TaskIntent.state.in_(tuple(ACTIVE_TASK_STATES)),
            )
            .with_for_update()
            .all()
        )
        for stale_task in stale_probe_tasks:
            cancel_task(db, task_id=int(stale_task.id), now=now)
        if stale_probe_tasks:
            print(f"r14b_worker_probe_recovery=PASS; retired={len(stale_probe_tasks)}")
        task, replayed = enqueue_task(
            db,
            task_kind="PAYMENT_RECONCILIATION_REMINDER",
            handler_key="r14.synthetic.success",
            deduplication_key=f"r14-worker-probe:{suffix}",
            side_effect_key=f"r14-worker-probe-effect:{suffix}",
            aggregate_type="r14_probe",
            aggregate_id=suffix,
            payload={"probe": "worker"},
            now=now,
        )
        if replayed:
            raise RuntimeError("worker probe generated an unexpected replay")
        task_id = int(task.id)
        db.commit()

    child_env = os.environ.copy()
    child_env["R14_WORKER_OWNER"] = "r14-process-probe"
    child_env["R14_WORKER_HANDLER_MODULE"] = "tests.r14_worker_test_registry:HANDLER_REGISTRY"
    child_env["R14_WORKER_PROBE_TASK_ID"] = str(task_id)
    primary_error: BaseException | None = None
    try:
        try:
            completed = subprocess.run(
                [sys.executable, "-m", "scripts.durable_worker", "--once"],
                cwd=Path(__file__).resolve().parents[1],
                env=child_env,
                capture_output=True,
                text=True,
                check=False,
                # The worker's --once policy is bounded; this outer deadline
                # also fences a hung child before probe cleanup can be delayed.
                timeout=120,
            )
        except subprocess.TimeoutExpired as exc:
            diagnostics = _sanitize_child_output(
                f"stdout={getattr(exc, 'stdout', '')}\nstderr={getattr(exc, 'stderr', '')}"
            )
            raise RuntimeError(
                "worker process exceeded the 120-second acceptance deadline; "
                f"child_diagnostics={diagnostics}"
            ) from None
        if completed.returncode != 0:
            diagnostics = _sanitize_child_output(
                f"stdout={completed.stdout}\nstderr={completed.stderr}"
            )
            raise RuntimeError(
                f"worker process failed code={completed.returncode}; child_diagnostics={diagnostics}"
            )
        with SessionLocal() as db:
            state = db.query(R13TaskIntent.state).filter(R13TaskIntent.id == task_id).scalar()
            if state != "SUCCEEDED":
                raise RuntimeError("worker probe did not persist SUCCEEDED")
            db.commit()
        print("r14b_worker_process_task=PASS; immutable_probe_evidence=RETAINED")
        return 0
    except BaseException as exc:
        primary_error = exc
        raise
    finally:
        # Task evidence is immutable: retire a non-terminal probe through the
        # legal CANCELLED transition and never issue DELETE.  If a primary
        # worker error already exists, cleanup diagnostics must not mask it.
        if task_id is not None:
            _retire_probe_task(
                SessionLocal,
                cancel_task,
                task_id=task_id,
                now=datetime.now(UTC),
                primary_error=primary_error,
            )


if __name__ == "__main__":
    raise SystemExit(main())
