"""Compatibility entry point for the ledger-first deployment bootstrap."""

from scripts.deploy_bootstrap import main


if __name__ == "__main__":
    raise SystemExit(main())
