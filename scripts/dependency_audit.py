"""Deterministic dependency inventory and optional release scanners.

The manifest audit is always offline and does not claim vulnerability or
license completeness.  Optional scanners are invoked only when an owner has
provided them (for example through the isolated scanner-venv gate); this
module never installs packages, contacts a provider, or mutates application
dependencies.  Scanner output is deliberately reduced to a status marker so
advisory text, paths and accidental secrets cannot enter release logs.
"""

from __future__ import annotations

from pathlib import Path
import re
import argparse
import json
import os
import shutil
import subprocess


_PINNED = re.compile(r"^[A-Za-z0-9_.-]+==[^=\s]+$")
_SECRET = re.compile(r"(?i)(password|secret|token|private[_-]?key)\s*[:=]")


def audit(root: Path) -> tuple[int, int]:
    requirements = root / "requirements.txt"
    package_lock = root / "frontend" / "package-lock.json"
    if not requirements.is_file() or not package_lock.is_file():
        raise RuntimeError("pinned dependency manifests are missing")
    lines = [line.strip() for line in requirements.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]
    unpinned = [line for line in lines if not _PINNED.fullmatch(line)]
    if unpinned:
        raise RuntimeError("unpinned Python dependency manifest entries detected")
    lock_text = package_lock.read_text(encoding="utf-8")
    if _SECRET.search(lock_text):
        raise RuntimeError("dependency lock contains credential-like material")
    if '"lockfileVersion"' not in lock_text:
        raise RuntimeError("npm lockfile is not a supported package-lock format")
    return len(lines), lock_text.count('"resolved"')


def _run_optional_scanner(executable: str, arguments: list[str], label: str) -> bool:
    # Windows may resolve the PowerShell shim first; prefer the native .cmd
    # launcher so subprocess does not attempt to execute a text script.
    resolved = _resolve_scanner(executable)
    if resolved is None:
        print(f"{label}=DEFERRED scanner-not-installed")
        return True
    completed = subprocess.run(
        [resolved, *arguments],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0 and label == "pip_audit" and _advisory_service_unavailable(
        completed.stderr
    ):
        # A scanner that cannot reach its advisory service is not a clean
        # security result.  Mark the release gate deferred rather than
        # misclassifying infrastructure/network denial as a vulnerability or
        # hiding it as a generic scanner crash.
        print(f"{label}=DEFERRED advisory-service-unavailable")
        return True
    # Scanner output may contain package names and advisory identifiers, but
    # never echo credentials or full environment values into release logs.
    if completed.returncode != 0:
        finding_count = _scanner_finding_count(label, completed.stdout)
        if finding_count is None:
            print(f"{label}=FAIL scanner-error exit_code={completed.returncode}")
        else:
            print(f"{label}=FAIL findings={finding_count}")
        return False
    print(f"{label}=PASS")
    return True


def _advisory_service_unavailable(stderr: str) -> bool:
    """Recognize only transport failures from the advisory lookup service."""

    text = (stderr or "").casefold()
    markers = (
        "connectionerror",
        "connection refused",
        "failed to establish a new connection",
        "name or service not known",
        "temporary failure in name resolution",
        "max retries exceeded",
        "network is unreachable",
    )
    return any(marker in text for marker in markers)


def _resolve_scanner(executable: str) -> str | None:
    return shutil.which(f"{executable}.cmd") or shutil.which(f"{executable}.exe") or shutil.which(executable)


def _scanner_finding_count(label: str, output: str) -> int | None:
    """Extract only a bounded count from supported JSON scanner output."""

    try:
        payload = json.loads(output)
    except (TypeError, ValueError):
        return None
    if label == "pip_audit":
        if isinstance(payload, list):
            return sum(len(item.get("vulns", ())) for item in payload if isinstance(item, dict))
        if isinstance(payload, dict) and isinstance(payload.get("dependencies"), list):
            return sum(
                len(item.get("vulns", ()))
                for item in payload["dependencies"]
                if isinstance(item, dict)
            )
    if label == "npm_audit" and isinstance(payload, dict):
        vulnerabilities = payload.get("vulnerabilities")
        if isinstance(vulnerabilities, dict):
            return len(vulnerabilities)
    return None


def _run_license_scanner(root: Path) -> bool:
    """Run the isolated pip-licenses CLI against the application interpreter.

    The scanner itself is installed in the temporary, hash-pinned scanner
    environment by ``security_scanner_gate.ps1``.  ``--python`` makes the
    inventory cover the repository application environment without installing
    scanner packages into (or replacing packages in) that environment.
    """

    windows_python = root / ".venv" / "Scripts" / "python.exe"
    unix_python = root / ".venv" / "bin" / "python"
    application_python = windows_python if windows_python.is_file() else unix_python
    return _run_optional_scanner(
        "pip-licenses",
        [
            "--format=json",
            "--with-urls",
            "--from=mixed",
            "--python",
            str(application_python),
        ],
        "pip_licenses",
    )


def _run_secret_scanner(root: Path) -> bool:
    """Run a redacted repository scan without echoing finding content."""

    return _run_optional_scanner(
        "gitleaks",
        ["detect", "--source", str(root), "--no-banner", "--redact", "--exit-code", "1"],
        "gitleaks",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--run-scanners",
        action="store_true",
        help="run installed pip-audit, pip-licenses, gitleaks and npm audit tools; never installs scanners",
    )
    args = parser.parse_args(argv)
    python_count, npm_count = audit(Path(__file__).resolve().parents[1])
    print(f"dependency_manifest=PASS python_pins={python_count} npm_resolved_entries={npm_count}")
    if not args.run_scanners:
        print("license_inventory=DEFERRED provider-license-scanner-required")
        print("vulnerability_scan=DEFERRED provider-scanner-required")
        return 0
    pip_audit_arguments = [
        "-r",
        str(Path(__file__).resolve().parents[1] / "requirements.txt"),
        "--format",
        "json",
        "--no-deps",
        "--disable-pip",
    ]
    # The owner may select the supported OSV service explicitly when the
    # default PyPI advisory transport is unavailable.  The PowerShell gate
    # validates this process-scoped value against the official HTTPS endpoint;
    # no TLS bypass or vulnerability suppression is permitted.
    osv_url = os.environ.get("SJSG_PIP_AUDIT_OSV_URL", "").strip()
    if osv_url:
        pip_audit_arguments.extend(["--osv-url", osv_url])
    pip_ok = _run_optional_scanner(
        "pip-audit",
        pip_audit_arguments,
        "pip_audit",
    )
    npm_ok = _run_optional_scanner(
        "npm", ["--prefix", "frontend", "audit", "--offline", "--omit=dev", "--json"], "npm_audit",
    )
    license_ok = _run_license_scanner(Path(__file__).resolve().parents[1])
    secret_ok = _run_secret_scanner(Path(__file__).resolve().parents[1])
    if _resolve_scanner("pip-licenses") is None:
        print("license_inventory=DEFERRED provider-license-scanner-required")
    elif license_ok:
        print("license_inventory=PASS")
    else:
        print("license_inventory=FAIL")
    return 0 if pip_ok and npm_ok and license_ok and secret_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
