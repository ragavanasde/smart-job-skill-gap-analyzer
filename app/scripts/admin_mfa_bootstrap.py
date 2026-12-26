"""Trusted offline operator CLI for administrator initial-MFA bootstrap."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from typing import Callable, TextIO

from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.services.mfa_administrator_bootstrap_service import (
    AdministratorMfaBootstrapError,
    issue_administrator_bootstrap_credential,
    replace_administrator_bootstrap_credential,
    revoke_administrator_bootstrap_credential,
)


_SAFE_OPERATOR_ERRORS = {
    "account_missing": "Target account was not found.",
    "account_ineligible": "Target account is not eligible for initial MFA bootstrap.",
    "email_confirmation_mismatch": "Exact normalized-email confirmation failed.",
    "live_credential_exists": "A live or expired unterminated credential already exists; use replace or revoke.",
    "live_credential_missing": "No replaceable or revocable credential exists.",
    "unrelated_pending_factor_exists": "Target account has an unrelated pending factor; review is required.",
    "clock_regression_detected": "System time precedes persisted security state; no change was made.",
    "operator_cli_disabled": "Offline administrator bootstrap CLI is disabled.",
    "mfa_unavailable": "Offline MFA bootstrap cryptography is unavailable.",
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Issue, revoke, or replace one restricted administrator initial-MFA "
            "bootstrap credential. Raw credentials are never accepted as arguments."
        )
    )
    parser.add_argument("operation", choices=("issue", "revoke", "replace"))
    parser.add_argument("--user-id", required=True, type=int)
    parser.add_argument(
        "--confirm-private-handover",
        action="store_true",
        help="Acknowledge attached-private-TTY handover; required for issue/replace.",
    )
    return parser


def _write_credential_once(
    output: TextIO,
    *,
    credential_id: int,
    expires_at: datetime,
    raw_credential: str,
) -> None:
    output.write("Administrator MFA bootstrap credential (displayed once):\n")
    output.write(f"{raw_credential}\n")
    output.write(f"Credential record: {credential_id}\n")
    output.write(f"Expires at UTC: {expires_at.isoformat()}\n")
    output.write(
        "Transfer directly to the verified owner using the approved private offline channel.\n"
    )
    output.flush()


def run(
    argv: list[str] | None = None,
    *,
    input_stream: TextIO = sys.stdin,
    output_stream: TextIO = sys.stdout,
    error_stream: TextIO = sys.stderr,
    session_factory: Callable[[], Session] = SessionLocal,
    now: datetime | None = None,
) -> int:
    args = _parser().parse_args(argv)
    if args.user_id < 1:
        error_stream.write("User ID must be a positive integer.\n")
        return 2
    if not input_stream.isatty() or not output_stream.isatty():
        error_stream.write(
            "Bootstrap operations require attached private input and output terminals.\n"
        )
        return 2
    if args.operation in {"issue", "replace"} and not args.confirm_private_handover:
        error_stream.write(
            "Issue and replace require --confirm-private-handover.\n"
        )
        return 2

    output_stream.write("Enter the target account's exact normalized email: ")
    output_stream.flush()
    email_confirmation = input_stream.readline().rstrip("\r\n")
    if not email_confirmation:
        error_stream.write("Exact normalized-email confirmation is required.\n")
        return 2

    with session_factory() as db:
        try:
            if args.operation == "issue":
                result = issue_administrator_bootstrap_credential(
                    db,
                    user_id=args.user_id,
                    email_confirmation=email_confirmation,
                    now=now,
                )
                db.commit()
                _write_credential_once(
                    output_stream,
                    credential_id=result.credential_id,
                    expires_at=result.expires_at,
                    raw_credential=result.raw_credential,
                )
            elif args.operation == "replace":
                result = replace_administrator_bootstrap_credential(
                    db,
                    user_id=args.user_id,
                    email_confirmation=email_confirmation,
                    now=now,
                )
                db.commit()
                _write_credential_once(
                    output_stream,
                    credential_id=result.credential_id,
                    expires_at=result.expires_at,
                    raw_credential=result.raw_credential,
                )
            else:
                result = revoke_administrator_bootstrap_credential(
                    db,
                    user_id=args.user_id,
                    email_confirmation=email_confirmation,
                    now=now,
                )
                db.commit()
                output_stream.write(
                    f"Bootstrap credential record {result.credential_id} revoked.\n"
                )
                output_stream.flush()
        except AdministratorMfaBootstrapError as error:
            db.commit() if error.commit else db.rollback()
            message = _SAFE_OPERATOR_ERRORS.get(
                error.reason, "Administrator MFA bootstrap operation failed."
            )
            error_stream.write(f"{message}\n")
            error_stream.flush()
            return 3
        except Exception:
            db.rollback()
            error_stream.write(
                "Administrator MFA bootstrap operation failed; no credential was displayed.\n"
            )
            error_stream.flush()
            return 4
    return 0


def main() -> int:
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
