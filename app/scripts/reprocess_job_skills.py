"""Re-extract persisted job skills without re-downloading job descriptions.

Run from the repository root:
    .venv\\Scripts\\python -m app.scripts.reprocess_job_skills --dry-run
    .venv\\Scripts\\python -m app.scripts.reprocess_job_skills --batch-size 100
"""
from __future__ import annotations

import argparse

from sqlalchemy import func

from app.db.database import SessionLocal
from app.models.job import Job, JobSkill
from app.models.unknown_skill import UnknownSkill
from app.jobs.job_skill_extractor import JobSkillExtractor


def reprocess_jobs(*, batch_size: int = 100, dry_run: bool = False) -> dict[str, int]:
    """Process stored descriptions in batches and return an auditable summary."""
    db = SessionLocal()
    extractor = JobSkillExtractor()
    report = {"jobs_examined": 0, "skills_detected": 0, "new_candidates_discovered": 0, "associations_added": 0}
    try:
        before_candidates = db.query(func.count(UnknownSkill.id)).scalar() or 0
        last_id = 0
        while True:
            jobs = (
                db.query(Job)
                .filter(Job.id > last_id)
                .order_by(Job.id)
                .limit(batch_size)
                .all()
            )
            if not jobs:
                break
            for job in jobs:
                last_id = job.id
                skills = extractor.extract_skills(job.description or "", db=None if dry_run else db)
                report["jobs_examined"] += 1
                report["skills_detected"] += len(skills)
                present = {row.skill_name.casefold() for row in job.skill_links}
                additions = [skill for skill in skills if skill.casefold() not in present]
                report["associations_added"] += len(additions)
                if not dry_run:
                    db.add_all(JobSkill(job_id=job.id, skill_name=skill) for skill in additions)
            if dry_run:
                db.rollback()
            else:
                db.commit()
        if not dry_run:
            after_candidates = db.query(func.count(UnknownSkill.id)).scalar() or 0
            report["new_candidates_discovered"] = max(0, after_candidates - before_candidates)
        return report
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Reprocess stored job descriptions into canonical job skills.")
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.batch_size < 1 or args.batch_size > 1000:
        parser.error("--batch-size must be between 1 and 1000")
    print(reprocess_jobs(batch_size=args.batch_size, dry_run=args.dry_run))


if __name__ == "__main__":
    main()
