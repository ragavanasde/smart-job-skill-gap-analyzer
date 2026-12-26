"""Manually inspect one configured company without exposing its board token.

This diagnostic is not an automated test. Run it explicitly only against the
intended database environment.
"""

from app.db.database import SessionLocal
from app.models.company import Company


def main() -> None:
    with SessionLocal() as db:
        company = db.query(Company).order_by(Company.id).first()
        if company is None:
            print("No companies configured.")
            return

        print("Name:", company.name)
        print("Token configured:", bool(company.greenhouse_token))
        print("Career URL:", company.career_url)


if __name__ == "__main__":
    main()
