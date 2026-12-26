"""Database-free preflight executed inside the built backend image."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path


REQUIRED_FILES = (
    Path("app") / "main.py",
    Path("app") / "db" / "migrations" / "runner.py",
    Path("scripts") / "__init__.py",
    Path("scripts") / "deploy_bootstrap.py",
    Path("create_tables.py"),
    Path("/usr/local/bin/backend-entrypoint"),
)
REQUIRED_DIRECTORIES = (Path("app"),)
REQUIRED_MODULES = (
    "app.main",
    "app.db.migrations.runner",
    "scripts.deploy_bootstrap",
)
EXPECTED_MIGRATION_COUNT = 22


def _path_is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def validate_image_layout(root: Path = Path("/srv/app")) -> tuple[Path, ...]:
    """Validate copied package/entrypoint files without opening a database."""

    root = root.resolve()
    missing_directories = [
        str(relative) for relative in REQUIRED_DIRECTORIES if not (root / relative).is_dir()
    ]
    if missing_directories:
        raise RuntimeError(
            "backend image is missing required package directories: "
            + ", ".join(missing_directories)
        )
    missing = []
    for relative in REQUIRED_FILES:
        path = relative if relative.is_absolute() else root / relative
        if not path.is_file():
            missing.append(str(relative))
    if missing:
        raise RuntimeError("backend image is missing required files: " + ", ".join(missing))
    entrypoint = Path("/usr/local/bin/backend-entrypoint")
    if not os.access(entrypoint, os.X_OK):
        raise RuntimeError("backend entrypoint is not executable")
    if Path.cwd().resolve() != root:
        raise RuntimeError("backend image working directory is not /srv/app")
    if str(root) not in {str(Path(item).resolve()) for item in sys.path if item}:
        raise RuntimeError("backend image root is not on the Python import path")
    entrypoint_text = entrypoint.read_text(encoding="utf-8")
    for required_command in (
        "python -m scripts.deploy_bootstrap",
        "python -m uvicorn app.main:app",
    ):
        if required_command not in entrypoint_text:
            raise RuntimeError(f"backend entrypoint is missing required command: {required_command}")
    return tuple(root / relative for relative in REQUIRED_FILES if not relative.is_absolute())


def validate_import_contract(root: Path = Path("/srv/app")) -> tuple[str, ...]:
    """Import the deployment/API chain; imports must not connect to PostgreSQL."""

    root = root.resolve()
    for module_name in REQUIRED_MODULES:
        module = importlib.import_module(module_name)
        origin = getattr(module, "__file__", None)
        if origin is None or not _path_is_under(Path(origin), root):
            raise RuntimeError(f"module origin is outside the backend image root: {module_name}")
    return REQUIRED_MODULES


def main() -> int:
    validate_image_layout()
    modules = validate_import_contract(Path("/srv/app"))
    from app.db.migrations.runner import MIGRATIONS

    versions = tuple(migration.VERSION for migration in MIGRATIONS)
    if len(MIGRATIONS) != EXPECTED_MIGRATION_COUNT or len(set(versions)) != len(versions):
        raise RuntimeError(
            f"backend image migration registry is invalid: expected {EXPECTED_MIGRATION_COUNT} unique modules"
        )
    print(f"r14a_image_preflight=PASS modules={len(modules)} migrations={len(MIGRATIONS)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
